import { useEffect, useId, useRef, useState } from 'react'

import { plain } from '@/lib/text'

import { Icon } from './Icon'
import { fieldClass, Input } from './Input'

export interface SearchGroup {
  label: string
  options: readonly string[]
}

interface SearchSelectProps {
  label: string
  /** Valeur choisie ; vide : aucune. */
  value: string
  groups: readonly SearchGroup[]
  searchPlaceholder: string
  disabled?: boolean
  onChange: (value: string) => void
}

/** Nom qui commence par la recherche d'abord, puis nom qui la contient. */
function search(groups: readonly SearchGroup[], query: string): readonly SearchGroup[] {
  const wanted = plain(query.trim())
  if (!wanted) return groups
  const names = [...new Set(groups.flatMap(({ options }) => options))]
  const starts = names.filter((name) => plain(name).startsWith(wanted))
  const contains = names.filter((name) => !starts.includes(name) && plain(name).includes(wanted))
  return [{ label: 'Résultats', options: [...starts, ...contains] }]
}

/**
 * Longue liste avec recherche. Elle s'ouvre dans la page, sous le champ : dans une colonne qui
 * défile, une liste flottante serait coupée.
 */
export function SearchSelect({
  label,
  value,
  groups,
  searchPlaceholder,
  disabled = false,
  onChange,
}: SearchSelectProps) {
  const id = useId()
  const root = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const list = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)

  const shown = search(groups, query)
  const flat = shown.flatMap(({ options }) => options)

  useEffect(() => {
    if (!open || !list.current) return
    const option = list.current.querySelector<HTMLElement>('[data-active]')
    if (!option) return
    // La liste défile, pas la page.
    const box = list.current.getBoundingClientRect()
    const row = option.getBoundingClientRect()
    if (row.top < box.top) list.current.scrollTop -= box.top - row.top
    else if (row.bottom > box.bottom) list.current.scrollTop += row.bottom - box.bottom
  }, [open, active])

  const toggle = () => {
    setQuery('')
    setActive(Math.max(groups.flatMap(({ options }) => options).indexOf(value), 0))
    setOpen((old) => !old)
  }
  const close = () => {
    setOpen(false)
    button.current?.focus()
  }
  const choose = (option: string) => {
    if (option !== value) onChange(option)
    close()
  }

  return (
    <div
      ref={root}
      className="flex flex-col gap-1.5"
      onBlur={(event) => {
        if (!(event.relatedTarget instanceof Node) || !root.current?.contains(event.relatedTarget))
          setOpen(false)
      }}
    >
      <span id={`${id}-label`} className="text-[13px] font-medium text-t2">
        {label}
      </span>
      <button
        ref={button}
        id={`${id}-value`}
        type="button"
        disabled={disabled}
        aria-labelledby={`${id}-label ${id}-value`}
        aria-expanded={open}
        onClick={toggle}
        className={`flex h-10 items-center gap-2 text-left ${fieldClass}`}
      >
        <span className={`min-w-0 flex-1 truncate ${value ? '' : 'text-t3'}`}>
          {value || 'À choisir'}
        </span>
        <Icon
          name="chev"
          size={14}
          className={`shrink-0 text-t3 transition-transform ${open ? 'rotate-180' : ''}`}
        />
      </button>
      {open && (
        <div className="flex flex-col gap-1.5 rounded-tile border border-line bg-panel-2 p-1.5">
          <Input
            autoFocus
            role="combobox"
            aria-label={searchPlaceholder}
            aria-expanded
            aria-controls={`${id}-list`}
            aria-activedescendant={flat[active] ? `${id}-${String(active)}` : undefined}
            autoComplete="off"
            placeholder={searchPlaceholder}
            value={query}
            onChange={(event) => {
              setQuery(event.target.value)
              setActive(0)
            }}
            onKeyDown={(event) => {
              if (event.key === 'Escape') close()
              else if (event.key === 'ArrowDown') setActive(Math.min(active + 1, flat.length - 1))
              else if (event.key === 'ArrowUp') setActive(Math.max(active - 1, 0))
              else if (event.key === 'Enter') {
                const option = flat[active]
                if (option) choose(option)
              } else return
              event.preventDefault()
            }}
          />
          <div
            ref={list}
            id={`${id}-list`}
            role="listbox"
            aria-label={label}
            // Focalisable à la souris : cliquer sur la barre de défilement ne ferme pas la liste.
            tabIndex={-1}
            className="max-h-60 overflow-y-auto outline-none [scrollbar-width:thin]"
          >
            {shown.map((group) => (
              <div key={group.label} role="group" aria-label={group.label}>
                <p aria-hidden="true" className="px-2.5 pt-1.5 pb-1 text-xs text-t3">
                  {group.label}
                </p>
                {group.options.map((option) => {
                  const index = flat.indexOf(option)
                  return (
                    <div
                      key={option}
                      id={`${id}-${String(index)}`}
                      role="option"
                      aria-selected={option === value}
                      data-active={index === active ? '' : undefined}
                      onClick={() => {
                        choose(option)
                      }}
                      className={`flex min-h-9 cursor-pointer items-center gap-2 rounded-control px-2.5 text-sm hover:bg-hover ${
                        index === active ? 'bg-hover' : ''
                      }`}
                    >
                      <span className="min-w-0 flex-1">{option}</span>
                      {option === value && (
                        <Icon name="check" size={14} className="shrink-0 text-acc" />
                      )}
                    </div>
                  )
                })}
              </div>
            ))}
            {flat.length === 0 && (
              <p className="px-2.5 py-2 text-sm text-t3">Aucun résultat pour « {query.trim()} ».</p>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
