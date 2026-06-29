# Project Blueprint: Multi-Phase Computer-Use Agent

> **Note:** Phase 0 (local macOS agent) is the primary showcase. Phases 1–6 describe an **optional hardware extension** for controlling a **secondary machine you own** via HDMI capture and a Pico BLE HID relay — useful for computer-use research, not for bypassing device policies.

## 1. System Architecture Overview

The full stack combines screen perception, LLM planning, and actuation. Phase 0 runs entirely on one Mac using native APIs. Later phases add:

- **Video intake:** HDMI splitter → USB capture card → host Mac
- **Actuation bridge:** host Mac → USB serial → Pico 2W → BLE HID → secondary machine

### Core Subsystems

* **The Tap (Eyes):** HDMI capture card or native screen capture → host Mac
* **The Brain (Logic):** Python agent → OpenCV change detection + multimodal LLM + optional Telegram C&C
* **The Proxy (Hands):** Mac → Pico 2W BLE HID relay → secondary machine (keyboard + mouse)

---

## 2. Hardware Requirements (Bill of Materials)

| Component | Recommendation / Spec | Purpose |
| :--- | :--- | :--- |
| **Compute Host** | Mac mini | Runs the Python agent loop and LLM calls |
| **Primary Display** | External monitor | HDMI pass-through for manual use on the secondary machine |
| **Video Splitter** | 1x2 HDMI splitter | Clone secondary machine display to monitor + capture card |
| **Capture Card** | USB 3.0 HDMI capture dongle | UVC feed for OpenCV / agent eyes |
| **Microcontroller** | Raspberry Pi Pico 2W | BLE HID bridge (mouse + keyboard) |
| **Enclosures** | 3D-printed | Protect boards and organize desk wiring |

---

## 3. Phase 1: Hardware Layer & Physical Setup

Establish the video path from a secondary machine to the host Mac.

### Execution Steps

1. **Route the video:** Secondary machine HDMI → splitter → monitor + capture card on host Mac
2. **Mount hardware:** Enclose Pico and splitter safely
3. **Verify capture:** QuickTime/OBS on the Mac shows a clean feed from the capture card

---

## 4. Phase 2: Firmware & Actuation Bridge (The Hands)

Flash the Pico as a BLE HID device that executes serial commands from the host Mac.

### Execution Steps

1. **Flash firmware:** Build and flash `usb-ble-mouse/hog_mouse` (BTstack HID relay)
2. **Device name:** Advertises as **"Apple Wireless Keyboard"** (combined mouse + keyboard)
3. **Serial protocol:** Binary HID packets over USB CDC from the Mac
4. **Pairing:** Pair the Pico to the secondary machine over Bluetooth

---

## 5. Phase 3: Local Vision & State Management (The Eyes)

Use OpenCV on the capture feed to reduce unnecessary LLM calls.

### Execution Steps

1. **Templates:** Screenshot triggers (badges, inbox counts, etc.)
2. **Polling loop:** `cv2.matchTemplate()` at low FPS
3. **State machine:** `IDLE`, `AGENT_ACTIVE`, `USER_ACTIVE` — defer to human input when the user is active

---

## 6. Phase 4: Command & Control (Telegram Integration)

Remote alerts and async commands via a Telegram bot (optional).

### Execution Steps

1. **Bot token:** Store in macOS Keychain (`telegram-bot-token`)
2. **Operator allowlist:** `operator_chat_id` in config
3. **Alert workflow:** OpenCV trigger → agent action → optional Telegram notification

---

## Ethical use

Use only on **machines and accounts you control**. This project is intended for computer-use research, demos, and personal automation — not to circumvent employer security policies or impersonate vendor hardware.
