import { useEffect, useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { FileText, Upload, ArrowRight } from 'lucide-react'
import { api, extractApiError } from '../api/client'

export default function UploadPage() {
  const navigate = useNavigate()
  const [candidateName, setCandidateName] = useState('')
  const [jdText, setJdText] = useState('')
  const [resumeText, setResumeText] = useState('')
  const [jdFile, setJdFile] = useState(null)
  const [resumeFile, setResumeFile] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState(null)
  const [sessions, setSessions] = useState([])

  useEffect(() => {
    api
      .get('/api/sessions')
      .then((res) => setSessions(res.data.sessions || []))
      .catch(() => {})
  }, [])

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError(null)
    setSubmitting(true)
    try {
      const formData = new FormData()
      formData.append('candidate_name', candidateName.trim() || 'Candidate')
      if (jdFile) formData.append('jd_file', jdFile)
      if (jdText.trim()) formData.append('jd_text', jdText.trim())
      if (resumeFile) formData.append('resume_file', resumeFile)
      if (resumeText.trim()) formData.append('resume_text', resumeText.trim())

      const uploadRes = await api.post('/api/sessions/upload', formData)
      const sessionId = uploadRes.data.id

      await api.post(`/api/sessions/${sessionId}/analyze`)
      navigate(`/analysis/${sessionId}`)
    } catch (err) {
      setError(extractApiError(err))
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="space-y-8">
      <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-900">New Interview Session</h1>
        <p className="mt-1 text-sm text-slate-600">
          Upload a Job Description and Candidate Resume (PDF or pasted text). PDF extraction runs locally via PyMuPDF; AI analysis runs on Google Colab.
        </p>

        {error && (
          <div className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="mt-6 space-y-6">
          <div>
            <label className="block text-sm font-medium text-slate-700">Candidate Name</label>
            <input
              type="text"
              value={candidateName}
              onChange={(e) => setCandidateName(e.target.value)}
              placeholder="e.g. Alex Rivera"
              className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
            />
          </div>

          <div className="grid gap-6 md:grid-cols-2">
            <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-4">
              <div className="flex items-center justify-between">
                <label className="text-sm font-medium text-slate-800">Job Description</label>
                <label className="inline-flex cursor-pointer items-center gap-1.5 rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100">
                  <Upload className="h-3.5 w-3.5" />
                  {jdFile ? jdFile.name : 'Upload PDF'}
                  <input
                    type="file"
                    accept=".pdf,.txt"
                    className="hidden"
                    onChange={(e) => setJdFile(e.target.files?.[0] || null)}
                  />
                </label>
              </div>
              <textarea
                rows={7}
                value={jdText}
                onChange={(e) => setJdText(e.target.value)}
                placeholder="Or paste job description text here..."
                className="w-full rounded-lg border border-slate-300 bg-white p-2.5 text-sm focus:border-slate-900 focus:outline-none"
              />
            </div>

            <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-4">
              <div className="flex items-center justify-between">
                <label className="text-sm font-medium text-slate-800">Candidate Resume</label>
                <label className="inline-flex cursor-pointer items-center gap-1.5 rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100">
                  <FileText className="h-3.5 w-3.5" />
                  {resumeFile ? resumeFile.name : 'Upload PDF'}
                  <input
                    type="file"
                    accept=".pdf,.txt"
                    className="hidden"
                    onChange={(e) => setResumeFile(e.target.files?.[0] || null)}
                  />
                </label>
              </div>
              <textarea
                rows={7}
                value={resumeText}
                onChange={(e) => setResumeText(e.target.value)}
                placeholder="Or paste resume text here..."
                className="w-full rounded-lg border border-slate-300 bg-white p-2.5 text-sm focus:border-slate-900 focus:outline-none"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {submitting ? 'Uploading & Analyzing via Colab...' : 'Upload & Analyze Candidate'}
            <ArrowRight className="h-4 w-4" />
          </button>
        </form>
      </div>

      {sessions.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">Recent Sessions</h2>
          <div className="mt-4 divide-y divide-slate-200">
            {sessions.map((s) => (
              <div key={s.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                <div>
                  <span className="font-medium text-slate-900">{s.candidate_name}</span>
                  <span className="ml-2 rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-600">
                    {s.status}
                  </span>
                  {s.match_score !== null && (
                    <span className="ml-2 text-xs text-slate-500">Match: {s.match_score}%</span>
                  )}
                  {s.overall_score !== null && (
                    <span className="ml-2 text-xs font-medium text-emerald-700">
                      Score: {s.overall_score}/100 ({s.recommendation})
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-3">
                  <Link to={`/analysis/${s.id}`} className="text-xs font-medium text-slate-700 hover:underline">
                    Analysis
                  </Link>
                  <Link to={`/interview/${s.id}`} className="text-xs font-medium text-slate-700 hover:underline">
                    Interview
                  </Link>
                  {s.status === 'completed' && (
                    <Link to={`/results/${s.id}`} className="text-xs font-medium text-emerald-700 hover:underline">
                      Results
                    </Link>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}
