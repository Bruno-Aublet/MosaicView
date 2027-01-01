"""
user_guide_qt.py — Fenêtre de mode d'emploi (version PySide6)

Comportement :
  - Non-modale, une instance par panneau
  - Sections collapsibles (état persistant par session)
  - Scrollable avec molette souris
  - Texte sélectionnable, liens cliquables
  - Boutons d'action (exporter polices, vider fichiers temporaires, etc.)
  - Mise à jour à la volée sans recréation si changement de langue
"""

import os
import re
import shutil
import tempfile
import subprocess

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QWidget, QFrame, QSizePolicy, QTextBrowser,
)
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QIcon, QTextCharFormat, QTextCursor,
)

from modules.qt.file_picker_qt import ask_directory, ask_save_file, file_filter
from modules.qt.localization import _
from modules.qt.font_loader import resource_path, PIQAD_FONT_FILE, TENGWAR_FONT_FILES
from modules.qt.state import get_current_theme
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.dialogs_qt import ErrorDialog
from modules.qt.app_window_qt import AppWindowMixin
from modules.qt.config_manager import get_config_manager


# ── Registre des fenêtres ouvertes (une par panneau) ─────────────────────────
_help_windows: dict = {}  # id(panel) → _HelpDialog


# ── État collapse/expand des sections (persistant par session) ────────────────
_section_collapsed_state: dict[int, bool] = {}


def _split_language_paragraphs(full: str, url_piqad: str, url_tengwar: str):
    """Classe les paragraphes de help.language_content par position : avant le
    paragraphe des URLs → texte normal, paragraphe contenant les URLs → polices,
    après les URLs → attribution (italique). Le repère par contenu ("Claude" in
    para) ne fonctionne pas pour sjn-tengwar/qya-tengwar où tout le texte, noms
    propres compris, est transcrit en glyphes tengwar — seules les URLs restent
    en caractères latins dans toutes les langues."""
    paragraphs = full.split("\n\n")
    regular, fonts_parts, italic_parts = [], [], []
    seen_fonts = False
    for para in paragraphs:
        if url_piqad in para or url_tengwar in para:
            fonts_parts.append(para)
            seen_fonts = True
        elif seen_fonts:
            italic_parts.append(para)
        else:
            regular.append(para)
    return regular, fonts_parts, italic_parts


# ═══════════════════════════════════════════════════════════════════════════════
# Widgets helpers
# ═══════════════════════════════════════════════════════════════════════════════

def _section_text(content_key):
    """Texte d'une section simple : une clé, ou un tuple de clés dont les
    textes sont mis l'un après l'autre (paragraphe ajouté à une section sans
    retraduire son texte existant)."""
    if isinstance(content_key, tuple):
        return "\n\n".join(_(k) for k in content_key)
    return _(content_key)


# Textes dont la deuxième ligne est un avertissement, affiché en gras et en
# rouge. La ligne est repérée par sa position : aucun mot n'est commun à toutes
# les langues.
_WARNING_TEXTS = ("help.batch_page_tags_content", "help.batch_page_size_content",
                  "help.batch_page_weight_content")
_WARNING_LINE = 1


def _warning_line(content_key):
    """Numéro de la ligne d'avertissement d'une section simple (la première
    clé si elle en a plusieurs), None si elle n'en a pas."""
    first_key = content_key[0] if isinstance(content_key, tuple) else content_key
    return _WARNING_LINE if first_key in _WARNING_TEXTS else None


class _SelectableText(QTextBrowser):
    def __init__(self, text: str, parent=None, warning_line=None):
        super().__init__(parent)
        self._warning_line = warning_line
        self.setOpenExternalLinks(False)
        self.setOpenLinks(False)
        self.anchorClicked.connect(lambda url: QDesktopServices.openUrl(url))
        self.setReadOnly(True)
        self.setFrameShape(QFrame.NoFrame)
        from modules.qt.utils import setup_text_browser_context_menu
        setup_text_browser_context_menu(self)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self.document().setDocumentMargin(0)
        self.setContentsMargins(0, 0, 0, 0)
        self._apply_theme()
        self._set_text(text)
        self._adjust_height()
        self.document().contentsChanged.connect(self._adjust_height)

    def _set_text(self, text: str):
        # setPlainText donne à tout le texte le format du curseur : laissé dans
        # l'avertissement par un clic, il mettrait toute la section en rouge
        self.setTextCursor(QTextCursor(self.document()))
        self.setPlainText(text)
        if self._warning_line is None:
            return
        cursor = QTextCursor(self.document().findBlockByNumber(self._warning_line))
        cursor.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
        fmt = QTextCharFormat()
        fmt.setFontWeight(QFont.Bold)
        # Rouge du thème, lisible sur fond clair comme sur fond sombre
        fmt.setForeground(QColor(get_current_theme()["memory_red"]))
        cursor.mergeCharFormat(fmt)

    def _apply_theme(self):
        theme = get_current_theme()
        link_color = theme.get("link", "#0066cc")
        self.setStyleSheet(
            f"QTextBrowser {{ background: transparent; color: {theme['text']}; "
            f"border: none; padding: 0px; }} "
            f"a {{ color: {link_color}; }}"
        )
        self.setFont(_get_current_font(10))

    def retranslate(self, text: str):
        self._apply_theme()
        self._set_text(text)

    def _adjust_height(self):
        doc_h = int(self.document().size().height()) + 4
        self.setFixedHeight(max(doc_h, 20))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._adjust_height()

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self.verticalScrollBar().setValue(0)

    def wheelEvent(self, event):
        event.ignore()

    def keyPressEvent(self, event):
        # Home/End : laisser remonter à la fenêtre du guide (scroll tout en
        # haut/bas), au lieu du comportement natif QTextBrowser (déplacer le
        # curseur de texte en lecture seule dans ce widget uniquement).
        if event.key() in (Qt.Key_Home, Qt.Key_End):
            event.ignore()
            return
        super().keyPressEvent(event)


class _LinkText(QTextBrowser):
    def __init__(self, html: str, parent=None):
        super().__init__(parent)
        self.setOpenExternalLinks(False)
        self.setOpenLinks(False)
        self.anchorClicked.connect(self._on_anchor_clicked)
        self.setReadOnly(True)
        self.setFrameShape(QFrame.NoFrame)
        from modules.qt.utils import setup_text_browser_context_menu
        setup_text_browser_context_menu(self)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
        self.document().setDocumentMargin(0)
        self.setContentsMargins(0, 0, 0, 0)
        self._apply_theme()
        self.setHtml(html)
        self._adjust_height()
        self.document().contentsChanged.connect(self._adjust_height)

    def _apply_theme(self):
        theme = get_current_theme()
        link_color = theme.get("link", "#0066cc")
        self.setStyleSheet(
            f"QTextBrowser {{ background: transparent; color: {theme['text']}; "
            f"border: none; padding: 0px; }} "
            f"a {{ color: {link_color}; }}"
        )
        self.setFont(_get_current_font(10))

    def retranslate(self, html: str):
        self._apply_theme()
        self.setHtml(html)

    def _on_anchor_clicked(self, url: QUrl):
        if url.isLocalFile():
            path = os.path.realpath(url.toLocalFile())
            from modules.qt.utils import windows_program
            explorer = windows_program("explorer.exe")
            try:
                if os.path.isdir(path):
                    subprocess.Popen([explorer, path])
                else:
                    subprocess.Popen([explorer, "/select,", path])
            except Exception:
                pass  # sans conséquence : simple ouverture de l'Explorateur, rien n'est modifié
        else:
            QDesktopServices.openUrl(url)

    def _adjust_height(self):
        doc_h = int(self.document().size().height()) + 4
        self.setFixedHeight(max(doc_h, 20))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._adjust_height()

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self.verticalScrollBar().setValue(0)

    def wheelEvent(self, event):
        event.ignore()

    def keyPressEvent(self, event):
        # Home/End : laisser remonter à la fenêtre du guide (scroll tout en
        # haut/bas), au lieu du comportement natif QTextBrowser (déplacer le
        # curseur de texte en lecture seule dans ce widget uniquement).
        if event.key() in (Qt.Key_Home, Qt.Key_End):
            event.ignore()
            return
        super().keyPressEvent(event)


def _make_action_button(parent, text: str, callback) -> QPushButton:
    theme = get_current_theme()
    btn = QPushButton(text, parent)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setFont(_get_current_font(10))
    btn.setStyleSheet(
        f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
        f"border: 1px solid #aaaaaa; padding: 3px 10px; }} "
        f"QPushButton:hover {{ background: {theme['separator']}; }}"
    )
    btn.clicked.connect(callback)
    return btn


# ═══════════════════════════════════════════════════════════════════════════════
# Section collapsible
# ═══════════════════════════════════════════════════════════════════════════════

class _CollapsibleSection(QWidget):
    def __init__(self, title_key: str, section_idx: int, parent=None):
        super().__init__(parent)
        self._idx = section_idx
        self._title_key = title_key
        self._collapsed = _section_collapsed_state.get(section_idx, True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(0)

        self._btn = QPushButton()
        self._btn.setFlat(True)
        self._btn.setCursor(Qt.PointingHandCursor)
        self._btn.clicked.connect(self._toggle)
        layout.addWidget(self._btn)

        self._content = QWidget()
        self._content_layout = QVBoxLayout(self._content)
        self._content_layout.setContentsMargins(0, 0, 0, 0)
        self._content_layout.setSpacing(4)
        layout.addWidget(self._content)

        self._content.setVisible(not self._collapsed)
        self._apply_theme()

    def _apply_theme(self):
        theme = get_current_theme()
        self._btn.setStyleSheet(
            f"QPushButton {{ background: {theme['bg']}; color: {theme['text']}; "
            f"text-align: left; padding: 4px 10px; font-weight: bold; }} "
            f"QPushButton:hover {{ background: {theme['toolbar_bg']}; }}"
        )
        font = _get_current_font(12)
        font.setBold(True)
        self._btn.setFont(font)
        self._update_btn_text()

    def _update_btn_text(self):
        arrow = "\u25ba" if self._collapsed else "\u25bc"
        self._btn.setText(f"{arrow}  {_(self._title_key)}")

    def retranslate(self):
        self._apply_theme()

    def _toggle(self):
        self._collapsed = not self._collapsed
        _section_collapsed_state[self._idx] = self._collapsed
        self._content.setVisible(not self._collapsed)
        self._update_btn_text()

    def add_widget(self, widget: QWidget):
        self._content_layout.addWidget(widget)

    def add_button(self, text: str, callback) -> QPushButton:
        btn = _make_action_button(self._content, text, callback)
        self._content_layout.addWidget(btn, alignment=Qt.AlignLeft)
        self._content_layout.setContentsMargins(20, 0, 20, 10)
        return btn

    def add_buttons_row(self, buttons: list) -> QWidget:
        row = QWidget(self._content)
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(20, 0, 20, 10)
        row_layout.setSpacing(6)
        row_layout.setAlignment(Qt.AlignLeft)
        for text, cb in buttons:
            btn = _make_action_button(row, text, cb)
            row_layout.addWidget(btn)
        self._content_layout.addWidget(row)
        return row


# ═══════════════════════════════════════════════════════════════════════════════
# Fonctions d'export (polices, icônes)
# ═══════════════════════════════════════════════════════════════════════════════

class _ExportSuccessDialog(AppWindowMixin, QDialog):
    """Dialogue de succès d'export (police/icônes), NON modal, avec thème, police
    et langue à la volée. title_key/message_key sont des clés de traduction ;
    message_kwargs est passé au formatage du message (filename/count)."""

    def __init__(self, parent, title_key, message_key, message_kwargs, folder_path, first_file):
        super().__init__(parent)
        self._setup_window()
        self.setWindowFlags(Qt.Window)
        self.set_window_title(title_key)
        self._message_key = message_key
        self._message_kwargs = message_kwargs or {}
        self._first_file = first_file
        self.resize(500, 150)

        ico_path = resource_path("icons/MosaicView.ico")
        if os.path.exists(ico_path):
            self.setWindowIcon(QIcon(ico_path))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 15, 20, 15)
        layout.setSpacing(8)

        self._msg_lbl = QLabel()
        self._msg_lbl.setTextFormat(Qt.PlainText)
        self._msg_lbl.setWordWrap(True)
        self._msg_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._msg_lbl)

        self._folder_norm = os.path.abspath(folder_path)
        self._link_lbl = QLabel()
        # Lien vers le dossier, chemin échappé (_retranslate)
        self._link_lbl.setTextFormat(Qt.RichText)
        self._link_lbl.setOpenExternalLinks(False)
        self._link_lbl.setCursor(Qt.PointingHandCursor)
        self._link_lbl.setAlignment(Qt.AlignCenter)
        self._link_lbl.mousePressEvent = (
            lambda e: self._open_explorer() if e.button() == Qt.LeftButton else None
        )
        from modules.qt.utils import setup_path_label_context_menu
        setup_path_label_context_menu(self._link_lbl, lambda: self._folder_norm, self._open_explorer)
        layout.addWidget(self._link_lbl)

        self._btn_ok = QPushButton()
        self._btn_ok.setCursor(Qt.PointingHandCursor)
        self._btn_ok.clicked.connect(self.close)
        layout.addWidget(self._btn_ok, alignment=Qt.AlignHCenter)

        self._connect_language()

    def _open_explorer(self):
        from modules.qt.library_window import _explorer_select
        target = os.path.abspath(self._first_file).replace('/', '\\')
        _explorer_select(target)

    def _retranslate(self):
        theme = get_current_theme()
        font = _get_current_font()
        self.setStyleSheet(f"QDialog {{ background: {theme['bg']}; color: {theme['text']}; }}")
        self._msg_lbl.setText(_(self._message_key, **self._message_kwargs))
        self._msg_lbl.setFont(font)
        self._msg_lbl.setStyleSheet(f"color: {theme['text']};")
        # Lien : bleu clair (#4A9EFF) lisible en mode clair ET sombre (convention projet)
        import html
        self._link_lbl.setText(
            f'<a href="explorer://{html.escape(self._first_file, quote=True)}" '
            f'style="color:#4A9EFF;">{html.escape(self._folder_norm)}</a>')
        self._link_lbl.setStyleSheet("color: #4A9EFF; text-decoration: underline;")
        self._link_lbl.setFont(font)
        self._btn_ok.setText(_("buttons.ok"))
        self._btn_ok.setFont(font)
        self._btn_ok.setStyleSheet(
            f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 4px 12px; }} "
            f"QPushButton:hover {{ background: {theme['separator']}; }}"
        )


def _show_success_dialog(parent, title_key, message_key, message_kwargs, folder_path, first_file):
    _ExportSuccessDialog(parent, title_key, message_key, message_kwargs,
                         folder_path, first_file).show_nonmodal()


def _copy_resource_files(pairs):
    """Copie [(source, destination)] : (destinations copiées, échecs
    [(nom, message brut de l'erreur)]). Une source absente est passée ; une
    copie qui échoue (dossier protégé, disque plein, fichier ouvert ailleurs)
    est rendue, jamais avalée — _report_export la signale."""
    copied, failures = [], []
    for source, dest in pairs:
        if not os.path.exists(source):
            continue
        try:
            shutil.copy2(source, dest)
            copied.append(dest)
        except Exception as e:
            from modules.qt.error_log import log_if_unexpected
            log_if_unexpected(e)
            failures.append((os.path.basename(dest), str(e)))
    return copied, failures


def _report_export(parent, copied, failures, title_key, success_key, save_dir, not_found_key):
    """Fin d'un export de fichiers de l'application (polices, son, icônes) :
    fenêtre de succès, plus la liste des fichiers non copiés s'il y en a ;
    toutes les copies échouées → erreur avec la vraie raison ; aucune source
    trouvée → `not_found_key`."""
    if copied:
        _show_success_dialog(parent, title_key, success_key, {"count": len(copied)},
                             save_dir, copied[0])
        if failures:
            from modules.qt.archive_loader import _MessageDialog
            # Texte recalculé à chaque affichage (changement de langue)
            _MessageDialog(
                parent, "messages.warnings.files_ignored.title",
                lambda f=failures[:20], m=len(failures) > 20: "\n".join(
                    [_("messages.warnings.files_ignored.not_copied", name=n, error=err)
                     for n, err in f] + (["…"] if m else [])),
            ).show_nonmodal()
    elif failures:
        ErrorDialog(parent, title_key,
                    lambda err=failures[0][1]: _("messages.errors.export_error", error=err)).show_nonmodal()
    else:
        ErrorDialog(parent, "messages.errors.file_not_found.title",
                    lambda: _(not_found_key)).show_nonmodal()


def _font_filters():
    return [file_filter("dialogs.file_filters.ttf", "*.ttf"),
            file_filter("dialogs.file_filters.all_files", "*")]


def export_piqad_font(parent_widget):
    cfg = get_config_manager()
    initial = os.path.join(cfg.get('last_open_dir', ""), PIQAD_FONT_FILE)
    ask_save_file(parent_widget, "help.language_export_piqad", initial, _font_filters(),
                  lambda path: _write_piqad_font(parent_widget, path) if path else None)


def _write_piqad_font(parent_widget, save_path):
    cfg = get_config_manager()
    cfg.set('last_open_dir', os.path.dirname(os.path.abspath(save_path)))
    font_source = resource_path(os.path.join("fonts", PIQAD_FONT_FILE))
    if not os.path.exists(font_source):
        ErrorDialog(parent_widget, "messages.errors.file_not_found.title",
                    lambda p=font_source: _("messages.errors.font_source_not_found", path=p)).show_nonmodal()
        return
    try:
        shutil.copy2(font_source, save_path)
        filename = os.path.basename(save_path)
        _show_success_dialog(
            parent_widget,
            "help.language_export_piqad",
            "help.language_export_piqad_success",
            {"filename": filename},
            os.path.dirname(save_path),
            save_path,
        )
    except Exception as e:
        ErrorDialog(parent_widget, "messages.errors.file_not_found.title",
                    lambda err=e: _("messages.errors.export_error", error=err)).show_nonmodal()


def export_tengwar_fonts(parent_widget):
    cfg = get_config_manager()
    initial = os.path.join(cfg.get('last_open_dir', ""), TENGWAR_FONT_FILES[0])
    ask_save_file(parent_widget, "help.language_export_tengwar", initial, _font_filters(),
                  lambda path: _write_tengwar_fonts(parent_widget, path) if path else None)


def _write_tengwar_fonts(parent_widget, save_path):
    cfg = get_config_manager()
    cfg.set('last_open_dir', os.path.dirname(os.path.abspath(save_path)))
    save_dir = os.path.dirname(save_path)
    copied, failures = _copy_resource_files(
        [(resource_path(os.path.join("fonts", f)), os.path.join(save_dir, f))
         for f in TENGWAR_FONT_FILES])
    _report_export(parent_widget, copied, failures,
                   "help.language_export_tengwar", "help.language_export_tengwar_success",
                   save_dir, "messages.errors.no_tengwar_font")


_WILHELM_SCREAM_FILES = ["Wilhelm_Scream.ogg", "Wilhelm_Scream.wav"]


def export_wilhelm_scream(parent_widget):
    ask_directory(parent_widget, "help.wilhelm_scream_save",
                  get_config_manager().get('last_open_dir', ""),
                  lambda save_dir: _write_wilhelm_scream(parent_widget, save_dir) if save_dir else None)


def _write_wilhelm_scream(parent_widget, save_dir):
    get_config_manager().set('last_open_dir', save_dir)
    copied, failures = _copy_resource_files(
        [(resource_path(os.path.join("Sound", f)), os.path.join(save_dir, f))
         for f in _WILHELM_SCREAM_FILES])
    _report_export(parent_widget, copied, failures,
                   "help.wilhelm_scream_save", "help.wilhelm_scream_save_success",
                   save_dir, "messages.errors.no_wilhelm_scream_found")


def save_all_icons(parent_widget):
    ask_directory(parent_widget, "help.icons_save_all",
                  get_config_manager().get('last_open_dir', ""),
                  lambda save_dir: _write_all_icons(parent_widget, save_dir) if save_dir else None)


def _write_all_icons(parent_widget, save_dir):
    get_config_manager().set('last_open_dir', save_dir)
    icons_dir = resource_path("icons")
    icon_files = []
    if os.path.exists(icons_dir):
        for f in os.listdir(icons_dir):
            if f.lower().endswith(".png"):
                icon_files.append(("icons", f))
    ico_path = resource_path("icons/MosaicView.ico")
    if os.path.exists(ico_path):
        icon_files.append(("icons", "MosaicView.ico"))

    copied, failures = _copy_resource_files(
        [(resource_path(os.path.join(folder, filename)), os.path.join(save_dir, filename))
         for folder, filename in icon_files])
    _report_export(parent_widget, copied, failures,
                   "help.icons_save_all", "help.icons_saved_success",
                   save_dir, "messages.errors.no_icons_found")


# ═══════════════════════════════════════════════════════════════════════════════
# Fenêtre principale du guide
# ═══════════════════════════════════════════════════════════════════════════════

class _HelpDialog(AppWindowMixin, QDialog):

    def __init__(self, parent_widget, callbacks: dict):
        super().__init__(parent_widget)
        self._setup_window()
        self._parent_widget = parent_widget
        self._callbacks = callbacks

        self.set_window_title("help.title")
        self.resize(720, 600)
        self.setWindowFlags(self.windowFlags() | Qt.Window)

        ico_path = resource_path("icons/MosaicView.ico")
        if os.path.exists(ico_path):
            self.setWindowIcon(QIcon(ico_path))

        self._build_ui()
        self._apply_theme()

        # Textes posés par _build_ui
        self._connect_language(apply_now=False)
        self.finished.connect(self._on_close)

    # ── Construction de l'UI (une seule fois) ─────────────────────────────────

    def _build_ui(self):
        theme = get_current_theme()

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)
        main_layout.setSpacing(6)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self._scroll_content = QWidget()
        self._content_layout = QVBoxLayout(self._scroll_content)
        self._content_layout.setContentsMargins(10, 0, 10, 10)
        self._content_layout.setSpacing(0)
        self._content_layout.setAlignment(Qt.AlignTop)

        self._scroll.setWidget(self._scroll_content)
        main_layout.addWidget(self._scroll, stretch=1)

        # Titre
        self._title_lbl = QLabel()
        title_font = _get_current_font(16)
        title_font.setBold(True)
        self._title_lbl.setFont(title_font)
        self._title_lbl.setText(_("help.title"))
        self._title_lbl.setAlignment(Qt.AlignCenter)
        self._content_layout.addWidget(self._title_lbl)

        # Liste des sections : (title_key_or_"", content_key_or_SPECIAL) ;
        # content_key peut être un tuple de clés, affichées l'une après
        # l'autre (_section_text)
        self._SECTIONS = [
            ("",                          "help.intro"),
            ("help.open_files",           "help.open_files_content"),
            ("help.scan",                 "help.scan_content"),
            ("help.mosaic",               ("help.mosaic_content", "help.mosaic_frames_content")),
            ("help.save",                 ("help.save_content", "help.save_questions_content")),
            ("help.zip_compression",      "help.zip_compression_content"),
            ("help.icon_toolbar",         "help.icon_toolbar_content"),
            ("help.renumber",             "help.renumber_content"),
            ("help.sort",                 "help.sort_content"),
            ("dialogs.duplicates.window_title", "help.duplicates_content"),
            ("help.flatten",              "help.flatten_content"),
            ("help.viewer",               "help.viewer_content"),
            ("help.viewer_tools",         ("help.viewer_tools_content", "help.viewer_work_content")),
            ("help.bookmarks",            "help.bookmarks_content"),
            ("help.straighten",           "help.straighten_content"),
            ("help.macro",                "help.macro_content"),
            ("help.resize_pages",         ("help.resize_pages_content",
                                           "help.resize_pages_questions_content")),
            ("help.convert_pages",        ("help.convert_pages_content", "help.page_preview_content")),
            ("help.join_pages",           "help.join_pages_content"),
            ("help.split_pages",          "help.split_pages_content"),
            ("help.create_icon",          "help.create_icon_content"),
            ("help.batch_convert",        ("help.batch_convert_content",
                                           "help.batch_all_content",
                                           "help.system_files_content",
                                           "help.batch_extensions_content")),
            ("menu.batch_page_clean",     ("help.batch_page_clean_content", "help.system_files_content")),
            ("menu.batch_page_size",      ("help.batch_page_size_content", "help.system_files_content")),
            ("menu.batch_page_weight",    ("help.batch_page_weight_content", "help.system_files_content",
                                           "help.page_preview_content")),
            ("dialogs.page_tags.window_title", ("help.batch_page_tags_content", "help.system_files_content")),
            ("help.metadata",             "METADATA_SECTION"),
            ("help.page_types",           ("help.page_types_content", "help.page_types_skip_content")),
            ("help.library",              "help.library_content"),
            ("help.shortcuts",            "help.shortcuts_content"),
            ("help.dark_mode",            "help.dark_mode_content"),
            ("help.other",                "help.other_content"),
            ("help.nfo_editor",           "help.nfo_editor_content"),
            ("help.explorer_thumbnails",  "help.explorer_thumbnails_content"),
            ("help.language",             "LANGUAGE_SECTION"),
            ("help.config_dir",           "CONFIG_DIR_SECTION"),
            ("help.config_files",         "CONFIG_SECTION"),
            ("help.icons",                "ICONS_SECTION"),
            ("help.split_ui",             "help.split_ui_content"),
            ("help.license_gpl",          "LICENSE_GPL_SECTION"),
            ("help.license_unrar",        "LICENSE_UNRAR_SECTION"),
            ("help.license_7zip",         "LICENSE_7ZIP_SECTION"),
            ("help.wilhelm_scream",       "WILHELM_SCREAM_SECTION"),
            ("help.credits",              "help.credits_content"),
        ]

        # Widgets à mettre à jour lors du retranslate
        self._intro_widget: _SelectableText | None = None
        self._sections: list[_CollapsibleSection] = []
        # Par section spéciale : références aux sous-widgets
        self._section_widgets: dict = {}  # title_key → dict de widgets

        for idx, (title_key, content_key) in enumerate(self._SECTIONS):
            if not title_key:
                # Intro
                w = _SelectableText(_(content_key))
                w.setContentsMargins(20, 0, 20, 10)
                self._content_layout.addWidget(w)
                self._intro_widget = (w, content_key)
                continue

            section = _CollapsibleSection(title_key, idx)
            self._content_layout.addWidget(section)
            self._sections.append(section)
            sw = {}

            if content_key == "METADATA_SECTION":
                sw = self._build_metadata_section(section)
            elif content_key == "LANGUAGE_SECTION":
                sw = self._build_language_section(section)
            elif content_key == "CONFIG_DIR_SECTION":
                sw = self._build_config_dir_section(section)
            elif content_key == "CONFIG_SECTION":
                sw = self._build_config_section(section)
            elif content_key == "ICONS_SECTION":
                sw = self._build_icons_section(section)
            elif content_key == "WILHELM_SCREAM_SECTION":
                sw = self._build_wilhelm_scream_section(section)
            elif content_key == "LICENSE_GPL_SECTION":
                sw = self._build_license_section(section, "labels.license_text",
                                                  "labels.view_full_license",
                                                  self._open_full_gpl)
            elif content_key == "LICENSE_UNRAR_SECTION":
                sw = self._build_license_section(section, "labels.license_unrar_text",
                                                  "labels.view_full_unrar_license",
                                                  self._open_full_unrar)
            elif content_key == "LICENSE_7ZIP_SECTION":
                sw = self._build_license_section(section, "labels.license_7zip_text",
                                                  "labels.view_full_7zip_license",
                                                  self._open_full_7zip)
            else:
                pady = (5, 10) if title_key == "help.credits" else (0, 10)
                w = _SelectableText(_section_text(content_key),
                                    warning_line=_warning_line(content_key))
                w.setContentsMargins(20, pady[0], 20, pady[1])
                section.add_widget(w)
                sw = {"text": (w, content_key)}

            self._section_widgets[title_key] = sw

        # Bouton Fermer (hors scroll)
        self._close_btn = QPushButton(_("buttons.close"))
        self._close_btn.setCursor(Qt.PointingHandCursor)
        close_font = _get_current_font(10)
        close_font.setBold(True)
        self._close_btn.setFont(close_font)
        self._close_btn.clicked.connect(self.close)
        main_layout.addWidget(self._close_btn, alignment=Qt.AlignHCenter)

    # ── Builders de sections spéciales ────────────────────────────────────────

    def _build_metadata_section(self, section: _CollapsibleSection) -> dict:
        url_scraper = "https://github.com/cbanack/comic-vine-scraper"
        html = self._metadata_html(url_scraper)
        lw = _LinkText(html)
        lw.setContentsMargins(20, 0, 20, 10)
        section.add_widget(lw)
        return {"lw": lw, "url_scraper": url_scraper}

    def _metadata_html(self, url_scraper: str) -> str:
        import html as _html
        theme = get_current_theme()
        link_color = theme.get("link", "#0066cc")
        text = _("help.metadata_content")
        scraper_link = f'<a href="{_html.escape(url_scraper)}" style="color:{link_color};">cbanack/comic-vine-scraper</a>'
        escaped = _html.escape(text).replace("\n", "<br>")
        escaped = escaped.replace("{scraper}", scraper_link)
        return escaped

    def _build_language_section(self, section: _CollapsibleSection) -> dict:
        url_piqad   = "https://github.com/dadap/pIqaD-fonts"
        url_tengwar = "https://www.dafont.com/fr/tengwar-annatar.font"
        regular_w = italic_w = fonts_w = None
        buttons_row = None

        content_text = _("help.language_content")
        full = content_text.replace("{url_piqad}", url_piqad).replace("{url_tengwar}", url_tengwar)
        regular, fonts_parts, italic_parts = _split_language_paragraphs(full, url_piqad, url_tengwar)

        if regular:
            regular_w = _SelectableText("\n\n".join(regular))
            regular_w.setContentsMargins(20, 0, 20, 5)
            section.add_widget(regular_w)

        if fonts_parts:
            html = _text_with_links_html("\n\n".join(fonts_parts), [url_piqad, url_tengwar])
            fonts_w = _LinkText(html)
            fonts_w.setContentsMargins(20, 0, 20, 5)
            section.add_widget(fonts_w)
            buttons_row = section.add_buttons_row([
                (_("help.language_export_piqad"),   self._callbacks.get("export_piqad_font",   lambda: None)),
                (_("help.language_export_tengwar"), self._callbacks.get("export_tengwar_fonts", lambda: None)),
            ])

        if italic_parts:
            italic_w = _SelectableText("\n\n".join(italic_parts))
            italic_w.setContentsMargins(20, 0, 20, 10)
            f = italic_w.font()
            f.setItalic(True)
            italic_w.setFont(f)
            section.add_widget(italic_w)

        return {
            "regular_w": regular_w,
            "fonts_w": fonts_w,
            "italic_w": italic_w,
            "buttons_row": buttons_row,
            "url_piqad": url_piqad,
            "url_tengwar": url_tengwar,
        }

    def _build_config_dir_section(self, section: _CollapsibleSection) -> dict:
        config_dir   = os.path.join(os.path.realpath(os.environ["APPDATA"]), "MosaicView")
        config_fname = ".mosaicview_config.json"
        config_path  = os.path.join(config_dir, config_fname)

        si_note = _SelectableText(_("help.config_single_instance_note"))
        si_note.setContentsMargins(20, 0, 20, 0)
        section.add_widget(si_note)

        reg_note = _SelectableText(_("help.config_registry_note"))
        reg_note.setContentsMargins(20, 10, 20, 10)
        section.add_widget(reg_note)

        config_text = _("help.config_dir_content").replace("{config_dir}", config_dir)
        html = _text_with_explorer_links_html(
            config_text,
            [(config_dir, config_dir), (config_fname, config_path)],
            None,
        )
        lw = _LinkText(html)
        lw.setContentsMargins(20, 0, 20, 5)
        section.add_widget(lw)

        clear_btn = section.add_button(
            _("help.config_clear_config"),
            self._callbacks.get("clear_config_file", lambda: None),
        )

        return {
            "lw": lw,
            "clear_btn": clear_btn,
            "si_note": si_note,
            "reg_note": reg_note,
            "config_dir": config_dir,
            "config_fname": config_fname,
            "config_path": config_path,
        }

    def _build_config_section(self, section: _CollapsibleSection) -> dict:
        temp_dir     = os.path.join(os.path.realpath(tempfile.gettempdir()), "MosaicViewTemp")

        config_text = _("help.config_files_content").replace("{temp_dir}", temp_dir)
        html = _text_with_explorer_links_html(
            config_text,
            [(temp_dir, temp_dir)],
            None,
        )
        lw = _LinkText(html)
        lw.setContentsMargins(20, 0, 20, 5)
        section.add_widget(lw)

        btns_row = section.add_buttons_row([
            (_("help.config_clear_temp"),   self._callbacks.get("clear_temp_files_with_message", lambda: None)),
            (_("help.config_clear_recent"), self._callbacks.get("clear_recent_files",            lambda: None)),
        ])

        clip_note = _SelectableText(_("help.config_clipboard_note"))
        clip_note.setContentsMargins(20, 10, 20, 0)
        section.add_widget(clip_note)

        clip_btn = section.add_button(
            _("help.config_clear_clipboard"),
            self._callbacks.get("clear_clipboard_files", lambda: None),
        )

        log_note = _SelectableText(_("help.config_log_note"))
        log_note.setContentsMargins(20, 10, 20, 10)
        section.add_widget(log_note)

        error_log_lw = _LinkText(_error_log_note_html())
        error_log_lw.setContentsMargins(20, 0, 20, 5)
        section.add_widget(error_log_lw)

        from modules.qt.error_log_dialog_qt import show_error_log, send_error_log_by_mail
        error_log_btns = section.add_buttons_row([
            (_("help.config_open_error_log"), lambda: show_error_log(self)),
            (_("help.config_send_error_log"), lambda: send_error_log_by_mail(self)),
        ])

        return {
            "lw": lw,
            "btns_row": btns_row,
            "clip_note": clip_note,
            "clip_btn": clip_btn,
            "log_note": log_note,
            "error_log_lw": error_log_lw,
            "error_log_btns": error_log_btns,
            "temp_dir": temp_dir,
        }

    def _build_icons_section(self, section: _CollapsibleSection) -> dict:
        url_icons = "https://www.freepik.com/author/juicy-fish/icons/juicy-fish-sketchy_908#from_element=resource_detail"
        html = _text_with_links_html(_("help.icons_content"), [url_icons])
        lw = _LinkText(html)
        lw.setContentsMargins(20, 0, 20, 5)
        section.add_widget(lw)
        btn = section.add_button(
            _("help.icons_save_all"),
            self._callbacks.get("save_all_icons", lambda: None),
        )
        return {"lw": lw, "btn": btn, "url_icons": url_icons}

    def _build_wilhelm_scream_section(self, section: _CollapsibleSection) -> dict:
        url_wilhelm = "https://en.wikipedia.org/wiki/Wilhelm_scream"
        html = _text_with_links_html(_("help.wilhelm_scream_content"), [url_wilhelm])
        lw = _LinkText(html)
        lw.setContentsMargins(20, 0, 20, 5)
        section.add_widget(lw)
        btn = section.add_button(
            _("help.wilhelm_scream_save"),
            self._callbacks.get("export_wilhelm_scream", lambda: None),
        )
        return {"lw": lw, "btn": btn, "url_wilhelm": url_wilhelm}

    def _build_license_section(self, section, text_key, btn_key, open_func) -> dict:
        html = _text_with_angle_bracket_links_html(_(text_key))
        lw = _LinkText(html)
        lw.setContentsMargins(20, 0, 20, 5)
        section.add_widget(lw)

        btn = _make_action_button(section._content, _(btn_key), open_func)
        btn_font = btn.font()
        btn_font.setBold(True)
        btn.setFont(btn_font)
        section._content_layout.addWidget(btn, alignment=Qt.AlignLeft)
        section._content_layout.setContentsMargins(20, 0, 20, 10)
        return {"lw": lw, "btn": btn, "text_key": text_key, "btn_key": btn_key}

    # ── Callbacks licences ────────────────────────────────────────────────────

    def _open_full_gpl(self):
        from modules.qt.license_dialog_qt import show_full_license_window_qt
        show_full_license_window_qt(self)

    def _open_full_unrar(self):
        from modules.qt.license_dialog_qt import show_full_unrar_license_window_qt
        show_full_unrar_license_window_qt(self)

    def _open_full_7zip(self):
        from modules.qt.license_dialog_qt import show_full_7zip_license_window_qt
        show_full_7zip_license_window_qt(self)

    # ── Thème ─────────────────────────────────────────────────────────────────

    def _apply_theme(self):
        theme = get_current_theme()
        self.setStyleSheet(f"QDialog {{ background: {theme['bg']}; color: {theme['text']}; }}")
        self._scroll_content.setStyleSheet(f"background: {theme['bg']};")
        self._title_lbl.setStyleSheet(f"color: {theme['text']}; padding-bottom: 10px;")

        btn_style = (
            f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 5px 20px; }} "
            f"QPushButton:hover {{ background: {theme['separator']}; }}"
        )
        self._close_btn.setStyleSheet(btn_style)

    # ── Retranslate (sans recréer la fenêtre) ─────────────────────────────────

    def _retranslate(self):
        # Titre
        title_font = _get_current_font(16)
        title_font.setBold(True)
        self._title_lbl.setFont(title_font)
        self._title_lbl.setText(_("help.title"))

        # Bouton fermer
        close_font = _get_current_font(10)
        close_font.setBold(True)
        self._close_btn.setFont(close_font)
        self._close_btn.setText(_("buttons.close"))

        # Intro
        if self._intro_widget:
            w, key = self._intro_widget
            w.retranslate(_(key))

        # Sections
        for section in self._sections:
            section.retranslate()
            title_key = section._title_key
            sw = self._section_widgets.get(title_key, {})

            if title_key == "help.metadata":
                sw["lw"].retranslate(self._metadata_html(sw["url_scraper"]))
            elif title_key == "help.language":
                self._retranslate_language_section(sw)
            elif title_key == "help.config_dir":
                self._retranslate_config_dir_section(sw)
            elif title_key == "help.config_files":
                self._retranslate_config_section(sw)
            elif title_key == "help.icons":
                self._retranslate_icons_section(sw)
            elif title_key == "help.wilhelm_scream":
                self._retranslate_wilhelm_scream_section(sw)
            elif title_key in ("help.license_gpl", "help.license_unrar", "help.license_7zip"):
                self._retranslate_license_section(sw)
            else:
                if "text" in sw:
                    w, key = sw["text"]
                    w.retranslate(_section_text(key))

    def _retranslate_language_section(self, sw: dict):
        url_piqad   = sw["url_piqad"]
        url_tengwar = sw["url_tengwar"]
        content_text = _("help.language_content")
        full = content_text.replace("{url_piqad}", url_piqad).replace("{url_tengwar}", url_tengwar)
        regular, fonts_parts, italic_parts = _split_language_paragraphs(full, url_piqad, url_tengwar)

        if sw.get("regular_w") and regular:
            sw["regular_w"].retranslate("\n\n".join(regular))
        if sw.get("fonts_w") and fonts_parts:
            html = _text_with_links_html("\n\n".join(fonts_parts), [url_piqad, url_tengwar])
            sw["fonts_w"].retranslate(html)
        if sw.get("italic_w") and italic_parts:
            sw["italic_w"].retranslate("\n\n".join(italic_parts))
            f = sw["italic_w"].font()
            f.setItalic(True)
            sw["italic_w"].setFont(f)
        # Boutons de la ligne export
        if sw.get("buttons_row"):
            row = sw["buttons_row"]
            btns = [b for b in row.findChildren(QPushButton)]
            keys = ["help.language_export_piqad", "help.language_export_tengwar"]
            theme = get_current_theme()
            btn_style = (
                f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
                f"border: 1px solid #aaaaaa; padding: 3px 10px; }} "
                f"QPushButton:hover {{ background: {theme['separator']}; }}"
            )
            for btn, key in zip(btns, keys):
                btn.setText(_(key))
                btn.setFont(_get_current_font(10))
                btn.setStyleSheet(btn_style)

    def _retranslate_config_dir_section(self, sw: dict):
        config_dir   = sw["config_dir"]
        config_fname = sw["config_fname"]
        config_path  = sw["config_path"]
        sw["si_note"].retranslate(_("help.config_single_instance_note"))
        sw["reg_note"].retranslate(_("help.config_registry_note"))
        config_text  = _("help.config_dir_content").replace("{config_dir}", config_dir)
        html = _text_with_explorer_links_html(
            config_text,
            [(config_dir, config_dir), (config_fname, config_path)],
            None,
        )
        sw["lw"].retranslate(html)
        sw["clear_btn"].setText(_("help.config_clear_config"))
        sw["clear_btn"].setFont(_get_current_font(10))
        theme = get_current_theme()
        sw["clear_btn"].setStyleSheet(
            f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 3px 10px; }} "
            f"QPushButton:hover {{ background: {theme['separator']}; }}"
        )

    def _retranslate_config_section(self, sw: dict):
        temp_dir     = sw["temp_dir"]
        config_text  = _("help.config_files_content").replace("{temp_dir}", temp_dir)
        html = _text_with_explorer_links_html(
            config_text,
            [(temp_dir, temp_dir)],
            None,
        )
        sw["lw"].retranslate(html)
        sw["clip_note"].retranslate(_("help.config_clipboard_note"))
        sw["log_note"].retranslate(_("help.config_log_note"))
        sw["error_log_lw"].retranslate(_error_log_note_html())
        # Boutons de la ligne config
        theme = get_current_theme()
        btn_style = (
            f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 3px 10px; }} "
            f"QPushButton:hover {{ background: {theme['separator']}; }}"
        )
        btns = [b for b in sw["btns_row"].findChildren(QPushButton)]
        keys = ["help.config_clear_temp", "help.config_clear_recent"]
        for btn, key in zip(btns, keys):
            btn.setText(_(key))
            btn.setFont(_get_current_font(10))
            btn.setStyleSheet(btn_style)
        sw["clip_btn"].setText(_("help.config_clear_clipboard"))
        sw["clip_btn"].setFont(_get_current_font(10))
        sw["clip_btn"].setStyleSheet(btn_style)
        btns = [b for b in sw["error_log_btns"].findChildren(QPushButton)]
        keys = ["help.config_open_error_log", "help.config_send_error_log"]
        for btn, key in zip(btns, keys):
            btn.setText(_(key))
            btn.setFont(_get_current_font(10))
            btn.setStyleSheet(btn_style)

    def _retranslate_icons_section(self, sw: dict):
        url_icons = sw["url_icons"]
        html = _text_with_links_html(_("help.icons_content"), [url_icons])
        sw["lw"].retranslate(html)
        theme = get_current_theme()
        btn_style = (
            f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 3px 10px; }} "
            f"QPushButton:hover {{ background: {theme['separator']}; }}"
        )
        sw["btn"].setText(_("help.icons_save_all"))
        sw["btn"].setFont(_get_current_font(10))
        sw["btn"].setStyleSheet(btn_style)

    def _retranslate_wilhelm_scream_section(self, sw: dict):
        url_wilhelm = sw["url_wilhelm"]
        html = _text_with_links_html(_("help.wilhelm_scream_content"), [url_wilhelm])
        sw["lw"].retranslate(html)
        theme = get_current_theme()
        btn_style = (
            f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 3px 10px; }} "
            f"QPushButton:hover {{ background: {theme['separator']}; }}"
        )
        sw["btn"].setText(_("help.wilhelm_scream_save"))
        sw["btn"].setFont(_get_current_font(10))
        sw["btn"].setStyleSheet(btn_style)

    def _retranslate_license_section(self, sw: dict):
        html = _text_with_angle_bracket_links_html(_(sw["text_key"]))
        sw["lw"].retranslate(html)
        theme = get_current_theme()
        btn_style = (
            f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 3px 10px; }} "
            f"QPushButton:hover {{ background: {theme['separator']}; }}"
        )
        btn_font = _get_current_font(10)
        btn_font.setBold(True)
        sw["btn"].setText(_(sw["btn_key"]))
        sw["btn"].setFont(btn_font)
        sw["btn"].setStyleSheet(btn_style)

    # ── Navigation clavier ────────────────────────────────────────────────────

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Home:
            self._scroll.verticalScrollBar().setValue(0)
            return
        if event.key() == Qt.Key_End:
            bar = self._scroll.verticalScrollBar()
            bar.setValue(bar.maximum())
            return
        super().keyPressEvent(event)

    # ── Nettoyage ─────────────────────────────────────────────────────────────

    def _on_close(self):
        panel_key = id(self._parent_widget)
        _help_windows.pop(panel_key, None)


# ═══════════════════════════════════════════════════════════════════════════════
# Point d'entrée public
# ═══════════════════════════════════════════════════════════════════════════════

def show_user_guide(parent_widget, callbacks: dict):
    panel_key = id(parent_widget)

    entry = _help_windows.get(panel_key)
    if entry is not None and entry.isVisible():
        entry.raise_()
        entry.activateWindow()
        return

    dlg = _HelpDialog(parent_widget, callbacks)
    _help_windows[panel_key] = dlg
    dlg.show_nonmodal()


# ═══════════════════════════════════════════════════════════════════════════════
# Helpers HTML
# ═══════════════════════════════════════════════════════════════════════════════

def _escape_html(text: str) -> str:
    import html
    return html.escape(text).replace("\n", "<br>")


def _text_with_links_html(text: str, urls: list) -> str:
    import html as _html
    theme = get_current_theme()
    link_color = theme.get("link", "#0066cc")

    result = []
    pos = 0
    pending = [(text.find(u, 0), u) for u in urls if text.find(u, 0) != -1]
    pending.sort()

    for url_pos, url in pending:
        if url_pos < pos:
            continue
        result.append(_html.escape(text[pos:url_pos]).replace("\n", "<br>"))
        result.append(f'<a href="{_html.escape(url)}" style="color:{link_color};">{_html.escape(url)}</a>')
        pos = url_pos + len(url)

    result.append(_html.escape(text[pos:]).replace("\n", "<br>"))
    return "".join(result)


def _text_with_angle_bracket_links_html(text: str) -> str:
    import html as _html
    theme = get_current_theme()
    link_color = theme.get("link", "#0066cc")

    def _replace(m):
        url = m.group(1)
        return f'<a href="{_html.escape(url)}" style="color:{link_color};">{_html.escape(url)}</a>'

    escaped = _html.escape(text).replace("\n", "<br>")
    return re.sub(r"&lt;(https?://[^&]+)&gt;", _replace, escaped)


def _error_log_note_html() -> str:
    """Paragraphe du journal des erreurs : le dossier {errors_dir} est un lien
    qui ouvre l'Explorateur sur le journal (fichier sélectionné), ou sur le
    dossier s'il ne contient encore aucune erreur. Recalculé à chaque
    retraduction : une erreur a pu être enregistrée entre-temps."""
    from modules.qt.error_log import existing_log_path, log_dir
    errors_dir = os.path.realpath(log_dir())
    target = existing_log_path() or errors_dir
    text = (_("help.config_error_log_note").replace("{errors_dir}", errors_dir)
            + " " + _("error_log.privacy_note"))
    return _text_with_explorer_links_html(text, [(errors_dir, target)], None)


def _text_with_explorer_links_html(text: str, replacements: list, _open_explorer_func) -> str:
    import html as _html
    theme = get_current_theme()
    link_color = theme.get("link", "#0066cc")

    result = []
    pos = 0

    candidates = []
    for needle, path in replacements:
        idx = text.find(needle, 0)
        while idx != -1:
            candidates.append((idx, needle, path))
            idx = text.find(needle, idx + 1)
    candidates.sort()

    seen_ranges = []
    filtered = []
    for idx, needle, path in candidates:
        end = idx + len(needle)
        overlap = any(s <= idx < e or s < end <= e for s, e in seen_ranges)
        if not overlap:
            filtered.append((idx, needle, path))
            seen_ranges.append((idx, end))

    for url_pos, needle, path in filtered:
        if url_pos < pos:
            continue
        result.append(_html.escape(text[pos:url_pos]).replace("\n", "<br>"))
        href = QUrl.fromLocalFile(path).toString()
        result.append(
            f'<a href="{_html.escape(href)}" style="color:{link_color};">'
            f'{_html.escape(needle)}</a>'
        )
        pos = url_pos + len(needle)

    result.append(_html.escape(text[pos:]).replace("\n", "<br>"))
    return "".join(result)
