"""Comparaison avant / après de la visionneuse (viewer_compare_qt.py).

Vérifié :
- un essai ne modifie jamais la page, et part toujours d'elle ;
- le poids montré est exactement celui de la page une fois le réglage appliqué ;
- « Appliquer » quitte l'outil, n'essaie pas le réglage une seconde fois, et
  garde le réglage si la page n'a pas pu être modifiée ;
- « Annuler » revient au départ ; le réglage en attente suit le changement de
  page et compte comme un travail non validé ;
- une réponse périmée (autre page, outil quitté) n'est jamais affichée ;
- une page que l'outil ne sait pas traiter est refusée avec sa raison ;
- un réglage abandonné en quittant l'outil ne revient pas à sa réouverture ;
- une pipette (niveaux, transparence) n'agit que sur la page du côté « Après » ;
- un outil qui dessine lui-même son résultat (transparence) le montre aussitôt,
  et le garde sur sa page quand on change de page ou d'outil.

Le module importe PySide6 : la classe est extraite par AST, le calcul en
arrière-plan et l'affichage sont remplacés.
"""
import io
import sys
import types
from collections import namedtuple

import pytest
from PIL import Image

import ast_loader
from modules.qt.archive_names import IMAGE_EXTS
from modules.qt.entries import create_entry
from modules.qt.image_ops import has_several_frames
from modules.qt.image_processing_qt import adjust_entry, apply_image_adjustments
from modules.qt.state import AppState

Tool = namedtuple("Tool", "settings refusal apply reset follows_page own_work",
                  defaults=(False, False))
TOOLS = {"compression": Tool("_settings", "_refusal", "_apply", "_reset"),
         "saturation": Tool("_settings", "_single_image_refusal", "_apply", "_reset_other"),
         "effects": Tool("_settings", "_single_image_refusal", "_apply", "_sync_choices",
                         follows_page=True),
         "transparency": Tool("_drawn_settings", "_single_image_refusal", "_apply_drawn", None,
                              own_work=True)}


class Worker:
    """Retient les demandes au lieu de les calculer."""
    created = []

    def __init__(self):
        self.asked, self.stopped = [], False
        signal = types.SimpleNamespace(connect=lambda slot: None, disconnect=lambda slot: None)
        self.ready = self.failed = signal
        Worker.created.append(self)

    def start(self):
        pass

    def ask(self, number, entry, settings):
        self.asked.append((number, entry, settings))

    def stop(self):
        self.stopped = True


class Timer:
    """Minuterie qui n'avance pas seule : le test appelle _on_compare_wait."""

    def __init__(self, _parent):
        self.active = False
        self.timeout = types.SimpleNamespace(connect=lambda slot: None)

    def setSingleShot(self, _single):
        pass

    setInterval = setSingleShot

    def start(self):
        self.active = True

    def stop(self):
        self.active = False

    def isActive(self):
        return self.active


METHODS = {"_follow_compare_wait", "_on_compare_wait", "_compare_wait_text",
           "_compare_is_drawn", "_init_compare_viewer_state", "_sync_compare", "_stop_compare_worker",
           "_forget_compare_result", "_compare_entry", "_compare_keeps_setting",
           "_compare_refusal", "_compare_settings", "_compare_has_work",
           "_compare_setting_changed", "_refresh_compare", "_ask_compare", "_on_compare_ready",
           "_on_compare_failed", "_compare_page_pixmap", "_show_compare_after",
           "_compare_message", "_compare_captions", "validate_compare", "_cancel_compare",
           "_restart_compare", "_reset_compare_tools", "_single_image_refusal",
           "_format_refusal", "_compare_answer_is_late"}
Base = ast_loader.load_methods(
    "viewer_compare_qt.py", "CompareViewerMixin", METHODS, COMPARE_TOOLS=TOOLS,
    DRAWN_IMAGE="drawn_image", QTimer=Timer, _WAIT_MESSAGE_DELAY_MS=250,
    _CompareWorker=Worker, park_qthread=lambda worker: None,
    _After=namedtuple("_After", "pixmap weight size"),
    _DISPLAY_KEYS=("img", "_thumbnail", "large_thumb_pil", "qt_pixmap_large", "qt_qimage_large"),
    QPixmap=types.SimpleNamespace(fromImage=lambda image: image),
    has_several_frames=has_several_frames,
    format_file_size=lambda size: f"{size} o", exception_text=str,
    size_change_text=lambda before, after: f"{after - before:+d}",
    _=lambda key, **kwargs: key + "".join(f" {v}" for v in kwargs.values()))


class Canvas:
    def __init__(self):
        self._before_pixmap = self.after = None
        self.comparing = False

    def set_comparing(self, comparing):
        self.comparing = comparing
        self._before_pixmap = None

    def set_before_pixmap(self, pixmap):
        self._before_pixmap = pixmap

    def set_after_pixmap(self, pixmap):
        self.after = pixmap

    def update(self):
        pass

    def _update_validate_btn_state(self):
        pass

    _update_cancel_btn_state = _update_validate_btn_state


class Viewer(Base):
    def __init__(self, entries):
        self._doc_state = types.SimpleNamespace(images_data=entries)
        self.current_idx = 0
        self._canvas = Canvas()
        self._manual_zoom = self._zoom_initialized = True
        self._toolbar = types.SimpleNamespace(set_active_tool=self._sync_compare)
        self.value, self.applied, self.apply_works = 90, [], True
        self.drawn = {}    # page -> image de travail (outil own_work)
        self._init_compare_viewer_state()

    def _settings(self):
        return None if self.value >= 100 else {"compression_quality": self.value}

    def _refusal(self, entry):
        return None if entry["extension"] == ".jpg" else (lambda: "refus")

    def _apply(self):
        if not self.apply_works:
            return False
        self.applied.append(self.value)
        self._doc_state.images_data[self.current_idx]["bytes"] = b"compresse"
        self.display_image()
        return True

    def _drawn_settings(self):
        image = self.drawn.get(self.current_idx)
        return None if image is None else {"drawn_image": image}

    def _apply_drawn(self):
        self._compare_entry()["bytes"] = b"dessinee"
        del self.drawn[self.current_idx]
        self.display_image()
        return True

    def draw(self, color):
        self.drawn[self.current_idx] = Image.new("RGBA", (10, 20), color)
        self._refresh_compare()

    def _reset(self):
        self.value = 90

    def _reset_other(self):
        self.other_resets = getattr(self, "other_resets", 0) + 1

    def _sync_choices(self):
        self.synced = getattr(self, "synced", []) + [self._compare_keeps_setting("effects")]

    def display_image(self, keep_crop_rect=True):
        entry = self._compare_entry()
        if self._compare_tool is not None:
            self._canvas.after = self._compare_page_pixmap(
                entry, "image " + entry["orig_name"], (10, 20))

    def _settle_new_page(self):
        pass

    _show_zoom_level = _settle_new_page

    def set_value(self, value):
        self.value = value
        self._compare_setting_changed()

    def show_page(self, idx):
        self.current_idx = idx
        self.display_image()


def page(name, data):
    return {"orig_name": name, "extension": name[-4:], "bytes": data, "img": "image décodée",
            "qt_pixmap_large": "pixmap"}


@pytest.fixture
def viewer():
    Worker.created = []
    v = Viewer([page("1.jpg", b"premiere"), page("2.jpg", b"seconde page"), page("3.png", b"png")])
    v._sync_compare("compression")
    return v


def asked():
    return Worker.created[-1].asked if Worker.created else []


def test_opening_the_tool_splits_the_view_without_trying_anything(viewer):
    assert viewer._canvas.comparing and asked() == []
    assert viewer._canvas.after == viewer._canvas._before_pixmap == "image 1.jpg"
    assert not viewer._compare_has_work()
    before, after = viewer._compare_captions()
    assert "8 o" in before and "10 × 20" in before and "8 o" in after


def test_a_setting_is_tried_on_a_copy_of_the_page(viewer):
    viewer.set_value(50)
    [(number, entry, settings)] = asked()
    original = viewer._compare_entry()
    assert entry is not original and entry["bytes"] == b"premiere"
    assert settings == {"compression_quality": 50}
    # Un QPixmap ne doit jamais être détruit dans le thread du calcul
    assert "qt_pixmap_large" not in entry and "img" not in entry
    assert original["bytes"] == b"premiere" and viewer._compare_has_work()
    assert "…" in viewer._compare_captions()[1]
    viewer._on_compare_ready(number, "essai", 5, (10, 20))
    assert viewer._canvas.after == "essai"
    assert "5 o" in viewer._compare_captions()[1] and "-3" in viewer._compare_captions()[1]


def test_the_picture_follows_the_slider_and_older_answers_are_ignored(viewer):
    for value in (80, 70, 60):
        viewer.set_value(value)
    viewer._on_compare_ready(2, "essai 2", 5, (10, 20))
    assert viewer._canvas.after == "essai 2" and "…" in viewer._compare_captions()[1]
    viewer._on_compare_ready(3, "essai 3", 4, (10, 20))
    viewer._on_compare_ready(1, "essai 1", 6, (10, 20))
    assert viewer._canvas.after == "essai 3" and "…" not in viewer._compare_captions()[1]


def test_a_long_calculation_is_announced_until_its_last_answer(viewer):
    viewer.set_value(80)
    assert viewer._compare_wait_timer.active and not viewer._compare_waiting
    viewer._on_compare_wait()
    assert "compressing" in viewer._compare_captions()[1]
    viewer.set_value(70)
    viewer._on_compare_ready(1, "essai 1", 5, (10, 20))
    assert viewer._compare_waiting      # la dernière demande attend encore
    viewer._on_compare_ready(2, "essai 2", 5, (10, 20))
    assert not viewer._compare_waiting and not viewer._compare_wait_timer.active
    viewer.set_value(60)
    viewer._on_compare_wait()
    viewer._on_compare_failed(3, ValueError("raison"))
    assert not viewer._compare_waiting


def test_the_announcement_stops_with_the_calculation(viewer):
    for give_up in (viewer._cancel_compare, lambda: viewer._sync_compare(None)):
        viewer.set_value(50)
        viewer._on_compare_wait()
        give_up()
        assert not viewer._compare_waiting and not viewer._compare_wait_timer.active


def test_apply_changes_the_page_once_and_leaves_the_tool(viewer):
    viewer.set_value(50)
    viewer.validate_compare()
    assert viewer.applied == [50] and len(asked()) == 1
    assert viewer._compare_tool is None and not viewer._canvas.comparing
    assert Worker.created[0].stopped and not viewer._compare_has_work()
    viewer._on_compare_ready(1, "essai tardif", 5, (10, 20))
    assert viewer._compare_after is None


def test_apply_without_a_setting_does_nothing(viewer):
    viewer.validate_compare()
    viewer.set_value(100)
    viewer.validate_compare()
    assert viewer.applied == [] and viewer._compare_tool == "compression"


def test_a_failed_apply_keeps_the_setting(viewer):
    viewer.apply_works = False
    viewer.set_value(50)
    viewer.validate_compare()
    assert viewer._compare_tool == "compression" and viewer._compare_has_work()


def test_cancel_returns_to_the_start(viewer):
    viewer.set_value(50)
    viewer._on_compare_ready(1, "essai", 5, (10, 20))
    viewer._cancel_compare()
    assert viewer.value == 90 and not viewer._compare_has_work()
    assert viewer._canvas.after == "image 1.jpg"


def test_the_setting_is_tried_on_the_next_page(viewer):
    viewer.set_value(50)
    viewer.show_page(1)
    assert viewer._compare_keeps_setting("compression")
    assert [entry["bytes"] for _n, entry, _s in asked()] == [b"premiere", b"seconde page"]
    viewer._on_compare_ready(1, "essai de la page quittée", 5, (10, 20))
    assert viewer._canvas.after == "image 2.jpg"
    viewer._on_compare_ready(2, "essai", 5, (10, 20))
    assert viewer._canvas.after == "essai"


def test_a_page_changed_elsewhere_is_tried_again(viewer):
    viewer.set_value(50)
    viewer._compare_entry()["bytes"] = b"tournee"
    viewer.display_image()
    assert [entry["bytes"] for _n, entry, _s in asked()] == [b"premiere", b"tournee"]


def test_a_refused_page_says_why_then_the_comparison_resumes(viewer):
    viewer.set_value(50)
    viewer.show_page(2)
    assert viewer._compare_message()() == "refus"
    assert not viewer._compare_has_work() and len(asked()) == 1
    viewer.show_page(1)
    assert viewer._compare_message() is None and len(asked()) == 2


def test_a_failed_trial_is_shown(viewer):
    viewer.set_value(50)
    viewer._on_compare_failed(1, ValueError("raison"))
    assert "raison" in viewer._compare_message()()
    viewer.set_value(60)
    viewer._on_compare_ready(2, "essai", 5, (10, 20))
    assert viewer._compare_message() is None


def test_leaving_the_tool_gives_up_the_setting(viewer):
    viewer.set_value(50)
    viewer._sync_compare(None)
    assert viewer.value == 90 and viewer.applied == []
    viewer.set_value(50)
    assert not viewer._compare_has_work()    # aucun outil ouvert
    viewer._sync_compare("compression")
    assert viewer.value == 90 and not viewer._compare_has_work()


def test_another_tool_starts_from_its_own_setting(viewer):
    viewer.set_value(50)
    viewer._sync_compare("saturation")
    assert viewer.value == 90 and viewer.other_resets == 1
    assert viewer._canvas.comparing and not viewer._compare_has_work()
    viewer._on_compare_ready(1, "essai de l'outil quitté", 5, (10, 20))
    assert viewer._canvas.after == "image 1.jpg"


def test_a_page_change_resets_every_tool_but_the_pending_one(viewer):
    viewer.set_value(50)
    viewer._reset_compare_tools()
    assert viewer.value == 50 and viewer.other_resets == 1
    viewer._cancel_compare()
    viewer.value = 70
    viewer._reset_compare_tools()
    assert viewer.value == 90


def test_a_tool_with_choices_follows_every_page(viewer):
    viewer._sync_compare("effects")
    viewer.set_value(50)
    viewer.synced = []
    viewer._reset_compare_tools()    # choix en attente : il dit de le garder
    viewer._cancel_compare()
    viewer._reset_compare_tools()
    assert viewer.synced == [True, False, False]


@pytest.fixture
def drawing(viewer, monkeypatch):
    """Visionneuse avec un outil qui dessine lui-même son résultat."""
    monkeypatch.setitem(sys.modules, "modules.qt.image_viewer_qt", types.SimpleNamespace(
        pil_to_page_qimage=lambda image: f"dessin {image.getpixel((0, 0))[0]}"))
    viewer._sync_compare("transparency")
    return viewer


def test_a_drawn_result_is_shown_before_its_weight_is_known(drawing):
    assert not drawing._compare_has_work() and asked() == []
    drawing.draw((1, 0, 0, 255))
    assert drawing._canvas.after == "dessin 1" and drawing._compare_has_work()
    assert "…" in drawing._compare_captions()[1]
    drawing._on_compare_ready(1, "encodée", 5, (10, 20))
    assert drawing._canvas.after == "encodée" and "5 o" in drawing._compare_captions()[1]
    assert drawing._compare_entry()["bytes"] == b"premiere"


def test_a_late_answer_never_hides_the_last_drawn_result(drawing):
    drawing.draw((1, 0, 0, 255))
    drawing.draw((2, 0, 0, 255))
    drawing._on_compare_ready(1, "encodée 1", 5, (10, 20))
    assert drawing._canvas.after == "dessin 2" and "…" in drawing._compare_captions()[1]
    drawing._on_compare_failed(1, ValueError("raison"))
    assert drawing._compare_message() is None
    drawing._on_compare_ready(2, "encodée 2", 4, (10, 20))
    assert drawing._canvas.after == "encodée 2"


def test_a_drawn_result_stays_on_its_page_and_survives_the_tool(drawing):
    drawing.draw((1, 0, 0, 255))
    drawing._reset_compare_tools()
    drawing.show_page(1)
    assert drawing._canvas.after == "image 2.jpg" and not drawing._compare_has_work()
    drawing.show_page(0)
    assert drawing._canvas.after == "dessin 1" and drawing._compare_has_work()
    drawing._sync_compare("compression")
    assert not drawing._compare_has_work()
    drawing._sync_compare("transparency")
    assert drawing._canvas.after == "dessin 1" and drawing._compare_has_work()


def test_applying_a_drawn_result_leaves_the_tool(drawing):
    drawing.draw((1, 0, 0, 255))
    drawing.validate_compare()
    assert drawing._compare_entry()["bytes"] == b"dessinee" and len(asked()) == 1
    assert drawing._compare_tool is None and not drawing._canvas.comparing


@pytest.mark.parametrize("ext, choice, extra, key", [
    (".jpg", "32", {}, "texte JPG"),
    (".JPG", "32", {}, "texte JPG"),
    (".jpg", "8", {}, None),
    (".jpg", None, {}, None),
    (".png", "32", {}, None),
    (".webp", "32", {"is_animated_image": True}, "viewer.toolbar_disabled_animated_gif"),
])
def test_a_choice_the_format_cannot_keep_is_refused(viewer, ext, choice, extra, key):
    entry = dict(page("1.jpg", b"x"), extension=ext, **extra)
    refusal = viewer._format_refusal(entry, choice, {".jpg": {"32"}}, "texte")
    assert (refusal and refusal()) == key


def test_restarting_forgets_the_pending_setting(viewer):
    viewer.set_value(50)
    viewer._on_compare_ready(1, "essai", 5, (10, 20))
    viewer._restart_compare()
    assert viewer._canvas.comparing and not viewer._compare_has_work()
    assert viewer._canvas.after == "image 1.jpg"


@pytest.mark.parametrize("extra, key", [
    ({}, None),
    ({"is_animated_image": True}, "viewer.toolbar_disabled_animated_gif"),
    ({"is_multipage_tiff": True}, "viewer.toolbar_disabled_multipage_tiff"),
])
def test_an_image_with_several_frames_is_refused(viewer, extra, key):
    refusal = viewer._single_image_refusal(dict(page("1.webp", b"x"), extension=".webp", **extra))
    assert (refusal and refusal()) == key


@pytest.mark.parametrize("settings", [
    {"compression_quality": 40},
    {"sharpness": 30},
    {"unsharp_radius": 2.0, "unsharp_percent": 120, "unsharp_threshold": 3},
    {"brightness": 20, "contrast": -15},
    {"saturation": 40},
    {"remove_colors_intensity": 60},
    {"threshold": 128, "black_point": 40, "gamma": 1.3, "white_point": 200},
    {"color_depth": "8"},
    {"effect": "sepia"},
    {"image_mode": "L"},
], ids=lambda settings: next(iter(settings)))
@pytest.mark.parametrize("ext, fmt", [(".jpg", "JPEG"), (".webp", "WEBP")])
def test_the_trial_is_exactly_the_applied_page(ext, fmt, settings):
    image = Image.merge("RGB", [Image.effect_noise((120, 90), sigma) for sigma in (60, 40, 20)])
    data = io.BytesIO()
    image.save(data, fmt, quality=95)
    entry = create_entry("p1" + ext, data.getvalue(), IMAGE_EXTS)
    trial = dict(entry)
    adjust_entry(trial, settings)
    assert entry["bytes"] == data.getvalue()
    state = AppState()
    state.images_data = [entry]
    apply_image_adjustments([entry], settings, callbacks={"state": state}, raise_errors=True)
    assert trial["bytes"] == entry["bytes"] != data.getvalue()
    if "compression_quality" in settings:
        assert len(entry["bytes"]) < len(data.getvalue())


# ── Netteté : deux modes, un seul outil ──────────────────────────────────────

class SharpnessViewer(ast_loader.load_methods(
        "sharpness_tool_qt.py", "SharpnessViewerMixin",
        {"_sharpness_settings", "_apply_sharpness"})):
    def __init__(self, mode, value=0, percent=0):
        self._toolbar = types.SimpleNamespace(
            _sharpness_mode=lambda: mode,
            _sharpness_panel=types.SimpleNamespace(value=value),
            _unsharp_panel=types.SimpleNamespace(radius=2.0, percent=percent, threshold=3))

    def perform_sharpness(self):
        return "netteté"

    def perform_unsharp(self):
        return "netteté adaptative"


def test_sharpness_uses_the_panel_of_its_mode():
    simple = SharpnessViewer(0, value=25, percent=90)
    assert simple._sharpness_settings() == {"sharpness": 25}
    assert simple._apply_sharpness() == "netteté"
    unsharp = SharpnessViewer(1, value=25, percent=90)
    assert unsharp._sharpness_settings() == {
        "unsharp_radius": 2.0, "unsharp_percent": 90, "unsharp_threshold": 3}
    assert unsharp._apply_sharpness() == "netteté adaptative"


def test_neutral_sharpness_changes_nothing():
    assert SharpnessViewer(0, percent=90)._sharpness_settings() is None
    assert SharpnessViewer(1, value=25)._sharpness_settings() is None


# ── Pipettes des niveaux : seulement sur la page « Après » ───────────────────

class Point:
    def __init__(self, x, y):
        self._x, self._y = x, y

    def x(self):
        return self._x

    def y(self):
        return self._y

    def toPoint(self):
        return self


class SplitCanvas(ast_loader.load_methods(
        "viewer_compare_qt.py", "CompareCanvasMixin", {"on_after_page"})):
    """Cadre « Après » de x = 500 à 900 et de y = 100 à 500 ; la page, large de
    600, en dépasse de chaque côté."""
    display_offset_x, display_offset_y = 400, 200
    display_width, display_height = 600, 200

    def page_area(self):
        return 500, 100, 400, 400

    def setCursor(self, cursor):
        self.cursor = cursor


class LevelsCanvas(SplitCanvas, ast_loader.load_methods(
        "levels_tool_qt.py", "LevelsCanvasMixin",
        {"levels_update_cursor", "levels_pipette_click"})):

    def __init__(self, armed="black", refusal=None):
        data = io.BytesIO()
        Image.new("L", (60, 20), 37).save(data, "PNG")
        state = types.SimpleNamespace(images_data=[{"bytes": data.getvalue()}])
        self.points, self.trials, self.cursor = {}, 0, None
        panel = types.SimpleNamespace(
            active_pipette=armed,
            set_black_point=lambda value: self.points.update(black=value),
            set_white_point=lambda value: self.points.update(white=value),
            pipette_cursor=lambda usable: "pipette" if usable else "grisée")
        self._viewer = types.SimpleNamespace(
            current_idx=0, callbacks={"state": state},
            _toolbar=types.SimpleNamespace(_levels_panel=panel),
            _compare_refusal=lambda: refusal, _compare_setting_changed=self._tried)

    def _tried(self):
        self.trials += 1

    def click(self, x, y):
        self.levels_pipette_click(types.SimpleNamespace(position=lambda: Point(x, y)))


class TransparencyCanvas(SplitCanvas, ast_loader.load_methods(
        "transparency_tool_qt.py", "TransparencyCanvasMixin",
        {"transparency_update_cursor", "transparency_pipette_click"})):
    def __init__(self, refusal=None):
        self.clicks, self.cursor = [], None
        panel = types.SimpleNamespace(
            pipette_cursor=lambda usable: "pipette" if usable else "grisée")
        self._viewer = types.SimpleNamespace(
            _toolbar=types.SimpleNamespace(_transparency_panel=panel),
            _compare_refusal=lambda: refusal, _transp_work_img_size=lambda: (60, 20),
            apply_transparency_click=lambda x, y: self.clicks.append((x, y)))

    def click(self, x, y):
        self.transparency_update_cursor(Point(x, y))
        self.transparency_pipette_click(types.SimpleNamespace(position=lambda: Point(x, y)))


def test_the_transparency_pipette_works_on_the_after_side_only():
    canvas = TransparencyCanvas()
    canvas.click(600, 300)
    assert canvas.cursor == "pipette" and canvas.clicks == [(20, 10)]
    for x, y in ((100, 300), (450, 300), (950, 300), (600, 150), (600, 450)):
        canvas.click(x, y)
        assert canvas.cursor == "grisée"
    refused = TransparencyCanvas(refusal=lambda: "refus")
    refused.click(600, 300)
    assert refused.cursor == "grisée" and len(canvas.clicks) == 1 and refused.clicks == []


@pytest.mark.parametrize("armed", ["black", "white"])
def test_a_pipette_reads_the_page_on_the_after_side(armed):
    canvas = LevelsCanvas(armed)
    canvas.levels_update_cursor(Point(600, 300))
    canvas.click(600, 300)
    assert canvas.cursor == "pipette"
    assert canvas.points == {armed: 37} and canvas.trials == 1


@pytest.mark.parametrize("x, y", [
    (100, 300),    # « Avant »
    (450, 300),    # page cachée par le bord du cadre
    (950, 300),
    (600, 150),    # cadre « Après », hors de la page
    (600, 450),
])
def test_a_pipette_does_nothing_elsewhere(x, y):
    canvas = LevelsCanvas()
    canvas.levels_update_cursor(Point(x, y))
    canvas.click(x, y)
    assert canvas.cursor == "grisée" and canvas.points == {} and canvas.trials == 0


def test_a_pipette_does_nothing_on_a_refused_page():
    canvas = LevelsCanvas(refusal=lambda: "refus")
    canvas.levels_update_cursor(Point(600, 300))
    canvas.click(600, 300)
    assert canvas.cursor == "grisée" and canvas.points == {}


def test_a_click_without_a_pipette_does_nothing():
    canvas = LevelsCanvas(armed=None)
    canvas.click(600, 300)
    assert canvas.points == {} and canvas.trials == 0
