"""
modules/qt/page_weight.py — Allège les pages d'une BD, en visant un poids
maximum par page (lot « Réduire le poids des pages des BD »).

Aucune dépendance Qt. Règles :
  - une page qui ne dépasse pas le poids maximum n'est jamais modifiée ; une
    double page a droit à deux fois ce poids, une triple à trois fois
    (target_size.page_count, page simple de référence propre à chaque BD) ;
  - une page trop lourde garde son format en WebP et en AVIF, et passe en JPEG
    dans tous les autres cas ;
  - une image animée ou un TIFF de plusieurs pages reste tel quel : le JPEG
    n'en garderait que la première image ;
  - une page illisible reste telle quelle, et elle est signalée ;
  - une BD dont aucune page ne change n'est pas réécrite ; si les poids
    annoncés par l'archive sont tous sous le maximum, ses pages ne sont pas lues ;
  - une BD d'un autre format est lue dans une copie CBZ de travail, et son
    original (Original) n'est remplacé par un CBZ que si celui-ci est plus
    léger ;
  - les fichiers système inutiles (system_files) sont retirés : une BD qui en
    contient est réécrite dans tous les cas, même sans page à alléger, même si
    le CBZ n'est pas plus léger.

Fonctions publiques :
  compress_cbz_pages(path, target_bytes, find_reference, open_writer, ...)
  examine_page(name, data)            format visé, dimensions, images multiples
  lighten_page(name, data, ...)       une page (lot et aperçu)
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
from modules.qt.comic_info import comic_info_member, comic_info_with_page_weights
from modules.qt.converted_cbz import check_source_unchanged, delete_source
from modules.qt.entries import (_has_several_images, create_entry, open_checked_image,
                                oriented_size, page_format)
from modules.qt.system_files import OnlySystemFilesError, system_files_of_zip
from modules.qt.target_size import (ABOVE, START_QUALITY, convert_page_to_target, page_count,
                                    reference_size)

# Formats gardés ; tous les autres passent en JPEG
_KEPT_FORMATS = ("WEBP", "AVIF")


@dataclass
class CompressedCbz:
    """Résultat d'une BD, non réécrite si compressed vaut 0 et system_files est
    vide. compressed : nombre de pages allégées ; system_files : noms des
    fichiers système retirés ; above : noms des pages encore au-dessus de leur maximum ;
    failures : pages laissées telles quelles parce qu'illisibles ou refusées
    (échecs de image_ops.convert_image_data, plus "format", celui visé) ; before, after : poids du
    fichier en octets ; not_lighter : le CBZ aurait été au moins aussi lourd que
    l'original, laissé tel quel ; delete_error : l'erreur si l'original, une
    fois son CBZ créé, n'a pas pu être supprimé."""
    compressed: int = 0
    system_files: tuple = ()
    above: list = field(default_factory=list)
    failures: list = field(default_factory=list)
    before: int = 0
    after: int = 0
    not_lighter: bool = False
    delete_error: Exception = None


@dataclass
class Original:
    """BD de l'utilisateur dont le CBZ lu est la copie de travail, ou un ZIP
    sous une autre extension que .cbz. signature : utils.file_signature relevée
    avant la lecture de ses pages."""
    path: str
    signature: tuple
    size: int


@dataclass
class _Page:
    size: tuple = None          # (largeur, hauteur) d'affichage, None si illisible
    target_format: str = "JPEG"
    several_images: bool = False


def examine_page(name, data):
    """_Page d'après l'en-tête de l'image, sans la décoder."""
    try:
        with open_checked_image(data) as img:
            real_ext = posixpath.splitext(name_for_real_format(name, img.format))[1]
            fmt = page_format(real_ext)
            return _Page(oriented_size(img), fmt if fmt in _KEPT_FORMATS else "JPEG",
                         _has_several_images(img))
    except Exception:
        return _Page()  # repli : dimensions inconnues, la page sera signalée si elle est trop lourde


def lighten_page(name, data, target_format, limit, quality=START_QUALITY, should_stop=None):
    """Allège une page trop lourde (`limit` : son poids maximum en octets) ;
    rend ce que rend target_size.convert_page_to_target. La nouvelle page est
    None si elle ne serait pas plus légère, ou si l'image est illisible."""
    entry = create_entry(name, data, IMAGE_EXTS)
    entry.pop("_checked_thumb", None)
    if entry["is_corrupted"]:
        return None, {"kind": "unreadable", "name": name}, None, quality
    new_entry, failure, outcome, quality = convert_page_to_target(
        entry, target_format, limit, quality, should_stop)
    if new_entry is not None and len(new_entry["bytes"]) >= len(data):
        new_entry = None
    return new_entry, failure, outcome, quality


def _free_name(name, old_name, taken):
    """`name`, ou « nom_2 », « nom_3 »… s'il est déjà porté par un autre
    fichier de l'archive (001.png et 001.jpg). « _ » se classe après « . » :
    la page renommée reste derrière celle qui porte déjà ce nom.
    `taken` : Counter des noms en minuscules (deux membres peuvent porter le même)."""
    taken[old_name.lower()] -= 1
    stem, ext = posixpath.splitext(name)
    n = 2
    while taken[name.lower()] > 0:
        name = f"{stem}_{n}{ext}"
        n += 1
    taken[name.lower()] += 1
    return name


def _stems_keeping_order(images, pages, heavy):
    """{id(info): nom sans extension} des pages à renommer pour garder leur place.

    Deux pages de même nom (01.png et 01.tif) ne sont départagées que par leur
    extension : passée en .jpg, la seconde se classerait avant la première.
    Celles qui suivent la première prennent alors un numéro (01.png, 01_2.jpg),
    compressées ou non. `images` : pages dans l'ordre de lecture ; `heavy` : id
    de celles dont le nom peut changer, target_format donnant dans `pages` le
    format visé, ou plusieurs formats possibles (tuple)."""
    groups = []
    for info in images:
        key = natural_key(info.filename)[0]
        if not groups or groups[-1][0] != key:
            groups.append((key, []))
        groups[-1][1].append(info)

    def extensions(info):
        """Extensions possibles à l'arrivée : la page peut rester telle quelle."""
        found = {posixpath.splitext(info.filename)[1].lower()}
        if id(info) in heavy:
            formats = pages[id(info)].target_format
            for fmt in (formats,) if isinstance(formats, str) else formats:
                found.add(".jpg" if fmt == "JPEG" else f".{fmt.lower()}")
        return found

    stems = {}
    for n, (_key, group) in enumerate(groups):
        if all(max(extensions(a)) < min(extensions(b)) for a, b in zip(group, group[1:])):
            continue
        if not any(id(info) in heavy for info in group):
            continue
        following = groups[n + 1][0] if n + 1 < len(groups) else None
        for mark in ("_", "_1_", "_0_"):
            new = {id(info): f"{posixpath.splitext(info.filename)[0]}{mark}{rank}"
                   for rank, info in enumerate(group[1:], 2)}
            # Sinon une autre page porte déjà un nom de ce genre (01_2.jpg)
            if following is None or all(natural_key(s + ".jpg")[0] < following
                                        for s in new.values()):
                break
        stems.update(new)
    return stems


def _read(archive, info):
    _check_member_size(info.file_size)
    return read_zip_member(archive, info)


def compress_cbz_pages(path, target_bytes, find_reference, open_writer, *, permanent=False,
                       zip_kwargs=None, on_page=None, should_stop=None, original=None,
                       destination=None, system_files=()):
    """Allège les pages du CBZ `path` et en retire les fichiers système ; rend
    un CompressedCbz.

    Sans `original`, le CBZ est remplacé sur place. Avec un `original`
    (Original), `path` est seulement lu : le résultat est écrit sous
    `destination`, puis l'original est supprimé (ou remplacé, si `destination`
    est son propre nom). Un résultat qui ne serait pas plus léger que
    l'original n'est pas gardé (not_lighter), sauf si des fichiers système en
    ont été retirés, ici ou pendant la copie de travail (system_files : leurs
    noms, dans ce second cas).

    target_bytes : poids maximum d'une page simple. find_reference : voir
    target_size.reference_size. open_writer : écrivain de CBZ, appelé comme
    converted_cbz.write_cbz. permanent : l'ancien fichier est supprimé
    définitivement au lieu d'aller à la Corbeille. on_page(numéro, total) :
    avancement. should_stop : annulation, relue entre deux pages et entre deux
    essais de qualité ; pendant l'écriture, l'arrêt est levé par l'écrivain.

    Toute erreur (fichier impossible à extraire, disque plein, CBZ qui ne se
    relit pas, BD qui ne contient que des fichiers système) remonte, l'original
    restant intact."""
    from modules.qt.utils import file_signature
    signature = file_signature(path)
    result = CompressedCbz(before=os.path.getsize(path) if original is None else original.size)
    zip_kwargs = dict(zip_kwargs or {"compression": zipfile.ZIP_STORED})

    with open_zip(path) as source:
        system = system_files_of_zip(source)
        if system.nothing_left:
            raise OnlySystemFilesError()
        system_files = tuple(system_files) + system.names
        infos = [i for i in source.infolist() if not i.is_dir() and system.keeps(i)]
        images = [i for i in infos if posixpath.splitext(i.filename)[1].lower() in IMAGE_EXTS]
        # Dans l'ordre d'ouverture : <Page Image="N"> du ComicInfo.xml
        images.sort(key=lambda i: natural_key(i.filename))
        # L'index suffit quand aucune page ne dépasse le poids d'une page
        # simple : une double page a droit à plus, jamais à moins
        all_light = all(i.file_size <= target_bytes for i in images)
        if all_light and not system_files:
            result.after = result.before
            return result
        pages = {}
        for info in () if all_light else images:
            if should_stop is not None and should_stop():
                return result
            pages[id(info)] = examine_page(info.filename, _read(source, info))
        ref_size = reference_size([p.size for p in pages.values() if p.size], find_reference)

        def limit_of(info):
            return target_bytes * page_count(pages[id(info)].size, ref_size)

        heavy = {key for info in images
                 if (key := id(info)) in pages and info.file_size > limit_of(info)}
        # Pages animées ou multiples trop lourdes : rien à faire, seulement signalées
        fixed = {id(i) for i in images if id(i) in heavy and pages[id(i)].several_images}
        result.above += [i.filename for i in images if id(i) in fixed]
        heavy -= fixed
        result.after = result.before
        if not heavy and not system_files:
            return result

        comic_info = comic_info_member(infos, lambda i: i.filename)
        needed = 22 + len(source.comment) + sum(
            i.file_size + 100 + 2 * (len(i.filename.encode("utf-8")) + 8)
            for i in source.infolist())

    if original is None:
        original, destination = Original(path, signature, result.before), path
        must_be_lighter = False
    else:
        must_be_lighter = not system_files
    replaced = os.path.normcase(destination) == os.path.normcase(original.path)
    replacing = {"trash_replaced": not permanent,
                 "source_signature": original.signature} if replaced else {}
    try:
        with open_writer(destination, needed=needed, **replacing, **zip_kwargs) as target:
            # Refermé avant la sortie du bloc : Windows refuse de remplacer un
            # fichier ouvert
            with open_zip(path) as source:
                check_source_unchanged(path, signature)
                _write_pages(source, target, pages, heavy, images, comic_info, limit_of,
                             zip_kwargs, result, on_page, should_stop)
                target.comment = source.comment
                target.expected_count = len(infos)
            check_source_unchanged(original.path, original.signature)
            result.not_lighter = (must_be_lighter and result.compressed > 0
                                  and target.fp.tell() >= original.size)
            if not (result.compressed or system_files) or result.not_lighter:
                raise _NothingToKeep()
    except _NothingToKeep:
        if result.not_lighter:
            result.compressed = 0
            result.above.clear()
        return result
    result.system_files = system_files
    result.after = os.path.getsize(destination)
    if not replaced:
        try:
            delete_source(target, original.path, permanent=permanent,
                          source_signature=original.signature)
        except Exception as e:
            result.delete_error = e
    return result


class _NothingToKeep(Exception):
    """Levée dans le bloc d'écriture : aucune page n'a pu être allégée, ou le
    CBZ ne serait pas plus léger que l'original. Le temporaire est jeté et
    l'original garde sa date."""


def _write_pages(source, target, pages, heavy, images, comic_info, limit_of, zip_kwargs, result,
                 on_page, should_stop):
    """Écrit tous les membres de `source` dans `target`, pages lourdes allégées,
    sauf ses fichiers système. Les autres membres gardent leur ZipInfo (date, commentaire, attributs)."""
    options = {"compress_type": zip_kwargs["compression"],
               "compresslevel": zip_kwargs.get("compresslevel")}
    system = system_files_of_zip(source)
    members = [i for i in source.infolist() if system.keeps(i)]
    # Les ZipInfo viennent d'une nouvelle ouverture : même ordre, mêmes places
    by_offset = {i.header_offset: i for i in images}
    taken = Counter(i.filename.lower() for i in members)
    image_index = {i.header_offset: n for n, i in enumerate(images)}
    stems = _stems_keeping_order(images, pages, heavy)

    def in_place(page, name):
        """`name`, ou le nom qui garde sa place à `page`, avec la même extension."""
        stem = stems.get(id(page))
        return name if stem is None else stem + posixpath.splitext(name)[1]

    # Le nom qu'une page va quitter est libre pour celle qui la précède
    for page in images:
        taken[page.filename.lower()] -= 1
        taken[in_place(page, page.filename).lower()] += 1

    def name_of(page, name):
        return _free_name(in_place(page, name), in_place(page, page.filename), taken)

    def write_unchanged(info, data, page):
        if page is not None and id(page) in stems:
            info = copy.copy(info)
            info.filename = name_of(page, page.filename)
        target.writestr(info, data, **options)

    weights = {}
    quality = START_QUALITY
    done = 0
    late_comic_info = None
    for info in members:
        if comic_info is not None and info.header_offset == comic_info.header_offset:
            late_comic_info = info   # écrit en dernier, une fois les poids connus
            continue
        page = by_offset.get(info.header_offset)
        data = _read(source, info)
        if page is not None:
            done += 1
            if on_page is not None:
                on_page(done, len(images))
        if page is None or id(page) not in heavy:
            write_unchanged(info, data, page)
            continue
        target_format = pages[id(page)].target_format
        new_entry, failure, outcome, quality = lighten_page(
            info.filename, data, target_format, limit_of(page), quality, should_stop)
        if failure is not None:
            result.failures.append(dict(failure, name=info.filename, format=target_format))
        if outcome == ABOVE:
            result.above.append(info.filename)
        if new_entry is None:
            write_unchanged(info, data, page)
            continue
        new_info = zipfile.ZipInfo(name_of(page, new_entry["orig_name"]), info.date_time)
        new_info.external_attr = info.external_attr
        target.writestr(new_info, new_entry["bytes"], **options)
        weights[image_index[info.header_offset]] = len(new_entry["bytes"])
        result.compressed += 1
    if late_comic_info is not None:
        data = system.clean_comic_info(_read(source, late_comic_info))
        # Un TIFF de plusieurs pages compte pour autant de pages à l'ouverture :
        # les numéros de <Page> ne correspondraient plus
        if not any(p.several_images for p in pages.values()):
            data = comic_info_with_page_weights(data, weights)
        target.writestr(late_comic_info, data, **options)
