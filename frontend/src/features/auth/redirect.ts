const PARAM = 'suite'

/** Page demandée avant la connexion. N'accepte que des chemins internes au site. */
export function nextPath(params: URLSearchParams): string {
  const path = params.get(PARAM)
  if (!path?.startsWith('/')) return '/'
  const url = new URL(path, window.location.origin)
  return url.origin === window.location.origin ? url.pathname + url.search + url.hash : '/'
}

/** Ajoute la page à rouvrir après la connexion. */
export function withNext(to: string, next: string): string {
  return next === '/' ? to : `${to}?${new URLSearchParams({ [PARAM]: next }).toString()}`
}
