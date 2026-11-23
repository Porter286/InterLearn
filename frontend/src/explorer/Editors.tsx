import { useState } from 'react'
import { type GraphEdge, type GraphTopic, type RelationType, type RelationshipFields, writeApi } from '../api'
import { coursePath } from '../navigation'
import { useSubmission } from '../useSubmission'
import { relationLabel } from './GraphCanvas'

export function RelationshipEditor({ code, topics, edge, onSaved, onCancel }: {
  code: string
  topics: GraphTopic[]
  edge?: GraphEdge
  onSaved: (id?: number) => void
  onCancel: () => void
}) {
  const [confirmDelete, setConfirmDelete] = useState(false)
  const collection = `${coursePath(code)}/relationships`
  const url = edge ? `${collection}/${edge.id}` : collection
  const form = useSubmission(async data => {
    if (confirmDelete) {
      await writeApi(url, 'DELETE')
      onSaved()
      return
    }
    const fields: RelationshipFields = {
      source_topic_id: Number(data.get('source')),
      target_topic_id: Number(data.get('target')),
      relation_type: data.get('relation') as RelationType,
      explanation: String(data.get('explanation')),
    }
    const saved = await writeApi<GraphEdge>(url, edge ? 'PUT' : 'POST', fields)
    onSaved(saved.id)
  })
  return (
    <form className="editor-form" aria-label={edge ? 'Edit relationship' : 'Add relationship'} onSubmit={form.submit}>
      <h2>{edge ? 'Edit relationship' : 'Add relationship'}</h2>
      {confirmDelete ? <p>Remove this relationship from the course network?</p> : (
        <>
          <label>Source <select name="source" defaultValue={edge?.source_topic_id} required>
            <option value="">Select topic</option>
            {topics.map(topic => <option value={topic.id} key={topic.id}>{topic.title}</option>)}
          </select></label>
          <label>Relationship type <select name="relation" defaultValue={edge?.relation_type} required>
            {(['PREREQUISITE_OF', 'PART_OF', 'RELATED_TO'] as const).map(type =>
              <option value={type} key={type}>{relationLabel(type)}</option>)}
          </select></label>
          <label>Target <select name="target" defaultValue={edge?.target_topic_id} required>
            <option value="">Select topic</option>
            {topics.map(topic => <option value={topic.id} key={topic.id}>{topic.title}</option>)}
          </select></label>
          <label>Explanation <textarea name="explanation" rows={3} defaultValue={edge?.explanation}
            maxLength={4000} required /></label>
        </>
      )}
      {form.error && <p role="alert">{form.error}</p>}
      <div className="editor-actions">
        <button className={confirmDelete ? 'danger-action' : 'primary-action'} disabled={form.pending}>
          {confirmDelete ? 'Delete relationship' : 'Save relationship'}
        </button>
        <button className="secondary-action" type="button" onClick={onCancel}>Cancel</button>
        {edge && !confirmDelete && <button className="danger-action" type="button" onClick={() => setConfirmDelete(true)}>Remove</button>}
      </div>
    </form>
  )
}
