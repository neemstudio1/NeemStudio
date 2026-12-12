import { create } from 'zustand'
import { persist } from 'zustand/middleware'

interface DataSaverState {
  enabled: boolean
  setEnabled: (enabled: boolean) => void
}

interface NetworkInformation {
  saveData?: boolean
}

/** Par défaut, on suit le réglage « économiseur de données » du navigateur s'il existe. */
function browserSaveData(): boolean {
  if (typeof navigator === 'undefined') return false
  const connection = (navigator as Navigator & { connection?: NetworkInformation }).connection
  return connection?.saveData === true
}

/**
 * Économie de données : miniatures au lieu des originaux, vidéos chargées seulement à la
 * lecture. Mémorisé dans le navigateur (chaque appareil a sa propre connexion).
 */
export const useDataSaverStore = create<DataSaverState>()(
  persist(
    (set) => ({
      enabled: browserSaveData(),
      setEnabled: (enabled) => {
        set({ enabled })
      },
    }),
    { name: 'neem-data-saver' },
  ),
)
