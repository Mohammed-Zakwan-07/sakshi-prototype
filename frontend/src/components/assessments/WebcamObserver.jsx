import { useEffect, useRef, useState } from 'react'
import { Camera, CameraOff, ShieldCheck, Trash2, Eye } from 'lucide-react'
import { api, extractApiError } from '../../api/client'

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

export default function WebcamObserver({
  sessionId,
  questionId,
  initialConsent,
  initialObservations,
  onConsentChange,
}) {
  const [consentState, setConsentState] = useState(
    initialConsent ? (initialConsent.consent_given ? 'granted' : 'declined') : 'pending'
  )
  const [permissionStatus, setPermissionStatus] = useState('Not Requested')
  const [cameraOn, setCameraOn] = useState(false)
  const [trackerMode, setTrackerMode] = useState('initializing')
  const [latestSample, setLatestSample] = useState(null)
  const [summary, setSummary] = useState(initialObservations || null)
  const [error, setError] = useState(null)

  const videoRef = useRef(null)
  const streamRef = useRef(null)
  const landmarkerRef = useRef(null)
  const intervalRef = useRef(null)
  const bufferRef = useRef([])

  const stopCamera = () => {
    if (intervalRef.current) {
      clearInterval(intervalRef.current)
      intervalRef.current = null
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop())
      streamRef.current = null
    }
    setCameraOn(false)
  }

  useEffect(() => {
    return () => {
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
  }, [])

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
      landmarkerRef.current = landmarker
      setTrackerMode('browser-mediapipe')
      return true
    } catch {
      setTrackerMode('colab-mediapipe-fallback')
      return false
    }
  }

  const flushObservations = async () => {
    if (bufferRef.current.length === 0) return
    const batch = [...bufferRef.current]
    bufferRef.current = []
    try {
      const res = await api.post(`/api/sessions/${sessionId}/observations`, {
        question_id: questionId,
        events: batch,
      })
      setSummary(res.data)
    } catch {
      // Do not interrupt spoken assessment if telemetry flush fails transiently
    }
  }

  const sampleOnce = async () => {
    const video = videoRef.current
    if (!video || video.readyState < 2) return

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
        // Fallback below if local inference fails
      }
    }

    if (!event) {
      const canvas = document.createElement('canvas')
      canvas.width = 320
      canvas.height = 240
      canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height)
      const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.7))
      if (blob) {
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

    if (event) {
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
      return
    }
    try {
      await api.post(`/api/sessions/${sessionId}/webcam-consent`, {
        consent_given: true,
      })
      setConsentState('granted')
      onConsentChange?.(true)

      const stream = await navigator.mediaDevices.getUserMedia({ video: true })
      streamRef.current = stream
      if (videoRef.current) videoRef.current.srcObject = stream
      setPermissionStatus('Granted')
      setCameraOn(true)

      if (!landmarkerRef.current) {
        await initBrowserMediaPipe()
      }

      if (intervalRef.current) clearInterval(intervalRef.current)
      intervalRef.current = setInterval(sampleOnce, 1800)
    } catch (err) {
      setPermissionStatus('Denied')
      setError(`Camera permission denied or unavailable (${err.message}). You may continue without webcam observation.`)
    }
  }

  const declineCamera = async () => {
    stopCamera()
    setConsentState('declined')
    setPermissionStatus('Declined')
    setLatestSample(null)
    setSummary(null)
    try {
      await api.post(`/api/sessions/${sessionId}/webcam-consent`, {
        consent_given: false,
        reason: 'Candidate declined optional webcam observation',
      })
      onConsentChange?.(false)
    } catch (err) {
      setError(extractApiError(err))
    }
  }

  const deleteObservations = async () => {
    stopCamera()
    bufferRef.current = []
    setLatestSample(null)
    setSummary(null)
    try {
      await api.delete(`/api/sessions/${sessionId}/observations`)
      await api.post(`/api/sessions/${sessionId}/webcam-consent`, {
        consent_given: false,
        reason: 'Candidate deleted observations',
      })
      setConsentState('declined')
      onConsentChange?.(false)
    } catch (err) {
      setError(extractApiError(err))
    }
  }

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Eye className="h-4 w-4 text-slate-700" />
          <h2 className="text-sm font-semibold text-slate-900">Webcam Monitoring (Mandatory)</h2>
        </div>
        <span
          className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${
            cameraOn ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 text-slate-600'
          }`}
        >
          <span className={`h-1.5 w-1.5 rounded-full ${cameraOn ? 'bg-emerald-600' : 'bg-slate-400'}`} />
          {cameraOn ? 'Camera Active' : 'Camera Off'}
        </span>
      </div>

      <div className="mt-2 rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-[11px] leading-relaxed text-slate-600">
        <div className="flex items-center gap-1.5 font-semibold text-slate-800">
          <ShieldCheck className="h-3.5 w-3.5 text-slate-700" />
          Monitoring & Non-Scoring Notice
        </div>
        <p className="mt-1">
          Camera presence and head orientation are monitored throughout the interview via MediaPipe. Raw frames are never stored, and observations <strong>never affect your answer scores or infer honesty</strong>.
        </p>
      </div>

      <div className="mt-3 flex items-center justify-between text-xs text-slate-500">
        <span>Permission: <strong className="text-slate-800">{permissionStatus}</strong></span>
        {cameraOn && (
          <span className="text-[11px]">
            Mode: {trackerMode === 'browser-mediapipe' ? 'Local Browser MediaPipe' : 'Colab MediaPipe'}
          </span>
        )}
      </div>

      <video
        ref={videoRef}
        autoPlay
        playsInline
        muted
        className={`mt-3 w-full rounded-lg bg-slate-950 ${cameraOn ? 'block' : 'hidden'}`}
      />

      {error && (
        <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-900">
          {error}
        </div>
      )}

      <div className="mt-3 flex flex-wrap gap-2">
        {!cameraOn ? (
          <button
            type="button"
            onClick={startObservationCamera}
            className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
          >
            <Camera className="h-3.5 w-3.5" />
            Enable Observation Camera
          </button>
        ) : (
          <button
            type="button"
            onClick={() => {
              flushObservations()
              stopCamera()
            }}
            className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <CameraOff className="h-3.5 w-3.5" />
            Pause Camera
          </button>
        )}

        {consentState !== 'declined' && (
          <button
            type="button"
            onClick={declineCamera}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Decline
          </button>
        )}
      </div>

      {consentState === 'declined' && (
        <p className="mt-2.5 text-xs text-slate-500">
          Camera observation declined. You can complete the full spoken interview normally.
        </p>
      )}

      {latestSample && cameraOn && (
        <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-[11px] text-slate-700">
          <div>Face Visible: <strong>{latestSample.face_detected ? 'Yes' : 'No'}</strong></div>
          <div>Head Orientation: <strong className="capitalize">{latestSample.head_orientation}</strong></div>
          <div>Approx. Gaze: <strong className="capitalize">{latestSample.gaze_category}</strong></div>
        </div>
      )}

      {summary && summary.total_samples > 0 && (
        <div className="mt-3 space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-[11px] text-slate-700">
          <div className="font-semibold text-slate-900">Collected Neutral Summary</div>
          <ul className="list-disc space-y-0.5 pl-4">
            {(summary.neutral_observations || []).map((obs, idx) => (
              <li key={idx}>{obs}</li>
            ))}
          </ul>
          <button
            type="button"
            onClick={deleteObservations}
            className="inline-flex items-center gap-1 text-red-700 hover:underline"
          >
            <Trash2 className="h-3 w-3" />
            Delete Webcam Observations
          </button>
        </div>
      )}
    </div>
  )
}
