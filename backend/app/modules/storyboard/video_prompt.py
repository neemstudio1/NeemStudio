"""Prompt complet d'une vidéo, tel que le recevra le modèle vidéo. Sans accès à la base.

Même structure que le prompt de référence de NEEM : références, style, son, rythme, décor,
personnage et tenue, déroulé minuté avec les paroles, produit et taille réelle, à éviter. Seul le
déroulé est écrit par l'IA ou le client ; le reste vient des étapes précédentes et se relit à chaque
affichage : il n'est jamais en retard sur elles.
"""

import uuid
from dataclasses import dataclass

from app.modules.casting.rules import RefKind
from app.modules.storyboard import timeline

_REFERENCE = {
    RefKind.CHARACTER: "fiche du personnage {label} (visage = gros plans, tenue = vues en pied)",
    RefKind.PRODUCT: "fiche du produit (forme, couleurs, détails)",
    RefKind.SCALE: "fiche de taille (taille du produit par rapport au corps)",
    RefKind.SET: "fiche du décor (un seul lieu sous six angles)",
}
AVOID = (
    "texte, sous-titres ou logo ajoutés à l’image",
    "musique",
    "silence ou pause entre les phrases",
    "changement de visage, de coiffure ou de tenue",
    "changement de lieu ou de lumière",
    "mains ou doigts déformés",
    "jeu exagéré",
    "mots changés, ajoutés ou mal prononcés",
)
AVOID_PRODUCT = (
    "deuxième exemplaire du produit",
    "produit agrandi, rétréci ou déformé",
    "produit d’une autre couleur",
)


# Lignes du prompt vidéo d'un Studio qui valent pour chaque vidéo ; les autres (déroulé, produit…)
# décrivent toute la publicité et ne servent qu'à l'IA qui prépare les plans.
_LOOK = ("Image :", "Jeu :", "Animation :", "Action :")


def studio_look(prompt: str | None) -> str | None:
    """Image et jeu propres au Studio."""
    lines = (line.strip() for line in (prompt or "").splitlines())
    return " ".join(line for line in lines if line.startswith(_LOOK)) or None


@dataclass(frozen=True, slots=True)
class Person:
    role: str
    # Le nom de sa fiche, suivi de son rôle s'ils sont plusieurs : « Ama K. (Épouse) ».
    label: str
    # « femme de 27 ans » ; None : pas encore de talent.
    who: str | None
    # None : la tenue de la fiche, non décrite.
    outfit: str | None


@dataclass(frozen=True, slots=True)
class Reference:
    """Une fiche approuvée à l'étape Références."""

    kind: RefKind
    label: str
    media_id: uuid.UUID
    # Fiche d'un personnage : son rôle.
    role: str | None = None


@dataclass(frozen=True, slots=True)
class Names:
    """Comment un modèle veut qu'on désigne, dans son prompt, les fichiers joints."""

    image: str = "image {n}"
    # None : la voix devient la bande-son, sans nom.
    voice: str | None = None


@dataclass(frozen=True, slots=True)
class Scene:
    """Ce qui est commun aux vidéos d'un projet."""

    ratio: str
    # Interne au Studio : jamais renvoyé par l'API.
    style: str | None
    # Dans l'ordre où elles seront jointes.
    references: list[Reference]
    people: list[Person]
    place: str | None
    light: str | None
    # Où se passe l'action, dans ce lieu.
    zone: str | None
    product: str | None
    size: str | None
    gesture: str | None


@dataclass(frozen=True, slots=True)
class Video:
    """Une vidéo du projet : un plan du storyboard."""

    name: str
    text: str
    script: str
    duration_s: int
    camera: str
    characters: list[str]
    shows_product: bool
    # Celui qui parle : son rôle, ou None pour une voix off.
    speaker: str | None
    voice: str | None

    @property
    def speaks(self) -> bool:
        """Celui qui parle est à l'image : le modèle reçoit la voix et suit ses lèvres. Sinon c'est
        une voix off, posée au montage : la vidéo se fait sans parole."""
        return bool(self.text) and self.speaker in self.characters


def joined(scene: Scene, video: Video) -> list[Reference]:
    """Les fiches utiles à cette vidéo : ses personnages, le décor, et le produit avec sa taille
    seulement s'il est visible. Une fiche jointe pour rien finit souvent à l'image."""
    return [
        ref
        for ref in scene.references
        if (
            ref.role in video.characters
            if ref.kind is RefKind.CHARACTER
            else video.shows_product or ref.kind is RefKind.SET
        )
    ]


def full(
    scene: Scene,
    video: Video,
    *,
    number: int,
    count: int,
    previous: Video | None,
    names: Names | None = None,
) -> str:
    """Le prompt complet, une rubrique par paragraphe."""
    names = names or Names()
    seen = [p for p in scene.people if p.role in video.characters]
    parts = [
        f"Vidéo {number} sur {count} ({video.name}) · Format : {scene.ratio} · "
        f"Durée : {video.duration_s} s"
    ]
    if references := joined(scene, video):
        listed = " ; ".join(
            f"{names.image.format(n=n)} = {_REFERENCE[ref.kind].format(label=ref.label)}"
            for n, ref in enumerate(references, start=1)
        )
        parts.append(f"Références (à respecter, jamais une image de départ) : {listed}.")
    style = f"{scene.style.rstrip('. ')}. " if scene.style else ""
    parts.append(
        f"Style : {style}{video.camera}. Un seul plan continu, sans coupure, sans interface "
        "d’enregistrement visible."
    )
    if previous is not None:
        parts.append(_link(previous))
    parts.append(_sound(video, names))
    if scene.place:
        light = f" Éclairage : {scene.light}." if scene.light else ""
        zone = f" Zone de l’action : {scene.zone}." if scene.zone else ""
        parts.append(f"Décor : {scene.place}.{zone}{light} Le même dans toutes les vidéos.")
    parts += [
        f"Personnage : {p.label}{f', {p.who}' if p.who else ''}, "
        "même visage et mêmes cheveux que sur sa fiche. "
        + (
            f"Tenue, identique du début à la fin : {p.outfit}."
            if p.outfit
            else "Même tenue que sur sa fiche, du début à la fin."
        )
        for p in seen
    ]
    parts.append(_script(video))
    if scene.product and video.shows_product:
        size = f" Taille réelle : {scene.size}" if scene.size else ""
        parts.append(
            f"Produit : {scene.product}, un seul exemplaire, identique du début à la fin.{size}"
        )
    elif scene.product:
        parts.append("Produit : absent de cette vidéo.")
    avoid = [*AVOID, *(AVOID_PRODUCT if scene.product and video.shows_product else ())]
    parts.append(f"À éviter : {' ; '.join(avoid)}.")
    return "\n\n".join(parts)


def _link(previous: Video) -> str:
    """Les modèles vidéo traitent chaque demande à part : on leur redit où l'on en était."""
    moments = timeline.read(previous.script)
    last = (moments[-1].action if moments else previous.script).rstrip(". ")
    return (
        f"Continuité : cette vidéo suit immédiatement « {previous.name} », déjà tournée, qui se "
        f"termine ainsi : {last}. Même personne, même tenue, même lieu, même lumière, même voix. "
        "Enchaîne sans te présenter ni recommencer la scène."
    )


def _sound(video: Video, names: Names) -> str:
    if not video.speaks:
        silent = " Personne ne parle ni ne remue les lèvres." if video.characters else ""
        return f"Son : bruits naturels du lieu, aucune parole, aucune musique.{silent}"
    details = ", ".join(d for d in (names.voice, video.voice) if d)
    voice = f"la voix enregistrée jointe{f' ({details})' if details else ''}"
    return (
        f"Son : {voice}, sans la modifier ; synchronisation labiale exacte avec elle ; "
        "bruits naturels du lieu, aucune musique.\n"
        "Rythme : parole vive et naturelle, les phrases s’enchaînent sans temps mort."
    )


def _script(video: Video) -> str:
    """Le déroulé, avec les paroles à leur place. Une voix off n'y est pas : lues dans le prompt,
    ses phrases seraient dites à l'image."""
    moments = timeline.read(video.script)
    text = video.text if video.speaks else ""
    if not moments:
        said = f"\nTexte dit : « {text} »" if text else ""
        return f"Déroulé :\n{video.script}{said}"
    lines = [
        f"{m.start} à {m.end} s : {m.action.rstrip('. ')}."
        + (f" Texte dit : « {said} »" if said else "")
        for m, said in zip(moments, timeline.speech(moments, text), strict=True)
    ]
    return "\n".join(["Déroulé :", *lines])
