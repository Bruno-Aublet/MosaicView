"""Lot « Nettoyer et alléger les BD » : une BD nettoyée en une seule réécriture
(modules/qt/page_cleaning.py), et déroulement du lot
(batch_clean_qt._CleanBatch, sans Qt).

Vérifié, sur de vraies BD :
- tags retirés, puis dimensions et poids réduits, en un seul CBZ et un seul
  passage par la Corbeille ; ComicInfo.xml, commentaire et autres fichiers suivis ;
- un tag n'est ni examiné ni réduit, et ne pose aucune question ;
- une page réduite puis allégée n'est compressée qu'une fois ;
- BD aux pages inhabituelles intacte, tags compris, jusqu'à la réponse ;
- BD d'un autre format : original gardé si seul le poids des pages change sans
  rien gagner, remplacé dès qu'un tag est retiré ;
- le lot : comptes, BD supprimée parce qu'elle ne contenait que des tags,
  questions, annulation, et un journal qui cite chaque BD qui aurait dû changer
  et ne l'a pas été, jamais celles où il n'y avait rien à faire.
"""
import dataclasses
import io
import os
import random
import re
import zipfile

import pytest
from PIL import Image

from modules.qt import page_cleaning, removed_tags, utils
from modules.qt.converted_cbz import write_cbz
from modules.qt.page_cleaning import (COPYING, LIGHTENING, RESIZING, CleanedCbz, CleaningSteps,
                                      clean_cbz_pages)
from modules.qt.page_multiples import HEIGHT, WIDTH
from modules.qt.page_tag_removal import delete_if_only_tags
from modules.qt.page_tags import TagIndex
from modules.qt.page_weight import Original
from modules.qt.removed_tags import RemovedTags
from modules.qt.temp_files import unique_log_path

import ast_loader
from test_page_dimensions import (_tr, encoded, find_reference, lot, read, size_of,  # noqa: F401
                                  sizes_in, trash, write_tar, write_zip)

SINGLE = (400, 600)
WIDE_TAG = (1400, 500)      # inhabituel, si ce n'était pas un tag
LIMIT = 12 * 1024


def noisy(size=SINGLE, seed=1, fmt="JPEG", **options):
    pixels = random.Random(seed).randbytes(size[0] * size[1])
    options = options or {"quality": 95}
    return encoded_image(Image.frombytes("L", size, pixels).convert("RGB"), fmt, **options)


def encoded_image(img, fmt, **options):
    buf = io.BytesIO()
    img.save(buf, fmt, **options)
    return buf.getvalue()


TAG = noisy(WIDE_TAG, seed=99)
PAGES = [(f"{n:02}.jpg", noisy(seed=n)) for n in range(1, 5)]
UNUSUAL_PAGE = ("05.jpg", noisy((1200, 600), seed=5))


def index():
    return TagIndex([TAG])


def clean(path, steps, **options):
    return clean_cbz_pages(str(path), steps, find_reference, write_cbz, **options)


def comic_info(pages):
    return ("<?xml version=\"1.0\"?><ComicInfo><Title>Aaaa</Title>"
            f"<PageCount>{pages}</PageCount><Pages>"
            + "".join(f'<Page Image="{n}" ImageSize="1" ImageWidth="1" ImageHeight="1" />'
                      for n in range(pages))
            + "</Pages></ComicInfo>").encode()


# ---------------------------------------------------------------------------
# Une BD
# ---------------------------------------------------------------------------

def test_each_action_on_a_page_is_announced(tmp_path, trash):  # noqa: F811
    """La fenêtre de progression dit ce qui est fait de chaque page : réduite,
    allégée, les deux, ou copiée telle quelle."""
    def actions(**steps):
        path = write_zip(tmp_path / "a.cbz", [PAGES[0], ("02.png", encoded((100, 150))),
                                              ("zz.jpg", TAG)])
        said = []
        clean(path, CleaningSteps(index(), detect=False, **steps),
              on_page=lambda *step: said.append(step))
        return said

    assert actions(dimension=300, weight=LIMIT) == [
        (1, 2, RESIZING), (1, 2, LIGHTENING), (2, 2, COPYING)]
    assert actions(weight=LIMIT) == [(1, 2, LIGHTENING), (2, 2, COPYING)]
    assert actions(dimension=300) == [(1, 2, RESIZING), (2, 2, COPYING)]


def test_everything_is_done_in_a_single_rewrite(tmp_path, trash):
    members = [("00 Aaaa.jpg", TAG), *PAGES, ("notes.txt", b"Aaaa"), ("Thumbs.db", b"x"),
               ("ComicInfo.xml", comic_info(5))]
    path = write_zip(tmp_path / "a.cbz", members, b"Bbbb")
    before = open(path, "rb").read()
    result = clean(path, CleaningSteps(index(), 200, WIDTH, True, LIMIT))
    assert result.removed == ("00 Aaaa.jpg",) and result.system_files == ("Thumbs.db",)
    assert (result.resized, result.compressed) == (4, 4) and result.changed()
    assert not result.above and not result.failures and result.case is None
    written = read(path)
    assert sorted(written) == [name for name, _d in PAGES] + ["ComicInfo.xml", "notes.txt"]
    for name, _data in PAGES:
        assert size_of(written[name]) == (200, 300) and len(written[name]) <= LIMIT
    described = [tuple(map(int, found)) for found in re.findall(
        rb'<Page Image="(\d+)" ImageSize="(\d+)" ImageWidth="(\d+)" ImageHeight="(\d+)"',
        written["ComicInfo.xml"])]
    assert described == [(n, len(written[name]), 200, 300) for n, (name, _d) in enumerate(PAGES)]
    assert b"<PageCount>4</PageCount>" in written["ComicInfo.xml"]
    with zipfile.ZipFile(path) as zf:
        assert zf.comment == b"Bbbb"
    assert trash == [("a.cbz", before)]
    assert result.before == len(before) and result.after == os.path.getsize(path)


@pytest.mark.parametrize("steps, sizes", [
    (CleaningSteps(None, 200, HEIGHT), (133, 200)),
    (CleaningSteps(index(), 200, HEIGHT), (133, 200)),
    (CleaningSteps(index(), None, weight=LIMIT), SINGLE)])
def test_only_the_wanted_steps_are_done(tmp_path, trash, steps, sizes):
    tags = [] if steps.tags is None else [("zz.jpg", TAG)]
    path = write_zip(tmp_path / "a.cbz", PAGES + tags)
    result = clean(path, steps)
    assert len(result.removed) == len(tags)
    assert result.resized == (4 if steps.dimension else 0)
    assert result.compressed == (4 if steps.weight else 0)
    assert sizes_in(path) == [sizes] * 4


def test_comic_with_nothing_to_do_is_left_alone(tmp_path, trash):
    path = write_zip(tmp_path / "a.cbz", PAGES)
    before = open(path, "rb").read()
    result = clean(path, CleaningSteps(index(), SINGLE[0], WIDTH, True, 10**7))
    assert not result.changed() and result.before == result.after == len(before)
    assert open(path, "rb").read() == before and trash == []


def test_unusual_comic_keeps_even_its_tags_until_the_answer(tmp_path, trash):
    members = [*PAGES, UNUSUAL_PAGE, ("zz.jpg", TAG)]
    path = write_zip(tmp_path / "a.cbz", members)
    steps = CleaningSteps(index(), 200, WIDTH, True, None)
    result = clean(path, steps)
    assert not result.changed() and read(path) == dict(members) and trash == []
    # La seule question porte sur la page inhabituelle, jamais sur le tag
    [key] = result.case.questions()
    assert result.case.names[key] == "05.jpg" and "zz.jpg" not in result.case.names.values()
    done = clean(path, steps, answered=result.case)
    assert done.removed == ("zz.jpg",) and done.resized == 5
    assert sizes_in(path) == [(200, 300)] * 4 + [(600, 300)]


def test_a_reduced_page_is_compressed_once_from_its_image_in_memory(tmp_path, trash, monkeypatch):
    path = write_zip(tmp_path / "a.cbz", PAGES[:1])
    seen = []
    real = page_cleaning.convert_page_to_target

    def spy(entry, *args):
        seen.append(entry["img"] is not None)
        return real(entry, *args)
    monkeypatch.setattr(page_cleaning, "convert_page_to_target", spy)
    clean(path, CleaningSteps(None, 200, WIDTH, True, LIMIT))
    assert seen == [True]


@pytest.mark.parametrize("with_tag", [False, True])
def test_original_of_another_format_is_kept_when_only_the_weight_changes_for_nothing(
        tmp_path, trash, with_tag):
    """Le CBZ n'est pas plus léger : il ne sert à rien, sauf si un tag est parti."""
    work = write_zip(tmp_path / "copie.cbz", PAGES[:1] + [("zz.jpg", TAG)] * with_tag)
    source = tmp_path / "a.cbr"
    source.write_bytes(b"Aaaa")     # plus léger que tout CBZ
    steps = CleaningSteps(index() if with_tag else None, weight=LIMIT)
    result = clean(work, steps, destination=str(tmp_path / "a.cbz"),
                   original=Original(str(source), utils.file_signature(str(source)), 4))
    assert result.not_lighter is not with_tag and result.changed() is with_tag
    assert source.exists() is not with_tag and (tmp_path / "a.cbz").exists() is with_tag
    assert [name for name, _d in trash] == ["a.cbr"] * with_tag


# ---------------------------------------------------------------------------
# Le lot
# ---------------------------------------------------------------------------

@pytest.fixture
def run(tmp_path, tmp_path_factory, monkeypatch, lot):  # noqa: F811
    """run(...) : lot exécuté sur les BD de tmp_path, comme la fixture lot."""
    kept = str(tmp_path_factory.mktemp("kept"))
    monkeypatch.setattr(removed_tags, "get_mosaicview_temp_dir", lambda: kept)
    ns = ast_loader.load(
        "batch_clean_qt.py", {"_CleanBatch", "_summary_counts"}, RemovedTags=RemovedTags,
        _ResizeBatch=lot.ns["_ResizeBatch"], replace=dataclasses.replace, os=os, _=_tr,
        tag_index=lambda: (index(), 0), delete_if_only_tags=delete_if_only_tags,
        CleanedCbz=CleanedCbz, clean_cbz_pages=clean_cbz_pages, WIDTH=WIDTH,
        RESIZING=RESIZING, LIGHTENING=LIGHTENING, COPYING=COPYING,
        format_file_size=lambda n: f"{n} o", _CleanSummaryDialog=lot.Summary,
        unique_log_path=unique_log_path,
        **{n: lot.weight[n] for n in ("_compress_comic", "_KEPT_NOT_LIGHTER")},
        **{n: lot.batch[n] for n in ("_interruptible_zip_writer", "log_line", "log_title",
                                     "write_sections", "_write_system_files")})

    def run_lot(dimension=200, weight=None, with_tags=True, permanent=False):
        steps = CleaningSteps(None, dimension, WIDTH, True, weight)
        return lot.play(lambda dirs, callbacks, left_aside: ns["_CleanBatch"](
            None, dirs, callbacks, steps, with_tags, permanent, left_aside))
    return run_lot


def counts(data):
    return tuple(data[k] for k in ("total", "changed_count", "removed_count", "pages_count",
                                   "unchanged_count", "deleted_count", "kept_count",
                                   "not_done_count", "errors_count"))


SMALL = [("01.png", encoded((100, 150)))]


@pytest.mark.parametrize("permanent", [False, True])
def test_lot_counts_each_comic(tmp_path, lot, trash, run, permanent):  # noqa: F811
    write_zip(tmp_path / "a.cbz", PAGES + [("zz.jpg", TAG)])
    write_tar(tmp_path / "b.cbt", PAGES[:2] + [("zz.jpg", TAG)])
    write_zip(tmp_path / "c.cbz", SMALL)
    write_zip(tmp_path / "d.cbz", [("01.jpg", TAG), ("ComicInfo.xml", comic_info(1))])
    (tmp_path / "e.cbz").write_bytes(b"Aaaa" * 100)
    (tmp_path / "f.pdf").write_bytes(b"%PDF-1.4")
    data, log = run(permanent=permanent)
    assert counts(data) == (5, 2, 2, 6, 1, 1, 1, 0, 1) and not data["cancelled"]
    kept = data["removed_tags"]
    assert [(t.count, kept.read(t.content)) for t in kept.tags()] == [(3, TAG)]
    assert data["compressed_count"] is None     # étape non demandée
    assert 0 < data["after"] < data["before"] and lot.asked == []
    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "a.cbz", "b.cbz", "c.cbz", "e.cbz", "f.pdf", "logs"]
    assert sizes_in(tmp_path / "b.cbz") == [(200, 300)] * 2
    # Une seule fois à la Corbeille par BD
    assert sorted(name for name, _d in trash) == ([] if permanent else ["a.cbz", "b.cbt", "d.cbz"])
    for line in ("a.cbz: zz.jpg", "b.cbt: zz.jpg", "- d.cbz", "- e.cbz: ",
                 "f.pdf: dialogs.batch_page_weight.kept_to_convert"):
        assert line in log
    # Rien à faire : comptée, jamais citée
    assert "c.cbz" not in log


def test_lot_without_anything_to_report_writes_no_log(tmp_path, trash, run):  # noqa: F811
    write_zip(tmp_path / "a.cbz", SMALL)
    data, _log = run()
    assert counts(data) == (1, 0, 0, 0, 1, 0, 0, 0, 0) and data["log_path"] is None


def test_lot_asks_at_the_end_and_cites_the_comic_left_alone(tmp_path, lot, trash, run):  # noqa: F811
    members = [*PAGES, UNUSUAL_PAGE, ("zz.jpg", TAG)]
    for name in ("a.cbz", "b.cbz"):
        write_zip(tmp_path / name, members)

    def answer(asides):
        asides[1].case.skip = True
        return True
    lot.answer = answer
    data, log = run()
    assert lot.asked == [["a.cbz", "b.cbz"]]
    assert counts(data) == (2, 1, 1, 5, 0, 0, 1, 0, 0)
    assert read(tmp_path / "b.cbz") == dict(members)
    assert "b.cbz: dialogs.batch_page_size.kept_unusual" in log


def test_lot_without_the_tags_keeps_them(tmp_path, trash, run):  # noqa: F811
    write_zip(tmp_path / "a.cbz", [("01.jpg", TAG)])
    data, log = run(dimension=None, weight=10**7, with_tags=False)
    assert counts(data) == (1, 0, None, None, 1, 0, 0, 0, 0) and log == ""
    assert read(tmp_path / "a.cbz") == {"01.jpg": TAG}


def test_lot_cites_the_pages_still_too_heavy(tmp_path, trash, run):  # noqa: F811
    write_zip(tmp_path / "a.cbz", PAGES[:1])
    data, log = run(dimension=None, weight=100)
    assert data["above_count"] == 1 and "a.cbz: 01.jpg" in log


def test_cancelled_lot_shows_its_summary_and_cites_what_is_left(tmp_path, lot, trash, run):  # noqa: F811
    for name in ("a.cbz", "b.cbz", "c.cbz"):
        write_zip(tmp_path / name, PAGES)
    lot.on_file = lambda prog, name: name.startswith("b.cbz") and prog.cancel_event.set()
    data, log = run()
    assert data["cancelled"] and counts(data) == (1, 1, 0, 4, 0, 0, 0, 2, 0)
    assert "cancelled_line" in log and "- b.cbz" in log and "- c.cbz" in log
    assert read(tmp_path / "b.cbz") == dict(PAGES)
