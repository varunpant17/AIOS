import logging
from time import perf_counter

from app.llm.exceptions import LLMConfigurationError, LLMModelNotFoundError
from app.llm.interfaces.base_provider import LLMProvider
from app.llm.registry.registry import ProviderRegistry
from app.llm.resilience import RetryPolicy, is_retryable, sleep
from app.llm.types import LLMRequest, LLMResponse
from app.llm.usage import UsageTracker
from app.observability.interfaces import Observability
from app.observability.safe import operation_run, safe_emit
from app.observability.types import EventType

logger = logging.getLogger(__name__)


class LLMManager:
    """Configured AIOS gateway for normalized LLM requests."""

    def __init__(
        self,
        provider: LLMProvider | None = None,
        *,
        provider_name: str | None = None,
        registry: ProviderRegistry | None = None,
        observability: Observability | None = None,
        retry_policy: RetryPolicy | None = None,
        fallback_provider_names: tuple[str, ...] = (),
        fallback_models: tuple[str, ...] = (),
        usage_tracker: UsageTracker | None = None,
    ) -> None:
        self._provider = provider
        self._fallback_models = tuple(fallback_models)
        self._registry = registry
        self._provider_name = provider_name
        self._observability = observability
        self._retry_policy = retry_policy or RetryPolicy()
        self._fallback_provider_names = tuple(fallback_provider_names)
        self._usage_tracker = usage_tracker

        if provider is not None:
            if provider_name is not None and provider_name != provider.provider_name:
                raise LLMConfigurationError(
                    "Injected provider does not match the requested provider name."
                )
            self._provider_name = provider.provider_name
            return

        if self._registry is None:
            from app.core.config import settings
            from app.llm.registry.factory import create_provider_registry

            self._registry = create_provider_registry(settings)
            self._provider_name = provider_name or settings.DEFAULT_LLM_PROVIDER
        elif self._provider_name is None:
            raise LLMConfigurationError(
                "provider_name is required when a registry is injected."
            )

    @property
    def usage(self) -> UsageTracker | None:
        """Usage tracker recording token spend, when configured."""
        return self._usage_tracker

    def generate(self, request: LLMRequest) -> LLMResponse:
        with operation_run(self._observability, "llm") as operation:
            run_id = operation.run_id
            started = perf_counter()
            metadata = {"model": request.model}
            safe_emit(
                self._observability,
                EventType.LLM_REQUEST,
                "llm",
                run_id=run_id,
                metadata=metadata,
            )
            try:
                response = self._generate_resilient(request)
            except Exception as exc:
                safe_emit(
                    self._observability,
                    EventType.LLM_FAILED,
                    "llm",
                    run_id=run_id,
                    metadata=metadata,
                    duration_ms=(perf_counter() - started) * 1000,
                    error=exc,
                )
                raise
            if self._usage_tracker is not None:
                self._usage_tracker.record(response, model=request.model)
            safe_emit(
                self._observability,
                EventType.LLM_RESPONSE,
                "llm",
                run_id=run_id,
                metadata={
                    **metadata,
                    "provider": response.provider or self._provider_name or "unknown",
                    "response_model": response.model or request.model,
                    "prompt_tokens": response.prompt_tokens,
                    "completion_tokens": response.completion_tokens,
                    "total_tokens": response.total_tokens,
                },
                duration_ms=(perf_counter() - started) * 1000,
            )
            return response

    def _generate_resilient(self, request: LLMRequest) -> LLMResponse:
        """Try the requested model, then each fallback model, across providers.

        A fallback model is tried only after the previous model failed with a
        transient error (overload, timeout, rate limit) or was not found (e.g.
        retired). Errors that another model cannot fix, such as bad credentials
        or an invalid request, fail immediately.
        """
        models = [request.model]
        models.extend(
            model for model in self._fallback_models if model not in models
        )
        last_error: Exception | None = None
        for model in models:
            candidate = (
                request if model == request.model
                else request.model_copy(update={"model": model})
            )
            try:
                return self._generate_across_providers(candidate)
            except Exception as exc:
                last_error = exc
                if not (is_retryable(exc) or isinstance(exc, LLMModelNotFoundError)):
                    raise
                if model != models[-1]:
                    logger.warning(
                        "LLM model '%s' failed (%s: %s); falling back to the next model.",
                        model, type(exc).__name__, exc,
                    )
        if last_error is None:  # defensive: the loop always runs at least once
            raise LLMConfigurationError("No LLM model was attempted.")
        raise last_error

    def _generate_across_providers(self, request: LLMRequest) -> LLMResponse:
        """Try the primary provider with retries, then each configured fallback."""
        names: list[str | None] = [self._provider_name]
        names.extend(
            name for name in self._fallback_provider_names if name != self._provider_name
        )
        last_error: Exception | None = None
        for index, name in enumerate(names):
            # Only the primary may use an injected provider instance.
            use_injected = index == 0 and self._provider is not None
            try:
                return self._attempt_with_retries(request, name, use_injected)
            except Exception as exc:
                last_error = exc
                if not is_retryable(exc):
                    raise
        if last_error is None:  # defensive: the loop always runs at least once
            raise LLMConfigurationError("No LLM provider was attempted.")
        raise last_error

    def _attempt_with_retries(
        self, request: LLMRequest, provider_name: str | None, use_injected: bool
    ) -> LLMResponse:
        policy = self._retry_policy
        last_error: Exception | None = None
        for attempt in range(1, policy.max_attempts + 1):
            try:
                return self._call_provider(request, provider_name, use_injected)
            except Exception as exc:
                last_error = exc
                if not is_retryable(exc) or attempt == policy.max_attempts:
                    raise
                safe_emit(
                    self._observability,
                    EventType.LLM_FAILED,
                    "llm",
                    metadata={
                        "model": request.model,
                        "provider": provider_name or "unknown",
                        "attempt": attempt,
                        "retrying": True,
                    },
                    error=exc,
                )
                sleep(policy.backoff_for(attempt))
        if last_error is None:  # defensive: max_attempts is always >= 1
            raise LLMConfigurationError("No LLM attempt was made.")
        raise last_error

    def _call_provider(
        self, request: LLMRequest, provider_name: str | None, use_injected: bool
    ) -> LLMResponse:
        if use_injected and self._provider is not None:
            return self._provider.generate(request)
        if self._registry is None or provider_name is None:
            raise LLMConfigurationError("No LLM provider is configured.")
        return self._registry.get(provider_name).generate(request)
