"""Point d'entrée de l'API : création de l'app FastAPI et montage des routers."""

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.core.config import get_settings
from app.core.errors import register_error_handlers
from app.core.logging import REQUEST_ID_HEADER, RequestContextMiddleware, configure_logging
from app.modules.accounts.router import router as accounts_router
from app.modules.assembly.router import router as assembly_router
from app.modules.casting.router import router as casting_router
from app.modules.catalog.router import router as catalog_router
from app.modules.creative.router import router as creative_router
from app.modules.credits.router import router as credits_router
from app.modules.generation.router import router as generation_router
from app.modules.health.router import router as health_router
from app.modules.jobs.registry import load_handlers
from app.modules.jobs.router import demo_router
from app.modules.jobs.router import router as jobs_router
from app.modules.media.router import router as media_router
from app.modules.music.router import router as music_router
from app.modules.products.router import router as products_router
from app.modules.projects.router import me_router as my_projects_router
from app.modules.projects.router import router as projects_router
from app.modules.storyboard.router import router as storyboard_router
from app.modules.storyboard.router import shots_router
from app.modules.talents.router import router as talents_router
from app.modules.voices.router import router as voices_router

API_PREFIX = "/api"


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL, json_logs=settings.ENV != "local")

    load_handlers()

    app = FastAPI(
        title="NEEM STUDIO API",
        version=__version__,
        docs_url=f"{API_PREFIX}/docs",
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER],
    )
    # Ajouté en dernier = exécuté en premier : le request_id couvre aussi le CORS et les erreurs.
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)

    api = APIRouter(prefix=API_PREFIX)
    api.include_router(health_router)
    api.include_router(accounts_router)
    api.include_router(media_router)
    api.include_router(catalog_router)
    api.include_router(projects_router)
    api.include_router(my_projects_router)
    api.include_router(products_router)
    api.include_router(creative_router)
    api.include_router(talents_router)
    api.include_router(voices_router)
    api.include_router(casting_router)
    api.include_router(storyboard_router)
    api.include_router(shots_router)
    api.include_router(generation_router)
    api.include_router(assembly_router)
    api.include_router(music_router)
    api.include_router(jobs_router)
    api.include_router(credits_router)
    if not settings.is_production:
        api.include_router(demo_router)
    # Un module par service : api.include_router(<module>_router, prefix="/<module>")
    app.include_router(api)

    return app


app = create_app()
