import { useState, type SyntheticEvent } from 'react'

import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { Icon } from '@/components/ui/Icon'
import { Dropdown } from '@/components/ui/Dropdown'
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
      <Dropdown
        label={`Espace actif : ${active.name}. Changer d’espace`}
        triggerClassName="flex h-9 min-w-0 items-center gap-2 rounded-control border border-(--card-line) bg-(--ctl) pr-2.5 pl-1.5 text-[13px] font-medium transition-colors hover:bg-(--ctl-h)"
        trigger={
          <>
            <WorkspaceDot id={active.id} name={active.name} />
            <span className="max-w-24 truncate sm:max-w-40">{active.name}</span>
            <Icon name="chev" size={12} className="shrink-0 text-t3" />
          </>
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
                    className="flex w-full items-center gap-3 rounded-control px-2.5 py-2 text-left hover:bg-hover aria-[current]:bg-hover"
                  >
                    <WorkspaceDot id={workspace.id} name={workspace.name} />
                    <span className="min-w-0">
                      <span className="block truncate text-sm font-medium">{workspace.name}</span>
                      <span className="block text-xs text-t2">{roleLabel(workspace.role)}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            <Button
              variant="ghost"
              className="mt-1 w-full justify-start px-2.5"
              size="sm"
              icon="plus"
              onClick={() => {
                close()
                setCreating(true)
              }}
            >
              Créer un espace
            </Button>
          </>
        )}
      </Dropdown>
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
        <label className="flex flex-col gap-1.5 text-sm font-medium text-t2">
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
