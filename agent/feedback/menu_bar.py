"""macOS menu bar status icon using rumps (runs in a separate process)."""

from __future__ import annotations

import logging
import multiprocessing
from typing import Callable

logger = logging.getLogger(__name__)


def _run_menu_bar_app(
    state_queue: multiprocessing.Queue,
    command_queue: multiprocessing.Queue,
    port: int,
    cameras: list[int],
):
    """Entry point for the menu bar subprocess."""
    import rumps
    import webbrowser

    def _make_camera_callback(idx: int):
        def callback(_):
            command_queue.put({"type": "set_camera", "index": idx})
        return callback

    class AgentMenuBar(rumps.App):
        def __init__(self):
            super().__init__("", icon=None, quit_button=None)
            self.title = "\U0001F7E2"  # Green circle
            self._port = port

            menu_items = [rumps.MenuItem("Open Chat", callback=self._open_chat)]

            if cameras:
                camera_menu = rumps.MenuItem("Select Camera")
                for idx in cameras:
                    camera_menu.add(
                        rumps.MenuItem(f"Camera {idx}", callback=_make_camera_callback(idx))
                    )
                menu_items.append(camera_menu)

            menu_items += [None, rumps.MenuItem("Quit Agent", callback=self._quit)]
            self.menu = menu_items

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

    def __init__(self, port: int = 8420, cameras: list[int] | None = None):
        self._port = port
        self._cameras = cameras or []
        self._process: multiprocessing.Process | None = None
        self._state_queue: multiprocessing.Queue = multiprocessing.Queue()
        self._command_queue: multiprocessing.Queue = multiprocessing.Queue()

    def start(self) -> None:
        self._process = multiprocessing.Process(
            target=_run_menu_bar_app,
            args=(self._state_queue, self._command_queue, self._port, self._cameras),
            daemon=True,
        )
        self._process.start()
        logger.info("Menu bar icon started")

    def poll_command(self) -> dict | None:
        """Return the next pending command from the menu bar, or None."""
        try:
            return self._command_queue.get_nowait()
        except Exception:
            return None

    def stop(self) -> None:
        if self._process and self._process.is_alive():
            self._process.terminate()
            self._process.join(timeout=2)

    def update_state(self, state: str) -> None:
        try:
            self._state_queue.put_nowait(state)
        except Exception:
            pass
