/**
 * Types acceptés et tailles maximales, copie de backend/app/modules/media/rules.py.
 * Le serveur reste juge : ce contrôle évite seulement d'envoyer 2 Go pour rien.
 */

export type MediaKind = 'image' | 'video' | 'audio'

interface FileType {
  kind: MediaKind
  label: string
}

const FILE_TYPES: Record<string, FileType> = {
  'image/jpeg': { kind: 'image', label: 'JPG' },
  'image/png': { kind: 'image', label: 'PNG' },
  'image/webp': { kind: 'image', label: 'WebP' },
  'video/mp4': { kind: 'video', label: 'MP4' },
  'video/quicktime': { kind: 'video', label: 'MOV' },
  'audio/mpeg': { kind: 'audio', label: 'MP3' },
  'audio/wav': { kind: 'audio', label: 'WAV' },
  'audio/mp4': { kind: 'audio', label: 'M4A' },
}

const MIME_ALIASES: Record<string, string> = {
  'image/jpg': 'image/jpeg',
  'image/pjpeg': 'image/jpeg',
  'audio/x-wav': 'audio/wav',
  'audio/wave': 'audio/wav',
  'audio/vnd.wave': 'audio/wav',
  'audio/x-m4a': 'audio/mp4',
  'audio/m4a': 'audio/mp4',
  'audio/mp3': 'audio/mpeg',
}

// Quand le navigateur ne donne pas de type (fréquent pour .mov ou .m4a sous Windows).
const BY_EXTENSION: Record<string, string> = {
  jpg: 'image/jpeg',
  jpeg: 'image/jpeg',
  png: 'image/png',
  webp: 'image/webp',
  mp4: 'video/mp4',
  mov: 'video/quicktime',
  mp3: 'audio/mpeg',
  wav: 'audio/wav',
  m4a: 'audio/mp4',
}

const MB = 1024 * 1024
export const MAX_SIZE: Record<MediaKind, number> = {
  image: 15 * MB,
  video: 500 * MB,
  audio: 50 * MB,
}

const KIND_LABEL: Record<MediaKind, string> = {
  image: 'une image',
  video: 'une vidéo',
  audio: 'un son',
}

export function humanSize(size: number): string {
  if (size >= 1024 * MB) return `${(size / (1024 * MB)).toFixed(1).replace('.', ',')} Go`
  return `${Math.max(size / MB, 0.1)
    .toFixed(1)
    .replace('.', ',')} Mo`.replace(',0 ', ' ')
}

/** Type MIME canonique du fichier, ou null s'il n'est pas accepté. */
export function mimeOf(file: File): string | null {
  const raw = file.type.split(';')[0]?.trim().toLowerCase() ?? ''
  const mime = MIME_ALIASES[raw] ?? raw
  if (mime in FILE_TYPES) return mime
  if (mime && mime !== 'application/octet-stream') return null
  const extension = file.name.split('.').pop()?.toLowerCase() ?? ''
  return BY_EXTENSION[extension] ?? null
}

export function acceptedLabels(kinds: readonly MediaKind[]): string {
  return Object.values(FILE_TYPES)
    .filter((type) => kinds.includes(type.kind))
    .map((type) => type.label)
    .join(', ')
}

/** Valeur de l'attribut accept de l'input fichier. */
export function acceptAttribute(kinds: readonly MediaKind[]): string {
  const mimes = Object.entries(FILE_TYPES).filter(([, type]) => kinds.includes(type.kind))
  const extensions = Object.entries(BY_EXTENSION).filter(([, mime]) =>
    mimes.some(([accepted]) => accepted === mime),
  )
  return [...mimes.map(([mime]) => mime), ...extensions.map(([ext]) => `.${ext}`)].join(',')
}

export type FileCheck = { ok: true; kind: MediaKind; mime: string } | { ok: false; message: string }

/** Mêmes messages que l'API. */
export function checkFile(file: File, kinds: readonly MediaKind[]): FileCheck {
  const mime = mimeOf(file)
  const type = mime ? FILE_TYPES[mime] : undefined
  if (!mime || !type || !kinds.includes(type.kind)) {
    return {
      ok: false,
      message: `Ce type de fichier n’est pas accepté. Formats acceptés : ${acceptedLabels(kinds)}.`,
    }
  }
  if (file.size === 0) return { ok: false, message: 'Le fichier est vide.' }
  const max = MAX_SIZE[type.kind]
  if (file.size > max) {
    return {
      ok: false,
      message: `Fichier trop lourd (${humanSize(file.size)}). Maximum pour ${KIND_LABEL[type.kind]} : ${humanSize(max)}.`,
    }
  }
  return { ok: true, kind: type.kind, mime }
}
