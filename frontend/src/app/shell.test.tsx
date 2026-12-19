import type { Session } from '@supabase/supabase-js'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi, type MockInstance } from 'vitest'

import { Toaster } from '@/components/ui/Toast'
import type { Me } from '@/features/accounts/api'
import { AuthContext } from '@/features/auth/useAuth'
import { catalogReply, DRAMA_ID, UGC_ID, UNKNOWN_ID } from '@/features/catalog/fixtures'
import { FakeProjects, makeProject, PROJECT_ID } from '@/features/projects/fixtures'
import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'
import { useApplyTheme, useThemeStore } from '@/lib/theme'

import { routes } from './routes'

const ME: Me = {
  id: 'u1',
  email: 'aicha@neem.studio',
  display_name: 'Aïcha',
  avatar_url: null,
  is_platform_admin: false,
  workspaces: [
    { id: '11111111-0000-4000-8000-000000000000', name: 'Lumi Skin', kind: 'brand', role: 'admin' },
  ],
}

function Root({ children }: { children: React.ReactNode }) {
  useApplyTheme()
  return children
}

function renderAt(path: string) {
  const session = { access_token: 'jeton', user: { id: 'u1', email: ME.email } } as Session
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <AuthContext.Provider value={{ session, signOut: () => Promise.resolve() }}>
        <Root>
          <RouterProvider router={router} />
          <Toaster />
        </Root>
      </AuthContext.Provider>
    </QueryClientProvider>,
  )
  return router
}

let consoleError: MockInstance<typeof console.error>

beforeEach(() => {
  useActiveWorkspaceStore.setState({ workspaceId: null })
  useThemeStore.setState({ preference: 'dark' })
  document.documentElement.dataset.theme = 'dark'
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  window.scrollTo = () => undefined
  consoleError = vi.spyOn(console, 'error')
  vi.stubGlobal('fetch', (path: string) => {
    const known = catalogReply(path) ?? new FakeProjects([makeProject(1)]).reply(path)
    if (known) return Promise.resolve(known)
    const replies: Record<string, unknown> = {
      '/api/me': ME,
      '/api/health': { status: 'ok', version: '0.1.0' },
    }
    const body = replies[path.split('?')[0] ?? '']
    return Promise.resolve(new Response(JSON.stringify(body ?? []), { status: 200 }))
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
  consoleError.mockRestore()
})

describe('routes du shell', () => {
  it.each([
    ['/', /Bonjour/],
    ['/studios', 'Studios guidés'],
    [`/studios/${UGC_ID}`, 'UGC Studio'],
    [`/studios/${UNKNOWN_ID}`, 'Studio introuvable'],
    ['/studios/ugc', 'Studio introuvable'],
    ['/meta-ads', 'Meta Ads'],
    ['/tiktok-reels', 'TikTok & Reels'],
    ['/projets', 'Projets'],
    [`/projets/${PROJECT_ID}/script`, 'Script'],
    ['/projets/abc/script', 'Projet introuvable'],
    ['/talents', 'AI Talent'],
    ['/audio', 'Audio'],
    ['/credits', 'Crédits & abonnement'],
    ['/parametres', 'Paramètres'],
    ['/parametres/langue', 'Paramètres'],
    ['/admin/utilisateurs', 'Administration'],
  ])('%s affiche son titre sans erreur console', async (path, title) => {
    renderAt(path)
    expect(await screen.findByRole('heading', { level: 1, name: title })).toBeVisible()
    expect(consoleError).not.toHaveBeenCalled()
  })

  it('navigue depuis la barre du haut et marque la rubrique active', async () => {
    const router = renderAt('/')
    const nav = await screen.findByRole('navigation', { name: 'Navigation principale' })
    await userEvent.click(within(nav).getByRole('link', { name: 'Projects' }))
    expect(router.state.location.pathname).toBe('/projets')
    expect(within(nav).getByRole('link', { name: 'Projects' })).toHaveAttribute(
      'aria-current',
      'page',
    )

    await userEvent.click(within(nav).getByRole('button', { name: 'Studios' }))
    await userEvent.click(screen.getByRole('link', { name: 'Drama Studio' }))
    expect(router.state.location.pathname).toBe(`/studios/${DRAMA_ID}`)
    expect(await screen.findByRole('heading', { level: 1, name: 'Drama Studio' })).toBeVisible()
  })

  it('la barre d’onglets mobile mène aux projets et ouvre le menu', async () => {
    const router = renderAt('/')
    const tabs = await screen.findByRole('navigation', { name: 'Navigation mobile' })
    await userEvent.click(within(tabs).getByRole('link', { name: 'Projets' }))
    expect(router.state.location.pathname).toBe('/projets')

    await userEvent.click(within(tabs).getByRole('button', { name: 'Plus' }))
    const menu = screen.getByRole('dialog', { name: 'Menu' })
    await userEvent.click(within(menu).getByRole('link', { name: /Crédits & abonnement/ }))
    expect(router.state.location.pathname).toBe('/credits')
    expect(screen.queryByRole('dialog', { name: 'Menu' })).not.toBeInTheDocument()
  })
})

describe('thème', () => {
  it('le bouton soleil/lune bascule et mémorise le choix', async () => {
    renderAt('/')
    await userEvent.click(await screen.findByRole('button', { name: 'Passer en thème Jour' }))
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(localStorage.getItem('neem-theme')).toContain('"light"')

    await userEvent.click(screen.getByRole('button', { name: 'Passer en thème Nuit' }))
    expect(document.documentElement.dataset.theme).toBe('dark')
  })

  it('le mode Système suit la préférence du système', async () => {
    const listeners: (() => void)[] = []
    let light = true
    vi.stubGlobal('matchMedia', (media: string) => ({
      get matches() {
        return light
      },
      media,
      addEventListener: (_: string, listener: () => void) => listeners.push(listener),
      removeEventListener: () => undefined,
    }))
    renderAt('/')
    await userEvent.click(await screen.findByRole('button', { name: 'Profil' }))
    await userEvent.click(screen.getByRole('radio', { name: 'Système' }))
    expect(document.documentElement.dataset.theme).toBe('light')

    light = false
    act(() => {
      listeners.forEach((listener) => {
        listener()
      })
    })
    await waitFor(() => {
      expect(document.documentElement.dataset.theme).toBe('dark')
    })
  })
})

it('le bouton de recherche annonce son arrivée prochaine', async () => {
  renderAt('/')
  await userEvent.click(await screen.findByRole('button', { name: 'Rechercher' }))
  expect(await screen.findByText('La recherche rapide arrive bientôt.')).toBeVisible()
})
