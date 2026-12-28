"""Scripts d'exemple du mode factice (aucune IA appelée) : lisibles, et conformes aux règles.

Ils ne servent qu'au développement et aux tests ; ils ne sont jamais envoyés à une vraie IA.
"""

from typing import Any

from app.modules.catalog.rules import ScriptKind
from app.modules.creative.context import Brief
from app.modules.creative.rules import ScriptPart

HOOK, BODY, CTA = ScriptPart
Line = tuple[ScriptPart, int | None, str, str]  # partie, rôle (None : voix off), texte, direction
Example = tuple[str, list[Line]]  # nom de la version, répliques


def _offer(brief: Brief) -> str:
    offer = str(brief.settings.get("offer") or "").strip().rstrip(".")
    return f"{offer[:1].upper()}{offer[1:]}. " if offer else ""


def _dialogue(p: str, offer: str) -> list[Example]:
    return [
        (
            "Le débat",
            [
                (HOOK, 0, "Sois honnête : tu mets quoi le matin ?", "Plan large du plateau"),
                (BODY, 1, "Rien du tout ! De l’eau, et ma bonne humeur.", "Gros plan, rire"),
                (
                    BODY,
                    0,
                    "Justement, avec le soleil et la poussière d’ici, la peau fatigue vite. "
                    f"Moi, j’ai adopté {p}.",
                    "Gros plan au micro, puis elle montre le flacon",
                ),
                (BODY, 1, "Et ça ne colle pas ? Le gras, non merci.", "Sourcil levé, sceptique"),
                (BODY, 0, "Texture légère, promis. Touche.", "Une goutte sur la main du co-hôte"),
                (CTA, 0, f"{offer}Le lien est dans la description.", "Les deux face caméra"),
            ],
        ),
        (
            "La confidence",
            [
                (HOOK, 1, "Tout le monde parle de ta peau.", "Plan à deux"),
                (
                    BODY,
                    0,
                    "Il y a quelques mois, je n’osais plus me filmer sans filtre. "
                    f"Ma mère m’a dit : reviens au naturel. J’ai trouvé {p}.",
                    "Gros plan, confidence, puis flacon en main",
                ),
                (BODY, 1, "Bon, d’accord, je le teste cette semaine.", "Il prend le flacon"),
                (CTA, 1, f"{offer}Le lien est juste en dessous.", "Les deux rient"),
            ],
        ),
        (
            "Le pari",
            [
                (
                    HOOK,
                    0,
                    "Je parie que tu vas changer d’avis.",
                    "Elle pose le flacon sur la table",
                ),
                (BODY, 1, "Moi ? Les soins, ce n’est pas mon truc.", "Bras croisés, sourire"),
                (
                    BODY,
                    0,
                    f"C’est {p}. Quelques gouttes, tu masses, et tu me dis.",
                    "Gros plan sur les mains",
                ),
                (BODY, 1, "Ah… c’est doux. Bon, tu as gagné.", "Il touche sa joue, surpris"),
                (CTA, 0, f"{offer}À vous d’essayer, le lien est en dessous.", "Face caméra"),
            ],
        ),
    ]


def _interview(p: str, offer: str) -> list[Example]:
    return [
        (
            "La question piège",
            [
                (HOOK, 0, "C’est quoi votre secret beauté ?", "Présentatrice face caméra"),
                (BODY, 1, "Mon secret ? Dormir, et boire de l’eau !", "Passant hilare"),
                (BODY, 2, "Franchement, j’essaie des choses.", "Passante haussant les épaules"),
                (BODY, 0, f"Et si je vous fais découvrir {p} ?", "Elle tend le flacon"),
                (BODY, 2, "Attends… ça sent bon, et c’est léger.", "Elle teste sur sa main"),
                (CTA, 0, f"{offer}Le lien est en bio !", "Groupe qui rit"),
            ],
        ),
        (
            "La découverte",
            [
                (HOOK, 0, "Vous faites quoi pour votre peau ?", "Avenue animée"),
                (BODY, 1, "Rien de spécial, du savon et c’est parti.", "Passant pressé"),
                (BODY, 0, f"Je vous présente {p}, essayez.", "Gros plan sur le flacon"),
                (BODY, 1, "Ah oui, c’est doux. Je vais le montrer à ma sœur.", "Il sourit"),
                (CTA, 0, f"{offer}Commandez avec le lien en bio.", "Face caméra"),
            ],
        ),
        (
            "Le sceptique",
            [
                (HOOK, 0, "Qui n’y croit pas du tout ?", "Micro tendu vers un groupe"),
                (BODY, 1, "Moi ! On m’a déjà tout promis.", "Il lève la main"),
                (BODY, 0, f"Pas de promesse : touchez {p}.", "Une goutte sur sa main"),
                (BODY, 2, "Regarde sa tête, il est convaincu !", "Son amie éclate de rire"),
                (CTA, 0, f"{offer}Faites le test aussi, lien en bio.", "Face caméra"),
            ],
        ),
    ]


def _scenes(p: str, offer: str) -> list[Example]:
    return [
        (
            "Le secret",
            [
                (HOOK, 0, "Pourquoi tu caches ce paquet ?", "Salon, nuit, lumière bleue"),
                (BODY, 1, "Ce n’est rien… tu vas comprendre, attends.", "Il évite son regard"),
                (BODY, 0, "Je veux comprendre maintenant, pas demain !", "Confrontation"),
                (
                    BODY,
                    2,
                    f"Il voulait te faire une surprise : {p}.",
                    "La belle-mère entre avec le flacon",
                ),
                (BODY, 0, "Tu m’avais écoutée… Merci.", "Réconciliation sur le canapé"),
                (CTA, None, f"{offer}Lien en description.", "Packshot, texte à l’écran"),
            ],
        ),
        (
            "Le miroir",
            [
                (HOOK, 0, "Je n’ai pas envie de sortir.", "Chambre, matin gris, devant le miroir"),
                (BODY, 2, f"Ma fille, essaie {p}, comme je te l’ai dit.", "Elle pose le flacon"),
                (BODY, 0, "Tu avais raison, je me sens prête.", "Sourire, lumière dorée"),
                (CTA, None, f"{offer}Commandez maintenant.", "Packshot"),
            ],
        ),
        (
            "Le message",
            [
                (HOOK, 1, "Elle a vu ton message.", "Cour de la maison, téléphone à la main"),
                (BODY, 0, "Qui t’écrit à cette heure ?", "Elle s’approche, inquiète"),
                (BODY, 1, "La boutique. Je t’ai commandé quelque chose.", "Il tend un paquet"),
                (BODY, 0, f"{p}… Celui dont je parlais !", "Elle ouvre le paquet, émue"),
                (CTA, None, f"{offer}Faites plaisir aussi, lien en description.", "Packshot"),
            ],
        ),
    ]


def _voice(p: str, offer: str) -> list[Example]:
    return [
        (
            "Le vocal de la copine",
            [
                (HOOK, 0, "Ma chérie, il faut qu’on parle !", "Message vocal, ton excité"),
                (BODY, 1, "Quoi encore ?? 😅", "Message écrit"),
                (
                    BODY,
                    0,
                    f"{p}. Quelques gouttes le matin, c’est tout. Ma peau est toute douce !",
                    "Message vocal",
                ),
                (BODY, 0, "[photo du flacon]", "Photo du produit dans la conversation"),
                (
                    CTA,
                    1,
                    f"Je commande ce soir. {offer}".strip(),
                    "Message écrit, puis écran de fin",
                ),
            ],
        ),
        (
            "Le secret",
            [
                (HOOK, 1, "Dis-moi, c’est quoi ton secret ?", "Message écrit"),
                (
                    BODY,
                    0,
                    f"Je n’ai pas de secret, juste {p}, tous les matins.",
                    "Message vocal, ton complice",
                ),
                (BODY, 0, "[photo du flacon]", "Photo dans la conversation"),
                (
                    CTA,
                    1,
                    f"Envoie-moi le lien. {offer}".strip(),
                    "Message écrit, puis écran de fin",
                ),
            ],
        ),
        (
            "La photo",
            [
                (HOOK, 1, "C’est toi sur la photo ??", "Message écrit"),
                (BODY, 0, "Oui ! Et sans filtre, je te jure.", "Message vocal, rire"),
                (BODY, 1, "Tu as changé quoi ?", "Message écrit"),
                (BODY, 0, f"Juste {p}, et un peu de patience.", "Message vocal"),
                (CTA, 0, f"{offer}Je t’envoie le lien.", "Message vocal, puis écran de fin"),
            ],
        ),
    ]


def _voiceover(p: str, offer: str) -> list[Example]:
    return [
        (
            "Trois gestes",
            [
                (HOOK, None, "Un seul flacon. Trois gestes.", "Packshot héro"),
                (
                    BODY,
                    None,
                    "Quelques gouttes au creux de la main. On chauffe entre les paumes. "
                    "On tapote doucement, sans frotter. Les clientes parlent d’une texture "
                    "légère, vite absorbée, qui laisse la peau confortable toute la journée.",
                    "Mains et compte-gouttes, application sur la joue, macro de la texture",
                ),
                (CTA, None, f"{p}. {offer}Lien juste en dessous.", "Packshot et offre"),
            ],
        ),
        (
            "Plus simple",
            [
                (HOOK, None, "Votre routine, en plus simple.", "Étagère qui se vide"),
                (
                    BODY,
                    None,
                    f"Voici {p}, pensé pour le quotidien. Un geste le matin, un geste le soir, "
                    "et rien d’autre à retenir. La peau reste confortable, même quand il fait "
                    "chaud et que la journée est longue.",
                    "Packshot tournant, puis plans de vie en lumière dorée",
                ),
                (CTA, None, f"{offer}Commandez maintenant.", "Écran de fin"),
            ],
        ),
        (
            "De tout près",
            [
                (HOOK, None, "Regardez cette goutte de près.", "Macro, goutte au ralenti"),
                (
                    BODY,
                    None,
                    "Elle glisse, elle s’étale, elle disparaît. Pas de film gras, pas de "
                    f"traces. C’est toute l’idée de {p} : un soin que l’on oublie, sur une "
                    "peau que l’on a envie de toucher.",
                    "La goutte glisse sur la peau, la main l’étale, sourire en fin de plan",
                ),
                (CTA, None, f"{offer}Essayez-le, le lien est en dessous.", "Packshot et offre"),
            ],
        ),
    ]


def _monologue(p: str, offer: str) -> list[Example]:
    return [
        (
            "Routine",
            [
                (
                    HOOK,
                    0,
                    "Arrêtez d’acheter quatre produits.",
                    "Face caméra, salle de bain, lumière du matin",
                ),
                (
                    BODY,
                    0,
                    "Moi, chaque matin, c’était la même chose : peau terne, et une étagère "
                    f"pleine de flacons. Maintenant, c’est {p}, quelques gouttes, et c’est tout. "
                    "La texture est légère, elle pénètre vite, sans effet gras. Ma routine prend "
                    "deux minutes, et je me sens bien, même sans maquillage.",
                    "Gros plan miroir, application sur la joue, macro sur la peau, café du matin",
                ),
                (
                    CTA,
                    0,
                    f"{offer}Le lien est juste en dessous, foncez.",
                    "Pointe le flacon, regard caméra",
                ),
            ],
        ),
        (
            "Héritage",
            [
                (HOOK, 0, "Ma mère avait raison depuis le début.", "Salon, lumière dorée"),
                (
                    BODY,
                    0,
                    "J’ai tout essayé, les crèmes chères, les astuces de TikTok, et rien ne me "
                    f"convenait vraiment. Puis j’ai découvert {p}, et j’ai enfin une routine "
                    "simple que je garde. Et je ne suis pas la seule : les avis parlent tous de "
                    "cette sensation de douceur.",
                    "Plan serré, regard bas, puis packshot en main et défilement d’avis flouté",
                ),
                (
                    CTA,
                    0,
                    f"{offer}Commandez aujourd’hui, le lien est en dessous.",
                    "Mère et fille, sourire",
                ),
            ],
        ),
        (
            "Sans filtre",
            [
                (HOOK, 0, "Je me filme sans filtre, exprès.", "Selfie, lumière naturelle"),
                (
                    BODY,
                    0,
                    "Avant, je ne publiais rien sans retoucher. J’avais la peau qui tirait dès "
                    f"midi. Une amie m’a prêté {p}, et j’ai adoré le geste : trois gouttes, je "
                    "masse, je sors. Ce n’est pas magique, c’est juste agréable, et ça me donne "
                    "envie de prendre soin de moi.",
                    "Elle approche le téléphone, montre le flacon, masse, puis sort de chez elle",
                ),
                (
                    CTA,
                    0,
                    f"{offer}Si vous hésitez encore, le lien est là.",
                    "Clin d’œil, flacon près du visage",
                ),
            ],
        ),
    ]


EXAMPLES = {
    ScriptKind.MONOLOGUE: _monologue,
    ScriptKind.DIALOGUE: _dialogue,
    ScriptKind.INTERVIEW: _interview,
    ScriptKind.SCENES: _scenes,
    ScriptKind.VOICE: _voice,
    ScriptKind.VOICEOVER: _voiceover,
}


def example(brief: Brief) -> dict[str, Any]:
    """Un Draft valide pour ce brief : rôles du Studio, offre reprise, aucun prix."""
    product = str(brief.product.get("nom") or "ce produit")
    roles = brief.allowed
    versions = [
        {
            "name": f"Version {letter} — {name}",
            "summary": f"Exemple du mode factice : « {lines[0][2]} »",
            "beats": [
                {
                    "key": part.value,
                    "speaker_role": roles[who % len(roles)] if roles and who is not None else None,
                    "text": text,
                    "direction": direction,
                }
                for part, who, text, direction in lines
            ],
        }
        for letter, (name, lines) in zip(
            "ABC", EXAMPLES[brief.kind](product, _offer(brief)), strict=True
        )
    ]
    hooks = [
        "Arrêtez d’acheter quatre produits.",
        "Personne ne m’avait dit ça…",
        "Ma mère avait raison depuis le début.",
        "Votre peau mérite plus simple.",
    ]
    return {"versions": versions, "hooks": hooks}
