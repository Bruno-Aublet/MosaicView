"""Lot « Réduire le poids des pages des BD » (modules/qt/page_weight.py, et
converted_cbz.write_cbz(trash_replaced=True) qui remplace l'original).

Vérifié, sur de vrais CBZ :
- une page sous le poids maximum n'est jamais modifiée, quel que soit son format ;
- trop lourde, elle garde son format en WebP et AVIF, et passe en JPEG sinon ;
- une double page a droit à deux fois le poids maximum ;
- image animée, TIFF de plusieurs pages, page illisible : gardés tels quels et
  signalés ;
- une BD où rien ne change n'est pas réécrite ;
- une BD d'un autre format devient un CBZ sous un nom libre, seulement si elle
  s'en trouve allégée ; livres et PDF protégés gardés ;
- ordre des pages, noms uniques, autres fichiers, commentaire et ComicInfo.xml ;
- la boucle du lot (batch_page_weight_qt) : comptes, journal, annulation, disque
  plein ;
- l'original ne quitte sa place (Corbeille ou suppression) qu'une fois le
  nouveau CBZ relu, et reste intact au moindre échec.
"""
import contextlib
import errno
import gc
import io
import os
import random
import re
import sys
import tarfile
import tempfile
import threading
import time
import types
import zipfile
from collections import Counter

import pytest
from PIL import Image, ImageFilter

from modules.qt import converted_cbz, page_weight, utils
from modules.qt.archive_members import _list_7z_members, open_archive
from modules.qt.archive_names import IMAGE_EXTS, natural_key
from modules.qt.archive_type_detector import detect_archive_type
from modules.qt.batch_claims import BatchClaims, free_name_candidates
from modules.qt.comic_info import comic_info_with_page_weights
from modules.qt.converted_cbz import SourceChangedError, write_cbz
from modules.qt.page_weight import CompressedCbz, Original, compress_cbz_pages
from modules.qt.system_files import OnlySystemFilesError, system_files_of
from modules.qt.target_size import ABOVE
from modules.qt.temp_files import exception_text, log_text, unique_log_path

import ast_loader

find_reference = ast_loader.load(
    "resize_dialog_qt.py", {"cluster_and_find_reference"}, Counter=Counter)["cluster_and_find_reference"]

LIMIT = 20 * 1024


def noisy(size=(300, 450), seed=1):
    pixels = random.Random(seed).randbytes(size[0] * size[1])
    noise = Image.frombytes("L", size, pixels).filter(ImageFilter.GaussianBlur(1))
    return Image.merge("RGB", (noise, noise, noise))


def encoded(img, fmt, **options):
    buf = io.BytesIO()
    img.save(buf, fmt, **options)
    return buf.getvalue()


HEAVY_JPG = encoded(noisy(), "JPEG", quality=95)
HEAVY_PNG = encoded(noisy(), "PNG")
HEAVY_WEBP = encoded(noisy(), "WEBP", quality=95)
LIGHT_PNG = encoded(Image.new("RGB", (300, 450), "white"), "PNG")
LIGHT_JPG = encoded(Image.new("RGB", (300, 450), "white"), "JPEG")


@pytest.fixture
def trash(monkeypatch):
    trashed = []

    def send(path):
        with open(path, "rb") as f:
            trashed.append((os.path.basename(path), f.read()))
        os.remove(path)
    monkeypatch.setattr(utils, "send_to_trash", send)
    return trashed


def make(tmp_path, members, comment=b""):
    path = tmp_path / "Aaaa.cbz"
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members:
            zf.writestr(name, data)
        zf.comment = comment
    return str(path)


def read(path):
    with zipfile.ZipFile(path) as zf:
        return {i.filename: zf.read(i) for i in zf.infolist()}


def run(path, limit=LIMIT, **options):
    return compress_cbz_pages(path, limit, find_reference, write_cbz, **options)


def real_format(data):
    return Image.open(io.BytesIO(data)).format


def test_only_heavy_pages_change_and_go_to_their_format(tmp_path, trash):
    path = make(tmp_path, [("01.jpg", HEAVY_JPG), ("02.png", HEAVY_PNG), ("03.webp", HEAVY_WEBP),
                           ("04.png", LIGHT_PNG), ("05.jpg", LIGHT_JPG), ("notes.txt", b"texte")],
                comment=b"commentaire")
    original = open(path, "rb").read()
    result = run(path)
    pages = read(path)
    assert set(pages) == {"01.jpg", "02.jpg", "03.webp", "04.png", "05.jpg", "notes.txt"}
    assert [real_format(pages[n]) for n in ("01.jpg", "02.jpg", "03.webp")] == ["JPEG", "JPEG", "WEBP"]
    assert all(0 < len(pages[n]) <= LIMIT for n in ("01.jpg", "02.jpg", "03.webp"))
    assert pages["04.png"] == LIGHT_PNG and pages["05.jpg"] == LIGHT_JPG
    assert pages["notes.txt"] == b"texte"
    assert result.compressed == 3 and not result.above and not result.failures
    assert result.after == os.path.getsize(path) < result.before == len(original)
    assert zipfile.ZipFile(path).comment == b"commentaire"
    assert trash == [("Aaaa.cbz", original)]


def test_avif_keeps_its_format(tmp_path, trash):
    path = make(tmp_path, [("01.avif", encoded(noisy(), "AVIF", quality=95))])
    assert run(path, 10 * 1024).compressed == 1
    assert real_format(read(path)["01.avif"]) == "AVIF"


def test_double_page_has_twice_the_weight(tmp_path, trash):
    double = encoded(noisy((600, 450)), "JPEG", quality=95)
    path = make(tmp_path, [(f"0{n}.jpg", HEAVY_JPG) for n in range(1, 5)] + [("05.jpg", double)])
    run(path)
    pages = read(path)
    assert len(pages["01.jpg"]) <= LIMIT < len(pages["05.jpg"]) <= 2 * LIMIT


def test_nothing_to_do_leaves_the_file_alone(tmp_path, trash, monkeypatch):
    path = make(tmp_path, [("01.png", LIGHT_PNG), ("02.jpg", LIGHT_JPG)])
    before = utils.file_signature(path)
    monkeypatch.setattr(page_weight, "_read", None)     # l'index suffit : aucune page lue
    result = run(path)
    assert utils.file_signature(path) == before and result.compressed == 0 and trash == []


def test_animated_multipage_and_unreadable_images_are_kept_and_reported(tmp_path, trash):
    frames = [noisy(seed=n) for n in (1, 2)]
    gif = encoded(frames[0], "GIF", save_all=True, append_images=frames[1:])
    tiff = encoded(frames[0], "TIFF", save_all=True, append_images=frames[1:])
    broken = HEAVY_JPG[:len(HEAVY_JPG) // 2] + b"\0" * 10
    members = [("01.jpg", HEAVY_JPG), ("02.gif", gif), ("03.tif", tiff), ("04.jpg", broken),
               ("05.jpg", b"\0" * (LIMIT + 1))]
    path = make(tmp_path, members)
    result = run(path)
    pages = read(path)
    for name, data in members[1:]:
        assert pages[name] == data
    assert result.above == ["02.gif", "03.tif"] and result.compressed == 1
    assert [f["name"] for f in result.failures] == ["04.jpg", "05.jpg"]


def test_page_too_heavy_at_the_lowest_quality_takes_its_lightest_version(tmp_path, trash):
    path = make(tmp_path, [("01.jpg", HEAVY_JPG)])
    result = run(path, 100)
    assert result.above == ["01.jpg"] and result.compressed == 1
    assert 100 < len(read(path)["01.jpg"]) < len(HEAVY_JPG)


def test_page_that_compression_does_not_lighten_leaves_the_file_alone(tmp_path, trash, monkeypatch):
    path = make(tmp_path, [("01.jpg", HEAVY_JPG)])
    before = utils.file_signature(path)
    monkeypatch.setattr(page_weight, "convert_page_to_target",
                        lambda entry, fmt, limit, quality, stop: (None, None, ABOVE, quality))
    result = run(path, 100)
    assert result.compressed == 0 and result.above == ["01.jpg"]
    assert utils.file_signature(path) == before and trash == [] and leftovers(tmp_path) == []


def test_stop_during_the_examination_changes_nothing(tmp_path, trash):
    path = make(tmp_path, [("01.jpg", HEAVY_JPG)])
    before = utils.file_signature(path)
    assert run(path, should_stop=lambda: True).compressed == 0
    assert utils.file_signature(path) == before and trash == []


def test_two_pages_with_the_same_name_are_both_kept(tmp_path, trash):
    with pytest.warns(UserWarning):
        path = make(tmp_path, [("01.png", HEAVY_PNG), ("01.png", LIGHT_PNG)])
    run(path)
    pages = read(path)
    assert set(pages) == {"01.jpg", "01_2.png"} and pages["01_2.png"] == LIGHT_PNG


def test_new_name_already_taken_keeps_both_pages_in_their_order(tmp_path, trash):
    path = make(tmp_path, [("Ch1/01.jpg", LIGHT_JPG), ("Ch1/01.png", HEAVY_PNG), ("Ch1/02.jpg", LIGHT_JPG)])
    run(path)
    assert sorted(read(path), key=natural_key) == ["Ch1/01.jpg", "Ch1/01_2.jpg", "Ch1/02.jpg"]


TIFF = encoded(noisy(seed=5), "TIFF")
GIF = encoded(noisy(seed=6), "GIF")
LIGHT_WEBP = encoded(Image.new("RGB", (300, 450), "red"), "WEBP")


@pytest.mark.parametrize("backwards", (False, True))
@pytest.mark.parametrize("members, expected", (
    ([("01.png", LIGHT_PNG), ("01.tif", TIFF)], ["01.png", "01_2.jpg"]),
    ([("01.png", LIGHT_PNG), ("01.tif", TIFF), ("01.webp", LIGHT_WEBP), ("02.png", LIGHT_PNG)],
     ["01.png", "01_2.jpg", "01_3.webp", "02.png"]),
    ([("01.gif", GIF), ("01.jpg", LIGHT_JPG)], ["01.jpg", "01_2.jpg"]),
    ([("01.jpg", LIGHT_JPG), ("01.png", HEAVY_PNG), ("01.webp", LIGHT_WEBP)],
     ["01.jpg", "01_2.jpg", "01_3.webp"]),
    # Des pages portent déjà les noms numérotés
    ([("01.png", LIGHT_PNG), ("01.tif", TIFF), ("01_2.jpg", LIGHT_JPG)],
     ["01.png", "01_1_2.jpg", "01_2.jpg"]),
    # « 1 » et « 01 » ont le même rang
    ([("1.png", LIGHT_PNG), ("01.tif", TIFF)], ["1.png", "01_2.jpg"]),
    # Ordre jamais menacé : aucun autre nom changé
    ([("01.bmp", encoded(noisy(seed=7), "BMP")), ("01.png", LIGHT_PNG)], ["01.jpg", "01.png"]),
))
def test_pages_with_the_same_name_keep_their_order(tmp_path, trash, members, expected, backwards):
    path = make(tmp_path, members[::-1] if backwards else members)
    run(path)
    pages = read(path)
    assert sorted(pages, key=natural_key) == expected
    for (name, data), new_name in zip(members, expected):
        if len(data) <= LIMIT:
            assert pages[new_name] == data, name


def test_comic_info_follows_the_new_weights(tmp_path, trash):
    xml = (b'<?xml version="1.0"?>\r\n<ComicInfo>\r\n  <Title>Aaaa</Title>\r\n  <Pages>\r\n'
           b'    <Page Image="0" ImageSize="1" Type="FrontCover" />\r\n'
           b'    <Page Image="1" ImageSize="2" />\r\n    <Page Image="2" />\r\n  </Pages>\r\n</ComicInfo>')
    path = make(tmp_path, [("ComicInfo.xml", xml), ("10.jpg", HEAVY_JPG), ("2.jpg", LIGHT_JPG),
                           ("30.jpg", HEAVY_JPG)])
    run(path)
    pages = read(path)
    text = pages["ComicInfo.xml"].decode()
    # Ordre des pages : 2, 10, 30
    assert re.findall(r'ImageSize="(\d+)"', text) == ["1", str(len(pages["10.jpg"]))]
    assert 'Type="FrontCover"' in text and "<Title>Aaaa</Title>" in text


def test_comic_info_unchanged_when_there_is_nothing_to_update():
    assert comic_info_with_page_weights(b"<ComicInfo", {0: 5}) == b"<ComicInfo"
    plain = b"<ComicInfo><Pages><Page Image='0'/></Pages></ComicInfo>"
    assert comic_info_with_page_weights(plain, {0: 5}) == plain


def test_permanent_replaces_without_the_trash(tmp_path, trash):
    path = make(tmp_path, [("01.jpg", HEAVY_JPG)])
    assert run(path, permanent=True).compressed == 1
    assert trash == [] and len(read(path)["01.jpg"]) <= LIMIT


def leftovers(tmp_path):
    return [p.name for p in tmp_path.iterdir() if p.name != "Aaaa.cbz"]


@pytest.mark.parametrize("permanent", [False, True])
def test_original_kept_when_the_new_file_does_not_reread(tmp_path, trash, monkeypatch, permanent):
    path = make(tmp_path, [("01.jpg", HEAVY_JPG)])
    original = open(path, "rb").read()

    def refuse(*_args, **_kwargs):
        raise utils.WrittenFileCheckError(path, "abîmé")
    monkeypatch.setattr(utils, "verify_written_cbz", refuse)
    with pytest.raises(utils.WrittenFileCheckError):
        run(path, permanent=permanent)
    assert open(path, "rb").read() == original and trash == [] and leftovers(tmp_path) == []


def test_original_kept_when_the_trash_refuses(tmp_path, monkeypatch):
    path = make(tmp_path, [("01.jpg", HEAVY_JPG)])
    original = open(path, "rb").read()

    def refuse(_path):
        raise OSError("Corbeille refusée")
    monkeypatch.setattr(utils, "send_to_trash", refuse)
    with pytest.raises(OSError):
        run(path)
    assert open(path, "rb").read() == original and leftovers(tmp_path) == []


def test_original_changed_meanwhile_is_not_replaced(tmp_path, trash):
    path = make(tmp_path, [("01.jpg", HEAVY_JPG)])

    def rewrite(_n, _total):
        os.utime(path, ns=(1, 1))
    with pytest.raises(SourceChangedError):
        run(path, on_page=rewrite)
    assert trash == [] and read(path)["01.jpg"] == HEAVY_JPG and leftovers(tmp_path) == []


def test_new_file_kept_when_it_cannot_take_the_name_after_the_trash(tmp_path, trash, monkeypatch):
    path = make(tmp_path, [("01.jpg", HEAVY_JPG)])
    monkeypatch.setattr(utils, "_kept_temp_files", set())

    def refuse(*_args):
        raise PermissionError("nom refusé")
    monkeypatch.setattr(converted_cbz.os, "rename", refuse)
    monkeypatch.setattr("time.sleep", lambda _s: None)
    with pytest.raises(utils.ReplacementPendingError) as error:
        run(path)
    assert len(trash) == 1 and len(read(error.value.src)["01.jpg"]) <= LIMIT


def test_damaged_archive_is_left_alone(tmp_path, trash):
    path = make(tmp_path, [("01.jpg", HEAVY_JPG), ("02.jpg", HEAVY_JPG)])
    data = bytearray(open(path, "rb").read())
    data[200] ^= 0xFF                                       # somme de contrôle de 01.jpg
    open(path, "wb").write(data)
    with pytest.raises(zipfile.BadZipFile):
        run(path)
    assert open(path, "rb").read() == bytes(data) and trash == []


# ---------------------------------------------------------------------------
# Boucle du lot (batch_page_weight_qt._run_compress_pages), sans Qt
# ---------------------------------------------------------------------------

class _Signal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for slot in list(self.slots):
            slot(*args)


class _Signals:
    def __init__(self):
        for name in ("update_filename", "update_progress", "update_page_bar", "update_thumb",
                     "conversion_done"):
            setattr(self, name, _Signal())


class _Progress:
    def __init__(self, *_args, **_kwargs):
        self.cancel_event = threading.Event()
        self.closed = False
        self.names = []

    def set_filename(self, name):
        self.names.append(name() if callable(name) else name)

    def show_nonmodal(self): pass
    def set_progress(self, text): text()
    def set_page_progress(self, _value, text): text and text()
    def set_thumbnail(self, *_args): pass
    def mark_done(self): pass

    def close(self):
        self.closed = True


def _tr(key, **kwargs):
    return key + (" " + " ".join(f"{k}={v}" for k, v in kwargs.items()) if kwargs else "")


@pytest.fixture
def lot(tmp_path, trash, monkeypatch):
    """run(limit, permanent) : lot exécuté sur les CBZ de tmp_path ; rend
    (données du résumé, texte du journal)."""
    resize = types.ModuleType("modules.qt.resize_dialog_qt")
    resize.cluster_and_find_reference = find_reference
    monkeypatch.setitem(sys.modules, "modules.qt.resize_dialog_qt", resize)
    logs = tmp_path / "logs"
    logs.mkdir()
    prog, summaries = _Progress(), []

    class Summary:
        def __init__(self, _parent, data):
            summaries.append(data)

        def show_nonmodal(self): pass

    batch = ast_loader.load(
        "batch_dialogs_qt.py",
        {"_failure_text", "_is_disk_full", "_stop_for_disk_full", "_disk_full_lines",
         "_batch_shutdown", "_batch_threads", "_batch_thread_parents", "_batch_local",
         "_BatchInterrupted", "_BatchCancelled", "_raise_if_batch_stopped",
         "_interruptible_zip_writer", "_start_batch_thread", "_claim_file", "log_line", "log_title",
         "_copy_pages_to_cbz", "_flat_names", "_unique_flat_name", "_normalized_page_bytes",
         "_PDF_FILES_PER_ENGINE", "_name_and_size", "_write_system_files",
         "_system_files_details", "_SYSTEM_FILES_LISTED"},
        log_text=log_text, format_file_size=lambda n: f"{n} o", os=os, io=io, gc=gc, Image=Image, IMAGE_EXTS=IMAGE_EXTS, threading=threading,
        contextlib=contextlib, exception_text=exception_text, _=_tr, _wt=_tr)
    ns = ast_loader.load(
        "batch_page_weight_qt.py",
        {"_run_compress_pages", "_write_log", "_comics_of", "_ComicNotRead", "_incomplete",
         "_PdfEngine", "_all_light", "_copy_archive", "_compress_comic", "_COMIC_EXTS", "_BOOK_EXTS",
         "_KEPT_BOOK", "_KEPT_NOT_LIGHTER", "_KEPT_PROTECTED"},
        os=os, io=io, gc=gc, time=time, tempfile=tempfile, Image=Image, _=_tr,
        log_if_unexpected=lambda e: None, natural_key=natural_key, open_archive=open_archive, Original=Original,
        CompressedCbz=CompressedCbz, _list_7z_members=_list_7z_members,
        free_name_candidates=free_name_candidates, file_signature=utils.file_signature,
        estimate_archive_copy_size=utils.estimate_archive_copy_size,
        walk_without_links=utils.walk_without_links,
        _pil_to_qimage=lambda *a: None, _emit_djvu_thumbnail=lambda *a: None, detect_archive_type=detect_archive_type,
        compress_cbz_pages=compress_cbz_pages, format_file_size=lambda n: f"{n} o",
        zip_compression_kwargs=utils.zip_compression_kwargs, log_text=log_text,
        unique_log_path=unique_log_path, exception_text=exception_text,
        conversion_failure_text=lambda f, fmt: f"{f['name']} {f['kind']} {fmt}",
        get_config_manager=lambda: types.SimpleNamespace(get_zip_compression_level=lambda: 0),
        QApplication=types.SimpleNamespace(processEvents=lambda: None),
        _start_batch_claims=lambda _parent, files: BatchClaims.start(files),
        _ProgressDialog=lambda *a, **k: prog, _ThreadSignals=_Signals,
        _register_batch=lambda *a: None, _unregister_batch=lambda *a: None,
        _emit_first_page_thumbnail=lambda *a: None,
        _update_open_comics_compression=lambda *a: None, _PageWeightSummaryDialog=Summary,
        **{n: batch[n] for n in ("_failure_text", "_is_disk_full", "_stop_for_disk_full",
                                 "_batch_shutdown", "_raise_if_batch_stopped", "_claim_file",
                                 "_interruptible_zip_writer", "_start_batch_thread",
                                 "log_line", "log_title", "_copy_pages_to_cbz",
                                 "_PDF_FILES_PER_ENGINE", "_name_and_size",
                                 "_write_system_files")},
        OnlySystemFilesError=OnlySystemFilesError, system_files_of=system_files_of)

    def run_lot(limit=LIMIT, permanent=False):
        files, books = ns["_comics_of"]([str(tmp_path)])
        ns["_run_compress_pages"](None, files, [str(tmp_path)],
                                  {"get_mosaicview_temp_dir": lambda: str(logs),
                                   "state": types.SimpleNamespace(renumber_mode=0)},
                                  limit, permanent, books)
        for thread in list(batch["_batch_threads"]):
            thread.join(60)
            assert not thread.is_alive()
        assert prog.closed
        assert not [p for p in logs.iterdir() if p.is_dir()]    # copies de travail supprimées
        [data] = summaries
        log = open(data["log_path"], encoding="utf-8").read() if data["log_path"] else ""
        return data, log
    return types.SimpleNamespace(run=run_lot, prog=prog, ns=ns)


def zip_file(path, members):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members:
            zf.writestr(name, data)


def test_lot_counts_each_file_and_lists_what_remains(tmp_path, lot, trash):
    broken = HEAVY_JPG[:len(HEAVY_JPG) // 2] + b"\0" * 10
    zip_file(tmp_path / "a.cbz", [("01.jpg", HEAVY_JPG), ("02.jpg", HEAVY_JPG), ("03.jpg", broken)])
    zip_file(tmp_path / "b.cbz", [("01.jpg", LIGHT_JPG)])
    (tmp_path / "c.cbz").write_bytes(b"Aaaa" * 100)
    (tmp_path / "d.cbz").write_bytes(b"Rar!\x1a\x07\x00" + b"\0" * 100)
    data, log = lot.run()
    assert (data["total"], data["compressed_count"], data["pages_count"], data["unchanged_count"],
            data["errors_count"], data["light_count"]) == (4, 1, 2, 1, 3, 1)
    assert 0 < data["after"] < data["before"]
    assert [name for name, _bytes in trash] == ["a.cbz"]
    assert "a.cbz: 03.jpg unreadable JPEG" in log and "c.cbz: " in log and "d.cbz: " in log


def test_lot_without_error_nor_heavy_page_writes_no_log(tmp_path, lot, trash):
    zip_file(tmp_path / "a.cbz", [("01.jpg", HEAVY_JPG)])
    data, _log = lot.run(permanent=True)
    assert data["compressed_count"] == 1 and data["log_path"] is None and trash == []


def test_lot_lists_the_pages_still_above_the_maximum(tmp_path, lot):
    zip_file(tmp_path / "a.cbz", [("01.jpg", HEAVY_JPG)])
    data, log = lot.run(limit=100)
    assert data["above_count"] == 1 and not data["has_errors"]
    assert "a.cbz: 01.jpg" in log and "above_pages" in log


def test_lot_cancelled_keeps_the_current_file_and_still_shows_its_summary(tmp_path, lot, trash):
    for name in ("a.cbz", "b.cbz"):
        zip_file(tmp_path / name, [("01.jpg", HEAVY_JPG)])
    before = (tmp_path / "b.cbz").read_bytes()

    def cancel_at_b(name):
        if name() == f"b.cbz ({len(before)} o)":    # nom suivi du poids de la BD
            lot.prog.cancel_event.set()
    lot.prog.set_filename = cancel_at_b
    data, _log = lot.run()
    assert data["compressed_count"] == 1 and data["total"] == 1
    assert (tmp_path / "b.cbz").read_bytes() == before


def test_lot_stops_when_the_disk_is_full(tmp_path, lot, trash, monkeypatch):
    for name in ("a.cbz", "b.cbz"):
        zip_file(tmp_path / name, [("01.jpg", HEAVY_JPG)])

    def full(*_args, **_kwargs):
        raise OSError(errno.ENOSPC, "plein")
    monkeypatch.setitem(lot.ns, "compress_cbz_pages", full)
    data, _log = lot.run()
    assert data["disk_full"]["count"] == 2 and data["compressed_count"] == 0 and trash == []


# ---------------------------------------------------------------------------
# BD des autres formats
# ---------------------------------------------------------------------------

def tar_file(path, members):
    with tarfile.open(path, "w") as tf:
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))


@pytest.mark.parametrize("permanent", [False, True])
def test_other_archive_becomes_a_cbz_and_its_original_leaves(tmp_path, lot, trash, permanent):
    tar_file(tmp_path / "a.cbt", [("1/01.jpg", HEAVY_JPG), ("2/01.png", LIGHT_PNG),
                                  ("ComicInfo.xml", b"<ComicInfo/>")])
    original = (tmp_path / "a.cbt").read_bytes()
    data, _log = lot.run(permanent=permanent)
    pages = read(tmp_path / "a.cbz")
    assert not (tmp_path / "a.cbt").exists() and data["compressed_count"] == 1
    assert trash == ([] if permanent else [("a.cbt", original)])
    assert data["before"] == len(original) and data["after"] == (tmp_path / "a.cbz").stat().st_size
    assert len(pages) == 3 and LIGHT_PNG in pages.values() and pages["ComicInfo.xml"] == b"<ComicInfo/>"
    assert all(len(p) <= LIMIT for p in pages.values())


def test_other_archive_without_heavy_page_keeps_its_format(tmp_path, lot, trash, monkeypatch):
    tar_file(tmp_path / "a.cbt", [("01.jpg", LIGHT_JPG)])
    monkeypatch.setitem(lot.ns, "_copy_pages_to_cbz", None)     # l'index suffit : aucune page lue
    data, _log = lot.run()
    assert data["unchanged_count"] == 1 and data["log_path"] is None and trash == []
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.cbt", "logs"]


def test_system_files_go_even_without_a_heavy_page(tmp_path, lot, trash):
    members = [("1.jpg", LIGHT_JPG), ("notes.txt", b"Aaaa"), ("Thumbs.db", b"x")]
    zip_file(tmp_path / "a.cbz", members)
    tar_file(tmp_path / "b.cbt", members)
    zip_file(tmp_path / "c.cbz", members[:2])
    zip_file(tmp_path / "d.cbz", members[2:])
    untouched = [(tmp_path / n).read_bytes() for n in ("c.cbz", "d.cbz")]
    data, log = lot.run()
    for name in ("a.cbz", "b.cbz"):
        with zipfile.ZipFile(tmp_path / name) as zf:
            assert sorted((i.filename, zf.read(i)) for i in zf.infolist()) == members[:2]
    assert [(tmp_path / n).read_bytes() for n in ("c.cbz", "d.cbz")] == untouched
    assert not (tmp_path / "b.cbt").exists()
    assert sorted(data["system_files"]) == [("a.cbz", ("Thumbs.db",)), ("b.cbt", ("Thumbs.db",))]
    assert "a.cbz: Thumbs.db" in log and data["errors_count"] == 1


def test_light_is_decided_on_the_listed_weights(lot, monkeypatch):
    def member(size):
        return types.SimpleNamespace(name="01.jpg", size=size)
    light = lot.ns["_all_light"]
    assert light("a.cbr", "CBR", [member(5), member(10)], 10)
    assert not light("a.cbr", "CBR", [member(5), member(11)], 10)
    assert not light("a.djvu", "DJVU", [member(None)], 10)
    # CB7 : poids lus à part, le lecteur commun ne les donne pas
    for listed, expected in (({"01.jpg": 10}, True), ({"01.jpg": 11}, False), ({}, False)):
        monkeypatch.setitem(lot.ns, "_list_7z_members",
                            lambda _path, sizes, found=listed: sizes.update(found))
        assert light("a.cb7", "CB7", [member(None)], 10) == expected


def test_light_page_is_copied_byte_for_byte(tmp_path, lot, trash):
    cmyk = encoded(Image.new("CMYK", (300, 450)), "JPEG")
    tar_file(tmp_path / "a.cbt", [("01.jpg", HEAVY_JPG), ("02.jpg", cmyk)])
    lot.run()
    assert read(tmp_path / "a.cbz")["02.jpg"] == cmyk


def test_existing_cbz_of_the_same_name_is_never_overwritten(tmp_path, lot, trash):
    zip_file(tmp_path / "a.cbz", [("01.jpg", LIGHT_JPG)])
    before = (tmp_path / "a.cbz").read_bytes()
    tar_file(tmp_path / "a.cbt", [("01.jpg", HEAVY_JPG)])
    lot.run()
    assert (tmp_path / "a.cbz").read_bytes() == before and (tmp_path / "a (1).cbz").exists()


def test_misnamed_archives_are_processed_by_their_real_format(tmp_path, lot, trash):
    tar_file(tmp_path / "a.cbz", [("01.jpg", HEAVY_JPG)])
    zip_file(tmp_path / "b.cbr", [("01.jpg", HEAVY_JPG)])
    data, _log = lot.run()
    assert data["compressed_count"] == 2 and sorted(name for name, _b in trash) == ["a.cbz", "b.cbr"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.cbz", "b.cbz", "logs"]
    assert all(len(read(tmp_path / n)["01.jpg"]) <= LIMIT for n in ("a.cbz", "b.cbz"))


def test_books_are_left_alone_and_named_in_the_log(tmp_path, lot, trash):
    epub = [("mimetype", b"application/epub+zip"), ("01.jpg", HEAVY_JPG)]
    zip_file(tmp_path / "a.epub", epub)
    zip_file(tmp_path / "b.cbz", epub)
    (tmp_path / "c.zip").write_bytes(b"x")
    data, log = lot.run()
    assert data["compressed_count"] == 0 and data["unchanged_count"] == 1 and trash == []
    assert "a.epub: dialogs.batch_page_weight.kept_book" in log
    assert "b.cbz: dialogs.batch_page_weight.kept_book" in log and "c.zip" not in log


def test_result_that_is_not_lighter_leaves_the_original(tmp_path, trash):
    path = make(tmp_path, [("01.jpg", HEAVY_JPG)])
    source = tmp_path / "a.pdf"
    source.write_bytes(b"x")
    result = run(path, original=Original(str(source), utils.file_signature(source), 1),
                 destination=str(tmp_path / "a.cbz"))
    assert result.not_lighter and result.compressed == 0 and trash == []
    assert source.exists() and not (tmp_path / "a.cbz").exists()


def test_original_that_cannot_be_deleted_is_reported(tmp_path, lot, monkeypatch):
    tar_file(tmp_path / "a.cbt", [("01.jpg", HEAVY_JPG)])

    def refuse(_path):
        raise OSError("Corbeille refusée")
    monkeypatch.setattr(utils, "send_to_trash", refuse)
    data, log = lot.run()
    assert data["compressed_count"] == 1 and "batch_source_delete_failed" in log
    assert (tmp_path / "a.cbt").exists() and (tmp_path / "a.cbz").exists()


def test_unreadable_member_leaves_the_comic_alone(tmp_path, lot, trash, monkeypatch):
    tar_file(tmp_path / "a.cbt", [("01.jpg", HEAVY_JPG), ("02.jpg", HEAVY_JPG)])

    class Damaged:
        def __init__(self, archive): self._archive = archive
        def __getattr__(self, name): return getattr(self._archive, name)

        def read(self, member):
            if member.name == "02.jpg":
                raise ValueError("abîmé")
            return self._archive.read(member)

    @contextlib.contextmanager
    def damaged(*args):
        with open_archive(*args) as archive:
            yield Damaged(archive)
    monkeypatch.setitem(lot.ns, "open_archive", damaged)
    data, log = lot.run()
    assert data["compressed_count"] == 0 and "02.jpg: " in log and trash == []
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.cbt", "logs"]


@pytest.fixture
def pdf(monkeypatch):
    """Process PDF simulé : `answers` donne, par nom de fichier, les messages
    qui suivent l'ouverture puis la conversion."""
    fake = types.ModuleType("modules.qt.pdf_loading_qt")
    fake.answers, fake.started, fake.killed = {}, [], []

    class Queue:
        def __init__(self): self.pending, self.path = [], None

        def put(self, message):
            if message[0] == "batch_open":
                self.path = os.path.basename(message[1])
            opened, converted = fake.answers[self.path]
            self.pending += opened if message[0] == "batch_open" else [
                m if m[0] != "batch_page" else ("batch_page", message[1][m[1]], *m[2:])
                for m in converted]

    def spawn():
        queue = Queue()
        fake.started.append(queue)
        return "process", queue, queue
    fake._spawn_pdf_process = spawn
    fake._kill_pdf_process = lambda *engine: fake.killed.append(engine[1])
    fake.read_pdf_message = lambda conn, _p, _t: conn.pending.pop(0) if conn.pending else None
    fake.pdf_image_ext = lambda data: ".png" if data[:4] == b"\x89PNG" else ".jpg"
    fake.pdf_page_error_text = lambda message: message[1]
    monkeypatch.setitem(sys.modules, "modules.qt.pdf_loading_qt", fake)
    return fake


def pdf_pages(*pages, protected=False):
    total = len(pages)
    return ([("batch_ready", total, [1.0] * total, None, protected)],
            [("batch_page", n, data, 0, n + 1, total) for n, data in enumerate(pages)] + [("done",)])


def test_pdf_is_lightened_and_a_protected_one_is_kept(tmp_path, lot, trash, pdf):
    for name, protected in (("a.pdf", False), ("b.pdf", True)):
        (tmp_path / name).write_bytes(b"%PDF" + b"\0" * 500_000)
        pdf.answers[name] = pdf_pages(HEAVY_JPG, LIGHT_PNG, protected=protected)
    data, log = lot.run()
    assert data["compressed_count"] == 2 and [name for name, _b in trash] == ["a.pdf"]
    assert set(read(tmp_path / "a.cbz")) == set(read(tmp_path / "b.cbz")) == {"01.jpg", "02.png"}
    assert "b.pdf: dialogs.batch_page_weight.kept_protected" in log and (tmp_path / "b.pdf").exists()
    assert len(pdf.started) == 1 and pdf.killed == pdf.started


def test_pdf_failures_leave_it_alone_and_do_not_reach_the_next_one(tmp_path, lot, trash, pdf):
    ready = pdf_pages(HEAVY_JPG, HEAVY_JPG)
    pdf.answers = {
        "a.pdf": ([("batch_ready", None)], []),                                 # mot de passe
        "b.pdf": (ready[0], [ready[1][0], ("page_error", "page 2"), ("done",)]),
        "c.pdf": (ready[0], [ready[1][0], ("process_stopped",)]),
        "d.pdf": ([("error", "abîmé")], []),
        "e.pdf": pdf_pages(HEAVY_JPG),
        "f.pdf": pdf_pages(HEAVY_JPG),                                          # plus léger que son CBZ
    }
    for name in pdf.answers:
        (tmp_path / name).write_bytes(b"%PDF" + b"\0" * (10 if name == "f.pdf" else 500_000))
    data, log = lot.run()
    assert (data["errors_count"], data["compressed_count"], data["unchanged_count"]) == (4, 1, 1)
    assert sorted(p.name for p in tmp_path.iterdir() if p.is_file()) == [
        "a.pdf", "b.pdf", "c.pdf", "d.pdf", "e.cbz", "f.pdf"]
    assert "f.pdf: dialogs.batch_page_weight.kept_not_lighter" in log
    assert (data["light_count"], data["not_lighter_count"]) == (0, 1)
    assert len(pdf.started) == 3 and pdf.killed == pdf.started
