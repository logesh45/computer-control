"""Window enumeration via CGWindowListCopyWindowInfo."""

from __future__ import annotations

from Quartz import (
    CGWindowListCopyWindowInfo,
    kCGNullWindowID,
    kCGWindowListExcludeDesktopElements,
    kCGWindowListOptionOnScreenOnly,
)

from agent.models import WindowInfo


class WindowManager:
    """Enumerate and query visible macOS windows."""

    def get_windows(self) -> list[WindowInfo]:
        """Get all visible on-screen windows (excluding desktop elements)."""
        options = kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements
        window_list = CGWindowListCopyWindowInfo(options, kCGNullWindowID)

        if not window_list:
            return []

        results = []
        for w in window_list:
            app_name = w.get("kCGWindowOwnerName", "")
            title = w.get("kCGWindowName", "")
            layer = w.get("kCGWindowLayer", 0)
            pid = w.get("kCGWindowOwnerPID", 0)

            # Skip system UI windows (layer != 0) and windows without names
            if layer != 0:
                continue

            bounds_dict = w.get("kCGWindowBounds", {})
            bounds = (
                bounds_dict.get("X", 0),
                bounds_dict.get("Y", 0),
                bounds_dict.get("Width", 0),
                bounds_dict.get("Height", 0),
            )

            results.append(WindowInfo(
                app_name=app_name,
                title=title or "",
                bounds=bounds,
                layer=layer,
                pid=pid,
            ))

        return results

    def get_frontmost_window(self) -> WindowInfo | None:
        """Get the frontmost window (first in z-order)."""
        windows = self.get_windows()
        return windows[0] if windows else None

    def find_window(self, app_name: str, title_contains: str | None = None) -> WindowInfo | None:
        """Find a window by app name and optional title substring."""
        name_lower = app_name.lower()
        for w in self.get_windows():
            if w.app_name.lower() == name_lower:
                if title_contains is None or title_contains.lower() in w.title.lower():
                    return w
        return None
