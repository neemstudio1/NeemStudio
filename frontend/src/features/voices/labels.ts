import { LANGUAGES } from '@/features/products/markets'

import type { Voice, VoiceAge, VoiceUse } from './api'

export const GENDER_LABEL = { female: 'Femme', male: 'Homme' } as const

export const AGE_LABEL: Record<VoiceAge, string> = {
  young: 'Jeune',
  middle_aged: 'Adulte',
  old: 'Senior',
}

export const USE_LABEL: Record<VoiceUse, string> = {
  advertisement: 'Publicité',
  conversational: 'Conversation',
  narrative_story: 'Narration',
  social_media: 'Réseaux sociaux',
  informative_educational: 'Éducation',
  characters_animation: 'Personnages',
  entertainment_tv: 'Divertissement',
}

/** Accents tels qu'ElevenLabs les nomme ; un accent absent d'ici s'affiche tel quel. */
const ACCENT_LABEL: Record<string, string> = {
  standard: 'standard',
  african: 'africain',
  nigerian: 'nigérian',
  ghanaian: 'ghanéen',
  kenyan: 'kényan',
  'south african': 'sud-africain',
  ethiopian: 'éthiopien',
  ugandan: 'ougandais',
  tanzanian: 'tanzanien',
  zimbabwean: 'zimbabwéen',
  moroccan: 'marocain',
  algerian: 'algérien',
  tunisian: 'tunisien',
  egyptian: 'égyptien',
  swahili: 'swahili',
  american: 'américain',
  'african american': 'afro-américain',
  'us southern': 'sud des États-Unis',
  'us midwest': 'Midwest',
  british: 'britannique',
  irish: 'irlandais',
  scottish: 'écossais',
  australian: 'australien',
  'new zealand': 'néo-zélandais',
  canadian: 'canadien',
  indian: 'indien',
  parisian: 'parisien',
  french: 'français',
  quebec: 'québécois',
  acadian: 'acadien',
  belgian: 'belge',
  swiss: 'suisse',
  meridional: 'du Midi',
  creole: 'créole',
  european: 'européen',
  brazilian: 'brésilien',
  peninsular: 'd’Espagne',
  'latin american': 'latino-américain',
  mexican: 'mexicain',
  argentine: 'argentin',
  colombian: 'colombien',
  chilean: 'chilien',
  peruvian: 'péruvien',
  saudi: 'saoudien',
  gulf: 'du Golfe',
  'modern standard': 'arabe littéral',
  sudanese: 'soudanais',
  libyan: 'libyen',
  arabic: 'arabe',
  iraqi: 'irakien',
  syrian: 'syrien',
  jordanian: 'jordanien',
  levantine: 'levantin',
  palestinian: 'palestinien',
  istanbul: 'd’Istanbul',
  turkish: 'turc',
  seoul: 'de Séoul',
  kanto: 'de Tokyo',
  kansai: 'd’Osaka',
  moscow: 'de Moscou',
  russian: 'russe',
  german: 'allemand',
  dutch: 'néerlandais',
  flemish: 'flamand',
  spanish: 'espagnol',
  portuguese: 'portugais',
  italian: 'italien',
  venezuelan: 'vénézuélien',
  ecuadorian: 'équatorien',
  dominican: 'dominicain',
  cuban: 'cubain',
  caribbean: 'caribéen',
  jamaican: 'jamaïcain',
  northern: 'du Nord',
  southern: 'du Sud',
  central: 'du Centre',
  filipino: 'philippin',
  malaysian: 'malaisien',
  indonesian: 'indonésien',
  javanese: 'javanais',
  singaporean: 'singapourien',
  chinese: 'chinois',
  'beijing mandarin': 'de Pékin',
  'taiwan mandarin': 'de Taïwan',
  'received pronunciation': 'britannique soutenu',
  'us northeast': 'nord-est des États-Unis',
  'new york': 'new-yorkais',
}

export function accentLabel(accent: string): string {
  return ACCENT_LABEL[accent] ?? accent
}

export function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1)
}

const languageNames = new Intl.DisplayNames(['fr'], { type: 'language' })

/** « fr » → « Français ». */
export function languageLabel(code: string): string {
  return capitalize(languageNames.of(code) ?? code)
}

/** Les noms sont écrits « Tony - Punchy Ad & Social » : le prénom, puis le ton. */
export function splitName(name: string): { name: string; tone: string } {
  const [first = name, ...rest] = name.split(/\s+[-–—]\s+/)
  return { name: first, tone: rest.join(' - ') }
}

/** « Homme · Jeune ». */
export function profileLabel(voice: Voice): string {
  return [voice.gender ? GENDER_LABEL[voice.gender] : 'Neutre', voice.age && AGE_LABEL[voice.age]]
    .filter(Boolean)
    .join(' · ')
}

/** « Français, accent africain ». */
export function originLabel(voice: Voice): string {
  const [native] = voice.languages
  const accent =
    voice.accent && voice.accent !== 'standard' ? `accent ${accentLabel(voice.accent)}` : ''
  return [native && languageLabel(native), accent].filter(Boolean).join(', ')
}

/** Langue de la cible du projet (« Français (CI) ») → code du filtre, '' si inconnue. */
export function targetLanguage(language: string | undefined): string {
  return LANGUAGES[language ?? ''] ?? ''
}
