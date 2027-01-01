"""Projets : moteur d'étapes, sauvegarde, instantanés, duplication, droits et isolation."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.main import create_app
from app.modules.accounts.models import ASSIGNABLE_ROLES, Membership, MembershipRole
from app.modules.assembly import service as assembly_service
from app.modules.casting import references
from app.modules.casting import service as casting_service
from app.modules.catalog import service as catalog_service
from app.modules.catalog.models import AiModel, Studio
from app.modules.catalog.seed import load_catalog, seed_catalog
from app.modules.creative import service as creative_service
from app.modules.generation import service as generation_service
from app.modules.media.storage import get_storage
from app.modules.products import service as products_service
from app.modules.projects import workflow
from app.modules.projects.models import Project, ProjectVersion
from app.modules.projects.rules import ProjectStatus
from app.modules.storyboard import service as storyboard_service
from tests.conftest import TokenFactory
from tests.test_media import FakeStorage

CATALOG = load_catalog()
STUDIOS = {studio.name: str(studio.id) for studio in CATALOG.studios}
Sessions = async_sessionmaker[AsyncSession]
Json = dict[str, Any]


@pytest.fixture(autouse=True)
def product_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ces tests portent sur le moteur d'étapes : chaque étape y est complète. Leurs propres
    conditions sont vérifiées dans test_products.py, test_scripts.py et test_casting.py."""

    async def nothing_missing(*_: Any) -> list[str]:
        return []

    monkeypatch.setattr(products_service, "missing_for_step", nothing_missing)
    monkeypatch.setattr(creative_service, "missing_for_step", nothing_missing)
    monkeypatch.setattr(casting_service, "missing_for_cast", nothing_missing)
    monkeypatch.setattr(references, "missing_for_refs", nothing_missing)
    monkeypatch.setattr(storyboard_service, "missing_for_step", nothing_missing)
    monkeypatch.setattr(generation_service, "missing_for_step", nothing_missing)
    monkeypatch.setattr(assembly_service, "missing_for_step", nothing_missing)


class User:
    def __init__(self, client: AsyncClient, tokens: TokenFactory, email: str) -> None:
        self.client, self.headers = client, tokens.headers(email)
        self.id = self.workspace = ""

    async def login(self) -> "User":
        me = (await self.client.get("/api/me", headers=self.headers)).json()
        self.id, self.workspace = me["id"], me["workspaces"][0]["id"]
        return self

    async def call(
        self, method: str, path: str = "", json: Any = None, workspace: str | None = None
    ) -> httpx.Response:
        headers = {**self.headers, "X-Workspace-Id": workspace or self.workspace}
        return await self.client.request(method, f"/api/projects{path}", json=json, headers=headers)

    async def create(self, studio: str = "UGC Studio", **body: Any) -> Json:
        response = await self.call("POST", "", {"studio_id": STUDIOS[studio], **body})
        assert response.status_code == 201, response.text
        project: Json = response.json()
        return project

    async def validate(self, project: Json, *steps: str) -> Json:
        for step in steps:
            response = await self.call("POST", f"/{project['id']}/steps/{step}/validate")
            assert response.status_code == 200, response.text
            project = response.json()
        return project

    async def save(self, project: Json, step: str, data: Json) -> httpx.Response:
        return await self.call("PUT", f"/{project['id']}/steps/{step}", {"data": data})

    async def get(self, project: Json) -> Json:
        body: Json = (await self.call("GET", f"/{project['id']}")).json()
        return body


@pytest.fixture
async def client(
    sessions: Sessions, tokens: TokenFactory, tmp_path: Any
) -> AsyncIterator[AsyncClient]:
    async with sessions() as db, db.begin():
        await seed_catalog(db, CATALOG)
    catalog_service.invalidate_cache()
    app = create_app()
    storage = FakeStorage(tmp_path)
    app.dependency_overrides[get_storage] = lambda: storage
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http
    catalog_service.invalidate_cache()


@pytest.fixture
async def aicha(client: AsyncClient, tokens: TokenFactory) -> User:
    return await User(client, tokens, "aicha@neem.studio").login()


@pytest.fixture
async def kofi(client: AsyncClient, tokens: TokenFactory) -> User:
    return await User(client, tokens, "kofi@neem.studio").login()


def statuses(project: Json) -> dict[str, str]:
    return {step["key"]: step["status"] for step in project["steps"]}


def error(response: httpx.Response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


# ── Création ────────────────────────────────────────────────────────────────


async def test_creer_un_projet_ugc_donne_7_etapes(aicha: User) -> None:
    project = await aicha.create()
    assert [step["key"] for step in project["steps"]] == [
        "product", "script", "cast", "refs", "board", "gen", "preview",
    ]  # fmt: skip
    assert project["name"] == "Nouveau projet · UGC Studio"
    assert (project["status"], project["current_step"]) == ("draft", "product")
    assert (project["progress"], project["version"], project["ratio"]) == (0, 0, "9:16")
    assert [step["is_open"] for step in project["steps"]] == [True] + [False] * 6
    # Le prompt interne du Studio ne fuit pas par le projet.
    assert "video_prompt" not in str(project)


async def test_les_etapes_dependent_du_studio_et_sont_figees(
    aicha: User, sessions: Sessions
) -> None:
    project = await aicha.create("Voice / WhatsApp", name="  Blender  ")
    assert project["name"] == "Blender"
    assert "cast" in statuses(project) and "refs" not in statuses(project)

    async with sessions() as db, db.begin():
        await db.execute(
            update(Studio)
            .where(Studio.name == "Voice / WhatsApp")
            .values(steps=["product", "edit"])
        )
    catalog_service.invalidate_cache()
    assert len((await aicha.get(project))["steps"]) == 6


async def test_creation_refusee(aicha: User) -> None:
    unknown = await aicha.call("POST", "", {"studio_id": str(uuid.uuid4())})
    assert error(unknown) == (404, "studio_not_found")
    blank = await aicha.call("POST", "", {"studio_id": STUDIOS["VSL"], "name": "   "})
    assert blank.status_code == 422


# ── Moteur ──────────────────────────────────────────────────────────────────


async def test_storyboard_verrouille_tant_que_script_non_valide(aicha: User) -> None:
    project = await aicha.validate(await aicha.create(), "product")
    for response in (
        await aicha.save(project, "board", {"a": 1}),
        await aicha.call("POST", f"/{project['id']}/steps/board/validate"),
    ):
        assert error(response) == (409, "step_locked")
        assert "« Script »" in response.json()["error"]["message"]
    opened = {step["key"]: step["is_open"] for step in project["steps"]}
    assert opened["script"] and not opened["cast"] and not opened["board"]


async def test_valider_avance_et_cree_un_instantane(aicha: User, sessions: Sessions) -> None:
    project = await aicha.create()
    await aicha.save(project, "product", {"nom": "Sérum"})
    project = await aicha.validate(project, "product", "script")
    assert (project["status"], project["current_step"]) == ("in_progress", "cast")
    assert (project["progress"], project["version"]) == (29, 2)

    async with sessions() as db:
        versions = list(await db.scalars(select(ProjectVersion).order_by(ProjectVersion.version)))
    assert [(v.version, v.reason, v.step) for v in versions] == [
        (1, "step_validated", "product"),
        (2, "step_validated", "script"),
    ]
    first = versions[0].snapshot
    assert first["steps"][0]["data"] == {"nom": "Sérum"}
    assert [step["status"] for step in first["steps"]] == ["done"] + ["todo"] * 6
    assert str(versions[0].created_by) == aicha.id


async def test_valider_deux_fois_ne_cree_qu_une_version(aicha: User) -> None:
    project = await aicha.create()
    path = f"/{project['id']}/steps/product/validate"
    responses = await asyncio.gather(aicha.call("POST", path), aicha.call("POST", path))
    assert [response.status_code for response in responses] == [200, 200]
    assert (await aicha.get(project))["version"] == 1


async def test_tout_valider_rend_le_projet_pret(aicha: User) -> None:
    project = await aicha.create()
    project = await aicha.validate(project, *statuses(project))
    assert (project["status"], project["progress"]) == ("ready", 100)
    assert project["current_step"] == "preview"


async def test_une_etape_incomplete_ne_se_valide_pas(
    aicha: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(workflow, "can_validate", lambda step, project, data: bool(data))
    project = await aicha.create()
    path = f"/{project['id']}/steps/product/validate"
    assert error(await aicha.call("POST", path)) == (422, "step_incomplete")
    await aicha.save(project, "product", {"nom": "Sérum"})
    assert (await aicha.call("POST", path)).status_code == 200


async def test_rouvrir_le_script_remet_toutes_les_suivantes_a_faire(aicha: User) -> None:
    project = await aicha.create()
    await aicha.validate(project, "product", "script", "cast", "refs")
    await aicha.save(project, "board", {"plans": 5})
    await aicha.validate(project, "board")

    response = await aicha.call("POST", f"/{project['id']}/steps/script/reopen")
    assert response.status_code == 200
    project = response.json()
    assert statuses(project) == {
        "product": "done", "script": "todo", "cast": "todo", "refs": "todo",
        "board": "todo", "gen": "todo", "preview": "todo",
    }  # fmt: skip
    assert (project["current_step"], project["status"]) == ("script", "in_progress")
    board = next(step for step in project["steps"] if step["key"] == "board")
    assert (board["data"], board["is_open"]) == ({"plans": 5}, False)  # saisie gardée
    assert project["version"] == 5  # l'historique reste

    # Étape non validée : rien à rouvrir, rien ne change.
    again = await aicha.call("POST", f"/{project['id']}/steps/refs/reopen")
    assert again.json()["current_step"] == "script"


# ── Sauvegarde automatique ──────────────────────────────────────────────────


async def test_reprendre_au_bon_endroit_avec_ses_donnees(aicha: User) -> None:
    project = await aicha.validate(await aicha.create(), "product")
    saved = await aicha.save(project, "script", {"hook": "Trois gouttes", "lignes": [1, 2]})
    assert saved.status_code == 200
    reread = await aicha.get(project)
    assert reread["current_step"] == "script"
    assert reread["steps"][1]["data"] == {"hook": "Trois gouttes", "lignes": [1, 2]}
    assert reread["updated_at"] == reread["steps"][1]["updated_at"]
    assert reread["updated_at"] > project["updated_at"]


async def test_sauvegarde_refusee(aicha: User) -> None:
    project = await aicha.create("Voice / WhatsApp")
    assert error(await aicha.save(project, "refs", {})) == (404, "step_not_found")
    assert (await aicha.save(project, "inconnue", {})).status_code == 422
    assert (await aicha.save(project, "product", {"a": "\x00"})).status_code == 422
    assert (await aicha.save(project, "product", {"a": "x" * 500_001})).status_code == 422
    await aicha.validate(project, "product")
    assert error(await aicha.save(project, "product", {"a": 1})) == (409, "step_done")


# ── Liste, modification, duplication, suppression ───────────────────────────


async def test_liste_recherche_filtre_et_pagination(aicha: User, sessions: Sessions) -> None:
    serum = await aicha.create(name="Sérum 100% Éclat")
    await aicha.create("VSL", name="Baobab")
    pulse = await aicha.create(name="Pulse X")
    async with sessions() as db, db.begin():
        await db.execute(
            update(Project).where(Project.id == uuid.UUID(pulse["id"])).values(status="exported")
        )
    await aicha.validate(serum, "product")

    page = (await aicha.call("GET")).json()
    assert page["total"] == 3
    first = page["items"][0]
    assert (first["name"], first["progress"]) == ("Sérum 100% Éclat", 14)  # dernier modifié
    assert first["studio"]["name"] == "UGC Studio"
    assert first["studio"]["image_url"].endswith("img/st_ugc.webp")
    assert first["current_step_label"] == "Script"
    assert "steps" not in first

    async def names(query: str) -> list[str]:
        items = (await aicha.call("GET", f"?{query}")).json()["items"]
        return sorted(item["name"] for item in items)

    assert await names("status=exported") == ["Pulse X"]
    assert await names("status=draft&status=in_progress") == ["Baobab", "Sérum 100% Éclat"]
    assert await names("q=pulse") == ["Pulse X"]
    assert await names("q=%25") == ["Sérum 100% Éclat"]  # « % » cherché tel quel
    second = (await aicha.call("GET", "?limit=1&offset=1")).json()
    assert (len(second["items"]), second["total"]) == (1, 3)


async def test_modifier_nom_ratio_duree(aicha: User) -> None:
    project = await aicha.create()
    path = f"/{project['id']}"
    changed = await aicha.call(
        "PATCH", path, {"name": "Éclat", "ratio": "1:1", "target_duration_s": 30}
    )
    body = changed.json()
    assert (body["name"], body["ratio"], body["target_duration_s"]) == ("Éclat", "1:1", 30)
    cleared = (await aicha.call("PATCH", path, {"target_duration_s": None})).json()
    assert (cleared["name"], cleared["target_duration_s"]) == ("Éclat", None)
    assert (await aicha.call("PATCH", path, {"ratio": "2:1"})).status_code == 422
    assert (await aicha.call("PATCH", path, {"target_duration_s": 0})).status_code == 422


async def test_dupliquer_cree_une_copie_independante(aicha: User) -> None:
    source = await aicha.create(name="N" * 120)
    await aicha.save(source, "product", {"nom": "Sérum"})
    source = await aicha.validate(source, "product")

    response = await aicha.call("POST", f"/{source['id']}/duplicate")
    assert response.status_code == 201
    copy = response.json()
    assert copy["id"] != source["id"]
    assert copy["name"].endswith("N (copie)") and len(copy["name"]) == 120
    assert statuses(copy) == statuses(source)
    assert (copy["version"], copy["current_step"]) == (0, "script")

    await aicha.call("POST", f"/{copy['id']}/steps/product/reopen")
    await aicha.save(copy, "product", {"nom": "Huile"})
    untouched = await aicha.get(source)
    assert untouched["steps"][0]["data"] == {"nom": "Sérum"}
    assert statuses(untouched)["product"] == "done"


async def test_suppression_logique(aicha: User, sessions: Sessions) -> None:
    project = await aicha.create()
    assert (await aicha.call("DELETE", f"/{project['id']}")).status_code == 204
    assert error(await aicha.call("GET", f"/{project['id']}")) == (404, "project_not_found")
    assert (await aicha.call("GET")).json() == {"items": [], "total": 0}
    async with sessions() as db:
        assert (await db.scalars(select(Project))).one().deleted_at is not None


# ── Droits et isolation ─────────────────────────────────────────────────────


def writes(project: Json) -> list[tuple[str, str, Any]]:
    path = f"/{project['id']}"
    return [
        ("PATCH", path, {"name": "Piraté"}),
        ("DELETE", path, None),
        ("POST", f"{path}/duplicate", None),
        ("PUT", f"{path}/steps/product", {"data": {}}),
        ("POST", f"{path}/steps/product/validate", None),
        ("POST", f"{path}/steps/product/reopen", None),
    ]


@pytest.mark.parametrize("role", ASSIGNABLE_ROLES)
async def test_droits_par_role(
    aicha: User, kofi: User, sessions: Sessions, role: MembershipRole
) -> None:
    project = await aicha.create()
    async with sessions() as db, db.begin():
        db.add(
            Membership(
                workspace_id=uuid.UUID(aicha.workspace), user_id=uuid.UUID(kofi.id), role=role
            )
        )
    reader = role is MembershipRole.CLIENT_VIEWER
    create = await kofi.call("POST", "", {"studio_id": STUDIOS["VSL"]}, workspace=aicha.workspace)
    assert create.status_code == (403 if reader else 201)
    assert (
        await kofi.call("GET", f"/{project['id']}", workspace=aicha.workspace)
    ).status_code == 200
    assert (await kofi.call("GET", workspace=aicha.workspace)).status_code == 200
    if reader:
        for method, path, body in writes(project):
            response = await kofi.call(method, path, body, workspace=aicha.workspace)
            assert error(response) == (403, "forbidden"), (method, path)
    else:
        validated = await kofi.call(
            "POST", f"/{project['id']}/steps/product/validate", workspace=aicha.workspace
        )
        assert validated.status_code == 200


async def test_un_projet_est_invisible_depuis_un_autre_espace(aicha: User, kofi: User) -> None:
    project = await aicha.create()
    for method, path, body in [("GET", f"/{project['id']}", None), *writes(project)]:
        response = await kofi.call(method, path, body)
        assert error(response) == (404, "project_not_found"), (method, path)
    assert (await kofi.call("GET")).json()["total"] == 0


# ── Reprendre : projets en cours dans tous mes espaces ──────────────────────


async def test_reprendre_montre_les_projets_de_tous_mes_espaces(
    aicha: User, kofi: User, client: AsyncClient
) -> None:
    personal = await aicha.create()
    agency = (
        await client.post(
            "/api/workspaces", json={"name": "Agence", "kind": "agency"}, headers=aicha.headers
        )
    ).json()
    response = await aicha.call(
        "POST", "", {"studio_id": STUDIOS["Podcast Studio"]}, workspace=agency["id"]
    )
    in_agency = response.json()
    gone = await aicha.create()
    await aicha.call("DELETE", f"/{gone['id']}")
    await kofi.create()  # un autre utilisateur : jamais visible

    # Sans espace actif : la liste couvre tous les espaces de l'utilisateur.
    recent = (await client.get("/api/me/projects/recent", headers=aicha.headers)).json()
    assert [p["id"] for p in recent] == [in_agency["id"], personal["id"]]
    assert recent[0]["workspace"]["name"] == "Agence"
    assert recent[1]["workspace"]["kind"] == "personal"
    assert recent[0]["current_step"] == "product" and recent[0]["studio"]["name"]

    # Un projet supprimé ne se reprend plus.
    await aicha.call("DELETE", f"/{personal['id']}")
    recent = (await client.get("/api/me/projects/recent", headers=aicha.headers)).json()
    assert [p["id"] for p in recent] == [in_agency["id"]]


async def test_le_projet_prend_le_nom_de_son_produit(aicha: User, client: AsyncClient) -> None:
    headers = {**aicha.headers, "X-Workspace-Id": aicha.workspace}
    project = await aicha.create()
    assert project["name"] == "Nouveau projet · UGC Studio"
    product = (await client.post("/api/products", json={"name": "Sérum"}, headers=headers)).json()
    named = (await aicha.call("PATCH", f"/{project['id']}", {"product_id": product["id"]})).json()
    assert named["name"] == "Sérum · UGC Studio"

    # Le produit change de nom : le projet suit, tant que son nom est automatique.
    await client.patch(
        f"/api/products/{product['id']}", json={"name": "Sérum Éclat Karité"}, headers=headers
    )
    assert (await aicha.get(project))["name"] == "Sérum Éclat Karité · UGC Studio"

    # Un nom choisi par l'utilisateur n'est jamais remplacé.
    await aicha.call("PATCH", f"/{project['id']}", {"name": "Campagne Noël"})
    await client.patch(f"/api/products/{product['id']}", json={"name": "Huile"}, headers=headers)
    assert (await aicha.get(project))["name"] == "Campagne Noël"


# ── Qualité de la vidéo ──────────────────────────────────────────────────────


async def test_qualite_de_la_video(aicha: User, sessions: Sessions) -> None:
    project = await aicha.create()
    # Hors production, la moins chère est proposée d'office.
    assert (project["video_quality"], project["can_change_quality"]) == ("480p", True)
    changed = await aicha.call("PATCH", f"/{project['id']}", {"video_quality": "1080p"})
    assert changed.status_code == 200
    assert (await aicha.get(project))["video_quality"] == "1080p"
    copy = (await aicha.call("POST", f"/{project['id']}/duplicate")).json()
    assert copy["video_quality"] == "1080p"
    unknown = await aicha.call("PATCH", f"/{project['id']}", {"video_quality": "8k"})
    assert unknown.status_code == 422

    async with sessions() as db, db.begin():
        await db.execute(update(AiModel).where(AiModel.quality == "4k").values(is_active=False))
    refused = await aicha.call("PATCH", f"/{project['id']}", {"video_quality": "4k"})
    assert error(refused) == (422, "quality_unavailable")

    async with sessions() as db, db.begin():
        await db.execute(update(Project).values(status=ProjectStatus.GENERATING))
    locked = await aicha.call("PATCH", f"/{project['id']}", {"video_quality": "720p"})
    assert error(locked) == (409, "quality_locked")
    # La même valeur renvoyée par l'écran ne bloque pas le reste du formulaire.
    same = await aicha.call("PATCH", f"/{project['id']}", {"video_quality": "1080p", "name": "Été"})
    assert same.status_code == 200 and same.json()["can_change_quality"] is False


async def test_estimer_la_video(aicha: User, sessions: Sessions) -> None:
    body = {"duration_s": 30, "ratio": "9:16"}
    estimate = (await aicha.call("POST", "/estimate-video", body)).json()
    assert estimate == {
        "duration_s": 30,
        "qualities": [
            {"quality": "480p", "credits": 43},
            {"quality": "720p", "credits": 72},
            {"quality": "1080p", "credits": 171},
            {"quality": "4k", "credits": 192},
        ],
    }
    one = await aicha.call("POST", "/estimate-video", {**body, "quality": "480p"})
    assert one.json()["qualities"] == [{"quality": "480p", "credits": 43}]
    async with sessions() as db, db.begin():
        await db.execute(update(AiModel).where(AiModel.quality == "4k").values(is_active=False))
    missing = await aicha.call("POST", "/estimate-video", {**body, "quality": "4k"})
    assert error(missing) == (422, "quality_unavailable")
