import asyncio
import json
import re
from typing import Any

import httpx

from app.core.errors import LLMResponseError, ProviderTimeoutError, ServiceUnavailableError
from app.core.llm.base import LLMProvider
from app.core.logging import get_logger

logger = get_logger("contractguard.llm.ollama")

_CODE_FENCE_PATTERN = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def _strip_code_fences(value: str) -> str:
    text = value.strip()
    if text.startswith("```"):
        text = _CODE_FENCE_PATTERN.sub("", text).strip()
    return text


def _ollama_schema(schema: Any) -> Any:
    """Convert Gemini-style ``nullable`` hints into JSON Schema type unions."""
    if isinstance(schema, list):
        return [_ollama_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema

    converted: dict[str, Any] = {}
    for key, value in schema.items():
        if key == "nullable":
            continue
        converted[key] = _ollama_schema(value)

    if schema.get("nullable") is True:
        type_value = converted.get("type")
        if isinstance(type_value, str):
            converted["type"] = [type_value, "null"]
        elif isinstance(type_value, list) and "null" not in type_value:
            converted["type"] = [*type_value, "null"]
    return converted


class OllamaLLMProvider(LLMProvider):
    """Local Ollama structured-output provider for air-gapped on-premise deployments.

    Prompts are sent only to the configured local base URL; no contract data
    leaves the local network. The model must emit JSON; callers validate the
    returned data against a Pydantic schema.
    """

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model_name: str = "llama3.1",
        timeout_seconds: float = 45.0,
        max_retries: int = 2,
        max_output_tokens: int = 8192,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model_name = model_name
        self._timeout_seconds = max(1.0, timeout_seconds)
        self._max_retries = max(0, max_retries)
        self._max_output_tokens = max(1, max_output_tokens)
        self._transport = transport

    @property
    def provider_name(self) -> str:
        return "ollama"

    @property
    def model_name(self) -> str:
        return self._model_name

    async def _generate_once(
        self,
        system_instruction: str,
        user_prompt: str,
        response_schema: dict[str, Any] | None,
    ) -> Any:
        payload: dict[str, Any] = {
            "model": self._model_name,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt},
            ],
            "format": _ollama_schema(response_schema) if response_schema else "json",
            "stream": False,
            "options": {"temperature": 0.0, "num_predict": self._max_output_tokens},
        }

        try:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds, transport=self._transport
            ) as client:
                response = await client.post(f"{self._base_url}/api/chat", json=payload)
        except httpx.TimeoutException as exc:
            raise TimeoutError(str(exc)) from exc

        response.raise_for_status()
        try:
            data = response.json()
        except json.JSONDecodeError as exc:
            raise LLMResponseError(
                "Ollama returned malformed JSON.",
                details={"error": str(exc), "response_preview": response.text[:500]},
            ) from exc

        message = data.get("message") if isinstance(data, dict) else None
        raw_text = message.get("content") if isinstance(message, dict) else None
        if not raw_text or not isinstance(raw_text, str):
            raise LLMResponseError(
                "Ollama returned an empty response.",
                details={"response_preview": response.text[:500]},
            )

        try:
            return json.loads(_strip_code_fences(raw_text))
        except json.JSONDecodeError as exc:
            raise LLMResponseError(
                "Ollama returned malformed JSON.",
                details={"error": str(exc), "response_preview": raw_text[:500]},
            ) from exc

    async def generate_structured(
        self,
        *,
        system_instruction: str,
        user_prompt: str,
        response_schema: dict[str, Any] | None = None,
    ) -> Any:
        last_error: Exception | None = None

        for attempt in range(self._max_retries + 1):
            try:
                return await asyncio.wait_for(
                    self._generate_once(system_instruction, user_prompt, response_schema),
                    timeout=self._timeout_seconds,
                )
            except TimeoutError as exc:
                last_error = exc
                logger.warning(
                    "Ollama request timed out after %.1fs (attempt %d/%d)",
                    self._timeout_seconds,
                    attempt + 1,
                    self._max_retries + 1,
                )
            except LLMResponseError as exc:
                last_error = exc
                logger.warning(
                    "Ollama returned unprocessable output (attempt %d/%d): %s",
                    attempt + 1,
                    self._max_retries + 1,
                    exc,
                )
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "Ollama request failed (attempt %d/%d): %s",
                    attempt + 1,
                    self._max_retries + 1,
                    exc,
                )

            if attempt < self._max_retries:
                await asyncio.sleep(min(2.0, 0.5 * (2**attempt)))

        if isinstance(last_error, TimeoutError):
            raise ProviderTimeoutError(
                f"Ollama request exceeded the {self._timeout_seconds:.0f}s timeout after "
                f"{self._max_retries + 1} attempt(s).",
                details={"provider": "ollama", "model": self._model_name},
            ) from last_error
        if isinstance(last_error, LLMResponseError):
            raise last_error
        raise ServiceUnavailableError(
            f"Ollama LLM request failed: {last_error}",
            details={"provider": "ollama", "model": self._model_name},
        ) from last_error
