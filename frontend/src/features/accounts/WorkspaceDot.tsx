const COLORS = ['#e8a05c', '#7b4dff', '#3d7bff', '#2fb67c', '#e5567a', '#22b3c7', '#ffc531']

/** Pastille de l'espace ; sa couleur vient de l'identifiant, donc elle ne change jamais. */
export function WorkspaceDot({ id, name }: { id: string; name: string }) {
  const index = Number.parseInt(id.slice(0, 8), 16) % COLORS.length
  return (
    <span
      aria-hidden="true"
      style={{ backgroundColor: COLORS[index] }}
      className="flex size-6 shrink-0 items-center justify-center rounded-lg text-xs font-bold text-black"
    >
      {name.charAt(0).toUpperCase()}
    </span>
  )
}
