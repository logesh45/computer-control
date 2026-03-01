# Project Blueprint: Air-Gapped Proxy Agent

## 1. System Architecture Overview

This system operates entirely outside the corporate OS environment. It relies on a one-way video intake (HDMI) and a one-way peripheral output (Bluetooth), orchestrated by a local state machine and a multimodal LLM. 



### Core Subsystems
* **The Tap (Eyes):** HDMI Splitter → USB Capture Card → Mac Mini.
* **The Brain (Logic):** Python Daemon → OpenCV (Local triggers) + Gemini 3.1 Pro (Cognition) + Telegram (Command & Control).
* **The Proxy (Hands):** Mac Mini → USB Serial → Raspberry Pi Pico W → Bluetooth Low Energy (BLE) HID → Corporate Laptop.

---

## 2. Hardware Requirements (Bill of Materials)

| Component | Recommendation / Spec | Purpose |
| :--- | :--- | :--- |
| **Compute Host** | Mac mini | Runs the Python agent loop, processes OpenCV video frames, and interfaces with the Gemini API. |
| **Primary Display** | Odyssey OLED monitor | Receives the uncompressed, lag-free HDMI pass-through from the splitter for zero-latency manual work. |
| **Video Splitter** | 1x2 HDMI 2.0/2.1 Splitter | Clones the work laptop's display output without triggering HDCP or resolution downgrades. |
| **Capture Card** | USB 3.0 HDMI Capture Dongle | Converts the cloned HDMI signal into a standard UVC (USB Video Class) webcam feed for the Mac. |
| **Microcontroller** | Raspberry Pi Pico W | Acts as the Bluetooth HID bridge. Fast enough to process incoming serial data and instantly fire BLE packets. |
| **Enclosures** | PLA Filament | Custom 3D-printed housings for the bare PCB microcontroller and splitter, printed on a Bambu Lab P1S or A1 to protect against shorts and organize the desk. |

---

## 3. Phase 1: The Hardware Layer & Physical Setup

This phase establishes the physical air-gap bridge.

### Execution Steps
1. **Route the Video:** Connect the corporate laptop to the splitter input. Route Output 1 to your primary monitor and Output 2 to the USB Capture Card plugged into your Mac.
2. **Mount the Hardware:** Print and assemble the custom enclosures to secure the Pico W and the HDMI splitter.
3. **Verify the Tap:** Open QuickTime or OBS on your Mac to verify the capture card is receiving a clean, uncompressed feed of the corporate laptop.

---

## 4. Phase 2: Firmware & The Actuation Bridge (The Hands)

Turn the microcontroller into a subservient Bluetooth keyboard and mouse that blindly executes commands sent from the host Mac.

### Execution Steps
1. **Flash Firmware:** Flash the Pico W with the latest CircuitPython `.uf2` file.
2. **Load HID Libraries:** Drop the `adafruit_ble` and `adafruit_hid` libraries into the Pico's `lib` folder.
3. **Write the Listener Script:** Write a `code.py` script on the Pico that sets up a BLE connection advertising as an "Apple Keyboard/Mouse".
4. **Serial Parsing:** Run a continuous loop reading `sys.stdin.readline()`. When it receives a JSON string like `{"type": "mouse_click", "x": 500, "y": 250}` from the Mac via USB, it translates it to `mouse.move(x, y)` and `mouse.click()`.
5. **Pairing:** Pair the Pico W to the corporate laptop via Bluetooth.

---

## 5. Phase 3: Local Vision & State Management (The Eyes)

Prevent API rate limits by using a lightweight, local OpenCV state machine instead of sending every frame to the LLM.



### Execution Steps
1. **Template Generation:** Take standard screenshots of specific visual triggers:
   * Slack icon with a red notification badge.
   * Gmail tab with bolded "Inbox (1)" text.
2. **The OpenCV Polling Loop:** Write a Python script using `cv2.VideoCapture()` to read the HDMI capture feed. Run `cv2.matchTemplate()` at 1fps to scan for the templates.
3. **State Management:** Implement a `System_State` variable (`IDLE`, `AGENT_ACTIVE`, `USER_ACTIVE`). 
   * *Critical Rule:* If the physical keyboard/mouse is in use, lock the state to `USER_ACTIVE` to prevent input collisions.

---

## 6. Phase 4: Command & Control (Telegram Integration)

Establish remote alerting and asynchronous instructions without interacting with the local Mac terminal.

### Execution Steps
1. **Bot Creation:** Register a new bot via BotFather on Telegram and retrieve the API token.
2. **Webhooks/Polling:** Integrate the `python-telegram-bot` library into the main Python daemon.
3. **The Alert Workflow:**
   * OpenCV detects a Slack badge.
   * Agent clicks Slack to open it.
   * Agent captures a frame, sends it to Gemini: *"Extract the latest message and sender."*
   * Python daemon sends a Telegram push: *"Message from Sarah: 'Is the API down?'"*
4. **The Command Workflow:** You reply on Telegram: *"Tell her I am looking into it right now."* The daemon passes this to Gemini to calculate the UI clicks and keystrokes needed to send that exact reply via the Pico W.

---

## 7. Phase 5: Advanced Workflows (VS Code Copilot)

Utilize the rapid BLE polling rate to dump code into the IDE efficiently.

### Execution Steps
1. **Cursor Grounding:** Establish grounding via prompt (e.g., *"Look at the VS Code window. Go to the bottom of the `app.py` file and write a function..."*).
2. **Shortcut Strategy:** Instruct Gemini to rely on standard IDE keyboard shortcuts (e.g., `Cmd + Down Arrow`) instead of raw mouse clicks to navigate the text editor safely.
3. **Code Dumping:** Chunk the LLM-generated code in the Python script and send it sequentially to the Pico W, which fires it as rapid `Keyboard.print()` HID events.

---

## 8. Phase 6: Failsafes & Error Handling

Implement strict guardrails for the autonomous agent.

### Execution Steps
1. **The Physical Kill Switch:** Program the Pico W's physical `BOOTSEL` button to immediately sever the Bluetooth connection and halt all HID outputs when pressed.
2. **The Telegram Kill Switch:** Implement a `/stop` command in the Telegram bot that immediately flushes the serial queue on the Mac and forces the agent state to `IDLE`.
3. **Coordinate Bounding:** Add logic to the Python daemon that checks Gemini's generated X/Y coordinates against the maximum resolution of the capture card (e.g., 1920x1080). Drop commands that exceed physical bounds.