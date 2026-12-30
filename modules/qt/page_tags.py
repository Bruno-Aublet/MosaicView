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

Sa vignette, prête à afficher, est gardée à part (thumbs_dir) : décoder chaque
page pour la montrer serait long avec des centaines de tags. Elle ne sert qu'à
l'affichage de la liste, jamais à reconnaître une page d'une BD, et se refait
d'après le tag si elle manque.
"""

import hashlib
import json
import os
import re
import zlib
from collections import namedtuple

from PIL import Image

from modules.qt.archive_members import open_archive
from modules.qt.archive_names import IMAGE_EXTS, MAX_MEMBER_SIZE, name_for_real_format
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

# Fichier d'export et d'import. Son poids total n'est pas limité : ses pages ne
# sont jamais gardées en mémoire, mais relues au moment d'être ajoutées
# (read_proposed_pages)
TAGS_EXT = ".mvtags"

_TAG_FILE = re.compile(r"([0-9a-f]{64})(\.[a-z0-9]+)")

# Écart maximal d'une couleur dans une page unie : la compression JPEG fait
# varier un peu les pixels d'une page blanche
_UNIFORM_SPREAD = 16

_THUMB_QUALITY = 90
# Champ EXIF « description » : ce qu'il faut savoir de la page (save_thumb)
_THUMB_NOTE = 0x010E


class DamagedTagError(Exception):
    """Le fichier du tag n'a plus le contenu qui a été enregistré."""
    expected_error = True


class TagsFileChangedError(Exception):
    """Une page proposée ne se retrouve plus telle quelle dans son fichier de
    tags : déplacé, modifié, ou sur un disque débranché. Texte traduit à chaque
    str()."""
    expected_error = True

    def __str__(self):
        from modules.qt.localization import _
        return f"{self.args[0]}: " + _("messages.warnings.clipboard_unreadable.source_changed")


class ExportCancelled(Exception):
    """Export arrêté par l'utilisateur : aucun fichier n'est créé."""
    expected_error = True


def tags_dir():
    return os.path.join(default_config_dir(), "tags")


def thumbs_dir():
    """Vignettes des tags. Dossier à part : à côté des tags, une vignette
    « <empreinte>.webp » passerait pour un tag."""
    return os.path.join(tags_dir(), "thumbs")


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
    """Supprime définitivement le tag et sa vignette. Déjà absent : rien à
    faire."""
    try:
        os.remove(tag.path)
    except FileNotFoundError:
        pass
    delete_thumb(tag)


def _thumb_path(tag):
    return os.path.join(thumbs_dir(), tag.digest + ".webp")


def save_thumb(tag, page):
    """Garde la vignette du tag, avec ce que examine_page a dit de la page
    (ExaminedPage) et l'état du fichier du tag, qui la périme s'il change."""
    if not os.path.exists(tag.path):
        return      # tag supprimé entre-temps
    os.makedirs(thumbs_dir(), exist_ok=True)
    exif = Image.Exif()
    exif[_THUMB_NOTE] = json.dumps({"size": tag.size, "added": tag.added,
                                    "page": page._replace(thumb=None)._asdict()})
    replace_file_atomically(_thumb_path(tag), lambda tmp_path: page.thumb.save(
        tmp_path, format="WEBP", quality=_THUMB_QUALITY, exif=exif.tobytes()))


def delete_thumb(tag):
    try:
        os.remove(_thumb_path(tag))
    except OSError:
        pass    # sans conséquence : absente, ou jamais lue sans son tag


def _open_thumb(tag):
    """(image pas encore décodée, ExaminedPage sans vignette) ; lève une
    exception si la vignette manque, est abîmée ou ne correspond plus au
    fichier du tag."""
    img = open_checked_image(read_image_file(_thumb_path(tag)))
    note = json.loads(img.getexif()[_THUMB_NOTE])
    if (note["size"], note["added"]) != (tag.size, tag.added):
        raise ValueError("outdated thumbnail")
    return img, ExaminedPage(**note["page"])


def saved_page(tag, thumb_size):
    """ExaminedPage du tag d'après sa vignette gardée, sans lire le tag ; None
    si elle est à refaire. Le tag lui-même peut être abîmé : voir read_tag."""
    try:
        img, page = _open_thumb(tag)
        return page._replace(thumb=img.convert("RGBA")) if img.size == thumb_size else None
    except Exception:
        return None


def saved_image_digest(tag):
    """Empreinte de l'image du tag (image_digest_of) d'après sa vignette
    gardée, sans la décoder ; None si elle est à refaire."""
    try:
        return _open_thumb(tag)[1].image
    except Exception:
        return None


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


def tag_index(on_tag=lambda number, total: None, cancelled=lambda: False):
    """TagIndex des tags enregistrés, et nombre de tags abîmés, laissés de
    côté. on_tag(numéro, total) : avancement. Interrompu dès que cancelled()
    est vrai : l'index est alors incomplet, à ne pas utiliser."""
    index, damaged = TagIndex(), 0
    tags = list_tags()
    for number, tag in enumerate(tags, 1):
        if cancelled():
            break
        try:
            index.add(read_tag(tag))
        except (DamagedTagError, OSError, ValueError):
            damaged += 1
        on_tag(number, len(tags))
    return index, damaged


def entries_that_are_tags(entries, index):
    """Parmi les entrées `entries` d'un document ouvert, celles dont l'image
    actuelle est, à l'octet près, celle d'un tag de `index` (TagIndex)."""
    return [entry for entry in entries
            if entry.get("bytes") and not entry.get("is_corrupted")
            and index.recognizes(entry["bytes"])]


def export_tags(path, on_tag=lambda number, total: None, cancelled=lambda: False):
    """Copie tous les tags dans le fichier `path` (TAGS_EXT : un ZIP de leurs
    fichiers). Rend (tags écrits, tags abîmés laissés de côté) ; DamagedTagError
    si aucun tag n'est lisible. on_tag(numéro, total) : avancement.
    ExportCancelled dès que cancelled() est vrai pendant la copie."""
    tags = list_tags()
    size = sum(tag.size for tag in tags)
    damaged = 0
    with write_cbz(path, needed=22 + size + 300 * len(tags)) as target:
        for number, tag in enumerate(tags, 1):
            if cancelled():
                raise ExportCancelled(path)
            on_tag(number, len(tags))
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
        for member in images:
            yield len(images), os.path.basename(member.name), lambda m=member: archive.read(m)


def read_proposed_pages(path, pages):
    """Relit, une à une, des pages déjà examinées du fichier de tags `path` :
    pages [(rang donné par read_tags_file, empreinte)]. TagsFileChangedError si
    le fichier ou l'une d'elles a changé : seule une page que l'utilisateur a
    vue peut devenir un tag."""
    try:
        with open_archive(path, "CBZ") as archive:
            images = archive.images()
            for position, digest in pages:
                data = archive.read(images[position])
                if digest_of(data) != digest:
                    raise ValueError(images[position].name)
                yield data
    except Exception as e:
        # Le fichier était lisible à l'examen : quelle que soit l'erreur, il a changé
        raise TagsFileChangedError(os.path.basename(path)) from e


def pack_thumb(page):
    """`page` (ExaminedPage) dont la vignette est compressée sans perte : des
    milliers de pages peuvent attendre d'être ajoutées."""
    thumb = page.thumb
    return page._replace(thumb=(thumb.size, zlib.compress(thumb.tobytes(), 1)))


def unpack_thumb(page):
    """`page` rendue par pack_thumb, avec sa vignette PIL."""
    size, pixels = page.thumb
    return page._replace(thumb=Image.frombytes("RGBA", size, zlib.decompress(pixels)))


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
