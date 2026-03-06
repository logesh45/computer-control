"""Computer Control Agent — entry point."""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys
from pathlib import Path

from agent.config import AgentConfig, load_config


def _check_permissions() -> list[str]:
    """Check macOS permissions and return list of missing ones."""
    missing = []

    # Check Screen Recording
    try:
        from Quartz import (
            CGWindowListCopyWindowInfo,
            kCGNullWindowID,
            kCGWindowListOptionOnScreenOnly,
        )

        windows = CGWindowListCopyWindowInfo(kCGWindowListOptionOnScreenOnly, kCGNullWindowID)
        has_names = any(
            w.get("kCGWindowName", "")
            for w in (windows or [])
            if w.get("kCGWindowOwnerName", "") != ""
        )
        if not has_names:
            missing.append("Screen Recording")
    except Exception:
        missing.append("Screen Recording")

    # Check Accessibility (try to create an event tap)
    try:
        from Quartz import (
            CGEventMaskBit,
            CGEventTapCreate,
            kCGEventKeyDown,
            kCGEventTapOptionListenOnly,
            kCGHIDEventTap,
            kCGHeadInsertEventTap,
        )

        tap = CGEventTapCreate(
            kCGHIDEventTap,
            kCGHeadInsertEventTap,
            kCGEventTapOptionListenOnly,
            CGEventMaskBit(kCGEventKeyDown),
            lambda *args: args[2],
            None,
        )
        if tap is None:
            missing.append("Accessibility")
    except Exception:
        missing.append("Accessibility")

    return missing


async def async_main(config: AgentConfig, debug: bool = False) -> None:
    """Initialize all subsystems and start the orchestrator."""
    # Configure logging
    log_level = logging.DEBUG if debug else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    logger = logging.getLogger("agent")

    # Check permissions
    missing = _check_permissions()
    if missing:
        logger.warning(
            "Missing macOS permissions: %s. "
            "Go to System Settings > Privacy & Security to grant them.",
            ", ".join(missing),
        )

    # --- Initialize subsystems ---

    # Memory
    from agent.memory.app_registry import AppRegistry
    from agent.memory.context import ConversationBuffer
    from agent.memory.action_log import ActionLogger

    app_registry = AppRegistry()
    conversation = ConversationBuffer(max_turns=config.brain.context_window_size)
    action_logger = ActionLogger(db_path=config.memory.action_log.db_path)

    # Hands
    from agent.hands.mouse import MouseController
    from agent.hands.keyboard import KeyboardController
    from agent.hands.app_control import AppController
    from agent.hands.applescript import AppleScriptBridge
    from agent.hands.clipboard import ClipboardManager
    from agent.hands.executor import ActionExecutor

    mouse = MouseController(config.hands)
    keyboard = KeyboardController(config.hands)
    app_control = AppController(app_registry)
    applescript = AppleScriptBridge()
    clipboard = ClipboardManager()
    pico_relay = None
    if config.hands.relay_mode == "pico":
        from agent.hands.pico_relay import PicoRelay
        pico_relay = PicoRelay(
            port=config.hands.pico_port,
            baud=config.hands.pico_baud,
            pointer_scale_x=config.hands.pointer_scale_x,
            pointer_scale_y=config.hands.pointer_scale_y,
        )
        pico_relay.connect()
        logger.info("Pico relay connected in BLE HID mode")

    # Eyes (created before executor so we can read capture resolution for auto-scale)
    from agent.eyes.screen_capture import ScreenCapture
    from agent.eyes.window_manager import WindowManager
    from agent.eyes.ocr import OCREngine
    from agent.eyes.ax_tree import AccessibilityTree
    from agent.eyes.change_detector import ChangeDetector
    from agent.eyes.perception import ScreenPerception

    capture = ScreenCapture(config.eyes.capture)
    cameras = ScreenCapture.list_cameras() if config.eyes.capture.method == "camera" else []
    window_mgr = WindowManager()
    ocr = OCREngine(languages=config.eyes.ocr.languages)
    ax_tree = AccessibilityTree()
    change_detector = ChangeDetector()
    perception = ScreenPerception(capture, window_mgr, ocr, ax_tree, change_detector)

    # Brain (create LLM client before executor so CursorVerifier can use it)
    from agent.brain.llm_client import create_llm_client
    from agent.brain.safety_guard import SafetyGuard
    from agent.brain.action_planner import ActionPlanner
    from agent.brain.intent_classifier import IntentClassifier

    llm_client = create_llm_client(config.brain)

    # Cursor verifier: only in pico relay mode (visual verification before clicks)
    cursor_verifier = None
    if pico_relay:
        from agent.eyes.cursor_verifier import CursorVerifier
        cursor_verifier = CursorVerifier(llm_client, capture)
        logger.info("Cursor verification enabled (Gemini Flash visual check before clicks)")

    # Telegram command & control
    telegram_client = None
    if config.telegram.enabled:
        from agent.comms.telegram_client import TelegramClient
        from agent.config import get_telegram_token

        token = get_telegram_token()
        if token:
            telegram_client = TelegramClient(token=token, config=config.telegram)
            logger.info("Telegram C&C enabled (operator_chat_id=%d)", config.telegram.operator_chat_id)
        else:
            logger.warning(
                "Telegram enabled but no token found in Keychain. "
                "Run: security add-generic-password -s computer-control-agent "
                "-a telegram-bot-token -w 'YOUR_TOKEN'"
            )

    executor = ActionExecutor(
        mouse, keyboard, app_control, applescript, clipboard,
        config.hands, pico_relay=pico_relay, cursor_verifier=cursor_verifier,
        telegram_client=telegram_client,
    )
    safety_guard = SafetyGuard(config.safety, config.brain.confirmation_required)
    planner = ActionPlanner(llm_client, safety_guard)

    # Chat
    from agent.chat.web_ui import WebUI
    from agent.chat.input_parser import InputParser

    web_ui = WebUI(host=config.chat.web.host, port=config.chat.web.port)
    input_parser = InputParser(IntentClassifier())

    # Feedback
    from agent.feedback.formatter import ResponseFormatter
    from agent.feedback.menu_bar import MenuBarIcon

    formatter = ResponseFormatter()
    menu_bar = MenuBarIcon(port=config.chat.web.port, cameras=cameras) if config.feedback.menu_bar.enabled else None

    # State Machine
    from agent.state.machine import StateMachine

    state_machine = StateMachine()

    # Orchestrator
    from agent.brain.orchestrator import Orchestrator

    orchestrator = Orchestrator(
        config=config,
        state_machine=state_machine,
        perception=perception,
        executor=executor,
        planner=planner,
        conversation=conversation,
        action_logger=action_logger,
        web_ui=web_ui,
        input_parser=input_parser,
        formatter=formatter,
        menu_bar=menu_bar,
        telegram_client=telegram_client,
    )

    logger.info("Computer Control Agent v%s starting...", config.version)
    logger.info("Chat UI: http://%s:%d", config.chat.web.host, config.chat.web.port)
    logger.info("Kill switch: %s", config.safety.kill_switch_hotkey)
    logger.info("LLM provider: %s (%s)", config.brain.llm.provider, config.brain.llm.model)

    try:
        await orchestrator.run()
    finally:
        capture.close()
        if pico_relay and pico_relay.is_connected():
            pico_relay.disconnect()


def main() -> None:
    parser = argparse.ArgumentParser(description="Computer Control Agent")
    parser.add_argument("--config", type=Path, help="Path to config YAML file")
    parser.add_argument("--port", type=int, help="Web UI port (overrides config)")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")
    args = parser.parse_args()

    config = load_config(args.config)
    if args.port:
        config.chat.web.port = args.port

    # Handle signals for graceful shutdown
    def _signal_handler(sig, frame):
        print("\nShutting down...")
        sys.exit(0)

    signal.signal(signal.SIGINT, _signal_handler)
    signal.signal(signal.SIGTERM, _signal_handler)

    asyncio.run(async_main(config, debug=args.debug))


if __name__ == "__main__":
    main()
