"""
modules/qt/target_size.py — Conversion de pages en visant un poids par page.

Aucune dépendance Qt. Le poids visé est celui d'une page simple : une double page
vise deux fois ce poids, une triple trois fois. Le nombre de pages d'une image se
lit dans sa forme, jamais dans ses dimensions : une BD mélange souvent des images
de définitions différentes, et une page simple plus petite que les autres reste
une page simple.

Fonctions publiques :
  reference_size(sizes, find_reference)
  page_count(size, ref_size)
  search_quality(encode, limit, start, should_stop, lowest, highest)
  convert_page_to_target(entry, target_format, target_bytes, start, should_stop)
  parse_weight(text)
"""

import math
import re

from modules.qt.entries import STRONGEST_JPEG_QUALITY, page_format
from modules.qt.image_ops import _ANIMATABLE_FORMATS, convert_image_data, is_animated_entry

# Bornes de la recherche : toute l'étendue du curseur de qualité. Le poids demandé
# est le choix de l'utilisateur, aucune limite plus étroite ne lui est imposée.
# En JPEG, la recherche descend sous 1, jusqu'à STRONGEST_JPEG_QUALITY, quand la
# qualité 1 ne suffit pas.
MIN_QUALITY = 1
MAX_QUALITY = 100
# Qualité essayée en premier, et celle des pages animées
START_QUALITY = 75
ANIMATED_QUALITY = 85

# Croissance du logarithme du poids par point de qualité, tant qu'un seul essai
# est connu (ordre de grandeur commun à JPEG, WebP et AVIF)
_LOG_SLOPE = 0.03
# Au-delà, dichotomie : le nombre d'essais reste borné même si le poids
# n'évolue pas comme l'estimation le suppose
_MAX_ESTIMATES = 4

# Issue d'une page
REACHED = "reached"   # convertie, dans la limite
ABOVE = "above"       # encore au-dessus de la limite (convertie ou laissée telle quelle)
KEPT = "kept"         # déjà assez légère dans ce format : laissée telle quelle

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d*)?|[.,]\d+")


def reference_size(sizes, find_reference):
    """(largeur, hauteur) d'une page simple, None sans aucune page. sizes : (largeur, hauteur)
    des pages du document. find_reference : détection de la page normale du
    redimensionnement (resize_dialog_qt.cluster_and_find_reference), appelée
    pour les largeurs puis pour les hauteurs."""
    sizes = list(sizes)
    if not sizes:
        return None
    return find_reference([w for w, _h in sizes])[0], find_reference([h for _w, h in sizes])[0]


def page_count(size, ref_size):
    """Nombre de pages d'une image d'après sa forme comparée à celle d'une page
    simple : 2 pour une double page, côte à côte ou empilée. Au moins 1, et 1
    pour des dimensions inconnues (None)."""
    if not size or not ref_size or not all(size) or not all(ref_size):
        return 1
    ratio = (size[0] / size[1]) / (ref_size[0] / ref_size[1])
    if ratio < 1:
        ratio = 1 / ratio   # pages empilées
    return int(ratio + 0.5)


def _next_quality(low, high, fits, over, limit, tries):
    """Prochaine qualité à essayer entre low et high. fits, over : (qualité,
    poids) du meilleur essai dans la limite et du plus léger au-dessus, ou None."""
    middle = (low + high) // 2
    if tries >= _MAX_ESTIMATES:
        return middle
    goal = math.log(max(1, limit))
    if fits and over:
        rise = math.log(over[1]) - math.log(fits[1])
        if rise <= 0:
            return middle
        guess = fits[0] + (over[0] - fits[0]) * (goal - math.log(fits[1])) / rise
    else:
        quality, size = fits or over
        guess = quality + (goal - math.log(size)) / _LOG_SLOPE
    return min(high, max(low, round(guess)))


def search_quality(encode, limit, start=START_QUALITY, should_stop=None, lowest=MIN_QUALITY,
                   highest=MAX_QUALITY):
    """(qualité, bytes) de la meilleure qualité, entre `lowest` et `highest`,
    dont le poids tient dans `limit` octets ; à défaut, l'essai le plus léger. encode(qualité) → bytes. should_stop : arrête la recherche
    après l'essai en cours (annulation), avec le meilleur essai connu."""
    low, high = lowest, highest
    quality = min(high, max(low, start))
    fits = over = lightest = None   # (qualité, bytes)
    tries = 0
    while True:
        data = encode(quality)
        tries += 1
        if len(data) <= limit:
            fits = (quality, data)
            low = quality + 1
        else:
            over = (quality, data)
            if lightest is None or len(data) <= len(lightest[1]):
                lightest = over
            high = quality - 1
        if low > high or (should_stop is not None and should_stop()):
            break
        quality = _next_quality(low, high,
                                fits and (fits[0], len(fits[1])),
                                over and (over[0], len(over[1])), limit, tries)
    return fits or lightest


def convert_page_to_target(entry, target_format, target_bytes, start=START_QUALITY,
                           should_stop=None):
    """Convertit une page en visant `target_bytes` octets (déjà multipliés
    par son nombre de pages). Retourne (new_entry, failure, issue, qualité) : new_entry et
    failure comme convert_image_data, tous deux None pour une page laissée telle
    quelle ; issue vaut REACHED, ABOVE ou KEPT, None en cas d'échec ; qualité
    est un bon départ pour la page suivante.

    Une page déjà dans ce format est laissée telle quelle si elle tient dans la
    limite, ou si la réencoder ne l'allège pas : elle perdrait en qualité pour
    rien. Une page animée n'est convertie qu'une fois, à qualité fixe : son
    poids dépend de son nombre d'images plus que de ses dimensions."""
    size = len(entry.get("bytes") or b"")
    same_format = page_format(entry.get("extension")) == target_format
    animated = is_animated_entry(entry) and target_format in _ANIMATABLE_FORMATS
    unchanged = KEPT if size <= target_bytes else ABOVE
    if size and same_format and (animated or size <= target_bytes):
        return None, None, unchanged, start

    if animated:
        new_entry, failure = convert_image_data(entry, target_format, ANIMATED_QUALITY)
        quality = start
    else:
        found = [start]

        def pick(encode):
            found[0], data = search_quality(encode, target_bytes, start, should_stop)
            if (len(data) > target_bytes and target_format == "JPEG"
                    and not (should_stop is not None and should_stop())):
                # Seulement ici : sous 1, une qualité trop basse peut peser
                # plus que la qualité 1, qu'une recherche unique manquerait
                stronger, strong_data = search_quality(
                    encode, target_bytes, start, should_stop,
                    STRONGEST_JPEG_QUALITY, MIN_QUALITY - 1)
                if len(strong_data) < len(data):
                    found[0], data = stronger, strong_data
            return data

        new_entry, failure = convert_image_data(entry, target_format, start, pick_quality=pick)
        quality = found[0]
    if new_entry is None:
        return None, failure, None, start
    new_size = len(new_entry["bytes"])
    if same_format and new_size >= size:
        return None, None, unchanged, quality
    return new_entry, None, REACHED if new_size <= target_bytes else ABOVE, quality


def parse_weight(text):
    """Nombre saisi (virgule ou point), None s'il n'est pas lisible."""
    text = text.strip()
    return float(text.replace(",", ".")) if _NUMBER_RE.fullmatch(text) else None
