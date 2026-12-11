import { useState, type SyntheticEvent } from 'react'

import { authErrorMessage } from './errors'

/** État commun aux formulaires d'authentification : envoi en cours, erreur en français. */
export function useAuthForm(submit: (data: FormData) => Promise<{ error: unknown }>) {
  const [error, setError] = useState<string | null>(null)
  const [pending, setPending] = useState(false)

  async function run(form: HTMLFormElement) {
    setError(null)
    setPending(true)
    try {
      const result = await submit(new FormData(form))
      if (result.error) setError(authErrorMessage(result.error))
    } catch (cause) {
      setError(authErrorMessage(cause))
    } finally {
      setPending(false)
    }
  }

  return {
    error,
    pending,
    showError: (cause: unknown) => {
      setError(authErrorMessage(cause))
    },
    onSubmit: (event: SyntheticEvent<HTMLFormElement>) => {
      event.preventDefault()
      void run(event.currentTarget)
    },
  }
}

export function field(data: FormData, name: string): string {
  const value = data.get(name)
  return typeof value === 'string' ? value : ''
}
