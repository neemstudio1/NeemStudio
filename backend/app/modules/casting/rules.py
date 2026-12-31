"""Casting et références : vocabulaire et limites. Seul endroit où on les décide."""

from enum import StrEnum


class RefKind(StrEnum):
    """Type d'une fiche de référence (colonne media_references.kind). Aussi le nom des blocs à
    approuver à l'étape Références."""

    CHARACTER = "character"  # fiche d'un personnage du casting
    PRODUCT = "product"  # fiche du produit : neuf vues
    SCALE = "scale"  # le personnage avec le produit, à sa vraie taille
    SET = "set"  # le décor de la vidéo : un seul lieu sous six angles


BLOCK_LABEL = {
    RefKind.CHARACTER: "Personnage",
    RefKind.PRODUCT: "Produit",
    RefKind.SCALE: "Taille",
    RefKind.SET: "Décor",
}

# Ordre des blocs à l'écran : chacun sert au suivant. Le produit et le décor décident de la tenue du
# personnage ; la taille se fait en dernier, avec le personnage et le produit approuvés.
BLOCK_ORDER = (RefKind.PRODUCT, RefKind.SET, RefKind.CHARACTER, RefKind.SCALE)

# Jobs de l'étape Références. Chaque fiche coûte le prix du modèle d'images choisi ; les
# propositions de lieux et de tenues sont de petits textes, non facturés.
CHARACTER_JOB = "refs.character"
PRODUCT_JOB = "refs.product"
SCALE_JOB = "refs.scale"
SET_JOB = "refs.set"
PLACES_JOB = "refs.places"
OUTFITS_JOB = "refs.outfits"
SHEET_JOBS = {
    CHARACTER_JOB: RefKind.CHARACTER,
    PRODUCT_JOB: RefKind.PRODUCT,
    SCALE_JOB: RefKind.SCALE,
    SET_JOB: RefKind.SET,
}

SHEET_RATIO = "16:9"
# Lieux proposés au client ; il en choisit un pour toute la vidéo.
PLACES = 3
SET_LABEL = "Décor de la vidéo"
# Description d’une autre tenue, pour ce projet seulement (comme talents.style).
OUTFIT_MAX = 200

LABEL_MAX = 80
# Voix sans personnage à l'écran : clé de project_voices, en plus des rôles du Studio.
VOICEOVER = "voiceover"
VOICEOVER_LABEL = "Voix off"
# Clé d'un rôle : comme Role.key du profil des Studios.
ROLE_KEY_MAX = 20
