import { ChevronDown, CircleUserRound, Network } from 'lucide-react'
import { type FormEvent, useEffect, useRef, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { useAuth } from './auth'

const navigation = [
  ['/dashboard', 'Dashboard'], ['/explore', 'Knowledge Explorer'], ['/resources', 'Resources'],
  ['/questions', 'Q&A'], ['/contributions', 'Contributions'], ['/teacher', 'Teacher Workspace'],
] as const

function AccountMenu() {
  const { session, loading, error, refresh, open, setOpen, signIn, signOut } = useAuth()
  const root = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const email = useRef<HTMLInputElement>(null)
  const [pending, setPending] = useState(false)
  const [problem, setProblem] = useState('')

  useEffect(() => {
    if (!open) return
    email.current?.focus()
    function dismissOutside(event: PointerEvent) {
      if (event.target instanceof Node && !root.current?.contains(event.target)) setOpen(false)
    }
    function dismissWithEscape(event: KeyboardEvent) {
      if (event.key !== 'Escape') return
      setOpen(false)
      trigger.current?.focus()
    }
    document.addEventListener('pointerdown', dismissOutside)
    document.addEventListener('keydown', dismissWithEscape)
    return () => {
      document.removeEventListener('pointerdown', dismissOutside)
      document.removeEventListener('keydown', dismissWithEscape)
    }
  }, [open, loading, setOpen])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    const fields = new FormData(event.currentTarget)
    setPending(true)
    setProblem('')
    try {
      if (session) await signOut()
      else await signIn(String(fields.get('email')), String(fields.get('password')))
      trigger.current?.focus()
    } catch (failure) {
      setProblem(failure instanceof Error ? failure.message : 'Account request failed.')
    } finally {
      setPending(false)
    }
  }

  return <div className="account-menu" ref={root}>
    <button className={session ? 'secondary-action account-trigger' : 'primary-action account-trigger'}
      ref={trigger} aria-expanded={open} aria-controls="interlearn-account-panel" onClick={() => {
        setProblem('')
        setOpen(!open)
      }}>
      {session ? <>
        <CircleUserRound size={19} aria-hidden="true" />
        <span>{session.display_name}</span>
        <ChevronDown size={15} aria-hidden="true" />
      </> : 'Sign in'}
    </button>
    {open && <section className="account-panel" id="interlearn-account-panel" aria-label="Account">
      {loading ? <p role="status">Checking your session…</p> : error ? <>
        <p role="alert">{error}</p>
        <button className="secondary-action" onClick={refresh}>Retry session</button>
      </> : <form aria-label={session ? 'Account actions' : 'InterLearn sign in'} onSubmit={submit}>
        {session ? <div className="account-identity">
          <strong>{session.display_name}</strong>
          <p>{session.email}</p>
        </div> : <>
          <label>Email <input ref={email} name="email" type="email" autoComplete="username" required /></label>
          <label>Password <input name="password" type="password" autoComplete="current-password" required /></label>
        </>}
        {problem && <p className="account-error" role="alert">{problem}</p>}
        <button className={session ? 'secondary-action' : 'primary-action'} disabled={pending}>
          {session ? 'Sign out' : 'Sign in'}
        </button>
      </form>}
    </section>}
  </div>
}

export function GlobalHeader() {
  const { pathname } = useLocation()
  return <header className="topbar">
    <div className="frame site-header-inner">
      <Link to="/dashboard" className="brand flex items-center gap-3">
        <span className="brand-mark"><Network size={21} strokeWidth={2} aria-hidden="true" /></span>
        InterLearn
      </Link>
      <nav aria-label="Main navigation" className="main-navigation">
        {navigation.map(([path, title]) => <Link key={path} className="nav-link" to={path}
          aria-current={pathname === path ? 'page' : undefined}>{title}</Link>)}
      </nav>
      <AccountMenu />
    </div>
  </header>
}
