"""
modules/qt/effects_tool_qt.py — Outil "effets" (effects) de la barre d'outils
flottante de la visionneuse principale (image_viewer_qt.py).

Même modèle que la profondeur de couleur (color_depth_tool_qt.py) : un groupe de
QRadioButton dont le choix (ChoicePanelMixin, choice_panel_qt.py) s'essaie dans
la comparaison avant / après et n'est appliqué que par « Appliquer »
(perform_effect). « Restaurer l'original » s'essaie et s'applique de même : il
ramène la page à son état d'avant le premier effet, même après plusieurs.
Pas de radio « Aucun effet » : « Restaurer l'original » joue déjà ce rôle.

Différence avec la profondeur de couleur : aucun des 3 effets ne laisse de trace
dans le mode PIL. L'effet que porte la page (radio coché et grisé) est donc
mémorisé (state.effect_key_by_page), et n'est montré que si la page est encore
celle que l'outil a produite : annulé, l'effet doit pouvoir être choisi de
nouveau.

L'original est un snapshot par page (state.effect_original_bytes_by_page, clé =
state.page_key(current_idx), jeton qui suit la page, jamais sa position). Il
survit au changement de page, à Annuler/Refaire et à la fermeture de la
visionneuse, et n'est retiré qu'une fois restauré (ou à la fermeture du fichier).

Pas de bi-mode, icône fixe (BTN_Effects.png), pas de grisage selon le format.
"""

from PySide6.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QRadioButton, QButtonGroup
from PySide6.QtCore import Qt

from modules.qt.localization import _
from modules.qt.state import get_current_theme
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.choice_panel_qt import RESTORE, ChoicePanelMixin, restorable_bytes
from modules.qt.clone_tool_qt import floating_options_panel_style

_EFFECT_KEYS = ('grayscale', 'sepia', 'invert')
_EFFECT_LABEL_KEYS = {
    'grayscale': 'dialogs.adjustments.effect_grayscale',
    'sepia':     'dialogs.adjustments.effect_sepia',
    'invert':    'dialogs.adjustments.effect_invert',
}


# ─────────────────────────────────────────────────────────────────────────────
# Panneau flottant des radios d'effet
# ─────────────────────────────────────────────────────────────────────────────

class _EffectsOptionsPanel(ChoicePanelMixin, QWidget):
    """Panneau flottant avec les 4 radios (Restaurer l'original + Noir et
    blanc/Sépia/Inversion), affiché sous la barre d'outils uniquement quand
    l'outil "effects" est actif — même principe que _ColorDepthOptionsPanel
    (jamais inséré dans le layout de ImageViewer, indépendant du timer
    d'auto-masquage de la barre). Choix en cours : ChoicePanelMixin.

    Contrairement à _ColorDepthOptionsPanel, une seule ligne suffit (3 radios
    d'effet aux libellés courts + Restaurer l'original, pas de découpage sur 2
    lignes nécessaire)."""

    def __init__(self, viewer: "ImageViewer"):
        super().__init__(viewer._canvas)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMouseTracking(True)
        self._viewer = viewer

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 4, 8, 4)
        outer.setSpacing(2)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        outer.addLayout(row)
        row.addStretch(1)

        # "Restaurer l'original" n'appartient PAS au même QButtonGroup que les
        # 3 effets — même raison et même fix que _ColorDepthOptionsPanel
        # (skill adjust-color-depth) : setAutoExclusive(False) permanent,
        # jamais ajouté à self._group, pour éviter que Qt ne le coche
        # automatiquement au premier addButton() d'un groupe exclusif vide.
        self._restore_radio = QRadioButton()
        self._restore_radio.setAutoExclusive(False)
        self._restore_radio.setEnabled(False)
        row.addWidget(self._restore_radio)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        self._effect_radios: dict[str, QRadioButton] = {}
        for key in _EFFECT_KEYS:
            radio = QRadioButton()
            row.addWidget(radio)
            self._group.addButton(radio)
            self._effect_radios[key] = radio
        self._init_choices(self._effect_radios)
        row.addStretch(1)

        self.hide()

    def _apply_theme(self):
        theme = get_current_theme()
        self.setStyleSheet(floating_options_panel_style(theme, "_EffectsOptionsPanel"))
        # Indicateur ::indicator EXPLICITE obligatoire ici, même piège/fix que
        # _ColorDepthOptionsPanel (skill adjust-color-depth) : sur un panneau
        # WA_StyledBackground, un style qui ne pose que color/background
        # laisse l'indicateur natif invisible ; l'état désactivé-non-coché
        # reste creux (background: theme['bg']), seul :checked remplit
        # l'indicateur d'une couleur pleine, pour ne jamais se lire comme
        # "coché" à tort.
        accent = "#4a90d9"
        radio_style = (
            f"QRadioButton {{ color: {theme['text']}; background: transparent; spacing: 6px; }} "
            f"QRadioButton:disabled {{ color: {theme['separator']}; }} "
            f"QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; "
            f"border: 1px solid {theme['text']}; background: {theme['bg']}; }} "
            f"QRadioButton::indicator:checked {{ background: {accent}; "
            f"border: 1px solid {theme['text']}; }} "
            f"QRadioButton::indicator:disabled {{ border: 1px solid {theme['separator']}; "
            f"background: {theme['bg']}; }} "
            f"QRadioButton::indicator:checked:disabled {{ background: {accent}; "
            f"border: 1px solid {theme['separator']}; }}"
        )
        self._restore_radio.setStyleSheet(radio_style)
        for radio in self._effect_radios.values():
            radio.setStyleSheet(radio_style)

    def retranslate(self):
        font = _get_current_font(11)
        self._restore_radio.setText(_("viewer.effects_panel_restore"))
        self._restore_radio.setFont(font)
        for key, radio in self._effect_radios.items():
            radio.setText(_(_EFFECT_LABEL_KEYS[key]))
            radio.setFont(font)

    # ── Visibilité ────────────────────────────────────────────────────────────

    def set_visible_for_tool(self, tool_id: str | None):
        if tool_id == "effects":
            self.show()
            self.reposition()
            self.raise_()
        else:
            self.hide()

    def reposition(self):
        self.adjustSize()
        canvas = self._viewer._canvas
        x = (canvas.width() - self.width()) // 2
        y = 8 + self._viewer._toolbar.height() + 6
        self.move(max(0, x), y)

    def mousePressEvent(self, event):
        # Même blindage anti-fuite de clic que tous les autres panneaux
        # flottants de cette barre (skill viewers) — un clic sur une zone
        # vide fuirait sinon vers _ViewerCanvas en dessous.
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()

    def enterEvent(self, event):
        self._viewer._toolbar.pause_hide()

    def leaveEvent(self, event):
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self._check_really_left)

    def _check_really_left(self):
        from PySide6.QtGui import QCursor
        really_left = not self.rect().contains(self.mapFromGlobal(QCursor.pos()))
        if really_left:
            self._viewer._toolbar.resume_hide()


# ─────────────────────────────────────────────────────────────────────────────
# Mixin canvas — état de l'outil (hérité par _ViewerCanvas)
# ─────────────────────────────────────────────────────────────────────────────

class EffectsCanvasMixin:
    """Hérité par _ViewerCanvas (image_viewer_qt.py) en plus de QLabel : ajoute
    l'état minimal de l'outil "effects" au canvas de la visionneuse, sans que
    son code vive dans image_viewer_qt.py.

    Volontairement vide, comme ColorDepthCanvasMixin : aucun overlay dessiné
    sur le canvas, aucun geste souris à intercepter (les radios du panneau
    flottant suffisent)."""

    def _init_effects_state(self):
        pass


# ─────────────────────────────────────────────────────────────────────────────
# Mixin viewer — choix à essayer + commit dans l'historique du panneau (hérité par ImageViewer)
# ─────────────────────────────────────────────────────────────────────────────

class EffectsViewerMixin:
    """Hérité par ImageViewer (image_viewer_qt.py) en plus de QDialog : ajoute
    la logique de l'outil "effects" au viewer, sans que son code vive dans
    image_viewer_qt.py. Suppose que l'hôte a déjà self._canvas
    (_ViewerCanvas), self.callbacks, self.current_idx, self._toolbar (avec
    _effects_panel), et la comparaison avant / après (CompareViewerMixin)."""

    def _effect_original(self):
        """Octets que « Restaurer l'original » rétablirait, ou None."""
        from modules.qt import state as _state_module
        state = self.callbacks.get('state') or _state_module.state
        return restorable_bytes(state, state.effect_original_bytes_by_page,
                                "effect", self.current_idx)

    def _effect_settings(self):
        """Réglages à essayer (viewer_compare_qt.py), None si rien ne change."""
        return self._toolbar._effects_panel.choice_settings("effect", self._effect_original())

    def _apply_effect(self):
        """Bouton « Appliquer »."""
        choice = self._toolbar._effects_panel.choice
        if choice == RESTORE:
            return self.perform_restore_effect()
        return self.perform_effect(choice)

    def perform_effect(self, key: str, skip_history: bool = False):
        """Applique un effet à la page (bouton « Appliquer », ou lecture de
        macro) et rend vrai si c'est fait. Pattern du skill
        apply-image-operation, par apply_image_adjustments(), qui reçoit
        skip_history.

        Avant ce commit, si aucun snapshot "avant premier changement" n'existe
        encore pour CETTE page (state.effect_original_bytes_by_page), on le
        capture maintenant — c'est ce que "Restaurer l'original" restaurera
        plus tard, quel que soit le nombre d'effets appliqués entre-temps
        (voir docstring de module). Mémorise aussi la clé d'effet choisie
        (state.effect_key_by_page) : contrairement à la profondeur de
        couleur, ce choix n'est pas déductible du mode PIL de l'image."""
        from modules.qt import state as _state_module
        from modules.qt.image_processing_qt import apply_image_adjustments
        from modules.qt.dialogs_qt import MsgDialog

        state = self.callbacks.get('state') or _state_module.state
        canvas = self.callbacks.get("canvas")

        try:
            entry = state.images_data[self.current_idx]
            if not entry.get('bytes'):
                return False

            page_key = state.page_key(self.current_idx)
            state.keep_tool_original(state.effect_original_bytes_by_page, "effect",
                                     page_key, entry['bytes'])

            apply_image_adjustments([entry], {'effect': key}, callbacks=self.callbacks,
                                     skip_history=skip_history, raise_errors=True)
            state.effect_key_by_page[page_key] = key
            state.remember_tool_result("effect", page_key, entry['bytes'])

            real_idx = entry.get("_real_idx")
            if canvas is not None and real_idx is not None:
                from modules.qt.mosaic_canvas import build_qimage_for_entry
                build_qimage_for_entry(entry)
                canvas.refresh_thumbnail(real_idx)
                canvas.refresh_duplicate_overlay()
            update_btn = self.callbacks.get("update_button_text")
            if update_btn:
                update_btn()

            self.display_image(keep_crop_rect=True)
            self._toolbar.refresh_undo_redo_state()
            self._sync_effects_panel()
            self._macro_record_step(
                "effect", {"key": key},
                "macro.step_effect", {"key": key},
            )
            return True

        except Exception as e:
            # Lecture de macro (skip_history) : l'échec est compté dans le
            # rapport final, pas de fenêtre d'erreur par page.
            if not skip_history:
                dlg = MsgDialog(self._center_parent, "messages.errors.effect_failed.title",
                                "messages.errors.effect_failed.message",
                                message_kwargs={"error": str(e)})
                dlg.show_nonmodal()
            return False

    def perform_restore_effect(self, skip_history: bool = False, _skip_macro_capture: bool = False):
        """"Restaurer l'original", une fois appliqué : restaure entry['bytes']
        au snapshot capturé avant le tout premier effet de cette page — un
        NOUVEAU commit (ajoute une entrée undo/redo, ne dépile pas
        l'historique), pas un undo. Retire ensuite l'entrée du dict pour cette
        page (et la clé d'effet mémorisée) : le prochain effet capturera un
        nouveau snapshot.

        skip_history/_skip_macro_capture : voir
        ColorDepthViewerMixin.perform_restore_color_depth (même contrat)."""
        from modules.qt import state as _state_module
        from modules.qt.dialogs_qt import MsgDialog

        state = self.callbacks.get('state') or _state_module.state
        canvas = self.callbacks.get("canvas")

        page_key = state.page_key(self.current_idx)
        original_bytes = state.effect_original_bytes_by_page.get(page_key)
        if original_bytes is None:
            return False

        try:
            entry = state.images_data[self.current_idx]
            if not state.restore_is_available(state.effect_original_bytes_by_page, "effect",
                                              page_key, entry['bytes']):
                return False
            save_state = self.callbacks.get("save_state")
            if save_state and not skip_history:
                save_state()

            entry['bytes'] = original_bytes
            entry['img'] = None
            entry['qt_pixmap_large'] = None
            entry['qt_qimage_large'] = None
            entry['_hash'] = None
            # <Pages> de ComicInfo.xml : taille du fichier restauré
            from modules.qt.comic_info import get_page_image_index, update_page_entries_in_xml_data
            page_idx = get_page_image_index(state, entry)
            if page_idx is not None:
                update_page_entries_in_xml_data(state, [(page_idx, entry)])

            if save_state and not skip_history:
                save_state(force=True)

            del state.effect_original_bytes_by_page[page_key]
            state.effect_key_by_page.pop(page_key, None)
            state.forget_tool_result("effect", page_key)

            real_idx = entry.get("_real_idx")
            if canvas is not None and real_idx is not None:
                from modules.qt.mosaic_canvas import build_qimage_for_entry
                build_qimage_for_entry(entry)
                canvas.refresh_thumbnail(real_idx)
                canvas.refresh_duplicate_overlay()
            update_btn = self.callbacks.get("update_button_text")
            if update_btn:
                update_btn()

            self.display_image(keep_crop_rect=True)
            self._toolbar.refresh_undo_redo_state()
            self._sync_effects_panel()
            if not _skip_macro_capture:
                self._macro_record_step(
                    "restore_effect", {},
                    "macro.step_restore_effect", {},
                )
            return True

        except Exception as e:
            # Lecture de macro (skip_history) : l'échec est compté dans le
            # rapport final, pas de fenêtre d'erreur par page.
            if not skip_history:
                dlg = MsgDialog(self._center_parent, "messages.errors.effect_failed.title",
                                "messages.errors.effect_failed.message",
                                message_kwargs={"error": str(e)})
                dlg.show_nonmodal()
            return False

    def _sync_effects_panel(self):
        """Resynchronise les 4 radios sur l'état MÉMORISÉ de la page
        COURANTE — appelé au changement de page, à la sélection de l'outil,
        après chaque commit/restauration, et après un undo/redo externe
        (Ctrl+Z ne vide PAS le snapshot ni la clé mémorisée, voir docstring de
        module).

        L'effet montré comme actuel (state.effect_key_by_page) ne l'est que si
        la page est encore celle que l'outil a produite (voir docstring de
        module). Un choix qui attend « Appliquer » est gardé, et s'essaie sur
        la page où l'on arrive."""
        from modules.qt import state as _state_module
        state = self.callbacks.get('state') or _state_module.state

        has_effect = self._effect_original() is not None
        locked_key = (state.effect_key_by_page.get(state.page_key(self.current_idx))
                      if has_effect else None)
        self._toolbar._effects_panel.set_page_choices(
            has_effect, locked_key, self._compare_keeps_setting("effects"))
