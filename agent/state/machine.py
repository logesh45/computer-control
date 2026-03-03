"""Finite state machine for agent lifecycle management."""

from __future__ import annotations

import logging
import threading
from enum import StrEnum
from typing import Callable

logger = logging.getLogger(__name__)


class AgentState(StrEnum):
    STOPPED = "stopped"
    IDLE = "idle"
    PROCESSING = "processing"
    PLANNING = "planning"
    CONFIRMING = "confirming"
    EXECUTING = "executing"
    VERIFYING = "verifying"
    ERROR = "error"
    USER_ACTIVE = "user_active"


# Allowed transitions from spec section 4.5
_TRANSITIONS: dict[AgentState, set[AgentState]] = {
    AgentState.STOPPED: {AgentState.IDLE},
    AgentState.IDLE: {AgentState.PROCESSING, AgentState.USER_ACTIVE, AgentState.STOPPED},
    AgentState.PROCESSING: {AgentState.PLANNING, AgentState.IDLE},
    AgentState.PLANNING: {AgentState.CONFIRMING, AgentState.EXECUTING, AgentState.IDLE, AgentState.ERROR},
    AgentState.CONFIRMING: {AgentState.EXECUTING, AgentState.IDLE},
    AgentState.EXECUTING: {AgentState.VERIFYING, AgentState.STOPPED},
    AgentState.VERIFYING: {AgentState.EXECUTING, AgentState.IDLE, AgentState.ERROR},
    AgentState.ERROR: {AgentState.PLANNING, AgentState.IDLE},
    AgentState.USER_ACTIVE: {AgentState.IDLE},
}


class InvalidTransitionError(Exception):
    pass


class StateMachine:
    """Thread-safe finite state machine for agent lifecycle.

    The kill switch runs on a separate thread, so all state access is locked.
    """

    def __init__(self, on_transition: Callable[[AgentState, AgentState], None] | None = None):
        self._state = AgentState.STOPPED
        self._lock = threading.Lock()
        self._on_transition = on_transition

    @property
    def state(self) -> AgentState:
        with self._lock:
            return self._state

    def transition(self, to_state: AgentState) -> None:
        """Transition to a new state. Raises InvalidTransitionError if not allowed."""
        with self._lock:
            from_state = self._state
            allowed = _TRANSITIONS.get(from_state, set())
            if to_state not in allowed:
                raise InvalidTransitionError(
                    f"Cannot transition from {from_state} to {to_state}. "
                    f"Allowed: {allowed}"
                )
            self._state = to_state
            logger.info("State: %s -> %s", from_state, to_state)

        # Call callback outside the lock to avoid deadlocks
        if self._on_transition:
            self._on_transition(from_state, to_state)

    def force_stop(self) -> None:
        """Force transition to STOPPED from any state. Used by kill switch."""
        with self._lock:
            from_state = self._state
            self._state = AgentState.STOPPED
            logger.warning("FORCE STOP: %s -> STOPPED", from_state)

        if self._on_transition:
            self._on_transition(from_state, AgentState.STOPPED)

    def is_active(self) -> bool:
        """Return True if the agent is in a working state (not STOPPED/IDLE)."""
        return self.state not in (AgentState.STOPPED, AgentState.IDLE, AgentState.USER_ACTIVE)
