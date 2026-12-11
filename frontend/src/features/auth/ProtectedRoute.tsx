import { Navigate, Outlet, useLocation } from 'react-router-dom'

import { withNext } from './redirect'
import { useAuth } from './useAuth'

export function ProtectedRoute() {
  const { session } = useAuth()
  const { pathname, search, hash } = useLocation()

  if (session === undefined) {
    return (
      <p role="status" className="p-10 text-center text-sm text-ink-2">
        Chargement…
      </p>
    )
  }
  if (session === null) {
    return <Navigate to={withNext('/connexion', pathname + search + hash)} replace />
  }
  return <Outlet />
}
