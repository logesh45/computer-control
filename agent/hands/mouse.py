"""Mouse control via CGEvent injection — move, click, drag, scroll."""

from __future__ import annotations

import asyncio
import time
from collections import deque

from Quartz import (
    CGDisplayBounds,
    CGEventCreate,
    CGEventCreateMouseEvent,
    CGEventCreateScrollWheelEvent,
    CGEventGetLocation,
    CGEventPost,
    CGMainDisplayID,
    kCGEventLeftMouseDown,
    kCGEventLeftMouseDragged,
    kCGEventLeftMouseUp,
    kCGEventMouseMoved,
    kCGEventRightMouseDown,
    kCGEventRightMouseUp,
    kCGEventScrollWheel,
    kCGHIDEventTap,
    kCGScrollEventUnitPixel,
)

from agent.config import HandsConfig


class CoordinateOutOfBoundsError(Exception):
    pass


class RateLimitExceededError(Exception):
    pass


class MouseController:
    """Synthesize mouse events via CGEvent on macOS.

    Coordinates are in points (logical pixels), matching CGDisplayBounds.
    On Retina displays, point-space != physical pixel space.
    """

    def __init__(self, config: HandsConfig | None = None):
        self._config = config or HandsConfig()
        self._action_times: deque[float] = deque(maxlen=self._config.max_actions_per_second)
        self._display_bounds = CGDisplayBounds(CGMainDisplayID())

    def _validate_coords(self, x: float, y: float) -> None:
        bounds = self._display_bounds
        max_x = bounds.origin.x + bounds.size.width
        max_y = bounds.origin.y + bounds.size.height
        min_x = bounds.origin.x
        min_y = bounds.origin.y

        # Also check config overrides if set
        cfg_max_x = self._config.coordinate_bounds.get("max_x")
        cfg_max_y = self._config.coordinate_bounds.get("max_y")
        if cfg_max_x:
            max_x = min(max_x, cfg_max_x)
        if cfg_max_y:
            max_y = min(max_y, cfg_max_y)

        if not (min_x <= x <= max_x and min_y <= y <= max_y):
            raise CoordinateOutOfBoundsError(
                f"Coordinates ({x}, {y}) outside display bounds "
                f"({min_x}-{max_x}, {min_y}-{max_y})"
            )

    def _check_rate_limit(self) -> None:
        now = time.monotonic()
        if len(self._action_times) >= self._config.max_actions_per_second:
            oldest = self._action_times[0]
            if now - oldest < 1.0:
                raise RateLimitExceededError(
                    f"Rate limit exceeded: {self._config.max_actions_per_second} actions/sec"
                )
        self._action_times.append(now)

    def _post(self, event_type: int, x: float, y: float, mouse_button: int = 0) -> None:
        self._check_rate_limit()
        event = CGEventCreateMouseEvent(None, event_type, (x, y), mouse_button)
        CGEventPost(kCGHIDEventTap, event)

    def move_to(self, x: float, y: float) -> None:
        """Move mouse cursor to absolute coordinates (points)."""
        self._validate_coords(x, y)
        self._post(kCGEventMouseMoved, x, y)

    def click(self, x: float, y: float, button: str = "left", count: int = 1) -> None:
        """Click at coordinates. button='left'|'right', count=1|2 for double-click."""
        self._validate_coords(x, y)
        if button == "right":
            for _ in range(count):
                self._post(kCGEventRightMouseDown, x, y)
                self._post(kCGEventRightMouseUp, x, y)
        else:
            for i in range(count):
                down_event = CGEventCreateMouseEvent(None, kCGEventLeftMouseDown, (x, y), 0)
                up_event = CGEventCreateMouseEvent(None, kCGEventLeftMouseUp, (x, y), 0)
                # Set click count for double/triple click
                from Quartz import CGEventSetIntegerValueField, kCGMouseEventClickState

                CGEventSetIntegerValueField(down_event, kCGMouseEventClickState, i + 1)
                CGEventSetIntegerValueField(up_event, kCGMouseEventClickState, i + 1)
                self._check_rate_limit()
                CGEventPost(kCGHIDEventTap, down_event)
                self._check_rate_limit()
                CGEventPost(kCGHIDEventTap, up_event)

    def double_click(self, x: float, y: float) -> None:
        self.click(x, y, count=2)

    def right_click(self, x: float, y: float) -> None:
        self.click(x, y, button="right")

    async def drag(
        self, from_x: float, from_y: float, to_x: float, to_y: float, duration_ms: int = 500
    ) -> None:
        """Drag from one point to another with smooth interpolation."""
        self._validate_coords(from_x, from_y)
        self._validate_coords(to_x, to_y)

        steps = max(10, duration_ms // 16)  # ~60fps
        delay = duration_ms / 1000.0 / steps

        # Mouse down at start
        self._post(kCGEventLeftMouseDown, from_x, from_y)

        # Interpolate
        for i in range(1, steps + 1):
            t = i / steps
            x = from_x + (to_x - from_x) * t
            y = from_y + (to_y - from_y) * t
            self._check_rate_limit()
            event = CGEventCreateMouseEvent(None, kCGEventLeftMouseDragged, (x, y), 0)
            CGEventPost(kCGHIDEventTap, event)
            await asyncio.sleep(delay)

        # Mouse up at end
        self._post(kCGEventLeftMouseUp, to_x, to_y)

    def scroll(self, x: float, y: float, delta_x: int = 0, delta_y: int = 0) -> None:
        """Scroll at position. delta_y positive=up, negative=down."""
        self._validate_coords(x, y)
        self.move_to(x, y)
        self._check_rate_limit()
        event = CGEventCreateScrollWheelEvent(None, kCGScrollEventUnitPixel, 2, delta_y, delta_x)
        CGEventPost(kCGHIDEventTap, event)

    def get_position(self) -> tuple[float, float]:
        """Get current mouse cursor position in points."""
        event = CGEventCreate(None)
        point = CGEventGetLocation(event)
        return (point.x, point.y)
