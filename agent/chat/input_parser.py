"""Parse raw user text into structured commands."""

from __future__ import annotations

from dataclasses import dataclass

from agent.brain.intent_classifier import IntentClassifier
from agent.models import UserIntent


@dataclass
class ParsedInput:
    intent: UserIntent
    raw_text: str
    slash_command: str | None = None
    is_multiline: bool = False


class InputParser:
    """Parse user input text into structured intent + metadata."""

    def __init__(self, classifier: IntentClassifier | None = None):
        self._classifier = classifier or IntentClassifier()

    def parse(self, text: str) -> ParsedInput:
        stripped = text.strip()
        slash_cmd = self._classifier.is_slash_command(stripped)
        intent = self._classifier.classify(stripped)
        is_multiline = "\n" in stripped

        return ParsedInput(
            intent=intent,
            raw_text=stripped,
            slash_command=slash_cmd,
            is_multiline=is_multiline,
        )
