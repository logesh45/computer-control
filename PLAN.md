# Phase 4 Implementation Plan: Telegram Command & Control

## Context

Phases 0–3 delivered a fully working local agent:
- **Phase 0** — local macOS agent (LLM reasoning, CGEvent actuation, chat UI)
- **Phase 1** — Pico 2W BLE HID relay firmware (mouse + keyboard over BLE)
- **Phase 2** — local vision pipeline (HDMI capture, change detection, AX tree, OCR)
- **Phase 3** — physical hardware layer (HDMI splitter, capture card, Pico 2W pairing)

Phase 4 adds **remote command and control via Telegram**:
- Agent proactively alerts the operator when it detects something on screen
  (e.g. a Slack notification badge, an email, a meeting reminder)
- Operator replies via Telegram to instruct the agent
- `/stop` Telegram command acts as a remote kill switch

**Key decisions:**
- Bot framework: `python-telegram-bot` v20+ (async, native asyncio)
- Bot token: stored in macOS Keychain under key `telegram-bot-token`
  (same pattern as other API keys — never in config files or env vars)
- Operator chat ID: stored in `configs/default.yaml` (not secret, just an ID)
- Alert trigger: LLM-driven — orchestrator can call `send_alert()` when the
  action plan includes a `NOTIFY_OPERATOR` action type
- Command handling: polling (not webhook) — simpler, no public endpoint needed
- `/stop` maps to the existing kill switch (`force_idle()` on the state machine)

---

## Serial Protocol Extension — No Change

Telegram runs entirely on the Mac side. No Pico firmware changes needed.

---

## Milestone 1: Bot Setup & Keychain Integration

### Manual steps (once per machine)

```bash
# 1. Create bot via @BotFather on Telegram, copy the token
# 2. Store in Keychain
security add-generic-password \
  -s computer-control-agent -a telegram-bot-token -w 'YOUR_TOKEN'

# 3. Get your Telegram user/chat ID — send /start to your bot, then:
curl "https://api.telegram.org/bot<TOKEN>/getUpdates"
# Note the "chat.id" value from the response
```

### `agent/config.py` — `TelegramConfig`

```python
class TelegramConfig(BaseModel):
    enabled: bool = False
    operator_chat_id: int = 0          # set in default.yaml
    poll_interval_s: float = 1.0
    alert_cooldown_s: float = 30.0     # min gap between proactive alerts
```

### `configs/default.yaml` — telegram section

```yaml
telegram:
  enabled: false           # flip to true to activate
  operator_chat_id: 0      # paste your Telegram chat ID
  poll_interval_s: 1.0
  alert_cooldown_s: 30.0
```

### Keychain read in `agent/config.py`

```python
def _load_telegram_token() -> str:
    return _keychain_get("telegram-bot-token")  # reuse existing helper
```

---

## Milestone 2: `agent/comms/telegram_client.py`

New module. Wraps `python-telegram-bot` Application in an asyncio-compatible
interface that integrates with the existing agent event loop.

### Class: `TelegramClient`

```python
class TelegramClient:
    def __init__(self, token: str, config: TelegramConfig):
        ...

    async def start(self) -> None:
        # Registers command handlers, starts polling in background task

    async def stop(self) -> None:

    async def send_alert(self, text: str, screenshot_b64: str | None = None) -> None:
        # Sends text message to operator_chat_id
        # If screenshot provided, sends as photo with caption

    # Internal handlers:
    async def _handle_stop(self, update, context) -> None:
        # /stop → calls state_machine.force_idle(), clears action queue

    async def _handle_message(self, update, context) -> None:
        # Free-text reply from operator → enqueues as a new user instruction
        # (same path as WebSocket chat input)
```

### Dependency

Add `python-telegram-bot>=20.0` to `pyproject.toml`.

---

## Milestone 3: `NOTIFY_OPERATOR` Action Type

### `agent/models.py`

Add to `ActionType` enum:

```python
class ActionType(str, Enum):
    ...
    NOTIFY_OPERATOR = "notify_operator"   # triggers Telegram alert
```

### Parameters

```json
{
  "type": "notify_operator",
  "params": {
    "message": "Slack notification from Sarah: 'Is the API down?'",
    "include_screenshot": true
  }
}
```

### `agent/hands/executor.py` — `_handle_notify_operator`

```python
async def _handle_notify_operator(self, params: dict) -> None:
    msg = params["message"]
    screenshot = params.get("include_screenshot", False)
    img = self._last_screenshot_b64 if screenshot else None
    await self._telegram.send_alert(msg, img)
```

`ActionExecutor` receives `telegram_client` in `__init__` (optional, same
pattern as `pico_relay`).

---

## Milestone 4: Proactive Alert Workflow

### LLM prompt addition (`agent/brain/prompts.py`)

Add to the action list and instructions:

```
- notify_operator: Send a Telegram message to the human operator.
  Use when you detect something that requires human awareness or decision:
  * Unread Slack/Teams message or badge
  * Email marked urgent or from a known VIP
  * Error dialog or system alert on screen
  * Meeting reminder popup
  Include "include_screenshot": true to attach the current screen.
```

### Flow

```
1. Orchestrator captures frame at 1 FPS
2. change_detector sees new notification badge
3. LLM receives ScreenContext, generates ActionPlan:
   {
     "reasoning": "Slack badge detected, notifying operator",
     "actions": [
       {"type": "click_element", "params": {"element_label": "Slack"}},
       {"type": "wait", "params": {"ms": 1500}},
       {"type": "notify_operator", "params": {
         "message": "Slack message from Sarah: 'Is the API down?'",
         "include_screenshot": true
       }}
     ]
   }
4. Executor runs: clicks Slack, waits, sends Telegram alert with screenshot
5. Operator replies on Telegram: "Tell her I'm looking into it"
6. TelegramClient.handle_message enqueues operator reply as new instruction
7. Orchestrator picks it up, LLM generates keystrokes to type the reply
```

---

## Milestone 5: `/stop` Remote Kill Switch

`/stop` from operator Telegram:
1. `TelegramClient._handle_stop` is invoked
2. Calls `state_machine.transition(State.IDLE)` (same as local kill switch)
3. Clears pending action queue in executor
4. Replies "Agent stopped." to operator

This is a *soft* stop — BLE/serial connection stays live, Pico stays paired.
A hard `/disconnect` command (future) would close the serial port.

---

## Milestone 6: `agent/main.py` wiring

```python
telegram_client = None
if config.telegram.enabled:
    from agent.comms.telegram_client import TelegramClient
    token = _load_telegram_token()
    telegram_client = TelegramClient(token, config.telegram)
    await telegram_client.start()

executor = ActionExecutor(
    ...,
    pico_relay=pico_relay,
    telegram_client=telegram_client,
)

# In finally block:
if telegram_client:
    await telegram_client.stop()
```

---

## Milestone 7: Tests

### `tests/test_telegram_client.py`

Mock `python-telegram-bot` Application. Assert:

| Test | What it checks |
|------|---------------|
| `send_alert(text)` | Bot sends text message to correct chat_id |
| `send_alert(text, screenshot)` | Bot sends photo with caption |
| `/stop` command | state_machine transitions to IDLE |
| Free-text message | Enqueued as new instruction in orchestrator queue |
| `alert_cooldown_s` | Second alert within cooldown window is suppressed |
| Telegram disabled | `TelegramClient` not instantiated; no import |

---

## Files to Create / Modify

| File | Action |
|------|--------|
| `agent/comms/__init__.py` | **Create** — new `comms` package |
| `agent/comms/telegram_client.py` | **Create** — TelegramClient class |
| `agent/models.py` | **Modify** — add `NOTIFY_OPERATOR` to ActionType |
| `agent/brain/prompts.py` | **Modify** — add notify_operator to action descriptions |
| `agent/hands/executor.py` | **Modify** — `_handle_notify_operator`, accept `telegram_client` |
| `agent/config.py` | **Modify** — add `TelegramConfig`, `_load_telegram_token()` |
| `configs/default.yaml` | **Modify** — add `telegram:` section |
| `pyproject.toml` | **Modify** — add `python-telegram-bot>=20.0` |
| `agent/main.py` | **Modify** — instantiate TelegramClient, wire to executor |
| `tests/test_telegram_client.py` | **Create** — mock-based unit tests |

---

## Dependency Graph

```
Milestone 1: Config + Keychain
    │
    ├── Milestone 2: TelegramClient
    │       │
    │       ├── Milestone 3: NOTIFY_OPERATOR action type
    │       │       │
    │       │       └── Milestone 4: Proactive alert workflow (prompts)
    │       │
    │       └── Milestone 5: /stop kill switch
    │
    └── Milestone 6: main.py wiring  ← depends on M1 + M2
    │
    └── Milestone 7: Tests  ← depends on M2 + M3
```

M2, M3, M5 can proceed in parallel once M1 config is settled.

---

## Activation

```bash
# 1. Add bot token to Keychain (one-time)
security add-generic-password \
  -s computer-control-agent -a telegram-bot-token -w 'YOUR_TOKEN'

# 2. Set your chat ID in config
# Edit configs/default.yaml:
#   telegram:
#     enabled: true
#     operator_chat_id: 123456789   ← your Telegram user ID

# 3. Run
source venv/bin/activate && agent-ctl
# Agent now sends alerts and accepts commands via Telegram
```
