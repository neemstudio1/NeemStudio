"""Sécurité : vérification des jetons Supabase.

L'authentification est livrée par une tâche dédiée ; ce module en sera le point d'entrée
(dépendance FastAPI `get_current_user` qui valide le JWT via SUPABASE_JWT_SECRET
ou SUPABASE_JWKS_URL).
"""
