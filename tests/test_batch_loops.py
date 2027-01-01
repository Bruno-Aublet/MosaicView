"""Boucles complètes des traitements par lot (batch_dialogs_qt) : CBR, CB7,
CBT, DjVu et images → CBZ, images → un seul CBZ, recompression.

Les briques (écriture du CBZ, copie des pages, relecture, réservations) sont
testées ailleurs ; ici, c'est leur enchaînement, sur de vrais fichiers :
- la source n'est supprimée (Corbeille, ou définitivement si demandé)
  qu'une fois le CBZ produit complet et relu ;
- relecture en échec, page illisible, archive vide : source gardée, aucun
  CBZ laissé ;
- suppression de la source impossible : signalée, CBZ gardé ;
- annulation entre deux fichiers : le suivant n'est pas touché ;
- fichier mal nommé : simplement renommé, rien de supprimé ;
- recompression : l'original n'est remplacé qu'après le contrôle du CBZ
  écrit, avec ses membres (homonymes compris) et son commentaire d'archive.

batch_dialogs_qt.py et archive_loader.py importent PySide6 : les boucles et
leurs aides sont extraites par AST (tests/ast_loader.py) et exécutées dans
leur vrai thread de lot ; seules les fenêtres (progression, résumé) et les
signaux Qt sont remplacés. Les lecteurs RAR et 7z sont remplacés par des
lecteurs en mémoire (rarfile n'écrit pas de RAR ; la lecture 7z a ses
propres tests) : ce qui est vérifié est la boucle, pas la lecture.
"""
import contextlib
import gc
import io
import os
import posixpath
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import types
import zipfile
import zlib

import pytest
from PIL import Image

from modules.qt import utils
# natural_key : la clé que le panneau passe aux lots (callbacks["natural_sort_key"])
from modules.qt.archive_names import (IMAGE_EXTS, MAX_ARCHIVE_MEMBERS, MAX_MEMBER_SIZE,
                                      MAX_NAMES_SIZE, natural_key, open_zip, open_zip_member,
                                      read_zip_member, tar_entry_name)
from modules.qt.archive_type_detector import detect_archive_type
from modules.qt.batch_claims import BatchClaims, free_name_candidates
from modules.qt.image_warnings import name_damaged_exif
from modules.qt.page_tag_removal import remove_tags
from modules.qt.system_files import (OnlySystemFilesError, has_system_files, system_files_of,
                                     system_files_of_zip)
from modules.qt.temp_files import exception_text, log_text, unique_log_path

import ast_loader
from fakes import Signal as _Signal, tr as _tr

LOOPS = {"_run_cbr_conversion", "_run_cb7_conversion", "_run_cbt_conversion",
         "_run_img_conversion", "_run_imgs_to_single_cbz", "_run_recompress",
         "_run_pdf_conversion", "_run_djvu_conversion"}
HELPERS = {"_start_batch_thread", "_claim_file", "_raise_if_batch_stopped", "_BatchInterrupted",
           "_emit_djvu_thumbnail", "_DJVU_RENAMES", "_LOT_RENAMES",
           "_BatchCancelled", "_batch_shutdown", "_batch_local", "_batch_threads",
           "_batch_thread_parents", "log_line", "log_title", "_failure_text", "_rename_misnamed",
           "_name_and_size",
           "count_ignored_files",
           "_copy_pages_to_cbz", "_flat_names", "_unique_flat_name", "_normalized_page_bytes",
           "_emit_first_page_thumbnail",
           "_IncompleteCbz", "_UnusableImage", "_log_incomplete_cbz",
           "_interruptible_zip_writer", "_PDF_FILES_PER_ENGINE", "_AlreadyAtLevel",
           "_members_compression", "_all_members_stored", "_is_disk_full",
           "_stop_for_disk_full", "_disk_full_lines", "_finish_batch", "_end_batch",
           "_chained_lot_data", "_refused_batch", "BATCH_REFUSED",
           "_clean_misnamed", "_write_system_files", "_system_files_details",
           "_SYSTEM_FILES_LISTED"}

RAR_MAGIC = b"Rar!\x1a\x07\x00"
SEVEN_ZIP_MAGIC = b"7z\xbc\xaf\x27\x1c"

# Contenu des archives RAR et 7z de test : chemin → [(nom, octets, exception,
# ou fonction appelée à la lecture du membre, qui rend ses octets)]
FAKE_ARCHIVES = {}
FAKE_COMMENTS = {}   # chemin → commentaire d'archive du faux RAR
READ_LOG = []    # membres RAR réellement lus


def _member_bytes(path, data):
    """Octets d'un membre lu dans l'archive `path`. Comme rarfile et 7z, qui
    rouvrent l'archive à chaque membre lu, la lecture échoue si l'archive a
    quitté le disque depuis le début de la conversion."""
    if not os.path.exists(path):
        raise FileNotFoundError(2, "archive introuvable", path)
    if callable(data):
        data = data()
    if isinstance(data, Exception):
        raise data
    return data


def png(color, size=(8, 6)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


RED, GREEN, BLUE = png((255, 0, 0)), png((0, 255, 0)), png((0, 0, 255))


# ---------------------------------------------------------------------------
# Lecteurs RAR et 7z en mémoire
# ---------------------------------------------------------------------------

class _BadRarFile(Exception):
    pass


class _RarCRCError(_BadRarFile):
    pass


class FakeRarFile:
    def __init__(self, path, mode="r"):
        self.filename = path
        self._members = dict(FAKE_ARCHIVES[path])
        # Commentaire d'archive (ComicBookInfo d'un CBR), réglé par un test
        self.comment = FAKE_COMMENTS.get(path)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def namelist(self):
        return list(self._members)

    def infolist(self):
        return [types.SimpleNamespace(filename=name, is_dir=lambda n=name: n.endswith("/"),
                                      file_size=len(data) if isinstance(data, bytes) else 1)
                for name, data in self._members.items()]

    def close(self):
        pass

    def getinfo(self, name):
        data = self._members[name]
        return types.SimpleNamespace(file_size=len(data) if isinstance(data, bytes) else 1)

    def read(self, name):
        READ_LOG.append(name)
        return _member_bytes(self.filename, self._members[name])


FAKE_RARFILE = types.SimpleNamespace(RarFile=FakeRarFile, BadRarFile=_BadRarFile,
                                     RarCRCError=_RarCRCError)


def fake_list_7z_members(path):
    return [name for name, _data in FAKE_ARCHIVES[path]], []


def fake_read_7z_file(path, name):
    return _member_bytes(path, dict(FAKE_ARCHIVES[path])[name])


def _not_expected(*_args):
    raise AssertionError("relecture d'un membre RAR par UnRAR non prévue dans ces tests")


def fake_archive_loader():
    """Module de remplacement de modules.qt.archive_loader (qui importe Qt) :
    vrai lecteur d'archive commun et vraies fonctions de taille
    (archive_members.py), extraits par AST, branchés sur les RAR et 7z en
    mémoire ; tous lisent la même MAX_MEMBER_SIZE, qu'un test peut abaisser."""
    module = types.ModuleType("modules.qt.archive_loader")
    module.__dict__.update(ast_loader.load_from(
        {"archive_members.py": {"_check_member_size", "_rar_read", "_tar_info_read",
                                "_zip_info_read", "AlteredMemberError", "ArchiveMember",
                                "ArchiveReader", "open_archive", "ARCHIVE_KINDS",
                                "_RarExtraction", "_handle_comment", "_check_member_count",
                                "_check_names_size"},
         "archive_loader.py": {"_detect_zip_compression_state"}},
        MAX_MEMBER_SIZE=MAX_MEMBER_SIZE, MAX_ARCHIVE_MEMBERS=MAX_ARCHIVE_MEMBERS,
        MAX_NAMES_SIZE=MAX_NAMES_SIZE,
        rarfile=FAKE_RARFILE, os=os, zipfile=zipfile,
        tarfile=tarfile, open_zip=open_zip, open_zip_member=open_zip_member,
        read_zip_member=read_zip_member, _rar_bytes_without_crc=_not_expected,
        _list_7z_members=fake_list_7z_members, _read_7z_file=fake_read_7z_file,
        tempfile=tempfile, shutil=shutil, zlib=zlib, posixpath=posixpath,
        subprocess=subprocess, start_helper=_not_expected, _run_and_read=_not_expected,
        name_damaged_exif=name_damaged_exif))
    return module


# ---------------------------------------------------------------------------
# Moteur PDF scripté (process séparé remplacé)
# ---------------------------------------------------------------------------

class _PdfEngine:
    """Répond aux messages du lot comme le process PDF, selon un scénario
    par fichier : pages rendues (octets), 'page_error' pour une page qui ne
    se rend pas, `error` pour une erreur du moteur, `password`, `owner`,
    `total` (nombre de pages annoncé, par défaut le nombre de pages),
    `on_convert` (fonction appelée au début du rendu des pages)."""

    def reset(self):
        self.scripts, self.queue, self.spawned, self.current = {}, [], 0, None

    def handle(self, msg):
        if msg[0] == "batch_open":
            self.current = script = self.scripts[msg[1]]
            if script.get("password"):
                self.queue.append(("batch_ready", None))
            else:
                total = script.get("total", len(script["pages"]))
                self.queue.append(("batch_ready", total, [1.0] * total, None,
                                   script.get("owner", False)))
        elif msg[0] == "batch_convert":
            script, names = self.current, msg[1]
            if script.get("on_convert"):
                script["on_convert"]()           # pendant le rendu des pages
            total = len(names)
            for i, data in enumerate(script["pages"]):
                if data == "page_error":
                    self.queue.append(("page_error", i, "rendu impossible"))
                else:
                    self.queue.append(("batch_page", names[i], data, (i + 1) / total * 100,
                                       i + 1, total))
            self.queue.append(("error", "moteur en échec") if script.get("error") else ("done",))


PDF_ENGINE = _PdfEngine()
PDF_ENGINE.reset()


class _FakePdfConn:
    def poll(self, timeout=0):
        return bool(PDF_ENGINE.queue)

    def recv(self):
        return PDF_ENGINE.queue.pop(0)


def fake_pdf_module():
    """Module de remplacement de modules.qt.pdf_loading_qt (qui importe Qt) :
    vraie lecture du canal et vrais textes, process remplacé."""
    module = types.ModuleType("modules.qt.pdf_loading_qt")
    module.__dict__.update(ast_loader.load(
        "pdf_loading_qt.py",
        {"read_pdf_message", "_stopped", "PDF_STOPPED_MESSAGE", "pdf_image_ext",
         "pdf_page_error_text", "_JPEG_TOO_LARGE_MARK"}, _=_tr))

    def spawn():
        PDF_ENGINE.spawned += 1
        return (types.SimpleNamespace(is_alive=lambda: True),
                types.SimpleNamespace(put=PDF_ENGINE.handle), _FakePdfConn())
    module._spawn_pdf_process = spawn
    module._kill_pdf_process = lambda *a: None
    return module


def jpg(color):
    buf = io.BytesIO()
    Image.new("RGB", (8, 6), color).save(buf, "JPEG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Fenêtres et signaux remplacés
# ---------------------------------------------------------------------------

class _Signals:
    def __init__(self):
        for name in ("update_filename", "update_progress", "update_page_bar", "update_thumb",
                     "conversion_done", "update_progress_img"):
            setattr(self, name, _Signal())


class _Progress:
    def __init__(self, *_args, **_kwargs):
        self.cancel_event = threading.Event()
        self.closed = False
        self.names = []

    def set_filename(self, name):
        self.names.append(name() if callable(name) else name)

    def show_nonmodal(self): pass
    def set_progress(self, *_a): pass
    def set_page_progress(self, *_a): pass
    def set_thumbnail(self, *_a): pass
    def mark_done(self): pass

    def close(self):
        self.closed = True


class Batch:
    """Un lot exécuté jusqu'à son résumé : fichiers mis à la Corbeille,
    résumé, fenêtres de progression, exceptions du thread."""

    def __init__(self, ns, logs_dir):
        self.ns, self.logs_dir = ns, logs_dir
        self.trashed, self.summaries, self.progress, self.thread_errors = [], [], [], []
        self.open_comics_updates = []
        self.trash_hook = None

    def trash(self, path):
        if self.trash_hook:
            self.trash_hook(path)
        self.trashed.append(os.path.basename(path))
        os.remove(path)                        # Corbeille : le fichier quitte le dossier

    def callbacks(self):
        return {"natural_sort_key": natural_key,
                "get_mosaicview_temp_dir": lambda: str(self.logs_dir)}

    def run_to_end(self, loop, *args, **kwargs):
        """Lot lancé et attendu jusqu'à sa fin. Avec on_finished, le résumé
        n'est pas affiché mais rendu à l'appelant : aucun n'est attendu."""
        self.ns[loop](None, *args, **kwargs)
        for thread in list(self.ns["_batch_threads"]):
            thread.join(30)
            assert not thread.is_alive(), "le lot ne s'est pas terminé"
        assert self.thread_errors == []
        assert all(p.closed for p in self.progress)

    def run(self, loop, *args):
        self.run_to_end(loop, *args)
        [summary] = self.summaries
        assert all(p.closed for p in self.progress)
        return summary

    def log(self, summary):
        path = summary.get("log_path")
        return open(path, encoding="utf-8").read() if path else ""


@pytest.fixture
def batch(tmp_path, monkeypatch):
    FAKE_ARCHIVES.clear()
    READ_LOG.clear()
    import modules.qt.config_manager as config_manager
    monkeypatch.setattr(config_manager, "get_config_manager",
                        lambda: types.SimpleNamespace(get_zip_compression_level=lambda: 0))
    loader = fake_archive_loader()
    monkeypatch.setitem(sys.modules, "modules.qt.archive_loader", loader)
    PDF_ENGINE.reset()
    monkeypatch.setitem(sys.modules, "modules.qt.pdf_loading_qt", fake_pdf_module())
    logs = tmp_path / "logs"
    logs.mkdir()
    holder = {}

    def make_progress(*args, **kwargs):
        holder["batch"].progress.append(_Progress())
        return holder["batch"].progress[-1]

    def summary(*args):
        holder["batch"].summaries.append(args[1])

    ns = ast_loader.load(
        "batch_dialogs_qt.py", LOOPS | HELPERS,
        os=os, io=io, gc=gc, contextlib=contextlib, threading=threading, zipfile=zipfile,
        Image=Image, rarfile=FAKE_RARFILE, detect_archive_type=detect_archive_type,
        free_name_candidates=free_name_candidates, IMAGE_EXTS=IMAGE_EXTS, open_zip=open_zip,
        read_zip_member=read_zip_member, open_archive=loader.open_archive, _check_member_size=loader._check_member_size,
        unique_log_path=unique_log_path, log_text=log_text, remove_tags=remove_tags,
        OnlySystemFilesError=OnlySystemFilesError, has_system_files=has_system_files,
        system_files_of=system_files_of, system_files_of_zip=system_files_of_zip,
        exception_text=exception_text, _=_tr, _wt=_tr, format_file_size=lambda n: f"{n} o",
        QApplication=types.SimpleNamespace(processEvents=lambda: None),
        _start_batch_claims=lambda parent, files: BatchClaims.start(files),
        _ProgressDialog=make_progress, _ThreadSignals=_Signals,
        _register_batch=lambda *a: None, _unregister_batch=lambda *a: None,
        _pil_to_qimage=lambda *a: None,
        show_batch_cbr_summary=summary, show_batch_cb7_summary=summary,
        show_batch_cbt_summary=summary, show_batch_img_summary=summary,
        show_batch_recompress_summary=summary, show_batch_pdf_summary=summary,
        show_batch_djvu_summary=summary,
        _update_open_comics_compression=lambda parent, paths, level:
            holder["batch"].open_comics_updates.append((list(paths), level)),
        WrittenFileCheckError=utils.WrittenFileCheckError,
        estimate_archive_copy_size=utils.estimate_archive_copy_size,
        walk_without_links=utils.walk_without_links)
    holder["batch"] = Batch(ns, logs)
    # Corbeille des lots (converted_cbz.delete_source, par utils.send_to_trash) :
    # jamais la vraie
    monkeypatch.setattr(utils, "send_to_trash", holder["batch"].trash)
    monkeypatch.setattr(threading, "excepthook",
                        lambda args: holder["batch"].thread_errors.append(args.exc_type))
    folder = tmp_path / "comics"
    folder.mkdir()
    holder["batch"].folder = folder
    return holder["batch"]


# ---------------------------------------------------------------------------
# Fichiers de test
# ---------------------------------------------------------------------------

def make_cbt(path, pages):
    with tarfile.open(path, "w") as tf:
        for name, data in pages:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    return str(path)


def make_zip(path, pages, comment=b"", compression=zipfile.ZIP_DEFLATED):
    with zipfile.ZipFile(path, "w", compression) as zf:
        for name, data in pages:
            zf.writestr(name, data)
        zf.comment = comment
    return str(path)


def make_zip_bytes(pages):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in pages:
            zf.writestr(name, data)
    return buf.getvalue()


def make_fake(path, magic, pages):
    path.write_bytes(magic + b"\x00" * 32)
    FAKE_ARCHIVES[str(path)] = list(pages)
    return str(path)


def cbz_pages(path):
    with zipfile.ZipFile(path) as zf:
        return [(info.filename, zf.read(info)) for info in zf.infolist()]


def content(folder):
    return sorted(os.listdir(folder))


def rewrite_later(path):
    """Réécriture de `path` par un autre programme : date de modification
    changée (os.utime ; Windows refuserait d'écrire un fichier ouvert)."""
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))


def no_temp_left(folder):
    return not [n for n in os.listdir(folder) if n.startswith(utils.TEMP_FILE_PREFIX)]


def fail_reread(monkeypatch):
    def fail(path, expected_count=None, shown_path=None):
        raise utils.WrittenFileCheckError(shown_path or path, detail="relecture refusée par le test")
    monkeypatch.setattr(utils, "verify_written_cbz", fail)


def released(*paths):
    claims = BatchClaims.start(list(paths))
    if claims is None:
        return False
    claims.finish()
    return True


def run_archive_loop(batch, loop, files, permanent=False):
    return batch.run(loop, files, str(batch.folder), [str(batch.folder)], batch.callbacks(),
                     permanent)


# ---------------------------------------------------------------------------
# CBT → CBZ (vrai TAR)
# ---------------------------------------------------------------------------

def test_cbt_converted_then_sent_to_the_trash(batch):
    src = make_cbt(batch.folder / "Aaaa.cbt", [("p01.png", RED), ("p02.png", GREEN)])
    summary = run_archive_loop(batch, "_run_cbt_conversion", [src])
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("p01.png", RED), ("p02.png", GREEN)]
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert batch.trashed == ["Aaaa.cbt"]
    assert summary["converted_count"] == 1 and summary["errors_count"] == 0
    assert released(src)


def test_cbt_with_latin1_member_names_is_converted(batch):
    """Noms écrits en latin-1 (pas en UTF-8) : tarfile les lit avec des
    caractères de substitution (« caf\\udce9 »), que zipfile refuse d'écrire.
    Le CBT n'était jamais converti (page en échec, source gardée)."""
    src = str(batch.folder / "Aaaa.cbt")
    with tarfile.open(src, "w", format=tarfile.GNU_FORMAT, encoding="latin-1") as tf:
        for name, data in [("Été/café.png", RED), ("Été/thé.png", GREEN)]:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
    summary = run_archive_loop(batch, "_run_cbt_conversion", [src])
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("café.png", RED), ("thé.png", GREEN)]
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert summary["converted_count"] == 1 and summary["errors_count"] == 0


def test_cbt_permanent_deletion_skips_the_trash(batch):
    src = make_cbt(batch.folder / "Aaaa.cbt", [("p01.png", RED)])
    run_archive_loop(batch, "_run_cbt_conversion", [src], permanent=True)
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert batch.trashed == []


def test_cbt_kept_when_the_new_cbz_does_not_reread(batch, monkeypatch):
    fail_reread(monkeypatch)
    src = make_cbt(batch.folder / "Aaaa.cbt", [("p01.png", RED), ("p02.png", GREEN)])
    summary = run_archive_loop(batch, "_run_cbt_conversion", [src])
    assert content(batch.folder) == ["Aaaa.cbt"]          # aucun CBZ, source gardée
    assert batch.trashed == []
    assert summary["converted_count"] == 0 and summary["errors_count"] == 1


def test_cbt_with_an_unreadable_page_is_kept(batch, monkeypatch):
    # Espace de noms des lecteurs extraits (celui de _check_member_size)
    readers = sys.modules["modules.qt.archive_loader"]._check_member_size.__globals__
    monkeypatch.setitem(readers, "MAX_MEMBER_SIZE", 500)
    src = make_cbt(batch.folder / "Aaaa.cbt",
                   [("p01.png", RED), ("p02.png", b"x" * 5000), ("p03.png", BLUE)])
    summary = run_archive_loop(batch, "_run_cbt_conversion", [src])
    assert content(batch.folder) == ["Aaaa.cbt"]
    assert no_temp_left(batch.folder)
    assert batch.trashed == []
    assert "messages.errors.batch_incomplete_kept" in batch.log(summary)


def test_cbt_whose_deletion_fails_is_reported_and_the_cbz_kept(batch):
    src = make_cbt(batch.folder / "Aaaa.cbt", [("p01.png", RED)])

    def refuse(path):
        raise PermissionError("Corbeille refusée")
    batch.trash_hook = refuse
    summary = run_archive_loop(batch, "_run_cbt_conversion", [src])
    assert content(batch.folder) == ["Aaaa.cbt", "Aaaa.cbz"]
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("p01.png", RED)]
    assert "messages.errors.batch_source_delete_failed" in batch.log(summary)


def test_cancel_after_the_first_file_leaves_the_next_one_untouched(batch):
    first = make_cbt(batch.folder / "Aaaa.cbt", [("p01.png", RED)])
    second = make_cbt(batch.folder / "Bbbb.cbt", [("p01.png", GREEN)])
    before = open(second, "rb").read()
    batch.trash_hook = lambda path: batch.progress[0].cancel_event.set()   # bouton Annuler
    summary = run_archive_loop(batch, "_run_cbt_conversion", [first, second])
    assert content(batch.folder) == ["Aaaa.cbz", "Bbbb.cbt"]
    assert open(second, "rb").read() == before
    assert summary["converted_count"] == 1 and summary["total"] == 2
    assert released(first, second)


def test_empty_cbt_is_reported_and_kept(batch):
    src = make_cbt(batch.folder / "Aaaa.cbt", [])
    summary = run_archive_loop(batch, "_run_cbt_conversion", [src])
    assert content(batch.folder) == ["Aaaa.cbt"]
    assert "messages.errors.batch_empty_archive" in batch.log(summary)


def test_zip_named_cbt_is_only_renamed(batch):
    src = make_zip(batch.folder / "Aaaa.cbt", [("p01.png", RED)])
    before = open(src, "rb").read()
    summary = run_archive_loop(batch, "_run_cbt_conversion", [src])
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert (batch.folder / "Aaaa.cbz").read_bytes() == before
    assert batch.trashed == []
    assert summary["renamed_cbz"] == 1 and summary["converted_count"] == 0
    assert batch.progress[-1].names == [f"Aaaa.cbt ({len(before)} o)"]    # nom et poids affichés


@pytest.mark.parametrize("ext, loop", [(".cbr", "_run_cbr_conversion"),
                                       (".cb7", "_run_cb7_conversion"),
                                       (".cbt", "_run_cbt_conversion")])
def test_epub_misnamed_is_renamed_to_epub(batch, ext, loop):
    """EPUB nommé .cbr, .cb7 ou .cbt : renommé en .epub, contenu intact,
    jamais lu comme une archive de l'extension (erreur au lieu d'un
    renommage)."""
    src = make_zip(batch.folder / f"Aaaa{ext}",
                   [("mimetype", b"application/epub+zip"), ("p01.png", RED)],
                   compression=zipfile.ZIP_STORED)
    before = open(src, "rb").read()
    summary = run_archive_loop(batch, loop, [src])
    assert content(batch.folder) == ["Aaaa.epub"]
    assert (batch.folder / "Aaaa.epub").read_bytes() == before
    assert batch.trashed == []
    assert summary["renamed_epub"] == 1 and summary["converted_count"] == 0
    assert summary["errors_count"] == 0
    assert f"('kind', '{ext[1:].upper()}→EPUB')" in batch.log(summary)


@pytest.mark.parametrize("ext, loop", [(".cbr", "_run_cbr_conversion"),
                                       (".cb7", "_run_cb7_conversion"),
                                       (".cbt", "_run_cbt_conversion")])
@pytest.mark.parametrize("version, wanted", [(6, "Aaaa.mobi"), (8, "Aaaa.azw3")])
def test_mobi_misnamed_is_renamed_to_mobi_or_azw3(batch, ext, loop, version, wanted):
    """Livre MOBI nommé .cbr, .cb7 ou .cbt : renommé, contenu intact, en
    .azw3 pour un livre KF8 seul, en .mobi sinon ; jamais lu comme une
    archive de l'extension (erreur au lieu d'un renommage)."""
    import mobi_builder as mb
    src = batch.folder / f"Aaaa{ext}"
    text = b'<img recindex="00001"/>'
    recs = mb.text_records(text)
    mb.write_pdb(src, [mb.record0(text_len=len(text), text_count=len(recs), version=version,
                                  first_image=1 + len(recs))] + recs + [RED])
    before = src.read_bytes()
    summary = run_archive_loop(batch, loop, [str(src)])
    assert content(batch.folder) == [wanted]
    assert (batch.folder / wanted).read_bytes() == before
    assert batch.trashed == []
    assert summary["renamed_mobi"] == 1 and summary["converted_count"] == 0
    assert summary["errors_count"] == 0
    assert f"('kind', '{ext[1:].upper()}→MOBI/AZW3')" in batch.log(summary)


def test_misnamed_file_never_overwrites_a_file_under_the_corrected_name(batch):
    """Règle commune de renommage (misnamed_archives.rename_to_real_format) :
    « Aaaa.cbz » existe déjà à côté du ZIP nommé « Aaaa.cbt », qui devient
    « Aaaa (1).cbz » ; l'autre BD reste intacte."""
    src = make_zip(batch.folder / "Aaaa.cbt", [("p01.png", RED)])
    before = open(src, "rb").read()
    (batch.folder / "Aaaa.cbz").write_bytes(b"autre BD")
    summary = run_archive_loop(batch, "_run_cbt_conversion", [src])
    assert content(batch.folder) == ["Aaaa (1).cbz", "Aaaa.cbz"]
    assert (batch.folder / "Aaaa (1).cbz").read_bytes() == before
    assert (batch.folder / "Aaaa.cbz").read_bytes() == b"autre BD"
    assert summary["renamed_cbz"] == 1 and summary["converted_count"] == 0


def test_cbt_pages_of_two_chapters_keep_reading_order_and_homonyms(batch):
    src = make_cbt(batch.folder / "Aaaa.cbt",
                   [("Ch2/001.png", BLUE), ("Ch1/001.png", RED), ("Ch1/002.png", GREEN)])
    run_archive_loop(batch, "_run_cbt_conversion", [src])
    pages = cbz_pages(batch.folder / "Aaaa.cbz")
    assert [data for _name, data in pages] == [RED, GREEN, BLUE]
    assert len({name for name, _data in pages}) == 3


# ---------------------------------------------------------------------------
# DjVu → CBZ (vrai document de synthèse, tests/djvu_builder.py)
# ---------------------------------------------------------------------------

def make_djvu(path, *pages):
    import djvu_builder as db
    return db.write(path, list(pages) or [db.page(db.info(40, 60), db.background((200, 30, 30), 40, 60)),
                                          db.page(db.info(32, 48), db.black_and_white(32, 48))])


def test_djvu_converted_to_png_pages_then_sent_to_the_trash(batch):
    """Pages dans l'ordre du document, en PNG : couleur (RGB), noir et blanc
    pur (1 bit)."""
    src = make_djvu(batch.folder / "Aaaa.djvu")
    summary = run_archive_loop(batch, "_run_djvu_conversion", [src])
    pages = cbz_pages(batch.folder / "Aaaa.cbz")
    assert [name for name, _data in pages] == ["0001.png", "0002.png"]
    assert [Image.open(io.BytesIO(data)).mode for _name, data in pages] == ["RGB", "1"]
    assert batch.trashed == ["Aaaa.djvu"]
    assert summary["converted_count"] == 1 and summary["errors_count"] == 0
    assert no_temp_left(batch.folder)


def test_djvu_with_an_unreadable_page_is_kept(batch):
    import djvu_builder as db
    src = make_djvu(batch.folder / "Aaaa.djv",
                    db.page(db.info(16, 16)),
                    db.page(db.info(16, 16), db.chunk(b"BGjp", b"\xff\xd8 pas un JPEG")))
    before = open(src, "rb").read()
    summary = run_archive_loop(batch, "_run_djvu_conversion", [src])
    assert content(batch.folder) == ["Aaaa.djv"]
    assert open(src, "rb").read() == before
    assert batch.trashed == []
    assert summary["converted_count"] == 0 and summary["errors_count"] == 1
    assert no_temp_left(batch.folder)


def test_zip_named_djvu_is_only_renamed(batch):
    src = make_zip(batch.folder / "Aaaa.djvu", [("p01.png", RED)])
    before = open(src, "rb").read()
    summary = run_archive_loop(batch, "_run_djvu_conversion", [src])
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert (batch.folder / "Aaaa.cbz").read_bytes() == before
    assert batch.trashed == []
    assert summary["renamed_cbz"] == 1 and summary["converted_count"] == 0
    assert "('kind', 'DJVU→CBZ')" in batch.log(summary)


def test_djvu_named_cbr_is_renamed_to_djvu(batch):
    src = make_djvu(batch.folder / "Aaaa.cbr")
    before = open(src, "rb").read()
    summary = run_archive_loop(batch, "_run_cbr_conversion", [src])
    assert content(batch.folder) == ["Aaaa.djvu"]
    assert (batch.folder / "Aaaa.djvu").read_bytes() == before
    assert batch.trashed == []
    assert summary["renamed_djvu"] == 1
    assert summary["converted_count"] == 0 and summary["errors_count"] == 0


# ---------------------------------------------------------------------------
# CBR → CBZ (lecteur RAR en mémoire)
# ---------------------------------------------------------------------------

def test_cbr_converted_then_sent_to_the_trash(batch):
    src = make_fake(batch.folder / "Aaaa.cbr", RAR_MAGIC, [("p01.png", RED), ("p02.png", GREEN)])
    summary = run_archive_loop(batch, "_run_cbr_conversion", [src])
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("p01.png", RED), ("p02.png", GREEN)]
    assert batch.trashed == ["Aaaa.cbr"]
    assert summary["converted_count"] == 1


def test_cbr_archive_comment_is_kept_in_the_cbz(batch):
    """Commentaire du CBR (métadonnées ComicBookInfo de ComicTagger) repris
    dans le CBZ : le CBR est supprimé ensuite, il était perdu."""
    src = make_fake(batch.folder / "Aaaa.cbr", RAR_MAGIC, [("p01.png", RED)])
    FAKE_COMMENTS[src] = '{"ComicBookInfo/1.0": {"series": "Aaaa", "issue": "1"}}'
    try:
        run_archive_loop(batch, "_run_cbr_conversion", [src])
    finally:
        FAKE_COMMENTS.pop(src, None)
    with zipfile.ZipFile(batch.folder / "Aaaa.cbz") as zf:
        assert zf.comment == b'{"ComicBookInfo/1.0": {"series": "Aaaa", "issue": "1"}}'
    assert batch.trashed == ["Aaaa.cbr"]


def test_cbr_permanent_deletion_skips_the_trash(batch):
    src = make_fake(batch.folder / "Aaaa.cbr", RAR_MAGIC, [("p01.png", RED)])
    run_archive_loop(batch, "_run_cbr_conversion", [src], permanent=True)
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert batch.trashed == []


def test_cbr_whose_deletion_fails_is_reported_and_the_cbz_kept(batch):
    src = make_fake(batch.folder / "Aaaa.cbr", RAR_MAGIC, [("p01.png", RED)])

    def refuse(path):
        raise PermissionError("Corbeille refusée")
    batch.trash_hook = refuse
    summary = run_archive_loop(batch, "_run_cbr_conversion", [src])
    assert content(batch.folder) == ["Aaaa.cbr", "Aaaa.cbz"]
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("p01.png", RED)]
    assert summary["converted_count"] == 1
    assert "messages.errors.batch_source_delete_failed" in batch.log(summary)


def test_cbr_with_an_unreadable_page_is_kept(batch):
    src = make_fake(batch.folder / "Aaaa.cbr", RAR_MAGIC,
                    [("p01.png", RED), ("p02.png", OSError("membre illisible"))])
    summary = run_archive_loop(batch, "_run_cbr_conversion", [src])
    assert content(batch.folder) == ["Aaaa.cbr"]
    assert batch.trashed == []
    assert "membre illisible" in batch.log(summary)


def test_cbr_kept_when_the_new_cbz_does_not_reread(batch, monkeypatch):
    fail_reread(monkeypatch)
    src = make_fake(batch.folder / "Aaaa.cbr", RAR_MAGIC, [("p01.png", RED)])
    run_archive_loop(batch, "_run_cbr_conversion", [src], permanent=True)
    assert content(batch.folder) == ["Aaaa.cbr"]


def test_zip_named_cbr_is_only_renamed(batch):
    src = make_zip(batch.folder / "Aaaa.cbr", [("p01.png", RED)])
    summary = run_archive_loop(batch, "_run_cbr_conversion", [src])
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert batch.trashed == []
    assert summary["renamed_cbz"] == 1


def test_unknown_file_named_cbr_is_reported_and_kept(batch):
    src = batch.folder / "Aaaa.cbr"
    src.write_bytes(b"ni archive ni image")
    summary = run_archive_loop(batch, "_run_cbr_conversion", [str(src)])
    assert content(batch.folder) == ["Aaaa.cbr"]
    assert "messages.errors.batch_unknown_format" in batch.log(summary)


def test_log_tells_handled_ignored_and_renamed_files_by_extension(batch):
    """Journal d'un lot CBR lancé sur un dossier : fichiers traités (les
    .cbr), fichiers ignorés (les autres fichiers du dossier, comptés par
    count_ignored_files), et renommage désigné par l'ancienne et la nouvelle
    extension (« CBR→CBZ »), jamais par le format du contenu (« ZIP→CBZ »)."""
    make_zip(batch.folder / "Aaaa.cbr", [("p01.png", RED)])         # ZIP nommé .cbr
    (batch.folder / "Bbbb.cbr").write_bytes(b"ni archive ni image")
    make_zip(batch.folder / "Cccc.cbz", [("p01.png", RED)])
    (batch.folder / "Dddd.nfo").write_bytes(b"nfo")
    files = sorted(str(p) for p in batch.folder.glob("*.cbr"))
    ignored = batch.ns["count_ignored_files"]([str(batch.folder)], files)
    assert ignored == 2
    summary = batch.run("_run_cbr_conversion", files, str(batch.folder), [str(batch.folder)],
                        batch.callbacks(), False, None, ignored)
    log = batch.log(summary)
    assert "dialogs.batch_log.files_handled [('count', 2)]" in log
    assert "dialogs.batch_log.files_ignored [('count', 2)]" in log
    assert "('kind', 'CBR→CBZ')" in log and "ZIP→" not in log
    # Renommages qui n'ont pas eu lieu : aucune ligne
    assert "CBR→CB7" not in log and "CBR→CBT" not in log and "CBR→EPUB" not in log
    assert "dialogs.batch_log.total_files" not in log
    # Lot lancé sur des fichiers précis (Bibliothèque) : aucun fichier ignoré
    batch.summaries.clear()
    summary = run_archive_loop(batch, "_run_cbr_conversion", [str(batch.folder / "Bbbb.cbr")])
    assert "files_ignored" not in batch.log(summary)


# ---------------------------------------------------------------------------
# CB7 → CBZ (lecteur 7z en mémoire)
# ---------------------------------------------------------------------------

def test_cb7_converted_then_sent_to_the_trash(batch):
    src = make_fake(batch.folder / "Aaaa.cb7", SEVEN_ZIP_MAGIC, [("p01.png", RED)])
    run_archive_loop(batch, "_run_cb7_conversion", [src])
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("p01.png", RED)]
    assert batch.trashed == ["Aaaa.cb7"]


def test_cb7_permanent_deletion_skips_the_trash(batch):
    src = make_fake(batch.folder / "Aaaa.cb7", SEVEN_ZIP_MAGIC, [("p01.png", RED)])
    run_archive_loop(batch, "_run_cb7_conversion", [src], permanent=True)
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert batch.trashed == []


def test_cb7_whose_deletion_fails_is_reported_and_the_cbz_kept(batch):
    src = make_fake(batch.folder / "Aaaa.cb7", SEVEN_ZIP_MAGIC, [("p01.png", RED)])

    def refuse(path):
        raise PermissionError("Corbeille refusée")
    batch.trash_hook = refuse
    summary = run_archive_loop(batch, "_run_cb7_conversion", [src])
    assert content(batch.folder) == ["Aaaa.cb7", "Aaaa.cbz"]
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("p01.png", RED)]
    assert summary["converted_count"] == 1
    assert "messages.errors.batch_source_delete_failed" in batch.log(summary)


def test_cb7_kept_when_the_new_cbz_does_not_reread(batch, monkeypatch):
    fail_reread(monkeypatch)
    src = make_fake(batch.folder / "Aaaa.cb7", SEVEN_ZIP_MAGIC, [("p01.png", RED)])
    run_archive_loop(batch, "_run_cb7_conversion", [src])
    assert content(batch.folder) == ["Aaaa.cb7"]
    assert batch.trashed == []


def test_cb7_with_an_unreadable_page_is_kept(batch):
    src = make_fake(batch.folder / "Aaaa.cb7", SEVEN_ZIP_MAGIC,
                    [("p01.png", RED), ("p02.png", OSError("7-Zip : erreur de données"))])
    run_archive_loop(batch, "_run_cb7_conversion", [src])
    assert content(batch.folder) == ["Aaaa.cb7"]


# ---------------------------------------------------------------------------
# Source qui quitte le disque pendant sa conversion (CBR et CB7 : l'archive
# est rouverte à chaque page, sans rester verrouillée)
# ---------------------------------------------------------------------------

REOPENING_LOOPS = [("_run_cbr_conversion", RAR_MAGIC, ".cbr"),
                   ("_run_cb7_conversion", SEVEN_ZIP_MAGIC, ".cb7")]


@pytest.mark.parametrize("loop, magic, ext", REOPENING_LOOPS)
def test_source_deleted_between_two_pages_leaves_the_cbz_of_another_program_intact(
        batch, loop, magic, ext):
    """Un autre programme supprime la source pendant la lecture de la page 2
    et écrit au même moment le CBZ que le lot vise : le CBZ incomplet du lot
    ne prend jamais ce nom (ni remplacement ni suppression du fichier de
    l'autre programme), aucun temporaire ne reste, rien n'est mis à la
    Corbeille, et l'échec est compté et consigné."""
    src = str(batch.folder / f"Aaaa{ext}")
    foreign = batch.folder / "Aaaa.cbz"
    foreign_bytes = make_zip_bytes([("autre.png", BLUE)])

    def vanish():
        os.remove(src)
        foreign.write_bytes(foreign_bytes)
        raise FileNotFoundError(2, "archive introuvable", src)
    make_fake(batch.folder / f"Aaaa{ext}", magic,
              [("p01.png", RED), ("p02.png", vanish), ("p03.png", BLUE)])
    summary = run_archive_loop(batch, loop, [src])
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert foreign.read_bytes() == foreign_bytes
    assert batch.trashed == []
    assert summary["converted_count"] == 0 and summary["errors_count"] == 1
    log = batch.log(summary)
    assert "messages.errors.batch_incomplete_kept" in log and "p02.png" in log
    assert released(src)


@pytest.mark.parametrize("loop, magic, ext", REOPENING_LOOPS)
def test_source_deleted_between_two_pages_then_next_file_still_converted(
        batch, loop, magic, ext):
    """La disparition d'une source n'arrête pas le lot : le fichier suivant
    est converti puis supprimé normalement."""
    first = str(batch.folder / f"Aaaa{ext}")

    def vanish():
        os.remove(first)
        raise FileNotFoundError(2, "archive introuvable", first)
    make_fake(batch.folder / f"Aaaa{ext}", magic, [("p01.png", RED), ("p02.png", vanish)])
    second = make_fake(batch.folder / f"Bbbb{ext}", magic, [("p01.png", GREEN)])
    summary = run_archive_loop(batch, loop, [first, second], True)
    assert content(batch.folder) == ["Bbbb.cbz"]
    assert cbz_pages(batch.folder / "Bbbb.cbz") == [("p01.png", GREEN)]
    assert summary["converted_count"] == 1 and summary["errors_count"] == 1


@pytest.mark.parametrize("loop, magic, ext", REOPENING_LOOPS)
def test_source_rewritten_between_two_pages_gives_no_cbz_and_is_kept(batch, loop, magic, ext):
    """Un autre programme réécrit la source pendant la lecture de la page 2
    (date changée) : les pages lues pourraient venir de deux versions. Aucun
    CBZ, aucun temporaire, la source réécrite reste, l'échec est compté."""
    src = str(batch.folder / f"Aaaa{ext}")

    def rewritten():
        rewrite_later(src)
        return GREEN
    make_fake(batch.folder / f"Aaaa{ext}", magic,
              [("p01.png", RED), ("p02.png", rewritten), ("p03.png", BLUE)])
    summary = run_archive_loop(batch, loop, [src], True)
    assert content(batch.folder) == [f"Aaaa{ext}"]
    assert batch.trashed == []
    assert summary["converted_count"] == 0 and summary["errors_count"] == 1
    assert released(src)


def test_cbt_rewritten_in_place_between_two_pages_gives_no_cbz_and_is_kept(batch, monkeypatch):
    """Un TAR ouvert en lecture peut être réécrit sur place par un autre
    programme (Python l'ouvre en partageant l'écriture) : même règle que
    pour CBR et CB7."""
    src = make_cbt(batch.folder / "Aaaa.cbt", [("p01.png", RED), ("p02.png", GREEN)])
    # Lecture d'un membre TAR par le lecteur commun (espace de noms des
    # fonctions extraites d'archive_members, celui que lit ArchiveReader.read)
    readers = sys.modules["modules.qt.archive_loader"].open_archive.__globals__
    real_read = readers["_tar_info_read"]

    def read_then_rewrite(archive, member):
        rewrite_later(src)
        return real_read(archive, member)
    monkeypatch.setitem(readers, "_tar_info_read", read_then_rewrite)
    summary = run_archive_loop(batch, "_run_cbt_conversion", [src], True)
    assert content(batch.folder) == ["Aaaa.cbt"]
    assert summary["converted_count"] == 0 and summary["errors_count"] == 1


@pytest.mark.parametrize("permanent", [False, True])
def test_source_deleted_after_the_reread_keeps_the_complete_cbz(batch, monkeypatch, permanent):
    """Source supprimée par un autre programme après la relecture du CBZ,
    juste avant sa suppression par le lot : le CBZ complet est gardé sous son
    nom, la conversion comptée, l'échec de la suppression signalé."""
    src = make_fake(batch.folder / "Aaaa.cbr", RAR_MAGIC, [("p01.png", RED), ("p02.png", GREEN)])
    real_verify = utils.verify_written_cbz

    def verify_then_vanish(path, expected_count=None, shown_path=None):
        real_verify(path, expected_count, shown_path=shown_path)
        os.remove(src)
    monkeypatch.setattr(utils, "verify_written_cbz", verify_then_vanish)
    summary = run_archive_loop(batch, "_run_cbr_conversion", [src], permanent)
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("p01.png", RED), ("p02.png", GREEN)]
    assert summary["converted_count"] == 1 and summary["errors_count"] == 1
    assert "messages.errors.batch_source_delete_failed" in batch.log(summary)
    assert batch.trashed == []


def test_source_rewritten_after_the_reread_is_kept_with_the_complete_cbz(batch, monkeypatch):
    """Source réécrite pendant la relecture du CBZ, après la lecture de ses
    pages : le CBZ complet garde son nom, la source n'est pas supprimée."""
    src = make_fake(batch.folder / "Aaaa.cbr", RAR_MAGIC, [("p01.png", RED)])
    real_verify = utils.verify_written_cbz

    def verify_then_rewrite(path, expected_count=None, shown_path=None):
        real_verify(path, expected_count, shown_path=shown_path)
        rewrite_later(src)
    monkeypatch.setattr(utils, "verify_written_cbz", verify_then_rewrite)
    summary = run_archive_loop(batch, "_run_cbr_conversion", [src], True)
    assert content(batch.folder) == ["Aaaa.cbr", "Aaaa.cbz"]
    assert summary["converted_count"] == 1 and summary["errors_count"] == 1
    assert "messages.errors.batch_source_delete_failed" in batch.log(summary)


# ---------------------------------------------------------------------------
# Images → un CBZ par image
# ---------------------------------------------------------------------------

def test_image_converted_then_sent_to_the_trash(batch):
    src = batch.folder / "Aaaa.png"
    src.write_bytes(RED)
    summary = run_archive_loop(batch, "_run_img_conversion", [str(src)])
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("Aaaa.png", RED)]
    assert batch.trashed == ["Aaaa.png"]
    assert summary["converted_count"] == 1


def test_image_rewritten_after_its_reading_is_kept(batch, monkeypatch):
    """Image réécrite par un autre programme après sa lecture (pendant la
    relecture du CBZ) : elle n'est pas supprimée, le CBZ reste."""
    src = batch.folder / "Aaaa.png"
    src.write_bytes(RED)
    real_verify = utils.verify_written_cbz

    def verify_then_rewrite(path, expected_count=None, shown_path=None):
        real_verify(path, expected_count, shown_path=shown_path)
        rewrite_later(src)
    monkeypatch.setattr(utils, "verify_written_cbz", verify_then_rewrite)
    summary = run_archive_loop(batch, "_run_img_conversion", [str(src)], permanent=True)
    assert content(batch.folder) == ["Aaaa.cbz", "Aaaa.png"]
    assert summary["errors_count"] == 1


def test_image_permanent_deletion_skips_the_trash(batch):
    src = batch.folder / "Aaaa.png"
    src.write_bytes(RED)
    run_archive_loop(batch, "_run_img_conversion", [str(src)], permanent=True)
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert batch.trashed == []


def test_image_whose_deletion_fails_is_reported_and_the_cbz_kept(batch):
    src = batch.folder / "Aaaa.png"
    src.write_bytes(RED)

    def refuse(path):
        raise PermissionError("Corbeille refusée")
    batch.trash_hook = refuse
    summary = run_archive_loop(batch, "_run_img_conversion", [str(src)])
    assert content(batch.folder) == ["Aaaa.cbz", "Aaaa.png"]
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("Aaaa.png", RED)]
    assert summary["converted_count"] == 1
    assert "messages.errors.batch_source_delete_failed" in batch.log(summary)


def test_image_named_with_the_wrong_extension_gets_its_real_one(batch):
    src = batch.folder / "Aaaa.jpg"
    src.write_bytes(RED)                     # PNG nommé .jpg
    run_archive_loop(batch, "_run_img_conversion", [str(src)])
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("Aaaa.png", RED)]


def test_image_kept_when_the_new_cbz_does_not_reread(batch, monkeypatch):
    fail_reread(monkeypatch)
    src = batch.folder / "Aaaa.png"
    src.write_bytes(RED)
    run_archive_loop(batch, "_run_img_conversion", [str(src)])
    assert content(batch.folder) == ["Aaaa.png"]
    assert batch.trashed == []


@pytest.fixture
def error_journal(monkeypatch):
    """Erreurs écrites dans le journal des erreurs (défauts du programme)."""
    from modules.qt import error_log
    logged = []
    monkeypatch.setattr(error_log, "log_exception", lambda exc, *a: logged.append(exc))
    return logged


def test_unreadable_image_is_reported_and_kept(batch, error_journal):
    src = batch.folder / "Aaaa.png"
    src.write_bytes(RED[:20])
    summary = run_archive_loop(batch, "_run_img_conversion", [str(src)])
    assert content(batch.folder) == ["Aaaa.png"]
    assert "messages.errors.batch_image_unreadable" in batch.log(summary)
    assert error_journal == []     # cas normal : journal du lot seulement


@pytest.mark.parametrize("loop", ["_run_img_conversion", "_run_imgs_to_single_cbz"])
def test_image_log_tells_handled_and_ignored_files(batch, loop):
    """Journal des lots d'images lancés sur un dossier : images traitées,
    autres fichiers du dossier ignorés."""
    src = batch.folder / "Aaaa.png"
    src.write_bytes(RED[:20])                                  # erreur : journal écrit
    (batch.folder / "Bbbb.nfo").write_bytes(b"nfo")
    ignored = batch.ns["count_ignored_files"]([str(batch.folder)], [str(src)])
    if loop == "_run_img_conversion":
        args = ([str(src)], str(batch.folder), [str(batch.folder)], batch.callbacks(), False)
    else:
        args = ([str(src)], str(batch.folder), batch.callbacks(), False)
    batch.run_to_end(loop, *args, ignored_count=ignored)
    [summary] = batch.summaries
    log = batch.log(summary)
    assert "dialogs.batch_log.files_handled [('count', 1)]" in log
    assert "dialogs.batch_log.files_ignored [('count', 1)]" in log
    assert "total_files" not in log


def test_icon_and_multi_image_files_are_refused_without_error_journal(batch, error_journal):
    ico = batch.folder / "Aaaa.ico"
    Image.new("RGB", (16, 16), (1, 2, 3)).save(ico, "ICO")
    gif = batch.folder / "Bbbb.gif"
    frames = [Image.new("RGB", (8, 8), color) for color in ((255, 0, 0), (0, 0, 255))]
    frames[0].save(gif, "GIF", save_all=True, append_images=frames[1:])
    summary = run_archive_loop(batch, "_run_img_conversion", [str(ico), str(gif)])
    assert content(batch.folder) == ["Aaaa.ico", "Bbbb.gif"]
    log = batch.log(summary)
    assert "messages.errors.batch_image_ico" in log
    assert "messages.errors.batch_image_multiframe" in log
    assert error_journal == []


# ---------------------------------------------------------------------------
# Images → un seul CBZ
# ---------------------------------------------------------------------------

def run_single(batch, files, permanent=False):
    return batch.run("_run_imgs_to_single_cbz", files, str(batch.folder), batch.callbacks(),
                     permanent)


def test_gathered_image_rewritten_after_its_reading_is_the_only_one_kept(batch, monkeypatch):
    files = []
    for name, data in (("p01.png", RED), ("p02.png", GREEN)):
        (batch.folder / name).write_bytes(data)
        files.append(str(batch.folder / name))
    real_verify = utils.verify_written_cbz

    def verify_then_rewrite(path, expected_count=None, shown_path=None):
        real_verify(path, expected_count, shown_path=shown_path)
        rewrite_later(files[1])
    monkeypatch.setattr(utils, "verify_written_cbz", verify_then_rewrite)
    summary = run_single(batch, files, permanent=True)
    assert content(batch.folder) == ["comics.cbz", "p02.png"]
    assert summary["errors_count"] == 1


def test_images_gathered_in_one_cbz_then_sent_to_the_trash(batch):
    files = []
    for name, data in (("p02.png", GREEN), ("p01.png", RED), ("p03.png", BLUE)):
        (batch.folder / name).write_bytes(data)
        files.append(str(batch.folder / name))
    summary = run_single(batch, files)
    assert cbz_pages(batch.folder / "comics.cbz") == [("p01.png", RED), ("p02.png", GREEN),
                                                      ("p03.png", BLUE)]
    assert content(batch.folder) == ["comics.cbz"]
    assert sorted(batch.trashed) == ["p01.png", "p02.png", "p03.png"]
    assert summary["converted_count"] == 3


def test_images_gathered_with_permanent_deletion_skip_the_trash(batch):
    files = []
    for name, data in (("p01.png", RED), ("p02.png", GREEN)):
        (batch.folder / name).write_bytes(data)
        files.append(str(batch.folder / name))
    run_single(batch, files, permanent=True)
    assert content(batch.folder) == ["comics.cbz"]
    assert batch.trashed == []


def test_image_that_cannot_be_deleted_is_reported_and_the_others_deleted(batch):
    files = []
    for name, data in (("p01.png", RED), ("p02.png", GREEN), ("p03.png", BLUE)):
        (batch.folder / name).write_bytes(data)
        files.append(str(batch.folder / name))

    def refuse_second(path):
        if os.path.basename(path) == "p02.png":
            raise PermissionError("Corbeille refusée")
    batch.trash_hook = refuse_second
    summary = run_single(batch, files)
    assert content(batch.folder) == ["comics.cbz", "p02.png"]
    assert len(cbz_pages(batch.folder / "comics.cbz")) == 3
    assert summary["converted_count"] == 3
    assert batch.log(summary).count("messages.errors.batch_source_delete_failed") == 1


def test_unreadable_image_is_kept_and_the_others_gathered(batch, error_journal):
    (batch.folder / "p01.png").write_bytes(RED)
    (batch.folder / "p02.png").write_bytes(RED[:20])
    files = [str(batch.folder / "p01.png"), str(batch.folder / "p02.png")]
    summary = run_single(batch, files)
    assert cbz_pages(batch.folder / "comics.cbz") == [("p01.png", RED)]
    assert content(batch.folder) == ["comics.cbz", "p02.png"]
    assert batch.trashed == ["p01.png"]
    assert summary["errors_count"] == 1
    assert error_journal == []


def test_no_image_deleted_when_the_single_cbz_does_not_reread(batch, monkeypatch):
    fail_reread(monkeypatch)
    for name, data in (("p01.png", RED), ("p02.png", GREEN)):
        (batch.folder / name).write_bytes(data)
    run_single(batch, [str(batch.folder / "p01.png"), str(batch.folder / "p02.png")],
               permanent=True)
    assert content(batch.folder) == ["p01.png", "p02.png"]
    assert batch.trashed == []


def test_no_cbz_created_when_no_image_is_readable(batch):
    (batch.folder / "p01.png").write_bytes(RED[:20])
    run_single(batch, [str(batch.folder / "p01.png")])
    assert content(batch.folder) == ["p01.png"]
    assert no_temp_left(batch.folder)


# ---------------------------------------------------------------------------
# Recompression (remplacement de l'original sur place)
# ---------------------------------------------------------------------------

def run_recompress(batch, files, level=0):
    return batch.run("_run_recompress", files, str(batch.folder), [str(batch.folder)],
                     batch.callbacks(), level)


COMMENT = b'{"ComicBookInfo/1.0": {}}'


# Homonymes voulus (deux membres p01.png) : zipfile avertit à leur écriture,
# par make_zip comme par la recompression
@pytest.mark.filterwarnings("ignore:Duplicate name:UserWarning")
def test_recompression_keeps_every_member_and_the_archive_comment(batch):
    src = make_zip(batch.folder / "Aaaa.cbz",
                   [("p01.png", RED), ("p01.png", GREEN), ("info.nfo", b"texte")],
                   comment=COMMENT)
    summary = run_recompress(batch, [src], level=0)
    assert cbz_pages(src) == [("p01.png", RED), ("p01.png", GREEN), ("info.nfo", b"texte")]
    with zipfile.ZipFile(src) as zf:
        assert zf.comment == COMMENT
        assert all(i.compress_type == zipfile.ZIP_STORED for i in zf.infolist())
    assert summary["recompressed_count"] == 1
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert batch.trashed == []


def test_cbz_already_at_the_wanted_level_is_left_untouched(batch):
    src = make_zip(batch.folder / "Aaaa.cbz", [("p01.png", RED)],
                   compression=zipfile.ZIP_STORED)
    before = open(src, "rb").read()
    summary = run_recompress(batch, [src], level=0)
    assert open(src, "rb").read() == before
    assert summary["already_optimal_count"] == 1


# ---------------------------------------------------------------------------
# Fichiers système inutiles (system_files)
# ---------------------------------------------------------------------------

SYSTEM = [("Aaaa/Thumbs.db", b"cache"), ("__MACOSX/Aaaa/._p01.png", b"x"), ("Aaaa/info.nfo", b"n")]


def test_recompression_removes_system_files_even_at_the_wanted_level(batch):
    src = make_zip(batch.folder / "Aaaa.cbz", [("Aaaa/p01.png", RED)] + SYSTEM, comment=COMMENT,
                   compression=zipfile.ZIP_STORED)
    summary = run_recompress(batch, [src], level=0)
    assert cbz_pages(src) == [("Aaaa/p01.png", RED), ("Aaaa/info.nfo", b"n")]
    with zipfile.ZipFile(src) as zf:
        assert zf.comment == COMMENT
    assert summary["recompressed_count"] == 1 and summary["already_optimal_count"] == 0
    assert summary["system_files"] == [
        ("Aaaa.cbz", ("Aaaa/Thumbs.db", "__MACOSX/Aaaa/._p01.png"))]
    assert "Aaaa.cbz: Aaaa/Thumbs.db, __MACOSX/Aaaa/._p01.png" in batch.log(summary)


@pytest.mark.parametrize("loop", ["_run_cbt_conversion", "_run_recompress"])
def test_archive_made_only_of_system_files_is_reported_and_kept(batch, loop):
    only = [("Thumbs.db", b"cache"), (".DS_Store", b"x")]
    if loop == "_run_recompress":
        src = make_zip(batch.folder / "Aaaa.cbz", only)
    else:
        src = make_cbt(batch.folder / "Aaaa.cbt", only)
    before = open(src, "rb").read()
    summary = (run_recompress(batch, [src]) if loop == "_run_recompress"
               else run_archive_loop(batch, loop, [src]))
    assert open(src, "rb").read() == before and content(batch.folder) == [os.path.basename(src)]
    assert summary["errors_count"] == 1 and summary["system_files"] == [] and batch.trashed == []


@pytest.mark.parametrize("ext, loop, magic", [
    ("cbt", "_run_cbt_conversion", None), ("cbr", "_run_cbr_conversion", RAR_MAGIC),
    ("cb7", "_run_cb7_conversion", SEVEN_ZIP_MAGIC)])
def test_conversion_leaves_the_system_files_out(batch, ext, loop, magic):
    pages = [("Aaaa/p01.png", RED)] + SYSTEM
    path = batch.folder / f"Aaaa.{ext}"
    src = make_fake(path, magic, pages) if magic else make_cbt(path, pages)
    summary = run_archive_loop(batch, loop, [src])
    names = [name.rsplit("/", 1)[-1] for name, _data in cbz_pages(batch.folder / "Aaaa.cbz")]
    assert sorted(names) == ["info.nfo", "p01.png"]
    [(name, removed)] = summary["system_files"]
    assert name == f"Aaaa.{ext}" and len(removed) == 2
    assert summary["converted_count"] == 1 and batch.trashed == [f"Aaaa.{ext}"]


@pytest.mark.parametrize("ext, loop", [
    ("cbt", "_run_cbt_conversion"), ("cbr", "_run_cbr_conversion"),
    ("cb7", "_run_cb7_conversion")])
def test_misnamed_archive_with_system_files_is_rewritten(batch, ext, loop):
    src = make_zip(batch.folder / f"Aaaa.{ext}", [("p01.png", RED), ("Thumbs.db", b"cache")])
    summary = run_archive_loop(batch, loop, [src])
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("p01.png", RED)]
    assert summary["converted_count"] == 1 and summary["renamed_cbz"] == 0
    assert summary["system_files"] == [(f"Aaaa.{ext}", ("Thumbs.db",))]
    assert batch.trashed == [f"Aaaa.{ext}"]


def test_original_kept_when_the_recompressed_cbz_fails_its_check(batch, monkeypatch):
    src = make_zip(batch.folder / "Aaaa.cbz", [("p01.png", RED), ("p02.png", GREEN)])
    before = open(src, "rb").read()

    def fail(path, expected_count, shown_path=None):
        raise utils.WrittenFileCheckError(shown_path or path, detail="structure refusée")
    monkeypatch.setattr(utils, "check_written_cbz_structure", fail)
    summary = run_recompress(batch, [src], level=0)
    assert open(src, "rb").read() == before
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert summary["recompressed_count"] == 0 and summary["errors_count"] == 1


def test_real_non_cbz_archive_is_ignored(batch):
    src = make_cbt(batch.folder / "Aaaa.cbr", [("p01.png", RED)])
    before = open(src, "rb").read()
    summary = run_recompress(batch, [src], level=0)
    assert open(src, "rb").read() == before
    assert summary["ignored_count"] == 1


def test_zip_named_cbr_is_renamed_then_recompressed(batch):
    src = make_zip(batch.folder / "Aaaa.cbr", [("p01.png", RED)])
    summary = run_recompress(batch, [src], level=0)
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("p01.png", RED)]
    assert summary["renamed_count"] == 1 and summary["recompressed_count"] == 1


def test_recompression_changes_only_the_compression_of_each_member(batch):
    """Date, commentaire, données supplémentaires et attributs des membres : ils
    étaient remplacés par ceux d'un membre neuf, à la date du jour."""
    src = batch.folder / "Aaaa.cbz"
    with zipfile.ZipFile(src, "w") as zf:
        info = zipfile.ZipInfo("p01.png", date_time=(2001, 2, 3, 4, 5, 6))
        info.comment = b"note"
        info.extra = b"\x99\x99\x02\x00ab"
        info.external_attr = 0o644 << 16
        zf.writestr(info, RED)
    summary = run_recompress(batch, [str(src)], level=6)
    assert summary["recompressed_count"] == 1
    with zipfile.ZipFile(src) as zf:
        [written] = zf.infolist()
        assert written.compress_type == zipfile.ZIP_DEFLATED and zf.read(written) == RED
        assert written.filename == "p01.png"
        assert written.date_time == (2001, 2, 3, 4, 5, 6)
        assert written.comment == b"note"
        assert written.extra == b"\x99\x99\x02\x00ab"
        assert written.external_attr >> 16 == 0o644


LONG_TEXT = b"".join(str(i).encode() for i in range(50000))


def test_cbz_already_at_the_wanted_level_above_zero_is_left_untouched(batch):
    """Un ZIP n'indique pas son taux : tout était réécrit à chaque passage, et sa date
    changeait. Un dossier de l'archive ne compte pas dans la comparaison."""
    src = batch.folder / "Aaaa.cbz"
    with zipfile.ZipFile(src, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        zf.writestr("Bbbb/", b"")
        zf.writestr("Bbbb/p01.txt", LONG_TEXT)
    before, modified = src.read_bytes(), src.stat().st_mtime_ns
    summary = run_recompress(batch, [str(src)], level=6)
    assert summary["already_optimal_count"] == 1 and summary["recompressed_count"] == 0
    assert src.read_bytes() == before and src.stat().st_mtime_ns == modified
    assert content(batch.folder) == ["Aaaa.cbz"]          # aucun temporaire laissé
    assert batch.open_comics_updates == []


def test_cbz_at_another_level_is_rewritten(batch):
    src = batch.folder / "Aaaa.cbz"
    with zipfile.ZipFile(src, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
        zf.writestr("p01.txt", LONG_TEXT)
    # Taille attendue au taux demandé : un taux plus élevé ne donne pas toujours moins,
    # et ces chiffres pèsent justement plus au taux 9 qu'au taux 1
    deflater = zlib.compressobj(9, zlib.DEFLATED, -15)
    expected = len(deflater.compress(LONG_TEXT) + deflater.flush())
    summary = run_recompress(batch, [str(src)], level=9)
    assert summary["recompressed_count"] == 1
    with zipfile.ZipFile(src) as zf:
        assert zf.getinfo("p01.txt").compress_size == expected
        assert zf.read("p01.txt") == LONG_TEXT


def test_every_member_is_examined_before_saying_nothing_is_compressed(batch):
    """Seul le premier l'était : un CBZ dont les pages sont compressées, mais pas le
    premier fichier, passait pour déjà sans compression."""
    src = batch.folder / "Aaaa.cbz"
    with zipfile.ZipFile(src, "w") as zf:
        zf.writestr("ComicInfo.xml", b"<ComicInfo/>", compress_type=zipfile.ZIP_STORED)
        zf.writestr("p01.txt", LONG_TEXT, compress_type=zipfile.ZIP_DEFLATED)
    summary = run_recompress(batch, [str(src)], level=0)
    assert summary["recompressed_count"] == 1 and summary["already_optimal_count"] == 0
    with zipfile.ZipFile(src) as zf:
        assert all(i.compress_type == zipfile.ZIP_STORED for i in zf.infolist())
        assert zf.read("p01.txt") == LONG_TEXT


def test_unknown_file_is_an_error_not_an_ignored_cbz(batch):
    """Rien ne dit qu'un fichier illisible ou de format inconnu n'est pas un CBZ."""
    src = batch.folder / "Aaaa.cbz"
    src.write_bytes(b"ni ZIP ni rien d'autre")
    summary = run_recompress(batch, [str(src)], level=0)
    assert summary["ignored_count"] == 0 and summary["errors_count"] == 1
    assert "Aaaa.cbz" in batch.log(summary)
    assert src.read_bytes() == b"ni ZIP ni rien d'autre"


def test_vanished_file_is_an_error(batch):
    summary = run_recompress(batch, [str(batch.folder / "Absent.cbz")], level=0)
    assert summary["ignored_count"] == 0 and summary["errors_count"] == 1


def test_ignored_archive_is_counted_without_writing_a_log(batch):
    """Vraie archive d'un autre format : comptée avec les fichiers ignorés,
    jamais listée ; sans erreur ni renommage, aucun journal."""
    src = make_cbt(batch.folder / "Aaaa.cbr", [("p01.png", RED)])
    summary = run_recompress(batch, [src], level=0)
    assert summary["ignored_count"] == 1 and summary["errors_count"] == 0
    assert summary["total"] == 0 and summary["log_path"] is None


def test_recompression_log_counts_handled_and_ignored_files_once(batch):
    """Journal de la recompression lancée sur un dossier : fichiers traités
    (passés par la recompression), une seule notion de fichiers ignorés
    (vraies archives d'un autre format et autres fichiers du dossier, jamais
    listés), renommage par ancienne et nouvelle extension ; le résumé compte
    de la même façon."""
    make_zip(batch.folder / "Aaaa.cbz", [("p01.png", RED)])
    make_zip(batch.folder / "Bbbb.cbr", [("p01.png", RED)])          # ZIP nommé .cbr
    make_cbt(batch.folder / "Cccc.cbr", [("p01.png", RED)])          # vraie archive TAR
    (batch.folder / "Dddd.nfo").write_bytes(b"nfo")
    files = sorted(str(p) for p in batch.folder.iterdir() if p.suffix != ".nfo")
    ignored = batch.ns["count_ignored_files"]([str(batch.folder)], files)
    batch.run_to_end("_run_recompress", files, str(batch.folder), [str(batch.folder)],
                     batch.callbacks(), 0, ignored_count=ignored)
    [summary] = batch.summaries
    log = batch.log(summary)
    assert "dialogs.batch_log.files_handled [('count', 2)]" in log
    assert "dialogs.batch_log.files_ignored [('count', 2)]" in log
    assert "('kind', 'CBR→CBZ')" in log
    assert "Cccc.cbr" not in log
    for gone in ("total_files", "ignored_not_cbz", "renamed_misnamed"):
        assert gone not in log
    assert summary["total"] == 2 and summary["ignored_count"] == 2


def test_cancelled_recompression_counts_only_the_files_it_processed(batch, monkeypatch):
    first = make_zip(batch.folder / "Aaaa.cbz", [("p01.png", RED)])
    second = make_zip(batch.folder / "Bbbb.cbz", [("p01.png", RED)])
    third = make_zip(batch.folder / "Cccc.cbz", [("p01.png", RED)])
    thumbnails = []

    def thumbnail(*args):
        thumbnails.append(args)
        if len(thumbnails) == 2:                  # pendant le deuxième fichier
            batch.progress[-1].cancel_event.set()
    monkeypatch.setitem(batch.ns["_run_recompress"].__globals__, "_pil_to_qimage", thumbnail)
    summary = run_recompress(batch, [first, second, third], level=0)
    assert summary["total"] == 1 and summary["recompressed_count"] == 1


def test_the_previous_cover_leaves_with_the_previous_name():
    window_class = ast_loader.load_methods("batch_dialogs_qt.py", "_ProgressDialog", ["set_filename"])
    shown = {"name": "Aaaa.cbz", "cover": "Aaaa"}
    window = types.SimpleNamespace(
        _filename_lbl=types.SimpleNamespace(setText=lambda t: shown.update(name=t)),
        _thumb_lbl=types.SimpleNamespace(clear=lambda: shown.update(cover=None)),
        _grow_to_texts=lambda: None)
    window_class.set_filename(window, "Bbbb.cbz")
    assert shown == {"name": "Bbbb.cbz", "cover": None}
    window_class.set_filename(window, lambda: "Cccc.cbz (1 o)")
    assert shown["name"] == "Cccc.cbz (1 o)"


@pytest.mark.parametrize("fmt, reduced", [("JPEG", True), ("PNG", False)])
def test_a_jpeg_cover_is_decoded_at_a_reduced_size(fmt, reduced):
    class FakeQImage:
        Format_RGBA8888 = None

        def __init__(self, _data, width, height, _format):
            self.size = (width, height)

        def copy(self):
            return self

    from modules.qt import entries

    ns = ast_loader.load("batch_dialogs_qt.py", ["_pil_to_qimage"], QImage=FakeQImage)
    data = io.BytesIO()
    Image.new("RGB", (2000, 3000), "red").save(data, fmt)
    decoded = []

    def thumbnail(img, w, h):
        decoded.append(img.size)
        return entries.create_centered_thumbnail(img, w, h)

    cover = ns["_pil_to_qimage"](Image.open(data), 150, 210,
                                 {"create_centered_thumbnail": thumbnail})
    assert cover.size == (150, 210)
    assert (decoded[0][0] < 2000) == reduced
    assert decoded[0][0] >= 300


def test_only_rewritten_files_are_reported_to_the_panels(batch):
    rewritten = make_zip(batch.folder / "Aaaa.cbz", [("p01.png", RED)])
    untouched = make_zip(batch.folder / "Bbbb.cbz", [("p01.png", RED)],
                         compression=zipfile.ZIP_STORED)
    run_recompress(batch, [rewritten, untouched], level=0)
    assert batch.open_comics_updates == [([rewritten], 0)]


def test_open_comic_takes_the_new_compression_state(tmp_path):
    """Seul le panneau du fichier réécrit change, et sa barre de statut est redessinée."""
    update = ast_loader.load("batch_dialogs_qt.py", {"_update_open_comics_compression"})[
        "_update_open_comics_compression"]
    path = tmp_path / "Aaaa.cbz"
    path.write_bytes(b"x")

    def panel(current_file):
        state = types.SimpleNamespace(current_file=current_file, zip_compression_state="deflated")
        shown = []
        return types.SimpleNamespace(_state=state, shown=shown,
                                     _update_status_bar=lambda: shown.append(True))
    same, other, empty = panel(str(path)), panel(str(tmp_path / "Bbbb.cbz")), panel(None)
    parent = types.SimpleNamespace(window=lambda: types.SimpleNamespace(
        _all_panels=lambda: [same, other, empty]))
    update(parent, [str(path)], 0)
    assert same._state.zip_compression_state == "stored" and same.shown == [True]
    assert other._state.zip_compression_state == "deflated" and other.shown == []
    assert empty._state.zip_compression_state == "deflated" and empty.shown == []


# ---------------------------------------------------------------------------
# Limite de taille par fichier de l'archive (MAX_MEMBER_SIZE), vignette comprise
# ---------------------------------------------------------------------------
# La limite vaut pour chaque fichier contenu dans l'archive, jamais pour
# l'archive entière : ici abaissée à 500 octets pour le test.

@pytest.fixture
def small_limit(monkeypatch):
    readers = sys.modules["modules.qt.archive_loader"]._check_member_size.__globals__
    monkeypatch.setitem(readers, "MAX_MEMBER_SIZE", 500)


def test_recompression_refuses_an_oversized_member_and_keeps_the_original(batch, small_limit):
    src = make_zip(batch.folder / "Aaaa.cbz", [("a.png", b"x" * 5000), ("p01.png", RED)])
    before = open(src, "rb").read()
    summary = run_recompress(batch, [src], level=0)
    assert open(src, "rb").read() == before
    assert content(batch.folder) == ["Aaaa.cbz"]          # aucun temporaire laissé
    assert summary["recompressed_count"] == 0 and summary["errors_count"] == 1


def test_large_archive_of_normal_pages_is_recompressed(batch, small_limit):
    """Archive plus grosse que la limite, mais aucun fichier ne la dépasse."""
    pages = [(f"p{i:02d}.png", png((i, i, i))) for i in range(1, 21)]
    src = make_zip(batch.folder / "Aaaa.cbz", pages)
    assert os.path.getsize(src) > 500
    summary = run_recompress(batch, [src], level=0)
    assert cbz_pages(src) == pages
    assert summary["recompressed_count"] == 1


def test_cbr_thumbnail_never_reads_an_oversized_page(batch, small_limit):
    src = make_fake(batch.folder / "Aaaa.cbr", RAR_MAGIC,
                    [("p01.png", b"x" * 5000), ("p02.png", RED)])
    run_archive_loop(batch, "_run_cbr_conversion", [src])
    assert "p01.png" not in READ_LOG
    assert content(batch.folder) == ["Aaaa.cbr"]          # page refusée : source gardée


# ---------------------------------------------------------------------------
# PDF → CBZ (moteur PDF scripté)
# ---------------------------------------------------------------------------

def make_pdf(batch, name, **script):
    path = batch.folder / name
    path.write_bytes(b"%PDF-1.4")
    PDF_ENGINE.scripts[str(path)] = script
    return str(path)


def run_pdf(batch, files, permanent=False):
    return batch.run("_run_pdf_conversion", files, str(batch.folder), [str(batch.folder)],
                     batch.callbacks(), permanent, types.SimpleNamespace(renumber_mode=0))


def test_pdf_converted_then_sent_to_the_trash(batch):
    a, b = jpg((255, 0, 0)), jpg((0, 0, 255))
    src = make_pdf(batch, "Aaaa.pdf", pages=[a, b])
    summary = run_pdf(batch, [src])
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("01.jpg", a), ("02.jpg", b)]
    assert batch.trashed == ["Aaaa.pdf"]
    assert summary["converted_count"] == 1 and summary["errors_count"] == 0
    assert PDF_ENGINE.spawned == 1


def test_pdf_rewritten_while_its_pages_are_rendered_gives_no_cbz_and_is_kept(batch):
    """PDF réécrit par un autre programme pendant le rendu de ses pages (le
    process le lit page par page) : aucun CBZ, PDF gardé, moteur non
    remplacé (il a fini son document normalement)."""
    src = make_pdf(batch, "Aaaa.pdf", pages=[jpg((255, 0, 0)), jpg((0, 0, 255))])
    PDF_ENGINE.scripts[src]["on_convert"] = lambda: rewrite_later(src)
    summary = run_pdf(batch, [src], permanent=True)
    assert content(batch.folder) == ["Aaaa.pdf"]
    assert summary["converted_count"] == 0 and summary["errors_count"] == 1
    assert PDF_ENGINE.spawned == 1


def test_pdf_permanent_deletion_skips_the_trash(batch):
    src = make_pdf(batch, "Aaaa.pdf", pages=[jpg((1, 1, 1))])
    run_pdf(batch, [src], permanent=True)
    assert content(batch.folder) == ["Aaaa.cbz"]
    assert batch.trashed == []


def test_pdf_whose_deletion_fails_is_reported_and_the_cbz_kept(batch):
    page = jpg((1, 1, 1))
    src = make_pdf(batch, "Aaaa.pdf", pages=[page])

    def refuse(path):
        raise PermissionError("Corbeille refusée")
    batch.trash_hook = refuse
    summary = run_pdf(batch, [src])
    assert content(batch.folder) == ["Aaaa.cbz", "Aaaa.pdf"]
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("01.jpg", page)]
    assert summary["converted_count"] == 1
    assert "messages.errors.batch_source_delete_failed" in batch.log(summary)


def test_pdf_page_in_png_keeps_its_real_extension(batch):
    src = make_pdf(batch, "Aaaa.pdf", pages=[RED])
    run_pdf(batch, [src])
    assert cbz_pages(batch.folder / "Aaaa.cbz") == [("01.png", RED)]


def test_pdf_with_a_page_that_does_not_render_is_kept(batch):
    src = make_pdf(batch, "Aaaa.pdf", pages=[jpg((1, 1, 1)), "page_error", jpg((2, 2, 2))])
    summary = run_pdf(batch, [src])
    assert content(batch.folder) == ["Aaaa.pdf"]
    assert batch.trashed == []
    assert "messages.errors.batch_incomplete_kept" in batch.log(summary)
    assert PDF_ENGINE.spawned == 1                     # page non rendue : moteur gardé


def test_pdf_with_missing_pages_is_kept(batch):
    src = make_pdf(batch, "Aaaa.pdf", pages=[jpg((1, 1, 1))], total=3)
    summary = run_pdf(batch, [src])
    assert content(batch.folder) == ["Aaaa.pdf"]
    assert "messages.errors.batch_incomplete_kept" in batch.log(summary)


def test_pdf_log_tells_handled_and_ignored_files(batch):
    """Journal du lot PDF lancé sur un dossier : PDF traités, autres
    fichiers du dossier ignorés."""
    src = make_pdf(batch, "Aaaa.pdf", pages=[jpg((1, 1, 1))], error=True)
    (batch.folder / "Bbbb.nfo").write_bytes(b"nfo")
    ignored = batch.ns["count_ignored_files"]([str(batch.folder)], [src])
    batch.run_to_end("_run_pdf_conversion", [src], str(batch.folder), [str(batch.folder)],
                     batch.callbacks(), False, types.SimpleNamespace(renumber_mode=0),
                     ignored_count=ignored)
    [summary] = batch.summaries
    log = batch.log(summary)
    assert "dialogs.batch_log.files_handled [('count', 1)]" in log
    assert "dialogs.batch_log.files_ignored [('count', 1)]" in log
    assert "total_files" not in log


def test_pdf_engine_error_keeps_the_pdf_and_replaces_the_engine(batch):
    first = make_pdf(batch, "Aaaa.pdf", pages=[jpg((1, 1, 1))], error=True)
    second = make_pdf(batch, "Bbbb.pdf", pages=[jpg((2, 2, 2))])
    summary = run_pdf(batch, [first, second])
    assert content(batch.folder) == ["Aaaa.pdf", "Bbbb.cbz"]
    assert PDF_ENGINE.spawned == 2                     # moteur remplacé pour le suivant
    assert summary["converted_count"] == 1 and summary["errors_count"] == 1


def test_pdf_engine_is_replaced_every_few_files(batch, monkeypatch):
    """Moteur gardé pour tout le lot, remplacé entre deux fichiers tous les
    _PDF_FILES_PER_ENGINE PDF (limite abaissée) : sa mémoire augmente un peu
    à chaque PDF. Chaque PDF est converti."""
    monkeypatch.setitem(batch.ns, "_PDF_FILES_PER_ENGINE", 2)
    files = [make_pdf(batch, f"Aaaa{i}.pdf", pages=[jpg((i, i, i))]) for i in range(5)]
    summary = run_pdf(batch, files)
    assert PDF_ENGINE.spawned == 3                     # 2 + 2 + 1 fichiers
    assert summary["converted_count"] == 5 and summary["errors_count"] == 0
    assert content(batch.folder) == [f"Aaaa{i}.cbz" for i in range(5)]


def test_password_protected_pdf_is_skipped_and_kept(batch):
    src = make_pdf(batch, "Aaaa.pdf", pages=[], password=True)
    summary = run_pdf(batch, [src])
    assert content(batch.folder) == ["Aaaa.pdf"]
    assert "messages.errors.pdf_encrypted_skipped" in batch.log(summary)


def test_pdf_protected_by_its_owner_is_converted_but_never_deleted(batch):
    src = make_pdf(batch, "Aaaa.pdf", pages=[jpg((1, 1, 1))], owner=True)
    summary = run_pdf(batch, [src], permanent=True)
    assert content(batch.folder) == ["Aaaa.cbz", "Aaaa.pdf"]
    assert summary["converted_count"] == 1


def test_pdf_kept_when_the_new_cbz_does_not_reread(batch, monkeypatch):
    fail_reread(monkeypatch)
    src = make_pdf(batch, "Aaaa.pdf", pages=[jpg((1, 1, 1))])
    summary = run_pdf(batch, [src])
    assert content(batch.folder) == ["Aaaa.pdf"]
    assert summary["converted_count"] == 0 and summary["errors_count"] == 1
    assert PDF_ENGINE.spawned == 1                     # le moteur avait fini son document


# ---------------------------------------------------------------------------
# Place insuffisante sur le disque : le lot entier s'arrête
# ---------------------------------------------------------------------------

def disk_almost_full(monkeypatch):
    """10 octets libres (utils.check_free_space, appelée par write_cbz)."""
    monkeypatch.setattr(shutil, "disk_usage", lambda _p: types.SimpleNamespace(free=10))


def two_sources(batch, kind):
    """Deux fichiers à traiter par le lot `kind` -> (fichiers, lanceur du lot)."""
    if kind == "cbt":
        files = [make_cbt(batch.folder / f"{n}.cbt", [("p01.png", RED)]) for n in ("Aaaa", "Bbbb")]
        return files, lambda: run_archive_loop(batch, "_run_cbt_conversion", files)
    if kind == "cbr":
        files = [make_fake(batch.folder / f"{n}.cbr", RAR_MAGIC, [("p01.png", RED)])
                 for n in ("Aaaa", "Bbbb")]
        return files, lambda: run_archive_loop(batch, "_run_cbr_conversion", files)
    if kind == "cb7":
        files = [make_fake(batch.folder / f"{n}.cb7", SEVEN_ZIP_MAGIC, [("p01.png", RED)])
                 for n in ("Aaaa", "Bbbb")]
        return files, lambda: run_archive_loop(batch, "_run_cb7_conversion", files)
    if kind == "img":
        files = []
        for n in ("Aaaa", "Bbbb"):
            (batch.folder / f"{n}.png").write_bytes(RED)
            files.append(str(batch.folder / f"{n}.png"))
        return files, lambda: run_archive_loop(batch, "_run_img_conversion", files)
    files = [make_zip(batch.folder / f"{n}.cbz", [("p01.png", RED)]) for n in ("Aaaa", "Bbbb")]
    return files, lambda: run_recompress(batch, files, level=9)


@pytest.mark.parametrize("kind", ["cbt", "cbr", "cb7", "img", "recompress"])
def test_batch_stops_when_the_disk_has_no_room_left(batch, monkeypatch, kind):
    """Place vérifiée avant d'écrire chaque CBZ (write_cbz) : faute de place,
    le lot s'arrête au premier fichier — les suivants ne la trouveraient pas
    non plus. Rien n'est écrit ni supprimé, aucun temporaire laissé, et le
    résumé annonce l'arrêt avec le nombre de fichiers non traités."""
    files, run = two_sources(batch, kind)
    before = {f: open(f, "rb").read() for f in files}
    disk_almost_full(monkeypatch)
    summary = run()
    assert {f: open(f, "rb").read() for f in files} == before
    assert content(batch.folder) == sorted(os.path.basename(f) for f in files)
    assert batch.trashed == [] and no_temp_left(batch.folder)
    assert summary["disk_full"] == {"count": 2, "last_done": None}
    assert summary["errors_count"] == 1                 # le premier fichier seulement
    assert "messages.errors.batch_stopped_disk_full" in batch.log(summary)
    assert released(*files)


def test_disk_filled_during_the_write_stops_the_batch_too(batch, monkeypatch):
    """La taille prévue n'est qu'une estimation : un disque rempli pendant
    l'écriture (ENOSPC) arrête aussi le lot, source gardée, CBZ jamais créé."""
    import errno
    files, run = two_sources(batch, "cbt")

    def full(path):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(utils, "fsync_file", full)
    summary = run()
    assert content(batch.folder) == ["Aaaa.cbt", "Bbbb.cbt"]
    assert summary["disk_full"]["count"] == 2 and summary["converted_count"] == 0
    assert no_temp_left(batch.folder)


def test_batch_stopped_on_the_second_file_counts_only_the_unprocessed_ones(batch, monkeypatch):
    files, run = two_sources(batch, "cbt")
    real_check = utils.check_free_space
    calls = []

    def room_for_one(dest, needed):
        calls.append(dest)
        if len(calls) == 2:
            raise utils.DiskSpaceError(needed, 10)
        real_check(dest, needed)
    monkeypatch.setattr(utils, "check_free_space", room_for_one)
    summary = run()
    assert content(batch.folder) == ["Aaaa.cbz", "Bbbb.cbt"]
    assert summary["converted_count"] == 1
    # Dernier fichier fini sans erreur, annoncé avec l'arrêt (résumé et journal)
    assert summary["disk_full"] == {"count": 1, "last_done": "Aaaa.cbt"}
    assert "messages.errors.batch_last_done [('name', 'Aaaa.cbt')]" in batch.log(summary)
    # Fichiers réellement faits : le second, arrêté faute de place, n'en est pas
    assert "dialogs.batch_log.files_handled [('count', 1)]" in batch.log(summary)


def test_last_processed_file_counts_a_renamed_one(batch, monkeypatch):
    """Fichier simplement renommé (ZIP nommé .cbt) : fini sans erreur, donc
    « dernier fichier traité »."""
    renamed = make_zip(batch.folder / "Aaaa.cbt", [("p01.png", RED)])
    full = make_cbt(batch.folder / "Bbbb.cbt", [("p01.png", RED)])
    disk_almost_full(monkeypatch)
    summary = run_archive_loop(batch, "_run_cbt_conversion", [renamed, full])
    assert summary["disk_full"] == {"count": 1, "last_done": "Aaaa.cbt"}


def test_last_processed_file_counts_a_cbz_already_at_the_wanted_level(batch, monkeypatch):
    disk_almost_full(monkeypatch)
    stored = make_zip(batch.folder / "Cccc.cbz", [("p01.png", RED)], compression=zipfile.ZIP_STORED)
    other = make_zip(batch.folder / "Dddd.cbz", [("p01.png", RED)])
    summary = run_recompress(batch, [stored, other], level=0)
    assert summary["disk_full"] == {"count": 1, "last_done": "Cccc.cbz"}


def test_single_cbz_without_room_is_never_created_and_no_image_deleted(batch, monkeypatch):
    files = []
    for name, data in (("p01.png", RED), ("p02.png", GREEN)):
        (batch.folder / name).write_bytes(data)
        files.append(str(batch.folder / name))
    disk_almost_full(monkeypatch)
    summary = run_single(batch, files, permanent=True)
    assert content(batch.folder) == ["p01.png", "p02.png"]
    assert batch.trashed == [] and no_temp_left(batch.folder)
    assert summary["disk_full"] == {"count": 2, "last_done": None}
    assert summary["converted_count"] == 0


def test_pdf_batch_stops_when_the_disk_fills_during_the_write(batch, monkeypatch):
    """Taille des pages rendues inconnue d'avance : seul un disque rempli
    pendant l'écriture arrête le lot PDF."""
    import errno
    files = [make_pdf(batch, f"Aaaa{i}.pdf", pages=[jpg((i, i, i))]) for i in range(2)]

    def full(path):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(utils, "fsync_file", full)
    summary = run_pdf(batch, files)
    assert content(batch.folder) == ["Aaaa0.pdf", "Aaaa1.pdf"]
    assert summary["disk_full"]["count"] == 2 and summary["converted_count"] == 0
    assert "messages.errors.batch_stopped_disk_full" in batch.log(summary)


def test_written_batches_pass_their_expected_size_to_the_writer():
    """Chaque appel de l'écrivain des lots donne la taille prévue du CBZ
    (needed), sauf le lot PDF, dont les pages rendues ont une taille
    inconnue d'avance."""
    import ast
    tree = ast_loader.module_tree(ast_loader.QT_DIR / "batch_dialogs_qt.py")
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    for name in LOOPS - {"_run_pdf_conversion"}:
        calls = [c for c in ast.walk(funcs[name]) if isinstance(c, ast.Call)
                 and getattr(c.func, "id", None) == "_interruptible_zip_writer"]
        assert calls, name
        assert all(any(k.arg == "needed" for k in c.keywords) for c in calls), name


# ---------------------------------------------------------------------------
# Fin d'un lot lancé sur une liste de fichiers (Bibliothèque) : on_finished
# ---------------------------------------------------------------------------

def test_on_finished_gives_the_created_cbz_and_the_renamed_files(batch):
    """La Bibliothèque met sa base à jour d'après cette liste : CBZ créés et
    fichiers simplement renommés (ZIP nommé .cbt)."""
    renamed = make_zip(batch.folder / "Aaaa.cbt", [("p01.png", RED)])
    full = make_cbt(batch.folder / "Bbbb.cbt", [("p01.png", RED)])
    got = []
    batch.run_to_end("_run_cbt_conversion", [renamed, full], str(batch.folder),
                     [str(batch.folder)], batch.callbacks(), False,
                     lambda new, summary: got.append((new, summary)))
    new_files, summary = got[0]
    assert sorted(os.path.basename(p) for p in new_files) == ["Aaaa.cbz", "Bbbb.cbz"]
    assert summary[0] == "cbt"                  # résumé rendu à la chaîne, pas affiché
    assert summary[1]["converted_count"] == 1      # l'autre est seulement renommé
    assert batch.summaries == []


def test_on_finished_of_a_pdf_and_of_a_single_cbz(batch):
    pdf = make_pdf(batch, "Aaaa.pdf", pages=[jpg((255, 0, 0))])
    got = []
    batch.run_to_end("_run_pdf_conversion", [pdf], str(batch.folder), [str(batch.folder)],
                     batch.callbacks(), False, types.SimpleNamespace(renumber_mode=0),
                     lambda new, summary: got.append((new, summary)))
    assert [os.path.basename(p) for p in got[0][0]] == ["Aaaa.cbz"]
    assert got[0][1][0] == "pdf"
    assert batch.summaries == []


def test_pdf_kept_for_the_deletion_question(batch):
    """PDF seul de la Bibliothèque (kept) : CBZ écrit, PDF gardé, CBZ noté avec
    son nombre de fichiers, son état juste après l'écriture et l'état du PDF
    avant la lecture de ses pages."""
    pdf = make_pdf(batch, "Aaaa.pdf", pages=[jpg((255, 0, 0)), jpg((0, 0, 255))])
    kept, got = {}, []
    batch.run_to_end("_run_pdf_conversion", [pdf], str(batch.folder), None,
                     batch.callbacks(), False, types.SimpleNamespace(renumber_mode=0),
                     lambda new, summary: got.append(new), kept=kept)
    cbz = str(batch.folder / "Aaaa.cbz")
    assert got == [[cbz]] and os.path.isfile(pdf) and batch.trashed == []
    assert kept == {cbz: (2, utils.file_signature(cbz), utils.file_signature(pdf))}


def test_protected_pdf_is_not_kept_for_the_deletion_question(batch):
    pdf = make_pdf(batch, "Aaaa.pdf", pages=[jpg((255, 0, 0))], owner=True)
    kept, got = {}, []
    batch.run_to_end("_run_pdf_conversion", [pdf], str(batch.folder), None,
                     batch.callbacks(), False, types.SimpleNamespace(renumber_mode=0),
                     lambda new, summary: got.append(new), kept=kept)
    assert got == [[str(batch.folder / "Aaaa.cbz")]] and kept == {} and os.path.isfile(pdf)


def test_image_kept_for_the_deletion_question(batch):
    src = batch.folder / "Aaaa.png"
    src.write_bytes(RED)
    kept, got = {}, []
    batch.run_to_end("_run_img_conversion", [str(src)], str(batch.folder), None,
                     batch.callbacks(), False, lambda new, summary: got.append(new), kept=kept)
    cbz = str(batch.folder / "Aaaa.cbz")
    assert got == [[cbz]] and src.is_file() and batch.trashed == []
    assert kept == {cbz: (1, utils.file_signature(cbz), utils.file_signature(str(src)))}


def test_on_finished_of_images_gathered_in_one_cbz(batch):
    files = []
    for name, data in (("p01.png", RED), ("p02.png", GREEN)):
        (batch.folder / name).write_bytes(data)
        files.append(str(batch.folder / name))
    got = []
    batch.run_to_end("_run_imgs_to_single_cbz", files, str(batch.folder), batch.callbacks(),
                     False, lambda new, summary: got.append((new, summary)))
    assert len(got) == 1
    new_files, summary = got[0]
    assert len(new_files) == 1 and os.path.isfile(new_files[0]) and summary[0] == "img"


def test_on_finished_gets_nothing_when_the_batch_is_refused(batch):
    """Lot refusé (un autre lot traite déjà le fichier) : on_finished(None,
    BATCH_REFUSED), distinct de l'annulation par l'utilisateur (None, None) :
    les chaînes de lots continuent alors et le signalent à la fin."""
    src = make_cbt(batch.folder / "Aaaa.cbt", [("p01.png", RED)])
    got = []
    claims = BatchClaims.start([src])
    try:
        batch.ns["_run_cbt_conversion"](None, [src], str(batch.folder), [str(batch.folder)],
                                        batch.callbacks(), False,
                                        lambda new, summary: got.append((new, summary)))
    finally:
        claims.release_all()
    assert got == [(None, batch.ns["BATCH_REFUSED"])]


def test_chain_summary_shows_each_directory_once():
    """Résumé unique de la Bibliothèque : le dossier commun à plusieurs lots
    (CBR, PDF, images…) n'est montré qu'une fois."""
    chain = ast_loader.load_methods("batch_dialogs_qt.py", "_ChainSummaryDialog",
                                    {"_directories"}, os=os)
    summaries = [("cbr", {"directory": r"C:\Aaaa", "directories": None}),
                 ("pdf", {"directory": r"c:\aaaa\\", "directories": None}),
                 ("img", {"directory": r"C:\Bbbb", "directories": [r"C:\Bbbb", r"C:\Aaaa"]})]
    assert chain._directories(summaries) == [r"C:\Aaaa", r"C:\Bbbb"]


def test_chain_summary_log_links_are_rich_text():
    """Résumé unique (Bibliothèque, conversion complète) : le libellé du
    journal de chaque section reçoit le lien de _log_label_text, qui échappe
    ce qu'il insère ; lu en texte brut, le lien s'afficherait en balises et
    ne serait pas cliquable."""
    import ast
    from pathlib import Path
    source = (Path(__file__).resolve().parent.parent / "modules" / "qt"
              / "batch_dialogs_qt.py").read_text(encoding="utf-8")
    [cls] = [n for n in ast.parse(source).body if isinstance(n, ast.ClassDef)
             and n.name == "_ChainSummaryDialog"]
    init = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "__init__")
    # Appels dans l'ordre du code : (ligne, libellé, méthode, argument)
    calls = sorted((node.lineno, ast.unparse(node.func.value.value), node.func.value.attr,
                    "")
                   for node in ast.walk(init)
                   if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                   and node.func.attr == "connect"
                   and isinstance(node.func.value, ast.Attribute)
                   and node.func.value.attr == "linkActivated")
    calls += [(node.lineno, ast.unparse(node.func.value), "setTextFormat",
               ast.unparse(node.args[0]))
              for node in ast.walk(init)
              if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr == "setTextFormat"]
    calls.sort()
    links = [c for c in calls if c[2] == "linkActivated"]
    assert links, "aucun lien vers un journal trouvé dans _ChainSummaryDialog"
    for line, label, _method, _arg in links:
        last_format = [c for c in calls if c[2] == "setTextFormat" and c[1] == label
                       and c[0] < line][-1]
        assert last_format[3] == "Qt.RichText", (line, label, last_format)


# ---------------------------------------------------------------------------
# Lots de la conversion complète en CBZ (own_log=False) : pas de journal
# propre, leurs lignes et leur annulation rendues à la chaîne
# ---------------------------------------------------------------------------

def run_chained(batch, loop, *args):
    """Lot lancé comme une étape de la conversion complète : `args` sont ses
    arguments jusqu'à is_permanent (et state pour le lot PDF) ; rend les
    données de son résumé."""
    got = []
    batch.run_to_end(loop, *args, lambda new, summary: got.append(summary), own_log=False)
    [(_kind, data)] = got
    return data


def test_chained_lot_writes_no_log_and_gives_its_lines(batch):
    empty = make_cbt(batch.folder / "Aaaa.cbt", [])
    misnamed = make_zip(batch.folder / "Bbbb.cbt", [("p01.png", RED)])
    data = run_chained(batch, "_run_cbt_conversion", [empty, misnamed], str(batch.folder),
                       [str(batch.folder)], batch.callbacks(), False)
    assert os.listdir(batch.logs_dir) == [] and data["log_path"] is None
    assert data["handled"] == 2 and data["cancelled"] is False
    assert len(data["error_lines"]) == 1
    assert "messages.errors.batch_empty_archive" in data["error_lines"][0]
    assert data["renamed_lines"] == ["Bbbb.cbt → Bbbb.cbz"]


def test_lot_alone_writes_its_log_as_before(batch):
    empty = make_cbt(batch.folder / "Aaaa.cbt", [])
    summary = run_archive_loop(batch, "_run_cbt_conversion", [empty])
    assert "messages.errors.batch_empty_archive" in batch.log(summary)
    assert summary["error_lines"] and summary["cancelled"] is False


def test_chained_lot_tells_it_was_cancelled(batch):
    first = make_cbt(batch.folder / "Aaaa.cbt", [("p01.png", RED)])
    second = make_cbt(batch.folder / "Bbbb.cbt", [("p01.png", GREEN)])
    batch.trash_hook = lambda path: batch.progress[0].cancel_event.set()   # bouton Annuler
    data = run_chained(batch, "_run_cbt_conversion", [first, second], str(batch.folder),
                       [str(batch.folder)], batch.callbacks(), False)
    assert data["cancelled"] is True and data["handled"] == 1
    assert content(batch.folder) == ["Aaaa.cbz", "Bbbb.cbt"]


def test_chained_lot_tells_which_files_it_only_renamed(batch):
    """La recompression de la chaîne laisse de côté les CBZ écrits par les
    conversions (déjà au taux par défaut), mais pas les fichiers seulement
    renommés : le lot les distingue (renamed_paths)."""
    converted = make_cbt(batch.folder / "Aaaa.cbt", [("p01.png", RED)])
    misnamed = make_zip(batch.folder / "Bbbb.cbt", [("p01.png", RED)])
    got = []
    batch.run_to_end("_run_cbt_conversion", [converted, misnamed], str(batch.folder),
                     [str(batch.folder)], batch.callbacks(), False,
                     lambda new, summary: got.append((new, summary)), own_log=False)
    [(new_files, (_kind, data))] = got
    renamed = str(batch.folder / "Bbbb.cbz")
    assert data["renamed_paths"] == [renamed]
    assert sorted(new_files) == [str(batch.folder / "Aaaa.cbz"), renamed]


def test_chained_recompression_writes_no_log_and_gives_its_lines(batch):
    stored = make_zip(batch.folder / "Aaaa.cbz", [("p01.png", RED)],
                      compression=zipfile.ZIP_STORED)
    misnamed = make_zip(batch.folder / "Bbbb.cbr", [("p01.png", RED)])
    (batch.folder / "Cccc.cbz").write_bytes(b"pas une archive")
    got = []
    batch.run_to_end("_run_recompress", [stored, misnamed, str(batch.folder / "Cccc.cbz")],
                     str(batch.folder), [str(batch.folder)], batch.callbacks(), 0,
                     lambda new, summary: got.append((new, summary)), own_log=False)
    [(new_files, (kind, data))] = got
    assert kind == "recompress" and batch.summaries == []
    assert os.listdir(batch.logs_dir) == [] and data["log_path"] is None
    assert data["handled"] == 3 and data["cancelled"] is False
    # Bbbb.cbr, compressé, renommé puis réécrit sans compression
    assert data["already_optimal_count"] == 1 and data["recompressed_count"] == 1
    assert data["renamed_kinds"] == {"CBR→CBZ": 1}
    assert data["renamed_lines"] == ["Bbbb.cbr → Bbbb.cbz"]
    assert data["renamed_paths"] == new_files == [str(batch.folder / "Bbbb.cbz")]
    assert len(data["error_lines"]) == 1 and "Cccc.cbz" in data["error_lines"][0]


def test_refused_recompression_tells_the_chain(batch):
    src = make_zip(batch.folder / "Aaaa.cbz", [("p01.png", RED)])
    got = []
    claims = BatchClaims.start([src])
    try:
        batch.ns["_run_recompress"](None, [src], str(batch.folder), [str(batch.folder)],
                                    batch.callbacks(), 0,
                                    lambda new, summary: got.append((new, summary)),
                                    own_log=False)
    finally:
        claims.finish()
    assert got == [(None, batch.ns["BATCH_REFUSED"])]


@pytest.mark.parametrize("loop", ["_run_img_conversion", "_run_imgs_to_single_cbz"])
def test_chained_image_lots_write_no_log(batch, loop):
    good = batch.folder / "p01.png"
    good.write_bytes(RED)
    bad = batch.folder / "p02.png"
    bad.write_bytes(b"pas une image")
    files = [str(good), str(bad)]
    if loop == "_run_img_conversion":
        data = run_chained(batch, loop, files, str(batch.folder), [str(batch.folder)],
                           batch.callbacks(), False)
    else:
        data = run_chained(batch, loop, files, str(batch.folder), batch.callbacks(), False)
    assert os.listdir(batch.logs_dir) == [] and data["log_path"] is None
    assert len(data["error_lines"]) == 1 and "p02.png" in data["error_lines"][0]
    assert data["converted_count"] == 1


def test_chained_pdf_lot_writes_no_log(batch):
    good = make_pdf(batch, "Aaaa.pdf", pages=[jpg((255, 0, 0))])
    failing = make_pdf(batch, "Bbbb.pdf", pages=[jpg((1, 1, 1))], error=True)
    data = run_chained(batch, "_run_pdf_conversion", [good, failing], str(batch.folder),
                       [str(batch.folder)], batch.callbacks(), False,
                       types.SimpleNamespace(renumber_mode=0))
    assert os.listdir(batch.logs_dir) == [] and data["log_path"] is None
    assert data["converted_count"] == 1 and len(data["error_lines"]) == 1
