"""Response formatting for WebSocket messages."""

from __future__ import annotations

import base64
from typing import Any

from agent.models import Action, ActionPlan
from agent.state.machine import AgentState


class ResponseFormatter:
    """Create structured WebSocket message dicts for the chat UI."""

    def format_status(self, state: AgentState, message: str) -> dict[str, Any]:
        return {
            "type": "status",
            "state": state.value.upper(),
            "message": message,
        }

    def format_progress(self, step: int, total: int, action: Action) -> dict[str, Any]:
        description = self._describe_action(action)
        return {
            "type": "progress",
            "step": step,
            "total": total,
            "action": description,
        }

    def format_response(
        self, text: str, screenshot: bytes | None = None
    ) -> dict[str, Any]:
        msg: dict[str, Any] = {"type": "response", "content": text}
        if screenshot:
            msg["screenshot"] = base64.b64encode(screenshot).decode()
        return msg

    def format_error(self, message: str) -> dict[str, Any]:
        return {"type": "error", "message": message}

    def format_confirmation(self, plan: ActionPlan, plan_id: str) -> dict[str, Any]:
        actions_desc = "\n".join(
            f"  {i+1}. {self._describe_action(a)}"
            for i, a in enumerate(plan.actions)
        )
        message = (
            f"This action requires confirmation:\n\n"
            f"{plan.reasoning}\n\n"
            f"Planned actions:\n{actions_desc}\n\n"
            f"Proceed?"
        )
        return {
            "type": "confirm",
            "message": message,
            "plan_id": plan_id,
        }

    def _describe_action(self, action: Action) -> str:
        """Generate a human-readable description of an action."""
        params = action.params
        match action.type.value:
            case "click":
                return f"Click at ({params.get('x')}, {params.get('y')})"
            case "click_element":
                return f"Click '{params.get('element_label', 'element')}'"
            case "type_text":
                text = params.get("text", "")
                preview = text[:50] + "..." if len(text) > 50 else text
                return f"Type: \"{preview}\""
            case "hotkey":
                keys = params.get("keys", [])
                return f"Press {'+'.join(keys)}"
            case "activate_app":
                return f"Switch to {params.get('app_name')}"
            case "open_app":
                return f"Open {params.get('app_name')}"
            case "close_window":
                return f"Close {params.get('app_name')} window"
            case "scroll":
                return f"Scroll at ({params.get('x')}, {params.get('y')})"
            case "wait":
                return f"Wait {params.get('duration_ms')}ms"
            case "wait_for_element":
                return f"Wait for '{params.get('contains', 'element')}'"
            case "drag":
                return f"Drag from ({params.get('from_x')},{params.get('from_y')}) to ({params.get('to_x')},{params.get('to_y')})"
            case "menu_select":
                path = params.get("menu_path", [])
                return f"Menu: {' > '.join(path)}"
            case "spotlight_search":
                return f"Spotlight: {params.get('query')}"
            case "screenshot":
                return "Take screenshot"
            case _:
                return f"{action.type}: {params}"
