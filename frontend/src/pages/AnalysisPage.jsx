import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ArrowRight, CheckCircle2, AlertCircle } from 'lucide-react'
import { api, extractApiError } from '../api/client'

export default function AnalysisPage() {
  const { sessionId } = useParams()
  const navigate = useNavigate()
  const [session, setSession] = useState(null)
  const [loading, setLoading] = useState(true)
  const [analyzing, setAnalyzing] = useState(false)
  const [error, setError] = useState(null)

  const loadSession = async () => {
    setLoading(true)
    setError(null)
    try {
      const res = await api.get(`/api/sessions/${sessionId}`)
      setSession(res.data)
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadSession()
  }, [sessionId])

  const rerunAnalysis = async () => {
    setAnalyzing(true)
    setError(null)
    try {
      await api.post(`/api/sessions/${sessionId}/analyze`)
      await loadSession()
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setAnalyzing(false)
    }
  }

  if (loading) return <p className="text-sm text-slate-600">Loading candidate analysis...</p>
  if (error) return <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>
  if (!session) return null

  const analysis = session.analysis

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">
            Candidate Analysis: {session.candidate_name}
          </h1>
          <p className="mt-1 text-sm text-slate-600">Session ID: {session.id}</p>
        </div>

        <div className="flex items-center gap-3">
          {!analysis && (
            <button
              onClick={rerunAnalysis}
              disabled={analyzing}
              className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
            >
              {analyzing ? 'Analyzing...' : 'Run Analysis'}
            </button>
          )}
          <button
            onClick={() => navigate(`/interview/${session.id}`)}
            className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800"
          >
            Start Interview
            <ArrowRight className="h-4 w-4" />
          </button>
        </div>
      </div>

      {analysis ? (
        <div className="space-y-6">
          <div className="grid gap-6 md:grid-cols-3">
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <div className="text-xs font-medium uppercase tracking-wider text-slate-500">Match Score</div>
              <div className="mt-2 text-4xl font-bold text-slate-900">{analysis.match_score}%</div>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm md:col-span-2">
              <div className="text-xs font-medium uppercase tracking-wider text-slate-500">Summary</div>
              <p className="mt-2 text-sm leading-relaxed text-slate-700">{analysis.summary}</p>
            </div>
          </div>

          <div className="grid gap-6 md:grid-cols-2">
            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-emerald-800">
                <CheckCircle2 className="h-4 w-4" /> Strengths
              </h2>
              <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm text-slate-700">
                {(analysis.strengths || []).map((s, i) => (
                  <li key={i}>{s}</li>
                ))}
              </ul>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-amber-800">
                <AlertCircle className="h-4 w-4" /> Gaps to Probe
              </h2>
              <ul className="mt-3 list-disc space-y-1.5 pl-5 text-sm text-slate-700">
                {(analysis.gaps || []).map((g, i) => (
                  <li key={i}>{g}</li>
                ))}
              </ul>
            </div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
            <h2 className="text-sm font-semibold text-slate-900">Recommended Interview Topics</h2>
            <div className="mt-3 flex flex-wrap gap-2">
              {(analysis.recommended_topics || []).map((topic, i) => (
                <span key={i} className="rounded-full bg-slate-100 px-3 py-1 text-xs font-medium text-slate-800">
                  {topic}
                </span>
              ))}
            </div>
          </div>
        </div>
      ) : (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-6 text-sm text-amber-900">
          Analysis has not been run for this session yet. Click <strong>Run Analysis</strong> above.
        </div>
      )}
    </div>
  )
}
