import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import {
  Flag,
  CheckCircle2,
  AlertTriangle,
  ArrowRight,
  RefreshCw,
  Clock,
  ShieldAlert,
  SkipForward,
} from 'lucide-react'
import { api, extractApiError, generatePlanSectionWise, getAuthToken } from '../api/client'
import CodeEditor from '../components/assessments/CodeEditor'
import VoiceRecorder from '../components/assessments/VoiceRecorder'
import DiagramCanvas from '../components/assessments/DiagramCanvas'
import WritingEditor from '../components/assessments/WritingEditor'
import WebcamObserver from '../components/assessments/WebcamObserver'

const ASSESSMENT_META = {
  coding: {
    title: 'Coding Assessment',
    badge: 'Python Code Editor',
  },
  hr_behavioral: {
    title: 'HR & Behavioural Assessment',
    badge: 'Mandatory Voice & Camera Response',
  },
  architecture: {
    title: 'System Architecture',
    badge: 'Diagram Canvas',
  },
  written_expression: {
    title: 'Written Expression',
    badge: 'Written Response Editor',
  },
}

function formatCountdown(totalSeconds) {
  const clamped = Math.max(0, Math.floor(totalSeconds))
  const m = String(Math.floor(clamped / 60)).padStart(2, '0')
  const s = String(clamped % 60).padStart(2, '0')
  return `${m}:${s}`
}

export default function InterviewPage() {
  const { sessionId } = useParams()
  const navigate = useNavigate()

  const [session, setSession] = useState(null)
  const [questionState, setQuestionState] = useState(null)
  const [statusNotice, setStatusNotice] = useState(null)
  const [tabWarning, setTabWarning] = useState(null)
  const [cameraActive, setCameraActive] = useState(false)
  const [remainingSeconds, setRemainingSeconds] = useState(null)
  const [loading, setLoading] = useState(true)
  const [generatingPlan, setGeneratingPlan] = useState(false)
  const [planProgress, setPlanProgress] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [skipping, setSkipping] = useState(false)
  const [skipConfirmOpen, setSkipConfirmOpen] = useState(false)
  const [finishing, setFinishing] = useState(false)
  const [error, setError] = useState(null)

  const webcamRef = useRef(null)
  const clockOffsetMsRef = useRef(0)
  const timedOutQidRef = useRef(null)
  const draftRef = useRef({})
  const draftTimerRef = useRef(null)
  const awayStartMsRef = useRef(null)
  const lastLeaveSentAtRef = useRef(0)
  const currentQidRef = useRef(null)
  const isCompleteRef = useRef(false)

  const loadInterviewState = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const sessRes = await api.get(`/api/sessions/${sessionId}`)
      setSession(sessRes.data)

      if (!sessRes.data.interview_plan) {
        setQuestionState(null)
        return
      }

      const qRes = await api.get(`/api/sessions/${sessionId}/current-question`)
      setQuestionState(qRes.data)
      draftRef.current = qRes.data.draft || {}

      if (qRes.data.question_timing?.server_now_iso && qRes.data.question_timing?.deadline_at) {
        clockOffsetMsRef.current =
          Date.parse(qRes.data.question_timing.server_now_iso) - Date.now()
        const rem = Math.max(
          0,
          Math.ceil(
            (Date.parse(qRes.data.question_timing.deadline_at) -
              (Date.now() + clockOffsetMsRef.current)) /
              1000
          )
        )
        setRemainingSeconds(rem)
      } else {
        setRemainingSeconds(null)
      }
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setLoading(false)
    }
  }, [sessionId])

  useEffect(() => {
    loadInterviewState()
  }, [loadInterviewState])

  useEffect(() => {
    currentQidRef.current = questionState?.current_question?.question_id || null
    isCompleteRef.current = Boolean(questionState?.is_interview_complete)
  }, [questionState])

  // Browser tab-switching and window focus monitoring (persisted across refreshes)
  useEffect(() => {
    if (!sessionId) return
    const storageKey = `sakshi_away_${sessionId}`

    const postMonitoringEvents = async (events) => {
      try {
        await api.post(`/api/sessions/${sessionId}/monitoring`, { events })
      } catch {
        // Retry silently on next event
      }
    }

    // Check if returning from a refresh while tab was previously recorded away
    try {
      const savedAway = sessionStorage.getItem(storageKey)
      if (savedAway) {
        const startMs = Number(savedAway)
        sessionStorage.removeItem(storageKey)
        if (startMs > 0 && !isCompleteRef.current) {
          const awaySec = Math.max(0.5, Number(((Date.now() - startMs) / 1000).toFixed(1)))
          setTabWarning(
            'Your interview tab was inactive. This event has been recorded. Please remain on the interview screen until completion.'
          )
          postMonitoringEvents([
            {
              event_id: `ret_${startMs}_${Date.now()}`,
              event_type: 'returned',
              timestamp_iso: new Date().toISOString(),
              duration_away_seconds: awaySec,
              question_id: currentQidRef.current,
            },
          ])
        }
      }
    } catch {
      // ignore storage errors
    }

    const recordDeparture = (eventType) => {
      if (isCompleteRef.current) return
      const now = Date.now()
      // Deduplicate visibilitychange + blur firing simultaneously
      if (awayStartMsRef.current !== null || now - lastLeaveSentAtRef.current < 800) {
        return
      }
      awayStartMsRef.current = now
      lastLeaveSentAtRef.current = now
      try {
        sessionStorage.setItem(storageKey, String(now))
      } catch {
        // ignore
      }
      postMonitoringEvents([
        {
          event_id: `dep_${now}`,
          event_type: eventType,
          timestamp_iso: new Date(now).toISOString(),
          question_id: currentQidRef.current,
        },
      ])
    }

    const recordReturn = () => {
      if (awayStartMsRef.current === null) return
      const startMs = awayStartMsRef.current
      awayStartMsRef.current = null
      try {
        sessionStorage.removeItem(storageKey)
      } catch {
        // ignore
      }
      if (isCompleteRef.current) return
      const now = Date.now()
      const awaySec = Math.max(0.5, Number(((now - startMs) / 1000).toFixed(1)))
      setTabWarning(
        'Your interview tab was inactive. This event has been recorded. Please remain on the interview screen until completion.'
      )
      postMonitoringEvents([
        {
          event_id: `ret_${startMs}_${now}`,
          event_type: 'returned',
          timestamp_iso: new Date(now).toISOString(),
          duration_away_seconds: awaySec,
          question_id: currentQidRef.current,
        },
      ])
    }

    const handleVisibility = () => {
      if (document.hidden) recordDeparture('tab_hidden')
      else recordReturn()
    }
    const handleBlur = () => recordDeparture('window_blur')
    const handleFocus = () => {
      if (!document.hidden) recordReturn()
    }
    const handlePageHide = () => {
      if (isCompleteRef.current) return
      const token = getAuthToken()
      const now = Date.now()
      if (awayStartMsRef.current === null) {
        try {
          sessionStorage.setItem(storageKey, String(now))
        } catch {
          // ignore
        }
        const base = import.meta.env.VITE_API_BASE_URL || 'http://localhost:5000'
        fetch(`${base}/api/sessions/${sessionId}/monitoring`, {
          method: 'POST',
          keepalive: true,
          headers: {
            'Content-Type': 'application/json',
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
          },
          body: JSON.stringify({
            events: [
              {
                event_id: `hide_${now}`,
                event_type: 'page_hide',
                timestamp_iso: new Date(now).toISOString(),
                question_id: currentQidRef.current,
              },
            ],
          }),
        }).catch(() => {})
      }
    }

    document.addEventListener('visibilitychange', handleVisibility)
    window.addEventListener('blur', handleBlur)
    window.addEventListener('focus', handleFocus)
    window.addEventListener('pagehide', handlePageHide)
    return () => {
      document.removeEventListener('visibilitychange', handleVisibility)
      window.removeEventListener('blur', handleBlur)
      window.removeEventListener('focus', handleFocus)
      window.removeEventListener('pagehide', handlePageHide)
    }
  }, [sessionId])

  const handleTimeoutFinalise = useCallback(
    async (qid) => {
      if (timedOutQidRef.current === qid) return
      timedOutQidRef.current = qid
      setSubmitting(true)
      setError(null)
      try {
        await webcamRef.current?.stopAndCleanup()
        const res = await api.post(`/api/sessions/${sessionId}/questions/${qid}/timeout`, {
          code: draftRef.current.code ?? null,
          written_text: draftRef.current.written_text ?? null,
          transcript: draftRef.current.transcript ?? null,
          audio_duration_seconds: draftRef.current.audio_duration_seconds ?? null,
        })
        setStatusNotice({
          type: 'timeout',
          message: res.data?.status_message || 'Time limit exceeded — question finalised.',
        })
        draftRef.current = {}
        const [sessRes, qRes] = await Promise.all([
          api.get(`/api/sessions/${sessionId}`),
          api.get(`/api/sessions/${sessionId}/current-question`),
        ])
        setSession(sessRes.data)
        setQuestionState(qRes.data)
        if (qRes.data.question_timing?.server_now_iso && qRes.data.question_timing?.deadline_at) {
          clockOffsetMsRef.current =
            Date.parse(qRes.data.question_timing.server_now_iso) - Date.now()
        }
      } catch (err) {
        timedOutQidRef.current = null
        setError(extractApiError(err))
      } finally {
        setSubmitting(false)
      }
    },
    [sessionId]
  )

  // Authoritative backend deadline countdown
  useEffect(() => {
    const q = questionState?.current_question
    const timing = questionState?.question_timing
    if (!q || !timing?.deadline_at || questionState?.is_interview_complete) {
      return
    }
    const deadlineMs = Date.parse(timing.deadline_at)
    const tick = () => {
      const serverNowApprox = Date.now() + clockOffsetMsRef.current
      const rem = Math.max(0, Math.ceil((deadlineMs - serverNowApprox) / 1000))
      setRemainingSeconds(rem)
      if (rem <= 0 && !submitting && timedOutQidRef.current !== q.question_id) {
        handleTimeoutFinalise(q.question_id)
      }
    }
    tick()
    const id = setInterval(tick, 500)
    return () => clearInterval(id)
  }, [questionState, submitting, handleTimeoutFinalise])

  const handleDraftChange = useCallback(
    (qid, patch) => {
      draftRef.current = { ...draftRef.current, ...patch }
      if (draftTimerRef.current) clearTimeout(draftTimerRef.current)
      draftTimerRef.current = setTimeout(() => {
        api
          .post(`/api/sessions/${sessionId}/questions/${qid}/draft`, patch)
          .catch(() => {})
      }, 1200)
    },
    [sessionId]
  )

  const handleGeneratePlan = async () => {
    setGeneratingPlan(true)
    setPlanProgress('Preparing assessment sections...')
    setError(null)
    try {
      const cfgRes = await api.get('/api/config')
      await generatePlanSectionWise(
        sessionId,
        {
          section_order: cfgRes.data?.section_order,
          section_counts: cfgRes.data?.section_counts,
          difficulty: cfgRes.data?.default_difficulty || 'medium',
        },
        setPlanProgress
      )
      await loadInterviewState()
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setGeneratingPlan(false)
      setPlanProgress('')
    }
  }

  const handleSubmitAssessment = async (payload) => {
    if (!questionState?.current_question) return
    if (draftTimerRef.current) clearTimeout(draftTimerRef.current)
    setSubmitting(true)
    setError(null)
    try {
      const qid = questionState.current_question.question_id
      const res = await api.post(`/api/sessions/${sessionId}/questions/${qid}/submit`, payload)
      await webcamRef.current?.stopAndCleanup()
      setStatusNotice({
        type: res.data?.timing_status === 'late' ? 'timeout' : 'success',
        message: res.data?.status_message || 'Answer submitted successfully.',
      })
      draftRef.current = {}
      timedOutQidRef.current = null
      const [sessRes, qRes] = await Promise.all([
        api.get(`/api/sessions/${sessionId}`),
        api.get(`/api/sessions/${sessionId}/current-question`),
      ])
      setSession(sessRes.data)
      setQuestionState(qRes.data)
      if (qRes.data.question_timing?.server_now_iso && qRes.data.question_timing?.deadline_at) {
        clockOffsetMsRef.current =
          Date.parse(qRes.data.question_timing.server_now_iso) - Date.now()
      }
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setSubmitting(false)
    }
  }

  const handleConfirmSkip = async () => {
    if (!questionState?.current_question) return
    if (draftTimerRef.current) clearTimeout(draftTimerRef.current)
    const qid = questionState.current_question.question_id
    setSkipping(true)
    setError(null)
    try {
      await webcamRef.current?.stopAndCleanup()
      const res = await api.post(`/api/sessions/${sessionId}/questions/${qid}/skip`)
      setSkipConfirmOpen(false)
      setStatusNotice({
        type: 'timeout',
        message: res.data?.status_message || 'Question skipped.',
      })
      draftRef.current = {}
      timedOutQidRef.current = null
      const [sessRes, qRes] = await Promise.all([
        api.get(`/api/sessions/${sessionId}`),
        api.get(`/api/sessions/${sessionId}/current-question`),
      ])
      setSession(sessRes.data)
      setQuestionState(qRes.data)
      if (qRes.data.question_timing?.server_now_iso && qRes.data.question_timing?.deadline_at) {
        clockOffsetMsRef.current =
          Date.parse(qRes.data.question_timing.server_now_iso) - Date.now()
      }
    } catch (err) {
      setSkipConfirmOpen(false)
      setError(extractApiError(err))
    } finally {
      setSkipping(false)
    }
  }

  const handleFinishReport = async () => {
    setFinishing(true)
    setError(null)
    try {
      await api.post(`/api/sessions/${sessionId}/structured-report`)
      navigate(`/results/${sessionId}`)
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setFinishing(false)
    }
  }

  if (loading) {
    return <p className="text-sm text-slate-600">Loading your interview session...</p>
  }

  const currentQuestion = questionState?.current_question
  const isComplete = Boolean(questionState?.is_interview_complete)
  const meta = currentQuestion ? ASSESSMENT_META[currentQuestion.assessment_type] : null
  const isTimeExpired = remainingSeconds !== null && remainingSeconds <= 0
  const isTimeLow = remainingSeconds !== null && remainingSeconds > 0 && remainingSeconds <= 60

  return (
    <div className="space-y-6">
      {/* Header & Section Progress */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-lg font-semibold text-slate-900">
              {session?.job_title || 'Candidate Assessment'} — {session?.candidate_name || 'Candidate'}
            </h1>
            {questionState && (
              <p className="text-xs text-slate-500">
                Progress: {questionState.completed_count} of {questionState.total_questions} sections completed
              </p>
            )}
          </div>

          {currentQuestion && !isComplete && remainingSeconds !== null && (
            <div
              className={`inline-flex items-center gap-2 rounded-lg border px-3.5 py-2 text-sm font-semibold ${
                isTimeExpired
                  ? 'border-red-300 bg-red-100 text-red-800'
                  : isTimeLow
                  ? 'animate-pulse border-amber-300 bg-amber-100 text-amber-900'
                  : 'border-slate-200 bg-slate-50 text-slate-900'
              }`}
            >
              <Clock className="h-4 w-4" />
              <span>
                {isTimeExpired
                  ? '00:00 — Time Expired'
                  : `Time Remaining: ${formatCountdown(remainingSeconds)}`}
              </span>
            </div>
          )}
        </div>

        {questionState?.section_order?.length > 0 && (
          <div className="mt-4 grid gap-2 sm:grid-cols-4">
            {questionState.section_order.map((sec) => {
              const isCurrent = currentQuestion?.assessment_type === sec
              const secDone =
                (session?.turns || []).some((t) => t.assessment_type === sec) && !isCurrent
              return (
                <div
                  key={sec}
                  className={`rounded-lg border px-3 py-2 text-xs ${
                    isCurrent
                      ? 'border-slate-900 bg-slate-900 text-white'
                      : secDone
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                      : 'border-slate-200 bg-slate-50 text-slate-600'
                  }`}
                >
                  <div className="font-semibold">{ASSESSMENT_META[sec]?.title || sec}</div>
                </div>
              )
            })}
          </div>
        )}
      </div>

      {tabWarning && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-300 bg-amber-50 p-4 text-xs font-medium text-amber-900">
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 shrink-0 text-amber-800" />
            <span>{tabWarning}</span>
          </div>
          <button
            type="button"
            onClick={() => setTabWarning(null)}
            className="rounded border border-amber-300 bg-white px-2.5 py-1 text-[11px] font-medium text-amber-900 hover:bg-amber-100"
          >
            Dismiss
          </button>
        </div>
      )}

      {statusNotice && (
        <div
          className={`flex items-center gap-2 rounded-lg border p-4 text-xs font-medium ${
            statusNotice.type === 'timeout'
              ? 'border-red-200 bg-red-50 text-red-800'
              : 'border-emerald-200 bg-emerald-50 text-emerald-900'
          }`}
        >
          {statusNotice.type === 'timeout' ? (
            <AlertTriangle className="h-4 w-4 shrink-0" />
          ) : (
            <CheckCircle2 className="h-4 w-4 shrink-0" />
          )}
          <span>{statusNotice.message}</span>
        </div>
      )}

      {error && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          <span>{error}</span>
          <button
            onClick={loadInterviewState}
            className="inline-flex items-center gap-1 rounded border border-red-300 bg-white px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-100"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Reload Session
          </button>
        </div>
      )}

      {/* Missing plan recovery */}
      {!session?.interview_plan && (
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">Assessment Not Yet Initialised</h2>
          <p className="mt-1 text-sm text-slate-600">
            Prepare your tailored assessment questions to begin.
          </p>
          <button
            onClick={handleGeneratePlan}
            disabled={generatingPlan}
            className="mt-4 inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {generatingPlan ? planProgress || 'Preparing Assessment...' : 'Prepare Assessment'}
            <ArrowRight className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Interview Complete State */}
      {isComplete && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-6 text-center shadow-sm">
          <h2 className="text-lg font-semibold text-emerald-900">All Assessment Sections Completed</h2>
          <p className="mt-1 text-sm text-emerald-800">
            All responses have been recorded. Proceed to view your final interview report.
          </p>
          <button
            onClick={handleFinishReport}
            disabled={finishing}
            className="mt-4 inline-flex items-center gap-2 rounded-lg bg-emerald-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
          >
            <Flag className="h-4 w-4" />
            {finishing ? 'Preparing your report...' : 'View Final Evaluation Report'}
          </button>
        </div>
      )}

      {/* Active Assessment Workspace */}
      {currentQuestion && !isComplete && (
        <div
          className={
            currentQuestion.assessment_type === 'hr_behavioral'
              ? 'grid gap-6 lg:grid-cols-3'
              : 'space-y-6'
          }
        >
          <div
            className={
              currentQuestion.assessment_type === 'hr_behavioral'
                ? 'space-y-6 lg:col-span-2'
                : 'space-y-6'
            }
          >
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-full bg-slate-900 px-3 py-0.5 text-xs font-medium text-white">
                    {meta?.title}
                  </span>
                  <span className="rounded bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                    {currentQuestion.topic} • {currentQuestion.difficulty}
                  </span>
                </div>
                <div className="flex items-center gap-3">
                  <span className="text-xs font-medium text-slate-500">{meta?.badge}</span>
                  <button
                    type="button"
                    onClick={() => setSkipConfirmOpen(true)}
                    disabled={submitting || skipping}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                  >
                    <SkipForward className="h-3.5 w-3.5" />
                    Skip Question
                  </button>
                </div>
              </div>

              <h2 className="mt-4 whitespace-pre-wrap text-base font-medium leading-relaxed text-slate-900">
                {String(currentQuestion.question || '').replace(/\\n/g, '\n')}
              </h2>
            </div>

            {currentQuestion.assessment_type === 'coding' && (
              <CodeEditor
                sessionId={sessionId}
                question={currentQuestion}
                initialDraft={questionState.draft}
                onDraftChange={(patch) => handleDraftChange(currentQuestion.question_id, patch)}
                submitting={submitting || skipping}
                onSubmit={handleSubmitAssessment}
              />
            )}

            {currentQuestion.assessment_type === 'hr_behavioral' && (
              <VoiceRecorder
                key={currentQuestion.question_id}
                sessionId={sessionId}
                question={currentQuestion}
                initialDraft={questionState.draft}
                onDraftChange={(patch) => handleDraftChange(currentQuestion.question_id, patch)}
                cameraActive={cameraActive}
                submitting={submitting || skipping}
                onSubmit={handleSubmitAssessment}
              />
            )}

            {currentQuestion.assessment_type === 'architecture' && (
              <DiagramCanvas
                sessionId={sessionId}
                question={currentQuestion}
                submitting={submitting || skipping}
                onSubmit={handleSubmitAssessment}
              />
            )}

            {currentQuestion.assessment_type === 'written_expression' && (
              <WritingEditor
                question={currentQuestion}
                initialDraft={questionState.draft}
                onDraftChange={(patch) => handleDraftChange(currentQuestion.question_id, patch)}
                submitting={submitting || skipping}
                onSubmit={handleSubmitAssessment}
              />
            )}
          </div>

          {currentQuestion.assessment_type === 'hr_behavioral' && (
            <div>
              <WebcamObserver
                key={currentQuestion.question_id}
                ref={webcamRef}
                sessionId={sessionId}
                questionId={currentQuestion.question_id}
                onCameraStatusChange={setCameraActive}
              />
            </div>
          )}
        </div>
      )}

      {/* Skip Question Confirmation Modal */}
      {skipConfirmOpen && currentQuestion && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4">
          <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-6 shadow-lg">
            <h3 className="text-base font-semibold text-slate-900">Skip This Question?</h3>
            <p className="mt-2 text-sm text-slate-600">
              Are you sure you want to skip <strong>{meta?.title}</strong>? Skipped questions receive no score and cannot be revisited.
            </p>
            <div className="mt-5 flex justify-end gap-3">
              <button
                type="button"
                onClick={() => setSkipConfirmOpen(false)}
                disabled={skipping}
                className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleConfirmSkip}
                disabled={skipping}
                className="rounded-lg bg-red-600 px-4 py-2 text-xs font-medium text-white hover:bg-red-700 disabled:opacity-50"
              >
                {skipping ? 'Skipping...' : 'Confirm Skip'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
