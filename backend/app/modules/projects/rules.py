"""Énumérations des projets. Les étapes (ProjectStep) viennent du catalogue."""

from enum import StrEnum


class ProjectStatus(StrEnum):
    DRAFT = "draft"
    IN_PROGRESS = "in_progress"
    GENERATING = "generating"
    READY = "ready"
    EXPORTED = "exported"
    ARCHIVED = "archived"


class ProjectRatio(StrEnum):
    VERTICAL = "9:16"
    SQUARE = "1:1"
    PORTRAIT = "4:5"
    LANDSCAPE = "16:9"


class StepStatus(StrEnum):
    TODO = "todo"
    DONE = "done"


class VersionReason(StrEnum):
    STEP_VALIDATED = "step_validated"
    RESTORED = "restored"


# ── Nom d'un projet ──────────────────────────────────────────────────────────

NAME_MAX = 120
# Statuts d'un projet commencé mais pas fini (section « Reprendre »).
IN_PROGRESS = (
    ProjectStatus.DRAFT,
    ProjectStatus.IN_PROGRESS,
    ProjectStatus.GENERATING,
    ProjectStatus.READY,
)


def default_name(studio: str) -> str:
    """Nom d'un projet à sa création, avant qu'un produit soit choisi."""
    return f"Nouveau projet · {studio}"[:NAME_MAX]


def product_name(product: str, studio: str) -> str:
    """Nom d'un projet dès que son produit est connu : « Sérum Éclat Karité · UGC Studio »."""
    return f"{product.strip()} · {studio}"[:NAME_MAX]


def renamed(current: str, studio: str, product: str, previous: str | None = None) -> str | None:
    """Nouveau nom du projet si son nom est encore automatique, sinon None.

    Automatique : le nom de création, ou celui tiré du produit précédent (previous). Un nom
    choisi par l'utilisateur n'est jamais remplacé.
    """
    if not product.strip():
        return None
    automatic = {default_name(studio)}
    if previous and previous.strip():
        automatic.add(product_name(previous, studio))
    new = product_name(product, studio)
    return new if current in automatic and current != new else None
