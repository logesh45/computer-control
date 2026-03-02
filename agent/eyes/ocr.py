"""OCR via Apple Vision framework (VNRecognizeTextRequest)."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections import OrderedDict

from agent.models import OCRResult

logger = logging.getLogger(__name__)

_MAX_CACHE_SIZE = 5


class OCREngine:
    """Extract text from images using Apple Vision framework."""

    def __init__(self, languages: list[str] | None = None):
        self._languages = languages or ["en"]
        self._cache: OrderedDict[str, list[OCRResult]] = OrderedDict()

    async def recognize(self, image_bytes: bytes) -> list[OCRResult]:
        """Run OCR on PNG image bytes. Returns text with bounding boxes."""
        # Check cache
        frame_hash = hashlib.md5(image_bytes).hexdigest()
        if frame_hash in self._cache:
            self._cache.move_to_end(frame_hash)
            return self._cache[frame_hash]

        results = await asyncio.to_thread(self._recognize_sync, image_bytes)

        # Update cache
        self._cache[frame_hash] = results
        if len(self._cache) > _MAX_CACHE_SIZE:
            self._cache.popitem(last=False)

        return results

    def _recognize_sync(self, image_bytes: bytes) -> list[OCRResult]:
        from Foundation import NSData
        from Quartz import (
            CGImageSourceCreateImageAtIndex,
            CGImageSourceCreateWithData,
        )
        from Vision import VNImageRequestHandler, VNRecognizeTextRequest

        # Convert PNG bytes to CGImage
        ns_data = NSData.dataWithBytes_length_(image_bytes, len(image_bytes))
        image_source = CGImageSourceCreateWithData(ns_data, None)
        if not image_source:
            logger.error("Failed to create image source from bytes")
            return []

        cg_image = CGImageSourceCreateImageAtIndex(image_source, 0, None)
        if not cg_image:
            logger.error("Failed to create CGImage from source")
            return []

        # Get image dimensions for coordinate conversion
        from Quartz import CGImageGetWidth, CGImageGetHeight

        img_width = CGImageGetWidth(cg_image)
        img_height = CGImageGetHeight(cg_image)

        # Run Vision OCR
        handler = VNImageRequestHandler.alloc().initWithCGImage_options_(cg_image, None)
        request = VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLevel_(1)  # 1 = accurate
        request.setRecognitionLanguages_(self._languages)

        success = handler.performRequests_error_([request], None)
        if not success[0]:
            logger.error("Vision OCR failed: %s", success[1])
            return []

        observations = request.results()
        if not observations:
            return []

        results = []
        for obs in observations:
            candidates = obs.topCandidates_(1)
            if not candidates:
                continue

            text = candidates[0].string()
            confidence = candidates[0].confidence()

            # Vision uses normalized coords (0-1), origin at BOTTOM-LEFT
            # Convert to pixel coords with origin at TOP-LEFT
            bbox = obs.boundingBox()
            x = bbox.origin.x * img_width
            y = (1.0 - bbox.origin.y - bbox.size.height) * img_height
            w = bbox.size.width * img_width
            h = bbox.size.height * img_height

            results.append(OCRResult(
                text=text,
                bounding_box=(x, y, w, h),
                confidence=confidence,
            ))

        return results
