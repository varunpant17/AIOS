import time
import unittest

from pydantic import BaseModel

from app.llm.exceptions import (
    LLMAuthenticationError,
    LLMInvalidRequestError,
    LLMModelNotFoundError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from app.llm.interfaces.base_provider import LLMProvider
from app.llm.manager import LLMManager
from app.llm.registry.registry import ProviderRegistry
from app.llm.resilience import RetryPolicy, is_retryable
from app.llm.types import LLMCapability, LLMRequest, LLMResponse
from app.llm.usage import (
    BudgetExceededError,
    ModelPrice,
    UsageBudget,
    UsageTracker,
)
from app.tools.base_tool import BaseTool
from app.tools.gateway import ToolGateway
from app.tools.policy import AllowListToolPolicy
from app.tools.registry import ToolRegistry
from app.tools.types import ToolErrorCode, ToolExecutionContext

FAST_RETRY = RetryPolicy(max_attempts=3, initial_backoff_seconds=0, jitter=False)


def _request(model: str = "m") -> LLMRequest:
    return LLMRequest(model=model, messages=[])


class _ScriptedProvider(LLMProvider):
    """Provider that raises a scripted sequence of errors before succeeding."""

    def __init__(self, name: str, errors: list[Exception | None]) -> None:
        self._name = name
        self._errors = list(errors)
        self.calls = 0

    @property
    def provider_name(self) -> str:
        return self._name

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls += 1
        outcome = self._errors.pop(0) if self._errors else None
        if outcome is not None:
            raise outcome
        return LLMResponse(
            content="ok",
            provider=self._name,
            model=request.model,
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
        )

    @property
    def capabilities(self) -> frozenset[LLMCapability]:
        return frozenset()


class RetryPolicyTests(unittest.TestCase):
    def test_backoff_grows_and_is_capped(self):
        policy = RetryPolicy(
            max_attempts=5,
            initial_backoff_seconds=1,
            max_backoff_seconds=4,
            multiplier=2,
            jitter=False,
        )
        self.assertEqual(policy.backoff_for(1), 1)
        self.assertEqual(policy.backoff_for(2), 2)
        self.assertEqual(policy.backoff_for(3), 4)
        self.assertEqual(policy.backoff_for(4), 4)

    def test_jitter_stays_within_bounds(self):
        policy = RetryPolicy(initial_backoff_seconds=2, jitter=True)
        for _ in range(20):
            self.assertGreaterEqual(policy.backoff_for(1), 0)
            self.assertLessEqual(policy.backoff_for(1), 2)

    def test_invalid_configuration_rejected(self):
        with self.assertRaises(ValueError):
            RetryPolicy(max_attempts=0)
        with self.assertRaises(ValueError):
            RetryPolicy(initial_backoff_seconds=5, max_backoff_seconds=1)

    def test_only_transient_errors_are_retryable(self):
        self.assertTrue(is_retryable(LLMTimeoutError("t")))
        self.assertTrue(is_retryable(LLMRateLimitError("r")))
        self.assertFalse(is_retryable(LLMInvalidRequestError("bad")))


class ManagerRetryTests(unittest.TestCase):
    def test_transient_failure_is_retried_then_succeeds(self):
        provider = _ScriptedProvider("p", [LLMRateLimitError("slow down"), None])
        manager = LLMManager(provider=provider, retry_policy=FAST_RETRY)
        response = manager.generate(_request())
        self.assertEqual(response.content, "ok")
        self.assertEqual(provider.calls, 2)

    def test_non_retryable_error_fails_immediately(self):
        provider = _ScriptedProvider("p", [LLMInvalidRequestError("bad")])
        manager = LLMManager(provider=provider, retry_policy=FAST_RETRY)
        with self.assertRaises(LLMInvalidRequestError):
            manager.generate(_request())
        self.assertEqual(provider.calls, 1)

    def test_retries_are_bounded_by_max_attempts(self):
        provider = _ScriptedProvider("p", [LLMTimeoutError("t")] * 10)
        manager = LLMManager(provider=provider, retry_policy=FAST_RETRY)
        with self.assertRaises(LLMTimeoutError):
            manager.generate(_request())
        self.assertEqual(provider.calls, FAST_RETRY.max_attempts)


class ManagerFallbackTests(unittest.TestCase):
    def _registry(self, primary: LLMProvider, backup: LLMProvider) -> ProviderRegistry:
        registry = ProviderRegistry()
        registry.register_factory("primary", lambda: primary)
        registry.register_factory("backup", lambda: backup)
        return registry

    def test_falls_back_to_secondary_provider(self):
        primary = _ScriptedProvider("primary", [LLMTimeoutError("t")] * 5)
        backup = _ScriptedProvider("backup", [None])
        manager = LLMManager(
            provider_name="primary",
            registry=self._registry(primary, backup),
            retry_policy=FAST_RETRY,
            fallback_provider_names=("backup",),
        )
        response = manager.generate(_request())
        self.assertEqual(response.provider, "backup")
        self.assertEqual(primary.calls, FAST_RETRY.max_attempts)
        self.assertEqual(backup.calls, 1)

    def test_non_retryable_error_does_not_trigger_fallback(self):
        primary = _ScriptedProvider("primary", [LLMInvalidRequestError("bad")])
        backup = _ScriptedProvider("backup", [None])
        manager = LLMManager(
            provider_name="primary",
            registry=self._registry(primary, backup),
            retry_policy=FAST_RETRY,
            fallback_provider_names=("backup",),
        )
        with self.assertRaises(LLMInvalidRequestError):
            manager.generate(_request())
        self.assertEqual(backup.calls, 0)


class _ModelScriptedProvider(_ScriptedProvider):
    """Provider whose outcome depends on the requested model."""

    def __init__(self, failures: dict[str, Exception]) -> None:
        super().__init__("p", [])
        self._failures = failures
        self.models: list[str] = []

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.models.append(request.model)
        failure = self._failures.get(request.model)
        if failure is not None:
            self.calls += 1
            raise failure
        return super().generate(request)


class ManagerModelFallbackTests(unittest.TestCase):
    def test_overloaded_model_falls_back_to_next_model(self):
        provider = _ModelScriptedProvider({"busy": LLMRateLimitError("overloaded")})
        manager = LLMManager(
            provider=provider, retry_policy=FAST_RETRY, fallback_models=("spare",)
        )
        response = manager.generate(_request("busy"))
        self.assertEqual(response.model, "spare")
        self.assertEqual(provider.models, ["busy"] * FAST_RETRY.max_attempts + ["spare"])

    def test_retired_model_falls_back_without_retrying(self):
        provider = _ModelScriptedProvider({"old": LLMModelNotFoundError("gone")})
        manager = LLMManager(
            provider=provider, retry_policy=FAST_RETRY, fallback_models=("new",)
        )
        response = manager.generate(_request("old"))
        self.assertEqual(response.model, "new")
        self.assertEqual(provider.models, ["old", "new"])

    def test_non_transient_error_does_not_try_other_models(self):
        provider = _ModelScriptedProvider({"m": LLMAuthenticationError("bad key")})
        manager = LLMManager(
            provider=provider, retry_policy=FAST_RETRY, fallback_models=("spare",)
        )
        with self.assertRaises(LLMAuthenticationError):
            manager.generate(_request("m"))
        self.assertEqual(provider.models, ["m"])

    def test_fallback_equal_to_requested_model_is_skipped(self):
        provider = _ModelScriptedProvider({"m": LLMTimeoutError("t")})
        manager = LLMManager(
            provider=provider, retry_policy=FAST_RETRY, fallback_models=("m",)
        )
        with self.assertRaises(LLMTimeoutError):
            manager.generate(_request("m"))
        self.assertEqual(provider.calls, FAST_RETRY.max_attempts)

    def test_last_error_is_raised_when_every_model_fails(self):
        provider = _ModelScriptedProvider(
            {"a": LLMTimeoutError("t"), "b": LLMModelNotFoundError("gone")}
        )
        manager = LLMManager(
            provider=provider, retry_policy=FAST_RETRY, fallback_models=("b",)
        )
        with self.assertRaises(LLMModelNotFoundError):
            manager.generate(_request("a"))


class ManagerModelCooldownTests(unittest.TestCase):
    def test_failed_model_is_skipped_on_later_calls(self):
        provider = _ModelScriptedProvider({"busy": LLMRateLimitError("overloaded")})
        manager = LLMManager(
            provider=provider,
            retry_policy=FAST_RETRY,
            fallback_models=("spare",),
            model_cooldown_seconds=60,
        )
        manager.generate(_request("busy"))
        provider.models.clear()
        response = manager.generate(_request("busy"))
        self.assertEqual(response.model, "spare")
        self.assertEqual(provider.models, ["spare"])  # no time wasted on "busy"

    def test_cooldown_disabled_by_default(self):
        provider = _ModelScriptedProvider({"busy": LLMRateLimitError("overloaded")})
        manager = LLMManager(
            provider=provider, retry_policy=FAST_RETRY, fallback_models=("spare",)
        )
        manager.generate(_request("busy"))
        provider.models.clear()
        manager.generate(_request("busy"))
        self.assertEqual(provider.models[0], "busy")

    def test_cooling_model_is_still_a_last_resort(self):
        provider = _ModelScriptedProvider({"spare": LLMModelNotFoundError("gone")})
        manager = LLMManager(
            provider=provider,
            retry_policy=FAST_RETRY,
            fallback_models=("spare",),
            model_cooldown_seconds=60,
        )
        manager._start_cooldown("main")
        response = manager.generate(_request("main"))
        self.assertEqual(response.model, "main")
        self.assertEqual(provider.models, ["spare", "main"])

    def test_timeout_fails_over_without_same_model_retries(self):
        provider = _ModelScriptedProvider({"slow": LLMTimeoutError("t")})
        manager = LLMManager(
            provider=provider, retry_policy=FAST_RETRY, fallback_models=("spare",)
        )
        manager.generate(_request("slow"))
        self.assertEqual(provider.models, ["slow", "spare"])

    def test_negative_cooldown_rejected(self):
        with self.assertRaises(Exception):
            LLMManager(provider=_ScriptedProvider("p", []), model_cooldown_seconds=-1)


class UsageTrackingTests(unittest.TestCase):
    def test_records_tokens_and_computes_cost(self):
        tracker = UsageTracker(
            {"m": ModelPrice(prompt_per_1k=1.0, completion_per_1k=2.0)}
        )
        manager = LLMManager(
            provider=_ScriptedProvider("p", [None]),
            retry_policy=FAST_RETRY,
            usage_tracker=tracker,
        )
        manager.generate(_request("m"))
        totals = tracker.totals()
        self.assertEqual(totals.calls, 1)
        self.assertEqual(totals.total_tokens, 15)
        # 10/1000*1.0 + 5/1000*2.0 = 0.02
        self.assertAlmostEqual(totals.cost, 0.02, places=6)

    def test_unknown_model_records_tokens_without_guessing_cost(self):
        tracker = UsageTracker()
        manager = LLMManager(
            provider=_ScriptedProvider("p", [None]), usage_tracker=tracker
        )
        manager.generate(_request("unpriced"))
        totals = tracker.totals()
        self.assertEqual(totals.total_tokens, 15)
        self.assertEqual(totals.cost, 0.0)

    def test_budget_raises_once_exhausted(self):
        tracker = UsageTracker()
        budget = UsageBudget(tracker, max_calls=1)
        manager = LLMManager(
            provider=_ScriptedProvider("p", [None, None]), usage_tracker=tracker
        )
        budget.check()
        manager.generate(_request())
        with self.assertRaises(BudgetExceededError):
            budget.check()


class _SlowTool(BaseTool):
    class _In(BaseModel):
        pass

    @property
    def name(self) -> str:
        return "slow_tool"

    @property
    def description(self) -> str:
        return "Blocks longer than the configured timeout."

    @property
    def input_model(self) -> type[BaseModel]:
        return self._In

    def execute(self, arguments, context):
        time.sleep(5)
        return "never returned"


class _FastTool(_SlowTool):
    @property
    def name(self) -> str:
        return "fast_tool"

    def execute(self, arguments, context):
        return "done"


class ToolTimeoutTests(unittest.TestCase):
    def _gateway(self, tool: BaseTool, timeout: float | None) -> ToolGateway:
        registry = ToolRegistry()
        registry.register(tool)
        return ToolGateway(
            registry,
            AllowListToolPolicy({tool.name}),
            timeout_seconds=timeout,
        )

    @staticmethod
    def _context() -> ToolExecutionContext:
        return ToolExecutionContext(agent_id="a", execution_id="e")

    def test_slow_tool_times_out_without_blocking_caller(self):
        gateway = self._gateway(_SlowTool(), 0.1)
        started = time.monotonic()
        result = gateway.invoke("slow_tool", {}, self._context())
        elapsed = time.monotonic() - started
        self.assertFalse(result.success)
        self.assertEqual(result.error.code, ToolErrorCode.TIMEOUT)
        self.assertLess(elapsed, 3, "caller should be released at the timeout")

    def test_fast_tool_succeeds_within_timeout(self):
        gateway = self._gateway(_FastTool(), 5)
        result = gateway.invoke("fast_tool", {}, self._context())
        self.assertTrue(result.success)
        self.assertEqual(result.output, "done")

    def test_timeout_is_optional(self):
        gateway = self._gateway(_FastTool(), None)
        self.assertTrue(gateway.invoke("fast_tool", {}, self._context()).success)

    def test_invalid_timeout_rejected(self):
        registry = ToolRegistry()
        with self.assertRaises(ValueError):
            ToolGateway(registry, AllowListToolPolicy(set()), timeout_seconds=0)


if __name__ == "__main__":
    unittest.main()
