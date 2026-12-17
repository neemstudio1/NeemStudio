import type { Session } from '@supabase/supabase-js'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { AppLayout } from '@/app/AppLayout'
import { HomePage } from '@/app/HomePage'
import { AuthContext } from '@/features/auth/useAuth'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

import type { Me, Member } from './api'
import { InvitationPage } from './InvitationPage'
import { TeamPage } from './TeamPage'

const LUMI = '11111111-0000-4000-8000-000000000000'
const PULSE = '22222222-0000-4000-8000-000000000000'

const ME: Me = {
  id: 'u1',
  email: 'aicha@neem.studio',
  display_name: 'Aïcha',
  avatar_url: null,
  is_platform_admin: false,
  workspaces: [
    { id: LUMI, name: 'Lumi Skin', kind: 'brand', role: 'admin' },
    { id: PULSE, name: 'Pulse X', kind: 'brand', role: 'creative' },
  ],
}

const member = (name: string, role: Member['role']): Member => ({
  user_id: name,
  email: `${name.toLowerCase()}@neem.studio`,
  display_name: name,
  avatar_url: null,
  role,
  joined_at: '2026-12-01T00:00:00Z',
  is_owner: false,
})

interface Call {
  method: string
  path: string
  workspace: string | null
  body: unknown
}

type Reply = [status: number, body: unknown]
let calls: Call[]
let routes: Record<string, Reply>

function renderApp(path: string, signOut = vi.fn(() => Promise.resolve())) {
  const session = { access_token: 'jeton', user: { id: 'u1', email: ME.email } } as Session
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <AuthContext.Provider value={{ session, signOut }}>
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route path="/invitation/:token" element={<InvitationPage />} />
            <Route element={<AppLayout />}>
              <Route path="/" element={<HomePage />} />
              <Route path="/parametres/equipe" element={<TeamPage />} />
            </Route>
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
  return { signOut }
}

beforeEach(() => {
  localStorage.clear()
  useActiveWorkspaceStore.setState({ workspaceId: null })
  // jsdom n'implémente pas toujours les fenêtres modales natives.
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  calls = []
  routes = {
    'GET /api/health': [200, { status: 'ok', version: '0.1.0' }],
    'GET /api/me': [200, ME],
    [`GET /api/workspaces/${LUMI}/members`]: [
      200,
      [member('Aicha', 'admin'), member('Kofi', 'creative')],
    ],
    [`GET /api/workspaces/${LUMI}/invitations`]: [200, []],
    [`GET /api/workspaces/${PULSE}/members`]: [200, [member('Nadia', 'admin')]],
  }
  vi.stubGlobal('fetch', (path: string, init: RequestInit) => {
    const method = init.method ?? 'GET'
    calls.push({
      method,
      path,
      workspace: new Headers(init.headers).get('X-Workspace-Id'),
      body: typeof init.body === 'string' ? JSON.parse(init.body) : undefined,
    })
    const [status, body] = routes[`${method} ${path}`] ?? [404, {}]
    return Promise.resolve(new Response(status === 204 ? null : JSON.stringify(body), { status }))
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('espace actif', () => {
  it('change les données affichées et l’en-tête X-Workspace-Id', async () => {
    renderApp('/parametres/equipe')
    expect(await screen.findByText('Kofi')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: /Espace actif : Lumi Skin/ }))
    await userEvent.click(screen.getByRole('button', { name: /Pulse X/ }))

    expect(await screen.findByText('Nadia')).toBeInTheDocument()
    expect(screen.queryByText('Kofi')).not.toBeInTheDocument()
    const last = calls.filter(({ path }) => path.endsWith('/members')).at(-1)
    expect(last?.workspace).toBe(PULSE)
    expect(localStorage.getItem('neem-workspace')).toContain(PULSE)
  })

  it('oublie un espace mémorisé devenu inaccessible', async () => {
    useActiveWorkspaceStore.setState({ workspaceId: 'espace-quitté' })
    renderApp('/')
    expect(await screen.findByRole('button', { name: /Espace actif : Lumi Skin/ })).toBeVisible()
    expect(useActiveWorkspaceStore.getState().workspaceId).toBe(LUMI)
  })
})

describe('équipe', () => {
  it('cache la gestion à un membre non administrateur', async () => {
    useActiveWorkspaceStore.setState({ workspaceId: PULSE })
    renderApp('/parametres/equipe')
    expect(await screen.findByText('Nadia')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Inviter' })).not.toBeInTheDocument()
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
    expect(calls.some(({ path }) => path.endsWith('/invitations'))).toBe(false)
  })

  it('envoie une invitation', async () => {
    routes[`POST /api/workspaces/${LUMI}/invitations`] = [
      201,
      { id: 'i1', email: 'a@b.co', role: 'media_buyer', email_sent: true },
    ]
    renderApp('/parametres/equipe')
    await userEvent.click(await screen.findByRole('button', { name: 'Inviter' }))
    const dialog = within(screen.getByRole('dialog'))
    await userEvent.type(dialog.getByLabelText('E-mail'), 'a@b.co')
    await userEvent.selectOptions(dialog.getByRole('combobox'), 'media_buyer')
    await userEvent.click(dialog.getByRole('button', { name: 'Envoyer l’invitation' }))
    expect(await screen.findByText(/Invitation envoyée à a@b.co/)).toBeInTheDocument()
    expect(calls.find(({ method }) => method === 'POST')?.body).toEqual({
      email: 'a@b.co',
      role: 'media_buyer',
    })
  })

  it('ne propose ni rôle ni retrait pour le créateur d’un espace personnel', async () => {
    routes[`GET /api/workspaces/${LUMI}/members`] = [
      200,
      [{ ...member('Aicha', 'admin'), is_owner: true }, member('Kofi', 'creative')],
    ]
    renderApp('/parametres/equipe')
    expect(await screen.findByText('Propriétaire')).toBeVisible()
    expect(screen.queryByRole('combobox', { name: 'Rôle de Aicha' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Retirer Aicha|Quitter/ })).not.toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Rôle de Kofi' })).toBeVisible()
  })

  it('affiche le refus de l’API quand on rétrograde le dernier admin', async () => {
    routes[`PATCH /api/workspaces/${LUMI}/members/Aicha`] = [
      409,
      { error: { code: 'last_admin', message: 'L’espace doit garder un administrateur.' } },
    ]
    renderApp('/parametres/equipe')
    const select = await screen.findByRole('combobox', { name: 'Rôle de Aicha' })
    await userEvent.selectOptions(select, 'creative')
    expect(await screen.findByRole('alert')).toHaveTextContent('garder un administrateur')
    await waitFor(() => {
      expect(select).toHaveValue('admin')
    })
  })
})

describe('invitation', () => {
  it('rejoint l’espace et l’active', async () => {
    routes['GET /api/invitations/abc'] = [
      200,
      { workspace_name: 'Pulse X', inviter_name: 'Nadia', role: 'creative' },
    ]
    routes['POST /api/invitations/abc/accept'] = [200, ME.workspaces[1]]
    renderApp('/invitation/abc')
    await userEvent.click(await screen.findByRole('button', { name: 'Rejoindre l’espace' }))
    expect(await screen.findByRole('button', { name: /Espace actif : Pulse X/ })).toBeVisible()
  })

  it('propose de changer de compte si l’adresse ne correspond pas', async () => {
    routes['GET /api/invitations/abc'] = [
      403,
      { error: { code: 'invitation_other_email', message: 'Autre adresse' } },
    ]
    const { signOut } = renderApp('/invitation/abc')
    await userEvent.click(await screen.findByRole('button', { name: 'Changer de compte' }))
    expect(signOut).toHaveBeenCalled()
  })
})
