import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { writeApi } from '../api'
import { AsyncForm, ConfirmAction, Remote, value } from './Shared'
import { dateLabel, resourcePath, timecode, topicBase, type AnchorDraft,
  type Answer, type Question, type QuestionDetail, type TopicContext } from './types'

export function anchorLabel(anchor: Question['anchor']) {
  if (!anchor) return 'Resource version'
  return anchor.kind === 'PDF' ? `Page ${anchor.page}` : timecode(anchor.timestamp_ms ?? 0)
}

export function questionAnchorPath(context: TopicContext, question: Question) {
  const query = new URLSearchParams({ v: String(question.version_id), question: String(question.id) })
  if (question.anchor) {
    query.set('anchor', String(question.anchor.id))
    if (question.anchor.page !== null) query.set('page', String(question.anchor.page))
    if (question.anchor.timestamp_ms !== null) query.set('time', String(question.anchor.timestamp_ms))
  }
  return `${resourcePath(context, question.association_id!)}?${query}`
}

function PostMeta({ author, created, updated }: { author: string; created: string; updated?: string | null }) {
  return <p className="collab-meta">{author} · {dateLabel(created)}{updated && ` · Edited ${dateLabel(updated)}`}</p>
}

function QuestionInputs({ item }: { item?: Question }) {
  return <>
    <label>Question title <input name="title" defaultValue={item?.title} maxLength={180} required /></label>
    <label>Question <textarea name="body" defaultValue={item?.body} maxLength={12000} rows={4} required /></label>
  </>
}

export function NewQuestion({ context, resource, onSaved }: {
  context: TopicContext
  resource?: { association_id: number; version_id: number; anchor?: AnchorDraft }
  onSaved: () => void
}) {
  return <AsyncForm name="New question" submit="Post question" action={async form => {
    await writeApi(`${topicBase(context)}/questions`, 'POST', {
      title: value(form, 'title'), body: value(form, 'body'), ...(resource ? { resource } : {}),
    })
    onSaved()
  }}><QuestionInputs /></AsyncForm>
}

function AnswerItem({ answer, url, canTeach, reload }: {
  answer: Answer; url: string; canTeach: boolean; reload: () => void
}) {
  const [editing, setEditing] = useState(false)
  return <li>
    <PostMeta author={answer.author} created={answer.created_at} updated={answer.updated_at} />
    {editing ? <AsyncForm name="Edit answer" submit="Save answer" action={async form => {
      await writeApi(url, 'PUT', { body: value(form, 'body') })
      setEditing(false)
      reload()
    }}><label>Answer <textarea name="body" defaultValue={answer.body} maxLength={12000} required /></label></AsyncForm>
      : <p className="post-body">{answer.body}</p>}
    {answer.verification && <p className="collab-success">Verified by {answer.verification.teacher} · {dateLabel(answer.verification.created_at)}</p>}
    <div className="collab-actions">
      {answer.can_edit && <>
        <button className="secondary-action" onClick={() => setEditing(!editing)}>{editing ? 'Cancel edit' : 'Edit answer'}</button>
        {!editing && <ConfirmAction label="Delete answer" message="Remove this answer from the discussion?" action={async () => {
          await writeApi(url, 'DELETE')
          reload()
        }} />}
      </>}
      {canTeach && !answer.verification && <AsyncForm name="Verify answer" submit="Verify answer" action={async () => {
        await writeApi(`${url}/verify`, 'POST')
        reload()
      }} />}
    </div>
  </li>
}

function Thread({ detail, context, canTeach, onChanged, onClose, onSeek }: {
  detail: QuestionDetail; context: TopicContext; canTeach: boolean
  onChanged: () => void; onClose: () => void; onSeek?: (question: Question) => void
}) {
  const [editing, setEditing] = useState(false)
  const url = `${topicBase(context)}/questions/${detail.id}`
  return <article className="collab-panel collab-stack">
    <div className="collab-heading">
      <h3>{detail.title}</h3>
      <button className="secondary-action" onClick={onClose}>Back to questions</button>
    </div>
    <PostMeta author={detail.author} created={detail.created_at} updated={detail.updated_at} />
    {detail.association_id !== null && (onSeek && detail.anchor
      ? <button className="secondary-action justify-self-start" onClick={() => onSeek(detail)}>Go to {anchorLabel(detail.anchor)}</button>
      : <Link className="secondary-action justify-self-start" to={questionAnchorPath(context, detail)}>Open {anchorLabel(detail.anchor)}</Link>)}
    {detail.anchor?.quote && <blockquote>{detail.anchor.quote}</blockquote>}
    {editing ? <AsyncForm name="Edit question" submit="Save question" action={async form => {
      await writeApi(url, 'PUT', { title: value(form, 'title'), body: value(form, 'body') })
      setEditing(false)
      onChanged()
    }}><QuestionInputs item={detail} /></AsyncForm> : <p className="post-body">{detail.body}</p>}
    {detail.can_edit && <div className="collab-actions">
      <button className="secondary-action" onClick={() => setEditing(!editing)}>{editing ? 'Cancel edit' : 'Edit question'}</button>
      {!editing && <ConfirmAction label="Delete question" message="Remove this question and hide its discussion?" action={async () => {
        await writeApi(url, 'DELETE')
        onClose()
        onChanged()
      }} />}
    </div>}
    <h3>Answers</h3>
    {detail.answers.length ? <ul className="collab-list">
      {detail.answers.map(answer => <AnswerItem key={answer.id} answer={answer}
        url={`${url}/answers/${answer.id}`} canTeach={canTeach} reload={onChanged} />)}
    </ul> : <p>No answers yet.</p>}
    <AsyncForm name="New answer" submit="Post answer" action={async form => {
      await writeApi(`${url}/answers`, 'POST', { body: value(form, 'body') })
      onChanged()
    }}><label>Answer <textarea name="body" rows={3} maxLength={12000} required /></label></AsyncForm>
  </article>
}

export function Discussion({ context, canTeach, association, version, revision = 0, onSeek }: {
  context: TopicContext; canTeach: boolean; association?: number; version?: number; revision?: number
  onSeek?: (question: Question) => void
}) {
  const [query, setQuery] = useSearchParams()
  const [resourceQuestion, setResourceQuestion] = useState<number>()
  const [compose, setCompose] = useState(false)
  const question = Number(query.get('question'))
  const active = association ? resourceQuestion : Number.isSafeInteger(question) && question > 0 ? question : undefined
  function setActive(id?: number) {
    if (association) {
      setResourceQuestion(id)
    } else {
      setQuery(previous => {
        const next = new URLSearchParams(previous)
        if (id === undefined) next.delete('question')
        else next.set('question', String(id))
        return next
      })
    }
  }
  const path = `${topicBase(context)}/questions`
  const list = association ? `${path}?association_id=${association}&version_id=${version}` : path
  return <section className="collab-stack" aria-label="Questions and answers">
    <h2>Questions &amp; Answers</h2>
    {active !== undefined ? <Remote<QuestionDetail> path={`${path}/${active}`}>
      {(detail, reload) => <Thread detail={detail} context={context} canTeach={canTeach} onChanged={reload}
        onClose={() => setActive(undefined)} onSeek={onSeek} />}
    </Remote> : <Remote<Question[]> key={revision} path={list}>
      {(questions, reload) => <>
        {!association && <>
          <button className="secondary-action justify-self-start" onClick={() => setCompose(!compose)}>
            {compose ? 'Cancel question' : 'Ask a question'}
          </button>
          {compose && <NewQuestion context={context} onSaved={() => { setCompose(false); reload() }} />}
        </>}
        {questions.length ? <ul className="collab-list">
          {questions.map(item => <li key={item.id}>
            <button className="collab-link" onClick={() => setActive(item.id)}>{item.title}</button>
            <PostMeta author={item.author} created={item.created_at} updated={item.updated_at} />
            {item.association_id !== null && (onSeek && item.anchor
              ? <button className="secondary-action" onClick={() => onSeek(item)}>{anchorLabel(item.anchor)}</button>
              : <Link to={questionAnchorPath(context, item)}>{anchorLabel(item.anchor)}</Link>)}
          </li>)}
        </ul> : <p>No questions have been posted yet.</p>}
      </>}
    </Remote>}
  </section>
}
