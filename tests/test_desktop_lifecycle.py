"""Simulate window lifetime and idle connections without launching an app."""
import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch, Mock

from fastapi import WebSocketDisconnect

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


from services.window_lifetime import TITLE, WindowLifetime, Windows


class Window:
    headers = {"origin": "http://127.0.0.1:48732"}

    def __init__(self):
        self.closed = asyncio.Event()

    async def accept(self):
        pass

    async def receive_text(self):
        await self.closed.wait()
        raise WebSocketDisconnect()


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    def test_window_open_without_websockets_or_heartbeats(self):
        life = WindowLifetime()
        for now in (0, 2, 35, 91, 600, 1800):
            self.assertFalse(life.should_exit(True, 0, now))
        self.assertFalse(life.should_exit(False, 0, 1801))
        self.assertTrue(life.should_exit(False, 0, 1803))

    def test_native_window_survives_reload_and_minimize(self):
        gui, process = Mock(), Mock()
        gui.EnumWindows.side_effect = lambda visit, data: visit(105, data)
        gui.GetClassName.return_value = "Chrome_WidgetWin_1"
        gui.GetWindowText.return_value = TITLE
        process.GetWindowThreadProcessId.return_value = (5, 20)
        with patch.dict(sys.modules, win32gui=gui, win32process=process):
            windows = Windows()
            self.assertTrue(windows.present())
            gui.IsWindowVisible.return_value = False
            gui.GetWindowText.return_value = ""
            self.assertTrue(windows.present())
            gui.IsWindow.return_value = False
            self.assertFalse(windows.present())

    def test_refresh_and_multiple_pages_when_titles_hidden(self):
        life = WindowLifetime()
        life.page("first", True, 0)
        life.page("second", True, 1)
        life.page("first", False, 2)
        self.assertFalse(life.should_exit(False, 0, 5))
        life.page("second", False, 6)
        self.assertFalse(life.should_exit(False, 0, 7))
        life.page("reloaded", True, 7.5)
        self.assertFalse(life.should_exit(False, 0, 15))
        life.page("reloaded", False, 17)
        self.assertTrue(life.should_exit(False, 0, 20))

    def test_signal_fallback_and_crash_timeout(self):
        life = WindowLifetime()
        for now in range(0, 300, 10):
            life.page("first", True, now)
            self.assertFalse(life.should_exit(None, 0, now+5))
        self.assertTrue(life.should_exit(None, 0, 400))

    def test_pagehide_does_not_override_live_window(self):
        life = WindowLifetime()
        life.page("first", True, 0)
        life.page("first", False, 1)
        self.assertFalse(life.should_exit(True, 0, 120))
        self.assertFalse(life.should_exit(False, 0, 121))
        self.assertTrue(life.should_exit(False, 0, 123))

    async def test_disconnect_wakes_idle_task_stream(self):
        from main import websocket_endpoint, bus
        ws = Window()
        ws.headers = {"origin": "http://127.0.0.1:48732", "host": "127.0.0.1:48732"}
        ws.send_json = AsyncMock()
        ws.closed.set()
        await asyncio.wait_for(websocket_endpoint(ws, "idle"), timeout=1)
        self.assertFalse(bus._subscribers["idle"])
