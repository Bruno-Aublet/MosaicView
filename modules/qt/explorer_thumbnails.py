"""Vignettes de MosaicView dans l'Explorateur : installation et déclaration à
Windows de la DLL fournisseur de miniatures (thumbnail_provider/).

L'Explorateur ne charge jamais la DLL depuis le dossier de l'application :
temporaire en onefile, déplaçable en onedir, et souvent modifiable par
l'utilisateur, alors que la déclaration (HKLM) vaut pour toute la machine.
install() copie la DLL et 7z.dll dans un dossier de Program Files, que seul un
administrateur peut modifier, et c'est cette copie qui est déclarée.

install() et uninstall() écrivent dans HKLM et Program Files : elles ne
s'exécutent que dans MosaicView relancé en administrateur
(run_elevated_command, appelée par MosaicView.py avant toute interface).
status() se lit sans droits particuliers.

Sans Qt."""

import ctypes
import filecmp
import json
import os
import shutil
import sys
import traceback
import uuid
import winreg
from ctypes import wintypes

# Identifiant du fournisseur (thumbnail_provider/src/thumbnail_provider.h)
CLSID = "{8BD7A98C-D1BA-49F7-9978-6B5F7219554F}"
# Interface IThumbnailProvider : clé ShellEx qui désigne le fournisseur de
# miniatures d'une extension
THUMBNAIL_HANDLER = "{e357fccd-a995-4576-b01f-234630154e96}"
EXTENSIONS = (".cbz", ".cbr", ".cb7", ".cbt", ".epub", ".pdf", ".mobi", ".azw", ".azw3", ".prc",
              ".djvu", ".djv")

DLL_NAME = "MosaicViewThumbnails.dll"
SEVENZIP_NAME = "7z.dll"
# Fichiers livrés avec l'application (resource_path)
SHIPPED_DLL = os.path.join("thumbnail_provider", "bin", DLL_NAME)
SHIPPED_SEVENZIP = os.path.join("7zip", SEVENZIP_NAME)

# Argument de MosaicView relancé en administrateur :
# MosaicView.exe --explorer-thumbnails install|uninstall <fichier de résultat>
COMMAND_ARG = "--explorer-thumbnails"

OFF, ON, OUTDATED = "off", "on", "outdated"

_PROVIDER_NAME = "MosaicView Thumbnail Provider"
_CLSID_KEY = rf"SOFTWARE\Classes\CLSID\{CLSID}"
# Fournisseur de miniatures d'une extension remplacé par le nôtre, rétabli
# par uninstall() : une valeur par extension
_PREVIOUS_KEY = _CLSID_KEY + r"\PreviousHandlers"
# Vue 64 bits du registre, celle de l'Explorateur
_VIEW = winreg.KEY_WOW64_64KEY
# FOLDERID_ProgramFiles
_PROGRAM_FILES_ID = "{905E63B6-C1BF-494E-B29C-65B732D3D21A}"
_MOVEFILE_DELAY_UNTIL_REBOOT = 0x4


# ── Emplacements ──────────────────────────────────────────────────────────────

class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]


def _program_files():
    """Dossier Program Files 64 bits, demandé à Windows : jamais lu dans une
    variable d'environnement, modifiable par l'utilisateur."""
    value = uuid.UUID(_PROGRAM_FILES_ID)
    guid = _GUID(value.fields[0], value.fields[1], value.fields[2],
                 (ctypes.c_ubyte * 8)(*value.bytes[8:]))
    shell32 = ctypes.WinDLL("shell32")
    shell32.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(_GUID), wintypes.DWORD,
                                             wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
    shell32.SHGetKnownFolderPath.restype = ctypes.c_long
    path = ctypes.c_wchar_p()
    hr = shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(path))
    try:
        if hr != 0 or not path.value:
            raise OSError(f"SHGetKnownFolderPath: {hr & 0xFFFFFFFF:#010x}")
        return path.value
    finally:
        ctypes.windll.ole32.CoTaskMemFree(path)


def install_dir():
    """Dossier de la copie chargée par l'Explorateur."""
    return os.path.join(_program_files(), "MosaicView", "Thumbnails")


def _shipped_files():
    """(source livrée avec l'application, nom de la copie installée)"""
    from modules.qt.font_loader import resource_path
    return ((resource_path(SHIPPED_DLL), DLL_NAME),
            (resource_path(SHIPPED_SEVENZIP), SEVENZIP_NAME))


def _extension_key(ext):
    return rf"SOFTWARE\Classes\{ext}\ShellEx\{THUMBNAIL_HANDLER}"


# ── Registre ──────────────────────────────────────────────────────────────────

def _read(key, name=""):
    """Valeur texte de HKLM\\key, None si la clé ou la valeur manque."""
    try:
        with winreg.OpenKeyEx(winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_READ | _VIEW) as k:
            value, kind = winreg.QueryValueEx(k, name)
    except OSError:
        return None
    return value if kind in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) else None


def _write(key, values):
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_WRITE | _VIEW) as k:
        for name, value in values.items():
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)


def _delete_tree(key):
    """Supprime HKLM\\key et ses sous-clés ; rien si elle manque."""
    try:
        with winreg.OpenKeyEx(winreg.HKEY_LOCAL_MACHINE, key, 0,
                              winreg.KEY_READ | winreg.KEY_WRITE | _VIEW) as k:
            while True:
                try:
                    child = winreg.EnumKey(k, 0)
                except OSError:
                    break
                _delete_tree(key + "\\" + child)
    except FileNotFoundError:
        return
    winreg.DeleteKeyEx(winreg.HKEY_LOCAL_MACHINE, key, _VIEW, 0)


def _previous_handlers():
    handlers = {}
    try:
        with winreg.OpenKeyEx(winreg.HKEY_LOCAL_MACHINE, _PREVIOUS_KEY, 0,
                              winreg.KEY_READ | _VIEW) as k:
            index = 0
            while True:
                try:
                    name, value, kind = winreg.EnumValue(k, index)
                except OSError:
                    break
                if kind == winreg.REG_SZ:
                    handlers[name] = value
                index += 1
    except FileNotFoundError:
        pass  # repli : aucun fournisseur remplacé à rétablir
    return handlers


def _is_ours(value):
    return value is not None and value.strip().upper() == CLSID


def _notify_explorer():
    """Fait relire les déclarations par l'Explorateur sans redémarrage."""
    SHCNE_ASSOCCHANGED = 0x08000000
    SHCNF_IDLIST = 0x0000
    try:
        ctypes.windll.shell32.SHChangeNotify(SHCNE_ASSOCCHANGED, SHCNF_IDLIST, None, None)
    except Exception:
        pass  # sans conséquence : l'Explorateur verra la déclaration à son prochain rafraîchissement


# ── Fichiers ──────────────────────────────────────────────────────────────────

def _remove(path):
    """Supprime `path`. Un fichier chargé par l'Explorateur ne se supprime pas :
    il l'est au prochain redémarrage. Rend False dans ce cas. Jamais appelée
    sur le nom d'un fichier installé (voir _discard)."""
    try:
        os.remove(path)
        return True
    except FileNotFoundError:
        return True
    except OSError:
        if not ctypes.windll.kernel32.MoveFileExW(path, None, _MOVEFILE_DELAY_UNTIL_REBOOT):
            raise
        return False


def _set_aside(path):
    """Renomme `path` en un nom .old libre, et rend ce nom. Une DLL chargée
    ne peut être ni écrasée ni supprimée, mais peut être renommée."""
    old = path + ".old"
    index = 1
    while os.path.exists(old):
        index += 1
        old = f"{path}.{index}.old"
    os.replace(path, old)
    return old


def _discard(path):
    """Supprime le fichier installé `path`. S'il est chargé, il est mis de
    côté (_set_aside) puis supprimé au prochain redémarrage : une suppression
    différée vise un nom, et viserait sinon le fichier d'une réactivation
    faite avant ce redémarrage. Rend False dans ce cas."""
    try:
        os.remove(path)
        return True
    except FileNotFoundError:
        return True
    except OSError:
        return _remove(_set_aside(path))


def _put_file(source, dest):
    """Copie `source` en `dest`, l'ancienne copie étant supprimée comme par
    _discard. Rend False si elle ne le sera qu'au prochain redémarrage."""
    if os.path.isfile(dest) and filecmp.cmp(source, dest, shallow=False):
        return True
    new = dest + ".new"
    shutil.copyfile(source, new)
    if not os.path.exists(dest):
        os.replace(new, dest)
        return True
    old = _set_aside(dest)
    try:
        os.replace(new, dest)
    except OSError:
        os.replace(old, dest)
        raise
    return _remove(old)


def _remove_leftovers(folder):
    """Copies remplacées (.old) ou interrompues (.new) d'un passage précédent.
    Rend False si l'une ne sera supprimée qu'au redémarrage."""
    done = True
    for name in os.listdir(folder):
        if name.endswith((".old", ".new")):
            done = _remove(os.path.join(folder, name)) and done
    return done


# ── Installation ──────────────────────────────────────────────────────────────

def install():
    """Copie la DLL et 7z.dll dans install_dir(), puis les déclare pour
    EXTENSIONS. Un autre fournisseur de miniatures d'une de ces extensions est
    gardé pour être rétabli par uninstall(). Rend False si un ancien fichier
    encore chargé ne sera supprimé qu'au prochain redémarrage. Administrateur
    seulement."""
    folder = install_dir()
    os.makedirs(folder, exist_ok=True)
    # Un reste encore chargé était déjà promis au redémarrage par un passage
    # précédent : il ne rend pas cette installation incomplète
    _remove_leftovers(folder)
    done = True
    for source, name in _shipped_files():
        if not os.path.isfile(source):
            raise FileNotFoundError(source)
        done = _put_file(source, os.path.join(folder, name)) and done

    _write(_CLSID_KEY, {"": _PROVIDER_NAME,
                        "SevenZipDll": os.path.join(folder, SEVENZIP_NAME)})
    _write(_CLSID_KEY + r"\InprocServer32", {"": os.path.join(folder, DLL_NAME),
                                             "ThreadingModel": "Apartment"})
    for ext in EXTENSIONS:
        current = _read(_extension_key(ext))
        if current and not _is_ours(current):
            _write(_PREVIOUS_KEY, {ext: current})
        _write(_extension_key(ext), {"": CLSID})
    _notify_explorer()
    return done


def uninstall():
    """Retire les déclarations (en rétablissant un fournisseur remplacé, s'il
    est toujours là), puis les fichiers et le dossier. Rend False si un
    fichier encore chargé ne sera supprimé qu'au prochain redémarrage.
    Administrateur seulement."""
    previous = _previous_handlers()
    for ext in EXTENSIONS:
        key = _extension_key(ext)
        if not _is_ours(_read(key)):
            continue
        handler = previous.get(ext)
        if handler and _read(rf"SOFTWARE\Classes\CLSID\{handler}\InprocServer32") is not None:
            _write(key, {"": handler})
        else:
            _delete_tree(key)
    _delete_tree(_CLSID_KEY)
    _notify_explorer()

    folder = install_dir()
    if not os.path.isdir(folder):
        return True
    done = _remove_leftovers(folder)
    for name in (DLL_NAME, SEVENZIP_NAME):
        done = _discard(os.path.join(folder, name)) and done
    # Seulement nos fichiers : un dossier qui contient autre chose reste
    for path in (folder, os.path.dirname(folder)):
        try:
            os.rmdir(path)
        except OSError:
            if path == folder and not done:
                # vide au redémarrage, une fois les DLL chargées supprimées
                ctypes.windll.kernel32.MoveFileExW(path, None, _MOVEFILE_DELAY_UNTIL_REBOOT)
            break
    return done


def status():
    """OFF : pas de vignettes MosaicView. ON : déclarées et à jour.
    OUTDATED : déclarées, mais incomplètes, ailleurs qu'à install_dir(), ou
    avec des fichiers différents de ceux livrés avec l'application ;
    install() les remet en état."""
    registered = _read(_CLSID_KEY + r"\InprocServer32")
    if registered is None:
        return OFF
    try:
        folder = install_dir()
        if os.path.normcase(registered) != os.path.normcase(os.path.join(folder, DLL_NAME)):
            return OUTDATED
        sevenzip = _read(_CLSID_KEY, "SevenZipDll") or ""
        if os.path.normcase(sevenzip) != os.path.normcase(os.path.join(folder, SEVENZIP_NAME)):
            return OUTDATED
        if not all(_is_ours(_read(_extension_key(ext))) for ext in EXTENSIONS):
            return OUTDATED
        for source, name in _shipped_files():
            installed = os.path.join(folder, name)
            if not (os.path.isfile(source) and os.path.isfile(installed)
                    and filecmp.cmp(source, installed, shallow=False)):
                return OUTDATED
    except OSError:
        return OUTDATED
    return ON


# ── MosaicView relancé en administrateur ─────────────────────────────────────

def run_elevated_command(args):
    """args : [« install » ou « uninstall », fichier de résultat]. Écrit dans
    le fichier de résultat un JSON lu par l'application : ok, done (False :
    redémarrage nécessaire pour finir), error (texte brut de l'exception, ou
    None), unexpected (défaut du programme plutôt qu'échec du disque ou du
    registre) et trace. Rend le code de sortie du process."""
    if len(args) != 2 or args[0] not in ("install", "uninstall"):
        return 2
    action, result_path = args
    result = {"ok": False, "done": True, "error": None, "unexpected": False, "trace": ""}
    try:
        result["done"] = install() if action == "install" else uninstall()
        result["ok"] = True
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
        result["unexpected"] = not isinstance(e, OSError)
        result["trace"] = "".join(traceback.format_exception(type(e), e, e.__traceback__))
    try:
        with _open_result_file(result_path) as f:
            json.dump(result, f)
    except OSError:
        return 3
    return 0 if result["ok"] else 1


_GENERIC_WRITE = 0x40000000
_OPEN_EXISTING = 3
_FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
_FILE_ATTRIBUTE_DIRECTORY = 0x10
_FILE_ATTRIBUTE_REPARSE_POINT = 0x400
_INVALID_HANDLE = wintypes.HANDLE(-1).value


class _FileInfo(ctypes.Structure):
    _fields_ = [("dwFileAttributes", wintypes.DWORD), ("ftCreationTime", wintypes.FILETIME),
                ("ftLastAccessTime", wintypes.FILETIME), ("ftLastWriteTime", wintypes.FILETIME),
                ("dwVolumeSerialNumber", wintypes.DWORD), ("nFileSizeHigh", wintypes.DWORD),
                ("nFileSizeLow", wintypes.DWORD), ("nNumberOfLinks", wintypes.DWORD),
                ("nFileIndexHigh", wintypes.DWORD), ("nFileIndexLow", wintypes.DWORD)]


def _comparable_path(path):
    """Chemin complet aux noms longs (un dossier temporaire est souvent donné
    sous sa forme abrégée, PROPRI~1), sans préfixe \\\\?\\, casse ignorée."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetLongPathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    kernel32.GetLongPathNameW.restype = wintypes.DWORD
    path = os.path.abspath(path)
    buffer = ctypes.create_unicode_buffer(32768)
    if kernel32.GetLongPathNameW(path, buffer, len(buffer)):
        path = buffer.value
    if path.startswith("\\\\?\\"):
        path = path[4:]
    return os.path.normcase(os.path.normpath(path))


def _open_result_file(path):
    """Fichier de résultat ouvert en écriture par le process administrateur.
    Son chemin vient du process non administrateur, dans un dossier que
    l'utilisateur contrôle : un programme qui tourne sous son compte peut y
    mettre, à la place du fichier vide créé par l'application, un lien vers
    un fichier protégé, que le process administrateur viderait. Le fichier
    n'est accepté que s'il est encore ce fichier : ni lien ni jonction (sur
    lui ou sur un de ses dossiers), un seul nom, vide. Lève OSError sinon."""
    import msvcrt
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                     wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.GetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.POINTER(_FileInfo)]
    kernel32.GetFileInformationByHandle.restype = wintypes.BOOL
    kernel32.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD,
                                                   wintypes.DWORD]
    kernel32.GetFinalPathNameByHandleW.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    # Partage refusé : personne ne remplace le fichier pendant l'écriture
    handle = kernel32.CreateFileW(os.path.abspath(path), _GENERIC_WRITE, 0, None, _OPEN_EXISTING,
                                  _FILE_FLAG_OPEN_REPARSE_POINT, None)
    if handle is None or handle == _INVALID_HANDLE:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        info = _FileInfo()
        if not kernel32.GetFileInformationByHandle(handle, ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        buffer = ctypes.create_unicode_buffer(32768)
        if not kernel32.GetFinalPathNameByHandleW(handle, buffer, len(buffer), 0):
            raise ctypes.WinError(ctypes.get_last_error())
        refused = (info.dwFileAttributes & (_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY)
                   or info.nNumberOfLinks != 1
                   or info.nFileSizeHigh or info.nFileSizeLow
                   or _comparable_path(buffer.value) != _comparable_path(path))
        if refused:
            raise OSError(f"result file refused: {path}")
        fd = msvcrt.open_osfhandle(handle, os.O_WRONLY)
    except BaseException:
        kernel32.CloseHandle(handle)
        raise
    return os.fdopen(fd, "w", encoding="utf-8")
