"""Provider-agnostic LLM adapter chain with circuit breakers and zero PII."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Literal, Protocol

import httpx

logger = logging.getLogger(__name__)

ProviderName = Literal["groq", "gemini", "openrouter"]


@dataclass(frozen=True, slots=True)
class LLMResponse:
    """Normalized text completion returned by an LLM provider."""

    text: str
    provider: ProviderName
    model: str
    latency_ms: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class LLMProviderError(RuntimeError):
    """Typed provider failure carrying normalized status for logging/circuit breaking."""

    def __init__(
        self,
        message: str,
        *,
        status: Literal["timeout", "rate_limited", "error"],
        provider: str,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.provider = provider
        self.retry_after_seconds = retry_after_seconds


class LLMProvider(Protocol):
    """Minimal contract implemented by LLM provider adapters."""

    name: ProviderName
    model: str

    async def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
        temperature: float,
        timeout_seconds: float,
        json_mode: bool = False,
    ) -> LLMResponse: ...


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    try:
        parsed = float(header_value.strip())
    except ValueError:
        return None
    return max(5.0, min(300.0, parsed))


class _ProviderCircuitBreaker:
    """Trips open after consecutive failures or HTTP 429 so callers fail fast."""

    def __init__(self, *, failure_threshold: int = 3, open_seconds: float = 60.0) -> None:
        self._failure_threshold = failure_threshold
        self._open_seconds = open_seconds
        self._consecutive_failures = 0
        self._open_until = 0.0

    def is_open(self) -> bool:
        return time.monotonic() < self._open_until

    def record_success(self) -> None:
        self._consecutive_failures = 0
        self._open_until = 0.0

    def record_failure(self, *, retry_after_seconds: float | None = None, trip_now: bool = False):
        self._consecutive_failures += 1
        if trip_now or self._consecutive_failures >= self._failure_threshold:
            cooldown = (
                retry_after_seconds if retry_after_seconds is not None else self._open_seconds
            )
            self._open_until = time.monotonic() + max(5.0, min(300.0, cooldown))


class _OpenAICompatAdapter:
    """Shared adapter for OpenAI-compatible chat endpoints (Groq, OpenRouter)."""

    def __init__(
        self,
        *,
        name: ProviderName,
        url: str,
        api_key: str,
        model: str,
        client_getter,
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.name: ProviderName = name
        self.model = model
        self._url = url
        self._api_key = api_key
        self._client_getter = client_getter
        self._extra_headers = extra_headers or {}

    async def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
        temperature: float,
        timeout_seconds: float,
        json_mode: bool = False,
    ) -> LLMResponse:
        started = time.perf_counter()
        payload: dict[str, object] = {
            "model": self.model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self._api_key}", **self._extra_headers}
        client = self._client_getter()
        for attempt in range(2):
            try:
                res = await client.post(
                    self._url,
                    headers=headers,
                    json=payload,
                    timeout=timeout_seconds,
                )
            except (TimeoutError, httpx.TimeoutException) as exc:
                raise LLMProviderError(
                    f"{self.name} request timed out",
                    status="timeout",
                    provider=self.name,
                ) from exc
            except httpx.HTTPError as exc:
                if attempt == 0:
                    await asyncio.sleep(0.1)
                    continue
                raise LLMProviderError(
                    f"{self.name} transport error",
                    status="error",
                    provider=self.name,
                ) from exc

            if res.status_code == 429:
                raise LLMProviderError(
                    f"{self.name} rate limit reached",
                    status="rate_limited",
                    provider=self.name,
                    retry_after_seconds=_parse_retry_after(res.headers.get("Retry-After")),
                )
            if res.status_code in (502, 503) and attempt == 0:
                await asyncio.sleep(0.1)
                continue
            if res.status_code >= 400:
                raise LLMProviderError(
                    f"{self.name} returned HTTP {res.status_code}",
                    status="error",
                    provider=self.name,
                )

            try:
                data = res.json()
                raw_content = data["choices"][0]["message"].get("content")
            except (KeyError, IndexError, TypeError, ValueError) as exc:
                raise LLMProviderError(
                    f"{self.name} returned malformed payload",
                    status="error",
                    provider=self.name,
                ) from exc

            if not isinstance(raw_content, str) or not raw_content.strip():
                raise LLMProviderError(
                    f"{self.name} returned empty content",
                    status="error",
                    provider=self.name,
                )
            text = raw_content.strip()
            usage = data.get("usage") if isinstance(data, dict) else None
            prompt_tokens = (
                int(usage["prompt_tokens"])
                if isinstance(usage, dict) and isinstance(usage.get("prompt_tokens"), int)
                else None
            )
            completion_tokens = (
                int(usage["completion_tokens"])
                if isinstance(usage, dict) and isinstance(usage.get("completion_tokens"), int)
                else None
            )
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            return LLMResponse(
                text=text,
                provider=self.name,
                model=self.model,
                latency_ms=elapsed_ms,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            )

        raise LLMProviderError(
            f"{self.name} failed after retry",
            status="error",
            provider=self.name,
        )


class _GeminiAdapter:
    """Adapter for Google Gemini REST generateContent endpoint (zero user PII)."""

    def __init__(self, *, api_key: str, model: str, client_getter) -> None:
        self.name: ProviderName = "gemini"
        self.model = model
        self._api_key = api_key
        self._client_getter = client_getter

    async def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
        temperature: float,
        timeout_seconds: float,
        json_mode: bool = False,
    ) -> LLMResponse:
        started = time.perf_counter()
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        )
        gen_cfg: dict[str, object] = {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        }
        if json_mode:
            gen_cfg["responseMimeType"] = "application/json"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_cfg,
        }
        client = self._client_getter()
        for attempt in range(2):
            try:
                res = await client.post(
                    url,
                    headers={"x-goog-api-key": self._api_key},
                    json=payload,
                    timeout=timeout_seconds,
                )
            except (TimeoutError, httpx.TimeoutException) as exc:
                raise LLMProviderError(
                    "gemini request timed out",
                    status="timeout",
                    provider=self.name,
                ) from exc
            except httpx.HTTPError as exc:
                if attempt == 0:
                    await asyncio.sleep(0.1)
                    continue
                raise LLMProviderError(
                    "gemini transport error",
                    status="error",
                    provider=self.name,
                ) from exc

            if res.status_code == 429:
                raise LLMProviderError(
                    "gemini rate limit reached",
                    status="rate_limited",
                    provider=self.name,
                    retry_after_seconds=_parse_retry_after(res.headers.get("Retry-After")),
                )
            if res.status_code in (502, 503) and attempt == 0:
                await asyncio.sleep(0.1)
                continue
            if res.status_code >= 400:
                raise LLMProviderError(
                    f"gemini returned HTTP {res.status_code}",
                    status="error",
                    provider=self.name,
                )

            try:
                data = res.json()
                raw_text = data["candidates"][0]["content"]["parts"][0].get("text")
            except (KeyError, IndexError, TypeError, ValueError) as exc:
                raise LLMProviderError(
                    "gemini returned malformed payload",
                    status="error",
                    provider=self.name,
                ) from exc

            if not isinstance(raw_text, str) or not raw_text.strip():
                raise LLMProviderError(
                    "gemini returned empty content",
                    status="error",
                    provider=self.name,
                )
            text = raw_text.strip()
            meta = data.get("usageMetadata") if isinstance(data, dict) else None
            prompt_tokens = (
                int(meta["promptTokenCount"])
                if isinstance(meta, dict) and isinstance(meta.get("promptTokenCount"), int)
                else None
            )
            completion_tokens = (
                int(meta["candidatesTokenCount"])
                if isinstance(meta, dict) and isinstance(meta.get("candidatesTokenCount"), int)
                else None
            )
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            return LLMResponse(
                text=text,
                provider=self.name,
                model=self.model,
                latency_ms=elapsed_ms,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
            )

        raise LLMProviderError("gemini failed after retry", status="error", provider=self.name)


class LLMOrchestrator:
    """Executes configured LLM adapters in fallback order with per-provider circuit breakers."""

    def __init__(
        self,
        *,
        groq_api_key: str = "",
        gemini_api_key: str = "",
        openrouter_api_key: str = "",
        groq_model: str = "openai/gpt-oss-20b",
        gemini_model: str = "gemini-2.5-flash-lite",
        openrouter_model: str = "meta-llama/llama-3.3-70b-instruct:free",
        provider_order: tuple[str, ...] = ("groq", "gemini", "openrouter"),
        transport: httpx.AsyncBaseTransport | None = None,
        custom_providers: list[LLMProvider] | None = None,
    ) -> None:
        self._transport = transport
        self._client: httpx.AsyncClient | None = None
        self._providers: list[LLMProvider] = []
        self._breakers: dict[str, _ProviderCircuitBreaker] = {}

        if custom_providers is not None:
            for provider in custom_providers:
                self._providers.append(provider)
                self._breakers[provider.name] = _ProviderCircuitBreaker()
            return

        available: dict[str, LLMProvider] = {}
        if groq_api_key.strip():
            available["groq"] = _OpenAICompatAdapter(
                name="groq",
                url="https://api.groq.com/openai/v1/chat/completions",
                api_key=groq_api_key.strip(),
                model=groq_model.strip() or "openai/gpt-oss-20b",
                client_getter=self._get_client,
            )
        if gemini_api_key.strip():
            available["gemini"] = _GeminiAdapter(
                api_key=gemini_api_key.strip(),
                model=gemini_model.strip() or "gemini-2.5-flash-lite",
                client_getter=self._get_client,
            )
        if openrouter_api_key.strip():
            available["openrouter"] = _OpenAICompatAdapter(
                name="openrouter",
                url="https://openrouter.ai/api/v1/chat/completions",
                api_key=openrouter_api_key.strip(),
                model=openrouter_model.strip() or "meta-llama/llama-3.3-70b-instruct:free",
                client_getter=self._get_client,
                extra_headers={"X-Title": "Krikbuzz Live"},
            )

        seen: set[str] = set()
        for raw_name in provider_order:
            name = raw_name.strip().lower()
            if name in available and name not in seen:
                self._providers.append(available[name])
                self._breakers[name] = _ProviderCircuitBreaker()
                seen.add(name)

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(transport=self._transport)
        return self._client

    @property
    def configured_providers(self) -> list[str]:
        return [p.name for p in self._providers]

    @property
    def has_providers(self) -> bool:
        return bool(self._providers)

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    async def generate_text(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int,
        temperature: float,
        timeout_seconds: float,
        json_mode: bool = False,
    ) -> LLMResponse | None:
        """Try healthy configured providers in priority order; return `None` if all unavailable."""
        if not self._providers:
            return None

        for provider in self._providers:
            breaker = self._breakers[provider.name]
            if breaker.is_open():
                continue
            try:
                response = await provider.generate_text(
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    timeout_seconds=timeout_seconds,
                    json_mode=json_mode,
                )
                breaker.record_success()
                return response
            except LLMProviderError as exc:
                breaker.record_failure(
                    retry_after_seconds=exc.retry_after_seconds,
                    trip_now=exc.status == "rate_limited",
                )
                logger.warning(
                    "LLM provider failed (provider=%s, status=%s)",
                    provider.name,
                    exc.status,
                )
            except Exception as exc:
                breaker.record_failure()
                logger.warning(
                    "Unexpected LLM error (provider=%s, error=%s)",
                    provider.name,
                    exc.__class__.__name__,
                )
        return None
