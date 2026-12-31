import uuid

from pydantic import BaseModel

from app.modules.catalog.rules import (
    Casting,
    FormatChannel,
    FormatMediaKind,
    ModelKind,
    PricingUnit,
    ProjectStep,
    ScriptKind,
    StudioCategory,
    VideoQuality,
)


class StepOut(BaseModel):
    key: ProjectStep
    label: str
    description: str


class RoleOut(BaseModel):
    key: str
    label: str
    description: str
    default_talent: uuid.UUID | None


class SettingOut(BaseModel):
    label: str
    image_url: str


class ProfileOut(BaseModel):
    casting: Casting
    roles: list[RoleOut]
    script_kind: ScriptKind
    script_label: str
    settings: list[SettingOut]
    # Vrai si le Studio n'a pas de profil dédié et reprend celui du Studio UGC.
    inherited: bool


class StudioOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    format_code: str | None
    image_url: str | None
    categories: list[StudioCategory]
    is_hot: bool
    # Étapes effectives d'un projet de ce Studio (voir rules.effective_steps).
    steps: list[StepOut]
    profile: ProfileOut


class AiModelOut(BaseModel):
    id: uuid.UUID
    name: str
    provider: str
    kind: ModelKind
    pricing_unit: PricingUnit
    # Prix d'une unité (image, appel, seconde…), en crédits entiers ; 0 : gratuit.
    credits: int
    quality: VideoQuality | None
    # Vidéo : durées de plan acceptées ; null : toutes.
    durations_s: list[int] | None
    # Vidéo : prix des plans demandés (paramètre duration_s) ; null sans ce paramètre.
    duration_credits: int | None = None
    badge: str | None
    # Proposé d'office pour son usage : badge « Recommandé », sinon le moins cher.
    is_default: bool


class AdFormatOut(BaseModel):
    id: uuid.UUID
    channel: FormatChannel
    category: str
    name: str
    description: str
    media_kind: FormatMediaKind
    image_url: str | None
    placements: list[str]
    duration_hint: str | None
    # Studio qui produit ce format ; null : « Bientôt ».
    studio_id: uuid.UUID | None
    studio_name: str | None
