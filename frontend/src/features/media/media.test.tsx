import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useActiveWorkspaceStore } from '@/lib/activeWorkspace'

import { nextRefreshIn, useMedia, type Media } from './api'
import { useDataSaverStore } from './dataSaver'
import { MediaDropzone } from './MediaDropzone'
import { MediaImage } from './MediaImage'
import { checkFile, humanSize, mimeOf } from './rules'

const WS = '11111111-0000-4000-8000-000000000000'
const GB = 1024 ** 3

function file(name: string, type: string, size?: number): File {
  const created = new File(['contenu'], name, { type })
  if (size !== undefined) Object.defineProperty(created, 'size', { value: size })
  return created
}

function media(id: string, patch: Partial<Media> = {}): Media {
  return {
    id,
    kind: 'image',
    status: 'ready',
    source: 'upload',
    original_name: `${id}.png`,
    mime_type: 'image/png',
    size_bytes: 1000,
    width: 720,
    height: 480,
    duration_ms: null,
    created_at: new Date().toISOString(),
    url: `https://cdn.test/${id}.png`,
    thumbnail_url: `https://cdn.test/${id}.thumb.webp`,
    urls_expire_at: new Date(Date.now() + 3600_000).toISOString(),
    ...patch,
  }
}

function wrapper({ children }: { children: ReactNode }) {
  return (
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      {children}
    </QueryClientProvider>
  )
}

describe('contrôle des fichiers', () => {
  it('refuse un .exe avec la liste des formats acceptés', () => {
    const result = checkFile(file('setup.exe', 'application/x-msdownload'), ['image', 'video'])
    expect(result).toEqual({
      ok: false,
      message: 'Ce type de fichier n’est pas accepté. Formats acceptés : JPG, PNG, WebP, MP4, MOV.',
    })
  })

  it('refuse une vidéo de 2 Go avec le même message que l’API', () => {
    const result = checkFile(file('pub.mp4', 'video/mp4', 2 * GB), ['video'])
    expect(result).toEqual({
      ok: false,
      message: 'Fichier trop lourd (2,0 Go). Maximum pour une vidéo : 500 Mo.',
    })
  })

  it('reconnaît les types par l’extension quand le navigateur n’en donne pas', () => {
    expect(mimeOf(file('voix.m4a', ''))).toBe('audio/mp4')
    expect(mimeOf(file('clip.MOV', ''))).toBe('video/quicktime')
    expect(mimeOf(file('photo.jpg', 'image/jpg'))).toBe('image/jpeg')
    // Un type déclaré mais refusé n'est pas rattrapé par l'extension.
    expect(mimeOf(file('faux.png', 'application/x-msdownload'))).toBeNull()
  })

  it('accepte un fichier valide et refuse une nature non demandée', () => {
    expect(checkFile(file('a.png', 'image/png'), ['image'])).toMatchObject({ ok: true })
    expect(checkFile(file('a.mp3', 'audio/mpeg'), ['image'])).toMatchObject({ ok: false })
    expect(humanSize(15 * 1024 * 1024)).toBe('15 Mo')
  })
})

describe('renouvellement des URL', () => {
  it('redemande vite tant qu’une miniature est attendue', () => {
    expect(nextRefreshIn([media('a', { thumbnail_url: null })])).toBe(1500)
  })

  it('renouvelle 5 min avant l’expiration, et pas du tout sans URL', () => {
    // Le média d'abord : son expiration ne doit pas dépasser « now » + 1 h, même d'1 ms.
    const medias = [media('a')]
    const delay = nextRefreshIn(medias, Date.now())
    expect(delay).toBeGreaterThan(54 * 60_000)
    expect(delay).toBeLessThanOrEqual(55 * 60_000)
    expect(nextRefreshIn([media('a', { status: 'failed', url: null, urls_expire_at: null })])).toBe(
      false,
    )
  })

  it('n’attend pas indéfiniment une miniature qui ne vient pas', () => {
    const old = new Date(Date.now() - 10 * 60_000).toISOString()
    const delay = nextRefreshIn([media('a', { thumbnail_url: null, created_at: old })])
    expect(delay).toBeGreaterThan(60_000)
  })
})

interface Sent {
  method: string
  url: string
  headers: Record<string, string>
  body: unknown
}

let sent: Sent[]
let apiCalls: { method: string; path: string; workspace: string | null; body: unknown }[]

class FakeXhr {
  upload: { onprogress: ((event: ProgressEvent) => void) | null } = { onprogress: null }
  onload: (() => void) | null = null
  onerror: (() => void) | null = null
  onabort: (() => void) | null = null
  status = 0
  private request: Sent = { method: '', url: '', headers: {}, body: null }

  open(method: string, url: string) {
    this.request = { ...this.request, method, url }
  }
  setRequestHeader(name: string, value: string) {
    this.request.headers[name] = value
  }
  abort() {
    this.onabort?.()
  }
  send(body: unknown) {
    sent.push({ ...this.request, body })
    setTimeout(() => {
      this.upload.onprogress?.({ lengthComputable: true, loaded: 1, total: 2 } as ProgressEvent)
      this.status = 200
      this.onload?.()
    }, 0)
  }
}

beforeEach(() => {
  sent = []
  apiCalls = []
  useActiveWorkspaceStore.setState({ workspaceId: WS })
  useDataSaverStore.setState({ enabled: false })
  vi.stubGlobal('XMLHttpRequest', FakeXhr)
  URL.createObjectURL = () => 'blob:apercu'
  URL.revokeObjectURL = () => undefined
  vi.stubGlobal('fetch', (path: string, init: RequestInit) => {
    const method = init.method ?? 'GET'
    const body: unknown = typeof init.body === 'string' ? JSON.parse(init.body) : undefined
    apiCalls.push({
      method,
      path,
      workspace: new Headers(init.headers).get('X-Workspace-Id'),
      body,
    })
    const reply = (status: number, value: unknown) =>
      Promise.resolve(new Response(JSON.stringify(value), { status }))
    if (path === '/api/media/upload-url') {
      const { filename } = body as { filename: string }
      const id = filename.replace(/\W/g, '')
      return reply(201, {
        media: media(id, { status: 'uploading', url: null }),
        upload: {
          url: `https://storage.test/${id}`,
          method: 'PUT',
          headers: { 'Content-Type': 'image/png' },
        },
      })
    }
    const complete = /^\/api\/media\/(\w+)\/complete$/.exec(path)
    if (complete?.[1]) return reply(200, media(complete[1]))
    if (path.startsWith('/api/media?ids=')) {
      const ids = path.slice('/api/media?ids='.length).split(',')
      return reply(
        200,
        ids.map((id) => media(id)),
      )
    }
    return reply(404, {})
  })
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('MediaDropzone', () => {
  it('envoie chaque photo au stockage puis la fait vérifier par l’API', async () => {
    const uploaded = vi.fn()
    render(<MediaDropzone onUploaded={uploaded} />, { wrapper })
    const input = document.querySelector('input[type=file]') as HTMLInputElement
    const photos = ['a.png', 'b.png', 'c.png', 'd.png'].map((name) => file(name, 'image/png'))
    await userEvent.upload(input, photos)

    await waitFor(() => {
      expect(uploaded).toHaveBeenCalledTimes(4)
    })
    expect(sent.map((request) => request.url).sort()).toEqual([
      'https://storage.test/apng',
      'https://storage.test/bpng',
      'https://storage.test/cpng',
      'https://storage.test/dpng',
    ])
    expect(sent[0]?.headers).toEqual({ 'Content-Type': 'image/png' })
    expect(sent[0]?.body).toBeInstanceOf(File)
    const tickets = apiCalls.filter((call) => call.path === '/api/media/upload-url')
    expect(tickets[0]).toMatchObject({
      method: 'POST',
      workspace: WS,
      body: { kind: 'image', mime: 'image/png', size: 7, filename: 'a.png' },
    })
    expect(apiCalls.filter((call) => call.path.endsWith('/complete'))).toHaveLength(4)
    expect(await screen.findByText('4 fichiers importés.')).toBeInTheDocument()
  })

  it('refuse un .exe et une vidéo de 2 Go sans rien envoyer', async () => {
    render(<MediaDropzone kinds={['image', 'video']} />, { wrapper })
    const dropzone = screen.getByRole('button', { name: /glissez vos fichiers/i })
    fireEvent.drop(dropzone, {
      dataTransfer: {
        files: [
          file('setup.exe', 'application/x-msdownload'),
          file('pub.mp4', 'video/mp4', 2 * GB),
        ],
      },
    })
    const alerts = await screen.findAllByRole('alert')
    expect(alerts.map((alert) => alert.textContent)).toEqual([
      'Ce type de fichier n’est pas accepté. Formats acceptés : JPG, PNG, WebP, MP4, MOV.',
      'Fichier trop lourd (2,0 Go). Maximum pour une vidéo : 500 Mo.',
    ])
    expect(apiCalls).toHaveLength(0)
    expect(sent).toHaveLength(0)

    await userEvent.click(screen.getByRole('button', { name: 'Retirer setup.exe' }))
    expect(screen.getAllByRole('alert')).toHaveLength(1)
  })

  it('affiche le message de l’API quand elle refuse le fichier', async () => {
    const original = globalThis.fetch
    vi.stubGlobal('fetch', (path: string, init: RequestInit) =>
      path.endsWith('/complete')
        ? Promise.resolve(
            new Response(
              JSON.stringify({
                error: { code: 'media_unreadable', message: 'Ce fichier est illisible.' },
              }),
              { status: 422 },
            ),
          )
        : original(path, init),
    )
    render(<MediaDropzone />, { wrapper })
    const input = document.querySelector('input[type=file]') as HTMLInputElement
    await userEvent.upload(input, file('faux.png', 'image/png'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Ce fichier est illisible.')
  })
})

function Gallery({ ids }: { ids: string[] }) {
  const { data = [] } = useMedia(ids)
  return (
    <ul>
      {data.map((item) => (
        <li key={item.id}>
          <MediaImage media={item} alt={item.id} />
        </li>
      ))}
    </ul>
  )
}

describe('useMedia et MediaImage', () => {
  it('relit les médias dans l’ordre demandé, dans l’espace actif', async () => {
    render(<Gallery ids={['b', 'a']} />, { wrapper })
    const images = await screen.findAllByRole('img')
    expect(images.map((image) => image.getAttribute('alt'))).toEqual(['b', 'a'])
    expect(apiCalls[0]).toMatchObject({ path: '/api/media?ids=b,a', workspace: WS })
  })

  it('charge l’original en différé, avec un squelette jusqu’à l’affichage', async () => {
    render(<Gallery ids={['a']} />, { wrapper })
    const image = await screen.findByRole('img')
    expect(image).toHaveAttribute('src', 'https://cdn.test/a.png')
    expect(image).toHaveAttribute('loading', 'lazy')
    expect(image).toHaveClass('opacity-0')
    fireEvent.load(image)
    expect(image).toHaveClass('opacity-100')
  })

  it('montre la miniature en économie de données', async () => {
    useDataSaverStore.setState({ enabled: true })
    render(<Gallery ids={['a']} />, { wrapper })
    expect(await screen.findByRole('img')).toHaveAttribute('src', 'https://cdn.test/a.thumb.webp')
  })

  it('redemande les URL quand le stockage refuse une URL expirée', async () => {
    render(<Gallery ids={['a']} />, { wrapper })
    fireEvent.error(await screen.findByRole('img'))
    await waitFor(() => {
      expect(apiCalls.filter((call) => call.path === '/api/media?ids=a')).toHaveLength(2)
    })
  })
})
