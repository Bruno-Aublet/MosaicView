"""Défilement du texte de gauche de la barre de statut
(status_bar_qt._ScrollingTextLabel) : immobile quand il tient ; sinon aller
vers la fin puis retour au début, avec une pause à chaque bout ; position
gardée quand le texte change ; arrêt au survol, quand le widget est caché et
tant que la fenêtre est réduite. Méthodes extraites par AST (status_bar_qt.py
importe Qt), horloge et widget simulés."""
import types

import ast_loader

CHAR_PX = 10          # largeur simulée d'un caractère
WIDTH = 100           # largeur visible simulée du widget
STEP = 0.03           # pas de l'horloge simulée, en secondes

CONSTANTS = ast_loader.load(
    "status_bar_qt.py", {"_SCROLL_SPEED_PX_S", "_SCROLL_PAUSE_S", "_SCROLL_TICK_MS"})
SPEED = CONSTANTS["_SCROLL_SPEED_PX_S"]
PAUSE = CONSTANTS["_SCROLL_PAUSE_S"]


class Clock:
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now


class Timer:
    def __init__(self):
        self.active = False

    def isActive(self):
        return self.active

    def start(self):
        self.active = True

    def stop(self):
        self.active = False


class QtStub:
    """Méthodes de QWidget appelées par super() dans les méthodes extraites."""

    def enterEvent(self, event):
        pass

    def leaveEvent(self, event):
        pass

    def hideEvent(self, event):
        pass


def _make_label(text):
    clock = Clock()
    Base = ast_loader.load_methods(
        "status_bar_qt.py", "_ScrollingTextLabel",
        {"text", "setText", "_overflow", "_update_scrolling", "_tick",
         "hideEvent", "enterEvent", "leaveEvent"},
        time=clock, _SCROLL_SPEED_PX_S=SPEED, _SCROLL_PAUSE_S=PAUSE)

    class Label(Base, QtStub):
        def __init__(self):
            self._text = ""
            self._offset = 0.0
            self._direction = 1
            self._pause_until = 0.0
            self._last_tick = None
            self._hovered = False
            self._timer = Timer()
            self.visible = True
            self.minimized = False

        def fontMetrics(self):
            return types.SimpleNamespace(horizontalAdvance=lambda t: len(t) * CHAR_PX)

        def contentsRect(self):
            return types.SimpleNamespace(width=lambda: WIDTH)

        def isVisible(self):
            return self.visible

        def window(self):
            return types.SimpleNamespace(isMinimized=lambda: self.minimized)

        def update(self):
            pass

        def updateGeometry(self):
            pass

    label = Label()
    label.setText(text)
    return label, clock


def _run(label, clock, seconds):
    """Fait avancer l'horloge ; le timer n'appelle _tick que s'il tourne."""
    for _i in range(int(round(seconds / STEP))):
        clock.now += STEP
        if label._timer.isActive():
            label._tick()


def _run_until(label, clock, condition, limit=60):
    """Fait avancer l'horloge jusqu'à ce que `condition()` soit vraie ;
    renvoie le temps écoulé."""
    start = clock.now
    while not condition():
        assert clock.now - start < limit, "condition jamais atteinte"
        clock.now += STEP
        if label._timer.isActive():
            label._tick()
    return clock.now - start


def test_text_that_fits_does_not_scroll():
    label, clock = _make_label("a" * 8)
    assert not label._timer.isActive()
    _run(label, clock, 5)
    assert label._offset == 0.0


def test_long_text_goes_to_the_end_then_back_with_pauses():
    label, clock = _make_label("a" * 20)          # 100 px qui dépassent
    overflow = 20 * CHAR_PX - WIDTH
    assert label._timer.isActive()

    # Pause au début, puis départ
    waited = _run_until(label, clock, lambda: label._offset > 0)
    assert abs(waited - PAUSE) <= 2 * STEP

    # Environ une seconde de défilement : SPEED pixels
    _run(label, clock, 1.0)
    assert abs(label._offset - SPEED) < SPEED * 0.1

    # Arrivée au bout, à la vitesse prévue
    elapsed = _run_until(label, clock, lambda: label._direction == -1)
    assert label._offset == overflow
    assert abs(elapsed - (overflow - SPEED) / SPEED) < 0.2

    # Pause à la fin, puis retour au début
    waited = _run_until(label, clock, lambda: label._offset < overflow)
    assert abs(waited - PAUSE) <= 2 * STEP
    elapsed = _run_until(label, clock, lambda: label._direction == 1)
    assert label._offset == 0.0
    assert abs(elapsed - overflow / SPEED) < 0.2

    # Nouvelle pause au début
    waited = _run_until(label, clock, lambda: label._offset > 0)
    assert abs(waited - PAUSE) <= 2 * STEP


def test_changing_text_keeps_the_position():
    label, clock = _make_label("a" * 20)
    _run(label, clock, PAUSE + 1.0)
    before = label._offset
    assert before > 0
    label.setText("b" * 21)
    assert label._offset == before and label._timer.isActive()
    label.setText("c" * 12)                       # le texte dépasse de 20 px seulement
    assert label._offset == min(before, 20.0)


def test_text_that_fits_again_goes_back_to_the_start():
    label, clock = _make_label("a" * 20)
    _run(label, clock, PAUSE + 1.0)
    label.setText("a" * 5)
    assert label._offset == 0.0 and not label._timer.isActive()


def test_mouse_over_pauses_and_leaving_resumes():
    label, clock = _make_label("a" * 20)
    _run(label, clock, PAUSE + 1.0)
    label.enterEvent(None)
    paused_at = label._offset
    _run(label, clock, 3)
    assert label._offset == paused_at and not label._timer.isActive()
    label.leaveEvent(None)
    assert label._timer.isActive()
    _run(label, clock, 0.5)
    assert label._offset > paused_at


def test_hidden_or_minimized_does_not_scroll():
    label, clock = _make_label("a" * 20)
    _run(label, clock, PAUSE + 1.0)
    label.hideEvent(None)
    assert not label._timer.isActive()

    label, clock = _make_label("a" * 20)
    _run(label, clock, PAUSE + 1.0)
    label.minimized = True
    at = label._offset
    _run(label, clock, 2)
    assert label._offset == at
    label.minimized = False
    _run(label, clock, 0.5)
    assert label._offset > at
