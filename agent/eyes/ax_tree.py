"""Accessibility tree traversal via AXUIElement API."""

from __future__ import annotations

import logging

from ApplicationServices import (
    AXUIElementCreateApplication,
    AXUIElementCopyAttributeValue,
)

from agent.models import UIElement

logger = logging.getLogger(__name__)

# AX error codes
_kAXErrorSuccess = 0

# Default limits to prevent massive trees from Electron apps
_DEFAULT_MAX_DEPTH = 5
_DEFAULT_MAX_ELEMENTS = 200


def _get_attr(element, attr: str, default=None):
    """Safely get an AX attribute value."""
    err, value = AXUIElementCopyAttributeValue(element, attr, None)
    if err == _kAXErrorSuccess and value is not None:
        return value
    return default


def _ax_to_ui_element(ax_element, depth: int, max_depth: int, counter: list[int]) -> UIElement | None:
    """Recursively convert an AXUIElement to our UIElement model."""
    if counter[0] >= _DEFAULT_MAX_ELEMENTS:
        return None

    counter[0] += 1

    role = _get_attr(ax_element, "AXRole", "")
    label = _get_attr(ax_element, "AXTitle", "") or _get_attr(ax_element, "AXDescription", "")
    value = _get_attr(ax_element, "AXValue", "")
    enabled = _get_attr(ax_element, "AXEnabled", True)

    # Get position and size
    position = (0.0, 0.0)
    size = (0.0, 0.0)

    pos_value = _get_attr(ax_element, "AXPosition")
    if pos_value is not None:
        try:
            from Quartz import AXValueGetValue, kAXValueCGPointType
            import ctypes

            class CGPoint(ctypes.Structure):
                _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]

            point = CGPoint()
            AXValueGetValue(pos_value, kAXValueCGPointType, ctypes.byref(point))
            position = (point.x, point.y)
        except Exception:
            pass

    size_value = _get_attr(ax_element, "AXSize")
    if size_value is not None:
        try:
            from Quartz import AXValueGetValue, kAXValueCGSizeType
            import ctypes

            class CGSize(ctypes.Structure):
                _fields_ = [("width", ctypes.c_double), ("height", ctypes.c_double)]

            sz = CGSize()
            AXValueGetValue(size_value, kAXValueCGSizeType, ctypes.byref(sz))
            size = (sz.width, sz.height)
        except Exception:
            pass

    # Recurse into children
    children = []
    if depth < max_depth:
        ax_children = _get_attr(ax_element, "AXChildren", [])
        if ax_children:
            for child in ax_children:
                if counter[0] >= _DEFAULT_MAX_ELEMENTS:
                    break
                child_elem = _ax_to_ui_element(child, depth + 1, max_depth, counter)
                if child_elem:
                    children.append(child_elem)

    return UIElement(
        role=str(role) if role else "",
        label=str(label) if label else "",
        value=str(value) if value else "",
        position=position,
        size=size,
        enabled=bool(enabled),
        children=children,
    )


class AccessibilityTree:
    """Traverse the macOS accessibility tree for a given application."""

    def __init__(self, max_depth: int = _DEFAULT_MAX_DEPTH, max_elements: int = _DEFAULT_MAX_ELEMENTS):
        self._max_depth = max_depth
        self._max_elements = max_elements

    def get_tree(self, pid: int) -> list[UIElement]:
        """Get the accessibility tree for an application by PID."""
        try:
            app_element = AXUIElementCreateApplication(pid)
            counter = [0]
            root = _ax_to_ui_element(app_element, 0, self._max_depth, counter)
            if root:
                return [root]
            return []
        except Exception as e:
            logger.error("AX tree traversal failed for PID %d: %s", pid, e)
            return []

    def get_focused_element(self, pid: int) -> UIElement | None:
        """Get the currently focused element in an application."""
        try:
            app_element = AXUIElementCreateApplication(pid)
            focused = _get_attr(app_element, "AXFocusedUIElement")
            if focused:
                counter = [0]
                return _ax_to_ui_element(focused, 0, 1, counter)
        except Exception as e:
            logger.debug("Could not get focused element for PID %d: %s", pid, e)
        return None

    def find_element(
        self,
        pid: int,
        role: str | None = None,
        label: str | None = None,
    ) -> UIElement | None:
        """Find the first matching element in an app's accessibility tree."""
        tree = self.get_tree(pid)

        def _search(elements: list[UIElement]) -> UIElement | None:
            for elem in elements:
                match = True
                if role and elem.role != role:
                    match = False
                if label and label.lower() not in elem.label.lower():
                    match = False
                if match:
                    return elem
                found = _search(elem.children)
                if found:
                    return found
            return None

        return _search(tree)
