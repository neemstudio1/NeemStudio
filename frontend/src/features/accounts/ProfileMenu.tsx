import { Avatar } from '@/components/ui/Avatar'
import { Button } from '@/components/ui/Button'
import { Menu } from '@/components/ui/Menu'
import { useAuth } from '@/features/auth/useAuth'

import type { Me } from './api'

export function ProfileMenu({ me }: { me: Me }) {
  const { signOut } = useAuth()
  const name = me.display_name ?? me.email
  return (
    <Menu label="Profil" align="right" trigger={<Avatar name={name} url={me.avatar_url} />}>
      {() => (
        <>
          <div className="px-3 py-2">
            <p className="truncate font-semibold">{name}</p>
            <p className="truncate text-sm text-ink-2">{me.email}</p>
          </div>
          <Button
            variant="ghost"
            className="w-full justify-start rounded-xl px-3"
            onClick={() => void signOut()}
          >
            Se déconnecter
          </Button>
        </>
      )}
    </Menu>
  )
}
