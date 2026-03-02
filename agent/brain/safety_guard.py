"""Pre-execution safety validation for action plans."""

from __future__ import annotations

import logging
import re

from Quartz import CGDisplayBounds, CGMainDisplayID

from agent.config import SafetyConfig
from agent.models import Action, ActionPlan, ActionType

logger = logging.getLogger(__name__)

# Actions that require coordinate validation
_COORD_ACTIONS = {ActionType.CLICK, ActionType.DRAG, ActionType.SCROLL}

# Keywords that trigger confirmation
_DESTRUCTIVE_KEYWORDS = {"delete", "remove", "trash", "close", "quit", "shutdown", "send", "install"}

# Maximum actions in a single plan (hallucination guard)
_MAX_PLAN_ACTIONS = 50


class SafetyGuard:
    """Validate action plans before execution."""

    def __init__(
        self,
        config: SafetyConfig | None = None,
        confirmation_keywords: list[str] | None = None,
    ):
        self._config = config or SafetyConfig()
        self._confirmation_keywords = set(confirmation_keywords or _DESTRUCTIVE_KEYWORDS)

        # Get display bounds
        bounds = CGDisplayBounds(CGMainDisplayID())
        self._max_x = bounds.origin.x + bounds.size.width
        self._max_y = bounds.origin.y + bounds.size.height
        self._min_x = bounds.origin.x
        self._min_y = bounds.origin.y

    def validate_plan(self, plan: ActionPlan) -> tuple[bool, str | None]:
        """Validate an entire action plan. Returns (is_valid, error_message)."""
        # Check action count
        if len(plan.actions) > _MAX_PLAN_ACTIONS:
            return False, (
                f"Plan has {len(plan.actions)} actions (max {_MAX_PLAN_ACTIONS}). "
                "This may be a hallucination."
            )

        # Check for loops (same action 3+ times consecutively)
        if self._has_action_loop(plan.actions):
            return False, "Plan contains repetitive actions — possible infinite loop."

        # Validate each action and check for destructive operations
        needs_confirm = False
        for action in plan.actions:
            valid, error = self.validate_action(action)
            if not valid:
                return False, error

            if self._is_destructive(action):
                needs_confirm = True

        if needs_confirm and not plan.needs_confirmation:
            plan.needs_confirmation = True
            logger.info("Plan marked as needing confirmation (destructive action detected)")

        return True, None

    def validate_action(self, action: Action) -> tuple[bool, str | None]:
        """Validate a single action. Returns (is_valid, error_message)."""
        # Coordinate validation for click/drag/scroll
        if action.type in _COORD_ACTIONS:
            return self._validate_coordinates(action)

        # Text length check
        if action.type == ActionType.TYPE_TEXT:
            text = action.params.get("text", "")
            if len(text) > 5000:
                return False, f"type_text content is {len(text)} chars (max 5000)"

        return True, None

    def _validate_coordinates(self, action: Action) -> tuple[bool, str | None]:
        """Check that coordinates are within display bounds."""
        params = action.params
        coord_pairs = []

        if "x" in params and "y" in params:
            coord_pairs.append((params["x"], params["y"]))
        if "from_x" in params and "from_y" in params:
            coord_pairs.append((params["from_x"], params["from_y"]))
        if "to_x" in params and "to_y" in params:
            coord_pairs.append((params["to_x"], params["to_y"]))

        for x, y in coord_pairs:
            if not (self._min_x <= x <= self._max_x and self._min_y <= y <= self._max_y):
                return False, (
                    f"Coordinates ({x}, {y}) outside display bounds "
                    f"({self._min_x}-{self._max_x}, {self._min_y}-{self._max_y})"
                )

        return True, None

    def _is_destructive(self, action: Action) -> bool:
        """Check if an action might be destructive."""
        # Check action parameters for destructive keywords
        params_str = str(action.params).lower()
        for keyword in self._confirmation_keywords:
            if keyword in params_str:
                return True

        # close_window is always destructive
        if action.type == ActionType.CLOSE_WINDOW:
            return True

        return False

    def _has_action_loop(self, actions: list[Action]) -> bool:
        """Detect 3+ consecutive identical actions."""
        if len(actions) < 3:
            return False

        for i in range(len(actions) - 2):
            if (
                actions[i].type == actions[i + 1].type == actions[i + 2].type
                and actions[i].params == actions[i + 1].params == actions[i + 2].params
            ):
                return True
        return False
