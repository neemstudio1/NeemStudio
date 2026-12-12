import { NavLink } from 'react-router-dom'

import { Icon, type IconName } from '@/components/ui/Icon'

const tabClass =
  'flex flex-col items-center justify-center gap-[3px] rounded-[14px] text-[10.5px] text-t3 aria-[current]:text-t1'

function Tab({
  to,
  icon,
  label,
  end = false,
}: {
  to: string
  icon: IconName
  label: string
  end?: boolean
}) {
  return (
    <NavLink to={to} end={end} className={tabClass}>
      {({ isActive }) => (
        <>
          <Icon name={icon} size={20} strokeWidth={1.8} className={isActive ? 'text-mark' : ''} />
          {label}
        </>
      )}
    </NavLink>
  )
}

/** Barre d'onglets flottante des écrans ≤ 760 px (Accueil, Créer, Projets, Plus). */
export function MobileTabBar({ onMore }: { onMore: () => void }) {
  return (
    <nav
      aria-label="Navigation mobile"
      className="glass fixed inset-x-2.5 bottom-[calc(10px+env(safe-area-inset-bottom))] z-40 grid h-[62px] grid-cols-4 rounded-[22px] p-1.5 min-[761px]:hidden"
    >
      <Tab to="/" icon="home" label="Accueil" end />
      <NavLink to="/studios" className={`${tabClass} text-t1`}>
        <span className="grid h-[30px] w-10 place-items-center rounded-xl bg-acc text-acc-ink">
          <Icon name="plus" size={20} strokeWidth={2.2} />
        </span>
        Créer
      </NavLink>
      <Tab to="/projets" icon="folder" label="Projets" />
      <button type="button" onClick={onMore} className={tabClass}>
        <Icon name="menu" size={20} strokeWidth={1.8} />
        Plus
      </button>
    </nav>
  )
}
