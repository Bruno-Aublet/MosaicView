"""Lot « Supprimer les tags dans toutes les BD d'un dossier » (page_tag_removal.remove_tags, et sa boucle
dans batch_page_tags_qt) : pages strictement identiques à un tag enregistré, dans
de vraies archives CBZ, CBT et CB7.

- une page n'est retirée que si elle est identique à l'octet près, quels que
  soient son nom et sa place ;
- une BD sans tag reste intacte ; une BD faite seulement de tags est supprimée
  entièrement, sauf si elle contient un autre fichier que ceux qui accompagnent
  une BD, si un fichier ne se lit pas, ou si des pages manquent peut-être ;
- un CBZ est remplacé sous son nom, une BD d'un autre format devient un CBZ, et
  l'original n'est supprimé qu'ensuite ;
- ComicInfo.xml suit les pages qui restent ;
- comptes, journal, erreurs.

Les fichiers sont créés dans tmp_path ; send_to_trash est remplacé.
"""
import contextlib
import gc
import io
import os
import re
import subprocess
import tarfile
import threading
import types
import zipfile
import zlib

import ast_loader
import pytest
from PIL import Image

from modules.qt import page_tag_removal, page_tags, removed_tags, utils
from modules.qt.archive_members import _get_7z_exe, open_archive
from modules.qt.archive_names import IMAGE_EXTS, natural_key
from modules.qt.archive_type_detector import detect_archive_type
from modules.qt.batch_claims import BatchClaims, free_name_candidates
from modules.qt.comic_info import comic_info_without_pages
from modules.qt.page_tag_removal import remove_tags
from modules.qt.removed_tags import RemovedTags
from modules.qt.system_files import OnlySystemFilesError
from modules.qt.temp_files import exception_text, log_text, unique_log_path


def picture(color, fmt="JPEG", size=(60, 90)):
    out = io.BytesIO()
    Image.new("RGB", size, color).save(out, fmt)
    return out.getvalue()


TAG = picture("purple")
OTHER_TAG = picture("orange", "PNG")
P1, P2, P3 = (picture(c) for c in ("red", "green", "blue"))
STORED = {"compression": zipfile.ZIP_STORED}


TAGS = page_tags.TagIndex([TAG, OTHER_TAG])


@pytest.fixture
def trash(monkeypatch):
    trashed = []

    def send(path):
        with open(path, "rb") as f:
            trashed.append((os.path.basename(path), f.read()))
        os.remove(path)
    monkeypatch.setattr(utils, "send_to_trash", send)
    return trashed


def _tr(key, **kwargs):
    return key + (" " + " ".join(f"{k}={v}" for k, v in kwargs.items()) if kwargs else "")


BATCH = ast_loader.load(
    "batch_dialogs_qt.py",
    {"_failure_text", "_is_disk_full", "_stop_for_disk_full", "_disk_full_lines",
     "_batch_shutdown", "_batch_threads", "_batch_thread_parents", "_batch_local",
     "_BatchInterrupted", "_BatchCancelled", "_raise_if_batch_stopped",
     "_interruptible_zip_writer", "_start_batch_thread", "_claim_file", "log_line", "log_title",
     "_copy_pages_to_cbz", "_flat_names", "_unique_flat_name", "_normalized_page_bytes",
     "_name_and_size", "_write_system_files", "write_sections", "_system_files_details",
     "_SYSTEM_FILES_LISTED"},
    log_text=log_text, format_file_size=lambda n: f"{n} o", os=os, io=io, gc=gc, Image=Image, IMAGE_EXTS=IMAGE_EXTS, threading=threading,
    contextlib=contextlib, exception_text=exception_text, _=_tr, _wt=_tr)


def zip_file(path, members, comment=b""):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members:
            zf.writestr(name, data)
        zf.comment = comment
    return str(path)


def tar_file(path, members):
    with tarfile.open(path, "w") as tar:
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return str(path)


def seven_file(path, members):
    folder = path.parent / "7z_source"
    for name, data in members:
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    subprocess.run([_get_7z_exe(), "a", "-t7z", str(path), "."], cwd=folder, check=True,
                   stdout=subprocess.DEVNULL)
    import shutil
    shutil.rmtree(folder)
    return str(path)


def members_of(path):
    with zipfile.ZipFile(path) as zf:
        assert zf.testzip() is None
        return [(i.filename, zf.read(i)) for i in zf.infolist()]


def run(path, tags=TAGS, **options):
    kind = detect_archive_type(str(path))
    base = os.path.splitext(str(path))[0]
    return remove_tags(
        str(path), kind, tags, BATCH["_interruptible_zip_writer"], BATCH["_copy_pages_to_cbz"],
        lambda: next(n for n in free_name_candidates(base, ".cbz") if not os.path.exists(n)),
        zip_kwargs=STORED, **options)


def test_tags_go_wherever_they_are_and_whatever_their_name(tmp_path, trash):
    path = zip_file(tmp_path / "a.cbz", [
        ("000.jpg", TAG), ("001.jpg", P1), ("002.png", OTHER_TAG), ("003.jpg", P2),
        ("notes.txt", b"Aaaa"), ("Zzzz.jpg", TAG)], comment=b"Bbbb")
    before = open(path, "rb").read()
    result = run(path)
    assert result.removed == ("000.jpg", "002.png", "Zzzz.jpg")
    assert members_of(path) == [("001.jpg", P1), ("003.jpg", P2), ("notes.txt", b"Aaaa")]
    with zipfile.ZipFile(path) as zf:
        assert zf.comment == b"Bbbb"
    assert trash == [("a.cbz", before)]
    assert result.before == len(before) and result.after == os.path.getsize(path)


@pytest.mark.parametrize("make, name", [(zip_file, "a.cbz"), (tar_file, "a.cbt")])
def test_a_page_of_the_same_size_or_look_but_other_bytes_stays(tmp_path, trash, make, name):
    almost = TAG[:-2] + bytes([TAG[-2] ^ 1]) + TAG[-1:]
    path = make(tmp_path / name, [("001.jpg", P1), ("002.jpg", almost),
                                  ("003.png", picture("purple", "PNG"))])
    before = open(path, "rb").read()
    assert not run(path).removed
    assert open(path, "rb").read() == before and trash == []


def test_a_page_with_only_the_crc_of_a_tag_stays(tmp_path, trash):
    path = zip_file(tmp_path / "a.cbz", [("001.jpg", P1), ("002.jpg", P2)])
    tags = page_tags.TagIndex([TAG])
    tags.crcs.add(zlib.crc32(P1))
    before = open(path, "rb").read()
    assert not run(path, tags).removed
    assert open(path, "rb").read() == before and trash == []


def dated(data, date=b"Aaaa"):
    """La page JPEG `data`, avec des informations annexes en plus."""
    return data[:2] + b"\xff\xe1" + (len(date) + 2).to_bytes(2, "big") + date + data[2:]


@pytest.mark.parametrize("make, name", [(zip_file, "a.cbz"), (tar_file, "a.cbt"),
                                        (seven_file, "a.cb7")])
def test_every_version_of_a_tag_goes_and_only_them(tmp_path, trash, make, name):
    almost = dated(TAG[:-2] + bytes([TAG[-2] ^ 1]) + TAG[-1:])
    path = make(tmp_path / name, [("001.jpg", P1), ("002.jpg", dated(TAG)), ("003.jpg", almost),
                                  ("004.jpg", dated(TAG, b"x" * 40000)), ("005.jpg", dated(P2))])
    # Le tag enregistré a lui aussi ses informations annexes
    assert run(path, page_tags.TagIndex([dated(TAG, b"Bbbbbb")])).removed == ("002.jpg", "004.jpg")
    assert [d for _name, d in members_of(tmp_path / "a.cbz")] == [P1, almost, dated(P2)]


@pytest.mark.parametrize("make, name", [(zip_file, "a.cbz"), (tar_file, "a.cbt")])
def test_pages_that_cannot_be_a_tag_are_not_read(tmp_path, monkeypatch, make, name):
    path = make(tmp_path / name, [
        ("001.jpg", picture("red", size=(200, 300))),   # poids possible, autre en-tête
        ("002.jpg", TAG[:-400]), ("003.png", picture("red", "PNG", (2000, 3000)))])
    monkeypatch.setattr(page_tag_removal, "open_archive", lambda *args: archive)
    with open_archive(path, detect_archive_type(path)) as archive:
        archive.read = None     # aucune page lue en entier
        assert not run(path).removed


def test_a_tag_whose_archive_announces_a_wrong_size_goes(tmp_path, trash):
    path = tmp_path / "a.cbz"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in (("001.jpg", P1), ("002.jpg", TAG), ("003.jpg", TAG)):
            zf.writestr(name, data)
        zf.getinfo("002.jpg").file_size += 1000      # écrit dans la liste, à la fermeture
    assert run(path).removed == ("002.jpg", "003.jpg")
    assert members_of(path) == [("001.jpg", P1)]


@pytest.mark.parametrize("make, name", [(tar_file, "a.cbt"), (seven_file, "a.cb7"),
                                        (zip_file, "a.cbr")])
def test_another_format_becomes_a_cbz_and_its_original_goes(tmp_path, trash, make, name):
    path = make(tmp_path / name, [("Aaaa/001.jpg", P1), ("Aaaa/002.jpg", P2),
                                  ("Aaaa/tag.jpg", TAG)])
    (tmp_path / "a.cbz").write_bytes(b"deja la")
    result = run(path)
    assert [os.path.basename(n) for n in result.removed] == ["tag.jpg"]
    assert [data for _name, data in members_of(tmp_path / "a (1).cbz")] == [P1, P2]
    assert [n for n, _data in trash] == [name] and not os.path.exists(path)
    assert (tmp_path / "a.cbz").read_bytes() == b"deja la"


@pytest.mark.parametrize("make, name", [(tar_file, "a.cbt"), (seven_file, "a.cb7")])
def test_another_format_without_a_tag_keeps_its_format(tmp_path, trash, make, name):
    path = make(tmp_path / name, [("001.jpg", P1), ("002.jpg", P2)])
    assert not run(path).removed
    assert sorted(p.name for p in tmp_path.iterdir()) == [name] and trash == []


def test_permanent_delete_never_uses_the_recycle_bin(tmp_path, trash):
    zipped = zip_file(tmp_path / "a.cbz", [("001.jpg", P1), ("002.jpg", TAG)])
    tar = tar_file(tmp_path / "b.cbt", [("001.jpg", P1), ("002.jpg", TAG)])
    assert run(zipped, permanent=True).removed and run(tar, permanent=True).removed
    assert trash == [] and not os.path.exists(tar)
    assert len(members_of(tmp_path / "b.cbz")) == 1


@pytest.mark.parametrize("make, name", [(zip_file, "a.cbz"), (tar_file, "a.cbt"),
                                        (seven_file, "a.cb7")])
@pytest.mark.parametrize("permanent", [False, True])
def test_comic_made_only_of_tags_is_deleted(tmp_path, trash, make, name, permanent):
    path = make(tmp_path / name, [("001.jpg", TAG), ("002.png", OTHER_TAG),
                                  ("ComicInfo.xml", b"<a/>"), ("Aaaa.nfo", b"Aaaa")])
    before = open(path, "rb").read()
    result = run(path, permanent=permanent)
    assert result.deleted and sorted(result.removed) == ["001.jpg", "002.png"]
    assert result.before == len(before) and result.after == 0
    assert list(tmp_path.iterdir()) == []
    assert trash == ([] if permanent else [(name, before)])


@pytest.mark.parametrize("other", ["Aaaa.pdf", "Aaaa.cbz", "Aaaa.xyz", "Aaaa"])
def test_comic_with_tags_and_another_document_only_loses_its_tags(tmp_path, trash, other):
    path = zip_file(tmp_path / "a.cbz", [("001.jpg", TAG), (other, b"Aaaa")])
    result = run(path)
    assert not result.deleted and result.removed == ("001.jpg",)
    assert members_of(path) == [(other, b"Aaaa")]


def test_comic_made_of_tags_with_an_unreadable_file_is_kept(tmp_path, trash):
    path = zip_file(tmp_path / "a.cbz", [("001.jpg", TAG), ("ComicInfo.xml", b"<Aaaa/>")])
    damaged = open(path, "rb").read().replace(b"<Aaaa/>", b"<Aaab/>")
    with open(path, "wb") as f:
        f.write(damaged)
    with pytest.raises(Exception):
        run(path)
    assert open(path, "rb").read() == damaged and trash == []


def test_comic_made_of_tags_but_much_heavier_than_them_is_kept(tmp_path, trash):
    """Des pages que la liste de l'archive ne cite plus s'y trouvent peut-être."""
    path = str(tmp_path / "a.cbz")
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("001.jpg", TAG)
        zf.fp.seek(zf.start_dir)
        zf.fp.write(b"x" * 200_000)
        zf.start_dir = zf.fp.tell()
        zf.writestr("002.jpg", TAG)
    before = open(path, "rb").read()
    with pytest.raises(page_tag_removal.ContentMissingError):
        run(path)
    assert open(path, "rb").read() == before and trash == []


@pytest.mark.parametrize("make, name", [(zip_file, "a.cbz"), (tar_file, "a.cbt"),
                                        (seven_file, "a.cb7")])
def test_system_files_go_even_without_a_tag(tmp_path, trash, make, name):
    path = make(tmp_path / name, [("001.jpg", P1), ("Thumbs.db", b"x"), ("notes.txt", b"Aaaa")])
    result = run(path)
    assert result.system_files == ("Thumbs.db",) and not result.removed
    assert sorted(members_of(tmp_path / "a.cbz")) == [("001.jpg", P1), ("notes.txt", b"Aaaa")]
    assert [n for n, _data in trash] == [name]


def test_comic_made_of_tags_and_system_files_is_deleted(tmp_path, trash):
    path = zip_file(tmp_path / "a.cbz", [("001.jpg", TAG), ("__MACOSX/._001.jpg", b"x")])
    assert run(path).deleted
    assert not os.path.exists(path) and [n for n, _data in trash] == ["a.cbz"]


def test_comic_made_only_of_system_files_is_refused(tmp_path, trash):
    path = zip_file(tmp_path / "a.cbz", [("Thumbs.db", b"x")])
    before = open(path, "rb").read()
    with pytest.raises(OnlySystemFilesError):
        run(path)
    assert open(path, "rb").read() == before and trash == []


def test_folder_that_held_only_tags_goes_with_them(tmp_path, trash):
    path = zip_file(tmp_path / "a.cbz", [("Aaaa/", b""), ("Aaaa/001.jpg", P1), ("Tags/", b""),
                                         ("Tags/t.jpg", TAG), ("Vide/", b"")])
    run(path)
    assert sorted(n for n, _data in members_of(path)) == ["Aaaa/", "Aaaa/001.jpg", "Vide/"]


XML = (b'<?xml version="1.0"?>\r\n<ComicInfo>\r\n  <Title>Aaaa</Title>\r\n'
       b'  <PageCount>4</PageCount>\r\n  <Pages>\r\n'
       b'    <Page Image="0" Type="FrontCover" />\r\n    <Page Image="1" />\r\n'
       b'    <Page Image="2" Type="Letters" />\r\n    <Page Image="3" Type="BackCover" />\r\n'
       b'  </Pages>\r\n</ComicInfo>')


def described(data):
    return re.findall(rb'<Page Image="(\d+)"(?: Type="(\w+)")?', data)


def test_comic_info_loses_the_removed_pages_and_renumbers_the_others():
    out = comic_info_without_pages(XML, {1, 2}, 2)
    assert described(out) == [(b"0", b"FrontCover"), (b"1", b"BackCover")]
    assert b"<PageCount>2</PageCount>" in out and b"<Title>Aaaa</Title>" in out
    assert comic_info_without_pages(XML, set(), 4) == XML
    assert comic_info_without_pages(b"<ComicInfo", {0}, 1) == b"<ComicInfo"
    plain = b"<ComicInfo><Title>Aaaa</Title></ComicInfo>"
    assert comic_info_without_pages(plain, {0}, 1) == plain


@pytest.mark.parametrize("make, name", [(zip_file, "a.cbz"), (tar_file, "a.cbt")])
def test_comic_info_of_the_comic_follows_its_pages(tmp_path, trash, make, name):
    run(make(tmp_path / name, [("ComicInfo.xml", XML), ("1.jpg", P1), ("2.jpg", TAG),
                               ("3.jpg", P2), ("10.jpg", P3)]))
    content = dict(members_of(tmp_path / "a.cbz"))
    assert described(content["ComicInfo.xml"]) == [
        (b"0", b"FrontCover"), (b"1", b"Letters"), (b"2", b"BackCover")]
    assert sorted(content) == ["1.jpg", "10.jpg", "3.jpg", "ComicInfo.xml"]


def test_comic_info_is_copied_as_is_when_a_tiff_holds_several_pages(tmp_path, trash):
    out = io.BytesIO()
    Image.new("RGB", (30, 40), "red").save(out, "TIFF", save_all=True,
                                          append_images=[Image.new("RGB", (30, 40), "blue")])
    path = zip_file(tmp_path / "a.cbz", [("ComicInfo.xml", XML), ("1.tif", out.getvalue()),
                                         ("2.jpg", TAG)])
    assert run(path).removed
    assert dict(members_of(path))["ComicInfo.xml"] == XML


@pytest.mark.parametrize("name, kind", [("a.cbt", "CBT"), ("a.cbz", "CBZ")])
def test_unreadable_page_leaves_the_comic_alone(tmp_path, trash, monkeypatch, name, kind):
    path = (tar_file if kind == "CBT" else zip_file)(
        tmp_path / name, [("1.jpg", P1), ("2.jpg", P2 + b"0" * 50), ("3.jpg", TAG)])
    before = open(path, "rb").read()

    @contextlib.contextmanager
    def damaged(*args):
        with open_archive(*args) as archive:
            read = archive.read

            def failing(member):
                if member.name == "2.jpg":
                    raise ValueError("abime")
                return read(member)
            archive.read = failing
            yield archive
    monkeypatch.setattr(page_tag_removal, "open_archive", damaged)
    with pytest.raises((page_tag_removal.UnreadPagesError, ValueError)):
        run(path)
    assert open(path, "rb").read() == before and trash == []
    assert [p.name for p in tmp_path.iterdir()] == [name]


def test_original_rewritten_during_the_reading_is_kept(tmp_path, trash):
    path = tar_file(tmp_path / "a.cbt", [("1.jpg", P1), ("2.jpg", TAG)])

    def touch(_current, _total):
        os.utime(path, (1, 1))
    from modules.qt.converted_cbz import SourceChangedError
    with pytest.raises(SourceChangedError):
        run(path, on_page=touch)
    assert [p.name for p in tmp_path.iterdir()] == ["a.cbt"] and trash == []


# ---------------------------------------------------------------------------
# Boucle du lot (batch_page_tags_qt._run_remove_tags), sans Qt
# ---------------------------------------------------------------------------

class _Signal:
    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for slot in self.slots:
            slot(*args)


class _Signals:
    def __init__(self):
        for name in ("update_filename", "update_progress", "update_page_bar", "update_thumb",
                     "conversion_done"):
            setattr(self, name, _Signal())


@pytest.fixture
def lot(tmp_path, tmp_path_factory, monkeypatch):
    """run(permanent) : lot exécuté sur les BD de tmp_path ; rend (données du
    résumé, texte du journal)."""
    kept = str(tmp_path_factory.mktemp("kept"))
    monkeypatch.setattr(removed_tags, "get_mosaicview_temp_dir", lambda: kept)
    logs = tmp_path / "logs"
    logs.mkdir()
    summaries = []

    class Summary:
        def __init__(self, _parent, data):
            summaries.append(data)

        def show_nonmodal(self): pass

    prog = types.SimpleNamespace(
        cancel_event=threading.Event(), show_nonmodal=lambda: None, mark_done=lambda: None,
        close=lambda: None, set_filename=lambda name: None, set_progress=lambda text: text(),
        set_page_progress=lambda _value, text: text and text(), set_thumbnail=lambda image: None)
    ns = ast_loader.load(
        "batch_page_tags_qt.py",
        {"_run_remove_tags", "_write_log", "_comics_of", "_COMIC_EXTS", "_COMIC_KINDS",
         "_KEPT_OTHER_FORMAT"},
        os=os, gc=gc, _=_tr, log_if_unexpected=lambda e: None, natural_key=natural_key,
        free_name_candidates=free_name_candidates, walk_without_links=utils.walk_without_links,
        detect_archive_type=detect_archive_type, remove_tags=remove_tags,
        tag_index=lambda: (TAGS, 1), unique_log_path=unique_log_path, RemovedTags=RemovedTags,
        exception_text=exception_text, zip_compression_kwargs=utils.zip_compression_kwargs,
        get_config_manager=lambda: types.SimpleNamespace(get_zip_compression_level=lambda: 0),
        QApplication=types.SimpleNamespace(processEvents=lambda: None),
        _start_batch_claims=lambda _parent, files: BatchClaims.start(files),
        _ProgressDialog=lambda *a, **k: prog, _ThreadSignals=_Signals,
        _register_batch=lambda *a: None, _unregister_batch=lambda *a: None,
        _emit_first_page_thumbnail=lambda *a: None,
        _update_open_comics_compression=lambda *a: None, _PageTagsSummaryDialog=Summary,
        **{n: BATCH[n] for n in ("_failure_text", "_is_disk_full", "_stop_for_disk_full",
                                 "_claim_file", "_interruptible_zip_writer",
                                 "_start_batch_thread", "log_line", "log_title",
                                 "_copy_pages_to_cbz", "_name_and_size", "_write_system_files",
                                 "write_sections")})

    def run_lot(permanent=False):
        ns["_run_remove_tags"](None, ns["_comics_of"]([str(tmp_path)]), [str(tmp_path)],
                               {"get_mosaicview_temp_dir": lambda: str(logs)}, permanent)
        for thread in list(BATCH["_batch_threads"]):
            thread.join(60)
            assert not thread.is_alive()
        [data] = summaries
        return data, open(data["log_path"], encoding="utf-8").read()
    return types.SimpleNamespace(run=run_lot, ns=ns, prog=prog)


def test_lot_counts_each_comic_and_logs_what_it_removed(tmp_path, lot, trash):
    zip_file(tmp_path / "a.cbz", [("1.jpg", P1), ("2.jpg", TAG), ("3.png", OTHER_TAG)])
    tar_file(tmp_path / "b.cbt", [("1.jpg", P1), ("2.jpg", TAG)])
    zip_file(tmp_path / "c.cbz", [("1.jpg", P1)])
    zip_file(tmp_path / "d.cbz", [("1.jpg", TAG)])
    (tmp_path / "e.cbz").write_bytes(b"Aaaa" * 100)
    (tmp_path / "f.pdf").write_bytes(b"%PDF-1.4")
    data, log = lot.run()
    assert {k: data[k] for k in ("total", "cleaned_count", "pages_count", "unchanged_count",
                                 "converted_count", "deleted", "not_done", "cancelled")} == {
        "total": 5, "cleaned_count": 2, "pages_count": 3, "unchanged_count": 1,
        "converted_count": 1, "deleted": ["d.cbz"], "not_done": [], "cancelled": False}
    assert 0 < data["after"] < data["before"]
    assert sorted(name for name, _data in trash) == ["a.cbz", "b.cbt", "d.cbz"]
    for line in ("a.cbz: 2.jpg", "a.cbz: 3.png", "b.cbt: 2.jpg", "e.cbz: ",
                 "deleted_comics", "- d.cbz", "dialogs.page_tags.damaged_tags count=1"):
        assert line in log
    # Une BD sans tag est comptée, jamais citée
    assert "c.cbz" not in log
    assert data["errors_count"] == 2
    # Fenêtre « Tags supprimés » : la BD supprimée entièrement compte aussi
    kept = data["removed_tags"]
    assert [(t.count, kept.read(t.content)) for t in kept.tags()] == [(3, TAG), (1, OTHER_TAG)]


def test_lot_says_when_the_original_could_not_be_deleted(tmp_path, lot, monkeypatch):
    def refuse(_path):
        raise OSError("refus")
    monkeypatch.setattr(utils, "send_to_trash", refuse)
    tar_file(tmp_path / "a.cbt", [("1.jpg", P1), ("2.jpg", TAG)])
    data, log = lot.run()
    assert data["cleaned_count"] == 1 and "batch_source_delete_failed" in log
    assert (tmp_path / "a.cbt").exists() and (tmp_path / "a.cbz").exists()


def test_cancelled_lot_leaves_the_current_comic_alone(tmp_path, lot, trash):
    path = zip_file(tmp_path / "a.cbz", [("1.jpg", P1), ("2.jpg", TAG)])
    before = open(path, "rb").read()

    def cancel(_name):
        lot.prog.cancel_event.set()
    lot.prog.set_filename = cancel
    data, log = lot.run()
    assert open(path, "rb").read() == before and trash == []
    # Le résumé s'affiche, et le journal cite la BD non traitée
    assert data["cancelled"] and data["not_done"] == ["a.cbz"] and data["total"] == 0
    assert "cancelled_line" in log and "- a.cbz" in log
