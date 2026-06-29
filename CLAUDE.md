# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Install (requires Python 3.11+, macOS 14+)
python3 -m venv venv && source venv/bin/activate
pip install -e .[dev]

# Run the agent (web UI at http://127.0.0.1:8420)
agent-ctl
agent-ctl --port 9000 --debug --config configs/default.yaml

# Tests
pytest
pytest -v tests/test_foundation.py

# Lint / format
ruff check
ruff format
```

**API key setup (macOS Keychain — never in config files or env vars):**
```bash
security add-generic-password -s computer-control-agent -a gemini-api-key -w 'KEY'
security add-generic-password -s computer-control-agent -a anthropic-api-key -w 'KEY'
security add-generic-password -s computer-control-agent -a openai-api-key -w 'KEY'
security add-generic-password -s computer-control-agent -a telegram-bot-token -w 'TOKEN'
```

## Architecture

This is a **Phase 4 macOS AI desktop agent**: a user chats in a browser (or Telegram); the agent watches the screen, reasons with an LLM (Gemini 2.5 Pro by default), and executes actions via native macOS APIs. Phases 1–4 are complete.

### Subsystem map ("Eyes → Brain → Hands")

| Layer | Package | Responsibility |
|---|---|---|
| **Eyes** | `agent/eyes/` | Screen capture (Quartz CGWindowList), OCR (Apple Vision), AX tree, change detection (OpenCV diff), visual cursor verification (Gemini), unified `ScreenContext` |
| **Brain** | `agent/brain/` | Orchestrator event loop, LLM client (Gemini/Claude/OpenAI), action planner, intent classifier, safety guard, kill switch thread |
| **Hands** | `agent/hands/` | Mouse/keyboard (CGEvent injection), app control (NSWorkspace), AppleScript bridge, clipboard, action executor |
| **Comms** | `agent/comms/` | Telegram bot C&C — operator alerts (`notify_operator`), inbound commands, `/stop` remote kill switch |
| **Chat UI** | `agent/chat/` | FastAPI WebSocket server + input parser |
| **Memory** | `agent/memory/` | Conversation buffer (deque, 20 turns), SQLite action log, app registry |
| **State** | `agent/state/machine.py` | Thread-safe FSM: IDLE → PROCESSING → PLANNING → EXECUTING → VERIFYING |
| **Feedback** | `agent/feedback/` | Response formatter, rumps menu bar icon |
| **Frontend** | `web/` | Plain HTML/CSS/JS dark-themed chat |

### State machine
```
IDLE → PROCESSING → PLANNING → CONFIRMING (if needed)
                             → EXECUTING → VERIFYING → IDLE
                                                      → ERROR
IDLE ← USER_ACTIVE (physical input detected, 3s timeout)
```

### LLM action flow
The orchestrator calls `ActionPlanner` which sends the current `ScreenContext` + conversation history to the LLM and receives a structured `ActionPlan`:
```json
{
  "reasoning": "...",
  "actions": [{"type": "click_element", "params": {"element_label": "..."}}],
  "chat_response": "...",
  "needs_confirmation": false
}
```
`Executor` dispatches each action; `SafetyGuard` validates coordinates and blocks destructive actions requiring confirmation.

### Key files
- `agent/main.py` — entry point, wires all subsystems
- `agent/config.py` — YAML config loader with Keychain integration
- `agent/models.py` — all shared Pydantic models (`Action`, `ActionPlan`, `ScreenContext`, `UserIntent`, etc.)
- `agent/brain/orchestrator.py` — main async event loop
- `agent/brain/llm_client.py` — pluggable LLM abstraction
- `agent/eyes/perception.py` — aggregates all Eye modules into `ScreenContext`
- `agent/hands/executor.py` — action dispatcher
- `agent/comms/telegram_client.py` — Telegram operator C&C
- `configs/default.yaml` — frame rates, LLM settings, safety limits, telegram config
- `configs/apps.json` — fuzzy app-name → bundle ID registry

### Safety mechanisms
- **Kill switch:** Cmd+Shift+Escape on a dedicated CFRunLoop thread (< 100ms response), independent of asyncio
- **Coordinate validation:** all mouse coords checked against `CGDisplayBounds` before injection
- **Rate limit:** max 20 actions/second enforced in executor
- **Confirmation gate:** destructive actions (`delete`, `send`, `close_unsaved`, `shutdown`, `install`) require user confirmation via WebSocket
- **Screen privacy:** full-screen capture is sent to the LLM today; configure trusted use only — privacy zones and window cropping are planned
- **Cost cap:** daily API spend limit enforced (default $5/day)

### Frame rates (configurable in `configs/default.yaml`)
- IDLE: 1 FPS
- EXECUTING: 5 FPS
- USER_ACTIVE: 0.2 FPS

## Phase roadmap
Phases 1–4 are complete. Phases 5–6 (see `md-intent.md`) add advanced workflows (VS Code BLE keystrokes) and physical failsafes. The Brain and Eyes modules are designed for reuse across all phases.

| Phase | Status | Description |
|---|---|---|
| 0 | ✅ | Local macOS software agent (CGEvent + NSWorkspace) |
| 1 | ✅ | Hardware layer — HDMI capture, Pico 2W relay |
| 2 | ✅ | Actuation bridge — Pico BLE HID firmware |
| 3 | ✅ | Local vision — OpenCV polling, state machine |
| 4 | ✅ | Telegram C&C — `agent/comms/telegram_client.py` |
| 5 | Planned | Advanced workflows — VS Code BLE code dump |
| 6 | Planned | Failsafes — physical kill switch |
