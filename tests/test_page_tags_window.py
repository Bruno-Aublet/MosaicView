"""Fenêtre « Tags à supprimer » (page_tags_qt), sans Qt : page choisie par
l'utilisateur enregistrée aussitôt et montrée sélectionnée, tags importés et
pages unies seulement proposés, changement de page dans la visionneuse ;
recherche des tags dans la BD ouverte et leur suppression après confirmation."""
from types import SimpleNamespace

import pytest

from modules.qt.undo_redo import entry_key
from tests.ast_loader import load, load_methods

ROLE = "digest"


class FakeItem:
    def __init__(self, digest):
        self.digest = digest

    def data(self, _role):
        return self.digest


class FakeList:
    def __init__(self, digests=()):
        self.items = [FakeItem(d) for d in digests]
        self.revealed = []
        self.current = None

    def items_by_digest(self):
        return {item.digest: item for item in self.items}

    def row(self, item):
        return self.items.index(item)

    def setCurrentItem(self, item):
        self.current = item.digest

    def reveal(self, item):
        self.revealed.append(item.digest)


@pytest.fixture
def window():
    changed = []
    methods = load_methods(
        "page_tags_qt.py", "_PageTagsWindow",
        ["_on_candidate", "_turn_page", "_open_page"],
        _DIGEST_ROLE=ROLE, _thumb_icon=lambda image: image,
        tags_signal=SimpleNamespace(changed=SimpleNamespace(emit=lambda: changed.append(1))))
    win = SimpleNamespace(
        _examining=1, _known_count=0, _add_failed=False, _tags={}, _pages={},
        _stored_list=FakeList(), _pending_list=FakeList(), _viewer=None, _viewed=None,
        proposed=[], errors=[], read=[], changed=changed, disk_full=False)

    def store(candidate, _icon):
        if win.disk_full:
            raise OSError("disk full")
        item = FakeItem(candidate.digest)
        win._stored_list.items.insert(0, item)
        win._tags[candidate.digest] = candidate
        win._pages[candidate.digest] = candidate.page
        return item

    win._store = store
    win._propose = lambda candidate, _image: win.proposed.append(candidate.digest)
    win._show_add_error = win.errors.append
    win._refresh_summary = lambda: None
    win._raise_viewer = lambda: None
    win._read_page = lambda _tag_list, digest: win.read.append(digest)
    for name in ("_on_candidate", "_turn_page", "_open_page"):
        setattr(win, name, getattr(methods, name).__get__(win))
    return win


def candidate(digest, imported=False, uniform=False, image=None):
    return SimpleNamespace(digest=digest, imported=imported,
                           page=SimpleNamespace(uniform=uniform, image=image or digest))


def test_chosen_page_is_saved_at_once_and_shown_selected(window):
    window._on_candidate(candidate("a"), None)
    assert "a" in window._tags and window.changed
    assert window._stored_list.revealed == ["a"] and not window.proposed


def test_already_saved_page_is_shown_selected(window):
    window._on_candidate(candidate("a"), None)
    window._on_candidate(candidate("a"), None)
    assert window._known_count == 1 and window._stored_list.revealed == ["a", "a"]
    assert len(window._stored_list.items) == 1


def test_other_version_of_a_saved_tag_shows_it_and_a_damaged_tag_is_replaced(window):
    window._on_candidate(candidate("a"), None)
    window._on_candidate(candidate("b", image="a"), None)
    assert window._known_count == 1 and window._stored_list.revealed == ["a", "a"]
    assert list(window._tags) == ["a"]
    window._pages["a"] = None
    window._on_candidate(candidate("a"), None)
    assert window._known_count == 1 and window._pages["a"].image == "a"


def test_imported_tags_and_uniform_pages_wait_for_the_user(window):
    window._on_candidate(candidate("a", imported=True), None)
    window._on_candidate(candidate("b", uniform=True), None)
    assert window.proposed == ["a", "b"] and not window._tags and not window.changed


def test_failed_save_keeps_every_page_and_says_it_once(window):
    window.disk_full = True
    window._on_candidate(candidate("a"), None)
    window._on_candidate(candidate("b"), None)
    assert window.proposed == ["a", "b"] and len(window.errors) == 1


def test_pages_turn_without_looping_and_skip_damaged_tags(window):
    tags = window._stored_list = FakeList("abcd")
    window._pages = {"a": 1, "b": None, "c": 1, "d": 1}
    window._open_page(tags, tags.items[0])
    window._turn_page(-1)
    assert window.read == ["a"]
    window._turn_page(1)
    assert window.read == ["a", "c"] and tags.current == "c"
    window._turn_page(1)
    window._turn_page(1)
    assert window.read == ["a", "c", "d"]


@pytest.mark.parametrize("step, expected", [(1, "c"), (-1, "a")])
def test_page_removed_while_shown(window, step, expected):
    tags = window._stored_list = FakeList("abc")
    window._pages = dict.fromkeys("abc", 1)
    window._open_page(tags, tags.items[1])
    del tags.items[1]
    window._turn_page(step)
    assert window.read == ["b", expected]


# ── Archives → Rechercher les tags dans cette BD ─────────────────────────────

class Comic:
    """BD ouverte dont les pages de contenu TAG sont des tags enregistrés."""
    def __init__(self, *contents, stored=True):
        self.pages = [{"orig_name": f"Aaaa/{i}.jpg", "bytes": c}
                      for i, c in enumerate(contents)]
        self.selected_indices = {0}
        self.busy = False
        self.shown = []
        self.answer = None
        comic = self

        class Dialog:
            def __init__(self, kind, _panel, *args):
                comic.shown.append((kind, args[-1]))

            def show_nonmodal(self):
                pass

            def ask_async(self, on_result):
                keys = [entry_key(entry) for entry in comic.shown[-1][1]]
                comic.answer = lambda yes, unchecked=(): on_result(
                    {key for i, key in enumerate(keys) if i not in unchecked} if yes else set())

        def delete_pages(state, pages, *_callbacks):
            state.pages = [p for p in state.pages if not any(p is q for q in pages)]

        find = load(
            "page_tags_qt.py", {"find_tags_in_comic"},
            _=lambda key, **params: (key, params),
            list_tags=lambda: ["tag"] if stored else [],
            page_entries=lambda state: state.pages,
            entries_that_are_tags=lambda pages: [p for p in pages if p["bytes"] == TAG],
            entry_key=entry_key, delete_pages=delete_pages,
            ErrorDialog=lambda *a: Dialog("error", *a),
            InfoDialog=lambda *a: Dialog("info", *a),
            _FoundTagsDialog=lambda *a: Dialog("question", *a))["find_tags_in_comic"]
        find(None, self, None, None, None)

    def operation_running(self):
        return self.busy

    def contents(self):
        return [p["bytes"] for p in self.pages]


TAG = b"tag"


def test_tags_found_in_the_comic_are_removed_only_after_yes():
    comic = Comic(b"1", TAG, b"2", TAG)
    [(kind, entries)] = comic.shown
    assert kind == "question" and [e["orig_name"] for e in entries] == ["Aaaa/1.jpg", "Aaaa/3.jpg"]
    comic.answer(False)
    assert comic.contents() == [b"1", TAG, b"2", TAG] and comic.selected_indices
    comic.answer(True)
    assert comic.contents() == [b"1", b"2"] and not comic.selected_indices


def test_every_tag_found_is_shown_before_being_removed():
    comic = Comic(*[TAG] * 8, b"1")
    [(_kind, entries)] = comic.shown
    assert len(entries) == 8
    comic.answer(True)
    assert comic.contents() == [b"1"]


def test_unchecked_tag_stays_in_the_comic():
    comic = Comic(TAG, b"1", TAG, TAG)
    comic.pages[2]["orig_name"] = "kept.jpg"
    comic.answer(True, unchecked=[1])
    assert [p["orig_name"] for p in comic.pages] == ["Aaaa/1.jpg", "kept.jpg"]


def found_dialog(*checked):
    methods = load_methods("page_tags_qt.py", "_FoundTagsDialog", ["_chosen_keys", "_turn_page"],
                           Qt=SimpleNamespace(Checked=True))
    items = [SimpleNamespace(checkState=lambda c=c: c) for c in checked]
    dialog = SimpleNamespace(
        _keys=list(range(len(checked))), _data=list(checked),
        _viewed=0, opened=[],
        _list=SimpleNamespace(item=items.__getitem__, setCurrentRow=lambda _row: None))

    def open_page(row):
        dialog._viewed = row
        dialog.opened.append(row)

    dialog._open_page = open_page
    for name in ("_chosen_keys", "_turn_page"):
        setattr(dialog, name, getattr(methods, name).__get__(dialog))
    return dialog


def test_only_checked_tags_are_chosen():
    assert found_dialog(True, False, True)._chosen_keys() == {0, 2}
    assert found_dialog(True)._chosen_keys() == {0}
    assert found_dialog(False)._chosen_keys() == set()


def test_found_tags_turn_without_looping():
    dialog = found_dialog(True, False, True)
    for step in (-1, 1, 1, 1, -1):
        dialog._turn_page(step)
    assert dialog.opened == [1, 2, 1]


def test_no_tag_found_or_none_saved_only_says_so():
    assert [kind for kind, _text in Comic(b"1").shown] == ["info"]
    assert [kind for kind, _text in Comic(TAG, stored=False).shown] == ["error"]


def test_comic_changed_before_the_answer_loses_only_the_announced_tags():
    comic = Comic(TAG, TAG, b"1")
    comic.pages[0]["bytes"] = b"edited"
    comic.pages.append({"orig_name": "new.jpg", "bytes": TAG})
    comic.answer(True)
    assert comic.contents() == [b"edited", b"1", TAG]


def test_nothing_is_removed_while_an_operation_runs():
    comic = Comic(TAG, b"1")
    comic.busy = True
    comic.answer(True)
    assert comic.contents() == [TAG, b"1"] and comic.selected_indices
