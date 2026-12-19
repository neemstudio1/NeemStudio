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
