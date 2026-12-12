# -------------------------
# Redressage automatique (deskew) — détection d'angle + application
# -------------------------
import io
import math
import numpy as np
import cv2
from PIL import Image
from modules.qt.entries import (
    ensure_image_loaded, save_image_to_bytes, free_image_memory, rotate_page_image,
    to_display_mode,
)

# Longueur minimale d'un segment, en fraction du plus petit côté de la page.
# Plus long, un bord de case ou de page incliné n'est plus trouvé : la
# transformée de Hough range les traits par pas de 1°, et sur une grande
# longueur l'écart entre le vrai angle (4,09°) et le pas (4°) coupe le trait en
# morceaux qui n'atteignent plus la longueur demandée. Les segments plus
# courts ramassent aussi des traits du dessin : c'est le vote ci-dessous, et
# non la longueur, qui les écarte.
_MIN_LENGTH_FRACTION = 1 / 8

# Vote : chaque segment pèse sa longueur ; le pic est la fenêtre de
# ±_PEAK_WINDOW_DEG qui réunit le plus de longueur de trait. Les longs bords de
# cases et de page, tous au même angle, l'emportent sur les traits du dessin,
# dispersés. L'angle retenu est la médiane, pondérée par la longueur, des
# segments du pic.
_PEAK_WINDOW_DEG = 1.0

# Nombre minimum de segments dans le pic pour lui faire confiance.
_MIN_PEAK_SEGMENTS = 3

# Le pic doit peser au moins ce multiple du meilleur pic concurrent, pris à
# plus de 2 × _PEAK_WINDOW_DEG de lui. Mesuré : 2,5 à 5,5 sur des pages réelles
# à bords de cases, 1,5 à 2,2 sur un cadre noyé dans des centaines de traits
# parasites, 1,1 sur des traits en tous sens sans direction dominante (page
# alors non mesurable plutôt que tournée au hasard).
_MIN_PEAK_RATIO = 1.5

# Segments à 45° (ou -45°), à cette tolérance près, écartés avant le vote : un
# motif en diagonale (hachures, trame de fond) aligné sur la grille de pixels
# produit cet angle exact en grand nombre, alors qu'une vraie inclinaison de
# scan n'en approche jamais.
_DIAGONAL_TOLERANCE_DEG = 1.0

# Angle mesuré (fiable) en dessous duquel la page est déjà droite : il n'y a
# rien à corriger.
_STRAIGHT_TOLERANCE_DEG = 0.001

# Résultats de deskew_entry. Une page « déjà droite » a été mesurée ; une page
# « non mesurable » n'a donné aucun angle fiable (pas assez de traits droits
# nets, traits en désaccord, angle suspect, image illisible) et peut donc être
# penchée : les deux ne se présentent jamais à l'utilisateur de la même façon.
STRAIGHTENED = "straightened"
ALREADY_STRAIGHT = "already_straight"
NOT_MEASURABLE = "not_measurable"


def is_already_straight(angle):
    """Vrai si l'angle renvoyé par detect_skew_angle est une mesure fiable
    d'une page déjà droite (None = pas de mesure, jamais « droite »)."""
    return angle is not None and abs(angle) < _STRAIGHT_TOLERANCE_DEG


def detect_skew_angle(entry):
    """Détecte l'angle d'inclinaison d'une entrée image via la transformée de Hough
    (Canny + HoughLinesP, puis vote des segments pondéré par leur longueur :
    voir _peak_angle).
    Retourne l'angle de correction en degrés (convention identique à
    straighten_viewer_qt.py : positif/négatif directement utilisable par
    PIL.Image.rotate()), ou None si aucun angle fiable n'a pu être déterminé."""
    if not entry.get("is_image"):
        return None

    img = ensure_image_loaded(entry)
    if img is None:
        return None

    # to_display_mode : converti directement, un gris 16 bits devient presque
    # entièrement blanc, et il n'y a plus aucun contour à détecter.
    gray = np.array(to_display_mode(img).convert("L"))
    h, w = gray.shape[:2]

    # Seuils Canny volontairement élevés (au lieu des 50/150 usuels) : un scan
    # de bande dessinée porte souvent un grain de papier/trame d'impression
    # dense qui, avec des seuils plus permissifs, produit un nombre de faux
    # contours largement supérieur aux vrais traits du dessin — Hough peut
    # alors "coudre" ce bruit en fausses lignes longues, majoritairement à 45°
    # (angle le plus favorisé par la grille de pixels carrée).
    edges = cv2.Canny(gray, 150, 300, apertureSize=3)
    min_line_length = min(w, h) * _MIN_LENGTH_FRACTION
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=100,
                             minLineLength=min_line_length, maxLineGap=20)

    if lines is None:
        return None

    angles = []
    lengths = []
    for line in lines:
        # cv2.HoughLinesP renvoie (N, 4) sur OpenCV 5.x (chaque `line` est déjà
        # [x1, y1, x2, y2]), mais (N, 1, 4) sur d'anciennes versions (4.x) où
        # `line` est [[x1, y1, x2, y2]] — reshape(-1) aplatit les deux formes.
        x1, y1, x2, y2 = np.asarray(line).reshape(-1)
        dx = x2 - x1
        dy = y2 - y1
        if dx == 0 and dy == 0:
            continue
        angle_deg = math.degrees(math.atan2(dy, dx))

        # Normalise dans [-90, 90]
        if angle_deg > 90:
            angle_deg -= 180
        elif angle_deg < -90:
            angle_deg += 180

        # Ramène à l'écart par rapport à l'axe le plus proche (horizontal ou
        # vertical) — même convention que straighten_viewer_qt.py::_on_line_drawn.
        abs_angle = abs(angle_deg)
        if abs_angle <= 45:
            correction = angle_deg
        else:
            correction = angle_deg - 90 if angle_deg >= 0 else angle_deg + 90
        if abs(abs(correction) - 45.0) <= _DIAGONAL_TOLERANCE_DEG:
            continue
        angles.append(correction)
        lengths.append(math.hypot(dx, dy))

    return _peak_angle(np.array(angles), np.array(lengths))


def _window_lengths(sorted_angles, cumulative, centers, half_width):
    """Longueur totale des segments (angles triés, longueurs cumulées) dont
    l'angle est à ±half_width de chaque centre."""
    lo = np.searchsorted(sorted_angles, centers - half_width, side="left")
    hi = np.searchsorted(sorted_angles, centers + half_width, side="right")
    return cumulative[hi] - cumulative[lo]


def _peak_angle(angles, lengths):
    """Angle du pic du vote pondéré par la longueur (voir _PEAK_WINDOW_DEG),
    ou None si le pic n'est pas assez net (_MIN_PEAK_SEGMENTS,
    _MIN_PEAK_RATIO)."""
    if len(angles) < _MIN_PEAK_SEGMENTS:
        return None
    order = np.argsort(angles)
    angles, lengths = angles[order], lengths[order]
    cumulative = np.concatenate(([0.0], np.cumsum(lengths)))

    weights = _window_lengths(angles, cumulative, angles, _PEAK_WINDOW_DEG)
    center = float(angles[int(np.argmax(weights))])
    best = float(weights.max())
    in_peak = np.abs(angles - center) <= _PEAK_WINDOW_DEG

    # Meilleur pic concurrent : centres pris assez loin pour que sa fenêtre ne
    # recoupe pas celle du pic retenu
    far = np.abs(angles - center) > 2 * _PEAK_WINDOW_DEG
    rival = float(weights[far].max()) if far.any() else 0.0

    if in_peak.sum() < _MIN_PEAK_SEGMENTS:
        return None
    if rival and best < _MIN_PEAK_RATIO * rival:
        return None

    # Médiane des angles du pic, pondérée par la longueur
    peak_angles, peak_lengths = angles[in_peak], lengths[in_peak]
    peak_cumulative = np.cumsum(peak_lengths)
    return float(peak_angles[np.searchsorted(peak_cumulative, peak_cumulative[-1] / 2)])


def deskew_entry_data(entry, state=None):
    """Détecte et corrige automatiquement l'inclinaison d'une entrée image.
    Retourne True si un angle fiable a été détecté et appliqué, False sinon
    (entrée non modifiée dans ce cas)."""
    return deskew_entry(entry, state) == STRAIGHTENED


def deskew_entry(entry, state=None):
    """Détecte et corrige automatiquement l'inclinaison d'une entrée image.
    Retourne STRAIGHTENED (angle fiable appliqué), ALREADY_STRAIGHT (angle
    fiable nul) ou NOT_MEASURABLE (aucun angle fiable) ; l'entrée n'est
    modifiée que dans le premier cas."""
    angle = detect_skew_angle(entry)
    if angle is None:
        return NOT_MEASURABLE
    if is_already_straight(angle):
        return ALREADY_STRAIGHT
    return apply_skew_angle(entry, angle, state)


def apply_skew_angle(entry, angle, state=None):
    """Tourne l'entrée de `angle` (déjà mesuré par detect_skew_angle, sans le
    remesurer). Retourne STRAIGHTENED, ou NOT_MEASURABLE si l'image ne se
    lit pas (entrée alors non modifiée)."""
    from modules.qt.image_ops import has_several_frames, transform_animated_entry
    if has_several_frames(entry):
        # Angle mesuré sur la première frame, appliqué à toutes : sans ça,
        # l'image animée serait réécrite avec sa seule première image.
        free_image_memory(entry)
        entry["bytes"] = transform_animated_entry(
            entry, lambda f: rotate_page_image(f, angle, fillcolor="white"))
        entry["_thumbnail"] = None
        entry["large_thumb_pil"] = None
        entry["qt_pixmap_large"] = None
        entry["qt_qimage_large"] = None
        entry["_hash"] = None
        if state is not None:
            from modules.qt.comic_info import get_page_image_index, update_page_entries_in_xml_data
            idx = get_page_image_index(state, entry)
            if idx is not None:
                update_page_entries_in_xml_data(state, [(idx, entry)])
        return STRAIGHTENED

    img = ensure_image_loaded(entry)
    if img is None:
        return NOT_MEASURABLE

    rotated_img = rotate_page_image(img, angle, fillcolor="white")
    img.close()
    entry["img"] = rotated_img
    try:
        entry["bytes"] = save_image_to_bytes(entry)
    except Exception:
        # Image non écrite : la page afficherait un résultat absent de ses bytes.
        entry["img"] = None
        raise
    entry["img"] = None
    entry["_thumbnail"] = None
    entry["large_thumb_pil"] = None
    entry["qt_pixmap_large"] = None
    entry["qt_qimage_large"] = None
    entry["_hash"] = None

    if state is not None:
        from modules.qt.comic_info import get_page_image_index, update_page_entries_in_xml_data
        idx = get_page_image_index(state, entry)
        if idx is not None:
            update_page_entries_in_xml_data(state, [(idx, entry)])

    free_image_memory(entry)
    return STRAIGHTENED
