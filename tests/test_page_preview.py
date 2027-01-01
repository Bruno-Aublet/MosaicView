"""Aperçu de la compression (modules/qt/page_preview.py).

Vérifié, sur de vraies BD :
- la page « Après » est exactement celle que la commande écrirait ;
- la page montrée en premier est la plus lourde, la première si un poids manque ;
- une page légère, animée ou impossible à alléger est annoncée telle quelle ;
- pour « Nettoyer et alléger les BD », la page montrée en premier n'est ni un tag
  ni une page de dimensions inhabituelles, annoncés comme tels ;
- aucun fichier ouvert ni modifié entre deux pages, aucune entrée du document
  touchée.
"""
import io
import os
import random
import tarfile
import zipfile
from collections import Counter

import pytest
from PIL import Image, ImageFilter

from modules.qt.archive_names import IMAGE_EXTS
from modules.qt.converted_cbz import write_cbz
from modules.qt.entries import create_entry
from modules.qt.image_ops import convert_image_data
from modules.qt.page_cleaning import CleaningSteps, clean_cbz_pages
from modules.qt.page_multiples import WIDTH
from modules.qt.page_preview import (COMPRESSED, FAILED, LIGHT, NOT_COMPRESSED, SMALL, TAG,
                                     TOO_HEAVY, UNCHANGED, UNUSUAL, CleanedPages, ComicPages,
                                     DocumentPages, PageQuality, PreviewError, PreviewStopped,
                                     _heaviest, _sample, size_change_text)
from modules.qt.page_tags import TagIndex
from modules.qt.page_weight import compress_cbz_pages
from modules.qt.target_size import convert_page_to_target

import ast_loader

find_reference = ast_loader.load(
    "resize_dialog_qt.py", {"cluster_and_find_reference"}, Counter=Counter)["cluster_and_find_reference"]

LIMIT = 20 * 1024


def never():
    return False


def noisy(size=(300, 450), seed=1):
    pixels = random.Random(seed).randbytes(size[0] * size[1])
    noise = Image.frombytes("L", size, pixels).filter(ImageFilter.GaussianBlur(1))
    return Image.merge("RGB", (noise, noise, noise))


def encoded(img, fmt, **options):
    buf = io.BytesIO()
    img.save(buf, fmt, **options)
    return buf.getvalue()


LIGHT_PNG = encoded(Image.new("RGB", (300, 450), "white"), "PNG")
PAGES = [("p1.png", LIGHT_PNG),
         ("p2.jpg", encoded(noisy(), "JPEG", quality=95)),
         ("p3.png", encoded(noisy((600, 450), 2), "PNG")),
         ("p4.webp", encoded(noisy(seed=3), "WEBP", quality=95)),
         ("p5.png", LIGHT_PNG)]
ANIMATED = encoded(noisy(), "GIF", save_all=True, append_images=[noisy(seed=4)])


def make_cbz(path, pages=PAGES):
    with zipfile.ZipFile(path, "w") as z:
        for name, data in pages:
            z.writestr(name, data)
    return str(path)


def comic(path, should_stop=never):
    return ComicPages(str(path), find_reference, should_stop)


def test_after_is_what_the_batch_writes(tmp_path):
    path = make_cbz(tmp_path / "a.cbz")
    source = comic(path)
    count, first = source.open()
    assert (count, first) == (5, 2)     # la plus lourde
    previews = {}
    for i in range(count):
        page = source.read(i)
        assert (page.name, page.data) == PAGES[i]
        previews[os.path.splitext(page.name)[0]] = (page, source.compress(page, LIMIT, never))
    source.close()

    compress_cbz_pages(path, LIMIT, find_reference, write_cbz, permanent=True)
    with zipfile.ZipFile(path) as z:
        written = {os.path.splitext(i.filename)[0]: z.read(i) for i in z.infolist()}
    for stem, (page, result) in previews.items():
        # La recherche part de la qualité de la page précédente dans le lot :
        # même qualité trouvée, donc mêmes octets
        assert written[stem] == (result.data or page.data), stem
    assert [previews[f"p{n}"][1].outcome for n in (1, 2, 5)] == [LIGHT, COMPRESSED, LIGHT]
    assert previews["p3"][1].pages == 2 and previews["p3"][1].limit == 2 * LIMIT


def test_animated_and_too_heavy_pages(tmp_path):
    source = comic(make_cbz(tmp_path / "a.cbz", [("a.gif", ANIMATED), PAGES[1], PAGES[4]]))
    source.open()
    assert source.compress(source.read(0), LIMIT, never).outcome == NOT_COMPRESSED
    result = source.compress(source.read(1), 100, never)
    assert result.outcome == TOO_HEAVY and len(result.data) > 100
    # Déjà en JPEG, au plus fort : la réencoder ne l'allège pas
    again = comic(make_cbz(tmp_path / "b.cbz", [("a.jpg", result.data)]))
    again.open()
    assert again.compress(again.read(0), 100, never).outcome in (UNCHANGED, TOO_HEAVY)


def test_damaged_page_is_reported(tmp_path):
    source = comic(make_cbz(tmp_path / "a.cbz", [("a.jpg", b"\0" * LIMIT * 2), PAGES[1]]))
    source.open()
    result = source.compress(source.read(0), LIMIT, never)
    assert result.outcome == FAILED and result.failure["kind"] == "unreadable"


def test_tar_and_file_free_between_pages(tmp_path):
    path = tmp_path / "a.cbt"
    with tarfile.open(path, "w") as t:
        for name, data in PAGES:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    before = path.read_bytes()
    source = comic(path)
    assert source.open() == (5, 2)
    assert source.compress(source.read(1), LIMIT, never).outcome == COMPRESSED
    assert path.read_bytes() == before
    os.rename(path, tmp_path / "b.cbt")     # refusé par Windows si resté ouvert
    assert sorted(os.listdir(tmp_path)) == ["b.cbt"]


def test_refused_comics(tmp_path):
    (tmp_path / "a.cbz").write_bytes(b"xx")
    with pytest.raises(PreviewError) as unknown:
        comic(tmp_path / "a.cbz").open()
    assert isinstance(unknown.value.text(), str)
    make_cbz(tmp_path / "b.cbz", [("a.txt", b"a")])
    with pytest.raises(PreviewError):
        comic(tmp_path / "b.cbz").open()


def test_reading_the_sample_can_be_abandoned(tmp_path):
    source = comic(make_cbz(tmp_path / "a.cbz"), lambda: True)
    source.open()
    with pytest.raises(PreviewStopped):
        source.compress(source.read(1), LIMIT, never)


def cleaned(path, tags=(), dimension=150, detect=True):
    steps = CleaningSteps(None, dimension, WIDTH, detect)
    return CleanedPages(str(path), find_reference, never, steps,
                        lambda: TagIndex(tags) if tags else None)


CLEANED_TAG = encoded(noisy((800, 900), 9), "PNG")
UNUSUAL_PAGE = encoded(noisy((900, 450), 8), "PNG")
CLEANED_PAGES = [("p0.png", CLEANED_TAG), ("p1.png", encoded(Image.new("RGB", (100, 150)), "PNG")),
                 *((f"p{n}.jpg", encoded(noisy(seed=n), "JPEG", quality=95)) for n in range(2, 6)),
                 ("p6.png", UNUSUAL_PAGE)]


def test_first_cleaned_page_is_neither_a_tag_nor_unusual(tmp_path):
    path = make_cbz(tmp_path / "a.cbz", CLEANED_PAGES)
    sizes = [len(data) for _name, data in CLEANED_PAGES]
    usual = max(range(2, 6), key=sizes.__getitem__)
    assert sizes.index(max(sizes)) == 0
    assert cleaned(path, [CLEANED_TAG]).open() == (7, usual)
    # Sans détection des pages multiples, aucune page n'est inhabituelle
    assert cleaned(path, [CLEANED_TAG], detect=False).open() == (7, 6)
    # Que des pages inhabituelles ou des tags : la plus lourde, tags à part
    with_tag = make_cbz(tmp_path / "b.cbz", [CLEANED_PAGES[0], CLEANED_PAGES[1]])
    assert cleaned(with_tag, [CLEANED_TAG]).open() == (2, 1)
    only_tags = make_cbz(tmp_path / "c.cbz", CLEANED_PAGES[:1])
    assert cleaned(only_tags, [CLEANED_TAG]).open() == (1, 0)


def test_cleaned_pages_are_what_the_batch_writes(tmp_path):
    path = make_cbz(tmp_path / "a.cbz", CLEANED_PAGES[:-1])
    source = cleaned(path, [CLEANED_TAG])
    count, _first = source.open()
    results = [source.compress(source.read(i), LIMIT, never) for i in range(count)]
    assert [r.outcome for r in results] == [TAG, SMALL] + [COMPRESSED] * 4
    clean_cbz_pages(path, CleaningSteps(TagIndex([CLEANED_TAG]), 150, WIDTH, True, LIMIT),
                    find_reference, write_cbz, permanent=True)
    with zipfile.ZipFile(path) as z:
        assert [z.read(i) for i in z.infolist()] == [
            r.data or data for r, (_name, data) in list(zip(results, CLEANED_PAGES))[1:]]


def test_unusual_page_is_announced_without_a_result(tmp_path):
    path = make_cbz(tmp_path / "a.cbz", CLEANED_PAGES)
    source = cleaned(path)
    source.open()
    result = source.compress(source.read(6), LIMIT, never)
    assert result.outcome == UNUSUAL and result.data is None


def test_document_pages_like_the_command():
    entries = [create_entry(name, data, IMAGE_EXTS) for name, data in PAGES]
    kept = [dict(e) for e in entries]
    source = DocumentPages(entries, "WEBP", lambda: (300, 450))
    assert source.open() == (5, 2)
    for i, pages in ((1, 1), (2, 2)):
        result = source.compress(source.read(i), LIMIT, never)
        expected = convert_page_to_target(create_entry(*PAGES[i], IMAGE_EXTS), "WEBP",
                                          LIMIT * pages)[0]["bytes"]
        assert (result.outcome, result.pages, result.data) == (COMPRESSED, pages, expected)
    light = [create_entry("a.webp", encoded(Image.new("RGB", (30, 45)), "WEBP"), IMAGE_EXTS)]
    source_light = DocumentPages(light, "WEBP", lambda: None)
    assert source_light.compress(source_light.read(0), LIMIT, never).outcome == LIGHT
    assert [dict(e) for e in entries] == kept


@pytest.mark.parametrize("fmt, setting", [
    ("JPEG", PageQuality(60)), ("JPEG", PageQuality(1)), ("AVIF", PageQuality(60)),
    ("WEBP", PageQuality(85)), ("WEBP", PageQuality(85, lossless=True))])
def test_document_pages_at_a_quality(fmt, setting):
    pages = PAGES + [("p6.gif", ANIMATED)]
    entries = [create_entry(name, data, IMAGE_EXTS) for name, data in pages]
    kept = [dict(e) for e in entries]
    source = DocumentPages(entries, fmt, lambda: pytest.fail("sans poids maximum"))
    source.open()
    for i, page in enumerate(pages):
        result = source.compress(source.read(i), setting, never)
        expected = convert_image_data(create_entry(*page, IMAGE_EXTS), fmt, setting.quality,
                                      lossless=setting.lossless)[0]["bytes"]
        # Toute page est réencodée, même légère ou animée
        assert result.outcome == COMPRESSED, page[0]
        if fmt == "AVIF" and page[1] is ANIMATED:
            # Un AVIF animé contient sa date de création : même poids seulement
            assert len(result.data) == len(expected)
        else:
            assert result.data == expected, page[0]
    assert [dict(e) for e in entries] == kept


def test_damaged_page_at_a_quality():
    source = DocumentPages([create_entry("a.jpg", b"xx", IMAGE_EXTS)], "WEBP", lambda: None)
    result = source.compress(source.read(0), PageQuality(60), never)
    assert result.outcome == FAILED and result.failure["kind"] == "unreadable"


def test_size_change():
    assert size_change_text(1000, 280) == "-72%" and size_change_text(1000, 1150) == "+15%"
    assert size_change_text(1000, 1001) == "0%" and size_change_text(1000, 1000) == "0%"
    assert size_change_text(100000, 1) == "-99%" and size_change_text(0, 10) == ""


def test_first_page_and_sample():
    assert _heaviest([3, 9, 9, 1]) == 1
    assert _heaviest([3, None, 9]) == 0 and _heaviest([]) == 0
    assert _sample(3) == [0, 1, 2]
    assert _sample(100)[0] == 0 and _sample(100)[-1] == 99 and len(set(_sample(100))) == 7
