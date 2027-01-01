import type { Session } from '@supabase/supabase-js'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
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

import { makeRender, makeMontage } from './fixtures'
import { clock } from './time'

const WORKSPACE = '11111111-0000-4000-8000-000000000000'
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

let projects: FakeProjects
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
  const session = { access_token: 'jeton', user: { id: 'u1', email: 'a@b.c' } } as Session
  const router = createMemoryRouter(routes, {
    initialEntries: [`/projets/${PROJECT_ID}/apercu`],
  })
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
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
      running.job = { ...running.job, status: 'running', progress: 40 }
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

const slider = () => screen.findByRole('slider', { name: 'Position dans la vidéo' })
const goTo = async (ms: number) => {
  fireEvent.change(await slider(), { target: { value: String(ms) } })
}

describe('aperçu du montage', () => {
  it('montre le bon plan, son sous-titre et le bandeau final', async () => {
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
    expect(screen.getByText(/0:06,5 \/ 0:09,0/)).toBeVisible()
    // Les réglages suivent le plan affiché.
    expect(screen.getByRole('group', { name: /Plan 3 · Titre 3/ })).toBeVisible()
    expect(screen.getByRole('textbox', { name: 'Ligne 1' })).toHaveValue('Essayez-les.')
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
    await userEvent.click(await screen.findByRole('button', { name: 'Plan 2, Titre 2' }))
    expect(await slider()).toHaveValue('3000')
    expect(screen.getByTestId('sous-titre')).toHaveTextContent('Ils sont légers.')
  })

  it('montre les zones cachées par TikTok seulement en vertical', async () => {
    open()
    await userEvent.click(await screen.findByRole('button', { name: 'Zones cachées par TikTok' }))
    expect(screen.getByText('Caché par TikTok')).toBeInTheDocument()
  })

  it('écrit le temps', () => {
    expect([clock(0), clock(7449), clock(75_000)]).toEqual(['0:00,0', '0:07,4', '1:15,0'])
  })
})

describe('réglages', () => {
  it('corrige une ligne, la masque, puis remet le texte dit', async () => {
    open()
    const line = await screen.findByRole('textbox', { name: 'Ligne 1' })
    expect(screen.getByRole('group', { name: /Plan 1 · Titre 1/ })).toBeVisible()
    const lastSave = async (shown: string | null) => {
      await waitFor(
        () => {
          expect(projects.saves().at(-1)).toEqual({
            path: 'editor',
            captions: {
              'plan-1': shown === null ? {} : { 0: { said: 'Stop aux bleus.', shown } },
            },
          })
        },
        { timeout: 3000 },
      )
    }
    await userEvent.clear(line)
    await lastSave('')
    await userEvent.type(line, 'Fini')
    await lastSave('Fini')
    await userEvent.clear(line)
    await userEvent.type(line, 'Stop aux bleus.')
    await lastSave(null)
  })

  it('propose trois styles, visibles tout de suite', async () => {
    open()
    await goTo(900)
    const subtitle = screen.getByTestId('sous-titre')
    expect(within(subtitle).getByText('aux')).toHaveClass('text-[#ffc633]')
    await userEvent.click(screen.getByRole('button', { name: 'Mot par mot' }))
    expect(screen.getByTestId('sous-titre')).toHaveTextContent(/^aux$/)
    await userEvent.click(screen.getByRole('button', { name: 'Discret, en bas' }))
    expect(screen.getByTestId('sous-titre')).toHaveTextContent('Stop aux bleus.')
    await waitFor(
      () => {
        expect(projects.saves().at(-1)).toEqual({
          path: 'editor',
          subtitle_style: 'discreet_bottom',
        })
      },
      { timeout: 3000 },
    )
  })

  it('masque sous-titres et bandeau tout de suite', async () => {
    open()
    await goTo(6500)
    await userEvent.click(screen.getByRole('switch', { name: 'Afficher sur la vidéo' }))
    expect(screen.queryByTestId('sous-titre')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('switch', { name: 'Afficher à la fin de la vidéo' }))
    expect(screen.queryByTestId('bandeau')).not.toBeInTheDocument()
    expect(screen.queryByRole('textbox', { name: 'Texte du bandeau' })).not.toBeInTheDocument()
  })

  it('change de musique, règle son volume et la fait baisser ou non sous la voix', async () => {
    saved({ path: 'editor', music_id: 'soleil', music_volume: 50 })
    open()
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
    await userEvent.click(within(after).getByRole('button', { name: 'Changer' }))
    await userEvent.click(screen.getByRole('button', { name: 'Continuer sans musique' }))
    expect(await screen.findByRole('button', { name: 'Choisir une musique' })).toBeVisible()
    await waitFor(
      () => {
        expect(projects.saves().at(-1)).toEqual({
          path: 'editor',
          music_id: null,
          music_volume: 30,
          music_ducking: false,
        })
      },
      { timeout: 3000 },
    )
  })

  it('ne propose pas de refaire une vidéo', async () => {
    open()
    await screen.findByRole('region', { name: 'Musique' })
    expect(screen.queryByText(/Refai/)).not.toBeInTheDocument()
  })

  it('règle le volume des voix, et le fait entendre tout de suite', async () => {
    open()
    const volume = await screen.findByRole('slider', { name: 'Volume des voix' })
    await waitFor(() => {
      expect(videos()).toHaveLength(3)
    })
    // Le troisième plan est en voix off : sa vidéo est déjà en retrait.
    expect(videos().map((video) => video.volume)).toEqual([1, 1, 0.35])
    fireEvent.change(volume, { target: { value: '50' } })
    expect(videos().map((video) => video.volume)).toEqual([0.5, 0.5, 0.175])
    expect(document.querySelector('audio')?.volume).toBe(0.5)
    await waitFor(
      () => {
        expect(projects.saves().at(-1)).toEqual({ path: 'editor', video_volume: 50 })
      },
      { timeout: 3000 },
    )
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
    expect(await screen.findByRole('textbox', { name: 'Texte du bandeau' })).toHaveAttribute(
      'readonly',
    )
    expect(screen.getByRole('switch', { name: 'Afficher sur la vidéo' })).toBeDisabled()
    expect(screen.queryByRole('button', { name: /^Exporter/ })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Télécharger' })).toBeVisible()
  })
})

describe('export', () => {
  it('récapitule, enregistre les réglages, puis suit l’export', async () => {
    open()
    const field = await screen.findByRole('textbox', { name: 'Texte du bandeau' })
    await userEvent.type(field, ' ici')
    await userEvent.click(screen.getByRole('button', { name: 'Exporter' }))
    const dialog = screen.getByRole('dialog', { name: 'Exporter la vidéo' })
    expect(within(dialog).getByText('MP4 · 9:16 · 480p')).toBeVisible()
    expect(exported).toBe(0)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Exporter' }))
    expect(await screen.findByRole('button', { name: 'Export en cours…' })).toBeDisabled()
    expect(projects.saves().at(-1)).toEqual({ path: 'editor', cta_text: 'Commander ici' })
    expect(exported).toBe(1)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByText('40 %')).toBeVisible()
  })

  it('un réglage non enregistré bloque l’export', async () => {
    projects.failNextSave = 'toujours'
    open()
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
    expect(await screen.findAllByText('MP4 · 480 × 854 · 0:09,0 · 4,8 Mo')).toHaveLength(2)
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
    expect(await screen.findByRole('region', { name: 'Sous-titres' })).toBeVisible()
    expect(screen.getByRole('button', { name: 'Exporter' })).toBeEnabled()
    await userEvent.click(screen.getByRole('button', { name: 'Changer de méthode' }))
    expect(await screen.findByRole('region', { name: 'Comment finir la vidéo' })).toBeVisible()
  })

  it('un Client voit directement le montage', async () => {
    saved({})
    role = 'client_viewer'
    open()
    expect(await screen.findByRole('region', { name: 'Sous-titres' })).toBeVisible()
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
