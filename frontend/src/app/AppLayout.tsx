import { useEffect } from 'react'
import { Link, Outlet } from 'react-router-dom'

import { Button } from '@/components/ui/Button'
import { Notice } from '@/components/ui/Notice'
import { useActiveWorkspace, useMe } from '@/features/accounts/api'
import { ProfileMenu } from '@/features/accounts/ProfileMenu'
import { WorkspaceSwitcher } from '@/features/accounts/WorkspaceSwitcher'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

export function AppLayout() {
  const { data: me, error, refetch } = useMe()
  const workspace = useActiveWorkspace()
  const { workspaceId, setWorkspaceId } = useActiveWorkspaceStore()

  // Première visite, ou espace mémorisé devenu inaccessible.
  useEffect(() => {
    if (workspace && workspace.id !== workspaceId) setWorkspaceId(workspace.id)
  }, [workspace, workspaceId, setWorkspaceId])

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-10 flex h-14 items-center gap-3 border-b border-line bg-page px-4 sm:gap-5 sm:px-6">
        <Link to="/" className="shrink-0 font-bold tracking-tight">
          NEEM <span className="hidden sm:inline">STUDIO</span>
        </Link>
        {me && workspace && <WorkspaceSwitcher workspaces={me.workspaces} active={workspace} />}
        <div className="ml-auto">{me && <ProfileMenu me={me} />}</div>
      </header>
      <main className="mx-auto w-full max-w-5xl px-4 py-10 sm:px-6">
        {error && !me && (
          <div className="flex flex-col items-start gap-4">
            <Notice tone="error">Impossible de charger votre compte : {error.message}</Notice>
            <Button variant="secondary" onClick={() => void refetch()}>
              Réessayer
            </Button>
          </div>
        )}
        {me && !workspace && (
          <Notice tone="error">
            Vous ne faites plus partie d’aucun espace. Demandez une invitation.
          </Notice>
        )}
        {/* Les pages attendent que X-Workspace-Id corresponde à l'espace affiché. */}
        {workspace && workspace.id === workspaceId && <Outlet />}
      </main>
    </div>
  )
}
