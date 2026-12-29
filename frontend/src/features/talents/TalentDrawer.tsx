import { Link } from 'react-router-dom'

import { Badge } from '@/components/ui/Badge'
import { Drawer } from '@/components/ui/Drawer'
import { Icon } from '@/components/ui/Icon'
import { Skeleton } from '@/components/ui/Skeleton'
import { CatalogImage } from '@/features/catalog/CatalogImage'

import { SheetPicture } from './CreateTalentModal'
import { TAG_LABEL, useTalent, type SheetImage, type Talent } from './api'

/** Fiche d'un talent : portrait, identité, fiche personnage. Sa voix se choisit au Casting. */
export function TalentDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { data: talent, isPending, isError } = useTalent(id)
  return (
    <Drawer title={talent?.name ?? 'Talent'} onClose={onClose}>
      {isPending ? (
        <div className="flex flex-col gap-3" aria-label="Chargement de la fiche">
          <Skeleton className="h-72 w-full rounded-card" />
          <Skeleton className="h-24 w-full rounded-card" />
        </div>
      ) : isError ? (
        <p className="text-sm text-t2">Ce talent est introuvable.</p>
      ) : (
        <TalentSheet talent={talent} />
      )}
    </Drawer>
  )
}

function TalentSheet({ talent }: { talent: Talent }) {
  return (
    <div className="flex flex-col gap-5">
      <div className="relative -mx-5 h-[340px] overflow-hidden max-[420px]:h-[300px]">
        <CatalogImage src={talent.portrait_url} className="size-full [&_img]:object-[50%_15%]" />
        <span
          aria-hidden="true"
          className="absolute inset-0 bg-[linear-gradient(0deg,var(--bg)_0%,transparent_55%)]"
        />
        <span className="absolute inset-x-5 bottom-3 flex flex-wrap gap-1.5">
          {talent.tags.map((tag) => (
            <Badge key={tag} variant="code">
              {TAG_LABEL[tag]}
            </Badge>
          ))}
        </span>
      </div>

      <div>
        <p className="eyebrow">
          {talent.role_label} · {talent.city}
        </p>
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
          <Fact label="Âge apparent" value={`${String(talent.age)} ans`} />
          <Fact label="Genre" value={talent.gender === 'female' ? 'Femme' : 'Homme'} />
          <Fact label="Style" value={talent.style} />
          <Fact label="Personnalité" value={talent.personality} />
          <Fact
            label="Utilisations"
            value={
              talent.usage_count === 0
                ? 'Aucun projet pour l’instant'
                : `${String(talent.usage_count)} projet${talent.usage_count > 1 ? 's' : ''}`
            }
          />
          <Fact label="Origine" value={talent.is_public ? 'Talent NEEM' : 'Votre espace'} />
        </dl>
      </div>

      {talent.sheet_url && (
        <section aria-label="Fiche complète" className="flex flex-col gap-3">
          <h3 className="text-xs font-semibold tracking-wide text-t3 uppercase">Fiche complète</h3>
          <SheetPicture url={talent.sheet_url} name={talent.name} />
        </section>
      )}

      {(talent.views.length > 0 || talent.expressions.length > 0) && (
        <section aria-label="Fiche personnage" className="flex flex-col gap-3">
          <h3 className="text-xs font-semibold tracking-wide text-t3 uppercase">
            Fiche personnage
          </h3>
          <Gallery images={talent.views} tall />
          {talent.expressions.length > 0 && (
            <>
              <h4 className="text-xs text-t3">Expressions</h4>
              <Gallery images={talent.expressions} />
            </>
          )}
        </section>
      )}

      <p className="flex items-start gap-2 rounded-tile bg-panel-2 px-3 py-2.5 text-xs text-t2">
        <Icon name="shield" size={14} className="mt-0.5 shrink-0 text-ok" />
        {talent.from_photo
          ? 'Créé à partir d’une vraie photo : vous avez confirmé avoir l’accord de cette personne.'
          : 'Talent synthétique : son visage est généré, ce n’est pas une personne réelle.'}
      </p>

      {talent.is_ready ? (
        <Link
          to={`/studios?talent=${talent.id}`}
          className="inline-flex h-11 items-center justify-center gap-2 rounded-control bg-acc px-4 font-semibold text-acc-ink"
        >
          Utiliser dans un projet
          <Icon name="arrowR" size={15} />
        </Link>
      ) : (
        <p className="text-sm text-t2">
          Ce personnage est à terminer : ouvrez-le depuis la liste pour garder son portrait ou en
          demander un autre.
        </p>
      )}
    </div>
  )
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-t3">{label}</dt>
      <dd className="font-medium break-words">{value}</dd>
    </div>
  )
}

export function Gallery({ images, tall = false }: { images: SheetImage[]; tall?: boolean }) {
  return (
    <ul className={`grid gap-2 ${tall ? 'grid-cols-4 max-[420px]:grid-cols-2' : 'grid-cols-3'}`}>
      {images.map((image) => (
        <li key={image.slot}>
          <figure className="flex flex-col gap-1">
            <CatalogImage
              src={image.url}
              className={`w-full rounded-tile ${tall ? 'aspect-[3/4]' : 'aspect-[6/5]'} [&_img]:object-[50%_20%]`}
            />
            <figcaption className="text-center text-xs text-t3">{image.label}</figcaption>
          </figure>
        </li>
      ))}
    </ul>
  )
}
