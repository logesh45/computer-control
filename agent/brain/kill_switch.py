"""Kill switch monitor — dedicated thread listening for Cmd+Shift+Escape."""

from __future__ import annotations

import logging
import threading
from typing import Callable

from Quartz import (
    CGEventGetFlags,
    CGEventGetIntegerValueField,
    CGEventMaskBit,
    CGEventTapCreate,
    CFMachPortCreateRunLoopSource,
    CFRunLoopAddSource,
    CFRunLoopGetCurrent,
    CFRunLoopRun,
    CFRunLoopStop,
    kCGEventKeyDown,
    kCGEventFlagMaskCommand,
    kCGEventFlagMaskShift,
    kCGHIDEventTap,
    kCGHeadInsertEventTap,
    kCGEventTapOptionListenOnly,
    kCFRunLoopCommonModes,
)

logger = logging.getLogger(__name__)

# Escape key virtual keycode
_VK_ESCAPE = 0x35


class KillSwitchMonitor:
    """Monitor for Cmd+Shift+Escape kill switch on a dedicated thread.

    Uses CGEventTap with its own CFRunLoop to guarantee <100ms response time,
    independent of the asyncio event loop.
    """

    def __init__(self, callback: Callable[[], None]):
        self._callback = callback
        self._thread: threading.Thread | None = None
        self._run_loop = None
        self._running = False

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True, name="kill-switch")
        self._thread.start()
        logger.info("Kill switch monitor started (Cmd+Shift+Escape)")

    def stop(self) -> None:
        self._running = False
        if self._run_loop:
            CFRunLoopStop(self._run_loop)
        if self._thread:
            self._thread.join(timeout=2)

    def _run(self) -> None:
        def _event_callback(proxy, event_type, event, refcon):
            if event_type == kCGEventKeyDown:
                keycode = CGEventGetIntegerValueField(event, 9)  # kCGKeyboardEventKeycode
                flags = CGEventGetFlags(event)

                is_cmd = bool(flags & kCGEventFlagMaskCommand)
                is_shift = bool(flags & kCGEventFlagMaskShift)
                is_escape = keycode == _VK_ESCAPE

                if is_cmd and is_shift and is_escape:
                    logger.warning("KILL SWITCH TRIGGERED")
                    self._callback()

            return event

        mask = CGEventMaskBit(kCGEventKeyDown)
        tap = CGEventTapCreate(
            kCGHIDEventTap,
            kCGHeadInsertEventTap,
            kCGEventTapOptionListenOnly,
            mask,
            _event_callback,
            None,
        )

        if tap is None:
            logger.error(
                "Failed to create event tap for kill switch. "
                "Ensure Accessibility permission is granted."
            )
            return

        source = CFMachPortCreateRunLoopSource(None, tap, 0)
        self._run_loop = CFRunLoopGetCurrent()
        CFRunLoopAddSource(self._run_loop, source, kCFRunLoopCommonModes)

        logger.debug("Kill switch CFRunLoop starting")
        CFRunLoopRun()
        logger.debug("Kill switch CFRunLoop exited")
