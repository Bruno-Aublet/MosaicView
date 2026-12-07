"""Copie des pages d'une archive CBR/CB7/CBT vers un CBZ lors des conversions en lot.

Une page illisible ne doit jamais passer inaperçue : l'archive source est
supprimée après conversion, uniquement si aucune page n'a échoué.

batch_dialogs_qt.py importe PySide6 au niveau module : ses fonctions, et les
lecteurs de membres d'archive_members.py, sont extraits par AST et exécutés
seuls, sans aucun import Qt.
"""
import gc
import io
import os
import subprocess
import sys
import threading
import zipfile
from pathlib import Path

import pytest
from PIL import Image

import ast_loader
from modules.qt.archive_names import MAX_ARCHIVE_MEMBERS, MAX_MEMBER_SIZE, MAX_NAMES_SIZE
from modules.qt.helper_processes import start_helper
from modules.qt.temp_files import exception_text

ROOT = Path(__file__).resolve().parent.parent
SEVEN_ZIP = ROOT / "7zip" / "7z.exe"


def _fake_translate(key, **kwargs):
    """Remplace localization._ : la clé suivie de ses paramètres, pour que les
    assertions retrouvent dans le message les valeurs qui y sont insérées."""
    return " ".join([key] + [str(v) for v in kwargs.values()])


_ns = ast_loader.load("batch_dialogs_qt.py",
                      {"_unique_flat_name", "_flat_names", "_normalized_page_bytes",
                       "_copy_pages_to_cbz", "_log_incomplete_cbz", "_failure_text"},
                      os=os, io=io, gc=gc, Image=Image, _=_fake_translate,
                      exception_text=exception_text)
_copy_pages_to_cbz = _ns["_copy_pages_to_cbz"]
_log_incomplete_cbz = _ns["_log_incomplete_cbz"]


def jpg_bytes(color):
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, format="JPEG")
    return buf.getvalue()


PAGES = {"p01.jpg": jpg_bytes((255, 0, 0)),
         "p02.jpg": jpg_bytes((0, 255, 0)),
         "p03.jpg": jpg_bytes((0, 0, 255))}


def copy(tmp_path, read_page, pages=tuple(PAGES)):
    out = tmp_path / "out.cbz"
    progress = []
    with zipfile.ZipFile(out, "w") as cbz:
        failures = _copy_pages_to_cbz(cbz, list(pages), read_page, lambda p: p,
                                      lambda cur, tot: progress.append((cur, tot)))
    with zipfile.ZipFile(out) as z:
        written = z.namelist()
    return failures, written, progress


def test_all_pages_copied(tmp_path):
    failures, written, progress = copy(tmp_path, PAGES.__getitem__)
    assert failures == []
    assert written == list(PAGES)
    assert progress == [(1, 3), (2, 3), (3, 3)]


def test_unreadable_page_is_reported_and_others_copied(tmp_path):
    def read_page(name):
        if name == "p02.jpg":
            raise RuntimeError("CRC error")
        return PAGES[name]

    failures, written, _progress = copy(tmp_path, read_page)
    assert failures == [("p02.jpg", "CRC error")]
    assert written == ["p01.jpg", "p03.jpg"]


def test_every_page_unreadable(tmp_path):
    def read_page(name):
        raise RuntimeError("Wrong password")

    failures, written, progress = copy(tmp_path, read_page)
    assert [name for name, _err in failures] == list(PAGES)
    assert written == []
    assert progress == []


def test_failed_write_is_reported(tmp_path):
    class FullDisk:
        def writestr(self, *args, **kwargs):
            raise OSError(28, "No space left on device")

    failures = _copy_pages_to_cbz(FullDisk(), list(PAGES), PAGES.__getitem__, lambda p: p)
    assert len(failures) == 3


def test_exception_without_message_is_named(tmp_path):
    def read_page(name):
        raise ValueError()

    failures, _written, _progress = copy(tmp_path, read_page, pages=("p01.jpg",))
    assert failures == [("p01.jpg", "ValueError")]


def test_application_exit_is_not_swallowed(tmp_path):
    class Interrupted(BaseException):
        pass

    def read_page(name):
        raise Interrupted()

    with pytest.raises(Interrupted):
        copy(tmp_path, read_page)


def test_incomplete_conversion_is_logged(tmp_path):
    errors = []
    _log_incomplete_cbz("comic.cb7", [("p02.jpg", "CRC error")], errors)
    assert len(errors) == 1
    assert "comic.cb7" in errors[0] and "p02.jpg" in errors[0] and "CRC error" in errors[0]


def test_logging_an_incomplete_conversion_deletes_no_file(tmp_path):
    """Le CBZ incomplet n'a jamais pris son nom (_IncompleteCbz, levée dans
    _interruptible_zip_writer) : un fichier de ce nom appartient à quelqu'un
    d'autre, par exemple au CBZ complet d'un autre lot sur le même dossier."""
    other = tmp_path / "comic.cbz"
    other.write_bytes(b"PK")
    _log_incomplete_cbz("comic.cb7", [("p.jpg", "x")], [])
    assert other.read_bytes() == b"PK"


@pytest.mark.skipif(sys.platform != "win32" or not SEVEN_ZIP.exists(),
                    reason="7z.exe embarqué requis (Windows)")
def test_password_protected_cb7_reports_every_page(tmp_path):
    """CB7 chiffré sans chiffrement des noms : la liste des pages est lisible,
    mais aucune page ne s'extrait. Avant correction, un CBZ vide était écrit et
    le CB7 d'origine supprimé."""
    class _NoConsoleSubprocess:
        """subprocess dont run() n'hérite pas de la console : sans cela, 7z
        attendrait la saisie du mot de passe si pytest tourne avec -s."""
        def __getattr__(self, name):
            return getattr(subprocess, name)

        @staticmethod
        def run(*args, **kwargs):
            kwargs.setdefault("stdin", subprocess.DEVNULL)
            return subprocess.run(*args, **kwargs)

    ns = ast_loader.load("archive_members.py",
                         {"_to_short_path", "_is_7z_file_block", "_is_7z_dir_block",
                          "_list_7z_members",
                          "_read_7z_file", "_run_and_read", "_check_member_size",
                          "AlteredMemberError", "_drain", "_check_member_count",
                          "_check_names_size", "_LIST_7Z_MAX_BYTES", "_LIST_7Z_MAX_LINE"},
                         os=os, sys=sys, subprocess=_NoConsoleSubprocess(), threading=threading,
                         _get_7z_exe=lambda: str(SEVEN_ZIP), MAX_MEMBER_SIZE=MAX_MEMBER_SIZE,
                         MAX_ARCHIVE_MEMBERS=MAX_ARCHIVE_MEMBERS, MAX_NAMES_SIZE=MAX_NAMES_SIZE,
                         start_helper=start_helper)
    src = tmp_path / "src"
    src.mkdir()
    for name, data in PAGES.items():
        (src / name).write_bytes(data)
    cb7 = tmp_path / "locked.cb7"
    subprocess.run([str(SEVEN_ZIP), "a", "-psecret", str(cb7), *PAGES],
                   cwd=src, check=True, capture_output=True, stdin=subprocess.DEVNULL)

    names = ns["_list_7z_members"](str(cb7))[0]
    assert sorted(names) == sorted(PAGES)

    failures, written, _progress = copy(
        tmp_path, lambda f: ns["_read_7z_file"](str(cb7), f), pages=sorted(names))
    assert len(failures) == len(PAGES)
    assert written == []
