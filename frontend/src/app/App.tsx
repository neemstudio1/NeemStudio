import { MutationCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { createBrowserRouter, RouterProvider } from 'react-router-dom'

import { Toaster } from '@/components/ui/Toast'
import { AuthProvider } from '@/features/auth/AuthProvider'
import { handleInsufficientCredits } from '@/features/credits/insufficient'
import { ApiError } from '@/lib/api/client'
import { useApplyTheme } from '@/lib/theme'

import { routes } from './routes'

const queryClient = new QueryClient({
  // Refus faute de crédits (402), où qu'il survienne : fenêtre « Crédits insuffisants ».
  mutationCache: new MutationCache({ onError: handleInsufficientCredits }),
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      // Une erreur 4xx ne se corrige pas en réessayant.
      retry: (count, error) => !(error instanceof ApiError && error.status < 500) && count < 2,
    },
  },
})

const router = createBrowserRouter(routes)

export function App() {
  useApplyTheme()
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <RouterProvider router={router} />
        <Toaster />
      </AuthProvider>
    </QueryClientProvider>
  )
}
