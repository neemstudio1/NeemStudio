"""Job product.analyze : lit la page du lien, puis remplit la fiche avec l'IA.

La lecture est enregistrée avant l'appel à l'IA : si celui-ci échoue, la relance reprend le texte
déjà lu, sans relire la page (ni repayer Firecrawl).
"""

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.ai_gateway.errors import ProviderError
from app.modules.ai_gateway.service import get_llm
from app.modules.catalog import service as catalog
from app.modules.jobs.registry import JobHandler, Output, register
from app.modules.jobs.rules import MAX_ATTEMPTS
from app.modules.jobs.runner import JobRun
from app.modules.products import analysis, service
from app.modules.products.fetch import ReadFailedError, ensure_public, new_client, normalize_url
from app.modules.products.models import Product
from app.modules.products.readers import PageContent, read_page
from app.modules.products.rules import (
    FAILURE_MESSAGES,
    MAX_PHOTOS,
    REUSE_READING,
    ExtractionMethod,
    FailureReason,
)
from app.modules.products.service import ANALYZE

logger = structlog.get_logger("app.products")


async def _product(db: AsyncSession, run: JobRun) -> Product:
    """Le produit visé par le job, verrouillé le temps de l'écriture (404 s'il a été supprimé)."""
    product = await db.scalar(
        select(Product)
        .where(
            Product.id == uuid.UUID(run.input["product_id"]),
            Product.workspace_id == run.job.workspace_id,
            Product.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if product is None:
        raise AppError("product_not_found", "Ce produit a été supprimé.", 404)
    return product


async def _recent(run: JobRun, url: str) -> PageContent | None:
    """Même lien lu il y a moins de 24 h dans l'espace : on reprend ce texte."""
    async with run.tools.sessions() as db:
        found = await db.scalar(
            select(Product)
            .where(
                Product.workspace_id == run.job.workspace_id,
                Product.source_url == url,
                Product.page_text.is_not(None),
                Product.fetched_at > datetime.now(UTC) - REUSE_READING,
            )
            .order_by(Product.fetched_at.desc())
            .limit(1)
        )
    if found is None or found.page_text is None:
        return None
    raw = found.raw_payload or {}
    return PageContent(
        text=found.page_text,
        title=found.name or None,
        image_urls=list(found.found_images),
        method=ExtractionMethod(found.extraction_method),
        duration_ms=0,
        raw_payload=raw or None,
        shopify=dict(raw.get("facts") or {}),
    )


async def _save(run: JobRun, **values: Any) -> None:
    """Enregistre tout de suite ces champs sur le produit, dans sa propre transaction."""
    async with run.tools.sessions() as db, db.begin():
        product = await _product(db, run)
        for name, value in values.items():
            setattr(product, name, value)


async def _read(run: JobRun, url: str) -> PageContent:
    """Lit la page du lien (sans IA) et enregistre ce qui a été lu.

    Vérifie le lien (https, adresse publique), reprend une lecture de moins de 24 h si elle
    existe, sinon lit la page (Shopify, navigateur ou Firecrawl : readers.read_page). Un échec
    est noté sur le produit avec sa raison, que l'écran affiche.
    """
    await run.report_progress(5, "Vérification du lien…")
    async with new_client() as client:
        try:
            url = normalize_url(url)
            await ensure_public(url)
            page = None if run.input.get("force") else await _recent(run, url)
            if page is None:
                await run.report_progress(20, "Lecture de la page…")
                page = await read_page(url, run.tools.settings, client)
        except ReadFailedError as exc:
            await _save(
                run, failure_reason=exc.reason, fetched_at=datetime.now(UTC), source_url=url
            )
            raise AppError(exc.reason.value, FAILURE_MESSAGES[exc.reason], 422) from exc
    await run.add_cost(page.cost_usd)
    raw = {**(page.raw_payload or {}), "facts": page.shopify} if page.shopify else None
    await _save(
        run,
        source_url=url,
        extraction_method=page.method,
        page_text=page.text,
        raw_payload=raw,
        found_images=page.image_urls,
        failure_reason=None,
        fetched_at=datetime.now(UTC),
    )
    return page


async def _first_photos(run: JobRun) -> list[uuid.UUID]:
    """Produit encore sans photo : les premières images de la page remplissent les places
    (4 au plus, la 1re devient la principale). Jamais si l'utilisateur a déjà ses photos."""
    async with run.tools.sessions() as db, db.begin():
        product = await _product(db, run)
        if await service.photo_ids(db, product.id) or not product.found_images:
            return []
        created = await service.copy_images(
            db,
            run.tools.storage,
            product,
            list(product.found_images),
            created_by=product.created_by,
            room=MAX_PHOTOS,
            strict=False,
        )
    for media_id in created:  # après le commit : la tâche trouve le média
        try:
            await asyncio.to_thread(run.tools.thumbnails, media_id)
        except Exception as exc:
            logger.warning("thumbnail_not_queued", error=type(exc).__name__)
    return created


async def analyze_link(run: JobRun) -> Output:
    """Le travail du job product.analyze, exécuté par le worker après « Analyser le lien ».

    1. lit la page (_read) ;
    2. fait remplir la fiche par l'IA (analysis.analyze), en réessayant plus tard si l'IA est
       momentanément indisponible ;
    3. recopie le résultat dans la fiche (analysis.apply) ;
    4. si le produit n'a pas encore de photo, garde les premières images de la page.
    """
    page = await _read(run, str(run.input["url"]))
    await run.report_progress(60, "Remplissage de la fiche…")
    async with run.tools.sessions() as db:
        model = await catalog.llm_of_job(db, run.job.model_id)
    try:
        result = await analysis.analyze(get_llm(model.provider_ref, run.tools.settings), page)
    except ProviderError as exc:
        if exc.retryable and run.job.attempts < MAX_ATTEMPTS:
            raise  # nouvel essai plus tard ; la page ne sera pas relue
        await _save(run, failure_reason=FailureReason.AI_FAILED)
        reason = FailureReason.AI_FAILED
        raise AppError(reason.value, FAILURE_MESSAGES[reason], 502) from exc
    await run.add_cost(result.real_cost)
    async with run.tools.sessions() as db, db.begin():
        product = await _product(db, run)
        previous_name = product.name
        analysis.apply(product, page, result.output)
        product.failure_reason = None
        # Projets au nom automatique : « Nouveau projet · UGC Studio » → « <produit> · UGC Studio ».
        await service.rename_projects(db, product, previous_name)
    await run.report_progress(90, "Récupération des photos…")
    photos = await _first_photos(run)
    return {
        "product_id": run.input["product_id"],
        "method": page.method.value,
        "model": result.model,
        "prompt_version": analysis.prompt()[1],
        "photos_added": len(photos),
    }


register(ANALYZE, JobHandler("Analyse du lien", analyze_link, timeout_s=150))
