"""
modules/qt/status_bar_qt.py
Barre de statut Qt pour MosaicView.

Placée dans le panneau central uniquement (pas sous la colonne gauche),
contrairement à QMainWindow.setStatusBar() qui s'étend sur toute la largeur.
"""

import os
import time

from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QSizePolicy
from PySide6.QtCore import Qt, QEvent, QUrl, QTimer, QRectF, QSize
from PySide6.QtGui import QPixmap, QImage, qGray, qAlpha, QPainter, QColor

from modules.qt.localization import _
from modules.qt.utils import format_file_size
from modules.qt.font_manager_qt import get_current_font
from modules.qt.state import get_current_theme
from modules.qt.overlay_tooltip_qt import OverlayTooltip
from modules.qt.memory_usage import memory_level, percent, panel_memory_estimate


# Dernière mesure de la mémoire de MosaicView (memory_usage.MemoryMeasure, ou
# None si Windows ne l'a pas donnée). Une seule mesure pour toute
# l'application, faite par la fenêtre principale toutes les 250 ms et posée
# ici une fois par seconde (MainWindow._sample_memory), ou tout de suite au
# démarrage et en fin de chargement (_refresh_memory_indicators), et montrée par chaque barre de
# statut ; une barre créée entre deux mesures (ouverture du double panneau)
# affiche ainsi la dernière tout de suite.
_memory_measure = None


def set_memory_measure(measure):
    global _memory_measure
    _memory_measure = measure


# Jauge de l'info-bulle de l'indicateur de mémoire : une image par
# pourcentage entier, cadran et aiguille déjà assemblés
# (memory_gauge/gauge_NNN.png, produites par tools/make_memory_gauges.py),
# affichée à _GAUGE_TOOLTIP_SIZE px. Le texte riche de Qt réduit une image
# sans lissage : elles sont livrées déjà réduites, à 48 px et à 96 px
# (« @2x ») pour un écran à haute densité. Dossier hors de icons/, dont le
# contenu est exporté avec les icônes.
_GAUGE_TOOLTIP_SIZE = 48


def _gauge_icon_src(share, ratio):
    """Adresse (file:///…) de la jauge pour un pourcentage `share` (ramené
    entre 0 et 100) : version 96 px dès que l'écran compte plus d'un pixel
    réel par pixel (ratio), réduite par Qt à 48 px affichés ; None si le
    fichier manque (info-bulle sans image)."""
    share = min(max(int(share), 0), 100)
    name = f"gauge_{share:03d}" + ("@2x" if ratio > 1 else "") + ".png"
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), "memory_gauge", name)
    if not os.path.isfile(path):
        return None
    return QUrl.fromLocalFile(path).toString()


def _memory_tooltip_html(measure, state, ratio):
    """Info-bulle de l'indicateur de mémoire : jauge dont l'aiguille montre
    le pourcentage de MosaicView, puis MosaicView (programmes annexes compris), les programmes annexes
    quand il y en a (nommés : seulement ceux qui tournent), et l'estimation
    du panneau (state), chacun en taille et en part de la mémoire du PC.
    Une part arrondie à 0 % alors que la taille n'est pas nulle s'écrit
    « moins de 1% » (clé `…_below_one`) ; un panneau vide, « 0 o », sans
    « environ » ni pourcentage (`…_panel_empty`)."""
    import html as _html
    if measure is None or not measure.ram:
        lines = [_("tooltip.memory_indicator_unknown")]
        src = None
    else:
        ram = measure.ram

        def line(key, size, **params):
            share = percent(size, ram)
            if share == 0 and size:
                return _(key + "_below_one", **params, size=format_file_size(size))
            return _(key, **params, size=format_file_size(size), percent=share)

        total = measure.app + measure.helpers
        lines = [line("tooltip.memory_indicator_app", total)]
        if measure.helpers:
            lines.append(line("tooltip.memory_indicator_helpers", measure.helpers,
                              names=", ".join(measure.helper_names)))
        if state is not None:
            panel = panel_memory_estimate(state)
            if panel:
                lines.append(line("tooltip.memory_indicator_panel", panel))
            else:
                lines.append(_("tooltip.memory_indicator_panel_empty",
                               size=format_file_size(0)))
        src = _gauge_icon_src(percent(total, ram), ratio)
    text = "<br>".join(_html.escape(text_line) for text_line in lines)
    image = ""
    if src:
        image = (f'<td valign="middle"><img src="{_html.escape(src, quote=True)}" '
                 f'width="{_GAUGE_TOOLTIP_SIZE}" height="{_GAUGE_TOOLTIP_SIZE}"></td>'
                 f'<td width="8"></td>')
    return (f'<table style="max-width:360px;white-space:normal;"><tr>'
            f'{image}<td valign="middle">{text}</td></tr></table>')


_DUPLICATE_INDICATOR_PIXMAP: QPixmap | None = None
_DUPLICATE_INDICATOR_PIXMAP_GRAY: QPixmap | None = None


def _get_duplicate_indicator_pixmap(grayed: bool) -> QPixmap:
    """Version réduite du badge orange de doublon (mosaic_canvas._get_duplicate_pixmap_wide_margin),
    grisée quand aucun doublon n'est présent."""
    global _DUPLICATE_INDICATOR_PIXMAP, _DUPLICATE_INDICATOR_PIXMAP_GRAY
    if grayed:
        if _DUPLICATE_INDICATOR_PIXMAP_GRAY is None:
            from modules.qt.mosaic_canvas import _get_duplicate_pixmap_wide_margin
            src = _get_duplicate_pixmap_wide_margin()
            img = src.toImage().convertToFormat(QImage.Format_ARGB32)
            for y in range(img.height()):
                for x in range(img.width()):
                    pixel = img.pixel(x, y)
                    gray = qGray(pixel)
                    img.setPixel(x, y, (qAlpha(pixel) << 24) | (gray << 16) | (gray << 8) | gray)
            _DUPLICATE_INDICATOR_PIXMAP_GRAY = QPixmap.fromImage(img)
        return _DUPLICATE_INDICATOR_PIXMAP_GRAY
    if _DUPLICATE_INDICATOR_PIXMAP is None:
        from modules.qt.mosaic_canvas import _get_duplicate_pixmap_wide_margin
        _DUPLICATE_INDICATOR_PIXMAP = _get_duplicate_pixmap_wide_margin()
    return _DUPLICATE_INDICATOR_PIXMAP


_BOOKMARK_INDICATOR_PIXMAP_GRAY: QPixmap | None = None


def _get_bookmark_indicator_pixmap(grayed: bool) -> QPixmap | None:
    """Ruban de marque-page de la mosaïque (mosaic_canvas._get_bookmark_pixmap),
    grisé en mode marque-pages off."""
    global _BOOKMARK_INDICATOR_PIXMAP_GRAY
    from modules.qt.mosaic_canvas import _get_bookmark_pixmap
    src = _get_bookmark_pixmap()
    if src is None or not grayed:
        return src
    if _BOOKMARK_INDICATOR_PIXMAP_GRAY is None:
        img = src.toImage().convertToFormat(QImage.Format_ARGB32)
        for y in range(img.height()):
            for x in range(img.width()):
                pixel = img.pixel(x, y)
                gray = qGray(pixel)
                img.setPixel(x, y, (qAlpha(pixel) << 24) | (gray << 16) | (gray << 8) | gray)
        _BOOKMARK_INDICATOR_PIXMAP_GRAY = QPixmap.fromImage(img)
    return _BOOKMARK_INDICATOR_PIXMAP_GRAY


_SKIP_DELETED_PIXMAPS: dict[bool, QPixmap | None] = {}
# Taille de travail de l'icône : le fichier (icons/Deleted_Pages.png) est très
# grand, réduit avant le passage en niveaux de gris, fait pixel par pixel
_SKIP_DELETED_ICON_PX = 64
# Opacité de l'icône grisée (réglage inactif)
_SKIP_DELETED_GRAYED_ALPHA = 0.6


def _get_skip_deleted_indicator_pixmap(grayed: bool) -> QPixmap | None:
    """Icône de l'indicateur « pages de type Supprimée non lues » de la
    visionneuse, en couleur si le réglage est actif, grisée sinon : niveaux de
    gris et opacité réduite (_SKIP_DELETED_GRAYED_ALPHA), le gris seul restant
    trop proche de l'icône en couleur."""
    if grayed not in _SKIP_DELETED_PIXMAPS:
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__)))), "icons", "Deleted_Pages.png")
        pixmap = None
        if os.path.exists(path):
            src = QPixmap(path)
            if not src.isNull():
                pixmap = src.scaled(_SKIP_DELETED_ICON_PX, _SKIP_DELETED_ICON_PX,
                                    Qt.KeepAspectRatio, Qt.SmoothTransformation)
                if grayed:
                    img = pixmap.toImage().convertToFormat(QImage.Format_ARGB32)
                    for y in range(img.height()):
                        for x in range(img.width()):
                            pixel = img.pixel(x, y)
                            gray = qGray(pixel)
                            alpha = int(qAlpha(pixel) * _SKIP_DELETED_GRAYED_ALPHA)
                            img.setPixel(x, y, (alpha << 24) | (gray << 16) | (gray << 8) | gray)
                    pixmap = QPixmap.fromImage(img)
        _SKIP_DELETED_PIXMAPS[grayed] = pixmap
    return _SKIP_DELETED_PIXMAPS[grayed]


def _zip_no_comic_tooltip() -> str:
    """Info-bulle de l'indicateur ZIP sans comic ouvert, où seul le clic droit agit :
    la ligne du clic droit, dernière de chacune de ses info-bulles, sans texte à part
    à traduire (tests/test_zip_indicator_tooltip.py)."""
    return _("tooltip.zip_indicator_stored_noop").split("\n")[-1]


def _format_tooltip(text: str) -> str:
    """Wrap long tooltip text in HTML so the overlay tooltip word-wraps it."""
    if not text:
        return text
    import html as _html
    escaped = _html.escape(text).replace("\n", "<br>")
    return f'<p style="white-space: normal; max-width: 320px;">{escaped}</p>'


class _ClickableLabel(QLabel):
    """QLabel cliquable utilisé pour les indicateurs de la statusbar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._on_click = None
        self._on_right_click = None
        self._click_enabled = True
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self._on_click and self._click_enabled:
            self._on_click()
        elif event.button() == Qt.RightButton and self._on_right_click and self._click_enabled:
            self._on_right_click()
        super().mousePressEvent(event)


# Défilement du texte de gauche quand il ne tient pas dans la barre : vitesse
# en pixels par seconde, pause à chaque bout, intervalle entre deux images.
_SCROLL_SPEED_PX_S = 35
_SCROLL_PAUSE_S = 1.5
_SCROLL_TICK_MS = 30


class _ScrollingTextLabel(QWidget):
    """Texte d'une ligne, dessiné en texte brut (jamais interprété comme du
    HTML). Quand il est plus large que le widget, il défile en permanence de
    droite à gauche puis de gauche à droite, avec une pause à chaque bout, pour
    pouvoir être lu en entier ; défilement suspendu tant que la souris est
    dessus, et arrêté quand le texte tient ou que le widget est caché ou sa
    fenêtre réduite."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = ""
        self._color = QColor("#000000")
        self._offset = 0.0
        self._direction = 1          # 1 : vers la fin du texte ; -1 : vers le début
        self._pause_until = 0.0
        self._last_tick = None
        self._hovered = False
        self._timer = QTimer(self)
        self._timer.setInterval(_SCROLL_TICK_MS)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        # Sans ces deux réglages ensemble, la largeur du texte complet
        # deviendrait la largeur minimale du panneau entier (colonne d'icônes
        # comprise), qui ne pourrait plus rétrécir.
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def text(self):
        return self._text

    def setText(self, text):
        if text == self._text:
            return
        self._text = text
        self.updateGeometry()
        self._update_scrolling()
        self.update()

    def set_text_color(self, color):
        self._color = QColor(color)
        self.update()

    def sizeHint(self):
        fm = self.fontMetrics()
        return QSize(fm.horizontalAdvance(self._text), fm.height())

    def _overflow(self):
        """Nombre de pixels du texte qui dépassent la largeur visible."""
        return max(0, self.fontMetrics().horizontalAdvance(self._text)
                   - self.contentsRect().width())

    def _update_scrolling(self):
        """Démarre ou arrête le défilement selon la place, et garde la
        position dans les limites du texte actuel (un texte qui change pendant
        le défilement, nouvelle sélection par exemple, ne repart pas au
        début)."""
        overflow = self._overflow()
        if overflow <= 0 or not self.isVisible():
            self._timer.stop()
            self._last_tick = None
            if overflow <= 0:
                self._offset = 0.0
                self._direction = 1
            return
        self._offset = min(self._offset, float(overflow))
        if not self._timer.isActive() and not self._hovered:
            if self._offset == 0.0:
                self._pause_until = time.monotonic() + _SCROLL_PAUSE_S
            self._last_tick = None
            self._timer.start()

    def _tick(self):
        now = time.monotonic()
        last, self._last_tick = self._last_tick, now
        window = self.window()
        if window is not None and window.isMinimized():
            return
        if last is None or now < self._pause_until:
            return
        overflow = self._overflow()
        if overflow <= 0:
            self._update_scrolling()
            return
        self._offset += self._direction * _SCROLL_SPEED_PX_S * (now - last)
        if self._offset >= overflow:
            self._offset, self._direction = float(overflow), -1
            self._pause_until = now + _SCROLL_PAUSE_S
        elif self._offset <= 0:
            self._offset, self._direction = 0.0, 1
            self._pause_until = now + _SCROLL_PAUSE_S
        self.update()

    def paintEvent(self, event):
        if not self._text:
            return
        painter = QPainter(self)
        rect = self.contentsRect()
        painter.setClipRect(rect)
        painter.setPen(self._color)
        painter.setFont(self.font())
        width = self.fontMetrics().horizontalAdvance(self._text)
        painter.drawText(QRectF(rect.left() - self._offset, rect.top(), width + 1, rect.height()),
                         Qt.AlignLeft | Qt.AlignVCenter, self._text)
        painter.end()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_scrolling()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.FontChange:
            self.updateGeometry()
            self._update_scrolling()
            self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self._update_scrolling()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()
        self._last_tick = None

    def enterEvent(self, event):
        super().enterEvent(event)
        self._hovered = True
        self._timer.stop()
        self._last_tick = None

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._hovered = False
        self._update_scrolling()


class StatusBar(QWidget):
    """Barre de statut à placer en bas du panneau central."""

    def __init__(self, parent=None, tooltip_parent=None):
        super().__init__(parent)
        self.setFixedHeight(22)
        self._zip_level_getter = None
        self._bookmarks_enabled_getter = None
        self._skip_deleted_getter = None
        self._memory_state_getter = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(10)

        # Stretch du layout : absorbe l'espace disponible ; quand il en manque,
        # le texte défile pour rester lisible en entier.
        self._label = _ScrollingTextLabel()
        layout.addWidget(self._label, 1)

        self._renumber_indicator = _ClickableLabel()
        self._renumber_indicator.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        layout.addWidget(self._renumber_indicator, 0)

        self._zip_indicator = _ClickableLabel()
        self._zip_indicator.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        layout.addWidget(self._zip_indicator, 0)

        # Les indicateurs sans texte (doublons, marque-pages, pages supprimées) sont serrés
        # dans leur propre layout : l'espacement du layout principal, prévu
        # entre des textes, les écarterait inutilement.
        icons_layout = QHBoxLayout()
        icons_layout.setContentsMargins(0, 0, 0, 0)
        icons_layout.setSpacing(2)

        self._duplicate_indicator = _ClickableLabel()
        self._duplicate_indicator.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        icons_layout.addWidget(self._duplicate_indicator, 0)

        self._bookmark_indicator = _ClickableLabel()
        self._bookmark_indicator.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        icons_layout.addWidget(self._bookmark_indicator, 0)

        # Visionneuse : pages de type « Supprimée » lues ou non (réglage commun
        # aux deux panneaux). Clic gauche : bascule ; clic droit : rien.
        self._skip_deleted_indicator = _ClickableLabel()
        self._skip_deleted_indicator.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        icons_layout.addWidget(self._skip_deleted_indicator, 0)

        # Mémoire de MosaicView, en dernière position : pourcentage de la
        # mémoire du PC, coloré selon le seuil. Sans effet au clic. Dans le
        # groupe des icônes, à 3 px de plus que l'écart entre elles.
        self._memory_indicator = QLabel("")
        self._memory_indicator.setTextFormat(Qt.PlainText)
        self._memory_indicator.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self._memory_indicator.setMouseTracking(True)
        # Marge du label, pas addSpacing() : un espace ajouté au layout
        # recevrait aussi l'écart de 2 px de chaque côté.
        self._memory_indicator.setContentsMargins(3, 0, 0, 0)
        icons_layout.addWidget(self._memory_indicator, 0)

        layout.addLayout(icons_layout, 0)

        # Tooltip overlay : QLabel enfant du panneau central (pas de la statusbar
        # elle-même, trop étroite en hauteur) pour ne pas être borné — même pattern
        # que TabBar(tooltip_parent=panel)
        self._overlay_tip = OverlayTooltip(tooltip_parent or self)
        self._overlay_tip.track(self._renumber_indicator, "")
        self._overlay_tip.track(self._zip_indicator, "")
        self._overlay_tip.track(self._duplicate_indicator, "")
        self._overlay_tip.track(self._bookmark_indicator, "")
        self._overlay_tip.track(self._skip_deleted_indicator, "")
        self._overlay_tip.track(self._memory_indicator, "")
        # Installé après track() pour passer avant le suivi du tooltip : le
        # contenu (estimation du panneau comprise) est calculé à l'entrée de
        # la souris, juste avant son affichage, et non à chaque mesure.
        self._memory_indicator.installEventFilter(self)

    def eventFilter(self, obj, event):
        if obj is self._memory_indicator and event.type() == QEvent.Enter:
            self._update_memory_tooltip()
        return super().eventFilter(obj, event)

    def set_renumber_click_callback(self, callback):
        """callback : appelé au clic gauche sur l'indicateur de mode de renumérotation."""
        self._renumber_indicator._on_click = callback

    def set_zip_click_callback(self, callback):
        """callback : appelé au clic gauche sur l'indicateur de compression ZIP."""
        self._zip_indicator._on_click = callback

    def set_zip_right_click_callback(self, callback):
        """callback : appelé au clic droit sur l'indicateur de compression ZIP
        (ouvre la fenêtre de réglage du taux par défaut)."""
        self._zip_indicator._on_right_click = callback

    def set_zip_level_getter(self, getter):
        """getter : callable() → int, retourne le niveau de compression ZIP par défaut courant."""
        self._zip_level_getter = getter

    def set_duplicate_click_callback(self, callback):
        """callback : appelé au clic gauche sur l'indicateur de doublons (ouvre la fenêtre
        de gestion des doublons). Le clic n'a d'effet que si des doublons sont présents."""
        self._duplicate_indicator._on_click = callback

    def set_bookmarks_enabled_getter(self, getter):
        """getter : callable() → bool, retourne le mode marque-pages du panneau."""
        self._bookmarks_enabled_getter = getter

    def set_memory_state_getter(self, getter):
        """getter : callable() → AppState du panneau, pour l'estimation de sa
        mémoire dans l'info-bulle de l'indicateur de mémoire."""
        self._memory_state_getter = getter

    def set_bookmark_click_callback(self, callback):
        """callback : appelé au clic gauche sur l'indicateur de marque-pages
        (bascule mode on/off)."""
        self._bookmark_indicator._on_click = callback

    def set_skip_deleted_getter(self, getter):
        """getter : callable() → bool, réglage « pages de type Supprimée non
        lues » de la visionneuse (commun aux deux panneaux)."""
        self._skip_deleted_getter = getter

    def set_skip_deleted_click_callback(self, callback):
        """callback : appelé au clic gauche sur l'indicateur des pages de type
        « Supprimée » (bascule le réglage)."""
        self._skip_deleted_indicator._on_click = callback

    def set_bookmark_right_click_callback(self, callback):
        """callback : appelé au clic droit sur l'indicateur de marque-pages
        (menu d'effacement des marque-pages)."""
        self._bookmark_indicator._on_right_click = callback

    def refresh(self, state):
        """Met à jour le texte et les indicateurs selon l'état courant."""
        font9 = get_current_font(9)
        self._label.setFont(font9)
        self._renumber_indicator.setFont(font9)
        self._zip_indicator.setFont(font9)

        theme = get_current_theme()
        self._label.set_text_color(theme.get('text', '#000000'))
        self._renumber_indicator.setStyleSheet(f"color: {theme.get('text', '#000000')};")
        self._zip_indicator.setStyleSheet(f"color: {theme.get('text', '#000000')};")

        # Le mode marque-pages est un réglage du panneau, pas du fichier :
        # indicateur actif même sans fichier ouvert, donc mis à jour avant le
        # court-circuit state is None. De même pour la mémoire, propre à
        # toute l'application.
        self._refresh_bookmark_indicator()
        self._refresh_skip_deleted_indicator()
        self.refresh_memory()

        if state is None:
            self._label.setText("")
            self._renumber_indicator.setText("")
            self._zip_indicator.setText("")
            self._set_duplicate_indicator_state(False)
            return

        # Dossiers de premier niveau : ceux des pages et ceux de l'archive, même vides
        dirs_count  = len({e["orig_name"].split("/")[0] for e in state.images_data if "/" in e.get("orig_name", "")})
        files_count = sum(1 for e in state.images_data if not e.get("is_dir"))
        selected_count = len(state.selected_indices)

        total_size = sum(
            len(e.get("bytes", b"")) for e in state.images_data if e.get("bytes")
        )
        selected_size = sum(
            len(state.images_data[i].get("bytes", b""))
            for i in state.selected_indices
            if i < len(state.images_data) and state.images_data[i].get("bytes")
        )

        text = _("labels.status_bar",
                 dirs=dirs_count,
                 files=files_count,
                 selected=selected_count,
                 total_size=format_file_size(total_size),
                 selected_size=format_file_size(selected_size))
        self._label.setText(text)

        mode = getattr(state, "renumber_mode", 1)
        mode_key = {0: "labels.renumber_indicator_off",
                    1: "labels.renumber_indicator_auto",
                    2: "labels.renumber_indicator_simple"}.get(mode, "labels.renumber_indicator_auto")
        self._renumber_indicator.setText(_(mode_key))
        tip_html = _format_tooltip(_(f"tooltip.renumber_indicator_{mode}"))
        self._overlay_tip.set_tracked_html(tip_html, self._renumber_indicator)
        self._overlay_tip.force_refresh_visible(self._renumber_indicator)

        zip_state = getattr(state, "zip_compression_state", None)
        has_file = bool(state.images_data)
        default_level = self._zip_level_getter() if self._zip_level_getter else 0
        zip_text_key = {
            "stored": "labels.zip_indicator_stored",
            "deflated": "labels.zip_indicator_deflated",
        }.get(zip_state, "labels.zip_indicator_na")
        self._zip_indicator.setText(_(zip_text_key))
        if has_file:
            # Non compressée (0) en vert, compressée (1) en rouge, mêmes
            # couleurs que l'indicateur de mémoire ; « -- » (pas un CBZ)
            # dans la couleur du texte
            zip_color = {"stored": theme.get("memory_green"),
                         "deflated": theme.get("memory_red")}.get(zip_state)
            self._zip_indicator.setStyleSheet(
                f"color: {zip_color or theme.get('text', '#000000')};")
            self._zip_indicator.setCursor(Qt.PointingHandCursor)
        else:
            self._zip_indicator.setStyleSheet(f"color: {theme.get('disabled', '#999999')};")
            self._zip_indicator.setCursor(Qt.ArrowCursor)
        if zip_state == "stored" and default_level <= 0:
            zip_tip_key = "tooltip.zip_indicator_stored_noop"
        elif zip_state == "stored":
            zip_tip_key = "tooltip.zip_indicator_stored_action"
        elif zip_state == "deflated":
            zip_tip_key = "tooltip.zip_indicator_deflated"
        else:
            zip_tip_key = "tooltip.zip_indicator_na"
        if not has_file:
            zip_tip_html = _format_tooltip(_zip_no_comic_tooltip())
        elif zip_tip_key == "tooltip.zip_indicator_na":
            ext = os.path.splitext(state.current_file or "")[1].lower() if state.current_file else ""
            zip_tip_html = _format_tooltip(_(zip_tip_key, level=default_level, ext=ext or _("tooltip.zip_indicator_ext_image")))
        else:
            zip_tip_html = _format_tooltip(_(zip_tip_key, level=default_level))
        self._overlay_tip.set_tracked_html(zip_tip_html, self._zip_indicator)
        self._overlay_tip.force_refresh_visible(self._zip_indicator)

        from modules.qt.duplicate_detection_qt import has_any_duplicate
        self._set_duplicate_indicator_state(has_file and has_any_duplicate(state), has_file=has_file)

    def _set_duplicate_indicator_state(self, active: bool, has_file: bool = False):
        """Met à jour l'icône/tooltip/curseur de l'indicateur de doublons selon
        la présence ou non de doublons dans le fichier actuellement ouvert.
        Sans fichier ouvert, aucun tooltip ne doit être affiché."""
        pixmap = _get_duplicate_indicator_pixmap(grayed=not active)
        target_size = max(14, get_current_font(9).pointSize() + 6)
        scaled = pixmap.scaled(target_size, target_size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self._duplicate_indicator.setPixmap(scaled)
        self._duplicate_indicator.setCursor(Qt.PointingHandCursor if active else Qt.ArrowCursor)
        self._duplicate_indicator._click_enabled = active

        if has_file:
            dup_tip_key = "tooltip.duplicate_indicator" if active else "tooltip.duplicate_indicator_none"
            dup_tip_html = _format_tooltip(_(dup_tip_key))
        else:
            dup_tip_html = ""
        self._overlay_tip.set_tracked_html(dup_tip_html, self._duplicate_indicator)
        self._overlay_tip.force_refresh_visible(self._duplicate_indicator)

    def refresh_memory(self):
        """Montre la dernière mesure de la mémoire (set_memory_measure) :
        pourcentage de la mémoire du PC occupé par MosaicView et ses
        programmes annexes, en vert, orange ou rouge (memory_usage.memory_level) ;
        tiret grisé si la mesure manque. Appelée par refresh() et après
        chaque mesure, sans le reste de la barre."""
        measure = _memory_measure
        theme = get_current_theme()
        self._memory_indicator.setFont(get_current_font(9))
        if measure is None or not measure.ram:
            self._memory_indicator.setText(_("labels.memory_indicator_unknown"))
            color = theme.get('disabled', '#999999')
        else:
            total = measure.app + measure.helpers
            self._memory_indicator.setText(
                _("labels.memory_indicator", percent=percent(total, measure.ram)))
            color = theme[f"memory_{memory_level(percent(total, measure.ram))}"]
        self._memory_indicator.setStyleSheet(f"color: {color};")
        if self._overlay_tip.is_visible_for(self._memory_indicator):
            self._update_memory_tooltip()

    def _update_memory_tooltip(self):
        """Contenu de l'info-bulle de l'indicateur de mémoire, recalculé à
        l'entrée de la souris et, tant qu'elle est affichée, à chaque mesure
        et à chaque rafraîchissement de la barre (langue, thème, police)."""
        state = self._memory_state_getter() if self._memory_state_getter else None
        html = _memory_tooltip_html(_memory_measure, state, self.devicePixelRatioF())
        self._overlay_tip.set_tracked_html(html, self._memory_indicator)
        self._overlay_tip.force_refresh_visible(self._memory_indicator)

    def _refresh_bookmark_indicator(self):
        """Met à jour l'icône/tooltip de l'indicateur de marque-pages selon le
        mode du panneau (set_bookmarks_enabled_getter) : ruban coloré = on,
        grisé = off."""
        enabled = bool(self._bookmarks_enabled_getter and self._bookmarks_enabled_getter())
        pixmap = _get_bookmark_indicator_pixmap(grayed=not enabled)
        if pixmap is not None:
            target_size = max(14, get_current_font(9).pointSize() + 6)
            self._bookmark_indicator.setPixmap(
                pixmap.scaled(target_size, target_size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        tip_key = "tooltip.bookmark_indicator_on" if enabled else "tooltip.bookmark_indicator_off"
        self._overlay_tip.set_tracked_html(_format_tooltip(_(tip_key)), self._bookmark_indicator)
        self._overlay_tip.force_refresh_visible(self._bookmark_indicator)

    def _refresh_skip_deleted_indicator(self):
        """Indicateur des pages de type « Supprimée » : icône en couleur quand
        la visionneuse ne les lit pas, grisée sinon ; tooltip selon l'état,
        rafraîchi même si la souris reste dessus après le clic."""
        enabled = bool(self._skip_deleted_getter and self._skip_deleted_getter())
        pixmap = _get_skip_deleted_indicator_pixmap(grayed=not enabled)
        if pixmap is not None:
            target_size = max(14, get_current_font(9).pointSize() + 6)
            self._skip_deleted_indicator.setPixmap(
                pixmap.scaled(target_size, target_size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        tip_key = ("tooltip.skip_deleted_pages_indicator_on" if enabled
                   else "tooltip.skip_deleted_pages_indicator_off")
        self._overlay_tip.set_tracked_html(_format_tooltip(_(tip_key)), self._skip_deleted_indicator)
        self._overlay_tip.force_refresh_visible(self._skip_deleted_indicator)
