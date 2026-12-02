# Shared Gemini key and request manager for generation and embeddings. It tracks rate budgets, retry
# and failover state, and reports key identifiers in diagnostics.

"""Shared Gemini key selection, retry, failover, and request-budget controls."""

from __future__ import annotations

import logging
import random
import re
import socket
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Callable, TypeVar

from app.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T")


# Raised when all Gemini keys fail with transient errors or no usable key exists.
class GeminiUnavailableError(RuntimeError):
    """Gemini is temporarily unavailable or has no usable configured key."""


# Raised when Gemini reports a project-level quota exhaustion (shared across all keys).
class GeminiProjectQuotaError(GeminiUnavailableError):
    """A project-level quota is exhausted; other keys share that quota."""


# Raised when Gemini API keys are missing or fail authentication (401/403).
class GeminiConfigurationError(GeminiUnavailableError):
    """Gemini credentials or server configuration need operator attention."""


# Raised when Gemini rejects a malformed request (4xx non-auth/non-429) that should not retry.
class GeminiRequestError(RuntimeError):
    """Gemini rejected a request that should not be retried."""


# Raised when per-user or global RPM request budgets are exceeded; carries retry_after seconds.
class GeminiRateLimitError(RuntimeError):
    """An application-level request budget has been reached."""

    # Store message and non-negative retry_after seconds for HTTP 429 Retry-After headers.
    def __init__(self, message: str, retry_after: float) -> None:
        super().__init__(message)
        self.retry_after = max(0.0, retry_after)


# Immutable holder for a named Gemini API key (replaces raw key in logs with identifier).
@dataclass(frozen=True)
class ConfiguredGeminiKey:
    identifier: str
    api_key: str = field(repr=False)


# Normalized classification of a Gemini SDK exception used by execute() for retry/failover decisions.
@dataclass(frozen=True)
class _ErrorInfo:
    category: str
    retryable: bool = False
    authentication: bool = False
    project_scoped_quota: bool = False
    retry_after: float | None = None


# Thread-safe singleton managing Gemini key rotation, retries, failover, and RPM rate budgets.
class GeminiKeyManager:
    """Thread-safe manager shared by Gemini generation and embedding calls."""

    # Initialize thread lock, per-key metrics, rolling request windows, and load configured keys.
    def __init__(
        self,
        settings_obj: Any = settings,
        keys: list[tuple[str, str]] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        jitter_fn: Callable[[float, float], float] = random.uniform,
        monotonic_fn: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings_obj
        self._sleep = sleep_fn
        self._jitter = jitter_fn
        self._monotonic = monotonic_fn
        self._lock = threading.RLock()
        self._keys: list[ConfiguredGeminiKey] = []
        self._unavailable: set[str] = set()
        self._clients: dict[str, Any] = {}
        self._current_index = 0
        self._metrics: dict[str, dict[str, Any]] = {}
        self._api_requests: deque[float] = deque()
        self._user_requests: dict[str, deque[float]] = defaultdict(deque)
        self.reload(keys)

    # Deduplicate and load GEMINI_API_KEY_1..3 + legacy GEMINI_API_KEY, resetting state and metrics.
    def reload(self, keys: list[tuple[str, str]] | None = None) -> None:
        """Reload keys from the application settings, keeping first duplicates."""
        configured = keys if keys is not None else self._configured_values()
        unique: list[ConfiguredGeminiKey] = []
        seen: set[str] = set()
        for identifier, value in configured:
            cleaned = value.strip()
            if not cleaned or cleaned in seen:
                continue
            unique.append(ConfiguredGeminiKey(identifier=identifier, api_key=cleaned))
            seen.add(cleaned)

        with self._lock:
            self._keys = unique
            self._unavailable.clear()
            self._clients.clear()
            self._current_index = 0
            self._metrics = {
                key.identifier: {
                    "requests": 0,
                    "successes": 0,
                    "failures": 0,
                    "retries": 0,
                    "failovers": 0,
                    "duration_ms": 0.0,
                }
                for key in unique
            }

    # Collect numbered and legacy Gemini API keys from settings in priority order.
    def _configured_values(self) -> list[tuple[str, str]]:
        values = [
            (f"KEY_{index}", getattr(self._settings, f"GEMINI_API_KEY_{index}", ""))
            for index in range(1, 4)
        ]
        # Preserve compatibility for existing deployments during key migration.
        values.append(("KEY_LEGACY", getattr(self._settings, "GEMINI_API_KEY", "")))
        return values

    # Return total number of deduplicated Gemini API keys loaded.
    @property
    def configured_key_count(self) -> int:
        with self._lock:
            return len(self._keys)

    # Return tuple of safe key identifiers (e.g. ("KEY_1", "KEY_2")).
    @property
    def key_identifiers(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(key.identifier for key in self._keys)

    # Return the next available key identifier starting from _current_index.
    @property
    def current_key_identifier(self) -> str | None:
        with self._lock:
            available = [
                key for key in self._keys if key.identifier not in self._unavailable
            ]
            if not available:
                return None
            for offset in range(len(self._keys)):
                key = self._keys[(self._current_index + offset) % len(self._keys)]
                if key.identifier not in self._unavailable:
                    return key.identifier
            return None

    # Return a copy of per-key request, retry, failover, and latency counters.
    def metrics_snapshot(self) -> dict[str, dict[str, Any]]:
        """Return aggregate metrics containing identifiers and counts only."""
        with self._lock:
            return {key: values.copy() for key, values in self._metrics.items()}

    # Return a cached SDK client for the given key, creating it once via factory if needed.
    def get_client(
        self,
        key: ConfiguredGeminiKey,
        factory: Callable[[], Any],
    ) -> Any:
        """Create and cache an SDK client without exposing key material."""
        with self._lock:
            client = self._clients.get(key.identifier)
            if client is None:
                client = factory()
                self._clients[key.identifier] = client
            return client

    # Charge the authenticated user budget before processing a chat turn. The route translates a
    # budget failure into a Retry-After response.
    def check_user_request(self, user_id: Any) -> None:
        """Enforce the existing per-user chatbot rate setting."""
        limit, window = self._parse_rate(self._settings.CHATBOT_RATE_LIMIT_USER)
        now = self._monotonic()
        bucket_key = str(user_id)
        with self._lock:
            bucket = self._user_requests[bucket_key]
            self._prune(bucket, now, window)
            if len(bucket) >= limit:
                raise GeminiRateLimitError(
                    "Chatbot request limit reached. Please try again shortly.",
                    window - (now - bucket[0]),
                )
            bucket.append(now)

    # Run a supplied Gemini request against configured clients. This shared path handles recoverable
    # failures for embeddings and text generation and propagates normalized errors.
    def execute(
        self,
        operation: str,
        request: Callable[[ConfiguredGeminiKey], T],
    ) -> T:
        """Run an API operation with bounded retries and configured-key failover."""
        started = self._monotonic()
        with self._lock:
            keys = [key for key in self._keys if key.identifier not in self._unavailable]
            start_index = self._current_index % len(self._keys) if self._keys else 0
            failover_enabled = bool(self._settings.GEMINI_FAILOVER_ENABLED)

        if not keys:
            logger.error(
                "Gemini request unavailable operation=%s status_category=configuration "
                "configured_keys=%d final=failure",
                operation,
                self.configured_key_count,
            )
            raise GeminiConfigurationError(
                "Gemini is not configured with a usable API key."
            ) from None

        if self._keys:
            start_key = self._keys[start_index]
            try:
                first = next(i for i, key in enumerate(keys) if key.identifier == start_key.identifier)
            except StopIteration:
                first = 0
        else:
            first = 0
        # Rotate keys starting from _current_index so traffic distributes evenly and failed keys fail over.
        ordered = keys[first:] + keys[:first]
        if not failover_enabled:
            ordered = ordered[:1]

        retries_total = 0
        failovers = 0
        last_category = "temporary_failure"
        last_key = ordered[0].identifier
        max_retries = max(0, int(self._settings.GEMINI_MAX_RETRIES_PER_KEY))

        for key_index, key in enumerate(ordered):
            last_key = key.identifier
            for retry_index in range(max_retries + 1):
                self._reserve_api_request()
                try:
                    result = request(key)
                except Exception as error:
                    info = self._classify_error(error)
                    last_category = info.category
                    self._record(key.identifier, failure=True, duration_ms=self._elapsed_ms(started))
                    logger.warning(
                        "Gemini request failed operation=%s key_id=%s status_category=%s "
                        "retry_count=%d failover_count=%d",
                        operation,
                        key.identifier,
                        info.category,
                        retries_total,
                        failovers,
                    )

                    if info.authentication:
                        with self._lock:
                            self._unavailable.add(key.identifier)
                        if key_index + 1 < len(ordered):
                            # Credential failures can be isolated to one key.
                            break
                        self._log_final(operation, key.identifier, info.category, retries_total, failovers, started, False)
                        raise GeminiConfigurationError(
                            "Gemini credentials are invalid or lack permission. Contact an administrator."
                        ) from None
                    if not info.retryable:
                        self._log_final(operation, key.identifier, info.category, retries_total, failovers, started, False)
                        raise GeminiRequestError(
                            "Gemini rejected the request. Check the request parameters and configured model."
                        ) from None
                    if info.project_scoped_quota:
                        # Project-level quota is shared across all keys, so failing over to another key won't help.
                        self._log_final(operation, key.identifier, "project_quota", retries_total, failovers, started, False)
                        raise GeminiProjectQuotaError(
                            "Gemini project quota is temporarily exhausted. Please try again later."
                        ) from None

                    if retry_index < max_retries:
                        delay = self._retry_delay(retry_index, info.retry_after)
                        if delay is None:
                            self._log_final(operation, key.identifier, info.category, retries_total, failovers, started, False)
                            raise GeminiUnavailableError(
                                "Gemini asked the service to wait longer than the configured retry window."
                            ) from None
                        retries_total += 1
                        self._record_retry(key.identifier)
                        self._sleep(delay)
                        continue
                    break
                else:
                    self._record(key.identifier, success=True, duration_ms=self._elapsed_ms(started))
                    with self._lock:
                        self._current_index = self._keys.index(key)
                    self._log_final(operation, key.identifier, "success", retries_total, failovers, started, True)
                    return result

            if key_index + 1 < len(ordered):
                failovers += 1
                next_key = ordered[key_index + 1]
                with self._lock:
                    self._current_index = self._keys.index(next_key)
                self._record_failover(key.identifier)

        self._log_final(operation, last_key, last_category, retries_total, failovers, started, False)
        raise GeminiUnavailableError(
            "Gemini is temporarily unavailable. Please try again shortly."
        ) from None

    # Account for outbound Gemini calls in a shared rolling budget, including work that makes multiple
    # provider requests.
    def _reserve_api_request(self) -> None:
        limit = max(1, int(self._settings.GEMINI_MAX_REQUESTS_PER_MINUTE))
        window = 60.0
        now = self._monotonic()
        with self._lock:
            self._prune(self._api_requests, now, window)
            if len(self._api_requests) >= limit:
                raise GeminiRateLimitError(
                    "Gemini request budget is temporarily exhausted.",
                    window - (now - self._api_requests[0]),
                )
            self._api_requests.append(now)

    # Drop timestamps older than window seconds from a sliding-window deque.
    @staticmethod
    def _prune(bucket: deque[float], now: float, window: float) -> None:
        while bucket and now - bucket[0] >= window:
            bucket.popleft()

    # Parse rate-limit strings like "20/minute" into (count, window_seconds).
    @staticmethod
    def _parse_rate(value: str) -> tuple[int, float]:
        match = re.fullmatch(r"\s*(\d+)\s*/\s*(second|minute|hour|day)s?\s*", str(value), re.I)
        if not match or int(match.group(1)) < 1:
            raise ValueError("Rate limits must use a positive amount and second/minute/hour/day window.")
        duration = {
            "second": 1.0,
            "minute": 60.0,
            "hour": 3600.0,
            "day": 86400.0,
        }[match.group(2).lower()]
        return int(match.group(1)), duration

    # Compute jittered exponential backoff, or abort if Retry-After exceeds GEMINI_MAX_BACKOFF_SECONDS.
    def _retry_delay(self, retry_index: int, retry_after: float | None) -> float | None:
        maximum = max(0.0, float(self._settings.GEMINI_MAX_BACKOFF_SECONDS))
        base = min(maximum, 0.5 * (2 ** retry_index))
        jitter = self._jitter(0.0, base)
        if retry_after is not None and retry_after > maximum:
            return None
        return max(jitter, retry_after or 0.0)

    @staticmethod
    # Reduce SDK exceptions to retry and failover signals so callers can handle rate, credential and
    # request failures consistently.
    def _classify_error(error: Exception) -> _ErrorInfo:
        status = GeminiKeyManager._status_code(error)
        retry_after = GeminiKeyManager._retry_after(error)
        if status in (401, 403):
            return _ErrorInfo("authentication", authentication=True)
        if status == 429:
            return _ErrorInfo(
                "rate_limit",
                retryable=True,
                project_scoped_quota=GeminiKeyManager._project_quota(error),
                retry_after=retry_after,
            )
        if status in (500, 502, 503, 504):
            return _ErrorInfo("server_error", retryable=True, retry_after=retry_after)
        if status is not None:
            return _ErrorInfo("invalid_request" if status < 500 else "provider_error")

        class_names = {cls.__name__.lower() for cls in type(error).__mro__}
        if (
            isinstance(error, (TimeoutError, ConnectionError, socket.timeout, OSError))
            or any(
                "timeout" in name
                or "connection" in name
                or "connect" in name
                or "network" in name
                for name in class_names
            )
        ):
            return _ErrorInfo("network_error", retryable=True, retry_after=retry_after)
        return _ErrorInfo("provider_error")

    # Extract an HTTP status code (100-599) from an exception or its nested response object.
    @staticmethod
    def _status_code(error: Exception) -> int | None:
        values = [getattr(error, "status_code", None), getattr(error, "code", None)]
        response = getattr(error, "response", None)
        if response is not None:
            values.append(getattr(response, "status_code", None))
        for value in values:
            try:
                numeric = int(value)
            except (TypeError, ValueError):
                continue
            if 100 <= numeric <= 599:
                return numeric
        return None

    # Parse numeric or HTTP-date Retry-After header from an error response.
    @staticmethod
    def _retry_after(error: Exception) -> float | None:
        response = getattr(error, "response", None)
        headers = getattr(response, "headers", None)
        if not headers:
            headers = getattr(error, "headers", None)
        if not headers:
            return None
        value = headers.get("Retry-After") or headers.get("retry-after")
        if value is None:
            return None
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            try:
                retry_at = parsedate_to_datetime(str(value))
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=UTC)
                return max(0.0, (retry_at - datetime.now(UTC)).total_seconds())
            except (TypeError, ValueError, OverflowError):
                return None

    # Detect project-wide quota exhaustion in error details so failover does not retry sibling keys.
    @staticmethod
    def _project_quota(error: Exception) -> bool:
        details = getattr(error, "details", None)
        message = getattr(error, "message", "")
        evidence = f"{details!r} {message!r}".lower()
        return (
            "consumer" in evidence
            or "quota_metric" in evidence
            or ("project" in evidence and "quota" in evidence)
        )

    # Increment per-key request, success/failure, and elapsed duration counters.
    def _record(
        self,
        key_id: str,
        *,
        failure: bool = False,
        success: bool = False,
        duration_ms: float = 0.0,
    ) -> None:
        with self._lock:
            metric = self._metrics[key_id]
            metric["requests"] += 1
            metric["failures"] += int(failure)
            metric["successes"] += int(success)
            metric["duration_ms"] += duration_ms

    # Increment retry counter for a key.
    def _record_retry(self, key_id: str) -> None:
        with self._lock:
            self._metrics[key_id]["retries"] += 1

    # Increment failover counter when switching away from a key.
    def _record_failover(self, key_id: str) -> None:
        with self._lock:
            self._metrics[key_id]["failovers"] += 1

    # Return elapsed milliseconds since a monotonic start timestamp.
    def _elapsed_ms(self, started: float) -> float:
        return round((self._monotonic() - started) * 1000, 1)

    # Emit structured completion log with key identifier (never the secret) and outcome.
    def _log_final(
        self,
        operation: str,
        key_id: str,
        category: str,
        retries: int,
        failovers: int,
        started: float,
        success: bool,
    ) -> None:
        logger.info(
            "Gemini request complete operation=%s key_id=%s status_category=%s "
            "retry_count=%d failover_count=%d duration_ms=%.1f final=%s",
            operation,
            key_id,
            category,
            retries,
            failovers,
            self._elapsed_ms(started),
            "success" if success else "failure",
        )


gemini_key_manager = GeminiKeyManager()
