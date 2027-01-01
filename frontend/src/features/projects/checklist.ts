import type { CastStep, RefsStep } from '@/features/casting/api'
import type { Generation } from '@/features/generation/api'
import { readyRender, type Montage } from '@/features/assembly/api'
import type { Product } from '@/features/products/api'
import { selectedOf, type ScriptStep } from '@/features/scripts/api'
import type { Storyboard } from '@/features/storyboard/api'

import type { Project } from './api'

/** Étape Produit : ce que la validation exige (une photo, nom, durée, ratio). */
export function productChecklist(
  project: Project,
  product: Product | undefined,
): { label: string; done: boolean }[] {
  return [
    { label: 'Photo du produit', done: (product?.photos.length ?? 0) > 0 },
    { label: 'Nom', done: (product?.name.trim() ?? '') !== '' },
    { label: 'Durée', done: project.target_duration_s !== null },
    { label: 'Ratio', done: true },
    { label: 'Prix confirmé (facultatif)', done: product?.price_status === 'confirmed' },
  ]
}

/** Étape Script : une version choisie, sans réplique vide, à la bonne durée. */
export function scriptChecklist(step: ScriptStep | undefined): { label: string; done: boolean }[] {
  const chosen = selectedOf(step)
  const seconds = chosen ? Math.round(chosen.duration_s) : 0
  return [
    { label: 'Version choisie', done: chosen !== undefined },
    {
      label: 'Aucune réplique vide',
      done: chosen !== undefined && chosen.beats.every((beat) => beat.text.trim() !== ''),
    },
    {
      label: chosen ? `Durée ≈ ${String(seconds)} s` : 'Durée',
      done: chosen !== undefined && !chosen.too_long,
    },
  ]
}

/** Étape Casting : un personnage pour chaque rôle, et une voix pour ceux qui parlent. */
export function castChecklist(step: CastStep | undefined): { label: string; done: boolean }[] {
  if (!step) return [{ label: 'Casting', done: false }]
  const only = step.roles.length === 1
  return step.roles.flatMap((role) => [
    ...(role.has_character
      ? [{ label: only ? 'Personnage' : role.label, done: role.talent !== null }]
      : []),
    ...(role.speaks
      ? [{ label: only ? 'Voix' : `Voix · ${role.label}`, done: role.voice !== null }]
      : []),
  ])
}

/** Étape Références : chaque bloc concerné, approuvé. */
export function refsChecklist(step: RefsStep | undefined): { label: string; done: boolean }[] {
  if (!step) return [{ label: 'Références', done: false }]
  return step.blocks
    .filter((block) => block.required)
    .map((block) => ({ label: block.label, done: block.approved }))
}

/** Étape Storyboard : « 0/6 plans approuvés ». */
export function boardChecklist(board: Storyboard | undefined): { label: string; done: boolean }[] {
  const count = board?.shots.length ?? 0
  if (!board || count === 0) return [{ label: 'Préparation des plans', done: false }]
  return [
    {
      label: `${String(board.approved)}/${String(count)} plans approuvés`,
      done: board.approved === count,
    },
  ]
}

/** Étape Génération : « 2/3 vidéos prêtes ». */
export function generationChecklist(
  generation: Generation | undefined,
): { label: string; done: boolean }[] {
  const count = generation?.shots.length ?? 0
  if (!generation || count === 0) return [{ label: 'Vidéos', done: false }]
  return [
    {
      label: `${String(generation.done)}/${String(count)} vidéos prêtes`,
      done: generation.done === count,
    },
  ]
}

/** Étape Aperçu & Export : les vidéos sont là, et le montage affiché est exporté. */
export function previewChecklist(montage: Montage | undefined): { label: string; done: boolean }[] {
  const count = montage?.clips.length ?? 0
  return [
    {
      label: count > 1 ? `${String(count)} vidéos montées` : 'Vidéo montée',
      done: count > 0 && montage?.problem === null,
    },
    { label: 'Vidéo exportée', done: readyRender(montage) !== undefined },
  ]
}
