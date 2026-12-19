"""Desktop lifetime is independent of search streams and health polling."""
from threading import Lock

TITLE = "Taskey · Travel planner for Windows"


class WindowLifetime:
    def __init__(self):
        self.lock = Lock()
        self.pages: dict[str, float] = {}
        self.last_close: float | None = None
        self.last_native: float | None = None
        self.last_signal: float | None = None

    def page(self, page_id: str, opened: bool, now: float):
        with self.lock:
            self.pages = {key: stamp for key, stamp in self.pages.items() if now - stamp < 90}
            if opened:
                self.pages[page_id] = now
                self.last_signal = now
                self.last_close = None
            else:
                self.pages.pop(page_id, None)
                if not self.pages:
                    self.last_close = now

    def should_exit(self, native: bool | None, started: float, now: float) -> bool:
        """None means Windows could not enumerate this desktop."""
        with self.lock:
            if native:
                self.last_native = now
                return False
            if self.last_native is not None and now - self.last_native < 2:
                return False
            if self.last_close is not None and not self.pages:
                return now - self.last_close >= 2
            # If Windows actually saw the app and has now lost the last
            # window, a crashed renderer need not send a final pagehide.
            if native is False and self.last_native is not None:
                if self.last_signal is None or self.last_signal <= self.last_native:
                    return True
            # Secondary path for environments that hide native window titles.
            # Never treat one missing signal or a socket failure as an exit.
            return now - max(started, self.last_signal or 0, self.last_native or 0) >= 90


class Windows:
    """Retain a matched HWND across reloads, minimization and title changes."""
    def __init__(self):
        self.handles: dict[int, int] = {}

    def present(self) -> bool | None:
        try:
            import win32gui
            from win32process import GetWindowThreadProcessId

            current = {}
            for handle, pid in self.handles.items():
                if win32gui.IsWindow(handle) and GetWindowThreadProcessId(handle)[1] == pid:
                    current[handle] = pid

            if current:
                self.handles = current
                return True

            def collect(handle, _):
                if handle in current or not win32gui.IsWindowVisible(handle):
                    return
                if (win32gui.GetClassName(handle).startswith("Chrome_WidgetWin") and
                        TITLE in win32gui.GetWindowText(handle)):
                    current[handle] = GetWindowThreadProcessId(handle)[1]

            win32gui.EnumWindows(collect, None)
            self.handles = current
            return bool(current)
        except Exception:
            # A window can disappear between enumeration and GetWindowText.
            return None
