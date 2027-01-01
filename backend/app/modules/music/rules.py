"""Règles de la bibliothèque de musiques. Sans accès à la base."""

from enum import StrEnum

TITLE_MAX = 120
LICENSE_MAX = 300
SOURCE_MAX = 500
# Musique importée. Le poids suit la règle des sons (media.rules.MAX_SIZE) : 5 minutes pèsent 5 à
# 12 Mo en MP3, environ 50 Mo en WAV.
IMPORT_MAX_S = 5 * 60


class Mood(StrEnum):
    CALM = "calm"
    ENERGETIC = "energetic"
    FESTIVE = "festive"
    EMOTION = "emotion"
