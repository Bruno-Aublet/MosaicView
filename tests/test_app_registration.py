"""Déclaration dans le registre (app_registration_qt) : formats propres à
MosaicView (.mvdb, .mvtags) ouverts par lui, avec son icône.

Le registre est remplacé par un dictionnaire : aucune clé réelle n'est lue ni
écrite.
"""
import sys

import pytest

from modules.qt import app_registration_qt as registration
from modules.qt.page_tags import TAGS_EXT

EXE = r"C:\Aaaa bbbb\MosaicView.exe"
COMMAND = f'"{EXE}" "%1"'
ICON = f'"{EXE}",0'
CLASSES = "Software\\Classes\\"
CHOICE = r"Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\{}\UserChoice"


@pytest.fixture
def registry(monkeypatch):
    values = {}

    def set_value(path, name, value):
        values[path, name] = value
        return False        # rien de changé : l'Explorateur n'est pas notifié

    monkeypatch.setattr(registration, "_set_value", set_value)
    monkeypatch.setattr(registration, "_read_value", lambda path, name: values.get((path, name)))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", EXE)
    return values


def test_tags_files_are_a_format_of_the_application():
    assert TAGS_EXT in registration._OWN_EXTS
    assert set(registration._OWN_EXTS) <= set(registration._SUPPORTED_EXTS)


@pytest.mark.parametrize("ext", [".mvdb", ".mvtags"])
def test_own_format_opens_with_the_application_and_its_icon(registry, ext):
    registration.ensure_app_registered()
    prog_id = "MosaicView" + ext
    assert registry[CLASSES + ext, None] == prog_id
    assert registry[CLASSES + ext + r"\OpenWithProgids", prog_id] == ""
    assert registry[CLASSES + prog_id + r"\shell\open\command", None] == COMMAND
    assert registry[CLASSES + prog_id + r"\DefaultIcon", None] == ICON


@pytest.mark.parametrize("ext", [".mvdb", ".mvtags"])
def test_icon_is_added_only_to_a_choice_that_opens_the_application(registry, ext):
    registry[CHOICE.format(ext), "ProgId"] = "aaaa_auto_file"
    command = CLASSES + r"aaaa_auto_file\shell\open\command", None
    icon = CLASSES + r"aaaa_auto_file\DefaultIcon", None

    registry[command] = r'"C:\Aaaa\bbbb.exe" "%1"'
    registration.ensure_app_registered()
    assert icon not in registry

    registry[command] = COMMAND
    registration.ensure_app_registered()
    assert registry[icon] == ICON


def test_nothing_is_written_when_run_from_the_sources(registry, monkeypatch):
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    registration.ensure_app_registered()
    assert registry == {}
