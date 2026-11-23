import { ChevronRight, GitBranch, Network, Plus } from 'lucide-react'
import { useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { type Course, type CourseGraph, type GraphEdge, type GraphTopic, type Prerequisite, type TopicDetail, useApi } from '../api'
import { DataView } from '../DataView'
import { connectionLabel, coursePath, explorerPath, topicPath } from '../navigation'
import { useAuth } from '../auth'
import { nextTopicPosition, TopicEditor } from '../TopicEditor'
import { RelationshipEditor } from './Editors'
import { GraphCanvas, GraphLegend, relationLabel } from './GraphCanvas'
import './explorer.css'

interface ExplorerState {
  previousCourse?: string
  previousGraph?: string
}

function useGraphLinks(courseCode: string) {
  const location = useLocation()
  const context = location.state as ExplorerState | null
  const here = location.pathname + location.search
  return {
    here,
    context,
    navigateTo(code: string, slug?: string) {
      return {
        to: explorerPath(code, slug),
        state: code === courseCode ? context : { previousCourse: courseCode, previousGraph: here },
      }
    },
  }
}

function Prerequisites({ topic, graphCode }: { topic: GraphTopic; graphCode: string }) {
  const [depth, setDepth] = useState(6)
  const links = useGraphLinks(graphCode)
  const path = `${topicPath(topic.course_code, topic.slug)}/prerequisites?max_depth=${depth}`
  return (
    <section className="inspector-section" aria-labelledby="prerequisites-title">
      <div className="inspector-heading">
        <h3 id="prerequisites-title">Prerequisites</h3>
        <label>Max depth <select value={depth} onChange={event => setDepth(Number(event.target.value))}>
          {[1, 2, 3, 4, 5, 6, 8, 10, 12].map(level => <option key={level}>{level}</option>)}
        </select></label>
      </div>
      <DataView<Prerequisite[]> path={path}>
        {rows => {
          if (!rows.length) return <p>No prerequisites linked.</p>
          const names = new Map(rows.map(row => [row.topic_id, row.title]))
          names.set(topic.id, topic.title)
          return <ul className="inspector-list">
            {rows.map(row => (
              <li key={row.relationship_path.join('-')}>
                <span>Depth {row.depth} · {row.course_code}</span>
                <Link {...links.navigateTo(row.course_code, row.topic_slug)}>{row.title}</Link>
                {row.depth > 1 && <p>{row.topic_path.map(id => names.get(id)).join(' → ')}</p>}
              </li>
            ))}
          </ul>
        }}
      </DataView>
    </section>
  )
}

function TopicInspector({ topic, graphCode, editable, editing, onEdit, onSaved, onCancel, onDeleted }: {
  topic: GraphTopic; graphCode: string; editable: boolean; editing: boolean
  onEdit: () => void; onSaved: (slug: string) => void; onCancel: () => void; onDeleted: () => void
}) {
  const links = useGraphLinks(graphCode)
  const path = topicPath(topic.course_code, topic.slug)
  return (
    <DataView<TopicDetail> path={path}>
      {detail => editing && editable ? (
        <TopicEditor code={graphCode} topic={detail} position={topic.position}
          onSaved={onSaved} onCancel={onCancel} onDeleted={onDeleted} />
      ) : (
        <>
          <span className={`network-code ${topic.course_code === graphCode ? '' : 'network-code-external'}`}>{topic.course_code}</span>
          <h2>{detail.title}</h2>
          <p>{detail.definition}</p>
          <p className="topic-description">{detail.description}</p>
          <div className="editor-actions topic-actions">
            <Link className="secondary-action" to={path} state={{ fromExplorer: links.here, explorerContext: links.context }}>Full topic page</Link>
            {topic.course_code !== graphCode &&
              <Link className="primary-action" {...links.navigateTo(topic.course_code, topic.slug)}>Open {topic.course_code} graph</Link>}
            {editable && <button className="secondary-action" onClick={onEdit}>Edit topic</button>}
          </div>
          <section className="inspector-section" aria-labelledby="topic-connections">
            <h3 id="topic-connections">Direct connections</h3>
            {detail.connections.length ? <ul className="inspector-list">
              {detail.connections.map(link => (
                <li key={`${link.course_code}/${link.topic_slug}/${link.relation_type}/${link.direction}`}>
                  <span>{connectionLabel(link)} · {link.course_code}
                    {link.course_code !== topic.course_code ? ' · Cross-course' : ''}</span>
                  <Link {...links.navigateTo(link.course_code, link.topic_slug)}>{link.topic_title}</Link>
                  <p>{link.explanation}</p>
                </li>
              ))}
            </ul> : <p>No direct connections yet.</p>}
          </section>
          <Prerequisites topic={topic} graphCode={graphCode} />
        </>
      )}
    </DataView>
  )
}

function EdgeInspector({ edge, source, target, graphCode, onEdit }: {
  edge: GraphEdge; source: GraphTopic; target: GraphTopic; graphCode: string; onEdit?: () => void
}) {
  const links = useGraphLinks(graphCode)
  const crossCourse = source.course_code !== target.course_code
  const directed = edge.relation_type !== 'RELATED_TO'
  return (
    <>
      {crossCourse && <span className="network-code network-code-external">Cross-course</span>}
      <h2>{relationLabel(edge.relation_type)}</h2>
      <p>{directed ? 'Directed · source to target' : 'Undirected · both topics are related'}</p>
      {edge.is_example && <p className="example-note">Preloaded example connection</p>}
      <ul className="inspector-list edge-endpoints">
        {[source, target].map((topic, index) =>
          <li key={topic.id}>
            <span>{directed ? (index === 0 ? 'Source' : 'Target') + ' · ' : ''}{topic.course_code}</span>
            <Link {...links.navigateTo(topic.course_code, topic.slug)}>{topic.title}</Link>
          </li>,
        )}
      </ul>
      <p>{edge.explanation}</p>
      {onEdit && <button className="secondary-action mt-4" onClick={onEdit}>Edit relationship</button>}
    </>
  )
}

type Editor = 'new-topic' | 'edit-topic' | 'new-edge' | 'edit-edge'

function GraphWorkspace({ graph, canTeach, reload, onNotice }: {
  graph: CourseGraph; canTeach: boolean; reload: () => void; onNotice: (message: string) => void
}) {
  const [query, setQuery] = useSearchParams()
  const { state } = useLocation()
  const [editor, setEditor] = useState<Editor>()
  const inspector = useRef<HTMLElement>(null)
  const code = graph.course.code
  const localTopics = graph.nodes.filter(node => node.course_code === code)
  const topic = graph.nodes.find(node => node.slug === query.get('topic') && node.course_code === (query.get('topicCourse') ?? code))
  const edge = graph.edges.find(item => String(item.id) === query.get('edge'))
  const source = edge && graph.nodes.find(node => node.id === edge.source_topic_id)
  const target = edge && graph.nodes.find(node => node.id === edge.target_topic_id)
  const edgeEditable = Boolean(canTeach && edge && !edge.is_example && source?.course_code === code && target?.course_code === code)

  const revealInspector = () => {
    if (window.matchMedia('(max-width: 57rem)').matches) {
      requestAnimationFrame(() => { inspector.current?.scrollIntoView({ block: 'nearest' }) })
    }
  }
  const openEditor = (next: Editor) => {
    setEditor(next)
    revealInspector()
  }
  const showTopic = (id: number) => {
    const next = graph.nodes.find(item => item.id === id)
    if (!next) return
    setEditor(undefined)
    const params = new URLSearchParams({ topic: next.slug })
    if (next.course_code !== code) params.set('topicCourse', next.course_code)
    setQuery(params, { state })
    revealInspector()
  }
  const showEdge = (id: number) => {
    setEditor(undefined)
    setQuery({ edge: String(id) }, { state })
    revealInspector()
  }
  const saveTopic = (slug: string) => {
    setQuery({ topic: slug }, { replace: true, state })
    onNotice('Topic saved.')
    reload()
  }
  const saveEdge = (id?: number) => {
    setQuery(id === undefined ? {} : { edge: String(id) }, { replace: true, state })
    onNotice(id === undefined ? 'Relationship removed.' : 'Relationship saved.')
    reload()
  }
  const deleteTopic = () => {
    setEditor(undefined)
    setQuery({}, { replace: true, state })
    onNotice('Topic deleted.')
    reload()
  }
  const cancel = () => setEditor(undefined)

  return (
    <>
      <div className="graph-toolbar">
        <GraphLegend />
        {canTeach && <div className="editor-actions">
          <button className="primary-action" onClick={() => openEditor('new-topic')}><Plus size={17} /> Add topic</button>
          {localTopics.length >= 2 && <button className="secondary-action" onClick={() => openEditor('new-edge')}>Add relationship</button>}
        </div>}
      </div>
      <div className="explorer-grid">
        <section className="canvas-panel" aria-label="Course network">
          {graph.nodes.length ? <GraphCanvas graph={graph} topicId={topic?.id} edgeId={edge?.id}
            onTopic={showTopic} onEdge={showEdge} /> : <p className="canvas-empty">This course has no topics yet.</p>}
          <div className="canvas-footer">
            <label>Find a topic <select value={topic?.id ?? ''} onChange={event => {
              if (event.target.value) showTopic(Number(event.target.value))
              else {
                setEditor(undefined)
                setQuery({}, { state })
              }
            }}>
              <option value="">Choose a topic</option>
              {graph.nodes.map(node => (
                <option key={node.id} value={node.id}>{node.title} · {node.course_code}</option>
              ))}
            </select></label>
            <span>{localTopics.length} course {localTopics.length === 1 ? 'topic' : 'topics'} · {graph.edges.length} {graph.edges.length === 1 ? 'connection' : 'connections'}</span>
          </div>
        </section>
        <aside ref={inspector} className="graph-inspector" aria-label="Knowledge details">
          {canTeach && editor === 'new-topic' ? (
            <TopicEditor code={code} position={nextTopicPosition(localTopics)}
              onCancel={cancel} onSaved={saveTopic} />
          ) : canTeach && (editor === 'new-edge' || (editor === 'edit-edge' && edgeEditable)) ? (
            <RelationshipEditor key={editor === 'edit-edge' ? edge?.id : 'new'} code={code} topics={localTopics}
              edge={editor === 'edit-edge' ? edge : undefined} onCancel={cancel} onSaved={saveEdge} />
          ) : edge && source && target ? (
            <EdgeInspector edge={edge} source={source} target={target} graphCode={code}
              onEdit={edgeEditable ? () => setEditor('edit-edge') : undefined} />
          ) : topic ? (
            <TopicInspector key={topic.id} topic={topic} graphCode={code} editable={canTeach && topic.course_code === code}
              editing={editor === 'edit-topic'} onEdit={() => setEditor('edit-topic')}
              onSaved={saveTopic} onCancel={cancel} onDeleted={deleteTopic} />
          ) : (
            <div className="inspector-empty">
              <GitBranch size={23} aria-hidden="true" />
              <h2>{query.size ? 'Selection unavailable' : 'Topic and relationship details'}</h2>
              <p>{query.size ? 'Choose another topic or connection from this graph.' :
                'Select a topic or a connection to see its course, meaning and prerequisites.'}</p>
            </div>
          )}
        </aside>
      </div>
    </>
  )
}

export default function Explorer() {
  const { courseCode = '' } = useParams()
  const { session } = useAuth()
  const navigate = useNavigate()
  const links = useGraphLinks(courseCode)
  const [notice, setNotice] = useState<{ course: string; message: string }>()
  const { result, retry } = useApi<CourseGraph>(`${coursePath(courseCode)}/graph`)
  const availableCourses = useApi<Course[]>('/courses')

  return (
    <>
      <nav aria-label="Breadcrumb" className="breadcrumb flex flex-wrap items-center gap-2">
        <Link to="/dashboard">Dashboard</Link><ChevronRight size={14} aria-hidden="true" />
        <Link to={coursePath(courseCode)}>{courseCode}</Link><ChevronRight size={14} aria-hidden="true" />
        <span aria-current="page">Knowledge Explorer</span>
      </nav>
      {links.context?.previousGraph &&
        <Link className="back-network" to={links.context.previousGraph}>Back to {links.context.previousCourse} network</Link>}
      <header className="explorer-heading">
        <div>
          <h1><Network aria-hidden="true" /> Knowledge Explorer</h1>
        </div>
        <div className="explorer-controls">
          {availableCourses.result?.data && <label>Course
            <select value={courseCode} onChange={event => {
              const next = links.navigateTo(event.target.value)
              navigate(next.to, { state: next.state })
            }}>
              {!availableCourses.result.data.some(course => course.code === courseCode) && <option>{courseCode}</option>}
              {availableCourses.result.data.map(course => <option key={course.code}>{course.code}</option>)}
            </select>
          </label>}
        </div>
      </header>
      {notice?.course === courseCode && <p className="graph-notice" role="status">{notice.message}</p>}
      {!result ? <p className="state-panel" role="status">Loading the knowledge network…</p>
        : !result.data ? <div className="state-panel">
          <p role="alert">{result.error}</p><button className="retry" onClick={retry}>Try again</button>
        </div> : <GraphWorkspace key={courseCode} graph={result.data}
          canTeach={session?.teacher_courses.includes(courseCode) ?? false} reload={retry}
          onNotice={message => setNotice({ course: courseCode, message })} />}
    </>
  )
}
