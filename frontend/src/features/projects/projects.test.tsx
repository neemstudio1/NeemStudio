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
import { catalogReply, UGC_ID } from '@/features/catalog/fixtures'
import { makeRender, makeMontage } from '@/features/assembly/fixtures'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

import { timeAgo } from './dates'
import { FakeProjects, makeProject, PROJECT_ID } from './fixtures'

const WORKSPACE = '11111111-0000-4000-8000-000000000000'
let api: FakeProjects
const MY_SPACE = '33333333-0000-4000-8000-000000000000'
let otherSpaces: { id: string; name: string; kind: string; role: string }[] = []
let role: Role

function renderAt(path: string) {
  const session = { access_token: 'jeton', user: { id: 'u1', email: 'a@b.c' } } as Session
  const router = createMemoryRouter(routes, { initialEntries: [path] })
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
  api = new FakeProjects()
  otherSpaces = []
  role = 'creative'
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
      workspaces: [{ id: WORKSPACE, name: 'Lumi Skin', kind: 'brand', role }, ...otherSpaces],
    }
    const reply =
      catalogReply(path) ??
      api.reply(path, init) ??
      new Response(JSON.stringify(path === '/api/me' ? me : []), { status: 200 })
    return Promise.resolve(reply)
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

const url = (step: string) => `/projets/${PROJECT_ID}/${step}`
const title = (name: string) => screen.findByRole('heading', { level: 1, name })
// Une saisie enregistrée toute seule : le bandeau final de l'étape Aperçu & Export.
const banner = async () => {
  await userEvent.click(await screen.findByRole('button', { name: 'Bandeau' }))
  return screen.findByRole('textbox', { name: 'Texte du bandeau' })
}
/** Projet arrivé au montage complet. */
const editing = () => {
  const project = makeProject(6)
  const last = project.steps.at(-1)
  if (last) last.data = { path: 'editor' }
  return project
}
const write = async (text: string) => {
  const field = await banner()
  await userEvent.clear(field)
  await userEvent.type(field, text)
}
const stepper = () => screen.getByRole('navigation', { name: 'Étapes du projet' })

describe('parcours d’un projet', () => {
  it('« Créer un projet » depuis UGC Studio ouvre un projet de 7 étapes', async () => {
    const { router } = renderAt(`/studios/${UGC_ID}`)
    await userEvent.click(await screen.findByRole('button', { name: 'Créer un projet' }))
    expect(await title('Produit')).toBeVisible()
    expect(router.state.location.pathname).toBe(url('produit'))
    expect(api.calls.find(({ method }) => method === 'POST')?.body).toEqual({ studio_id: UGC_ID })
    expect(screen.getByText(/Étape 1 sur 7/)).toBeVisible()
    expect(within(stepper()).getAllByRole('listitem')).toHaveLength(7)
  })

  it('une étape verrouillée n’a pas de lien et renvoie vers celle à valider', async () => {
    api.projects = [makeProject(1)]
    const { router } = renderAt(url('storyboard'))
    expect(await screen.findByText(/Validez d’abord « Script »/)).toBeVisible()
    expect(screen.queryByRole('textbox', { name: 'Texte du bandeau' })).not.toBeInTheDocument()
    expect(within(stepper()).getAllByRole('link')).toHaveLength(2)
    await userEvent.click(screen.getByRole('link', { name: 'Ouvrir « Script »' }))
    expect(router.state.location.pathname).toBe(url('script'))
  })

  it('enregistre seul après la frappe, une fois, dans le bon espace', async () => {
    api.projects = [editing()]
    renderAt(url('apercu'))
    await write('Sérum')
    expect(api.saves()).toEqual([])
    expect(await screen.findByText('Enregistré', {}, { timeout: 3000 })).toBeVisible()
    expect(api.saves()).toEqual([{ path: 'editor', cta_text: 'Sérum' }])
    expect(api.calls.find(({ method }) => method === 'PUT')?.workspace).toBe(WORKSPACE)
    expect(await banner()).toHaveValue('Sérum')
  })

  it('valider envoie d’abord la saisie en attente', async () => {
    api.projects = [editing()]
    api.montage = makeMontage({ renders: [makeRender('e1')] })
    renderAt(url('apercu'))
    await write('Sérum')
    await userEvent.click(screen.getByRole('button', { name: 'Terminer' }))
    expect(await screen.findByText('Étape validée.')).toBeVisible()
    const writes = api.calls.filter(({ method }) => method !== 'GET').map(({ method }) => method)
    expect(writes).toEqual(['PUT', 'POST'])
    expect(within(stepper()).getByRole('link', { name: /Aperçu.*validée/ })).toBeVisible()
  })

  it('un enregistrement raté garde la saisie, bloque la validation et se relance', async () => {
    api.projects = [editing()]
    api.montage = makeMontage({ renders: [makeRender('e1')] })
    api.failNextSave = true
    renderAt(url('apercu'))
    await write('Sérum')
    await userEvent.click(screen.getByRole('button', { name: 'Terminer' }))
    expect(await screen.findByText('Non enregistré')).toBeVisible()
    expect(await banner()).toHaveValue('Sérum')
    expect(api.calls.some(({ method }) => method === 'POST')).toBe(false)
    await userEvent.click(screen.getByRole('button', { name: 'Réessayer' }))
    expect(await screen.findByText('Enregistré')).toBeVisible()
  })

  it('quitter l’étape envoie la saisie ; y revenir aussitôt la montre', async () => {
    api.projects = [editing()]
    renderAt(url('apercu'))
    await write('Hook')
    await userEvent.click(within(stepper()).getByRole('link', { name: /Produit/ }))
    expect(await title('Produit')).toBeVisible()
    await userEvent.click(within(stepper()).getByRole('link', { name: /Aperçu/ }))
    expect(await banner()).toHaveValue('Hook')
    await waitFor(() => {
      expect(api.saves()).toEqual([{ path: 'editor', cta_text: 'Hook' }])
    })
  })

  it('revenir plus tard ouvre la bonne étape avec ses données', async () => {
    api.projects = [editing()]
    const first = renderAt(url('apercu'))
    await write('Hook')
    await screen.findByText('Enregistré', {}, { timeout: 3000 })
    first.unmount()

    const { router } = renderAt(`/projets/${PROJECT_ID}`)
    expect(await title('Aperçu & Export')).toBeVisible()
    expect(router.state.location.pathname).toBe(url('apercu'))
    expect(await banner()).toHaveValue('Hook')
  })

  it('rouvrir le Storyboard liste les étapes à refaire avant de les remettre à faire', async () => {
    api.projects = [makeProject(7)]
    renderAt(url('storyboard'))
    await userEvent.click(await screen.findByRole('button', { name: 'Modifier cette étape' }))

    const dialog = screen.getByRole('dialog', { name: 'Modifier « Storyboard » ?' })
    const list = within(dialog).getByRole('list', { name: 'Étapes à refaire' })
    expect(
      within(list)
        .getAllByRole('listitem')
        .map((item) => item.textContent),
    ).toEqual(['Génération', 'Aperçu & Export'])
    await userEvent.click(within(dialog).getByRole('button', { name: 'Annuler' }))
    expect(api.calls.some(({ method }) => method === 'POST')).toBe(false)

    await userEvent.click(screen.getByRole('button', { name: 'Modifier cette étape' }))
    await userEvent.click(screen.getByRole('button', { name: 'Modifier l’étape' }))
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: 'Modifier cette étape' })).toBeNull()
    })
    expect(screen.getByRole('button', { name: /Valider le storyboard/ })).toBeVisible()
    expect(within(stepper()).getAllByRole('link')).toHaveLength(5)
  })

  it('le panneau de droite change le nom, le ratio et la durée', async () => {
    api.projects = [makeProject()]
    renderAt(url('produit'))
    const name = await screen.findByRole('textbox', { name: 'Nom du projet' })
    await userEvent.clear(name)
    await userEvent.type(name, 'Huile{Enter}')
    await userEvent.click(screen.getByRole('radio', { name: '1:1' }))
    await userEvent.click(screen.getByRole('radio', { name: '30 s' }))
    await waitFor(() => {
      expect(screen.getByRole('radio', { name: '30 s' })).toBeChecked()
    })
    expect(api.projects[0]).toMatchObject({ name: 'Huile', ratio: '1:1', target_duration_s: 30 })
  })

  it('un Client consulte sans pouvoir modifier', async () => {
    role = 'client_viewer'
    api.projects = [makeProject(6)]
    renderAt(url('apercu'))
    expect(await banner()).toHaveAttribute('readonly')
    expect(screen.queryByRole('button', { name: /Valider/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('radio', { name: '1:1' })).not.toBeInTheDocument()
  })
})

describe('liste des projets', () => {
  const other = '0b6d6a2e-1c1f-4b5e-9a51-6d1f3c2a1002'

  it('filtre, cherche par nom et ouvre à l’étape en cours', async () => {
    api.projects = [
      makeProject(1),
      makeProject(7, { id: other, name: 'Pulse X', status: 'exported' }),
    ]
    const { router } = renderAt('/projets')
    const serum = await screen.findByRole('link', { name: 'Sérum Éclat' })
    expect(serum).toHaveAttribute('href', url('script'))

    await userEvent.click(screen.getByRole('button', { name: 'Exportés' }))
    expect(router.state.location.search).toBe('?filtre=exportes')
    await waitFor(() => {
      expect(screen.queryByRole('link', { name: 'Sérum Éclat' })).not.toBeInTheDocument()
    })
    expect(screen.getByRole('link', { name: 'Pulse X' })).toBeVisible()

    await userEvent.type(screen.getByRole('searchbox'), 'zzz')
    expect(await screen.findByText('Aucun projet ne correspond.')).toBeVisible()
  })

  it('duplique et supprime après confirmation', async () => {
    api.projects = [makeProject(1)]
    renderAt('/projets')
    await userEvent.click(await screen.findByRole('button', { name: 'Actions pour Sérum Éclat' }))
    await userEvent.click(screen.getByRole('button', { name: 'Dupliquer' }))
    expect(await screen.findByRole('link', { name: 'Sérum Éclat (copie)' })).toBeVisible()

    await userEvent.click(screen.getByRole('button', { name: 'Actions pour Sérum Éclat' }))
    await userEvent.click(screen.getByRole('button', { name: 'Supprimer' }))
    const dialog = screen.getByRole('dialog', { name: 'Supprimer ce projet ?' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Supprimer' }))
    await waitFor(() => {
      expect(screen.queryByRole('link', { name: 'Sérum Éclat' })).not.toBeInTheDocument()
    })
    expect(api.projects.map(({ name }) => name)).toEqual(['Sérum Éclat (copie)'])
    expect(await screen.findByText('Projet supprimé')).toBeVisible()
  })

  it('« Reprendre » montre aussi un projet d’un autre espace, et y bascule', async () => {
    const mine = '0b6d6a2e-1c1f-4b5e-9a51-6d1f3c2a1003'
    otherSpaces = [{ id: MY_SPACE, name: 'Mon espace', kind: 'personal', role: 'owner' }]
    api.elsewhere = [
      {
        ...makeProject(1, { id: mine, name: 'Sérum · UGC Studio' }),
        workspace: { id: MY_SPACE, name: 'Mon espace', kind: 'personal' },
      },
    ]
    const { router } = renderAt('/')
    const section = await screen.findByRole('region', { name: 'Reprendre' })
    const card = within(section).getByRole('link', { name: 'Sérum · UGC Studio' })
    expect(within(section).getByText('Mon espace')).toBeVisible()
    await userEvent.click(card)
    expect(useActiveWorkspaceStore.getState().workspaceId).toBe(MY_SPACE)
    expect(router.state.location.pathname).toBe(`/projets/${mine}/script`)
  })

  it('la page Projets signale les projets en cours des autres espaces', async () => {
    otherSpaces = [{ id: MY_SPACE, name: 'Mon espace', kind: 'personal', role: 'owner' }]
    api.elsewhere = [
      { ...makeProject(1), workspace: { id: MY_SPACE, name: 'Mon espace', kind: 'personal' } },
    ]
    renderAt('/projets')
    expect(await screen.findByText(/Projets de l’espace/)).toHaveTextContent('Lumi Skin')
    await userEvent.click(
      await screen.findByRole('button', { name: '1 projet en cours dans Mon espace' }),
    )
    expect(useActiveWorkspaceStore.getState().workspaceId).toBe(MY_SPACE)
  })

  it('l’accueil propose de reprendre les projets en cours', async () => {
    api.projects = [
      makeProject(2),
      makeProject(7, { id: other, name: 'Pulse X', status: 'exported' }),
    ]
    renderAt('/')
    const section = await screen.findByRole('region', { name: 'Reprendre' })
    expect(within(section).getByRole('link', { name: 'Sérum Éclat' })).toHaveAttribute(
      'href',
      url('casting'),
    )
    expect(within(section).queryByRole('link', { name: 'Pulse X' })).not.toBeInTheDocument()
  })
})

it('timeAgo écrit une date relative en français', () => {
  const now = Date.parse('2026-12-19T12:00:00Z')
  expect(timeAgo('2026-12-19T12:00:20Z', now)).toBe('à l’instant')
  expect(timeAgo('2026-12-19T11:48:00Z', now)).toBe('il y a 12 minutes')
  expect(timeAgo('2026-12-18T11:00:00Z', now)).toBe('hier')
  expect(timeAgo('2026-11-21T11:00:00Z', now)).toBe('21 nov. 2026')
})

describe('qualité de la vidéo', () => {
  const quality = (name: RegExp) => screen.findByRole('radio', { name })

  it('montre le prix de chaque qualité et l’estimation suit le choix et la durée', async () => {
    api.projects = [makeProject(0, { target_duration_s: 15 })]
    renderAt(url('produit'))
    expect(await quality(/360p.*à partir de 15 crédits/)).toBeChecked()
    expect(screen.queryByRole('radio', { name: /1080p/ })).not.toBeInTheDocument()
    expect(screen.getByText('Vidéo : environ 15 crédits')).toBeVisible()
    expect(screen.getByText(/Fiches et voix en plus\. Solde : 50 crédits/)).toBeVisible()

    await userEvent.click(await quality(/720p/))
    expect(await screen.findByText('Vidéo : environ 45 crédits')).toBeVisible()
    expect(api.calls.find(({ method }) => method === 'PATCH')?.body).toEqual({
      video_quality: '720p',
    })
    await userEvent.click(screen.getByRole('radio', { name: '60 s' }))
    expect(await screen.findByText('Vidéo : environ 180 crédits')).toBeVisible()
  })

  it('ne se change plus quand la génération est lancée', async () => {
    api.projects = [makeProject(0, { can_change_quality: false })]
    renderAt(url('produit'))
    expect(await quality(/360p/)).toBeDisabled()
    expect(screen.getByText(/la qualité ne peut plus changer/)).toBeVisible()
  })
})
