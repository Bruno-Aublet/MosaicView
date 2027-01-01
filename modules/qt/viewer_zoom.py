"""
modules/qt/viewer_zoom.py — Calculs du zoom de la visionneuse (ImageViewer),
sans Qt : échelle après un cran, et place de la page après un changement
d'échelle.
"""

# Un cran de molette, Ctrl+Plus ou Ctrl+Moins : multiplié, pour que le pas soit
# le même à l'œil à toutes les échelles
ZOOM_STEP = 1.25
MIN_ZOOM = 0.1
MAX_ZOOM = 10.0


def stepped_zoom(level, steps):
    """Échelle après `steps` crans, négatifs pour réduire, fractionnaires pour
    une molette fine ou un pavé tactile."""
    # Exposant borné : un geste très rapide peut annoncer un nombre de crans énorme
    steps = max(-100.0, min(100.0, steps))
    return max(MIN_ZOOM, min(MAX_ZOOM, level * ZOOM_STEP ** steps))


def zoomed_start(room, start, size, new_size, pos, from_edge=False):
    """Début de la page sur un axe après son passage de `size` à `new_size`, le
    point sous `pos` restant en place. `room` : longueur de la zone d'affichage.

    Une page qui tient dans la zone est centrée, ou calée au début avec
    `from_edge` (hauteur en webtoon). Une page qui dépasse ne découvre pas plus
    de vide qu'avant à ses bords : sans cela, zoomer avec le curseur à côté de
    la page la ferait fuir. Le vide laissé par un déplacement voulu est gardé,
    sauf avec `from_edge`, où le défilement s'arrête aux bords de la page."""
    if new_size <= room:
        return 0 if from_edge else (room - new_size) // 2
    before = after = 0
    if size > room and not from_edge:
        before = max(0, start)
        after = max(0, room - start - size)
    moved = round(pos - (pos - start) * new_size / size)
    return max(room - new_size - after, min(before, moved))
