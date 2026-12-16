import { useEffect, useState } from 'react'
import { Send, FileText } from 'lucide-react'

const SUBTYPE_LABELS = {
  essay: 'Essay',
  technical_explanation: 'Technical Explanation',
  creative_writing: 'Creative Writing',
  workplace_problem: 'Workplace Problem Solving',
  customer_response: 'Customer Communication',
}

export default function WritingEditor({
  question,
  initialDraft,
  onDraftChange,
  submitting,
  onSubmit,
}) {
  const [text, setText] = useState(initialDraft?.written_text || '')
  const [error, setError] = useState(null)

  useEffect(() => {
    setText(initialDraft?.written_text || '')
    setError(null)
  }, [question.question_id])

  const handleChange = (val) => {
    setText(val)
    onDraftChange?.({ written_text: val })
  }

  const trimmed = text.trim()
  const wordCount = trimmed ? trimmed.split(/\s+/).length : 0
  const charCount = text.length
  const wordLimit = question.word_limit
  const subtypeLabel = SUBTYPE_LABELS[question.writing_subtype] || 'Written Expression'

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (!trimmed) {
      setError('Please write your response before submitting.')
      return
    }
    setError(null)
    await onSubmit({
      question_id: question.question_id,
      assessment_type: 'written_expression',
      input_type: 'text',
      written_text: trimmed,
    })
  }

  return (
    <form onSubmit={handleSubmit} className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <FileText className="h-4 w-4 text-slate-600" />
          <span className="text-sm font-semibold text-slate-900">Written Response</span>
          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
            {subtypeLabel}
          </span>
          {question.time_limit_seconds && (
            <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs text-slate-600">
              Time Limit: {Math.round(question.time_limit_seconds / 60)} min
            </span>
          )}
        </div>

        <div className="flex items-center gap-3 text-xs text-slate-500">
          <span>
            Words: <strong className="text-slate-800">{wordCount}</strong>
            {wordLimit ? ` / ${wordLimit.min_words}–${wordLimit.max_words}` : ''}
          </span>
          <span>
            Characters: <strong className="text-slate-800">{charCount}</strong>
          </span>
        </div>
      </div>

      <textarea
        rows={12}
        value={text}
        onChange={(e) => handleChange(e.target.value)}
        placeholder="Compose your written response here..."
        className="mt-4 w-full rounded-lg border border-slate-300 p-4 text-sm leading-relaxed text-slate-900 focus:border-slate-900 focus:outline-none"
      />

      {wordLimit && wordCount > 0 && (
        <p
          className={`mt-2 text-xs ${
            wordCount < wordLimit.min_words || wordCount > wordLimit.max_words
              ? 'text-amber-700'
              : 'text-emerald-700'
          }`}
        >
          {wordCount < wordLimit.min_words
            ? `Suggested minimum is ${wordLimit.min_words} words (${wordLimit.min_words - wordCount} more recommended).`
            : wordCount > wordLimit.max_words
            ? `Suggested maximum is ${wordLimit.max_words} words (${wordCount - wordLimit.max_words} over).`
            : 'Word count is within the suggested guideline.'}
        </p>
      )}

      {error && (
        <div className="mt-3 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
          {error}
        </div>
      )}

      <div className="mt-4 flex justify-end">
        <button
          type="submit"
          disabled={submitting || !trimmed}
          className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          <Send className="h-4 w-4" />
          {submitting ? 'Submitting Response...' : 'Submit Answer'}
        </button>
      </div>
    </form>
  )
}
