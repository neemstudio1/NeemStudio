import { useEffect, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'

import { Button } from '@/components/ui/Button'
import { IconButton } from '@/components/ui/IconButton'
import { Notice } from '@/components/ui/Notice'
import { useActiveWorkspace, useMe } from '@/features/accounts/api'
import { InsufficientCreditsModal } from '@/features/credits/InsufficientCredits'
import { ProfileMenu } from '@/features/accounts/ProfileMenu'
import { WorkspaceSwitcher } from '@/features/accounts/WorkspaceSwitcher'
import { useLiveEvents } from '@/features/jobs/useLiveEvents'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

import { MobileMenu } from './shell/MobileMenu'
import { MobileTabBar } from './shell/MobileTabBar'
import { NavLinks } from './shell/NavLinks'
import { ThemeToggle } from './shell/ThemeToggle'
import { Brand, CreditsPill, NotificationsButton, SearchButton } from './shell/TopBarWidgets'

export function AppLayout() {
  const { data: me, error, refetch } = useMe()
  const workspace = useActiveWorkspace()
  const { workspaceId, setWorkspaceId } = useActiveWorkspaceStore()
  const [menuOpen, setMenuOpen] = useState(false)
  const { pathname } = useLocation()
  const inProject = pathname.startsWith('/projets/')

  // Première visite, ou espace mémorisé devenu inaccessible.
  useEffect(() => {
    if (workspace && workspace.id !== workspaceId) setWorkspaceId(workspace.id)
  }, [workspace, workspaceId, setWorkspaceId])

  useLiveEvents(workspace?.id)

  // Nouvelle page : on repart du haut.
  useEffect(() => {
    window.scrollTo(0, 0)
  }, [pathname])

  const openMenu = () => {
    setMenuOpen(true)
  }

  return (
    <div className="min-h-dvh">
      <a
        href="#contenu"
        className="sr-only z-[100] rounded-control bg-acc px-3 py-2 font-semibold text-acc-ink focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
      >
        Aller au contenu
      </a>
      {/* Le flou est porté par un pseudo-élément : posé sur la barre elle-même, il empêcherait
          les menus déroulants (enfants de la barre) de flouter la page. */}
      <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-hair px-[clamp(12px,1.6vw,24px)] before:absolute before:inset-0 before:-z-10 before:bg-(--nav) before:backdrop-blur-[20px] before:backdrop-saturate-[1.6]">
        <IconButton
          icon="menu"
          label="Ouvrir le menu"
          tone="quiet"
          className="max-[760px]:hidden min-[1400px]:hidden"
          onClick={openMenu}
        />
        <Brand />
        <div className="ml-3 hidden min-[1400px]:block">
          <NavLinks />
        </div>
        <div className="ml-auto flex min-w-0 items-center gap-2">
          {me && workspace && <WorkspaceSwitcher workspaces={me.workspaces} active={workspace} />}
          <div className="contents max-[760px]:hidden">
            <SearchButton />
          </div>
          <ThemeToggle />
          <div className="contents max-[760px]:hidden">
            <CreditsPill />
          </div>
          <NotificationsButton />
          {me && <ProfileMenu me={me} />}
        </div>
      </header>

      <main
        id="contenu"
        className={`mx-auto w-full max-w-[1720px] px-[clamp(12px,1.6vw,24px)] pt-8 ${inProject ? '' : 'pb-16 max-[760px]:pb-28'}`}
      >
        {error && !me && (
          <div className="flex flex-col items-start gap-4">
            <Notice tone="error">Impossible de charger votre compte : {error.message}</Notice>
            <Button variant="ghost" onClick={() => void refetch()}>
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

      {/* Dans un projet, la barre « Retour / Valider » de l'étape prend sa place. */}
      {!inProject && <MobileTabBar onMore={openMenu} />}
      <InsufficientCreditsModal />
      {menuOpen && (
        <MobileMenu
          onClose={() => {
            setMenuOpen(false)
          }}
        />
      )}
    </div>
  )
}
