import { Avatar } from '@/components/ui/Avatar'
import { Dropdown, DropdownItem } from '@/components/ui/Dropdown'
import { SegmentedControl } from '@/components/ui/SegmentedControl'
import { Toggle } from '@/components/ui/Toggle'
import { useAuth } from '@/features/auth/useAuth'
import { useDataSaverStore } from '@/features/media/dataSaver'
import { useThemeStore, type ThemePreference } from '@/lib/theme'

import type { Me } from './api'

const THEMES = [
  { value: 'dark', label: 'Nuit' },
  { value: 'light', label: 'Jour' },
  { value: 'system', label: 'Système' },
] as const satisfies readonly { value: ThemePreference; label: string }[]

export function ProfileMenu({ me }: { me: Me }) {
  const { signOut } = useAuth()
  const { preference, setPreference } = useThemeStore()
  const dataSaver = useDataSaverStore()
  const name = me.display_name ?? me.email
  return (
    <Dropdown
      label="Profil"
      align="right"
      triggerClassName="flex shrink-0 items-center rounded-full"
      trigger={<Avatar name={name} url={me.avatar_url} />}
    >
      {(close) => (
        <>
          <div className="px-2.5 py-2">
            <p className="truncate font-semibold">{name}</p>
            <p className="truncate text-[13px] text-t2">{me.email}</p>
          </div>
          <div className="px-2.5 pt-1 pb-2.5">
            <p className="mb-1.5 text-xs text-t3">Thème</p>
            <SegmentedControl
              label="Thème"
              options={THEMES}
              value={preference}
              onChange={setPreference}
              className="w-full"
            />
          </div>
          <div className="px-2.5 pb-2.5">
            <Toggle
              label="Économie de données"
              description="Miniatures, vidéos chargées à la lecture"
              checked={dataSaver.enabled}
              onChange={dataSaver.setEnabled}
            />
          </div>
          <div className="my-1 h-px bg-hair" />
          <DropdownItem to="/parametres/equipe" icon="users" onSelect={close}>
            Équipe et rôles
          </DropdownItem>
          <DropdownItem to="/parametres" icon="gear" onSelect={close}>
            Paramètres
          </DropdownItem>
          <DropdownItem icon="arrowR" onSelect={() => void signOut()}>
            Se déconnecter
          </DropdownItem>
        </>
      )}
    </Dropdown>
  )
}
