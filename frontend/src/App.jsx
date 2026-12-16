import { useEffect, useState } from 'react'
import { BrowserRouter, Link, Navigate, Route, Routes } from 'react-router-dom'
import { LogOut } from 'lucide-react'
import ColabStatusBanner from './components/ColabStatusBanner'
import LoginPage from './pages/LoginPage'
import DashboardPage from './pages/DashboardPage'
import InstructionsPage from './pages/InstructionsPage'
import InterviewPage from './pages/InterviewPage'
import ResultsPage from './pages/ResultsPage'
import {
  api,
  clearAuthToken,
  getAuthToken,
  setUnauthorizedHandler,
} from './api/client'

function ProtectedRoute({ isAuthenticated, loading, children }) {
  if (loading) {
    return <p className="text-sm text-slate-600">Restoring candidate session...</p>
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />
  }
  return children
}

export default function App() {
  const [dashboard, setDashboard] = useState(null)
  const [loadingAuth, setLoadingAuth] = useState(Boolean(getAuthToken()))

  const loadAuthenticatedCandidate = async () => {
    const token = getAuthToken()
    if (!token) {
      setDashboard(null)
      setLoadingAuth(false)
      return
    }
    setLoadingAuth(true)
    try {
      const res = await api.get('/api/auth/me')
      setDashboard(res.data)
    } catch {
      clearAuthToken()
      setDashboard(null)
    } finally {
      setLoadingAuth(false)
    }
  }

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setDashboard(null)
    })
    loadAuthenticatedCandidate()
  }, [])

  const handleLogout = async () => {
    try {
      await api.post('/api/auth/logout')
    } catch {
      // ignore network error on logout
    } finally {
      clearAuthToken()
      setDashboard(null)
    }
  }

  const isAuthenticated = Boolean(dashboard?.candidate)

  return (
    <BrowserRouter>
      <div className="min-h-screen bg-slate-50">
        <header className="border-b border-slate-200 bg-white">
          <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5">
            <Link to="/" className="text-base font-bold tracking-tight text-slate-900">
              SAKSHI Assessment Portal
            </Link>
            <div className="flex items-center gap-4">
              {isAuthenticated ? (
                <>
                  <div className="hidden text-right sm:block">
                    <div className="text-xs font-semibold text-slate-900">
                      {dashboard.candidate.candidate_name}
                    </div>
                    <div className="text-[11px] text-slate-500">
                      {dashboard.candidate.job_title}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={handleLogout}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                  >
                    <LogOut className="h-3.5 w-3.5" />
                    Logout
                  </button>
                </>
              ) : (
                <span className="text-xs text-slate-500">
                  Candidate Assessment Platform
                </span>
              )}
            </div>
          </div>
        </header>

        <main className="mx-auto max-w-6xl px-4 py-6">
          {isAuthenticated && <ColabStatusBanner />}
          <Routes>
            <Route
              path="/login"
              element={
                isAuthenticated ? (
                  <Navigate to="/" replace />
                ) : (
                  <LoginPage onLoginSuccess={loadAuthenticatedCandidate} />
                )
              }
            />
            <Route
              path="/"
              element={
                <ProtectedRoute isAuthenticated={isAuthenticated} loading={loadingAuth}>
                  <DashboardPage
                    dashboard={dashboard}
                    onRefreshDashboard={setDashboard}
                  />
                </ProtectedRoute>
              }
            />
            <Route
              path="/instructions"
              element={
                <ProtectedRoute isAuthenticated={isAuthenticated} loading={loadingAuth}>
                  <InstructionsPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/interview/:sessionId"
              element={
                <ProtectedRoute isAuthenticated={isAuthenticated} loading={loadingAuth}>
                  <InterviewPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/results/:sessionId"
              element={
                <ProtectedRoute isAuthenticated={isAuthenticated} loading={loadingAuth}>
                  <ResultsPage />
                </ProtectedRoute>
              }
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  )
}
