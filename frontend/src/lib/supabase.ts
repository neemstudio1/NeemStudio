import { createClient } from '@supabase/supabase-js'

const url = import.meta.env.VITE_SUPABASE_URL
const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY

if (!url || !key) {
  throw new Error(
    'Configuration manquante : VITE_SUPABASE_URL et VITE_SUPABASE_PUBLISHABLE_KEY (voir frontend/.env.example).',
  )
}

/** Session conservée dans le navigateur et jeton renouvelé automatiquement. */
export const supabase = createClient(url, key)
