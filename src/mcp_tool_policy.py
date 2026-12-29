import hashlib
import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field, StrictStr, ValidationError

from ai_engineering_sprint_2026.guardrails import redact_pii

TOKEN_RE = re.compile(
    r"""(?i)(?:\bbearer\s+|["']?(?:access[_-]?token|refresh[_-]?token|api[_-]?key|token|secret|password)["']?\s*[:=]\s*["']?)"""
    r"""[A-Za-z0-9._~+/-]{12,}={0,2}"""
)


class ToolAccess(str, Enum):
    READ_ONLY = "read_only"
    RESTRICTED = "restricted"


@dataclass(frozen=True)
class ToolPrincipal:
    role: str
    scopes: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ToolApproval:
    approval_id: str
    approved_by: str
    approved: bool
    resource_id: str


@dataclass(frozen=True)
class ToolPolicy:
    access: ToolAccess
    allowed_roles: frozenset[str] = frozenset()
    required_scopes: frozenset[str] = frozenset()
    approval_required: bool = False
    idempotency_required: bool = False
    approval_resource_argument: str | None = None


@dataclass(frozen=True)
class ToolSpec:
    arguments: type[BaseModel]
    handler: Callable[[BaseModel], Any]
    policy: ToolPolicy


@dataclass
class ToolCallBudget:
    max_calls_per_run: int = 12
    max_calls_per_turn: int = 4
    run_calls: int = 0
    turn_calls: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def consume(self) -> str | None:
        with self._lock:
            if self.run_calls >= self.max_calls_per_run:
                return "run"
            if self.turn_calls >= self.max_calls_per_turn:
                return "turn"
            self.run_calls += 1
            self.turn_calls += 1
            return None

    def start_turn(self) -> None:
        with self._lock:
            self.turn_calls = 0


@dataclass
class RollingWindowToolCallBudget:
    max_calls: int = 12
    window_seconds: float = 60.0
    clock: Callable[[], float] = time.monotonic
    _call_times: deque[float] = field(default_factory=deque, init=False, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def consume(self) -> str | None:
        with self._lock:
            now = self.clock()
            while self._call_times and now - self._call_times[0] >= self.window_seconds:
                self._call_times.popleft()
            if len(self._call_times) >= self.max_calls:
                return "rate_limit"
            self._call_times.append(now)
            return None

    def start_turn(self) -> None:
        pass


def _sanitize(value: Any) -> Any:
    if isinstance(value, str):
        redacted, _ = redact_pii(value)
        return TOKEN_RE.sub("[REDACTED_TOKEN]", redacted)
    if isinstance(value, dict):
        return {_sanitize(str(key)): _sanitize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    if isinstance(value, tuple):
        return [_sanitize(item) for item in value]
    return value


def _error(code: str, message: str) -> dict[str, dict[str, str]]:
    return {"error": {"code": code, "message": message}}


class MCPToolExecutor:
    def __init__(
        self,
        tools: dict[str, ToolSpec],
        budget: ToolCallBudget | RollingWindowToolCallBudget | None = None,
    ) -> None:
        self._tools = dict(tools)
        self.budget = budget or ToolCallBudget()
        self._idempotency_keys: set[tuple[str, str]] = set()
        self._idempotency_lock = threading.Lock()

    def start_turn(self) -> None:
        self.budget.start_turn()

    def invoke(
        self,
        name: str,
        arguments: Any,
        *,
        principal: ToolPrincipal | None = None,
        approval: ToolApproval | None = None,
        idempotency_key: str | None = None,
    ) -> Any:
        exhausted = self.budget.consume()
        if exhausted:
            if exhausted == "rate_limit":
                return _error(
                    "rate_limit_exceeded",
                    "The rolling-window tool-call rate limit has been reached.",
                )
            return _error(
                f"{exhausted}_tool_call_limit_exceeded",
                f"The {exhausted} tool-call limit has been reached.",
            )
        if not isinstance(name, str):
            return _error("invalid_tool_name", "Tool name must be a string.")

        tool = self._tools.get(name)
        if tool is None:
            return _error("tool_not_allowed", "Tool is not on the allow-list.")
        if not isinstance(arguments, dict):
            return _error("invalid_arguments", "Tool arguments must be an object.")

        try:
            validated_arguments = tool.arguments.model_validate(arguments, strict=True)
        except ValidationError:
            return _error("invalid_arguments", "Arguments do not match the tool schema.")

        policy = tool.policy
        if policy.access == ToolAccess.RESTRICTED:
            if principal is None:
                return _error("principal_required", "This tool requires an authenticated principal.")
            if policy.allowed_roles and principal.role not in policy.allowed_roles:
                return _error("role_not_allowed", "Principal role is not allowed for this tool.")
            if not policy.required_scopes.issubset(principal.scopes):
                return _error("scope_required", "Principal lacks a required tool scope.")
            if policy.approval_required and (
                approval is None
                or not approval.approved
                or not approval.approval_id
                or not approval.approved_by
                or (
                    policy.approval_resource_argument is not None
                    and getattr(validated_arguments, policy.approval_resource_argument, None)
                    != approval.resource_id
                )
                or principal.role != "approver"
            ):
                return _error("approval_required", "A valid approver decision is required.")
            if policy.idempotency_required:
                if (
                    not idempotency_key
                    or len(idempotency_key) > 128
                    or not re.fullmatch(r"[A-Za-z0-9._:-]+", idempotency_key)
                ):
                    return _error("idempotency_key_required", "A valid idempotency key is required.")
                key = (name, hashlib.sha256(idempotency_key.encode()).hexdigest())
                with self._idempotency_lock:
                    if key in self._idempotency_keys:
                        return _error("duplicate_tool_call", "This idempotency key was already used.")
                    self._idempotency_keys.add(key)

        try:
            return _sanitize(tool.handler(validated_arguments))
        except Exception as exc:
            return _error(
                "tool_execution_failed",
                f"Tool execution failed ({type(exc).__name__}).",
            )


class JiraIncidentArguments(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    ticket_id: StrictStr = Field(pattern=r"(?i)^INC-\d{4}$")


class TableauNodeHealthArguments(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    node_name: StrictStr | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
