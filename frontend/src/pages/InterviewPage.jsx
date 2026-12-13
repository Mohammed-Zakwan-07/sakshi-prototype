import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Camera, Image as ImageIcon, Mic, Square, Send, Flag } from 'lucide-react'
import { api, extractApiError } from '../api/client'

export default function InterviewPage() {
  const { sessionId } = useParams()
  const navigate = useNavigate()

  const [session, setSession] = useState(null)
  const [currentQuestion, setCurrentQuestion] = useState(null)
  const [answerText, setAnswerText] = useState('')
  const [diagramAnalysis, setDiagramAnalysis] = useState('')
  const [lastEvaluation, setLastEvaluation] = useState(null)
  const [frameStatus, setFrameStatus] = useState(null)
  const [error, setError] = useState(null)

  const [loadingQuestion, setLoadingQuestion] = useState(false)
  const [transcribing, setTranscribing] = useState(false)
  const [analyzingDiagram, setAnalyzingDiagram] = useState(false)
  const [submittingAnswer, setSubmittingAnswer] = useState(false)
  const [finishing, setFinishing] = useState(false)

  const [recording, setRecording] = useState(false)
  const mediaRecorderRef = useRef(null)
  const audioChunksRef = useRef([])

  const [cameraOn, setCameraOn] = useState(false)
  const videoRef = useRef(null)
  const streamRef = useRef(null)

  const loadSession = async () => {
    try {
      const res = await api.get(`/api/sessions/${sessionId}`)
      setSession(res.data)
      if (!currentQuestion) {
        if (res.data.turns?.length === 0 && res.data.analysis?.initial_question) {
          setCurrentQuestion({
            question: res.data.analysis.initial_question,
            topic: res.data.analysis.recommended_topics?.[0] || 'Core Technical',
            difficulty: 'medium',
          })
        } else {
          await fetchNextQuestion()
        }
      }
    } catch (err) {
      setError(extractApiError(err))
    }
  }

  useEffect(() => {
    loadSession()
    return () => {
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((t) => t.stop())
      }
    }
  }, [sessionId])

  const fetchNextQuestion = async () => {
    setLoadingQuestion(true)
    setError(null)
    try {
      const res = await api.post(`/api/sessions/${sessionId}/question`)
      setCurrentQuestion(res.data)
      setAnswerText('')
      setDiagramAnalysis('')
      setLastEvaluation(null)
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setLoadingQuestion(false)
    }
  }

  const startRecording = async () => {
    setError(null)
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const recorder = new MediaRecorder(stream)
      audioChunksRef.current = []
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) audioChunksRef.current.push(e.data)
      }
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop())
        const blob = new Blob(audioChunksRef.current, { type: 'audio/webm' })
        await uploadAudioForTranscription(blob)
      }
      mediaRecorderRef.current = recorder
      recorder.start()
      setRecording(true)
    } catch (err) {
      setError('Microphone access denied or unavailable: ' + err.message)
    }
  }

  const stopRecording = () => {
    if (mediaRecorderRef.current && recording) {
      mediaRecorderRef.current.stop()
      setRecording(false)
    }
  }

  const uploadAudioForTranscription = async (blob) => {
    setTranscribing(true)
    setError(null)
    try {
      const formData = new FormData()
      formData.append('file', blob, 'answer.webm')
      const res = await api.post(`/api/sessions/${sessionId}/transcribe`, formData)
      const transcript = res.data.text
      if (transcript) {
        setAnswerText((prev) => (prev ? `${prev}\n${transcript}` : transcript))
      }
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setTranscribing(false)
    }
  }

  const handleDiagramUpload = async (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    setAnalyzingDiagram(true)
    setError(null)
    try {
      const formData = new FormData()
      formData.append('file', file)
      formData.append('context', currentQuestion?.question || '')
      const res = await api.post(`/api/sessions/${sessionId}/diagram`, formData)
      setDiagramAnalysis(res.data.analysis)
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setAnalyzingDiagram(false)
    }
  }

  const toggleCamera = async () => {
    if (cameraOn) {
      streamRef.current?.getTracks().forEach((t) => t.stop())
      streamRef.current = null
      setCameraOn(false)
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: true })
      streamRef.current = stream
      if (videoRef.current) videoRef.current.srcObject = stream
      setCameraOn(true)
    } catch (err) {
      setError('Camera unavailable: ' + err.message)
    }
  }

  const captureAndAnalyzeFrame = async () => {
    if (!videoRef.current) return
    const canvas = document.createElement('canvas')
    canvas.width = videoRef.current.videoWidth || 640
    canvas.height = videoRef.current.videoHeight || 480
    canvas.getContext('2d').drawImage(videoRef.current, 0, 0, canvas.width, canvas.height)
    canvas.toBlob(async (blob) => {
      if (!blob) return
      try {
        const formData = new FormData()
        formData.append('file', blob, 'frame.jpg')
        const res = await api.post(`/api/sessions/${sessionId}/frame`, formData)
        setFrameStatus(res.data)
      } catch (err) {
        setError(extractApiError(err))
      }
    }, 'image/jpeg')
  }

  const handleSubmitAnswer = async (e) => {
    e.preventDefault()
    if (!currentQuestion || !answerText.trim()) return
    setSubmittingAnswer(true)
    setError(null)
    try {
      const res = await api.post(`/api/sessions/${sessionId}/answer`, {
        question: currentQuestion.question,
        topic: currentQuestion.topic,
        answer_text: answerText.trim(),
        diagram_analysis: diagramAnalysis || null,
      })
      setLastEvaluation(res.data.evaluation)
      const updated = await api.get(`/api/sessions/${sessionId}`)
      setSession(updated.data)
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setSubmittingAnswer(false)
    }
  }

  const handleFinishInterview = async () => {
    setFinishing(true)
    setError(null)
    try {
      await api.post(`/api/sessions/${sessionId}/report`)
      navigate(`/results/${sessionId}`)
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setFinishing(false)
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">
            Live Interview — {session?.candidate_name || 'Candidate'}
          </h1>
          <p className="text-xs text-slate-500">
            Completed Questions: {session?.turns?.length || 0}
          </p>
        </div>

        <button
          onClick={handleFinishInterview}
          disabled={finishing || (session?.turns?.length || 0) === 0}
          className="inline-flex items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
        >
          <Flag className="h-4 w-4" />
          {finishing ? 'Generating Final Report...' : 'Finish & Generate Report'}
        </button>
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <div className="flex items-center justify-between">
              <span className="rounded bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                {currentQuestion?.topic || 'Question'}
              </span>
              <button
                onClick={fetchNextQuestion}
                disabled={loadingQuestion}
                className="text-xs font-medium text-slate-600 hover:underline"
              >
                {loadingQuestion ? 'Generating...' : 'Skip / Next Question'}
              </button>
            </div>
            <p className="mt-3 text-base font-medium text-slate-900">
              {loadingQuestion ? 'Generating next question via Colab...' : currentQuestion?.question}
            </p>
          </div>

          <form onSubmit={handleSubmitAnswer} className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="text-sm font-medium text-slate-800">Your Answer</label>
              <div className="flex items-center gap-2">
                {!recording ? (
                  <button
                    type="button"
                    onClick={startRecording}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <Mic className="h-3.5 w-3.5 text-red-600" />
                    Record Voice
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={stopRecording}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-red-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-red-700"
                  >
                    <Square className="h-3.5 w-3.5" />
                    Stop Recording
                  </button>
                )}

                <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50">
                  <ImageIcon className="h-3.5 w-3.5" />
                  {analyzingDiagram ? 'Analyzing Diagram...' : 'Upload Diagram'}
                  <input type="file" accept="image/*" className="hidden" onChange={handleDiagramUpload} />
                </label>
              </div>
            </div>

            {transcribing && (
              <p className="mt-2 text-xs text-slate-500">Transcribing audio via Colab Faster-Whisper...</p>
            )}

            <textarea
              rows={6}
              value={answerText}
              onChange={(e) => setAnswerText(e.target.value)}
              placeholder="Type your answer or use Record Voice..."
              className="mt-3 w-full rounded-lg border border-slate-300 p-3 text-sm focus:border-slate-900 focus:outline-none"
            />

            {diagramAnalysis && (
              <div className="mt-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-700">
                <strong className="block text-slate-900">Diagram Analysis (Qwen2.5-VL):</strong>
                {diagramAnalysis}
              </div>
            )}

            <div className="mt-4 flex items-center gap-3">
              <button
                type="submit"
                disabled={submittingAnswer || !answerText.trim()}
                className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                <Send className="h-4 w-4" />
                {submittingAnswer ? 'Evaluating...' : 'Submit Answer'}
              </button>
              {lastEvaluation && (
                <button
                  type="button"
                  onClick={fetchNextQuestion}
                  className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
                >
                  Next Question
                </button>
              )}
            </div>
          </form>

          {lastEvaluation && (
            <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-5 text-sm">
              <div className="font-semibold text-emerald-900">
                Evaluation Score: {lastEvaluation.score}/10
              </div>
              <p className="mt-1 text-emerald-800">{lastEvaluation.feedback}</p>
            </div>
          )}
        </div>

        <div className="space-y-4">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900">Optional Webcam Check</h2>
              <button
                type="button"
                onClick={toggleCamera}
                className="inline-flex items-center gap-1 rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <Camera className="h-3.5 w-3.5" />
                {cameraOn ? 'Turn Off' : 'Turn On'}
              </button>
            </div>
            <p className="mt-1 text-xs text-slate-500">
              Frames are sent to Colab MediaPipe remotely (zero local models).
            </p>
            <video
              ref={videoRef}
              autoPlay
              playsInline
              muted
              className={`mt-3 w-full rounded-lg bg-slate-900 ${cameraOn ? 'block' : 'hidden'}`}
            />
            {cameraOn && (
              <button
                type="button"
                onClick={captureAndAnalyzeFrame}
                className="mt-3 w-full rounded-lg border border-slate-300 bg-white py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Analyze Current Frame
              </button>
            )}
            {frameStatus && (
              <div className="mt-2 rounded bg-slate-50 p-2 text-xs text-slate-700">
                {frameStatus.engagement_note}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
