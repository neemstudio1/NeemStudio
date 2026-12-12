import { useEffect, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'

import { Badge } from '@/components/ui/Badge'
import { Button } from '@/components/ui/Button'
import { Card } from '@/components/ui/Card'
import { Chip } from '@/components/ui/Chip'
import { Drawer } from '@/components/ui/Drawer'
import { Dropdown, DropdownItem } from '@/components/ui/Dropdown'
import { Field, TextareaField } from '@/components/ui/Field'
import { Icon } from '@/components/ui/Icon'
import { IconButton } from '@/components/ui/IconButton'
import { ICONS, type IconName } from '@/components/ui/icons'
import { Modal } from '@/components/ui/Modal'
import { ProgressBar } from '@/components/ui/ProgressBar'
import { SegmentedControl } from '@/components/ui/SegmentedControl'
import { Select } from '@/components/ui/Select'
import { Skeleton } from '@/components/ui/Skeleton'
import { Stepper } from '@/components/ui/Stepper'
import { toast } from '@/components/ui/toastStore'
import { Toggle } from '@/components/ui/Toggle'
import { Tooltip } from '@/components/ui/Tooltip'
import { ThemeToggle } from '@/app/shell/ThemeToggle'

const ICON_NAMES = Object.keys(ICONS) as IconName[]

const STEPS = [
  { label: 'Produit', description: 'Photos et fiche' },
  { label: 'Script', description: 'Hook inclus' },
  { label: 'Casting' },
  { label: 'Storyboard' },
  { label: 'Génération' },
]

/** Vitrine du design system (développement uniquement) : chaque composant en Nuit et en Jour. */
export default function DesignPage() {
  useEffect(() => {
    document.title = 'Design system · NEEM STUDIO'
  }, [])

  return (
    <div className="min-h-dvh">
      <header className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-hair bg-(--nav) px-5 backdrop-blur-[20px]">
        <Link to="/" className="font-[760] tracking-[-0.02em]">
          NEEM STUDIO
        </Link>
        <span className="text-t3">/</span>
        <h1 className="font-semibold">Design system</h1>
        <Badge variant="demo">Dev</Badge>
        <div className="ml-auto">
          <ThemeToggle />
        </div>
      </header>
      <div className="grid xl:grid-cols-2">
        <ThemeColumn theme="dark" title="Nuit" />
        <ThemeColumn theme="light" title="Jour" />
      </div>
    </div>
  )
}

function ThemeColumn({ theme, title }: { theme: 'dark' | 'light'; title: string }) {
  return (
    <section
      data-theme={theme}
      aria-label={`Thème ${title}`}
      className="flex min-w-0 flex-col gap-8 bg-bg px-[clamp(12px,2vw,32px)] py-8 text-t1"
    >
      <h2 className="eyebrow">Thème {title}</h2>
      <Showcase />
    </section>
  )
}

function Block({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-3">
      <h3 className="text-[13px] font-semibold text-t2">{title}</h3>
      {children}
    </div>
  )
}

function Row({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap items-center gap-2.5">{children}</div>
}

function Showcase() {
  const [toggle, setToggle] = useState(true)
  const [toggle2, setToggle2] = useState(false)
  const [format, setFormat] = useState<'9:16' | '1:1' | '16:9'>('9:16')
  const [chips, setChips] = useState<string[]>(['UGC'])
  const [step, setStep] = useState(2)
  const [modal, setModal] = useState(false)
  const [drawer, setDrawer] = useState(false)
  const [progress, setProgress] = useState(62)

  return (
    <>
      <Block title="Couleurs">
        <div className="grid grid-cols-4 gap-2 sm:grid-cols-8">
          {[
            'bg',
            's1',
            's2',
            's3',
            's4',
            'acc',
            'sec',
            'mark',
            't1',
            't2',
            't3',
            'ok',
            'warn',
            'err',
            'line',
            'hair',
          ].map((token) => (
            <div key={token} className="flex flex-col gap-1">
              <span
                className="h-10 rounded-control border border-hair"
                style={{ background: `var(--${token})` }}
              />
              <code className="font-mono text-[11px] text-t3">--{token}</code>
            </div>
          ))}
        </div>
      </Block>

      <Block title="Typographie">
        <Card className="flex flex-col gap-2">
          <p className="eyebrow">Sur-titre</p>
          <p className="text-[32px] leading-tight font-semibold tracking-[-0.025em]">
            Titre de page
          </p>
          <p className="text-xl font-semibold">Titre de section</p>
          <p className="text-[15px] text-t2">Texte courant, Geist 14–15 px, secondaire en --t2.</p>
          <p className="text-xs text-t3">Métadonnée, 12 px, --t3</p>
          <p className="font-mono text-[13px]">Geist Mono · 1 250 crédits · 00:12:04 · F20</p>
        </Card>
      </Block>

      <Block title="Boutons — primary, white, ghost, quiet (30 / 36 / 44 px)">
        {(['primary', 'white', 'ghost', 'quiet'] as const).map((variant) => (
          <Row key={variant}>
            <Button variant={variant} size="sm">
              Petit
            </Button>
            <Button variant={variant} icon="spark">
              Générer
            </Button>
            <Button variant={variant} size="lg">
              Grand
            </Button>
            <Button variant={variant} disabled>
              Désactivé
            </Button>
          </Row>
        ))}
        <Row>
          <Button variant="danger" icon="trash">
            Supprimer
          </Button>
        </Row>
      </Block>

      <Block title="IconButton (libellé obligatoire) et Tooltip">
        <Row>
          <IconButton icon="share" label="Partager" size="sm" />
          <IconButton icon="download" label="Télécharger" />
          <IconButton icon="heart" label="Ajouter aux favoris" size="lg" />
          <IconButton icon="dots" label="Plus d’actions" tone="quiet" />
          <Tooltip label="Copie le lien dans le presse-papiers">
            <Button variant="ghost" size="sm" icon="copy">
              Copier
            </Button>
          </Tooltip>
        </Row>
      </Block>

      <Block title="Champs">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label="Nom du produit"
            placeholder="Sérum Lumi"
            hint="Tel qu’il apparaît sur l’emballage."
          />
          <Field label="Prix" defaultValue="abc" error="Saisissez un nombre." />
          <label className="flex flex-col gap-1.5 text-[13px] font-medium text-t2">
            Langue
            <Select
              defaultValue="fr"
              options={[
                { value: 'fr', label: 'Français' },
                { value: 'wo', label: 'Wolof' },
                { value: 'pcm', label: 'Pidgin' },
              ]}
            />
          </label>
          <Field label="Désactivé" value="Lecture seule" disabled readOnly />
          <div className="sm:col-span-2">
            <TextareaField
              label="Brief"
              placeholder="Décrivez la publicité en une ou deux phrases…"
            />
          </div>
        </div>
      </Block>

      <Block title="Toggle">
        <Card tone="inset" padding="sm" className="flex flex-col gap-3">
          <Toggle label="Sous-titres automatiques" checked={toggle} onChange={setToggle} />
          <Toggle
            label="Économie de données"
            description="Miniatures seulement, vidéos au clic"
            checked={toggle2}
            onChange={setToggle2}
          />
          <Toggle label="Indisponible" checked={false} onChange={() => undefined} disabled />
        </Card>
      </Block>

      <Block title="Chip et SegmentedControl">
        <Row>
          {['UGC', 'Produit', 'Storytelling', 'Animation'].map((label) => (
            <Chip
              key={label}
              selected={chips.includes(label)}
              onClick={() => {
                setChips((value) =>
                  value.includes(label)
                    ? value.filter((item) => item !== label)
                    : [...value, label],
                )
              }}
            >
              {label}
            </Chip>
          ))}
          <Chip icon="filter">Filtres</Chip>
        </Row>
        <SegmentedControl
          label="Format"
          value={format}
          onChange={setFormat}
          options={[
            { value: '9:16', label: '9:16' },
            { value: '1:1', label: '1:1' },
            { value: '16:9', label: '16:9' },
          ]}
        />
      </Block>

      <Block title="Badges">
        <Row>
          <Badge variant="new">New</Badge>
          <Badge variant="top">Top</Badge>
          <Badge variant="demo">Démo</Badge>
          <Badge variant="code">F20</Badge>
          <Badge variant="ok">Prêt</Badge>
          <Badge variant="warn">En attente</Badge>
          <Badge variant="err">Échec</Badge>
          <Badge>Brouillon</Badge>
        </Row>
      </Block>

      <Block title="Card">
        <div className="grid gap-3 sm:grid-cols-2">
          <Card>
            <p className="font-semibold">Carte</p>
            <p className="mt-1 text-[13px] text-t2">Surface pleine des zones de travail.</p>
          </Card>
          <Card tone="inset">
            <p className="font-semibold">Sous-zone</p>
            <p className="mt-1 text-[13px] text-t2">Réglages regroupés dans une carte.</p>
          </Card>
        </div>
      </Block>

      <Block title="Modal, Drawer, Dropdown, Toast">
        <Row>
          <Button
            variant="ghost"
            onClick={() => {
              setModal(true)
            }}
          >
            Ouvrir une modale
          </Button>
          <Button
            variant="ghost"
            onClick={() => {
              setDrawer(true)
            }}
          >
            Ouvrir un tiroir
          </Button>
          <Dropdown
            triggerClassName="inline-flex h-9 items-center gap-2 rounded-control bg-(--btn-ghost) border border-(--btn-line) px-4 text-sm font-semibold hover:bg-(--btn-ghost-h)"
            trigger={
              <>
                Menu <Icon name="chev" size={12} />
              </>
            }
          >
            {(close) => (
              <>
                <DropdownItem icon="edit" onSelect={close}>
                  Renommer
                </DropdownItem>
                <DropdownItem icon="copy" onSelect={close}>
                  Dupliquer
                </DropdownItem>
                <DropdownItem icon="trash" description="Action définitive" onSelect={close}>
                  Supprimer
                </DropdownItem>
              </>
            )}
          </Dropdown>
          <Button
            variant="ghost"
            onClick={() => {
              toast('Projet enregistré.', 'ok')
            }}
          >
            Toast
          </Button>
          <Button
            variant="quiet"
            onClick={() => {
              toast('La génération a échoué. Vos crédits ont été rendus.', 'err')
            }}
          >
            Toast d’erreur
          </Button>
        </Row>
        {modal && (
          <Modal
            title="Lancer la génération ?"
            onClose={() => {
              setModal(false)
            }}
          >
            <p className="text-sm text-t2">4 vidéos 9:16 de 15 s. Coût estimé :</p>
            <p className="mt-1 font-mono text-lg font-semibold">120 crédits</p>
            <div className="mt-6 flex justify-end gap-2">
              <Button
                variant="ghost"
                onClick={() => {
                  setModal(false)
                }}
              >
                Annuler
              </Button>
              <Button
                onClick={() => {
                  setModal(false)
                }}
              >
                Générer
              </Button>
            </div>
          </Modal>
        )}
        {drawer && (
          <Drawer
            title="Détail du plan"
            onClose={() => {
              setDrawer(false)
            }}
          >
            <div className="flex flex-col gap-4">
              <Skeleton className="aspect-video w-full rounded-tile" />
              <Field label="Légende" defaultValue="Plan 3 — application du sérum" />
            </div>
          </Drawer>
        )}
      </Block>

      <Block title="Skeleton">
        <div className="flex items-center gap-3">
          <Skeleton className="size-12 rounded-full" />
          <div className="flex flex-1 flex-col gap-2">
            <Skeleton className="h-4 w-2/3" />
            <Skeleton className="h-3 w-1/3" />
          </div>
        </div>
      </Block>

      <Block title="Stepper vertical et ProgressBar">
        <div className="grid gap-6 sm:grid-cols-2">
          <Card tone="inset" padding="sm">
            <Stepper steps={STEPS} current={step} onSelect={setStep} />
          </Card>
          <div className="flex flex-col gap-4">
            <ProgressBar label="Génération" value={progress} showValue />
            <ProgressBar label="Import" value={100} />
            <Row>
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  setStep((value) => Math.min(value + 1, STEPS.length - 1))
                  setProgress((value) => Math.min(value + 12, 100))
                }}
              >
                Étape suivante
              </Button>
            </Row>
          </div>
        </div>
      </Block>

      <Block title={`Icônes (${String(ICON_NAMES.length)})`}>
        <ul className="grid grid-cols-[repeat(auto-fill,minmax(72px,1fr))] gap-1.5">
          {ICON_NAMES.map((name) => (
            <li
              key={name}
              className="flex flex-col items-center gap-1.5 rounded-control px-1 py-2 text-t2 hover:bg-hover"
            >
              <Icon name={name} size={18} />
              <span className="font-mono text-[10px] text-t3">{name}</span>
            </li>
          ))}
        </ul>
      </Block>
    </>
  )
}
