"""
modules/qt/brightness_tool_qt.py — Outil "luminosité/contraste" (brightness)
de la barre d'outils flottante de la visionneuse principale (image_viewer_qt.py).

Ce module contient toute la logique propre à l'outil "brightness" : commit de
l'ajustement dans l'historique du panneau (mixin BrightnessViewerMixin, hérité
par ImageViewer) et panneau flottant des 2 réglettes, indépendantes l'une de
l'autre (_BrightnessOptionsPanel). image_viewer_qt.py ne fait qu'hériter des
mixins et brancher l'icône de la barre d'outils — voir CLAUDE.md, règle "ne
jamais migrer le code d'un outil dans image_viewer_qt.py".

**Comparaison avant / après** (viewer_compare_qt.py) : l'outil coupe la zone
d'affichage en deux. Le réglage n'est appliqué à la page qu'au clic sur
« Appliquer » (perform_brightness), depuis la page telle qu'elle est. Les
réglettes partent toujours du réglage neutre : celui d'une page déjà traitée,
réaffiché, serait appliqué une seconde fois.
"""

from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout, QHBoxLayout, QSlider, QSpinBox

from modules.qt.localization import _
from modules.qt.state import get_current_theme
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.clone_tool_qt import floating_options_panel_style


# ─────────────────────────────────────────────────────────────────────────────
# Panneau flottant des 2 réglettes luminosité/contraste
# ─────────────────────────────────────────────────────────────────────────────

class _BrightnessOptionsPanel(QWidget):
    """Panneau flottant avec les 2 réglettes luminosité/contraste (-100..+100
    chacune), affiché sous la barre d'outils uniquement quand l'outil
    "brightness" est actif — même principe que _SharpnessOptionsPanel (jamais
    inséré dans le layout de ImageViewer, indépendant du timer d'auto-masquage
    de la barre pour ne pas interrompre un réglage en cours), mais 2 lignes
    label/slider/spin empilées verticalement (une par réglette) au lieu d'une
    seule ligne.

    Réglette ET spinbox synchronisées pour chacune des 2 (même valeur, deux
    façons de la modifier — même principe que _SharpnessOptionsPanel). Chaque
    changement relance l'essai des 2 valeurs, montré à droite
    (viewer_compare_qt.py), sans toucher à la page : seul le bouton
    « Appliquer » la modifie.
    """

    _RANGE_MIN = -100
    _RANGE_MAX = 100

    def __init__(self, viewer: "ImageViewer"):
        super().__init__(viewer._canvas)
        # Sans cet attribut, un QWidget nu n'applique jamais le "background"
        # d'une stylesheet (contrairement à QLabel/QPushButton).
        from PySide6.QtCore import Qt
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMouseTracking(True)
        self._viewer = viewer
        self.brightness_value = 0
        self.contrast_value = 0

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 4, 8, 4)
        outer.setSpacing(4)

        bright_row = QHBoxLayout()
        bright_row.setSpacing(8)
        self._bright_label = QLabel()
        bright_row.addWidget(self._bright_label)
        self._bright_slider = QSlider(Qt.Orientation.Horizontal)
        self._bright_slider.setMinimum(self._RANGE_MIN)
        self._bright_slider.setMaximum(self._RANGE_MAX)
        self._bright_slider.setValue(0)
        self._bright_slider.setFixedWidth(160)
        self._bright_slider.valueChanged.connect(self._on_bright_slider_changed)
        self._bright_slider.sliderPressed.connect(self._on_slider_pressed)
        bright_row.addWidget(self._bright_slider)
        self._bright_spin = QSpinBox()
        self._bright_spin.setRange(self._RANGE_MIN, self._RANGE_MAX)
        self._bright_spin.setValue(0)
        self._bright_spin.setFixedWidth(62)
        self._bright_spin.valueChanged.connect(self._on_bright_spin_changed)
        bright_row.addWidget(self._bright_spin)
        outer.addLayout(bright_row)

        contrast_row = QHBoxLayout()
        contrast_row.setSpacing(8)
        self._contrast_label = QLabel()
        contrast_row.addWidget(self._contrast_label)
        self._contrast_slider = QSlider(Qt.Orientation.Horizontal)
        self._contrast_slider.setMinimum(self._RANGE_MIN)
        self._contrast_slider.setMaximum(self._RANGE_MAX)
        self._contrast_slider.setValue(0)
        self._contrast_slider.setFixedWidth(160)
        self._contrast_slider.valueChanged.connect(self._on_contrast_slider_changed)
        self._contrast_slider.sliderPressed.connect(self._on_slider_pressed)
        contrast_row.addWidget(self._contrast_slider)
        self._contrast_spin = QSpinBox()
        self._contrast_spin.setRange(self._RANGE_MIN, self._RANGE_MAX)
        self._contrast_spin.setValue(0)
        self._contrast_spin.setFixedWidth(62)
        self._contrast_spin.valueChanged.connect(self._on_contrast_spin_changed)
        contrast_row.addWidget(self._contrast_spin)
        outer.addLayout(contrast_row)

        self.hide()

    def _apply_theme(self):
        theme = get_current_theme()
        self.setStyleSheet(floating_options_panel_style(theme, "_BrightnessOptionsPanel"))
        self._bright_label.setStyleSheet(f"color: {theme['text']}; background: transparent;")
        self._contrast_label.setStyleSheet(f"color: {theme['text']}; background: transparent;")
        accent = "#4a90d9"
        slider_style = (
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
        spin_style = (
            f"QSpinBox {{ background: {theme['bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 2px 4px; }} "
            f"QSpinBox::up-button, QSpinBox::down-button {{ width: 16px; }}"
        )
        self._bright_slider.setStyleSheet(slider_style)
        self._contrast_slider.setStyleSheet(slider_style)
        self._bright_spin.setStyleSheet(spin_style)
        self._contrast_spin.setStyleSheet(spin_style)

    def retranslate(self):
        font = _get_current_font(11)
        self._bright_label.setText(_("viewer.brightness_panel_label"))
        self._bright_label.setFont(font)
        self._bright_spin.setFont(font)
        self._contrast_label.setText(_("viewer.contrast_panel_label"))
        self._contrast_label.setFont(font)
        self._contrast_spin.setFont(font)

    # ── Visibilité ────────────────────────────────────────────────────────────

    def set_visible_for_tool(self, tool_id: str | None):
        if tool_id == "brightness":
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
        # Sans ce blindage, un clic sur une zone vide du panneau (marges
        # entre les widgets, pas absorbée par un QSlider/QSpinBox enfant)
        # "fuit" vers _ViewerCanvas en dessous (widget flottant enfant du
        # canvas) — même piège déjà documenté pour
        # _ToolButton/_ActionButton/_ViewerToolbar (skill viewers), appliqué
        # par cohérence à tous les panneaux flottants de cette barre.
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
        self.set_values_silent(0, 0)

    def set_values_silent(self, brightness: int, contrast: int):
        """Positionne les 2 réglettes+spinboxes sans lancer d'essai
        (blockSignals) : réglage de départ, lecture de macro."""
        for widget, value in (
            (self._bright_slider, brightness), (self._bright_spin, brightness),
            (self._contrast_slider, contrast), (self._contrast_spin, contrast),
        ):
            widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(False)
        self.brightness_value = brightness
        self.contrast_value = contrast

    def _on_bright_slider_changed(self, value: int):
        self.brightness_value = value
        if self._bright_spin.value() != value:
            self._bright_spin.blockSignals(True)
            self._bright_spin.setValue(value)
            self._bright_spin.blockSignals(False)
        self._viewer._compare_setting_changed()

    def _on_bright_spin_changed(self, value: int):
        self.brightness_value = value
        if self._bright_slider.value() != value:
            self._bright_slider.blockSignals(True)
            self._bright_slider.setValue(value)
            self._bright_slider.blockSignals(False)
        self._viewer._compare_setting_changed()

    def _on_contrast_slider_changed(self, value: int):
        self.contrast_value = value
        if self._contrast_spin.value() != value:
            self._contrast_spin.blockSignals(True)
            self._contrast_spin.setValue(value)
            self._contrast_spin.blockSignals(False)
        self._viewer._compare_setting_changed()

    def _on_contrast_spin_changed(self, value: int):
        self.contrast_value = value
        if self._contrast_slider.value() != value:
            self._contrast_slider.blockSignals(True)
            self._contrast_slider.setValue(value)
            self._contrast_slider.blockSignals(False)
        self._viewer._compare_setting_changed()

    def _on_slider_pressed(self):
        # QSlider capture la souris (grab) pendant tout le drag actif — même
        # piège que _SharpnessOptionsPanel._on_slider_pressed, voir sa docstring.
        self._viewer._toolbar.pause_hide()



# ─────────────────────────────────────────────────────────────────────────────
# Mixin canvas — état de l'outil (hérité par _ViewerCanvas)
# ─────────────────────────────────────────────────────────────────────────────

class BrightnessCanvasMixin:
    """Hérité par _ViewerCanvas (image_viewer_qt.py) en plus de QLabel : ajoute
    l'état minimal de l'outil "brightness" au canvas de la visionneuse, sans
    que son code vive dans image_viewer_qt.py.

    Volontairement quasi vide : contrairement à crop/straighten/clone/texte,
    cet outil n'a aucun overlay dessiné sur le canvas ni aucun geste souris à
    intercepter — le réglage se fait entièrement via les 2 réglettes du
    panneau flottant (_BrightnessOptionsPanel), et la zone coupée en deux par
    CompareCanvasMixin (viewer_compare_qt.py).
    """

    def _init_brightness_state(self):
        pass


# ─────────────────────────────────────────────────────────────────────────────
# Mixin viewer — réglages à essayer + commit dans l'historique du panneau (hérité par ImageViewer)
# ─────────────────────────────────────────────────────────────────────────────

class BrightnessViewerMixin:
    """Hérité par ImageViewer (image_viewer_qt.py) en plus de QDialog : ajoute
    la logique de l'outil "brightness" au viewer, sans que son code vive dans
    image_viewer_qt.py. Suppose que l'hôte a déjà self._canvas
    (_ViewerCanvas, avec BrightnessCanvasMixin), self.callbacks,
    self.current_idx, self._toolbar (avec _brightness_panel), et la
    comparaison avant / après (CompareViewerMixin).
    """

    def _brightness_settings(self):
        """Réglages à essayer (viewer_compare_qt.py), None au neutre."""
        panel = self._toolbar._brightness_panel
        if panel.brightness_value == 0 and panel.contrast_value == 0:
            return None
        return {'brightness': panel.brightness_value, 'contrast': panel.contrast_value}

    def perform_brightness(self, skip_history: bool = False):
        """Applique la luminosité et le contraste du panneau à la page (bouton
        « Appliquer », ou lecture de macro) et rend vrai si c'est fait. Pattern
        du skill apply-image-operation, par apply_image_adjustments(), qui
        reçoit skip_history."""
        from modules.qt import state as _state_module
        from modules.qt.image_processing_qt import apply_image_adjustments
        from modules.qt.dialogs_qt import MsgDialog

        panel = self._toolbar._brightness_panel
        brightness, contrast = panel.brightness_value, panel.contrast_value
        if brightness == 0 and contrast == 0:
            return False

        state = self.callbacks.get('state') or _state_module.state
        canvas = self.callbacks.get("canvas")

        try:
            entry = state.images_data[self.current_idx]
            apply_image_adjustments(
                [entry], {'brightness': brightness, 'contrast': contrast},
                callbacks=self.callbacks, skip_history=skip_history, raise_errors=True)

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
            # jamais pendant un ajustement de luminosité/contraste), mais
            # pour éviter l'effet de bord de display_image() sans ce flag,
            # qui appelle inconditionnellement _canvas.clear_crop() — lequel
            # remet aussi pan_offset_x/y à 0 (crop_tool_qt.py::clear_crop,
            # pensé pour recentrer la vue quand on abandonne un crop). Sans ce
            # flag, tout commit après un zoom+pan recentrerait l'image sous
            # les pieds de l'utilisateur — même cause que dans
            # levels_tool_qt.py::perform_levels.
            self.display_image(keep_crop_rect=True)
            self._toolbar.refresh_undo_redo_state()
            self._macro_record_step(
                "brightness", {"brightness": brightness, "contrast": contrast},
                "macro.step_brightness", {"brightness": brightness, "contrast": contrast},
            )
            return True

        except Exception as e:
            # Lecture de macro (skip_history) : l'échec est compté dans le
            # rapport final, pas de fenêtre d'erreur par page.
            if not skip_history:
                dlg = MsgDialog(self._center_parent, "messages.errors.brightness_failed.title",
                                "messages.errors.brightness_failed.message",
                                message_kwargs={"error": str(e)})
                dlg.show_nonmodal()
            return False

    def _reset_brightness_preview(self):
        """Réglage neutre (voir docstring de module)."""
        self._toolbar._brightness_panel.reset()
