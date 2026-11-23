import { useState } from 'react'
import { Link } from 'react-router-dom'
import { writeApi } from '../api'
import { coursePath } from '../navigation'
import { AsyncForm, Remote, value } from './Shared'
import { resourcePath, topicBase, type Resource, type ResourceKind, type TopicContext } from './types'

const RESOURCE_KINDS: Record<ResourceKind, string> = {
  PDF: 'PDF / paper', VIDEO: 'Video', CODE: 'Code repository', WEBSITE: 'Documentation / website', OTHER: 'Other material',
}

export function ExternalInputs({ fixedKind }: { fixedKind?: ResourceKind }) {
  const [kind, setKind] = useState<ResourceKind>(fixedKind ?? 'WEBSITE')
  return <>
    {!fixedKind && <>
      <label>Resource title <input name="resource_title" required maxLength={180} /></label>
      <label>Resource type <select name="resource_kind" value={kind} onChange={event => setKind(event.target.value as ResourceKind)}>
        {Object.entries(RESOURCE_KINDS).map(([key, title]) => <option value={key} key={key}>{title}</option>)}
      </select></label>
    </>}
    <label>Source URL <input name="source_url" type="url" placeholder="https://" required /></label>
    {kind === 'VIDEO' && <>
      <label>Playback <select name="media_type">
        <option value="text/html">External video page</option>
        <option value="video/mp4">Direct MP4</option>
        <option value="video/webm">Direct WebM</option>
      </select></label>
      <label>Duration in seconds (optional) <input name="duration" type="number" min={0} max={2147483} step=".001" /></label>
    </>}
  </>
}

export function externalFields(form: FormData) {
  const kind = value(form, 'resource_kind') || 'WEBSITE'
  const duration = value(form, 'duration')
  return {
    title: value(form, 'resource_title'), kind, source_url: value(form, 'source_url'),
    media_type: value(form, 'media_type') || (kind === 'PDF' ? 'application/pdf' : 'text/html'),
    ...(duration ? { duration_ms: Math.round(Number(duration) * 1000) } : {}),
  }
}

export function ExistingResource({ code }: { code: string }) {
  return <Remote<Array<{ id: number; title: string; kind: string }>> path={`${coursePath(code)}/resources`}>
    {rows => rows.length ? <label>Existing resource <select name="resource_id" required>
      <option value="">Select a resource</option>
      {rows.map(row => <option key={row.id} value={row.id}>{row.title} · {row.kind}</option>)}
    </select></label> : <p>No resources have been added to this course yet.</p>}
  </Remote>
}

function AddResource({ context, onSaved }: { context: TopicContext; onSaved: () => void }) {
  const [mode, setMode] = useState('pdf')
  const base = `${topicBase(context)}/resources`
  return <details className="collab-panel">
    <summary>Add a recommendation</summary>
    <label className="collab-choice">Resource source <select value={mode} onChange={event => setMode(event.target.value)}>
      <option value="pdf">Upload a hosted PDF</option>
      <option value="external">Add an external resource</option>
      <option value="existing">Link an existing course resource</option>
    </select></label>
    <AsyncForm key={mode} name="Add recommendation" submit="Publish recommendation" action={async form => {
      if (mode === 'pdf') {
        if (!value(form, 'difficulty')) form.delete('difficulty')
        await writeApi(`${base}/pdf`, 'POST', form)
      }
      else {
        if (mode === 'existing' && !value(form, 'resource_id')) throw new Error('Select a course resource.')
        await writeApi(base, 'POST', {
          rationale: value(form, 'rationale'),
          learning_order: Number(value(form, 'learning_order') || 1),
          difficulty: Number(value(form, 'difficulty')) || null,
          ...(mode === 'external' ? { external: externalFields(form) } : { resource_id: Number(value(form, 'resource_id')) }),
        })
      }
      onSaved()
    }}>
      {mode === 'pdf' ? <>
        <label>Resource title <input name="title" required maxLength={180} /></label>
        <label>PDF file <input name="file" type="file" accept="application/pdf,.pdf" required /></label>
      </> : mode === 'external' ? <ExternalInputs /> : <ExistingResource code={context.code} />}
      <label>Recommendation rationale (optional) <textarea name="rationale" maxLength={4000} /></label>
      <label>Suggested order <input type="number" name="learning_order" min={1} defaultValue={1} required /></label>
      <label>Suggested difficulty (1–5) <input type="number" name="difficulty" min={1} max={5} /></label>
    </AsyncForm>
  </details>
}

export function ResourceList({ context, canTeach }: { context: TopicContext; canTeach: boolean }) {
  return <div className="collab-stack">
    <Remote<Resource[]> path={`${topicBase(context)}/resources`}>
      {(resources, reload) => <>
        {canTeach && <AddResource context={context} onSaved={reload} />}
        {resources.length ? <ul className="collab-list">
          {resources.map(resource => <li key={resource.id}>
            <Link to={resourcePath(context, resource.id)}>{resource.title}</Link>
            <p>{RESOURCE_KINDS[resource.kind]} · Version {resource.recommended_version.version}
              {resource.difficulty ? ` · Difficulty ${resource.difficulty}/5` : ''}</p>
            {resource.rationale?.trim() && <p>{resource.rationale}</p>}
          </li>)}
        </ul> : <p className="state-panel">No resources have been recommended for this topic.</p>}
      </>}
    </Remote>
  </div>
}
