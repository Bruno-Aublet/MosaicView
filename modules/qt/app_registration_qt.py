# ═══════════════════════════════════════════════════════════════════════════════
# Déclaration silencieuse de l'application dans le registre (HKCU)
#
# Objectif unique : que MosaicView apparaisse dans la liste « Ouvrir avec »
# de l'Explorateur Windows. On écrit exactement la clé que Windows crée
# lui-même quand l'utilisateur choisit un exe via « Ouvrir avec » :
#
#   HKCU\Software\Classes\Applications\MosaicView.exe\shell\open\command
#     (default) = "<chemin de l'exe>" "%1"
#
# Plus deux compléments sur la même branche : FriendlyAppName (affiche
# « MosaicView » au lieu de « MosaicView.exe » dans la liste) et
# SupportedTypes (liste des extensions pour lesquelles MosaicView est mis
# en avant dans « Ouvrir avec » — voir l'avertissement sur _SUPPORTED_EXTS),
# et DefaultIcon (icône de l'exe).
#
# Pour les formats propres à MosaicView (_OWN_EXTS : bibliothèques .mvdb, tags
# .mvtags) : une fiche « MosaicView.mvdb » ou « MosaicView.mvtags » (icône +
# ouverture) déclarée par défaut pour l'extension, et l'icône ajoutée à la
# fiche que Windows a créée si l'utilisateur avait déjà choisi l'exe à la main
# (_choice_root).
#
# Aucun choix par défaut n'est écrit : UserChoice est verrouillé par Windows,
# seulement lu ici.
# ═══════════════════════════════════════════════════════════════════════════════
import os
import sys

_APP_ROOT_KEY = r"Software\Classes\Applications\MosaicView.exe"
_APP_KEY = _APP_ROOT_KEY + r"\shell\open\command"
_SUPPORTED_KEY = _APP_ROOT_KEY + r"\SupportedTypes"
_FRIENDLY_NAME = "MosaicView"  # nom affiché dans « Ouvrir avec » (sans .exe)
# Types déclarés « pertinents » (mise en avant dans « Ouvrir avec »).
# ATTENTION : cette liste est exhaustive aux yeux de Windows — un type absent
# fait DISPARAÎTRE MosaicView du menu immédiat « Ouvrir avec » de ce type.
_SUPPORTED_EXTS = (
    ".mvdb", ".mvtags",
    ".cbz", ".cbr", ".cb7", ".cbt", ".epub", ".pdf",
    ".mobi", ".azw", ".azw3", ".prc", ".djvu", ".djv",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp",
    ".tiff", ".tif", ".ico", ".avif", ".jfif", ".pjpeg", ".pjp",
)
# Formats propres à MosaicView, ouverts par lui par défaut. Leur fiche (ProgID),
# « MosaicView.mvdb » pour .mvdb, porte leur icône.
_OWN_EXTS = (".mvdb", ".mvtags")


def _set_value(path, name, value):
    """Écrit une valeur texte de HKCU si elle diffère ; True si écrite."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            current, _type = winreg.QueryValueEx(key, name)
        if current == value:
            return False
    except OSError:
        pass  # repli : clé ou valeur absente, écrite ci-dessous
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
    return True


def _read_value(path, name):
    """Valeur de HKCU, ou None si la clé ou la valeur est absente."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def _command_exe_name(command):
    """Nom de l'exe lancé par une commande « "exe" "%1" » (en minuscules)."""
    command = (command or "").strip()
    if command.startswith('"'):
        exe = command[1:].split('"', 1)[0]
    else:
        exe = command.split(" ", 1)[0]
    return os.path.basename(exe).lower()


def _choice_root(ext):
    """Clé de la fiche que Windows utilise réellement pour `ext` (_OWN_EXTS),
    si c'est une fiche créée par Windows qui lance un exe MosaicView.

    Quand l'utilisateur a choisi l'exe à la main pour les .mvdb, Windows
    crée sa propre fiche (ProgID, ex. « mvdb_auto_file ») et la retient
    dans UserChoice, qui passe avant toute déclaration de l'application et
    ne peut pas être modifié. Cette fiche n'a pas d'icône : on lui ajoute
    celle de MosaicView. UserChoice n'est que lu, jamais écrit."""
    prog_id = _read_value("Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\FileExts\\"
                          + ext + "\\UserChoice", "ProgId")
    if not prog_id or prog_id in (_FRIENDLY_NAME + ext, "Applications\\MosaicView.exe"):
        return None
    root = "Software\\Classes\\" + prog_id
    command = _read_value(root + "\\shell\\open\\command", None)
    name = _command_exe_name(command)
    if not (name.startswith("mosaicview") and name.endswith(".exe")):
        return None
    return root


def ensure_app_registered():
    """Déclare l'exe courant dans le registre si nécessaire (idempotent).

    Ne fait rien hors mode compilé (PyInstaller). Silencieux en cas
    d'échec : ne doit jamais perturber le lancement de l'application."""
    try:
        if not getattr(sys, "frozen", False):
            return  # mode développement (script) : pas de déclaration

        exe = os.path.abspath(sys.executable)
        expected = f'"{exe}" "%1"'
        icon = f'"{exe}",0'

        changed = False
        changed |= _set_value(_APP_KEY, None, expected)
        changed |= _set_value(_APP_ROOT_KEY, "FriendlyAppName", _FRIENDLY_NAME)
        changed |= _set_value(_APP_ROOT_KEY + r"\DefaultIcon", None, icon)
        for ext in _SUPPORTED_EXTS:
            changed |= _set_value(_SUPPORTED_KEY, ext, "")

        # Fiche de chaque format propre à MosaicView : icône et ouverture,
        # déclarée comme fiche par défaut de l'extension.
        for ext in _OWN_EXTS:
            prog_id = _FRIENDLY_NAME + ext
            prog_root = "Software\\Classes\\" + prog_id
            ext_root = "Software\\Classes\\" + ext
            changed |= _set_value(prog_root + r"\DefaultIcon", None, icon)
            changed |= _set_value(prog_root + r"\shell\open\command", None, expected)
            changed |= _set_value(ext_root, None, prog_id)
            changed |= _set_value(ext_root + r"\OpenWithProgids", prog_id, "")

            choice_root = _choice_root(ext)
            if choice_root:
                changed |= _set_value(choice_root + r"\DefaultIcon", None, icon)

        if not changed:
            return

        # Notifie l'Explorateur du changement (rafraîchit « Ouvrir avec »)
        try:
            import ctypes
            SHCNE_ASSOCCHANGED = 0x08000000
            SHCNF_IDLIST = 0x0000
            ctypes.windll.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)
        except Exception:
            pass  # sans conséquence : l'Explorateur verra la déclaration à son prochain rafraîchissement
    except Exception:
        pass  # sans conséquence : la déclaration est une commodité, pas un prérequis au lancement
