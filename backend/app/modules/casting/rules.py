"""Casting et références : vocabulaire, prix et limites. Seul endroit où on les décide."""

from enum import StrEnum


class RefKind(StrEnum):
    """Type d'une image de référence (colonne media_references.kind)."""

    PRODUCT = "product"  # photo du produit ou packshot propre
    TALENT_PRODUCT = "talent_product"  # le talent avec le produit en main
    SET = "set"  # un décor du Studio


class RefBlock(StrEnum):
    """Les trois blocs à approuver à l'étape Références."""

    CHARACTER = "character"  # fiches des talents du casting (+ talent avec le produit)
    PRODUCT = "product"
    SET = "set"


BLOCK_LABEL = {
    RefBlock.CHARACTER: "Personnage",
    RefBlock.PRODUCT: "Produit",
    RefBlock.SET: "Décors",
}
# Types d'images de chaque bloc. Le bloc Personnage montre surtout les médias des talents
# (pas des lignes media_references), plus les images « talent avec le produit ».
BLOCK_KINDS = {
    RefBlock.CHARACTER: (RefKind.TALENT_PRODUCT,),
    RefBlock.PRODUCT: (RefKind.PRODUCT,),
    RefBlock.SET: (RefKind.SET,),
}

# Jobs d'images de l'étape Références, et leur prix en crédits.
PACKSHOT = "refs.packshot"
TALENT_PRODUCT = "refs.talent_product"
SET_IMAGE = "refs.set"
COST = {
    PACKSHOT: 2,
    TALENT_PRODUCT: 2,
    SET_IMAGE: 3,
}
JOB_TITLE = {
    PACKSHOT: "Packshot du produit",
    TALENT_PRODUCT: "Talent avec le produit",
    SET_IMAGE: "Image du décor",
}

LABEL_MAX = 80
# Photos du produit reprises comme références (les premières de la fiche).
PRODUCT_PHOTOS = 3
# Voix sans personnage à l'écran : clé de project_voices, en plus des rôles du Studio.
VOICEOVER = "voiceover"
VOICEOVER_LABEL = "Voix off"
# Clé d'un rôle : comme Role.key du profil des Studios.
ROLE_KEY_MAX = 20
