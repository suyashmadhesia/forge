from typing import ClassVar

import pytest

from forge.ai.context.budget import enforce_context_budget
from forge.ai.models import (
    AIContextBudgetError,
    AIToolPermissionError,
    ModelResponse,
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
        async def ainvoke(self, messages: object) -> Result:
            return Result()

    from forge.ai.models import ModelRequest

    provider = LangChainOpenAIProvider(
        OpenAISettings(api_key="test-key"),
        client=Client(),
    )
    response = await provider.generate(ModelRequest(prompt="Hello"))

    assert response.content == "Hello"
    assert response.provider == "openai"
    assert response.usage.total_tokens == 6
