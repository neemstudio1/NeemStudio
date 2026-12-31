import type { Session } from '@supabase/supabase-js'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { routes } from '@/app/routes'
import { Toaster } from '@/components/ui/Toast'
import { AuthContext } from '@/features/auth/useAuth'
import { catalogReply } from '@/features/catalog/fixtures'
import { storeJob, type Job } from '@/features/jobs/api'
import type { Media } from '@/features/media/api'
import { FakeProjects, makeProject, PROJECT_ID } from '@/features/projects/fixtures'
import type { Talent, TalentSummary } from '@/features/talents/api'
import { ALIMATA, VOICES, voicesReply } from '@/features/voices/fixtures'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

import type { CastStep, RefBlock, RefBlockState, RefsStep } from './api'

// L'envoi du fichier est testé à part (media.test.tsx) : ici, un clic donne la photo reçue.
vi.mock('@/features/media/MediaDropzone', () => ({
  MediaDropzone: ({ title, onUploaded }: { title?: string; onUploaded?: (m: Media) => void }) => (
    <button
      type="button"
      onClick={() => onUploaded?.({ id: 'photo-1', url: null, original_name: 'awa.jpg' } as Media)}
    >
      {title}
    </button>
  ),
}))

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
  is_ready: true,
})
const AICHA = talent('t-aicha', 'Aïcha K.', ['ugc', 'beauty'])
const KOFI = talent('t-kofi', 'Kofi A.', ['podcast', 'tech'])
const AWA = talent('t-awa', 'Awa S.', ['podcast'])

function podcastCast(): CastStep {
  return {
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
    kind: 'talent.portrait',
    title: 'Portrait du personnage',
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

const SHEET = { media_id: 'm1', url: 'https://x/fiche.png', approved: false }

function makeRefs(): RefsStep {
  const block = (name: RefBlock, label: string, changes: Partial<RefBlockState> = {}) => ({
    block: name,
    label,
    required: true,
    approved: false,
    can_approve: false,
    ...changes,
  })
  return {
    blocks: [
      block('product', 'Produit', { approved: true, can_approve: true }),
      block('set', 'Décor'),
      block('character', 'Personnage', { can_approve: true }),
      block('scale', 'Taille'),
    ],
    characters: [
      {
        position: 0,
        role_key: 'host',
        role_label: 'Créatrice UGC',
        talent: AICHA,
        outfit: 'Robe unie verte',
        suggested_outfit: null,
        seed: 120731,
        sheet: SHEET,
        is_custom: false,
      },
    ],
    product: {
      id: 'p1',
      name: 'Sérum Éclat',
      photos: ['https://x/photo.png'],
      sheet: { ...SHEET, media_id: 'm2', approved: true },
    },
    scale: {
      sheet: null,
      blocker: 'Approuvez d’abord « Personnage ».',
      outdated: false,
      sentence: null,
    },
    sets: [{ position: 0, label: 'Décor de la vidéo', sheet: null, places: [], chosen: null }],
    jobs: [],
  }
}

let projects: FakeProjects
let cast: CastStep
let refs: RefsStep
let bank: TalentSummary[]
let jobs: Job[]
/** Personnage en cours de création. */
let draft: Talent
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
    const all = [AICHA, KOFI, AWA, draft]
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
  if (path === `${base}/refs/places`) {
    const places = [1, 2, 3].map((n) => ({
      title: `Lieu ${String(n)}`,
      description: `Appartement ${String(n)}, Cotonou`,
    }))
    refs = { ...refs, sets: refs.sets.map((item) => ({ ...item, places })) }
    return json(job({ id: 'job-places', kind: 'refs.places', credits_estimated: 0 }), 202)
  }
  if (path === `${base}/refs/outfits`) {
    const suggested_outfit = 'Maillot vert, short blanc'
    refs = { ...refs, characters: refs.characters.map((c) => ({ ...c, suggested_outfit })) }
    return json(job({ id: 'job-outfits', kind: 'refs.outfits', credits_estimated: 0 }), 202)
  }
  if (path.startsWith(`${base}/refs/`)) {
    return json(job({ id: 'job-ref', kind: 'refs.set', credits_estimated: 3 }), 202)
  }
  if (path === `${base}/refs`) return json(refs)
  if (path.startsWith('/api/talents') && method === 'POST') {
    const sheet = path.endsWith('/approve') || (body as { photo_id?: string }).photo_id
    const created = job({
      id: `job-${String(jobs.length + 1)}`,
      ...(sheet ? { kind: 'talent.sheet', title: 'Fiche du personnage' } : {}),
      result_id: path === '/api/talents' ? null : draft.id,
    })
    jobs = [created, ...jobs]
    return json(created, 202)
  }
  if (path === `/api/talents/${draft.id}`) {
    return method === 'DELETE' ? new Response(null, { status: 204 }) : json(draft)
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
      sheet_url: null,
      from_photo: false,
      views: [],
      expressions: [],
      usage_count: 0,
      can_edit: false,
    })
  }
  if (path.startsWith('/api/jobs')) return json(jobs)
  return undefined
}

let client: QueryClient

/** Fin de la dernière génération, comme l'annonce le direct. */
function finish(changes: Partial<Job>) {
  const [last] = jobs
  if (!last) throw new Error('aucun job')
  const done = { ...last, updated_at: '2026-12-25T10:01:00Z', ...changes }
  jobs = [done, ...jobs.slice(1)]
  act(() => {
    storeJob(client, done)
  })
}

function renderAt(path: string) {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const session = { access_token: 'jeton', user: { id: 'u1', email: 'a@b.c' } } as Session
  render(
    <QueryClientProvider client={client}>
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
  draft = {
    ...talent('t-new', 'Rachida M.', []),
    is_public: false,
    is_ready: false,
    style: 'Chemisier jaune uni, jupe longue marron',
    personality: 'Joyeuse',
    sheet_url: null,
    from_photo: false,
    views: [],
    expressions: [],
    usage_count: 0,
    can_edit: true,
  }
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

  const posted = (path: string) =>
    calls.filter((call) => call.method === 'POST' && call.path === path).map(({ body }) => body)
  const open = async (button: string, title: string) => {
    renderAt(`/projets/${PROJECT_ID}/casting`)
    await userEvent.click(await screen.findByRole('button', { name: button }))
    return screen.findByRole('dialog', { name: title })
  }

  it('crée un personnage : portrait, régénérer, garder, puis le choisit', async () => {
    const dialog = await open('Créer mon personnage', 'Créer un personnage')
    const submit = await within(dialog).findByRole('button', {
      name: 'Créer le portrait · 3 crédits',
    })
    expect(submit).toBeDisabled()
    const text = 'femme 28 ans, Cotonou, coiffeuse, joyeuse'
    await userEvent.type(
      within(dialog).getByRole('textbox', { name: /Décrivez le personnage/ }),
      text,
    )
    await userEvent.selectOptions(
      within(dialog).getByRole('combobox', { name: 'Modèle d’IA' }),
      'img-eco',
    )
    await userEvent.click(
      within(dialog).getByRole('button', { name: 'Créer le portrait · 1 crédit' }),
    )
    expect(await screen.findByRole('dialog', { name: 'Création du portrait' })).toBeVisible()
    expect(posted('/api/talents')).toEqual([
      { description: text, project_id: PROJECT_ID, model_id: 'img-eco' },
    ])

    // Un échec : rien n'est débité et la demande est toujours là.
    finish({ status: 'failed', error_message: 'Le modèle est saturé.' })
    expect(await screen.findByRole('alert')).toHaveTextContent('Rien n’a été débité')
    expect(screen.getByRole('textbox', { name: /Décrivez le personnage/ })).toHaveValue(text)
    await userEvent.click(screen.getByRole('button', { name: 'Créer le portrait · 1 crédit' }))
    await screen.findByRole('dialog', { name: 'Création du portrait' })

    finish({ status: 'succeeded', result_id: draft.id })
    await screen.findByRole('dialog', { name: 'Gardez-vous ce portrait ?' })
    expect(screen.queryByRole('alert')).toBeNull()
    await userEvent.click(await screen.findByRole('button', { name: 'Régénérer · 3 crédits' }))
    await screen.findByRole('dialog', { name: 'Création du portrait' })
    expect(posted('/api/talents/t-new/portrait')).toEqual([
      { model_id: 'img-fin', project_id: PROJECT_ID },
    ])

    finish({ status: 'succeeded' })
    await screen.findByRole('dialog', { name: 'Gardez-vous ce portrait ?' })
    await userEvent.click(screen.getByRole('button', { name: 'Garder · 4 crédits' }))
    await screen.findByRole('dialog', { name: 'Création de la fiche complète' })
    expect(posted('/api/talents/t-new/portrait/approve')).toEqual([{ model_id: 'edit-fin' }])

    draft = { ...draft, is_ready: true, sheet_url: 'https://cdn.test/fiche.webp' }
    finish({ status: 'succeeded' })
    const ready = await screen.findByRole('dialog', { name: 'La fiche de Rachida M. est prête' })
    expect(
      within(ready).getByRole('link', { name: 'Fiche complète de Rachida M., en grand' }),
    ).toHaveAttribute('href', 'https://cdn.test/fiche.webp')
    await userEvent.click(within(ready).getByRole('button', { name: 'Choisir ce personnage' }))
    await waitFor(() => {
      expect(calls.find(({ method }) => method === 'PUT')?.body).toEqual({ roles: { h1: 't-new' } })
    })
  })

  it('un personnage à terminer se reprend, ou se supprime, sans être attribué', async () => {
    bank = [draft, KOFI]
    const dialog = await open('Rachida M. (à terminer)', 'Gardez-vous ce portrait ?')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Supprimer ce personnage' }))
    expect(calls.some(({ method }) => method === 'DELETE')).toBe(false)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Confirmer la suppression' }))
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).toBeNull()
    })
    expect(calls.filter(({ method }) => method === 'DELETE').map(({ path }) => path)).toEqual([
      '/api/talents/t-new',
    ])
    expect(calls.some(({ method }) => method === 'PUT')).toBe(false)
  })

  it('avec une vraie photo, l’accord de la personne est obligatoire', async () => {
    const dialog = await open('Créer mon personnage', 'Créer un personnage')
    await userEvent.click(within(dialog).getByRole('radio', { name: 'J’ai une photo' }))
    const submit = await within(dialog).findByRole('button', {
      name: 'Créer la fiche · 4 crédits',
    })
    await userEvent.click(within(dialog).getByRole('button', { name: /Importez une photo/ }))
    await userEvent.selectOptions(within(dialog).getByRole('combobox', { name: 'Genre' }), 'female')
    await userEvent.type(within(dialog).getByRole('spinbutton', { name: 'Âge' }), '17')
    await userEvent.click(within(dialog).getByRole('checkbox', { name: /J’ai l’accord/ }))
    expect(submit).toBeDisabled() // mineure
    await userEvent.type(within(dialog).getByRole('spinbutton', { name: 'Âge' }), '{backspace}8')
    expect(submit).toBeEnabled()
    await userEvent.click(within(dialog).getByRole('checkbox', { name: /J’ai l’accord/ }))
    expect(submit).toBeDisabled()
    await userEvent.click(within(dialog).getByRole('checkbox', { name: /J’ai l’accord/ }))
    await userEvent.click(submit)
    await screen.findByRole('dialog', { name: 'Création de la fiche complète' })
    expect(posted('/api/talents')).toEqual([
      {
        gender: 'female',
        age: 18,
        project_id: PROJECT_ID,
        model_id: 'edit-fin',
        photo_id: 'photo-1',
        consent: true,
      },
    ])
  })
})

describe('étape Références', () => {
  beforeEach(() => {
    projects = new FakeProjects([makeProject(3)])
  })

  const open = async () => {
    renderAt(`/projets/${PROJECT_ID}/references`)
    return screen.findByRole('region', { name: 'Personnage' })
  }
  const posted = (end: string) =>
    calls.find(({ path, method }) => method === 'POST' && path.endsWith(end))?.body

  it('montre les quatre fiches et leur état, puis approuve un bloc', async () => {
    const character = await open()
    expect(within(character).getByText('À approuver')).toBeVisible()
    expect(within(character).getByRole('link', { name: /Aïcha K\., en grand/ })).toHaveAttribute(
      'href',
      SHEET.url,
    )
    expect(within(character).getByText(/Seed verrouillée · 120731/)).toBeVisible()
    const todo = screen.getByRole('list', { name: 'À faire' })
    expect(within(todo).getByText('Produit').closest('li')).toHaveTextContent(': fait')
    expect(within(todo).getByText('Taille').closest('li')).not.toHaveTextContent(': fait')
    expect(screen.getByRole('button', { name: 'Approuver : Décor' })).toBeDisabled()

    await userEvent.click(screen.getByRole('button', { name: 'Approuver : Personnage' }))
    expect(await screen.findByRole('button', { name: /Personnage : approuvé/ })).toBeVisible()
    expect(calls.some(({ path }) => path.endsWith('/refs/character/approve'))).toBe(true)
  })

  it('régénère la fiche du produit au prix du modèle choisi', async () => {
    await open()
    const product = screen.getByRole('region', { name: 'Produit' })
    const model = await within(product).findByRole<HTMLOptionElement>('option', { name: /crédit/ })
    const price = model.textContent.split(' · ').at(-1) ?? ''
    await userEvent.click(within(product).getByRole('button', { name: `Régénérer · ${price}` }))
    await waitFor(() => {
      expect(posted('/refs/product/generate')).toEqual({ model_id: model.value })
    })
  })

  it('change la tenue pour cette vidéo seulement', async () => {
    const character = await open()
    await userEvent.click(within(character).getByRole('button', { name: 'Changer la tenue' }))
    const create = await within(character).findByRole('button', { name: /Créer la fiche · / })
    expect(create).toBeDisabled()
    await userEvent.type(within(character).getByLabelText('Nouvelle tenue'), 'Robe wax bleue')
    await userEvent.click(create)
    await waitFor(() => {
      expect(posted('/refs/character/host/generate')).toMatchObject({ outfit: 'Robe wax bleue' })
    })
  })

  it('un talent sans fiche : on la crée dans le projet', async () => {
    refs.characters = refs.characters.map((item) => ({ ...item, sheet: null }))
    const character = await open()
    expect(within(character).getByText('À générer')).toBeVisible()
    await userEvent.click(await within(character).findByRole('button', { name: /Créer la fiche/ }))
    await waitFor(() => {
      expect(posted('/refs/character/host/generate')).not.toHaveProperty('outfit')
    })
  })

  it('la taille ne demande aucune mesure : l’IA l’estime d’après la photo', async () => {
    await open()
    const locked = screen.getByRole('region', { name: 'Taille' })
    expect(within(locked).getByText('Approuvez d’abord « Personnage ».')).toBeVisible()
    expect(await within(locked).findByRole('button', { name: /Créer la fiche · / })).toBeDisabled()
    cleanup()

    refs.scale.blocker = null
    await open()
    const scale = screen.getByRole('region', { name: 'Taille' })
    expect(within(scale).queryByRole('textbox')).toBeNull()
    expect(within(scale).getByText(/estime sa taille/)).toBeVisible()
    await userEvent.click(await within(scale).findByRole('button', { name: /Créer la fiche · / }))
    await waitFor(() => {
      expect(posted('/refs/scale/generate')).toHaveProperty('model_id')
    })
  })

  it('image en retard : on attend, sans rien demander au client', async () => {
    const late = job({
      id: 'job-retard',
      kind: 'refs.product',
      status: 'running',
      progress: 90,
      progress_message: 'C’est prêt, le fichier arrive. Vous pouvez quitter cette page.',
    })
    refs.jobs = [{ kind: 'refs.product', position: null, job: late }]
    await open()
    const product = screen.getByRole('region', { name: 'Produit' })
    expect(within(product).getByText(/le fichier arrive/)).toBeVisible()
    expect(await within(product).findByRole('button', { name: /Régénérer/ })).toBeDisabled()
    expect(within(product).queryByRole('button', { name: /Récupérer/ })).toBeNull()
  })

  it('propose des lieux, puis crée la fiche de celui que le client choisit', async () => {
    await open()
    const set = screen.getByRole('region', { name: 'Décor' })
    expect(within(set).queryByRole('radio')).toBeNull()
    await userEvent.click(within(set).getByRole('button', { name: 'Proposer des lieux · gratuit' }))
    // Les propositions arrivent quand la tâche est finie.
    const places = await within(set).findAllByRole('radio')
    expect(places).toHaveLength(3)
    // Une seule fiche par vidéo.
    const create = within(set).getByRole('button', { name: /Créer la fiche/ })
    expect(create).toBeDisabled()
    await userEvent.click(places[2] as HTMLElement)
    await waitFor(() => {
      expect(create).toBeEnabled()
    })
    await userEvent.click(create)
    await waitFor(() => {
      expect(posted('/refs/sets/0/generate')).toMatchObject({ place: 2 })
    })

    // La tenue qui va avec ce lieu est proposée toute seule ; la fiche, payante, attend le client.
    const character = screen.getByRole('region', { name: 'Personnage' })
    expect(await within(character).findByText('Maillot vert, short blanc')).toBeVisible()
    expect(posted('/refs/character/host/generate')).toBeUndefined()
    await userEvent.click(within(character).getByRole('button', { name: 'Utiliser cette tenue' }))
    expect(within(character).getByLabelText('Nouvelle tenue')).toHaveValue(
      'Maillot vert, short blanc',
    )
    await userEvent.click(within(character).getByRole('button', { name: /Créer la fiche · / }))
    await waitFor(() => {
      expect(posted('/refs/character/host/generate')).toMatchObject({
        outfit: 'Maillot vert, short blanc',
      })
    })
  })

  it('le décor vient avant la tenue, qui en dépend', async () => {
    const character = await open()
    const titles = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)
    const order = titles.filter((t) => /^(Produit|Décor|Personnage|Taille)$/.test(t))
    expect(order).toEqual(['Produit', 'Décor', 'Personnage', 'Taille'])
    expect(within(character).getByText(/Choisissez d’abord le décor/)).toBeVisible()
    expect(within(character).getByRole('button', { name: /Proposer une tenue/ })).toBeDisabled()
  })
})
