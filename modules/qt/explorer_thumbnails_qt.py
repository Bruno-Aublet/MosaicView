"""Vignettes de BD dans l'Explorateur : commandes du menu Système et
proposition de mise à jour au démarrage.

Activer, mettre à jour ou désactiver écrit dans Program Files et HKLM : ces
commandes relancent MosaicView en administrateur (explorer_thumbnails.
run_elevated_command, appelée par MosaicView.py avant toute interface), qui
écrit son résultat dans un fichier JSON. L'application attend la fin de ce
process sans se bloquer (QTimer), puis affiche le résultat. Une seule
commande à la fois pour toute l'application : les vignettes valent pour tout
l'ordinateur, pas pour un panneau."""

import ctypes
import json
import os
import sys
import tempfile
from ctypes import wintypes

from PySide6.QtCore import QTimer

from modules.qt import explorer_thumbnails as _thumbs
from modules.qt.localization import _

TITLE_KEY = "dialogs.explorer_thumbnails.title"
# Version de MosaicView pour laquelle la mise à jour a déjà été proposée au
# démarrage : proposée une seule fois par version
_OFFERED_KEY = "explorer_thumbnails_offered"
_OFFER_DELAY_MS = 3000
_POLL_MS = 250

_SEE_MASK_NOCLOSEPROCESS = 0x00000040
_SEE_MASK_FLAG_NO_UI = 0x00000400
_SW_HIDE = 0
_ERROR_CANCELLED = 1223
_WAIT_OBJECT_0 = 0


class _ShellExecuteInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong),
                ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR),
                ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int),
                ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE),
                ("hProcess", wintypes.HANDLE)]


_running = None  # _ElevatedRun en cours, None sinon


def is_running():
    return _running is not None


def menu_entries():
    """[(clé du libellé, action)] des entrées du menu Système, selon l'état
    des vignettes : activer ; désactiver ; ou mettre à jour et désactiver."""
    state = _thumbs.status()
    if state == _thumbs.OFF:
        return [("menu.explorer_thumbnails_on", "install")]
    if state == _thumbs.ON:
        return [("menu.explorer_thumbnails_off", "uninstall")]
    return [("menu.explorer_thumbnails_update", "install"),
            ("menu.explorer_thumbnails_off", "uninstall")]


def _on_app(dialog, main_window):
    """Prépare une fenêtre des vignettes, qui concerne toute l'application et
    pas un panneau : centrée sur la fenêtre principale, sans jamais prendre
    le clavier à l'utilisateur, quel que soit le panneau où il travaille.
    Rend la fenêtre, à afficher ensuite (show_nonmodal ou ask_async)."""
    dialog.set_center_widget(main_window)
    dialog.set_without_focus()
    return dialog


def run_command(main_window, action):
    """Commande du menu : « install » (activer ou mettre à jour) ou
    « uninstall ». Ses fenêtres ont pour parent la fenêtre principale."""
    global _running
    if _running is not None:
        return
    run = _ElevatedRun(main_window, action, _thumbs.status())
    try:
        started = run.start()
    except OSError:
        from modules.qt.dialogs_qt import ErrorDialog
        from modules.qt.temp_files import exception_text
        error = exception_text(sys.exc_info()[1])
        _on_app(ErrorDialog(main_window, TITLE_KEY,
                            lambda e=error: _("dialogs.explorer_thumbnails.failed", error=e)),
                main_window).show_nonmodal()
        return
    if started:
        _running = run


def offer_update_on_startup(main_window):
    """Au démarrage : si les vignettes installées ne sont plus celles de
    cette version de MosaicView, propose une fois de les mettre à jour."""
    QTimer.singleShot(_OFFER_DELAY_MS, lambda: _offer_update(main_window))


def _offer_update(main_window):
    import MosaicView as _main
    from modules.qt.config_manager import get_config_manager
    version = getattr(_main, "__version__", "")
    config = get_config_manager()
    if _running is not None or config.get(_OFFERED_KEY) == version:
        return
    if _thumbs.status() != _thumbs.OUTDATED:
        return
    config.set(_OFFERED_KEY, version)
    from modules.qt.dialogs_qt import ConfirmDialog
    _on_app(ConfirmDialog(main_window, TITLE_KEY, "dialogs.explorer_thumbnails.update_offer",
                          ok_key="buttons.install", cancel_key="buttons.not_now"),
            main_window).ask_async(lambda yes: yes and run_command(main_window, "install"))


def _command_line(action, result_path):
    """(programme, arguments, dossier) de MosaicView relancé pour `action`.
    En mode développement, le script est relancé par le même Python, depuis
    son dossier : resource_path y lit les fichiers livrés."""
    args = f'{_thumbs.COMMAND_ARG} {action} "{result_path}"'
    if getattr(sys, "frozen", False):
        return sys.executable, args, os.path.dirname(sys.executable)
    import MosaicView as _main
    script = os.path.abspath(_main.__file__)
    return sys.executable, f'"{script}" {args}', os.path.dirname(script)


class _ElevatedRun:
    """MosaicView relancé en administrateur, suivi jusqu'à sa fin."""

    def __init__(self, main_window, action, previous_status):
        self._main_window = main_window
        self._action = action
        self._previous = previous_status
        self._handle = None
        self._result_path = None
        self._timer = None

    def start(self):
        """Lance le process. Rend False si l'utilisateur a refusé
        l'autorisation de Windows (rien n'est modifié)."""
        fd, self._result_path = tempfile.mkstemp(prefix="MosaicView_thumbnails_", suffix=".json")
        os.close(fd)
        program, args, folder = _command_line(self._action, self._result_path)
        info = _ShellExecuteInfo()
        info.cbSize = ctypes.sizeof(info)
        info.fMask = _SEE_MASK_NOCLOSEPROCESS | _SEE_MASK_FLAG_NO_UI
        info.hwnd = int(self._main_window.winId())
        info.lpVerb = "runas"
        info.lpFile = program
        info.lpParameters = args
        info.lpDirectory = folder
        info.nShow = _SW_HIDE
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_ShellExecuteInfo)]
        shell32.ShellExecuteExW.restype = wintypes.BOOL
        if not shell32.ShellExecuteExW(ctypes.byref(info)):
            code = ctypes.get_last_error()
            self._remove_result_file()
            if code == _ERROR_CANCELLED:
                return False
            raise ctypes.WinError(code)
        self._handle = info.hProcess
        self._timer = QTimer()
        self._timer.timeout.connect(self._poll)
        self._timer.start(_POLL_MS)
        return True

    def _poll(self):
        kernel32 = ctypes.windll.kernel32
        if kernel32.WaitForSingleObject(self._handle, 0) != _WAIT_OBJECT_0:
            return
        self._timer.stop()
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(self._handle, ctypes.byref(code)):
            code.value = 0xFFFFFFFF
        kernel32.CloseHandle(self._handle)
        self._handle = None
        result = self._read_result()
        self._remove_result_file()
        global _running
        if _running is self:
            _running = None
        self._show_result(code.value, result)

    def _read_result(self):
        try:
            with open(self._result_path, encoding="utf-8") as f:
                result = json.load(f)
            return result if isinstance(result, dict) else None
        except (OSError, ValueError):
            return None  # repli : seul le code de sortie est connu

    def _remove_result_file(self):
        try:
            os.remove(self._result_path)
        except OSError:
            pass  # sans conséquence : fichier vide ou de quelques octets dans le dossier temporaire

    def _show_result(self, code, result):
        from modules.qt.dialogs_qt import ErrorDialog, InfoDialog
        from shiboken6 import isValid
        main_window = self._main_window
        # Fenêtre principale détruite : application en cours de fermeture,
        # aucun message à afficher (une erreur imprévue est journalisée)
        shown = isValid(main_window)
        if result is None or not result.get("ok"):
            # Texte brut de l'exception du process administrateur, sinon son
            # seul code de sortie (résultat illisible)
            raw = (result or {}).get("error")

            def failure(raw=raw, c=code):
                error = raw or _("dialogs.explorer_thumbnails.exit_code", code=c)
                return _("dialogs.explorer_thumbnails.failed", error=error)
            if result and result.get("unexpected"):
                from modules.qt.error_log import log_handled_trace
                log_handled_trace(result.get("trace") or raw, lambda: _(TITLE_KEY), failure)
            if shown:
                _on_app(ErrorDialog(main_window, TITLE_KEY, failure), main_window).show_nonmodal()
            return
        if not shown:
            return
        # Fichier installé encore ouvert par l'Explorateur : supprimé au
        # prochain redémarrage (explorer_thumbnails._discard), ce que le
        # message annonce. Une activation ne peut laisser que des fichiers
        # d'une version précédente, comme une mise à jour.
        if self._action == "uninstall":
            key = "dialogs.explorer_thumbnails.uninstalled"
            restart_key = "dialogs.explorer_thumbnails.restart_uninstall"
        else:
            key = ("dialogs.explorer_thumbnails.installed" if self._previous == _thumbs.OFF
                   else "dialogs.explorer_thumbnails.updated")
            restart_key = "dialogs.explorer_thumbnails.restart_update"
        if result.get("done", True):
            restart_key = None

        def message(k=key, r=restart_key):
            text = _(k)
            if r:
                text += "\n\n" + _(r)
            return text
        _on_app(InfoDialog(main_window, TITLE_KEY, message), main_window).show_nonmodal()
