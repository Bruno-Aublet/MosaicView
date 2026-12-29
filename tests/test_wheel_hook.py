"""Hook souris de la molette du combo des langues (modules/qt/wheel_hook.py) :
posé seulement quand il sert. Windows attend sa réponse à chaque mouvement de
souris, dans toutes les fenêtres : posé en permanence, il freine le pointeur
pendant une compression."""
import threading
import time
from types import SimpleNamespace

from tests.ast_loader import load


class _Window:
    def winId(self):
        return 7


class _Combo:
    def __init__(self, window, visible=True, inside=True, destroyed=False):
        self._window, self._visible, self._inside, self._destroyed = (
            window, visible, inside, destroyed)

    def isVisible(self):
        if self._destroyed:
            raise RuntimeError("Internal C++ object already deleted.")
        return self._visible

    def rect(self):
        return SimpleNamespace(contains=lambda _pos: self._inside)

    def mapFromGlobal(self, pos):
        return pos

    def window(self):
        return self._window


class _Win32:
    """user32 simulé : file de messages réelle, hook compté."""

    def __init__(self):
        self.posted = threading.Semaphore(0)
        self.messages, self.calls = [], []

    def PostThreadMessageW(self, _thread, message, _w, _l):
        self.messages.append(message)
        self.posted.release()

    def PeekMessageW(self, *_args):
        return 0

    def GetMessageW(self, *_args):
        self.posted.acquire()
        return 0 if self.messages.pop(0) == 0x0012 else 1

    def TranslateMessage(self, _msg):
        pass

    DispatchMessageW = TranslateMessage


def _hook(targets, active=None, window_under_cursor=7):
    win32 = _Win32()
    ctypes = SimpleNamespace(
        windll=SimpleNamespace(user32=win32), byref=lambda x: x,
        wintypes=SimpleNamespace(MSG=lambda: None))
    timer = SimpleNamespace(setInterval=lambda _ms: None, start=lambda: None, stop=lambda: None,
                            timeout=SimpleNamespace(connect=lambda _slot: None))
    ns = load("wheel_hook.py", {"WheelHook"}, ctypes=ctypes, threading=threading,
              QTimer=lambda: timer, HOOKPROC=lambda f: f, WM_MOUSEWHEEL=0x020A, WM_QUIT=0x0012,
              WM_APP=0x8000, WH_MOUSE_LL=14, _MSLLHOOKSTRUCT=None, _CallNextHookEx=None,
              QCursor=SimpleNamespace(pos=lambda: SimpleNamespace(x=lambda: 1, y=lambda: 1)),
              QApplication=SimpleNamespace(activeWindow=lambda: active),
              _root_window_at=lambda _x, _y: window_under_cursor,
              _SetWindowsHookEx=lambda *_a: win32.calls.append("posé") or 99,
              _UnhookWindowsHookEx=lambda _h: win32.calls.append("retiré"))
    hook = ns["WheelHook"](targets[0])
    for target in targets[1:]:
        hook.register(target)
    return hook, win32


def test_hook_wanted_only_over_a_visible_combo_of_an_inactive_window():
    window = _Window()

    def wanted(combo, **kwargs):
        hook, _win32 = _hook([combo], **kwargs)
        hook._update_hook()
        return hook._wanted

    assert wanted(_Combo(window))
    assert not wanted(_Combo(window, inside=False))
    assert not wanted(_Combo(window, visible=False))
    assert not wanted(_Combo(window), active=window)            # Qt livre la molette
    assert not wanted(_Combo(window), window_under_cursor=8)    # autre fenêtre par-dessus
    assert not wanted(_Combo(window, destroyed=True))
    hook, _win32 = _hook([_Combo(window, destroyed=True), _Combo(window)])
    hook._update_hook()
    assert hook._wanted                                         # second panneau


def test_hook_is_set_then_removed_by_its_own_thread():
    combo = _Combo(_Window(), inside=False)
    hook, win32 = _hook([combo])

    def wait_for(calls):
        end = time.monotonic() + 5
        while win32.calls != calls and time.monotonic() < end:
            time.sleep(0.005)
        assert win32.calls == calls

    hook.install()
    assert hook._ready.wait(5)
    hook._update_hook()
    assert win32.calls == [] and win32.messages == []   # curseur ailleurs : rien n'est posé
    combo._inside = True
    hook._update_hook()
    hook._update_hook()
    wait_for(["posé"])
    combo._inside = False
    hook._update_hook()
    wait_for(["posé", "retiré"])
    combo._inside = True
    hook._update_hook()
    wait_for(["posé", "retiré", "posé"])
    hook.uninstall()                                    # jamais laissé posé à l'arrêt
    hook._thread.join(5)
    assert not hook._thread.is_alive()
    assert win32.calls == ["posé", "retiré", "posé", "retiré"]
