import { Link, useParams } from 'react-router-dom'

import { Icon } from '@/components/ui/Icon'

import { PlaceholderPage } from './PlaceholderPage'
import { STUDIOS } from './shell/navigation'

const linkCard =
  'flex items-center gap-3 rounded-tile border border-(--card-line) bg-panel px-4 py-3 text-sm font-medium transition-colors hover:bg-(--ctl-h)'

export function StudiosPage() {
  return (
    <PlaceholderPage
      title="Studios"
      upcoming="La bibliothèque des studios et leurs formats arrivent dans une prochaine tâche."
    >
      <ul className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
        {STUDIOS.map((studio) => (
          <li key={studio.slug}>
            <Link to={`/studios/${studio.slug}`} className={linkCard}>
              <Icon name="studio" size={17} className="text-t3" />
              {studio.name}
            </Link>
          </li>
        ))}
      </ul>
    </PlaceholderPage>
  )
}

export function StudioPage() {
  const { slug } = useParams()
  const studio = STUDIOS.find((item) => item.slug === slug)
  if (!studio)
    return (
      <PlaceholderPage
        title="Studio introuvable"
        eyebrow="Studios"
        upcoming="Ce studio n’existe pas."
      >
        <Link to="/studios" className="font-semibold text-acc">
          Voir tous les studios
        </Link>
      </PlaceholderPage>
    )
  return (
    <PlaceholderPage
      title={studio.name}
      eyebrow="Studios"
      upcoming="Le parcours guidé de ce studio arrive dans une prochaine tâche."
    />
  )
}

export function ProjectsPage() {
  return (
    <PlaceholderPage
      title="Projets"
      upcoming="La liste de vos projets arrive dans une prochaine tâche."
    />
  )
}

export function ProjectStepPage() {
  const { id = '', etape = '' } = useParams()
  return (
    <PlaceholderPage
      title={`Étape « ${etape} »`}
      eyebrow={`Projets › ${id}`}
      upcoming="Les étapes du parcours (produit, script, casting, storyboard…) arrivent avec le moteur de projets."
    />
  )
}

export function TalentsPage() {
  return (
    <PlaceholderPage
      title="AI Talent"
      upcoming="La bibliothèque de talents IA arrive dans une prochaine tâche."
    />
  )
}

export function AudioPage() {
  return (
    <PlaceholderPage
      title="Audio"
      upcoming="Voix, doublage et effets sonores arrivent dans une prochaine tâche."
    />
  )
}

export function CreditsPage() {
  return (
    <PlaceholderPage
      title="Crédits & abonnement"
      upcoming="Le solde réel, les plans et l’historique arrivent avec le module crédits (J11). Le solde affiché dans la barre est fictif."
    />
  )
}

export function SettingsPage() {
  return (
    <PlaceholderPage
      title="Paramètres"
      upcoming="Les autres réglages (langue, intégrations…) arrivent dans les prochaines tâches."
    >
      <ul className="grid gap-2.5 sm:grid-cols-2">
        <li>
          <Link to="/parametres/equipe" className={linkCard}>
            <Icon name="users" size={17} className="text-t3" />
            Équipe et rôles
          </Link>
        </li>
      </ul>
    </PlaceholderPage>
  )
}

export function AdminPage() {
  return (
    <PlaceholderPage
      title="Administration"
      upcoming="La console d’administration de la plateforme arrive dans une prochaine tâche."
    />
  )
}
