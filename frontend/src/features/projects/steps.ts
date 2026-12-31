import type { ProjectStep } from '@/features/catalog/api'

interface StepText {
  /** Segment d'URL : /projets/:id/<path>. */
  path: string
  /** Consigne d'une phrase, sous le titre. */
  instruction: string
  validate: string
}

export const STEP_TEXT: Record<ProjectStep, StepText> = {
  product: {
    path: 'produit',
    instruction: 'Présentez le produit et précisez la cible : tout le reste en découle.',
    validate: 'Valider la fiche',
  },
  script: {
    path: 'script',
    instruction: 'Choisissez la phrase d’ouverture, puis écrivez le texte de la vidéo.',
    validate: 'Valider le script',
  },
  cast: {
    path: 'casting',
    instruction: 'Pour chaque rôle : un personnage et une voix.',
    validate: 'Valider le casting',
  },
  refs: {
    path: 'references',
    instruction:
      'Validez produit, décor, personnage et taille : ces fiches servent dans toutes les vidéos.',
    validate: 'Valider les références',
  },
  board: {
    path: 'storyboard',
    instruction:
      'Une vidéo par partie du script. Vérifiez les gestes, le texte, la caméra et la durée.',
    validate: 'Valider le storyboard',
  },
  gen: {
    path: 'generation',
    instruction: 'Générez les plans, puis approuvez-les ou relancez-les un par un.',
    validate: 'Valider les plans',
  },
  preview: {
    path: 'apercu',
    instruction: 'Ajustez le montage, regardez le résultat, puis exportez.',
    validate: 'Valider le montage',
  },
}

export function stepFromPath(path: string): ProjectStep | undefined {
  return (Object.keys(STEP_TEXT) as ProjectStep[]).find((key) => STEP_TEXT[key].path === path)
}

export function projectUrl(id: string, step: ProjectStep): string {
  return `/projets/${id}/${STEP_TEXT[step].path}`
}
