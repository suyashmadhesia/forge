"""Provider-neutral AI requests, responses, and usage records."""

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class ModelRequest:
    prompt: str
    system_prompt: str | None = None
    output_schema: dict[str, Any] | None = None
    max_output_tokens: int = 1000


@dataclass(frozen=True, slots=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float | None = None


@dataclass(frozen=True, slots=True)
class ModelResponse:
    content: str
    structured_output: dict[str, Any] | None
    usage: TokenUsage
    provider: str
    model: str
    metadata: dict[str, Any] = field(default_factory=dict)


class ModelProvider(Protocol):
    async def generate(self, request: ModelRequest) -> ModelResponse: ...


class AIError(Exception):
    code = "AI_PROVIDER_ERROR"


class AIConfigurationError(AIError):
    code = "AI_CONFIGURATION_ERROR"


class AIOutputValidationError(AIError):
    code = "AI_OUTPUT_VALIDATION_ERROR"


class AIContextBudgetError(AIError):
    code = "AI_CONTEXT_BUDGET_EXCEEDED"


class AIToolPermissionError(AIError):
    code = "AI_TOOL_PERMISSION_DENIED"
