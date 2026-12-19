import { useState } from 'react'

import { Avatar } from '@/components/ui/Avatar'
import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'
import { Notice } from '@/components/ui/Notice'
import { Select } from '@/components/ui/Select'

import {
  useActiveWorkspace,
  useChangeRole,
  useMe,
  useMembers,
  useRemoveMember,
  type Member,
  type WorkspaceSummary,
} from './api'
import { DeleteWorkspace } from './DeleteWorkspace'
import { InviteModal } from './InviteModal'
import { PendingInvitations } from './PendingInvitations'
import { canManageTeam, isRole, OWNER, roleLabel, ROLES } from './roles'

export function TeamPage() {
  const workspace = useActiveWorkspace()
  // key : changer d'espace repart d'une page neuve (messages, fenêtres ouvertes).
  return workspace && <Team key={workspace.id} workspace={workspace} />
}

function Team({ workspace }: { workspace: WorkspaceSummary }) {
  const { data: me } = useMe()
  const members = useMembers(workspace.id)
  const changeRole = useChangeRole(workspace.id)
  const [inviting, setInviting] = useState(false)
  const [removing, setRemoving] = useState<Member | null>(null)
  const canManage = canManageTeam(workspace.role)
  const error = members.error ?? changeRole.error

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-sm text-t2">Paramètres › {workspace.name}</p>
          <h1 className="text-3xl font-semibold tracking-tight">Équipe et rôles</h1>
        </div>
        {canManage && (
          <Button
            onClick={() => {
              setInviting(true)
            }}
          >
            Inviter
          </Button>
        )}
      </header>

      {error && <Notice tone="error">{error.message}</Notice>}

      <section aria-labelledby="members-title" className="flex flex-col gap-3">
        <h2 id="members-title" className="text-sm font-medium text-t2">
          Membres
        </h2>
        {members.isPending && <p className="text-sm text-t2">Chargement…</p>}
        <ul className="divide-y divide-hair rounded-card border border-(--card-line) bg-panel">
          {members.data?.map((member) => {
            const name = member.display_name ?? member.email
            const isMe = member.user_id === me?.id
            return (
              <li key={member.user_id} className="flex flex-wrap items-center gap-3 p-4">
                <Avatar name={name} url={member.avatar_url} />
                <div className="min-w-40 flex-1">
                  <p className="truncate font-medium">
                    {name}
                    {isMe && <span className="font-normal text-t2"> (vous)</span>}
                  </p>
                  <p className="truncate text-sm text-t2">{member.email}</p>
                </div>
                {canManage && member.role !== 'owner' ? (
                  <>
                    <Select
                      aria-label={`Rôle de ${name}`}
                      value={member.role}
                      options={ROLES}
                      disabled={changeRole.isPending}
                      onChange={({ target }) => {
                        if (isRole(target.value))
                          changeRole.mutate({ userId: member.user_id, role: target.value })
                      }}
                    />
                    <Button
                      variant="danger"
                      className="px-3"
                      aria-label={isMe ? 'Quitter l’espace' : `Retirer ${name}`}
                      onClick={() => {
                        setRemoving(member)
                      }}
                    >
                      {isMe ? 'Quitter' : 'Retirer'}
                    </Button>
                  </>
                ) : (
                  <span className="text-sm text-t2">{roleLabel(member.role)}</span>
                )}
              </li>
            )
          })}
        </ul>
      </section>

      {canManage && <PendingInvitations workspaceId={workspace.id} />}

      <section aria-labelledby="roles-title" className="flex flex-col gap-3">
        <h2 id="roles-title" className="text-sm font-medium text-t2">
          Ce que chaque rôle peut faire
        </h2>
        <dl className="grid gap-x-8 gap-y-3 text-sm sm:grid-cols-2">
          {[OWNER, ...ROLES].map((role) => (
            <div key={role.label}>
              <dt className="font-medium">{role.label}</dt>
              <dd className="text-t2">{role.description}</dd>
            </div>
          ))}
        </dl>
      </section>

      {/* L’espace personnel ne se supprime qu’avec le compte (Paramètres). */}
      {workspace.role === 'owner' && workspace.kind !== 'personal' && (
        <DeleteWorkspace workspace={workspace} />
      )}

      {inviting && (
        <InviteModal
          workspace={workspace}
          onClose={() => {
            setInviting(false)
          }}
        />
      )}
      {removing && (
        <RemoveMemberModal
          workspace={workspace}
          member={removing}
          isMe={removing.user_id === me?.id}
          onClose={() => {
            setRemoving(null)
          }}
        />
      )}
    </div>
  )
}

interface RemoveMemberModalProps {
  workspace: WorkspaceSummary
  member: Member
  isMe: boolean
  onClose: () => void
}

function RemoveMemberModal({ workspace, member, isMe, onClose }: RemoveMemberModalProps) {
  const remove = useRemoveMember(workspace.id)
  const name = member.display_name ?? member.email
  return (
    <Modal title={isMe ? 'Quitter l’espace ?' : `Retirer ${name} ?`} onClose={onClose}>
      <div className="flex flex-col gap-5">
        {remove.error && <Notice tone="error">{remove.error.message}</Notice>}
        <p className="text-sm text-t2">
          {isMe ? 'Vous perdrez' : 'Cette personne perdra'} immédiatement l’accès à «{' '}
          {workspace.name} ». Il faudra une nouvelle invitation pour revenir.
        </p>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Annuler
          </Button>
          <Button
            variant="danger"
            disabled={remove.isPending}
            onClick={() => {
              remove.mutate(member.user_id, { onSuccess: onClose })
            }}
          >
            {isMe ? 'Quitter l’espace' : 'Retirer'}
          </Button>
        </div>
      </div>
    </Modal>
  )
}
