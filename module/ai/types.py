from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class AIActionType(str, Enum):
    CLICK_CANDIDATE = 'click_candidate'
    WAIT = 'wait'
    REQUEST_HUMAN_TAKEOVER = 'request_human_takeover'
    GOTO_MAIN = 'goto_main'
    RESTART_GAME = 'restart_game'
    TASK_CALL = 'task_call'
    NO_ACTION = 'no_action'


@dataclass
class AICandidateAction:
    key: str
    description: str
    button: Any = None


@dataclass
class AIUnknownPageDecision:
    action: AIActionType
    confidence: float
    reason: str = ''
    candidate_key: str | None = None
    fingerprint: str = ''
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class AIExceptionDecision:
    category: str
    action: AIActionType
    confidence: float
    reason: str = ''
    target_task: str | None = None
    fingerprint: str = ''
    raw: dict[str, Any] = field(default_factory=dict)
