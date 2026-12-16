"""OpenAI provider implemented through LangChain's async chat model API."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from forge.ai.models import (
    AIConfigurationError,
    AIOutputValidationError,
    ModelRequest,
    ModelResponse,
    ModelStreamChunk,
    TokenUsage,
)


@dataclass(frozen=True, slots=True)
class OpenAISettings:
    api_key: str
    model: str = "gpt-4o-mini"
    timeout_seconds: float = 30
    max_retries: int = 2
    max_context_characters: int = 100_000


class LangChainOpenAIProvider:
    def __init__(self, settings: OpenAISettings, client: Any | None = None) -> None:
        if not settings.api_key:
            raise AIConfigurationError("OPENAI_API_KEY is required")
        self._settings = settings
        if client is None:
            try:
                from langchain_openai import ChatOpenAI
            except ImportError as error:
                raise AIConfigurationError(
                    "Install Forge with the 'ai' extra to use OpenAI LangChain"
                ) from error
            client = ChatOpenAI(
                api_key=settings.api_key,
                model=settings.model,
                timeout=settings.timeout_seconds,
                max_retries=settings.max_retries,
                max_tokens=1000,
            )
        self._client = client

    async def generate(self, request: ModelRequest) -> ModelResponse:
        from forge.ai.context.budget import enforce_context_budget

        enforce_context_budget(request.prompt, self._settings.max_context_characters)
        messages = []
        if request.system_prompt:
            messages.append(("system", request.system_prompt))
        messages.append(("human", request.prompt))
        try:
            async with asyncio.timeout(self._settings.timeout_seconds):
                if request.output_schema is not None:
                    structured_client = self._client.with_structured_output(request.output_schema)
                    result = await structured_client.bind(
                        max_tokens=request.max_output_tokens
                    ).ainvoke(messages)
                else:
                    result = await self._client.bind(max_tokens=request.max_output_tokens).ainvoke(
                        messages
                    )
        except Exception as error:
            raise RuntimeError(
                f"OpenAI LangChain request failed: {type(error).__name__}"
            ) from error

        if request.output_schema is not None:
            if not isinstance(result, dict):
                raise AIOutputValidationError("Structured OpenAI response was not an object")
            content = ""
            structured_output = result
        else:
            content = getattr(result, "content", "")
            if not isinstance(content, str):
                raise AIOutputValidationError("OpenAI response content was not text")
            structured_output = None
        usage = self._usage(getattr(result, "usage_metadata", None))
        return ModelResponse(
            content=content,
            structured_output=structured_output,
            usage=usage,
            provider="openai",
            model=self._settings.model,
        )

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamChunk]:
        from forge.ai.context.budget import enforce_context_budget

        if request.output_schema is not None:
            raise AIOutputValidationError("Structured output does not support streaming")
        enforce_context_budget(request.prompt, self._settings.max_context_characters)
        messages = []
        if request.system_prompt:
            messages.append(("system", request.system_prompt))
        messages.append(("human", request.prompt))
        try:
            async with asyncio.timeout(self._settings.timeout_seconds):
                async for result in self._client.bind(max_tokens=request.max_output_tokens).astream(
                    messages
                ):
                    content = getattr(result, "content", "")
                    if not isinstance(content, str):
                        raise AIOutputValidationError("OpenAI stream content was not text")
                    metadata = getattr(result, "response_metadata", {})
                    finish_reason = (
                        metadata.get("finish_reason") if isinstance(metadata, dict) else None
                    )
                    yield ModelStreamChunk(
                        content=content,
                        usage=self._usage(getattr(result, "usage_metadata", None)),
                        finish_reason=finish_reason if isinstance(finish_reason, str) else None,
                    )
        except AIOutputValidationError:
            raise
        except Exception as error:
            raise RuntimeError(f"OpenAI LangChain stream failed: {type(error).__name__}") from error

    @staticmethod
    def _usage(metadata: Any) -> TokenUsage:
        if not isinstance(metadata, dict):
            return TokenUsage()
        return TokenUsage(
            input_tokens=int(metadata.get("input_tokens", 0)),
            output_tokens=int(metadata.get("output_tokens", 0)),
            total_tokens=int(metadata.get("total_tokens", 0)),
        )
