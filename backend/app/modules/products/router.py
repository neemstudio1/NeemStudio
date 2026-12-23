"""Routes /api/products : toutes passent par l'espace actif (en-tête X-Workspace-Id)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response

from app.core.db import DbSession
from app.modules.accounts.context import WorkspaceContext, require_permission
from app.modules.jobs import tasks
from app.modules.jobs.schemas import JobOut
from app.modules.media.storage import StorageBackend, get_storage
from app.modules.media.tasks import ThumbnailQueue, get_thumbnail_queue
from app.modules.products import service
from app.modules.products.rules import ItemStatus
from app.modules.products.schemas import (
    AnalyzeIn,
    ImportIn,
    PhotosIn,
    ProductCreate,
    ProductOut,
    ProductSummary,
    ProductUpdate,
)

router = APIRouter(prefix="/products", tags=["products"])

Reader = Annotated[WorkspaceContext, Depends(require_permission("projects:read"))]
Writer = Annotated[WorkspaceContext, Depends(require_permission("projects:write"))]
Storage = Annotated[StorageBackend, Depends(get_storage)]
Queue = Annotated[ThumbnailQueue, Depends(get_thumbnail_queue)]


@router.get("")
async def list_products(
    ctx: Reader,
    db: DbSession,
    storage: Storage,
    q: Annotated[str | None, Query(max_length=120)] = None,
) -> list[ProductSummary]:
    """Produits de l'espace (« Choisir un produit existant »)."""
    return await service.list_products(db, ctx, storage, q)


@router.post("", status_code=201)
async def create_product(
    body: ProductCreate, ctx: Writer, db: DbSession, storage: Storage
) -> ProductOut:
    return await service.create_product(db, ctx, storage, body)


@router.get("/{product_id}")
async def get_product(
    product_id: uuid.UUID, ctx: Reader, db: DbSession, storage: Storage
) -> ProductOut:
    return await service.get_product(db, ctx, storage, product_id)


@router.patch("/{product_id}")
async def update_product(
    product_id: uuid.UUID, body: ProductUpdate, ctx: Writer, db: DbSession, storage: Storage
) -> ProductOut:
    return await service.update_product(db, ctx, storage, product_id, body)


@router.delete("/{product_id}", status_code=204)
async def delete_product(product_id: uuid.UUID, ctx: Writer, db: DbSession) -> Response:
    await service.delete_product(db, ctx, product_id)
    return Response(status_code=204)


@router.post("/{product_id}/analyze", status_code=202)
async def analyze(
    product_id: uuid.UUID,
    body: AnalyzeIn,
    ctx: Writer,
    db: DbSession,
    background: BackgroundTasks,
) -> JobOut:
    """Lance la lecture du lien et le remplissage de la fiche. Suivi en direct par job.*."""
    job = await service.start_analysis(db, ctx, product_id, body.url, force=body.force)
    background.add_task(tasks.launch, job)
    return job


@router.put("/{product_id}/photos")
async def set_photos(
    product_id: uuid.UUID, body: PhotosIn, ctx: Writer, db: DbSession, storage: Storage
) -> ProductOut:
    """Photos du produit, dans l'ordre : la première est la principale (4 au plus)."""
    return await service.set_photos(db, ctx, storage, product_id, body.media_ids)


@router.post("/{product_id}/photos/import")
async def import_photos(
    product_id: uuid.UUID,
    body: ImportIn,
    ctx: Writer,
    db: DbSession,
    storage: Storage,
    queue: Queue,
    background: BackgroundTasks,
) -> ProductOut:
    """Copie dans notre stockage les images trouvées cochées, et les ajoute aux photos."""
    product, created = await service.import_images(db, ctx, storage, product_id, body.urls)
    for media_id in created:
        background.add_task(queue, media_id)
    return product


@router.post("/{product_id}/claims/{item_id}/confirm")
async def confirm_item(
    product_id: uuid.UUID, item_id: uuid.UUID, ctx: Writer, db: DbSession, storage: Storage
) -> ProductOut:
    """« Confirmer » une information de la fiche (promesse, allégation, avis…)."""
    return await service.decide(db, ctx, storage, product_id, item_id, ItemStatus.VERIFIED)


@router.post("/{product_id}/claims/{item_id}/exclude")
async def exclude_item(
    product_id: uuid.UUID, item_id: uuid.UUID, ctx: Writer, db: DbSession, storage: Storage
) -> ProductOut:
    """« Exclure » : l'information ne sera jamais utilisée dans un script."""
    return await service.decide(db, ctx, storage, product_id, item_id, ItemStatus.EXCLUDED)
