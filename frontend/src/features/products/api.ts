import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'

import { useActiveWorkspace, workspaceKey } from '@/features/accounts/api'
import type { Job } from '@/features/jobs/api'
import { apiFetch } from '@/lib/api/client'

export type ItemStatus = 'verified' | 'to_confirm' | 'excluded'
export type FailureReason =
  'invalid_url' | 'timeout' | 'blocked' | 'empty' | 'quota_exceeded' | 'ai_failed'

/** Une information de la fiche : une ligne Promesse, Allégation, Avis… */
export interface Item {
  id: string
  text: string
  status: ItemStatus
  reason: string | null
  source: 'analysis' | 'user'
}

export const LISTS = [
  'promise',
  'ingredients',
  'benefits',
  'claims',
  'objections',
  'reviews',
] as const
export type ListName = (typeof LISTS)[number]

export interface Photo {
  media_id: string
  /** 0 : photo principale. */
  position: number
  url: string | null
  thumbnail_url: string | null
}

export interface Product extends Record<ListName, Item[]> {
  id: string
  name: string
  brand_name: string | null
  description: string | null
  category: string | null
  audience: string | null
  /** Dans l'unité de la devise : 3995 = 39,95 USD ; 25000 = 25 000 XOF. */
  price_amount: number | null
  price_currency: string | null
  price_status: 'to_confirm' | 'confirmed'
  photos: Photo[]
  found_images: string[]
  source_url: string | null
  extraction_method: 'shopify' | 'firecrawl' | 'manual'
  failure_reason: FailureReason | null
  failure_message: string | null
  fetched_at: string | null
  analysis_job: Job | null
  created_at: string
  updated_at: string
}

export interface ProductSummary {
  id: string
  name: string
  brand_name: string | null
  photo_url: string | null
  updated_at: string
}

export interface ProductChanges {
  name?: string
  brand_name?: string | null
  price_amount?: number | null
  price_currency?: string | null
  price_status?: 'to_confirm' | 'confirmed'
  /** Une liste envoyée remplace la liste entière : id pour une ligne existante. */
  lists?: Partial<Record<ListName, { id?: string; text: string }[]>>
}

export const MAX_PHOTOS = 4

function useWorkspaceId() {
  return useActiveWorkspace()?.id ?? ''
}

const productsKey = (workspaceId: string) => workspaceKey(workspaceId, 'products')
const productKey = (workspaceId: string, id: string) => [...productsKey(workspaceId), id] as const

/** Après une analyse, relit les produits affichés. */
export function refreshProducts(queryClient: QueryClient, workspaceId: string) {
  return queryClient.invalidateQueries({ queryKey: productsKey(workspaceId) })
}

export function useProduct(id: string | null) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: productKey(workspaceId, id ?? ''),
    queryFn: () => apiFetch<Product>(`/products/${id ?? ''}`),
    enabled: id !== null && id !== '' && workspaceId !== '',
  })
}

export function useProducts(q: string, enabled = true) {
  const workspaceId = useWorkspaceId()
  return useQuery({
    queryKey: [...productsKey(workspaceId), 'list', q],
    queryFn: () =>
      apiFetch<ProductSummary[]>(q ? `/products?q=${encodeURIComponent(q)}` : '/products'),
    enabled: enabled && workspaceId !== '',
  })
}

/** Toute action sur un produit renvoie la fiche à jour, qui remplace celle en mémoire. */
function useProductMutation<T>(id: string, request: (input: T) => Promise<Product>) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: request,
    onSuccess: (product) => {
      queryClient.setQueryData(productKey(workspaceId, id), product)
    },
    onError: () => queryClient.invalidateQueries({ queryKey: productKey(workspaceId, id) }),
  })
}

export function useUpdateProduct(id: string) {
  return useProductMutation(id, (json: ProductChanges) =>
    apiFetch<Product>(`/products/${id}`, { method: 'PATCH', json }),
  )
}

export function useSetPhotos(id: string) {
  return useProductMutation(id, (mediaIds: string[]) =>
    apiFetch<Product>(`/products/${id}/photos`, { method: 'PUT', json: { media_ids: mediaIds } }),
  )
}

export function useImportPhotos(id: string) {
  return useProductMutation(id, (urls: string[]) =>
    apiFetch<Product>(`/products/${id}/photos/import`, { method: 'POST', json: { urls } }),
  )
}

export function useDecide(id: string) {
  return useProductMutation(
    id,
    ({ itemId, action }: { itemId: string; action: 'confirm' | 'exclude' }) =>
      apiFetch<Product>(`/products/${id}/claims/${itemId}/${action}`, { method: 'POST' }),
  )
}

export interface AnalyzeRequest {
  url: string
  /** Relit la page même si elle a été lue récemment. */
  force?: boolean
  model_id?: string | undefined
  /** Projet dont l'étape Produit retient le modèle choisi. */
  project_id: string
}

export function startAnalysis(id: string, request: AnalyzeRequest) {
  return apiFetch<Job>(`/products/${id}/analyze`, { method: 'POST', json: request })
}

export function useAnalyze(id: string) {
  const queryClient = useQueryClient()
  const workspaceId = useWorkspaceId()
  return useMutation({
    mutationFn: (request: AnalyzeRequest) => startAnalysis(id, request),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: productKey(workspaceId, id) }),
  })
}

export function createProduct() {
  return apiFetch<Product>('/products', { method: 'POST', json: {} })
}

// ── Prix ────────────────────────────────────────────────────────────────────

export const CURRENCIES = ['XOF', 'XAF', 'NGN', 'GHS', 'MAD', 'EUR', 'USD'] as const
const NO_CENTS = new Set(['XOF', 'XAF', 'GNF', 'RWF', 'UGX', 'JPY', 'KRW', 'VND'])

export function minorDigits(currency: string): number {
  return NO_CENTS.has(currency) ? 0 : 2
}

/** 3995 USD → « 39,95 » ; 25000 XOF → « 25 000 ». */
export function formatPrice(amount: number, currency: string): string {
  const digits = minorDigits(currency)
  return (amount / 10 ** digits).toLocaleString('fr-FR', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
}

/** « 39,95 » USD → 3995. null si illisible. */
export function parsePrice(text: string, currency: string): number | null {
  const value = Number(text.replace(/[\s\u202f\u00a0]/g, '').replace(',', '.'))
  if (!Number.isFinite(value) || value < 0 || text.trim() === '') return null
  return Math.round(value * 10 ** minorDigits(currency))
}
