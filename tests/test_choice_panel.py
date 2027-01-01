"""Choix en cours des outils à boutons radio de la visionneuse
(choice_panel_qt.py) : profondeur de couleur, effets, mode d'image.

Vérifié :
- un clic ne fait que retenir un choix et demander un essai ;
- sans choix, l'état actuel de la page est coché et grisé ;
- un choix en attente est gardé au changement de page, sinon oublié ;
- « Restaurer l'original » s'essaie avec les octets qu'il rétablirait, et n'est
  possible que si la page est celle que l'outil a produite.

Le module n'importe pas Qt : les radios sont simulés.
"""
import types

import pytest

from modules.qt.choice_panel_qt import (
    ORIGINAL_BYTES, RESTORE, ChoicePanelMixin, restorable_bytes)
from modules.qt.state import AppState


class Radio:
    def __init__(self, group=None):
        self.checked, self.enabled, self.blocked_signals = False, True, False
        self.group, self.slots = group, []
        self.toggled = types.SimpleNamespace(connect=self.slots.append)

    def blockSignals(self, blocked):
        self.blocked_signals = blocked

    def setEnabled(self, enabled):
        self.enabled = enabled

    def setChecked(self, checked):
        if checked == self.checked:
            return
        # Un groupe exclusif refuse de n'avoir aucun radio coché
        if not checked and self.group is not None and self.group.exclusive:
            return
        self.checked = checked
        if not self.blocked_signals:
            for slot in self.slots:
                slot(checked)

    def click(self):
        """Clic de l'utilisateur : le groupe décoche les autres."""
        if self.group is None:
            self.setChecked(not self.checked)
            return
        for other in self.group.radios:
            if other is not self and other.checked:
                other.checked = False
                for slot in other.slots:
                    slot(False)
        self.setChecked(True)


class Group:
    def __init__(self):
        self.exclusive, self.radios = True, []

    def setExclusive(self, exclusive):
        self.exclusive = exclusive


class Panel(ChoicePanelMixin):
    def __init__(self):
        self.trials = 0
        self._viewer = types.SimpleNamespace(_compare_setting_changed=self._tried)
        self._restore_radio = Radio()
        self._group = Group()
        radios = {key: Radio(self._group) for key in ("a", "b", "c")}
        self._group.radios = list(radios.values())
        self._init_choices(radios)

    def _tried(self):
        self.trials += 1

    def checked(self):
        radios = {RESTORE: self._restore_radio, **self._radios}
        return [key for key, radio in radios.items() if radio.checked]


@pytest.fixture
def panel():
    p = Panel()
    p.set_page_choices(True, "a", keep_choice=False)
    return p


def test_the_current_state_of_the_page_is_checked_and_greyed(panel):
    assert panel.checked() == ["a"] and panel.trials == 0
    assert [radio.enabled for radio in panel._radios.values()] == [False, True, True]
    assert panel.choice_settings("effect", b"original") is None


def test_a_page_without_a_known_state_has_nothing_checked(panel):
    panel.set_page_choices(False, None, keep_choice=False)
    assert panel.checked() == [] and panel.trials == 0
    assert not panel._restore_radio.enabled


def test_a_click_only_asks_for_a_trial(panel):
    panel._radios["b"].click()
    assert panel.checked() == ["b"] and panel.trials == 1
    assert panel.choice_settings("effect", None) == {"effect": "b"}
    panel._radios["c"].click()
    assert panel.checked() == ["c"] and panel.trials == 2


def test_restore_is_a_choice_like_the_others(panel):
    panel._radios["b"].click()
    panel._restore_radio.click()
    assert panel.checked() == [RESTORE] and panel.trials == 2
    assert panel.choice_settings("effect", b"original") == {ORIGINAL_BYTES: b"original"}
    assert panel.choice_settings("effect", None) is None
    panel._radios["b"].click()
    assert panel.checked() == ["b"]


def test_a_second_click_on_restore_gives_it_up(panel):
    panel._restore_radio.click()
    panel._restore_radio.click()
    assert panel.choice is None and panel.checked() == ["a"] and panel.trials == 2


def test_a_pending_choice_follows_the_page(panel):
    panel._radios["b"].click()
    panel.set_page_choices(False, "c", keep_choice=True)
    assert panel.checked() == ["b"] and panel.choice_settings("effect", None) == {"effect": "b"}
    # Page déjà dans cet état : rien à appliquer
    panel.set_page_choices(False, "b", keep_choice=True)
    assert panel.checked() == ["b"] and panel.choice_settings("effect", None) is None
    panel.set_page_choices(False, "c", keep_choice=False)
    assert panel.choice is None and panel.checked() == ["c"] and panel.trials == 1


def test_a_choice_blocked_by_the_format_keeps_its_tooltip(panel):
    panel.set_page_choices(False, "a", keep_choice=False, blocked_keys={"a", "b"})
    assert all(radio.enabled for radio in panel._radios.values())


def test_the_original_is_offered_only_on_the_page_the_tool_produced():
    state = AppState()
    entry = {"orig_name": "1.png", "bytes": b"original"}
    state.images_data = [entry]
    originals = state.effect_original_bytes_by_page
    key = state.page_key(0)
    assert restorable_bytes(state, originals, "effect", 0) is None
    state.keep_tool_original(originals, "effect", key, entry["bytes"])
    entry["bytes"] = b"sepia"
    state.remember_tool_result("effect", key, entry["bytes"])
    assert restorable_bytes(state, originals, "effect", 0) == b"original"
    entry["bytes"] = b"tournee"
    assert restorable_bytes(state, originals, "effect", 0) is None
    assert restorable_bytes(state, originals, "effect", 5) is None
