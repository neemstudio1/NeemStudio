import type { Session } from '@supabase/supabase-js'
import { MutationCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { routes } from '@/app/routes'
import { AuthContext } from '@/features/auth/useAuth'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

import type { Balance, LedgerLine } from './api'
import { CostEstimate } from './CostEstimate'
import { handleInsufficientCredits, useInsufficientStore } from './insufficient'

const WORKSPACE = '11111111-0000-4000-8000-000000000000'
const encoder = new TextEncoder()
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

let streams: ReadableStreamDefaultController<Uint8Array>[]
let calls: { method: string; path: string; body: unknown }[]
let balance: Balance
let ledger: LedgerLine[]

function send(type: string, data: unknown = {}) {
  act(() => {
    streams.at(-1)?.enqueue(encoder.encode(`event: ${type}\ndata: ${JSON.stringify(data)}\n\n`))
  })
}

function client() {
  return new QueryClient({
    mutationCache: new MutationCache({ onError: handleInsufficientCredits }),
    defaultOptions: { queries: { retry: false } },
  })
}

function renderAt(path: string) {
  const session = { access_token: 'jeton', user: { id: 'u1', email: 'a@b.c' } } as Session
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <QueryClientProvider client={client()}>
      <AuthContext.Provider value={{ session, signOut: () => Promise.resolve() }}>
        <RouterProvider router={router} />
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
  return router
}

const pill = () => screen.findByRole('link', { name: /^Solde : / })

beforeEach(() => {
  streams = []
  calls = []
  balance = { balance: '50.00', reserved: '6.00', available: '44.00' }
  ledger = [
    {
      id: 'l1',
      created_at: '2026-12-21T10:00:00Z',
      entry_type: 'capture',
      reason: 'Génération — 6 plans vidéo (Sérum Éclat)',
      project_id: 'p1',
      project_name: 'Sérum Éclat',
      amount: '-24.00',
      jobs: 4,
      jobs_launched: 6,
    },
    {
      id: 'l2',
      created_at: '2026-12-20T10:00:00Z',
      entry_type: 'welcome',
      reason: 'Crédits de bienvenue',
      project_id: null,
      project_name: null,
      amount: '50.00',
      jobs: 0,
      jobs_launched: 0,
    },
  ]
  useInsufficientStore.setState({ missing: null })
  useActiveWorkspaceStore.setState({ workspaceId: WORKSPACE })
  window.scrollTo = () => undefined
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  vi.stubGlobal('fetch', (path: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    const body: unknown = typeof init?.body === 'string' ? JSON.parse(init.body) : undefined
    calls.push({ method, path, body })
    if (path === '/api/events') {
      const stream = new ReadableStream<Uint8Array>({
        start: (controller) => {
          streams.push(controller)
        },
      })
      return Promise.resolve(
        new Response(stream, { headers: { 'Content-Type': 'text/event-stream' } }),
      )
    }
    if (path === '/api/credits/balance') return Promise.resolve(json(balance))
    if (path.startsWith('/api/credits/ledger')) {
      return Promise.resolve(json({ items: ledger, page: 1, has_more: false }))
    }
    if (path === '/api/credits/estimate') {
      return Promise.resolve(json({ total: '53.2', items: [] }))
    }
    if (path === '/api/jobs/demo') {
      return Promise.resolve(
        json(
          {
            error: {
              code: 'insufficient_credits',
              message: 'Crédits insuffisants.',
              details: { needed: '36', available: '14', missing: '22' },
            },
          },
          402,
        ),
      )
    }
    if (path === '/api/me') {
      return Promise.resolve(
        json({
          id: 'u1',
          email: 'a@b.c',
          display_name: 'Aïcha',
          avatar_url: null,
          is_platform_admin: false,
          workspaces: [{ id: WORKSPACE, name: 'Mon espace', kind: 'personal', role: 'owner' }],
        }),
      )
    }
    return Promise.resolve(json([]))
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('solde', () => {
  it('la pastille montre le solde disponible et suit le direct', async () => {
    renderAt('/parametres')
    await waitFor(async () => {
      expect(await pill()).toHaveTextContent('44')
    })
    await waitFor(() => {
      expect(streams).toHaveLength(1)
    })
    const job = {
      id: 'j1',
      title: 'Plan 1',
      workspace_id: WORKSPACE,
      project_id: null,
      updated_at: '2026-12-21T10:00:00Z',
    }
    send('job.progress', { ...job, status: 'running' })
    balance = { balance: '50.00', reserved: '0.00', available: '50.00' }
    send('job.failed', { ...job, status: 'failed' })
    await waitFor(async () => {
      expect(await pill()).toHaveTextContent('50')
    })
    const reads = calls.filter(({ path }) => path === '/api/credits/balance')
    expect(reads).toHaveLength(2) // job.progress ne relit pas le solde
  })

  it('« + » mène à la page Crédits, avec l’historique lisible', async () => {
    const router = renderAt('/parametres')
    await userEvent.click(await screen.findByRole('link', { name: 'Acheter des crédits' }))
    expect(router.state.location.pathname).toBe('/credits')
    expect(
      await screen.findByText('Génération — 6 plans vidéo (Sérum Éclat) · 4 réussis sur 6'),
    ).toBeVisible()
    expect(screen.getByText('−24')).toBeVisible()
    expect(screen.getByText('+50')).toBeVisible()
    expect(screen.getByText('6 crédits réservés par des générations en cours')).toBeVisible()
  })
})

describe('crédits insuffisants', () => {
  it('un refus 402 ouvre la fenêtre, qui mène à l’achat', async () => {
    const router = renderAt('/design/taches')
    await userEvent.click(await screen.findByRole('button', { name: '6 plans à 6 crédits' }))
    const dialog = await screen.findByRole('dialog', { name: 'Crédits insuffisants' })
    expect(dialog).toHaveTextContent('demande 36 crédits ; il vous en reste 14')
    await userEvent.click(screen.getByRole('button', { name: 'Acheter des crédits' }))
    expect(router.state.location.pathname).toBe('/credits')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
})

describe('CostEstimate', () => {
  it('affiche le total calculé par l’API', async () => {
    useActiveWorkspaceStore.setState({ workspaceId: WORKSPACE })
    render(
      <QueryClientProvider client={client()}>
        <CostEstimate items={[{ model_id: 'm1', duration_s: 7, count: 6 }]} />
      </QueryClientProvider>,
    )
    expect(await screen.findByText('53,2')).toBeVisible()
    expect(calls.at(-1)?.body).toEqual({ items: [{ model_id: 'm1', duration_s: 7, count: 6 }] })
  })
})
