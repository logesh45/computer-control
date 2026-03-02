"""Screen capture via CGWindowListCreateImage (primary) with ScreenCaptureKit fallback."""

from __future__ import annotations

import asyncio
import io
import logging

from Quartz import (
    CGDisplayBounds,
    CGMainDisplayID,
    CGRectMake,
    CGWindowListCopyWindowInfo,
    CGWindowListCreateImage,
    kCGNullWindowID,
    kCGWindowImageDefault,
    kCGWindowListOptionOnScreenOnly,
)
from Quartz import CoreGraphics as CG

logger = logging.getLogger(__name__)


def _cgimage_to_png(cgimage) -> bytes:
    """Convert a CGImage to PNG bytes."""
    from AppKit import NSBitmapImageRep, NSPNGFileType

    bitmap = NSBitmapImageRep.alloc().initWithCGImage_(cgimage)
    png_data = bitmap.representationUsingType_properties_(NSPNGFileType, None)
    return bytes(png_data)


class ScreenCapture:
    """Capture the macOS screen or individual windows."""

    def __init__(self):
        self._main_display = CGMainDisplayID()

    async def capture_full_screen(self) -> bytes:
        """Capture the full main display as PNG bytes."""
        return await asyncio.to_thread(self._capture_full_screen_sync)

    def _capture_full_screen_sync(self) -> bytes:
        bounds = CGDisplayBounds(self._main_display)
        image = CGWindowListCreateImage(
            bounds,
            kCGWindowListOptionOnScreenOnly,
            kCGNullWindowID,
            kCGWindowImageDefault,
        )
        if image is None:
            raise RuntimeError("Screen capture failed — check Screen Recording permission")
        return _cgimage_to_png(image)

    async def capture_region(self, x: float, y: float, w: float, h: float) -> bytes:
        """Capture a specific screen region as PNG bytes."""
        return await asyncio.to_thread(self._capture_region_sync, x, y, w, h)

    def _capture_region_sync(self, x: float, y: float, w: float, h: float) -> bytes:
        rect = CGRectMake(x, y, w, h)
        image = CGWindowListCreateImage(
            rect,
            kCGWindowListOptionOnScreenOnly,
            kCGNullWindowID,
            kCGWindowImageDefault,
        )
        if image is None:
            raise RuntimeError("Region capture failed")
        return _cgimage_to_png(image)

    async def capture_window(self, window_id: int) -> bytes:
        """Capture a specific window by its CGWindowID."""
        return await asyncio.to_thread(self._capture_window_sync, window_id)

    def _capture_window_sync(self, window_id: int) -> bytes:
        from Quartz import CGRectNull, kCGWindowListOptionIncludingWindow

        image = CGWindowListCreateImage(
            CGRectNull,
            kCGWindowListOptionIncludingWindow,
            window_id,
            kCGWindowImageDefault,
        )
        if image is None:
            raise RuntimeError(f"Window capture failed for window {window_id}")
        return _cgimage_to_png(image)

    def get_display_bounds(self) -> tuple[float, float, float, float]:
        """Get main display bounds as (x, y, width, height) in points."""
        b = CGDisplayBounds(self._main_display)
        return (b.origin.x, b.origin.y, b.size.width, b.size.height)
