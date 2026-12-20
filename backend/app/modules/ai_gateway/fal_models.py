"""Modèles appelés chez fal.ai : comment traduire notre demande en paramètres de chacun.

Clé : provider_ref du catalogue (sans « fal: »). Ajouter un modèle = une ligne ici et une dans
catalog/data/models.yaml. Schéma d'un modèle : https://fal.ai/models/<provider_ref>/api
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from app.modules.ai_gateway.errors import ProviderInvalidInput

Payload = dict[str, Any]

# Formats en pixels pour les modèles sans paramètre de ratio : multiples de 16 (GPT Image), moins
# de 1536 x 1536 pixels (au-delà, Seedream coûte le double).
SIZES: dict[str, tuple[int, int]] = {
    "9:16": (1008, 1792),
    "4:5": (1216, 1520),
    "3:4": (1152, 1536),
    "1:1": (1344, 1344),
    "4:3": (1536, 1152),
    "16:9": (1792, 1008),
}
COMMON_RATIOS = frozenset(SIZES)


def _aspect_ratio(ratio: str) -> Payload:
    return {"aspect_ratio": ratio}


def _image_size(ratio: str) -> Payload:
    width, height = SIZES[ratio]
    return {"image_size": {"width": width, "height": height}}


def _check(allowed: bool, message: str) -> None:
    if not allowed:
        raise ProviderInvalidInput(message)


def _listed(values: Sequence[object] | frozenset[str]) -> str:
    return ", ".join(sorted(map(str, values)))


@dataclass(frozen=True, slots=True)
class ImageModel:
    # Point d'entrée utilisé dès qu'il y a des images de référence.
    edit_endpoint: str
    size: Callable[[str], Payload] = _aspect_ratio
    ratios: frozenset[str] = COMMON_RATIOS
    max_refs: int = 10
    max_images: int = 4
    supports_seed: bool = False
    extra: Payload = field(default_factory=dict)

    def build(
        self, endpoint: str, prompt: str, refs: Sequence[str], ratio: str, n: int, seed: int | None
    ) -> tuple[str, Payload]:
        _check(ratio in self.ratios, f"Formats possibles avec ce modèle : {_listed(self.ratios)}.")
        _check(1 <= n <= self.max_images, f"De 1 à {self.max_images} images à la fois.")
        _check(len(refs) <= self.max_refs, f"{self.max_refs} images de référence au plus.")
        payload: Payload = {"prompt": prompt, **self.size(ratio), **self.extra}
        if self.max_images > 1:  # sinon le modèle n'a pas ce paramètre
            payload["num_images"] = n
        if seed is not None and self.supports_seed:
            payload["seed"] = seed
        if refs:
            return self.edit_endpoint, payload | {"image_urls": list(refs)}
        return endpoint, payload


@dataclass(frozen=True, slots=True)
class VideoModel:
    """`ratio_param` False : la vidéo prend le format de l'image de départ."""

    durations: Sequence[int]
    # Résolution → point d'entrée (None : celui du catalogue). La première est celle par défaut.
    resolutions: dict[str, str | None]
    start_param: str = "image_url"
    end_param: str | None = "end_image_url"
    audio_param: str = "generate_audio"
    resolution_param: bool = True
    ratio_param: bool = False
    ratios: frozenset[str] = COMMON_RATIOS
    duration: Callable[[int], int | str] = str

    def build(
        self,
        endpoint: str,
        prompt: str,
        start: str,
        end: str | None,
        duration_s: int,
        ratio: str,
        resolution: str | None,
        audio: bool,
    ) -> tuple[str, Payload]:
        _check(duration_s in self.durations, f"{duration_s} s n’est pas possible avec ce modèle.")
        _check(ratio in self.ratios, f"Formats possibles avec ce modèle : {_listed(self.ratios)}.")
        resolution = resolution or next(iter(self.resolutions))
        _check(
            resolution in self.resolutions,
            f"Résolutions possibles avec ce modèle : {', '.join(self.resolutions)}.",
        )
        payload: Payload = {
            "prompt": prompt,
            self.start_param: start,
            "duration": self.duration(duration_s),
            self.audio_param: audio,
        }
        if end is not None:
            if self.end_param is None:
                raise ProviderInvalidInput("Ce modèle n’accepte pas d’image de fin.")
            payload[self.end_param] = end
        if self.resolution_param:
            payload["resolution"] = resolution
        if self.ratio_param:
            payload["aspect_ratio"] = ratio
        return self.resolutions[resolution] or endpoint, payload


IMAGE_MODELS: dict[str, ImageModel] = {
    "fal-ai/nano-banana-2": ImageModel(
        edit_endpoint="fal-ai/nano-banana-2/edit", supports_seed=True
    ),
    "openai/gpt-image-2": ImageModel(
        edit_endpoint="openai/gpt-image-2/edit",
        size=_image_size,
        max_refs=16,
        # « high », la valeur par défaut, coûte plusieurs fois plus cher.
        extra={"quality": "medium"},
    ),
    "bytedance/seedream/v5/pro/text-to-image": ImageModel(
        edit_endpoint="bytedance/seedream/v5/pro/edit", size=_image_size
    ),
    "kling/v4/text-to-image": ImageModel(
        edit_endpoint="kling/v4/image-to-image", ratios=COMMON_RATIOS - {"4:5"}
    ),
    "blackforestlabs/flux-3/text-to-image": ImageModel(
        edit_endpoint="blackforestlabs/flux-3/edit-image", max_images=1
    ),
}

VIDEO_MODELS: dict[str, VideoModel] = {
    "bytedance/seedance-2.5/image-to-video": VideoModel(
        durations=range(4, 31), resolutions={"720p": None, "480p": None, "1080p": None}
    ),
    "fal-ai/kling-video/v3/standard/image-to-video": VideoModel(
        durations=range(3, 16),
        resolutions={"720p": None, "1080p": "fal-ai/kling-video/v3/pro/image-to-video"},
        resolution_param=False,
        start_param="start_image_url",
    ),
    "alibaba/wan-3.0/image-to-video": VideoModel(
        durations=range(2, 31),
        resolutions={"720p": None, "480p": None, "1080p": None},
        start_param="start_image_url",
        audio_param="audio",
        ratio_param=True,
        ratios=COMMON_RATIOS - {"4:5"},
        duration=int,
    ),
    "sand-ai/magi-2/image-to-video": VideoModel(
        durations=range(4, 31),
        resolutions={"1080p": None},
        resolution_param=False,
        ratio_param=True,
        ratios=COMMON_RATIOS - {"4:5"},
        duration=int,
    ),
    "fal-ai/veo3/image-to-video": VideoModel(
        durations=(4, 6, 8),
        resolutions={"720p": None, "1080p": None},
        end_param=None,
        ratio_param=True,
        ratios=frozenset({"9:16", "16:9"}),
        duration=lambda seconds: f"{seconds}s",
    ),
}
