"""Prépare les polices du montage : les mêmes lettres dans l'aperçu et dans la vidéo exportée.

Chaque police (Google Fonts, licence OFL ou Apache) est figée à une seule graisse, réduite aux
lettres latines et remise à l'échelle : toutes ont la même hauteur de ligne, et des lettres de
taille proche. Elle est renommée, comme la licence OFL le demande pour une version modifiée. Une
police sans les lettres du français est laissée de côté. Depuis backend/ :
    uv run --no-project --with fonttools --with brotli python scripts/make_fonts.py
Ajouter une police : son dossier de https://github.com/google/fonts dans FONTS, puis relancer.
"""

import json
import re
import shutil
import tempfile
import threading
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from hashlib import md5
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

SOURCE = "https://raw.githubusercontent.com/google/fonts/main"
CACHE = Path(tempfile.gettempdir()) / "neem-polices"
ROOT = Path(__file__).resolve().parents[2]
# Le fichier exporté lit les .ttf ; le navigateur, les .woff2.
SERVER = ROOT / "backend/app/modules/assembly/fonts/choices"
SCREEN = ROOT / "frontend/src/assets/fonts/montage"
# Hauteur de ligne, en hauteurs de lettres (subtitles._LIBASS).
LINE = 1.35
# Geist Bold : milieu entre la hauteur des capitales et celle des minuscules, et largeur moyenne.
HEIGHT, WIDTH = 0.623, 0.58
LETTERS = [*range(0x20, 0x250), *range(0x1E00, 0x1F00), *range(0x2000, 0x2070), 0x20AC, 0x2122]
NEEDED = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789éèêëàâçîïôùûœÉÈÀÇ«»’—!?&%€"

# Dossiers de Google Fonts, par genre.
FONTS = {
    "modern": """montserrat poppins inter roboto opensans lato nunito raleway worksans dmsans
        manrope outfit plusjakartasans urbanist sora lexend figtree rubik kanit spacegrotesk syne
        barlow josefinsans quicksand redhatdisplay bevietnampro publicsans leaguespartan
        unbounded titilliumweb exo2 mulish archivo epilogue ubuntu prompt""",
    "impact": """anton bebasneue oswald archivoblack leaguegothic fjallaone passionone alfaslabone
        blackopsone russoone bowlbyone paytoneone squadaone teko barlowcondensed bigshoulders
        staatliches ultra delagothicone rammettoone bungee sigmarone rubikmonoone antonsc
        sairaextracondensed pathwayextreme changaone francoisone robotocondensed""",
    "round": """fredoka lilitaone baloo2 chango titanone luckiestguy sniglet varelaround
        grandstander comfortaa mochiypopone carterone concertone boogaloo bubblegumsans chewy
        dynapuff nunitosans gluten""",
    "hand": """caveat pacifico caveatbrush permanentmarker dancingscript lobster satisfy greatvibes
        sacramento kalam patrickhand shadowsintolight indieflower gloriahallelujah amaticsc
        courgette kaushanscript yellowtail rocksalt coveredbyyourgrace architectsdaughter cookie
        allura marckscript damion playball knewave merienda handlee parisienne""",
    "elegant": """playfairdisplay dmserifdisplay abrilfatface cinzel cormorantgaramond lora
        merriweather bodonimoda librebaskerville fraunces prata yesevaone ebgaramond italiana
        bitter robotoslab zillaslab marcellus youngserif gloock instrumentserif limelight
        faustina""",
    "fun": """bangers courierprime pressstart2p vt323 specialelite orbitron audiowide monoton
        creepster righteous fugazone silkscreen pixelifysans racingsansone fasterone shrikhand
        spacemono jetbrainsmono metalmania bungeeshade pirataone uncialantiqua""",
}


def fetch(path: str) -> bytes:
    """Un fichier de Google Fonts, gardé de côté : relancer ne télécharge que ce qui manque."""
    kept = CACHE / md5(path.encode()).hexdigest()
    if kept.exists():
        return kept.read_bytes()
    for attempt in range(5):
        try:
            with urlopen(f"{SOURCE}/{quote(path)}", timeout=30) as response:
                data = bytes(response.read())
            break
        except HTTPError as error:
            if error.code < 500 or attempt == 4:
                raise
        except OSError:  # connexion coupée
            if attempt == 4:
                raise
            time.sleep(2**attempt)
    part = kept.with_suffix(f".{threading.get_ident()}")
    part.write_bytes(data)
    part.replace(kept)
    return data


def find(folder: str) -> tuple[str, str, bytes]:
    """Dossier complet, nom de la police, et son fichier le plus proche du gras."""
    for licence in ("ofl", "apache", "ufl"):
        try:
            about = fetch(f"{licence}/{folder}/METADATA.pb").decode()
        except HTTPError:
            continue
        label = re.search(r'^name: "(.+)"', about, re.M)
        files = [
            (abs(int(weight) - 720), name)
            for style, weight, name in re.findall(
                r'style: "(\w+)"\s+weight: (\d+)\s+filename: "(.+)"', about
            )
            if style == "normal"
        ]
        assert label
        name = min(files)[1]
        return f"{licence}/{folder}", label[1], fetch(f"{licence}/{folder}/{name}")
    raise LookupError(folder)


def download(folder: str) -> None:
    """Tout ce qu'il faut pour cette police. Introuvable : c'est make qui le dira."""
    try:
        path, _, _ = find(folder)
        if path.startswith("ofl/"):
            fetch(f"{path}/OFL.txt")
    except LookupError:
        pass


def prepare(data: bytes, family: str) -> TTFont:
    font = TTFont(BytesIO(data))
    for table in font["cmap"].tables:
        if table.isUnicode():  # espaces insécables : absentes de quelques polices
            for space in (0xA0, 0x202F):
                table.cmap.setdefault(space, table.cmap[0x20])
    missing = [c for c in NEEDED if ord(c) not in font.getBestCmap()]
    if missing:
        raise LookupError(f"sans {''.join(missing)}")
    options = Options(layout_features=["*"], name_IDs=[0, 13, 14], hinting=False)
    options.drop_tables += ["FFTM", "DSIG", "MATH", "SVG", "COLR", "CPAL"]
    subsetter = Subsetter(options)
    subsetter.populate(unicodes=LETTERS)
    subsetter.subset(font)
    if "fvar" in font:  # après la réduction : bien plus rapide
        axes = {axis.axisTag: axis.defaultValue for axis in font["fvar"].axes}
        for axis in font["fvar"].axes:
            if axis.axisTag == "wght":
                axes["wght"] = min(800, axis.maxValue)
        font = instantiateVariableFont(font, axes)

    letters, glyphs = font.getBestCmap(), font["glyf"]
    upem = font["head"].unitsPerEm
    height = (glyphs[letters[ord("H")]].yMax + glyphs[letters[ord("x")]].yMax) / 2 / upem
    width = sum(font["hmtx"][letters[ord(c)]][0] for c in "aenorstuil") / 10 / upem
    # Une police étroite est un peu agrandie : elle a la place.
    scale = HEIGHT / height * min(max(WIDTH / (width * HEIGHT / height), 1), 1.15)
    # Changer l'unité suffit : les lettres ne sont pas redessinées.
    upem = font["head"].unitsPerEm = round(upem / scale)

    # Les capitales au milieu de la ligne, comme Geist.
    capital = font["glyf"][letters[ord("H")]].yMax
    above, below = round((LINE * upem + capital) / 2), round((LINE * upem - capital) / 2)
    head, os2 = font["hhea"], font["OS/2"]
    head.ascent, head.descent, head.lineGap = above, -below, 0
    os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap = above, -below, 0
    os2.usWinAscent, os2.usWinDescent = above, below
    # Une seule graisse, déjà la bonne : rien à épaissir.
    os2.usWeightClass, os2.fsSelection = 400, 0x40
    font["head"].macStyle = 0

    names = font["name"]
    names.names = [n for n in names.names if n.platformID == 3]
    for number, text in ((1, family), (2, "Regular"), (3, family), (4, family)):
        names.setName(text, number, 3, 1, 0x409)
    names.setName(family.replace(" ", "-"), 6, 3, 1, 0x409)
    return font


def make(job: tuple[str, str]) -> tuple[dict[str, str], str] | str:
    """Une police : sa fiche et son auteur, ou ce qui l'empêche de servir."""
    folder, kind = job
    try:
        path, label, data = find(folder)
        family = f"NEEM {md5(folder.encode()).hexdigest()[:8]}"
        font = prepare(data, family)
    except LookupError as problem:
        return f"{folder} : {problem}"
    font.save(SERVER / f"{folder}.ttf")
    font.flavor = "woff2"
    font.save(SCREEN / f"{folder}.woff2")
    if path.startswith("ofl/"):
        text = fetch(f"{path}/OFL.txt").decode("utf-8-sig")
        owner = re.split(r"This Font Software is licensed", text)[0]
    else:
        owner = font["name"].getDebugName(0) or ""
    licence = {"ofl": "OFL", "apache": "Apache 2.0", "ufl": "UFL"}[path.split("/")[0]]
    return (
        {"id": folder, "label": label, "family": family, "kind": kind},
        f"{label} ({licence}) : {' '.join(owner.split())}",
    )


def main() -> None:
    for folder in (SERVER, SCREEN):
        shutil.rmtree(folder, ignore_errors=True)  # tout y est refait ici
        folder.mkdir(parents=True)
    kinds = {name: kind for kind, names in reversed(FONTS.items()) for name in names.split()}
    jobs = [(n, k) for k in FONTS for n in FONTS[k].split() if kinds[n] == k]
    CACHE.mkdir(exist_ok=True)
    with ThreadPoolExecutor(12) as threads:
        list(threads.map(download, [name for name, _ in jobs]))
    with ProcessPoolExecutor(4) as pool:
        made = list(pool.map(make, jobs))
    for problem in made:
        if isinstance(problem, str):
            print("Laissée de côté :", problem)
    fonts = [m for m in made if not isinstance(m, str)]
    listing = json.dumps([font for font, _ in fonts], ensure_ascii=False, indent=2) + "\n"
    licence = fetch("ofl/montserrat/OFL.txt").decode().replace("\r\n", "\n")
    licence = licence[licence.index("This Font Software is licensed") :]
    notices = (
        "Polices modifiées et renommées par NEEM (backend/scripts/make_fonts.py), d'après :\n"
        + "\n".join(notice for _, notice in fonts)
        + f"\n\n{'=' * 80}\nOFL\n\n{licence}\n\n{'=' * 80}\nApache 2.0\n\n"
        + fetch("apache/permanentmarker/LICENSE.txt").decode().replace("\r\n", "\n")
    )
    for folder in (SERVER, SCREEN):
        (folder / "fonts.json").write_text(listing, "utf-8", newline="\n")
        (folder / "LICENCES.txt").write_text(notices, "utf-8", newline="\n")
    faces = "\n".join(
        f"""@font-face {{
  font-family: '{font["family"]}';
  src: url('./{font["id"]}.woff2') format('woff2');
  font-weight: 100 900;
  font-display: swap;
}}
"""
        for font, _ in fonts
    )
    about = (
        "/* Écrit par backend/scripts/make_fonts.py. Une seule graisse par police : le navigateur\n"
        "   ne doit pas l'épaissir. */\n"
    )
    (SCREEN / "fonts.css").write_text(about + faces, "utf-8", newline="\n")
    print(len(fonts), "polices")


if __name__ == "__main__":
    main()
