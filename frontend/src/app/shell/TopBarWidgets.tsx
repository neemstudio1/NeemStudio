import { Link } from 'react-router-dom'

import { Badge } from '@/components/ui/Badge'
import { Dropdown } from '@/components/ui/Dropdown'
import { Icon } from '@/components/ui/Icon'
import { toast } from '@/components/ui/toastStore'

/** Valeur fictive : le vrai solde arrive avec le module crédits (J11). */
const DEMO_CREDITS = 1250

const framed = 'border border-(--card-line) bg-(--ctl)'

export function SearchButton() {
  return (
    <button
      type="button"
      // branché en J28 (palette de commandes)
      onClick={() => {
        toast('La recherche rapide arrive bientôt.')
      }}
      aria-label="Rechercher"
      aria-keyshortcuts="Meta+K Control+K"
      className={`flex h-9 shrink-0 items-center gap-2 rounded-control px-2.5 text-[13px] text-t3 transition-colors hover:bg-(--ctl-h) hover:text-t1 max-[1640px]:w-9 max-[1640px]:justify-center max-[1640px]:px-0 ${framed}`}
    >
      <Icon name="search" size={15} />
      <span className="max-[1640px]:hidden">Rechercher</span>
      <kbd className="rounded-md border border-hair px-1.5 font-mono text-[11px] text-t3 max-[1640px]:hidden">
        ⌘K
      </kbd>
    </button>
  )
}

/** compact : dans la barre du haut, le badge « Démo » cède la place quand la navigation est serrée. */
export function CreditsPill({ compact = false }: { compact?: boolean }) {
  const value = DEMO_CREDITS.toLocaleString('fr-FR')
  return (
    <div
      className={`flex h-9 shrink-0 items-center gap-2 rounded-control pr-1 pl-2.5 text-[13px] ${framed}`}
    >
      <Icon name="bolt" size={14} className="text-mark" />
      <span
        className="font-mono font-semibold"
        aria-label={`${value} crédits (valeur de démonstration)`}
      >
        {value}
      </span>
      <Badge variant="demo" className={compact ? 'min-[1400px]:max-[1640px]:hidden' : ''}>
        Démo
      </Badge>
      <Link
        to="/credits"
        aria-label="Acheter des crédits"
        className="grid size-7 place-items-center rounded-lg bg-s3 text-t1 hover:bg-s4"
      >
        <Icon name="plus" size={14} />
      </Link>
    </div>
  )
}

export function NotificationsButton() {
  // branché en J25 (notifications)
  return (
    <Dropdown
      label="Notifications"
      align="right"
      panelClassName="w-72"
      triggerClassName={`grid size-9 shrink-0 place-items-center rounded-control text-t2 hover:bg-(--ctl-h) hover:text-t1 ${framed}`}
      trigger={<Icon name="bell" size={17} />}
    >
      {() => (
        <div className="flex flex-col items-center gap-2 px-4 py-6 text-center">
          <Icon name="bell" size={22} className="text-t3" />
          <p className="text-sm font-medium">Aucune notification</p>
          <p className="text-xs text-t3">
            Les fins de génération et commentaires s’afficheront ici.
          </p>
        </div>
      )}
    </Dropdown>
  )
}

export function Brand() {
  return (
    <Link
      to="/"
      aria-label="NEEM STUDIO, accueil"
      className="flex shrink-0 items-center gap-2.5 rounded-control"
    >
      <span className="grid size-7 place-items-center rounded-[9px] bg-acc text-acc-ink">
        <svg
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.6"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M5 19V5l14 14V5" />
        </svg>
      </span>
      <span className="text-[15px] font-[760] tracking-[-0.02em] whitespace-nowrap max-[420px]:hidden">
        NEEM STUDIO
      </span>
    </Link>
  )
}
