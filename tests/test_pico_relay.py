"""Tests for Milestone 4 — PicoRelay serial protocol encoding.

Mocks ``serial.Serial`` so tests run without hardware and verify that every
method on ``PicoRelay`` produces the exact binary packet sequence defined by
the Mac→Pico serial protocol:

    0x01  dx:i8 dy:i8 wheel:i8 buttons:u8   (5 bytes)  Mouse report
    0x02  modifier:u8 keycode:u8             (3 bytes)  Key down
    0x03  (none)                             (1 byte)   Release all keys

The fixture ``relay_and_buf`` yields a ready-to-use ``PicoRelay`` instance
whose underlying ``serial.Serial`` is fully mocked; every ``write()`` call
extends a ``bytearray`` so callers can assert exact byte sequences.
"""

from __future__ import annotations

import struct
from unittest.mock import MagicMock, patch

import pytest

# Skip the entire module if pyserial is not installed so CI without hardware
# dependencies doesn't fail.
serial = pytest.importorskip("serial")

from agent.hands.pico_relay import KEY_MAP, MOD, PicoRelay  # noqa: E402


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _mouse_packet(dx: int, dy: int, wheel: int, buttons: int) -> bytes:
    """Build a 5-byte mouse packet using the wire format '=BbbbB'."""
    return struct.pack("=BbbbB", 0x01, dx, dy, wheel, buttons)


def _key_down_packet(modifier: int, keycode: int) -> bytes:
    """Build a 3-byte key-down packet."""
    return bytes([0x02, modifier, keycode])


_RELEASE_ALL = bytes([0x03])


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------


@pytest.fixture
def relay_and_buf():
    """Yield a connected PicoRelay and a bytearray capturing all serial writes.

    The serial port is fully mocked; no real USB device is required.
    The virtual cursor is initialised at (0, 0) so delta calculations are
    deterministic across every test.
    """
    buf = bytearray()
    mock_serial = MagicMock()
    mock_serial.is_open = True
    # Accumulate every write() call into buf so we can assert exact bytes.
    mock_serial.write.side_effect = buf.extend
    with patch("serial.Serial", return_value=mock_serial):
        relay = PicoRelay(port="/dev/tty.usbmodem_test", baud=115200)
        relay.connect()
        # Clear the buffer so tests don't see the auto-calibration packets
        buf.clear()
        # Force a known cursor origin so dx/dy are predictable.
        relay._cursor = (0.0, 0.0)
        yield relay, buf


# ---------------------------------------------------------------------------
# Mouse-move tests
# ---------------------------------------------------------------------------


def test_mouse_move_simple(relay_and_buf):
    """mouse_move(10, -5) must emit a single 5-byte packet with dx=10, dy=-5.

    Expected wire bytes: 0x01 0x0A 0xFB 0x00 0x00
    (0xFB is the two's-complement unsigned representation of −5 in int8.)
    """
    relay, buf = relay_and_buf

    with patch("time.sleep"):
        relay.mouse_move(10.0, -5.0)

    expected = _mouse_packet(dx=10, dy=-5, wheel=0, buttons=0)
    assert bytes(buf) == expected, (
        f"Expected {expected.hex()}, got {bytes(buf).hex()}"
    )


def test_mouse_move_chunked(relay_and_buf):
    """mouse_move(200, 0) must be split into two packets because 200 > _CHUNK.

    The implementation chunks moves into steps of at most _CHUNK (=100) units.
    Moving 200 units requires two 100-unit steps, producing 2 × 5 = 10 bytes.
    """
    relay, buf = relay_and_buf

    with patch("time.sleep"):
        relay.mouse_move(200.0, 0.0)

    assert len(buf) == 10, (
        f"Expected 10 bytes (two 5-byte packets), got {len(buf)}: {bytes(buf).hex()}"
    )

    # Verify each 5-byte chunk has dx=100 and all other fields = 0.
    pkt1 = bytes(buf[:5])
    pkt2 = bytes(buf[5:])
    expected_chunk = _mouse_packet(dx=100, dy=0, wheel=0, buttons=0)
    assert pkt1 == expected_chunk, f"Packet 1: expected {expected_chunk.hex()}, got {pkt1.hex()}"
    assert pkt2 == expected_chunk, f"Packet 2: expected {expected_chunk.hex()}, got {pkt2.hex()}"


# ---------------------------------------------------------------------------
# Mouse-click tests
# ---------------------------------------------------------------------------


def test_mouse_click_left(relay_and_buf):
    """mouse_click('left') sends button-down then button-up packets.

    Down:  0x01 0x00 0x00 0x00 0x01   (buttons bit 0 = left)
    Up:    0x01 0x00 0x00 0x00 0x00
    """
    relay, buf = relay_and_buf

    with patch("time.sleep"):
        relay.mouse_click("left")

    expected = (
        _mouse_packet(dx=0, dy=0, wheel=0, buttons=0x01)  # press
        + _mouse_packet(dx=0, dy=0, wheel=0, buttons=0x00)  # release
    )
    assert bytes(buf) == expected, (
        f"Expected {expected.hex()}, got {bytes(buf).hex()}"
    )


def test_mouse_click_right(relay_and_buf):
    """mouse_click('right') uses bit 1 (0x02) in the buttons byte.

    Down:  0x01 0x00 0x00 0x00 0x02
    Up:    0x01 0x00 0x00 0x00 0x00
    """
    relay, buf = relay_and_buf

    with patch("time.sleep"):
        relay.mouse_click("right")

    expected = (
        _mouse_packet(dx=0, dy=0, wheel=0, buttons=0x02)  # press
        + _mouse_packet(dx=0, dy=0, wheel=0, buttons=0x00)  # release
    )
    assert bytes(buf) == expected, (
        f"Expected {expected.hex()}, got {bytes(buf).hex()}"
    )


# ---------------------------------------------------------------------------
# Mouse-scroll test
# ---------------------------------------------------------------------------


def test_mouse_scroll(relay_and_buf):
    """mouse_scroll(-3) encodes wheel=−3 (0xFD) with dx=dy=buttons=0.

    Expected: 0x01 0x00 0x00 0xFD 0x00
    (0xFD is the two's-complement unsigned representation of −3 in int8.)
    """
    relay, buf = relay_and_buf

    with patch("time.sleep"):
        relay.mouse_scroll(-3)

    expected = _mouse_packet(dx=0, dy=0, wheel=-3, buttons=0)
    assert bytes(buf) == expected, (
        f"Expected {expected.hex()}, got {bytes(buf).hex()}"
    )


# ---------------------------------------------------------------------------
# Keyboard tests
# ---------------------------------------------------------------------------


def test_key_press_ctrl_c(relay_and_buf):
    """key_press('ctrl', 'c') sends 0x02 with modifier=0x01, keycode=0x06, then 0x03.

    MOD['ctrl'] == 0x01, KEY_MAP['c'] == 0x06.
    """
    relay, buf = relay_and_buf

    with patch("time.sleep"):
        relay.key_press("ctrl", "c")

    expected = _key_down_packet(modifier=MOD["ctrl"], keycode=KEY_MAP["c"]) + _RELEASE_ALL
    assert bytes(buf) == expected, (
        f"Expected {expected.hex()}, got {bytes(buf).hex()}"
    )


def test_key_press_cmd_space(relay_and_buf):
    """key_press('cmd', 'space') sends modifier=0x08, keycode=0x2C, then 0x03.

    MOD['cmd'] == 0x08, KEY_MAP['space'] == 0x2C.
    """
    relay, buf = relay_and_buf

    with patch("time.sleep"):
        relay.key_press("cmd", "space")

    expected = _key_down_packet(modifier=MOD["cmd"], keycode=KEY_MAP["space"]) + _RELEASE_ALL
    assert bytes(buf) == expected, (
        f"Expected {expected.hex()}, got {bytes(buf).hex()}"
    )


def test_hotkey_same_as_key_press(relay_and_buf):
    """hotkey('shift', 'a') behaves identically to key_press('shift', 'a').

    Expected: 0x02 0x02 0x04 then 0x03
    MOD['shift'] == 0x02, KEY_MAP['a'] == 0x04.
    """
    relay, buf = relay_and_buf

    with patch("time.sleep"):
        relay.hotkey("shift", "a")

    expected = _key_down_packet(modifier=MOD["shift"], keycode=KEY_MAP["a"]) + _RELEASE_ALL
    assert bytes(buf) == expected, (
        f"Expected {expected.hex()}, got {bytes(buf).hex()}"
    )


# ---------------------------------------------------------------------------
# type_text tests
# ---------------------------------------------------------------------------


def test_type_text_lowercase(relay_and_buf):
    """type_text('hi', interval_ms=0) sends one key-down+release pair per character.

    'h' → KEY_MAP['h'] == 0x0B, no shift modifier (0x00)
    'i' → KEY_MAP['i'] == 0x0C, no shift modifier (0x00)

    Expected bytes: 0x02 0x00 0x0B 0x03  0x02 0x00 0x0C 0x03
    """
    relay, buf = relay_and_buf

    with patch("time.sleep"):
        relay.type_text("hi", interval_ms=0)

    expected = (
        _key_down_packet(modifier=0x00, keycode=KEY_MAP["h"]) + _RELEASE_ALL
        + _key_down_packet(modifier=0x00, keycode=KEY_MAP["i"]) + _RELEASE_ALL
    )
    assert bytes(buf) == expected, (
        f"Expected {expected.hex()}, got {bytes(buf).hex()}"
    )


def test_type_text_uppercase(relay_and_buf):
    """type_text('Hi', interval_ms=0) uses shift for the uppercase 'H'.

    'H' → shift + KEY_MAP['h']: modifier=0x02, keycode=0x0B
    'i' → no shift: modifier=0x00, keycode=0x0C

    Expected bytes: 0x02 0x02 0x0B 0x03  0x02 0x00 0x0C 0x03
    """
    relay, buf = relay_and_buf

    with patch("time.sleep"):
        relay.type_text("Hi", interval_ms=0)

    expected = (
        _key_down_packet(modifier=MOD["shift"], keycode=KEY_MAP["h"]) + _RELEASE_ALL
        + _key_down_packet(modifier=0x00, keycode=KEY_MAP["i"]) + _RELEASE_ALL
    )
    assert bytes(buf) == expected, (
        f"Expected {expected.hex()}, got {bytes(buf).hex()}"
    )


# ---------------------------------------------------------------------------
# Cursor-tracking test
# ---------------------------------------------------------------------------


def test_cursor_tracking(relay_and_buf):
    """After mouse_move(50, 30) the internal _cursor must be updated to (50.0, 30.0).

    PicoRelay tracks a virtual cursor position to compute relative deltas for
    subsequent move calls.  This test verifies state is updated correctly.
    """
    relay, buf = relay_and_buf

    with patch("time.sleep"):
        relay.mouse_move(50.0, 30.0)

    assert relay._cursor == (50.0, 30.0), (
        f"Expected cursor (50.0, 30.0), got {relay._cursor}"
    )


# ---------------------------------------------------------------------------
# Drag test
# ---------------------------------------------------------------------------


def test_mouse_drag_sends_press_and_release(relay_and_buf):
    """mouse_drag(0,0, 10,0, duration_ms=16) must press and then release left button.

    The drag sequence must:
    - Contain at least one 0x01 packet with buttons=0x01 (button pressed).
    - End with a 0x01 packet with buttons=0x00 (button released).

    We do not assert the exact number of interpolation steps because the
    implementation may vary, but the press/release framing is mandatory.
    """
    relay, buf = relay_and_buf

    with patch("time.sleep"):
        relay.mouse_drag(0, 0, 10, 0, duration_ms=16)

    # Buffer must be non-empty and a multiple of 5 bytes (all mouse packets).
    assert len(buf) > 0, "No bytes were written during drag"
    assert len(buf) % 5 == 0, (
        f"Buffer length {len(buf)} is not a multiple of 5; "
        f"unexpected non-mouse packets in drag sequence"
    )

    # Parse all packets.
    packets = [buf[i : i + 5] for i in range(0, len(buf), 5)]

    # Verify at least one packet has buttons=0x01 (left button pressed).
    press_packets = [p for p in packets if p[0] == 0x01 and p[4] == 0x01]
    assert press_packets, "No button-press packet (buttons=0x01) found during drag"

    # The final packet must release the button (buttons=0x00).
    last_packet = packets[-1]
    assert last_packet[0] == 0x01 and last_packet[4] == 0x00, (
        f"Drag must end with button-release packet; got {bytes(last_packet).hex()}"
    )
