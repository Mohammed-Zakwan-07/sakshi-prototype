import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from 'react'
import { Camera, ShieldCheck, Eye, AlertCircle } from 'lucide-react'
import { api } from '../../api/client'

function classifyLandmarks(landmarks) {
  if (!landmarks || landmarks.length < 264) {
    return { face_detected: false, head_orientation: 'unknown', gaze_category: 'unknown' }
  }
  const nose = landmarks[1]
  const leftEyeOuter = landmarks[33]
  const rightEyeOuter = landmarks[263]
  const forehead = landmarks[10]
  const chin = landmarks[152]

  const eyeMidX = (leftEyeOuter.x + rightEyeOuter.x) / 2
  const eyeMidY = (leftEyeOuter.y + rightEyeOuter.y) / 2
  const faceWidth = Math.max(1e-4, Math.abs(rightEyeOuter.x - leftEyeOuter.x))
  const faceHeight = Math.max(1e-4, Math.abs(chin.y - forehead.y))

  const yawNorm = (nose.x - eyeMidX) / faceWidth
  const pitchNorm = (nose.y - eyeMidY) / faceHeight - 0.18

  let headOrientation = 'center'
  if (Math.abs(yawNorm) > 0.16) {
    headOrientation = yawNorm > 0 ? 'right' : 'left'
  } else if (Math.abs(pitchNorm) > 0.14) {
    headOrientation = pitchNorm > 0 ? 'down' : 'up'
  }

  let gazeCategory = headOrientation
  if (landmarks.length > 473) {
    const leftIris = landmarks[468]
    const leftInner = landmarks[133]
    const eyeSpanX = Math.max(1e-4, Math.abs(leftInner.x - leftEyeOuter.x))
    const irisRelX = (leftIris.x - leftEyeOuter.x) / eyeSpanX
    if (irisRelX < 0.36) gazeCategory = 'right'
    else if (irisRelX > 0.64) gazeCategory = 'left'
    else if (headOrientation === 'up' || headOrientation === 'down') gazeCategory = headOrientation
    else gazeCategory = 'center'
  }

  return {
    face_detected: true,
    head_orientation: headOrientation,
    gaze_category: gazeCategory,
  }
}

const WebcamObserver = forwardRef(function WebcamObserver(
  { sessionId, questionId, onCameraStatusChange },
  ref
) {
  const [permissionStatus, setPermissionStatus] = useState('Starting...')
  const [cameraOn, setCameraOn] = useState(false)
  const [latestSample, setLatestSample] = useState(null)
  const [error, setError] = useState(null)

  const videoRef = useRef(null)
  const streamRef = useRef(null)
  const landmarkerRef = useRef(null)
  const intervalRef = useRef(null)
  const bufferRef = useRef([])
  const questionIdRef = useRef(questionId)
  const unmountedRef = useRef(false)

  useEffect(() => {
    questionIdRef.current = questionId
  }, [questionId])

  useEffect(() => {
    onCameraStatusChange?.(cameraOn)
  }, [cameraOn, onCameraStatusChange])

  const flushObservations = async () => {
    if (bufferRef.current.length === 0) return
    const batch = [...bufferRef.current]
    bufferRef.current = []
    try {
      await api.post(`/api/sessions/${sessionId}/observations`, {
        question_id: questionIdRef.current,
        events: batch,
      })
    } catch {
      // Do not interrupt active assessment on transient telemetry flush failures
    }
  }

  const stopCamera = () => {
    if (intervalRef.current) {
      clearInterval(intervalRef.current)
      intervalRef.current = null
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => {
        try {
          t.stop()
        } catch {
          // ignore
        }
      })
      streamRef.current = null
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null
    }
    setCameraOn(false)
    onCameraStatusChange?.(false)
  }

  useImperativeHandle(ref, () => ({
    stopAndCleanup: async () => {
      await flushObservations()
      stopCamera()
    },
  }))

  const initBrowserMediaPipe = async () => {
    try {
      const vision = await import('@mediapipe/tasks-vision')
      const fileset = await vision.FilesetResolver.forVisionTasks(
        'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/wasm'
      )
      const landmarker = await vision.FaceLandmarker.createFromOptions(fileset, {
        baseOptions: {
          modelAssetPath:
            'https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task',
          delegate: 'GPU',
        },
        runningMode: 'VIDEO',
        numFaces: 1,
      })
      if (unmountedRef.current) {
        landmarker.close?.()
        return false
      }
      landmarkerRef.current = landmarker
      return true
    } catch {
      return false
    }
  }

  const sampleOnce = async () => {
    const video = videoRef.current
    if (!video || video.readyState < 2 || unmountedRef.current) return

    let event = null
    if (landmarkerRef.current) {
      try {
        const result = landmarkerRef.current.detectForVideo(video, performance.now())
        const lm = result?.faceLandmarks?.[0]
        const parsed = classifyLandmarks(lm)
        event = {
          timestamp_iso: new Date().toISOString(),
          ...parsed,
        }
      } catch {
        // Fallback below
      }
    }

    if (!event) {
      const canvas = document.createElement('canvas')
      canvas.width = 320
      canvas.height = 240
      canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height)
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.7))
      if (blob && !unmountedRef.current) {
        try {
          const fd = new FormData()
          fd.append('file', blob, 'obs.jpg')
          const res = await api.post(`/api/sessions/${sessionId}/frame`, fd)
          event = {
            timestamp_iso: new Date().toISOString(),
            face_detected: Boolean(res.data.face_detected),
            head_orientation: res.data.head_orientation || 'unknown',
            gaze_category: res.data.gaze_category || 'unknown',
          }
        } catch {
          return
        }
      }
    }

    if (event && !unmountedRef.current) {
      setLatestSample(event)
      bufferRef.current.push(event)
      if (bufferRef.current.length >= 3) {
        await flushObservations()
      }
    }
  }

  const startObservationCamera = async () => {
    setError(null)
    if (!navigator.mediaDevices?.getUserMedia) {
      setPermissionStatus('Unsupported')
      setError('Camera is not supported in this browser.')
      setCameraOn(false)
      return
    }
    try {
      await api.post(`/api/sessions/${sessionId}/webcam-consent`, {
        consent_given: true,
        reason: 'HR behavioral webcam monitoring',
      })
      const stream = await navigator.mediaDevices.getUserMedia({ video: true })
      if (unmountedRef.current) {
        stream.getTracks().forEach((t) => t.stop())
        return
      }
      streamRef.current = stream
      const videoTrack = stream.getVideoTracks()[0]
      if (videoTrack) {
        videoTrack.onended = () => {
          setCameraOn(false)
          onCameraStatusChange?.(false)
          setPermissionStatus('Disconnected')
          setError('Webcam disconnected. Reconnect your camera and click Enable Camera.')
        }
      }
      if (videoRef.current) videoRef.current.srcObject = stream
      setPermissionStatus('Active')
      setCameraOn(true)

      if (!landmarkerRef.current) {
        await initBrowserMediaPipe()
      }

      if (intervalRef.current) clearInterval(intervalRef.current)
      if (!unmountedRef.current) {
        intervalRef.current = setInterval(sampleOnce, 1800)
      }
    } catch (err) {
      setCameraOn(false)
      setPermissionStatus('Denied')
      setError(
        `Webcam access is required during this HR question (${err.message}). Please allow camera access and click Enable Camera.`
      )
    }
  }

  useEffect(() => {
    unmountedRef.current = false
    startObservationCamera()
    const handleUnload = () => stopCamera()
    window.addEventListener('pagehide', handleUnload)
    return () => {
      unmountedRef.current = true
      window.removeEventListener('pagehide', handleUnload)
      flushObservations()
      stopCamera()
      if (landmarkerRef.current?.close) {
        try {
          landmarkerRef.current.close()
        } catch {
          // ignore
        }
      }
    }
  }, [sessionId, questionId])

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Eye className="h-4 w-4 text-slate-700" />
          <h2 className="text-sm font-semibold text-slate-900">HR Webcam Preview</h2>
        </div>
        <span
          className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${
            cameraOn ? 'bg-emerald-100 text-emerald-800' : 'bg-red-100 text-red-800'
          }`}
        >
          <span className={`h-1.5 w-1.5 rounded-full ${cameraOn ? 'bg-emerald-600' : 'bg-red-600'}`} />
          {cameraOn ? 'Camera Active' : 'Camera Required'}
        </span>
      </div>

      <div className="mt-2 rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-[11px] leading-relaxed text-slate-600">
        <div className="flex items-center gap-1.5 font-semibold text-slate-800">
          <ShieldCheck className="h-3.5 w-3.5 text-slate-700" />
          HR Question Only
        </div>
        <p className="mt-1">
          Your camera turns on only for this HR question and turns off automatically once submitted, skipped, or timed out. Raw video is never stored.
        </p>
      </div>

      <div className="mt-3 flex items-center justify-between text-xs text-slate-500">
        <span>Status: <strong className="text-slate-800">{permissionStatus}</strong></span>
      </div>

      <video
        ref={videoRef}
        autoPlay
        playsInline
        muted
        className={`mt-3 w-full rounded-lg bg-slate-950 ${cameraOn ? 'block' : 'hidden'}`}
      />

      {error && (
        <div className="mt-3 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-2.5 text-xs text-red-800">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {!cameraOn && (
        <div className="mt-3">
          <button
            type="button"
            onClick={startObservationCamera}
            className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-3 py-2 text-xs font-medium text-white hover:bg-slate-800"
          >
            <Camera className="h-3.5 w-3.5" />
            Enable Camera
          </button>
        </div>
      )}

      {latestSample && cameraOn && (
        <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-[11px] text-slate-700">
          <div>Face Visible: <strong>{latestSample.face_detected ? 'Yes' : 'No'}</strong></div>
          <div>Head Orientation: <strong className="capitalize">{latestSample.head_orientation}</strong></div>
        </div>
      )}
    </div>
  )
})

export default WebcamObserver
