"""Shared Pydantic data models used across all subsystems."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class ActionType(StrEnum):
    CLICK = "click"
    CLICK_ELEMENT = "click_element"
    TYPE_TEXT = "type_text"
    HOTKEY = "hotkey"
    ACTIVATE_APP = "activate_app"
    OPEN_APP = "open_app"
    CLOSE_WINDOW = "close_window"
    SCROLL = "scroll"
    WAIT_FOR_ELEMENT = "wait_for_element"
    WAIT = "wait"
    SCREENSHOT = "screenshot"
    DRAG = "drag"
    MENU_SELECT = "menu_select"
    SPOTLIGHT_SEARCH = "spotlight_search"
    NOTIFY_OPERATOR = "notify_operator"


class UserIntent(StrEnum):
    COMMAND = "command"
    QUERY = "query"
    DICTATION = "dictation"
    CANCEL = "cancel"
    CONFIRMATION = "confirmation"


class Action(BaseModel):
    type: ActionType
    params: dict[str, Any] = Field(default_factory=dict)


class ActionPlan(BaseModel):
    reasoning: str = ""
    actions: list[Action] = Field(default_factory=list)
    chat_response: str = ""
    needs_confirmation: bool = False
    is_complete: bool = Field(default=True)


class ActionResult(BaseModel):
    success: bool
    error: str | None = None
    screenshot_after: bytes | None = Field(default=None, exclude=True)


class WindowInfo(BaseModel):
    app_name: str
    title: str = ""
    bounds: tuple[float, float, float, float] = (0, 0, 0, 0)  # x, y, w, h
    layer: int = 0
    pid: int = 0


class UIElement(BaseModel):
    role: str
    label: str = ""
    value: str = ""
    position: tuple[float, float] = (0, 0)  # x, y in points
    size: tuple[float, float] = (0, 0)  # w, h in points
    enabled: bool = True
    children: list[UIElement] = Field(default_factory=list)


class OCRResult(BaseModel):
    text: str
    bounding_box: tuple[float, float, float, float]  # x, y, w, h in points
    confidence: float = 0.0


class ScreenContext(BaseModel):
    timestamp: datetime = Field(default_factory=datetime.now)
    active_app: str = ""
    window_title: str = ""
    visible_text: list[OCRResult] = Field(default_factory=list)
    ui_elements: list[UIElement] = Field(default_factory=list)
    changed_regions: list[tuple[int, int, int, int]] = Field(default_factory=list)
    screenshot_bytes: bytes = Field(default=b"", exclude=True)
    window_list: list[WindowInfo] = Field(default_factory=list)
