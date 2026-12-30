"""Fichiers système inutiles d'une BD (system_files) : ceux qui sont reconnus,
ceux qui ne doivent jamais l'être, et le ComicInfo.xml qui ne les compte plus.
Leur retrait par chaque lot est testé avec ce lot."""
import io
import tarfile
import zipfile

import pytest

from modules.qt.archive_members import open_archive
from modules.qt.archive_names import open_zip
from modules.qt.system_files import has_system_files, system_files_of, system_files_of_zip

MAC_COPY = b"\x00\x05\x16\x07" + b"\0" * 20


def make_zip(path, members):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members:
            zf.writestr(name, data)
    return str(path)


def make_tar(path, members):
    with tarfile.open(path, "w") as tar:
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return str(path)


REMOVED = [("Thumbs.db", b"x"), ("Aaaa/THUMBS.DB", b"x"), ("Aaaa/Desktop.ini", b"x"),
           (".DS_Store", b"x"), ("__MACOSX/Aaaa/001.jpg", b"x"), ("Aaaa/._001.jpg", MAC_COPY)]
KEPT = [("Aaaa/001.jpg", b"jpg"), ("Aaaa/._002.jpg", b"\xff\xd8\xff"), ("Aaaa/._003.jpg", b""),
        ("notes.txt", b"x"), ("Aaaa.nfo", b"x"), ("Thumbs.db.jpg", b"x"), ("mythumbs.db", b"x"),
        ("MACOSX/a.txt", b"x"), ("ComicInfo.xml", b"<ComicInfo/>")]


@pytest.mark.parametrize("make, kind", [(make_zip, "CBZ"), (make_tar, "CBT")])
def test_only_the_exact_list_is_recognized(tmp_path, make, kind):
    path = make(tmp_path / "a", REMOVED + KEPT)
    with open_archive(path, kind) as archive:
        system = system_files_of(archive)
        assert sorted(system.names) == sorted(name for name, _data in REMOVED)
        assert sorted(m.name for m in archive.files() if system.keeps(m)) == sorted(
            name for name, _data in KEPT)
        assert not system.nothing_left
    assert has_system_files(path, kind)


def test_zip_members_and_mac_folder_are_recognized(tmp_path):
    path = make_zip(tmp_path / "a.cbz", [("__MACOSX/", b""), ("Aaaa/", b""), *REMOVED, *KEPT])
    with open_zip(path) as zf:
        system = system_files_of_zip(zf)
        assert [i.filename for i in zf.infolist() if system.keeps(i)] == [
            "Aaaa/", *(name for name, _data in KEPT)]


def test_comic_without_system_files_or_unreadable(tmp_path):
    assert not has_system_files(make_zip(tmp_path / "a.cbz", KEPT), "CBZ")
    (tmp_path / "b.cbz").write_bytes(b"Aaaa")
    assert not has_system_files(str(tmp_path / "b.cbz"), "CBZ")


def test_nothing_left_when_every_file_is_a_system_file(tmp_path):
    with open_zip(make_zip(tmp_path / "a.cbz", [("Aaaa/", b""), *REMOVED])) as zf:
        assert system_files_of_zip(zf).nothing_left
    with open_zip(make_zip(tmp_path / "b.cbz", [("Aaaa/", b"")])) as zf:
        assert not system_files_of_zip(zf).nothing_left     # archive vide : pas ce cas


def _xml(count):
    pages = "".join(f'<Page Image="{n}" Key="{n}"/>' for n in range(count))
    return (f"<ComicInfo><PageCount>{count}</PageCount><Pages>{pages}</Pages></ComicInfo>").encode()


def test_comic_info_drops_the_removed_images_only_if_it_counted_them(tmp_path):
    path = make_zip(tmp_path / "a.cbz", [("._1.jpg", MAC_COPY), ("1.jpg", b"a"), ("2.jpg", b"b")])
    with open_zip(path) as zf:
        system = system_files_of_zip(zf)
        cleaned = system.clean_comic_info(_xml(3))
        assert b"<PageCount>2</PageCount>" in cleaned and cleaned.count(b"<Page ") == 2
        # Ordre de l'ouverture (natural_key) : 1.jpg, 2.jpg, ._1.jpg
        assert b'Key="2"' not in cleaned and b'Image="1" Key="1"' in cleaned
        assert system.clean_comic_info(_xml(2)) == _xml(2)
        assert system.clean_comic_info(b"<ComicInfo") == b"<ComicInfo"
