import { Link, useLocation } from 'react-router-dom'

import { Dropdown, DropdownItem } from '@/components/ui/Dropdown'
import { Icon } from '@/components/ui/Icon'

import { isActive } from './navigation'
import { useNav } from './useNav'

const linkBase =
  'inline-flex h-7 items-center gap-1 rounded-[9px] px-2.5 text-[13.5px] font-medium whitespace-nowrap transition-colors'
const linkIdle = 'text-t2 hover:bg-hover hover:text-t1'
const linkOn = 'bg-(--nav-on) text-t1 shadow-(--nav-on-shadow)'

/** Point de couleur de la rubrique active (jaune la nuit, violet le jour). */
function ActiveDot() {
  return <span aria-hidden="true" className="ml-1.5 size-[5px] rounded-full bg-mark" />
}

/** Liens principaux de la barre du haut (écrans larges). */
export function NavLinks() {
  const { pathname } = useLocation()
  const nav = useNav()
  return (
    <nav
      aria-label="Navigation principale"
      className="flex h-9 items-center gap-px rounded-xl border border-hair bg-(--nav-group) p-[3px]"
    >
      {nav.map((entry) => {
        const active = isActive(entry, pathname)
        if (entry.to)
          return (
            <Link
              key={entry.id}
              to={entry.to}
              aria-current={active ? 'page' : undefined}
              className={`${linkBase} ${active ? linkOn : linkIdle}`}
            >
              {entry.label}
              {active && <ActiveDot />}
            </Link>
          )
        return (
          <Dropdown
            key={entry.id}
            panelClassName="w-72 mt-3"
            triggerClassName={(open) => `${linkBase} ${active || open ? linkOn : linkIdle}`}
            trigger={
              <>
                {entry.label}
                {active && <ActiveDot />}
                <Icon name="chev" size={12} className="text-t3" />
              </>
            }
          >
            {(close) =>
              entry.items?.map((item) => (
                <DropdownItem
                  key={item.to + item.label}
                  to={item.to}
                  icon={item.icon}
                  description={item.description}
                  current={pathname === item.to}
                  onSelect={close}
                >
                  {item.label}
                </DropdownItem>
              ))
            }
          </Dropdown>
        )
      })}
    </nav>
  )
}
