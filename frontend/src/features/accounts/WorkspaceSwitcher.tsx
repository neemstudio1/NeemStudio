import { useState, type SyntheticEvent } from 'react'

import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { Menu } from '@/components/ui/Menu'
import { Modal } from '@/components/ui/Modal'
import { Notice } from '@/components/ui/Notice'
import { Select } from '@/components/ui/Select'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

import { useCreateWorkspace, type WorkspaceSummary } from './api'
import { roleLabel } from './roles'
import { WorkspaceDot } from './WorkspaceDot'

interface WorkspaceSwitcherProps {
  workspaces: WorkspaceSummary[]
  active: WorkspaceSummary
}

export function WorkspaceSwitcher({ workspaces, active }: WorkspaceSwitcherProps) {
  const setWorkspaceId = useActiveWorkspaceStore((state) => state.setWorkspaceId)
  const [creating, setCreating] = useState(false)

  return (
    <>
      <Menu
        label={`Espace actif : ${active.name}. Changer d’espace`}
        trigger={
          <span className="flex h-9 items-center gap-2 rounded-full border border-line bg-panel px-2 pr-3 text-sm font-medium hover:bg-panel-2">
            <WorkspaceDot id={active.id} name={active.name} />
            <span className="max-w-32 truncate sm:max-w-48">{active.name}</span>
            <svg viewBox="0 0 24 24" className="size-4 text-ink-3" aria-hidden="true">
              <path d="m6 9 6 6 6-6" fill="none" stroke="currentColor" strokeWidth="2" />
            </svg>
          </span>
        }
      >
        {(close) => (
          <>
            <ul className="max-h-72 overflow-y-auto">
              {workspaces.map((workspace) => (
                <li key={workspace.id}>
                  <button
                    type="button"
                    aria-current={workspace.id === active.id ? 'true' : undefined}
                    onClick={() => {
                      setWorkspaceId(workspace.id)
                      close()
                    }}
                    className="flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left hover:bg-panel-2 aria-[current]:bg-panel-3"
                  >
                    <WorkspaceDot id={workspace.id} name={workspace.name} />
                    <span className="min-w-0">
                      <span className="block truncate text-sm font-medium">{workspace.name}</span>
                      <span className="block text-xs text-ink-2">{roleLabel(workspace.role)}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            <Button
              variant="ghost"
              className="mt-1 w-full justify-start rounded-xl px-3"
              onClick={() => {
                close()
                setCreating(true)
              }}
            >
              + Créer un espace
            </Button>
          </>
        )}
      </Menu>
      {creating && (
        <CreateWorkspaceModal
          onClose={() => {
            setCreating(false)
          }}
        />
      )}
    </>
  )
}

function CreateWorkspaceModal({ onClose }: { onClose: () => void }) {
  const create = useCreateWorkspace()
  const [name, setName] = useState('')
  const [kind, setKind] = useState<'brand' | 'agency'>('brand')

  function submit(event: SyntheticEvent) {
    event.preventDefault()
    create.mutate({ name, kind }, { onSuccess: onClose })
  }

  return (
    <Modal title="Créer un espace" onClose={onClose}>
      <form onSubmit={submit} className="flex flex-col gap-4">
        {create.error && <Notice tone="error">{create.error.message}</Notice>}
        <Field
          label="Nom de l’espace"
          placeholder="Lumi Skin"
          value={name}
          maxLength={120}
          required
          autoFocus
          onChange={(event) => {
            setName(event.target.value)
          }}
        />
        <label className="flex flex-col gap-1.5 text-sm font-medium text-ink-2">
          Type
          <Select
            value={kind}
            options={[
              { value: 'brand', label: 'Marque' },
              { value: 'agency', label: 'Agence' },
            ]}
            onChange={(event) => {
              setKind(event.target.value === 'agency' ? 'agency' : 'brand')
            }}
          />
        </label>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Annuler
          </Button>
          <Button type="submit" disabled={create.isPending}>
            Créer
          </Button>
        </div>
      </form>
    </Modal>
  )
}
