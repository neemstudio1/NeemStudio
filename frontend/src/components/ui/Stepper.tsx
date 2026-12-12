import { Icon } from './Icon'

export interface Step {
  label: string
  description?: string
}

interface StepperProps {
  steps: readonly Step[]
  /** Index de l'étape en cours (0 = première). */
  current: number
  label?: string
  /** Rend chaque étape déjà faite cliquable. */
  onSelect?: (index: number) => void
}

/** Stepper vertical des parcours : étapes faites (✓), en cours (pastille), à venir. */
export function Stepper({ steps, current, label = 'Étapes', onSelect }: StepperProps) {
  return (
    <ol aria-label={label} className="flex flex-col gap-0.5">
      {steps.map((step, index) => {
        const state = index < current ? 'done' : index === current ? 'current' : 'todo'
        const body = (
          <>
            <span
              aria-hidden="true"
              className={`grid size-6 shrink-0 place-items-center rounded-full text-xs font-semibold ${
                state === 'current'
                  ? 'bg-(--step-on) text-(--step-on-ink)'
                  : state === 'done'
                    ? 'bg-s4 text-t1'
                    : 'border border-(--step-todo-line) bg-(--step-todo) text-(--step-todo-ink)'
              }`}
            >
              {state === 'done' ? <Icon name="check" size={13} strokeWidth={2.4} /> : index + 1}
            </span>
            <span className="flex min-w-0 flex-col text-left">
              <span className={state === 'todo' ? 'text-t2' : 'font-medium text-t1'}>
                {step.label}
                {state === 'done' && <span className="sr-only"> (terminée)</span>}
              </span>
              {step.description && <span className="text-xs text-t3">{step.description}</span>}
            </span>
          </>
        )
        const rowClass = `flex w-full items-center gap-2.5 rounded-control px-2 py-1.5 text-sm ${state === 'current' ? 'bg-(--step-cur)' : ''}`
        return (
          <li key={step.label} aria-current={state === 'current' ? 'step' : undefined}>
            {onSelect && state === 'done' ? (
              <button
                type="button"
                className={`${rowClass} hover:bg-hover`}
                onClick={() => {
                  onSelect(index)
                }}
              >
                {body}
              </button>
            ) : (
              <div className={rowClass}>{body}</div>
            )}
          </li>
        )
      })}
    </ol>
  )
}
