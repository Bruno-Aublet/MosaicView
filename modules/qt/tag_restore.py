"""
modules/qt/tag_restore.py — Remet dans une BD des tags qu'un lot en a retirés, ou
refait une BD que le lot a supprimée parce qu'elle ne contenait que des tags.

Aucune dépendance Qt. Tout vient de ce que le lot a gardé
(removed_tags.RemovedTags) : ni les tags enregistrés, ni la Corbeille ne servent.

- La page reprend son nom d'origine, qui la remet à sa place, et son <Page> du
  ComicInfo.xml d'origine. Dans un CBZ aux noms mis à plat (ancien CBR, CB7 ou
  CBT), elle reçoit un nom à plat, choisi pour tomber à sa place.
- Une BD qui n'est plus telle que le lot l'a laissée est refusée, et rien n'est
  jamais écrasé : une page ou un fichier de même nom fait refuser la BD.
- Toute erreur laisse la BD intacte (converted_cbz.write_cbz).

Fonctions publiques :
  restore_tags(store, comic, images, flat_names, ...)   pages des tags, ou BD entière
  restored_path(comic)                                  fichier que restore_tags écrit
"""

import os
import posixpath
import time
import zipfile

from modules.qt.archive_names import IMAGE_EXTS, natural_key, open_zip, read_zip_member
from modules.qt.comic_info import comic_info_member, comic_info_with_pages_back
from modules.qt.converted_cbz import write_cbz
from modules.qt.utils import file_signature, unique_names


class ComicChangedError(Exception):
    """La BD n'est plus telle que le lot l'a laissée, ou n'est plus là."""

    expected_error = True

    def __str__(self):
        from modules.qt.localization import _
        return _("dialogs.removed_tags.restore_changed")


class NameTakenError(Exception):
    """Un fichier porte déjà le nom à rendre : rien n'est écrit."""

    expected_error = True

    def __init__(self, name):
        super().__init__(name)
        self.name = name

    def __str__(self):
        from modules.qt.localization import _
        return _("dialogs.removed_tags.restore_name_taken", name=self.name)


def restored_path(comic):
    """Chemin du CBZ que restore_tags écrit pour la BD `comic` (RemovedComic)."""
    return os.path.splitext(comic.path)[0] + ".cbz" if comic.deleted else comic.result


def restore_tags(store, comic, images, flat_names, *, zip_kwargs, before_write=None):
    """Remet dans la BD `comic` (RemovedComic de `store`, RemovedTags), en une
    seule écriture, toutes les pages des tags `images` (empreintes) qu'elle a
    perdus, ou la refait avec tous ses tags si le lot l'a supprimée. flat_names :
    batch_dialogs_qt._flat_names. before_write() : appelée avant chaque écriture,
    interrompt en levant une exception.

    Rend le nombre de ces tags remis. Les pages remises sortent de ce que `store`
    garde."""
    count = len({page.image for page in comic.pages if page.image in images})
    if comic.deleted:
        _recreate(store, comic, flat_names, zip_kwargs, before_write)
        rest = []
    else:
        _put_back(store, comic, images, flat_names, zip_kwargs, before_write)
        rest = [page for page in comic.pages if page.image not in images]
        comic.signature = file_signature(comic.result)
    comic.pages = rest
    if not rest:
        store.comics = [c for c in store.comics if c is not comic]
    return count


def _member_room(name, size):
    """Place d'un fichier dans un CBZ, en-têtes compris."""
    return size + 100 + 2 * (len(name.encode("utf-8")) + 8)


# ── BD supprimée entièrement ────────────────────────────────────────────────

def _recreate(store, comic, flat_names, zip_kwargs, before_write):
    destination = restored_path(comic)
    if not os.path.isdir(os.path.dirname(destination)):
        raise ComicChangedError()
    contents = [(page.name, page.content) for page in comic.pages] + comic.files
    names = [name for name, _content in contents]
    if comic.flattened:
        flat = flat_names(names)
        names = [flat[name] for name in names]
    members = [(name, store.read(content))
               for name, (_old, content) in zip(unique_names(names), contents)]
    needed = 22 + len(comic.comment) + sum(_member_room(name, len(data)) for name, data in members)

    def check_free():
        if os.path.lexists(destination):
            raise NameTakenError(os.path.basename(destination))

    check_free()
    with write_cbz(destination, needed=needed, before_write=before_write, **zip_kwargs) as target:
        for name, data in members:
            target.writestr(name, data)
        target.comment = comic.comment
        target.expected_count = len(members)
        check_free()    # créé entre-temps par un autre programme


# ── BD dont des tags sont partis ────────────────────────────────────────────

def _is_image(name):
    return posixpath.splitext(name)[1].lower() in IMAGE_EXTS


def _put_back(store, comic, tags, flat_names, zip_kwargs, before_write):
    path = comic.result
    if comic.signature is None or file_signature(path) != comic.signature:
        raise ComicChangedError()
    back = sorted(page for page in comic.pages if page.image in tags)
    data_of = {page.position: store.read(page.content) for page in back}
    original_info = None if comic.comic_info is None else store.read(comic.comic_info)

    with open_zip(path) as source:
        infos = source.infolist()
        files = [i for i in infos if not i.is_dir()]
        comment = source.comment
    names = _names_back(comic, back, [i.filename for i in files], flat_names)
    new_names = {name: position for position, name in names.items()}
    images = sorted([i.filename for i in files if _is_image(i.filename)] + list(new_names),
                    key=natural_key)
    ranks = {rank: new_names[name] for rank, name in enumerate(images) if name in new_names}
    comic_info = comic_info_member(files, lambda i: i.filename)
    options = {"compress_type": zip_kwargs["compression"],
               "compresslevel": zip_kwargs.get("compresslevel")}
    needed = (22 + len(comment) + sum(_member_room(i.filename, i.file_size) for i in infos)
              + sum(_member_room(names[p], len(data)) for p, data in data_of.items()))

    with write_cbz(path, needed=needed, source_signature=comic.signature,
                   before_write=before_write, **zip_kwargs) as target:
        # Refermé avant la sortie du bloc : Windows refuse de remplacer un
        # fichier ouvert
        with open_zip(path) as source:
            for info in source.infolist():
                data = b"" if info.is_dir() else read_zip_member(source, info)
                if comic_info is not None and info.header_offset == comic_info.header_offset:
                    data = _comic_info_back(data, original_info, ranks, len(images))
                target.writestr(info, data, **options)
            for position, name in names.items():
                target.writestr(zipfile.ZipInfo(name, time.localtime()[:6]), data_of[position],
                                **options)
            target.comment = source.comment
            target.expected_count = len(files) + len(names)


def _comic_info_back(data, original, ranks, page_count):
    """ComicInfo.xml `data` de la BD, avec les <Page> des pages remises. Resté
    celui d'origine, il les a toujours : le lot n'y touche pas quand ses numéros
    ne sont pas ceux des fichiers (TIFF de plusieurs pages)."""
    if data == original:
        return data
    return comic_info_with_pages_back(data, original, ranks, page_count)


def _names_back(comic, back, names, flat_names):
    """{place d'origine: nom dans le CBZ} des pages `back` à remettre parmi les
    fichiers `names`."""
    taken = {name.lower() for name in names}
    images = [name for name in names if _is_image(name)]
    missing = {page.position for page in comic.pages}
    removed = {page.name for page in comic.pages}
    result = {}
    for page in back:
        missing.discard(page.position)
        name = page.name
        if comic.flattened:
            members = [n for n in comic.names if n not in removed] + [page.name]
            rank = page.position - sum(other < page.position for other in missing)
            name = _flat_name(flat_names(members)[page.name], rank,
                              sorted(images, key=natural_key), taken)
        if name.lower() in taken:
            raise NameTakenError(name)
        taken.add(name.lower())
        images.append(name)
        result[page.position] = name
    return result


def _flat_name(name, rank, images, taken):
    """`name`, ou un nom proche, qui met la page au rang `rank` parmi `images`
    (triées). Faute d'un tel nom, `name`."""
    before = images[rank - 1] if 0 < rank <= len(images) else None
    after = images[rank] if rank < len(images) else None
    if before is None:
        candidates = (name, "0000_" + name, "!" + name)
    else:
        stem = posixpath.splitext(before)[0]
        candidates = (name, f"{stem}_{name}", f"{stem} {name}")
    for candidate in candidates:
        key = natural_key(candidate)
        if (candidate.lower() not in taken
                and (before is None or natural_key(before) < key)
                and (after is None or key < natural_key(after))):
            return candidate
    return name
