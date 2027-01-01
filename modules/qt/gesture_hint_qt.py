"""
modules/qt/gesture_hint_qt.py — Rappel des gestes (zoomer, changer de page,
déplacer l'image) affiché sous une page avant / après : comparaison de la
visionneuse (viewer_compare_qt) et aperçu de la compression (page_preview_qt).

Dessiné, donc relu dans la langue et la police courantes à chaque affichage.
"""

import unicodedata

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import QWidget

from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.localization import _
from modules.qt.state import get_current_theme

_GESTURES = ("zoom", "page", "move")
_GAP = 50    # entre deux gestes, un trait au milieu


def _rows(width: int) -> list[list[tuple]]:
    """Lignes de (geste, sa largeur, action, sa largeur) tenant dans `width`.
    Un geste n'est jamais coupé, il passe entier à la ligne."""
    bold = QFontMetrics(_get_current_font(11, bold=True))
    normal = QFontMetrics(_get_current_font(11))
    space = normal.horizontalAdvance(" ")
    rows, used = [], 0
    for name in _GESTURES:
        gesture, action = _(f"viewer.compare_{name}_gesture"), _(f"viewer.compare_{name}_action")
        item = (gesture, bold.horizontalAdvance(gesture) + 2 * space,
                action, normal.horizontalAdvance(action) + space)
        item_width = item[1] + item[3]
        if rows and used + _GAP + item_width <= width:
            rows[-1].append(item)
            used += _GAP + item_width
        else:
            rows.append([item])
            used = item_width
    return rows


def _row_height() -> int:
    return QFontMetrics(_get_current_font(11, bold=True)).height() + 4


def gestures_height(width: int) -> int:
    return len(_rows(width)) * _row_height() + 6


def paint_gestures(painter: QPainter, x: int, y: int, width: int):
    """Gestes en gras, leur action en normal, séparés par un trait, centrés
    dans `width`."""
    theme = get_current_theme()
    height = _row_height()
    bold, normal = _get_current_font(11, bold=True), _get_current_font(11)
    painter.setPen(QColor(theme["text"]))
    y += 2
    for row in _rows(width):
        used = sum(g + a for _g, g, _a, a in row) + _GAP * (len(row) - 1)
        left = x + (width - used) // 2
        for i, (gesture, gesture_w, action, action_w) in enumerate(row):
            if i:
                painter.fillRect(left - _GAP // 2 - 1, y + 2, 2, height - 4,
                                 QColor(theme["separator"]))
            parts = [(bold, gesture, gesture_w), (normal, action, action_w)]
            if any(unicodedata.bidirectional(char) in ("R", "AL") for char in gesture):
                parts.reverse()    # langue lue de droite à gauche
            for font, text, part_width in parts:
                painter.setFont(font)
                painter.drawText(QRect(left, y, part_width, height),
                                 Qt.AlignCenter | Qt.TextSingleLine, text)
                left += part_width
            left += _GAP
        y += height


class GestureHint(QWidget):
    """Le rappel sous forme de widget, sur toute la largeur de sa fenêtre."""

    def refresh(self):
        """Langue, police, thème ou largeur changés."""
        self.setFixedHeight(gestures_height(self.width()))
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self.refresh()

    def paintEvent(self, _event):
        painter = QPainter(self)
        paint_gestures(painter, 0, 0, self.width())
        painter.end()
