"""
modules/qt/batch_page_weight_qt.py — Lot « Réduire le poids des pages des BD » :
poids maximum par page, pour toutes les BD d'un ou plusieurs dossiers.

Le traitement d'une BD est dans page_weight.compress_cbz_pages (règles en tête
de ce module) ; ici, le choix du poids, la boucle, le journal et le résumé, avec
les briques communes des lots (batch_dialogs_qt).

Un CBZ est allégé sur place. Une BD d'un autre format (CBR, CB7, CBT) est
d'abord copiée, pages inchangées, dans un CBZ de travail du dossier temporaire ;
le CBZ allégé prend un nom libre à côté de l'original, qui n'est supprimé
qu'ensuite.Une BD dont aucune page n'est trop lourde garde son format,
sauf si elle contient des fichiers système inutiles (system_files), retirés.
Les livres EPUB, MOBI et AZW3 sont laissés de côté : leur texte serait perdu.
Les PDF et les DjVu aussi : il faudrait extraire et compresser toutes leurs pages avant de
savoir si le CBZ est plus léger, ce qui est long et souvent pour rien.

Fonctions publiques :
  batch_compress_pages(parent, callbacks)       menu Fichier > Batch
  compress_pages_in(parent, dirs, callbacks)    dépôt de dossiers
"""

import gc
import os
import tempfile

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QApplication, QBoxLayout, QHBoxLayout, QLabel, QPushButton,
                               QVBoxLayout, QWidget)

from modules.qt.archive_members import _list_7z_members, open_archive
from modules.qt.archive_names import natural_key
from modules.qt.archive_type_detector import detect_archive_type
from modules.qt.batch_dialogs_qt import (
    _ask_batch_directory, _batch_shutdown, _claim_file, _ConfirmDialog, _copy_pages_to_cbz,
    _emit_first_page_thumbnail, _failure_text, _files_explanation, _interruptible_zip_writer,
    _is_disk_full, _name_and_size, _ProgressDialog, _raise_if_batch_stopped, _RecompressSummaryDialog,
    _refuse_if_batch_running, _register_batch, _start_batch_claims, _start_batch_thread,
    _stop_for_disk_full, _system_files_line, _ThreadSignals, _unregister_batch,
    _update_open_comics_compression, _write_system_files, log_line, log_title, write_sections,
)
from modules.qt.batch_claims import free_name_candidates
from modules.qt.config_manager import get_config_manager
from modules.qt.conversion_dialogs_qt import conversion_failure_text
from modules.qt.dialogs_qt import ErrorDialog
from modules.qt.error_log import log_if_unexpected
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.localization import _
from modules.qt.page_preview_qt import preview_comics
from modules.qt.page_weight import CompressedCbz, Original, compress_cbz_pages
from modules.qt.page_weight_field_qt import PageWeightField
from modules.qt.system_files import OnlySystemFilesError, system_files_of
from modules.qt.temp_files import exception_text, unique_log_path
from modules.qt.utils import (estimate_archive_copy_size, file_signature, format_file_size,
                              walk_without_links, wrap_to_width, zip_compression_kwargs)

# BD traitées, et fichiers laissés de côté : livres, et documents à convertir
# d'abord en CBZ
_COMIC_EXTS = (".cbz", ".cbr", ".cb7", ".cbt")
_TO_CONVERT_EXTS = (".pdf", ".djvu", ".djv")
_LEFT_ASIDE_EXTS = (".epub", ".mobi", ".azw", ".azw3", ".prc") + _TO_CONVERT_EXTS

# Motifs, dans le journal, d'un original gardé
_KEPT_BOOK = "dialogs.batch_page_weight.kept_book"
_KEPT_NOT_LIGHTER = "dialogs.batch_page_weight.kept_not_lighter"
_KEPT_TO_CONVERT = "dialogs.batch_page_weight.kept_to_convert"


class _WeightChoice(QWidget):
    """Réglage de la fenêtre de confirmation : poids maximum par page, et aperçu
    de son effet."""

    def __init__(self, files, open_preview=None):
        """open_preview() : ouvre l'aperçu, celui du lot du poids par défaut."""
        super().__init__()
        if open_preview is None:
            def open_preview():
                preview_comics(self.window(), files, self.field)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        # Libellé à côté du champ, ou au-dessus si la largeur manque (retranslate)
        self._row = QBoxLayout(QBoxLayout.LeftToRight)
        self._row.addStretch()
        self._label = QLabel()
        self._label.setTextFormat(Qt.PlainText)
        self._label.setAlignment(Qt.AlignCenter)
        self._row.addWidget(self._label, 0, Qt.AlignCenter)
        controls = QHBoxLayout()
        self.field = PageWeightField()
        controls.addWidget(self.field)
        self._preview_btn = QPushButton()
        self._preview_btn.setAutoDefault(False)
        self._preview_btn.clicked.connect(lambda _checked=False: open_preview())
        controls.addWidget(self._preview_btn)
        self._row.addLayout(controls)
        self._row.setAlignment(controls, Qt.AlignCenter)
        self._row.addStretch()
        layout.addLayout(self._row)

    def set_preview_enabled(self, enabled):
        self._preview_btn.setEnabled(enabled)

    def retranslate(self, theme, width):
        self._label.setFont(_get_current_font(10))
        self._label.setText(wrap_to_width(_("dialogs.convert.mode_target_size"),
                                          self._label.fontMetrics(), width))
        self._label.setStyleSheet(f"color: {theme['text']};")
        self.field.retranslate(theme)
        self._preview_btn.setText(_("dialogs.page_preview.open_button"))
        self._preview_btn.setFont(_get_current_font(10))
        self._preview_btn.setStyleSheet(
            f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 4px 10px; }} "
            f"QPushButton:hover {{ background: {theme['separator']}; }} "
            f"QPushButton:disabled {{ color: {theme['disabled']}; }}")
        row = (self._label, self.field, self._preview_btn)
        needed = sum(w.sizeHint().width() for w in row) + 2 * self._row.spacing()
        self._row.setDirection(QBoxLayout.TopToBottom if needed > width else QBoxLayout.LeftToRight)


def batch_compress_pages(parent, callbacks):
    """Menu Fichier > Batch : dossier demandé, puis compress_pages_in."""
    _ask_batch_directory(parent, "dialogs.batch_page_weight.select_directory_title",
                         lambda d: compress_pages_in(parent, [d], callbacks))


def compress_pages_in(parent, dirs, callbacks):
    """Fenêtre de confirmation (poids maximum, Corbeille ou suppression
    définitive), puis le lot, sur les BD des dossiers `dirs`, sous-dossiers
    compris."""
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
        return [(_("dialogs.batch_settings.weight"), [_("dialogs.batch_page_weight.note")]),
                _files_explanation(dirs, _("dialogs.batch_page_weight.files_note"))]

    choice = _WeightChoice(files)
    dlg = _ConfirmDialog(
        parent,
        title_key    = "menu.batch_page_weight",
        msg_key      = "dialogs.batch_settings.summary",
        count        = len(files),
        directory    = ", ".join(dirs),
        total_size   = sum(os.path.getsize(f) for f in files),
        checkbox_key = "dialogs.batch_page_weight.checkbox_permanent_delete",
        tooltip_key  = "tooltip.batch_page_weight_permanent_delete",
        start_key    = "dialogs.batch_recompress.start_button",
        callbacks    = callbacks,
        files        = files,
        details_fn   = lambda: [_("dialogs.batch_settings.saved_as_cbz")],
        choice       = choice,
        explain_fn   = explanations,
    )

    def _on_confirm_done():
        if dlg.confirmed:
            _run_compress_pages(parent, files, dirs, callbacks, choice.field.weight(),
                                dlg.permanent_delete, left_aside)

    dlg.finished.connect(lambda _result: _on_confirm_done())
    dlg.show_nonmodal()


def _comics_of(directories):
    """(BD à traiter, livres, PDF et DjVu laissés de côté) des dossiers,
    sous-dossiers compris (liens et jonctions jamais suivis), triés par nom."""
    comics, left_aside = [], []
    for directory in directories:
        for folder, _subdirs, names in walk_without_links(directory):
            for name in names:
                found = (comics if name.lower().endswith(_COMIC_EXTS)
                         else left_aside if name.lower().endswith(_LEFT_ASIDE_EXTS) else None)
                if found is not None:
                    found.append(os.path.normpath(os.path.join(folder, name)))
    for found in (comics, left_aside):
        found.sort(key=lambda f: natural_key(os.path.basename(f).lower()))
    return comics, left_aside


class _ComicNotRead(Exception):
    """BD dont les pages n'ont pas toutes pu être lues : elle reste intacte.
    Le message, déjà traduit, va dans le journal du lot."""

    expected_error = True  # fichier abîmé ou protégé : jamais écrite dans le journal des erreurs


def _incomplete(count, detail):
    return _ComicNotRead(_("messages.errors.batch_incomplete_kept", count=count, detail=detail))


def _all_light(path, kind, members, target_bytes):
    """Vrai si l'archive annonce pour chacun de ses fichiers un poids sous
    celui d'une page simple : rien à alléger, inutile de lire les pages. Faux
    au moindre poids inconnu."""
    sizes = [m.size for m in members]
    if kind == "CB7":       # poids que le lecteur commun ne donne pas
        listed = {}
        _list_7z_members(path, listed)
        sizes = [listed.get(m.name) for m in members]
    return all(size is not None and size <= target_bytes for size in sizes)


def _copy_archive(path, kind, work, on_page, target_bytes):
    """Copie les pages de l'archive `path` dans le CBZ `work`, sans les modifier
    ni copier les fichiers système, dont elle rend les noms. Une page qui ne se lit pas refuse la BD. Rend None, sans rien
    copier, si aucune page n'est trop lourde (_all_light) et qu'il n'y a aucun
    fichier système à retirer. target_bytes None : poids sans objet
    (batch_page_size_qt), toujours copiée."""
    with open_archive(path, kind) as archive:
        system = system_files_of(archive)
        if system.nothing_left:
            raise OnlySystemFilesError()
        members = [m for m in archive.files() if system.keeps(m)]
        if not members:
            raise _ComicNotRead(_("messages.errors.batch_empty_archive"))
        if (target_bytes is not None and not system.names
                and _all_light(path, kind, members, target_bytes)):
            return None
        with _interruptible_zip_writer(
                work, verify=False, needed=estimate_archive_copy_size(members, path)) as cbz:
            failures = _copy_pages_to_cbz(
                cbz, members, lambda m: system.clean(m, archive.read(m)), lambda m: m.name,
                on_page, keep_bytes=True)
            if failures:
                raise _incomplete(len(failures), f"{failures[0][0]}: {failures[0][1]}")
            cbz.comment = archive.comment()
    return system.names


def _compress_comic(path, kind, compress, claims, callbacks, on_page, target_bytes):
    """Allège une BD de n'importe quel format ; rend un CompressedCbz.
    compress : compress_cbz_pages, réglages du lot compris. Le CBZ d'une BD
    d'un autre format prend un nom libre (jamais celui d'un CBZ existant),
    sauf si elle porte déjà l'extension .cbz : il la remplace."""
    base, ext = os.path.splitext(path)
    if kind == "CBZ" and ext.lower() == ".cbz":
        return compress(path)
    original = Original(path, file_signature(path), os.path.getsize(path))
    destination = (path if ext.lower() == ".cbz"
                   else claims.reserve(free_name_candidates(base, ".cbz")))
    if kind == "CBZ":
        return compress(path, original=original, destination=destination)
    with tempfile.TemporaryDirectory(prefix="pageweight_", ignore_cleanup_errors=True,
                                     dir=callbacks["get_mosaicview_temp_dir"]()) as folder:
        work = os.path.join(folder, "pages.cbz")
        system_names = _copy_archive(path, kind, work, on_page, target_bytes)
        if system_names is None:
            return CompressedCbz(before=original.size, after=original.size)
        gc.collect()    # archive refermée : Windows en refuserait sinon la suppression
        return compress(work, original=original, destination=destination,
                        system_files=system_names)


def _run_compress_pages(parent, files, dirs, callbacks, target_bytes, is_permanent, left_aside):
    from modules.qt.resize_dialog_qt import cluster_and_find_reference
    claims = _start_batch_claims(parent, files)
    if claims is None:
        return
    level = get_config_manager().get_zip_compression_level()
    prog = _ProgressDialog(parent, "dialogs.batch_page_weight.running_title", has_page_bar=True)
    prog.show_nonmodal()
    QApplication.processEvents()

    signals = _ThreadSignals()
    _register_batch(prog, signals)

    errors      = []        # une ligne par fichier ou page en échec
    above       = []        # « BD : page » encore au-dessus du poids maximum
    lightened   = [0]       # BD allégées
    cleaned     = [0]       # BD réécrites seulement pour retirer leurs fichiers système
    system_removed = []     # (BD, fichiers système retirés), allégées comprises
    rewritten   = []        # CBZ réécrits sous leur nom
    counts      = {"pages": 0, "unchanged": 0, "light": 0, "failed": 0, "before": 0, "after": 0}
    # (BD, clé du motif) dont l'original est gardé
    kept        = [(os.path.basename(f),
                    _KEPT_TO_CONVERT if f.lower().endswith(_TO_CONVERT_EXTS) else _KEPT_BOOK)
                   for f in left_aside]
    disk_full   = []        # lot arrêté faute de place (_stop_for_disk_full)
    last_done   = [None]    # dernier fichier fini sans erreur
    not_done    = []        # BD que le lot annulé ou arrêté n'a pas traitées

    signals.update_filename.connect(prog.set_filename)
    signals.update_progress.connect(prog.set_progress)
    signals.update_page_bar.connect(lambda v, t: prog.set_page_progress(v, t))
    signals.update_thumb.connect(prog.set_thumbnail)

    # Une BD d'un autre format que CBZ avance deux fois de 0 à 100 % : ses pages
    # sont d'abord lues, puis allégées. Un texte par passe les distingue
    def _on_page_read(current, total):
        signals.update_page_bar.emit(
            current / total * 100,
            lambda c=current, t=total: _("dialogs.batch_page_weight.reading_progress",
                                         current=c, total=t))

    def _on_page_compressed(current, total):
        signals.update_page_bar.emit(
            current / total * 100,
            lambda c=current, t=total: _("dialogs.batch_page_weight.compressing_progress",
                                         current=c, total=t))

    def _should_stop():
        return prog.cancel_event.is_set() or _batch_shutdown.is_set()

    def _compress(path, **options):
        return compress_cbz_pages(
            path, target_bytes, cluster_and_find_reference, _interruptible_zip_writer,
            permanent=is_permanent, zip_kwargs=zip_compression_kwargs(level),
            on_page=_on_page_compressed, should_stop=_should_stop, **options)

    def do_compress():
        _compress_all()
        signals.conversion_done.emit()

    def _compress_all():
        total = len(files)
        for idx, path in enumerate(files):
            not_done[:] = files[idx:]
            basename = os.path.basename(path)
            signals.update_filename.emit(_name_and_size(path))
            signals.update_progress.emit(
                lambda c=idx + 1, t=total: _("dialogs.batch_recompress.progress",
                                             current=c, total=t))
            signals.update_page_bar.emit(0.0, "")
            claims.release_all()
            if not _claim_file(claims, path, errors):
                counts["failed"] += 1
                continue
            real_type = detect_archive_type(path)
            if real_type is None:
                signals.update_thumb.emit(None)
                counts["failed"] += 1
                errors.append(f"{basename}: " + _("messages.errors.batch_unknown_format"))
                continue
            if real_type in ("EPUB", "MOBI", "DJVU"):
                # Livre ou DjVu sous l'extension d'une BD
                signals.update_thumb.emit(None)
                counts["unchanged"] += 1
                kept.append((basename, _KEPT_TO_CONVERT if real_type == "DJVU" else _KEPT_BOOK))
                last_done[0] = basename
                continue
            _emit_first_page_thumbnail(path, signals, callbacks)
            try:
                result = _compress_comic(path, real_type, _compress, claims, callbacks,
                                         _on_page_read, target_bytes)
            except Exception as e:
                if _is_disk_full(e):
                    _stop_for_disk_full(e, basename, total - idx, errors, disk_full,
                                        last_done[0])
                    return
                log_if_unexpected(e)
                counts["failed"] += 1
                errors.append(f"{basename}: {exception_text(e)}")
                continue
            if not result.compressed and not result.system_files:
                # Annulé pendant l'examen des pages : cette BD n'est pas faite
                _raise_if_batch_stopped()
                counts["unchanged"] += 1
                if result.not_lighter:
                    kept.append((basename, _KEPT_NOT_LIGHTER))
                elif not result.above and not result.failures:
                    counts["light"] += 1    # aucune page au-dessus de son maximum
            else:
                if result.system_files:
                    system_removed.append((basename, result.system_files))
                if path.lower().endswith(".cbz"):
                    rewritten.append(path)
                if result.delete_error is not None:
                    errors.append(f"{basename}: " + _("messages.errors.batch_source_delete_failed",
                                                      error=_failure_text(result.delete_error)))
                if result.compressed:
                    lightened[0] += 1
                    counts["pages"] += result.compressed
                    counts["before"] += result.before
                    counts["after"] += result.after
                else:
                    cleaned[0] += 1
            last_done[0] = basename
            above.extend(f"{basename}: {name}" for name in result.above)
            errors.extend(f"{basename}: {conversion_failure_text(f, f['format'])}"
                          for f in result.failures)
        not_done.clear()

    def on_done():
        prog.mark_done()
        prog.close()
        _unregister_batch(prog)
        if rewritten:
            _update_open_comics_compression(parent, rewritten, level)
        data = {
            "total":            (lightened[0] + cleaned[0] + counts["unchanged"]
                                 + counts["failed"]),
            "system_files":     system_removed,
            "compressed_count": lightened[0],
            "pages_count":      counts["pages"],
            "unchanged_count":  counts["unchanged"],
            "light_count":      counts["light"],
            "before":           counts["before"],
            "after":            counts["after"],
            "above_count":      len(above),
            "not_lighter_count": sum(reason == _KEPT_NOT_LIGHTER for _name, reason in kept),
            "not_done":         [os.path.basename(f) for f in not_done],
            "cancelled":        prog.cancel_event.is_set() and bool(not_done),
            "ignored_count":    0,
            "errors_count":     len(errors),
            "has_errors":       bool(errors),
            "disk_full":        disk_full[0] if disk_full else None,
            "directory":        dirs[0],
            "directories":      dirs,
            "log_path":         None,
            "log_error":        None,
        }
        if errors or above or kept or system_removed or not_done:
            try:
                data["log_path"] = _write_log(callbacks, data, target_bytes, above, kept,
                                              errors)
            except Exception as e:
                # Journal impossible à écrire (dossier temporaire plein ou
                # protégé) : la raison est affichée dans le résumé.
                data["log_error"] = exception_text(e)
        _PageWeightSummaryDialog(parent, data).show_nonmodal()

    signals.conversion_done.connect(on_done)
    _start_batch_thread(do_compress, parent, claims, prog, signals)


def _write_log(callbacks, data, target_bytes, above, kept, errors):
    """Journal du lot : pages encore trop lourdes, originaux gardés et leur motif,
    BD non traitées, puis erreurs. Rend son chemin."""
    from datetime import datetime
    from modules.qt.localization import latin_texts
    now = datetime.now()
    path = unique_log_path(callbacks['get_mosaicview_temp_dir'](), "compresspages", now)
    # Lu dans le Bloc-notes : ni pIqaD ni tengwar, unités de poids comprises
    with latin_texts(), open(path, 'w', encoding='utf-8') as lf:
        lf.write(log_title("title_page_weight"))
        lf.write(log_line("date", date=now.strftime('%Y-%m-%d %H:%M')))
        for directory in data["directories"]:
            lf.write(log_line("directory", path=directory))
        lf.write(log_line("page_weight", size=format_file_size(target_bytes)))
        if data["cancelled"]:
            lf.write(_("dialogs.batch_page_size.cancelled_line") + "\n")
        lf.write(log_line("files_handled", count=data["total"]))
        lf.write(log_line("compressed", count=data["compressed_count"],
                          pages=data["pages_count"]))
        lf.write(log_line("passed_unchanged", count=data["unchanged_count"]))
        lf.write(log_line("errors", count=len(errors)))
        kept_lines = [f"{name}: {_(reason)}" for name, reason in kept]
        write_sections(lf, (
            (log_line("above_pages"), above),
            (log_line("kept_comics"), kept_lines),
            (_("dialogs.batch_page_size.not_done", count=len(data["not_done"])) + "\n",
             data["not_done"]),
            (log_line("error_details"), errors)))
        _write_system_files(lf, data["system_files"])
    return path


class _PageWeightSummaryDialog(_RecompressSummaryDialog):
    """Résumé du lot : BD allégées et poids gagné, BD laissées telles quelles,
    pages encore au-dessus du poids maximum, et BD non traitées si le lot a été
    annulé ou arrêté."""

    _TITLE_KEY = "dialogs.batch_page_weight.complete_title"

    def _message(self):
        data = self._data
        message = _("dialogs.batch_page_weight.summary_message", total=data["total"],
                    compressed=data["compressed_count"], pages=data["pages_count"],
                    unchanged=data["unchanged_count"])
        if data["cancelled"]:
            message = _("dialogs.batch_page_size.cancelled_line") + "\n\n" + message
        if data["compressed_count"]:
            message += "\n" + _("dialogs.batch_page_weight.weight_line",
                                before=format_file_size(data["before"]),
                                after=format_file_size(data["after"]))
        if data["system_files"]:
            message += "\n\n" + _system_files_line(data["system_files"])
        if data["light_count"]:
            message += "\n\n" + _("dialogs.batch_page_weight.light_line",
                                  count=data["light_count"])
        if data["not_lighter_count"]:
            message += "\n\n" + _("dialogs.batch_page_weight.not_lighter_line",
                                  count=data["not_lighter_count"])
        if data["above_count"]:
            message += "\n\n" + _("dialogs.batch_page_weight.above_line",
                                  count=data["above_count"])
        if data["not_done"]:
            message += "\n\n" + _("dialogs.batch_page_size.not_done",
                                  count=len(data["not_done"]))
        return message
