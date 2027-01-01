"""Images, vidéos et voix par n'importe quel agrégateur décrit dans aggregators/*.yaml."""

import base64
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import quote

import httpx

from app.core.errors import AppError
from app.modules.ai_gateway.aggregators import Aggregator, Jobs, ModelSpec, Timings, placeholders
from app.modules.ai_gateway.errors import ProviderError, ProviderFailed, ProviderInvalidInput
from app.modules.ai_gateway.http import AggregatorClient, error_types, first, pick, render, same
from app.modules.ai_gateway.interfaces import (
    Download,
    ImageProvider,
    JobProvider,
    JobStatus,
    MediaRef,
    ProviderJob,
    SpokenWord,
    TTSProvider,
    VideoProvider,
    failed,
    logger,
)
from app.modules.media.rules import MediaKind
from app.modules.media.service import download_file

# Demandes que l'on refuse si le modèle ne les gère pas, au lieu de les ignorer en silence.
_UNSUPPORTED = {
    "images": "Ce modèle n’accepte pas d’image de référence.",
    "resolution": "Ce modèle ne permet pas de choisir la résolution.",
    "audio": "Ce modèle n’accepte pas de voix enregistrée.",
    "n": "Ce modèle produit une seule image à la fois.",
}


def choose(spec: ModelSpec, variables: dict[str, Any]) -> dict[str, Any]:
    """Traduit nos valeurs en celles de l'agrégateur ; refuse celles que le modèle n'a pas."""
    chosen = dict(variables)
    for name, options in spec.values.items():
        value = variables[name]
        if value is None and name == "resolution":
            value = next(iter(options))
        if value is None:
            continue
        table = options if isinstance(options, dict) else dict(zip(options, options, strict=True))
        match = {str(ours): theirs for ours, theirs in table.items()}
        if str(value) not in match:
            raise ProviderInvalidInput(
                f"« {value} » n’est pas possible avec ce modèle. Choix : {', '.join(match)}."
            )
        chosen[name] = match[str(value)]
    return chosen


class HttpMediaProvider(JobProvider):
    def __init__(
        self, aggregator: Aggregator, model: str, key: str, webhook_url: str | None = None
    ) -> None:
        if aggregator.jobs is None:
            raise ValueError(f"{aggregator.name} : section jobs absente")
        self.name = aggregator.name
        self.model = model
        self.spec = aggregator.models[model]
        self.jobs: Jobs = aggregator.jobs
        self.client = AggregatorClient(aggregator, key)
        self.webhook_url = webhook_url
        if webhook_url:
            self.poll_s = 60

    # ── Dépôt ──

    async def _generate(self, variables: dict[str, Any]) -> ProviderJob:
        async def submit() -> ProviderJob:
            spec, body, extra = self.spec, self.spec.body, self.spec.vars
            if variables["images"] and spec.with_images:
                body, extra = spec.with_images.body, extra | spec.with_images.vars
            used = {*placeholders(body), *placeholders(extra), *spec.values}
            self._check_supported(variables, used)
            if spec.max_images and len(variables["images"] or []) > spec.max_images:
                raise ProviderInvalidInput(f"{spec.max_images} images de référence au plus.")
            values = choose(spec, variables)
            for name in ("images", "audios"):
                if values[name]:
                    files = [await self._file(url) for url in values[name]]
                    values[name] = self._items(name, files)
            if values["audio"]:
                values["audio"] = await self._file(values["audio"])
            values |= {"model": self.model, "webhook_url": self.webhook_url}
            values |= render(extra, values)
            response = await self.client.send(
                "POST",
                render(self.jobs.url, values),
                json=render(body, values),
                query=render(self.jobs.query, values),
                headers=self.jobs.headers,
                repeatable=False,
            )
            job = ProviderJob(
                provider=self.name,
                endpoint=self.model,
                provider_job_id="",
                status=JobStatus.QUEUED,
                created_at=datetime.now(UTC),
                planned_cost=self._planned_cost(variables),
            )
            answer = self.client.read(response)
            if self.jobs.status is None:
                return self._finish(job, answer, response)
            job_id = first(answer, self.jobs.id)
            if job_id is None:  # acceptée, mais impossible à suivre : ne pas la refaire
                raise ProviderFailed(retryable=False, detail="identifiant de demande absent")
            return replace(job, provider_job_id=str(job_id))

        return await self._submit(self.model, submit)

    def _check_supported(self, variables: dict[str, Any], used: set[str]) -> None:
        # La voix part sous l'un ou l'autre nom.
        used = used | {"audio"} if "audios" in used else used
        for name, message in _UNSUPPORTED.items():
            value = variables[name]
            if name not in used and value and not (name == "n" and value == 1):
                raise ProviderInvalidInput(message)

    def _items(self, name: str, files: list[str]) -> list[Any]:
        template = next((item for key, item in self.spec.items.items() if key == name), None)
        if template is None:
            return list(files)
        return [render(template, {"n": n, "url": url}) for n, url in enumerate(files, start=1)]

    async def _file(self, url: str) -> str:
        if self.jobs.images_as == "url":
            return url
        try:
            content, mime = await download_file(url)
        except (httpx.HTTPError, AppError) as exc:
            raise ProviderFailed(detail=f"lecture du fichier : {type(exc).__name__}") from exc
        data = base64.b64encode(content).decode()
        return data if self.jobs.images_as == "base64" else f"data:{mime};base64,{data}"

    # ── Suivi ──

    async def _refresh(self, job: ProviderJob) -> ProviderJob:
        status = self.jobs.status
        assert status is not None  # sans suivi, la demande est déjà finie
        variables = {
            **self.spec.vars,
            "model": self.model,
            "id": quote(job.provider_job_id, safe="/"),
        }
        response = await self.client.send("GET", render(status.url, variables))
        if response.status_code == 404:
            return failed(job, ProviderFailed(retryable=False, detail="demande inconnue"))
        body = self.client.read(response)
        state = first(body, status.path)
        if same(state, status.failed):
            return failed(job, self.client.error(None, body))
        if same(state, status.queued):
            return replace(job, status=JobStatus.QUEUED)
        if same(state, status.running):
            return replace(job, status=JobStatus.RUNNING)
        if not same(state, status.succeeded):
            raise ProviderFailed(detail="état inconnu")

        if status.result_url:
            response = await self.client.send("GET", render(status.result_url, variables))
            try:
                body = self.client.read(response)
            except ProviderError as exc:
                if self._still_readable(response):
                    raise
                return failed(job, exc)
        return self._finish(job, body, response)

    def _still_readable(self, response: httpx.Response) -> bool:
        """Résultat illisible à cause de l'agrégateur, pas du modèle : on le relira plus tard."""
        if response.status_code in (401, 403, 429):
            return True
        try:
            body = response.json()
        except ValueError:
            body = None
        known = error_types(body, self.client.aggregator.errors)
        return response.status_code >= 500 and not known

    def _finish(self, job: ProviderJob, body: Any, response: httpx.Response) -> ProviderJob:
        outputs = self.jobs.outputs
        files = tuple(
            value if outputs.encoding == "url" else f"data:{outputs.mime or ''};base64,{value}"
            for path in outputs.paths
            for value in pick(body, path)
            if isinstance(value, str)
        )
        if not files:
            return failed(job, self.client.error(None, body))
        return replace(
            job,
            status=JobStatus.SUCCEEDED,
            output_urls=files,
            words=_words(body, outputs.timings) if outputs.timings else (),
            real_cost=self._cost(job, body, response),
        )

    # ── Coût ──

    def _cost(self, job: ProviderJob, body: Any, response: httpx.Response) -> Decimal | None:
        """Ce que l'agrégateur annonce, sinon son tarif. Un coût introuvable n'est pas un échec."""
        if cost := self.spec.cost or self.jobs.cost:
            units = response.headers.get(cost.header) if cost.header else first(body, cost.path)
            try:
                return Decimal(str(units)) * (self.spec.unit_price or cost.unit_price)
            except ArithmeticError:
                logger.warning("ai_cost_unknown", provider=self.name, model=self.model)
        return job.planned_cost

    def _planned_cost(self, variables: dict[str, Any]) -> Decimal | None:
        price = self.spec.price
        if price is None:
            return None
        amount = price.amount
        if isinstance(amount, dict):
            default = next(iter(self.spec.values.get("resolution", [])), None)
            found = amount.get(str(variables["resolution"] or default))
            if found is None:
                return None
            amount = found
        quantity = {
            "request": 1,
            "image": variables["n"],
            "second": variables["duration"],
            "character": len(variables["text"] or ""),
        }
        return amount * int(quantity[price.per] or 1)

    # ── Fichiers ──

    async def download(self, url: str, kind: MediaKind) -> Download:
        if url.startswith("data:"):
            head, _, data = url.partition(",")
            mime = head.removeprefix("data:").removesuffix(";base64")
            return Download(base64.b64decode(data), mime or None)
        headers = self.client.auth if self.jobs.outputs.needs_key else None
        try:
            content, remote_mime = await download_file(url, headers)
        except (httpx.HTTPError, AppError) as exc:
            raise ProviderFailed(detail=f"téléchargement : {type(exc).__name__}") from exc
        return Download(content, self.jobs.outputs.mime or remote_mime)


def _words(body: Any, paths: Timings) -> tuple[SpokenWord, ...]:
    """Les lettres horodatées, regroupées par mot. Illisible : aucun mot, la voix reste bonne."""
    letters, starts, ends = (first(body, p) for p in (paths.letters, paths.starts, paths.ends))
    words: list[SpokenWord] = []
    apart = True
    try:
        for letter, start, end in zip(letters, starts, ends, strict=True):
            if letter.isspace():
                apart = True
            elif apart:
                words.append(SpokenWord(letter, float(start), float(end)))
                apart = False
            else:
                words[-1] = replace(words[-1], text=words[-1].text + letter, end_s=float(end))
    except (TypeError, ValueError, AttributeError):
        logger.warning("ai_timings_unreadable")
        return ()
    return tuple(words)


def _variables(**values: Any) -> dict[str, Any]:
    names: tuple[str, ...] = ("images", "n", "seed", "duration", "ratio", "resolution")
    names += ("audio", "audios", "prompt", "text", "voice", "language", "speed")
    return dict.fromkeys(names) | values


class HttpImageProvider(HttpMediaProvider, ImageProvider):
    async def generate(
        self,
        prompt: str,
        refs: Sequence[MediaRef] = (),
        *,
        ratio: str,
        n: int = 1,
        seed: int | None = None,
    ) -> ProviderJob:
        images = [ref.url for ref in refs] or None
        return await self._generate(
            _variables(prompt=prompt, images=images, ratio=ratio, n=n, seed=seed)
        )


class HttpVideoProvider(HttpMediaProvider, VideoProvider):
    async def generate(
        self,
        prompt: str,
        refs: Sequence[MediaRef] = (),
        voice: MediaRef | None = None,
        *,
        duration_s: int,
        ratio: str,
        resolution: str | None = None,
    ) -> ProviderJob:
        if voice is not None:
            self._check_voice(voice, duration_s)
        return await self._generate(
            _variables(
                prompt=prompt,
                images=[ref.url for ref in refs] or None,
                audio=voice.url if voice else None,
                audios=[voice.url] if voice else None,
                duration=duration_s,
                ratio=ratio,
                resolution=resolution,
            )
        )

    def _check_voice(self, voice: MediaRef, duration_s: int) -> None:
        limits, seconds = self.spec.voice, voice.seconds
        if duration_s < limits.min_s:
            raise ProviderInvalidInput(
                f"Avec une voix, ce modèle fait des vidéos de {limits.min_s:g} s au moins."
            )
        if seconds is not None and seconds < limits.min_s:
            raise ProviderInvalidInput(
                f"Ce modèle demande une voix de {limits.min_s:g} s au moins."
            )
        if seconds is not None and limits.max_s is not None and seconds > limits.max_s:
            raise ProviderInvalidInput(f"Ce modèle accepte une voix de {limits.max_s:g} s au plus.")


class HttpTTSProvider(HttpMediaProvider, TTSProvider):
    """Voix : le texte est dit par `voice` (identifiant de la voix chez le fournisseur)."""

    async def generate(
        self, text: str, voice: str, *, language: str | None = None, speed: float = 1.0
    ) -> ProviderJob:
        return await self._generate(
            _variables(text=text, voice=voice, language=language, speed=speed)
        )
