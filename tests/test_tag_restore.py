"""Réintégration d'un tag retiré par un lot (modules/qt/tag_restore.py) et sa
fenêtre (tag_restore_qt, sans Qt), dans de vraies archives CBZ, CBT et CB7.

- la page revient sous son nom et à sa place, octets, ComicInfo.xml et
  commentaire compris, quel que soit l'ordre où les tags sont remis ;
- une BD supprimée entièrement est refaite avec tout ce qu'elle contenait ;
- une BD modifiée, déplacée ou supprimée depuis le lot est refusée, et rien
  n'est jamais écrasé ;
- un refus, une erreur ou un arrêt laisse la BD intacte et le tag à remettre.
"""
import io
import os
import threading
import zipfile
from types import SimpleNamespace

import pytest
from PIL import Image

import ast_loader
from modules.qt import tag_restore
from modules.qt.archive_names import IMAGE_EXTS, natural_key
from modules.qt.comic_info import comic_info_with_pages_back, comic_info_without_pages
from modules.qt.page_tags import image_digest_of
from modules.qt.tag_restore import (ComicChangedError, NameTakenError, restore_tags,
                                    restored_path)
from test_page_tag_removal import (BATCH, OTHER_TAG, P1, P2, STORED, TAG, XML, dated, described,
                                   members_of, seven_file, tar_file, trash, zip_file)  # noqa: F401
from test_removed_tags import folder, store, treat  # noqa: F401

MAKERS = [(zip_file, "a.cbz"), (tar_file, "a.cbt"), (seven_file, "a.cb7")]


def restore(store, comic, *tags, **options):  # noqa: F811
    return restore_tags(store, comic, {image_digest_of(tag) for tag in tags},
                        BATCH["_flat_names"], zip_kwargs=STORED, **options)


def images_of(path):
    """Pages du CBZ dans l'ordre de lecture."""
    pages = [(n, d) for n, d in members_of(path) if os.path.splitext(n)[1].lower() in IMAGE_EXTS]
    return [data for _name, data in sorted(pages, key=lambda page: natural_key(page[0]))]


def content(path):
    with open(path, "rb") as f:
        return f.read()


@pytest.mark.parametrize("order", [(TAG, OTHER_TAG), (OTHER_TAG, TAG)])
def test_pages_come_back_with_their_name_place_and_description(tmp_path, trash, store,  # noqa: F811
                                                               order):
    members = [("Aaaa/", b""), ("Aaaa/1.jpg", P1), ("Aaaa/2.jpg", TAG), ("Aaaa/3.png", OTHER_TAG),
               ("Aaaa/4.jpg", P2), ("ComicInfo.xml", XML), ("notes.txt", b"Bbbb")]
    path = zip_file(tmp_path / "a.cbz", members, comment=b"Cccc")
    treat(store, path)
    [comic] = store.comics
    assert len(images_of(path)) == 2

    restore(store, comic, order[0])
    assert images_of(path) == [p for p in (P1, TAG, OTHER_TAG, P2) if p != order[1]]
    half = dict(members_of(path))["ComicInfo.xml"]
    assert b"<PageCount>3</PageCount>" in half
    assert [n for n, _type in described(half)] == [b"0", b"1", b"2"]
    assert [tag.count for tag in store.tags()] == [1] and store.comics == [comic]

    restore(store, comic, order[1])
    after = dict(members_of(path))
    info = after.pop("ComicInfo.xml")
    assert after == {n: d for n, d in members if n != "ComicInfo.xml"}
    assert described(info) == described(XML) and b"<PageCount>4</PageCount>" in info
    with zipfile.ZipFile(path) as zf:
        assert zf.comment == b"Cccc"
    assert store.comics == [] and store.tags() == []


@pytest.mark.parametrize("make, name", MAKERS[1:])
@pytest.mark.parametrize("folders", [("Aaaa", "Bbbb"), ("Aaaa", "Aaaa[2]")])
@pytest.mark.parametrize("order", [(TAG, OTHER_TAG), (OTHER_TAG, TAG)])
def test_page_finds_its_place_among_flattened_names(tmp_path, trash, store, make, name,  # noqa: F811
                                                    folders, order):
    one, two = folders
    path = make(tmp_path / name, [(f"{one}/001.jpg", P1), (f"{one}/002.jpg", TAG),
                                  (f"{two}/001.jpg", P2), (f"{two}/002.png", OTHER_TAG)])
    treat(store, path)
    [comic] = store.comics
    for tag in order:
        restore(store, comic, tag)
    assert images_of(comic.result) == [P1, TAG, P2, OTHER_TAG]
    assert not any("/" in n for n, _data in members_of(comic.result))


@pytest.mark.parametrize("make, name", MAKERS)
def test_several_tags_come_back_in_a_single_write(tmp_path, trash, store, monkeypatch,  # noqa: F811
                                                  make, name):
    """Une BD ne retrouve que ceux des tags demandés qu'elle avait perdus, en une
    seule écriture ; un refus n'en remet aucun."""
    path = make(tmp_path / name, [("1.jpg", TAG), ("2.jpg", P1), ("3.png", OTHER_TAG),
                                  ("4.jpg", TAG), ("5.jpg", P2), ("ComicInfo.xml", XML)])
    treat(store, path)
    [comic] = store.comics
    writes, write = [], tag_restore.write_cbz
    monkeypatch.setattr(tag_restore, "write_cbz",
                        lambda path, **options: writes.append(path) or write(path, **options))
    assert restore(store, comic, TAG, OTHER_TAG, P1) == 2
    assert len(writes) == 1
    assert images_of(comic.result) == [TAG, P1, OTHER_TAG, TAG, P2]
    assert store.comics == [] and store.tags() == []

    other = make(tmp_path / ("b" + name), [("1.jpg", P1), ("2.jpg", TAG)])
    treat(store, other)
    [comic] = store.comics
    assert restore(store, comic, TAG, OTHER_TAG) == 1
    assert len(writes) == 2 and images_of(comic.result) == [P1, TAG]


def test_refusal_puts_none_of_the_tags_back(tmp_path, trash, store):  # noqa: F811
    path = zip_file(tmp_path / "a.cbz", [("A.jpg", P1), ("a.jpg", TAG), ("b.png", OTHER_TAG)])
    treat(store, path)
    before = content(path)
    with pytest.raises(NameTakenError):
        restore(store, store.comics[0], TAG, OTHER_TAG)
    assert content(path) == before and len(store.tags()) == 2


def test_first_page_comes_back_first_in_a_flattened_comic(tmp_path, trash, store):  # noqa: F811
    path = tar_file(tmp_path / "a.cbt", [("001.jpg", TAG), ("002.jpg", P1), ("003.jpg", P2)])
    treat(store, path)
    restore(store, store.comics[0], TAG)
    assert images_of(tmp_path / "a.cbz") == [TAG, P1, P2]


def test_every_copy_and_version_comes_back_with_its_own_bytes(tmp_path, trash, store):  # noqa: F811
    members = [("1.jpg", TAG), ("2.jpg", P1), ("3.jpg", dated(TAG)), ("4.jpg", TAG)]
    path = zip_file(tmp_path / "a.cbz", members)
    treat(store, path)
    restore(store, store.comics[0], dated(TAG))
    assert dict(members_of(path)) == dict(members)


def test_untouched_comic_info_stays_untouched(tmp_path, trash, store):  # noqa: F811
    """Un TIFF de plusieurs pages décale les numéros : le lot n'a pas touché à
    ComicInfo.xml, la réintégration non plus."""
    out = io.BytesIO()
    Image.new("RGB", (60, 90), "red").save(out, "TIFF", save_all=True,
                                           append_images=[Image.new("RGB", (60, 90), "blue")])
    members = [("1.tif", out.getvalue()), ("2.jpg", TAG), ("3.jpg", P2), ("ComicInfo.xml", XML)]
    path = zip_file(tmp_path / "a.cbz", members)
    treat(store, path)
    assert dict(members_of(path))["ComicInfo.xml"] == XML
    restore(store, store.comics[0], TAG)
    assert dict(members_of(path)) == dict(members)


@pytest.mark.parametrize("make, name", MAKERS)
def test_deleted_comic_is_made_again_whole(tmp_path, trash, store, make, name):  # noqa: F811
    members = [("1.jpg", TAG), ("2.png", OTHER_TAG), ("ComicInfo.xml", XML), ("Aaaa.nfo", b"Bb")]
    path = make(tmp_path / name, members)
    assert treat(store, path, permanent=True).deleted
    [comic] = store.comics
    assert restored_path(comic) == str(tmp_path / "a.cbz")
    restore(store, comic, TAG)
    assert os.listdir(tmp_path) == ["a.cbz"]
    assert dict(members_of(tmp_path / "a.cbz")) == dict(members)
    assert store.comics == [] and store.tags() == []


def test_deleted_comic_never_replaces_a_file(tmp_path, trash, store):  # noqa: F811
    path = tar_file(tmp_path / "a.cbt", [("1.jpg", TAG)])
    treat(store, path, permanent=True)
    (tmp_path / "a.cbz").write_bytes(b"Aaaa")
    with pytest.raises(NameTakenError) as refused:
        restore(store, store.comics[0], TAG)
    assert refused.value.name == "a.cbz"
    assert content(tmp_path / "a.cbz") == b"Aaaa" and len(store.comics) == 1


def test_deleted_comic_whose_folder_is_gone_is_refused(tmp_path, trash, store):  # noqa: F811
    (tmp_path / "Aaaa").mkdir()
    treat(store, zip_file(tmp_path / "Aaaa" / "a.cbz", [("1.jpg", TAG)]), permanent=True)
    (tmp_path / "Aaaa").rmdir()
    with pytest.raises(ComicChangedError):
        restore(store, store.comics[0], TAG)
    assert os.listdir(tmp_path) == [] and len(store.comics) == 1


@pytest.mark.parametrize("change", ["modifiée", "renommée"])
def test_comic_changed_since_is_refused(tmp_path, trash, store, change):  # noqa: F811
    path = zip_file(tmp_path / "a.cbz", [("1.jpg", P1), ("2.jpg", TAG)])
    treat(store, path)
    if change == "modifiée":
        zip_file(path, [("1.jpg", P1), ("3.jpg", P2), ("4.jpg", P2)])
    else:
        os.rename(path, tmp_path / "b.cbz")
    before = {n: content(tmp_path / n) for n in os.listdir(tmp_path)}
    with pytest.raises(ComicChangedError):
        restore(store, store.comics[0], TAG)
    assert {n: content(tmp_path / n) for n in os.listdir(tmp_path)} == before
    assert len(store.comics) == 1


def test_page_never_replaces_another(tmp_path, trash, store):  # noqa: F811
    path = zip_file(tmp_path / "a.cbz", [("A.jpg", P1), ("a.jpg", TAG)])
    treat(store, path)
    before = content(path)
    with pytest.raises(NameTakenError) as refused:
        restore(store, store.comics[0], TAG)
    assert refused.value.name == "a.jpg" and content(path) == before


@pytest.mark.parametrize("deleted", [False, True])
def test_stop_or_unreadable_copy_leaves_everything_as_it_was(tmp_path, trash, folder,  # noqa: F811
                                                             store, deleted):  # noqa: F811
    path = zip_file(tmp_path / "a.cbz", [("2.jpg", TAG)] + ([] if deleted else [("1.jpg", P1)]))
    treat(store, path, permanent=True)
    [comic] = store.comics

    class Stopped(BaseException):
        pass

    def stop():
        raise Stopped()

    def state():
        return {n: content(tmp_path / n) for n in os.listdir(tmp_path)}
    before = state()
    with pytest.raises(Stopped):
        restore(store, comic, TAG, before_write=stop)
    assert state() == before and store.comics == [comic] and comic.pages
    [kept] = folder.iterdir()
    for file in kept.iterdir():
        file.unlink()
    with pytest.raises(OSError):
        restore(store, comic, TAG)
    assert state() == before and store.comics == [comic] and comic.pages


def test_description_of_the_pages_is_the_inverse_of_their_removal():
    without = comic_info_without_pages(XML, {1, 2}, 2)
    back = comic_info_with_pages_back(without, XML, {1: 1, 2: 2}, 4)
    assert described(back) == described(XML) and b"<PageCount>4</PageCount>" in back
    # Sans ComicInfo.xml d'origine : les pages restantes gardent leur page
    alone = comic_info_with_pages_back(without, None, {0: None}, 3)
    assert described(alone) == [(b"1", b"FrontCover"), (b"2", b"BackCover")]
    assert comic_info_with_pages_back(without, XML, {}, 2) == without
    assert comic_info_with_pages_back(b"<ComicInfo", XML, {0: 0}, 1) == b"<ComicInfo"


def test_comics_of_a_tag_are_listed_in_reading_order(tmp_path, trash, store):  # noqa: F811
    for name in ("a10.cbz", "a2.cbz"):
        treat(store, zip_file(tmp_path / name, [("1.jpg", P1), ("2.jpg", TAG)]))
    treat(store, zip_file(tmp_path / "a1.cbz", [("1.jpg", P1), ("2.png", OTHER_TAG)]))
    treat(store, zip_file(tmp_path / "a3.cbz", [("1.jpg", P1), ("2.png", OTHER_TAG),
                                                ("3.jpg", TAG)]))

    def listed(*tags):
        return [os.path.basename(c.path)
                for c in store.comics_with({image_digest_of(tag) for tag in tags})]
    assert listed(TAG) == ["a2.cbz", "a3.cbz", "a10.cbz"]
    # Plusieurs tags : chaque BD une seule fois
    assert listed(TAG, OTHER_TAG) == ["a1.cbz", "a2.cbz", "a3.cbz", "a10.cbz"]


# ---------------------------------------------------------------------------
# Fenêtres
# ---------------------------------------------------------------------------

def test_names_shown_tell_apart_comics_of_the_same_name():
    shown = ast_loader.load("tag_restore_qt.py", {"_shown_names"}, os=os)["_shown_names"]
    root = os.path.join("C:" + os.sep, "Aaaa")
    one, two = os.path.join("Bbbb", "1.cbz"), os.path.join("Cccc", "1.cbz")
    assert shown([os.path.join(root, one), os.path.join(root, two)]) == [one, two]
    assert shown([os.path.join(root, one)]) == ["1.cbz"]
    assert shown([]) == []
    apart = [os.path.join("C:" + os.sep, "1.cbz"), os.path.join("D:" + os.sep, "1.cbz")]
    assert shown(apart) == apart


@pytest.mark.parametrize("stopped", [False, True])
def test_worker_goes_on_after_a_refusal_and_always_lets_go(stopped):
    done = []

    class Stopped(BaseException):
        pass

    refusal = OSError("refus")

    def fake_restore(_store, comic, _images, _flat, *, zip_kwargs, before_write):
        if comic == "a":
            raise refusal
        if stopped:
            worker.stop()
        before_write()
        done.append(comic)
        return 2
    worker = ast_loader.load_methods(
        "tag_restore_qt.py", "_RestoreWorker", {"run", "stop", "_check_stop"},
        restore_tags=fake_restore, _RestoreStopped=Stopped, _flat_names=None,
        log_if_unexpected=lambda e: done.append("journal"))()
    worker._jobs = [(0, "a"), (2, "b"), (3, "c")]
    worker._removed_tags, worker._images, worker._zip_kwargs = None, {"x"}, {}
    worker._claims = SimpleNamespace(finish=lambda: done.append("réservation"))
    worker._let_go = lambda: done.append("lâché")
    worker._cancelled = threading.Event()
    worker.started_one = SimpleNamespace(emit=lambda *_args: None)
    worker.treated = SimpleNamespace(emit=lambda *result: done.append(result))
    worker.done = SimpleNamespace(emit=lambda: done.append("fin"))
    worker.run()
    treated = [] if stopped else ["b", (2, 2, None), "c", (3, 2, None)]
    assert done == ["journal", (0, 0, refusal)] + treated + ["réservation", "lâché", "fin"]


def test_tag_put_back_everywhere_leaves_the_window():
    removed, closed = [], []
    window = ast_loader.load_methods("removed_tags_qt.py", "_RemovedTagsWindow",
                                     {"_on_restored"})()
    left = [SimpleNamespace(image="b", count=1)]
    window._removed_tags = SimpleNamespace(tags=lambda: left)
    window._tags = {"a": None, "b": None}
    window._viewed, window._viewer = "a", SimpleNamespace(close=lambda: closed.append(1))
    window._list = SimpleNamespace(remove=removed.append)
    window._retranslate = lambda: closed.append("textes")
    window._on_restored()
    assert removed == ["a"] and window._tags == {"b": left[0]} and closed == [1, "textes"]


@pytest.mark.parametrize("tags, chosen, enabled, button, tip", [
    ("ab", "", False, "restore_button", "select_tag"),
    ("ab", "a", True, "restore_button", ""),
    ("ab", "ab", True, "restore_button_many", ""),
    ("", "", False, "restore_button", "")])
def test_button_follows_the_selected_tags(tags, chosen, enabled, button, tip):
    shown = {}
    window = ast_loader.load_methods(
        "removed_tags_qt.py", "_RemovedTagsWindow", {"_show_selection", "_restore_text"},
        _=lambda key, **params: key.rpartition(".")[2] + "".join(f" {v}" for v in params.values()),
        _explain_button=lambda _tip, _button, text: shown.update(tip=text))()
    window._tags = dict.fromkeys(tags)
    window._list = SimpleNamespace(selectedItems=lambda: list(chosen))
    window._count = SimpleNamespace(setText=lambda text: shown.update(count=text))
    window._restore_btn = SimpleNamespace(setText=lambda text: shown.update(button=text),
                                          setEnabled=lambda on: shown.update(enabled=on))
    window._tip = None
    window._show_selection()
    assert shown == {"count": f"selected_count {len(chosen)}", "button": button,
                     "enabled": enabled, "tip": tip}
