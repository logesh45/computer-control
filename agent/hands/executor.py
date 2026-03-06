"""Unified action executor — dispatches Action models to the correct handler."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

from agent.config import HandsConfig

if TYPE_CHECKING:
    from agent.comms.telegram_client import TelegramClient
    from agent.eyes.cursor_verifier import CursorVerifier
    from agent.hands.pico_relay import PicoRelay

from agent.hands.app_control import AppController
from agent.hands.applescript import AppleScriptBridge
from agent.hands.clipboard import ClipboardManager
from agent.hands.keyboard import KeyboardController
from agent.hands.mouse import MouseController
from agent.models import Action, ActionResult, ActionType

logger = logging.getLogger(__name__)


class ActionExecutor:
    """Execute Action models by dispatching to the appropriate handler."""

    _MAX_CURSOR_RETRIES = 2

    def __init__(
        self,
        mouse: MouseController | None = None,
        keyboard: KeyboardController | None = None,
        app_control: AppController | None = None,
        applescript: AppleScriptBridge | None = None,
        clipboard: ClipboardManager | None = None,
        config: HandsConfig | None = None,
        pico_relay: "PicoRelay | None" = None,
        cursor_verifier: "CursorVerifier | None" = None,
        telegram_client: "TelegramClient | None" = None,
    ):
        self._config = config or HandsConfig()
        self.mouse = mouse or MouseController(self._config)
        self.keyboard = keyboard or KeyboardController(self._config)
        self.app_control = app_control or AppController()
        self.applescript = applescript or AppleScriptBridge()
        self.clipboard = clipboard or ClipboardManager()
        self._pico = pico_relay
        self._cursor_verifier = cursor_verifier
        self._telegram = telegram_client

    async def execute(self, action: Action) -> ActionResult:
        """Execute a single action and return the result."""
        try:
            handler = self._get_handler(action.type)
            await handler(action.params)
            return ActionResult(success=True)
        except Exception as e:
            logger.error("Action %s failed: %s", action.type, e)
            return ActionResult(success=False, error=str(e))

    def _get_handler(self, action_type: ActionType):
        handlers = {
            ActionType.CLICK: self._handle_click,
            ActionType.CLICK_ELEMENT: self._handle_click_element,
            ActionType.TYPE_TEXT: self._handle_type_text,
            ActionType.HOTKEY: self._handle_hotkey,
            ActionType.ACTIVATE_APP: self._handle_activate_app,
            ActionType.OPEN_APP: self._handle_open_app,
            ActionType.CLOSE_WINDOW: self._handle_close_window,
            ActionType.SCROLL: self._handle_scroll,
            ActionType.WAIT_FOR_ELEMENT: self._handle_wait_for_element,
            ActionType.WAIT: self._handle_wait,
            ActionType.SCREENSHOT: self._handle_screenshot,
            ActionType.DRAG: self._handle_drag,
            ActionType.MENU_SELECT: self._handle_menu_select,
            ActionType.SPOTLIGHT_SEARCH: self._handle_spotlight_search,
            ActionType.NOTIFY_OPERATOR: self._handle_notify_operator,
        }
        handler = handlers.get(action_type)
        if not handler:
            raise ValueError(f"Unknown action type: {action_type}")
        return handler

    async def _verify_and_click(
        self, x: int, y: int, button: str, count: int, target_desc: str,
    ) -> None:
        """Move cursor, verify it's on target via Gemini Flash, then click.

        In pico relay mode with a CursorVerifier, this captures a screenshot
        after moving the mouse and asks Gemini if the cursor landed on the
        intended target. Retries with adjusted coordinates if it missed.
        """
        self._pico.mouse_move(x, y)

        if not self._cursor_verifier or not target_desc:
            # No verifier or no target description — click immediately
            self._pico.mouse_click(button, count)
            return

        # Give cursor time to settle on screen
        await asyncio.sleep(0.3)

        for attempt in range(self._MAX_CURSOR_RETRIES + 1):
            result = await self._cursor_verifier.verify_cursor_at_target(target_desc)

            if result.on_target:
                logger.info("Cursor verified on target: %s", target_desc)
                self._pico.mouse_click(button, count)
                return

            if attempt < self._MAX_CURSOR_RETRIES:
                # Adjust: move to where Gemini says the target actually is
                if result.target_x > 0 and result.target_y > 0:
                    logger.warning(
                        "Cursor at (%d,%d) but target '%s' at (%d,%d) — adjusting (attempt %d/%d)",
                        result.cursor_x, result.cursor_y, target_desc,
                        result.target_x, result.target_y,
                        attempt + 1, self._MAX_CURSOR_RETRIES,
                    )
                    dx = result.target_x - result.cursor_x
                    dy = result.target_y - result.cursor_y
                    self._pico.move_by_delta(dx, dy)
                    await asyncio.sleep(0.3)
                else:
                    logger.warning(
                        "Cursor not on target '%s' and no target coords provided — clicking anyway",
                        target_desc,
                    )
                    self._pico.mouse_click(button, count)
                    return

        # Exhausted retries — click at last known target position
        logger.warning(
            "Cursor verification failed after %d retries for '%s' — clicking at best estimate",
            self._MAX_CURSOR_RETRIES, target_desc,
        )
        self._pico.mouse_click(button, count)

    async def _handle_click(self, params: dict) -> None:
        x, y = params["x"], params["y"]
        button = params.get("button", "left")
        count = params.get("count", 1)
        target_desc = params.get("target_description", "")
        if self._pico:
            await self._verify_and_click(x, y, button, count, target_desc)
        else:
            self.mouse.click(x, y, button=button, count=count)

    async def _handle_click_element(self, params: dict) -> None:
        # Element clicking will be resolved by the orchestrator using the AX tree
        # to find coordinates. For now, raise if no x/y.
        if "x" in params and "y" in params:
            x, y = params["x"], params["y"]
            target_desc = params.get("element_label", params.get("target_description", ""))
            if self._pico:
                await self._verify_and_click(x, y, "left", 1, target_desc)
            else:
                self.mouse.click(x, y)
        else:
            raise ValueError("click_element requires x/y after resolution by orchestrator")

    async def _handle_type_text(self, params: dict) -> None:
        text = params["text"]
        interval = params.get("interval_ms")
        if self._pico:
            self._pico.type_text(text, interval_ms=interval or self._config.typing_speed_ms)
        else:
            await self.keyboard.type_text(text, interval_ms=interval)

    async def _handle_hotkey(self, params: dict) -> None:
        keys = params["keys"]
        if self._pico:
            self._pico.hotkey(*keys)
        else:
            self.keyboard.hotkey(*keys)

    async def _handle_activate_app(self, params: dict) -> None:
        if self._pico:
            self._pico.hotkey("cmd", "space")
            await asyncio.sleep(0.4)
            self._pico.type_text(params["app_name"])
            await asyncio.sleep(0.5)
            self._pico.key_press("return")
        else:
            self.app_control.activate_app(params["app_name"])

    async def _handle_open_app(self, params: dict) -> None:
        if self._pico:
            self._pico.hotkey("cmd", "space")
            await asyncio.sleep(0.4)
            self._pico.type_text(params["app_name"])
            await asyncio.sleep(0.5)
            self._pico.key_press("return")
        else:
            self.app_control.open_app(params["app_name"])

    async def _handle_close_window(self, params: dict) -> None:
        if self._pico:
            self._pico.hotkey("cmd", "w")
        else:
            app_name = params["app_name"]
            window_title = params.get("window_title")
            await self.app_control.close_window(app_name, window_title)

    async def _handle_scroll(self, params: dict) -> None:
        x, y = params.get("x", 0), params.get("y", 0)
        delta_x = params.get("delta_x", 0)
        delta_y = params.get("delta_y", 0)
        if self._pico:
            self._pico.mouse_move(x, y)
            self._pico.mouse_scroll(delta_y)
        else:
            self.mouse.scroll(x, y, delta_x=delta_x, delta_y=delta_y)

    async def _handle_wait_for_element(self, params: dict) -> None:
        # This will be implemented with the Eyes subsystem for polling
        timeout = params.get("timeout_ms", 5000)
        await asyncio.sleep(timeout / 1000.0)

    async def _handle_wait(self, params: dict) -> None:
        duration = params.get("duration_ms", 1000)
        await asyncio.sleep(duration / 1000.0)

    async def _handle_screenshot(self, params: dict) -> None:
        # Screenshot capture is handled by Eyes; this is a no-op action marker
        pass

    async def _handle_drag(self, params: dict) -> None:
        if self._pico:
            self._pico.mouse_drag(
                params["from_x"], params["from_y"],
                params["to_x"], params["to_y"],
                duration_ms=params.get("duration_ms", 500),
            )
        else:
            await self.mouse.drag(
                params["from_x"], params["from_y"],
                params["to_x"], params["to_y"],
                duration_ms=params.get("duration_ms", 500),
            )

    async def _handle_menu_select(self, params: dict) -> None:
        if self._pico:
            raise NotImplementedError(
                "menu_select is not available in pico relay mode. "
                "Use a hotkey shortcut or click the menu item by coordinates instead."
            )
        await self.applescript.menu_select(params["app_name"], params["menu_path"])

    async def _handle_notify_operator(self, params: dict) -> None:
        message = params.get("message", "")
        include_screenshot = params.get("include_screenshot", False)
        if not self._telegram:
            logger.warning("notify_operator action: no Telegram client configured")
            return
        screenshot = None
        if include_screenshot:
            try:
                from agent.eyes.screen_capture import ScreenCapture

                capture = ScreenCapture()
                screenshot = await capture.capture_full_screen()
                capture.close()
            except Exception as e:
                logger.warning("Failed to capture screenshot for notify_operator: %s", e)
        await self._telegram.send_alert(message, screenshot)

    async def _handle_spotlight_search(self, params: dict) -> None:
        query = params["query"]
        if self._pico:
            self._pico.hotkey("cmd", "space")
            await asyncio.sleep(0.3)
            self._pico.type_text(query)
            await asyncio.sleep(0.5)
            self._pico.key_press("return")
        else:
            self.keyboard.hotkey("cmd", "space")
            await asyncio.sleep(0.3)
            await self.keyboard.type_text(query)
            await asyncio.sleep(0.5)
            self.keyboard.press_key("return")
