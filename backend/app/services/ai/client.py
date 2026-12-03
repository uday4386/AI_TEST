"""OpenRouter-compatible chat completions client (docs/ARCHITECTURE.md §10).

Wraps any ``/chat/completions`` endpoint: configurable base URL, API key
(``SecretStr``), model, timeout, bounded retries with exponential backoff,
and token-usage accounting per call. Providers that reject
``response_format`` (JSON mode) are retried once without it.

Never instantiated without configuration: :meth:`AIClient.from_settings`
raises :class:`AIConfigError` when the key or model is missing, and the
endpoints map that to 503 ``ai_not_configured``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings

logger = logging.getLogger(__name__)

RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
BACKOFF_SECONDS = (1.0, 2.0, 4.0, 8.0)

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


class AIConfigError(Exception):
    """The AI provider is not configured (missing key or model)."""


class AIProviderError(Exception):
    """The provider returned an error or was unreachable.

    ``status_code`` mirrors the HTTP status (0 = transport failure,
    504 = timeout) so endpoints can map it to a stable error code.
    """

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass(frozen=True)
class AIUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def merged(self, other: AIUsage) -> AIUsage:
        return AIUsage(
            prompt_tokens=self.prompt_tokens + other.prompt_tokens,
            completion_tokens=self.completion_tokens + other.completion_tokens,
            total_tokens=self.total_tokens + other.total_tokens,
        )


@dataclass(frozen=True)
class AIChatResult:
    content: str
    usage: AIUsage
    model: str | None = None
    finish_reason: str | None = None


def extract_json(text: str) -> Any:
    """Best-effort extraction of a JSON value from model output.

    Tolerates markdown fences and surrounding prose: tries the raw text,
    then fenced blocks, then the outermost ``{...}`` / ``[...]`` span.
    Returns ``None`` when nothing parses (the caller self-heals).
    """
    candidates: list[str] = [text.strip()]
    candidates.extend(match.strip() for match in _FENCE_RE.findall(text))
    for opener, closer in (("{", "}"), ("[", "]")):
        start = text.find(opener)
        end = text.rfind(closer)
        if start != -1 and end > start:
            candidates.append(text[start : end + 1])
    for candidate in candidates:
        if not candidate:
            continue
        try:
            return json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
    return None


class AIClient:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float,
        max_retries: int,
        client: httpx.AsyncClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._timeout = timeout_seconds
        self._max_retries = max(0, max_retries)
        if client is not None:
            self._client = client
        else:
            self._client = httpx.AsyncClient(
                timeout=timeout_seconds, transport=transport
            )

    @classmethod
    def from_settings(
        cls, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> AIClient:
        if settings.ai_api_key is None or not settings.ai_api_key.get_secret_value():
            raise AIConfigError(
                "ATP_AI_API_KEY is not set; AI exploration/generation is "
                "disabled until a key is configured."
            )
        if not settings.ai_model:
            raise AIConfigError(
                "ATP_AI_MODEL is not set; configure an OpenRouter-compatible "
                "model slug (e.g. 'anthropic/claude-3.5-sonnet')."
            )
        return cls(
            base_url=settings.ai_base_url,
            api_key=settings.ai_api_key.get_secret_value(),
            model=settings.ai_model,
            timeout_seconds=settings.ai_request_timeout_seconds,
            max_retries=settings.ai_max_retries,
            transport=transport,
        )

    @property
    def model(self) -> str:
        return self._model

    async def aclose(self) -> None:
        await self._client.aclose()

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        temperature: float = 0.2,
        max_tokens: int = 2000,
        json_mode: bool = True,
        signal: Any | None = None,
    ) -> AIChatResult:
        """One chat completion; raises :class:`AIProviderError` on failure.

        ``signal`` (``asyncio.Event``) lets callers cancel a long run:
        the backoff sleep aborts and the request itself is cancelled.
        """
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        use_json = json_mode
        last_error: AIProviderError | None = None
        for attempt in range(self._max_retries + 1):
            body = dict(payload)
            if use_json:
                body["response_format"] = {"type": "json_object"}
            try:
                response = await self._client.post(
                    f"{self._base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self._api_key}"},
                    json=body,
                )
            except asyncio.CancelledError:
                raise
            except httpx.TimeoutException as exc:
                last_error = AIProviderError(504, "ai_timeout", f"request timed out: {exc}")
            except httpx.TransportError as exc:
                last_error = AIProviderError(0, "ai_unreachable", str(exc))
            else:
                if response.status_code in RETRY_STATUSES:
                    last_error = self._error_from(response)
                elif response.status_code >= 400:
                    error = self._error_from(response)
                    # JSON mode is not universal: one fallback without it.
                    if use_json and "response_format" in error.message.lower():
                        use_json = False
                        continue
                    raise error
                else:
                    return self._parse(response)
            if attempt < self._max_retries:
                await self._sleep(BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS) - 1)], signal)
        raise last_error or AIProviderError(0, "ai_unreachable", "unknown AI failure")

    @staticmethod
    async def _sleep(seconds: float, signal: Any | None) -> None:
        """Interruptible backoff sleep; returns early when ``signal`` is set."""
        if signal is None:
            await asyncio.sleep(seconds)
            return
        try:
            await asyncio.wait_for(signal.wait(), timeout=seconds)
        except TimeoutError:
            pass

    def _error_from(self, response: httpx.Response) -> AIProviderError:
        code = "ai_provider_error"
        message = response.text[:500]
        try:
            body = response.json()
            error = body.get("error")
            if isinstance(error, dict):
                code = str(error.get("code") or code)
                message = str(error.get("message") or message)
            elif isinstance(error, str):
                message = error
        except (json.JSONDecodeError, ValueError):
            pass
        return AIProviderError(response.status_code, code, message)

    def _parse(self, response: httpx.Response) -> AIChatResult:
        body = response.json()
        try:
            choice = body["choices"][0]
            content = choice["message"]["content"]
            finish = choice.get("finish_reason")
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderError(
                502, "ai_malformed_response", "provider returned no choices"
            ) from exc
        usage_body = body.get("usage") or {}
        usage = AIUsage(
            prompt_tokens=int(usage_body.get("prompt_tokens") or 0),
            completion_tokens=int(usage_body.get("completion_tokens") or 0),
            total_tokens=int(usage_body.get("total_tokens") or 0),
        )
        return AIChatResult(
            content=content or "", usage=usage, model=body.get("model"), finish_reason=finish
        )