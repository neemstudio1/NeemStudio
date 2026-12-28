/** Fausse bibliothèque de voix pour les tests : mêmes filtres que le serveur. */
import type { Voice } from './api'

const voice = (id: string, name: string, changes: Partial<Voice> = {}): Voice => ({
  id,
  name,
  description: `Description de ${name}`,
  gender: 'male',
  age: 'young',
  languages: ['fr', 'en'],
  accent: 'african',
  use: 'advertisement',
  is_active: true,
  ...changes,
})

export const TONY = voice('v-tony', 'Tony - Punchy Ad & Social')
export const ALIMATA = voice('v-alimata', 'Alimata - Professional and Welcoming', {
  gender: 'female',
  age: 'middle_aged',
  use: 'conversational',
})
export const MARK = voice('v-mark', 'Mark', { accent: 'american', languages: ['en'], age: null })
export const VOICES = [TONY, ALIMATA, MARK]

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200 })

/** undefined si le chemin n'est pas celui d'une voix. */
export function voicesReply(path: string): Response | undefined {
  const url = new URL(path, 'http://test')
  if (!url.pathname.startsWith('/api/voices')) return undefined
  if (url.pathname === '/api/voices/filters')
    return json({
      languages: [
        { value: 'en', count: 3 },
        { value: 'fr', count: 2 },
      ],
      accents: [
        { value: 'african', count: 2 },
        { value: 'american', count: 1 },
      ],
    })
  if (url.pathname.endsWith('/sample')) {
    const id = url.pathname.split('/').at(-2) ?? ''
    return json({ url: `https://cdn.test/${id}.mp3`, mime_type: 'audio/mpeg', duration_ms: 9000 })
  }
  const get = (name: string) => url.searchParams.get(name)
  const items = VOICES.filter(
    (item) =>
      (!get('q') || item.name.toLowerCase().includes((get('q') ?? '').toLowerCase())) &&
      (!get('language') || item.languages[0] === get('language')) &&
      (!get('accent') || item.accent === get('accent')) &&
      (!get('gender') || item.gender === get('gender')) &&
      (!get('use') || item.use === get('use')) &&
      (!get('african') || item.accent === 'african'),
  )
  return json({ items, total: items.length })
}
