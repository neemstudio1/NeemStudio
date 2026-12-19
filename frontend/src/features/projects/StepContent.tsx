import { TextareaField } from '@/components/ui/Field'

import type { ProjectStepState, StepData } from './api'
import { notesOf } from './checklist'

interface StepContentProps {
  step: ProjectStepState
  data: StepData
  onChange: (data: StepData) => void
  readOnly: boolean
}

/** Contenu provisoire : des notes. Chaque étape aura son propre écran (J12 à J23). */
export function StepContent({ step, data, onChange, readOnly }: StepContentProps) {
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-t2">
        L’écran complet de l’étape « {step.label} » arrive dans une prochaine tâche. En attendant,
        notez ici vos idées : elles sont gardées avec le projet.
      </p>
      <TextareaField
        label="Notes"
        rows={10}
        maxLength={20_000}
        readOnly={readOnly}
        value={notesOf(data)}
        onChange={(event) => {
          onChange({ ...data, notes: event.target.value })
        }}
      />
    </div>
  )
}
