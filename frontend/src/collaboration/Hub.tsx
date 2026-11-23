import { Link, useLocation, useSearchParams } from 'react-router-dom'
import type { Course, CourseDetail, Session } from '../api'
import { coursePath, explorerPath, topicPath, topicQuestionsPath } from '../navigation'
import { ProposalCard } from './Proposals'
import { PrivatePanel, Remote } from './Shared'
import { dateLabel, proposalKinds, resourcePath, timecode, type Proposal } from './types'

export type HubMode = 'explore' | 'resources' | 'questions' | 'contributions' | 'teacher'
const titles: Record<HubMode, string> = {
  explore: 'Knowledge Explorer', resources: 'Resources',
  questions: 'Questions & Answers', contributions: 'My contributions', teacher: 'Teacher Workspace',
}

function CourseTopics({ code, section }: { code: string; section: 'resources' | 'questions' }) {
  return <Remote<CourseDetail> path={coursePath(code)}>
    {course => course.topics.length ? <ul className="collab-list">
      {course.topics.map(topic => <li key={topic.slug}>
        <Link to={section === 'questions' ? topicQuestionsPath(course.code, topic.slug)
          : `${topicPath(course.code, topic.slug)}#resources`}>{topic.title}</Link>
        <p>{topic.definition}</p>
      </li>)}
    </ul> : <p>No topics in this course yet.</p>}
  </Remote>
}

function Directory({ mode, session }: { mode: 'explore' | 'resources' | 'questions'; session?: Session }) {
  const [params, setParams] = useSearchParams()
  return <Remote<Course[]> path="/courses">{courses => {
    const available = courses.filter(course => mode === 'explore' || session?.member_courses.includes(course.code))
    if (!available.length) return <p className="state-panel">There are no courses available in this area.</p>
    if (mode === 'explore') return <ul className="collab-list">
      {available.map(course => <li key={course.code}>
        <Link to={explorerPath(course.code)}>{course.title}</Link>
        <p className="collab-meta">{course.code} · {course.topic_count} topics</p>
      </li>)}
    </ul>
    const code = available.find(course => course.code === params.get('course'))?.code ?? available[0].code
    return <div className="collab-stack">
      <label>Course <select value={code} onChange={event => setParams({ course: event.target.value })}>
        {available.map(course => <option key={course.code} value={course.code}>{course.code} · {course.title}</option>)}
      </select></label>
      <CourseTopics code={code} section={mode} />
    </div>
  }}</Remote>
}

function ProposalList({ proposals, target, course }: { proposals: Proposal[]; target: string; course?: string }) {
  return proposals.length ? <ul className="collab-list">
    {proposals.map(proposal => {
      const query = new URLSearchParams({ proposal: String(proposal.id) })
      if (course) query.set('course', course)
      return <li key={proposal.id}>
        <Link to={`${target}?${query}`}>{proposalKinds[proposal.kind]} · {proposal.origin_course}</Link>
        <p className="collab-meta">{proposal.status.toLowerCase().replaceAll('_', ' ')} · {dateLabel(proposal.created_at)}</p>
        <p>{proposal.rationale}</p>
      </li>
    })}
  </ul> : <p>No contributions in this view.</p>
}

interface Insights {
  discussion: Array<{ slug: string; title: string; questions: number; unanswered: number; verified_coverage: number }>
  resources: Array<{ slug: string; title: string; association_id: number; ratings: number; difficulty: number; helpfulness: number; clarification: number }>
  anchors: Array<{ slug: string; title: string; association_id: number; version_id: number; version: number; page: number | null; start_ms: number | null; end_ms: number | null; mentions: number }>
}

function InsightsView({ code }: { code: string }) {
  return <Remote<Insights> path={`${coursePath(code)}/insights`}>{insights => <div className="collab-stack">
    <section className="collab-stack">
      <h3>Unanswered and verified questions</h3>
      {insights.discussion.length ? <div className="collab-table"><table>
        <thead><tr><th>Topic</th><th>Questions</th><th>Unanswered</th><th>Verified coverage</th></tr></thead>
        <tbody>{insights.discussion.map(row => <tr key={row.slug}>
          <td><Link to={topicQuestionsPath(code, row.slug)}>{row.title}</Link></td>
          <td>{row.questions}</td><td>{row.unanswered}</td><td>{Math.round(row.verified_coverage * 100)}%</td>
        </tr>)}</tbody>
      </table></div> : <p>No discussions yet.</p>}
    </section>
    <section className="collab-stack">
      <h3>Resource feedback</h3>
      {insights.resources.length ? <div className="collab-table"><table>
        <thead><tr><th>Resource</th><th>Ratings</th><th>Helpfulness</th><th>Difficulty</th><th>Clarification</th></tr></thead>
        <tbody>{insights.resources.map(row => <tr key={row.association_id}>
          <td><Link to={resourcePath({ code, slug: row.slug }, row.association_id)}>{row.title}</Link></td>
          <td>{row.ratings}</td><td>{row.helpfulness}/5</td><td>{row.difficulty}/5</td><td>{row.clarification}</td>
        </tr>)}</tbody>
      </table></div> : <p>No resource feedback yet.</p>}
    </section>
    <section className="collab-stack">
      <h3>Frequently referenced locations</h3>
      {insights.anchors.length ? <ul className="collab-list">{insights.anchors.map(row => {
        const location = row.page === null ? `time=${row.start_ms}` : `page=${row.page}`
        return <li key={`${row.association_id}/${row.version_id}/${location}`}>
          <Link to={`${resourcePath({ code, slug: row.slug }, row.association_id)}?v=${row.version_id}&${location}`}>
            {row.title} · v{row.version} · {row.page === null ? `${timecode(row.start_ms ?? 0)}–${timecode(row.end_ms ?? 0)}` : `Page ${row.page}`}
          </Link><p>{row.mentions} {row.mentions === 1 ? 'reference' : 'references'}</p>
        </li>
      })}</ul> : <p>No anchored discussions yet.</p>}
    </section>
  </div>}</Remote>
}

interface AuditEntry {
  id: number; action: string; entity_type: string; entity_id: number; created_at: string; actor: string | null
  details: Record<string, unknown>
}

function AuditHistory({ code }: { code: string }) {
  return <Remote<AuditEntry[]> path={`${coursePath(code)}/audit`}>
    {rows => rows.length ? <ul className="collab-list">{rows.map(item => <li key={item.id}>
      <strong>{item.action.toLowerCase().replaceAll('_', ' ')}</strong>
      <p className="collab-meta">{item.actor ?? 'System'} · {dateLabel(item.created_at)}</p>
      {item.entity_type === 'proposal' && <Link to={`/teacher?course=${code}&proposal=${item.entity_id}`}>Open proposal</Link>}
      <details><summary>Audit details</summary><pre className="collab-json">{JSON.stringify(item.details, null, 2)}</pre></details>
    </li>)}</ul> : <p>No audit events recorded for this course.</p>}
  </Remote>
}

function Teacher({ session }: { session: Session }) {
  const [query, setQuery] = useSearchParams()
  if (!session.teacher_courses.length) return <p className="state-panel">You do not teach a course in InterLearn.</p>
  const code = session.teacher_courses.find(item => item === query.get('course')) ?? session.teacher_courses[0]
  const tab = query.get('tab') ?? 'reviews'
  const proposalId = query.get('proposal')
  return <div className="collab-stack">
    <div className="collab-heading">
      <label>Teaching course <select value={code} onChange={event => setQuery({ course: event.target.value, tab })}>
        {session.teacher_courses.map(course => <option key={course}>{course}</option>)}
      </select></label>
      <div className="collab-actions">
        <Link className="secondary-action" to={coursePath(code)}>Manage course</Link>
        <Link className="secondary-action" to={`/resources?course=${code}`}>Recommend resources</Link>
        <Link className="secondary-action" to={`/questions?course=${code}`}>Verify answers</Link>
      </div>
    </div>
    <nav className="collab-tabs" aria-label="Teacher workspace">
      {Object.entries({ reviews: 'Review queue', insights: 'Learning insights', audit: 'Audit history' }).map(([id, label]) =>
        <Link key={id} to={`/teacher?course=${code}&tab=${id}`} aria-current={tab === id ? 'page' : undefined}>{label}</Link>)}
    </nav>
    {tab === 'insights' ? <InsightsView code={code} /> : tab === 'audit' ? <AuditHistory code={code} />
      : proposalId ? <>
        <Link to={`/teacher?course=${code}`}>Back to review queue</Link>
        <Remote<Proposal> path={`/proposals/${proposalId}`}>
          {(proposal, reload) => <ProposalCard proposal={proposal} session={session} review reload={reload} />}
        </Remote>
      </> : <Remote<Proposal[]> path="/proposals">{proposals => {
        const queue = proposals.filter(item => item.approvals.some(scope => scope.course_code === code))
        const pending = queue.filter(item => ['PENDING', 'PARTIALLY_APPROVED'].includes(item.status) &&
          item.approvals.some(scope => scope.course_code === code && !scope.decision))
        return <>
          <h2>Awaiting your course</h2><ProposalList proposals={pending} target="/teacher" course={code} />
          <h2>Review history</h2><ProposalList proposals={queue.filter(item => !pending.includes(item))} target="/teacher" course={code} />
        </>
      }}</Remote>}
  </div>
}

function Contributions({ session }: { session: Session }) {
  const [query] = useSearchParams()
  const location = useLocation()
  const id = query.get('proposal')
  return id ? <div className="collab-stack">
    {location.state?.submitted && <p className="collab-success" role="status">Proposal submitted.</p>}
    <Link to="/contributions">Back to my contributions</Link>
    {location.state?.from && <Link to={location.state.from}>Return to topic</Link>}
    <Remote<Proposal> path={`/proposals/${id}`}>
      {(proposal, reload) => <ProposalCard proposal={proposal} session={session} review={false} reload={reload} />}
    </Remote>
  </div> : <div className="collab-stack">
    <p>Open a course topic and choose Contributions to propose a change.</p>
    <Link className="secondary-action justify-self-start" to="/dashboard">Choose a course</Link>
    <Remote<Proposal[]> path="/proposals?mine=true">
      {proposals => <ProposalList proposals={proposals} target="/contributions" />}
    </Remote>
  </div>
}

export default function Hub({ mode }: { mode: HubMode }) {
  return <div className="collab-stack">
    <header className="intro"><h1>{titles[mode]}</h1></header>
    {mode === 'explore' ? <Directory mode={mode} /> : <PrivatePanel>{session => {
      if (mode === 'teacher') return <Teacher session={session} />
      if (mode === 'contributions') return <Contributions session={session} />
      return <Directory mode={mode} session={session} />
    }}</PrivatePanel>}
  </div>
}
