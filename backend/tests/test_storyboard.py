# ruff: noqa: F401, F811
"""Étape Storyboard : une vidéo par partie du script, prompts, modèles, prix et approbation.

Les fixtures viennent de test_casting.py. Sans IA réelle : FakeLLM.
"""

import json
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select, update

from app.modules.ai_gateway.errors import ProviderFailed
from app.modules.ai_gateway.fake import FakeLLM
from app.modules.ai_gateway.interfaces import LLMResult
from app.modules.catalog.models import AiModel
from app.modules.catalog.rules import nearest
from app.modules.creative.models import ScriptBeat
from app.modules.creative.rules import ScriptPart
from app.modules.jobs.models import Job
from app.modules.jobs.rules import JobStatus
from app.modules.jobs.runner import Tools
from app.modules.projects.models import Project, ProjectStepRow
from app.modules.storyboard import breakdown, timeline, video_prompt
from app.modules.storyboard.breakdown import Line, Request
from app.modules.storyboard.models import Shot
from app.modules.storyboard.rules import BREAKDOWN, fits, fitting, needed_s
from app.modules.storyboard.service import _share
from tests.test_casting import (
    TALENTS,
    Json,
    aicha,
    at_casting,
    available,
    client,
    kofi,
    run,
    storage,
    worker,
)
from tests.test_media import FakeStorage
from tests.test_products import CATALOG, User
from tests.test_references import at_refs

MODELS: dict[tuple[str, str], str] = {
    (m.name, m.quality): str(m.id) for m in CATALOG.models if m.quality
}
H3_MAX, WAN, H3, PIXVERSE = "MiniMax H3 Max", "Wan 3.0", "MiniMax H3", "PixVerse V7"
BODY = (
    "Je ne savais plus quoi faire. Mes tibias étaient couverts de bleus après chaque match. "
    "Puis un ami m’a prêté les siens, légers et solides. Depuis, je joue sans penser à la douleur."
)


class Board:
    """Le storyboard d'un projet, piloté par l'API."""

    def __init__(self, user: User, project: Json, worker: Tools, sessions: Any) -> None:
        self.user, self.worker, self.sessions = user, worker, sessions
        self.id = project["id"]
        self.base = f"/projects/{project['id']}"

    async def read(self) -> Json:
        board: Json = await self.user.ok("GET", f"{self.base}/shots")
        return board

    async def patch(self, shot: Json, **changes: Any) -> Json:
        board: Json = await self.user.ok("PATCH", f"/shots/{shot['id']}", changes)
        return board

    async def post(self, path: str, body: Json | None = None) -> Json:
        board: Json = await self.user.ok("POST", f"{self.base}/shots{path}", body or {})
        return board

    async def refused(self, method: str, path: str, body: Json | None = None) -> str:
        response = await self.user.call(method, path, body)
        assert response.status_code >= 400, response.text
        code: str = response.json()["error"]["code"]
        return code

    async def job(self) -> Job:
        """La dernière préparation des plans, exécutée jusqu'au bout."""
        async with self.sessions() as db:
            job = await db.scalar(
                select(Job)
                .where(Job.project_id == uuid.UUID(self.id), Job.kind == BREAKDOWN)
                .order_by(Job.created_at.desc())
                .limit(1)
            )
        assert job is not None
        return await run({"id": str(job.id)}, self.worker, self.sessions)

    async def script(self) -> dict[str, str]:
        """Texte de chaque partie de la version choisie."""
        step = await self.user.ok("GET", f"{self.base}/script")
        chosen = next(v for v in step["versions"] if v["is_selected"])
        return {b["key"]: b["text"] for b in chosen["beats"]}

    async def edit_script(self, **parts: str) -> None:
        """Rouvre le Script, change des parties, puis revalide jusqu'au storyboard."""
        await self.user.ok("POST", f"{self.base}/steps/script/reopen")
        step = await self.user.ok("GET", f"{self.base}/script")
        chosen = next(v for v in step["versions"] if v["is_selected"])
        beats = [
            {
                **{k: b[k] for k in ("id", "key", "speaker_role", "direction")},
                "text": parts.get(b["key"], b["text"]),
            }
            for b in chosen["beats"]
        ]
        await self.user.ok("PUT", f"{self.base}/script/{chosen['id']}", {"beats": beats})
        await self.user.ok("POST", f"{self.base}/steps/script/validate")
        await self.open()

    async def open(self) -> None:
        """Ouvre l'étape sans refaire le Casting ni les Références, testés à part."""
        async with self.sessions() as db, db.begin():
            await db.execute(
                update(ProjectStepRow)
                .where(
                    ProjectStepRow.project_id == uuid.UUID(self.id),
                    ProjectStepRow.step.in_(["cast", "refs"]),
                )
                .values(status="done", validated_at=datetime.now(UTC))
            )

    async def prepare(self) -> Job:
        """Ouvre l'étape et fait préparer les vidéos."""
        await self.open()
        await self.user.ok("POST", f"{self.base}/shots/breakdown", {})
        return await self.job()

    async def step(self, key: str) -> Json:
        project = await self.user.ok("GET", self.base)
        return next(s for s in project["steps"] if s["key"] == key)


@pytest.fixture
async def board(aicha: User, worker: Tools, storage: FakeStorage, sessions: Any) -> Board:
    """Projet UGC dont les trois vidéos sont prêtes."""
    result = Board(aicha, await at_casting(aicha, worker, storage, "UGC Studio"), worker, sessions)
    await result.edit_script(Body=BODY)
    await result.prepare()
    return result


def texts(board: Json, part: str) -> str:
    return " ".join(s["text"] for s in board["shots"] if s["part"] == part and s["text"])


# ── Couper un texte ─────────────────────────────────────────────────────────


def test_couper_sans_perdre_un_mot() -> None:
    for count in range(1, 9):
        pieces = timeline.spread(BODY, [1.0] * count)
        assert len(pieces) == count and " ".join(pieces) == BODY
    # De préférence à la fin des phrases.
    assert all(p.endswith(".") for p in timeline.spread(BODY, [1.0] * 4))
    assert timeline.spread("Un deux", [1.0] * 4) == ["Un", "deux", "", ""]
    assert timeline.spread("", [1.0] * 2) == ["", ""]


def test_l_ia_ne_change_aucun_mot() -> None:
    original = "Salut — l’ami ! Ça va ?"
    # Ponctuation et majuscules : celles du script, même si l'IA les a perdues.
    assert breakdown.cut(original, ["salut", "l'ami ça va"]) == ["Salut —", "l’ami ! Ça va ?"]
    assert breakdown.cut(original, ["Salut", "", "l’ami ! Ça va ?"]) is not None
    for wrong in (["Salut l’ami"], ["Salut", "mon ami ! Ça va ?"], ["l’ami Salut", "Ça va"]):
        assert breakdown.cut(original, wrong) is None
    assert breakdown.cut("l’eau", ["l", "eau"]) is None  # un mot ne se coupe pas


def test_un_texte_modifie_garde_les_plans_intacts() -> None:
    old = ["Un deux.", "Trois quatre.", "Cinq six."]
    assert _share("Un deux. Trois neuf dix. Cinq six.", old) == [
        "Un deux.",
        "Trois neuf dix.",
        old[2],
    ]
    assert _share("Un deux. Trois quatre. Cinq sept.", old) == [*old[:2], "Cinq sept."]
    assert " ".join(_share("Tout est neuf ici maintenant", old)) == "Tout est neuf ici maintenant"
    assert _share("Un deux.", ["Un deux."]) == ["Un deux."]


def test_durees_acceptees() -> None:
    assert (nearest(None, 4), nearest([3, 5, 10], 4), nearest([3, 5, 10], 60)) == (4, 5, 10)
    assert (fitting([3, 5, 10], 4), fitting(None, 4)) == (5, 4)
    # Texte trop long pour une seule prise : la vidéo garde la durée du texte.
    assert fitting([3, 5], 9) == 9 and not fits([3, 5], 9) and fits([3, 5], 5) and fits(None, 90)
    assert (needed_s(""), needed_s("mot " * 13), needed_s("mot " * 14)) == (0, 5, 6)


def test_deroule_minute() -> None:
    moments = timeline.timed(["Elle entre", "Elle montre", "Elle sourit"], [2, 6, 2], 10)
    text = timeline.write(moments)
    assert text == "0 à 2 s : Elle entre\n2 à 8 s : Elle montre\n8 à 10 s : Elle sourit"
    assert timeline.read(text) == moments
    assert timeline.rescale(text, 5).splitlines()[-1] == "4 à 5 s : Elle sourit"
    assert timeline.rescale(timeline.rescale(text, 20), 10) == text
    # Plus de moments que de secondes : les derniers se rejoignent.
    assert timeline.rescale(text, 2) == "0 à 1 s : Elle entre\n1 à 2 s : Elle montre ; Elle sourit"
    # Écrit librement par le client : gardé tel quel.
    for free in ("Gros plan sur la main", "0 à 4 s : A\n2 à 6 s : B", "4 à 4 s : A"):
        assert timeline.read(free) == [] and timeline.rescale(free, 9) == free
    assert " ".join(timeline.speech(moments, BODY)) == BODY


def test_style_du_studio() -> None:
    """Chaque Studio donne l'image et le jeu ; le reste de son prompt vaut pour toute la pub."""
    for studio in CATALOG.studios:
        look = video_prompt.studio_look(studio.video_prompt)
        assert look and "Image : " in look, studio.name
        assert "Déroulé" not in look and "À éviter" not in look
    assert video_prompt.studio_look(None) is None


def _request(text: str = BODY, count: int = 1) -> Request:
    lines = [Line(uuid.uuid4(), ScriptPart.BODY, "host", text, None) for _ in range(count)]
    return Request(lines, {"host": "Créatrice"}, {"nom": "Sérum"}, "UGC Studio")


def test_une_video_par_replique_meme_longue() -> None:
    request = _request("mot " * 300, 3)
    plans = breakdown.simple(request)
    assert [p.beat_id for p in plans] == [x.beat_id for x in request.lines]
    assert all(p.text == request.lines[0].text for p in plans)


class Answers:
    """L'IA répond ces découpages, l'un après l'autre."""

    def __init__(self, *answers: Json) -> None:
        self.answers = list(answers)
        self.asked: list[Any] = []

    async def complete(self, messages: Any, schema: Any = None, **_: Any) -> Any:
        self.asked.append(messages)
        return LLMResult(schema.model_validate(self.answers.pop(0)), "stub", None)


def _answer(*pieces: str, role: str = "host", number: int = 1) -> Json:
    video = {
        "replique": number, "titre": "Titre", "camera": "Macro", "angle": "low",
        "personnages": [role], "produit_visible": True,
        "moments": [{"texte": p, "action": f"Action {n}"} for n, p in enumerate(pieces, 1)],
    }  # fmt: skip
    return {"videos": [video]}


def test_l_ia_sait_qui_joue_le_role() -> None:
    """Un homme peut tenir le rôle « Créatrice » : l'IA reçoit son nom, son genre et son âge."""
    known = replace(_request(), people={"host": {"nom": "Célestin", "genre": "homme", "age": 63}})
    for request, speaker in ((known, "Célestin"), (_request(), "Créatrice")):
        asked = breakdown.messages(request)[1].content
        demand = json.loads(asked.split("<demande>")[1].split("</demande>")[0])
        assert demand["personnages"] == [
            {"cle": "host", "role": "Créatrice", **request.people.get("host", {}), "tenue": None}
        ]
        assert demand["repliques"][0]["dite_par"] == speaker


async def test_reponse_fautive_l_ia_recommence_une_fois() -> None:
    text = "Un deux trois quatre cinq six sept huit. Neuf dix onze."
    llm = Answers(
        _answer("Un autre texte"),
        _answer("Un deux trois quatre cinq six sept huit.", "Neuf dix onze."),
    )
    written = await breakdown.write(llm, _request(text))  # type: ignore[arg-type]
    [plan] = written.plans
    assert (plan.text, plan.camera, plan.angle) == (text, "Macro", "low")
    # Les secondes viennent du nombre de mots de chaque moment.
    assert plan.prompt == "0 à 4 s : Action 1\n4 à 5 s : Action 2"
    assert "réplique 1" in llm.asked[1][-1].content
    # Le produit et le script sont des données, entre balises.
    assert "<demande>" in llm.asked[0][1].content and "Sérum" in llm.asked[0][1].content

    two = _answer(text)
    two["videos"] *= 2  # une réplique coupée en deux vidéos : refusé
    stubborn = Answers(two, _answer(text, role="inconnu"))
    with pytest.raises(ProviderFailed) as failed:
        await breakdown.write(stubborn, _request(text))  # type: ignore[arg-type]
    assert failed.value.code == "breakdown_rules"
    assert "une seule vidéo par réplique" in stubborn.asked[1][-1].content


# ── Préparation à la validation des Références ──────────────────────────────


async def test_du_decor_aux_trois_videos(
    aicha: User, worker: Tools, storage: FakeStorage, sessions: Any
) -> None:
    refs = await at_refs(aicha, worker, storage, sessions)
    board = Board(aicha, {"id": refs.project_id}, worker, sessions)
    # Valider le Script ou le Casting ne prépare rien : décor et tenue ne sont pas encore connus.
    assert (await board.read())["breakdown"]["job"] is None

    await refs.generate("product")
    await refs.approve("product")
    await refs.places()
    await refs.generate("sets/0", place=1)
    await refs.approve("set")
    # La tenue est proposée d'après le décor et le produit, gratuitement ; la fiche ne change que si
    # le client le demande.
    assert (await refs.read())["characters"][0]["suggested_outfit"] is None
    job = await aicha.ok("POST", f"{refs.base}/refs/outfits")
    assert job["credits_estimated"] == 0
    assert (await run(job, worker, sessions)).status == JobStatus.SUCCEEDED
    outfit = (await refs.read())["characters"][0]["suggested_outfit"]
    assert outfit and outfit != (await refs.read())["characters"][0]["outfit"]
    await refs.generate("character/host", outfit=outfit)
    assert (await refs.read())["characters"][0]["outfit"] == outfit
    await refs.approve("character")
    await refs.generate("scale")
    done = await refs.approve("scale")

    before = await available(aicha)
    await aicha.ok("POST", f"{refs.base}/steps/refs/validate")
    waiting = await board.read()
    assert waiting["breakdown"]["needed"] and waiting["breakdown"]["job"]["status"] == "pending"
    assert (waiting["breakdown"]["credits"], waiting["shots"]) == (1, [])
    assert waiting["estimate"]["total"] == 0
    finished = await board.job()
    assert finished.status == JobStatus.SUCCEEDED, finished.error_message
    assert await available(aicha) == before - 1

    step, script = await board.read(), await board.script()
    assert [s["part"] for s in step["shots"]] == ["Hook", "Body", "CTA"]
    assert {s["part"]: s["text"] for s in step["shots"]} == script
    # « Recommandé », sauf pour une vidéo de plus de 15 s, qu'il ne fait pas en une fois.
    for s in step["shots"]:
        assert s["model"]["name"] == (H3_MAX if s["duration_s"] <= 15 else PIXVERSE)
        assert not s["too_long"]
    assert all(s["duration_s"] >= 3 and s["needed_s"] <= s["duration_s"] for s in step["shots"])
    assert step["approved"] == 0 and step["quality"] == "480p"
    assert not step["breakdown"]["needed"] and not step["breakdown"]["outdated"]

    # Chaque prompt porte tout ce qui a été décidé avant : fiches, décor, tenue, taille, voix.
    place = done["sets"][0]["places"][1]["title"]
    for number, shot in enumerate(step["shots"], start=1):
        prompt = shot["full_prompt"]
        assert prompt.startswith(f"Vidéo {number} sur 3 ({shot['part']}) · Format : ")
        # Produit et taille ne sont joints que si on voit le produit.
        last = 4 if shot["shows_product"] else 2
        named = prompt.lower().replace("image ", "image")  # « Image 1 », « @image1 »
        assert "image1 = fiche du personnage" in named
        assert f"image{last} = fiche du décor" in named
        assert "celui de UGC Studio" in prompt and "bout de bras" not in prompt  # style interne
        assert "jamais une image de départ" in prompt and f"Décor : {place}" in prompt
        assert "Personnage : Célestin A., homme de 63 ans, même visage" in prompt
        assert "Zone de l’action : " in prompt and "Éclairage : " in prompt
        assert f"Tenue, identique du début à la fin : {outfit}." in prompt
        assert shot["voice"] and "voix enregistrée jointe (" in prompt
        assert f"{shot['voice']})" in prompt
        assert ("Continuité : " in prompt) == (number > 1)
        assert timeline.read(shot["prompt"])[-1].end == shot["duration_s"]
        spoken = [
            x.split("Texte dit : « ")[1][:-2] for x in prompt.splitlines() if "Texte dit" in x
        ]
        assert " ".join(spoken) == shot["text"]
    shown = next(s for s in step["shots"] if s["shows_product"])
    assert done["scale"]["sentence"] in shown["full_prompt"]

    # Revalider sans rien changer ne relance rien. Une fiche refaite après coup est signalée.
    await aicha.ok("POST", f"{refs.base}/steps/refs/reopen")
    await aicha.ok("POST", f"{refs.base}/steps/refs/validate")
    assert (await board.read())["shots"] == step["shots"]
    assert await available(aicha) == before - 1
    await aicha.ok("POST", f"{refs.base}/steps/refs/reopen")
    await refs.generate("sets/0", place=2)
    await refs.approve("set")
    changed = (await board.read())["breakdown"]
    assert changed["outdated"] and changed["on_validate"] and changed["videos"] == 3
    # Autre décor : l'ancienne proposition de tenue ne vaut plus.
    assert (await refs.read())["characters"][0]["suggested_outfit"] is None

    # Un plan approuvé n'est jamais remplacé sans le demander.
    async with sessions() as db, db.begin():
        first = update(Shot).where(Shot.position == 0)
        await db.execute(first.values(approved_at=datetime.now(UTC)))
    assert not (await board.read())["breakdown"]["on_validate"]
    await aicha.ok("POST", f"{refs.base}/steps/refs/validate")
    assert (await board.read())["breakdown"]["job"]["status"] == "succeeded"
    # Sinon, valider les Références refait les plans d'après le nouveau décor.
    async with sessions() as db, db.begin():
        await db.execute(update(Shot).values(approved_at=None))
    await aicha.ok("POST", f"{refs.base}/steps/refs/reopen")
    await aicha.ok("POST", f"{refs.base}/steps/refs/validate")
    assert (await board.job()).status == JobStatus.SUCCEEDED
    again = await board.read()
    assert [s["part"] for s in again["shots"]] == ["Hook", "Body", "CTA"]
    assert {s["id"] for s in again["shots"]}.isdisjoint(s["id"] for s in step["shots"])
    assert not again["breakdown"]["outdated"] and not again["breakdown"]["on_validate"]


async def test_l_ia_echoue_le_client_n_est_pas_bloque(
    aicha: User,
    worker: Tools,
    storage: FakeStorage,
    sessions: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    board = Board(aicha, await at_casting(aicha, worker, storage, "UGC Studio"), worker, sessions)
    path = f"{board.base}/shots/breakdown"
    assert await board.refused("POST", path, {}) == "step_locked"
    before = await available(aicha)
    await board.open()
    await aicha.ok("POST", path, {})

    async def broken(*_: Any, **__: Any) -> Any:
        raise ProviderFailed(code="panne", retryable=False, detail="panne")

    with monkeypatch.context() as patch:
        patch.setattr(FakeLLM, "complete", broken)
        failed = await board.job()
    assert failed.status == JobStatus.FAILED and "automatiquement" in (failed.error_message or "")
    assert await available(aicha) == before  # la réservation est rendue
    step = await board.read()
    script = await board.script()
    assert all(texts(step, part) == text for part, text in script.items())

    # « Refaire les plans » : après confirmation.
    assert await board.refused("POST", path, {}) == "shots_exist"
    await aicha.ok("POST", path, {"replace": True})
    assert await board.refused("POST", f"{board.base}/shots/approve-all") == "breakdown_running"
    assert (await board.job()).status == JobStatus.SUCCEEDED


async def test_script_change_pendant_la_preparation(
    aicha: User, worker: Tools, storage: FakeStorage, sessions: Any
) -> None:
    board = Board(aicha, await at_casting(aicha, worker, storage, "UGC Studio"), worker, sessions)
    await board.open()
    await aicha.ok("POST", f"{board.base}/shots/breakdown", {})
    async with sessions() as db, db.begin():
        await db.execute(update(ScriptBeat).values(text="Un tout autre texte."))
    # Lu après le changement : c'est le nouveau texte qui est préparé.
    assert (await board.job()).status == JobStatus.SUCCEEDED
    assert texts(await board.read(), "Hook") == "Un tout autre texte."


async def test_projet_arrive_sans_plans(board: Board) -> None:
    async with board.sessions() as db, db.begin():
        await db.execute(update(Job).values(status=JobStatus.SUCCEEDED))
        for shot in await db.scalars(select(Shot)):
            await db.delete(shot)
    assert (await board.read())["breakdown"]["needed"]
    assert await board.refused("POST", f"{board.base}/shots", {"after_position": 0})
    assert await board.refused("POST", f"{board.base}/steps/board/validate") == "step_incomplete"
    await board.user.ok("POST", f"{board.base}/shots/breakdown", {})
    assert (await board.job()).status == JobStatus.SUCCEEDED
    assert not (await board.read())["breakdown"]["needed"]


# ── Modifier les plans ──────────────────────────────────────────────────────


async def test_modifier_un_plan_change_la_replique(board: Board) -> None:
    step = await board.post("/approve-all")
    body = step["shots"][1]
    assert body["text"] == BODY
    changed = await board.patch(body, text="Un ami  m’a tout changé.", angle="low", camera="Macro")
    shot = changed["shots"][1]
    assert (shot["text"], shot["angle"], shot["camera"]) == (
        "Un ami m’a tout changé.",
        "low",
        "Macro",
    )
    assert not shot["approved"] and changed["approved"] == 2
    assert (await board.script())["Body"] == "Un ami m’a tout changé."
    # Le prompt suit : nouvelle phrase, rien de l'ancienne.
    assert "changé." in shot["full_prompt"] and "bleus" not in shot["full_prompt"]
    # Enregistrer sans rien changer garde l'approbation.
    same = await board.patch(step["shots"][0], title=step["shots"][0]["title"])
    assert same["shots"][0]["approved"]


async def test_modifier_le_script_change_les_plans(board: Board) -> None:
    before = (await board.post("/approve-all"))["shots"]
    await board.edit_script(Body=BODY.replace("légers et solides", "légers et vraiment solides"))
    after = await board.read()
    assert after["shots"][1]["text"] == (await board.script())["Body"]
    assert [s["id"] for s in after["shots"]] == [s["id"] for s in before]
    assert [s["approved"] for s in after["shots"]] == [True, False, True]

    # Bien plus long que ce que le modèle fait en une fois : toujours une seule vidéo, signalée.
    await board.edit_script(Body=f"{BODY} {BODY} {BODY}")
    longer = (await board.read())["shots"]
    assert [s["part"] for s in longer] == ["Hook", "Body", "CTA"]
    assert longer[1]["text"] == f"{BODY} {BODY} {BODY}"
    assert longer[1]["duration_s"] == longer[1]["needed_s"] > 15 and longer[1]["too_long"]
    assert timeline.read(longer[1]["prompt"])[-1].end == longer[1]["duration_s"]
    assert not longer[0]["too_long"]
    # À changer avant d'approuver : un modèle plus long, ou un texte plus court.
    assert await board.refused("POST", f"/shots/{longer[1]['id']}/approve") == "shot_too_long"
    await board.patch(longer[1], model_id=MODELS[PIXVERSE, "480p"])
    assert not (await board.read())["shots"][1]["too_long"]
    assert (await board.post("/approve-all"))["approved"] == 3


async def test_un_seul_plan_porte_le_hook(board: Board) -> None:
    hook = (await board.read())["shots"][0]
    assert await board.refused("PATCH", f"/shots/{hook['id']}", {"text": " "}) == "line_empty"
    assert await board.refused("DELETE", f"/shots/{hook['id']}") == "line_empty"
    assert (await board.read())["shots"][0] == hook


async def test_inserer_supprimer_reordonner(board: Board) -> None:
    first = await board.read()
    ids = [s["id"] for s in first["shots"]]
    added = await board.post("", {"after_position": 1})
    new = added["shots"][2]
    assert new["id"] not in ids and (new["text"], new["part"]) == ("", "Body")
    assert [s["id"] for s in added["shots"] if s["id"] != new["id"]] == ids
    assert added["estimate"]["video"] == first["estimate"]["video"] + new["credits"]
    assert "aucune parole" in new["full_prompt"] and new["voice"] is None
    assert (await board.script())["Body"] == BODY  # un plan muet ne change pas le script
    await board.patch(new, text="Et mes amis aussi.")
    assert (await board.script())["Body"] == f"{BODY} Et mes amis aussi."

    # L'ordre est gardé après rechargement, et le texte du Body suit l'ordre des plans.
    order = [s["id"] for s in added["shots"]]
    order[1], order[2] = order[2], order[1]
    await board.post("/reorder", {"ids": order})
    again = await board.read()
    assert [s["id"] for s in again["shots"]] == order
    assert (await board.script())["Body"] == f"Et mes amis aussi. {BODY}"
    # Un plan peut aussi passer devant une autre partie.
    await board.post("/reorder", {"ids": [order[-1], *order[:-1]]})
    assert (await board.read())["shots"][0]["part"] == "CTA"
    for wrong in (order[1:], [*order[1:], order[1]], [*order[1:], str(uuid.uuid4())]):
        assert (
            await board.refused("POST", f"{board.base}/shots/reorder", {"ids": wrong})
            == "shots_changed"
        )

    left = await board.user.ok("DELETE", f"/shots/{new['id']}")
    assert sorted(s["id"] for s in left["shots"]) == sorted(ids)
    assert (await board.script())["Body"] == BODY
    assert await board.refused("PATCH", f"/shots/{new['id']}", {"title": "X"}) == "shot_not_found"


async def test_dialogue_supprimer_une_replique_entiere(
    aicha: User, worker: Tools, storage: FakeStorage, sessions: Any
) -> None:
    project = await at_casting(aicha, worker, storage, "Podcast Studio")
    board = Board(aicha, project, worker, sessions)
    await board.prepare()
    step = await board.read()
    assert {s["speaker"] for s in step["shots"]} == {r["label"] for r in step["roles"]}
    async with sessions() as db:
        count = len(list(await db.scalars(select(ScriptBeat.id))))
    # Dialogue : une vidéo par réplique, chacune n'a qu'une voix.
    body = [s for s in step["shots"] if s["part"] == "Body"]
    script = await aicha.ok("GET", f"{board.base}/script")
    [lines] = [v["beats"] for v in script["versions"] if v["is_selected"]]
    assert [s["text"] for s in step["shots"]] == [b["text"] for b in lines] and len(body) > 1
    await aicha.ok("DELETE", f"/shots/{body[0]['id']}")
    async with sessions() as db:
        assert len(list(await db.scalars(select(ScriptBeat.id)))) == count - 1
    assert await board.refused("PATCH", f"/shots/{body[-1]['id']}", {"characters": ["zz"]}) == (
        "unknown_role"
    )


async def test_prompt_ecrit_par_l_application_ou_par_le_client(board: Board) -> None:
    shot = (await board.post("", {"after_position": 0}))["shots"][1]
    assert not shot["is_custom_prompt"] and "Nouveau plan" in shot["prompt"]
    mine = (await board.patch(shot, prompt="Gros plan sur la main"))["shots"][1]
    assert (mine["prompt"], mine["is_custom_prompt"]) == ("Gros plan sur la main", True)
    timed = (await board.patch(shot, prompt="0 à 1 s : Il entre\n1 à 6 s : Il sourit"))["shots"][1]
    assert timeline.read(timed["prompt"])[-1].end == timed["duration_s"]  # toute la vidéo
    back = (await board.patch(shot, prompt=None, characters=[], shows_product=False))["shots"][1]
    assert not back["is_custom_prompt"] and "sans personne" in back["prompt"]


# ── Modèles et prix ─────────────────────────────────────────────────────────


async def test_changer_de_modele_change_le_prix(board: Board) -> None:
    await board.user.ok("PATCH", board.base, {"video_quality": "720p"})
    step = await board.read()
    shot = step["shots"][0]
    changed = await board.patch(shot, model_id=MODELS[WAN, "720p"])
    new = changed["shots"][0]
    assert new["model"]["name"] == WAN and new["credits"] != shot["credits"]
    gap = new["credits"] - shot["credits"]
    assert changed["estimate"]["total"] == step["estimate"]["total"] + gap
    assert changed["estimate"] == await board.user.ok("GET", f"{board.base}/estimate")
    total = changed["estimate"]
    assert total["total"] == sum(total[k] for k in ("video", "voice", "lipsync", "assembly"))
    assert (total["lipsync"], total["assembly"]) == (0, 2) and total["voice"] >= 1
    assert total["video"] == sum(s["credits"] for s in changed["shots"])

    # MiniMax H3 ne fait pas moins de 5 s : la durée la plus proche, et on le dit.
    new = (await board.patch(new, duration_s=3))["shots"][0]
    longer = await board.patch(new, model_id=MODELS[H3, "720p"])
    assert longer["shots"][0]["duration_s"] == 5 and "5 s" in longer["notices"][0]
    # Durée demandée hors de ce que fait le modèle : pareil.
    capped = await board.patch(new, duration_s=40)
    assert capped["shots"][0]["duration_s"] == 15 and capped["notices"]


async def test_un_modele_pour_tous_les_plans(board: Board) -> None:
    await board.user.ok("PATCH", board.base, {"video_quality": "720p"})
    await board.post("/approve-all")
    step = await board.post("/model", {"model_id": MODELS[H3, "720p"]})
    assert {s["model"]["name"] for s in step["shots"]} == {H3}
    assert all(s["duration_s"] >= 5 for s in step["shots"])
    assert step["approved"] == 0
    # Les plans refaits plus tard le reprennent.
    await board.user.ok("POST", f"{board.base}/shots/breakdown", {"replace": True})
    await board.job()
    assert {s["model"]["name"] for s in (await board.read())["shots"]} == {H3}


async def test_modeles_refuses(board: Board) -> None:
    shot = (await board.read())["shots"][0]
    text_model = next(str(m.id) for m in CATALOG.models if m.kind == "llm")
    for model, code in (
        (MODELS[H3_MAX, "720p"], "model_quality"),
        (text_model, "model_unavailable"),
        (str(uuid.uuid4()), "model_unavailable"),
    ):
        assert await board.refused("PATCH", f"/shots/{shot['id']}", {"model_id": model}) == code
        path = f"{board.base}/shots/model"
        assert await board.refused("POST", path, {"model_id": model}) == code
    async with board.sessions() as db, db.begin():
        await db.execute(
            update(AiModel)
            .where(AiModel.id == uuid.UUID(MODELS[H3_MAX, "480p"]))
            .values(is_active=False)
        )
    # Retiré du catalogue : signalé, et à remplacer avant d'approuver.
    assert not (await board.read())["shots"][0]["model"]["is_available"]
    assert await board.refused("POST", f"/shots/{shot['id']}/approve") == "model_unavailable"


async def test_changer_la_qualite(board: Board) -> None:
    base = board.base
    first = await board.post("/approve-all")
    # Le même modèle existe en 720p : approbations gardées, prix recalculés.
    project = await board.user.ok("PATCH", base, {"video_quality": "720p"})
    assert project["notices"] == []
    step = await board.read()
    assert {(s["model"]["name"], s["approved"]) for s in step["shots"]} == {(H3_MAX, True)}
    assert step["quality"] == "720p"
    assert step["estimate"]["video"] > first["estimate"]["video"]

    # MiniMax H3 Max n'existe pas en 4K : un autre le remplace, signalé, à approuver. Le storyboard
    # validé se rouvre.
    await board.user.ok("POST", f"{base}/steps/board/validate")
    project = await board.user.ok("PATCH", base, {"video_quality": "4k"})
    replaced = f"{H3_MAX} n’existe pas en 4k : remplacé par {H3} "
    assert any(notice.startswith(replaced) for notice in project["notices"])
    step = await board.read()
    assert {s["model"]["name"] for s in step["shots"]} == {H3} and step["approved"] == 0
    assert all(s["model"]["is_available"] for s in step["shots"])
    assert (await board.step("board"))["status"] == "todo"

    # Le badge « Recommandé » passe avant le moins cher (PixVerse V7).
    await board.user.ok("PATCH", base, {"video_quality": "1080p"})
    assert {s["model"]["name"] for s in (await board.read())["shots"]} == {H3_MAX}

    async with board.sessions() as db, db.begin():
        await db.execute(update(Project).values(status="generating"))
    assert await board.refused("PATCH", base, {"video_quality": "720p"}) == "quality_locked"


# ── Approbation, copie et droits ────────────────────────────────────────────


async def test_valider_quand_tous_les_plans_sont_approuves(board: Board) -> None:
    validate = f"{board.base}/steps/board/validate"
    shots = (await board.read())["shots"]
    for number, shot in enumerate(shots, start=1):
        assert await board.refused("POST", validate) == "step_incomplete"
        step = await board.user.ok("POST", f"/shots/{shot['id']}/approve")
        assert step["approved"] == number
    await board.user.ok("POST", validate)
    # Validé : plus rien ne bouge sans rouvrir l'étape.
    assert await board.refused("PATCH", f"/shots/{shots[0]['id']}", {"title": "X"}) == "step_done"
    assert await board.refused("DELETE", f"/shots/{shots[1]['id']}") == "step_done"


async def test_dupliquer_copie_les_plans(board: Board) -> None:
    source = await board.post("/approve-all")
    copy = await board.user.ok("POST", f"{board.base}/duplicate")
    twin = Board(board.user, copy, board.worker, board.sessions)
    copied = await twin.read()
    assert [s["text"] for s in copied["shots"]] == [s["text"] for s in source["shots"]]
    assert copied["approved"] == len(source["shots"])
    assert not {s["id"] for s in copied["shots"]} & {s["id"] for s in source["shots"]}
    # Indépendants : modifier la copie ne touche pas l'original.
    await twin.patch(copied["shots"][0], text="Une autre accroche")
    assert (await board.script())["Hook"] != "Une autre accroche"


async def test_plans_invisibles_depuis_un_autre_espace(board: Board, kofi: User) -> None:
    shot = (await board.read())["shots"][0]
    for method, path, body in (
        ("GET", f"{board.base}/shots", None),
        ("GET", f"{board.base}/estimate", None),
        ("PATCH", f"/shots/{shot['id']}", {"title": "X"}),
        ("DELETE", f"/shots/{shot['id']}", None),
        ("POST", f"/shots/{shot['id']}/approve", {}),
        ("POST", f"{board.base}/shots/approve-all", {}),
    ):
        assert (await kofi.call(method, path, body)).status_code == 404, path
