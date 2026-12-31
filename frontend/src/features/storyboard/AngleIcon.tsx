import type { CameraAngle } from './api'

export function AngleIcon({ angle }: { angle: CameraAngle }) {
  return (
    <svg
      aria-hidden="true"
      width="24"
      height="24"
      viewBox="0 0 32 32"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
    >
      {angle === 'high' && (
        <>
          <rect x="11" y="4" width="10" height="7" rx="2" />
          <path d="M16 11v4M10 27l6-10 6 10" />
        </>
      )}
      {angle === 'low' && (
        <>
          <rect x="11" y="21" width="10" height="7" rx="2" />
          <path d="M16 21v-4M10 5l6 10 6-10" />
        </>
      )}
      {angle === 'travelling' && (
        <>
          <rect x="4" y="12" width="9" height="8" rx="2" />
          <path d="M13 16h12M21 12l4 4-4 4" />
        </>
      )}
      {angle === 'eye_level' && (
        <>
          <rect x="9" y="10" width="14" height="12" rx="3" />
          <circle cx="16" cy="16" r="3.5" />
        </>
      )}
    </svg>
  )
}
