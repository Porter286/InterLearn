import { getDocument, GlobalWorkerOptions, TextLayer, type PDFDocumentProxy, type RenderTask } from 'pdfjs-dist'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import 'pdfjs-dist/web/pdf_viewer.css'
import { useEffect, useRef, useState } from 'react'
import type { Anchor, AnchorDraft } from './types'

GlobalWorkerOptions.workerSrc = workerUrl

export default function PdfReader({ url, page, pages, marks, activeAnchor, onPage, onAsk, onAnnotate }: {
  url: string; page: number; pages: number; marks: Anchor[]; activeAnchor?: number
  onPage: (page: number) => void; onAsk: (anchor: AnchorDraft) => void; onAnnotate: (anchor: AnchorDraft) => void
}) {
  const [zoom, setZoom] = useState(1)
  const [pdf, setPdf] = useState<PDFDocumentProxy>()
  const [error, setError] = useState('')
  const [loaded, setLoaded] = useState(false)
  const [dimensions, setDimensions] = useState({ width: 0, height: 0 })
  const canvas = useRef<HTMLCanvasElement>(null)
  const textLayer = useRef<HTMLDivElement>(null)
  const frame = useRef<HTMLDivElement>(null)
  const paper = useRef<HTMLDivElement>(null)
  const selection = useRef<AnchorDraft | undefined>(undefined)
  const [quote, setQuote] = useState('')

  useEffect(() => {
    const task = getDocument({ url, withCredentials: true })
    let cancelled = false
    setError('')
    task.promise.then(file => { if (!cancelled) setPdf(file) }).catch(() => {
      if (!cancelled) setError('The hosted PDF could not be opened.')
    })
    return () => { cancelled = true; void task.destroy().catch(() => undefined) }
  }, [url])

  useEffect(() => {
    if (!pdf) return
    let cancelled = false
    let render: RenderTask | undefined
    let text: TextLayer | undefined
    setLoaded(false)
    setQuote('')
    selection.current = undefined
    async function paint() {
      const documentPage = await pdf!.getPage(page)
      const original = documentPage.getViewport({ scale: 1 })
      if (cancelled) return
      const width = Math.max(250, (frame.current?.clientWidth ?? 640) - 22)
      const scale = Math.min(1.25, width / original.width) * zoom
      const viewport = documentPage.getViewport({ scale })
      const output = canvas.current!
      const layer = textLayer.current!
      const ratio = Math.min(window.devicePixelRatio || 1, 2)
      setDimensions({ width: viewport.width, height: viewport.height })
      output.width = Math.ceil(viewport.width * ratio)
      output.height = Math.ceil(viewport.height * ratio)
      output.style.width = `${viewport.width}px`
      output.style.height = `${viewport.height}px`
      layer.replaceChildren()
      layer.style.setProperty('--total-scale-factor', String(viewport.scale))
      render = documentPage.render({ canvas: output, viewport, transform: ratio === 1 ? undefined : [ratio, 0, 0, ratio, 0, 0] })
      text = new TextLayer({ textContentSource: documentPage.streamTextContent(), container: layer, viewport })
      await Promise.all([render.promise, text.render()])
      if (!cancelled) setLoaded(true)
    }
    void paint().catch(() => { if (!cancelled) setError('This page could not be rendered.') })
    return () => { cancelled = true; render?.cancel(); text?.cancel() }
  }, [pdf, page, zoom])

  function captureSelection() {
    const selected = window.getSelection()
    const layer = textLayer.current
    const boundary = paper.current?.getBoundingClientRect()
    if (!selected?.rangeCount || !boundary || !layer) return
    const range = selected.getRangeAt(0)
    if (!layer.contains(range.startContainer) || !layer.contains(range.endContainer)) return
    const text = selected.toString().trim().slice(0, 2000)
    if (!text) {
      setQuote('')
      selection.current = undefined
      return
    }
    const box = range.getBoundingClientRect()
    const clamp = (value: number) => Math.max(0, Math.min(1, value))
    const x = clamp((box.left - boundary.left) / boundary.width)
    const y = clamp((box.top - boundary.top) / boundary.height)
    const width = clamp((box.right - boundary.left) / boundary.width) - x
    const height = clamp((box.bottom - boundary.top) / boundary.height) - y
    selection.current = { kind: 'PDF', page, quote: text, ...(width > 0 && height > 0 ? { rect: { x, y, width, height } } : {}) }
    setQuote(text)
  }

  const draft = () => selection.current ?? { kind: 'PDF' as const, page }
  return <section className="collab-panel collab-stack pdf-reader" aria-label="PDF reader">
    <div className="collab-actions">
      <button className="secondary-action" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous page</button>
      <label>Page <select value={page} onChange={event => onPage(Number(event.target.value))}>
        {Array.from({ length: pages }, (_, index) => <option key={index + 1}>{index + 1}</option>)}
      </select> of {pages}</label>
      <button className="secondary-action" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next page</button>
      <button className="secondary-action" disabled={zoom <= .5} onClick={() => setZoom(zoom - .25)}>Zoom out</button>
      <button className="secondary-action" disabled={zoom >= 2.5} onClick={() => setZoom(zoom + .25)}>Zoom in</button>
      <a href={url} target="_blank" rel="noreferrer">Open hosted PDF</a>
    </div>
    {error ? <p role="alert">{error}</p> : !loaded && <p role="status">Rendering page…</p>}
    <div className="pdf-scroll" ref={frame}>
      <div className="pdf-paper" ref={paper} style={{ width: dimensions.width, height: dimensions.height }}>
        <canvas ref={canvas} aria-label={`PDF page ${page}`} />
        <div className="textLayer" ref={textLayer} onMouseUp={captureSelection} onKeyUp={captureSelection}
          onTouchEnd={() => requestAnimationFrame(captureSelection)} />
        {marks.filter(mark => mark.page === page && mark.rect).map(mark => <div key={mark.id} aria-hidden="true"
          className={mark.id === activeAnchor ? 'pdf-mark pdf-mark-active' : 'pdf-mark'}
          style={{ left: `${mark.rect!.x * 100}%`, top: `${mark.rect!.y * 100}%`,
            width: `${mark.rect!.width * 100}%`, height: `${mark.rect!.height * 100}%` }} />)}
      </div>
    </div>
    {quote && <blockquote>{quote}</blockquote>}
    <div className="collab-actions">
      <button className="primary-action" disabled={!loaded} onClick={() => onAsk(draft())}>
        {quote ? 'Ask about selection' : 'Ask about this page'}
      </button>
      <button className="secondary-action" disabled={!loaded} onClick={() => onAnnotate(draft())}>
        {quote ? 'Annotate selection' : 'Annotate page'}
      </button>
    </div>
  </section>
}
