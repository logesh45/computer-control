"""Clipboard operations via NSPasteboard."""

from __future__ import annotations

from AppKit import NSPasteboard, NSPasteboardTypeString


class ClipboardManager:
    """Read and write the macOS system clipboard."""

    def __init__(self):
        self._pasteboard = NSPasteboard.generalPasteboard()

    def get_text(self) -> str | None:
        """Read text from the clipboard."""
        return self._pasteboard.stringForType_(NSPasteboardTypeString)

    def set_text(self, text: str) -> None:
        """Write text to the clipboard."""
        self._pasteboard.clearContents()
        self._pasteboard.setString_forType_(text, NSPasteboardTypeString)

    def clear(self) -> None:
        """Clear the clipboard."""
        self._pasteboard.clearContents()
