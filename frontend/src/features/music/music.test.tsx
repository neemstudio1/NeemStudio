import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { Toaster } from '@/components/ui/Toast'
import type { Media } from '@/features/media/api'

import { makeTrack } from './fixtures'
import { ImportMusicModal } from './ImportMusicModal'

let duration: number
let sent: unknown[]
const onClose = vi.fn()

// L'envoi d'un fichier est testé avec les médias : ici, il est déjà arrivé.
vi.mock('@/features/media/MediaDropzone', () => ({
  MediaDropzone: ({ onUploaded }: { onUploaded: (media: Media) => void }) => (
    <button
      type="button"
      onClick={() => {
        onUploaded({ id: 'm1', original_name: 'afro_ete-2026.mp3', duration_ms: duration } as Media)
      }}
    >
      Choisir
    </button>
  ),
}))

vi.mock('@/features/accounts/api', async (original) => ({
  ...(await original<object>()),
  useActiveWorkspace: () => ({ id: 'espace' }),
}))

function open() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <ImportMusicModal onClose={onClose} />
      <Toaster />
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  duration = 200_000
  sent = []
  onClose.mockReset()
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  vi.stubGlobal('fetch', (path: string, init?: RequestInit) => {
    if (init?.method !== 'POST') return Promise.resolve(new Response('[]'))
    sent.push([path, JSON.parse(init.body as string)])
    return Promise.resolve(
      new Response(JSON.stringify(makeTrack('t1', { title: 'afro ete 2026' })), { status: 201 }),
    )
  })
})

describe('importer sa musique', () => {
  it('demande l’accord sur les droits avant d’ajouter', async () => {
    open()
    const add = screen.getByRole('button', { name: 'Ajouter' })
    await userEvent.click(screen.getByRole('button', { name: 'Choisir' }))
    expect(screen.getByRole('textbox', { name: 'Titre' })).toHaveValue('afro ete 2026')
    expect(add).toBeDisabled()
    await userEvent.click(screen.getByRole('checkbox', { name: /J’ai le droit/ }))
    await userEvent.click(add)
    await waitFor(() => {
      expect(onClose).toHaveBeenCalled()
    })
    expect(sent).toEqual([
      ['/api/music', { media_id: 'm1', title: 'afro ete 2026', rights_confirmed: true }],
    ])
  })

  it('refuse plus de 5 minutes', async () => {
    duration = 301_000
    open()
    await userEvent.click(screen.getByRole('checkbox', { name: /J’ai le droit/ }))
    await userEvent.click(screen.getByRole('button', { name: 'Choisir' }))
    expect(screen.getByRole('alert')).toHaveTextContent('5 minutes au plus')
    expect(screen.getByRole('button', { name: 'Ajouter' })).toBeDisabled()
  })
})
