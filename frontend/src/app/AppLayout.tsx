import { Link, Outlet } from 'react-router-dom'

import { Button } from '@/components/ui/Button'
import { Notice } from '@/components/ui/Notice'
import { useMe } from '@/features/accounts/api'
import { ProfileMenu } from '@/features/accounts/ProfileMenu'

export function AppLayout() {
  const { data: me, error, refetch } = useMe()

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-10 flex h-14 items-center gap-4 border-b border-line bg-page px-4 sm:px-6">
        <Link to="/" className="font-bold tracking-tight">
          NEEM STUDIO
        </Link>
        <div className="ml-auto">{me && <ProfileMenu me={me} />}</div>
      </header>
      <main className="mx-auto w-full max-w-5xl px-4 py-10 sm:px-6">
        {error && !me ? (
          <div className="flex flex-col items-start gap-4">
            <Notice tone="error">Impossible de charger votre compte : {error.message}</Notice>
            <Button variant="secondary" onClick={() => void refetch()}>
              Réessayer
            </Button>
          </div>
        ) : (
          me && <Outlet />
        )}
      </main>
    </div>
  )
}
