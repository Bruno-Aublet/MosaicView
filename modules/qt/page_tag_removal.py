"""
modules/qt/page_tag_removal.py — Retire d'une BD les tags enregistrés dans
l'application (lot « Supprimer les tags dans toutes les BD d'un dossier »).

Aucune dépendance Qt. Règles :
  - une page n'est retirée que si son image est strictement identique, à
    l'octet près, à celle d'un tag enregistré (page_tags) ; son nom, sa place et
    les informations annexes d'un JPEG ne comptent pas ;
  - la liste des fichiers de l'archive écarte sans les lire les pages qui n'ont
    ni le CRC-32 d'un tag (CBZ) ou son poids (autres formats), ni un poids
    possible pour une autre version d'un tag JPEG ; de ces dernières, seul le
    début est lu dans un CBZ ou un CBT, et le reste s'il a l'en-tête d'un tag ;
  - les fichiers système inutiles (system_files) sont retirés aussi, même sans
    aucun tag ;
  - une BD sans tag ni fichier système n'est pas touchée et garde son format ;
  - une BD dont toutes les pages sont des tags est supprimée entièrement
    (deleted), ses fichiers d'accompagnement compris (ComicInfo.xml, .nfo,
    texte). Un seul autre fichier (document, image d'un format non reconnu)
    suffit à garder la BD, sans ses tags. Rien n'est supprimé si un fichier ne
    se lit pas, ou si la BD pèse plus que son contenu (ContentMissingError) ;
  - une BD d'où quelque chose est retiré est enregistrée en CBZ : un CBZ est
    remplacé sous son nom, une BD d'un autre format prend un nom libre et son
    original n'est supprimé qu'une fois le CBZ relu ;
  - un fichier qui ne se lit pas refuse la BD entière, laissée intacte, comme
    une BD qui ne contient que des fichiers système.

Fonctions publiques :
  remove_tags(path, kind, tags, ...)          tags seuls
  delete_if_only_tags(path, kind, tags, ...)  premier temps du lot « Nettoyer et
                                              alléger les BD » (page_cleaning)
  tag_offsets(path, tags)                     places des tags d'un CBZ

Ce qui est retiré est confié au RemovedComic donné (removed_tags), inscrit une
fois le fichier de l'utilisateur changé.
"""

import os
import posixpath
from dataclasses import dataclass

from modules.qt.archive_members import _list_7z_members, open_archive
from modules.qt.comic_info import comic_info_member, comic_info_without_pages
from modules.qt.converted_cbz import (check_source_unchanged, delete_comic_without_pages,
                                      delete_source)
from modules.qt.entries import _has_several_images, open_checked_image
from modules.qt.removed_tags import RemovedComic
from modules.qt.system_files import OnlySystemFilesError, system_files_of
from modules.qt.utils import estimate_archive_copy_size, file_signature

_TIFF_STARTS = (b"II*\0", b"MM\0*", b"II+\0", b"MM\0+")

# Fichiers d'accompagnement : sans aucune page, ils ne justifient pas de garder
# la BD. Liste des seuls types connus, jamais l'inverse : une page d'un format
# que l'application ne reconnaît pas est un fichier comme un autre
_ACCOMPANYING_EXTS = (".xml", ".nfo", ".txt", ".url", ".webloc", ".json", ".htm", ".html", ".md",
                      ".diz", ".sfv", ".md5")
# Place de la structure de l'archive, en plus de ses fichiers
_ARCHIVE_ROOM = 64 * 1024
_MEMBER_ROOM = 1024


@dataclass
class TagRemoval:
    """Résultat d'une BD, intacte si removed et system_files sont vides.
    removed : noms des pages retirées ; system_files : noms des fichiers
    système retirés ; deleted : elle ne contenait que des tags, le fichier
    entier a été supprimé ; before, after : poids du fichier en octets ;
    delete_error : l'erreur si l'original, une fois son CBZ créé, n'a pas pu
    être supprimé."""
    removed: tuple = ()
    system_files: tuple = ()
    deleted: bool = False
    before: int = 0
    after: int = 0
    delete_error: Exception = None


class UnreadPagesError(Exception):
    """Des fichiers de la BD ne se lisent pas : aucun CBZ n'est créé."""

    expected_error = True  # archive abîmée : jamais écrite dans le journal des erreurs

    def __init__(self, count, detail):
        super().__init__(count, detail)
        self.count = count
        self.detail = detail

    def __str__(self):
        from modules.qt.localization import _
        return _("messages.errors.batch_incomplete_kept", count=self.count, detail=self.detail)


class ContentMissingError(Exception):
    """Toutes les pages lisibles de la BD sont des tags, mais le fichier pèse
    nettement plus que son contenu : des pages sont peut-être perdues. Il n'est
    pas supprimé."""

    expected_error = True  # archive abîmée : jamais écrite dans le journal des erreurs

    def __str__(self):
        from modules.qt.localization import _
        return _("messages.errors.batch_only_tags_doubt")


def _only_tags(archive, system, images, removed, size, record):
    """Vrai si la BD est à supprimer entièrement : toutes ses pages sont des
    tags, et elle n'a sinon que des fichiers d'accompagnement. Tout son contenu
    est alors lu : une erreur de lecture remonte. size : poids du fichier ;
    record : removed_tags.RemovedComic, qui reçoit ces fichiers."""
    if not images or len(removed) < len(images):
        return False
    pages = {id(m) for m in images}
    files = archive.files()
    if any(id(m) not in pages and system.keeps(m)
           and posixpath.splitext(m.name)[1].lower() not in _ACCOMPANYING_EXTS for m in files):
        return False
    content = 0
    for member in files:
        data = archive.read(member)
        content += len(data)
        if id(member) not in pages and system.keeps(member):
            record.add_file(member.name, data)
    if size > content + _ARCHIVE_ROOM + _MEMBER_ROOM * len(archive.members):
        raise ContentMissingError()
    record.comment = archive.comment()
    return True


def _tag_positions(archive, images, tags, on_tag=lambda position, name, data: None):
    """Positions, dans `images`, des pages dont l'image est celle d'un tag.
    on_tag(position, nom, octets) : appelée pour chacune."""
    sizes = {}
    if archive.kind == "CB7":       # poids que le lecteur commun ne donne pas
        _list_7z_members(archive.path, sizes)
    start_size = tags.start_size()

    def may_be_a_tag(member):
        size = sizes.get(member.name) if archive.kind == "CB7" else member.size
        if archive.kind == "CBZ":
            # Plus sûr que le poids, qu'une archive abîmée peut annoncer faux
            # sans que la page cesse de se lire ; un CRC faux la rend illisible
            if member.ref.CRC in tags.crcs:
                return True
        elif size is None or size in tags.sizes:
            return True
        if not tags.may_be_version(size):
            return False
        start = archive.read_start(member, start_size)
        return start is None or tags.starts_like_version(start, size)

    positions = set()
    for position, member in enumerate(images):
        if may_be_a_tag(member):
            data = archive.read(member)
            if tags.recognizes(data):
                positions.add(position)
                on_tag(position, member.name, data)
    return positions


def _holds_several_pages(data):
    """Vrai pour un TIFF de plusieurs pages, qui compte pour autant de pages à
    l'ouverture de la BD."""
    if data[:4] not in _TIFF_STARTS:
        return False
    try:
        with open_checked_image(data) as img:
            return _has_several_images(img)
    except Exception:
        return False    # illisible : une seule page à l'ouverture


def _write_kept(archive, target, removed, copy_pages, zip_kwargs, on_page, record):
    """Écrit dans `target` tous les fichiers de la BD, sauf ses fichiers système
    et les images aux positions `removed` (fichiers système non comptés).
    record : removed_tags.RemovedComic, qui reçoit le ComicInfo.xml d'origine."""
    system = system_files_of(archive)
    files = [m for m in archive.files() if system.keeps(m)]
    images = [m for m in archive.images() if system.keeps(m)]
    comic_info = comic_info_member(files, lambda m: m.name)
    dropped = {id(images[position]) for position in removed}
    # ComicInfo.xml en dernier : son contenu dépend des pages lues avant lui
    kept = [m for m in files if id(m) not in dropped and m is not comic_info]
    if comic_info is not None:
        kept.append(comic_info)
    image_ids = {id(m) for m in images}
    # Les numéros de <Page> ne sont plus ceux des fichiers quand un TIFF en
    # contient plusieurs : ComicInfo.xml recopié tel quel
    several = comic_info is not None and any(
        _holds_several_pages(archive.read(images[position])) for position in removed)

    def read(member):
        nonlocal several
        data = archive.read(member)
        if member is comic_info:
            data = system.clean_comic_info(data)
            record.set_comic_info(data)
            return data if several else comic_info_without_pages(
                data, removed, len(images) - len(removed))
        if id(member) in image_ids and not several:
            several = _holds_several_pages(data)
        return data

    if archive.kind != "CBZ":
        failures = copy_pages(target, kept, read, lambda m: m.name, on_page, keep_bytes=True)
        if failures:
            raise UnreadPagesError(len(failures), f"{failures[0][0]}: {failures[0][1]}")
    else:
        # Chaque fichier garde son ZipInfo (date, attributs), dans l'ordre de
        # lecture. Un dossier qui ne contenait que des tags disparaît avec eux
        options = {"compress_type": zip_kwargs["compression"],
                   "compresslevel": zip_kwargs.get("compresslevel")}
        for folder in archive.dirs():
            if not system.keeps(folder):
                continue
            inside = [m for m in files if m.name.startswith(folder.name)]
            if not inside or any(id(m) not in dropped for m in inside):
                target.writestr(folder.ref, b"", **options)
        for number, member in enumerate(kept, 1):
            target.writestr(member.ref, read(member), **options)
            on_page(number, len(kept))
    target.comment = archive.comment()
    target.expected_count = len(kept)


def _delete_comic(path, signature, names, size, permanent, record):
    delete_comic_without_pages(path, signature, permanent=permanent)
    record.finish()
    return TagRemoval(removed=names, deleted=True, before=size, after=0)


def delete_if_only_tags(path, kind, tags, *, permanent=False, record=None):
    """Cherche les tags de la BD `path` (format réel `kind`), et la supprime si
    elle ne contient qu'eux. Rend un TagRemoval : deleted vrai dans ce cas ;
    sinon la BD est intacte, et removed donne les tags trouvés, à retirer. Une
    BD qui ne contient que des fichiers système lève OnlySystemFilesError.
    record : removed_tags.RemovedComic, inscrite si la BD est supprimée."""
    signature = file_signature(path)
    size = os.path.getsize(path)
    record = record or RemovedComic()
    with open_archive(path, kind) as archive:
        system = system_files_of(archive)
        if system.nothing_left:
            raise OnlySystemFilesError()
        images = [m for m in archive.images() if system.keeps(m)]
        record.describe((m.name for m in archive.files() if system.keeps(m)),
                        flattened=kind != "CBZ")
        removed = _tag_positions(archive, images, tags, record.add_page)
        names = tuple(images[position].name for position in sorted(removed))
        if not _only_tags(archive, system, images, removed, size, record):
            return TagRemoval(removed=names, before=size, after=size)
    return _delete_comic(path, signature, names, size, permanent, record)


def tag_offsets(path, tags):
    """Places dans le fichier (ZipInfo.header_offset) des pages du CBZ `path`
    dont l'image est celle d'un tag."""
    with open_archive(path, "CBZ") as archive:
        images = archive.images()
        return {images[position].ref.header_offset
                for position in _tag_positions(archive, images, tags)}


def remove_tags(path, kind, tags, open_writer, copy_pages, reserve_name, *, permanent=False,
                zip_kwargs, on_page=lambda current, total: None, record=None):
    """Retire de la BD `path` (format réel `kind` : CBZ, CBR, CB7 ou CBT) les
    pages identiques à un tag et les fichiers système ; rend un TagRemoval.

    tags : page_tags.TagIndex, None pour ne retirer que les fichiers système.
    open_writer : écrivain de CBZ, appelé comme
    converted_cbz.write_cbz. copy_pages : batch_dialogs_qt._copy_pages_to_cbz.
    reserve_name() : nom libre du CBZ à créer pour un fichier dont l'extension
    n'est pas .cbz. permanent : l'ancien fichier est supprimé définitivement au
    lieu d'aller à la Corbeille. on_page(numéro, total) : avancement. record :
    removed_tags.RemovedComic, inscrite si des tags sont retirés.

    Toute erreur (page illisible, disque plein, CBZ qui ne se relit pas, BD qui
    ne contient que des fichiers système : OnlySystemFilesError) remonte, la BD
    restant intacte."""
    signature = file_signature(path)
    size = os.path.getsize(path)
    result = TagRemoval(before=size, after=size)
    record = record or RemovedComic()
    with open_archive(path, kind) as archive:
        system = system_files_of(archive)
        if system.nothing_left:
            raise OnlySystemFilesError()
        images = [m for m in archive.images() if system.keeps(m)]
        # Un CBZ garde les noms de ses fichiers, copy_pages met les autres à plat
        record.describe((m.name for m in archive.files() if system.keeps(m)),
                        flattened=kind != "CBZ")
        removed = (_tag_positions(archive, images, tags, record.add_page)
                   if tags is not None else set())
        if not removed and not system.names:
            return result
        names = tuple(images[position].name for position in sorted(removed))
        system_names = system.names
        only_tags = _only_tags(archive, system, images, removed, size, record)
        needed = estimate_archive_copy_size(archive.members, path)
    if only_tags:
        return _delete_comic(path, signature, names, size, permanent, record)

    replaced = os.path.splitext(path)[1].lower() == ".cbz"
    destination = path if replaced else reserve_name()
    replacing = ({"trash_replaced": not permanent, "source_signature": signature}
                 if replaced else {})
    with open_writer(destination, needed=needed, **replacing, **zip_kwargs) as target:
        # Refermée avant la sortie du bloc : Windows refuse de remplacer un
        # fichier ouvert
        with open_archive(path, kind) as archive:
            # Contrôlé avant l'écriture : les positions sont celles de la
            # première lecture
            check_source_unchanged(path, signature)
            _write_kept(archive, target, removed, copy_pages, zip_kwargs, on_page, record)
        check_source_unchanged(path, signature)
    result.removed = names
    result.system_files = system_names
    result.after = os.path.getsize(destination)
    record.finish(destination)
    if not replaced:
        try:
            delete_source(target, path, permanent=permanent, source_signature=signature)
        except Exception as e:
            result.delete_error = e
    return result
