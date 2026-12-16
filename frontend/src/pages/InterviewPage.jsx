import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { Flag, CheckCircle2, AlertTriangle, ArrowRight, RefreshCw } from 'lucide-react'
import { api, extractApiError, generatePlanSectionWise } from '../api/client'
import CodeEditor from '../components/assessments/CodeEditor'
import VoiceRecorder from '../components/assessments/VoiceRecorder'
import DiagramCanvas from '../components/assessments/DiagramCanvas'
import WritingEditor from '../components/assessments/WritingEditor'
import WebcamObserver from '../components/assessments/WebcamObserver'

const ASSESSMENT_META = {
  coding: {
    title: 'Coding Assessment',
    badge: 'Mandatory Input: Python Code Editor',
  },
  hr_behavioral: {
    title: 'HR & Behavioral Assessment',
    badge: 'Mandatory Input: Voice Recording',
  },
  architecture: {
    title: 'System & Compiler Architecture',
    badge: 'Mandatory Input: Diagram Canvas',
  },
  written_expression: {
    title: 'Creative & Written Expression',
    badge: 'Mandatory Input: Written Editor',
  },
}

export default function InterviewPage() {
  const { sessionId } = useParams()
  const navigate = useNavigate()

  const [session, setSession] = useState(null)
  const [questionState, setQuestionState] = useState(null)
  const [lastTurnEvaluation, setLastTurnEvaluation] = useState(null)
  const [loading, setLoading] = useState(true)
  const [generatingPlan, setGeneratingPlan] = useState(false)
  const [planProgress, setPlanProgress] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [finishing, setFinishing] = useState(false)
  const [error, setError] = useState(null)

  const loadInterviewState = async () => {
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
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadInterviewState()
  }, [sessionId])

  const handleGeneratePlan = async () => {
    setGeneratingPlan(true)
    setPlanProgress('Starting assessment generation...')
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
    setSubmitting(true)
    setError(null)
    try {
      const qid = questionState.current_question.question_id
      const res = await api.post(`/api/sessions/${sessionId}/questions/${qid}/submit`, payload)
      setLastTurnEvaluation(res.data.evaluation)
      const [sessRes, qRes] = await Promise.all([
        api.get(`/api/sessions/${sessionId}`),
        api.get(`/api/sessions/${sessionId}/current-question`),
      ])
      setSession(sessRes.data)
      setQuestionState(qRes.data)
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setSubmitting(false)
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
    return <p className="text-sm text-slate-600">Loading structured interview session...</p>
  }

  const currentQuestion = questionState?.current_question
  const isComplete = questionState?.is_interview_complete
  const meta = currentQuestion ? ASSESSMENT_META[currentQuestion.assessment_type] : null

  return (
    <div className="space-y-6">
      {/* Header & Section Progress */}
      <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-lg font-semibold text-slate-900">
              Structured Assessment — {session?.candidate_name || 'Candidate'}
            </h1>
            {questionState && (
              <p className="text-xs text-slate-500">
                Progress: {questionState.completed_count} of {questionState.total_questions} assessment tasks completed
              </p>
            )}
          </div>

          <button
            onClick={handleFinishReport}
            disabled={finishing || (session?.turns?.length || 0) === 0}
            className="inline-flex items-center gap-2 rounded-lg bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
          >
            <Flag className="h-4 w-4" />
            {finishing ? 'Generating Final Report...' : 'Generate Final Report'}
          </button>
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
          <h2 className="text-base font-semibold text-slate-900">Interview Plan Not Yet Generated</h2>
          <p className="mt-1 text-sm text-slate-600">
            Generate the structured 4-category assessment plan via Google Colab before beginning.
          </p>
          <button
            onClick={handleGeneratePlan}
            disabled={generatingPlan}
            className="mt-4 inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {generatingPlan ? planProgress || 'Generating Plan via Colab...' : 'Generate Structured Interview Plan'}
            <ArrowRight className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Last Evaluation Summary Card */}
      {lastTurnEvaluation && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              {lastTurnEvaluation.evaluation_status === 'completed' ? (
                <CheckCircle2 className="h-4 w-4 text-emerald-700" />
              ) : (
                <AlertTriangle className="h-4 w-4 text-amber-700" />
              )}
              Previous Submission Saved ({ASSESSMENT_META[lastTurnEvaluation.assessment_type]?.title})
            </div>
            <span className="rounded-full bg-slate-100 px-3 py-0.5 text-xs font-semibold text-slate-800">
              {lastTurnEvaluation.total_score != null
                ? `Score: ${lastTurnEvaluation.total_score}/100`
                : `Status: ${lastTurnEvaluation.evaluation_status}`}
            </span>
          </div>
          <p className="mt-2 text-sm text-slate-700">{lastTurnEvaluation.feedback}</p>
          {lastTurnEvaluation.uncertainty_notes?.length > 0 && (
            <ul className="mt-2 list-disc space-y-0.5 pl-5 text-xs text-amber-800">
              {lastTurnEvaluation.uncertainty_notes.map((n, i) => (
                <li key={i}>{n}</li>
              ))}
            </ul>
          )}
        </div>
      )}

      {/* Interview Complete State */}
      {isComplete && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-6 text-center shadow-sm">
          <h2 className="text-lg font-semibold text-emerald-900">All Assessment Sections Completed</h2>
          <p className="mt-1 text-sm text-emerald-800">
            All scheduled assessment tasks have been submitted and saved. Generate the structured evaluation report to review results.
          </p>
          <button
            onClick={handleFinishReport}
            disabled={finishing}
            className="mt-4 inline-flex items-center gap-2 rounded-lg bg-emerald-700 px-5 py-2.5 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
          >
            <Flag className="h-4 w-4" />
            {finishing ? 'Generating Structured Report...' : 'View Final Evaluation Report'}
          </button>
        </div>
      )}

      {/* Active Assessment Workspace — Strictly Controlled by Backend Question Metadata */}
      {currentQuestion && !isComplete && (
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="space-y-6 lg:col-span-2">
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
                <span className="text-xs font-medium text-slate-500">{meta?.badge}</span>
              </div>

              <h2 className="mt-4 text-base font-medium leading-relaxed text-slate-900">
                {currentQuestion.question}
              </h2>
            </div>

            {currentQuestion.assessment_type === 'coding' && (
              <CodeEditor
                sessionId={sessionId}
                question={currentQuestion}
                sandboxEnabled={Boolean(questionState.code_sandbox_enabled)}
                submitting={submitting}
                onSubmit={handleSubmitAssessment}
              />
            )}

            {currentQuestion.assessment_type === 'hr_behavioral' && (
              <VoiceRecorder
                sessionId={sessionId}
                question={currentQuestion}
                submitting={submitting}
                onSubmit={handleSubmitAssessment}
              />
            )}

            {currentQuestion.assessment_type === 'architecture' && (
              <DiagramCanvas
                sessionId={sessionId}
                question={currentQuestion}
                submitting={submitting}
                onSubmit={handleSubmitAssessment}
              />
            )}

            {currentQuestion.assessment_type === 'written_expression' && (
              <WritingEditor
                question={currentQuestion}
                submitting={submitting}
                onSubmit={handleSubmitAssessment}
              />
            )}
          </div>

          <div>
            <WebcamObserver
              sessionId={sessionId}
              questionId={currentQuestion.question_id}
              initialConsent={session?.webcam_consent}
              initialObservations={session?.observations}
            />
          </div>
        </div>
      )}
    </div>
  )
}
