# ruff: noqa: E501  (les partitions tiennent sur une ligne)
"""Compose les musiques de NEEM : notes écrites ici, jouées avec des instruments libres de droits.

Instruments : MuseScore_General.sf3 (licence MIT), à télécharger sur
https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/. Grosse caisse et « log drum » :
calculées ici. Chaque musique boucle sans coupure. Depuis backend/ :
    uv run --no-project --python 3.12 --with tinysoundfont --with numpy --with av \
        python scripts/compose_music.py MuseScore_General.sf3 [titre…]
"""

import random
import re
import sys
from collections.abc import Callable
from pathlib import Path

import av
import numpy as np
import tinysoundfont

RATE = 44_100
OUT = Path(__file__).resolve().parents[1] / "app/modules/music/data"
Sound = np.ndarray
# Temps (en noires depuis le début), note, durée, force (0 à 1).
Note = tuple[float, int, float, float]

KICK, RIM, SNARE, CLAP, HAT, OPEN, SHAKER = 36, 37, 38, 39, 42, 46, 70
CONGA_MUTE, CONGA, TUMBA, COWBELL, TAMBOURINE, CRASH = 62, 63, 64, 56, 54, 49
NAMES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def n(name: str) -> int:
    """« Bb3 » → 58."""
    letter, sign, octave = re.fullmatch(r"([A-G])([b#]?)(-?\d)", name).groups()  # type: ignore[union-attr]
    return NAMES[letter] + {"b": -1, "#": 1, "": 0}[sign] + 12 * (int(octave) + 1)


def chord(names: str) -> list[int]:
    return [n(name) for name in names.split()]


class Song:
    """Une musique : des pistes qu'on remplit, puis qu'on mélange."""

    def __init__(self, bpm: float, bars: int, swing: float = 0.5) -> None:
        self.bpm, self.bars, self.swing = bpm, bars, swing
        self.length = round(bars * 4 * 60 / bpm * RATE)
        self.mix = np.zeros((self.length, 2))
        self.wet = np.zeros((self.length, 2))
        self.random = random.Random(7)

    def at(self, beat: float) -> int:
        """Position d'un temps, la double croche faible un peu en retard (swing)."""
        half, part = divmod(beat * 2, 1)
        if abs(part - 0.5) < 0.01:
            part = self.swing
        return round((half + part) / 2 * 60 / self.bpm * RATE)

    def add(self, sound: Sound, level: float, pan: float = 0, room: float = 0) -> None:
        """Pose une piste. `level` : force moyenne quand elle joue, en décibels."""
        loud = sound[np.abs(sound).max(axis=1) > 0.003]
        if not len(loud):
            return
        sound = sound * 10 ** (level / 20) / np.sqrt((loud**2).mean())
        sides = np.array([np.cos((pan + 1) * np.pi / 4), np.sin((pan + 1) * np.pi / 4)]) * 2**0.5
        self.mix += self.loop(sound * sides)
        self.wet += self.loop(sound * sides * room)

    def loop(self, sound: Sound) -> Sound:
        """Ce qui dépasse la fin revient au début : la boucle ne s'entend pas."""
        out = np.zeros((self.length, 2))
        for start in range(0, len(sound), self.length):
            part = sound[start : start + self.length]
            out[: len(part)] += part
        return out


class Band:
    """Les instruments de la banque de sons."""

    def __init__(self, path: str) -> None:
        self.synth = tinysoundfont.Synth(samplerate=RATE, gain=-6)
        self.bank = self.synth.sfload(path)

    def play(self, song: Song, program: int, notes: list[Note], drums: bool = False) -> Sound:
        synth = self.synth
        synth.program_select(0, self.bank, 128 if drums else 0, program, drums)
        events: list[tuple[int, int, int, int]] = []
        for beat, key, length, force in notes:
            late = song.random.uniform(0, 0.007) * RATE
            force = min(max(force + song.random.uniform(-0.05, 0.05), 0.05), 1)
            start = round(song.at(beat) + late)
            events.append((start, 1, key, round(127 * force)))
            events.append((round(song.at(beat) + length * 60 / song.bpm * RATE), 0, key, 0))
        events.sort()
        out, now = [], 0
        for time, on, key, force in events:
            if time > now:
                out.append(self.generate(time - now))
                now = time
            if on:
                synth.noteon(0, key, force)
            else:
                synth.noteoff(0, key)
        out.append(self.generate(RATE * 3))
        synth.sounds_off(0)
        return np.concatenate(out)

    def generate(self, samples: int) -> Sound:
        data = np.frombuffer(bytes(self.synth.generate(samples)), dtype=np.float32)
        return data.reshape(-1, 2).astype(np.float64)


# ── Sons calculés ───────────────────────────────────────────────────────────


def _placed(song: Song, notes: list[Note], voice: Callable[[int, float], Sound]) -> Sound:
    out = np.zeros((song.length + RATE * 2, 2))
    for beat, key, length, force in notes:
        sound = voice(key, length * 60 / song.bpm)[:, None] * force
        start = song.at(beat)
        part = out[start : start + len(sound)]
        part += sound[: len(part)]
    return out


def kick(song: Song, beats: list[float], force: float = 1) -> Sound:
    """Grosse caisse ronde : un son grave qui descend vite."""

    def voice(_: int, __: float) -> Sound:
        t = np.arange(round(0.32 * RATE)) / RATE
        pitch = 47 + 110 * np.exp(-t * 38)
        body = np.sin(2 * np.pi * np.cumsum(pitch) / RATE) * np.exp(-t * 11)
        return np.tanh(1.6 * body) * np.minimum(t * 900, 1)

    return _placed(song, [(b, 0, 0.3, force) for b in beats], voice)


def log_drum(song: Song, notes: list[Note]) -> Sound:
    """La basse boisée de l'amapiano."""

    def voice(key: int, seconds: float) -> Sound:
        t = np.arange(round((seconds + 0.18) * RATE)) / RATE
        pitch = 440 * 2 ** ((key - 69) / 12) * (1 + 0.9 * np.exp(-t * 55))
        turns = 2 * np.pi * np.cumsum(pitch) / RATE
        body = np.sin(turns) + 0.45 * np.sin(2 * turns) * np.exp(-t * 9)
        body += 0.2 * np.sin(3 * turns) * np.exp(-t * 16)
        end = np.clip((seconds + 0.18 - t) / 0.16, 0, 1)
        return np.tanh(1.9 * body * np.exp(-t * 2.6)) * end * np.minimum(t * 500, 1)

    return _placed(song, notes, voice)


def _filtered(sound: Sound, low: float = 0, high: float = RATE) -> Sound:
    """Coupe doucement sous `low` et au-dessus de `high` (en hertz). La musique boucle : le calcul
    sur tout le son est exact."""
    freq = np.fft.rfftfreq(len(sound), 1 / RATE)[:, None]
    gain = 1 / np.sqrt(1 + (freq / high) ** 4)
    if low:
        gain = gain * (freq / low) ** 2 / np.sqrt(1 + (freq / low) ** 4)
    return np.fft.irfft(np.fft.rfft(sound, axis=0) * gain, len(sound), axis=0)


def _room(sound: Sound, seconds: float) -> Sound:
    """Écho de la pièce."""
    size = round(seconds * RATE)
    noise = np.random.default_rng(3).normal(size=(size, 2))
    noise *= np.exp(-6.9 * np.arange(size) / size)[:, None]
    noise[: RATE // 60] *= 0.2
    noise /= np.sqrt((noise**2).sum(axis=0))
    spectrum = np.fft.rfft(sound, axis=0) * np.fft.rfft(noise, len(sound), axis=0)
    return _filtered(np.fft.irfft(spectrum, len(sound), axis=0), 220, 6500)


def finish(song: Song, room_s: float = 1.3, high: float = 17_000) -> Sound:
    """Mélange final : écho, équilibre, niveau commun et crêtes arrondies."""
    sound = _filtered(song.mix + _room(song.wet, room_s), 32, high)
    # Le même niveau moyen pour toutes ; les crêtes sont arrondies, jamais coupées net.
    for _ in range(3):
        sound *= 10 ** (-15.5 / 20) / np.sqrt((sound**2).mean())
        over = np.abs(sound) > 0.6
        sound[over] = np.sign(sound[over]) * (
            0.6 + 0.3 * np.tanh((np.abs(sound[over]) - 0.6) / 0.3)
        )
    return sound


# ── Écriture ────────────────────────────────────────────────────────────────


def each_bar(bars: range, notes: list[Note]) -> list[Note]:
    return [
        (4 * bar + beat, key, length, force) for bar in bars for beat, key, length, force in notes
    ]


def hits(bars: range, key: int, beats: list[float], force: float) -> list[Note]:
    return each_bar(bars, [(beat, key, 0.2, force) for beat in beats])


def melody(start_bar: int, phrase: str, force: float = 0.7) -> list[Note]:
    """« 0:A4:.5 1.5:C5:1 » : temps, note, durée, depuis le début de la mesure."""
    notes = []
    for word in phrase.split():
        beat, name, length = word.split(":")
        notes.append((4 * start_bar + float(beat), n(name), float(length), force))
    return notes


def comp(
    chords: list[list[int]], bars: range, rhythm: list[tuple[float, float, float]]
) -> list[Note]:
    """Des accords (un par mesure, en boucle) joués sur un rythme : temps, durée, force."""
    return [
        (4 * bar + beat, key, length, force)
        for bar in bars
        for beat, length, force in rhythm
        for key in chords[bar % len(chords)]
    ]


def steps(step: float, start: float = 0) -> list[float]:
    return [start + step * i for i in range(round((4 - start) / step))]


def afro_lofi(band: Band) -> Sound:
    """Calme : piano électrique, guitare douce, batterie feutrée qui traîne."""
    song, all_bars = Song(84, 20, swing=0.6), range(20)
    chords = [
        chord("D3 A3 C4 F4"),
        chord("C3 G3 B3 E4"),
        chord("Bb2 A3 D4 F4"),
        chord("A2 G3 C4 E4"),
    ]
    song.add(
        band.play(
            song, 4, comp(chords, all_bars, [(0, 1.4, 0.55), (1.75, 0.5, 0.4), (2.5, 1.3, 0.5)])
        ),
        -23,
        -0.15,
        0.35,
    )
    roots = [n("D2"), n("C2"), n("Bb1"), n("A1")]
    bass = [
        (4 * b + beat, roots[b % 4] + up, length, 0.75)
        for b in all_bars
        for beat, up, length in ((0, 0, 1.2), (1.5, 0, 0.4), (2.5, 7, 0.7), (3.5, 12, 0.4))
    ]
    song.add(band.play(song, 33, bass), -22)
    lead = "0.5:A4:.5 1:C5:.5 1.5:D5:1 3:C5:.5 3.5:A4:.5 4.5:G4:.5 5:A4:1.5 7:E4:.5 7.5:G4:.5 8:F4:1 9.5:A4:.5 10:C5:1 11.5:D5:.5 12:E5:1 13.5:D5:.5 14:C5:.5 14.5:A4:1.2"
    reply = "0:D5:.75 1:F5:.5 1.5:E5:.5 2:D5:1 3.5:C5:.5 4:B4:1 5.5:G4:.5 6:B4:.5 6.5:C5:1 8:D5:1 9.5:C5:.5 10:A4:.5 10.5:F4:1 12:G4:.5 12.5:A4:.5 13:C5:.5 13.5:A4:2"
    tune = melody(0, lead) + melody(4, reply) + melody(8, lead, 0.75) + melody(16, lead)
    song.add(band.play(song, 24, tune), -21.5, 0.2, 0.45)
    song.add(band.play(song, 108, melody(8, lead, 0.5) + melody(12, reply, 0.65)), -25, -0.35, 0.5)
    song.add(kick(song, [4 * b + x for b in all_bars for x in (0, 1.75, 2.5)], 0.8), -20)
    soft = hits(all_bars, RIM, [1, 3], 0.6) + hits(all_bars, SNARE, [1, 3], 0.3)
    song.add(band.play(song, 0, soft, True), -25, 0.05, 0.3)
    tops = hits(all_bars, HAT, steps(0.5), 0.4) + hits(all_bars, SHAKER, steps(0.25), 0.35)
    song.add(band.play(song, 0, tops, True), -32, 0.3)
    conga = hits(range(4, 20), CONGA, [1.5, 3.25], 0.5) + hits(range(4, 20), TUMBA, [3.5], 0.5)
    song.add(band.play(song, 0, conga, True), -28, -0.4, 0.3)
    return finish(song, 1.5, 9000)


def amapiano(band: Band) -> Sound:
    """Festif : log drum, maracas et piano jazzy."""
    song, all_bars = Song(112, 28, swing=0.54), range(28)
    chords = [
        chord("F3 Ab3 C4 Eb4"),
        chord("Eb3 G3 Bb3 D4"),
        chord("Db3 F3 Ab3 C4"),
        chord("C3 Eb3 G3 Bb3"),
    ]
    song.add(
        band.play(
            song,
            0,
            comp(
                chords,
                all_bars,
                [(0.5, 0.3, 0.6), (1.25, 0.3, 0.55), (2, 0.9, 0.65), (3.25, 0.5, 0.55)],
            ),
        ),
        -23,
        0.15,
        0.35,
    )
    song.add(band.play(song, 89, comp(chords, all_bars, [(0, 4, 0.5)])), -29, 0, 0.5)
    roots = [n("F1"), n("Eb1"), n("Db1"), n("C1")]
    groove = [
        (0, 12, 0.6),
        (0.75, 12, 0.3),
        (1.5, 0, 0.7),
        (2.5, 12, 0.3),
        (2.75, 7, 0.3),
        (3.25, 12, 0.3),
        (3.5, 0, 0.5),
    ]
    other = [
        (0, 12, 0.5),
        (1, 12, 0.3),
        (1.25, 7, 0.3),
        (1.75, 0, 0.8),
        (3, 12, 0.25),
        (3.25, 10, 0.25),
        (3.5, 7, 0.25),
        (3.75, 0, 0.4),
    ]
    deep = [
        (4 * b + beat, roots[b % 4] + up + 12, length, 0.9)
        for b in all_bars
        for beat, up, length in (other if b % 2 else groove)
    ]
    song.add(log_drum(song, deep), -18.5)
    hook = "0:C5:.5 .75:Eb5:.5 1.5:F5:1 3:Eb5:.5 3.5:C5:.5 4:Bb4:1 5.5:G4:.5 6:Bb4:.5 6.5:C5:1.2 8:Ab4:.5 8.75:C5:.5 9.5:Eb5:1 11:C5:.5 11.5:Ab4:.5 12:G4:.75 13:Bb4:.5 13.5:C5:1.5"
    high = "0:F5:.5 .75:Ab5:.5 1.5:G5:.5 2:F5:1 3.5:Eb5:.5 4:D5:.5 4.75:Eb5:.5 5.5:Bb4:1.5 8:C5:.5 8.75:Db5:.5 9.5:C5:.5 10:Ab4:1 11.5:C5:.5 12:Eb5:.5 12.75:D5:.5 13.5:C5:1.8"
    song.add(
        band.play(
            song, 12, melody(0, hook) + melody(8, hook) + melody(16, hook) + melody(24, hook)
        ),
        -22.5,
        -0.25,
        0.4,
    )
    song.add(
        band.play(song, 73, melody(4, high, 0.6) + melody(12, high, 0.6) + melody(20, high, 0.65)),
        -25,
        0.25,
        0.6,
    )
    song.add(kick(song, [4 * b + x for b in all_bars for x in range(4)], 0.8), -21.5)
    song.add(band.play(song, 0, hits(all_bars, SHAKER, steps(0.25), 0.5), True), -29, 0.35)
    clicks = hits(all_bars, RIM, [0.75, 1.5, 2.75, 3.5], 0.6) + hits(
        all_bars, OPEN, steps(1, 0.5), 0.3
    )
    song.add(band.play(song, 0, clicks, True), -28, -0.2, 0.25)
    song.add(band.play(song, 0, hits(range(8, 28), CLAP, [1, 3], 0.6), True), -27, 0, 0.3)
    return finish(song, 1.2)


def coupe_decale(band: Band) -> Sound:
    """Énergique : guitares claires en boucle, percussions serrées, cuivres."""
    song, all_bars = Song(128, 32), range(32)
    chords = [chord("C4 E4 G4"), chord("F3 A3 C4"), chord("G3 B3 D4"), chord("F3 A3 C4")]
    riffs = [
        "G5 E5 C5 E5 G5 A5 G5 E5",
        "A5 F5 C5 F5 A5 C6 A5 F5",
        "B5 G5 D5 G5 B5 D6 B5 G5",
        "A5 F5 C5 F5 A5 G5 F5 D5",
    ]
    picks = [
        (4 * b + 0.5 * i, n(name), 0.4, 0.75 if i % 2 == 0 else 0.6)
        for b in all_bars
        for i, name in enumerate(riffs[b % 4].split())
    ]
    song.add(band.play(song, 27, picks), -22, -0.45, 0.25)
    below = [
        (4 * b + x, key, 0.2, 0.6)
        for b in all_bars
        for x in (0.75, 1.5, 2.75, 3.5)
        for key in chords[b % 4]
    ]
    song.add(band.play(song, 28, below), -25, 0.45, 0.2)
    roots = [n("C2"), n("F1"), n("G1"), n("F1")]
    bass = [
        (4 * b + beat, roots[b % 4] + up, length, 0.85)
        for b in all_bars
        for beat, up, length in (
            (0, 0, 0.6),
            (0.75, 0, 0.3),
            (1.5, 7, 0.4),
            (2, 12, 0.4),
            (2.75, 7, 0.3),
            (3.5, 5, 0.4),
        )
    ]
    song.add(band.play(song, 33, bass), -20.5)
    brass = [
        (4 * b + x, key + 12, length, 0.8)
        for b in [*range(8, 16), *range(24, 32)]
        for x, length in ((0, 0.3), (0.75, 0.3), (1.5, 0.6))
        for key in chords[b % 4]
    ]
    song.add(band.play(song, 61, brass), -24, 0.1, 0.35)
    call = "0:E5:.5 .5:G5:.5 1:G5:.5 1.75:A5:.5 2.5:G5:1 4:F5:.5 4.5:A5:.5 5:A5:.5 5.75:C6:.5 6.5:A5:1 8:G5:.5 8.5:B5:.5 9:B5:.5 9.75:D6:.5 10.5:B5:1 12:C6:.5 12.5:A5:.5 13:F5:.5 13.5:A5:.5 14:G5:1.5"
    song.add(
        band.play(
            song, 12, melody(0, call) + melody(4, call) + melody(16, call) + melody(20, call)
        ),
        -22,
        0.2,
        0.3,
    )
    song.add(kick(song, [4 * b + x for b in all_bars for x in range(4)]), -19)
    roll = hits(all_bars, SNARE, [0.75, 1.5, 2.75, 3.5], 0.65) + hits(
        range(3, 32, 4), SNARE, [3, 3.25, 3.75], 0.7
    )
    song.add(band.play(song, 0, roll, True), -24, 0, 0.2)
    percussion = (
        hits(all_bars, CONGA_MUTE, [0, 1, 2, 3], 0.5)
        + hits(all_bars, CONGA, [0.5, 1.75, 2.5, 3.75], 0.65)
        + hits(all_bars, TUMBA, [1.25, 3.25], 0.6)
    )
    song.add(band.play(song, 0, percussion, True), -25, -0.3, 0.2)
    tops = hits(all_bars, HAT, steps(0.5), 0.45) + hits(all_bars, SHAKER, steps(0.25), 0.5)
    song.add(band.play(song, 0, tops, True), -29, 0.35)
    bell = hits(range(8, 32), COWBELL, [0, 1, 1.75, 2.5, 3.25], 0.45) + hits(
        range(0, 32, 8), CRASH, [0], 0.5
    )
    song.add(band.play(song, 0, bell, True), -31, 0.5, 0.2)
    return finish(song, 0.9)


def acoustic(band: Band) -> Sound:
    """Émotion : guitare en arpèges, cordes qui montent, piano."""
    song, all_bars = Song(76, 20), range(20)
    shapes = ["G2 D3 G3 B3 D4", "D2 A2 D3 F#3 A3", "E2 B2 E3 G3 B3", "C3 G3 C4 E4 G4"]
    picks = [
        (4 * b + 0.5 * i, chord(shapes[b % 4])[string], 1.2, 0.75 if i == 0 else 0.55)
        for b in all_bars
        for i, string in enumerate((0, 2, 3, 4, 1, 3, 4, 3))
    ]
    song.add(band.play(song, 25, picks), -21, -0.2, 0.35)
    pads = [chord("G3 B3 D4"), chord("F#3 A3 D4"), chord("G3 B3 E4"), chord("G3 C4 E4")]
    song.add(band.play(song, 48, comp(pads, range(4, 20), [(0, 4, 0.5)])), -26, 0.1, 0.6)
    theme = "0:B4:1.5 1.5:D5:.5 2:G5:1.5 3.5:F#5:.5 4:A4:1.5 5.5:D5:.5 6:F#5:2 8:G4:1.5 9.5:B4:.5 10:E5:1.5 11.5:D5:.5 12:C5:1 13:D5:1 14:E5:.5 14.5:D5:1.5"
    answer = "0:D5:1 1:B4:.5 1.5:D5:.5 2:G5:1 3:A5:1 4:F#5:1.5 5.5:E5:.5 6:D5:2 8:E5:1 9:G5:.5 9.5:F#5:.5 10:E5:1 11:B4:1 12:C5:1 13:E5:1 14:D5:2"
    song.add(
        band.play(
            song,
            0,
            melody(0, theme, 0.55)
            + melody(4, answer, 0.6)
            + melody(8, theme, 0.65)
            + melody(12, answer, 0.7)
            + melody(16, theme, 0.55),
        ),
        -21,
        0.2,
        0.55,
    )
    song.add(
        band.play(
            song,
            42,
            melody(8, "0:D4:4 4:D4:4 8:E4:4 12:E4:2 14:D4:2", 0.5)
            + melody(12, "0:G4:4 4:F#4:4 8:G4:4 12:G4:2 14:A4:2", 0.55),
        ),
        -25,
        -0.35,
        0.6,
    )
    roots = [n("G1"), n("D2"), n("E2"), n("C2")]
    song.add(
        band.play(
            song, 32, [(4 * b + x, roots[b % 4], 1.9, 0.6) for b in range(4, 20) for x in (0, 2)]
        ),
        -25,
    )
    light = hits(range(8, 16), SHAKER, steps(0.5), 0.35) + hits(
        range(8, 16), TAMBOURINE, [1, 3], 0.3
    )
    song.add(band.play(song, 0, light, True), -33, 0.3, 0.3)
    return finish(song, 2.2)


def afrobeats(band: Band) -> Sound:
    """Festif : rythme dansant, guitare claire, marimba qui reste en tête."""
    song, all_bars = Song(104, 24, swing=0.53), range(24)
    chords = [chord("A3 C4 E4 G4"), chord("F3 A3 C4 E4"), chord("C3 G3 C4 E4"), chord("G3 B3 D4")]
    song.add(
        band.play(
            song, 4, comp(chords, all_bars, [(0, 0.7, 0.6), (1.5, 0.4, 0.5), (2.75, 0.8, 0.55)])
        ),
        -24.5,
        0.1,
        0.35,
    )
    roots = [n("A1"), n("F1"), n("C2"), n("G1")]
    bass = [
        (4 * b + beat, roots[b % 4] + up, length, 0.85)
        for b in all_bars
        for beat, up, length in (
            (0, 0, 0.9),
            (1.5, 0, 0.5),
            (2.25, 12, 0.3),
            (2.75, 7, 0.4),
            (3.5, 0, 0.4),
        )
    ]
    song.add(band.play(song, 38, bass), -21)
    lick = "0:E5:.25 .5:G5:.25 .75:A5:.5 1.75:G5:.25 2.5:E5:.5 3.25:D5:.5 4:C5:.25 4.5:E5:.25 4.75:A5:.5 5.75:G5:.25 6.5:E5:.5 7.25:C5:.5 8:E5:.25 8.5:G5:.25 8.75:C6:.5 9.75:B5:.25 10.5:G5:.5 11.25:E5:.5 12:D5:.25 12.5:G5:.25 12.75:B5:.5 13.75:A5:.25 14.5:G5:1"
    sung = "0:A4:.5 .75:C5:.5 1.5:D5:.5 2:E5:1.2 4:E5:.5 4.75:D5:.5 5.5:C5:.5 6:A4:1.2 8:G4:.5 8.75:C5:.5 9.5:D5:.5 10:E5:1 11.5:G5:.5 12:D5:.75 13:B4:.5 13.5:G4:1.5"
    song.add(
        band.play(
            song, 12, melody(0, lick) + melody(4, lick) + melody(12, lick) + melody(20, lick)
        ),
        -21.5,
        -0.3,
        0.3,
    )
    song.add(band.play(song, 75, melody(8, sung, 0.65) + melody(16, sung, 0.7)), -24, 0.2, 0.5)
    strum = [
        (4 * b + x, key + 12, 0.2, 0.55)
        for b in range(4, 24)
        for x in (0.5, 1.25, 2, 3.25)
        for key in chords[b % 4][:3]
    ]
    song.add(band.play(song, 27, strum), -26, 0.4, 0.3)
    song.add(kick(song, [4 * b + x for b in all_bars for x in (0, 1, 1.75, 2.5, 3.5)]), -19.5)
    clave = hits(all_bars, RIM, [0.75, 1.5, 2.75, 3.5], 0.7) + hits(
        range(8, 24), SNARE, [1.5, 3.5], 0.4
    )
    song.add(band.play(song, 0, clave, True), -25, 0.1, 0.3)
    tops = hits(all_bars, SHAKER, steps(0.25), 0.5) + hits(all_bars, HAT, steps(0.5), 0.4)
    song.add(band.play(song, 0, tops, True), -29, 0.35)
    congas = hits(all_bars, CONGA, [0.5, 2.25, 3.75], 0.6) + hits(all_bars, TUMBA, [1.25, 3], 0.55)
    song.add(band.play(song, 0, congas, True), -26.5, -0.4, 0.25)
    return finish(song, 1.1)


def kalimba(band: Band) -> Sound:
    """Calme : kalimba, harpe et nappes, presque sans batterie."""
    song, all_bars = Song(92, 20, swing=0.54), range(20)
    shapes = ["C4 G4 C5 E5 G5", "A3 E4 A4 C5 E5", "F3 C4 F4 A4 C5", "G3 D4 G4 B4 D5"]
    rolling = [
        (4 * b + 0.5 * i, chord(shapes[b % 4])[string], 0.9, 0.7 if i % 4 == 0 else 0.5)
        for b in all_bars
        for i, string in enumerate((0, 2, 4, 3, 1, 3, 4, 2))
    ]
    song.add(band.play(song, 108, rolling), -21, -0.2, 0.5)
    pads = [chord("E3 G3 C4"), chord("E3 A3 C4"), chord("F3 A3 C4"), chord("D3 G3 B3")]
    song.add(band.play(song, 89, comp(pads, all_bars, [(0, 4, 0.5)])), -26, 0, 0.6)
    tune = "0:G5:1 1.5:E5:.5 2:D5:.5 2.5:C5:1.2 4:E5:1 5.5:D5:.5 6:C5:.5 6.5:A4:1.2 8:C5:1 9.5:A4:.5 10:C5:.5 10.5:D5:1.2 12:B4:.75 13:D5:.5 13.5:G5:2"
    song.add(band.play(song, 46, melody(4, tune, 0.6) + melody(12, tune, 0.65)), -22, 0.25, 0.6)
    song.add(band.play(song, 73, melody(8, tune, 0.5) + melody(16, tune, 0.5)), -25.5, 0.3, 0.7)
    roots = [n("C2"), n("A1"), n("F1"), n("G1")]
    song.add(
        band.play(
            song,
            32,
            [
                (4 * b + x, roots[b % 4], length, 0.7)
                for b in all_bars
                for x, length in ((0, 1.4), (2.5, 1))
            ],
        ),
        -23,
    )
    song.add(kick(song, [4 * b + x for b in range(4, 20) for x in (0, 2.5)], 0.6), -24)
    light = (
        hits(all_bars, SHAKER, steps(0.5), 0.4)
        + hits(range(4, 20), CONGA, [1.5, 3], 0.4)
        + hits(range(4, 20), TUMBA, [3.5], 0.4)
    )
    song.add(band.play(song, 0, light, True), -29, 0.25, 0.35)
    return finish(song, 1.9)


SONGS = {
    "afro-lofi": afro_lofi,
    "amapiano-leger": amapiano,
    "coupe-decale-energie": coupe_decale,
    "acoustique-douceur": acoustic,
    "afrobeats-soleil": afrobeats,
    "kalimba-du-matin": kalimba,
}


def save(sound: Sound, path: Path) -> None:
    with av.open(str(path), "w") as out:
        stream = out.add_stream("libmp3lame", rate=RATE, layout="stereo")
        stream.codec_context.bit_rate = 160_000
        data = (np.clip(sound, -1, 1) * 32767).astype(np.int16)
        for start in range(0, len(data), 1152):
            frame = av.AudioFrame.from_ndarray(
                data[start : start + 1152].reshape(1, -1).copy(), format="s16", layout="stereo"
            )
            frame.sample_rate = RATE
            out.mux(stream.encode(frame))
        out.mux(stream.encode(None))


if __name__ == "__main__":
    players = Band(sys.argv[1])
    OUT.mkdir(parents=True, exist_ok=True)
    for name in sys.argv[2:] or SONGS:
        sound = SONGS[name](players)
        save(sound, OUT / f"{name}.mp3")
        print(f"{name} : {len(sound) / RATE:.1f} s, crête {np.abs(sound).max():.2f}")
