"""
modules/qt/image_warnings.py — Nomme, dans la console, la BD et la page dont le
bloc EXIF est abîmé. Sans Qt.

Pillow signale ce défaut (« Corrupt EXIF data ») sans dire de quelle image il
s'agit, à chaque ouverture de la page. Il est donc cherché à la lecture de la
page dans son archive (ArchiveReader.read), seul endroit où la BD et la page
sont connues, et écrit une fois par page ; l'avertissement anonyme de Pillow
n'est pas affiché. L'image elle-même n'est pas touchée par ce défaut.

Sans effet dans l'exe, qui n'a pas de console.
"""

import sys
import threading
import warnings

from PIL import Image

_MESSAGE = "Corrupt EXIF data"
_installed = False
_found = threading.local()   # messages : liste remplie pendant le contrôle d'une page
_named = set()               # (archive, page) déjà écrites


def install():
    """Remplace l'affichage des avertissements ; une seule fois, au démarrage."""
    global _installed
    if getattr(sys, "frozen", False):
        return
    show = warnings.showwarning

    def show_named(message, category, filename, lineno, file=None, line=None):
        if not str(message).startswith(_MESSAGE):
            show(message, category, filename, lineno, file, line)
            return
        messages = getattr(_found, "messages", None)
        if messages is not None:
            messages.append(str(message).strip())

    warnings.showwarning = show_named
    # Par défaut, Python ne signale qu'une fois un même texte : seule la
    # première BD serait nommée
    warnings.filterwarnings("always", message=_MESSAGE)
    _installed = True


def _exif_block(data):
    """Bloc EXIF d'un JPEG, ou None."""
    if data[:2] != b"\xff\xd8":
        return None
    start = data.find(b"Exif\x00\x00", 0, 200_000)
    if start < 4 or data[start - 4:start - 2] != b"\xff\xe1":
        return None
    return data[start:start - 2 + int.from_bytes(data[start - 2:start], "big")]


def name_damaged_exif(archive_path, page_name, data):
    """Écrit dans la console la BD et la page si le bloc EXIF de `data` est
    abîmé. Sans effet tant qu'install n'a pas été appelée. Ne lève jamais."""
    if not _installed or sys.stderr is None:
        return
    block = _exif_block(data)
    if block is None:
        return
    _found.messages = []
    try:
        Image.Exif().load(block)
    except Exception:
        pass  # sans conséquence : simple contrôle, la page est décodée ailleurs
    messages, _found.messages = _found.messages, None
    if messages and (archive_path, page_name) not in _named:
        _named.add((archive_path, page_name))
        try:
            print(f"{archive_path} > {page_name} : {messages[0]}", file=sys.stderr, flush=True)
        except (OSError, ValueError):
            pass  # sans conséquence : simple information de console
