"""
modules/qt/removed_tags.py — Ce qu'un lot a retiré des BD (« Supprimer les tags
dans toutes les BD d'un dossier », « Nettoyer et alléger les BD »), gardé pour la
fenêtre « Tags supprimés » (removed_tags_qt).

Aucune dépendance Qt. Pour chaque BD d'où un tag est parti : ses pages retirées
avec leur nom et leur place, son ComicInfo.xml d'origine, et, si elle a été
supprimée entièrement, ses autres fichiers. C'est tout ce qu'il faut pour
remettre une page ou refaire la BD.

Les contenus sont copiés à l'octet près dans un dossier temporaire, chacun une
seule fois même s'il vient de centaines de BD : supprimer un tag enregistré ne
change rien ici. Le dossier est effacé quand plus aucune fenêtre ne retient le
RemovedTags (hold).

Une BD n'est inscrite qu'une fois le fichier de l'utilisateur réellement changé
(RemovedComic.finish) : un lot annulé, une erreur ou une BD mise de côté ne
laissent rien. Une copie impossible (disque plein) n'arrête jamais le lot : la
page garde son nom et son compte, et read() donne la raison.
"""

import os
import shutil
import tempfile
import threading
from collections import namedtuple

from modules.qt.archive_names import natural_key
from modules.qt.error_log import log_if_unexpected
from modules.qt.page_tags import digest_of, image_digest_of
from modules.qt.temp_files import get_mosaicview_temp_dir, set_folder_in_use
from modules.qt.utils import file_signature

# position : rang parmi les images de la BD ; content : clé de RemovedTags.read,
# None si la copie a échoué ; image : empreinte de l'image seule, la même pour
# toutes les versions d'un tag
RemovedPage = namedtuple("RemovedPage", "position name content image")

# count : nombre de BD d'où le tag est parti
RemovedTag = namedtuple("RemovedTag", "image content count")


class RemovedComic:
    """Une BD en cours de traitement, puis ce qui en a été retiré.

    path : fichier d'origine ; names : noms de tous ses fichiers, dans l'ordre de
    l'archive ; flattened : le CBZ créé a ses noms mis à plat
    (batch_dialogs_qt._flat_names) ; pages : RemovedPage ; comic_info : contenu du
    ComicInfo.xml d'origine, ou None ; files, comment : autres fichiers [(nom,
    contenu)] et commentaire d'une BD supprimée entièrement (deleted) ; result,
    signature : CBZ obtenu et son état (utils.file_signature), None si deleted.

    Sans store, rien n'est gardé."""

    def __init__(self, path="", store=None):
        self.path = path
        self._store = store
        self.names = ()
        self.flattened = False
        self.pages = []
        self.comic_info = None
        self.files = []
        self.comment = b""
        self.deleted = False
        self.result = self.signature = None

    def describe(self, names, flattened=False):
        self.names = tuple(names)
        self.flattened = flattened

    def add_page(self, position, name, data):
        if self._store is not None:
            self.pages.append(RemovedPage(position, name, self._store.keep(data),
                                          image_digest_of(data)))

    def add_file(self, name, data):
        if self._store is not None:
            self.files.append((name, self._store.keep(data)))

    def set_comic_info(self, data):
        if self._store is not None:
            self.comic_info = self._store.keep(data)

    def finish(self, result=None):
        """La BD est changée sur le disque. result : son CBZ, None si elle a été
        supprimée entièrement."""
        if self._store is None or not self.pages:
            return
        self.deleted = result is None
        self.result = result
        self.signature = None if result is None else file_signature(result)
        self.pages.sort()
        self._store.comics.append(self)


class RemovedTags:
    """Tout ce qu'un lot a retiré. comics : RemovedComic inscrites ; error :
    première erreur de copie, ou None."""

    def __init__(self):
        self.comics = []
        self.error = None
        self._folder = None
        self._contents = set()
        self._holders = set()
        # Le thread qui réintègre un tag lâche aussi les contenus (tag_restore_qt)
        self._lock = threading.Lock()

    def comic(self, path):
        """RemovedComic à remplir pendant le traitement de la BD `path`."""
        return RemovedComic(path, self)

    def tags(self):
        """RemovedTag de chaque tag parti, du plus fréquent au moins fréquent."""
        counts, contents = {}, {}
        for comic in self.comics:
            for image in {page.image: None for page in comic.pages}:
                counts[image] = counts.get(image, 0) + 1
            for page in comic.pages:
                contents[page.image] = contents.get(page.image) or page.content
        return sorted((RemovedTag(image, contents[image], count)
                       for image, count in counts.items()), key=lambda tag: -tag.count)

    def comics_with(self, images):
        """BD d'où au moins un des tags `images` (empreintes) est parti, chacune
        une fois, par chemin."""
        return sorted((comic for comic in self.comics
                       if any(page.image in images for page in comic.pages)),
                      key=lambda comic: natural_key(comic.path))

    def keep(self, data):
        """Copie `data` dans le dossier temporaire ; rend sa clé, None si la
        copie échoue."""
        content = digest_of(data)
        if content not in self._contents:
            try:
                if self._folder is None:
                    self._folder = tempfile.mkdtemp(prefix="removedtags_",
                                                    dir=get_mosaicview_temp_dir())
                    set_folder_in_use(self._folder, True)
                with open(os.path.join(self._folder, content), "wb") as f:
                    f.write(data)
            except OSError as e:
                log_if_unexpected(e)
                self.error = self.error or e
                return None
            self._contents.add(content)
        return content

    def read(self, content):
        """Octets gardés sous la clé `content` ; lève la raison s'ils n'ont pas
        pu être copiés."""
        if content is None:
            raise self.error
        with open(os.path.join(self._folder, content), "rb") as f:
            return f.read()

    def hold(self):
        """Retient les contenus ; rend la fonction qui les lâche, sans effet
        après son premier appel. Le dernier lâcher efface tout."""
        holder = object()
        with self._lock:
            self._holders.add(holder)

        def release():
            with self._lock:
                if holder in self._holders:
                    self._holders.remove(holder)
                    if not self._holders:
                        self._delete()
        return release

    def _delete(self):
        self.comics = []
        self._contents.clear()
        if self._folder is not None:
            # Un fichier encore lu par une fenêtre qui se ferme reste : effacé
            # avec les autres temporaires à la fermeture de l'application
            shutil.rmtree(self._folder, ignore_errors=True)
            set_folder_in_use(self._folder, False)
            self._folder = None
