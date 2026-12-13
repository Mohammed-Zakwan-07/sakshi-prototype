import { useEffect, useState } from 'react'
import Editor from '@monaco-editor/react'
import { Play, Send, AlertTriangle, CheckCircle2, XCircle, Terminal } from 'lucide-react'
import { api, extractApiError } from '../../api/client'

export default function CodeEditor({
  sessionId,
  question,
  sandboxEnabled,
  submitting,
  onSubmit,
}) {
  const [code, setCode] = useState(
    question.starter_code ||
      `def ${question.function_name || 'solution'}():\n    # Write your Python solution here\n    pass\n`
  )
  const [running, setRunning] = useState(false)
  const [execResult, setExecResult] = useState(null)
  const [runError, setRunError] = useState(null)
  const [monacoFailed, setMonacoFailed] = useState(false)

  useEffect(() => {
    setCode(
      question.starter_code ||
        `def ${question.function_name || 'solution'}():\n    # Write your Python solution here\n    pass\n`
    )
    setExecResult(null)
    setRunError(null)
  }, [question.question_id])

  const handleRunCode = async () => {
    if (!code.trim()) {
      setRunError('Please enter Python code before running tests.')
      return
    }
    setRunning(true)
    setRunError(null)
    try {
      const res = await api.post(`/api/sessions/${sessionId}/code/run`, {
        question_id: question.question_id,
        code,
        language: 'python',
      })
      setExecResult(res.data)
    } catch (err) {
      setRunError(extractApiError(err))
    } finally {
      setRunning(false)
    }
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!code.trim()) {
      setRunError('Please write your Python solution before submitting.')
      return
    }
    setRunError(null)
    await onSubmit({
      question_id: question.question_id,
      assessment_type: 'coding',
      input_type: 'code',
      code,
    })
  }

  const visibleTestCases = (question.test_cases || []).filter((tc) => !tc.is_hidden)

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      {!sandboxEnabled && (
        <div className="flex items-start gap-2.5 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <div>
            <strong>Isolated Code Sandbox Disabled:</strong> Live code execution is disabled until an isolated sandbox service (<code>CODE_SANDBOX_MODE</code> / <code>CODE_SANDBOX_URL</code>) is configured. You can still write and submit your Python solution for static quality review.
          </div>
        </div>
      )}

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-4 py-2.5">
          <div className="flex items-center gap-2 text-xs font-medium text-slate-700">
            <Terminal className="h-4 w-4 text-slate-500" />
            <span>Python 3 Editor</span>
            {question.function_name && (
              <span className="rounded bg-slate-200 px-2 py-0.5 font-mono text-[11px] text-slate-800">
                def {question.function_name}(...)
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setMonacoFailed((v) => !v)}
              className="text-[11px] text-slate-500 hover:text-slate-800"
            >
              {monacoFailed ? 'Use Monaco Editor' : 'Use Plain Editor'}
            </button>
          </div>
        </div>

        {!monacoFailed ? (
          <div className="h-80 w-full bg-slate-950">
            <Editor
              height="320px"
              defaultLanguage="python"
              theme="vs-dark"
              value={code}
              onChange={(val) => setCode(val ?? '')}
              loading={
                <div className="flex h-full items-center justify-center text-xs text-slate-400">
                  Loading Python code editor...
                </div>
              }
              options={{
                minimap: { enabled: false },
                fontSize: 13,
                lineNumbers: 'on',
                scrollBeyondLastLine: false,
                automaticLayout: true,
                tabSize: 4,
              }}
            />
          </div>
        ) : (
          <textarea
            rows={14}
            value={code}
            onChange={(e) => setCode(e.target.value)}
            spellCheck={false}
            className="w-full bg-slate-950 p-4 font-mono text-xs text-slate-100 focus:outline-none"
          />
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-slate-50 px-4 py-3">
          <button
            type="button"
            onClick={handleRunCode}
            disabled={running || submitting}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-medium text-slate-800 hover:bg-slate-100 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            {running ? 'Running Tests...' : 'Run Code'}
          </button>

          <button
            type="submit"
            disabled={submitting || !code.trim()}
            className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
            {submitting ? 'Evaluating Solution...' : 'Submit Solution'}
          </button>
        </div>
      </div>

      {runError && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
          {runError}
        </div>
      )}

      {visibleTestCases.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Sample Test Cases ({visibleTestCases.length})
          </h3>
          <div className="mt-2.5 space-y-2">
            {visibleTestCases.map((tc, i) => (
              <div
                key={i}
                className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs"
              >
                <div className="font-medium text-slate-800">
                  {tc.description || `Case ${i + 1}`}
                </div>
                <div className="mt-1 font-mono text-[11px] text-slate-600">
                  Input: {tc.input || '""'} → Expected: {tc.expected_output}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {execResult && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Execution Output
            </h3>
            <span
              className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                execResult.execution_status === 'passed'
                  ? 'bg-emerald-100 text-emerald-800'
                  : execResult.execution_status === 'sandbox_unavailable'
                  ? 'bg-amber-100 text-amber-800'
                  : 'bg-red-100 text-red-800'
              }`}
            >
              {execResult.execution_status}
              {execResult.execution_enabled
                ? ` (${execResult.passed_count}/${execResult.total_count} passed)`
                : ''}
            </span>
          </div>

          {execResult.error_message && (
            <p className="mt-2 rounded bg-red-50 p-2.5 text-xs text-red-800">
              {execResult.error_message}
            </p>
          )}

          {execResult.stderr && (
            <pre className="mt-2 overflow-x-auto rounded bg-slate-900 p-2.5 font-mono text-[11px] text-red-300">
              {execResult.stderr}
            </pre>
          )}

          {execResult.test_results?.length > 0 && (
            <div className="mt-3 space-y-2">
              {execResult.test_results.map((tr) => (
                <div
                  key={tr.test_index}
                  className={`flex items-start justify-between gap-2 rounded-lg border p-2.5 text-xs ${
                    tr.passed
                      ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                      : 'border-red-200 bg-red-50 text-red-900'
                  }`}
                >
                  <div className="flex items-start gap-2">
                    {tr.passed ? (
                      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" />
                    ) : (
                      <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-700" />
                    )}
                    <div>
                      <div className="font-medium">
                        Test {tr.test_index}: {tr.description || (tr.passed ? 'Passed' : 'Failed')}
                      </div>
                      <div className="mt-0.5 font-mono text-[11px]">
                        Expected: {tr.expected} | Actual: {tr.actual}
                      </div>
                      {tr.error && <div className="mt-0.5 text-red-700">{tr.error}</div>}
                    </div>
                  </div>
                  {tr.runtime_ms != null && (
                    <span className="text-[11px] opacity-75">{tr.runtime_ms} ms</span>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </form>
  )
}
