import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { type Course, type CourseGraph, type RelationType, type Session, writeApi } from '../api'
import { coursePath, explorerPath, topicContributionsPath } from '../navigation'
import { ExistingResource, ExternalInputs, externalFields } from './ResourceForms'
import { AsyncForm, Remote, value } from './Shared'
import { dateLabel, proposalKinds, resourcePath, topicBase, type Proposal, type ProposalKind, type TopicContext } from './types'

const relationNames: Record<RelationType, string> = {
  PREREQUISITE_OF: 'Prerequisite for →',
  PART_OF: 'Part of →',
  RELATED_TO: 'Related to ↔',
}
const openStatus = (status: Proposal['status']) => status === 'PENDING' || status === 'PARTIALLY_APPROVED'

function TopicInputs({ update }: { update: boolean }) {
  return <>
    <label>Topic title <input name="title" required={!update} maxLength={160} /></label>
    {!update && <label>Topic slug <input name="slug" required maxLength={120} pattern="[a-z0-9]+(-[a-z0-9]+)*" /></label>}
    <label>Definition <textarea name="definition" required={!update} maxLength={4000} /></label>
    <label>Description <textarea name="description" required={!update} maxLength={12000} /></label>
    {!update && <label>Suggested position <input type="number" name="position" min={1} defaultValue={1} required /></label>}
  </>
}

function RelationFields({ graph, origin, kind }: {
  graph: CourseGraph; origin: number; kind: 'CREATE_RELATIONSHIP' | 'UPDATE_RELATIONSHIP'
}) {
  const [targetCourse, setTargetCourse] = useState(graph.course.code)
  const candidates = graph.edges.filter(edge => !edge.is_example && [edge.source_topic_id, edge.target_topic_id].includes(origin))
  return <>
    {kind === 'CREATE_RELATIONSHIP' ? <>
      <Remote<Course[]> path="/courses">{courses => <label>Target course <select value={targetCourse}
        onChange={event => setTargetCourse(event.target.value)}>
        {courses.map(course => <option key={course.code} value={course.code}>{course.code} · {course.title}</option>)}
      </select></label>}</Remote>
      <Remote<CourseGraph> path={`${coursePath(targetCourse)}/graph`}>{target => <label>Target topic <select key={targetCourse} name="target_id" required>
        <option value="">Select a topic</option>
        {target.nodes.filter(node => node.course_code === targetCourse && node.id !== origin).map(node =>
          <option key={node.id} value={node.id}>{node.title}</option>)}
      </select></label>}</Remote>
    </> : <>
      <label>Existing relationship <select name="relationship_id" required>
        <option value="">Select a relationship</option>
        {candidates.map(edge => <option key={edge.id} value={edge.id}>
          {graph.nodes.find(node => node.id === edge.source_topic_id)?.title}
          {' · '}{relationNames[edge.relation_type]}{' · '}
          {graph.nodes.find(node => node.id === edge.target_topic_id)?.title}
        </option>)}
      </select></label>
      {!candidates.length && <p>This topic has no editable relationships to propose changes to.</p>}
      <label className="collab-checkbox"><input type="checkbox" name="reverse" /> Reverse source and target</label>
    </>}
    <label>Proposed relationship type <select name="relation_type">
      {Object.entries(relationNames).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
    </select></label>
    <label>Relationship explanation <textarea name="explanation" maxLength={4000} required /></label>
  </>
}

function ProposalEditor({ context, graph, kind }: { context: TopicContext; graph: CourseGraph; kind: ProposalKind }) {
  const navigate = useNavigate()
  const topic = graph.nodes.find(node => node.course_code === context.code && node.slug === context.slug)
  const [existingResource, setExistingResource] = useState(false)
  if (!topic) return <p>The selected topic is missing from this graph.</p>
  async function send(form: FormData) {
    const content = { title: value(form, 'title'), definition: value(form, 'definition'), description: value(form, 'description') }
    let change: object
    switch (kind) {
      case 'CREATE_TOPIC':
        change = { ...content, slug: value(form, 'slug'), position: Number(value(form, 'position')) }
        break
      case 'UPDATE_TOPIC':
        change = { topic_id: topic!.id, ...Object.fromEntries(Object.entries(content).filter(([, field]) => field.trim())) }
        break
      case 'CREATE_RELATIONSHIP':
      case 'UPDATE_RELATIONSHIP': {
        const edge = graph.edges.find(item => item.id === Number(value(form, 'relationship_id')))
        if (kind === 'UPDATE_RELATIONSHIP' && !edge) throw new Error('Choose an existing relationship.')
        const endpoints = edge ? [edge.source_topic_id, edge.target_topic_id] : [topic!.id, Number(value(form, 'target_id'))]
        if (!endpoints[1]) throw new Error('Choose the target topic.')
        if (edge && form.has('reverse')) endpoints.reverse()
        change = { ...(edge ? { relationship_id: edge.id } : {}), source_topic_id: endpoints[0],
          target_topic_id: endpoints[1], relation_type: value(form, 'relation_type'), explanation: value(form, 'explanation') }
        break
      }
      case 'RESOURCE_RECOMMENDATION':
        if (existingResource && !value(form, 'resource_id')) throw new Error('Choose an existing course resource.')
        change = { topic_id: topic!.id, rationale: value(form, 'recommendation'),
          ...(existingResource ? { resource_id: Number(value(form, 'resource_id')) } : { external: externalFields(form) }) }
        break
    }
    const proposal = await writeApi<Proposal>(`${coursePath(context.code)}/proposals`, 'POST', {
      kind, change, rationale: value(form, 'rationale'),
    })
    navigate(`/contributions?proposal=${proposal.id}`, { state: { from: topicContributionsPath(context.code, context.slug), submitted: true } })
  }
  return <AsyncForm name="New proposal" submit="Submit proposal" action={send}>
    {(kind === 'CREATE_TOPIC' || kind === 'UPDATE_TOPIC') && <TopicInputs update={kind === 'UPDATE_TOPIC'} />}
    {(kind === 'CREATE_RELATIONSHIP' || kind === 'UPDATE_RELATIONSHIP') &&
      <RelationFields graph={graph} origin={topic.id} kind={kind} />}
    {kind === 'RESOURCE_RECOMMENDATION' && <>
      <label>Recommendation source <select value={String(existingResource)} onChange={event => setExistingResource(event.target.value === 'true')}>
        <option value="false">External resource</option><option value="true">Existing course resource</option>
      </select></label>
      {existingResource ? <ExistingResource code={context.code} /> : <ExternalInputs />}
      <label>Recommendation rationale (optional) <textarea name="recommendation" maxLength={4000} /></label>
    </>}
    <label>Proposal rationale <textarea name="rationale" maxLength={4000} required /></label>
  </AsyncForm>
}

interface TopicVersion {
  version: number; title: string; definition: string; description: string
  editor: string | null; proposal_id: number | null; created_at: string
}

export function TopicContributions({ context, session }: { context: TopicContext; session: Session }) {
  const [kind, setKind] = useState<ProposalKind>('CREATE_RELATIONSHIP')
  const [view, setView] = useState<'propose' | 'history'>('propose')
  return <div className="collab-stack">
    <div className="collab-actions">
      <button className={view === 'propose' ? 'primary-action' : 'secondary-action'} onClick={() => setView('propose')}>Propose a change</button>
      <button className={view === 'history' ? 'primary-action' : 'secondary-action'} onClick={() => setView('history')}>Topic history</button>
      <Link className="secondary-action" to="/contributions">My contributions</Link>
    </div>
    {view === 'propose' ? <section className="collab-panel collab-stack">
      <h2>Propose a change</h2>
      <p>Teacher review is required. A cross-course relationship needs approval for each course.</p>
      <label>Contribution type <select value={kind} onChange={event => setKind(event.target.value as ProposalKind)}>
        {Object.entries(proposalKinds).map(([key, text]) => <option value={key} key={key}>{text}</option>)}
      </select></label>
      <Remote<CourseGraph> path={`${coursePath(context.code)}/graph`}>
        {graph => <ProposalEditor key={kind} context={context} graph={graph} kind={kind} />}
      </Remote>
    </section> : <section className="collab-stack">
      <h2>Published topic versions</h2>
      <Remote<TopicVersion[]> path={`${topicBase(context)}/history`}>{versions => <ul className="collab-list">
        {versions.map(item => <li key={item.version}>
          <h3>Version {item.version} · {item.title}</h3>
          <p className="collab-meta">{item.editor ?? 'Baseline'} · {dateLabel(item.created_at)}</p>
          <p className="post-body">{item.definition}</p><p className="post-body">{item.description}</p>
          {item.proposal_id && session.teacher_courses.includes(context.code) &&
            <Link to={`/teacher?proposal=${item.proposal_id}`}>Review history</Link>}
        </li>)}
      </ul>}</Remote>
    </section>}
  </div>
}

function OutcomeLink({ outcome }: { outcome: NonNullable<Proposal['outcome']> }) {
  if (outcome.kind === 'relationship') return <Link className="secondary-action"
    to={`${explorerPath(outcome.course_code)}?edge=${outcome.relationship_id}`}>View published relationship</Link>
  const context = { code: outcome.course_code, slug: outcome.topic_slug }
  return outcome.kind === 'topic'
    ? <Link className="secondary-action" to={topicBase(context)}>View published topic</Link>
    : <Link className="secondary-action" to={`${resourcePath(context, outcome.association_id)}?v=${outcome.version_id}`}>View published recommendation</Link>
}

export function ProposalCard({ proposal, session, review, reload }: {
  proposal: Proposal; session: Session; review: boolean; reload: () => void
}) {
  const statusName = proposal.status.toLowerCase().replaceAll('_', ' ')
  return <article className="collab-panel collab-stack">
    <div className="collab-heading">
      <h2>{proposalKinds[proposal.kind]}</h2><span className={`proposal-status ${proposal.status.toLowerCase()}`}>{statusName}</span>
    </div>
    <p className="collab-meta">{proposal.origin_course} · {proposal.proposer} · {dateLabel(proposal.created_at)}</p>
    <p className="post-body">{proposal.rationale}</p>
    {proposal.affected_topics.length > 0 && <div className="collab-actions">
      {proposal.affected_topics.map(topic => <Link key={topic.id} to={topicBase({ code: topic.course_code, slug: topic.slug })}>
        {topic.title} · {topic.course_code}
      </Link>)}
    </div>}
    <details><summary>Proposed change</summary><dl className="proposal-change">
      {Object.entries(proposal.change).map(([key, field]) => <div key={key}>
        <dt>{key.replaceAll('_', ' ')}</dt><dd>{typeof field === 'object' ? JSON.stringify(field, null, 2) : String(field)}</dd>
      </div>)}
    </dl></details>
    {proposal.outcome_reason && <p>{proposal.outcome_reason}</p>}
    <h3>Required approvals</h3>
    <ul className="collab-list">
      {proposal.approvals.map(scope => <li key={scope.course_code}>
        <strong>{scope.course_code}</strong> · {scope.decision?.toLowerCase() ?? 'Awaiting review'}
        {scope.reviewed_at && <p className="collab-meta">{scope.reviewer} · {dateLabel(scope.reviewed_at)}</p>}
        {scope.comment && <p>{scope.comment}</p>}
        {review && openStatus(proposal.status) && !scope.decision && session.teacher_courses.includes(scope.course_code) &&
          <AsyncForm name={`Review ${scope.course_code}`} submit="Record decision" action={async form => {
            await writeApi(`/proposals/${proposal.id}/reviews/${scope.course_code}`, 'POST', {
              decision: value(form, 'decision'), comment: value(form, 'comment'),
            })
            reload()
          }}>
            <label>Decision <select name="decision"><option value="APPROVED">Approve</option><option value="REJECTED">Reject</option></select></label>
            <label>Review comment <textarea name="comment" required maxLength={4000} /></label>
          </AsyncForm>}
      </li>)}
    </ul>
    {proposal.outcome && <div><OutcomeLink outcome={proposal.outcome} /></div>}
  </article>
}
