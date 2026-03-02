"""Unified screen perception — combines all Eyes components into ScreenContext."""

from __future__ import annotations

import asyncio
import logging

from agent.eyes.ax_tree import AccessibilityTree
from agent.eyes.change_detector import ChangeDetector
from agent.eyes.ocr import OCREngine
from agent.eyes.screen_capture import ScreenCapture
from agent.eyes.window_manager import WindowManager
from agent.models import ScreenContext

logger = logging.getLogger(__name__)


class ScreenPerception:
    """Combines screen capture, OCR, window enumeration, and AX tree into a unified context."""

    def __init__(
        self,
        capture: ScreenCapture | None = None,
        window_manager: WindowManager | None = None,
        ocr: OCREngine | None = None,
        ax_tree: AccessibilityTree | None = None,
        change_detector: ChangeDetector | None = None,
    ):
        self.capture = capture or ScreenCapture()
        self.window_manager = window_manager or WindowManager()
        self.ocr = ocr or OCREngine()
        self.ax_tree = ax_tree or AccessibilityTree()
        self.change_detector = change_detector or ChangeDetector()
        self._last_frame: bytes | None = None

    async def capture_context(
        self,
        include_screenshot: bool = True,
        include_ocr: bool = True,
        include_ax_tree: bool = True,
    ) -> ScreenContext:
        """Capture a complete screen context with all available information."""
        # Run independent captures concurrently
        tasks = {}

        if include_screenshot:
            tasks["screenshot"] = asyncio.create_task(self.capture.capture_full_screen())

        # Window enumeration is synchronous but fast
        windows = self.window_manager.get_windows()
        frontmost = windows[0] if windows else None

        # Wait for screenshot
        screenshot_bytes = b""
        if "screenshot" in tasks:
            screenshot_bytes = await tasks["screenshot"]
            self._last_frame = screenshot_bytes

        # Run OCR and AX tree after we have the screenshot
        ocr_task = None
        ax_task = None

        if include_ocr and screenshot_bytes:
            ocr_task = asyncio.create_task(self.ocr.recognize(screenshot_bytes))

        if include_ax_tree and frontmost and frontmost.pid:
            ax_task = asyncio.create_task(
                asyncio.to_thread(self.ax_tree.get_tree, frontmost.pid)
            )

        visible_text = []
        if ocr_task:
            visible_text = await ocr_task

        ui_elements = []
        if ax_task:
            ui_elements = await ax_task

        return ScreenContext(
            active_app=frontmost.app_name if frontmost else "",
            window_title=frontmost.title if frontmost else "",
            visible_text=visible_text,
            ui_elements=ui_elements,
            screenshot_bytes=screenshot_bytes,
            window_list=windows,
        )

    async def has_changed(self, threshold: float = 0.05) -> bool:
        """Check if the screen has changed since the last capture."""
        if self._last_frame is None:
            return True

        current = await self.capture.capture_full_screen()
        changed = self.change_detector.has_significant_change(
            self._last_frame, current, threshold
        )
        self._last_frame = current
        return changed
