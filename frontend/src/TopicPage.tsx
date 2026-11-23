import { GitPullRequest, MessageCircle, Network, Pencil } from 'lucide-react'
import { lazy, Suspense, useEffect, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate, useParams } from 'react-router-dom'
import type { TopicDetail } from './api'
import { useAuth } from './auth'
import { Breadcrumbs, WeekLabels } from './CoursePages'
import { DataView } from './DataView'
import { TopicEditor } from './TopicEditor'
import { connectionLabel, coursePath, explorerPath, topicContributionsPath, topicPath, topicQuestionsPath } from './navigation'

const TopicLearning = lazy(() => import('./collaboration/TopicSections'))
type View = 'overview' | 'questions' | 'contributions'

function TopicContent({ topic }: { topic: TopicDetail }) {
  const { hash } = useLocation()
  useEffect(() => {
    if (!['#overview', '#connections', '#resources'].includes(hash)) return
    const frame = requestAnimationFrame(() => document.getElementById(hash.slice(1))?.scrollIntoView())
    return () => cancelAnimationFrame(frame)
  }, [hash, topic.slug])

  return <>
    <div className="detail-grid grid gap-5 md:grid-cols-2">
      <section id="overview" className="detail-panel" aria-labelledby="overview-title">
        <h2 id="overview-title" className="section-heading">Overview</h2>
        <p className="topic-definition">{topic.definition}</p>
        <p className="topic-description">{topic.description}</p>
        <WeekLabels weeks={topic.teaching_weeks} />
      </section>
      <section id="connections" className="detail-panel" aria-labelledby="connections-title">
        <h2 id="connections-title" className="section-heading flex items-center gap-2">
          <Network size={20} aria-hidden="true" /> Connections
        </h2>
        {topic.connections.length ? <ul className="connections">
          {topic.connections.map(connection => <li key={`${connection.course_code}/${connection.topic_slug}/${connection.relation_type}/${connection.direction}`}>
            <p className="relation-label">
              {connectionLabel(connection)} · {connection.course_code}
              {connection.course_code !== topic.course_code && <span className="cross-course-label">Cross-course</span>}
            </p>
            <Link to={topicPath(connection.course_code, connection.topic_slug)}>{connection.topic_title}</Link>
            <p>{connection.explanation}</p>
          </li>)}
        </ul> : <p>No connections have been added for this topic.</p>}
      </section>
    </div>
    <section id="resources" className="detail-panel topic-resources" aria-labelledby="resources-title">
      <h2 id="resources-title" className="section-heading">Resources</h2>
      <Suspense fallback={<p role="status">Loading resources…</p>}>
        <TopicLearning topic={topic} view="resources" />
      </Suspense>
    </section>
  </>
}

export function TopicPage({ view = 'overview' }: { view?: View }) {
  const { courseCode = '', topicSlug = '' } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const [editing, setEditing] = useState<string>()
  const [saved, setSaved] = useState<string>()
  const { session } = useAuth()
  const canEdit = view === 'overview' && Boolean(session?.teacher_courses.includes(courseCode))
  const editorOpen = canEdit && editing === location.key
  const path = topicPath(courseCode, topicSlug)
  const query = new URLSearchParams(location.search)
  const legacy = query.get('section')
  if (view === 'overview' && legacy !== null) {
    query.delete('section')
    const pathname = legacy === 'questions' ? topicQuestionsPath(courseCode, topicSlug) :
      legacy === 'contributions' ? topicContributionsPath(courseCode, topicSlug) : path
    const hash = legacy === 'connections' || legacy === 'resources' ? `#${legacy}` : location.hash
    return <Navigate replace state={location.state} to={{ pathname, search: query.toString(), hash }} />
  }

  return <DataView<TopicDetail> path={path}>
    {(topic, reload) => <>
      <Breadcrumbs courseCode={topic.course_code} topicTitle={topic.title} />
      <header className="intro page-actions-heading">
        <div>
          <h1>{topic.title}</h1>
          {view === 'overview' ? <Link className="topic-context-link"
            to={location.state?.fromExplorer ?? explorerPath(courseCode, topicSlug)}
            state={location.state?.explorerContext}>
            <Network size={16} aria-hidden="true" /> {location.state?.fromExplorer ? 'Back to Knowledge Explorer' : 'View in Knowledge Explorer'}
          </Link> : <Link className="topic-context-link" to={path} state={location.state}>Back to topic overview</Link>}
        </div>
        <nav aria-label="Topic learning actions" className="topic-actions-bar">
          {canEdit && <button type="button" className="secondary-action" aria-expanded={editorOpen}
            aria-controls={editorOpen ? 'topic-editor' : undefined} onClick={() => {
              setSaved(undefined)
              setEditing(editorOpen ? undefined : location.key)
            }}>
            <Pencil size={17} aria-hidden="true" /> Edit topic
          </button>}
          <Link className={view === 'questions' ? 'primary-action' : 'secondary-action'}
            aria-current={view === 'questions' ? 'page' : undefined}
            to={topicQuestionsPath(courseCode, topicSlug)} state={location.state}>
            <MessageCircle size={17} aria-hidden="true" /> Q&amp;A
          </Link>
          <Link className={view === 'contributions' ? 'primary-action' : 'secondary-action'}
            aria-current={view === 'contributions' ? 'page' : undefined}
            to={topicContributionsPath(courseCode, topicSlug)} state={location.state}>
            <GitPullRequest size={17} aria-hidden="true" /> Contributions
          </Link>
        </nav>
      </header>
      {saved === location.key && <p className="topic-editor-notice" role="status">Topic saved.</p>}
      {editorOpen && <div className="detail-panel topic-edit-panel" id="topic-editor">
        <TopicEditor key={path} code={topic.course_code} topic={topic} position={topic.position}
          onDeleted={() => navigate(coursePath(topic.course_code), { replace: true })}
          onCancel={() => setEditing(undefined)} onSaved={() => {
            setEditing(undefined)
            setSaved(location.key)
            reload()
          }} />
      </div>}
      {view === 'overview' ? <TopicContent topic={topic} /> :
        <Suspense fallback={<p role="status">Loading topic tools…</p>}>
          <TopicLearning topic={topic} view={view} />
        </Suspense>}
    </>}
  </DataView>
}
