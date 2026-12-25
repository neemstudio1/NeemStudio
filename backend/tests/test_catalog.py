"""Catalogue : étapes effectives, YAML, seed idempotent, API en lecture et cache."""

import uuid
from collections.abc import AsyncIterator
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.main import create_app
from app.modules.catalog import service
from app.modules.catalog.models import AdFormat, AiModel, Studio
from app.modules.catalog.rules import (
    DEFAULT_PROFILE_STUDIO_ID,
    Casting,
    FormatChannel,
    ProjectStep,
    effective_steps,
)
from app.modules.catalog.seed import (
    IMAGES_DIR,
    image_key,
    load_catalog,
    seed_catalog,
    upload_images,
)
from app.modules.media.storage import get_storage
from tests.conftest import TokenFactory

P = ProjectStep
CATALOG = load_catalog()
STUDIOS = {studio.name: studio for studio in CATALOG.studios}


class PublicStorage:
    """Seule la partie « bucket public » sert au catalogue."""

    def __init__(self) -> None:
        self.public: dict[str, tuple[bytes, str]] = {}

    async def write_public(self, key: str, data: bytes, *, content_type: str) -> None:
        self.public[key] = (data, content_type)

    def public_url(self, key: str) -> str:
        return f"https://cdn.test/catalog/{key}"


def steps_of(name: str) -> list[ProjectStep]:
    studio = STUDIOS[name]
    profile = studio.profile or STUDIOS["UGC Studio"].profile
    assert profile is not None
    return effective_steps([step.value for step in studio.steps], profile.casting)


# ── Étapes effectives : un test par Studio ───────────────────────────────────

EXPECTED_STEPS = {
    "UGC Studio": [P.PRODUCT, P.SCRIPT, P.CAST, P.REFS, P.BOARD, P.GEN, P.PREVIEW],
    "Street Interview": [P.PRODUCT, P.SCRIPT, P.CAST, P.REFS, P.BOARD, P.GEN, P.PREVIEW],
    "Podcast Studio": [P.PRODUCT, P.SCRIPT, P.CAST, P.REFS, P.BOARD, P.GEN, P.PREVIEW],
    "Drama Studio": [P.PRODUCT, P.SCRIPT, P.CAST, P.REFS, P.BOARD, P.GEN, P.PREVIEW],
    "Skits & Comedy": [P.PRODUCT, P.SCRIPT, P.CAST, P.REFS, P.BOARD, P.GEN, P.PREVIEW],
    "Animation Studio": [P.PRODUCT, P.SCRIPT, P.CAST, P.REFS, P.BOARD, P.GEN, P.PREVIEW],
    "Product Demo": [P.PRODUCT, P.SCRIPT, P.REFS, P.BOARD, P.GEN, P.PREVIEW],
    "3D Explainer": [P.PRODUCT, P.SCRIPT, P.REFS, P.BOARD, P.GEN, P.PREVIEW],
    "AI Influencer Shorts": [P.PRODUCT, P.SCRIPT, P.CAST, P.BOARD, P.GEN, P.PREVIEW],
    "Storytime Studio": [P.PRODUCT, P.SCRIPT, P.CAST, P.REFS, P.BOARD, P.GEN, P.PREVIEW],
    "Voice / WhatsApp": [P.PRODUCT, P.SCRIPT, P.BOARD, P.GEN, P.PREVIEW],
    "Fashion & Lifestyle": [P.PRODUCT, P.SCRIPT, P.CAST, P.REFS, P.BOARD, P.GEN, P.PREVIEW],
}


@pytest.mark.parametrize("name", sorted(EXPECTED_STEPS))
def test_etapes_effectives_de_chaque_studio(name: str) -> None:
    assert steps_of(name) == EXPECTED_STEPS[name]


def test_ugc_7_etapes_demo_6_voice_5() -> None:
    assert len(steps_of("UGC Studio")) == 7
    assert P.CAST not in steps_of("Product Demo") and len(steps_of("Product Demo")) == 6
    assert len(steps_of("Voice / WhatsApp")) == 5
    assert {P.CAST, P.REFS}.isdisjoint(steps_of("Voice / WhatsApp"))


def test_regles_independantes_des_donnees() -> None:
    raw = ["product", "strategy", "script", "cast", "refs", "board", "gen", "edit"]
    # strategy disparaît toujours, edit devient preview.
    assert effective_steps(raw, Casting.SINGLE) == [
        P.PRODUCT, P.SCRIPT, P.CAST, P.REFS, P.BOARD, P.GEN, P.PREVIEW,
    ]  # fmt: skip
    # Sans casting : plus d'étape Casting ; les références restent si le Studio les prévoit.
    assert P.CAST not in effective_steps(raw, Casting.NONE)
    assert P.REFS in effective_steps(raw, Casting.NONE)


# ── Données YAML ─────────────────────────────────────────────────────────────


def test_contenu_des_yaml() -> None:
    assert len(CATALOG.studios) == 14
    assert len(CATALOG.formats[FormatChannel.META]) == 37
    assert len(CATALOG.formats[FormatChannel.SOCIAL]) == 24
    kinds = {model.kind.value for model in CATALOG.models}
    assert {"image", "video", "tts"} <= kinds
    # Studios sans profil dédié : ils héritent du profil UGC.
    assert {name for name, studio in STUDIOS.items() if studio.profile is None} == {
        "Skits & Comedy", "Animation Studio", "AI Influencer Shorts", "Storytime Studio",
        "Fashion & Lifestyle",
    }  # fmt: skip
    # Les id sont fixés dans les YAML : ce sont eux qui vont dans les URL.
    assert STUDIOS["UGC Studio"].id == DEFAULT_PROFILE_STUDIO_ID
    # Chaque visuel cité existe.
    cited = {studio.image for studio in CATALOG.studios} | {
        entry.image for entries in CATALOG.formats.values() for entry in entries
    }
    assert all((IMAGES_DIR / f"{name}.webp").is_file() for name in cited if name)


def test_un_yaml_incoherent_est_refuse() -> None:
    from pydantic import ValidationError

    from app.modules.catalog.profile import Profile

    with pytest.raises(ValidationError, match="casting duo"):
        Profile.model_validate({"casting": "duo", "roles": [], "script_kind": "dialogue"})


# ── Seed ─────────────────────────────────────────────────────────────────────


async def _count(db: AsyncSession, table: type[Studio] | type[AiModel] | type[AdFormat]) -> int:
    return await db.scalar(select(func.count()).select_from(table)) or 0


async def test_seed_relance_sans_doublon(db_session: AsyncSession) -> None:
    first = await seed_catalog(db_session, CATALOG)
    assert (first.studios.created, first.models.created, first.formats.created) == (14, 13, 61)

    second = await seed_catalog(db_session, CATALOG)
    assert (second.studios.created, second.studios.updated, second.studios.unchanged) == (0, 0, 14)
    assert second.formats.unchanged == 61
    assert await _count(db_session, Studio) == 14
    assert await _count(db_session, AiModel) == 13
    assert await _count(db_session, AdFormat) == 61


async def test_prompt_video_d_un_studio(db_session: AsyncSession) -> None:
    await seed_catalog(db_session, CATALOG)
    vsl = STUDIOS["VSL"].model_copy(update={"video_prompt": "Vidéo de vente, plan serré."})
    changed = type(CATALOG)(
        studios=[vsl if s.id == vsl.id else s for s in CATALOG.studios],
        models=CATALOG.models,
        formats=CATALOG.formats,
    )

    report = await seed_catalog(db_session, changed)
    assert (report.studios.updated, report.studios.unchanged) == (1, 13)
    prompts = {s.id: s.video_prompt for s in await db_session.scalars(select(Studio))}
    assert prompts[vsl.id] == "Vidéo de vente, plan serré."


def test_chaque_studio_a_son_prompt_de_script() -> None:
    missing = [s.name for s in CATALOG.studios if not s.script_prompt]
    assert missing == ["Voice / WhatsApp"]  # Studio à retirer du catalogue
    prompts = [s.script_prompt for s in CATALOG.studios if s.script_prompt]
    assert len(set(prompts)) == len(prompts)  # tous différents


def test_un_prompt_video_vide_est_refuse() -> None:
    from pydantic import ValidationError

    from app.modules.catalog.seed import StudioEntry

    row = STUDIOS["VSL"].model_dump(mode="json", exclude={"profile"})
    with pytest.raises(ValidationError, match="video_prompt"):
        StudioEntry.model_validate({**row, "video_prompt": "  "})


async def test_seed_met_a_jour_un_cout_et_desactive_ce_qui_a_disparu(
    db_session: AsyncSession,
) -> None:
    await seed_catalog(db_session, CATALOG)
    models = [m.model_copy() for m in CATALOG.models]
    seedance = next(m for m in models if m.name == "Seedance 2.5")
    seedance.credit_cost = Decimal("7.5")
    changed = type(CATALOG)(
        studios=CATALOG.studios,
        models=models[:-1],  # le dernier disparaît (sans décaler les autres)
        formats=CATALOG.formats,
    )

    report = await seed_catalog(db_session, changed)
    assert (report.models.updated, report.models.deactivated) == (1, 1)
    rows = {m.id: m for m in await db_session.scalars(select(AiModel))}
    assert rows[seedance.id].credit_cost == Decimal("7.50")
    assert rows[CATALOG.models[-1].id].is_active is False


async def test_les_formats_pointent_vers_leur_studio(db_session: AsyncSession) -> None:
    await seed_catalog(db_session, CATALOG)
    row = (
        await db_session.execute(
            select(AdFormat, Studio.name)
            .join(Studio, Studio.id == AdFormat.studio_id)
            .where(AdFormat.channel == "meta", AdFormat.name == "Extrait de podcast")
        )
    ).one()
    assert row.name == "Podcast Studio"
    remix = await db_session.scalar(
        select(AdFormat).where(AdFormat.channel == "meta", AdFormat.name == "Remix de vos créas")
    )
    assert remix is not None and remix.studio_id is None


async def test_upload_des_visuels() -> None:
    storage = PublicStorage()
    count = await upload_images(storage)  # type: ignore[arg-type]
    assert count == len(list(IMAGES_DIR.glob("*.webp")))
    assert storage.public[image_key("st_ugc")][1] == "image/webp"


# ── API ──────────────────────────────────────────────────────────────────────


@pytest.fixture
async def client(
    sessions: async_sessionmaker[AsyncSession], tokens: TokenFactory
) -> AsyncIterator[AsyncClient]:
    async with sessions() as db, db.begin():
        await seed_catalog(db, CATALOG)
    service.invalidate_cache()
    app = create_app()
    app.dependency_overrides[get_storage] = PublicStorage
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(
        transport=transport, base_url="http://test", headers=tokens.headers()
    ) as http:
        yield http
    service.invalidate_cache()


async def test_lecture_reservee_aux_utilisateurs_connectes(client: AsyncClient) -> None:
    response = await client.get("/api/catalog/studios", headers={"Authorization": ""})
    assert response.status_code == 401


async def test_liste_des_studios_et_filtres(client: AsyncClient) -> None:
    studios = (await client.get("/api/catalog/studios")).json()
    assert len(studios) == 14
    assert [s["name"] for s in studios][:2] == ["UGC Studio", "Street Interview"]
    ugc = studios[0]
    assert ugc["image_url"] == "https://cdn.test/catalog/img/st_ugc.webp"
    assert ugc["is_hot"] is True
    assert [step["label"] for step in ugc["steps"]] == [
        "Produit", "Script", "Casting", "Références", "Storyboard", "Génération", "Aperçu & Export",
    ]  # fmt: skip
    assert "slug" not in ugc
    assert all("video_prompt" not in studio for studio in studios)  # prompts internes
    assert all("script_prompt" not in studio for studio in studios)
    assert ugc["profile"]["casting"] == "single"

    for category in ("paid", "organic", "ugc", "product", "story", "anim"):
        filtered = (await client.get(f"/api/catalog/studios?category={category}")).json()
        expected = [s.name for s in CATALOG.studios if category in s.categories]
        assert [s["name"] for s in filtered] == expected, category
    assert (await client.get("/api/catalog/studios?category=inconnue")).status_code == 422


async def test_fiche_d_un_studio_par_son_id(client: AsyncClient) -> None:
    studios = {s["name"]: s for s in (await client.get("/api/catalog/studios")).json()}

    podcast = (await client.get(f"/api/catalog/studios/{studios['Podcast Studio']['id']}")).json()
    assert podcast["profile"]["casting"] == "duo"
    assert [r["key"] for r in podcast["profile"]["roles"]] == ["h1", "h2"]
    assert podcast["profile"]["script_label"] == "Dialogue à deux voix"
    assert podcast["profile"]["inherited"] is False

    skit = (await client.get(f"/api/catalog/studios/{studios['Skits & Comedy']['id']}")).json()
    assert skit["profile"]["inherited"] is True
    assert skit["profile"]["script_kind"] == "monologue"

    voice = (await client.get(f"/api/catalog/studios/{studios['Voice / WhatsApp']['id']}")).json()
    assert [step["key"] for step in voice["steps"]] == [
        "product",
        "script",
        "board",
        "gen",
        "preview",
    ]

    missing = await client.get(f"/api/catalog/studios/{uuid.uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "studio_not_found"
    assert (await client.get("/api/catalog/studios/ugc")).status_code == 422


async def test_modeles_par_nature(client: AsyncClient) -> None:
    videos = (await client.get("/api/catalog/models?kind=video")).json()
    assert [m["name"] for m in videos] == [
        "Seedance 2.5",
        "Kling 3.0",
        "Wan 3.0",
        "MAGI-2",
        "Veo 3",
    ]
    seedance = videos[0]
    assert seedance["credit_cost"] == "6.00"
    assert seedance["durations_s"] == [5, 10]
    assert seedance["badge"] == "Top"
    assert "provider_ref" not in seedance
    assert len((await client.get("/api/catalog/models")).json()) == 13


async def test_formats_meta_et_social(client: AsyncClient) -> None:
    meta = (await client.get("/api/catalog/formats/meta")).json()
    assert len(meta) == 37
    static = (await client.get("/api/catalog/formats/meta?category=static")).json()
    assert len(static) == 16 and all(f["studio_id"] is None for f in static)

    by_name = {f["name"]: f for f in meta}
    assert by_name["Extrait de podcast"]["studio_name"] == "Podcast Studio"
    assert by_name["Remix de vos créas"]["studio_id"] is None

    social = (await client.get("/api/catalog/formats/social?category=format")).json()
    assert [f["name"] for f in social][:2] == ["Extrait de podcast", "Micro-trottoir"]
    assert social[0]["duration_hint"] == "20\u201345 s"  # tiret demi-cadratin
    assert len((await client.get("/api/catalog/formats/social")).json()) == 24


async def test_cache_de_5_minutes_et_invalidation(
    client: AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    before = (await client.get("/api/catalog/models?kind=video")).json()[0]["credit_cost"]
    async with sessions() as db, db.begin():
        model = await db.scalar(select(AiModel).where(AiModel.name == "Seedance 2.5"))
        assert model is not None
        model.credit_cost = Decimal("9")

    # Servi depuis le cache : la base a changé, la réponse pas encore.
    assert (await client.get("/api/catalog/models?kind=video")).json()[0]["credit_cost"] == before
    service.invalidate_cache()
    assert (await client.get("/api/catalog/models?kind=video")).json()[0]["credit_cost"] == "9.00"


async def test_un_studio_desactive_rend_ses_formats_bientot(
    client: AsyncClient, sessions: async_sessionmaker[AsyncSession]
) -> None:
    async with sessions() as db, db.begin():
        studio = await db.scalar(select(Studio).where(Studio.name == "Podcast Studio"))
        assert studio is not None
        studio.is_active = False
    service.invalidate_cache()

    assert len((await client.get("/api/catalog/studios")).json()) == 13
    meta = {f["name"]: f for f in (await client.get("/api/catalog/formats/meta")).json()}
    assert meta["Extrait de podcast"]["studio_id"] is None


def test_les_talents_par_defaut_des_studios_existent() -> None:
    from app.modules.talents.seed import load_talents

    known = {talent.id for talent in load_talents()}
    defaults = {
        role.default_talent
        for studio in CATALOG.studios
        if studio.profile
        for role in studio.profile.roles
        if role.default_talent
    }
    assert defaults and defaults <= known
