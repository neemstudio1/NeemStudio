import { useState } from 'react'

import { Card } from '@/components/ui/Card'
import { Field } from '@/components/ui/Field'
import { SearchSelect, type SearchGroup } from '@/components/ui/SearchSelect'
import { SegmentedControl } from '@/components/ui/SegmentedControl'
import { toast } from '@/components/ui/toastStore'
import {
  useUpdateProject,
  type Goal,
  type Project,
  type ProjectChanges,
} from '@/features/projects/api'

import { COUNTRIES, LANGUAGES, TOP_MARKETS } from './markets'

const GOALS: readonly { value: Goal; label: string }[] = [
  { value: 'conversion_cod', label: 'Conversion COD' },
  { value: 'awareness', label: 'Notoriété' },
  { value: 'organic', label: 'Organique' },
]
/** Une valeur enregistrée qui n'est plus dans la liste reste proposée. */
function withCurrent(groups: SearchGroup[], current: string | undefined): SearchGroup[] {
  if (!current || groups.some(({ options }) => options.includes(current))) return groups
  return [{ label: 'Choix actuel', options: [current] }, ...groups]
}

const MARKET_GROUPS: SearchGroup[] = [
  { label: 'Souvent choisis', options: TOP_MARKETS },
  { label: 'Tous les pays', options: COUNTRIES.filter((name) => !TOP_MARKETS.includes(name)) },
]
const LANGUAGE_GROUPS: SearchGroup[] = [
  { label: 'Toutes les langues', options: Object.keys(LANGUAGES) },
]

/** ③ Cible & format, rangés avec le projet : le même produit peut viser plusieurs marchés. */
export function TargetPanel({
  project,
  audienceHint,
  readOnly,
}: {
  project: Project
  /** Public suggéré par la page du produit. */
  audienceHint: string | null
  readOnly: boolean
}) {
  const update = useUpdateProject(project.id)
  const target = project.settings
  const [audience, setAudience] = useState(target.audience ?? '')
  const [offer, setOffer] = useState(target.offer ?? '')

  const save = (changes: ProjectChanges) => {
    update.mutate(changes, {
      onError: (error) => {
        toast(error.message, 'err')
      },
    })
  }

  return (
    <Card className="flex flex-col gap-4">
      <h2 className="font-semibold">Cible & format</h2>
      <SearchSelect
        label="Marché"
        searchPlaceholder="Chercher un pays"
        disabled={readOnly}
        groups={withCurrent(MARKET_GROUPS, target.market)}
        value={target.market ?? ''}
        onChange={(market) => {
          save({ market })
        }}
      />
      <SearchSelect
        label="Langue"
        searchPlaceholder="Chercher une langue"
        disabled={readOnly}
        groups={withCurrent(LANGUAGE_GROUPS, target.language)}
        value={target.language ?? ''}
        onChange={(language) => {
          save({ language })
        }}
      />
      <Field
        label="Audience"
        value={audience}
        maxLength={300}
        readOnly={readOnly}
        placeholder={audienceHint ?? 'Femmes 22–40 ans, urbaines, actives'}
        onChange={(event) => {
          setAudience(event.target.value)
        }}
        onBlur={() => {
          if (audience.trim() !== (target.audience ?? ''))
            save({ audience: audience.trim() || null })
        }}
      />
      <Field
        label="Offre"
        value={offer}
        maxLength={300}
        readOnly={readOnly}
        placeholder="Livraison 24 h, paiement à la livraison"
        onChange={(event) => {
          setOffer(event.target.value)
        }}
        onBlur={() => {
          if (offer.trim() !== (target.offer ?? '')) save({ offer: offer.trim() || null })
        }}
      />
      <div className="flex flex-col gap-1.5">
        <span aria-hidden="true" className="text-[13px] font-medium text-t2">
          Objectif
        </span>
        {readOnly ? (
          <p className="text-sm text-t2">
            {GOALS.find((goal) => goal.value === target.goal)?.label ?? 'Non précisé'}
          </p>
        ) : (
          <SegmentedControl
            label="Objectif"
            className="w-full flex-wrap"
            options={GOALS}
            value={target.goal ?? ('' as Goal)}
            onChange={(goal) => {
              save({ goal })
            }}
          />
        )}
      </div>
    </Card>
  )
}
