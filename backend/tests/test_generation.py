# ruff: noqa: F401, F811
"""Étape Génération : voix puis vidéo de chaque plan, budget, échecs, essais et validation.

Les fixtures viennent de test_casting.py. Sans fournisseur réel : FakeVideoProvider et
FakeTTSProvider, dont on note les demandes (chacune serait payée).
"""

import asyncio
import io
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from itertools import pairwise
from typing import Any

import av
import pytest
from sqlalchemy import func, select, update

from app.modules.ai_gateway.aggregators import load_aggregators
from app.modules.ai_gateway.errors import ProviderError, ProviderFailed, ProviderTimeout
from app.modules.ai_gateway.fake import FakeTTSProvider, FakeVideoProvider, sample_voice
from app.modules.ai_gateway.http import translate
from app.modules.ai_gateway.interfaces import JobStatus as AiStatus
from app.modules.ai_gateway.interfaces import MediaRef, ProviderJob
from app.modules.casting.rules import RefKind
from app.modules.creative.models import ScriptBeat
from app.modules.credits.models import CreditAccount
from app.modules.generation import handlers
from app.modules.generation.models import ShotGeneration
from app.modules.generation.rules import (
    MAX_PARALLEL,
    VIDEO_JOB,
    VOICE_MIN_S,
    Word,
    moved,
    seconds_for,
    speed_for,
)
from app.modules.jobs.models import Job
from app.modules.jobs.rules import JobStatus
from app.modules.jobs.runner import Tools, execute
from app.modules.media.models import Media
from app.modules.media.probe import av_metadata
from app.modules.media.rules import MediaKind
from app.modules.media.sound import lengthened, quickened, trimmed
from app.modules.projects.models import Project
from app.modules.storyboard import video_prompt
from app.modules.storyboard.models import Shot
from tests.test_casting import (
    Json,
    aicha,
    available,
    client,
    kofi,
    run,
    storage,
    worker,
)
from tests.test_media import FakeStorage
from tests.test_products import User
from tests.test_references import at_refs
from tests.test_storyboard import H3_MAX, MODELS, WAN, Board


class Calls:
    """Ce que reçoivent les fournisseurs de voix et de vidéo."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.videos: list[Json] = []
        self.voices: list[Json] = []
        self.voice_s: float | None = None
        self.error: Exception | None = None
        film, say = FakeVideoProvider.generate, FakeTTSProvider.generate

        async def video(
            provider: Any, prompt: str, refs: Any = (), voice: Any = None, **options: Any
        ) -> Any:
            self.videos.append({"prompt": prompt, "refs": refs, "voice": voice, **options})
            if self.error:
                raise self.error
            return await film(provider, prompt, refs, voice, **options)

        async def speech(provider: Any, text: str, voice: str, **options: Any) -> Any:
            self.voices.append({"text": text, "voice": voice, **options})
            if self.voice_s is None:
                return await say(provider, text, voice, **options)
            return await provider._start(index=1, seconds=self.voice_s)

        monkeypatch.setattr(FakeVideoProvider, "generate", video)
        monkeypatch.setattr(FakeTTSProvider, "generate", speech)


class Film(Board):
    """L'étape Génération d'un projet, pilotée par l'API."""

    async def step_gen(self) -> Json:
        step: Json = await self.user.ok("GET", f"{self.base}/generation")
        return step

    async def launch(self) -> Json:
        step: Json = await self.user.ok("POST", f"{self.base}/generate")
        return step

    async def regenerate(self, shot: Json, **body: Any) -> Json:
        step: Json = await self.user.ok("POST", f"/shots/{shot['id']}/regenerate", body)
        return step

    async def finish(self, step: Json) -> list[Job]:
        """Exécute jusqu'au bout les jobs en cours de cette étape."""
        waiting = [s["job"] for s in step["shots"] if s["state"] in ("pending", "running")]
        return [await run(job, self.worker, self.sessions) for job in waiting]

    async def status(self) -> str:
        async with self.sessions() as db:
            status = await db.scalar(select(Project.status).where(Project.id == uuid.UUID(self.id)))
        return str(status)


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> Calls:
    return Calls(monkeypatch)


@pytest.fixture
async def film(
    aicha: User, worker: Tools, storage: FakeStorage, sessions: Any, calls: Calls
) -> Film:
    """Projet UGC : quatre fiches approuvées, trois plans courts approuvés, storyboard validé. On
    voit le produit dans le Body seulement ; la dernière phrase est dite en voix off."""
    refs = await at_refs(aicha, worker, storage, sessions)
    await refs.generate("product")
    await refs.places()
    await refs.generate("sets/0", place=1)
    for kind in ("character", "product", "set"):
        await refs.approve(kind)
    await refs.generate("scale")
    await refs.approve("scale")
    result = Film(aicha, {"id": refs.project_id}, worker, sessions)
    await result.edit_script(Hook="Stop aux bleus.", Body="Ils sont légers.", CTA="Essayez-les.")
    await aicha.ok("POST", f"{result.base}/shots/breakdown", {})
    assert (await result.job()).status == JobStatus.SUCCEEDED
    hook, body, cta = (await result.read())["shots"]
    await result.patch(hook, characters=["host"], shows_product=False, duration_s=3)
    await result.patch(body, characters=["host"], shows_product=True, duration_s=4)
    await result.patch(cta, characters=[], shows_product=True, duration_s=3)
    await result.post("/approve-all")
    await aicha.ok("POST", f"{result.base}/steps/board/validate")
    calls.videos.clear()
    calls.voices.clear()
    return result


# ── Sans base ───────────────────────────────────────────────────────────────


def test_voix_completee_par_du_silence() -> None:
    sound = lengthened(sample_voice(1, 1.2), VOICE_MIN_S)
    assert av_metadata(io.BytesIO(sound), MediaKind.AUDIO).duration_ms == 3000
    longer = lengthened(sample_voice(1, 4), VOICE_MIN_S)
    duration = av_metadata(io.BytesIO(longer), MediaKind.AUDIO).duration_ms
    assert duration == pytest.approx(4000, abs=50)


def _seconds(sound: bytes) -> float:
    return (av_metadata(io.BytesIO(sound), MediaKind.AUDIO).duration_ms or 0) / 1000


def test_voix_ajustee_au_plan() -> None:
    """12,4 s pour un plan de 12 s : dite un peu plus vite, entière."""
    assert speed_for(12.1, 12) == 1
    speed = speed_for(12.4, 12)
    assert speed and 1.03 < speed < 1.04
    assert 11.8 < _seconds(quickened(sample_voice(1, 12.4), speed)) <= 12
    assert speed_for(13.7, 12) and speed_for(14, 12) is None  # au-delà de 15 %, cela s'entend
    assert seconds_for(14.1) == 14 and seconds_for(14.4) == 15
    # Le silence autour de la voix ne compte pas.
    sound, seconds, cut_s = trimmed(lengthened(sample_voice(1, 3), 5))
    assert cut_s < 0.1
    assert seconds == pytest.approx(3, abs=0.1) and _seconds(sound) == pytest.approx(
        seconds, abs=0.01
    )


def test_mots_deplaces_avec_la_voix() -> None:
    """Silence du début coupé, ou voix accélérée : chaque mot garde son moment."""
    words = [
        Word(text="Salut", start_ms=300, end_ms=800),
        Word(text="Ama", start_ms=800, end_ms=1400),
    ]
    assert [(w["start_ms"], w["end_ms"]) for w in moved(words, cut_s=0.35)] == [
        (0, 450),
        (450, 1050),
    ]
    assert [(w["start_ms"], w["end_ms"]) for w in moved(words, speed=1.1)] == [
        (273, 727),
        (727, 1273),
    ]


def test_fiches_utiles_au_plan() -> None:
    sheets = [
        video_prompt.Reference(RefKind.CHARACTER, "Ama", uuid.uuid4(), "h1"),
        video_prompt.Reference(RefKind.CHARACTER, "Kofi", uuid.uuid4(), "h2"),
        video_prompt.Reference(RefKind.PRODUCT, "Sérum", uuid.uuid4()),
        video_prompt.Reference(RefKind.SCALE, "15 cm", uuid.uuid4()),
        video_prompt.Reference(RefKind.SET, "Salon", uuid.uuid4()),
    ]
    scene = video_prompt.Scene("9:16", None, sheets, [], None, None, None, None, None, None)
    video = video_prompt.Video(
        "Hook", "Salut", "Elle parle", 4, "Macro", ["h2"], False, "h2", "Tony"
    )
    assert [r.label for r in video_prompt.joined(scene, video)] == ["Kofi", "Salon"]
    names = video_prompt.Names("@Image{n}", "@Audio1")
    prompt = video_prompt.full(scene, video, number=1, count=1, previous=None, names=names)
    assert "@Image1 = fiche du personnage Kofi" in prompt and "@Image3" not in prompt
    assert "jointe (@Audio1, Tony)" in prompt and "« Salut »" in prompt


class BusyVoice(FakeTTSProvider):
    """Refuse les premières demandes : une autre voix est en cours."""

    def __init__(self, *errors: ProviderError) -> None:
        self.errors, self.asked = list(errors), 0

    async def generate(self, text: str, voice: str, **_: Any) -> ProviderJob:
        self.asked += 1
        if self.errors:
            raise self.errors.pop(0)
        return ProviderJob("essai", "essai", "1", AiStatus.SUCCEEDED, datetime.now(UTC))


async def test_voix_deja_en_cours_redemandee(monkeypatch: pytest.MonkeyPatch) -> None:
    """ElevenLabs refuse (409 already_running) une voix qui lit déjà un autre plan."""
    monkeypatch.setattr(handlers, "VOICE_WAITS_S", (0, 0))
    errors = load_aggregators()["elevenlabs"].errors
    busy = [translate(409, ["already_running"], errors) for _ in range(2)]
    assert all(e.retryable for e in busy)
    voice = BusyVoice(*busy)
    assert (await handlers._ask(voice, "Salut", "v1")).is_done and voice.asked == 3

    # Sans réponse, elle a peut-être été payée ; refusée pour de bon, insister ne sert à rien.
    for error in (ProviderTimeout(), translate(400, ["text_too_long"], errors)):
        voice = BusyVoice(error)
        with pytest.raises(type(error)):
            await handlers._ask(voice, "Salut", "v1")
        assert voice.asked == 1


# ── Parcours complet ────────────────────────────────────────────────────────


async def test_trois_videos_jusqu_a_la_validation(film: Film, calls: Calls) -> None:
    before = await film.step_gen()
    assert [s["state"] for s in before["shots"]] == ["ready"] * 3
    assert (before["done"], before["to_launch"], before["spent"]) == (0, 3, 0)
    assert before["budget"] == sum(s["credits"] for s in before["shots"])
    assert all(s["voice_credits"] >= 1 and s["problem"] is None for s in before["shots"])
    assert [s["voice_over"] for s in before["shots"]] == [False, False, True]
    assert all(s["poster_url"] for s in before["shots"])
    # Le même prix qu'au Storyboard, hors montage.
    estimate = (await film.read())["estimate"]
    assert before["budget"] == estimate["video"] + estimate["voice"]

    credits = await available(film.user)
    started = await film.launch()
    assert [s["state"] for s in started["shots"]] == ["pending"] * 3
    assert started["to_launch"] == 0 and await film.status() == "generating"
    assert await available(film.user) == credits - before["budget"]  # réservé
    # Pendant la génération : rien ne peut changer sous elle.
    assert await film.refused("POST", f"{film.base}/generate") == "nothing_to_launch"
    reopen = f"{film.base}/steps/board/reopen"
    assert await film.refused("POST", reopen) == "generation_running"
    assert await film.refused("PATCH", film.base, {"video_quality": "720p"}) == "quality_locked"
    hook = started["shots"][0]
    path = f"/shots/{hook['id']}/regenerate"
    assert await film.refused("POST", path, {}) == "generation_running"

    done = await film.finish(started)
    assert [j.status for j in done] == [JobStatus.SUCCEEDED] * 3, done[0].error_message
    step = await film.step_gen()
    assert [s["state"] for s in step["shots"]] == ["done"] * 3
    assert (step["done"], step["spent"]) == (3, before["budget"])
    assert await available(film.user) == credits - before["budget"]
    # L'étape se valide seule.
    assert (await film.step("gen"))["status"] == "done" and await film.status() == "in_progress"

    first, second, third = calls.videos
    # Produit et taille joints seulement là où on voit le produit ; aucun personnage dans le CTA.
    assert [len(c["refs"]) for c in calls.videos] == [2, 4, 3]
    assert "fiche du produit" not in first["prompt"] and "fiche du produit" in second["prompt"]
    assert "fiche du personnage" not in third["prompt"]
    assert (first["resolution"], first["ratio"], first["duration_s"]) == ("480p", "9:16", 3)
    # Voix jointe quand on voit parler ; voix off : enregistrée, mais posée au montage.
    assert first["voice"].seconds >= VOICE_MIN_S and second["voice"] is not None
    assert third["voice"] is None and "aucune parole" in third["prompt"]
    assert "Essayez-les" not in third["prompt"] and "Stop aux bleus." in first["prompt"]
    assert [v["text"] for v in calls.voices] == [
        "Stop aux bleus.",
        "Ils sont légers.",
        "Essayez-les.",
    ]
    async with film.sessions() as db:
        rows = list(await db.scalars(select(ShotGeneration)))
        assert all(r.is_selected and r.voice_media_id and r.video_media_id for r in rows)
        video = await db.get_one(Media, uuid.UUID(step["shots"][0]["attempts"][0]["media_id"]))
    assert (video.kind, video.duration_ms) == ("video", pytest.approx(3000, abs=100))
    # Ni nos prompts ni nos coûts ne sortent.
    assert "prompt" not in str(step) and "usd" not in str(step)


async def test_cta_en_voix_off_dit_par_le_talent_visible(film: Film, calls: Calls) -> None:
    """Script en voix off, mais on voit le talent : il parle. Une vidéo déjà faite muette est à
    refaire, sans repayer la voix ; les autres restent."""
    await film.finish(await film.launch())
    async with film.sessions() as db, db.begin():
        cta = await db.get_one(Shot, uuid.UUID((await film.step_gen())["shots"][2]["id"]))
        row = await db.scalar(select(ShotGeneration).where(ShotGeneration.shot_id == cta.id))
        beat = await db.get_one(ScriptBeat, cta.beat_id)
        assert row is not None
        beat.speaker_role, cta.characters = None, ["host"]
    step = await film.step_gen()
    assert [s["state"] for s in step["shots"]] == ["done", "done", "outdated"]
    assert (step["shots"][2]["voice_over"], step["shots"][2]["voice_credits"]) == (False, 0)

    voices = len(calls.voices)
    [job] = await film.finish(await film.launch())
    assert job.status == JobStatus.SUCCEEDED, job.error_message
    sent = calls.videos[-1]
    assert sent["voice"] is not None and "« Essayez-les. »" in sent["prompt"]
    assert "aucune parole" not in sent["prompt"] and len(calls.voices) == voices
    assert [s["state"] for s in (await film.step_gen())["shots"]] == ["done"] * 3

    # Vidéo muette d'avant cette règle : rien d'autre n'a changé, elle est à refaire.
    async with film.sessions() as db, db.begin():
        old = await db.get_one(Job, job.id)
        old.input = old.input | {"voice": old.input["voice"] | {"on_screen": False}}
    states = [s["state"] for s in (await film.step_gen())["shots"]]
    assert states == ["done", "done", "outdated"]


async def test_solde_insuffisant_rien_ne_part(film: Film, calls: Calls) -> None:
    budget = (await film.step_gen())["budget"]
    async with film.sessions() as db, db.begin():
        await db.execute(update(CreditAccount).values(balance=budget - 1))
    response = await film.user.call("POST", f"{film.base}/generate")
    assert response.status_code == 402
    async with film.sessions() as db:
        assert await db.scalar(select(func.count()).select_from(ShotGeneration)) == 0
        assert not await db.scalar(select(Job.id).where(Job.kind == VIDEO_JOB))
    assert await film.status() == "in_progress" and not calls.voices


# ── Échecs ──────────────────────────────────────────────────────────────────


async def test_echec_gratuit_puis_relance_du_seul_plan(film: Film, calls: Calls) -> None:
    credits = await available(film.user)
    started = await film.launch()
    jobs = [s["job"] for s in started["shots"]]
    calls.error = ProviderFailed("Contenu refusé.", retryable=False)
    failed = await run(jobs[0], film.worker, film.sessions)
    assert (failed.status, failed.credits_charged) == (JobStatus.FAILED, 0)
    calls.error = None
    for job in jobs[1:]:
        assert (await run(job, film.worker, film.sessions)).status == JobStatus.SUCCEEDED

    step = await film.step_gen()
    assert [s["state"] for s in step["shots"]] == ["failed", "done", "done"]
    assert step["shots"][0]["job"]["error_message"] == "Contenu refusé."
    assert await available(film.user) == credits - step["spent"]
    assert (await film.step("gen"))["status"] == "todo" and await film.status() == "in_progress"

    # La voix est déjà enregistrée : ni redite, ni facturée.
    assert step["shots"][0]["voice_credits"] == 0 and step["to_launch"] == 1
    again = await film.regenerate(step["shots"][0])
    assert [s["state"] for s in again["shots"]] == ["pending", "done", "done"]
    [job] = await film.finish(again)
    assert job.status == JobStatus.SUCCEEDED
    assert job.credits_charged == step["shots"][0]["credits"]
    assert len(calls.voices) == 3
    assert (await film.step("gen"))["status"] == "done"


async def test_mots_de_la_voix_gardes_et_repris(film: Film, calls: Calls) -> None:
    [job, *_] = await film.finish(await film.launch())
    assert job.output is not None
    words = job.output["words"]
    assert [w["text"] for w in words] == ["Stop", "aux", "bleus."]
    assert all(a["end_ms"] <= b["start_ms"] for a, b in pairwise(words))
    # Image refaite avec la même voix : rien à repayer, les mots suivent.
    [again] = await film.finish(await film.regenerate((await film.step_gen())["shots"][0]))
    assert again.output is not None and again.output["words"] == words
    assert len(calls.voices) == 3


async def test_voix_un_peu_longue_ajustee_sans_la_repayer(film: Film, calls: Calls) -> None:
    started = await film.launch()
    calls.voice_s = 4.4  # pour un plan de 4 s
    job = await run(started["shots"][1]["job"], film.worker, film.sessions)
    assert job.status == JobStatus.SUCCEEDED, job.error_message
    assert job.credits_charged == started["shots"][1]["job"]["credits_estimated"]
    assert len(calls.voices) == 1 and 3.8 < calls.videos[0]["voice"].seconds <= 4


async def test_voix_trop_longue_gardee_puis_plan_allonge(film: Film, calls: Calls) -> None:
    started = await film.launch()
    calls.voice_s = 5  # pour un plan de 3 s
    job = await run(started["shots"][0]["job"], film.worker, film.sessions)
    assert (job.status, job.error_code) == (JobStatus.FAILED, "voice_too_long")
    assert "pour 3 s au plus" in (job.error_message or "") and not calls.videos
    for shot in started["shots"][1:]:
        calls.voice_s = None
        await run(shot["job"], film.worker, film.sessions)

    step = await film.step_gen()
    hook = step["shots"][0]
    assert hook["needed_s"] == 5 and "il lui faut 5 s" in hook["problem"]
    assert await film.refused("POST", f"{film.base}/generate") == "shot_not_ready"
    path = f"/shots/{hook['id']}/regenerate"
    assert await film.refused("POST", path, {"duration_s": 9}) == "duration_not_needed"

    credits = await available(film.user)
    again = await film.regenerate(hook, duration_s=5)
    assert (again["shots"][0]["duration_s"], again["shots"][0]["needed_s"]) == (5, None)
    [job] = await film.finish(again)
    assert job.status == JobStatus.SUCCEEDED, job.error_message
    # Prix des 5 s, sans la voix : celle de la première fois sert.
    assert len(calls.voices) == 3 and calls.videos[-1]["duration_s"] == 5
    assert await available(film.user) == credits - job.credits_charged
    assert job.credits_charged > hook["credits"] - 1
    # Plan toujours approuvé, autres vidéos gardées : l'étape est finie.
    assert (await film.read())["approved"] == 3
    assert (await film.step("gen"))["status"] == "done"


async def test_panne_passagere_ne_repaie_pas_la_voix(film: Film, calls: Calls) -> None:
    job_id = uuid.UUID((await film.launch())["shots"][0]["job"]["id"])
    calls.error = ProviderFailed()
    await execute(job_id, film.worker)
    async with film.sessions() as db:
        job = await db.get_one(Job, job_id)
    assert job.status == JobStatus.RUNNING and len(calls.voices) == 1  # nouvel essai prévu
    calls.error = None
    async with film.sessions() as db, db.begin():
        await db.execute(update(Job).values(next_run_at=datetime.now(UTC)).where(Job.id == job_id))
    assert (await run({"id": str(job_id)}, film.worker, film.sessions)).status == "succeeded"
    assert len(calls.voices) == 1 and len(calls.videos) == 2


# ── Régénérer et choisir ────────────────────────────────────────────────────


async def test_regenerer_avec_un_autre_modele_et_revenir(film: Film, calls: Calls) -> None:
    await film.finish(await film.launch())
    hook = (await film.step_gen())["shots"][0]
    path = f"/shots/{hook['id']}/regenerate"
    assert await film.refused("POST", path, {"model_id": MODELS[WAN, "720p"]}) == "model_quality"
    # 5 s au moins avec MiniMax H3 : la vidéo et son prix suivent.
    step = await film.regenerate(hook, model_id=MODELS["MiniMax H3", "480p"])
    [job] = await film.finish(step)
    assert job.status == JobStatus.SUCCEEDED and calls.videos[-1]["duration_s"] == 5
    assert len(calls.voices) == 3

    step = await film.step_gen()
    new, old = step["shots"][0]["attempts"]
    assert (new["attempt"], new["model"]["name"], new["is_selected"]) == (2, "MiniMax H3", True)
    assert (old["attempt"], old["model"]["name"], old["is_selected"]) == (1, H3_MAX, False)
    assert new["credits"] == job.credits_charged and new["duration_s"] == 5
    back = await film.user.ok("POST", f"/shots/{hook['id']}/generations/{old['id']}/select")
    assert [a["is_selected"] for a in back["shots"][0]["attempts"]] == [False, True]
    missing = f"/shots/{hook['id']}/generations/{uuid.uuid4()}/select"
    assert await film.refused("POST", missing) == "attempt_not_found"


async def test_plan_modifie_sa_video_n_est_plus_a_jour(film: Film, calls: Calls) -> None:
    await film.finish(await film.launch())
    await film.user.ok("POST", f"{film.base}/steps/board/reopen")
    assert (await film.step("gen"))["status"] == "todo"
    assert await film.refused("POST", f"{film.base}/generate") == "step_locked"
    # Revalidé sans rien changer : les vidéos sont toujours bonnes, l'étape se termine seule.
    await film.user.ok("POST", f"{film.base}/steps/board/validate")
    assert (await film.step("gen"))["status"] == "done"

    await film.user.ok("POST", f"{film.base}/steps/board/reopen")
    body = (await film.read())["shots"][1]
    await film.patch(body, text="Ils sont très légers.")
    await film.post("/approve-all")
    await film.user.ok("POST", f"{film.base}/steps/board/validate")
    step = await film.step_gen()
    assert [s["state"] for s in step["shots"]] == ["done", "outdated", "done"]
    assert (await film.step("gen"))["status"] == "todo" and step["to_launch"] == 1
    validate = f"{film.base}/steps/gen/validate"
    assert await film.refused("POST", validate) == "step_incomplete"
    old = step["shots"][1]["attempts"][0]
    select_old = f"/shots/{body['id']}/generations/{old['id']}/select"
    assert old["outdated"] and await film.refused("POST", select_old) == "attempt_outdated"
    [job] = await film.finish(await film.launch())
    assert job.status == JobStatus.SUCCEEDED and calls.voices[-1]["text"] == "Ils sont très légers."
    assert (await film.step("gen"))["status"] == "done"

    # La copie d'un projet garde le storyboard, pas les vidéos.
    copy = await film.user.ok("POST", f"{film.base}/duplicate")
    statuses = {s["key"]: s["status"] for s in copy["steps"]}
    assert (statuses["board"], statuses["gen"]) == ("done", "todo")
    twin = await film.user.ok("GET", f"/projects/{copy['id']}/generation")
    assert [s["state"] for s in twin["shots"]] == ["ready"] * 3


# ── Limites et droits ───────────────────────────────────────────────────────


async def test_problemes_dits_avant_de_lancer(film: Film, calls: Calls) -> None:
    hook = (await film.step_gen())["shots"][0]
    async with film.sessions() as db, db.begin():
        await db.execute(update(Shot).where(Shot.id == uuid.UUID(hook["id"])).values(duration_s=40))
    step = await film.step_gen()
    assert "s’arrête à 15 s" in step["shots"][0]["problem"]
    assert await film.refused("POST", f"{film.base}/generate") == "shot_not_ready"
    assert not calls.voices and await film.status() == "in_progress"


async def test_six_videos_a_la_fois_par_projet(film: Film, calls: Calls) -> None:
    started = await film.launch()
    async with film.sessions() as db, db.begin():
        model = await db.scalar(select(Shot.model_id).limit(1))
        workspace = await db.scalar(
            select(Project.workspace_id).where(Project.id == uuid.UUID(film.id))
        )
        db.add_all(
            Job(
                kind=VIDEO_JOB,
                status=JobStatus.RUNNING,
                workspace_id=workspace,
                project_id=uuid.UUID(film.id),
                model_id=model,
                next_run_at=datetime.now(UTC),
            )
            for _ in range(MAX_PARALLEL - 1)
        )
    ids = [uuid.UUID(s["job"]["id"]) for s in started["shots"]]
    await asyncio.gather(*(execute(i, film.worker) for i in ids))
    async with film.sessions() as db:
        states = [(await db.get_one(Job, i)).status for i in ids]
    assert sorted(states) == ["pending", "pending", "running"]


async def test_generation_invisible_depuis_un_autre_espace(film: Film, kofi: User) -> None:
    hook = (await film.step_gen())["shots"][0]
    for method, path in (
        ("GET", f"{film.base}/generation"),
        ("POST", f"{film.base}/generate"),
        ("POST", f"/shots/{hook['id']}/regenerate"),
        ("POST", f"/shots/{hook['id']}/generations/{uuid.uuid4()}/select"),
    ):
        body: Json | None = {} if path.endswith("regenerate") else None
        assert (await kofi.call(method, path, body)).status_code == 404
