"""OpenAI-through-LangChain task example; requires OPENAI_API_KEY for real use."""

import asyncio
import os

from forge.ai.models import ModelRequest
from forge.ai.providers.openai_langchain import LangChainOpenAIProvider, OpenAISettings
from forge.ai.service import AIService
from forge.core.task.context import TaskContext


async def main() -> None:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise SystemExit("Set OPENAI_API_KEY to run the real OpenAI example")
    provider = LangChainOpenAIProvider(OpenAISettings(api_key=api_key))
    service = AIService(provider)

    async def summarize(context: TaskContext) -> dict[str, object]:
        response = await service.generate(
            ModelRequest(
                system_prompt="Return a concise research summary as plain text.",
                prompt=str(context.input["query"]),
                max_output_tokens=300,
            )
        )
        return {
            "summary": response.content,
            "provider": response.provider,
            "model": response.model,
            "usage": {
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
                "total_tokens": response.usage.total_tokens,
            },
        }

    result = await summarize(
        TaskContext.create("ai-example", {"query": "Explain durable workflow execution"}, {})
    )
    print(result)


if __name__ == "__main__":
    asyncio.run(main())
