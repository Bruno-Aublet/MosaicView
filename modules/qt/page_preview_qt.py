"""
modules/qt/page_preview_qt.py — Fenêtre « Aperçu de la compression » : une page
avant et après, côte à côte, au poids maximum ou à la qualité choisis. Les deux
réglages sont montrés ensemble pour « Convertir ou compresser » (DocumentSetting).

Ouverte par le bouton « Aperçu » du lot « Réduire le poids des pages des BD »
(preview_comics), du lot « Nettoyer et alléger les BD » (preview_cleaning) et de
« Convertir ou compresser » (preview_document). Les pages
et leur compression viennent de page_preview ; rien n'est écrit sur le disque.
La fenêtre se ferme avec celle qui l'a ouverte.
"""

import os
import queue
import threading

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout,
                               QLabel, QPushButton, QRadioButton, QSizePolicy, QVBoxLayout, QWidget)

from modules.qt.app_window_qt import AppWindowMixin
from modules.qt.entries import open_checked_image, oriented
from modules.qt.error_log import log_if_unexpected
from modules.qt.font_manager_qt import get_current_font as _get_current_font
from modules.qt.gesture_hint_qt import GestureHint
from modules.qt.localization import _
from modules.qt.page_preview import (FAILED, LIGHT, NOT_COMPRESSED, SMALL, TAG, TOO_HEAVY,
                                     UNCHANGED, UNUSUAL, CleanedPages, ComicPages, DocumentPages,
                                     PageQuality, PreviewError, PreviewStopped, size_change_text)
from modules.qt.page_weight_field_qt import PageWeightField
from modules.qt.state import get_current_theme
from modules.qt.temp_files import exception_text
from modules.qt.utils import FocusSlider, format_file_size, park_qthread, wrap_to_width
from modules.qt.viewer_zoom import MAX_ZOOM, MIN_ZOOM, ZOOM_STEP, zoomed_start

# Attente après une modification du réglage : pas de compression à chaque chiffre
# saisi, ni à chaque cran du curseur
_SETTING_DELAY_MS = 500

_OUTCOME_KEYS = {
    LIGHT: "dialogs.page_preview.light",
    NOT_COMPRESSED: "dialogs.page_preview.not_compressed",
    TOO_HEAVY: "dialogs.page_preview.too_heavy",
    UNCHANGED: "dialogs.page_preview.unchanged",
    SMALL: "dialogs.page_preview.small",
    TAG: "dialogs.page_preview.tag",
    UNUSUAL: "dialogs.page_preview.unusual",
}


class WeightSetting(PageWeightField):
    """Réglage « poids maximum par page » de l'aperçu."""

    def __init__(self, source):
        """source : champ de la fenêtre d'origine, dont le poids est repris."""
        super().__init__()
        self.copy_from(source)

    def value(self):
        return self.weight()

    @staticmethod
    def label():
        return _("dialogs.convert.mode_target_size")


class QualitySetting(QWidget):
    """Réglage « qualité » de l'aperçu : curseur de 1 à 100 et, en WebP, case
    « sans perte », qui rend le curseur sans effet."""

    changed = Signal()

    def __init__(self, quality, target_format):
        """quality : PageQuality de départ."""
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._label = QLabel()
        self._label.setTextFormat(Qt.PlainText)
        self._label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._label)
        self._slider = FocusSlider(Qt.Horizontal)
        self._slider.setRange(1, 100)
        self._slider.setValue(quality.quality)
        self._slider.setFixedWidth(400)
        layout.addWidget(self._slider, alignment=Qt.AlignCenter)
        self._lossless = None
        if target_format == "WEBP":
            self._lossless = QCheckBox()
            self._lossless.setChecked(quality.lossless)
            self._lossless.toggled.connect(self._on_lossless)
            layout.addWidget(self._lossless, alignment=Qt.AlignCenter)
        self._slider.valueChanged.connect(self._on_slider_moved)

    def value(self):
        return PageQuality(self._slider.value(),
                           self._lossless is not None and self._lossless.isChecked())

    def _on_slider_moved(self, _value):
        self._show_quality()
        self.changed.emit()

    def _on_lossless(self, _checked):
        self.retranslate(get_current_theme())   # case cochable : réglage actif
        self.changed.emit()

    def _show_quality(self):
        self._label.setText(_("dialogs.convert.quality_custom", value=self._slider.value()))

    def retranslate(self, theme):
        """Textes, police et couleurs."""
        from modules.qt.conversion_dialogs_qt import _checkbox_style, _slider_style
        font = _get_current_font(10)
        by_quality = not self.value().lossless
        self._slider.setEnabled(by_quality)
        self._slider.setStyleSheet(_slider_style(theme))
        self._show_quality()
        self._label.setFont(font)
        self._label.setStyleSheet(
            f"color: {theme['text'] if by_quality else theme['disabled']};")
        if self._lossless is not None:
            self._lossless.setText(_("dialogs.convert.lossless"))
            self._lossless.setFont(font)
            self._lossless.setStyleSheet(_checkbox_style(theme))


class DocumentSetting(QWidget):
    """Les deux réglages de « Convertir ou compresser », qualité et poids
    maximum, choisis par un bouton radio comme dans sa fenêtre : seul le
    réglage choisi est actif."""

    changed = Signal()

    def __init__(self, quality, target_format, weight_source, by_quality):
        """quality : PageQuality de départ ; weight_source : champ du poids de
        la fenêtre d'origine ; by_quality : mode choisi au départ."""
        super().__init__()
        self.quality = QualitySetting(quality, target_format)
        self.weight = WeightSetting(weight_source)
        self._quality_radio = QRadioButton()
        self._weight_radio = QRadioButton()
        self._modes = QButtonGroup(self)
        self._modes.addButton(self._quality_radio)
        self._modes.addButton(self._weight_radio)
        (self._quality_radio if by_quality else self._weight_radio).setChecked(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._quality_radio, alignment=Qt.AlignCenter)
        layout.addWidget(self.quality)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self._weight_radio)
        row.addWidget(self.weight)
        row.addStretch()
        layout.addLayout(row)
        self._quality_radio.toggled.connect(self._on_mode_chosen)
        self.quality.changed.connect(self.changed)
        self.weight.changed.connect(self.changed)

    def _on_mode_chosen(self, _checked):
        self.retranslate(get_current_theme())
        self.changed.emit()

    def value(self):
        return (self.quality if self._quality_radio.isChecked() else self.weight).value()

    @staticmethod
    def label():
        return ""   # chaque réglage porte son nom

    def retranslate(self, theme):
        """Textes, police et couleurs."""
        from modules.qt.conversion_dialogs_qt import _radio_style
        by_quality = self._quality_radio.isChecked()
        self.quality.setEnabled(by_quality)
        self.quality.retranslate(
            theme if by_quality else dict(theme, text=theme["disabled"]))
        self.weight.setEnabled(not by_quality)
        self.weight.retranslate(theme)
        for radio, key in ((self._quality_radio, "dialogs.convert.mode_quality"),
                           (self._weight_radio, "dialogs.convert.mode_target_size")):
            radio.setText(_(key))
            radio.setFont(_get_current_font(10, bold=True))
            radio.setStyleSheet(_radio_style(theme))


def _qimage(page_name, data):
    """(QImage, format) de la page, dans le sens d'affichage."""
    from modules.qt.mosaic_canvas import _pil_to_qimage
    try:
        with open_checked_image(data) as img:
            # Photo de téléphone avec une image annexe (MPO) : un JPEG. Lu avant
            # oriented : une image tournée n'a plus de format
            name = "JPEG" if img.format == "MPO" else img.format
            return _pil_to_qimage(oriented(img)), name
    except MemoryError:
        raise
    except Exception:
        raise PreviewError(lambda: _("messages.errors.conversion_failed.unreadable",
                                     name=page_name))


class _PreviewWorker(QThread):
    """Lit et compresse les pages demandées, l'une après l'autre. Une nouvelle
    demande abandonne la précédente. Chaque réponse porte le numéro de sa
    demande : la fenêtre ignore celles qui ne sont plus la dernière."""

    opened     = Signal(int, int, int)            # demande, nombre de pages, page montrée
    page_ready = Signal(int, object, object, str)  # demande, PreviewPage, QImage, format
    compressed = Signal(int, object, object, str)  # demande, PreviewResult, QImage | None, format
    failed     = Signal(int, object)               # demande, exception

    def __init__(self):
        super().__init__()
        self._cancelled = threading.Event()
        self._requests = queue.Queue()
        self._latest = 0

    def ask(self, make_source, index, setting, with_page):
        """make_source(should_stop) : la source de pages ; la même qu'à la
        demande précédente reste ouverte. index : page, None pour celle que la
        source propose. setting : poids ou PageQuality (page_preview).
        with_page : la fenêtre n'a pas encore cette page
        (page_ready). Rend le numéro de la demande."""
        self._latest += 1
        self._requests.put((self._latest, make_source, index, setting, with_page))
        return self._latest

    def stop(self):
        self._cancelled.set()

    def outdated(self):
        """Vrai si le travail en cours n'intéresse plus personne."""
        return self._cancelled.is_set() or not self._requests.empty()

    def run(self):
        source = opened_by = page = image = None
        count = first = 0
        name = ""
        try:
            while not self._cancelled.is_set():
                try:
                    request = self._requests.get(timeout=0.2)
                except queue.Empty:
                    continue
                if self.outdated():
                    continue
                number, make_source, index, setting, with_page = request
                try:
                    if make_source is not opened_by:
                        page = image = opened_by = None
                        if source is not None:
                            source.close()
                        source = make_source(self.outdated)
                        count, first = source.open()
                        opened_by = make_source
                    if index is None:
                        index = first
                    self.opened.emit(number, count, index)
                    if page is None or page.index != index:
                        page = image = None
                        loaded = source.read(index)
                        image, name = _qimage(loaded.name, loaded.data)
                        page = loaded
                    if with_page:
                        self.page_ready.emit(number, page, image, name)
                    result = source.compress(page, setting, self.outdated)
                    if self.outdated():     # recherche arrêtée en route
                        continue
                    after, after_name = (None, "") if result.data is None else _qimage(
                        page.name, result.data)
                    self.compressed.emit(number, result, after, after_name)
                    after = None
                except PreviewStopped:
                    continue
                except Exception as e:
                    log_if_unexpected(e)
                    self.failed.emit(number, e)
        finally:
            if source is not None:
                source.close()


class _LinkedView:
    """Agrandissement et position communs aux deux images : `zoom` vaut 1 pour
    la page entière, `center` est le point montré au milieu (0 à 1)."""

    def __init__(self):
        self.zoom = 1.0
        self.center = QPointF(0.5, 0.5)
        self.panes = []

    def reset(self):
        self.zoom = 1.0
        self.center = QPointF(0.5, 0.5)
        self.update()

    def update(self):
        for pane in self.panes:
            pane.update()


class _ImagePane(QWidget):
    """Une des deux images, avec les gestes de la visionneuse principale
    (ReadingGestures pour ceux qui regardent la fenêtre). Sans image, le volet
    peut porter un texte (page qui ne sera pas modifiée)."""

    page_turned = Signal(int)       # -1 : page précédente, 1 : page suivante
    double_clicked = Signal()

    def __init__(self, view):
        super().__init__()
        self._view = view
        view.panes.append(self)
        self._pixmap = None
        self._text_fn = None    # () -> str, texte affiché à la place de l'image
        self._scaled = None     # (échelle, pixmap réduit)
        self._drag = None
        self.setMinimumSize(200, 200)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_image(self, qimage):
        self._pixmap = QPixmap.fromImage(qimage) if qimage is not None else None
        self._text_fn = None
        self._scaled = None
        self.update()

    def set_text(self, text_fn):
        """Texte à la place de l'image, relu à chaque dessin (langue, police)."""
        self.set_image(None)
        self._text_fn = text_fn

    def _fit_scale(self):
        return min(self.width() / self._pixmap.width(), self.height() / self._pixmap.height())

    def _scale(self):
        return self._fit_scale() * self._view.zoom

    def _image_rect(self):
        """Place de l'image dans le volet."""
        scale = self._scale()
        w, h = self._pixmap.width() * scale, self._pixmap.height() * scale
        center = self._view.center
        return QRectF(self.width() / 2 - center.x() * w, self.height() / 2 - center.y() * h, w, h)

    def settle_new_page(self):
        """Après un changement de page, comme dans la visionneuse : le
        déplacement gardé ne décale pas une page qui tient dans le volet."""
        rect, center = self._image_rect(), self._view.center
        self._view.center = QPointF(0.5 if rect.width() <= self.width() else center.x(),
                                    0.5 if rect.height() <= self.height() else center.y())
        self._view.update()

    def paintEvent(self, _event):
        if self._pixmap is None:
            if self._text_fn is not None:
                painter = QPainter(self)
                painter.setFont(_get_current_font(15, bold=True))
                painter.setPen(QColor(get_current_theme()["text"]))
                painter.drawText(self.rect().adjusted(20, 20, -20, -20),
                                 Qt.AlignCenter | Qt.TextWordWrap, self._text_fn())
                painter.end()
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        rect = self._image_rect()
        scale = self._scale() * self.devicePixelRatioF()
        pixmap = self._pixmap
        if scale < 1:
            # Réduite une fois pour toutes à cette échelle : le lissage de
            # QPainter seul crénelle les traits d'une forte réduction
            if self._scaled is None or self._scaled[0] != scale:
                self._scaled = (scale, pixmap.scaled(
                    max(1, round(pixmap.width() * scale)), max(1, round(pixmap.height() * scale)),
                    Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
            pixmap = self._scaled[1]
        painter.drawPixmap(rect, pixmap, QRectF(pixmap.rect()))
        painter.end()

    def _zoom_to(self, zoom, pos):
        """Change l'agrandissement, le point sous `pos` restant en place."""
        fit = self._fit_scale()
        # Bornes de la visionneuse, la page entière restant toujours possible
        zoom = max(min(1.0, MIN_ZOOM / fit), min(zoom, max(1.0, MAX_ZOOM / fit)))
        rect = self._image_rect()

        def center(room, start, size, original, at):
            new_size = original * fit * zoom
            if new_size <= room:
                return 0.5
            return (room / 2 - zoomed_start(room, start, size, new_size, at)) / new_size

        self._view.center = QPointF(
            center(self.width(), rect.x(), rect.width(), self._pixmap.width(), pos.x()),
            center(self.height(), rect.y(), rect.height(), self._pixmap.height(), pos.y()))
        self._view.zoom = zoom
        self._view.update()

    def zoom_by(self, steps, pos=None):
        """Agrandit (steps > 0) ou réduit autour de `pos`, ou du centre."""
        if self._pixmap is not None:
            # Exposant borné : un geste très rapide peut annoncer un nombre de
            # crans énorme
            self._zoom_to(self._view.zoom * ZOOM_STEP ** max(-100.0, min(100.0, steps)),
                          pos or QPointF(self.rect().center()))

    def show_real_size(self):
        if self._pixmap is not None:
            self._zoom_to(1 / self.devicePixelRatioF() / self._fit_scale(),
                          QPointF(self.rect().center()))

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if delta and event.modifiers() & Qt.ControlModifier:
            self.zoom_by(delta / 120, event.position())
        elif delta:
            self.page_turned.emit(-1 if delta > 0 else 1)
        event.accept()

    def mousePressEvent(self, event):
        # Un réglage de la fenêtre rend le clavier : les flèches changent de page
        self.setFocus(Qt.MouseFocusReason)
        # Déplacement au bouton droit seulement, comme dans la visionneuse principale
        if self._pixmap is not None and event.button() == Qt.RightButton:
            self._drag = event.position()

    def mouseMoveEvent(self, event):
        if self._drag is None or self._pixmap is None:
            return
        self.setCursor(Qt.SizeAllCursor)
        moved = event.position() - self._drag
        self._drag = event.position()
        rect = self._image_rect()
        center = self._view.center
        self._view.center = QPointF(center.x() - moved.x() / rect.width(),
                                    center.y() - moved.y() / rect.height())
        self._view.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.RightButton:
            self._drag = None
            self.setCursor(Qt.ArrowCursor)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.double_clicked.emit()


class ReadingGestures:
    """Gestes et raccourcis de lecture de la visionneuse principale, pour une
    fenêtre qui montre des _ImagePane. À placer avant AppWindowMixin : Échap
    quitte d'abord le plein écran."""

    def _connect_gestures(self, view, turn_page):
        """view : _LinkedView des volets ; turn_page(-1 ou 1)."""
        for pane in view.panes:
            pane.page_turned.connect(turn_page)
            pane.double_clicked.connect(self._toggle_fullscreen)
        first = view.panes[0]
        for keys, action in ((Qt.Key_Left, lambda: turn_page(-1)),
                             (Qt.Key_Right, lambda: turn_page(1)),
                             (Qt.Key_F11, self._toggle_fullscreen),
                             ("Ctrl++", lambda: first.zoom_by(1)),
                             ("Ctrl+-", lambda: first.zoom_by(-1)),
                             ("Ctrl+0", view.reset),
                             ("Ctrl+1", first.show_real_size)):
            QShortcut(QKeySequence(keys), self).activated.connect(action)

    def _toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self.isFullScreen():
            self._toggle_fullscreen()
            return
        super().keyPressEvent(event)


class _PreviewDialog(ReadingGestures, AppWindowMixin, QDialog):
    """Page avant et après compression. choices : [(nom, source de pages)] ;
    la liste déroulante n'est là que pour plusieurs BD. field : WeightSetting ou
    DocumentSetting ; use(field) : reporte le réglage dans la fenêtre d'origine."""

    cleaning = None     # dimensions demandées au lot de nettoyage (preview_cleaning)

    def __init__(self, opener, choices, field, use):
        super().__init__(opener)
        self._setup_window()
        self.setWindowFlags(Qt.Window)      # agrandissable
        self.set_window_title("dialogs.page_preview.window_title")
        self._choices = choices
        self._use = use
        self._make_source = choices[0][1]
        self._index = None          # page montrée, None : celle que la source propose
        self._count = 0
        self._number = 0            # dernière demande faite au worker
        self._page = None           # PreviewPage affichée
        self._setting_changed = False   # réglage modifié depuis la dernière demande
        # Textes affichés : fonctions () -> str, rejouées par _retranslate
        self._status_fn = lambda: ""
        self._info_fns = [lambda: "", lambda: ""]
        self.resize(1050, 780)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(8)

        self._combo = self._comic_lbl = None
        if len(choices) > 1:
            self._combo = QComboBox()
            self._combo.addItems([name for name, _source in choices])
            # Un nom très long n'élargit pas la fenêtre
            self._combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            self._combo.currentIndexChanged.connect(self._on_comic_chosen)
            layout.addWidget(self._combo)
        else:
            self._comic_lbl = self._label(choices[0][0])
            layout.addWidget(self._comic_lbl)
        self._page_lbl = self._label()
        layout.addWidget(self._page_lbl)

        view = self._view = _LinkedView()
        row = QHBoxLayout()
        row.setSpacing(12)
        self._titles, self._frames, self._infos, self._panes = [], [], [], []
        for side in range(2):
            if side:
                self._line = QFrame()
                self._line.setFixedWidth(2)
                row.addWidget(self._line)
            column = QVBoxLayout()
            title, info, pane = self._label(), self._label(), _ImagePane(view)
            frame = QFrame()
            frame.setObjectName("previewFrame")
            inside = QVBoxLayout(frame)
            inside.setContentsMargins(2, 2, 2, 2)
            inside.addWidget(pane)
            column.addWidget(title)
            column.addWidget(frame, 1)
            column.addWidget(info)
            row.addLayout(column, 1)
            self._titles.append(title)
            self._frames.append(frame)
            self._infos.append(info)
            self._panes.append(pane)
        layout.addLayout(row, 1)

        self._status_lbl = self._label()
        self._status_lbl.setWordWrap(True)
        layout.addWidget(self._status_lbl)

        controls = QHBoxLayout()
        self._prev_btn = self._button(lambda: self._turn_page(-1))
        self._next_btn = self._button(lambda: self._turn_page(1))
        self._setting_lbl = self._label()
        self._field = field
        self._field.changed.connect(self._on_setting_changed)
        controls.addWidget(self._prev_btn)
        controls.addStretch()
        controls.addWidget(self._setting_lbl)
        controls.addWidget(self._field)
        controls.addStretch()
        controls.addWidget(self._next_btn)
        layout.addLayout(controls)

        buttons = QHBoxLayout()
        self._use_btn = self._button(self._use_setting)
        self._close_btn = self._button(self.close)
        buttons.addStretch()
        buttons.addWidget(self._use_btn)
        buttons.addWidget(self._close_btn)
        buttons.addStretch()
        layout.addLayout(buttons)
        self._gesture_hint = GestureHint()
        layout.addWidget(self._gesture_hint)
        self._connect_gestures(view, self._turn_page)
        # Sans cela, le premier réglage prendrait le clavier, donc les flèches
        self._panes[0].setFocus()

        self._setting_timer = QTimer(self)
        self._setting_timer.setSingleShot(True)
        self._setting_timer.setInterval(_SETTING_DELAY_MS)
        self._setting_timer.timeout.connect(self._ask)

        worker = self._worker = _PreviewWorker()
        worker.opened.connect(self._on_opened)
        worker.page_ready.connect(self._on_page_ready)
        worker.compressed.connect(self._on_compressed)
        worker.failed.connect(self._on_failed)
        # Fenêtre détruite sans closeEvent (parent détruit) : le thread s'arrête
        self.destroyed.connect(lambda *_args: _release(worker))
        opener.finished.connect(self.close)

        self._connect_language()
        self._update_buttons()
        worker.start()
        self._show_page(None)

    @staticmethod
    def _label(text=""):
        label = QLabel()
        label.setTextFormat(Qt.PlainText)
        label.setAlignment(Qt.AlignCenter)
        # Un nom très long est coupé au lieu d'élargir la fenêtre
        label.setMinimumWidth(1)
        label.setText(text)
        return label

    @staticmethod
    def _button(on_click):
        button = QPushButton()
        # Entrée dans le champ du réglage ne doit déclencher aucun bouton
        button.setAutoDefault(False)
        button.clicked.connect(lambda _checked=False: on_click())
        return button

    def event(self, event):
        # Flèches laissées au réglage qui a le clavier (curseur, poids, choix),
        # au lieu de changer de page
        if (event.type() == QEvent.ShortcutOverride and event.key() in (Qt.Key_Left, Qt.Key_Right)
                and self.focusWidget() is not None
                and self._field.isAncestorOf(self.focusWidget())):
            event.accept()
            return True
        return super().event(event)

    # ── demandes ──────────────────────────────────────────────────────────────

    def _ask(self):
        """Demande la page courante au réglage courant."""
        self._setting_timer.stop()
        self._setting_changed = False
        self._number = self._worker.ask(self._make_source, self._index, self._field.value(),
                                        self._page is None)
        if self._page is None:
            for pane in self._panes:
                pane.set_text(lambda: _("dialogs.page_preview.loading"))
            self._set_status(lambda: "")
        else:
            self._show_compressing()

    def _show_compressing(self):
        """Attente écrite dans le cadre « Après » lui-même : vide, il laisserait
        croire qu'il n'y a rien à voir."""
        # Le lot de nettoyage peut aussi redimensionner la page
        self._panes[1].set_text(lambda: _("dialogs.page_preview.computing" if self.cleaning
                                          else "dialogs.page_preview.compressing"))
        self._set_info(1, lambda: "")
        self._set_status(lambda: "")

    def _show_page(self, index):
        if index is not None and not 0 <= index < self._count:
            return
        self._index = index
        self._clear_page()
        self._ask()
        self._update_buttons()

    def _turn_page(self, step):
        """Page voisine, au même agrandissement et au même endroit."""
        if self._index is not None:     # None : pages pas encore ouvertes
            self._show_page(self._index + step)

    def _clear_page(self):
        self._page = None
        for side in range(2):
            self._panes[side].set_image(None)
            self._set_info(side, lambda: "")
        self._show_page_name()

    def show_pages(self, make_source):
        """Autres pages à montrer : BD choisie dans la liste, ou document modifié."""
        self._make_source = make_source
        self._count = 0
        self._view.reset()
        self._show_page(None)

    def _on_comic_chosen(self, i):
        self.show_pages(self._choices[i][1])

    def _on_setting_changed(self):
        self._setting_changed = True
        if self._page is not None:
            self._show_compressing()
        self._setting_timer.start()

    # ── réponses du worker ────────────────────────────────────────────────────

    def _on_opened(self, number, count, index):
        if number != self._number:
            return
        self._count, self._index = count, index
        self._update_buttons()

    def _on_page_ready(self, number, page, image, format_name):
        if number != self._number:
            return
        self._page = page
        self._panes[0].set_image(image)
        self._panes[0].settle_new_page()
        size = (image.width(), image.height())
        self._set_info(0, lambda: self._page_info(size, len(page.data), format_name))
        self._show_page_name()
        self._show_compressing()

    def _on_compressed(self, number, result, image, format_name):
        if number != self._number or self._setting_changed:
            return      # réponse à l'ancien réglage
        if result.outcome == FAILED:
            from modules.qt.conversion_dialogs_qt import conversion_failure_text
            self._panes[1].set_text(lambda r=result: conversion_failure_text(r.failure, r.format))
            self._set_status(lambda: "")
            return
        if image is None:   # page non modifiée : la raison, dans le cadre « Après »
            self._panes[1].set_text(lambda r=result: _(_OUTCOME_KEYS[r.outcome]))
        else:
            self._panes[1].set_image(image)
            change = size_change_text(len(self._page.data), len(result.data))
            size = (image.width(), image.height())
            self._set_info(1, lambda: self._page_info(size, len(result.data), change, format_name))
        self._set_status(lambda r=result: self._result_text(r))

    def _on_failed(self, number, error):
        if number != self._number:
            return
        text = error.text if isinstance(error, PreviewError) else lambda: exception_text(error)
        if self._page is None:
            self._panes[0].set_image(None)
        # À la place du message d'attente
        self._panes[1].set_text(lambda: _("dialogs.page_preview.failed", error=text()))
        self._set_status(lambda: "")

    @staticmethod
    def _page_info(size, weight, *parts):
        """Dimensions, poids, puis `parts`, dans l'ordre de la visionneuse."""
        # \u200e : « 800 × 1200 » et le signe d'un écart gardent leur ordre dans
        # une langue écrite de droite à gauche
        return "  ·  ".join(f"\u200e{part}\u200e" for part in (
            f"{size[0]} × {size[1]}", format_file_size(weight), *parts))

    @staticmethod
    def _result_text(result):
        lines = []
        if result.asked:
            lines.append(_(_OUTCOME_KEYS[UNUSUAL]))
        # Page réduite en dimensions seulement : son image est affichée
        if result.outcome == TOO_HEAVY or (result.outcome == NOT_COMPRESSED and result.data):
            lines.append(_(_OUTCOME_KEYS[result.outcome]))
        if result.pages > 1:
            lines.append(_("dialogs.page_preview.several_pages", count=result.pages,
                           size=format_file_size(result.limit)))
        return "\n".join(lines)

    # ── affichage ─────────────────────────────────────────────────────────────

    def _set_status(self, text_fn):
        self._status_fn = text_fn
        self._status_lbl.setText(text_fn())

    def _set_info(self, side, text_fn):
        self._info_fns[side] = text_fn
        self._infos[side].setText(text_fn())

    def _show_page_name(self):
        self._page_lbl.setText("" if self._page is None else _(
            "dialogs.page_preview.page", current=self._page.index + 1, total=self._count,
            name=os.path.basename(self._page.name)))

    def _update_buttons(self):
        known = self._index is not None
        self._prev_btn.setEnabled(known and self._index > 0)
        self._next_btn.setEnabled(known and self._index < self._count - 1)

    def _use_setting(self):
        self._use(self._field)
        self.close()

    def _apply_theme(self):
        theme = get_current_theme()
        self.setStyleSheet(
            f"QDialog {{ background: {theme['bg']}; color: {theme['text']}; }} "
            f"QLabel {{ color: {theme['text']}; }} "
            f"QFrame#previewFrame {{ background: {theme['entry_bg']}; "
            f"border: 2px solid {theme['separator']}; }}")
        self._line.setStyleSheet(f"background: {QColor(theme['separator']).name()};")
        button_style = (
            f"QPushButton {{ background: {theme['toolbar_bg']}; color: {theme['text']}; "
            f"border: 1px solid #aaaaaa; padding: 5px 14px; }} "
            f"QPushButton:hover {{ background: {theme['separator']}; }} "
            f"QPushButton:disabled {{ color: {theme['disabled']}; }}")
        for button in (self._prev_btn, self._next_btn, self._use_btn, self._close_btn):
            button.setStyleSheet(button_style)
        if self._combo is not None:
            self._combo.setStyleSheet(
                f"QComboBox {{ background: {theme['entry_bg']}; color: {theme['text']}; "
                f"border: 1px solid #aaaaaa; padding: 3px 6px; }} "
                f"QComboBox QAbstractItemView {{ background: {theme['entry_bg']}; "
                f"color: {theme['text']}; }}")

    def _retranslate(self):
        font, bold = _get_current_font(10), _get_current_font(10, bold=True)
        for title, key in zip(self._titles, ("before", "after")):
            title.setText(_(f"dialogs.page_preview.{key}"))
            title.setFont(_get_current_font(18, bold=True))
        for info, text_fn in zip(self._infos, self._info_fns):
            info.setText(text_fn())
            info.setFont(_get_current_font(12, bold=True))
        for button, key in ((self._prev_btn, "dialogs.page_preview.previous_page"),
                            (self._next_btn, "dialogs.page_preview.next_page"),
                            (self._use_btn, "dialogs.page_preview.use_setting"),
                            (self._close_btn, "buttons.close")):
            button.setText(_(key))
            button.setFont(font)
        self._view.update()     # texte affiché à la place d'une image
        self._show_page_name()
        self._page_lbl.setFont(font)
        self._status_lbl.setText(self._status_fn())
        self._status_lbl.setFont(bold)
        # Place de deux lignes gardée : les images ne sautent pas quand le
        # message change
        self._status_lbl.setMinimumHeight(self._status_lbl.fontMetrics().lineSpacing() * 2)
        self._gesture_hint.refresh()
        self._field.retranslate(get_current_theme())
        self._setting_lbl.setFont(font)
        # Place laissée par le reste de la ligne, marges et espaces compris
        others = sum(w.sizeHint().width() for w in (self._prev_btn, self._field, self._next_btn))
        self._setting_lbl.setText(wrap_to_width(self._field.label(),
                                                self._setting_lbl.fontMetrics(),
                                                self.width() - others - 80))
        if self._combo is not None:
            self._combo.setFont(font)
            self._combo.view().setFont(font)
        else:
            self._comic_lbl.setFont(bold)

    def _stop_work(self):
        self._setting_timer.stop()
        self._number = -1       # réponses encore en file d'attente : ignorées
        _release(self._worker)

    def closeEvent(self, event):
        self._stop_work()
        super().closeEvent(event)

    def reject(self):
        # Appelé par QDialog.closeEvent, ou directement
        self._stop_work()
        super().reject()


def _release(worker):
    """Arrête le worker sans l'attendre ; gardé en vie jusqu'à sa fin réelle."""
    worker.stop()
    try:
        worker.blockSignals(True)
    except RuntimeError:
        return  # worker déjà terminé et détruit
    park_qthread(worker)


def _open(opener, choices, field, use):
    """Affiche l'aperçu, ou ramène devant celui qui est déjà ouvert, avec les
    réglages qu'il montre."""
    dialog = getattr(opener, "_page_preview", None)
    if dialog is not None:
        dialog.raise_()
        dialog.activateWindow()
        return dialog
    dialog = opener._page_preview = _PreviewDialog(opener, choices, field, use)
    dialog.finished.connect(lambda _result: setattr(opener, "_page_preview", None))
    dialog.show_nonmodal()
    return dialog


def preview_comics(opener, files, field):
    """Aperçu du lot : BD `files`, la première montrée d'abord. opener :
    fenêtre de confirmation du lot, field : son champ du poids."""
    from modules.qt.resize_dialog_qt import cluster_and_find_reference

    def pages_of(path):
        return lambda should_stop: ComicPages(path, cluster_and_find_reference, should_stop)

    _open(opener, [(os.path.basename(f), pages_of(f)) for f in files],
          WeightSetting(field), field.copy_from)


def preview_cleaning(opener, files, field, steps, with_tags):
    """Aperçu du lot « Nettoyer et alléger les BD ». steps :
    page_cleaning.CleaningSteps, dont les dimensions demandées ; with_tags : les
    tags seront supprimés. Autres paramètres : voir preview_comics."""
    from modules.qt.page_tags import tag_index
    from modules.qt.resize_dialog_qt import cluster_and_find_reference
    loaded = []     # tags lus une seule fois, dans le thread de l'aperçu

    def load_tags():
        if not with_tags:
            return None
        if not loaded:
            loaded.append(tag_index()[0])
        return loaded[0]

    def pages_of(path):
        return lambda should_stop: CleanedPages(path, cluster_and_find_reference, should_stop,
                                                steps, load_tags)

    # Un aperçu resté ouvert avec d'autres dimensions est remplacé ; le poids, lui,
    # se change dans l'aperçu même
    shown = (steps.dimension, steps.axis, steps.detect)
    already_open = getattr(opener, "_page_preview", None)
    if already_open is not None and already_open.cleaning != shown:
        already_open.close()
    dialog = _open(opener, [(os.path.basename(f), pages_of(f)) for f in files],
                   WeightSetting(field), field.copy_from)
    dialog.cleaning = shown


def preview_document(opener, field, use, state, target_format, pages_fn, reference_fn):
    """Aperçu de « Convertir ou compresser ». field, use : voir _PreviewDialog.
    pages_fn() : pages de la commande
    encore dans le document ; reference_fn(pages) : dimensions d'une page simple
    d'après toutes celles du document. L'aperçu suit le document."""
    def source():
        pages = pages_fn()
        # Copie des seules données lues : le worker ne touche pas au document
        document = [{"is_image": e.get("is_image"), "bytes": e.get("bytes")}
                    for e in state.images_data]
        return lambda _should_stop: DocumentPages(pages, target_format,
                                                  lambda: reference_fn(document))

    def content():
        return [(e.get("orig_name"), e.get("bytes")) for e in pages_fn()]

    shown = content()
    if not shown:
        return
    already_open = getattr(opener, "_page_preview", None)
    name = os.path.basename(state.current_file) if state.current_file else ""
    dialog = _open(opener, [(name, source())], field, use)
    if dialog is already_open:
        return

    def refresh():
        nonlocal shown
        now = content()
        if now == shown:
            return
        shown = now
        if now:
            dialog.show_pages(source())
        else:
            dialog.close()

    state.add_document_listener(refresh)
    dialog.finished.connect(lambda _result: state.remove_document_listener(refresh))
    dialog.destroyed.connect(lambda *_args: state.remove_document_listener(refresh))
