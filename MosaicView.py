"""
MosaicView — version PySide6
Point d'entrée principal.

Architecture :
  - MosaicView.py     : fenêtre principale, layout, wiring des modules
  - modules/qt/panel_widget.py : panneau autonome (toolbar + canvas + menubar + statusbar)
  - modules/qt/       : modules UI Qt (canvas, menubar, toolbar, dialogs…)
  - modules/          : modules logique métier (state, entries, localization…)
"""

__version__ = "1.12.4"

import sys
import os
import re

# ── Limite PIL ────────────────────────────────────────────────────────────────
from PIL import Image
# Limite réelle : 1 milliard de pixels. Pillow ne refuse une image
# (DecompressionBombError, page « trop grande ») qu'au-delà du double de cette
# valeur ; entre 500 millions et 1 milliard, il n'émet qu'un avertissement et
# l'image s'ouvre. Valeur gardée pour les très grands scans.
Image.MAX_IMAGE_PIXELS = 500_000_000
# Seuls les formats d'image gérés sont reconnus à l'ouverture (jamais EPS,
# rendu par Ghostscript) — voir archive_names.restrict_pillow_formats
from modules.qt.archive_names import restrict_pillow_formats
restrict_pillow_formats()
# Bloc EXIF abîmé : la console nomme la BD et la page (sans effet dans l'exe)
from modules.qt.image_warnings import install as install_image_warnings
install_image_warnings()

# ── PySide6 ───────────────────────────────────────────────────────────────────
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget,
    QHBoxLayout, QSplitter, QSplitterHandle, QFrame, QVBoxLayout,
)
from PySide6.QtCore import QTimer, Qt, QObject, QEvent, QPoint, Signal
from PySide6.QtGui import QIcon, QKeySequence, QShortcut, QPainter, QColor, QCursor

# ── Modules logique métier ────────────────────────────────────────────────────
import zipfile, rarfile, io
import threading, time, json

# PyInstaller / UnRAR
if getattr(sys, 'frozen', False):
    base_path = sys._MEIPASS
else:
    base_path = os.path.dirname(os.path.abspath(__file__))

unrar_path = os.path.join(base_path, 'unrar', 'UnRAR.exe')
if not os.path.exists(unrar_path):
    exe_dir = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else base_path
    unrar_path = os.path.join(exe_dir, 'unrar', 'UnRAR.exe')
if os.path.exists(unrar_path):
    rarfile.UNRAR_TOOL = unrar_path
    try:
        rarfile.tool_setup(force=True)
    except rarfile.RarCannotExec:
        pass

# send2trash facultatif
try:
    from send2trash import send2trash
    SEND2TRASH_AVAILABLE = True
except ImportError:
    SEND2TRASH_AVAILABLE = False

from modules.qt.config_manager import init_config_manager, get_config_manager
from modules.qt.localization import init_localization, _
from modules.qt.font_loader import resource_path
from modules.qt.font_manager_qt import init_font_manager
from modules.qt.panel_widget import PanelWidget
from modules.qt import window_frame_qt
from modules.qt.title_bar_qt import SEPARATION_COLORS


# ═══════════════════════════════════════════════════════════════════════════════
class _EqualSplitterHandle(QSplitterHandle):
    """Double-clic sur le séparateur → remet les deux panneaux à 50/50.

    Dessine elle-même ses couleurs (SEPARATION_COLORS, communes avec son
    prolongement dans la barre de titre, title_bar_qt._SeparationGrip) : la
    feuille de style du QSplitter ne la colore que d'après la souris
    réellement au-dessus d'elle, alors qu'elle doit aussi prendre la couleur
    de survol quand c'est son prolongement qui est survolé."""

    def __init__(self, orientation, parent):
        super().__init__(orientation, parent)
        self.setAttribute(Qt.WA_Hover, True)
        self._linked_hover = False
        self._pressed = False

    def set_linked_hover(self, hovered: bool):
        """Survol du prolongement de la poignée dans la barre de titre."""
        if hovered != self._linked_hover:
            self._linked_hover = hovered
            self.update()

    def event(self, event):
        if event.type() in (QEvent.HoverEnter, QEvent.HoverLeave):
            self.update()
        return super().event(event)

    def mousePressEvent(self, event):
        # Un double-clic passe aussi par ici (QWidget.mouseDoubleClickEvent
        # appelle mousePressEvent) ; celui que _open_split envoie seul, pour
        # remettre la séparation à 50/50, n'est suivi d'aucun relâchement :
        # compté comme un appui, il laisserait la poignée « appuyée ».
        if event.button() == Qt.LeftButton and event.type() == QEvent.MouseButtonPress:
            self._pressed = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._pressed = False
            self.update()
        super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        colors = SEPARATION_COLORS
        if self._pressed:
            fill = colors["pressed"]
        elif self.underMouse() or self._linked_hover:
            fill = colors["hover"]
        else:
            fill = colors["normal"]
        painter = QPainter(self)
        rect = self.rect()
        painter.fillRect(rect, QColor(fill))
        painter.setPen(QColor(colors["border"]))
        painter.drawLine(rect.left(), rect.top(), rect.left(), rect.bottom())
        painter.drawLine(rect.right(), rect.top(), rect.right(), rect.bottom())
        painter.end()

    def mouseDoubleClickEvent(self, event):
        splitter = self.splitter()
        total = sum(splitter.sizes())
        if total > 0:
            half = total // 2
            splitter.setSizes([half, total - half])
            splitter.splitterMoved.emit(half, 1)
        super().mouseDoubleClickEvent(event)


class _EqualSplitter(QSplitter):
    def createHandle(self):
        return _EqualSplitterHandle(self.orientation(), self)


# ═══════════════════════════════════════════════════════════════════════════════
class _PanelFrame(QFrame):
    """QFrame avec bordure dessinée via paintEvent — sans setStyleSheet,
    pour éviter la propagation coûteuse aux widgets enfants."""

    def __init__(self):
        super().__init__()
        self.setFrameShape(QFrame.NoFrame)
        self._active = False
        self._color  = "#3a7bd5"

    def set_active(self, active: bool, color: str):
        self._active = active
        self._color  = color

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._active:
            painter = QPainter(self)
            painter.setPen(QColor(self._color))
            # 3px solid : dessine 3 rectangles emboîtés
            r = self.rect()
            for i in range(3):
                painter.drawRect(r.adjusted(i, i, -i - 1, -i - 1))


# Fenêtre principale
# ═══════════════════════════════════════════════════════════════════════════════
class _ConfigSaveRelay(QObject):
    """Ramène sur le thread de l'interface l'échec d'écriture de la configuration."""
    failed = Signal(str)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setVisible(False)
        # Sans cadre pour Qt, avant la création de la fenêtre Windows : le
        # cadre natif lui est rendu, sans sa barre de titre, par
        # window_frame_qt.install (plus bas) ; la barre est un widget, TitleBar.
        self.setWindowFlags(self.windowFlags() | Qt.FramelessWindowHint)

        self._app_ref       = None   # assigné par main() après construction
        self._update_latest = None   # version disponible si mise à jour détectée

        # ── Config & localisation ─────────────────────────────────────────────
        init_config_manager()
        self._loc          = init_localization()
        self._font_manager = init_font_manager()

        # ── Liste des langues ─────────────────────────────────────────────────
        _fictional = {'tlh', 'tlh-piqad', 'sjn', 'sjn-tengwar', 'qya', 'qya-tengwar'}
        _fictional_order = ['tlh', 'tlh-piqad', 'sjn', 'sjn-tengwar', 'qya', 'qya-tengwar']
        _lang_code_to_name = self._loc.get_available_languages()
        _real_languages = {k: v for k, v in _lang_code_to_name.items() if k not in _fictional}
        self._language_list = [(code, name, None) for code, name in _real_languages.items()]
        for code in _fictional_order:
            if code in _lang_code_to_name:
                if code == 'tlh-piqad':
                    font_name = self._font_manager.piqad_font_name
                elif code in ('sjn-tengwar', 'qya-tengwar'):
                    font_name = self._font_manager.tengwar_font_name
                else:
                    font_name = None
                self._language_list.append((code, _lang_code_to_name[code], font_name))

        # ── Titre + icône ─────────────────────────────────────────────────────
        self.setWindowTitle("MosaicView")
        cfg = get_config_manager()
        win_size = cfg.get_window_size()
        win_pos  = cfg.get_window_position()
        if win_pos:
            from PySide6.QtCore import QRect
            self.setGeometry(QRect(win_pos['x'], win_pos['y'], win_size['width'], win_size['height']))
        else:
            from PySide6.QtWidgets import QApplication as _QApp
            from PySide6.QtCore import QRect
            screen = _QApp.primaryScreen().availableGeometry()
            x = (screen.width()  - win_size['width'])  // 2
            y = max(0, (screen.height() - win_size['height']) // 2 - 40)
            self.setGeometry(QRect(x, y, win_size['width'], win_size['height']))
        ico_path = resource_path('icons/MosaicView.ico')
        if os.path.isfile(ico_path):
            self.setWindowIcon(QIcon(ico_path))

        # ── Widget central ────────────────────────────────────────────────────
        central = QWidget()
        self.setCentralWidget(central)
        self._main_layout = QVBoxLayout(central)
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._main_layout.setSpacing(0)

        # ── Barre de titre ────────────────────────────────────────────────────
        from modules.qt.title_bar_qt import TitleBar
        self._title_bar = TitleBar(self)
        self._main_layout.addWidget(self._title_bar)

        # ── QSplitter inter-panneaux ──────────────────────────────────────────
        self._panels_splitter = _EqualSplitter(Qt.Horizontal)
        self._panels_splitter.setChildrenCollapsible(False)
        self._panels_splitter.setHandleWidth(8)
        # Couleurs dessinées par _EqualSplitterHandle.paintEvent ; la feuille
        # de style ne garde que les bordures, qui portent la poignée à 10 px
        # (largeur reprise par son prolongement dans la barre de titre).
        self._panels_splitter.setStyleSheet("""
            QSplitter::handle {
                border-left: 1px solid #666666;
                border-right: 1px solid #666666;
            }
        """)
        self._main_layout.addWidget(self._panels_splitter)

        # ── Panneau 1 (toujours présent) ──────────────────────────────────────
        self._panel = PanelWidget(
            app_ref      = None,  # sera assigné après construction dans main()
            main_window  = self,
            language_list = self._language_list,
            loc          = self._loc,
            font_manager = self._font_manager,
        )
        self._frame1 = self._wrap_in_frame(self._panel)
        self._panels_splitter.addWidget(self._frame1)
        self._title_bar.watch(self._frame1)

        # ── Panneau 2 (null tant que split inactif) ───────────────────────────
        self._panel2: PanelWidget | None = None
        self._frame2: QFrame | None = None
        self._split_active = False
        self._active_panel = self._panel

        # Configuration impossible à écrire : marque-pages, récents, clé API et
        # réglages seraient perdus à la fermeture. Averti une fois par session ;
        # save_config peut être appelée depuis un thread, d'où le signal.
        self._config_save_warned = False
        self._config_save_relay = _ConfigSaveRelay(self)
        self._config_save_relay.failed.connect(self._on_config_save_failed)
        cfg.save_failed_handler = (
            lambda e: self._config_save_relay.failed.emit(str(e) or type(e).__name__))

        # Numérisation en cours dans l'un des panneaux (fenêtre de réglages
        # ouverte OU acquisition/repli ESCL en cours) — voir skill scan,
        # section "Un seul scan à la fois entre les deux panneaux". None si
        # aucun scan en cours, sinon le PanelWidget concerné.
        self._scan_active_panel = None

        # ── Raccourcis clavier globaux ────────────────────────────────────────
        from PySide6.QtCore import Qt as _Qt
        QShortcut(QKeySequence("Ctrl+O"), self).activated.connect(lambda: self._on_comic(lambda p: p._open_file_dialog()))
        QShortcut(QKeySequence("Ctrl+Z"), self).activated.connect(lambda: self._on_comic(lambda p: p._undo_action()))
        QShortcut(QKeySequence("Ctrl+Y"), self).activated.connect(lambda: self._on_comic(lambda p: p._redo_action()))
        QShortcut(QKeySequence("Ctrl+C"), self).activated.connect(lambda: self._on_comic(lambda p: p._copy_selected()))
        QShortcut(QKeySequence("Ctrl+X"), self).activated.connect(lambda: self._on_comic(lambda p: p._cut_selected()))
        QShortcut(QKeySequence("Ctrl+V"), self).activated.connect(lambda: self._on_comic(lambda p: p._paste_ctrl_v()))
        f5 = QShortcut(QKeySequence("F5"), self)
        f5.setContext(_Qt.ApplicationShortcut)
        f5.activated.connect(lambda: self._active_panel._canvas.render_mosaic())
        QShortcut(QKeySequence("F11"),        self).activated.connect(self._toggle_fullscreen)
        QShortcut(QKeySequence("Escape"),     self).activated.connect(lambda: self._active_panel._on_escape())
        QShortcut(QKeySequence("Ctrl+Alt+T"), self).activated.connect(
            lambda: self._on_comic(lambda p: self._export_thumbnails()))
        # Commandes du menu Fichier : mêmes règles que leurs entrées
        # (menubar_qt.file_command_states), raccourci affiché dans le menu
        QShortcut(QKeySequence("Ctrl+S"), self).activated.connect(
            lambda: self._file_shortcut("save"))
        QShortcut(QKeySequence("Ctrl+Shift+S"), self).activated.connect(
            lambda: self._file_shortcut("save_as"))
        QShortcut(QKeySequence("Ctrl+W"), self).activated.connect(
            lambda: self._file_shortcut("close_file"))
        QShortcut(QKeySequence("Ctrl+P"), self).activated.connect(
            lambda: self._file_shortcut("print_all"))
        QShortcut(QKeySequence("Ctrl+Q"), self).activated.connect(self.close)
        QShortcut(QKeySequence("F1"), self).activated.connect(
            lambda: self._show_user_guide(self._active_panel))

        # ── Désactive la native QMainWindow menubar ───────────────────────────
        self.menuBar().setVisible(False)

        # ── Drag & drop entrant ───────────────────────────────────────────────
        self.setAcceptDrops(True)

        # ── Cadre Windows sans sa barre de titre ──────────────────────────────
        self._native_frame = window_frame_qt.install(self)

        # ── Restauration plein écran depuis config ────────────────────────────
        if get_config_manager().get_fullscreen():
            QTimer.singleShot(0, self._toggle_fullscreen)

        # ── Navigation TAB entre zones ────────────────────────────────────────
        from modules.qt.keyboard_nav_qt import ZoneTabNavigator
        self._tab_nav = ZoneTabNavigator(
            get_active_panel = lambda: self._active_panel,
            get_other_panel  = lambda: (self._panel2 if self._active_panel is self._panel else self._panel)
                                       if self._split_active else None,
            set_active_panel = self._set_active_panel,
        )
        QApplication.instance().installEventFilter(self)
        self._panel._menubar.installEventFilter(self)
        self.installEventFilter(self)

        # ── Restauration session (maximized / dark_mode / sidebar) ────────────
        from modules.qt.session_restore_qt import restore_session
        restore_session(self)

        # ── Restauration split depuis config ──────────────────────────────────
        if get_config_manager().get_split_active():
            QTimer.singleShot(0, self._open_split)

        # ── Indicateur de mémoire (barre de statut de chaque panneau) ─────────
        # Mesure toutes les 250 ms, affichage une fois par seconde
        # (_sample_memory)
        self._memory_shown_at = None
        self._memory_timer = QTimer(self)
        self._memory_timer.setInterval(250)
        self._memory_timer.timeout.connect(self._sample_memory)
        self._memory_timer.start()
        from modules.qt.memory_usage import set_measure_now
        set_measure_now(self._refresh_memory_indicators)
        QTimer.singleShot(0, self._refresh_memory_indicators)

    # ──────────────────────────────────────────────────────────────────────────
    # Raccourcis vers le panneau actif (pour session_restore_qt et autres)
    # ──────────────────────────────────────────────────────────────────────────

    @property
    def _state(self):
        return self._active_panel._state

    @property
    def _canvas(self):
        return self._active_panel._canvas

    @property
    def _left_panel(self):
        return self._active_panel._left_panel

    @property
    def _tab_bar(self):
        return self._active_panel._tab_bar

    @property
    def _icon_toolbar(self):
        return self._active_panel._icon_toolbar

    @property
    def _sidebar_visible(self):
        return self._active_panel._sidebar_visible

    @_sidebar_visible.setter
    def _sidebar_visible(self, value):
        self._active_panel._sidebar_visible = value

    @property
    def _splitter(self):
        return self._active_panel._splitter

    # ──────────────────────────────────────────────────────────────────────────
    # Actions globales (thème, langue, police, plein écran)
    # ──────────────────────────────────────────────────────────────────────────

    def _save_split_ratio(self):
        try:
            sizes = self._panels_splitter.sizes()
            if sum(sizes) > 0:
                get_config_manager().set_split_ratio(sizes[0] / sum(sizes))
        except Exception:
            pass  # sans conséquence : seule la proportion des panneaux n'est pas mémorisée

    def _all_panels(self):
        """Retourne la liste de tous les panneaux actifs."""
        panels = [self._panel]
        if self._panel2 is not None:
            panels.append(self._panel2)
        return panels

    def _sample_memory(self):
        """Mesure de la mémoire toutes les 250 ms (_memory_timer), montrée au
        plus une fois par seconde. Un UnRAR ou un 7-Zip ne tourne que le
        temps d'une page, souvent moins d'un tiers du temps de son
        chargement : une seule mesure par seconde peut le manquer plusieurs
        fois de suite et ne le montrer qu'au milieu du chargement. Chaque
        mesure alimente le maintien des programmes annexes
        (memory_usage.HelperHold) ; l'affichage, lui, reste à une fois par
        seconde, l'info-bulle affichée estimant la mémoire du panneau, ce qui
        est coûteux sur une grosse BD. Rien tant que la fenêtre est réduite."""
        if self.isMinimized():
            return
        import time
        from modules.qt.memory_usage import hold_helper_programs, measure
        now = time.monotonic()
        shown = hold_helper_programs(measure(), now)
        # 0,9 s et pas 1 s : le timer n'est pas exact, une quatrième mesure
        # arrivée à 0,99 s attendrait sinon la cinquième.
        if self._memory_shown_at is None or now - self._memory_shown_at >= 0.9:
            self._show_memory(shown, now)

    def _refresh_memory_indicators(self):
        """Mesure la mémoire de MosaicView et de ses programmes annexes
        (memory_usage.measure, quelques millisecondes) et la montre tout de
        suite dans la barre de statut de chaque panneau : au démarrage et à
        la fin d'un chargement (memory_usage.helper_programs_finished). Rien
        tant que la fenêtre est réduite : la mesure reprend au tour qui suit
        son retour."""
        if self.isMinimized():
            return
        import time
        from modules.qt.memory_usage import hold_helper_programs, measure
        now = time.monotonic()
        self._show_memory(hold_helper_programs(measure(), now), now)

    def _show_memory(self, shown, now):
        """Montre la mesure `shown` dans la barre de statut de chaque panneau."""
        from modules.qt.status_bar_qt import set_memory_measure
        self._memory_shown_at = now
        set_memory_measure(shown)
        for p in self._all_panels():
            p._status_bar.refresh_memory()

    def _set_scan_active(self, panel, active: bool) -> None:
        """Pose/lève le flag "un scan est en cours" (fenêtre de réglages ouverte
        OU acquisition/repli ESCL en cours) et grise/dégrise en conséquence
        l'icône, l'entrée du menu Fichier et l'entrée du menu contextuel
        "Numériser" dans les AUTRES panneaux — un seul scan à la fois entre les
        deux panneaux, pour éviter deux connexions COM/WIA concurrentes sur le
        même scanner physique (voir skill scan). Rien à faire sur le panneau
        qui scanne lui-même : sa propre fenêtre de scan se ferme d'elle-même
        avant/pendant l'acquisition, pas besoin de se griser soi-même."""
        from modules.qt.menubar_qt import build_menubar
        self._scan_active_panel = panel if active else None
        for p in self._all_panels():
            if p is panel:
                continue
            if p._icon_toolbar is not None:
                p._icon_toolbar.refresh_states()
            build_menubar(p, p._build_menubar_callbacks(), p._menubar)

    def _sync_recent_menus(self):
        """Reconstruit la menubar de tous les panneaux après un changement de fichiers récents."""
        from modules.qt.menubar_qt import build_menubar
        for p in self._all_panels():
            build_menubar(p, p._build_menubar_callbacks(), p._menubar)

    def _on_language_change(self, lang_code: str):
        """Change la langue et met à jour l'UI de tous les panneaux."""
        if not self._loc.change_language(lang_code):
            return
        from modules.qt import state as _state_module
        from modules.qt.menubar_qt import build_menubar
        for p in self._all_panels():
            _state_module.state = p._state
            build_menubar(p, p._build_menubar_callbacks(), p._menubar)
            p._refresh_title()
            p._update_status_bar()
            p._icon_toolbar.update_language()
            p._icon_toolbar.update_language_combo()
            p._metadata_tab.apply_theme()
            if not p._state.images_data:
                p._canvas.render_mosaic()
            else:
                p._canvas.update_name_fonts()
        _state_module.state = self._active_panel._state
        from modules.qt.language_signal import language_signal
        language_signal.emit(lang_code)

    def _toggle_theme(self):
        from modules.qt import state as _state_module
        from modules.qt.toggle_theme_qt import toggle_theme, apply_theme
        toggle_theme(self._app_ref, self._active_panel._canvas,
                     self._active_panel._left_panel, self._active_panel._tab_bar)
        self._active_panel._metadata_tab.apply_theme()
        self._active_panel.apply_separator_theme()
        self._active_panel._update_status_bar()
        # apply_theme (pas toggle_theme, qui a déjà tourné pour le panneau actif
        # ci-dessus) pour ne pas re-basculer dark_mode une seconde fois par panneau.
        new_dark = self._active_panel._state.dark_mode
        for p in self._all_panels():
            if p is self._active_panel:
                continue
            p._state.dark_mode = new_dark
            _state_module.state = p._state
            apply_theme(self._app_ref, p._canvas, p._left_panel, p._tab_bar, rebuild=False)
            p._metadata_tab.apply_theme()
            p.apply_separator_theme()
            p._update_status_bar()
        _state_module.state = self._active_panel._state
        for p in self._all_panels():
            p._retranslate_banner()
        if self._split_active:
            self._set_frame_active(self._frame1, self._active_panel is self._panel)
            if self._frame2:
                self._set_frame_active(self._frame2, self._active_panel is self._panel2)
        from modules.qt.language_signal import language_signal
        language_signal.emit(self._loc.get_current_language())

    def _toggle_fullscreen(self):
        cfg = get_config_manager()
        if self.isFullScreen():
            self.showNormal()
            cfg.set_fullscreen(False)
        else:
            self.showFullScreen()
            cfg.set_fullscreen(True)

    def _toggle_sidebar(self):
        self._active_panel._toggle_sidebar()

    def _decrease_font_size(self):
        from modules.qt.state import MIN_FONT_SIZE_OFFSET
        cfg = get_config_manager()
        current = cfg.get_font_size_offset()
        if current <= MIN_FONT_SIZE_OFFSET:
            return
        cfg.set_font_size_offset(current - 1)
        for p in self._all_panels():
            p._reload_ui_fonts()
            p._retranslate_banner()
        self._notify_font_size_changed()

    def _increase_font_size(self):
        from modules.qt.state import MAX_FONT_SIZE_OFFSET
        cfg = get_config_manager()
        current = cfg.get_font_size_offset()
        if current >= MAX_FONT_SIZE_OFFSET:
            return
        cfg.set_font_size_offset(current + 1)
        for p in self._all_panels():
            p._reload_ui_fonts()
            p._retranslate_banner()
        self._notify_font_size_changed()

    def _notify_font_size_changed(self):
        """Les fenêtres ouvertes réappliquent get_current_font() dans leur
        gestionnaire de language_signal : émis ici comme au changement de
        thème, sans quoi une fenêtre déjà affichée garderait l'ancienne taille."""
        from modules.qt.language_signal import language_signal
        language_signal.emit(self._loc.get_current_language())

    def _update_splitter_constraints(self, size_index: int):
        for p in self._all_panels():
            p._update_splitter_constraints(size_index)

    def _reset_to_defaults(self):
        from modules.qt.session_restore_qt import reset_to_defaults
        reset_to_defaults(self)

    # ──────────────────────────────────────────────────────────────────────────
    # Split de l'interface
    # ──────────────────────────────────────────────────────────────────────────

    def _wrap_in_frame(self, panel: "PanelWidget") -> "_PanelFrame":
        """Enroule un PanelWidget dans un _PanelFrame pour gérer la bordure active."""
        frame = _PanelFrame()
        frame.setMinimumWidth(0)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(0)
        layout.addWidget(panel)
        return frame

    def _set_frame_active(self, frame: "_PanelFrame", active: bool):
        """Applique ou retire la bordure colorée sur le frame d'un panneau."""
        dark = getattr(self._active_panel._state, "dark_mode", False)
        color = "#5a9bf5" if dark else "#3a7bd5"
        frame.set_active(active, color)
        frame.update()

    def _toggle_split_ui(self):
        if self._split_active:
            self._close_split()
        else:
            self._open_split()

    def _open_split(self):
        if self._split_active:
            return
        # Le panneau 2 n'est créé qu'une seule fois puis conservé caché entre
        # deux splits (voir commentaire dans _close_split) : détruire son arbre
        # Qt déclenche une invalidation shiboken en chaîne sur des wrappers du
        # panneau 1 (items du canvas, menus) et corrompt le QSplitter (access
        # violation à la ré-insertion).
        first_open = self._panel2 is None
        if first_open:
            self._panel2 = PanelWidget(
                app_ref      = self._app_ref,
                main_window  = self,
                language_list = self._language_list,
                loc          = self._loc,
                font_manager = self._font_manager,
                is_primary   = False,
            )
            self._frame2 = self._wrap_in_frame(self._panel2)
            self._panels_splitter.addWidget(self._frame2)
            self._title_bar.watch(self._frame2)
            self._title_bar.watch_separation(self._panels_splitter.handle(1))
            self._panels_splitter.setStretchFactor(0, 1)
            self._panels_splitter.setStretchFactor(1, 1)
        else:
            self._frame2.show()

        # Synchronise dark_mode du nouveau panneau depuis la config (source de vérité au démarrage)
        self._panel2._state.dark_mode = get_config_manager().get_dark_mode()
        from modules.qt.toggle_theme_qt import apply_theme
        from modules.qt import state as _state_module
        _state_module.state = self._panel2._state
        apply_theme(self._app_ref, self._panel2._canvas, self._panel2._left_panel, self._panel2._tab_bar)
        self._panel2.apply_separator_theme()
        self._panel2._update_status_bar()
        _state_module.state = self._panel._state

        # Restaure le ratio depuis la config — différé pour que la fenêtre ait sa taille finale
        cfg = get_config_manager()
        ratio = cfg.get_split_ratio()
        saved_w2 = cfg.get_buttons_column_width_panel2()
        def _apply_ratio():
            total = self._panels_splitter.width()
            if total > 0:
                s1 = int(total * ratio)
                self._panels_splitter.setSizes([s1, total - s1])
            p2 = self._panel2
            p2._update_splitter_constraints(p2._icon_toolbar._size_index)
            if saved_w2:
                if p2._sidebar_visible:
                    # Clamper à min/max courants : une largeur sauvegardée avec
                    # une taille d'icône différente peut dépasser le maximum
                    # actuel — sans ça, le splitter place son séparateur à
                    # clamped_w2 alors que _left_panel refuse de dépasser
                    # maximumWidth(), laissant un espace vide entre la colonne
                    # et le séparateur.
                    clamped_w2 = max(p2._left_panel.minimumWidth(),
                                      min(saved_w2, p2._left_panel.maximumWidth()))
                    total2 = p2._splitter.width()
                    p2._splitter.setSizes([clamped_w2, max(0, total2 - clamped_w2)])
                else:
                    # Colonne rabattue : ne pas toucher au splitter (widget
                    # caché), mais semer la largeur mémorisée pour que la
                    # prochaine réouverture la restaure.
                    p2._saved_sidebar_width = saved_w2
            # Ne pas adapter la grille d'icônes si la colonne est cachée : la
            # largeur lue serait périmée et la grille serait peuplée avec un
            # mauvais nombre de colonnes, dont le minimum (icônes à taille
            # fixe) fausserait ensuite la largeur de réouverture de la colonne.
            if p2._sidebar_visible:
                p2._icon_toolbar.adapt_cols_to_width(p2._left_panel.width())
            if abs(ratio - 0.5) < 1e-6:
                # setSizes() seul reste bloqué sur l'ancien ratio quand la
                # cible est exactement 50/50 ; un vrai double-clic sur le
                # séparateur (mécanisme fiable, cf. _EqualSplitterHandle),
                # lui, fonctionne toujours.
                handle = self._panels_splitter.handle(1)
                from PySide6.QtGui import QMouseEvent
                from PySide6.QtCore import QPointF
                local_pos = QPointF(handle.rect().center())
                global_pos = QPointF(handle.mapToGlobal(handle.rect().center()))
                ev = QMouseEvent(QMouseEvent.Type.MouseButtonDblClick, local_pos, global_pos,
                                  Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
                QApplication.instance().sendEvent(handle, ev)
        QTimer.singleShot(50, _apply_ratio)

        # Sauvegarde le ratio à chaque déplacement du séparateur (une seule
        # connexion : le panneau 2 n'est créé qu'une fois)
        if first_open:
            self._panels_splitter.splitterMoved.connect(self._save_split_ratio)

        self._split_active = True
        self._active_panel = self._panel
        self._set_frame_active(self._frame1, True)
        self._set_frame_active(self._frame2, False)

        # Clic sur l'un ou l'autre frame → désigne le panneau actif
        self._frame1.mousePressEvent = lambda _e: self._set_active_panel(self._panel)
        self._frame2.mousePressEvent = lambda _e: self._set_active_panel(self._panel2)

        if first_open:
            # Disposition des icônes panel2 : restaurer depuis config panel2 si elle existe,
            # sinon hériter de panel1 (première ouverture)
            tb1 = self._panel._icon_toolbar
            tb2 = self._panel2._icon_toolbar
            if cfg.get_icon_toolbar_layout_panel2() is None:
                tb2.apply_layout(tb1._layout, tb1._show_thumb_slider, tb1._show_lang_combo)
            # Taille : hériter de panel1 seulement si panel2 n'a jamais été configuré
            # (icon_size_index_panel2 == 0 par défaut, ambigu → on hérite si panel1 ≠ 0)
            if cfg.get_icon_size_index_panel2() == 0 and tb1._size_index != 0:
                tb2.set_size_index(tb1._size_index)

            # Sidebar panel2 : restaurer état depuis config
            if cfg.get_sidebar_collapsed_panel2():
                self._panel2._sidebar_visible = False
                self._panel2._left_panel.setVisible(False)
                # La barre de menu du panneau 2 est construite avant cette
                # restauration : son chevron montre encore la colonne ouverte.
                update_chevron = getattr(self._panel2._menubar, "_update_sidebar_chevron", None)
                if update_chevron:
                    update_chevron()

            # Minimap panel2 : restaurer état depuis config
            if cfg.get_minimap_visible_panel2():
                self._panel2._minimap_visible = True
                self._panel2._minimap_panel.setVisible(True)
                # La barre de menu du panneau 2 est construite avant cette
                # restauration : son chevron montre encore la minimap cachée.
                update_chevron = getattr(self._panel2._menubar, "_update_minimap_chevron", None)
                if update_chevron:
                    update_chevron()

        cfg.set_split_active(True)
        self._panel._refresh_toolbar_states()
        self._panel2._refresh_toolbar_states()
        self._panel._refresh_title()

    def _close_split(self):
        if not self._split_active or self._panel2 is None:
            return

        # Confirmation si panel2 a une archive ouverte. close_file peut ouvrir
        # un dialog non-modal et rendre la main aussitôt : la suite de la
        # fermeture (_finish_close_split) ne s'exécute qu'une fois le fichier
        # réellement fermé, via on_closed — et jamais si l'utilisateur annule.
        st2 = self._panel2._state
        if st2.images_data or st2.modified:
            from modules.qt.file_close_qt import close_file
            close_file(self._panel2, state=st2, on_closed=self._finish_close_split,
                       **self._panel2._file_close_args())
            return
        self._finish_close_split()

    def _stop_panel2_activities(self):
        """Panneau 2 masqué : tout ce qui y tourne encore est arrêté, comme à
        la fermeture d'un fichier. Un panneau 2 vide n'a pas de fichier à
        fermer, mais il peut recevoir une numérisation, un import web, un PDF
        ou des images en cours de chargement : arrivés dans le panneau caché,
        ils seraient ignorés par la fermeture de l'application (closeEvent ne
        consulte le panneau 2 que s'il est affiché). Le résultat d'un appel
        qui ne peut pas être interrompu (requête réseau, acquisition du
        scanner) est abandonné grâce à doc_generation."""
        panel2 = self._panel2
        from modules.qt.utils import cancel_operations_on_close
        # Fichiers déposés pendant un chargement : oubliés avant de fermer les
        # fenêtres, sans quoi l'annulation du choix de résolution d'un PDF les
        # ouvrirait dans le panneau en train d'être masqué.
        panel2._pending_load_paths = []
        # Fenêtres du document d'abord (choix de la résolution d'un PDF,
        # numérisation…) : leur fermeture vaut annulation et fait son propre
        # nettoyage, avant l'arrêt du process PDF qu'elles utiliseraient.
        panel2._close_comic_child_dialogs()
        panel2._shutdown_loading_on_close()
        cancel_operations_on_close(panel2._canvas)
        panel2._pdf_loader.shutdown_own_process()
        st2 = panel2._state
        st2.doc_generation += 1
        st2.running_operations = []
        st2.pending_when_idle = []
        if not st2.images_data:
            st2.current_file = None
        panel2._canvas.render_mosaic()

    def _finish_close_split(self):
        """Seconde moitié de _close_split, appelée après la fermeture effective
        du fichier de panel2 (immédiate ou différée par le dialog de confirmation)."""
        if not self._split_active or self._panel2 is None:
            return

        self._save_split_ratio()
        self._stop_panel2_activities()

        # Masque le panneau 2 SANS le détruire ; il sera réutilisé au prochain
        # split. Détruire son arbre Qt (setParent(None) et/ou deleteLater)
        # déclenche une invalidation shiboken en chaîne qui tue des wrappers
        # Python du panneau 1 (items texte du canvas, menus) alors que leurs
        # objets C++ sont vivants (texte figé, RuntimeError sur les menus), et
        # laisse le QSplitter dans un état qui finit en access violation à la
        # ré-insertion. Le hook molette ignore de lui-même un combo caché
        # (isVisible() False) et les mises à jour langue/thème continuent de
        # s'appliquer au panneau caché via _all_panels().
        self._frame2.hide()

        self._split_active = False
        self._active_panel = self._panel
        self._set_frame_active(self._frame1, False)

        try:
            del self._frame1.mousePressEvent
        except AttributeError:
            pass

        get_config_manager().set_split_active(False)
        from modules.qt import state as _state_module
        _state_module.state = self._panel._state
        self._panel._refresh_toolbar_states()
        self._panel._refresh_title()

    def _set_active_panel(self, panel: "PanelWidget"):
        if self._active_panel is panel:
            return
        from modules.qt import state as _state_module
        self._active_panel = panel
        _state_module.state = panel._state
        self._update_active_frames(panel)

    # ──────────────────────────────────────────────────────────────────────────
    # Fenêtres globales (guide, licences)
    # ──────────────────────────────────────────────────────────────────────────

    def _show_license_dialog(self):
        from modules.qt.license_dialog_qt import show_license_dialog_qt
        show_license_dialog_qt(self._active_panel)

    def _show_changelog(self, panel=None):
        from modules.qt.changelog_dialog_qt import show_changelog_dialog_qt
        show_changelog_dialog_qt(panel or self._active_panel)

    def show_update_banner(self, latest: str, release_title: str = "") -> None:
        """Affiche le bandeau de mise à jour sur tous les panneaux actifs."""
        self._update_latest = latest
        for p in self._all_panels():
            p.show_update_banner(latest, release_title)

    def set_update_available_in_menu(self, latest: str) -> None:
        """Stocke la version disponible et reconstruit la menubar."""
        self._update_latest = latest
        from modules.qt.menubar_qt import build_menubar
        for p in self._all_panels():
            build_menubar(p, p._build_menubar_callbacks(), p._menubar)

    def _all_panels(self):
        panels = [self._panel]
        if self._panel2 is not None:
            panels.append(self._panel2)
        return panels

    def _show_donation_dialog(self):
        from modules.qt.donation_dialog_qt import show_donation_dialog_qt
        self._donation_dlg = show_donation_dialog_qt(self._active_panel)

    def _show_distillat_dialog(self):
        from modules.qt.distillat_dialog_qt import show_distillat_dialog_qt
        self._distillat_dlg = show_distillat_dialog_qt(self._active_panel)

    def _export_piqad_font(self):
        from modules.qt.user_guide_qt import export_piqad_font
        export_piqad_font(self._active_panel)

    def _export_tengwar_fonts(self):
        from modules.qt.user_guide_qt import export_tengwar_fonts
        export_tengwar_fonts(self._active_panel)

    def _save_all_icons(self):
        from modules.qt.user_guide_qt import save_all_icons
        save_all_icons(self._active_panel)

    def _copy_mail_address(self):
        from PySide6.QtWidgets import QApplication
        from modules.qt.utils import get_support_email
        QApplication.clipboard().setText(get_support_email())

    def _show_full_gpl_license(self):
        from modules.qt.license_dialog_qt import show_full_license_window_qt
        show_full_license_window_qt(self._active_panel)

    def _show_full_unrar_license(self):
        from modules.qt.license_dialog_qt import show_full_unrar_license_window_qt
        show_full_unrar_license_window_qt(self._active_panel)

    def _show_full_7zip_license(self):
        from modules.qt.license_dialog_qt import show_full_7zip_license_window_qt
        show_full_7zip_license_window_qt(self._active_panel)

    def _show_full_miniz_license(self):
        from modules.qt.license_dialog_qt import show_full_miniz_license_window_qt
        show_full_miniz_license_window_qt(self._active_panel)

    def _show_full_djvu_rs_license(self):
        from modules.qt.license_dialog_qt import show_full_djvu_rs_license_window_qt
        show_full_djvu_rs_license_window_qt(self._active_panel)

    def _on_comic(self, action):
        """Raccourci d'une commande sur la BD du panneau actif : sans effet
        tant qu'il affiche un sous-dossier, où l'on ne peut que remonter,
        descendre ou aplatir les dossiers (panel_widget.SUBFOLDER_BLOCKED_COMMANDS)."""
        panel = self._active_panel
        if getattr(panel._state, "current_directory", ""):
            return
        action(panel)

    def _file_shortcut(self, command):
        """Raccourci d'une commande du menu Fichier sur le panneau actif
        (Ctrl+S, Ctrl+Maj+S, Ctrl+W, Ctrl+P) : exécutée seulement si son
        entrée de menu serait active (menubar_qt.file_command_states), par le
        même callback que le menu, donc avec ses blocages (opération en cours,
        sous-dossier : panel_widget.BUSY_BLOCKED_COMMANDS,
        SUBFOLDER_BLOCKED_COMMANDS). « save » : la seule commande
        d'enregistrement possible (menubar_qt.SAVE_COMMANDS)."""
        from modules.qt.menubar_qt import SAVE_COMMANDS, file_command_states
        panel = self._active_panel
        callbacks = panel._build_menubar_callbacks()
        states = file_command_states(panel._state, callbacks.get("PRINT_AVAILABLE", False))
        callback_names = {"save_as": "save_as_cbz", "close_file": "close_file",
                          "print_all": "print_all"}
        if command == "save":
            name = next((cb for state, cb in SAVE_COMMANDS if states[state]), None)
        else:
            name = callback_names[command] if states[command] else None
        fn = callbacks.get(name) if name else None
        if fn is not None:
            fn()

    def _export_thumbnails(self):
        """Vignettes de la BD du panneau actif écrites dans un dossier, dans un
        thread (skill save-export, « Export des vignettes »)."""
        from modules.qt.thumbnail_export_qt import export_thumbnails
        export_thumbnails(self._active_panel)

    def _show_full_piqad_license(self):
        from modules.qt.license_dialog_qt import show_full_piqad_license_window_qt
        show_full_piqad_license_window_qt(self._active_panel)

    def _show_full_tengwar_license(self):
        from modules.qt.license_dialog_qt import show_full_tengwar_license_window_qt
        show_full_tengwar_license_window_qt(self._active_panel)

    def _show_user_guide(self, source_panel=None):
        from modules.qt.user_guide_qt import (
            show_user_guide, export_piqad_font, export_tengwar_fonts, save_all_icons,
            export_wilhelm_scream,
        )
        panel = source_panel or self._active_panel
        show_user_guide(panel, {
            # parent = panel (pas self) : les dialogues de succès se centrent sur le
            # panneau qui a ouvert le mode d'emploi, pas sur la fenêtre principale.
            "export_piqad_font":              lambda: export_piqad_font(panel),
            "export_tengwar_fonts":           lambda: export_tengwar_fonts(panel),
            "clear_temp_files_with_message":  self._active_panel._clear_temp_files_with_message,
            "clear_recent_files":             self._active_panel._clear_recent_files,
            "clear_config_file":              self._active_panel._clear_config_file,
            "clear_clipboard_files":          self._active_panel._clear_clipboard_files,
            "save_all_icons":                 lambda: save_all_icons(panel),
            "export_wilhelm_scream":          lambda: export_wilhelm_scream(panel),
        })

    # ──────────────────────────────────────────────────────────────────────────
    # Drag & drop entrant (au niveau fenêtre)
    # ──────────────────────────────────────────────────────────────────────────

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat("application/x-mosaicview-indices"):
            return
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        if event.mimeData().hasFormat("application/x-mosaicview-indices"):
            return
        paths = [u.toLocalFile() for u in event.mimeData().urls()]
        if paths:
            self._active_panel._handle_dropped_paths(paths, from_drop=True)

    # ──────────────────────────────────────────────────────────────────────────
    # Fermeture — sauvegarde session
    # ──────────────────────────────────────────────────────────────────────────

    def _on_config_save_failed(self, reason):
        if self._config_save_warned:
            return
        self._config_save_warned = True
        from modules.qt.dialogs_qt import ErrorDialog
        from modules.qt.localization import _wt
        ErrorDialog(self._active_panel,
                    "messages.errors.config_save_failed.title",
                    lambda r=reason: _("messages.errors.config_save_failed.message", error=r),
                    ).show_nonmodal()

    # ──────────────────────────────────────────────────────────────────────────
    # Cadre Windows et barre de titre (window_frame_qt, title_bar_qt)
    # ──────────────────────────────────────────────────────────────────────────

    def nativeEvent(self, event_type, message):
        # Appelée pour chaque message de Windows : rien d'autre que le test
        if getattr(self, "_native_frame", False):
            handled = window_frame_qt.handle_native_message(
                self, message, self._is_title_drag_area, self._show_caption_menu)
            if handled is not None:
                return handled
        return super().nativeEvent(event_type, message)

    def _is_title_drag_area(self, x: int, y: int) -> bool:
        point = self._title_bar.mapFrom(self, QPoint(x, y))
        return self._title_bar.is_drag_area(point.x(), point.y())

    def _title_panels_geometry(self):
        """Étendue horizontale (coordonnées de la fenêtre) de chaque panneau
        affiché, colonne d'icônes comprise, et en double panneau (centre,
        largeur) de la poignée de la séparation (None sinon) ; lu par
        TitleBar._relayout. None tant que le premier panneau n'existe pas."""
        frame1 = getattr(self, "_frame1", None)
        if frame1 is None:
            return None
        frames = [frame1]
        frame2 = getattr(self, "_frame2", None)
        if getattr(self, "_split_active", False) and frame2 is not None and not frame2.isHidden():
            frames.append(frame2)
        spans = []
        for frame in frames:
            x0 = frame.mapTo(self, QPoint(0, 0)).x()
            spans.append((x0, x0 + frame.width()))
        separator = None
        if len(frames) == 2:
            handle = self._panels_splitter.handle(1)
            left = handle.mapTo(self, QPoint(0, 0)).x()
            separator = (left + handle.width() / 2, handle.width())
        return spans, separator

    def _show_caption_menu(self, at_title_bar: bool = False):
        """Menu de la fenêtre, sous le curseur (clic droit sur la barre) ou
        sous l'icône de la barre (Alt+Espace). Ouvert au tour suivant de la
        boucle d'événements : nativeEvent traite encore le message de Windows."""
        if at_title_bar:
            pos = self._title_bar.mapToGlobal(QPoint(0, self._title_bar.height()))
        else:
            pos = QCursor.pos()
        QTimer.singleShot(0, lambda: self._title_bar.show_window_menu(pos))

    def changeEvent(self, event):
        if hasattr(self, "_title_bar"):
            if event.type() == QEvent.WindowStateChange:
                self._title_bar.setVisible(not self.isFullScreen())
                self._title_bar.update_window_state()
            elif event.type() == QEvent.ActivationChange:
                self._title_bar.set_active(self.isActiveWindow())
        super().changeEvent(event)

    def closeEvent(self, event):
        if getattr(self, '_close_event_handled', False):
            event.accept()
            return

        # Accord « Oui » pour interrompre un lot en cours : valable pour la
        # seule reprise de fermeture qui le suit, consommé ici, avant tout
        # retour anticipé (voir le contrôle des lots plus bas).
        batch_exit_accepted = getattr(self, '_batch_exit_accepted', False)
        self._batch_exit_accepted = False

        # Une visionneuse avec du travail d'outil non validé (crop/straighten/
        # clone) doit être traitée AVANT de fermer le fichier auquel elle se
        # rapporte : sinon force_close_file() vide state.images_data pendant
        # que la fermeture de la fenêtre principale se poursuit, et le
        # dialogue de confirmation de la visionneuse apparaît sur une BD déjà
        # fermée. On délègue à .close() de la visionneuse elle-même : son
        # propre closeEvent affiche déjà le bon dialogue (ConfirmYNDialog,
        # viewer.unvalidated_work_*).
        from modules.qt.image_viewer_qt import image_viewer_refs
        for _viewer in list(image_viewer_refs):
            if _viewer._has_unvalidated_work():
                event.ignore()
                _viewer.show()
                _viewer.raise_()
                _viewer.activateWindow()
                _viewer.close()
                return

        # Traitement par lot en cours : confirmation avant de l'interrompre
        # (stop_batches_on_exit l'arrête ensuite proprement, à aboutToQuit :
        # fichier en cours de conversion supprimé, original conservé). La
        # question est reposée à chaque clic sur la croix ; seule la reprise
        # de fermeture qui suit immédiatement un « Oui » la saute
        # (batch_exit_accepted, lu en tête de closeEvent).
        from modules.qt.batch_dialogs_qt import running_batch_panel
        batch_panel = running_batch_panel()
        if batch_panel is not None and not batch_exit_accepted:
            event.ignore()
            from shiboken6 import isValid
            from modules.qt.dialogs_qt import ConfirmYNDialog
            from modules.qt.localization import _, _wt
            # Lot lancé depuis la Bibliothèque, masquée depuis : sa géométrie
            # serait sans rapport avec l'écran
            center_on = (batch_panel if isValid(batch_panel) and batch_panel.isVisible()
                         else self)
            dlg = ConfirmYNDialog(
                center_on,
                'messages.warnings.batch_running_on_exit.title',
                lambda: _('messages.warnings.batch_running_on_exit.message'),
            )
            def _on_batch_exit_answer(accepted):
                if accepted:
                    self._batch_exit_accepted = True
                    QTimer.singleShot(0, self.close)
            dlg.result_signal.connect(_on_batch_exit_answer)
            dlg.show_nonmodal()
            return

        # Avertissement si une DB est ouverte
        try:
            from modules.qt.library_window import _library_window as _lib_win
            db_open = _lib_win is not None and _lib_win._db is not None
        except Exception:
            db_open = False
        if db_open:
            event.ignore()
            from modules.qt.dialogs_qt import ConfirmYNDialog
            from modules.qt.localization import _, _wt
            dlg = ConfirmYNDialog(
                self,
                'library.close_warning_title',
                lambda n=_lib_win._db.name: _('library.close_warning_message', name=n),
            )
            def _on_done(accepted):
                if accepted:
                    # Ferme la DB et cache la fenêtre — l'utilisateur recliquera sur la croix
                    try:
                        from modules.qt.library_window import _library_window as _lw
                        if _lw is not None:
                            _lw._action_close_db()
                            _lw.hide()
                    except Exception:
                        pass  # sans conséquence : la fermeture reste refusée, un nouveau clic sur la croix repose la question
            dlg.result_signal.connect(_on_done)
            dlg.show_nonmodal()
            return
        self._close_event_handled = True

        from modules.qt.file_close_qt import on_window_close
        from modules.qt.session_restore_qt import save_session
        from modules.qt.temp_files import cleanup_all_temp_files

        from modules.qt import state as _state_module

        if self._split_active and self._panel2 is not None:
            st2 = self._panel2._state
            # modified seul sans images ni archive = rien à sauvegarder (ex: toutes les
            # images ont été draguées vers panel1) → on skip panel2 directement
            _panel2_needs_close = bool(st2.images_data) or (st2.modified and st2.current_file)
            if _panel2_needs_close:
                _prev = _state_module.state
                _state_module.state = st2
                try:
                    on_window_close(
                        main_window=self,
                        save_session_cb=lambda: None,
                        cleanup_temp_cb=lambda: None,
                        dialog_parent=self._panel2,
                        **self._panel2._file_close_args(),
                    )
                finally:
                    _state_module.state = _prev
                self._close_event_handled = False
                event.ignore()
                return

        # Singleton pointé sur panel1 le temps de l'appel seulement : si la
        # fermeture est annulée, il doit rester aligné sur _active_panel
        # (eventFilter ne le recale que quand le panneau actif change).
        _state_module.state = self._panel._state
        try:
            can_close = on_window_close(
                main_window=self,
                save_session_cb=lambda: save_session(self),
                cleanup_temp_cb=lambda: cleanup_all_temp_files(keep_logs=True),
                dialog_parent=self._panel,
                **self._panel._file_close_args(),
            )
        finally:
            _state_module.state = self._active_panel._state
        if can_close:
            # Chargement encore en cours dans le panneau 2 (sans document à
            # confirmer) : arrêté seulement maintenant que la fermeture est
            # acquise — l'arrêter avant les confirmations le perdrait si
            # l'utilisateur annule ensuite la fermeture du panneau 1.
            if self._split_active and self._panel2 is not None:
                self._panel2._loader.cancel()
            try:
                from modules.qt.library_window import _library_window as _lib_win
                if _lib_win is not None:
                    if _lib_win._db is not None:
                        _lib_win._db.close()
                    _lib_win.close()
            except Exception:
                pass  # sans conséquence : l'application se ferme, la fin du process libère la base
            event.accept()
        else:
            self._close_event_handled = False
            event.ignore()

    # ──────────────────────────────────────────────────────────────────────────
    # Navigation TAB entre zones
    # ──────────────────────────────────────────────────────────────────────────

    def eventFilter(self, obj, event):
        # Posé sur l'application, ce filtre voit passer chaque événement (des
        # dizaines de milliers pendant un changement de thème) : sortie
        # immédiate pour tout ce qui n'est ni une touche ni un clic.
        t = event.type()
        if t == QEvent.KeyPress:
            return self._tab_nav.key_filter(obj, event)
        if t != QEvent.MouseButtonPress:
            return False
        if self._split_active:
            widget = obj if hasattr(obj, 'isWidgetType') and obj.isWidgetType() else None
            if widget is not None:
                if self._frame2 and self._frame2.isAncestorOf(widget):
                    target = self._panel2
                elif self._frame1.isAncestorOf(widget):
                    target = self._panel
                else:
                    target = None
                if target is not None and target is not self._active_panel:
                    # Met à jour le singleton immédiatement (pour que le callback
                    # déclenché sur mouseRelease trouve le bon state)
                    from modules.qt import state as _state_module
                    self._active_panel = target
                    _state_module.state = target._state
                    # Diffère la mise à jour visuelle (bordures) pour ne pas
                    # perturber la livraison du mouseReleaseEvent
                    QTimer.singleShot(0, lambda p=target: self._update_active_frames(p))
        return False

    def _update_active_frames(self, panel):
        self._set_frame_active(self._frame1, panel is self._panel)
        if self._frame2:
            self._set_frame_active(self._frame2, panel is self._panel2)

    def focusNextPrevChild(self, next_: bool) -> bool:
        return self._tab_nav.focus_next_prev(next_)


# ═══════════════════════════════════════════════════════════════════════════════
# Point d'entrée
# ═══════════════════════════════════════════════════════════════════════════════
def _install_qt_message_handler():
    """Messages de Qt : les graves (critical, fatal) vont au journal des
    erreurs (error_log.log_qt_message) ; tous gardent leur destination
    habituelle (gestionnaire précédent, ou sortie d'erreur en mode
    développement). Posé une seule fois, après error_log.start : comme les
    crochets du journal, il ne doit plus être remplacé ensuite."""
    from PySide6.QtCore import qInstallMessageHandler, QtMsgType
    from modules.qt.error_log import log_qt_message
    levels = {QtMsgType.QtCriticalMsg: "critical", QtMsgType.QtFatalMsg: "fatal"}
    previous = []

    def handler(mode, context, message):
        level = levels.get(mode)
        if level:
            log_qt_message(level, message, getattr(context, "category", None) or "")
        if previous and previous[0] is not None:
            previous[0](mode, context, message)
        elif sys.stderr is not None:
            print(message, file=sys.stderr)

    previous.append(qInstallMessageHandler(handler))


def main():
    import os
    import faulthandler
    if sys.stderr is not None:
        # Pile Python en cas de plantage natif ; jamais celle des autres threads
        # (voir error_log._open_crash_buffer)
        faulthandler.enable(all_threads=False)
    os.environ["QT_LOGGING_RULES"] = "qt.text.font.db=false"

    app = QApplication(sys.argv)
    app.setApplicationName("MosaicView")
    app.setStyle("Fusion")
    # Menus du clic droit construits par Qt (ascenseurs, champs numériques) :
    # en anglais, remplacés dans toute l'application
    from modules.qt.utils import install_qt_menu_replacer
    install_qt_menu_replacer(app)
    # Icône de toute fenêtre sans icône propre : la Bibliothèque (sans
    # fenêtre parente) et ses dialogues la montrent dans leur barre de titre
    # dessinée par Qt (framed_window_qt) et dans la barre des tâches.
    _app_icon_path = resource_path('icons/MosaicView.ico')
    if os.path.isfile(_app_icon_path):
        app.setWindowIcon(QIcon(_app_icon_path))

    # ── Single instance : si MosaicView tourne déjà, on lui transmet notre
    # éventuel fichier (association Windows) et on quitte immédiatement ──────
    from modules.qt.single_instance_qt import (try_forward_to_running_instance,
                                               start_single_instance_server)
    _argv_path = sys.argv[1] if len(sys.argv) > 1 else None
    if try_forward_to_running_instance(_argv_path or ""):
        sys.exit(0)

    # ── Journal des erreurs inattendues (exe et mode développement) ─────────
    # Après le relais : une seconde instance, fermée aussitôt, n'en crée pas.
    from modules.qt.error_log import start as _start_error_log
    _start_error_log(__version__)
    _install_qt_message_handler()

    # ── Déclaration silencieuse dans le registre (liste « Ouvrir avec ») ────
    # Exécutée seulement par l'instance qui reste réellement ouverte.
    from modules.qt.app_registration_qt import ensure_app_registered
    ensure_app_registered()


    app.setStyleSheet("""
        QMainWindow { background: #f5f5f5; }
        #leftPanel  { background: #e0e0e0; border-right: 1px solid #c0c0c0; }
        QToolTip {
            background-color: #ffffe0;
            color: #000000;
            border: 1px solid #aaaaaa;
            padding: 3px 5px;
            font-size: 9pt;
        }
        QMenu {
            background-color: #e0e0e0;
            color: #000000;
            border: 1px solid #aaaaaa;
        }
        QMenu::item:selected {
            background-color: #3a7bd5;
            color: #ffffff;
        }
        QMenu::item:disabled {
            color: #999999;
        }
        QMenu::separator {
            height: 1px;
            background: #aaaaaa;
            margin: 2px 4px;
        }
        QPushButton:focus {
            border: 2px solid #888888;
        }
        QCheckBox:focus {
            border: 1px solid #888888;
        }
        QRadioButton:focus {
            border: 1px solid #888888;
        }
        QLineEdit:focus {
            border: 2px solid #888888;
        }
        QComboBox:focus {
            border: 2px solid #888888;
        }
        QSpinBox:focus {
            border: 2px solid #888888;
        }
        QSlider:focus {
            border: 1px solid #888888;
        }
    """)

    _splash = None
    try:
        import pyi_splash  # type: ignore[import]
        pyi_splash.close()
    except Exception:
        from PySide6.QtWidgets import QSplashScreen
        from PySide6.QtGui import QPixmap
        _splash_path = os.path.join(os.path.dirname(__file__), 'icons', 'splash.png')
        _splash_px   = QPixmap(_splash_path)
        if not _splash_px.isNull():
            _splash = QSplashScreen(_splash_px, Qt.WindowStaysOnTopHint)
            _splash.show()
            app.processEvents()

    from modules.qt.temp_files import cleanup_stale_mei_dirs, cleanup_legacy_root_clipboard_dirs
    cleanup_stale_mei_dirs()
    cleanup_legacy_root_clipboard_dirs()

    win = MainWindow()
    # Traces d'un plantage de la séance précédente (application ou moteur PDF) :
    # versées dans le journal maintenant que les traductions sont chargées
    from modules.qt.error_log import collect_crash_buffers
    collect_crash_buffers()
    win._app_ref        = app
    win._panel._app_ref = app

    if _splash is not None:
        _splash.finish(win)

    # Applique la couleur de barre de titre DWM à chaque nouvelle fenêtre qui reçoit le focus
    def _on_focus_window_changed(focused_win):
        if focused_win is None:
            return
        from modules.qt import state as _st
        dark = getattr(_st.state, "dark_mode", False) if _st.state else False
        from modules.qt.toggle_theme_qt import _set_titlebar_dark
        _set_titlebar_dark(focused_win, dark, force_repaint=True)
    app.focusWindowChanged.connect(_on_focus_window_changed)

    from modules.qt.update_checker_qt import check_for_updates_on_startup
    check_for_updates_on_startup(win)
    from modules.qt.explorer_thumbnails_qt import offer_update_on_startup
    offer_update_on_startup(win)

    # Arrêt des traitements encore en cours à la fermeture de l'app, dans cet
    # ordre (aboutToQuit appelle ses slots dans l'ordre de connexion) :
    # 1. lots de conversion : interrompus, fichier de sortie incomplet supprimé ;
    # 2. process de lecture de PDF de la Bibliothèque (pdf_probe) : arrêtés,
    #    ils libèrent aussitôt le scan ou l'aperçu qui attend leur réponse ;
    # 3. QThread : arrêt demandé puis attente bornée — un QThread encore en
    #    cours quand l'interpréteur détruit les objets restants fait planter
    #    l'application (les workers PDF tuent eux-mêmes leur process) ;
    # 4. filet de sécurité : tout process PDF encore actif est tué.
    from modules.qt.batch_dialogs_qt import stop_batches_on_exit
    from modules.qt.pdf_probe import shutdown_pdf_probes
    from modules.qt.utils import stop_running_qthreads
    app.aboutToQuit.connect(stop_batches_on_exit)
    app.aboutToQuit.connect(shutdown_pdf_probes)
    app.aboutToQuit.connect(stop_running_qthreads)
    from modules.qt.pdf_loading_qt import shutdown_pdf_process
    app.aboutToQuit.connect(shutdown_pdf_process)

    def _cleanup_library():
        from modules.qt import library_window as _lw
        lw = _lw._library_window
        if lw is not None:
            lw._table.setRowCount(0)
            lw._filter_table.setRowCount(0)
            lw._rows = []
            lw._main_rows = []
            lw._empty_text_items = []
            lw._empty_num_items = []
            if lw._db:
                lw._db.close()
                lw._db = None
    app.aboutToQuit.connect(_cleanup_library)

    # ── Focus initial ──────────────────────────────────────────────────────
    if win._panel._sidebar_visible:
        first = win._panel._icon_toolbar.get_first_icon() if win._panel._icon_toolbar else None
        if first:
            first.setFocus()
    else:
        actions = win._panel._menubar.actions()
        if len(actions) > 1:
            from PySide6.QtCore import QCoreApplication
            from PySide6.QtGui import QKeyEvent
            win._panel._menubar.setFocus()
            win._panel._menubar.setActiveAction(actions[1])
            mb  = win._panel._menubar
            act = actions[1]
            def _close_menu():
                fake_esc = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key_Escape, Qt.NoModifier)
                QCoreApplication.sendEvent(mb, fake_esc)
                mb.setFocus()
                mb.setActiveAction(act)
                QCoreApplication.sendEvent(mb, fake_esc)
            QTimer.singleShot(0, _close_menu)

    # ── Ouverture via association de fichier Windows ───────────────────────
    _COMIC_EXTS = {'.cbz', '.cbr', '.cb7', '.cbt', '.epub', '.pdf',
                   '.mobi', '.azw', '.azw3', '.prc', '.djvu', '.djv',
                   '.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp',
                   '.tiff', '.tif', '.ico', '.avif', '.jfif', '.pjpeg', '.pjp'}

    def _open_associated_path(path):
        if not path or not os.path.isfile(path):
            return
        _ext = os.path.splitext(path)[1].lower()
        if _ext == '.mvdb':
            from modules.qt.library_window import open_library_window
            lib = open_library_window(parent_panel=win._panel)
            if lib:
                lib._action_open_db(path)
        elif _ext == '.mvtags':
            # Panneau actif : sa fenêtre des tags prend le clavier
            win._active_panel._load_files([path])
        elif _ext in _COMIC_EXTS:
            win._panel._load_files([path])

    def _on_forwarded_path(path):
        # Lancement redirigé par une seconde instance : remonte la fenêtre
        # principale au premier plan puis ouvre le fichier transmis (si any)
        win.setWindowState((win.windowState() & ~Qt.WindowMinimized) | Qt.WindowActive)
        win.show()
        win.raise_()
        win.activateWindow()
        _open_associated_path(path)
    start_single_instance_server(_on_forwarded_path)

    if _argv_path and os.path.isfile(_argv_path):
        QTimer.singleShot(200, lambda: _open_associated_path(_argv_path))

    exit_code = app.exec()
    # Les slots d'aboutToQuit ont tous été exécutés. Un worker non
    # interruptible qui tourne encore serait détruit en cours d'exécution par
    # la fin de l'interpréteur (plantage à la sortie) : le process s'arrête
    # alors sans cette étape.
    from modules.qt.utils import running_qthread_names
    still_running = running_qthread_names()
    if still_running:
        from modules.qt.error_log import log_forced_exit
        log_forced_exit(still_running)
        for stream in (sys.stdout, sys.stderr):
            if stream is not None:
                stream.flush()
        os._exit(exit_code)
    sys.exit(exit_code)

if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()  # requis pour PyInstaller + spawn
    # MosaicView relancé en administrateur pour activer, mettre à jour ou
    # désactiver les vignettes de l'Explorateur (explorer_thumbnails_qt) :
    # aucune interface, résultat écrit dans un fichier lu par l'application
    from modules.qt.explorer_thumbnails import COMMAND_ARG as _THUMBNAILS_ARG
    if len(sys.argv) > 1 and sys.argv[1] == _THUMBNAILS_ARG:
        if not getattr(sys, "frozen", False):
            # resource_path lit les fichiers livrés depuis le dossier courant,
            # que Windows ne garde pas toujours pour un process administrateur
            os.chdir(os.path.dirname(os.path.abspath(__file__)))
        from modules.qt.explorer_thumbnails import run_elevated_command
        sys.exit(run_elevated_command(sys.argv[2:]))
    main()
