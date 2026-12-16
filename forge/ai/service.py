"""Application-facing AI generation with validation and usage controls."""

from collections.abc import AsyncIterator

from forge.ai.models import (
    AIBudgetExceededError,
    AIStreamInterruptedError,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ModelStreamChunk,
    TokenUsage,
)


class AIService:
    def __init__(self, provider: ModelProvider) -> None:
        self._provider = provider

    async def generate(self, request: ModelRequest) -> ModelResponse:
        self._validate(request)
        response = await self._provider.generate(request)
        self._check_cost(request, response.usage)
        return response

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamChunk]:
        self._validate(request)
        chunks_received = 0
        try:
            async for chunk in self._provider.stream(request):
                if not isinstance(chunk.content, str):
                    raise TypeError("stream chunk content must be text")
                self._check_cost(request, chunk.usage)
                chunks_received += 1
                yield chunk
        except Exception as error:
            if isinstance(error, AIBudgetExceededError):
                raise
            raise AIStreamInterruptedError(
                f"Model stream interrupted by {type(error).__name__}", chunks_received
            ) from error

    @staticmethod
    def _validate(request: ModelRequest) -> None:
        if request.max_output_tokens < 1 or request.max_output_tokens > 100_000:
            raise ValueError("max_output_tokens must be between 1 and 100000")
        if request.max_cost_usd is not None and request.max_cost_usd <= 0:
            raise ValueError("max_cost_usd must be positive")

    @staticmethod
    def _check_cost(request: ModelRequest, usage: TokenUsage) -> None:
        if (
            request.max_cost_usd is not None
            and usage.estimated_cost_usd is not None
            and usage.estimated_cost_usd > request.max_cost_usd
        ):
            raise AIBudgetExceededError("Model response exceeded the configured cost budget")


class FakeModelProvider:
    def __init__(
        self, response: ModelResponse, chunks: list[ModelStreamChunk] | None = None
    ) -> None:
        self._response = response
        self._chunks = chunks
        self.requests: list[ModelRequest] = []

    async def generate(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return self._response

    async def stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamChunk]:
        self.requests.append(request)
        if self._chunks is None:
            yield ModelStreamChunk(self._response.content, self._response.usage, "stop")
            return
        for chunk in self._chunks:
            yield chunk
