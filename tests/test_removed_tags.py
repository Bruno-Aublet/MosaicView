"""Ce qu'un lot garde des tags qu'il retire (modules/qt/removed_tags.py), pour la
fenêtre « Tags supprimés » (removed_tags_qt, sans Qt).

- chaque tag parti, du plus fréquent au moins fréquent, avec le nombre de BD,
  BD supprimées entièrement comprises ;
- par BD : pages retirées (nom, place, octets), ComicInfo.xml d'origine, et tous
  les fichiers d'une BD supprimée ;
- une BD n'est inscrite qu'une fois le fichier de l'utilisateur changé ;
- un contenu n'est copié qu'une fois, et tout est effacé quand plus rien ne le
  retient ; une copie impossible n'arrête pas le lot.
"""
import os
import threading
from collections import deque
from types import SimpleNamespace

import pytest

from ast_loader import load_methods
from modules.qt import removed_tags, temp_files
from modules.qt.converted_cbz import write_cbz
from modules.qt.page_cleaning import CleaningSteps, clean_cbz_pages
from modules.qt.page_tag_removal import delete_if_only_tags
from modules.qt.page_tags import TagIndex
from modules.qt.removed_tags import RemovedComic, RemovedTags
from test_page_tag_removal import (OTHER_TAG, P1, P2, TAG, TAGS, XML, dated, run, seven_file,
                                   tar_file, trash, zip_file)  # noqa: F401


@pytest.fixture
def folder(tmp_path_factory, monkeypatch):
    """Dossier temporaire de l'application, remplacé."""
    path = tmp_path_factory.mktemp("temp")
    monkeypatch.setattr(removed_tags, "get_mosaicview_temp_dir", lambda: str(path))
    return path


@pytest.fixture
def store(folder):
    return RemovedTags()


def treat(store, path, **options):
    return run(path, record=store.comic(path), **options)


def pages_of(store, comic):
    return [(p.position, p.name, store.read(p.content)) for p in comic.pages]


def test_tags_are_counted_by_comic_the_most_frequent_first(tmp_path, trash, store):  # noqa: F811
    treat(store, zip_file(tmp_path / "a.cbz", [("1.jpg", P1), ("2.png", OTHER_TAG)]))
    # Deux copies, dont une autre version : une seule BD
    treat(store, zip_file(tmp_path / "b.cbz", [("1.jpg", P1), ("2.jpg", TAG),
                                               ("3.jpg", dated(TAG))]))
    treat(store, zip_file(tmp_path / "c.cbz", [("1.jpg", P1)]))     # aucun tag
    treat(store, zip_file(tmp_path / "d.cbz", [("1.jpg", TAG)]))    # supprimée entièrement
    assert [(tag.count, store.read(tag.content)) for tag in store.tags()] == [
        (2, TAG), (1, OTHER_TAG)]
    assert [os.path.basename(c.path) for c in store.comics] == ["a.cbz", "b.cbz", "d.cbz"]


@pytest.mark.parametrize("make, name", [(zip_file, "a.cbz"), (tar_file, "a.cbt"),
                                        (seven_file, "a.cb7")])
def test_removed_pages_keep_their_name_and_place(tmp_path, trash, store, make, name):  # noqa: F811
    path = make(tmp_path / name, [("1.jpg", P1), ("2.jpg", TAG), ("3.jpg", P2),
                                  ("ComicInfo.xml", XML), ("Thumbs.db", b"x")])
    treat(store, path)
    [comic] = store.comics
    assert comic.path == path and comic.result == str(tmp_path / "a.cbz")
    assert comic.signature == removed_tags.file_signature(comic.result)
    assert not comic.deleted and comic.flattened is (name != "a.cbz")
    assert pages_of(store, comic) == [(1, "2.jpg", TAG)]
    assert sorted(comic.names) == ["1.jpg", "2.jpg", "3.jpg", "ComicInfo.xml"]
    assert store.read(comic.comic_info) == XML


@pytest.mark.parametrize("make, name", [(zip_file, "a.cbz"), (tar_file, "a.cbt"),
                                        (seven_file, "a.cb7")])
@pytest.mark.parametrize("group", [False, True])
def test_everything_of_a_deleted_comic_is_kept(tmp_path, trash, store, make, name,  # noqa: F811
                                               group):
    members = [("1.jpg", TAG), ("2.png", OTHER_TAG), ("ComicInfo.xml", XML), ("Aaaa.nfo", b"Bb")]
    path = make(tmp_path / name, members)
    if group:
        kind = {"z": "CBZ", "t": "CBT", "7": "CB7"}[name[-1]]
        assert delete_if_only_tags(path, kind, TAGS, record=store.comic(path)).deleted
    else:
        assert treat(store, path, permanent=True).deleted
    [comic] = store.comics
    assert comic.deleted and comic.result is None and not os.path.exists(path)
    kept = {n: data for _position, n, data in pages_of(store, comic)}
    kept.update((n, store.read(content)) for n, content in comic.files)
    assert kept == dict(members)


def test_group_records_only_what_it_wrote(tmp_path, trash, store):  # noqa: F811
    path = zip_file(tmp_path / "a.cbz", [("1.jpg", P1), ("2.jpg", TAG), ("ComicInfo.xml", XML)])
    steps = CleaningSteps(TagIndex([TAG]))
    # Premier temps du groupe : la BD a d'autres pages, rien n'est encore retiré
    assert not delete_if_only_tags(path, "CBZ", TAGS, record=store.comic(path)).deleted
    assert store.comics == []

    def refused(*_args, **_options):
        raise OSError("refus")
    with pytest.raises(OSError):
        clean_cbz_pages(path, steps, None, refused, record=store.comic(path))
    assert store.comics == [] and store.tags() == []

    clean_cbz_pages(path, steps, lambda dims: (max(dims), {}), write_cbz,
                    record=store.comic(path))
    [comic] = store.comics
    assert pages_of(store, comic) == [(1, "2.jpg", TAG)] and comic.result == path
    assert store.read(comic.comic_info) == XML and comic.names == ("1.jpg", "2.jpg",
                                                                  "ComicInfo.xml")


def test_same_content_is_copied_once_and_goes_with_the_last_holder(tmp_path, trash,  # noqa: F811
                                                                   folder, store):
    for name in ("a.cbz", "b.cbz", "c.cbz"):
        treat(store, zip_file(tmp_path / name, [("1.jpg", P1), ("2.jpg", TAG)]))
    [kept] = folder.iterdir()
    assert len(list(kept.iterdir())) == 1
    summary, window = store.hold(), store.hold()
    summary()
    summary()       # fenêtre fermée puis détruite : compte pour une seule
    assert kept.exists() and store.tags()
    window()
    assert list(folder.iterdir()) == [] and store.comics == []


def test_nothing_is_written_when_nothing_is_removed(tmp_path, trash, folder, store):  # noqa: F811
    treat(store, zip_file(tmp_path / "a.cbz", [("1.jpg", P1), ("Thumbs.db", b"x")]))
    store.hold()()
    assert store.comics == [] and list(folder.iterdir()) == []


def test_impossible_copy_does_not_stop_the_removal(tmp_path, trash, store, monkeypatch):  # noqa: F811
    def full():
        raise OSError("plein")
    monkeypatch.setattr(removed_tags, "get_mosaicview_temp_dir", full)
    monkeypatch.setattr(removed_tags, "log_if_unexpected", lambda e: None)
    assert treat(store, zip_file(tmp_path / "a.cbz", [("1.jpg", P1), ("2.jpg", TAG)])).removed
    [tag] = store.tags()
    assert tag.count == 1 and tag.content is None
    with pytest.raises(OSError, match="plein"):
        store.read(tag.content)


def test_comic_without_a_store_keeps_nothing():
    comic = RemovedComic("a.cbz")
    comic.add_page(0, "1.jpg", TAG)
    comic.add_file("a.nfo", b"Aaaa")
    comic.set_comic_info(XML)
    comic.finish()
    assert comic.pages == comic.files == [] and comic.comic_info is None


def test_cleaning_asked_by_the_user_spares_a_folder_in_use(tmp_path, monkeypatch):
    monkeypatch.setattr(temp_files.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(temp_files, "_folders_in_use", set())
    store = RemovedTags()
    release = store.hold()
    content = store.keep(TAG)
    (tmp_path / "MosaicViewTemp" / "Aaaa.jpg").write_bytes(b"x")
    assert temp_files.cleanup_all_temp_files() == []
    assert store.read(content) == TAG
    assert not (tmp_path / "MosaicViewTemp" / "Aaaa.jpg").exists()
    temp_files.cleanup_all_temp_files(keep_logs=True)       # fermeture de l'application
    assert os.listdir(tmp_path / "MosaicViewTemp") == []
    release()
    assert not temp_files._folders_in_use


# ---------------------------------------------------------------------------
# Fenêtre
# ---------------------------------------------------------------------------

class _Signal:
    def __init__(self, on_emit):
        self.emit = on_emit


def test_worker_opens_the_wanted_page_before_the_thumbnails(store):
    done = []
    methods = load_methods(
        "removed_tags_qt.py", "_RemovedTagsWorker", {"run", "_show", "_open", "_log"},
        examine_page=lambda data, _size: SimpleNamespace(thumb=data), _THUMB_SIZE=(1, 1),
        _pil_to_qimage=lambda image: image, open_page_image=lambda data: data,
        exception_text=str, log_if_unexpected=lambda e: done.append("journal"))
    worker = methods()
    tags = [SimpleNamespace(image="a", content=store.keep(TAG)),
            SimpleNamespace(image="b", content="absent")]
    worker._removed_tags = store
    worker._to_show, worker._to_open = deque(tags), deque([tags[0].content, "absent"])
    worker._cancelled, worker._wake = threading.Event(), threading.Event()
    worker.thumb = _Signal(lambda image, _thumb: done.append(("vignette", image)))
    worker.opened = _Signal(lambda data: done.append(("ouvert", data == TAG)))
    worker.not_opened = _Signal(lambda reason: done.append(("refus", bool(reason))))
    worker._wake.wait = lambda _delay: worker._cancelled.set()
    worker.run()
    assert done == [("ouvert", True), "journal", ("refus", True), ("vignette", "a"), "journal"]


def test_viewer_turns_the_tags_without_looping():
    class Item:
        def __init__(self, digest):
            self.digest = digest

        def data(self, _role):
            return self.digest

    items = [Item("a"), Item("b")]
    asked = []
    window = load_methods(
        "removed_tags_qt.py", "_RemovedTagsWindow", {"_turn_page"}, _DIGEST_ROLE=None)()
    window._list = SimpleNamespace(
        items_by_digest=lambda: {i.digest: i for i in items}, row=items.index,
        item=lambda row: items[row] if 0 <= row < len(items) else None,
        setCurrentItem=lambda item: None)
    window._tags = {i.digest: SimpleNamespace(content=i.digest) for i in items}
    window._worker = SimpleNamespace(open_page=asked.append)
    window._viewed = "a"
    for step in (-1, 1, 1, -1):
        window._turn_page(step)
    assert asked == ["b", "a"] and window._viewed == "a"
