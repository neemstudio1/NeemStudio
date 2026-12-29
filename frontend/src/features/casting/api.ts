import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'

import { useActiveWorkspace, workspaceKey } from '@/features/accounts/api'
import { storeJob, type Job } from '@/features/jobs/api'
import type { SheetImage, TalentSummary } from '@/features/talents/api'
import type { Voice } from '@/features/voices/api'
import { apiFetch } from '@/lib/api/client'

// ── Casting ──────────────────────────────────────────────────────────────────

/** Un rôle du Studio, le talent qui le joue et sa voix : les deux se choisissent à part. */
export interface CastRole {
  key: string
  label: string
  description: string
  /** Faux : une voix seule (voix off, conversation), sans personnage à choisir. */
  has_character: boolean
  talent: TalentSummary | null
  /** Le rôle parle dans le script : sa voix est obligatoire. */
  speaks: boolean
  voice: Voice | null
  /** Talent proposé par le Studio pour ce rôle. */
  suggested_talent_id: string | null
}

export interface CastStep {
  roles: CastRole[]
}

// ── Références ───────────────────────────────────────────────────────────────

export type RefBlock = 'character' | 'product' | 'set'
export type RefKind = 'product' | 'talent_product' | 'set'

export interface RefImage {
  /** null : photo de la fiche produit, pas encore reprise comme référence. */
  id: string | null
  kind: RefKind
  label: string
  position: number
  media_id: string
  url: string | null
}

export interface CharacterRef {
  role_key: string
  role_label: string
  talent: TalentSummary
  seed: number
  /** Fiche complète (une image) ; les vues séparées sont celles des talents NEEM. */
  sheet_url: string | null
  views: SheetImage[]
  expressions: SheetImage[]
}

export interface SetRef {
  position: number
  label: string
  image: RefImage | null
  /** Visuel du catalogue, montré tant qu'aucune image n'est générée. */
  placeholder_url: string | null
}

export interface RefBlockState {
  block: RefBlock
  label: string
  required: boolean
  approved: boolean
  can_approve: boolean
}

export type RefJobKind = 'refs.packshot' | 'refs.talent_product' | 'refs.set'

/** Dernière génération d'une cible ; position : la place du décor (refs.set). */
export interface RefJob {
  kind: RefJobKind
  position: number | null
  job: Job
}

export interface RefsStep {
  blocks: RefBlockState[]
  characters: CharacterRef[]
  talent_product: RefImage[]
  product: RefImage[]
  sets: SetRef[]
  jobs: RefJob[]
  /** Prix de chaque génération, en crédits (texte). */
  costs: Record<RefJobKind, number>
}

function useWorkspaceId() {
  return useActiveWorkspace()?.id ?? ''
}

const castingKey = (workspaceId: string) => workspaceKey(workspaceId, 'casting')
const castKey = (workspaceId: string, projectId: string) => [
  ...castingKey(workspaceId),
  projectId,
  'cast',
]
const refsKey = (workspaceId: string, projectId: string) => [
  ...castingKey(workspaceId),
  projectId,
  'refs',
]

/** Une génération d'image de l'étape Références est finie : l'écran se relit. */
export function refreshCasting(queryClient: QueryClient, workspaceId: string) {
  return queryClient.invalidateQueries({ queryKey: castingKey(workspaceId) })
}

export function useCast(projectId: string, enabled = true) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: castKey(workspaceId, projectId),
    queryFn: () => apiFetch<CastStep>(`/projects/${projectId}/cast`),
    enabled: enabled && workspaceId !== '',
  })
}

/** Attribue (ou retire, avec null) le talent d'un rôle. */
export function useSetCast(projectId: string) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: (roles: Record<string, string | null>) =>
      apiFetch<CastStep>(`/projects/${projectId}/cast`, { method: 'PUT', json: { roles } }),
    onSuccess: (step) => {
      queryClient.setQueryData(castKey(workspaceId, projectId), step)
      void queryClient.invalidateQueries({ queryKey: refsKey(workspaceId, projectId) })
    },
  })
}

/** Choisit (ou retire, avec null) la voix d'un rôle ; possible avant l'ouverture du Casting. */
export function useSetVoices(projectId: string) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: (roles: Record<string, string | null>) =>
      apiFetch<CastStep>(`/projects/${projectId}/cast/voices`, { method: 'PUT', json: { roles } }),
    onSuccess: (step) => {
      queryClient.setQueryData(castKey(workspaceId, projectId), step)
    },
  })
}

export function useRefs(projectId: string, enabled = true) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: refsKey(workspaceId, projectId),
    queryFn: () => apiFetch<RefsStep>(`/projects/${projectId}/refs`),
    enabled: enabled && workspaceId !== '',
  })
}

/** Approuver (ou retirer l'approbation d')un bloc. */
export function useApproveBlock(projectId: string) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: ({ block, approved }: { block: RefBlock; approved: boolean }) =>
      apiFetch<RefsStep>(`/projects/${projectId}/refs/${block}/approve`, {
        method: approved ? 'POST' : 'DELETE',
      }),
    onSuccess: (step) => {
      queryClient.setQueryData(refsKey(workspaceId, projectId), step)
    },
  })
}

/** Ce que l'on peut générer à l'étape Références. */
export type RefTarget =
  | { kind: 'refs.packshot' }
  | { kind: 'refs.talent_product' }
  | { kind: 'refs.set'; position: number }

function targetPath(target: RefTarget): string {
  if (target.kind === 'refs.packshot') return 'refs/product/packshot'
  if (target.kind === 'refs.talent_product') return 'refs/character/talent-product'
  return `refs/sets/${String(target.position)}/generate`
}

export function useGenerateRef(projectId: string) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: (target: RefTarget) =>
      apiFetch<Job>(`/projects/${projectId}/${targetPath(target)}`, { method: 'POST' }),
    onSuccess: (job) => {
      storeJob(queryClient, job)
      void queryClient.invalidateQueries({ queryKey: refsKey(workspaceId, projectId) })
    },
  })
}
