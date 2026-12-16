from collections.abc import AsyncIterator
from typing import ClassVar

import pytest

from forge.ai.context.budget import enforce_context_budget
from forge.ai.models import (
    AIBudgetExceededError,
    AIContextBudgetError,
    AIStreamInterruptedError,
    AIToolPermissionError,
    ModelRequest,
    ModelResponse,
    ModelStreamChunk,
    TokenUsage,
)
from forge.ai.providers.openai_langchain import LangChainOpenAIProvider, OpenAISettings
from forge.ai.service import AIService, FakeModelProvider
from forge.ai.tools.registry import ToolDefinition, ToolRegistry
from forge.core.task.context import TaskContext


async def test_fake_provider_supports_structured_ai_task() -> None:
    provider = FakeModelProvider(
        ModelResponse(
            content="",
            structured_output={"summary": "Durable summary"},
            usage=TokenUsage(10, 5, 15),
            provider="openai",
            model="fake",
        )
    )
    from forge.ai.models import ModelRequest

    response = await AIService(provider).generate(
        ModelRequest(prompt="Summarize", output_schema={"type": "object"})
    )

    assert response.structured_output == {"summary": "Durable summary"}
    assert response.usage.total_tokens == 15
    assert provider.requests[0].prompt == "Summarize"


def test_context_budget_rejects_oversized_prompt() -> None:
    with pytest.raises(AIContextBudgetError):
        enforce_context_budget("too long", max_characters=3)


async def test_tool_registry_enforces_permissions() -> None:
    async def search(context: TaskContext) -> list[str]:
        return []

    registry = ToolRegistry()
    registry.register(
        ToolDefinition(
            name="search",
            handler=search,
            input_schema={"type": "object"},
            permissions=frozenset({"search:read"}),
            timeout_seconds=5,
            idempotent=True,
        )
    )

    assert registry.resolve("search", frozenset({"search:read"})).idempotent
    with pytest.raises(AIToolPermissionError):
        registry.resolve("search", frozenset())


async def test_langchain_adapter_normalizes_text_and_usage_without_network() -> None:
    class Result:
        content = "Hello"
        usage_metadata: ClassVar[dict[str, int]] = {
            "input_tokens": 4,
            "output_tokens": 2,
            "total_tokens": 6,
        }

    class Client:
        bound_max_tokens: int | None = None

        def bind(self, *, max_tokens: int) -> "Client":
            self.bound_max_tokens = max_tokens
            return self

        async def ainvoke(self, messages: object) -> Result:
            return Result()

    from forge.ai.models import ModelRequest

    client = Client()
    provider = LangChainOpenAIProvider(
        OpenAISettings(api_key="test-key"),
        client=client,
    )
    response = await provider.generate(ModelRequest(prompt="Hello", max_output_tokens=17))

    assert response.content == "Hello"
    assert response.provider == "openai"
    assert response.usage.total_tokens == 6
    assert client.bound_max_tokens == 17


async def test_streaming_yields_bounded_chunks_and_usage() -> None:
    response = ModelResponse("", None, TokenUsage(), "fake", "fake")
    provider = FakeModelProvider(
        response,
        [
            ModelStreamChunk("Hello", TokenUsage(2, 1, 3)),
            ModelStreamChunk(" world", TokenUsage(0, 1, 1), "stop"),
        ],
    )

    chunks = [chunk async for chunk in AIService(provider).stream(ModelRequest(prompt="Hello"))]

    assert "".join(chunk.content for chunk in chunks) == "Hello world"
    assert chunks[-1].finish_reason == "stop"


async def test_interrupted_stream_reports_progress_for_retry() -> None:
    class InterruptedProvider(FakeModelProvider):
        async def stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamChunk]:
            yield ModelStreamChunk("partial")
            raise ConnectionError("provider disconnected")

    response = ModelResponse("", None, TokenUsage(), "fake", "fake")
    service = AIService(InterruptedProvider(response))

    with pytest.raises(AIStreamInterruptedError) as error:
        async for _chunk in service.stream(ModelRequest(prompt="Hello")):
            pass

    assert error.value.chunks_received == 1


async def test_cost_budget_rejects_known_overage() -> None:
    response = ModelResponse("expensive", None, TokenUsage(10, 5, 15, 0.02), "fake", "fake")

    with pytest.raises(AIBudgetExceededError):
        await AIService(FakeModelProvider(response)).generate(
            ModelRequest(prompt="Hello", max_cost_usd=0.01)
        )


async def test_tool_invocation_enforces_call_budget() -> None:
    async def search(context: TaskContext) -> list[str]:
        return []

    registry = ToolRegistry()
    registry.register(ToolDefinition("search", search, {}, frozenset(), 5, idempotent=True))
    context = TaskContext.create("execution", {}, {})

    assert await registry.invoke("search", context, frozenset(), 0, max_calls=1) == []
    with pytest.raises(AIToolPermissionError, match="budget exhausted"):
        await registry.invoke("search", context, frozenset(), 1, max_calls=1)
