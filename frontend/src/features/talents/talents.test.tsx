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
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

import type { Talent, TalentSummary } from './api'

const WORKSPACE = '11111111-0000-4000-8000-000000000000'
const AICHA = '2bb475e6-c0db-4d8c-bd98-957936e532df'
const KOFI = 'eabab93b-76bc-465b-9f2f-c5c7ac3cc5d7'
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

const summary = (id: string, name: string, tags: TalentSummary['tags']): TalentSummary => ({
  id,
  name,
  gender: 'female',
  age: 26,
  city: 'Abidjan',
  country: 'CI',
  role_label: 'Testeuse beauté',
  tags,
  portrait_url: `https://cdn.test/${id}.webp`,
  is_public: true,
  is_ready: true,
})

const AICHA_CARD = summary(AICHA, 'Aïcha K.', ['ugc', 'beauty'])
const KOFI_CARD = summary(KOFI, 'Kofi A.', ['tech'])
const LIST = [AICHA_CARD, KOFI_CARD]

const aicha: Talent = {
  ...AICHA_CARD,
  style: 'Naturel, lin clair, bijoux fins',
  personality: 'Chaleureuse, spontanée, parle vite',
  sheet_url: null,
  from_photo: false,
  views: [
    { slot: 'face', label: 'Face', url: 'https://cdn.test/face.webp' },
    { slot: 'profile', label: 'Profil', url: 'https://cdn.test/profile.webp' },
  ],
  expressions: [{ slot: 'expression_1', label: 'Neutre', url: 'https://cdn.test/e1.webp' }],
  usage_count: 0,
  can_edit: false,
}

let calls: string[]

function reply(path: string): Response | undefined {
  if (!path.startsWith('/api/talents')) return undefined
  calls.push(path)
  if (path === `/api/talents/${AICHA}`) return json(aicha)
  if (path.includes('tag=tech')) return json([KOFI_CARD])
  return json(LIST)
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
  calls = []
  useActiveWorkspaceStore.setState({ workspaceId: WORKSPACE })
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  window.scrollTo = () => undefined
  vi.stubGlobal('fetch', (path: string) => {
    const me = {
      id: 'u1',
      email: 'a@b.c',
      display_name: 'Aïcha',
      avatar_url: null,
      is_platform_admin: false,
      workspaces: [{ id: WORKSPACE, name: 'Lumi Skin', kind: 'brand', role: 'creative' }],
    }
    return Promise.resolve(
      catalogReply(path) ?? reply(path) ?? (path === '/api/me' ? json(me) : json([])),
    )
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('page AI Talent', () => {
  it('affiche les talents avec leur portrait, et filtre par univers', async () => {
    renderAt('/talents')
    const list = await screen.findByRole('list', { name: 'Talents' })
    expect(within(list).getAllByRole('listitem')).toHaveLength(2)
    expect(within(list).getByText('Aïcha K.')).toBeVisible()
    expect(screen.getByText('2 talents')).toBeVisible()

    await userEvent.click(screen.getByRole('button', { name: 'Tech' }))
    await waitFor(() => {
      expect(within(screen.getByRole('list', { name: 'Talents' })).queryByText('Aïcha K.')).toBe(
        null,
      )
    })
    expect(calls).toContain('/api/talents?tag=tech')
  })

  it('ouvre la fiche : identité et fiche personnage, sans voix', async () => {
    renderAt('/talents')
    await userEvent.click(await screen.findByRole('button', { name: /Aïcha K\./ }))
    const drawer = await screen.findByRole('dialog', { name: 'Aïcha K.' })
    expect(await within(drawer).findByText('Naturel, lin clair, bijoux fins')).toBeVisible()
    expect(within(drawer).getByText('Femme')).toBeVisible()
    expect(within(drawer).getByText('Profil')).toBeVisible()
    expect(within(drawer).getByText('Neutre')).toBeVisible()
    expect(within(drawer).queryByRole('button', { name: 'Écouter' })).toBeNull()
    expect(within(drawer).getByRole('link', { name: /Utiliser dans un projet/ })).toBeVisible()
  })

  it('la fiche s’ouvre depuis un lien partagé et se ferme', async () => {
    renderAt(`/talents?talent=${AICHA}`)
    const drawer = await screen.findByRole('dialog', { name: 'Aïcha K.' })
    await userEvent.click(within(drawer).getByRole('button', { name: 'Fermer' }))
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })
  })
})
