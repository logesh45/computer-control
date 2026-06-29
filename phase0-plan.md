# Phase 0 Implementation Plan: macOS Computer Control Agent

## Context

This project builds an AI agent that controls macOS through a web chat interface, screen understanding, and native automation APIs. The user types instructions in a web chat, the agent watches the screen, plans actions via a multimodal LLM, and executes them. No Phase 0 code exists yet — we're building from scratch, targeting the full Phase 0 scope (AC-01 through AC-08).

**Key decisions:**
- **Chat UI:** Web-first (FastAPI + WebSocket + HTML/JS)
- **LLM:** Pluggable provider abstraction (Gemini default, swappable to Claude/GPT-4o)
- **Existing work:** `usb-ble-mouse/` has a working Pico 2W BLE relay (Phase 1-2 hardware, not needed here)

---

## Milestone 1: Foundation — Models, Config, State Machine, Memory

Everything depends on shared types and configuration. Build these first.

### Files (14 files)

| File | Purpose |
|---|---|
| `pyproject.toml` | Dependencies, entry point `agent-ctl = "agent.main:main"` |
| `agent/__init__.py` | Package marker |
| `agent/models.py` | Shared Pydantic models: `Action`, `ActionPlan`, `ScreenContext`, `WindowInfo`, `UIElement`, `UserIntent` enum, `ActionType` enum, `ActionResult` |
| `agent/config.py` | Pydantic `BaseSettings` loader from `configs/default.yaml`, API key from macOS Keychain via `security` CLI |
| `agent/state/__init__.py` | Exports |
| `agent/state/machine.py` | `AgentState` enum (STOPPED/IDLE/PROCESSING/PLANNING/CONFIRMING/EXECUTING/VERIFYING/ERROR/USER_ACTIVE), `StateMachine` with thread-safe transitions and `force_stop()` |
| `agent/memory/__init__.py` | Exports |
| `agent/memory/context.py` | `ConversationBuffer` — rolling deque of last 20 turns |
| `agent/memory/action_log.py` | `ActionLogger` — async SQLite via `aiosqlite`, stores actions with before/after screenshots |
| `agent/memory/app_registry.py` | `AppRegistry` — loads `configs/apps.json`, fuzzy matching ("VS Code" → `com.microsoft.VSCode`) |
| `configs/default.yaml` | Full default config from requirements Appendix C |
| `configs/apps.json` | ~20 common macOS apps with bundle IDs |
| `scripts/setup_permissions.sh` | Check Accessibility, Screen Recording, Automation permissions |
| `tests/test_foundation.py` | Tests for config, state machine, models, memory |

### Key details
- State machine transition table enforces the exact rules from spec section 4.5
- `StateMachine` uses `threading.Lock` — kill switch runs on separate thread
- Config reads API key via `subprocess.run(["security", "find-generic-password", "-s", "computer-control-agent", "-a", "gemini-api-key", "-w"])`

### Risk: Python 3.14 compatibility
The venv uses Python 3.14.3. pyobjc may not have wheels for 3.14. **First action:** test `pip install pyobjc-framework-Quartz` in current venv. If it fails, create a new venv with Python 3.12.

---

## Milestone 2: The Hands — Input Injection Engine

Pure output subsystem — no dependency on Eyes or Brain. Can test immediately.

### Files (7 files)

| File | Purpose |
|---|---|
| `agent/hands/__init__.py` | Exports `ActionExecutor` |
| `agent/hands/mouse.py` | `MouseController` — CGEvent mouse injection. Methods: `move_to`, `click`, `double_click`, `right_click`, `drag`, `scroll`. Coordinate validation against `CGDisplayBounds`. Rate limiting (20/sec). Retina-aware (CGEvent uses points, not pixels). |
| `agent/hands/keyboard.py` | `KeyboardController` — CGEvent keyboard injection. Internal keycode map (US QWERTY). Methods: `press_key`, `hotkey(*keys)`, `type_text(text, interval_ms=50)`. Uses `CGEventKeyboardSetUnicodeString` for Unicode. |
| `agent/hands/app_control.py` | `AppController` — NSWorkspace. Methods: `activate_app`, `open_app`, `close_window`, `get_running_apps`, `get_frontmost_app`. Uses `NSRunningApplication.activateWithOptions_()`. |
| `agent/hands/applescript.py` | `AppleScriptBridge` — async `osascript` execution. `menu_select(app, menu_path)` generates System Events AppleScript. |
| `agent/hands/clipboard.py` | `ClipboardManager` — NSPasteboard read/write/clear. |
| `agent/hands/executor.py` | `ActionExecutor` — dispatches `Action` models to the correct handler. Handles `spotlight_search` as a composed sequence (Cmd+Space + type). Global rate limiting. |

### Key details
- Coordinate space: CGEvent works in **points** (logical), not physical pixels. A 3456x2234 Retina display is 1728x1117 in points. `CGDisplayBounds` returns points.
- Keycode map: Use Carbon `kVK_*` constants or hardcode US QWERTY map
- `type_text` uses `CGEventKeyboardSetUnicodeString` per character with configurable inter-key delay

---

## Milestone 3: The Eyes — Screen Perception Pipeline

Pure input subsystem — captures screen state into `ScreenContext` model.

### Files (7 files)

| File | Purpose |
|---|---|
| `agent/eyes/__init__.py` | Exports `ScreenPerception` |
| `agent/eyes/screen_capture.py` | `ScreenCapture` — Primary: `CGWindowListCreateImage` (simpler). Fallback: ScreenCaptureKit if needed later. Methods: `capture_full_screen()`, `capture_window(window_id)`, `capture_region(x,y,w,h)`. Returns PNG bytes. |
| `agent/eyes/window_manager.py` | `WindowManager` — `CGWindowListCopyWindowInfo`. Returns `list[WindowInfo]`. Filters system UI windows. |
| `agent/eyes/ocr.py` | `OCREngine` — Apple Vision `VNRecognizeTextRequest`. Returns `[{"text", "bounding_box", "confidence"}]`. **Flips Y-axis** from Vision's bottom-left origin. Caches by frame hash. Runs in `asyncio.to_thread()`. |
| `agent/eyes/ax_tree.py` | `AccessibilityTree` — `AXUIElementCreateApplication(pid)`. Recursive traversal with depth limit (5) and element limit (200). Returns `list[UIElement]`. |
| `agent/eyes/change_detector.py` | `ChangeDetector` — OpenCV `cv2.absdiff` + threshold. `has_significant_change(frame_a, frame_b, threshold=0.05)`. `get_changed_regions()` returns bounding rects. |
| `agent/eyes/perception.py` | `ScreenPerception` — combines all components. `capture_context()` runs capture + OCR + windows + AX tree concurrently via `asyncio.gather`. |

### Key details
- Start with `CGWindowListCreateImage` (synchronous, simple). Add ScreenCaptureKit later if needed.
- Vision OCR: normalized coords (0-1), bottom-left origin. Convert: `screen_y = height * (1.0 - obs.origin.y - obs.size.height)`
- AX tree depth/element limits critical — Electron apps (Slack, VS Code) have enormous trees

---

## Milestone 4: The Brain — LLM Client, Planner, Safety Guard

The intelligence layer. Pluggable LLM abstraction is built here.

### Files (6 files)

| File | Purpose |
|---|---|
| `agent/brain/__init__.py` | Exports |
| `agent/brain/llm_client.py` | Abstract `LLMClient` base class + `GeminiClient`, `ClaudeClient`, `OpenAIClient` implementations. Factory: `create_llm_client(config)`. Methods: `generate()`, `generate_structured()`, `estimate_cost()`. |
| `agent/brain/prompts.py` | `SYSTEM_PROMPT` from spec 4.3.3. `format_user_turn()` composes multimodal message (screenshot + OCR + AX tree + windows + user text + history). Crops screenshot to active window. |
| `agent/brain/intent_classifier.py` | `IntentClassifier` — rule-based. Maps to `UserIntent` enum. Handles slash commands `/stop`, `/status`, `/history`, `/clear`, `/help`. |
| `agent/brain/safety_guard.py` | `SafetyGuard` — validates action plans. Coordinate bounds check, destructive action detection (sets `needs_confirmation=true`), action count limit (>50 = hallucination), loop detection. |
| `agent/brain/action_planner.py` | `ActionPlanner` — composes prompt, calls LLM, parses `ActionPlan`. `replan()` for error recovery. Fallback: raw JSON parsing if structured output fails. |

### Key details
- LLM client abstraction: `generate_structured()` tries native structured output first, falls back to raw text + `json.loads()` + Pydantic validation
- Screenshots resized to max 1920x1080, compressed as JPEG quality=80 before sending
- Privacy zones from config are applied (black rectangles) before sending to API
- Daily cost cap configured via `daily_api_cost_cap_usd` (enforcement planned)

---

## Milestone 5: The Chat UI — Web Interface

FastAPI + WebSocket + lightweight frontend.

### Files (5 files)

| File | Purpose |
|---|---|
| `agent/chat/__init__.py` | Exports |
| `agent/chat/web_ui.py` | FastAPI app. `GET /` serves HTML. `WebSocket /ws` for bidirectional streaming. Protocol: `{type, content, ...}` JSON messages (message, cancel, status, progress, response, confirm, error). |
| `agent/chat/input_parser.py` | `InputParser` — combines intent classification + slash command detection. |
| `web/index.html` | Chat UI — message list, input field, status bar, confirmation dialogs, inline screenshot thumbnails. Dark theme. |
| `web/style.css` + `web/app.js` | Styling (dark theme, status colors) + WebSocket client (reconnection, markdown rendering, command history, Escape to cancel). |

### WebSocket protocol
```
Client → Server: {"type": "message", "content": "open Safari"}
Client → Server: {"type": "cancel"}
Client → Server: {"type": "confirm_response", "plan_id": "...", "approved": true}
Server → Client: {"type": "status", "state": "PLANNING", "message": "..."}
Server → Client: {"type": "progress", "step": 2, "total": 5, "action": "..."}
Server → Client: {"type": "response", "content": "Done.", "screenshot": "base64..."}
Server → Client: {"type": "confirm", "message": "Close unsaved?", "plan_id": "..."}
Server → Client: {"type": "error", "message": "Cannot reach AI service."}
```

---

## Milestone 6: The Orchestrator — Central Nervous System

Ties everything together. The most complex component.

### Files (5 files)

| File | Purpose |
|---|---|
| `agent/brain/orchestrator.py` | `Orchestrator` class — the main async event loop. Receives chat messages → captures screen → calls LLM → executes actions → verifies → streams feedback. Handles interrupt, cancellation, and replanning. |
| `agent/brain/kill_switch.py` | `KillSwitchMonitor` — dedicated thread with `CGEventTapCreate` monitoring Cmd+Shift+Escape. Own `CFRunLoop`. Calls `force_stop()` on trigger. Guarantees <100ms response (AC-05). |
| `agent/brain/input_monitor.py` | `PhysicalInputMonitor` — dedicated thread with `CGEventTapCreate` (listen-only). Detects physical mouse/keyboard input (filters out our own CGEvent injections by PID). Triggers USER_ACTIVE state. 3-second timeout to resume. |
| `agent/feedback/formatter.py` | `ResponseFormatter` — creates WebSocket message dicts for status, progress, response, error, confirmation. |
| `agent/feedback/menu_bar.py` | Menu bar icon via `rumps` (P1). State-colored circle + quick controls. Separate process. |

### Orchestrator flow
1. Start WebUI server (background asyncio task)
2. Start screen polling (background asyncio task, adaptive rate by state)
3. Start kill switch monitor (daemon thread with CFRunLoop)
4. Start physical input monitor (daemon thread with CFRunLoop)
5. Wait for messages → `handle_message()`:
   - CANCEL → abort, transition to IDLE
   - CONFIRMATION → execute stored plan
   - COMMAND/QUERY → capture screen → plan via LLM → execute → verify → report
6. Execution loop: for each action, stream progress, capture before/after screenshots, log to SQLite, verify screen state, retry up to 3x, replan if needed (max 3 replans total per command)

---

## Milestone 7: Integration & Entry Point

### Files (3 files)

| File | Purpose |
|---|---|
| `agent/main.py` | Entry point. Loads config, checks permissions, initializes all subsystems in dependency order, starts orchestrator. CLI args: `--config`, `--port`, `--debug`. Signal handlers for graceful shutdown. |
| `scripts/install.sh` | Create venv, `pip install -e .`, run permission setup, prompt for API key storage in Keychain. |
| `tests/test_e2e.py` | End-to-end acceptance tests for AC-01 through AC-08. |

---

## Dependency Graph

```
Milestone 1: Foundation (models, config, state, memory)
    │
    ├──→ Milestone 2: Hands (input injection)     ──┐
    ├──→ Milestone 3: Eyes (screen perception)     ──┤
    ├──→ Milestone 4: Brain (LLM, planner, safety) ─┤  (parallel)
    └──→ Milestone 5: Chat UI (web interface)      ──┤
                                                     │
                                                     ▼
                              Milestone 6: Orchestrator (integration)
                                                     │
                                                     ▼
                              Milestone 7: Entry point & E2E tests
```

Milestones 2-5 are **independent** and can be built in parallel after Milestone 1.

---

## Verification Plan

1. **After Milestone 1:** Run `pytest tests/test_foundation.py` — state machine transitions, config loading, model validation
2. **After Milestone 2:** Manual test — run a script that opens Finder, moves mouse to center, types text into TextEdit
3. **After Milestone 3:** Manual test — capture screen, run OCR, print detected text, enumerate windows
4. **After Milestone 4:** Unit test with mocked LLM — verify intent classification, safety guard rejects bad coordinates, action planner parses known JSON
5. **After Milestone 5:** Open browser to `localhost:8420`, send a message via WebSocket, verify echo
6. **After Milestone 6:** Full integration — type "open Safari" in chat, verify Safari opens and chat shows completion
7. **After Milestone 7:** Run all acceptance criteria (AC-01 through AC-08)

---

## Total: 47 files across 7 milestones
