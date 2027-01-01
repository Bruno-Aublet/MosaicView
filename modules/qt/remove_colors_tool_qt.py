"""
modules/qt/remove_colors_tool_qt.py — Outil "suppression des couleurs"
(remove_colors) de la barre d'outils flottante de la visionneuse principale
(image_viewer_qt.py).

Ce module contient toute la logique propre à l'outil "remove_colors" : commit
de l'ajustement dans l'historique du panneau (mixin RemoveColorsViewerMixin,
hérité par ImageViewer) et panneau flottant de la réglette, de 0 à 100
(_RemoveColorsOptionsPanel). image_viewer_qt.py ne fait qu'hériter des mixins
et brancher l'icône de la barre d'outils — voir CLAUDE.md, règle "ne jamais
migrer le code d'un outil dans image_viewer_qt.py".

**Comparaison avant / après** (viewer_compare_qt.py) : l'outil coupe la zone
d'affichage en deux. Le réglage n'est appliqué à la page qu'au clic sur
« Appliquer » (perform_remove_colors), depuis la page telle qu'elle est. La
réglette part toujours du réglage neutre : celui d'une page déjà traitée,
réaffiché, serait appliqué une seconde fois.
"""

from PySide6.QtWidgets import QWidget, QLabel, QHBoxLayout, QSlider, QSpinBox

from modules.qt.localization import _
from modules.qt.state import get_current_theme
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.clone_tool_qt import floating_options_panel_style


# ─────────────────────────────────────────────────────────────────────────────
# Panneau flottant de la réglette de suppression des couleurs
# ─────────────────────────────────────────────────────────────────────────────

class _RemoveColorsOptionsPanel(QWidget):
    """Panneau flottant avec la réglette d'intensité de suppression des
    couleurs (0..100), affiché sous la barre d'outils uniquement quand
    l'outil "remove_colors" est actif — même principe que
    _SaturationOptionsPanel (jamais inséré dans le layout de ImageViewer,
    indépendant du timer d'auto-masquage de la barre pour ne pas interrompre
    un réglage en cours).

    Réglette ET spinbox synchronisées (même valeur, deux façons de la
    modifier). Chaque changement relance l'essai montré à droite
    (viewer_compare_qt.py), sans toucher à la page : seul le bouton
    « Appliquer » la modifie.
    """

    _RANGE_MIN = 0
    _RANGE_MAX = 100

    def __init__(self, viewer: "ImageViewer"):
        super().__init__(viewer._canvas)
        # Sans cet attribut, un QWidget nu n'applique jamais le "background"
        # d'une stylesheet (contrairement à QLabel/QPushButton).
        from PySide6.QtCore import Qt
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMouseTracking(True)
        self._viewer = viewer
        self.value = 0

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(8)

        self._label = QLabel()
        layout.addWidget(self._label)

        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setMinimum(self._RANGE_MIN)
        self._slider.setMaximum(self._RANGE_MAX)
        self._slider.setValue(0)
        self._slider.setFixedWidth(160)
        self._slider.valueChanged.connect(self._on_slider_changed)
        self._slider.sliderPressed.connect(self._on_slider_pressed)
        layout.addWidget(self._slider)

        self._spin = QSpinBox()
        self._spin.setRange(self._RANGE_MIN, self._RANGE_MAX)
        self._spin.setValue(0)
        self._spin.setFixedWidth(62)
        self._spin.valueChanged.connect(self._on_spin_changed)
        layout.addWidget(self._spin)

        self.hide()

    def _apply_theme(self):
        theme = get_current_theme()
        self.setStyleSheet(floating_options_panel_style(theme, "_RemoveColorsOptionsPanel"))
        self._label.setStyleSheet(f"color: {theme['text']}; background: transparent;")
        accent = "#4a90d9"
        self._slider.setStyleSheet(
            f"QSlider {{ background: transparent; }} "
            f"QSlider::groove:horizontal {{ height: 4px; background: {theme['separator']}; "
            f"border-radius: 2px; }} "
            f"QSlider::sub-page:horizontal {{ height: 4px; background: {accent}; "
            f"border-radius: 2px; }} "
            f"QSlider::add-page:horizontal {{ height: 4px; background: {theme['separator']}; "
            f"border-radius: 2px; }} "
            f"QSlider::handle:horizontal {{ width: 14px; height: 14px; margin: -5px 0; "
            f"background: {accent}; border: 1px solid {theme['text']}; border-radius: 7px; }}"
        )
        self._spin.setStyleSheet(
            f"QSpinBox {{ background: {theme['bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 2px 4px; }} "
            f"QSpinBox::up-button, QSpinBox::down-button {{ width: 16px; }}"
        )

    def retranslate(self):
        font = _get_current_font(11)
        self._label.setText(_("viewer.remove_colors_panel_label"))
        self._label.setFont(font)
        self._spin.setFont(font)

    # ── Visibilité ────────────────────────────────────────────────────────────

    def set_visible_for_tool(self, tool_id: str | None):
        if tool_id == "remove_colors":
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
        # Sans ce blindage, un clic sur une zone vide du panneau "fuit" vers
        # _ViewerCanvas en dessous — même piège déjà documenté pour
        # _ToolButton/_ActionButton/_ViewerToolbar (skill viewers), appliqué
        # par cohérence à tous les panneaux flottants.
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()

    def enterEvent(self, event):
        self._viewer._toolbar.pause_hide()

    def leaveEvent(self, event):
        # Voir _SharpnessOptionsPanel.leaveEvent : Qt peut envoyer un Leave au
        # panneau parent en transitant entre deux widgets enfants même quand
        # la souris reste visuellement dedans — revérification différée à 0ms.
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self._check_really_left)

    def _check_really_left(self):
        from PySide6.QtGui import QCursor
        really_left = not self.rect().contains(self.mapFromGlobal(QCursor.pos()))
        if really_left:
            self._viewer._toolbar.resume_hide()

    # ── Réglage ──────────────────────────────────────────────────────────────

    def reset(self):
        self.set_value_silent(0)

    def set_value_silent(self, value: int):
        """Positionne slider+spinbox sur value sans lancer d'essai
        (blockSignals) : réglage de départ, lecture de macro."""
        self._slider.blockSignals(True)
        self._slider.setValue(value)
        self._slider.blockSignals(False)
        self._spin.blockSignals(True)
        self._spin.setValue(value)
        self._spin.blockSignals(False)
        self.value = value

    def _on_slider_changed(self, value: int):
        self.value = value
        if self._spin.value() != value:
            self._spin.blockSignals(True)
            self._spin.setValue(value)
            self._spin.blockSignals(False)
        self._viewer._compare_setting_changed()

    def _on_slider_pressed(self):
        # QSlider capture la souris (grab) pendant tout le drag actif — même
        # piège que _SharpnessOptionsPanel._on_slider_pressed, voir sa docstring.
        self._viewer._toolbar.pause_hide()

    def _on_spin_changed(self, value: int):
        self.value = value
        if self._slider.value() != value:
            self._slider.blockSignals(True)
            self._slider.setValue(value)
            self._slider.blockSignals(False)
        self._viewer._compare_setting_changed()



# ─────────────────────────────────────────────────────────────────────────────
# Mixin canvas — état de l'outil (hérité par _ViewerCanvas)
# ─────────────────────────────────────────────────────────────────────────────

class RemoveColorsCanvasMixin:
    """Hérité par _ViewerCanvas (image_viewer_qt.py) en plus de QLabel : ajoute
    l'état minimal de l'outil "remove_colors" au canvas de la visionneuse,
    sans que son code vive dans image_viewer_qt.py.

    Volontairement quasi vide : contrairement à crop/straighten/clone/texte,
    cet outil n'a aucun overlay dessiné sur le canvas ni aucun geste souris à
    intercepter — le réglage se fait entièrement via la réglette du panneau
    flottant (_RemoveColorsOptionsPanel), et la zone coupée en deux par
    CompareCanvasMixin (viewer_compare_qt.py).
    """

    def _init_remove_colors_state(self):
        pass


# ─────────────────────────────────────────────────────────────────────────────
# Mixin viewer — réglages à essayer + commit dans l'historique du panneau (hérité par ImageViewer)
# ─────────────────────────────────────────────────────────────────────────────

class RemoveColorsViewerMixin:
    """Hérité par ImageViewer (image_viewer_qt.py) en plus de QDialog : ajoute
    la logique de l'outil "remove_colors" au viewer, sans que son code vive
    dans image_viewer_qt.py. Suppose que l'hôte a déjà self._canvas
    (_ViewerCanvas, avec RemoveColorsCanvasMixin), self.callbacks,
    self.current_idx, self._toolbar (avec _remove_colors_panel), et la
    comparaison avant / après (CompareViewerMixin).
    """

    def _remove_colors_settings(self):
        """Réglages à essayer (viewer_compare_qt.py), None au neutre."""
        value = self._toolbar._remove_colors_panel.value
        return None if value == 0 else {'remove_colors_intensity': value}

    def perform_remove_colors(self, skip_history: bool = False):
        """Applique la suppression des couleurs du panneau à la page (bouton
        « Appliquer », ou lecture de macro) et rend vrai si c'est fait. Pattern
        du skill apply-image-operation, par apply_image_adjustments(), qui
        reçoit skip_history."""
        from modules.qt import state as _state_module
        from modules.qt.image_processing_qt import apply_image_adjustments
        from modules.qt.dialogs_qt import MsgDialog

        panel = self._toolbar._remove_colors_panel
        value = panel.value
        if value == 0:
            return False

        state = self.callbacks.get('state') or _state_module.state
        canvas = self.callbacks.get("canvas")

        try:
            entry = state.images_data[self.current_idx]
            apply_image_adjustments(
                [entry], {'remove_colors_intensity': value}, callbacks=self.callbacks,
                skip_history=skip_history, raise_errors=True)

            real_idx = entry.get("_real_idx")
            if canvas is not None and real_idx is not None:
                from modules.qt.mosaic_canvas import build_qimage_for_entry
                build_qimage_for_entry(entry)
                canvas.refresh_thumbnail(real_idx)
                canvas.refresh_duplicate_overlay()
            update_btn = self.callbacks.get("update_button_text")
            if update_btn:
                update_btn()

            self._sharpness_preview_img = None
            # keep_crop_rect=True : pas pour préserver un crop (il n'y en a
            # jamais pendant une suppression de couleurs), mais pour éviter
            # l'effet de bord de display_image() sans ce flag, qui appelle
            # inconditionnellement _canvas.clear_crop() — lequel remet aussi
            # pan_offset_x/y à 0 (crop_tool_qt.py::clear_crop, pensé pour
            # recentrer la vue quand on abandonne un crop). Sans ce flag, tout
            # commit après un zoom+pan recentrerait l'image sous les pieds de
            # l'utilisateur — même cause que dans
            # levels_tool_qt.py::perform_levels.
            self.display_image(keep_crop_rect=True)
            self._toolbar.refresh_undo_redo_state()
            self._macro_record_step(
                "remove_colors", {"intensity": value},
                "macro.step_remove_colors", {"intensity": value},
            )
            return True

        except Exception as e:
            # Lecture de macro (skip_history) : l'échec est compté dans le
            # rapport final, pas de fenêtre d'erreur par page.
            if not skip_history:
                dlg = MsgDialog(self._center_parent, "messages.errors.remove_colors_failed.title",
                                "messages.errors.remove_colors_failed.message",
                                message_kwargs={"error": str(e)})
                dlg.show_nonmodal()
            return False

    def _reset_remove_colors_preview(self):
        """Réglage neutre (voir docstring de module)."""
        self._toolbar._remove_colors_panel.reset()
