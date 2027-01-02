import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from '@tanstack/react-query'

import { useActiveWorkspace, workspaceKey } from '@/features/accounts/api'
import type { VideoQuality } from '@/features/catalog/api'
import { isActive, storeJob, type Job } from '@/features/jobs/api'
import type { Media } from '@/features/media/api'
import {
  projectKey,
  type Project,
  type ProjectStepState,
  type StepData,
} from '@/features/projects/api'
import type { ScriptPart } from '@/features/scripts/api'
import { apiFetch, apiRequest } from '@/lib/api/client'

import type { FontName } from './fonts'

/** Un mot et son moment, en millisecondes depuis le début de son plan. */
interface Word {
  text: string
  start_ms: number
  end_ms: number
}

/** Une ligne de sous-titre affichée. */
export interface Line {
  start_ms: number
  end_ms: number
  text: string
  words: Word[]
}

export type SubtitleStyle = 'big_center' | 'discreet_bottom' | 'word_by_word'

/** La vidéo gardée pour un plan. */
export interface Clip {
  shot_id: string
  title: string
  part: ScriptPart
  duration_ms: number
  media_id: string
  /** Voix à poser par-dessus ; null : déjà dans la vidéo. */
  voice_media_id: string | null
  /** Texte dit. Les lignes, elles, suivent le texte corrigé. */
  text: string
  lines: Line[]
  /** Le bandeau est sur ce plan, sauf autre moment choisi (`cta_time`). */
  shows_cta: boolean
}

/** Place des textes, en parts de l'image : la même dans le fichier exporté. */
export interface Layout {
  styles: Record<SubtitleStyle, { size: number; bottom: number; over_cta: number }>
  cta_bottom: number
  cta_size: number
  side: number
  covered_bottom: number
  covered_right: number
}

/** Place d'un texte déplacé, en parts de l'image : son milieu, et son bas. */
export interface Spot {
  x: number
  bottom: number
}

/** Quand un texte est affiché, en millisecondes depuis le début de la vidéo. */
export interface Period {
  start_ms: number
  /** null : jusqu'à la fin. */
  end_ms: number | null
}

/** Forme et couleurs du bandeau ; « none » : le texte seul. Couleurs en « #rrggbb ». */
export interface BannerLook {
  shape?: 'pill' | 'rounded' | 'square' | 'none'
  background?: string
  /** null : noir ou blanc, le plus lisible sur ce fond. */
  color?: string | null
  font?: FontName | null
  /** En pour cent de la taille habituelle. */
  size?: number
}

/** Valeurs du serveur (assembly/rules.py). */
export const USUAL_LOOK = {
  shape: 'pill',
  background: '#ffffff',
  color: null,
  font: null,
  size: 100,
} as const satisfies Required<BannerLook>

/** Réglages d'un seul plan. Ce qui manque suit toute la vidéo. */
export interface ShotSettings {
  /** Volume de sa voix, en pour cent ; 0 : retirée. */
  volume?: number | null
  /** Faux : ses sous-titres sont supprimés. */
  subtitles?: boolean
  place?: Spot | null
  /** Taille de ses sous-titres, en pour cent de celle du style. */
  text_size?: number
}

/** Une vidéo finale, prête ou en cours. */
export interface Render {
  id: string
  job: Job
  /** null : pas encore prêt, ou supprimé. */
  media_id: string | null
  /** Le montage n'a pas changé depuis. */
  current: boolean
  has_subtitles: boolean
  /** Sans extension, avec son numéro de version ; null : pas de vidéo. */
  file_name: string | null
  version: number | null
  created_at: string
}

export type ExportQuality = '480p' | '720p' | '1080p'

export interface Montage {
  /** Qualité des vidéos générées ; celle du fichier est dans les réglages. */
  quality: VideoQuality
  ratio: string
  duration_ms: number
  layout: Layout
  clips: Clip[]
  settings: {
    subtitles: boolean
    subtitle_style: SubtitleStyle
    cta: boolean
    cta_text: string
    default_cta: string
    /** null : aucune, ou retirée de la bibliothèque. */
    music: { id: string; title: string } | null
    music_volume: number
    /** Celui du réglage automatique. */
    default_music_volume: number
    /** La musique baisse quand le talent parle. */
    music_ducking: boolean
    video_volume: number
    quality: ExportQuality
  }
  problem: string | null
  /** Du plus récent au plus ancien. */
  renders: Render[]
}

/** Saisie de l'étape, enregistrée toute seule. Ce qui manque prend la valeur du serveur. */
export interface MontageDraft {
  /** Façon de finir : musique seulement, ou tous les réglages. null : pas encore choisie. */
  path?: 'quick' | 'editor' | null
  subtitles?: boolean
  subtitle_style?: SubtitleStyle
  subtitle_font?: FontName | null
  /** Par plan : texte affiché à la place du texte dit (`said`). Si celui-ci change, la correction ne
   *  vaut plus. */
  captions?: Record<string, { said: string; shown: string }>
  /** Par plan. */
  shots?: Record<string, ShotSettings>
  cta?: boolean
  cta_text?: string
  cta_place?: Spot | null
  /** null : pendant la partie CTA. */
  cta_time?: Period | null
  cta_look?: BannerLook
  music_id?: string | null
  /** En pour cent ; null : automatique. */
  music_volume?: number | null
  music_ducking?: boolean
  video_volume?: number
  quality?: ExportQuality
}

export const draftOf = (data: StepData): MontageDraft => data

/** Volume de la voix d'un plan, en pour cent. */
export const volumeOf = (montage: Montage, draft: MontageDraft, clip: Clip) =>
  draft.shots?.[clip.shot_id]?.volume ?? draft.video_volume ?? montage.settings.video_volume

/** Les sous-titres de ce plan sont affichés. */
export const subtitled = (montage: Montage, draft: MontageDraft, clip: Clip) =>
  (draft.subtitles ?? montage.settings.subtitles) &&
  draft.shots?.[clip.shot_id]?.subtitles !== false

const montagesKey = (workspaceId: string) => workspaceKey(workspaceId, 'montage')

/** Export avancé, vidéo refaite : relit le montage des projets affichés. */
export function refreshMontage(queryClient: QueryClient, workspaceId: string) {
  return queryClient.invalidateQueries({ queryKey: montagesKey(workspaceId) })
}

/** Relu à chaque réglage enregistré : les sous-titres sont calés par le serveur. */
export function useMontage(project: Project, step: ProjectStepState, enabled = true) {
  const workspaceId = useActiveWorkspace()?.id ?? ''
  return useQuery({
    queryKey: [...montagesKey(workspaceId), project.id, project.ratio, step.updated_at],
    queryFn: () => apiFetch<Montage>(`/projects/${project.id}/montage`),
    enabled: enabled && workspaceId !== '',
    // Une vidéo a pu être refaite à l'étape Génération.
    staleTime: 0,
    placeholderData: keepPreviousData,
  })
}

export const renderKey = (projectId: string) => ['render', projectId]

/** Lance l'export. `flush` enregistre d'abord les derniers réglages. */
export function useRender(projectId: string, flush: () => Promise<boolean>) {
  const queryClient = useQueryClient()
  const workspaceId = useActiveWorkspace()?.id ?? ''
  return useMutation({
    mutationKey: renderKey(projectId),
    mutationFn: async () => {
      if (!(await flush()))
        throw new Error('Vos réglages n’ont pas pu être enregistrés. Réessayez.')
      return apiFetch<Montage>(`/projects/${projectId}/render`, { method: 'POST' })
    },
    onSuccess: (montage) => {
      queryClient.setQueriesData(
        { queryKey: [...montagesKey(workspaceId), projectId] },
        () => montage,
      )
      // Suivi même si le direct est coupé.
      for (const { job } of montage.renders) if (isActive(job)) storeJob(queryClient, job)
    },
    onSettled: () => refreshMontage(queryClient, workspaceId),
  })
}

/** Chemin rapide : cette musique (null : aucune), puis l'assemblage, lancés par le serveur. */
export function useQuickRender(projectId: string) {
  const queryClient = useQueryClient()
  const workspaceId = useActiveWorkspace()?.id ?? ''
  return useMutation({
    mutationFn: (musicId: string | null) =>
      apiFetch<Montage>(`/projects/${projectId}/quick-render`, {
        method: 'POST',
        json: { music_id: musicId },
      }),
    onSuccess: (montage) => {
      queryClient.setQueriesData(
        { queryKey: [...montagesKey(workspaceId), projectId] },
        () => montage,
      )
    },
    // Le serveur a changé les réglages de l'étape, et l'a peut-être rouverte.
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: projectKey(workspaceId, projectId) }),
  })
}

/** L'export du montage affiché, prêt à télécharger. */
export function readyRender(montage: Montage | undefined): Render | undefined {
  return montage?.renders.find(({ current, media_id }) => current && media_id !== null)
}

/** Enregistre un fichier sur l'appareil. Le téléchargement direct d'une adresse d'un autre site
 *  ouvrirait la vidéo au lieu de l'enregistrer. */
function save(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  // Laisse au navigateur le temps de commencer.
  setTimeout(() => {
    URL.revokeObjectURL(url)
  }, 60_000)
}

/** Nom de fichier accepté partout. */
const fileName = (name: string) => name.replace(/[\\/:*?"<>|]+/g, ' ').trim() || 'video'

/** L'adresse du fichier est redemandée : celle de la page a pu expirer. */
export async function downloadVideo(mediaId: string, name: string) {
  const [media] = await apiFetch<Media[]>(`/media?ids=${mediaId}`)
  if (!media?.url) throw new Error('Ce fichier n’existe plus.')
  const response = await fetch(media.url)
  if (!response.ok) throw new Error('Le téléchargement a échoué. Réessayez.')
  save(await response.blob(), `${fileName(name)}.mp4`)
}

export async function downloadSubtitles(projectId: string, renderId: string, name: string) {
  const response = await apiRequest(`/projects/${projectId}/renders/${renderId}/subtitles`)
  save(await response.blob(), `${fileName(name)}.srt`)
}
