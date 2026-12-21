import { keepPreviousData, useQuery, type QueryClient } from '@tanstack/react-query'

import { workspaceKey } from '@/features/accounts/api'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'
import { ApiError, apiFetch } from '@/lib/api/client'

/** Montants : décimaux envoyés en texte par l'API (« 44.00 »). */
export interface Balance {
  balance: string
  reserved: string
  /** Solde affiché : ce qui peut encore être dépensé. */
  available: string
}

export type EntryType = 'welcome' | 'grant' | 'reserve' | 'capture' | 'release' | 'refund'

export interface LedgerLine {
  id: string
  created_at: string
  entry_type: EntryType
  reason: string
  project_id: string | null
  project_name: string | null
  /** Négatif pour une génération. */
  amount: string
  jobs: number
  jobs_launched: number
}

export interface LedgerPage {
  items: LedgerLine[]
  page: number
  has_more: boolean
}

export interface EstimateItem {
  model_id: string
  duration_s?: number
  count?: number
  chars?: number
  tokens?: number
}

export interface Estimate {
  total: string
  items: { model_id: string; credits: string }[]
}

export interface MissingCredits {
  needed: string
  available: string
  missing: string
}

const creditsKey = (workspaceId: string) => workspaceKey(workspaceId, 'credits')

function useWorkspaceId() {
  return useActiveWorkspaceStore((state) => state.workspaceId) ?? ''
}

/** Solde de l'espace actif, relu à chaque mouvement signalé par le direct. */
export function useBalance() {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: [...creditsKey(workspaceId), 'balance'],
    queryFn: () => apiFetch<Balance>('/credits/balance'),
    enabled: workspaceId !== '',
  })
}

export function useLedger(page: number) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: [...creditsKey(workspaceId), 'ledger', String(page)],
    queryFn: () => apiFetch<LedgerPage>(`/credits/ledger?page=${String(page)}`),
    enabled: workspaceId !== '',
    placeholderData: keepPreviousData,
  })
}

/** Coût d'une liste de générations ; ne réserve rien. */
export function useEstimate(items: EstimateItem[]) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: [...creditsKey(workspaceId), 'estimate', JSON.stringify(items)],
    queryFn: () => apiFetch<Estimate>('/credits/estimate', { method: 'POST', json: { items } }),
    enabled: workspaceId !== '' && items.length > 0,
    staleTime: 5 * 60_000,
    placeholderData: keepPreviousData,
  })
}

export function refreshCredits(queryClient: QueryClient, workspaceId: string) {
  return queryClient.invalidateQueries({ queryKey: creditsKey(workspaceId) })
}

/** Crédits manquants, si l'API a refusé une action faute de solde (402). */
export function missingCredits(error: unknown): MissingCredits | null {
  if (!(error instanceof ApiError) || error.status !== 402) return null
  return (error.details as MissingCredits | undefined) ?? { needed: '', available: '', missing: '' }
}

/** 53,2 · 1 250 : comme à l'écran. */
export function formatCredits(value: string | number): string {
  return Number(value).toLocaleString('fr-FR', { maximumFractionDigits: 2 })
}
