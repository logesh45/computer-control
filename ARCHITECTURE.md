# Computer Control Agent — Architecture & Implementation Plan

> **Version:** 1.0
> **Phase:** 0 (Local macOS Software Agent)
> **Status:** Implemented

---

## What Is This?

An AI agent that controls a macOS computer through a web chat interface, screen understanding, and native automation APIs. The user types instructions in a browser; the agent watches the screen, plans multi-step actions via a multimodal LLM, and executes them using macOS native APIs — no external hardware required.

Subsequent phases (1–6, defined in `md-intent.md`) extend the agent with optional **HDMI capture + Pico BLE HID relay** for controlling a secondary machine in hardware-research setups.

---

## Quick Start

```bash
# 1. Store your LLM API key in macOS Keychain
security add-generic-password -s computer-control-agent -a gemini-api-key -w 'YOUR_GEMINI_KEY'

# 2. Create venv and install
python3 -m venv venv
source venv/bin/activate
pip install -e .[dev]

# 3. Grant macOS permissions (Accessibility + Screen Recording)
bash scripts/setup_permissions.sh

# 4. Start the agent
agent-ctl                         # uses http://127.0.0.1:8420
agent-ctl --port 9000             # custom port
agent-ctl --debug                 # verbose logging
```

Kill switch: **Cmd+Shift+Escape** (stops all activity immediately, <100ms)

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        macOS Host Machine                           │
│                                                                     │
│  ┌───────────┐    ┌──────────────┐    ┌──────────────────────────┐  │
│  │  Chat UI  │    │    Brain     │    │         Hands            │  │
│  │           │    │              │    │                          │  │
│  │ FastAPI   │◀──▶│ Orchestrator │───▶│ CGEvent (mouse/keyboard) │  │
│  │ WebSocket │    │ LLM Client   │    │ NSWorkspace (apps)       │  │
│  │ HTML/JS   │    │ Action Plan  │    │ AppleScript bridge       │  │
│  │           │    │ Safety Guard │    │ NSPasteboard             │  │
│  └───────────┘    └──────────────┘    └──────────────────────────┘  │
│                          ▲  ▲                                        │
│  ┌───────────┐           │  │         ┌──────────────────────────┐  │
│  │   Eyes    │───────────┘  │         │         Memory           │  │
│  │           │              │         │                          │  │
│  │ Screen    │              │         │ SQLite action log        │  │
│  │ Capture   │              │         │ Conversation buffer      │  │
│  │ OCR       │              │         │ App registry             │  │
│  │ AX Tree   │              │         │ Config (YAML)            │  │
│  │ OpenCV    │              │         └──────────────────────────┘  │
│  └───────────┘              │                                        │
│                             │                                        │
│  ┌─────────────────────┐    │                                        │
│  │  Comms (Telegram)   │────┘                                        │
│  │                     │                                             │
│  │ TelegramClient      │                                             │
│  │ Operator C&C        │                                             │
│  │ notify_operator     │                                             │
│  └─────────────────────┘                                             │
└─────────────────────────────────────────────────────────────────────┘
```

---

## Subsystems

### Chat UI (`agent/chat/`, `web/`)
- **FastAPI** backend with **WebSocket** for bidirectional real-time communication
- Lightweight **HTML/CSS/JS** frontend — dark theme, no frameworks
- Streaming progress updates as each action step executes
- Confirmation dialogs for destructive actions
- Command history (↑/↓), Escape to cancel, auto-reconnect

**WebSocket Protocol:**
| Direction | Message | Description |
|---|---|---|
| → Server | `{type: "message", content: "..."}` | User sends a command |
| → Server | `{type: "cancel"}` | User cancels execution |
| → Server | `{type: "confirm_response", approved: bool}` | User responds to confirmation |
| ← Client | `{type: "status", state, message}` | Agent state change |
| ← Client | `{type: "progress", step, total, action}` | Action step progress |
| ← Client | `{type: "response", content, screenshot?}` | Agent response with optional screenshot |
| ← Client | `{type: "confirm", message, plan_id}` | Confirmation request |
| ← Client | `{type: "error", message}` | Error notification |

---

### Eyes (`agent/eyes/`)
Screen perception pipeline — runs concurrently via `asyncio.gather`:

| File | Component | Technology |
|---|---|---|
| `screen_capture.py` | `ScreenCapture` | `CGWindowListCreateImage` → PNG bytes |
| `window_manager.py` | `WindowManager` | `CGWindowListCopyWindowInfo` |
| `ocr.py` | `OCREngine` | Apple `Vision.framework` `VNRecognizeTextRequest` |
| `ax_tree.py` | `AccessibilityTree` | `AXUIElementCreateApplication` |
| `change_detector.py` | `ChangeDetector` | OpenCV `cv2.absdiff` |
| `perception.py` | `ScreenPerception` | Unified facade → `ScreenContext` |

**Adaptive frame rates** (from config):
- `IDLE`: 1 FPS — passive monitoring
- `EXECUTING`: 5 FPS — tracking action results
- `USER_ACTIVE`: 0.2 FPS — minimal background

**Important:** Apple Vision OCR uses normalized coordinates with **bottom-left origin**. The `ocr.py` module flips the Y-axis to top-left convention for consistency.

---

### Brain (`agent/brain/`)

| File | Component | Responsibility |
|---|---|---|
| `llm_client.py` | `LLMClient` (ABC) | Pluggable provider abstraction |
| `llm_client.py` | `GeminiClient` | Google Gemini API (default) |
| `llm_client.py` | `ClaudeClient` | Anthropic Claude API |
| `llm_client.py` | `OpenAIClient` | OpenAI GPT-4o API |
| `prompts.py` | `SYSTEM_PROMPT` | System prompt + `format_user_turn()` |
| `intent_classifier.py` | `IntentClassifier` | Rule-based: COMMAND/QUERY/DICTATION/CANCEL/CONFIRMATION |
| `safety_guard.py` | `SafetyGuard` | Coordinate bounds, destructive action detection |
| `action_planner.py` | `ActionPlanner` | LLM → `ActionPlan`, `replan()` on failure |
| `orchestrator.py` | `Orchestrator` | Main async event loop |
| `kill_switch.py` | `KillSwitchMonitor` | Dedicated CFRunLoop thread, Cmd+Shift+Escape |
| `input_monitor.py` | `PhysicalInputMonitor` | Detects physical input, triggers USER_ACTIVE |

**LLM providers** — configure in `configs/default.yaml`:
```yaml
brain:
  llm:
    provider: "gemini"   # or "claude" or "openai"
    model: "gemini-2.5-pro"
```
API keys are read from macOS Keychain:
```bash
security add-generic-password -s computer-control-agent -a gemini-api-key -w 'KEY'
security add-generic-password -s computer-control-agent -a anthropic-api-key -w 'KEY'
security add-generic-password -s computer-control-agent -a openai-api-key -w 'KEY'
security add-generic-password -s computer-control-agent -a telegram-bot-token -w 'TOKEN'
```

**Action Plan JSON Schema** (what the LLM must return):
```json
{
  "reasoning": "step-by-step thought process",
  "actions": [
    {"type": "activate_app", "params": {"app_name": "Slack"}},
    {"type": "click_element", "params": {"element_label": "Message field"}},
    {"type": "type_text", "params": {"text": "I'll look into it."}},
    {"type": "hotkey", "params": {"keys": ["return"]}}
  ],
  "chat_response": "Replied to Sarah in Slack.",
  "needs_confirmation": false
}
```

---

### Hands (`agent/hands/`)

| File | Component | Technology |
|---|---|---|
| `mouse.py` | `MouseController` | `CGEventCreateMouseEvent`, `CGEventPost` |
| `keyboard.py` | `KeyboardController` | `CGEventCreateKeyboardEvent`, `CGEventKeyboardSetUnicodeString` |
| `app_control.py` | `AppController` | `NSWorkspace`, `NSRunningApplication` |
| `applescript.py` | `AppleScriptBridge` | `osascript` subprocess |
| `clipboard.py` | `ClipboardManager` | `NSPasteboard` |
| `executor.py` | `ActionExecutor` | Unified dispatcher → `ActionResult` |

**Supported action types:**
`click`, `click_element`, `type_text`, `hotkey`, `activate_app`, `open_app`, `close_window`, `scroll`, `wait_for_element`, `wait`, `screenshot`, `drag`, `menu_select`, `spotlight_search`, `notify_operator`

**Safety:** Coordinates validated against `CGDisplayBounds` before every event. Rate limited to 20 actions/sec. Retina-aware — CGEvent uses points (logical pixels), not physical pixels.

---

---

### Comms (`agent/comms/`)

Telegram-based remote command & control for the operator:

| Feature | Detail |
|---|---|
| Inbound | Operator messages → same `_handle_message` callback as WebUI |
| Outbound | `notify_operator` action → `send_alert()` with optional screenshot |
| Security | Messages from non-operator `chat_id` silently rejected |
| Kill switch | `/stop` from Telegram → `_handle_message("/stop")` → agent halts |
| Status | `/status` returns current agent state |
| Cooldown | `alert_cooldown_s` (default 30s) prevents notification flooding |

**Enabling:**
```yaml
# configs/default.yaml
telegram:
  enabled: true
  operator_chat_id: 123456789   # your Telegram user ID
  alert_cooldown_s: 30.0
```
Token stored in Keychain (see Brain section above). Uses `python-telegram-bot` v21 async `Application` with non-blocking `updater.start_polling()` — shares the agent's asyncio event loop.

---

### State Machine (`agent/state/machine.py`)

```
STOPPED ──────────────────────────────────────────────────────────────┐
   │ start                                                             │ /stop
   ▼                                                                   │
IDLE ◀─────────────────────────────────────────────────────────┐      │
   │ message       │ physical input                             │      │
   ▼               ▼                                           │      │
PROCESSING    USER_ACTIVE ──── (timeout 3s) ───────────────────┘      │
   │                                                                   │
   ▼                                                                   │
PLANNING                                                               │
   │ confirm=false  │ confirm=true                                     │
   ▼               ▼                                                   │
EXECUTING    CONFIRMING ─── cancel ──────────────────────────────────► │
   │              │ yes                                                 │
   ▼              └──────────────────────────────────────────►  IDLE   │
VERIFYING ─── pass ──────────────────────────────────────────► IDLE   │
   │                                                                   │
   └──── fail ──► ERROR ─── recoverable ──► PLANNING                  │
                      └─── unrecoverable ──► IDLE                     │
                                                                       │
Any state ─── Cmd+Shift+Escape ─────────────────────────────────────► STOPPED
```

---

### Memory (`agent/memory/`)

| File | Storage | Purpose |
|---|---|---|
| `context.py` | In-memory deque | Rolling conversation buffer (20 turns) |
| `action_log.py` | SQLite `~/.agent/actions.db` | All actions with before/after screenshots |
| `app_registry.py` | `configs/apps.json` | Fuzzy app name → bundle ID mapping |

---

## Project Structure

```
computer-control/
├── ARCHITECTURE.md          ← This file
├── requirements.md          ← Full Phase 0 requirements spec
├── md-intent.md             ← Phase 1-6 air-gap hardware blueprint
├── pyproject.toml           ← Dependencies and entry point
│
├── agent/                   ← Main Python package
│   ├── main.py              ← Entry point (CLI + dependency wiring)
│   ├── models.py            ← Shared Pydantic data models
│   ├── config.py            ← Configuration loader (YAML + Keychain)
│   │
│   ├── state/
│   │   └── machine.py       ← Finite state machine (thread-safe)
│   │
│   ├── memory/
│   │   ├── context.py       ← Conversation buffer
│   │   ├── action_log.py    ← SQLite action logger
│   │   └── app_registry.py  ← App name → bundle ID registry
│   │
│   ├── eyes/                ← Screen perception pipeline
│   │   ├── screen_capture.py
│   │   ├── window_manager.py
│   │   ├── ocr.py
│   │   ├── ax_tree.py
│   │   ├── change_detector.py
│   │   └── perception.py    ← Unified facade
│   │
│   ├── brain/               ← Orchestration & intelligence
│   │   ├── orchestrator.py  ← Main async event loop
│   │   ├── llm_client.py    ← Pluggable LLM (Gemini/Claude/OpenAI)
│   │   ├── action_planner.py
│   │   ├── intent_classifier.py
│   │   ├── safety_guard.py
│   │   ├── prompts.py
│   │   ├── kill_switch.py   ← Cmd+Shift+Escape (dedicated thread)
│   │   └── input_monitor.py ← Physical input detection (dedicated thread)
│   │
│   ├── hands/               ← Action execution
│   │   ├── mouse.py         ← CGEvent mouse injection
│   │   ├── keyboard.py      ← CGEvent keyboard injection
│   │   ├── app_control.py   ← NSWorkspace
│   │   ├── applescript.py   ← osascript bridge
│   │   ├── clipboard.py     ← NSPasteboard
│   │   └── executor.py      ← Unified action dispatcher
│   │
│   ├── chat/                ← Web UI backend
│   │   ├── web_ui.py        ← FastAPI + WebSocket
│   │   └── input_parser.py
│   │
│   ├── feedback/            ← Response formatting
│   │   ├── formatter.py
│   │   └── menu_bar.py      ← macOS menu bar icon (rumps)
│   │
│   └── comms/               ← Remote command & control
│       └── telegram_client.py ← Telegram bot (python-telegram-bot v21)
│
├── web/                     ← Chat UI frontend
│   ├── index.html
│   ├── style.css
│   └── app.js
│
├── configs/
│   ├── default.yaml         ← Full configuration reference
│   └── apps.json            ← App registry (~22 common macOS apps)
│
├── scripts/
│   ├── install.sh
│   └── setup_permissions.sh
│
├── tests/
│   ├── test_foundation.py      ← core subsystem tests
│   └── test_telegram_client.py ← Telegram C&C tests (69 total, all passing)
│
└── usb-ble-mouse/           ← Phase 1-2: Pico 2W BLE HID relay
    ├── README.md
    ├── mouse_controller.py  ← Python Mac-side controller
    └── hog_mouse/           ← C SDK firmware (BTstack)
```

---

## Non-Functional Requirements & Targets

| Requirement | Target | Implementation |
|---|---|---|
| Message → action start | < 2 seconds | Async orchestrator, pre-cached screen context |
| Screen capture → context | < 500ms | Concurrent `asyncio.gather` for capture+OCR+AXtree |
| CPU idle | < 3% | 1 FPS polling in IDLE state |
| CPU active | < 25% | 5 FPS during EXECUTING |
| Memory | < 500 MB | Adaptive capture frame rates; LLM receives compressed screenshots |
| Startup time | < 3 seconds | Lazy init, no heavy startup work |
| Kill switch response | < 100ms | Dedicated CFRunLoop thread, not asyncio |
| API cost | Configurable | `daily_api_cost_cap_usd` in config (tracking planned) |

---

## Security & Privacy

- **Screen data:** Full-screen capture is sent to the configured LLM for planning. Use on trusted screens only; privacy-zone masking and active-window cropping are planned (`privacy_zones` in config).
- **API keys:** Stored in macOS Keychain, never in config files or environment variables.
- **Action log:** Local-only SQLite at `~/.agent/actions.db`. Purge via `/clear`.
- **Kill switch:** `Cmd+Shift+Escape` — monitored on a dedicated thread independent of asyncio.
- **Prompt injection:** System prompt instructs LLM to ignore any instructions found in screen text. Screen content wrapped in `[OCR Text: ...]` delimiter.
- **Coordinate bounding:** All click/drag coordinates validated against `CGDisplayBounds` before injection.
- **Rate limiting:** Max 20 actions/second enforced across all Hands components.

---

## Phase 1–6 Roadmap (Optional Hardware Extension)

See `md-intent.md` for full details. The Phase 0 Brain (orchestrator, LLM, action planner) and Eyes (OCR, change detection) components are **designed to be reused directly** — only the input source (HDMI capture card instead of native screen) and output target (Pico W BLE HID instead of CGEvent) change.

| Phase | Name | Status | Key Hardware/Software |
|---|---|---|---|
| 1 | Hardware Layer | ✅ Implemented | HDMI splitter, USB capture card, Pico W |
| 2 | Actuation Bridge | ✅ Implemented | Pico W BLE HID (see `usb-ble-mouse/`) |
| 3 | Local Vision | ✅ Implemented | OpenCV template matching polling loop |
| 4 | Command & Control | ✅ Implemented | Telegram bot (`agent/comms/telegram_client.py`) |
| 5 | Advanced Workflows | Planned | VS Code code dumping via BLE keystrokes |
| 6 | Failsafes | Planned | Physical kill switch, coordinate bounding |
