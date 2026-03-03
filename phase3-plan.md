# Phase 3 Implementation Plan: Physical Hardware Layer

> **Status: COMPLETE** — hardware was set up before any software was written.
> Corresponds to md-intent.md §3 "Phase 1: The Hardware Layer & Physical Setup".

## Context

This phase covers the physical air-gap bridge: the HDMI video tap and the
Bluetooth actuation relay. No code is involved — this is cabling, firmware
flashing, and pairing. Once complete, the Mac can *see* the target machine's
screen (via HDMI capture) and *control* it (via Pico 2W BLE HID).

**Hardware in use:**

| Component | Role |
|-----------|------|
| Corporate laptop | Target machine (air-gapped, no software installed) |
| 1×2 HDMI 2.0 splitter | Clones laptop display: Output 1 → monitor, Output 2 → capture card |
| USB HDMI capture dongle | Converts cloned HDMI to UVC webcam feed (camera_index=1 on Mac) |
| Mac Mini (or MacBook) | Agent host — runs Python agent, LLM calls, Pico serial |
| Raspberry Pi Pico 2W | BLE HID relay — appears to target as "Apple Wireless Keyboard" |
| USB-A cable | Pico ↔ Mac: power + CDC serial (`/dev/tty.usbmodem*`) |

---

## Milestone 1: HDMI Video Tap

### Execution

1. Connect corporate laptop HDMI output → splitter input
2. Splitter Output 1 → primary monitor (zero-latency pass-through for human use)
3. Splitter Output 2 → USB HDMI capture dongle → Mac USB port
4. Verify on Mac: open QuickTime → File → New Movie Recording → select
   capture card from camera dropdown. Clean, uncompressed feed confirmed.

### Verification

```bash
python3 - <<'EOF'
import cv2
cap = cv2.VideoCapture(1)          # camera_index 1 = capture card
ret, frame = cap.read()
print("Frame shape:", frame.shape) # expect (1080, 1920, 3) or similar
cap.release()
EOF
```

### Notes

- HDCP: use a splitter that strips HDCP (most consumer splitters do).
  If the captured frame is black, HDCP is blocking the signal.
- Resolution: capture card may down-sample to 1080p even if source is
  4K. The agent's LLM vision is robust to this — 1080p is sufficient.
- Latency: ~100–200 ms capture lag acceptable; agent does not react in
  real-time, it reads frames at 1–5 FPS.
- `camera_index` is set in `configs/default.yaml` under `eyes.camera_index`.
  Switch at runtime via the menu bar "Select Camera" submenu.

---

## Milestone 2: Pico 2W Firmware Flash

### Build

```bash
# Prerequisites: pico-sdk 2.2.0 with BTstack submodule
cd usb-ble-mouse/hog_mouse/build
cmake -G Ninja ..
ninja -j4
# Output: hog_mouse.uf2 (~808 KB)
```

### Flash

1. Hold `BOOTSEL` button on Pico 2W while plugging USB into Mac
2. Pico mounts as `RPI-RP2` mass storage volume
3. Drag `hog_mouse.uf2` onto the volume — it auto-ejects and reboots
4. Pico re-enumerates as USB CDC serial device (`/dev/tty.usbmodem*`)

### Verify serial

```bash
python3 usb-ble-mouse/mouse_controller.py
# Control > m 50,0     ← should move mouse right 50px on target
# Control > t hello    ← should type "hello" on target
```

---

## Milestone 3: Bluetooth Pairing on Target Machine

### Steps

1. On target machine: System Settings → Bluetooth → enable Bluetooth
2. Scan for devices — "Apple Wireless Keyboard" appears (from Pico 2W)
3. Click Connect / Pair
4. No PIN required (firmware uses `IO_CAPABILITY_NO_INPUT_NO_OUTPUT` +
   `SM_AUTHREQ_JUST_WORKS`)
5. macOS accepts the pairing immediately; device stays bonded across reboots

### Re-pairing notes

If the firmware is reflashed with a different BLE identity (e.g., name or
address change), the old pairing becomes stale. To re-pair:
1. Target machine: Bluetooth Settings → find old device → Forget
2. Flash new firmware (Pico auto-reboots)
3. Pair "Apple Wireless Keyboard" again

---

## Milestone 4: End-to-End Smoke Test

Run these from the Mac before handing off to the software agent:

```bash
# 1. Mouse move
python3 usb-ble-mouse/mouse_controller.py
Control > m 100,0        # cursor moves right on target ✓
Control > m -100,0       # cursor moves left on target ✓
Control > s              # square pattern ✓

# 2. Keyboard
Control > t hello world  # "hello world" appears on target ✓
Control > k enter        # Enter key ✓

# 3. Record mode (hands-free test)
Control > r
  Type what you want to send: open terminal
  5… 4… 3… 2… 1… Sending!
  Done — sent: 'open terminal' ✓
```

### Tuning typing speed

Default: 15 ms hold + 15 ms interval ≈ 33 chars/sec. If keys are dropped
(especially on Windows targets), increase both values:

```bash
python3 usb-ble-mouse/mouse_controller.py --hold 30 --interval 30
# ~17 chars/sec, more reliable on slow Bluetooth stacks
```

---

## Hardware Notes

### Why Pico 2W, not Pico W?

The RP2350 chip in the Pico 2W has the same CYW43439 Bluetooth module as
the original Pico W, but with a faster CPU. BTstack runs on both. Either
works; the 2W was used here.

### Why C / BTstack, not CircuitPython + Adafruit?

CircuitPython's `adafruit_ble` and `adafruit_hid` libraries do not have
working BLE HID support for the Pico 2W on macOS — pairing silently fails.
BTstack (bundled with pico-sdk) is the only reliable path. See phase1-plan.md
for the full firmware architecture.

### pico-sdk location

`usb-ble-mouse/pico-sdk/` is gitignored (2.2 GB). Clone manually:

```bash
cd usb-ble-mouse
git clone --branch 2.2.0 https://github.com/raspberrypi/pico-sdk.git
cd pico-sdk && git submodule update --init lib/btstack lib/tinyusb \
    lib/cyw43-driver lib/mbedtls lib/lwip
```

---

## Files Changed / Created

No Python agent files modified in this phase.

| Artifact | Notes |
|----------|-------|
| Physical HDMI cable routing | One-time setup |
| `usb-ble-mouse/hog_mouse/build/hog_mouse.uf2` | Gitignored build output |
| Pico 2W bonding record on target machine | Stored in target's Bluetooth subsystem |
| `configs/default.yaml` → `eyes.camera_index: 1` | Set once, committed |
