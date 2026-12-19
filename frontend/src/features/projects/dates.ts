const RELATIVE = new Intl.RelativeTimeFormat('fr', { numeric: 'auto' })
const DAY = new Intl.DateTimeFormat('fr', { day: 'numeric', month: 'short', year: 'numeric' })

/** « à l’instant », « il y a 12 minutes », « hier », puis la date au-delà d'une semaine. */
export function timeAgo(iso: string, now = Date.now()): string {
  const date = new Date(iso)
  const minutes = Math.floor((now - date.getTime()) / 60_000)
  if (minutes < 1) return 'à l’instant'
  if (minutes < 60) return RELATIVE.format(-minutes, 'minute')
  const hours = Math.floor(minutes / 60)
  if (hours < 24) return RELATIVE.format(-hours, 'hour')
  const days = Math.floor(hours / 24)
  return days < 7 ? RELATIVE.format(-days, 'day') : DAY.format(date)
}
