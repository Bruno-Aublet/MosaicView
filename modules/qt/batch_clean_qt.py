"""
modules/qt/batch_clean_qt.py — Lot « Nettoyer et alléger les BD » : supprime les
tags, réduit les dimensions puis le poids des pages de toutes les BD d'un ou
plusieurs dossiers, en une seule réécriture par BD.

Le traitement d'une BD est dans page_cleaning.clean_cbz_pages (règles en tête de
ce module) ; ici, les réglages, le journal et le résumé. La boucle, les deux
passes et les questions sont celles du lot « Redimensionner les pages des
BD » (batch_page_size_qt._ResizeBatch).

Les étapes sont choisies dans la fenêtre des traitements par lot
(batch_drop_dialog_qt.CLEAN_STEPS). Une étape cochée seule lance son propre lot,
pas celui-ci.

Fonctions publiques :
  batch_clean_comics(parent, callbacks)            menu Fichier > Batch
  clean_comics_in(parent, dirs, callbacks, steps)  fenêtre des traitements par lot
"""

import os
from dataclasses import replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QStyle, QVBoxLayout, QWidget

from modules.qt.batch_dialogs_qt import (
    _ask_batch_directory, _ConfirmDialog, _files_explanation, _interruptible_zip_writer,
    _refuse_if_batch_running, _separator_line, _system_files_line, _write_system_files, log_line,
    log_title, write_sections,
)
from modules.qt.batch_page_size_qt import _ResizeBatch, _size_explanation, _SizeChoice
from modules.qt.batch_page_tags_qt import (_refuse_without_tags, _tags_explanation, _TagsNote,
                                           _TagsSummaryDialog, _zip_warning)
from modules.qt.batch_page_weight_qt import (_KEPT_NOT_LIGHTER, _comics_of, _compress_comic,
                                             _WeightChoice)
from modules.qt.dialogs_qt import ErrorDialog
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.localization import _
from modules.qt.page_cleaning import (COPYING, LIGHTENING, RESIZING, CleanedCbz, CleaningSteps,
                                      clean_cbz_pages)
from modules.qt.page_multiples import WIDTH
from modules.qt.page_preview_qt import preview_cleaning
from modules.qt.page_tag_removal import delete_if_only_tags
from modules.qt.page_tags import tag_index
from modules.qt.removed_tags import RemovedTags
from modules.qt.temp_files import unique_log_path
from modules.qt.utils import format_file_size


class _CleanChoice(QScrollArea):
    """Une partie numérotée par étape cochée, séparées par un trait : tags,
    dimension des pages, puis poids maximum et aperçu. Un ascenseur apparaît
    quand elles prendraient trop de place sur l'écran. ready : émis avec vrai
    quand les réglages sont complets, faux sinon."""

    ready = Signal(bool)

    _LEAST_HEIGHT = 150     # hauteur gardée même sur un très petit écran

    def __init__(self, files, steps):
        super().__init__()
        self._room = None       # hauteur disponible à l'écran (limit_height)
        self._files = files
        self._with_tags = "page_tags" in steps
        self.setFrameShape(QFrame.NoFrame)
        self.setWidgetResizable(True)
        self._content = QWidget()
        self._content.setObjectName("cleanChoice")
        layout = QVBoxLayout(self._content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self._titles = []       # (label, fonction () -> titre traduit)
        self._tags_note = None
        self.size_choice = self.weight_choice = None
        if self._with_tags:
            self._add_title(layout, lambda: _("dialogs.batch_settings.title_tags"))
            self._tags_note = _TagsNote(9)
            layout.addWidget(self._tags_note)
        if "page_size" in steps:
            self._add_title(layout, lambda: _("dialogs.batch_settings.title_size"))
            self.size_choice = _SizeChoice()
            self.size_choice.ready.connect(self._on_dimension)
            self.size_choice.resized.connect(self._fit_height)
            layout.addWidget(self.size_choice)
        if "page_weight" in steps:
            self._add_title(layout, lambda: _("dialogs.batch_settings.title_weight"))
            self.weight_choice = _WeightChoice(files, self._open_preview)
            self.weight_choice.set_preview_enabled(self.complete())
            layout.addWidget(self.weight_choice)
        self.setWidget(self._content)

    def _add_title(self, layout, title_fn):
        if self._titles:
            layout.addSpacing(4)
            layout.addWidget(_separator_line())
            layout.addSpacing(4)
        label = QLabel()
        label.setTextFormat(Qt.PlainText)
        label.setAlignment(Qt.AlignCenter)
        label.setWordWrap(True)
        layout.addWidget(label)
        self._titles.append((label, title_fn))

    def steps(self):
        """CleaningSteps des réglages, sans les tags (lus par le lot)."""
        dimension, axis, detect = None, WIDTH, True
        if self.size_choice is not None:
            dimension, axis = self.size_choice.target()
            detect = self.size_choice.detect.isChecked()
        weight = self.weight_choice.field.weight() if self.weight_choice is not None else None
        return CleaningSteps(None, dimension, axis, detect, weight)

    def complete(self):
        return self.size_choice is None or self.size_choice.target()[0] is not None

    def set_focus(self):
        if self.size_choice is not None:
            self.size_choice.set_focus()

    def _on_dimension(self, entered):
        if self.weight_choice is not None:
            self.weight_choice.set_preview_enabled(entered)
        self.ready.emit(entered)

    def _open_preview(self):
        preview_cleaning(self.window(), self._files, self.weight_choice.field, self.steps(),
                         self._with_tags)

    def retranslate(self, theme, width):
        self.setStyleSheet(
            f"QScrollArea {{ background: {theme['bg']}; border: none; }}"
            f"QWidget#cleanChoice {{ background: {theme['bg']}; }}")
        # Place de l'ascenseur toujours déduite : les textes ne seraient sinon
        # plus à la bonne hauteur dès qu'il apparaît
        self._text_width = width - self.style().pixelMetric(QStyle.PM_ScrollBarExtent)
        for number, (label, title_fn) in enumerate(self._titles, 1):
            label.setText(f"{number}. {title_fn()}")
            label.setFont(_get_current_font(10, bold=True))
            label.setStyleSheet(f"color: {theme['text']};")
            # Remise à 0 d'abord : heightForWidth ne descend pas sous le
            # minimum déjà posé
            label.setMinimumHeight(0)
            label.setMinimumHeight(label.heightForWidth(self._text_width))
        for choice in (self._tags_note, self.size_choice, self.weight_choice):
            if choice is not None:
                choice.retranslate(theme, self._text_width)
        self._fit_height()

    def _fit_height(self):
        # De l'intérieur vers l'extérieur : le layout garderait sinon l'ancienne
        # hauteur d'un réglage dont le contenu vient de changer
        for choice in (self.size_choice, self.weight_choice):
            if choice is not None:
                choice.layout().activate()
                choice.updateGeometry()
        layout = self._content.layout()
        layout.invalidate()
        layout.activate()
        height = (layout.totalHeightForWidth(self._text_width) if layout.hasHeightForWidth()
                  else layout.totalSizeHint().height())
        if self._room is not None:
            height = min(height, max(self._room, self._LEAST_HEIGHT))
        self.setFixedHeight(height)

    def limit_height(self, room):
        """Hauteur que la fenêtre peut laisser aux réglages sans dépasser de
        l'écran : au-delà, ils défilent."""
        self._room = room
        self._fit_height()


def batch_clean_comics(parent, callbacks):
    """Menu Fichier > Batch : dossier demandé, puis fenêtre des traitements par
    lot, ce groupe choisi d'avance."""
    def choose_steps(directory):
        from modules.qt.drop_handler_qt import show_batch_choice
        show_batch_choice(parent, [directory], callbacks, from_menu=True, preselect="clean")

    _ask_batch_directory(parent, "menu.batch_page_clean", choose_steps)


def clean_comics_in(parent, dirs, callbacks, steps):
    """Fenêtre des réglages, puis le lot, sur les BD des dossiers `dirs`,
    sous-dossiers compris. steps : étapes cochées, au moins deux parmi les types
    de batch_drop_dialog_qt.CLEAN_STEPS."""
    with_tags = "page_tags" in steps
    if with_tags and _refuse_without_tags(parent):
        return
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
        parts = []
        if with_tags:
            parts.append(_tags_explanation())
        if "page_size" in steps:
            parts.append(_size_explanation())
        if "page_weight" in steps:
            parts.append((_("dialogs.batch_settings.weight"),
                          [_("dialogs.batch_page_clean.weight_note")]))
        return [*parts, _files_explanation(dirs, _("dialogs.batch_page_clean.format_note"))]

    choice = _CleanChoice(files, steps)
    dlg = _ConfirmDialog(
        parent,
        title_key    = "menu.batch_page_clean",
        msg_key      = "dialogs.batch_settings.summary",
        count        = len(files),
        directory    = ", ".join(dirs),
        total_size   = sum(os.path.getsize(f) for f in files),
        checkbox_key = "dialogs.batch_page_weight.checkbox_permanent_delete",
        tooltip_key  = ("tooltip.batch_page_tags_permanent_delete" if with_tags
                        else "tooltip.batch_page_size_permanent_delete"),
        start_key    = "dialogs.batch_recompress.start_button",
        callbacks    = callbacks,
        files        = files,
        details_fn   = lambda: [_("dialogs.batch_settings.saved_as_cbz")],
        choice       = choice,
        explain_fn   = explanations,
        warning_fn   = _zip_warning,
    )
    dlg.explain_disabled("tooltip.batch_dimension_first",
                         *([choice.weight_choice._preview_btn] if choice.weight_choice else []))
    choice.ready.connect(dlg.set_start_enabled)
    dlg.set_start_enabled(choice.complete())

    def _on_confirm_done():
        if dlg.confirmed and choice.complete():
            _CleanBatch(parent, dirs, callbacks, choice.steps(), with_tags,
                        dlg.permanent_delete, left_aside).start(files)

    dlg.finished.connect(lambda _result: _on_confirm_done())
    dlg.show_nonmodal()
    choice.set_focus()


class _CleanBatch(_ResizeBatch):
    """Le lot : boucle, passes et questions de _ResizeBatch, avec toutes les
    étapes demandées pour chaque BD."""

    _RUNNING_KEY = "dialogs.batch_page_clean.running_title"
    _COPY_KEY = "dialogs.batch_page_clean.extracting_progress"
    _ACTION_KEYS = {RESIZING: "dialogs.batch_page_clean.resizing_progress",
                    LIGHTENING: "dialogs.batch_page_clean.lightening_progress",
                    COPYING: "dialogs.batch_page_clean.copying_progress"}

    def __init__(self, parent, dirs, callbacks, steps, with_tags, permanent, left_aside):
        super().__init__(parent, dirs, callbacks, steps.dimension, steps.axis, steps.detect,
                         permanent, left_aside)
        self.steps = steps
        self.with_tags = with_tags
        if with_tags:
            self._FIRST_KEY = "dialogs.batch_page_clean.searching_tags"
        self.deleted = []       # BD supprimées : elles ne contenaient que des tags
        self.removed = []       # « BD : page » retirées
        self.removed_tags = RemovedTags()   # gardés pour la fenêtre « Tags supprimés »
        self.above = []         # « BD : page » encore au-dessus du poids maximum
        self.counts.update(changed=0, compressed=0)

    def _tags(self):
        """Tags du lancement, lus une fois dans le thread du lot : ceux ajoutés
        ou supprimés ensuite ne changent rien pour les BD qui restent."""
        if self.with_tags and self.steps.tags is None:
            self.steps.tags, damaged = tag_index()
            if damaged:
                self.errors.append(_("dialogs.page_tags.damaged_tags", count=damaged))
        return self.steps.tags

    def _treat(self, path, real_type, claims, on_copy, **options):
        from modules.qt.resize_dialog_qt import cluster_and_find_reference
        steps = self.steps
        if self.with_tags:
            found = delete_if_only_tags(path, real_type, self._tags(), permanent=self.permanent,
                                        record=self.removed_tags.comic(path))
            if found.deleted:
                return CleanedCbz(removed=found.removed, before=found.before, deleted=True)
            if not found.removed:
                steps = replace(steps, tags=None)   # rien à chercher une seconde fois

        def clean(work_path, **places):
            return clean_cbz_pages(work_path, steps, cluster_and_find_reference,
                                   _interruptible_zip_writer,
                                   record=self.removed_tags.comic(path), **options, **places)

        # Sans tag ni dimension, une BD dont toutes les pages sont légères n'a
        # pas besoin d'une copie de travail
        only_weight = steps.tags is None and not steps.dimension
        result = _compress_comic(path, real_type, clean, claims, self.callbacks, on_copy,
                                 steps.weight if only_weight else None)
        if not isinstance(result, CleanedCbz):
            result = CleanedCbz(before=result.before, after=result.after)
        return result

    def _changed(self, result):
        return result.changed()

    def _record(self, basename, result):
        if result.deleted:
            self.deleted.append(basename)
            return
        self.above.extend(f"{basename}: {name}" for name in result.above)
        if result.not_lighter:
            self.kept.append((basename, _KEPT_NOT_LIGHTER))
        if not result.changed():
            return
        self.removed.extend(f"{basename}: {name}" for name in result.removed)
        self.counts["changed"] += 1
        self.counts["pages"] += result.resized
        self.counts["compressed"] += result.compressed
        self.counts["before"] += result.before
        self.counts["after"] += result.after

    def _extra_data(self):
        return {
            "changed_count":    self.counts["changed"],
            "removed_count":    len(self.removed) if self.with_tags else None,
            "pages_count":      self.counts["pages"] if self.steps.dimension else None,
            "compressed_count": self.counts["compressed"] if self.steps.weight else None,
            "deleted_count":    len(self.deleted),
            "above_count":      len(self.above),
            "kept_count":       len(self.kept),
            "removed_tags":     self.removed_tags,
        }

    def _has_log(self):
        return bool(super()._has_log() or self.deleted or self.removed or self.above)

    def _show_summary(self, data):
        _CleanSummaryDialog(self.parent, data).show_nonmodal()

    def _write_log(self, data):
        """Journal du lot : réglages, comptes, BD supprimées, tags retirés, pages
        encore trop lourdes, originaux gardés et leur motif, BD non traitées, puis
        erreurs. Rend son chemin."""
        from datetime import datetime
        from modules.qt.localization import latin_texts
        now = datetime.now()
        path = unique_log_path(self.callbacks['get_mosaicview_temp_dir'](), "cleancomics", now)
        # Lu dans le Bloc-notes : ni pIqaD ni tengwar
        with latin_texts(), open(path, 'w', encoding='utf-8') as lf:
            lf.write(log_title("title_page_clean"))
            lf.write(log_line("date", date=now.strftime('%Y-%m-%d %H:%M')))
            for directory in self.dirs:
                lf.write(log_line("directory", path=directory))
            if self.steps.dimension:
                label = "width_label" if self.axis == WIDTH else "height_label"
                lf.write(_(f"dialogs.reduce_size.{label}") + f" {self.target} px\n")
            if self.steps.weight:
                lf.write(log_line("page_weight", size=format_file_size(self.steps.weight)))
            if self.cancelled:
                lf.write(_("dialogs.batch_page_size.cancelled_line") + "\n")
            lf.write(_summary_counts(data) + "\n")
            lf.write(log_line("errors", count=len(self.errors)))
            kept_lines = [f"{name}: {_(reason)}" for name, reason in self.kept]
            not_done = [os.path.basename(f) for f in self.not_done]
            write_sections(lf, (
                (log_line("deleted_comics"), self.deleted),
                (log_line("removed_pages"), self.removed),
                (log_line("above_pages"), self.above),
                (log_line("kept_comics"), kept_lines),
                (_("dialogs.batch_page_size.not_done", count=len(not_done)) + "\n", not_done),
                (log_line("error_details"), self.errors)))
            _write_system_files(lf, data["system_files"])
        return path


def _summary_counts(data):
    """Compte des BD et des pages, commun au résumé et au journal ; une étape
    non demandée n'y figure pas."""
    lines = [_("dialogs.batch_page_clean.summary_message", total=data["total"],
               changed=data["changed_count"], unchanged=data["unchanged_count"])]
    for field, key in (("removed_count", "removed_line"), ("pages_count", "resized_line"),
                       ("compressed_count", "compressed_line")):
        if data[field] is not None:
            lines.append(_("dialogs.batch_page_clean." + key, count=data[field]))
    return "\n".join(lines)


class _CleanSummaryDialog(_TagsSummaryDialog):
    """Résumé du lot : BD modifiées, tags retirés, pages réduites et allégées,
    poids gagné, BD supprimées, non remplacées ou non traitées."""

    _TITLE_KEY = "dialogs.batch_page_clean.complete_title"

    def _message(self):
        data = self._data
        message = _summary_counts(data)
        if data["cancelled"]:
            message = _("dialogs.batch_page_size.cancelled_line") + "\n\n" + message
        if data["changed_count"]:
            message += "\n" + _("dialogs.batch_page_tags.weight_line",
                                before=format_file_size(data["before"]),
                                after=format_file_size(data["after"]))
        if data["system_files"]:
            message += "\n\n" + _system_files_line(data["system_files"])
        for field, key in (("deleted_count", "dialogs.batch_page_tags.deleted_line"),
                           ("kept_count", "dialogs.batch_page_clean.kept_line"),
                           ("above_count", "dialogs.batch_page_weight.above_line"),
                           ("not_done_count", "dialogs.batch_page_size.not_done")):
            if data[field]:
                message += "\n\n" + _(key, count=data[field])
        return message
