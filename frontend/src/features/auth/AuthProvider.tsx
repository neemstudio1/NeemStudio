import type { Session } from '@supabase/supabase-js'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react'

import { supabase } from '@/lib/supabase'

import { AuthContext, type AuthState } from './useAuth'

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [session, setSession] = useState<Session | null | undefined>(undefined)
  const userId = useRef<string | null>(null)

  useEffect(() => {
    // Émet INITIAL_SESSION dès l'abonnement, puis chaque connexion, déconnexion ou renouvellement.
    const { data } = supabase.auth.onAuthStateChange((_event, next) => {
      const nextId = next?.user.id ?? null
      // Autre utilisateur : ne jamais lui montrer les données du précédent.
      if (userId.current !== null && userId.current !== nextId) queryClient.clear()
      userId.current = nextId
      setSession(next)
    })
    return () => {
      data.subscription.unsubscribe()
    }
  }, [queryClient])

  const value = useMemo<AuthState>(
    () => ({
      session,
      signOut: async () => {
        await supabase.auth.signOut({ scope: 'local' })
      },
    }),
    [session],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
