import { lazy, Suspense } from 'react'
import { Navigate, type RouteObject } from 'react-router-dom'

import { InvitationPage } from '@/features/accounts/InvitationPage'
import { TeamPage } from '@/features/accounts/TeamPage'
import { ForgotPasswordPage } from '@/features/auth/ForgotPasswordPage'
import { LoginPage } from '@/features/auth/LoginPage'
import { ProtectedRoute } from '@/features/auth/ProtectedRoute'
import { ResetPasswordPage } from '@/features/auth/ResetPasswordPage'
import { SignupPage } from '@/features/auth/SignupPage'
import { FormatsPage } from '@/features/catalog/FormatsPage'
import { StudioPage } from '@/features/catalog/StudioPage'
import { StudiosPage } from '@/features/catalog/StudiosPage'
import { ProjectsPage } from '@/features/projects/ProjectsPage'
import { ProjectStepPage } from '@/features/projects/ProjectStepPage'

import { AppLayout } from './AppLayout'
import { HomePage } from './HomePage'
import { AdminPage, AudioPage, CreditsPage, SettingsPage, TalentsPage } from './pages'

// Vitrine des composants : chargée à la demande et absente du build de production.
const DesignPage = import.meta.env.DEV ? lazy(() => import('@/features/design/DesignPage')) : null
const MediaLabPage = import.meta.env.DEV
  ? lazy(() => import('@/features/media/MediaLabPage'))
  : null
const JobLabPage = import.meta.env.DEV ? lazy(() => import('@/features/jobs/JobLabPage')) : null

// Un module = un dossier dans src/features/ ; ses pages se branchent ici, sous ProtectedRoute.
export const routes: RouteObject[] = [
  { path: '/connexion', element: <LoginPage /> },
  { path: '/inscription', element: <SignupPage /> },
  { path: '/mot-de-passe-oublie', element: <ForgotPasswordPage /> },
  { path: '/nouveau-mot-de-passe', element: <ResetPasswordPage /> },
  {
    element: <ProtectedRoute />,
    children: [
      { path: '/invitation/:token', element: <InvitationPage /> },
      {
        element: <AppLayout />,
        children: [
          { path: '/', element: <HomePage /> },
          { path: '/studios', element: <StudiosPage /> },
          { path: '/studios/:id', element: <StudioPage /> },
          { path: '/meta-ads', element: <FormatsPage channel="meta" /> },
          { path: '/tiktok-reels', element: <FormatsPage channel="social" /> },
          { path: '/projets', element: <ProjectsPage /> },
          { path: '/projets/:id', element: <ProjectStepPage /> },
          { path: '/projets/:id/:etape', element: <ProjectStepPage /> },
          { path: '/talents', element: <TalentsPage /> },
          { path: '/audio', element: <AudioPage /> },
          { path: '/credits', element: <CreditsPage /> },
          { path: '/parametres', element: <SettingsPage /> },
          { path: '/parametres/equipe', element: <TeamPage /> },
          { path: '/parametres/*', element: <SettingsPage /> },
          { path: '/admin/*', element: <AdminPage /> },
          ...(MediaLabPage
            ? [
                {
                  path: '/design/medias',
                  element: (
                    <Suspense>
                      <MediaLabPage />
                    </Suspense>
                  ),
                },
              ]
            : []),
          ...(JobLabPage
            ? [
                {
                  path: '/design/taches',
                  element: (
                    <Suspense>
                      <JobLabPage />
                    </Suspense>
                  ),
                },
              ]
            : []),
        ],
      },
    ],
  },
  ...(DesignPage
    ? [
        {
          path: '/design',
          element: (
            <Suspense>
              <DesignPage />
            </Suspense>
          ),
        },
      ]
    : []),
  { path: '*', element: <Navigate to="/" replace /> },
]
