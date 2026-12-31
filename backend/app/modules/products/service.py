"""Produits : fiche, photos, informations confirmées ou exclues, lancement de l'analyse."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import urlsplit

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext, scoped
from app.modules.catalog import service as catalog
from app.modules.catalog.models import AiModel, Studio
from app.modules.catalog.rules import ModelKind, ProjectStep
from app.modules.credits import service as credits
from app.modules.jobs import service as jobs
from app.modules.jobs.models import Job
from app.modules.jobs.rules import ACTIVE
from app.modules.jobs.schemas import JobOut
from app.modules.media import service as media_service
from app.modules.media.models import Media
from app.modules.media.rules import MAX_SIZE, MediaKind, MediaSource, MediaStatus
from app.modules.media.storage import StorageBackend
from app.modules.products import analysis as sheet
from app.modules.products.analysis import GUARDED, guarded
from app.modules.products.fetch import ReadFailedError, fetch, new_client, normalize_url
from app.modules.products.models import Product
from app.modules.products.rules import (
    FAILURE_MESSAGES,
    LISTS,
    PHOTO_SLOTS,
    FailureReason,
    ItemSource,
    ItemStatus,
    PriceStatus,
    ProductSlot,
)
from app.modules.products.schemas import (
    AnalyzeIn,
    Item,
    Photo,
    ProductCreate,
    ProductOut,
    ProductSummary,
    ProductUpdate,
)
from app.modules.projects import rules as project_rules
from app.modules.projects import workflow
from app.modules.projects.models import Project, ProjectStepRow

logger = structlog.get_logger("app.products")

ANALYZE = "product.analyze"
LIST_LIMIT = 100
USER_EXCLUDED = "Exclue par l’utilisateur."


def not_found() -> AppError:
    return AppError("product_not_found", "Produit introuvable.", 404)


async def _get(
    db: AsyncSession, ctx: WorkspaceContext, product_id: uuid.UUID, *, lock: bool = False
) -> Product:
    query = scoped(
        select(Product).where(Product.id == product_id, Product.deleted_at.is_(None)), ctx
    )
    product = await db.scalar(query.with_for_update() if lock else query)
    if product is None:
        raise not_found()
    return product


async def _photos(db: AsyncSession, storage: StorageBackend, product: Product) -> list[Photo]:
    signed = await media_service.sign(storage, await photos_of(db, product.id))
    return [
        Photo(
            media_id=s.media.id,
            position=PHOTO_SLOTS.index(ProductSlot(s.media.product_slot or "")),
            url=s.url,
            thumbnail_url=s.thumbnail_url,
        )
        for s in signed
    ]


async def detail(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, product: Product
) -> ProductOut:
    job = await db.get(Job, product.analysis_job_id) if product.analysis_job_id else None
    lists = {name: [Item(**item) for item in product.analysis.get(name, [])] for name in LISTS}
    reason = product.failure_reason
    return ProductOut(
        id=product.id,
        name=product.name,
        brand_name=product.brand_name,
        description=product.description,
        category=product.category,
        audience=product.audience,
        price_amount=product.price_amount,
        price_currency=product.price_currency,
        price_status=product.price_status,
        **lists,
        photos=await _photos(db, storage, product),
        found_images=product.found_images,
        source_url=product.source_url,
        extraction_method=product.extraction_method,
        failure_reason=reason,
        failure_message=FAILURE_MESSAGES[FailureReason(reason)] if reason else None,
        fetched_at=product.fetched_at,
        analysis_job=JobOut.of(job) if job else None,
        created_at=product.created_at,
        updated_at=product.updated_at,
    )


# ── Fiche ───────────────────────────────────────────────────────────────────


async def create_product(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, body: ProductCreate
) -> ProductOut:
    product = Product(
        workspace_id=ctx.workspace.id,
        name=body.name,
        brand_name=body.brand_name or None,
        created_by=ctx.user.id,
    )
    db.add(product)
    await db.flush()
    return await detail(db, ctx, storage, product)


async def list_products(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, query: str | None
) -> list[ProductSummary]:
    """Produits de l'espace, du plus récent au plus ancien, avec leur photo principale."""
    statement = scoped(
        select(Product)
        .where(Product.deleted_at.is_(None), Product.name != "")
        .order_by(Product.updated_at.desc(), Product.id)
        .limit(LIST_LIMIT),
        ctx,
    )
    if query:
        pattern = f"%{query.strip()}%"
        statement = statement.where(Product.name.ilike(pattern) | Product.brand_name.ilike(pattern))
    found = list(await db.scalars(statement))
    medias = await db.scalars(
        select(Media).where(
            Media.product_id.in_([product.id for product in found]),
            Media.product_slot == ProductSlot.PHOTO_1,
        )
    )
    photos = {
        s.media.product_id: s.thumbnail_url or s.url
        for s in await media_service.sign(storage, medias.all())
    }
    return [
        ProductSummary(
            id=product.id,
            name=product.name,
            brand_name=product.brand_name,
            photo_url=photos.get(product.id),
            updated_at=product.updated_at,
        )
        for product in found
    ]


async def get_product(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, product_id: uuid.UUID
) -> ProductOut:
    return await detail(db, ctx, storage, await _get(db, ctx, product_id))


def _merge(
    current: list[dict[str, Any]], sent: list[Any], *, claims: bool, guard: bool
) -> list[dict[str, Any]]:
    """Garde le statut des lignes existantes ; une ligne nouvelle ou réécrite est vérifiée par le
    garde-fou."""
    by_id = {item["id"]: item for item in current}
    merged = []
    for line in sent:
        old = by_id.get(str(line.id)) if line.id else None
        if old is not None and old["text"] == line.text:
            merged.append(old)
            continue
        status = ItemStatus.TO_CONFIRM if claims else ItemStatus.VERIFIED
        new = guarded(line.text, status, None) if guard else sheet.item(line.text, status)
        new["source"] = ItemSource.USER.value
        if old is not None:
            new["id"] = old["id"]
        merged.append(new)
    return merged


async def update_product(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    product_id: uuid.UUID,
    changes: ProductUpdate,
) -> ProductOut:
    product = await _get(db, ctx, product_id, lock=True)
    previous_name = product.name
    values = changes.model_dump(exclude_unset=True, exclude={"lists"})
    if "price_amount" in values and "price_status" not in values:
        values["price_status"] = PriceStatus.TO_CONFIRM
    if values.get("name") is None:
        values.pop("name", None)  # le nom ne se vide pas en null
    for field in ("brand_name", "description", "category", "audience"):
        if field in values and not values[field]:
            values[field] = None
    for field, value in values.items():
        setattr(product, field, value)
    if changes.lists:
        analysis = dict(product.analysis)
        for name, sent in changes.lists.items():
            analysis[name] = _merge(
                analysis.get(name, []), sent, claims=name == "claims", guard=name in GUARDED
            )
        product.analysis = analysis
    if product.name != previous_name:
        await rename_projects(db, product, previous_name)
    await db.flush()
    return await detail(db, ctx, storage, product)


async def rename_projects(db: AsyncSession, product: Product, previous: str | None) -> None:
    """Le produit a changé de nom (saisie ou analyse du lien) : les projets qui le présentent
    et portent encore un nom automatique prennent le nouveau. Un nom choisi par l'utilisateur
    n'est jamais touché."""
    rows = await db.execute(
        select(Project, Studio.name)
        .join(Studio, Studio.id == Project.studio_id)
        .where(
            Project.product_id == product.id,
            Project.workspace_id == product.workspace_id,
            Project.deleted_at.is_(None),
        )
    )
    for project, studio in rows:
        new = project_rules.renamed(project.name, studio, product.name, previous)
        if new:
            project.name = new


async def name_project(
    db: AsyncSession, project: Project, previous_product: uuid.UUID | None
) -> None:
    """Le projet vient de recevoir un produit : il prend son nom, si son nom est encore
    automatique (nom de création, ou nom tiré du produit précédent)."""
    product = await db.get(Product, project.product_id) if project.product_id else None
    if product is None:
        return
    previous = await db.get(Product, previous_product) if previous_product else None
    studio = await db.scalar(select(Studio.name).where(Studio.id == project.studio_id))
    new = project_rules.renamed(
        project.name, studio or "", product.name, previous.name if previous else None
    )
    if new:
        project.name = new


async def delete_product(db: AsyncSession, ctx: WorkspaceContext, product_id: uuid.UUID) -> None:
    """Retiré de la liste ; les projets qui le présentaient le perdent."""
    product = await _get(db, ctx, product_id, lock=True)
    product.deleted_at = datetime.now(UTC)
    await db.flush()


async def decide(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    product_id: uuid.UUID,
    item_id: uuid.UUID,
    status: ItemStatus,
) -> ProductOut:
    """« Confirmer » (verified) ou « Exclure » (excluded) une information."""
    product = await _get(db, ctx, product_id, lock=True)
    analysis = {name: list(items) for name, items in product.analysis.items()}
    for items in analysis.values():
        for index, item in enumerate(items):
            if item["id"] == str(item_id):
                reason = item.get("reason") if status is ItemStatus.EXCLUDED else None
                items[index] = {
                    **item,
                    "status": status.value,
                    "reason": reason or (USER_EXCLUDED if status is ItemStatus.EXCLUDED else None),
                    "decided_by": str(ctx.user.id),
                    "decided_at": datetime.now(UTC).isoformat(),
                }
                product.analysis = analysis
                await db.flush()
                return await detail(db, ctx, storage, product)
    raise AppError("item_not_found", "Information introuvable.", 404)


# ── Photos ──────────────────────────────────────────────────────────────────


async def _images(db: AsyncSession, ctx: WorkspaceContext, ids: list[uuid.UUID]) -> list[Media]:
    medias = await media_service.list_media(db, ctx, ids)
    if len(medias) != len(ids) or any(
        m.kind != MediaKind.IMAGE or m.status != MediaStatus.READY for m in medias
    ):
        raise AppError("photo_invalid", "Choisissez des images de votre médiathèque.", 422)
    return medias


async def set_photos(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    product_id: uuid.UUID,
    media_ids: list[uuid.UUID],
) -> ProductOut:
    """Remplace la photo du produit ; une liste vide la retire."""
    product = await _get(db, ctx, product_id, lock=True)
    images = {m.id: m for m in await _images(db, ctx, media_ids)}
    if any(m.product_id not in (None, product.id) for m in images.values()):
        raise AppError("photo_taken", "Cette photo appartient déjà à un autre produit.", 409)
    if any(m.talent_id or m.product_slot == ProductSlot.SHEET for m in images.values()):
        raise AppError("photo_invalid", "Choisissez une vraie photo du produit.", 422)
    await _use_photo(db, product, images[media_ids[0]] if media_ids else None)
    return await detail(db, ctx, storage, product)


async def _use_photo(db: AsyncSession, product: Product, photo: Media | None) -> None:
    """Pose la photo du produit. L'ancienne quitte sa place mais reste dans la médiathèque ; la
    taille, estimée d'après elle, est oubliée."""
    await db.execute(
        update(Media)
        .where(Media.product_id == product.id, Media.product_slot != ProductSlot.SHEET)
        .values(product_id=None, product_slot=None)
    )
    if photo is not None:
        photo.product_id, photo.product_slot = product.id, ProductSlot.PHOTO_1
    product.height_cm = product.width_cm = None
    product.updated_at = datetime.now(UTC)
    await db.flush()


async def photos_of(db: AsyncSession, product_id: uuid.UUID) -> list[Media]:
    """La photo du produit (liste vide s'il n'en a pas)."""
    return list(
        await db.scalars(
            select(Media)
            .where(Media.product_id == product_id, Media.product_slot.in_(PHOTO_SLOTS))
            .order_by(Media.product_slot)
        )
    )


async def keep_size(
    db: AsyncSession, product_id: uuid.UUID, height: Decimal, width: Decimal
) -> tuple[Decimal, Decimal]:
    """Note la taille estimée. La première reste : toutes les vidéos du produit ont la même."""
    product = await db.get_one(Product, product_id, with_for_update=True)
    if product.height_cm is None or product.width_cm is None:
        product.height_cm, product.width_cm = height, width
        await db.flush()
    return product.height_cm, product.width_cm


async def sheet_of(db: AsyncSession, product_id: uuid.UUID) -> Media | None:
    """La fiche des neuf vues du produit, si elle est faite."""
    media: Media | None = await db.scalar(
        select(Media).where(Media.product_id == product_id, Media.product_slot == ProductSlot.SHEET)
    )
    return media


async def keep_sheet(db: AsyncSession, product_id: uuid.UUID, media: Media) -> None:
    """Range la nouvelle fiche du produit. L'ancienne quitte sa place mais reste : un autre projet
    a pu l'approuver."""
    await db.scalar(select(Product.id).where(Product.id == product_id).with_for_update())
    old = await sheet_of(db, product_id)
    if old is not None:
        old.product_id = old.product_slot = None
        await db.flush()
    media.product_id, media.product_slot = product_id, ProductSlot.SHEET
    await db.flush()


async def copy_image(
    db: AsyncSession,
    storage: StorageBackend,
    product: Product,
    urls: list[str],
    *,
    created_by: uuid.UUID | None,
    strict: bool,
) -> uuid.UUID | None:
    """Copie dans notre stockage (médiathèque) la première image lisible de cette liste, venue d'un
    autre site : elle devient la photo du produit. strict : une image illisible est une erreur ;
    sinon on essaie la suivante."""
    async with new_client() as client:
        for url in dict.fromkeys(urls):
            try:
                file = await fetch(
                    client, url, max_bytes=MAX_SIZE[MediaKind.IMAGE], accept="image/*"
                )
                if file.status != 200:
                    raise ReadFailedError(FailureReason.BLOCKED, f"image en {file.status}")
                media = await media_service.save_generated_media(
                    db,
                    storage,
                    workspace_id=product.workspace_id,
                    content=file.content,
                    kind=MediaKind.IMAGE,
                    mime=file.content_type.split(";")[0].strip() or None,
                    created_by=created_by,
                    original_name=urlsplit(url).path.rsplit("/", 1)[-1] or None,
                    source=MediaSource.IMPORT,
                )
            except (ReadFailedError, AppError) as exc:
                if strict:
                    raise AppError(
                        "image_unreadable", "Cette image n’a pas pu être récupérée.", 422
                    ) from exc
                logger.info("product_image_skipped", reason=type(exc).__name__)
                continue
            except Exception as exc:  # remplissage automatique : une image ne bloque jamais
                if strict:
                    raise
                logger.warning("product_image_failed", error=type(exc).__name__)
                continue
            await _use_photo(db, product, media)
            return media.id
    return None


async def import_images(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    product_id: uuid.UUID,
    urls: list[str],
) -> tuple[ProductOut, list[uuid.UUID]]:
    """L'image trouvée sur la page que l'utilisateur a choisie devient la photo du produit.
    Renvoie aussi le média créé (miniature à planifier après le commit)."""
    product = await _get(db, ctx, product_id, lock=True)
    if any(url not in product.found_images for url in urls):
        raise AppError("image_unknown", "Cette image ne vient pas de la page analysée.", 422)
    created = await copy_image(db, storage, product, urls, created_by=ctx.user.id, strict=True)
    return await detail(db, ctx, storage, product), [created] if created else []


# ── Analyse ─────────────────────────────────────────────────────────────────


async def _remember_model(
    db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID, model: AiModel
) -> None:
    """L'étape Produit de ce projet retient le modèle choisi (404 hors de l'espace actif)."""
    project = await db.scalar(
        scoped(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)), ctx)
    )
    if project is None:
        raise AppError("project_not_found", "Projet introuvable.", 404)
    row = await db.scalar(
        select(ProjectStepRow)
        .where(ProjectStepRow.project_id == project.id, ProjectStepRow.step == ProjectStep.PRODUCT)
        .with_for_update()
    )
    if row is not None:
        workflow.remember_model(row, model)


async def start_analysis(
    db: AsyncSession, ctx: WorkspaceContext, product_id: uuid.UUID, request: AnalyzeIn
) -> JobOut:
    """Crée le job d'analyse et réserve le prix du modèle de texte choisi. À faire après le
    commit : launch(job)."""
    product = await _get(db, ctx, product_id, lock=True)
    try:
        url = normalize_url(request.url)
    except ReadFailedError as exc:
        raise AppError(
            FailureReason.INVALID_URL.value, FAILURE_MESSAGES[FailureReason.INVALID_URL], 422
        ) from exc
    if product.analysis_job_id:
        status = await db.scalar(select(Job.status).where(Job.id == product.analysis_job_id))
        if status in ACTIVE:
            raise AppError("analysis_running", "Une analyse de ce produit est déjà en cours.", 409)
    model = await catalog.pick_model(db, ModelKind.LLM, request.model_id)
    if request.project_id is not None:
        await _remember_model(db, ctx, request.project_id, model)
    job = await jobs.create_job(
        db,
        kind=ANALYZE,
        input={"product_id": str(product.id), "url": url, "force": request.force},
        workspace_id=ctx.workspace.id,
        project_id=request.project_id,
        model_id=model.id,
        credits_estimated=credits.cost_of(model),
    )
    # source_url change à la lecture seulement : sinon la recherche d'une page déjà lue
    # trouverait ce produit avec le texte de son ancien lien.
    product.analysis_job_id = job.id
    await db.flush()
    return job


# ── Étape « Produit » ───────────────────────────────────────────────────────


async def missing_for_step(db: AsyncSession, project: Project) -> list[str]:
    """Ce qui manque pour valider l'étape : au moins 1 photo, un nom, une durée et un ratio."""
    product = None
    if project.product_id:
        product = await db.scalar(
            select(Product).where(
                Product.id == project.product_id,
                Product.workspace_id == project.workspace_id,
                Product.deleted_at.is_(None),
            )
        )
    missing = []
    if product is None:
        missing += ["Au moins une photo du produit", "Nom du produit"]
    else:
        if not await photos_of(db, product.id):
            missing.append("Au moins une photo du produit")
        if not product.name.strip():
            missing.append("Nom du produit")
    if not project.target_duration_s:
        missing.append("Durée de la vidéo")
    if not project.ratio:
        missing.append("Ratio de la vidéo")
    return missing


async def ensure_in_workspace(
    db: AsyncSession, ctx: WorkspaceContext, product_id: uuid.UUID
) -> None:
    await _get(db, ctx, product_id)
