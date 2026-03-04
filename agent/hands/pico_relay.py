"""Pico 2W BLE HID relay — sends mouse/keyboard commands over USB serial.

Serial packet protocol (Mac → Pico, over USB CDC):

    0x01  dx:i8  dy:i8  wheel:i8  buttons:u8   →  mouse report   (5 bytes total)
    0x02  modifier:u8  keycode:u8               →  key down       (3 bytes total)
    0x03                                         →  release all    (1 byte  total)

dx/dy are signed int8 (range −127 to +127). Large moves are chunked into multiple
packets so that each step stays within that range.

buttons bitmask:   bit0=left, bit1=right, bit2=middle
modifier bitmask:  bit0=L-Ctrl, bit1=L-Shift, bit2=L-Alt, bit3=L-GUI (⌘/Win)
                   bit4=R-Ctrl, bit5=R-Shift,  bit6=R-Alt, bit7=R-GUI
"""

from __future__ import annotations

import glob
import logging
import struct
import time

import serial

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# USB HID modifier bits (left-side and right-side)
# ---------------------------------------------------------------------------
MOD: dict[str, int] = {
    "ctrl":   0x01, "lctrl":  0x01,
    "shift":  0x02, "lshift": 0x02,
    "alt":    0x04, "opt":    0x04, "lalt": 0x04,
    "cmd":    0x08, "gui":    0x08, "win":  0x08, "lgui": 0x08,
    "rctrl":  0x10,
    "rshift": 0x20,
    "ralt":   0x40,
    "rgui":   0x80,
}

# ---------------------------------------------------------------------------
# USB HID keycodes (US QWERTY layout, based on HID Usage Tables 1.4)
# ---------------------------------------------------------------------------
KEY_MAP: dict[str, int] = {
    # Letters
    "a": 0x04, "b": 0x05, "c": 0x06, "d": 0x07, "e": 0x08, "f": 0x09,
    "g": 0x0A, "h": 0x0B, "i": 0x0C, "j": 0x0D, "k": 0x0E, "l": 0x0F,
    "m": 0x10, "n": 0x11, "o": 0x12, "p": 0x13, "q": 0x14, "r": 0x15,
    "s": 0x16, "t": 0x17, "u": 0x18, "v": 0x19, "w": 0x1A, "x": 0x1B,
    "y": 0x1C, "z": 0x1D,
    # Digits
    "1": 0x1E, "2": 0x1F, "3": 0x20, "4": 0x21, "5": 0x22,
    "6": 0x23, "7": 0x24, "8": 0x25, "9": 0x26, "0": 0x27,
    # Control / whitespace
    "enter": 0x28, "return": 0x28,
    "esc": 0x29, "escape": 0x29,
    "backspace": 0x2A,
    "tab": 0x2B,
    "space": 0x2C,
    # Punctuation (unshifted)
    "minus": 0x2D, "-": 0x2D,
    "equal": 0x2E, "=": 0x2E,
    "leftbrace": 0x2F, "[": 0x2F,
    "rightbrace": 0x30, "]": 0x30,
    "backslash": 0x31, "\\": 0x31,
    "semicolon": 0x33, ";": 0x33,
    "quote": 0x34, "'": 0x34,
    "grave": 0x35, "`": 0x35,
    "comma": 0x36, ",": 0x36,
    "dot": 0x37, ".": 0x37,
    "slash": 0x38, "/": 0x38,
    # Lock / system
    "capslock": 0x39,
    # Function keys
    "f1": 0x3A, "f2": 0x3B, "f3": 0x3C, "f4":  0x3D,
    "f5": 0x3E, "f6": 0x3F, "f7": 0x40, "f8":  0x41,
    "f9": 0x42, "f10": 0x43, "f11": 0x44, "f12": 0x45,
    # System / navigation
    "printscreen": 0x46, "scrolllock": 0x47, "pause": 0x48,
    "insert": 0x49,
    "home": 0x4A, "pageup": 0x4B,
    "delete": 0x4C, "end": 0x4D, "pagedown": 0x4E,
    # Arrow keys
    "right": 0x4F, "left": 0x50, "down": 0x51, "up": 0x52,
    # Numpad
    "numlock": 0x53,
}

# ---------------------------------------------------------------------------
# Characters that require Shift on a US QWERTY layout.
# Maps the shifted character to its unshifted base key.
# ---------------------------------------------------------------------------
SHIFT_CHARS: dict[str, str] = {
    # Uppercase letters
    "A": "a", "B": "b", "C": "c", "D": "d", "E": "e", "F": "f",
    "G": "g", "H": "h", "I": "i", "J": "j", "K": "k", "L": "l",
    "M": "m", "N": "n", "O": "o", "P": "p", "Q": "q", "R": "r",
    "S": "s", "T": "t", "U": "u", "V": "v", "W": "w", "X": "x",
    "Y": "y", "Z": "z",
    # Shifted digit-row symbols
    "!": "1", "@": "2", "#": "3", "$": "4", "%": "5",
    "^": "6", "&": "7", "*": "8", "(": "9", ")": "0",
    # Shifted punctuation
    "_": "-", "+": "=",
    "{": "[", "}": "]", "|": "\\",
    ":": ";", '"': "'",
    "<": ",", ">": ".", "?": "/", "~": "`",
}


class PicoRelayError(Exception):
    """Raised when the relay is not connected or a protocol error occurs."""


class PicoRelay:
    """Serial bridge to Pico 2W BLE HID relay.

    Translates high-level mouse/keyboard calls into binary packets sent over
    USB CDC serial.  The Pico firmware receives these packets and fires them
    as BLE HID events to the paired target machine.

    Usage::

        relay = PicoRelay()          # auto-detect /dev/tty.usbmodem*
        relay.connect()
        relay.mouse_move(500, 400)
        relay.mouse_click("left")
        relay.type_text("Hello, World!")
        relay.key_press("cmd", "c")
        relay.disconnect()

    The relay keeps an internal ``_cursor`` so that absolute ``mouse_move``
    positions can be expressed as relative deltas required by the HID protocol.
    Large deltas are automatically chunked into ≤_CHUNK-unit steps so that
    each packet stays within the signed int8 range (−127 to +127).
    """

    # Maximum pixels per mouse-movement packet.  Must be ≤ 127 (int8 max).
    _CHUNK: int = 100

    def __init__(
        self,
        port: str = "",
        baud: int = 115200,
        pointer_scale_x: float = 1.0,
        pointer_scale_y: float = 1.0,
        screen_width: int = 1920,
        screen_height: int = 1080,
    ) -> None:
        """Initialise the relay.

        Args:
            port: Serial port path (e.g. ``/dev/tty.usbmodem1234``).
                  Pass an empty string (the default) to auto-detect the first
                  ``/dev/tty.usbmodem*`` device.
            baud: Baud rate.  Must match the firmware (default 115 200).
            pointer_scale_x: Scale factor for X deltas (compensates macOS
                             tracking speed).  1.0 = 1:1 pixel mapping.
            pointer_scale_y: Scale factor for Y deltas.
            screen_width: Target display width in pixels (for calibration).
            screen_height: Target display height in pixels.
        """
        self._port_hint = port
        self._baud = baud
        self._serial: serial.Serial | None = None
        self._pointer_scale_x = pointer_scale_x
        self._pointer_scale_y = pointer_scale_y
        self._screen_width = screen_width
        self._screen_height = screen_height
        # Virtual cursor used to compute relative deltas.
        # Set to (0, 0) — call calibrate() after connect() to sync with reality.
        self._cursor: tuple[float, float] = (0.0, 0.0)

    # ------------------------------------------------------------------
    # Connection management
    # ------------------------------------------------------------------

    def connect(self) -> None:
        """Open the serial connection to the Pico.

        Auto-detects ``/dev/tty.usbmodem*`` when no explicit port was given.

        Raises:
            OSError: If no Pico USB serial port is found during auto-detection.
            serial.SerialException: If the port cannot be opened.
        """
        port = self._port_hint or self._auto_detect()
        self._serial = serial.Serial(port, self._baud, timeout=0.1)
        logger.info("PicoRelay connected on %s @ %d baud", port, self._baud)
        # Auto-calibrate on connect
        self.calibrate()

    def disconnect(self) -> None:
        """Close the serial connection (idempotent)."""
        if self._serial is not None and self._serial.is_open:
            self._serial.close()
        self._serial = None
        logger.info("PicoRelay disconnected")

    def is_connected(self) -> bool:
        """Return ``True`` if the serial port is open."""
        return self._serial is not None and self._serial.is_open

    @staticmethod
    def _auto_detect() -> str:
        """Return the first ``/dev/tty.usbmodem*`` port found.

        Raises:
            OSError: If no matching device is present.
        """
        candidates = glob.glob("/dev/tty.usbmodem*")
        if not candidates:
            raise OSError(
                "No Pico USB serial port found (/dev/tty.usbmodem*). "
                "Is the Pico plugged in?"
            )
        port = candidates[0]
        logger.debug("PicoRelay auto-detected port: %s", port)
        return port

    def _write(self, data: bytes) -> None:
        """Write *data* to the serial port.

        Raises:
            PicoRelayError: If the relay is not connected.
        """
        if not self.is_connected():
            raise PicoRelayError(
                "PicoRelay is not connected. Call connect() before sending commands."
            )
        assert self._serial is not None  # narrowing for type-checkers
        self._serial.write(data)

    # ------------------------------------------------------------------
    # Calibration
    # ------------------------------------------------------------------

    def calibrate(self) -> None:
        """Snap cursor to top-left corner (0, 0) for reliable tracking.

        Sends a large negative relative delta that guarantees the cursor
        hits the top-left screen edge regardless of its current position.
        After this call, ``_cursor`` is set to ``(0, 0)``.
        """
        logger.info("Calibrating: snapping cursor to (0, 0)...")
        # Over-send to guarantee we hit the corner
        overshoot_x = self._screen_width + 200
        overshoot_y = self._screen_height + 200
        self._send_move_delta(-overshoot_x, -overshoot_y)
        time.sleep(0.1)
        self._cursor = (0.0, 0.0)
        logger.info("Calibration complete — cursor at (0, 0)")

    # ------------------------------------------------------------------
    # Mouse
    # ------------------------------------------------------------------

    def _send_move_delta(self, dx_total: int, dy_total: int) -> None:
        """Send chunked relative-movement packets without touching ``_cursor``.

        Used internally by :meth:`mouse_move` and :meth:`mouse_drag` to avoid
        repeating the chunking logic.
        """
        dx_remaining = dx_total
        dy_remaining = dy_total
        while dx_remaining != 0 or dy_remaining != 0:
            dx = max(-self._CHUNK, min(self._CHUNK, dx_remaining))
            dy = max(-self._CHUNK, min(self._CHUNK, dy_remaining))
            self._write(struct.pack("=BbbbB", 0x01, dx, dy, 0, 0))
            dx_remaining -= dx
            dy_remaining -= dy

    def mouse_move(self, x: float, y: float) -> None:
        """Move the mouse pointer to absolute position *(x, y)*.

        Uses simple relative tracking from internal ``_cursor`` state.
        Applies ``pointer_scale_x`` / ``pointer_scale_y`` to compensate
        for macOS tracking speed.

        Args:
            x: Target X coordinate (pixels from top-left).
            y: Target Y coordinate (pixels from top-left).
        """
        # Compute raw pixel delta, then scale to compensate macOS tracking speed
        raw_dx = x - self._cursor[0]
        raw_dy = y - self._cursor[1]
        self.move_by_delta(raw_dx, raw_dy)
        self._cursor = (x, y)

    def move_by_delta(self, dx: float, dy: float) -> None:
        """Move the mouse by a specific pixel delta, applying scaling.
        
        This DOES NOT update the internal ``_cursor`` state. It is useful
        for visual correction loops where the absolute position is known
        from vision rather than dead reckoning.
        """
        scaled_dx = int(round(dx * self._pointer_scale_x))
        scaled_dy = int(round(dy * self._pointer_scale_y))

        # Send chunked relative movement packets
        dx_remaining = scaled_dx
        dy_remaining = scaled_dy
        while dx_remaining != 0 or dy_remaining != 0:
            dx = max(-self._CHUNK, min(self._CHUNK, dx_remaining))
            dy = max(-self._CHUNK, min(self._CHUNK, dy_remaining))
            self._write(struct.pack("=BbbbB", 0x01, dx, dy, 0, 0))
            time.sleep(0.003)
            dx_remaining -= dx
            dy_remaining -= dy

    def mouse_click(self, button: str = "left", count: int = 1) -> None:
        """Click at the current cursor position.

        Sends a button-down packet followed by a button-up packet for each
        click.  A 50 ms pause separates down from up, and repeated clicks
        have an additional 50 ms gap between them.

        Args:
            button: ``"left"``, ``"right"``, or ``"middle"``.
            count:  Number of clicks (use ``2`` for a double-click).

        Raises:
            ValueError: If *button* is not a recognised button name.
        """
        btn_map: dict[str, int] = {"left": 0x01, "right": 0x02, "middle": 0x04}
        if button not in btn_map:
            raise ValueError(
                f"Unknown button {button!r}. Expected 'left', 'right', or 'middle'."
            )
        btn_byte = btn_map[button]

        for i in range(count):
            # Button down
            self._write(struct.pack("=BbbbB", 0x01, 0, 0, 0, btn_byte))
            time.sleep(0.05)
            # Button up
            self._write(struct.pack("=BbbbB", 0x01, 0, 0, 0, 0))
            # Gap between repeated clicks (skip after the last click)
            if count > 1 and i < count - 1:
                time.sleep(0.05)

    def mouse_scroll(self, delta: int) -> None:
        """Scroll the mouse wheel.

        Args:
            delta: Wheel delta.  Positive values scroll up; negative scroll
                   down.  Clamped to the signed int8 range (−127 to 127).
        """
        wheel = max(-127, min(127, delta))
        self._write(struct.pack("=BbbbB", 0x01, 0, 0, wheel, 0))

    def mouse_drag(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        duration_ms: int = 500,
    ) -> None:
        """Drag from *(x1, y1)* to *(x2, y2)* with the left button held.

        The drag is broken into smooth interpolated steps.  Step count is
        derived from *duration_ms* targeting approximately 60 fps (16 ms
        per step), with a minimum of 10 steps.

        Args:
            x1, y1:      Drag start position (pixels from top-left).
            x2, y2:      Drag end position.
            duration_ms: Total duration of the drag in milliseconds.
        """
        self.mouse_move(x1, y1)

        # Press left button (button down, no movement)
        self._write(struct.pack("=BbbbB", 0x01, 0, 0, 0, 0x01))

        steps = max(10, duration_ms // 16)
        delay = duration_ms / 1000.0 / steps

        for i in range(1, steps + 1):
            t = i / steps
            xi = x1 + (x2 - x1) * t
            yi = y1 + (y2 - y1) * t
            # Use relative delta from current tracked position — no corner-snap
            # per step, since mouse_move() already snapped us to the start.
            dx = int(round(xi - self._cursor[0]))
            dy = int(round(yi - self._cursor[1]))
            self._send_move_delta(dx, dy)
            self._cursor = (xi, yi)
            time.sleep(delay)

        # Release left button
        self._write(struct.pack("=BbbbB", 0x01, 0, 0, 0, 0))

    # ------------------------------------------------------------------
    # Keyboard
    # ------------------------------------------------------------------

    def _resolve_key(self, key: str) -> tuple[int, int]:
        """Resolve a key name to ``(modifier_bits, keycode)``.

        Modifier-only keys (e.g. ``"ctrl"``) return ``(modifier_bit, 0x00)``.
        Regular keys return ``(0x00, keycode)``.

        Args:
            key: Case-insensitive key name (e.g. ``"a"``, ``"ctrl"``,
                 ``"enter"``, ``"f5"``).

        Returns:
            A ``(modifier_bits, keycode)`` tuple.

        Raises:
            ValueError: If the key name is not recognised.
        """
        k = key.lower()
        if k in MOD:
            return (MOD[k], 0x00)
        if k in KEY_MAP:
            return (0x00, KEY_MAP[k])
        raise ValueError(
            f"Unknown key name: {key!r}. "
            "Check MOD and KEY_MAP for supported names."
        )

    def key_press(self, *keys: str) -> None:
        """Press a combination of keys and then release all.

        All modifier keys in *keys* are OR-combined into a single modifier
        byte.  The last non-modifier key in *keys* is used as the keycode.
        A single ``0x02`` key-down packet is sent, followed immediately by
        a ``0x03`` release-all packet.

        Examples::

            relay.key_press("c")               # press 'c'
            relay.key_press("ctrl", "c")       # Ctrl+C
            relay.key_press("cmd", "shift", "4")  # screenshot region

        Args:
            *keys: One or more key names.

        Raises:
            ValueError: If any key name is not recognised, or if no keys are
                        provided.
        """
        if not keys:
            raise ValueError("key_press() requires at least one key name.")

        modifier = 0
        keycode = 0x00

        for key in keys:
            mod_bit, kc = self._resolve_key(key)
            modifier |= mod_bit
            if kc:
                keycode = kc  # last non-modifier key wins

        self._write(struct.pack("=BBB", 0x02, modifier, keycode))
        time.sleep(0.05)
        self._write(bytes([0x03]))

    def hotkey(self, *keys: str) -> None:
        """Press a keyboard shortcut with all modifiers held simultaneously.

        This is an alias for :meth:`key_press` and follows the same protocol:
        a single ``0x02`` packet with all modifiers OR-combined, then ``0x03``.

        Args:
            *keys: One or more key names (e.g. ``"cmd"``, ``"shift"``, ``"s"``).
        """
        self.key_press(*keys)

    def type_text(self, text: str, interval_ms: int = 50) -> None:
        """Type a string character by character via HID key events.

        For each character the method determines the correct keycode and
        modifier (Shift for uppercase letters and shifted symbols on a US
        QWERTY keyboard).  Unsupported characters are skipped with a warning.

        Args:
            text:        The string to type.
            interval_ms: Pause in milliseconds between each key-down and
                         key-up event (and between characters).
        """
        delay = interval_ms / 1000.0

        for char in text:
            if char in SHIFT_CHARS:
                # Uppercase letter or shifted punctuation
                base = SHIFT_CHARS[char]
                keycode = KEY_MAP.get(base, 0)
                if not keycode:
                    logger.warning("type_text: no keycode for shifted char %r (base %r), skipping", char, base)
                    continue
                modifier = MOD["shift"]
            elif char in KEY_MAP:
                # Direct match (unshifted symbols like '-', '=', etc.)
                keycode = KEY_MAP[char]
                modifier = 0
            elif char.lower() in KEY_MAP:
                # Lowercase letter
                keycode = KEY_MAP[char.lower()]
                modifier = 0
            elif char == " ":
                keycode = KEY_MAP["space"]
                modifier = 0
            else:
                logger.warning("type_text: no keycode for %r, skipping", char)
                continue

            # Key down
            self._write(struct.pack("=BBB", 0x02, modifier, keycode))
            time.sleep(delay)
            # Key up (release all)
            self._write(bytes([0x03]))
            time.sleep(delay)

    # ------------------------------------------------------------------
    # Context manager support
    # ------------------------------------------------------------------

    def __enter__(self) -> "PicoRelay":
        self.connect()
        return self

    def __exit__(self, *_: object) -> None:
        self.disconnect()

    def __repr__(self) -> str:
        state = "connected" if self.is_connected() else "disconnected"
        port = self._port_hint or "<auto>"
        return f"PicoRelay(port={port!r}, baud={self._baud}, state={state})"
