from __future__ import annotations

import logging
from typing import Any, AsyncIterator, Literal

from google import genai
from google.genai import types
from openai import AsyncOpenAI
import tiktoken

log = logging.getLogger(__name__)


class LLMError(Exception):
    """Upstream LLM call failed (after SDK retries)."""


def text_block(text: str, *, cache: bool = False) -> dict[str, Any]:
    block: dict[str, Any] = {"type": "text", "text": text}
    if cache:
        block["cache_control"] = {"type": "ephemeral"}
    return block


class LLMClient:
    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str,
        max_tokens: int = 2048,
        timeout_s: float = 60.0,
        max_retries: int = 3,
        provider: Literal["gemini", "openai"] = "gemini",
        client: Any | None = None,
    ) -> None:
        if provider not in {"gemini", "openai"}:
            raise ValueError(f"Unsupported LLM provider: {provider}")

        self._provider = provider
        self._model = model
        self._max_tokens = max_tokens

        if provider == "openai":
            self._async_client = client or AsyncOpenAI(
                api_key=api_key,
                timeout=timeout_s,
                max_retries=max_retries,
            )
            self._client = self._async_client
        else:
            self._client = client or genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(
                    timeout=int(timeout_s * 1000),
                ),
            )
            self._async_client = self._client.aio

    @staticmethod
    def _extract_text(content: Any) -> str:

        if isinstance(content, str):
            return content

        if isinstance(content, dict) and content.get("type") == "text":
            return content["text"]

        if isinstance(content, list):
            return "\n".join(
                block["text"]
                for block in content
                if isinstance(block, dict)
                and block.get("type") == "text"
            )

        return str(content)

    def _prepare_messages(
        self,
        messages: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:

        contents = []

        for message in messages:
            role = message["role"]

            if role == "assistant":
                role = "model"

            if role not in {"user", "model"}:
                raise ValueError(f"Unsupported message role: {role}")

            text = self._extract_text(message["content"])

            contents.append({
                "role": role,
                "parts": [{"text": text}],
            })

        return contents

    def _prepare_openai_messages(
        self,
        system: list[dict[str, Any]],
        messages: list[dict[str, Any]],
    ) -> list[dict[str, str]]:
        system_instruction = "\n\n".join(
            self._extract_text(block)
            for block in system
        )
        contents = []
        if system_instruction:
            contents.append({"role": "system", "content": system_instruction})

        for message in messages:
            role = message["role"]
            if role not in {"user", "assistant"}:
                raise ValueError(f"Unsupported message role: {role}")
            contents.append({
                "role": role,
                "content": self._extract_text(message["content"]),
            })

        return contents

    async def stream(
        self,
        *,
        system: list[dict[str, Any]],
        messages: list[dict[str, Any]],
    ) -> AsyncIterator[str]:

        usage = None
        finish_reason = None

        try:
            if self._provider == "openai":
                stream = await self._async_client.chat.completions.create(
                    model=self._model,
                    messages=self._prepare_openai_messages(system, messages),
                    max_completion_tokens=self._max_tokens,
                    stream=True,
                    stream_options={"include_usage": True},
                )

                async for chunk in stream:
                    if chunk.choices:
                        choice = chunk.choices[0]
                        if choice.delta.content:
                            yield choice.delta.content
                        if choice.finish_reason:
                            finish_reason = choice.finish_reason
                    if chunk.usage:
                        usage = chunk.usage
            else:
                system_instruction = "\n\n".join(
                    self._extract_text(block)
                    for block in system
                )
                stream = await self._async_client.models.generate_content_stream(
                    model=self._model,
                    contents=self._prepare_messages(messages),
                    config=types.GenerateContentConfig(
                        system_instruction=system_instruction or None,
                        max_output_tokens=self._max_tokens,
                    ),
                )

                async for chunk in stream:
                    if chunk.text:
                        yield chunk.text

                    if chunk.usage_metadata:
                        usage = chunk.usage_metadata

                    if chunk.candidates:
                        finish_reason = chunk.candidates[0].finish_reason

        except Exception as e:
            log.exception("LLM call failed")
            raise LLMError("LLM call failed") from e

        self._log_usage(usage, finish_reason)

    async def count_tokens(self, text: str) -> int:
        if self._provider == "openai":
            try:
                return len(tiktoken.encoding_for_model(self._model).encode(text))
            except Exception as e:
                log.exception("LLM count_tokens failed")
                raise LLMError("LLM count_tokens failed") from e

        try:
            response = await self._async_client.models.count_tokens(
                model=self._model,
                contents=text,
            )

        except Exception as e:
            log.exception("LLM count_tokens failed")
            raise LLMError("LLM count_tokens failed") from e

        return response.total_tokens

    def _log_usage(
        self,
        usage: Any,
        finish_reason: Any,
    ) -> None:

        if usage is None:
            log.warning("LLM usage metadata unavailable")
            return

        if self._provider == "openai":
            prompt_tokens = usage.prompt_tokens
            completion_tokens = usage.completion_tokens
            prompt_details = getattr(usage, "prompt_tokens_details", None)
            cached_tokens = getattr(prompt_details, "cached_tokens", 0) or 0
            truncated = finish_reason == "length"
        else:
            prompt_tokens = usage.prompt_token_count
            completion_tokens = usage.candidates_token_count
            cached_tokens = usage.cached_content_token_count or 0
            truncated = finish_reason == types.FinishReason.MAX_TOKENS

        log.info(
            "llm usage provider=%s model=%s in=%s out=%s cached=%s finish=%s",
            self._provider,
            self._model,
            prompt_tokens,
            completion_tokens,
            cached_tokens,
            finish_reason,
        )

        if truncated:
            token_limit_name = (
                "max_completion_tokens"
                if self._provider == "openai"
                else "max_output_tokens"
            )
            log.warning(
                "answer truncated at %s=%s",
                token_limit_name,
                self._max_tokens,
            )

    async def close(self) -> None:
        """Close the underlying provider client."""
        if self._provider == "openai":
            await self._async_client.close()
        else:
            await self._client.aio.aclose()
