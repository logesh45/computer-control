# Phase 2 Implementation Plan: Local Vision Pipeline

> **Status: COMPLETE** — delivered as part of Phase 0 (local macOS agent).
> Corresponds to md-intent.md §5 "Phase 3: Local Vision & State Management".

## Context

Phase 1 gave the agent a working BLE actuation bridge (Pico 2W relay).
Phase 2 gives it *eyes*: a local vision pipeline that reads the target
machine's screen without burning API quota on every frame, and a state
machine that prevents the agent from colliding with a human operator.

**Key decisions:**
- No `cv2.matchTemplate` brittle template matching — multimodal LLM reads
  frames directly via the existing `llm_client.py` abstraction
- OpenCV used only for *change detection* (frame diff), not recognition
- Quartz `CGWindowList` for local screen; `cv2.VideoCapture` for HDMI
  capture card — same `ScreenCapture` class, different `method` param
- AX tree + Apple Vision OCR run alongside LLM to give structured element
  references; this lets the planner say `click_element` instead of raw x/y
- State machine is the single source of truth — no direct `force_stop` calls

---

## Milestone 1: Screen Capture

### Files

| File | Action | Purpose |
|------|--------|---------|
| `agent/eyes/screen_capture.py` | **Create** | Unified capture: `method="screen"` (Quartz) or `method="camera"` (OpenCV VideoCapture) |
| `agent/eyes/window_manager.py` | **Create** | Active window bounding box via Quartz (window cropping planned for LLM uploads) |
| `agent/eyes/change_detector.py` | **Create** | Frame-to-frame diff via `cv2.absdiff`; returns changed flag + diff magnitude |

### Frame rates (configurable in `configs/default.yaml`)

| State | Rate |
|-------|------|
| IDLE | 1 FPS |
| EXECUTING | 5 FPS |
| USER_ACTIVE | 0.2 FPS |

### HDMI capture card

`camera_index: 1` reads the USB HDMI capture dongle (macOS enumerates it
as a UVC webcam). `camera_index: 0` is the built-in webcam. The menu bar
"Select Camera" submenu switches at runtime via `command_queue` without
restarting the agent.

---

## Milestone 2: Perception — AX Tree + OCR

### Files

| File | Action | Purpose |
|------|--------|---------|
| `agent/eyes/ax_tree.py` | **Create** | AX accessibility tree walker; returns list of `{label, role, bounds}` dicts |
| `agent/eyes/ocr.py` | **Create** | Apple Vision `VNRecognizeTextRequest` via PyObjC; returns list of text blocks with bounding rects |
| `agent/eyes/perception.py` | **Create** | Aggregates capture + AX + OCR into a single `ScreenContext` passed to the LLM |

### `ScreenContext` (from `agent/models.py`)

```python
class ScreenContext(BaseModel):
    screenshot_b64: str          # base64 PNG (full screen today; window crop planned)
    ax_elements: list[AXElement]
    ocr_blocks: list[OCRBlock]
    active_app: str
    timestamp: float
    changed: bool                # from change_detector — skip LLM if False
```

### Privacy rule

Full-screen capture may be sent to the configured LLM for planning. Use on trusted screens only; active-window cropping and privacy zones are planned.

---

## Milestone 3: State Machine

### File: `agent/state/machine.py`

Thread-safe FSM using a `threading.Lock`. All transitions validated —
invalid transitions raise `InvalidTransitionError`, never silently succeed.

```
IDLE → PROCESSING → PLANNING → CONFIRMING (if safety gate triggered)
                             → EXECUTING → VERIFYING → IDLE
                                                      → ERROR → IDLE
IDLE ← USER_ACTIVE  (physical input detected, 3 s timeout)
ERROR → IDLE        (auto-recovery after logging)
```

**Critical fix made during development:**
`PLANNING → IDLE` was not originally an allowed transition. Any LLM error
during planning crashed the WebSocket. Fixed by explicitly adding `IDLE`
and `ERROR` to PLANNING's allowed target set.

### USER_ACTIVE lock

A `CFEventTap` (CGEvent monitoring) on a dedicated thread detects physical
keyboard/mouse input. When triggered, state transitions to `USER_ACTIVE`
with a 3 s inactivity timeout. The orchestrator polls and skips all
actuation while `USER_ACTIVE` is set — no input collision.

---

## Milestone 4: Kill Switch

### File: `agent/brain/kill_switch.py`

Dedicated `CFRunLoop` thread (not asyncio). Monitors for `Cmd+Shift+Escape`
via `CGEventTap`. Triggers in < 100 ms regardless of orchestrator state.

On activation:
1. Forces state machine to `IDLE`
2. Flushes the action queue
3. Logs the event to SQLite action log

Independent of asyncio so it works even if the event loop is blocked.

---

## Milestone 5: Integration into Orchestrator

`agent/brain/orchestrator.py` drives the perception → reason → act loop:

```python
while True:
    frame = await capture.grab()
    if not change_detector.has_changed(frame):
        continue                        # skip LLM call — nothing moved
    ctx = await perception.build(frame) # AX + OCR + screenshot
    plan = await planner.plan(ctx)      # LLM call
    for action in plan.actions:
        safety_guard.validate(action)   # coordinate bounds + destructive check
        await executor.execute(action)  # CGEvent or PicoRelay
    await verifier.verify(ctx, plan)    # confirm screen changed as expected
```

---

## Files Summary

| File | Status |
|------|--------|
| `agent/eyes/screen_capture.py` | Complete |
| `agent/eyes/window_manager.py` | Complete |
| `agent/eyes/change_detector.py` | Complete |
| `agent/eyes/ax_tree.py` | Complete |
| `agent/eyes/ocr.py` | Complete |
| `agent/eyes/perception.py` | Complete |
| `agent/state/machine.py` | Complete |
| `agent/brain/kill_switch.py` | Complete |
| `agent/brain/orchestrator.py` | Complete (integrates vision) |

---

## Gotchas

- **Gemini thinking models** (2.5-*, 3-*) use thinking tokens that count
  against `max_output_tokens`. `max_tokens=10` returns `None` text. Use
  ≥ 1024; agent defaults to 8192.
- **Gemini 3.x models** are only accessible via `location="global"` on
  Vertex AI. `us-central1` returns 404 for all of them.
- **AX tree requires Accessibility permission** in System Settings. Grant
  to the terminal app that launches `agent-ctl`, not to Claude Code.
- **Screen Recording permission** similarly required for Quartz capture.
- **change_detector rate-limiting** prevents hammering the LLM. At 1 FPS
  IDLE rate and a ~200ms diff threshold, a static screen costs 0 LLM calls.
