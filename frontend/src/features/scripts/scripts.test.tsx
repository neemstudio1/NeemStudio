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

import {
  countWords,
  durationOf,
  type Beat,
  type BeatInput,
  type Script,
  type ScriptPart,
  type ScriptStep,
} from './api'

const WORKSPACE = '11111111-0000-4000-8000-000000000000'
const STEP_URL = `/projets/${PROJECT_ID}/script`
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

const beat = (id: string, key: ScriptPart, text: string, role: string | null = 'host'): Beat => ({
  id,
  position: 0,
  key,
  speaker_role: role,
  text,
  direction: 'Face caméra',
  start_s: 0,
  words: countWords(text),
})

function version(id: string, name: string, beats: Beat[], selected = false): Script {
  return {
    id,
    version_no: 1,
    name,
    summary: `Résumé de ${name}`,
    kind: 'monologue',
    source: 'generated',
    is_selected: selected,
    prompt_version: 'monologue.1+1',
    beats,
    duration_s: durationOf(beats),
    too_long: false,
    hook_too_long: false,
    updated_at: '2026-12-24T10:00:00Z',
  }
}

function makeStep(changes: Partial<ScriptStep> = {}): ScriptStep {
  return {
    kind: 'monologue',
    kind_label: 'Monologue face caméra',
    target_duration_s: 30,
    roles: [{ key: 'host', label: 'Créatrice UGC' }],
    versions: [
      version(
        'v1',
        'Version A — Routine',
        [
          beat('b1', 'Hook', 'Arrêtez d’acheter quatre produits.'),
          beat('b2', 'Body', 'Ma peau était terne chaque matin.'),
          beat('b3', 'CTA', 'Paiement à la livraison.', null),
        ],
        true,
      ),
      version('v2', 'Version B — Héritage', [beat('b4', 'Hook', 'Ma mère avait raison.')]),
    ],
    hooks: ['Personne ne m’avait dit ça…', 'Ma mère avait raison.', 'Un seul flacon.', 'Stop.'],
    notes: ['Le prix n’est pas confirmé : il n’apparaît dans aucune réplique.'],
    job: null,
    ...changes,
  }
}

let projects: FakeProjects
let step: ScriptStep
let calls: { method: string; path: string; body: unknown }[]

function scriptReply(path: string, init: RequestInit = {}): Response | undefined {
  if (!path.startsWith(`/api/projects/${PROJECT_ID}/script`)) return undefined
  const method = init.method ?? 'GET'
  const body: unknown = typeof init.body === 'string' ? JSON.parse(init.body) : undefined
  calls.push({ method, path, body })
  if (path.endsWith('/generate')) {
    return json({ id: 'job-1', status: 'pending', kind: 'script.generate' }, 202)
  }
  if (path.endsWith('/select')) {
    const id = path.split('/').at(-2)
    step = { ...step, versions: step.versions.map((v) => ({ ...v, is_selected: v.id === id })) }
    return json(step)
  }
  if (method === 'PUT') {
    const id = path.split('/').at(-1)
    const sent = (body as { beats: BeatInput[] }).beats
    const target = step.versions.find((v) => v.id === id)
    if (!target) return json({ error: { code: 'script_not_found', message: '?' } }, 404)
    const beats = sent.map((b, i) => ({
      ...beat(b.id ?? `n${String(i)}`, b.key, b.text, b.speaker_role),
      direction: b.direction,
      position: i,
    }))
    const saved = { ...target, beats, updated_at: new Date().toISOString() }
    step = { ...step, versions: step.versions.map((v) => (v.id === id ? saved : v)) }
    return json(saved)
  }
  return json(step)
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
  projects = new FakeProjects([makeProject(1, { target_duration_s: 30 })])
  step = makeStep()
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
      scriptReply(path, init) ??
      projects.reply(path, init) ??
      (path === '/api/me' ? json(me) : json([]))
    return Promise.resolve(reply)
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

const puts = () => calls.filter(({ method }) => method === 'PUT')

describe('étape Script', () => {
  it('sans version : « Écrire le script » lance la génération', async () => {
    step = makeStep({ versions: [], hooks: [] })
    renderAt(STEP_URL)
    await userEvent.click(
      await screen.findByRole('button', { name: 'Écrire le script · 1 crédit' }),
    )
    await waitFor(() => {
      expect(calls.find(({ path }) => path.endsWith('/generate'))?.body).toEqual({
        replace: false,
        model_id: 'llm-eco',
      })
    })
  })

  it('montre les versions, la durée, l’encadré « À savoir » et la liste « À faire »', async () => {
    renderAt(STEP_URL)
    const versions = await screen.findByRole('radiogroup', { name: 'Version du script' })
    expect(within(versions).getByRole('radio', { name: /Version A — Routine/ })).toBeChecked()
    expect(screen.getByRole('status', { name: 'Durée estimée' })).toHaveTextContent('≈ 5 s / 30 s')
    expect(screen.getByText(/prix n’est pas confirmé/)).toBeVisible()
    expect(screen.getAllByText('Voix off').length).toBeGreaterThan(0)
    const todo = screen.getByRole('list', { name: 'À faire' })
    expect(within(todo).getByText('Version choisie')).toBeVisible()
    expect(within(todo).getByText('Version choisie').closest('li')).toHaveTextContent(': fait')
  })

  it('corriger une réplique l’enregistre en gardant son identifiant', async () => {
    renderAt(STEP_URL)
    const line = await screen.findByRole('textbox', { name: 'Body' })
    await userEvent.clear(line)
    await userEvent.type(line, 'Rien ne marchait.')
    await userEvent.tab()
    await waitFor(() => {
      expect(puts()).toHaveLength(1)
    })
    const sent = (puts()[0]?.body as { beats: BeatInput[] }).beats
    expect(sent[1]).toMatchObject({ id: 'b2', text: 'Rien ne marchait.' })
    expect(sent.map(({ id }) => id)).toEqual(['b1', 'b2', 'b3'])
    expect(await screen.findByDisplayValue('Rien ne marchait.')).toBeVisible()
  })

  it('une réplique vide est signalée et la durée suit la saisie', async () => {
    renderAt(STEP_URL)
    const line = await screen.findByRole('textbox', { name: 'Body' })
    await userEvent.clear(line)
    expect(screen.getByText('Réplique vide')).toBeVisible()
    await userEvent.click(line)
    await userEvent.paste('mot '.repeat(100))
    expect(screen.getByRole('status', { name: 'Durée estimée' })).toHaveClass('text-err')
    expect(screen.getByText(/Trop long/)).toBeVisible()
  })

  it('choisir un hook remplace la 1re réplique de la version choisie', async () => {
    renderAt(STEP_URL)
    const hooks = await screen.findByRole('radiogroup', { name: 'Phrase d’ouverture (hook)' })
    await userEvent.click(within(hooks).getByRole('radio', { name: /Personne ne m’avait dit/ }))
    await waitFor(() => {
      expect(puts()).toHaveLength(1)
    })
    const sent = (puts()[0]?.body as { beats: BeatInput[] }).beats
    expect(sent[0]).toMatchObject({ id: 'b1', text: 'Personne ne m’avait dit ça…' })
    expect(await screen.findByDisplayValue('Personne ne m’avait dit ça…')).toBeVisible()
  })

  it('range le script en 3 parties, avec plusieurs répliques dans le Body', async () => {
    const lines = [
      beat('d1', 'Hook', 'Sois honnête.'),
      beat('d2', 'Body', 'Rien du tout !'),
      beat('d3', 'Body', 'Essaie ça.'),
      beat('d4', 'CTA', 'Le lien est en bio.'),
    ]
    step = makeStep({ versions: [version('v1', 'Version A — Le débat', lines, true)] })
    renderAt(STEP_URL)
    const body = await screen.findByRole('region', { name: 'Body' })
    expect(within(body).getAllByRole('textbox')).toHaveLength(2)
    const second = within(body).getByRole('textbox', { name: 'Body, réplique 2' })
    await userEvent.type(second, ' Vraiment.')
    await userEvent.tab()
    await waitFor(() => {
      expect(puts()).toHaveLength(1)
    })
    const sent = (puts()[0]?.body as { beats: BeatInput[] }).beats
    expect(sent.map(({ key }) => key)).toEqual(['Hook', 'Body', 'Body', 'CTA'])
    expect(sent[2]).toMatchObject({ id: 'd3', text: 'Essaie ça. Vraiment.' })
  })

  it('choisir une autre version, puis en demander une nouvelle après confirmation', async () => {
    renderAt(STEP_URL)
    await userEvent.click(await screen.findByRole('radio', { name: /Version B — Héritage/ }))
    await waitFor(() => {
      expect(calls.some(({ path }) => path.endsWith('/v2/select'))).toBe(true)
    })
    expect(await screen.findByDisplayValue('Ma mère avait raison.')).toBeVisible()
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Modèle d’IA' }), 'llm-fin')
    await userEvent.click(screen.getByRole('button', { name: 'Nouvelle proposition · 4 crédits' }))
    const dialog = screen.getByRole('dialog', { name: 'Remplacer les versions ?' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Remplacer · 4 crédits' }))
    await waitFor(() => {
      expect(calls.find(({ path }) => path.endsWith('/generate'))?.body).toEqual({
        replace: true,
        model_id: 'llm-fin',
      })
    })
  })

  it('Conversation WhatsApp : les répliques sont des bulles', async () => {
    const chat = [
      beat('c1', 'Hook', 'Il faut que je te parle !', 'contact'),
      beat('c2', 'Body', 'Envoie le lien', 'moi'),
    ]
    step = makeStep({
      kind: 'voice',
      roles: [
        { key: 'contact', label: 'Contact' },
        { key: 'moi', label: 'Moi' },
      ],
      versions: [{ ...version('w1', 'Version A — Le vocal', chat, true), kind: 'voice' }],
    })
    renderAt(STEP_URL)
    expect(await screen.findByText('Moi · Face caméra')).toBeVisible()
    expect(screen.getByText('Contact · Face caméra')).toBeVisible()
    expect(screen.queryByRole('button', { name: /^Modifier/ })).not.toBeInTheDocument()
  })
})
