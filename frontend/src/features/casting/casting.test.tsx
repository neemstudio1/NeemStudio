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
import type { TalentSummary } from '@/features/talents/api'
import { ALIMATA, VOICES, voicesReply } from '@/features/voices/fixtures'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

import type { CastStep, RefsStep } from './api'

const WORKSPACE = '11111111-0000-4000-8000-000000000000'
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

const talent = (id: string, name: string, tags: TalentSummary['tags']): TalentSummary => ({
  id,
  name,
  gender: name.startsWith('Kofi') ? 'male' : 'female',
  age: 28,
  city: 'Abidjan',
  country: 'CI',
  role_label: 'Testeuse',
  tags,
  portrait_url: null,
  is_public: true,
})
const AICHA = talent('t-aicha', 'Aïcha K.', ['ugc', 'beauty'])
const KOFI = talent('t-kofi', 'Kofi A.', ['podcast', 'tech'])
const AWA = talent('t-awa', 'Awa S.', ['podcast'])

function podcastCast(): CastStep {
  return {
    create_cost: 6,
    roles: [
      {
        key: 'h1',
        label: 'Hôte principal',
        description: 'Mène',
        has_character: true,
        talent: null,
        speaks: true,
        voice: null,
        suggested_talent_id: 't-kofi',
      },
      {
        key: 'h2',
        label: 'Co-hôte',
        description: 'Relance',
        has_character: true,
        talent: null,
        speaks: true,
        voice: null,
        suggested_talent_id: null,
      },
    ],
  }
}

function job(changes: Partial<Job> = {}): Job {
  return {
    id: 'job-1',
    workspace_id: WORKSPACE,
    project_id: PROJECT_ID,
    kind: 'talent.create',
    title: 'Création d’un talent',
    status: 'pending',
    model_id: null,
    progress: 0,
    progress_message: null,
    error_code: null,
    error_message: null,
    attempts: 0,
    credits_estimated: 6,
    credits_charged: 0,
    media_ids: [],
    result_id: null,
    created_at: '2026-12-25T10:00:00Z',
    updated_at: '2026-12-25T10:00:00Z',
    started_at: null,
    finished_at: null,
    ...changes,
  }
}

function makeRefs(): RefsStep {
  return {
    blocks: [
      {
        block: 'character',
        label: 'Personnage',
        required: true,
        approved: false,
        can_approve: true,
      },
      { block: 'product', label: 'Produit', required: true, approved: true, can_approve: true },
      { block: 'set', label: 'Décors', required: true, approved: false, can_approve: false },
    ],
    characters: [
      {
        role_key: 'host',
        role_label: 'Créatrice UGC',
        talent: AICHA,
        seed: 120731,
        views: [{ slot: 'face', label: 'Face', url: null }],
        expressions: [{ slot: 'expression_1', label: 'Neutre', url: null }],
      },
    ],
    talent_product: [],
    product: [
      { id: 'r1', kind: 'product', label: 'Photo 1', position: 0, media_id: 'm1', url: null },
    ],
    sets: [
      { position: 0, label: 'Salle de bain — matin', image: null, placeholder_url: null },
      { position: 1, label: 'Séjour — golden hour', image: null, placeholder_url: null },
    ],
    jobs: [],
    costs: { 'refs.packshot': 2, 'refs.talent_product': 2, 'refs.set': 3 },
  }
}

let projects: FakeProjects
let cast: CastStep
let refs: RefsStep
let bank: TalentSummary[]
let jobs: Job[]
let calls: { method: string; path: string; body: unknown }[]

function reply(path: string, init: RequestInit = {}): Response | undefined {
  const method = init.method ?? 'GET'
  const body: unknown = typeof init.body === 'string' ? JSON.parse(init.body) : undefined
  const base = `/api/projects/${PROJECT_ID}`
  if (
    path.startsWith(`${base}/cast`) ||
    path.startsWith(`${base}/refs`) ||
    path.startsWith('/api/talents')
  ) {
    calls.push({ method, path, body })
  }
  if (path === `${base}/cast/voices`) {
    const wanted = (body as { roles: Record<string, string | null> }).roles
    cast = {
      ...cast,
      roles: cast.roles.map((role) =>
        role.key in wanted
          ? { ...role, voice: VOICES.find((v) => v.id === wanted[role.key]) ?? null }
          : role,
      ),
    }
    return json(cast)
  }
  if (path === `${base}/cast` && method === 'PUT') {
    const wanted = (body as { roles: Record<string, string | null> }).roles
    const all = [AICHA, KOFI, AWA]
    cast = {
      ...cast,
      roles: cast.roles.map((role) =>
        role.key in wanted
          ? { ...role, talent: all.find((t) => t.id === wanted[role.key]) ?? null }
          : role,
      ),
    }
    return json(cast)
  }
  if (path === `${base}/cast`) return json(cast)
  if (path.startsWith(`${base}/refs/`) && path.endsWith('/approve')) {
    const block = path.split('/').at(-2)
    refs = {
      ...refs,
      blocks: refs.blocks.map((b) =>
        b.block === block ? { ...b, approved: method === 'POST' } : b,
      ),
    }
    return json(refs)
  }
  if (path.startsWith(`${base}/refs/`)) {
    return json(job({ id: 'job-ref', kind: 'refs.set', credits_estimated: 3 }), 202)
  }
  if (path === `${base}/refs`) return json(refs)
  if (path === '/api/talents' && method === 'POST') {
    const created = job()
    jobs = [created]
    return json(created, 202)
  }
  if (path.startsWith('/api/talents?') || path === '/api/talents') {
    const tag = new URL(path, 'http://x').searchParams.get('tag')
    return json(bank.filter((t) => !tag || t.tags.includes(tag as never)))
  }
  if (path.startsWith('/api/talents/')) {
    return json({
      ...KOFI,
      style: 'Sobre',
      personality: 'Posé',
      views: [],
      expressions: [],
      usage_count: 0,
      can_edit: false,
    })
  }
  if (path.startsWith('/api/jobs')) return json(jobs)
  return undefined
}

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

beforeEach(() => {
  cast = podcastCast()
  refs = makeRefs()
  bank = [AICHA, KOFI, AWA]
  jobs = []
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
    return Promise.resolve(
      catalogReply(path) ??
        voicesReply(path) ??
        reply(path, init) ??
        projects.reply(path, init) ??
        (path === '/api/me' ? json(me) : json([])),
    )
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('étape Casting', () => {
  beforeEach(() => {
    projects = new FakeProjects([makeProject(2)])
  })

  it('attribue un talent au rôle actif, puis à l’autre rôle', async () => {
    renderAt(`/projets/${PROJECT_ID}/casting`)
    const roles = await screen.findByRole('list', { name: 'Rôles' })
    expect(within(roles).getAllByRole('listitem')).toHaveLength(2)
    const todo = screen.getByRole('list', { name: 'À faire' })
    expect(within(todo).getByText('Hôte principal').closest('li')).not.toHaveTextContent(': fait')
    expect(within(todo).getByText('Voix · Co-hôte')).toBeVisible()

    const grid = await screen.findByRole('list', { name: 'Talents' })
    await userEvent.click(within(grid).getByRole('button', { name: 'Kofi A.' }))
    await waitFor(() => {
      expect(calls.find(({ method }) => method === 'PUT')?.body).toEqual({
        roles: { h1: 't-kofi' },
      })
    })
    expect(await within(grid).findByRole('button', { name: 'Kofi A.' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )

    await userEvent.click(
      within(roles).getByRole('button', { name: 'Personnage, Co-hôte : à choisir' }),
    )
    // Kofi joue déjà « Hôte principal » : son portrait le dit.
    const taken = await screen.findByRole('button', { name: 'Kofi A. (Hôte principal)' })
    expect(taken).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Awa S.' }))
    await waitFor(() => {
      expect(calls.filter(({ method }) => method === 'PUT').at(-1)?.body).toEqual({
        roles: { h2: 't-awa' },
      })
    })
  })

  it('cherche un personnage sans les accents, et propose toujours d’en créer un', async () => {
    renderAt(`/projets/${PROJECT_ID}/casting`)
    await screen.findByRole('button', { name: 'Kofi A.' })
    const search = screen.getByRole('searchbox', { name: 'Rechercher un personnage' })
    await userEvent.type(search, 'aicha abidjan')
    expect(screen.getByRole('button', { name: 'Aïcha K.' })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Kofi A.' })).toBeNull()
    await userEvent.type(search, ' zzz')
    expect(screen.getByText('Aucun personnage ne correspond.')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Créer mon personnage' })).toBeVisible()
  })

  it('montre une grande banque par groupes de 24', async () => {
    bank = Array.from({ length: 60 }, (_, i) => talent(`t-${String(i)}`, `Talent ${String(i)}`, []))
    renderAt(`/projets/${PROJECT_ID}/casting`)
    const grid = await screen.findByRole('list', { name: 'Talents' })
    expect(within(grid).getAllByRole('listitem')).toHaveLength(24)
    expect(screen.getByText('60 personnages')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Afficher plus de personnages' }))
    expect(within(grid).getAllByRole('listitem')).toHaveLength(48)
  })

  it('la voix se choisit à part, filtrée sur le genre du personnage', async () => {
    cast = {
      ...cast,
      roles: cast.roles.map((role, i) => (i === 0 ? { ...role, talent: AICHA } : role)),
    }
    renderAt(`/projets/${PROJECT_ID}/casting`)
    await userEvent.click(await screen.findByRole('radio', { name: 'Voix' }))
    const voices = await screen.findByRole('list', { name: 'Voix' })
    expect(screen.getByRole('combobox', { name: 'Genre' })).toHaveValue('female')
    expect(within(voices).getAllByRole('listitem')).toHaveLength(1)
    await userEvent.click(within(voices).getByRole('button', { name: 'Choisir Alimata' }))
    await waitFor(() => {
      expect(calls.find(({ method }) => method === 'PUT')).toEqual({
        method: 'PUT',
        path: `/api/projects/${PROJECT_ID}/cast/voices`,
        body: { roles: { h1: ALIMATA.id } },
      })
    })
    expect(
      await within(voices).findByRole('button', { name: 'Alimata, voix choisie' }),
    ).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'Voix, Hôte principal : Alimata' })).toBeVisible()
    // Le personnage n'a pas bougé, et le panneau de droite montre le rôle complet.
    expect(
      screen.getByRole('button', { name: 'Personnage, Hôte principal : Aïcha K.' }),
    ).toBeVisible()
    expect(screen.getByText('Complet')).toBeVisible()
  })

  it('étape validée : choisir une voix propose de la rouvrir, puis garde le choix', async () => {
    projects = new FakeProjects([makeProject(3)])
    renderAt(`/projets/${PROJECT_ID}/casting?choix=voix`)
    const voices = await screen.findByRole('list', { name: 'Voix' })
    await userEvent.click(within(voices).getByRole('button', { name: 'Choisir Tony' }))
    const dialog = await screen.findByRole('dialog', { name: 'Modifier « Casting » ?' })
    expect(calls.some(({ method }) => method === 'PUT')).toBe(false)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Modifier l’étape' }))
    await waitFor(() => {
      expect(calls.find(({ method }) => method === 'PUT')?.body).toEqual({
        roles: { h1: 'v-tony' },
      })
    })
    expect(await screen.findByRole('button', { name: 'Tony, voix choisie' })).toBeEnabled()
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('un rôle sans personnage ne propose que sa voix', async () => {
    const [first] = cast.roles
    if (!first) throw new Error('aucun rôle')
    cast = {
      ...cast,
      roles: [{ ...first, key: 'voiceover', label: 'Voix off', has_character: false }],
    }
    renderAt(`/projets/${PROJECT_ID}/casting`)
    expect(await screen.findByRole('list', { name: 'Voix' })).toBeVisible()
    expect(screen.queryByRole('radiogroup', { name: 'Personnage ou voix' })).toBeNull()
    expect(screen.queryByRole('list', { name: 'Talents' })).toBeNull()
    const todo = screen.getByRole('list', { name: 'À faire' })
    expect(within(todo).getAllByRole('listitem')).toHaveLength(1)
  })

  it('filtre la grille par univers', async () => {
    renderAt(`/projets/${PROJECT_ID}/casting`)
    const grid = await screen.findByRole('list', { name: 'Talents' })
    await within(grid).findByRole('button', { name: 'Aïcha K.' })
    await userEvent.click(screen.getByRole('button', { name: 'Podcast' }))
    await waitFor(() => {
      expect(within(grid).queryByRole('button', { name: 'Aïcha K.' })).toBeNull()
    })
    expect(within(grid).getByRole('button', { name: 'Kofi A.' })).toBeVisible()
  })

  it('« Créer mon personnage » envoie la demande avec le projet', async () => {
    renderAt(`/projets/${PROJECT_ID}/casting`)
    await userEvent.click(await screen.findByRole('button', { name: 'Créer mon personnage' }))
    const dialog = await screen.findByRole('dialog', { name: 'Créer un personnage' })
    const submit = within(dialog).getByRole('button', { name: 'Créer · 6 crédits' })
    expect(submit).toBeDisabled()
    await userEvent.type(
      within(dialog).getByRole('textbox', { name: /Décrivez le personnage/ }),
      'femme 28 ans, Cotonou, coiffeuse, joyeuse',
    )
    await userEvent.click(submit)
    await waitFor(() => {
      expect(
        calls.find(({ path, method }) => path === '/api/talents' && method === 'POST')?.body,
      ).toEqual({
        description: 'femme 28 ans, Cotonou, coiffeuse, joyeuse',
        project_id: PROJECT_ID,
      })
    })
    expect(await screen.findByRole('dialog', { name: 'Création du personnage' })).toBeVisible()
  })
})

describe('étape Références', () => {
  beforeEach(() => {
    projects = new FakeProjects([makeProject(3)])
  })

  it('montre la fiche, le produit et les décors, avec leurs approbations', async () => {
    renderAt(`/projets/${PROJECT_ID}/references`)
    expect(await screen.findByText('Fiche du personnage — Aïcha K.')).toBeVisible()
    expect(screen.getByText(/Seed verrouillée · 120731/)).toBeVisible()
    const todo = screen.getByRole('list', { name: 'À faire' })
    expect(within(todo).getByText('Produit').closest('li')).toHaveTextContent(': fait')
    expect(within(todo).getByText('Décors').closest('li')).not.toHaveTextContent(': fait')
    // Décors : pas d'approbation sans image générée.
    expect(screen.getByRole('button', { name: 'Approuver : Décors' })).toBeDisabled()

    await userEvent.click(screen.getByRole('button', { name: 'Approuver : Personnage' }))
    await waitFor(() => {
      expect(
        calls.some(
          ({ path, method }) => path.endsWith('/refs/character/approve') && method === 'POST',
        ),
      ).toBe(true)
    })
    expect(await screen.findByRole('button', { name: /Personnage : approuvé/ })).toBeVisible()
  })

  it('« Générer le décor · 3 cr » lance la génération de ce décor', async () => {
    renderAt(`/projets/${PROJECT_ID}/references`)
    const buttons = await screen.findAllByRole('button', { name: /Générer le décor · 3 cr/ })
    expect(buttons).toHaveLength(2)
    await userEvent.click(buttons[1] as HTMLElement)
    await waitFor(() => {
      expect(calls.some(({ path }) => path.endsWith('/refs/sets/1/generate'))).toBe(true)
    })
    expect(screen.getByRole('button', { name: /packshot propre · 2 cr/ })).toBeVisible()
  })
})
