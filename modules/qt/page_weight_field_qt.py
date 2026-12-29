"""
modules/qt/page_weight_field_qt.py — Champ « poids maximum par page » : un
nombre et son unité (Ko ou Mo). Commun à « Convertir ou compresser »
(conversion_dialogs_qt) et au lot « Réduire le poids des pages des BD »
(batch_page_weight_qt).
"""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget, QHBoxLayout, QComboBox, QDoubleSpinBox
from PySide6.QtGui import QValidator

from modules.qt.localization import _
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.target_size import parse_weight
from modules.qt.utils import decimal_separator, decimal_text

# Unités du poids visé : (clé de traduction, octets, pas des flèches du champ,
# plus petite et plus grande valeur). Tout poids est permis : les bornes, exigées
# par le champ, sont purement techniques (environ 1 Ko, et 1 To).
_WEIGHT_UNITS = (
    ("units.kb", 1024,      10.0, 1.0,   1024.0 ** 3),
    ("units.mb", 1024 ** 2, 0.1,  0.001, 1024.0 ** 2),
)


class _WeightSpin(QDoubleSpinBox):
    """Poids d'une page, dans l'unité choisie à côté, écrit avec le séparateur décimal de la langue de
    l'application (Qt prendrait celui de Windows) ; virgule et point acceptés
    à la saisie."""

    def textFromValue(self, value):
        text = decimal_text(value, self.decimals(), decimal_separator())
        return text.rstrip("0").rstrip(",.")

    def valueFromText(self, text):
        value = parse_weight(text)
        return self.value() if value is None else value

    def validate(self, text, pos):
        if not text.strip():
            return QValidator.Intermediate
        value = parse_weight(text)
        if value is None:
            return QValidator.Invalid
        if not self.minimum() <= value <= self.maximum():
            # Saisie en cours (« 0, » avant « 0,1 ») ; un poids nul laissé tel
            # quel reprend la valeur précédente
            return QValidator.Intermediate
        return QValidator.Acceptable


class PageWeightField(QWidget):
    """Poids d'une page : nombre et unité, 1 Mo au départ. La fenêtre qui le
    contient appelle retranslate(theme) dans sa propre retraduction. changed :
    émis quand le poids change (pas quand il est seulement écrit dans une autre
    unité)."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._spin = _WeightSpin()
        self._spin.setDecimals(3)
        self._spin.setFixedWidth(90)
        layout.addWidget(self._spin)
        self._unit = QComboBox()
        self._unit.addItems([""] * len(_WEIGHT_UNITS))
        self._unit.setCurrentIndex(1)
        layout.addWidget(self._unit)
        # Poids en octets, gardé à part du nombre affiché : celui-ci est arrondi,
        # et changer d'unité puis revenir donnerait un autre poids
        self._weight = 1024 * 1024
        self._on_unit_changed()
        self._spin.valueChanged.connect(self._on_weight_changed)
        self._spin.valueChanged.connect(lambda _value: self.changed.emit())
        self._unit.currentIndexChanged.connect(self._on_unit_changed)

    def weight(self):
        """Poids choisi, en octets, saisie en cours comprise."""
        self._spin.interpretText()
        return round(self._weight)

    def copy_from(self, other):
        """Prend le poids et l'unité d'un autre champ."""
        self._unit.blockSignals(True)
        self._unit.setCurrentIndex(other._unit.currentIndex())
        self._unit.blockSignals(False)
        self._weight = other.weight()
        self._on_unit_changed()

    def _on_weight_changed(self, value):
        self._weight = value * _WEIGHT_UNITS[self._unit.currentIndex()][1]

    def _on_unit_changed(self, *_args):
        """Même poids, écrit dans la nouvelle unité."""
        _key, unit_bytes, step, low, high = _WEIGHT_UNITS[self._unit.currentIndex()]
        self._spin.blockSignals(True)
        self._spin.setRange(low, high)
        self._spin.setSingleStep(step)
        self._spin.setValue(self._weight / unit_bytes)
        self._spin.blockSignals(False)

    def retranslate(self, theme):
        """Textes, police et couleurs."""
        font = _get_current_font(10)
        disabled_color = theme.get("disabled", "#aaaaaa")
        self._spin.setFont(font)
        self._spin.setStyleSheet(
            f"QDoubleSpinBox {{ background: {theme['entry_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 2px 4px; }} "
            f"QDoubleSpinBox:disabled {{ color: {disabled_color}; }} "
            f"QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 16px; }}")
        # Séparateur décimal de la nouvelle langue
        self._spin.setValue(self._spin.value())
        for i, unit in enumerate(_WEIGHT_UNITS):
            self._unit.setItemText(i, _(unit[0], size="").strip())
        self._unit.setFont(font)
        self._unit.view().setFont(font)
        self._unit.setStyleSheet(
            f"QComboBox {{ background: {theme['entry_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 2px 6px; }} "
            f"QComboBox:disabled {{ color: {disabled_color}; }} "
            f"QComboBox QAbstractItemView {{ background: {theme['entry_bg']}; "
            f"color: {theme['text']}; }}")
