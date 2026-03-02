"""Rule-based intent classification for user messages."""

from __future__ import annotations

from agent.models import UserIntent

# Slash commands that map to CANCEL
_CANCEL_COMMANDS = {"/stop", "/cancel", "/quit"}

# Slash commands with special handling
_SLASH_COMMANDS = {"/stop", "/cancel", "/status", "/history", "/clear", "/help"}

# Words that indicate a query (question)
_QUERY_STARTERS = {
    "what", "how", "why", "where", "when", "which", "is", "are",
    "does", "do", "can", "could", "will", "would", "should",
    "tell me", "show me", "describe", "explain",
}

# Phrases that indicate confirmation
_CONFIRMATION_PHRASES = {
    "yes", "yeah", "yep", "yup", "sure", "ok", "okay",
    "go ahead", "do it", "proceed", "confirm", "approved",
    "/yes", "/confirm",
}

# Phrases that indicate dictation
_DICTATION_STARTERS = {
    "type the following", "type this", "dictate",
    "enter this text", "write the following",
}


class IntentClassifier:
    """Classify user messages into intent categories."""

    def classify(self, text: str) -> UserIntent:
        """Classify a user message text into an intent."""
        stripped = text.strip().lower()

        # Check cancel commands
        if stripped in _CANCEL_COMMANDS or stripped.startswith("/stop"):
            return UserIntent.CANCEL

        # Check confirmation phrases
        if stripped in _CONFIRMATION_PHRASES:
            return UserIntent.CONFIRMATION

        # Check dictation starters
        for starter in _DICTATION_STARTERS:
            if stripped.startswith(starter):
                return UserIntent.DICTATION

        # Check if it's a question
        if "?" in text:
            return UserIntent.QUERY

        first_word = stripped.split()[0] if stripped else ""
        if first_word in _QUERY_STARTERS:
            return UserIntent.QUERY

        # Check two-word starters
        first_two = " ".join(stripped.split()[:2]) if len(stripped.split()) >= 2 else ""
        if first_two in _QUERY_STARTERS:
            return UserIntent.QUERY

        return UserIntent.COMMAND

    def is_slash_command(self, text: str) -> str | None:
        """Return the slash command if the text is one, otherwise None."""
        stripped = text.strip().lower()
        for cmd in _SLASH_COMMANDS:
            if stripped == cmd or stripped.startswith(cmd + " "):
                return cmd
        return None
