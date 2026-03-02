"""Frame differencing for screen change detection using OpenCV."""

from __future__ import annotations

import cv2
import numpy as np


class ChangeDetector:
    """Detect significant changes between screen frames."""

    def has_significant_change(
        self,
        frame_a: bytes,
        frame_b: bytes,
        threshold: float = 0.05,
    ) -> bool:
        """Return True if frames differ by more than threshold (0.0-1.0)."""
        img_a = self._decode(frame_a)
        img_b = self._decode(frame_b)

        if img_a is None or img_b is None:
            return True  # Can't compare, assume changed

        # Resize to same dimensions if needed
        if img_a.shape != img_b.shape:
            return True

        gray_a = cv2.cvtColor(img_a, cv2.COLOR_BGR2GRAY)
        gray_b = cv2.cvtColor(img_b, cv2.COLOR_BGR2GRAY)

        diff = cv2.absdiff(gray_a, gray_b)
        _, binary = cv2.threshold(diff, 30, 255, cv2.THRESH_BINARY)
        changed_ratio = np.count_nonzero(binary) / binary.size

        return changed_ratio > threshold

    def get_changed_regions(
        self,
        frame_a: bytes,
        frame_b: bytes,
    ) -> list[tuple[int, int, int, int]]:
        """Get bounding rectangles of changed regions between frames."""
        img_a = self._decode(frame_a)
        img_b = self._decode(frame_b)

        if img_a is None or img_b is None or img_a.shape != img_b.shape:
            return []

        gray_a = cv2.cvtColor(img_a, cv2.COLOR_BGR2GRAY)
        gray_b = cv2.cvtColor(img_b, cv2.COLOR_BGR2GRAY)

        diff = cv2.absdiff(gray_a, gray_b)
        _, binary = cv2.threshold(diff, 30, 255, cv2.THRESH_BINARY)

        contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        regions = []
        for contour in contours:
            x, y, w, h = cv2.boundingRect(contour)
            if w * h > 100:  # Skip tiny noise regions
                regions.append((x, y, w, h))

        return regions

    def _decode(self, png_bytes: bytes) -> np.ndarray | None:
        arr = np.frombuffer(png_bytes, dtype=np.uint8)
        return cv2.imdecode(arr, cv2.IMREAD_COLOR)
