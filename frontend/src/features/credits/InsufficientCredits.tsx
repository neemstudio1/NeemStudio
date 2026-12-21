import { useNavigate } from 'react-router-dom'

import { Button } from '@/components/ui/Button'
import { Modal } from '@/components/ui/Modal'

import { formatCredits } from './api'
import { useInsufficientStore } from './insufficient'

/** Fenêtre « Crédits insuffisants », montée une fois dans AppLayout. */
export function InsufficientCreditsModal() {
  const { missing, close } = useInsufficientStore()
  const navigate = useNavigate()
  if (!missing) return null
  return (
    <Modal title="Crédits insuffisants" onClose={close}>
      <p className="text-[15px] text-t2">
        {missing.needed ? (
          <>
            Cette action demande{' '}
            <b className="font-mono text-t1">{formatCredits(missing.needed)}</b> crédits ; il vous
            en reste <b className="font-mono text-t1">{formatCredits(missing.available)}</b>. Rien
            n’a été lancé ni débité.
          </>
        ) : (
          'Votre solde ne suffit pas pour cette action. Rien n’a été lancé ni débité.'
        )}
      </p>
      <div className="mt-6 flex justify-end gap-2">
        <Button variant="ghost" onClick={close}>
          Annuler
        </Button>
        <Button
          onClick={() => {
            close()
            void navigate('/credits')
          }}
        >
          Acheter des crédits
        </Button>
      </div>
    </Modal>
  )
}
