"""
modules/qt/page_preview.py — Pages montrées par l'aperçu de la compression
(page_preview_qt), et leur compression au réglage choisi : poids maximum ou
qualité.

Aucune dépendance Qt, rien n'est jamais écrit sur le disque. La compression est
celle de la commande qui suivra : page_weight pour le lot « Réduire le poids des
pages des BD » (ComicPages), page_cleaning pour « Nettoyer et alléger les BD »
(CleanedPages), target_size ou image_ops pour « Convertir ou compresser »
(DocumentPages).

Une source de pages :
  open()                          nombre de pages et page montrée en premier
  read(index)                     PreviewPage
  compress(page, setting, stop)   PreviewResult
  close()

setting : poids maximum d'une page simple, en octets, ou une PageQuality
(DocumentPages seulement).

Une archive n'est ouverte que le temps d'une lecture : ouverte entre deux pages,
elle empêcherait Windows de la remplacer.
"""

import os
import posixpath
import time
from dataclasses import dataclass

from modules.qt.archive_members import _list_7z_members, open_archive
from modules.qt.archive_names import IMAGE_EXTS
from modules.qt.archive_type_detector import detect_archive_type
from modules.qt.entries import page_size
from modules.qt.image_ops import convert_image_data
from modules.qt.localization import _
from modules.qt.page_weight import examine_page, lighten_page
from modules.qt.target_size import (ABOVE, START_QUALITY, convert_page_to_target, page_count,
                                    reference_size)

# Pages d'une archive lues pour connaître la forme d'une page simple. Le lot les
# lit toutes ; quelques-unes, réparties dans la BD, donnent la même forme sans
# faire attendre
_SAMPLE_PAGES = 7
# Davantage quand les dimensions décident aussi si une page est inhabituelle
_SAMPLE_PAGES_SIZE = 15

# Délai de réponse du process PDF pour une page
_PDF_TIMEOUT = 120

# Ce que devient la page
LIGHT = "light"                  # déjà assez légère : non modifiée
NOT_COMPRESSED = "several"       # image animée ou TIFF de plusieurs pages : non modifiée
COMPRESSED = "compressed"        # dans le poids maximum, ou à la qualité choisie
TOO_HEAVY = "above"              # compressée, encore au-dessus
UNCHANGED = "unchanged"          # trop lourde, mais la compresser ne l'allégerait pas
FAILED = "failed"                # échec (PreviewResult.failure)
SMALL = "small"                  # déjà assez petite et assez légère : non modifiée
TAG = "tag"                      # page d'un tag enregistré : elle sera supprimée
UNUSUAL = "unusual"              # dimensions inhabituelles : l'utilisateur sera consulté


class PreviewError(Exception):
    """BD ou page impossible à montrer. text() : raison dans la langue courante."""

    expected_error = True  # fichier abîmé ou protégé : jamais écrite dans le journal des erreurs

    def __init__(self, text_fn):
        super().__init__()
        self.text = text_fn


class PreviewStopped(Exception):
    """Lecture abandonnée : autre page demandée, ou fenêtre fermée."""


@dataclass(frozen=True)
class PageQuality:
    """Qualité de 1 à 100 ; lossless : WebP sans perte."""
    quality: int
    lossless: bool = False


@dataclass
class PreviewPage:
    index: int
    name: str
    data: bytes


@dataclass
class PreviewResult:
    """data : octets de la page compressée, None si elle reste telle quelle.
    pages, limit : nombre de pages de l'image, et poids auquel elle a droit.
    failure, format : échec de image_ops.convert_image_data et format visé.
    asked : résultat sous réserve de la réponse de l'utilisateur, consulté à la
    fin du lot."""
    outcome: str
    data: bytes = None
    pages: int = 1
    limit: int = 0
    failure: dict = None
    format: str = ""
    asked: bool = False


def _size_of(data):
    try:
        return tuple(page_size(data))
    except Exception:
        return None  # repli : dimensions illisibles, comptée comme une page simple


def size_change_text(before, after):
    """Écart de poids en pourcentage : « -72% », « +15% », « 0% ». Une page
    n'est jamais annoncée à -100%, elle pèse toujours quelque chose."""
    if not before:
        return ""
    change = max(-99, round(100 * (after - before) / before))
    return f"{change:+d}%" if change else "0%"


def _heaviest(sizes):
    """Rang de la page la plus lourde ; la première si un poids est inconnu."""
    if not sizes or any(s is None for s in sizes):
        return 0
    return sizes.index(max(sizes))


def _sample(count, wanted=_SAMPLE_PAGES):
    """Rangs de `wanted` pages au plus, réparties sur toute la BD."""
    if count <= wanted:
        return list(range(count))
    return [i * (count - 1) // (wanted - 1) for i in range(wanted)]


class ComicPages:
    """Pages d'une BD du lot « Réduire le poids des pages des BD »."""

    _SAMPLE = _SAMPLE_PAGES

    def __init__(self, path, find_reference, should_stop):
        """find_reference : voir target_size.reference_size. should_stop() :
        lecture à abandonner."""
        self._path = path
        self._find_reference = find_reference
        self._should_stop = should_stop
        self._kind = None
        self._names = []
        self._sizes = []            # poids annoncés, None si inconnu
        self._tags = frozenset()    # rangs des tags, hors de la recherche d'une page simple
        self._ref_size = None       # connue à la première compression
        self._pdf = None            # (process, file d'entrée, canal de sortie)
        self._pdf_first = None      # première page d'un PDF, lue par open()

    def open(self):
        kind = detect_archive_type(self._path)
        if kind is None and self._path.lower().endswith(".pdf"):
            kind = "PDF"
        if kind is None:
            raise PreviewError(lambda: _("messages.errors.batch_unknown_format"))
        if kind in ("EPUB", "MOBI"):
            raise PreviewError(lambda: _("dialogs.batch_page_weight.kept_book"))
        self._kind = kind
        if kind == "PDF":
            self._pdf_first = self._read_pdf(0)
            return len(self._names), 0
        with open_archive(self._path, kind) as archive:
            pages = self._images(archive)
            sizes = [m.size for m in pages]
            self._names = [m.name for m in pages]
        if not pages:
            raise PreviewError(lambda: _("messages.errors.batch_empty_archive"))
        if kind == "CB7":           # poids que le lecteur commun ne donne pas
            listed = {}
            _list_7z_members(self._path, listed)
            sizes = [listed.get(name) for name in self._names]
        self._sizes = sizes
        return len(pages), _heaviest(sizes)

    @staticmethod
    def _images(archive):
        return [m for m in archive.files()
                if posixpath.splitext(m.name)[1].lower() in IMAGE_EXTS]

    def read(self, index):
        if self._kind == "PDF":
            first, self._pdf_first = self._pdf_first, None
            return first if first is not None and index == 0 else self._read_pdf(index)
        with open_archive(self._path, self._kind) as archive:
            member = self._images(archive)[index]
            return PreviewPage(index, member.name, archive.read(member))

    def compress(self, page, target_bytes, should_stop):
        info = examine_page(page.name, page.data)
        if info.several_images and len(page.data) > target_bytes:
            return PreviewResult(NOT_COMPRESSED)
        if self._ref_size is None:
            self._ref_size = self._reference()
        pages = page_count(info.size, self._ref_size)
        limit = target_bytes * pages
        if len(page.data) <= limit:
            return PreviewResult(LIGHT, None, pages, limit)
        new_entry, failure, outcome, _quality = lighten_page(
            page.name, page.data, info.target_format, limit, should_stop=should_stop)
        return _result(new_entry, failure, outcome, pages, limit, info.target_format)

    def _reference(self):
        """Dimensions d'une page simple (celles d'un PDF : _read_pdf)."""
        sizes = []
        with open_archive(self._path, self._kind) as archive:
            members = [m for i, m in enumerate(self._images(archive)) if i not in self._tags]
            for i in _sample(len(members), self._SAMPLE):
                if self._should_stop():
                    raise PreviewStopped()
                try:
                    sizes.append(_size_of(archive.read(members[i])))
                except Exception:
                    pass  # repli : page illisible, les autres donnent la forme d'une page
        return reference_size([s for s in sizes if s], self._find_reference)

    def _read_pdf(self, index):
        """Page `index` telle que le lot l'écrirait. Le process PDF est gardé
        pour la page suivante ; il referme le PDF après chacune."""
        from modules.qt.pdf_loading_qt import (_spawn_pdf_process, pdf_image_ext,
                                               pdf_page_error_text, read_pdf_message)
        if self._pdf is None:
            self._pdf = _spawn_pdf_process()
        answered = False
        try:
            self._pdf[1].put(("preview_page", self._path, index))
            deadline = time.monotonic() + _PDF_TIMEOUT
            while True:
                if self._should_stop():
                    raise PreviewStopped()
                message = read_pdf_message(self._pdf[2], self._pdf[0], 0.1)
                if message is None:
                    if time.monotonic() > deadline:
                        raise PreviewError(lambda: _("messages.errors.pdf_failure.no_response"))
                    continue
                if message[0] == "process_stopped":
                    raise PreviewError(lambda: _("messages.errors.pdf_failure.process_stopped"))
                if message[0] != "_debug":
                    break
            answered = True
        finally:
            if not answered:    # une réponse tardive passerait pour la suivante
                self.close()
        kind = message[0]
        if kind == "password_error":
            raise PreviewError(lambda: _("messages.errors.pdf_failure.password"))
        if kind == "empty_pdf":
            raise PreviewError(lambda: _("messages.errors.pdf_failure.empty"))
        if kind == "page_error":
            raise PreviewError(lambda: pdf_page_error_text(message))
        if kind != "preview_page":
            raise PreviewError(lambda: str(message[1]))
        _kind, data, sizes = message
        self._names = [str(i + 1).zfill(max(2, len(str(len(sizes))))) for i in range(len(sizes))]
        self._ref_size = reference_size([s for s in sizes if s], self._find_reference)
        return PreviewPage(index, self._names[index] + pdf_image_ext(data), data)

    def close(self):
        if self._pdf is not None:
            from modules.qt.pdf_loading_qt import _kill_pdf_process
            engine, self._pdf = self._pdf, None
            _kill_pdf_process(*engine)


class CleanedPages(ComicPages):
    """Pages d'une BD du lot « Nettoyer et alléger les BD » : tags signalés,
    dimensions réduites, puis poids. La page montrée en premier est la plus
    lourde parmi celles qui ne sont ni un tag ni de dimensions inhabituelles."""

    _SAMPLE = _SAMPLE_PAGES_SIZE

    def __init__(self, path, find_reference, should_stop, steps, load_tags):
        """steps : page_cleaning.CleaningSteps, sans son poids, donné à chaque
        compression. load_tags() : page_tags.TagIndex, None pour garder les
        tags ; appelée dans le thread de l'aperçu."""
        super().__init__(path, find_reference, should_stop)
        self._steps = steps
        self._load_tags = load_tags

    def open(self):
        from modules.qt.page_tag_removal import _tag_positions
        count, heaviest = super().open()
        if self._kind == "DJVU":
            raise PreviewError(lambda: _("dialogs.batch_page_weight.kept_to_convert"))
        tags = self._load_tags()
        if tags is not None:
            with open_archive(self._path, self._kind) as archive:
                self._tags = frozenset(_tag_positions(archive, self._images(archive), tags))
        return count, self._first_shown(count, heaviest)

    def _first_shown(self, count, heaviest):
        """Rang de la page montrée en premier ; à défaut de page habituelle, la
        plus lourde de celles qui ne sont pas un tag."""
        ranks = [i for i in range(count) if i not in self._tags]
        if not ranks:
            return heaviest
        if not any(self._sizes[i] is None for i in ranks):
            ranks.sort(key=lambda i: -self._sizes[i])
        if not (self._steps.dimension and self._steps.detect):
            return ranks[0]
        self._ref_size = self._reference()
        for i in ranks:
            if self._should_stop():
                raise PreviewStopped()
            try:
                size = _size_of(self.read(i).data)
            except Exception:
                continue    # repli : page illisible, une autre est montrée
            if size and not self._case(size).questions():
                return i
        return ranks[0]

    def _case(self, size):
        """Questions que pose une page de cette taille, seule."""
        from modules.qt.page_multiples import WIDTH, PagesCase
        target = self._steps.dimension
        targets = (target, None) if self._steps.axis == WIDTH else (None, target)
        return PagesCase({0: size}, {0: ""}, self._ref_size, targets, shrink_only=True)

    def compress(self, page, target_bytes, should_stop):
        from modules.qt.page_cleaning import CleanedCbz, _changed_page, _Plan
        from modules.qt.page_dimensions import _examine, _reduced_size
        from modules.qt.page_multiples import single_page
        if page.index in self._tags:
            return PreviewResult(TAG)
        if not self._steps.dimension:
            return super().compress(page, target_bytes, should_stop)
        if self._ref_size is None:
            self._ref_size = self._reference()
        info = _examine(page.name, page.data)
        ref, multiple, asked = self._ref_size, 1, False
        if info.size and ref and self._steps.detect:
            case = self._case(info.size)
            if case.questions():
                return PreviewResult(UNUSUAL)
            multiple = case.multiples()[0].get(self._steps.axis, 0)
            asked = case.wide       # réponse proposée d'office, à confirmer
            if case.wide and case.doubles:
                ref = single_page(ref, True)
        new_size = info.size and _reduced_size(info.size, self._steps.dimension,
                                               self._steps.axis, multiple)
        pages = page_count(info.size, ref)
        limit = target_bytes * pages
        plan = _Plan([], {0: info}, {0: new_size} if new_size else {}, {0: limit}, set(), set())
        done = CleanedCbz()
        entry, _resized, _lighter, _quality = _changed_page(
            page.name, page.data, 0, plan, START_QUALITY, done, should_stop)
        if done.failures:
            return PreviewResult(FAILED, None, pages, limit, done.failures[0],
                                 plan.weight_format(0), asked)
        if done.above:
            outcome = (NOT_COMPRESSED if info.several_images
                       else UNCHANGED if entry is None else TOO_HEAVY)
        else:
            outcome = SMALL if entry is None else COMPRESSED
        return PreviewResult(outcome, entry and entry["bytes"], pages, limit, asked=asked)


class DocumentPages:
    """Pages sélectionnées d'un document ouvert (« Convertir ou compresser »)."""

    def __init__(self, entries, target_format, reference):
        """entries : pages à montrer. reference() : dimensions d'une page
        simple du document. Les entrées sont copiées : décoder une page ne
        touche pas à celles du document."""
        self._entries = [dict(e, img=None) for e in entries]
        self._format = target_format
        self._reference = reference
        self._ref_size = None

    def open(self):
        return len(self._entries), _heaviest([len(e.get("bytes") or b"") for e in self._entries])

    def read(self, index):
        entry = self._entries[index]
        return PreviewPage(index, os.path.basename(entry["orig_name"]), entry.get("bytes") or b"")

    def compress(self, page, setting, should_stop):
        if isinstance(setting, PageQuality):
            # Toute page est réencodée, même si elle en sort plus lourde :
            # c'est ce que fait la commande
            new_entry, failure = convert_image_data(
                dict(self._entries[page.index]), self._format, setting.quality,
                lossless=setting.lossless)
            return _result(new_entry, failure, None, 1, 0, self._format)
        if self._ref_size is None:
            self._ref_size = self._reference()
        pages = page_count(_size_of(page.data), self._ref_size)
        limit = setting * pages
        new_entry, failure, outcome, _quality = convert_page_to_target(
            dict(self._entries[page.index]), self._format, limit, should_stop=should_stop)
        return _result(new_entry, failure, outcome, pages, limit, self._format)

    def close(self):
        """Rien d'ouvert."""


def _result(new_entry, failure, outcome, pages, limit, target_format):
    """PreviewResult d'après ce que rend target_size.convert_page_to_target."""
    if failure is not None:
        return PreviewResult(FAILED, None, pages, limit, failure, target_format)
    if new_entry is None:
        return PreviewResult(UNCHANGED if outcome == ABOVE else LIGHT, None, pages, limit)
    return PreviewResult(TOO_HEAVY if outcome == ABOVE else COMPRESSED, new_entry["bytes"],
                         pages, limit)
