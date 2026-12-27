import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'

import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { Icon } from '@/components/ui/Icon'
import { IconButton } from '@/components/ui/IconButton'
import { Input } from '@/components/ui/Input'
import { Notice } from '@/components/ui/Notice'
import { ProgressBar } from '@/components/ui/ProgressBar'
import { Select } from '@/components/ui/Select'
import { Skeleton } from '@/components/ui/Skeleton'
import { toast } from '@/components/ui/toastStore'
import { ModelPicker } from '@/features/catalog/ModelPicker'
import { useModelChoice } from '@/features/catalog/useModelChoice'
import { handleInsufficientCredits } from '@/features/credits/insufficient'
import { isActive, useJobs } from '@/features/jobs/api'
import { MediaDropzone } from '@/features/media/MediaDropzone'
import { useUpdateProject, type Project, type StepData } from '@/features/projects/api'

import {
  createProduct,
  CURRENCIES,
  formatPrice,
  MAX_PHOTOS,
  parsePrice,
  startAnalysis,
  useAnalyze,
  useDecide,
  useImportPhotos,
  useProduct,
  useSetPhotos,
  useUpdateProduct,
  type Item,
  type ListName,
  type Product,
} from './api'
import { ProductPicker } from './ProductPicker'

const LIST_LABEL: Record<ListName, string> = {
  promise: 'Promesse',
  ingredients: 'Ingrédients',
  benefits: 'Bénéfices',
  claims: 'Allégations',
  objections: 'Objections',
  reviews: 'Avis',
}

function productData(project: Project): StepData | undefined {
  return project.steps.find(({ key }) => key === 'product')?.data
}

function failMessage(error: unknown) {
  // Crédits insuffisants : une fenêtre l'explique, pas de message en plus.
  if (handleInsufficientCredits(error)) return
  toast(error instanceof Error ? error.message : 'L’action a échoué.', 'err')
}

/** Étape « Produit » : ① photos, ② fiche. La cible & le format sont dans le panneau de droite. */
export function ProductStep({ project, readOnly }: { project: Project; readOnly: boolean }) {
  if (project.product_id === null) return <StartProduct project={project} readOnly={readOnly} />
  return <ProductSheet project={project} productId={project.product_id} readOnly={readOnly} />
}

// ── Avant le produit : un lien, la saisie à la main, ou un produit existant ──

function StartProduct({ project, readOnly }: { project: Project; readOnly: boolean }) {
  const updateProject = useUpdateProject(project.id)
  const queryClient = useQueryClient()
  const [url, setUrl] = useState('')
  const [busy, setBusy] = useState(false)
  const [picking, setPicking] = useState(false)
  const choice = useModelChoice('llm', productData(project))

  const start = async (link: string | null) => {
    setBusy(true)
    try {
      const product = await createProduct()
      await updateProject.mutateAsync({ product_id: product.id })
      if (link) {
        await startAnalysis(product.id, {
          url: link,
          model_id: choice.model?.id,
          project_id: project.id,
        })
      }
    } catch (error) {
      failMessage(error)
    } finally {
      // Le nouveau produit (et son analyse en cours) est relu.
      void queryClient.invalidateQueries({ queryKey: ['workspace'] })
      setBusy(false)
    }
  }

  if (readOnly) return <p className="text-sm text-t2">Aucun produit pour ce projet.</p>
  return (
    <div className="flex flex-col gap-5">
      <form
        className="flex flex-col gap-2"
        onSubmit={(event) => {
          event.preventDefault()
          if (url.trim() && choice.model) void start(url.trim())
        }}
      >
        <Field
          label="Lien du produit (Shopify, WooCommerce, page de vente…)"
          type="url"
          placeholder="https://"
          value={url}
          onChange={(event) => {
            setUrl(event.target.value)
          }}
        />
        <div className="flex flex-wrap items-center gap-2">
          <ModelPicker choice={choice} disabled={busy} />
          <Button type="submit" icon="spark" disabled={busy || !url.trim() || !choice.model}>
            {choice.withCost('Analyser le lien')}
          </Button>
        </div>
      </form>
      <div className="flex flex-wrap gap-2 border-t border-hair pt-4">
        <Button variant="ghost" icon="edit" disabled={busy} onClick={() => void start(null)}>
          Remplir la fiche à la main
        </Button>
        <Button
          variant="ghost"
          icon="box"
          disabled={busy}
          onClick={() => {
            setPicking(true)
          }}
        >
          Choisir un produit existant
        </Button>
      </div>
      {picking && (
        <ProductPicker
          onClose={() => {
            setPicking(false)
          }}
          onPick={(id) => {
            setPicking(false)
            updateProject.mutate({ product_id: id }, { onError: failMessage })
          }}
        />
      )}
    </div>
  )
}

// ── La fiche ────────────────────────────────────────────────────────────────

function ProductSheet({
  project,
  productId,
  readOnly,
}: {
  project: Project
  productId: string
  readOnly: boolean
}) {
  const { data: product, error } = useProduct(productId)
  const updateProject = useUpdateProject(project.id)
  const [picking, setPicking] = useState(false)

  if (error) return <Notice tone="error">{error.message}</Notice>
  if (!product) return <Skeleton className="h-64 w-full" />
  return (
    <div className="flex flex-col gap-6">
      <PhotoZone product={product} readOnly={readOnly} />
      <SheetZone project={project} product={product} readOnly={readOnly} />
      {!readOnly && (
        <Button
          variant="quiet"
          size="sm"
          icon="box"
          className="self-start"
          onClick={() => {
            setPicking(true)
          }}
        >
          Utiliser un autre produit
        </Button>
      )}
      {picking && (
        <ProductPicker
          onClose={() => {
            setPicking(false)
          }}
          onPick={(id) => {
            setPicking(false)
            updateProject.mutate({ product_id: id }, { onError: failMessage })
          }}
        />
      )}
    </div>
  )
}

function ZoneTitle({ n, title, hint }: { n: number; title: string; hint?: string }) {
  return (
    <div className="flex items-baseline gap-2">
      <span className="grid size-6 shrink-0 place-items-center rounded-full bg-s3 text-xs font-bold">
        {n}
      </span>
      <h2 className="font-semibold">{title}</h2>
      {hint && <span className="text-xs text-t3">{hint}</span>}
    </div>
  )
}

// ── ① Photos ────────────────────────────────────────────────────────────────

function PhotoZone({ product, readOnly }: { product: Product; readOnly: boolean }) {
  const setPhotos = useSetPhotos(product.id)
  const importPhotos = useImportPhotos(product.id)
  const [checked, setChecked] = useState<string[]>([])
  // Plusieurs envois peuvent finir en même temps : on les enregistre l'un après l'autre.
  const ids = product.photos.map((photo) => photo.media_id)
  const latest = useRef(ids)
  const queue = useRef(Promise.resolve())
  const photoKey = ids.join(',')
  useEffect(() => {
    latest.current = photoKey ? photoKey.split(',') : []
  }, [photoKey])

  const save = (ids: string[]) => {
    setPhotos.mutate(ids, { onError: failMessage })
  }
  const addUploaded = (mediaId: string) => {
    queue.current = queue.current.then(async () => {
      if (latest.current.length >= MAX_PHOTOS) return
      try {
        const updated = await setPhotos.mutateAsync([...latest.current, mediaId])
        latest.current = updated.photos.map((photo) => photo.media_id)
      } catch (error) {
        failMessage(error)
      }
    })
  }
  const room = MAX_PHOTOS - ids.length

  return (
    <section className="flex flex-col gap-3" aria-labelledby="zone-photos">
      <span id="zone-photos" className="sr-only">
        Photos du produit
      </span>
      <ZoneTitle n={1} title="Photos du produit" hint={`${String(MAX_PHOTOS)} au maximum`} />
      {product.photos.length > 0 && (
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {product.photos.map((photo, index) => (
            <li
              key={photo.media_id}
              className={`relative overflow-hidden rounded-tile border bg-panel-2 ${index === 0 ? 'border-mark' : 'border-(--card-line)'}`}
            >
              {photo.thumbnail_url || photo.url ? (
                <img
                  src={photo.thumbnail_url ?? photo.url ?? ''}
                  alt={`Photo ${String(index + 1)}`}
                  className="aspect-square w-full object-cover"
                />
              ) : (
                <div className="aspect-square w-full" />
              )}
              {index === 0 && (
                <Badge variant="top" className="absolute top-2 left-2">
                  Principale
                </Badge>
              )}
              {!readOnly && (
                <div className="absolute right-1.5 bottom-1.5 flex gap-1">
                  {index > 0 && (
                    <IconButton
                      icon="bookmark"
                      size="sm"
                      label="Choisir comme photo principale"
                      onClick={() => {
                        save([photo.media_id, ...ids.filter((id) => id !== photo.media_id)])
                      }}
                    />
                  )}
                  <IconButton
                    icon="trash"
                    size="sm"
                    label="Retirer cette photo"
                    onClick={() => {
                      save(ids.filter((id) => id !== photo.media_id))
                    }}
                  />
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {!readOnly && room > 0 && (
        <MediaDropzone
          kinds={['image']}
          title={
            ids.length === 0
              ? 'Glissez les photos du produit ici ou cliquez pour importer'
              : 'Ajouter une photo'
          }
          onUploaded={(media) => {
            addUploaded(media.id)
          }}
        />
      )}
      {!readOnly && product.found_images.length > 0 && (
        <div className="flex flex-col gap-2 rounded-tile bg-panel-2 p-3">
          <p className="text-sm text-t2">
            Images trouvées sur la page : cochez celles à garder (copiées dans votre médiathèque).
          </p>
          <ul className="grid grid-cols-3 gap-2 sm:grid-cols-6">
            {product.found_images.map((url, index) => {
              const on = checked.includes(url)
              return (
                <li key={url}>
                  <label
                    className={`relative block cursor-pointer overflow-hidden rounded-control border-2 ${on ? 'border-mark' : 'border-transparent'}`}
                  >
                    <img
                      src={url}
                      alt={`Image trouvée ${String(index + 1)}`}
                      loading="lazy"
                      referrerPolicy="no-referrer"
                      className="aspect-square w-full object-cover"
                    />
                    <input
                      type="checkbox"
                      className="absolute top-1.5 left-1.5 size-4 accent-(--mark)"
                      checked={on}
                      onChange={() => {
                        setChecked(on ? checked.filter((u) => u !== url) : [...checked, url])
                      }}
                    />
                  </label>
                </li>
              )
            })}
          </ul>
          <Button
            size="sm"
            variant="ghost"
            icon="download"
            className="self-start"
            disabled={checked.length === 0 || checked.length > room || importPhotos.isPending}
            onClick={() => {
              importPhotos.mutate(checked, {
                onSuccess: () => {
                  setChecked([])
                },
                onError: failMessage,
              })
            }}
          >
            {importPhotos.isPending
              ? 'Copie des images…'
              : checked.length > room
                ? `${String(room)} place(s) restante(s)`
                : `Garder ${String(checked.length)} image(s)`}
          </Button>
        </div>
      )}
    </section>
  )
}

// ── ② Fiche produit ─────────────────────────────────────────────────────────

function SheetZone({
  project,
  product,
  readOnly,
}: {
  project: Project
  product: Product
  readOnly: boolean
}) {
  const choice = useModelChoice('llm', productData(project))
  const update = useUpdateProduct(product.id)
  const analyze = useAnalyze(product.id)
  const { data: jobs = [] } = useJobs()
  const job = jobs.find(({ id }) => id === product.analysis_job?.id) ?? product.analysis_job
  const running = job !== null && isActive(job)
  const [url, setUrl] = useState(product.source_url ?? '')
  const [name, setName] = useState(product.name)
  const [brand, setBrand] = useState(product.brand_name ?? '')
  const again = url.trim() !== '' && url.trim() === product.source_url && !running

  // Fiche remplie par l'analyse : les champs reprennent ses valeurs.
  const [seen, setSeen] = useState(product.updated_at)
  if (seen !== product.updated_at) {
    setSeen(product.updated_at)
    setName(product.name)
    setBrand(product.brand_name ?? '')
  }

  const save = (changes: Parameters<typeof update.mutate>[0]) => {
    update.mutate(changes, { onError: failMessage })
  }

  return (
    <section className="flex flex-col gap-4" aria-label="Fiche produit">
      <ZoneTitle n={2} title="Fiche produit" />
      {!readOnly && (
        <form
          className="flex flex-col gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            if (!url.trim() || !choice.model) return
            analyze.mutate(
              {
                url: url.trim(),
                force: again,
                model_id: choice.model.id,
                project_id: project.id,
              },
              { onError: failMessage },
            )
          }}
        >
          <Field
            label="Lien du produit"
            type="url"
            placeholder="https://"
            value={url}
            onChange={(event) => {
              setUrl(event.target.value)
            }}
          />
          <div className="flex flex-wrap items-center gap-2">
            <ModelPicker choice={choice} disabled={running || analyze.isPending} />
            <Button
              type="submit"
              icon="spark"
              disabled={running || analyze.isPending || !url.trim() || !choice.model}
            >
              {running
                ? 'Analyse…'
                : choice.withCost(again ? 'Relancer l’analyse' : 'Analyser le lien')}
            </Button>
          </div>
        </form>
      )}
      {running && (
        <ProgressBar value={job.progress} label={job.progress_message ?? 'Analyse en cours…'} />
      )}
      {!running && product.failure_message && (
        <Notice tone="error">{product.failure_message}</Notice>
      )}

      <div className="grid gap-3 sm:grid-cols-2">
        <Field
          label="Nom"
          value={name}
          maxLength={120}
          readOnly={readOnly}
          onChange={(event) => {
            setName(event.target.value)
          }}
          onBlur={() => {
            if (name.trim() !== product.name) save({ name: name.trim() })
          }}
        />
        <Field
          label="Marque"
          value={brand}
          maxLength={120}
          readOnly={readOnly}
          onChange={(event) => {
            setBrand(event.target.value)
          }}
          onBlur={() => {
            if (brand.trim() !== (product.brand_name ?? '')) save({ brand_name: brand.trim() })
          }}
        />
      </div>

      <PriceRow product={product} readOnly={readOnly} />
      {(['promise', 'ingredients', 'benefits', 'claims', 'objections', 'reviews'] as const).map(
        (list) => (
          <ItemList key={list} product={product} list={list} readOnly={readOnly} />
        ),
      )}
      <p className="flex items-center gap-1.5 text-xs text-t3">
        <Icon name="shield" size={13} />
        Une allégation exclue n’est jamais utilisée dans les scripts.
      </p>
    </section>
  )
}

function PriceRow({ product, readOnly }: { product: Product; readOnly: boolean }) {
  const update = useUpdateProduct(product.id)
  const currency = product.price_currency ?? 'XOF'
  const shown = product.price_amount === null ? '' : formatPrice(product.price_amount, currency)
  const [text, setText] = useState(shown)
  const [seen, setSeen] = useState(shown)
  if (seen !== shown) {
    setSeen(shown)
    setText(shown)
  }
  const confirmed = product.price_status === 'confirmed'

  const save = (nextText: string, nextCurrency: string) => {
    const amount = parsePrice(nextText, nextCurrency)
    if (nextText.trim() !== '' && amount === null) {
      toast('Prix illisible : écrivez un nombre, par exemple 12 500.', 'err')
      return
    }
    update.mutate(
      {
        price_amount: amount,
        price_currency: amount === null ? null : nextCurrency,
      },
      { onError: failMessage },
    )
  }

  return (
    <div className="flex flex-wrap items-end gap-2">
      <div className="w-40">
        <Field
          label="Prix"
          inputMode="decimal"
          value={text}
          readOnly={readOnly}
          onChange={(event) => {
            setText(event.target.value)
          }}
          onBlur={() => {
            if (text !== shown) save(text, currency)
          }}
        />
      </div>
      <Select
        aria-label="Devise"
        disabled={readOnly}
        options={CURRENCIES.map((c) => ({ value: c, label: c === 'XOF' ? 'FCFA (XOF)' : c }))}
        value={currency}
        onChange={(event) => {
          if (product.price_amount !== null) save(text, event.target.value)
        }}
      />
      {product.price_amount !== null &&
        (confirmed ? (
          <Badge variant="ok" className="mb-2.5">
            <Icon name="check" size={11} /> Vérifié
          </Badge>
        ) : (
          <>
            <Badge variant="warn" className="mb-2.5">
              À confirmer
            </Badge>
            {!readOnly && (
              <Button
                size="sm"
                variant="ghost"
                className="mb-1"
                aria-label="Confirmer le prix"
                onClick={() => {
                  update.mutate({ price_status: 'confirmed' }, { onError: failMessage })
                }}
              >
                Confirmer
              </Button>
            )}
          </>
        ))}
    </div>
  )
}

function StatusBadge({ item }: { item: Item }) {
  if (item.status === 'verified')
    return (
      <Badge variant="ok">
        <Icon name="check" size={11} /> Vérifié
      </Badge>
    )
  if (item.status === 'excluded')
    return (
      <Badge variant="err">
        <Icon name="x" size={11} /> Exclu
      </Badge>
    )
  return <Badge variant="warn">À confirmer</Badge>
}

function ItemList({
  product,
  list,
  readOnly,
}: {
  product: Product
  list: ListName
  readOnly: boolean
}) {
  const update = useUpdateProduct(product.id)
  const decide = useDecide(product.id)
  const [draft, setDraft] = useState('')
  const items = product[list]
  const label = LIST_LABEL[list]

  const replace = (next: { id?: string; text: string }[]) => {
    update.mutate({ lists: { [list]: next } }, { onError: failMessage })
  }

  return (
    <div className="flex flex-col gap-1.5 border-t border-hair pt-3">
      <h3 className="text-[13px] font-medium text-t2">{label}</h3>
      {items.length === 0 && <p className="text-sm text-t3">Rien pour l’instant.</p>}
      <ul className="flex flex-col gap-1.5">
        {items.map((item) => (
          <li key={item.id} className="flex flex-wrap items-center gap-2 text-sm">
            <span
              className={`min-w-0 flex-1 ${item.status === 'excluded' ? 'text-t3 line-through' : ''}`}
            >
              {item.text}
            </span>
            <span title={item.reason ?? undefined}>
              <StatusBadge item={item} />
            </span>
            {!readOnly && (
              <span className="flex gap-1">
                {item.status !== 'verified' && (
                  <Button
                    size="sm"
                    variant="quiet"
                    onClick={() => {
                      decide.mutate(
                        { itemId: item.id, action: 'confirm' },
                        { onError: failMessage },
                      )
                    }}
                  >
                    Confirmer
                  </Button>
                )}
                {item.status !== 'excluded' && (
                  <Button
                    size="sm"
                    variant="quiet"
                    onClick={() => {
                      decide.mutate(
                        { itemId: item.id, action: 'exclude' },
                        { onError: failMessage },
                      )
                    }}
                  >
                    Exclure
                  </Button>
                )}
                <IconButton
                  icon="x"
                  size="sm"
                  tone="quiet"
                  label={`Retirer « ${item.text} »`}
                  onClick={() => {
                    replace(
                      items
                        .filter(({ id }) => id !== item.id)
                        .map(({ id, text }) => ({ id, text })),
                    )
                  }}
                />
              </span>
            )}
          </li>
        ))}
      </ul>
      {!readOnly && (
        <form
          className="flex gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            if (!draft.trim()) return
            replace([...items.map(({ id, text }) => ({ id, text })), { text: draft.trim() }])
            setDraft('')
          }}
        >
          <Input
            aria-label={`Ajouter : ${label}`}
            placeholder="Ajouter…"
            maxLength={300}
            value={draft}
            className="h-9 flex-1"
            onChange={(event) => {
              setDraft(event.target.value)
            }}
          />
          <IconButton icon="plus" label={`Ajouter à ${label}`} type="submit" />
        </form>
      )}
    </div>
  )
}
