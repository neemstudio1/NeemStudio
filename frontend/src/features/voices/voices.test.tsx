import type { Session } from '@supabase/supabase-js'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { routes } from '@/app/routes'
import { Toaster } from '@/components/ui/Toast'
import type { Role } from '@/features/accounts/api'
import { AuthContext } from '@/features/auth/useAuth'
import type { CastStep } from '@/features/casting/api'
import { catalogReply, UGC_ID } from '@/features/catalog/fixtures'
import { FakeProjects, makeProject, PROJECT_ID } from '@/features/projects/fixtures'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

import type { Voice } from './api'
import { ALIMATA, TONY, voicesReply } from './fixtures'
import { originLabel, profileLabel, splitName, targetLanguage } from './labels'

const WORKSPACE = '11111111-0000-4000-8000-000000000000'
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

let projects: FakeProjects
let role: Role
let paths: string[]
let voicePuts: unknown[]
let played: string[]
let paused: string[]
let castDone: boolean
let brokenSample: boolean

function castReply(path: string, init: RequestInit = {}): Response | undefined {
  if (!path.startsWith(`/api/projects/${PROJECT_ID}/cast`)) return undefined
  const step: CastStep = {
    create_cost: 6,
    roles: [
      {
        key: 'host',
        label: 'Créatrice UGC',
        description: 'Présente',
        has_character: true,
        talent: null,
        speaks: true,
        voice: ALIMATA,
        suggested_talent_id: null,
      },
    ],
  }
  if (init.method !== 'PUT') return json(step)
  if (castDone)
    return json({ error: { code: 'step_done', message: 'Cette étape est validée.' } }, 409)
  voicePuts.push(JSON.parse(init.body as string))
  return json(step)
}

function renderAudio() {
  const session = { access_token: 'jeton', user: { id: 'u1', email: 'a@b.c' } } as Session
  const router = createMemoryRouter(routes, { initialEntries: ['/audio'] })
  const view = render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <AuthContext.Provider value={{ session, signOut: () => Promise.resolve() }}>
        <RouterProvider router={router} />
        <Toaster />
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
  return { router, ...view }
}

beforeEach(() => {
  projects = new FakeProjects()
  role = 'creative'
  paths = []
  voicePuts = []
  played = []
  paused = []
  castDone = false
  brokenSample = false
  useActiveWorkspaceStore.setState({ workspaceId: WORKSPACE })
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  window.scrollTo = () => undefined
  vi.stubGlobal(
    'Audio',
    class {
      duration = 9
      currentTime = 0
      constructor(readonly src: string) {}
      play() {
        played.push(this.src)
        return Promise.resolve()
      }
      pause() {
        paused.push(this.src)
      }
      addEventListener() {}
    },
  )
  vi.stubGlobal('fetch', (path: string, init?: RequestInit) => {
    paths.push(path)
    if (brokenSample && path.endsWith('/sample'))
      return Promise.resolve(json({ error: { code: 'x', message: 'x' } }, 502))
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
        voicesReply(path) ??
        castReply(path, init) ??
        projects.reply(path, init) ??
        (path === '/api/me' ? json(me) : json([])),
    )
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

const list = () => screen.findByRole('list', { name: 'Voix' })

describe('onglet Audio', () => {
  it('liste les voix et les filtre', async () => {
    renderAudio()
    expect(within(await list()).getAllByRole('listitem')).toHaveLength(3)
    expect(screen.getByText(/^3 voix/)).toBeVisible()

    await userEvent.click(screen.getByRole('button', { name: 'Accents d’Afrique' }))
    // Les voix de l'ancien filtre ne restent pas à l'écran.
    expect(screen.queryByText('Mark')).toBeNull()
    expect(within(await list()).getAllByRole('listitem')).toHaveLength(2)
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Genre' }), 'Femme')
    expect(within(await list()).getAllByRole('listitem')).toHaveLength(1)
    expect(paths).toContain('/api/voices?limit=30&offset=0&gender=female&african=true')

    // Choisir un accent précis remplace « Accents d'Afrique ».
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Accent' }), 'Américain')
    expect(screen.getByRole('button', { name: 'Accents d’Afrique' })).toHaveAttribute(
      'aria-pressed',
      'false',
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Enlever les filtres' }))
    await waitFor(async () => {
      expect(within(await list()).getAllByRole('listitem')).toHaveLength(3)
    })
  })

  it('écoute une voix à la fois, et coupe le son en quittant la page', async () => {
    const { unmount } = renderAudio()
    const voices = await list()
    expect(paths.some((path) => path.endsWith('/sample'))).toBe(false)
    await userEvent.click(within(voices).getByRole('button', { name: 'Écouter Tony' }))
    expect(
      await within(voices).findByRole('button', { name: 'Mettre Tony en pause' }),
    ).toBeVisible()

    await userEvent.click(within(voices).getByRole('button', { name: 'Écouter Alimata' }))
    expect(
      await within(voices).findByRole('button', { name: 'Mettre Alimata en pause' }),
    ).toBeVisible()
    expect(within(voices).getByRole('button', { name: 'Écouter Tony' })).toBeVisible()
    expect(played).toEqual(['https://cdn.test/v-tony.mp3', 'https://cdn.test/v-alimata.mp3'])
    expect(paused).toEqual(['https://cdn.test/v-tony.mp3'])

    unmount()
    expect(paused).toEqual(['https://cdn.test/v-tony.mp3', 'https://cdn.test/v-alimata.mp3'])
  })

  it('signale un extrait indisponible et permet de réessayer', async () => {
    brokenSample = true
    renderAudio()
    const voices = await list()
    const button = within(voices).getByRole('button', { name: 'Écouter Tony' })
    await userEvent.click(button)
    await waitFor(() => {
      expect(button).toHaveAttribute('title', 'Extrait indisponible, réessayez')
    })
    expect(screen.getByText('Cet extrait n’a pas pu être chargé. Réessayez.')).toBeInTheDocument()
    brokenSample = false
    await userEvent.click(button)
    await waitFor(() => {
      expect(played).toEqual(['https://cdn.test/v-tony.mp3'])
    })
  })

  it('crée un projet avec la voix affichée', async () => {
    const { router } = renderAudio()
    await userEvent.click(within(await list()).getByRole('button', { name: /^Alimata/ }))
    const detail = screen.getByRole('region', { name: 'Voix affichée' })
    expect(within(detail).getByText('Accent africain')).toBeInTheDocument()
    await userEvent.click(
      within(detail).getByRole('button', { name: 'Créer un projet avec cette voix' }),
    )
    const dialog = await screen.findByRole('dialog', { name: 'Utiliser la voix « Alimata »' })
    await userEvent.click(await within(dialog).findByRole('button', { name: /UGC Studio/ }))
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(`/projets/${PROJECT_ID}/produit`)
    })
    expect(projects.calls.find(({ method }) => method === 'POST')?.body).toEqual({
      studio_id: UGC_ID,
      voice_id: ALIMATA.id,
    })
  })

  it('ajoute la voix à un projet en cours, sur le rôle choisi', async () => {
    projects = new FakeProjects([makeProject(1)])
    const { router } = renderAudio()
    const [first] = within(await list()).getAllByRole('button', { name: 'Utiliser' })
    if (!first) throw new Error('aucune voix')
    await userEvent.click(first)
    const dialog = await screen.findByRole('dialog', { name: 'Utiliser la voix « Tony »' })
    await userEvent.click(within(dialog).getByRole('radio', { name: 'Projet en cours' }))
    await userEvent.click(await within(dialog).findByRole('button', { name: /Sérum Éclat/ }))
    const target = await within(dialog).findByRole('button', { name: /Créatrice UGC/ })
    expect(target).toHaveTextContent('Remplace la voix « Alimata »')
    await userEvent.click(target)
    await waitFor(() => {
      expect(voicePuts).toEqual([{ roles: { host: TONY.id } }])
    })
    await waitFor(() => {
      expect(router.state.location.pathname).toBe(`/projets/${PROJECT_ID}/script`)
    })
  })

  it('Casting déjà validé : le refus du serveur est affiché', async () => {
    castDone = true
    projects = new FakeProjects([makeProject(3)])
    const { router } = renderAudio()
    await userEvent.click(
      await screen.findByRole('button', { name: 'Ajouter à un projet en cours', hidden: true }),
    )
    const dialog = await screen.findByRole('dialog')
    await userEvent.click(await within(dialog).findByRole('button', { name: /Sérum Éclat/ }))
    await userEvent.click(await within(dialog).findByRole('button', { name: /Créatrice UGC/ }))
    expect(await screen.findByText('Cette étape est validée.')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/audio')
  })

  it('un lecteur écoute, sans pouvoir utiliser la voix dans un projet', async () => {
    role = 'client_viewer'
    renderAudio()
    const voices = await list()
    expect(within(voices).getByRole('button', { name: 'Écouter Tony' })).toBeVisible()
    expect(within(voices).queryByRole('button', { name: 'Utiliser' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Créer un projet avec cette voix' })).toBeNull()
  })
})

describe('libellés des voix', () => {
  it('sépare le prénom du ton', () => {
    expect(splitName('Tony - Punchy Ad & Social')).toEqual({
      name: 'Tony',
      tone: 'Punchy Ad & Social',
    })
    expect(splitName('Jean-Paul – Calme')).toEqual({ name: 'Jean-Paul', tone: 'Calme' })
    expect(splitName('Mark')).toEqual({ name: 'Mark', tone: '' })
  })

  it('décrit la voix en français', () => {
    expect(profileLabel(TONY)).toBe('Homme · Jeune')
    expect(originLabel(TONY)).toBe('Français, accent africain')
    const neutral: Voice = { ...TONY, gender: null, age: null, accent: 'zemblan', languages: [] }
    expect(profileLabel(neutral)).toBe('Neutre')
    expect(originLabel(neutral)).toBe('accent zemblan')
  })

  it('traduit la langue visée par le projet', () => {
    expect(targetLanguage('Français (CI)')).toBe('fr')
    expect(targetLanguage('English (NG)')).toBe('en')
    expect(targetLanguage('Portugais (Brésil)')).toBe('pt')
    expect(targetLanguage('Wolof')).toBe('')
    expect(targetLanguage(undefined)).toBe('')
  })
})
