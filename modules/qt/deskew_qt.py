"""
modules/qt/deskew_qt.py — Redressage automatique (deskew) des images sélectionnées

Détecte et corrige l'inclinaison de chaque image sélectionnée via
modules.qt.deskew (Hough), sans fenêtre de prévisualisation. Complémentaire du
redressage manuel (straighten_viewer_qt.py) — aucun des deux ne remplace l'autre.

Point d'entrée public :
  deskew_selected_qt(callbacks)
"""

import threading

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea,
    QWidget, QFrame,
)
from PySide6.QtCore import Qt, QThread, Signal

from modules.qt import state as _state_module
from modules.qt.deskew import deskew_entry, STRAIGHTENED, ALREADY_STRAIGHT, NOT_MEASURABLE
from modules.qt.error_log import log_if_unexpected
from modules.qt.localization import _
from modules.qt.temp_files import exception_text
from modules.qt.state import get_current_theme
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.canvas_overlay_qt import show_canvas_text as _show_canvas_text, hide_canvas_text as _hide_canvas_text
from modules.qt.app_window_qt import AppWindowMixin
from modules.qt.utils import dispose_qthread, register_cancel_on_close, unregister_cancel_on_close
from modules.qt.viewer_busy import pending_page_work_refused


# ─────────────────────────────────────────────────────────────────────────────
# Fenêtre de résumé
# ─────────────────────────────────────────────────────────────────────────────

class _DeskewSummaryDialog(AppWindowMixin, QDialog):
    """Résumé final : nombre de pages redressées, puis une section par cas de
    page laissée telle quelle, chacune avec son libellé et la liste des
    pages : mesurées déjà droites (straight_names), inclinaison non mesurable
    (unmeasured_names), erreur avec sa cause (error_lines)."""

    def __init__(self, parent, success_count, straight_names, unmeasured_names=(),
                 error_lines=()):
        super().__init__(parent)
        self._setup_window()
        self.set_window_title("dialogs.deskew_summary.title")
        self._success_count = success_count
        self.setFixedWidth(480)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(8)

        self._msg_lbl = QLabel()
        self._msg_lbl.setTextFormat(Qt.PlainText)
        self._msg_lbl.setWordWrap(True)
        self._msg_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._msg_lbl)

        self._list_labels  = []
        # (libellé de section, clé de son texte, nombre de pages)
        self._section_labels = []
        for key, names in (("dialogs.deskew_summary.already_straight", list(straight_names)),
                           ("dialogs.deskew_summary.not_measurable", list(unmeasured_names)),
                           ("dialogs.deskew_summary.errors", list(error_lines))):
            if not names:
                continue
            section_lbl = QLabel()
            section_lbl.setTextFormat(Qt.PlainText)
            section_lbl.setWordWrap(True)
            section_lbl.setAlignment(Qt.AlignCenter)
            layout.addWidget(section_lbl)
            self._section_labels.append((section_lbl, key, len(names)))
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.StyledPanel)
            scroll.setFixedHeight(min(220, 30 + 20 * len(names)))
            content = QWidget()
            content_layout = QVBoxLayout(content)
            content_layout.setContentsMargins(8, 6, 8, 6)
            content_layout.setSpacing(2)
            for name in names:
                # Nom de membre d'archive : texte brut, jamais interprété en
                # HTML (une balise <img> ferait contacter un serveur à l'affichage)
                lbl = QLabel()
                lbl.setTextFormat(Qt.PlainText)
                lbl.setText(f"• {name}")
                lbl.setWordWrap(True)
                lbl.setAlignment(Qt.AlignCenter)
                content_layout.addWidget(lbl)
                self._list_labels.append(lbl)
            content_layout.addStretch()
            scroll.setWidget(content)
            layout.addWidget(scroll)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._ok_btn = QPushButton()
        self._ok_btn.setFixedWidth(100)
        self._ok_btn.setDefault(True)
        self._ok_btn.clicked.connect(self.accept)
        btn_row.addWidget(self._ok_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self._connect_language()
        self._ok_btn.setFocus()

    def _retranslate(self):
        theme = get_current_theme()
        self.setStyleSheet(f"QDialog {{ background: {theme['bg']}; color: {theme['text']}; }}")
        font = _get_current_font(10)
        btn_style = (
            f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 4px 8px; }} "
            f"QPushButton:hover {{ background: {theme['separator']}; }}"
        )

        self._msg_lbl.setText(_("dialogs.deskew_summary.message", success=self._success_count))
        self._msg_lbl.setFont(font)
        # setFixedWidth(480) + WordWrap : sizeHint sous-estime la hauteur réelle
        # sur plusieurs lignes (calcul comme une seule ligne large) — impose la
        # hauteur exacte plutôt que de compter sur adjustSize()/sizeHint seuls.
        self._msg_lbl.setMinimumHeight(self._msg_lbl.heightForWidth(480 - 40))

        for section_lbl, key, count in self._section_labels:
            section_lbl.setText(_(key, count=count))
            section_lbl.setFont(font)
            section_lbl.setMinimumHeight(section_lbl.heightForWidth(480 - 40))

        for lbl in self._list_labels:
            lbl.setFont(font)

        self._ok_btn.setText(_("buttons.ok"))
        self._ok_btn.setFont(font)
        self._ok_btn.setStyleSheet(btn_style)


# ─────────────────────────────────────────────────────────────────────────────
# Worker thread
# ─────────────────────────────────────────────────────────────────────────────

_active_workers: list = []  # anti-GC : maintient les workers en vie jusqu'à leur destruction Qt


class _DeskewWorker(QThread):
    progress  = Signal(int)
    done      = Signal()
    cancelled = Signal()

    def __init__(self, entries, state):
        super().__init__()
        self.setObjectName("DeskewWorker")
        self._entries   = entries
        self._state     = state
        self._cancelled = threading.Event()
        self.straight_names: list = []     # mesurées déjà droites
        self.unmeasured_names: list = []   # aucun angle fiable : peuvent être penchées
        self.errors: list = []   # « nom: cause » des pages en erreur
        self.success_count = 0
        self.straightened = []   # pages réellement modifiées, par identité

    def run(self):
        # Erreur imprévue hors de la boucle protégée : un signal de fin est
        # toujours émis (traité comme une annulation : pages restaurées),
        # sinon l'opération ne serait jamais terminée (end_operation) et le
        # document resterait impossible à modifier ou à enregistrer. Relancée
        # pour le journal des erreurs.
        try:
            self._run()
        except Exception:
            self.cancelled.emit()
            raise

    def _run(self):
        total = len(self._entries)
        for idx, entry in enumerate(self._entries):
            if self._cancelled.is_set():
                self.cancelled.emit()
                return
            try:
                # state=None : pas de mise à jour de ComicInfo.xml depuis ce
                # thread, elle est faite à la fin (_run_deskew.on_finished)
                outcome = deskew_entry(entry, None)
            except Exception as e:
                # Vraie erreur, à ne pas présenter comme une page sans
                # inclinaison détectée
                log_if_unexpected(e)
                outcome = None
                self.errors.append(f"{entry.get('orig_name', '?')}: {exception_text(e)}")
            if outcome == STRAIGHTENED:
                self.success_count += 1
                self.straightened.append(entry)
            elif outcome == ALREADY_STRAIGHT:
                self.straight_names.append(entry.get("orig_name", "?"))
            elif outcome == NOT_MEASURABLE:
                self.unmeasured_names.append(entry.get("orig_name", "?"))
            if self._cancelled.is_set():
                self.cancelled.emit()
                return
            entry["qt_pixmap_large"] = None
            entry["qt_qimage_large"] = None
            self.progress.emit(int((idx + 1) / total * 100))
        self.done.emit()


# ─────────────────────────────────────────────────────────────────────────────
# Lancement du worker avec overlay
# ─────────────────────────────────────────────────────────────────────────────

def _run_deskew(entries, callbacks):
    from modules.qt.web_import_qt import _show_cancel_item

    state              = callbacks.get('state') or _state_module.state
    save_state_fn      = callbacks.get('save_state',         lambda: None)
    update_button_text = callbacks.get('update_button_text', lambda: None)
    refresh_status_fn  = callbacks.get('refresh_status',     lambda: None)
    canvas             = callbacks.get('canvas')
    parent             = callbacks.get('parent')

    item_holder   = [None]
    cancel_holder = [None]
    worker_ref    = [None]
    released      = [False]

    def _show(pct):
        if worker_ref[0] is None:
            return
        _show_canvas_text(canvas, _("labels.deskewing", percent=pct), item_holder)
        _show_cancel_item(canvas, f"[ {_('buttons.cancel')} ]", cancel_holder, _cancel,
                          anchor_lbl=item_holder[0])

    def _hide():
        _hide_canvas_text(canvas, item_holder)
        _hide_canvas_text(canvas, cancel_holder)

    def _cancel():
        w = worker_ref[0]
        if w is None:
            return
        w._cancelled.set()
        worker_ref[0] = None
        _hide()
        # Pas de rollback ici : le worker peut être en train d'écrire les bytes
        # d'une page (restore_state_qt réutilise les mêmes dicts d'entrées), et
        # cette écriture tardive survivrait au rollback. Il est fait dans
        # _finish_cancel, une fois le worker sorti de sa boucle.

    def _release_worker():
        # Appelée une seule fois, y compris depuis le finally d'une fin
        # interrompue par une exception
        if released[0]:
            return
        released[0] = True
        unregister_cancel_on_close(canvas, _cancel)
        state.end_operation(worker)
        update_button_text()
        if worker in _active_workers:
            _active_workers.remove(worker)
        dispose_qthread(worker)

    def _document_changed():
        # Document fermé ou remplacé pendant le traitement : l'état et
        # l'historique du panneau sont ceux d'un autre document, à ne pas
        # toucher (voir AppState.doc_generation).
        if state.doc_generation != doc_generation:
            return True
        return False

    def _finish_cancel():
        try:
            if not _document_changed():
                rollback = callbacks.get('rollback')
                if rollback:
                    rollback()
        finally:
            _release_worker()

    def on_progress(pct):
        _show(pct)

    def on_finished():
        if worker_ref[0] is None:
            # Annulé après le traitement de la dernière page : done est émis
            # au lieu de cancelled, le rollback reste à faire.
            _finish_cancel()
            return
        worker_ref[0] = None
        _hide()
        if _document_changed():
            _release_worker()
            return
        # finally : une exception dans cette fin ne laisse jamais le document
        # verrouillé (opération jamais terminée)
        try:
            # Aucune page redressée : le document n'a pas changé
            if worker.straightened:
                state.modified = True
            # Dimensions des pages redressées dans <Pages> de ComicInfo.xml :
            # mises à jour ici, sur le thread Qt, jamais par le worker, et avant
            # le save_state de fin pour que l'état enregistré les contienne.
            from modules.qt.comic_info import get_page_image_index, update_page_entries_in_xml_data
            pairs = [(get_page_image_index(state, e), e) for e in worker.straightened]
            pairs = [(i, e) for i, e in pairs if i is not None]
            if pairs:
                update_page_entries_in_xml_data(state, pairs)
            # Vignettes retrouvées par identité dans images_data au moment de
            # la fin : la position des pages a pu changer pendant le traitement.
            positions = {id(e): i for i, e in enumerate(state.images_data)}
            for entry in entries:
                real_idx = positions.get(id(entry))
                if real_idx is not None:
                    canvas.refresh_thumbnail(real_idx)
            canvas.refresh_duplicate_overlay()
            update_button_text()
            refresh_status_fn()
            save_state_fn()
            # Visionneuse ouverte sur ce panneau : elle afficherait encore
            # l'image d'avant le redressage
            from modules.qt.image_viewer_qt import refresh_image_viewers_after_external_undo_redo
            refresh_image_viewers_after_external_undo_redo(state)
            _DeskewSummaryDialog(parent, worker.success_count, worker.straight_names,
                                 worker.unmeasured_names, worker.errors).show_nonmodal()
        finally:
            _release_worker()

    def on_cancelled():
        # Sans clic sur Annuler (erreur imprévue du worker) : le texte de
        # progression est encore affiché
        worker_ref[0] = None
        _hide()
        _finish_cancel()

    worker = _DeskewWorker(entries, state)
    worker_ref[0] = worker
    doc_generation = state.doc_generation
    _active_workers.append(worker)
    # Fermeture du fichier pendant le traitement : même effet qu'Annuler (le
    # rollback de _finish_cancel est alors sauté, le document ayant changé)
    register_cancel_on_close(canvas, _cancel)
    # Annuler/Refaire sans effet tant que le worker modifie les pages
    state.begin_operation(worker)
    update_button_text()
    worker.progress.connect(on_progress)
    worker.done.connect(on_finished)
    worker.cancelled.connect(on_cancelled)
    _show(0)
    worker.start()


# ─────────────────────────────────────────────────────────────────────────────
# Point d'entrée public
# ─────────────────────────────────────────────────────────────────────────────

def deskew_selected_qt(callbacks):
    """Redresse automatiquement les images sélectionnées (une par une, un seul
    point d'undo/redo pour tout le lot). Grisé côté UI si aucune sélection."""
    state = callbacks.get('state') or _state_module.state
    if not state.selected_indices:
        return

    entries = []
    for idx in sorted(state.selected_indices):
        if idx < len(state.images_data) and state.images_data[idx].get("is_image") \
                and not state.images_data[idx].get("is_corrupted"):
            entries.append(state.images_data[idx])
    if not entries:
        return
    if pending_page_work_refused(callbacks.get('parent') or callbacks.get('canvas'), state, entries):
        return

    callbacks['save_state']()
    _run_deskew(entries, callbacks)
