"""
modules/qt/conversion_dialogs_qt.py — Conversion de format d'images.

Toutes les fenêtres supportent :
  - le thème courant (clair/sombre)
  - le changement de langue à la volée via language_signal
  - la police courante via get_current_font

Fonctions publiques :
  convert_selected_images(parent, callbacks)
  show_quality_dialog(parent, target_format, selected_entries, callbacks, page_keys=None)
  show_conversion_complete_dialog(parent, converted, target_format,
                                  selected_entries, converted_entries, callbacks)
"""

import threading

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QButtonGroup, QRadioButton, QCheckBox,
    QFrame, QScrollArea, QWidget,
)
from PySide6.QtCore import Qt, QThread, Signal

from modules.qt import state as _state_module
from modules.qt.localization import _
from modules.qt.state import get_current_theme
from modules.qt.canvas_overlay_qt import show_canvas_text as _show_canvas_text, hide_canvas_text as _hide_canvas_text
from modules.qt.utils import format_file_size, FocusSlider
from modules.qt.dialogs_qt import MsgDialog
from modules.qt.app_window_qt import AppWindowMixin
from modules.qt.image_ops import convert_image_data, is_animated_entry, _ANIMATABLE_FORMATS
from modules.qt.entries import free_image_memory, page_size
from modules.qt.target_size import (
    ABOVE, KEPT, START_QUALITY,
    convert_page_to_target, page_count, reference_size,
)
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.page_preview import PageQuality
from modules.qt.page_preview_qt import DocumentSetting, preview_document
from modules.qt.page_weight_field_qt import PageWeightField
from modules.qt.undo_redo import entry_key


# ─────────────────────────────────────────────────────────────────────────────
# Helpers style
# ─────────────────────────────────────────────────────────────────────────────

def _btn_style(theme):
    return (
        f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
        f"border: 1px solid #aaaaaa; padding: 4px 12px; }} "
        f"QPushButton:hover {{ background: {theme['separator']}; }} "
        f"QPushButton:disabled {{ color: {theme.get('disabled', '#aaaaaa')}; }}"
    )


def _radio_style(theme):
    """Textes seulement : le rond vient de la feuille de style de l'application
    (toggle_theme_qt.apply_app_theme)."""
    return (f"QRadioButton {{ background: {theme['bg']}; color: {theme['text']}; }} "
            f"QRadioButton:disabled {{ color: {theme['disabled']}; }}")


def _checkbox_style(theme):
    """Couleurs du texte ; la case vient du thème général (apply_app_theme)."""
    return (
        f"QCheckBox {{ background: {theme['bg']}; color: {theme['text']}; }} "
        f"QCheckBox:disabled {{ color: {theme['disabled']}; }}"
    )


def _slider_style(theme):
    return (
        f"QSlider::groove:horizontal {{ background: {theme['toolbar_bg']}; height: 6px; border-radius: 3px; }} "
        f"QSlider::handle:horizontal {{ background: {theme['text']}; width: 14px; height: 14px; "
        f"margin: -4px 0; border-radius: 7px; }} "
        f"QSlider::sub-page:horizontal {{ background: {theme['separator']}; border-radius: 3px; }}"
    )


# ═════════════════════════════════════════════════════════════════════════════
# Dialogue de fin de conversion
# ═════════════════════════════════════════════════════════════════════════════

def _result_and_question(text):
    """(résultat, question) du message de fin : la question en est le dernier
    paragraphe, affiché juste au-dessus des boutons qui y répondent."""
    result, _sep, question = text.rpartition("\n\n")
    return result, question


class _TargetPagesList(QWidget):
    """Poids visé : pages encore au-dessus, puis pages laissées telles quelles,
    chaque cas avec son libellé et le nom de ses pages. pages_by_outcome : noms
    par issue (target_size)."""

    _SECTIONS = (
        (ABOVE, "messages.questions.conversion_complete.target_above"),
        (KEPT,  "messages.questions.conversion_complete.target_kept"),
    )

    def __init__(self, pages_by_outcome, width):
        """width : largeur disponible, en pixels."""
        super().__init__()
        self._width = width
        self._section_labels = []   # (libellé, clé, nombre de pages)
        self._name_labels = []
        self._scrolls = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        for outcome, key in self._SECTIONS:
            names = pages_by_outcome.get(outcome)
            if not names:
                continue
            section_lbl = QLabel()
            section_lbl.setTextFormat(Qt.PlainText)
            section_lbl.setWordWrap(True)
            section_lbl.setAlignment(Qt.AlignCenter)
            layout.addWidget(section_lbl)
            self._section_labels.append((section_lbl, key, len(names)))
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.StyledPanel)
            scroll.setFixedHeight(min(160, 30 + 20 * len(names)))
            content = QWidget()
            content_layout = QVBoxLayout(content)
            content_layout.setContentsMargins(8, 6, 8, 6)
            content_layout.setSpacing(2)
            for name in names:
                # Nom de membre d'archive : texte brut, jamais interprété en HTML
                lbl = QLabel()
                lbl.setTextFormat(Qt.PlainText)
                lbl.setText(f"• {name}")
                lbl.setWordWrap(True)
                lbl.setAlignment(Qt.AlignCenter)
                content_layout.addWidget(lbl)
                self._name_labels.append(lbl)
            content_layout.addStretch()
            scroll.setWidget(content)
            self._scrolls.append(scroll)
            layout.addWidget(scroll)
        # Jamais setVisible(True) ici : sans parent, le widget s'ouvrirait en
        # fenêtre avant d'être posé dans la sienne
        if not self._section_labels:
            self.hide()

    def retranslate(self, theme):
        """Textes, police et couleurs, appelée par la fenêtre."""
        font = _get_current_font(10)
        for lbl, key, count in self._section_labels:
            lbl.setText(_(key, count=count))
            lbl.setFont(font)
            lbl.setStyleSheet(f"color: {theme['text']};")
            # Largeur fixe : sizeHint d'un QLabel à retour à la ligne sous-estime
            # sa hauteur, les dernières lignes seraient coupées
            lbl.setMinimumHeight(lbl.heightForWidth(self._width))
        for lbl in self._name_labels:
            lbl.setFont(font)
            lbl.setStyleSheet(f"color: {theme['text']};")
        for scroll in self._scrolls:
            scroll.setStyleSheet(f"QScrollArea {{ background: {theme['bg']}; }}")
            scroll.widget().setStyleSheet(f"background: {theme['bg']};")


class _NothingConvertedDialog(AppWindowMixin, QDialog):
    """Poids visé : aucune page n'a été recompressée, avec la liste des pages."""

    def __init__(self, parent, pages_by_outcome):
        super().__init__(parent)
        self._setup_window()
        self.set_window_title("messages.questions.conversion_complete.target_nothing_title")
        self.setFixedWidth(620)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 12)
        layout.setSpacing(12)
        self._pages_list = _TargetPagesList(pages_by_outcome, 620 - 40)
        layout.addWidget(self._pages_list)
        self._ok_btn = QPushButton()
        self._ok_btn.setFixedWidth(120)
        self._ok_btn.setDefault(True)
        self._ok_btn.clicked.connect(self.close)
        layout.addWidget(self._ok_btn, alignment=Qt.AlignCenter)

        self._connect_language()
        self._ok_btn.setFocus()

    def _retranslate(self):
        theme = get_current_theme()
        self.setStyleSheet(
            f"QDialog {{ background: {theme['bg']}; color: {theme['text']}; }}"
        )
        self._pages_list.retranslate(theme)
        self._ok_btn.setText(_("buttons.ok"))
        self._ok_btn.setFont(_get_current_font(10))
        self._ok_btn.setStyleSheet(_btn_style(theme))


class _ConversionCompleteDialog(AppWindowMixin, QDialog):
    """
    Affiché après la conversion : 3 boutons (supprimer originaux /
    annuler conversion / garder tout).
    """

    def __init__(self, parent, converted, target_format,
                 selected_entries, converted_entries, on_done, animation_lost=0,
                 target_pages=None):
        super().__init__(parent)
        self._setup_window()
        self.set_window_title("messages.questions.conversion_complete.title")
        self._converted = converted
        self._target_format = target_format
        self._selected_entries = selected_entries
        self._converted_entries = converted_entries
        self._on_done = on_done
        # Originaux animés devenus des images fixes (format cible sans
        # animation) : « Supprimer les originaux » effacerait leur animation
        self._animation_lost = animation_lost

        # Calcul des poids
        self._orig_size  = sum(len(e.get("bytes", b"")) for e in selected_entries)
        self._conv_size  = sum(len(e.get("bytes", b"")) for e in converted_entries)
        self._total_size = self._orig_size + self._conv_size
        self._orig_count  = len(selected_entries)
        self._conv_count  = len(converted_entries)
        self._total_count = self._orig_count + self._conv_count

        self.action = None  # None / "delete_orig" / "delete_conv"

        self.setFixedWidth(620)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 12)
        layout.setSpacing(12)

        # Message
        self._msg_lbl = QLabel()
        self._msg_lbl.setTextFormat(Qt.PlainText)
        self._msg_lbl.setAlignment(Qt.AlignCenter)
        self._msg_lbl.setWordWrap(True)
        layout.addWidget(self._msg_lbl)

        self._warning_lbl = QLabel()
        self._warning_lbl.setTextFormat(Qt.PlainText)
        self._warning_lbl.setAlignment(Qt.AlignCenter)
        self._warning_lbl.setWordWrap(True)
        self._warning_lbl.setVisible(animation_lost > 0)
        layout.addWidget(self._warning_lbl)

        self._pages_list = _TargetPagesList(target_pages or {}, 620 - 40)
        layout.addWidget(self._pages_list)

        # Question en dernier, juste au-dessus des boutons qui y répondent
        self._question_lbl = QLabel()
        self._question_lbl.setTextFormat(Qt.PlainText)
        self._question_lbl.setAlignment(Qt.AlignCenter)
        self._question_lbl.setWordWrap(True)
        layout.addWidget(self._question_lbl)

        # Boutons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self._delete_btn      = QPushButton()
        self._cancel_conv_btn = QPushButton()
        self._keep_btn        = QPushButton()

        self._delete_btn.clicked.connect(self._on_delete)
        self._cancel_conv_btn.clicked.connect(self._on_cancel_conversion)
        self._keep_btn.clicked.connect(self._on_keep)

        btn_row.addWidget(self._delete_btn)
        btn_row.addWidget(self._cancel_conv_btn)
        btn_row.addWidget(self._keep_btn)
        layout.addLayout(btn_row)

        self._connect_language()
        self._delete_btn.setFocus()

    # ── actions ──────────────────────────────────────────────────────────────

    def _on_delete(self):
        self.action = "delete_orig"
        self._fire_done()
        self.close()

    def _on_cancel_conversion(self):
        self.action = "delete_conv"
        self._fire_done()
        self.close()

    def _on_keep(self):
        self.action = None
        self._fire_done()
        self.close()

    def _fire_done(self):
        cb = self._on_done
        self._on_done = None
        if cb is not None:
            cb(self.action)

    def closeEvent(self, event):
        # Croix et Échap sans avoir cliqué un bouton : tout garder. Sans
        # réponse, la conversion ne se terminerait jamais (end_operation dans
        # _after_complete) et le document resterait verrouillé.
        self._fire_done()
        super().closeEvent(event)

    # ── retranslate / restyle ─────────────────────────────────────────────────

    def _retranslate(self):
        theme = get_current_theme()
        self.setStyleSheet(
            f"QDialog {{ background: {theme['bg']}; color: {theme['text']}; }}"
        )
        font = _get_current_font(10)
        style = _btn_style(theme)

        result, question = _result_and_question(
            _("messages.questions.conversion_complete.message",
              count=self._converted, format=self._target_format)
        )
        self._msg_lbl.setText(result)
        self._msg_lbl.setFont(font)
        self._question_lbl.setText(question)
        self._question_lbl.setFont(font)

        if self._animation_lost:
            # Avertissement non bloquant : couleur du texte, gras italique
            self._warning_lbl.setText(
                _("messages.questions.conversion_complete.animation_lost",
                  count=self._animation_lost))
            warning_font = _get_current_font(10, bold=True)
            warning_font.setItalic(True)
            self._warning_lbl.setFont(warning_font)
            self._warning_lbl.setStyleSheet(f"color: {theme['text']};")
            # Largeur fixe : sizeHint d'un QLabel à retour à la ligne sous-estime
            # sa hauteur, les dernières lignes seraient coupées
            self._warning_lbl.setMinimumHeight(self._warning_lbl.heightForWidth(620 - 40))

        self._pages_list.retranslate(theme)

        self._delete_btn.setText(
            _("messages.questions.conversion_complete.delete_originals",
              count=self._orig_count, size=format_file_size(self._orig_size))
        )
        self._delete_btn.setFont(font)
        self._delete_btn.setStyleSheet(style)

        self._cancel_conv_btn.setText(
            _("messages.questions.conversion_complete.cancel_conversion",
              count=self._conv_count, size=format_file_size(self._conv_size))
        )
        self._cancel_conv_btn.setFont(font)
        self._cancel_conv_btn.setStyleSheet(style)

        self._keep_btn.setText(
            _("messages.questions.conversion_complete.keep_all",
              count=self._total_count, size=format_file_size(self._total_size))
        )
        self._keep_btn.setFont(font)
        self._keep_btn.setStyleSheet(style)


def _originals_with_their_conversion(sources, converted_entries, images_data):
    """Originaux dont la page convertie est encore dans le document.
    sources et converted_entries vont par paires, dans le même ordre (le worker
    ajoute l'original puis émet sa page convertie). Un original dont la page
    convertie a disparu n'existe plus sous aucune autre forme : le supprimer le
    perdrait."""
    present = {id(e) for e in images_data}
    return [src for src, conv in zip(sources, converted_entries) if id(conv) in present]


def show_conversion_complete_dialog(parent, converted, target_format,
                                    selected_entries, converted_entries, callbacks,
                                    on_done=None, animation_lost=0, target_pages=None):
    """Affiche le dialogue de fin de conversion avec option de supprimer les originaux.
    animation_lost : nombre d'originaux animés devenus des images fixes,
    signalé avant la question. target_pages : noms des pages par issue quand un
    poids était visé (_TargetPagesList)."""
    state = callbacks.get('state') or _state_module.state

    def _handle_action(action):
        if action == "delete_orig":
            from modules.qt.comic_info import transfer_page_attrs
            originals = _originals_with_their_conversion(
                selected_entries, converted_entries, state.images_data)
            conversion_of = {id(s): c for s, c in zip(selected_entries, converted_entries)}
            for original in originals:
                transfer_page_attrs(state, original, conversion_of[id(original)])
            orig_ids = {id(e) for e in originals}
            state.images_data[:] = [e for e in state.images_data if id(e) not in orig_ids]
            state.selected_indices.clear()
        elif action == "delete_conv":
            conv_ids = {id(e) for e in converted_entries}
            state.images_data[:] = [e for e in state.images_data if id(e) not in conv_ids]

        if on_done:
            on_done(action)

    dialog = _ConversionCompleteDialog(
        parent, converted, target_format, selected_entries, converted_entries, _handle_action,
        animation_lost=animation_lost, target_pages=target_pages,
    )
    dialog.show_nonmodal()


# ═════════════════════════════════════════════════════════════════════════════
# Dialogue de qualité (JPEG / WEBP)
# ═════════════════════════════════════════════════════════════════════════════

def _show_files_info(label, entries, state):
    """Nombre d'images et poids total, ligne commune aux fenêtres de format et de qualité."""
    nb   = len(entries)
    size = sum(len(e.get("bytes", b"")) for e in entries)
    word = _("dialogs.convert.word_image") if nb == 1 else _("dialogs.convert.word_images")
    note_color = "#666666" if not state.dark_mode else "#999999"
    label.setText(f"{nb} {word} · {format_file_size(size)}")
    label.setFont(_get_current_font(10))
    label.setStyleSheet(f"color: {note_color};")


def _pages_in_document(page_keys, images_data):
    """Pages de la sélection d'origine encore dans le document, dans son ordre
    actuel : une page supprimée ou déplacée vers l'autre panneau en sort, une
    page rétablie par Annuler (nouvel objet, même jeton d'historique) y revient."""
    keys = set(page_keys)
    return [e for e in images_data if entry_key(e) in keys]


def _follow_pages(dialog, state):
    """Fenêtre non modale : les pages peuvent changer tant qu'elle est ouverte."""
    listener = dialog._refresh_from_pages
    state.add_document_listener(listener)
    dialog.finished.connect(lambda *_args: state.remove_document_listener(listener))
    dialog.destroyed.connect(lambda *_args: state.remove_document_listener(listener))


class _QualityDialog(AppWindowMixin, QDialog):
    """Fenêtre de choix de la compression pour JPEG, WEBP et AVIF : une qualité,
    la même pour toutes les pages, ou un poids visé par page simple."""

    PRESETS = [95, 85, 75, 60]

    def __init__(self, parent, target_format, selected_entries, callbacks, page_keys=None):
        """page_keys : pages à suivre, quand la sélection d'origine compte plus
        de pages que selected_entries (une page supprimée peut encore revenir)."""
        super().__init__(parent)
        self._setup_window()
        self.set_window_title("dialogs.convert.quality_window_title")
        self._target_format    = target_format
        self._selected_entries = selected_entries
        self._callbacks        = callbacks
        self._state            = callbacks.get('state') or _state_module.state
        self._page_keys        = (page_keys if page_keys is not None
                                  else [entry_key(e) for e in selected_entries])

        self._quality_value = 95    # valeur courante
        self._use_custom    = False

        self.setFixedWidth(620)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 10, 20, 10)
        layout.setSpacing(6)

        # Titre
        self._title_lbl = QLabel()
        self._title_lbl.setTextFormat(Qt.PlainText)
        self._title_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._title_lbl)

        # Info fichiers (nombre + poids)
        self._files_info_lbl = QLabel()
        self._files_info_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._files_info_lbl)

        layout.addSpacing(4)

        # Les deux façons de choisir, dans leur propre groupe : les qualités
        # prédéfinies forment un autre groupe exclusif
        self._mode_group = QButtonGroup(self)
        self._quality_radio = QRadioButton()
        self._quality_radio.setChecked(True)
        self._target_radio = QRadioButton()
        self._mode_group.addButton(self._quality_radio)
        self._mode_group.addButton(self._target_radio)
        layout.addWidget(self._quality_radio)

        # Radios presets — centrés
        from PySide6.QtWidgets import QWidget as _QWidget
        radios_widget = _QWidget()
        radios_layout = QVBoxLayout(radios_widget)
        radios_layout.setContentsMargins(0, 0, 0, 0)
        radios_layout.setSpacing(4)

        self._btn_group = QButtonGroup(self)
        self._radios    = []
        preset_labels   = [
            "dialogs.convert.quality_maximum",
            "dialogs.convert.quality_high",
            "dialogs.convert.quality_medium",
            "dialogs.convert.quality_low",
        ]
        for i, (key, val) in enumerate(zip(preset_labels, self.PRESETS)):
            rb = QRadioButton()
            rb.setChecked(i == 0)
            rb._quality_val = val
            rb._key         = key
            self._btn_group.addButton(rb, i)
            self._radios.append(rb)
            radios_layout.addWidget(rb)
            rb.toggled.connect(self._on_preset_toggled)

        layout.addWidget(radios_widget, alignment=Qt.AlignHCenter)

        layout.addSpacing(4)

        # Label slider
        self._slider_lbl = QLabel()
        self._slider_lbl.setTextFormat(Qt.PlainText)
        self._slider_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._slider_lbl)

        # Slider
        self._slider = FocusSlider(Qt.Horizontal)
        self._slider.setRange(1, 100)
        self._slider.setValue(95)
        self._slider.setFixedWidth(400)
        layout.addWidget(self._slider, alignment=Qt.AlignCenter)
        self._slider.valueChanged.connect(self._on_slider_changed)

        # Note qualité
        self._note_lbl = QLabel()
        self._note_lbl.setAlignment(Qt.AlignCenter)
        self._note_lbl.setWordWrap(True)
        layout.addWidget(self._note_lbl)

        # WebP sans perte : image identique pixel pour pixel, un autre mode
        # d'encodage que la qualité 100 (qui perd encore). Seul format
        # proposé à la conversion qui ait le choix : PNG, TIFF, BMP et GIF
        # sont toujours sans perte, JPEG et AVIF ne savent pas l'être.
        self._lossless_cb = None
        if target_format == "WEBP":
            self._lossless_cb = QCheckBox()
            self._lossless_cb.toggled.connect(self._update_enabled)
            layout.addWidget(self._lossless_cb, alignment=Qt.AlignCenter)

        layout.addSpacing(8)

        # Poids visé par page simple
        target_row = QHBoxLayout()
        target_row.addWidget(self._target_radio)
        self._target_field = PageWeightField()
        target_row.addWidget(self._target_field)
        target_row.addStretch()
        layout.addLayout(target_row)

        self._target_note_lbl = QLabel()
        self._target_note_lbl.setTextFormat(Qt.PlainText)
        self._target_note_lbl.setAlignment(Qt.AlignCenter)
        self._target_note_lbl.setWordWrap(True)
        layout.addWidget(self._target_note_lbl)

        self._quality_radio.toggled.connect(self._update_enabled)

        layout.addStretch()

        # Boutons
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._preview_btn = QPushButton()
        self._preview_btn.setAutoDefault(False)
        self._preview_btn.clicked.connect(self._on_preview)
        self._preview_btn.setMinimumWidth(120)
        btn_row.addWidget(self._preview_btn)
        self._convert_btn = QPushButton()
        self._convert_btn.setFixedWidth(120)
        self._convert_btn.setDefault(True)
        self._convert_btn.clicked.connect(self._on_convert)
        btn_row.addWidget(self._convert_btn)
        self._cancel_btn = QPushButton()
        self._cancel_btn.setFixedWidth(120)
        self._cancel_btn.clicked.connect(self.close)
        btn_row.addWidget(self._cancel_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self._connect_language()
        self._update_enabled()
        self._convert_btn.setFocus()
        _follow_pages(self, self._state)

    def _refresh_from_pages(self):
        """Une page a changé : nombre d'images et poids suivent ; sans aucune
        page, rien à convertir."""
        self._selected_entries = _pages_in_document(self._page_keys, self._state.images_data)
        self._convert_btn.setEnabled(bool(self._selected_entries))
        self._preview_btn.setEnabled(bool(self._selected_entries))
        _show_files_info(self._files_info_lbl, self._selected_entries, self._state)

    # ── slots ─────────────────────────────────────────────────────────────────

    def _on_preset_toggled(self, checked):
        if not checked:
            return
        for rb in self._radios:
            if rb.isChecked():
                self._quality_value = rb._quality_val
                self._use_custom    = False
                # Déplace le slider sans déclencher _on_slider_changed en boucle
                self._slider.blockSignals(True)
                self._slider.setValue(rb._quality_val)
                self._slider.blockSignals(False)
                self._slider_lbl.setText(
                    _("dialogs.convert.quality_custom", value=rb._quality_val)
                )
                break

    def _on_slider_changed(self, val):
        self._slider_lbl.setText(_("dialogs.convert.quality_custom", value=val))
        if val in self.PRESETS:
            idx = self.PRESETS.index(val)
            self._radios[idx].blockSignals(True)
            self._radios[idx].setChecked(True)
            self._radios[idx].blockSignals(False)
            self._quality_value = val
            self._use_custom    = False
        else:
            # Désélectionne tous les presets
            for rb in self._radios:
                rb.blockSignals(True)
                rb.setChecked(False)
                rb.blockSignals(False)
            self._btn_group.setExclusive(False)
            for rb in self._radios:
                rb.setChecked(False)
            self._btn_group.setExclusive(True)
            self._quality_value = val
            self._use_custom    = True

    def _update_enabled(self, *_args):
        """Seuls les réglages du choix en cours sont actifs ; en WebP sans
        perte, la qualité ne s'applique plus."""
        by_quality = self._quality_radio.isChecked()
        lossless = self._lossless_chosen()
        quality_on = by_quality and not lossless
        for rb in self._radios:
            rb.setEnabled(quality_on)
        self._slider.setEnabled(quality_on)
        self._slider_lbl.setEnabled(quality_on)
        if self._lossless_cb is not None:
            self._lossless_cb.setEnabled(by_quality)
        self._target_field.setEnabled(not by_quality)
        self._retranslate()

    def _on_preview(self, _checked=False):
        """Pages de la commande, avant et après, au réglage choisi."""
        setting = DocumentSetting(
            PageQuality(self._quality_value, self._lossless_chosen()), self._target_format,
            self._target_field, self._quality_radio.isChecked())
        preview_document(
            self, setting, self._use_preview_setting, self._state, self._target_format,
            lambda: _pages_in_document(self._page_keys, self._state.images_data),
            _document_reference_size)

    def _use_preview_setting(self, setting):
        """Réglage choisi dans l'aperçu : repris ici, avec son mode.
        L'autre réglage garde sa valeur."""
        chosen = setting.value()
        if not isinstance(chosen, PageQuality):
            self._target_field.copy_from(setting.weight)
            self._target_radio.setChecked(True)
            return
        self._slider.setValue(chosen.quality)
        if self._lossless_cb is not None:
            self._lossless_cb.setChecked(chosen.lossless)
        self._quality_radio.setChecked(True)

    def _lossless_chosen(self):
        return self._lossless_cb is not None and self._lossless_cb.isChecked()

    def _chosen_target(self):
        """Poids visé par page simple, en octets ; None si la qualité est choisie."""
        if self._quality_radio.isChecked():
            return None
        return self._target_field.weight()

    def _on_convert(self):
        self._refresh_from_pages()
        pages = self._selected_entries
        if not pages:
            return
        quality = self._quality_value
        lossless = self._lossless_chosen()
        target_bytes = self._chosen_target()
        self.close()
        self._callbacks['perform_conversion'](self._target_format, quality, pages, lossless,
                                              target_bytes)

    # ── retranslate / restyle ─────────────────────────────────────────────────

    def _retranslate(self):
        theme    = get_current_theme()
        state    = self._callbacks.get('state') or _state_module.state
        font_lrg = _get_current_font(14, bold=True)
        font     = _get_current_font(10)
        font_sm  = _get_current_font(9)
        note_color = "#666666" if not state.dark_mode else "#999999"

        self.setStyleSheet(
            f"QDialog {{ background: {theme['bg']}; color: {theme['text']}; }}"
        )
        self._title_lbl.setText(_("dialogs.convert.quality_label"))
        self._title_lbl.setFont(font_lrg)

        _show_files_info(self._files_info_lbl, self._selected_entries, state)

        disabled_color = theme.get("disabled", "#aaaaaa")
        for rb in self._radios:
            rb.setText(_(rb._key))
            rb.setFont(font)
            rb.setStyleSheet(_radio_style(theme))

        self._slider_lbl.setText(
            _("dialogs.convert.quality_custom", value=self._slider.value())
        )
        self._slider_lbl.setFont(font)
        self._slider_lbl.setStyleSheet(
            "" if self._slider_lbl.isEnabled() else f"color: {disabled_color};")
        self._slider.setStyleSheet(_slider_style(theme))

        self._note_lbl.setText(_("dialogs.convert.quality_note"))
        self._note_lbl.setFont(font_sm)
        self._note_lbl.setStyleSheet(f"color: {note_color};")

        if self._lossless_cb is not None:
            self._lossless_cb.setText(_("dialogs.convert.lossless"))
            self._lossless_cb.setFont(font)
            self._lossless_cb.setStyleSheet(_checkbox_style(theme))

        for rb, key in ((self._quality_radio, "dialogs.convert.mode_quality"),
                        (self._target_radio, "dialogs.convert.mode_target_size")):
            rb.setText(_(key))
            rb.setFont(_get_current_font(10, bold=True))
            rb.setStyleSheet(_radio_style(theme))
        self._target_field.retranslate(theme)
        self._target_note_lbl.setText(_("dialogs.convert.target_size_note"))
        self._target_note_lbl.setFont(font_sm)
        self._target_note_lbl.setStyleSheet(f"color: {note_color};")
        # Largeur fixe : sizeHint d'un QLabel à retour à la ligne sous-estime
        # sa hauteur, les dernières lignes seraient coupées
        self._target_note_lbl.setMinimumHeight(self._target_note_lbl.heightForWidth(620 - 40))

        style = _btn_style(theme)
        self._preview_btn.setText(_("dialogs.page_preview.open_button"))
        self._preview_btn.setFont(font)
        self._preview_btn.setStyleSheet(
            style + f" QPushButton:disabled {{ color: {disabled_color}; }}")
        self._convert_btn.setText(_("buttons.convert_button"))
        self._convert_btn.setFont(font)
        self._convert_btn.setStyleSheet(style)

        self._cancel_btn.setText(_("buttons.cancel"))
        self._cancel_btn.setFont(font)
        self._cancel_btn.setStyleSheet(style)


def show_quality_dialog(parent, target_format, selected_entries, callbacks, page_keys=None):
    """Affiche la fenêtre de choix de qualité pour JPEG et WEBP, puis lance la conversion."""
    _QualityDialog(parent, target_format, selected_entries, callbacks,
                   page_keys).show_nonmodal()


# ═════════════════════════════════════════════════════════════════════════════
# Dialogue de sélection de format
# ═════════════════════════════════════════════════════════════════════════════

class _ConvertFormatDialog(AppWindowMixin, QDialog):
    """Fenêtre de choix du format cible pour la conversion d'images."""

    _FORMATS = [
        ("dialogs.convert.format_png",          "PNG"),
        ("dialogs.convert.format_jpg",          "JPEG"),
        ("dialogs.convert.format_webp",         "WEBP"),
        ("dialogs.convert.format_avif",         "AVIF"),
        ("dialogs.convert.format_bmp",          "BMP"),
        ("dialogs.convert.format_tiff",         "TIFF"),
        ("dialogs.convert.format_gif_static",   "GIF_STATIC"),
        ("dialogs.convert.format_gif_animated", "GIF_ANIMATED"),
    ]

    def __init__(self, parent, selected_entries, callbacks):
        super().__init__(parent)
        self._setup_window()
        self.set_window_title("dialogs.convert.window_title")
        self._selected_entries = selected_entries
        self._callbacks        = callbacks
        self._state            = callbacks.get('state') or _state_module.state
        self._page_keys        = [entry_key(e) for e in selected_entries]
        self._chosen_format    = "PNG"

        self.setFixedSize(620, 335)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 10, 20, 10)
        layout.setSpacing(6)

        # Titre
        self._title_lbl = QLabel()
        self._title_lbl.setTextFormat(Qt.PlainText)
        self._title_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._title_lbl)

        # Info fichiers (nombre + poids)
        self._files_info_lbl = QLabel()
        self._files_info_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._files_info_lbl)

        # Info
        self._info_lbl = QLabel()
        self._info_lbl.setWordWrap(True)
        self._info_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._info_lbl)

        layout.addSpacing(4)

        # Radios formats — centrés dans un widget dédié
        from PySide6.QtWidgets import QWidget as _QWidget
        radios_widget  = _QWidget()
        radios_layout  = QVBoxLayout(radios_widget)
        radios_layout.setContentsMargins(0, 0, 0, 0)
        radios_layout.setSpacing(4)

        self._btn_group = QButtonGroup(self)
        self._radios    = []
        single_sel = (len(selected_entries) == 1)
        for i, (key, val) in enumerate(self._FORMATS):
            rb = QRadioButton()
            rb.setChecked(i == 0)
            rb._format_val = val
            rb._key        = key
            # GIF animé inactif si une seule image sélectionnée
            if val == "GIF_ANIMATED" and single_sel:
                rb.setEnabled(False)
            self._btn_group.addButton(rb, i)
            self._radios.append(rb)
            radios_layout.addWidget(rb)

        layout.addWidget(radios_widget, alignment=Qt.AlignHCenter)
        layout.addStretch()

        # Boutons
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._convert_btn = QPushButton()
        self._convert_btn.setFixedWidth(120)
        self._convert_btn.setDefault(True)
        self._convert_btn.clicked.connect(self._on_convert)
        btn_row.addWidget(self._convert_btn)
        self._cancel_btn = QPushButton()
        self._cancel_btn.setFixedWidth(120)
        self._cancel_btn.clicked.connect(self.close)
        btn_row.addWidget(self._cancel_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self._connect_language()
        self._convert_btn.setFocus()
        _follow_pages(self, self._state)

    def _refresh_from_pages(self):
        """Une page a changé : titre, nombre d'images et poids suivent. Sans
        aucune page, rien à convertir ; une seule, plus de GIF animé possible."""
        pages = _pages_in_document(self._page_keys, self._state.images_data)
        self._selected_entries = pages
        self._convert_btn.setEnabled(bool(pages))
        for rb in self._radios:
            if rb._format_val == "GIF_ANIMATED":
                rb.setEnabled(len(pages) > 1)
                if rb.isChecked() and not rb.isEnabled():
                    self._radios[0].setChecked(True)
        self._retranslate()

    # ── slot ──────────────────────────────────────────────────────────────────

    def _on_convert(self):
        self._refresh_from_pages()
        pages = self._selected_entries
        if not pages:
            return
        for rb in self._radios:
            if rb.isChecked():
                self._chosen_format = rb._format_val
                break
        target_format = self._chosen_format
        self.close()

        if target_format in ("JPEG", "WEBP", "AVIF"):
            show_quality_dialog(self.parent(), target_format, pages, self._callbacks,
                                page_keys=self._page_keys)
        elif target_format == "GIF_ANIMATED":
            self._callbacks['show_animated_gif_dialog'](pages)
        else:
            # PNG, BMP, TIFF, GIF_STATIC : conversion directe
            fmt = "GIF" if target_format == "GIF_STATIC" else target_format
            self._callbacks['perform_conversion'](fmt, 95, pages)

    # ── retranslate / restyle ─────────────────────────────────────────────────

    def _retranslate(self):
        theme    = get_current_theme()
        font_lrg = _get_current_font(14, bold=True)
        font     = _get_current_font(11)
        font_sm  = _get_current_font(9)

        self.setStyleSheet(
            f"QDialog {{ background: {theme['bg']}; color: {theme['text']}; }}"
        )
        nb_files  = len(self._selected_entries)
        file_word = (
            _("dialogs.convert.word_image")
            if nb_files == 1
            else _("dialogs.convert.word_images")
        )
        self._title_lbl.setText(
            _("dialogs.convert.title", count=nb_files, word=file_word)
        )
        self._title_lbl.setFont(font_lrg)

        state = self._callbacks.get('state') or _state_module.state
        _show_files_info(self._files_info_lbl, self._selected_entries, state)

        self._info_lbl.setText(_("dialogs.convert.info"))
        self._info_lbl.setFont(font_sm)

        for rb in self._radios:
            rb.setText(_(rb._key))
            rb.setFont(font)
            rb.setStyleSheet(_radio_style(theme))

        style = _btn_style(theme)
        self._convert_btn.setText(_("buttons.convert_button"))
        self._convert_btn.setFont(font)
        self._convert_btn.setStyleSheet(style)

        self._cancel_btn.setText(_("buttons.cancel"))
        self._cancel_btn.setFont(font)
        self._cancel_btn.setStyleSheet(style)


def convert_selected_images(parent, callbacks):
    """Ouvre la fenêtre de sélection de format puis lance la conversion."""
    state = callbacks.get('state') or _state_module.state

    if not state.selected_indices:
        dlg = MsgDialog(
            parent,
            "messages.warnings.no_selection_convert.title",
            "messages.warnings.no_selection_convert.message",
        )
        dlg.show_nonmodal()
        return

    selected_entries = [
        state.images_data[idx]
        for idx in sorted(state.selected_indices)
        if idx < len(state.images_data) and state.images_data[idx]["is_image"]
    ]
    if not selected_entries:
        dlg = MsgDialog(
            parent,
            "messages.warnings.invalid_selection_convert.title",
            "messages.warnings.invalid_selection_convert.message",
        )
        dlg.show_nonmodal()
        return

    _ConvertFormatDialog(parent, selected_entries, callbacks).show_nonmodal()


# ─────────────────────────────────────────────────────────────────────────────
# Worker thread de conversion
# ─────────────────────────────────────────────────────────────────────────────

def conversion_failure_text(f, target_format):
    """Pourquoi une page n'a pas pu être convertie (langue courante). f : dict
    d'échec de convert_image_data."""
    kind = f["kind"]
    if kind == "too_large":
        return _("messages.errors.conversion_failed.too_large",
                 name=f["name"], width=f["width"], height=f["height"],
                 format=target_format, max=f["max"])
    if kind == "unreadable":
        return _("messages.errors.conversion_failed.unreadable", name=f["name"])
    if kind == "out_of_memory":
        return _("messages.errors.conversion_failed.out_of_memory",
                 name=f["name"], width=f["width"], height=f["height"])
    return _("messages.errors.conversion_failed.unexpected",
             name=f["name"], error=f["error"])


def _conversion_failures_message(failures, target_format):
    """Message (langue courante) expliquant, page par page, pourquoi la
    conversion a échoué (failures : dicts d'échec de convert_image_data)."""
    lines = [conversion_failure_text(f, target_format) for f in failures[:20]]
    return _("messages.errors.conversion_failed.message", count=len(failures),
             format=target_format, details="\n\n".join(lines))


def _page_size(entry):
    """(largeur, hauteur) d'une page, None si elles sont illisibles (sa
    conversion échouera, avec sa cause)."""
    try:
        return tuple(page_size(entry["bytes"]))
    except Exception:
        return None


def _document_reference_size(images_data):
    """(largeur, hauteur) d'une page simple, d'après toutes les pages du document et non la
    sélection : une double page sélectionnée seule viserait sinon le poids d'une
    page simple. Page normale trouvée par la détection du redimensionnement."""
    from modules.qt.resize_dialog_qt import cluster_and_find_reference
    sizes = []
    for entry in images_data:
        if not entry.get("is_image") or not entry.get("bytes"):
            continue
        try:
            sizes.append(tuple(page_size(entry["bytes"])))
        except Exception:
            pass  # repli : page aux dimensions illisibles, ignorée pour la référence
    return reference_size(sizes, cluster_and_find_reference)


class _ConversionWorker(QThread):
    progress    = Signal(int)          # percent
    entry_ready = Signal(object, object)  # (original, page convertie à insérer côté thread UI)
    finished    = Signal(list, int)    # (converted_entries, converted_count)
    cancelled   = Signal()

    def __init__(self, target_format, quality, selected_entries, lossless=False,
                 target_bytes=None, ref_size=None):
        """target_bytes : poids visé par page simple, à la place de `quality`
        et `lossless`. ref_size : (largeur, hauteur) d'une page simple."""
        super().__init__()
        self._target_format    = target_format
        self._quality          = quality
        self._lossless         = lossless
        self._target_bytes     = target_bytes
        self._ref_size         = ref_size
        # Noms des pages par issue (target_size), lus par perform_conversion
        self.target_pages      = {}
        self._selected_entries = selected_entries
        self._cancelled        = threading.Event()
        # Originaux réellement convertis (seuls supprimables par « Supprimer
        # les originaux ») et échecs des autres (dicts de convert_image_data),
        # lus par perform_conversion.
        self.converted_sources = []
        self.failures          = []

    def run(self):
        # Erreur imprévue (aucune page n'est protégée individuellement) :
        # `cancelled` est émis — pages déjà insérées retirées, opération
        # terminée (perform_conversion.on_cancelled) —, sinon le document
        # resterait impossible à modifier ou à enregistrer. Relancée pour le
        # journal des erreurs.
        try:
            self._run()
        except Exception:
            self.cancelled.emit()
            raise

    def _run(self):
        # Ne touche JAMAIS à state.images_data : l'insertion se fait dans le
        # thread UI (perform_conversion.on_entry_ready), seul à savoir si la
        # conversion a été annulée entre-temps. Insérée ici, une page convertie
        # juste après le clic sur Annuler survivrait au nettoyage de _cancel(),
        # et la liste serait modifiée pendant que l'UI la parcourt.
        converted         = 0
        converted_entries = []
        total             = len(self._selected_entries)
        # Les pages d'une BD se ressemblent : la qualité trouvée pour l'une est
        # le meilleur départ pour la suivante (moins d'essais)
        start_quality     = START_QUALITY

        for i, entry in enumerate(self._selected_entries):
            if self._cancelled.is_set():
                self.cancelled.emit()
                return
            if self._target_bytes is None:
                new_entry, failure = convert_image_data(entry, self._target_format, self._quality,
                                                        lossless=self._lossless)
            else:
                new_entry, failure, outcome, start_quality = convert_page_to_target(
                    entry, self._target_format,
                    self._target_bytes * page_count(_page_size(entry), self._ref_size),
                    start_quality, self._cancelled.is_set)
                if outcome is not None:
                    self.target_pages.setdefault(outcome, []).append(
                        (new_entry or entry)["orig_name"])
            if new_entry:
                from modules.qt.mosaic_canvas import build_qimage_for_entry
                build_qimage_for_entry(new_entry)
                free_image_memory(new_entry)
                self.converted_sources.append(entry)
                self.entry_ready.emit(entry, new_entry)
                converted_entries.append(new_entry)
                converted += 1
            elif failure:
                self.failures.append(failure)
            self.progress.emit(int((i + 1) / total * 100))

        self.finished.emit(converted_entries, converted)


# ─────────────────────────────────────────────────────────────────────────────
# Logique de conversion
# ─────────────────────────────────────────────────────────────────────────────

def perform_conversion(parent, target_format, quality, selected_entries, callbacks,
                       lossless=False, target_bytes=None):
    """Lance la conversion PIL dans un thread et affiche la barre de progression.
    lossless : WebP sans perte (case de la fenêtre de qualité).
    target_bytes : poids visé par page simple, à la place de `quality`."""
    from modules.qt.web_import_qt import _show_cancel_item
    state = callbacks.get('state') or _state_module.state
    # Lancée depuis la fenêtre de qualité (non modale) : une autre opération a
    # pu démarrer depuis son ouverture, et modifierait les mêmes pages.
    if state.operation_running():
        return
    callbacks['save_state']()

    canvas           = parent._canvas
    item_holder      = [None]
    cancel_holder    = [None]
    worker_ref       = [None]
    inserted_entries = []   # entrées converties déjà insérées dans state.images_data
    doc_generation   = state.doc_generation
    awaiting_choice  = [False]   # question « Supprimer les originaux ? » affichée

    def _insert_position(source):
        """Juste après son original : supprimer les originaux laisse ainsi chaque
        page à sa place, même quand la sélection n'est pas contiguë. Pages
        retrouvées par identité dans leur position actuelle, jamais par index :
        la mosaïque peut changer pendant la conversion. À défaut (original
        supprimé entre-temps), après la dernière page convertie déjà insérée,
        sinon en fin de mosaïque."""
        for ref in (source, inserted_entries[-1] if inserted_entries else None):
            if ref is None:
                continue
            pos = next((i for i, e in enumerate(state.images_data) if e is ref), None)
            if pos is not None:
                return pos + 1
        return len(state.images_data)

    def _show(pct):
        if worker_ref[0] is None:
            return
        _show_canvas_text(canvas, _("labels.converting", percent=pct), item_holder)
        _show_cancel_item(canvas, f"[ {_('buttons.cancel')} ]", cancel_holder, _cancel,
                          anchor_lbl=item_holder[0])

    def _hide():
        _hide_canvas_text(canvas, item_holder)
        _hide_canvas_text(canvas, cancel_holder)

    def _cancel():
        w = worker_ref[0]
        if w is None:
            return
        w._cancelled.set()
        worker_ref[0] = None
        _hide()
        # Retire TOUTES les entrées déjà insérées par le worker
        inserted_ids = {id(e) for e in inserted_entries}
        state.images_data[:] = [e for e in state.images_data if id(e) not in inserted_ids]
        inserted_entries.clear()
        from modules.qt.comic_info import sync_pages_in_xml_data
        sync_pages_in_xml_data(state)
        callbacks['render_mosaic']()
        callbacks['update_button_text']()

    def on_progress(pct):
        _show(pct)

    def on_entry_ready(source, new_entry):
        # Annulée (le nettoyage de _cancel() est déjà fait) ou document fermé/
        # remplacé entre-temps : cette page convertie ne doit apparaître nulle part.
        if worker_ref[0] is not worker or state.doc_generation != doc_generation:
            return
        state.images_data.insert(_insert_position(source), new_entry)
        inserted_entries.append(new_entry)

    def on_finished(converted_entries_signal, converted):
        if worker_ref[0] is not worker:
            # Annulée pendant la dernière page : finished est émis au lieu de
            # cancelled, mais _cancel() a déjà tout nettoyé.
            return
        worker_ref[0] = None
        _hide()
        if state.doc_generation != doc_generation:
            return
        # Poids visé : toutes les pages ont pu être laissées telles quelles
        if converted or worker.failures:
            state.modified = True

        # Pages non converties (dimensions au-delà de ce que le format accepte,
        # image illisible, mémoire insuffisante...) : la cause est expliquée
        # page par page, et ces pages ne sont jamais proposées à la suppression
        # ci-dessous.
        if worker.failures:
            from modules.qt.dialogs_qt import ErrorDialog
            ErrorDialog(
                parent,
                "messages.errors.conversion_failed.title",
                lambda f=list(worker.failures), fmt=target_format:
                    _conversion_failures_message(f, fmt),
            ).show_nonmodal()

        if converted == 0:
            if worker.target_pages:
                _NothingConvertedDialog(parent, dict(worker.target_pages)).show_nonmodal()
            callbacks['render_mosaic']()
            callbacks['update_button_text']()
            callbacks['save_state']()
            return

        # La conversion reste une opération en cours jusqu'à la réponse : sans
        # état « après » avant elle, un Annuler pendant la question déferait
        # aussi l'action précédente, que le save_state de la réponse rendrait
        # ensuite impossible à refaire (branche Refaire coupée).
        awaiting_choice[0] = True
        try:
            _ask_after_conversion(converted)
        except Exception:
            # Question jamais affichée : _cleanup (slot suivant de finished)
            # termine alors l'opération, qui sinon ne le serait jamais
            awaiting_choice[0] = False
            raise

    def _ask_after_conversion(converted):
        # Dialogue de choix (supprimer originaux / annuler / garder tout)
        def _after_complete(action):
            if state.doc_generation != doc_generation:
                # Document fermé pendant la question (qui est fermée avec lui) :
                # rien à toucher dans le panneau, qui contient un autre document
                # (la fermeture a vidé ses opérations en cours).
                return
            # finally : une exception ici ne laisse jamais le document
            # verrouillé (opération jamais terminée)
            try:
                if action in ("delete_orig", None):
                    callbacks['render_mosaic']()
                from modules.qt.comic_info import sync_pages_in_xml_data
                sync_pages_in_xml_data(state)
                callbacks['save_state']()
            finally:
                state.end_operation(worker)
                callbacks['update_button_text']()

        # Originaux animés convertis dans un format sans animation (JPEG,
        # BMP, TIFF, GIF fixe) : seule leur première image a été gardée
        animation_lost = 0
        if target_format not in _ANIMATABLE_FORMATS:
            animation_lost = sum(1 for e in worker.converted_sources if is_animated_entry(e))

        show_conversion_complete_dialog(
            parent, converted, target_format, list(worker.converted_sources), inserted_entries,
            {"state": callbacks.get('state')},
            on_done=_after_complete,
            animation_lost=animation_lost,
            target_pages=dict(worker.target_pages),
        )

    def on_cancelled():
        # Clic sur Annuler : le nettoyage est déjà fait dans _cancel (appelé
        # depuis le thread UI). Erreur imprévue du worker (worker encore le
        # courant) : même nettoyage, pages déjà insérées retirées.
        if worker_ref[0] is worker:
            _cancel()

    def _cancel_on_close():
        # Fermeture du fichier : arrêter le worker et masquer le texte rouge
        # suffit. Retirer les pages converties, resynchroniser le XML et
        # redessiner (_cancel) serait inutile sur un document qui est vidé
        # juste après ; les pages encore en route sont ignorées par
        # on_entry_ready (worker_ref[0] n'est plus ce worker).
        w = worker_ref[0]
        if w is None:
            return
        w._cancelled.set()
        worker_ref[0] = None
        _hide()

    from modules.qt.utils import (dispose_qthread, register_cancel_on_close,
                                  unregister_cancel_on_close)

    def _cleanup():
        unregister_cancel_on_close(canvas, _cancel_on_close)
        # Question de fin en attente : l'opération se termine à sa réponse
        # (_after_complete), pas à la fin du worker.
        if not awaiting_choice[0]:
            state.end_operation(worker)
        callbacks['update_button_text']()
        dispose_qthread(worker)

    ref_size = None if target_bytes is None else _document_reference_size(state.images_data)
    worker = _ConversionWorker(target_format, quality, selected_entries, lossless,
                               target_bytes, ref_size)
    worker_ref[0] = worker
    register_cancel_on_close(canvas, _cancel_on_close)
    # Annuler/Refaire sans effet tant que des pages converties arrivent
    state.begin_operation(worker)
    callbacks['update_button_text']()
    worker.progress.connect(on_progress)
    worker.entry_ready.connect(on_entry_ready)
    worker.finished.connect(on_finished)
    worker.cancelled.connect(on_cancelled)
    worker.finished.connect(lambda *_: _cleanup())
    worker.cancelled.connect(_cleanup)
    _show(0)
    worker.start()
