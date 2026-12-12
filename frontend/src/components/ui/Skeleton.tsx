/** Bloc de chargement avec reflet animé (coupé si l'utilisateur réduit les animations). */
export function Skeleton({ className = 'h-4 w-full' }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={`block animate-[neem-shimmer_1.4s_linear_infinite] rounded-control bg-[linear-gradient(110deg,var(--s2)_30%,var(--s4)_50%,var(--s2)_70%)] bg-size-[200%_100%] ${className}`}
    />
  )
}
