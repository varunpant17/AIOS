import json
import threading
from time import perf_counter
from typing import Any

from pydantic import BaseModel

from app.tools.base_tool import BaseTool
from app.tools.exceptions import (
    ToolInputValidationError,
    ToolInvocationError,
    ToolNotFoundError,
)
from app.tools.policy import ToolPolicy
from app.tools.registry import ToolRegistry
from app.tools.types import ToolErrorCode, ToolExecutionContext, ToolResult
from app.observability.interfaces import Observability
from app.observability.safe import operation_run, safe_emit
from app.observability.types import EventError, EventType


class ToolGateway:
    """Validate, authorize, bound, execute, and normalize tool calls."""

    def __init__(
        self,
        registry: ToolRegistry,
        policy: ToolPolicy,
        *,
        max_invocations_per_execution: int = 10,
        timeout_seconds: float | None = None,
        observability: Observability | None = None,
    ) -> None:
        if max_invocations_per_execution < 1:
            raise ValueError("max_invocations_per_execution must be positive")
        if timeout_seconds is not None and timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive when set")
        self._registry = registry
        self._policy = policy
        self._max_invocations = max_invocations_per_execution
        self._timeout_seconds = timeout_seconds
        self._observability = observability

    def invoke(
        self,
        name: str,
        arguments: dict[str, Any],
        context: ToolExecutionContext,
    ) -> ToolResult:
        with operation_run(self._observability, "tool") as operation:
            run_id = operation.run_id
            started = perf_counter()
            metadata = {
                "tool_name": name,
                "agent_id": context.agent_id,
                "execution_id": context.execution_id,
            }
            safe_emit(
                self._observability,
                EventType.TOOL_REQUEST,
                "tool",
                run_id=run_id,
                metadata=metadata,
            )
            try:
                result = self._invoke(name, arguments, context)
            except Exception as exc:
                safe_emit(
                    self._observability,
                    EventType.TOOL_FAILED,
                    "tool",
                    run_id=run_id,
                    metadata={**metadata, "error_code": type(exc).__name__},
                    duration_ms=(perf_counter() - started) * 1000,
                    error=EventError(
                        code=type(exc).__name__, exception_type=type(exc).__name__
                    ),
                )
                raise
            result_metadata = {**metadata}
            if result.error is not None:
                result_metadata["error_code"] = result.error.code.value
                safe_emit(
                    self._observability,
                    EventType.TOOL_FAILED,
                    "tool",
                    run_id=run_id,
                    metadata=result_metadata,
                    duration_ms=(perf_counter() - started) * 1000,
                    error=EventError(
                        code=result.error.code.value,
                        exception_type=result.error.cause_type or "ToolError",
                    ),
                )
                operation.fail(
                    EventError(
                        code=result.error.code.value,
                        exception_type=result.error.cause_type or "ToolError",
                    )
                )
            else:
                safe_emit(
                    self._observability,
                    EventType.TOOL_COMPLETED,
                    "tool",
                    run_id=run_id,
                    metadata=result_metadata,
                    duration_ms=(perf_counter() - started) * 1000,
                )
            return result

    def _invoke(
        self,
        name: str,
        arguments: dict[str, Any],
        context: ToolExecutionContext,
    ) -> ToolResult:
        started = perf_counter()
        try:
            tool = self._registry.get(name)
        except ToolNotFoundError:
            return ToolResult.failed(
                ToolErrorCode.TOOL_NOT_FOUND,
                f"Tool '{name}' is not registered.",
                metadata={"duration_ms": self._duration_ms(started)},
            )

        try:
            validated_arguments = tool.validate_arguments(arguments)
        except ToolInputValidationError as exc:
            return ToolResult.failed(
                ToolErrorCode.INVALID_INPUT,
                "Input does not match the tool's declared schema.",
                cause_type=(
                    type(exc.__cause__).__name__
                    if exc.__cause__
                    else type(exc).__name__
                ),
                metadata={"duration_ms": self._duration_ms(started)},
            )

        try:
            allowed = self._policy.is_allowed(tool.definition, context)
        except Exception as exc:
            return ToolResult.failed(
                ToolErrorCode.FORBIDDEN,
                "Tool authorization could not be verified.",
                cause_type=type(exc).__name__,
                metadata={"duration_ms": self._duration_ms(started)},
            )
        if not allowed:
            return ToolResult.failed(
                ToolErrorCode.FORBIDDEN,
                "This execution is not authorized to use the tool.",
                metadata={"duration_ms": self._duration_ms(started)},
            )

        if not context.reserve_invocation(self._max_invocations):
            return ToolResult.failed(
                ToolErrorCode.INVOCATION_LIMIT,
                "Tool invocation budget exhausted for this execution.",
                metadata={"duration_ms": self._duration_ms(started)},
            )

        try:
            output = self._execute_bounded(tool, validated_arguments, context)
            safe_output = self._json_safe(output)
        except ToolInvocationError as exc:
            return ToolResult.failed(
                exc.code,
                str(exc),
                cause_type=exc.cause_type,
                metadata={"duration_ms": self._duration_ms(started)},
            )
        except Exception as exc:
            return ToolResult.failed(
                ToolErrorCode.EXECUTION_FAILED,
                "Tool execution failed.",
                cause_type=type(exc).__name__,
                metadata={"duration_ms": self._duration_ms(started)},
            )
        return ToolResult.succeeded(
            safe_output,
            metadata={"duration_ms": self._duration_ms(started)},
        )

    def _execute_bounded(
        self,
        tool: BaseTool,
        arguments: BaseModel,
        context: ToolExecutionContext,
    ) -> Any:
        """Execute a tool, enforcing a wall-clock timeout when configured.

        Python cannot forcibly kill a thread, so a timed-out tool keeps running
        in a daemon thread; the caller is released and the interpreter can still
        exit. Tools performing long blocking work should also honour their own
        cancellation.
        """
        if self._timeout_seconds is None:
            return tool.execute(arguments, context)

        outcome: dict[str, Any] = {}

        def runner() -> None:
            try:
                outcome["value"] = tool.execute(arguments, context)
            except BaseException as exc:  # relayed to the calling thread
                outcome["error"] = exc

        worker = threading.Thread(
            target=runner, name=f"tool-{tool.name}", daemon=True
        )
        worker.start()
        worker.join(self._timeout_seconds)
        if worker.is_alive():
            raise ToolInvocationError(
                ToolErrorCode.TIMEOUT,
                f"Tool execution exceeded {self._timeout_seconds:g}s.",
            )
        if "error" in outcome:
            raise outcome["error"]
        return outcome.get("value")

    @staticmethod
    def _json_safe(value: Any) -> Any:
        if isinstance(value, BaseModel):
            value = value.model_dump(mode="json")
        return json.loads(json.dumps(value, allow_nan=False))

    @staticmethod
    def _duration_ms(started: float) -> float:
        return round((perf_counter() - started) * 1000, 3)
