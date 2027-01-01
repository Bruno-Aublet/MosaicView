"""
overlay_tooltip_qt.py — Tooltip overlay réutilisable (QLabel enfant d'un QWidget).

Usage :
    tip = OverlayTooltip(parent_widget)
    tip.update_font()                  # à appeler au changement de police
    tip.show_tooltip(html)             # affiche près du curseur (suit la souris automatiquement)
    tip.hide_tooltip()                 # cache

    # Pour suivre la souris sur un widget enfant (ex. QCheckBox dans un QDialog) :
    tip.track(widget)   # installe le suivi automatique Enter/MouseMove/Leave
    tip.untrack(widget) # retire le suivi

Un widget suivi par track() montre aussi son tooltip quand il est désactivé
(_DisabledWidgetsTracker).
"""

import weakref

from PySide6.QtWidgets import QLabel, QApplication, QTableWidget
from PySide6.QtCore import Qt, QObject, QEvent
from PySide6.QtGui import QCursor, QFontMetrics


class _MouseTracker(QObject):
    """EventFilter interne qui repositionne le tooltip à chaque MouseMove.
    Chaque widget tracké peut avoir son propre texte HTML.
    """

    def __init__(self, overlay):
        super().__init__()
        self._overlay = overlay
        self._html_map: dict = {}   # widget → html
        self._default_html = ""     # utilisé quand un seul widget est tracké (compat)

    def set_html(self, html: str):
        """Définit le texte par défaut (un seul widget tracké)."""
        self._default_html = html
        # Propage aussi à tous les widgets déjà enregistrés sans texte propre
        for w in list(self._html_map):
            if not self._html_map[w]:
                self._html_map[w] = html

    def set_widget_html(self, widget, html: str):
        """Associe un texte HTML à un widget précis."""
        self._html_map[widget] = html

    def remove_widget(self, widget):
        self._html_map.pop(widget, None)

    def html_for(self, widget):
        """Texte du widget s'il est suivi, None sinon."""
        if widget not in self._html_map:
            return None
        return self._html_map.get(widget, self._default_html)

    def eventFilter(self, obj, event):
        t = event.type()
        html = self._html_map.get(obj, self._default_html)
        if t == QEvent.Enter:
            if html:
                self._overlay.show_tooltip(html, widget=obj)
        elif t == QEvent.MouseMove:
            if html:
                self._overlay.show_tooltip(html, widget=obj)
        elif t == QEvent.Leave:
            # Le tooltip d'un autre widget suivi, désactivé, a pu être affiché
            # avant ce Leave (_DisabledWidgetsTracker) : ne pas le cacher.
            if self._overlay._visible_widget in (obj, None):
                self._overlay.hide_tooltip()
        return False  # ne pas consommer l'événement


class _DisabledWidgetsTracker(QObject):
    """Filtre unique installé sur l'application, qui affiche le tooltip d'un
    widget suivi par track() quand ce widget est désactivé.

    Qt ne livre plus les événements de souris à un widget désactivé, donc
    _MouseTracker ne se déclenche pas sur lui. Tout MouseMove passe en revanche
    par les filtres de l'application, même quand aucun widget ne le reçoit :
    le widget suivi est retrouvé sous le curseur (QApplication.widgetAt, puis
    ses parents). Les widgets actifs restent gérés par _MouseTracker seul.
    """

    def __init__(self):
        super().__init__()
        self._overlays = weakref.WeakSet()
        self._shown = None      # (overlay, widget) affiché par ce filtre
        self._last_pos = None   # un même MouseMove passe ici une fois par parent qu'il remonte

    def register(self, overlay):
        self._overlays.add(overlay)

    def _find(self, widget):
        """(overlay, widget, html) du premier widget suivi sous le curseur
        s'il est désactivé, None sinon."""
        while widget is not None:
            for overlay in list(self._overlays):
                html = overlay._tracker.html_for(widget)
                if html is not None:
                    if widget.isEnabled():
                        return None
                    return overlay, widget, html
            widget = widget.parentWidget()
        return None

    def eventFilter(self, obj, event):
        t = event.type()
        if t not in (QEvent.MouseMove, QEvent.Leave):
            return False
        pos = QCursor.pos()
        if t == QEvent.MouseMove and pos == self._last_pos:
            return False
        self._last_pos = pos
        found = self._find(QApplication.widgetAt(pos))
        if found is not None and found[2]:
            overlay, widget, html = found
            overlay.show_tooltip(html, widget=widget)
            self._shown = (overlay, widget)
        elif self._shown is not None:
            overlay, widget = self._shown
            self._shown = None
            from shiboken6 import isValid
            if isValid(overlay._label) and overlay._visible_widget is widget:
                overlay.hide_tooltip()
        return False


_disabled_widgets_tracker = None


def _register_for_disabled_widgets(overlay):
    """Inscrit overlay auprès du filtre unique, installé sur l'application au
    premier appel."""
    global _disabled_widgets_tracker
    if _disabled_widgets_tracker is None:
        app = QApplication.instance()
        if app is None:
            return
        _disabled_widgets_tracker = _DisabledWidgetsTracker()
        app.installEventFilter(_disabled_widgets_tracker)
    _disabled_widgets_tracker.register(overlay)


class OverlayTooltip:
    """
    Tooltip overlay sous forme de QLabel enfant d'un QWidget parent.
    Transparent aux événements souris, positionné près du curseur.
    """

    MAX_WIDTH = 340

    def __init__(self, parent_widget):
        """
        parent_widget : le widget dans lequel le tooltip sera affiché
                        (viewport() pour un QGraphicsView, le widget lui-même sinon).
        """
        self._parent = parent_widget
        self._label = QLabel(parent_widget)
        # Info-bulle en HTML : l'appelant échappe tout texte venu d'ailleurs
        # (nom de page : mosaic_canvas, html.escape)
        self._label.setTextFormat(Qt.RichText)
        self._label.setWordWrap(True)
        self._label.setMaximumWidth(self.MAX_WIDTH)
        self._label.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._label.hide()
        self._apply_style()
        self.update_font()
        self._tracker = _MouseTracker(self)
        self._tracked_widgets: list = []
        self._visible_widget = None

    def _apply_style(self):
        try:
            from modules.qt import state as _st
            dark = getattr(getattr(_st, "state", None), "dark_mode", False)
        except Exception:
            dark = False
        if dark:
            bg, fg, bd = "#3a3a3a", "#eeeeee", "#666666"
        else:
            bg, fg, bd = "#ffffe0", "#000000", "#b0b000"
        self._label.setStyleSheet(
            f"QLabel {{ background: {bg}; color: {fg}; border: 1px solid {bd};"
            f" padding: 4px 6px; border-radius: 3px; }}"
        )

    def apply_theme(self, dark: bool = False):
        """Réapplique le style et la police. Le paramètre `dark` est ignoré :
        le thème clair/sombre est lu directement depuis state, pas passé en argument."""
        self._apply_style()
        self.update_font()

    def update_font(self):
        """Met à jour la police avec get_current_font(). Doit être appelé après _apply_style."""
        try:
            from modules.qt.font_manager_qt import get_current_font
            self._label.setFont(get_current_font())
        except Exception:
            pass  # repli : police précédente gardée

    def track(self, widget, html: str = ""):
        """
        Installe le suivi automatique Enter/MouseMove/Leave sur widget.
        Chaque widget peut avoir son propre texte HTML, affiché aussi quand le
        widget est désactivé.
        """
        self._tracker.set_widget_html(widget, html)
        widget.installEventFilter(self._tracker)
        _register_for_disabled_widgets(self)
        if widget not in self._tracked_widgets:
            self._tracked_widgets.append(widget)

    def set_tracked_html(self, html: str, widget=None):
        """Met à jour le texte d'un widget précis, ou de tous si widget=None.

        Ne rafraîchit PAS un tooltip déjà affiché à l'écran — le nouveau texte
        ne sera visible qu'au prochain Enter/MouseMove sur le widget. Si le
        tooltip peut changer sans mouvement de souris (ex. bascule bi-mode par
        clic droit sur l'icône déjà survolée), appeler force_refresh_visible()
        juste après pour forcer le réaffichage immédiat."""
        if widget is not None:
            self._tracker.set_widget_html(widget, html)
        else:
            self._tracker.set_html(html)

    def force_refresh_visible(self, widget):
        """Si le tooltip est actuellement affiché ET suit ce widget précis,
        le réaffiche immédiatement avec son texte à jour — sans ça, un texte
        mis à jour par set_tracked_html() pendant que le curseur reste
        parfaitement immobile sur le widget (ex. juste après un clic droit)
        ne se rafraîchit qu'au prochain mouvement de souris détecté."""
        if not self._label.isVisible() or self._visible_widget is not widget:
            return
        html = self._tracker._html_map.get(widget, self._tracker._default_html)
        if html:
            self.show_tooltip(html, widget=widget)

    def untrack(self, widget):
        """Retire le suivi sur widget."""
        widget.removeEventFilter(self._tracker)
        self._tracker.remove_widget(widget)
        if widget in self._tracked_widgets:
            self._tracked_widgets.remove(widget)

    def _reposition(self):
        """Repositionne le tooltip près du curseur (sans changer le texte)."""
        parent = self._parent
        cp = parent.mapFromGlobal(QCursor.pos())
        offset_x, offset_y = 16, 16
        x = cp.x() + offset_x
        y = cp.y() + offset_y
        w = self._label.width()
        h = self._label.height()
        if x + w > parent.width():
            x = cp.x() - w - 4
        if y + h > parent.height():
            y = cp.y() - h - 4
        self._label.move(max(0, x), max(0, y))

    def show_tooltip(self, html: str, widget=None):
        """Affiche le tooltip avec le contenu HTML donné, près du curseur.

        widget : widget pour lequel ce tooltip est affiché (None si non tracké,
        ex. appel direct hors mécanisme track()). Mémorisé pour que
        force_refresh_visible() puisse vérifier qu'il rafraîchit bien le
        tooltip actuellement affiché, et pas celui d'un autre widget dont le
        contenu vient d'être mis à jour pendant que ce tooltip-ci est visible."""
        if not html:
            self._label.hide()
            self._visible_widget = None
            return
        self._visible_widget = widget
        self._label.setText(html)
        # setStyleSheet réinitialise la police — on la réapplique systématiquement
        try:
            from modules.qt.font_manager_qt import get_current_font
            self._label.setFont(get_current_font())
        except Exception:
            pass  # repli : police précédente gardée
        self._label.adjustSize()
        # adjustSize calcule la hauteur pour la largeur idéale du texte : au-delà
        # de MAX_WIDTH, le texte prend plus de lignes et la dernière serait coupée
        width = self._label.width()
        self._label.resize(width, max(self._label.height(), self._label.heightForWidth(width)))
        self._reposition()
        self._label.raise_()
        self._label.show()

    def hide_tooltip(self):
        self._label.hide()
        self._visible_widget = None

    def is_visible(self):
        """True si un tooltip est actuellement affiché."""
        return self._label.isVisible()

    def is_visible_for(self, widget):
        """True si le tooltip affiché est celui de widget : son contenu peut
        alors être recalculé, ce qui est inutile tant que personne ne le voit."""
        return self._label.isVisible() and self._visible_widget is widget


class _FixedTooltipFilter(QObject):
    """Event filter pour un widget à texte fixe (header, bouton…). Suit la souris."""

    def __init__(self, overlay: OverlayTooltip, html: str):
        super().__init__()
        self._overlay = overlay
        self._html = html

    def set_html(self, html: str):
        self._html = html

    def eventFilter(self, obj, event):
        t = event.type()
        if t in (QEvent.Enter, QEvent.MouseMove):
            if self._html:
                self._overlay.show_tooltip(self._html)
        elif t == QEvent.Leave:
            self._overlay.hide_tooltip()
        return False


class _CellTooltipFilter(QObject):
    """
    Event filter installé sur le viewport d'un QTableWidget.
    Affiche un OverlayTooltip uniquement si le texte de la cellule survolée est tronqué.
    """

    def __init__(self, overlay: OverlayTooltip, table: QTableWidget):
        super().__init__()
        self._overlay = overlay
        self._table = table

    def eventFilter(self, obj, event):
        t = event.type()
        if t in (QEvent.MouseMove, QEvent.Enter):
            table = obj.parent() if hasattr(obj, 'parent') else None
            if not isinstance(table, QTableWidget):
                self._overlay.hide_tooltip()
                return False
            pos = event.pos()
            row = table.rowAt(pos.y())
            col = table.columnAt(pos.x())
            if row < 0 or col < 0:
                self._overlay.hide_tooltip()
                return False
            item = table.item(row, col)
            if not item or not item.text():
                self._overlay.hide_tooltip()
                return False
            text = item.text()
            fm = QFontMetrics(item.font() if item.font().family() else table.font())
            if fm.horizontalAdvance(text) > table.columnWidth(col) - 8:
                self._overlay.show_tooltip(text)
            else:
                self._overlay.hide_tooltip()
        elif t == QEvent.Leave:
            self._overlay.hide_tooltip()
        return False
