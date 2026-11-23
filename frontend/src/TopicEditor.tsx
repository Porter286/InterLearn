import { useState } from 'react'
import { type GraphTopic, type Topic, type TopicDetail, writeApi } from './api'
import { coursePath, topicPath } from './navigation'
import { useSubmission } from './useSubmission'

export function nextTopicPosition(topics: ReadonlyArray<Pick<Topic, 'position'>>) {
  const lastPosition = topics.reduce((last, topic) => Math.max(last, topic.position), 0)
  return Math.min(2147483647, lastPosition + 1)
}

function TopicRemoval({ topic, onDeleted, onCancel }: {
  topic: TopicDetail; onDeleted: () => void; onCancel: () => void
}) {
  const removal = useSubmission(async () => {
    await writeApi(topicPath(topic.course_code, topic.slug), 'DELETE')
    onDeleted()
  })
  return <form className="editor-form" aria-label="Confirm topic deletion" onSubmit={removal.submit}>
    <h2>Delete topic?</h2>
    <p>Remove <strong>{topic.title}</strong> from the course Topics list and Knowledge Explorer?</p>
    {removal.error && <p role="alert">{removal.error}</p>}
    <div className="editor-actions">
      <button type="submit" className="danger-action" disabled={removal.pending}>
        {removal.pending ? 'Deleting…' : 'Confirm delete'}
      </button>
      <button type="button" className="secondary-action" disabled={removal.pending} onClick={onCancel} autoFocus>Keep topic</button>
    </div>
  </form>
}

export function TopicEditor({ code, topic, position, onSaved, onCancel, onDeleted }: {
  code: string
  topic?: TopicDetail
  position: number
  onSaved: (slug: string) => void
  onCancel: () => void
  onDeleted?: () => void
}) {
  const [confirmDelete, setConfirmDelete] = useState(false)
  const form = useSubmission(async data => {
    const input = String(data.get('teaching_weeks')).trim()
    const entries = input ? input.split(/[\s,]+/) : []
    const weeks = entries.map(Number)
    if (entries.some(week => !/^\d+$/.test(week)) || weeks.some(week => week < 0 || week > 53)) {
      throw new Error('Enter whole teaching weeks between 0 and 53.')
    }
    const fields = {
      title: String(data.get('title')), definition: String(data.get('definition')),
      description: String(data.get('description')), position: Number(data.get('position')),
      teaching_weeks: [...new Set(weeks)],
    }
    const record = topic
      ? await writeApi<GraphTopic>(topicPath(code, topic.slug), 'PUT', fields)
      : await writeApi<GraphTopic>(`${coursePath(code)}/topics`, 'POST', { ...fields, slug: String(data.get('slug')) })
    onSaved(record.slug)
  })
  return <>
    <form hidden={confirmDelete} className={confirmDelete ? undefined : 'editor-form'}
      aria-label={topic ? 'Edit topic' : 'Add topic'} onSubmit={form.submit}>
      <h2>{topic ? 'Edit topic' : 'Add topic'}</h2>
      <label>Title <input name="title" defaultValue={topic?.title} maxLength={160} required /></label>
      {!topic && <label>Slug <input name="slug" placeholder="e.g. index-selection"
        pattern="[a-z0-9]+(-[a-z0-9]+)*" maxLength={120} required /></label>}
      <label>Definition <textarea name="definition" rows={2} defaultValue={topic?.definition} maxLength={4000} required /></label>
      <label>Description <textarea name="description" rows={4} defaultValue={topic?.description} maxLength={12000} required /></label>
      <label>Position <input type="number" name="position" min={1} max={2147483647}
        defaultValue={topic?.position ?? position} required /></label>
      <label>Teaching weeks <input name="teaching_weeks" placeholder="e.g. 0, 1, 3"
        aria-describedby="teaching-weeks-help" defaultValue={topic?.teaching_weeks.join(', ')} /></label>
      <p id="teaching-weeks-help">Enter weeks 0–53 separated by commas or spaces. Leave blank to leave this topic unassigned.</p>
      {form.error && <p role="alert">{form.error}</p>}
      <div className="editor-actions">
        <button className="primary-action" disabled={form.pending}>Save topic</button>
        <button className="secondary-action" type="button" onClick={onCancel}>Cancel</button>
        {topic && onDeleted && <button className="danger-action" type="button" disabled={form.pending}
          onClick={() => setConfirmDelete(true)}>Delete topic</button>}
      </div>
    </form>
    {confirmDelete && topic && onDeleted && <TopicRemoval topic={topic} onDeleted={onDeleted}
      onCancel={() => setConfirmDelete(false)} />}
  </>
}
