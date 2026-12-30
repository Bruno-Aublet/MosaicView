"""
modules/qt/system_files.py — Fichiers système inutiles rangés dans une BD, que
les traitements par lot retirent.

Aucune dépendance Qt. Windows et macOS posent ces fichiers dans les dossiers
qu'ils affichent ; ils se retrouvent dans l'archive quand on compresse le
dossier. Sont reconnus, dans tous les sous-dossiers, casse ignorée :
  - Thumbs.db, desktop.ini et .DS_Store, d'après leur nom exact ;
  - tout le contenu d'un dossier __MACOSX ;
  - un fichier « ._nom » (copie des attributs macOS de « nom »), seulement si
    son contenu commence par la signature de ces fichiers : une vraie image
    ainsi nommée est gardée.
Aucun autre fichier n'est jamais retiré (.nfo, .txt, ComicInfo.xml…).

Fonctions publiques :
  system_files_of(archive)            archive ouverte par open_archive
  system_files_of_zip(zf)             ZIP ouvert par archive_names.open_zip
  has_system_files(path, kind)        présence dans un fichier fermé
"""

import posixpath

from modules.qt.archive_names import (IMAGE_EXTS, check_zip_member_in_file, natural_key,
                                      open_zip_member)

_NAMES = frozenset(("thumbs.db", "desktop.ini", ".ds_store"))
_MAC_FOLDER = "__macosx"
# Début d'un fichier AppleDouble
_MAC_COPY_START = b"\x00\x05\x16\x07"


def _segments(name):
    return name.replace("\\", "/").lower().rstrip("/").split("/")


def is_system_folder(name):
    """Vrai pour un dossier __MACOSX, ou situé dedans."""
    return _MAC_FOLDER in _segments(name)


def _is_system_file(name, read_start):
    """read_start(taille) : début du fichier, appelée seulement pour « ._nom »."""
    parts = _segments(name)
    if parts[-1] in _NAMES or _MAC_FOLDER in parts[:-1]:
        return True
    if not parts[-1].startswith("._"):
        return False
    try:
        return read_start(len(_MAC_COPY_START))[:len(_MAC_COPY_START)] == _MAC_COPY_START
    except Exception:
        return False    # repli : fichier gardé, la copie de la BD signalera qu'il ne se lit pas


class SystemFiles:
    """Fichiers système d'une archive ouverte.

    names        : leurs chemins, dans l'ordre de l'archive ;
    nothing_left : vrai si l'archive ne contient aucun autre fichier.

    members : ses membres, dossiers compris, gardés tant que cet objet sert
    (keeps les reconnaît par leur identité). name_of, is_dir : lecture d'un
    membre. read_start(membre, taille) : ses premiers octets."""

    def __init__(self, members, name_of, is_dir, read_start):
        self._members = list(members)
        self._name_of = name_of
        files = [m for m in self._members if not is_dir(m)]
        system = [m for m in files
                  if _is_system_file(name_of(m), lambda size, m=m: read_start(m, size))]
        self._dropped = {id(m) for m in system}
        self._dropped |= {id(m) for m in self._members
                          if is_dir(m) and is_system_folder(name_of(m))}
        self.names = tuple(name_of(m) for m in system)
        self.nothing_left = bool(system) and len(system) == len(files)
        # Pages dans l'ordre de l'ouverture : <Page Image="N"> du ComicInfo.xml
        images = sorted((m for m in files
                         if posixpath.splitext(name_of(m))[1].lower() in IMAGE_EXTS),
                        key=lambda m: natural_key(name_of(m)))
        self._image_count = len(images)
        self._removed_images = {position for position, m in enumerate(images)
                                if id(m) in self._dropped}
        from modules.qt.comic_info import comic_info_member
        self.comic_info = comic_info_member([m for m in files if id(m) not in self._dropped],
                                            name_of)

    def keeps(self, member):
        """Faux pour un fichier système, ou un dossier __MACOSX."""
        return id(member) not in self._dropped

    def clean(self, member, data):
        """Octets `data` du membre `member` à écrire dans la BD nettoyée :
        seul son ComicInfo.xml peut changer."""
        return self.clean_comic_info(data) if member is self.comic_info else data

    def clean_comic_info(self, data):
        """ComicInfo.xml `data` sans les images retirées (« ._001.jpg »), que
        l'application compte comme des pages à l'ouverture. Rendu à
        l'identique s'il ne les comptait pas."""
        if not self._removed_images or not data:
            return data
        from modules.qt.comic_info import comic_info_without_pages, parse_comic_info_xml
        try:
            described = parse_comic_info_xml(data) or {}
        except Exception:
            return data     # repli : ComicInfo.xml illisible, recopié tel quel
        pages = described.get("pages")
        count = str(len(pages)) if pages else str(described.get("page_count") or "").strip()
        if count != str(self._image_count):
            return data
        return comic_info_without_pages(data, self._removed_images,
                                        self._image_count - len(self._removed_images))


def system_files_of(archive):
    """SystemFiles d'une archive ouverte (archive_members.ArchiveReader)."""
    def read_start(member, size):
        start = archive.read_start(member, size)
        return archive.read(member) if start is None else start

    return SystemFiles(archive.members, lambda m: m.name, lambda m: m.is_dir, read_start)


def system_files_of_zip(zf):
    """SystemFiles d'un ZIP ouvert ; ses membres sont les ZipInfo de zf.infolist()."""
    def read_start(info, size):
        check_zip_member_in_file(zf, info)
        with open_zip_member(zf, info) as src:
            return src.read(size)

    return SystemFiles(zf.infolist(), lambda i: i.filename, lambda i: i.is_dir(), read_start)


def has_system_files(path, kind):
    """Vrai si la BD `path` (format réel `kind`) contient un fichier système.
    Faux si elle ne s'ouvre pas : le traitement qui suit le signalera."""
    from modules.qt.archive_members import open_archive
    try:
        with open_archive(path, kind) as archive:
            return bool(system_files_of(archive).names)
    except Exception:
        return False    # repli : archive illisible, laissée au traitement qui suit


class OnlySystemFilesError(Exception):
    """La BD ne contient que des fichiers système : elle est laissée intacte."""

    expected_error = True  # cas normal, signalé dans le journal du lot : jamais écrit dans le journal des erreurs

    def __str__(self):
        from modules.qt.localization import _
        return _("messages.errors.batch_empty_archive")
