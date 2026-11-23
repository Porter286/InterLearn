import { useState, type FormEvent, type ReactNode } from 'react'
import { type Session, useApi } from '../api'
import { useAuth } from '../auth'
import './collaboration.css'

export function AsyncForm({ name, action, submit, children, success }: {
  name: string
  action: (form: FormData) => Promise<unknown>
  submit: string
  children?: ReactNode
  success?: string
}) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    setPending(true)
    setError('')
    setSaved(false)
    try {
      await action(new FormData(event.currentTarget))
      setSaved(true)
    } catch (error) {
      setError(error instanceof Error ? error.message : 'The request failed.')
    } finally {
      setPending(false)
    }
  }
  return <form className="collab-form" aria-label={name} onSubmit={handleSubmit}>
    {children}
    {error && <p className="collab-error" role="alert">{error}</p>}
    {saved && success && <p className="collab-success" role="status">{success}</p>}
    <button className="primary-action justify-self-start" disabled={pending}>{pending ? 'Saving…' : submit}</button>
  </form>
}

export function Remote<T>({ path, children }: {
  path: string; children: (data: T, reload: () => void) => ReactNode
}) {
  const { result, retry } = useApi<T>(path)
  if (!result) return <p role="status">Loading…</p>
  if (result.data !== undefined) return children(result.data, retry)
  return <div role="alert" className="collab-error">{result.error} <button className="retry" onClick={retry}>Try again</button></div>
}

export function PrivatePanel({ course, teacher = false, children }: {
  course?: string; teacher?: boolean; children: (session: Session) => ReactNode
}) {
  const { session, loading, error, refresh, setOpen } = useAuth()
  if (loading) return <p role="status">Checking course access…</p>
  if (error) return <div className="state-panel" role="alert">{error} <button className="retry" onClick={refresh}>Try again</button></div>
  if (!session) return <div className="state-panel access-prompt">
    <p>Sign in to access this content.</p>
    <button className="secondary-action" onClick={() => setOpen(true)}>Open account menu</button>
  </div>
  if (course && !(teacher ? session.teacher_courses : session.member_courses).includes(course)) {
    return <p className="state-panel" role="alert">{teacher ? 'Teacher access is required for this course.' : 'This area is private to course members.'}</p>
  }
  return children(session)
}

export const value = (form: FormData, key: string) => String(form.get(key) ?? '')

export function ConfirmAction({ label, message, action }: {
  label: string; message: string; action: () => Promise<unknown>
}) {
  const [armed, setArmed] = useState(false)
  return armed ? <div className="collab-confirm">
    <p>{message}</p>
    <AsyncForm name={label} submit={label} action={action} />
    <button className="secondary-action" onClick={() => setArmed(false)}>Cancel</button>
  </div> : <button className="danger-action" onClick={() => setArmed(true)}>{label}</button>
}
