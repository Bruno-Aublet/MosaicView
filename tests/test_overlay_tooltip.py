"""OverlayTooltip.show_tooltip (overlay_tooltip_qt) : hauteur de l'info-bulle.

Méthode extraite par ast_loader et exécutée sur un faux QLabel, sans Qt.
"""
import sys
import types

import ast_loader

LINE = 20

Methods = ast_loader.load_methods("overlay_tooltip_qt.py", "OverlayTooltip", ("show_tooltip",))


class _Label:
    """QLabel de largeur maximale 340 : adjustSize prend la hauteur du texte à
    sa largeur idéale, même quand la largeur obtenue est plus petite."""

    def __init__(self, ideal_width, ideal_lines, lines_at_max):
        self.ideal = (ideal_width, ideal_lines * LINE)
        self.needed = lines_at_max * LINE
        self.size = (0, 0)
        self.shown_size = None

    def setText(self, text):
        self.text = text

    def setFont(self, font):
        self.font = font

    def adjustSize(self):
        self.size = (min(self.ideal[0], 340), self.ideal[1])

    def width(self):
        return self.size[0]

    def height(self):
        return self.size[1]

    def heightForWidth(self, width):
        assert width == self.size[0]
        return self.needed

    def resize(self, width, height):
        self.size = (width, height)

    def raise_(self):
        pass

    def show(self):
        self.shown_size = self.size


class _Tip(Methods):
    def __init__(self, label):
        self._label = label
        self.placed_size = None

    def _reposition(self):
        self.placed_size = self._label.size


def _shown(monkeypatch, label):
    fonts = types.ModuleType("modules.qt.font_manager_qt")
    fonts.get_current_font = lambda: "police"
    monkeypatch.setitem(sys.modules, "modules.qt.font_manager_qt", fonts)
    tip = _Tip(label)
    tip.show_tooltip("texte")
    # Placée d'après sa taille définitive, sinon elle dépasserait de la fenêtre
    assert tip.placed_size == label.shown_size
    return label.shown_size


def test_text_wider_than_the_maximum_keeps_its_last_line(monkeypatch):
    assert _shown(monkeypatch, _Label(381, 7, 8)) == (340, 8 * LINE)


def test_text_that_fits_keeps_its_size(monkeypatch):
    assert _shown(monkeypatch, _Label(322, 7, 7)) == (322, 7 * LINE)
