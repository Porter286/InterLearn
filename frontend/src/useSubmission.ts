import { type FormEvent, useState } from 'react'

export function useSubmission(run: (data: FormData) => Promise<void>) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending) return
    const data = new FormData(event.currentTarget)
    setPending(true)
    setError('')
    try {
      await run(data)
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : 'The request failed.')
    } finally {
      setPending(false)
    }
  }

  return { pending, error, submit }
}
