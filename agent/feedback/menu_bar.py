"""macOS menu bar status icon using rumps (runs in a separate process)."""

from __future__ import annotations

import logging
import multiprocessing
from typing import Callable

logger = logging.getLogger(__name__)


def _run_menu_bar_app(state_queue: multiprocessing.Queue, port: int):
    """Entry point for the menu bar subprocess."""
    import rumps
    import webbrowser

    class AgentMenuBar(rumps.App):
        def __init__(self):
            super().__init__("", icon=None, quit_button=None)
            self.title = "\U0001F7E2"  # Green circle
            self.menu = [
                rumps.MenuItem("Open Chat", callback=self._open_chat),
                None,  # separator
                rumps.MenuItem("Quit Agent", callback=self._quit),
            ]
            self._port = port

        def _open_chat(self, _):
            webbrowser.open(f"http://127.0.0.1:{self._port}")

        def _quit(self, _):
            rumps.quit_application()

        @rumps.timer(1)
        def check_state(self, _):
            try:
                while not state_queue.empty():
                    state = state_queue.get_nowait()
                    icons = {
                        "idle": "\U0001F7E2",        # Green
                        "executing": "\U0001F7E1",    # Yellow
                        "planning": "\U0001F535",     # Blue
                        "error": "\U0001F534",        # Red
                        "stopped": "\u26AA",          # Gray
                        "user_active": "\U0001F534",  # Red
                    }
                    self.title = icons.get(state.lower(), "\u26AA")
            except Exception:
                pass

    app = AgentMenuBar()
    app.run()


class MenuBarIcon:
    """Manage the menu bar status icon in a subprocess."""

    def __init__(self, port: int = 8420):
        self._port = port
        self._process: multiprocessing.Process | None = None
        self._state_queue: multiprocessing.Queue = multiprocessing.Queue()

    def start(self) -> None:
        self._process = multiprocessing.Process(
            target=_run_menu_bar_app,
            args=(self._state_queue, self._port),
            daemon=True,
        )
        self._process.start()
        logger.info("Menu bar icon started")

    def stop(self) -> None:
        if self._process and self._process.is_alive():
            self._process.terminate()
            self._process.join(timeout=2)

    def update_state(self, state: str) -> None:
        try:
            self._state_queue.put_nowait(state)
        except Exception:
            pass
