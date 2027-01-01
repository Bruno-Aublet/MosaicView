"""Contrôles lancés par drive.py (mode d'emploi en tête de drive.py).

WINDOWS   : nom → générateur `f(c)` qui ouvre une fenêtre et la renvoie.
SCENARIOS : nom → générateur `f(c)` qui fait le contrôle.
`c` est le Context de drive.py."""

import os

FONTS = (0, 4)
# Langues photographiées : textes longs, écritures non latines, langues fictives
SHOT_LANGUAGES = ("fr", "de", "ta", "el", "ar", "ja", "tlh-piqad", "sjn-tengwar", "qya-tengwar")


# ── Contrôle d'une fenêtre ──────────────────────────────────────────────────

def _rect_in(widget, window):
    from PySide6.QtCore import QPoint
    return widget.rect().translated(widget.mapTo(window, QPoint(0, 0)))


def inspect(c, window, label):
    """Textes coupés, superposés ou hors de la fenêtre. Barre de titre exclue :
    un titre trop long y est raccourci exprès."""
    from PySide6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QComboBox,
                                   QLabel, QScrollArea)

    def parents(widget):
        widget = widget.parentWidget()
        while widget is not None and widget is not window:
            yield widget
            widget = widget.parentWidget()

    def text_of(widget):
        return widget.text() if hasattr(widget, "text") else type(widget).__name__

    def inspected(widget):
        if not widget.isVisible() or "<table" in text_of(widget):
            return False
        return not any(isinstance(p, (QComboBox, QAbstractSpinBox))
                       or type(p).__name__ == "_CaptionBar" for p in parents(widget))

    def scroll_area(widget):
        return next((p for p in parents(widget) if isinstance(p, QScrollArea)), None)

    shown = [w for kind in (QLabel, QAbstractButton, QComboBox, QAbstractSpinBox)
             for w in window.findChildren(kind) if inspected(w)]
    c.count += 1
    for widget in shown:
        text = repr(text_of(widget)[:40])
        if "\u2620" in text_of(widget):
            c.check(f"{label} : caractère inconnu dans {text}", False)
        if isinstance(widget, QLabel):
            if widget.wordWrap() and widget.height() < widget.heightForWidth(widget.width()):
                c.check(f"{label} : texte coupé en bas {text}", False)
            elif not widget.wordWrap() and widget.pixmap().isNull() \
                    and widget.width() < widget.sizeHint().width():
                c.check(f"{label} : texte coupé {text}", False)
        elif isinstance(widget, QAbstractButton) and text_of(widget):
            need = widget.minimumSizeHint()
            if widget.width() < need.width() or widget.height() < need.height():
                c.check(f"{label} : bouton ou case coupé {text}", False)
        area = scroll_area(widget)
        if area is not None and area.widget() is not None and area.widget().isAncestorOf(widget):
            rect = _rect_in(widget, area.widget())
            if rect.left() < 0 or rect.right() >= max(area.viewport().width(), 1):
                c.check(f"{label} : hors de la zone défilante {text}", False)
        elif not window.rect().contains(_rect_in(widget, window)):
            c.check(f"{label} : hors de la fenêtre {text}", False)
    for index, first in enumerate(shown):
        for second in shown[index + 1:]:
            if first.isAncestorOf(second) or second.isAncestorOf(first) \
                    or scroll_area(first) is not scroll_area(second):
                continue
            if _rect_in(first, window).intersects(_rect_in(second, window)):
                c.check(f"{label} : superposés {text_of(first)[:30]!r} / {text_of(second)[:30]!r}", False)
    room = window.screen().availableGeometry()
    if window.height() > room.height() or window.width() > room.width():
        c.check(f"{label} : plus grande que l'écran", False)


# ── Fenêtres ────────────────────────────────────────────────────────────────

def open_batch_choice(c):
    from modules.qt.batch_drop_dialog_qt import BatchDropDialog
    window = BatchDropDialog(c.panel, [c.make_comics()])
    window.show_nonmodal()
    yield 0.2
    return window


def open_batch_settings(c):
    from modules.qt.batch_clean_qt import clean_comics_in
    # Sans l'étape des tags : aucun tag n'est enregistré dans la configuration isolée
    clean_comics_in(c.panel, [c.make_comics()], c.panel._get_batch_callbacks(),
                    ("page_size", "page_weight"))
    window = yield c.wait("_ConfirmDialog")
    yield 0.2
    return window


def open_progress(c):
    from modules.qt.batch_dialogs_qt import _ProgressDialog
    from modules.qt.localization import _ as tr
    window = _ProgressDialog(c.panel, "dialogs.batch_page_size.running_title")
    window.show_nonmodal()
    window.set_filename("Aaaa Bbbb Cccc Dddd Eeee 001 (Ffff Gggg Hhhh).cbz")
    window.set_progress(lambda: tr("dialogs.batch_recompress.progress", current=1038, total=1246))
    window.set_page_progress(60, lambda: tr("dialogs.batch_page_size.resizing_progress",
                                            current=188, total=224))
    yield 0.2
    return window


def open_error(c):
    from modules.qt.dialogs_qt import ErrorDialog
    from modules.qt.localization import _ as tr
    folder = os.path.join("C:\\", "Aaaa bbbb cccc dddd", "Eeee ffff gggg hhhh", "Iiii jjjj")
    window = ErrorDialog(c.panel, "dialogs.batch_recompress.no_files_title",
                         lambda: tr("dialogs.batch_page_weight.no_files_message", directory=folder))
    window.show_nonmodal()
    yield 0.2
    return window


def _open_message(class_name, title, *message, **options):
    """Fenêtre de message de dialogs_qt ; message : clés, affichées l'une sous
    l'autre."""
    def opener(c):
        import modules.qt.dialogs_qt as dialogs
        from modules.qt.localization import _ as tr
        values = {"count": 12, "format": "JPEG", "original": 24, "current": 22}
        window = getattr(dialogs, class_name)(
            c.panel, title, lambda: "\n\n".join(tr(key, **values) for key in message),
            **{name: (lambda k=key: tr(k, **values)) for name, key in options.items()})
        window.show_nonmodal()
        yield 0.2
        return window
    return opener


def open_simple_message(c):
    from modules.qt.dialogs_qt import MsgDialog
    window = MsgDialog(c.panel, "messages.warnings.no_skew_detected.title",
                       "messages.warnings.no_skew_detected.message")
    window.show_nonmodal()
    yield 0.2
    return window


def open_ok_cancel(c):
    from modules.qt.dialogs_qt import ConfirmDialog
    window = ConfirmDialog(c.panel, "messages.warnings.empty_comic_save.title",
                           "messages.warnings.empty_comic_save.message")
    window.show_nonmodal()
    yield 0.2
    return window


WINDOWS = {
    "choix_lot": open_batch_choice,
    "reglages_lot": open_batch_settings,
    "progression": open_progress,
    "erreur": open_error,
    "message": open_simple_message,
    "ok_annuler": open_ok_cancel,
    "information": _open_message("InfoDialog", "messages.warnings.animated_gif_in_comic.title",
                                 "messages.warnings.animated_gif_in_comic.message"),
    "question": _open_message("QuestionYNCDialog", "messages.questions.delete_source_files.title",
                              "messages.questions.delete_source_files.message"),
    "oui_non": _open_message("ConfirmYNDialog", "messages.questions.conversion_complete.title",
                             "messages.questions.conversion_complete.message",
                             warning="messages.questions.conversion_complete.animation_lost"),
}


def close(window):
    """Ferme la fenêtre ; une fenêtre de progression demanderait sinon une
    confirmation."""
    if hasattr(window, "mark_done"):
        window.mark_done()
    window.close()


# ── Contrôles ───────────────────────────────────────────────────────────────

def check_windows(c):
    for name, opener in c.windows.items():
        window = yield from opener(c)
        for font in FONTS:
            c.font(font)
            for code in c.languages():
                c.language(code)
                yield 0.05
                inspect(c, window, f"{name}, police +{font}, {code}")
                if code in SHOT_LANGUAGES:
                    c.shot(window, f"{name}_{font}_{code}")
        c.font(0)
        c.language("fr")
        c.toggle_theme()
        yield 0.3
        inspect(c, window, f"{name}, thème sombre")
        c.shot(window, f"{name}_sombre")
        c.toggle_theme()
        yield 0.2
        close(window)
        yield 0.2


def check_opening(c):
    from PySide6.QtCore import QPoint
    for font in FONTS:
        c.font(font)
        for code in c.languages():
            c.language(code)
            yield 0.05
            for name, opener in c.windows.items():
                window = yield from opener(c)
                label = f"{name}, police +{font}, {code}"
                inspect(c, window, label)
                room, rect = window.screen().availableGeometry(), window.geometry()
                c.check(f"{label} : hors de l'écran", room.contains(rect), rect.getRect())
                center = c.panel.mapToGlobal(QPoint(c.panel.width() // 2, 0)).x()
                c.check(f"{label} : pas centrée sur le panneau",
                        abs(rect.center().x() - center) < 12, (rect.center().x(), center))
                close(window)
                yield 0.05


def check_tooltips(c):
    from PySide6.QtCore import QPoint
    from shiboken6 import isValid
    import modules.qt.overlay_tooltip_qt as tooltips

    mouse = [QPoint(0, 0)]

    class FakeCursor:
        """La souris de l'utilisateur n'est ni lue ni déplacée."""
        @staticmethod
        def pos():
            return mouse[0]

    tooltips.QCursor = FakeCursor
    c.font(max(FONTS))
    for name, opener in c.windows.items():
        window = yield from opener(c)
        tracker = tooltips._disabled_widgets_tracker
        overlays = [o for o in list(tracker._overlays) if isValid(o._label)
                    and o._label.window() is window] if tracker else []
        seen = 0
        for code in c.languages():
            c.language(code)
            yield 0.05
            for overlay in overlays:
                for widget in list(overlay._tracked_widgets):
                    html = overlay._tracker.html_for(widget) if widget.isVisible() else None
                    if not html:
                        continue
                    mouse[0] = widget.mapToGlobal(QPoint(12, widget.height() // 2))
                    overlay.show_tooltip(html, widget=widget)
                    label, seen = overlay._label, seen + 1
                    where = f"{name}, {code}, info-bulle {seen}"
                    c.check(f"{where} coupée", label.height() >= label.heightForWidth(label.width()))
                    c.check(f"{where} hors de la fenêtre",
                            label.parentWidget().rect().contains(label.geometry()))
                    if code in SHOT_LANGUAGES:
                        c.shot(window, f"{name}_{code}_{seen}")
                    overlay.hide_tooltip()
        print(name, ":", seen, "info-bulles contrôlées")
        close(window)
        yield 0.2


def _check_menu(c, menu, label):
    """Le menu et ses sous-menus, mesurés sans être ouverts."""
    from PySide6.QtGui import QFontMetrics
    menu.aboutToShow.emit()
    menu.ensurePolished()
    # Sa taille une fois ouvert ; adjustSize s'arrête aux deux tiers de l'écran
    menu.resize(menu.sizeHint())
    room = c.app.primaryScreen().availableGeometry()
    c.check(f"{label} : plus grand que l'écran",
            menu.width() <= room.width() and menu.height() <= room.height())
    for action in menu.actions():
        if action.isSeparator() or not action.text():
            continue
        text = action.text().replace("&&", "\0").replace("&", "").replace("\0", "&")
        # Police du menu, complétée par ce que l'entrée impose (gras)
        metrics = QFontMetrics(action.font().resolve(menu.font()))
        need = sum(metrics.horizontalAdvance(part) for part in text.split("\t"))
        # actionGeometry donne la place voulue, même au-delà du bord du menu
        place = menu.actionGeometry(action).intersected(menu.rect()).width()
        c.check(f"{label} : entrée coupée {text[:40]!r}", place >= need, f"{place} < {need}")
        c.check(f"{label} : caractère inconnu {text[:40]!r}", "\u2620" not in text)
        if action.menu() is not None:
            _check_menu(c, action.menu(), f"{label} > {text[:20]}")


def check_menus(c):
    from PySide6.QtWidgets import QMenuBar
    for font in FONTS:
        c.font(font)
        for code in c.languages():
            c.language(code)
            yield 0.05
            bar = next(b for b in c.win.findChildren(QMenuBar) if b.isVisible() and b.actions())
            for index, action in enumerate(bar.actions()):
                if action.menu() is None:
                    continue
                _check_menu(c, action.menu(), f"menu {index + 1}, police +{font}, {code}")
                if code in SHOT_LANGUAGES:
                    c.shot(action.menu(), f"menu{index + 1}_{font}_{code}")


SCENARIOS = {
    "fenetres": check_windows,
    "ouverture": check_opening,
    "infobulles": check_tooltips,
    "menus": check_menus,
}
