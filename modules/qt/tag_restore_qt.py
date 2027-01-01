"""
modules/qt/tag_restore_qt.py — Fenêtre « Réintégrer ce tag dans des BD » (ou « ces
tags »), ouverte par la fenêtre « Tags supprimés » (removed_tags_qt) : liste à
cocher des BD d'où le lot a retiré au moins un des tags choisis, puis le travail
(tag_restore) dans un thread, avec le résultat écrit sous chaque BD.

Une BD refusée (modifiée depuis, ouverte dans MosaicView…) reste dans la liste
avec sa raison et peut être cochée de nouveau. Fermer la fenêtre arrête le
travail à la prochaine écriture : la BD en cours reste intacte.
"""

import html
import os
import threading

from PySide6.QtCore import QRect, Qt, QThread, Signal
from PySide6.QtGui import QColor, QKeySequence, QPalette, QShortcut, QTextLayout
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QPushButton, QStyledItemDelegate, QVBoxLayout)

from modules.qt.app_window_qt import AppWindowMixin
from modules.qt.batch_claims import BatchClaims
from modules.qt.batch_dialogs_qt import _app_panels, _flat_names, _show_batch_running
from modules.qt.config_manager import get_config_manager
from modules.qt.error_log import log_if_unexpected
from modules.qt.font_loader import resource_path
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.localization import _
from modules.qt.overlay_tooltip_qt import OverlayTooltip
from modules.qt.page_preview_qt import _release
from modules.qt.page_tags_qt import _button_style
from modules.qt.state import get_current_theme
from modules.qt.tag_restore import restore_tags, restored_path
from modules.qt.temp_files import exception_text
from modules.qt.utils import dispose_qthread, is_same_path, zip_compression_kwargs


class _RestoreStopped(BaseException):
    """Fenêtre ou application fermée : traverse les `except Exception`, le CBZ en
    cours est jeté et la BD reste telle quelle."""


class _RestoreWorker(QThread):

    started_one = Signal(int, int)      # numéro, total
    treated     = Signal(int, int, object)  # ligne, tags remis, None ou exception
    done        = Signal()

    def __init__(self, removed_tags, jobs, images, zip_kwargs, claims):
        """jobs : [(ligne, RemovedComic)] ; claims : BatchClaims de leurs fichiers,
        terminé avec le thread."""
        super().__init__()
        self._removed_tags = removed_tags
        self._jobs = jobs
        self._images = images
        self._zip_kwargs = zip_kwargs
        self._claims = claims
        # Retenu jusqu'à la fin du thread, même si les fenêtres se ferment
        self._let_go = removed_tags.hold()
        self._cancelled = threading.Event()

    def stop(self):
        self._cancelled.set()

    def _check_stop(self):
        if self._cancelled.is_set():
            raise _RestoreStopped()

    def run(self):
        try:
            for number, (row, comic) in enumerate(self._jobs, 1):
                self._check_stop()
                self.started_one.emit(number, len(self._jobs))
                count, error = 0, None
                try:
                    count = restore_tags(self._removed_tags, comic, self._images, _flat_names,
                                         zip_kwargs=self._zip_kwargs,
                                         before_write=self._check_stop)
                except Exception as e:
                    log_if_unexpected(e)
                    error = e
                self.treated.emit(row, count, error)
        except _RestoreStopped:
            pass
        finally:
            self._claims.finish()
            self._let_go()
        self.done.emit()


_RESULT_COLOR_ROLE = Qt.UserRole    # clé de THEMES, None s'il n'y a pas de résultat


class _ResultDelegate(QStyledItemDelegate):
    """Colore la mention placée sous le nom d'une BD : vert si elle a retrouvé le
    tag, rouge si elle est refusée. Qt ne donne qu'une couleur par ligne de liste :
    la ligne est dessinée en deux fois, chaque fois limitée à sa partie."""

    _color = None

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if self._color:
            option.palette.setColor(QPalette.Text, QColor(get_current_theme()[self._color]))

    def sizeHint(self, option, index):
        # Qt retire la mention s'il reste sous le nom moins que la hauteur du nom,
        # même quand elle est moins haute que lui (pIqaD)
        size = super().sizeHint(option, index)
        name, *mention = (self._line_height(text, option.font)
                          for text in (index.data() or "").split("\n"))
        if mention:
            size.setHeight(size.height() + max(0, round(name - sum(mention))))
        return size

    def paint(self, painter, option, index):
        color = index.data(_RESULT_COLOR_ROLE)
        if not color:
            super().paint(painter, option, index)
            return
        # Limite entre les deux textes, centrés ensemble dans la ligne ; leurs
        # hauteurs diffèrent si le nom prend une autre police (pIqaD, tengwar)
        name, *mention = (self._line_height(text, option.font)
                          for text in index.data().split("\n"))
        top = option.rect.top() + round((option.rect.height() + name - sum(mention)) / 2)
        upper, lower = QRect(option.rect), QRect(option.rect)
        upper.setBottom(top - 1)
        lower.setTop(top)
        for part, self._color in ((upper, None), (lower, color)):
            painter.save()
            painter.setClipRect(part, Qt.IntersectClip)
            super().paint(painter, option, index)
            painter.restore()
        self._color = None

    @staticmethod
    def _line_height(text, font):
        layout = QTextLayout(text, font)
        layout.beginLayout()
        line = layout.createLine()
        layout.endLayout()
        return line.height()


class RestoreTagWindow(AppWindowMixin, QDialog):

    restored = Signal()     # des BD ont retrouvé des tags

    def __init__(self, parent, removed_tags, images):
        """images : empreintes des tags à remettre."""
        super().__init__(parent)
        self._setup_window()
        self.setWindowFlags(Qt.Window)      # agrandissable
        self.images = images
        self.set_window_title(self._key("restore_button"))
        self.resize(620, 560)
        self._removed_tags = removed_tags
        self._comics = removed_tags.comics_with(images)
        self._was_deleted = [comic.deleted for comic in self._comics]
        # Fonctions () -> str, rejouées par _retranslate ; None : rien à dire
        self._results = [None] * len(self._comics)
        self._progress_fn = None
        self._worker = None
        self._filling = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)
        self._count = self._text_label()
        self._count.setVisible(len(images) > 1)
        layout.addWidget(self._count)
        self._intro = self._text_label()
        layout.addWidget(self._intro)

        row = QHBoxLayout()
        self._all_btn, self._none_btn = QPushButton(), QPushButton()
        self._all_btn.clicked.connect(lambda: self._check_all(Qt.Checked))
        self._none_btn.clicked.connect(lambda: self._check_all(Qt.Unchecked))
        row.addWidget(self._all_btn)
        row.addWidget(self._none_btn)
        row.addStretch()
        layout.addLayout(row)

        self._list = QListWidget()
        self._list.setItemDelegate(_ResultDelegate(self._list))
        self._list.setSelectionMode(QAbstractItemView.NoSelection)
        self._list.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self._list.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self._names = _shown_names([restored_path(comic) for comic in self._comics])
        for _i in self._names:
            item = QListWidgetItem()
            item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
            self._list.addItem(item)
        self._list.itemChanged.connect(self._on_item_changed)
        layout.addWidget(self._list, 1)

        self._note = self._text_label()
        layout.addWidget(self._note)
        self._progress = self._text_label()
        layout.addWidget(self._progress)

        row = QHBoxLayout()
        row.addStretch()
        self._start_btn, self._close_btn = QPushButton(), QPushButton()
        self._start_btn.clicked.connect(self._start)
        self._close_btn.clicked.connect(self.close)
        row.addWidget(self._start_btn)
        row.addWidget(self._close_btn)
        row.addStretch()
        layout.addLayout(row)
        self._tip = OverlayTooltip(self)
        self._tip.track(self._start_btn)
        # Valables où que soit le clavier dans la fenêtre
        for keys, action in (("Ctrl+A", lambda: self._check_all(Qt.Checked)),
                             ("Ctrl+I", self._invert_checks)):
            QShortcut(QKeySequence(keys), self).activated.connect(action)

        # Détruite avec sa fenêtre parente, sans passer par closeEvent : la liste
        # est lue sans toucher à la fenêtre
        running = self._running = []
        self.destroyed.connect(lambda _obj=None: _stop_all(running))
        self._connect_language()

    @staticmethod
    def _text_label():
        label = QLabel()
        label.setTextFormat(Qt.PlainText)
        label.setAlignment(Qt.AlignCenter)
        label.setWordWrap(True)
        return label

    def is_running(self):
        return self._worker is not None

    def _key(self, name):
        """Clé du texte `name`, au pluriel s'il y a plusieurs tags."""
        return f"dialogs.removed_tags.{name}{'_many' if len(self.images) > 1 else ''}"

    # ── cases ─────────────────────────────────────────────────────────────────

    def _checked_rows(self):
        return [row for row in range(self._list.count())
                if self._list.item(row).flags() & Qt.ItemIsUserCheckable
                and self._list.item(row).checkState() == Qt.Checked]

    def _check_all(self, state):
        self._set_checks(lambda _old: state)

    def _invert_checks(self):
        self._set_checks(lambda old: Qt.Unchecked if old == Qt.Checked else Qt.Checked)

    def _set_checks(self, new_state):
        if self.is_running():       # raccourci clavier pendant le travail
            return
        self._filling = True
        for row in range(self._list.count()):
            item = self._list.item(row)
            if item.flags() & Qt.ItemIsUserCheckable:
                item.setCheckState(new_state(item.checkState()))
        self._filling = False
        self._update_buttons()

    def _on_item_changed(self, _item):
        if not self._filling:
            self._update_buttons()

    def _update_buttons(self):
        idle = self._worker is None
        self._list.setEnabled(idle)
        left = any(self._list.item(row).flags() & Qt.ItemIsUserCheckable
                   for row in range(self._list.count()))
        self._all_btn.setEnabled(idle and left)
        self._none_btn.setEnabled(idle and left)
        checked = bool(self._checked_rows())
        self._start_btn.setEnabled(idle and checked)
        _explain_button(self._tip, self._start_btn,
                        _(self._key("restore_intro")) if idle and left and not checked else "")

    # ── travail ───────────────────────────────────────────────────────────────

    def _start(self):
        open_files = [panel._state.current_file for panel in _app_panels()
                      if panel._state.current_file]
        jobs = []
        for row in self._checked_rows():
            path = restored_path(self._comics[row])
            if any(is_same_path(path, other) for other in open_files):
                name = os.path.basename(path)
                self._results[row] = lambda n=name: _("dialogs.file_picker.file_open", name=n)
            else:
                self._results[row] = None
                jobs.append((row, self._comics[row]))
        if jobs:
            claims = BatchClaims.start([restored_path(comic) for _row, comic in jobs])
            if claims is None:
                _show_batch_running(self)
            else:
                kwargs = zip_compression_kwargs(get_config_manager().get_zip_compression_level())
                worker = self._worker = _RestoreWorker(self._removed_tags, jobs, self.images,
                                                       kwargs, claims)
                self._running.append(worker)
                worker.started_one.connect(self._on_started_one)
                worker.treated.connect(self._on_treated)
                worker.done.connect(self._on_done)
                worker.start()
        self._retranslate()

    def _on_started_one(self, number, total):
        self._progress_fn = lambda: _("dialogs.batch_recompress.progress", current=number,
                                      total=total)
        self._progress.setText(self._progress_fn())

    def _on_treated(self, row, count, error):
        item = self._list.item(row)
        if error is not None:
            self._results[row] = lambda: exception_text(error)
        else:
            if self._was_deleted[row]:
                self._results[row] = lambda: _("dialogs.removed_tags.restore_recreated")
            elif count == 1:
                self._results[row] = lambda: _("dialogs.removed_tags.restore_done")
            else:
                self._results[row] = lambda: _("dialogs.removed_tags.restore_done_many",
                                               count=count)
            self._filling = True
            item.setFlags(Qt.ItemIsEnabled)
            item.setData(Qt.CheckStateRole, None)
            self._filling = False
        self._show_row(row)
        self._list.scrollToItem(item)

    def _on_done(self):
        self._running.clear()
        dispose_qthread(self._worker)
        self._worker = None
        self._progress_fn = None
        self._retranslate()
        self.restored.emit()

    # ── textes, couleurs, fermeture ───────────────────────────────────────────

    def _show_row(self, row):
        """Nom de la BD et, dessous, ce qu'il lui est arrivé ou va lui arriver."""
        item = self._list.item(row)
        result = self._results[row]
        color = None
        if result is not None:
            detail = result()
            # Une BD refusée garde sa case, pour être cochée de nouveau
            color = "memory_red" if item.flags() & Qt.ItemIsUserCheckable else "memory_green"
        elif self._was_deleted[row]:
            detail = _("dialogs.removed_tags.restore_deleted")
        else:
            detail = ""
        self._filling = True
        item.setText(self._names[row] + ("\n" + detail if detail else ""))
        item.setData(_RESULT_COLOR_ROLE, color)
        self._filling = False

    def _apply_theme(self):
        theme = get_current_theme()
        self.setStyleSheet(f"QDialog {{ background: {theme['bg']}; color: {theme['text']}; }}")
        for label in (self._count, self._intro, self._note, self._progress):
            label.setStyleSheet(f"color: {theme['text']};")
        self._list.setStyleSheet(
            f"QListWidget {{ background: {theme['entry_bg']}; color: {theme['text']}; "
            f"border: 1px solid {theme['separator']}; }}"
            f"QListWidget::item {{ padding: 3px; }}"
            # Mêmes cases que les QCheckBox (toggle_theme_qt.apply_app_theme) :
            # dessinées par Qt, elles se voient à peine en thème sombre
            f"QListWidget::indicator {{ width: 14px; height: 14px; border-radius: 3px; "
            f"border: 1px solid {theme['text']}; background: {theme['bg']}; }}"
            f"QListWidget::indicator:checked {{ background: #4a90d9; "
            f"image: url(\"{resource_path('icons/checkmark_white.png').replace(os.sep, '/')}\"); }}"
            f"QListWidget::indicator:disabled {{ border: 1px solid {theme['disabled']}; }}"
            f"QListWidget::indicator:checked:disabled {{ background: {theme['disabled']}; }}")
        for button in (self._all_btn, self._none_btn, self._start_btn, self._close_btn):
            button.setStyleSheet(_button_style(theme))

    def _retranslate(self):
        font, small = _get_current_font(10), _get_current_font(9)
        for widget, text in (
                (self._count, _("dialogs.removed_tags.selected_count", count=len(self.images))),
                (self._intro, _(self._key("restore_intro"))),
                (self._note, _(self._key("restore_note"))),
                (self._progress, self._progress_fn() if self._progress_fn else ""),
                (self._start_btn, _("dialogs.removed_tags.restore_start")),
                (self._close_btn, _("buttons.close"))):
            widget.setFont(font)
            widget.setText(text)
        for button, key in ((self._all_btn, "menu.select_all"),
                            (self._none_btn, "dialogs.misnamed_archive.deselect_all_button")):
            button.setFont(small)
            button.setText(_(key))
        self._list.setFont(small)
        for row in range(self._list.count()):
            self._show_row(row)
        self._update_buttons()

    def closeEvent(self, event):
        _stop_all(self._running)
        super().closeEvent(event)

    def reject(self):
        # Appelé par QDialog.closeEvent, ou directement
        _stop_all(self._running)
        super().reject()


def _explain_button(tooltip, button, text):
    """Info-bulle (OverlayTooltip qui suit déjà `button`) disant pourquoi il est
    grisé ; "" : aucune."""
    tooltip.set_tracked_html(
        '<table style="max-width:360px;white-space:normal;"><tr><td>'
        f'{html.escape(text)}</td></tr></table>' if text else "", button)
    if text:
        tooltip.force_refresh_visible(button)
    elif tooltip.is_visible_for(button):
        tooltip.hide_tooltip()


def _stop_all(running):
    while running:
        _release(running.pop())


def _shown_names(paths):
    """Noms des BD dans la liste : sans le dossier commun à toutes, avec leurs
    sous-dossiers, qui distinguent deux BD de même nom."""
    try:
        common = os.path.commonpath([os.path.dirname(path) for path in paths])
    except ValueError:      # lecteurs différents, ou aucune BD
        return list(paths)
    return [os.path.relpath(path, common) for path in paths]
