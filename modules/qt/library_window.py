"""
modules/qt/library_window.py — Fenêtre Bibliothèque MosaicView

Règles UI Qt respectées :
  1. Thème sombre/clair dynamique via get_current_theme()
  2. Langue à la volée via language_signal
  3. Police via get_current_font() rechargée dans _retranslate()
  4. Non-modale (setModal(False), Qt.NonModal, show/raise_/activateWindow)
  5. Maximisée par défaut (showEvent)
"""

import os
import subprocess
import threading
import time

from PySide6.QtWidgets import (
    QWidget, QDialog, QVBoxLayout, QHBoxLayout, QSplitter,
    QLabel, QPushButton, QLineEdit, QComboBox, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView, QFrame,
    QScrollArea, QMenu, QApplication, QMessageBox,
    QSizePolicy, QStyledItemDelegate, QWidgetAction, QGridLayout, QCheckBox,
)
from PySide6.QtCore import Qt, QTimer, QThread, Signal, QSortFilterProxyModel, QItemSelectionModel, QObject, QEvent
from PySide6.QtGui import QFont, QAction, QColor

from modules.qt.app_window_qt import AppWindowMixin
from modules.qt.file_picker_qt import (
    ask_directory, ask_open_file, ask_save_file, file_filter, file_filter_text,
)
from modules.qt.localization import _, _wt
from modules.qt.state import get_current_theme
from modules.qt.font_manager_qt import get_current_font as _get_font
from modules.qt.utils import windows_program


def _excel_text_cells(cells):
    """Type texte pour toute cellule dont la valeur est une chaîne. openpyxl
    fait d'une chaîne qui commence par « = » une formule, calculée par le
    tableur à l'ouverture : une métadonnée d'une BD téléchargée
    (« =HYPERLINK(…) », « =WEBSERVICE(…) ») enverrait sinon le contenu du
    classeur, chemins compris, vers un site. Le texte est gardé tel quel."""
    for cell in cells:
        if isinstance(cell.value, str):
            cell.data_type = "s"


def _explorer_select(path: str):
    """Ouvre l'Explorateur Windows avec focus sur le fichier, via SHOpenFolderAndSelectItems."""
    import ctypes, threading, time
    def _run():
        ctypes.windll.ole32.CoInitialize(None)
        try:
            shell32 = ctypes.windll.shell32
            # Déclarer restype=ctypes.c_void_p pour ILCreateFromPathW et ILFree
            # afin d'éviter la troncature 32 bits du pointeur PIDL sur Windows 64 bits
            shell32.ILCreateFromPathW.restype = ctypes.c_void_p
            shell32.ILFree.argtypes = [ctypes.c_void_p]
            shell32.SHOpenFolderAndSelectItems.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_ulong]
            def _select():
                pidl = shell32.ILCreateFromPathW(path)
                if pidl:
                    shell32.SHOpenFolderAndSelectItems(pidl, 0, None, 0)
                    shell32.ILFree(pidl)
                    return True
                return False
            if not _select():
                subprocess.Popen([windows_program('explorer.exe'), f'/select,{path}'], shell=False)
                return
            # Second appel après un délai : sélectionne le fichier dans la fenêtre
            # qui vient d'être ouverte (bug Explorer : 1er appel ouvre sans focus)
            time.sleep(0.6)
            _select()
        except Exception:
            subprocess.Popen([windows_program('explorer.exe'), f'/select,{path}'], shell=False)
        finally:
            ctypes.windll.ole32.CoUninitialize()
    threading.Thread(target=_run, daemon=True).start()


def _same_db(current, expected) -> bool:
    """True si la base ouverte `current` est la base `expected` pour laquelle
    une action différée (réponse à un dialogue non modal) a été demandée :
    même objet, ou même fichier .mvdb rouvert entre-temps. False si aucune
    base n'est ouverte ou si c'en est une autre."""
    if current is None or expected is None:
        return False
    if current is expected:
        return True
    from modules.qt.utils import is_same_path
    return is_same_path(current.db_path, expected.db_path)


# ── Instance globale ───────────────────────────────────────────────────────────
_library_window: 'LibraryWindow | None' = None


def open_library_window(parent_panel=None, prewarm=False):
    """Ouvre (ou ramène au premier plan) la fenêtre Bibliothèque.
    Si prewarm=True, crée la fenêtre en avance sans l'afficher."""
    global _library_window
    if _library_window is None:
        _library_window = LibraryWindow(parent_panel=parent_panel)
    elif parent_panel is not None and not prewarm:
        # Fenêtre unique partagée par les deux panneaux (split-view) : elle
        # cible le panneau depuis lequel elle a été (ré)ouverte en dernier,
        # pas celui qui l'a créée (le préchauffage la crée toujours depuis
        # le panneau 1).
        _library_window._parent_panel = parent_panel
    if prewarm:
        _library_window._prewarmed = True
        return
    _library_window._prewarmed = False
    if _library_window.isVisible():
        _library_window.raise_()
        _library_window.activateWindow()
        return _library_window
    # Réaffichage : la fenêtre est déjà construite, on la montre juste
    _library_window._first_show = False  # ne pas refaire showMaximized
    _library_window.showMaximized()
    _library_window.raise_()
    _library_window.activateWindow()
    return _library_window


# ── Worker de chargement DB ───────────────────────────────────────────────────



# ── Worker de scan ─────────────────────────────────────────────────────────────

class _ScanWorker(QThread):
    # (kind, filename, pourcentage) bruts, non traduits : la traduction se
    # fait côté thread Qt principal (_on_scan_progress) pour pouvoir être
    # rejouée si la langue change pendant le scan (cf. language_signal).
    progress = Signal(str, str, int)
    finished = Signal(dict)       # stats {'new', 'updated', 'deleted'}
    error    = Signal(str)

    def __init__(self, db_path: str):
        super().__init__()
        self._db_path = db_path
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    def run(self):
        from modules.qt.library_db import LibraryDB
        db = None
        try:
            db = LibraryDB.open(self._db_path)
            stats = db.scan(
                progress_callback=self._on_progress,
                stop_event=self._stop,
            )
            self.finished.emit(stats)
        except Exception as e:
            from modules.qt.error_log import log_if_unexpected
            log_if_unexpected(e)
            self.error.emit(str(e))
        finally:
            if db:
                db.close()

    def _on_progress(self, event):
        kind, fname, pct = event
        self.progress.emit(kind, fname, pct)


class _ExtensionCheckWorker(QThread):
    """Recherche des archives mal nommées dans toute la base (bouton
    « Vérifier les extensions », LibraryDB.find_misnamed), avec sa propre
    connexion à la base, comme le scan. Progression envoyée au plus tous les
    dixièmes de seconde : des dizaines de milliers de fichiers inonderaient
    sinon le thread de l'interface."""
    progress = Signal(int, int)    # fichiers vérifiés, total
    finished = Signal(list)        # [(chemin, format réel)]
    error    = Signal(str)

    def __init__(self, db_path: str):
        super().__init__()
        self._db_path = db_path
        # _stop : arrêt (base fermée, application fermée), sans relecture des
        # fichiers trouvés ; _cancel_search : bouton Annuler, fichiers déjà
        # trouvés relus puis proposés (LibraryDB.find_misnamed)
        self._stop = threading.Event()
        self._cancel_search = threading.Event()
        self._last_progress = 0.0

    def stop(self):
        self._stop.set()

    def cancel(self):
        self._cancel_search.set()

    def run(self):
        from modules.qt.library_db import LibraryDB
        db = None
        try:
            db = LibraryDB.open(self._db_path)
            found = db.find_misnamed(progress_callback=self._on_progress,
                                     stop_event=self._stop,
                                     cancel_event=self._cancel_search)
            self.finished.emit(found)
        except Exception as e:
            from modules.qt.error_log import log_if_unexpected
            log_if_unexpected(e)
            self.error.emit(str(e))
        finally:
            if db:
                db.close()

    def _on_progress(self, event):
        done, total = event
        now = time.monotonic()
        if done == total or now - self._last_progress >= 0.1:
            self._last_progress = now
            self.progress.emit(done, total)


# ── Helpers UI ─────────────────────────────────────────────────────────────────

def _btn_style(theme):
    alt = theme.get("toolbar_bg", theme["bg"])
    sep = theme.get("separator", "#aaaaaa")
    fg  = theme["text"]
    return (
        f"QPushButton {{ background: {alt}; color: {fg}; "
        f"border: 1px solid {sep}; padding: 4px 12px; border-radius: 3px; }} "
        f"QPushButton:hover {{ background: {sep}; }} "
        f"QPushButton:disabled {{ color: #888888; }}"
    )


def _tbl_style(theme):
    bg  = theme["bg"]
    fg  = theme["text"]
    sep = theme.get("separator", "#aaaaaa")
    alt = theme.get("toolbar_bg", bg)
    sel = theme.get("selected", "#3399ff")
    return (
        f"QTableWidget {{ background: {bg}; color: {fg}; "
        f"border: 1px solid {sep}; gridline-color: {sep}; "
        f"alternate-background-color: {alt}; }} "
        f"QTableWidget::item {{ padding: 2px 4px; }} "
        f"QTableWidget::item:selected {{ background: {sel}; color: #ffffff; }} "
        f"QHeaderView::section {{ background: {alt}; color: {fg}; "
        f"border: 1px solid {sep}; padding: 3px 4px; }}"
    )


def _combo_style(theme):
    bg  = theme["bg"]
    fg  = theme["text"]
    sep = theme.get("separator", "#aaaaaa")
    alt = theme.get("toolbar_bg", bg)
    return (
        f"QComboBox {{ background: {bg}; color: {fg}; "
        f"border: 1px solid {sep}; padding: 2px 6px; }} "
        f"QComboBox QAbstractItemView {{ background: {alt}; color: {fg}; "
        f"border: 1px solid {sep}; selection-background-color: #3399ff; }}"
    )


def _input_style(theme):
    bg  = theme.get("entry_bg", theme["bg"])
    fg  = theme["text"]
    sep = theme.get("separator", "#aaaaaa")
    return (
        f"QLineEdit {{ background: {bg}; color: {fg}; "
        f"border: 1px solid {sep}; padding: 3px 6px; }}"
    )


# Toutes les colonnes disponibles (clé i18n → nom colonne DB)
_ALL_COLUMNS = [
    ('library.col_is_read',          'is_read'),
    ('library.col_series',           'series'),
    ('library.col_title',            'title'),
    ('library.col_volume',           'volume'),
    ('library.col_number',           'number'),
    ('library.col_writer',           'writer'),
    ('library.col_penciller',        'penciller'),
    ('library.col_inker',            'inker'),
    ('library.col_colorist',         'colorist'),
    ('library.col_letterer',         'letterer'),
    ('library.col_cover_artist',     'cover_artist'),
    ('library.col_editor',           'editor'),
    ('library.col_publisher',        'publisher'),
    ('library.col_imprint',          'imprint'),
    ('library.col_genre',            'genre'),
    ('library.col_characters',       'characters'),
    ('library.col_teams',            'teams'),
    ('library.col_locations',        'locations'),
    ('library.col_story_arc',        'story_arc'),
    ('metadata.story_arc_number',    'story_arc_number'),
    ('metadata.series_group',        'series_group'),
    ('metadata.count',               'count'),
    ('metadata.alternate_series',    'alternate_series'),
    ('metadata.alternate_number',    'alternate_number'),
    ('metadata.alternate_count',     'alternate_count'),
    ('metadata.series_complete',     'series_complete'),
    ('metadata.translator',          'translator'),
    ('metadata.tags',                'tags'),
    ('metadata.scan_information',    'scan_information'),
    ('metadata.community_rating',    'community_rating'),
    ('metadata.review',              'review'),
    ('metadata.gtin',                'gtin'),
    ('library.col_year',             'year'),
    ('library.col_month',            'month'),
    ('library.col_day',              'day'),
    ('library.col_page_count',       'page_count'),
    ('library.col_file_size',        'file_size'),
    ('library.col_filename',         'filename'),
    ('library.col_file_extension',   'file_extension'),
    ('library.col_language',         'language_iso'),
    ('metadata.format',              'format'),
    ('library.col_age_rating',       'age_rating'),
    ('library.col_black_and_white',  'black_and_white'),
    ('library.col_manga',            'manga'),
    ('library.col_can_have_comicinfo','can_have_comicinfo'),
    ('library.col_has_comicinfo',    'has_comicinfo'),
    ('library.col_summary',          'summary'),
    ('library.col_web',              'web'),
    ('metadata.notes',               'notes'),
    ('library.col_relative_path',    'relative_path'),
    ('library.col_file_modified_at', 'file_modified_at'),
    ('library.col_indexed_at',       'indexed_at'),
]
# Remarque : 'media_type' n'apparaît pas dans _ALL_COLUMNS (colonnes du
# tableau) — c'est un champ virtuel de recherche uniquement, comme
# 'comicvine_format'. Pas de colonne affichable correspondante.

# Colonnes visibles par défaut
_DEFAULT_VISIBLE = {
    'is_read', 'series', 'volume', 'number', 'writer', 'penciller',
    'inker', 'publisher', 'characters', 'teams', 'year',
    'page_count', 'file_size', 'filename', 'file_extension',
}

# Alias pour compatibilité avec le reste du code
_DEFAULT_COLUMNS = [c for c in _ALL_COLUMNS if c[1] in _DEFAULT_VISIBLE]

# Tous les champs disponibles pour la recherche
_ALL_FIELDS = [
    ('library.col_media_type',       'media_type'),
    ('library.col_series',           'series'),
    ('library.col_title',            'title'),
    ('library.col_number',           'number'),
    ('library.col_volume',           'volume'),
    ('library.col_writer',           'writer'),
    ('library.col_penciller',        'penciller'),
    ('library.col_inker',            'inker'),
    ('library.col_colorist',         'colorist'),
    ('library.col_letterer',         'letterer'),
    ('library.col_cover_artist',     'cover_artist'),
    ('library.col_editor',           'editor'),
    ('library.col_publisher',        'publisher'),
    ('library.col_imprint',          'imprint'),
    ('library.col_genre',            'genre'),
    ('library.col_characters',       'characters'),
    ('library.col_teams',            'teams'),
    ('library.col_locations',        'locations'),
    ('library.col_story_arc',        'story_arc'),
    ('metadata.story_arc_number',    'story_arc_number'),
    ('metadata.series_group',        'series_group'),
    ('metadata.count',               'count'),
    ('metadata.alternate_series',    'alternate_series'),
    ('metadata.alternate_number',    'alternate_number'),
    ('metadata.alternate_count',     'alternate_count'),
    ('metadata.series_complete',     'series_complete'),
    ('metadata.translator',          'translator'),
    ('metadata.tags',                'tags'),
    ('metadata.scan_information',    'scan_information'),
    ('metadata.community_rating',    'community_rating'),
    ('metadata.review',              'review'),
    ('metadata.gtin',                'gtin'),
    ('library.col_year',             'year'),
    ('library.col_month',            'month'),
    ('library.col_day',              'day'),
    ('library.col_page_count',       'page_count'),
    ('library.col_file_size',        'file_size'),
    ('library.col_filename',         'filename'),
    ('library.col_file_extension',   'file_extension'),
    ('library.col_language',         'language_iso'),
    ('metadata.format',              'format'),
    ('library.col_age_rating',       'age_rating'),
    ('library.col_black_and_white',  'black_and_white'),
    ('library.col_manga',            'manga'),
    ('library.col_can_have_comicinfo','can_have_comicinfo'),
    ('library.col_has_comicinfo',    'has_comicinfo'),
    ('library.col_summary',          'summary'),
    ('library.col_web',              'web'),
    ('library.col_comicvine_format', 'comicvine_format'),
    ('metadata.notes',               'notes'),
    ('library.col_relative_path',    'relative_path'),
    ('library.col_file_modified_at', 'file_modified_at'),
    ('library.col_indexed_at',       'indexed_at'),
    ('library.col_is_read',          'is_read'),
]

# Opérateurs par type de champ
_OPS_TEXT = [
    ('library.search_op_contains',     'contains'),
    ('library.search_op_not_contains', 'not_contains'),
    ('library.search_op_is',           'is'),
    ('library.search_op_empty',        'empty'),
    ('library.search_op_not_empty',    'not_empty'),
]
_OPS_NUM = [
    ('library.search_op_eq',      'eq'),
    ('library.search_op_neq',     'neq'),
    ('library.search_op_gt',      'gt'),
    ('library.search_op_lt',      'lt'),
    ('library.search_op_gte',     'gte'),
    ('library.search_op_lte',     'lte'),
    ('library.search_op_between', 'between'),
    ('library.search_op_empty',   'empty'),
    ('library.search_op_not_empty','not_empty'),
]
_OPS_BOOL = [
    ('library.search_op_any',   'any'),
    ('library.search_op_true',  'true'),
    ('library.search_op_false', 'false'),
]
_OPS_IS_READ = [
    ('library.search_op_any',       'any'),
    ('library.search_op_is_read',   'true'),
    ('library.search_op_not_read',  'false'),
]
_OPS_COMICVINE_FORMAT = [
    ('library.search_op_any',      'any'),
    ('library.search_op_cv_old',   'cv_old'),
    ('library.search_op_cv_new',   'cv_new'),
    ('library.search_op_cv_none',  'cv_none'),
]
_OPS_MEDIA_TYPE = [
    ('library.search_op_any',        'any'),
    ('library.search_op_mt_comics',  'mt_comics'),
    ('library.search_op_mt_ebooks',  'mt_ebooks'),
    ('library.search_op_mt_pdf',     'mt_pdf'),
    ('library.search_op_mt_images',  'mt_images'),
    ('library.search_op_mt_video',   'mt_video'),
    ('library.search_op_mt_audio',   'mt_audio'),
    ('library.search_op_mt_other',   'mt_other'),
]
_OPS_DATE = [
    ('library.search_op_before',    'before'),
    ('library.search_op_after',     'after'),
    ('library.search_op_eq',        'eq'),
    ('library.search_op_neq',       'neq'),
    ('library.search_op_gt',        'gt'),
    ('library.search_op_lt',        'lt'),
    ('library.search_op_gte',       'gte'),
    ('library.search_op_lte',       'lte'),
    ('library.search_op_between',   'between'),
    ('library.search_op_empty',     'empty'),
    ('library.search_op_not_empty', 'not_empty'),
]

_BOOL_FIELDS = {'is_read', 'has_comicinfo', 'can_have_comicinfo', 'black_and_white', 'manga',
                'series_complete'}
# Champs virtuels (pas de valeur libre à saisir, juste un choix d'opérateur) :
# calculés depuis une colonne existante ('web' / 'file_extension'), jamais
# stockés en base ni réindexés.
_ENUM_FIELDS = {'comicvine_format', 'media_type'}
_NUM_FIELDS  = {'page_count', 'file_size', 'year', 'month', 'day', 'volume', 'number',
                'count', 'story_arc_number', 'alternate_number', 'alternate_count'}
_DATE_FIELDS = {'file_modified_at', 'indexed_at'}

# Colonnes affichant "non renseigné" en italique gris si vide
_EMPTY_TEXT_COLS = {'series', 'title', 'writer', 'penciller', 'inker', 'colorist',
                    'letterer', 'cover_artist', 'publisher', 'imprint', 'genre',
                    'characters', 'teams', 'locations', 'story_arc', 'collection', 'editor',
                    'web', 'format', 'notes', 'series_group', 'alternate_series',
                    'series_complete', 'translator', 'tags', 'scan_information',
                    'community_rating', 'review', 'gtin', 'black_and_white', 'manga',
                    'summary', 'language_iso', 'age_rating'}
# Colonnes affichant "N/R" si vide
_EMPTY_NUM_COLS  = {'volume', 'number', 'year', 'count', 'story_arc_number',
                    'alternate_number', 'alternate_count', 'month', 'day'}


def _ops_for_field(field):
    if field == 'is_read':
        return _OPS_IS_READ
    if field == 'media_type':
        return _OPS_MEDIA_TYPE
    if field in _ENUM_FIELDS:
        return _OPS_COMICVINE_FORMAT
    if field in _BOOL_FIELDS:
        return _OPS_BOOL
    if field in _NUM_FIELDS:
        return _OPS_NUM
    if field in _DATE_FIELDS:
        return _OPS_DATE
    return _OPS_TEXT


# ── Écritures dans les fichiers de l'utilisateur ──────────────────────────────

class _FileTaskStopped(Exception):
    """Écriture arrêtée à la fermeture de l'application : le temporaire est
    supprimé par l'écrivain commun (converted_cbz.write_cbz), l'original
    reste intact."""

    expected_error = True


def _stop_if_asked(stop):
    """Entre deux membres d'une archive en cours d'écriture."""
    if stop.is_set():
        raise _FileTaskStopped()


class _FileTaskWorker(QThread):
    """Exécute hors du thread de l'interface une écriture sur le disque
    (LibraryWindow._run_file_task) : un gros comic gèlerait sinon les deux
    panneaux. La tâche ne touche qu'aux fichiers, jamais à la base ni aux
    widgets : ce travail se fait à la fin, sur le thread Qt. `stop` : levé à la
    fermeture de l'application (utils.stop_running_qthreads)."""
    done = Signal(object, object)   # résultat, exception (None si réussi)

    def __init__(self, task, stop):
        super().__init__()
        self._task = task
        self._cancelled = stop

    def run(self):
        result, error = None, None
        try:
            result = self._task()
        except Exception as e:
            from modules.qt.error_log import log_if_unexpected
            log_if_unexpected(e)
            error = e
        self.done.emit(result, error)


# ── Worker de prévisualisation ────────────────────────────────────────────────

class _PreviewWorker(QThread):
    # QImage (nulle si échec) : un QPixmap ne se crée que sur le thread de
    # l'interface, dans _on_preview_ready.
    ready = Signal(object)

    def __init__(self, abs_path: str, max_w: int, max_h: int, pdf_probe=None):
        super().__init__()
        self.abs_path  = abs_path
        self.max_w     = max_w
        self.max_h     = max_h
        # pdf_probe.PdfProbe qui lit la couverture d'un PDF (process séparé)
        self.pdf_probe = pdf_probe
        self.cancelled = False

    def run(self):
        from PySide6.QtGui import QImage
        try:
            from PIL import Image
            import io
            ext = os.path.splitext(self.abs_path)[1].lower()
            img = None
            from modules.qt.archive_names import IMAGE_EXTS

            if ext in ('.djvu', '.djv'):
                # Première page rendue directement à la taille de l'aperçu : la
                # page entière en PNG (first_page) prenait plusieurs secondes
                try:
                    from modules.qt.djvu_book import DjvuBook
                    if not self.cancelled:
                        with DjvuBook(self.abs_path) as book:
                            img = book.cover(self.max_w, self.max_h)
                except Exception:
                    pass  # repli : pas de couverture (image vide émise)
            elif ext in ('.cbz', '.zip', '.cbt', '.cbr', '.cb7', '.mobi', '.azw', '.azw3', '.prc'):
                # Première page, celle que montre l'ouverture de la BD, lue par
                # les lecteurs communs (taille limitée, homonymes, liens TAR ;
                # livre MOBI : ordre de lecture, livre protégé par DRM sans
                # couverture)
                try:
                    from modules.qt.archive_members import first_page
                    from modules.qt.entries import open_checked_image
                    page = None if self.cancelled else first_page(self.abs_path)
                    if page and not self.cancelled:
                        # Taille annoncée impossible refusée avant décodage
                        img = open_checked_image(page[1])
                        img.load()
                except Exception:
                    pass  # repli : pas de couverture (image vide émise)
            elif ext == '.pdf':
                cover = self.pdf_probe.cover_rgb(self.abs_path) if self.pdf_probe else None
                if cover and not self.cancelled:
                    w, h, samples = cover
                    img = Image.frombytes("RGB", (w, h), samples)

            elif ext == '.epub':
                try:
                    import zipfile
                    # Parseur XML durci (defusedxml) : le XML vient d'un EPUB externe
                    from modules.qt.comic_info import _safe_fromstring
                    # Noms réels (open_zip) : les chemins de l'OPF sont en
                    # UTF-8, un nom mal lu ne les retrouverait pas
                    from modules.qt.archive_names import open_zip, read_zip_member
                    # Taille annoncée contrôlée avant chaque lecture : un
                    # container.xml ou un OPF piégé se décompresserait sinon
                    # en entier en mémoire
                    from modules.qt.archive_loader import _check_member_size
                    with open_zip(self.abs_path) as zf:
                        names_lower = {n.lower(): n for n in zf.namelist()}
                        cover_path = None
                        # 1. Cherche via OPF (méthode standard EPUB)
                        container = names_lower.get('meta-inf/container.xml')
                        if container:
                            _check_member_size(zf.getinfo(container).file_size)
                            tree = _safe_fromstring(read_zip_member(zf, zf.getinfo(container)))
                            ns = {'c': 'urn:oasis:names:tc:opendocument:xmlns:container'}
                            rf = tree.find('.//c:rootfile', ns)
                            if rf is not None:
                                opf_path = rf.get('full-path', '')
                                opf_lower = names_lower.get(opf_path.lower())
                                if opf_lower:
                                    _check_member_size(zf.getinfo(opf_lower).file_size)
                                    opf_tree = _safe_fromstring(
                                        read_zip_member(zf, zf.getinfo(opf_lower)))
                                    opf_ns = {'opf': 'http://www.idpf.org/2007/opf'}
                                    # Cherche item avec properties="cover-image" ou id lié à cover
                                    manifest = opf_tree.find('.//opf:manifest', opf_ns)
                                    if manifest is not None:
                                        for item in manifest:
                                            props = item.get('properties', '')
                                            media = item.get('media-type', '')
                                            href  = item.get('href', '')
                                            if 'cover-image' in props and 'image' in media:
                                                base = opf_path.rsplit('/', 1)[0] + '/' if '/' in opf_path else ''
                                                cover_path = names_lower.get((base + href).lower())
                                                break
                                        if not cover_path:
                                            # Cherche meta name="cover" → id → href
                                            meta = opf_tree.find('.//opf:meta[@name="cover"]', opf_ns)
                                            if meta is not None:
                                                cid = meta.get('content', '')
                                                item = opf_tree.find(f'.//opf:item[@id="{cid}"]', opf_ns)
                                                if item is not None:
                                                    href = item.get('href', '')
                                                    base = opf_path.rsplit('/', 1)[0] + '/' if '/' in opf_path else ''
                                                    cover_path = names_lower.get((base + href).lower())
                        # 2. Fallback : première image nommée cover.*
                        if not cover_path:
                            for lname, rname in names_lower.items():
                                base = os.path.splitext(os.path.basename(lname))[0]
                                if base == 'cover' and os.path.splitext(lname)[1] in IMAGE_EXTS:
                                    cover_path = rname
                                    break
                        # 3. Fallback : première image dans l'ordre de lecture
                        # du livre, celle que montre l'ouverture de l'EPUB
                        if not cover_path:
                            from modules.qt.archive_members import first_page
                            page = first_page(self.abs_path)
                            cover_path = page[0] if page else None
                        if cover_path and not self.cancelled:
                            # Par ZipInfo (premier membre de ce nom), taille
                            # annoncée contrôlée avant lecture
                            info = next(i for i in zf.infolist() if i.filename == cover_path)
                            _check_member_size(info.file_size)
                            from modules.qt.entries import open_checked_image
                            img = open_checked_image(read_zip_member(zf, info))
                            img.load()
                except Exception:
                    pass  # repli : pas de couverture (image vide émise)

            elif ext in IMAGE_EXTS:
                try:
                    from modules.qt.entries import check_announced_size
                    img = Image.open(self.abs_path)
                    check_announced_size(img, os.path.getsize(self.abs_path))
                    img.load()
                except Exception:
                    pass  # repli : pas de couverture (image vide émise)

            if self.cancelled or img is None:
                self.ready.emit(QImage())
                return

            img.thumbnail((self.max_w, self.max_h), Image.LANCZOS)
            img = img.convert("RGB")
            data = img.tobytes("raw", "RGB")
            # copy() détache l'image du tampon `data`, libéré à la sortie de run().
            qimg = QImage(data, img.width, img.height, img.width * 3, QImage.Format_RGB888).copy()
            self.ready.emit(qimg)
        except Exception:
            self.ready.emit(QImage())


# ── ScrollArea qui force le widget interne à la largeur du viewport ────────────


class _LibraryTable(QTableWidget):
    """QTableWidget avec Home/End redirigés vers première/dernière ligne."""
    enter_pressed = Signal()

    def __init__(self, rows, cols, parent=None):
        super().__init__(rows, cols, parent)
        self._get_abs_path = None  # callable(row_id) → str|None, défini après création
        self._drag_start_pos = None
        self._pending_select_row = None  # ligne à sélectionner au release si pas de drag
        self._saved_drag_rows = None    # sélection sauvegardée au mousePressEvent
        self._drag_just_done = False    # True si un drag vient de se terminer
        self._rows_to_restore = None    # lignes à restaurer après le drag

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            return  # ne pas changer la sélection sur clic droit
        if event.button() == Qt.LeftButton:
            mods = event.modifiers()
            row = self.rowAt(event.position().toPoint().y())
            already_selected = (row >= 0
                                and self.selectionModel().isRowSelected(row, self.rootIndex()))
            if already_selected and not (mods & (Qt.ControlModifier | Qt.ShiftModifier)):
                self._saved_drag_rows = [idx.row() for idx in self.selectionModel().selectedRows()]
                self._drag_start_pos = event.position().toPoint()
                self._pending_select_row = row
                return
            self._drag_start_pos = None
            self._pending_select_row = None
            self._saved_drag_rows = None
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self._drag_just_done:
            self._drag_just_done = False
            self._rows_to_restore = None
            return
        if event.button() == Qt.LeftButton and self._pending_select_row is not None:
            row = self._pending_select_row
            self._pending_select_row = None
            self._drag_start_pos = None
            self.selectionModel().select(
                self.model().index(row, 0),
                QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows
            )
            return
        self._drag_start_pos = None
        self._pending_select_row = None
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        if (self._drag_start_pos is not None
                and event.buttons() & Qt.LeftButton
                and self._get_abs_path):
            dist = (event.position().toPoint() - self._drag_start_pos).manhattanLength()
            if dist >= QApplication.startDragDistance():
                saved = self._saved_drag_rows
                self._pending_select_row = None
                self._drag_start_pos = None
                self._saved_drag_rows = None
                self._do_drag(saved)
                return
            # Seuil pas encore atteint : on bloque super() pour éviter le rubber-band select
            return
        super().mouseMoveEvent(event)

    def _do_drag(self, rows=None):
        if rows is None:
            rows = [idx.row() for idx in self.selectionModel().selectedRows()]
        urls = []
        for row in sorted(rows):
            item = self.item(row, 0)
            if item is None:
                continue
            row_id = item.data(Qt.UserRole)
            if row_id is None:
                continue
            path = self._get_abs_path(row_id)
            if path and os.path.isfile(path):
                from PySide6.QtCore import QUrl
                urls.append(QUrl.fromLocalFile(path))
        if not urls:
            return
        from PySide6.QtCore import QMimeData
        from PySide6.QtGui import QDrag
        mime = QMimeData()
        mime.setUrls(urls)
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.exec(Qt.CopyAction)
        self._drag_just_done = True
        self.selectionModel().clearSelection()
        for row in sorted(rows):
            self.selectionModel().select(
                self.model().index(row, 0),
                QItemSelectionModel.Select | QItemSelectionModel.Rows
            )

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Home:
            if self.rowCount() > 0:
                self.selectRow(0)
                self.scrollToTop()
            return
        if event.key() == Qt.Key_End:
            if self.rowCount() > 0:
                last = self.rowCount() - 1
                self.selectRow(last)
                self.scrollToBottom()
            return
        if event.key() == Qt.Key_A and event.modifiers() == Qt.ControlModifier:
            self.selectAll()
            return
        if event.key() == Qt.Key_I and event.modifiers() == Qt.ControlModifier:
            from PySide6.QtCore import QItemSelection
            model = self.model()
            cols = self.columnCount()
            current_sel = self.selectionModel().selectedRows()
            selected_rows = {idx.row() for idx in current_sel}
            new_sel = QItemSelection()
            for row in range(self.rowCount()):
                if row not in selected_rows:
                    new_sel.select(model.index(row, 0), model.index(row, cols - 1))
            self.selectionModel().select(new_sel, QItemSelectionModel.ClearAndSelect)
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if self.currentRow() >= 0:
                self.enter_pressed.emit()
            return
        if event.key() == Qt.Key_Escape:
            self.clearSelection()
            return
        super().keyPressEvent(event)


_EMPTY_ROLE = Qt.UserRole + 1   # 'text' | 'num' | None
_SORT_VALUE_ROLE = Qt.UserRole + 2   # valeur numérique brute (float) pour tri des colonnes _NUM_FIELDS
_FILE_SIZE_ROLE = Qt.UserRole + 3    # taille en octets (colonne file_size), écrite à l'affichage


class _EmptyDelegate(QStyledItemDelegate):
    """Affiche les textes 'non renseigné'/'N/R' depuis deux strings centralisées.
    Au changement de langue, on met à jour ces strings + viewport().update() — aucune boucle.
    Écrit aussi la taille d'un fichier (_FILE_SIZE_ROLE) à chaque affichage :
    unité et séparateur décimal suivent la langue sans reconstruire le tableau."""

    def __init__(self, get_text, get_num, parent=None):
        super().__init__(parent)
        self._get_text = get_text   # callable → str courant pour _EMPTY_TEXT_COLS
        self._get_num  = get_num    # callable → str courant pour _EMPTY_NUM_COLS

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        from PySide6.QtGui import QPalette
        marker = index.data(_EMPTY_ROLE)
        if marker == 'text':
            option.text = self._get_text()
            option.palette.setColor(QPalette.ColorRole.Text, QColor('#999999'))
            font = option.font
            font.setItalic(True)
            option.font = font
        elif marker == 'num':
            option.text = self._get_num()
            option.palette.setColor(QPalette.ColorRole.Text, QColor('#999999'))
            option.displayAlignment = Qt.AlignCenter
        else:
            size = index.data(_FILE_SIZE_ROLE)
            if size is not None:
                from modules.qt.utils import format_file_size
                option.text = format_file_size(size)


class _TableItem(QTableWidgetItem):
    """QTableWidgetItem qui trie les valeurs vides toujours en dernier.
    Si _SORT_VALUE_ROLE est renseigné (colonnes _NUM_FIELDS), trie numériquement
    sur cette valeur brute plutôt que sur le texte affiché (ex. "11" avant "110",
    pas l'inverse ; nécessaire aussi pour file_size dont le texte affiché est
    formaté en Ko/Mo/Go)."""
    def __lt__(self, other):
        my_num    = self.data(_SORT_VALUE_ROLE)
        other_num = other.data(_SORT_VALUE_ROLE) if isinstance(other, _TableItem) else None
        if my_num is not None or other_num is not None:
            if my_num is None:
                return False
            if other_num is None:
                return True
            return my_num < other_num

        my_val    = self.text()
        other_val = other.text()
        if not my_val and other_val:
            return False
        if my_val and not other_val:
            return True
        return my_val.lower() < other_val.lower()


class _PreviewLabel(QLabel):
    """QLabel qui rescale son pixmap à la largeur disponible en conservant le ratio."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._src_pixmap = None
        self.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(50)

    def set_source_pixmap(self, pixmap):
        self._src_pixmap = pixmap
        self._update_scaled()

    def clear_pixmap(self):
        self._src_pixmap = None
        self.clear()
        self.setFixedHeight(50)

    def show_unavailable(self, text: str, font=None, color: str = '#aaaaaa'):
        self._src_pixmap = None
        self.clear()
        self.setAlignment(Qt.AlignCenter)
        self.setWordWrap(True)
        self.setText(f'<span style="color:{color};">{text.replace(chr(10), "<br>")}</span>')
        if font:
            self.setFont(font)
        self.setFixedHeight(120)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_scaled()

    def _update_scaled(self):
        if self._src_pixmap is None or self._src_pixmap.isNull():
            return
        w = self.width()
        if w < 1:
            return
        ratio = self._src_pixmap.height() / max(self._src_pixmap.width(), 1)
        h = int(w * ratio)
        scaled = self._src_pixmap.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.setFixedHeight(scaled.height())
        self.setPixmap(scaled)


class _FitScrollArea(QScrollArea):
    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_width()

    def _fit_width(self):
        vw = self.viewport().width()
        w = self.widget()
        if w:
            w.setMinimumWidth(vw)
            w.setMaximumWidth(vw)


# ── Ligne de critère de recherche (une ligne fixe par champ) ──────────────────

class _SubField(QWidget):
    """Un sous-champ de saisie : connecteur (ET/OU/SAUF) + QLineEdit + boutons ET/OU/SAUF/✕."""

    def __init__(self, field: str, connector: str = None, parent=None):
        """
        field     : nom de colonne SQL
        connector : 'and' | 'or' | 'not' | None (premier sous-champ)
        """
        super().__init__(parent)
        self._field     = field
        self._connector = connector  # None pour le premier, 'and'/'or'/'not' pour les suivants

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        # Label connecteur (ET / OU / SAUF) — masqué pour le premier sous-champ
        self._connector_label = QLabel()
        self._connector_label.setVisible(connector is not None)
        layout.addWidget(self._connector_label)

        # Ligne de saisie
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)

        _AGE_RATING_VALUES = [
            '', 'Adults Only 18+', 'Early Childhood', 'Everyone', 'Everyone 10+',
            'G', 'Kids to Adults', 'M', 'MA15+', 'Mature 17+', 'PG',
            'R18+', 'Rating Pending', 'Teen', 'Unknown', 'X18+',
        ]
        self._is_combo = field == 'age_rating'
        if self._is_combo:
            self._edit = QComboBox()
            for v in _AGE_RATING_VALUES:
                self._edit.addItem(v)
            self._edit.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        else:
            self._edit = QLineEdit()
            from modules.qt.utils import setup_lineedit_context_menu
            setup_lineedit_context_menu(self._edit)
        row.addWidget(self._edit, 1)

        self._btn_and = QPushButton()
        self._btn_or  = QPushButton()
        self._btn_not = QPushButton()
        self._btn_del = QPushButton()
        self._btn_del.setObjectName('btn_del')
        for btn in (self._btn_and, self._btn_or, self._btn_not, self._btn_del):
            btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            row.addWidget(btn)

        layout.addLayout(row)

        if self._is_combo:
            self._edit.currentIndexChanged.connect(self._update_btn_states)
        else:
            self._edit.textChanged.connect(self._update_btn_states)
        self._update_btn_states()

    def _update_btn_states(self):
        has_text = bool(self.value())
        self._btn_and.setEnabled(has_text)
        self._btn_or.setEnabled(has_text)
        self._btn_not.setEnabled(has_text)

    def retranslate(self):
        self._btn_and.setText(_('library.search_link_and'))
        self._btn_or.setText(_('library.search_link_or'))
        self._btn_not.setText(_('library.search_link_not'))
        self._btn_del.setText('✕')
        if self._connector == 'and':
            self._connector_label.setText(_('library.search_link_and'))
        elif self._connector == 'or':
            self._connector_label.setText(_('library.search_link_or'))
        elif self._connector == 'not':
            self._connector_label.setText(_('library.search_link_not'))

    def apply_theme(self, theme, font):
        inp_ss = _input_style(theme)
        fg     = theme['text']
        dis    = theme.get('disabled', '#888888')
        sep    = theme.get('separator', '#aaaaaa')
        alt    = theme.get('toolbar_bg', theme['bg'])
        btn_ss = (
            f"QPushButton {{ background: {alt}; color: {fg}; "
            f"border: 1px solid {sep}; padding: 2px 6px; border-radius: 3px; }} "
            f"QPushButton:hover {{ background: {sep}; }} "
            f"QPushButton:disabled {{ color: {dis}; }}"
            f"QPushButton#btn_del {{ color: #cc0000; }}"
            f"QPushButton#btn_del:disabled {{ color: {dis}; }}"
        )
        if self._is_combo:
            self._edit.setStyleSheet(_combo_style(theme))
        else:
            self._edit.setStyleSheet(inp_ss)
        self._edit.setFont(font)
        self._btn_and.setStyleSheet(btn_ss)
        self._btn_and.setFont(font)
        self._btn_or.setStyleSheet(btn_ss)
        self._btn_or.setFont(font)
        self._btn_not.setStyleSheet(btn_ss)
        self._btn_not.setFont(font)
        self._btn_del.setStyleSheet(btn_ss)
        self._btn_del.setFont(font)
        self._connector_label.setFont(font)
        self._connector_label.setStyleSheet(f"color: {fg};")

    def value(self) -> str:
        if self._is_combo:
            return self._edit.currentText().strip()
        return self._edit.text().strip()


class _MediaTypeSubField(QWidget):
    """Sous-ligne du critère 'media_type' : combo + bouton OU + bouton ✕.

    Pas de ET/SAUF ici (contrairement à _SubField) : chaque sous-ligne choisit
    une catégorie exclusive (Comics/E-books/PDF/...), ça n'a pas de sens de
    demander "ET" entre deux catégories disjointes ; SAUF est déjà couvert en
    choisissant simplement une autre catégorie.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)

        self._combo = QComboBox()
        self._combo.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        row.addWidget(self._combo, 1)

        self._btn_or  = QPushButton()
        self._btn_del = QPushButton()
        self._btn_del.setObjectName('btn_del')
        for btn in (self._btn_or, self._btn_del):
            btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
            row.addWidget(btn)

        self._combo.currentIndexChanged.connect(lambda _idx: self._update_btn_states())

    def _update_btn_states(self):
        self._btn_or.setEnabled(self.op() != 'any')

    def retranslate(self):
        cur = self._combo.currentData()
        self._combo.blockSignals(True)
        self._combo.clear()
        for i18n_key, op_id in _OPS_MEDIA_TYPE:
            self._combo.addItem(_(i18n_key), op_id)
        idx = next((i for i in range(self._combo.count())
                    if self._combo.itemData(i) == cur), 0)
        self._combo.setCurrentIndex(idx)
        self._combo.blockSignals(False)
        self._btn_or.setText(_('library.search_link_or'))
        self._btn_del.setText('✕')
        self._update_btn_states()

    def apply_theme(self, theme, font):
        fg  = theme['text']
        dis = theme.get('disabled', '#888888')
        sep = theme.get('separator', '#aaaaaa')
        alt = theme.get('toolbar_bg', theme['bg'])
        btn_ss = (
            f"QPushButton {{ background: {alt}; color: {fg}; "
            f"border: 1px solid {sep}; padding: 2px 6px; border-radius: 3px; }} "
            f"QPushButton:hover {{ background: {sep}; }} "
            f"QPushButton:disabled {{ color: {dis}; }}"
            f"QPushButton#btn_del {{ color: #cc0000; }}"
            f"QPushButton#btn_del:disabled {{ color: {dis}; }}"
        )
        self._combo.setStyleSheet(_combo_style(theme))
        self._combo.setFont(font)
        self._btn_or.setStyleSheet(btn_ss)
        self._btn_or.setFont(font)
        self._btn_del.setStyleSheet(btn_ss)
        self._btn_del.setFont(font)

    def op(self) -> str:
        return self._combo.currentData() or 'any'


class _FieldRow(QWidget):
    """Une ligne fixe pour un champ donné : label + opérateur + sous-champs."""

    def __init__(self, i18n_key: str, field: str, parent=None):
        super().__init__(parent)
        self._i18n_key   = i18n_key
        self._field      = field
        self._is_text    = (field not in _BOOL_FIELDS and field not in _NUM_FIELDS
                             and field not in _DATE_FIELDS and field not in _ENUM_FIELDS)
        self._is_media_type = field == 'media_type'
        self._subfields: list[_SubField] = []
        self._mt_subfields: list[_MediaTypeSubField] = []
        self._theme       = None
        self._font        = None
        self._scroll_area = None
        self._search_cb   = None
        self._overlay_tip = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)

        self._outer = QVBoxLayout(self)
        self._outer.setContentsMargins(0, 0, 0, 6)
        self._outer.setSpacing(3)

        # Séparateur en haut (au-dessus du label)
        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        self._outer.addWidget(sep)
        self._sep = sep

        # Label du champ
        self._label = QLabel()
        self._label.setWordWrap(True)
        self._outer.addWidget(self._label)

        # Ligne opérateur + valeur (champs non-texte) ou premier sous-champ (texte)
        if self._is_media_type:
            self._op_combo   = None
            self._value_edit = None
            self._and_label  = None
            self._value_edit2 = None
            self._mt_container = QVBoxLayout()
            self._mt_container.setContentsMargins(0, 0, 0, 0)
            self._mt_container.setSpacing(2)
            self._outer.addLayout(self._mt_container)
            self._add_mt_subfield()
        elif self._is_text:
            self._op_combo   = None
            self._value_edit = None
            self._and_label  = None
            self._value_edit2 = None
            self._subfields_container = QVBoxLayout()
            self._subfields_container.setContentsMargins(0, 0, 0, 0)
            self._subfields_container.setSpacing(2)
            self._outer.addLayout(self._subfields_container)
            self._add_subfield(connector=None)
        else:
            line2 = QHBoxLayout()
            line2.setContentsMargins(0, 0, 0, 0)
            line2.setSpacing(4)

            self._op_combo = QComboBox()
            self._op_combo.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            self._op_combo.setMinimumWidth(0)
            line2.addWidget(self._op_combo)

            self._value_edit = QLineEdit()
            line2.addWidget(self._value_edit, 1)

            self._and_label = QLabel()
            self._and_label.setVisible(False)
            line2.addWidget(self._and_label)

            self._value_edit2 = QLineEdit()
            self._value_edit2.setVisible(False)
            line2.addWidget(self._value_edit2, 1)

            from modules.qt.utils import setup_lineedit_context_menu
            setup_lineedit_context_menu(self._value_edit)
            setup_lineedit_context_menu(self._value_edit2)

            self._outer.addLayout(line2)
            self._op_combo.currentIndexChanged.connect(lambda _idx: self._on_op_changed())
            self._op_combo.currentIndexChanged.connect(lambda _idx: self._notify_changed())
            self._value_edit.textChanged.connect(lambda _t: self._notify_changed())
            self._value_edit2.textChanged.connect(lambda _t: self._notify_changed())
            self._value_edit.returnPressed.connect(lambda: self._search_cb() if self._search_cb else None)
            self._value_edit2.returnPressed.connect(lambda: self._search_cb() if self._search_cb else None)
            self._populate_ops()

    def _add_subfield(self, connector: str = None):
        sf = _SubField(self._field, connector=connector, parent=self)
        sf.retranslate()
        if self._theme is not None:
            sf.apply_theme(self._theme, self._font)
        self._subfields.append(sf)
        self._subfields_container.addWidget(sf)
        sf._btn_and.clicked.connect(lambda: self._on_add('and'))
        sf._btn_or.clicked.connect(lambda: self._on_add('or'))
        sf._btn_not.clicked.connect(lambda: self._on_add('not'))
        sf._btn_del.clicked.connect(self._on_del)
        if sf._is_combo:
            sf._edit.currentTextChanged.connect(lambda _t: self._notify_changed())
        else:
            sf._edit.textChanged.connect(lambda _t: self._notify_changed())
            sf._edit.returnPressed.connect(lambda: self._search_cb() if self._search_cb else None)
        self._update_del_btn()
        if connector is not None:
            def _give_focus(edit=sf._edit):
                edit.setFocus()
                scroll = self._scroll_area
                if scroll is not None:
                    scroll.ensureWidgetVisible(edit)
            QTimer.singleShot(50, _give_focus)

    def _on_add(self, connector: str):
        # Seul le dernier sous-champ déclenche l'ajout
        last = self._subfields[-1]
        if not last.value():
            return
        # Désactiver ET/OU/✕ sur l'avant-dernier (devenu intermédiaire)
        self._add_subfield(connector=connector)
        self._update_last_buttons()

    def _on_del(self):
        if len(self._subfields) <= 1:
            return
        sf = self._subfields.pop()
        self._subfields_container.removeWidget(sf)
        sf.deleteLater()
        self._update_last_buttons()
        self._update_del_btn()

    def _update_last_buttons(self):
        for i, sf in enumerate(self._subfields):
            is_last = (i == len(self._subfields) - 1)
            sf._btn_and.setVisible(is_last)
            sf._btn_or.setVisible(is_last)
            sf._btn_not.setVisible(is_last)
            sf._btn_del.setVisible(is_last)

    def _update_del_btn(self):
        if not self._subfields:
            return
        last = self._subfields[-1]
        last._btn_del.setEnabled(len(self._subfields) > 1)

    # ── Champ 'media_type' (combo répétable relié par OU) ─────────────────────

    def _add_mt_subfield(self):
        sf = _MediaTypeSubField(parent=self)
        sf.retranslate()
        if self._theme is not None:
            sf.apply_theme(self._theme, self._font)
        self._mt_subfields.append(sf)
        self._mt_container.addWidget(sf)
        sf._btn_or.clicked.connect(self._on_mt_add)
        sf._btn_del.clicked.connect(lambda: self._on_mt_del(sf))
        sf._combo.currentIndexChanged.connect(lambda _idx: self._notify_changed())
        self._update_mt_del_btns()

    def _on_mt_add(self):
        self._add_mt_subfield()

    def _on_mt_del(self, sf):
        if len(self._mt_subfields) <= 1:
            return
        self._mt_subfields.remove(sf)
        self._mt_container.removeWidget(sf)
        sf.deleteLater()
        self._update_mt_del_btns()
        self._notify_changed()

    def _update_mt_del_btns(self):
        many = len(self._mt_subfields) > 1
        for sf in self._mt_subfields:
            sf._btn_del.setEnabled(many)

    # ── Champs non-texte (opérateur + valeur) ─────────────────────────────────

    def _populate_ops(self):
        if self._op_combo is None:
            return
        cur = self._op_combo.currentData()
        self._op_combo.blockSignals(True)
        self._op_combo.clear()
        for i18n_key, op_id in _ops_for_field(self._field):
            self._op_combo.addItem(_(i18n_key), op_id)
        idx = next((i for i in range(self._op_combo.count())
                    if self._op_combo.itemData(i) == cur), 0)
        self._op_combo.setCurrentIndex(idx)
        self._op_combo.blockSignals(False)
        self._on_op_changed()

    def _on_op_changed(self):
        if self._op_combo is None:
            return
        op = self._op_combo.currentData()
        show_val = (self._field not in _BOOL_FIELDS and self._field not in _ENUM_FIELDS
                    and op not in ('empty', 'not_empty'))
        is_between = op == 'between'
        self._value_edit.setVisible(show_val)
        self._and_label.setVisible(show_val and is_between)
        self._value_edit2.setVisible(show_val and is_between)
        self._and_label.setText(_('library.search_link_and').lower())

    # ── Interface publique ─────────────────────────────────────────────────────

    def set_changed_callback(self, cb):
        self._changed_cb = cb

    def set_search_callback(self, cb):
        self._search_cb = cb

    def set_scroll_area(self, scroll):
        self._scroll_area = scroll

    def install_home_end_filter(self, filt, scroll):
        """Installe l'event filter Home/End sur tous les widgets de saisie."""
        for sf in self._subfields:
            filt.register(sf._edit, scroll)
            sf._edit.installEventFilter(filt)
        for sf in self._mt_subfields:
            filt.register(sf._combo, scroll)
            sf._combo.installEventFilter(filt)
        if self._op_combo:
            filt.register(self._op_combo, scroll)
            self._op_combo.installEventFilter(filt)
        if self._value_edit:
            filt.register(self._value_edit, scroll)
            self._value_edit.installEventFilter(filt)
        if self._value_edit2:
            filt.register(self._value_edit2, scroll)
            self._value_edit2.installEventFilter(filt)

    def set_overlay_tip(self, tip):
        self._overlay_tip = tip
        if self._field in _DATE_FIELDS and self._value_edit is not None:
            tip.track(self._value_edit, _('library.search_date_placeholder'))
            if self._value_edit2 is not None:
                tip.track(self._value_edit2, _('library.search_date_placeholder'))

    def _notify_changed(self):
        cb = getattr(self, '_changed_cb', None)
        if cb:
            cb()

    def has_value(self) -> bool:
        if self._is_media_type:
            return any(sf.op() != 'any' for sf in self._mt_subfields)
        if self._is_text:
            return any(sf.value() for sf in self._subfields)
        op = self._op_combo.currentData() if self._op_combo else 'any'
        if op in ('any',):
            return False
        if op in ('empty', 'not_empty', 'true', 'false', 'cv_old', 'cv_new', 'cv_none',
                  'mt_comics', 'mt_ebooks', 'mt_pdf', 'mt_images', 'mt_video', 'mt_audio',
                  'mt_other'):
            return True
        val = self._value_edit.text().strip() if self._value_edit else ''
        return bool(val)

    def retranslate(self):
        self._label.setText(_(self._i18n_key).upper())
        if self._is_media_type:
            for sf in self._mt_subfields:
                sf.retranslate()
        elif self._is_text:
            for sf in self._subfields:
                sf.retranslate()
        else:
            cur_op = self._op_combo.currentData()
            self._populate_ops()
            idx = next((i for i in range(self._op_combo.count())
                        if self._op_combo.itemData(i) == cur_op), 0)
            self._op_combo.setCurrentIndex(idx)
            self._and_label.setText(_('library.search_link_and').lower())
            if self._field in _DATE_FIELDS:
                tip = getattr(self, '_overlay_tip', None)
                if tip and self._value_edit:
                    tip.set_tracked_html(_('library.search_date_placeholder'), self._value_edit)
                    if self._value_edit2:
                        tip.set_tracked_html(_('library.search_date_placeholder'), self._value_edit2)

    def apply_theme(self, theme, font):
        self._theme = theme
        self._font  = font
        label_font = _get_font(font.pointSize() + 1, bold=True)
        self._label.setFont(label_font)
        self._label.setStyleSheet(f"color: {theme['text']};")
        sep_col = theme.get('separator', '#aaaaaa')
        self._sep.setStyleSheet(
            f"QFrame {{ border: none; border-top: 1px solid {sep_col}; }}"
        )
        if self._is_media_type:
            for sf in self._mt_subfields:
                sf.apply_theme(theme, font)
        elif self._is_text:
            for sf in self._subfields:
                sf.apply_theme(theme, font)
        else:
            combo_ss = _combo_style(theme)
            inp_ss   = _input_style(theme)
            self._op_combo.setStyleSheet(combo_ss)
            self._op_combo.setFont(font)
            self._value_edit.setStyleSheet(inp_ss)
            self._value_edit.setFont(font)
            self._and_label.setFont(font)
            self._and_label.setStyleSheet(f"color: {theme['text']};")
            self._value_edit2.setStyleSheet(inp_ss)
            self._value_edit2.setFont(font)

    def to_criteria(self) -> list[dict]:
        """Retourne une liste de critères (peut être vide)."""
        if self._is_media_type:
            result = []
            for sf in self._mt_subfields:
                op = sf.op()
                if op == 'any':
                    continue
                result.append({'field': self._field, 'op': op,
                                'value': '', 'link': 'or'})
            return result
        if self._is_text:
            result = []
            for i, sf in enumerate(self._subfields):
                val = sf.value()
                if not val:
                    continue
                connector = sf._connector if i > 0 else 'and'
                op = 'not_contains' if connector == 'not' else 'contains'
                link = 'and' if connector == 'not' else connector
                result.append({'field': self._field, 'op': op,
                                'value': val, 'link': link})
            return result
        else:
            op = self._op_combo.currentData() or 'contains'
            if op == 'any':
                return []
            if op == 'between':
                val1 = self._value_edit.text().strip()
                val2 = self._value_edit2.text().strip()
                if not val1 and not val2:
                    return []
                return [{'field': self._field, 'op': op,
                         'value': (val1, val2), 'link': 'and'}]
            val = self._value_edit.text().strip()
            if (op not in ('empty', 'not_empty', 'true', 'false', 'cv_old', 'cv_new', 'cv_none',
                            'mt_comics', 'mt_ebooks', 'mt_pdf', 'mt_images', 'mt_video',
                            'mt_audio', 'mt_other')
                    and not val):
                return []
            # Pour les champs date, = et ≠ utilisent LIKE/NOT LIKE (prefix ISO)
            if self._field in _DATE_FIELDS:
                if op == 'eq':
                    op = 'contains'
                elif op == 'neq':
                    op = 'not_contains'
            return [{'field': self._field, 'op': op, 'value': val, 'link': 'and'}]

    def clear(self):
        if self._is_media_type:
            # Garder une seule sous-ligne réglée sur "aucun"
            while len(self._mt_subfields) > 1:
                self._on_mt_del(self._mt_subfields[-1])
            self._mt_subfields[0]._combo.setCurrentIndex(0)
        elif self._is_text:
            # Garder un seul sous-champ vide
            while len(self._subfields) > 1:
                self._on_del()
            sf = self._subfields[0]
            if sf._is_combo:
                sf._edit.setCurrentIndex(0)
            else:
                sf._edit.clear()
        else:
            self._value_edit.clear()
            self._value_edit2.clear()
            self._op_combo.setCurrentIndex(0)

    def set_op(self, op_id: str):
        """Présélectionne un opérateur par son id (champs non-texte uniquement)."""
        if self._op_combo is None:
            return
        idx = self._op_combo.findData(op_id)
        if idx >= 0:
            self._op_combo.setCurrentIndex(idx)


# ── Fenêtre principale ────────────────────────────────────────────────────────

class LibraryWindow(AppWindowMixin, QWidget):
    """Fenêtre Bibliothèque — non-modale, maximisée par défaut."""

    def __init__(self, parent_panel=None):
        super().__init__(None)
        # Jamais détruite : fenêtre unique, créée au démarrage, masquée à la
        # fermeture (closeEvent) et réaffichée telle quelle (skill library)
        self._setup_window(delete_on_close=False)
        self.setWindowFlags(Qt.Window)
        # Aucune taille minimale fixée à la main : Qt fait suivre à la fenêtre
        # celle qu'exige son contenu, mise à jour à chaque changement (rangées
        # de boutons, bouton Exporter et compteur de résultats affichés,
        # langue, police). Une dimension fixée à la main n'est plus tenue à
        # jour : la fenêtre pourrait devenir plus petite que son contenu, et
        # Qt comprimerait alors les boutons (texte coupé) ou ferait passer
        # leurs rangées sous le tableau.

        self._db = None            # LibraryDB instance
        # Confirmations non modales qui portent sur la base ouverte (suppression,
        # renommage) : fermées dès que la base change (_close_db_dialogs).
        self._db_dialogs = []
        self._rows: list = []      # résultats courants pour l'export (sqlite3.Row)
        self._main_rows: list = [] # cache des sqlite3.Row du tableau complet
        self._filter_active = False  # True si _filter_table est visible
        self._scan_worker = None
        self._scan_last_event = None
        self._scan_lang_handler = None
        # Lien Annuler du scan, et annulation demandée (_cancel_scan)
        self._scan_cancel_holder = [None]
        self._scan_cancelling = False
        # « Vérifier les extensions » : worker, texte rouge, dernière
        # progression (faits, total) et traduction branchée
        self._check_worker = None
        self._check_overlay_holder = None
        self._check_cancel_holder = None
        self._check_cancelling = False
        self._check_progress = None
        self._check_lang_handler = None
        self._load_worker = None
        self._convert_worker = None     # conversion en cours, de sa lecture à son écriture
        self._batch_chain_running = False   # lots lancés par « Convertir en CBZ » (_convert_by_batches, _convert_single_by_batch)
        self._convert_percent = None    # avancement de sa lecture (None : pas de lecture)
        self._comicinfo_editor = None   # éditeur ComicInfo.xml : un seul à la fois
        self._file_worker = None        # écriture en cours (_run_file_task)
        self._file_on_finished = None
        self._file_tasks = []           # écritures en attente, une à la fois
        self._file_overlay_holder = [None]
        self._load_overlay_holder = [None]
        self._load_cancel_holder = [None]
        self._load_cancelled = False
        self._load_pending_filepath = None
        self._preview_worker = None
        # Process de lecture des couvertures PDF (pdf_probe), lancé au premier
        self._preview_probe = None
        self._preview_pixmap = None
        self._parent_panel = parent_panel
        # Panneau dont le menu Bibliothèque a lancé la dernière action (_dialog_anchor)
        self._menu_panel = None
        self._field_rows: list[_FieldRow] = []
        self._prewarmed = False   # True = créée en avance, pas encore montrée
        self._visible_cols: list[str] = [c[1] for c in _DEFAULT_COLUMNS]
        self._ignore_section_moved = False  # True pendant les rebuilds programmatiques
        self._empty_text = _('library.cell_not_set')
        self._empty_num  = _('library.cell_not_set_num')

        # Thème, langue ou police changés pendant que la fenêtre était masquée :
        # appliqués à son prochain affichage (_on_language_signal, setVisible)
        self._language_pending = False

        self._build_ui()
        # Toujours branchée, fenêtre masquée comprise : réaffichée à jour
        self._connect_language()
        self._first_show = True
        self.setAcceptDrops(True)

    # ── Cycle de vie ──────────────────────────────────────────────────────────

    def _on_language_signal(self):
        # Masquée (préchauffée ou fermée par la croix), la fenêtre n'est mise à
        # jour qu'à son prochain affichage : ses quelque 570 widgets coûtent plus
        # d'une demi-seconde à chaque changement de thème, de langue ou de police.
        if not self.isVisible():
            self._language_pending = True
            return
        super()._on_language_signal()

    def setVisible(self, visible):
        # getattr : setWindowFlags, au début de __init__, peut déjà passer par ici
        if (visible and getattr(self, "_language_pending", False)
                and not getattr(self, "_prewarmed", False)):
            # Encore masquée : dans showEvent, la fenêtre serait déjà en cours
            # d'affichage, et Windows montrerait un instant l'ancien thème
            self._language_pending = False
            super()._on_language_signal()
        super().setVisible(visible)

    def showEvent(self, event):
        if self._prewarmed:
            event.ignore()
            return
        super().showEvent(event)
        if self._first_show:
            self._first_show = False
            QTimer.singleShot(0, self._on_first_show)
        else:
            QTimer.singleShot(50, self._debug_sizes)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if any(u.toLocalFile().lower().endswith('.mvdb') for u in urls):
                event.acceptProposedAction()
                return
        event.ignore()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        for url in urls:
            path = url.toLocalFile()
            if path.lower().endswith('.mvdb'):
                self._action_open_db(path)
                break

    def _on_first_show(self):
        self.showMaximized()
        QTimer.singleShot(100, self._debug_sizes)

    def _debug_sizes(self):
        w = self.width()
        self._splitter.setSizes([280, 260, w - 280 - 260])

    def closeEvent(self, event):
        # On cache la fenêtre au lieu de la détruire, pour éviter de recréer
        # les 35 widgets à la prochaine ouverture.
        event.ignore()
        self.hide()
        self._prewarmed = True
        # Process de lecture des couvertures PDF : inutile fenêtre cachée
        if self._preview_probe is not None:
            self._preview_probe.shutdown()
            self._preview_probe = None

    # ── Construction UI ───────────────────────────────────────────────────────

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Barre d'outils supérieure (2 lignes) ──────────────────────────
        self._toolbar = QFrame()
        tb_root = QVBoxLayout(self._toolbar)
        tb_root.setContentsMargins(8, 4, 8, 4)
        tb_root.setSpacing(2)

        # ── Ligne 1 : gestion de la DB ────────────────────────────────────
        # Boutons centrés, qui passent à la ligne quand la fenêtre est trop
        # étroite pour eux (libellés longs selon la langue et la police)
        from modules.qt.flow_layout_qt import FlowLayout
        tb_line1 = FlowLayout(spacing=6)

        # Boutons visibles sans DB
        self._btn_new_db      = QPushButton()
        self._btn_open_db     = QPushButton()
        self._btn_recent_dbs  = QPushButton()
        self._btn_new_db.clicked.connect(self._action_new_db)
        self._btn_open_db.clicked.connect(self._action_open_db)
        self._btn_recent_dbs.clicked.connect(self._action_recent_dbs)
        for btn in (self._btn_new_db, self._btn_open_db, self._btn_recent_dbs):
            tb_line1.addWidget(btn)

        # Boutons visibles avec DB
        self._btn_rename_db   = QPushButton()
        self._btn_add_dir     = QPushButton()
        self._btn_edit_master = QPushButton()
        self._btn_scan        = QPushButton()
        self._btn_check_ext   = QPushButton()
        self._btn_open_exp    = QPushButton()
        self._btn_close_db    = QPushButton()
        self._btn_delete_db   = QPushButton()
        self._btn_rename_db.clicked.connect(self._action_rename_db)
        self._btn_add_dir.clicked.connect(self._action_add_directory)
        self._btn_edit_master.clicked.connect(self._action_edit_master)
        self._btn_scan.clicked.connect(self._action_scan)
        self._btn_check_ext.clicked.connect(self._action_check_extensions)
        self._btn_open_exp.clicked.connect(self._action_open_explorer)
        self._btn_close_db.clicked.connect(self._action_close_db)
        self._btn_delete_db.clicked.connect(self._action_delete_db)
        for btn in (self._btn_rename_db, self._btn_add_dir, self._btn_edit_master,
                    self._btn_scan, self._btn_check_ext, self._btn_open_exp,
                    self._btn_close_db, self._btn_delete_db):
            tb_line1.addWidget(btn)

        tb_root.addLayout(tb_line1)

        # ── Ligne 2 : actions sur la sélection ───────────────────────────
        # Deux groupes : les actions, centrées dans la largeur restante et
        # qui passent à la ligne quand elle manque (taille des boutons
        # gardée) ; l'export et le compteur de résultats, collés à droite à
        # la hauteur de la première rangée
        tb_line2 = QHBoxLayout()
        tb_line2.setContentsMargins(0, 0, 0, 0)
        tb_line2.setSpacing(6)
        tb_actions = FlowLayout(spacing=6)

        self._btn_mark_read   = QPushButton()
        self._btn_mark_unread = QPushButton()
        for btn in (self._btn_mark_read, self._btn_mark_unread):
            tb_actions.addWidget(btn)

        self._btn_reset_cols = QPushButton()
        self._btn_reset_cols.clicked.connect(self._action_reset_columns)
        tb_actions.addWidget(self._btn_reset_cols)

        self._btn_fetch_meta = QPushButton()
        self._btn_fetch_meta.clicked.connect(self._on_fetch_meta_button_clicked)
        tb_actions.addWidget(self._btn_fetch_meta)

        self._btn_edit_comicinfo = QPushButton()
        self._btn_edit_comicinfo.clicked.connect(self._action_edit_comicinfo)
        tb_actions.addWidget(self._btn_edit_comicinfo)

        tb_line2.addLayout(tb_actions, 1)

        # Taille naturelle, jamais comprimée quand la fenêtre est étroite
        # (texte qui suit la langue, la police et le nombre de résultats) :
        # ce sont les actions de gauche qui passent à la ligne
        self._btn_export = QPushButton()
        self._btn_export.setVisible(False)
        self._btn_export.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._btn_export.clicked.connect(self._action_export)
        tb_line2.addWidget(self._btn_export, 0, Qt.AlignTop)

        self._result_count_lbl = QLabel()
        self._result_count_lbl.setTextFormat(Qt.PlainText)
        self._result_count_lbl.setVisible(False)
        self._result_count_lbl.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        tb_line2.addWidget(self._result_count_lbl, 0, Qt.AlignTop)

        tb_root.addLayout(tb_line2)

        root.addWidget(self._toolbar)

        # ── Séparateur ────────────────────────────────────────────────────
        self._toolbar_sep = QFrame()
        self._toolbar_sep.setFrameShape(QFrame.HLine)
        root.addWidget(self._toolbar_sep)

        # ── Splitter principal (recherche | tableau) ───────────────────────
        self._splitter = QSplitter(Qt.Horizontal)
        self._splitter.setChildrenCollapsible(False)
        root.addWidget(self._splitter, 1)

        # ── Panneau de recherche (gauche) ──────────────────────────────────
        self._search_panel = QFrame()
        self._search_panel.setObjectName("librarySearchPanel")
        self._search_panel.setMinimumWidth(50)
        self._search_panel.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        sp_layout = QVBoxLayout(self._search_panel)
        sp_layout.setContentsMargins(8, 8, 4, 8)
        sp_layout.setSpacing(8)

        # Boutons recherche / effacer en haut (remplacent le label "Recherche")
        btn_row = QHBoxLayout()
        self._btn_search = QPushButton()
        self._btn_search.clicked.connect(self._do_search)
        self._btn_clear  = QPushButton()
        self._btn_clear.clicked.connect(self._clear_search)
        btn_row.addWidget(self._btn_search)
        btn_row.addWidget(self._btn_clear)
        sp_layout.addLayout(btn_row)

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.HLine)
        sp_layout.addWidget(sep2)

        # Zone scrollable pour les critères
        self._criteria_scroll = _FitScrollArea()
        self._criteria_scroll.setObjectName("libraryCriteriaScroll")
        self._criteria_scroll.setWidgetResizable(True)
        self._criteria_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._criteria_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._criteria_scroll.setFrameShape(QFrame.NoFrame)

        class _HomeEndFilter(QObject):
            """Intercepte Home/End et scrolle le QScrollArea associé au widget source."""
            def __init__(self, parent):
                super().__init__(parent)
                self._widget_to_scroll = {}  # widget → QScrollArea

            def register(self, widget, scroll):
                self._widget_to_scroll[widget] = scroll

            def eventFilter(self, obj, event):
                if event.type() == QEvent.KeyPress:
                    key = event.key()
                    if key in (Qt.Key_Home, Qt.Key_End):
                        scroll = self._widget_to_scroll.get(obj)
                        if scroll:
                            sb = scroll.verticalScrollBar()
                            sb.setValue(sb.minimum() if key == Qt.Key_Home else sb.maximum())
                            return True
                # Molette au survol d'un QComboBox non déroulé : change silencieusement
                # l'opérateur sélectionné au lieu de scroller la liste des critères.
                # On bloque l'événement sur le combo et on scrolle nous-mêmes à la place.
                if event.type() == QEvent.Wheel and isinstance(obj, QComboBox):
                    scroll = self._widget_to_scroll.get(obj)
                    if scroll:
                        sb = scroll.verticalScrollBar()
                        sb.setValue(sb.value() - event.angleDelta().y())
                        return True
                return False

        self._home_end_filter = _HomeEndFilter(self)
        for w in (self._criteria_scroll, self._criteria_scroll.viewport()):
            self._home_end_filter.register(w, self._criteria_scroll)
            w.installEventFilter(self._home_end_filter)

        self._criteria_container = QWidget()
        self._criteria_container.setObjectName("libraryCriteriaContainer")
        self._criteria_layout = QVBoxLayout(self._criteria_container)
        self._criteria_layout.setContentsMargins(0, 0, 6, 0)
        self._criteria_layout.setSpacing(8)
        self._criteria_layout.setAlignment(Qt.AlignTop)

        # Créer une ligne fixe pour chaque champ
        for i18n_key, field in _ALL_FIELDS:
            fr = _FieldRow(i18n_key, field, self._criteria_container)
            fr.set_changed_callback(self._update_search_buttons)
            fr.set_search_callback(self._do_search)
            fr.set_scroll_area(self._criteria_scroll)
            self._field_rows.append(fr)
            self._criteria_layout.addWidget(fr)

        self._criteria_scroll.setWidget(self._criteria_container)
        sp_layout.addWidget(self._criteria_scroll, 1)

        self._splitter.addWidget(self._search_panel)

        # ── Panneau de prévisualisation (centre) ───────────────────────────
        self._preview_panel = QFrame()
        self._preview_panel.setMinimumWidth(50)
        self._preview_panel.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        prev_layout = QVBoxLayout(self._preview_panel)
        prev_layout.setContentsMargins(4, 8, 4, 8)
        prev_layout.setSpacing(4)

        # Couverture
        self._preview_label = _PreviewLabel()
        prev_layout.addWidget(self._preview_label)

        # Infos fichier (chemin, taille, pages) — sous la couverture
        self._preview_path_lbl = QLabel()
        # Lien vers le fichier, chemin échappé
        self._preview_path_lbl.setTextFormat(Qt.RichText)
        self._preview_path_lbl.setWordWrap(True)
        self._preview_path_lbl.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self._preview_path_lbl.setOpenExternalLinks(False)
        self._preview_path_lbl.setTextInteractionFlags(
            Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard | Qt.LinksAccessibleByMouse)
        self._preview_path_lbl.setContextMenuPolicy(Qt.CustomContextMenu)
        self._preview_path_lbl.customContextMenuRequested.connect(lambda pos: self._meta_label_context_menu(self._preview_path_lbl, pos))
        self._preview_path_lbl.linkActivated.connect(self._preview_open_in_explorer)
        self._preview_path_lbl.hide()
        prev_layout.addWidget(self._preview_path_lbl)

        self._preview_size_lbl = QLabel()
        self._preview_size_lbl.setAlignment(Qt.AlignHCenter)
        self._preview_size_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self._preview_size_lbl.setContextMenuPolicy(Qt.CustomContextMenu)
        self._preview_size_lbl.customContextMenuRequested.connect(lambda pos: self._meta_label_context_menu(self._preview_size_lbl, pos))
        self._preview_size_lbl.hide()
        prev_layout.addWidget(self._preview_size_lbl)

        self._preview_pages_lbl = QLabel()
        self._preview_pages_lbl.setAlignment(Qt.AlignHCenter)
        self._preview_pages_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self._preview_pages_lbl.setContextMenuPolicy(Qt.CustomContextMenu)
        self._preview_pages_lbl.customContextMenuRequested.connect(lambda pos: self._meta_label_context_menu(self._preview_pages_lbl, pos))
        self._preview_pages_lbl.hide()
        prev_layout.addWidget(self._preview_pages_lbl)

        self._preview_abs_path: str | None = None  # mémorise le chemin pour l'explorateur

        self._btn_open_mosaic = QPushButton()
        self._btn_open_mosaic.clicked.connect(self._open_in_mosaicview)
        self._btn_open_mosaic.setEnabled(False)
        prev_layout.addWidget(self._btn_open_mosaic)

        self._sep_info = QFrame()
        self._sep_info.setFrameShape(QFrame.HLine)
        prev_layout.addWidget(self._sep_info)

        # Métadonnées scrollables
        self._meta_scroll = _FitScrollArea()
        self._meta_scroll.setWidgetResizable(True)
        self._meta_scroll.setFrameShape(QFrame.NoFrame)
        self._meta_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._meta_content = QWidget()
        self._meta_layout = QVBoxLayout(self._meta_content)
        self._meta_layout.setContentsMargins(4, 4, 4, 4)
        self._meta_layout.setSpacing(0)
        self._meta_layout.setAlignment(Qt.AlignTop)
        self._meta_scroll.setWidget(self._meta_content)
        for w in (self._meta_scroll, self._meta_scroll.viewport()):
            self._home_end_filter.register(w, self._meta_scroll)
            w.installEventFilter(self._home_end_filter)
        prev_layout.addWidget(self._meta_scroll, 1)

        self._splitter.addWidget(self._preview_panel)

        # ── Tableau de résultats (droite) ──────────────────────────────────
        right_panel = self._right_panel = QFrame()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self._no_db_label = QLabel()
        self._no_db_label.setAlignment(Qt.AlignCenter)
        self._no_db_label.setWordWrap(True)
        self._no_db_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        right_layout.addWidget(self._no_db_label, 1)

        from modules.qt.overlay_tooltip_qt import OverlayTooltip
        self._overlay_tip = OverlayTooltip(self)

        self._table = _LibraryTable(0, 0)
        self._table.setAlternatingRowColors(True)
        self._table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self._table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._table.setSortingEnabled(True)
        self._table.horizontalHeader().setSortIndicator(1, Qt.AscendingOrder)
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self._table.horizontalHeader().setStretchLastSection(False)
        self._table.horizontalHeader().setSectionsMovable(True)
        self._table.horizontalHeader().setContextMenuPolicy(Qt.CustomContextMenu)
        self._table.horizontalHeader().customContextMenuRequested.connect(self._on_header_context_menu)
        self._table.horizontalHeader().sectionMoved.connect(self._on_section_moved)
        self._table.horizontalHeader().setMouseTracking(True)
        self._overlay_tip.track(self._btn_export, '')
        self._overlay_tip.track(self._btn_scan, '')
        self._overlay_tip.track(self._btn_check_ext, '')
        self._table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._table.verticalHeader().setDefaultSectionSize(22)
        self._table.verticalHeader().setVisible(False)
        self._table.doubleClicked.connect(self._on_double_click)
        self._table.enter_pressed.connect(self._open_in_mosaicview)
        self._table.setContextMenuPolicy(Qt.CustomContextMenu)
        self._table.customContextMenuRequested.connect(self._on_context_menu)
        self._table.itemSelectionChanged.connect(self._on_selection_changed)
        self._table.setDragEnabled(False)
        self._table._get_abs_path = lambda row_id: self._db.get_absolute_path(row_id) if self._db else None
        right_layout.addWidget(self._table)

        # Tableau filtré — même config, masqué par défaut
        self._filter_table = _LibraryTable(0, 0)
        self._filter_table.setAlternatingRowColors(True)
        self._filter_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self._filter_table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self._filter_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self._filter_table.setSortingEnabled(True)
        self._filter_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self._filter_table.horizontalHeader().setStretchLastSection(False)
        self._filter_table.horizontalHeader().setSectionsMovable(True)
        self._filter_table.horizontalHeader().setContextMenuPolicy(Qt.CustomContextMenu)
        self._filter_table.horizontalHeader().customContextMenuRequested.connect(self._on_header_context_menu)
        self._filter_table.horizontalHeader().setMouseTracking(True)
        self._filter_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self._filter_table.verticalHeader().setDefaultSectionSize(22)
        self._filter_table.verticalHeader().setVisible(False)
        self._filter_table.doubleClicked.connect(self._on_double_click)
        self._filter_table.enter_pressed.connect(self._open_in_mosaicview)
        self._filter_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self._filter_table.customContextMenuRequested.connect(self._on_context_menu)
        self._filter_table.itemSelectionChanged.connect(self._on_selection_changed)
        self._filter_table.setDragEnabled(False)
        self._filter_table._get_abs_path = lambda row_id: self._db.get_absolute_path(row_id) if self._db else None
        self._filter_table.setVisible(False)
        right_layout.addWidget(self._filter_table)

        _empty_delegate = _EmptyDelegate(
            lambda: self._empty_text,
            lambda: self._empty_num,
        )
        self._table.setItemDelegate(_empty_delegate)
        self._filter_table.setItemDelegate(_empty_delegate)
        self._empty_delegate = _empty_delegate  # anti-GC

        from modules.qt.overlay_tooltip_qt import _CellTooltipFilter, _FixedTooltipFilter
        _cell_tip_filter = _CellTooltipFilter(self._overlay_tip, self)
        self._table.viewport().setMouseTracking(True)
        self._filter_table.viewport().setMouseTracking(True)
        self._table.viewport().installEventFilter(_cell_tip_filter)
        self._filter_table.viewport().installEventFilter(_cell_tip_filter)
        self._cell_tip_filter = _cell_tip_filter  # anti-GC

        self._header_tip_filter = _FixedTooltipFilter(self._overlay_tip, '')
        self._table.horizontalHeader().viewport().setMouseTracking(True)
        self._table.horizontalHeader().viewport().installEventFilter(self._header_tip_filter)
        self._btn_export_tip_filter = _FixedTooltipFilter(self._overlay_tip, '')
        self._overlay_tip.track(self._btn_export, '')

        for fr in self._field_rows:
            fr.set_overlay_tip(self._overlay_tip)
            fr.install_home_end_filter(self._home_end_filter, self._criteria_scroll)

        self._rebuild_columns()
        self._splitter.addWidget(right_panel)

        # Boutons toolbar
        self._btn_mark_read.clicked.connect(lambda: self._set_read(True))
        self._btn_mark_unread.clicked.connect(lambda: self._set_read(False))

    @property
    def _active_table(self):
        return self._filter_table if self._filter_active else self._table

    # ── Menu Base de données (appelé depuis menubar) ───────────────────────

    def build_db_menu(self, parent_menu, panel=None):
        """Ajoute à parent_menu les actions de gestion de la DB, à la suite de
        ses entrées existantes (ne le vide pas : c'est à l'appelant de le faire).
        panel : panneau dont le menu est ouvert, sur lequel se centrent les
        fenêtres de ces actions quand la Bibliothèque est masquée."""
        theme = get_current_theme()

        actions = [
            ('library.db_new',          self._action_new_db),
            ('library.db_open',         self._menu_open_db),
            ('library.db_close',       self._action_close_db),
            None,
            ('library.db_rename',       self._action_rename_db),
            ('library.db_add_directory',self._action_add_directory),
            ('library.db_edit_master',  self._action_edit_master),
            None,
            ('library.db_scan',         self._menu_scan),
            ('library.db_open_explorer',self._action_open_explorer),
            None,
            ('library.db_delete',       self._action_delete_db),
        ]
        for item in actions:
            if item is None:
                parent_menu.addSeparator()
            else:
                key, cb = item
                act = QAction(_(key), parent_menu)
                act.triggered.connect(
                    lambda checked=False, cb=cb: self._run_menu_action(cb, panel))
                db_required = key not in ('library.db_new', 'library.db_open')
                if (db_required and self._db is None) or (self._is_loading() and key != 'library.db_open'):
                    act.setEnabled(False)
                parent_menu.addAction(act)

    def _run_menu_action(self, action, panel):
        if panel is not None:
            self._menu_panel = panel
        action()

    def _dialog_anchor(self):
        """Widget sur lequel centrer une fenêtre de la Bibliothèque : elle-même
        si elle est affichée ; masquée (préchauffée, fermée par la croix), elle
        garde une géométrie sans rapport avec l'écran, et la fenêtre se centre
        sur le panneau dont le menu a lancé l'action, ou à défaut celui
        qu'elle cible."""
        if self.isVisible():
            return self
        from shiboken6 import isValid
        for panel in (self._menu_panel, self._parent_panel):
            # Panneau 2 détruit à la fermeture du double panneau
            if panel is not None and isValid(panel):
                return panel
        return self

    def _show_dialog(self, dlg):
        """Affiche une fenêtre de la Bibliothèque, centrée par _dialog_anchor."""
        dlg.set_center_widget(self._dialog_anchor())
        dlg.show_nonmodal()

    # Depuis un menu, la fenêtre peut être cachée (préchauffage, fermeture par
    # la croix) : sans l'afficher, le label de progression se dessine dans une
    # fenêtre invisible. L'action part au tick suivant l'affichage pour que le
    # label soit positionné sur la géométrie de la fenêtre affichée.

    def _menu_open_db(self):
        # Fenêtre affichée seulement une fois le fichier choisi.
        def _on_chosen(filepath):
            open_library_window()
            QTimer.singleShot(0, lambda p=filepath: self._action_open_db(p))

        self._pick_db_file(_on_chosen)

    def _menu_scan(self):
        open_library_window()
        QTimer.singleShot(0, self._action_scan)

    # ── Recherche ──────────────────────────────────────────────────────────

    def _clear_search(self):
        for fr in self._field_rows:
            fr.clear()
        self._do_search()

    def _update_search_buttons(self):
        has = any(fr.has_value() for fr in self._field_rows)
        self._btn_search.setEnabled(has)
        self._btn_clear.setEnabled(has)

    def _do_search(self):
        if not self._db:
            return
        criteria = [c for fr in self._field_rows for c in fr.to_criteria()]
        try:
            # Mémoriser la sélection courante avant de changer de tableau
            cur = self._active_table.currentItem()
            cur_row_id = cur.data(Qt.UserRole) if cur else None
            cur_col    = self._active_table.currentColumn() if cur else 0

            if criteria:
                self._db.reopen()
                self._rows = self._db.search(criteria)
                self._populate_filter_table(self._rows)
                # Bloquer les signaux pendant le changement de visibilité
                self._filter_table.blockSignals(True)
                self._table.blockSignals(True)
                self._table.setVisible(False)
                self._filter_table.setVisible(True)
                self._filter_active = True
                self._table.blockSignals(False)
                self._filter_table.blockSignals(False)
                # Restaurer la sélection dans _filter_table si la ligne y existe
                if cur_row_id is not None:
                    self._restore_cell(cur_row_id, cur_col)
            else:
                # Mémoriser la sélection du tableau filtré avant de le masquer
                filter_cur = self._filter_table.currentItem()
                filter_row_id = filter_cur.data(Qt.UserRole) if filter_cur else None
                filter_col    = self._filter_table.currentColumn() if filter_cur else 0
                # Bloquer les signaux pendant le changement de visibilité
                self._filter_table.blockSignals(True)
                self._table.blockSignals(True)
                self._filter_table.setVisible(False)
                self._filter_table.setRowCount(0)
                self._filter_active = False
                if self._table.rowCount() == 0:
                    self._table.blockSignals(False)
                    self._filter_table.blockSignals(False)
                    # tableau principal vide (premier chargement ou après scan) — on recharge
                    self._db.reopen()
                    self._main_rows = self._db.search([])
                    self._rows = self._main_rows
                    self._populate_table(self._rows)
                else:
                    # tableau principal déjà construit — affichage instantané
                    self._rows = self._main_rows
                    self._table.setVisible(True)
                    self._table.blockSignals(False)
                    self._filter_table.blockSignals(False)
                    self._set_result_count(self._rows)
                    self._btn_export.setVisible(len(self._rows) > 0)
                    self._no_db_label.setVisible(False)
                    # Restaurer dans _table la sélection du tableau filtré, sinon celle d'avant
                    row_to_restore = filter_row_id if filter_row_id is not None else cur_row_id
                    if row_to_restore is not None:
                        self._restore_cell(row_to_restore, filter_col if filter_row_id is not None else cur_col)
                    else:
                        self._on_selection_changed()
        except Exception as e:
            self._show_error(str(e))

    # Largeurs par défaut par champ
    _COL_WIDTHS = {
        'is_read': 35, 'series': 200, 'title': 200, 'volume': 55,
        'number': 55, 'writer': 180, 'penciller': 180, 'inker': 180,
        'colorist': 180, 'letterer': 180, 'cover_artist': 180,
        'editor': 150, 'publisher': 150, 'imprint': 150, 'genre': 150,
        'characters': 180, 'teams': 150, 'locations': 150,
        'story_arc': 180, 'story_arc_number': 120, 'series_group': 150,
        'count': 100, 'alternate_series': 180, 'alternate_number': 100,
        'alternate_count': 100, 'series_complete': 100, 'translator': 150,
        'tags': 180, 'scan_information': 200, 'community_rating': 100,
        'review': 250, 'gtin': 120,
        'year': 55, 'month': 55, 'day': 55,
        'page_count': 55, 'file_size': 80, 'filename': 250,
        'file_extension': 65, 'language_iso': 80, 'format': 100, 'age_rating': 100,
        'black_and_white': 80, 'manga': 80, 'has_comicinfo': 180,
        'can_have_comicinfo': 200, 'summary': 300, 'web': 250, 'notes': 250,
        'relative_path': 300, 'file_modified_at': 140, 'indexed_at': 140,
    }

    def _rebuild_columns(self):
        """Reconstruit les colonnes des deux tableaux selon _visible_cols (ordre respecté)."""
        self._ignore_section_moved = True
        try:
            key_map = {f: k for k, f in _ALL_COLUMNS}
            visible = [(key_map[f], f) for f in self._visible_cols if f in key_map]
            labels = [_wt(k) for k, _f in visible]
            sort_col = next((i for i, (_k, f) in enumerate(visible) if f == 'series'), 0)
            for tbl in (self._table, self._filter_table):
                tbl.setColumnCount(len(visible))
                tbl.setHorizontalHeaderLabels(labels)
                tbl.horizontalHeader().setSortIndicator(sort_col, Qt.AscendingOrder)
                for i, (_k, field) in enumerate(visible):
                    tbl.setColumnWidth(i, self._COL_WIDTHS.get(field, 120))
        finally:
            self._ignore_section_moved = False

    def _on_header_context_menu(self, pos):
        menu = QMenu(self)
        theme = get_current_theme()
        sep = theme.get("separator", "#aaaaaa")
        bg  = theme.get("toolbar_bg", theme["bg"])
        fg  = theme["text"]
        _font = _get_font()
        menu.setFont(_font)
        menu.setStyleSheet(
            f"QMenu {{ background: {bg}; color: {fg}; border: 1px solid {sep}; }} "
            f"QMenu::item:selected {{ background: {sep}; }}"
        )
        checkbox_ss = (
            f"QCheckBox {{ color: {fg}; background: transparent; padding: 3px 6px; }} "
            f"QCheckBox:hover {{ background: {sep}; }}"
        )

        # Grille à 2 colonnes (coupe à la moitié du nombre d'entrées) pour éviter
        # un menu trop haut, plutôt que le rendu natif Qt en colonnes (qui tronque
        # des entrées quand on limite sa hauteur).
        grid_widget = QWidget(menu)
        grid = QGridLayout(grid_widget)
        grid.setContentsMargins(4, 4, 4, 4)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(0)
        half = (len(_ALL_COLUMNS) + 1) // 2
        for i, (i18n_key, field) in enumerate(_ALL_COLUMNS):
            cb = QCheckBox(_(i18n_key), grid_widget)
            cb.setFont(_font)
            cb.setStyleSheet(checkbox_ss)
            cb.setChecked(field in self._visible_cols)
            cb.toggled.connect(lambda _checked, f=field: self._toggle_column(f))
            col = i // half
            row = i % half
            grid.addWidget(cb, row, col)
        grid_action = QWidgetAction(menu)
        grid_action.setDefaultWidget(grid_widget)
        menu.addAction(grid_action)

        menu.addSeparator()
        act_reset = QAction(_('library.reset_columns'), menu)
        act_reset.triggered.connect(self._action_reset_columns)
        menu.addAction(act_reset)
        sender_header = self.sender()
        menu.exec(sender_header.mapToGlobal(pos) if sender_header else self._table.horizontalHeader().mapToGlobal(pos))
        menu.deleteLater()

    def _toggle_column(self, field: str):
        if field in self._visible_cols:
            if len(self._visible_cols) > 1:
                self._visible_cols.remove(field)
        else:
            # Insérer dans l'ordre de _ALL_COLUMNS
            all_fields = [f for _k, f in _ALL_COLUMNS]
            idx = all_fields.index(field)
            insert_at = 0
            for i, f in enumerate(self._visible_cols):
                if all_fields.index(f) < idx:
                    insert_at = i + 1
            self._visible_cols.insert(insert_at, field)
        self._rebuild_columns()
        if self._filter_active:
            self._populate_filter_table(self._rows)
        else:
            self._populate_table(self._rows)
        self._save_columns_config()

    def _on_section_moved(self, logical: int, old_visual: int, new_visual: int):
        """Synchronise _visible_cols avec l'ordre visuel après un déplacement de colonne."""
        if self._ignore_section_moved:
            return
        tbl = self._active_table
        header = tbl.horizontalHeader()
        count = tbl.columnCount()
        # Reconstruit _visible_cols dans l'ordre visuel courant
        # en lisant le champ (field) associé à chaque index logique via _label_to_field
        label_to_field = {_(k): f for k, f in _ALL_COLUMNS}
        new_order = []
        for vi in range(count):
            li = header.logicalIndex(vi)
            item = tbl.horizontalHeaderItem(li)
            if item:
                field = label_to_field.get(item.text())
                if field:
                    new_order.append(field)
        if len(new_order) == count:
            self._visible_cols = new_order
        self._save_columns_config()

    def _action_reset_columns(self):
        self._visible_cols = [c[1] for c in _DEFAULT_COLUMNS]
        self._ignore_section_moved = True
        self._table.horizontalHeader().reset()
        self._ignore_section_moved = False
        self._rebuild_columns()
        if self._filter_active:
            self._populate_filter_table(self._rows)
        else:
            self._populate_table(self._rows)
        self._save_columns_config()

    def _save_columns_config(self):
        if self._db:
            try:
                self._db.set_columns_config(self._visible_cols)
            except Exception:
                pass  # sans conséquence : seul le choix des colonnes n'est pas mémorisé

    def _load_columns_config(self):
        """Charge la config colonnes depuis la DB. Retourne True si config chargée."""
        if not self._db:
            return False
        try:
            cfg = self._db.get_columns_config()
        except Exception:
            return False
        if not cfg:
            return False
        valid = {f for _k, f in _ALL_COLUMNS}
        filtered = [f for f in cfg if f in valid]
        if filtered:
            self._visible_cols = filtered
            return True
        return False

    def _make_cell_item(self, col: str, val, row_id) -> '_TableItem':
        """Crée un QTableWidgetItem avec affichage spécial si valeur vide."""
        from PySide6.QtGui import QColor, QFont
        if col == 'is_read':
            item = _TableItem('1' if val else '')
            if val:
                item.setForeground(QColor('#2e8b2e'))
                item.setText('✓')
                item.setTextAlignment(Qt.AlignCenter)
            item.setData(Qt.UserRole, row_id)
            return item
        sort_val = None
        if col in _NUM_FIELDS and val not in (None, ''):
            try:
                sort_val = float(val)
            except (TypeError, ValueError):
                sort_val = None
        size_bytes = None
        if col == 'file_size' and val:
            from modules.qt.utils import format_file_size
            size_bytes = int(val)
            val = format_file_size(size_bytes)
        if col == 'relative_path' and val:
            master = self._db.get_master_dir() if self._db else None
            abs_path = os.path.normpath(os.path.join(master, val)) if master else val
            val = os.path.dirname(abs_path)
        str_val = str(val) if val not in (None, '', 0) or col not in (_EMPTY_TEXT_COLS | _EMPTY_NUM_COLS) else ''
        if not str_val and col in _EMPTY_TEXT_COLS:
            item = _TableItem('')
            item.setData(_EMPTY_ROLE, 'text')
        elif not str_val and col in _EMPTY_NUM_COLS:
            item = _TableItem('')
            item.setData(_EMPTY_ROLE, 'num')
        else:
            item = _TableItem(str_val)
            if size_bytes is not None:
                # Réécrite à l'affichage dans la langue du moment (_EmptyDelegate)
                item.setData(_FILE_SIZE_ROLE, size_bytes)
        if sort_val is not None:
            item.setData(_SORT_VALUE_ROLE, sort_val)
        item.setData(Qt.UserRole, row_id)
        return item

    def _set_result_count(self, rows):
        from modules.qt.utils import format_file_size
        count = len(rows)
        total_size = sum(r['file_size'] for r in rows if r['file_size'])
        size_str = format_file_size(total_size) if total_size else ''
        if size_str:
            text = f"{_('library.search_results_count', count=count)}  ({size_str})"
        else:
            text = _('library.search_results_count', count=count)
        self._result_count_lbl.setText(text)
        self._result_count_lbl.setVisible(True)

    def _populate_table(self, rows, overlay_holder=None):
        from modules.qt.canvas_overlay_qt import show_canvas_text as _show_ct
        self._ignore_section_moved = True
        header = self._table.horizontalHeader()
        self._table.setSortingEnabled(False)
        self._table.setRowCount(0)
        self._table.setRowCount(len(rows))
        key_map = {f: k for k, f in _ALL_COLUMNS}
        visible = [(key_map[f], f) for f in self._visible_cols if f in key_map]
        total = len(rows)
        for r, row in enumerate(rows):
            for c, (_k, col) in enumerate(visible):
                val = row[col] if col in row.keys() else None
                self._table.setItem(r, c, self._make_cell_item(col, val, row['id']))
            if overlay_holder and total > 0 and r % max(1, total // 100) == 0:
                pct = int(r * 100 / total)
                _show_ct(self._right_panel, _('library.loading', percent=pct), overlay_holder)
                QApplication.processEvents()
        self._table.setSortingEnabled(True)
        self._ignore_section_moved = False
        count = len(rows)
        self._set_result_count(rows)
        self._btn_export.setVisible(count > 0)
        self._no_db_label.setVisible(False)
        self._table.setVisible(True)

    def _populate_filter_table(self, rows):
        key_map = {f: k for k, f in _ALL_COLUMNS}
        visible = [(key_map[f], f) for f in self._visible_cols if f in key_map]
        self._filter_table.setSortingEnabled(False)
        self._filter_table.setColumnCount(len(visible))
        self._filter_table.setHorizontalHeaderLabels([_wt(k) for k, _f in visible])
        self._filter_table.setRowCount(0)
        self._filter_table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, (_k, col) in enumerate(visible):
                val = row[col] if col in row.keys() else None
                self._filter_table.setItem(r, c, self._make_cell_item(col, val, row['id']))
        self._filter_table.setSortingEnabled(True)
        count = len(rows)
        self._set_result_count(rows)
        self._btn_export.setVisible(count > 0)
        self._no_db_label.setVisible(False)

    # ── Actions tableau ────────────────────────────────────────────────────

    def _selected_ids(self) -> list[int]:
        seen = set()
        ids  = []
        for item in self._active_table.selectedItems():
            row_id = item.data(Qt.UserRole)
            if row_id not in seen:
                seen.add(row_id)
                ids.append(row_id)
        return ids

    def _set_read(self, is_read: bool):
        if not self._db:
            return
        ids = self._selected_ids()
        if not ids:
            return
        cur = self._active_table.currentItem()
        cur_row_id = cur.data(Qt.UserRole) if cur else None
        cur_col    = self._active_table.currentColumn() if cur else None
        try:
            self._db.set_read(ids, is_read)
            # Mettre à jour la colonne is_read dans _main_rows et les deux tableaux
            ids_set = set(ids)
            key_map = {f: k for k, f in _ALL_COLUMNS}
            visible = [(key_map[f], f) for f in self._visible_cols if f in key_map]
            read_col = next((c for c, (_k, f) in enumerate(visible) if f == 'is_read'), None)
            # Mettre à jour les items is_read dans les deux tableaux
            if read_col is not None:
                val = 1 if is_read else 0
                for tbl in (self._table, self._filter_table):
                    for r in range(tbl.rowCount()):
                        item0 = tbl.item(r, 0)
                        if item0 and item0.data(Qt.UserRole) in ids_set:
                            tbl.setItem(r, read_col,
                                self._make_cell_item('is_read', val, item0.data(Qt.UserRole)))
            if cur_row_id is not None:
                self._restore_cell(cur_row_id, cur_col)
        except Exception as e:
            self._show_error(str(e))

    def _restore_cell(self, row_id, col_idx):
        tbl = self._active_table
        for r in range(tbl.rowCount()):
            item = tbl.item(r, 0)
            if item and item.data(Qt.UserRole) == row_id:
                target = tbl.item(r, col_idx if col_idx is not None else 0)
                if target:
                    tbl.setSelectionBehavior(QAbstractItemView.SelectItems)
                    tbl.setCurrentItem(target)
                    tbl.setSelectionBehavior(QAbstractItemView.SelectRows)
                    tbl.scrollToItem(target)
                return

    def _on_selection_changed(self):
        ids = self._selected_ids()
        if len(ids) == 1:
            row = next((r for r in self._rows if r['id'] == ids[0]), None)
            self._start_preview_worker(ids[0], row)
            self._populate_meta(row)
        else:
            self._clear_preview()
        if hasattr(self, '_btn_edit_comicinfo'):
            self._update_file_commands()
        self._update_fetch_meta_button()

    def _clear_preview(self):
        """Vide le panneau d'aperçu (couverture, chemin et taille, métadonnées)
        et arrête un aperçu en cours : aucune sélection, ou base fermée ou
        remplacée — l'aperçu d'un comic de l'ancienne base resterait sinon
        affiché à côté du tableau de la nouvelle."""
        self._cancel_preview()
        self._preview_label.clear_pixmap()
        self._preview_file_missing = False
        self._update_preview_info(None, None)
        self._populate_meta(None)

    def _cancel_preview(self):
        """Arrête l'aperçu en cours sans l'attendre : la lecture d'une grosse
        archive ou d'un PDF figerait l'interface à chaque changement de
        sélection. Le worker est gardé vivant jusqu'à sa fin (park_qthread) ;
        un résultat déjà en file d'attente est écarté par _on_preview_ready."""
        worker = getattr(self, '_preview_worker', None)
        if worker is None:
            return
        self._preview_worker = None
        worker.cancelled = True
        try:
            worker.ready.disconnect(self._on_preview_ready)
        except (RuntimeError, TypeError):
            pass
        # Couverture d'un PDF encore en lecture : son process est arrêté (la
        # demande renvoie aussitôt None) et l'aperçu suivant en aura un neuf,
        # au lieu d'attendre la fin d'une lecture devenue inutile
        if worker.pdf_probe is not None and worker.isRunning():
            worker.pdf_probe.shutdown()
            if worker.pdf_probe is self._preview_probe:
                self._preview_probe = None
        from modules.qt.utils import park_qthread
        park_qthread(worker)

    def _start_preview_worker(self, comic_id: int, row=None):
        self._cancel_preview()
        if not self._db:
            return
        abs_path = self._db.get_absolute_path(comic_id)
        if not abs_path or not os.path.isfile(abs_path):
            from modules.qt.font_manager_qt import get_current_font
            self._preview_label.show_unavailable(
                _('library.preview_unavailable'),
                font=get_current_font(11),
            )
            self._preview_file_missing = True
            self._update_preview_info(row, None)
            return
        self._preview_file_missing = False
        self._update_preview_info(row, abs_path)
        pw = max(self._preview_panel.width() - 16, 50)
        ph = max(self._preview_panel.height() - 16, 50)
        pdf_probe = None
        if os.path.splitext(abs_path)[1].lower() == '.pdf':
            if self._preview_probe is None:
                from modules.qt.pdf_probe import PdfProbe
                self._preview_probe = PdfProbe()
            pdf_probe = self._preview_probe
        worker = _PreviewWorker(abs_path, pw, ph, pdf_probe)
        self._preview_worker = worker
        worker.ready.connect(self._on_preview_ready, Qt.QueuedConnection)
        worker.start()

    def _on_preview_ready(self, image):
        # Couverture d'un comic précédemment sélectionné : son worker a émis
        # juste avant que _cancel_preview l'arrête, le résultat déjà mis en
        # file d'attente est quand même livré. Elle remplacerait celle du
        # comic sélectionné, ou le message « aperçu indisponible ».
        if self.sender() is not self._preview_worker:
            return
        if image.isNull():
            self._preview_label.clear_pixmap()
        else:
            from PySide6.QtGui import QPixmap
            self._preview_label.set_source_pixmap(QPixmap.fromImage(image))

    def _meta_label_context_menu(self, label: QLabel, pos):
        selected = label.selectedText()
        if not selected:
            return
        theme = get_current_theme()
        sep = theme.get("separator", "#aaaaaa")
        bg  = theme.get("toolbar_bg", theme["bg"])
        fg  = theme["text"]
        font = _get_font(9)
        menu = QMenu(self)
        menu.setFont(font)
        menu.setStyleSheet(
            f"QMenu {{ background: {bg}; color: {fg}; border: 1px solid {sep};"
            f" font-family: '{font.family()}'; font-size: {font.pointSize()}pt; }} "
            f"QMenu::item:selected {{ background: #3399ff; color: #ffffff; }}"
        )
        act_copy = QAction(_('buttons.copy'), menu)
        act_copy.triggered.connect(lambda: QApplication.clipboard().setText(selected))
        menu.addAction(act_copy)
        menu.exec(label.mapToGlobal(pos))
        menu.deleteLater()

    def _preview_open_in_explorer(self, _url):
        if not self._preview_abs_path:
            return
        path = self._preview_abs_path.replace('/', '\\')
        _explorer_select(path)

    def _update_preview_info(self, row, abs_path: str | None):
        """Met à jour chemin / taille / pages sous la couverture. row peut être None."""
        from modules.qt.utils import format_file_size
        theme = get_current_theme()
        link_color = theme.get('link', '#4a9eff')
        fg = theme['text']
        font = _get_font(8)

        self._preview_abs_path = abs_path
        any_visible = False

        if abs_path:
            path_escaped = abs_path.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            self._preview_path_lbl.setText(
                f'<a href="file" style="color:{link_color};">{path_escaped}</a>'
            )
            self._preview_path_lbl.setFont(font)
            self._preview_path_lbl.show()
            any_visible = True
        else:
            self._preview_path_lbl.hide()

        if row is not None:
            size_val = row['file_size'] if 'file_size' in row.keys() else None
            pages_val = row['page_count'] if 'page_count' in row.keys() else None

            if size_val:
                lbl_size = _('library.col_file_size')
                self._preview_size_lbl.setText(
                    f'<span style="color:{fg};">{lbl_size} : {format_file_size(int(size_val))}</span>'
                )
                self._preview_size_lbl.setTextFormat(Qt.RichText)
                self._preview_size_lbl.setFont(font)
                self._preview_size_lbl.show()
                any_visible = True
            else:
                self._preview_size_lbl.hide()

            if pages_val:
                lbl_pages = _('library.col_page_count')
                self._preview_pages_lbl.setText(
                    f'<span style="color:{fg};">{lbl_pages} : {pages_val}</span>'
                )
                self._preview_pages_lbl.setTextFormat(Qt.RichText)
                self._preview_pages_lbl.setFont(font)
                self._preview_pages_lbl.show()
                any_visible = True
            else:
                self._preview_pages_lbl.hide()
        else:
            self._preview_size_lbl.hide()
            self._preview_pages_lbl.hide()

        import os as _os
        self._btn_open_mosaic.setEnabled(bool(abs_path and _os.path.isfile(abs_path)))

    def _populate_meta(self, row):
        # Vider
        while self._meta_layout.count():
            item = self._meta_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        if row is None:
            return

        theme = get_current_theme()
        bg    = theme["bg"]
        fg    = theme["text"]
        font_bold   = _get_font(9)
        font_bold.setBold(True)
        font_normal = _get_font(9)

        # Champs à afficher (même ordre que ComicInfo, sans pages)
        _META_FIELDS = [
            ('series',        'library.col_series'),
            ('title',         'library.col_title'),
            ('number',        'library.col_number'),
            ('volume',        'library.col_volume'),
            ('writer',        'library.col_writer'),
            ('penciller',     'library.col_penciller'),
            ('inker',         'library.col_inker'),
            ('colorist',      'library.col_colorist'),
            ('letterer',      'library.col_letterer'),
            ('cover_artist',  'library.col_cover_artist'),
            ('editor',        'library.col_editor'),
            ('publisher',     'library.col_publisher'),
            ('imprint',       'library.col_imprint'),
            ('genre',         'library.col_genre'),
            ('characters',    'library.col_characters'),
            ('teams',         'library.col_teams'),
            ('locations',     'library.col_locations'),
            ('story_arc',     'library.col_story_arc'),
            ('year',          'library.col_year'),
            ('month',         'library.col_month'),
            ('day',           'library.col_day'),
            ('language_iso',  'library.col_language'),
            ('age_rating',    'library.col_age_rating'),
            ('black_and_white','library.col_black_and_white'),
            ('manga',         'library.col_manga'),
            ('summary',       'library.col_summary'),
        ]

        keys = row.keys() if hasattr(row, 'keys') else []
        has_any = False
        for field, i18n_key in _META_FIELDS:
            val = row[field] if field in keys else None
            if not val or not str(val).strip():
                continue
            has_any = True

            r_widget = QWidget()
            r_lay = QHBoxLayout(r_widget)
            r_lay.setContentsMargins(0, 4, 0, 4)
            r_lay.setSpacing(6)

            lbl = QLabel(f"{_(i18n_key)} :")
            lbl.setFont(font_bold)
            lbl.setAlignment(Qt.AlignTop | Qt.AlignLeft)
            lbl.setFixedWidth(100)
            lbl.setStyleSheet(f"color: {fg};")
            r_lay.addWidget(lbl)

            # Texte brut imposé avant setText : métadonnées d'un fichier
            # externe, qu'un début de balise ferait rendre en HTML (une
            # <img> chargerait alors un chemin local ou réseau à l'affichage)
            txt = QLabel()
            txt.setTextFormat(Qt.PlainText)
            txt.setText(str(val))
            txt.setFont(font_normal)
            txt.setWordWrap(True)
            txt.setAlignment(Qt.AlignTop | Qt.AlignLeft)
            txt.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
            txt.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
            txt.setContextMenuPolicy(Qt.CustomContextMenu)
            txt.customContextMenuRequested.connect(lambda pos, w=txt: self._meta_label_context_menu(w, pos))
            txt.setStyleSheet(f"color: {fg};")
            self._home_end_filter.register(txt, self._meta_scroll)
            txt.installEventFilter(self._home_end_filter)
            r_lay.addWidget(txt, 1)

            self._meta_layout.addWidget(r_widget)

            sep = QFrame()
            sep.setFrameShape(QFrame.HLine)
            sep.setStyleSheet(f"color: {theme.get('separator', '#cccccc')};")
            self._meta_layout.addWidget(sep)

        # Le contenu est étiré à la hauteur visible de la zone (widgetResizable) :
        # sans ce ressort, la place libre serait répartie entre les lignes, dont
        # l'espacement varierait avec le nombre de champs du comic affiché
        self._meta_layout.addStretch(1)

        self._meta_content.setStyleSheet(f"background: {bg};")
        self._meta_scroll.setStyleSheet(f"QScrollArea {{ background: {bg}; border: none; }}")

    def _on_double_click(self, index):
        self._open_in_mosaicview()

    def _on_context_menu(self, pos):
        tbl = self._active_table
        col_idx = tbl.columnAt(pos.x())
        row_idx = tbl.rowAt(pos.y())
        if row_idx < 0 or col_idx < 0:
            return
        clicked_item = tbl.item(row_idx, col_idx)
        if clicked_item is None:
            return

        # Sélectionner uniquement la cellule cliquée (sans changer la sélection de lignes)
        # Ligne déjà dans la sélection (plusieurs fichiers choisis pour une
        # commande, ex. Convertir en CBZ) : seule la cellule courante change,
        # la sélection reste — setCurrentItem la remplacerait par cette cellule
        if tbl.selectionModel().isRowSelected(row_idx, tbl.rootIndex()):
            tbl.selectionModel().setCurrentIndex(tbl.indexFromItem(clicked_item),
                                                 QItemSelectionModel.NoUpdate)
        else:
            tbl.setSelectionBehavior(QAbstractItemView.SelectItems)
            tbl.setCurrentItem(clicked_item)
            tbl.setSelectionBehavior(QAbstractItemView.SelectRows)

        # row_id depuis UserRole de n'importe quel item de cette ligne
        row_id = tbl.item(row_idx, 0).data(Qt.UserRole) if tbl.item(row_idx, 0) else None
        if row_id is None:
            return

        menu = QMenu(self)
        theme = get_current_theme()
        sep = theme.get("separator", "#aaaaaa")
        bg  = theme.get("toolbar_bg", theme["bg"])
        fg  = theme["text"]
        sel = theme.get("selected", "#3399ff")
        _font = _get_font()
        menu.setFont(_font)
        menu.setStyleSheet(
            f"QMenu {{ background: {bg}; color: {fg}; border: 1px solid {sep}; "
            f"font-family: \"{_font.family()}\"; font-size: {_font.pointSize()}pt; }} "
            f"QMenu::item:selected {{ background: #3399ff; color: #ffffff; }}"
        )

        # Copier la cellule
        act_copy = QAction(_('buttons.copy'), menu)
        _copy_done = [False]
        def _do_copy(_checked=False, item=clicked_item):
            QApplication.clipboard().setText(item.text())
            _copy_done[0] = True
        def _flash_if_copied(item=clicked_item, _sel=sel):
            if not _copy_done[0]:
                return
            from PySide6.QtGui import QColor
            orig_bg = item.background()
            orig_fg = item.foreground()
            item.setBackground(QColor(_sel))
            item.setForeground(QColor('#ffffff'))
            QTimer.singleShot(400, lambda: (item.setBackground(orig_bg), item.setForeground(orig_fg)))
        act_copy.triggered.connect(_do_copy)
        menu.aboutToHide.connect(lambda: QTimer.singleShot(0, _flash_if_copied))
        menu.addAction(act_copy)

        # Ouvrir le lien : disponible quelle que soit la colonne cliquée (comme les
        # autres commandes), désactivé si la ligne n'a pas d'URL Web renseignée.
        row = next((r for r in self._rows if r['id'] == row_id), None)
        url = (row['web'] or '').strip() if row else ''
        act_open_link = QAction(_('dialogs.link.open'), menu)
        act_open_link.setEnabled(bool(url))
        if url:
            from modules.qt.utils import open_url
            act_open_link.triggered.connect(lambda _c=False, u=url: open_url(u))
        menu.addAction(act_open_link)

        menu.addSeparator()

        act_read    = QAction(_('library.mark_read'),          menu)
        act_unread  = QAction(_('library.mark_unread'),        menu)
        act_open_mv = QAction(_('library.open_in_mosaicview'), menu)
        act_open_ex = QAction(_('library.open_in_explorer'),   menu)
        act_open_df = QAction(_('library.open_with_default'),  menu)
        act_read.triggered.connect(lambda: self._set_read(True))
        act_unread.triggered.connect(lambda: self._set_read(False))
        act_open_mv.triggered.connect(self._open_in_mosaicview)
        act_open_ex.triggered.connect(self._open_in_explorer)
        act_open_df.triggered.connect(self._open_with_default)
        menu.addAction(act_read)
        menu.addAction(act_unread)
        menu.addSeparator()
        menu.addAction(act_open_mv)
        menu.addAction(act_open_ex)
        menu.addAction(act_open_df)
        if self._parent_panel:
            menu.addSeparator()
            if self._selection_can_check_updates():
                act_fetch = QAction(_('library.check_updates_metadata'), menu)
                act_fetch.triggered.connect(self._action_check_updates_library)
            else:
                act_fetch = QAction(_('library.fetch_metadata'), menu)
                act_fetch.triggered.connect(self._action_fetch_metadata)
            act_fetch.setEnabled(self._can_fetch_metadata())
            menu.addAction(act_fetch)
            act_edit_ci = QAction(_('comicvine.edit_comicinfo'), menu)
            act_edit_ci.setEnabled(self._can_edit_comicinfo())
            act_edit_ci.triggered.connect(self._action_edit_comicinfo)
            menu.addAction(act_edit_ci)
        menu.addSeparator()
        act_convert = QAction(_('library.convert_to_cbz'), menu)
        act_convert.setEnabled(self._can_fetch_metadata() and self._can_convert_selection())
        act_convert.triggered.connect(self._action_convert_to_cbz)
        menu.addAction(act_convert)
        menu.exec(tbl.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def _open_in_mosaicview(self):
        if not self._db:
            return
        ids = self._selected_ids()
        if not ids:
            return
        abs_path = self._db.get_absolute_path(ids[0])
        if not abs_path or not os.path.isfile(abs_path):
            return
        if not self._parent_panel:
            return
        panel = self._parent_panel

        db = self._db

        def _load():
            try:
                panel._load_files([abs_path])
                panel._library_window = self
                # Base d'où vient le fichier : un enregistrement ne réindexe
                # que si cette même base est encore ouverte (_on_file_saved).
                panel._library_db = db
            except Exception as e:
                self._show_error(lambda err=str(e): _('library.open_file_error_message', error=err))

        try:
            panel.raise_()
            panel.activateWindow()
            if panel._state.current_file is not None or bool(panel._state.images_data):
                # La fermeture peut passer par un dialogue de confirmation non
                # modal : le chargement n'est enchaîné qu'une fois le fichier
                # réellement fermé (on_closed), sinon _load_files verrait encore
                # le fichier ouvert et fusionnerait le nouveau dedans. Rien n'est
                # chargé si l'utilisateur annule la fermeture.
                from modules.qt.file_close_qt import close_file
                close_file(panel, state=panel._state, on_closed=_load,
                           **panel._file_close_args())
            else:
                _load()
        except Exception as e:
            self._show_error(lambda err=str(e): _('library.open_file_error_message', error=err))

    def _open_in_explorer(self):
        if not self._db:
            return
        ids = self._selected_ids()
        if not ids:
            return
        abs_path = self._db.get_absolute_path(ids[0])
        if not abs_path:
            return
        _explorer_select(abs_path.replace('/', '\\'))

    def _open_with_default(self):
        if not self._db:
            return
        ids = self._selected_ids()
        if not ids:
            return
        abs_path = self._db.get_absolute_path(ids[0])
        if not abs_path or not os.path.isfile(abs_path):
            return
        try:
            os.startfile(abs_path)
        except Exception as e:
            self._show_error(lambda err=str(e): _('library.open_file_error_message', error=err))

    # ── Actions DB ────────────────────────────────────────────────────────

    def _is_loading(self) -> bool:
        return bool(self._load_worker)

    # ── Écritures dans les fichiers, hors du thread de l'interface ────────────

    def _run_file_task(self, task, on_finished, stop):
        """Exécute task() dans un thread, puis on_finished(résultat, exception)
        sur le thread de l'interface. Une seule écriture à la fois, les suivantes
        attendent leur tour : deux réécritures du même fichier partiraient sinon
        de la même version, et la seconde effacerait la première. stop : Event
        levé à la fermeture de l'application, testé par la tâche."""
        self._file_tasks.append((task, on_finished, stop))
        if self._file_worker is None:
            self._start_next_file_task()

    def _file_task_running(self) -> bool:
        """Une commande qui lit puis réécrit un fichier attend la fin des
        écritures et des conversions, lecture de l'archive comprise : elle
        partirait sinon de la version d'avant."""
        return self._file_worker is not None or self._convert_worker is not None

    def _can_fetch_metadata(self) -> bool:
        """Récupérer, Vérifier et Convertir : ni chargement de la base, ni
        écriture ou conversion en cours."""
        return not self._is_loading() and not self._file_task_running()

    def _can_edit_comicinfo(self) -> bool:
        """Modifier le ComicInfo.xml : de plus, un seul éditeur à la fois."""
        return (self._can_fetch_metadata() and not self._comicinfo_editor_open()
                and self._selection_has_comicinfo())

    def _update_file_commands(self):
        """Grise ou rend les boutons des commandes qui écrivent dans un fichier."""
        self._btn_fetch_meta.setEnabled(self._can_fetch_metadata())
        self._btn_edit_comicinfo.setEnabled(self._can_edit_comicinfo())

    def _refresh_file_text(self):
        """Texte rouge d'après l'état courant, rappelé à chaque changement
        d'étape et de langue : écriture en cours, sinon lecture d'une conversion."""
        from modules.qt.canvas_overlay_qt import show_canvas_text, hide_canvas_text
        if self._file_worker is not None:
            text = _('library.export_saving')
        elif self._convert_percent is not None:
            text = _('labels.converting', percent=self._convert_percent)
        else:
            hide_canvas_text(self._right_panel, self._file_overlay_holder)
            return
        show_canvas_text(self._right_panel, text, self._file_overlay_holder)

    def _start_next_file_task(self):
        task, on_finished, stop = self._file_tasks.pop(0)
        self._file_on_finished = on_finished
        worker = _FileTaskWorker(task, stop)
        self._file_worker = worker
        worker.done.connect(self._on_file_task_done)
        self._refresh_file_text()
        self._update_file_commands()
        worker.start()

    def _on_file_task_done(self, result, error):
        from modules.qt.utils import dispose_qthread
        worker, on_finished = self._file_worker, self._file_on_finished
        self._file_worker = self._file_on_finished = None
        dispose_qthread(worker)
        try:
            on_finished(result, error)
        finally:
            # Même si la suite échoue : l'écriture suivante ne doit jamais
            # rester bloquée, ni le texte de progression affiché
            if self._file_worker is None and self._file_tasks:
                self._start_next_file_task()
            else:
                self._refresh_file_text()
                self._update_file_commands()

    def _action_new_db(self):
        if self._is_loading():
            return
        from modules.qt.library_dialogs import NewDbDialog
        dlg = NewDbDialog(parent=self)
        dlg.accepted.connect(lambda: self._on_new_db_accepted(dlg))
        self._show_dialog(dlg)

    def _on_new_db_accepted(self, dlg, extra_dirs: list = None):
        name, master_dir, save_dir = dlg.result_name, dlg.result_dir, dlg.result_save_dir
        filepath = os.path.join(save_dir, name + '.mvdb')
        # Fenêtre de création non modale : une autre base a pu commencer à se
        # charger depuis son ouverture. Son chargement par lots continuerait
        # sur la base fermée ci-dessous (erreur SQLite), la fenêtre resterait
        # « en chargement » et refuserait de scanner la nouvelle base.
        if self._is_loading():
            self._cancel_db_load()
        self._close_db_dialogs()
        self._stop_scan()
        self._stop_check_extensions()
        self._clear_preview()   # aperçu d'un comic de l'ancienne base
        try:
            from modules.qt.library_db import LibraryDB
            if self._db:
                self._db.close()
            self._db = LibraryDB.create(filepath, master_dir)
            # Comme à l'ouverture : sans cela, une base qui vient d'être créée
            # ne se retrouve qu'en allant chercher son fichier .mvdb
            from modules.qt.recent_dbs import add_to_recent_dbs
            add_to_recent_dbs(filepath)
            for d in (extra_dirs or []):
                self._db.add_directory(d)
            self._rows = []
            self._main_rows = []
            self._filter_active = False
            self._filter_table.setVisible(False)
            self._filter_table.setRowCount(0)
            self._table.setRowCount(0)
            # Nouvelle DB : pas de config sauvegardée, on repart des défauts
            self._visible_cols = [c[1] for c in _DEFAULT_COLUMNS]
            self._rebuild_columns()
            self._retranslate()
            self._action_scan()
        except Exception as e:
            self._show_error(str(e))

    def _pick_db_file(self, on_chosen):
        """Base à ouvrir, demandée par la fenêtre de choix (non modale) :
        on_chosen(chemin) seulement si un fichier a été choisi."""
        ask_open_file(self, 'library.db_filter_title', os.path.expanduser('~'),
                      [file_filter_text('library.db_filter_all', '*.mvdb')],
                      lambda filepath: on_chosen(filepath) if filepath else None,
                      center_on=self._dialog_anchor())

    def _action_open_db(self, filepath: str = None):
        if not filepath:
            # Bouton (clicked passe False) : choix du fichier, puis retour ici
            self._pick_db_file(self._action_open_db)
            return
        if self._load_worker:
            return

        from modules.qt.library_db import LibraryDB
        from modules.qt.canvas_overlay_qt import show_canvas_text as _show_ct
        self._close_db_dialogs()
        self._stop_scan()
        self._stop_check_extensions()
        # Base remplacée : l'aperçu du comic sélectionné dans l'ancienne base
        # ne doit pas rester affiché (_action_close_db ne passe pas par ici).
        self._clear_preview()
        try:
            if self._db:
                self._db.close()
            self._db = LibraryDB.open(filepath)
        except Exception as e:
            self._show_error(str(e))
            return

        from modules.qt.recent_dbs import add_to_recent_dbs
        add_to_recent_dbs(filepath)

        if not self._load_columns_config():
            self._visible_cols = [c[1] for c in _DEFAULT_COLUMNS]
        self._rows = []
        self._main_rows = []
        self._retranslate()
        self._ignore_section_moved = True
        self._table.horizontalHeader().reset()
        self._ignore_section_moved = False
        self._rebuild_columns()
        self._table.setSortingEnabled(False)
        self._table.setVisible(False)
        self._no_db_label.setVisible(False)

        total, cursor = self._db.search_cursor([])
        self._table.setRowCount(total)
        key_map = {f: k for k, f in _ALL_COLUMNS}
        visible = [(key_map[f], f) for f in self._visible_cols if f in key_map]
        self._load_cancel_holder = [None]
        self._load_cancelled = False
        _show_ct(self._right_panel, _('library.loading', percent=0), self._load_overlay_holder)
        from modules.qt.web_import_qt import _show_cancel_item
        _show_cancel_item(
            self._right_panel,
            f"[ {_('buttons.cancel')} ]",
            self._load_cancel_holder,
            self._cancel_db_load,
            self._load_overlay_holder[0],
        )

        # _load_worker utilisé comme guard (pas un QThread ici)
        self._load_worker = True
        self._load_pending_filepath = filepath
        self._update_toolbar_visibility()

        def _load_batch(start=0):
            if self._load_cancelled:
                return
            batch = cursor.fetchmany(500)
            if not batch:
                # Terminé
                self._main_rows = self._rows
                self._table.setSortingEnabled(True)
                self._ignore_section_moved = False
                self._set_result_count(self._rows)
                self._btn_export.setVisible(len(self._rows) > 0)
                self._table.setVisible(True)
                self._load_worker = None
                self._update_toolbar_visibility()
                from modules.qt.canvas_overlay_qt import hide_canvas_text as _hide_ct
                QTimer.singleShot(300, lambda: _hide_ct(self._right_panel, self._load_overlay_holder))
                QTimer.singleShot(300, lambda: _hide_ct(self._right_panel, self._load_cancel_holder))
                return
            for r, row in enumerate(batch):
                real_r = start + r
                for c, (_k, col) in enumerate(visible):
                    val = row[col] if col in row.keys() else None
                    self._table.setItem(real_r, c, self._make_cell_item(col, val, row['id']))
            self._rows.extend(batch)
            inserted = start + len(batch)
            pct = int(inserted * 100 / total) if total > 0 else 100
            _show_ct(self._right_panel, _('library.loading', percent=pct), self._load_overlay_holder)
            _show_cancel_item(
                self._right_panel,
                f"[ {_('buttons.cancel')} ]",
                self._load_cancel_holder,
                self._cancel_db_load,
                self._load_overlay_holder[0],
            )
            QTimer.singleShot(0, lambda: _load_batch(inserted))

        QTimer.singleShot(0, lambda: _load_batch(0))

    def _on_load_error(self, msg: str):
        from modules.qt.canvas_overlay_qt import hide_canvas_text as _hide_ct
        _hide_ct(self._right_panel, self._load_overlay_holder)
        _hide_ct(self._right_panel, self._load_cancel_holder)
        self._no_db_label.setVisible(True)
        self._show_error(msg)

    def _cancel_db_load(self):
        from modules.qt.canvas_overlay_qt import hide_canvas_text as _hide_ct
        self._load_cancelled = True
        self._load_worker = None
        _hide_ct(self._right_panel, self._load_overlay_holder)
        _hide_ct(self._right_panel, self._load_cancel_holder)
        self._table.setVisible(False)
        self._table.setRowCount(0)
        self._rows = []
        self._main_rows = []
        self._set_result_count([])
        self._btn_export.setVisible(False)
        self._no_db_label.setVisible(True)
        self._update_toolbar_visibility()

    def _action_rename_db(self):
        if not self._db or self._is_loading():
            return
        from modules.qt.library_dialogs import RenameDbDialog
        db = self._db
        dlg = RenameDbDialog(db.name, parent=self)
        dlg.accepted.connect(lambda: self._on_rename_accepted(dlg, db))
        self._track_db_dialog(dlg)
        self._show_dialog(dlg)

    def _track_db_dialog(self, dlg):
        """Inscrit une confirmation pour la base ouverte (_close_db_dialogs),
        retirée à sa fermeture : la fenêtre est alors détruite, et la liste
        garderait sinon les fenêtres fermées — et la base qu'elles visent —
        jusqu'au changement de base suivant, la Bibliothèque restant ouverte
        toute la session."""
        self._db_dialogs.append(dlg)
        dlg.finished.connect(
            lambda *_args: self._db_dialogs.remove(dlg) if dlg in self._db_dialogs else None)

    def _close_db_dialogs(self):
        """La base ouverte change (ouverture, création, fermeture, suppression) :
        les confirmations encore affichées pour l'ancienne base sont fermées
        (sans effet, fermer vaut Annuler). Restées ouvertes, leur validation
        serait refusée sans rien montrer (_same_db), et l'utilisateur croirait
        l'ancienne base supprimée ou renommée."""
        dialogs, self._db_dialogs = self._db_dialogs, []
        for dlg in dialogs:
            try:
                dlg.close()
            except RuntimeError:
                pass  # déjà détruite

    def _on_rename_accepted(self, dlg, db):
        # Dialogue non modal : une autre base a pu être ouverte depuis. Le
        # renommage ne vise que la base pour laquelle il a été demandé.
        if not _same_db(self._db, db):
            return
        try:
            self._db.rename(dlg.result_name)
            self._retranslate()
        except Exception as e:
            self._show_error(str(e))

    def _action_add_directory(self):
        if not self._db or self._is_loading():
            return
        db = self._db

        def _on_chosen(folder):
            # Réponse différée : la base ouverte a pu changer pendant le choix
            if folder and self._db is db and not self._is_loading():
                try:
                    db.add_directory(folder)
                except Exception as e:
                    self._show_error(str(e))

        ask_directory(self, 'library.db_add_directory_title', '', _on_chosen,
                      center_on=self._dialog_anchor())

    def _action_edit_master(self):
        if not self._db or self._is_loading():
            return
        db = self._db

        def _on_chosen(folder):
            # Réponse différée : la base ouverte a pu changer pendant le choix
            if folder and self._db is db and not self._is_loading():
                try:
                    db.set_master_dir(folder)
                except Exception as e:
                    self._show_error(str(e))

        ask_directory(self, 'library.db_edit_master_title', db.get_master_dir() or '',
                      _on_chosen, center_on=self._dialog_anchor())

    def _action_scan(self):
        if not self._db or self._is_loading():
            return
        if self._scan_worker and self._scan_worker.isRunning():
            return
        # Jamais en même temps que « Vérifier les extensions », qui écrit
        # aussi dans la base
        if self._check_worker and self._check_worker.isRunning():
            return

        self._scan_overlay_holder = [None]
        self._scan_cancel_holder = [None]
        self._scan_cancelling = False
        # Dernier événement reçu (kind, filename) — None tant qu'aucun n'est
        # arrivé. Rejoué par _redraw_scan_overlay() au changement de langue.
        self._scan_last_event = None
        self._scan_worker = _ScanWorker(self._db.db_path)
        # Texte rouge et lien Annuler (qui vise ce worker)
        self._redraw_scan_overlay()

        from modules.qt.language_signal import language_signal
        self._scan_lang_handler = lambda _: self._redraw_scan_overlay()
        language_signal.changed.connect(self._scan_lang_handler)

        self._scan_worker.progress.connect(self._on_scan_progress)
        self._scan_worker.finished.connect(self._on_scan_finished)
        self._scan_worker.error.connect(self._on_scan_error)
        self._scan_worker.start()

    def _redraw_scan_overlay(self):
        """Texte rouge du scan, suivi du lien Annuler ; après un clic sur
        Annuler, « Annulation en cours... » seul (le scan s'arrête entre deux
        fichiers). Rejoué par la progression et au changement de langue."""
        from modules.qt.canvas_overlay_qt import hide_canvas_text as _hide_ct
        from modules.qt.canvas_overlay_qt import show_canvas_text as _show_ct
        if self._scan_cancelling:
            text = _('library.cancelling')
        elif self._scan_last_event is None:
            text = _('library.scan_progress')
        else:
            kind, fname = self._scan_last_event
            key = {'new': 'library.scan_new', 'updated': 'library.scan_updated',
                   'deleted': 'library.scan_deleted'}[kind]
            text = f"{_('library.scan_progress')}\n{_(key, filename=fname)}"
        _show_ct(self._right_panel, text, self._scan_overlay_holder)
        lbl = self._scan_overlay_holder[0]
        if self._scan_cancelling:
            _hide_ct(self._right_panel, self._scan_cancel_holder)
        else:
            from modules.qt.web_import_qt import _show_cancel_item
            _show_cancel_item(self._right_panel, f"[ {_('buttons.cancel')} ]",
                              self._scan_cancel_holder, self._cancel_scan, anchor_lbl=lbl)
        if lbl:
            lbl.raise_()
            lbl.repaint()

    def _cancel_scan(self):
        """Lien Annuler du scan : arrêt entre deux fichiers. Les fichiers déjà
        indexés restent dans la base, le tableau est mis à jour et un compte
        rendu « Scan interrompu » s'affiche (_on_scan_finished) ; le rescan
        suivant traite les fichiers restants."""
        worker = self._scan_worker
        if worker is None or not worker.isRunning() or self._scan_cancelling:
            return
        self._scan_cancelling = True
        worker.stop()
        self._redraw_scan_overlay()

    def _hide_scan_texts(self):
        """Texte rouge du scan et son lien Annuler retirés (fin, erreur, arrêt)."""
        from modules.qt.canvas_overlay_qt import hide_canvas_text as _hide_ct
        for holder in (getattr(self, '_scan_overlay_holder', None), self._scan_cancel_holder):
            if holder is not None:
                _hide_ct(self._right_panel, holder)

    def _on_scan_progress(self, kind: str, fname: str, pct: int):
        self._scan_last_event = (kind, fname)
        self._redraw_scan_overlay()

    def _disconnect_scan_lang_handler(self):
        if getattr(self, "_scan_lang_handler", None) is not None:
            from modules.qt.language_signal import language_signal
            try:
                language_signal.changed.disconnect(self._scan_lang_handler)
            except RuntimeError:
                pass
            self._scan_lang_handler = None

    def _stop_scan(self, wait: bool = False):
        """Arrête le scan en cours avant que la base qu'il indexe soit fermée,
        remplacée ou supprimée : sinon sa fin (_on_scan_finished) relirait les
        lignes dans la base alors ouverte — base fermée (erreur) ou autre base,
        dont les identifiants recoupent ceux de la base scannée.

        Le worker est détaché (signaux débranchés, overlay masqué) puis parqué
        jusqu'à la fin réelle de son thread (park_qthread : _ScanWorker déclare
        son propre `finished`, qui masque QThread.finished natif). wait=True
        attend en plus cette fin, pour libérer la connexion SQLite du scan avant
        de toucher au fichier .mvdb lui-même (suppression) ; le scan teste
        l'arrêt entre deux fichiers, l'attente est donc brève."""
        worker = self._scan_worker
        self._scan_worker = None
        if worker is None:
            return
        worker.stop()
        import warnings
        for sig in ('progress', 'finished', 'error'):
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore', RuntimeWarning)
                    getattr(worker, sig).disconnect()
            except (RuntimeError, TypeError):
                pass
        self._disconnect_scan_lang_handler()
        self._hide_scan_texts()
        if wait:
            worker.wait()
        from modules.qt.utils import park_qthread
        park_qthread(worker)

    def _on_scan_error(self, msg: str):
        self._disconnect_scan_lang_handler()
        self._hide_scan_texts()
        self._show_error(msg)

    def _on_scan_finished(self, stats):
        self._disconnect_scan_lang_handler()
        self._hide_scan_texts()

        n, u, d = stats['new'], stats['updated'], stats['deleted']
        # Scan annulé (lien Annuler) : statistiques des fichiers traités
        # jusque-là, compte rendu « Scan interrompu »
        cancelled = self._scan_cancelling

        if n == 0 and u == 0 and d == 0:
            # Aucun changement — on ne touche pas au tableau
            from modules.qt.dialogs_qt import InfoDialog
            dlg = InfoDialog(self, 'library.scan_complete_title',
                              lambda: _('library.scan_cancelled_message' if cancelled
                                        else 'library.scan_nothing', new=n, updated=u, deleted=d))
            self._show_dialog(dlg)
            return

        # Il y a eu des changements — mise à jour chirurgicale
        db = self._db
        key_map = {f: k for k, f in _ALL_COLUMNS}
        visible = [(key_map[f], f) for f in self._visible_cols if f in key_map]

        def _patch_tbl(tbl, fresh_dict, deleted_ids):
            hdr = tbl.horizontalHeader()
            sort_col = hdr.sortIndicatorSection()
            sort_order = hdr.sortIndicatorOrder()
            tbl.setSortingEnabled(False)
            # Supprimer les lignes supprimées (parcours en sens inverse)
            rows_to_delete = []
            for row_idx in range(tbl.rowCount()):
                item0 = tbl.item(row_idx, 0)
                if item0 and item0.data(Qt.UserRole) in deleted_ids:
                    rows_to_delete.append(row_idx)
            for row_idx in reversed(rows_to_delete):
                tbl.removeRow(row_idx)
            # Mettre à jour les lignes modifiées + collecter les ids déjà présents
            # (un seul passage sur le tableau, au lieu de le rescanner pour
            # chaque nouvelle ligne — sinon O(nouveaux × taille_tableau), qui
            # devient rédhibitoire dès quelques milliers de nouveaux fichiers)
            existing_ids = set()
            for row_idx in range(tbl.rowCount()):
                item0 = tbl.item(row_idx, 0)
                if item0 is None:
                    continue
                comic_id = item0.data(Qt.UserRole)
                existing_ids.add(comic_id)
                if comic_id not in fresh_dict:
                    continue
                row = fresh_dict[comic_id]
                for c, (_k, col) in enumerate(visible):
                    val = row[col] if col in row.keys() else None
                    tbl.setItem(row_idx, c, self._make_cell_item(col, val, comic_id))
            # Ajouter les nouvelles lignes
            for comic_id, row in fresh_dict.items():
                if comic_id not in existing_ids:
                    row_idx = tbl.rowCount()
                    tbl.insertRow(row_idx)
                    for c, (_k, col) in enumerate(visible):
                        val = row[col] if col in row.keys() else None
                        tbl.setItem(row_idx, c, self._make_cell_item(col, val, comic_id))
            tbl.setSortingEnabled(True)
            tbl.sortByColumn(sort_col, sort_order)

        deleted_ids = set(stats.get('deleted_ids', []))
        changed_paths = stats.get('updated_paths', []) + stats.get('new_paths', [])

        # Récupérer les rows fraîches (modifiées + nouvelles)
        fresh = {}
        for fp in changed_paths:
            row = db.get_by_filepath(fp)
            if row:
                fresh[row['id']] = row

        # Mettre à jour _main_rows
        self._main_rows = [r for r in self._main_rows if r['id'] not in deleted_ids]
        for i, r in enumerate(self._main_rows):
            if r['id'] in fresh:
                self._main_rows[i] = fresh[r['id']]
        for comic_id, row in fresh.items():
            if not any(r['id'] == comic_id for r in self._main_rows):
                self._main_rows.append(row)

        # Patcher _table
        _patch_tbl(self._table, fresh, deleted_ids)

        # Patcher _filter_table si filtre actif
        if self._filter_active:
            self._rows = [r for r in self._rows if r['id'] not in deleted_ids]
            for i, r in enumerate(self._rows):
                if r['id'] in fresh:
                    self._rows[i] = fresh[r['id']]
            _patch_tbl(self._filter_table, fresh, deleted_ids)
        else:
            self._rows = list(self._main_rows)

        self._set_result_count(self._rows)
        # Le tableau a pu passer de vide à rempli (premier scan d'une base
        # neuve) ou l'inverse : le bouton d'export suit, comme au chargement
        self._btn_export.setVisible(len(self._rows) > 0)

        from modules.qt.dialogs_qt import InfoDialog
        dlg = InfoDialog(self, 'library.scan_complete_title',
                          lambda: _('library.scan_cancelled_message' if cancelled
                                    else 'library.scan_complete_message', new=n, updated=u, deleted=d))
        # Archives mal nommées parmi les fichiers que ce scan vient d'indexer :
        # proposées au renommage une fois le compte rendu du scan fermé
        misnamed = stats.get('misnamed') or []
        if misnamed:
            dlg.finished.connect(lambda *_args, m=misnamed, base=db: self._ask_rename_misnamed(m, base))
        self._show_dialog(dlg)

    def _ask_rename_misnamed(self, files, db,
                             message_key="dialogs.misnamed_archive.library_message"):
        """Propose de renommer les archives mal nommées `files` ([(chemin,
        format réel)]) trouvées dans la base `db` (fenêtre commune, forme
        liste) : à la fin d'un scan, parmi les fichiers qu'il vient d'indexer
        (un fichier laissé tel quel n'est plus proposé, un rescan ne relisant
        que les fichiers nouveaux ou modifiés), ou par « Vérifier les
        extensions » (message_key propre). Rien si une autre base est ouverte
        entre-temps."""
        if not _same_db(self._db, db):
            return
        from modules.qt.misnamed_archive_dialog_qt import MisnamedArchiveDialog
        dlg = MisnamedArchiveDialog(self, files, message_key,
                                    "dialogs.misnamed_archive.not_now_button", as_list=True)
        # Fermée si la base change ; la réponse (hide + deleteLater, sans
        # finished) la retire elle-même de la liste
        self._track_db_dialog(dlg)
        dlg.set_center_widget(self._dialog_anchor())
        dlg.ask_async(lambda answer: self._on_misnamed_answer(dlg, answer, files, db))

    def _on_misnamed_answer(self, dlg, answer, files, db):
        """Renomme les archives mal nommées (misnamed_archives.rename_to_real_format :
        jamais d'écrasement, jamais un fichier ouvert ou utilisé par
        l'application ou par un lot), puis corrige leur ligne dans la base
        (LibraryDB.rename_file : marque « Lu » gardée) et dans le tableau.
        Compte rendu : fichiers renommés, et ceux qui ne l'ont pas été avec
        leur raison, traduite à l'affichage (TranslatedLine)."""
        if dlg in self._db_dialogs:
            self._db_dialogs.remove(dlg)
        choice, _following = answer
        # Réponse non modale : une autre base a pu être ouverte entre-temps
        if choice != "rename" or not _same_db(self._db, db):
            return
        from modules.qt.file_picker_qt import _files_in_use, _open_documents
        from modules.qt.misnamed_archives import RenameRefusedError, rename_to_real_format
        from modules.qt.read_errors import TranslatedLine
        from modules.qt.temp_files import exception_text
        open_files, in_use = _open_documents(), _files_in_use()
        renamed, failed = [], []
        for path, real_kind in files:
            try:
                new_path = rename_to_real_format(path, real_kind, open_files=open_files,
                                                 files_in_use=in_use)
            except RenameRefusedError as e:
                failed.append(TranslatedLine(e.key, name=e.name))
                continue
            except OSError as e:
                failed.append(TranslatedLine(
                    "messages.errors.rename_failed.message",
                    error=f"{os.path.basename(path)} ({exception_text(e)})"))
                continue
            self._db.rename_file(path, new_path)
            renamed.append(new_path)
        self._refresh_rows_of_files(renamed)

        def _report(count=len(renamed), lines=failed):
            text = _("dialogs.batch_metadata.renamed_count", count=count)
            if lines:
                text += "\n\n" + _("dialogs.misnamed_archive.not_renamed_list") + "\n" + \
                    "\n".join(line() for line in lines[:20])
            return text
        from modules.qt.dialogs_qt import InfoDialog
        self._show_dialog(InfoDialog(self, 'dialogs.misnamed_archive.title', _report))

    # ── Vérifier les extensions (archives mal nommées de toute la base) ──────

    def _action_check_extensions(self):
        """Bouton « Vérifier les extensions » : toutes les archives de la base
        dont l'extension ne correspond pas au format réel, en arrière-plan,
        texte rouge de progression sur le panneau de droite (comme le scan),
        puis proposition de les renommer. Jamais en même temps qu'un scan :
        les deux écrivent dans la base."""
        if not self._db or self._is_loading():
            return
        if self._scan_worker and self._scan_worker.isRunning():
            return
        if self._check_worker and self._check_worker.isRunning():
            return
        self._check_progress = None
        self._check_overlay_holder = [None]
        self._check_cancel_holder = [None]
        self._check_cancelling = False
        db = self._db
        worker = _ExtensionCheckWorker(db.db_path)
        self._check_worker = worker
        # Texte rouge et lien Annuler (qui vise ce worker)
        self._redraw_check_overlay()
        from modules.qt.language_signal import language_signal
        self._check_lang_handler = lambda _lang: self._redraw_check_overlay()
        language_signal.changed.connect(self._check_lang_handler)
        # Worker passé à chaque suite : un signal déjà en file d'attente d'une
        # vérification arrêtée est livré quand même, et ignoré
        worker.progress.connect(lambda done, total, w=worker: self._on_check_progress(w, done, total))
        worker.finished.connect(lambda found, w=worker, d=db: self._on_check_finished(w, found, d))
        worker.error.connect(lambda msg, w=worker: self._on_check_error(w, msg))
        worker.start()

    def _redraw_check_overlay(self):
        """Texte rouge de la vérification, suivi du lien Annuler ; après un
        clic sur Annuler, « Annulation en cours... » seul (la recherche
        s'arrête entre deux fichiers, puis les fichiers trouvés sont relus).
        Rejoué par la progression et au changement de langue (comme le scan)."""
        from modules.qt.canvas_overlay_qt import hide_canvas_text as _hide_ct
        from modules.qt.canvas_overlay_qt import show_canvas_text as _show_ct
        if self._check_cancelling:
            text = _('library.cancelling')
        else:
            text = _('library.check_extensions_progress')
            if self._check_progress is not None:
                done, total = self._check_progress
                text += "\n" + _('library.check_extensions_count', done=done, total=total)
        _show_ct(self._right_panel, text, self._check_overlay_holder)
        lbl = self._check_overlay_holder[0]
        if self._check_cancelling:
            _hide_ct(self._right_panel, self._check_cancel_holder)
        else:
            from modules.qt.web_import_qt import _show_cancel_item
            _show_cancel_item(self._right_panel, f"[ {_('buttons.cancel')} ]",
                              self._check_cancel_holder, self._cancel_check, anchor_lbl=lbl)
        if lbl:
            lbl.raise_()
            lbl.repaint()

    def _cancel_check(self):
        """Lien Annuler de la vérification : la recherche s'arrête entre deux
        fichiers ; les fichiers mal nommés trouvés jusque-là sont relus, puis
        proposés au renommage (_on_check_finished)."""
        worker = self._check_worker
        if worker is None or not worker.isRunning() or self._check_cancelling:
            return
        self._check_cancelling = True
        worker.cancel()
        self._redraw_check_overlay()

    def _on_check_progress(self, worker, done, total):
        if worker is not self._check_worker:
            return
        self._check_progress = (done, total)
        self._redraw_check_overlay()

    def _end_check(self):
        """Fin de la vérification (terminée, en erreur ou arrêtée) : texte
        retiré, traduction débranchée, worker libéré après la fin réelle de
        son thread (park_qthread : _ExtensionCheckWorker déclare son propre
        `finished`)."""
        worker, self._check_worker = self._check_worker, None
        if self._check_lang_handler is not None:
            from modules.qt.language_signal import language_signal
            try:
                language_signal.changed.disconnect(self._check_lang_handler)
            except RuntimeError:
                pass  # sans conséquence : gestionnaire déjà débranché
            self._check_lang_handler = None
        from modules.qt.canvas_overlay_qt import hide_canvas_text as _hide_ct
        for holder in (self._check_overlay_holder, self._check_cancel_holder):
            if holder is not None:
                _hide_ct(self._right_panel, holder)
        if worker is not None:
            from modules.qt.utils import park_qthread
            park_qthread(worker)

    def _stop_check_extensions(self, wait: bool = False):
        """Arrête la vérification avant que la base qu'elle lit soit fermée,
        remplacée ou supprimée (comme _stop_scan) : signaux débranchés, puis
        fin attendue si wait (suppression du fichier .mvdb)."""
        worker = self._check_worker
        if worker is None:
            return
        worker.stop()
        import warnings
        for sig in ('progress', 'finished', 'error'):
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore', RuntimeWarning)
                    getattr(worker, sig).disconnect()
            except (RuntimeError, TypeError):
                pass  # sans conséquence : signal déjà débranché
        if wait:
            worker.wait()
        self._end_check()

    def _on_check_error(self, worker, msg: str):
        if worker is not self._check_worker:
            return
        self._end_check()
        self._show_error(msg)

    def _on_check_finished(self, worker, found, db):
        """Fichiers mal nommés trouvés (déjà relus dans leur format réel par
        find_misnamed) : leurs lignes affichées sont mises à jour, puis leur
        renommage est proposé ; aucun : un message le dit. Rien si une autre
        base est ouverte entre-temps."""
        if worker is not self._check_worker:
            return
        # Vérification annulée (lien Annuler) : seuls les fichiers déjà
        # vérifiés ont été examinés, les messages le disent
        cancelled = self._check_cancelling
        self._end_check()
        if not _same_db(self._db, db):
            return
        self._refresh_rows_of_files([path for path, _kind in found])
        if found:
            self._ask_rename_misnamed(found, db, "dialogs.misnamed_archive.check_cancelled_message"
                                      if cancelled else "dialogs.misnamed_archive.check_message")
            return
        from modules.qt.dialogs_qt import InfoDialog
        self._show_dialog(InfoDialog(self, 'library.db_check_extensions',
                                     lambda: _('library.check_extensions_cancelled' if cancelled
                                               else 'library.check_extensions_none')))

    def _refresh_rows_of_files(self, new_paths):
        """Lignes des fichiers `new_paths` (renommés : même identifiant,
        nouveau nom ; ou relus dans leur format réel), relues dans la base et
        mises à jour là où elles sont déjà affichées ; aucune ligne n'est
        ajoutée (une recherche active ne les montre pas forcément)."""
        fresh = {}
        for path in new_paths:
            row = self._db.get_by_filepath(path)
            if row:
                fresh[row['id']] = row
        if not fresh:
            return
        for rows in {id(self._main_rows): self._main_rows, id(self._rows): self._rows}.values():
            for i, r in enumerate(rows):
                if r['id'] in fresh:
                    rows[i] = fresh[r['id']]
        key_map = {f: k for k, f in _ALL_COLUMNS}
        visible = [(key_map[f], f) for f in self._visible_cols if f in key_map]
        for tbl in (self._table, self._filter_table):
            # Tri suspendu : la ligne changerait sinon de place dès que la
            # colonne de tri reçoit sa valeur
            hdr = tbl.horizontalHeader()
            sort_col, sort_order = hdr.sortIndicatorSection(), hdr.sortIndicatorOrder()
            tbl.setSortingEnabled(False)
            for row_idx in range(tbl.rowCount()):
                item0 = tbl.item(row_idx, 0)
                comic_id = item0.data(Qt.UserRole) if item0 is not None else None
                if comic_id not in fresh:
                    continue
                row = fresh[comic_id]
                for c, (_k, col) in enumerate(visible):
                    val = row[col] if col in row.keys() else None
                    tbl.setItem(row_idx, c, self._make_cell_item(col, val, comic_id))
            tbl.setSortingEnabled(True)
            tbl.sortByColumn(sort_col, sort_order)

    def _action_open_explorer(self):
        if not self._db:
            return
        master = self._db.get_master_dir()
        if master and os.path.isdir(master):
            subprocess.Popen([windows_program('explorer.exe'), master])

    def _action_close_db(self):
        if not self._db or self._is_loading():
            return
        self._close_db_dialogs()
        self._stop_scan()
        self._stop_check_extensions()
        self._clear_preview()
        self._db.close()
        self._db = None
        self._rows = []
        self._main_rows = []
        self._filter_active = False
        self._filter_table.setVisible(False)
        self._filter_table.setRowCount(0)
        self._table.setRowCount(0)
        self._retranslate()

    def _action_recent_dbs(self):
        from modules.qt.recent_dbs import get_recent_dbs, remove_from_recent_dbs, clear_recent_dbs
        recent = get_recent_dbs()
        if not recent:
            return
        menu = QMenu(self)
        theme = get_current_theme()
        font = _get_font(9)
        menu.setFont(font)
        menu.setStyleSheet(
            f"QMenu {{ background: {theme['bg']}; color: {theme['text']}; "
            f"border: 1px solid {theme.get('separator','#aaaaaa')}; "
            f"font-family: '{font.family()}'; font-size: {font.pointSize()}pt; }} "
            f"QMenu::item:selected {{ background: #3399ff; color: #ffffff; }} "
            f"QMenu::item:disabled {{ color: {theme.get('disabled','#aaaaaa')}; }}"
        )
        for fp in recent:
            import os as _os
            act = menu.addAction(_os.path.basename(fp))
            if not _os.path.exists(fp):
                act.setEnabled(False)
            else:
                act.triggered.connect(lambda checked=False, p=fp: self._action_open_db(p))
        menu.addSeparator()
        clear_act = menu.addAction(_('library.db_recent_clear'))
        def _clear():
            clear_recent_dbs()
            self._update_toolbar_visibility()
        clear_act.triggered.connect(_clear)
        menu.exec(self._btn_recent_dbs.mapToGlobal(
            self._btn_recent_dbs.rect().bottomLeft()
        ))
        menu.deleteLater()

    def _action_delete_db(self):
        if not self._db or self._is_loading():
            return
        from modules.qt.library_dialogs import ConfirmDeleteDialog
        db = self._db
        dlg = ConfirmDeleteDialog(db.db_path, parent=self)
        dlg.accepted.connect(lambda: self._on_delete_accepted(dlg, db))
        self._track_db_dialog(dlg)
        self._show_dialog(dlg)

    def _on_delete_accepted(self, dlg, db):
        # Dialogue non modal : une autre base a pu être ouverte depuis. Seule
        # la base annoncée dans la confirmation est supprimée, jamais celle
        # ouverte au moment du clic.
        if not _same_db(self._db, db):
            return
        # Le scan a sa propre connexion au fichier .mvdb : il doit être
        # réellement terminé avant la suppression du fichier.
        self._close_db_dialogs()
        self._stop_scan(wait=True)
        self._stop_check_extensions(wait=True)
        db_path = self._db.db_path
        old_path = db_path + '.old'
        self._db.close()
        self._db = None
        self._rows = []
        self._main_rows = []
        self._filter_active = False
        self._filter_table.setVisible(False)
        self._filter_table.setRowCount(0)
        self._table.setRowCount(0)
        try:
            from modules.qt.utils import send_to_trash
            db_path_norm  = os.path.normpath(db_path)
            old_path_norm = os.path.normpath(old_path)
            if os.path.exists(db_path_norm):
                send_to_trash(db_path_norm)
            if os.path.exists(old_path_norm):
                send_to_trash(old_path_norm)
        except Exception as e:
            self._show_error(str(e))
        self._retranslate()

    def _update_toolbar_visibility(self):
        has_db = self._db is not None
        loading = self._is_loading()
        # Sans DB
        self._btn_new_db.setVisible(not has_db)
        self._btn_open_db.setVisible(not has_db)
        self._btn_new_db.setEnabled(not loading)
        self._btn_open_db.setEnabled(not loading)
        from modules.qt.recent_dbs import get_recent_dbs
        self._btn_recent_dbs.setVisible(not has_db)
        self._btn_recent_dbs.setEnabled(bool(get_recent_dbs()) and not loading)
        # Avec DB — grisés pendant le chargement
        for btn in (self._btn_rename_db, self._btn_add_dir, self._btn_edit_master,
                    self._btn_scan, self._btn_check_ext, self._btn_open_exp, self._btn_close_db,
                    self._btn_delete_db, self._btn_mark_read, self._btn_mark_unread,
                    self._btn_reset_cols):
            btn.setVisible(has_db)
            btn.setEnabled(not loading)
        has_panel = has_db and self._parent_panel is not None
        self._btn_fetch_meta.setVisible(has_panel)
        self._btn_edit_comicinfo.setVisible(has_panel)
        self._update_file_commands()
        # Bouton export : visible seulement si des résultats sont affichés
        if not has_db:
            self._btn_export.setVisible(False)
        self._btn_export.setEnabled(not loading)
        # Bouton ouvrir dans la mosaïque : caché si pas de DB
        self._btn_open_mosaic.setVisible(has_db)
        self._btn_open_mosaic.setEnabled(not loading)

    # ── Thème / langue / police ───────────────────────────────────────────

    def _retranslate(self):
        if hasattr(self, '_overlay_tip'):
            self._overlay_tip._apply_style()
        if self._file_worker is not None or self._convert_percent is not None:
            self._refresh_file_text()
        theme = get_current_theme()
        font9 = _get_font(9)
        font10 = _get_font(10)
        self.setFont(font9)  # propage la police aux QMenu créés depuis cette fenêtre
        bg   = theme["bg"]
        fg   = theme["text"]
        sep  = theme.get("separator", "#aaaaaa")
        alt  = theme.get("toolbar_bg", bg)
        entry = theme.get("entry_bg", bg)

        # Titre fenêtre (barre dessinée par Qt) : suit la base ouverte
        if self._db:
            self.set_window_title('library.window_title', name=self._db.name)
        else:
            self.set_window_title('library.window_title_no_db')

        # Stylesheet globale — inclut aussi les containers du panneau recherche
        # (#librarySearchPanel/#libraryCriteriaScroll/#libraryCriteriaContainer)
        # pour éviter 3 setStyleSheet séparés qui forçaient chacun un repolish
        # complet de toute la sous-arborescence (54 field rows) à chaque appel.
        # setStyleSheet() force Qt à repolir les ~760 widgets descendants de
        # cette fenêtre (coûteux, ~0.3s) : on ne le rappelle que si son contenu
        # a réellement changé (ex. changement de langue seul, sans changement
        # de thème, ne doit pas repayer ce coût).
        new_stylesheet = (
            f"QWidget {{ background: {bg}; color: {fg}; }} "
            f"QFrame {{ border: none; }} "
            f"QScrollArea {{ border: none; }} "
            f"QSplitter::handle {{ background: {sep}; }} "
            f"QSplitter::handle:horizontal {{ width: 3px; }} "
            f"#librarySearchPanel, #libraryCriteriaScroll, #libraryCriteriaContainer {{ background: {alt}; }}"
        )
        if new_stylesheet != getattr(self, '_last_stylesheet', None):
            self.setStyleSheet(new_stylesheet)
            self._last_stylesheet = new_stylesheet

        # Toolbar
        self._toolbar.setStyleSheet(f"background: {alt};")
        self._toolbar_sep.setStyleSheet(f"color: {sep}; background: {sep}; max-height: 1px;")
        btn_ss = _btn_style(theme)
        sep_ss = f"QFrame {{ background: {sep}; max-width: 1px; margin: 4px 2px; }}"
        for btn, key in (
            (self._btn_new_db,      'library.db_new'),
            (self._btn_open_db,     'library.db_open'),
            (self._btn_recent_dbs,  'library.db_recent'),
            (self._btn_rename_db,   'library.db_rename'),
            (self._btn_add_dir,     'library.db_add_directory'),
            (self._btn_edit_master, 'library.db_edit_master'),
            (self._btn_scan,        'library.db_scan'),
            (self._btn_check_ext,   'library.db_check_extensions'),
            (self._btn_open_exp,    'library.db_open_explorer'),
            (self._btn_close_db,    'library.db_close'),
            (self._btn_delete_db,   'library.db_delete'),
            (self._btn_mark_read,   'library.mark_read'),
            (self._btn_mark_unread, 'library.mark_unread'),
            (self._btn_reset_cols,  'library.reset_columns'),
            (self._btn_edit_comicinfo,   'comicvine.edit_comicinfo'),
        ):
            btn.setText(_(key))
            btn.setStyleSheet(btn_ss)
            btn.setFont(font9)
        self._btn_fetch_meta.setStyleSheet(btn_ss)
        self._btn_fetch_meta.setFont(font9)
        self._update_fetch_meta_button()
        self._btn_export.setText(_('library.export_results'))
        self._btn_export.setStyleSheet(btn_ss)
        self._btn_export.setFont(font9)
        self._btn_open_mosaic.setText(_('library.open_in_mosaicview'))
        self._btn_open_mosaic.setStyleSheet(btn_ss)
        self._btn_open_mosaic.setFont(font9)
        self._result_count_lbl.setFont(font9)
        self._result_count_lbl.setStyleSheet(f"color: {fg}; text-decoration: none;")
        if self._result_count_lbl.isVisible():
            self._set_result_count(self._rows)
        self._update_toolbar_visibility()

        # Panneau recherche — search_panel/criteria_scroll/criteria_container
        # sont déjà stylés via #objectName dans le stylesheet global ci-dessus
        self._preview_panel.setStyleSheet(f"background: {bg};")
        self._sep_info.setStyleSheet(f"background: {sep}; max-height: 1px; margin: 2px 0px;")
        self._meta_content.setStyleSheet(f"background: {bg};")
        self._meta_scroll.setStyleSheet(f"QScrollArea {{ background: {bg}; border: none; }}")

        self._btn_search.setText(_('library.search_button'))
        self._btn_search.setStyleSheet(btn_ss)
        self._btn_search.setFont(font9)
        self._btn_clear.setText(_('library.search_clear'))
        self._btn_clear.setStyleSheet(btn_ss)
        self._btn_clear.setFont(font9)

        # Message aucune DB — même style que le canvas vide
        from modules.qt.state import state as _st
        empty_color = "#c0c0c0" if _st.dark_mode else "#a0a0a0"
        self._no_db_label.setText(_('library.no_db_open'))
        self._no_db_label.setFont(_get_font(18))
        self._no_db_label.setStyleSheet(f"color: {empty_color}; background: {bg};")
        self._no_db_label.setVisible(self._db is None)
        self._table.setVisible(self._db is not None and not self._filter_active)
        self._filter_table.setVisible(self._db is not None and self._filter_active)

        # Tableau principal
        tbl_style = _tbl_style(theme)
        self._table.setStyleSheet(tbl_style)
        self._table.setFont(font9)
        self._table.horizontalHeader().setFont(font9)
        self._header_tip_filter.set_html(_('library.table_header_tooltip').replace('\n', '<br>'))
        self._overlay_tip.set_tracked_html(
            _('library.export_results_tooltip').replace('\n', '<br>'),
            widget=self._btn_export
        )
        self._overlay_tip.set_tracked_html(
            _('library.db_scan_tooltip').replace('\n', '<br>'),
            widget=self._btn_scan
        )
        self._overlay_tip.set_tracked_html(
            _('library.db_check_extensions_tooltip').replace('\n', '<br>'),
            widget=self._btn_check_ext
        )
        self._ignore_section_moved = True
        key_map = {f: k for k, f in _ALL_COLUMNS}
        headers = [_wt(key_map[f]) for f in self._visible_cols if f in key_map]
        self._table.setHorizontalHeaderLabels(headers)
        self._ignore_section_moved = False

        # Tableau filtré — même style et headers
        self._filter_table.setStyleSheet(tbl_style)
        self._filter_table.setFont(font9)
        self._filter_table.horizontalHeader().setFont(font9)
        self._filter_table.setHorizontalHeaderLabels(headers)

        # Critères
        for fr in self._field_rows:
            fr.retranslate()
            fr.apply_theme(theme, font9)

        self._update_search_buttons()

        # Mettre à jour les 2 textes centralisés — le delegate les lit à chaque paint
        self._empty_text = _('library.cell_not_set')
        self._empty_num  = _('library.cell_not_set_num')
        self._table.viewport().update()
        self._filter_table.viewport().update()

        # Rafraîchir les labels d'info preview (couleurs/police/textes traduits)
        ids = self._selected_ids()
        _cur_row = next((r for r in self._rows if r['id'] == ids[0]), None) if len(ids) == 1 else None
        self._update_preview_info(_cur_row, self._preview_abs_path)

        if getattr(self, '_preview_file_missing', False):
            from modules.qt.font_manager_qt import get_current_font
            self._preview_label.show_unavailable(_('library.preview_unavailable'), font=get_current_font(11))

    def _selection_has_comicinfo(self) -> bool:
        """Retourne True si exactement une ligne est sélectionnée et qu'elle a un ComicInfo.xml."""
        ids = self._selected_ids()
        if len(ids) != 1:
            return False
        row = next((r for r in self._rows if r['id'] == ids[0]), None)
        return bool(row and row['has_comicinfo'])

    def _selection_can_check_updates(self) -> bool:
        """Retourne True si exactement une ligne est sélectionnée, qu'elle a
        un ComicInfo.xml et qu'une URL ComicVine d'issue exploitable est
        renseignée dans son champ Web (bascule "Récupérer les métadonnées" /
        "Vérifier les mises à jour des métadonnées")."""
        ids = self._selected_ids()
        if len(ids) != 1:
            return False
        row = next((r for r in self._rows if r['id'] == ids[0]), None)
        if not row or not row['has_comicinfo']:
            return False
        from modules.qt.comic_info import get_source_comicvine_issue_id
        return bool(get_source_comicvine_issue_id({'web': row['web']}))

    def _update_fetch_meta_button(self):
        """Met à jour le texte du bouton toolbar "Récupérer les métadonnées"
        / "Vérifier les mises à jour des métadonnées" selon la sélection
        courante — même bascule que le menu contextuel (has_comicinfo + URL
        ComicVine d'issue exploitable, sélection unique uniquement)."""
        if not hasattr(self, '_btn_fetch_meta'):
            return
        key = ('library.check_updates_metadata' if self._selection_can_check_updates()
               else 'library.fetch_metadata')
        self._btn_fetch_meta.setText(_(key))

    def _on_fetch_meta_button_clicked(self):
        if self._selection_can_check_updates():
            self._action_check_updates_library()
        else:
            self._action_fetch_metadata()

    # Convertis un par un par _convert_file_to_cbz (lecture par LoadWorker)
    _CONVERTIBLE_EXTS = ('.cbr', '.cb7', '.cbt', '.djvu', '.djv')

    def _convertible_selection(self) -> list:
        """[(id, chemin)] des fichiers sélectionnés convertibles en CBZ :
        archives CBR/CB7/CBT, documents DjVu, PDF, images (archive_names.IMAGE_EXTS), présents
        sur le disque. Les autres lignes de la sélection (CBZ, vidéos…) sont
        ignorées."""
        if not self._db:
            return []
        from modules.qt.archive_names import IMAGE_EXTS
        exts = set(self._CONVERTIBLE_EXTS) | {'.pdf'} | set(IMAGE_EXTS)
        items = []
        for comic_id in self._selected_ids():
            path = self._db.get_absolute_path(comic_id)
            if path and os.path.splitext(path)[1].lower() in exts and os.path.isfile(path):
                items.append((comic_id, path))
        return items

    def _can_convert_selection(self) -> bool:
        """« Convertir en CBZ » : au moins un fichier convertible (archive
        CBR/CB7/CBT, document DjVu, PDF, image) ; jamais pendant une
        conversion par lot."""
        if self._batch_chain_running:
            return False
        return bool(self._convertible_selection())

    def _batch_callbacks(self) -> dict:
        """Réglages des lots (renumérotation des pages d'un PDF, dossier des
        journaux…) : ceux du panneau qui a ouvert la Bibliothèque, ou à
        défaut du panneau actif."""
        from shiboken6 import isValid
        panel = self._parent_panel
        if panel is None or not isValid(panel):
            panel = self._active_main_panel()
        return panel._get_batch_callbacks()

    def _active_main_panel(self):
        from PySide6.QtWidgets import QApplication
        for window in QApplication.topLevelWidgets():
            panel = getattr(window, "_active_panel", None)
            if panel is not None and hasattr(panel, "_get_batch_callbacks"):
                return panel
        return None

    def _convert_by_batches(self, items):
        """Plusieurs fichiers sélectionnés : convertis par les traitements par
        lot (fenêtre de confirmation, case de suppression définitive,
        progression, journal), un lot par type de fichier, enchaînés (CBR,
        CB7, CBT, DjVu, PDF, puis images, avec la question « un CBZ par image /
        toutes dans un seul CBZ » si elles sont toutes dans un même dossier,
        un CBZ par image sinon). Après chaque lot, la base est mise à jour
        (_index_after_batch). Les lots n'affichent pas leur résumé : un seul
        résumé, pour tous, à la fin de la chaîne (show_chain_summary).
        Seule l'annulation par l'utilisateur arrête la chaîne (à la
        confirmation, au choix du mode des images ou par le bouton Annuler
        pendant un lot) ; les lots suivants ne sont pas lancés, le résumé
        montre ce qui est fait et annonce l'arrêt. Tout autre problème laisse
        la chaîne continuer : les fichiers déjà traités par un autre lot sont
        laissés de côté (avant chaque lot, ou lot entier refusé à son
        démarrage, BATCH_REFUSED) et annoncés dans le résumé ; erreurs et
        disque plein d'un lot sont dans sa section."""
        from modules.qt import batch_dialogs_qt as batches
        from modules.qt.archive_names import IMAGE_EXTS
        from modules.qt.batch_claims import files_in_running_batch
        # Extensions de chaque lot, dans l'ordre de la chaîne
        launchers = ((('.cbr',), batches.batch_convert_cbr_to_cbz_confirm),
                     (('.cb7',), batches.batch_convert_cb7_to_cbz_confirm),
                     (('.cbt',), batches.batch_convert_cbt_to_cbz_confirm),
                     (batches.DJVU_EXTENSIONS, batches.batch_convert_djvu_to_cbz_confirm),
                     (('.pdf',), batches.batch_convert_pdf_to_cbz_confirm),
                     (tuple(IMAGE_EXTS), batches.batch_convert_image_list))
        queue = []
        for extensions, launcher in launchers:
            group = [(i, p) for i, p in items
                     if os.path.splitext(p)[1].lower() in extensions]
            if group:
                queue.append((launcher, group))
        if not queue:
            return
        db = self._db
        callbacks = self._batch_callbacks()
        summaries = []
        busy = []               # fichiers laissés de côté, pris par un autre lot
        stopped = [False]       # annulé par l'utilisateur
        self._batch_chain_running = True
        self._update_file_commands()

        def _note_busy(paths):
            busy.extend(p for p in paths if p not in busy)

        def _next():
            if not queue:
                self._batch_chain_running = False
                self._update_file_commands()
                # Arrêt annoncé seulement s'il reste un résumé à montrer :
                # annuler la première confirmation ne montre rien
                overall = ({"stopped": stopped[0], "busy": len(busy)}
                           if busy or (stopped[0] and summaries) else None)
                batches.show_chain_summary(self, summaries, overall)
                return
            launcher, group = queue.pop(0)
            # Fichiers déjà traités par un autre lot : laissés de côté, le lot
            # traite les autres (sans eux, il serait refusé en entier)
            taken = [(i, p) for i, p in group if files_in_running_batch([p])]
            if taken:
                _note_busy([p for _i, p in taken])
                group = [item for item in group if item not in taken]
                if not group:
                    _next()
                    return
            paths = [p for _i, p in group]
            directory, directories = self._batch_directories(paths)

            def _done(new_files, summary):
                if new_files is None:
                    if summary == batches.BATCH_REFUSED:
                        _note_busy(paths)      # un autre lot a pris un fichier entre-temps
                    else:
                        stopped[0] = True      # annulé à la confirmation ou au choix du mode
                        queue.clear()
                else:
                    summaries.append(summary)
                    self._index_after_batch(db, group, new_files)
                    if summary[1].get("cancelled"):
                        stopped[0] = True      # bouton Annuler pendant le lot
                        queue.clear()
                _next()

            if launcher is batches.batch_convert_image_list:
                if directories is None:
                    # Images d'un seul dossier : question « un CBZ par image /
                    # toutes dans un seul CBZ », écrit dans ce dossier, sous son nom
                    launcher(self, paths, directory, callbacks, on_finished=_done)
                else:
                    # Images de plusieurs dossiers : un CBZ par image seulement,
                    # chacun à côté de son image. Regroupées, elles iraient dans
                    # leur dossier commun, sous son nom (un dossier parent, sans
                    # rapport avec elles)
                    batches.batch_convert_img_to_cbz_confirm(
                        self, paths, directory, callbacks, directories=directories,
                        on_finished=_done)
            else:
                launcher(self, paths, directory, callbacks, directories=directories,
                         on_finished=_done)

        _next()

    @staticmethod
    def _batch_directories(paths):
        """(dossier, dossiers) d'un lot lancé sur `paths` : dossier unique et
        None si tous les fichiers sont dans le même dossier ; sinon leur
        dossier commun (le premier dossier s'ils sont sur des disques
        différents, qui n'en ont pas : os.path.commonpath lève ValueError) et
        la liste de leurs dossiers, sans doublon, pour les liens du résumé.
        Les CBZ, eux, sont écrits à côté de chaque fichier."""
        directories = []
        seen = set()
        for path in paths:
            folder = os.path.dirname(path)
            key = os.path.normcase(os.path.normpath(folder))
            if key not in seen:
                seen.add(key)
                directories.append(folder)
        if len(directories) == 1:
            return directories[0], None
        try:
            common = os.path.commonpath(directories)
        except ValueError:
            common = directories[0]
        return common, directories

    def _index_after_batch(self, db, group, new_files):
        """Base mise à jour après un lot : les CBZ créés et les fichiers
        renommés y entrent, les originaux supprimés en sortent. Base fermée
        ou remplacée pendant le lot : rien n'est touché."""
        if db is None or db is not self._db:
            return
        new_files = [p for p in new_files if os.path.isfile(p)]
        if new_files:
            db.reindex_files(new_files)
        for new_path in new_files:
            self._refresh_row_after_convert(None, new_path)
        if not new_files:
            return          # aucun original n'est supprimé sans son CBZ
        # Originaux supprimés : ligne retirée (_refresh_row_after_convert
        # retire l'ancienne ligne et remet à jour celle d'un CBZ du lot)
        for comic_id, path in group:
            if not os.path.exists(path):
                db.remove_by_id(comic_id)
                self._refresh_row_after_convert(comic_id, new_files[0])

    def _action_convert_to_cbz(self):
        """Point d'entrée menu contextuel : une seule archive CBR/CB7/CBT ou un
        seul document DjVu est
        convertie directement (_convert_file_to_cbz, même dossier, même nom,
        question « Supprimer l'original ? ») ; un seul PDF ou une seule image
        par le lot de son type, suivi de la même question
        (_convert_single_by_batch) ; plusieurs fichiers convertibles passent
        par les lots (_convert_by_batches)."""
        if not self._db or self._is_loading() or self._file_task_running():
            return
        if not self._can_convert_selection():
            return
        items = self._convertible_selection()
        if len(items) == 1:
            comic_id, abs_path = items[0]
            if os.path.splitext(abs_path)[1].lower() in self._CONVERTIBLE_EXTS:
                self._convert_file_to_cbz(abs_path, old_id=comic_id)
            else:
                self._convert_single_by_batch(comic_id, abs_path)
        else:
            self._convert_by_batches(items)

    def _convert_file_to_cbz(self, abs_path: str, old_id: int, on_done=None):
        """Convertit une archive .cbr/.cb7/.cbt ou un document DjVu (pages
        rendues en PNG) en .cbz (même dossier, même
        nom, ou le suivant de libre s'il est pris). Non bloquant : extraction
        dans un thread (LoadWorker), avec une question de correction d'extension
        propre à la conversion si le format réel détecté diffère de l'extension
        déclarée, puis écriture dans un thread (_run_file_task). Propose ensuite
        (SaveSuccessDialog) de supprimer le fichier d'origine, puis réindexe
        la bibliothèque. on_done(new_path: str | None) est appelé à la fin
        (None = échec/annulation)."""
        from modules.qt.archive_loader import LoadWorker
        from modules.qt.batch_claims import free_name_candidates
        from modules.qt.utils import (zip_compression_kwargs, cbz_members, cbz_folders,
                                      estimate_cbz_size, file_signature)
        from modules.qt.config_manager import get_config_manager as _gcm
        from modules.qt.converted_cbz import write_cbz
        from modules.qt.file_operations_qt import _claim_files_for_write, _confirm_altered_pages_qt

        db = self._db
        # Ligne de la base du fichier source : une autre après sa correction
        # d'extension (_on_file_renamed)
        source_id = old_id

        def _finish(new_path):
            if on_done is not None:
                on_done(new_path)

        if self._convert_worker is not None:
            # Une seule conversion à la fois : refus annoncé, sinon la
            # commande semblait ne rien faire
            self._show_error(lambda: _('library.convert_already_running'), play_sound=False)
            return _finish(None)

        # Source et nom du CBZ réservés dès le départ : un lot ne peut ni les
        # prendre pendant la lecture, ni pendant les questions qui la suivent.
        # Nom déjà pris : le suivant de libre, comme dans les lots.
        claims = _claim_files_for_write(self, [abs_path])
        if claims is None:
            return _finish(None)
        cbz_base = os.path.splitext(abs_path)[0]
        new_path = claims.reserve(free_name_candidates(cbz_base, ".cbz"))
        # État de l'original avant la lecture de ses pages : « Supprimer
        # l'original ? » ne le supprime que s'il n'a pas changé depuis (la
        # correction d'extension le renomme sans changer sa signature)
        source_signature = file_signature(abs_path)

        def _rename_target(base_path, new_ext):
            # Appelée dans le thread du worker. Un CBZ mal nommé prend le nom déjà
            # réservé, que reserve() sauterait puisqu'il est pris par cette conversion.
            if new_ext.lower() == ".cbz":
                return new_path
            return claims.reserve(free_name_candidates(base_path, new_ext))

        worker = LoadWorker([abs_path], multi=False)
        worker.rename_target = _rename_target
        self._convert_worker = worker
        self._convert_percent = 0
        self._refresh_file_text()
        self._update_file_commands()

        def _cleanup():
            try:
                worker.progress.disconnect()
                worker.load_finished.disconnect()
                worker.error.disconnect()
                worker.cancelled.disconnect()
                worker.need_ext_dialog.disconnect()
                worker.file_renamed.disconnect()
            except RuntimeError:
                pass
            from modules.qt.utils import dispose_qthread
            dispose_qthread(worker)

        def _end_conversion():
            claims.release_all()
            self._convert_worker = None
            self._convert_percent = None
            self._refresh_file_text()
            self._update_file_commands()

        def _on_progress(percent):
            self._convert_percent = percent
            self._refresh_file_text()

        def _on_need_ext_dialog(filepath, detected, declared):
            from modules.qt.library_dialogs import ConversionExtensionDialog
            # Texte retiré pendant la question : la lecture est en attente de la réponse
            self._convert_percent = None
            self._refresh_file_text()

            def _on_ext_answer(choice):
                if choice is not None:
                    self._convert_percent = 0
                    self._refresh_file_text()
                worker.set_ext_result(choice)
            ConversionExtensionDialog(self, filepath, detected, declared).ask_async(_on_ext_answer)

        def _on_file_renamed(renamed_path):
            # Extension corrigée : le fichier a changé de nom sur le disque, quelle
            # que soit la suite de la conversion. La ligne de l'ancien nom
            # désignerait un fichier absent jusqu'au prochain scan.
            nonlocal source_id
            claims.claim(renamed_path)
            if db is None or db is not self._db:
                return
            db.reindex_files([renamed_path])
            db.remove_by_id(source_id)
            self._refresh_row_after_convert(source_id, renamed_path)
            fresh_row = db.get_by_filepath(renamed_path)
            source_id = fresh_row['id'] if fresh_row else None

        def _on_error(msg):
            # Archive illisible : l'erreur du chargement est affichée, sans
            # quoi la commande semblait ne rien faire (texte recalculé à
            # l'affichage, voir LoadWorker.error_text_fn)
            text_fn = worker.error_text_fn or (lambda m=msg: m)
            _cleanup()
            _end_conversion()
            self._show_error(lambda: _('library.convert_to_cbz_error_message', error=text_fn()),
                             play_sound=False)
            _finish(None)

        def _on_cancelled():
            _cleanup()
            _end_conversion()
            _finish(None)

        def _on_load_finished(entries, errors, actual_filepath):
            source_path = actual_filepath or abs_path
            _cleanup()
            # Lecture finie : la conversion reste en cours jusqu'à la fin de l'écriture
            self._convert_worker = True
            self._convert_percent = None
            self._refresh_file_text()
            # Un ZIP mal nommé, renommé en .cbz par la correction d'extension :
            # il n'y a plus rien à convertir.
            if os.path.splitext(source_path)[1].lower() == ".cbz":
                _end_conversion()
                return _finish(source_path)
            # Fichiers illisibles dans l'archive d'origine : le CBZ en serait
            # privé, et la suppression de l'original est proposée ensuite.
            # Rien n'est écrit.
            if errors:
                _end_conversion()
                # Lignes « nom: message » brutes : raison traduite à chaque
                # affichage, pour suivre un changement de langue
                from modules.qt.read_errors import files_ignored_line
                self._show_error(lambda shown=list(errors[:10]): _(
                    'library.convert_to_cbz_error_message',
                    error="\n".join(files_ignored_line(e) for e in shown)))
                return _finish(None)
            comp_level = _gcm().get_zip_compression_level()
            stop = threading.Event()

            def _write_cbz():
                # Écrivain commun (write_cbz) : place libre vérifiée avant
                # d'écrire, temporaire du dossier dont la structure est
                # contrôlée avant qu'il prenne son nom — un échec ne laisse
                # pas de CBZ partiel, qui ferait refuser toute nouvelle
                # tentative (cible existante). Relecture complète seulement
                # avant de supprimer l'original (reread_then_delete_source).
                # cbz_members : noms uniques, MissingPageDataError si une
                # entrée n'a pas de données. Dossiers de l'archive d'origine,
                # vides ou non, écrits aussi (cbz_folders).
                members = cbz_members(entries)
                # Commentaire d'archive de la source (métadonnées ComicBookInfo
                # d'un CBR), repris : l'original peut être supprimé ensuite
                from modules.qt.archive_members import archive_comment
                comment = archive_comment(source_path)
                with write_cbz(new_path, reread=False, check_structure=True,
                               before_write=lambda: _stop_if_asked(stop),
                               needed=estimate_cbz_size(entries) + len(comment),
                               **zip_compression_kwargs(comp_level)) as zf:
                    zf.comment = comment
                    for folder in cbz_folders(entries):
                        zf.writestr(folder, b"")
                    for name, entry in members:
                        zf.writestr(name, entry["bytes"])
                # État du CBZ juste après son écriture : la réponse à « Supprimer
                # l'original ? » peut se faire attendre, et le fichier être
                # réécrit ailleurs entre-temps
                return file_signature(new_path)

            def _on_altered_pages_answered(go_on):
                nonlocal new_path
                if not go_on:
                    _end_conversion()
                    return _finish(None)
                # Nom réservé auprès des lots seulement : un autre programme ou un
                # panneau a pu le créer pendant la lecture ou la question
                if os.path.exists(new_path):
                    new_path = claims.reserve(free_name_candidates(cbz_base, ".cbz"))
                self._run_file_task(_write_cbz, _after_write, stop)

            def _after_write(written_signature, error):
                _end_conversion()
                if isinstance(error, _FileTaskStopped):
                    return _finish(None)
                if error is not None:
                    self._show_error(lambda err=error: _('library.convert_to_cbz_error_message', error=err))
                    return _finish(None)
                self._offer_source_deletion(db, source_id, source_path, new_path,
                                            len(cbz_members(entries)), written_signature,
                                            source_signature, on_done=_finish)

            # Page à la somme de contrôle fausse : le CBZ lui en donnerait une
            # neuve, et l'altération ne serait plus détectable après la
            # suppression de l'original
            _confirm_altered_pages_qt(self, _on_altered_pages_answered, entries)

        def _on_load_finished_guarded(entries, errors, actual_filepath):
            # Une conversion se termine toujours : les commandes resteraient
            # sinon grisées jusqu'à la fermeture de l'application
            try:
                _on_load_finished(entries, errors, actual_filepath)
            except Exception:
                _end_conversion()
                raise

        worker.progress.connect(_on_progress)
        worker.load_finished.connect(_on_load_finished_guarded)
        worker.error.connect(_on_error)
        worker.cancelled.connect(_on_cancelled)
        worker.need_ext_dialog.connect(_on_need_ext_dialog)
        worker.file_renamed.connect(_on_file_renamed)
        worker.start()

    def _offer_source_deletion(self, db, source_id, source_path, new_path, expected_count,
                               written_signature, source_signature, on_done=None):
        """Après la conversion d'un fichier seul en CBZ (archive :
        _convert_file_to_cbz ; PDF ou image : _convert_single_by_batch) :
        SaveSuccessDialog « Supprimer l'original ? ». Oui : CBZ inchangé
        depuis son écriture (written_signature), original inchangé depuis la
        lecture de ses pages (source_signature) et CBZ relu entièrement
        (expected_count fichiers), puis original à la Corbeille
        (reread_then_delete_source). La base est ensuite mise à jour (CBZ
        ajouté, ligne de l'original retirée s'il a été supprimé), si elle
        est toujours celle de la conversion. on_done(new_path) à la fin."""
        from modules.qt.converted_cbz import (ConvertedCbzChangedError, OriginalChangedError,
                                              reread_then_delete_source)
        from modules.qt.file_operations_qt import SaveSuccessDialog, _claim_files_for_write
        from modules.qt.utils import WrittenFileCheckError

        def _index_result(deleted_old):
            # Base fermée ou remplacée pendant la conversion : le fichier
            # est converti, mais ni elle ni le tableau (qui montre une
            # autre base) ne sont touchés.
            if db is not None and db is self._db:
                db.reindex_files([new_path])
                removed_id = source_id if deleted_old else None
                if removed_id is not None:
                    db.remove_by_id(removed_id)
                self._refresh_row_after_convert(removed_id, new_path)
            if on_done is not None:
                on_done(new_path)

        def _after_delete(claims_delete, _result, delete_error):
            claims_delete.release_all()
            if isinstance(delete_error, WrittenFileCheckError):
                self._show_error(lambda err=delete_error: str(err))
            elif isinstance(delete_error, (ConvertedCbzChangedError, OriginalChangedError)):
                self._show_error(lambda err=delete_error: str(err), play_sound=False,
                                 title='messages.errors.original_kept_title')
            elif delete_error is not None:
                self._show_error(lambda err=str(delete_error):
                                 _('messages.errors.delete_error', error=err))
            _index_result(delete_error is None)

        def _after_choice(delete_original: bool):
            if not delete_original:
                return _index_result(False)
            # La question a pu attendre : un lot a pu prendre la source
            # entre-temps, et la lirait pendant sa mise à la Corbeille
            claims_delete = _claim_files_for_write(self, [source_path])
            if claims_delete is None:
                return _index_result(False)
            # CBZ inchangé depuis son écriture et relu, puis Corbeille
            self._run_file_task(
                lambda: reread_then_delete_source(new_path, expected_count, source_path,
                                                  written_signature=written_signature,
                                                  source_signature=source_signature),
                lambda result, delete_error: _after_delete(claims_delete, result, delete_error),
                threading.Event())

        SaveSuccessDialog(
            self,
            "messages.info.cbz_converted.title",
            "messages.info.cbz_converted.message",
            new_path,
            "messages.info.cbz_converted.question",
            on_done=_after_choice,
            question_kwargs={"ext": os.path.splitext(source_path)[1].lstrip(".").upper()},
            trash_path=source_path,
        )

    def _convert_single_by_batch(self, comic_id, path):
        """Un PDF ou une image seul : converti en CBZ par le lot de son type,
        sans fenêtre de confirmation ni suppression de l'original
        (batch_dialogs_qt.convert_single_file_to_cbz : même lecture, pages
        non modifiées, aucune question de qualité), puis, comme pour une
        archive seule, « Supprimer l'original ? » (_offer_source_deletion).
        Échec, ou PDF protégé par un mot de passe propriétaire (jamais
        supprimé) : résumé du lot (erreurs, journal) à la place."""
        from modules.qt import batch_dialogs_qt as batches
        db = self._db
        kept = {}
        self._batch_chain_running = True
        self._update_file_commands()

        def _done(new_files, summary):
            self._batch_chain_running = False
            self._update_file_commands()
            if new_files is None:
                return                      # refusé : un autre lot traite le fichier
            new_path = next((p for p in new_files if p in kept), None)
            if new_path is None:
                self._index_after_batch(db, [], new_files)
                batches.show_chain_summary(self, [summary])
                return
            expected_count, written_signature, source_signature = kept[new_path]
            self._offer_source_deletion(db, comic_id, path, new_path, expected_count,
                                        written_signature, source_signature)

        batches.convert_single_file_to_cbz(self, path, self._batch_callbacks(), kept,
                                           on_finished=_done)

    def _refresh_row_after_convert(self, old_id: int | None, new_abs_path: str):
        """Rafraîchit la bibliothèque après conversion CBZ : retire la ligne
        de l'ancien fichier (s'il a été supprimé, old_id fourni) et ajoute/
        met à jour la ligne du nouveau .cbz. Le nouveau fichier a forcément
        un id différent (relative_path a changé)."""
        db = self._db
        fresh_row = db.get_by_filepath(new_abs_path)
        if not fresh_row:
            return
        new_id = fresh_row['id']
        key_map = {f: k for k, f in _ALL_COLUMNS}
        visible = [(key_map[f], f) for f in self._visible_cols if f in key_map]

        # _rows (lu par l'aperçu et les menus) : souvent la même liste que
        # _main_rows, qui est remplacée ici et doit le rester
        rows_are_main = self._rows is self._main_rows
        if old_id is not None:
            self._main_rows = [r for r in self._main_rows if r['id'] != old_id]
        found = False
        for i, r in enumerate(self._main_rows):
            if r['id'] == new_id:
                self._main_rows[i] = fresh_row
                found = True
        if not found:
            self._main_rows.append(fresh_row)
        if rows_are_main:
            self._rows = self._main_rows

        def _patch_tbl(tbl):
            # Tri suspendu : sinon la ligne change de place dès que la colonne de
            # tri reçoit sa valeur, et ses colonnes suivantes s'écrivent sur une
            # autre ligne
            hdr = tbl.horizontalHeader()
            sort_col = hdr.sortIndicatorSection()
            sort_order = hdr.sortIndicatorOrder()
            tbl.setSortingEnabled(False)
            rows_to_delete = []
            for row_idx in range(tbl.rowCount()):
                item0 = tbl.item(row_idx, 0)
                if item0 is not None and old_id is not None and item0.data(Qt.UserRole) == old_id:
                    rows_to_delete.append(row_idx)
            for row_idx in reversed(rows_to_delete):
                tbl.removeRow(row_idx)

            updated = False
            for row_idx in range(tbl.rowCount()):
                item0 = tbl.item(row_idx, 0)
                if item0 is None or item0.data(Qt.UserRole) != new_id:
                    continue
                updated = True
                for c, (_k, col) in enumerate(visible):
                    val = fresh_row[col] if col in fresh_row.keys() else None
                    tbl.setItem(row_idx, c, self._make_cell_item(col, val, new_id))
            if not updated:
                row_idx = tbl.rowCount()
                tbl.insertRow(row_idx)
                for c, (_k, col) in enumerate(visible):
                    val = fresh_row[col] if col in fresh_row.keys() else None
                    tbl.setItem(row_idx, c, self._make_cell_item(col, val, new_id))
            tbl.setSortingEnabled(True)
            tbl.sortByColumn(sort_col, sort_order)

        _patch_tbl(self._table)
        if not rows_are_main:
            if old_id is not None:
                self._rows = [r for r in self._rows if r['id'] != old_id]
            found = False
            for i, r in enumerate(self._rows):
                if r['id'] == new_id:
                    self._rows[i] = fresh_row
                    found = True
            if not found:
                self._rows.append(fresh_row)
        if self._filter_active:
            _patch_tbl(self._filter_table)

    def _comicinfo_editor_open(self) -> bool:
        from shiboken6 import isValid
        editor = self._comicinfo_editor
        return editor is not None and isValid(editor) and editor.isVisible()

    def _bring_comicinfo_editor_to_front(self) -> bool:
        """Un seul éditeur de ComicInfo.xml dans la Bibliothèque : deux, ouverts
        sur le même comic, partiraient de la même version, et le dernier enregistré
        effacerait l'autre sans rien dire. True si un éditeur était déjà ouvert."""
        if not self._comicinfo_editor_open():
            return False
        self._comicinfo_editor.raise_()
        self._comicinfo_editor.activateWindow()
        return True

    def _on_comicinfo_editor_closed(self, _result=None):
        self._comicinfo_editor = None
        self._update_file_commands()

    def _action_edit_comicinfo(self):
        if not self._db or self._is_loading() or self._file_task_running():
            return
        if self._bring_comicinfo_editor_to_front():
            return
        if not self._selection_has_comicinfo():
            return
        ids = self._selected_ids()
        abs_path = self._db.get_absolute_path(ids[0])
        if not abs_path or not os.path.isfile(abs_path):
            return

        # Édition ComicInfo.xml limitée aux .cbz (écriture directe en zipfile) :
        # pour les autres formats d'archive, convertir d'abord en .cbz puis
        # ouvrir l'éditeur sur le nouveau fichier.
        if os.path.splitext(abs_path)[1].lower() != '.cbz':
            def _after_convert(new_path):
                if new_path:
                    self._open_comicinfo_editor(new_path)
            self._convert_file_to_cbz(abs_path, old_id=ids[0], on_done=_after_convert)
            return

        self._open_comicinfo_editor(abs_path)

    def _open_comicinfo_editor(self, abs_path: str):
        # Conversion préalable : un éditeur a pu s'ouvrir pendant qu'elle tournait
        if self._bring_comicinfo_editor_to_front():
            return
        db = self._db

        # Lit le ComicInfo.xml (à la racine ou dans le dossier des pages,
        # comic_info.comic_info_member) directement depuis l'archive, par le
        # lecteur commun : par son ZipInfo (jamais par nom : homonymes), avec
        # la limite de taille de tous les lecteurs
        from modules.qt.archive_members import open_archive
        from modules.qt.comic_info import comic_info_member
        xml_bytes = None
        xml_name = "ComicInfo.xml"
        try:
            with open_archive(abs_path, "CBZ") as archive:
                member = comic_info_member(archive.files(), lambda m: m.name)
                if member is not None:
                    xml_bytes = archive.read(member)
                    xml_name = member.name
        except Exception as e:
            # Archive ou ComicInfo.xml illisible : la commande ne doit pas
            # sembler ne rien faire
            from modules.qt.read_errors import read_error_text
            raw = str(e) or type(e).__name__
            self._show_error(lambda f=os.path.basename(abs_path), r=raw:
                             _('library.comicinfo_read_failed', file=f, error=read_error_text(r)),
                             play_sound=False)
            return
        if xml_bytes is None:
            # Fichier modifié depuis le dernier scan de la Bibliothèque
            self._show_error(lambda f=os.path.basename(abs_path):
                             _('library.comicinfo_missing', file=f), play_sound=False)
            return

        # Crée un entry factice pour la fenêtre d'édition
        entry = {"orig_name": xml_name, "bytes": xml_bytes}

        # Panneau virtuel bibliothèque : vrai AppState (images_data +
        # comic_metadata), sans canvas ni fenêtre, pour que la fenêtre
        # d'édition puisse calculer le nombre de pages réel
        from modules.qt.virtual_library_panel import VirtualLibraryPanel
        virtual_panel = VirtualLibraryPanel()
        virtual_panel.open_from_file(abs_path)
        virtual_state = virtual_panel.state

        def _on_edit_done(_new_filename: str, new_xml_bytes: bytes):
            # xml_name : son nom dans l'archive, dossier des pages compris. L'éditeur
            # rend toujours « ComicInfo.xml » : il serait déplacé à la racine.
            self._rewrite_comicinfo_in_cbz(abs_path, xml_name, new_xml_bytes,
                                           on_done=_after_edit_written)

        def _after_edit_written(written: bool):
            if not written:
                return

            # Base fermée ou remplacée pendant l'édition : fichier réécrit,
            # mais le tableau affiche une autre base.
            if db is None or db is not self._db:
                return

            # Réindexe uniquement ce fichier dans la DB
            db.reindex_files([abs_path])

            # Rafraîchit les cellules du tableau sans recréer le tableau
            fresh_row = db.get_by_filepath(abs_path)
            if not fresh_row:
                return
            fresh = {fresh_row['id']: fresh_row}

            key_map = {f: k for k, f in _ALL_COLUMNS}
            visible = [(key_map[f], f) for f in self._visible_cols if f in key_map]

            for i, r in enumerate(self._main_rows):
                if r['id'] in fresh:
                    self._main_rows[i] = fresh[r['id']]

            def _patch_tbl(tbl):
                hdr = tbl.horizontalHeader()
                sort_col = hdr.sortIndicatorSection()
                sort_order = hdr.sortIndicatorOrder()
                tbl.setSortingEnabled(False)
                for row_idx in range(tbl.rowCount()):
                    item0 = tbl.item(row_idx, 0)
                    if item0 is None:
                        continue
                    comic_id = item0.data(Qt.UserRole)
                    if comic_id not in fresh:
                        continue
                    row = fresh[comic_id]
                    for c, (_k, col) in enumerate(visible):
                        val = row[col] if col in row.keys() else None
                        tbl.setItem(row_idx, c, self._make_cell_item(col, val, comic_id))
                tbl.setSortingEnabled(True)
                tbl.sortByColumn(sort_col, sort_order)

            _patch_tbl(self._table)
            # _rows (lu par l'aperçu) n'est pas toujours _main_rows : liste
            # filtrée, ou copie après une suppression
            if self._rows is not self._main_rows:
                for i, r in enumerate(self._rows):
                    if r['id'] in fresh:
                        self._rows[i] = fresh[r['id']]
            if self._filter_active:
                _patch_tbl(self._filter_table)
            # Aperçu (couverture, chemin, métadonnées) du comic édité s'il est
            # encore le seul sélectionné : il n'est sinon relu qu'au
            # changement de sélection
            if self._selected_ids() == [fresh_row['id']]:
                self._on_selection_changed()

        from modules.qt.comicinfo_dialog_qt import show_comicinfo_edit_dialog
        self._comicinfo_editor = show_comicinfo_edit_dialog(self, entry, _on_edit_done, virtual_state)
        self._comicinfo_editor.finished.connect(self._on_comicinfo_editor_closed)
        self._update_file_commands()

    def _action_fetch_metadata(self):
        if not self._db or not self._parent_panel or self._is_loading() or self._file_task_running():
            return
        ids = self._selected_ids()
        if not ids:
            return
        files = []
        for comic_id in ids:
            path = self._db.get_absolute_path(comic_id)
            if path and os.path.isfile(path):
                files.append(path)
        if not files:
            return

        db = self._db
        files_snapshot = list(files)

        def _on_batch_complete():
            # Base fermée ou remplacée pendant le lot : rien à réindexer ici.
            if db is not self._db:
                return
            try:
                db.reindex_files(files_snapshot)

                key_map = {f: k for k, f in _ALL_COLUMNS}
                visible = [(key_map[f], f) for f in self._visible_cols if f in key_map]

                # Récupère les rows fraîches pour les fichiers reindexés
                # et construit un dict id → row
                fresh = {}
                for fp in files_snapshot:
                    row = db.get_by_filepath(fp)
                    if row:
                        fresh[row['id']] = row

                if not fresh:
                    return

                # Met à jour _main_rows en place
                for i, r in enumerate(self._main_rows):
                    if r['id'] in fresh:
                        self._main_rows[i] = fresh[r['id']]

                def _patch_tbl(tbl, fresh_dict):
                    hdr = tbl.horizontalHeader()
                    sort_col = hdr.sortIndicatorSection()
                    sort_order = hdr.sortIndicatorOrder()
                    tbl.setSortingEnabled(False)
                    for row_idx in range(tbl.rowCount()):
                        item0 = tbl.item(row_idx, 0)
                        if item0 is None:
                            continue
                        comic_id = item0.data(Qt.UserRole)
                        if comic_id not in fresh_dict:
                            continue
                        row = fresh_dict[comic_id]
                        for c, (_k, col) in enumerate(visible):
                            val = row[col] if col in row.keys() else None
                            tbl.setItem(row_idx, c, self._make_cell_item(col, val, comic_id))
                    tbl.setSortingEnabled(True)
                    tbl.sortByColumn(sort_col, sort_order)

                # Met à jour les cellules dans _table (tableau principal)
                _patch_tbl(self._table, fresh)

                # _rows (lu par l'aperçu) n'est pas toujours _main_rows : liste
                # filtrée, ou copie après une suppression
                if self._rows is not self._main_rows:
                    for i, r in enumerate(self._rows):
                        if r['id'] in fresh:
                            self._rows[i] = fresh[r['id']]
                # Met à jour les cellules dans _filter_table si filtre actif
                if self._filter_active:
                    _patch_tbl(self._filter_table, fresh)
                self._update_fetch_meta_button()
                # Aperçu du comic s'il est le seul sélectionné : il n'est sinon
                # relu qu'au changement de sélection
                selected = self._selected_ids()
                if len(selected) == 1 and selected[0] in fresh:
                    self._on_selection_changed()
            except Exception:
                pass  # repli : le tableau garde les anciennes valeurs jusqu'au prochain scan

        from modules.qt.batch_metadata_dialog_qt import show_batch_metadata_dialog
        callbacks = self._parent_panel._get_batch_callbacks()
        callbacks['on_batch_complete'] = _on_batch_complete
        show_batch_metadata_dialog(self, files, [], callbacks)

    def _action_check_updates_library(self):
        """Point d'entrée menu contextuel : vérifie les mises à jour ComicVine
        du comic sélectionné (has_comicinfo=True + URL d'issue exploitable),
        sans ouvrir de panneau MosaicView. Lit le ComicInfo.xml via
        VirtualLibraryPanel, réutilise show_comicvine_update_check, puis
        réécrit directement le fichier sur disque si l'utilisateur valide."""
        if not self._db or self._is_loading() or self._file_task_running():
            return
        ids = self._selected_ids()
        if len(ids) != 1:
            return
        old_id = ids[0]
        abs_path = self._db.get_absolute_path(old_id)
        if not abs_path or not os.path.isfile(abs_path):
            return
        # Base de départ : les callbacks différés (conversion, réponse de
        # l'utilisateur) ne réindexent que si elle est encore ouverte.
        db = self._db

        def _proceed(cbz_path: str, comic_id: int):
            from modules.qt.virtual_library_panel import VirtualLibraryPanel
            virtual_panel = VirtualLibraryPanel()
            if not virtual_panel.open_from_file(cbz_path):
                return
            state = virtual_panel.state

            from modules.qt.comic_info import get_source_comicvine_issue_id
            issue_id = get_source_comicvine_issue_id(state.comic_metadata)
            if not issue_id:
                return

            from modules.qt.config_manager import get_config_manager
            cfg = get_config_manager()
            api_key = cfg.get_comicvine_api_key()
            if not api_key:
                from modules.qt.comicvine_apikey_dialog_qt import show_apikey_dialog
                dlg = show_apikey_dialog(self, cfg)
                dlg.accepted.connect(lambda: _proceed(cbz_path, comic_id))
                return

            def _on_updates_applied():
                self._write_comicinfo_and_reindex(cbz_path, state, db=db)

            from modules.qt.comicvine_update_check_qt import show_comicvine_update_check
            show_comicvine_update_check(self, state, api_key, issue_id,
                                        on_done=_on_updates_applied)

        if os.path.splitext(abs_path)[1].lower() != '.cbz':
            def _after_convert(new_path):
                if new_path and self._db is db:
                    fresh_row = self._db.get_by_filepath(new_path)
                    if fresh_row:
                        _proceed(new_path, fresh_row['id'])
            self._convert_file_to_cbz(abs_path, old_id=old_id, on_done=_after_convert)
            return

        _proceed(abs_path, old_id)

    def _rewrite_comicinfo_in_cbz(self, abs_path: str, xml_name: str, xml_bytes: bytes, on_done=None):
        """Réécrit le CBZ `abs_path` avec ce ComicInfo.xml à la place de l'ancien,
        hors du thread de l'interface (_run_file_task).

        Écriture par l'écrivain commun (converted_cbz.write_cbz) : place libre
        vérifiée avant d'écrire, temporaire du dossier contrôlé avant de
        remplacer l'original ; en cas d'échec, le CBZ d'origine reste intact
        et l'erreur est affichée. on_done(True) si le CBZ a été réécrit,
        on_done(False) sinon, sur le thread de l'interface."""
        from modules.qt.converted_cbz import write_cbz
        from modules.qt.utils import zip_compression_kwargs
        from modules.qt.config_manager import get_config_manager as _gcm
        from modules.qt.comic_info import (annex_comic_info_name, comic_info_member,
                                           comic_info_strictly_readable, is_comic_info_name)
        from modules.qt.archive_loader import _check_member_size
        # Nom de la copie d'un ancien ComicInfo.xml abîmé, gardé tel quel dans
        # l'archive (même règle que comic_info.replace_comic_info_bytes)
        backup_name = []
        comp_level = _gcm().get_zip_compression_level()
        stop = threading.Event()

        def _needed(zin):
            """Majorant de la taille du CBZ réécrit (comme
            utils.estimate_cbz_size) : chaque membre non compressé avec ses
            en-têtes, le nouveau ComicInfo.xml en plus (l'ancien, gardé en
            annexe s'il est abîmé, est déjà compté), le commentaire."""
            def headers(name):
                return 100 + 2 * len(name.encode("utf-8"))
            return (22 + len(zin.comment) + len(xml_bytes) + headers(xml_name)
                    + sum(i.file_size + headers(i.filename) for i in zin.infolist()))

        def _write():
            # Noms réels des membres (open_zip) : réécrits ici avec le drapeau
            # UTF-8, un nom mal lu le resterait définitivement
            from modules.qt.archive_names import open_zip, read_zip_member
            with open_zip(abs_path) as zin:
                needed = _needed(zin)
            # Contrôle de la structure du CBZ produit avant qu'il ne remplace
            # l'original (check_structure), comme pour un enregistrement
            # depuis un panneau. Original refermé (zin, sorti en premier du
            # `with`) avant que le temporaire prenne sa place : Windows refuse
            # de remplacer un fichier ouvert.
            with write_cbz(abs_path, reread=False, check_structure=True,
                           before_write=lambda: _stop_if_asked(stop), needed=needed,
                           **zip_compression_kwargs(comp_level)) as zout, \
                 open_zip(abs_path) as zin:
                # Commentaire d'archive (métadonnées ComicBookInfo) conservé
                zout.comment = zin.comment
                taken = {i.filename.lower() for i in zin.infolist()}
                # ComicInfo.xml de la BD : à la racine, ou dans le dossier de
                # ses pages (comic_info_member), réécrit à sa place
                main = comic_info_member((i for i in zin.infolist() if not i.is_dir()),
                                         lambda i: i.filename)
                for item in zin.infolist():
                    _stop_if_asked(stop)
                    if item is main:
                        zout.writestr(xml_name, xml_bytes)
                        # Ancien ComicInfo.xml lisible seulement réparé :
                        # gardé intact sous un nom d'annexe libre
                        _check_member_size(item.file_size)
                        old = read_zip_member(zin, item)
                        if not comic_info_strictly_readable(old) and old != xml_bytes:
                            name = annex_comic_info_name(item.filename, taken)
                            taken.add(name.lower())
                            zout.writestr(name, old)
                            backup_name[:] = [name]
                    elif is_comic_info_name(item.filename):
                        # Autre ComicInfo.xml à la racine : une BD n'en a qu'un.
                        # Gardé sous un nom d'annexe, comme à l'ouverture dans un
                        # panneau (comic_info.name_incoming_comic_infos).
                        _check_member_size(item.file_size)
                        name = annex_comic_info_name(item.filename, taken)
                        taken.add(name.lower())
                        zout.writestr(name, read_zip_member(zin, item))
                    else:
                        # Lecture par ZipInfo, jamais par nom : read(nom) rend
                        # le contenu du dernier homonyme pour chacun d'eux.
                        # Taille annoncée contrôlée avant lecture : un membre
                        # géant serait sinon chargé entier en mémoire ;
                        # refusé, l'original reste intact (message d'erreur).
                        _check_member_size(item.file_size)
                        zout.writestr(item, read_zip_member(zin, item))
                if main is None:
                    # Aucun ComicInfo.xml dans l'archive : ajouté, jamais oublié
                    zout.writestr(xml_name, xml_bytes)

        def _finish(written):
            if on_done is not None:
                on_done(written)

        # Fichier traité par un lot (conversion, import des métadonnées) :
        # refusé, le lot le réécrirait ou le supprimerait pendant l'écriture.
        from modules.qt.file_operations_qt import _claim_files_for_write
        claims = _claim_files_for_write(self, [abs_path])
        if claims is None:
            return _finish(False)

        def _after_write(_result, error):
            claims.release_all()
            if isinstance(error, _FileTaskStopped):
                return _finish(False)
            if error is not None:
                from modules.qt.dialogs_qt import ErrorDialog
                ErrorDialog(self,
                            "messages.errors.save_failed.title",
                            lambda err=error: _("messages.errors.save_failed.message", error=err),
                            play_sound=True).show_nonmodal()
                return _finish(False)
            if backup_name:
                from modules.qt.dialogs_qt import InfoDialog
                self._show_dialog(InfoDialog(
                    self, "dialogs.comicinfo_repaired.title",
                    lambda n=backup_name[0]: _("dialogs.comicinfo_repaired.message", name=n)))
            _finish(True)

        self._run_file_task(_write, _after_write, stop)

    def _write_comicinfo_and_reindex(self, abs_path: str, state, db=None):
        """Réécrit le ComicInfo.xml (déjà mis à jour en mémoire dans
        state.images_data par write_comic_metadata_from_scraper) directement
        dans l'archive .cbz sur disque, puis réindexe la ligne bibliothèque.
        Même pattern que _open_comicinfo_editor._on_edit_done.

        db : base ouverte au lancement de l'action. Le fichier est réécrit
        dans tous les cas ; la réindexation et la mise à jour du tableau
        n'ont lieu que si cette base est toujours celle de la fenêtre."""
        from modules.qt.comic_info import comic_info_entry
        xml_entry = comic_info_entry(state)
        if not xml_entry or xml_entry.get('bytes') is None:
            return

        if db is None:
            db = self._db
        self._rewrite_comicinfo_in_cbz(
            abs_path, xml_entry['orig_name'], xml_entry['bytes'],
            on_done=lambda written: written and self._reindex_after_comicinfo_write(abs_path, db))

    def _reindex_after_comicinfo_write(self, abs_path: str, db):
        if db is None or db is not self._db:
            return
        db.reindex_files([abs_path])

        fresh_row = db.get_by_filepath(abs_path)
        if not fresh_row:
            return
        fresh = {fresh_row['id']: fresh_row}

        key_map = {f: k for k, f in _ALL_COLUMNS}
        visible = [(key_map[f], f) for f in self._visible_cols if f in key_map]

        for i, r in enumerate(self._main_rows):
            if r['id'] in fresh:
                self._main_rows[i] = fresh[r['id']]

        def _patch_tbl(tbl):
            hdr = tbl.horizontalHeader()
            sort_col = hdr.sortIndicatorSection()
            sort_order = hdr.sortIndicatorOrder()
            tbl.setSortingEnabled(False)
            for row_idx in range(tbl.rowCount()):
                item0 = tbl.item(row_idx, 0)
                if item0 is None:
                    continue
                comic_id = item0.data(Qt.UserRole)
                if comic_id not in fresh:
                    continue
                row = fresh[comic_id]
                for c, (_k, col) in enumerate(visible):
                    val = row[col] if col in row.keys() else None
                    tbl.setItem(row_idx, c, self._make_cell_item(col, val, comic_id))
            tbl.setSortingEnabled(True)
            tbl.sortByColumn(sort_col, sort_order)

        _patch_tbl(self._table)
        # _rows (lu par l'aperçu) n'est pas toujours _main_rows : liste filtrée,
        # ou copie après une suppression
        if self._rows is not self._main_rows:
            for i, r in enumerate(self._rows):
                if r['id'] in fresh:
                    self._rows[i] = fresh[r['id']]
        if self._filter_active:
            _patch_tbl(self._filter_table)
        self._update_fetch_meta_button()
        # Aperçu du comic s'il est encore le seul sélectionné : il n'est sinon
        # relu qu'au changement de sélection
        if self._selected_ids() == [fresh_row['id']]:
            self._on_selection_changed()

    def _action_export(self):
        if self._is_loading():
            return
        if not self._rows:
            self._show_error(lambda: _('library.export_no_data'), play_sound=False)
            return
        default_name = (self._db.name if self._db else '') + '.xlsx'
        ask_save_file(self, 'library.export_save_title', default_name,
                      [file_filter("dialogs.file_filters.ext_files", "*.xlsx", ext="XLSX")],
                      lambda path: self._export_to(path) if path else None,
                      center_on=self._dialog_anchor())

    def _export_to(self, path):
        """Suite de _action_export, une fois le fichier choisi (réponse
        différée : la liste a pu se vider ou un chargement démarrer)."""
        if self._is_loading() or not self._rows:
            return
        if not path.lower().endswith('.xlsx'):
            path += '.xlsx'
        from modules.qt.canvas_overlay_qt import show_canvas_text as _show_ct, hide_canvas_text as _hide_ct
        _export_holder = [None]
        total_rows = len(self._rows)
        try:
            import openpyxl
            from openpyxl.styles import Font as XLFont, PatternFill, Alignment, Border, Side, GradientFill
            from openpyxl.utils import get_column_letter
            wb = openpyxl.Workbook()
            ws = wb.active

            all_fields = [f for _k, f in _ALL_COLUMNS]
            headers    = [_wt(k) for k, _f in _ALL_COLUMNS]

            # Couleurs (thème clair fixe — indépendant du thème app)
            COLOR_HEADER_BG = "D0D8E8"   # bleu-gris clair, proche toolbar_bg
            COLOR_HEADER_FG = "000000"
            COLOR_ROW_ALT   = "F2F4F8"   # gris très clair pour lignes paires
            COLOR_ROW_NORM  = "FFFFFF"
            COLOR_BORDER    = "AAAAAA"

            thin = Side(style='thin', color=COLOR_BORDER)
            border = Border(left=thin, right=thin, top=thin, bottom=thin)

            header_fill = PatternFill("solid", fgColor=COLOR_HEADER_BG)
            alt_fill    = PatternFill("solid", fgColor=COLOR_ROW_ALT)
            norm_fill   = PatternFill("solid", fgColor=COLOR_ROW_NORM)

            visible_set = set(self._visible_cols)
            has_hidden  = any(f not in visible_set for f in all_fields)
            n_cols      = len(all_fields)

            # Ligne 1 : note sur les colonnes cachées (si applicable), fusionnée
            if has_hidden:
                note_text = _wt('library.export_hidden_cols_note').replace('\n', '  ')
                ws.append([note_text] + [''] * (n_cols - 1))
                ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n_cols)
                note_cell = ws.cell(row=1, column=1)
                note_cell.font      = XLFont(italic=True, color="888888")
                note_cell.alignment = Alignment(horizontal='left', vertical='center', wrap_text=True)
                ws.row_dimensions[1].height = 30
                data_start = 3   # en-têtes ligne 2, données ligne 3+
            else:
                data_start = 2   # en-têtes ligne 1, données ligne 2+

            # En-têtes
            ws.append(headers)
            header_row = data_start - 1
            for col_idx, cell in enumerate(ws[header_row], start=1):
                cell.font      = XLFont(bold=True, color=COLOR_HEADER_FG)
                cell.fill      = header_fill
                cell.alignment = Alignment(horizontal='center', vertical='center')
                cell.border    = border

            # Gel de la ligne d'en-têtes
            ws.freeze_panes = f"A{data_start}"

            # Données
            step = max(1, total_rows // 100)
            for r_idx, row in enumerate(self._rows, start=data_start):
                data = []
                for field in all_fields:
                    val = row[field] if field in row.keys() else None
                    if val is None:
                        data.append('')
                    elif field == 'is_read':
                        data.append('✓' if val else '')
                    elif field == 'file_size':
                        try:
                            data.append(int(val))
                        except (ValueError, TypeError):
                            data.append(val)
                    elif field == 'relative_path':
                        master = self._db.get_master_dir() if self._db else None
                        abs_path = os.path.normpath(os.path.join(master, val)) if master else val
                        data.append(os.path.dirname(abs_path))
                    else:
                        data.append(str(val) if val is not None else '')
                ws.append(data)
                _excel_text_cells(ws[r_idx])
                fill = alt_fill if (r_idx - data_start) % 2 == 0 else norm_fill
                for cell in ws[r_idx]:
                    cell.fill      = fill
                    cell.alignment = Alignment(vertical='center')
                    cell.border    = border
                real_idx = r_idx - data_start + 1
                if total_rows > 0 and real_idx % step == 0:
                    pct = int(real_idx * 80 / total_rows)
                    _show_ct(self._right_panel,
                             _('library.export_progress', current=real_idx, total=total_rows, percent=pct),
                             _export_holder)
                    QApplication.processEvents()

            # Largeur des colonnes : ajustée au contenu (min 6, max 50)
            for col_idx, field in enumerate(all_fields, start=1):
                col_letter = get_column_letter(col_idx)
                max_len = len(headers[col_idx - 1])
                for row in self._rows:
                    val = row[field] if field in row.keys() else None
                    if val is not None:
                        max_len = max(max_len, len(str(val)))
                ws.column_dimensions[col_letter].width = max(6, min(max_len + 2, 50))

            # Colonnes cachées
            for col_idx, field in enumerate(all_fields, start=1):
                col_letter = get_column_letter(col_idx)
                if field not in visible_set:
                    ws.column_dimensions[col_letter].hidden = True

            # Filtre automatique sur la ligne d'en-têtes
            ws.auto_filter.ref = (
                f"A{header_row}:{get_column_letter(n_cols)}{header_row}"
            )

            _show_ct(self._right_panel, _('library.export_saving'), _export_holder)
            QApplication.processEvents()
            wb.save(path)
            _hide_ct(self._right_panel, _export_holder)
            count = len(self._rows)
            from modules.qt.dialogs_qt import InfoDialog
            from modules.qt.state import get_current_theme as _gct
            def _export_msg(c=count, p=path):
                theme = _gct()
                link_color = theme.get('link', '#4a9eff')
                p_esc = p.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
                full = _('library.export_success', count=c, path=p_esc)
                # Remplace le chemin en clair par un lien cliquable
                full_html = full.replace(
                    p_esc,
                    f'<a href="file" style="color:{link_color};">{p_esc}</a>'
                )
                return full_html
            dlg = InfoDialog(self,
                             'library.export_save_title',
                             _export_msg, rich_text=True)
            dlg._lbl.linkActivated.connect(
                lambda _url, p=path: _explorer_select(p.replace('/', '\\')))
            dlg.show_nonmodal()
        except Exception as e:
            _hide_ct(self._right_panel, _export_holder)
            self._show_error(lambda err=str(e): _('library.export_error', error=err))

    def _show_error(self, msg, play_sound: bool = True,
                    title: str = 'library.open_file_error_title'):
        """msg : str figée (jamais retraduite si la langue change pendant que
        l'erreur est affichée) ou callable () -> str (retraduite correctement).
        Préférer un lambda quand msg vient d'une clé de traduction.
        title : clé du titre de la fenêtre."""
        from modules.qt.dialogs_qt import ErrorDialog
        dlg = ErrorDialog(self, title, msg, play_sound=play_sound)
        self._show_dialog(dlg)
