import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'

import { useActiveWorkspace, workspaceKey } from '@/features/accounts/api'
import { isActive, storeJob, type Job } from '@/features/jobs/api'
import type { TalentSummary } from '@/features/talents/api'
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

export type RefBlock = 'character' | 'product' | 'scale' | 'set'

/** Une fiche de référence : une image 16:9, montrée en grand. */
export interface RefSheet {
  media_id: string
  url: string | null
  approved: boolean
}

export interface CharacterRef {
  position: number
  role_key: string
  role_label: string
  talent: TalentSummary
  /** Tenue portée sur la fiche ; null : inconnue. */
  outfit: string | null
  /** Tenue conseillée d'après le décor et le produit ; null : pas encore demandée. */
  suggested_outfit: string | null
  seed: number
  sheet: RefSheet | null
  /** Fiche propre à ce projet (autre tenue) ; celle du talent n'est jamais modifiée. */
  is_custom: boolean
}

export interface ProductRef {
  id: string
  name: string
  photos: string[]
  sheet: RefSheet | null
}

export interface ScaleRef {
  sheet: RefSheet | null
  /** Ce qui manque pour créer la fiche ; null : on peut la créer. */
  blocker: string | null
  /** La taille du produit a changé depuis cette fiche. */
  outdated: boolean
  /** Phrase de taille, reprise mot pour mot dans les plans. */
  sentence: string | null
}

export interface SetRef {
  position: number
  label: string
  sheet: RefSheet | null
  /** Lieux proposés par l'IA ; chosen : celui de la dernière fiche lancée. */
  places: { title: string; description: string }[]
  chosen: number | null
}

export interface RefBlockState {
  block: RefBlock
  label: string
  required: boolean
  approved: boolean
  can_approve: boolean
}

export type RefJobKind =
  'refs.character' | 'refs.product' | 'refs.scale' | 'refs.set' | 'refs.places' | 'refs.outfits'

/** Dernière génération d'une cible ; position : rang du rôle ou du décor. */
export interface RefJob {
  kind: RefJobKind
  position: number | null
  job: Job
}

/** Une génération de cette fiche est en cours. */
export const busy = (job: Job | null) => job !== null && isActive(job)

export interface RefsStep {
  blocks: RefBlockState[]
  characters: CharacterRef[]
  product: ProductRef | null
  scale: ScaleRef
  sets: SetRef[]
  jobs: RefJob[]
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
      // Une fiche changée peut rendre les plans à refaire.
      void queryClient.invalidateQueries({ queryKey: workspaceKey(workspaceId, 'storyboard') })
    },
  })
}

/** « Tenue d'origine » : le projet reprend la fiche du talent. */
export function useResetCharacter(projectId: string) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: (roleKey: string) =>
      apiFetch<RefsStep>(`/projects/${projectId}/refs/character/${roleKey}/sheet`, {
        method: 'DELETE',
      }),
    onSuccess: (step) => {
      queryClient.setQueryData(refsKey(workspaceId, projectId), step)
    },
  })
}

/** Ce que l'on peut générer à l'étape Références. */
export type RefTarget =
  | { kind: 'refs.character'; roleKey: string; outfit?: string }
  | { kind: 'refs.product' }
  | { kind: 'refs.scale' }
  | { kind: 'refs.set'; position: number; place: number }
  | { kind: 'refs.places' }
  | { kind: 'refs.outfits' }

function request(target: RefTarget): { path: string; json: Record<string, unknown> } {
  switch (target.kind) {
    case 'refs.character':
      return {
        path: `character/${target.roleKey}/generate`,
        json: target.outfit ? { outfit: target.outfit } : {},
      }
    case 'refs.product':
      return { path: 'product/generate', json: {} }
    case 'refs.scale':
      return { path: 'scale/generate', json: {} }
    case 'refs.set':
      return { path: `sets/${String(target.position)}/generate`, json: { place: target.place } }
    case 'refs.places':
      return { path: 'places', json: {} }
    case 'refs.outfits':
      return { path: 'outfits', json: {} }
  }
}

export function useGenerateRef(projectId: string) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: ({ target, modelId }: { target: RefTarget; modelId?: string | undefined }) => {
      const { path, json } = request(target)
      return apiFetch<Job>(`/projects/${projectId}/refs/${path}`, {
        method: 'POST',
        json: modelId ? { ...json, model_id: modelId } : json,
      })
    },
    onSuccess: (job) => {
      storeJob(queryClient, job)
      return queryClient.invalidateQueries({ queryKey: refsKey(workspaceId, projectId) })
    },
  })
}
