"""
modules/qt/page_tags.py — Tags à supprimer des BD (sans Qt).

Un tag est une page que des scanneurs ajoutent à une BD pour signer leur
travail. L'utilisateur donne ces pages à l'application, qui les garde pour les
reconnaître dans d'autres BD : une page n'est un tag que si son image est
strictement identique, à l'octet près, à celle d'un tag enregistré. Son nom et
sa place dans la BD ne comptent pas, ni, pour un JPEG, les informations annexes
de son fichier (image_part) : des outils y inscrivent une date propre à chaque
BD, et la même page a alors autant de versions que de dates.

Chaque tag est un fichier de %APPDATA%\\MosaicView\\tags, copie exacte de la
page, nommé d'après son empreinte SHA-256 et son vrai format
(« <empreinte>.jpg ») : une page déjà enregistrée ne l'est jamais deux fois, et
un fichier modifié depuis se reconnaît à son empreinte (read_tag). Un tag n'est
donc jamais modifié, sous peine de ne plus rien reconnaître.
"""

import hashlib
import os
import re
import zlib
from collections import namedtuple

from modules.qt.archive_members import open_archive
from modules.qt.archive_names import (ArchiveRefusedError, IMAGE_EXTS, MAX_MEMBER_SIZE,
                                      name_for_real_format)
from modules.qt.config_manager import default_config_dir
from modules.qt.converted_cbz import write_cbz
from modules.qt.entries import (create_centered_thumbnail, open_checked_image, oriented_size,
                                to_screen_mode)
from modules.qt.undo_redo import has_entry_key
from modules.qt.utils import replace_file_atomically

# digest : empreinte SHA-256 ; size : poids en octets ; added : date d'ajout
Tag = namedtuple("Tag", "digest path size added")

# ext : extension du vrai format ; width, height : dans le sens d'affichage ;
# uniform : page unie ; thumb : vignette PIL ; image : empreinte de l'image seule
# (image_digest_of), la même pour toutes les versions d'un tag
ExaminedPage = namedtuple("ExaminedPage", "ext width height uniform thumb image")

# Informations annexes d'une page, au plus, pour que le lot la compare à un tag :
# au-delà, son poids l'écarte sans qu'elle soit lue. Plus grand, le lot lirait
# beaucoup plus de pages ordinaires
MAX_ANNEX_SIZE = 64 * 1024

# Segments d'un JPEG sans effet sur l'image : APP0 à APP15 (Exif, XMP, profil…)
# et commentaire. APP14 (Adobe) est gardé : il dit comment lire les couleurs
_JPEG_START = b"\xff\xd8"
_JPEG_ANNEXES = (set(range(0xE0, 0xF0)) - {0xEE}) | {0xFE}

# Fichier d'export et d'import, et poids total de ses pages : elles restent en
# mémoire tant qu'elles sont proposées à l'ajout
TAGS_EXT = ".mvtags"
MAX_TAGS_FILE_SIZE = 1024 * 1024 * 1024

_TAG_FILE = re.compile(r"([0-9a-f]{64})(\.[a-z0-9]+)")

# Écart maximal d'une couleur dans une page unie : la compression JPEG fait
# varier un peu les pixels d'une page blanche
_UNIFORM_SPREAD = 16


class DamagedTagError(Exception):
    """Le fichier du tag n'a plus le contenu qui a été enregistré."""
    expected_error = True


def tags_dir():
    return os.path.join(default_config_dir(), "tags")


def digest_of(data):
    return hashlib.sha256(data).hexdigest()


def _jpeg_header(data):
    """(en-tête du JPEG `data` sans ses informations annexes, position des
    données de l'image), ou None si ce n'est pas un JPEG, ou si son en-tête est
    abîmé ou incomplet."""
    if data[:2] != _JPEG_START:
        return None
    kept, position = [_JPEG_START], 2
    while len(data) >= position + 4 and data[position] == 0xFF:
        marker = data[position + 1]
        if marker == 0xDA:      # début des données de l'image
            return b"".join(kept), position
        end = position + 2 + int.from_bytes(data[position + 2:position + 4], "big")
        if not 0xC0 <= marker <= 0xFE or 0xD0 <= marker <= 0xD9 or not position + 4 <= end <= len(data):
            return None
        if marker not in _JPEG_ANNEXES:
            kept.append(data[position:end])
        position = end
    return None


def image_part(data):
    """Octets de la page `data` sans ses informations annexes (date,
    résolution, commentaires…) pour un JPEG ; tous ses octets pour un autre
    format, ou pour un JPEG à l'en-tête abîmé."""
    header = _jpeg_header(data)
    return data if header is None else header[0] + data[header[1]:]


def image_digest_of(data):
    return digest_of(image_part(data))


def list_tags():
    """Tags enregistrés, le plus récent d'abord. Leur contenu n'est pas relu :
    voir read_tag."""
    try:
        files = list(os.scandir(tags_dir()))
    except FileNotFoundError:
        return []
    tags = []
    for file in files:
        name = _TAG_FILE.fullmatch(file.name)
        if name and name.group(2) in IMAGE_EXTS and file.is_file():
            info = file.stat()
            tags.append(Tag(name.group(1), file.path, info.st_size, info.st_mtime))
    return sorted(tags, key=lambda tag: tag.added, reverse=True)


def read_tag(tag):
    """Contenu du tag ; DamagedTagError s'il n'est plus celui enregistré."""
    data = read_image_file(tag.path)
    if digest_of(data) != tag.digest:
        raise DamagedTagError(tag.path)
    return data


def read_image_file(path):
    """Contenu d'un fichier donné par l'utilisateur, refusé au-delà de la
    taille acceptée pour une page."""
    if os.path.getsize(path) > MAX_MEMBER_SIZE:
        raise ValueError(f"{path}: more than {MAX_MEMBER_SIZE} bytes")
    with open(path, "rb") as f:
        return f.read()


def add_tag(data, ext):
    """Enregistre la page `data` (extension `ext`, examine_page) et rend son
    Tag. Un fichier abîmé du même tag est remplacé."""
    os.makedirs(tags_dir(), exist_ok=True)
    digest = digest_of(data)
    path = os.path.join(tags_dir(), digest + ext)

    def write(tmp_path):
        with open(tmp_path, "wb") as f:
            f.write(data)

    replace_file_atomically(path, write)
    info = os.stat(path)
    return Tag(digest, path, info.st_size, info.st_mtime)


def delete_tag(tag):
    """Supprime définitivement le tag. Déjà absent : rien à faire."""
    try:
        os.remove(tag.path)
    except FileNotFoundError:
        pass


class TagIndex:
    """Ce qui sert à chercher des tags dans une BD : digests, empreintes de
    l'image seule (image_digest_of), qui décident seules qu'une page est un tag
    (recognizes). Le reste écarte des pages sans les lire en entier : crcs
    (CRC-32 du fichier du tag, inscrit dans un ZIP) et sizes (son poids), pour
    une copie exacte ; jpegs, en-tête et poids de l'image seule, pour une autre
    version d'un tag JPEG."""

    def __init__(self, contents=()):
        self.digests, self.crcs, self.sizes, self.jpegs = set(), set(), set(), set()
        for data in contents:
            self.add(data)

    def add(self, data):
        self.digests.add(image_digest_of(data))
        self.crcs.add(zlib.crc32(data))
        self.sizes.add(len(data))
        header = _jpeg_header(data)
        if header is not None:
            self.jpegs.add((header[0], len(header[0]) + len(data) - header[1]))

    def recognizes(self, data):
        """Vrai si l'image de la page `data` est, à l'octet près, celle d'un
        tag."""
        return image_digest_of(data) in self.digests

    def may_be_version(self, size):
        """Vrai si une page de `size` octets peut être une version d'un tag
        JPEG : le poids de son image, plus des informations annexes."""
        return any(0 <= size - image_size <= MAX_ANNEX_SIZE for _header, image_size in self.jpegs)

    def start_size(self):
        """Octets à lire au début d'une page pour starts_like_version."""
        return MAX_ANNEX_SIZE + 4 + max((len(header) for header, _size in self.jpegs), default=0)

    def starts_like_version(self, start, size):
        """Vrai si la page de `size` octets qui commence par `start` a l'en-tête
        d'un tag JPEG et une image de même poids."""
        header = _jpeg_header(start)
        return header is not None and (header[0], len(header[0]) + size - header[1]) in self.jpegs


def tag_index():
    """TagIndex des tags enregistrés, et nombre de tags abîmés, laissés de
    côté."""
    index, damaged = TagIndex(), 0
    for tag in list_tags():
        try:
            index.add(read_tag(tag))
        except (DamagedTagError, OSError, ValueError):
            damaged += 1
    return index, damaged


def entries_that_are_tags(entries):
    """Parmi les entrées `entries` d'un document ouvert, celles dont l'image
    actuelle est, à l'octet près, celle d'un tag enregistré."""
    index, _damaged = tag_index()
    return [entry for entry in entries
            if entry.get("bytes") and not entry.get("is_corrupted")
            and index.recognizes(entry["bytes"])]


def _check_tags_file_size(size):
    if size > MAX_TAGS_FILE_SIZE:
        raise ArchiveRefusedError(f"tags: more than {MAX_TAGS_FILE_SIZE} bytes")


def export_tags(path):
    """Copie tous les tags dans le fichier `path` (TAGS_EXT : un ZIP de leurs
    fichiers). Rend (tags écrits, tags abîmés laissés de côté) ; DamagedTagError
    si aucun tag n'est lisible."""
    tags = list_tags()
    size = sum(tag.size for tag in tags)
    _check_tags_file_size(size)
    damaged = 0
    with write_cbz(path, needed=22 + size + 300 * len(tags)) as target:
        for tag in tags:
            try:
                data = read_tag(tag)
            except DamagedTagError:
                damaged += 1
                continue
            target.writestr(os.path.basename(tag.path), data)
        if not target.written_files:
            raise DamagedTagError(path)
        written = target.written_files
    return written, damaged


def read_tags_file(path):
    """Pages d'un fichier de tags, une à une : (nombre total, nom, lecture),
    lecture() rendant les octets de la page. Le fichier peut venir de
    n'importe qui : rien n'y est cru sur parole, ni les noms ni le contenu."""
    with open_archive(path, "CBZ") as archive:
        images = archive.images()
        _check_tags_file_size(sum(m.size for m in images))
        for member in images:
            yield len(images), os.path.basename(member.name), lambda m=member: archive.read(m)


def _is_uniform(img):
    """Vrai si `img` n'a qu'une couleur, à la compression près."""
    if img.mode == "P":
        img = img.convert("RGBA")
    bands = img.getextrema()
    if not isinstance(bands[0], tuple):
        bands = (bands,)
    return all(high - low <= _UNIFORM_SPREAD for low, high in bands)


def examine_page(data, thumb_size):
    """ExaminedPage de l'image `data`, entièrement décodée ; lève l'exception
    de Pillow, ou ValueError, si ce n'est pas une image lisible."""
    with open_checked_image(data) as img:
        ext = os.path.splitext(name_for_real_format("tag", img.format))[1]
        if not ext:
            raise ValueError(f"Unknown image format: {img.format}")
        width, height = oriented_size(img)
        # Une animation peut commencer par une image unie
        uniform = getattr(img, "n_frames", 1) == 1 and _is_uniform(to_screen_mode(img))
        thumb = create_centered_thumbnail(img, *thumb_size, checkerboard=True)
        return ExaminedPage(ext, width, height, uniform, thumb, image_digest_of(data))


def page_bytes_as_opened(state, entry):
    """Octets de la page tels que le document les a reçus, d'après le plus
    ancien état de l'historique qui la contient : une page retouchée depuis
    son ouverture n'est plus celle des autres BD."""
    for snapshot in state.history:
        for saved in snapshot["entries"]:
            if has_entry_key(entry, saved["_original_id"]):
                return saved["bytes"]
    return entry.get("bytes")
