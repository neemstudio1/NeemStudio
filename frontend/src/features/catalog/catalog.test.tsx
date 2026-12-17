import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState, type ReactNode } from 'react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { catalogReply, UGC_ID } from './fixtures'
import { FormatsPage } from './FormatsPage'
import { costLabel } from './labels'
import { ModelPicker } from './ModelPicker'
import { StudioPage } from './StudioPage'
import { StudiosPage } from './StudiosPage'

function renderRoutes(path: string, element: ReactNode, pattern: string) {
  const router = createMemoryRouter(
    [
      { path: pattern, element },
      { path: '/studios/:id', element: <StudioPage /> },
    ],
    { initialEntries: [path] },
  )
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  return router
}

beforeEach(() => {
  vi.stubGlobal('fetch', (path: string) =>
    Promise.resolve(catalogReply(path) ?? new Response('[]', { status: 200 })),
  )
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('costLabel', () => {
  it('écrit le coût à la française, au pluriel à partir de 2', () => {
    expect(costLabel({ credit_cost: '1.50', pricing_unit: 'per_image' })).toBe('1,5 crédit / image')
    expect(costLabel({ credit_cost: '6.00', pricing_unit: 'per_5s_video' })).toBe(
      '6 crédits / 5 s de vidéo',
    )
  })
})

describe('bibliothèque des Studios', () => {
  it('filtre par catégorie et garde le filtre dans l’URL', async () => {
    const router = renderRoutes('/studios', <StudiosPage />, '/studios')
    expect(await screen.findByRole('link', { name: /UGC Studio/ })).toBeVisible()
    expect(screen.getByRole('link', { name: /Drama Studio/ })).toBeVisible()

    await userEvent.click(screen.getByRole('button', { name: /Storytelling/ }))
    expect(router.state.location.search).toBe('?categorie=story')
    expect(screen.queryByRole('link', { name: /UGC Studio/ })).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Drama Studio/ })).toBeVisible()
  })

  it('une carte mène à la fiche du Studio par son id', async () => {
    const router = renderRoutes('/studios', <StudiosPage />, '/studios')
    await userEvent.click(await screen.findByRole('link', { name: /UGC Studio/ }))
    expect(router.state.location.pathname).toBe(`/studios/${UGC_ID}`)
    expect(await screen.findByRole('heading', { level: 1, name: 'UGC Studio' })).toBeVisible()
  })
})

describe('fiche d’un Studio', () => {
  it('montre le parcours, le casting et les décors ; la création attend les projets', async () => {
    renderRoutes(`/studios/${UGC_ID}`, <StudioPage />, '/x')
    expect(await screen.findByRole('heading', { name: 'Le parcours · 7 étapes' })).toBeVisible()
    expect(screen.getByText('Aperçu & Export')).toBeVisible()
    expect(screen.getByText('Créateur')).toBeVisible()
    expect(screen.getByText('Salon')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Créer un projet' })).toBeDisabled()
  })
})

describe('catalogue des formats', () => {
  it('groupe par catégorie, filtre, cherche sans accents', async () => {
    renderRoutes('/meta-ads', <FormatsPage channel="meta" />, '/meta-ads')
    expect(await screen.findByRole('heading', { name: /Images statiques/ })).toBeVisible()
    expect(screen.getByRole('heading', { name: /Vidéos courtes/ })).toBeVisible()

    await userEvent.type(screen.getByRole('searchbox', { name: 'Rechercher un format' }), 'demo')
    expect(screen.getByText('Démo rapide')).toBeVisible()
    expect(screen.queryByText('Image produit')).not.toBeInTheDocument()

    await userEvent.clear(screen.getByRole('searchbox'))
    await userEvent.type(screen.getByRole('searchbox'), 'zzz')
    expect(screen.getByText(/Aucun format ne correspond/)).toBeVisible()
  })

  it('un format vidéo mène à son Studio ; sans Studio, il est « Bientôt »', async () => {
    const router = renderRoutes('/meta-ads', <FormatsPage channel="meta" />, '/meta-ads')
    const section = await screen.findByRole('region', { name: /Vidéos courtes/ })
    expect(within(section).getByText('Bientôt')).toBeVisible()
    await userEvent.click(within(section).getByRole('link', { name: /Témoignage UGC/ }))
    expect(router.state.location.pathname).toBe(`/studios/${UGC_ID}`)
  })
})

describe('ModelPicker', () => {
  function Harness() {
    const [value, setValue] = useState<string | null>(null)
    return (
      <>
        <ModelPicker kind="video" value={value} onChange={setValue} />
        <output>{value ?? 'aucun'}</output>
      </>
    )
  }

  it('liste les modèles avec leur coût et retient le choix', async () => {
    renderRoutes('/', <Harness />, '/')
    const group = await screen.findByRole('group', { name: 'Modèle IA' })
    expect(within(group).getByText('6 crédits / 5 s de vidéo')).toBeVisible()
    await userEvent.click(within(group).getByRole('radio', { name: /Seedance/ }))
    expect(screen.getByRole('status')).toHaveTextContent('m2')
  })
})
