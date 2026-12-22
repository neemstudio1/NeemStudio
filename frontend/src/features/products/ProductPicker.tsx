import { useState } from 'react'

import { Input } from '@/components/ui/Input'
import { Modal } from '@/components/ui/Modal'
import { Skeleton } from '@/components/ui/Skeleton'

import { useProducts } from './api'

/** « Choisir un produit existant » : les produits déjà enregistrés dans l'espace. */
export function ProductPicker({
  onPick,
  onClose,
}: {
  onPick: (id: string) => void
  onClose: () => void
}) {
  const [q, setQ] = useState('')
  const { data, isPending, error } = useProducts(q.trim())

  return (
    <Modal title="Choisir un produit existant" size="md" onClose={onClose}>
      <Input
        aria-label="Rechercher un produit"
        placeholder="Rechercher par nom ou marque…"
        value={q}
        onChange={(event) => {
          setQ(event.target.value)
        }}
      />
      <div className="mt-4 flex max-h-[50vh] flex-col gap-2 overflow-y-auto">
        {isPending && <Skeleton className="h-14 w-full" />}
        {error && <p className="text-sm text-err">{error.message}</p>}
        {data?.length === 0 && (
          <p className="text-sm text-t3">Aucun produit enregistré dans cet espace.</p>
        )}
        {data?.map((product) => (
          <button
            key={product.id}
            type="button"
            className="flex items-center gap-3 rounded-tile p-2 text-left hover:bg-(--ctl-h)"
            onClick={() => {
              onPick(product.id)
            }}
          >
            {product.photo_url ? (
              <img
                src={product.photo_url}
                alt=""
                className="size-12 rounded-control object-cover"
              />
            ) : (
              <span className="size-12 rounded-control bg-s3" />
            )}
            <span className="min-w-0">
              <b className="block truncate text-sm font-semibold">{product.name}</b>
              <span className="text-xs text-t3">{product.brand_name ?? 'Sans marque'}</span>
            </span>
          </button>
        ))}
      </div>
    </Modal>
  )
}
