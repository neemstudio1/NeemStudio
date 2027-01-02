import { useState } from 'react'

import { Chip } from '@/components/ui/Chip'
import { Icon } from '@/components/ui/Icon'
import { Input } from '@/components/ui/Input'

import { familyOf, FONTS, KINDS, type FontName } from './fonts'

/** « Élégante » se trouve avec « elegante ». */
const plain = (text: string) =>
  text
    .normalize('NFD')
    .replace(/[^a-z0-9]/gi, '')
    .toLowerCase()

/** Choix d'une police, repliable : chaque nom est écrit avec la sienne. */
export function FontPicker({
  value,
  disabled,
  onChange,
}: {
  value: FontName | null
  disabled: boolean
  onChange: (font: FontName | null) => void
}) {
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState('')
  const [kind, setKind] = useState<string | null>(null)
  const chosen = FONTS.find((font) => font.value === value)
  const found = FONTS.filter(
    (font) => (!kind || font.kind === kind) && plain(font.label).includes(plain(search)),
  )
  return (
    <div role="group" aria-label="Police" className="flex flex-col gap-1.5">
      <span className="text-[13px] text-t2">Police</span>
      <button
        type="button"
        aria-expanded={open}
        aria-label={`Police : ${chosen?.label ?? 'Geist'}`}
        disabled={disabled}
        onClick={() => {
          setOpen(!open)
        }}
        className="flex h-10 items-center justify-between gap-2 rounded-control border border-line bg-(--field) px-3.5 text-left enabled:hover:border-line-2 disabled:opacity-60"
      >
        <span className="truncate text-base font-bold" style={{ fontFamily: familyOf(value) }}>
          {chosen?.label ?? 'Geist'}
        </span>
        <Icon name="chev" size={14} className={`shrink-0 text-t3 ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && !disabled && (
        <div className="flex flex-col gap-2 rounded-control border border-line bg-panel-2 p-2">
          <Input
            type="search"
            aria-label="Chercher une police"
            placeholder={`Chercher parmi ${String(FONTS.length)} polices`}
            value={search}
            onChange={(event) => {
              setSearch(event.target.value)
            }}
          />
          <div className="flex flex-wrap gap-1.5">
            {KINDS.map(({ value, label }) => (
              <Chip
                key={value}
                selected={kind === value}
                className="h-7 px-2.5 text-xs"
                onClick={() => {
                  setKind(kind === value ? null : value)
                }}
              >
                {label}
              </Chip>
            ))}
          </div>
          <div className="grid max-h-56 grid-cols-2 gap-1 overflow-y-auto overscroll-contain [scrollbar-width:thin]">
            {found.map((font) => (
              <button
                key={font.label}
                type="button"
                title={font.label}
                aria-pressed={font.value === value}
                onClick={() => {
                  onChange(font.value)
                }}
                style={{ fontFamily: familyOf(font.value) }}
                // Hors de la vue, un nom n'est pas dessiné : sa police n'est pas téléchargée.
                className={`h-10 truncate rounded-lg border px-2 text-[15px] font-bold transition-colors [contain-intrinsic-size:auto_40px] [content-visibility:auto] ${
                  font.value === value
                    ? 'border-mark bg-(--chip-on) text-t1'
                    : 'border-transparent text-t2 hover:bg-(--chip-h) hover:text-t1'
                }`}
              >
                {font.label}
              </button>
            ))}
            {found.length === 0 && (
              <p className="col-span-2 py-3 text-center text-sm text-t3">Aucune police trouvée.</p>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
