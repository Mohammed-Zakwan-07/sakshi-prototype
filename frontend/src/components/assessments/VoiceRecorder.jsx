import { useEffect, useRef, useState } from 'react'
import { Mic, Square, RotateCcw, Send, AlertCircle, Volume2, Camera } from 'lucide-react'
import { api, extractApiError } from '../../api/client'

function formatTimer(seconds) {
  const m = String(Math.floor(seconds / 60)).padStart(2, '0')
  const s = String(seconds % 60).padStart(2, '0')
  return `${m}:${s}`
}

export default function VoiceRecorder({
  sessionId,
  question,
  initialDraft,
  onDraftChange,
  cameraActive,
  submitting,
  onSubmit,
}) {
  const [micPermission, setMicPermission] = useState('unknown')
  const [recording, setRecording] = useState(false)
  const [elapsedSec, setElapsedSec] = useState(initialDraft?.audio_duration_seconds || 0)
  const [audioBlob, setAudioBlob] = useState(null)
  const [audioUrl, setAudioUrl] = useState(null)
  const [transcribing, setTranscribing] = useState(false)
  const [transcript, setTranscript] = useState(initialDraft?.transcript || '')
  const [error, setError] = useState(null)

  const mediaRecorderRef = useRef(null)
  const streamRef = useRef(null)
  const chunksRef = useRef([])
  const timerRef = useRef(null)
  const canvasRef = useRef(null)
  const animFrameRef = useRef(null)
  const audioCtxRef = useRef(null)

  const cleanupAudio = () => {
    if (timerRef.current) clearInterval(timerRef.current)
    if (animFrameRef.current) cancelAnimationFrame(animFrameRef.current)
    if (mediaRecorderRef.current && mediaRecorderRef.current.state === 'recording') {
      try {
        mediaRecorderRef.current.onstop = null
        mediaRecorderRef.current.stop()
      } catch {
        // ignore
      }
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop())
      streamRef.current = null
    }
    if (audioCtxRef.current) {
      audioCtxRef.current.close().catch(() => {})
      audioCtxRef.current = null
    }
  }

  useEffect(() => {
    cleanupAudio()
    setRecording(false)
    setAudioBlob(null)
    if (audioUrl) URL.revokeObjectURL(audioUrl)
    setAudioUrl(null)
    setTranscript(initialDraft?.transcript || '')
    setElapsedSec(initialDraft?.audio_duration_seconds || 0)
    setError(null)
    return () => {
      cleanupAudio()
    }
  }, [question.question_id])

  useEffect(() => {
    return () => {
      if (audioUrl) URL.revokeObjectURL(audioUrl)
    }
  }, [audioUrl])

  const resetRecording = () => {
    cleanupAudio()
    setRecording(false)
    setElapsedSec(0)
    setAudioBlob(null)
    if (audioUrl) URL.revokeObjectURL(audioUrl)
    setAudioUrl(null)
    setTranscript('')
    setError(null)
    onDraftChange?.({ transcript: '', audio_duration_seconds: 0 })
  }

  const drawWaveform = (analyser) => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    const bufferLength = analyser.frequencyBinCount
    const dataArray = new Uint8Array(bufferLength)

    const render = () => {
      animFrameRef.current = requestAnimationFrame(render)
      analyser.getByteTimeDomainData(dataArray)
      ctx.fillStyle = '#f8fafc'
      ctx.fillRect(0, 0, canvas.width, canvas.height)
      ctx.lineWidth = 2
      ctx.strokeStyle = '#0f172a'
      ctx.beginPath()
      const sliceWidth = canvas.width / bufferLength
      let x = 0
      for (let i = 0; i < bufferLength; i++) {
        const v = dataArray[i] / 128.0
        const y = (v * canvas.height) / 2
        if (i === 0) ctx.moveTo(x, y)
        else ctx.lineTo(x, y)
        x += sliceWidth
      }
      ctx.lineTo(canvas.width, canvas.height / 2)
      ctx.stroke()
    }
    render()
  }

  const startRecording = async () => {
    setError(null)
    if (!cameraActive) {
      setError('Please enable your webcam in the monitoring panel before recording your HR response.')
      return
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      setMicPermission('unsupported')
      setError('Audio recording is not supported in this browser.')
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      setMicPermission('granted')
      streamRef.current = stream
      const audioTrack = stream.getAudioTracks()[0]
      if (audioTrack) {
        audioTrack.onended = () => {
          setError('Microphone disconnected during recording. Please reconnect and record again.')
          if (mediaRecorderRef.current?.state === 'recording') {
            mediaRecorderRef.current.stop()
          }
          setRecording(false)
        }
      }

      const audioCtx = new (window.AudioContext || window.webkitAudioContext)()
      audioCtxRef.current = audioCtx
      const source = audioCtx.createMediaStreamSource(stream)
      const analyser = audioCtx.createAnalyser()
      analyser.fftSize = 256
      source.connect(analyser)
      drawWaveform(analyser)

      const recorder = new MediaRecorder(stream)
      chunksRef.current = []
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data)
      }
      recorder.onerror = () => {
        setError('Recording was interrupted due to a microphone or browser error.')
        cleanupAudio()
        setRecording(false)
      }
      recorder.onstop = async () => {
        cleanupAudio()
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || 'audio/webm' })
        if (blob.size === 0) {
          setError('Recorded audio was empty. Please check your microphone and try again.')
          return
        }
        setAudioBlob(blob)
        const url = URL.createObjectURL(blob)
        setAudioUrl(url)
        await transcribeRecording(blob)
      }

      mediaRecorderRef.current = recorder
      recorder.start()
      setRecording(true)
      setElapsedSec(0)
      timerRef.current = setInterval(() => {
        setElapsedSec((prev) => prev + 1)
      }, 1000)
    } catch (err) {
      setMicPermission('denied')
      setError(
        `Microphone permission denied or unavailable (${err.message}). Please allow microphone access in your browser settings.`
      )
    }
  }

  const stopRecording = () => {
    if (mediaRecorderRef.current && recording) {
      mediaRecorderRef.current.stop()
      setRecording(false)
    }
  }

  const transcribeRecording = async (blob) => {
    setTranscribing(true)
    setError(null)
    try {
      const mime = (blob.type || 'audio/webm').toLowerCase()
      const ext = mime.includes('mp4')
        ? 'mp4'
        : mime.includes('ogg')
        ? 'ogg'
        : mime.includes('wav')
        ? 'wav'
        : 'webm'
      const formData = new FormData()
      formData.append('file', blob, `hr_answer.${ext}`)
      const res = await api.post(
        `/api/sessions/${sessionId}/questions/${question.question_id}/audio`,
        formData
      )
      const txt = res.data.text || ''
      setTranscript(txt)
      onDraftChange?.({
        transcript: txt,
        audio_duration_seconds: res.data.duration_seconds ?? elapsedSec,
      })
      if (!txt.trim()) {
        setError('No speech was detected in the recording. Silent recordings cannot be submitted—please record your spoken answer clearly.')
      }
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setTranscribing(false)
    }
  }

  const hasSpokenWords = Boolean(transcript.trim() && /\w+/.test(transcript))

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!cameraActive) {
      setError('Active webcam is mandatory to submit this HR & Behavioural response.')
      return
    }
    if (!hasSpokenWords) {
      setError('A valid spoken recording with detected speech is required before submitting.')
      return
    }
    await onSubmit({
      question_id: question.question_id,
      assessment_type: 'hr_behavioral',
      input_type: 'voice',
      transcript: transcript.trim(),
      audio_duration_seconds: elapsedSec,
      webcam_active: true,
    })
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">Mandatory Voice &amp; Camera Response</h3>
            <p className="text-xs text-slate-500">
              Keep your webcam active and speak your answer clearly into your microphone.
            </p>
          </div>
          <div className="flex items-center gap-2">
            {recording && (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-red-100 px-3 py-1 text-xs font-semibold text-red-700">
                <span className="h-2 w-2 animate-pulse rounded-full bg-red-600" />
                REC {formatTimer(elapsedSec)}
              </span>
            )}
            {!recording && audioBlob && (
              <span className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700">
                Duration: {formatTimer(elapsedSec)}
              </span>
            )}
          </div>
        </div>

        {!cameraActive && (
          <div className="mt-3 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
            <Camera className="mt-0.5 h-4 w-4 shrink-0" />
            <span>
              Webcam is currently inactive. Enable your camera in the monitoring panel to record and submit this mandatory HR question.
            </span>
          </div>
        )}

        {micPermission === 'denied' && (
          <div className="mt-3 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>
              Microphone access is blocked. Enable microphone permission for this site and click Start Recording again.
            </span>
          </div>
        )}

        <div className="mt-4 overflow-hidden rounded-lg border border-slate-200 bg-slate-50 p-3">
          <canvas
            ref={canvasRef}
            width={600}
            height={72}
            className="h-16 w-full rounded bg-slate-50"
          />
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-3">
          {!recording ? (
            <button
              type="button"
              onClick={startRecording}
              disabled={transcribing || submitting || !cameraActive}
              className="inline-flex items-center gap-2 rounded-lg bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-700 disabled:opacity-50"
            >
              <Mic className="h-4 w-4" />
              {audioBlob || transcript ? 'Record Again' : 'Start Recording'}
            </button>
          ) : (
            <button
              type="button"
              onClick={stopRecording}
              className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
            >
              <Square className="h-4 w-4" />
              Stop Recording
            </button>
          )}

          {audioBlob && !recording && !hasSpokenWords && (
            <button
              type="button"
              onClick={() => transcribeRecording(audioBlob)}
              disabled={transcribing || submitting}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
            >
              Retry Transcription
            </button>
          )}

          {(audioBlob || transcript) && !recording && (
            <button
              type="button"
              onClick={resetRecording}
              disabled={transcribing || submitting}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Clear Audio
            </button>
          )}
        </div>

        {audioUrl && (
          <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-slate-700">
              <Volume2 className="h-3.5 w-3.5" />
              Playback Preview
            </div>
            <audio controls src={audioUrl} className="w-full" />
          </div>
        )}

        {transcribing && (
          <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
            Transcribing spoken response...
          </div>
        )}

        {error && (
          <div className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
            {error}
          </div>
        )}

        {transcript && (
          <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50 p-3.5">
            <div className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Transcribed Response (Read-Only)
            </div>
            <p className="mt-1.5 whitespace-pre-wrap text-sm leading-relaxed text-slate-800">
              {transcript}
            </p>
          </div>
        )}

        <div className="mt-5 flex justify-end">
          <button
            type="submit"
            disabled={submitting || transcribing || recording || !hasSpokenWords || !cameraActive}
            className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
            {submitting ? 'Submitting Response...' : 'Submit Answer'}
          </button>
        </div>
      </div>
    </form>
  )
}
