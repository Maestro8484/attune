"""One Attune window per settings folder (2026-12-19, TODO.md row 79).

Two copies open on the same settings folder both write settings.json and the same library.
Measured with two writers at full speed on a scratch folder: 130 of 600 setting saves failed
(_build-log/vetting/two-copies.txt). So the second copy does not start: it asks the first
to come forward and closes.

How, all of it Windows' own machinery and nothing on disk:

  * a named mutex says "a copy holds this settings folder". Windows releases it when the
    process ends, however it ends, so a crash never leaves a stale lock behind;
  * a named event is the doorbell. The first copy waits on it; a second copy rings it and
    exits. The first copy then brings ITS OWN window forward, so nothing has to guess
    which window is which by its title.

Both names carry a hash of the settings folder, so a copy started on another folder (a
test copy with its own APPDATA) is a different Attune and starts normally.

Anything here that fails lets Attune start: a lock that cannot be asked for is never a
reason to refuse to open.
"""
import hashlib
import os
import threading

ERROR_ALREADY_EXISTS = 183
EVENT_MODIFY_STATE = 0x0002
SYNCHRONIZE = 0x00100000
SW_RESTORE = 9
ASFW_ANY = 0xFFFFFFFF


def names(config_dir):
    """(mutex name, event name) for a settings folder. `Local\\` keeps them to this login
    session, so two people signed in to one PC each get their own Attune."""
    key = hashlib.sha1(os.path.normcase(os.path.abspath(config_dir)).encode("utf-8")).hexdigest()[:16]
    return ("Local\\Attune-open-" + key, "Local\\Attune-come-forward-" + key)


def _k32():
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = wintypes.HANDLE
    k.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    k.CreateEventW.restype = wintypes.HANDLE
    k.CreateEventW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
    k.OpenEventW.restype = wintypes.HANDLE
    k.OpenEventW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    k.SetEvent.argtypes = (wintypes.HANDLE,)
    k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    return k


class Held:
    """What the first copy keeps for as long as it runs: the lock and the doorbell."""

    def __init__(self, mutex, event):
        self.mutex, self.event = mutex, event


def first_copy(config_dir):
    """Take the lock for this settings folder.

    Returns a Held when this is the only copy (keep it for the life of the process), or
    None when another copy already holds it; in that case the other copy has been asked to
    come forward and the caller should simply exit. On anything but Windows, or if Windows
    will not answer, returns a Held with nothing in it: Attune starts as it always did."""
    if os.name != "nt":
        return Held(None, None)
    try:
        import ctypes
        k = _k32()
        mutex_name, event_name = names(config_dir)
        mutex = k.CreateMutexW(None, False, mutex_name)
        already = ctypes.get_last_error() == ERROR_ALREADY_EXISTS
        if not mutex:
            return Held(None, None)
        if already:
            k.CloseHandle(mutex)
            _ring(k, event_name)
            return None
        event = k.CreateEventW(None, False, False, event_name)      # auto-reset, not yet rung
        return Held(mutex, event or None)
    except Exception:
        return Held(None, None)


def _ring(k, event_name):
    """Ask the first copy to come forward. The copy the person just started is the one
    Windows lets choose the front window, so it hands that right on before it rings."""
    try:
        import ctypes
        ctypes.WinDLL("user32").AllowSetForegroundWindow(ASFW_ANY)
    except Exception:
        pass
    ev = k.OpenEventW(EVENT_MODIFY_STATE | SYNCHRONIZE, False, event_name)
    if ev:
        k.SetEvent(ev)
        k.CloseHandle(ev)


def answer(held, come_forward=None):
    """Start the first copy listening for the doorbell: each ring calls `come_forward`
    (default: bring this process's own window to the front). Returns the thread, or None
    when there is no doorbell to wait on."""
    if held is None or not held.event:
        return None
    call = come_forward or bring_own_window_forward

    def wait():
        k = _k32()
        while True:
            if k.WaitForSingleObject(held.event, 0xFFFFFFFF) != 0:      # not rung: the handle is gone
                return
            try:
                call()
            except Exception:
                pass

    t = threading.Thread(target=wait, name="come-forward", daemon=True)
    t.start()
    return t


def bring_own_window_forward():
    """Un-minimize and raise this process's own top-level window. Returns True if one was
    found. A window that is still being made is simply not found yet."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.WinDLL("user32", use_last_error=True)
    me = os.getpid()
    found = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == me and u.IsWindowVisible(hwnd) and u.GetWindowTextLengthW(hwnd) > 0 \
                and not u.GetWindow(hwnd, 4):                           # 4 = GW_OWNER: a main window has none
            found.append(hwnd)
        return True

    u.EnumWindows(proto(each), 0)
    for hwnd in found:
        if u.IsIconic(hwnd):
            u.ShowWindow(hwnd, SW_RESTORE)
        u.SetForegroundWindow(hwnd)
    return bool(found)
