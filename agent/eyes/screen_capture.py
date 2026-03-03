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

    def __init__(self, config=None):
        self.config = config
        self._main_display = CGMainDisplayID()
        self._camera = None
        
        if self.config and getattr(self.config, "method", "screen") == "camera":
            import cv2
            index = getattr(self.config, "camera_index", 0)
            self._camera = cv2.VideoCapture(index)
            if not self._camera.isOpened():
                logger.warning(f"Failed to open camera index {index}")

    async def capture_full_screen(self) -> bytes:
        """Capture the full main display as PNG bytes."""
        return await asyncio.to_thread(self._capture_full_screen_sync)

    def _capture_full_screen_sync(self) -> bytes:
        if getattr(self, "_camera", None) is not None:
            import cv2
            ret, frame = self._camera.read()
            if not ret:
                raise RuntimeError("Failed to read frame from camera")
            success, buffer = cv2.imencode('.png', frame)
            if not success:
                raise RuntimeError("Failed to encode camera frame to PNG")
            return buffer.tobytes()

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

    def switch_camera(self, index: int) -> bool:
        """Switch to a different camera index at runtime. Returns True on success."""
        import cv2
        if self._camera:
            self._camera.release()
        self._camera = cv2.VideoCapture(index)
        if self._camera.isOpened():
            logger.info("Switched to camera %d", index)
            return True
        logger.warning("Failed to open camera %d", index)
        self._camera = None
        return False

    @staticmethod
    def list_cameras(max_index: int = 6) -> list[int]:
        """Return indices of available cameras by probing each index."""
        import cv2
        available = []
        for i in range(max_index):
            cap = cv2.VideoCapture(i)
            if cap.isOpened():
                available.append(i)
            cap.release()
        return available

    def close(self):
        """Release any hardware resources."""
        if getattr(self, '_camera', None) is not None:
            self._camera.release()
            self._camera = None
