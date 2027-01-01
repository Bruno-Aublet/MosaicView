"""
modules/qt/page_cleaning.py — Nettoie et allège une BD en une seule réécriture
(lot « Nettoyer et alléger les BD ») : tags retirés, puis dimensions des pages
réduites, puis poids des pages réduit.

Aucune dépendance Qt. Chaque étape suit les règles du lot qui la fait seule, en
tête de page_tag_removal, page_dimensions et page_weight. S'y ajoutent :
  - un tag n'est ni examiné ni réduit : il ne compte pas dans la recherche de la
    page simple de la BD, et ne pose aucune question ;
  - une page réduite puis allégée part de l'image réduite gardée en mémoire : elle
    n'est compressée qu'une fois ;
  - le poids maximum d'une page réduite est comparé à son poids après réduction ;
  - dans une BD que l'utilisateur a dite scannée en doubles pages, chaque image
    a droit à deux fois le poids d'une page simple ;
  - une BD d'un autre format que CBZ dont seul le poids des pages change garde
    son original si le CBZ n'est pas plus léger ; si un tag est retiré ou une
    page réduite, le CBZ est toujours gardé.

Une BD dont toutes les pages sont des tags est supprimée avant cette réécriture
(page_tag_removal.delete_if_only_tags).

Fonction publique :
  clean_cbz_pages(path, steps, find_reference, open_writer, ...)
"""

import copy
import os
import posixpath
import zipfile
from collections import Counter
from dataclasses import dataclass, field

from modules.qt.archive_names import IMAGE_EXTS, natural_key, open_zip
from modules.qt.comic_info import (comic_info_member, comic_info_with_page_files,
                                   comic_info_with_page_weights, comic_info_without_pages)
from modules.qt.converted_cbz import check_source_unchanged, delete_source
from modules.qt.entries import free_image_memory
from modules.qt.page_dimensions import (_examine, _read, _reduced_size, page_thumbnail,
                                        resize_page)
from modules.qt.page_multiples import WIDTH, PagesCase, single_page
from modules.qt.page_tag_removal import _holds_several_pages, tag_offsets
from modules.qt.page_weight import (_KEPT_FORMATS, Original, _free_name, _stems_keeping_order,
                                    lighten_page)
from modules.qt.system_files import OnlySystemFilesError, system_files_of_zip
from modules.qt.target_size import (ABOVE, START_QUALITY, convert_page_to_target, page_count,
                                    reference_size)


# Ce qui est fait d'une page, donné à on_page
RESIZING, LIGHTENING, COPYING = "resizing", "lightening", "copying"


@dataclass
class CleaningSteps:
    """Étapes demandées. tags : page_tags.TagIndex, None pour garder les tags ;
    dimension : largeur ou hauteur d'une page simple selon `axis`
    (page_multiples.WIDTH ou HEIGHT), None pour garder les dimensions ; detect :
    détection des pages multiples ; weight : poids maximum d'une page simple en
    octets, None pour ne pas alléger."""
    tags: object = None
    dimension: int = None
    axis: int = WIDTH
    detect: bool = True
    weight: int = None


@dataclass
class CleanedCbz:
    """Résultat d'une BD. removed, system_files : noms des tags et des fichiers
    système retirés ; resized, compressed : nombres de pages réduites en
    dimensions, et allégées ; deleted : elle ne contenait que des tags, le fichier
    a été supprimé ; les autres champs comme page_weight.CompressedCbz et
    page_dimensions.ResizedCbz."""
    removed: tuple = ()
    resized: int = 0
    compressed: int = 0
    system_files: tuple = ()
    above: list = field(default_factory=list)
    failures: list = field(default_factory=list)
    before: int = 0
    after: int = 0
    deleted: bool = False
    not_lighter: bool = False
    case: PagesCase = None
    delete_error: Exception = None

    def changed(self):
        """Vrai si le fichier de l'utilisateur a changé."""
        return bool(self.removed or self.resized or self.compressed or self.system_files)


@dataclass
class _Plan:
    """Ce qu'il faut écrire. images : pages gardées, dans l'ordre d'ouverture ;
    pages : leur examen ({position: page_dimensions._Page}, vide si aucune ne
    demandait à être lue) ; new_sizes : {position: taille réduite} ; limits :
    {position: poids maximum} ; dropped : positions des tags parmi toutes les
    images, et offsets leurs places dans le fichier ; comic_info : ZipInfo du
    ComicInfo.xml."""
    images: list
    pages: dict
    new_sizes: dict
    limits: dict
    dropped: set
    offsets: set
    comic_info: object = None

    def weight_format(self, n):
        fmt = self.pages[n].target_format
        return fmt if fmt in _KEPT_FORMATS else "JPEG"

    def is_heavy(self, n, size):
        return n in self.limits and size > self.limits[n]


class _NothingToKeep(Exception):
    """Levée dans le bloc d'écriture : aucune page n'a pu être changée, ou le
    CBZ ne serait pas plus léger que l'original. Le temporaire est jeté et
    l'original garde sa date."""


def clean_cbz_pages(path, steps, find_reference, open_writer, *, answered=None, permanent=False,
                    zip_kwargs=None, on_read=None, on_page=None, should_stop=None, original=None,
                    destination=None, system_files=(), record=None):
    """Applique `steps` (CleaningSteps) au CBZ `path`, et en retire les fichiers
    système ; rend un CleanedCbz.

    answered : PagesCase rendu par un premier appel, auquel l'utilisateur a
    répondu ; sans lui, une BD qui pose question est rendue intacte avec son
    `case`. on_page(numéro, total, action) : appelée avant chaque action sur une
    page (RESIZING, LIGHTENING, COPYING), deux fois pour une page réduite puis
    allégée. record : removed_tags.RemovedComic, inscrite si des tags sont
    retirés. Les autres paramètres : voir page_weight.compress_cbz_pages et
    page_dimensions.resize_cbz_pages.

    Toute erreur (fichier impossible à extraire, disque plein, CBZ qui ne se
    relit pas, BD qui ne contient que des fichiers système) remonte, l'original
    restant intact."""
    from modules.qt.utils import file_signature
    signature = file_signature(path)
    result = CleanedCbz(before=os.path.getsize(path) if original is None else original.size)
    result.after = result.before
    zip_kwargs = dict(zip_kwargs or {"compression": zipfile.ZIP_STORED})
    offsets = tag_offsets(path, steps.tags) if steps.tags is not None else set()

    with open_zip(path) as source:
        system = system_files_of_zip(source)
        if system.nothing_left:
            raise OnlySystemFilesError()
        system_files = tuple(system_files) + system.names
        infos = [i for i in source.infolist() if not i.is_dir() and system.keeps(i)]
        # Dans l'ordre d'ouverture : <Page Image="N"> du ComicInfo.xml
        every_image = sorted((i for i in infos
                              if posixpath.splitext(i.filename)[1].lower() in IMAGE_EXTS),
                             key=lambda i: natural_key(i.filename))
        dropped = {n for n, i in enumerate(every_image) if i.header_offset in offsets}
        offsets = {every_image[n].header_offset for n in dropped}
        removed = tuple(every_image[n].filename for n in sorted(dropped))
        images = [i for n, i in enumerate(every_image) if n not in dropped]

        # L'index suffit quand aucune page ne dépasse le poids d'une page
        # simple : une double page a droit à plus, jamais à moins
        pages = {}
        if steps.dimension or (steps.weight
                               and any(i.file_size > steps.weight for i in images)):
            for n, info in enumerate(images):
                if should_stop is not None and should_stop():
                    return result
                pages[n] = _examine(info.filename, _read(source, info))
                if on_read is not None:
                    on_read(n + 1, len(images))
        sizes = {n: p.size for n, p in pages.items() if p.size}
        ref = reference_size(sizes.values(), find_reference)

        multiples = {n: 1 for n in sizes}
        if steps.dimension and steps.detect and sizes:
            case = answered
            if case is None:
                targets = ((steps.dimension, None) if steps.axis == WIDTH
                           else (None, steps.dimension))
                case = PagesCase(sizes, {n: images[n].filename for n in sizes}, ref, targets,
                                 shrink_only=True)
                if case.asks():
                    case.thumbs = {n: page_thumbnail(_read(source, images[n]))
                                   for n in case.pages_to_show()}
                    result.case = case
                    return result
            multiples = {n: axes.get(steps.axis, 0) for n, axes in case.multiples().items()}
            if case.wide and case.doubles:
                ref = single_page(ref, True)

        new_sizes = {}
        if steps.dimension:
            result.failures += [{"kind": "unreadable", "name": images[n].filename}
                                for n, p in pages.items() if not p.size]
            for n, size in sizes.items():
                new_size = _reduced_size(size, steps.dimension, steps.axis, multiples.get(n, 0))
                if new_size is not None:
                    new_sizes[n] = new_size
        # Une page illisible déjà signalée ne l'est pas une seconde fois
        limits = {n: steps.weight * page_count(p.size, ref) for n, p in pages.items()
                  if steps.weight and (p.size or not steps.dimension)}
        plan = _Plan(images, pages, new_sizes, limits, dropped, offsets,
                     comic_info_member(infos, lambda i: i.filename))
        heavy = [n for n in limits if plan.is_heavy(n, images[n].file_size)
                 and not pages[n].several_images]
        if not (removed or system_files or new_sizes or heavy):
            result.above += [images[n].filename for n in limits
                             if plan.is_heavy(n, images[n].file_size)]
            return result
        if record is not None:
            record.describe(i.filename for i in infos)
            for n in sorted(dropped):
                record.add_page(n, every_image[n].filename, _read(source, every_image[n]))
            if removed and plan.comic_info is not None:
                record.set_comic_info(system.clean_comic_info(_read(source, plan.comic_info)))
        needed = 22 + len(source.comment) + sum(
            i.file_size + 100 + 2 * (len(i.filename.encode("utf-8")) + 8)
            for i in source.infolist())

    if original is None:
        original, destination = Original(path, signature, result.before), path
        may_be_heavier = True
    else:
        may_be_heavier = bool(system_files or removed)
    replaced = os.path.normcase(destination) == os.path.normcase(original.path)
    replacing = {"trash_replaced": not permanent,
                 "source_signature": original.signature} if replaced else {}
    try:
        with open_writer(destination, needed=needed, **replacing, **zip_kwargs) as target:
            # Refermé avant la sortie du bloc : Windows refuse de remplacer un
            # fichier ouvert
            with open_zip(path) as source:
                check_source_unchanged(path, signature)
                _write_pages(source, target, plan, zip_kwargs, result, on_page, should_stop)
                target.comment = source.comment
                target.expected_count = len(infos) - len(removed)
            check_source_unchanged(original.path, original.signature)
            result.not_lighter = (not may_be_heavier and not result.resized
                                  and result.compressed > 0
                                  and target.fp.tell() >= original.size)
            if (result.not_lighter
                    or not (result.resized or result.compressed or removed or system_files)):
                raise _NothingToKeep()
    except _NothingToKeep:
        if result.not_lighter:
            result.compressed = 0
            result.above.clear()
        return result
    result.removed = removed
    result.system_files = system_files
    result.after = os.path.getsize(destination)
    if record is not None:
        record.finish(destination)
    if not replaced:
        try:
            delete_source(target, original.path, permanent=permanent,
                          source_signature=original.signature)
        except Exception as e:
            result.delete_error = e
    return result


class _Names:
    """Noms des pages à l'arrivée. Une page qui change de format garde sa place
    parmi ses voisines de même nom, et ne prend jamais celui d'un autre fichier."""

    def __init__(self, plan, members):
        self._images = plan.images
        self._taken = Counter(i.filename.lower() for i in members)
        may_change = {n for n in plan.pages if n in plan.new_sizes or n in plan.limits}
        self._stems = _stems_keeping_order(
            plan.images,
            {id(plan.images[n]): _Formats((plan.pages[n].target_format or "PNG",
                                           plan.weight_format(n)) if n in plan.limits
                                          else (plan.pages[n].target_format or "PNG",))
             for n in may_change},
            {id(plan.images[n]) for n in may_change
             if n in plan.new_sizes or plan.is_heavy(n, plan.images[n].file_size)})
        # Le nom qu'une page va quitter est libre pour celle qui la précède
        for n, page in enumerate(plan.images):
            self._taken[page.filename.lower()] -= 1
            self._taken[self._in_place(n, page.filename).lower()] += 1

    def _in_place(self, n, name):
        """`name`, ou le nom qui garde sa place à la page n, même extension."""
        stem = self._stems.get(id(self._images[n]))
        return name if stem is None else stem + posixpath.splitext(name)[1]

    def moved(self, n):
        return id(self._images[n]) in self._stems

    def name_of(self, n, name):
        return _free_name(self._in_place(n, name),
                          self._in_place(n, self._images[n].filename), self._taken)


@dataclass
class _Formats:
    """Formats possibles d'une page à l'arrivée (page_weight._stems_keeping_order)."""
    target_format: tuple


def _changed_page(name, data, n, plan, quality, result, should_stop,
                  announce=lambda action: None):
    """(entrée de la page n réduite puis allégée, ou None si elle reste telle
    quelle, réduite, allégée, qualité de départ de la page suivante).
    announce(action) : appelée avant chaque action (RESIZING, LIGHTENING,
    COPYING)."""
    entry = None
    size = len(data)
    if n in plan.new_sizes:
        announce(RESIZING)
        entry, failure = resize_page(name, data, plan.new_sizes[n], keep_image=True)
        if failure is not None:
            result.failures.append(failure)
        else:
            size = len(entry["bytes"])
    resized = entry is not None
    try:
        several_images = plan.is_heavy(n, size) and plan.pages[n].several_images
        if several_images:
            result.above.append(name)   # le JPEG n'en garderait que la première image
        if several_images or not plan.is_heavy(n, size):
            if not resized:
                announce(COPYING)
            return entry, resized, False, quality
        announce(LIGHTENING)
        target_format = plan.weight_format(n)
        if resized:
            lighter, failure, outcome, quality = convert_page_to_target(
                entry, target_format, plan.limits[n], quality, should_stop)
            if lighter is not None and len(lighter["bytes"]) >= size:
                lighter = None
        else:
            lighter, failure, outcome, quality = lighten_page(
                name, data, target_format, plan.limits[n], quality, should_stop)
        if failure is not None:
            result.failures.append(dict(failure, name=name, format=target_format))
        if outcome == ABOVE:
            result.above.append(name)
        return lighter or entry, resized, lighter is not None, quality
    finally:
        if entry is not None:
            free_image_memory(entry)


def _write_pages(source, target, plan, zip_kwargs, result, on_page, should_stop):
    """Écrit les membres de `source` dans `target`, selon `plan`, sans les tags,
    ni les dossiers qui ne contenaient qu'eux, ni les fichiers système. Les
    fichiers inchangés gardent leur ZipInfo (date, commentaire, attributs)."""
    options = {"compress_type": zip_kwargs["compression"],
               "compresslevel": zip_kwargs.get("compresslevel")}
    system = system_files_of_zip(source)
    members = [i for i in source.infolist() if system.keeps(i)]
    files = [i for i in members if not i.is_dir()]

    def stays(info):
        if not info.is_dir():
            return info.header_offset not in plan.offsets
        inside = [f for f in files if f.filename.startswith(info.filename)]
        return not inside or any(f.header_offset not in plan.offsets for f in inside)

    # Un TIFF de plusieurs pages compte pour autant de pages à l'ouverture : les
    # numéros de <Page> du ComicInfo.xml ne correspondraient plus
    several = plan.comic_info is not None and any(
        _holds_several_pages(_read(source, i)) for i in files if i.header_offset in plan.offsets)
    kept = [i for i in members if stays(i)]
    # Les ZipInfo viennent d'une nouvelle ouverture : même ordre, mêmes places
    position_of = {info.header_offset: n for n, info in enumerate(plan.images)}
    names = _Names(plan, kept)
    resized, weights = {}, {}
    quality = START_QUALITY
    done = 0
    late_comic_info = None
    for info in kept:
        if plan.comic_info is not None and info.header_offset == plan.comic_info.header_offset:
            late_comic_info = info   # écrit en dernier, une fois les pages connues
            continue
        n = position_of.get(info.header_offset)
        data = _read(source, info)
        entry = None
        if n is not None:
            done += 1
            several = several or _holds_several_pages(data)
            if not (should_stop is not None and should_stop()):
                def announce(action, number=done):
                    if on_page is not None:
                        on_page(number, len(plan.images), action)
                entry, was_resized, was_lightened, quality = _changed_page(
                    info.filename, data, n, plan, quality, result, should_stop, announce)
        if entry is None:
            if n is not None and names.moved(n):
                info = copy.copy(info)
                info.filename = names.name_of(n, info.filename)
            target.writestr(info, data, **options)
            continue
        new_info = zipfile.ZipInfo(names.name_of(n, entry["orig_name"]), info.date_time)
        new_info.external_attr = info.external_attr
        target.writestr(new_info, entry["bytes"], **options)
        if was_resized:
            resized[n] = (*plan.new_sizes[n], len(entry["bytes"]))
            result.resized += 1
        else:
            weights[n] = len(entry["bytes"])
        result.compressed += was_lightened
    if late_comic_info is not None:
        data = system.clean_comic_info(_read(source, late_comic_info))
        if not several:
            data = comic_info_without_pages(data, plan.dropped, len(plan.images))
            data = comic_info_with_page_files(data, resized)
            data = comic_info_with_page_weights(data, weights)
        target.writestr(late_comic_info, data, **options)
