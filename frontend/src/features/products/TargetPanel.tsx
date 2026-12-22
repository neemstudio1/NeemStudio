import { useState } from 'react'

import { Card } from '@/components/ui/Card'
import { Field } from '@/components/ui/Field'
import { SegmentedControl } from '@/components/ui/SegmentedControl'
import { Select } from '@/components/ui/Select'
import { toast } from '@/components/ui/toastStore'
import {
  useUpdateProject,
  type Goal,
  type Project,
  type ProjectChanges,
} from '@/features/projects/api'

const MARKETS = ['Côte d’Ivoire', 'Sénégal', 'Cameroun', 'Nigeria', 'Ghana', 'Maroc', 'France']
const LANGUAGES = [
  'Français (CI)',
  'Français (SN)',
  'Français (FR)',
  'English (NG)',
  'Wolof',
  'Pidgin',
]
const GOALS: readonly { value: Goal; label: string }[] = [
  { value: 'conversion_cod', label: 'Conversion COD' },
  { value: 'awareness', label: 'Notoriété' },
  { value: 'organic', label: 'Organique' },
]
const NONE = ''

function options(values: string[], current: string | undefined) {
  const all = current && !values.includes(current) ? [...values, current] : values
  return [{ value: NONE, label: 'À choisir' }, ...all.map((value) => ({ value, label: value }))]
}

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
      <label className="flex flex-col gap-1.5 text-[13px] font-medium text-t2">
        Marché
        <Select
          disabled={readOnly}
          options={options(MARKETS, target.market)}
          value={target.market ?? NONE}
          onChange={(event) => {
            save({ market: event.target.value || null })
          }}
        />
      </label>
      <label className="flex flex-col gap-1.5 text-[13px] font-medium text-t2">
        Langue
        <Select
          disabled={readOnly}
          options={options(LANGUAGES, target.language)}
          value={target.language ?? NONE}
          onChange={(event) => {
            save({ language: event.target.value || null })
          }}
        />
      </label>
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
