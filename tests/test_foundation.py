"""Tests for Milestone 1 — foundation layer: models, config, state machine, memory."""

import asyncio
import tempfile
from pathlib import Path

import pytest

from agent.config import AgentConfig, load_config
from agent.memory.action_log import ActionLogger
from agent.memory.app_registry import AppRegistry
from agent.memory.context import ConversationBuffer
from agent.models import (
    Action,
    ActionPlan,
    ActionType,
    ScreenContext,
    UIElement,
    UserIntent,
    WindowInfo,
)
from agent.state.machine import AgentState, InvalidTransitionError, StateMachine


# --- Models ---


class TestModels:
    def test_action_types_are_strings(self):
        assert ActionType.CLICK == "click"
        assert ActionType.SPOTLIGHT_SEARCH == "spotlight_search"

    def test_action_creation(self):
        action = Action(type=ActionType.CLICK, params={"x": 100, "y": 200})
        assert action.type == ActionType.CLICK
        assert action.params["x"] == 100

    def test_action_plan(self):
        plan = ActionPlan(
            reasoning="Need to open Safari",
            actions=[Action(type=ActionType.OPEN_APP, params={"app_name": "Safari"})],
            chat_response="Opening Safari.",
            needs_confirmation=False,
        )
        assert len(plan.actions) == 1
        assert not plan.needs_confirmation

    def test_window_info(self):
        info = WindowInfo(app_name="Safari", title="Google", bounds=(0, 0, 1920, 1080), pid=1234)
        assert info.app_name == "Safari"

    def test_ui_element_nesting(self):
        child = UIElement(role="AXButton", label="OK")
        parent = UIElement(role="AXWindow", label="Dialog", children=[child])
        assert len(parent.children) == 1
        assert parent.children[0].label == "OK"

    def test_screen_context_defaults(self):
        ctx = ScreenContext()
        assert ctx.active_app == ""
        assert ctx.visible_text == []

    def test_user_intent_values(self):
        assert UserIntent.COMMAND == "command"
        assert UserIntent.CANCEL == "cancel"


# --- Config ---


class TestConfig:
    def test_default_config(self):
        config = AgentConfig()
        assert config.chat.web.port == 8420
        assert config.hands.max_actions_per_second == 20
        assert config.safety.kill_switch_hotkey == "cmd+shift+escape"

    def test_load_config_from_yaml(self):
        config = load_config()
        assert config.name == "Desktop Agent"
        assert config.brain.llm.provider == "gemini"

    def test_load_config_missing_file(self):
        config = load_config(Path("/nonexistent/config.yaml"))
        assert config.name == "Desktop Agent"  # defaults


# --- State Machine ---


class TestStateMachine:
    def test_initial_state(self):
        sm = StateMachine()
        assert sm.state == AgentState.STOPPED

    def test_valid_transition(self):
        sm = StateMachine()
        sm.transition(AgentState.IDLE)
        assert sm.state == AgentState.IDLE

    def test_full_happy_path(self):
        sm = StateMachine()
        sm.transition(AgentState.IDLE)
        sm.transition(AgentState.PROCESSING)
        sm.transition(AgentState.PLANNING)
        sm.transition(AgentState.EXECUTING)
        sm.transition(AgentState.VERIFYING)
        sm.transition(AgentState.IDLE)
        assert sm.state == AgentState.IDLE

    def test_confirmation_path(self):
        sm = StateMachine()
        sm.transition(AgentState.IDLE)
        sm.transition(AgentState.PROCESSING)
        sm.transition(AgentState.PLANNING)
        sm.transition(AgentState.CONFIRMING)
        sm.transition(AgentState.EXECUTING)
        assert sm.state == AgentState.EXECUTING

    def test_invalid_transition_raises(self):
        sm = StateMachine()
        with pytest.raises(InvalidTransitionError):
            sm.transition(AgentState.EXECUTING)

    def test_cannot_go_from_idle_to_planning_directly(self):
        sm = StateMachine()
        sm.transition(AgentState.IDLE)
        with pytest.raises(InvalidTransitionError):
            sm.transition(AgentState.PLANNING)

    def test_force_stop_from_any_state(self):
        for start_state in AgentState:
            sm = StateMachine()
            sm._state = start_state  # bypass transitions for test
            sm.force_stop()
            assert sm.state == AgentState.STOPPED

    def test_user_active_transition(self):
        sm = StateMachine()
        sm.transition(AgentState.IDLE)
        sm.transition(AgentState.USER_ACTIVE)
        sm.transition(AgentState.IDLE)
        assert sm.state == AgentState.IDLE

    def test_error_recovery(self):
        sm = StateMachine()
        sm._state = AgentState.VERIFYING
        sm.transition(AgentState.ERROR)
        sm.transition(AgentState.PLANNING)  # recoverable
        assert sm.state == AgentState.PLANNING

    def test_error_to_idle(self):
        sm = StateMachine()
        sm._state = AgentState.ERROR
        sm.transition(AgentState.IDLE)  # unrecoverable, notify user
        assert sm.state == AgentState.IDLE

    def test_on_transition_callback(self):
        transitions = []
        sm = StateMachine(on_transition=lambda f, t: transitions.append((f, t)))
        sm.transition(AgentState.IDLE)
        assert transitions == [(AgentState.STOPPED, AgentState.IDLE)]

    def test_is_active(self):
        sm = StateMachine()
        assert not sm.is_active()
        sm.transition(AgentState.IDLE)
        assert not sm.is_active()
        sm.transition(AgentState.PROCESSING)
        assert sm.is_active()


# --- Conversation Buffer ---


class TestConversationBuffer:
    def test_add_and_get(self):
        buf = ConversationBuffer(max_turns=5)
        buf.add_user_message("hello")
        buf.add_agent_response("hi there")
        history = buf.get_history()
        assert len(history) == 2
        assert history[0]["role"] == "user"
        assert history[1]["role"] == "assistant"

    def test_max_turns(self):
        buf = ConversationBuffer(max_turns=3)
        for i in range(5):
            buf.add_user_message(f"msg {i}")
        assert len(buf) == 3

    def test_clear(self):
        buf = ConversationBuffer()
        buf.add_user_message("test")
        buf.clear()
        assert len(buf) == 0


# --- Action Logger ---


class TestActionLogger:
    @pytest.fixture
    def db_path(self):
        with tempfile.TemporaryDirectory() as d:
            yield str(Path(d) / "test_actions.db")

    @pytest.mark.asyncio
    async def test_log_and_retrieve(self, db_path):
        logger = ActionLogger(db_path=db_path)
        await logger.start()
        try:
            action_id = await logger.log_action(
                action_type="click",
                params={"x": 100, "y": 200},
                result={"success": True},
            )
            assert action_id
            recent = await logger.get_recent(10)
            assert len(recent) == 1
            assert recent[0]["action_type"] == "click"
        finally:
            await logger.stop()

    @pytest.mark.asyncio
    async def test_purge(self, db_path):
        logger = ActionLogger(db_path=db_path)
        await logger.start()
        try:
            await logger.log_action("click", {"x": 0, "y": 0})
            # days=0 means "older than now" which catches the just-created action
            deleted = await logger.purge_older_than(days=0)
            assert deleted == 1
            recent = await logger.get_recent(10)
            assert len(recent) == 0
        finally:
            await logger.stop()


# --- App Registry ---


class TestAppRegistry:
    def test_direct_lookup(self):
        reg = AppRegistry()
        assert reg.get_bundle_id("Safari") == "com.apple.Safari"

    def test_case_insensitive(self):
        reg = AppRegistry()
        assert reg.get_bundle_id("safari") == "com.apple.Safari"

    def test_alias_lookup(self):
        reg = AppRegistry()
        assert reg.get_bundle_id("code") == "com.microsoft.VSCode"
        assert reg.get_bundle_id("vscode") == "com.microsoft.VSCode"

    def test_fuzzy_substring(self):
        reg = AppRegistry()
        # "chrome" is an alias, should match
        assert reg.get_bundle_id("chrome") == "com.google.Chrome"

    def test_unknown_app(self):
        reg = AppRegistry()
        assert reg.get_bundle_id("nonexistent_app_xyz") is None

    def test_reverse_lookup(self):
        reg = AppRegistry()
        assert reg.get_app_name("com.apple.Safari") is not None

    def test_list_apps(self):
        reg = AppRegistry()
        apps = reg.list_apps()
        assert len(apps) > 10
