import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  ArrowRight,
  Camera,
  CheckCircle2,
  Mic,
  AlertCircle,
  Clock,
  Eye,
  ShieldAlert,
} from 'lucide-react'
import { api, extractApiError, generatePlanSectionWise } from '../api/client'

export default function InstructionsPage() {
  const navigate = useNavigate()
  const videoRef = useRef(null)
  const streamRef = useRef(null)
  const audioCtxRef = useRef(null)
  const animRef = useRef(null)

  const [checking, setChecking] = useState(false)
  const [cameraReady, setCameraReady] = useState(false)
  const [micReady, setMicReady] = useState(false)
  const [micLevel, setMicLevel] = useState(0)
  const [deviceError, setDeviceError] = useState(null)
  const [starting, setStarting] = useState(false)
  const [startProgress, setStartProgress] = useState('')
  const [startError, setStartError] = useState(null)

  const stopDevicePreview = () => {
    if (animRef.current) {
      cancelAnimationFrame(animRef.current)
      animRef.current = null
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop())
      streamRef.current = null
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null
    }
    if (audioCtxRef.current) {
      audioCtxRef.current.close().catch(() => {})
      audioCtxRef.current = null
    }
  }

  useEffect(() => {
    return () => stopDevicePreview()
  }, [])

  const runDeviceCheck = async () => {
    stopDevicePreview()
    setChecking(true)
    setCameraReady(false)
    setMicReady(false)
    setDeviceError(null)

    if (!navigator.mediaDevices?.getUserMedia) {
      setDeviceError('Your browser does not support camera and microphone capture. Please use Chrome, Edge, or Firefox.')
      setChecking(false)
      return
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: true })
      streamRef.current = stream

      const videoTrack = stream.getVideoTracks()[0]
      const audioTrack = stream.getAudioTracks()[0]

      if (!videoTrack || videoTrack.readyState !== 'live') {
        throw new Error('No active webcam detected.')
      }
      if (!audioTrack || audioTrack.readyState !== 'live') {
        throw new Error('No active microphone detected.')
      }

      videoTrack.onended = () => {
        setCameraReady(false)
        setDeviceError('Webcam disconnected. Reconnect your camera and run the device check again.')
      }
      audioTrack.onended = () => {
        setMicReady(false)
        setDeviceError('Microphone disconnected. Reconnect your microphone and run the device check again.')
      }

      if (videoRef.current) {
        videoRef.current.srcObject = stream
      }

      const AudioCtx = window.AudioContext || window.webkitAudioContext
      if (AudioCtx) {
        const ctx = new AudioCtx()
        audioCtxRef.current = ctx
        const src = ctx.createMediaStreamSource(stream)
        const analyser = ctx.createAnalyser()
        analyser.fftSize = 256
        src.connect(analyser)
        const data = new Uint8Array(analyser.frequencyBinCount)
        const tick = () => {
          analyser.getByteFrequencyData(data)
          const avg = data.reduce((acc, v) => acc + v, 0) / data.length
          setMicLevel(Math.min(100, Math.round((avg / 128) * 100)))
          animRef.current = requestAnimationFrame(tick)
        }
        tick()
      }

      setCameraReady(true)
      setMicReady(true)
    } catch (err) {
      stopDevicePreview()
      const msg =
        err?.name === 'NotAllowedError'
          ? 'Camera or microphone permission was denied. Allow both in browser site settings and retry.'
          : err?.name === 'NotFoundError'
          ? 'Required webcam or microphone was not found. Connect both devices and retry.'
          : `Device check failed (${err.message || err}).`
      setDeviceError(msg)
    } finally {
      setChecking(false)
    }
  }

  const handleBeginInterview = async () => {
    if (!cameraReady || !micReady) return
    setStarting(true)
    setStartError(null)
    setStartProgress('Initialising your interview session...')
    try {
      stopDevicePreview()
      const startRes = await api.post('/api/candidate/start')
      const { session_id, has_plan } = startRes.data

      // Record mandatory webcam consent automatically once verified
      await api.post(`/api/sessions/${session_id}/webcam-consent`, {
        consent_given: true,
        reason: 'Verified mandatory interview webcam check',
      })

      if (!has_plan) {
        const cfgRes = await api.get('/api/config')
        await generatePlanSectionWise(
          session_id,
          {
            section_order: cfgRes.data?.section_order,
            section_counts: cfgRes.data?.section_counts,
            difficulty: cfgRes.data?.default_difficulty || 'medium',
          },
          setStartProgress
        )
      }
      navigate(`/interview/${session_id}`)
    } catch (err) {
      setStartError(extractApiError(err))
      setCameraReady(false)
      setMicReady(false)
    } finally {
      setStarting(false)
      setStartProgress('')
    }
  }

  const devicesVerified = cameraReady && micReady

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-900">Pre-Interview Instructions & Device Check</h1>
        <p className="mt-1 text-sm text-slate-600">
          Review the rules below and verify your webcam and microphone before starting.
        </p>

        <div className="mt-6 grid gap-4 md:grid-cols-2">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs leading-relaxed text-slate-700">
            <h2 className="font-semibold text-slate-900">1. Four Assessment Sections</h2>
            <ul className="mt-2 list-disc space-y-1 pl-4">
              <li><strong>Coding:</strong> Python code submission evaluated via AI review.</li>
              <li><strong>HR &amp; Behavioural:</strong> Spoken voice answer with live webcam.</li>
              <li><strong>System Architecture:</strong> Interactive diagram drawing canvas.</li>
              <li><strong>Written Expression:</strong> Structured written response.</li>
            </ul>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs leading-relaxed text-slate-700">
            <h2 className="flex items-center gap-1.5 font-semibold text-slate-900">
              <Clock className="h-3.5 w-3.5" /> 2. Question Timers &amp; Submission Rules
            </h2>
            <ul className="mt-2 list-disc space-y-1 pl-4">
              <li>Each question has a server-enforced countdown timer (MM:SS).</li>
              <li>Refreshing the page does not reset your remaining time.</li>
              <li>You may skip a question, or let expired timers auto-finalise.</li>
              <li>Answers cannot be changed after submission. Results appear only after completion.</li>
            </ul>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs leading-relaxed text-slate-700">
            <h2 className="flex items-center gap-1.5 font-semibold text-slate-900">
              <Camera className="h-3.5 w-3.5" /> 3. HR-Only Camera &amp; Microphone
            </h2>
            <p className="mt-2">
              Your webcam and microphone are required <strong>only during the HR &amp; Behavioural voice question</strong> and automatically turn off immediately after you submit, skip, or exit that question. Camera observations remain strictly separate from answer scores.
            </p>
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs leading-relaxed text-slate-700">
            <h2 className="flex items-center gap-1.5 font-semibold text-slate-900">
              <ShieldAlert className="h-3.5 w-3.5" /> 4. Browser Focus &amp; Completion
            </h2>
            <p className="mt-2">
              Leaving or switching the active interview tab is logged and included in the activity summary. Complete all four sections to unlock your final report.
            </p>
          </div>
        </div>
      </div>

      {/* Mandatory Device Check */}
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Device Verification</h2>
            <p className="text-xs text-slate-500">
              Both webcam and microphone must be active before entering the assessment.
            </p>
          </div>

          <button
            type="button"
            onClick={runDeviceCheck}
            disabled={checking || starting}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-50 disabled:opacity-50"
          >
            <Eye className="h-3.5 w-3.5" />
            {checking ? 'Checking Devices...' : devicesVerified ? 'Re-verify Devices' : 'Verify Camera & Microphone'}
          </button>
        </div>

        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <div className="rounded-lg border border-slate-200 bg-slate-50 p-4">
            <div className="flex items-center justify-between text-xs font-medium">
              <span className="inline-flex items-center gap-1.5 text-slate-800">
                <Camera className="h-4 w-4" /> Webcam Status
              </span>
              <span className={cameraReady ? 'text-emerald-700' : 'text-slate-500'}>
                {cameraReady ? 'Connected' : 'Not Verified'}
              </span>
            </div>
            <video
              ref={videoRef}
              autoPlay
              playsInline
              muted
              className={`mt-3 h-40 w-full rounded bg-slate-950 object-cover ${
                cameraReady ? 'block' : 'hidden'
              }`}
            />
            {!cameraReady && (
              <div className="mt-3 flex h-40 items-center justify-center rounded border border-dashed border-slate-300 text-xs text-slate-500">
                Camera preview will appear after verification
              </div>
            )}
          </div>

          <div className="flex flex-col justify-between rounded-lg border border-slate-200 bg-slate-50 p-4">
            <div>
              <div className="flex items-center justify-between text-xs font-medium">
                <span className="inline-flex items-center gap-1.5 text-slate-800">
                  <Mic className="h-4 w-4" /> Microphone Status
                </span>
                <span className={micReady ? 'text-emerald-700' : 'text-slate-500'}>
                  {micReady ? 'Connected' : 'Not Verified'}
                </span>
              </div>
              <p className="mt-2 text-xs text-slate-600">
                Speak briefly after enabling permissions to confirm microphone input activity.
              </p>
              <div className="mt-4">
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-200">
                  <div
                    className="h-full bg-emerald-600 transition-all duration-100"
                    style={{ width: `${micReady ? Math.max(6, micLevel) : 0}%` }}
                  />
                </div>
                <div className="mt-1 text-[11px] text-slate-500">
                  Input level: {micReady ? `${micLevel}%` : 'Inactive'}
                </div>
              </div>
            </div>

            {devicesVerified && (
              <div className="mt-4 flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-2.5 text-xs font-medium text-emerald-800">
                <CheckCircle2 className="h-4 w-4 shrink-0" />
                Camera and microphone verified. You may begin the assessment.
              </div>
            )}
          </div>
        </div>

        {deviceError && (
          <div className="mt-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{deviceError}</span>
          </div>
        )}

        {startError && (
          <div className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
            {startError}
          </div>
        )}

        <div className="mt-6 flex justify-end">
          <button
            type="button"
            onClick={handleBeginInterview}
            disabled={!devicesVerified || starting}
            className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {starting ? startProgress || 'Preparing Interview...' : 'Begin Assessment'}
            <ArrowRight className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  )
}
