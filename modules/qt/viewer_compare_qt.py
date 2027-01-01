"""
modules/qt/viewer_compare_qt.py — Comparaison avant / après de la visionneuse :
sélectionner un outil de COMPARE_TOOLS coupe la zone d'affichage en deux, la
page à gauche (« Avant ») et la même page avec le réglage en cours à droite
(« Après »).

La page n'est modifiée qu'au clic sur « Appliquer » (validate_compare). « Après »
est toujours calculé depuis la page elle-même, jamais depuis un essai
précédent, et par la fonction qui l'appliquera (image_processing_qt.adjust_entry) :
l'image et le poids montrés sont ceux du résultat.

Un seul canvas affiche les deux côtés : la barre d'outils et les panneaux, ses
enfants, gardent toute la largeur. Le côté « Après » porte la géométrie du
canvas (display_offset_x, _current_pixmap…), donc les gestes et les pipettes
des outils y tombent juste ; le côté « Avant » est la même image décalée
d'une moitié (CompareCanvasMixin.before_shift).

Chaque côté est un cadre, avec son nom au-dessus, et le poids et les dimensions
au-dessous ; les gestes de zoom, de changement de page et de déplacement sont
rappelés tout en bas. Les cadres commencent sous la barre, les réglages de l'outil et les
boutons, qui restent affichés pendant la comparaison et ne cachent donc rien.
"""

import queue
import threading
from collections import namedtuple

from PySide6.QtCore import QRect, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPixmap

from modules.qt.choice_panel_qt import ORIGINAL_BYTES
from modules.qt.error_log import log_if_unexpected
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.gesture_hint_qt import gestures_height, paint_gestures
from modules.qt.image_ops import has_several_frames
from modules.qt.localization import _
from modules.qt.page_preview import size_change_text
from modules.qt.state import get_current_theme
from modules.qt.temp_files import exception_text
from modules.qt.utils import format_file_size, park_qthread

# Noms de méthodes d'ImageViewer, fournies par le mixin de l'outil :
#   settings : () -> réglages pour adjust_entry, None s'ils ne changent rien
#   refusal  : (entry) -> None, ou la fonction () -> str qui dit pourquoi
#              l'outil ne peut rien sur cette page
#   apply    : applique le réglage du panneau à la page, vrai si c'est fait
#   reset    : remet le panneau sur la valeur de départ de la page
# panel : attribut de la barre d'outils qui porte le panneau de réglage
# follows_page : le panneau montre aussi l'état de la page (choix possibles, état
#   actuel) ; reset est alors appelée à chaque page, et garde elle-même le choix
#   en attente (_compare_keeps_setting)
# own_work : l'outil garde lui-même, page par page, un travail qui survit au
#   changement de page et à la fermeture de l'outil. Il n'a pas de valeur de départ
#   (reset : None), et l'annule par _cancel_tool_work
CompareTool = namedtuple("CompareTool",
                         "settings refusal apply reset panel follows_page own_work",
                         defaults=(False, False))

COMPARE_TOOLS = {
    "compression": CompareTool("_compression_settings", "_compression_refusal",
                               "perform_compression", "_reset_compression_preview",
                               "_compression_panel"),
    "sharpness": CompareTool("_sharpness_settings", "_single_image_refusal",
                             "_apply_sharpness", "_reset_sharpness_preview",
                             "_current_sharpness_panel"),
    "brightness": CompareTool("_brightness_settings", "_single_image_refusal",
                              "perform_brightness", "_reset_brightness_preview",
                              "_brightness_panel"),
    "saturation": CompareTool("_saturation_settings", "_single_image_refusal",
                              "perform_saturation", "_reset_saturation_preview",
                              "_saturation_panel"),
    "remove_colors": CompareTool("_remove_colors_settings", "_single_image_refusal",
                                 "perform_remove_colors", "_reset_remove_colors_preview",
                                 "_remove_colors_panel"),
    "levels": CompareTool("_levels_settings", "_single_image_refusal",
                          "perform_levels", "_reset_levels_preview",
                          "_levels_panel"),
    "color_depth": CompareTool("_color_depth_settings", "_color_depth_refusal",
                               "_apply_color_depth", "_sync_color_depth_panel",
                               "_color_depth_panel", follows_page=True),
    "effects": CompareTool("_effect_settings", "_single_image_refusal",
                           "_apply_effect", "_sync_effects_panel",
                           "_effects_panel", follows_page=True),
    "image_mode": CompareTool("_image_mode_settings", "_image_mode_refusal",
                              "_apply_image_mode", "_sync_image_mode_panel",
                              "_image_mode_panel", follows_page=True),
    "transparency": CompareTool("_transparency_settings", "_transparency_refusal",
                                "perform_transparency", None,
                                "_transparency_panel", own_work=True),
}

# Réglage d'essai d'un outil qui dessine lui-même le résultat : l'image PIL à
# encoder au format de la page. Jamais modifiée ensuite par l'outil, qui en donne
# une autre : elle est lue par le worker et comparée à celle de la demande suivante
DRAWN_IMAGE = "drawn_image"

# Attente avant le message « calcul en cours » : sans elle, il clignoterait à
# chaque cran d'une réglette dont le calcul est rapide
_WAIT_MESSAGE_DELAY_MS = 250

# Résultat d'un essai : image, poids en octets, dimensions
_After = namedtuple("_After", "pixmap weight size")

# Objets d'affichage de la page : jamais confiés au worker, un QPixmap ne devant
# être détruit que sur le thread de l'interface
_DISPLAY_KEYS = ("img", "_thumbnail", "large_thumb_pil", "qt_pixmap_large", "qt_qimage_large")


class _CompareWorker(QThread):
    """Calcule « Après ». Un calcul terminé est toujours livré, même si le
    réglage a changé entre-temps : l'image suit ainsi la réglette pendant qu'on
    la fait glisser. Les demandes intermédiaires, elles, sont sautées."""

    ready  = Signal(int, object, int, object)   # demande, QImage, octets, (largeur, hauteur)
    failed = Signal(int, object)                # demande, exception

    def __init__(self):
        super().__init__()
        self._cancelled = threading.Event()
        self._requests = queue.Queue()

    def ask(self, number, entry, settings):
        """entry : copie de la page, propre à cette demande."""
        self._requests.put((number, entry, settings))

    def stop(self):
        self._cancelled.set()

    def run(self):
        from modules.qt.entries import open_page_image, save_image_to_bytes
        from modules.qt.image_processing_qt import adjust_entry
        from modules.qt.image_viewer_qt import pil_to_page_qimage
        while not self._cancelled.is_set():
            try:
                request = self._requests.get(timeout=0.2)
            except queue.Empty:
                continue
            if not self._requests.empty():
                continue
            number, entry, settings = request
            try:
                if ORIGINAL_BYTES in settings:
                    entry["bytes"] = settings[ORIGINAL_BYTES]
                elif DRAWN_IMAGE in settings:
                    entry["img"] = settings[DRAWN_IMAGE].copy()
                    entry["bytes"] = save_image_to_bytes(entry)
                else:
                    adjust_entry(entry, settings)
                img = open_page_image(entry["bytes"])
                self.ready.emit(number, pil_to_page_qimage(img), len(entry["bytes"]), img.size)
            except Exception as e:
                log_if_unexpected(e)
                self.failed.emit(number, e)


# ─────────────────────────────────────────────────────────────────────────────
# Mixin canvas — zone coupée en deux (hérité par _ViewerCanvas)
# ─────────────────────────────────────────────────────────────────────────────

class CompareCanvasMixin:

    _FRAME_MARGIN = 10    # entre un cadre et le bord de sa moitié
    _FRAME_BORDER = 2

    def _init_compare_state(self):
        self._comparing = False
        self._before_pixmap: QPixmap | None = None
        self._reduced_before: QPixmap | None = None

    def set_comparing(self, comparing: bool):
        self._comparing = comparing
        self._before_pixmap = self._reduced_before = None
        self.update()

    def set_before_pixmap(self, pixmap: QPixmap):
        self._before_pixmap = pixmap
        self._reduced_before = None

    def set_after_pixmap(self, pixmap: QPixmap):
        """Nouvelle image à droite, à la même place."""
        self._current_pixmap = pixmap
        self._reduced_pixmap = None
        # Réduite tout de suite : avec l'attente habituelle, chaque essai
        # s'afficherait d'abord moins net que « Avant »
        self.reduce_page()
        self.update()

    def page_area(self) -> tuple[int, int, int, int]:
        """(x, y, largeur, hauteur) de la zone où la page est placée : tout le
        canvas ou, en comparaison, l'intérieur du cadre « Après »."""
        if not self._comparing:
            return 0, 0, self.width(), self.height()
        inset = self._FRAME_MARGIN + self._FRAME_BORDER
        top = self._controls_bottom() + self._title_height() + self._FRAME_BORDER
        bottom = (self.height() - self._hint_height() - self._details_height()
                  - self._FRAME_BORDER)
        return (self.before_shift() + inset, top,
                max(1, self.width() // 2 - 2 * inset), max(1, bottom - top))

    def on_after_page(self, pos) -> bool:
        """Vrai si `pos` est sur la page du côté « Après », la partie de la
        page qui dépasse du cadre exclue, et que l'outil peut la traiter :
        seul endroit où une pipette agit."""
        x, y, width, height = self.page_area()
        left, top = self.display_offset_x, self.display_offset_y
        return (max(x, left) <= pos.x() < min(x + width, left + self.display_width)
                and max(y, top) <= pos.y() < min(y + height, top + self.display_height)
                and self._viewer._compare_refusal() is None)

    def before_shift(self) -> int:
        """Distance entre un point d'« Après » et le même sur « Avant », qui est
        à sa gauche ; 0 hors comparaison."""
        return self.width() - self.width() // 2 if self._comparing else 0

    def _controls_bottom(self) -> int:
        """Bas des boutons « Appliquer » / « Annuler », placés sous la barre et
        le panneau de l'outil. Calculé d'après leurs tailles : la page est
        placée avant qu'ils ne soient tous affichés."""
        toolbar = self._viewer._toolbar
        panel = getattr(toolbar, COMPARE_TOOLS[self._viewer._compare_tool].panel)
        self._ensure_validate_btn()
        heights = (w.sizeHint().height() for w in (toolbar, panel, self._validate_btn))
        return 8 + sum(height + 6 for height in heights)

    @staticmethod
    def _title_font():
        return _get_current_font(18, bold=True)

    @staticmethod
    def _details_font():
        return _get_current_font(12, bold=True)

    def _title_height(self) -> int:
        return QFontMetrics(self._title_font()).height() + 4

    def _details_height(self) -> int:
        return QFontMetrics(self._details_font()).height() + 8

    def _hint_height(self) -> int:
        return gestures_height(self.width() - 2 * self._FRAME_MARGIN)

    def _reduce_before(self, size):
        if self._before_pixmap is None:
            return
        if self._before_pixmap is self._current_pixmap:
            self._reduced_before = self._reduced_pixmap
        elif (self._reduced_before is None
                or (self._reduced_before.width(), self._reduced_before.height()) != size):
            self._reduced_before = self._before_pixmap.scaled(
                *size, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)

    def paint_before_side(self, painter: QPainter):
        """Fond des deux cadres et page du côté « Avant », puis limite le dessin
        qui suit au cadre « Après »."""
        area = QRect(*self.page_area())
        shift = self.before_shift()
        background = QColor(get_current_theme()["entry_bg"])
        painter.fillRect(area, background)
        painter.fillRect(area.translated(-shift, 0), background)
        painter.setClipRect(area.translated(-shift, 0))
        self._paint_page(painter, self._before_pixmap, self._reduced_before, -shift)
        painter.setClipRect(area)

    def paint_compare_captions(self, painter: QPainter):
        """Cadres, nom de chaque côté au-dessus, poids et dimensions au-dessous,
        et raison de l'absence d'« Après »."""
        painter.setClipping(False)
        theme = get_current_theme()
        text_color, border_color = QColor(theme["text"]), QColor(theme["separator"])
        x, y, width, height = self.page_area()
        text_fn = self._viewer._compare_message()
        if text_fn is not None:
            painter.setPen(text_color)
            painter.setFont(_get_current_font(13, bold=True))
            painter.drawText(QRect(x + 20, y + 20, max(1, width - 40), max(1, height - 40)),
                             Qt.AlignCenter | Qt.TextWordWrap, text_fn())
        elif self._viewer._compare_waiting and not self._viewer._compare_is_drawn():
            self._paint_wait_message(painter, QRect(x, y, width, height))
        border, title_height = self._FRAME_BORDER, self._title_height()
        details_font = self._details_font()
        metrics = QFontMetrics(details_font)
        for left, key, details in zip((x - self.before_shift(), x), ("before", "after"),
                                      self._viewer._compare_captions()):
            outer = QRect(left, y, width, height).adjusted(-border, -border, border, border)
            for edge in (QRect(outer.x(), outer.y(), outer.width(), border),
                         QRect(outer.x(), y + height, outer.width(), border),
                         QRect(outer.x(), y, border, height),
                         QRect(left + width, y, border, height)):
                painter.fillRect(edge, border_color)
            painter.setPen(text_color)
            painter.setFont(self._title_font())
            painter.drawText(QRect(outer.x(), outer.y() - title_height, outer.width(), title_height),
                             Qt.AlignCenter, _(f"viewer.compare_{key}"))
            painter.setFont(details_font)
            painter.drawText(QRect(outer.x(), y + height + border, outer.width(),
                                   self._details_height()), Qt.AlignCenter,
                             metrics.elidedText(details, Qt.ElideRight, outer.width()))
        paint_gestures(painter, self._FRAME_MARGIN, self.height() - self._hint_height(),
                       self.width() - 2 * self._FRAME_MARGIN)

    def _paint_wait_message(self, painter: QPainter, area: QRect):
        """Cartouche au milieu d'« Après », par-dessus l'image précédente."""
        theme = get_current_theme()
        text, font = self._viewer._compare_wait_text(), _get_current_font(15, bold=True)
        flags = Qt.AlignCenter | Qt.TextWordWrap
        room = area.adjusted(20, 20, -20, -20)
        box = QFontMetrics(font).boundingRect(room, flags, text).adjusted(-18, -12, 18, 12)
        box = box.intersected(area)
        painter.fillRect(box, QColor(theme["separator"]))
        painter.fillRect(box.adjusted(2, 2, -2, -2), QColor(theme["bg"]))
        painter.setPen(QColor(theme["text"]))
        painter.setFont(font)
        painter.drawText(box, flags, text)


# ─────────────────────────────────────────────────────────────────────────────
# Mixin viewer — réglage en cours, calcul, Appliquer / Annuler
# ─────────────────────────────────────────────────────────────────────────────

class CompareViewerMixin:

    def _init_compare_viewer_state(self):
        self._compare_tool = None       # outil comparé, None hors comparaison
        self._compare_touched = False   # réglage modifié depuis le départ
        self._compare_worker = None
        self._compare_source = None     # octets de la page comparée
        self._compare_before = (0, (0, 0))   # octets, dimensions
        self._compare_asked = None      # réglages de la dernière demande
        self._compare_number = 0        # dernière demande
        self._compare_shown = 0         # dernière réponse utilisée ou périmée
        self._compare_after = None      # _After
        self._compare_error = None
        self._compare_waiting = False   # calcul assez long pour être annoncé
        self._compare_wait_timer = QTimer(self)
        self._compare_wait_timer.setSingleShot(True)
        self._compare_wait_timer.setInterval(_WAIT_MESSAGE_DELAY_MS)
        self._compare_wait_timer.timeout.connect(self._on_compare_wait)

    def _sync_compare(self, tool_id):
        """Outil sélectionné ou quitté : entre en comparaison ou en sort."""
        tool = tool_id if tool_id in COMPARE_TOOLS else None
        if tool == self._compare_tool:
            return
        left, self._compare_tool = self._compare_tool, tool
        self._compare_touched = False
        # Réglage non appliqué abandonné avec l'outil quitté ; l'outil ouvert
        # part de son réglage de départ, « Après » étant alors « Avant »
        for name in (left, tool):
            if name is not None and not COMPARE_TOOLS[name].own_work:
                getattr(self, COMPARE_TOOLS[name].reset)()
        self._restart_compare()
        if tool is None:
            self._stop_compare_worker()

    def _restart_compare(self):
        """Comparaison reprise à zéro, sans réglage en attente : outil changé,
        ou autre panneau de réglage, dont la hauteur déplace les cadres."""
        self._compare_touched = False
        self._forget_compare_result()
        self._compare_source = None
        self._canvas.set_comparing(self._compare_tool is not None)
        if not self._manual_zoom:
            self._zoom_initialized = False
        self.display_image(keep_crop_rect=True)
        self._settle_new_page()
        self._show_zoom_level()

    def _stop_compare_worker(self):
        worker, self._compare_worker = self._compare_worker, None
        self._compare_shown = self._compare_number
        self._follow_compare_wait()
        if worker is None:
            return
        worker.stop()
        worker.ready.disconnect(self._on_compare_ready)
        worker.failed.disconnect(self._on_compare_failed)
        park_qthread(worker)

    def _forget_compare_result(self):
        """Les calculs en cours ne seront pas affichés."""
        self._compare_shown = self._compare_number
        self._compare_asked = None
        self._compare_after = None
        self._compare_error = None
        self._follow_compare_wait()

    # ── Réglage ───────────────────────────────────────────────────────────────

    def _compare_entry(self):
        entries = self._doc_state.images_data
        idx = self.current_idx
        return entries[idx] if 0 <= idx < len(entries) else None

    def _compare_keeps_setting(self, tool) -> bool:
        """Réglage modifié et pas encore appliqué : il s'essaie sur la page où
        l'on arrive au lieu de revenir à sa valeur de départ."""
        return self._compare_touched and self._compare_tool == tool

    def _reset_compare_tools(self):
        """Page affichée, changée ou revenue en arrière (Annuler / Refaire) :
        chaque outil à comparaison reprend son réglage de départ, sauf celui
        dont un réglage attend « Appliquer » et ceux qui gardent leur propre
        travail page par page (own_work)."""
        for name, tool in COMPARE_TOOLS.items():
            if tool.own_work:
                continue
            if tool.follows_page or not self._compare_keeps_setting(name):
                getattr(self, tool.reset)()

    def _single_image_refusal(self, entry):
        """Refus commun (CompareTool.refusal) : l'outil n'écrit qu'une image, et
        perdrait les autres d'une animation ou d'un TIFF de plusieurs pages."""
        if not has_several_frames(entry):
            return None
        key = ("viewer.toolbar_disabled_multipage_tiff" if entry.get("is_multipage_tiff")
               else "viewer.toolbar_disabled_animated_gif")
        return lambda: _(key)

    def _format_refusal(self, entry, choice, blocked_by_ext: dict, key: str):
        """Refus d'un outil à choix : page de plusieurs images, ou format qui ne
        peut pas garder le choix en cours (blocked_by_ext), dit par le texte key."""
        refusal = self._single_image_refusal(entry)
        ext = entry.get("extension", "")
        if refusal is None and choice in blocked_by_ext.get(ext.lower(), ()):
            return lambda: _(key, format=ext.lstrip(".").upper())
        return refusal

    def _compare_refusal(self):
        entry = self._compare_entry()
        if self._compare_tool is None or entry is None:
            return None
        return getattr(self, COMPARE_TOOLS[self._compare_tool].refusal)(entry)

    def _compare_settings(self):
        """Réglages à essayer sur la page affichée, None s'il n'y en a pas."""
        if self._compare_tool is None:
            return None
        tool = COMPARE_TOOLS[self._compare_tool]
        if not (self._compare_touched or tool.own_work) or self._compare_refusal():
            return None
        return getattr(self, tool.settings)()

    def _compare_has_work(self) -> bool:
        """Un réglage attend « Appliquer » sur la page affichée."""
        return self._compare_settings() is not None

    def _compare_setting_changed(self):
        """Appelée par le panneau de l'outil à chaque changement de réglage."""
        if self._compare_tool is None:
            return
        self._compare_touched = True
        self._refresh_compare()

    def _refresh_compare(self):
        entry = self._compare_entry()
        if entry is None or self._canvas._before_pixmap is None:
            return
        self._ask_compare(entry)
        self._show_compare_after()
        self._canvas._update_validate_btn_state()
        self._canvas._update_cancel_btn_state()

    # ── Calcul ────────────────────────────────────────────────────────────────

    def _ask_compare(self, entry):
        settings = self._compare_settings()
        if settings == self._compare_asked:
            return
        if settings is None:
            self._forget_compare_result()
            return
        self._compare_asked = settings
        if self._compare_worker is None:
            self._compare_worker = _CompareWorker()
            self._compare_worker.ready.connect(self._on_compare_ready)
            self._compare_worker.failed.connect(self._on_compare_failed)
            self._compare_worker.start()
        self._compare_number += 1
        page = {k: v for k, v in entry.items() if k not in _DISPLAY_KEYS}
        self._compare_worker.ask(self._compare_number, page, settings)
        if DRAWN_IMAGE in settings:
            # Résultat déjà dessiné : montré sans attendre l'encodage, qui
            # donnera son poids
            from modules.qt.image_viewer_qt import pil_to_page_qimage
            drawn = settings[DRAWN_IMAGE]
            self._compare_error = None
            self._compare_after = _After(
                QPixmap.fromImage(pil_to_page_qimage(drawn)), 0, drawn.size)
        self._follow_compare_wait()

    # ── Attente ───────────────────────────────────────────────────────────────

    def _follow_compare_wait(self, answered=False):
        """Après une demande, une réponse (answered) ou un abandon : lance ou
        arrête l'annonce du calcul. Une fois affichée, elle reste jusqu'à la
        réponse à la dernière demande, sans clignoter entre deux."""
        if self._compare_shown == self._compare_number:
            self._compare_wait_timer.stop()
            self._compare_waiting = False
        elif not self._compare_waiting and (answered or not self._compare_wait_timer.isActive()):
            self._compare_wait_timer.start()

    def _on_compare_wait(self):
        self._compare_waiting = True
        self._canvas.update()

    def _compare_wait_text(self) -> str:
        return _("dialogs.page_preview.compressing" if self._compare_tool == "compression"
                 else "dialogs.page_preview.computing")

    def _compare_is_drawn(self) -> bool:
        """Résultat déjà montré par l'outil : seul son poids se calcule."""
        return DRAWN_IMAGE in (self._compare_asked or ())

    def _compare_answer_is_late(self, number) -> bool:
        """Réponse à ne pas afficher : plus ancienne que celle affichée, ou qui
        ferait disparaître un instant le dernier geste déjà dessiné."""
        return (number <= self._compare_shown
                or (number != self._compare_number and self._compare_is_drawn()))

    def _on_compare_ready(self, number, qimage, weight, size):
        if self._compare_answer_is_late(number):
            return
        self._compare_shown = number
        self._compare_error = None
        self._compare_after = _After(QPixmap.fromImage(qimage), weight, size)
        self._follow_compare_wait(answered=True)
        self._show_compare_after()

    def _on_compare_failed(self, number, error):
        if self._compare_answer_is_late(number):
            return
        self._compare_shown = number
        self._compare_error = error
        self._compare_after = None
        self._follow_compare_wait(answered=True)
        self._show_compare_after()

    # ── Affichage ─────────────────────────────────────────────────────────────

    def _compare_page_pixmap(self, entry, pixmap: QPixmap, size) -> QPixmap:
        """Page affichée (_display_single_page) : elle va à gauche, et l'image
        rendue va à droite. Page changée, ou modifiée depuis la mosaïque :
        l'essai est refait sur elle."""
        data = entry.get("bytes")
        if data is not self._compare_source:
            self._forget_compare_result()
            self._compare_source = data
        self._compare_before = (len(data or b""), size)
        self._canvas.set_before_pixmap(pixmap)
        self._ask_compare(entry)
        self._canvas._update_validate_btn_state()
        self._canvas._update_cancel_btn_state()
        return self._compare_after.pixmap if self._compare_after else pixmap

    def _show_compare_after(self):
        after = self._compare_after
        self._canvas.set_after_pixmap(after.pixmap if after else self._canvas._before_pixmap)

    def _compare_message(self):
        """Fonction () -> str du texte affiché à la place d'« Après », ou None."""
        refusal = self._compare_refusal()
        if refusal is not None:
            return refusal
        error = self._compare_error
        if error is None:
            return None
        return lambda: _("dialogs.page_preview.failed", error=exception_text(error))

    def _compare_captions(self) -> tuple[str, str]:
        """Poids et dimensions des deux côtés, relus à chaque dessin (langue)."""
        weight, size = self._compare_before

        def details(weight, size, *parts):
            return "  ·  ".join((f"{size[0]} × {size[1]}", format_file_size(weight), *parts))

        before = details(weight, size)
        after = self._compare_after
        if self._compare_message() is not None:
            return before, ""
        if self._compare_shown != self._compare_number:
            return before, self._compare_wait_text() if self._compare_waiting else "…"
        if after is None:
            return before, before
        return before, details(after.weight, after.size, size_change_text(weight, after.weight))

    # ── Appliquer / Annuler ───────────────────────────────────────────────────

    def validate_compare(self):
        """Bouton « Appliquer » : écrit le réglage dans la page, puis quitte
        l'outil. Sans effet quand il n'y a rien à appliquer (bouton gris)."""
        if not self._compare_has_work():
            return
        # Réglage consommé : l'affichage de la page modifiée ne doit pas
        # l'essayer une seconde fois sur elle
        self._compare_touched = False
        if getattr(self, COMPARE_TOOLS[self._compare_tool].apply)():
            self._toolbar.set_active_tool(None)
        else:
            self._compare_touched = True
            self._refresh_compare()

    def _cancel_compare(self):
        """Bouton « Annuler » et Échap : réglages de départ de la page."""
        if self._compare_tool is None:
            return
        self._compare_touched = False
        getattr(self, COMPARE_TOOLS[self._compare_tool].reset)()
        self._refresh_compare()
