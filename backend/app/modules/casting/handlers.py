"""Jobs de l'étape Références : une fiche 16:9 par cible, les lieux et les tenues proposés.

Fiches (refs.character, refs.product, refs.scale, refs.set) : draw() prépare la demande, le moteur
la dépose chez le fournisseur puis la suit sans occuper le worker (Submission), finish() range
l'image. Prix du modèle réservé à la création du job, débité seulement si l'image est produite.
Les petits textes (description du produit, taille d'après sa photo, lieux) sont écrits par le
modèle de texte le moins cher, non facturé à part.
"""

import asyncio
import uuid
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.ai_gateway.errors import ProviderError
from app.modules.ai_gateway.interfaces import JobProvider, LLMMessage, ProviderJob
from app.modules.ai_gateway.service import get_image_provider, get_llm, media_refs, save_outputs
from app.modules.casting import references, sheets
from app.modules.casting.references import State
from app.modules.casting.rules import (
    CHARACTER_JOB,
    OUTFITS_JOB,
    PLACES_JOB,
    PRODUCT_JOB,
    SCALE_JOB,
    SET_JOB,
    SHEET_RATIO,
    RefKind,
)
from app.modules.catalog import service as catalog
from app.modules.creative import service as creative
from app.modules.jobs.registry import JobHandler, Output, Submission, register
from app.modules.jobs.rules import MAX_ATTEMPTS
from app.modules.jobs.runner import JobRun
from app.modules.media.models import Media
from app.modules.media.probe import image_thumbnail
from app.modules.media.rules import MediaKind
from app.modules.products import service as products
from app.modules.products.models import Product
from app.modules.projects.models import Project
from app.modules.talents import creation
from app.modules.talents.models import Talent
from app.modules.talents.rules import TalentSlot

AI_FAILED = "L’IA n’a pas pu préparer cette fiche. Relancez la génération."
# Photo montrée au modèle de texte, assez grande pour lire une étiquette (plus grand côté, pixels).
PHOTO_SIZE = 1024


async def _state(db: AsyncSession, run: JobRun) -> State:
    project = await db.get(Project, uuid.UUID(run.input["project_id"]))
    if project is None or project.workspace_id != run.job.workspace_id or project.deleted_at:
        raise AppError("project_not_found", "Ce projet a été supprimé.", 404)
    return await references.read(db, project)


async def _ask[T: BaseModel](run: JobRun, messages: Sequence[LLMMessage], schema: type[T]) -> T:
    """Un petit texte, écrit par le modèle le moins cher."""
    async with run.tools.sessions() as db:
        writer = await catalog.cheapest_llm(db)
    try:
        result = await get_llm(writer.provider_ref, run.tools.settings).complete(messages, schema)
    except ProviderError as exc:
        if exc.retryable and run.job.attempts < MAX_ATTEMPTS:
            raise
        raise AppError("ai_failed", AI_FAILED, 502) from exc
    await run.add_cost(result.real_cost)
    answer: T = result.output
    return answer


def _facts(product: Product) -> dict[str, Any]:
    """Ce que l'IA sait du produit : jamais son prix ni ses allégations."""
    return {
        "nom": product.name,
        "marque": product.brand_name,
        "categorie": product.category,
        "description": product.description,
    }


# ── Demandes d'images ───────────────────────────────────────────────────────


async def _character(run: JobRun, state: State) -> tuple[str, list[Media], int | None]:
    async with run.tools.sessions() as db:
        talent = await db.get_one(Talent, uuid.UUID(run.input["talent_id"]))
        portrait = await db.scalar(
            select(Media).where(
                Media.talent_id == talent.id,
                Media.talent_slot == TalentSlot.PORTRAIT,
                Media.deleted_at.is_(None),
            )
        )
    if portrait is None:
        raise AppError("portrait_missing", "Ce personnage n’a plus de portrait.", 409)
    outfit = run.input.get("outfit") or talent.style
    return creation.sheet_prompt(talent.identity_prompt, outfit), [portrait], talent.seed


async def _product(run: JobRun, state: State) -> tuple[str, list[Media], int | None]:
    async with run.tools.sessions() as db:
        product = await db.get_one(Product, uuid.UUID(run.input["product_id"]))
        photos = await products.photos_of(db, product.id)
    if not photos:
        raise AppError("photo_missing", "Ce produit n’a plus de photo.", 422)
    await run.report_progress(5, "Lecture de la fiche produit…")
    look = await _ask(
        run, sheets.messages("_product", "produit", _facts(product)), sheets.ProductLook
    )
    return sheets.product_prompt(look, product.height_cm, product.width_cm), photos, None


async def _size(run: JobRun, state: State, product: Product, sheet: Media) -> dict[str, Any]:
    """La phrase de taille : l'IA regarde la photo et estime la taille, une fois par produit. La
    phrase est ensuite reprise mot pour mot. Notée tout de suite : un nouvel essai ne la réécrit
    pas."""
    known = references.known_size(state)
    if known is not None:
        return known
    await run.report_progress(5, "Estimation de la taille d’après la photo…")
    async with run.tools.sessions() as db:
        photos = await products.photos_of(db, product.id)
    content = await run.tools.storage.read((photos or [sheet])[0].storage_key)
    facts: dict[str, Any] = {
        **_facts(product),
        "lignes_de_la_page": sheets.size_hints(product.page_text),
    }
    if product.height_cm is not None and product.width_cm is not None:
        facts["hauteur_cm"] = float(product.height_cm)
        facts["largeur_cm"] = float(product.width_cm)
    photo = await asyncio.to_thread(image_thumbnail, content, PHOTO_SIZE)
    look = await _ask(run, sheets.messages("_size", "produit", facts, photo), sheets.SizeLook)
    async with run.tools.sessions() as db, db.begin():
        height, width = await products.keep_size(
            db, product.id, sheets.rounded(look.hauteur_cm), sheets.rounded(look.largeur_cm)
        )
        size = {
            "product_id": str(product.id),
            "label": sheets.size_label(height, width),
            "clues": look.indices,
            "sentence": sheets.size_sentence(height, width, look),
            "position": look.position,
            "gesture": look.geste_exact,
        }
        await references.save_step_data(db, state.project.id, "size", size)
    return size


async def _scale(run: JobRun, state: State) -> tuple[str, list[Media], int | None]:
    person, thing = state.sheet(RefKind.CHARACTER), state.sheet(RefKind.PRODUCT)
    if state.product is None or person is None or thing is None:
        raise AppError("scale_locked", references.NOT_READY[RefKind.PRODUCT], 422)
    size = await _size(run, state, state.product, thing)
    # L'ordre compte : le gabarit parle de la « référence 1 » et de la « référence 2 ».
    text = sheets.scale_prompt(size["sentence"], size["position"], size["gesture"])
    return text, [person, thing], None


async def _set(run: JobRun, state: State) -> tuple[str, list[Media], int | None]:
    place = sheets.Place.model_validate(run.input["place"])
    return sheets.set_prompt(place, state.studio.references_prompt), [], None


_REQUESTS = {
    CHARACTER_JOB: _character,
    PRODUCT_JOB: _product,
    SCALE_JOB: _scale,
    SET_JOB: _set,
}


async def draw(run: JobRun) -> Submission:
    """Prépare la demande : le prompt et les images de référence, lisibles par le fournisseur."""
    if run.job.model_id is None:
        raise AppError("model_not_found", "Modèle d’images introuvable.", 500)
    async with run.tools.sessions() as db:
        state = await _state(db, run)
        provider = await get_image_provider(db, run.job.model_id, run.tools.settings)
    text, medias, seed = await _REQUESTS[run.job.kind](run, state)
    refs = await media_refs(run.tools.storage, medias)
    await run.report_progress(10, "Envoi au modèle d’images…")
    return Submission(
        provider, lambda: provider.generate(text, refs, ratio=SHEET_RATIO, n=1, seed=seed)
    )


async def finish(
    run: JobRun, db: AsyncSession, provider: JobProvider, result: ProviderJob
) -> Output:
    """L'image est prête : elle devient un média de l'espace et une fiche à approuver."""
    [media, *_] = await save_outputs(
        db,
        run.tools.storage,
        provider,
        result,
        workspace_id=run.job.workspace_id,
        kind=MediaKind.IMAGE,
        created_by=uuid.UUID(run.input["user_id"]),
    )
    saved = await references.save_sheet(db, run.job.kind, run.input, media)
    return {"media_ids": [str(media.id)], "result_id": str(saved)}


# ── Lieux proposés ──────────────────────────────────────────────────────────


async def places(run: JobRun) -> Output:
    """Trois lieux pour le décor de la vidéo, d'après le produit, le script et le pays."""
    async with run.tools.sessions() as db:
        state = await _state(db, run)
        script = await creative.script_text(db, state.project.id)
    first = state.characters[0].talent if state.characters else None
    product, target = state.product, state.project.settings
    request = {
        "produit": _facts(product) if product else None,
        "public": target.get("audience") or (product.audience if product else None),
        "script": script,
        # Le pays visé par la publicité ; sans lui, celui du personnage.
        "pays": target.get("market") or (f"{first.city} ({first.country})" if first else None),
        # Pas ses consignes d'images : elles citent ses décors habituels (salle de bain, séjour…).
        "format": f"{state.studio.name} : {state.studio.description}",
    }
    await run.report_progress(20, "Recherche des lieux…")
    answer = await _ask(run, sheets.messages("_places", "demande", request), sheets.ProposedPlaces)
    async with run.tools.sessions() as db, db.begin():
        await references.save_step_data(
            db,
            state.project.id,
            "places",
            {"product_id": str(product.id) if product else None, **answer.model_dump()},
        )
    return {"places": len(answer.lieux)}


async def outfits(run: JobRun) -> Output:
    """La tenue de chaque personnage, adaptée au décor choisi, au produit et au script."""
    async with run.tools.sessions() as db:
        state = await _state(db, run)
        script = await creative.script_text(db, state.project.id)
    place, product = references.chosen_place(state), state.product
    request = {
        "produit": _facts(product) if product else None,
        "decor": place.model_dump(include={"titre", "lieu", "zone_action", "lumiere"})
        if place
        else None,
        "script": script,
        "format": f"{state.studio.name} : {state.studio.description}",
        "pays": state.project.settings.get("market"),
        "personnages": [
            {
                "role": c.role.key,
                "nom": c.role.label,
                "genre": c.talent.gender,
                "age": c.talent.age,
                "tenue_actuelle": references.worn_outfit(state, c),
            }
            for c in state.characters
        ],
    }
    await run.report_progress(20, "Choix de la tenue…")
    answer = await _ask(
        run, sheets.messages("_outfits", "demande", request), sheets.ProposedOutfits
    )
    roles = {c.role.key for c in state.characters}
    kept = {o.role: o.tenue for o in answer.tenues if o.role in roles}
    async with run.tools.sessions() as db, db.begin():
        await references.save_step_data(
            db,
            state.project.id,
            "outfits",
            {"for": references.outfit_context(state), "roles": kept},
        )
    return {"outfits": len(kept)}


for _kind, _label in (
    (CHARACTER_JOB, "Fiche du personnage"),
    (PRODUCT_JOB, "Fiche du produit"),
    (SCALE_JOB, "Fiche de taille"),
    (SET_JOB, "Fiche du décor"),
):
    register(_kind, JobHandler(_label, draw, finish=finish, timeout_s=600))
register(PLACES_JOB, JobHandler("Lieux proposés", places, timeout_s=300))
register(OUTFITS_JOB, JobHandler("Tenue proposée", outfits, timeout_s=300))
