"""Agrégateurs d'IA : chacun est décrit par un fichier aggregators/<nom>.yaml, jamais par du code.

Mode d'emploi et exemple commenté : aggregators/_modele.yaml. La clé d'un agrégateur se range dans
la variable d'environnement AI_KEYS__<NOM>.
"""

import re
from collections.abc import Iterator
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

AGGREGATORS_DIR = Path(__file__).parent / "aggregators"

PLACEHOLDER = re.compile(r"\{(\w+)\}")
Scalar = str | int | float | bool | None

MEDIA_VARIABLES = {
    *("prompt", "images", "n", "seed"),
    # audio : l'adresse de la voix enregistrée ; audios : la même, dans une liste.
    *("ratio", "duration", "resolution", "audio", "audios", "webhook_url"),
    # Voix : texte à dire, voix du fournisseur, langue, vitesse.
    *("text", "voice", "language", "speed"),
}
LLM_VARIABLES = {"model", "messages", "system", "max_tokens", "temperature", "schema"}


def placeholders(template: Any) -> Iterator[str]:
    """Noms des {variables} présentes dans un gabarit."""
    if isinstance(template, str):
        yield from PLACEHOLDER.findall(template)
    elif isinstance(template, dict):
        for value in template.values():
            yield from placeholders(value)
    elif isinstance(template, list):
        for value in template:
            yield from placeholders(value)


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Success(Section):
    """Pour les agrégateurs qui répondent HTTP 200 même en cas d'erreur."""

    path: str
    values: list[Scalar]


class Errors(Section):
    """Où lire le type d'une erreur, et ce que chaque type veut dire."""

    paths: list[str] = []
    refused: list[str] = []
    invalid: list[str] = []
    timeout: list[str] = []
    temporary: list[str] = []


class Status(Section):
    url: str
    path: str
    queued: list[Scalar] = []
    running: list[Scalar] = []
    succeeded: list[Scalar] = Field(min_length=1)
    failed: list[Scalar] = []
    # Si le résultat se lit à une autre adresse que l'état.
    result_url: str | None = None


class Timings(Section):
    """Voix : chemins des lettres dites, et de leur début et fin en secondes (trois listes)."""

    letters: str
    starts: str
    ends: str


class Outputs(Section):
    paths: list[str] = Field(min_length=1)
    encoding: Literal["url", "base64"] = "url"
    mime: str | None = None
    # L'agrégateur exige sa clé pour télécharger les fichiers.
    needs_key: bool = False
    timings: Timings | None = None


class Cost(Section):
    """Quantité facturée annoncée par l'agrégateur, x unit_price (du modèle, sinon d'ici)."""

    path: str | None = None
    header: str | None = None
    unit_price: Decimal = Decimal(1)


class Webhook(Section):
    """Appel de l'agrégateur à la fin d'une génération, signé en HMAC-SHA256. Autre signature :
    adapters.webhook."""

    id: str  # chemin de l'identifiant de la demande dans le corps
    signature: str  # en-tête de la signature (plusieurs possibles, séparées par des espaces)
    prefix: str = ""  # devant la signature, ex. « sha256= »
    encoding: Literal["hex", "base64"] = "hex"
    # En-têtes utilisables dans `message`, ex. {timestamp: X-Timestamp}. « timestamp » (secondes)
    # est aussi contrôlé : un appel de plus de 5 min est refusé.
    headers: dict[str, str] = {}
    message: str = "{body}"
    secret_base64: bool = False  # secret encodé en base64, préfixe « whsec_ » accepté

    @model_validator(mode="after")
    def _check(self) -> "Webhook":
        if "body" not in placeholders(self.message):
            raise ValueError("message : {body} est obligatoire")
        if unknown := {*placeholders(self.message)} - {"body", *self.headers}:
            raise ValueError(f"variables inconnues : {', '.join(sorted(unknown))}")
        return self


class Jobs(Section):
    """Génération d'images, de vidéos, de voix. Sans `status`, la réponse est immédiate."""

    url: str
    # Paramètres ajoutés à l'adresse, ex. {callback: "{webhook_url}"}
    query: dict[str, str] = {}
    headers: dict[str, str] = {}
    id: str | None = None
    status: Status | None = None
    outputs: Outputs
    cost: Cost | None = None
    # Comment l'agrégateur reçoit nos images.
    images_as: Literal["url", "base64", "data_uri"] = "url"

    @model_validator(mode="after")
    def _check(self) -> "Jobs":
        if (self.id is None) != (self.status is None):
            raise ValueError("id et status vont ensemble")
        return self


class LlmImages(Section):
    """Message qui porte des images : une liste {parts}, le texte puis chaque image (WebP, {data}
    en base64). Par défaut : la forme d'OpenAI, comprise par la plupart des agrégateurs."""

    message: dict[str, Any] = {"role": "{role}", "content": "{parts}"}
    text: dict[str, Any] = {"type": "text", "text": "{content}"}
    image: dict[str, Any] = {
        "type": "image_url",
        "image_url": {"url": "data:image/webp;base64,{data}"},
    }


class Llm(Section):
    url: str
    headers: dict[str, str] = {}
    body: dict[str, Any]
    message: dict[str, Any] = {"role": "{role}", "content": "{content}"}
    with_images: LlmImages = LlmImages()
    roles: dict[str, str] = {}
    # Consigne système : un message comme les autres, ou la variable {system} du corps.
    system: Literal["message", "field"] = "message"
    # Ajouté au corps quand une réponse structurée est demandée. Absent : le schéma est décrit
    # dans la consigne système, ce que tout modèle comprend.
    schema_body: dict[str, Any] = {}
    text: str
    stop: str | None = None
    truncated: list[str] = []
    refused: list[str] = []
    tokens_in: str | None = None
    tokens_out: str | None = None
    # Coût réel en dollars, si l'agrégateur l'annonce ; sinon il est calculé avec les jetons.
    cost: str | None = None

    @model_validator(mode="after")
    def _check(self) -> "Llm":
        unknown = {*placeholders(self.body), *placeholders(self.schema_body)} - LLM_VARIABLES
        if unknown:
            raise ValueError(f"variables inconnues : {', '.join(sorted(unknown))}")
        return self


class Price(Section):
    """Tarif public, utilisé quand l'agrégateur n'annonce pas ce qu'il facture."""

    per: Literal["request", "image", "second", "character"]
    amount: Decimal | dict[str, Decimal]  # un montant, ou un par résolution


class VoiceInput(Section):
    """La voix enregistrée que reçoit un modèle vidéo."""

    # Comment le prompt la désigne, ex. « @Audio1 ». Absent : elle devient la bande-son, sans nom.
    name: str | None = None
    # Durées acceptées, en secondes.
    min_s: float = 0
    max_s: float | None = None


class ModelSpec(Section):
    # Corps de la demande ; une clé dont la variable est vide n'est pas envoyée.
    body: dict[str, Any] = {}
    # Variante utilisée dès qu'il y a des images de référence.
    with_images: "ModelVariant | None" = None
    # Valeurs acceptées par variable : liste, ou table « la nôtre : celle de l'agrégateur ».
    values: dict[str, list[Scalar] | dict[str | int, Any]] = {}
    # Valeurs libres, utilisables dans les adresses.
    vars: dict[str, str] = {}
    max_images: int | None = None
    # Comment le prompt désigne la n-ième image de référence.
    image_name: str = "image {n}"
    voice: VoiceInput = VoiceInput()
    # Forme de chaque élément des listes images et audios, si ce n'est pas l'adresse seule :
    # {images: {nom: "image{n}", url: "{url}"}}
    items: dict[Literal["images", "audios"], dict[str, Any]] = {}
    unit_price: Decimal | None = None
    # Coût annoncé dans la réponse de ce modèle seulement (sinon : jobs.cost, puis price).
    cost: Cost | None = None
    price: Price | None = None
    # LLM : dollars par million de jetons lus, écrits.
    price_in: Decimal | None = None
    price_out: Decimal | None = None

    @model_validator(mode="after")
    def _check(self) -> "ModelSpec":
        templates = [self.body, self.with_images.body if self.with_images else {}]
        known = MEDIA_VARIABLES | {"model", *self.vars}
        unknown = {*placeholders(templates)} - known | {*self.values} - MEDIA_VARIABLES
        if unknown:
            raise ValueError(f"variables inconnues : {', '.join(sorted(unknown))}")
        unknown = {*placeholders(list(self.items.values()))} - {"n", "url"}
        unknown |= {*placeholders(self.image_name)} - {"n"}
        if unknown:
            raise ValueError(f"variables inconnues : {', '.join(sorted(unknown))}")
        if any(":" not in str(ratio) for ratio in self.values.get("ratio", [])):
            raise ValueError('ratio : écrire les formats entre guillemets ("9:16")')
        return self


class ModelVariant(Section):
    body: dict[str, Any]
    vars: dict[str, str] = {}


class Aggregator(Section):
    name: str = Field(pattern=r"^[a-z0-9_]+$")
    # En-têtes d'authentification ; {key} est remplacé par AI_KEYS__<NOM>.
    auth: dict[str, str] = {}
    timeout_s: float = 60
    success: Success | None = None
    errors: Errors = Errors()
    jobs: Jobs | None = None
    webhook: Webhook | None = None
    llm: Llm | None = None
    models: dict[str, ModelSpec] = {}
    # Échappatoire pour une API impossible à décrire : « module:Classe » par usage (image,
    # image_edit, video_ref, llm), appelée avec (aggregator, model, key). Voir interfaces.py.
    # « webhook » : fonction async (aggregator, secret, headers, body) -> identifiant de la demande.
    adapters: dict[
        Literal["image", "image_edit", "video_ref", "tts", "lipsync", "llm", "webhook"], str
    ] = {}

    @model_validator(mode="after")
    def _check_addresses(self) -> "Aggregator":
        """Une variable mal écrite se voit au chargement, pas à la première demande payante."""

        def check(where: str, template: Any, known: set[str]) -> None:
            if unknown := {*placeholders(template)} - known:
                raise ValueError(f"{where} : variables inconnues : {', '.join(sorted(unknown))}")

        check("auth", self.auth, {"key"})
        if self.llm:
            check("llm.url", self.llm.url, {"model"})
        for model, spec in self.models.items():
            if self.jobs is None or not spec.body:
                continue
            known = {"model", *MEDIA_VARIABLES, *spec.vars}
            check(f"jobs.url ({model})", [self.jobs.url, self.jobs.query], known)
            if status := self.jobs.status:
                # Au suivi, les réglages de la demande ne sont plus connus.
                fixed = {name for name, value in spec.vars.items() if not [*placeholders(value)]}
                addresses = [status.url, status.result_url]
                check(f"jobs.status ({model})", addresses, {"id", "model", *fixed})
        return self


def read_aggregator(path: Path) -> Aggregator:
    with path.open(encoding="utf-8") as stream:
        return Aggregator.model_validate({"name": path.stem, **yaml.safe_load(stream)})


@lru_cache
def load_aggregators(directory: Path = AGGREGATORS_DIR) -> dict[str, Aggregator]:
    """Agrégateurs branchés. Un fichier dont le nom commence par « _ » est ignoré."""
    paths = sorted(directory.glob("*.yaml"))
    return {path.stem: read_aggregator(path) for path in paths if not path.stem.startswith("_")}
