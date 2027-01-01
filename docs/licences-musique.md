# Licences des musiques

Une musique n’entre dans la bibliothèque NEEM que si sa licence autorise **deux** usages :

1. la publicité payante (TikTok, Meta…) ;
2. la mise à disposition de nos clients dans une bibliothèque.

Le second point écarte beaucoup de sources « gratuites » : les conditions d’ElevenLabs Music, par
exemple, interdisent de créer une bibliothèque avec ses musiques (section 4.2, lue le 1ᵉʳ janvier 2027).

| Musique | Ambiance | Licence | Source |
| --- | --- | --- | --- |
| Afro Lo-fi | Calme | Œuvre originale de NEEM | `backend/scripts/compose_music.py` |
| Kalimba du matin | Calme | Œuvre originale de NEEM | `backend/scripts/compose_music.py` |
| Coupé-décalé énergie | Énergique | Œuvre originale de NEEM | `backend/scripts/compose_music.py` |
| Amapiano léger | Festif | Œuvre originale de NEEM | `backend/scripts/compose_music.py` |
| Afrobeats soleil | Festif | Œuvre originale de NEEM | `backend/scripts/compose_music.py` |
| Acoustique douceur | Émotion | Œuvre originale de NEEM | `backend/scripts/compose_music.py` |

## Instruments utilisés

Les notes sont écrites dans `backend/scripts/compose_music.py`. Elles sont jouées avec la banque de
sons **MuseScore_General** (licence MIT, [fichier de licence](https://ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/MuseScore_General_License.md)) :
© 2000-2008 Frank Wen, © 2014-2017 Michael Cowgill, © 2018-2019 S. Christian Collins,
© 2002 Ethan Winer, © 2016 Michael Schorsch. La grosse caisse et la basse « log drum » sont calculées
par notre code.

## Musiques importées par les clients

Elles restent privées à leur espace. Le client coche « J’ai le droit d’utiliser cette musique dans une
publicité » ; la date de son accord est gardée (`music_tracks.rights_confirmed_at`).
