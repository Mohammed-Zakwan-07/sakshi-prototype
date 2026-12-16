import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { ArrowRight, CheckCircle2, AlertCircle, SlidersHorizontal } from 'lucide-react'
import { api, extractApiError, generatePlanSectionWise } from '../api/client'

const SECTION_LABELS = {
  coding: 'Coding Assessment (Python Editor)',
  hr_behavioral: 'HR & Behavioral Assessment (Voice)',
  architecture: 'System & Compiler Architecture (Diagram)',
  written_expression: 'Creative & Written Expression (Text)',
}

export default function AnalysisPage() {
  const { sessionId } = useParams()
  const navigate = useNavigate()
  const [session, setSession] = useState(null)
  const [platformConfig, setPlatformConfig] = useState(null)
  const [difficulty, setDifficulty] = useState('medium')
  const [loading, setLoading] = useState(true)
  const [analyzing, setAnalyzing] = useState(false)
  const [planning, setPlanning] = useState(false)
  const [planProgress, setPlanProgress] = useState('')
  const [error, setError] = useState(null)

  const loadData = async () => {
    setLoading(true)
    setError(null)
    try {
      const [sessRes, cfgRes] = await Promise.all([
        api.get(`/api/sessions/${sessionId}`),
        api.get('/api/config'),
      ])
      setSession(sessRes.data)
      setPlatformConfig(cfgRes.data)
      if (cfgRes.data?.default_difficulty) {
        setDifficulty(cfgRes.data.default_difficulty)
      }
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadData()
  }, [sessionId])

  const rerunAnalysis = async () => {
    setAnalyzing(true)
    setError(null)
    try {
      await api.post(`/api/sessions/${sessionId}/analyze`)
      await loadData()
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setAnalyzing(false)
    }
  }

  const handleStartStructuredInterview = async () => {
    if (session?.interview_plan?.questions?.length > 0) {
      navigate(`/interview/${session.id}`)
      return
    }
    setPlanning(true)
    setPlanProgress('Starting assessment generation...')
    setError(null)
    try {
      await generatePlanSectionWise(
        sessionId,
        {
          section_order: platformConfig?.section_order || [
            'coding',
            'hr_behavioral',
            'architecture',
            'written_expression',
          ],
          section_counts: platformConfig?.section_counts || {
            coding: 1,
            hr_behavioral: 1,
            architecture: 1,
            written_expression: 1,
          },
          difficulty,
        },
        setPlanProgress
      )
      navigate(`/interview/${session.id}`)
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setPlanning(false)
      setPlanProgress('')
    }
  }

  if (loading) return <p className="text-sm text-slate-600">Loading candidate analysis...</p>
  if (!session && error) {
    return <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>
  }
  if (!session) return null

  const analysis = session.analysis
  const existingPlan = session.interview_plan

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">
            Candidate Analysis: {session.candidate_name}
          </h1>
          <p className="mt-1 text-sm text-slate-600">Session ID: {session.id}</p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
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
            onClick={handleStartStructuredInterview}
            disabled={planning}
            className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {planning
              ? planProgress || 'Generating Assessment Plan via Colab...'
              : existingPlan
              ? 'Resume Structured Interview'
              : 'Generate Assessment Plan & Start'}
            <ArrowRight className="h-4 w-4" />
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {error}
        </div>
      )}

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

      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <SlidersHorizontal className="h-4 w-4 text-slate-700" />
            <h2 className="text-sm font-semibold text-slate-900">Structured Assessment Sequence</h2>
          </div>
          {!existingPlan && (
            <div className="flex items-center gap-2 text-xs">
              <label className="font-medium text-slate-600">Difficulty:</label>
              <select
                value={difficulty}
                onChange={(e) => setDifficulty(e.target.value)}
                className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs text-slate-800"
              >
                <option value="easy">Easy</option>
                <option value="medium">Medium</option>
                <option value="hard">Hard</option>
              </select>
            </div>
          )}
        </div>

        <p className="mt-1 text-xs text-slate-500">
          Each assessment category enforces its required input modality automatically. Candidates cannot switch answer formats.
        </p>

        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {(platformConfig?.section_order || ['coding', 'hr_behavioral', 'architecture', 'written_expression']).map(
            (sec, idx) => (
              <div key={sec} className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs">
                <div className="font-semibold text-slate-900">
                  {idx + 1}. {SECTION_LABELS[sec] || sec}
                </div>
                <div className="mt-1 text-slate-600">
                  Questions: {platformConfig?.section_counts?.[sec] ?? 1}
                </div>
              </div>
            )
          )}
        </div>
      </div>
    </div>
  )
}
