import { Card } from '@/components/ui/Card'
import { Icon } from '@/components/ui/Icon'
import { toast } from '@/components/ui/toastStore'
import type { Project } from '@/features/projects/api'

import { selectedOf, toInput, useScriptStep, useUpdateScript } from './api'

/** Panneau « Assistant script » : les 4 hooks et l'encadré « À savoir ». */
export function ScriptAssistant({ project, readOnly }: { project: Project; readOnly: boolean }) {
  const { data: step } = useScriptStep(project.id)
  const update = useUpdateScript(project.id)
  if (!step) return null
  const chosen = selectedOf(step)
  const opening = chosen?.beats[0]?.text.trim()

  const pickHook = (hook: string) => {
    if (!chosen) return
    // La phrase d'ouverture remplace le texte de la 1re réplique de la version choisie.
    const beats = chosen.beats.map((beat, index) =>
      toInput(index === 0 ? { ...beat, text: hook } : beat),
    )
    update.mutate(
      { scriptId: chosen.id, beats },
      {
        onError: (error) => {
          toast(error.message, 'err')
        },
      },
    )
  }

  return (
    <Card className="flex flex-col gap-4">
      <h2 className="flex items-center gap-2 font-semibold">
        <Icon name="spark" size={16} className="text-acc" />
        Assistant script
      </h2>
      {step.hooks.length > 0 && (
        <div
          role="radiogroup"
          aria-label="Phrase d’ouverture (hook)"
          className="flex flex-col gap-2"
        >
          <span className="text-xs font-semibold tracking-wide text-t3 uppercase">
            Phrase d’ouverture (hook)
          </span>
          {step.hooks.map((hook) => (
            <label
              key={hook}
              className="flex cursor-pointer items-start gap-2 rounded-tile border border-(--card-line) px-3 py-2 text-[13px]"
            >
              <input
                type="radio"
                name="script-hook"
                className="mt-0.5"
                checked={opening === hook.trim()}
                disabled={readOnly || !chosen || update.isPending}
                onChange={() => {
                  pickHook(hook)
                }}
              />
              <span>« {hook} »</span>
            </label>
          ))}
        </div>
      )}
      {step.notes.length > 0 && (
        <div className="flex flex-col gap-1.5 rounded-tile border border-warn/30 bg-warn/10 px-3 py-2.5">
          <span className="flex items-center gap-1.5 text-xs font-semibold text-warn">
            <Icon name="warn" size={12} />À savoir
          </span>
          <ul className="flex flex-col gap-1 text-[13px] text-t2">
            {step.notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  )
}
