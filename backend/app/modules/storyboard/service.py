"""Étape Storyboard : les plans du projet, leur modèle vidéo, leur prix et leur approbation.

Le script reste la source du texte. Les textes des plans d'une réplique, dans l'ordre, sont le
texte de cette réplique :

- modifier, déplacer ou supprimer un plan réécrit sa réplique (_write_lines) ;
- modifier une réplique demande de rouvrir l'étape Script ; à sa validation, le texte des plans
  suit (_follow_script).

Une réplique = une vidéo. L'IA les prépare quand l'étape juste avant le storyboard est validée :
elle connaît alors le décor, le produit et la tenue des personnages (step_validated).

Toute modification d'un plan retire son approbation. Le prix ne se stocke pas : il vient du modèle,
de la durée et de la qualité du projet.
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.accounts.context import WorkspaceContext, scoped
from app.modules.ai_gateway.service import spec_of
from app.modules.casting import references
from app.modules.casting.rules import VOICEOVER, RefKind
from app.modules.casting.service import (
    ensure_editable,
    profile_of,
    project_of,
    steps_of,
    voice_rows,
)
from app.modules.catalog import service as catalog
from app.modules.catalog.models import AiModel, Studio
from app.modules.catalog.profile import Profile, Role
from app.modules.catalog.rules import (
    ModelKind,
    PricingUnit,
    ProjectStep,
    ScriptKind,
    VideoQuality,
    nearest,
)
from app.modules.creative.models import Script, ScriptBeat
from app.modules.creative.rules import TEXT_MAX, VOICE_PARTIES, ScriptPart, part_of
from app.modules.credits import service as credits
from app.modules.credits.rules import price
from app.modules.jobs import service as jobs
from app.modules.jobs.models import Job
from app.modules.jobs.rules import ACTIVE
from app.modules.jobs.schemas import JobOut
from app.modules.media import service as media_service
from app.modules.media.storage import StorageBackend
from app.modules.products.models import Product
from app.modules.projects import workflow
from app.modules.projects.models import Project, ProjectStepRow
from app.modules.projects.rules import StepStatus
from app.modules.storyboard import breakdown, timeline, video_prompt
from app.modules.storyboard.breakdown import Line, Plan
from app.modules.storyboard.models import Shot
from app.modules.storyboard.rules import (
    ANGLE_LABEL,
    ASSEMBLY_CREDITS,
    BREAKDOWN,
    DEFAULT_CAMERA,
    MAX_SHOTS,
    SHORT_SHOT_S,
    CameraAngle,
    fits,
    fitting,
    lasting_s,
    needed_s,
)
from app.modules.storyboard.schemas import (
    BreakdownOut,
    EstimateOut,
    RoleOut,
    SheetOut,
    ShotModel,
    ShotOut,
    ShotUpdate,
    StoryboardOut,
)
from app.modules.talents.rules import GENDER_LABEL, Gender
from app.modules.voices import service as voices_service
from app.modules.voices.schemas import VoiceOut

# ── Lecture ─────────────────────────────────────────────────────────────────


@dataclass(slots=True)
class Board:
    """Tout ce que l'étape sait d'un projet, lu une fois par demande."""

    project: Project
    studio: Studio
    profile: Profile
    steps: list[ProjectStepRow]
    script: Script | None
    beats: list[ScriptBeat]
    shots: list[Shot]
    models: dict[uuid.UUID, AiModel]

    @property
    def quality(self) -> VideoQuality:
        return VideoQuality(self.project.video_quality)

    def beat(self, shot: Shot) -> ScriptBeat:
        return next(b for b in self.beats if b.id == shot.beat_id)

    def speaker(self, shot: Shot) -> str | None:
        """Rôle qui dit ce plan ; None : voix off. Dans un monologue, le personnage visible parle
        toujours lui-même : muet pendant que sa propre voix dit le texte, il paraîtrait en panne."""
        role = self.beat(shot).speaker_role
        if role is None and self.profile.script_kind is ScriptKind.MONOLOGUE:
            return next((r.key for r in self.profile.roles if r.key in shot.characters), None)
        return role

    def part(self, beat: ScriptBeat) -> ScriptPart:
        return part_of(beat.beat_key, self.beats.index(beat), len(self.beats))

    def own(self, beat_id: uuid.UUID) -> list[Shot]:
        """Plans de cette réplique, dans l'ordre."""
        return [s for s in self.shots if s.beat_id == beat_id]

    def available(self, shot: Shot) -> bool:
        model = self.models[shot.model_id]
        return model.is_active and model.quality == self.quality

    @property
    def lines(self) -> list[Line]:
        return [Line(b.id, self.part(b), b.speaker_role, b.text, b.direction) for b in self.beats]


async def read(db: AsyncSession, project: Project) -> Board:
    studio, profile = await profile_of(db, project)
    script = await db.scalar(
        select(Script).where(Script.project_id == project.id, Script.is_selected)
    )
    beats: list[ScriptBeat] = []
    shots: list[Shot] = []
    if script is not None:
        beats = list(
            await db.scalars(
                select(ScriptBeat)
                .where(ScriptBeat.script_id == script.id)
                .order_by(ScriptBeat.position)
            )
        )
        # Les plans d'une autre version du script ne comptent pas.
        shots = list(
            await db.scalars(
                select(Shot)
                .where(Shot.project_id == project.id, Shot.beat_id.in_([b.id for b in beats]))
                .order_by(Shot.position)
            )
        )
    models = await db.scalars(select(AiModel).where(AiModel.id.in_({s.model_id for s in shots})))
    return Board(
        project=project,
        studio=studio,
        profile=profile,
        steps=await steps_of(db, project),
        script=script,
        beats=beats,
        shots=shots,
        models={m.id: m for m in models},
    )


async def _last_job(db: AsyncSession, project_id: uuid.UUID) -> Job | None:
    found: Job | None = await db.scalar(
        select(Job)
        .where(Job.project_id == project_id, Job.kind == BREAKDOWN)
        .order_by(Job.created_at.desc())
        .limit(1)
    )
    return found


async def _editable(db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID) -> Board:
    """Les plans d'un projet, modifiables : étape ouverte, non validée, rien en préparation."""
    project = await project_of(db, ctx, project_id, lock=True)
    board = await read(db, project)
    ensure_editable(board.steps, ProjectStep.BOARD)
    job = await _last_job(db, project.id)
    if job is not None and job.status in ACTIVE:
        raise AppError("breakdown_running", "La préparation des plans est en cours.", 409)
    return board


async def _of_shot(
    db: AsyncSession, ctx: WorkspaceContext, shot_id: uuid.UUID
) -> tuple[Board, Shot]:
    """Un plan de l'espace actif, et tout son storyboard."""
    project_id = await db.scalar(
        scoped(
            select(Project.id)
            .join(Shot, Shot.project_id == Project.id)
            .where(Shot.id == shot_id, Project.deleted_at.is_(None)),
            ctx,
        )
    )
    if project_id is not None:
        board = await _editable(db, ctx, project_id)
        shot = next((s for s in board.shots if s.id == shot_id), None)
        if shot is not None:
            return board, shot
    raise AppError("shot_not_found", "Ce plan n’existe plus.", 404)


# ── Réponses ────────────────────────────────────────────────────────────────


def _role_labels(board: Board) -> dict[str, str]:
    return {r.key: r.label for r in board.profile.roles}


def _auto_prompt(shot: Shot, labels: dict[str, str]) -> str:
    """Ce qu'on voit, écrit d'après les champs du plan quand personne ne l'a écrit."""
    who = " et ".join(labels[key] for key in shot.characters if key in labels)
    seen = [who, "le produit" if shot.shows_product else ""]
    subject = " avec ".join(s for s in seen if s) or "le décor, sans personne"
    angle = ANGLE_LABEL[CameraAngle(shot.angle)].lower()
    action = f"{shot.title} : {subject}. {shot.camera}, {angle}."
    return timeline.write([timeline.Moment(0, shot.duration_s, action)])


def credits_of(board: Board, shot: Shot) -> int:
    """Prix de la vidéo seule."""
    return price(board.models[shot.model_id].credit_cost, PricingUnit.PER_SECOND, shot.duration_s)


def too_long(model: AiModel, shot: Shot) -> bool:
    """Ce plan dure plus que ce que le modèle fait en une seule vidéo."""
    return not fits(model.durations_s, shot.duration_s)


def names_of(model: AiModel) -> video_prompt.Names:
    """Comment ce modèle veut qu'on désigne les fiches et la voix dans son prompt."""
    spec = spec_of(model.provider_ref)
    return video_prompt.Names(spec.image_name, spec.voice.name)


@dataclass(frozen=True, slots=True)
class Context:
    """Ce que les étapes précédentes donnent aux vidéos."""

    scene: video_prompt.Scene
    # {rôle: voix choisie au Casting}
    voices: dict[str, VoiceOut]
    # {rôle: nom, genre et âge du talent}, tels que l'IA qui prépare les plans les reçoit.
    people: dict[str, dict[str, Any]]
    sheets: list[SheetOut]
    setting: str | None
    # Lieu choisi, tel que l'IA qui prépare les plans le reçoit.
    place: dict[str, str]
    # Dernière approbation d'une fiche dont dépendent les déroulés.
    approved_at: datetime | None


def voice_of(board: Board, context: Context, shot: Shot) -> VoiceOut | None:
    """La voix qui dit ce plan. Une voix off sans voix à elle est dite par le personnage, s'il est
    seul."""
    speaker = board.speaker(shot)
    keys = [speaker] if speaker else [VOICEOVER]
    if speaker is None and len(board.profile.roles) == 1:
        keys.append(board.profile.roles[0].key)
    return next((context.voices[k] for k in keys if k in context.voices), None)


def video_of(board: Board, context: Context, shot: Shot) -> video_prompt.Video:
    beat = board.beat(shot)
    voice = voice_of(board, context, shot)
    angle = ANGLE_LABEL[CameraAngle(shot.angle)].lower()
    return video_prompt.Video(
        name=board.part(beat),
        text=shot.text,
        script=shot.prompt or _auto_prompt(shot, {p.role: p.label for p in context.scene.people}),
        duration_s=shot.duration_s,
        camera=f"{shot.camera}, {angle}",
        characters=shot.characters,
        shows_product=shot.shows_product,
        speaker=board.speaker(shot),
        voice=voice.name if voice and shot.text else None,
    )


def _shot_out(board: Board, context: Context, shot: Shot) -> ShotOut:
    at = board.shots.index(shot)
    video = video_of(board, context, shot)
    previous = video_of(board, context, board.shots[at - 1]) if at else None
    beat = board.beat(shot)
    role = board.speaker(shot)
    model = board.models[shot.model_id]
    return ShotOut(
        id=shot.id,
        position=shot.position,
        title=shot.title,
        part=board.part(beat),
        speaker=(_role_labels(board) | VOICE_PARTIES).get(role, role) if role else None,
        text=shot.text,
        duration_s=shot.duration_s,
        needed_s=needed_s(shot.text),
        camera=shot.camera,
        angle=CameraAngle(shot.angle),
        characters=shot.characters,
        shows_product=shot.shows_product,
        prompt=video.script,
        is_custom_prompt=shot.prompt is not None,
        full_prompt=video_prompt.full(
            # Le style du Studio est interne : l'écran n'en montre que le nom.
            replace(context.scene, style=f"celui de {board.studio.name}"),
            video,
            number=at + 1,
            count=len(board.shots),
            previous=previous,
            names=names_of(model),
        ),
        voice=video.voice,
        too_long=too_long(model, shot),
        model=ShotModel(id=model.id, name=model.name, is_available=board.available(shot)),
        credits=credits_of(board, shot),
        approved=shot.approved_at is not None,
    )


def unit_cost(model: AiModel | None, *, chars: int = 0, seconds: int = 0) -> int:
    """Prix d'une demande, selon l'unité du modèle ; 0 sans modèle."""
    if model is None:
        return 0
    unit = PricingUnit(model.pricing_unit)
    quantity = {PricingUnit.PER_1000_CHARS: chars, PricingUnit.PER_SECOND: seconds}.get(unit, 1)
    return price(model.credit_cost, unit, quantity)


async def _estimate(db: AsyncSession, board: Board) -> EstimateOut:
    """Vidéo et voix : chaque plan est arrondi puis débité à part. Lèvres : les plans où celui qui
    parle est à l'image. Montage : forfait."""
    if not board.shots:
        return EstimateOut(video=0, voice=0, lipsync=0, assembly=0, total=0)
    lips = await catalog.optional_model(db, ModelKind.LIPSYNC)
    voice = await catalog.optional_model(db, ModelKind.TTS)
    video = sum(credits_of(board, s) for s in board.shots)
    lipsync = sum(
        unit_cost(lips, chars=len(s.text), seconds=s.duration_s)
        for s in board.shots
        if s.text and board.speaker(s) in s.characters
    )
    spoken = sum(unit_cost(voice, chars=len(s.text)) for s in board.shots if s.text)
    return EstimateOut(
        video=video,
        voice=spoken,
        lipsync=lipsync,
        assembly=ASSEMBLY_CREDITS,
        total=video + spoken + lipsync + ASSEMBLY_CREDITS,
    )


async def context_of(db: AsyncSession, storage: StorageBackend | None, board: Board) -> Context:
    """Lit les Références et les voix. Les fiches gardées sont dans l'ordre où elles seront jointes
    aux vidéos : personnage, produit, taille, décor. Certains Studios n'ont pas l'étape Références.
    Sans `storage`, les images ne sont pas signées (job)."""
    voices = {row.role_key: row.voice_id for row in await voice_rows(db, board.project.id)}
    heard = await voices_service.by_ids(db, list(voices.values()))
    state, kept = None, []
    if any(s.step == ProjectStep.REFS for s in board.steps):
        state = await references.read(db, board.project)
        kept = [
            (kind, position, ref, media)
            for kind in RefKind
            for (found, position), (ref, media) in sorted(state.refs.items(), key=lambda e: e[0][1])
            if found is kind and ref.approved_at is not None
        ]
    sheets = []
    roles = board.profile.roles
    if storage is not None:
        signed = await media_service.sign(storage, [media for *_, media in kept])
        sheets = [
            SheetOut(
                kind=kind,
                label=ref.label,
                role=roles[position].key
                if kind is RefKind.CHARACTER and position < len(roles)
                else None,
                url=image.url,
                thumbnail_url=image.thumbnail_url,
            )
            for (kind, position, ref, _), image in zip(kept, signed, strict=True)
        ]
    product = await db.get(Product, board.project.product_id) if board.project.product_id else None
    place = references.chosen_place(state) if state else None
    size = references.known_size(state) if state else None
    setting = next((ref.label for kind, _, ref, _ in kept if kind is RefKind.SET), None)
    cast = state.characters if state else []
    worn = {c.role.key: references.worn_outfit(state, c) for c in cast} if state else {}
    people = {
        c.role.key: {
            "nom": c.talent.name,
            "genre": GENDER_LABEL[Gender(c.talent.gender)],
            "age": c.talent.age,
        }
        for c in cast
    }
    return Context(
        scene=video_prompt.Scene(
            ratio=board.project.ratio,
            style=video_prompt.studio_look(board.studio.video_prompt),
            references=[
                video_prompt.Reference(
                    kind,
                    ref.label,
                    media.id,
                    roles[position].key
                    if kind is RefKind.CHARACTER and position < len(roles)
                    else None,
                )
                for kind, position, ref, media in kept
            ],
            people=[
                _person(r, people.get(r.key), worn.get(r.key), alone=len(roles) == 1) for r in roles
            ],
            place=f"{place.titre} : {place.lieu}" if place else setting,
            light=place.lumiere if place else None,
            zone=place.zone_action if place else None,
            product=product.name if product is not None and product.deleted_at is None else None,
            size=size["sentence"] if size else None,
            gesture=size["gesture"] if size else None,
        ),
        voices={role: heard[voice] for role, voice in voices.items() if voice in heard},
        people=people,
        sheets=sheets,
        setting=setting,
        place=place.model_dump(
            include={"titre", "lieu", "zone_action", "deuxieme_zone", "lumiere", "objets_locaux"}
        )
        if place
        else {"lieu": setting}
        if setting
        else {},
        approved_at=max(
            (
                ref.approved_at
                for kind, _, ref, _ in kept
                if kind is not RefKind.SCALE and ref.approved_at
            ),
            default=None,
        ),
    )


def _person(
    role: Role, talent: dict[str, Any] | None, outfit: str | None, *, alone: bool
) -> video_prompt.Person:
    """Seul à l'image, son rôle n'apprend rien et peut contredire son genre (« Créatrice »)."""
    if talent is None:
        return video_prompt.Person(role.key, role.label, None, outfit)
    label = talent["nom"] if alone else f"{talent['nom']} ({role.label})"
    who = f"{talent['genre']} de {talent['age']} ans"
    return video_prompt.Person(role.key, label, who, outfit)


async def _writer(db: AsyncSession, board: Board) -> AiModel:
    """Le modèle de texte qui écrit les déroulés : celui de l'étape Script, s'il existe encore."""
    row = workflow.find(board.steps, ProjectStep.SCRIPT)
    chosen = (row.data.get("models") or {}).get(ModelKind.LLM)
    if chosen:
        model = await db.get(AiModel, uuid.UUID(chosen))
        if model is not None and model.is_active and model.kind == ModelKind.LLM:
            return model
    return await catalog.pick_model(db, ModelKind.LLM)


def _outdated(board: Board, context: Context, job: Job | None) -> bool:
    """Le personnage, le produit ou le décor a changé depuis la préparation des plans."""
    return (
        bool(board.shots)
        and job is not None
        and context.approved_at is not None
        and context.approved_at > job.created_at
    )


def _to_prepare(board: Board, context: Context, job: Job | None) -> bool:
    """Un plan approuvé est un choix du client : on ne le remplace jamais sans qu'il le demande."""
    if not board.shots:
        return bool(board.beats)
    return _outdated(board, context, job) and all(s.approved_at is None for s in board.shots)


async def _view(
    db: AsyncSession, storage: StorageBackend, board: Board, notices: Sequence[str] = ()
) -> StoryboardOut:
    context = await context_of(db, storage, board)
    writer = await _writer(db, board)
    job = await _last_job(db, board.project.id)
    return StoryboardOut(
        shots=[_shot_out(board, context, s) for s in board.shots],
        duration_s=sum(s.duration_s for s in board.shots),
        approved=sum(s.approved_at is not None for s in board.shots),
        quality=board.quality,
        roles=[RoleOut(key=r.key, label=r.label) for r in board.profile.roles],
        has_product=board.project.product_id is not None,
        setting=context.setting,
        sheets=context.sheets,
        estimate=await _estimate(db, board),
        breakdown=BreakdownOut(
            needed=bool(board.beats) and not board.shots,
            on_validate=_to_prepare(board, context, job),
            videos=len(board.beats),
            outdated=_outdated(board, context, job),
            credits=credits.cost_of(writer),
            model=writer.name,
            job=JobOut.of(job) if job else None,
        ),
        notices=list(notices),
    )


async def get_board(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, project_id: uuid.UUID
) -> StoryboardOut:
    """GET /api/projects/{id}/shots."""
    return await _view(db, storage, await read(db, await project_of(db, ctx, project_id)))


async def estimate(db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID) -> EstimateOut:
    """GET /api/projects/{id}/estimate."""
    return await _estimate(db, await read(db, await project_of(db, ctx, project_id)))


# ── Écriture ────────────────────────────────────────────────────────────────


async def _save(db: AsyncSession, board: Board) -> None:
    now = datetime.now(UTC)
    board.project.updated_at = now
    if board.script is not None:
        board.script.updated_at = now
    await db.flush()


async def _place(db: AsyncSession, shots: Sequence[Shot]) -> None:
    """Numérote les plans dans cet ordre. En deux temps : une position ne sert qu'une fois."""
    if [s.position for s in shots] == list(range(len(shots))):
        return
    for index, shot in enumerate(shots):
        shot.position = 1000 + index
    db.add_all(shots)
    await db.flush()
    for index, shot in enumerate(shots):
        shot.position = index
    await db.flush()


def _write_lines(board: Board, beats: Iterable[ScriptBeat]) -> None:
    """Réécrit ces répliques d'après leurs plans, dans l'ordre."""
    for beat in beats:
        text = " ".join(s.text for s in board.own(beat.id) if s.text)
        if len(text) > TEXT_MAX:
            raise AppError("text_too_long", "Le texte de cette partie est trop long.", 422)
        if not text:
            raise AppError(
                "line_empty",
                f"Ce plan porte tout le texte de la partie {board.part(beat)} : "
                "le script en a besoin. Modifiez son texte au lieu de le retirer.",
                422,
            )
        beat.text = text


def _set_duration(board: Board, shot: Shot, wanted: int) -> str | None:
    """Durée la plus proche que le modèle accepte ; renvoie ce qu'il faut signaler. Un texte trop
    long pour être dit en une fois garde sa durée, et le plan ne peut pas être approuvé avec ce
    modèle (too_long). Le déroulé s'étire ou se resserre avec elle."""
    model = board.models[shot.model_id]
    cut = not fits(model.durations_s, min(wanted, needed_s(shot.text)))
    shot.duration_s = wanted if cut else nearest(model.durations_s, wanted)
    if shot.prompt:
        shot.prompt = timeline.rescale(shot.prompt, shot.duration_s)
    if shot.duration_s == wanted:
        return None
    return f"{model.name} ne fait pas de plan de {wanted} s : durée réglée sur {shot.duration_s} s."


async def check_model(db: AsyncSession, board: Board, model_id: uuid.UUID) -> AiModel:
    """Un modèle vidéo actif, dans la qualité du projet (422 sinon)."""
    model = await catalog.pick_model(db, ModelKind.VIDEO_REF, model_id)
    if model.quality != board.quality:
        raise AppError(
            "model_quality",
            f"Ce modèle n’est pas en {board.quality}, la qualité de votre vidéo.",
            422,
        )
    board.models[model.id] = model
    return model


async def update_shot(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    shot_id: uuid.UUID,
    changes: ShotUpdate,
) -> StoryboardOut:
    """PATCH /api/shots/{id}. Un changement réel retire l'approbation du plan."""
    board, shot = await _of_shot(db, ctx, shot_id)
    sent = changes.model_fields_set
    before = _values(shot)
    notices: list[str] = []
    for field in ("title", "camera", "angle", "shows_product"):
        value = getattr(changes, field)
        if field in sent and value is not None:
            setattr(shot, field, value)
    if "prompt" in sent:
        # Ses secondes couvrent toujours toute la vidéo.
        shot.prompt = timeline.rescale(changes.prompt or "", shot.duration_s) or None
    if changes.characters is not None:
        known = _role_labels(board)
        unknown = [key for key in changes.characters if key not in known]
        if unknown:
            raise AppError("unknown_role", f"« {unknown[0]} » n’est pas un rôle de ce Studio.", 422)
        shot.characters = [key for key in known if key in changes.characters]
    if changes.text is not None and changes.text != shot.text:
        shot.text = " ".join(changes.text.split())
        _write_lines(board, [board.beat(shot)])
    if changes.model_id is not None:
        shot.model_id = (await check_model(db, board, changes.model_id)).id
    if changes.model_id is not None or changes.duration_s is not None:
        notice = _set_duration(board, shot, changes.duration_s or shot.duration_s)
        notices += [notice] if notice else []
    if _values(shot) != before:
        shot.approved_at = None
        await _save(db, board)
    return await _view(db, storage, board, notices)


async def lengthen(db: AsyncSession, shot: Shot, seconds: int) -> None:
    """Étape Génération : le client accepte un plan plus long, le temps que sa voix soit dite. Le
    plan reste approuvé, son déroulé s'étire."""
    shot.duration_s = seconds
    if shot.prompt:
        shot.prompt = timeline.rescale(shot.prompt, seconds)
    await db.flush()


def _values(shot: Shot) -> tuple[object, ...]:
    return (
        *(shot.title, shot.text, shot.duration_s, shot.camera, shot.angle),
        *(tuple(shot.characters), shot.shows_product, shot.prompt, shot.model_id),
    )


async def insert_shot(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    project_id: uuid.UUID,
    after_position: int,
) -> StoryboardOut:
    """Un plan vide juste après celui-ci : même réplique, mêmes personnages, même modèle."""
    board = await _editable(db, ctx, project_id)
    previous = next((s for s in board.shots if s.position == after_position), None)
    if previous is None:
        raise AppError("shot_not_found", "Ce plan n’existe plus.", 404)
    if len(board.shots) >= MAX_SHOTS:
        raise AppError("too_many_shots", f"{MAX_SHOTS} plans au plus par vidéo.", 422)
    shot = Shot(
        project_id=board.project.id,
        beat_id=previous.beat_id,
        model_id=previous.model_id,
        title="Nouveau plan",
        text="",
        duration_s=nearest(board.models[previous.model_id].durations_s, SHORT_SHOT_S),
        camera=DEFAULT_CAMERA,
        angle=CameraAngle.EYE_LEVEL,
        characters=list(previous.characters),
        shows_product=previous.shows_product,
    )
    board.shots.insert(board.shots.index(previous) + 1, shot)
    await _place(db, board.shots)
    await _save(db, board)
    return await _view(db, storage, board)


async def delete_shot(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, shot_id: uuid.UUID
) -> StoryboardOut:
    """Retire le plan, et son texte du script. Le dernier plan du Hook, du CTA ou du Body ne se
    supprime pas : le script perdrait une de ses 3 parties."""
    board, shot = await _of_shot(db, ctx, shot_id)
    beat = board.beat(shot)
    board.shots.remove(shot)
    if board.own(beat.id):
        _write_lines(board, [beat])
        await db.delete(shot)
    elif sum(board.part(b) == board.part(beat) for b in board.beats) > 1:
        # Dialogue : la réplique entière disparaît, avec son plan (CASCADE).
        await db.delete(shot)
        await db.flush()
        board.beats.remove(beat)
        await db.delete(beat)
    else:
        _write_lines(board, [beat])  # refuse, avec l'explication
    await db.flush()
    await _place(db, board.shots)
    await _save(db, board)
    return await _view(db, storage, board)


async def reorder(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    project_id: uuid.UUID,
    ids: Sequence[uuid.UUID],
) -> StoryboardOut:
    """Nouvel ordre des plans. Chaque plan garde sa réplique ; quand deux plans d'une même réplique
    changent d'ordre, son texte suit. Les approbations restent : le contenu n'a pas changé."""
    board = await _editable(db, ctx, project_id)
    current = {s.id: s for s in board.shots}
    if len(ids) != len(current) or set(ids) != set(current):
        raise AppError("shots_changed", "Les plans ont changé : rechargez le storyboard.", 409)
    board.shots = [current[i] for i in ids]
    _write_lines(board, board.beats)
    await _place(db, board.shots)
    await _save(db, board)
    return await _view(db, storage, board)


async def set_model(
    db: AsyncSession,
    ctx: WorkspaceContext,
    storage: StorageBackend,
    project_id: uuid.UUID,
    model_id: uuid.UUID,
) -> StoryboardOut:
    """Le même modèle pour tous les plans ; l'étape le retient pour les plans à venir."""
    board = await _editable(db, ctx, project_id)
    model = await check_model(db, board, model_id)
    adjusted = 0
    for shot in board.shots:
        before = _values(shot)
        shot.model_id = model.id
        adjusted += _set_duration(board, shot, shot.duration_s) is not None
        if _values(shot) != before:
            shot.approved_at = None
    workflow.remember_model(workflow.find(board.steps, ProjectStep.BOARD), model)
    await _save(db, board)
    notices = [_adjusted(adjusted, model.name)] if adjusted else []
    return await _view(db, storage, board, notices)


def _adjusted(count: int, model: str) -> str:
    plans = "1 plan" if count == 1 else f"{count} plans"
    return f"{model} : durée ajustée sur {plans}, à la plus proche qu’il accepte."


async def approve(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, shot_id: uuid.UUID
) -> StoryboardOut:
    board, shot = await _of_shot(db, ctx, shot_id)
    _approve(board, [shot])
    await _save(db, board)
    return await _view(db, storage, board)


async def approve_all(
    db: AsyncSession, ctx: WorkspaceContext, storage: StorageBackend, project_id: uuid.UUID
) -> StoryboardOut:
    board = await _editable(db, ctx, project_id)
    _approve(board, board.shots)
    await _save(db, board)
    return await _view(db, storage, board)


def _approve(board: Board, shots: Sequence[Shot]) -> None:
    if any(not board.available(s) for s in shots):
        raise AppError(
            "model_unavailable",
            "Le modèle vidéo d’un plan n’est plus proposé : choisissez-en un autre.",
            422,
        )
    for shot in shots:
        model = board.models[shot.model_id]
        if too_long(model, shot):
            raise AppError("shot_too_long", long_message(model, shot), 422)
    now = datetime.now(UTC)
    for shot in shots:
        shot.approved_at = shot.approved_at or now


def long_message(model: AiModel, shot: Shot) -> str:
    return (
        f"« {shot.title} » dure {shot.duration_s} s, et {model.name} s’arrête à "
        f"{max(model.durations_s or [0])} s. Choisissez un modèle plus long pour ce plan, ou "
        "coupez son texte en deux plans."
    )


async def missing_for_step(db: AsyncSession, project: Project) -> list[str]:
    """Ce qui manque pour valider l'étape : des plans, tous approuvés, avec un modèle proposé."""
    board = await read(db, project)
    if not board.shots:
        return ["La préparation des plans"]
    missing = []
    if any(not board.available(s) for s in board.shots):
        missing.append("Un modèle vidéo disponible pour chaque plan")
    if any(too_long(board.models[s.model_id], s) for s in board.shots):
        missing.append("Des plans que leur modèle peut faire en une fois")
    if any(s.approved_at is None for s in board.shots):
        missing.append("Tous les plans approuvés")
    return missing


# ── Qualité de la vidéo ─────────────────────────────────────────────────────


def _model_for(offered: Sequence[AiModel], seconds: int) -> AiModel:
    """Le modèle proposé d'office, parmi ceux qui font cette durée en une seule vidéo."""
    able = [m for m in offered if fits(m.durations_s, seconds)]
    return catalog.default_video_model(able or offered)


async def quality_changed(db: AsyncSession, project: Project) -> list[str]:
    """La qualité du projet vient de changer : chaque plan prend le même modèle dans la nouvelle,
    sinon « Recommandé », sinon le moins cher. Renvoie ce qu'il faut signaler.

    Un plan qui garde son modèle et sa durée garde son approbation. Si un autre la perd alors que
    le storyboard était validé, l'étape se rouvre.
    """
    board = await read(db, project)
    if not board.shots:
        return []
    offered = await catalog.video_models(db, board.quality)
    replaced: dict[tuple[str, str], int] = {}
    adjusted: dict[str, int] = {}
    for shot in board.shots:
        old = board.models[shot.model_id]
        same = next((m for m in offered if (m.name, m.provider) == (old.name, old.provider)), None)
        new = same or _model_for(offered, shot.duration_s)
        board.models[new.id] = new
        shot.model_id = new.id
        moved = _set_duration(board, shot, shot.duration_s) is not None
        if same is None:
            replaced[old.name, new.name] = replaced.get((old.name, new.name), 0) + 1
        if moved:
            adjusted[new.name] = adjusted.get(new.name, 0) + 1
        if same is None or moved:
            shot.approved_at = None
    if any(s.approved_at is None for s in board.shots):
        workflow.reopen(project, board.steps, ProjectStep.BOARD)
    await _save(db, board)
    return [
        f"{old} n’existe pas en {board.quality} : remplacé par {new} "
        f"({'1 plan' if count == 1 else f'{count} plans'})."
        for (old, new), count in replaced.items()
    ] + [_adjusted(count, name) for name, count in adjusted.items()]


# ── Préparation par l'IA ────────────────────────────────────────────────────


async def _launch(db: AsyncSession, board: Board) -> JobOut:
    """Crée le job de préparation et réserve son prix."""
    assert board.script is not None
    writer = await _writer(db, board)
    return await jobs.create_job(
        db,
        kind=BREAKDOWN,
        input={"project_id": str(board.project.id), "script_id": str(board.script.id)},
        workspace_id=board.project.workspace_id,
        project_id=board.project.id,
        model_id=writer.id,
        credits_estimated=credits.cost_of(writer),
    )


async def start_breakdown(
    db: AsyncSession, ctx: WorkspaceContext, project_id: uuid.UUID, *, replace: bool
) -> JobOut:
    """POST …/shots/breakdown : pour un projet arrivé au storyboard sans plans, ou tout refaire."""
    board = await _editable(db, ctx, project_id)
    if not board.beats:
        raise AppError("script_missing", "Choisissez d’abord une version du script.", 409)
    if board.shots and not replace:
        raise AppError("shots_exist", "Ce projet a déjà des plans : ils seront remplacés.", 409)
    return await _launch(db, board)


async def step_validated(db: AsyncSession, project: Project, step: ProjectStep) -> JobOut | None:
    """Une étape vient d'être validée. Le Script : le texte des plans déjà faits le suit, sans rien
    relancer ni débiter. L'étape juste avant le storyboard : lance la préparation des plans s'il
    n'y en a pas, ou si les références ont changé depuis (voir _to_prepare)."""
    order = [ProjectStep(s.step) for s in await steps_of(db, project)]
    if ProjectStep.BOARD not in order:
        return None
    last = order[order.index(ProjectStep.BOARD) - 1] == step
    if step != ProjectStep.SCRIPT and not last:
        return None
    board = await read(db, project)
    if board.shots and step == ProjectStep.SCRIPT:
        await _follow_script(db, board)
    if not last:
        return None
    job = await _last_job(db, project.id)
    if job is not None and job.status in ACTIVE:
        return None
    if not _to_prepare(board, await context_of(db, None, board), job):
        return None
    return await _launch(db, board)


async def _follow_script(db: AsyncSession, board: Board) -> None:
    """Reporte le texte des répliques modifiées sur leurs plans ; une réplique nouvelle reçoit le
    sien, écrit par le code. Un plan dont le texte ne change pas garde son approbation."""
    result: list[Shot] = list(board.shots)
    changed = False
    after: Shot | None = None
    for line in board.lines:
        own = [s for s in result if s.beat_id == line.beat_id]
        if not own:
            changed = True
            model = board.models[board.shots[0].model_id]
            [plan] = breakdown.simple(replace(_request(board), lines=[line]))
            own = [_new_shot(board.project.id, plan, model)]
            at = result.index(after) + 1 if after else 0
            result[at:at] = own
        elif " ".join(s.text for s in own if s.text).split() != line.text.split():
            changed = True
            for shot, text in zip(own, _share(line.text, [s.text for s in own]), strict=True):
                if text != shot.text:
                    shot.text, shot.approved_at = text, None
                    _set_duration(board, shot, max(shot.duration_s, needed_s(text)))
        after = own[-1]
    await db.flush()
    board.shots = result
    # Des plans ont pu disparaître avec leur réplique : les numéros se resserrent.
    await _place(db, result)
    if changed:
        await _save(db, board)


def _share(text: str, old: Sequence[str]) -> list[str]:
    """Le nouveau texte sur les mêmes plans. Ceux du début et de la fin dont le texte n'a pas bougé
    le gardent ; le reste se répartit sur ceux du milieu."""
    words = text.split()
    first = 0
    while first < len(old) - 1 and words[: len(old[first].split())] == old[first].split():
        words = words[len(old[first].split()) :]
        first += 1
    last = len(old)
    while last > first + 1:
        tail = old[last - 1].split()
        if len(tail) >= len(words) or (tail and words[-len(tail) :] != tail):
            break
        words = words[: len(words) - len(tail)]
        last -= 1
    middle = timeline.spread(" ".join(words), [1.0] * (last - first))
    return [*old[:first], *middle, *old[last:]]


def _request(board: Board) -> breakdown.Request:
    return breakdown.Request(
        lines=board.lines,
        roles=_role_labels(board),
        product={"nom": "produit"} if board.project.product_id else {},
        studio=board.studio.name,
        style=board.studio.video_prompt,
    )


def _new_shot(project_id: uuid.UUID, plan: Plan, model: AiModel) -> Shot:
    duration = fitting(model.durations_s, lasting_s(plan.text))
    return Shot(
        project_id=project_id,
        beat_id=plan.beat_id,
        model_id=model.id,
        title=plan.title,
        text=plan.text,
        duration_s=duration,
        camera=plan.camera,
        angle=plan.angle,
        characters=plan.characters,
        shows_product=plan.shows_product,
        prompt=timeline.rescale(plan.prompt, duration),
    )


async def request_of(db: AsyncSession, project: Project, script_id: uuid.UUID) -> breakdown.Request:
    """Ce que reçoit l'IA (appelé par le job)."""
    board = await read(db, project)
    if board.script is None or board.script.id != script_id:
        raise _script_changed()
    context = await context_of(db, None, board)
    scene = context.scene
    product = await db.get(Product, project.product_id) if project.product_id else None
    facts = {}
    if product is not None and product.deleted_at is None:
        # Jamais son prix ni ses allégations.
        facts = {
            "nom": product.name,
            "categorie": product.category,
            "description": product.description,
        }
    return replace(
        _request(board),
        product={k: v for k, v in facts.items() if v},
        outfits={p.role: p.outfit for p in scene.people if p.outfit},
        people=context.people,
        place=context.place,
        gesture=scene.gesture,
    )


def _script_changed() -> AppError:
    return AppError(
        "script_changed", "Le script a changé pendant la préparation. Relancez-la.", 409
    )


async def save_plans(
    db: AsyncSession,
    project_id: uuid.UUID,
    workspace_id: uuid.UUID,
    request: breakdown.Request,
    plans: Sequence[Plan],
) -> int:
    """Remplace les plans du projet (appelé par le job, pas par l'API). Refusé si le script a
    changé depuis sa lecture ou si le storyboard a été validé entre-temps."""
    project = await db.scalar(
        select(Project)
        .where(
            Project.id == project_id,
            Project.workspace_id == workspace_id,
            Project.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if project is None:
        raise AppError("project_not_found", "Ce projet a été supprimé.", 404)
    board = await read(db, project)
    row = workflow.find(board.steps, ProjectStep.BOARD)
    if row.status == StepStatus.DONE:
        raise AppError("step_done", "Le storyboard est déjà validé.", 409)
    if [(x.beat_id, x.text) for x in board.lines] != [(x.beat_id, x.text) for x in request.lines]:
        raise _script_changed()
    offered = await catalog.video_models(db, board.quality)
    remembered = (row.data.get("models") or {}).get(ModelKind.VIDEO_REF)
    chosen = next((m for m in offered if str(m.id) == remembered), None)

    def model_for(plan: Plan) -> AiModel:
        return chosen or _model_for(offered, lasting_s(plan.text))

    await db.execute(delete(Shot).where(Shot.project_id == project.id))
    await _place(db, [_new_shot(project.id, plan, model_for(plan)) for plan in plans])
    project.updated_at = datetime.now(UTC)
    await db.flush()
    return len(plans)


async def copy_shots(
    db: AsyncSession, source_id: uuid.UUID, copy: Project, beats: dict[uuid.UUID, uuid.UUID]
) -> None:
    """Duplication d'un projet. `beats` : réplique d'origine → sa copie."""
    shots = await db.scalars(
        select(Shot).where(Shot.project_id == source_id).order_by(Shot.position)
    )
    db.add_all(
        Shot(
            project_id=copy.id,
            beat_id=beats[s.beat_id],
            model_id=s.model_id,
            position=s.position,
            title=s.title,
            text=s.text,
            duration_s=s.duration_s,
            camera=s.camera,
            angle=s.angle,
            characters=list(s.characters),
            shows_product=s.shows_product,
            prompt=s.prompt,
            approved_at=s.approved_at,
        )
        for s in shots
    )
    await db.flush()
