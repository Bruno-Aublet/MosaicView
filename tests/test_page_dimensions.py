"""Lot « Redimensionner les pages des BD » : calcul des pages multiples
(modules/qt/page_multiples.py), réduction d'une BD (modules/qt/page_dimensions.py)
et déroulement du lot (batch_page_size_qt._ResizeBatch, sans Qt).

Vérifié, sur de vrais CBZ :
- une page n'est jamais agrandie, et une page assez petite n'est pas réencodée,
  sans aucune tolérance ;
- double page : deux fois la dimension demandée ; triple page, page scannée en
  plus grand, ratio ambigu, BD en doubles pages : l'utilisateur est consulté, et
  la BD reste intacte jusque-là ;
- format, images animées, TIFF de plusieurs pages, autres fichiers, commentaire
  et ComicInfo.xml ;
- page illisible gardée et signalée ; original intact au moindre échec ;
- le lot : comptes, questions posées à la fin, réponses, abandon, annulation avec
  résumé, disque plein, autres formats, fichiers système, livres et PDF.
"""
import contextlib
import dataclasses
import errno
import gc
import io
import os
import queue
import re
import sys
import tarfile
import tempfile
import threading
import types
import zipfile
from collections import Counter

import pytest
from PIL import Image

from modules.qt import page_dimensions, utils
from modules.qt.archive_members import _list_7z_members, open_archive
from modules.qt.archive_names import IMAGE_EXTS, natural_key
from modules.qt.archive_type_detector import detect_archive_type
from modules.qt.batch_claims import BatchClaims, free_name_candidates
from modules.qt.converted_cbz import SourceChangedError, write_cbz
from modules.qt.page_dimensions import page_thumbnail, resize_cbz_pages
from modules.qt.page_multiples import HEIGHT, WIDTH, PagesCase, multiple_of, offered_multiples
from modules.qt.page_weight import CompressedCbz, Original
from modules.qt.system_files import OnlySystemFilesError, system_files_of
from modules.qt.temp_files import exception_text, log_text, unique_log_path

import ast_loader

find_reference = ast_loader.load(
    "resize_dialog_qt.py", {"cluster_and_find_reference"}, Counter=Counter)["cluster_and_find_reference"]

# Page simple des BD d'essai, et largeur demandée
SINGLE = (200, 300)
TARGET = 100


def encoded(size=SINGLE, fmt="PNG", mode="RGB", color="red", **options):
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, fmt, **options)
    return buf.getvalue()


def members_of(*sizes):
    return [(f"{n:02}.png", encoded(size)) for n, size in enumerate(sizes, 1)]


def write_zip(path, members, comment=b""):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members:
            zf.writestr(name, data)
        zf.comment = comment
    return str(path)


def make(tmp_path, members, comment=b""):
    return write_zip(tmp_path / "Aaaa.cbz", members, comment)


def read(path):
    with zipfile.ZipFile(path) as zf:
        return {i.filename: zf.read(i) for i in zf.infolist()}


def size_of(data):
    with Image.open(io.BytesIO(data)) as img:
        return img.size


def sizes_in(path):
    return [size_of(data) for name, data in sorted(read(path).items())
            if os.path.splitext(name)[1] in IMAGE_EXTS]


def run(path, target=TARGET, axis=WIDTH, detect=True, **options):
    return resize_cbz_pages(str(path), target, axis, detect, find_reference, write_cbz, **options)


@pytest.fixture
def trash(monkeypatch):
    trashed = []

    def send(path):
        with open(path, "rb") as f:
            trashed.append((os.path.basename(path), f.read()))
        os.remove(path)
    monkeypatch.setattr(utils, "send_to_trash", send)
    return trashed


# ---------------------------------------------------------------------------
# Nombre de pages d'une image
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("size, expected", [
    ((1000, 1500), (1, True)),
    ((1200, 1500), (1, True)),
    ((2000, 1500), (2, True)),          # double page
    ((3000, 1500), (3, False)),         # triple page : consulté, ×3 proposé
    ((5000, 1500), (5, False)),
    ((2000, 3000), (1, False)),         # page simple scannée deux fois plus grande
    ((4000, 3000), (2, False)),         # double page scannée deux fois plus grande
    ((1500, 1500), (None, False)),      # ambigu
    ((300, 1500), (None, False)),       # morceau de page
    ((500, 750), (1, False)),           # page simple scannée en plus petit
])
def test_number_of_pages_of_an_image(size, expected):
    assert multiple_of(size, (1000, 1500), WIDTH) == expected


def test_stacked_pages_are_counted_on_the_height():
    assert multiple_of((1000, 3000), (1000, 1500), HEIGHT) == (2, True)
    assert multiple_of((1000, 4500), (1000, 1500), HEIGHT) == (3, False)


def test_detected_number_is_always_offered():
    assert offered_multiples((3000, 1500), (1000, 1500), WIDTH, 3) == [1, 2, 3]
    assert offered_multiples((12000, 1500), (1000, 1500), WIDTH, 12) == [*range(1, 9), 12]


def case_of(*sizes, target=100, axis=WIDTH, shrink_only=True):
    sizes = dict(enumerate(sizes))
    ref = tuple(Counter(sizes.values()).most_common(1)[0][0])
    targets = (target, None) if axis == WIDTH else (None, target)
    return PagesCase(sizes, {k: f"{k}.png" for k in sizes}, ref, targets, shrink_only)


def test_a_choice_that_would_enlarge_the_page_is_not_offered():
    case = case_of(*[SINGLE] * 3, (300, 300))
    [question] = case.questions()[3]
    assert question.options == [1, 2] and question.detected is None and not case.complete()
    # Plus aucun choix possible : aucune question, la page reste telle quelle
    small = case_of(*[SINGLE] * 3, (90, 300))
    assert not small.asks() and small.multiples()[3] == {WIDTH: 0}


def test_page_already_small_enough_for_its_number_of_pages_is_kept_by_default():
    case = case_of(*[(220, 300)] * 3, (640, 300), target=215)
    [question] = case.questions()[3]
    assert question.options == [1, 2] and question.detected == 0


def test_answers_are_kept_when_the_double_page_answer_changes():
    case = case_of(*[(400, 300)] * 3, (900, 300))
    assert case.wide and case.doubles
    first = dict(case.questions())
    for key, asked in first.items():
        for q in asked:
            case.give(key, q.axis, 1)
    case.doubles = False
    assert case.multiples()[0] == {WIDTH: 1}
    case.doubles = True
    assert case.questions() == first and case.complete()
    assert case.multiples()[0] == {WIDTH: 2} and case.multiples()[3] == {WIDTH: 1}


def test_double_page_question_only_when_it_changes_something():
    assert not case_of(*[(400, 300)] * 3, axis=HEIGHT).wide     # même hauteur dans les deux cas
    assert not case_of(*[(400, 300)] * 3, target=500).wide      # rien à réduire
    assert not case_of(*[(300, 300)] * 3).wide                  # format carré


# ---------------------------------------------------------------------------
# Réduction d'une BD
# ---------------------------------------------------------------------------

def test_single_and_double_pages_are_reduced_and_the_rest_is_kept(tmp_path, trash):
    members = members_of(SINGLE, SINGLE, SINGLE, (400, 300)) + [("notes.txt", b"texte")]
    path = make(tmp_path, members, comment=b"commentaire")
    original = open(path, "rb").read()
    result = run(path)
    assert sizes_in(path) == [(100, 150)] * 3 + [(200, 150)]
    assert read(path)["notes.txt"] == b"texte" and zipfile.ZipFile(path).comment == b"commentaire"
    assert result.resized == 4 and result.case is None and not result.failures
    assert result.before == len(original) and result.after == os.path.getsize(path)
    assert trash == [("Aaaa.cbz", original)]


def test_height_is_reduced_without_touching_the_proportions(tmp_path, trash):
    path = make(tmp_path, members_of(SINGLE, SINGLE, (400, 300)))
    run(path, 150, HEIGHT)
    assert sizes_in(path) == [(100, 150), (100, 150), (200, 150)]


def test_no_page_is_ever_enlarged_nor_encoded_again(tmp_path, trash):
    members = members_of((101, 150), (100, 150), (99, 150))
    path = make(tmp_path, members)
    assert run(path).resized == 1       # 101 : aucune tolérance
    pages = read(path)
    assert sizes_in(path) == [(100, 148), (100, 150), (99, 150)]
    assert pages["02.png"] == members[1][1] and pages["03.png"] == members[2][1]


@pytest.mark.parametrize("detect", [True, False])
def test_comic_already_small_enough_is_not_rewritten(tmp_path, trash, detect):
    path = make(tmp_path, members_of((90, 150), (100, 150)))
    before = utils.file_signature(path)
    result = run(path, detect=detect)
    assert result.resized == 0 and result.case is None
    assert utils.file_signature(path) == before and trash == []


def test_without_detection_every_page_gets_the_same_width(tmp_path, trash):
    path = make(tmp_path, members_of(SINGLE, SINGLE, (400, 300), (600, 300), (300, 300)))
    result = run(path, detect=False)
    assert result.case is None
    assert [w for w, _h in sizes_in(path)] == [100] * 5


@pytest.mark.parametrize("unusual, detected", [((600, 300), 3), ((400, 600), 1), ((300, 300), None)])
def test_unusual_page_leaves_the_comic_untouched_until_the_answer(tmp_path, trash, unusual, detected):
    path = make(tmp_path, members_of(SINGLE, SINGLE, SINGLE, unusual))
    before = utils.file_signature(path)
    result = run(path)
    assert utils.file_signature(path) == before and trash == [] and result.resized == 0
    [(key, [question])] = result.case.questions().items()
    assert result.case.names[key] == "04.png" and question.detected == detected
    assert result.case.thumbs[key] is not None
    result.case.give(key, WIDTH, 2)
    assert run(path, answered=result.case).resized == 4
    assert sizes_in(path)[3][0] == 200


def test_unusual_page_can_be_left_as_it_is(tmp_path, trash):
    members = members_of(SINGLE, SINGLE, SINGLE, (600, 300))
    path = make(tmp_path, members)
    case = run(path).case
    case.give(3, WIDTH, 0)
    assert run(path, answered=case).resized == 3
    assert read(path)["04.png"] == members[3][1]


@pytest.mark.parametrize("doubles, width", [(True, 200), (False, 100)])
def test_comic_of_double_pages_follows_the_answer(tmp_path, trash, doubles, width):
    path = make(tmp_path, members_of(*[(400, 300)] * 3))
    case = run(path).case
    assert case.wide and case.doubles and case.typical_page() in case.thumbs
    case.doubles = doubles
    run(path, answered=case)
    assert {w for w, _h in sizes_in(path)} == {width}


def test_formats_and_all_the_images_of_a_page_are_kept(tmp_path, trash):
    more = [Image.new("RGB", SINGLE, c) for c in ("blue", "green")]
    members = [("01.jpg", encoded(fmt="JPEG")), ("02.webp", encoded(fmt="WEBP")),
               ("03.gif", encoded(fmt="GIF", save_all=True, append_images=more)),
               ("04.tif", encoded(fmt="TIFF", save_all=True, append_images=more)),
               ("05.png", encoded(mode="L", color=80))]
    path = make(tmp_path, members)
    assert run(path).resized == 5
    pages = read(path)
    assert list(pages) == [name for name, _d in members]
    for name, fmt, frames in (("01.jpg", "JPEG", 1), ("02.webp", "WEBP", 1), ("03.gif", "GIF", 3),
                              ("04.tif", "TIFF", 3), ("05.png", "PNG", 1)):
        with Image.open(io.BytesIO(pages[name])) as img:
            assert (img.format, getattr(img, "n_frames", 1)) == (fmt, frames), name
            for n in range(frames):
                img.seek(n)
                assert img.size == (100, 150), name
    assert Image.open(io.BytesIO(pages["05.png"])).mode == "L"


def test_unreadable_page_is_kept_and_reported(tmp_path, trash):
    members = members_of(SINGLE, SINGLE) + [("03.png", b"pas une image")]
    path = make(tmp_path, members)
    result = run(path)
    assert result.resized == 2 and [f["name"] for f in result.failures] == ["03.png"]
    assert read(path)["03.png"] == b"pas une image"


def test_comic_info_follows_the_new_dimensions(tmp_path, trash):
    xml = (b'<?xml version="1.0"?><ComicInfo><Title>Aaaa</Title><Pages>'
           b'<Page Image="0" ImageSize="1" ImageWidth="200" ImageHeight="300" Type="FrontCover" />'
           b'<Page Image="1" ImageSize="2" ImageWidth="90" ImageHeight="150" /></Pages></ComicInfo>')
    path = make(tmp_path, [("ComicInfo.xml", xml), ("1.png", encoded()), ("2.png", encoded((90, 150)))])
    run(path, detect=False)
    pages = read(path)
    text = pages["ComicInfo.xml"].decode()
    assert re.findall(r'ImageWidth="(\d+)"', text) == ["100", "90"]
    assert re.findall(r'ImageHeight="(\d+)"', text) == ["150", "150"]
    assert re.findall(r'ImageSize="(\d+)"', text) == [str(len(pages["1.png"])), "2"]
    assert 'Type="FrontCover"' in text and "<Title>Aaaa</Title>" in text


def leftovers(tmp_path):
    return [p.name for p in tmp_path.iterdir() if p.name != "Aaaa.cbz"]


@pytest.mark.parametrize("permanent", [False, True])
def test_original_kept_when_the_new_file_does_not_reread(tmp_path, trash, monkeypatch, permanent):
    path = make(tmp_path, members_of(SINGLE))
    original = open(path, "rb").read()

    def refuse(*_args, **_kwargs):
        raise utils.WrittenFileCheckError(path, "abîmé")
    monkeypatch.setattr(utils, "verify_written_cbz", refuse)
    with pytest.raises(utils.WrittenFileCheckError):
        run(path, permanent=permanent)
    assert open(path, "rb").read() == original and trash == [] and leftovers(tmp_path) == []


def test_original_changed_meanwhile_is_not_replaced(tmp_path, trash):
    path = make(tmp_path, members_of(SINGLE))
    original = open(path, "rb").read()
    with pytest.raises(SourceChangedError):
        run(path, on_page=lambda _n, _total: os.utime(path, ns=(1, 1)))
    assert open(path, "rb").read() == original and trash == [] and leftovers(tmp_path) == []


def test_damaged_archive_is_left_alone(tmp_path, trash):
    path = make(tmp_path, members_of(SINGLE, SINGLE))
    data = bytearray(open(path, "rb").read())
    data[100] ^= 0xFF
    open(path, "wb").write(data)
    with pytest.raises(zipfile.BadZipFile):
        run(path)
    assert open(path, "rb").read() == bytes(data) and trash == []


def test_stop_during_the_examination_changes_nothing(tmp_path, trash):
    path = make(tmp_path, members_of(SINGLE))
    before = utils.file_signature(path)
    assert run(path, should_stop=lambda: True).resized == 0
    assert utils.file_signature(path) == before and trash == []


def test_every_page_refused_leaves_the_file_alone(tmp_path, trash, monkeypatch):
    path = make(tmp_path, members_of(SINGLE))
    before = utils.file_signature(path)
    monkeypatch.setattr(page_dimensions, "resize_page",
                        lambda name, data, size: (None, {"kind": "unreadable", "name": name}))
    result = run(path)
    assert result.resized == 0 and len(result.failures) == 1
    assert utils.file_signature(path) == before and trash == [] and leftovers(tmp_path) == []


def test_thumbnail_of_a_page():
    data, width, height = page_thumbnail(encoded((400, 600)))
    assert (width, height) == (100, 150) and len(data) == 100 * 150 * 3
    assert page_thumbnail(b"pas une image") is None


# ---------------------------------------------------------------------------
# Le lot (batch_page_size_qt._ResizeBatch), sans Qt
# ---------------------------------------------------------------------------

class _Signal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for slot in list(self.slots):
            slot(*args)


class _QueuedSignal(_Signal):
    """Signal reçu par le thread principal, comme la fin d'un lot par Qt : les
    fichiers réservés par la passe sont alors libérés."""

    def __init__(self, pending):
        super().__init__()
        self._pending = pending

    def emit(self, *args):
        self._pending.put(lambda: _Signal.emit(self, *args))


class _Signals:
    def __init__(self, pending):
        for name in ("update_filename", "update_progress", "update_page_bar", "update_thumb"):
            setattr(self, name, _Signal())
        self.conversion_done = _QueuedSignal(pending)


def _tr(key, **kwargs):
    return key + (" " + " ".join(f"{k}={v}" for k, v in kwargs.items()) if kwargs else "")


@pytest.fixture
def lot(tmp_path, trash, monkeypatch):
    """run(...) : lot exécuté sur les BD de tmp_path ; rend (données du résumé,
    texte du journal). answer(asides) -> bool remplace la fenêtre de questions ;
    on_file(prog, nom) est appelée à chaque BD annoncée."""
    resize = types.ModuleType("modules.qt.resize_dialog_qt")
    resize.cluster_and_find_reference = find_reference
    monkeypatch.setitem(sys.modules, "modules.qt.resize_dialog_qt", resize)
    logs = tmp_path / "logs"
    logs.mkdir()
    env = types.SimpleNamespace(summaries=[], asked=[], waiting=[], answer=lambda asides: True,
                                on_file=lambda prog, name: None, pending=queue.Queue())

    class Progress:
        def __init__(self, *_args, **_kwargs):
            self.cancel_event = threading.Event()

        def set_filename(self, name):
            env.on_file(self, name() if callable(name) else name)

        def show_nonmodal(self): pass
        def set_progress(self, text): text()
        def set_page_progress(self, _value, text): text and text()
        def set_thumbnail(self, *_args): pass
        def mark_done(self): pass
        def close(self): pass

    class Summary:
        def __init__(self, _parent, data):
            env.summaries.append(data)

        def show_nonmodal(self): pass

    class Questions:
        def __init__(self, _parent, asides):
            self.asides = asides
            env.asked.append([os.path.basename(a.path) for a in asides])

        def ask_async(self, on_answer):
            assert env.waiting == [self]
            on_answer(env.answer(self.asides))
            assert env.waiting == []

    batch = ast_loader.load(
        "batch_dialogs_qt.py",
        {"_failure_text", "_is_disk_full", "_stop_for_disk_full", "_disk_full_lines",
         "_batch_shutdown", "_batch_threads", "_batch_thread_parents", "_batch_local",
         "_BatchInterrupted", "_BatchCancelled", "_raise_if_batch_stopped",
         "_interruptible_zip_writer", "_start_batch_thread", "_claim_file", "log_line", "log_title",
         "_copy_pages_to_cbz", "_flat_names", "_unique_flat_name", "_normalized_page_bytes",
         "_name_and_size", "_write_system_files", "write_sections",
         "_system_files_details", "_SYSTEM_FILES_LISTED"},
        log_text=log_text, format_file_size=lambda n: f"{n} o", os=os, io=io, gc=gc, Image=Image,
        IMAGE_EXTS=IMAGE_EXTS, threading=threading,
        contextlib=contextlib, exception_text=exception_text, _=_tr, _wt=_tr)
    weight = ast_loader.load(
        "batch_page_weight_qt.py",
        {"_comics_of", "_ComicNotRead", "_incomplete", "_all_light", "_copy_archive",
         "_compress_comic", "_COMIC_EXTS", "_LEFT_ASIDE_EXTS", "_TO_CONVERT_EXTS", "_KEPT_BOOK",
         "_KEPT_TO_CONVERT", "_KEPT_NOT_LIGHTER"},
        os=os, gc=gc, tempfile=tempfile, _=_tr, natural_key=natural_key, open_archive=open_archive,
        Original=Original, CompressedCbz=CompressedCbz, _list_7z_members=_list_7z_members,
        free_name_candidates=free_name_candidates, file_signature=utils.file_signature,
        estimate_archive_copy_size=utils.estimate_archive_copy_size,
        walk_without_links=utils.walk_without_links, exception_text=exception_text,
        log_if_unexpected=lambda e: None, OnlySystemFilesError=OnlySystemFilesError,
        system_files_of=system_files_of,
        **{n: batch[n] for n in ("_copy_pages_to_cbz", "_interruptible_zip_writer", "_is_disk_full",
                                 "_raise_if_batch_stopped")})
    ns = ast_loader.load(
        "batch_page_size_qt.py", {"_ResizeBatch", "_Aside", "_summary_counts", "_KEPT_UNUSUAL"},
        os=os, dataclass=dataclasses.dataclass, PagesCase=PagesCase, WIDTH=WIDTH, _=_tr,
        get_config_manager=lambda: types.SimpleNamespace(get_zip_compression_level=lambda: 0),
        QApplication=types.SimpleNamespace(processEvents=lambda: None),
        _start_batch_claims=lambda _parent, files: BatchClaims.start(files),
        _ProgressDialog=Progress, _ThreadSignals=lambda: _Signals(env.pending),
        _register_batch=lambda *a: None, _unregister_batch=lambda *a: None,
        register_waiting_batch=lambda dlg, _parent: env.waiting.append(dlg),
        unregister_waiting_batch=env.waiting.remove,
        _emit_first_page_thumbnail=lambda *a: None, _update_open_comics_compression=lambda *a: None,
        _QuestionsDialog=Questions, _PageSizeSummaryDialog=Summary,
        file_signature=utils.file_signature, detect_archive_type=detect_archive_type,
        resize_cbz_pages=resize_cbz_pages, zip_compression_kwargs=utils.zip_compression_kwargs,
        unique_log_path=unique_log_path, exception_text=exception_text,
        log_if_unexpected=lambda e: None,
        conversion_failure_text=lambda f, fmt: f"{f['name']} {f['kind']}",
        **{n: weight[n] for n in ("_compress_comic", "_TO_CONVERT_EXTS", "_KEPT_BOOK",
                                  "_KEPT_TO_CONVERT")},
        **{n: batch[n] for n in ("_failure_text", "_is_disk_full", "_stop_for_disk_full",
                                 "_batch_shutdown", "_raise_if_batch_stopped", "_claim_file",
                                 "_interruptible_zip_writer", "_start_batch_thread", "log_line",
                                 "log_title", "_name_and_size", "_write_system_files",
                                 "write_sections")})

    def play(make_batch):
        """make_batch(dossiers, callbacks, fichiers laissés de côté) : le lot à
        exécuter, _ResizeBatch ou un lot bâti sur lui."""
        files, left_aside = weight["_comics_of"]([str(tmp_path)])
        make_batch([str(tmp_path)], {"get_mosaicview_temp_dir": lambda: str(logs)},
                   left_aside).start(files)
        while not env.summaries:
            slot = env.pending.get(timeout=60)
            for thread in list(batch["_batch_threads"]):
                thread.join(60)
            slot()
        assert not [p for p in logs.iterdir() if p.is_dir()]    # copies de travail supprimées
        [data] = env.summaries                                  # un seul résumé
        log = open(data["log_path"], encoding="utf-8").read() if data["log_path"] else ""
        return data, log

    def run_lot(target=TARGET, axis=WIDTH, detect=True, permanent=False):
        return play(lambda dirs, callbacks, left_aside: ns["_ResizeBatch"](
            None, dirs, callbacks, target, axis, detect, permanent, left_aside))
    env.run, env.play, env.ns, env.batch, env.weight, env.Summary = (
        run_lot, play, ns, batch, weight, Summary)
    return env


def counts(data):
    return tuple(data[k] for k in ("total", "resized_count", "pages_count", "unchanged_count",
                                   "intact_count", "not_done_count", "errors_count"))


UNUSUAL = members_of(SINGLE, SINGLE, SINGLE, (600, 300))


def test_lot_counts_each_comic(tmp_path, lot, trash):
    write_zip(tmp_path / "a.cbz", members_of(SINGLE, SINGLE) + [("03.png", b"pas une image")])
    write_zip(tmp_path / "b.cbz", members_of((90, 150)))
    (tmp_path / "c.cbz").write_bytes(b"Aaaa" * 100)
    data, log = lot.run()
    assert counts(data) == (3, 1, 2, 1, 0, 0, 2) and not data["cancelled"]
    assert 0 < data["after"] < data["before"] and lot.asked == []
    assert "a.cbz: 03.png unreadable" in log and "c.cbz: " in log
    assert [name for name, _b in trash] == ["a.cbz"]


def test_lot_asks_at_the_end_and_treats_the_comics_set_aside(tmp_path, lot, trash):
    for name in ("a.cbz", "b.cbz"):
        write_zip(tmp_path / name, UNUSUAL)
    write_zip(tmp_path / "c.cbz", members_of(SINGLE))

    def answer(asides):
        # Les autres BD sont finies, celles-ci intactes
        assert sizes_in(tmp_path / "c.cbz") == [(100, 150)]
        assert read(tmp_path / "a.cbz") == read(tmp_path / "b.cbz") == dict(UNUSUAL)
        asides[1].case.skip = True
        return True
    lot.answer = answer
    data, log = lot.run()
    assert lot.asked == [["a.cbz", "b.cbz"]]
    assert counts(data) == (3, 2, 5, 0, 1, 0, 0)
    assert sizes_in(tmp_path / "a.cbz") == [(100, 150)] * 3 + [(300, 150)]
    assert read(tmp_path / "b.cbz") == dict(UNUSUAL)
    assert "b.cbz: dialogs.batch_page_size.kept_unusual" in log


def test_lot_refusing_the_questions_leaves_these_comics_untouched(tmp_path, lot, trash):
    write_zip(tmp_path / "a.cbz", UNUSUAL)
    write_zip(tmp_path / "b.cbz", members_of(SINGLE))
    lot.answer = lambda asides: False
    data, log = lot.run()
    assert counts(data) == (2, 1, 1, 0, 1, 0, 0) and "kept_unusual" in log
    assert read(tmp_path / "a.cbz") == dict(UNUSUAL)


def test_comic_changed_during_the_questions_is_left_alone_and_reported(tmp_path, lot, trash):
    write_zip(tmp_path / "a.cbz", UNUSUAL)

    def answer(_asides):
        write_zip(tmp_path / "a.cbz", members_of(SINGLE))
        return True
    lot.answer = answer
    data, log = lot.run()
    assert counts(data) == (1, 0, 0, 0, 0, 0, 1) and "batch_extension_changed" in log
    assert sizes_in(tmp_path / "a.cbz") == [SINGLE] and trash == []


def test_cancelled_lot_asks_nothing_and_still_shows_its_summary(tmp_path, lot, trash):
    write_zip(tmp_path / "a.cbz", UNUSUAL)
    for name in ("b.cbz", "c.cbz", "d.cbz"):
        write_zip(tmp_path / name, members_of(SINGLE))
    lot.on_file = lambda prog, name: name.startswith("c.cbz") and prog.cancel_event.set()
    data, log = lot.run()
    assert data["cancelled"] and lot.asked == []
    assert counts(data) == (2, 1, 1, 0, 1, 2, 0)
    assert "a.cbz: dialogs.batch_page_size.kept_unusual" in log
    assert "- c.cbz" in log and "- d.cbz" in log and "cancelled_line" in log
    assert sizes_in(tmp_path / "c.cbz") == [SINGLE]


def test_cancelling_while_the_answers_are_applied_shows_the_summary(tmp_path, lot, trash):
    for name in ("a.cbz", "b.cbz"):
        write_zip(tmp_path / name, UNUSUAL)
    announced = []

    def on_file(prog, name):
        announced.append(name)
        if len(announced) == 4:         # b.cbz, à la seconde passe
            prog.cancel_event.set()
    lot.on_file = on_file
    data, _log = lot.run()
    assert data["cancelled"] and counts(data) == (2, 1, 4, 0, 1, 0, 0)
    assert read(tmp_path / "b.cbz") == dict(UNUSUAL)


def test_lot_stops_when_the_disk_is_full(tmp_path, lot, trash, monkeypatch):
    for name in ("a.cbz", "b.cbz"):
        write_zip(tmp_path / name, members_of(SINGLE))

    def full(*_args, **_kwargs):
        raise OSError(errno.ENOSPC, "plein")
    monkeypatch.setitem(lot.ns, "resize_cbz_pages", full)
    data, _log = lot.run()
    assert data["disk_full"]["count"] == 2 and data["resized_count"] == 0 and trash == []


def write_tar(path, members):
    with tarfile.open(path, "w") as tf:
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))


@pytest.mark.parametrize("permanent", [False, True])
def test_other_archive_becomes_a_cbz_only_if_a_page_is_reduced(tmp_path, lot, trash, permanent):
    write_tar(tmp_path / "a.cbt", members_of(SINGLE, SINGLE))
    write_tar(tmp_path / "b.cbt", members_of((90, 150)))
    write_tar(tmp_path / "c.cbt", UNUSUAL)
    original = (tmp_path / "a.cbt").read_bytes()
    lot.answer = lambda asides: False
    data, _log = lot.run(permanent=permanent)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.cbz", "b.cbt", "c.cbt", "logs"]
    assert trash == ([] if permanent else [("a.cbt", original)])
    assert counts(data) == (3, 1, 2, 1, 1, 0, 0)


def test_other_archive_set_aside_becomes_a_cbz_after_the_answer(tmp_path, lot, trash):
    write_tar(tmp_path / "a.cbt", UNUSUAL)
    data, _log = lot.run()
    assert counts(data) == (1, 1, 4, 0, 0, 0, 0) and not (tmp_path / "a.cbt").exists()
    assert sizes_in(tmp_path / "a.cbz")[3] == (300, 150)


def test_system_files_go_even_without_a_page_to_reduce(tmp_path, lot, trash):
    members = members_of((90, 150)) + [("Thumbs.db", b"x")]
    write_zip(tmp_path / "a.cbz", members)
    write_tar(tmp_path / "b.cbt", members)
    write_zip(tmp_path / "c.cbz", members[1:])
    data, log = lot.run()
    for name in ("a.cbz", "b.cbz"):
        assert read(tmp_path / name) == dict(members[:1])
    assert read(tmp_path / "c.cbz") == dict(members[1:]) and data["errors_count"] == 1
    assert sorted(data["system_files"]) == [("a.cbz", ("Thumbs.db",)), ("b.cbt", ("Thumbs.db",))]
    assert "a.cbz: Thumbs.db" in log


def test_checkbox_text_goes_to_the_next_line_instead_of_being_cut():
    metrics = types.SimpleNamespace(horizontalAdvance=len)
    assert utils.wrap_to_width("aaa bbb ccc", metrics, 7) == "aaa bbb\nccc"
    assert utils.wrap_to_width("aaa bbb\nccc ddd", metrics, 20) == "aaa bbb\nccc ddd"
    assert utils.wrap_to_width("aaaaaaaaaa b", metrics, 4) == "aaaaaaaaaa\nb"


def test_long_folder_path_can_go_to_the_next_line():
    shown = utils.breakable_path("C:\\aaa\\" + "b" * 45)
    assert shown.replace("\u200b", "") == "C:\\aaa\\" + "b" * 45
    assert max(map(len, shown.split("\u200b"))) <= 20
    assert utils.breakable_path("D:\\" + "a" * 100).replace("\u200b", "") == "..." + "a" * 57
    # Jamais entre une lettre et le signe qui la complète
    assert "\u200b\u0301" not in utils.breakable_path("e\u0301" * 25)


def test_books_pdf_and_djvu_are_left_alone_and_named_in_the_log(tmp_path, lot, trash):
    write_zip(tmp_path / "a.epub", [("mimetype", b"application/epub+zip"), ("01.png", encoded())])
    (tmp_path / "b.pdf").write_bytes(b"%PDF" + b"\0" * 100)
    (tmp_path / "c.djvu").write_bytes(b"AT&TFORM\0\0\0\0DJVU" + b"\0" * 100)
    write_zip(tmp_path / "d.cbz", members_of(SINGLE))
    data, log = lot.run()
    assert data["total"] == 1 and [name for name, _b in trash] == ["d.cbz"]
    assert "a.epub: dialogs.batch_page_weight.kept_book" in log
    for name in ("b.pdf", "c.djvu"):
        assert f"{name}: dialogs.batch_page_weight.kept_to_convert" in log
