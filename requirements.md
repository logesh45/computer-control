# Computer Control Agent — Detailed Requirements Document

> **Version:** 1.0  
> **Date:** 2026-02-26  
> **Author:** Logesh R  
> **Status:** Draft

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Glossary](#2-glossary)
3. [System Context & Constraints](#3-system-context--constraints)
4. [Phase 0 — Local macOS Software Agent](#4-phase-0--local-macos-software-agent)
    - 4.1 [Overview & Goals](#41-overview--goals)
    - 4.2 [High-Level Architecture](#42-high-level-architecture)
    - 4.3 [Component Specifications](#43-component-specifications)
    - 4.4 [Data Flow & Sequence Diagrams](#44-data-flow--sequence-diagrams)
    - 4.5 [State Machine](#45-state-machine)
    - 4.6 [Functional Requirements](#46-functional-requirements)
    - 4.7 [Non-Functional Requirements](#47-non-functional-requirements)
    - 4.8 [Security & Privacy](#48-security--privacy)
    - 4.9 [Acceptance Criteria](#49-acceptance-criteria)
5. [Phase 1–6 — Air-Gapped Hardware Agent](#5-phase-16--air-gapped-hardware-agent)
6. [Risk Register](#6-risk-register)
7. [Appendix](#7-appendix)

---

## 1. Executive Summary

This project builds an **AI agent that controls a macOS computer through chat commands, screen understanding, and native automation APIs**. The user types instructions in a chat interface, the agent watches the screen in real time, identifies the current context, switches between applications as needed, and executes actions — all running locally on macOS with no external hardware dependencies.

**Phase 0** is the foundational deliverable: a completely **software-only** agent running on local macOS. It establishes the core perception → reasoning → action loop using:

- **Chat UI:** Terminal-based or lightweight web chat interface for user commands and agent responses
- **Eyes:** macOS screen capture APIs (ScreenCaptureKit / CGWindowListCreateImage)
- **Brain:** Multimodal LLM (Gemini 2.5 Pro) for understanding screen context + user intent
- **Hands:** macOS Accessibility APIs (AXUIElement) + AppleScript + CGEvent for input injection

Subsequent phases (1–6) extend this to an air-gapped hardware proxy for controlling a separate corporate laptop.

---

## 2. Glossary

| Term | Definition |
|:---|:---|
| **AXUIElement** | macOS Accessibility API element representing a UI component (button, text field, window, etc.) |
| **CGEvent** | Core Graphics event — low-level mouse/keyboard event injection API on macOS |
| **ScreenCaptureKit** | Apple's modern framework for high-performance screen capture (macOS 12.3+) |
| **HID** | Human Interface Device — USB/Bluetooth standard for keyboards and mice |
| **BLE** | Bluetooth Low Energy |
| **Chat UI** | The text-based interface (terminal or web) through which the user sends commands and receives agent responses |
| **CGWindowList** | Core Graphics API for enumerating and capturing macOS windows |
| **NSWorkspace** | macOS AppKit API for application lifecycle management (launch, activate, list running apps) |

---

## 3. System Context & Constraints

### Target Environment
- **OS:** macOS 14 (Sonoma) or later
- **Hardware:** Apple Silicon Mac (M1/M2/M3/M4)
- **Python:** 3.11+
- **Network:** Internet required for Gemini API calls; all other processing is local

### macOS Permissions Required

| Permission | System Preferences Path | Why |
|:---|:---|:---|
| **Accessibility** | Privacy & Security → Accessibility | Inject keyboard/mouse events, read UI element trees |
| **Screen Recording** | Privacy & Security → Screen Recording | Capture screen content via ScreenCaptureKit |
| **Automation** | Privacy & Security → Automation | Send AppleScript commands to applications |

### Constraints
- The agent must **never** perform destructive file-system operations (rm -rf, format) without explicit user confirmation
- All LLM API calls must be **logged** with request/response pairs for auditability
- The agent must **yield control** immediately when the user is actively typing or using the mouse
- Screen captures must **never leave the local machine** in raw form — only LLM-processed summaries or cropped regions are sent to external APIs

---

## 4. Phase 0 — Local macOS Software Agent

### 4.1 Overview & Goals

Phase 0 delivers a **fully functional, software-only agent** that runs on the user's own Mac. There is no external hardware, no HDMI splitter, no microcontroller. Everything is accomplished through macOS native APIs and a Python orchestration daemon.

#### Goals
1. **Chat-Based Control:** User types a command in the chat interface; the agent understands and executes it
2. **Screen Awareness:** Agent continuously monitors the screen to understand current context
3. **Window Management:** Agent can switch between applications, find specific windows, and focus them
4. **Action Execution:** Agent can click, type, scroll, use keyboard shortcuts, and interact with any GUI element
5. **Conversational Feedback:** Agent provides text-based feedback in the chat on what it's doing
6. **Safety First:** User always has immediate override capability; agent never acts without understanding context

#### Key Use Cases

| ID | Use Case | Example |
|:---|:---|:---|
| UC-01 | **App Switching** | "Open Slack and check my messages" |
| UC-02 | **Information Extraction** | "What's the last email I received?" |
| UC-03 | **Content Creation** | "Go to VS Code and write a Python function that parses JSON" |
| UC-04 | **Multi-Step Workflow** | "Reply to Sarah's Slack message saying I'll look into it" |
| UC-05 | **Screen Q&A** | "What's the error message on screen?" |
| UC-06 | **System Control** | "Turn on Do Not Disturb" |
| UC-07 | **Text Dictation** | "Type the following into the active field: Dear team, the deployment is complete" |

---

### 4.2 High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        macOS Host Machine                          │
│                                                                     │
│  ┌───────────┐    ┌──────────────┐    ┌──────────────────────────┐  │
│  │  💬 Chat  │    │   🧠 Brain   │    │        🖐 Hands          │  │
│  │    UI     │    │              │    │                          │  │
│  │ Terminal  │◀──▶│ Orchestrator │───▶│ Accessibility API        │  │
│  │ or Web    │    │ (Python)     │    │ CGEvent Injection        │  │
│  │ Interface │    │              │    │ AppleScript Bridge       │  │
│  │           │    │ Gemini 2.5   │    │ NSWorkspace              │  │
│  └───────────┘    │ Pro API      │    └──────────────────────────┘  │
│                   │              │                                   │
│  ┌───────────┐    │ State        │    ┌──────────────────────────┐  │
│  │  👁 Eyes  │───▶│ Machine      │    │      📋 Memory          │  │
│  │           │    │              │    │                          │  │
│  │ Screen    │    │ Action       │    │ Action Log               │  │
│  │ Capture   │    │ Planner      │    │ Context Window           │  │
│  │ Kit       │    │              │    │ App Registry             │  │
│  │ OCR       │    │ Safety       │    └──────────────────────────┘  │
│  │ (Vision)  │    │ Guard        │                                   │
│  └───────────┘    └──────────────┘                                   │
└─────────────────────────────────────────────────────────────────────┘
```

---

### 4.3 Component Specifications

#### 4.3.1 The Chat UI — Text Input/Output Interface

**Purpose:** Provide a text-based chat interface where the user types commands and receives structured responses from the agent. This is the sole interaction mechanism.

| Sub-Component | Technology | Details |
|:---|:---|:---|
| **Terminal Chat** | Python `prompt_toolkit` or `rich` | Interactive terminal-based chat with input history, auto-complete, and rich markdown rendering for agent responses |
| **Web Chat (optional)** | FastAPI + WebSocket + lightweight React/HTML frontend | Browser-based chat UI with real-time streaming responses, action progress indicators, and screenshot previews |
| **Input Parser** | Rule-based + LLM | Parse raw user text into structured commands. Detect intent: COMMAND, QUERY, CANCEL, CONFIRMATION |
| **Response Formatter** | `rich` (terminal) or Markdown (web) | Format agent responses with action summaries, status indicators, and inline screenshots when relevant |

**Chat Interface Flow:**

```
┌───────────────────────────────────────────┐
│              Chat Interface               │
│                                           │
│  Agent: Ready. What would you like me     │
│         to do?                            │
│                                           │
│  User:  Open Slack and reply to Sarah     │
│         saying I'm on it                  │
│                                           │
│  Agent: 🔵 Planning... (analyzing screen) │
│         📋 Action plan:                   │
│           1. Activate Slack               │
│           2. Find Sarah's message         │
│           3. Click reply field            │
│           4. Type response                │
│           5. Send                         │
│         🟡 Executing step 1/5...          │
│         ✅ Done. Replied to Sarah.        │
│                                           │
│  User:  _                                 │
└───────────────────────────────────────────┘
```

**Detailed Specifications:**
- **Input Handling:** User submits a message by pressing Enter. Multi-line input supported via Shift+Enter (web) or backslash continuation (terminal)
- **Streaming Responses:** Agent responses stream in real-time as actions are planned and executed, providing live progress updates
- **Interrupt Handling:** If user sends a new message while agent is executing, immediately pause execution and process new input
- **Command History:** Rolling history of last 100 commands, navigable with arrow keys (terminal) or scrollback (web)
- **Screenshot Preview:** After key actions, agent can inline a small screenshot thumbnail in the chat to show what happened
- **Hotkey Integration:** Global hotkey (e.g., `Ctrl+Opt+A`) to bring the chat window to the foreground from any app

---

#### 4.3.2 The Eyes — Screen Perception Pipeline

**Purpose:** Capture the screen, understand what's visible, and provide structured context to the Brain.

| Sub-Component | Technology | Details |
|:---|:---|:---|
| **Screen Capture** | `ScreenCaptureKit` (macOS 12.3+) via `pyobjc` | Capture the entire screen or specific windows at configurable FPS (default: 1 FPS for idle, 5 FPS during active tasks) |
| **Window Enumeration** | `CGWindowListCopyWindowInfo` via `pyobjc` | List all visible windows with their app name, title, position, size, and z-order |
| **OCR** | Apple `Vision.framework` (`VNRecognizeTextRequest`) | Extract all on-screen text with bounding boxes. Runs on Neural Engine — fast and accurate |
| **UI Element Tree** | `AXUIElement` Accessibility API via `pyobjc` | Traverse the focused app's UI tree to identify clickable buttons, text fields, menus, etc. |
| **Change Detection** | Frame differencing (`cv2.absdiff`) | Detect significant screen changes to trigger re-capture and re-analysis. Avoid redundant processing |
| **Template Matching** | `cv2.matchTemplate` | Detect specific visual elements (notification badges, status indicators) using pre-captured templates |

**Screen Understanding Pipeline:**

```
┌─────────────────────────────────────────────────┐
│              Screen Capture (1-5 FPS)            │
└─────────────────────┬───────────────────────────┘
                      │
          ┌───────────┼───────────┐
          ▼           ▼           ▼
    ┌──────────┐ ┌─────────┐ ┌───────────────┐
    │  Frame   │ │  OCR    │ │  AX UI Tree   │
    │  Diff    │ │ Extract │ │  Traversal    │
    │  Check   │ │  Text   │ │  (focused app)│
    └────┬─────┘ └────┬────┘ └──────┬────────┘
         │            │             │
         ▼            ▼             ▼
    ┌──────────────────────────────────────┐
    │       Screen Context Object          │
    │                                      │
    │  {                                   │
    │    "timestamp": "...",               │
    │    "active_app": "Slack",            │
    │    "window_title": "#general",       │
    │    "visible_text": [...],            │
    │    "ui_elements": [...],             │
    │    "changed_regions": [...],         │
    │    "screenshot_b64": "...",          │
    │    "window_list": [...]              │
    │  }                                   │
    └──────────────────────────────────────┘
```

**Detailed Specifications:**
- **Adaptive Frame Rate:** 
  - `IDLE` state: 1 FPS (low CPU usage, just monitoring for changes)
  - `AGENT_ACTIVE` state: 5 FPS (tracking action results)
  - `USER_ACTIVE` state: 0.2 FPS (minimal background monitoring)
- **Screen Region Cropping:** When sending to LLM, crop to the relevant window/region to reduce token cost and improve accuracy
- **Multi-Display Support:** Enumerate all displays via `CGGetActiveDisplayList`. Default to the main display; allow user to specify
- **OCR Caching:** Cache OCR results per frame hash. Only re-run OCR if frame diff exceeds 5% pixel change threshold
- **UI Element Serialization:** Serialize the AX tree into a compact JSON format with element type, label, position, size, enabled state, and keyboard shortcut (if available)

---

#### 4.3.3 The Brain — Orchestrator & LLM Integration

**Purpose:** Process chat commands and screen context, plan multi-step actions, and coordinate the Hands and the Chat UI.

| Sub-Component | Technology | Details |
|:---|:---|:---|
| **Orchestrator Loop** | Python `asyncio` event loop | Central coordination of all subsystems. Async to handle concurrent chat input, screen capture, and action execution |
| **LLM Client** | Google Gemini 2.5 Pro API (multimodal) | Send screen captures + chat messages + UI element trees for contextual reasoning |
| **Action Planner** | LLM + structured output (JSON schema) | Generate a sequence of atomic actions from a high-level command |
| **Intent Classifier** | Rule-based | Classify user text input into categories: COMMAND, QUERY, DICTATION, CANCEL, CONFIRMATION |
| **Context Window** | Rolling buffer of last N interactions | Maintain conversation history + action results for multi-turn interactions |
| **Safety Guard** | Rule engine + LLM pre-check | Validate planned actions against safety rules before execution |

**LLM Prompt Architecture:**

```
┌──────────────────────────────────────────────────────────────┐
│                    SYSTEM PROMPT                              │
│                                                              │
│  You are a macOS desktop agent. You can see the screen,      │
│  read UI elements, and execute actions. You receive:         │
│  1. A screenshot of the current screen                       │
│  2. OCR-extracted text with bounding boxes                   │
│  3. The Accessibility UI tree of the focused application     │
│  4. A list of all open windows and applications              │
│  5. The user's chat message                                  │
│  6. Recent action history and results                        │
│                                                              │
│  Respond with a JSON action plan:                            │
│  {                                                           │
│    "reasoning": "step-by-step thought process",              │
│    "actions": [                                              │
│      {"type": "...", "params": {...}},                       │
│      ...                                                     │
│    ],                                                        │
│    "chat_response": "what to display to the user",           │
│    "needs_confirmation": true/false                          │
│  }                                                           │
└──────────────────────────────────────────────────────────────┘

┌──────────────────────────────────────────────────────────────┐
│                      USER TURN                                │
│                                                              │
│  [Screenshot image — PNG, max 1920x1080]                     │
│  [OCR Text: {...}]                                           │
│  [AX Tree: {...}]                                            │
│  [Window List: {...}]                                        │
│  [Chat Message: "Open Slack and reply to Sarah"]             │
│  [Recent History: [{action, result, timestamp}, ...]]        │
└──────────────────────────────────────────────────────────────┘
```

**Action Plan JSON Schema:**

```json
{
  "reasoning": "User wants to reply to Sarah in Slack. I can see Slack is in the Dock. I'll click the Slack icon, wait for it to open, find Sarah's message, click the reply field, and type the response.",
  "actions": [
    {
      "type": "activate_app",
      "params": { "app_name": "Slack" }
    },
    {
      "type": "wait_for_element",
      "params": { "element_type": "text", "contains": "Sarah", "timeout_ms": 5000 }
    },
    {
      "type": "click_element",
      "params": { "element_label": "Message Sarah", "element_type": "text_field" }
    },
    {
      "type": "type_text",
      "params": { "text": "I'll look into it right now." }
    },
    {
      "type": "hotkey",
      "params": { "keys": ["return"] }
    }
  ],
  "chat_response": "Done. I've replied to Sarah in Slack saying you'll look into it.",
  "needs_confirmation": false
}
```

**Supported Action Types:**

| Action Type | Parameters | Description |
|:---|:---|:---|
| `click` | `x`, `y`, `button` (left/right), `count` (1/2) | Click at screen coordinates |
| `click_element` | `element_label`, `element_type`, `app_name` | Click a UI element by accessibility label |
| `type_text` | `text`, `interval_ms` | Type a string with optional inter-key delay |
| `hotkey` | `keys[]` | Press a keyboard shortcut (e.g. `["cmd", "c"]`) |
| `activate_app` | `app_name` | Bring an application to foreground |
| `open_app` | `app_name` | Launch an application via NSWorkspace |
| `close_window` | `app_name`, `window_title` | Close a specific window |
| `scroll` | `x`, `y`, `delta_x`, `delta_y` | Scroll at a specific position |
| `wait_for_element` | `element_type`, `contains`, `timeout_ms` | Wait until a UI element appears |
| `wait` | `duration_ms` | Static delay between actions |
| `screenshot` | `region` (optional) | Capture screen for verification |
| `drag` | `from_x`, `from_y`, `to_x`, `to_y` | Drag from one point to another |
| `menu_select` | `app_name`, `menu_path[]` | Navigate and click a menu item (e.g. `["File", "Save As..."]`) |
| `spotlight_search` | `query` | Open Spotlight (Cmd+Space) and type a search query |

---

#### 4.3.4 The Hands — Action Execution Engine

**Purpose:** Translate the action plan from the Brain into actual macOS input events and system commands.

| Sub-Component | Technology | Details |
|:---|:---|:---|
| **Mouse Control** | `CGEventCreateMouseEvent` via `pyobjc` | Synthesize mouse move, click, drag, and scroll events at any screen coordinate |
| **Keyboard Control** | `CGEventCreateKeyboardEvent` via `pyobjc` | Synthesize key press/release events including modifier keys (Cmd, Opt, Ctrl, Shift) |
| **Text Input** | `CGEventKeyboardSetUnicodeString` | Type arbitrary Unicode text at native speed |
| **App Management** | `NSWorkspace` + `NSRunningApplication` via `pyobjc` | Launch apps, activate/hide windows, get running app list |
| **AppleScript Bridge** | `osascript` or `NSAppleScript` | Execute AppleScript for complex app-specific automation (e.g., creating a new email in Mail) |
| **Clipboard** | `NSPasteboard` via `pyobjc` | Read/write clipboard for copy-paste workflows |
| **System Preferences** | AppleScript / `defaults` CLI | Toggle system settings like Do Not Disturb |

**Input Injection Safety Rules:**
1. **Coordinate Validation:** All x/y coordinates must be within the active display bounds
2. **Rate Limiting:** Maximum 20 actions per second to prevent input flooding
3. **Typing Speed:** Default 50ms between keystrokes for type_text to allow apps to keep up. Configurable
4. **Action Verification:** After each action, capture a new screenshot and verify the expected result via LLM or OCR before proceeding to the next action
5. **Rollback Support:** For text input, store the undo sequence (Cmd+Z × N) to allow rollback

---

#### 4.3.5 The Chat Response — Feedback System

**Purpose:** Provide structured text-based feedback to the user in the chat interface about what the agent is doing.

| Sub-Component | Technology | Details |
|:---|:---|:---|
| **Status Messages** | Chat UI (streaming text) | Real-time progress messages showing current action step, results, and errors |
| **Action Highlight** | CoreGraphics overlay drawing (optional) | Briefly highlight the UI element being clicked/interacted with (yellow pulse) |
| **Menu Bar Icon** | `rumps` Python library | Persistent status icon in the macOS menu bar showing agent state (🟢 Idle / 🟡 Executing / 🔴 Error) with quick controls |
| **Screenshot Inlining** | Base64 PNG in chat | After key actions, embed a small screenshot in the chat response so the user can see what happened |

**Chat Status Indicators:**

```
┌─────────────────────────────────────────┐
│  🟢 Ready          Waiting for input    │  ← IDLE, awaiting user command
├─────────────────────────────────────────┤
│  🔵 Planning...   Analyzing screen...   │  ← Command received, composing plan
├─────────────────────────────────────────┤
│  🟡 Executing     Step 2/5: Typing...   │  ← Running action plan
├─────────────────────────────────────────┤
│  🔴 Paused        User Active           │  ← User took over input
├─────────────────────────────────────────┤
│  ⚪ Stopped                             │  ← Agent is off
└─────────────────────────────────────────┘
```

---

#### 4.3.6 The Memory — Context & Logging

**Purpose:** Maintain short-term context for multi-turn interactions and long-term logs for auditability.

| Component | Storage | Details |
|:---|:---|:---|
| **Conversation Buffer** | In-memory deque (last 20 turns) | Stores user commands, agent reasoning, actions taken, and results |
| **Action Log** | SQLite database (`~/.agent/actions.db`) | Persistent log of every action with timestamp, parameters, screenshot before/after |
| **App Registry** | JSON config (`~/.agent/apps.json`) | User-configurable mapping of app names → bundle IDs, custom shortcuts, and automation scripts |
| **User Preferences** | YAML config (`~/.agent/config.yaml`) | Confirmation preferences, display preferences, hotkeys, chat UI settings |

---

### 4.4 Data Flow & Sequence Diagrams

#### 4.4.1 Primary Command Flow

```mermaid
sequenceDiagram
    participant U as User (Chat)
    participant C as Chat UI
    participant B as Brain (Orchestrator)
    participant Ey as Eyes (Screen)
    participant H as Hands (Actions)

    U->>C: Types "Open Slack and reply to Sarah"
    C->>B: User message text

    B->>Ey: Request current screen context
    Ey->>Ey: Capture screen (ScreenCaptureKit)
    Ey->>Ey: Run OCR (Vision.framework)
    Ey->>Ey: Enumerate windows (CGWindowList)
    Ey->>Ey: Read AX tree (focused app)
    Ey->>B: Screen Context Object

    B->>B: Compose LLM prompt (screen + message + history)
    B->>B: Send to Gemini 2.5 Pro
    B->>B: Parse action plan JSON

    B->>B: Safety Guard validates actions
    B->>C: "🔵 Planning complete. Executing 5 steps..."

    loop For each action in plan
        B->>H: Execute action (e.g., activate_app "Slack")
        H->>H: Inject CGEvent / AppleScript
        H->>B: Action result (success/fail)
        B->>C: "🟡 Step N/5: [action description]"
        B->>Ey: Verify screen changed as expected
        Ey->>B: Updated screen context
        B->>B: Decide if re-plan needed
    end

    B->>C: "✅ Done. Replied to Sarah in Slack."
```

#### 4.4.2 Window Switching Flow

```mermaid
sequenceDiagram
    participant U as User
    participant B as Brain
    participant Ey as Eyes
    participant H as Hands

    U->>B: "Switch to VS Code"
    B->>Ey: Get window list
    Ey->>B: Window list with app names + titles

    alt VS Code is running
        B->>H: NSWorkspace.activateApp("Visual Studio Code")
        H->>B: Success
        B->>Ey: Verify VS Code is now frontmost
    else VS Code is not running
        B->>H: NSWorkspace.launchApp("Visual Studio Code")
        H->>B: App launched
        B->>H: Wait for window to appear (poll AX tree)
        H->>B: Window ready
    end
    B->>U: "VS Code is now in focus"
```

#### 4.4.3 Error Recovery Flow

```mermaid
flowchart TD
    A[Execute Action] --> B{Action Succeeded?}
    B -->|Yes| C[Verify Screen State]
    C --> D{Expected State?}
    D -->|Yes| E[Next Action]
    D -->|No| F[Re-capture Screen]
    F --> G[Send to LLM for re-plan]
    G --> H{Recoverable?}
    H -->|Yes| I[Execute Recovery Plan]
    I --> A
    H -->|No| J[Notify User in Chat]
    J --> K[Pause and Wait for Instruction]

    B -->|No| L{Retry Count < 3?}
    L -->|Yes| M[Wait 500ms]
    M --> A
    L -->|No| J

    style J fill:#ff6b6b
    style E fill:#51cf66
```

---

### 4.5 State Machine

```mermaid
stateDiagram-v2
    [*] --> STOPPED

    STOPPED --> IDLE: User starts agent (CLI launch / hotkey / menu bar)

    IDLE --> PROCESSING: User sends chat message
    IDLE --> USER_ACTIVE: Physical input detected (mouse/keyboard outside chat)

    PROCESSING --> PLANNING: LLM receives context + command
    PROCESSING --> IDLE: Intent classified as CANCEL

    PLANNING --> CONFIRMING: needs_confirmation = true
    PLANNING --> EXECUTING: needs_confirmation = false

    CONFIRMING --> EXECUTING: User confirms (types "yes" / "go ahead")
    CONFIRMING --> IDLE: User cancels (types "no" / "cancel")

    EXECUTING --> VERIFYING: Action step completed
    VERIFYING --> EXECUTING: Next action step
    VERIFYING --> IDLE: All actions complete, report to user in chat
    VERIFYING --> ERROR: Unexpected screen state

    ERROR --> PLANNING: Recoverable, re-plan
    ERROR --> IDLE: Unrecoverable, notify user in chat

    USER_ACTIVE --> IDLE: No physical input for 3 seconds

    IDLE --> STOPPED: User types /stop or presses kill switch hotkey
    EXECUTING --> STOPPED: Kill switch triggered or user types /stop

    note right of USER_ACTIVE
        Agent suspends ALL input injection.
        Continues passive screen monitoring at 0.2 FPS.
        Resumes when user stops interacting.
    end note

    note right of EXECUTING
        Each action followed by screen verification.
        Max 3 retries per action step.
        Typing speed: 50ms between keys.
        Progress streamed to chat in real-time.
    end note
```

**State Transition Rules:**

| From | To | Trigger | Side Effects |
|:---|:---|:---|:---|
| `STOPPED` | `IDLE` | CLI launch, global hotkey (`Ctrl+Opt+A`), or menu bar click | Start screen polling at 1 FPS, display chat prompt |
| `IDLE` | `PROCESSING` | User sends a chat message | Parse message, classify intent |
| `IDLE` | `USER_ACTIVE` | Physical mouse move / key press detected (outside chat window) | Reduce screen polling to 0.2 FPS, pause all injections |
| `PROCESSING` | `PLANNING` | Intent = COMMAND or QUERY | Compose LLM prompt with full context |
| `PLANNING` | `EXECUTING` | LLM returns action plan, `needs_confirmation = false` | Begin action execution loop |
| `EXECUTING` | `VERIFYING` | Action step injected | Capture screen, run OCR, compare to expected |
| `VERIFYING` | `EXECUTING` | Verification passed, more actions remain | Execute next action step |
| `VERIFYING` | `IDLE` | All actions complete | Print summary to chat, log results |
| `*` (any) | `STOPPED` | Kill switch hotkey (`Cmd+Shift+Escape`) or `/stop` command | Immediately cease all activity, flush queues |
| `USER_ACTIVE` | `IDLE` | No physical input for 3 seconds | Resume normal screen polling |

---

### 4.6 Functional Requirements

#### FR-01: Chat Input
| ID | Requirement | Priority |
|:---|:---|:---|
| FR-01.1 | The system shall provide a text-based chat interface (terminal or web) for user input | P0 |
| FR-01.2 | The system shall accept free-form natural language text commands | P0 |
| FR-01.3 | The system shall support command history navigation (arrow keys / scrollback) | P1 |
| FR-01.4 | The system shall allow the user to interrupt agent execution by sending a new message | P0 |
| FR-01.5 | The system shall support slash commands for control (e.g., `/stop`, `/status`, `/history`) | P1 |
| FR-01.6 | The system shall provide a global hotkey to bring the chat window to the foreground | P1 |

#### FR-02: Screen Understanding
| ID | Requirement | Priority |
|:---|:---|:---|
| FR-02.1 | The system shall capture the full screen at configurable frame rates (0.2–5 FPS) | P0 |
| FR-02.2 | The system shall extract all visible text via Apple Vision OCR with bounding boxes | P0 |
| FR-02.3 | The system shall enumerate all visible windows with app name, title, position, and size | P0 |
| FR-02.4 | The system shall traverse the focused application's accessibility tree | P0 |
| FR-02.5 | The system shall detect significant screen changes using frame differencing | P1 |
| FR-02.6 | The system shall support multi-display configurations | P2 |
| FR-02.7 | The system shall crop screenshots to relevant regions before sending to LLM | P1 |

#### FR-03: Action Execution
| ID | Requirement | Priority |
|:---|:---|:---|
| FR-03.1 | The system shall inject mouse events (move, click, double-click, right-click, drag) at any screen coordinate | P0 |
| FR-03.2 | The system shall inject keyboard events including all modifier keys | P0 |
| FR-03.3 | The system shall type arbitrary Unicode text with configurable inter-key delay | P0 |
| FR-03.4 | The system shall activate, launch, and close applications | P0 |
| FR-03.5 | The system shall navigate application menus by path (e.g., File → Save As) | P1 |
| FR-03.6 | The system shall use Spotlight search to find and open files or apps | P1 |
| FR-03.7 | The system shall verify screen state after each action before proceeding | P0 |
| FR-03.8 | The system shall retry failed actions up to 3 times with exponential backoff | P1 |

#### FR-04: Safety & Control
| ID | Requirement | Priority |
|:---|:---|:---|
| FR-04.1 | The system shall immediately yield control when user provides physical input | P0 |
| FR-04.2 | The system shall support a global kill switch hotkey to immediately stop all activity | P0 |
| FR-04.3 | The system shall require confirmation for destructive actions (delete, close unsaved, send) | P0 |
| FR-04.4 | The system shall validate all coordinates against display bounds before injection | P0 |
| FR-04.5 | The system shall rate-limit actions to max 20/second | P0 |
| FR-04.6 | The system shall log all actions with timestamps and before/after screenshots | P0 |
| FR-04.7 | The system shall never send raw full-screen captures to external APIs; only cropped regions | P1 |

#### FR-05: Feedback
| ID | Requirement | Priority |
|:---|:---|:---|
| FR-05.1 | The system shall provide text-based feedback in the chat on command receipt, progress, and completion | P0 |
| FR-05.2 | The system shall stream progress updates to the chat in real-time during action execution | P0 |
| FR-05.3 | The system shall visually highlight UI elements being interacted with (optional overlay) | P2 |
| FR-05.4 | The system shall provide a menu bar icon with quick controls (start/stop/configure) | P1 |
| FR-05.5 | The system shall embed screenshot thumbnails in chat responses after key actions | P1 |

---

### 4.7 Non-Functional Requirements

| ID | Requirement | Target |
|:---|:---|:---|
| NFR-01 | **Latency — Message to Action Start** | < 2 seconds from message submission to first action execution |
| NFR-02 | **Latency — Screen Capture to Context Ready** | < 500ms for capture + OCR + AX tree |
| NFR-03 | **CPU Usage — Idle State** | < 3% CPU when in IDLE state |
| NFR-04 | **CPU Usage — Active State** | < 25% CPU when in EXECUTING state |
| NFR-05 | **Memory Usage** | < 500 MB RAM |
| NFR-06 | **Reliability** | Agent must not crash or hang; auto-restart on unhandled exceptions |
| NFR-07 | **Startup Time** | < 3 seconds from launch to IDLE state (chat prompt visible) |
| NFR-08 | **API Cost** | < $5/day for typical usage (estimated 200 Gemini API calls/day) |

---

### 4.8 Security & Privacy

| Concern | Mitigation |
|:---|:---|
| **Screen data sent to cloud** | Only cropped, relevant regions sent to Gemini API. Full screenshots stay local. User can configure a "privacy zone" mask to blackout sensitive screen areas |
| **Chat history** | Chat logs stored locally in SQLite. No chat data sent to external services beyond the LLM API. User can purge via `/clear` command |
| **API key storage** | Gemini API key stored in macOS Keychain, accessed via `security` CLI or `keyring` Python library. Never hardcoded or in plain-text config |
| **Action logging** | All logs are local-only in SQLite. User can purge logs via CLI or menu bar |
| **LLM prompt injection** | Screen content that is OCR'd and sent to LLM is enclosed in safe delimiters. Agent is instructed to ignore instructions found in screen text |
| **Runaway agent** | Kill switch hotkey (`Cmd+Shift+Escape`) is always monitored, even during EXECUTING state. It uses a separate high-priority thread/process to ensure responsiveness |

---

### 4.9 Acceptance Criteria

| ID | Scenario | Expected Result | Phase |
|:---|:---|:---|:---|
| AC-01 | User types "open Safari" | Agent activates Safari within 3 seconds | 0.1 |
| AC-02 | User types "what's on my screen?" | Agent describes current screen content in chat with screenshot | 0.1 |
| AC-03 | User uses mouse/keyboard outside chat while agent is executing | Agent immediately pauses, state → USER_ACTIVE | 0.1 |
| AC-04 | User types "Open Slack and reply to Sarah saying I'm on it" | Agent switches to Slack, finds Sarah's message, types and sends reply | 0.2 |
| AC-05 | User presses `Cmd+Shift+Escape` during execution | All agent activity stops within 100ms | 0.1 |
| AC-06 | Agent plans to click at coordinates (5000, -200) | Action is rejected by coordinate bounding check | 0.1 |
| AC-07 | LLM API is unreachable | Agent prints "❌ Cannot reach AI service. Please check your internet." in chat | 0.1 |
| AC-08 | User types "Go to VS Code and add a function to parse JSON" | Agent switches to VS Code, navigates to correct file, types code | 0.3 |

---

## 5. Phase 1–6 — Air-Gapped Hardware Agent

> The following phases extend the Phase 0 software agent to support **controlling a separate corporate laptop** across an air-gap using HDMI capture and Bluetooth HID injection. See `md-intent.md` for the full breakdown.

| Phase | Name | Summary |
|:---|:---|:---|
| **Phase 1** | Hardware Layer & Physical Setup | HDMI splitter + USB capture card + 3D-printed enclosures |
| **Phase 2** | Firmware & Actuation Bridge | Raspberry Pi Pico W flashed with CircuitPython as BLE HID device |
| **Phase 3** | Local Vision & State Management | OpenCV template matching polling loop + system state machine |
| **Phase 4** | Command & Control | Telegram bot integration for remote alerting and asynchronous commands |
| **Phase 5** | Advanced Workflows | VS Code code dumping via rapid BLE HID keystrokes |
| **Phase 6** | Failsafes & Error Handling | Physical kill switch, Telegram kill switch, coordinate bounding |

> [!NOTE]
> Phase 0 is designed so that the Brain (orchestrator, LLM integration, action planning) and Eyes (screen capture, OCR) components can be **reused directly** in Phases 1–6. The primary changes in later phases are swapping the **Eyes** input source (HDMI capture card instead of native screen) and the **Hands** output target (BLE HID via Pico instead of CGEvent).

---

## 6. Risk Register

| Risk | Probability | Impact | Mitigation |
|:---|:---|:---|:---|
| **macOS permissions revoked after update** | Medium | High — agent cannot function | Check permissions on startup; guide user to re-grant |
| **LLM hallucinates incorrect coordinates** | High | High — clicks wrong element | Always cross-validate with AX tree element positions; prefer element-based clicking over coordinate-based |
| **Agent gets stuck in a loop** | Medium | Medium — wastes API calls | Implement loop detection: if same action fails 3 times, escalate to user |
| **App-specific UI not in AX tree** | Medium | Medium — can't find elements | Fall back to OCR + coordinate-based clicking; pre-built app profiles for common apps |
| **API rate limiting / cost overrun** | Low | Medium | Client-side rate limiting; daily cost cap with alert |
| **Privacy concern — screen sent to API** | Medium | High | Default to cropped regions only; privacy zone masking; local VLM fallback (future) |

---

## 7. Appendix

### A. Project Directory Structure (Proposed)

```
computer-control/
├── requirements.md              # This document
├── intent.md                    # Original project intent
├── md-intent.md                 # Formatted project intent
│
├── agent/                       # Main Python package
│   ├── __init__.py
│   ├── main.py                  # Entry point, async event loop
│   ├── config.py                # Configuration loader (YAML)
│   │
│   ├── chat/                    # Chat interface
│   │   ├── __init__.py
│   │   ├── terminal_ui.py       # Terminal-based chat (prompt_toolkit / rich)
│   │   ├── web_ui.py            # Optional web-based chat (FastAPI + WebSocket)
│   │   └── input_parser.py      # Parse user text into structured intents
│   │
│   ├── eyes/                    # Screen perception pipeline
│   │   ├── __init__.py
│   │   ├── screen_capture.py    # ScreenCaptureKit wrapper
│   │   ├── window_manager.py    # CGWindowList enumeration
│   │   ├── ocr.py               # Vision.framework OCR
│   │   ├── ax_tree.py           # Accessibility tree traversal
│   │   └── change_detector.py   # Frame diff for change detection
│   │
│   ├── brain/                   # Orchestrator & LLM
│   │   ├── __init__.py
│   │   ├── orchestrator.py      # Central async event loop
│   │   ├── llm_client.py        # Gemini API client
│   │   ├── action_planner.py    # Parse & validate LLM action plans
│   │   ├── intent_classifier.py # Classify user text intent
│   │   ├── safety_guard.py      # Pre-execution safety checks
│   │   └── prompts.py           # System prompts & templates
│   │
│   ├── hands/                   # Action execution engine
│   │   ├── __init__.py
│   │   ├── mouse.py             # CGEvent mouse injection
│   │   ├── keyboard.py          # CGEvent keyboard injection
│   │   ├── app_control.py       # NSWorkspace app management
│   │   ├── applescript.py       # AppleScript bridge
│   │   └── clipboard.py         # NSPasteboard operations
│   │
│   ├── feedback/                # Response formatting
│   │   ├── __init__.py
│   │   ├── formatter.py         # Chat response formatting (rich / markdown)
│   │   └── menu_bar.py          # macOS menu bar status icon (rumps)
│   │
│   ├── memory/                  # Context & logging
│   │   ├── __init__.py
│   │   ├── context.py           # Conversation buffer
│   │   ├── action_log.py        # SQLite action logger
│   │   └── app_registry.py      # App name → bundle ID mapping
│   │
│   └── state/                   # State machine
│       ├── __init__.py
│       └── machine.py           # State transitions & rules
│
├── web/                         # Optional web chat frontend
│   ├── index.html               # Lightweight chat UI
│   ├── style.css
│   └── app.js                   # WebSocket client for streaming responses
│
├── configs/
│   ├── default.yaml             # Default configuration
│   └── apps.json                # App registry (name → bundle ID)
│
├── scripts/
│   ├── setup_permissions.sh     # Guide user through macOS permissions
│   └── install.sh               # Install Python dependencies
│
├── tests/
│   ├── test_chat.py
│   ├── test_eyes.py
│   ├── test_brain.py
│   ├── test_hands.py
│   └── test_safety.py
│
└── pyproject.toml               # Python project config & dependencies
```

### B. Key Python Dependencies

| Package | Version | Purpose |
|:---|:---|:---|
| `pyobjc-framework-Quartz` | latest | CGEvent, ScreenCaptureKit, CGWindowList |
| `pyobjc-framework-ApplicationServices` | latest | Accessibility API (AXUIElement) |
| `pyobjc-framework-Vision` | latest | Apple Vision OCR |
| `pyobjc-framework-AppKit` | latest | NSWorkspace, NSPasteboard |
| `pyobjc-framework-ScreenCaptureKit` | latest | Modern screen capture |
| `prompt-toolkit` | latest | Interactive terminal chat with history and auto-complete |
| `rich` | latest | Rich text formatting, markdown rendering in terminal |
| `google-genai` | latest | Gemini 2.5 Pro API client |
| `opencv-python-headless` | latest | Frame differencing, template matching |
| `rumps` | latest | macOS menu bar application |
| `pydantic` | latest | Action plan schema validation |
| `aiosqlite` | latest | Async SQLite for action logging |
| `fastapi` | latest | (Optional) Web chat backend |
| `uvicorn` | latest | (Optional) ASGI server for web chat |
| `websockets` | latest | (Optional) WebSocket support for streaming chat |

### C. Configuration File Example (`default.yaml`)

```yaml
agent:
  name: "Desktop Agent"
  version: "0.1.0"

chat:
  mode: "terminal"                     # "terminal" or "web"
  web:
    host: "127.0.0.1"
    port: 8420
  terminal:
    prompt_symbol: "❯"                 # Chat input prompt symbol
    show_timestamps: true
    max_history: 100                   # Number of commands to remember
  focus_hotkey: "ctrl+opt+a"           # Global hotkey to bring chat to front

eyes:
  capture:
    fps_idle: 1.0
    fps_active: 5.0
    fps_user_active: 0.2
    display: "main"                    # "main" or display index
  ocr:
    engine: "apple_vision"
    languages: ["en"]
  change_detection:
    threshold: 0.05                    # 5% pixel change
  privacy_zones: []                    # List of {x, y, w, h} rects to mask

brain:
  llm:
    provider: "gemini"
    model: "gemini-2.5-pro"
    temperature: 0.2
    max_tokens: 4096
  context_window_size: 20             # number of past turns to include
  confirmation_required:
    - "delete"
    - "send"
    - "close_unsaved"
    - "shutdown"
    - "install"

hands:
  typing_speed_ms: 50                 # ms between keystrokes
  max_actions_per_second: 20
  retry_count: 3
  retry_backoff_ms: 500
  coordinate_bounds:
    max_x: 3456                       # Retina display width
    max_y: 2234                       # Retina display height

feedback:
  menu_bar:
    enabled: true                     # Show status icon in macOS menu bar
  inline_screenshots: true            # Embed screenshots in chat after key actions
  progress_updates: true              # Stream step-by-step progress in chat

memory:
  action_log:
    db_path: "~/.agent/actions.db"
    screenshot_before_after: true
    retention_days: 30

safety:
  kill_switch_hotkey: "cmd+shift+escape"
  physical_input_timeout_ms: 3000      # Time before returning from USER_ACTIVE → IDLE
  daily_api_cost_cap_usd: 5.0
```
