"""Bibliothèque de voix : vocabulaire et limites. Seul endroit où on les décide."""

from enum import StrEnum

# Seul fournisseur de voix aujourd'hui (aggregators/elevenlabs.yaml).
PROVIDER = "elevenlabs"


class VoiceAge(StrEnum):
    """Tranche d'âge perçue, telle que le fournisseur la donne."""

    YOUNG = "young"
    MIDDLE_AGED = "middle_aged"
    OLD = "old"


class VoiceUse(StrEnum):
    """Usage conseillé par le fournisseur."""

    CONVERSATIONAL = "conversational"
    NARRATIVE_STORY = "narrative_story"
    SOCIAL_MEDIA = "social_media"
    ADVERTISEMENT = "advertisement"
    INFORMATIVE_EDUCATIONAL = "informative_educational"
    ENTERTAINMENT_TV = "entertainment_tv"
    CHARACTERS_ANIMATION = "characters_animation"


# Accents proposés ensemble par le filtre « Accents d'Afrique », et montrés en premier. Ce sont
# les valeurs d'ElevenLabs : « african » ne précise pas le pays.
AFRICAN_ACCENTS = (
    *("african", "nigerian", "ghanaian", "kenyan", "south african", "ethiopian", "ugandan"),
    *("tanzanian", "zimbabwean", "moroccan", "algerian", "tunisian", "egyptian", "swahili"),
    *("sudanese", "libyan"),
)

NAME_MAX, ACCENT_MAX, URL_MAX, DESCRIPTION_MAX = 80, 40, 500, 1000

# ── Import depuis ElevenLabs (sync.py) ───────────────────────────────────────

# Une voix dont l'auteur demande un supplément n'est pas proposée : nos prix ne le comptent pas.
MAX_RATE = 1
# Préavis avant qu'une voix puisse disparaître : un projet en cours doit pouvoir se terminer.
MIN_NOTICE_DAYS = 30
# Liste reçue trop incomplète : aucune voix n'est désactivée.
COMPLETE_FROM = 0.98
