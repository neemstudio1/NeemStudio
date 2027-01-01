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
import type { Job } from '@/features/jobs/api'
import { FakeProjects, makeProject, PROJECT_ID } from '@/features/projects/fixtures'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

import type { Attempt, Generation, Take } from './api'

const WORKSPACE = '11111111-0000-4000-8000-000000000000'
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
const H3 = { id: 'h3-max', name: 'MiniMax H3 Max' }
const WAN = { id: 'wan', name: 'Wan 3.0' }

function job(id: string, changes: Partial<Job> = {}): Job {
  return {
    id,
    workspace_id: WORKSPACE,
    project_id: PROJECT_ID,
    kind: 'shot.video',
    title: 'Vidéo du plan',
    status: 'pending',
    model_id: H3.id,
    progress: 0,
    progress_message: null,
    error_code: null,
    error_message: null,
    attempts: 1,
    credits_estimated: 36,
    credits_charged: 0,
    media_ids: [],
    created_at: '2027-01-01T10:00:00Z',
    updated_at: '2027-01-01T10:00:00Z',
    started_at: null,
    finished_at: null,
    ...changes,
  }
}

function attempt(id: string, number: number, changes: Partial<Attempt> = {}): Attempt {
  return {
    id,
    attempt: number,
    model: H3,
    duration_s: 3,
    credits: 36,
    media_id: `media-${id}`,
    is_selected: true,
    outdated: false,
    created_at: '2027-01-01T10:00:00Z',
    ...changes,
  }
}

function take(id: string, position: number, changes: Partial<Take> = {}): Take {
  return {
    id,
    position,
    title: `Titre ${id}`,
    part: 'Body',
    duration_s: 3,
    model: H3,
    state: 'ready',
    credits: 36,
    voice_credits: 1,
    voice_over: false,
    problem: null,
    needed_s: null,
    poster_url: null,
    job: null,
    attempts: [],
    ...changes,
  }
}

let projects: FakeProjects
let generation: Generation
let jobs: Job[]
let calls: { path: string; body: unknown }[]
let refusal: Response | null
let role: string

/** Recalcule ce que le serveur calcule : plans à lancer, budget, terminés. */
function settle(shots: Take[], spent = 0) {
  const waiting = shots.filter(({ state }) => ['ready', 'outdated', 'failed'].includes(state))
  generation = {
    quality: '480p',
    ratio: '9:16',
    shots,
    done: shots.filter(({ state }) => state === 'done').length,
    to_launch: waiting.length,
    budget: waiting.reduce((sum, { credits }) => sum + credits, 0),
    spent,
  }
}

function reply(path: string, init: RequestInit = {}): Response | undefined {
  const url = new URL(path, 'http://test')
  const body: unknown = typeof init.body === 'string' ? JSON.parse(init.body) : undefined
  if (url.pathname === '/api/catalog/models' && url.searchParams.get('kind') === 'video_ref') {
    const row = { provider: 'x', kind: 'video_ref', pricing_unit: 'per_second', badge: null }
    return json([
      { ...row, ...H3, quality: '480p', credits: 12, duration_credits: 36, is_default: true },
      { ...row, ...WAN, quality: '480p', credits: 5, duration_credits: 15, is_default: false },
    ])
  }
  if (url.pathname === '/api/jobs') return json(jobs)
  if (url.pathname === '/api/media') {
    return json(
      (url.searchParams.get('ids') ?? '').split(',').map((id) => ({
        id,
        kind: 'video',
        status: 'ready',
        url: `https://stockage/${id}.mp4`,
        thumbnail_url: `https://stockage/${id}.webp`,
        urls_expire_at: null,
      })),
    )
  }
  if (init.method === 'POST' && /\/(generate|regenerate|select|cancel)$/.test(url.pathname)) {
    calls.push({ path: url.pathname, body })
    if (refusal) return refusal
    if (url.pathname.endsWith('/cancel')) return json(job('j1', { status: 'cancelled' }))
    if (url.pathname.endsWith('/select')) {
      const kept = url.pathname.split('/').at(-2)
      settle(
        generation.shots.map((item) => ({
          ...item,
          attempts: item.attempts.map((a) => ({ ...a, is_selected: a.id === kept })),
        })),
      )
    } else {
      const only = url.pathname.endsWith('/regenerate') ? url.pathname.split('/')[3] : null
      settle(
        generation.shots.map((item) =>
          item.state === 'done' && item.id !== only
            ? item
            : { ...item, state: 'pending', job: job(`j-${item.id}`) },
        ),
      )
    }
    return json(generation, url.pathname.endsWith('/select') ? 200 : 202)
  }
  if (url.pathname === `/api/projects/${PROJECT_ID}/generation`) return json(generation)
  return undefined
}

function renderStep() {
  const session = { access_token: 'jeton', user: { id: 'u1', email: 'a@b.c' } } as Session
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <AuthContext.Provider value={{ session, signOut: () => Promise.resolve() }}>
        <RouterProvider
          router={createMemoryRouter(routes, {
            initialEntries: [`/projets/${PROJECT_ID}/generation`],
          })}
        />
        <Toaster />
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
}

const card = (name: RegExp) => screen.findByRole('listitem', { name })

beforeEach(() => {
  role = 'creative'
  calls = []
  jobs = []
  refusal = null
  projects = new FakeProjects([makeProject(5, { video_quality: '480p' })])
  settle([take('a', 0), take('b', 1, { voice_over: true }), take('c', 2)])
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
      workspaces: [{ id: WORKSPACE, name: 'Lumi Skin', kind: 'brand', role }],
    }
    return Promise.resolve(
      reply(path, init) ??
        catalogReply(path) ??
        projects.reply(path, init) ??
        (path === '/api/me' ? json(me) : json([])),
    )
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('Étape Génération', () => {
  it('annonce le budget et ne lance rien sans clic', async () => {
    renderStep()
    expect(await screen.findByText(/Rien n’est lancé sans votre clic/)).toBeInTheDocument()
    const launch = screen.getByRole('button', { name: 'Lancer 3 plans · 108 crédits' })
    expect(calls).toEqual([])
    expect(within(await card(/Titre b/)).getByText(/ajoutée au montage/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Valider les vidéos/ })).toBeDisabled()

    await userEvent.click(launch)
    expect(calls).toEqual([{ path: `/api/projects/${PROJECT_ID}/generate`, body: undefined }])
    expect(await screen.findByText(/Vous pouvez quitter la page/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Lancer/ })).not.toBeInTheDocument()
  })

  it('suit l’avancement en direct et n’annule que ce qui attend', async () => {
    jobs = [job('j1', { status: 'running', progress: 42, progress_message: 'Envoi de la vidéo…' })]
    settle([
      take('a', 0, { state: 'pending', job: job('j1') }),
      take('b', 1, { state: 'pending', job: job('j2') }),
    ])
    renderStep()
    const running = await card(/Titre a/)
    expect(await within(running).findByText('42 %')).toBeInTheDocument()
    expect(within(running).getByText('Envoi de la vidéo…')).toBeInTheDocument()
    expect(within(running).queryByRole('button', { name: 'Annuler' })).not.toBeInTheDocument()
    await userEvent.click(within(await card(/Titre b/)).getByRole('button', { name: 'Annuler' }))
    expect(calls).toEqual([{ path: '/api/jobs/j2/cancel', body: undefined }])
  })

  it('un échec dit pourquoi, n’est pas débité et se relance seul', async () => {
    const failed = job('j1', { status: 'failed', error_message: 'Contenu refusé.' })
    settle([
      take('a', 0, { state: 'failed', job: failed, voice_credits: 0 }),
      take('b', 1, { state: 'done', attempts: [attempt('b1', 1)] }),
    ])
    renderStep()
    const first = await card(/Titre a/)
    expect(within(first).getByText('Contenu refusé.')).toBeInTheDocument()
    expect(within(first).getByText('Aucun crédit débité')).toBeInTheDocument()
    await userEvent.click(within(first).getByRole('button', { name: 'Relancer' }))
    const dialog = screen.getByRole('dialog')
    await userEvent.click(
      await within(dialog).findByRole('button', { name: 'Refaire · 36 crédits' }),
    )
    expect(calls).toEqual([{ path: '/api/shots/a/regenerate', body: { model_id: H3.id } }])
  })

  it('voix trop longue : propose d’allonger le plan, au prix annoncé', async () => {
    const failed = job('j1', { status: 'failed', error_message: 'La voix dure 14,2 s…' })
    const problem = 'La voix est trop longue pour ce plan : il lui faut 15 s.'
    settle([
      take('a', 0, { state: 'failed', job: failed, problem, needed_s: 15, voice_credits: 0 }),
    ])
    renderStep()
    expect(await screen.findByText(problem)).toBeInTheDocument()
    expect(screen.queryByText('La voix dure 14,2 s…')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Passer à 15 s' }))
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByText(/passera de 3 à 15 s/)).toBeInTheDocument()
    await userEvent.click(await within(dialog).findByRole('button', { name: /^Refaire · 36/ }))
    expect(calls).toEqual([
      { path: '/api/shots/a/regenerate', body: { model_id: H3.id, duration_s: 15 } },
    ])
  })

  it('montre la vidéo, et la refait avec un autre modèle au prix annoncé', async () => {
    settle([take('a', 0, { state: 'done', attempts: [attempt('a1', 1)] })], 36)
    renderStep()
    const video = await screen.findByLabelText('Vidéo du plan 01, Titre a')
    expect(video).toHaveAttribute('src', 'https://stockage/media-a1.mp4')
    await userEvent.click(screen.getByRole('button', { name: 'Régénérer' }))
    const dialog = screen.getByRole('dialog')
    await within(dialog).findByRole('option', { name: /Wan 3.0/ })
    await userEvent.selectOptions(within(dialog).getByLabelText('Modèle de la vidéo'), WAN.id)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Refaire · 16 crédits' }))
    expect(calls).toEqual([{ path: '/api/shots/a/regenerate', body: { model_id: WAN.id } }])
  })

  it('compare les essais et en garde un autre', async () => {
    settle([
      take('a', 0, {
        state: 'done',
        attempts: [attempt('a2', 2), attempt('a1', 1, { is_selected: false, model: WAN })],
      }),
    ])
    renderStep()
    await userEvent.click(await screen.findByRole('button', { name: 'Essai 1' }))
    await waitFor(() => {
      expect(screen.getByLabelText('Vidéo du plan 01, Titre a')).toHaveAttribute(
        'src',
        'https://stockage/media-a1.mp4',
      )
    })
    await userEvent.click(screen.getByRole('button', { name: 'Garder celle-ci' }))
    expect(calls).toEqual([{ path: '/api/shots/a/generations/a1/select', body: undefined }])
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: 'Garder celle-ci' })).not.toBeInTheDocument()
    })
  })

  it('un plan impossible à lancer bloque « Lancer » et dit pourquoi', async () => {
    settle([take('a', 0, { problem: 'Aucune voix pour ce plan.' })])
    renderStep()
    expect(await screen.findByText('Aucune voix pour ce plan.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^Lancer 1 plan ·/ })).toBeDisabled()
  })

  it('solde insuffisant : rien n’est lancé, on propose de recharger', async () => {
    const error = {
      code: 'insufficient_credits',
      message: 'Crédits insuffisants.',
      details: { needed: 108, available: 50, missing: 58 },
    }
    refusal = json({ error }, 402)
    renderStep()
    await userEvent.click(await screen.findByRole('button', { name: /^Lancer 3 plans/ }))
    expect(await screen.findByRole('dialog')).toHaveTextContent(
      /demande 108 crédits ; il vous en reste 50/,
    )
  })

  it('en lecture seule, on regarde sans rien lancer', async () => {
    role = 'client_viewer'
    settle([take('a', 0), take('b', 1, { state: 'done', attempts: [attempt('b1', 1)] })])
    renderStep()
    expect(await screen.findByLabelText('Vidéo du plan 02, Titre b')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Lancer|Régénérer/ })).not.toBeInTheDocument()
  })
})
