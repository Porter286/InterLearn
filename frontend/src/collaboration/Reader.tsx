import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { writeApi } from '../api'
import { topicQuestionsPath } from '../navigation'
import { anchorLabel, Discussion, NewQuestion } from './Discussion'
import { ExternalInputs, externalFields } from './ResourceForms'
import { AsyncForm, PrivatePanel, Remote, value } from './Shared'
import { dateLabel, resourcePath, timecode, topicBase, type Anchor, type AnchorDraft,
  type Annotation, type Question, type ResourceDetail, type ResourceVersion, type TopicContext } from './types'

const PdfReader = lazy(() => import('./PdfReader'))

function VideoPlayer({ version, seek, onAsk }: {
  version: ResourceVersion; seek: { ms: number; attempt: number }; onAsk: (anchor: AnchorDraft) => void
}) {
  const video = useRef<HTMLVideoElement>(null)
  const [time, setTime] = useState(0)
  const [ready, setReady] = useState(false)
  const [error, setError] = useState(false)
  function seekNow(ms: number) {
    const player = video.current
    if (!player || player.readyState < 1) return
    player.currentTime = Number.isFinite(player.duration) ? Math.min(player.duration, ms / 1000) : ms / 1000
    setTime(Math.round(player.currentTime * 1000))
  }
  useEffect(() => { seekNow(seek.ms) }, [seek.ms, seek.attempt])
  return <section className="collab-panel collab-stack" aria-label="Video player">
    <video ref={video} src={version.source_url!} controls preload="metadata"
      onLoadedMetadata={() => { setReady(true); seekNow(seek.ms) }}
      onTimeUpdate={event => setTime(Math.round(event.currentTarget.currentTime * 1000))}
      onError={() => setError(true)} aria-label="Resource video" />
    {error && <p role="alert">The browser could not play this video. Open the source directly.</p>}
    <div className="collab-actions">
      <span>Current time {timecode(time)}</span>
      <button className="primary-action" disabled={!ready || error} onClick={() => {
        const actual = Math.round((video.current?.currentTime ?? 0) * 1000)
        onAsk({ kind: 'VIDEO', timestamp_ms: version.duration_ms === null ? actual : Math.min(actual, version.duration_ms) })
      }}>Ask at this moment</button>
      <a href={version.source_url!} target="_blank" rel="noreferrer">Open video source</a>
    </div>
  </section>
}

interface Feedback {
  helpfulness: number; difficulty: number; needs_clarification: boolean; comment: string
}

function FeedbackPanel({ path }: { path: string }) {
  return <details className="collab-panel">
    <summary>Resource feedback</summary>
    <Remote<Feedback | null> path={`${path}/feedback`}>
      {feedback => <AsyncForm name="Resource feedback" submit="Save feedback" success="Feedback saved." action={async form => {
        await writeApi(`${path}/feedback`, 'PUT', { helpfulness: Number(value(form, 'helpfulness')),
          difficulty: Number(value(form, 'difficulty')), needs_clarification: form.has('needs_clarification'),
          comment: value(form, 'comment') })
      }}>
        <label>Helpfulness (1–5) <input name="helpfulness" type="number" required min={1} max={5}
          defaultValue={feedback?.helpfulness ?? 3} /></label>
        <label>Difficulty (1–5) <input name="difficulty" type="number" required min={1} max={5}
          defaultValue={feedback?.difficulty ?? 3} /></label>
        <label className="collab-checkbox"><input type="checkbox" name="needs_clarification"
          defaultChecked={feedback?.needs_clarification} /> Needs clarification</label>
        <label>Comment (optional) <textarea name="comment" maxLength={4000} defaultValue={feedback?.comment} /></label>
      </AsyncForm>}
    </Remote>
  </details>
}

function VersionControls({ path, resource, active, onSaved }: {
  path: string; resource: ResourceDetail; active: ResourceVersion; onSaved: (id: number) => void
}) {
  return <details className="collab-panel">
    <summary>Manage versions</summary>
    {active.id !== resource.recommended_version.id && <AsyncForm name="Recommend selected version"
      submit="Recommend this version" action={async () => {
        await writeApi(`${path}/recommended-version`, 'PUT', { version_id: active.id })
        onSaved(active.id)
      }} />}
    {resource.kind === 'PDF' && <AsyncForm name="Upload new PDF version" submit="Publish PDF version" action={async form => {
      const version = await writeApi<ResourceVersion>(`${path}/versions/pdf`, 'POST', form)
      onSaved(version.id)
    }}><label>New PDF file <input name="file" type="file" accept="application/pdf,.pdf" required /></label></AsyncForm>}
    <AsyncForm name="Add external version" submit="Publish external version" action={async form => {
      const { source_url, media_type, duration_ms } = externalFields(form)
      const version = await writeApi<ResourceVersion>(`${path}/versions`, 'POST', { source_url, media_type, duration_ms })
      onSaved(version.id)
    }}><ExternalInputs fixedKind={resource.kind} /></AsyncForm>
  </details>
}

function ReadingView({ context, resource, active, canTeach, onChange }: {
  context: TopicContext; resource: ResourceDetail; active: ResourceVersion; canTeach: boolean
  onChange: (id: number) => void
}) {
  const path = resourcePath(context, resource.id)
  const versionPath = `${path}/versions/${active.id}`
  const [query, setQuery] = useSearchParams()
  const requestedPage = Number(query.get('page') ?? 1)
  const page = Number.isInteger(requestedPage) ? Math.min(Math.max(requestedPage, 1), active.page_count ?? 1) : 1
  const time = Math.max(0, Number(query.get('time')) || 0)
  const [seekAttempt, setSeekAttempt] = useState(0)
  const [refresh, setRefresh] = useState(0)
  const [composer, setComposer] = useState<
    { mode: 'question'; anchor?: AnchorDraft } | { mode: 'annotation'; anchor: AnchorDraft }
  >()
  const selectedAnchor = Number(query.get('anchor')) || undefined
  const mediaSection = useRef<HTMLDivElement>(null)
  function navigateLocation(anchor: Anchor, question?: number) {
    const next = new URLSearchParams({ v: String(active.id), anchor: String(anchor.id) })
    const linkedQuestion = question ?? query.get('question')
    if (linkedQuestion) next.set('question', String(linkedQuestion))
    if (anchor.page !== null) next.set('page', String(anchor.page))
    if (anchor.timestamp_ms !== null) next.set('time', String(anchor.timestamp_ms))
    setQuery(next)
    setSeekAttempt(current => current + 1)
    mediaSection.current?.scrollIntoView({ block: 'start' })
  }
  const closeAndReload = () => {
    setComposer(undefined)
    setRefresh(current => current + 1)
  }
  const openQuestion = (anchor: AnchorDraft) => setComposer({ mode: 'question', anchor })
  return <div className="collab-stack">
    <div className="collab-heading">
      <label>Resource version <select value={active.id} onChange={event => onChange(Number(event.target.value))}>
        {resource.versions.map(item => <option key={item.id} value={item.id}>
          Version {item.version}{item.id === resource.recommended_version.id ? ' · Recommended' : ''}
        </option>)}
      </select></label>
      <span className="collab-meta">{dateLabel(active.created_at)}{active.page_count && ` · ${active.page_count} pages`}</span>
    </div>
    <div className="reader-grid">
      <div className="collab-stack" ref={mediaSection}>
        {active.is_hosted && active.page_count ? <Remote<Anchor[]> key={refresh} path={`${versionPath}/anchors`}>
          {marks => <>
            <Suspense fallback={<p role="status">Loading the PDF reader…</p>}>
              <PdfReader url={`/api${versionPath}/file`} page={page} pages={active.page_count!}
                marks={marks} activeAnchor={selectedAnchor}
                onPage={page => setQuery(previous => {
                  const next = new URLSearchParams(previous)
                  next.set('v', String(active.id))
                  next.set('page', String(page))
                  next.delete('anchor')
                  return next
                })}
                onAsk={openQuestion} onAnnotate={anchor => setComposer({ mode: 'annotation', anchor })} />
            </Suspense>
            {selectedAnchor && !marks.some(mark => mark.id === selectedAnchor && mark.rect) && <div className="collab-stack">
              <p className="collab-meta">Exact highlight unavailable. Showing the stored page location.</p>
              {marks.find(mark => mark.id === selectedAnchor)?.quote &&
                <blockquote>{marks.find(mark => mark.id === selectedAnchor)?.quote}</blockquote>}
            </div>}
          </>}
        </Remote> : active.media_type.startsWith('video/') ? <VideoPlayer version={active}
          seek={{ ms: time, attempt: seekAttempt }} onAsk={openQuestion} /> :
          <div className="collab-panel collab-stack">
            <a className="primary-action justify-self-start" href={active.source_url!} target="_blank" rel="noreferrer">Open external resource</a>
            {resource.kind === 'VIDEO' && <p>Playback and current time are controlled by the external site.</p>}
            <button className="secondary-action justify-self-start" onClick={() => setComposer({ mode: 'question' })}>Ask about this version</button>
          </div>}
        {canTeach && <VersionControls path={path} resource={resource} active={active} onSaved={onChange} />}
        <FeedbackPanel path={path} />
      </div>
      <aside className="collab-stack" aria-label="Resource discussion">
        {composer && <section className="collab-panel collab-stack">
          <div className="collab-heading">
            <h2>{composer.mode === 'annotation' ? 'New annotation' : composer.anchor ? 'New anchored question' : 'New resource question'}</h2>
            <button className="secondary-action" onClick={() => setComposer(undefined)}>Cancel</button>
          </div>
          <p>{composer.anchor && (composer.anchor.kind === 'PDF' ? `Page ${composer.anchor.page} · ` :
            `${timecode(composer.anchor.timestamp_ms)} · `)}Version {active.version}</p>
          {composer.anchor?.kind === 'PDF' && composer.anchor.quote && <blockquote>{composer.anchor.quote}</blockquote>}
          {composer.mode === 'question' ? <NewQuestion context={context} resource={{
            association_id: resource.id, version_id: active.id, anchor: composer.anchor,
          }} onSaved={closeAndReload} /> : <AsyncForm name="New annotation" submit="Post annotation" action={async form => {
            await writeApi(`${versionPath}/annotations`, 'POST', { body: value(form, 'body'), anchor: composer.anchor })
            closeAndReload()
          }}><label>Annotation <textarea name="body" maxLength={12000} required /></label></AsyncForm>}
        </section>}
        <Discussion context={context} canTeach={canTeach} association={resource.id} version={active.id}
          revision={refresh} onSeek={(question: Question) => { if (question.anchor) navigateLocation(question.anchor, question.id) }} />
        {active.is_hosted && <section className="collab-stack">
          <h2>Annotations</h2>
          <Remote<Annotation[]> key={refresh} path={`${versionPath}/annotations`}>
            {rows => rows.length ? <ul className="collab-list">
              {rows.map(note => <li key={note.id}>
                <button className="secondary-action" onClick={() => navigateLocation(note.anchor)}>{anchorLabel(note.anchor)}</button>
                <p className="collab-meta">{note.author} · {dateLabel(note.created_at)}</p>
                {note.anchor.quote && <blockquote>{note.anchor.quote}</blockquote>}
                <p className="post-body">{note.body}</p>
              </li>)}
            </ul> : <p>No annotations on this version.</p>}
          </Remote>
        </section>}
      </aside>
    </div>
  </div>
}

export default function Reader() {
  const { courseCode = '', topicSlug = '', associationId = '' } = useParams()
  const context = { code: courseCode, slug: topicSlug }
  const path = resourcePath(context, Number(associationId))
  const [query, setQuery] = useSearchParams()
  const question = Number(query.get('question'))
  return <>
    <nav className="breadcrumb flex flex-wrap gap-4" aria-label="Breadcrumb">
      <Link to={`${topicBase(context)}#resources`}>Back to {courseCode} topic resources</Link>
      {Number.isSafeInteger(question) && question > 0 &&
        <Link to={topicQuestionsPath(courseCode, topicSlug, question)}>Back to question</Link>}
    </nav>
    <PrivatePanel course={courseCode}>{session => <Remote<ResourceDetail> path={path}>
      {(resource, retry) => {
        const requested = query.get('v')
        const version = requested ? resource.versions.find(item => String(item.id) === requested) : resource.recommended_version
        return <>
          <header className="intro">
            <h1>{resource.title}</h1>
            {resource.rationale?.trim() && <p>{resource.rationale}</p>}
          </header>
          {version ? <ReadingView key={version.id} context={context} resource={resource} active={version}
            canTeach={session.teacher_courses.includes(courseCode)} onChange={id => { setQuery({ v: String(id) }); retry() }} /> :
            <div className="state-panel"><p role="alert">This resource version is unavailable.</p>
              <button className="secondary-action" onClick={() => setQuery({})}>Open recommended version</button>
            </div>}
        </>
      }}
    </Remote>}</PrivatePanel>
  </>
}
