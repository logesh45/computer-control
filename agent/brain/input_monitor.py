"""Physical input monitor — detects user mouse/keyboard activity to trigger USER_ACTIVE."""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Callable

from Quartz import (
    CGEventGetIntegerValueField,
    CGEventMaskBit,
    CGEventTapCreate,
    CFMachPortCreateRunLoopSource,
    CFRunLoopAddSource,
    CFRunLoopGetCurrent,
    CFRunLoopRun,
    CFRunLoopStop,
    kCGEventKeyDown,
    kCGEventMouseMoved,
    kCGEventLeftMouseDown,
    kCGEventRightMouseDown,
    kCGEventScrollWheel,
    kCGHIDEventTap,
    kCGHeadInsertEventTap,
    kCGEventTapOptionListenOnly,
    kCFRunLoopCommonModes,
)

logger = logging.getLogger(__name__)


class PhysicalInputMonitor:
    """Monitor for physical mouse/keyboard input from the user.

    Runs on a dedicated thread with its own CFRunLoop.
    Filters out events from our own process (CGEvent injections).
    """

    def __init__(
        self,
        on_input_detected: Callable[[], None],
        on_input_timeout: Callable[[], None],
        timeout_ms: int = 3000,
    ):
        self._on_input = on_input_detected
        self._on_timeout = on_input_timeout
        self._timeout_sec = timeout_ms / 1000.0
        self._thread: threading.Thread | None = None
        self._timer_thread: threading.Thread | None = None
        self._run_loop = None
        self._running = False
        self._last_input_time: float = 0
        self._input_active = False
        self._our_pid = os.getpid()

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True, name="input-monitor")
        self._thread.start()
        self._timer_thread = threading.Thread(target=self._timeout_loop, daemon=True, name="input-timer")
        self._timer_thread.start()
        logger.info("Physical input monitor started (timeout=%dms)", int(self._timeout_sec * 1000))

    def stop(self) -> None:
        self._running = False
        if self._run_loop:
            CFRunLoopStop(self._run_loop)
        if self._thread:
            self._thread.join(timeout=2)

    def _run(self) -> None:
        def _event_callback(proxy, event_type, event, refcon):
            # Filter out events from our own process
            try:
                event_pid = CGEventGetIntegerValueField(event, 88)  # kCGEventSourceUnixProcessID
                if event_pid == self._our_pid:
                    return event
            except Exception:
                pass

            self._last_input_time = time.monotonic()
            if not self._input_active:
                self._input_active = True
                logger.debug("Physical input detected")
                self._on_input()

            return event

        mask = (
            CGEventMaskBit(kCGEventMouseMoved)
            | CGEventMaskBit(kCGEventLeftMouseDown)
            | CGEventMaskBit(kCGEventRightMouseDown)
            | CGEventMaskBit(kCGEventKeyDown)
            | CGEventMaskBit(kCGEventScrollWheel)
        )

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
                "Failed to create event tap for input monitor. "
                "Ensure Accessibility permission is granted."
            )
            return

        source = CFMachPortCreateRunLoopSource(None, tap, 0)
        self._run_loop = CFRunLoopGetCurrent()
        CFRunLoopAddSource(self._run_loop, source, kCFRunLoopCommonModes)

        CFRunLoopRun()

    def _timeout_loop(self) -> None:
        """Check if physical input has timed out and we should return to IDLE."""
        while self._running:
            if self._input_active and self._last_input_time > 0:
                elapsed = time.monotonic() - self._last_input_time
                if elapsed >= self._timeout_sec:
                    self._input_active = False
                    logger.debug("Physical input timeout — returning to idle")
                    self._on_timeout()
            time.sleep(0.5)
