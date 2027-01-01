"""
modules/qt/color_depth_tool_qt.py — Outil "profondeur de couleur"
(color_depth) de la barre d'outils flottante de la visionneuse principale
(image_viewer_qt.py).

Profondeur de couleur, effets et mode d'image forment un trio de fonctions
apparentées (voir effects_tool_qt.py, image_mode_tool_qt.py) : un groupe de
QRadioButton, sans overlay ni geste souris. Le choix en cours est géré par
ChoicePanelMixin (choice_panel_qt.py) :

  - Un clic sur un radio n'écrit rien : le résultat s'essaie à droite de la
    comparaison avant / après (viewer_compare_qt.py). Seul « Appliquer »
    modifie la page (perform_color_depth), en une étape d'historique.
  - Le radio de la profondeur actuelle de la page est coché et grisé tant
    qu'aucun autre choix n'est en cours : elle ne changerait rien.
  - « Restaurer l'original » s'essaie et s'applique de même. Il ramène la page
    à son état d'avant le premier passage de l'outil, même après plusieurs
    (32→24→8 bits), et ne se propose que si cet original existe.
  - Phrase d'info en italique sous les radios (couleur de texte du thème,
    jamais de couleur vive — CLAUDE.md "détails de style annexes"), TOUJOURS
    visible, ex. "Cette page est actuellement en 24 bits." : sans elle, un
    radio grisé n'explique pas pourquoi. Couvre TOUS les modes PIL
    rencontrables, pas seulement les 4 profondeurs de ce panneau — un mode
    sans radio équivalent (LA, CMYK) est quand même annoncé, avec son nom de
    mode PIL brut plutôt qu'un nombre de bits, et ne grise alors aucun radio
    de profondeur (voir _PIL_MODE_LABEL_KEYS vs _PIL_TO_DEPTH plus bas).

L'original est un snapshot par page (state.color_depth_original_bytes_by_page,
clé = state.page_key(current_idx), jeton qui suit la page, jamais sa position).
Il n'est pas dérivé de l'historique : il survit au changement de page, à
Annuler/Refaire et à la fermeture de la visionneuse, et n'est retiré qu'une fois
restauré (ou à la fermeture du fichier). "Restaurer l'original" n'est actif que
si la page n'a pas changé depuis le dernier passage de l'outil
(AppState.restore_is_available) : il effacerait ce changement.

Pas de bi-mode, icône fixe (BTN_Color_Depth.png), pas de grisage de l'icône
selon le format : ce sont les profondeurs incompatibles avec lui qui sont
bloquées une à une (_BLOCKED_DEPTH_KEYS_BY_EXT).
"""

import io

from PySide6.QtWidgets import QWidget, QLabel, QHBoxLayout, QVBoxLayout, QRadioButton, QButtonGroup
from PySide6.QtCore import Qt

from modules.qt.localization import _
from modules.qt.state import get_current_theme
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.choice_panel_qt import RESTORE, ChoicePanelMixin, restorable_bytes
from modules.qt.clone_tool_qt import floating_options_panel_style, BlockableRadioButton

# Correspondance mode PIL -> clé depth (skill adjust-color-depth). Ne couvre QUE les 4 modes
# ayant un radio de profondeur équivalent dans ce panneau (RGBA/RGB/L/P/'1') ;
# ne pilote QUE le grisage du radio correspondant, pas la phrase d'info
# ci-dessous (voir _PIL_MODE_LABEL_KEYS, qui couvre tous les modes PIL,
# y compris LA/CMYK qui n'ont pas d'équivalent parmi les 4 profondeurs).
_PIL_TO_DEPTH = {'RGBA': '32', 'RGB': '24', 'L': '8', 'P': '8', '1': '1'}

_DEPTH_KEYS = ('32', '24', '8', '1')
_DEPTH_LABEL_KEYS = {
    '32': 'dialogs.adjustments.depth_32bit',
    '24': 'dialogs.adjustments.depth_24bit',
    '8':  'dialogs.adjustments.depth_8bit',
    '1':  'dialogs.adjustments.depth_1bit',
}

# Profondeurs bloquées par extension d'origine : le format ne change jamais
# silencieusement à la sauvegarde, un choix incompatible reste impossible à
# sélectionner plutôt que dégradé après coup. Le libellé affiché dans le
# tooltip est dérivé de l'extension réelle du fichier (.jpg -> "JPG"), pas
# stocké ici — un fichier .jpg reste "JPG" à l'écran, jamais "JPEG".
_BLOCKED_DEPTH_KEYS_BY_EXT = {
    '.jpg':   {'32', '1'},
    '.jpeg':  {'32', '1'},
    '.jfif':  {'32', '1'},
    '.pjpeg': {'32', '1'},
    '.pjp':   {'32', '1'},
    # GIF ne stocke que des images à palette : 24 bits ressort en 8 bits
    # (P), 1 bit en niveaux de gris (L).
    '.gif':   {'32', '24', '1'},
    # WebP ne stocke que RGB/RGBA : 8 bits (P) et 1 bit ressortent en 24 bits.
    '.webp':  {'8', '1'},
    # AVIF : 8 bits (P) ressort en RGB(A), 1 bit en niveaux de gris (L).
    '.avif':  {'8', '1'},
}

# Libellé de la phrase d'info ("Cette page est actuellement en ...") pour
# TOUT mode PIL rencontrable (pas seulement les 4 profondeurs) : un mode
# sans radio équivalent (LA, CMYK) doit être affiché quand même, avec son nom
# de mode PIL brut plutôt qu'un nombre de bits, et ne grise alors aucun radio
# de profondeur (déjà le comportement de _PIL_TO_DEPTH ci-dessus, qui ne
# couvre pas ces modes). Réutilise les clés de traduction existantes
# (dialogs.adjustments.image_mode_*, skill adjust-image-mode) plutôt que
# d'en retraduire des neuves dans les 46 langues.
_PIL_MODE_LABEL_KEYS = {
    'RGB':  'dialogs.adjustments.image_mode_rgb',
    'RGBA': 'dialogs.adjustments.image_mode_rgba',
    'L':    'dialogs.adjustments.image_mode_l',
    'LA':   'dialogs.adjustments.image_mode_la',
    'CMYK': 'dialogs.adjustments.image_mode_cmyk',
    '1':    'dialogs.adjustments.image_mode_1',
    'P':    'dialogs.adjustments.image_mode_p',
}


# ─────────────────────────────────────────────────────────────────────────────
# Panneau flottant des radios de profondeur de couleur
# ─────────────────────────────────────────────────────────────────────────────

class _ColorDepthOptionsPanel(ChoicePanelMixin, QWidget):
    """Panneau flottant avec les 5 radios (Restaurer l'original + 4
    profondeurs), affiché sous la barre d'outils uniquement quand l'outil
    "color_depth" est actif — même principe que _RemoveColorsOptionsPanel
    (jamais inséré dans le layout de ImageViewer, indépendant du timer
    d'auto-masquage de la barre). Choix en cours : ChoicePanelMixin."""

    def __init__(self, viewer: "ImageViewer"):
        super().__init__(viewer._canvas)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setMouseTracking(True)
        self._viewer = viewer
        # Mode PIL réel de la page courante, mémorisé pour retraduire la
        # phrase d'info (_update_info_label) sans redemander l'info à
        # l'appelant — mis à jour uniquement par sync_to_page_state.
        self._current_pil_mode: str | None = None
        # Idem pour le tooltip des radios bloqués par format (retranslate()
        # n'a pas accès aux paramètres de sync_to_page_state).
        self._blocked_keys: set[str] = set()
        self._blocked_format_label: str = ""

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 4, 8, 4)
        outer.setSpacing(2)

        # 2 lignes de radios : les 5 libellés complets ("32 bits (RGBA -
        # couleurs + transparence)" etc.) rendraient une seule ligne bien
        # trop large — même principe de panneau multi-lignes que
        # _LevelsOptionsPanel (seul autre panneau de cette barre à en avoir
        # plusieurs), chaque ligne son propre QHBoxLayout empilé dans le
        # QVBoxLayout englobant. Répartition : ligne 1 = Restaurer l'original
        # + 32 bits + 24 bits, ligne 2 = 8 bits + 1 bit — pas de découpage
        # "logique" particulier au-delà d'équilibrer visuellement les 2
        # lignes. Lignes centrées via un stretch de chaque côté (même
        # principe que _LevelsOptionsPanel.pip_row) : sans ça, les 2 lignes
        # de longueurs différentes resteraient alignées à gauche,
        # visuellement décalées l'une par rapport à l'autre.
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

        # "Restaurer l'original" n'appartient PAS au même QButtonGroup que les
        # 4 profondeurs (setChecked(False)/setExclusive(False) temporaires ne
        # feraient que masquer le problème sans l'empêcher structurellement)
        # : ce n'est pas un choix
        # de PROFONDEUR parmi d'autres. setAutoExclusive(False) dès la
        # création : jamais ajouté à self._group, jamais coché
        # automatiquement par Qt au premier addButton() d'un groupe exclusif
        # vide. Son état coché est géré par ChoicePanelMixin._show_choice.
        self._restore_radio = QRadioButton()
        self._restore_radio.setAutoExclusive(False)
        self._restore_radio.setEnabled(False)
        row1.addWidget(self._restore_radio)

        self._group = QButtonGroup(self)
        self._group.setExclusive(True)

        self._depth_radios: dict[str, BlockableRadioButton] = {}
        _ROW_FOR_KEY = {'32': row1, '24': row1, '8': row2, '1': row2}
        for key in _DEPTH_KEYS:
            radio = BlockableRadioButton()
            _ROW_FOR_KEY[key].addWidget(radio)
            self._group.addButton(radio)
            self._depth_radios[key] = radio
        self._init_choices(self._depth_radios)
        row1.addStretch(1)
        row2.addStretch(1)

        # viewer._toolbar n'existe pas encore ici (ce panneau est construit
        # DEPUIS le constructeur de _ViewerToolbar) — le tracking se fait au
        # premier sync_to_page_state(), une fois la toolbar assignée.
        self._tooltip_tracked = False

        # Phrase d'info TOUJOURS visible : sans elle, un radio grisé
        # n'explique pas pourquoi — italique, couleur de texte du thème
        # (CLAUDE.md "détails de style
        # annexes", jamais de couleur vive pour une info non bloquante).
        self._info_label = QLabel()
        self._info_label.setTextFormat(Qt.PlainText)
        self._info_label.setAlignment(Qt.AlignCenter)
        outer.addWidget(self._info_label)

        self.hide()

    def _apply_theme(self):
        theme = get_current_theme()
        self.setStyleSheet(floating_options_panel_style(theme, "_ColorDepthOptionsPanel"))
        # Indicateur ::indicator EXPLICITE obligatoire ici (piège déjà
        # documenté skill viewers/_CloneOptionsPanel et shapes_tool_qt.py) :
        # sur un panneau WA_StyledBackground, un style QRadioButton qui ne
        # pose que color/background laisse l'indicateur natif (la puce ronde)
        # totalement invisible — d'où des boutons radio invisibles sans ce
        # style explicite. Accent bleu (comme le reste de la
        # barre) pour l'état coché, gris atténué pour l'état désactivé (radio
        # déjà verrouillé après commit, ou "Restaurer l'original" avant tout
        # changement) — cohérent avec les autres accents de cette barre
        # (voir _RemoveColorsOptionsPanel::_apply_theme, accent = "#4a90d9").
        # Piège purement visuel, indépendant de l'état logique (isChecked()) :
        # QRadioButton::indicator:disabled qui remplirait l'indicateur avec
        # background: theme['separator'] même quand le radio n'est PAS coché
        # — un cercle rempli d'une couleur pleine (même grise/neutre) se lit
        # visuellement comme "coché" quel que soit l'état logique réel, d'où
        # une illusion de "Restaurer l'original" coché dès l'ouverture alors
        # qu'il ne l'est jamais. Fix : l'état désactivé-non-coché ne change
        # QUE la bordure (plus fine/grisée) et reste creux (background:
        # theme['bg'], identique à l'état activé-non-coché) — seul :checked
        # (avec ou sans :disabled) remplit l'indicateur d'une couleur pleine.
        accent = "#4a90d9"
        radio_style = (
            f"QRadioButton {{ color: {theme['text']}; background: transparent; spacing: 6px; }} "
            f"QRadioButton:disabled {{ color: {theme['separator']}; }} "
            f"QRadioButton[blocked=\"true\"] {{ color: {theme['separator']}; }} "
            f"QRadioButton::indicator {{ width: 14px; height: 14px; border-radius: 8px; "
            f"border: 1px solid {theme['text']}; background: {theme['bg']}; }} "
            f"QRadioButton::indicator:checked {{ background: {accent}; "
            f"border: 1px solid {theme['text']}; }} "
            f"QRadioButton::indicator:disabled {{ border: 1px solid {theme['separator']}; "
            f"background: {theme['bg']}; }} "
            f"QRadioButton[blocked=\"true\"]::indicator {{ border: 1px solid {theme['separator']}; "
            f"background: {theme['bg']}; }} "
            f"QRadioButton::indicator:checked:disabled, "
            f"QRadioButton[blocked=\"true\"]::indicator:checked {{ background: {accent}; "
            f"border: 1px solid {theme['separator']}; }}"
        )
        self._restore_radio.setStyleSheet(radio_style)
        for radio in self._depth_radios.values():
            radio.setStyleSheet(radio_style)
        self._info_label.setStyleSheet(f"color: {theme['text']}; background: transparent;")

    def retranslate(self):
        font = _get_current_font(11)
        self._restore_radio.setText(_("viewer.color_depth_panel_restore"))
        self._restore_radio.setFont(font)
        for key, radio in self._depth_radios.items():
            radio.setText(_(_DEPTH_LABEL_KEYS[key]))
            radio.setFont(font)
        italic_font = _get_current_font(10)
        italic_font.setItalic(True)
        self._info_label.setFont(italic_font)
        self._update_info_label()
        self._update_blocked_tooltips()

    def _update_info_label(self):
        """Reconstruit le texte de la phrase d'info à partir du mode PIL
        mémorisé — appelée par retranslate() (changement de langue/police) et
        par sync_to_page_state() (changement de page/mode réel)."""
        mode = self._current_pil_mode
        label_key = _PIL_MODE_LABEL_KEYS.get(mode) if mode else None
        if label_key:
            mode_text = _(label_key)
            self._info_label.setText(_("viewer.color_depth_panel_current_format", format=mode_text))
        else:
            self._info_label.setText("")

    def _update_blocked_tooltips(self):
        """Reconstruit le tooltip des radios bloqués par format à partir de
        self._blocked_keys/_blocked_format_label mémorisés — appelée par
        retranslate() (changement de langue) et par sync_to_page_state()."""
        overlay_tip = self._viewer._toolbar._overlay_tip
        if not self._tooltip_tracked:
            for radio in self._depth_radios.values():
                overlay_tip.track(radio, "")
            self._tooltip_tracked = True

        blocked_tip = (
            f'<table style="max-width:360px;white-space:normal;">'
            f'<tr><td>{_("viewer.color_depth_panel_blocked_format", format=self._blocked_format_label)}</td></tr>'
            f'</table>'
        )
        for key, radio in self._depth_radios.items():
            overlay_tip.set_tracked_html(blocked_tip if key in self._blocked_keys else "", radio)

    # ── Visibilité ────────────────────────────────────────────────────────────

    def set_visible_for_tool(self, tool_id: str | None):
        if tool_id == "color_depth":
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
                            pil_mode: str | None, blocked_keys: set[str] = frozenset(),
                            blocked_format_label: str = "", keep_choice: bool = False):
        """Positionne les 5 radios sur l'état de la page courante, sans lancer
        d'essai : has_original_saved pilote l'activation de "Restaurer
        l'original", locked_key est la profondeur actuelle, pil_mode pilote la
        phrase d'info, blocked_keys grise en plus les profondeurs incompatibles
        avec le format d'origine (blocked_format_label = nom de ce format, pour
        le tooltip), keep_choice garde le choix en attente
        (ChoicePanelMixin.set_page_choices).

        BlockableRadioButton.blocked rejette le clic dans mousePressEvent, la
        property Qt "blocked" pilote le style visuel (_apply_theme)."""
        for key, radio in self._depth_radios.items():
            blocked = key in blocked_keys
            radio.blocked = blocked
            radio.setCursor(Qt.ArrowCursor if blocked else Qt.PointingHandCursor)
            radio.setProperty("blocked", blocked)
            radio.style().unpolish(radio)
            radio.style().polish(radio)
        self.set_page_choices(has_original_saved, locked_key, keep_choice, blocked_keys)
        self._current_pil_mode = pil_mode
        self._update_info_label()

        self._blocked_keys = set(blocked_keys)
        self._blocked_format_label = blocked_format_label
        self._update_blocked_tooltips()


# ─────────────────────────────────────────────────────────────────────────────
# Mixin canvas — état de l'outil (hérité par _ViewerCanvas)
# ─────────────────────────────────────────────────────────────────────────────

class ColorDepthCanvasMixin:
    """Hérité par _ViewerCanvas (image_viewer_qt.py) en plus de QLabel : ajoute
    l'état minimal de l'outil "color_depth" au canvas de la visionneuse, sans
    que son code vive dans image_viewer_qt.py.

    Volontairement vide : ni overlay dessiné sur le canvas, ni geste souris à
    intercepter (les radios du panneau flottant suffisent)."""

    def _init_color_depth_state(self):
        pass


# ─────────────────────────────────────────────────────────────────────────────
# Mixin viewer — choix à essayer + commit dans l'historique du panneau (hérité par ImageViewer)
# ─────────────────────────────────────────────────────────────────────────────

class ColorDepthViewerMixin:
    """Hérité par ImageViewer (image_viewer_qt.py) en plus de QDialog : ajoute
    la logique de l'outil "color_depth" au viewer, sans que son code vive
    dans image_viewer_qt.py. Suppose que l'hôte a déjà self._canvas
    (_ViewerCanvas), self.callbacks, self.current_idx, self._toolbar (avec
    _color_depth_panel), et la comparaison avant / après (CompareViewerMixin)."""

    def _color_depth_original(self):
        """Octets que « Restaurer l'original » rétablirait, ou None."""
        from modules.qt import state as _state_module
        state = self.callbacks.get('state') or _state_module.state
        return restorable_bytes(state, state.color_depth_original_bytes_by_page,
                                "color_depth", self.current_idx)

    def _color_depth_settings(self):
        """Réglages à essayer (viewer_compare_qt.py), None si rien ne change."""
        return self._toolbar._color_depth_panel.choice_settings(
            "color_depth", self._color_depth_original())

    def _color_depth_refusal(self, entry):
        return self._format_refusal(entry, self._toolbar._color_depth_panel.choice,
                                    _BLOCKED_DEPTH_KEYS_BY_EXT,
                                    "viewer.color_depth_panel_blocked_format")

    def _apply_color_depth(self):
        """Bouton « Appliquer »."""
        choice = self._toolbar._color_depth_panel.choice
        if choice == RESTORE:
            return self.perform_restore_color_depth()
        return self.perform_color_depth(choice)

    def perform_color_depth(self, key: str, skip_history: bool = False):
        """Applique une profondeur à la page (bouton « Appliquer », ou lecture
        de macro) et rend vrai si c'est fait. Pattern du skill
        apply-image-operation, par apply_image_adjustments(), qui reçoit
        skip_history.

        Avant ce commit, si aucun snapshot "avant premier changement" n'existe
        encore pour CETTE page (state.color_depth_original_bytes_by_page),
        on le capture maintenant — c'est ce que "Restaurer l'original"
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
            state.keep_tool_original(state.color_depth_original_bytes_by_page, "color_depth",
                                     page_key, entry['bytes'])

            apply_image_adjustments([entry], {'color_depth': key}, callbacks=self.callbacks,
                                     skip_history=skip_history, raise_errors=True)
            state.remember_tool_result("color_depth", page_key, entry['bytes'])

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
            self._sync_color_depth_panel()
            self._macro_record_step(
                "color_depth", {"key": key},
                "macro.step_color_depth", {"key": key},
            )
            return True

        except Exception as e:
            # Lecture de macro (skip_history) : l'échec est compté dans le
            # rapport final, pas de fenêtre d'erreur par page.
            if not skip_history:
                dlg = MsgDialog(self._center_parent, "messages.errors.color_depth_failed.title",
                                "messages.errors.color_depth_failed.message",
                                message_kwargs={"error": str(e)})
                dlg.show_nonmodal()
            return False

    def perform_restore_color_depth(self, skip_history: bool = False, _skip_macro_capture: bool = False):
        """"Restaurer l'original", une fois appliqué : restaure entry['bytes']
        au snapshot capturé avant le tout premier changement de profondeur de
        cette page — un NOUVEAU commit (ajoute une entrée undo/redo, ne dépile
        pas l'historique), pas un undo. Retire ensuite l'entrée du dict pour
        cette page : le prochain passage de l'outil capturera un nouveau
        snapshot.

        skip_history : propagé à apply_image_adjustments(). _skip_macro_capture
        (réservé au lecteur de macro) : le snapshot color_depth_original_
        bytes_by_page n'est valable que pour la page d'enregistrement — à la
        lecture, la restauration est gérée autrement par
        run_macro_on_entries, donc cette méthode ne doit pas re-capturer
        d'étape dans ce cas."""
        from modules.qt import state as _state_module
        from modules.qt.dialogs_qt import MsgDialog

        state = self.callbacks.get('state') or _state_module.state
        canvas = self.callbacks.get("canvas")

        page_key = state.page_key(self.current_idx)
        original_bytes = state.color_depth_original_bytes_by_page.get(page_key)
        if original_bytes is None:
            return False

        try:
            entry = state.images_data[self.current_idx]
            if not state.restore_is_available(state.color_depth_original_bytes_by_page, "color_depth",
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

            del state.color_depth_original_bytes_by_page[page_key]
            state.forget_tool_result("color_depth", page_key)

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
            if not _skip_macro_capture:
                self._macro_record_step(
                    "restore_color_depth", {},
                    "macro.step_restore_color_depth", {},
                )
            self._sync_color_depth_panel()
            return True

        except Exception as e:
            # Lecture de macro (skip_history) : l'échec est compté dans le
            # rapport final, pas de fenêtre d'erreur par page.
            if not skip_history:
                dlg = MsgDialog(self._center_parent, "messages.errors.color_depth_failed.title",
                                "messages.errors.color_depth_failed.message",
                                message_kwargs={"error": str(e)})
                dlg.show_nonmodal()
            return False

    def _sync_color_depth_panel(self):
        """Resynchronise les 5 radios sur l'état de la page COURANTE — appelé
        au changement de page, à la sélection de l'outil, après chaque commit/
        restauration, et après un undo/redo externe (Ctrl+Z ne vide PAS le
        snapshot, voir docstring de module). Un choix qui attend « Appliquer »
        est gardé, et s'essaie sur la page où l'on arrive.

        locked_key (quel radio de profondeur apparaît coché+grisé) et
        pil_mode (mode PIL brut, pour la phrase d'info) sont tous deux
        retrouvés depuis le mode PIL RÉEL de l'image affichée (pas mémorisés
        séparément) : après un commit ou un undo/redo, c'est toujours le mode
        PIL courant qui fait foi de ce qui est "déjà appliqué"."""
        from modules.qt import state as _state_module
        state = self.callbacks.get('state') or _state_module.state
        panel = self._toolbar._color_depth_panel

        pil_mode = None
        locked_key = None
        blocked_keys: set[str] = set()
        blocked_format_label = ""
        if 0 <= self.current_idx < len(state.images_data):
            entry = state.images_data[self.current_idx]
            if entry.get('bytes'):
                try:
                    from PIL import Image
                    img = Image.open(io.BytesIO(entry['bytes']))
                    pil_mode = img.mode
                    locked_key = _PIL_TO_DEPTH.get(img.mode)
                except Exception:
                    pil_mode = None
                    locked_key = None
            ext = entry.get('extension', '')
            blocked = _BLOCKED_DEPTH_KEYS_BY_EXT.get(ext.lower())
            if blocked:
                blocked_keys = blocked
                blocked_format_label = ext.lstrip('.').upper()

        panel.sync_to_page_state(self._color_depth_original() is not None, locked_key, pil_mode,
                                  blocked_keys, blocked_format_label,
                                  keep_choice=self._compare_keeps_setting("color_depth"))
