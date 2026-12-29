"""Windows-only window helpers, guarded so importing this module is safe anywhere.

Everything here is best-effort and reports what it did. On non-Windows platforms
the functions are inert and return a short reason, so a Linux layout preview can
still run the same HUD code. The Windows calls are the documented Win32 extended
window styles:

* ``WS_EX_LAYERED``      - required for alpha and transparency.
* ``WS_EX_TRANSPARENT``  - clicks pass through to the window underneath.
* ``WS_EX_NOACTIVATE``   - the window never takes focus.
* ``WS_EX_TOOLWINDOW``   - keeps the strip out of the taskbar and Alt+Tab.

Click-through is *not* claimed to work over a true exclusive-fullscreen game
surface; that limitation is documented rather than promised.
"""

import ctypes
import ctypes.wintypes
import sys
import threading

IS_WINDOWS = sys.platform == 'win32'

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000

GA_ROOT = 2
WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
_MODIFIERS = {'alt': MOD_ALT, 'ctrl': MOD_CONTROL, 'control': MOD_CONTROL, 'shift': MOD_SHIFT}
_HOTKEY_ID = 0xB17


def parse_hotkey(spec):
    """Parse ``"ctrl+alt+h"`` into ``(modifier_flags, virtual_key)``.

    Raises :class:`ValueError` for an unsupported or malformed accelerator.
    """
    parts = [part.strip().lower() for part in str(spec).split('+') if part.strip()]
    if not parts:
        raise ValueError('Empty hotkey')
    modifiers = 0
    key = None
    for part in parts:
        if part in _MODIFIERS:
            modifiers |= _MODIFIERS[part]
        elif key is None:
            key = part
        else:
            raise ValueError('Hotkey needs exactly one non-modifier key')
    if key is None:
        raise ValueError('Hotkey needs a non-modifier key')
    if len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    elif key.startswith('f') and key[1:].isdecimal() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    elif key == 'space':
        vk = 0x20
    else:
        raise ValueError(f'Unsupported hotkey key: {key}')
    return modifiers, vk


class GlobalHotkey:
    """A best-effort system-wide hotkey that works while Zwift has focus.

    The listener thread polls ``PeekMessageW``; the callback is invoked from
    that thread, so callers must marshal to their own UI thread. Failures to
    register (for example when another program owns the sequence) are reported
    through :attr:`status` rather than raised.
    """

    def __init__(self, spec='ctrl+alt+h', callback=None):
        self.spec = spec
        self.callback = callback or (lambda: None)
        self.status = 'unsupported: not Windows'
        self.modifiers = 0
        self.vk = 0
        self._thread = None
        self._stopped = threading.Event()
        self._ready = threading.Event()

    def start(self):
        if not IS_WINDOWS:
            return self
        try:
            self.modifiers, self.vk = parse_hotkey(self.spec)
        except ValueError as error:
            self.status = f'unsupported: {error}'
            return self
        self._thread = threading.Thread(target=self._run, name='rideworks-live-hotkey', daemon=True)
        self.status = 'registration pending'
        self._thread.start()
        self._ready.wait(timeout=2)
        return self

    def _run(self):  # pragma: no cover - Windows only
        user32 = _user32()
        if not user32.RegisterHotKey(None, _HOTKEY_ID, self.modifiers | MOD_NOREPEAT, self.vk):
            self.status = f'unavailable: {ctypes.WinError()}'
            self._ready.set()
            return
        self.status = 'ok'
        self._ready.set()
        try:
            message = ctypes.wintypes.MSG()
            while not self._stopped.is_set():
                if user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                    if message.message == WM_HOTKEY:
                        try:
                            self.callback()
                        except Exception:
                            pass
                    user32.TranslateMessage(ctypes.byref(message))
                    user32.DispatchMessageW(ctypes.byref(message))
                else:
                    self._stopped.wait(0.05)
        finally:
            user32.UnregisterHotKey(None, _HOTKEY_ID)

    def stop(self):
        self._stopped.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=2)


class _RECT(ctypes.Structure):
    _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                ('right', ctypes.c_long), ('bottom', ctypes.c_long)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [('cbSize', ctypes.c_ulong), ('rcMonitor', _RECT),
                ('rcWork', _RECT), ('dwFlags', ctypes.c_ulong)]


def _user32():
    return ctypes.windll.user32


def _hwnd(window):
    handle = int(window.winfo_id())
    if not handle:
        return 0
    try:
        root = _user32().GetAncestor(ctypes.c_void_p(handle), GA_ROOT)
        return int(root) or handle
    except Exception:
        return handle


def release_initial_focus(*windows):
    # Tk can activate the first wrapper even while withdrawn. Let Windows
    # return focus to the previous app before presenting the strip.
    user32 = _user32()
    for window in windows:
        hwnd = _hwnd(window)
        if hwnd and user32.GetForegroundWindow() == hwnd:
            user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
            user32.ShowWindow(hwnd, 0)  # SW_HIDE


def make_click_through(window):
    """Apply click-through, no-activate and tool-window styles.

    Returns ``"ok"`` on success, or ``"unsupported: <reason>"`` otherwise.
    """
    if not IS_WINDOWS:
        return 'unsupported: not Windows'
    try:
        user32 = _user32()
        hwnd = _hwnd(window)
        if not hwnd:
            return 'unsupported: no window handle'
        set_long = getattr(user32, 'SetWindowLongPtrW', None) or user32.SetWindowLongW
        style = user32.GetWindowLongW(ctypes.c_void_p(hwnd), GWL_EXSTYLE)
        needs_alpha = not style & WS_EX_LAYERED
        style &= ~WS_EX_APPWINDOW
        style |= WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        set_long(ctypes.c_void_p(hwnd), GWL_EXSTYLE, style)
        if user32.GetWindowLongW(ctypes.c_void_p(hwnd), GWL_EXSTYLE) != style:
            raise ctypes.WinError()
        if needs_alpha and not user32.SetLayeredWindowAttributes(ctypes.c_void_p(hwnd), 0, 255, 2):
            raise ctypes.WinError()
        return 'ok'
    except Exception as error:  # pragma: no cover - Windows only
        return f'unsupported: {error}'


def monitor_bounds(index):
    """Return ``(left, top, right, bottom)`` for a monitor index, else ``None``."""
    if not IS_WINDOWS:
        return None
    try:
        user32 = _user32()
        monitors = []

        def callback(hmonitor, hdc, rect, data):
            monitors.append(hmonitor)
            return 1

        enum_proc = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                                       ctypes.POINTER(_RECT), ctypes.c_ssize_t)
        user32.EnumDisplayMonitors(0, 0, enum_proc(callback), 0)
        if not monitors:
            return None
        hmonitor = monitors[index] if 0 <= index < len(monitors) else monitors[0]
        info = _MONITORINFO()
        info.cbSize = ctypes.sizeof(_MONITORINFO)
        if not user32.GetMonitorInfoW(ctypes.c_void_p(hmonitor), ctypes.byref(info)):
            return None
        rect = info.rcWork
        return rect.left, rect.top, rect.right, rect.bottom
    except Exception:  # pragma: no cover - Windows only
        return None
