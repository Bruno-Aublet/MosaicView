"""Tags à supprimer des BD (page_tags) : copie exacte, reconnaissance par
empreinte, fichier abîmé, page unie, page retouchée depuis l'ouverture, export
et import d'un fichier .mvtags.

conftest.py redirige APPDATA : aucun tag de l'utilisateur n'est touché.
"""
import io
import os
import shutil
import zipfile

import pytest
from PIL import Image, ImageDraw

from modules.qt import page_tags
from modules.qt.entries import create_entry
from modules.qt.state import AppState
from modules.qt.undo_redo import save_state_data

THUMB = (120, 170)


@pytest.fixture(autouse=True)
def no_tags():
    shutil.rmtree(page_tags.tags_dir(), ignore_errors=True)
    yield
    shutil.rmtree(page_tags.tags_dir(), ignore_errors=True)


def image(fmt="JPEG", color="white", drawn=True, mode="RGB", **kwargs):
    img = Image.new(mode, (60, 90), color)
    if drawn:
        ImageDraw.Draw(img).rectangle((10, 10, 30, 30), fill="black")
    out = io.BytesIO()
    img.save(out, fmt, **kwargs)
    return out.getvalue()


def test_tag_is_an_exact_copy_named_after_its_content():
    data = image()
    tag = page_tags.add_tag(data, ".jpg")
    assert os.path.basename(tag.path) == page_tags.digest_of(data) + ".jpg"
    assert page_tags.read_tag(tag) == data
    assert page_tags.list_tags() == [tag] and tag.size == len(data)


def test_same_page_is_stored_once():
    page_tags.add_tag(image(), ".jpg")
    page_tags.add_tag(image(), ".jpg")
    assert len(page_tags.list_tags()) == 1


def test_no_tags_without_folder_and_foreign_files_ignored():
    assert page_tags.list_tags() == []
    page_tags.add_tag(image(), ".jpg")
    for name in ("notes.txt", "page.jpg", "0" * 64 + ".exe"):
        with open(os.path.join(page_tags.tags_dir(), name), "wb") as f:
            f.write(b"x")
    assert len(page_tags.list_tags()) == 1


def test_changed_file_is_refused_then_replaced_by_the_right_page():
    tag = page_tags.add_tag(image(), ".jpg")
    with open(tag.path, "ab") as f:
        f.write(b"x")
    with pytest.raises(page_tags.DamagedTagError):
        page_tags.read_tag(tag)
    assert page_tags.read_tag(page_tags.add_tag(image(), ".jpg")) == image()


def test_delete_a_tag_even_already_gone():
    tag = page_tags.add_tag(image(), ".jpg")
    page_tags.delete_tag(tag)
    page_tags.delete_tag(tag)
    assert page_tags.list_tags() == []


def test_examined_page_has_its_real_format_and_size():
    page = page_tags.examine_page(image("PNG"), THUMB)
    assert (page.ext, page.width, page.height, page.uniform) == (".png", 60, 90, False)
    assert page.thumb.size == THUMB


def test_uniform_pages_are_noticed():
    def uniform(data):
        return page_tags.examine_page(data, THUMB).uniform

    assert uniform(image(drawn=False)) and uniform(image("PNG", drawn=False))
    assert uniform(image("GIF", drawn=False)) and uniform(image("PNG", mode="L", drawn=False))
    assert not uniform(image()) and not uniform(image("GIF"))
    frames = [Image.new("RGB", (60, 90), c) for c in ("white", "black")]
    out = io.BytesIO()
    frames[0].save(out, "GIF", save_all=True, append_images=frames[1:])
    assert not uniform(out.getvalue())


def test_what_is_not_an_image_is_refused():
    for data in (b"", b"texte", image()[:200]):
        with pytest.raises(Exception):
            page_tags.examine_page(data, THUMB)


def test_exported_tags_come_back_identical(tmp_path):
    pages = {image(), image(color="red"), image("PNG")}
    for data in pages:
        page_tags.add_tag(data, page_tags.examine_page(data, THUMB).ext)
    path = str(tmp_path / ("a" + page_tags.TAGS_EXT))
    assert page_tags.export_tags(path) == (3, 0)
    read = [(total, page()) for total, _name, page in page_tags.read_tags_file(path)]
    assert {data for _total, data in read} == pages and {total for total, _d in read} == {3}


def test_damaged_tag_is_neither_exported_nor_searched(tmp_path):
    damaged = page_tags.add_tag(image(), ".jpg")
    with open(damaged.path, "ab") as f:
        f.write(b"x")
    path = tmp_path / "a.mvtags"
    with pytest.raises(page_tags.DamagedTagError):
        page_tags.export_tags(str(path))
    assert not path.exists()
    good = image("PNG")
    page_tags.add_tag(good, ".png")
    assert page_tags.export_tags(str(path)) == (1, 1)
    index, damaged_count = page_tags.tag_index()
    assert damaged_count == 1 and vars(index) == vars(page_tags.TagIndex([good]))
    assert index.digests == {page_tags.digest_of(good)} and index.sizes == {len(good)}


def dated(data, date=b"Aaaa", marker=0xE1):
    """La page JPEG `data`, avec des informations annexes en plus."""
    return (data[:2] + bytes([0xFF, marker]) + (len(date) + 2).to_bytes(2, "big") + date
            + data[2:])


def test_versions_of_a_jpeg_have_the_same_image_and_no_other_page_has():
    page = image()
    part = page_tags.image_part(page)
    assert Image.open(io.BytesIO(part)).tobytes() == Image.open(io.BytesIO(page)).tobytes()
    assert page_tags.image_part(part) == part
    for other in (dated(page), dated(page, b"Bb"), dated(page, marker=0xFE),
                  dated(dated(page), b"x" * 60000, 0xE2)):
        assert other != page and page_tags.image_part(other) == part
    # Couleurs (APP14), données de l'image, page qui lui ressemble
    for other in (dated(page, b"Adobe", 0xEE), page[:-3] + b"xyz", image(quality=74)):
        assert page_tags.image_part(other) != part


def test_damaged_jpeg_or_other_format_is_compared_whole():
    page = image()
    for data in (b"", b"\xff\xd8", page[:100], page[:4] + b"\0\0" + page[6:],
                 page[:4] + b"\0\1" + page[6:], page[:2] + b"\0" + page[2:], image("PNG")):
        assert page_tags.image_part(data) == data


def test_examined_versions_of_a_page_have_the_same_image():
    first, second = (page_tags.examine_page(d, THUMB) for d in (image(), dated(image())))
    assert first.image == second.image != page_tags.examine_page(image("PNG"), THUMB).image


def test_tags_of_an_open_comic_are_strictly_identical_pages():
    tag = image()
    page_tags.add_tag(tag, ".jpg")
    same_size = tag[:-1] + bytes([tag[-1] ^ 1])
    pages = [{"bytes": data} for data in (tag, same_size, image("PNG"), dated(tag), None)]
    pages.append({"bytes": tag, "is_corrupted": True})
    found = page_tags.entries_that_are_tags(pages)
    assert [id(p) for p in found] == [id(pages[0]), id(pages[3])]


def test_tags_file_gives_only_its_images_and_refuses_what_is_not_one(tmp_path, monkeypatch):
    path = tmp_path / "a.mvtags"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("../../Aaaa.jpg", image())
        zf.writestr("Bbbb.exe", b"MZ")
    assert [name for _total, name, _read in page_tags.read_tags_file(str(path))] == ["Aaaa.jpg"]
    monkeypatch.setattr(page_tags, "MAX_TAGS_FILE_SIZE", 10)
    with pytest.raises(ValueError):
        list(page_tags.read_tags_file(str(path)))
    path.write_bytes(b"Aaaa" * 50)
    with pytest.raises(zipfile.BadZipFile):
        list(page_tags.read_tags_file(str(path)))


def test_retouched_page_gives_its_bytes_as_opened():
    state = AppState()
    opened, retouched = image(), image(color="red")
    entry = create_entry("a.jpg", opened, page_tags.IMAGE_EXTS)
    state.images_data = [entry]
    assert page_tags.page_bytes_as_opened(state, entry) == opened    # sans historique
    save_state_data(state, force=True)
    entry["bytes"] = retouched
    save_state_data(state, force=True)
    assert page_tags.page_bytes_as_opened(state, entry) == opened
    added = create_entry("b.jpg", retouched, page_tags.IMAGE_EXTS)
    assert page_tags.page_bytes_as_opened(state, added) == retouched
