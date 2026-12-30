"""Fenêtre « Tags à supprimer » (page_tags_qt), sans Qt : page choisie par
l'utilisateur enregistrée aussitôt et montrée sélectionnée, tags importés et
pages unies seulement proposés, page proposée examinée avant le chargement des
tags, changement de page dans la visionneuse ; recherche des tags dans la BD
ouverte et leur suppression après confirmation."""
import threading
from collections import deque, namedtuple
from itertools import groupby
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

    def setIcon(self, icon):
        self.icon = icon

    def setSelected(self, selected):
        self.selected = selected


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

    def add(self, digest, _image, first=False):
        self.items.insert(0 if first else len(self.items), FakeItem(digest))
        return self.items_by_digest()[digest]

    def remove(self, digest):
        self.items.remove(self.items_by_digest()[digest])

    def clearSelection(self):
        for item in self.items:
            item.selected = False

    def reveal(self, item):
        self.revealed.append(item.digest)


WINDOW_METHODS = ["_on_candidate", "_on_indexed", "_on_stored", "_on_damaged", "_turn_page",
                  "_open_page", "offer", "_import", "_undo_import", "_on_found",
                  "_count_examined", "_on_refused", "_add_checked", "_on_added", "_on_add_done",
                  "_show_new_tag", "_forget_candidates", "_drop_candidates"]


@pytest.fixture
def window():
    changed = []
    methods = load_methods(
        "page_tags_qt.py", "_PageTagsWindow", WINDOW_METHODS,
        _DIGEST_ROLE=ROLE, _thumb_icon=lambda image: image, QIcon=lambda: None,
        TAGS_EXT=".mvtags",
        tags_signal=SimpleNamespace(changed=SimpleNamespace(emit=lambda: changed.append(1))))
    win = SimpleNamespace(
        _examining=1, _known_count=0, _add_failed=False, _tags={}, _pages={}, _images={},
        _stored_list=FakeList(), _pending_list=FakeList(), _viewer=None, _viewed=None,
        proposed=[], errors=[], read=[], changed=changed, disk_full=False,
        _candidates={}, _refused=[], _import_total=0, _import_left=0, _imported=[],
        _before_import=(0, 0), _adding=None, _last_added=None, sent=[],
        _update_buttons=lambda: None)
    win._worker = SimpleNamespace(
        examine=lambda source: win.sent.append(source.name),
        import_tags=lambda source, _cancelled: win.sent.append(source.name),
        add_tags=lambda candidates, _cancelled: win.sent.append([c.digest for c in candidates]))
    # Texte jamais affiché : l'horloge n'avance pas
    text = load("page_tags_qt.py", {"_TaskText", "_TEXT_DELAY"}, _=None, threading=threading,
                time=SimpleNamespace(monotonic=lambda: 0), show_canvas_text=None,
                hide_canvas_text=lambda *_args: None)["_TaskText"]
    win._import_text = text(win, "key", lambda: win._undo_import())
    win._add_text = text(win, "key")

    def store(candidate, _icon):
        if win.disk_full:
            raise OSError("disk full")
        item = FakeItem(candidate.digest)
        win._stored_list.items.insert(0, item)
        win._tags[candidate.digest] = candidate
        win._pages[candidate.digest] = candidate.page
        win._images[candidate.digest] = candidate.page.image
        return item

    win._store = store
    win._show_stored_text = lambda _item: None

    def propose(candidate, image):
        win.proposed.append(candidate.digest)
        win._candidates[candidate.digest] = candidate
        win._pending_list.add(candidate.digest, image)
        if candidate.origin is not None:
            win._imported.append(candidate.digest)

    win._propose = propose
    win._show_add_error = win.errors.append
    win._refresh_summary = lambda: None
    win._raise_viewer = lambda: None
    win._read_page = lambda _tag_list, digest: win.read.append(digest)
    for name in WINDOW_METHODS:
        setattr(win, name, getattr(methods, name).__get__(win))
    return win


ShownPage = namedtuple("ShownPage", "uniform image thumb", defaults=(None,))


def candidate(digest, cancelled=None, uniform=False, image=None):
    """cancelled : Event de l'import dont vient la page, None pour une page
    choisie par l'utilisateur."""
    return SimpleNamespace(digest=digest,
                           origin=cancelled and SimpleNamespace(cancelled=cancelled),
                           page=ShownPage(uniform, image or digest))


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
    window._on_stored(window._tags["a"], None, None)
    window._on_candidate(candidate("a"), None)
    assert window._known_count == 1 and window._pages["a"].image == "a"


def test_page_is_compared_with_tags_not_shown_yet(window):
    tag = window._tags["a"] = SimpleNamespace(digest="a")
    window._on_indexed(tag, "image")
    window._on_candidate(candidate("b", image="image"), None)
    assert window._known_count == 1 and list(window._tags) == ["a"]
    # Tag supprimé pendant sa lecture : il ne reconnaît plus rien
    window._tags.clear()
    window._images.clear()
    window._on_indexed(tag, "image")
    window._on_candidate(candidate("b", image="image"), None)
    assert window._known_count == 1 and list(window._tags) == ["b"]


def test_tag_found_damaged_after_being_shown_recognizes_nothing(window):
    tag = window._tags["a"] = SimpleNamespace(digest="a")
    window._on_stored(tag, SimpleNamespace(image="a"), "thumb")
    window._on_damaged(tag)
    assert window._pages == {"a": None} and not window._images
    window._on_candidate(candidate("a"), None)
    assert window._known_count == 0 and window._pages["a"].image == "a"
    # Vérification de l'ancien fichier, finie après son remplacement
    window._on_damaged(tag)
    assert window._pages["a"].image == "a"


# ── ordre de travail du worker ───────────────────────────────────────────────

Page = namedtuple("Page", "image thumb")
Source = namedtuple("Source", "name data path", defaults=(None,))


def worker_events(tags, *sources, thumbs=(), files=None, prepare=lambda worker, events: None):
    """Signaux émis, dans l'ordre, par un worker qui charge `tags` (None : tag
    abîmé) et examine `sources`. Le contenu « x1 » a pour image « x ». thumbs :
    image des tags dont la vignette est gardée ; chaque vignette gardée ou
    supprimée par le worker est notée aussi. files : contenus des fichiers de
    tags, None pour une page qui ne se lit pas ; prepare(worker, events) :
    travaux ajoutés avant le départ."""
    events = []
    thumbs = dict(thumbs)

    def read_tags_file(path):
        for data in files[path]:
            yield len(files[path]), path, lambda d=data: d

    def read_proposed_pages(path, pages):
        for position, _digest in pages:
            if files[path][position] is None:
                raise ValueError("changed")
            yield files[path][position]

    def read_tag(tag):
        if tags[tag] is None:
            raise ValueError("damaged")
        return tags[tag]

    cls = load_methods(
        "page_tags_qt.py", "_TagWorker",
        ["__init__", "load", "examine", "stop", "_add", "run", "_index_tags", "_load",
         "_save_thumb", "_verify", "_examine", "import_tags", "_import_tags", "add_tags",
         "_add_tags", "_contents"],
        _FINISHED=object(), pack_thumb=lambda page: page, unpack_thumb=lambda page: page,
        groupby=groupby, _Origin=namedtuple("_Origin", "path position cancelled"),
        read_tags_file=read_tags_file, read_proposed_pages=read_proposed_pages,
        add_tag=lambda data, _ext: f"tag {data}",
        saved_page=lambda tag, _size: Page(thumbs[tag], None) if tag in thumbs else None,
        saved_image_digest=thumbs.get,
        save_thumb=lambda tag, _page: events.append(("thumb kept", tag)),
        delete_thumb=lambda tag: events.append(("thumb deleted", tag)),
        threading=threading, deque=deque, _THUMB_SIZE=(1, 1),
        read_tag=read_tag, read_image_file=None, image_digest_of=lambda data: data[0],
        examine_page=lambda data, _size: Page(data[0], None), digest_of=lambda data: data,
        log_if_unexpected=lambda _e: None, _pil_to_qimage=lambda thumb: thumb,
        _Candidate=lambda digest, *_others: digest)
    worker = cls()
    for name in ("indexed", "stored", "damaged", "candidate", "refused", "found", "added",
                 "add_done"):
        setattr(worker, name, SimpleNamespace(
            emit=lambda first, *_others, n=name: events.append((n, first))))
    worker.load(list(tags))
    for source in sources:
        worker.examine(source)
    prepare(worker, events)
    # Plus rien à faire : le worker se met en attente, le test l'arrête
    worker._wake.wait = lambda _timeout: worker.stop()
    worker.run()
    return events


def test_added_page_does_not_wait_for_the_saved_tags():
    events = worker_events({"t1": "a1", "t2": None, "t3": "c1"}, Source("new", "n1"))
    assert events == [("indexed", "t1"), ("indexed", "t3"), ("candidate", "n1"),
                      ("thumb kept", "t1"), ("stored", "t1"), ("stored", "t2"),
                      ("thumb kept", "t3"), ("stored", "t3")]


def test_tag_of_an_already_saved_page_is_loaded_first_and_only_once():
    events = worker_events({"t1": "a1", "t2": "b1"}, Source("again", "b2"), Source("again", "b2"))
    assert events == [("indexed", "t1"), ("indexed", "t2"), ("thumb kept", "t2"), ("stored", "t2"),
                      ("candidate", "b2"), ("candidate", "b2"),
                      ("thumb kept", "t1"), ("stored", "t1")]


def test_tags_with_a_kept_thumbnail_are_all_shown_before_being_verified():
    events = worker_events({"t1": None, "t2": "b1", "t3": "c1"}, thumbs={"t1": "a", "t3": "c"})
    assert events == [("stored", "t1"), ("thumb kept", "t2"), ("stored", "t2"), ("stored", "t3"),
                      ("thumb deleted", "t1"), ("damaged", "t1")]


def test_damaged_tag_is_known_as_such_before_the_page_that_replaces_it():
    events = worker_events({"t1": "a1", "t2": None}, Source("again", "b1"),
                           thumbs={"t1": "a", "t2": "b"})
    assert events == [("indexed", "t1"), ("indexed", "t2"), ("stored", "t2"),
                      ("thumb deleted", "t2"), ("damaged", "t2"), ("candidate", "b1"),
                      ("stored", "t1")]


def test_tags_are_only_loaded_when_no_page_is_added():
    events = worker_events({"t1": "a1", "t2": "b1"}, thumbs={"t1": "a", "t2": "b"})
    assert events == [("stored", "t1"), ("stored", "t2")]


def test_page_added_during_a_long_import_passes_between_two_of_its_pages():
    def prepare(worker, events):
        def on_candidate(digest, *_others):
            events.append(("candidate", digest))
            if digest == "a1":
                worker.examine(Source("new", "n1"))
        worker.candidate.emit = on_candidate
        worker.import_tags(Source("f", None, "f"), threading.Event())

    assert worker_events({}, files={"f": ["a1", "b1"]}, prepare=prepare) == [
        ("found", 2), ("candidate", "a1"), ("candidate", "n1"), ("candidate", "b1")]


def test_cancelled_import_stops_and_the_next_file_is_still_read():
    def prepare(worker, events):
        cancelled = threading.Event()

        def on_candidate(digest, *_others):
            events.append(("candidate", digest))
            cancelled.set()
        worker.candidate.emit = on_candidate
        worker.import_tags(Source("f", None, "f"), cancelled)
        worker.import_tags(Source("g", None, "g"), threading.Event())

    assert worker_events({}, files={"f": ["a1", "b1"], "g": ["c1"]}, prepare=prepare) == [
        ("found", 2), ("candidate", "a1"), ("found", 1), ("candidate", "c1")]


def test_tags_file_without_a_page_and_unreadable_page_are_refused():
    def prepare(worker, _events):
        for name in ("empty", "f"):
            worker.import_tags(Source(name, None, name), threading.Event())

    assert worker_events({}, files={"empty": [], "f": [None, "b1"]}, prepare=prepare) == [
        ("refused", "empty"), ("found", 2), ("refused", "f"), ("candidate", "b1")]


Accepted = namedtuple("Accepted", "digest data page origin")


def accepted(digest, path=None, position=0):
    return Accepted(digest, digest if path is None else None,
                    SimpleNamespace(ext=".jpg", thumb=None),
                    path and SimpleNamespace(path=path, position=position))


def test_accepted_pages_are_read_again_in_their_file_until_an_error():
    pages = [accepted("u1"), accepted("a1", "f", 1), accepted("b1", "f", 0),
             accepted("c1", "f", 2), accepted("d1")]

    def prepare(worker, _events):
        worker.add_tags(pages, threading.Event())

    events = worker_events({}, files={"f": ["b1", "a1", None]}, prepare=prepare)
    assert [value for name, value in events if name == "thumb kept"] == [
        "tag u1", "tag a1", "tag b1"]
    assert [value for name, value in events if name == "added"] == pages[:3]
    name, error = events[-1]
    assert name == "add_done" and isinstance(error, ValueError)


def test_cancelled_addition_keeps_what_is_done():
    def prepare(worker, events):
        cancelled = threading.Event()

        def on_added(page, *_others):
            events.append(("added", page.digest))
            cancelled.set()
        worker.added.emit = on_added
        worker.add_tags([accepted("a1"), accepted("b1")], cancelled)

    assert worker_events({}, prepare=prepare) == [
        ("thumb kept", "tag a1"), ("added", "a1"), ("add_done", None)]


def start_import(window, pages):
    """Import d'un fichier de `pages` pages, dans une fenêtre sans travail en
    cours ; rend son Event."""
    window._examining = 0
    window.offer([Source("f", None, "f.mvtags")])
    cancelled = window._import_text.cancelled
    window._on_found(pages, cancelled)
    return cancelled


def test_cancelled_import_leaves_only_the_pages_proposed_before(window):
    window._on_candidate(candidate("u", uniform=True), None)
    window._known_count = 1
    cancelled = start_import(window, 4)
    window._on_candidate(candidate("a", cancelled), None)
    window._on_refused("f", cancelled, 1)
    assert window._import_left == 2 and list(window._candidates) == ["u", "a"]
    window._import_text.cancel()
    # Signaux encore en route au moment du clic
    window._on_candidate(candidate("b", cancelled), None)
    window._on_refused("f", cancelled, 1)
    assert list(window._candidates) == ["u"] and list(window._pending_list.items_by_digest()) == ["u"]
    assert (window._import_left, window._known_count, window._refused) == (0, 1, [])
    assert not start_import(window, 1).is_set()


def test_import_ends_with_its_last_page_and_page_chosen_meanwhile_is_saved(window):
    cancelled = start_import(window, 2)
    window.offer([Source("page", "p1")])
    assert window.sent == ["f", "page"] and (window._examining, window._import_left) == (1, 2)
    window._on_candidate(candidate("a", cancelled), None)
    window._on_candidate(candidate("p"), None)
    assert window._import_text.cancelled is cancelled and list(window._tags) == ["p"]
    window._on_candidate(candidate("b", cancelled), None)
    assert window._import_text.cancelled is None and not cancelled.is_set()
    assert list(window._candidates) == ["a", "b"]


@pytest.mark.parametrize("end, left", [
    ("done", []), ("cancelled", ["b", "unchecked"]), ("error", ["b", "unchecked"])])
def test_what_is_not_added_stays_proposed_only_after_an_error_or_cancel(window, end, left):
    cancelled = start_import(window, 3)
    for digest in ("a", "b", "unchecked"):
        window._on_candidate(candidate(digest, cancelled), None)
    window._checked = lambda: ["a", "b"]
    window._add_checked()
    assert window.sent[-1] == ["a", "b"]
    window._on_added(window._candidates["a"], "tag a", None, 50)
    if end == "done":
        window._on_added(window._candidates["b"], "tag b", None, 100)
    elif end == "cancelled":
        window._add_text.cancel()
    window._on_add_done(ValueError() if end == "error" else None)
    assert list(window._candidates) == left and window._adding is None and window.changed
    assert window._tags["a"] == "tag a" and len(window.errors) == (end == "error")
    assert window._stored_list.revealed == ["b" if end == "done" else "a"]


def test_imported_tags_and_uniform_pages_wait_for_the_user(window):
    window._import_left = window._import_total = 1
    window._on_candidate(candidate("a", threading.Event()), None)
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
    def __init__(self, *contents, stored=True, wait=False):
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

        class Signal:
            def __init__(self, *_types):
                self.slots = []

            def connect(self, slot):
                self.slots.append(slot)

            def emit(self, *args):
                for slot in self.slots:
                    slot(*args)

        class Thread:
            def start(self):
                comic.searches.append(self)
                if not wait:
                    self.run()

        def tag_index(on_tag, cancelled):
            comic.reads += 1
            on_tag(1, 1)
            return SimpleNamespace(recognizes=lambda data: data == TAG), 0

        # wait : la recherche ne tourne qu'à l'appel de searches[n].run()
        self.searches, self.reads = [], 0
        self.tag_search, self.doc_generation = None, 0
        self.on_close, self.parked = [], []
        find = load(
            "page_tags_qt.py", {"find_tags_in_comic", "_TagSearch", "_TEXT_DELAY"},
            _=lambda key, **params: (key, params),
            QThread=Thread, Signal=Signal, threading=threading, tag_index=tag_index,
            time=SimpleNamespace(monotonic=lambda: 0),
            show_canvas_text=None, hide_canvas_text=lambda *_args: None,
            register_cancel_on_close=lambda _canvas, cancel: self.on_close.append(cancel),
            unregister_cancel_on_close=lambda _canvas, cancel: self.on_close.remove(cancel),
            park_qthread=self.parked.append, dispose_qthread=lambda _worker: None,
            list_tags=lambda: ["tag"] if stored else [],
            page_entries=lambda state: state.pages,
            entries_that_are_tags=lambda pages, index: [
                p for p in pages if index.recognizes(p["bytes"])],
            entry_key=entry_key, delete_pages=delete_pages,
            ErrorDialog=lambda *a: Dialog("error", *a),
            InfoDialog=lambda *a: Dialog("info", *a),
            _FoundTagsDialog=lambda *a: Dialog("question", *a))["find_tags_in_comic"]
        self.find = lambda: find(self, None, self, None, None, None)
        self.find()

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


def test_tags_are_read_once_for_the_search_and_the_answer():
    comic = Comic(TAG, b"1")
    comic.answer(True)
    assert comic.contents() == [b"1"] and comic.reads == 1
    assert comic.tag_search is None and not comic.on_close


def test_comic_stays_usable_while_searching_and_only_one_search_runs():
    comic = Comic(TAG, TAG, b"1", wait=True)
    comic.find()
    assert len(comic.searches) == 1 and not comic.shown
    del comic.pages[0]      # page supprimée pendant la recherche
    comic.searches[0].run()
    [(_kind, entries)] = comic.shown
    assert entries == [comic.pages[0]]


def test_closing_the_comic_stops_the_search_without_a_message():
    comic = Comic(TAG, b"1", wait=True)
    comic.on_close[0]()
    assert comic.parked == comic.searches and comic.tag_search is None and not comic.on_close
    comic.searches[0].run()
    assert not comic.shown and comic.searches[0].keys is None
    # Annulée, puis relancée : seule la seconde répond
    comic.find()
    comic.searches[1].run()
    assert len(comic.shown) == 1


def test_result_for_a_replaced_comic_is_dropped():
    comic = Comic(TAG, wait=True)
    comic.doc_generation += 1
    comic.searches[0].run()
    assert not comic.shown and comic.tag_search is None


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
