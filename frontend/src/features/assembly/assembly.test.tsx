import type { Session } from '@supabase/supabase-js'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { routes } from '@/app/routes'
import { Toaster } from '@/components/ui/Toast'
import { AuthContext } from '@/features/auth/useAuth'
import { catalogReply } from '@/features/catalog/fixtures'
import { FakeProjects, makeProject, PROJECT_ID } from '@/features/projects/fixtures'
import { makeTrack } from '@/features/music/fixtures'
import type { Track } from '@/features/music/api'
import type { StepData } from '@/features/projects/api'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'
import { clock } from '@/lib/clock'

import { makeRender, makeMontage } from './fixtures'

const WORKSPACE = '11111111-0000-4000-8000-000000000000'
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

let projects: FakeProjects
let client: QueryClient
let role: string
let refusal: Response | null
let exported: number
let downloads: string[]
let tracks: Track[]
/** Musiques envoyées au chemin rapide. */
let quick: (string | null)[]
let imported: unknown[]

/** Réglages déjà enregistrés de l'étape ; par défaut, le montage complet. */
function saved(data: StepData, status: 'todo' | 'done' = 'todo') {
  const step = projects.projects[0]?.steps.at(-1)
  if (step) Object.assign(step, { data, status })
}

function open() {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const session = { access_token: 'jeton', user: { id: 'u1', email: 'a@b.c' } } as Session
  const router = createMemoryRouter(routes, {
    initialEntries: [`/projets/${PROJECT_ID}/apercu`],
  })
  render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={{ session, signOut: () => Promise.resolve() }}>
        <RouterProvider router={router} />
        <Toaster />
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
  return router
}

/** jsdom ne lit pas les vidéos : le temps avance à la main. */
const videos = () => [...document.querySelectorAll('video')]

beforeEach(() => {
  projects = new FakeProjects([makeProject(6)])
  saved({ path: 'editor' })
  tracks = [
    makeTrack('soleil'),
    makeTrack('douceur', { title: 'Acoustique douceur', mood: 'emotion' }),
  ]
  quick = []
  imported = []
  role = 'creative'
  refusal = null
  exported = 0
  downloads = []
  useActiveWorkspaceStore.setState({ workspaceId: WORKSPACE })
  window.scrollTo = () => undefined
  HTMLElement.prototype.setPointerCapture = () => undefined
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue()
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockReturnValue()
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    downloads.push(this.download)
  })
  URL.createObjectURL = () => 'blob:fichier'
  URL.revokeObjectURL = () => undefined
  vi.stubGlobal('fetch', (path: string, init?: RequestInit) => {
    const url = new URL(path, 'http://test')
    if (url.hostname === 'stockage') return Promise.resolve(new Response('mp4'))
    if (url.pathname.endsWith('/subtitles')) return Promise.resolve(new Response('1\n'))
    if (url.pathname.endsWith('/render')) {
      exported += 1
      if (refusal) return Promise.resolve(refusal)
      const running = makeRender('e1', { media_id: null })
      running.job = {
        ...running.job,
        status: 'running',
        progress: 40,
        progress_message: 'Assemblage des vidéos…',
      }
      projects.montage = { ...projects.montage, renders: [running] }
      return Promise.resolve(json(projects.montage, 202))
    }
    if (url.pathname.endsWith('/quick-render')) {
      const { music_id } = JSON.parse(init?.body as string) as { music_id: string | null }
      quick.push(music_id)
      if (refusal) return Promise.resolve(refusal)
      const title = tracks.find(({ id }) => id === music_id)?.title
      const running = makeRender('e1', { media_id: null })
      running.job = { ...running.job, status: 'running', progress: 40 }
      projects.montage = {
        ...projects.montage,
        settings: {
          ...projects.montage.settings,
          music: music_id && title ? { id: music_id, title } : null,
        },
        renders: [running],
      }
      saved({ path: 'quick', music_id, music_volume: null })
      return Promise.resolve(json(projects.montage, 202))
    }
    if (url.pathname.startsWith('/api/music')) {
      if (init?.method === 'DELETE') {
        tracks = tracks.filter(({ id }) => !url.pathname.endsWith(id))
        return Promise.resolve(new Response(null, { status: 204 }))
      }
      if (init?.method === 'POST') {
        const body = JSON.parse(init.body as string) as { title: string }
        imported.push(body)
        const mine = makeTrack('mienne', { title: body.title, mood: null, is_imported: true })
        tracks = [mine, ...tracks]
        return Promise.resolve(json(mine, 201))
      }
      return Promise.resolve(json(tracks))
    }
    if (url.pathname === '/api/media')
      return Promise.resolve(
        json(
          (url.searchParams.get('ids') ?? '').split(',').map((id) => ({
            id,
            kind: /^(voix|musique)/.test(id) ? 'audio' : 'video',
            status: 'ready',
            original_name: id === 'musique' ? 'Afrobeat.mp3' : null,
            width: 480,
            height: 854,
            duration_ms: 9000,
            size_bytes: 5_000_000,
            url: `https://stockage/${id}`,
            thumbnail_url: `https://stockage/${id}.webp`,
            urls_expire_at: null,
          })),
        ),
      )
    const me = {
      id: 'u1',
      email: 'a@b.c',
      display_name: 'Aïcha',
      avatar_url: null,
      is_platform_admin: false,
      workspaces: [{ id: WORKSPACE, name: 'Lumi Skin', kind: 'brand', role }],
    }
    return Promise.resolve(
      catalogReply(path) ??
        projects.reply(path, init) ??
        json(url.pathname === '/api/me' ? me : []),
    )
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

/** Choisit un bloc de la ligne de temps. */
const pick = async (name: string) => {
  await userEvent.click(await screen.findByRole('button', { name }))
}
const lastSave = async (data: StepData) => {
  await waitFor(
    () => {
      expect(projects.saves().at(-1)).toEqual({ path: 'editor', ...data })
    },
    { timeout: 3000 },
  )
}
const HOOK = 'Hook · Titre 1'
const BODY = 'Body · Titre 2'
const CTA = 'CTA · Titre 3'

const slider = () => screen.findByRole('slider', { name: 'Position dans la vidéo' })
/** jsdom ne connaît pas encore les gestes de la souris en entier. */
function pointer(type: string, clientX: number, clientY: number) {
  return new MouseEvent(type, { bubbles: true, clientX, clientY })
}
const goTo = async (ms: number) => {
  fireEvent.change(await slider(), { target: { value: String(ms) } })
}

describe('aperçu du montage', () => {
  it('montre le bon plan, son sous-titre et le bandeau', async () => {
    open()
    expect(await screen.findByTestId('sous-titre')).toHaveTextContent('Stop aux bleus.')
    expect(screen.queryByTestId('bandeau')).not.toBeInTheDocument()

    await goTo(2500) // après la voix
    expect(screen.queryByTestId('sous-titre')).not.toBeInTheDocument()

    await goTo(6500)
    expect(screen.getByTestId('sous-titre')).toHaveTextContent('Essayez-les.')
    expect(screen.getByTestId('bandeau')).toHaveTextContent('Commander')
    await waitFor(() => {
      expect(videos()).toHaveLength(3)
    })
    expect(videos().map((video) => video.getAttribute('aria-hidden'))).toEqual([
      'true',
      'true',
      'false',
    ])
    expect(screen.getByText(/0:07 \/ 0:09/)).toBeVisible()
  })

  it('enchaîne les plans, puis s’arrête à la fin', async () => {
    open()
    await waitFor(() => {
      expect(videos()).toHaveLength(3)
    })
    await userEvent.click(screen.getByRole('button', { name: 'Lecture' }))
    for (const [position, next] of ['Ils sont légers.', 'Essayez-les.'].entries()) {
      const video = videos()[position]
      if (!video) throw new Error('vidéo absente')
      video.currentTime = 3
      expect(await screen.findByTestId('sous-titre')).toBeVisible()
      await waitFor(() => {
        expect(screen.getByTestId('sous-titre')).toHaveTextContent(next)
      })
    }
    const last = videos()[2]
    if (last) last.currentTime = 3
    expect(await screen.findByRole('button', { name: 'Lecture' })).toBeVisible()
    expect(await slider()).toHaveValue('9000')
  })

  it('choisir un plan dans la ligne de temps y amène la lecture', async () => {
    open()
    await pick(`Vidéo, ${BODY}`)
    expect(await slider()).toHaveValue('3000')
    expect(screen.getByTestId('sous-titre')).toHaveTextContent('Ils sont légers.')
  })

  it('appuyer n’importe où dans la ligne de temps y amène la lecture, et glisser la déplace', async () => {
    open()
    const bar = await slider()
    const lanes = bar.parentElement?.lastElementChild
    if (!lanes) throw new Error('pistes absentes')
    lanes.getBoundingClientRect = () => new DOMRect(100, 0, 900, 200)
    const voice = screen.getByRole('button', { name: `Voix, ${BODY}` })
    fireEvent(voice, pointer('pointerdown', 500, 150))
    expect(bar).toHaveValue('4000')
    fireEvent(voice, pointer('pointermove', 850, 150))
    expect(bar).toHaveValue('7500')
    fireEvent(voice, pointer('pointermove', 5000, 150)) // jamais après la fin
    expect(bar).toHaveValue('9000')
    fireEvent(voice, pointer('pointerup', 5000, 150))
    fireEvent(voice, pointer('pointermove', 300, 150)) // relâché
    expect(bar).toHaveValue('9000')
    // Le nom des pistes ne déplace rien.
    fireEvent(voice, pointer('pointerdown', 20, 150))
    expect(bar).toHaveValue('9000')

    // Un simple clic choisit aussi le bloc, sans quitter l'endroit touché.
    fireEvent(voice, pointer('pointerdown', 550, 150))
    fireEvent(voice, pointer('pointerup', 550, 150))
    fireEvent.click(voice)
    expect(bar).toHaveValue('4500')
    expect(screen.getByRole('region', { name: 'Voix' })).toBeVisible()
  })

  it('se regarde en plein écran, sans rien pouvoir changer', async () => {
    open()
    await pick(`Voix, ${HOOK}`)
    await userEvent.click(screen.getByRole('button', { name: 'Voir en plein écran' }))
    expect(screen.getByTestId('lecteur')).toHaveClass('fixed')
    expect(screen.queryByRole('button', { name: 'Sous-titres, à déplacer' })).toBeNull()
    fireEvent.change(screen.getByRole('slider', { name: 'Avancer dans la vidéo' }), {
      target: { value: '6500' },
    })
    expect(screen.getByTestId('sous-titre')).toHaveTextContent('Essayez-les.')
    // Toucher l'image, ou la barre d'espace, lit et arrête.
    await userEvent.click(screen.getByRole('group', { name: 'Aperçu de la vidéo' }))
    expect(screen.getByRole('button', { name: 'Pause' })).toBeVisible()
    fireEvent.keyDown(document.body, { key: ' ' })
    expect(screen.getByRole('button', { name: 'Lecture' })).toBeVisible()
    // La voix choisie derrière n'est pas supprimée.
    fireEvent.keyDown(document.body, { key: 'Delete' })
    fireEvent.keyDown(document.body, { key: 'Escape' })
    expect(screen.getByTestId('lecteur')).not.toHaveClass('fixed')
    expect(screen.getByRole('region', { name: 'Voix' })).toBeVisible()
    expect(projects.saves()).toEqual([])
  })

  it('montre les zones cachées par TikTok seulement en vertical', async () => {
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Zones cachées par TikTok' }))
    expect(screen.getByText('Caché par TikTok')).toBeInTheDocument()
  })

  it('écrit le temps', () => {
    expect([0, 7449, 20_100, 59_600, 75_000].map(clock)).toEqual([
      '0:00',
      '0:07',
      '0:20',
      '1:00',
      '1:15',
    ])
  })
})

describe('réglages', () => {
  it('le panneau ne montre que l’élément choisi', async () => {
    open()
    const panel = async (name: string) => within(await screen.findByRole('region', { name }))
    expect((await panel('Toute la vidéo')).getByText(/glissez les textes/)).toBeVisible()

    await pick(`Vidéo, ${BODY}`)
    expect((await panel('Vidéo')).getByText(BODY)).toBeVisible()
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()

    await pick(`Sous-titres, ${CTA}`)
    expect((await panel('Sous-titres')).getByText(CTA)).toBeVisible()
    expect(screen.getByRole('textbox', { name: 'Texte affiché' })).toHaveValue('Essayez-les.')
    // L'aperçu montre le sous-titre choisi.
    expect(screen.getByTestId('sous-titre')).toHaveTextContent('Essayez-les.')

    await pick(`Voix, ${HOOK}`)
    expect((await panel('Voix')).getByText('« Stop aux bleus. »')).toBeVisible()
    await pick('Bandeau')
    expect((await panel('Bandeau')).getByRole('textbox')).toHaveValue('Commander')
    expect(screen.getByRole('button', { name: 'Bandeau' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: `Voix, ${HOOK}` })).toHaveAttribute(
      'aria-pressed',
      'false',
    )
    await userEvent.keyboard('{Escape}')
    expect(await screen.findByRole('region', { name: 'Toute la vidéo' })).toBeVisible()
  })

  it('choisit un texte ou la vidéo en cliquant à l’écran', async () => {
    open()
    fireEvent.pointerDown(await screen.findByTestId('sous-titre'))
    expect(
      within(screen.getByRole('region', { name: 'Sous-titres' })).getByText(HOOK),
    ).toBeVisible()
    fireEvent.pointerDown(screen.getByRole('group', { name: 'Aperçu de la vidéo' }))
    expect(screen.getByRole('region', { name: 'Vidéo' })).toBeVisible()
  })

  it('glisse les sous-titres sur la vidéo, chacun à sa place', async () => {
    open()
    const frame = await screen.findByRole('group', { name: 'Aperçu de la vidéo' })
    frame.getBoundingClientRect = () => new DOMRect(0, 0, 300, 500)
    const drag = (text: HTMLElement, right: number, up: number) => {
      fireEvent(text, pointer('pointerdown', 100, 100))
      fireEvent(text, pointer('pointermove', 100 + right, 100 - up))
      // Pendant le geste : ce que TikTok cache.
      expect(screen.getByText('Caché par TikTok')).toBeInTheDocument()
      fireEvent(text, pointer('pointerup', 100 + right, 100 - up))
    }
    const text = () => screen.getByRole('button', { name: 'Sous-titres, à déplacer' })
    drag(text(), 3, 100) // presque au milieu : il s'y colle
    const high = { x: 0.5, bottom: 0.51 }
    expect(text()).toHaveStyle({ left: '50%', bottom: '51%' })
    await lastSave({ shots: { 'plan-1': { place: high } } })

    // Les autres passages n'ont pas bougé.
    await pick(`Sous-titres, ${BODY}`)
    expect(text()).toHaveStyle({ bottom: '31%' })
    drag(text(), -900, 900) // jamais hors de l'image
    const corner = { x: 0.25, bottom: 0.8 }
    await lastSave({ shots: { 'plan-1': { place: high }, 'plan-2': { place: corner } } })
    await userEvent.click(screen.getByRole('button', { name: 'Remettre à sa place' }))
    expect(text()).toHaveStyle({ bottom: '31%' })

    // Ou la même place partout, d'un clic.
    await pick(`Sous-titres, ${HOOK}`)
    const same = { name: 'Même place pour tous les passages' }
    await userEvent.click(screen.getByRole('button', same))
    expect(screen.queryByRole('button', same)).not.toBeInTheDocument()
    const everywhere = {
      'plan-1': { place: high },
      'plan-2': { place: high },
      'plan-3': { place: high },
    }
    await lastSave({ shots: everywhere })

    // Le bandeau aussi, et au clavier.
    await pick('Bandeau')
    const banner = screen.getByRole('button', { name: 'Bandeau, à déplacer' })
    fireEvent.keyDown(banner, { key: 'ArrowUp' })
    fireEvent.keyDown(banner, { key: 'ArrowLeft' })
    await lastSave({
      shots: everywhere,
      cta_place: { x: 0.49, bottom: 0.245 },
    })
  })

  it('change la forme, les couleurs et la taille du bandeau', async () => {
    open()
    await pick('Bandeau')
    const banner = () => screen.getByTestId('bandeau')
    expect(banner()).toHaveStyle({ background: '#ffffff', color: '#121216' })
    const background = within(screen.getByRole('group', { name: 'Couleur du fond' }))
    await userEvent.click(background.getByRole('button', { name: 'Bleu' }))
    // Le texte reste lisible tout seul.
    expect(banner()).toHaveStyle({ background: '#2563eb', color: '#ffffff' })
    await userEvent.click(screen.getByRole('button', { name: 'Carré' }))
    expect(banner()).toHaveStyle({ borderRadius: '0' })
    fireEvent.change(screen.getByLabelText('Couleur du texte : autre couleur'), {
      target: { value: '#00ffcc' },
    })
    fireEvent.change(screen.getByRole('slider', { name: 'Taille du bandeau' }), {
      target: { value: '130' },
    })
    expect(banner()).toHaveStyle({ color: '#00ffcc' })
    await lastSave({
      cta_look: { background: '#2563eb', shape: 'square', color: '#00ffcc', size: 130 },
    })
    await userEvent.click(screen.getByRole('button', { name: 'Sans fond' }))
    expect(screen.queryByRole('group', { name: 'Couleur du fond' })).not.toBeInTheDocument()
    expect(banner().style.background).toBe('')
  })

  it('règle la taille des sous-titres, chacun la sienne', async () => {
    open()
    const pick = async (name: string) => {
      await userEvent.click(await screen.findByRole('button', { name }))
    }
    const size = () => screen.getByRole('slider', { name: 'Taille des sous-titres' })
    const shown = () => parseFloat(screen.getByTestId('sous-titre').style.fontSize)
    await pick(`Sous-titres, ${HOOK}`)
    expect(size()).toHaveValue('100')
    const usual = shown()
    fireEvent.change(size(), { target: { value: '60' } })
    expect(shown()).toBeCloseTo(usual * 0.6)
    await lastSave({ shots: { 'plan-1': { text_size: 60 } } })
    expect(screen.queryByText(/remplit déjà la largeur/)).not.toBeInTheDocument()

    await pick(`Sous-titres, ${BODY}`)
    expect(size()).toHaveValue('100')
    expect(shown()).toBeCloseTo(usual)
    fireEvent.change(size(), { target: { value: '80' } })
    await lastSave({ shots: { 'plan-1': { text_size: 60 }, 'plan-2': { text_size: 80 } } })

    // Ou la même partout, d'un clic.
    const same = { name: 'Même taille pour tous les passages' }
    await userEvent.click(screen.getByRole('button', same))
    expect(screen.queryByRole('button', same)).not.toBeInTheDocument()
    const all = { text_size: 80 }
    await lastSave({ shots: { 'plan-1': all, 'plan-2': all, 'plan-3': all } })

    // Un long mot reste dans l'image : l'écran dit pourquoi le texte ne grandit plus.
    await pick('Sous-titres, CTA · Titre 3')
    fireEvent.change(size(), { target: { value: '200' } })
    expect(screen.getByText(/remplit déjà la largeur/)).toBeVisible()
    expect(shown()).toBeLessThan(usual * 2)
  })

  it('étire le bandeau par ses deux bouts, jusqu’à toute la vidéo', async () => {
    open()
    const start = await screen.findByRole('slider', { name: 'Début du bandeau' })
    const end = screen.getByRole('slider', { name: 'Fin du bandeau' })
    const lane = start.parentElement?.parentElement
    if (!lane) throw new Error('piste absente')
    lane.getBoundingClientRect = () => new DOMRect(0, 0, 900, 28)
    const pull = (handle: HTMLElement, from: number, to: number) => {
      fireEvent(handle, pointer('pointerdown', from, 10))
      fireEvent(handle, pointer('pointermove', to, 10))
      fireEvent(handle, pointer('pointerup', to, 10))
    }
    expect([start, end].map((s) => s.ariaValueNow ?? s.getAttribute('aria-valuenow'))).toEqual([
      '6000',
      '9000',
    ])
    pull(start, 600, 150)
    await lastSave({ cta_time: { start_ms: 1500, end_ms: null } })
    // L'aperçu montre le bout tiré, et le panneau ses réglages.
    expect(await slider()).toHaveValue('1500')
    expect(screen.getByTestId('bandeau')).toHaveTextContent('Commander')
    expect(screen.getByRole('region', { name: 'Bandeau' })).toBeVisible()

    // Il se colle aux vidéos, et ne dépasse ni l'autre bout, ni la vidéo.
    pull(end, 900, 604)
    await lastSave({ cta_time: { start_ms: 1500, end_ms: 6000 } })
    await goTo(6500)
    expect(screen.queryByTestId('bandeau')).not.toBeInTheDocument()
    pull(end, 600, 10)
    fireEvent.keyDown(end, { key: 'ArrowRight' })
    await lastSave({ cta_time: { start_ms: 1500, end_ms: 2100 } })

    const moment = within(screen.getByRole('group', { name: 'Moment du bandeau' }))
    await userEvent.click(moment.getByRole('button', { name: 'Toute la vidéo' }))
    await goTo(0)
    expect(screen.getByTestId('bandeau')).toBeInTheDocument()
    await lastSave({ cta_time: { start_ms: 0, end_ms: null } })
    // Revenu où il était : comme si rien n'avait changé.
    pull(start, 0, 598)
    await lastSave({ cta_time: null })
    expect(moment.getByRole('button', { name: 'À la fin' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('un simple clic ne déplace rien', async () => {
    open()
    const text = await screen.findByRole('button', { name: 'Sous-titres, à déplacer' })
    fireEvent(text, pointer('pointerdown', 100, 100))
    fireEvent(text, pointer('pointermove', 102, 101))
    fireEvent(text, pointer('pointerup', 102, 101))
    expect(screen.queryByRole('button', { name: 'Remettre à sa place' })).not.toBeInTheDocument()
    expect(projects.saves()).toEqual([])
  })

  it('corrige tout le texte d’un passage dans un seul champ, puis remet le texte dit', async () => {
    open()
    await pick(`Sous-titres, ${HOOK}`)
    const field = await screen.findByRole('textbox', { name: 'Texte affiché' })
    const fixed = (shown: string) =>
      lastSave({ captions: { 'plan-1': { said: 'Stop aux bleus.', shown } } })
    await userEvent.clear(field)
    await fixed('')
    await userEvent.type(field, 'Fini les bleus !')
    await fixed('Fini les bleus !')
    await userEvent.click(screen.getByRole('button', { name: 'Remettre le texte dit' }))
    expect(field).toHaveValue('Stop aux bleus.')
    await lastSave({ captions: {} })
  })

  it('choisit une police pour les sous-titres, et une autre pour le bandeau', async () => {
    open()
    await pick(`Sous-titres, ${CTA}`)
    await userEvent.click(screen.getByRole('button', { name: 'Police : Geist' }))
    await userEvent.type(screen.getByRole('searchbox', { name: 'Chercher une police' }), 'bebas n')
    await userEvent.click(screen.getByRole('button', { name: 'Bebas Neue' }))
    expect(screen.getByTestId('sous-titre').style.fontFamily).toMatch(/NEEM .*Geist/)
    expect(screen.getByTestId('bandeau').style.fontFamily).toBe('Geist, sans-serif')

    await pick('Bandeau')
    await userEvent.click(screen.getByRole('button', { name: 'Police : Geist' }))
    await userEvent.click(screen.getByRole('button', { name: 'Manuscrites' }))
    expect(screen.queryByRole('button', { name: 'Bebas Neue' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Pacifico' }))
    await lastSave({ subtitle_font: 'bebasneue', cta_look: { font: 'pacifico' } })
    // Revenir à celle de NEEM.
    await userEvent.click(screen.getByRole('button', { name: 'Manuscrites' }))
    await userEvent.click(screen.getByRole('button', { name: 'Geist' }))
    await lastSave({ subtitle_font: 'bebasneue', cta_look: { font: null } })
  })

  it('propose trois styles, visibles tout de suite', async () => {
    open()
    await goTo(900)
    const subtitle = screen.getByTestId('sous-titre')
    expect(within(subtitle).getByText('aux')).toHaveClass('text-[#ffc633]')
    await pick(`Sous-titres, ${HOOK}`)
    await userEvent.click(screen.getByRole('button', { name: 'Mot par mot' }))
    expect(screen.getByTestId('sous-titre')).toHaveTextContent(/^aux$/)
    await userEvent.click(screen.getByRole('button', { name: 'Discret, en bas' }))
    expect(screen.getByTestId('sous-titre')).toHaveTextContent('Stop aux bleus.')
    await lastSave({ subtitle_style: 'discreet_bottom' })
  })

  it('supprime les sous-titres d’un passage ou de toute la vidéo, et le bandeau', async () => {
    open()
    await pick(`Sous-titres, ${CTA}`)
    await userEvent.keyboard('{Delete}')
    expect(screen.queryByTestId('sous-titre')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: `Sous-titres, ${CTA}` })).toHaveTextContent(
      'Supprimés',
    )
    await lastSave({ shots: { 'plan-3': { subtitles: false } } })
    await userEvent.click(screen.getByRole('button', { name: 'Remettre les sous-titres' }))
    expect(screen.getByTestId('sous-titre')).toBeVisible()
    await userEvent.click(screen.getByRole('switch', { name: 'Sous-titres de toute la vidéo' }))
    expect(screen.queryByTestId('sous-titre')).not.toBeInTheDocument()

    await pick('Bandeau')
    await userEvent.click(screen.getByRole('switch', { name: 'Afficher le bandeau' }))
    expect(screen.queryByTestId('bandeau')).not.toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Texte du bandeau' })).not.toBeInTheDocument()
  })

  it('change de musique, règle son volume, la fait baisser ou non, puis la supprime', async () => {
    saved({ path: 'editor', music_id: 'soleil', music_volume: 50 })
    open()
    await pick('Musique')
    const section = await screen.findByRole('region', { name: 'Musique' })
    expect(await within(section).findByText('Afrobeats soleil')).toBeVisible()
    expect(within(section).getByText('50 %')).toBeVisible()
    const song = () => document.querySelector<HTMLAudioElement>('audio[loop]')
    // Le talent parle : 50 % × 0,35.
    await waitFor(() => {
      expect(song()?.volume).toBeCloseTo(0.175)
    })
    await userEvent.click(within(section).getByRole('switch', { name: /Baisser la musique/ }))
    expect(song()?.volume).toBeCloseTo(0.5)

    const automatic = within(section).getByRole('button', { name: 'Automatique' })
    expect(automatic).toHaveAttribute('aria-pressed', 'false')
    await userEvent.click(automatic)
    expect(automatic).toHaveAttribute('aria-pressed', 'true')
    expect(song()?.volume).toBeCloseTo(0.3)
    await userEvent.click(within(section).getByRole('button', { name: /^Couper/ }))
    expect(song()?.volume).toBe(0)
    await userEvent.click(within(section).getByRole('button', { name: /^Rétablir/ }))
    expect(song()?.volume).toBeCloseTo(0.3)

    // La bibliothèque prend la place des réglages : la vidéo reste à côté.
    await userEvent.click(within(section).getByRole('button', { name: 'Changer' }))
    await userEvent.click(
      await screen.findByRole('button', { name: 'Utiliser Acoustique douceur' }),
    )
    const after = await screen.findByRole('region', { name: 'Musique' })
    expect(within(after).getByText('Acoustique douceur')).toBeVisible()
    await userEvent.click(within(after).getByRole('button', { name: 'Supprimer la musique' }))
    // Plus de musique : il ne reste qu'à en choisir une.
    expect(screen.getByRole('button', { name: 'Utiliser Afrobeats soleil' })).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Réglages' }))
    expect(await screen.findByRole('region', { name: 'Toute la vidéo' })).toBeVisible()
    await lastSave({ music_id: null, music_volume: 30, music_ducking: false })
  })

  it('ne propose ni de refaire une vidéo, ni de la supprimer', async () => {
    open()
    await pick(`Vidéo, ${HOOK}`)
    await screen.findByRole('region', { name: 'Vidéo' })
    expect(screen.queryByText(/Refai|Supprimer/)).not.toBeInTheDocument()
    await userEvent.keyboard('{Delete}')
    expect(projects.saves()).toEqual([])
  })

  it('règle, supprime et remet une seule voix, et le fait entendre tout de suite', async () => {
    open()
    await pick(`Voix, ${HOOK}`)
    await waitFor(() => {
      expect(videos()).toHaveLength(3)
    })
    const heard = () => videos().map((video) => video.volume)
    // Le troisième plan est en voix off : sa vidéo est déjà en retrait.
    expect(heard()).toEqual([1, 1, 0.35])
    fireEvent.change(screen.getByRole('slider', { name: 'Volume de cette voix' }), {
      target: { value: '50' },
    })
    expect(heard()).toEqual([0.5, 1, 0.35])
    expect(screen.getByRole('button', { name: `Voix, ${HOOK}` })).toHaveTextContent('Voix · 50 %')

    await pick(`Voix, ${CTA}`)
    await userEvent.click(screen.getByRole('button', { name: 'Supprimer cette voix' }))
    expect(document.querySelector('audio')?.volume).toBe(0)
    expect(screen.getByRole('button', { name: `Voix, ${CTA}` })).toHaveTextContent('Supprimée')
    await lastSave({ shots: { 'plan-1': { volume: 50 }, 'plan-3': { volume: 0 } } })

    // Même volume partout : une voix supprimée le reste.
    await pick(`Voix, ${HOOK}`)
    await userEvent.click(screen.getByRole('button', { name: 'Même volume pour toutes les voix' }))
    expect(heard()).toEqual([0.5, 0.5, 0.175])
    await lastSave({
      video_volume: 50,
      shots: { 'plan-1': { volume: null }, 'plan-3': { volume: 0 } },
    })
    await pick(`Voix, ${CTA}`)
    await userEvent.click(screen.getByRole('button', { name: 'Remettre la voix' }))
    expect(document.querySelector('audio')?.volume).toBe(0.5)
  })

  it('choisit la qualité du fichier, et prévient quand elle dépasse celle des vidéos', async () => {
    open()
    expect(await screen.findByRole('radio', { name: '480p' })).toBeChecked()
    expect(screen.queryByText(/pas plus net/)).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('radio', { name: '1080p' }))
    expect(screen.getByText(/générées en 480p .* pas plus net/)).toBeVisible()
    await waitFor(
      () => {
        expect(projects.saves().at(-1)).toEqual({ path: 'editor', quality: '1080p' })
      },
      { timeout: 3000 },
    )
  })

  it('un Client regarde et télécharge, sans rien modifier', async () => {
    role = 'client_viewer'
    projects.montage = makeMontage({ renders: [makeRender('e1')] })
    open()
    await pick('Bandeau')
    expect(screen.getByRole('textbox', { name: 'Texte du bandeau' })).toHaveAttribute('readonly')
    await pick(`Sous-titres, ${HOOK}`)
    expect(screen.getByRole('switch', { name: 'Sous-titres de toute la vidéo' })).toBeDisabled()
    expect(screen.queryByRole('button', { name: /^Supprimer/ })).not.toBeInTheDocument()
    fireEvent.keyDown(screen.getByRole('button', { name: 'Sous-titres, à déplacer' }), {
      key: 'ArrowUp',
    })
    await userEvent.keyboard('{Delete}')
    expect(projects.saves()).toEqual([])
    expect(screen.queryByRole('button', { name: /^Exporter/ })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Télécharger' })).toBeVisible()
  })
})

describe('export', () => {
  it('récapitule, enregistre les réglages, puis suit l’export', async () => {
    open()
    await pick('Bandeau')
    const field = await screen.findByRole('textbox', { name: 'Texte du bandeau' })
    await userEvent.type(field, ' ici')
    await userEvent.click(screen.getByRole('button', { name: 'Exporter' }))
    const dialog = screen.getByRole('dialog', { name: 'Exporter la vidéo' })
    expect(within(dialog).getByText('MP4 · 9:16 · 480p')).toBeVisible()
    expect(exported).toBe(0)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Exporter' }))
    // La fenêtre suit l'export, et le bouton du bas aussi une fois qu'elle est fermée.
    const bar = await within(dialog).findByRole('progressbar', { name: 'Assemblage des vidéos…' })
    expect(bar).toHaveAttribute('aria-valuenow', '40')
    expect(projects.saves().at(-1)).toEqual({ path: 'editor', cta_text: 'Commander ici' })
    expect(exported).toBe(1)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Fermer' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByText('40 %')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Export en cours · 40 %' }))

    // Prêt, même si l'annonce en direct s'est perdue : il se télécharge sur place, et depuis le bas
    // de la page.
    projects.montage = { ...projects.montage, renders: [makeRender('e1')] }
    await act(() =>
      client.invalidateQueries({ predicate: ({ queryKey }) => !queryKey.includes('jobs') }),
    )
    const ready = screen.getByRole('dialog', { name: 'Exporter la vidéo' })
    expect(await within(ready).findByText('Votre vidéo est prête')).toBeVisible()
    await userEvent.click(within(ready).getByRole('button', { name: 'Télécharger la vidéo' }))
    await waitFor(() => {
      expect(downloads).toEqual(['LUMISKIN_SERUM-ECLAT_UGC_9x16_v1.mp4'])
    })
    await userEvent.click(within(ready).getByRole('button', { name: 'Fermer' }))
    expect(screen.getByRole('button', { name: 'Télécharger la vidéo' })).toBeEnabled()
  })

  it('un export raté le dit dans la fenêtre, et se relance', async () => {
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Exporter' }))
    const dialog = within(screen.getByRole('dialog', { name: 'Exporter la vidéo' }))
    await userEvent.click(dialog.getByRole('button', { name: 'Exporter' }))
    await dialog.findByRole('progressbar')
    const failed = makeRender('e1', { media_id: null, current: false })
    failed.job = { ...failed.job, status: 'failed', error_message: 'Un son est illisible.' }
    projects.montage = { ...projects.montage, renders: [failed] }
    await act(() => client.invalidateQueries())
    expect(await dialog.findByRole('alert')).toHaveTextContent('Un son est illisible.')
    await userEvent.click(dialog.getByRole('button', { name: 'Réessayer' }))
    expect(await dialog.findByRole('progressbar')).toBeVisible()
    expect(exported).toBe(2)
  })

  it('un réglage non enregistré bloque l’export', async () => {
    projects.failNextSave = 'toujours'
    open()
    await pick('Bandeau')
    await userEvent.type(await screen.findByRole('textbox', { name: 'Texte du bandeau' }), '!')
    await userEvent.click(screen.getByRole('button', { name: 'Exporter' }))
    const dialog = screen.getByRole('dialog', { name: 'Exporter la vidéo' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Exporter' }))
    expect(await screen.findByText(/réglages n’ont pas pu être enregistrés/)).toBeVisible()
    expect(exported).toBe(0)
  })

  it('dit pourquoi l’export est refusé', async () => {
    refusal = json(
      { error: { code: 'export_running', message: 'Un export est déjà en cours.' } },
      409,
    )
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Exporter' }))
    const dialog = screen.getByRole('dialog', { name: 'Exporter la vidéo' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Exporter' }))
    expect(await screen.findByText('Un export est déjà en cours.')).toBeVisible()
  })

  it('télécharge la vidéo et ses sous-titres, même d’un ancien montage', async () => {
    const failed = makeRender('e0', { media_id: null, current: false })
    failed.job = { ...failed.job, status: 'failed', error_message: 'Un son est illisible.' }
    projects.montage = makeMontage({
      renders: [makeRender('e2'), makeRender('e1', { current: false }), failed],
    })
    open()
    expect(await screen.findByText('À jour')).toBeVisible()
    expect(screen.getByText('Version 2')).toBeVisible()
    expect(screen.getByText('Ancien montage')).toBeVisible()
    expect(screen.getByText('Un son est illisible.')).toBeVisible()
    expect(await screen.findAllByText('MP4 · 480 × 854 · 0:09 · 4,8 Mo')).toHaveLength(2)
    const [latest] = screen.getAllByRole('button', { name: 'Télécharger' })
    if (latest) await userEvent.click(latest)
    await waitFor(() => {
      expect(downloads).toEqual(['LUMISKIN_SERUM-ECLAT_UGC_9x16_v2.mp4'])
    })
    const [srt] = screen.getAllByRole('button', { name: 'Sous-titres .srt' })
    if (srt) await userEvent.click(srt)
    await waitFor(() => {
      expect(downloads).toEqual([
        'LUMISKIN_SERUM-ECLAT_UGC_9x16_v2.mp4',
        'LUMISKIN_SERUM-ECLAT_UGC_9x16_v2.srt',
      ])
    })
    // Déjà exporté : plus rien à exporter.
    expect(screen.queryByRole('button', { name: /^Exporter/ })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Terminer' })).toBeEnabled()
  })

  it('une vidéo manquante se dit, et bloque l’export', async () => {
    projects.montage = makeMontage({ problem: '« Titre 2 » n’a pas de vidéo à jour.' })
    open()
    expect(await screen.findByRole('alert')).toHaveTextContent('n’a pas de vidéo à jour')
    expect(screen.getByRole('button', { name: 'Exporter' })).toBeDisabled()
  })
})

describe('choix de départ', () => {
  it('montre les vidéos et deux façons de finir', async () => {
    saved({})
    open()
    const choice = await screen.findByRole('region', { name: 'Comment finir la vidéo' })
    expect(within(choice).getByRole('button', { name: /^Rapide Conseillé/ })).toBeVisible()
    await waitFor(() => {
      expect(videos()).toHaveLength(3)
    })
    expect(screen.queryByRole('button', { name: /^Exporter/ })).not.toBeInTheDocument()

    await userEvent.click(within(choice).getByRole('button', { name: /^Monter ma vidéo/ }))
    expect(await screen.findByRole('region', { name: 'Ligne de temps' })).toBeVisible()
    expect(screen.getByRole('button', { name: 'Exporter' })).toBeEnabled()
    await userEvent.click(screen.getByRole('button', { name: 'Changer de méthode' }))
    expect(await screen.findByRole('region', { name: 'Comment finir la vidéo' })).toBeVisible()
  })

  it('un Client voit directement le montage', async () => {
    saved({})
    role = 'client_viewer'
    open()
    expect(await screen.findByRole('region', { name: 'Ligne de temps' })).toBeVisible()
  })
})

describe('chemin rapide', () => {
  const song = () => document.querySelector<HTMLAudioElement>('audio[loop]')

  it('de la musique à la vidéo en cours de préparation', async () => {
    saved({})
    open()
    await userEvent.click(await screen.findByRole('button', { name: /^Rapide/ }))
    await userEvent.click(await screen.findByRole('button', { name: 'Utiliser Afrobeats soleil' }))
    expect(await screen.findByRole('heading', { name: 'Votre vidéo se prépare' })).toBeVisible()
    // Le choix du chemin est enregistré avant de lancer.
    expect(projects.saves()).toEqual([{ path: 'quick' }])
    expect(quick).toEqual(['soleil'])
    expect(screen.getByText('40 %')).toBeVisible()
    expect(screen.getByText(/^Afrobeats soleil\. Vous pouvez quitter/)).toBeVisible()

    // Changer d'avis pendant la préparation.
    await userEvent.click(screen.getByRole('button', { name: 'Changer de musique' }))
    expect(screen.getByText('Choisie')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Continuer sans musique' }))
    expect(await screen.findByText(/^Sans musique\. Vous pouvez quitter/)).toBeVisible()
    expect(quick).toEqual(['soleil', null])
  })

  it('écoute une musique avec la vidéo, ou seule, jamais deux à la fois', async () => {
    saved({ path: 'quick' })
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Écouter Afrobeats soleil' }))
    expect(song()).toHaveAttribute('src', 'https://stockage/soleil')
    expect(screen.getByRole('button', { name: 'Pause' })).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Écouter Acoustique douceur' }))
    expect(song()).toHaveAttribute('src', 'https://stockage/douceur')
    expect(screen.getAllByRole('button', { name: /^Mettre en pause/ })).toHaveLength(1)
    const audio = song()
    if (audio) fireEvent.error(audio)
    expect(screen.getByText('Lecture impossible')).toBeVisible()

    // Seule : la vidéo s'arrête.
    await userEvent.click(screen.getByRole('switch', { name: 'Écouter avec ma vidéo' }))
    expect(screen.getByRole('button', { name: 'Lecture' })).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Écouter Afrobeats soleil' }))
    expect(
      await screen.findByRole('button', { name: 'Mettre en pause Afrobeats soleil' }),
    ).toBeVisible()
    expect(screen.getByRole('button', { name: 'Lecture' })).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Lecture' }))
    expect(screen.queryByRole('button', { name: /^Mettre en pause/ })).not.toBeInTheDocument()
  })

  it('cherche par titre et par ambiance', async () => {
    tracks.push(makeTrack('energie', { title: 'Coupé-décalé énergie', mood: 'energetic' }))
    saved({ path: 'quick' })
    open()
    await userEvent.type(
      await screen.findByRole('searchbox', { name: 'Chercher une musique' }),
      'decale',
    )
    expect(screen.getByText('Coupé-décalé énergie')).toBeVisible()
    expect(screen.queryByText('Afrobeats soleil')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Calme' }))
    expect(screen.getByText('Aucune musique ne correspond.')).toBeVisible()
    await userEvent.clear(screen.getByRole('searchbox'))
    await userEvent.click(screen.getByRole('button', { name: 'Émotion' }))
    expect(screen.getByText('Acoustique douceur')).toBeVisible()
  })

  it('montre la vidéo prête, la télécharge, puis l’ouvre dans le montage', async () => {
    saved({ path: 'quick', music_id: 'soleil' }, 'done')
    const montage = makeMontage({
      renders: [makeRender('e2'), makeRender('e1', { current: false })],
    })
    montage.settings.music = { id: 'soleil', title: 'Afrobeats soleil' }
    projects.montage = montage
    open()
    expect(await screen.findByRole('heading', { name: 'Vidéo prête' })).toBeVisible()
    expect(screen.getByText('Export gratuit')).toBeVisible()
    expect(screen.queryByText('Étape validée.')).not.toBeInTheDocument()
    // L'historique ne répète pas la vidéo déjà affichée.
    expect(screen.getByText('Version 1')).toBeVisible()
    expect(screen.queryByText('Version 2')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Exporter' }))
    await waitFor(() => {
      expect(downloads).toEqual(['LUMISKIN_SERUM-ECLAT_UGC_9x16_v2.mp4'])
    })

    await userEvent.click(screen.getByRole('button', { name: 'Ouvrir dans le montage' }))
    await pick('Bandeau')
    expect(await screen.findByRole('textbox', { name: 'Texte du bandeau' })).not.toHaveAttribute(
      'readonly',
    )
    await waitFor(
      () => {
        expect(projects.saves().at(-1)).toEqual({ path: 'editor', music_id: 'soleil' })
      },
      { timeout: 3000 },
    )
  })

  it('un échec se dit et se relance', async () => {
    saved({ path: 'quick', music_id: null })
    const failed = makeRender('e1', { media_id: null })
    failed.job = { ...failed.job, status: 'failed', error_message: 'Un son est illisible.' }
    projects.montage = makeMontage({ renders: [failed] })
    open()
    expect(await screen.findByText('Un son est illisible.')).toBeVisible()
    await userEvent.click(screen.getByRole('button', { name: 'Réessayer' }))
    expect(await screen.findByRole('heading', { name: 'Votre vidéo se prépare' })).toBeVisible()
    expect(quick).toEqual([null])
  })

  it('un refus se dit, et laisse choisir', async () => {
    saved({ path: 'quick' })
    refusal = json({ error: { code: 'x', message: 'Cette musique n’existe plus.' } }, 404)
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Utiliser Afrobeats soleil' }))
    expect(await screen.findByText('Cette musique n’existe plus.')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Utiliser Afrobeats soleil' })).toBeEnabled()
  })

  it('supprime une musique importée, après confirmation', async () => {
    tracks.unshift(makeTrack('mienne', { title: 'Ma musique', mood: null, is_imported: true }))
    saved({ path: 'quick' })
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Supprimer Ma musique' }))
    expect(screen.queryByRole('button', { name: 'Supprimer Afrobeats soleil' })).toBeNull()
    const dialog = screen.getByRole('dialog', { name: /Supprimer « Ma musique »/ })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Supprimer' }))
    await waitFor(() => {
      expect(screen.queryByText('Ma musique')).not.toBeInTheDocument()
    })
  })
})
