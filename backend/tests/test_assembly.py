# ruff: noqa: F401, F811
"""Étape Aperçu & Export : sous-titres, assemblage du MP4, réglages, prix et historique.

Les fixtures viennent de test_casting.py et test_generation.py. Les MP4 sont vraiment assemblés, à
partir des vidéos d'exemple des fournisseurs factices.
"""

import io
import uuid
from array import array
from itertools import pairwise
from threading import Event
from typing import Any

import av
import pytest
from PIL import ImageChops, ImageFont
from sqlalchemy import func, select, update

from app.modules.accounts.models import Workspace
from app.modules.ai_gateway.fake import sample_video, sample_voice
from app.modules.assembly import handlers
from app.modules.assembly.captions import Cue, cues, srt
from app.modules.assembly.engine import Clip, Film, StoppedError, render
from app.modules.assembly.models import Render
from app.modules.assembly.rules import (
    CAPTION_STYLES,
    CTA_MAX,
    FONT_FAMILIES,
    BannerLook,
    Period,
    Spot,
    SubtitleStyle,
    default_cta,
    export_quality,
    file_name,
    font_file,
    layout_of,
    output_size,
    parts_of,
)
from app.modules.assembly.subtitles import banner_lines, script
from app.modules.catalog.rules import VideoQuality
from app.modules.credits.models import CreditAccount
from app.modules.generation.models import ShotGeneration
from app.modules.generation.rules import Word
from app.modules.jobs.models import Job
from app.modules.jobs.rules import JobStatus
from app.modules.jobs.runner import Tools
from app.modules.media.models import Media
from app.modules.media.probe import UnreadableMediaError, av_metadata
from app.modules.media.rules import MediaKind, MediaSource
from app.modules.media.service import save_generated_media
from app.modules.media.sound import decode
from app.modules.music.models import MusicTrack
from app.modules.projects.models import Project
from app.modules.projects.rules import ProjectRatio
from tests.test_casting import Json, aicha, available, client, kofi, run, storage, worker
from tests.test_generation import Calls, calls, film
from tests.test_generation import Film as Generation
from tests.test_media import FakeStorage
from tests.test_products import User

# ── Sous-titres ─────────────────────────────────────────────────────────────


def texts(lines: list[Cue]) -> list[str]:
    return [line["text"] for line in lines]


def at(start_ms: int, end_ms: int, text: str) -> Cue:
    """Une ligne, ses mots de même durée."""
    said = text.split()
    each = (end_ms - start_ms) // len(said)
    words = [
        Word(text=w, start_ms=start_ms + n * each, end_ms=start_ms + (n + 1) * each)
        for n, w in enumerate(said)
    ]
    return Cue(start_ms=start_ms, end_ms=end_ms, text=text, words=words)


def test_lignes_courtes_coupees_au_bon_endroit() -> None:
    said = "Marre des protège-tibias qui glissent ? C'est doux pour la peau, et très léger."
    lines = cues(said, [], 5000, 6000)
    assert texts(lines) == [
        "Marre des protège-tibias",
        "qui glissent\u00a0?",
        "C'est doux",
        "pour la peau,",
        "et très léger.",
    ]
    assert all(1 <= len(line["words"]) <= 4 for line in lines)
    assert texts(cues("Commandez avec la livraison gratuite.", [], 3000, 3000)) == [
        "Commandez avec",
        "la livraison gratuite.",
    ]
    # Sans horodatage : jusqu’à la fin de la voix, sans jamais se chevaucher.
    assert lines[0]["start_ms"] == 0 and lines[-1]["end_ms"] == 5100
    assert all(a["end_ms"] <= b["start_ms"] for a, b in pairwise(lines))


def test_lignes_calees_sur_les_mots_de_la_voix() -> None:
    spoken = [
        Word(text="Salut", start_ms=400, end_ms=700),
        Word(text="Ama", start_ms=700, end_ms=1100),
        Word(text="!", start_ms=1100, end_ms=1300),
        Word(text="Ça", start_ms=2500, end_ms=2700),
        Word(text="va", start_ms=2700, end_ms=3000),
        Word(text="?", start_ms=3000, end_ms=3050),
    ]
    first, second = cues("Salut Ama ! Ça va ?", spoken, 3050, 4000)
    # Chaque ligne commence avec son premier mot, et disparaît pendant un silence.
    assert (first["text"], first["start_ms"], first["end_ms"]) == ("Salut Ama\u00a0!", 400, 1200)
    assert (second["text"], second["start_ms"], second["end_ms"]) == ("Ça va\u00a0?", 2500, 3100)
    # Mots d'un autre texte : ignorés, le moment est estimé.
    assert cues("Bonjour à tous.", spoken, 3050, 4000)[0]["start_ms"] == 0


def test_lignes_cas_limites() -> None:
    assert cues("", [], 3000, 3000) == [] and cues("   ", [], 3000, 3000) == []
    assert texts(cues("Il a dit « oui » !", [], 3000, 3000)) == [
        "Il a dit «\u00a0oui\u00a0»\u00a0!"
    ]
    # Voix courte complétée par du silence : le texte ne reste pas à l'écran jusqu'au bout.
    assert cues("Essayez-les.", [], 3000, 3000)[-1]["end_ms"] < 2000
    # Plus longue que la vidéo, ou sans durée connue : jamais au-delà de l'image.
    assert cues("Ils sont très légers.", [], 9000, 4000)[-1]["end_ms"] == 4000
    assert cues("Ils sont très légers.", [], 0, 4000)[-1]["end_ms"] == 4000
    # Un mot plus long que la limite n'est pas coupé.
    assert texts(cues("Anticonstitutionnellement-vôtre-toujours", [], 4000, 4000)) == [
        "Anticonstitutionnellement-vôtre-toujours"
    ]


def test_texte_corrige_cale_sur_la_voix() -> None:
    said = "Stop aux bleus. Le Chin Gardian protège."
    spoken = at(400, 3600, said)["words"]

    def shown(text: str) -> dict[str, tuple[int, int]]:
        lines = cues(said, spoken, 3600, 5000, text)
        words = [w for line in lines for w in line["words"]]
        assert " ".join(w["text"] for w in words) == text
        assert all(a["end_ms"] <= b["start_ms"] for a, b in pairwise(words))
        return {w["text"]: (w["start_ms"], w["end_ms"]) for w in words}

    before = shown(said)
    # Un mot corrigé garde son moment ; deux mots réunis prennent celui des deux.
    assert shown("Stop aux chocs. Le Chin Gardian protège.")["chocs."] == before["bleus."]
    joined = shown("Stop aux bleus. Le ShinGuardian protège.")
    assert joined["ShinGuardian"] == (before["Chin"][0], before["Gardian"][1])
    assert joined["protège."] == before["protège."]
    # Un mot retiré laisse les autres en place ; un mot ajouté se glisse à côté du précédent.
    assert shown("Stop aux bleus. Le Gardian protège.")["Gardian"] == before["Gardian"]
    added = shown("Oui, stop aux bleus. Le Chin Gardian te protège vraiment bien.")
    assert added["aux"] == before["aux"] and added["Chin"] == before["Chin"]
    assert before["protège."][1] < added["bien."][1] <= 5000  # dans le silence qui suit
    first = shown("Alors Stop aux bleus. Le Chin Gardian protège.")
    assert first["Alors"][0] == 0 and first["Stop"][1] == before["Stop"][1]
    assert cues(said, spoken, 3600, 5000, " \n ") == []
    # Les retours à la ligne saisis ne comptent pas.
    assert texts(cues(said, spoken, 3600, 5000, said.replace(" ", "\n"))) == texts(
        cues(said, spoken, 3600, 5000)
    )


def test_fichier_srt_de_la_video_entiere() -> None:
    first, second = [at(0, 1500, "Salut")], [at(250, 2000, "Ça va ?")]
    assert srt([(3042, first), (61_000, []), (5000, second)]) == (
        "1\n00:00:00,000 --> 00:00:01,500\nSalut\n\n2\n00:01:04,292 --> 00:01:06,042\nÇa va ?\n"
    )
    assert srt([(3000, [])]) == ""


def test_mot_surligne_ou_seul_selon_le_style() -> None:
    def events(style: SubtitleStyle, line: Cue) -> list[list[str]]:
        text = script((480, 854), layout_of("9:16"), style, [line], None, 3)
        assert text is not None
        rows = [r.split(",", 4) for r in text.splitlines() if r.startswith("Dialogue")]
        return [[start, end, shown] for _, start, end, _, shown in rows]

    line = at(200, 1000, "Ça {marche} bien l’été")
    highlighted = events("big_center", line)
    assert [e[:2] for e in highlighted] == [
        ["0:00:00.20", "0:00:00.40"],
        ["0:00:00.40", "0:00:00.60"],
        ["0:00:00.60", "0:00:00.80"],
        ["0:00:00.80", "0:00:01.00"],
    ]
    # Un texte saisi n'est jamais lu comme une commande.
    assert highlighted[1][2] == "Ça {\\c&H33C6FF&}(marche){\\c&HFFFFFF&} bien l’été"
    assert [e[2].split("}")[-1] for e in events("word_by_word", line)] == [
        "Ça",
        "(marche)",
        "bien",
        "l’été",
    ]
    assert events("discreet_bottom", line) == [
        ["0:00:00.20", "0:00:01.00", "Ça (marche) bien l’été"]
    ]


@pytest.mark.parametrize("ratio", list(ProjectRatio))
def test_rien_sous_l_interface_des_reseaux(ratio: ProjectRatio) -> None:
    layout = layout_of(ratio)
    width, height = output_size("480p", ratio)
    banner_top = layout.cta_bottom + 2.18 * layout.cta_size * min(width, height) / height
    for place in layout.styles.values():
        assert place.over_cta >= banner_top  # au-dessus du bandeau
        assert place.bottom >= layout.covered_bottom
    assert layout.cta_bottom >= layout.covered_bottom and layout.side >= layout.covered_right
    if ratio == ProjectRatio.VERTICAL:
        assert layout.covered_bottom >= 0.2


def test_bandeau_tire_de_l_offre() -> None:
    assert default_cta(" livraison  gratuite. ") == "Commander — livraison gratuite"
    assert default_cta(None) == default_cta("x" * CTA_MAX) == "Commander"


# ── Assemblage ──────────────────────────────────────────────────────────────


def made(*clips: Clip, **options: Any) -> bytes:
    ratio = options.pop("ratio", "9:16")
    size = output_size(options.pop("quality", "480p"), ratio)
    settings = {
        "style": "big_center",
        "cta": None,
        "music": None,
        "music_volume": 0.0,
        "video_volume": 1.0,
    } | options
    film = Film(list(clips), size, layout_of(ratio), **settings)
    return render(film, lambda _: None, Event())


def loudness(content: bytes, start_s: float, end_s: float) -> float:
    sound: array[int] = decode(content, rate=16_000)
    part = sound[int(start_s * 16_000) : int(end_s * 16_000)]
    return float((sum(v * v for v in part) / len(part)) ** 0.5)


def picture(content: bytes, at_s: float) -> Any:
    with av.open(io.BytesIO(content), mode="r") as source:
        for frame in source.decode(video=0):
            if frame.time is not None and frame.time >= at_s:
                return frame.to_image()
    raise AssertionError("image absente")


def test_qualite_proposee_et_taille_du_fichier() -> None:
    assert [export_quality(q) for q in VideoQuality] == ["480p", "480p", "720p", "1080p", "1080p"]
    assert output_size("720p", "9:16") == (720, 1280)
    clip = Clip(sample_video(1, "9:16", 1), None, [])
    for quality, ratio, size in (
        ("480p", "9:16", (480, 854)),
        ("720p", "4:5", (720, 900)),
        ("1080p", "1:1", (1080, 1080)),
    ):
        assert picture(made(clip, quality=quality, ratio=ratio), 0).size == size


def test_video_finale_image_son_et_duree() -> None:
    talking = Clip(sample_video(1, "9:16", 2, voice_s=2), None, [])
    silent = Clip(sample_video(2, "9:16", 2), sample_voice(1, 1), [])
    steps: list[float] = []
    size, layout = (480, 854), layout_of("9:16")
    film = Film([talking, silent], size, layout, "big_center", None, None, 0, 1)
    content = render(film, steps.append, Event())
    with av.open(io.BytesIO(content), mode="r") as source:
        kinds = {s.type: float(s.duration * s.time_base) for s in source.streams}  # type: ignore
        assert [s.codec_context and s.codec_context.name for s in source.streams] == ["h264", "aac"]
    # Image et son ont la même durée, celle des deux plans.
    assert kinds == {"video": pytest.approx(4, abs=0.1), "audio": pytest.approx(4, abs=0.1)}
    assert content.find(b"moov") < content.find(b"mdat")  # lisible sans tout télécharger
    assert steps == sorted(steps) and steps[-1] == 1
    # Voix de la première vidéo, voix off posée sur la seconde, puis silence.
    assert loudness(content, 0.2, 1.8) > 500 and loudness(content, 2.1, 2.9) > 500
    assert loudness(content, 3.4, 3.9) < 50


def gap(a: Any, b: Any, box: tuple[int, int, int, int] | None = None) -> float:
    """Part des points nettement différents entre deux images."""
    one, two = (image.crop(box).convert("L").tobytes() for image in (a, b))
    different = sum(abs(x - y) > 60 for x, y in zip(one, two, strict=True))
    return float(different / len(one))


@pytest.mark.parametrize("style", list(CAPTION_STYLES))
def test_textes_poses_au_bon_moment(style: SubtitleStyle) -> None:
    video = sample_video(1, "9:16", 2)
    plain = made(Clip(video, None, []))
    titled = made(
        Clip(video, None, [at(500, 1000, "Déjà prêt")]),
        Clip(video, None, [], shows_cta=True),
        cta="Commander",
        style=style,
    )
    # Le sous-titre arrive et part à 100 ms près ; le bandeau n'est que sur son plan.
    for at_s, shown in ((0.4, False), (0.6, True), (0.9, True), (1.1, False), (1.9, False)):
        assert (gap(picture(titled, at_s), picture(plain, at_s)) > 0.002) == shown, at_s
    assert gap(picture(titled, 3), picture(plain, 1)) > 0.01


def test_bandeau_en_fondu_sans_rallonger_la_video() -> None:
    video = sample_video(1, "9:16", 2)
    clips = [Clip(video, None, []), *[Clip(video, None, [], shows_cta=True)] * 2]
    plain, titled = made(*clips), made(*clips, cta="Commander — dès 5 €")
    lengths = [av_metadata(io.BytesIO(c), MediaKind.VIDEO).duration_ms for c in (plain, titled)]
    assert lengths[0] == lengths[1]
    box = (200, 610, 280, 640)
    starting, full, next_clip = (
        gap(picture(titled, at_s), picture(plain, at_s), box) for at_s in (2.05, 3, 4.05)
    )
    assert starting < full / 2  # en fondu au début, puis entier, sans repartir au plan suivant
    assert next_clip == pytest.approx(full, abs=0.1) and full > 0.3


def test_bandeau_au_moment_choisi() -> None:
    assert parts_of(Period(start_ms=0), [2000, 3000]) == [(0, 2000), (0, 3000)]
    assert parts_of(Period(start_ms=1500, end_ms=2500), [2000, 3000]) == [(1500, 2000), (0, 500)]
    assert parts_of(Period(start_ms=2000, end_ms=9000), [2000, 3000]) == [None, (0, 3000)]

    video, box = sample_video(1, "9:16", 2), (200, 610, 280, 640)
    parts = parts_of(Period(start_ms=1000, end_ms=3000), [2000, 2000])
    plain = made(*[Clip(video, None, [])] * 2)
    titled = made(
        *[Clip(video, None, [], shows_cta=True, cta_part=part) for part in parts], cta="Commander"
    )
    before, full, next_clip, after = (
        gap(picture(titled, at_s), picture(plain, at_s), box) for at_s in (0.9, 1.8, 2.05, 3.1)
    )
    # Rien avant ni après ; aucun nouveau fondu en passant d'un plan à l'autre.
    assert before < full / 10 and after < full / 10 and full > 0.3
    assert next_clip == pytest.approx(full, abs=0.1)


def test_video_entierement_muette() -> None:
    content = made(Clip(sample_video(1, "1:1", 2), None, []), ratio="1:1")
    assert loudness(content, 0, 1.9) == 0


def test_musique_sous_la_voix_et_en_boucle() -> None:
    clips = [Clip(sample_video(1, "1:1", 3), sample_voice(1, 1), [])]
    music = sample_voice(4, 1)
    with_music = made(*clips, ratio="1:1", music=music, music_volume=0.5)
    alone = made(*clips, ratio="1:1")
    assert loudness(with_music, 1.5, 2) > 10 * max(loudness(alone, 1.5, 2), 1)
    assert loudness(with_music, 2.9, 3) < loudness(with_music, 1.5, 2)  # s'éteint à la fin
    assert made(*clips, ratio="1:1", music=music, music_volume=0) == alone


def test_musique_baisse_sous_la_voix_ou_pas() -> None:
    clip = Clip(sample_video(1, "1:1", 4), sample_voice(1, 2), [])
    options = {"ratio": "1:1", "music": sample_voice(4, 3), "music_volume": 1.0}
    ducked, steady = made(clip, **options), made(clip, **options, ducks=False)
    # Part du son sous la voix, comparée au moment où la musique est seule.
    parts = [loudness(c, 0.5, 1.5) / loudness(c, 2.6, 3) for c in (ducked, steady)]
    assert parts[0] < 0.8 * parts[1]


def test_nom_du_fichier() -> None:
    name = file_name("Lumi Skin", "Sérum Éclat & Co.", "UGC Studio", "9:16", 3)
    assert name == "LUMI-SKIN_SERUM-ECLAT-CO_UGC_9x16_v3"
    assert file_name(None, "シャツ", "Studio", "1:1", 1) == "STUDIO_1x1_v1"


def test_volume_des_voix() -> None:
    clip = Clip(sample_video(1, "1:1", 3, voice_s=3), None, [])
    full = loudness(made(clip, ratio="1:1"), 0.5, 2.5)
    half = loudness(made(clip, ratio="1:1", video_volume=0.5), 0.5, 2.5)
    assert half == pytest.approx(full / 2, rel=0.1)
    assert loudness(made(clip, ratio="1:1", video_volume=0), 0, 2.9) == 0
    # Voix coupée : il ne reste que la musique.
    music = {"music": sample_voice(4, 3), "music_volume": 0.5}
    assert loudness(made(clip, ratio="1:1", video_volume=0, **music), 0.5, 2) > 500


def test_volume_d_un_seul_plan() -> None:
    """Le volume d'un plan s'entend dans le fichier, sans toucher aux autres."""
    video, silent = sample_video(1, "1:1", 2, voice_s=2), sample_video(1, "1:1", 2)
    plans = [(video, None), (video, None), (silent, sample_voice(1, 2)), (video, None)]

    def levels(*volumes: float | None) -> list[float]:
        clips = [Clip(*p, [], volume=v) for p, v in zip(plans, volumes, strict=True)]
        content = made(*clips, ratio="1:1")
        return [loudness(content, 2 * n + 0.3, 2 * n + 1.7) for n in range(len(clips))]

    usual, changed = levels(None, None, None, None), levels(0.3, None, 0, 1.5)
    parts = [after / before for after, before in zip(changed, usual, strict=True)]
    assert parts == [
        pytest.approx(0.3, abs=0.03),
        pytest.approx(1, abs=0.03),
        0,
        pytest.approx(1.5, abs=0.15),
    ]


@pytest.mark.parametrize("style", list(CAPTION_STYLES))
def test_textes_deplaces_au_meme_endroit_que_dans_l_apercu(style: SubtitleStyle) -> None:
    def where(**options: Any) -> tuple[float, float, float, float]:
        """Cadre de ce qui a été écrit, en parts de l'image."""
        line = [] if "cta" in options else [at(0, 1000, "Oui")]
        clip = Clip(video, None, line, "cta" in options, options.pop("place", None))
        image = picture(made(clip, style=style, **options), 0.7).convert("L")
        changed = ImageChops.difference(image, plain).point(lambda v: 255 * (v > 60))
        box = changed.getbbox()
        assert box
        return box[0] / 480, box[1] / 854, box[2] / 480, box[3] / 854

    video = sample_video(1, "9:16", 1)
    plain = picture(made(Clip(video, None, [])), 0.7).convert("L")
    spot = Spot(x=0.3, bottom=0.8)
    left, top, right, bottom = where(place=spot)
    assert (left + right) / 2 == pytest.approx(0.3, abs=0.02)
    assert 0.1 < top < bottom < 0.2
    # Un long mot près du bord reste entier dans l'image.
    left, top, right, bottom = where(cta="Commander", cta_place=Spot(x=0.7, bottom=0.5))
    assert (left + right) / 2 == pytest.approx(0.7, abs=0.02) and right < 0.98
    assert bottom == pytest.approx(0.5, abs=0.01)


def test_taille_des_sous_titres_d_un_seul_plan() -> None:
    video = sample_video(1, "9:16", 1)
    plain = picture(made(Clip(video, None, [])), 0.7).convert("L")

    def box(size: float, text: str = "Oui") -> tuple[int, int, int, int]:
        clip = Clip(video, None, [at(0, 1000, text)], text_size=size)
        image = picture(made(clip), 0.7).convert("L")
        found = ImageChops.difference(image, plain).point(lambda v: 255 * (v > 60)).getbbox()
        assert found
        return found

    small, usual, big = (box(size) for size in (0.5, 1, 2))
    tall = usual[3] - usual[1]
    assert (small[3] - small[1]) / tall == pytest.approx(0.5, abs=0.1)
    assert (big[3] - big[1]) / tall == pytest.approx(2, abs=0.15)
    assert big[1] < usual[1]  # il grandit vers le haut
    # Un long mot reste entier dans l'image.
    left, _, right, _ = box(2, "Anticonstitutionnellement")
    assert 5 < left < right < 475


def test_bandeau_forme_couleurs_et_taille() -> None:
    clip = Clip(sample_video(1, "9:16", 1), None, [], shows_cta=True)
    spot = Spot(x=0.5, bottom=0.5)

    def drawn(**look: Any) -> tuple[Any, tuple[int, int, int], tuple[int, int, int]]:
        """L'image, un point du fond près du bord gauche, et un point du coin."""
        image = picture(made(clip, cta="OK", cta_place=spot, cta_look=BannerLook(**look)), 0.8)
        letters = 480 * 0.047 * look.get("size", 100) / 100
        left = 240 - letters * (1.03 + 0.72)
        return (
            image,
            image.getpixel((round(left + letters * 0.5), round(427 - letters * 1.09))),
            image.getpixel((round(left + 2), round(427 - letters * 2.18 + 2))),
        )

    def near(a: tuple[int, int, int], b: tuple[int, int, int]) -> bool:
        return all(abs(x - y) < 45 for x, y in zip(a, b, strict=True))

    red = (229, 52, 43)
    _, fill, corner = drawn(shape="square", background="#e5342b", size=160)
    assert near(fill, red) and near(corner, red)
    _, fill, corner = drawn(shape="pill", background="#e5342b", size=160)
    assert near(fill, red) and not near(corner, red)
    _, fill, _ = drawn(shape="none", background="#e5342b", size=160)
    assert not near(fill, red)
    # Le texte reste lisible sur son fond, sauf couleur choisie.
    assert BannerLook().text_color == "#121216"
    assert BannerLook(background="#1d4ed8").text_color == "#ffffff"
    assert BannerLook(background="#1d4ed8", color="#ffc633").text_color == "#ffc633"


def test_bandeau_long_sur_deux_lignes() -> None:
    long = "Commander — livraison gratuite"
    assert banner_lines("Commander", 20, 345) == (["Commander"], 20)
    lines, letters = banner_lines(long, 22, 345)
    assert lines == [long] and 17 < letters < 22  # un peu plus petit, sur une ligne
    assert banner_lines(long, 30, 345) == (["Commander —", "livraison gratuite"], 30)
    assert len(banner_lines("Anticonstitutionnellement", 30, 200)[0]) == 1


def test_long_mot_entier_pres_du_bord() -> None:
    line = at(0, 1000, "Anticonstitutionnellement")
    sizes = []
    for spot in (None, Spot(x=0.25, bottom=0.5)):
        text = script((480, 854), layout_of("9:16"), "word_by_word", [line], None, 1, spot=spot)
        assert text
        style = next(r for r in text.splitlines() if r.startswith("Style"))
        sizes.append(float(style.split(",")[2]))
    assert sizes[1] < sizes[0] < 0.1 * 480 * 1.35


def test_polices_completes() -> None:
    """Toutes ont leur fichier, la hauteur de ligne attendue et les lettres du français."""
    assert len(FONT_FAMILIES) > 100
    for font, family in FONT_FAMILIES.items():
        letters = ImageFont.truetype(font_file(font), 1000)
        assert letters.getname()[0] == family
        assert sum(letters.getmetrics()) == pytest.approx(1350, abs=5), font
        small = letters.font_variant(size=30)
        missing = bytes(small.getmask("\U0010ffff"))
        assert all(bytes(small.getmask(c)) != missing for c in "éèêëàâçîïôùûœÉÀÇ«»’—€"), font


@pytest.mark.parametrize("font", ["montserrat", "anton", "pacifico", "playfairdisplay"])
def test_police_gravee(font: str) -> None:
    """Le texte gravé a la largeur mesurée, donc celle de l'aperçu : c'est bien cette police."""
    letters = ImageFont.truetype(font_file(font), 1000)
    clip = Clip(sample_video(1, "1:1", 1), None, [], shows_cta=True)
    spot = Spot(x=0.5, bottom=0.4)
    look = BannerLook(font=font, shape="none", color="#ff00ff", size=160)
    image = picture(made(clip, ratio="1:1", cta="Hamac", cta_place=spot, cta_look=look), 0.8)
    drawn = [
        x
        for x in range(image.width)
        for y in range(200, 300, 2)
        if (c := image.getpixel((x, y)))[0] > 180 and c[1] < 90 and c[2] > 180
    ]
    left, _, right, _ = letters.getbbox("Hamac")
    expected = (right - left) / 1000 * 480 * 0.039 * 1.6
    assert max(drawn) - min(drawn) == pytest.approx(expected, abs=6)


def test_assemblage_annule_ou_illisible() -> None:
    clip = Clip(sample_video(1, "9:16", 2), None, [])
    stop = Event()
    stop.set()
    with pytest.raises(StoppedError):
        film = Film([clip], (480, 854), layout_of("9:16"), "big_center", None, None, 0, 1)
        render(film, lambda _: None, stop)
    with pytest.raises(UnreadableMediaError):
        made(Clip(b"pas une video", None, []))


# ── Parcours complet ────────────────────────────────────────────────────────


class Montage(Generation):
    """L'étape Aperçu & Export, pilotée par l'API."""

    storage: FakeStorage

    async def view(self) -> Json:
        step: Json = await self.user.ok("GET", f"{self.base}/montage")
        return step

    async def save(self, **data: Any) -> None:
        await self.user.ok("PUT", f"{self.base}/steps/preview", {"data": data})

    async def launch_render(self) -> Json:
        step: Json = await self.user.ok("POST", f"{self.base}/render")
        return step

    async def exported(self) -> Job:
        """Lance un export et l'exécute jusqu'au bout."""
        return await run(
            (await self.launch_render())["renders"][0]["job"], self.worker, self.sessions
        )

    async def song(self) -> str:
        """Une musique importée par l'espace."""
        async with self.sessions() as db, db.begin():
            media = await save_generated_media(
                db,
                self.storage,
                workspace_id=uuid.UUID(self.user.workspace),
                content=sample_voice(3, 2),
                kind=MediaKind.AUDIO,
                mime="audio/wav",
                source=MediaSource.UPLOAD,
            )
        body = {"media_id": str(media.id), "title": "Afro d’été", "rights_confirmed": True}
        return str((await self.user.call("POST", "/music", body)).json()["id"])

    async def quick(self, music_id: str | None) -> Json:
        step: Json = await self.user.ok("POST", f"{self.base}/quick-render", {"music_id": music_id})
        return step

    async def file(self, media_id: str) -> bytes:
        async with self.sessions() as db:
            return self.storage.objects[(await db.get_one(Media, uuid.UUID(media_id))).storage_key][
                0
            ]


@pytest.fixture
async def montage(film: Generation, storage: FakeStorage) -> Montage:
    """Trois vidéos prêtes ; le CTA est en voix off."""
    await film.user.ok("PATCH", film.base, {"offer": "livraison gratuite"})
    await film.finish(await film.launch())
    film.__class__ = Montage
    assert isinstance(film, Montage)
    film.storage = storage
    return film


async def test_apercu_puis_export(montage: Montage) -> None:
    view = await montage.view()
    assert [c["text"] for c in view["clips"]] == [
        "Stop aux bleus.",
        "Ils sont légers.",
        "Essayez-les.",
    ]
    assert [c["voice_media_id"] is not None for c in view["clips"]] == [False, False, True]
    assert view["duration_ms"] == sum(c["duration_ms"] for c in view["clips"])
    assert [[line["text"] for line in c["lines"]] for c in view["clips"]] == [
        ["Stop aux bleus."],
        ["Ils sont légers."],
        ["Essayez-les."],
    ]
    # Calés sur les mots de la voix, pas sur une estimation.
    hook = view["clips"][0]["lines"][0]
    async with montage.sessions() as db:
        query = (
            select(Job.output)
            .join(ShotGeneration, ShotGeneration.job_id == Job.id)
            .where(ShotGeneration.shot_id == uuid.UUID(view["clips"][0]["shot_id"]))
        )
        output = await db.scalar(query)
    assert output is not None and hook["words"] == output["words"]
    assert [c["shows_cta"] for c in view["clips"]] == [False, False, True]
    assert view["settings"] == {
        "subtitles": True,
        "subtitle_style": "big_center",
        "cta": True,
        "cta_text": "Commander — livraison gratuite",
        "default_cta": "Commander — livraison gratuite",
        "music": None,
        "music_volume": 30,
        "default_music_volume": 30,
        "music_ducking": True,
        "video_volume": 100,
        "quality": view["quality"],
    }
    assert (view["problem"], view["renders"]) == (None, [])
    assert (await montage.step("preview"))["status"] == "todo"
    validate = f"{montage.base}/steps/preview/validate"
    assert await montage.refused("POST", validate) == "step_incomplete"

    credits = await available(montage.user)
    started = await montage.launch_render()
    [row] = started["renders"]
    assert (row["job"]["status"], row["media_id"], row["current"]) == ("pending", None, True)
    assert row["job"]["title"] == "Export de la vidéo"
    assert await montage.refused("POST", f"{montage.base}/render") == "render_running"

    job = await run(row["job"], montage.worker, montage.sessions)
    assert job.status == JobStatus.SUCCEEDED, job.error_message
    assert job.credits_charged == 0 and await available(montage.user) == credits  # gratuit
    # L'étape se valide seule, le projet est exporté.
    assert (await montage.step("preview"))["status"] == "done"
    assert await montage.status() == "exported"
    [row] = (await montage.view())["renders"]
    assert row["current"] and row["has_subtitles"]
    content = await montage.file(row["media_id"])
    duration = av_metadata(io.BytesIO(content), MediaKind.VIDEO).duration_ms
    assert duration == pytest.approx(view["duration_ms"], abs=150)

    path = f"/api{montage.base}/renders/{row['id']}/subtitles"
    response = await montage.user.client.get(path, headers=montage.user.headers)
    assert response.text.startswith("1\n00:00:00,000 --> ") and "Essayez-les." in response.text

    # Même recette : la vidéo déjà faite est redonnée, rien n'est relancé.
    await montage.user.ok("POST", f"{montage.base}/steps/preview/reopen")
    assert [r["id"] for r in (await montage.launch_render())["renders"]] == [row["id"]]


async def test_reglages_puis_nouvel_export(montage: Montage) -> None:
    await montage.exported()
    await montage.user.ok("POST", f"{montage.base}/steps/preview/reopen")
    assert await montage.status() == "in_progress"
    # Rouverte sans rien changer : elle se revalide telle quelle.
    await montage.user.ok("POST", f"{montage.base}/steps/preview/validate")
    await montage.user.ok("POST", f"{montage.base}/steps/preview/reopen")

    hook = (await montage.view())["clips"][0]
    song = await montage.song()
    await montage.save(
        captions={hook["shot_id"]: {"said": hook["text"], "shown": "Fini les bleus !"}},
        subtitle_style="word_by_word",
        subtitle_font="anton",
        cta_look={"font": "pacifico"},
        cta_text="Écrivez-nous",
        music_id=song,
        music_volume=50,
        music_ducking=False,
        video_volume=80,
        quality="720p",
    )
    view = await montage.view()
    [line] = view["clips"][0]["lines"]
    assert view["clips"][0]["text"] == "Stop aux bleus."
    assert line["text"] == "Fini les bleus\u00a0!"
    before = hook["lines"][0]  # corriger ne déplace pas la ligne
    assert all(line[k] == before[k] for k in ("start_ms", "end_ms"))
    assert view["settings"]["cta_text"] == "Écrivez-nous"
    assert view["settings"]["music"] == {"id": song, "title": "Afro d’été"}
    assert not view["renders"][0]["current"]  # l'ancien reste téléchargeable

    job = await montage.exported()
    assert job.status == JobStatus.SUCCEEDED, job.error_message
    rows = (await montage.view())["renders"]
    assert [(r["current"], r["media_id"] is not None) for r in rows] == [
        (True, True),
        (False, True),
    ]
    async with montage.sessions() as db:
        row = await db.scalar(select(Render).where(Render.job_id == job.id))
        assert row is not None
        recipe = row.recipe
    assert (recipe["cta"], recipe["video_volume"]) == ("Écrivez-nous", 80)
    assert (recipe["subtitle_style"], recipe["subtitle_font"]) == ("word_by_word", "anton")
    assert recipe["cta_look"]["font"] == "pacifico"
    path = f"/api{montage.base}/renders/{rows[0]['id']}/subtitles"
    subtitles = (await montage.user.client.get(path, headers=montage.user.headers)).text
    assert "Fini les bleus\u00a0!" in subtitles and "Stop aux bleus" not in subtitles
    async with montage.sessions() as db:
        track = await db.get_one(MusicTrack, uuid.UUID(song))
    assert recipe["music"] == {"media_id": str(track.media_id), "volume": 50, "ducks": False}
    # « SERUM…_UGC_9x16_v2 » : chaque vidéo a son numéro.
    assert [r["version"] for r in rows] == [2, 1]
    assert [r["file_name"][-7:] for r in rows] == ["9x16_v2", "9x16_v1"]
    assert [s["key"] for s in recipe["segments"]] == ["Hook", "Body", "CTA"]
    assert picture(await montage.file(rows[0]["media_id"]), 0).size == (720, 1280)

    # Réglages sans effet sur le fichier : toujours le même export.
    await montage.user.ok("POST", f"{montage.base}/steps/preview/reopen")
    await montage.save(captions={}, cta=False, subtitles=False, music_volume=80)
    view = await montage.view()
    assert view["settings"]["music"] is None
    assert view["clips"][0]["lines"] == hook["lines"]


async def test_reglages_d_un_seul_plan(montage: Montage) -> None:
    await montage.exported()
    await montage.user.ok("POST", f"{montage.base}/steps/preview/reopen")
    hook, body, cta = (c["shot_id"] for c in (await montage.view())["clips"])
    up, down = {"x": 0.5, "bottom": 0.7}, {"x": 0.3, "bottom": 0.1}

    async def current() -> bool:
        row: Json = (await montage.view())["renders"][0]
        return bool(row["current"])

    # Rien de changé à l'écran : l'export reste à jour.
    await montage.save(
        shots={hook: {"volume": 100, "subtitles": True, "place": None, "text_size": 100}}
    )
    assert await current()
    await montage.save(
        cta=True,
        cta_place=None,
        cta_look={"shape": "pill"},
        shots={str(uuid.uuid4()): {"volume": 10}},
    )
    assert await current()
    # Le même moment, écrit en toutes lettres ; ou un moment qui n'existe plus.
    lengths = [c["duration_ms"] for c in (await montage.view())["clips"]]
    for start_ms in (sum(lengths[:2]), sum(lengths) + 5000):
        await montage.save(cta_time={"start_ms": start_ms, "end_ms": None})
        assert await current()

    await montage.save(
        cta_time={"start_ms": 500, "end_ms": None},
        shots={
            hook: {"volume": 150, "place": up, "text_size": 140},
            body: {"subtitles": False, "place": up, "text_size": 80},
            cta: {"volume": 0},
        },
        cta_place=down,
        cta_look={"shape": "square", "background": "#ffc633"},
    )
    assert not await current()
    # Sous-titres supprimés : encore là pour être remis.
    assert all(c["lines"] for c in (await montage.view())["clips"])
    job = await montage.exported()
    assert job.status == JobStatus.SUCCEEDED, job.error_message
    async with montage.sessions() as db:
        recipe = await db.scalar(select(Render.recipe).where(Render.job_id == job.id))
    assert recipe is not None and recipe["cta_place"] == down
    assert recipe["cta_look"]["background"] == "#ffc633"
    assert [(s["shows_cta"], s["cta_part"]) for s in recipe["segments"]] == [
        (True, [500, lengths[0]]),
        (True, None),
        (True, None),
    ]
    assert [s["text_size"] for s in recipe["segments"]] == [140, None, None]
    assert [(s["volume"], s["place"], bool(s["cues"])) for s in recipe["segments"]] == [
        (150, up, True),
        (None, None, False),
        (0, None, True),
    ]


async def test_reglages_refuses_ou_ignores(montage: Montage, kofi: User) -> None:
    save = f"{montage.base}/steps/preview"
    for bad in (
        {"music_volume": 300},
        {"video_volume": -1},
        {"quality": "4k"},
        {"cta_text": "x" * 41},
        {"captions": {"a": 1}},
        {"subtitle_style": "fluo"},
        {"subtitle_font": "../../secret"},
        {"cta_look": {"font": "Arial"}},
        {"cta_place": {"x": 0.1, "bottom": 0.5}},
        {"cta_time": {"start_ms": -1}},
        {"cta_look": {"background": "red"}},
        {"cta_look": {"shape": "star"}},
        {"cta_look": {"color": "#fff{\\b1}"}},
        {"shots": {str(uuid.uuid4()): {"volume": 201}}},
        {"shots": {str(uuid.uuid4()): {"text_size": 500}}},
        {"shots": {str(uuid.uuid4()): {"place": {"x": 0.5}}}},
    ):
        assert await montage.refused("PUT", save, {"data": bad}) == "montage_invalid"
    # Correction d'un texte qui a changé depuis : abandonnée.
    hook = (await montage.view())["clips"][0]
    await montage.save(captions={hook["shot_id"]: {"said": "Autre texte", "shown": "Non"}})
    assert (await montage.view())["clips"][0]["lines"] == hook["lines"]
    # Texte vidé : plus rien d'affiché, et encore modifiable.
    await montage.save(captions={hook["shot_id"]: {"said": hook["text"], "shown": ""}})
    empty = (await montage.view())["clips"][0]
    assert (empty["text"], empty["lines"]) == (hook["text"], [])
    # Musique : seulement celles de NEEM ou de cet espace, tant qu'elles y sont.
    await montage.save(music_id=str(uuid.uuid4()))
    assert (await montage.view())["settings"]["music"] is None
    song = await montage.song()
    await montage.save(music_id=song)
    assert (await montage.view())["settings"]["music"]["id"] == song
    await montage.user.call("DELETE", f"/music/{song}")
    assert (await montage.view())["settings"]["music"] is None
    song = await montage.song()
    async with montage.sessions() as db, db.begin():
        await db.execute(update(MusicTrack).values(workspace_id=uuid.UUID(kofi.workspace)))
    await montage.save(music_id=song)
    assert (await montage.view())["settings"]["music"] is None
    path = f"{montage.base}/quick-render"
    assert (await montage.user.call("POST", path, {"music_id": song})).status_code == 404
    # Un autre espace ne voit ni le montage ni ses exports.
    for path in ("montage", f"renders/{uuid.uuid4()}/subtitles"):
        assert (await kofi.call("GET", f"{montage.base}/{path}")).status_code == 404
    assert (await kofi.call("POST", f"{montage.base}/render")).status_code == 404


async def test_chemin_rapide_puis_autre_musique(montage: Montage) -> None:
    song = await montage.song()
    await montage.save(music_volume=90, cta_text="Écrivez-nous")
    first = await montage.quick(song)
    # Volume automatique ; le reste des réglages est gardé.
    assert (first["settings"]["music"]["id"], first["settings"]["music_volume"]) == (song, 30)
    assert first["settings"]["cta_text"] == "Écrivez-nous"
    # Autre choix pendant l'assemblage : il remplace le premier.
    second = await montage.quick(None)
    [row] = second["renders"]
    assert row["job"]["id"] != first["renders"][0]["job"]["id"]
    async with montage.sessions() as db:
        old = await db.get_one(Job, uuid.UUID(first["renders"][0]["job"]["id"]))
    assert old.status == JobStatus.CANCELLED
    assert (await run(row["job"], montage.worker, montage.sessions)).status == JobStatus.SUCCEEDED
    assert await montage.status() == "exported"
    assert (await montage.step("preview"))["data"]["path"] == "quick"

    # Étape validée : changer de musique la rouvre et relance.
    third = (await montage.quick(song))["renders"][0]
    assert await montage.status() == "in_progress"
    assert (await run(third["job"], montage.worker, montage.sessions)).status == "succeeded"
    # Retour à un choix déjà assemblé : rien à refaire, l'étape est validée.
    back = await montage.quick(None)
    assert [r["current"] for r in back["renders"]] == [False, True]
    assert await montage.status() == "exported"


async def test_export_en_echec_puis_relance(
    montage: Montage, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any) -> bytes:
        raise UnreadableMediaError("cassé")

    with monkeypatch.context() as patch:
        patch.setattr(handlers, "render", broken)
        job = await montage.exported()
    assert (job.status, job.error_code) == (JobStatus.FAILED, "media_unreadable")
    assert (await montage.step("preview"))["status"] == "todo"
    assert (await montage.exported()).status == JobStatus.SUCCEEDED


async def test_export_possible_sans_credits(montage: Montage) -> None:
    async with montage.sessions() as db, db.begin():
        await db.execute(update(CreditAccount).values(balance=0))
    assert (await montage.exported()).status == JobStatus.SUCCEEDED


async def test_montage_modifie_pendant_l_export(montage: Montage) -> None:
    """Le fichier est gardé, mais l'étape reste ouverte : il n'est plus à jour."""
    started = await montage.launch_render()
    await montage.save(cta=False)
    job = await run(started["renders"][0]["job"], montage.worker, montage.sessions)
    assert job.status == JobStatus.SUCCEEDED
    [row] = (await montage.view())["renders"]
    assert row["media_id"] and not row["current"]
    assert (await montage.step("preview"))["status"] == "todo"
    assert await montage.status() == "in_progress"


async def test_video_supprimee_ou_etape_fermee(montage: Montage) -> None:
    async with montage.sessions() as db, db.begin():
        row = await db.scalar(select(ShotGeneration).limit(1))
        assert row is not None
        await db.execute(
            update(Media).where(Media.id == row.video_media_id).values(deleted_at=func.now())
        )
    view = await montage.view()
    assert len(view["clips"]) == 2 and "vidéo à jour" in view["problem"]
    assert await montage.refused("POST", f"{montage.base}/render") == "montage_not_ready"
    await montage.user.ok("POST", f"{montage.base}/steps/gen/reopen")
    assert await montage.refused("POST", f"{montage.base}/render") == "step_locked"
