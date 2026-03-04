"""Visual cursor position verification via Gemini Flash.

Used in pico relay mode to confirm the cursor landed on the intended UI element
before clicking. This replaces brittle OpenCV heuristics with a single Gemini
Flash vision call per click action.
"""

from __future__ import annotations

import io
import json
import logging
from typing import TYPE_CHECKING

import cv2
import numpy as np
from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from agent.brain.llm_client import LLMClient
    from agent.eyes.screen_capture import ScreenCapture

logger = logging.getLogger(__name__)

_MAX_VERIFY_RETRIES = 2

_VERIFY_SYSTEM_PROMPT = """\
You are a precise visual analysis assistant. You examine screenshots to determine
the exact position of the mouse cursor and whether it is on a specific UI target.

The screenshot comes from an HDMI capture of a macOS desktop. The mouse cursor may
be an arrow (standard pointer), a hand (pointing/clickable), an I-beam (text field),
a crosshair, or any other standard macOS cursor shape.

Respond ONLY with valid JSON matching the requested schema. Be precise with
coordinates — use pixel values relative to the full image dimensions."""

_VERIFY_PROMPT = """\
Look at this screenshot carefully.

1. Find the mouse cursor in the image. It could be any standard macOS cursor shape
   (arrow, pointing hand, I-beam, crosshair, etc.).
2. Determine if the cursor is currently positioned on or very near: "{target}"

Image dimensions: {width}x{height} pixels.

Report the cursor position and whether it's on the target."""

_FIND_CURSOR_PROMPT = """\
Look at this screenshot carefully and find the mouse cursor.
It could be any standard macOS cursor shape (arrow, pointing hand, I-beam, etc.).

Image dimensions: {width}x{height} pixels.

Report the cursor's pixel position."""


class CursorVerifyResult(BaseModel):
    """Result of a cursor position verification."""
    cursor_found: bool = False
    on_target: bool = False
    cursor_x: int = 0
    cursor_y: int = 0
    target_x: int = 0
    target_y: int = 0
    description: str = ""


class CursorPosition(BaseModel):
    """Result of a cursor location query."""
    cursor_found: bool = False
    cursor_x: int = 0
    cursor_y: int = 0
    cursor_type: str = "unknown"


class CursorVerifier:
    """Verifies cursor position via Gemini Flash vision calls.

    Captures a screenshot from the HDMI feed and asks Gemini Flash whether
    the cursor is on the intended target before clicking. Only used in
    pico relay mode where mouse coordinates are relative and drift-prone.
    """

    def __init__(
        self,
        llm_client: "LLMClient",
        screen_capture: "ScreenCapture",
    ):
        self._llm = llm_client
        self._capture = screen_capture

    async def verify_cursor_at_target(
        self,
        target_description: str,
    ) -> CursorVerifyResult:
        """Capture screen and ask Gemini if cursor is on the target.

        Args:
            target_description: What the cursor should be on, e.g. "Create button".

        Returns:
            CursorVerifyResult with on_target flag and coordinates.
        """
        frame_bytes = await self._capture.capture_full_screen()
        if not frame_bytes:
            logger.warning("No frame captured for cursor verification")
            return CursorVerifyResult(description="No frame captured")

        # Decode to get dimensions, then encode as JPEG for smaller payload
        frame_np = np.frombuffer(frame_bytes, dtype=np.uint8)
        frame = cv2.imdecode(frame_np, cv2.IMREAD_COLOR)
        if frame is None:
            return CursorVerifyResult(description="Failed to decode frame")

        h, w = frame.shape[:2]
        _, jpeg_buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        jpeg_bytes = jpeg_buf.tobytes()

        prompt = _VERIFY_PROMPT.format(
            target=target_description,
            width=w,
            height=h,
        )

        try:
            result = await self._llm.generate_structured(
                system_prompt=_VERIFY_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": prompt}],
                response_model=CursorVerifyResult,
                images=[jpeg_bytes],
            )
            logger.info(
                "Cursor verify: on_target=%s cursor=(%d,%d) target=(%d,%d) — %s",
                result.on_target, result.cursor_x, result.cursor_y,
                result.target_x, result.target_y, result.description,
            )
            return result
        except Exception as e:
            logger.error("Cursor verification LLM call failed: %s", e)
            return CursorVerifyResult(description=f"LLM error: {e}")

    async def find_cursor_position(self) -> CursorPosition:
        """Ask Gemini: where is the cursor right now?

        Returns:
            CursorPosition with pixel coordinates and cursor type.
        """
        frame_bytes = await self._capture.capture_full_screen()
        if not frame_bytes:
            return CursorPosition()

        frame_np = np.frombuffer(frame_bytes, dtype=np.uint8)
        frame = cv2.imdecode(frame_np, cv2.IMREAD_COLOR)
        if frame is None:
            return CursorPosition()

        h, w = frame.shape[:2]
        _, jpeg_buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        jpeg_bytes = jpeg_buf.tobytes()

        prompt = _FIND_CURSOR_PROMPT.format(width=w, height=h)

        try:
            result = await self._llm.generate_structured(
                system_prompt=_VERIFY_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": prompt}],
                response_model=CursorPosition,
                images=[jpeg_bytes],
            )
            logger.info(
                "Cursor found: (%d,%d) type=%s",
                result.cursor_x, result.cursor_y, result.cursor_type,
            )
            return result
        except Exception as e:
            logger.error("Find cursor LLM call failed: %s", e)
            return CursorPosition()
