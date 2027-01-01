"""
modules/qt/compression_tool_qt.py — Outil "compression" (qualité JPEG) de la
barre d'outils flottante de la visionneuse principale (image_viewer_qt.py).

Ce module contient toute la logique propre à l'outil "compression" : commit de
l'ajustement dans l'historique du panneau (mixin CompressionViewerMixin,
hérité par ImageViewer) et panneau flottant de la réglette
(_CompressionOptionsPanel). image_viewer_qt.py ne fait qu'hériter des mixins
et brancher l'icône de la barre d'outils — voir CLAUDE.md, règle "ne jamais
migrer le code d'un outil dans image_viewer_qt.py".

**Comparaison avant / après** (viewer_compare_qt.py) : l'outil coupe la zone
d'affichage en deux. Le réglage n'est appliqué à la page qu'au clic sur
« Appliquer » (perform_compression), depuis la page telle qu'elle est : dix
essais ne font qu'une compression et une étape d'historique.

**Grisage conditionnel de l'icône** : contrairement aux autres modes
d'ajustement (toujours applicables quelle que soit l'image), la compression
JPEG n'a de sens que si la page affichée est un JPEG/WEBP/AVIF. L'icône de
la barre (_ToolButton) est grisée/désactivée sur toute autre page — voir
_ToolButton.set_enabled_state
(viewer_toolbar_qt.py) et ImageViewer._refresh_compression_button_state(),
appelée à chaque changement de page (navigate) et à l'ouverture de la
visionneuse. Le tooltip reste actif dans les deux états, avec un texte
différent (dispo/non dispo) — voir _update_compression_tooltip() dans
viewer_toolbar_qt.py.

**Le slider reste sur la valeur CIBLE appliquée après commit, PAS de
resynchronisation EXIF** : resynchroniser le slider sur
detect_jpeg_quality(entry['bytes']) après chaque commit, dans l'idée
d'afficher la qualité "réelle" de l'image plutôt qu'une valeur cible qui peut
diverger après plusieurs recompressions successives, ne fonctionne pas :
detect_jpeg_quality n'est qu'une estimation, bornée à 50-100 (prévue
uniquement pour positionner le curseur au tout premier affichage, voir le
skill adjust-compression) — une compression à qualité 1 ressortirait à 50,
donnant l'impression trompeuse que le réglage n'a pas été appliqué. Voir
_reset_compression_preview().
detect_jpeg_quality() n'est utilisée ici que comme valeur de DÉPART (première
ouverture de l'outil sur une page, aucun commit de CET outil encore fait à ce
point d'historique) — jamais pour vérifier après coup ce qui vient d'être
appliqué.
"""

from PySide6.QtWidgets import QWidget, QLabel, QHBoxLayout, QSlider, QSpinBox

from modules.qt.localization import _
from modules.qt.state import get_current_theme
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.clone_tool_qt import floating_options_panel_style
from modules.qt.image_ops import has_several_frames

# Extensions considérées compressibles — ne pas dupliquer une autre liste
# ailleurs.
COMPRESSIBLE_EXTENSIONS = (".jpg", ".jpeg", ".webp", ".avif")


def is_compressible_entry(entry: dict) -> bool:
    """True si l'extension de l'entrée est compatible avec la simulation de
    compression JPEG (apply_adjustments, image_processing_qt.py). Toujours
    False pour une image animée ou un TIFF de plusieurs pages : la
    compression n'écrit qu'une image et perdrait les autres."""
    if has_several_frames(entry):
        return False
    ext = entry.get("extension", "").lower()
    return ext in COMPRESSIBLE_EXTENSIONS


# ─────────────────────────────────────────────────────────────────────────────
# Panneau flottant de la réglette de compression
# ─────────────────────────────────────────────────────────────────────────────

class _CompressionOptionsPanel(QWidget):
    """Panneau flottant avec la réglette de qualité de compression (1..100),
    affiché sous la barre d'outils uniquement quand l'outil "compression" est
    actif — même principe que _RemoveColorsOptionsPanel (jamais inséré dans
    le layout de ImageViewer, indépendant du timer d'auto-masquage de la
    barre pour ne pas interrompre un réglage en cours).

    Réglette ET spinbox synchronisées (même valeur, deux façons de la
    modifier). Chaque changement relance l'essai montré à droite
    (viewer_compare_qt.py), sans toucher à la page : seul le bouton
    « Appliquer » la compresse.
    """

    _RANGE_MIN = 1
    _RANGE_MAX = 100

    def __init__(self, viewer: "ImageViewer"):
        super().__init__(viewer._canvas)
        # Sans cet attribut, un QWidget nu n'applique jamais le "background"
        # d'une stylesheet (contrairement à QLabel/QPushButton).
        from PySide6.QtCore import Qt
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMouseTracking(True)
        self._viewer = viewer
        self.value = self._RANGE_MAX

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(8)

        self._label = QLabel()
        layout.addWidget(self._label)

        self._slider = QSlider(Qt.Orientation.Horizontal)
        self._slider.setMinimum(self._RANGE_MIN)
        self._slider.setMaximum(self._RANGE_MAX)
        self._slider.setValue(self._RANGE_MAX)
        self._slider.setFixedWidth(160)
        self._slider.valueChanged.connect(self._on_slider_changed)
        self._slider.sliderPressed.connect(self._on_slider_pressed)
        layout.addWidget(self._slider)

        self._spin = QSpinBox()
        self._spin.setRange(self._RANGE_MIN, self._RANGE_MAX)
        self._spin.setValue(self._RANGE_MAX)
        self._spin.setFixedWidth(62)
        self._spin.valueChanged.connect(self._on_spin_changed)
        layout.addWidget(self._spin)

        self.hide()

    def _apply_theme(self):
        theme = get_current_theme()
        self.setStyleSheet(floating_options_panel_style(theme, "_CompressionOptionsPanel"))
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
        self._label.setText(_("viewer.compression_panel_label"))
        self._label.setFont(font)
        self._spin.setFont(font)

    # ── Visibilité ────────────────────────────────────────────────────────────

    def set_visible_for_tool(self, tool_id: str | None):
        if tool_id == "compression":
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

    def set_value_silent(self, value: int):
        """Positionne slider+spinbox sur value sans lancer d'essai
        (blockSignals) : valeur de départ de la page, lecture de macro."""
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

class CompressionCanvasMixin:
    """Hérité par _ViewerCanvas (image_viewer_qt.py) en plus de QLabel : ajoute
    l'état minimal de l'outil "compression" au canvas de la visionneuse, sans
    que son code vive dans image_viewer_qt.py.

    Volontairement quasi vide : contrairement à crop/straighten/clone/texte,
    cet outil n'a aucun overlay dessiné sur le canvas ni aucun geste souris à
    intercepter — le réglage se fait entièrement via la réglette du panneau
    flottant (_CompressionOptionsPanel), et la zone coupée en deux par
    CompareCanvasMixin (viewer_compare_qt.py).
    """

    def _init_compression_state(self):
        pass


# ─────────────────────────────────────────────────────────────────────────────
# Mixin viewer — réglages à essayer + commit dans l'historique du panneau (hérité par ImageViewer)
# ─────────────────────────────────────────────────────────────────────────────

class CompressionViewerMixin:
    """Hérité par ImageViewer (image_viewer_qt.py) en plus de QDialog : ajoute
    la logique de l'outil "compression" au viewer, sans que son code vive
    dans image_viewer_qt.py. Suppose que l'hôte a déjà self._canvas
    (_ViewerCanvas, avec CompressionCanvasMixin), self.callbacks,
    self.current_idx, self._toolbar (avec _compression_panel), et la
    comparaison avant / après (CompareViewerMixin).
    """

    def _compression_settings(self):
        """Réglages à essayer (viewer_compare_qt.py) ; None à qualité 100, où
        rien n'est compressé."""
        value = self._toolbar._compression_panel.value
        return None if value >= 100 else {'compression_quality': value}

    def _compression_refusal(self, entry):
        """None, ou la fonction () -> str qui dit pourquoi la page ne peut pas
        être compressée (viewer_compare_qt.py)."""
        if is_compressible_entry(entry):
            return None
        return (self._single_image_refusal(entry)
                or (lambda: _("viewer.toolbar_compression_disabled")))

    def perform_compression(self, skip_history: bool = False):
        """Compresse la page à la qualité du panneau (bouton « Appliquer », ou
        lecture de macro) et rend vrai si c'est fait. Pattern du skill
        apply-image-operation, par apply_image_adjustments(), qui reçoit
        skip_history. Le refus d'une page non compressible ou d'une qualité de
        100 sert aussi d'échec pour une macro lue sur une page incompatible."""
        from modules.qt import state as _state_module
        from modules.qt.image_processing_qt import apply_image_adjustments
        from modules.qt.dialogs_qt import MsgDialog

        panel = self._toolbar._compression_panel
        value = panel.value

        state = self.callbacks.get('state') or _state_module.state
        canvas = self.callbacks.get("canvas")

        try:
            entry = state.images_data[self.current_idx]
            if not is_compressible_entry(entry) or value >= 100:
                return False
            apply_image_adjustments([entry], {'compression_quality': value}, callbacks=self.callbacks,
                                     skip_history=skip_history, raise_errors=True)

            # apply_image_adjustments() vient de faire save_state(force=True)
            # en interne : state.history_index pointe maintenant sur CE
            # commit. Mémorisé sur state (PAS sur self/ImageViewer, voir
            # state.py) pour réafficher la bonne valeur sur le slider si un
            # undo/redo retombe pile sur ce point d'historique. La valeur
            # mémorisée est la valeur CIBLE demandée (pas une redétection
            # de la qualité, voir docstring de module).
            state.compression_value_by_history_index[state.tool_value_key(self.current_idx)] = value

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
            # jamais pendant une compression), mais pour éviter l'effet de
            # bord de display_image() sans ce flag, qui appelle
            # inconditionnellement _canvas.clear_crop() — lequel remet aussi
            # pan_offset_x/y à 0 (crop_tool_qt.py::clear_crop, pensé pour
            # recentrer la vue quand on abandonne un crop). Sans ce flag, tout
            # commit après un zoom+pan recentrerait l'image sous les pieds de
            # l'utilisateur — même cause que dans levels_tool_qt.py::perform_levels.
            self.display_image(keep_crop_rect=True)
            self._toolbar.refresh_undo_redo_state()
            self._macro_record_step(
                "compression", {"quality": value},
                "macro.step_compression", {"quality": value},
            )
            return True

        except Exception as e:
            # Lecture de macro (skip_history) : l'échec est compté dans le
            # rapport final, pas de fenêtre d'erreur par page.
            if not skip_history:
                dlg = MsgDialog(self._center_parent, "messages.errors.compression_failed.title",
                                "messages.errors.compression_failed.message",
                                message_kwargs={"error": str(e)})
                dlg.show_nonmodal()
            return False

    def _reset_compression_preview(self):
        """Remet la réglette sur la valeur de départ de la page COURANTE (self.
        current_idx, déjà mise à jour par l'appelant en cas de changement de
        page) : ouverture de la visionneuse, changement de page, outil quitté,
        « Annuler », undo/redo. state.compression_value_by_history_index
        retrouve la qualité appliquée par cet outil à cette page et à ce point
        d'historique ; à défaut, l'estimation detect_jpeg_quality."""
        from modules.qt import state as _state_module
        from modules.qt.image_processing_qt import detect_jpeg_quality

        state = self.callbacks.get('state') or _state_module.state
        panel = self._toolbar._compression_panel

        if not (0 <= self.current_idx < len(state.images_data)):
            return
        entry = state.images_data[self.current_idx]
        if not is_compressible_entry(entry) or not entry.get('bytes'):
            return

        value = state.compression_value_by_history_index.get(state.tool_value_key(self.current_idx))
        if value is None:
            value = detect_jpeg_quality(entry['bytes']) or 100
        panel.set_value_silent(value)
