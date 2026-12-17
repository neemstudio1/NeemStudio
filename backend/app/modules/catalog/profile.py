"""Profil d'un Studio (colonne studios.profile) : casting, rôles, type de script, décors."""

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.catalog.rules import SCRIPT_KIND_LABEL, Casting, ScriptKind

# Nombre de rôles attendu pour chaque type de casting.
ROLE_COUNT: dict[Casting, tuple[int, int]] = {
    Casting.NONE: (0, 0),
    Casting.SINGLE: (1, 1),
    Casting.DUO: (2, 2),
    Casting.ENSEMBLE: (3, 8),
}


class Role(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(pattern=r"^[a-z0-9_]{1,20}$")
    label: str = Field(max_length=60)
    description: str = Field(max_length=200)
    # Talent proposé par défaut (identifiant stable ; la table des talents arrive plus tard).
    default_talent: str | None = Field(default=None, max_length=40)


class Setting(BaseModel):
    """Un décor proposé par le Studio."""

    model_config = ConfigDict(extra="forbid")

    image: str = Field(max_length=60, description="Nom du visuel dans le catalogue")
    label: str = Field(max_length=80)


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    casting: Casting
    roles: list[Role] = Field(default_factory=list)
    script_kind: ScriptKind
    settings: list[Setting] = Field(default_factory=list)

    @model_validator(mode="after")
    def _roles_match_casting(self) -> "Profile":
        low, high = ROLE_COUNT[self.casting]
        if not low <= len(self.roles) <= high:
            raise ValueError(
                f"casting {self.casting.value} : {low} à {high} rôle(s) attendu(s), "
                f"{len(self.roles)} donné(s)"
            )
        keys = [role.key for role in self.roles]
        if len(set(keys)) != len(keys):
            raise ValueError("deux rôles ont la même clé")
        return self

    @property
    def script_label(self) -> str:
        return SCRIPT_KIND_LABEL[self.script_kind]
