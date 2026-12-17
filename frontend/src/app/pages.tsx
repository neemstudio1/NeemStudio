import { Link, useParams } from 'react-router-dom'

import { Icon } from '@/components/ui/Icon'

import { PlaceholderPage } from './PlaceholderPage'

const linkCard =
  'flex items-center gap-3 rounded-tile border border-(--card-line) bg-panel px-4 py-3 text-sm font-medium transition-colors hover:bg-(--ctl-h)'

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
