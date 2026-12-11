import { AuthError, type Session } from '@supabase/supabase-js'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { apiFetch, ApiError } from '@/lib/api/client'
import { supabase } from '@/lib/supabase'

import { LoginPage } from './LoginPage'
import { ProtectedRoute } from './ProtectedRoute'
import { nextPath, withNext } from './redirect'
import { AuthContext } from './useAuth'

const SESSION = { access_token: 'jeton', user: { id: 'u1' } } as Session

function Location() {
  const { pathname, search } = useLocation()
  return <p data-testid="location">{pathname + search}</p>
}

function renderAt(path: string, session: Session | null | undefined) {
  render(
    <AuthContext.Provider value={{ session, signOut: () => Promise.resolve() }}>
      <MemoryRouter initialEntries={[path]}>
        <Location />
        <Routes>
          <Route path="/connexion" element={<LoginPage />} />
          <Route element={<ProtectedRoute />}>
            <Route path="*" element={<p>Contenu protégé</p>} />
          </Route>
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>,
  )
}

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('ProtectedRoute', () => {
  it('envoie un visiteur à la connexion en gardant la page demandée', () => {
    renderAt('/parametres/equipe', null)
    expect(screen.getByTestId('location')).toHaveTextContent(
      '/connexion?suite=%2Fparametres%2Fequipe',
    )
  })

  it('attend la lecture de la session avant de décider', () => {
    renderAt('/projets', undefined)
    expect(screen.getByTestId('location')).toHaveTextContent('/projets')
    expect(screen.queryByText('Contenu protégé')).not.toBeInTheDocument()
  })

  it('affiche la page à un utilisateur connecté', () => {
    renderAt('/projets', SESSION)
    expect(screen.getByText('Contenu protégé')).toBeInTheDocument()
  })
})

describe('LoginPage', () => {
  it('affiche les erreurs en français', async () => {
    vi.spyOn(supabase.auth, 'signInWithPassword').mockResolvedValue({
      data: { user: null, session: null },
      error: new AuthError('Invalid login credentials', 400, 'invalid_credentials'),
    })
    renderAt('/connexion', null)
    await userEvent.type(screen.getByLabelText('E-mail'), 'a@b.co')
    await userEvent.type(screen.getByLabelText('Mot de passe'), 'secret')
    await userEvent.click(screen.getByRole('button', { name: 'Se connecter' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('E-mail ou mot de passe incorrect.')
  })

  it('rouvre la page demandée une fois connecté', () => {
    renderAt('/connexion?suite=%2Fprojets', SESSION)
    expect(screen.getByTestId('location')).toHaveTextContent('/projets')
  })
})

describe('nextPath', () => {
  it.each(['https://evil.example', '//evil.example', '/\\evil.example', 'projets'])(
    'refuse une redirection externe : %s',
    (path) => {
      expect(nextPath(new URLSearchParams({ suite: path }))).toBe('/')
    },
  )

  it('conserve un chemin interne', () => {
    const query = new URLSearchParams(withNext('/connexion', '/a?b=1').split('?')[1])
    expect(nextPath(query)).toBe('/a?b=1')
  })
})

describe('apiFetch', () => {
  it('envoie le jeton et oublie la session sur un 401', async () => {
    vi.spyOn(supabase.auth, 'getSession').mockResolvedValue({
      data: { session: SESSION },
      error: null,
    })
    const signOut = vi.spyOn(supabase.auth, 'signOut').mockResolvedValue({ error: null })
    const sent: Headers[] = []
    vi.stubGlobal('fetch', (_url: string, init: RequestInit) => {
      sent.push(new Headers(init.headers))
      const body = { error: { code: 'unauthorized', message: 'Non' } }
      return Promise.resolve(new Response(JSON.stringify(body), { status: 401 }))
    })

    await expect(apiFetch('/me')).rejects.toBeInstanceOf(ApiError)
    expect(sent[0]?.get('Authorization')).toBe('Bearer jeton')
    expect(signOut).toHaveBeenCalledWith({ scope: 'local' })
  })
})
