"""Central orchestrator — the main async event loop connecting all subsystems."""

from __future__ import annotations

import asyncio
import base64
import logging
import uuid

from agent.brain.action_planner import ActionPlanner, PlanningError
from agent.brain.input_monitor import PhysicalInputMonitor
from agent.brain.kill_switch import KillSwitchMonitor
from agent.chat.input_parser import InputParser, ParsedInput
from agent.chat.web_ui import WebUI
from agent.config import AgentConfig
from agent.comms.telegram_client import TelegramClient
from agent.eyes.perception import ScreenPerception
from agent.feedback.formatter import ResponseFormatter
from agent.feedback.menu_bar import MenuBarIcon
from agent.hands.executor import ActionExecutor
from agent.memory.action_log import ActionLogger
from agent.memory.context import ConversationBuffer
from agent.models import ActionPlan, ActionResult, ActionType, ScreenContext, UserIntent
from agent.state.machine import AgentState, InvalidTransitionError, StateMachine

logger = logging.getLogger(__name__)

_MAX_REPLANS = 3
_MAX_RETRIES_PER_ACTION = 3

_SCREEN_SWITCH_ACTIONS = {
    ActionType.OPEN_APP,
    ActionType.ACTIVATE_APP,
    ActionType.SPOTLIGHT_SEARCH,
}


class Orchestrator:
    """Central coordination of all agent subsystems.

    Receives chat messages, captures screen context, plans via LLM,
    executes actions, verifies results, and streams feedback to the UI.
    """

    def __init__(
        self,
        config: AgentConfig,
        state_machine: StateMachine,
        perception: ScreenPerception,
        executor: ActionExecutor,
        planner: ActionPlanner,
        conversation: ConversationBuffer,
        action_logger: ActionLogger,
        web_ui: WebUI,
        input_parser: InputParser,
        formatter: ResponseFormatter,
        menu_bar: MenuBarIcon | None = None,
        telegram_client: TelegramClient | None = None,
    ):
        self._config = config
        self._state = state_machine
        self._perception = perception
        self._executor = executor
        self._planner = planner
        self._conversation = conversation
        self._action_logger = action_logger
        self._web_ui = web_ui
        self._parser = input_parser
        self._formatter = formatter
        self._menu_bar = menu_bar
        self._telegram = telegram_client

        self._kill_switch: KillSwitchMonitor | None = None
        self._input_monitor: PhysicalInputMonitor | None = None
        self._cancel_event = asyncio.Event()
        self._current_screen: ScreenContext | None = None
        self._pending_plan: ActionPlan | None = None
        self._pending_plan_id: str | None = None
        self._pending_request: str | None = None

    async def run(self) -> None:
        """Start the orchestrator — main entry point."""
        # Register message handler
        self._web_ui.set_message_handler(self._handle_message)

        # Wire and start Telegram if configured
        if self._telegram:
            self._telegram.set_message_handler(self._handle_message)
            await self._telegram.start()

        # Start action logger
        await self._action_logger.start()

        # Start kill switch on dedicated thread
        self._kill_switch = KillSwitchMonitor(callback=self._on_kill_switch)
        self._kill_switch.start()

        # Start physical input monitor on dedicated thread
        self._input_monitor = PhysicalInputMonitor(
            on_input_detected=self._on_physical_input,
            on_input_timeout=self._on_physical_input_timeout,
            timeout_ms=self._config.safety.physical_input_timeout_ms,
        )
        self._input_monitor.start()

        # Start menu bar icon
        if self._menu_bar and self._config.feedback.menu_bar.enabled:
            self._menu_bar.start()

        # Transition to IDLE
        self._state.transition(AgentState.IDLE)
        self._update_ui_state("Ready. What would you like me to do?")

        # Start background screen polling
        poll_task = asyncio.create_task(self._screen_poll_loop())

        try:
            # Start the web server (this blocks)
            await self._web_ui.start()
        finally:
            poll_task.cancel()
            await self._action_logger.stop()
            if self._kill_switch:
                self._kill_switch.stop()
            if self._input_monitor:
                self._input_monitor.stop()
            if self._menu_bar:
                self._menu_bar.stop()
            if self._telegram:
                await self._telegram.stop()

    async def _handle_message(self, text: str) -> None:
        """Handle an incoming user message from the chat UI."""
        parsed = self._parser.parse(text)

        # Handle slash commands
        if parsed.slash_command:
            await self._handle_slash_command(parsed)
            return

        # Handle by intent
        match parsed.intent:
            case UserIntent.CANCEL:
                await self._handle_cancel()
            case UserIntent.CONFIRMATION:
                await self._handle_confirmation()
            case UserIntent.DICTATION:
                await self._handle_dictation(parsed)
            case _:
                await self._handle_command_or_query(parsed)

    async def _handle_slash_command(self, parsed: ParsedInput) -> None:
        match parsed.slash_command:
            case "/stop":
                await self._handle_cancel()
            case "/status":
                state = self._state.state
                msg = f"State: {state.value}. Screen: {self._current_screen.active_app if self._current_screen else 'unknown'}"
                await self._web_ui.send_response(msg)
            case "/history":
                history = self._conversation.get_history()
                msg = f"Conversation history: {len(history)} turns"
                await self._web_ui.send_response(msg)
            case "/clear":
                self._conversation.clear()
                await self._web_ui.send_response("Conversation history cleared.")
            case "/help":
                await self._web_ui.send_response(
                    "Commands: /stop, /status, /history, /clear, /help\n"
                    "Kill switch: Cmd+Shift+Escape"
                )

    async def _handle_cancel(self) -> None:
        self._cancel_event.set()
        self._pending_plan = None
        self._pending_plan_id = None
        try:
            self._state.transition(AgentState.IDLE)
        except InvalidTransitionError:
            self._state.force_stop()
            self._state.transition(AgentState.IDLE)
        self._update_ui_state("Cancelled.")

    async def _handle_confirmation(self) -> None:
        if self._state.state != AgentState.CONFIRMING or not self._pending_plan:
            await self._web_ui.send_response("Nothing to confirm.")
            return

        plan = self._pending_plan
        request = self._pending_request
        self._pending_plan = None
        self._pending_plan_id = None
        self._pending_request = None
        self._state.transition(AgentState.EXECUTING)
        await self._execute_plan(plan)

        if not self._cancel_event.is_set() and self._state.state != AgentState.STOPPED:
            if not plan.is_complete and request:
                try:
                    self._state.transition(AgentState.PROCESSING)
                except InvalidTransitionError:
                    pass
                await self._run_agent_loop(request)

    async def _handle_dictation(self, parsed: ParsedInput) -> None:
        """Handle dictation intent — type text directly."""
        self._conversation.add_user_message(parsed.raw_text)

        # Extract the text after the dictation prefix
        text = parsed.raw_text
        for prefix in ["type the following:", "type this:", "dictate:", "enter this text:", "write the following:"]:
            if text.lower().startswith(prefix):
                text = text[len(prefix):].strip()
                break

        plan = ActionPlan(
            reasoning="User wants to dictate text",
            actions=[{"type": "type_text", "params": {"text": text}}],
            chat_response=f"Typed: \"{text[:50]}{'...' if len(text) > 50 else ''}\"",
        )
        # Direct execution, no LLM needed
        from agent.models import Action, ActionType
        action = Action(type=ActionType.TYPE_TEXT, params={"text": text})
        try:
            self._state.transition(AgentState.PROCESSING)
            self._state.transition(AgentState.PLANNING)
            self._state.transition(AgentState.EXECUTING)
        except InvalidTransitionError:
            pass

        await self._executor.execute(action)
        self._conversation.add_agent_response(plan.chat_response)
        await self._web_ui.send_response(plan.chat_response)

        try:
            self._state.transition(AgentState.VERIFYING)
            self._state.transition(AgentState.IDLE)
        except InvalidTransitionError:
            pass
        self._update_ui_state("Ready.")

    async def _handle_command_or_query(self, parsed: ParsedInput) -> None:
        """Handle COMMAND or QUERY intent via LLM."""
        self._conversation.add_user_message(parsed.raw_text)
        self._cancel_event.clear()

        try:
            self._state.transition(AgentState.PROCESSING)
        except InvalidTransitionError:
            # Force back to IDLE first
            self._state.force_stop()
            self._state.transition(AgentState.IDLE)
            self._state.transition(AgentState.PROCESSING)

        await self._run_agent_loop(parsed.raw_text)

    async def _run_agent_loop(self, user_request: str) -> None:
        """Core loop that captures screen, plans, and executes until the task is complete."""
        max_continuations = 15
        step_count = 0

        while step_count < max_continuations:
            self._update_ui_state("Analyzing screen...")

            # Capture screen context
            try:
                self._current_screen = await self._perception.capture_context()
            except Exception as e:
                logger.error("Screen capture failed: %s", e)
                await self._web_ui.send_error(f"Screen capture failed: {e}")
                self._state.transition(AgentState.IDLE)
                self._update_ui_state("Ready.")
                return

            # Plan via LLM
            try:
                self._state.transition(AgentState.PLANNING)
            except InvalidTransitionError:
                pass
            self._update_ui_state("Planning actions...")

            try:
                plan = await self._planner.plan(
                    user_request,
                    self._current_screen,
                    self._conversation.get_history(),
                )
            except PlanningError as e:
                logger.error("Planning failed: %s", e)
                await self._web_ui.send_error(str(e))
                self._state.transition(AgentState.IDLE)
                self._update_ui_state("Ready.")
                return
            except Exception as e:
                logger.error("LLM error: %s", e)
                await self._web_ui.send_error(f"Cannot reach AI service. {e}")
                self._state.transition(AgentState.IDLE)
                self._update_ui_state("Ready.")
                return

            # Check if confirmation needed
            if plan.needs_confirmation:
                self._pending_plan = plan
                self._pending_plan_id = uuid.uuid4().hex[:12]
                self._pending_request = user_request
                self._state.transition(AgentState.CONFIRMING)
                confirm_msg = self._formatter.format_confirmation(plan, self._pending_plan_id)
                await self._web_ui.send(confirm_msg)
                return

            # If it's a query with no actions, just respond
            if not plan.actions:
                self._conversation.add_agent_response(plan.chat_response)
                await self._web_ui.send_response(plan.chat_response)
                self._state.transition(AgentState.IDLE)
                self._update_ui_state("Ready.")
                return

            # Execute the plan
            self._state.transition(AgentState.EXECUTING)
            await self._execute_plan(plan)

            # Check if complete or cancelled or stopped
            if self._cancel_event.is_set() or self._state.state == AgentState.STOPPED:
                break
                
            if getattr(plan, "is_complete", True):
                break
                
            step_count += 1
            if step_count < max_continuations:
                self._update_ui_state("Continuing to next step...")
                try:
                    self._state.transition(AgentState.PROCESSING)
                except InvalidTransitionError:
                    pass

        # If loop exited due to hitting max_continuations
        if step_count >= max_continuations:
            await self._web_ui.send_error(f"Stopped: Exceeded maximum {max_continuations} action plans for a single command.")
            try:
                self._state.transition(AgentState.IDLE)
                self._update_ui_state("Ready.")
            except InvalidTransitionError:
                pass

    async def _execute_plan(self, plan: ActionPlan) -> None:
        """Execute an action plan step by step with verification."""
        total = len(plan.actions)
        replan_count = 0

        await self._web_ui.send_status("EXECUTING", f"Executing {total} steps...")

        for i, action in enumerate(plan.actions):
            # Check for cancellation
            if self._cancel_event.is_set():
                await self._web_ui.send_response("Execution cancelled.")
                break

            # Check if user took over
            if self._state.state == AgentState.USER_ACTIVE:
                await self._web_ui.send_response("Paused — you're using the computer.")
                # Wait for USER_ACTIVE to end
                while self._state.state == AgentState.USER_ACTIVE:
                    await asyncio.sleep(0.5)
                if self._state.state == AgentState.STOPPED:
                    break

            # Stream progress
            progress_msg = self._formatter.format_progress(i + 1, total, action)
            await self._web_ui.send(progress_msg)

            # Capture before-screenshot
            before_screenshot = None
            if self._config.memory.action_log.screenshot_before_after:
                try:
                    before_screenshot = await self._perception.capture.capture_full_screen()
                except Exception:
                    pass

            # Execute the action with retries
            result = await self._execute_with_retry(action)

            # Capture after-screenshot
            after_screenshot = None
            if self._config.memory.action_log.screenshot_before_after:
                try:
                    await asyncio.sleep(0.3)  # Brief pause for UI to update
                    after_screenshot = await self._perception.capture.capture_full_screen()
                except Exception:
                    pass

            # Log the action
            await self._action_logger.log_action(
                action_type=action.type.value,
                params=action.params,
                result={"success": result.success, "error": result.error},
                screenshot_before=before_screenshot,
                screenshot_after=after_screenshot,
            )

            # Screen-switch delay: give macOS time to render the new window
            if result.success and action.type in _SCREEN_SWITCH_ACTIONS and self._config.hands.relay_mode == "pico":
                delay = self._config.hands.screen_switch_delay_ms / 1000.0
                logger.debug("Screen-switch delay: %.1fs", delay)
                await asyncio.sleep(delay)

            # Handle failure
            if not result.success:
                if replan_count < _MAX_REPLANS:
                    replan_count += 1
                    logger.warning("Action failed, replanning (%d/%d)", replan_count, _MAX_REPLANS)
                    try:
                        screen = await self._perception.capture_context()
                        new_plan = await self._planner.replan(plan, result.error or "Unknown error", screen)
                        # Restart execution with the new plan
                        await self._execute_plan(new_plan)
                        return
                    except PlanningError as e:
                        await self._web_ui.send_error(f"Recovery failed: {e}")
                        break
                else:
                    await self._web_ui.send_error(f"Action failed after {_MAX_REPLANS} retries: {result.error}")
                    break

            # Verification step
            try:
                self._state.transition(AgentState.VERIFYING)
            except InvalidTransitionError:
                pass

            try:
                self._state.transition(AgentState.EXECUTING)
            except InvalidTransitionError:
                pass

        # Done
        self._conversation.add_agent_response(plan.chat_response, [a.model_dump() for a in plan.actions])

        # Send response with optional screenshot
        screenshot_b64 = None
        if self._config.feedback.inline_screenshots:
            try:
                final_screenshot = await self._perception.capture.capture_full_screen()
                screenshot_b64 = base64.b64encode(final_screenshot).decode()
            except Exception:
                pass

        await self._web_ui.send_response(plan.chat_response, screenshot_b64)

        try:
            self._state.transition(AgentState.VERIFYING)
            self._state.transition(AgentState.IDLE)
        except InvalidTransitionError:
            pass
        self._update_ui_state("Ready.")

    async def _execute_with_retry(self, action, max_retries: int = _MAX_RETRIES_PER_ACTION) -> ActionResult:
        """Execute an action with retries and exponential backoff."""
        backoff_ms = self._config.hands.retry_backoff_ms

        for attempt in range(max_retries):
            result = await self._executor.execute(action)
            if result.success:
                return result

            if attempt < max_retries - 1:
                logger.warning(
                    "Action %s failed (attempt %d/%d): %s",
                    action.type, attempt + 1, max_retries, result.error,
                )
                await asyncio.sleep(backoff_ms / 1000.0 * (2 ** attempt))

        return result  # Return last failure

    async def _screen_poll_loop(self) -> None:
        """Background screen polling at adaptive frame rate."""
        while True:
            state = self._state.state
            match state:
                case AgentState.IDLE:
                    interval = 1.0 / self._config.eyes.capture.fps_idle
                case AgentState.EXECUTING | AgentState.VERIFYING:
                    interval = 1.0 / self._config.eyes.capture.fps_active
                case AgentState.USER_ACTIVE:
                    interval = 1.0 / self._config.eyes.capture.fps_user_active
                case _:
                    interval = 1.0

            # Handle menu bar commands (e.g. camera switching)
            if self._menu_bar:
                cmd = self._menu_bar.poll_command()
                if cmd and cmd.get("type") == "set_camera":
                    self._perception.capture.switch_camera(cmd["index"])

            try:
                self._current_screen = await self._perception.capture_context(
                    include_ocr=False,  # Skip OCR during passive polling
                    include_ax_tree=False,
                )
            except Exception:
                pass

            await asyncio.sleep(interval)

    def _on_kill_switch(self) -> None:
        """Callback from kill switch thread."""
        self._state.force_stop()
        self._cancel_event.set()
        if self._menu_bar:
            self._menu_bar.update_state("stopped")
        # Schedule UI update on asyncio loop
        try:
            loop = asyncio.get_running_loop()
            loop.call_soon_threadsafe(
                asyncio.ensure_future,
                self._web_ui.send_error("EMERGENCY STOP — All activity halted."),
            )
        except RuntimeError:
            pass

    def _on_physical_input(self) -> None:
        """Callback when physical input detected."""
        if self._state.state in (AgentState.EXECUTING, AgentState.VERIFYING):
            try:
                self._state.transition(AgentState.USER_ACTIVE)
            except InvalidTransitionError:
                pass
            if self._menu_bar:
                self._menu_bar.update_state("user_active")

    def _on_physical_input_timeout(self) -> None:
        """Callback when physical input times out."""
        if self._state.state == AgentState.USER_ACTIVE:
            try:
                self._state.transition(AgentState.IDLE)
            except InvalidTransitionError:
                pass
            self._update_ui_state("Ready.")

    def _update_ui_state(self, message: str) -> None:
        """Update both the menu bar and WebSocket status."""
        state = self._state.state
        if self._menu_bar:
            self._menu_bar.update_state(state.value)
        # Non-blocking UI update
        try:
            loop = asyncio.get_running_loop()
            loop.call_soon_threadsafe(
                asyncio.ensure_future,
                self._web_ui.send_status(state.value.upper(), message),
            )
        except RuntimeError:
            pass
