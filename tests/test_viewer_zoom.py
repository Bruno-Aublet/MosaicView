"""Zoom de la visionneuse (viewer_zoom.py, et ImageViewer.adjust_zoom,
reset_zoom, fit_zoom_to_window, _settle_new_page).

Vérifié :
- un cran multiplie l'échelle, dans les limites de 10 % à 1000 % ;
- le point de la page sous le curseur (ou au centre de la fenêtre) ne bouge
  pas ; une page qui tient dans la fenêtre est recentrée ;
- le webtoon garde sa page calée en haut et son défilement dans les bords ;
- zoomer ne refait pas l'image affichée, ce qui serait lent et arrêterait la
  lecture d'une image animée ;
- une page qui tient dans la fenêtre est recentrée en arrivant dessus.

image_viewer_qt.py importe PySide6 : les méthodes sont extraites par AST, la
zone d'affichage est remplacée.
"""
import types

import pytest

import ast_loader
from modules.qt.viewer_zoom import MAX_ZOOM, MIN_ZOOM, stepped_zoom, zoomed_start

METHODS = {"_fit_level", "_page_geometry", "_place_page", "_zoom_to", "adjust_zoom",
           "reset_zoom", "fit_zoom_to_window", "_settle_new_page"}
Base = ast_loader.load_methods("image_viewer_qt.py", "ImageViewer", METHODS,
                               stepped_zoom=stepped_zoom, zoomed_start=zoomed_start)


class Canvas:
    def __init__(self, page, room):
        self._current_pixmap = types.SimpleNamespace(width=lambda: page[0],
                                                     height=lambda: page[1])
        # Quatre valeurs (x, y, largeur, hauteur) : cadre « Après » d'une
        # comparaison, « Avant » étant 600 pixels plus à gauche
        comparing = len(room) == 4
        self.page_area = lambda: room if comparing else (0, 0, *room)
        self.before_shift = lambda: 600 if comparing else 0
        self.pan_offset_x = self.pan_offset_y = 0
        self.display_offset_x = self.display_offset_y = 0
        self.display_width = self.display_height = 0
        self.reduced = 0

    def set_geometry_only(self, x, y, w, h):
        self.display_offset_x, self.display_offset_y = x, y
        self.display_width, self.display_height = w, h

    def reduce_page(self):
        self.reduced += 1


class Viewer(Base):
    """display_image n'existe pas ici : l'appeler ferait échouer le test."""
    WEBTOON_MAX_WIDTH_PX = 900

    def __init__(self, page=(2000, 3000), room=(1000, 800), zoom=0.5, mode="single", pan=(0, 0)):
        self._canvas = Canvas(page, room)
        self._canvas.pan_offset_x, self._canvas.pan_offset_y = pan
        self.zoom_level, self.page_mode = zoom, mode
        self._manual_zoom = False
        self.displayed_left_idx = None
        self.overlays = 0
        self._place_page()

    def _sync_tool_overlays(self):
        self.overlays += 1

    def _show_zoom_level(self):
        pass

    def page_point(self, x, y):
        """Point de la page (en pixels de la page) montré en (x, y)."""
        c = self._canvas
        return ((x - c.display_offset_x) * c._current_pixmap.width() / c.display_width,
                (y - c.display_offset_y) * c._current_pixmap.height() / c.display_height)


def at(x, y):
    return types.SimpleNamespace(x=lambda: x, y=lambda: y)


def test_steps_multiply_the_scale_within_its_limits():
    assert stepped_zoom(1.0, 1) == 1.25
    assert stepped_zoom(1.0, -1) == pytest.approx(0.8)
    assert stepped_zoom(stepped_zoom(0.3, 1), -1) == pytest.approx(0.3)
    # Quatre quarts de cran d'une molette fine valent un cran
    level = 1.0
    for _i in range(4):
        level = stepped_zoom(level, 0.25)
    assert level == pytest.approx(1.25)
    assert stepped_zoom(1.0, 1e9) == MAX_ZOOM and stepped_zoom(1.0, -1e9) == MIN_ZOOM


@pytest.mark.parametrize("steps", [1, 3, -1])
@pytest.mark.parametrize("pos", [(300, 200), (900, 700), (500, 400)])
def test_the_point_under_the_cursor_stays_in_place(pos, steps):
    viewer = Viewer(zoom=2.0, pan=(150, -220))
    before = viewer.page_point(*pos)
    viewer.adjust_zoom(steps, at(*pos))
    assert viewer.page_point(*pos) == pytest.approx(before, abs=1.5)
    assert viewer._manual_zoom and viewer.overlays == 2


AFTER_FRAME = (612, 200, 576, 560)


@pytest.mark.parametrize("pos", [(605, 250), (700, 300), (1100, 700)])
@pytest.mark.parametrize("steps", [2, -2])
def test_in_a_comparison_the_point_stays_in_place_on_both_sides(pos, steps):
    viewer = Viewer(room=AFTER_FRAME, zoom=2.0, pan=(150, -220))
    before = viewer.page_point(*pos)
    viewer.adjust_zoom(steps, at(*pos))
    assert viewer.page_point(*pos) == pytest.approx(before, abs=1.5)
    # Curseur au même point de la page, sur « Avant »
    viewer = Viewer(room=AFTER_FRAME, zoom=2.0, pan=(150, -220))
    viewer.adjust_zoom(steps, at(pos[0] - 600, pos[1]))
    assert viewer.page_point(*pos) == pytest.approx(before, abs=1.5)


def test_in_a_comparison_ctrl_0_fits_the_page_in_its_frame():
    viewer = Viewer(room=AFTER_FRAME, zoom=2.0, pan=(700, -900))
    viewer.fit_zoom_to_window()
    c = viewer._canvas
    x, y, width, height = AFTER_FRAME
    assert c.display_offset_x >= x and c.display_offset_x + c.display_width <= x + width
    assert c.display_offset_y >= y and c.display_offset_y + c.display_height <= y + height


@pytest.mark.parametrize("zoom", [lambda v: v.adjust_zoom(1), lambda v: v.reset_zoom()])
def test_without_a_cursor_the_centre_of_the_window_stays_in_place(zoom):
    viewer = Viewer(zoom=2.0, pan=(700, -900))
    before = viewer.page_point(500, 400)
    zoom(viewer)
    assert viewer.page_point(500, 400) == pytest.approx(before, abs=1.5)


def test_a_page_that_fits_again_is_centred():
    viewer = Viewer(zoom=0.5)
    viewer.adjust_zoom(4, at(10, 10))
    assert viewer._canvas.pan_offset_x != 0
    viewer.adjust_zoom(-10, at(900, 700))
    assert (viewer._canvas.pan_offset_x, viewer._canvas.pan_offset_y) == (0, 0)


def test_zooming_beside_the_page_leaves_no_empty_space():
    """Curseur dans la marge, à gauche d'une page étroite."""
    viewer = Viewer(page=(1000, 3000), zoom=0.9)
    viewer.adjust_zoom(1, at(5, 400))
    c = viewer._canvas
    assert c.display_width > 1000
    assert c.display_offset_x <= 0 and c.display_offset_x + c.display_width >= 1000


def test_space_left_by_a_wanted_move_is_kept():
    """Page glissée pour voir son coin au milieu de la fenêtre."""
    viewer = Viewer(zoom=1.0, pan=(1000, 1500))
    assert viewer._canvas.display_offset_x == 500
    viewer.adjust_zoom(1, at(500, 400))
    assert viewer._canvas.display_offset_x == 500


def test_ctrl_0_fits_and_centres_the_page():
    viewer = Viewer(zoom=2.0, pan=(700, -900))
    viewer._manual_zoom = True
    viewer.fit_zoom_to_window()
    c = viewer._canvas
    assert viewer.zoom_level == pytest.approx(780 / 3000) and not viewer._manual_zoom
    assert (c.pan_offset_x, c.pan_offset_y) == (0, 0)


def test_webtoon_keeps_its_place_and_its_edges():
    viewer = Viewer(page=(800, 10000), zoom=1.0, mode="webtoon", pan=(0, -4000))
    before = viewer.page_point(400, 300)[1]
    viewer.adjust_zoom(1, at(400, 300))
    assert viewer.page_point(400, 300)[1] == pytest.approx(before, abs=1.5)
    assert viewer._canvas.pan_offset_y == viewer._canvas.display_offset_y
    # Haut de la page : rien n'est découvert au-dessus d'elle
    viewer = Viewer(page=(800, 10000), zoom=1.0, mode="webtoon")
    viewer.adjust_zoom(-1, at(400, 700))
    assert viewer._canvas.display_offset_y == 0
    # Bas de la page, puis page plus courte que la fenêtre
    viewer = Viewer(page=(800, 10000), zoom=1.0, mode="webtoon", pan=(0, -9200))
    viewer.adjust_zoom(-1, at(400, 10))
    assert viewer._canvas.display_offset_y + viewer._canvas.display_height == 800
    assert zoomed_start(800, -50, 900, 500, 400, from_edge=True) == 0


def test_a_wheel_event_without_movement_changes_nothing():
    viewer = Viewer(zoom=0.5)
    viewer.adjust_zoom(0, at(10, 10))
    assert viewer.zoom_level == 0.5 and not viewer._manual_zoom


def test_overlays_are_not_moved_over_two_pages():
    """Le cadre, le trait et les textes appartiennent à une seule page."""
    viewer = Viewer(zoom=0.5)
    viewer.displayed_left_idx, viewer.overlays = 1, 0
    viewer.adjust_zoom(1)
    assert viewer.overlays == 0


def test_new_page_that_fits_is_centred_and_reduced_at_once():
    viewer = Viewer(page=(1000, 3000), zoom=0.5, pan=(300, -200))
    viewer._settle_new_page()
    c = viewer._canvas
    # Tient en largeur, dépasse en hauteur : seule la hauteur garde sa place
    assert (c.pan_offset_x, c.pan_offset_y, c.reduced) == (0, -200, 1)
