import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ArrowRight, Briefcase, CheckCircle2, Clock, FileCheck, User } from 'lucide-react'
import { api, extractApiError } from '../api/client'

const STATUS_BADGE = {
  'Not Started': 'bg-slate-100 text-slate-700',
  'In Progress': 'bg-amber-100 text-amber-800',
  Completed: 'bg-emerald-100 text-emerald-800',
}

export default function DashboardPage({ dashboard: initialDashboard, onRefreshDashboard }) {
  const navigate = useNavigate()
  const [dashboard, setDashboard] = useState(initialDashboard)
  const [loading, setLoading] = useState(!initialDashboard)
  const [error, setError] = useState(null)

  const loadDashboard = async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await api.get('/api/auth/me')
      setDashboard(res.data)
      onRefreshDashboard?.(res.data)
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadDashboard()
  }, [])

  if (loading && !dashboard) {
    return <p className="text-sm text-slate-600">Loading your interview dashboard...</p>
  }

  if (error && !dashboard) {
    return (
      <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
        {error}
      </div>
    )
  }

  if (!dashboard) return null

  const { candidate, session_id, interview_status, completed_count, total_questions, instructions } = dashboard
  const isCompleted = interview_status === 'Completed'
  const isInProgress = interview_status === 'In Progress'

  const handlePrimaryAction = () => {
    if (isCompleted && session_id) {
      navigate(`/results/${session_id}`)
    } else {
      navigate('/instructions')
    }
  }

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-2">
            <div className="inline-flex items-center gap-2 text-xs font-medium text-slate-500">
              <User className="h-3.5 w-3.5" />
              <span>Candidate Profile</span>
            </div>
            <h1 className="text-2xl font-semibold text-slate-900">
              Welcome, {candidate.candidate_name}
            </h1>
            <div className="flex flex-wrap items-center gap-3 text-sm text-slate-600">
              <span className="inline-flex items-center gap-1.5 font-medium text-slate-800">
                <Briefcase className="h-4 w-4 text-slate-500" />
                {candidate.job_title}
              </span>
              <span
                className={`inline-flex items-center gap-1 rounded-full px-3 py-0.5 text-xs font-semibold ${
                  STATUS_BADGE[interview_status] || STATUS_BADGE['Not Started']
                }`}
              >
                {isCompleted ? (
                  <CheckCircle2 className="h-3.5 w-3.5" />
                ) : (
                  <Clock className="h-3.5 w-3.5" />
                )}
                Status: {interview_status}
              </span>
            </div>
            {isInProgress && total_questions > 0 && (
              <p className="text-xs text-slate-500">
                Completed {completed_count} of {total_questions} assessment sections.
              </p>
            )}
          </div>

          <button
            onClick={handlePrimaryAction}
            className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800"
          >
            {isCompleted
              ? 'View Final Report'
              : isInProgress
              ? 'Resume Interview'
              : 'Start Interview'}
            <ArrowRight className="h-4 w-4" />
          </button>
        </div>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex items-center gap-2">
          <FileCheck className="h-4 w-4 text-slate-700" />
          <h2 className="text-base font-semibold text-slate-900">Interview Instructions</h2>
        </div>
        <ul className="mt-4 list-disc space-y-2.5 pl-5 text-sm leading-relaxed text-slate-700">
          {(instructions || []).map((item, idx) => (
            <li key={idx}>{item}</li>
          ))}
        </ul>
      </div>
    </div>
  )
}
