"""
modules/qt/choice_panel_qt.py — Choix en cours d'un panneau à boutons radio de
la visionneuse (profondeur de couleur, effets, mode d'image).

Un clic sur un radio n'écrit rien dans la page : il retient un choix, montré à
droite par la comparaison avant / après (viewer_compare_qt.py), que le bouton
« Appliquer » applique. « Restaurer l'original » est un choix comme les autres.

Sans choix en cours, le radio coché et grisé est celui de l'état actuel de la
page (locked_key) : le choisir ne changerait rien.
"""

# Choix « Restaurer l'original »
RESTORE = "restore"

# Réglage d'essai de RESTORE : les octets à montrer tels quels (_CompareWorker)
ORIGINAL_BYTES = "original_bytes"


class ChoicePanelMixin:
    """Hérité par le panneau, qui a déjà _viewer, _restore_radio (hors groupe)
    et _group (QButtonGroup exclusif)."""

    def _init_choices(self, radios: dict):
        self._radios = radios
        self.choice = None        # clé choisie, RESTORE ou None
        self.locked_key = None    # état actuel de la page
        self._restore_radio.toggled.connect(
            lambda checked: self._on_choice_toggled(RESTORE, checked))
        for key, radio in radios.items():
            radio.toggled.connect(lambda checked, k=key: self._on_choice_toggled(k, checked))

    def set_page_choices(self, can_restore: bool, locked_key, keep_choice: bool,
                         blocked_keys=frozenset()):
        """État de la page affichée, sans lancer d'essai. keep_choice : un choix
        attend « Appliquer », il s'essaie aussi sur cette page.

        Un radio bloqué par le format reste actif pour Qt (setEnabled) : grisé
        par Qt, il ne recevrait plus la souris, et son info-bulle ne dirait pas
        pourquoi (BlockableRadioButton refuse lui-même le clic)."""
        self.locked_key = locked_key
        if not keep_choice:
            self.choice = None
        self._restore_radio.setEnabled(can_restore)
        for key, radio in self._radios.items():
            radio.setEnabled(key in blocked_keys or key != locked_key)
        self._show_choice()

    def _show_choice(self):
        """Coche le choix en cours, ou à défaut l'état actuel de la page.

        Les signaux sont bloqués sur chaque radio : les bloquer sur le
        QButtonGroup ne retient pas leurs toggled. Le groupe cesse un instant
        d'être exclusif : il refuserait sinon de n'avoir aucun radio coché."""
        shown = self.locked_key if self.choice is None else self.choice
        radios = {RESTORE: self._restore_radio, **self._radios}
        for radio in radios.values():
            radio.blockSignals(True)
        self._group.setExclusive(False)
        for key, radio in radios.items():
            radio.setChecked(key == shown)
        self._group.setExclusive(True)
        for radio in radios.values():
            radio.blockSignals(False)

    def _on_choice_toggled(self, key: str, checked: bool):
        if checked:
            self.choice = key
        elif key == RESTORE and self.choice == RESTORE:
            self.choice = None    # second clic sur un radio hors groupe
        else:
            return
        self._show_choice()
        self._viewer._compare_setting_changed()

    def choice_settings(self, setting: str, original_bytes):
        """Réglages à essayer, None si le choix ne change rien à la page.
        original_bytes : octets que « Restaurer l'original » rétablirait, None
        s'il n'est pas possible."""
        if self.choice is None or self.choice == self.locked_key:
            return None
        if self.choice == RESTORE:
            return None if original_bytes is None else {ORIGINAL_BYTES: original_bytes}
        return {setting: self.choice}


def restorable_bytes(state, originals: dict, tool: str, index: int):
    """Octets que « Restaurer l'original » de cet outil rétablirait sur la page
    de position index, None s'il n'est pas possible (restore_is_available)."""
    if not 0 <= index < len(state.images_data):
        return None
    page_key = state.page_key(index)
    if not state.restore_is_available(originals, tool, page_key,
                                      state.images_data[index].get("bytes")):
        return None
    return originals[page_key]
