import type { Session } from '@supabase/supabase-js'
import { createContext, useContext } from 'react'

export interface AuthState {
  /** undefined : session en cours de lecture. null : visiteur non connecté. */
  session: Session | null | undefined
  signOut: () => Promise<void>
}

export const AuthContext = createContext<AuthState | null>(null)

export function useAuth(): AuthState {
  const auth = useContext(AuthContext)
  if (!auth) throw new Error('useAuth doit être utilisé sous <AuthProvider>')
  return auth
}
