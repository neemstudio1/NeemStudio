import type { Session } from '@supabase/supabase-js'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { routes } from '@/app/routes'
import { Toaster } from '@/components/ui/Toast'
import { useToasts } from '@/components/ui/toastStore'
import type { Role } from '@/features/accounts/api'
import { AuthContext } from '@/features/auth/useAuth'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'
import { readEvents, type ServerEvent } from '@/lib/api/events'

import type { Job } from './api'

const WORKSPACE = '11111111-0000-4000-8000-000000000000'
const encoder = new TextEncoder()

function makeJob(changes: Partial<Job> = {}): Job {
  return {
    id: 'job-1',
    workspace_id: WORKSPACE,
    project_id: null,
    kind: 'demo.sleep',
    title: 'Plan 1',
    status: 'running',
    model_id: null,
    progress: 20,
    progress_message: 'Génération en cours',
    error_code: null,
    error_message: null,
    attempts: 1,
    credits_estimated: '6.00',
    credits_charged: '0.00',
    media_ids: [],
    created_at: '2026-12-20T10:00:00Z',
    updated_at: '2026-12-20T10:00:00Z',
    started_at: null,
    finished_at: null,
    ...changes,
  }
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

/** Les flux ouverts par le navigateur, du plus ancien au plus récent. */
let streams: ReadableStreamDefaultController<Uint8Array>[]
let calls: { method: string; path: string; headers: Headers }[]
let jobs: Job[]
let role: Role

function send(type: string, data: unknown = {}) {
  act(() => {
    streams.at(-1)?.enqueue(encoder.encode(`event: ${type}\ndata: ${JSON.stringify(data)}\n\n`))
  })
}

function renderAt(path: string) {
  const session = { access_token: 'jeton', user: { id: 'u1', email: 'a@b.c' } } as Session
  return render(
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

beforeEach(() => {
  streams = []
  calls = []
  jobs = [makeJob()]
  role = 'creative'
  useToasts.setState({ toasts: [] })
  useActiveWorkspaceStore.setState({ workspaceId: WORKSPACE })
  window.scrollTo = () => undefined
  vi.stubGlobal('fetch', (path: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    calls.push({ method, path, headers: new Headers(init?.headers) })
    if (path === '/api/events') {
      const body = new ReadableStream<Uint8Array>({
        start: (controller) => {
          streams.push(controller)
        },
      })
      return Promise.resolve(
        new Response(body, { headers: { 'Content-Type': 'text/event-stream; charset=utf-8' } }),
      )
    }
    if (path === '/api/jobs') return Promise.resolve(json(jobs))
    if (path.startsWith('/api/jobs/') && method === 'POST') {
      const changes: Partial<Job> = path.endsWith('/retry')
        ? { status: 'pending', error_message: null, progress: 0 }
        : { status: 'cancelled' }
      return Promise.resolve(json({ ...jobs[0], ...changes, updated_at: '2026-12-20T11:00:00Z' }))
    }
    if (path === '/api/me') {
      return Promise.resolve(
        json({
          id: 'u1',
          email: 'a@b.c',
          display_name: 'Aïcha',
          avatar_url: null,
          is_platform_admin: false,
          workspaces: [{ id: WORKSPACE, name: 'Lumi Skin', kind: 'brand', role }],
        }),
      )
    }
    return Promise.resolve(json([]))
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

const bar = () => screen.findByRole('progressbar')
const opened = (count: number) =>
  waitFor(
    () => {
      expect(streams).toHaveLength(count)
    },
    { timeout: 3000 },
  )

describe('suivi en direct', () => {
  it('la barre avance puis le job se termine, sans recharger ni message en double', async () => {
    renderAt('/design/taches')
    expect(await bar()).toHaveAttribute('aria-valuenow', '20')
    await opened(1)
    const stream = calls.find(({ path }) => path === '/api/events')
    expect(stream?.headers.get('X-Workspace-Id')).toBe(WORKSPACE)
    send('ready')
    expect(await screen.findByText('En direct')).toBeVisible()
    send('job.progress', makeJob({ progress: 60, updated_at: '2026-12-20T10:00:05Z' }))
    await waitFor(async () => {
      expect(await bar()).toHaveAttribute('aria-valuenow', '60')
    })
    // Un message plus ancien arrivé en retard est ignoré.
    send('job.progress', makeJob({ progress: 40, updated_at: '2026-12-20T10:00:03Z' }))
    send('job.created', makeJob({ id: 'job-2', title: 'Plan 2', status: 'pending' }))
    expect(await screen.findByText('Plan 2')).toBeVisible()
    expect(screen.getAllByRole('progressbar')[1]).toHaveAttribute('aria-valuenow', '60')
    send('job.succeeded', makeJob({ status: 'succeeded', updated_at: '2026-12-20T10:00:09Z' }))
    expect(await screen.findByText('Terminé')).toBeVisible()
    expect(screen.queryByText(/Génération terminée/)).not.toBeInTheDocument()
  })

  it('sur une autre page, un message annonce la fin', async () => {
    renderAt('/parametres')
    await opened(1)
    send('job.succeeded', makeJob({ status: 'succeeded' }))
    expect(await screen.findByText('Génération terminée : Plan 1')).toBeVisible()
    send('job.failed', makeJob({ id: 'job-2', title: 'Plan 2', status: 'failed' }))
    expect(await screen.findByText('Génération échouée : Plan 2')).toBeVisible()
  })

  it('après une coupure, se reconnecte et relit les jobs', async () => {
    renderAt('/design/taches')
    await opened(1)
    send('ready')
    expect(await screen.findByText('En direct')).toBeVisible()
    jobs = [makeJob({ status: 'failed', error_message: 'Le service d’IA est très sollicité.' })]
    act(() => {
      streams[0]?.close()
    })
    expect(await screen.findByText('Reconnexion…')).toBeVisible()
    await opened(2)
    send('ready')
    expect(await screen.findByText('Le service d’IA est très sollicité.')).toBeVisible()
  })
})

describe('JobRow', () => {
  it('Relancer un échec, puis Annuler', async () => {
    jobs = [makeJob({ status: 'failed', error_message: 'Image refusée.' })]
    renderAt('/design/taches')
    expect(await screen.findByText('Image refusée.')).toBeVisible()
    expect(screen.getByText('Aucun crédit débité')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Relancer' }))
    expect(await screen.findByText('6 cr')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Annuler' }))
    expect(await screen.findByText('Annulé')).toBeVisible()
    const posts = calls.filter(({ method }) => method === 'POST').map(({ path }) => path)
    expect(posts).toEqual(['/api/jobs/job-1/retry', '/api/jobs/job-1/cancel'])
  })

  it('un client voit l’avancement sans pouvoir agir', async () => {
    role = 'client_viewer'
    renderAt('/design/taches')
    expect(await bar()).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Annuler' })).not.toBeInTheDocument()
  })
})

it('lit un flux coupé n’importe où, accents compris', async () => {
  const bytes = encoder.encode(': ping\n\nevent: a\ndata: {"x":"é"}\n\nevent: b\ndata: 2\n\n')
  const body = new ReadableStream<Uint8Array>({
    start: (controller) => {
      for (const byte of bytes) controller.enqueue(Uint8Array.of(byte))
      controller.close()
    },
  })
  const seen: ServerEvent[] = []
  await readEvents(
    new Response(body, { headers: { 'Content-Type': 'text/event-stream' } }),
    (event) => seen.push(event),
  )
  expect(seen).toEqual([
    { type: 'a', data: '{"x":"é"}' },
    { type: 'b', data: '2' },
  ])
})
