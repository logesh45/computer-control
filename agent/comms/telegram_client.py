"""Telegram bot client for remote operator command & control."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Coroutine
from typing import Any, Callable

from agent.config import TelegramConfig

logger = logging.getLogger(__name__)


class TelegramClient:
    """Connects the agent to a Telegram bot for remote C&C.

    Inbound:  operator messages → message_handler callback (same as WebUI)
    Outbound: send_alert() sends proactive notifications to operator_chat_id
    Security: messages from any other chat ID are silently rejected
    """

    def __init__(self, token: str, config: TelegramConfig) -> None:
        self._token = token
        self._config = config
        self._message_handler: Callable[[str], Coroutine[Any, Any, None]] | None = None
        self._app: Any = None  # telegram.ext.Application
        self._last_alert_time: float = 0.0
        self._running = False

    def set_message_handler(self, handler: Callable[[str], Coroutine[Any, Any, None]]) -> None:
        """Bind the inbound message handler (lazy — set after orchestrator is created)."""
        self._message_handler = handler

    async def start(self) -> None:
        """Initialize and start the Telegram bot (non-blocking polling)."""
        try:
            from telegram.ext import Application, CommandHandler, MessageHandler, filters
        except ImportError:
            logger.error(
                "python-telegram-bot not installed. Run: pip install python-telegram-bot>=21.0"
            )
            return

        if not self._token:
            logger.error("Telegram bot token is empty — cannot start")
            return

        self._app = Application.builder().token(self._token).build()

        # Register handlers
        self._app.add_handler(CommandHandler("stop", self._on_stop_command))
        self._app.add_handler(CommandHandler("status", self._on_status_command))
        self._app.add_handler(
            MessageHandler(filters.TEXT & ~filters.COMMAND, self._on_text_message)
        )

        await self._app.initialize()
        await self._app.start()
        await self._app.updater.start_polling(
            poll_interval=self._config.poll_interval_s,
            drop_pending_updates=True,
        )
        self._running = True
        logger.info("Telegram bot started (operator_chat_id=%d)", self._config.operator_chat_id)

    async def stop(self) -> None:
        """Stop polling and shut down the Telegram application."""
        if not self._app or not self._running:
            return
        try:
            await self._app.updater.stop()
            await self._app.stop()
            await self._app.shutdown()
        except Exception as e:
            logger.warning("Error stopping Telegram client: %s", e)
        finally:
            self._running = False
            logger.info("Telegram bot stopped")

    async def send_alert(self, message: str, screenshot: bytes | None = None) -> None:
        """Send a proactive alert to the operator, with optional screenshot.

        Enforces alert_cooldown_s to prevent flooding.
        """
        if not self._app or not self._running:
            logger.debug("Telegram not running — skipping alert: %s", message)
            return

        now = time.monotonic()
        if now - self._last_alert_time < self._config.alert_cooldown_s:
            logger.debug("Alert cooldown active — skipping: %s", message)
            return

        chat_id = self._config.operator_chat_id
        if not chat_id:
            logger.warning("operator_chat_id not set — cannot send alert")
            return

        try:
            if screenshot:
                import io

                await self._app.bot.send_photo(
                    chat_id=chat_id,
                    photo=io.BytesIO(screenshot),
                    caption=message,
                )
            else:
                await self._app.bot.send_message(chat_id=chat_id, text=message)
            self._last_alert_time = now
            logger.info("Alert sent to operator: %s", message[:100])
        except Exception as e:
            logger.error("Failed to send Telegram alert: %s", e)

    # --- Internal Telegram handlers ---

    def _is_operator(self, chat_id: int) -> bool:
        """Return True only if message is from the configured operator."""
        return chat_id == self._config.operator_chat_id

    async def _on_stop_command(self, update: Any, context: Any) -> None:
        if not self._is_operator(update.effective_chat.id):
            return
        logger.info("Telegram /stop received from operator")
        if self._message_handler:
            asyncio.ensure_future(self._message_handler("/stop"))

    async def _on_status_command(self, update: Any, context: Any) -> None:
        if not self._is_operator(update.effective_chat.id):
            return
        if self._message_handler:
            asyncio.ensure_future(self._message_handler("/status"))

    async def _on_text_message(self, update: Any, context: Any) -> None:
        if not self._is_operator(update.effective_chat.id):
            logger.warning(
                "Rejected Telegram message from unknown chat_id=%d",
                update.effective_chat.id,
            )
            return
        text = update.message.text or ""
        if not text:
            return
        logger.info("Telegram operator message: %s", text[:100])
        if self._message_handler:
            asyncio.ensure_future(self._message_handler(text))
