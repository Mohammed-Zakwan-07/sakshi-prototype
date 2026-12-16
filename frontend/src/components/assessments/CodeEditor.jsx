import { useEffect, useState } from 'react'
import Editor from '@monaco-editor/react'
import { Send, Terminal } from 'lucide-react'

export default function CodeEditor({
  question,
  initialDraft,
  onDraftChange,
  submitting,
  onSubmit,
}) {
  const defaultStarter =
    question.starter_code ||
    `def ${question.function_name || 'solution'}():\n    # Write your Python solution here\n    pass\n`

  const [code, setCode] = useState(initialDraft?.code ?? defaultStarter)
  const [submitError, setSubmitError] = useState(null)
  const [monacoFailed, setMonacoFailed] = useState(false)

  useEffect(() => {
    setCode(initialDraft?.code ?? defaultStarter)
    setSubmitError(null)
  }, [question.question_id])

  const handleCodeChange = (val) => {
    const next = val ?? ''
    setCode(next)
    onDraftChange?.({ code: next })
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!code.trim()) {
      setSubmitError('Please write your Python solution before submitting.')
      return
    }
    setSubmitError(null)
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
          <button
            type="button"
            onClick={() => setMonacoFailed((v) => !v)}
            className="text-[11px] text-slate-500 hover:text-slate-800"
          >
            {monacoFailed ? 'Use Monaco Editor' : 'Use Plain Editor'}
          </button>
        </div>

        {!monacoFailed ? (
          <div className="h-80 w-full bg-slate-950">
            <Editor
              height="320px"
              defaultLanguage="python"
              theme="vs-dark"
              value={code}
              onChange={handleCodeChange}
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
            onChange={(e) => handleCodeChange(e.target.value)}
            spellCheck={false}
            className="w-full bg-slate-950 p-4 font-mono text-xs text-slate-100 focus:outline-none"
          />
        )}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-slate-50 px-4 py-3">
          <span className="text-xs text-slate-500">
            Submission-only review: write your complete solution and submit before the timer ends.
          </span>

          <button
            type="submit"
            disabled={submitting || !code.trim()}
            className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
            {submitting ? 'Submitting Code...' : 'Submit Code'}
          </button>
        </div>
      </div>

      {submitError && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
          {submitError}
        </div>
      )}

      {visibleTestCases.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Sample Examples ({visibleTestCases.length})
          </h3>
          <div className="mt-2.5 space-y-2">
            {visibleTestCases.map((tc, i) => (
              <div
                key={i}
                className="rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-xs"
              >
                <div className="font-medium text-slate-800">
                  {tc.description || `Example ${i + 1}`}
                </div>
                <div className="mt-1 font-mono text-[11px] text-slate-600">
                  Input: {tc.input || '""'} → Expected: {tc.expected_output}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </form>
  )
}
