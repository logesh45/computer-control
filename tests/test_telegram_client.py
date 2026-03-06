"""Tests for Telegram command & control integration."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest

from agent.config import TelegramConfig
from agent.models import ActionType


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_config(**kwargs) -> TelegramConfig:
    defaults = dict(
        enabled=True,
        operator_chat_id=123456,
        poll_interval_s=1.0,
        alert_cooldown_s=30.0,
    )
    defaults.update(kwargs)
    return TelegramConfig(**defaults)


def make_update(chat_id: int, text: str = "") -> MagicMock:
    update = MagicMock()
    update.effective_chat.id = chat_id
    update.message.text = text
    return update


# ---------------------------------------------------------------------------
# Config tests
# ---------------------------------------------------------------------------


class TestTelegramConfig:
    def test_defaults_disabled(self):
        cfg = TelegramConfig()
        assert cfg.enabled is False
        assert cfg.operator_chat_id == 0
        assert cfg.alert_cooldown_s == 30.0

    def test_custom_values(self):
        cfg = make_config(operator_chat_id=999, alert_cooldown_s=60.0)
        assert cfg.operator_chat_id == 999
        assert cfg.alert_cooldown_s == 60.0


# ---------------------------------------------------------------------------
# TelegramClient unit tests (mocked python-telegram-bot)
# ---------------------------------------------------------------------------


class TestTelegramClient:
    """All tests mock telegram.ext so no real network calls are made."""

    def _make_client(self, **cfg_kwargs):
        from agent.comms.telegram_client import TelegramClient

        return TelegramClient(token="fake-token", config=make_config(**cfg_kwargs))

    # -- send_alert --

    @pytest.mark.asyncio
    async def test_send_alert_no_app_skips_silently(self):
        client = self._make_client()
        # _app is None — should not raise
        await client.send_alert("hello")

    @pytest.mark.asyncio
    async def test_send_alert_enforces_cooldown(self):
        client = self._make_client(alert_cooldown_s=60.0)
        bot = AsyncMock()
        bot.send_message = AsyncMock()
        app = MagicMock()
        app.bot = bot
        client._app = app
        client._running = True

        await client.send_alert("first")
        await client.send_alert("second")  # within cooldown

        bot.send_message.assert_called_once()

    @pytest.mark.asyncio
    async def test_send_alert_includes_screenshot(self):
        client = self._make_client(alert_cooldown_s=0)
        bot = AsyncMock()
        bot.send_photo = AsyncMock()
        app = MagicMock()
        app.bot = bot
        client._app = app
        client._running = True

        await client.send_alert("alert with screenshot", screenshot=b"\x89PNG")

        bot.send_photo.assert_called_once()
        kwargs = bot.send_photo.call_args
        assert kwargs[1]["caption"] == "alert with screenshot"

    @pytest.mark.asyncio
    async def test_send_alert_no_operator_chat_id(self, caplog):
        client = self._make_client(operator_chat_id=0, alert_cooldown_s=0)
        bot = AsyncMock()
        app = MagicMock()
        app.bot = bot
        client._app = app
        client._running = True

        await client.send_alert("hello")

        bot.send_message.assert_not_called()

    # -- operator security --

    @pytest.mark.asyncio
    async def test_text_message_from_unknown_chat_rejected(self, caplog):
        client = self._make_client()
        handler_called = []

        async def handler(text: str):
            handler_called.append(text)

        client.set_message_handler(handler)

        stranger_update = make_update(chat_id=999999, text="do something")
        await client._on_text_message(stranger_update, None)

        assert handler_called == []

    @pytest.mark.asyncio
    async def test_text_message_from_operator_routed_to_handler(self):
        client = self._make_client()
        received = []

        async def handler(text: str):
            received.append(text)

        client.set_message_handler(handler)

        update = make_update(chat_id=123456, text="open Safari")
        await client._on_text_message(update, None)

        await asyncio.sleep(0)  # allow ensure_future to run
        assert received == ["open Safari"]

    # -- /stop command --

    @pytest.mark.asyncio
    async def test_stop_command_from_operator_calls_handler(self):
        client = self._make_client()
        received = []

        async def handler(text: str):
            received.append(text)

        client.set_message_handler(handler)

        update = make_update(chat_id=123456)
        await client._on_stop_command(update, None)

        await asyncio.sleep(0)
        assert received == ["/stop"]

    @pytest.mark.asyncio
    async def test_stop_command_from_stranger_ignored(self):
        client = self._make_client()
        received = []

        async def handler(text: str):
            received.append(text)

        client.set_message_handler(handler)

        update = make_update(chat_id=777)
        await client._on_stop_command(update, None)

        await asyncio.sleep(0)
        assert received == []

    # -- /status command --

    @pytest.mark.asyncio
    async def test_status_command_routed(self):
        client = self._make_client()
        received = []

        async def handler(text: str):
            received.append(text)

        client.set_message_handler(handler)

        update = make_update(chat_id=123456)
        await client._on_status_command(update, None)

        await asyncio.sleep(0)
        assert received == ["/status"]

    # -- set_message_handler --

    def test_set_message_handler_stores_callback(self):
        client = self._make_client()

        async def my_handler(text: str):
            pass

        client.set_message_handler(my_handler)
        assert client._message_handler is my_handler


# ---------------------------------------------------------------------------
# Executor NOTIFY_OPERATOR dispatch tests
# ---------------------------------------------------------------------------


class TestExecutorNotifyOperator:
    def _make_executor(self, telegram_client=None):
        from agent.hands.executor import ActionExecutor

        return ActionExecutor(telegram_client=telegram_client)

    @pytest.mark.asyncio
    async def test_notify_operator_no_client_succeeds(self):
        """Graceful degradation when no Telegram client configured."""
        executor = self._make_executor()
        from agent.models import Action

        action = Action(type=ActionType.NOTIFY_OPERATOR, params={"message": "hello"})
        result = await executor.execute(action)
        assert result.success is True

    @pytest.mark.asyncio
    async def test_notify_operator_with_client_calls_send_alert(self):
        executor = self._make_executor()
        mock_telegram = AsyncMock()
        mock_telegram.send_alert = AsyncMock()
        executor._telegram = mock_telegram

        from agent.models import Action

        action = Action(
            type=ActionType.NOTIFY_OPERATOR,
            params={"message": "task complete", "include_screenshot": False},
        )
        result = await executor.execute(action)

        assert result.success is True
        mock_telegram.send_alert.assert_called_once_with("task complete", None)


# ---------------------------------------------------------------------------
# AgentConfig includes telegram field
# ---------------------------------------------------------------------------


class TestAgentConfigTelegram:
    def test_default_telegram_config(self):
        from agent.config import AgentConfig

        cfg = AgentConfig()
        assert hasattr(cfg, "telegram")
        assert cfg.telegram.enabled is False

    def test_telegram_config_from_dict(self):
        from agent.config import AgentConfig

        cfg = AgentConfig.model_validate({"telegram": {"enabled": True, "operator_chat_id": 42}})
        assert cfg.telegram.enabled is True
        assert cfg.telegram.operator_chat_id == 42
