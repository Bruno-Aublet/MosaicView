"""
modules/qt/page_tags_qt.py — Fenêtre « Tags à supprimer » : les pages de tag
que l'application sait reconnaître (page_tags).

Une seule fenêtre pour toute l'application, les tags étant communs aux deux
panneaux (show_page_tags_window). Une page choisie par l'utilisateur (page d'une
BD, image déposée ou choisie) est enregistrée aussitôt et montrée sélectionnée.
Seuls passent par la zone « À ajouter », jusqu'au clic sur « Ajouter », les tags
d'un fichier .mvtags, que l'utilisateur n'a pas encore vus, et les pages unies.
Un double-clic ouvre un tag dans une visionneuse sans aucun outil : un tag
n'est jamais modifié.
"""

import html
import os
import threading
import time
from collections import deque, namedtuple
from itertools import groupby

from PySide6.QtCore import (QEvent, QItemSelectionModel, QObject, QPointF, QRect, QSize, Qt,
                            QThread, Signal)
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QFrame, QHBoxLayout, QLabel,
                               QListView, QListWidget, QListWidgetItem, QPushButton, QStyle,
                               QStyledItemDelegate, QVBoxLayout)

from modules.qt.app_window_qt import AppWindowMixin
from modules.qt.canvas_overlay_qt import hide_canvas_text, show_canvas_text
from modules.qt.comic_info import page_entries
from modules.qt.config_manager import get_config_manager
from modules.qt.dialogs_qt import ConfirmYNDialog, ErrorDialog, InfoDialog
from modules.qt.duplicate_detection_qt import delete_pages
from modules.qt.entries import open_page_image
from modules.qt.error_log import log_if_unexpected
from modules.qt.file_operations_qt import _open_file_location
from modules.qt.file_picker_qt import (ask_open_files, ask_save_file, file_filter,
                                       file_filter_text)
from modules.qt.font_loader import resource_path
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.localization import _
from modules.qt.mosaic_canvas import THUMB_SIZES, _get_pixmap_for_size, _pil_to_qimage
from modules.qt.page_preview_qt import _ZOOM_STEP, _ImagePane, _LinkedView, _release
from modules.qt.page_tags import (DamagedTagError, ExportCancelled, TAGS_EXT,
                                  TagsFileChangedError, add_tag, delete_tag, delete_thumb,
                                  digest_of, entries_that_are_tags, examine_page, export_tags,
                                  image_digest_of, list_tags, pack_thumb, read_image_file,
                                  read_proposed_pages, read_tag, read_tags_file, save_thumb,
                                  saved_image_digest, saved_page, tag_index, unpack_thumb)
from modules.qt.state import get_current_theme
from modules.qt.temp_files import exception_text
from modules.qt.undo_redo import entry_key
from modules.qt.utils import (dispose_qthread, format_file_size, park_qthread,
                              register_cancel_on_close, setup_path_label_context_menu,
                              unregister_cancel_on_close)

_THUMB_SIZE = (120, 170)
_DIGEST_ROLE = Qt.UserRole
# Noms cités pour des fichiers refusés ; les suivants sont seulement comptés
_MAX_NAMES = 5

# Page proposée : data vaut None pour un fichier du disque (image, ou fichier de
# tags et toutes ses pages), lu par le worker
TagSource = namedtuple("TagSource", "name data path", defaults=(None, None))

# Page proposée, une fois examinée. page : ExaminedPage à la vignette compressée
# (pack_thumb) ; size : poids en octets ; origin : _Origin d'une page venue d'un
# fichier de tags, sinon None. Une telle page n'a pas ses octets (data vaut
# None) : elle est relue dans ce fichier au moment voulu (read_proposed_pages)
_Candidate = namedtuple("_Candidate", "digest data page size origin")

# position : rang de la page dans le fichier `path` ; cancelled : Event de
# l'import dont elle vient, posé s'il est annulé
_Origin = namedtuple("_Origin", "path position cancelled")

# Un travail plus court n'affiche pas de texte d'avancement, qui ne ferait que
# clignoter
_TEXT_DELAY = 0.3

_FINISHED = object()


class _TagsSignal(QObject):
    """Des tags viennent d'être enregistrés ou supprimés."""
    changed = Signal()


tags_signal = _TagsSignal()


class _TagWorker(QThread):
    """Lit et vérifie les tags et les pages proposées, l'un après l'autre. Les
    pages proposées passent avant les tags enregistrés. Un tag dont la vignette
    est prête (saved_page) est montré sans être lu, et vérifié en dernier.

    L'examen d'un fichier de tags et l'ajout de ses pages peuvent durer des
    minutes : ce sont des générateurs (_long), avancés d'une page à la fois, et
    tout le reste passe entre deux pages."""

    indexed   = Signal(object, str)             # Tag, empreinte de son image (image_digest_of)
    stored    = Signal(object, object, object)  # Tag, ExaminedPage | None (abîmé), QImage | None
    damaged   = Signal(object)                  # Tag déjà montré, qui se révèle abîmé
    candidate = Signal(object, object)          # _Candidate, QImage
    # Nom d'un fichier refusé (ni image lisible, ni fichier de tags), Event de
    # son import ou None, nombre de pages attendues qui ne viendront pas
    refused   = Signal(str, object, int)
    found     = Signal(int, object)             # pages d'un fichier de tags, Event de son import
    added     = Signal(object, object, object, int)  # _Candidate, Tag, QImage, pourcentage
    add_done  = Signal(object)                  # exception qui a arrêté l'ajout, ou None
    opened    = Signal(object)                  # QImage en taille réelle
    not_opened = Signal(str)                    # raison
    export_progress = Signal(int)               # pourcentage
    exported  = Signal(int, int)                # tags écrits, tags abîmés laissés de côté
    not_exported = Signal(str)                  # raison
    export_stopped = Signal()                   # annulé

    def __init__(self):
        super().__init__()
        self._cancelled = threading.Event()
        self._jobs = deque()
        self._long = deque()        # générateurs : imports et ajouts
        self._to_load = deque()     # tags à montrer
        self._to_index = deque()    # parmi eux, ceux dont l'image n'est pas encore connue
        self._to_verify = deque()   # tags montrés d'après leur vignette gardée
        self._unverified = {}       # empreinte de l'image -> Tag pas encore montré ou vérifié
        # Page à agrandir : une nouvelle demande remplace celle qui attend
        # (molette tournée vite)
        self._to_open = deque(maxlen=1)
        self._wake = threading.Event()

    def load(self, tags):
        """Tags à montrer. À appeler avant start()."""
        self._to_load.extend(tags)
        self._to_index.extend(tags)

    def examine(self, source):
        """Page choisie par l'utilisateur."""
        self._add(lambda: self._examine(source.name, lambda: source.data if source.data is not None
                                        else read_image_file(source.path)))

    # cancelled : Event qui arrête ce travail seul, sans arrêter le worker

    def import_tags(self, source, cancelled):
        """Propose les pages d'un fichier de tags."""
        self._long.append(self._import_tags(source, cancelled))
        self._wake.set()

    def add_tags(self, candidates, cancelled):
        """Enregistre les pages acceptées de « À ajouter »."""
        self._long.append(self._add_tags(candidates, cancelled))
        self._wake.set()

    def export(self, path, cancelled):
        self._add(lambda: self._export(path, cancelled))

    def keep_thumb(self, tag, page):
        """Garde la vignette d'un tag qui vient d'être enregistré (page :
        ExaminedPage de pack_thumb)."""
        self._add(lambda: self._save_thumb(tag, unpack_thumb(page)))

    def open_page(self, read):
        """read() : octets de la page à agrandir. Passe avant le reste."""
        self._to_open.append(read)
        self._wake.set()

    def stop(self):
        self._cancelled.set()

    def _add(self, job):
        self._jobs.append(job)
        self._wake.set()

    def run(self):
        while not self._cancelled.is_set():
            # Effacé avant de lire la file : un travail ajouté juste après la
            # réveille au tour suivant
            self._wake.clear()
            while ((self._to_open or self._jobs or self._to_load or self._long or self._to_verify)
                   and not self._cancelled.is_set()):
                if self._to_open:
                    self._open(self._to_open.popleft())
                elif self._jobs:
                    self._jobs.popleft()()
                elif self._to_load:
                    self._load(self._to_load.popleft())
                elif self._long:
                    if next(self._long[0], _FINISHED) is _FINISHED:
                        self._long.popleft()
                else:
                    self._verify(self._to_verify.popleft())
            # Attente bornée : stop_running_qthreads ne pose que _cancelled
            self._wake.wait(0.2)
        # Un travail interrompu tient son fichier de tags ouvert
        while self._long:
            self._long.popleft().close()

    def _index_tags(self):
        """Fait connaître l'image de chaque tag pas encore montré, sans la
        décoder : une page proposée se compare à tous les tags."""
        while self._to_index and not self._cancelled.is_set():
            tag = self._to_index.popleft()
            try:
                image = saved_image_digest(tag) or image_digest_of(read_tag(tag))
            except Exception as e:
                # Tag abîmé : il ne reconnaît rien, et _load le montrera comme tel
                log_if_unexpected(e)
                continue
            self._unverified.setdefault(image, tag)
            self.indexed.emit(tag, image)

    def _load(self, tag):
        if tag in self._to_index:
            self._to_index.remove(tag)
        page = saved_page(tag, _THUMB_SIZE)
        if page is not None:
            self._to_verify.append(tag)
            self._unverified.setdefault(page.image, tag)
        else:
            try:
                page = examine_page(read_tag(tag), _THUMB_SIZE)
            except Exception as e:
                log_if_unexpected(e)
                self.stored.emit(tag, None, None)
                return
            self._save_thumb(tag, page)
        self.stored.emit(tag, page._replace(thumb=None), _pil_to_qimage(page.thumb))

    def _save_thumb(self, tag, page):
        try:
            save_thumb(tag, page)
        except Exception as e:
            # Vignette refaite à la prochaine ouverture : l'utilisateur n'y perd rien
            log_if_unexpected(e)

    def _verify(self, tag):
        """Relit un tag montré d'après sa vignette gardée, qui ne dit pas s'il
        est abîmé."""
        try:
            read_tag(tag)
        except Exception as e:
            log_if_unexpected(e)
            delete_thumb(tag)       # montré abîmé d'emblée à la prochaine ouverture
            self.damaged.emit(tag)

    def _examine(self, name, read, origin=None):
        self._index_tags()
        try:
            data = read()
            page = examine_page(data, _THUMB_SIZE)
        except Exception as e:
            log_if_unexpected(e)
            self.refused.emit(name, origin and origin.cancelled, 1)
            return
        # Déjà enregistrée : la fenêtre va montrer son tag, il lui faut sa
        # vignette ; et un tag abîmé doit être connu comme tel, pour que la page
        # le remplace
        tag = self._unverified.pop(page.image, None)
        if tag in self._to_load:
            self._to_load.remove(tag)
            self._load(tag)
        if tag in self._to_verify:
            self._to_verify.remove(tag)
            self._verify(tag)
        self.candidate.emit(
            _Candidate(digest_of(data), None if origin else data, pack_thumb(page), len(data),
                       origin),
            _pil_to_qimage(page.thumb))

    def _import_tags(self, source, cancelled):
        """Générateur : chaque page du fichier de tags est proposée ; le fichier
        lui-même est refusé s'il ne se lit pas ou n'a aucune image."""
        total, done = 1, 0      # la fenêtre compte une page avant de savoir (found)
        try:
            for total, name, read in read_tags_file(source.path):
                if cancelled.is_set():
                    return
                if not done:
                    self.found.emit(total, cancelled)
                self._examine(name, read, _Origin(source.path, done, cancelled))
                done += 1
                yield
        except Exception as e:
            log_if_unexpected(e)
        if done < total:
            self.refused.emit(source.name, cancelled, total - done)

    def _add_tags(self, candidates, cancelled):
        """Générateur : enregistre les pages une à une et s'arrête à la première
        erreur, les suivantes restant proposées."""
        error = None
        try:
            for number, (candidate, data) in enumerate(self._contents(candidates), 1):
                if cancelled.is_set():
                    break
                tag = add_tag(data, candidate.page.ext)
                page = unpack_thumb(candidate.page)
                self._save_thumb(tag, page)
                self.added.emit(candidate, tag, _pil_to_qimage(page.thumb),
                                number * 100 // len(candidates))
                yield
        except Exception as e:
            log_if_unexpected(e)
            error = e
        self.add_done.emit(error)

    @staticmethod
    def _contents(candidates):
        """(page, ses octets), chaque fichier de tags n'étant ouvert qu'une fois."""
        for path, pages in groupby(candidates, lambda c: c.origin and c.origin.path):
            pages = list(pages)
            yield from zip(pages, [c.data for c in pages] if path is None else
                           read_proposed_pages(path, [(c.origin.position, c.digest)
                                                      for c in pages]))

    def _export(self, path, cancelled):
        def on_tag(number, total):
            self.export_progress.emit(number * 100 // total)
            if self._to_open:       # ne pas attendre la fin d'un long export
                self._open(self._to_open.popleft())

        try:
            self.exported.emit(*export_tags(
                path, on_tag, lambda: cancelled.is_set() or self._cancelled.is_set()))
        except ExportCancelled:
            self.export_stopped.emit()
        except Exception as e:
            log_if_unexpected(e)
            self.not_exported.emit("" if isinstance(e, DamagedTagError) else exception_text(e))

    def _open(self, read):
        try:
            self.opened.emit(_pil_to_qimage(open_page_image(read())))
        except Exception as e:
            log_if_unexpected(e)
            self.not_opened.emit("" if isinstance(e, DamagedTagError) else exception_text(e))


def _thumb_icon(image):
    pixmap = QPixmap.fromImage(image)
    icon = QIcon(pixmap)
    # Sans elle, Qt teinte la vignette d'un tag sélectionné
    icon.addPixmap(pixmap, QIcon.Selected)
    return icon


class _TagList(QListWidget):
    """Vignettes en grille, avec ascenseur."""

    delete_pressed = Signal()

    def __init__(self):
        super().__init__()
        self.setViewMode(QListView.IconMode)
        self.setMovement(QListView.Static)
        self.setResizeMode(QListView.Adjust)
        self.setIconSize(QSize(*_THUMB_SIZE))
        self.setSpacing(8)
        self.setWordWrap(True)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self._items = {}

    def add(self, digest, image, first=False):
        item = self._items[digest] = QListWidgetItem()
        item.setData(_DIGEST_ROLE, digest)
        item.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
        if image is not None:
            item.setIcon(_thumb_icon(image))
        if first:
            self.insertItem(0, item)
        else:
            self.addItem(item)
        return item

    def remove(self, digest):
        self.takeItem(self.row(self._items.pop(digest)))

    def items_by_digest(self):
        """{empreinte: vignette}, tenu à jour : le reconstruire à chaque page
        d'un import de milliers de tags figerait la fenêtre."""
        return self._items

    def reveal(self, item):
        """Sélectionne la vignette, en plus de celles qui le sont déjà, la
        montre et donne le clavier à la liste."""
        self.setCurrentItem(item, QItemSelectionModel.Select)
        self.scrollToItem(item)
        self.setFocus()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Delete:
            self.delete_pressed.emit()
            return
        super().keyPressEvent(event)

    def apply_theme(self, theme):
        self.setStyleSheet(
            f"QListWidget {{ background: {theme['entry_bg']}; color: {theme['text']}; "
            f"border: 1px solid {theme['separator']}; "
            f"selection-background-color: #3a7bd5; selection-color: #ffffff; }}")


def _label(wrap=False):
    label = QLabel()
    label.setTextFormat(Qt.PlainText)
    label.setAlignment(Qt.AlignCenter)
    label.setWordWrap(wrap)
    return label


def _button_style(theme):
    return (f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 5px 14px; }} "
            f"QPushButton:hover {{ background: {theme['separator']}; }} "
            f"QPushButton:disabled {{ color: {theme['disabled']}; }}")


def _tags_filter():
    return file_filter("dialogs.file_filters.ext_files", "*" + TAGS_EXT, ext="MVTAGS")


def _page_text(page, size):
    return _("dialogs.page_tags.page_info", width=page.width, height=page.height,
             size=format_file_size(size))


class _TagPane(_ImagePane):
    """Image de la visionneuse, avec les gestes de la visionneuse principale."""

    page_turned = Signal(int)       # -1 : page précédente, 1 : page suivante
    double_clicked = Signal()

    def zoom_by(self, steps):
        """Agrandit (steps > 0) ou réduit autour du centre."""
        if self._pixmap is not None:
            self._zoom_to(self._view.zoom * _ZOOM_STEP ** steps, QPointF(self.rect().center()))

    def show_real_size(self):
        if self._pixmap is not None:
            self._zoom_to(1 / self.devicePixelRatioF() / self._fit_scale(),
                          QPointF(self.rect().center()))

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier:
            super().wheelEvent(event)
            return
        delta = event.angleDelta().y()
        if delta:
            self.page_turned.emit(-1 if delta > 0 else 1)
        event.accept()

    def mousePressEvent(self, event):
        # Déplacement au bouton droit, comme dans la visionneuse principale, ou
        # au bouton gauche, qu'aucun outil n'utilise ici
        if self._pixmap is not None and event.button() in (Qt.LeftButton, Qt.RightButton):
            self._drag = event.position()
            self.setCursor(Qt.ClosedHandCursor)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.double_clicked.emit()


class _TagViewer(AppWindowMixin, QDialog):
    """Un tag en grand, sans aucun outil. Mêmes gestes et raccourcis de lecture
    que la visionneuse principale : molette et flèches pour changer de page."""

    page_turned = Signal(int)

    def __init__(self, parent):
        super().__init__(parent)
        self._setup_window()
        self.setWindowFlags(Qt.Window)      # agrandissable
        self.set_window_title("dialogs.page_tags.viewer_title")
        self.resize(720, 860)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._view = _LinkedView()
        self._pane = _TagPane(self._view)
        self._pane.page_turned.connect(self.page_turned)
        self._pane.double_clicked.connect(self._toggle_fullscreen)
        layout.addWidget(self._pane, 1)
        for keys, action in ((Qt.Key_Left, lambda: self.page_turned.emit(-1)),
                             (Qt.Key_Right, lambda: self.page_turned.emit(1)),
                             (Qt.Key_F11, self._toggle_fullscreen),
                             ("Ctrl++", lambda: self._pane.zoom_by(1)),
                             ("Ctrl+-", lambda: self._pane.zoom_by(-1)),
                             ("Ctrl+0", self._view.reset),
                             ("Ctrl+1", self._pane.show_real_size)):
            QShortcut(QKeySequence(keys), self).activated.connect(action)
        self._connect_language()

    def show_image(self, image):
        self._view.reset()
        self._pane.set_image(image)

    def _toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def keyPressEvent(self, event):
        # Échap quitte d'abord le plein écran, puis ferme la fenêtre
        if event.key() == Qt.Key_Escape and self.isFullScreen():
            self._toggle_fullscreen()
            return
        super().keyPressEvent(event)

    def _apply_theme(self):
        self.setStyleSheet(f"QDialog {{ background: {get_current_theme()['bg']}; }}")


class _TagViewerOwner:
    """Fenêtre dont un double-clic agrandit une vignette dans un _TagViewer. Elle
    range dans _viewed la page demandée à son worker, et fournit _turn_page."""

    _viewer = None
    _viewed = None

    def _raise_viewer(self):
        if self._viewer is not None:
            self._viewer.raise_()
            self._viewer.activateWindow()

    def _on_viewer_closed(self):
        self._viewer = self._viewed = None

    def _on_opened(self, image):
        # Cette fenêtre, ou la visionneuse, fermée pendant la lecture
        if self._viewed is None or not self.isVisible():
            return
        if self._viewer is None:
            self._viewer = _TagViewer(self)
            self._viewer.page_turned.connect(self._turn_page)
            self._viewer.finished.connect(lambda _result: self._on_viewer_closed())
            self._viewer.show_image(image)
            self._viewer.show_nonmodal()
        else:
            self._viewer.show_image(image)

    def _on_not_opened(self, reason):
        if not self.isVisible():
            return
        ErrorDialog(self, "dialogs.page_tags.window_title",
                    lambda: _("dialogs.page_tags.open_failed", error=reason) if reason
                    else _("dialogs.page_tags.damaged_message")).show_nonmodal()


class _TaskText:
    """Texte rouge d'avancement d'un long travail, et son lien Annuler, au
    centre de la fenêtre des tags : le travail ne concerne aucun panneau.
    `cancelled` est l'Event de ce travail, None quand aucun n'est en cours."""

    def __init__(self, window, key, on_cancel=lambda: None):
        self._window, self._key, self._on_cancel = window, key, on_cancel
        self._text, self._link = [None], [None]
        self._percent = None        # affiché
        self._shown_after = 0
        self.cancelled = None

    def start(self):
        self.cancelled = threading.Event()
        self._shown_after = time.monotonic() + _TEXT_DELAY
        return self.cancelled

    def show(self, percent):
        if (self.cancelled is not None and percent != self._percent
                and time.monotonic() >= self._shown_after):
            self._percent = percent
            self.redraw()

    def redraw(self):
        """Aussi après un changement de langue ou de police."""
        if self._percent is None:
            return
        from modules.qt.web_import_qt import _show_cancel_item
        show_canvas_text(self._window, _(self._key, percent=self._percent), self._text)
        _show_cancel_item(self._window, f"[ {_('buttons.cancel')} ]", self._link, self.cancel,
                          anchor_lbl=self._text[0])

    def end(self):
        self.cancelled = self._percent = None
        hide_canvas_text(self._window, self._text)
        hide_canvas_text(self._window, self._link)

    def cancel(self):
        if self.cancelled is not None:
            self.cancelled.set()
            self.end()
            self._on_cancel()


class _PageTagsWindow(_TagViewerOwner, AppWindowMixin, QDialog):

    def __init__(self, parent):
        super().__init__(parent)
        self._setup_window()
        self.setWindowFlags(Qt.Window)      # agrandissable
        self.set_window_title("dialogs.page_tags.window_title")
        self.setAcceptDrops(True)
        self.resize(820, 760)

        self._tags = {}             # empreinte -> Tag, tags abîmés compris
        self._pages = {}            # empreinte -> ExaminedPage | None (abîmé), une fois lu
        self._images = {}           # empreinte -> celle de l'image seule, tags abîmés exclus
        self._candidates = {}       # empreinte -> _Candidate
        self._examining = 0         # pages choisies pas encore examinées
        self._known_count = 0       # pages proposées déjà enregistrées
        self._refused = []          # noms des fichiers refusés
        self._exporting = None      # chemin de l'export en cours
        self._confirm = None        # confirmation de suppression ouverte
        self._add_failed = False    # échec d'enregistrement dans la série en cours
        # Import en cours : tous les fichiers de tags donnés avant sa fin
        self._import_total = self._import_left = 0      # pages, et celles pas encore examinées
        self._imported = []         # empreintes des pages qu'il a proposées
        self._before_import = (0, 0)    # _known_count et nombre de refus à son début
        # Ajout en cours : toutes les pages proposées à son début, sinon None
        self._adding = None
        self._last_added = None     # empreinte
        self._import_text = _TaskText(self, "labels.import_progress", self._undo_import)
        self._add_text = _TaskText(self, "labels.import_progress")
        self._export_text = _TaskText(self, "labels.saving_cbz")
        # _viewed : (liste, empreinte, rang) de la page agrandie

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        self._intro = _label(True)
        layout.addWidget(self._intro)

        self._pending_box = QFrame()
        self._pending_box.setObjectName("pendingBox")
        pending = QVBoxLayout(self._pending_box)
        self._pending_title = _label()
        pending.addWidget(self._pending_title)
        self._pending_list = _TagList()
        self._pending_list.setItemDelegate(_CheckedTagDelegate(self._pending_list))
        self._pending_list.itemDoubleClicked.connect(
            lambda item: self._open_page(self._pending_list, item))
        self._pending_list.itemChanged.connect(lambda _item: self._update_buttons())
        pending.addWidget(self._pending_list, 1)
        self._uniform_lbl = _label(True)
        pending.addWidget(self._uniform_lbl)
        row = QHBoxLayout()
        self._add_btn = self._button(self._add_checked)
        self._cancel_btn = self._button(self._forget_candidates)
        row.addStretch()
        row.addWidget(self._add_btn)
        row.addWidget(self._cancel_btn)
        row.addStretch()
        pending.addLayout(row)
        self._pending_box.hide()
        layout.addWidget(self._pending_box, 1)

        self._status = _label(True)
        layout.addWidget(self._status)
        self._stored_title = _label()
        layout.addWidget(self._stored_title)
        self._stored_list = _TagList()
        self._stored_list.itemDoubleClicked.connect(
            lambda item: self._open_page(self._stored_list, item))
        self._stored_list.itemSelectionChanged.connect(self._update_buttons)
        self._stored_list.delete_pressed.connect(self._delete_selected)
        layout.addWidget(self._stored_list, 1)

        self._choose_btn = self._button(self._choose_images)
        self._import_btn = self._button(self._choose_tags_files)
        self._export_btn = self._button(self._choose_export)
        self._delete_btn = self._button(self._delete_selected)
        self._delete_all_btn = self._button(lambda: self._ask_delete(list(self._tags)))
        self._close_btn = self._button(self.close)
        # Deux rangées : dans les langues aux libellés longs, une seule
        # déborderait de la fenêtre
        for buttons in ((self._choose_btn, self._import_btn, self._export_btn),
                        (self._delete_btn, self._delete_all_btn, self._close_btn)):
            row = QHBoxLayout()
            row.addStretch()
            for button in buttons:
                row.addWidget(button)
            row.addStretch()
            layout.addLayout(row)

        worker = self._worker = _TagWorker()
        worker.indexed.connect(self._on_indexed)
        worker.stored.connect(self._on_stored)
        worker.damaged.connect(self._on_damaged)
        worker.candidate.connect(self._on_candidate)
        worker.refused.connect(self._on_refused)
        worker.found.connect(self._on_found)
        worker.added.connect(self._on_added)
        worker.add_done.connect(self._on_add_done)
        worker.export_progress.connect(self._export_text.show)
        worker.exported.connect(self._on_exported)
        worker.not_exported.connect(self._on_not_exported)
        worker.export_stopped.connect(self._on_export_stopped)
        worker.opened.connect(self._on_opened)
        worker.not_opened.connect(self._on_not_opened)
        # Fenêtre détruite sans closeEvent (panneau fermé) : le thread s'arrête
        self.destroyed.connect(lambda *_args: _release(worker))

        tags = list_tags()
        self._tags.update((tag.digest, tag) for tag in tags)
        worker.load(tags)
        self._connect_language()
        worker.start()

    @staticmethod
    def _button(on_click):
        button = QPushButton()
        button.setAutoDefault(False)
        button.clicked.connect(lambda _checked=False: on_click())
        return button

    # ── pages proposées ───────────────────────────────────────────────────────

    def offer(self, sources):
        """Enregistre ces pages (TagSource), ou les propose dans « À ajouter »
        (_on_candidate)."""
        if not self._examining and not self._import_left:
            self._add_failed = False
            self._stored_list.clearSelection()
            if not self._candidates:
                self._known_count = 0
                self._refused = []
        tags_files = [source for source in sources
                      if source.path is not None and source.path.lower().endswith(TAGS_EXT)]
        if tags_files:
            self._import(tags_files)
        for source in sources:
            if source not in tags_files:
                self._examining += 1
                self._worker.examine(source)
        self._refresh_summary()

    def _import(self, tags_files):
        if not self._import_left:
            self._import_text.start()
            self._import_total = 0
            self._imported = []
            self._before_import = (self._known_count, len(self._refused))
        # Chaque fichier compte pour une page jusqu'à son ouverture (_on_found)
        self._import_total += len(tags_files)
        self._import_left += len(tags_files)
        for source in tags_files:
            self._worker.import_tags(source, self._import_text.cancelled)

    def _undo_import(self):
        """Import annulé : aucune de ses pages ne reste proposée."""
        self._import_left = 0
        self._drop_candidates(self._imported)
        self._known_count, refused = self._before_import
        del self._refused[refused:]
        self._refresh_summary()

    def _on_found(self, count, cancelled):
        if not cancelled.is_set():
            self._import_total += count - 1
            self._import_left += count - 1
            self._refresh_summary()

    def _count_examined(self, cancelled, count=1):
        """Compte des pages examinées, ou qui ne viendront pas. cancelled : Event
        de leur import, None pour une page choisie. Faux si cet import est
        annulé : page à ignorer."""
        if cancelled is None:
            self._examining -= count
            return True
        if cancelled.is_set():
            return False
        self._import_left -= count
        if self._import_left:
            self._import_text.show(
                (self._import_total - self._import_left) * 100 // self._import_total)
        else:
            self._import_text.end()
        return True

    def _on_candidate(self, candidate, image):
        imported = candidate.origin is not None
        if not self._count_examined(candidate.origin.cancelled if imported else None):
            return
        # Tag de même image, aux informations annexes près : il reconnaît déjà
        # cette page. Un tag abîmé, absent de _images, ne reconnaît plus rien :
        # la page le remplace
        known = next((digest for digest, image_digest in self._images.items()
                      if image_digest == candidate.page.image), None)
        if known is not None:
            self._known_count += 1
            item = self._stored_list.items_by_digest().get(known)
            if item is not None and not imported:
                self._stored_list.reveal(item)
        elif not imported and not candidate.page.uniform and not self._add_failed:
            try:
                self._stored_list.reveal(self._store(candidate, _thumb_icon(image)))
            except OSError as e:
                self._add_failed = True     # les pages suivantes sont seulement proposées
                self._propose(candidate, image)
                self._show_add_error(e)
            else:
                tags_signal.changed.emit()
        else:
            self._propose(candidate, image)
        # Pas à chaque page d'un import qui peut en compter des milliers
        if not imported or self._import_left % 20 == 0:
            self._refresh_summary()

    def _propose(self, candidate, image):
        """Montre la page dans « À ajouter », une seule fois pour toutes les
        versions d'une même image."""
        digest = candidate.digest
        if all(other.page.image != candidate.page.image for other in self._candidates.values()):
            self._candidates[digest] = candidate
            if candidate.origin is not None:
                self._imported.append(digest)
            item =self._pending_list.add(digest, image)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            # Page unie : à cocher en connaissance de cause
            item.setCheckState(Qt.Unchecked if candidate.page.uniform else Qt.Checked)
            self._show_candidate_text(item)

    def _store(self, candidate, icon):
        """Enregistre une page choisie par l'utilisateur et rend sa vignette, en
        tête des tags. OSError si elle ne peut pas être écrite (disque plein,
        dossier protégé)."""
        tag = add_tag(candidate.data, candidate.page.ext)
        self._worker.keep_thumb(tag, candidate.page)
        return self._show_new_tag(candidate, tag, icon)

    def _show_new_tag(self, candidate, tag, icon):
        digest = candidate.digest
        if digest in self._stored_list.items_by_digest():       # tag abîmé remplacé
            self._stored_list.remove(digest)
        self._drop_candidates([d for d, c in self._candidates.items()
                               if c.page.image == candidate.page.image])
        self._tags[digest] = tag
        self._pages[digest] = candidate.page._replace(thumb=None)
        self._images[digest] = candidate.page.image
        item = self._stored_list.add(digest, None, first=True)
        item.setIcon(icon)
        self._show_stored_text(item)
        return item

    def _show_add_error(self, error):
        ErrorDialog(self, "dialogs.page_tags.window_title",
                    lambda: _("dialogs.page_tags.add_failed", error=exception_text(error)),
                    # Fichier de tags déplacé, clé USB retirée : rien de grave
                    play_sound=not isinstance(error, TagsFileChangedError)).show_nonmodal()

    def _on_refused(self, name, cancelled, count):
        if self._count_examined(cancelled, count):
            self._refused.append(name)
            self._refresh_summary()

    def _checked(self):
        return [digest for digest, item in self._pending_list.items_by_digest().items()
                if item.checkState() == Qt.Checked]

    def _add_checked(self):
        """Enregistre les pages cochées. Le worker les relit dans leur fichier et
        les copie : des milliers de pages figeraient la fenêtre."""
        self._adding = list(self._candidates)
        self._last_added = None
        self._stored_list.clearSelection()
        self._worker.add_tags([self._candidates[digest] for digest in self._checked()],
                              self._add_text.start())
        self._update_buttons()

    def _on_added(self, candidate, tag, image, percent):
        # Même après Annuler : ce tag est déjà enregistré
        self._show_new_tag(candidate, tag, _thumb_icon(image)).setSelected(True)
        self._last_added = candidate.digest
        self._add_text.show(percent)
        if len(self._candidates) % 20 == 0:
            self._refresh_summary()

    def _on_add_done(self, error):
        """Pages non cochées oubliées. Après une erreur ou Annuler, tout ce qui
        n'est pas ajouté reste au contraire proposé."""
        offered, self._adding = self._adding, None
        cancelled = self._add_text.cancelled is None
        self._add_text.end()
        tags_signal.changed.emit()
        last = self._stored_list.items_by_digest().get(self._last_added)
        if last is not None:
            self._stored_list.reveal(last)
        if error is None and not cancelled:
            self._forget_candidates(offered)
        else:
            self._refresh_summary()
        if error is not None:
            self._show_add_error(error)

    def _forget_candidates(self, digests=None):
        """Retire ces pages de « À ajouter » ; par défaut toutes, import en
        cours compris (bouton Annuler)."""
        if digests is None:
            self._import_text.cancel()
            digests = list(self._candidates)
        self._drop_candidates(digests)
        if not self._import_left:
            self._known_count = 0
            self._refused = []
        self._refresh_summary()

    def _drop_candidates(self, digests):
        for digest in digests:
            if self._candidates.pop(digest, None) is not None:
                self._pending_list.remove(digest)

    def _choose_files(self, title_key, filters):
        config = get_config_manager()

        def on_chosen(paths):
            if paths:
                config.set("last_open_dir", os.path.dirname(os.path.abspath(paths[0])))
                self._offer_files(paths)

        ask_open_files(self, title_key, config.get("last_open_dir", ""), filters, on_chosen)

    def _choose_images(self):
        from modules.qt.archive_names import IMAGE_EXTS
        self._choose_files(
            "dialogs.page_tags.choose_button",
            [file_filter_text("dialogs.replace_corrupted_image.filter_images",
                              *(f"*{ext}" for ext in IMAGE_EXTS)),
             file_filter_text("dialogs.replace_corrupted_image.filter_all", "*")])

    def _choose_tags_files(self):
        self._choose_files("dialogs.page_tags.import_button", [_tags_filter()])

    def _offer_files(self, paths):
        self.offer([TagSource(os.path.basename(path), path=path) for path in paths])

    @staticmethod
    def _dropped_files(mime):
        return [path for path in (url.toLocalFile() for url in mime.urls())
                if path and os.path.isfile(path)]

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            # Copie, jamais un déplacement : la source garde ses fichiers, et la
            # mosaïque ses pages
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        paths = self._dropped_files(event.mimeData())
        event.setDropAction(Qt.CopyAction)
        event.accept()
        if paths:
            self._offer_files(paths)

    # ── export ────────────────────────────────────────────────────────────────

    def _choose_export(self):
        config = get_config_manager()

        def on_chosen(path):
            # Fenêtre fermée pendant le choix : son worker est arrêté
            if path and self._exporting is None and self.isVisible():
                config.set("last_open_dir", os.path.dirname(os.path.abspath(path)))
                self._exporting = path
                self._update_buttons()
                self._worker.export(path, self._export_text.start())

        ask_save_file(self, "dialogs.page_tags.export_button",
                      os.path.join(config.get("last_open_dir", ""), "tags" + TAGS_EXT),
                      [_tags_filter()], on_chosen)

    def _on_export_stopped(self):
        self._exporting = None
        self._export_text.end()
        self._update_buttons()

    def _on_exported(self, written, damaged):
        path = self._exporting
        self._on_export_stopped()

        def message():
            text = _("dialogs.page_tags.exported", count=written, path=path)
            if damaged:
                text += "\n\n" + _("dialogs.page_tags.damaged_tags", count=damaged)
            shown = html.escape(path)
            link = f'<a href="file" style="color:{get_current_theme()["link"]};">{shown}</a>'
            return html.escape(text).replace(shown, link).replace("\n", "<br>")

        dialog = InfoDialog(self, "dialogs.page_tags.export_button", message, rich_text=True)
        label = dialog._lbl
        label.linkActivated.connect(lambda _href: _open_file_location(path))
        # Menu d'un chemin (ouvrir l'emplacement, copier le chemin), à la place
        # de celui d'InfoDialog, qui copierait la cible interne du lien
        label.customContextMenuRequested.disconnect()
        setup_path_label_context_menu(label, lambda: path, lambda: _open_file_location(path))
        dialog.show_nonmodal()

    def _on_not_exported(self, reason):
        self._on_export_stopped()
        ErrorDialog(self, "dialogs.page_tags.export_button",
                    lambda: _("dialogs.page_tags.export_failed", error=reason) if reason
                    else _("dialogs.page_tags.damaged_message")).show_nonmodal()

    # ── tags enregistrés ──────────────────────────────────────────────────────

    def _on_indexed(self, tag, image_digest):
        # Sinon supprimé, ou remplacé, pendant sa lecture
        if self._tags.get(tag.digest) is tag:
            self._images[tag.digest] = image_digest

    def _on_stored(self, tag, page, image):
        # Supprimé, ou remplacé, pendant sa lecture
        if self._tags.get(tag.digest) is not tag:
            return
        self._pages[tag.digest] = page
        if page is None:
            self._images.pop(tag.digest, None)
        else:
            self._images[tag.digest] = page.image
        self._show_stored_text(self._stored_list.add(tag.digest, image))

    def _on_damaged(self, tag):
        if self._tags.get(tag.digest) is not tag:
            return
        self._pages[tag.digest] = None
        self._images.pop(tag.digest, None)
        item = self._stored_list.items_by_digest()[tag.digest]
        item.setIcon(QIcon())
        self._show_stored_text(item)

    def _delete_selected(self):
        self._ask_delete([item.data(_DIGEST_ROLE) for item in self._stored_list.selectedItems()])

    def _ask_delete(self, digests):
        if not digests or self._confirm is not None:
            return
        count = len(digests)
        self._confirm = ConfirmYNDialog(
            self, "dialogs.page_tags.window_title",
            lambda: _("dialogs.page_tags.delete_message", count=count))
        self._update_buttons()

        def on_answer(yes):
            self._confirm = None
            if yes:
                self._delete(digests)
            self._update_buttons()

        self._confirm.ask_async(on_answer)

    def _delete(self, digests):
        items = self._stored_list.items_by_digest()
        error = None
        for digest in digests:
            try:
                delete_tag(self._tags[digest])
            except OSError as e:
                error = e
                continue
            del self._tags[digest]
            self._pages.pop(digest, None)
            self._images.pop(digest, None)
            if digest in items:
                self._stored_list.remove(digest)
        tags_signal.changed.emit()
        self._refresh()
        if error is not None:
            ErrorDialog(self, "dialogs.page_tags.window_title",
                        lambda e=error: _("dialogs.page_tags.delete_failed",
                                          error=exception_text(e))).show_nonmodal()

    # ── agrandissement ────────────────────────────────────────────────────────

    def _open_page(self, tag_list, item):
        """Page de l'une des deux listes, à montrer dans la visionneuse."""
        digest = item.data(_DIGEST_ROLE)
        self._viewed = (tag_list, digest, tag_list.row(item))
        self._raise_viewer()
        self._read_page(tag_list, digest)

    def _read_page(self, tag_list, digest):
        if tag_list is self._stored_list:
            tag = self._tags[digest]
            self._worker.open_page(lambda: read_tag(tag))
        else:
            candidate = self._candidates[digest]
            origin = candidate.origin
            self._worker.open_page(lambda: candidate.data if origin is None else next(
                read_proposed_pages(origin.path, [(origin.position, digest)])))

    def _turn_page(self, step):
        """Page précédente (-1) ou suivante (1) de la même liste, sans boucler ;
        un tag abîmé, impossible à montrer, est sauté."""
        tag_list, digest, row = self._viewed
        items = tag_list.items_by_digest()
        rows = {tag_list.row(item): other for other, item in items.items()
                if tag_list is self._pending_list or self._pages[other] is not None}
        if digest in items:
            row = tag_list.row(items[digest])
        elif step > 0:
            row -= 1        # page retirée entre-temps : la suivante a pris sa place
        beyond = [other for other in rows if (other - row) * step > 0]
        if not beyond:
            return
        row = min(beyond, key=lambda other: abs(other - row))
        self._viewed = (tag_list, rows[row], row)
        tag_list.setCurrentItem(items[rows[row]])
        self._read_page(tag_list, rows[row])

    # ── affichage ─────────────────────────────────────────────────────────────

    def _show_candidate_text(self, item):
        candidate = self._candidates[item.data(_DIGEST_ROLE)]
        text = _page_text(candidate.page, candidate.size)
        if candidate.page.uniform:
            text += "\n⚠ " + _("dialogs.page_tags.uniform_mark")
        item.setText(text)

    def _show_stored_text(self, item):
        digest = item.data(_DIGEST_ROLE)
        page = self._pages[digest]
        item.setText(_("dialogs.page_tags.damaged_mark") if page is None
                     else _page_text(page, self._tags[digest].size))
        item.setFont(_get_current_font(9))

    def _refresh(self):
        """Tous les textes qui dépendent des tags et des pages proposées."""
        # Place du texte le plus long qu'une page proposée peut avoir
        widest = _("dialogs.page_tags.page_info", width=99999, height=99999,
                   size=format_file_size(1023 * 1024))
        self._pending_list.itemDelegate().fit(
            widest.split("\n") + ["⚠ " + _("dialogs.page_tags.uniform_mark")])
        for item in self._pending_list.items_by_digest().values():
            self._show_candidate_text(item)
        for item in self._stored_list.items_by_digest().values():
            self._show_stored_text(item)
        self._refresh_summary()

    def _refresh_summary(self):
        """Comptes, avertissement et boutons, sans les textes des vignettes."""
        font, bold = _get_current_font(10), _get_current_font(10, bold=True)
        self._pending_box.setVisible(bool(self._candidates))
        self._pending_title.setText(_("dialogs.page_tags.pending_title",
                                      count=len(self._candidates)))
        self._pending_title.setFont(bold)
        uniform = any(c.page.uniform for c in self._candidates.values())
        self._uniform_lbl.setVisible(uniform)
        self._uniform_lbl.setText(_("dialogs.page_tags.uniform_warning"))
        warning_font = _get_current_font(10, bold=True)
        warning_font.setItalic(True)
        self._uniform_lbl.setFont(warning_font)

        status = self._status_text()
        self._status.setVisible(bool(status))
        self._status.setText(status)
        # Page déjà enregistrée ou fichier refusé : encadré, la liste seule ne
        # dit pas pourquoi rien n'y a été ajouté. Pas la simple lecture en
        # cours, dont le cadre clignoterait à chaque ajout
        notice = bool(self._known_count or self._refused)
        self._status.setFont(_get_current_font(12, bold=True) if notice else font)
        self._status.setStyleSheet(
            f"QLabel {{ border: 2px solid {get_current_theme()['link']}; padding: 8px; }}"
            if notice else "")

        self._stored_title.setText(
            _("dialogs.page_tags.stored_title", count=len(self._tags),
              size=format_file_size(sum(tag.size for tag in self._tags.values())))
            if self._tags else _("dialogs.page_tags.no_tags"))
        self._stored_title.setFont(bold)
        self._update_buttons()

    def _status_text(self):
        lines = []
        examining = self._examining + self._import_left
        if examining:
            lines.append(_("dialogs.page_tags.examining", count=examining))
        if self._known_count:
            lines.append(_("dialogs.page_tags.already_stored", count=self._known_count))
        if self._refused:
            names = ", ".join(self._refused[:_MAX_NAMES])
            if len(self._refused) > _MAX_NAMES:
                names += "..."
            lines.append(_("dialogs.page_tags.refused", count=len(self._refused), names=names))
        return "\n".join(lines)

    def _update_buttons(self):
        busy = self._examining or self._import_left or self._adding is not None
        self._add_btn.setEnabled(not busy and bool(self._checked()))
        self._cancel_btn.setEnabled(self._adding is None)
        self._export_btn.setEnabled(bool(self._tags) and self._exporting is None)
        can_delete = self._confirm is None
        self._delete_btn.setEnabled(can_delete and bool(self._stored_list.selectedItems()))
        self._delete_all_btn.setEnabled(can_delete and bool(self._tags))

    def _apply_theme(self):
        theme = get_current_theme()
        self.setStyleSheet(
            f"QDialog {{ background: {theme['bg']}; color: {theme['text']}; }} "
            f"QLabel {{ color: {theme['text']}; }} "
            f"QFrame#pendingBox {{ border: 2px solid {theme['link']}; }}")
        for tag_list in (self._pending_list, self._stored_list):
            tag_list.apply_theme(theme)
        for button in self._buttons():
            button.setStyleSheet(_button_style(theme))

    def _buttons(self):
        return (self._add_btn, self._cancel_btn, self._choose_btn, self._import_btn,
                self._export_btn, self._delete_btn, self._delete_all_btn, self._close_btn)

    def _retranslate(self):
        font = _get_current_font(10)
        self._intro.setText(_("dialogs.page_tags.intro"))
        self._intro.setFont(font)
        for button, key in zip(self._buttons(), (
                "dialogs.page_tags.add_button", "buttons.cancel", "dialogs.page_tags.choose_button",
                "dialogs.page_tags.import_button", "dialogs.page_tags.export_button",
                "dialogs.page_tags.delete_selection", "dialogs.page_tags.delete_all",
                "buttons.close")):
            button.setText(_(key))
            button.setFont(font)
        for text in (self._import_text, self._add_text, self._export_text):
            text.redraw()
        self._refresh()

    # ── fermeture ─────────────────────────────────────────────────────────────

    def _stop(self):
        _release(self._worker)
        if self._adding is not None:    # des tags ont pu être ajoutés
            self._adding = None
            tags_signal.changed.emit()

    def closeEvent(self, event):
        self._stop()
        super().closeEvent(event)

    def reject(self):
        # Appelé par QDialog.closeEvent, ou directement
        self._stop()
        super().reject()


class _CheckedTagDelegate(QStyledItemDelegate):
    """Vignette encadrée d'une _TagList, avec dessous sa case et la première
    ligne de son texte côte à côte, puis les autres lignes : Qt met la case à
    gauche de l'image, sans lien visible avec elle. Toute vignette a sa case ;
    son état doit être posé (setCheckState), Qt la tenant sinon pour décochée."""

    MARGIN = 8
    CHECK = 18      # case, bordure de 2 px comprise
    GAP = 6         # entre la case et le texte

    def __init__(self, tag_list):
        super().__init__(tag_list)
        self._checkmark = QPixmap(resource_path("icons/checkmark_white.png"))

    def fit(self, lines=("",)):
        """Donne à la liste sa police, et des cellules où tiennent les lignes de
        texte `lines` ; une première ligne plus longue est raccourcie. Rend la
        taille d'une cellule."""
        tags = self.parent()
        tags.setFont(_get_current_font(9))
        metrics = tags.fontMetrics()
        widest = max(metrics.horizontalAdvance(line) for line in lines)
        cell = QSize(max(_THUMB_SIZE[0] + 40,
                         widest + self.CHECK + self.GAP + 2 * self.MARGIN),
                     _THUMB_SIZE[1] + max(self.CHECK, metrics.height())
                     + (len(lines) - 1) * metrics.lineSpacing() + 3 * self.MARGIN)
        tags.setGridSize(cell)
        return cell

    def sizeHint(self, _option, _index):
        return self.parent().gridSize()

    def _item(self, index):
        return self.parent().item(index.row())

    def _name_row(self, option):
        """Bande de la case et de la première ligne, sous l'image."""
        margin = self.MARGIN
        top = option.rect.top() + _THUMB_SIZE[1] + 2 * margin
        return QRect(option.rect.left() + margin, top, option.rect.width() - 2 * margin,
                     max(self.CHECK, option.fontMetrics.height()))

    def paint(self, painter, option, index):
        item = self._item(index)
        theme = get_current_theme()
        row = self._name_row(option)
        painter.save()
        marked = option.state & (QStyle.State_HasFocus | QStyle.State_Selected)
        painter.setPen(QColor("#3a7bd5" if marked else theme["separator"]))
        painter.drawRect(option.rect.adjusted(3, 3, -4, -4))
        item.icon().paint(painter, QRect(option.rect.left(), option.rect.top() + self.MARGIN,
                                         option.rect.width(), _THUMB_SIZE[1]))
        # La case et la première ligne, centrées ensemble
        first, *others = item.text().split("\n")
        taken = self.CHECK + self.GAP
        name = option.fontMetrics.elidedText(first, Qt.ElideMiddle, row.width() - taken)
        width = min(row.width(), taken + option.fontMetrics.horizontalAdvance(name))
        left = row.left() + (row.width() - width) // 2
        box = QRect(left, row.top() + (row.height() - self.CHECK) // 2, self.CHECK, self.CHECK)
        inside = box.adjusted(2, 2, -2, -2)
        checked = item.checkState() == Qt.Checked
        painter.fillRect(box, QColor(theme["text"]))
        painter.fillRect(inside, QColor("#3a7bd5" if checked else theme["entry_bg"]))
        if checked:
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            painter.drawPixmap(inside, self._checkmark)
        painter.setFont(option.font)
        painter.setPen(QColor(theme["text"]))
        painter.drawText(QRect(left + taken, row.top(), row.right() + 1 - left - taken,
                               row.height()),
                         Qt.AlignLeft | Qt.AlignVCenter | Qt.TextSingleLine, name)
        for number, line in enumerate(others):
            painter.drawText(row.translated(0, row.height()
                                            + number * option.fontMetrics.lineSpacing()),
                             Qt.AlignHCenter | Qt.AlignTop | Qt.TextSingleLine, line)
        painter.restore()

    def editorEvent(self, event, _model, option, index):
        """Un clic sur la case ou la première ligne, ou la barre d'espace, coche
        ou décoche."""
        item = self._item(index)
        if event.type() == QEvent.MouseButtonRelease:
            hit = (event.button() == Qt.LeftButton
                   and self._name_row(option).contains(event.position().toPoint()))
        else:
            hit = event.type() == QEvent.KeyPress and event.key() == Qt.Key_Space
        if hit:
            item.setCheckState(Qt.Unchecked if item.checkState() == Qt.Checked else Qt.Checked)
        return hit


class _FoundTagsDialog(_TagViewerOwner, ConfirmYNDialog):
    """Question « supprimer ces pages ? », sous la vignette et le nom de chaque
    tag trouvé dans la BD ouverte. Chacun a une case, cochée d'avance.
    Répond l'ensemble des entry_key des pages à supprimer."""

    _COLUMNS = 4
    _list = None        # la classe parente applique thème et textes avant sa création
    _worker = None      # créé au premier agrandissement

    def __init__(self, parent, entries):
        key = ("dialogs.page_tags.found_message_checked" if len(entries) > 1
               else "dialogs.page_tags.found_message")
        super().__init__(parent, "menu.find_page_tags",
                         lambda k=key, c=len(entries): _(k, count=c))
        # Relevées à l'ouverture : le document peut changer avant la réponse
        self._keys = [entry_key(entry) for entry in entries]
        self._data = [entry["bytes"] for entry in entries]
        self._list = _TagList()
        self._list.setSpacing(0)
        self._list.setSelectionMode(QAbstractItemView.NoSelection)
        self._list.setItemDelegate(_CheckedTagDelegate(self._list))
        self._list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for entry in entries:
            item = self._list.add(None, None)
            # Vignette de la mosaïque, déjà prête ; l'icône la met à sa taille
            item.setIcon(QIcon(_get_pixmap_for_size(entry, *THUMB_SIZES[2])))
            item.setText(os.path.basename(entry["orig_name"]))
            item.setCheckState(Qt.Checked)
        self._list.itemChanged.connect(
            lambda _item: self._btn_yes.setEnabled(bool(self._chosen_keys())))
        self._list.itemDoubleClicked.connect(
            lambda item: self._open_page(self._list.row(item)))
        self.layout().insertWidget(0, self._list, 0, Qt.AlignHCenter)
        self._apply_theme()
        self._retranslate()

    def _chosen_keys(self):
        return {key for row, key in enumerate(self._keys)
                if self._list.item(row).checkState() == Qt.Checked}

    def ask_async(self, on_result):
        super().ask_async(lambda yes: on_result(self._chosen_keys() if yes else set()))

    def _open_page(self, row):
        if self._worker is None:
            worker = self._worker = _TagWorker()
            worker.opened.connect(self._on_opened)
            worker.not_opened.connect(self._on_not_opened)
            # Fenêtre toujours détruite après la réponse, la croix ou Échap
            self.destroyed.connect(lambda *_args: _release(worker))
            worker.start()
        self._viewed = row
        self._raise_viewer()
        data = self._data[row]
        self._worker.open_page(lambda: data)

    def _turn_page(self, step):
        """Tag précédent (-1) ou suivant (1), sans boucler."""
        row = self._viewed + step
        if 0 <= row < len(self._data):
            self._list.setCurrentRow(row)
            self._open_page(row)

    def _apply_theme(self):
        super()._apply_theme()
        if self._list is not None:
            theme = get_current_theme()
            # Oui grisé quand aucune case n'est cochée
            self.setStyleSheet(self.styleSheet() +
                               f" QPushButton:disabled {{ color: {theme['disabled']}; }}")
            self._list.apply_theme(theme)

    def _retranslate(self):
        super()._retranslate()
        if self._list is None:
            return
        cell = self._list.itemDelegate().fit()
        columns = min(self._list.count(), self._COLUMNS)
        width, height = columns * cell.width() + 12, cell.height() + 12
        if self._list.count() > columns:
            # Une rangée et demie : la suite se devine sous l'ascenseur
            width += self._list.verticalScrollBar().sizeHint().width()
            height += cell.height() // 2
        self._list.setFixedSize(width, height)


class _TagSearch(QThread):
    """Cherche les tags enregistrés parmi des pages [(entry_key, octets)]. Tous
    les tags sont relus : avec des centaines, l'interface serait figée. À la fin
    (done), keys contient les pages reconnues et index les tags lus ; None tous
    les deux si la recherche a été annulée ou a échoué."""

    progress = Signal(int)      # pourcentage
    done     = Signal()

    def __init__(self, pages):
        super().__init__()
        self._pages = pages
        self._cancelled = threading.Event()
        self.index = self.keys = None

    def cancel(self):
        self._cancelled.set()

    def run(self):
        try:
            self._search()
        finally:
            self.done.emit()

    def _search(self):
        index, _damaged = tag_index(
            lambda number, total: self.progress.emit(number * 100 // total),
            self._cancelled.is_set)
        keys = set()
        for key, data in self._pages:
            if self._cancelled.is_set():
                return
            if index.recognizes(data):
                keys.add(key)
        self.index, self.keys = index, keys


def find_tags_in_comic(panel, canvas, state, save_state, render_mosaic, refresh_tabs):
    """Cherche en arrière-plan les tags enregistrés parmi les pages du document
    `state` ouvert dans `panel`, et propose de les supprimer (menu Archives).
    Sans effet si une recherche est déjà en cours dans ce panneau."""
    if panel.tag_search is not None:
        return
    if not list_tags():
        ErrorDialog(panel, "menu.find_page_tags",
                    lambda: _("dialogs.batch_page_tags.no_tags",
                              command=_("menu.page_tags"))).show_nonmodal()
        return
    # Le document reste modifiable pendant la recherche, qui ne fait que lire
    search = _TagSearch([(entry_key(entry), entry["bytes"]) for entry in page_entries(state)
                         if entry.get("bytes") and not entry.get("is_corrupted")])
    doc_generation = state.doc_generation
    text_after = time.monotonic() + _TEXT_DELAY
    text_holder, cancel_holder = [None], [None]

    def forget():
        panel.tag_search = None
        unregister_cancel_on_close(canvas, cancel)
        hide_canvas_text(canvas, text_holder)
        hide_canvas_text(canvas, cancel_holder)

    def cancel():
        if panel.tag_search is search:
            search.cancel()
            forget()
            park_qthread(search)

    def on_progress(percent):
        if panel.tag_search is not search or time.monotonic() < text_after:
            return
        from modules.qt.web_import_qt import _show_cancel_item
        show_canvas_text(canvas, _("comicvine.searching") + f"\n{percent}%", text_holder)
        _show_cancel_item(canvas, f"[ {_('buttons.cancel')} ]", cancel_holder, cancel,
                          anchor_lbl=text_holder[0])

    def tags_among(keys):
        """Pages de `keys` encore dans le document, et encore des tags."""
        return entries_that_are_tags(
            [entry for entry in page_entries(state) if entry_key(entry) in keys], search.index)

    def on_done():
        if panel.tag_search is not search:
            return      # annulée
        forget()
        dispose_qthread(search)
        if search.keys is None or state.doc_generation != doc_generation:
            return
        found = tags_among(search.keys)
        if not found:
            InfoDialog(panel, "menu.find_page_tags",
                       lambda: _("dialogs.page_tags.none_found")).show_nonmodal()
            return
        _FoundTagsDialog(panel, found).ask_async(on_answer)

    def on_answer(keys):
        # Question non modale : une opération a pu démarrer, des pages être
        # retouchées ou retirées, la BD fermée. Ne partent que les pages
        # choisies qui sont encore des tags
        if not keys or state.operation_running():
            return
        pages = tags_among(keys)
        if pages:
            state.selected_indices.clear()      # positions décalées par la suppression
            delete_pages(state, pages, save_state, render_mosaic, refresh_tabs)

    panel.tag_search = search
    register_cancel_on_close(canvas, cancel)
    search.progress.connect(on_progress)
    search.done.connect(on_done)
    search.start()


_window = None


def show_page_tags_window(panel, sources=()):
    """Ouvre la fenêtre des tags, ou ramène devant celle qui est déjà ouverte,
    et y propose les pages `sources` (TagSource)."""
    global _window
    from shiboken6 import isValid
    if _window is not None and isValid(_window) and _window.isVisible():
        if _window.isMinimized():
            _window.showNormal()
        _window.raise_()
        _window.activateWindow()
    else:
        _window = _PageTagsWindow(panel)
        _window.show_nonmodal()
    if sources:
        _window.offer(list(sources))
