# SPDX-License-Identifier: GPL-3.0-or-later
"""One running copy of the packaged app per data folder (the editor's choice: every copy shares the same settings,
levels and backup, and two copies writing them at once could spoil a build or an install).

The guard is an operating system lock on the file app.lock in the data folder (msvcrt.locking on Windows, fcntl.flock
elsewhere), held for as long as the app runs. The system lets go of it when the process ends in any way, so a crash
leaves no stale lock: the file may stay, but nothing holds it. Beside it, running.json says where the running copy
answers ({"pid", "url"}), so a second start can bring the user there; it is only read when the lock is held by
another process, so an old running.json of a crashed copy is never trusted.
"""
import json
import os
import sys
from pathlib import Path

LOCK = "app.lock"
INFO = "running.json"


class Guard:
    """acquire() -> True when this process now holds the lock; else running() says where the other copy is."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self._fh = None

    def acquire(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        fh = open(self.folder / LOCK, "a+b")
        try:
            if sys.platform == "win32":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self._fh = fh
        return True

    def announce(self, url):
        """Record where this copy answers (after acquire)."""
        f = self.folder / INFO
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps({"pid": os.getpid(), "url": url}) + "\n", encoding="utf-8")
        os.replace(tmp, f)

    def running(self):
        """{"pid", "url"} of the copy that holds the lock, as it announced it, or {} if it has not said yet."""
        try:
            d = json.loads((self.folder / INFO).read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def release(self):
        if self._fh is not None:
            try:
                (self.folder / INFO).unlink(missing_ok=True)
            except OSError:
                pass
            self._fh.close()                             # closing the handle lets go of the lock
            self._fh = None


def bring_to_front(pid, title):
    """Windows: show and bring forward the visible top-level window titled title that belongs to process pid. Returns
    True if one was found. macOS: bring the app with that process id forward (title is not used; AppKit comes with the
    packaged app's window library). Elsewhere it does nothing and returns False."""
    if not pid:
        return False
    if sys.platform == "darwin":
        try:
            import AppKit
            other = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(int(pid))
            return bool(other is not None and other.activateWithOptions_(
                AppKit.NSApplicationActivateAllWindows | AppKit.NSApplicationActivateIgnoringOtherApps))
        except Exception:                                # noqa: BLE001 (no AppKit, or no desktop session)
            return False
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    found = []
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == int(pid) and user32.IsWindowVisible(hwnd):
            n = user32.GetWindowTextLengthW(hwnd)
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if buf.value == title:
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(proto(each), 0)
    if not found:
        return False
    if user32.IsIconic(found[0]):
        user32.ShowWindow(found[0], 9)                   # SW_RESTORE
    user32.SetForegroundWindow(found[0])
    return True


def tell(title, text):
    """A plain message without a window of the app's own: a message box on Windows, an alert on macOS (osascript,
    part of the system; the texts are passed as arguments, not as script), else the terminal."""
    if sys.platform == "darwin":
        try:
            import subprocess
            r = subprocess.run(["/usr/bin/osascript", "-e", "on run argv", "-e",
                                "display alert (item 1 of argv) message (item 2 of argv)", "-e", "end run",
                                str(title), str(text)], capture_output=True, timeout=300)
            if r.returncode == 0:
                return
        except Exception:                                # noqa: BLE001
            pass
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, title, 0x40)   # MB_ICONINFORMATION
            return
        except Exception:                                # noqa: BLE001
            pass
    print(text, file=sys.stderr, flush=True)


def second_start_text(title, folder):
    where = "in the Dock" if sys.platform == "darwin" else "on the taskbar"
    return (f"{title} is already open. Switch to its window (it may be {where}). The editor runs one copy at a "
            f"time, because every copy uses the same settings, levels and game backup in {folder}.")
