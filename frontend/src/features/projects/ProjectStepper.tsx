import { Link } from 'react-router-dom'

import { Icon } from '@/components/ui/Icon'
import type { ProjectStep } from '@/features/catalog/api'

import type { Project } from './api'
import { projectUrl } from './steps'

/** Étapes du projet : colonne à gauche, rangée de pastilles sur mobile. */
export function ProjectStepper({ project, active }: { project: Project; active: ProjectStep }) {
  return (
    <nav aria-label="Étapes du projet">
      <ol className="flex gap-1 max-lg:overflow-x-auto max-lg:pb-1 lg:flex-col">
        {project.steps.map((step, index) => {
          const done = step.status === 'done'
          const current = step.key === active
          const body = (
            <>
              <span
                aria-hidden="true"
                className={`grid size-6 shrink-0 place-items-center rounded-full text-xs font-semibold ${
                  current
                    ? 'bg-(--step-on) text-(--step-on-ink)'
                    : done
                      ? 'bg-s4 text-t1'
                      : 'border border-(--step-todo-line) bg-(--step-todo) text-(--step-todo-ink)'
                }`}
              >
                {done ? <Icon name="check" size={13} strokeWidth={2.4} /> : index + 1}
              </span>
              <span
                className={`flex min-w-0 flex-col text-left ${current ? '' : 'max-lg:sr-only'}`}
              >
                <span className={current || done ? 'font-medium text-t1' : 'text-t2'}>
                  {step.label}
                  {done && <span className="sr-only"> (validée)</span>}
                  {!step.is_open && <span className="sr-only"> (verrouillée)</span>}
                </span>
                <span className="text-xs text-t3 max-lg:hidden">{step.description}</span>
              </span>
              {!step.is_open && (
                <Icon name="lock" size={13} className="ml-auto shrink-0 text-t3 max-lg:hidden" />
              )}
            </>
          )
          const row = `relative flex items-center gap-2.5 rounded-control px-2 py-1.5 text-sm whitespace-nowrap lg:whitespace-normal ${current ? 'bg-(--step-cur)' : ''}`
          return (
            <li key={step.key} className="shrink-0">
              {step.is_open ? (
                <Link
                  to={projectUrl(project.id, step.key)}
                  aria-current={current ? 'step' : undefined}
                  className={`${row} hover:bg-hover`}
                >
                  {body}
                </Link>
              ) : (
                <span className={`${row} opacity-60`}>{body}</span>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
