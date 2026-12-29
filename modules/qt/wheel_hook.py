"""
modules/qt/wheel_hook.py
Hook souris bas niveau Win32 (WH_MOUSE_LL) pour router WM_MOUSEWHEEL
vers un QComboBox même quand une autre fenêtre Qt est active.

Windows attend la réponse d'un tel hook avant de déplacer le pointeur, dans
toutes les fenêtres du système, et cette réponse est du Python : un encodage
d'image qui garde le verrou de Python (GIL) freinerait la souris partout. Le
hook n'est donc posé que lorsqu'il sert : curseur sur un combo réellement
visible, dans une fenêtre inactive (WheelHook._update_hook).
"""

import ctypes
import ctypes.wintypes
import threading

from PySide6.QtCore import QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication

WH_MOUSE_LL   = 14
WM_MOUSEWHEEL = 0x020A
WM_QUIT       = 0x0012
WM_APP        = 0x8000   # réveille le thread du hook, voir WheelHook._run
HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_longlong, ctypes.c_int,
                               ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM)

_CallNextHookEx = ctypes.windll.user32.CallNextHookEx
_CallNextHookEx.restype  = ctypes.c_longlong
_CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int,
                             ctypes.wintypes.WPARAM, ctypes.wintypes.LPARAM]

class _MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt",          ctypes.wintypes.POINT),
        ("mouseData",   ctypes.wintypes.DWORD),
        ("flags",       ctypes.wintypes.DWORD),
        ("time",        ctypes.wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


# Instance propre à ce module : poser restype/argtypes sur ctypes.windll.user32
# changerait ces fonctions pour tout le process.
_user32 = ctypes.WinDLL("user32")
_user32.WindowFromPoint.restype  = ctypes.wintypes.HWND
_user32.WindowFromPoint.argtypes = [ctypes.wintypes.POINT]
_user32.GetAncestor.restype      = ctypes.wintypes.HWND
_user32.GetAncestor.argtypes     = [ctypes.wintypes.HWND, ctypes.wintypes.UINT]
GA_ROOT = 2
# Poignée de hook sur 64 bits : tronquée sans ces déclarations
_SetWindowsHookEx = _user32.SetWindowsHookExW
_SetWindowsHookEx.restype    = ctypes.c_void_p
_SetWindowsHookEx.argtypes   = [ctypes.c_int, HOOKPROC, ctypes.wintypes.HINSTANCE,
                                ctypes.wintypes.DWORD]
_UnhookWindowsHookEx = _user32.UnhookWindowsHookEx
_UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]


def _root_window_at(gx, gy):
    """Fenêtre de premier niveau réellement visible sous ce point écran (vrai
    Z-order de Windows), ou None. QApplication.widgetAt() ne connaît que les
    fenêtres Qt : une fenêtre d'un autre programme, ou une fenêtre native ouverte
    par l'appli elle-même dans son process (boîte Ouvrir, assistant d'impression,
    pilote de scanner), lui échappe."""
    hwnd = _user32.WindowFromPoint(ctypes.wintypes.POINT(gx, gy))
    if not hwnd:
        return None
    return _user32.GetAncestor(hwnd, GA_ROOT) or hwnd


class WheelHook:
    """
    Hook souris global Win32. Quand WM_MOUSEWHEEL est détecté et que la souris
    est sur l'un des targets enregistrés, simule un wheelEvent Qt sur ce widget.
    Le thread du hook reste en attente ; le hook n'est posé que tant que
    _wanted est vrai.
    """

    def __init__(self, target):
        self._targets = [target]
        self._hook    = None
        self._proc    = None
        self._thread  = None
        self._ready   = threading.Event()   # le thread peut recevoir des messages
        self._wanted  = False               # le hook doit être posé
        # File thread-safe pour passer les données au thread Qt
        self._pending = []
        self._lock    = threading.Lock()
        # Défilement fin (pavé tactile : crans inférieurs à 120) cumulé jusqu'à
        # un cran entier, dans un sens comme dans l'autre.
        self._wheel_accum = 0
        # Timer Qt pour drainer la file dans le thread principal
        self._timer = QTimer()
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._on_timer)

    def install(self):
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._timer.start()

    def uninstall(self):
        self._timer.stop()
        if self._thread is not None:
            ctypes.windll.user32.PostThreadMessageW(self._thread.ident, WM_QUIT, 0, 0)

    def _on_timer(self):
        self._drain()
        self._update_hook()

    def _update_hook(self):
        """Pose ou retire le hook selon la place du curseur. Relu à chaque
        passage du timer plutôt qu'à l'entrée et à la sortie du combo : une
        fenêtre qui s'ouvre ou se ferme sous un curseur immobile, ou un combo
        détruit, ne laisse jamais le hook dans un mauvais état."""
        pos = QCursor.pos()
        wanted = any(self._needs_hook(target, pos) for target in list(self._targets))
        if wanted == self._wanted:
            return
        self._wanted = wanted
        # Thread pas encore prêt : il lit _wanted en démarrant
        if self._ready.is_set():
            ctypes.windll.user32.PostThreadMessageW(self._thread.ident, WM_APP, 0, 0)

    @staticmethod
    def _needs_hook(target, gpos):
        """Vrai si la molette sur `target` a besoin du hook : curseur dessus,
        aucune autre fenêtre par-dessus, et fenêtre inactive (Qt livre lui-même
        la molette à la fenêtre active)."""
        try:
            if not target.isVisible() or not target.rect().contains(target.mapFromGlobal(gpos)):
                return False
            top = target.window()
            return (top is not QApplication.activeWindow()
                    and _root_window_at(gpos.x(), gpos.y()) == int(top.winId()))
        except RuntimeError:
            return False  # widget C++ déjà détruit

    # ── thread du hook — doit être ULTRA rapide ───────────────────────────────
    def _run(self):
        def hook_proc(nCode, wParam, lParam):
            if nCode >= 0 and wParam == WM_MOUSEWHEEL:
                ms    = ctypes.cast(lParam, ctypes.POINTER(_MSLLHOOKSTRUCT)).contents
                delta = ctypes.c_short(ms.mouseData >> 16).value
                with self._lock:
                    self._pending.append((ms.pt.x, ms.pt.y, delta))
            return _CallNextHookEx(self._hook, nCode, wParam, lParam)

        self._proc = HOOKPROC(hook_proc)
        msg = ctypes.wintypes.MSG()
        # Crée la file de messages du thread : PostThreadMessageW échoue sans elle
        ctypes.windll.user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        self._ready.set()
        while True:
            self._apply_wanted()
            r = ctypes.windll.user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if r == 0 or r == -1:
                break
            ctypes.windll.user32.TranslateMessage(ctypes.byref(msg))
            ctypes.windll.user32.DispatchMessageW(ctypes.byref(msg))

        self._wanted = False
        self._apply_wanted()

    def _apply_wanted(self):
        """Pose ou retire le hook, dans son thread : Windows l'appelle depuis
        la boucle de messages du thread qui l'a posé."""
        if self._wanted and not self._hook:
            self._hook = _SetWindowsHookEx(WH_MOUSE_LL, self._proc, None, 0)
        elif self._hook and not self._wanted:
            _UnhookWindowsHookEx(self._hook)
            self._hook = None

    # ── thread Qt — traite les événements en attente ──────────────────────────
    def _drain(self):
        with self._lock:
            events = self._pending[:]
            self._pending.clear()
        for gx, gy, delta in events:
            try:
                self._dispatch(gx, gy, delta)
            except RuntimeError:
                # Widget C++ déjà détruit (ex: panel2 fermé)
                pass

    def register(self, target):
        if target not in self._targets:
            self._targets.append(target)

    def unregister(self, target):
        try:
            self._targets.remove(target)
        except ValueError:
            pass

    def _dispatch(self, gx, gy, delta):
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        gpos = QPoint(gx, gy)
        # Fenêtre modale ApplicationModal : bloquer tout
        widget_at = QApplication.widgetAt(gpos)
        if widget_at is not None:
            top = widget_at.window()
            if top is not None and top.windowModality() == Qt.ApplicationModal:
                return
        for target in list(self._targets):
            if target is None or not target.isVisible():
                continue
            lpos = target.mapFromGlobal(gpos)
            if not target.rect().contains(lpos):
                continue
            # Toute autre fenêtre posée sur le combo (autre programme, fenêtre
            # native ou Qt de l'appli, liste déroulante) garde sa molette. Les
            # tooltips (OverlayTooltip) sont des enfants sans fenêtre Windows
            # propre : ils ne changent pas la fenêtre racine.
            if _root_window_at(gx, gy) != int(target.window().winId()):
                continue
            # int() tronque vers zéro, contrairement à // : un petit
            # mouvement compte autant vers le haut que vers le bas.
            self._wheel_accum += delta
            steps = int(self._wheel_accum / 120)
            self._wheel_accum -= steps * 120
            if steps == 0:
                break
            angle = QPoint(0, steps * 120)
            event = QWheelEvent(
                QPointF(lpos), QPointF(gpos),
                QPoint(0, 0), angle,
                Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False
            )
            if hasattr(target, 'wheel_from_hook'):
                target.wheel_from_hook(event)
            else:
                QApplication.sendEvent(target, event)
            break  # Un seul target par événement (la souris ne peut être que sur un)
