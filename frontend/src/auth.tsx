import { createContext, type ReactNode, useContext, useState } from 'react'
import { type Session, useApi, writeApi } from './api'

interface AccountState {
  session: Session | null
  loading: boolean
  error?: string
  refresh: () => void
  open: boolean
  setOpen: (open: boolean) => void
  signIn: (email: string, password: string) => Promise<void>
  signOut: () => Promise<void>
}

const AccountContext = createContext<AccountState | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const { result, retry } = useApi<Session | null>('/auth/session')
  const [open, setOpen] = useState(false)

  return <AccountContext.Provider value={{
    session: result?.data ?? null, loading: !result, error: result?.error,
    refresh: retry, open, setOpen,
    signIn: async (email, password) => {
      await writeApi('/auth/login', 'POST', { email, password })
      setOpen(false)
      retry()
    },
    signOut: async () => {
      await writeApi('/auth/logout', 'POST')
      setOpen(false)
      retry()
    },
  }}>{children}</AccountContext.Provider>
}

export function useAuth() {
  const account = useContext(AccountContext)
  if (!account) throw new Error('Account components must be rendered inside AuthProvider.')
  return account
}
