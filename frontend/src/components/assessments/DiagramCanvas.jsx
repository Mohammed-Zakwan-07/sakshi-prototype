import { useEffect, useRef, useState } from 'react'
import {
  Pencil,
  Square,
  Circle,
  ArrowRight,
  Type,
  Eraser,
  Undo2,
  Redo2,
  Trash2,
  Send,
  Sparkles,
  AlertTriangle,
} from 'lucide-react'
import { api, extractApiError } from '../../api/client'

const TOOLS = [
  { id: 'pen', label: 'Pen', icon: Pencil },
  { id: 'rect', label: 'Rectangle', icon: Square },
  { id: 'circle', label: 'Circle', icon: Circle },
  { id: 'arrow', label: 'Arrow', icon: ArrowRight },
  { id: 'text', label: 'Text', icon: Type },
  { id: 'eraser', label: 'Eraser', icon: Eraser },
]

function drawArrow(ctx, x1, y1, x2, y2) {
  const headLen = 12
  const angle = Math.atan2(y2 - y1, x2 - x1)
  ctx.beginPath()
  ctx.moveTo(x1, y1)
  ctx.lineTo(x2, y2)
  ctx.stroke()

  ctx.beginPath()
  ctx.moveTo(x2, y2)
  ctx.lineTo(
    x2 - headLen * Math.cos(angle - Math.PI / 6),
    y2 - headLen * Math.sin(angle - Math.PI / 6)
  )
  ctx.lineTo(
    x2 - headLen * Math.cos(angle + Math.PI / 6),
    y2 - headLen * Math.sin(angle + Math.PI / 6)
  )
  ctx.closePath()
  ctx.fill()
}

function renderElement(ctx, el) {
  ctx.save()
  ctx.strokeStyle = el.tool === 'eraser' ? '#ffffff' : '#0f172a'
  ctx.fillStyle = '#0f172a'
  ctx.lineWidth = el.tool === 'eraser' ? 18 : 2
  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'

  if (el.tool === 'pen' || el.tool === 'eraser') {
    const pts = el.points || []
    if (pts.length > 0) {
      ctx.beginPath()
      ctx.moveTo(pts[0].x, pts[0].y)
      for (let i = 1; i < pts.length; i++) {
        ctx.lineTo(pts[i].x, pts[i].y)
      }
      ctx.stroke()
    }
  } else if (el.tool === 'rect') {
    ctx.strokeRect(el.x1, el.y1, el.x2 - el.x1, el.y2 - el.y1)
  } else if (el.tool === 'circle') {
    const cx = (el.x1 + el.x2) / 2
    const cy = (el.y1 + el.y2) / 2
    const rx = Math.abs(el.x2 - el.x1) / 2
    const ry = Math.abs(el.y2 - el.y1) / 2
    ctx.beginPath()
    ctx.ellipse(cx, cy, Math.max(2, rx), Math.max(2, ry), 0, 0, Math.PI * 2)
    ctx.stroke()
  } else if (el.tool === 'arrow') {
    drawArrow(ctx, el.x1, el.y1, el.x2, el.y2)
  } else if (el.tool === 'text') {
    ctx.font = '600 14px ui-sans-serif, system-ui, sans-serif'
    ctx.fillStyle = '#0f172a'
    ctx.fillText(el.text || '', el.x1, el.y1)
  }
  ctx.restore()
}

export default function DiagramCanvas({
  sessionId,
  question,
  submitting,
  onSubmit,
}) {
  const canvasRef = useRef(null)
  const [activeTool, setActiveTool] = useState('rect')
  const [elements, setElements] = useState([])
  const [redoStack, setRedoStack] = useState([])
  const [draftElement, setDraftElement] = useState(null)
  const [textInputPos, setTextInputPos] = useState(null)
  const [textValue, setTextValue] = useState('')
  const [interpreting, setInterpreting] = useState(false)
  const [interpretation, setInterpretation] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    setElements([])
    setRedoStack([])
    setDraftElement(null)
    setTextInputPos(null)
    setInterpretation(null)
    setError(null)
  }, [question.question_id])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    ctx.fillStyle = '#ffffff'
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    for (const el of elements) {
      renderElement(ctx, el)
    }
    if (draftElement) {
      renderElement(ctx, draftElement)
    }
  }, [elements, draftElement])

  const getCoords = (e) => {
    const canvas = canvasRef.current
    const rect = canvas.getBoundingClientRect()
    const scaleX = canvas.width / rect.width
    const scaleY = canvas.height / rect.height
    return {
      x: (e.clientX - rect.left) * scaleX,
      y: (e.clientY - rect.top) * scaleY,
    }
  }

  const handlePointerDown = (e) => {
    const pos = getCoords(e)
    if (activeTool === 'text') {
      setTextInputPos(pos)
      setTextValue('')
      return
    }
    if (activeTool === 'pen' || activeTool === 'eraser') {
      setDraftElement({ tool: activeTool, points: [pos] })
    } else {
      setDraftElement({ tool: activeTool, x1: pos.x, y1: pos.y, x2: pos.x, y2: pos.y })
    }
  }

  const handlePointerMove = (e) => {
    if (!draftElement) return
    const pos = getCoords(e)
    if (draftElement.tool === 'pen' || draftElement.tool === 'eraser') {
      setDraftElement((prev) => ({
        ...prev,
        points: [...prev.points, pos],
      }))
    } else {
      setDraftElement((prev) => ({
        ...prev,
        x2: pos.x,
        y2: pos.y,
      }))
    }
  }

  const handlePointerUp = () => {
    if (!draftElement) return
    setElements((prev) => [...prev, draftElement])
    setRedoStack([])
    setDraftElement(null)
    setInterpretation(null)
  }

  const commitTextLabel = () => {
    if (textInputPos && textValue.trim()) {
      setElements((prev) => [
        ...prev,
        { tool: 'text', x1: textInputPos.x, y1: textInputPos.y, text: textValue.trim() },
      ])
      setRedoStack([])
      setInterpretation(null)
    }
    setTextInputPos(null)
    setTextValue('')
  }

  const handleUndo = () => {
    if (elements.length === 0) return
    const last = elements[elements.length - 1]
    setElements((prev) => prev.slice(0, -1))
    setRedoStack((prev) => [...prev, last])
    setInterpretation(null)
  }

  const handleRedo = () => {
    if (redoStack.length === 0) return
    const restored = redoStack[redoStack.length - 1]
    setRedoStack((prev) => prev.slice(0, -1))
    setElements((prev) => [...prev, restored])
    setInterpretation(null)
  }

  const handleClear = () => {
    setElements([])
    setRedoStack([])
    setDraftElement(null)
    setTextInputPos(null)
    setInterpretation(null)
    setError(null)
  }

  const exportCanvasBlob = () =>
    new Promise((resolve) => {
      canvasRef.current.toBlob((blob) => resolve(blob), 'image/png')
    })

  const handleAnalyzeDiagram = async () => {
    if (elements.length === 0) {
      setError('Canvas is empty. Please draw your architecture diagram before submitting.')
      return null
    }
    setInterpreting(true)
    setError(null)
    try {
      const blob = await exportCanvasBlob()
      const formData = new FormData()
      formData.append('file', blob, 'architecture_diagram.png')
      const res = await api.post(
        `/api/sessions/${sessionId}/questions/${question.question_id}/diagram`,
        formData
      )
      setInterpretation(res.data)
      return res.data
    } catch (err) {
      setError(extractApiError(err))
      return null
    } finally {
      setInterpreting(false)
    }
  }

  const handleSubmitDiagram = async () => {
    const interp = interpretation || (await handleAnalyzeDiagram())
    if (!interp) return
    await onSubmit({
      question_id: question.question_id,
      assessment_type: 'architecture',
      input_type: 'diagram',
      diagram_interpretation: interp,
      diagram_submitted: true,
    })
  }

  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {TOOLS.map((t) => {
              const Icon = t.icon
              const active = activeTool === t.id
              return (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setActiveTool(t.id)}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium ${
                    active
                      ? 'border-slate-900 bg-slate-900 text-white'
                      : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {t.label}
                </button>
              )
            })}
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={handleUndo}
              disabled={elements.length === 0}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-700 hover:bg-slate-50 disabled:opacity-40"
            >
              <Undo2 className="h-3.5 w-3.5" /> Undo
            </button>
            <button
              type="button"
              onClick={handleRedo}
              disabled={redoStack.length === 0}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-700 hover:bg-slate-50 disabled:opacity-40"
            >
              <Redo2 className="h-3.5 w-3.5" /> Redo
            </button>
            <button
              type="button"
              onClick={handleClear}
              className="inline-flex items-center gap-1 rounded-lg border border-red-200 px-2.5 py-1.5 text-xs text-red-700 hover:bg-red-50"
            >
              <Trash2 className="h-3.5 w-3.5" /> Clear
            </button>
          </div>
        </div>

        <div className="relative mt-3 overflow-hidden rounded-lg border border-slate-300 bg-white">
          <canvas
            ref={canvasRef}
            width={900}
            height={480}
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={handlePointerUp}
            className="block w-full cursor-crosshair touch-none bg-white"
          />

          {textInputPos && (
            <div
              className="absolute flex items-center gap-1 rounded border border-slate-400 bg-white p-1 shadow"
              style={{
                left: `${Math.min(80, (textInputPos.x / 900) * 100)}%`,
                top: `${Math.min(85, (textInputPos.y / 480) * 100)}%`,
              }}
            >
              <input
                type="text"
                autoFocus
                value={textValue}
                onChange={(e) => setTextValue(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault()
                    commitTextLabel()
                  } else if (e.key === 'Escape') {
                    setTextInputPos(null)
                  }
                }}
                placeholder="Label..."
                className="w-36 px-1.5 py-0.5 text-xs focus:outline-none"
              />
              <button
                type="button"
                onClick={commitTextLabel}
                className="rounded bg-slate-900 px-2 py-0.5 text-[11px] text-white"
              >
                Add
              </button>
            </div>
          )}
        </div>

        <p className="mt-2 text-[11px] text-slate-500">
          Tip: Use Rectangles/Circles for components, Text to label them clearly, and Arrows to show data flow direction.
        </p>

        {error && (
          <div className="mt-3 rounded-lg border border-red-200 bg-red-50 p-3 text-xs text-red-800">
            {error}
          </div>
        )}

        {interpretation && (
          <div
            className={`mt-3 rounded-lg border p-3 text-xs ${
              interpretation.confidence === 'low' || interpretation.confidence === 'uncertain'
                ? 'border-amber-200 bg-amber-50 text-amber-900'
                : 'border-slate-200 bg-slate-50 text-slate-800'
            }`}
          >
            <div className="flex items-center justify-between font-semibold">
              <span className="inline-flex items-center gap-1.5">
                {interpretation.confidence === 'low' || interpretation.confidence === 'uncertain' ? (
                  <AlertTriangle className="h-4 w-4 text-amber-700" />
                ) : (
                  <Sparkles className="h-4 w-4 text-slate-700" />
                )}
                Vision Interpretation (Qwen2.5-VL)
              </span>
              <span className="capitalize">Confidence: {interpretation.confidence}</span>
            </div>
            <p className="mt-1">{interpretation.interpretation_summary}</p>
            {interpretation.components_detected?.length > 0 && (
              <p className="mt-1">
                <strong>Detected Components:</strong> {interpretation.components_detected.join(', ')}
              </p>
            )}
            {interpretation.uncertainty_reason && (
              <p className="mt-1 text-amber-800">
                <strong>Uncertainty Note:</strong> {interpretation.uncertainty_reason}
              </p>
            )}
          </div>
        )}

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            onClick={handleAnalyzeDiagram}
            disabled={interpreting || submitting || elements.length === 0}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-medium text-slate-800 hover:bg-slate-50 disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" />
            {interpreting ? 'Interpreting via Qwen2.5-VL...' : 'Preview Diagram Recognition'}
          </button>

          <button
            type="button"
            onClick={handleSubmitDiagram}
            disabled={interpreting || submitting || elements.length === 0}
            className="inline-flex items-center gap-2 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
            {submitting
              ? 'Evaluating Architecture...'
              : interpreting
              ? 'Analyzing Diagram...'
              : 'Submit Diagram'}
          </button>
        </div>
      </div>
    </div>
  )
}
