"""Fichier de résultat de MosaicView relancé en administrateur pour les
vignettes de l'Explorateur (`explorer_thumbnails._open_result_file`).

Son chemin vient du process non administrateur, dans le dossier temporaire
de l'utilisateur. Le process administrateur n'y écrit que si c'est encore le
fichier vide créé par l'application : jamais à travers un lien physique ou
une jonction, qui lui feraient vider un fichier protégé.
"""
import os
import subprocess

import pytest

from modules.qt.explorer_thumbnails import _open_result_file


def _empty(path):
    open(path, "w").close()
    return str(path)


def _write(path):
    with _open_result_file(path) as f:
        f.write('{"ok": true}')


def test_empty_file_created_by_the_app_receives_the_result(tmp_path):
    path = _empty(tmp_path / "r.json")
    _write(path)
    with open(path, encoding="utf-8") as f:
        assert f.read() == '{"ok": true}'


def test_file_already_filled_is_refused(tmp_path):
    path = tmp_path / "r.json"
    path.write_text("contenu", encoding="utf-8")
    with pytest.raises(OSError):
        _write(str(path))
    assert path.read_text(encoding="utf-8") == "contenu"


def test_missing_file_is_never_created(tmp_path):
    path = tmp_path / "r.json"
    with pytest.raises(OSError):
        _write(str(path))
    assert not path.exists()


def test_hard_link_to_another_file_is_refused(tmp_path):
    protected = _empty(tmp_path / "protege.txt")
    linked = tmp_path / "r.json"
    os.link(protected, linked)
    with pytest.raises(OSError):
        _write(str(linked))
    assert os.path.getsize(protected) == 0


def test_folder_replaced_by_a_junction_is_refused(tmp_path):
    real = tmp_path / "vrai"
    real.mkdir()
    target = _empty(real / "r.json")
    junction = tmp_path / "jonction"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(junction), str(real)], check=True,
                   stdout=subprocess.DEVNULL)
    try:
        with pytest.raises(OSError):
            _write(str(junction / "r.json"))
        assert os.path.getsize(target) == 0
    finally:
        subprocess.run(["cmd", "/c", "rmdir", str(junction)], stdout=subprocess.DEVNULL)
