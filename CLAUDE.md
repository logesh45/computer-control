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
```

## Architecture

This is a **Phase 0 macOS AI desktop agent**: a user chats in a browser; the agent watches the screen, reasons with an LLM (Gemini 2.5 Pro by default), and executes actions via native macOS APIs.

### Subsystem map ("Eyes → Brain → Hands")

| Layer | Package | Responsibility |
|---|---|---|
| **Eyes** | `agent/eyes/` | Screen capture (Quartz CGWindowList), OCR (Apple Vision), AX tree, change detection (OpenCV diff), visual cursor verification (Gemini), unified `ScreenContext` |
| **Brain** | `agent/brain/` | Orchestrator event loop, LLM client (Gemini/Claude/OpenAI), action planner, intent classifier, safety guard, kill switch thread |
| **Hands** | `agent/hands/` | Mouse/keyboard (CGEvent injection), app control (NSWorkspace), AppleScript bridge, clipboard, action executor |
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
- `configs/default.yaml` — frame rates, LLM settings, safety limits
- `configs/apps.json` — fuzzy app-name → bundle ID registry

### Safety mechanisms
- **Kill switch:** Cmd+Shift+Escape on a dedicated CFRunLoop thread (< 100ms response), independent of asyncio
- **Coordinate validation:** all mouse coords checked against `CGDisplayBounds` before injection
- **Rate limit:** max 20 actions/second enforced in executor
- **Confirmation gate:** destructive actions (`delete`, `send`, `close_unsaved`, `shutdown`, `install`) require user confirmation via WebSocket
- **Screen privacy:** only active window crop (not full screen) is sent to LLM
- **Cost cap:** daily API spend limit enforced (default $5/day)

### Frame rates (configurable in `configs/default.yaml`)
- IDLE: 1 FPS
- EXECUTING: 5 FPS
- USER_ACTIVE: 0.2 FPS

## Phase roadmap
Phase 0 (current) is a fully local macOS software agent. Phases 1–6 (see `md-intent.md`) add air-gapped hardware control via HDMI capture, Pico 2W BLE HID relay, Telegram remote command, and physical failsafes. The Brain and Eyes modules are explicitly designed for reuse across all phases.
