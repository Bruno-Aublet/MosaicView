"""
modules/qt/page_multiples_qt.py — Affichage des questions sur les pages aux
dimensions inhabituelles (page_multiples.PagesCase).

PagesCaseView : zone défilante, commune à la fenêtre de redimensionnement
(resize_dialog_qt.OutlierDialog) et au lot « Redimensionner les pages des
BD » (batch_page_size_qt). Chaque réponse est aussitôt rangée dans le PagesCase :
la zone peut montrer une autre BD, puis revenir à la première.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QFrame, QHBoxLayout, QLabel, QRadioButton,
                               QScrollArea, QVBoxLayout, QWidget)

from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.localization import _
from modules.qt.page_multiples import WIDTH


def thumb_pixmap(thumb):
    """QPixmap d'une vignette (octets RVB, largeur, hauteur) de
    page_dimensions.page_thumbnail ; None sans vignette."""
    if not thumb:
        return None
    data, width, height = thumb
    return QPixmap.fromImage(
        QImage(data, width, height, width * 3, QImage.Format_RGB888).copy())


class PagesCaseView(QScrollArea):
    """Questions d'un PagesCase : doubles pages ou pages au format paysage, puis
    une carte par page inhabituelle. changed : émis à chaque réponse. La fenêtre
    qui la contient appelle retranslate() dans sa propre retraduction."""

    changed = Signal()

    _THUMB_WIDTH = 160

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self._case = None
        self._wide_texts = []    # fonctions () -> None qui posent texte et police
        self._page_texts = []
        self._pages_box = None

    def show_case(self, case):
        """Affiche les questions de `case`, avec ses réponses courantes."""
        self._case = case
        self._wide_texts = []
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        if case.wide:
            layout.addWidget(self._wide_card())
        self._pages_box = QWidget()
        pages = QVBoxLayout(self._pages_box)
        pages.setContentsMargins(0, 0, 0, 0)
        pages.setSpacing(6)
        layout.addWidget(self._pages_box)
        layout.addStretch()
        self._build_page_cards()
        self.setWidget(content)     # l'ancien contenu est détruit par Qt

    def retranslate(self):
        for put_text in self._wide_texts + self._page_texts:
            put_text()

    # ── Construction ─────────────────────────────────────────────────────────

    def _card(self, thumb):
        """(cadre, layout de ses textes), vignette de la page à droite."""
        frame = QFrame()
        frame.setFrameShape(QFrame.StyledPanel)
        frame.setLineWidth(1)
        row = QHBoxLayout(frame)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(8)
        left = QVBoxLayout()
        left.setSpacing(2)
        row.addLayout(left, stretch=1)
        pixmap = thumb_pixmap(thumb)
        if pixmap is not None:
            picture = QLabel()
            picture.setPixmap(pixmap)
            picture.setAlignment(Qt.AlignCenter)
            picture.setFixedWidth(self._THUMB_WIDTH)
            row.addWidget(picture)
        return frame, left

    @staticmethod
    def _add_text(layout, texts, text_fn, size=9, bold=False):
        """Label dont le texte vient de text_fn() -> str, rejouée à chaque
        changement de langue."""
        label = QLabel()
        # Nom de membre d'archive : texte brut, jamais interprété en HTML
        # (une balise <img> ferait contacter un serveur à l'affichage)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)

        def put_text():
            label.setText(text_fn())
            label.setFont(_get_current_font(size, bold=bold))
        texts.append(put_text)
        put_text()

    @staticmethod
    def _add_radio(layout, group, texts, text_fn, checked, on_checked):
        """Choix d'un groupe ; on_checked() quand l'utilisateur le coche."""
        radio = QRadioButton()
        radio.setChecked(checked)
        group.addButton(radio)
        layout.addWidget(radio)

        def put_text():
            radio.setText(text_fn())
            radio.setFont(_get_current_font(9))
        texts.append(put_text)
        put_text()
        radio.toggled.connect(lambda on: on_checked() if on else None)

    def _wide_card(self):
        """Question posée une fois pour toute la BD : ses pages les plus
        courantes sont plus larges que hautes."""
        case = self._case
        key = case.typical_page()
        frame, left = self._card(case.thumbs.get(key))
        self._add_text(left, self._wide_texts, lambda: _("dialogs.outliers.wide_question"), 10)
        group = QButtonGroup(frame)
        width, target = case.sizes[key][WIDTH], case.targets[WIDTH]

        def text(label_key, new_width):
            if case.shrink_only and new_width >= width:
                return f"{_(label_key)} ({_('dialogs.outliers.keep')} {width}px)"
            return f"{_(label_key)} ({width} → {new_width}px)"

        for doubles, label_key in ((True, "dialogs.outliers.wide_double"),
                                   (False, "dialogs.outliers.wide_single")):
            self._add_radio(
                left, group, self._wide_texts,
                lambda k=label_key, n=target * (2 if doubles else 1): text(k, n),
                case.doubles == doubles, lambda d=doubles: self._on_wide_answer(d))
        left.addStretch()
        return frame

    def _build_page_cards(self):
        """Une carte par page inhabituelle, selon la réponse courante sur les
        doubles pages."""
        case = self._case
        self._page_texts = []
        for key, questions in case.questions().items():
            frame, left = self._card(case.thumbs.get(key))
            name = case.names[key]
            self._add_text(left, self._page_texts, lambda n=name: f"• {n}", 10, bold=True)
            for question in questions:
                self._add_question(frame, left, key, question)
            left.addStretch()
            self._pages_box.layout().addWidget(frame)

    def _add_question(self, frame, layout, key, question):
        """Choix du nombre de pages, pour une dimension d'une page."""
        case, current, axis = self._case, question.current, question.axis
        label_key = "dialogs.outliers." + ("width" if axis == WIDTH else "height")
        self._add_text(layout, self._page_texts, lambda: (
            f"    {_(label_key)}: {current}px ({_('dialogs.outliers.unusual')})"))
        group = QButtonGroup(frame)
        answer = case.answer(key, axis)
        for multiple in question.options + [0]:
            if multiple:
                def text(m=multiple):
                    return f"×{m} ({current} → {question.target * m}px)"
            else:
                def text():
                    return (f"{_('dialogs.outliers.skip')} "
                            f"({_('dialogs.outliers.keep')} {current}px)")
            self._add_radio(layout, group, self._page_texts, text, answer == multiple,
                            lambda m=multiple: self._on_page_answer(key, axis, m))

    # ── Réponses ─────────────────────────────────────────────────────────────

    def _on_wide_answer(self, doubles):
        """Les pages inhabituelles ne sont plus les mêmes : cartes refaites."""
        self._case.doubles = doubles
        layout = self._pages_box.layout()
        while layout.count():
            card = layout.takeAt(0).widget()
            card.hide()
            card.deleteLater()
        self._build_page_cards()
        self.changed.emit()

    def _on_page_answer(self, key, axis, multiple):
        self._case.give(key, axis, multiple)
        self.changed.emit()
