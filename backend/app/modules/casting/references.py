"""Étape Références : les fiches qui fixent l'apparence avant de générer les plans.

Quatre blocs à approuver, une fiche 16:9 par cible (media_references) :

- Personnage : la fiche de chaque talent du casting. « Changer la tenue » en crée une autre pour ce
  projet seulement ; celle du talent n'est jamais modifiée ;
- Produit : neuf vues faites à partir de sa vraie photo. Elle appartient au produit
  (media.product_slot = sheet) et resservira dans ses autres vidéos ;
- Taille : le personnage avec le produit, à sa vraie taille. L'IA l'estime d'après la photo du
  produit : rien à saisir. Possible quand les deux fiches précédentes sont approuvées ;
- Décor : un seul lieu par vidéo. L'IA en propose trois, d'après le produit et le script ; celui
  que le client choisit est montré sous six angles, dans une seule image.

La fiche affichée est celle de la ligne media_references ; sans ligne, celle du talent ou du
produit, encore à approuver. Une nouvelle image arrive toujours non approuvée. Régénérer le
personnage ou le produit retire aussi l'approbation de la taille.

Données de l'étape (project_steps.data) : `places` (lieux proposés) et `size` (phrase de
taille, reprise mot pour mot dans les plans).
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext
from app.modules.casting import sheets
from app.modules.casting.models import MediaReference
from app.modules.casting.rules import (
    BLOCK_LABEL,
    BLOCK_ORDER,
    CHARACTER_JOB,
    LABEL_MAX,
    OUTFITS_JOB,
    PLACES_JOB,
    PRODUCT_JOB,
    SCALE_JOB,
    SET_JOB,
    SET_LABEL,
    SHEET_JOBS,
    RefKind,
)
from app.modules.casting.schemas import (
    CharacterRef,
    PlaceOut,
    ProductRef,
    RefBlockOut,
    RefJob,
    RefSheet,
    RefsStepOut,
    ScaleRef,
    SetRef,
)
from app.modules.casting.service import (
    cast_rows,
    ensure_editable,
    profile_of,
    project_of,
    steps_of,
    unapprove,
)
from app.modules.catalog import service as catalog
from app.modules.catalog.models import AiModel, Studio
from app.modules.catalog.profile import Profile, Role
from app.modules.catalog.rules import ModelKind, ProjectStep
from app.modules.credits import service as credits
from app.modules.jobs import service as jobs
from app.modules.jobs.models import Job
from app.modules.jobs.rules import ACTIVE
from app.modules.jobs.schemas import JobOut
from app.modules.media import service as media_service
from app.modules.media.models import Media
from app.modules.media.storage import StorageBackend
from app.modules.products import service as products
from app.modules.products.models import Product
from app.modules.projects import workflow
from app.modules.projects.models import Project, ProjectStepRow
from app.modules.talents import service as talents
from app.modules.talents.models import Talent
from app.modules.talents.rules import TalentSlot

# ── Lecture ─────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class Character:
    """Un personnage du casting : son rang dans le Studio, son rôle, le talent et sa fiche."""

    position: int
    role: Role
    talent: Talent
    own_sheet: Media | None


@dataclass(frozen=True, slots=True)
class State:
    """Tout ce que l'étape sait d'un projet, lu une fois par demande."""

    project: Project
    studio: Studio
    profile: Profile
    row: ProjectStepRow
    characters: list[Character]
    product: Product | None
    product_sheet: Media | None
    # Fiches du projet, par type et rang, avec leur image.
    refs: dict[tuple[RefKind, int], tuple[MediaReference, Media]]

    def sheet(self, kind: RefKind, position: int = 0) -> Media | None:
        """La fiche à montrer : celle du projet, sinon celle du talent ou du produit."""
        kept = self.refs.get((kind, position))
        if kept is not None:
            return kept[1]
        if kind is RefKind.PRODUCT:
            return self.product_sheet
        if kind is RefKind.CHARACTER:
            return next((c.own_sheet for c in self.characters if c.position == position), None)
        return None

    def approved(self, kind: RefKind, position: int = 0) -> bool:
        kept = self.refs.get((kind, position))
        return kept is not None and kept[0].approved_at is not None

    def positions(self, kind: RefKind) -> range:
        """Les fiches attendues : une par rôle, et une seule pour le produit, la taille et le
        décor (aucun décor si le format n'en montre pas : conversation vocale)."""
        if kind is RefKind.CHARACTER:
            return range(len(self.profile.roles))
        if kind is RefKind.SET:
            return range(1 if self.profile.settings else 0)
        if self.product is None or (kind is RefKind.SCALE and not self.profile.roles):
            return range(0)
        return range(1)

    @property
    def size(self) -> str | None:
        """Nom attendu de la fiche de taille : il porte la taille du produit. None : pas encore
        estimée."""
        product = self.product
        return sheets.size_label(product.height_cm, product.width_cm) if product else None

    @property
    def scale_outdated(self) -> bool:
        """La taille du produit a été estimée de nouveau depuis cette fiche (autre photo)."""
        kept = self.refs.get((RefKind.SCALE, 0))
        return kept is not None and self.size is not None and kept[0].label != self.size

    @property
    def scale_blocker(self) -> str | None:
        """Ce qui manque pour créer ou approuver la fiche de taille."""
        waiting = [
            f"« {BLOCK_LABEL[kind]} »"
            for kind in (RefKind.CHARACTER, RefKind.PRODUCT)
            if not self.is_approved(kind)
        ]
        return f"Approuvez d’abord {' et '.join(waiting)}." if waiting else None

    def is_approved(self, kind: RefKind) -> bool:
        expected = self.positions(kind)
        if kind is RefKind.SCALE and self.scale_outdated:
            return False
        return bool(expected) and all(self.approved(kind, n) for n in expected)

    def not_ready(self, kind: RefKind) -> str | None:
        """Pourquoi ce bloc ne peut pas être approuvé (None : il peut l'être)."""
        if kind is RefKind.CHARACTER and len(self.characters) < len(self.profile.roles):
            return "Attribuez d’abord un talent à chaque rôle (étape Casting)."
        if any(self.sheet(kind, n) is None for n in self.positions(kind)):
            return NOT_READY[kind]
        if kind is RefKind.SCALE:
            if self.scale_outdated:
                return "La taille du produit a changé : régénérez cette fiche."
            return self.scale_blocker
        return None


NOT_READY = {
    RefKind.CHARACTER: "Créez d’abord la fiche de chaque personnage.",
    RefKind.PRODUCT: "Créez d’abord la fiche du produit.",
    RefKind.SCALE: "Créez d’abord la fiche de taille.",
    RefKind.SET: "Créez d’abord la fiche du décor.",
}


async def read(db: AsyncSession, project: Project) -> State:
    studio, profile = await profile_of(db, project)
    row = workflow.find(await steps_of(db, project), ProjectStep.REFS)
    cast = {c.role_key: c.talent_id for c in await cast_rows(db, project.id)}
    people = {t.id: t for t in await db.scalars(select(Talent).where(Talent.id.in_(cast.values())))}
    own = {
        m.talent_id: m
        for m in await db.scalars(
            select(Media).where(
                Media.talent_id.in_(cast.values()),
                Media.talent_slot == TalentSlot.SHEET,
                Media.deleted_at.is_(None),
            )
        )
    }
    product = await db.get(Product, project.product_id) if project.product_id else None
    if product is not None and product.deleted_at is not None:
        product = None
    rows = await db.execute(
        select(MediaReference, Media)
        .join(Media, Media.id == MediaReference.media_id)
        .where(MediaReference.project_id == project.id, Media.deleted_at.is_(None))
    )
    return State(
        project=project,
        studio=studio,
        profile=profile,
        row=row,
        characters=[
            Character(number, role, people[cast[role.key]], own.get(cast[role.key]))
            for number, role in enumerate(profile.roles)
            if role.key in cast
        ],
        product=product,
        product_sheet=await products.sheet_of(db, product.id) if product else None,
        refs={(RefKind(ref.kind), ref.position): (ref, media) for ref, media in rows},
    )


def _product_jobs(state: State) -> Any:
    """La fiche d'un produit se génère une fois pour toutes ses vidéos : une génération lancée
    depuis un autre projet compte aussi."""
    if state.product is None:
        return Job.project_id == state.project.id
    return and_(
        Job.workspace_id == state.project.workspace_id,
        Job.kind == PRODUCT_JOB,
        Job.input["product_id"].astext == str(state.product.id),
        Job.status.in_(ACTIVE),
    )


async def _last_jobs(db: AsyncSession, state: State) -> list[Job]:
    """Dernière génération de chaque cible, pour les barres de progression et les échecs."""
    rows = await db.scalars(
        select(Job)
        .where(
            or_(
                and_(
                    Job.project_id == state.project.id,
                    Job.kind.in_([*SHEET_JOBS, PLACES_JOB, OUTFITS_JOB]),
                ),
                _product_jobs(state),
            )
        )
        .order_by(Job.created_at.desc())
        .limit(40)
    )
    last: dict[tuple[str, Any], Job] = {}
    for job in rows:
        last.setdefault((job.kind, job.input.get("position")), job)
    return list(last.values())


def _product_id(project: Project) -> str | None:
    return str(project.product_id) if project.product_id else None


def _places(state: State) -> tuple[list[sheets.Place], int | None]:
    """Lieux proposés pour le produit de cette vidéo, et celui de la fiche actuelle. Des lieux
    trouvés pour un autre produit (ou par l'ancienne version, une liste) ne sont plus montrés."""
    kept = state.row.data.get("places")
    if not isinstance(kept, dict) or kept.get("product_id") != _product_id(state.project):
        return [], None
    return [sheets.Place.model_validate(p) for p in kept["lieux"]], kept.get("chosen")


async def get_refs(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, project_id: uuid.UUID
) -> RefsStepOut:
    """GET /api/projects/{id}/refs : tout l'écran de l'étape Références."""
    state = await read(db, await project_of(db, ctx, project_id))
    shown = {
        (kind, n): media
        for kind in RefKind
        for n in state.positions(kind)
        if (media := state.sheet(kind, n)) is not None
    }
    photos = await products.photos_of(db, state.product.id) if state.product else []
    signed = await media_service.sign(storage, [*shown.values(), *photos])
    urls = {s.media.id: s.url for s in signed}

    def sheet(kind: RefKind, position: int = 0) -> RefSheet | None:
        media = shown.get((kind, position))
        if media is None:
            return None
        return RefSheet(
            media_id=media.id, url=urls.get(media.id), approved=state.approved(kind, position)
        )

    cards = await talents.summaries(db, storage, [c.talent.id for c in state.characters])
    product, size = state.product, known_size(state)
    sets = []
    places, chosen = _places(state)
    for number in state.positions(RefKind.SET):
        kept = state.refs.get((RefKind.SET, number))
        sets.append(
            SetRef(
                position=number,
                label=kept[0].label if kept else SET_LABEL,
                sheet=sheet(RefKind.SET, number),
                places=[PlaceOut(title=p.titre, description=p.lieu) for p in places],
                chosen=chosen,
            )
        )
    return RefsStepOut(
        blocks=[
            RefBlockOut(
                block=kind,
                label=BLOCK_LABEL[kind],
                required=bool(state.positions(kind)),
                approved=state.is_approved(kind),
                can_approve=state.not_ready(kind) is None,
            )
            for kind in BLOCK_ORDER
        ],
        characters=[
            CharacterRef(
                position=c.position,
                role_key=c.role.key,
                role_label=c.role.label,
                talent=cards[c.talent.id],
                outfit=worn_outfit(state, c),
                suggested_outfit=suggested_outfit(state, c),
                seed=c.talent.seed,
                sheet=sheet(RefKind.CHARACTER, c.position),
                is_custom=_is_custom(state, c),
            )
            for c in state.characters
        ],
        product=ProductRef(
            id=product.id,
            name=product.name,
            photos=[url for m in photos if (url := urls.get(m.id))],
            sheet=sheet(RefKind.PRODUCT),
        )
        if product
        else None,
        scale=ScaleRef(
            sheet=sheet(RefKind.SCALE),
            blocker=state.scale_blocker,
            outdated=state.scale_outdated,
            sentence=size["sentence"] if size else None,
        ),
        sets=sets,
        jobs=[
            RefJob(kind=job.kind, position=job.input.get("position"), job=JobOut.of(job))
            for job in await _last_jobs(db, state)
        ],
    )


def _is_custom(state: State, character: Character) -> bool:
    """Une fiche propre au projet (autre tenue) remplace celle du talent."""
    kept = state.refs.get((RefKind.CHARACTER, character.position))
    return kept is not None and (
        character.own_sheet is None or kept[1].id != character.own_sheet.id
    )


def worn_outfit(state: State, character: Character) -> str | None:
    """La tenue que montre la fiche : celle du talent, ou celle notée quand la fiche a été refaite
    pour ce projet."""
    if not _is_custom(state, character):
        return character.talent.style
    worn = (state.row.data.get("worn") or {}).get(str(character.position)) or {}
    sheet = state.sheet(RefKind.CHARACTER, character.position)
    same = sheet is not None and worn.get("media_id") == str(sheet.id)
    return worn["outfit"] if same else None


def chosen_place(state: State) -> sheets.Place | None:
    """Le lieu de la fiche de décor."""
    places, chosen = _places(state)
    return places[chosen] if chosen is not None and chosen < len(places) else None


def suggested_outfit(state: State, character: Character) -> str | None:
    """La tenue proposée, tant que le produit et le lieu n'ont pas changé."""
    kept = state.row.data.get("outfits") or {}
    if kept.get("for") != outfit_context(state):
        return None
    outfit: str | None = kept["roles"].get(character.role.key)
    return outfit


def outfit_context(state: State) -> list[str | None]:
    """Ce dont dépend une tenue : le produit et le lieu."""
    place, (_, chosen) = chosen_place(state), _places(state)
    # Le rang aussi : deux lieux proposés peuvent porter le même titre.
    return [_product_id(state.project), f"{chosen} {place.titre}" if place else None]


async def missing_for_refs(db: AsyncSession, project: Project) -> list[str]:
    """Ce qui manque pour valider les Références : chaque bloc concerné, approuvé."""
    state = await read(db, project)
    missing = [
        f"{BLOCK_LABEL[kind]} approuvé" + ("e" if kind is RefKind.SCALE else "")
        for kind in BLOCK_ORDER
        if state.positions(kind) and not state.is_approved(kind)
    ]
    running = await db.scalar(
        select(Job.id)
        .where(Job.project_id == project.id, Job.kind.in_(list(SHEET_JOBS)), Job.status.in_(ACTIVE))
        .limit(1)
    )
    # Une image qui arrive après la validation remplacerait une fiche approuvée.
    return [*missing, "Génération en cours terminée"] if running else missing


# ── Approbation ─────────────────────────────────────────────────────────────


async def _editable(db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID) -> State:
    """L'étape, ouverte et pas encore validée ; le projet est verrouillé."""
    project = await project_of(db, ctx, project_id, lock=True)
    ensure_editable(await steps_of(db, project), ProjectStep.REFS)
    return await read(db, project)


async def keep(
    db: AsyncSession,
    project_id: uuid.UUID,
    kind: RefKind,
    position: int,
    media_id: uuid.UUID,
    *,
    label: str,
    by: uuid.UUID | None,
    approved_at: datetime | None = None,
) -> MediaReference:
    """Range une fiche à sa place dans le projet ; elle remplace la précédente, dont l'image reste
    dans la médiathèque."""
    ref: MediaReference | None = await db.scalar(
        select(MediaReference).where(
            MediaReference.project_id == project_id,
            MediaReference.kind == kind,
            MediaReference.position == position,
        )
    )
    if ref is None:
        ref = MediaReference(project_id=project_id, kind=kind, position=position)
        db.add(ref)
    ref.media_id, ref.label = media_id, label[:LABEL_MAX]
    ref.created_by, ref.approved_at = by, approved_at
    await db.flush()
    return ref


async def _drop(db: AsyncSession, project_id: uuid.UUID, kind: RefKind, position: int = 0) -> None:
    """Le projet ne garde plus cette fiche ; la taille, faite avec elle, est à revoir."""
    await db.execute(
        delete(MediaReference).where(
            MediaReference.project_id == project_id,
            MediaReference.kind == kind,
            MediaReference.position == position,
        )
    )
    await unapprove(db, project_id, RefKind.SCALE)


async def approve(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    project_id: uuid.UUID,
    kind: RefKind,
    *,
    approved: bool,
) -> RefsStepOut:
    """POST (approuver) ou DELETE (retirer l'approbation) …/refs/{kind}/approve.

    À l'approbation, la fiche montrée est notée dans le projet : si elle est refaite depuis une
    autre vidéo du produit, ce projet garde celle qu'il a approuvée.
    """
    state = await _editable(db, ctx, project_id)
    now = datetime.now(UTC)
    if approved:
        if not state.positions(kind):
            raise AppError("refs_not_needed", "Ce projet n’a pas besoin de cette fiche.", 422)
        reason = state.not_ready(kind)
        if reason is not None:
            raise AppError("refs_incomplete", reason, 422)
        for number in state.positions(kind):
            media = state.sheet(kind, number)
            if media is None or state.approved(kind, number):
                continue
            existing = state.refs.get((kind, number))
            await keep(
                db,
                project_id,
                kind,
                number,
                media.id,
                label=existing[0].label if existing else _label(state, kind, number),
                by=existing[0].created_by if existing else ctx.user.id,
                approved_at=now,
            )
    elif kind is RefKind.PRODUCT:
        await _drop(db, project_id, kind)  # l'écran montre de nouveau la fiche du produit
    else:
        await unapprove(db, project_id, kind)
        if kind is RefKind.CHARACTER:
            await unapprove(db, project_id, RefKind.SCALE)
    state.project.updated_at = now
    await db.flush()
    return await get_refs(db, ctx, storage, project_id)


def _label(state: State, kind: RefKind, position: int) -> str:
    """Nom de la fiche, dans media_references."""
    if kind is RefKind.CHARACTER:
        return next(c.talent.name for c in state.characters if c.position == position)
    if kind is RefKind.SET:
        return SET_LABEL
    if kind is RefKind.SCALE:
        return state.size or ""
    return state.product.name if state.product else ""


async def reset_character(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    project_id: uuid.UUID,
    role_key: str,
) -> RefsStepOut:
    """DELETE …/refs/character/{rôle} : reprend la fiche d'origine du talent."""
    state = await _editable(db, ctx, project_id)
    await _drop(db, project_id, RefKind.CHARACTER, _character(state, role_key).position)
    await db.flush()
    return await get_refs(db, ctx, storage, project_id)


# ── Générations ─────────────────────────────────────────────────────────────


async def _start(
    db: AsyncSession,
    ctx: WorkspaceContext,
    state: State,
    kind: str,
    *,
    title: str,
    model: AiModel,
    free: bool = False,
    position: int | None = None,
    **extra: Any,
) -> JobOut:
    """Réserve le prix du modèle (402 si le solde ne suffit pas), débité seulement si la fiche est
    produite. Refusé si la même fiche est déjà en cours."""
    same = and_(
        Job.project_id == state.project.id,
        Job.kind == kind,
        Job.input["position"].astext.is_not_distinct_from(
            None if position is None else str(position)
        ),
    )
    if kind == PRODUCT_JOB:
        same = _product_jobs(state)
    running = await db.scalar(select(Job.id).where(same, Job.status.in_(ACTIVE)).limit(1))
    if running:
        raise AppError("generation_running", "Cette génération est déjà en cours.", 409)
    if not free:
        workflow.remember_model(state.row, model)
    return await jobs.create_job(
        db,
        kind=kind,
        input={
            "project_id": str(state.project.id),
            "position": position,
            "user_id": str(ctx.user.id),
            "title": title,
            **extra,
        },
        workspace_id=state.project.workspace_id,
        project_id=state.project.id,
        model_id=model.id,
        credits_estimated=0 if free else credits.cost_of(model),
    )


def _character(state: State, role_key: str) -> Character:
    for character in state.characters:
        if character.role.key == role_key:
            return character
    raise AppError("role_unknown", "Aucun personnage ne joue ce rôle.", 404)


async def start_character(
    db: AsyncSession,
    ctx: WorkspaceContext,
    project_id: uuid.UUID,
    role_key: str,
    *,
    outfit: str | None,
    model_id: uuid.UUID | None,
) -> JobOut:
    """« Changer la tenue », ou créer la fiche d'un talent qui n'en a pas : pour ce projet
    seulement."""
    state = await _editable(db, ctx, project_id)
    character = _character(state, role_key)
    return await _start(
        db,
        ctx,
        state,
        CHARACTER_JOB,
        title=f"Fiche de {character.talent.name}",
        model=await catalog.pick_model(db, ModelKind.IMAGE_EDIT, model_id),
        position=character.position,
        talent_id=str(character.talent.id),
        outfit=outfit,
    )


async def start_product(
    db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID, *, model_id: uuid.UUID | None
) -> JobOut:
    """La fiche du produit, à partir de sa vraie photo."""
    state = await _editable(db, ctx, project_id)
    if state.product is None:
        raise AppError("product_missing", "Choisissez d’abord un produit.", 422)
    # Deux projets du même produit : une seule génération à la fois.
    await db.scalar(select(Product.id).where(Product.id == state.product.id).with_for_update())
    if not await products.photos_of(db, state.product.id):
        raise AppError("photo_missing", "Ajoutez d’abord une photo du produit.", 422)
    return await _start(
        db,
        ctx,
        state,
        PRODUCT_JOB,
        title=f"Fiche produit — {state.product.name}",
        model=await catalog.pick_model(db, ModelKind.IMAGE_EDIT, model_id),
        product_id=str(state.product.id),
    )


async def start_scale(
    db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID, *, model_id: uuid.UUID | None
) -> JobOut:
    """La fiche de taille : le personnage du premier rôle, qui tient le produit."""
    state = await _editable(db, ctx, project_id)
    if not state.positions(RefKind.SCALE):
        raise AppError("refs_not_needed", "Ce projet n’a pas besoin de cette fiche.", 422)
    if state.scale_blocker is not None:
        raise AppError("scale_locked", state.scale_blocker, 422)
    return await _start(
        db,
        ctx,
        state,
        SCALE_JOB,
        title="Fiche de taille",
        model=await catalog.pick_model(db, ModelKind.IMAGE_EDIT, model_id),
        product_id=str(state.product.id) if state.product else None,
    )


async def start_places(db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID) -> JobOut:
    """« Proposer des lieux » : trois, d'après le produit et le script. Gratuit."""
    state = await _editable(db, ctx, project_id)
    if not state.positions(RefKind.SET):
        raise AppError("refs_not_needed", "Ce projet n’a pas de décor à choisir.", 422)
    return await _start(
        db,
        ctx,
        state,
        PLACES_JOB,
        title="Lieux proposés",
        model=await catalog.cheapest_llm(db),
        free=True,
    )


async def start_outfits(db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID) -> JobOut:
    """« Proposer une tenue » : adaptée au décor, au produit et au script. Gratuit."""
    state = await _editable(db, ctx, project_id)
    if not state.characters:
        raise AppError("refs_not_needed", "Ce projet n’a pas de personnage à habiller.", 422)
    return await _start(
        db,
        ctx,
        state,
        OUTFITS_JOB,
        title="Tenue proposée",
        model=await catalog.cheapest_llm(db),
        free=True,
    )


async def start_set(
    db: AsyncSession,
    ctx: WorkspaceContext,
    project_id: uuid.UUID,
    position: int,
    *,
    place: int,
    model_id: uuid.UUID | None,
) -> JobOut:
    """La fiche du décor, sous six angles, dans le lieu choisi parmi ceux proposés."""
    state = await _editable(db, ctx, project_id)
    if position not in state.positions(RefKind.SET):
        raise AppError("set_not_found", "Cette vidéo n’a pas ce décor.", 404)
    places, _ = _places(state)
    if not 0 <= place < len(places):
        raise AppError("place_missing", "Choisissez d’abord un des lieux proposés.", 422)
    job = await _start(
        db,
        ctx,
        state,
        SET_JOB,
        title=f"Décor « {places[place].titre} »",
        model=await catalog.pick_model(db, ModelKind.IMAGE, model_id),
        position=position,
        place=places[place].model_dump(),
        product_id=_product_id(state.project),
    )
    state.row.data = {
        **state.row.data,
        "places": {**state.row.data["places"], "chosen": place},
    }
    return job


# ── Appelé par les jobs ─────────────────────────────────────────────────────


async def _lock(db: AsyncSession, project_id: uuid.UUID) -> Project | None:
    project: Project | None = await db.scalar(
        select(Project)
        .where(Project.id == project_id, Project.deleted_at.is_(None))
        .with_for_update()
    )
    return project


async def save_step_data(
    db: AsyncSession, project_id: uuid.UUID, key: str, value: dict[str, Any] | Sequence[Any]
) -> None:
    """Note un résultat dans les données de l'étape, sans toucher au reste."""
    row = await db.scalar(
        select(ProjectStepRow)
        .where(ProjectStepRow.project_id == project_id, ProjectStepRow.step == ProjectStep.REFS)
        .with_for_update()
    )
    if row is not None:
        row.data = {**row.data, key: value}


async def save_sheet(db: AsyncSession, kind: str, data: dict[str, Any], media: Media) -> uuid.UUID:
    """Range la fiche produite, à approuver. Si le personnage ou le produit a changé pendant la
    génération, l'image reste seulement dans la médiathèque."""
    project_id = uuid.UUID(data["project_id"])
    ref_kind, position = SHEET_JOBS[kind], data.get("position") or 0
    by = uuid.UUID(data["user_id"])
    if ref_kind is RefKind.PRODUCT:
        await products.keep_sheet(db, uuid.UUID(data["product_id"]), media)
    project = await _lock(db, project_id)
    if project is None:
        return media.id
    state = await read(db, project)
    if ref_kind is RefKind.PRODUCT:
        if project.product_id == uuid.UUID(data["product_id"]):
            await _drop(db, project_id, ref_kind)
        return media.id
    if ref_kind is RefKind.CHARACTER:
        plays = {c.position: str(c.talent.id) for c in state.characters}
        if plays.get(position) != data["talent_id"]:
            return media.id
        await unapprove(db, project_id, RefKind.SCALE)
        # La tenue de la fiche, à répéter mot pour mot dans le prompt des vidéos.
        outfit = data.get("outfit") or next(
            c.talent.style for c in state.characters if c.position == position
        )
        worn = {**(state.row.data.get("worn") or {})}
        worn[str(position)] = {"media_id": str(media.id), "outfit": outfit}
        state.row.data = {**state.row.data, "worn": worn}
    label = _label(state, ref_kind, position)
    if ref_kind in (RefKind.SCALE, RefKind.SET) and _product_id(project) != data["product_id"]:
        return media.id
    if ref_kind is RefKind.SCALE:
        label = state.row.data["size"]["label"]  # celle qui a servi au dessin
    if ref_kind is RefKind.SET:
        label = data["place"]["titre"]
    ref = await keep(db, project_id, ref_kind, position, media.id, label=label, by=by)
    return ref.id


def known_size(state: State) -> dict[str, Any] | None:
    """La taille déjà écrite pour ce projet, si le produit et ses mesures n'ont pas changé."""
    size: dict[str, Any] = state.row.data.get("size") or {}
    if state.product is None or state.size is None:
        return None
    same = size.get("product_id") == str(state.product.id) and size.get("label") == state.size
    return size if same else None
