/** « 1:07 ». Toujours en secondes entières : la valeur exacte reste dans les calculs. */
export function clock(ms: number): string {
  const seconds = Math.round(ms / 1000)
  return `${String(Math.floor(seconds / 60))}:${String(seconds % 60).padStart(2, '0')}`
}
