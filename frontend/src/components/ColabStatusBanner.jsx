import { useEffect, useState } from 'react'
import { RefreshCw, AlertTriangle } from 'lucide-react'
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

  if (status.loading) return null

  const connected = status.data?.colab_connected
  if (!status.error && connected) {
    return null
  }

  return (
    <div className="mb-6 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900">
      <div className="flex items-center gap-2">
        <AlertTriangle className="h-4 w-4 shrink-0" />
        <span>
          <strong>Assessment Service Unavailable:</strong>{' '}
          {status.error
            ? status.error
            : 'The interview evaluation service is currently offline. Please try again shortly or contact your interview coordinator.'}
        </span>
      </div>

      <button
        onClick={fetchHealth}
        disabled={status.loading}
        className="inline-flex items-center gap-1 rounded border border-amber-300 bg-white px-2.5 py-1 text-xs font-medium text-amber-900 hover:bg-amber-100 disabled:opacity-50"
      >
        <RefreshCw className={`h-3.5 w-3.5 ${status.loading ? 'animate-spin' : ''}`} />
        Retry
      </button>
    </div>
  )
}
