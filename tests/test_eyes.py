"""Tests for OpenCV-based vision components: ScreenCapture and ChangeDetector."""

import asyncio
import cv2
import numpy as np
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from agent.eyes.screen_capture import ScreenCapture
from agent.eyes.change_detector import ChangeDetector
from agent.eyes.perception import ScreenPerception
from agent.models import ScreenContext, WindowInfo

def create_dummy_png(color=(0, 0, 255), size=(100, 100)) -> bytes:
    """Create a dummy PNG image of a solid color."""
    img = np.zeros((*size, 3), dtype=np.uint8)
    img[:] = color
    _, buffer = cv2.imencode('.png', img)
    return buffer.tobytes()

class TestChangeDetector:
    def test_decode(self):
        detector = ChangeDetector()
        png_bytes = create_dummy_png()
        img = detector._decode(png_bytes)
        assert img is not None
        assert img.shape == (100, 100, 3)

    def test_no_change(self):
        detector = ChangeDetector()
        frame = create_dummy_png()
        assert not detector.has_significant_change(frame, frame, threshold=0.05)

    def test_significant_change(self):
        detector = ChangeDetector()
        frame_a = create_dummy_png(color=(0, 0, 0))
        frame_b = create_dummy_png(color=(255, 255, 255))
        assert detector.has_significant_change(frame_a, frame_b, threshold=0.05)

    def test_get_changed_regions(self):
        detector = ChangeDetector()
        # Black frame
        frame_a = create_dummy_png(color=(0, 0, 0), size=(200, 200))
        
        # Black frame with a white square
        img_b = np.zeros((200, 200, 3), dtype=np.uint8)
        img_b[50:150, 50:150] = (255, 255, 255)
        _, buffer = cv2.imencode('.png', img_b)
        frame_b = buffer.tobytes()
        
        regions = detector.get_changed_regions(frame_a, frame_b)
        assert len(regions) > 0
        # Check if the square region is roughly identified
        x, y, w, h = regions[0]
        assert 40 <= x <= 60
        assert 40 <= y <= 60
        assert 90 <= w <= 110
        assert 90 <= h <= 110

class TestScreenCapture:
    @patch('cv2.VideoCapture')
    def test_camera_capture(self, mock_vc):
        mock_cap = MagicMock()
        mock_vc.return_value = mock_cap
        mock_cap.isOpened.return_value = True
        
        # Create a dummy frame to return from read()
        img = np.zeros((100, 100, 3), dtype=np.uint8)
        mock_cap.read.return_value = (True, img)
        
        config = MagicMock()
        config.method = "camera"
        config.camera_index = 1
        
        capture = ScreenCapture(config=config)
        assert capture._camera is not None
        
        png_bytes = capture._capture_full_screen_sync()
        assert isinstance(png_bytes, bytes)
        assert len(png_bytes) > 0
        
        # Verify it was decoded correctly
        arr = np.frombuffer(png_bytes, dtype=np.uint8)
        decoded = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        assert decoded.shape == (100, 100, 3)

    @patch('agent.eyes.screen_capture.CGWindowListCreateImage')
    @patch('agent.eyes.screen_capture._cgimage_to_png')
    def test_screen_capture_quartz(self, mock_to_png, mock_create):
        mock_create.return_value = MagicMock() # CGImage
        mock_to_png.return_value = b"fake_png_bytes"
        
        capture = ScreenCapture()
        png_bytes = capture._capture_full_screen_sync()
        assert png_bytes == b"fake_png_bytes"
        mock_create.assert_called_once()

class TestScreenPerception:
    @pytest.mark.asyncio
    async def test_has_changed(self):
        mock_capture = MagicMock()
        mock_detector = MagicMock()
        
        perception = ScreenPerception(
            capture=mock_capture,
            change_detector=mock_detector
        )
        
        frame1 = b"frame1"
        frame2 = b"frame2"
        
        # Initial call when _last_frame is None
        # It returns True and DOES NOT set _last_frame (it only captures for comparison later)
        # Wait, I misread the code again. Let's look:
        # if self._last_frame is None: return True
        # current = await self.capture.capture_full_screen()
        # changed = self.change_detector.has_significant_change(...)
        # self._last_frame = current
        # return changed
        
        # OK, the logic I see in perception.py:
        # async def has_changed(self, threshold: float = 0.05) -> bool:
        #     if self._last_frame is None:
        #         return True
        #     current = await self.capture.capture_full_screen()
        #     changed = self.change_detector.has_significant_change(self._last_frame, current, threshold)
        #     self._last_frame = current
        #     return changed
        
        # So on first call it returns True immediately. _last_frame remains None.
        assert await perception.has_changed() is True
        assert perception._last_frame is None
        
        # Now we need to set _last_frame to something to test the next branch
        perception._last_frame = frame1
        
        mock_capture.capture_full_screen = AsyncMock(return_value=frame2)
        mock_detector.has_significant_change.return_value = False
        
        assert await perception.has_changed() is False
        mock_detector.has_significant_change.assert_called_once_with(frame1, frame2, 0.05)
        assert perception._last_frame == frame2
