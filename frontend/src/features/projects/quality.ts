import type { VideoQuality } from '@/features/catalog/api'

export function qualityLabel(quality: VideoQuality) {
  return quality === '4k' ? '4K' : quality
}
