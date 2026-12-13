import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Award, ArrowLeft, AlertTriangle, CheckCircle2, Eye, Trash2, ShieldAlert } from 'lucide-react'
import { api, extractApiError } from '../api/client'

export default function ResultsPage() {
  const { sessionId } = useParams()
  const [session, setSession] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const fetchSession = () => {
    setLoading(true)
    api
      .get(`/api/sessions/${sessionId}`)
      .then((res) => setSession(res.data))
      .catch((err) => setError(extractApiError(err)))
      .finally(() => setLoading(false))
  }

  useEffect(() => {
    fetchSession()
  }, [sessionId])

  const handleDeleteObservations = async () => {
    try {
      await api.delete(`/api/sessions/${sessionId}/observations`)
      fetchSession()
    } catch (err) {
      setError(extractApiError(err))
    }
  }

  if (loading) return <p className="text-sm text-slate-600">Loading interview results...</p>
  if (error) return <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>
  if (!session) return null

  const report = session.report
  const isStructured = Boolean(report && Array.isArray(report.categories))

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <Link to="/" className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900">
          <ArrowLeft className="h-4 w-4" />
          Back to Home
        </Link>
      </div>

      {report ? (
        isStructured ? (
          <>
            {/* Top Summary & Decision-Support Banner */}
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="max-w-2xl">
                  <div className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700">
                    <ShieldAlert className="h-3.5 w-3.5" />
                    {report.decision_support_status}
                  </div>
                  <h1 className="mt-2 text-xl font-semibold text-slate-900">
                    Final Evaluation Report — {session.candidate_name}
                  </h1>
                  <p className="mt-1.5 text-sm leading-relaxed text-slate-600">{report.summary}</p>
                </div>

                <div className="rounded-xl border border-slate-200 bg-slate-50 px-5 py-4 text-right">
                  <div className="text-xs font-medium uppercase tracking-wider text-slate-500">
                    Composite Score
                  </div>
                  <div className="mt-1 text-3xl font-bold text-slate-900">
                    {report.overall_score != null ? `${report.overall_score}/100` : 'Incomplete'}
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500">
                    {report.is_complete ? 'All 4 assessments scored' : 'Withheld due to incomplete/uncertain items'}
                  </div>
                </div>
              </div>

              {/* 4 Assessment Category Cards */}
              <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                {report.categories.map((cat) => (
                  <div
                    key={cat.assessment_type}
                    className="rounded-xl border border-slate-200 bg-slate-50 p-4"
                  >
                    <div className="text-xs font-semibold text-slate-700">{cat.title}</div>
                    <div className="mt-2 flex items-baseline justify-between">
                      <span className="text-2xl font-bold text-slate-900">
                        {cat.score != null ? `${cat.score}/100` : 'N/A'}
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-medium capitalize ${
                          cat.status === 'completed'
                            ? 'bg-emerald-100 text-emerald-800'
                            : 'bg-amber-100 text-amber-800'
                        }`}
                      >
                        {cat.status}
                      </span>
                    </div>
                    <div className="mt-1 text-[11px] text-slate-500">
                      Answered: {cat.questions_answered}/{cat.questions_planned || cat.questions_answered}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Technical, Communication & Missing Skills */}
            <div className="grid gap-6 md:grid-cols-3">
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-sm font-semibold text-slate-900">Technical Feedback</h2>
                <p className="mt-2 text-sm leading-relaxed text-slate-700">
                  {report.technical_feedback || 'No technical feedback available.'}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-sm font-semibold text-slate-900">Communication Feedback</h2>
                <p className="mt-2 text-sm leading-relaxed text-slate-700">
                  {report.communication_feedback || 'No communication feedback available.'}
                </p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
                <h2 className="text-sm font-semibold text-slate-900">Missing Skills vs JD</h2>
                {report.missing_skills?.length > 0 ? (
                  <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-700">
                    {report.missing_skills.map((s, i) => (
                      <li key={i}>{s}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-2 text-sm text-slate-500">None highlighted.</p>
                )}
              </div>
            </div>

            {/* Strengths & Improvements */}
            <div className="grid gap-6 md:grid-cols-2">
              <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
                <h2 className="flex items-center gap-2 text-sm font-semibold text-emerald-800">
                  <CheckCircle2 className="h-4 w-4" /> Key Strengths
                </h2>
                <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm text-slate-700">
                  {(report.strengths || []).map((s, i) => (
                    <li key={i}>{s}</li>
                  ))}
                </ul>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
                <h2 className="flex items-center gap-2 text-sm font-semibold text-amber-800">
                  <AlertTriangle className="h-4 w-4" /> Areas for Improvement
                </h2>
                <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm text-slate-700">
                  {(report.areas_for_improvement || []).map((a, i) => (
                    <li key={i}>{a}</li>
                  ))}
                </ul>
              </div>
            </div>

            {/* Category Criterion Breakdowns */}
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="text-base font-semibold text-slate-900">Criterion-Level Assessment Breakdown</h2>
              <div className="mt-4 space-y-4">
                {report.categories.map((cat) => (
                  <div key={cat.assessment_type} className="rounded-lg border border-slate-200 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900">{cat.title}</span>
                      <span className="text-sm font-bold text-slate-900">
                        {cat.score != null ? `${cat.score}/100` : `Status: ${cat.status}`}
                      </span>
                    </div>
                    {cat.feedback && <p className="mt-1.5 text-xs text-slate-600">{cat.feedback}</p>}
                    {cat.criterion_breakdown?.length > 0 && (
                      <div className="mt-3 grid gap-2 sm:grid-cols-2">
                        {cat.criterion_breakdown.map((c, idx) => (
                          <div key={idx} className="rounded bg-slate-50 p-2.5 text-xs">
                            <div className="flex justify-between font-medium text-slate-800">
                              <span>{c.criterion}</span>
                              <span>{c.score != null ? `${c.score}/100` : 'Not Scored'}</span>
                            </div>
                            {c.evidence && <p className="mt-1 text-[11px] text-slate-600">{c.evidence}</p>}
                          </div>
                        ))}
                      </div>
                    )}
                    {cat.evidence_notes?.length > 0 && (
                      <ul className="mt-2 list-disc space-y-0.5 pl-4 text-xs text-amber-800">
                        {cat.evidence_notes.map((n, i) => (
                          <li key={i}>{n}</li>
                        ))}
                      </ul>
                    )}
                  </div>
                ))}
              </div>
            </div>

            {/* Evidence & Uncertainty Notes */}
            {report.evidence_and_uncertainty_notes?.length > 0 && (
              <div className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-xs text-amber-900">
                <h2 className="font-semibold">Evidence & Uncertainty Notes</h2>
                <ul className="mt-2 list-disc space-y-1 pl-5">
                  {report.evidence_and_uncertainty_notes.map((note, idx) => (
                    <li key={idx}>{note}</li>
                  ))}
                </ul>
              </div>
            )}

            {/* Non-Scored Webcam Observations Section */}
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Eye className="h-4 w-4 text-slate-600" />
                  <h2 className="text-sm font-semibold text-slate-900">
                    Webcam Observation Log (Excluded from Scoring)
                  </h2>
                </div>
                {session.observations && (
                  <button
                    onClick={handleDeleteObservations}
                    className="inline-flex items-center gap-1 rounded border border-red-200 px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-50"
                  >
                    <Trash2 className="h-3 w-3" />
                    Delete Observations
                  </button>
                )}
              </div>
              <p className="mt-1 text-xs text-slate-500">
                These neutral observations never affect assessment scores, rankings, or hiring recommendations.
              </p>
              {report.webcam_observations && report.webcam_observations.total_samples > 0 ? (
                <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-slate-700">
                  {(report.webcam_observations.neutral_observations || []).map((obs, i) => (
                    <li key={i}>{obs}</li>
                  ))}
                </ul>
              ) : (
                <p className="mt-2 text-xs text-slate-500">
                  No webcam observations recorded (declined, disabled, or deleted).
                </p>
              )}
            </div>
          </>
        ) : (
          /* Legacy report fallback for pre-redesign sessions */
          <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h1 className="text-xl font-semibold text-slate-900">
                  Final Interview Report — {session.candidate_name}
                </h1>
                <p className="mt-1 text-sm text-slate-600">{report.summary}</p>
              </div>
              <div className="text-right">
                <div className="inline-flex items-center gap-1.5 rounded-full bg-slate-900 px-4 py-1.5 text-sm font-semibold text-white">
                  <Award className="h-4 w-4" />
                  {report.recommendation}
                </div>
                <div className="mt-2 text-2xl font-bold text-slate-900">{report.overall_score}/100</div>
              </div>
            </div>
          </div>
        )
      ) : (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-6 text-sm text-amber-900">
          Final report has not been generated yet.
        </div>
      )}

      {/* Submission Transcript & Evidence Log */}
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="text-base font-semibold text-slate-900">Assessment Submissions & Evaluations</h2>
        <div className="mt-4 space-y-4">
          {(session.turns || []).map((t, idx) => (
            <div key={t.id} className="rounded-lg border border-slate-200 p-4 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-slate-900">
                  {idx + 1}. {t.question}
                </span>
                <div className="flex items-center gap-2">
                  {t.assessment_type && (
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-700">
                      {t.assessment_type} ({t.required_input_type})
                    </span>
                  )}
                  {t.evaluation && (
                    <span className="rounded bg-slate-900 px-2 py-0.5 text-xs font-semibold text-white">
                      {t.evaluation.total_score != null
                        ? `${t.evaluation.total_score}/100`
                        : t.evaluation.score != null
                        ? `${t.evaluation.score}/10`
                        : t.evaluation.evaluation_status}
                    </span>
                  )}
                </div>
              </div>
              <pre className="mt-2 overflow-x-auto whitespace-pre-wrap rounded bg-slate-50 p-3 font-sans text-xs text-slate-700">
                {t.answer}
              </pre>
              {t.evaluation?.feedback && (
                <p className="mt-2 text-xs text-emerald-800">
                  <strong>Evaluation Feedback:</strong> {t.evaluation.feedback}
                </p>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
