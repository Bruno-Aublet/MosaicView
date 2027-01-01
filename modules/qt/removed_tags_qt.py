"""
modules/qt/removed_tags_qt.py — Fenêtre « Tags supprimés » : les tags qu'un lot
vient de retirer, du plus fréquent au moins fréquent, et le nombre de BD d'où
chacun est parti. Ouverte par le résumé du lot (batch_page_tags_qt).

Aucun outil de la fenêtre « Tags à supprimer » (page_tags_qt), dont elle reprend
la liste et la visionneuse : elle montre, et permet seulement de remettre les tags
sélectionnés dans des BD (bouton et clic droit, fenêtre de tag_restore_qt). Les
images viennent des copies gardées par le lot (removed_tags.RemovedTags), pas des
tags enregistrés, qui ont pu être supprimés depuis.

Fonction publique :
  show_removed_tags(panel, removed_tags, window)
"""

import threading
from collections import deque

from PySide6.QtCore import QItemSelectionModel, QRect, QSize, Qt, QThread, Signal
from PySide6.QtGui import QFontMetrics, QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import QDialog, QHBoxLayout, QMenu, QPushButton, QVBoxLayout

from modules.qt.app_window_qt import AppWindowMixin
from modules.qt.entries import open_page_image
from modules.qt.error_log import log_if_unexpected
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.localization import _
from modules.qt.mosaic_canvas import _pil_to_qimage
from modules.qt.overlay_tooltip_qt import OverlayTooltip
from modules.qt.page_preview_qt import _release
from modules.qt.page_tags import examine_page
from modules.qt.page_tags_qt import (_button_style, _DIGEST_ROLE, _label, _TagList,
                                     _TagViewerOwner, _thumb_icon, _THUMB_SIZE)
from modules.qt.state import get_current_theme
from modules.qt.tag_restore_qt import _explain_button, RestoreTagWindow
from modules.qt.temp_files import exception_text
from modules.qt.utils import _themed_menu_stylesheet

_TEXT_WIDTH = 200       # au-delà, le texte d'une vignette passe à la ligne


class _RemovedTagsWorker(QThread):
    """Prépare les vignettes, puis lit les pages à agrandir, qui passent avant."""

    thumb      = Signal(str, object)    # empreinte de l'image, QImage
    opened     = Signal(object)         # QImage en taille réelle
    not_opened = Signal(str)            # raison

    def __init__(self, removed_tags, tags):
        super().__init__()
        self._removed_tags = removed_tags
        self._to_show = deque(tags)
        # Une nouvelle demande remplace celle qui attend (molette tournée vite)
        self._to_open = deque(maxlen=1)
        self._cancelled = threading.Event()
        self._wake = threading.Event()

    def open_page(self, content):
        self._to_open.append(content)
        self._wake.set()

    def stop(self):
        self._cancelled.set()
        self._wake.set()

    def run(self):
        while not self._cancelled.is_set():
            self._wake.clear()
            while (self._to_open or self._to_show) and not self._cancelled.is_set():
                if self._to_open:
                    self._open(self._to_open.popleft())
                else:
                    self._show(self._to_show.popleft())
            # Attente bornée : stop_running_qthreads ne pose que _cancelled
            self._wake.wait(0.2)

    def _show(self, tag):
        try:
            page = examine_page(self._removed_tags.read(tag.content), _THUMB_SIZE)
            self.thumb.emit(tag.image, _pil_to_qimage(page.thumb))
        except Exception as e:
            # La place reste vide, avec son compte ; l'agrandir dit la raison
            self._log(e)

    def _open(self, content):
        try:
            self.opened.emit(_pil_to_qimage(open_page_image(self._removed_tags.read(content))))
        except Exception as e:
            self._log(e)
            self.not_opened.emit(exception_text(e))

    def _log(self, error):
        # Fenêtre fermée pendant la lecture : les copies viennent d'être effacées
        if not self._cancelled.is_set():
            log_if_unexpected(error)


class _RemovedTagsWindow(_TagViewerOwner, AppWindowMixin, QDialog):

    _OPEN_ERROR_TITLE = "dialogs.removed_tags.window_title"

    def __init__(self, parent, removed_tags):
        super().__init__(parent)
        self._setup_window()
        self.setWindowFlags(Qt.Window)      # agrandissable
        self.set_window_title("dialogs.removed_tags.window_title")
        self.resize(820, 760)
        self._removed_tags = removed_tags
        self._restore_window = None
        release = removed_tags.hold()
        tags = removed_tags.tags()
        self._tags = {tag.image: tag for tag in tags}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        self._list = _TagList()
        self._list.itemDoubleClicked.connect(self._open_page)
        self._list.setContextMenuPolicy(Qt.CustomContextMenu)
        self._list.customContextMenuRequested.connect(self._show_tag_menu)
        layout.addWidget(self._list, 1)
        # Sa place est réservée d'avance : les vignettes qui arrivent une à une
        # ne déplacent pas les autres
        empty = QPixmap(*_THUMB_SIZE)
        empty.fill(Qt.transparent)
        for tag in tags:
            self._list.add(tag.image, empty.toImage())

        # Plusieurs tags : aucun n'est choisi d'avance, un Ctrl+clic l'emporterait
        # avec les autres sans que l'utilisateur l'ait voulu
        if len(tags) == 1:
            self._list.setCurrentRow(0)

        self._count = _label()
        layout.addWidget(self._count)
        row = QHBoxLayout()
        row.addStretch()
        self._restore_btn = QPushButton()
        self._restore_btn.clicked.connect(self._restore)
        row.addWidget(self._restore_btn)
        self._close_btn = QPushButton()
        self._close_btn.clicked.connect(self.close)
        row.addWidget(self._close_btn)
        row.addStretch()
        layout.addLayout(row)
        self._tip = OverlayTooltip(self)
        self._tip.track(self._restore_btn)
        self._list.itemSelectionChanged.connect(self._show_selection)
        # Valables où que soit le clavier dans la fenêtre
        for keys, action in (("Ctrl+A", self._list.selectAll),
                             ("Ctrl+I", self._list.invert_selection)):
            QShortcut(QKeySequence(keys), self).activated.connect(action)

        worker = self._worker = _RemovedTagsWorker(removed_tags, tags)
        worker.thumb.connect(self._on_thumb)
        worker.opened.connect(self._on_opened)
        worker.not_opened.connect(self._on_not_opened)

        def stop():
            _release(worker)
            release()

        self._stop = stop
        # Détruite avec sa fenêtre parente, sans passer par closeEvent
        self.destroyed.connect(lambda _obj=None: stop())
        self._connect_language()
        worker.start()

    def _on_thumb(self, image_digest, image):
        item = self._list.items_by_digest().get(image_digest)
        if item is not None:        # sinon remis partout entre-temps
            item.setIcon(_thumb_icon(image))

    def _open_page(self, item):
        digest = item.data(_DIGEST_ROLE)
        self._viewed = digest
        self._raise_viewer()
        self._worker.open_page(self._tags[digest].content)

    def _turn_page(self, step):
        """Tag précédent (-1) ou suivant (1), sans boucler."""
        items = self._list.items_by_digest()
        item = self._list.item(self._list.row(items[self._viewed]) + step)
        if item is not None:
            self._list.setCurrentItem(item)
            self._viewed = item.data(_DIGEST_ROLE)
            self._worker.open_page(self._tags[self._viewed].content)

    # ── réintégration ─────────────────────────────────────────────────────────

    def _selected_images(self):
        return frozenset(item.data(_DIGEST_ROLE) for item in self._list.selectedItems())

    def _restore_text(self, count):
        return _("dialogs.removed_tags.restore_button_many" if count > 1
                 else "dialogs.removed_tags.restore_button")

    def _show_selection(self):
        """Nombre de tags sélectionnés, et bouton « Réintégrer »."""
        count = len(self._list.selectedItems())
        self._count.setText(_("dialogs.removed_tags.selected_count", count=count))
        self._restore_btn.setText(self._restore_text(count))
        self._restore_btn.setEnabled(count > 0)
        _explain_button(self._tip, self._restore_btn,
                        "" if count or not self._tags else _("dialogs.removed_tags.select_tag"))

    def _show_tag_menu(self, pos):
        item = self._list.itemAt(pos)
        if item is None:
            return
        if not item.isSelected():
            self._list.setCurrentItem(item, QItemSelectionModel.ClearAndSelect)
        menu = QMenu(self._list)
        menu.setStyleSheet(_themed_menu_stylesheet(_get_current_font()))
        restore = menu.addAction(self._restore_text(len(self._list.selectedItems())))
        chosen = menu.exec(self._list.viewport().mapToGlobal(pos))
        menu.deleteLater()
        if chosen is restore:
            self._restore()

    def _restore(self):
        """Une seule fenêtre de choix à la fois : celle d'autres tags se ferme,
        sauf si elle travaille."""
        images = self._selected_images()
        if not images:      # tags remis partout pendant que le menu était ouvert
            return
        window = self._restore_window
        if window is not None and (window.is_running() or window.images == images):
            window.raise_()
            window.activateWindow()
            return
        if window is not None:
            window.close()
        window = self._restore_window = RestoreTagWindow(self, self._removed_tags, images)
        window.restored.connect(self._on_restored)
        window.finished.connect(lambda _result, w=window: self._on_restore_closed(w))
        window.show_nonmodal()

    def _on_restore_closed(self, window):
        if self._restore_window is window:
            self._restore_window = None

    def _on_restored(self):
        """Comptes à jour ; un tag remis partout quitte la fenêtre, comme les
        autres tags d'une BD refaite."""
        left = {tag.image: tag for tag in self._removed_tags.tags()}
        for digest in [d for d in self._tags if d not in left]:
            if digest == self._viewed and self._viewer is not None:
                self._viewer.close()
            self._list.remove(digest)
        self._tags = left
        self._retranslate()

    def _apply_theme(self):
        theme = get_current_theme()
        self.setStyleSheet(f"QDialog {{ background: {theme['bg']}; color: {theme['text']}; }}")
        self._list.apply_theme(theme)
        self._count.setStyleSheet(f"color: {theme['text']};")
        for button in (self._restore_btn, self._close_btn):
            button.setStyleSheet(_button_style(theme))

    def _retranslate(self):
        font = _get_current_font(9)
        size = _cell_size({_removed_from(tag.count) for tag in self._tags.values()}, font)
        for digest, item in self._list.items_by_digest().items():
            item.setText(_removed_from(self._tags[digest].count))
            item.setFont(font)
            item.setSizeHint(size)
        self._list.doItemsLayout()
        for widget in (self._count, self._restore_btn, self._close_btn):
            widget.setFont(_get_current_font(10))
        self._close_btn.setText(_("buttons.close"))
        self._show_selection()

    def closeEvent(self, event):
        self._stop()
        super().closeEvent(event)

    def reject(self):
        # Appelé par QDialog.closeEvent, ou directement
        self._stop()
        super().reject()


def _cell_size(texts, font):
    """Taille commune des cases : la vignette, et sous elle le plus grand des
    `texts`. Laissée à Qt, la largeur serait celle de la vignette, et un mot plus
    long déborderait sur la case voisine."""
    metrics = QFontMetrics(font)
    bounds = [metrics.boundingRect(QRect(0, 0, _TEXT_WIDTH, 1000),
                                   Qt.AlignHCenter | Qt.TextWordWrap, text) for text in texts]
    return QSize(max([_THUMB_SIZE[0]] + [b.width() for b in bounds]) + 12,
                 _THUMB_SIZE[1] + max([b.height() for b in bounds], default=0) + 12)


def _removed_from(count):
    if count == 1:
        return _("dialogs.removed_tags.count_one")
    return _("dialogs.removed_tags.count", count=count)


def show_removed_tags(panel, removed_tags, window=None):
    """Ouvre la fenêtre sur ce que le lot a retiré (RemovedTags), ou ramène
    devant `window`, celle déjà ouverte par le même résumé ; rend la fenêtre."""
    from shiboken6 import isValid
    if window is not None and isValid(window) and window.isVisible():
        if window.isMinimized():
            window.showNormal()
        window.raise_()
        window.activateWindow()
        return window
    window = _RemovedTagsWindow(panel, removed_tags)
    window.show_nonmodal()
    return window
