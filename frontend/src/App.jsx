import { BrowserRouter, Link, Route, Routes } from 'react-router-dom'
import ColabStatusBanner from './components/ColabStatusBanner'
import UploadPage from './pages/UploadPage'
import AnalysisPage from './pages/AnalysisPage'
import InterviewPage from './pages/InterviewPage'
import ResultsPage from './pages/ResultsPage'

export default function App() {
  return (
    <BrowserRouter>
      <div className="min-h-screen bg-slate-50">
        <header className="border-b border-slate-200 bg-white">
          <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5">
            <Link to="/" className="text-base font-bold tracking-tight text-slate-900">
              SAKSHI AI Interview Platform
            </Link>
            <span className="text-xs text-slate-500">
              Multimodal Assessment • Local FastAPI + Remote Colab GPU
            </span>
          </div>
        </header>

        <main className="mx-auto max-w-6xl px-4 py-6">
          <ColabStatusBanner />
          <Routes>
            <Route path="/" element={<UploadPage />} />
            <Route path="/analysis/:sessionId" element={<AnalysisPage />} />
            <Route path="/interview/:sessionId" element={<InterviewPage />} />
            <Route path="/results/:sessionId" element={<ResultsPage />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  )
}
