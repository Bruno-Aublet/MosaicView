"""
modules/qt/panel_widget.py
Widget autonome représentant un panneau complet de MosaicView :
  colonne d'icônes gauche + menubar + onglets + canvas mosaïque + barre de statut.

Chaque panneau possède son propre AppState, son propre historique undo/redo,
ses propres loaders (archives, PDF) et ses propres composants UI.

Usage :
    panel = PanelWidget(
        app_ref        = app,
        main_window    = win,
        language_list  = win._language_list,
        loc            = win._loc,
        font_manager   = win._font_manager,
    )
"""

import os
import io
import re
import sys
import json
import shutil
import tempfile
import threading
import time
import zipfile
import subprocess
import configparser

import rarfile

from PySide6.QtWidgets import (
    QWidget, QStackedWidget,
    QVBoxLayout, QHBoxLayout, QSplitter,
    QDialog, QLabel, QPushButton,
    QApplication, QFrame,
)
from PySide6.QtCore import QTimer, Qt, QThread, Signal
from PySide6.QtGui import QKeySequence, QShortcut

from modules.qt.config_manager import get_config_manager
from modules.qt.app_window_qt import AppWindowMixin
from modules.qt.file_picker_qt import ask_directory, ask_open_file, ask_open_files, file_filter_text
from modules.qt.localization import _
from modules.qt import state as _state_module
from modules.qt.state import AppState
from modules.qt.entries import (
    get_icon_pil_for_entry, create_centered_thumbnail, create_entry,
    THUMB_SIZES,
)
from modules.qt.undo_redo import reset_history
from modules.qt.undo_redo_qt import (
    save_state_qt as _save_state_qt,
    undo_action_qt as _undo_action_qt,
    redo_action_qt as _redo_action_qt,
    rollback_to_current_state_qt as _rollback_to_current_state_qt,
)
import modules.qt.recent_files as _recent_files_module

from modules.qt.mosaic_canvas import MosaicCanvas
from modules.qt.archive_loader import ArchiveLoader
from modules.qt.menubar_qt import build_menubar
from modules.qt.tabs_qt import TabBar, MetadataTab
from modules.qt.status_bar_qt import StatusBar
from modules.qt.icon_toolbar_qt import build_icon_toolbar as _build_icon_toolbar_module
from modules.qt.file_operations_qt import (
    save_as_cbz as _qt_save_as_cbz,
    save_selection_as_cbz as _qt_save_selection_as_cbz,
    save_selection_to_folder as _qt_save_selection_to_folder,
    create_cbz_from_images as _qt_create_cbz_from_images,
    apply_new_names as _qt_apply_new_names,
)
from modules.qt.batch_dialogs_qt import (
    batch_convert_cbr_to_cbz as _qt_batch_cbr,
    batch_convert_cb7_to_cbz as _qt_batch_cb7,
    batch_convert_cbt_to_cbz as _qt_batch_cbt,
    batch_convert_djvu_to_cbz as _qt_batch_djvu,
    batch_convert_pdf_to_cbz as _qt_batch_pdf,
    batch_convert_img_to_cbz as _qt_batch_img,
    batch_check_extensions as _qt_batch_extensions,
    batch_convert_all_to_cbz as _qt_batch_all,
    batch_recompress_cbz as _qt_batch_recompress,
)
from modules.qt.dialogs_qt import MsgDialog as _WarnDialog
from modules.qt.image_viewer_qt import (
    open_image_viewer as _open_image_viewer_qt,
    update_image_viewer_if_open as _update_image_viewer_if_open,
)
from modules.qt.open_with_default_app_qt import open_file_with_default_app as _open_file_with_default_app
from modules.qt.menubar_callbacks_qt import build_menubar_callbacks as _build_menubar_callbacks_module

def _image_load_error_text(err):
    """Ligne traduite de la fenêtre « Fichiers ignorés » pour une erreur
    de _ImageLoadWorker.errors. Le message technique éventuel (texte brut de
    Pillow ou du système, non traduisible) est ajouté entre parenthèses."""
    kind = err[0]
    if kind == 'too_large':
        # Taille gardée en octets, écrite dans la langue du moment
        from modules.qt.utils import format_file_size
        return _("messages.errors.file_too_large.message", filename=err[1],
                 size=format_file_size(err[2]))
    if kind == 'tiff_page':
        text = _("messages.warnings.files_ignored.tiff_page", name=err[1], page=err[2])
        message = err[3]
    else:
        text = _("messages.warnings.files_ignored.unreadable", name=err[1])
        message = err[2]
    return f"{text} ({message})" if message else text


class _ImageLoadWorker(QThread):
    """Charge des fichiers image dans un thread séparé."""
    progress  = Signal(int)    # percent
    finished  = Signal(list)   # new_entries
    cancelled = Signal()

    def __init__(self, files_to_add: list, already_open: bool, image_exts: tuple,
                 existing_names: set = None, source_folders: dict = None):
        super().__init__()
        # Collage : fichier copié d'une page du document → dossier de cette
        # page dans l'archive (« A/ »), donné au nom de la copie pour qu'elle
        # soit placée dans le même dossier que sa source (PanelWidget._pasted_page_sources)
        self._source_folders = source_folders or {}
        self._files      = files_to_add
        self._already_open = already_open
        self._image_exts = image_exts
        self._cancelled  = threading.Event()
        # Si fourni (cas du collage Ctrl+V), une collision de nom avec une
        # entrée déjà présente est résolue par un suffixe "-COPY"/"-COPYn"
        # au lieu du préfixe générique "NEW-", pour garder la copie à côté
        # de sa source dans le tri alphanumérique de la mosaïque.
        self._existing_names = existing_names
        # Fichiers ou pages non chargés, lus par on_finished (_start_image_load)
        # pour les signaler (_image_load_error_text) : ('too_large', nom,
        # taille en octets), ('unreadable', nom, message) ou ('tiff_page', nom, page,
        # message) ; message vide si la cause n'est pas connue.
        self.errors = []
        # Pages déjà lues, comptées par l'indicateur de mémoire du panneau
        # pendant le chargement (memory_usage.reading_started)
        self.pages_read = []

    def _mark_pasted_copy(self, entry, filepath):
        """Copie collée d'une page du document : rangée dans le dossier de sa
        source, et marquée du fichier d'où elle vient (entry["_pasted_from"]),
        retiré par le placement (PanelWidget._start_image_load, _append_loaded).
        Marque portée par l'entrée elle-même : le signal `finished` livre des
        copies des entrées, que leur id() ne désigne plus."""
        if filepath not in self._source_folders:
            return
        entry["orig_name"] = self._source_folders[filepath] + entry["orig_name"]
        entry["_pasted_from"] = filepath

    def _copy_suffixed_name(self, filename: str, taken_names: set) -> str:
        base, ext = os.path.splitext(filename)
        candidate = f"{base}-COPY{ext}"
        n = 2
        while candidate in taken_names:
            candidate = f"{base}-COPY{n}{ext}"
            n += 1
        return candidate

    def run(self):
        # Erreur imprévue hors de la boucle protégée : un signal de fin est
        # toujours émis, sinon les images déposées ensuite resteraient en attente
        # (_start_image_load). Relancée pour le journal des erreurs.
        try:
            self._run()
        except Exception:
            self.cancelled.emit()
            raise

    def _run(self):
        from modules.qt.entries import create_entry_from_file, create_entries_from_tiff, FileTooLargeError
        from modules.qt.comic_info import is_comic_info_name
        new_entries  = self.pages_read
        errors       = self.errors
        total        = len(self._files)
        taken_names  = set(self._existing_names) if self._existing_names is not None else None

        for idx, filepath in enumerate(self._files):
            if self._cancelled.is_set():
                self.cancelled.emit()
                return
            ext = os.path.splitext(filepath)[1].lower()
            name = os.path.basename(filepath)
            if ext in ('.tiff', '.tif'):
                try:
                    page_failures = []
                    entries = create_entries_from_tiff(
                        filepath, self._image_exts,
                        add_prefix=self._already_open if taken_names is None else False,
                        failures=page_failures,
                    )
                    for page, message in page_failures:
                        errors.append(('tiff_page', name, page, message))
                    if not entries and not page_failures:
                        errors.append(('unreadable', name, ''))
                    for e in entries:
                        e["source_archive"] = "loose"
                        self._mark_pasted_copy(e, filepath)
                        if taken_names is not None and e["orig_name"] in taken_names:
                            e["orig_name"] = self._copy_suffixed_name(e["orig_name"], taken_names)
                        if taken_names is not None:
                            taken_names.add(e["orig_name"])
                    new_entries.extend(entries)
                except FileTooLargeError as e:
                    errors.append(('too_large', e.filename, e.file_size))
                except Exception as e:
                    from modules.qt.error_log import log_if_unexpected
                    log_if_unexpected(e)
                    errors.append(('unreadable', name, str(e) or type(e).__name__))
            else:
                try:
                    entry = create_entry_from_file(filepath, self._image_exts)
                    if entry:
                        if is_comic_info_name(entry["orig_name"]):
                            # Nom gardé : renommé à l'ajout seulement si le
                            # document a déjà son ComicInfo.xml (_append_loaded)
                            pass
                        elif taken_names is not None:
                            self._mark_pasted_copy(entry, filepath)
                            if entry["orig_name"] in taken_names:
                                entry["orig_name"] = self._copy_suffixed_name(entry["orig_name"], taken_names)
                            taken_names.add(entry["orig_name"])
                        elif self._already_open:
                            entry["orig_name"] = "NEW-" + entry["orig_name"]
                        entry["source_archive"] = "loose"
                        new_entries.append(entry)
                    else:
                        # Fichier disparu, inaccessible ou illisible
                        # (create_entry_from_file renvoie None)
                        errors.append(('unreadable', name, ''))
                except FileTooLargeError as e:
                    errors.append(('too_large', e.filename, e.file_size))
                except Exception as e:
                    from modules.qt.error_log import log_if_unexpected
                    log_if_unexpected(e)
                    errors.append(('unreadable', name, str(e) or type(e).__name__))
            pct = int((idx + 1) / total * 100)
            self.progress.emit(pct)

        self.finished.emit(new_entries)


class _BookmarkPopup(AppWindowMixin, QDialog):
    """Pop-up non-modal demandant si l'utilisateur veut reprendre la lecture au marque-page."""

    def __init__(self, parent, page_number: int, on_yes_callback):
        super().__init__(parent)
        self._setup_window()
        self.set_window_title("bookmark.popup_title")
        self._page_number = page_number
        self._on_yes = on_yes_callback

        self.setWindowFlags(Qt.Dialog | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)

        from modules.qt.localization import _
        from PySide6.QtWidgets import QVBoxLayout, QLabel, QHBoxLayout, QPushButton
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 16, 20, 16)

        self._lbl = QLabel()
        self._lbl.setTextFormat(Qt.PlainText)
        self._lbl.setWordWrap(True)
        self._lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._lbl)

        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(8)
        self._btn_yes = QPushButton()
        self._btn_no  = QPushButton()
        btn_layout.addStretch()
        btn_layout.addWidget(self._btn_yes)
        btn_layout.addWidget(self._btn_no)
        layout.addLayout(btn_layout)

        self._btn_yes.clicked.connect(self._do_yes)
        self._btn_no.clicked.connect(self.close)

        self._connect_language()

    def _do_yes(self):
        self.close()
        self._on_yes()

    def _retranslate(self):
        from modules.qt.localization import _, _wt
        from modules.qt.state import get_current_theme
        from modules.qt.font_manager_qt import get_current_font
        theme = get_current_theme()
        font  = get_current_font(10)

        self.setStyleSheet(f"QDialog {{ background: {theme['bg']}; color: {theme['text']}; }}")

        msg = _("bookmark.popup_message").replace("{page}", str(self._page_number))
        self._lbl.setText(msg)
        self._lbl.setFont(font)
        self._lbl.setStyleSheet(f"color: {theme['text']}; background: transparent;")

        self._btn_yes.setText(_("bookmark.popup_yes"))
        self._btn_yes.setFont(font)
        self._btn_no.setText(_("bookmark.popup_no"))
        self._btn_no.setFont(font)

        btn_style = (
            f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 4px 16px; }}"
            f"QPushButton:hover {{ background: {theme['separator']}; }}"
        )
        self._btn_yes.setStyleSheet(btn_style)
        self._btn_no.setStyleSheet(btn_style)

    def closeEvent(self, event):
        # Croix, Échap et boutons
        self._forget_in_parent()
        super().closeEvent(event)

    def _forget_in_parent(self):
        parent = self.parent()
        if parent is not None and getattr(parent, "_bookmark_popup", None) is self:
            parent._bookmark_popup = None


# Commandes (clés de _build_menubar_callbacks) qui modifient le document ou
# l'enregistrent : sans effet et grisées tant qu'une opération en arrière-plan
# (rotation, miroir, redressage automatique, redimensionnement, conversion
# de format) tourne sur ce document — AppState.operation_running. Le worker
# modifie les pages en place et son annulation restaure le sommet de
# l'historique : une autre modification faite pendant ce temps serait mêlée à
# ses résultats, effacée par l'annulation, ou enregistrée à moitié traitée.
# open_file/open_recent_file : un fichier ouvert dans un document ouvert y est
# ajouté. Restent libres : lecture, sélection, copie, impression, fermeture.
# Jeton du chargement d'images isolées dans MosaicCanvas.hold_empty_hint : un
# seul à la fois par panneau (un nouveau chargement remplace le précédent).
_IMAGE_LOAD_HINT = "image_load"

BUSY_BLOCKED_COMMANDS = frozenset({
    "open_file", "open_recent_file", "show_web_import_dialog", "show_scan_dialog",
    "show_nfo_dialog", "edit_nfo", "fetch_metadata", "edit_comicinfo",
    "save_as_cbz", "save_selection_as_cbz", "save_selection_to_folder",
    "create_cbz_from_images", "apply_new_names",
    "cut_selected", "paste_ctrl_v", "delete_selected",
    "rotate_selected_right", "rotate_selected_left",
    "flip_selected_horizontal", "flip_selected_vertical",
    "reduce_selected_images_size", "deskew_selected", "read_macro_selected",
    "convert_selected_images", "open_merge_window", "split_page",
    "show_animated_gif_dialog", "create_ico_from_selected", "replace_corrupted_image",
    "set_page_marks", "find_page_tags",
    "renumber_pages_auto", "renumber_pages", "flatten_directories", "sort_images",
    "recompress_to_default",
})

# Commandes qui agissent sur la BD ouverte ou sa sélection : grisées et sans
# effet tant que le panneau affiche un sous-dossier, où l'on ne peut que
# remonter, descendre ou aplatir les dossiers. Restent libres les commandes qui
# ne touchent pas à la BD (lots, Bibliothèque, réglages, langue, thème, aide).
SUBFOLDER_BLOCKED_COMMANDS = frozenset({
    "open_file", "close_file", "open_recent_file", "show_web_import_dialog",
    "show_scan_dialog", "show_nfo_dialog", "edit_nfo", "fetch_metadata", "edit_comicinfo",
    "save_as_cbz", "save_selection_as_cbz", "save_selection_to_folder",
    "create_cbz_from_images", "apply_new_names", "print_all", "print_selection",
    "undo_action", "redo_action", "copy_selected", "cut_selected",
    "copy_archive_to_clipboard", "paste_ctrl_v", "delete_selected",
    "invert_selection", "select_all", "show_duplicates_window",
    "rotate_selected_right", "rotate_selected_left",
    "flip_selected_horizontal", "flip_selected_vertical",
    "reduce_selected_images_size", "deskew_selected", "read_macro_selected",
    "convert_selected_images", "open_merge_window", "split_page",
    "show_animated_gif_dialog", "create_ico_from_selected", "replace_corrupted_image",
    "set_page_marks", "add_page_tags", "find_page_tags",
    "renumber_pages_auto", "renumber_pages", "sort_images",
    "delete_bookmark", "delete_all_bookmarks", "recompress_to_default",
})


class PanelWidget(QWidget):
    """
    Panneau autonome : colonne gauche (toolbar icônes) + zone centrale
    (menubar + onglets + canvas + statusbar).

    Expose les mêmes attributs publics que MainWindow, de sorte que tous les
    modules recevant ``mw`` en paramètre fonctionnent indifféremment avec l'un
    ou l'autre.
    """

    # Signal émis depuis le thread de surveillance des fichiers non-image
    # pour traverser la barrière de threads vers le thread Qt principal.
    _non_image_modified = Signal(object, bytes)  # (entry, new_bytes)

    def __init__(self, *, app_ref, main_window, language_list, loc, font_manager, is_primary=True):
        super().__init__()
        self.setMinimumWidth(0)
        self._non_image_modified.connect(self._on_non_image_file_modified)
        # Signal global branché sur une méthode du panneau (jamais une
        # lambda) : Qt le débranche lui-même à la destruction du panneau
        from modules.qt.metadata_signal import comic_info_backup_signal
        comic_info_backup_signal.changed.connect(self._on_comic_info_backup)

        self._app_ref       = app_ref
        self._main_window   = main_window   # accès aux actions globales (thème, langue…)
        self._language_list = language_list
        self._loc           = loc
        self._font_manager  = font_manager
        self._is_primary    = is_primary    # False → ne sauvegarde pas ses prefs locales en config

        self._sidebar_visible = True
        self._bookmark_popup = None
        self._bookmark_popup_shown_for = None  # chemin du fichier pour lequel le popup a déjà été proposé

        # ── État applicatif propre à ce panneau ───────────────────────────────
        self._state = AppState()
        self._state.panel_number = 1 if is_primary else 2
        # Expose le state dans le singleton global (requis par les modules qui
        # accèdent à _state_module.state, ex. recent_files, undo_redo_qt…)
        _state_module.state = self._state
        self._state.renumber_mode = self._renumber_config().get_renumber_mode()
        self._state.straighten_mode = self._renumber_config().get_straighten_mode()
        self._state.sharpness_mode = self._renumber_config().get_sharpness_mode()

        # ── Fichiers récents ──────────────────────────────────────────────────
        _recent_files_module.init_recent_files()
        from modules.qt.recent_dbs import init_recent_dbs as _init_recent_dbs
        _init_recent_dbs()


        # ── Layout principal du panneau ───────────────────────────────────────
        h_layout = QHBoxLayout(self)
        h_layout.setContentsMargins(0, 0, 0, 0)
        h_layout.setSpacing(0)

        # ── Colonne gauche ────────────────────────────────────────────────────
        self._left_panel = self._build_left_panel()

        # ── Zone centrale ─────────────────────────────────────────────────────
        self._center_panel = self._build_center_panel()

        # ── Splitter gauche/centre ────────────────────────────────────────────
        self._splitter = QSplitter(Qt.Horizontal)
        self._splitter.setObjectName("mainSplitter")
        self._splitter.setHandleWidth(3)
        self._splitter.setChildrenCollapsible(False)
        self._splitter.addWidget(self._left_panel)
        self._splitter.addWidget(self._center_panel)
        self._splitter.setStretchFactor(0, 0)
        self._splitter.setStretchFactor(1, 1)
        self._splitter.splitterMoved.connect(self._on_splitter_moved)
        h_layout.addWidget(self._splitter)

        # ── Chargeurs d'archives ──────────────────────────────────────────────
        self._loader = ArchiveLoader(self, self._canvas, self._state)
        # Onglet mosaïque et titre dès le début du chargement, pas à sa fin
        # (_refresh_tabs rafraîchit les deux)
        self._loader.loading_started.connect(self._refresh_tabs)
        self._loader.loading_finished.connect(self._on_loading_finished)
        self._canvas._archive_shutdown_callback = self._shutdown_loading_on_close
        # Fichiers déposés/ouverts pendant un chargement d'archive ou de PDF :
        # traités à sa fin (voir _load_files)
        self._pending_load_paths = []
        # PDF à ajouter au comic ouvert, un à la fois (voir _merge_pdfs)
        self._pdf_merge_queue = []
        self._pdf_merge_current = None

        from modules.qt.pdf_loading_qt import PdfLoader
        self._pdf_loader = PdfLoader(self, self._canvas, self._state)
        self._canvas._pdf_shutdown_callback = self._pdf_loader.shutdown_own_process
        # Pas de texte « BD vide » pendant l'ouverture d'une archive ou d'un PDF
        # (MosaicCanvas._shows_empty_comic)
        self._canvas._replacing_load_check = self._replacing_load_in_progress

        # Worker pour le chargement d'images individuelles
        self._image_worker        = None
        self._queued_image_loads  = []   # (doc_generation, fichiers, renommer en -COPY)
        self._image_cancel_holder = [None]
        self._image_overlay_holder = [None]

        # ── Callbacks canvas ──────────────────────────────────────────────────
        self._canvas._load_callback                       = self._handle_dropped_paths
        self._canvas._has_subdirectory_structure_callback = self._has_subdirectory_structure
        self._canvas._warn_flatten_callback               = self._warn_flatten_required_renumber
        self._canvas._warn_flatten_dnd_callback           = self._warn_flatten_required_dnd
        self._canvas._save_state_callback                 = self.save_state
        self._canvas._renumber_after_drop_callback        = self._renumber_no_save
        self._canvas._delete_selected_callback            = self._delete_selected_qt
        self._canvas._web_import_callback                 = self._handle_dropped_web_urls
        self._canvas._inter_panel_drop_callback           = self._on_inter_panel_drop
        self._canvas._thumb_size_wheel_callback           = self._on_thumb_size_wheel

        # ── Menus contextuels ─────────────────────────────────────────────────
        from modules.qt.context_menus_qt import show_canvas_context_menu, show_image_context_menu, show_dir_context_menu
        self._canvas._canvas_context_menu_callback = lambda pos: show_canvas_context_menu(
            pos, self, self._build_menubar_callbacks()
        )
        self._canvas._context_menu_callback = lambda pos, idx: show_image_context_menu(
            pos, idx, self, self._build_menubar_callbacks()
        )
        self._canvas._dir_context_menu_callback = lambda pos: show_dir_context_menu(
            pos, self, self._build_menubar_callbacks()
        )
        self._canvas._open_image_viewer_callback = self._open_image_viewer
        self._canvas._open_non_image_callback    = self._open_non_image_entry

        # ── Barre d'icônes ────────────────────────────────────────────────────
        self._build_icon_toolbar()

        # ── Barre de menus ────────────────────────────────────────────────────
        self._menubar_callbacks = self._build_menubar_callbacks()
        build_menubar(self, self._menubar_callbacks, self._menubar)
        self._refresh_title()

        # ── Drop entrant ──────────────────────────────────────────────────────
        self.setAcceptDrops(True)

        # ── Mise à jour initiale ──────────────────────────────────────────────
        self._update_status_bar()
        QTimer.singleShot(0, self._canvas.render_mosaic)
        if self._is_primary:
            QTimer.singleShot(2000, self._prewarm_library)


    # ──────────────────────────────────────────────────────────────────────────
    # Construction du layout interne
    # ──────────────────────────────────────────────────────────────────────────

    def _build_left_panel(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("leftPanel")
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._left_panel_layout = layout
        return panel

    def _build_icon_toolbar(self):
        self._icon_toolbar = _build_icon_toolbar_module(self, is_primary=self._is_primary)
        self._left_panel_layout.addWidget(self._icon_toolbar, stretch=1)
        self._init_thumb_size()
        from modules.qt.icon_toolbar_qt import ICON_SIZE_LEVELS, ICON_PAD
        size_idx = self._icon_toolbar._size_index
        self._update_splitter_constraints(size_idx)
        icon_sz, cols = ICON_SIZE_LEVELS[size_idx]
        initial_w = max(cols * (icon_sz + ICON_PAD) + 2 * ICON_PAD + 4, 210)
        self._splitter.setSizes([initial_w, self._splitter.width() - initial_w])

    def _update_splitter_constraints(self, size_index: int):
        # Si la colonne est masquée, ne pas lui imposer de largeur min/max :
        # ces contraintes resteraient sur _left_panel (même invisible) et
        # continueraient de peser sur le minimumSizeHint() de tout le panneau,
        # empêchant la fenêtre/le splitter parent d'atteindre leur taille cible.
        if not self._sidebar_visible:
            return
        from modules.qt.icon_toolbar_qt import ICON_SIZE_LEVELS, ICON_PAD
        icon_sz, cols = ICON_SIZE_LEVELS[size_index]
        cell_w = icon_sz + ICON_PAD
        min_w  = 1 * cell_w + 2 * ICON_PAD + 20
        max_w  = max(cols * cell_w + 2 * ICON_PAD + 4, 210)
        cur_w  = self._left_panel.width()
        self._left_panel.setMinimumWidth(min_w)
        self._left_panel.setMaximumWidth(max_w)
        if cur_w < min_w:
            total = self._splitter.width()
            self._splitter.setSizes([min_w, max(0, total - min_w)])
            cur_w = min_w
        elif cur_w > max_w:
            total = self._splitter.width()
            self._splitter.setSizes([max_w, max(0, total - max_w)])
            cur_w = max_w
        if hasattr(self, "_icon_toolbar"):
            self._icon_toolbar.adapt_cols_to_width(cur_w)

    def _on_splitter_moved(self, _pos: int, _index: int):
        self._icon_toolbar.adapt_cols_to_width(self._left_panel.width())

    def minimumSizeHint(self):
        # Ce panneau (colonne d'icônes + zone centrale) vit dans le splitter
        # inter-panneaux (_panels_splitter) aux côtés de l'autre panneau. Sans
        # ceci, Qt calcule le minimum réel du contenu (ex. la colonne d'icônes
        # qui vient de s'agrandir) et le remonte à _panels_splitter, qui doit
        # alors "voler" de la place au panneau voisin en poussant le
        # séparateur central — alors que ce changement de largeur de colonne
        # doit rester interne à ce panneau (rognant sur son propre canvas).
        # On plafonne donc la largeur minimale annoncée à la largeur physique
        # actuelle du panneau, sauf tant qu'il n'en a pas encore une (avant le
        # tout premier affichage).
        hint = super().minimumSizeHint()
        cur_w = self.width()
        if cur_w > 0 and hint.width() > cur_w:
            from PySide6.QtCore import QSize
            return QSize(cur_w, hint.height())
        return hint

    def _build_center_panel(self) -> QWidget:
        from PySide6.QtWidgets import QMenuBar, QSizePolicy
        panel  = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._menubar = QMenuBar(panel)
        # La politique horizontale par défaut de QMenuBar (MinimumExpanding)
        # n'a pas le flag Shrink : le layout utilise alors son sizeHint()
        # (largeur de TOUS les menus dépliés) comme minimum incompressible,
        # au lieu de son minimumSizeHint() réel. Conséquence : le panneau ne
        # peut jamais rétrécir en dessous de la menubar dépliée, la menubar ne
        # reçoit jamais de resizeEvent plus étroit, et son mécanisme natif de
        # repli en chevron (») ne se déclenche jamais pendant un glissement
        # manuel du séparateur colonne/canvas. Preferred (Grow+Shrink) rend le
        # rétrécissement possible et laisse le repli natif faire son travail.
        self._menubar.setSizePolicy(QSizePolicy.Preferred,
                                    self._menubar.sizePolicy().verticalPolicy())
        layout.addWidget(self._menubar)

        self._tab_bar = TabBar(tooltip_parent=panel)
        self._tab_bar._state = self._state  # lié au state du panneau dès la création
        self._tab_bar.follow_modified(self._state)  # marqueur « modifié » de l'onglet mosaïque
        self._tab_bar.tab_changed.connect(self._on_tab_changed)
        layout.addWidget(self._tab_bar)

        self._tabbar_separator = QFrame()
        self._tabbar_separator.setObjectName("tabbarSeparator")
        self._tabbar_separator.setFixedHeight(1)
        self._tabbar_separator.setStyleSheet("background: #d0d0d0;")
        self._tabbar_separator.setVisible(bool(self._state.images_data))
        layout.addWidget(self._tabbar_separator)

        # Bandeau mise à jour (caché par défaut, inséré ici quand nécessaire)
        self._update_banner = None
        self._center_layout = layout  # référence pour insérer le bandeau

        self._content_stack = QStackedWidget()

        self._duplicates_window = None
        self.tag_search = None      # recherche des tags en cours (page_tags_qt)

        self._canvas = MosaicCanvas(self._state)
        self._canvas.status_changed.connect(self._update_status_bar)
        self._canvas.status_changed.connect(self._refresh_toolbar_states)
        self._canvas.status_changed.connect(self._refresh_duplicates_window_if_open)
        self._canvas.status_changed.connect(self._sync_tabs_with_document)
        self._content_stack.addWidget(self._canvas)       # index 0

        self._metadata_tab = MetadataTab()
        self._metadata_tab._state = self._state
        self._content_stack.addWidget(self._metadata_tab) # index 1

        self._content_stack.setCurrentIndex(0)

        # ── Rangée centre/minimap : largeur minimap fixe, jamais redimensionnable
        # par l'utilisateur (pas de QSplitter, juste un QHBoxLayout) ──────────────
        self._minimap_visible = False
        self._minimap_panel = self._build_minimap_panel()
        self._minimap_panel.setVisible(self._minimap_visible)

        self._content_row = QWidget()
        content_row_layout = QHBoxLayout(self._content_row)
        content_row_layout.setContentsMargins(0, 0, 0, 0)
        content_row_layout.setSpacing(0)
        content_row_layout.addWidget(self._content_stack, stretch=1)
        content_row_layout.addWidget(self._minimap_panel)
        layout.addWidget(self._content_row, stretch=1)

        self._status_separator = QFrame()
        self._status_separator.setObjectName("statusSeparator")
        self._status_separator.setFixedHeight(1)
        self._status_separator.setStyleSheet("background: #d0d0d0;")
        layout.addWidget(self._status_separator)

        self._status_bar = StatusBar(tooltip_parent=panel)
        self._status_bar.set_renumber_click_callback(self._toggle_renumber_mode)
        self._status_bar.set_zip_click_callback(self._zip_indicator_clicked)
        self._status_bar.set_zip_right_click_callback(self._open_zip_compression_dialog)
        self._status_bar.set_zip_level_getter(
            lambda: self._zip_compression_config().get_zip_compression_level()
        )
        self._status_bar.set_duplicate_click_callback(self._show_duplicates_window)
        self._status_bar.set_bookmarks_enabled_getter(self._bookmarks_enabled)
        self._status_bar.set_bookmark_click_callback(self._toggle_bookmarks_enabled)
        self._status_bar.set_bookmark_right_click_callback(self._show_bookmark_indicator_menu)
        self._status_bar.set_skip_deleted_getter(self._skip_deleted_pages)
        self._status_bar.set_skip_deleted_click_callback(self._toggle_skip_deleted_pages)
        self._status_bar.set_memory_state_getter(lambda: self._state)
        layout.addWidget(self._status_bar)

        return panel

    def show_update_banner(self, latest: str, release_title: str = "") -> None:
        """Affiche le bandeau 'nouvelle version disponible' sous la tab bar."""
        if self._update_banner is not None:
            return  # déjà affiché

        from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton
        import webbrowser
        from modules.qt.localization import _
        from modules.qt.state import get_current_theme
        from modules.qt.font_manager_qt import get_current_font as _gcf

        self._update_banner_latest = latest
        self._update_banner_title  = release_title

        banner = QWidget()
        row = QHBoxLayout(banner)
        row.setContentsMargins(12, 6, 8, 6)
        row.setSpacing(8)

        lbl = QLabel()
        lbl.setWordWrap(True)
        row.addWidget(lbl, stretch=1)

        dl_btn = QPushButton()
        dl_btn.setCursor(Qt.PointingHandCursor)
        dl_btn.clicked.connect(
            lambda: webbrowser.open("https://github.com/Bruno-Aublet/MosaicView/releases/latest")
        )
        row.addWidget(dl_btn, alignment=Qt.AlignTop)

        close_btn = QPushButton("✕")
        close_btn.setFixedSize(24, 24)
        close_btn.setCursor(Qt.PointingHandCursor)
        close_btn.clicked.connect(self._close_update_banner)
        row.addWidget(close_btn, alignment=Qt.AlignTop)

        self._update_banner         = banner
        self._banner_lbl            = lbl
        self._banner_dl_btn         = dl_btn
        self._banner_close_btn      = close_btn

        # Insérer après la tab_bar (index 2 dans le layout)
        self._center_layout.insertWidget(2, banner)

        self._retranslate_banner()

        # Langue à la volée
        from modules.qt.language_signal import language_signal
        self._banner_lang_handler = lambda _: self._retranslate_banner()
        language_signal.changed.connect(self._banner_lang_handler)

    def _retranslate_banner(self) -> None:
        """Met à jour thème, police et textes du bandeau."""
        if self._update_banner is None:
            return
        from modules.qt.localization import _
        from modules.qt.state import get_current_theme
        from modules.qt.font_manager_qt import get_current_font as _gcf

        theme  = get_current_theme()
        font   = _gcf(10)
        latest = self._update_banner_latest
        title  = getattr(self, "_update_banner_title", "")

        # Couleurs : vert foncé en mode clair, vert plus doux en mode sombre
        dark = getattr(self._state, "dark_mode", False)
        bg_color  = "#1a5c1a" if dark else "#2a7a2a"
        txt_color = "#ffffff"
        btn_bg    = "#ffffff" if not dark else "#e0ffe0"
        btn_fg    = "#1a5c1a" if dark else "#2a7a2a"
        btn_hover = "#ccffcc"

        self._update_banner.setStyleSheet(
            f"QWidget {{ background: {bg_color}; }}"
        )
        self._banner_lbl.setFont(font)
        self._banner_lbl.setStyleSheet(f"color: {txt_color}; background: transparent;")
        headline = _("updates.banner_message").replace("{latest}", latest)
        if title:
            self._banner_lbl.setText(f"{headline}\n{title}")
        else:
            self._banner_lbl.setText(headline)

        self._banner_dl_btn.setFont(font)
        self._banner_dl_btn.setText(_("updates.download"))
        self._banner_dl_btn.setStyleSheet(
            f"QPushButton {{ background: {btn_bg}; color: {btn_fg}; border: none; "
            f"padding: 3px 12px; border-radius: 3px; }}"
            f"QPushButton:hover {{ background: {btn_hover}; }}"
        )

        self._banner_close_btn.setFont(font)
        self._banner_close_btn.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {txt_color}; border: none; }}"
            f"QPushButton:hover {{ background: rgba(255,255,255,40); border-radius: 3px; }}"
        )

    def _close_update_banner(self) -> None:
        if self._update_banner is None:
            return
        from modules.qt.language_signal import language_signal
        try:
            language_signal.changed.disconnect(self._banner_lang_handler)
        except (RuntimeError, AttributeError):
            pass
        self._update_banner.deleteLater()
        self._update_banner = None

    # ──────────────────────────────────────────────────────────────────────────
    # Méthodes déléguées à MainWindow (globales)
    # ──────────────────────────────────────────────────────────────────────────

    def _get_config(self):
        return get_config_manager()

    def isFullScreen(self) -> bool:
        """Délègue à la MainWindow — le plein écran est global."""
        return self._main_window.isFullScreen()

    def close(self):
        """Délègue la fermeture de fenêtre à MainWindow."""
        self._main_window.close()

    # ──────────────────────────────────────────────────────────────────────────
    # Callbacks menubar
    # ──────────────────────────────────────────────────────────────────────────

    def _build_menubar_callbacks(self) -> dict:
        from modules.qt import state as _state_module
        raw = _build_menubar_callbacks_module(self)
        # Wrapper : chaque callable redirige le singleton vers self._state
        # avant exécution, et le restaure après.
        panel_state = self._state
        mw = self._main_window
        def _wrap(fn, blocked_while_busy=False, blocked_in_subfolder=False):
            def _blocked():
                return ((blocked_while_busy and panel_state.operation_running())
                        or (blocked_in_subfolder
                            and bool(getattr(panel_state, "current_directory", ""))))

            def _wrapped(*a, **kw):
                # Commande qui modifie ou enregistre le document : sans effet
                # pendant une opération en arrière-plan sur ce document.
                # Commande sur la BD : sans effet dans un sous-dossier.
                if _blocked():
                    return None
                _prev = _state_module.state
                _active_before = getattr(mw, "_active_panel", None)
                _state_module.state = panel_state
                try:
                    return fn(*a, **kw)
                finally:
                    try:
                        valid_states = [p._state for p in mw._all_panels()]
                    except AttributeError:
                        valid_states = [panel_state]
                    _active_after = getattr(mw, "_active_panel", None)
                    _state_module.state = _state_module.resolve_state_after_wrapped_call(
                        prev=_prev,
                        panel_state=panel_state,
                        active_before=getattr(_active_before, "_state", None),
                        active_after=getattr(_active_after, "_state", None),
                        valid_states=valid_states,
                    )
            if blocked_while_busy or blocked_in_subfolder:
                # Lu par les menus (menubar_qt._add_action, context_menus_qt
                # _GuardedMenu) et la colonne d'icônes pour griser la commande.
                _wrapped.mv_blocked = _blocked
            return _wrapped
        wrapped = {k: (_wrap(v, k in BUSY_BLOCKED_COMMANDS, k in SUBFOLDER_BLOCKED_COMMANDS)
                       if callable(v) else v)
                   for k, v in raw.items()}
        # State explicite du panneau propriétaire de ces callbacks — à préférer au
        # singleton _state_module.state (voir commentaire du wrapper ci-dessus :
        # ce dernier n'est correct que de façon synchrone, jamais dans un callback
        # Qt asynchrone comme menu.aboutToShow).
        wrapped["state"] = panel_state
        # Injecte la version disponible si une mise à jour a été détectée
        latest = getattr(self._main_window, "_update_latest", None)
        if latest:
            wrapped["_update_latest"] = latest
        return wrapped

    # ──────────────────────────────────────────────────────────────────────────
    # Opérations fichier
    # ──────────────────────────────────────────────────────────────────────────

    def _file_op_callbacks(self) -> dict:
        return {
            "render_mosaic":               self._canvas.render_mosaic,
            "save_state":                  self.save_state,
            "update_button_text":          self._update_save_button,
            "update_tabs":                 self._refresh_tabs,
            "update_window_title":         self._refresh_title,
            "renumber_for_save":           self._renumber_for_save,
            "get_mosaicview_temp_dir":     self._get_temp_dir,
            "on_file_saved":               self._on_file_saved,
            "state":                       self._state,
        }

    def _on_file_saved(self, filepath: str):
        lib = getattr(self, '_library_window', None)
        if lib is None:
            return
        try:
            db = lib._db
            if db is None or db is not getattr(self, '_library_db', None):
                return
            db.reindex_files([filepath])
            fresh_row = db.get_by_filepath(filepath)
            if not fresh_row:
                return
            comic_id = fresh_row['id']
            from modules.qt.library_window import _ALL_COLUMNS
            from PySide6.QtCore import Qt
            key_map = {f: k for k, f in _ALL_COLUMNS}
            visible = [(key_map[f], f) for f in lib._visible_cols if f in key_map]

            # Met à jour _main_rows
            for i, r in enumerate(lib._main_rows):
                if r['id'] == comic_id:
                    lib._main_rows[i] = fresh_row
                    break

            def _update_tbl(tbl):
                hdr = tbl.horizontalHeader()
                sort_col = hdr.sortIndicatorSection()
                sort_order = hdr.sortIndicatorOrder()
                tbl.setSortingEnabled(False)
                for row_idx in range(tbl.rowCount()):
                    item0 = tbl.item(row_idx, 0)
                    if item0 and item0.data(Qt.UserRole) == comic_id:
                        for c, (_k, col) in enumerate(visible):
                            val = fresh_row[col] if col in fresh_row.keys() else None
                            tbl.setItem(row_idx, c, lib._make_cell_item(col, val, comic_id))
                        break
                tbl.setSortingEnabled(True)
                tbl.sortByColumn(sort_col, sort_order)

            _update_tbl(lib._table)
            if lib._filter_active:
                for i, r in enumerate(lib._rows):
                    if r['id'] == comic_id:
                        lib._rows[i] = fresh_row
                        break
                _update_tbl(lib._filter_table)
        except Exception:
            pass  # repli : la Bibliothèque garde les anciennes valeurs jusqu'au prochain scan

    def _safe_delete_file(self, filepath: str):
        """Met `filepath` à la Corbeille (utils.send_to_trash)."""
        from modules.qt.utils import send_to_trash
        send_to_trash(filepath)

    def _get_temp_dir(self) -> str:
        from modules.qt.temp_files import get_mosaicview_temp_dir
        return get_mosaicview_temp_dir()

    def _update_save_button(self):
        pass

    def _refresh_tabs(self):
        if hasattr(self, "_tab_bar"):
            self._tab_bar.update(close_callback=self._close_file, state=self._state)
            # Images arrivées ou retirées sans fichier : « BD sans titre »
            # apparaît ou disparaît aussi au-dessus du panneau
            self._refresh_title()

    def _save_as_cbz(self):
        _qt_save_as_cbz(self, self._canvas, self._file_op_callbacks())

    def _save_selection_as_cbz(self):
        _qt_save_selection_as_cbz(self, self._file_op_callbacks(), self._canvas)

    def _save_selection_to_folder(self):
        _qt_save_selection_to_folder(self, self._file_op_callbacks())

    def _create_cbz_from_images(self, on_complete=None):
        # Branchée directement sur QAction.triggered (menus), cette méthode reçoit
        # le booléen `checked` à la place d'on_complete.
        if not callable(on_complete):
            on_complete = None
        _qt_create_cbz_from_images(self, self._canvas, self._file_op_callbacks(),
                                   on_complete=on_complete)

    def _apply_new_names(self, skip_render=False, on_complete=None):
        def _after(success):
            if not skip_render:
                self._canvas.render_mosaic()
            if on_complete is not None:
                on_complete(success)
        _qt_apply_new_names(self, self._canvas, self._file_op_callbacks(), on_complete=_after)

    # ──────────────────────────────────────────────────────────────────────────
    # Conversions par lot (batch)
    # ──────────────────────────────────────────────────────────────────────────

    def _get_batch_callbacks(self) -> dict:
        from modules.qt.archive_loader import _natural_sort_key
        from modules.qt.entries import create_centered_thumbnail
        from modules.qt import renumbering as _renumbering_module
        return {
            "natural_sort_key":          lambda s: _natural_sort_key(s),
            "create_centered_thumbnail": create_centered_thumbnail,
            "get_mosaicview_temp_dir":   self._get_temp_dir,
            "compute_auto_multipliers":  _renumbering_module.compute_auto_multipliers,
            "generate_auto_filenames":   _renumbering_module.generate_auto_filenames,
            "state":                     self._state,
        }

    def _batch_convert_all_to_cbz(self):
        _qt_batch_all(self, self._get_batch_callbacks())

    def _batch_convert_cbr_to_cbz(self):
        _qt_batch_cbr(self, self._get_batch_callbacks())

    def _batch_convert_cb7_to_cbz(self):
        _qt_batch_cb7(self, self._get_batch_callbacks())

    def _batch_convert_cbt_to_cbz(self):
        _qt_batch_cbt(self, self._get_batch_callbacks())

    def _batch_convert_djvu_to_cbz(self):
        _qt_batch_djvu(self, self._get_batch_callbacks())

    def _batch_convert_pdf_to_cbz(self):
        _qt_batch_pdf(self, self._get_batch_callbacks())

    def _batch_convert_img_to_cbz(self):
        _qt_batch_img(self, self._get_batch_callbacks())

    def _batch_check_extensions(self):
        _qt_batch_extensions(self, self._get_batch_callbacks())

    def _batch_recompress_cbz(self):
        _qt_batch_recompress(self, self._get_batch_callbacks())

    def _batch_clean_comics(self):
        from modules.qt.batch_clean_qt import batch_clean_comics
        batch_clean_comics(self, self._get_batch_callbacks())

    def _batch_resize_pages(self):
        from modules.qt.batch_page_size_qt import batch_resize_pages
        batch_resize_pages(self, self._get_batch_callbacks())

    def _batch_compress_pages(self):
        from modules.qt.batch_page_weight_qt import batch_compress_pages
        batch_compress_pages(self, self._get_batch_callbacks())

    def _batch_remove_tags(self):
        from modules.qt.batch_page_tags_qt import batch_remove_tags
        batch_remove_tags(self, self._get_batch_callbacks())

    def _batch_metadata(self):
        ask_directory(self, "dialogs.batch_metadata.select_directory_title",
                      get_config_manager().get('last_open_dir', ""),
                      lambda directory: self._batch_metadata_in(directory) if directory else None)

    def _batch_metadata_in(self, directory):
        """Suite de _batch_metadata, une fois le dossier choisi."""
        from modules.qt.config_manager import get_config_manager
        from modules.qt.localization import _
        cfg = get_config_manager()
        cfg.set('last_open_dir', directory)
        import os
        from modules.qt.archive_loader import _natural_sort_key
        from modules.qt.utils import walk_without_links
        files = []
        for dirpath, _subdirs, filenames in walk_without_links(directory):
            for fn in filenames:
                if fn.lower().endswith(('.cbz', '.cbr', '.cb7', '.cbt', '.pdf')):
                    files.append(os.path.join(dirpath, fn))
        files.sort(key=lambda f: _natural_sort_key(os.path.basename(f).lower()))
        if not files:
            from modules.qt.dialogs_qt import ErrorDialog
            ErrorDialog(self,
                "dialogs.batch_metadata.no_files_title",
                lambda d=directory: _("dialogs.batch_metadata.no_files_message").format(directory=d)).show_nonmodal()
            return
        from modules.qt.batch_metadata_dialog_qt import show_batch_metadata_dialog
        from modules.qt.batch_dialogs_qt import count_ignored_files
        show_batch_metadata_dialog(self, files, [directory], self._get_batch_callbacks(),
                                   ignored_count=count_ignored_files([directory], files))

    # ──────────────────────────────────────────────────────────────────────────
    # Langue / thème / police — délégués à MainWindow (globaux)
    # ──────────────────────────────────────────────────────────────────────────

    def _on_language_change(self, lang_code: str):
        self._main_window._on_language_change(lang_code)

    def _toggle_theme(self):
        self._main_window._toggle_theme()

    def _toggle_fullscreen(self):
        self._main_window._toggle_fullscreen()

    def _toggle_split_ui(self):
        self._main_window._toggle_split_ui()

    @property
    def _split_active(self):
        return getattr(self._main_window, "_split_active", False)

    def _decrease_font_size(self):
        self._main_window._decrease_font_size()

    def _increase_font_size(self):
        self._main_window._increase_font_size()

    def _reload_ui_fonts(self):
        """Reconstruit la menubar et re-render le canvas après changement de police."""
        build_menubar(self, self._build_menubar_callbacks(), self._menubar)
        self._canvas.render_mosaic()
        if hasattr(self._canvas, "_overlay_tip"):
            self._canvas._overlay_tip.update_font()
        if hasattr(self, "_icon_toolbar") and hasattr(self._icon_toolbar, "_overlay_tip"):
            self._icon_toolbar._overlay_tip.update_font()
        if hasattr(self, "_status_bar") and hasattr(self._status_bar, "_overlay_tip"):
            self._status_bar._overlay_tip.update_font()
        self._metadata_tab.apply_theme()

    def apply_separator_theme(self):
        from modules.qt.state import state
        dark = state.dark_mode if state and hasattr(state, "dark_mode") else False
        line = "#444444" if dark else "#d0d0d0"
        self._status_separator.setStyleSheet(f"background: {line};")
        self._tabbar_separator.setStyleSheet(f"background: {line};")

    def _reset_to_defaults(self):
        self._main_window._reset_to_defaults()

    def _prewarm_library(self):
        from modules.qt.library_window import open_library_window
        open_library_window(parent_panel=self, prewarm=True)

    def _open_library(self):
        from modules.qt.library_window import open_library_window
        open_library_window(parent_panel=self)

    def _open_library_db(self, filepath: str):
        from modules.qt.library_window import open_library_window, _library_window
        open_library_window(parent_panel=self)
        from modules.qt.library_window import _library_window as lib_win
        if lib_win is not None:
            lib_win._action_open_db(filepath=filepath)

    def _show_user_guide(self):
        self._main_window._show_user_guide(self)

    def _show_license_dialog(self):
        self._main_window._show_license_dialog()

    def _show_changelog(self):
        self._main_window._show_changelog(self)

    def _show_full_gpl_license(self):
        self._main_window._show_full_gpl_license()

    def _show_full_unrar_license(self):
        self._main_window._show_full_unrar_license()

    def _show_full_7zip_license(self):
        self._main_window._show_full_7zip_license()

    def _show_full_miniz_license(self):
        self._main_window._show_full_miniz_license()

    def _show_full_djvu_rs_license(self):
        self._main_window._show_full_djvu_rs_license()

    def _show_full_piqad_license(self):
        self._main_window._show_full_piqad_license()

    def _show_full_tengwar_license(self):
        self._main_window._show_full_tengwar_license()

    def _show_donation_dialog(self):
        self._main_window._show_donation_dialog()

    def _show_distillat_dialog(self):
        self._main_window._show_distillat_dialog()

    def _export_piqad_font(self):
        self._main_window._export_piqad_font()

    def _export_tengwar_fonts(self):
        self._main_window._export_tengwar_fonts()

    def _save_all_icons(self):
        self._main_window._save_all_icons()

    def _copy_mail_address(self):
        self._main_window._copy_mail_address()

    # ──────────────────────────────────────────────────────────────────────────
    # Onglets
    # ──────────────────────────────────────────────────────────────────────────

    def _on_tab_changed(self, tab: str):
        if tab == "mosaic":
            self._content_stack.setCurrentIndex(0)
            if self._canvas._items:
                self._canvas.setFocus()
                if self._canvas._focused_idx is None:
                    self._canvas._set_focus(0)
                    self._canvas._scroll_to(self._canvas._items[0])
        elif tab == "info":
            self._content_stack.setCurrentIndex(1)
            if not self._metadata_tab._field_widgets and not self._metadata_tab._toggle_btn:
                QTimer.singleShot(0, self._metadata_tab.refresh)
            self._metadata_tab.setFocus()

    def _update_tabs(self):
        self._tab_bar.update(close_callback=self._close_file, state=self._state)
        # Même texte que l'onglet au-dessus du panneau (voir _refresh_tabs)
        self._refresh_title()

    def _sync_comic_metadata(self) -> bool:
        """Métadonnées alignées sur le ComicInfo.xml du document
        (comic_info.sync_comic_metadata : fichier arrivé, retiré, ou renommé
        en ComicInfo.xml ou depuis ce nom) ; si elles changent, onglet
        Métadonnées reconstruit et barre d'onglets mise à jour. Retourne True
        dans ce cas."""
        from modules.qt.comic_info import sync_comic_metadata
        if not sync_comic_metadata(self._state):
            return False
        self._metadata_tab.refresh()
        self._update_tabs()
        return True

    def _sync_tabs_with_document(self):
        """Après chaque reconstruction de la mosaïque et chaque renommage d'un
        fichier (status_changed) : métadonnées alignées sur le ComicInfo.xml du
        document (_sync_comic_metadata), puis la barre
        d'onglets n'est reconstruite que si un onglet doit apparaître ou
        disparaître — onglet mosaïque dès qu'il y a un document (fichier ouvert
        ou images, « BD sans titre » sans fichier), onglet Métadonnées s'il y a
        des métadonnées, un ComicInfo.xml illisible ou un ComicBookInfo dans le
        commentaire de l'archive (comic_info.shows_metadata_tab).
        Couvre les changements de contenu qui ne rafraîchissent
        pas la barre eux-mêmes (images déposées, toutes les pages retirées…)."""
        if self._sync_comic_metadata():
            return
        st = self._state
        tab_bar = self._tab_bar
        wants_mosaic = bool(st.current_file or st.images_data)
        from modules.qt.comic_info import shows_metadata_tab
        wants_metadata = shows_metadata_tab(st)
        if ((tab_bar._btn_mosaic is not None) != wants_mosaic
                or (tab_bar._btn_metadata is not None) != wants_metadata):
            self._update_tabs()

    # ──────────────────────────────────────────────────────────────────────────
    # Ouverture / fermeture de fichier
    # ──────────────────────────────────────────────────────────────────────────

    def _open_file_dialog(self):
        # Ctrl+O : un fichier ouvert dans un document ouvert y est ajouté
        # (BUSY_BLOCKED_COMMANDS).
        if self._state.operation_running():
            return
        cfg = get_config_manager()
        st  = self._state
        if st.current_file:
            initial_dir = os.path.dirname(os.path.abspath(st.current_file))
        else:
            initial_dir = cfg.get('last_open_dir', "")
        from modules.qt.archive_names import COMIC_EXTS
        generation = st.doc_generation

        def _on_chosen(paths):
            if not paths:
                return
            cfg.set('last_open_dir', os.path.dirname(os.path.abspath(paths[0])))
            # Réponse différée de la fenêtre de choix : un autre comic a pu
            # être ouvert dans le panneau pendant le choix. Les fichiers
            # visaient le document d'avant : ils ne s'ajoutent pas à celui-là.
            # Panneau vidé entre-temps : ils y sont ouverts, comme demandé.
            if st.doc_generation != generation and (st.current_file or st.images_data):
                return
            # Une opération a pu démarrer sur le document pendant le choix :
            # les fichiers s'y ajoutent alors à sa fin
            st.run_when_idle(lambda: self._load_files(paths))

        ask_open_files(
            self, "dialogs.open_file.title", initial_dir,
            [file_filter_text("dialogs.open_file.filter_archives",
                              *(f"*{ext}" for ext in COMIC_EXTS + (".pdf",))),
             file_filter_text("dialogs.open_file.filter_all", "*")],
            _on_chosen)

    def _start_image_load(self, files: list, already_open: bool, image_exts: tuple, st,
                           existing_names: set = None, paste_sources: dict = None):
        from modules.qt.archive_loader import _natural_sort_key
        from modules.qt.canvas_overlay_qt import show_canvas_text as _show_ct, hide_canvas_text as _hide_ct
        from modules.qt.web_import_qt import _show_cancel_item

        # Un chargement tourne déjà : celui-ci attend sa fin
        # (_start_next_image_load). L'annuler ferait disparaître ses images sans
        # message. Les noms déjà pris sont relus au démarrage : les images du
        # chargement en cours n'y sont pas encore.
        if self._image_worker is not None:
            self._queued_image_loads.append(
                (st.doc_generation, list(files), existing_names is not None))
            return

        first_image_dir = os.path.dirname(os.path.abspath(files[0])) if not st.images_data else None

        def _show(pct):
            if self._image_worker is None:
                return
            _show_ct(self._canvas, _("labels.loading", percent=pct), self._image_overlay_holder)
            main_item = self._image_overlay_holder[0]
            from shiboken6 import isValid
            offset_y = 40
            _show_cancel_item(self._canvas, f"[ {_('buttons.cancel')} ]",
                              self._image_cancel_holder, _cancel,
                              anchor_lbl=self._image_overlay_holder[0])

        def _hide():
            self._canvas.release_empty_hint(_IMAGE_LOAD_HINT)
            _hide_ct(self._canvas, self._image_overlay_holder)
            _hide_ct(self._canvas, self._image_cancel_holder)

        def _cancel():
            if self._image_worker is None:
                return
            self._image_worker._cancelled.set()
            self._image_worker = None
            # Annuler renonce aussi aux images en attente
            self._queued_image_loads.clear()
            _hide()
            self._canvas.render_mosaic()

        paste_sources = paste_sources or {}
        worker = _ImageLoadWorker(files, already_open, image_exts, existing_names=existing_names,
                                  source_folders={path: folder for path, (_token, folder)
                                                  in paste_sources.items()})
        self._image_worker = worker
        doc_generation = st.doc_generation
        # Pages lues comptées dans la mémoire du panneau avant d'arriver dans
        # le document ; retirées par _cleanup, appelée par chaque signal de fin
        from modules.qt.memory_usage import reading_finished, reading_started
        reading_started(st, worker.pages_read)

        def on_progress(pct):
            _show(pct)

        def on_finished(new_entries):
            # Résultat obsolète : chargement annulé (Annuler pendant le dernier
            # fichier : finished est émis au lieu de cancelled), remplacé par un
            # autre chargement d'images, ou document fermé/remplacé entre-temps.
            if self._image_worker is not worker:
                return
            self._image_worker = None
            _hide()
            if st.doc_generation != doc_generation:
                self._start_next_image_load()
                return
            # Opération en cours sur le document (rotation…) : les images sont
            # ajoutées à sa fin, sinon son annulation les effacerait.
            st.run_when_idle(lambda: _append_loaded(new_entries))
            # Fichiers ou pages non chargés : jamais ignorés en silence. Texte
            # recalculé à chaque affichage (changement de langue).
            if worker.errors:
                from modules.qt.archive_loader import _MessageDialog
                load_errors = list(worker.errors[:20])
                _MessageDialog(self, "messages.warnings.files_ignored.title",
                               lambda: "\n".join(_image_load_error_text(err) for err in load_errors)
                               ).show_nonmodal()

        def _append_loaded(new_entries):
            if new_entries:
                if first_image_dir and not st.images_data:
                    st.first_image_dir = first_image_dir
                from modules.qt.comic_info import name_incoming_comic_infos
                from modules.qt.undo_redo import save_state_data
                # Point d'historique avant l'ajout à un document qui a déjà des
                # pages (sans effet si rien n'a changé depuis le dernier). Pas
                # pour des images ouvertes dans un panneau vide : Annuler
                # viderait le panneau.
                if st.images_data:
                    save_state_data(st)
                name_incoming_comic_infos(new_entries, st.images_data)
                # Copie collée d'une page encore dans le document : juste après
                # sa source et ses copies précédentes. Les autres à la fin,
                # rangées entre elles par nom. L'ordre du document, qui peut
                # différer de celui des noms, ne change pas. Source cherchée
                # par son jeton : supprimée ou coupée depuis, la copie va à la fin.
                from modules.qt.paste_placement import place_pasted_pages
                # Marque du worker retirée de chaque page avant le point
                # d'historique : elle n'entre ni dans l'historique ni dans le fichier
                place_pasted_pages(
                    st.images_data, new_entries,
                    lambda e: paste_sources.get(e.pop("_pasted_from", None), (None,))[0],
                    _natural_sort_key)
                st.modified = True
                st.selected_indices.clear()
                from modules.qt.comic_info import sync_pages_in_xml_data
                sync_pages_in_xml_data(st)
                save_state_data(st)
            self._canvas.render_mosaic()
            self._on_loading_finished()
            self._start_next_image_load()

        def on_cancelled():
            # Un worker remplacé par un chargement plus récent ne doit pas
            # effacer l'overlay ni la référence de ce dernier.
            if self._image_worker is not worker:
                return
            self._image_worker = None
            _hide()
            self._canvas.render_mosaic()
            self._start_next_image_load()

        def _cleanup():
            from modules.qt.utils import dispose_qthread
            reading_finished(st, worker.pages_read)
            dispose_qthread(worker)

        worker.progress.connect(on_progress)
        worker.finished.connect(on_finished)
        worker.cancelled.connect(on_cancelled)
        worker.finished.connect(lambda _: _cleanup())
        worker.cancelled.connect(_cleanup)

        self._canvas.hold_empty_hint(_IMAGE_LOAD_HINT)
        # Effacer le texte d'accueil qui est déjà dans la scène
        for it in self._canvas._empty_items:
            from shiboken6 import isValid
            if isValid(it) and it.scene() is self._canvas.scene():
                self._canvas.scene().removeItem(it)
        self._canvas._empty_items.clear()
        _show(0)
        worker.start()

    def _start_next_image_load(self):
        """Lance le chargement d'images suivant, une fois le précédent terminé.
        Abandonné si son document a été fermé ou remplacé entre-temps."""
        if self._image_worker is not None or not self._queued_image_loads:
            return
        doc_generation, paths, rename = self._queued_image_loads.pop(0)
        if doc_generation != self._state.doc_generation:
            self._start_next_image_load()
            return
        self._state.run_when_idle(
            lambda: self._load_files(paths, rename_collisions_as_copy=rename))

    def _render_mosaic_invalidating(self):
        from modules.qt.mosaic_canvas import invalidate_pixmap_cache
        invalidate_pixmap_cache(self._state)
        self._canvas.render_mosaic()

    def _file_close_args(self) -> dict:
        return dict(
            canvas=self._canvas,
            create_cbz_cb=self._create_cbz_from_images,
            apply_new_names_cb=lambda on_complete=None: self._apply_new_names(skip_render=True, on_complete=on_complete),
            refresh_title=self._refresh_title,
            refresh_toolbar=self._refresh_toolbar_states,
            refresh_tabs=lambda: (self._content_stack.setCurrentIndex(0), self._update_tabs(), self._close_bookmark_popup(), self._close_comic_child_dialogs()),
            refresh_status=self._update_status_bar,
            refresh_menubar=self._rebuild_menubar,
        )

    def _rebuild_menubar(self):
        build_menubar(self, self._build_menubar_callbacks(), self._menubar)

    def _close_file(self):
        from modules.qt.file_close_qt import close_file
        close_file(self, state=self._state, **self._file_close_args())

    def _replacing_load_in_progress(self) -> bool:
        """Chargement d'archive ou de PDF en cours dans ce panneau (y compris
        l'étape du dialogue DPI d'un PDF). Sa fin REMPLACE images_data : tout
        ajout fait entre-temps (fusion, images) serait perdu."""
        return (self._loader._worker is not None
                or self._pdf_loader._worker is not None
                or self._pdf_loader._process is not None)

    def _files_in_use(self):
        """Fichiers que ce panneau utilise ou va lire : son comic, les
        archives d'un chargement en cours, les fichiers en attente (déposés
        pendant un chargement, images en file, PDF à ajouter) et les archives
        d'où une page illisible serait relue (copie dans le presse-papiers).
        Lu par la fenêtre de choix de fichier (file_picker_qt), qui refuse de
        les renommer ou de les mettre à la Corbeille. Les archives et PDF en
        cours d'ajout sont inscrits à part (files_in_use)."""
        st = self._state
        files = [st.current_file] if st.current_file else []
        if self._loader._worker is not None:
            files += self._loader._worker._filepaths
        if self._image_worker is not None:
            files += self._image_worker._files
        for _generation, paths, _options in self._pending_load_paths + self._queued_image_loads:
            files += paths
        files += [path for _generation, path in self._pdf_merge_queue]
        files += [entry["unread_member"]["path"] for entry in st.images_data
                  if entry.get("unread_member")]
        return files

    def _run_pending_loads(self):
        """Traite les fichiers mis en attente par _load_files pendant un
        chargement, une fois celui-ci terminé (fin normale, échec ou annulation).
        Chargement réussi : ils sont fusionnés dans le document chargé. Échec ou
        annulation : le panneau est resté vide, ils y sont ouverts — abandonnés,
        ils disparaîtraient sans que rien ne le signale. Abandonnés seulement si
        le document a été fermé entre-temps (doc_generation, et force_close_file
        vide la file) : l'utilisateur a renoncé à ce document."""
        if not self._pending_load_paths or self._replacing_load_in_progress():
            return
        pending, self._pending_load_paths = self._pending_load_paths, []
        # Tri fait avant tout chargement : le premier lot peut en lancer un
        # nouveau (panneau vide), qui change doc_generation ; les lots suivants
        # sont alors remis en attente par _load_files pour ce nouveau document.
        generation = self._state.doc_generation
        for doc_generation, paths, kwargs in [p for p in pending if p[0] == generation]:
            self._load_files(paths, **kwargs)

    def _shutdown_loading_on_close(self):
        """Appelé par force_close_file (canvas._archive_shutdown_callback) :
        arrête les chargements de ce panneau avant que son état soit vidé."""
        self._pending_load_paths = []
        # PDF en attente d'ajout : oubliés avant la fermeture de la question de
        # qualité affichée, dont le refus passerait sinon au PDF suivant. La fin
        # de l'ajout en cours n'enchaîne plus rien (_merge_next_pdf, jeton).
        self._pdf_merge_queue = []
        self._pdf_merge_current = None
        self._loader.shutdown()
        self._stop_image_load()

    def _stop_image_load(self):
        """Arrête le chargement d'images isolées en cours dans ce panneau et
        masque son texte de progression. Retourne la liste de ses fichiers et
        de ceux en attente, ou None si aucun chargement d'images ne tournait."""
        worker = self._image_worker
        if worker is None:
            return None
        worker._cancelled.set()
        self._image_worker = None
        from modules.qt.canvas_overlay_qt import hide_canvas_text as _hide_ct
        self._canvas.release_empty_hint(_IMAGE_LOAD_HINT)
        _hide_ct(self._canvas, self._image_overlay_holder)
        _hide_ct(self._canvas, self._image_cancel_holder)
        files = list(worker._files)
        for _generation, paths, _rename in self._queued_image_loads:
            files.extend(paths)
        self._queued_image_loads.clear()
        return files

    def _start_replacing_load(self, start):
        """Ouvre une archive ou un PDF dans le panneau vide (`start` lance le
        chargement, qui incrémente doc_generation). Un chargement d'images
        déposées juste avant, encore en cours, verrait son résultat abandonné
        (document remplacé) et son texte de progression resterait affiché :
        il est arrêté, et ses fichiers sont remis en attente pour être ajoutés
        au comic une fois celui-ci chargé (_run_pending_loads)."""
        interrupted = self._stop_image_load()
        start()
        if interrupted:
            self._pending_load_paths.append(
                (self._state.doc_generation, interrupted,
                 {"from_drop": False, "rename_collisions_as_copy": False}))

    def _load_files(self, paths: list, from_drop: bool = False, rename_collisions_as_copy: bool = False):
        # Fichiers de tags : proposés à la fenêtre des tags, jamais ajoutés au
        # document, même occupé
        from modules.qt.page_tags import TAGS_EXT
        tag_files = [p for p in paths if p.lower().endswith(TAGS_EXT)]
        if tag_files:
            from modules.qt.page_tags_qt import TagSource, show_page_tags_window
            show_page_tags_window(self, [TagSource(os.path.basename(p), path=p)
                                         for p in tag_files])
            paths = [p for p in paths if p not in tag_files]
            if not paths:
                return
        # Dépôt, ouverture ou collage de fichiers dans un document en cours de
        # traitement : refusé (BUSY_BLOCKED_COMMANDS).
        if self._state.operation_running():
            return
        if self._replacing_load_in_progress():
            self._pending_load_paths.append(
                (self._state.doc_generation, list(paths),
                 {"from_drop": from_drop, "rename_collisions_as_copy": rename_collisions_as_copy}))
            return
        self._pending_load_paths = []
        from modules.qt.archive_loader import _natural_sort_key

        from modules.qt.archive_names import ANNEX_EXTS, COMIC_EXTS, IMAGE_EXTS

        st = self._state
        already_open = st.current_file is not None or bool(st.images_data)
        from modules.qt.error_log import record_action, describe_paths
        record_action("add" if already_open else "open", st.panel_number, name=describe_paths(paths))
        # Le lien avec la Bibliothèque (réindexation à l'enregistrement) suit
        # le document : une fusion dans un fichier ouvert depuis la
        # Bibliothèque le conserve, un nouveau document le coupe.
        if not already_open:
            self._library_window = None
            self._library_db = None

        cbz_files   = [p for p in paths if os.path.splitext(p)[1].lower() in COMIC_EXTS]
        pdf_files   = [p for p in paths if os.path.splitext(p)[1].lower() == '.pdf']
        image_files = [p for p in paths if os.path.splitext(p)[1].lower() in IMAGE_EXTS]
        annex_files = [p for p in paths if os.path.splitext(p)[1].lower() in ANNEX_EXTS]
        other_files = [p for p in paths if p not in cbz_files and p not in pdf_files
                       and p not in image_files and p not in annex_files]

        if other_files:
            names = "\n".join(os.path.basename(p) for p in other_files)
            _WarnDialog(
                self,
                "messages.errors.unsupported_files.title",
                "messages.errors.unsupported_files.message",
                message_kwargs={"files": names},
            ).show_nonmodal()

        pdf_sorted = sorted(pdf_files, key=lambda f: _natural_sort_key(os.path.basename(f)))
        cbz_sorted = sorted(cbz_files, key=lambda f: _natural_sort_key(os.path.basename(f)))
        if already_open:
            for fp in cbz_sorted:
                self._import_merge_archive(fp)
            self._merge_pdfs(pdf_sorted)
        elif pdf_sorted:
            reset_history(st)
            st.current_file = pdf_sorted[0]
            st.zip_compression_state = None
            self._refresh_tabs()
            self._start_replacing_load(lambda: self._pdf_loader.load(pdf_sorted[0]))
            # Les autres s'ajoutent au PDF une fois chargé (_run_pending_loads)
            others = pdf_sorted[1:] + cbz_sorted
            if others:
                self._pending_load_paths.append(
                    (st.doc_generation, others,
                     {"from_drop": from_drop, "rename_collisions_as_copy": False}))
        elif cbz_sorted:
            reset_history(st)
            st.current_file = cbz_sorted[0]
            self._start_replacing_load(lambda: self._loader.load(cbz_sorted))

        if image_files or annex_files:
            existing_names = None
            paste_sources = None
            if rename_collisions_as_copy:
                existing_names = {e["orig_name"] for e in st.images_data}
                paste_sources = self._pasted_page_sources(image_files + annex_files)
            self._start_image_load(image_files + annex_files, already_open, IMAGE_EXTS, st,
                                    existing_names=existing_names,
                                    paste_sources=paste_sources)

    def _pasted_page_sources(self, paths):
        """Fichiers collés qui sont la copie d'une page encore présente dans ce
        document (copiée par MosaicView, clipboard_qt.copied_page_token) :
        {chemin: (jeton de la page source, dossier de la source dans l'archive)}.
        Relevé au collage, sur le thread Qt : le worker ne lit pas le document.
        Un ComicInfo.xml collé n'y est jamais : il suit sa propre règle de
        nommage (comic_info.name_incoming_comic_infos), à la fin du document."""
        from modules.qt.clipboard_qt import copied_page_token
        from modules.qt.comic_info import is_comic_info_name
        from modules.qt.paste_placement import index_of_page, page_folder
        images_data = self._state.images_data
        sources = {}
        for path in paths:
            if is_comic_info_name(os.path.basename(path)):
                continue
            token = copied_page_token(path)
            idx = index_of_page(images_data, token)
            if idx is not None:
                sources[path] = (token, page_folder(images_data[idx].get("orig_name", "")))
        return sources

    def _merge_pdfs(self, paths: list):
        """Ajoute ces PDF au document ouvert, l'un après l'autre : la question
        de résolution d'un PDF n'est posée qu'une fois l'ajout du précédent
        terminé (pages ajoutées, erreur, refus de la question, Annuler), jamais
        deux conversions en même temps. La file est celle du panneau : des PDF
        déposés ou ajoutés pendant un ajout en cours, par une autre action,
        attendent leur tour derrière lui. Plus de question si le document a
        été fermé ou remplacé entre-temps."""
        generation = self._state.doc_generation
        self._pdf_merge_queue.extend((generation, path) for path in paths)
        if self._pdf_merge_current is None:
            self._merge_next_pdf()

    def _merge_next_pdf(self):
        """Lance l'ajout du premier PDF de la file qui vise encore le document
        ouvert. Chaque ajout a son jeton : la fin d'un ajout que la fermeture
        du fichier a détaché (_shutdown_loading_on_close) n'enchaîne rien, un
        autre ajout a pu démarrer depuis."""
        generation = self._state.doc_generation
        while self._pdf_merge_queue:
            doc_generation, path = self._pdf_merge_queue.pop(0)
            if doc_generation == generation:
                break
        else:
            self._pdf_merge_current = None
            return
        token = object()
        self._pdf_merge_current = token
        # PDF lu (question de qualité puis conversion) : ni renommé ni mis à
        # la Corbeille par la fenêtre de choix de fichier jusqu'à la fin de
        # son ajout, même détaché par la fermeture du fichier
        from modules.qt import files_in_use
        reading = files_in_use.hold(path)

        def _next():
            files_in_use.release(reading)
            if self._pdf_merge_current is token:
                self._pdf_merge_current = None
                self._merge_next_pdf()

        self._show_dpi_dialog_for_merge(path, _next)

    def _show_dpi_dialog_for_merge(self, filepath: str, on_done):
        """Question de qualité puis ajout de ce PDF ; on_done() une fois
        l'ajout terminé, ou tout de suite s'il n'a pas lieu."""
        from modules.qt.pdf_loading_qt import ask_pdf_merge_quality, import_and_merge_pdf

        def _on_choice(choice):
            if choice is None:
                on_done()
                return
            import_and_merge_pdf(filepath, choice.dpi, self, self._canvas, self._state,
                                 images_only=choice.images_only,
                                 join_cut_images=choice.join_cut_images,
                                 pdf_process=choice.pdf_process,
                                 total_pages=choice.total_pages, on_done=on_done)

        ask_pdf_merge_quality(self, self._canvas, filepath, self._state, _on_choice)

    def _import_merge_archive(self, filepath: str):
        from modules.qt.import_merge_qt import import_and_merge_archive
        import_and_merge_archive(filepath, self, self._canvas, self._state)

    def _open_recent_file(self, filepath: str):
        if os.path.exists(filepath):
            self._load_files([filepath])
        else:
            _recent_files_module.remove_from_recent_files(filepath)
            self._main_window._sync_recent_menus()
            _WarnDialog(
                self,
                "messages.errors.file_not_found.title",
                "messages.errors.file_not_found.message",
                message_kwargs={"path": filepath},
            ).show_nonmodal()

    def _clear_recent_files(self):
        """Efface uniquement les comics récents (menu Fichiers récents)."""
        _recent_files_module.clear_recent_files()
        self._main_window._sync_recent_menus()

    def _clear_all_recent(self):
        """Efface les comics ET les DBs récentes (bouton mode d'emploi)."""
        _recent_files_module.clear_recent_files()
        from modules.qt.recent_dbs import clear_recent_dbs as _clear_dbs
        _clear_dbs()
        from modules.qt.library_window import _library_window as _lw
        if _lw:
            _lw._update_toolbar_visibility()
        self._main_window._sync_recent_menus()
        _WarnDialog(
            self,
            "messages.info.history_cleared.title",
            "messages.info.history_cleared.message",
        ).show_nonmodal()

    def _guide_or_self(self):
        from modules.qt import user_guide_qt as _guide_mod
        for w in _guide_mod._help_windows.values():
            if w is not None and w.isVisible():
                return w
        return self

    def _show_clear_result(self, failures, success_key, failed_key):
        """Message de fin d'un effacement demandé depuis le mode d'emploi :
        succès, ou nombre d'éléments non effacés avec la première raison —
        jamais un succès annoncé alors qu'une partie est restée."""
        if failures:
            _WarnDialog(
                self._guide_or_self(),
                "help.config_clear_failed_title",
                failed_key,
                {"count": len(failures), "error": failures[0][1]},
            ).show_nonmodal()
        else:
            _WarnDialog(
                self._guide_or_self(),
                "messages.info.history_cleared.title",
                success_key,
            ).show_nonmodal()

    def _clear_temp_files_with_message(self):
        from modules.qt.temp_files import cleanup_all_temp_files
        failures = cleanup_all_temp_files()
        self._show_clear_result(failures, "help.config_temp_cleared",
                                "help.config_temp_not_cleared")

    def _clear_config_file(self):
        failures = []
        try:
            config_path = get_config_manager().get_config_file_path()
            if os.path.exists(config_path):
                self._safe_delete_file(config_path)
        except Exception as e:
            from modules.qt.error_log import log_if_unexpected
            log_if_unexpected(e)
            failures.append((".mosaicview_config.json", str(e)))
        self._show_clear_result(failures, "help.config_config_cleared",
                                "help.config_config_not_cleared")

    def _clear_clipboard_files(self):
        failures = []
        try:
            temp_dir = os.path.join(os.path.realpath(tempfile.gettempdir()), "MosaicViewTemp")
            if os.path.exists(temp_dir):
                for item in os.listdir(temp_dir):
                    if item.startswith("clipboard_"):
                        item_path = os.path.join(temp_dir, item)
                        try:
                            if os.path.isdir(item_path):
                                shutil.rmtree(item_path)
                        except Exception as e:
                            from modules.qt.error_log import log_if_unexpected
                            log_if_unexpected(e)
                            failures.append((item, str(e)))
        except Exception as e:
            from modules.qt.error_log import log_if_unexpected
            log_if_unexpected(e)
            failures.append(("MosaicViewTemp", str(e)))
        self._show_clear_result(failures, "help.config_clipboard_cleared",
                                "help.config_clipboard_not_cleared")

    def _open_temp_folder(self):
        temp_dir = os.path.join(os.path.realpath(tempfile.gettempdir()), "MosaicViewTemp")
        try:
            from modules.qt.utils import windows_program
            subprocess.Popen([windows_program("explorer.exe"), temp_dir])
        except Exception:
            pass  # sans conséquence : simple ouverture de l'Explorateur, rien n'est modifié

    def _open_config_folder(self):
        config_dir = get_config_manager().config_dir
        try:
            from modules.qt.utils import windows_program
            subprocess.Popen([windows_program("explorer.exe"), config_dir])
        except Exception:
            pass  # sans conséquence : simple ouverture de l'Explorateur, rien n'est modifié

    # ──────────────────────────────────────────────────────────────────────────
    # Renumérotation
    # ──────────────────────────────────────────────────────────────────────────

    def _has_subdirectory_structure(self) -> bool:
        """La BD a des dossiers : pages rangées dans un dossier, ou dossier de
        l'archive, même vide (un dossier vide est un dossier). Renumérotation,
        déplacement des pages, dépôt depuis l'autre panneau et création
        d'icône attendent qu'elle soit aplatie."""
        return any('/' in e.get("orig_name", "") for e in self._state.images_data)

    def _renumber_pages_auto(self):
        from modules.qt.renumbering_qt import renumber_pages_auto_qt
        if self._has_subdirectory_structure():
            self._warn_flatten_required_renumber()
            return
        # Renumérotation liée explicitement à CE panneau (state=self._state) :
        # plus de swap du state global. NON modale → status_changed émis en on_done.
        renumber_pages_auto_qt(
            self, self._render_mosaic, save_state_func=self.save_state,
            state=self._state,
            on_done=lambda: self._canvas.status_changed.emit(),
        )

    def _renumber_pages(self):
        from modules.qt.renumbering_qt import renumber_pages_qt
        if self._has_subdirectory_structure():
            self._warn_flatten_required_renumber()
            return
        renumber_pages_qt(self._render_mosaic, save_state_func=self.save_state,
                          state=self._state)
        self._canvas.status_changed.emit()

    def _renumber_for_save(self, on_done):
        """Renumérotation demandée en enregistrant (noms en double, ordre des
        pages, skill save-export), selon le mode du panneau ; désactivée, c'est
        le mode auto. on_done(True) une fois finie ou sa question fermée,
        on_done(False) si elle est impossible."""
        from modules.qt.renumbering_qt import renumber_pages_auto_qt, renumber_pages_qt
        if self._has_subdirectory_structure():
            self._warn_flatten_required_renumber()
            on_done(False)
            return

        def _finished():
            self._canvas.status_changed.emit()
            on_done(True)

        if getattr(self._state, "renumber_mode", 1) == 2:
            renumber_pages_qt(self._render_mosaic, save_state_func=self.save_state,
                              state=self._state)
            _finished()
        else:
            renumber_pages_auto_qt(self, self._render_mosaic, save_state_func=self.save_state,
                                   state=self._state, on_done=_finished)

    def _renumber_config(self):
        """Retourne l'objet config approprié (ConfigManager ou Panel2Config) selon le panneau."""
        if self._is_primary:
            return get_config_manager()
        from modules.qt.config_manager import Panel2Config
        return Panel2Config(get_config_manager())

    def _zip_compression_config(self):
        """Retourne l'objet config approprié (ConfigManager ou Panel2Config) selon le panneau,
        pour le réglage du niveau de compression ZIP par défaut."""
        if self._is_primary:
            return get_config_manager()
        from modules.qt.config_manager import Panel2Config
        return Panel2Config(get_config_manager())

    def _bookmarks_config(self):
        """Retourne l'objet config approprié (ConfigManager ou Panel2Config) selon le panneau,
        pour le mode marque-pages on/off."""
        if self._is_primary:
            return get_config_manager()
        from modules.qt.config_manager import Panel2Config
        return Panel2Config(get_config_manager())

    def _bookmarks_enabled(self) -> bool:
        return bool(self._bookmarks_config().get_bookmarks_enabled())

    def _open_zip_compression_dialog(self):
        existing = getattr(self, "_zip_compression_dialog", None)
        if existing is not None:
            try:
                existing.raise_()
                existing.activateWindow()
                return
            except RuntimeError:
                pass  # fenêtre détruite côté C++, on en recrée une
        from modules.qt.zip_compression_dialog_qt import show_zip_compression_dialog
        def _on_result(ok):
            self._zip_compression_dialog = None
            if ok:
                self._update_status_bar()
        self._zip_compression_dialog = show_zip_compression_dialog(
            self, self._zip_compression_config(), on_result=_on_result,
        )

    def _zip_indicator_clicked(self):
        """Clic gauche sur l'indicateur ZIP de la statusbar :
        - pas de fichier ouvert : ne fait rien
        - mode images seules (pas d'archive) : propose de créer un CBZ (create_cbz_from_images)
        - fichier non CBZ : propose d'enregistrer en CBZ (apply_new_names)
        - CBZ déjà STORED ET taux par défaut = 0 : ne fait rien (déjà optimal)
        - CBZ compressé, ou STORED avec taux par défaut > 0 : propose de réenregistrer
        """
        st = self._state
        if not st.images_data:
            return
        default_level = self._zip_compression_config().get_zip_compression_level()
        is_cbz = bool(st.current_file) and os.path.splitext(st.current_file)[1].lower() == ".cbz"
        if is_cbz and st.zip_compression_state == "stored" and default_level <= 0:
            return

        from modules.qt.dialogs_qt import ConfirmDialog
        title_key = "messages.questions.zip_recompress.title" if is_cbz else "messages.questions.zip_convert_to_cbz.title"
        message_key = "messages.questions.zip_recompress.message" if is_cbz else "messages.questions.zip_convert_to_cbz.message"
        generation = st.doc_generation

        def _on_confirm(ok):
            # Réponse différée (question non modale) : le document a pu être
            # fermé ou remplacé, ou une opération démarrer, pendant la question ;
            # la réponse ne vaut que pour le document à qui elle a été posée
            if not ok or st.doc_generation != generation or st.operation_running():
                return
            if not st.current_file:
                self._create_cbz_from_images()
            else:
                self._apply_new_names()

        ConfirmDialog(self, title_key, message_key,
                      message_kwargs={"level": default_level}).ask_async(_on_confirm)

    def _renumber_no_save(self, on_done=None):
        """Renumérotation auto/simple liée à CE panneau (state=self._state), sans
        swap du state global. NON modale : si la 1ère page est multiple (mode auto),
        un dialogue s'ouvre et la renumérotation de CE panneau se fait à la réponse.
        Chaque panneau finalise lui-même son rendu ; on_done() est appelé à la fin.
        Mode OFF (0) : ne fait rien.
        """
        from modules.qt.renumbering_qt import renumber_pages_auto_qt, renumber_pages_qt
        finish = on_done if on_done is not None else (lambda: None)

        mode = getattr(self._state, "renumber_mode", 1)
        if mode == 0:
            # Ne renumérote pas, mais le rendu reste dû : cette méthode est le
            # point d'entrée commun après une opération qui a modifié
            # images_data (ex. drop inter-panneaux) — sans ce render_mosaic,
            # la mosaïque reste visuellement périmée tant qu'aucun autre
            # évènement ne la redessine.
            self._render_mosaic()
            finish()
            return
        if mode == 1:
            renumber_pages_auto_qt(
                self, self._render_mosaic, save_state_func=None,
                state=self._state, on_done=finish,
            )
        else:
            renumber_pages_qt(self._render_mosaic, save_state_func=None,
                              state=self._state)
            finish()

    def _renumber_btn_action(self):
        mode = getattr(self._state, "renumber_mode", 1)
        if mode == 0:
            return
        if mode == 1:
            self._renumber_pages_auto()
        else:
            self._renumber_pages()

    def _toggle_renumber_mode(self):
        current = getattr(self._state, "renumber_mode", 1)
        new_mode = {0: 1, 1: 2, 2: 0}[current]
        self._state.renumber_mode = new_mode
        self._renumber_config().set_renumber_mode(new_mode)
        self._update_status_bar()
        self._refresh_toolbar_states()

    def _set_straighten_mode(self, mode: int):
        """Persiste le mode manuel/auto sans le basculer (déjà fait par
        l'appelant) — utilisé par la barre d'outils de la visionneuse
        principale, dont le clic droit sur l'icône Redressage bascule
        directement state.straighten_mode avant d'appeler ce callback."""
        self._renumber_config().set_straighten_mode(mode)
        self._refresh_toolbar_states()
        self._refresh_open_image_viewers_modes()

    def _set_sharpness_mode(self, mode: int):
        """Persiste le mode netteté simple/adaptative sans le basculer (déjà
        fait par l'appelant) — utilisé par la barre d'outils de la visionneuse
        principale, dont le clic droit sur l'icône Netteté bascule directement
        state.sharpness_mode avant d'appeler ce callback. Pas de bouton
        équivalent dans la colonne d'icônes verticale (contrairement au
        redressage) : pas de _refresh_toolbar_states() nécessaire, seule la
        synchronisation entre visionneuses ouvertes (split-view) est utile."""
        self._renumber_config().set_sharpness_mode(mode)
        self._refresh_open_image_viewers_modes()

    @staticmethod
    def _refresh_open_image_viewers_modes():
        """Rafraîchit l'icône et le tooltip des outils bi-mode (redressage
        manuel/auto, netteté simple/adaptative) de la barre d'outils de toute
        visionneuse principale déjà ouverte (autre panneau en split-view, ou
        celle qui vient elle-même de déclencher le changement) — sans ça, un
        changement de mode fait ailleurs laisserait la visionneuse figée sur
        l'ancien mode jusqu'au prochain changement de langue/thème. Nom
        distinct de _refresh_open_image_viewers (rafraîchissement de l'image
        après un undo/redo externe) : deux méthodes de même nom dans la
        classe, la seconde masquerait la première."""
        _update_image_viewer_if_open()

    def _sort_images(self, sort_method: str):
        from modules.qt.sorting_qt import sort_images_qt
        sort_images_qt(sort_method, self.save_state, self._render_mosaic, self._refresh_toolbar_states, self._state)

    def _show_sort_menu(self, event=None):
        from modules.qt.sorting_qt import show_sort_menu_qt
        show_sort_menu_qt(self, self._sort_images)

    def _flatten_directories(self):
        from modules.qt.flatten_directories_qt import flatten_directories_qt
        from modules.qt import state as _state_module
        _prev = _state_module.state
        _state_module.state = self._state
        try:
            flatten_directories_qt(
                self,
                self._canvas.render_mosaic,
                self._icon_toolbar.refresh_states,
                self._canvas.status_changed,
                save_state_func=self.save_state,
            )
        finally:
            _state_module.state = _prev

    def _delete_current_bookmark(self):
        filepath = self._state.current_file
        if not filepath:
            return
        from modules.qt.config_manager import get_config_manager
        cfg = get_config_manager()
        if cfg:
            cfg.remove_bookmark(filepath)
            for p in getattr(self._main_window, "_all_panels", lambda: [self])():
                if p._state.current_file == filepath:
                    p._on_bookmark_changed(None)

    def _delete_all_bookmarks(self):
        from modules.qt.config_manager import get_config_manager
        cfg = get_config_manager()
        if cfg:
            cfg.clear_bookmarks()
            for p in getattr(self._main_window, "_all_panels", lambda: [self])():
                p._on_bookmark_changed(None)

    def _toggle_bookmarks_enabled(self):
        """Bascule le mode marque-pages on/off de ce panneau uniquement."""
        self._bookmarks_config().set_bookmarks_enabled(not self._bookmarks_enabled())
        self._update_status_bar()

    def _skip_deleted_pages(self) -> bool:
        """Réglage de la visionneuse « pages de type Supprimée non lues »,
        commun à toute l'application."""
        cfg = get_config_manager()
        return bool(cfg and cfg.get_viewer_skip_deleted_pages())

    def _toggle_skip_deleted_pages(self):
        """Bascule ce réglage (indicateur de la barre de statut, menu de la
        visionneuse). Commun aux deux panneaux : les deux barres de statut et
        toutes les visionneuses ouvertes sont mises à jour."""
        cfg = get_config_manager()
        if not cfg:
            return
        cfg.set_viewer_skip_deleted_pages(not cfg.get_viewer_skip_deleted_pages())
        for p in getattr(self._main_window, "_all_panels", lambda: [self])():
            p._update_status_bar()
            p._repaint_deleted_page_marks()
        from modules.qt.image_viewer_qt import refresh_image_viewers_skip_deleted_pages
        refresh_image_viewers_skip_deleted_pages()

    def _repaint_deleted_page_marks(self):
        """Redessine la mosaïque et la minimap du panneau : badge des pages
        « Supprimée », grisé selon le réglage (mosaic_canvas). Ces marques sont
        lues au dessin, sans reconstruire la scène."""
        self._canvas.viewport().update()
        minimap = getattr(self, "_minimap_widget", None)
        if minimap is not None:
            minimap.update()

    def _show_bookmark_indicator_menu(self):
        from PySide6.QtGui import QCursor
        from modules.qt.context_menus_qt import show_bookmark_indicator_menu
        show_bookmark_indicator_menu(QCursor.pos(), self, {
            "delete_bookmark": self._delete_current_bookmark,
            "delete_all_bookmarks": self._delete_all_bookmarks,
        })

    def _warn_flatten_required_renumber(self):
        _WarnDialog(
            self,
            "messages.warnings.renumber_disabled_in_subdirectory.title",
            "messages.warnings.renumber_disabled_in_subdirectory.message",
        ).show_nonmodal()

    def _warn_flatten_required_dnd(self):
        _WarnDialog(
            self,
            "messages.warnings.drag_drop_disabled_in_subdirectory.title",
            "messages.warnings.drag_drop_disabled_in_subdirectory.message",
        ).show_nonmodal()

    # ──────────────────────────────────────────────────────────────────────────
    # Undo / Redo
    # ──────────────────────────────────────────────────────────────────────────

    def _undo_redo_callbacks(self) -> tuple:
        return (
            self._canvas.render_mosaic,
            self._canvas._clear_selection,
            self._update_tabs,
            self._refresh_toolbar_states,
        )

    def save_state(self, force=False):
        _save_state_qt(self._state, self._refresh_toolbar_states, force=force)

    def _render_mosaic(self):
        """render_mosaic avec le singleton pointé sur self._state (pour _tw/_th etc.)."""
        from modules.qt import state as _state_module
        _prev = _state_module.state
        _state_module.state = self._state
        try:
            self._canvas.render_mosaic()
        finally:
            _state_module.state = _prev

    def _split_page_callbacks(self) -> dict:
        return {
            "save_state":         self.save_state,
            "render_mosaic":      self._render_mosaic,
            "update_button_text": self._refresh_toolbar_states,
            "state":              self._state,
        }

    def _ico_callbacks(self) -> dict:
        return {
            "render_mosaic":   self._render_mosaic,
            "refresh_toolbar": self._refresh_toolbar_states,
            "state":           self._state,
        }

    def _conversion_callbacks(self) -> dict:
        from modules.qt.conversion_dialogs_qt import (
            show_quality_dialog as _show_quality_dialog_qt,
            perform_conversion  as _perform_conversion,
        )
        from modules.qt.animated_gif_dialog_qt import show_animated_gif_dialog as _show_gif_dlg
        return {
            "perform_conversion":       lambda fmt, quality, entries, lossless=False, target_bytes=None: _perform_conversion(
                self, fmt, quality, entries, self._conversion_callbacks(), lossless, target_bytes),
            "show_quality_dialog":      lambda fmt, entries: _show_quality_dialog_qt(self, fmt, entries, self._conversion_callbacks()),
            "show_animated_gif_dialog": lambda entries: _show_gif_dlg(entries, self._animated_gif_callbacks()),
            "render_mosaic":            self._render_mosaic,
            "update_button_text":       self._refresh_toolbar_states,
            "save_state":               self.save_state,
            "state":                    self._state,
        }

    def _handle_dropped_web_urls(self, urls: list) -> None:
        from modules.qt.web_import_qt import _resolve_and_download
        for url in urls:
            _resolve_and_download(self._canvas, url, self._web_import_callbacks(), parent=self)

    def _web_import_callbacks(self) -> dict:
        return {
            "state":                    self._state,
            "save_state":               self.save_state,
            "render_mosaic":            self._render_mosaic,
            "update_button_text":       self._refresh_toolbar_states,
            "update_create_cbz_button": self._refresh_toolbar_states,
            "clear_selection":          self._canvas._clear_selection_and_emit,
        }

    def _animated_gif_callbacks(self) -> dict:
        return {
            "parent":             self,
            "canvas":             self._canvas,
            "state":              self._state,
            "save_state":         self.save_state,
            "render_mosaic":      self._render_mosaic,
            "update_button_text": self._refresh_toolbar_states,
        }

    def _image_viewer_callbacks(self) -> dict:
        return {
            "undo_action":        self._undo_action,
            "redo_action":        self._redo_action,
            "save_state":         self.save_state,
            "render_mosaic":      self._render_mosaic,
            "update_button_text": self._refresh_toolbar_states,
            "state":              self._state,
            "canvas":             self._canvas,
            "on_bookmark_changed": self._on_viewer_bookmark_changed,
            "bookmarks_enabled":  self._bookmarks_enabled,
            "toggle_skip_deleted_pages": self._toggle_skip_deleted_pages,
            "set_straighten_mode": self._set_straighten_mode,
            "set_sharpness_mode": self._set_sharpness_mode,
        }

    def _on_bookmark_changed(self, bookmarked_real_idx: int | None):
        """Met à jour l'icône marque-page dans la mosaïque."""
        # Synchronise le flag _is_bookmarked sur toutes les entrées
        for i, entry in enumerate(self._state.images_data):
            entry["_is_bookmarked"] = (i == bookmarked_real_idx)
        self._canvas.refresh_bookmark_overlay(bookmarked_real_idx)

    def _on_viewer_bookmark_changed(self, bookmarked_real_idx: int | None):
        """Marque-page posé/retiré depuis la visionneuse de ce panneau : met à
        jour ce panneau, puis tout autre panneau affichant le même fichier
        (le marque-page est stocké par chemin de fichier en config, donc
        commun aux deux panneaux en split-view)."""
        self._on_bookmark_changed(bookmarked_real_idx)
        filepath = self._state.current_file
        if not filepath:
            return
        for p in getattr(self._main_window, "_all_panels", lambda: [self])():
            if p is not self and p._state.current_file == filepath:
                p._resync_bookmark_from_config()

    def _resync_bookmark_from_config(self):
        """Recalcule le ruban depuis la config, en ignorant le flag
        _is_bookmarked déjà posé (que _init_bookmark_overlay préserve
        volontairement pour les imports/collages en cours de session)."""
        for entry in self._state.images_data:
            entry["_is_bookmarked"] = False
        self._init_bookmark_overlay()

    def _open_image_viewer(self, idx: int, initial_tool: str | None = None):
        _open_image_viewer_qt(self, idx, self._image_viewer_callbacks(), initial_tool=initial_tool)

    def _image_transforms_callbacks(self) -> dict:
        return {
            "parent":             self,
            "save_state":         self.save_state,
            "render_mosaic":      self._render_mosaic,
            "update_button_text": self._refresh_toolbar_states,
            "refresh_status":     self._update_status_bar,
            "canvas":             self._canvas,
            "state":              self._state,
            "rollback":           lambda: _rollback_to_current_state_qt(self._state, *self._undo_redo_callbacks()),
        }

    def _resize_callbacks(self) -> dict:
        return {
            "save_state":         self.save_state,
            "render_mosaic":      self._render_mosaic,
            "update_button_text": self._refresh_toolbar_states,
            "refresh_status":     self._update_status_bar,
            "canvas":             self._canvas,
            "state":              self._state,
        }

    def _deskew_callbacks(self) -> dict:
        return {
            "parent":             self,
            "save_state":         self.save_state,
            "render_mosaic":      self._render_mosaic,
            "update_button_text": self._refresh_toolbar_states,
            "refresh_status":     self._update_status_bar,
            "canvas":             self._canvas,
            "state":              self._state,
            "rollback":           lambda: _rollback_to_current_state_qt(self._state, *self._undo_redo_callbacks()),
        }

    def _merge_callbacks(self) -> dict:
        return {
            "save_state":         self.save_state,
            "render_mosaic":      self._render_mosaic,
            "update_button_text": self._refresh_toolbar_states,
            "clear_selection":    self._canvas._clear_selection_and_emit,
            "renumber_no_save":   self._renumber_no_save,
            "canvas":             self._canvas,
            "state":              self._state,
        }

    def _undo_action(self):
        from modules.qt.viewer_busy import pending_page_work_refused
        if pending_page_work_refused(self, self._state):
            return
        _undo_action_qt(self._state, *self._undo_redo_callbacks())
        self._refresh_open_image_viewers()

    def _redo_action(self):
        from modules.qt.viewer_busy import pending_page_work_refused
        if pending_page_work_refused(self, self._state):
            return
        _redo_action_qt(self._state, *self._undo_redo_callbacks())
        self._refresh_open_image_viewers()

    def _refresh_open_image_viewers(self):
        """Après un undo/redo déclenché hors de la visionneuse (icône colonne,
        menu, Ctrl+Z/Ctrl+Y du panneau) : rafraîchit l'affichage de toute
        visionneuse déjà ouverte sur ce panneau, dont l'image affichée vient
        de changer sous ses pieds (un seul historique partagé entre mosaïque
        et visionneuse, undo/redo unifié)."""
        from modules.qt.image_viewer_qt import refresh_image_viewers_after_external_undo_redo
        refresh_image_viewers_after_external_undo_redo(self._state)

    def _delete_selected_qt(self):
        from modules.qt.comic_info import has_comic_info_entry
        st = self._state
        if not st or not st.selected_indices:
            return
        # Touche Suppr (BUSY_BLOCKED_COMMANDS)
        if st.operation_running():
            return

        count = len(st.selected_indices)
        total_size = sum(
            len(st.images_data[i]["bytes"])
            for i in st.selected_indices
            if i < len(st.images_data) and st.images_data[i].get("bytes")
        )

        from modules.qt.file_close_qt import DeleteConfirmDialog
        dlg = DeleteConfirmDialog(self, count, total_size)
        # Pages annoncées dans la confirmation : ce sont elles qui sont
        # supprimées (par identité), même si la sélection a changé pendant que
        # la confirmation non modale était affichée.
        to_delete = [st.images_data[i] for i in st.selected_indices if i < len(st.images_data)]

        def _do_delete():
            # Confirmation non modale : une opération (rotation…) a pu être
            # lancée depuis. Supprimer maintenant pousserait un état
            # intermédiaire, que son annulation prendrait pour l'état d'avant.
            if st.operation_running():
                return
            delete_ids = {id(e) for e in to_delete}
            if not any(id(e) in delete_ids for e in st.images_data):
                return
            _save_state_qt(st, self._refresh_toolbar_states)
            st.images_data[:] = [e for e in st.images_data if id(e) not in delete_ids]
            st.selected_indices.clear()
            st.modified = True
            from modules.qt.comic_info import sync_pages_in_xml_data
            sync_pages_in_xml_data(st)

            image_count = sum(1 for e in st.images_data if e.get("is_image", False))
            if image_count == 0:
                st.needs_renumbering = False

            has_xml = has_comic_info_entry(st)
            if not has_xml and st.comic_metadata:
                st.comic_metadata = None
                self._refresh_tabs()

            _save_state_qt(st, self._refresh_toolbar_states)
            self._canvas.render_mosaic()

        dlg.accepted.connect(_do_delete)
        # NON modal : le refresh se fait à la fermeture (Oui ou Non), pas après exec().
        dlg.finished.connect(lambda _: self._refresh_toolbar_states())
        dlg.show_nonmodal()

    def _show_duplicates_window(self):
        # Une seule par panneau : seule la dernière ouverte se tient à jour, une
        # autre resterait affichée sur un document qui a changé.
        from shiboken6 import isValid
        w = self._duplicates_window
        if w is not None and isValid(w) and w.isVisible():
            w.raise_()
            w.activateWindow()
            return
        from modules.qt.duplicate_detection_qt import show_duplicates_window
        self._duplicates_window = show_duplicates_window(
            self, self._state, self.save_state, self._canvas.render_mosaic, self._refresh_tabs
        )

    def _show_page_tags(self):
        from modules.qt.page_tags_qt import show_page_tags_window
        show_page_tags_window(self)

    def _add_page_tags(self):
        """Ajoute les pages sélectionnées aux tags à supprimer et les montre
        dans leur fenêtre. Le document n'est pas modifié."""
        from modules.qt.comic_info import selected_page_entries
        from modules.qt.page_tags import page_bytes_as_opened
        from modules.qt.page_tags_qt import TagSource, show_page_tags_window
        sources = [TagSource(os.path.basename(e["orig_name"]),
                             page_bytes_as_opened(self._state, e) or e["bytes"])
                   for e in selected_page_entries(self._state)
                   if e.get("bytes") and not e.get("is_corrupted")]
        if sources:
            show_page_tags_window(self, sources)

    def _find_page_tags(self):
        from modules.qt.page_tags_qt import find_tags_in_comic
        find_tags_in_comic(self, self._canvas, self._state, self.save_state,
                           self._canvas.render_mosaic, self._refresh_tabs)

    def _refresh_duplicates_window_if_open(self):
        from shiboken6 import isValid
        w = self._duplicates_window
        if w is not None and isValid(w) and w.isVisible():
            w.refresh()

    def _replace_corrupted_image(self, idx: int):
        st = self._state
        if idx >= len(st.images_data):
            return
        entry = st.images_data[idx]
        if not entry.get("is_corrupted"):
            return

        if st.current_file:
            initial_dir = os.path.dirname(os.path.abspath(st.current_file))
        else:
            initial_dir = get_config_manager().get('last_open_dir', "")
        from modules.qt.archive_names import IMAGE_EXTS
        generation = st.doc_generation

        def _on_chosen(filepath):
            # Réponse différée : la page doit être encore là, inchangée, dans
            # le même document, sans opération en cours sur lui
            if (filepath and st.doc_generation == generation and not st.operation_running()
                    and any(e is entry for e in st.images_data) and entry.get("is_corrupted")):
                self._replace_corrupted_image_with(entry, filepath)

        ask_open_file(
            self, "dialogs.replace_corrupted_image.title", initial_dir,
            [file_filter_text("dialogs.replace_corrupted_image.filter_images",
                              *(f"*{ext}" for ext in IMAGE_EXTS)),
             file_filter_text("dialogs.replace_corrupted_image.filter_all", "*")],
            _on_chosen)

    def _replace_corrupted_image_with(self, entry, filepath):
        """Suite de _replace_corrupted_image : `entry` reçoit l'image `filepath`."""
        st = self._state
        try:
            with open(filepath, "rb") as f:
                data = f.read()

            from PIL import Image as _PILImage
            import io as _io
            img = _PILImage.open(_io.BytesIO(data))
            img.verify()
            # Taille annoncée impossible refusée avant décodage : la page de
            # remplacement est ensuite affichée sans autre contrôle
            from modules.qt.entries import open_checked_image
            img = open_checked_image(data)

            # État d'avant. Sans force : déjà au sommet de l'historique, une
            # copie donnerait un Annuler sans effet.
            _save_state_qt(st, self._refresh_toolbar_states)

            entry["bytes"]             = data
            entry["is_corrupted"]      = False
            entry["corruption_reason"] = None
            entry["_hash"]             = None
            entry.pop("qt_pixmap_large", None)
            entry.pop("qt_qimage_large", None)

            st.modified = True

            _save_state_qt(st, self._refresh_toolbar_states, force=True)
            self._canvas.render_mosaic()
            self._refresh_toolbar_states()

        except Exception as e:
            from modules.qt.dialogs_qt import MsgDialog
            MsgDialog(
                self,
                "messages.errors.load_image_failed.title",
                "messages.errors.load_image_failed.message",
                {"error": str(e)},
            ).show_nonmodal()

    # ──────────────────────────────────────────────────────────────────────────
    # Presse-papiers
    # ──────────────────────────────────────────────────────────────────────────

    def _copy_selected(self):
        from modules.qt.clipboard_qt import copy_to_system_clipboard
        copy_to_system_clipboard(self._get_temp_dir, parent=self)

    def _copy_archive_to_clipboard(self):
        from modules.qt.clipboard_qt import copy_archive_to_clipboard
        copy_archive_to_clipboard(self)

    def _cut_selected(self):
        # Ctrl+X (BUSY_BLOCKED_COMMANDS)
        if self._state.operation_running():
            return
        from modules.qt.clipboard_qt import cut_selected
        cut_selected(
            get_temp_dir_func=self._get_temp_dir,
            render_mosaic=self._canvas.render_mosaic,
            save_state=self.save_state,
            parent=self,
        )
        self._refresh_toolbar_states()

    def _paste_ctrl_v(self):
        # Ctrl+V (BUSY_BLOCKED_COMMANDS)
        if self._state.operation_running():
            return
        from modules.qt.clipboard_qt import paste_from_system_clipboard
        paste_from_system_clipboard(
            parent=self,
            load_files_callback=lambda paths: self._load_files(paths, rename_collisions_as_copy=True),
            save_state=self.save_state,
            render_mosaic=self._canvas.render_mosaic,
            clear_selection=self._canvas._clear_selection_and_emit,
        )

    # ──────────────────────────────────────────────────────────────────────────
    # Fin de chargement
    # ──────────────────────────────────────────────────────────────────────────

    def _on_loading_finished(self):
        if self._state.current_file:
            _recent_files_module.add_to_recent_files(self._state.current_file)
            self._main_window._sync_recent_menus()
        from modules.qt.undo_redo import save_state_data
        save_state_data(self._state)
        # ComicInfo.xml abîmé : réparé dès l'ouverture, original gardé en
        # annexe, fenêtre d'information (_on_comic_info_backup). État
        # d'historique avant (ci-dessus) et après : Annuler rend l'original.
        from modules.qt.comic_info import repair_comic_info_on_open
        if repair_comic_info_on_open(self._state):
            save_state_data(self._state)
            self._canvas.render_mosaic()
        self._refresh_title()
        self._update_tabs()
        self._update_status_bar()
        # Programmes annexes du chargement (UnRAR, 7-Zip, process PDF)
        # terminés : retirés tout de suite de l'indicateur de mémoire
        from modules.qt.memory_usage import helper_programs_finished
        helper_programs_finished()
        if hasattr(self, "_icon_toolbar"):
            self._icon_toolbar.refresh_states()
        self._init_bookmark_overlay()
        self._maybe_show_bookmark_popup()
        self._run_pending_loads()

    def _init_bookmark_overlay(self):
        """Initialise le flag _is_bookmarked à partir de la config, à l'ouverture d'un fichier.

        Si une entrée porte déjà _is_bookmarked=True (import/collage en cours de session,
        après l'ouverture initiale), on la préserve telle quelle au lieu de recalculer par
        position : page_idx est une position figée dans la config, qui se décale dès qu'une
        page est insérée avant elle (ex. Ctrl+V), pointant alors sur une page différente.
        """
        already_bookmarked_real_idx = next(
            (i for i, e in enumerate(self._state.images_data) if e.get("_is_bookmarked")),
            None
        )
        if already_bookmarked_real_idx is not None:
            self._canvas.refresh_bookmark_overlay(already_bookmarked_real_idx)
            return

        from modules.qt.config_manager import get_config_manager
        cfg = get_config_manager()
        filepath = self._state.current_file
        bookmarked_real_idx = None
        if cfg and filepath:
            page_idx = cfg.get_bookmark(filepath)
            if page_idx is not None:
                img_indices = [i for i, e in enumerate(self._state.images_data) if e.get("is_image")]
                if img_indices and page_idx < len(img_indices):
                    bookmarked_real_idx = img_indices[page_idx]
        for i, entry in enumerate(self._state.images_data):
            entry["_is_bookmarked"] = (i == bookmarked_real_idx)
        self._canvas.refresh_bookmark_overlay(bookmarked_real_idx)

    def _maybe_show_bookmark_popup(self):
        """Affiche le pop-up marque-page si un marque-page existe pour le fichier chargé.

        Ne doit s'afficher qu'à l'ouverture initiale du comic, jamais lors d'un rechargement
        ultérieur de la mosaïque (import de pages, collage Ctrl+V, drop de fichier) — ces
        rechargements appellent aussi _on_loading_finished(). On ne réaffiche donc le popup
        que si le fichier courant diffère de celui pour lequel il a déjà été proposé.
        """
        filepath = self._state.current_file
        if not filepath:
            return
        if self._bookmark_popup_shown_for == filepath:
            return
        self._bookmark_popup_shown_for = filepath
        from modules.qt.config_manager import get_config_manager
        cfg = get_config_manager()
        # Mode marque-pages off (propre à ce panneau) : les marque-pages
        # existants restent affichés dans la mosaïque, mais la reprise de
        # lecture n'est pas proposée.
        if not cfg or not self._bookmarks_enabled():
            return
        page_idx = cfg.get_bookmark(filepath)
        if page_idx is None:
            return
        img_indices = [i for i, e in enumerate(self._state.images_data) if e.get("is_image")]
        if not img_indices or page_idx >= len(img_indices):
            return
        page_number = page_idx + 1

        def on_yes():
            real_idx = img_indices[page_idx]
            self._open_image_viewer(real_idx)

        dlg = _BookmarkPopup(self, page_number, on_yes)
        self._bookmark_popup = dlg
        dlg.show_nonmodal()

    def _close_bookmark_popup(self):
        """Ferme la pop-up marque-page si elle est encore ouverte (ex: fermeture du comics).

        Réinitialise aussi le garde-fou _bookmark_popup_shown_for : le fichier est
        fermé, donc une réouverture ultérieure (même fichier) doit pouvoir reproposer
        le popup au lieu d'être bloquée comme un simple rechargement de mosaïque.
        """
        self._bookmark_popup_shown_for = None
        dlg = getattr(self, "_bookmark_popup", None)
        if dlg is not None:
            try:
                dlg.close()
            except Exception:
                pass  # sans conséquence : fenêtre déjà détruite côté Qt
            self._bookmark_popup = None

    # Fenêtres liées à un lot de fichiers/dossiers choisi par l'utilisateur
    # (pas au comic actuellement affiché) : à ne pas fermer avec le comic.
    _NON_COMIC_DIALOG_CLASSES = ("_MetadataConfirmDialog", "_MetadataSummaryDialog",
                                 "BatchDropDialog")

    def _close_comic_child_dialogs(self):
        """Ferme toute fenêtre encore ouverte portant sur le comic qui vient de
        se fermer (éditeur ComicInfo.xml/NFO, fenêtres ComicVine, redimensionnement,
        export GIF, etc.) : toutes ont ce panel comme parent Qt, donc trouvables via
        findChildren sans que chacune ait besoin de s'enregistrer explicitement."""
        from PySide6.QtWidgets import QDialog
        for dlg in self.findChildren(QDialog):
            if type(dlg).__name__ in self._NON_COMIC_DIALOG_CLASSES:
                continue
            try:
                dlg.close()
            except Exception:
                pass  # sans conséquence : fenêtre déjà détruite côté Qt

    # ──────────────────────────────────────────────────────────────────────────
    # Barre de statut / toolbar
    # ──────────────────────────────────────────────────────────────────────────

    def _update_status_bar(self):
        self._status_bar.refresh(self._state)
        self._status_bar._overlay_tip._apply_style()
        self._tabbar_separator.setVisible(bool(self._state.images_data))

    def _on_non_image_file_modified(self, entry, new_bytes):
        """Appelé dans le thread Qt quand un fichier non-image a été modifié.
        Sauvegarde l'ancien état dans l'historique undo/redo, puis applique la modification."""
        # La surveillance dure jusqu'à une heure : le fichier a pu être fermé,
        # ou remplacé par un autre, depuis l'ouverture de l'entrée dans
        # l'application externe. Cette modification ne concerne plus alors
        # aucune page du document ouvert.
        # Opération en cours sur le document : appliquée à sa fin.
        self._state.run_when_idle(lambda: self._apply_non_image_modification(entry, new_bytes))

    def _apply_non_image_modification(self, entry, new_bytes):
        if not any(e is entry for e in self._state.images_data):
            return
        # État d'avant. Sans force : déjà au sommet de l'historique, une copie
        # donnerait un Annuler sans effet.
        self.save_state()
        entry["bytes"] = new_bytes
        self._state.modified = True
        self.save_state(force=True)   # snapshot nouvel état → Ctrl+Y restaure ici
        self._refresh_title()
        self._update_status_bar()
        if hasattr(self, "_icon_toolbar"):
            self._icon_toolbar.refresh_states()

    def _refresh_toolbar_states(self):
        if hasattr(self, "_icon_toolbar"):
            self._icon_toolbar.refresh_states()

    def cleanup(self):
        """Déconnecte les signaux globaux avant destruction du panneau."""
        if hasattr(self, "_tab_bar"):
            self._tab_bar.cleanup()
        if hasattr(self, "_metadata_tab"):
            self._metadata_tab.cleanup()
        if hasattr(self, "_menubar"):
            # Coupe les connexions aboutToShow des QMenu avant que deleteLater()
            # ne détruise le C++ sous-jacent : sinon un aboutToShow déjà en file
            # d'attente Qt se déclenche sur un menu à moitié détruit
            # (RuntimeError: Internal C++ object already deleted).
            self._menubar.clear()

    # ──────────────────────────────────────────────────────────────────────────
    # Drag & drop inter-panneaux
    # ──────────────────────────────────────────────────────────────────────────

    def _on_inter_panel_drop(self, dragged_reals: list, insert_real: int, source_id: str):
        """Appelé par le canvas cible quand des pages sont droppées depuis un autre panneau.
        Supprime les entrées du panneau source, les insère dans ce panneau à insert_real."""
        mw = self._main_window
        # Trouve le canvas source via son id Python
        source_panel = None
        for p in getattr(mw, "_all_panels", lambda: [])():
            if str(id(p._canvas)) == source_id:
                source_panel = p
                break
        if source_panel is None:
            return

        src_st  = source_panel._state
        dst_st  = self._state
        # Opération en arrière-plan sur l'un des deux documents : rien n'est
        # déplacé (BUSY_BLOCKED_COMMANDS).
        if src_st.operation_running() or dst_st.operation_running():
            return
        # Chargement d'une archive ou d'un PDF en cours dans ce panneau : les
        # pages déposées seraient renumérotées seules puis mêlées aux pages
        # chargées. Rien n'est déplacé, elles restent dans le panneau source.
        if self._replacing_load_in_progress():
            return

        # Récupère les entrées depuis le panneau source et en fait des copies
        # indépendantes : chaque panneau possède ses propres données, la fermeture
        # du panneau source ne peut pas affecter les bytes du panneau destination.
        _UI_KEYS = ("name_entry", "ext_label",
                    "img_id", "text_id", "qt_pixmap_large", "qt_qimage_large")
        from modules.qt.entries import is_altered, mark_altered

        def _copy_entry(e):
            c = dict(e)
            if c.get("bytes") is not None:
                # bytes() d'un objet bytes rend le même objet : les deux panneaux
                # partagent les octets, sans risque puisqu'ils ne sont jamais
                # modifiés en place (une modification remplace entry["bytes"])
                c["bytes"] = bytes(c["bytes"])
            # Page altérée (cadre orange) : la marque désigne les octets de la
            # page (entries.mark_altered) ; reportée sur ceux de la copie, quelle
            # que soit la façon dont ils ont été copiés.
            if is_altered(e):
                mark_altered(c)
            for k in _UI_KEYS:
                c[k] = None  # widgets liés à l'ancien panneau
            c["img"] = None  # PIL Image sera rechargée à la demande
            return c

        originals = [src_st.images_data[i] for i in dragged_reals
                     if i < len(src_st.images_data)]
        dragged_entries = [_copy_entry(e) for e in originals]
        if not dragged_entries:
            return
        # Attributs <Page> (couverture, double page…) de chaque page déplacée, lus
        # avant que le retrait du ComicInfo.xml ne les efface : ils suivent la page.
        source_attrs = getattr(src_st, "_page_attrs_by_entry_id", {})
        moved_attrs = {id(copy): dict(source_attrs[id(e)])
                       for e, copy in zip(originals, dragged_entries)
                       if id(e) in source_attrs}

        from modules.qt.comic_info import sync_pages_in_xml_data
        has_images = any(e.get("is_image") for e in dragged_entries)

        # ── Supprime du source ────────────────────────────────────────────────
        # Point d'historique du panneau source avant le déplacement (sans effet
        # si rien n'a changé depuis le dernier)
        source_panel.save_state()
        kept = [e for i, e in enumerate(src_st.images_data) if i not in set(dragged_reals)]
        src_st.images_data = kept
        src_st.selected_indices.clear()
        # Si le panneau source est maintenant vide et sans archive, pas besoin de
        # le marquer modifié (évite de bloquer la fermeture de l'appli)
        src_st.modified = True if (kept or src_st.current_file) else False
        # ComicInfo.xml déplacé vers l'autre panneau : plus de métadonnées ici,
        # avant la synchronisation des <Pages>
        source_panel._sync_comic_metadata()
        sync_pages_in_xml_data(src_st, emit_signal=False)

        # Finalisation du panneau SOURCE : exécutée APRÈS sa renumérotation (qui
        # peut être asynchrone si la 1ère page est multiple). Étanche : ne touche
        # que le panneau source.
        def _finalize_source():
            source_panel.save_state()
            if src_st.comic_metadata and 'pages' in src_st.comic_metadata:
                source_panel._metadata_tab.update_pages(src_st.comic_metadata['pages'])

        if has_images:
            source_panel._renumber_no_save(on_done=_finalize_source)
        else:
            source_panel._canvas.render_mosaic()
            _finalize_source()

        # ── Insère dans la cible (self) ───────────────────────────────────────
        # Pas de point « avant » pour un panneau cible vide : Annuler le viderait
        if dst_st.images_data:
            self.save_state()
        insert_real = max(0, min(insert_real, len(dst_st.images_data)))
        # ComicInfo.xml reçu : métadonnées de la cible s'il n'y en avait pas,
        # sinon renommé ComicInfo_0002.xml… (fichier annexe)
        from modules.qt.comic_info import name_incoming_comic_infos
        name_incoming_comic_infos(dragged_entries, dst_st.images_data)
        for offset, entry in enumerate(dragged_entries):
            dst_st.images_data.insert(insert_real + offset, entry)
        dst_st.modified = True
        target_attrs = dict(getattr(dst_st, "_page_attrs_by_entry_id", {}))
        self._sync_comic_metadata()
        # Un ComicInfo.xml reçu décrit les pages par position dans son ancien
        # comic : relu ici, il mettrait ses attributs sur les mauvaises pages.
        # Chaque page garde les siens, ceux qu'elle avait avant le déplacement.
        dst_st._page_attrs_by_entry_id = {**target_attrs, **moved_attrs}
        sync_pages_in_xml_data(dst_st, emit_signal=False)
        # Avant le dessin de la mosaïque, qui ne lit la sélection qu'à ce moment :
        # posée après, les commandes agiraient sur des pages non encadrées. Elle
        # suit ensuite ses pages pendant la renumérotation (PageSelection).
        dst_st.selected_indices = range(insert_real, insert_real + len(dragged_entries))

        # Finalisation du panneau CIBLE : save_state + métadonnées, APRÈS sa
        # renumérotation.
        def _finalize_target():
            self.save_state()
            if dst_st.comic_metadata and 'pages' in dst_st.comic_metadata:
                self._metadata_tab.update_pages(dst_st.comic_metadata['pages'])

        if has_images:
            self._renumber_no_save(on_done=_finalize_target)
        else:
            self._canvas.render_mosaic()
            _finalize_target()

    # ──────────────────────────────────────────────────────────────────────────
    # Panneau actif (bordure colorée en mode split)
    # ──────────────────────────────────────────────────────────────────────────

    def _set_active(self, active: bool):
        """Délégué — la bordure est gérée par le QFrame wrapper dans MosaicView."""
        pass

    # ──────────────────────────────────────────────────────────────────────────
    # Drag & drop entrant
    # ──────────────────────────────────────────────────────────────────────────

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat("application/x-mosaicview-indices"):
            return
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        if event.mimeData().hasFormat("application/x-mosaicview-indices"):
            return
        paths = [u.toLocalFile() for u in event.mimeData().urls()]
        if paths:
            self._handle_dropped_paths(paths, from_drop=True)

    def _handle_dropped_paths(self, paths: list, from_drop: bool = False):
        # Dans un sous-dossier, on ne peut que remonter, descendre ou aplatir
        if getattr(self._state, "current_directory", ""):
            return
        from modules.qt.drop_handler_qt import handle_dropped_paths
        from modules.qt.web_import_qt import _resolve_and_download

        regular_paths = []
        for p in paths:
            ext = os.path.splitext(p)[1].lower()
            if ext == '.mvdb':
                self._open_library_db(p)
                continue
            if ext == '.url':
                try:
                    cfg = configparser.ConfigParser()
                    cfg.read(p, encoding='utf-8')
                    url = cfg.get('InternetShortcut', 'URL', fallback=None)
                    if url and url.startswith(('http://', 'https://')):
                        _resolve_and_download(self._canvas, url, self._web_import_callbacks(), parent=self)
                        continue
                except Exception:
                    pass  # repli : traité comme un fichier ordinaire déposé
            elif ext == '.webloc':
                try:
                    import plistlib
                    with open(p, 'rb') as f:
                        data = plistlib.load(f)
                    url = data.get('URL', '')
                    if url.startswith(('http://', 'https://')):
                        _resolve_and_download(self._canvas, url, self._web_import_callbacks(), parent=self)
                        continue
                except Exception:
                    pass  # repli : traité comme un fichier ordinaire déposé
            regular_paths.append(p)

        if regular_paths:
            handle_dropped_paths(self, regular_paths, self._load_files,
                                 self._get_batch_callbacks(), from_drop=from_drop)

    # ──────────────────────────────────────────────────────────────────────────
    # Titre de fenêtre
    # ──────────────────────────────────────────────────────────────────────────

    def _refresh_title(self):
        from modules.qt.window_title_qt import update_window_title
        update_window_title(self._main_window, self._state)

    # ──────────────────────────────────────────────────────────────────────────
    # Taille des vignettes
    # ──────────────────────────────────────────────────────────────────────────

    def _thumb_size_config(self):
        """Retourne l'objet config approprié (ConfigManager ou Panel2Config) selon le panneau,
        pour que panel1 et panel2 gardent chacun leur propre taille de vignettes."""
        if self._is_primary:
            return get_config_manager()
        from modules.qt.config_manager import Panel2Config
        return Panel2Config(get_config_manager())

    def _init_thumb_size(self):
        saved = self._thumb_size_config().get_thumbnail_size()
        size_names_to_index = {'small': 0, 'normal': 1, 'large': 2}
        index = size_names_to_index.get(saved, 1)
        self._apply_thumb_size(index, save=False)
        self._icon_toolbar.set_thumb_size_index(index)

    def _on_thumb_size_change(self, index: int):
        self._apply_thumb_size(index, save=True)

    def _apply_thumb_size(self, index: int, save: bool = True):
        from modules.qt import state as _state_module
        st = self._state
        st.current_thumb_size = index
        st.thumb_w, st.thumb_h = THUMB_SIZES[index]
        st.padding_x = 15 if index == 0 else 5
        if save:
            size_names = ['small', 'normal', 'large']
            self._thumb_size_config().set_thumbnail_size(size_names[index])
        prev = _state_module.state
        _state_module.state = st
        try:
            self._canvas.render_mosaic()
        finally:
            _state_module.state = prev
        self._canvas.viewport().repaint()

    def _decrease_thumb_size(self):
        st = self._state
        if st.current_thumb_size > 0:
            new_idx = st.current_thumb_size - 1
            self._apply_thumb_size(new_idx)
            self._icon_toolbar.set_thumb_size_index(new_idx)

    def _increase_thumb_size(self):
        st = self._state
        if st.current_thumb_size < 2:
            new_idx = st.current_thumb_size + 1
            self._apply_thumb_size(new_idx)
            self._icon_toolbar.set_thumb_size_index(new_idx)

    def _on_thumb_size_wheel(self, delta: int):
        st = self._state
        new_idx = max(0, min(2, st.current_thumb_size + delta))
        if new_idx != st.current_thumb_size:
            self._apply_thumb_size(new_idx)
            self._icon_toolbar.set_thumb_size_index(new_idx)

    # ──────────────────────────────────────────────────────────────────────────
    # Sidebar
    # ──────────────────────────────────────────────────────────────────────────

    def _toggle_sidebar(self):
        self._sidebar_visible = not self._sidebar_visible
        self._left_panel.setVisible(self._sidebar_visible)
        # Un QSplitter ne retire pas de son calcul de minimumSizeHint un enfant
        # caché (contrairement à un QVBoxLayout/QHBoxLayout classique) : sans
        # ceci, la largeur minimale imposée par _update_splitter_constraints
        # continuerait de peser sur la fenêtre entière même colonne repliée.
        if self._sidebar_visible:
            # Restaure la largeur que CE panneau avait donnée à sa colonne
            # avant de la rabattre (le rabattement l'efface via setSizes([0,…])
            # plus bas) ; au premier affichage de la session, repli sur la
            # largeur sauvegardée en config propre à ce panneau. Sans ça, la
            # colonne réapparaît à sa largeur minimale (ou à une géométrie
            # périmée héritée d'un autre état).
            saved_w = getattr(self, "_saved_sidebar_width", 0)
            if not saved_w:
                cfg = get_config_manager()
                if self._is_primary:
                    saved_w = cfg.get_buttons_column_width() or 0
                else:
                    saved_w = cfg.get_buttons_column_width_panel2() or 0
            if not saved_w:
                # Premier affichage, aucune largeur mémorisée ni en config :
                # même largeur par défaut qu'à la construction du panneau.
                from modules.qt.icon_toolbar_qt import ICON_SIZE_LEVELS, ICON_PAD
                icon_sz, cols = ICON_SIZE_LEVELS[self._icon_toolbar._size_index]
                saved_w = max(cols * (icon_sz + ICON_PAD) + 2 * ICON_PAD + 4, 210)
            # Poser les contraintes min/max explicites AVANT setSizes : au
            # rabattement le minimum explicite de _left_panel a été remis à 0,
            # et sans minimum explicite le splitter retombe sur le
            # minimumSizeHint naturel du contenu (ex. 204px pour la rangée
            # réglette+combo langue), qui clamperait le setSizes ci-dessous.
            if hasattr(self, "_update_splitter_constraints"):
                self._update_splitter_constraints(self._icon_toolbar._size_index)
            if saved_w > 0 and hasattr(self, "_splitter"):
                # Adapter la grille d'icônes à la largeur cible AVANT setSizes :
                # les icônes ont une taille fixe, donc une grille peuplée avec
                # trop de colonnes (calculées sur une largeur périmée pendant
                # que la colonne était cachée) impose un minimumSizeHint que le
                # splitter refuse de violer — setSizes serait alors clampé à ce
                # minimum au lieu de la largeur demandée.
                if hasattr(self, "_icon_toolbar"):
                    self._icon_toolbar.adapt_cols_to_width(saved_w)
                self._left_panel.updateGeometry()
                total = self._splitter.width()
                self._splitter.setSizes([saved_w, max(0, total - saved_w)])
        else:
            # Mémorise la largeur courante de la colonne avant de l'effacer,
            # pour pouvoir la restaurer telle quelle à la réouverture.
            if hasattr(self, "_splitter"):
                sizes = self._splitter.sizes()
                if sizes and sizes[0] > 0:
                    self._saved_sidebar_width = sizes[0]
            self._left_panel.setMinimumWidth(0)
            self._left_panel.setMaximumWidth(16777215)
            # Libérer les contraintes ci-dessus ne suffit pas : le splitter
            # interne garde la géométrie physique déjà attribuée à la colonne
            # (ex. 134px) tant qu'on ne lui redemande pas explicitement de
            # redistribuer l'espace vers le canvas — sinon cette largeur figée
            # continue de peser sur le minimumSizeHint() de tout le panneau,
            # y compris une fois la colonne masquée.
            if hasattr(self, "_splitter"):
                total = self._splitter.width()
                self._splitter.setSizes([0, total])
            # Qt met en cache le minimumSizeHint() du QHBoxLayout racine du
            # panneau et ne le recalcule pas automatiquement quand une
            # contrainte d'un enfant change après coup — sans ceci, le
            # panneau entier (et donc la fenêtre/le splitter inter-panneaux)
            # continuerait de réserver l'ancienne largeur minimale.
            self._left_panel.updateGeometry()
            self._splitter.updateGeometry() if hasattr(self, "_splitter") else None
            self.updateGeometry()
        update = getattr(self._menubar, "_update_sidebar_chevron", None)
        if update:
            update()
        self._canvas.setFocus()
        mw = self._main_window
        if not getattr(mw, "_split_active", False) or getattr(mw, "_panel", None) is self:
            from modules.qt.session_restore_qt import save_sidebar_state
            save_sidebar_state(not self._sidebar_visible)
        elif getattr(mw, "_panel2", None) is self:
            get_config_manager().set_sidebar_collapsed_panel2(not self._sidebar_visible)

    # ──────────────────────────────────────────────────────────────────────────
    # Minimap
    # ──────────────────────────────────────────────────────────────────────────

    _MINIMAP_WIDTH = 120

    def _build_minimap_panel(self) -> QWidget:
        from modules.qt.minimap_widget_qt import MinimapWidget
        panel = QWidget()
        panel.setObjectName("minimapPanel")
        panel.setFixedWidth(self._MINIMAP_WIDTH)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._minimap_widget = MinimapWidget(self._canvas, owner_panel=self)
        layout.addWidget(self._minimap_widget, stretch=1)
        return panel

    def _toggle_minimap(self):
        self._minimap_visible = not self._minimap_visible
        self._minimap_panel.setVisible(self._minimap_visible)
        update = getattr(self._menubar, "_update_minimap_chevron", None)
        if update:
            update()
        self._canvas.setFocus()
        mw = self._main_window
        if not getattr(mw, "_split_active", False) or getattr(mw, "_panel", None) is self:
            get_config_manager().set_minimap_visible(self._minimap_visible)
        elif getattr(mw, "_panel2", None) is self:
            get_config_manager().set_minimap_visible_panel2(self._minimap_visible)

    # ──────────────────────────────────────────────────────────────────────────
    # Escape
    # ──────────────────────────────────────────────────────────────────────────

    def _on_escape(self):
        if self.isFullScreen():
            self._toggle_fullscreen()
        else:
            self._canvas._clear_selection_and_emit()

    # ──────────────────────────────────────────────────────────────────────────
    # NFO
    # ──────────────────────────────────────────────────────────────────────────

    def _open_non_image_entry(self, entry: dict):
        """Double-clic sur un fichier non-image : ouvre les .nfo et le
        ComicInfo.xml du document dans notre éditeur intégré, et délègue le
        reste (ComicInfo_0002.xml compris : un simple fichier annexe) à
        l'application Windows par défaut. Un fichier illisible (sans données)
        ne s'ouvre pas : la raison est affichée."""
        from modules.qt.comic_info import comic_info_entry
        from modules.qt.entries import is_unreadable_file
        orig = entry.get("orig_name", "")
        if is_unreadable_file(entry):
            from modules.qt.dialogs_qt import ErrorDialog
            from modules.qt.read_errors import read_error_text

            def _message(name=orig, raw=entry.get("corruption_reason")):
                reason = read_error_text(raw) if raw else _("tooltip.unknown_error")
                return _("messages.errors.unreadable_file.message", name=name, reason=reason)
            ErrorDialog(self, "messages.errors.unreadable_file.title", _message).show_nonmodal()
        elif orig.lower().endswith(".nfo"):
            self._open_nfo_for_edit(entry)
        elif entry is comic_info_entry(self._state):
            self._open_comicinfo_for_edit(entry)
        else:
            _open_file_with_default_app(
                entry,
                state=self._state,
                on_modified_callback=lambda nb, e=entry: self._non_image_modified.emit(e, nb),
                parent=self,
            )

    def _open_nfo_for_edit(self, entry: dict):
        from modules.qt.nfo_dialog_qt import show_nfo_edit_dialog
        from modules.qt.undo_redo import entry_key

        key = entry_key(entry)

        def _edit_fn(new_filename: str, new_content: str):
            self._commit_annex_text(key, new_filename, new_content.encode("utf-8"))

        show_nfo_edit_dialog(self, entry, _edit_fn, self._state)

    def _open_comicinfo_for_edit(self, entry: dict):
        from modules.qt.comicinfo_dialog_qt import show_comicinfo_edit_dialog
        from modules.qt.undo_redo import entry_key

        key = entry_key(entry)

        def _edit_fn(new_filename: str, xml_bytes: bytes):
            self._commit_comicinfo(key, new_filename, xml_bytes)

        show_comicinfo_edit_dialog(self, entry, _edit_fn, self._state)

    def _entry_by_key(self, key):
        """Entrée du document portant le jeton `key` (undo_redo.entry_key),
        None si elle n'y est plus. Un éditeur non modal retrouve ainsi sa page
        à la validation, même recréée entre-temps par un Annuler (qui lui
        redonne son jeton, mais pas le même objet)."""
        if key is None:
            return None
        from modules.qt.undo_redo import entry_key
        return next((e for e in self._state.images_data if entry_key(e) == key), None)

    def _append_annex_entry(self, filename: str, data: bytes):
        from modules.qt.archive_names import IMAGE_EXTS
        from modules.qt.entries import create_entry
        entry = create_entry(filename, data, IMAGE_EXTS)
        if entry is None:
            return None
        entry["source_archive"] = "loose"
        self._state.images_data.append(entry)
        return entry

    def _commit_annex_text(self, key, new_filename: str, new_bytes: bytes):
        """Validation de l'éditeur NFO (création : key=None). L'entrée éditée
        est retrouvée par son jeton au moment de la validation : la fenêtre est
        non modale, l'entrée a pu être supprimée ou recréée entre-temps, et un
        texte écrit dans l'ancien objet serait perdu sans avertissement. Si elle
        n'est plus dans le document, le texte y est ajouté comme nouveau
        fichier. Opération en cours sur le document : appliquée à sa fin."""
        st = self._state
        if st.operation_running():
            st.run_when_idle(lambda: self._commit_annex_text(key, new_filename, new_bytes))
            return
        from modules.qt.comic_info import sync_pages_in_xml_data
        self.save_state()
        target = self._entry_by_key(key)
        if target is None:
            target = self._append_annex_entry(new_filename, new_bytes)
            if target is None:
                return
        target["orig_name"] = new_filename
        target["bytes"] = new_bytes
        st.modified = True
        sync_pages_in_xml_data(st)
        self.save_state()
        self._canvas.render_mosaic()
        self._refresh_title()
        self._update_status_bar()
        self._refresh_toolbar_states()

    def _on_comic_info_backup(self, st):
        """ComicInfo.xml abîmé réécrit dans le document de ce panneau
        (comic_info.replace_comic_info_bytes) : l'utilisateur apprend que
        son contenu a été récupéré et où l'original est gardé. Le signal
        est global : seul le panneau dont c'est le state répond."""
        if st is not self._state:
            return
        name = getattr(st, "comic_info_backup_name", None)
        if not name:
            return
        from modules.qt.dialogs_qt import InfoDialog
        # Réparation faite à l'ouverture (comic_info.repair_comic_info_on_open) :
        # le texte invite à enregistrer pour la garder
        key = ("dialogs.comicinfo_repaired.message_on_open"
               if getattr(st, "comic_info_repaired_on_open", False)
               else "dialogs.comicinfo_repaired.message")
        InfoDialog(self, "dialogs.comicinfo_repaired.title",
                   lambda k=key, n=name: _(k, name=n)).show_nonmodal()

    def _commit_comicinfo(self, key, new_filename: str, xml_bytes: bytes):
        """Validation de l'éditeur ComicInfo.xml (création : key=None). Comme
        _commit_annex_text, l'entrée est retrouvée par son jeton ; à défaut,
        par le ComicInfo.xml présent dans le document (apparu entre-temps, par
        exemple par ComicVine — un second fichier homonyme serait refusé à
        l'enregistrement) ; à défaut, il est ajouté. Sans cela, l'onglet
        Métadonnées montrerait un XML absent du document."""
        st = self._state
        if st.operation_running():
            st.run_when_idle(lambda: self._commit_comicinfo(key, new_filename, xml_bytes))
            return
        from modules.qt.comic_info import sync_pages_in_xml_data, comic_info_entry
        self.save_state()
        target = self._entry_by_key(key)
        if target is None:
            target = comic_info_entry(st)
        if target is None:
            target = self._append_annex_entry(new_filename, xml_bytes)
            if target is None:
                return
        else:
            # ComicInfo.xml abîmé remplacé : original gardé en annexe
            from modules.qt.comic_info import replace_comic_info_bytes
            replace_comic_info_bytes(st, target, xml_bytes)
        target["orig_name"] = new_filename
        target["bytes"] = xml_bytes
        st.modified = True
        sync_pages_in_xml_data(st)
        self._reload_comicinfo_metadata()
        self.save_state()
        self._canvas.render_mosaic()
        self._refresh_title()
        self._update_status_bar()
        self._refresh_toolbar_states()
        self._update_tabs()

    def _reload_comicinfo_metadata(self):
        """Relit st.comic_metadata depuis le ComicInfo.xml du document et
        rafraîchit l'onglet."""
        from modules.qt.comic_info import sync_comic_metadata
        try:
            sync_comic_metadata(self._state, force=True)
        except Exception:
            pass  # repli : métadonnées absentes, l'onglet Métadonnées signale le ComicInfo.xml illisible
        if hasattr(self, '_metadata_tab'):
            self._metadata_tab.refresh()

    def _set_page_marks(self, entries=None, **marks):
        """Type de page / double page (comic_info.set_page_marks, `marks` :
        page_type= et/ou double_page=) des pages `entries`, à défaut des pages
        sélectionnées dans la mosaïque. Commande Images → Type de page et
        tableau Pages de l'onglet Métadonnées. Sans effet pendant une
        opération en arrière-plan sur le document."""
        st = self._state
        if st.operation_running():
            return
        from modules.qt.comic_info import selected_page_entries, set_page_marks
        if entries is None:
            entries = selected_page_entries(st)
        if not entries:
            return
        count_before = len(st.images_data)
        self.save_state()
        if not set_page_marks(st, entries, **marks):
            return
        self.save_state()
        from modules.qt.metadata_signal import metadata_pages_signal
        metadata_pages_signal.emit(st)
        if len(st.images_data) != count_before:
            # ComicInfo.xml abîmé : son original gardé en annexe
            # (replace_comic_info_bytes) est une vignette de plus
            self._canvas.render_mosaic()
        # Vignettes et minimap redessinées (badge et grisé d'une page « Supprimée »)
        self._repaint_deleted_page_marks()
        # Info-bulle d'une vignette restée sous le curseur : type de page à jour
        self._canvas.refresh_item_tooltip()
        if self._skip_deleted_pages():
            # Pages « Supprimée » sautées par la visionneuse : paires et libellé
            # d'une visionneuse ouverte suivent le nouveau type
            from modules.qt.image_viewer_qt import refresh_image_viewers_skip_deleted_pages
            refresh_image_viewers_skip_deleted_pages()
        self._refresh_title()
        self._update_status_bar()
        self._refresh_toolbar_states()

    def _show_nfo_dialog(self):
        from modules.qt.nfo_dialog_qt import show_nfo_dialog

        def _inject_nfo(filename: str, content: str):
            self._commit_annex_text(None, filename, content.encode("utf-8"))

        show_nfo_dialog(self, _inject_nfo, self._state)

    def _edit_comicinfo(self):
        from modules.qt.comicinfo_dialog_qt import show_comicinfo_create_dialog
        from modules.qt.comic_info import has_comic_info_entry

        st = self._state

        if not has_comic_info_entry(st):
            # ── Mode création ──────────────────────────────────────────────────
            def _inject_fn(filename: str, xml_bytes: bytes):
                self._commit_comicinfo(None, filename, xml_bytes)

            show_comicinfo_create_dialog(self, _inject_fn, st)
        else:
            # ── Mode édition ───────────────────────────────────────────────────
            from modules.qt.comic_info import comic_info_entry
            entry = comic_info_entry(st)
            if entry is None:
                return
            self._open_comicinfo_for_edit(entry)

    def _create_comicinfo_from_comicbookinfo(self):
        """Bouton de l'onglet Métadonnées : crée le ComicInfo.xml du document à
        partir des métadonnées ComicBookInfo du commentaire d'archive du
        fichier ouvert (comic_info.comicbookinfo_meta). Le commentaire est
        gardé (recopié à l'enregistrement). Sans effet pendant une opération
        en arrière-plan, si un ComicInfo.xml est apparu entre-temps, ou si le
        commentaire n'a plus de ComicBookInfo. Point d'Annuler avant et
        après."""
        st = self._state
        if st.operation_running() or not st.current_file:
            return
        from modules.qt.comic_info import (document_comicbookinfo, has_comic_info_entry,
                                           write_comic_metadata_from_comicbookinfo)
        if has_comic_info_entry(st):
            return
        meta = document_comicbookinfo(st)
        if not meta:
            return
        self.save_state()
        write_comic_metadata_from_comicbookinfo(st, meta)
        self.save_state()
        self._canvas.render_mosaic()
        self._refresh_title()
        self._update_status_bar()
        self._refresh_toolbar_states()
        self._update_tabs()

    def _change_apikey(self):
        from modules.qt.config_manager import get_config_manager
        from modules.qt.comicvine_apikey_dialog_qt import show_apikey_dialog
        show_apikey_dialog(self, get_config_manager())

    def _fetch_metadata(self):
        from modules.qt.config_manager import get_config_manager
        from modules.qt.comicvine_apikey_dialog_qt import show_apikey_dialog
        cfg = get_config_manager()
        api_key = cfg.get_comicvine_api_key()
        if not api_key:
            dlg = show_apikey_dialog(self, cfg)
            dlg.accepted.connect(self._fetch_metadata)
            return
        from modules.qt.comicvine_url_dialog_qt import show_comicvine_url_dialog
        show_comicvine_url_dialog(self, self._state, api_key,
                                  on_done=self._on_comicvine_metadata_done)

    def _on_comicvine_metadata_done(self):
        self.save_state()
        self._render_mosaic_invalidating()
        self._refresh_toolbar_states()
        self._update_tabs()

    def _check_comicvine_updates(self, busy_widget=None):
        from modules.qt.comic_info import get_source_comicvine_issue_id
        issue_id = get_source_comicvine_issue_id(self._state.comic_metadata if self._state else None)
        if not issue_id:
            return
        from modules.qt.config_manager import get_config_manager
        from modules.qt.comicvine_apikey_dialog_qt import show_apikey_dialog
        cfg = get_config_manager()
        api_key = cfg.get_comicvine_api_key()
        if not api_key:
            dlg = show_apikey_dialog(self, cfg)
            dlg.accepted.connect(lambda: self._check_comicvine_updates(busy_widget))
            return
        from modules.qt.comicvine_update_check_qt import show_comicvine_update_check
        show_comicvine_update_check(self, self._state, api_key, issue_id,
                                    on_done=self._on_comicvine_metadata_done,
                                    busy_widget=busy_widget)

