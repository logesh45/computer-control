Project Blueprint: Air-Gapped Proxy Agent
1. System Architecture Overview
This system operates entirely outside the corporate OS environment. It relies on a one-way video intake (HDMI) and a one-way peripheral output (Bluetooth), orchestrated by a local state machine and a multimodal LLM.

Core Subsystems
The Tap (Eyes): HDMI Splitter → USB Capture Card → Mac Mini.

The Brain (Logic): Python Daemon → OpenCV (Local triggers) + Gemini 3.1 Pro (Cognition) + Telegram (Command & Control).

The Proxy (Hands): Mac Mini → USB Serial → Raspberry Pi Pico W → Bluetooth Low Energy (BLE) HID → Corporate Laptop.

Phase 1: The Hardware Layer & Physical Setup
This phase establishes the physical air-gap bridge.

Bill of Materials (BOM):

1x HDMI 2.0/2.1 Splitter (1-in, 2-out).

1x USB 3.0 HDMI Capture Card (1080p 60fps is optimal for OCR and UI detection).

1x Raspberry Pi Pico W (or ESP32-S3).

Cabling: HDMI cables, micro-USB/USB-C data cable for the Pico.

Execution Steps:

Route the Video: Connect the corporate laptop to the splitter input. Route Output 1 to your Odyssey OLED monitor (for zero-latency manual work) and Output 2 to the USB Capture Card plugged into your Mac.

Mount the Hardware: To keep the desk setup organized and protect the bare PCB of the microcontroller, you can model and run off a custom enclosure for the Pico W and the HDMI splitter on your Bambu Lab P1S or A1.

Verify the Tap: Open QuickTime or OBS on your Mac to verify the capture card is receiving a clean, uncompressed feed of the corporate laptop.

Phase 2: Firmware & The Actuation Bridge (The Hands)
We need to turn the microcontroller into a subservient Bluetooth keyboard and mouse that blindly executes commands sent from your Mac.

Execution Steps:

Flash Firmware: Flash the Pico W with the latest CircuitPython uf2 file.

Load HID Libraries: Drop the adafruit_ble and adafruit_hid libraries into the Pico's lib folder.

Write the Listener Script: Write a code.py script on the Pico that sets up a BLE connection advertising as an "Apple Keyboard/Mouse".

Serial Parsing: The script will run a continuous loop reading sys.stdin.readline(). When it receives a JSON string like {"type": "mouse_click", "x": 500, "y": 250} from your Mac via the USB cable, it translates it to mouse.move(x, y) and mouse.click().

Pairing: Pair the Pico W to the corporate laptop via Bluetooth.

Phase 3: Local Vision & State Management (The Eyes)
Sending a 1080p frame to Gemini every 3 seconds to check for a Slack message will hit API rate limits and cost a fortune. We fill this gap with a lightweight, local OpenCV state machine.

Execution Steps:

Template Generation: Take standard screenshots of the visual triggers you care about:

Slack icon with a red notification badge.

Gmail tab with bolded "Inbox (1)" text.

The OpenCV Polling Loop: Write a Python script using cv2.VideoCapture() to read the HDMI capture feed. Run cv2.matchTemplate() at 1fps to scan for your templates.

State Management (Crucial Gap): Implement a System_State variable (e.g., IDLE, AGENT_ACTIVE, USER_ACTIVE).

Failsafe: If you are physically typing on your Bluetooth keyboard, the agent must be locked in USER_ACTIVE so it doesn't try to steal the mouse or dump code while you are working.

Phase 4: Command & Control (Telegram Integration)
The agent needs a way to alert you and receive asynchronous instructions without you having to touch the local Mac terminal.

Execution Steps:

Bot Creation: Register a new bot via BotFather on Telegram and get the API token.

Webhooks/Polling: Integrate the python-telegram-bot library into your main Python daemon.

The Alert Workflow:

OpenCV detects a Slack badge.

Agent clicks Slack to open it.

Agent takes a frame, sends it to Gemini: "Extract the latest message and sender."

Python daemon sends a Telegram push to your phone: "Message from Sarah: 'Is the API down?'"

The Command Workflow: You reply on Telegram: "Tell her I am looking into it right now." The daemon passes this back to Gemini to calculate the UI clicks and keystrokes needed to send that exact reply.

Phase 5: Advanced Workflows (VS Code Copilot)
Because the Pico W can emulate keystrokes at max Bluetooth polling rates, the agent can dump code into VS Code instantly.

Execution Steps:

Cursor Grounding (Gap Fill): Vision models cannot reliably track a 1-pixel wide blinking cursor. When instructing the agent to code via Telegram, you must establish grounding. Example prompt: "Look at the VS Code window. Go to the bottom of the app.py file and write a function to parse the incoming JSON payload."

Shortcut Strategy: The Python logic must instruct Gemini to rely on standard IDE keyboard shortcuts rather than mouse clicks.

To go to the bottom of a file, the payload sent to the Pico should be {"type": "hotkey", "keys": ["cmd", "down"]} rather than trying to click the bottom of the screen.

Code Dumping: When Gemini generates the code block, the Python script chunks it and sends it to the Pico, which fires it as rapid Keyboard.print() HID events.

Phase 6: Failsafes & Error Handling
An autonomous agent with keyboard access needs strict guardrails.

The Physical Kill Switch: The Pico W has a physical BOOTSEL button on the board. We will program the CircuitPython script to immediately sever the Bluetooth connection and halt all HID outputs if that physical button is pressed.

The Telegram Kill Switch: Implement a /stop command in Telegram that immediately flushes the serial queue and sets the agent state to IDLE.

Coordinate Bounding: Add logic to the Python daemon that checks Gemini's generated X/Y coordinates against the maximum resolution of the capture card (e.g., 1920x1080). If Gemini hallucinates a click at (5000, -200), the script drops the command.