"""
modules/qt/image_mode_tool_qt.py — Outil "mode d'image" (image_mode) de la
barre d'outils flottante de la visionneuse principale (image_viewer_qt.py).

Même modèle que la profondeur de couleur (color_depth_tool_qt.py) : un groupe de
QRadioButton dont le choix (ChoicePanelMixin, choice_panel_qt.py) s'essaie dans
la comparaison avant / après et n'est appliqué que par « Appliquer »
(perform_image_mode). Le radio du mode PIL actuel de la page est coché et grisé
tant qu'aucun autre choix n'est en cours : pas de radio « Ne pas modifier », il
ferait double emploi. « Restaurer l'original » s'essaie et s'applique de même :
il ramène la page à son état d'avant le premier changement de mode, même après
plusieurs.

L'original est un snapshot par page (state.image_mode_original_bytes_by_page,
clé = state.page_key(current_idx), jeton qui suit la page, jamais sa position).
Il survit au changement de page, à Annuler/Refaire et à la fermeture de la
visionneuse, et n'est retiré qu'une fois restauré (ou à la fermeture du fichier).

Interaction avec la profondeur de couleur (skill adjust-color-depth) : le
bloc "Mode d'image" de apply_adjustments() (image_processing_qt.py)
s'exécute toujours AVANT celui de la profondeur de couleur — si les deux
outils sont utilisés sur la même page dans la visionneuse, la profondeur de
couleur garde le dernier mot sur le mode PIL final.

Pas de bi-mode, icône fixe (BTN_Image_Mode.png), pas de grisage de l'icône selon
le format : ce sont les modes incompatibles avec lui qui sont bloqués un à un
(_BLOCKED_MODE_KEYS_BY_EXT).
"""

import io

from PySide6.QtWidgets import QWidget, QLabel, QHBoxLayout, QVBoxLayout, QRadioButton, QButtonGroup
from PySide6.QtCore import Qt

from modules.qt.localization import _
from modules.qt.state import get_current_theme
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.choice_panel_qt import RESTORE, ChoicePanelMixin, restorable_bytes
from modules.qt.clone_tool_qt import floating_options_panel_style, BlockableRadioButton

# Correspondance mode PIL -> clé image_mode (skill adjust-image-mode). Ne couvre QUE les 7 modes
# ayant un radio équivalent dans ce panneau ; pilote UNIQUEMENT le grisage du
# radio correspondant (pas de phrase d'info séparée ici, contrairement à
# color_depth : les 7 radios couvrent déjà tous les modes PIL rencontrables
# dans ce contexte, il n'y a pas de mode "sans équivalent" à annoncer à part).
_PIL_TO_MODE = {'RGB': 'RGB', 'RGBA': 'RGBA', 'L': 'L', 'LA': 'LA',
                 'CMYK': 'CMYK', '1': 'BW1', 'P': 'P'}

_MODE_KEYS = ('RGB', 'RGBA', 'L', 'LA', 'CMYK', 'BW1', 'P')
_MODE_LABEL_KEYS = {
    'RGB':  'dialogs.adjustments.image_mode_rgb',
    'RGBA': 'dialogs.adjustments.image_mode_rgba',
    'L':    'dialogs.adjustments.image_mode_l',
    'LA':   'dialogs.adjustments.image_mode_la',
    'CMYK': 'dialogs.adjustments.image_mode_cmyk',
    'BW1':  'dialogs.adjustments.image_mode_1',
    'P':    'dialogs.adjustments.image_mode_p',
}

# Modes bloqués par extension d'origine : le format ne change jamais
# silencieusement à la sauvegarde, un choix incompatible reste impossible à
# sélectionner plutôt que dégradé après coup. Le libellé affiché dans le
# tooltip est dérivé de l'extension réelle du fichier (.jpg -> "JPG"), pas
# stocké ici — un fichier .jpg reste "JPG" à l'écran, jamais "JPEG".
_BLOCKED_MODE_KEYS_BY_EXT = {
    '.jpg':   {'RGBA', 'LA', 'P', 'BW1'},
    '.jpeg':  {'RGBA', 'LA', 'P', 'BW1'},
    '.jfif':  {'RGBA', 'LA', 'P', 'BW1'},
    '.pjpeg': {'RGBA', 'LA', 'P', 'BW1'},
    '.pjp':   {'RGBA', 'LA', 'P', 'BW1'},
    # GIF ne stocke que des images à palette : RGB/L/1 bit ressortent en P
    # (ou L) à la relecture.
    '.gif':   {'RGB', 'RGBA', 'L', 'LA', 'CMYK', 'BW1'},
    # BMP : transparence gardée en RGBA (entries.encode_page écrit un BMP qui
    # la déclare, relu en RGBA) ; LA ressort en RGBA et CMYK en RGB
    # (pas d'écriture BMP de ces modes).
    '.bmp':   {'LA', 'CMYK'},
    # Pillow ne sait pas écrire de PNG CMYK (erreur à l'enregistrement).
    '.png':   {'CMYK'},
    # WebP ne stocke que RGB/RGBA : les autres modes ressortent en RGB.
    '.webp':  {'L', 'LA', 'CMYK', 'BW1', 'P'},
    # AVIF stocke RGB/RGBA/L : LA et P ressortent en RGBA, CMYK en RGB,
    # 1 bit en L.
    '.avif':  {'LA', 'CMYK', 'BW1', 'P'},
    # ICO : LA et CMYK convertis en RGBA/RGB par save_image_to_bytes.
    '.ico':   {'LA', 'CMYK'},
}


# ─────────────────────────────────────────────────────────────────────────────
# Panneau flottant des radios de mode d'image
# ─────────────────────────────────────────────────────────────────────────────

class _ImageModeOptionsPanel(ChoicePanelMixin, QWidget):
    """Panneau flottant avec les 8 radios (Restaurer l'original + les 7
    modes), affiché sous la barre d'outils uniquement quand l'outil
    "image_mode" est actif — même principe que _ColorDepthOptionsPanel
    (jamais inséré dans le layout de ImageViewer, indépendant du timer
    d'auto-masquage de la barre). Choix en cours : ChoicePanelMixin."""

    def __init__(self, viewer: "ImageViewer"):
        super().__init__(viewer._canvas)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMouseTracking(True)
        self._viewer = viewer
        # Mémorisés pour retraduire le tooltip des radios bloqués par format
        # (retranslate() n'a pas accès aux paramètres de sync_to_page_state).
        self._blocked_keys: set[str] = set()
        self._blocked_format_label: str = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 4, 8, 4)
        outer.setSpacing(2)

        # 3 lignes de radios (7 modes aux libellés assez longs, ex. "RGBA
        # (couleurs + transparence)" — même raison que _ColorDepthOptionsPanel
        # : une seule ligne serait bien trop large).
        # Répartition : ligne 1 = Restaurer l'original + RGB + RGBA, ligne 2 =
        # L + LA + CMYK, ligne 3 = 1 bit + P — pas de découpage "logique"
        # particulier au-delà d'équilibrer visuellement les 3 lignes. Chaque
        # ligne centrée via un stretch de chaque côté (même principe que
        # _ColorDepthOptionsPanel/_LevelsOptionsPanel).
        row1 = QHBoxLayout()
        row1.setContentsMargins(0, 0, 0, 0)
        row1.setSpacing(10)
        outer.addLayout(row1)
        row1.addStretch(1)

        row2 = QHBoxLayout()
        row2.setContentsMargins(0, 0, 0, 0)
        row2.setSpacing(10)
        outer.addLayout(row2)
        row2.addStretch(1)

        row3 = QHBoxLayout()
        row3.setContentsMargins(0, 0, 0, 0)
        row3.setSpacing(10)
        outer.addLayout(row3)
        row3.addStretch(1)

        # "Restaurer l'original" n'appartient PAS au même QButtonGroup que les
        # 7 modes — même raison et même fix que _ColorDepthOptionsPanel
        # (skill adjust-color-depth) : setAutoExclusive(False) permanent,
        # jamais ajouté à self._group, pour éviter que Qt ne le coche
        # automatiquement au premier addButton() d'un groupe exclusif vide.
        self._restore_radio = QRadioButton()
        self._restore_radio.setAutoExclusive(False)
        self._restore_radio.setEnabled(False)
        row1.addWidget(self._restore_radio)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        self._mode_radios: dict[str, BlockableRadioButton] = {}
        _ROW_FOR_KEY = {'RGB': row1, 'RGBA': row1,
                        'L': row2, 'LA': row2, 'CMYK': row2,
                        'BW1': row3, 'P': row3}
        for key in _MODE_KEYS:
            radio = BlockableRadioButton()
            _ROW_FOR_KEY[key].addWidget(radio)
            self._group.addButton(radio)
            self._mode_radios[key] = radio
        self._init_choices(self._mode_radios)
        row1.addStretch(1)
        row2.addStretch(1)
        row3.addStretch(1)

        # viewer._toolbar n'existe pas encore ici (ce panneau est construit
        # DEPUIS le constructeur de _ViewerToolbar) — le tracking se fait au
        # premier sync_to_page_state(), une fois la toolbar assignée.
        self._tooltip_tracked = False

        self.hide()

    def _apply_theme(self):
        theme = get_current_theme()
        self.setStyleSheet(floating_options_panel_style(theme, "_ImageModeOptionsPanel"))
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
            f"QRadioButton:disabled, QRadioButton[blocked=\"true\"] {{ color: {theme['separator']}; }} "
            f"QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; "
            f"border: 1px solid {theme['text']}; background: {theme['bg']}; }} "
            f"QRadioButton::indicator:checked {{ background: {accent}; "
            f"border: 1px solid {theme['text']}; }} "
            f"QRadioButton::indicator:disabled, QRadioButton[blocked=\"true\"]::indicator {{ "
            f"border: 1px solid {theme['separator']}; background: {theme['bg']}; }} "
            f"QRadioButton::indicator:checked:disabled, "
            f"QRadioButton[blocked=\"true\"]::indicator:checked {{ background: {accent}; "
            f"border: 1px solid {theme['separator']}; }}"
        )
        self._restore_radio.setStyleSheet(radio_style)
        for radio in self._mode_radios.values():
            radio.setStyleSheet(radio_style)

    def retranslate(self):
        font = _get_current_font(11)
        self._restore_radio.setText(_("viewer.image_mode_panel_restore"))
        self._restore_radio.setFont(font)
        for key, radio in self._mode_radios.items():
            radio.setText(_(_MODE_LABEL_KEYS[key]))
            radio.setFont(font)
        self._update_blocked_tooltips()

    def _update_blocked_tooltips(self):
        """Reconstruit le tooltip des radios bloqués par format à partir de
        self._blocked_keys/_blocked_format_label mémorisés — appelée par
        retranslate() (changement de langue) et par sync_to_page_state()."""
        overlay_tip = self._viewer._toolbar._overlay_tip
        if not self._tooltip_tracked:
            for radio in self._mode_radios.values():
                overlay_tip.track(radio, "")
            self._tooltip_tracked = True

        blocked_tip = (
            f'<table style="max-width:360px;white-space:normal;">'
            f'<tr><td>{_("viewer.image_mode_panel_blocked_format", format=self._blocked_format_label)}</td></tr>'
            f'</table>'
        )
        for key, radio in self._mode_radios.items():
            overlay_tip.set_tracked_html(blocked_tip if key in self._blocked_keys else "", radio)

    # ── Visibilité ────────────────────────────────────────────────────────────

    def set_visible_for_tool(self, tool_id: str | None):
        if tool_id == "image_mode":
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

    # ── Réglage ──────────────────────────────────────────────────────────────

    def sync_to_page_state(self, has_original_saved: bool, locked_key: str | None,
                            blocked_keys: set[str] = frozenset(),
                            blocked_format_label: str = "", keep_choice: bool = False):
        """Positionne les 8 radios sur l'état de la page courante, sans lancer
        d'essai : has_original_saved pilote "Restaurer l'original", locked_key
        est le mode actuel, blocked_keys grise en plus les modes incompatibles
        avec le format d'origine (blocked_format_label = nom de ce format, pour
        le tooltip), keep_choice garde le choix en attente
        (ChoicePanelMixin.set_page_choices).

        BlockableRadioButton.blocked rejette le clic dans mousePressEvent, la
        property Qt "blocked" pilote le style visuel (_apply_theme)."""
        for key, radio in self._mode_radios.items():
            blocked = key in blocked_keys
            radio.blocked = blocked
            radio.setCursor(Qt.ArrowCursor if blocked else Qt.PointingHandCursor)
            radio.setProperty("blocked", blocked)
            radio.style().unpolish(radio)
            radio.style().polish(radio)
        self.set_page_choices(has_original_saved, locked_key, keep_choice, blocked_keys)

        self._blocked_keys = set(blocked_keys)
        self._blocked_format_label = blocked_format_label
        self._update_blocked_tooltips()


# ─────────────────────────────────────────────────────────────────────────────
# Mixin canvas — état de l'outil (hérité par _ViewerCanvas)
# ─────────────────────────────────────────────────────────────────────────────

class ImageModeCanvasMixin:
    """Hérité par _ViewerCanvas (image_viewer_qt.py) en plus de QLabel : ajoute
    l'état minimal de l'outil "image_mode" au canvas de la visionneuse, sans
    que son code vive dans image_viewer_qt.py.

    Volontairement vide : comme color_depth/effects, cet outil n'a aucun
    overlay dessiné sur le canvas, aucun geste souris à intercepter (les
    radios du panneau flottant suffisent)."""

    def _init_image_mode_state(self):
        pass


# ─────────────────────────────────────────────────────────────────────────────
# Mixin viewer — choix à essayer + commit dans l'historique du panneau (hérité par ImageViewer)
# ─────────────────────────────────────────────────────────────────────────────

class ImageModeViewerMixin:
    """Hérité par ImageViewer (image_viewer_qt.py) en plus de QDialog : ajoute
    la logique de l'outil "image_mode" au viewer, sans que son code vive dans
    image_viewer_qt.py. Suppose que l'hôte a déjà self._canvas
    (_ViewerCanvas), self.callbacks, self.current_idx, self._toolbar (avec
    _image_mode_panel), et la comparaison avant / après (CompareViewerMixin)."""

    def _image_mode_original(self):
        """Octets que « Restaurer l'original » rétablirait, ou None."""
        from modules.qt import state as _state_module
        state = self.callbacks.get('state') or _state_module.state
        return restorable_bytes(state, state.image_mode_original_bytes_by_page,
                                "image_mode", self.current_idx)

    def _image_mode_settings(self):
        """Réglages à essayer (viewer_compare_qt.py), None si rien ne change."""
        return self._toolbar._image_mode_panel.choice_settings(
            "image_mode", self._image_mode_original())

    def _image_mode_refusal(self, entry):
        return self._format_refusal(entry, self._toolbar._image_mode_panel.choice,
                                    _BLOCKED_MODE_KEYS_BY_EXT,
                                    "viewer.image_mode_panel_blocked_format")

    def _apply_image_mode(self):
        """Bouton « Appliquer »."""
        choice = self._toolbar._image_mode_panel.choice
        if choice == RESTORE:
            return self.perform_restore_image_mode()
        return self.perform_image_mode(choice)

    def perform_image_mode(self, key: str, skip_history: bool = False):
        """Applique un mode à la page (bouton « Appliquer », ou lecture de
        macro) et rend vrai si c'est fait. Pattern du skill
        apply-image-operation, par apply_image_adjustments(), qui reçoit
        skip_history.

        Avant ce commit, si aucun snapshot "avant premier changement" n'existe
        encore pour CETTE page (state.image_mode_original_bytes_by_page), on
        le capture maintenant — c'est ce que "Restaurer l'original"
        restaurera plus tard, quel que soit le nombre de passages de l'outil
        entre-temps (voir docstring de module)."""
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
            state.keep_tool_original(state.image_mode_original_bytes_by_page, "image_mode",
                                     page_key, entry['bytes'])

            apply_image_adjustments([entry], {'image_mode': key}, callbacks=self.callbacks,
                                     skip_history=skip_history, raise_errors=True)
            state.remember_tool_result("image_mode", page_key, entry['bytes'])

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
            self._sync_image_mode_panel()
            self._macro_record_step(
                "image_mode", {"key": key},
                "macro.step_image_mode", {"key": key},
            )
            return True

        except Exception as e:
            # Lecture de macro (skip_history) : l'échec est compté dans le
            # rapport final, pas de fenêtre d'erreur par page.
            if not skip_history:
                dlg = MsgDialog(self._center_parent, "messages.errors.image_mode_failed.title",
                                "messages.errors.image_mode_failed.message",
                                message_kwargs={"error": str(e)})
                dlg.show_nonmodal()
            return False

    def perform_restore_image_mode(self, skip_history: bool = False, _skip_macro_capture: bool = False):
        """"Restaurer l'original", une fois appliqué : restaure entry['bytes']
        au snapshot capturé avant le tout premier changement de mode de cette
        page — un NOUVEAU commit (ajoute une entrée undo/redo, ne dépile pas
        l'historique), pas un undo. Retire ensuite l'entrée du dict pour cette
        page : le prochain passage de l'outil capturera un nouveau snapshot.

        skip_history/_skip_macro_capture : voir
        ColorDepthViewerMixin.perform_restore_color_depth (même contrat)."""
        from modules.qt import state as _state_module
        from modules.qt.dialogs_qt import MsgDialog

        state = self.callbacks.get('state') or _state_module.state
        canvas = self.callbacks.get("canvas")

        page_key = state.page_key(self.current_idx)
        original_bytes = state.image_mode_original_bytes_by_page.get(page_key)
        if original_bytes is None:
            return False

        try:
            entry = state.images_data[self.current_idx]
            if not state.restore_is_available(state.image_mode_original_bytes_by_page, "image_mode",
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

            del state.image_mode_original_bytes_by_page[page_key]
            state.forget_tool_result("image_mode", page_key)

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
            self._sync_image_mode_panel()
            if not _skip_macro_capture:
                self._macro_record_step(
                    "restore_image_mode", {},
                    "macro.step_restore_image_mode", {},
                )
            return True

        except Exception as e:
            # Lecture de macro (skip_history) : l'échec est compté dans le
            # rapport final, pas de fenêtre d'erreur par page.
            if not skip_history:
                dlg = MsgDialog(self._center_parent, "messages.errors.image_mode_failed.title",
                                "messages.errors.image_mode_failed.message",
                                message_kwargs={"error": str(e)})
                dlg.show_nonmodal()
            return False

    def _sync_image_mode_panel(self):
        """Resynchronise les 8 radios sur l'état de la page COURANTE — appelé
        au changement de page, à la sélection de l'outil, après chaque
        commit/restauration, et après un undo/redo externe (Ctrl+Z ne vide
        PAS le snapshot, voir docstring de module). Un choix qui attend
        « Appliquer » est gardé, et s'essaie sur la page où l'on arrive.

        locked_key (quel radio de mode apparaît coché+grisé) est retrouvé
        depuis le mode PIL RÉEL de l'image affichée (pas mémorisé
        séparément), exactement comme color_depth — après un commit ou un
        undo/redo, c'est toujours le mode PIL courant qui fait foi de ce qui
        est "déjà appliqué"."""
        from modules.qt import state as _state_module
        state = self.callbacks.get('state') or _state_module.state
        panel = self._toolbar._image_mode_panel

        locked_key = None
        blocked_keys: set[str] = set()
        blocked_format_label = ""
        if 0 <= self.current_idx < len(state.images_data):
            entry = state.images_data[self.current_idx]
            if entry.get('bytes'):
                try:
                    from PIL import Image
                    img = Image.open(io.BytesIO(entry['bytes']))
                    locked_key = _PIL_TO_MODE.get(img.mode)
                except Exception:
                    pass  # repli : aucun mode marqué comme mode actuel
            ext = entry.get('extension', '')
            blocked = _BLOCKED_MODE_KEYS_BY_EXT.get(ext.lower())
            if blocked:
                blocked_keys = blocked
                blocked_format_label = ext.lstrip('.').upper()

        panel.sync_to_page_state(self._image_mode_original() is not None, locked_key,
                                 blocked_keys, blocked_format_label,
                                 keep_choice=self._compare_keeps_setting("image_mode"))
