"""Application-facing AI generation with validation and usage controls."""

from forge.ai.models import ModelProvider, ModelRequest, ModelResponse


class AIService:
    def __init__(self, provider: ModelProvider) -> None:
        self._provider = provider

    async def generate(self, request: ModelRequest) -> ModelResponse:
        if request.max_output_tokens < 1 or request.max_output_tokens > 100_000:
            raise ValueError("max_output_tokens must be between 1 and 100000")
        return await self._provider.generate(request)


class FakeModelProvider:
    def __init__(self, response: ModelResponse) -> None:
        self._response = response
        self.requests: list[ModelRequest] = []

    async def generate(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return self._response
