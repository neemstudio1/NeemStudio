import type { CameraAngle } from './api'

export const ANGLES: readonly { value: CameraAngle; label: string; hint: string }[] = [
  { value: 'high', label: 'Plongée', hint: 'Du haut vers le bas' },
  { value: 'low', label: 'Contre-plongée', hint: 'Du bas vers le haut' },
  { value: 'travelling', label: 'Travelling', hint: 'La caméra avance' },
  { value: 'eye_level', label: 'Hauteur d’yeux', hint: 'Neutre, naturel' },
]
