"""Action planner — composes LLM prompts, parses responses into ActionPlan."""

from __future__ import annotations

import logging
from typing import Any

from agent.brain.llm_client import LLMClient
from agent.brain.prompts import SYSTEM_PROMPT, format_user_turn
from agent.brain.safety_guard import SafetyGuard
from agent.models import ActionPlan, ScreenContext

logger = logging.getLogger(__name__)


class PlanningError(Exception):
    pass


class ActionPlanner:
    """Generate and validate action plans from user messages and screen context."""

    def __init__(
        self,
        llm_client: LLMClient,
        safety_guard: SafetyGuard,
    ):
        self._llm = llm_client
        self._safety = safety_guard

    async def plan(
        self,
        message: str,
        screen_context: ScreenContext,
        history: list[dict[str, Any]] | None = None,
    ) -> ActionPlan:
        """Generate an action plan for a user message."""
        messages = format_user_turn(message, screen_context, history)
        images = []
        if screen_context.screenshot_bytes:
            images.append(screen_context.screenshot_bytes)

        try:
            plan = await self._llm.generate_structured(
                system_prompt=SYSTEM_PROMPT,
                messages=messages,
                response_model=ActionPlan,
                images=images,
            )
        except Exception as e:
            logger.error("LLM planning failed: %s", e)
            raise PlanningError(f"Failed to generate plan: {e}") from e

        # Validate the plan
        valid, error = self._safety.validate_plan(plan)
        if not valid:
            raise PlanningError(f"Plan rejected by safety guard: {error}")

        return plan

    async def replan(
        self,
        original_plan: ActionPlan,
        error: str,
        screen_context: ScreenContext,
    ) -> ActionPlan:
        """Re-plan after an action failed, providing error context."""
        messages = [
            {
                "role": "user",
                "content": (
                    f"The previous action plan failed with error: {error}\n\n"
                    f"Original plan reasoning: {original_plan.reasoning}\n\n"
                    f"Current screen state shows: active app={screen_context.active_app}, "
                    f"window={screen_context.window_title}\n\n"
                    "Please generate a new plan to accomplish the original goal, "
                    "avoiding the action that failed."
                ),
            }
        ]

        images = []
        if screen_context.screenshot_bytes:
            images.append(screen_context.screenshot_bytes)

        try:
            plan = await self._llm.generate_structured(
                system_prompt=SYSTEM_PROMPT,
                messages=messages,
                response_model=ActionPlan,
                images=images,
            )
        except Exception as e:
            raise PlanningError(f"Re-planning failed: {e}") from e

        valid, err = self._safety.validate_plan(plan)
        if not valid:
            raise PlanningError(f"Re-plan rejected by safety guard: {err}")

        return plan
