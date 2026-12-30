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


def tag_with_thumb(data=None):
    data = data or image()
    page = page_tags.examine_page(data, THUMB)
    tag = page_tags.add_tag(data, page.ext)
    page_tags.save_thumb(tag, page)
    return tag, page


def test_saved_thumbnail_says_all_about_the_page():
    tag, page = tag_with_thumb()
    saved = page_tags.saved_page(tag, THUMB)
    assert saved._replace(thumb=None) == page._replace(thumb=None)
    assert saved.thumb.size == THUMB and saved.thumb.mode == "RGBA"
    # Bandes transparentes autour d'une page plus large que la vignette
    out = io.BytesIO()
    Image.new("RGB", (90, 30), "red").save(out, "PNG")
    wide, _page = tag_with_thumb(out.getvalue())
    thumb = page_tags.saved_page(wide, THUMB).thumb
    assert thumb.getpixel((60, 2))[3] == 0 and thumb.getpixel((60, 85))[3] == 255
    assert page_tags.saved_image_digest(tag) == page.image
    assert page_tags.saved_page(tag, (10, 10)) is None


def test_missing_damaged_or_outdated_thumbnail_is_made_again():
    tag, _page = tag_with_thumb()
    assert page_tags.saved_page(tag._replace(size=1), THUMB) is None
    assert page_tags.saved_image_digest(tag._replace(added=1.0)) is None
    path = os.path.join(page_tags.thumbs_dir(), tag.digest + ".webp")
    with open(path, "r+b") as f:
        f.truncate(50)
    assert page_tags.saved_page(tag, THUMB) is None and page_tags.saved_image_digest(tag) is None
    os.remove(path)
    assert page_tags.saved_page(tag, THUMB) is None and page_tags.saved_image_digest(tag) is None


def test_thumbnail_is_no_tag_and_leaves_with_its_tag(tmp_path):
    tag, page = tag_with_thumb()
    assert page_tags.list_tags() == [tag]
    path = str(tmp_path / "a.mvtags")
    assert page_tags.export_tags(path) == (1, 0)
    with zipfile.ZipFile(path) as z:
        assert z.namelist() == [os.path.basename(tag.path)]
    page_tags.delete_tag(tag)
    page_tags.save_thumb(tag, page)     # demandée avant la suppression
    assert os.listdir(page_tags.thumbs_dir()) == []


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
    index, _damaged = page_tags.tag_index()
    found = page_tags.entries_that_are_tags(pages, index)
    assert [id(p) for p in found] == [id(pages[0]), id(pages[3])]


def test_reading_the_tags_says_its_progress_and_can_be_stopped():
    for color in ("white", "red", "blue"):
        page_tags.add_tag(image(color=color), ".jpg")
    seen = []
    index, _damaged = page_tags.tag_index(lambda *done: seen.append(done))
    assert seen == [(1, 3), (2, 3), (3, 3)] and len(index.digests) == 3
    index, _damaged = page_tags.tag_index(cancelled=lambda: True)
    assert not index.digests


def test_proposed_pages_are_read_again_only_if_unchanged(tmp_path):
    path = tmp_path / "a.mvtags"
    first, second = image(), image("PNG")
    with zipfile.ZipFile(path, "w") as zf:      # deux pages de même nom
        zf.writestr("Aaaa.jpg", first)
        zf.writestr("notes.txt", b"x")
        with pytest.warns(UserWarning):
            zf.writestr("Aaaa.jpg", second)
    asked = [(1, page_tags.digest_of(second)), (0, page_tags.digest_of(first))]
    assert list(page_tags.read_proposed_pages(str(path), asked)) == [second, first]
    for wrong in ((0, page_tags.digest_of(second)), (2, page_tags.digest_of(first))):
        with pytest.raises(page_tags.TagsFileChangedError):
            list(page_tags.read_proposed_pages(str(path), [wrong]))
    path.unlink()
    with pytest.raises(page_tags.TagsFileChangedError) as raised:
        list(page_tags.read_proposed_pages(str(path), asked))
    assert "a.mvtags" in str(raised.value)


def test_waiting_thumbnail_is_packed_without_loss():
    page = page_tags.examine_page(image(), THUMB)
    back = page_tags.unpack_thumb(page_tags.pack_thumb(page))
    assert back.thumb.tobytes() == page.thumb.tobytes() and back.thumb.size == THUMB
    assert back._replace(thumb=None) == page._replace(thumb=None)


def test_export_says_its_progress_and_a_cancelled_one_leaves_no_file(tmp_path):
    for color in ("white", "red"):
        page_tags.add_tag(image(color=color), ".jpg")
    path = tmp_path / "a.mvtags"
    seen = []
    with pytest.raises(page_tags.ExportCancelled):
        page_tags.export_tags(str(path), lambda *done: seen.append(done), lambda: bool(seen))
    assert seen == [(1, 2)] and os.listdir(tmp_path) == []
    assert page_tags.export_tags(str(path), lambda *done: seen.append(done)) == (2, 0)
    assert seen[1:] == [(1, 2), (2, 2)]


def test_tags_file_gives_only_its_images_and_refuses_what_is_not_one(tmp_path):
    path = tmp_path / "a.mvtags"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("../../Aaaa.jpg", image())
        zf.writestr("Bbbb.exe", b"MZ")
    assert [name for _total, name, _read in page_tags.read_tags_file(str(path))] == ["Aaaa.jpg"]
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
