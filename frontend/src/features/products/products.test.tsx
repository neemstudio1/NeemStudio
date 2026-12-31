import type { Session } from '@supabase/supabase-js'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { routes } from '@/app/routes'
import { Toaster } from '@/components/ui/Toast'
import { AuthContext } from '@/features/auth/useAuth'
import { catalogReply } from '@/features/catalog/fixtures'
import { FakeProjects, makeProject, PROJECT_ID } from '@/features/projects/fixtures'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

import { formatPrice, parsePrice, type Item, type Product } from './api'

const WORKSPACE = '11111111-0000-4000-8000-000000000000'
const PRODUCT_ID = '22222222-0000-4000-8000-000000000000'
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

const item = (id: string, text: string, status: Item['status'], reason: string | null = null) =>
  ({ id, text, status, reason, source: 'analysis' }) as Item

function makeProduct(changes: Partial<Product> = {}): Product {
  return {
    id: PRODUCT_ID,
    name: 'Anti-Snore Pro',
    brand_name: 'Honex',
    description: null,
    category: null,
    audience: 'Couples',
    price_amount: 3995,
    price_currency: 'USD',
    price_status: 'to_confirm',
    promise: [item('p1', 'Des nuits calmes', 'verified')],
    ingredients: [],
    benefits: [],
    claims: [item('c1', 'Arrête le ronflement dès la première nuit', 'excluded', 'Garanti')],
    objections: [],
    reviews: [item('r1', 'Les clients dorment mieux.', 'verified')],
    photos: [],
    found_images: [],
    source_url: 'https://honex.test/products/anti-snore',
    extraction_method: 'shopify',
    failure_reason: null,
    failure_message: null,
    fetched_at: '2026-12-22T10:00:00Z',
    analysis_job: null,
    created_at: '2026-12-22T10:00:00Z',
    updated_at: '2026-12-22T10:00:00Z',
    ...changes,
  }
}

let projects: FakeProjects
let product: Product | null
let calls: { method: string; path: string; body: unknown }[]

function renderAt(path: string) {
  const session = { access_token: 'jeton', user: { id: 'u1', email: 'a@b.c' } } as Session
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <AuthContext.Provider value={{ session, signOut: () => Promise.resolve() }}>
        <RouterProvider router={createMemoryRouter(routes, { initialEntries: [path] })} />
        <Toaster />
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
}

function productReply(path: string, init: RequestInit = {}): Response | undefined {
  if (!path.startsWith('/api/products')) return undefined
  const method = init.method ?? 'GET'
  const body: unknown = typeof init.body === 'string' ? JSON.parse(init.body) : undefined
  calls.push({ method, path, body })
  if (path === '/api/products' && method === 'POST') {
    product = makeProduct({ name: '', brand_name: null, promise: [], claims: [], reviews: [] })
    return json(product, 201)
  }
  if (path.startsWith('/api/products?') || path === '/api/products') {
    return json([{ id: PRODUCT_ID, name: 'Anti-Snore Pro', brand_name: 'Honex', photo_url: null }])
  }
  if (!product) return json({ error: { code: 'product_not_found', message: 'Introuvable' } }, 404)
  if (path.endsWith('/analyze')) {
    return json({ id: 'job-1', status: 'pending', kind: 'product.analyze' }, 202)
  }
  if (path.endsWith('/confirm') && path.includes('/claims/')) {
    product = { ...product, claims: product.claims.map((c) => ({ ...c, status: 'verified' })) }
  } else if (method === 'PATCH') {
    product = { ...product, ...(body as Partial<Product>), updated_at: new Date().toISOString() }
  }
  return json(product)
}

beforeEach(() => {
  projects = new FakeProjects([makeProject(0, { product_id: PRODUCT_ID })])
  product = makeProduct()
  calls = []
  useActiveWorkspaceStore.setState({ workspaceId: WORKSPACE })
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  window.scrollTo = () => undefined
  vi.stubGlobal('fetch', (path: string, init?: RequestInit) => {
    const me = {
      id: 'u1',
      email: 'a@b.c',
      display_name: 'Aïcha',
      avatar_url: null,
      is_platform_admin: false,
      workspaces: [{ id: WORKSPACE, name: 'Lumi Skin', kind: 'brand', role: 'creative' }],
    }
    const reply =
      catalogReply(path) ??
      productReply(path, init) ??
      projects.reply(path, init) ??
      (path === '/api/me' ? json(me) : json([]))
    return Promise.resolve(reply)
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

const STEP = `/projets/${PROJECT_ID}/produit`

describe('étape Produit', () => {
  it('affiche la fiche : statuts, allégation exclue, prix à confirmer', async () => {
    renderAt(STEP)
    expect(await screen.findByDisplayValue('Anti-Snore Pro')).toBeVisible()
    const claim = screen.getByText('Arrête le ronflement dès la première nuit')
    expect(claim).toHaveClass('line-through')
    expect(within(claim.closest('li') as HTMLElement).getByText('Exclu')).toBeVisible()
    expect(screen.getByText('Une allégation exclue n’est jamais utilisée dans les scripts.'))
    expect(screen.getByDisplayValue('39,95')).toBeVisible()
    expect(screen.getByText('À confirmer')).toBeVisible()

    await userEvent.click(screen.getByRole('button', { name: 'Confirmer le prix' }))
    await waitFor(() => {
      expect(calls.at(-1)?.body).toEqual({ price_status: 'confirmed' })
    })
  })

  it('« Confirmer » une allégation vise son identifiant', async () => {
    renderAt(STEP)
    const claim = await screen.findByText('Arrête le ronflement dès la première nuit')
    await userEvent.click(within(claim.closest('li') as HTMLElement).getByText('Confirmer'))
    await waitFor(() => {
      expect(calls.at(-1)?.path).toBe(`/api/products/${PRODUCT_ID}/claims/c1/confirm`)
    })
  })

  it('sans produit : coller un lien crée la fiche, la rattache et lance l’analyse', async () => {
    projects = new FakeProjects([makeProject()])
    product = null
    renderAt(STEP)
    const link = await screen.findByLabelText(/Lien du produit/)
    await userEvent.type(link, 'https://honex.test/products/anti-snore')
    // Le prix du bouton suit le modèle choisi, et ce modèle est envoyé.
    expect(await screen.findByRole('button', { name: 'Analyser le lien · 1 crédit' })).toBeEnabled()
    await userEvent.selectOptions(
      screen.getByRole('combobox', { name: 'Modèle d’IA' }),
      'Gemini Fin · Top · 4 crédits',
    )
    await userEvent.click(screen.getByRole('button', { name: 'Analyser le lien · 4 crédits' }))
    await waitFor(() => {
      expect(calls.some(({ path }) => path.endsWith('/analyze'))).toBe(true)
    })
    expect(calls.find(({ path }) => path.endsWith('/analyze'))?.body).toEqual({
      url: 'https://honex.test/products/anti-snore',
      model_id: 'llm-fin',
      project_id: PROJECT_ID,
    })
    const patch = projects.calls.find(({ method }) => method === 'PATCH')
    expect(patch?.body).toEqual({ product_id: PRODUCT_ID })
  })

  it('un échec d’analyse affiche le message et laisse la fiche à remplir', async () => {
    product = makeProduct({
      name: '',
      failure_reason: 'blocked',
      failure_message: 'Ce site refuse la lecture automatique. Remplissez la fiche à la main.',
    })
    renderAt(STEP)
    expect(await screen.findByText(/refuse la lecture automatique/)).toBeVisible()
    const name = screen.getByRole('textbox', { name: 'Nom' })
    await userEvent.type(name, 'Crème Karité')
    await userEvent.tab()
    await waitFor(() => {
      expect(calls.find(({ method }) => method === 'PATCH')?.body).toEqual({
        name: 'Crème Karité',
      })
    })
  })

  it('la liste « À faire » demande une photo, un nom et une durée', async () => {
    renderAt(STEP)
    const todo = await screen.findByRole('list', { name: 'À faire' })
    expect(within(todo).getByText('Photo du produit')).toBeVisible()
    expect(within(todo).queryByText(/Photo du produit : fait/)).not.toBeInTheDocument()
    expect(within(todo).getByText('Nom', { exact: false })).toBeVisible()
  })

  it('une seule photo : une image trouvée la remplace, la corbeille la retire', async () => {
    product = makeProduct({
      photos: [{ media_id: 'm1', position: 0, url: 'https://x/1.png', thumbnail_url: null }],
      found_images: ['https://site/1.png', 'https://site/2.png'],
    })
    renderAt(STEP)
    expect(await screen.findByRole('img', { name: 'Produit' })).toBeVisible()
    expect(screen.getByText('Remplacer la photo')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Utiliser l’image 2' }))
    await waitFor(() => {
      expect(calls.find(({ path }) => path.endsWith('/photos/import'))?.body).toEqual({
        urls: ['https://site/2.png'],
      })
    })
    await userEvent.click(screen.getByRole('button', { name: 'Retirer la photo' }))
    await waitFor(() => {
      expect(calls.find(({ method }) => method === 'PUT')?.body).toEqual({ media_ids: [] })
    })
  })

  it('le marché se choisit parmi tous les pays du monde, avec une recherche', async () => {
    renderAt(STEP)
    const market = await screen.findByRole('button', { name: 'Marché À choisir' })
    await userEvent.click(market)
    const list = screen.getByRole('listbox', { name: 'Marché' })
    expect(within(list).getAllByRole('option').length).toBeGreaterThan(195)
    expect(within(list).getAllByRole('option')[0]).toHaveTextContent('Côte d’Ivoire')

    const search = screen.getByRole('combobox', { name: 'Chercher un pays' })
    await userEvent.type(search, 'zzz')
    expect(screen.getByText('Aucun résultat pour « zzz ».')).toBeVisible()
    await userEvent.clear(search)
    await userEvent.type(search, 'bresil{Enter}')
    await waitFor(() => {
      expect(projects.calls.at(-1)?.body).toEqual({ market: 'Brésil' })
    })
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    expect(market).toHaveFocus()
  })

  it('« Choisir un produit existant » rattache le produit au projet', async () => {
    projects = new FakeProjects([makeProject()])
    renderAt(STEP)
    await userEvent.click(
      await screen.findByRole('button', { name: 'Choisir un produit existant' }),
    )
    const dialog = await screen.findByRole('dialog', { name: 'Choisir un produit existant' })
    await userEvent.click(await within(dialog).findByText('Anti-Snore Pro'))
    await waitFor(() => {
      expect(projects.calls.find(({ method }) => method === 'PATCH')?.body).toEqual({
        product_id: PRODUCT_ID,
      })
    })
  })
})

describe('prix', () => {
  it('s’écrit et se lit dans l’unité de la devise', () => {
    expect(formatPrice(3995, 'USD')).toBe('39,95')
    expect(formatPrice(25000, 'XOF')).toBe('25\u202f000')
    expect(parsePrice('39,95', 'USD')).toBe(3995)
    expect(parsePrice('25 000', 'XOF')).toBe(25000)
    expect(parsePrice('abc', 'EUR')).toBeNull()
  })
})
