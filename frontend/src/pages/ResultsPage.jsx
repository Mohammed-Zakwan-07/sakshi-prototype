import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Award, ArrowLeft } from 'lucide-react'
import { api, extractApiError } from '../api/client'

export default function ResultsPage() {
  const { sessionId } = useParams()
  const [session, setSession] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    api
      .get(`/api/sessions/${sessionId}`)
      .then((res) => setSession(res.data))
      .catch((err) => setError(extractApiError(err)))
      .finally(() => setLoading(false))
  }, [sessionId])

  if (loading) return <p className="text-sm text-slate-600">Loading interview results...</p>
  if (error) return <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>
  if (!session) return null

  const report = session.report

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <Link to="/" className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900">
          <ArrowLeft className="h-4 w-4" />
          Back to Home
        </Link>
      </div>

      {report ? (
        <>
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

            <div className="mt-6 grid gap-4 sm:grid-cols-3">
              <div className="rounded-lg bg-slate-50 p-4">
                <div className="text-xs text-slate-500">Technical</div>
                <div className="mt-1 text-xl font-semibold text-slate-900">{report.technical_score}/100</div>
              </div>
              <div className="rounded-lg bg-slate-50 p-4">
                <div className="text-xs text-slate-500">Communication</div>
                <div className="mt-1 text-xl font-semibold text-slate-900">{report.communication_score}/100</div>
              </div>
              <div className="rounded-lg bg-slate-50 p-4">
                <div className="text-xs text-slate-500">Problem Solving</div>
                <div className="mt-1 text-xl font-semibold text-slate-900">{report.problem_solving_score}/100</div>
              </div>
            </div>
          </div>

          <div className="grid gap-6 md:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="text-sm font-semibold text-slate-900">Key Strengths</h2>
              <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm text-slate-700">
                {(report.strengths || []).map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ul>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="text-sm font-semibold text-slate-900">Areas for Improvement</h2>
              <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm text-slate-700">
                {(report.areas_for_improvement || []).map((a, i) => (
                  <li key={i}>{a}</li>
                ))}
              </ul>
            </div>
          </div>
        </>
      ) : (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-6 text-sm text-amber-900">
          Final report has not been generated yet.
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h2 className="text-base font-semibold text-slate-900">Interview Transcript & Evaluations</h2>
        <div className="mt-4 space-y-4">
          {(session.turns || []).map((t, idx) => (
            <div key={t.id} className="rounded-lg border border-slate-200 p-4 text-sm">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-slate-900">
                  Q{idx + 1}: {t.question}
                </span>
                {t.evaluation && (
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-semibold text-slate-800">
                    {t.evaluation.score}/10
                  </span>
                )}
              </div>
              <p className="mt-2 whitespace-pre-wrap text-slate-700">{t.answer}</p>
              {t.diagram_analysis && (
                <p className="mt-2 rounded bg-slate-50 p-2 text-xs text-slate-600">
                  <strong>Diagram:</strong> {t.diagram_analysis}
                </p>
              )}
              {t.evaluation?.feedback && (
                <p className="mt-2 text-xs text-emerald-800">
                  <strong>AI Feedback:</strong> {t.evaluation.feedback}
                </p>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
