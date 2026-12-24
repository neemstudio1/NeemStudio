"""Scripts d'exemple du mode factice (aucune IA appelée) : lisibles, et conformes aux règles.

Ils ne servent qu'au développement et aux tests ; ils ne sont jamais envoyés à une vraie IA.
"""

from typing import Any

from app.modules.catalog.rules import ScriptKind
from app.modules.creative.context import Brief

NAMES = {
    ScriptKind.MONOLOGUE: ("Routine", "Héritage"),
    ScriptKind.DIALOGUE: ("Le débat", "La confidence"),
    ScriptKind.INTERVIEW: ("La question piège", "La découverte"),
    ScriptKind.SCENES: ("Le secret", "Le miroir"),
    ScriptKind.VOICE: ("Le vocal de la copine", "Le secret"),
    ScriptKind.VOICEOVER: ("Trois gestes", "Plus simple"),
}
Line = tuple[str, int | None, str, str]  # key, index du rôle (None : voix off), texte, direction


def _cta(brief: Brief) -> str:
    offer = str(brief.settings.get("offer") or "").strip().rstrip(".")
    return f"{offer[:1].upper()}{offer[1:]}. " if offer else ""


def _lines(kind: ScriptKind, p: str, cta: str) -> list[list[Line]]:
    match kind:
        case ScriptKind.DIALOGUE:
            return [
                [
                    ("Hook", 0, "Sois honnête : tu mets quoi le matin ?", "Plan large du plateau"),
                    (
                        "Réaction",
                        1,
                        "Rien du tout ! De l’eau, et ma bonne humeur.",
                        "Gros plan, rire",
                    ),
                    (
                        "Problème",
                        0,
                        "Justement, avec le soleil et la poussière d’ici, la peau fatigue vite.",
                        "Gros plan au micro",
                    ),
                    (
                        "Produit",
                        0,
                        f"Moi, j’ai adopté {p}. Quelques gouttes, et c’est fini.",
                        "Elle montre le flacon",
                    ),
                    (
                        "Objection",
                        1,
                        "Et ça ne colle pas ? Parce que le gras, non merci.",
                        "Sourcil levé, sceptique",
                    ),
                    (
                        "CTA",
                        0,
                        f"Texture légère, promis. {cta}Le lien est dans la description.",
                        "Les deux face caméra",
                    ),
                ],
                [
                    ("Hook", 1, "Tout le monde me parle de ta peau.", "Plan à deux"),
                    (
                        "Histoire",
                        0,
                        "Il y a quelques mois, je n’osais plus me filmer sans filtre.",
                        "Gros plan, confidence",
                    ),
                    (
                        "Produit",
                        0,
                        f"Ma mère m’a dit : reviens au naturel. J’ai trouvé {p}.",
                        "Flacon en main",
                    ),
                    (
                        "Réaction",
                        1,
                        "Bon, d’accord, je le teste cette semaine, c’est promis.",
                        "Il prend le flacon",
                    ),
                    ("CTA", 1, f"{cta}Le lien est juste en dessous.", "Les deux rient"),
                ],
            ]
        case ScriptKind.INTERVIEW:
            return [
                [
                    (
                        "Question",
                        0,
                        "C’est quoi votre secret beauté ?",
                        "Présentatrice face caméra",
                    ),
                    (
                        "Réponse 1",
                        1,
                        "Mon secret ? Dormir. Beaucoup dormir, et boire de l’eau !",
                        "Passant hilare",
                    ),
                    (
                        "Réponse 2",
                        2,
                        "Franchement, je n’ai pas de secret, j’essaie des choses.",
                        "Passante haussant les épaules",
                    ),
                    ("Révélation", 0, f"Et si je vous fais découvrir {p} ?", "Elle tend le flacon"),
                    (
                        "Réaction",
                        2,
                        "Attends… ça sent bon, et c’est léger en plus.",
                        "Elle teste sur sa main",
                    ),
                    (
                        "CTA",
                        0,
                        f"{cta}Le lien est en bio. À demain dans la rue !",
                        "Groupe qui rit",
                    ),
                ],
                [
                    ("Question", 0, "Vous faites quoi pour votre peau ?", "Avenue animée"),
                    ("Réponse 1", 1, "Rien de spécial, du savon et c’est parti.", "Passant pressé"),
                    (
                        "Révélation",
                        0,
                        f"Je vous présente {p}, à essayer tout de suite.",
                        "Gros plan sur le flacon",
                    ),
                    (
                        "Réaction",
                        1,
                        "Ah oui, c’est doux. Je vais le montrer à ma sœur.",
                        "Il sourit",
                    ),
                    ("CTA", 0, f"{cta}Commandez avec le lien en bio.", "Face caméra"),
                ],
            ]
        case ScriptKind.SCENES:
            return [
                [
                    (
                        "Scène 1",
                        0,
                        "Pourquoi tu caches ce paquet depuis une semaine ?",
                        "Salon, nuit, lumière bleue",
                    ),
                    (
                        "Scène 2",
                        1,
                        "Ce n’est rien… tu vas comprendre, attends.",
                        "Il évite son regard",
                    ),
                    (
                        "Scène 3",
                        0,
                        "Je veux comprendre maintenant, pas demain !",
                        "Confrontation dans le salon",
                    ),
                    (
                        "Retournement",
                        2,
                        f"Il voulait te faire une surprise : {p}.",
                        "La belle-mère entre avec le flacon",
                    ),
                    ("Fin", 0, "Tu m’avais écoutée… Merci.", "Réconciliation sur le canapé"),
                    ("CTA", None, f"{cta}Lien en description.", "Packshot, texte à l’écran"),
                ],
                [
                    (
                        "Scène 1",
                        0,
                        "Encore ce miroir… je n’ai pas envie de sortir.",
                        "Chambre, matin gris",
                    ),
                    (
                        "Scène 2",
                        2,
                        f"Ma fille, essaie {p}, comme je te l’ai dit.",
                        "Elle pose le flacon sur la table",
                    ),
                    ("Fin", 0, "Tu avais raison, je me sens prête.", "Sourire, lumière dorée"),
                    ("CTA", None, f"{cta}Commandez maintenant.", "Packshot"),
                ],
            ]
        case ScriptKind.VOICE:
            return [
                [
                    (
                        "Vocal 1",
                        0,
                        f"Ma chérie, il faut que je te parle de {p}, "
                        "ma peau n’a jamais été aussi douce !",
                        "Message vocal, ton excité",
                    ),
                    ("Texte", 1, "Lequel ?? Envoie le lien 😅", "Réponse écrite"),
                    (
                        "Vocal 2",
                        0,
                        f"{p}. Quelques gouttes le matin, c’est tout. {cta}",
                        "Message vocal",
                    ),
                    ("Image", 0, "[photo du flacon]", "Photo du produit dans la conversation"),
                    ("CTA", 1, "Je commande ce soir.", "Écran de fin avec l’offre"),
                ],
                [
                    ("Texte", 1, "Dis-moi, c’est quoi ton secret ?", "Message écrit"),
                    (
                        "Vocal 1",
                        0,
                        f"Je n’ai pas de secret, juste {p}, tous les matins.",
                        "Message vocal, ton complice",
                    ),
                    ("Image", 0, "[photo du flacon]", "Photo dans la conversation"),
                    ("CTA", 1, f"Envoie-moi le lien. {cta}".strip(), "Écran de fin"),
                ],
            ]
        case ScriptKind.VOICEOVER:
            return [
                [
                    ("Hook", None, "Un seul flacon. Trois gestes.", "Packshot héro"),
                    (
                        "Geste 1",
                        None,
                        "Quelques gouttes au creux de la main.",
                        "Mains, compte-gouttes",
                    ),
                    (
                        "Geste 2",
                        None,
                        "On tapote doucement, on ne frotte pas.",
                        "Application sur la joue",
                    ),
                    (
                        "Preuve",
                        None,
                        "Les clientes parlent d’une texture légère, vite absorbée.",
                        "Macro texture, texte à l’écran",
                    ),
                    ("CTA", None, f"{p}. {cta}Lien juste en dessous.", "Packshot et offre"),
                ],
                [
                    ("Hook", None, "Votre routine, en plus simple.", "Étagère qui se vide"),
                    ("Produit", None, f"{p}, pensé pour le quotidien.", "Packshot tournant"),
                    (
                        "Bénéfice",
                        None,
                        "Une peau confortable, du matin au soir.",
                        "Plan de vie, lumière dorée",
                    ),
                    ("CTA", None, f"{cta}Commandez maintenant.", "Écran de fin"),
                ],
            ]
        case _:  # monologue
            return [
                [
                    (
                        "Hook",
                        0,
                        "Arrêtez d’acheter quatre produits pour le visage.",
                        "Face caméra, salle de bain, lumière du matin",
                    ),
                    (
                        "Problème",
                        0,
                        "Moi, chaque matin, c’était la même chose : peau terne, "
                        "et une étagère pleine de flacons.",
                        "Gros plan miroir, moue fatiguée",
                    ),
                    (
                        "Solution",
                        0,
                        f"Maintenant, c’est {p}, quelques gouttes, et c’est tout.",
                        "Application sur la joue",
                    ),
                    (
                        "Preuve",
                        0,
                        "Les clientes parlent d’une texture légère qui pénètre vite, "
                        "sans effet gras.",
                        "Macro sur la peau, reflet doux",
                    ),
                    (
                        "Bénéfice",
                        0,
                        "Ma routine prend deux minutes, et je me sens bien dans "
                        "ma peau, même sans maquillage.",
                        "Rire, café du matin",
                    ),
                    (
                        "CTA",
                        0,
                        f"{cta}Le lien est juste en dessous, foncez.",
                        "Pointe le flacon, regard caméra",
                    ),
                ],
                [
                    ("Hook", 0, "Ma mère avait raison depuis le début.", "Salon, lumière dorée"),
                    (
                        "Tension",
                        0,
                        "J’ai tout essayé, les crèmes chères, les astuces de "
                        "TikTok, et rien ne me convenait vraiment.",
                        "Plan serré, regard bas",
                    ),
                    (
                        "Retournement",
                        0,
                        f"Puis j’ai découvert {p}, et j’ai enfin "
                        "trouvé une routine simple que je garde.",
                        "Packshot dans la main",
                    ),
                    (
                        "Preuve",
                        0,
                        "Et je ne suis pas la seule : les avis parlent tous de "
                        "cette sensation de douceur.",
                        "Défilement d’avis flouté",
                    ),
                    (
                        "CTA",
                        0,
                        f"{cta}Commandez aujourd’hui, le lien est en dessous.",
                        "Mère et fille, sourire",
                    ),
                ],
            ]


def example(brief: Brief) -> dict[str, Any]:
    """Un Draft valide pour ce brief : rôles du Studio, offre reprise, aucun prix."""
    product = str(brief.product.get("nom") or "ce produit")
    roles = brief.allowed
    versions = []
    for index, lines in enumerate(_lines(brief.kind, product, _cta(brief))):
        letter = "AB"[index]
        beats = [
            {
                "key": key,
                "speaker_role": roles[who % len(roles)] if roles and who is not None else None,
                "text": text,
                "direction": direction,
            }
            for key, who, text, direction in lines
        ]
        name = NAMES.get(brief.kind, NAMES[ScriptKind.MONOLOGUE])[index]
        keys = " → ".join(line[0] for line in lines)
        versions.append(
            {
                "name": f"Version {letter} — {name}",
                "summary": f"Exemple du mode factice : {keys}.",
                "beats": beats,
            }
        )
    hooks = [
        "Arrêtez d’acheter quatre produits.",
        "Personne ne m’avait dit ça…",
        "Ma mère avait raison depuis le début.",
        "Votre peau mérite plus simple.",
    ]
    return {"versions": versions, "hooks": hooks}
