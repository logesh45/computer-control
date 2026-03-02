"""Keyboard control via CGEvent injection — key press, hotkeys, text typing."""

from __future__ import annotations

import asyncio
import time
from collections import deque

from Quartz import (
    CGEventCreateKeyboardEvent,
    CGEventKeyboardSetUnicodeString,
    CGEventPost,
    CGEventSetFlags,
    kCGEventFlagMaskAlternate,
    kCGEventFlagMaskCommand,
    kCGEventFlagMaskControl,
    kCGEventFlagMaskShift,
    kCGEventKeyDown,
    kCGEventKeyUp,
    kCGHIDEventTap,
)

from agent.config import HandsConfig

# macOS virtual keycodes (US QWERTY layout)
_KEYCODE_MAP: dict[str, int] = {
    "a": 0x00, "s": 0x01, "d": 0x02, "f": 0x03, "h": 0x04,
    "g": 0x05, "z": 0x06, "x": 0x07, "c": 0x08, "v": 0x09,
    "b": 0x0B, "q": 0x0C, "w": 0x0D, "e": 0x0E, "r": 0x0F,
    "y": 0x10, "t": 0x11, "1": 0x12, "2": 0x13, "3": 0x14,
    "4": 0x15, "6": 0x16, "5": 0x17, "9": 0x19, "7": 0x1A,
    "8": 0x1C, "0": 0x1D, "=": 0x18, "-": 0x1B, "]": 0x1E,
    "o": 0x1F, "u": 0x20, "[": 0x21, "i": 0x22, "p": 0x23,
    "l": 0x25, "j": 0x26, "'": 0x27, "k": 0x28, ";": 0x29,
    "\\": 0x2A, ",": 0x2B, "/": 0x2C, "n": 0x2D, "m": 0x2E,
    ".": 0x2F, "`": 0x32,
    # Special keys
    "return": 0x24, "enter": 0x24, "tab": 0x30, "space": 0x31,
    "delete": 0x33, "backspace": 0x33, "escape": 0x35, "esc": 0x35,
    # Modifier keys (used as standalone presses)
    "cmd": 0x37, "command": 0x37, "shift": 0x38, "capslock": 0x39,
    "opt": 0x3A, "option": 0x3A, "alt": 0x3A, "ctrl": 0x3B, "control": 0x3B,
    "rightshift": 0x3C, "rightopt": 0x3D, "rightctrl": 0x3E,
    # Function keys
    "f1": 0x7A, "f2": 0x78, "f3": 0x63, "f4": 0x76,
    "f5": 0x60, "f6": 0x61, "f7": 0x62, "f8": 0x64,
    "f9": 0x65, "f10": 0x6D, "f11": 0x67, "f12": 0x6F,
    # Navigation
    "up": 0x7E, "down": 0x7D, "left": 0x7B, "right": 0x7C,
    "home": 0x73, "end": 0x77, "pageup": 0x74, "pagedown": 0x79,
    "forwarddelete": 0x75,
}

# Modifier key name -> CGEvent flag mask
_MODIFIER_FLAGS: dict[str, int] = {
    "cmd": kCGEventFlagMaskCommand,
    "command": kCGEventFlagMaskCommand,
    "shift": kCGEventFlagMaskShift,
    "opt": kCGEventFlagMaskAlternate,
    "option": kCGEventFlagMaskAlternate,
    "alt": kCGEventFlagMaskAlternate,
    "ctrl": kCGEventFlagMaskControl,
    "control": kCGEventFlagMaskControl,
}


class KeyboardController:
    """Synthesize keyboard events via CGEvent on macOS."""

    def __init__(self, config: HandsConfig | None = None):
        self._config = config or HandsConfig()
        self._action_times: deque[float] = deque(maxlen=self._config.max_actions_per_second)

    def _check_rate_limit(self) -> None:
        now = time.monotonic()
        if len(self._action_times) >= self._config.max_actions_per_second:
            if now - self._action_times[0] < 1.0:
                from agent.hands.mouse import RateLimitExceededError

                raise RateLimitExceededError(
                    f"Rate limit: {self._config.max_actions_per_second} actions/sec"
                )
        self._action_times.append(now)

    def press_key(self, key_name: str) -> None:
        """Press and release a single key."""
        key = key_name.lower()
        keycode = _KEYCODE_MAP.get(key)
        if keycode is None:
            raise ValueError(f"Unknown key: {key_name}")

        self._check_rate_limit()
        down = CGEventCreateKeyboardEvent(None, keycode, True)
        up = CGEventCreateKeyboardEvent(None, keycode, False)
        CGEventPost(kCGHIDEventTap, down)
        CGEventPost(kCGHIDEventTap, up)

    def hotkey(self, *keys: str) -> None:
        """Press a keyboard shortcut. e.g. hotkey("cmd", "c") for Cmd+C."""
        if not keys:
            return

        key_list = [k.lower() for k in keys]

        # Separate modifiers from the main key
        modifiers = []
        main_keys = []
        for k in key_list:
            if k in _MODIFIER_FLAGS:
                modifiers.append(k)
            else:
                main_keys.append(k)

        # Compute combined modifier flags
        flags = 0
        for mod in modifiers:
            flags |= _MODIFIER_FLAGS[mod]

        # Press modifier keys down
        for mod in modifiers:
            keycode = _KEYCODE_MAP[mod]
            self._check_rate_limit()
            event = CGEventCreateKeyboardEvent(None, keycode, True)
            CGEventSetFlags(event, flags)
            CGEventPost(kCGHIDEventTap, event)

        # Press and release main keys
        for key in main_keys:
            keycode = _KEYCODE_MAP.get(key)
            if keycode is None:
                raise ValueError(f"Unknown key: {key}")
            self._check_rate_limit()
            down = CGEventCreateKeyboardEvent(None, keycode, True)
            CGEventSetFlags(down, flags)
            CGEventPost(kCGHIDEventTap, down)
            up = CGEventCreateKeyboardEvent(None, keycode, False)
            CGEventSetFlags(up, flags)
            CGEventPost(kCGHIDEventTap, up)

        # Release modifier keys
        for mod in reversed(modifiers):
            keycode = _KEYCODE_MAP[mod]
            self._check_rate_limit()
            event = CGEventCreateKeyboardEvent(None, keycode, False)
            CGEventPost(kCGHIDEventTap, event)

    async def type_text(self, text: str, interval_ms: int | None = None) -> None:
        """Type a string using CGEventKeyboardSetUnicodeString for Unicode support."""
        delay = (interval_ms or self._config.typing_speed_ms) / 1000.0

        for char in text:
            self._check_rate_limit()
            # Create a key down event with a dummy keycode
            down = CGEventCreateKeyboardEvent(None, 0, True)
            up = CGEventCreateKeyboardEvent(None, 0, False)
            # Set the Unicode character
            CGEventKeyboardSetUnicodeString(down, len(char), char)
            CGEventKeyboardSetUnicodeString(up, len(char), char)
            CGEventPost(kCGHIDEventTap, down)
            CGEventPost(kCGHIDEventTap, up)
            await asyncio.sleep(delay)
