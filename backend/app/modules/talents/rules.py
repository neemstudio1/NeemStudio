"""Talents : vocabulaire et limites. Seul endroit où on les décide."""

from enum import StrEnum


class TalentTag(StrEnum):
    """Univers où un talent est à l'aise : filtres de la page AI Talent."""

    UGC = "ugc"
    BEAUTY = "beauty"
    PODCAST = "podcast"
    INTERVIEW = "interview"
    DRAMA = "drama"
    FAMILY = "family"
    SKIT = "skit"
    TECH = "tech"
    B2B = "b2b"
    FASHION = "fashion"


class TalentSlot(StrEnum):
    """Place d'un média du talent (colonne media.talent_slot)."""

    PORTRAIT = "portrait"  # la photo affichée partout
    # Fiche complète : le personnage de face, de profil et de dos, sur une seule image.
    SHEET = "sheet"
    FACE = "face"
    THREE_QUARTER = "three_quarter"
    PROFILE = "profile"
    FULL_BODY = "full_body"
    EXPRESSION_1 = "expression_1"
    EXPRESSION_2 = "expression_2"
    EXPRESSION_3 = "expression_3"
    EXPRESSION_4 = "expression_4"
    EXPRESSION_5 = "expression_5"
    EXPRESSION_6 = "expression_6"


# Fiche personnage : vues de référence, puis expressions, dans l'ordre d'affichage.
VIEWS = (TalentSlot.FACE, TalentSlot.THREE_QUARTER, TalentSlot.PROFILE, TalentSlot.FULL_BODY)
EXPRESSIONS = tuple(TalentSlot(f"expression_{n}") for n in range(1, 7))
EXPRESSION_LABEL = ("Neutre", "Sourire", "Surprise", "Doute", "Rire", "Confiance")
SLOT_LABEL = {
    TalentSlot.FACE: "Face",
    TalentSlot.THREE_QUARTER: "Trois-quarts",
    TalentSlot.PROFILE: "Profil",
    TalentSlot.FULL_BODY: "En pied",
    **dict(zip(EXPRESSIONS, EXPRESSION_LABEL, strict=True)),
}

AGE_MIN, AGE_MAX = 16, 99


class Gender(StrEnum):
    """Genre d'un talent ou d'une voix."""

    FEMALE = "female"
    MALE = "male"


# Tel qu'il s'écrit dans les prompts.
GENDER_LABEL = {Gender.FEMALE: "femme", Gender.MALE: "homme"}


# ── Création d'un talent (étape Casting) ─────────────────────────────────────

# Deux temps : un portrait que le client garde ou régénère, puis la fiche complète. Chacun coûte
# le prix du modèle d'images choisi.
PORTRAIT_JOB = "talent.portrait"
SHEET_JOB = "talent.sheet"
# Une vraie personne en photo doit être majeure.
PHOTO_AGE_MIN = 18
DESCRIPTION_MAX = 600
# Tags proposés par l'IA pour un talent.
TAGS_MAX = 4
