import type { Track } from './api'

export function makeTrack(id: string, changes: Partial<Track> = {}): Track {
  return {
    id,
    title: 'Afrobeats soleil',
    mood: 'festive',
    duration_ms: 55_000,
    url: `https://stockage/${id}`,
    is_imported: false,
    ...changes,
  }
}
