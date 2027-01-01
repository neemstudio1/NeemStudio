import type { Session } from '@supabase/supabase-js'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { routes } from '@/app/routes'
import { Toaster } from '@/components/ui/Toast'
import { AuthContext } from '@/features/auth/useAuth'
import type { AiModel, VideoQuality } from '@/features/catalog/api'
import { catalogReply } from '@/features/catalog/fixtures'
import type { Job } from '@/features/jobs/api'
import { FakeProjects, makeProject, PROJECT_ID } from '@/features/projects/fixtures'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

import type { Shot, ShotChanges, Storyboard } from './api'

const WORKSPACE = '11111111-0000-4000-8000-000000000000'
const STEP_URL = `/projets/${PROJECT_ID}/storyboard`
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

/** Crédits la seconde de chaque modèle, par qualité. */
const RATES: Record<string, Partial<Record<VideoQuality, number>>> = {
  Gemini: { '360p': 1, '720p': 3 },
  Seedance: { '720p': 6 },
}
const models = (quality: string | null, durations: number[]): AiModel[] =>
  Object.entries(RATES)
    .flatMap(([name, rates]) => {
      const rate = rates[quality as VideoQuality]
      return rate === undefined ? [] : [{ name, rate }]
    })
    .sort((a, b) => b.rate - a.rate)
    .map(({ name, rate }) => ({
      id: `${name}-${quality ?? ''}`,
      name,
      provider: name,
      kind: 'video_ref',
      pricing_unit: 'per_second',
      credits: rate,
      quality: quality as VideoQuality,
      durations_s: [3, 4, 5, 6],
      duration_credits: rate * durations.reduce((sum, d) => sum + d, 0),
      badge: null,
      is_default: name === 'Gemini',
    }))

function shot(id: string, changes: Partial<Shot> = {}): Shot {
  return {
    id,
    position: 0,
    title: `Titre ${id}`,
    part: 'Body',
    speaker: 'Créatrice UGC',
    text: `Texte ${id}.`,
    duration_s: 4,
    needed_s: 1,
    camera: 'Plan moyen',
    angle: 'eye_level',
    characters: ['host'],
    shows_product: false,
    prompt: `Prompt ${id}`,
    is_custom_prompt: false,
    full_prompt: `Vidéo complète ${id}`,
    voice: 'Tony',
    too_long: false,
    model: { id: 'Gemini-720p', name: 'Gemini', is_available: true },
    credits: 12,
    approved: false,
    ...changes,
  }
}

let projects: FakeProjects
let board: Storyboard
let calls: { method: string; path: string; body: unknown }[]

/** Recalcule ce que le serveur calcule : positions, prix, total, approbations. */
function settle(changes: Partial<Storyboard>, notices: string[] = []): Response {
  const next = { ...board, ...changes }
  const shots = next.shots.map((item, position) => ({
    ...item,
    position,
    credits: (RATES[item.model.name]?.[next.quality] ?? 0) * item.duration_s,
  }))
  const video = shots.reduce((sum, item) => sum + item.credits, 0)
  board = {
    ...next,
    shots,
    duration_s: shots.reduce((sum, item) => sum + item.duration_s, 0),
    approved: shots.filter(({ approved }) => approved).length,
    estimate: { video, voice: 1, lipsync: 0, assembly: 2, total: video + 3 },
    notices,
  }
  return json(board)
}

const withModel = (item: Shot, id: string): Shot => ({
  ...item,
  model: { id, name: id.split('-')[0] ?? '', is_available: true },
  approved: false,
})

function boardReply(path: string, init: RequestInit = {}): Response | undefined {
  const method = init.method ?? 'GET'
  const body: unknown = typeof init.body === 'string' ? JSON.parse(init.body) : undefined
  const url = new URL(path, 'http://test')
  if (url.pathname === '/api/catalog/models' && url.searchParams.get('kind') === 'video_ref') {
    return json(
      models(url.searchParams.get('quality'), url.searchParams.getAll('duration_s').map(Number)),
    )
  }
  const base = `/api/projects/${PROJECT_ID}`
  if (url.pathname === base && method === 'PATCH') {
    const { video_quality } = body as { video_quality?: VideoQuality }
    if (!video_quality) return undefined
    calls.push({ method, path, body })
    settle({
      quality: video_quality,
      shots: board.shots.map((item) => withModel(item, `Gemini-${video_quality}`)),
    })
    const project = projects.projects[0]
    if (!project) return undefined
    projects.projects[0] = { ...project, video_quality }
    return json({ ...projects.projects[0], notices: ['Seedance n’existe pas en 360p'] })
  }
  if (url.pathname === `${base}/refs`) {
    const scale = { sheet: null, blocker: null, outdated: false, sentence: null }
    return json({ blocks: [], characters: [], product: null, scale, sets: [], jobs: [] })
  }
  const isShot = url.pathname.startsWith('/api/shots/')
  if (!isShot && !url.pathname.startsWith(`${base}/shots`)) return undefined
  if (method !== 'GET') calls.push({ method, path, body })
  if (isShot) {
    const [id, action] = url.pathname.split('/').slice(3)
    if (method === 'DELETE') return settle({ shots: board.shots.filter((s) => s.id !== id) })
    const { model_id, prompt, ...changes } = (body ?? {}) as ShotChanges
    return settle({
      shots: board.shots.map((item) => {
        if (item.id !== id) return item
        if (action === 'approve') return { ...item, approved: true }
        const next = { ...item, ...changes, approved: false }
        if (prompt) Object.assign(next, { prompt, is_custom_prompt: true })
        return model_id ? withModel(next, model_id) : next
      }),
    })
  }
  switch (url.pathname.split('/').at(-1)) {
    case 'reorder': {
      const { ids } = body as { ids: string[] }
      return settle({ shots: ids.flatMap((id) => board.shots.filter((s) => s.id === id)) })
    }
    case 'model': {
      const { model_id } = body as { model_id: string }
      return settle({ shots: board.shots.map((item) => withModel(item, model_id)) })
    }
    case 'approve-all':
      return settle({ shots: board.shots.map((item) => ({ ...item, approved: true })) })
    case 'breakdown': {
      const job = { id: 'j1', kind: 'storyboard.breakdown', status: 'pending', progress: 0 } as Job
      board = { ...board, breakdown: { ...board.breakdown, job } }
      return json(job, 202)
    }
  }
  if (method === 'POST') {
    const { after_position } = body as { after_position: number }
    const shots = [...board.shots]
    shots.splice(after_position + 1, 0, shot('neuf', { text: '', title: 'Nouveau plan' }))
    return settle({ shots })
  }
  return json(board)
}

function renderAt(path = STEP_URL) {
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

let role: string

beforeEach(() => {
  role = 'creative'
  calls = []
  projects = new FakeProjects([makeProject(4, { video_quality: '720p' })])
  board = {
    shots: [],
    duration_s: 0,
    approved: 0,
    quality: '720p',
    roles: [{ key: 'host', label: 'Créatrice UGC' }],
    has_product: true,
    setting: 'Terrain de quartier, Cotonou',
    sheets: [
      {
        kind: 'character',
        label: 'Aïcha',
        role: 'host',
        url: 'https://img/aicha.webp',
        thumbnail_url: null,
      },
      {
        kind: 'product',
        label: 'Protège-tibias',
        role: null,
        url: 'https://img/produit.webp',
        thumbnail_url: null,
      },
    ],
    estimate: { video: 0, voice: 0, lipsync: 0, assembly: 0, total: 0 },
    breakdown: {
      needed: false,
      on_validate: false,
      videos: 3,
      outdated: false,
      credits: 1,
      model: 'Gemini 2.5 Flash',
      job: null,
    },
    notices: [],
  }
  settle({
    shots: [
      shot('a', { part: 'Hook' }),
      shot('b', { characters: [], shows_product: true }),
      shot('c', { part: 'CTA', speaker: null, duration_s: 5 }),
    ],
  })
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
    const reply =
      boardReply(path, init) ??
      catalogReply(path) ??
      projects.reply(path, init) ??
      (path === '/api/me' ? json(me) : json([]))
    return Promise.resolve(reply)
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

const film = () => within(screen.getByRole('region', { name: 'Tous les plans' }))
const card = (name: RegExp) => film().getByRole('button', { name })
const current = () => film().getByRole('button', { current: true })
const pick = (name: string) => screen.findByRole('combobox', { name })

describe('étape Storyboard', () => {
  it('montre le premier plan, son image, son texte et le prix de la vidéo', async () => {
    renderAt()
    expect(await screen.findByLabelText('Réplique de Créatrice UGC')).toHaveValue('Texte a.')
    expect(screen.getByRole('img', { name: 'Fiche de référence : Aïcha' })).toBeInTheDocument()
    expect(screen.getByText('0/3 plans approuvés')).toBeInTheDocument()
    expect(screen.getByText(/Terrain de quartier, Cotonou/)).toBeInTheDocument()
    // La voix est celle choisie au Casting.
    expect(screen.getByText(/Tony/)).toBeInTheDocument()
    expect(screen.getByText('Plan 01 · Hook')).toBeInTheDocument()
    // 13 s à 3 crédits, la voix et le montage.
    expect(screen.getByText('42 crédits')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Valider le storyboard/ })).toBeDisabled()

    // Sans personnage : la fiche du produit ; sans voix de personnage : « Texte / voix off ».
    await userEvent.click(card(/^Plan 02/))
    expect(screen.getByRole('img', { name: 'Fiche de référence : Protège-tibias' })).toBeVisible()
    await userEvent.click(card(/^Plan 03/))
    expect(screen.getByLabelText('Texte / voix off')).toHaveValue('Texte c.')
  })

  it('situe chaque vidéo dans la publicité, face à la durée visée', async () => {
    projects = new FakeProjects([makeProject(4, { video_quality: '720p', target_duration_s: 15 })])
    renderAt()
    const where = (text: string) => screen.getByText(`Dans la publicité : ${text}`)
    await screen.findByText('13 s au total')
    expect(film().getByText(/pour 15 s visées/)).toBeInTheDocument()
    expect(where('de 0 à 4 s, sur 13 s')).toBeInTheDocument()
    await userEvent.click(card(/^Plan 03/))
    expect(where('de 8 à 13 s, sur 13 s')).toBeInTheDocument()
    // Le déroulé, lui, repart de zéro à chaque vidéo.
    expect(screen.getByText(/pendant ces 5 s, comptées depuis le début/)).toBeInTheDocument()
  })

  it('les flèches du clavier changent de plan, sauf dans un champ', async () => {
    renderAt()
    const text = await screen.findByLabelText('Réplique de Créatrice UGC')
    await userEvent.keyboard('{ArrowRight}')
    expect(current()).toHaveAccessibleName(/^Plan 02/)
    await userEvent.keyboard('{ArrowRight}{ArrowRight}')
    expect(current()).toHaveAccessibleName(/^Plan 03/)
    await userEvent.keyboard('{ArrowLeft}{ArrowLeft}')
    expect(current()).toHaveAccessibleName(/^Plan 01/)
    expect(text).not.toBeInTheDocument()
    await userEvent.click(screen.getByLabelText('Réplique de Créatrice UGC'))
    await userEvent.keyboard('{ArrowRight}')
    expect(current()).toHaveAccessibleName(/^Plan 01/)
  })

  it('approuver chaque plan débloque la validation', async () => {
    renderAt()
    await userEvent.click(await screen.findByRole('button', { name: 'Approuver' }))
    expect(await screen.findByText('1/3 plans approuvés')).toBeInTheDocument()
    expect(card(/^Plan 01.*approuvé/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Tout approuver' }))
    const validate = screen.getByRole('button', { name: /Valider le storyboard/ })
    await waitFor(() => {
      expect(validate).toBeEnabled()
    })
    await userEvent.click(validate)
    expect(await screen.findByRole('heading', { name: 'Génération', level: 1 })).toBeInTheDocument()
  })

  it('modifier le texte puis approuver : le texte est enregistré d’abord', async () => {
    renderAt()
    const text = await screen.findByLabelText('Réplique de Créatrice UGC')
    await userEvent.clear(text)
    await userEvent.type(text, 'Une autre accroche')
    await userEvent.click(screen.getByRole('button', { name: 'Approuver' }))
    await screen.findByText('1/3 plans approuvés')
    expect(calls).toEqual([
      { method: 'PATCH', path: '/api/shots/a', body: { text: 'Une autre accroche' } },
      { method: 'POST', path: '/api/shots/a/approve', body: undefined },
    ])
    expect(board.shots[0]).toMatchObject({ text: 'Une autre accroche', approved: true })
  })

  it('changer le modèle d’un plan met à jour son prix et le total', async () => {
    renderAt()
    const picker = await pick('Modèle vidéo du plan')
    await within(picker).findByRole('option', { name: 'Seedance · 24 crédits' })
    // Seulement les modèles de la qualité du projet, avec le prix pour la durée du plan.
    expect(
      within(picker)
        .getAllByRole('option')
        .map((o) => o.textContent),
    ).toEqual(['Seedance · 24 crédits', 'Gemini · 12 crédits'])
    await userEvent.selectOptions(picker, 'Seedance-720p')
    expect(await screen.findByText('54 crédits')).toBeInTheDocument()
    expect(
      within(screen.getByRole('complementary', { name: 'Assistant IA' })).getByText('24 crédits'),
    ).toBeInTheDocument()

    // En haut : « plusieurs modèles », puis le même pour tous.
    const all = await pick('Modèle pour toute la vidéo')
    expect(all).toHaveValue('')
    await userEvent.selectOptions(all, 'Seedance-720p')
    expect(await screen.findByText('81 crédits')).toBeInTheDocument()
    expect(board.shots.every(({ model }) => model.name === 'Seedance')).toBe(true)
  })

  it('changer la qualité met à jour les plans et signale ce qui change', async () => {
    renderAt()
    await screen.findByRole('option', { name: '360p' })
    await userEvent.selectOptions(await pick('Qualité de la vidéo'), '360p')
    expect(await screen.findByText('16 crédits')).toBeInTheDocument()
    expect(screen.getByText('Seedance n’existe pas en 360p')).toBeInTheDocument()
    const picker = await pick('Modèle vidéo du plan')
    await waitFor(() => {
      expect(picker).toHaveValue('Gemini-360p')
    })
  })

  it('une qualité que plus aucun modèle ne fait reste affichée, à changer', async () => {
    board = { ...board, quality: '480p' }
    renderAt()
    const quality = await pick('Qualité de la vidéo')
    await within(quality).findByRole('option', { name: '720p' })
    expect(quality).toHaveValue('480p')
    await userEvent.selectOptions(quality, '720p')
    await waitFor(() => {
      expect(calls.at(-1)?.body).toEqual({ video_quality: '720p' })
    })
  })

  it('insérer, supprimer et déplacer un plan', async () => {
    renderAt()
    await userEvent.click(
      await screen.findByRole('button', { name: 'Insérer un plan après Plan 01' }),
    )
    // Le nouveau plan est ouvert, prêt à être rempli.
    expect(await screen.findByRole('heading', { name: 'Nouveau plan' })).toBeInTheDocument()
    expect(current()).toHaveAccessibleName(/^Plan 02, Nouveau plan/)

    await userEvent.click(screen.getByRole('button', { name: 'Supprimer' }))
    await userEvent.click(await screen.findByRole('button', { name: 'Supprimer le plan' }))
    await waitFor(() => {
      expect(film().queryByRole('button', { name: /Nouveau plan/ })).not.toBeInTheDocument()
    })
    // Le plan qui a pris sa place est affiché.
    expect(current()).toHaveAccessibleName(/^Plan 02, Titre b/)
    expect(calls.map(({ method }) => method)).toEqual(['POST', 'DELETE'])
  })

  it('angle, durée, produit et prompt s’enregistrent', async () => {
    renderAt()
    await userEvent.click(await screen.findByRole('radio', { name: /Contre-plongée/ }))
    await userEvent.click(screen.getByRole('switch', { name: 'Produit dans le plan' }))
    const duration = await pick('Durée du plan')
    await within(duration).findByRole('option', { name: '6 s' })
    await waitFor(() => {
      expect(within(duration).getAllByRole('option')).toHaveLength(4)
    })
    await userEvent.selectOptions(duration, '6')
    const prompt = screen.getByLabelText('Déroulé de la vidéo')
    await userEvent.clear(prompt)
    await userEvent.type(prompt, 'Gros plan')
    await userEvent.tab()
    await waitFor(() => {
      expect(calls).toHaveLength(4)
    })
    expect(calls.map(({ body }) => body)).toEqual([
      { angle: 'low' },
      { shows_product: true },
      { duration_s: 6 },
      { prompt: 'Gros plan' },
    ])
  })

  it('un texte trop long pour la durée du plan est signalé', async () => {
    settle({ shots: [shot('a', { needed_s: 9 })] })
    renderAt()
    expect(await screen.findByText(/Il faut environ 9 s pour le dire/)).toBeInTheDocument()
  })

  it('une partie plus longue que son modèle garde sa durée, et on le dit', async () => {
    settle({ shots: [shot('a', { needed_s: 20, duration_s: 20, too_long: true })] })
    renderAt()
    expect(await screen.findByText(/choisissez un modèle plus/)).toBeInTheDocument()
    const duration = await pick('Durée du plan')
    await within(duration).findByRole('option', { name: '6 s' })
    expect(duration).toHaveValue('20')
  })

  it('montre le prompt complet envoyé au modèle vidéo', async () => {
    renderAt()
    await userEvent.click(await screen.findByRole('button', { name: 'Voir le prompt complet' }))
    const dialog = await screen.findByRole('dialog', { name: 'Prompt complet · Plan 01' })
    expect(within(dialog).getByText('Vidéo complète a')).toBeInTheDocument()
  })

  it('références changées depuis : propose de refaire les plans', async () => {
    settle({ breakdown: { ...board.breakdown, outdated: true } })
    renderAt()
    expect(await screen.findByText(/le décor a changé depuis/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Refaire en 3 vidéos · 1 crédit' }))
    // Les plans actuels seront remplacés : on le confirme.
    await userEvent.click(await screen.findByRole('button', { name: 'Refaire · 1 crédit' }))
    expect(await screen.findByText('L’IA prépare vos vidéos')).toBeInTheDocument()
    expect(calls.at(-1)?.body).toEqual({ replace: true })
  })

  it('sans plans, leur préparation se lance une seule fois', async () => {
    settle({ shots: [], breakdown: { ...board.breakdown, needed: true } })
    renderAt()
    expect(await screen.findByText('L’IA prépare vos vidéos')).toBeInTheDocument()
    expect(calls).toEqual([
      {
        method: 'POST',
        path: `/api/projects/${PROJECT_ID}/shots/breakdown`,
        body: { replace: false },
      },
    ])
  })

  it('une préparation échouée ne se relance pas tout seul', async () => {
    const job = { id: 'j0', status: 'failed', error_message: 'Panne de l’IA.' } as Job
    settle({ shots: [], breakdown: { ...board.breakdown, needed: true, job } })
    renderAt()
    expect(await screen.findByText('Panne de l’IA.')).toBeInTheDocument()
    expect(calls).toEqual([])
    await userEvent.click(screen.getByRole('button', { name: 'Préparer les plans · 1 crédit' }))
    expect(await screen.findByText('L’IA prépare vos vidéos')).toBeInTheDocument()
  })

  it('un lecteur voit les plans sans pouvoir les changer', async () => {
    role = 'client_viewer'
    renderAt()
    expect(await screen.findByLabelText('Réplique de Créatrice UGC')).toHaveAttribute('readonly')
    expect(screen.queryByRole('button', { name: 'Approuver' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Insérer un plan/ })).not.toBeInTheDocument()
    expect(await pick('Modèle vidéo du plan')).toBeDisabled()
  })
})

it('étape Références : le bouton de validation annonce le prix des plans', async () => {
  projects = new FakeProjects([makeProject(3)])
  settle({ shots: [], breakdown: { ...board.breakdown, needed: true, on_validate: true } })
  renderAt(`/projets/${PROJECT_ID}/references`)
  expect(
    await screen.findByRole('button', { name: /Valider les références · 1 crédit/ }),
  ).toBeInTheDocument()
})
