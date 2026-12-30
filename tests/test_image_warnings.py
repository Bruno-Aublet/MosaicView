"""Un bloc EXIF abîmé est signalé dans la console avec la BD et la page, une
fois par page, à la place de l'avertissement anonyme de Pillow ; jamais dans
l'exe."""
import io
import sys
import warnings
import zipfile

import pytest
from PIL import Image

from modules.qt import image_warnings
from modules.qt.archive_members import open_archive

EMPTY_EXIF = b"Exif\x00\x00MM\x00*\x00\x00\x00\x08"


def _jpeg(exif=b""):
    out = io.BytesIO()
    Image.new("RGB", (40, 60), "red").save(out, "JPEG")
    data = out.getvalue()
    if not exif:
        return data
    return data[:2] + b"\xff\xe1" + (len(exif) + 2).to_bytes(2, "big") + exif + data[2:]


@pytest.fixture
def fresh(monkeypatch):
    monkeypatch.setattr(image_warnings, "_named", set())
    monkeypatch.setattr(image_warnings, "_installed", False)
    with warnings.catch_warnings():
        yield


def test_comic_and_page_are_named_once(fresh, tmp_path, capsys):
    image_warnings.install()
    paths = [str(tmp_path / f"{name}.cbz") for name in ("Aaaa", "Bbbb")]
    for path in paths:
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("1.jpg", _jpeg())
            z.writestr("2.jpg", _jpeg(EMPTY_EXIF))
        for _i in range(2):
            with open_archive(path, "CBZ") as archive:
                for member in archive.files():
                    image = Image.open(io.BytesIO(archive.read(member)))
                    image.getexif()
                    image.load()
    lines = capsys.readouterr().err.splitlines()
    assert len(lines) == 2
    for path, line in zip(paths, lines):
        assert line.startswith(f"{path} > 2.jpg : Corrupt EXIF data")


def test_other_warnings_are_still_shown(fresh, monkeypatch):
    # Affichage remplacé : pytest garde les avertissements pour lui
    shown = []
    monkeypatch.setattr(warnings, "showwarning", lambda message, *_args: shown.append(str(message)))
    image_warnings.install()
    warnings.simplefilter("always")
    warnings.warn("Aaaa")
    assert shown == ["Aaaa"]


def test_nothing_happens_in_the_exe(fresh, monkeypatch, capsys):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    show = warnings.showwarning
    image_warnings.install()
    assert warnings.showwarning is show
    image_warnings.name_damaged_exif("Aaaa.cbz", "2.jpg", _jpeg(EMPTY_EXIF))
    assert capsys.readouterr().err == ""
