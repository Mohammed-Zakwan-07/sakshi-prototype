import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  ArrowLeft,
  AlertTriangle,
  CheckCircle2,
  Eye,
  ShieldAlert,
  Clock,
  Activity,
} from 'lucide-react'
import { api, extractApiError } from '../api/client'

export default function ResultsPage() {
  const { sessionId } = useParams()
  const [session, setSession] = useState(null)
  const [report, setReport] = useState(null)
  const [loading, setLoading] = useState(true)
  const [preparing, setPreparing] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    let active = true
    const load = async () => {
      setLoading(true)
      setError(null)
      try {
        const sessRes = await api.get(`/api/sessions/${sessionId}`)
        if (!active) return
        setSession(sessRes.data)

        if (sessRes.data.report && sessRes.data.status === 'completed') {
          setReport(sessRes.data.report)
          return
        }

        const planned = sessRes.data.interview_plan?.questions?.length || 0
        const answered = sessRes.data.turns?.length || 0
        if (planned === 0 || answered < planned) {
          setError('Your final report is only available after all assessment sections are completed.')
          return
        }

        setPreparing(true)
        const repRes = await api.post(`/api/sessions/${sessionId}/structured-report`)
        if (!active) return
        setReport(repRes.data)
      } catch (err) {
        if (!active) return
        setError(extractApiError(err))
      } finally {
        if (active) {
          setLoading(false)
          setPreparing(false)
        }
      }
    }
    load()
    return () => {
      active = false
    }
  }, [sessionId])

  if (loading || preparing) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-center shadow-sm">
        <p className="text-sm font-semibold text-slate-900">
          {preparing ? 'Preparing your report...' : 'Loading interview report...'}
        </p>
        <p className="mt-1 text-xs text-slate-500">
          Please wait while all assessment evaluations and monitoring summaries are finalised.
        </p>
      </div>
    )
  }

  if (error && !report) {
    return (
      <div className="space-y-4">
        <Link to="/" className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900">
          <ArrowLeft className="h-4 w-4" />
          Back to Dashboard
        </Link>
        <div className="rounded-lg border border-amber-200 bg-amber-50 p-5 text-sm text-amber-900">
          <p>{error}</p>
          {session && session.status !== 'completed' && (
            <Link
              to={`/interview/${sessionId}`}
              className="mt-3 inline-block rounded-lg bg-slate-900 px-4 py-2 text-xs font-medium text-white hover:bg-slate-800"
            >
              Return to Assessment
            </Link>
          )}
        </div>
      </div>
    )
  }

  if (!session || !report) return null

  const suitability = report.resume_job_suitability
  const timings = report.question_timings || []
  const monitoring = report.monitoring_summary

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <Link to="/" className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900">
          <ArrowLeft className="h-4 w-4" />
          Back to Dashboard
        </Link>
      </div>

      {/* Top Summary */}
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-2xl">
            <div className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-700">
              <ShieldAlert className="h-3.5 w-3.5" />
              {report.decision_support_status}
            </div>
            <h1 className="mt-2 text-xl font-semibold text-slate-900">
              Final Interview Report — {report.candidate_name || session.candidate_name}
            </h1>
            {(report.job_title || session.job_title) && (
              <p className="text-xs font-medium text-slate-500">
                Role: {report.job_title || session.job_title}
              </p>
            )}
            <p className="mt-2 text-sm leading-relaxed text-slate-600">{report.summary}</p>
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
          {(report.categories || []).map((cat) => (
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
                      : cat.status === 'skipped'
                      ? 'bg-slate-200 text-slate-700'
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

      {/* Resume / Job Suitability (if available) */}
      {suitability && (
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-900">Resume &amp; Role Alignment Summary</h2>
            {suitability.match_score != null && (
              <span className="rounded-full bg-slate-100 px-3 py-0.5 text-xs font-semibold text-slate-800">
                Alignment: {suitability.match_score}%
              </span>
            )}
          </div>
          {suitability.summary && (
            <p className="mt-2 text-sm leading-relaxed text-slate-700">{suitability.summary}</p>
          )}
        </div>
      )}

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
          <h2 className="text-sm font-semibold text-slate-900">Missing Skills vs Role</h2>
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
        <h2 className="text-base font-semibold text-slate-900">Section Evaluation Details</h2>
        <div className="mt-4 space-y-4">
          {(report.categories || []).map((cat) => (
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

      {/* Separate Question Timing & Monitoring Logs */}
      <div className="grid gap-6 md:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Clock className="h-4 w-4 text-slate-600" />
              Question Timing Summary
            </h2>
            <span className="text-xs font-medium text-slate-600">
              Late / Timed Out: <strong>{report.late_or_timed_out_count ?? 0}</strong> • Skipped:{' '}
              <strong>{report.skipped_count ?? 0}</strong>
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Timing records are tracked separately from answer quality scores.
          </p>
          {timings.length > 0 ? (
            <div className="mt-3 space-y-2 text-xs">
              {timings.map((qt) => (
                <div
                  key={qt.question_id}
                  className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50 px-3 py-2"
                >
                  <div>
                    <div className="font-medium text-slate-900">{qt.title || qt.assessment_type}</div>
                    <div className="text-[11px] text-slate-500">
                      Elapsed: {qt.elapsed_seconds != null ? `${qt.elapsed_seconds}s` : 'N/A'} / Limit: {qt.time_limit_seconds}s
                    </div>
                  </div>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                      qt.timing_status === 'on_time'
                        ? 'bg-emerald-100 text-emerald-800'
                        : 'bg-red-100 text-red-800'
                    }`}
                  >
                    {qt.timing_status === 'on_time'
                      ? 'On Time'
                      : qt.timing_status === 'timed_out'
                      ? 'Timed Out'
                      : qt.timing_status === 'late'
                      ? 'Late'
                      : qt.timing_status}
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <p className="mt-2 text-xs text-slate-500">No timing entries recorded.</p>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-900">
              <Activity className="h-4 w-4 text-slate-600" />
              Browser Activity Events
            </h2>
            <span className="text-xs font-medium text-slate-600">
              Departures: <strong>{monitoring?.total_departures ?? 0}</strong> ({monitoring?.total_away_seconds ?? 0}s away)
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Observable tab/window visibility events recorded separately from scoring.
          </p>
          {monitoring?.events?.length > 0 ? (
            <ul className="mt-3 max-h-44 space-y-1 overflow-y-auto text-[11px] text-slate-600">
              {monitoring.events.map((ev, idx) => (
                <li key={idx} className="rounded bg-slate-50 px-2.5 py-1">
                  <span className="font-medium capitalize text-slate-800">{ev.event_type.replace('_', ' ')}</span>
                  {' • '}
                  {new Date(ev.timestamp_iso).toLocaleTimeString()}
                  {ev.duration_away_seconds != null ? ` (${ev.duration_away_seconds}s away)` : ''}
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-xs text-slate-500">No tab-switching departures recorded.</p>
          )}
        </div>
      </div>

      {/* Evidence & Uncertainty Notes */}
      {report.evidence_and_uncertainty_notes?.length > 0 && (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-5 text-xs text-amber-900">
          <h2 className="font-semibold">Evidence &amp; Uncertainty Notes</h2>
          <ul className="mt-2 list-disc space-y-1 pl-5">
            {report.evidence_and_uncertainty_notes.map((note, idx) => (
              <li key={idx}>{note}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Non-Scored Webcam Observations Section */}
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center gap-2">
          <Eye className="h-4 w-4 text-slate-600" />
          <h2 className="text-sm font-semibold text-slate-900">
            Webcam Observation Log (Excluded from Scoring)
          </h2>
        </div>
        <p className="mt-1 text-xs text-slate-500">
          Factual face presence and head orientation observations remain strictly separate from assessment scores.
        </p>
        {report.webcam_observations && report.webcam_observations.total_samples > 0 ? (
          <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-slate-700">
            {(report.webcam_observations.neutral_observations || []).map((obs, i) => (
              <li key={i}>{obs}</li>
            ))}
          </ul>
        ) : (
          <p className="mt-2 text-xs text-slate-500">
            No webcam observations recorded.
          </p>
        )}
      </div>
    </div>
  )
}
