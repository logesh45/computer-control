"""Conversation buffer — rolling history of user/agent interactions."""

from __future__ import annotations

from collections import deque
from datetime import datetime
from typing import Any


class ConversationBuffer:
    """Rolling buffer of conversation turns for LLM context."""

    def __init__(self, max_turns: int = 20):
        self._buffer: deque[dict[str, Any]] = deque(maxlen=max_turns)

    def add_user_message(self, text: str) -> None:
        self._buffer.append({
            "role": "user",
            "content": text,
            "timestamp": datetime.now().isoformat(),
            "actions": None,
        })

    def add_agent_response(
        self,
        text: str,
        actions: list[dict] | None = None,
    ) -> None:
        self._buffer.append({
            "role": "assistant",
            "content": text,
            "timestamp": datetime.now().isoformat(),
            "actions": actions,
        })

    def get_history(self) -> list[dict[str, Any]]:
        return list(self._buffer)

    def clear(self) -> None:
        self._buffer.clear()

    def __len__(self) -> int:
        return len(self._buffer)
