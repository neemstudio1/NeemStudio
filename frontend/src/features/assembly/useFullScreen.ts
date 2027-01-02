import { useEffect, useState, type RefObject } from 'react'

/** Le lecteur sur tout l'écran. L'iPhone ne sait le faire que pour une vidéo seule : là, il occupe
 *  toute la page. Espace lit ou arrête, Échap quitte. */
export function useFullScreen(frame: RefObject<HTMLElement>, onPlay: () => void) {
  const [open, setOpen] = useState(false)

  const close = () => {
    setOpen(false)
    if (document.fullscreenElement) void document.exitFullscreen().catch(() => undefined)
  }
  const toggle = () => {
    if (open) {
      close()
      return
    }
    setOpen(true)
    const element = frame.current
    if (element && 'requestFullscreen' in element)
      void element.requestFullscreen().catch(() => undefined)
  }

  // Quitté avec la touche ou le geste de l'appareil.
  useEffect(() => {
    const onChange = () => {
      if (!document.fullscreenElement) setOpen(false)
    }
    document.addEventListener('fullscreenchange', onChange)
    return () => {
      document.removeEventListener('fullscreenchange', onChange)
    }
  }, [])

  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      // Le montage, derrière, ne doit rien supprimer.
      event.stopPropagation()
      if (event.key === 'Escape') close()
      if (event.key === ' ' && !(event.target as Element).closest('button')) {
        event.preventDefault()
        onPlay()
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => {
      window.removeEventListener('keydown', onKey, true)
    }
  })

  return { open, toggle }
}
