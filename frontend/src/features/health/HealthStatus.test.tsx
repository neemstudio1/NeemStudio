import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { HealthStatus } from './HealthStatus'

function renderWithQuery() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <HealthStatus />
    </QueryClientProvider>,
  )
}

function mockFetch(status: number, body: unknown) {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.resolve(new Response(JSON.stringify(body), { status }))),
  )
}

describe('HealthStatus', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('affiche « API OK » quand /api/health répond', async () => {
    mockFetch(200, { status: 'ok', version: '0.1.0' })
    renderWithQuery()
    expect(await screen.findByText(/API OK/)).toBeInTheDocument()
    expect(fetch).toHaveBeenCalledWith('/api/health', expect.anything())
  })

  it('affiche le message d’erreur de l’API', async () => {
    mockFetch(503, { error: { code: 'unavailable', message: 'Maintenance' } })
    renderWithQuery()
    expect(await screen.findByText(/API injoignable — Maintenance/)).toBeInTheDocument()
  })
})
