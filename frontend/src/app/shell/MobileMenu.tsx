import { Link, useLocation } from 'react-router-dom'

import { Drawer } from '@/components/ui/Drawer'
import { Icon } from '@/components/ui/Icon'

import { CreditsPill } from './TopBarWidgets'
import { isActive } from './navigation'
import { useNav } from './useNav'

/** Menu plein écran des petits écrans (burger, onglet « Plus ») : toute la navigation en liste. */
export function MobileMenu({ onClose }: { onClose: () => void }) {
  const { pathname } = useLocation()
  const nav = useNav()
  return (
    <Drawer title="Menu" side="left" onClose={onClose}>
      <div className="mb-4">
        <CreditsPill />
      </div>
      <nav aria-label="Navigation principale" className="flex flex-col gap-4">
        {nav.map((entry) => (
          <section key={entry.id}>
            {entry.to ? (
              <Link
                to={entry.to}
                onClick={onClose}
                aria-current={isActive(entry, pathname) ? 'page' : undefined}
                className="flex h-10 items-center rounded-control px-2.5 text-[15px] font-semibold hover:bg-hover aria-[current]:bg-s3"
              >
                {entry.label}
              </Link>
            ) : (
              <>
                <h3 className="eyebrow px-2.5 pb-1">{entry.label}</h3>
                <ul>
                  {entry.items?.map((item) => (
                    <li key={item.to + item.label}>
                      <Link
                        to={item.to}
                        onClick={onClose}
                        aria-current={pathname === item.to ? 'page' : undefined}
                        className="flex h-10 items-center gap-2.5 rounded-control px-2.5 text-sm hover:bg-hover aria-[current]:bg-s3"
                      >
                        <Icon name={item.icon} size={17} className="text-t3" />
                        {item.label}
                      </Link>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </section>
        ))}
      </nav>
    </Drawer>
  )
}
