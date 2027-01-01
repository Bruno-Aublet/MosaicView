"""
modules/qt/batch_page_size_qt.py — Lot « Redimensionner les pages des
BD » : largeur ou hauteur d'une page simple, pour toutes les BD d'un ou plusieurs
dossiers. Aucune page n'est jamais agrandie.

La réduction d'une BD est dans page_dimensions.resize_cbz_pages (règles en tête
de ce module) ; ici, le choix de la dimension, la boucle, les questions, le
journal et le résumé, avec les briques communes des lots (batch_dialogs_qt) et la
copie de travail des BD d'un autre format que CBZ (batch_page_weight_qt).

Le lot se fait en deux passes. Une BD dont des pages demandent l'avis de
l'utilisateur (page_multiples.PagesCase.asks) n'est pas touchée par la première :
ses dimensions et ses vignettes sont gardées. Une seule fenêtre
(_QuestionsDialog) pose ensuite toutes les questions, BD par BD, sans rien
relire ; la seconde passe traite ces BD une fois les réponses validées. Le résumé
s'affiche une seule fois, à la toute fin, lot annulé compris.

Fonctions publiques :
  batch_resize_pages(parent, callbacks)       menu Fichier > Batch
  resize_pages_in(parent, dirs, callbacks)    dépôt de dossiers
"""

import html
import os
from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (QApplication, QBoxLayout, QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QWidget)

from modules.qt.app_window_qt import QuestionWindowMixin
from modules.qt.archive_type_detector import detect_archive_type
from modules.qt.batch_dialogs_qt import (
    _ask_batch_directory, _batch_shutdown, _claim_file, _ConfirmDialog,
    _emit_first_page_thumbnail, _failure_text, _files_explanation, _interruptible_zip_writer,
    _is_disk_full,
    _name_and_size, _ProgressDialog, _raise_if_batch_stopped, _RecompressSummaryDialog,
    _refuse_if_batch_running, _register_batch, _start_batch_claims, _start_batch_thread,
    _stop_for_disk_full, _system_files_line, _ThreadSignals, _unregister_batch,
    _update_open_comics_compression, _write_system_files, log_line, log_title,
    register_waiting_batch, unregister_waiting_batch, write_sections,
)
from modules.qt.batch_page_weight_qt import (_KEPT_BOOK, _KEPT_TO_CONVERT, _TO_CONVERT_EXTS,
                                             _comics_of, _compress_comic)
from modules.qt.config_manager import get_config_manager
from modules.qt.conversion_dialogs_qt import conversion_failure_text
from modules.qt.dialogs_qt import ConfirmYNDialog, ErrorDialog
from modules.qt.error_log import log_if_unexpected
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.localization import _
from modules.qt.page_dimensions import resize_cbz_pages
from modules.qt.page_multiples import HEIGHT, WIDTH, PagesCase
from modules.qt.page_multiples_qt import PagesCaseView
from modules.qt.state import get_current_theme
from modules.qt.temp_files import exception_text, unique_log_path
from modules.qt.utils import (file_signature, format_file_size, setup_lineedit_context_menu,
                              wrap_to_width, zip_compression_kwargs)

# Motif, dans le journal, d'une BD dont les questions sont restées sans décision
_KEPT_UNUSUAL = "dialogs.batch_page_size.kept_unusual"


def _button_style(theme):
    return (f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 4px 10px; }} "
            f"QPushButton:hover {{ background: {theme['separator']}; }} "
            f"QPushButton:disabled {{ color: {theme.get('disabled', '#aaaaaa')}; }}")


# ─────────────────────────────────────────────────────────────────────────────
# Réglage
# ─────────────────────────────────────────────────────────────────────────────

class _SizeChoice(QWidget):
    """Réglage de la fenêtre de confirmation : largeur ou hauteur d'une page
    simple (remplir l'une vide l'autre : les BD ont des proportions différentes),
    et détection des pages multiples, cochée à chaque ouverture. ready : émis
    avec vrai quand une dimension est saisie, faux sinon ; resized : émis quand
    la hauteur du réglage change."""

    ready = Signal(bool)
    resized = Signal()

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        # Les deux dimensions côte à côte, ou l'une sous l'autre si la largeur
        # manque (retranslate)
        self._row = QBoxLayout(QBoxLayout.LeftToRight)
        self._row.setSpacing(16)
        self._row.addStretch()
        self._labels, self._edits = [], []
        self._or = QLabel()
        self._or.setTextFormat(Qt.PlainText)
        for axis in (WIDTH, HEIGHT):
            if axis == HEIGHT:
                self._row.addWidget(self._or, 0, Qt.AlignCenter)
            label = QLabel()
            label.setTextFormat(Qt.PlainText)
            edit = QLineEdit()
            edit.setFixedWidth(80)
            edit.setValidator(QIntValidator(1, 99999, self))
            setup_lineedit_context_menu(edit)
            edit.textChanged.connect(lambda text, a=axis: self._on_text(a, text))
            unit = QLabel("px")
            part = QHBoxLayout()
            part.setSpacing(6)
            for widget in (label, edit, unit):
                part.addWidget(widget)
            self._row.addLayout(part)
            self._row.setAlignment(part, Qt.AlignCenter)
            self._labels += [label, unit]
            self._edits.append(edit)
        self._row.addStretch()
        layout.addLayout(self._row)
        self.detect = QCheckBox()
        self.detect.setChecked(True)
        self.detect.toggled.connect(self._on_detect)
        layout.addWidget(self.detect, alignment=Qt.AlignCenter)
        self._warning = self._text_label(layout)
        self._warning.hide()
        self._note_unusual = self._text_label(layout)
        self._tracked = False

    @staticmethod
    def _text_label(layout):
        label = QLabel()
        label.setTextFormat(Qt.PlainText)
        label.setAlignment(Qt.AlignCenter)
        label.setWordWrap(True)
        layout.addWidget(label)
        return label

    def _on_text(self, axis, text):
        if text.strip():
            self._edits[1 - axis].clear()
        self.ready.emit(self.target()[0] is not None)

    def _on_detect(self, checked):
        self._warning.setVisible(not checked)
        self._note_unusual.setVisible(checked)
        self.resized.emit()
        self.window().refit()

    def target(self):
        """(dimension demandée, axe), (None, WIDTH) sans saisie valable."""
        for axis, edit in enumerate(self._edits):
            text = edit.text().strip()
            if text.isdecimal() and int(text) > 0:
                return int(text), axis
        return None, WIDTH

    def set_focus(self):
        self._edits[WIDTH].setFocus()

    def retranslate(self, theme, width):
        color = f"color: {theme['text']};"
        texts = [
            (self._warning, "dialogs.batch_page_size.no_detection_warning", _get_current_font(9),
             "color: red;"),
            (self._note_unusual, "dialogs.batch_page_size.note_unusual", _get_current_font(9),
             color),
        ]
        for label, key, font, style in texts:
            label.setText(_(key))
            label.setFont(font)
            label.setStyleSheet(style)
            # Largeur fixe : sizeHint d'un QLabel à retour à la ligne
            # sous-estime sa hauteur. Remise à 0 d'abord : heightForWidth ne
            # descend pas sous le minimum déjà posé
            label.setMinimumHeight(0)
            label.setMinimumHeight(label.heightForWidth(width))
        self._labels[0].setText(_("dialogs.reduce_size.width_label"))
        self._labels[2].setText(_("dialogs.reduce_size.height_label"))
        self._or.setText(_("dialogs.batch_settings.or"))
        for label in (*self._labels, self._or):
            label.setFont(_get_current_font(10))
            label.setStyleSheet(color)
        for edit in self._edits:
            edit.setFont(_get_current_font(10))
            edit.setStyleSheet(
                f"QLineEdit {{ background: {theme['entry_bg']}; color: {theme['text']}; "
                f"border: 1px solid #aaaaaa; padding: 2px; }}")
        # 4 espaces de 6 px dans les deux parties, 16 px de chaque côté de
        # chacune
        needed = (sum(label.sizeHint().width() for label in (*self._labels, self._or))
                  + sum(edit.width() for edit in self._edits) + 4 * 6 + 4 * 16)
        stacked = needed > width
        self._row.setDirection(QBoxLayout.TopToBottom if stacked else QBoxLayout.LeftToRight)
        self._row.setSpacing(6 if stacked else 16)
        self.detect.setFont(_get_current_font(10))
        # Place de la case et de sa marge déduite
        self.detect.setText(wrap_to_width(_("dialogs.reduce_size.multi_page_width"),
                                          self.detect.fontMetrics(), width - 30))
        self.detect.setStyleSheet(
            f"QCheckBox {{ background: {theme['bg']}; color: {theme['text']}; }}")
        tip = self.window()._overlay_tip
        if not self._tracked:
            tip.track(self.detect)
            self._tracked = True
        tip.set_tracked_html(
            '<table style="max-width:360px;white-space:normal;"><tr><td>'
            f'{html.escape(_("dialogs.reduce_size.multi_page_width_tooltip"))}'
            '</td></tr></table>', self.detect)
        tip.force_refresh_visible(self.detect)


def _size_explanation():
    """Partie « Dimensions » des explications repliées."""
    return (_("dialogs.batch_settings.dimensions"),
            [_("dialogs.reduce_size.page_width_info"), _("dialogs.batch_page_size.note")])


def batch_resize_pages(parent, callbacks):
    """Menu Fichier > Batch : dossier demandé, puis resize_pages_in."""
    _ask_batch_directory(parent, "menu.batch_page_size",
                         lambda d: resize_pages_in(parent, [d], callbacks))


def resize_pages_in(parent, dirs, callbacks):
    """Fenêtre de confirmation (dimension, détection des pages multiples,
    Corbeille ou suppression définitive), puis le lot, sur les BD des dossiers
    `dirs`, sous-dossiers compris."""
    dirs = [os.path.normpath(d) for d in dirs]
    files, left_aside = _comics_of(dirs)
    if not files:
        ErrorDialog(parent, "dialogs.batch_recompress.no_files_title",
                    lambda d=", ".join(dirs): _("dialogs.batch_page_weight.no_files_message",
                                                directory=d)).show_nonmodal()
        return
    if _refuse_if_batch_running(parent, files):
        return

    def explanations():
        return [_size_explanation(),
                _files_explanation(dirs, _("dialogs.batch_page_clean.format_note"))]

    choice = _SizeChoice()
    dlg = _ConfirmDialog(
        parent,
        title_key    = "menu.batch_page_size",
        msg_key      = "dialogs.batch_settings.summary",
        count        = len(files),
        directory    = ", ".join(dirs),
        total_size   = sum(os.path.getsize(f) for f in files),
        checkbox_key = "dialogs.batch_page_weight.checkbox_permanent_delete",
        tooltip_key  = "tooltip.batch_page_size_permanent_delete",
        start_key    = "dialogs.batch_recompress.start_button",
        callbacks    = callbacks,
        files        = files,
        details_fn   = lambda: [_("dialogs.batch_settings.saved_as_cbz")],
        choice       = choice,
        explain_fn   = explanations,
    )
    dlg.explain_disabled("tooltip.batch_dimension_first")
    choice.ready.connect(dlg.set_start_enabled)
    dlg.set_start_enabled(False)

    def _on_confirm_done():
        target, axis = choice.target()
        if dlg.confirmed and target is not None:
            _ResizeBatch(parent, dirs, callbacks, target, axis, choice.detect.isChecked(),
                         dlg.permanent_delete, left_aside).start(files)

    dlg.finished.connect(lambda _result: _on_confirm_done())
    dlg.show_nonmodal()
    choice.set_focus()


# ─────────────────────────────────────────────────────────────────────────────
# Questions posées à la fin de la première passe
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class _Aside:
    """BD mise de côté par la première passe, intacte. signature :
    utils.file_signature du fichier examiné ; case : questions et réponses."""
    path: str
    signature: tuple
    case: PagesCase


class _QuestionsDialog(QuestionWindowMixin, QDialog):
    """Questions sur les BD mises de côté : une BD à la fois, avec retour en
    arrière. Rien n'est modifié avant « Appliquer mes choix », grisé tant qu'une
    BD n'a pas été affichée ou qu'une question attend sa réponse."""

    result_signal = Signal(bool)    # vrai : appliquer les choix ; faux : tout laisser intact

    def __init__(self, parent, asides):
        super().__init__(parent)
        self._setup_window(close_answer=False)
        self.set_window_title("dialogs.outliers.title")
        self._asides = asides
        self._index = 0
        self._confirming = False
        self.resize(640, 560)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)
        self._position = self._label(layout)
        self._name = self._label(layout)
        self._message = self._label(layout)
        self._view = PagesCaseView()
        self._view.changed.connect(self._update_state)
        layout.addWidget(self._view, stretch=1)
        self._skip = QCheckBox()
        self._skip.toggled.connect(self._on_skip)
        layout.addWidget(self._skip, alignment=Qt.AlignCenter)

        self._previous = QPushButton()
        self._previous.clicked.connect(lambda _checked=False: self._show(self._index - 1))
        self._next = QPushButton()
        self._next.clicked.connect(lambda _checked=False: self._show(self._index + 1))
        self._remaining = self._label(None)
        self._apply = QPushButton()
        self._apply.clicked.connect(lambda _checked=False: self._answer(True))
        self._skip_all = QPushButton()
        self._skip_all.clicked.connect(lambda _checked=False: self._ask_skip_all())
        self._buttons = (self._previous, self._next, self._apply, self._skip_all)
        for pair, below in (((self._previous, self._next), self._remaining),
                            ((self._apply, self._skip_all), None)):
            row = QHBoxLayout()
            row.addStretch()
            for button in pair:
                button.setAutoDefault(False)
                row.addWidget(button)
            row.addStretch()
            layout.addLayout(row)
            if below is not None:
                layout.addWidget(below)
        # Une seule BD : ni navigation, ni case, le bouton suffit pour la laisser
        for widget in (self._position, self._skip, self._previous, self._next, self._remaining):
            widget.setVisible(len(asides) > 1)

        self._show(0)
        self._connect_language()

    @staticmethod
    def _label(layout):
        label = QLabel()
        # Nom de fichier : texte brut, jamais interprété en HTML
        label.setTextFormat(Qt.PlainText)
        label.setAlignment(Qt.AlignCenter)
        label.setWordWrap(True)
        if layout is not None:
            layout.addWidget(label)
        return label

    # ── Navigation ───────────────────────────────────────────────────────────

    def _show(self, index):
        self._index = index
        case = self._asides[index].case
        case.seen = True
        self._view.show_case(case)
        self._skip.blockSignals(True)
        self._skip.setChecked(case.skip)
        self._skip.blockSignals(False)
        self._update_state()

    def _on_skip(self, checked):
        self._asides[self._index].case.skip = checked
        self._update_state()

    def _update_state(self):
        """Boutons et textes, d'après la BD affichée et toutes les réponses."""
        cases = [aside.case for aside in self._asides]
        case = cases[self._index]
        self._view.setEnabled(not case.skip)
        self._message.setVisible(bool(case.questions()))
        self._previous.setEnabled(self._index > 0)
        self._next.setEnabled(self._index < len(cases) - 1)
        to_see = sum(not c.seen for c in cases)
        to_answer = sum(not c.complete() for c in cases)
        self._apply.setEnabled(not to_see and not to_answer)
        self._position.setText(_("dialogs.batch_page_size.comic_position",
                                 current=self._index + 1, total=len(cases)))
        self._name.setText(os.path.basename(self._asides[self._index].path))
        self._remaining.setText(
            _("dialogs.batch_page_size.comics_to_see", count=to_see) if to_see
            else _("dialogs.batch_page_size.comics_to_answer", count=to_answer) if to_answer
            else "")

    # ── Textes et couleurs ───────────────────────────────────────────────────

    def _apply_theme(self):
        theme = get_current_theme()
        self.setStyleSheet(
            f"QDialog {{ background: {theme['bg']}; color: {theme['text']}; }}"
            f"QFrame {{ background: {theme['toolbar_bg']}; color: {theme['text']}; }}"
            f"QLabel, QCheckBox {{ background: transparent; color: {theme['text']}; }}"
            f"QRadioButton {{ color: {theme['text']}; }}"
            f"QRadioButton:disabled {{ color: {theme['disabled']}; }}")
        for button in self._buttons:
            button.setStyleSheet(_button_style(theme))

    def _retranslate(self):
        self._position.setFont(_get_current_font(10))
        self._name.setFont(_get_current_font(12, bold=True))
        self._message.setText(_("dialogs.outliers.message"))
        self._message.setFont(_get_current_font(10))
        self._remaining.setFont(_get_current_font(10))
        self._skip.setText(_("dialogs.batch_page_size.skip_comic"))
        self._skip.setFont(_get_current_font(10))
        self._previous.setText("◄ " + _("dialogs.batch_page_size.previous_comic"))
        self._next.setText(_("dialogs.batch_page_size.next_comic") + " ►")
        self._apply.setText(_("dialogs.batch_page_size.apply_choices"))
        count = len(self._asides)
        self._skip_all.setText(
            _("dialogs.batch_page_size.skip_all", count=count) if count > 1
            else _("dialogs.batch_page_size.skip_comic"))
        for button in self._buttons:
            button.setFont(_get_current_font(10))
        self._view.retranslate()
        self._update_state()

    # ── Fermeture ────────────────────────────────────────────────────────────

    def _ask_skip_all(self):
        """« Ne modifier aucune », croix et Échap : confirmation, les réponses
        déjà données étant perdues."""
        if self._confirming:
            return
        self._confirming = True

        def on_answer(accepted):
            self._confirming = False
            if accepted:
                self._answer(False)

        ConfirmYNDialog(self, "dialogs.outliers.title",
                        lambda: _("dialogs.batch_page_size.confirm_skip_all")
                        ).ask_async(on_answer)

    def closeEvent(self, event):
        if not self._answered and not self.parent().window().isVisible():
            # Application en cours de fermeture, déjà confirmée : refuser
            # l'empêcherait de se terminer. Aucune réponse, donc aucun résumé.
            self._answered = True
            unregister_waiting_batch(self)
        if self._answered:
            super().closeEvent(event)
            return
        event.ignore()
        self._ask_skip_all()


# ─────────────────────────────────────────────────────────────────────────────
# Le lot
# ─────────────────────────────────────────────────────────────────────────────

class _ResizeBatch:
    """Un lot, de sa première passe à son résumé : réglages, compteurs et BD
    mises de côté, communs aux deux passes.

    Base du lot « Nettoyer et alléger les BD » (batch_clean_qt._CleanBatch), qui
    change les textes, le traitement d'une BD (_treat, _changed, _record), le
    résumé (_show_summary) et le journal (_write_log)."""

    _RUNNING_KEY = "dialogs.batch_page_size.running_title"
    # Textes de la barre des pages : avant la première page (None : aucun), copie
    # de travail, puis réduction, selon l'action sur la page si elle est donnée
    _FIRST_KEY = None
    _COPY_KEY = "dialogs.batch_page_weight.reading_progress"
    _PAGE_KEY = "dialogs.batch_page_size.resizing_progress"
    _ACTION_KEYS = {}

    def __init__(self, parent, dirs, callbacks, target, axis, detect, permanent, left_aside):
        self.parent = parent
        self.dirs = dirs
        self.callbacks = callbacks
        self.target = target
        self.axis = axis
        self.detect = detect
        self.permanent = permanent
        self.level = get_config_manager().get_zip_compression_level()
        self.errors = []            # une ligne par fichier ou page en échec
        self.system_removed = []    # (BD, fichiers système retirés)
        self.rewritten = []         # CBZ réécrits sous leur nom
        self.disk_full = []         # lot arrêté faute de place (_stop_for_disk_full)
        self.last_done = None       # dernier fichier fini sans erreur
        self.asides = []            # _Aside de la première passe
        self.not_done = []          # BD que le lot annulé ou arrêté n'a pas traitées
        self.cancelled = False
        self.counts = {"handled": 0, "resized": 0, "pages": 0, "unchanged": 0,
                       "before": 0, "after": 0}
        # (BD, clé du motif) dont l'original est gardé
        self.kept = [(os.path.basename(f),
                      _KEPT_TO_CONVERT if f.lower().endswith(_TO_CONVERT_EXTS) else _KEPT_BOOK)
                     for f in left_aside]

    # ── Passes ───────────────────────────────────────────────────────────────

    def start(self, files):
        self._start_pass([(path, None) for path in files])

    def _start_pass(self, items):
        """items : (chemin, None) à la première passe, (chemin, _Aside) à la
        seconde."""
        second = items[0][1] is not None
        claims = _start_batch_claims(self.parent, [path for path, _aside in items])
        if claims is None:
            if second:      # pris entre-temps par un autre lot, message affiché
                self._leave_intact(path for path, _aside in items)
                self._finish()
            return
        prog = _ProgressDialog(self.parent, self._RUNNING_KEY, has_page_bar=True)
        prog.show_nonmodal()
        QApplication.processEvents()
        signals = _ThreadSignals()
        _register_batch(prog, signals)
        signals.update_filename.connect(prog.set_filename)
        signals.update_progress.connect(prog.set_progress)
        signals.update_page_bar.connect(lambda v, t: prog.set_page_progress(v, t))
        signals.update_thumb.connect(prog.set_thumbnail)
        done = [0]      # fichiers finis, erreurs et mises de côté comprises

        def on_done():
            prog.mark_done()
            prog.close()
            _unregister_batch(prog)
            # Annulé pendant la dernière BD : des questions restaient à poser,
            # ou tout était déjà fait
            self.cancelled = prog.cancel_event.is_set() and (
                done[0] < len(items) or (not second and bool(self.asides)))
            remaining = [path for path, _aside in items[done[0]:]]
            if second:
                self._leave_intact(remaining)
            else:
                self.not_done = remaining
                if self.asides and not self.cancelled and not self.disk_full:
                    self._ask()
                    return
                self._leave_intact(aside.path for aside in self.asides)
            self._finish()

        signals.conversion_done.connect(on_done)
        _start_batch_thread(lambda: self._run(items, done, claims, prog, signals),
                            self.parent, claims, prog, signals)

    def _run(self, items, done, claims, prog, signals):
        """Boucle d'une passe, dans le thread du lot."""
        for idx, (path, aside) in enumerate(items):
            signals.update_filename.emit(_name_and_size(path))
            signals.update_progress.emit(
                lambda c=idx + 1, t=len(items): _("dialogs.batch_recompress.progress",
                                                  current=c, total=t))
            signals.update_page_bar.emit(0.0, "")
            claims.release_all()
            if not self._handle(path, aside, claims, prog, signals, len(items) - idx):
                break
            done[0] = idx + 1
        signals.conversion_done.emit()

    def _handle(self, path, aside, claims, prog, signals, not_processed):
        """Traite une BD ; faux si le lot s'arrête, faute de place."""
        basename = os.path.basename(path)
        counts = self.counts
        if not _claim_file(claims, path, self.errors):
            counts["handled"] += 1
            return True
        signature = file_signature(path)
        if aside is not None and signature != aside.signature:
            # Ses pages ne sont peut-être plus celles des questions
            signals.update_thumb.emit(None)
            counts["handled"] += 1
            self.errors.append(f"{basename}: " + _("messages.errors.batch_extension_changed"))
            return True
        real_type = detect_archive_type(path)
        if real_type is None:
            signals.update_thumb.emit(None)
            counts["handled"] += 1
            self.errors.append(f"{basename}: " + _("messages.errors.batch_unknown_format"))
            return True
        if real_type in ("EPUB", "MOBI", "DJVU"):
            # Livre ou DjVu sous l'extension d'une BD
            signals.update_thumb.emit(None)
            counts["handled"] += 1
            counts["unchanged"] += 1
            self.kept.append((basename, _KEPT_TO_CONVERT if real_type == "DJVU" else _KEPT_BOOK))
            self.last_done = basename
            return True
        _emit_first_page_thumbnail(path, signals, self.callbacks)

        # Une BD avance plusieurs fois de 0 à 100 % : ses pages sont d'abord lues
        # (et copiées, si elle n'est pas un CBZ), puis réduites. Un texte par
        # passe les distingue
        def show(key, current, total):
            signals.update_page_bar.emit(
                current / total * 100,
                lambda c=current, t=total: _(key, current=c, total=t))

        def on_copy(current, total):
            show(self._COPY_KEY, current, total)

        def on_read(current, total):
            show("dialogs.batch_page_weight.reading_progress", current, total)

        def on_page(current, total, action=None):
            show(self._ACTION_KEYS.get(action, self._PAGE_KEY), current, total)

        if self._FIRST_KEY:
            signals.update_page_bar.emit(0.0, lambda: _(self._FIRST_KEY))
        try:
            result = self._treat(
                path, real_type, claims, on_copy,
                answered=aside.case if aside is not None else None,
                permanent=self.permanent, zip_kwargs=zip_compression_kwargs(self.level),
                on_read=on_read, on_page=on_page,
                should_stop=lambda: prog.cancel_event.is_set() or _batch_shutdown.is_set())
        except Exception as e:
            if _is_disk_full(e):
                _stop_for_disk_full(e, basename, not_processed, self.errors, self.disk_full,
                                    self.last_done)
                return False
            log_if_unexpected(e)
            counts["handled"] += 1
            self.errors.append(f"{basename}: {exception_text(e)}")
            return True
        if result.case is not None:
            self.asides.append(_Aside(path, signature, result.case))
            return True
        changed = self._changed(result)
        if not changed:
            # Annulé pendant l'examen des pages : cette BD n'est pas faite
            _raise_if_batch_stopped()
        counts["handled"] += 1
        self.last_done = basename
        self.errors.extend(f"{basename}: {conversion_failure_text(f, f.get('format', ''))}"
                           for f in result.failures)
        if not changed:
            counts["unchanged"] += 1
        else:
            if result.system_files:
                self.system_removed.append((basename, result.system_files))
            if path.lower().endswith(".cbz") and os.path.exists(path):
                self.rewritten.append(path)
            if result.delete_error is not None:
                self.errors.append(
                    f"{basename}: " + _("messages.errors.batch_source_delete_failed",
                                        error=_failure_text(result.delete_error)))
        self._record(basename, result)
        return True

    def _treat(self, path, real_type, claims, on_copy, **options):
        """Traite la BD `path`, et rend son résultat. on_copy : avancement de la
        copie de travail ; options : paramètres de resize_cbz_pages."""
        from modules.qt.resize_dialog_qt import cluster_and_find_reference

        def resize(work_path, **places):
            return resize_cbz_pages(
                work_path, self.target, self.axis, self.detect, cluster_and_find_reference,
                _interruptible_zip_writer, **options, **places)

        return _compress_comic(path, real_type, resize, claims, self.callbacks, on_copy, None)

    def _changed(self, result):
        """Vrai si le fichier de l'utilisateur a changé."""
        return bool(result.resized or result.system_files)

    def _record(self, basename, result):
        """Compte une BD terminée, changée ou non."""
        if result.resized:
            self.counts["resized"] += 1
            self.counts["pages"] += result.resized
            self.counts["before"] += result.before
            self.counts["after"] += result.after

    # ── Questions ────────────────────────────────────────────────────────────

    def _ask(self):
        dlg = _QuestionsDialog(self.parent, self.asides)
        # Fermer l'application demande confirmation, comme pendant un lot
        register_waiting_batch(dlg, self.parent)

        def on_answer(apply):
            unregister_waiting_batch(dlg)
            wanted = [a for a in self.asides if apply and not a.case.skip]
            self._leave_intact(a.path for a in self.asides if a not in wanted)
            if wanted:
                self._start_pass([(a.path, a) for a in wanted])
            else:
                self._finish()

        dlg.ask_async(on_answer)

    def _leave_intact(self, paths):
        """BD mises de côté que le lot ne modifiera pas."""
        self.kept.extend((os.path.basename(path), _KEPT_UNUSUAL) for path in paths)

    # ── Fin ──────────────────────────────────────────────────────────────────

    def _finish(self):
        if self.rewritten:
            _update_open_comics_compression(self.parent, self.rewritten, self.level)
        intact = sum(reason == _KEPT_UNUSUAL for _name, reason in self.kept)
        data = {
            "total":           self.counts["handled"] + intact,
            "resized_count":   self.counts["resized"],
            "pages_count":     self.counts["pages"],
            "unchanged_count": self.counts["unchanged"],
            "before":          self.counts["before"],
            "after":           self.counts["after"],
            "system_files":    self.system_removed,
            "intact_count":    intact,
            "not_done_count":  len(self.not_done),
            "cancelled":       self.cancelled,
            "ignored_count":   0,
            "errors_count":    len(self.errors),
            "has_errors":      bool(self.errors),
            "disk_full":       self.disk_full[0] if self.disk_full else None,
            "directory":       self.dirs[0],
            "directories":     self.dirs,
            "log_path":        None,
            "log_error":       None,
            **self._extra_data(),
        }
        if self._has_log():
            try:
                data["log_path"] = self._write_log(data)
            except Exception as e:
                # Journal impossible à écrire (dossier temporaire plein ou
                # protégé) : la raison est affichée dans le résumé.
                data["log_error"] = exception_text(e)
        self._show_summary(data)

    def _extra_data(self):
        """Données du résumé propres au lot dérivé."""
        return {}

    def _has_log(self):
        return bool(self.errors or self.kept or self.system_removed or self.not_done)

    def _show_summary(self, data):
        _PageSizeSummaryDialog(self.parent, data).show_nonmodal()

    def _write_log(self, data):
        """Journal du lot : originaux gardés et leur motif, BD non traitées, puis
        erreurs. Rend son chemin."""
        from datetime import datetime
        from modules.qt.localization import latin_texts
        now = datetime.now()
        path = unique_log_path(self.callbacks['get_mosaicview_temp_dir'](), "resizepages", now)
        # Lu dans le Bloc-notes : ni pIqaD ni tengwar
        with latin_texts(), open(path, 'w', encoding='utf-8') as lf:
            lf.write(log_title("title_page_size"))
            lf.write(log_line("date", date=now.strftime('%Y-%m-%d %H:%M')))
            for directory in self.dirs:
                lf.write(log_line("directory", path=directory))
            label = "width_label" if self.axis == WIDTH else "height_label"
            lf.write(_(f"dialogs.reduce_size.{label}") + f" {self.target} px\n")
            if self.cancelled:
                lf.write(_("dialogs.batch_page_size.cancelled_line") + "\n")
            lf.write(_summary_counts(data) + "\n")
            lf.write(log_line("errors", count=len(self.errors)))
            kept_lines = [f"{name}: {_(reason)}" for name, reason in self.kept]
            not_done = [os.path.basename(f) for f in self.not_done]
            write_sections(lf, (
                (log_line("kept_comics"), kept_lines),
                (_("dialogs.batch_page_size.not_done", count=len(not_done)) + "\n", not_done),
                (log_line("error_details"), self.errors)))
            _write_system_files(lf, data["system_files"])
        return path


def _summary_counts(data):
    """Compte des BD et des pages, commun au résumé et au journal."""
    return _("dialogs.batch_page_size.summary_message", total=data["total"],
             resized=data["resized_count"], pages=data["pages_count"],
             unchanged=data["unchanged_count"])


class _PageSizeSummaryDialog(_RecompressSummaryDialog):
    """Résumé du lot : BD réduites et poids gagné, BD laissées telles quelles ou
    intactes, et BD non traitées si le lot a été annulé ou arrêté."""

    _TITLE_KEY = "dialogs.batch_page_size.complete_title"

    def _message(self):
        data = self._data
        message = _summary_counts(data)
        if data["cancelled"]:
            message = _("dialogs.batch_page_size.cancelled_line") + "\n\n" + message
        if data["resized_count"]:
            message += "\n" + _("dialogs.batch_page_tags.weight_line",
                                before=format_file_size(data["before"]),
                                after=format_file_size(data["after"]))
        if data["system_files"]:
            message += "\n\n" + _system_files_line(data["system_files"])
        if data["intact_count"]:
            message += "\n\n" + _("dialogs.batch_page_size.intact_line",
                                  count=data["intact_count"])
        if data["not_done_count"]:
            message += "\n\n" + _("dialogs.batch_page_size.not_done",
                                  count=data["not_done_count"])
        return message
