/** Montage de trois plans pour les tests, comme le renvoie le serveur. */
import type { Clip, Montage, Render } from './api'

/** Des mots de même durée, du début à la fin. */
function wordsOf(text: string, length: number) {
  const words = text.split(' ')
  const each = length / words.length
  return words.map((word, n) => ({ text: word, start_ms: n * each, end_ms: (n + 1) * each }))
}

export function makeClip(number: number, text: string, changes: Partial<Clip> = {}): Clip {
  return {
    shot_id: `plan-${String(number)}`,
    title: `Titre ${String(number)}`,
    part: number === 1 ? 'Hook' : number === 2 ? 'Body' : 'CTA',
    duration_ms: 3000,
    media_id: `video-${String(number)}`,
    voice_media_id: null,
    text,
    lines: [{ said: text, cue: { start_ms: 0, end_ms: 2000, text, words: wordsOf(text, 2000) } }],
    shows_cta: number === 3,
    ...changes,
  }
}

export function makeRender(id: string, changes: Partial<Render> = {}): Render {
  return {
    id,
    job: {
      id: `job-${id}`,
      workspace_id: 'espace',
      project_id: 'projet',
      kind: 'render.assemble',
      title: 'Export de la vidéo',
      status: 'succeeded',
      model_id: null,
      progress: 100,
      progress_message: null,
      error_code: null,
      error_message: null,
      attempts: 1,
      credits_estimated: 0,
      credits_charged: 0,
      media_ids: [],
      created_at: '2027-01-01T10:00:00Z',
      updated_at: '2027-01-01T10:00:00Z',
      started_at: null,
      finished_at: null,
    },
    media_id: `mp4-${id}`,
    current: true,
    has_subtitles: true,
    file_name: `LUMISKIN_SERUM-ECLAT_UGC_9x16_v${id.replace(/\D/g, '') || '1'}`,
    version: Number(id.replace(/\D/g, '') || 1),
    created_at: '2027-01-01T10:00:00Z',
    ...changes,
  }
}

export function makeMontage(changes: Partial<Montage> = {}): Montage {
  const clips = [
    makeClip(1, 'Stop aux bleus.'),
    makeClip(2, 'Ils sont légers.'),
    makeClip(3, 'Essayez-les.', { voice_media_id: 'voix-3' }),
  ]
  return {
    quality: '480p',
    ratio: '9:16',
    duration_ms: 9000,
    layout: {
      styles: {
        big_center: { size: 0.08, bottom: 0.31, over_cta: 0.31 },
        discreet_bottom: { size: 0.048, bottom: 0.235, over_cta: 0.31 },
        word_by_word: { size: 0.1, bottom: 0.32, over_cta: 0.32 },
      },
      cta_bottom: 0.235,
      cta_size: 0.047,
      side: 0.14,
      covered_bottom: 0.22,
      covered_right: 0.14,
    },
    clips,
    settings: {
      subtitles: true,
      subtitle_style: 'big_center',
      cta: true,
      cta_text: 'Commander',
      default_cta: 'Commander',
      music: null,
      music_volume: 30,
      default_music_volume: 30,
      music_ducking: true,
      video_volume: 100,
      quality: '480p',
    },
    problem: null,
    renders: [],
    ...changes,
  }
}
