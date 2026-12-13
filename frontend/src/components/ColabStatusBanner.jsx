import { useEffect, useState } from 'react'
import { RefreshCw, Wifi, WifiOff } from 'lucide-react'
import { api, extractApiError } from '../api/client'

export default function ColabStatusBanner() {
  const [status, setStatus] = useState({ loading: true, data: null, error: null })

  const fetchHealth = async () => {
    setStatus((prev) => ({ ...prev, loading: true, error: null }))
    try {
      const res = await api.get('/api/health')
      setStatus({ loading: false, data: res.data, error: null })
    } catch (err) {
      setStatus({ loading: false, data: null, error: extractApiError(err) })
    }
  }

  useEffect(() => {
    fetchHealth()
  }, [])

  if (status.error) {
    return (
      <div className="mb-6 flex items-center justify-between rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
        <div className="flex items-center gap-2">
          <WifiOff className="h-4 w-4 shrink-0" />
          <span>
            <strong>Local Backend Offline:</strong> {status.error}
          </span>
        </div>
        <button
          onClick={fetchHealth}
          className="inline-flex items-center gap-1 rounded border border-red-300 bg-white px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-100"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Retry
        </button>
      </div>
    )
  }

  const connected = status.data?.colab_connected
  const configured = status.data?.colab_configured

  return (
    <div
      className={`mb-6 flex flex-wrap items-center justify-between gap-2 rounded-lg border px-4 py-3 text-sm ${
        connected
          ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
          : 'border-amber-200 bg-amber-50 text-amber-900'
      }`}
    >
      <div className="flex items-center gap-2">
        {connected ? <Wifi className="h-4 w-4 shrink-0" /> : <WifiOff className="h-4 w-4 shrink-0" />}
        {status.loading ? (
          <span>Checking Colab inference connection...</span>
        ) : connected ? (
          <span>
            <strong>Colab GPU Connected</strong>
            {status.data?.colab_memory?.gpu_name ? ` (${status.data.colab_memory.gpu_name})` : ''}
          </span>
        ) : (
          <span>
            <strong>Colab Disconnected:</strong>{' '}
            {configured
              ? status.data?.colab_error || 'Tunnel unreachable.'
              : 'Set COLAB_BASE_URL in backend/.env after running colab/ai_inference_server.ipynb.'}
          </span>
        )}
      </div>

      <button
        onClick={fetchHealth}
        disabled={status.loading}
        className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
      >
        <RefreshCw className={`h-3.5 w-3.5 ${status.loading ? 'animate-spin' : ''}`} />
        Refresh Status
      </button>
    </div>
  )
}
