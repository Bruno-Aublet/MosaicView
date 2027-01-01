"""
modules/qt/page_dimensions.py — Réduit la largeur et la hauteur des pages d'une
BD (lot « Redimensionner les pages des BD »).

Aucune dépendance Qt. Règles :
  - une page n'est jamais agrandie : déjà assez petite, elle n'est ni
    redimensionnée ni réencodée ;
  - la largeur (ou la hauteur) demandée vaut pour une page simple, à la lettre,
    sans tolérance ; l'autre dimension suit les proportions de la page ;
  - avec la détection des pages multiples, une double page a droit à deux fois
    cette dimension, et une BD qui pose question (page_multiples.PagesCase.asks)
    n'est pas touchée tant que l'utilisateur n'a pas répondu ;
  - une page garde son format, sa qualité JPEG et toutes ses images (GIF animé,
    TIFF de plusieurs pages) ;
  - une page illisible reste telle quelle, et elle est signalée ;
  - une BD dont aucune page ne change n'est pas réécrite, sauf pour retirer ses
    fichiers système inutiles (system_files).

Fonctions publiques :
  resize_cbz_pages(path, target, axis, detect, find_reference, open_writer, ...)
  resize_page(name, data, size)
  page_thumbnail(data)
"""

import copy
import os
import posixpath
import zipfile
from collections import Counter
from dataclasses import dataclass, field

from modules.qt.archive_members import _check_member_size
from modules.qt.archive_names import (IMAGE_EXTS, name_for_real_format, natural_key, open_zip,
                                      read_zip_member)
from modules.qt.comic_info import comic_info_member, comic_info_with_page_files
from modules.qt.converted_cbz import check_source_unchanged, delete_source
from modules.qt.entries import (_has_several_images, create_entry, open_checked_image,
                                open_page_image, oriented_size, page_format, save_image_to_bytes)
from modules.qt.image_ops import has_several_frames, resize_keeping_mode, transform_animated_entry
from modules.qt.page_multiples import WIDTH, PagesCase
from modules.qt.page_weight import Original, _free_name, _stems_keeping_order
from modules.qt.system_files import OnlySystemFilesError, system_files_of_zip
from modules.qt.target_size import reference_size

# Côté des vignettes montrées avec les questions
THUMB_SIDE = 150


@dataclass
class ResizedCbz:
    """Résultat d'une BD, non réécrite si resized vaut 0 et system_files est
    vide. resized : nombre de pages réduites ; system_files : noms des fichiers
    système retirés ; failures : pages laissées telles quelles parce
    qu'illisibles ou refusées (dicts lus par
    conversion_dialogs_qt.conversion_failure_text) ; before, after : poids du
    fichier en octets ; case : PagesCase à soumettre à l'utilisateur, la BD
    étant alors intacte ; delete_error : l'erreur si l'original, une fois son
    CBZ créé, n'a pas pu être supprimé."""
    resized: int = 0
    system_files: tuple = ()
    failures: list = field(default_factory=list)
    before: int = 0
    after: int = 0
    case: PagesCase = None
    delete_error: Exception = None


@dataclass
class _Page:
    size: tuple = None          # (largeur, hauteur) d'affichage, None si illisible
    target_format: str = None   # son format, gardé (page_weight._stems_keeping_order)
    several_images: bool = False


def _examine(name, data):
    """_Page d'après l'en-tête de l'image, sans la décoder."""
    try:
        with open_checked_image(data) as img:
            real_ext = posixpath.splitext(name_for_real_format(name, img.format))[1]
            return _Page(oriented_size(img), page_format(real_ext) or "PNG",
                         _has_several_images(img))
    except Exception:
        return _Page()  # repli : dimensions inconnues, la page est signalée comme illisible


def _read(archive, info):
    _check_member_size(info.file_size)
    return read_zip_member(archive, info)


def page_thumbnail(data):
    """(octets RVB, largeur, hauteur) d'une petite image de la page, None si
    elle ne se décode pas."""
    try:
        with open_page_image(data) as img:
            if img.format == "JPEG":
                img.draft("RGB", (2 * THUMB_SIDE, 2 * THUMB_SIDE))
            small = img.convert("RGB")
        small.thumbnail((THUMB_SIDE, THUMB_SIDE))
        return small.tobytes(), small.width, small.height
    except Exception:
        return None     # repli : question posée sans vignette


def _reduced_size(size, target, axis, multiple):
    """Nouvelle taille d'une page, None si elle ne serait pas plus petite."""
    along = target * multiple
    if not multiple or along >= size[axis]:
        return None
    across = max(1, int(size[1 - axis] * along / size[axis]))
    return (along, across) if axis == WIDTH else (across, along)


def resize_page(name, data, size, keep_image=False):
    """(entrée redimensionnée, None), ou (None, échec) si la page est illisible
    ou refusée par son format. keep_image : l'image réduite reste dans l'entrée
    ("img"), pour un second encodage sans relire ses octets ; l'appelant la
    libère. Absente d'une page de plusieurs images."""
    entry = create_entry(name, data, IMAGE_EXTS)
    entry.pop("_checked_thumb", None)
    if entry["is_corrupted"]:
        return None, {"kind": "unreadable", "name": name}
    try:
        if has_several_frames(entry):
            entry["bytes"] = transform_animated_entry(
                entry, lambda frame: resize_keeping_mode(frame, size))
        else:
            with open_page_image(entry["bytes"]) as img:
                entry["img"] = resize_keeping_mode(img, size)
            entry["bytes"] = save_image_to_bytes(entry)
            if not keep_image:
                entry["img"].close()
                entry["img"] = None
    except MemoryError:
        return None, {"kind": "out_of_memory", "name": name, "width": size[0], "height": size[1]}
    except Exception as e:
        return None, {"kind": "unexpected", "name": name, "error": e}
    return entry, None


class _NothingToKeep(Exception):
    """Levée dans le bloc d'écriture : aucune page n'a pu être réduite. Le
    temporaire est jeté et l'original garde sa date."""


def resize_cbz_pages(path, target, axis, detect, find_reference, open_writer, *, answered=None,
                     permanent=False, zip_kwargs=None, on_read=None, on_page=None,
                     should_stop=None, original=None, destination=None, system_files=()):
    """Réduit les pages du CBZ `path` et en retire les fichiers système ; rend
    un ResizedCbz.

    target : dimension demandée pour une page simple, sur l'axe `axis`
    (page_multiples.WIDTH ou HEIGHT). detect : détection des pages multiples.
    answered : PagesCase rendu par un premier appel, auquel l'utilisateur a
    répondu ; sans lui, une BD qui pose question est rendue intacte avec son
    `case`.

    find_reference, open_writer, permanent, zip_kwargs, should_stop, original,
    destination, system_files : voir page_weight.compress_cbz_pages. on_read et
    on_page(numéro, total) : avancement de l'examen, puis de la réduction.

    Toute erreur (fichier impossible à extraire, disque plein, CBZ qui ne se
    relit pas, BD qui ne contient que des fichiers système) remonte, l'original
    restant intact."""
    from modules.qt.utils import file_signature
    signature = file_signature(path)
    result = ResizedCbz(before=os.path.getsize(path) if original is None else original.size)
    result.after = result.before
    zip_kwargs = dict(zip_kwargs or {"compression": zipfile.ZIP_STORED})

    with open_zip(path) as source:
        system = system_files_of_zip(source)
        if system.nothing_left:
            raise OnlySystemFilesError()
        system_files = tuple(system_files) + system.names
        infos = [i for i in source.infolist() if not i.is_dir() and system.keeps(i)]
        # Dans l'ordre d'ouverture : <Page Image="N"> du ComicInfo.xml
        images = sorted((i for i in infos
                         if posixpath.splitext(i.filename)[1].lower() in IMAGE_EXTS),
                        key=lambda i: natural_key(i.filename))
        pages = []
        for n, info in enumerate(images):
            if should_stop is not None and should_stop():
                return result
            pages.append(_examine(info.filename, _read(source, info)))
            if on_read is not None:
                on_read(n + 1, len(images))
        sizes = {n: p.size for n, p in enumerate(pages) if p.size}

        multiples = {n: 1 for n in sizes}
        if detect and sizes:
            case = answered
            if case is None:
                targets = (target, None) if axis == WIDTH else (None, target)
                case = PagesCase(sizes, {n: images[n].filename for n in sizes},
                                 reference_size(sizes.values(), find_reference), targets,
                                 shrink_only=True)
                if case.asks():
                    case.thumbs = {n: page_thumbnail(_read(source, images[n]))
                                   for n in case.pages_to_show()}
                    result.case = case
                    return result
            multiples = {n: axes.get(axis, 0) for n, axes in case.multiples().items()}

        result.failures += [{"kind": "unreadable", "name": images[n].filename}
                            for n, p in enumerate(pages) if not p.size]
        new_sizes = {}
        for n, size in sizes.items():
            new_size = _reduced_size(size, target, axis, multiples.get(n, 0))
            if new_size is not None:
                new_sizes[n] = new_size
        if not new_sizes and not system_files:
            return result
        comic_info = comic_info_member(infos, lambda i: i.filename)
        needed = 22 + len(source.comment) + sum(
            i.file_size + 100 + 2 * (len(i.filename.encode("utf-8")) + 8)
            for i in source.infolist())

    if original is None:
        original, destination = Original(path, signature, result.before), path
    replaced = os.path.normcase(destination) == os.path.normcase(original.path)
    replacing = {"trash_replaced": not permanent,
                 "source_signature": original.signature} if replaced else {}
    try:
        with open_writer(destination, needed=needed, **replacing, **zip_kwargs) as target_zip:
            # Refermé avant la sortie du bloc : Windows refuse de remplacer un
            # fichier ouvert
            with open_zip(path) as source:
                check_source_unchanged(path, signature)
                _write_pages(source, target_zip, pages, new_sizes, images, comic_info,
                             zip_kwargs, result, on_page, should_stop)
                target_zip.comment = source.comment
                target_zip.expected_count = len(infos)
            check_source_unchanged(original.path, original.signature)
            if not (result.resized or system_files):
                raise _NothingToKeep()
    except _NothingToKeep:
        return result
    result.system_files = system_files
    result.after = os.path.getsize(destination)
    if not replaced:
        try:
            delete_source(target_zip, original.path, permanent=permanent,
                          source_signature=original.signature)
        except Exception as e:
            result.delete_error = e
    return result


def _write_pages(source, target, pages, new_sizes, images, comic_info, zip_kwargs, result,
                 on_page, should_stop):
    """Écrit tous les membres de `source` dans `target`, sauf ses fichiers
    système, les pages de new_sizes ({position: taille}) redimensionnées. Les
    autres membres gardent leur ZipInfo (date, commentaire, attributs)."""
    options = {"compress_type": zip_kwargs["compression"],
               "compresslevel": zip_kwargs.get("compresslevel")}
    system = system_files_of_zip(source)
    members = [i for i in source.infolist() if system.keeps(i)]
    # Les ZipInfo viennent d'une nouvelle ouverture : même ordre, mêmes places
    position_of = {info.header_offset: n for n, info in enumerate(images)}
    taken = Counter(i.filename.lower() for i in members)
    # Une page mal nommée (PNG en .jpg) prend l'extension de son format : ses
    # voisines de même nom gardent leur ordre
    stems = _stems_keeping_order(images, {id(images[n]): p for n, p in enumerate(pages)},
                                 {id(images[n]) for n in new_sizes})

    def in_place(n, name):
        """`name`, ou le nom qui garde sa place à la page n, même extension."""
        stem = stems.get(id(images[n]))
        return name if stem is None else stem + posixpath.splitext(name)[1]

    # Le nom qu'une page va quitter est libre pour celle qui la précède
    for n, page in enumerate(images):
        taken[page.filename.lower()] -= 1
        taken[in_place(n, page.filename).lower()] += 1

    def name_of(n, name):
        return _free_name(in_place(n, name), in_place(n, images[n].filename), taken)

    written = {}
    done = 0
    late_comic_info = None
    for info in members:
        if comic_info is not None and info.header_offset == comic_info.header_offset:
            late_comic_info = info   # écrit en dernier, une fois les pages connues
            continue
        n = position_of.get(info.header_offset)
        data = _read(source, info)
        entry = None
        if n is not None:
            done += 1
            if on_page is not None:
                on_page(done, len(images))
            if n in new_sizes and not (should_stop is not None and should_stop()):
                entry, failure = resize_page(info.filename, data, new_sizes[n])
                if failure is not None:
                    result.failures.append(failure)
        if entry is None:
            if n is not None and id(images[n]) in stems:
                info = copy.copy(info)
                info.filename = name_of(n, info.filename)
            target.writestr(info, data, **options)
            continue
        new_info = zipfile.ZipInfo(name_of(n, entry["orig_name"]), info.date_time)
        new_info.external_attr = info.external_attr
        target.writestr(new_info, entry["bytes"], **options)
        written[n] = (*new_sizes[n], len(entry["bytes"]))
        result.resized += 1
    if late_comic_info is not None:
        data = system.clean_comic_info(_read(source, late_comic_info))
        # Un TIFF de plusieurs pages compte pour autant de pages à l'ouverture :
        # les numéros de <Page> ne correspondraient plus
        if not any(p.several_images and p.target_format == "TIFF" for p in pages):
            data = comic_info_with_page_files(data, written)
        target.writestr(late_comic_info, data, **options)
