# Phase 1 Implementation Plan: Pico 2W BLE HID Relay (Apple Wireless Keyboard identity)

## Context

Phase 0 delivered a fully working local macOS agent (camera_index=1 already reads the HDMI
capture card). Phase 1 adds the **actuation bridge**: the agent sends mouse/keyboard commands
over USB serial to a Raspberry Pi Pico 2W, which fires them as BLE HID events to the
secondary target machine.

**Decisions locked in:**
- Firmware: C / BTstack (CircuitPython and MicroPython lack Pico 2W BLE support)
- BLE identity: single device, name = **"Apple Wireless Keyboard"**, combined HID descriptor
  (mouse Report ID 1 + keyboard Report ID 2)
- The existing paired device name changes — one re-pair on the target machine required
- Serial protocol: binary, fixed-length packets over USB CDC (stdio_usb)

**Current state:**
- `usb-ble-mouse/hog_mouse/` builds and produces `hog_mouse.uf2` (mouse-only, paired,
  tested — move + click confirmed working)
- `agent/hands/executor.py` dispatches all actions via CGEvent (local Mac only)
- No `pico_relay.py` exists yet

---

## Serial Protocol (Mac → Pico, over USB CDC)

All packets are sent as raw bytes. The Pico reads 1 type byte, then a fixed number of
payload bytes determined by the type.

| Type | Payload | Total | Meaning |
|------|---------|-------|---------|
| `0x01` | `dx:i8 dy:i8 wheel:i8 buttons:u8` | 5 bytes | Mouse report |
| `0x02` | `modifier:u8 keycode:u8` | 3 bytes | Key down (held until 0x03) |
| `0x03` | _(none)_ | 1 byte | Release all keys |

- `dx`/`dy`: signed int8, range −127 to +127. Python chunks large moves into multiple packets.
- `buttons`: bitmask — bit 0 = left, bit 1 = right, bit 2 = middle.
- `modifier`: USB HID modifier bitmask — bit 0 = L-Ctrl, bit 1 = L-Shift, bit 2 = L-Alt,
  bit 3 = L-GUI (⌘/Win), bits 4–7 = right-side equivalents.
- `keycode`: USB HID keycode (0x04 = 'a' … 0x1D = 'z', 0x28 = Enter, etc.)

---

## Milestone 1: Firmware — Rename + Combined HID + Serial Protocol

Replace the demo stdin interface with the binary serial protocol, add keyboard HID, and
change the BLE device name.

### Files

| File | Action | Purpose |
|------|--------|---------|
| `usb-ble-mouse/hog_mouse/hid_descriptor.h` | **Create** | Combined HID report descriptor byte array (mouse Report ID 1 + keyboard Report ID 2) |
| `usb-ble-mouse/hog_mouse/hid_relay.h` | **Create** | Public interface: `void btstack_main(void);` |
| `usb-ble-mouse/hog_mouse/hid_relay.c` | **Create** | Full BTstack implementation (see details below) |
| `usb-ble-mouse/hog_mouse/CMakeLists.txt` | **Modify** | Replace `hog_mouse_demo.c` with `hid_relay.c`; remove `.gatt` generation; keep `pico_enable_stdio_usb(hog_mouse 1)` |

### `hid_descriptor.h` — combined descriptor

```c
static const uint8_t hid_descriptor[] = {
    // === Mouse (Report ID 1) ===
    0x05, 0x01,  // Usage Page (Generic Desktop)
    0x09, 0x02,  // Usage (Mouse)
    0xA1, 0x01,  // Collection (Application)
    0x85, 0x01,  //   Report ID (1)
    0x09, 0x01,  //   Usage (Pointer)
    0xA1, 0x00,  //   Collection (Physical)
    // Buttons (3 bits)
    0x05, 0x09, 0x19, 0x01, 0x29, 0x03,
    0x15, 0x00, 0x25, 0x01,
    0x95, 0x03, 0x75, 0x01, 0x81, 0x02,
    // Padding (5 bits)
    0x95, 0x01, 0x75, 0x05, 0x81, 0x03,
    // X, Y, Wheel (3 × int8)
    0x05, 0x01,
    0x09, 0x30, 0x09, 0x31, 0x09, 0x38,
    0x15, 0x81, 0x25, 0x7F,
    0x75, 0x08, 0x95, 0x03, 0x81, 0x06,
    0xC0, 0xC0,  // End Collections

    // === Keyboard (Report ID 2) ===
    0x05, 0x01,  // Usage Page (Generic Desktop)
    0x09, 0x06,  // Usage (Keyboard)
    0xA1, 0x01,  // Collection (Application)
    0x85, 0x02,  //   Report ID (2)
    // Modifier keys (8 bits)
    0x05, 0x07, 0x19, 0xE0, 0x29, 0xE7,
    0x15, 0x00, 0x25, 0x01,
    0x75, 0x01, 0x95, 0x08, 0x81, 0x02,
    // Reserved byte
    0x95, 0x01, 0x75, 0x08, 0x81, 0x01,
    // Keycodes (6 simultaneous)
    0x95, 0x06, 0x75, 0x08,
    0x15, 0x00, 0x25, 0x73,
    0x05, 0x07, 0x19, 0x00, 0x29, 0x73,
    0x81, 0x00,
    0xC0,        // End Collection
};
```

### `hid_relay.c` — structure

```c
// Includes: btstack.h, hids_device.h, hid_descriptor.h, pico/stdlib.h, stdio.h

// BLE name
static const char device_name[] = "Apple Wireless Keyboard";

// HID reports (in-memory, sent via hids_device_send_*_report)
static uint8_t mouse_report[5];    // report_id=1, buttons, dx, dy, wheel
static uint8_t keyboard_report[9]; // report_id=2, modifier, 0x00, keycodes[6]

// btstack_main():
//   1. gap_set_local_name(device_name)
//   2. hids_device_init(hid_descriptor, sizeof(hid_descriptor))
//   3. gap_advertisements_set_params / gap_advertisements_set_data
//   4. gap_start_advertising()
//   5. btstack_run_loop_add_timer() for serial poll every 1ms

// serial_poll_handler() — called every 1ms by btstack timer:
//   Read available bytes from stdio (non-blocking).
//   Accumulate into packet_buf[].
//   When enough bytes for current packet type, dispatch:
//     0x01 → fill mouse_report, call hids_device_request_can_send_now_event()
//     0x02 → fill keyboard_report with modifier+keycode, request send
//     0x03 → zero keyboard_report, request send

// hids_device_report_sent() callback:
//   Send the pending mouse or keyboard HID report.
```

**Key BTstack calls:**
- `hids_device_init(descriptor, len)` — registers HID service in GATT DB
- `hids_device_request_can_send_now_event(con_handle)` — get send-ready callback
- `hids_device_send_input_report(con_handle, report_id, data, len)` — fire HID event

---

## Milestone 2: Python Relay — `agent/hands/pico_relay.py`

New module. Wraps the serial connection and translates `Action` parameters into binary packets.

### Class: `PicoRelay`

```python
class PicoRelay:
    def __init__(self, port: str = "", baud: int = 115200):
        # port="" → auto-detect /dev/tty.usbmodem*
        self._port: serial.Serial
        self._cursor: tuple[float, float] = (0.0, 0.0)  # virtual position tracking

    # Connection
    def connect(self) -> None   # opens serial, logs connected port
    def disconnect(self) -> None
    def is_connected(self) -> bool

    # Mouse
    def mouse_move(self, x: float, y: float) -> None
        # Computes dx = x - cursor_x, dy = y - cursor_y
        # Chunks into ±127-unit steps, sends 0x01 packets
        # Updates self._cursor

    def mouse_click(self, button: str = "left", count: int = 1) -> None
        # Sends 0x01 with buttons bit set, then 0x01 with buttons=0
        # count > 1: repeat with 50ms gap

    def mouse_scroll(self, delta: int) -> None
        # Sends 0x01 with wheel byte set, dx=dy=buttons=0

    def mouse_drag(self, x1, y1, x2, y2, duration_ms=500) -> None
        # Move to (x1,y1), press left button, interpolate to (x2,y2), release

    # Keyboard
    def key_press(self, *keys: str) -> None
        # Resolves each key name → (modifier_bit, keycode) via KEY_MAP
        # Sends 0x02 for each non-modifier key (modifiers OR'd into modifier byte)
        # Sends 0x03 to release

    def type_text(self, text: str, interval_ms: int = 50) -> None
        # For each character, resolve to keycode (with shift if uppercase/symbol)
        # Send 0x02 + 0x03 per character with interval_ms sleep

    def hotkey(self, *keys: str) -> None
        # Same as key_press but holds all modifiers simultaneously
```

### Key constants

```python
# Modifier bits
MOD = {"ctrl": 0x01, "shift": 0x02, "alt": 0x04, "opt": 0x04,
       "cmd": 0x08, "gui": 0x08, "win": 0x08}

# Keycode table (subset shown)
KEY_MAP = {
    "a": 0x04, "b": 0x05, ..., "z": 0x1D,
    "1": 0x1E, ..., "0": 0x27,
    "enter": 0x28, "return": 0x28, "esc": 0x29,
    "backspace": 0x2A, "tab": 0x2B, "space": 0x2C,
    "f1": 0x3A, ..., "f12": 0x45,
    "right": 0x4F, "left": 0x50, "down": 0x51, "up": 0x52,
    "delete": 0x4C, "home": 0x4A, "end": 0x4D,
    "pageup": 0x4B, "pagedown": 0x4E,
    # symbols resolved via SHIFT_MAP for type_text
}
```

### Dependency

Add `pyserial` to `pyproject.toml` dependencies.

---

## Milestone 3: Config + Executor Wiring

### `agent/config.py` — `HandsConfig` additions

```python
class HandsConfig(BaseModel):
    # ... existing fields ...
    relay_mode: str = "local"   # "local" | "pico"
    pico_port: str = ""         # "" = auto-detect /dev/tty.usbmodem*
    pico_baud: int = 115200
```

### `configs/default.yaml` — hands section

```yaml
hands:
  typing_speed_ms: 50
  max_actions_per_second: 20
  retry_count: 3
  retry_backoff_ms: 500
  coordinate_bounds: {}
  relay_mode: "local"    # switch to "pico" to route through Pico
  pico_port: ""
  pico_baud: 115200
```

### `agent/hands/executor.py` — routing

`ActionExecutor.__init__` accepts `pico_relay: PicoRelay | None = None`.

When `pico_relay` is not None (i.e. `relay_mode == "pico"`), these actions route
through the relay instead of CGEvent:

| Action | Pico method |
|--------|-------------|
| `CLICK` | `mouse_move(x,y)` + `mouse_click(button, count)` |
| `CLICK_ELEMENT` | same after coord resolution |
| `TYPE_TEXT` | `type_text(text, interval_ms)` |
| `HOTKEY` | `hotkey(*keys)` |
| `SCROLL` | `mouse_move(x,y)` + `mouse_scroll(delta_y)` |
| `DRAG` | `mouse_drag(x1,y1,x2,y2,duration_ms)` |

Actions that always stay local (these control the Mac, not the target):
`ACTIVATE_APP`, `OPEN_APP`, `CLOSE_WINDOW`, `SPOTLIGHT_SEARCH`, `MENU_SELECT`,
`SCREENSHOT`, `WAIT`, `WAIT_FOR_ELEMENT`

### `agent/main.py` — wiring

```python
if config.hands.relay_mode == "pico":
    from agent.hands.pico_relay import PicoRelay
    relay = PicoRelay(config.hands.pico_port, config.hands.pico_baud)
    relay.connect()
else:
    relay = None
executor = ActionExecutor(..., pico_relay=relay)
```

---

## Milestone 4: Tests

### `tests/test_pico_relay.py`

Mock `serial.Serial` with a `BytesIO` write buffer. Assert exact packet bytes for:

| Test | Expected bytes |
|------|---------------|
| `mouse_move(10, -5)` | `0x01 0x0A 0xFB 0x00 0x00` |
| `mouse_click("left")` | `0x01 0x00 0x00 0x00 0x01` then `0x01 0x00 0x00 0x00 0x00` |
| `mouse_click("right")` | `0x01 … 0x02` then `0x01 … 0x00` |
| `mouse_scroll(-3)` | `0x01 0x00 0x00 0xFD 0x00` |
| `key_press("ctrl", "c")` | `0x02 0x01 0x06` then `0x03` |
| `key_press("cmd", "space")` | `0x02 0x08 0x2C` then `0x03` |
| `type_text("hi")` | `0x02 0x00 0x0B 0x03 0x02 0x00 0x0C 0x03` |
| chunk: `mouse_move(200, 0)` | two packets: `0x01 0x7F …` + `0x01 0x49 …` |

---

## Milestone 5: Docs

| File | Action |
|------|--------|
| `PLAN.md` (this file) | Source of truth for Phase 1 |
| `phase0-plan.md` | Archived Phase 0 plan |
| `progress.txt` | Update Phase 1 status, note re-pair requirement, add serial protocol reference |

---

## Build & Flash Workflow

```bash
# 1. Build new firmware
cd usb-ble-mouse/hog_mouse/build
cmake ..
make -j4

# 2. Flash: hold BOOTSEL on Pico, plug USB, drag hog_mouse.uf2 to RPI-RP2 volume

# 3. Re-pair on target machine
#    Bluetooth Settings → forget old "Pico Mouse" / previous device
#    Pair new "Apple Wireless Keyboard"

# 4. Test serial connection from Mac
python3 -c "
import serial, glob, time
port = glob.glob('/dev/tty.usbmodem*')[0]
s = serial.Serial(port, 115200)
# Move mouse right 50px
s.write(bytes([0x01, 50, 0, 0, 0]))
time.sleep(0.1)
s.close()
"

# 5. Run agent in pico mode
#    Edit configs/default.yaml: relay_mode: "pico"
agent-ctl
```

---

## Dependency Graph

```
Milestone 1: Firmware (hid_relay.c, hid_descriptor.h)
    │
    ▼
Milestone 2: pico_relay.py          ← depends on serial protocol from M1
    │
    ├── Milestone 3: Config + Executor wiring   ← depends on PicoRelay class from M2
    │
    └── Milestone 4: Tests          ← depends on PicoRelay class from M2
    │
    ▼
Milestone 5: Docs / progress.txt update
```

M2, M3, M4 can proceed in parallel once M1's protocol is finalised (already locked above).

---

## Re-pair Note

Changing the BLE device name invalidates the existing pairing on the target machine. Steps:
1. On **target machine**: Bluetooth Settings → remove / forget the old device
2. Flash new firmware (Milestone 1)
3. On **target machine**: Scan for Bluetooth → pair "Apple Wireless Keyboard"
4. Verify: test mouse move + keystroke from Mac serial terminal before running agent

---

## Total: 8 files changed / created across 5 milestones

| File | Status |
|------|--------|
| `usb-ble-mouse/hog_mouse/hid_descriptor.h` | Create |
| `usb-ble-mouse/hog_mouse/hid_relay.h` | Create |
| `usb-ble-mouse/hog_mouse/hid_relay.c` | Create |
| `usb-ble-mouse/hog_mouse/CMakeLists.txt` | Modify |
| `agent/hands/pico_relay.py` | Create |
| `agent/config.py` | Modify |
| `configs/default.yaml` | Modify |
| `agent/hands/executor.py` | Modify |
| `tests/test_pico_relay.py` | Create |
| `progress.txt` | Modify |
