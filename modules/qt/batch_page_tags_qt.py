"""
modules/qt/batch_page_tags_qt.py — Lot « Supprimer les tags dans toutes les BD d'un dossier » : retire de
toutes les BD d'un ou plusieurs dossiers les pages identiques aux tags
enregistrés par l'utilisateur (page_tags, fenêtre page_tags_qt).

Le traitement d'une BD est dans page_tag_removal.remove_tags (règles en tête de
ce module) ; ici, la confirmation, la boucle, le journal et le résumé, avec les
briques communes des lots (batch_dialogs_qt). Les PDF, DjVu et livres ne sont
pas traités : leurs pages sont recalculées, ou leur texte serait perdu.

Fonctions publiques :
  batch_remove_tags(parent, callbacks)          menu Fichier > Batch
  remove_tags_in(parent, dirs, callbacks)       dépôt de dossiers
"""

import gc
import os

from PySide6.QtWidgets import QApplication

from modules.qt.archive_names import natural_key
from modules.qt.archive_type_detector import detect_archive_type
from modules.qt.batch_claims import free_name_candidates
from modules.qt.batch_dialogs_qt import (
    _ask_batch_directory, _claim_file, _ConfirmDialog, _copy_pages_to_cbz,
    _emit_first_page_thumbnail, _failure_text, _interruptible_zip_writer, _is_disk_full,
    _name_and_size, _ProgressDialog, _RecompressSummaryDialog, _refuse_if_batch_running, _register_batch,
    _start_batch_claims, _start_batch_thread, _stop_for_disk_full, _system_files_line,
    _system_files_note, _ThreadSignals, _unregister_batch, _update_open_comics_compression,
    _write_system_files, log_line, log_title,
)
from modules.qt.config_manager import get_config_manager
from modules.qt.dialogs_qt import ErrorDialog
from modules.qt.error_log import log_if_unexpected
from modules.qt.localization import _
from modules.qt.page_tag_removal import remove_tags
from modules.qt.page_tags import list_tags, tag_index
from modules.qt.temp_files import exception_text, log_text, unique_log_path
from modules.qt.utils import format_file_size, walk_without_links, zip_compression_kwargs

_COMIC_EXTS = (".cbz", ".cbr", ".cb7", ".cbt")
_COMIC_KINDS = ("CBZ", "CBR", "CB7", "CBT")

# Motifs, dans le journal, d'une BD laissée intacte
_KEPT_ONLY_TAGS = "dialogs.batch_page_tags.kept_only_tags"
_KEPT_OTHER_FORMAT = "dialogs.batch_page_tags.kept_other_format"


def batch_remove_tags(parent, callbacks):
    """Menu Fichier > Batch : dossier demandé, puis remove_tags_in."""
    if _refuse_without_tags(parent):
        return
    _ask_batch_directory(parent, "dialogs.batch_page_tags.select_directory_title",
                         lambda d: remove_tags_in(parent, [d], callbacks))


def _refuse_without_tags(parent):
    """Aucun tag enregistré : le dit, et rend vrai."""
    if list_tags():
        return False
    ErrorDialog(parent, "menu.batch_page_tags",
                lambda: _("dialogs.batch_page_tags.no_tags",
                          command=_("menu.page_tags"))).show_nonmodal()
    return True


def _comics_of(directories):
    """BD des dossiers, sous-dossiers compris (liens et jonctions jamais
    suivis), triées par nom."""
    comics = []
    for directory in directories:
        for folder, _subdirs, names in walk_without_links(directory):
            comics.extend(os.path.normpath(os.path.join(folder, name)) for name in names
                          if name.lower().endswith(_COMIC_EXTS))
    comics.sort(key=lambda f: natural_key(os.path.basename(f).lower()))
    return comics


def remove_tags_in(parent, dirs, callbacks):
    """Fenêtre de confirmation, puis le lot, sur les BD des dossiers `dirs`,
    sous-dossiers compris."""
    if _refuse_without_tags(parent):
        return
    dirs = [os.path.normpath(d) for d in dirs]
    files = _comics_of(dirs)
    if not files:
        ErrorDialog(parent, "dialogs.batch_recompress.no_files_title",
                    lambda d=", ".join(dirs): _("dialogs.batch_recompress.no_files_message",
                                                directory=d)).show_nonmodal()
        return
    if _refuse_if_batch_running(parent, files):
        return
    tags = list_tags()

    def details():
        lines = [_("dialogs.page_tags.stored_title", count=len(tags),
                   size=format_file_size(sum(tag.size for tag in tags))), "",
                 _("dialogs.batch_page_tags.note"), "", *_system_files_note(), ""]
        # Au taux 0, une BD réécrite perd la compression qu'elle avait, parfois
        # plus que le poids de ses tags
        if get_config_manager().get_zip_compression_level() <= 0:
            lines += [_("dialogs.batch_page_tags.no_compression"), ""]
        return lines

    dlg = _ConfirmDialog(
        parent,
        title_key    = "menu.batch_page_tags",
        msg_key      = "dialogs.batch_page_weight.confirm_message",
        count        = len(files),
        directory    = ", ".join(dirs),
        total_size   = sum(os.path.getsize(f) for f in files),
        checkbox_key = "dialogs.batch_page_weight.checkbox_permanent_delete",
        tooltip_key  = "tooltip.batch_page_tags_permanent_delete",
        start_key    = "dialogs.batch_recompress.start_button",
        callbacks    = callbacks,
        files        = files,
        details_fn   = details,
    )

    def _on_confirm_done():
        if dlg.confirmed:
            _run_remove_tags(parent, files, dirs, callbacks, dlg.permanent_delete)

    dlg.finished.connect(lambda _result: _on_confirm_done())
    dlg.show_nonmodal()


def _run_remove_tags(parent, files, dirs, callbacks, is_permanent):
    claims = _start_batch_claims(parent, files)
    if claims is None:
        return
    level = get_config_manager().get_zip_compression_level()
    prog = _ProgressDialog(parent, "dialogs.batch_page_tags.running_title", has_page_bar=True)
    prog.show_nonmodal()
    QApplication.processEvents()

    signals = _ThreadSignals()
    _register_batch(prog, signals)

    errors    = []          # une ligne par fichier en échec
    removed   = []          # « BD : page » retirées
    cleaned   = [0]         # BD d'où au moins un tag a été retiré
    system_only = [0]       # BD réécrites seulement pour retirer leurs fichiers système
    system_removed = []     # (BD, fichiers système retirés), avec ou sans tag
    rewritten = []          # CBZ réécrits sous leur nom
    kept      = []          # (BD, clé du motif) laissées intactes
    counts    = {"converted": 0, "unchanged": 0, "failed": 0, "before": 0, "after": 0}
    disk_full = []          # lot arrêté faute de place (_stop_for_disk_full)
    last_done = [None]      # dernier fichier fini sans erreur

    signals.update_filename.connect(prog.set_filename)
    signals.update_progress.connect(prog.set_progress)
    signals.update_page_bar.connect(lambda v, t: prog.set_page_progress(v, t))
    signals.update_thumb.connect(prog.set_thumbnail)

    def _on_page(current, total):
        signals.update_page_bar.emit(
            current / total * 100,
            lambda c=current, t=total: _("dialogs.batch_cbr.page_progress", current=c, total=t))

    def do_remove():
        _remove_all()
        signals.conversion_done.emit()

    def _remove_all():
        # Tags du lancement : ceux ajoutés ou supprimés pendant le lot ne
        # changent rien pour les BD qui restent
        tags, damaged = tag_index()
        if damaged:
            errors.append(_("dialogs.page_tags.damaged_tags", count=damaged))
        total = len(files)
        for idx, path in enumerate(files):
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
                counts["failed"] += 1
                errors.append(f"{basename}: " + _("messages.errors.batch_unknown_format"))
                continue
            if real_type not in _COMIC_KINDS:
                # Livre ou document sous l'extension d'une BD
                counts["unchanged"] += 1
                kept.append((basename, _KEPT_OTHER_FORMAT))
                last_done[0] = basename
                continue
            _emit_first_page_thumbnail(path, signals, callbacks)
            base = os.path.splitext(path)[0]
            try:
                result = remove_tags(
                    path, real_type, tags, _interruptible_zip_writer, _copy_pages_to_cbz,
                    lambda b=base: claims.reserve(free_name_candidates(b, ".cbz")),
                    permanent=is_permanent, zip_kwargs=zip_compression_kwargs(level),
                    on_page=_on_page)
            except Exception as e:
                if _is_disk_full(e):
                    _stop_for_disk_full(e, basename, total - idx, errors, disk_full,
                                        last_done[0])
                    break
                log_if_unexpected(e)
                counts["failed"] += 1
                errors.append(f"{basename}: {exception_text(e)}")
                continue
            last_done[0] = basename
            if result.only_tags:
                kept.append((basename, _KEPT_ONLY_TAGS))
            if not result.removed and not result.system_files:
                counts["unchanged"] += 1
                continue
            gc.collect()
            (cleaned if result.removed else system_only)[0] += 1
            if result.system_files:
                system_removed.append((basename, result.system_files))
            removed.extend(f"{basename}: {name}" for name in result.removed)
            counts["before"] += result.before
            counts["after"] += result.after
            if path.lower().endswith(".cbz"):
                rewritten.append(path)
            else:
                counts["converted"] += 1
            if result.delete_error is not None:
                errors.append(f"{basename}: " + _("messages.errors.batch_source_delete_failed",
                                                  error=_failure_text(result.delete_error)))

    def on_done():
        prog.mark_done()
        prog.close()
        _unregister_batch(prog)
        if rewritten:
            _update_open_comics_compression(parent, rewritten, level)
        data = {
            "total":            (cleaned[0] + system_only[0] + counts["unchanged"]
                                 + counts["failed"]),
            "system_files":     system_removed,
            "cleaned_count":    cleaned[0],
            "pages_count":      len(removed),
            "unchanged_count":  counts["unchanged"],
            "converted_count":  counts["converted"],
            "only_tags_count":  sum(reason == _KEPT_ONLY_TAGS for _name, reason in kept),
            "before":           counts["before"],
            "after":            counts["after"],
            "ignored_count":    0,
            "errors_count":     len(errors),
            "has_errors":       bool(errors),
            "disk_full":        disk_full[0] if disk_full else None,
            "directory":        dirs[0],
            "directories":      dirs,
            "log_path":         None,
            "log_error":        None,
        }
        if errors or removed or kept or system_removed:
            try:
                data["log_path"] = _write_log(callbacks, data, removed, kept, errors)
            except Exception as e:
                # Journal impossible à écrire (dossier temporaire plein ou
                # protégé) : la raison est affichée dans le résumé.
                data["log_error"] = exception_text(e)
        _PageTagsSummaryDialog(parent, data).show_nonmodal()

    signals.conversion_done.connect(on_done)
    _start_batch_thread(do_remove, parent, claims, prog, signals)


def _write_log(callbacks, data, removed, kept, errors):
    """Journal du lot : pages retirées, BD laissées intactes et leur motif, puis
    erreurs. Rend son chemin."""
    from datetime import datetime
    from modules.qt.localization import latin_texts
    now = datetime.now()
    path = unique_log_path(callbacks['get_mosaicview_temp_dir'](), "removetags", now)
    # Lu dans le Bloc-notes : ni pIqaD ni tengwar
    with latin_texts(), open(path, 'w', encoding='utf-8') as lf:
        lf.write(log_title("title_page_tags"))
        lf.write(log_line("date", date=now.strftime('%Y-%m-%d %H:%M')))
        for directory in data["directories"]:
            lf.write(log_line("directory", path=directory))
        lf.write(log_line("files_handled", count=data["total"]))
        lf.write(log_line("tags_removed", count=data["cleaned_count"],
                          pages=data["pages_count"]))
        lf.write(log_line("passed_unchanged", count=data["unchanged_count"]))
        lf.write(log_line("errors", count=len(errors)))
        kept_lines = [f"{name}: {_(reason)}" for name, reason in kept]
        for title_key, lines in (("removed_pages", removed), ("kept_comics", kept_lines),
                                 ("error_details", errors)):
            if lines:
                lf.write(f"\n{'='*60}\n")
                lf.write(log_line(title_key))
                lf.write(f"{'='*60}\n\n")
                for line in lines:
                    lf.write(f"  - {log_text(line)}\n")
        _write_system_files(lf, data["system_files"])
    return path


class _PageTagsSummaryDialog(_RecompressSummaryDialog):
    """Résumé du lot : BD nettoyées, pages retirées, poids avant et après (plus
    lourd quand le taux ZIP est plus faible que celui d'origine), BD d'un autre
    format devenues des CBZ, BD qui ne contiennent que des tags."""

    _TITLE_KEY = "dialogs.batch_page_tags.complete_title"

    def _message(self):
        data = self._data
        message = _("dialogs.batch_page_tags.summary_message", total=data["total"],
                    cleaned=data["cleaned_count"], pages=data["pages_count"],
                    unchanged=data["unchanged_count"])
        if data["cleaned_count"] or data["system_files"]:
            message += "\n" + _("dialogs.batch_page_tags.weight_line",
                                before=format_file_size(data["before"]),
                                after=format_file_size(data["after"]))
        if data["system_files"]:
            message += "\n\n" + _system_files_line(data["system_files"])
        if data["converted_count"]:
            message += "\n\n" + _("dialogs.batch_page_tags.converted_line",
                                  count=data["converted_count"])
        if data["only_tags_count"]:
            message += "\n\n" + _("dialogs.batch_page_tags.only_tags_line",
                                  count=data["only_tags_count"])
        return message
