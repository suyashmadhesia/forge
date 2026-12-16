"""Serializable AI result envelopes for durable task outputs and usage events."""

from typing import Any

from forge.ai.models import ModelResponse, TokenUsage
from forge.ai.usage import UsageSummary, summarize_usage


def response_output(response: ModelResponse) -> dict[str, Any]:
    return {
        "content": response.content,
        "structured_output": response.structured_output,
        "provider": response.provider,
        "model": response.model,
        "usage": usage_output(response.usage),
    }


def usage_output(usage: TokenUsage) -> dict[str, Any]:
    return {
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "total_tokens": usage.total_tokens,
        "estimated_cost_usd": usage.estimated_cost_usd,
        "cost_estimated": usage.estimated_cost_usd is not None,
    }


def usage_summary_output(summary: UsageSummary) -> dict[str, Any]:
    return {
        "input_tokens": summary.input_tokens,
        "output_tokens": summary.output_tokens,
        "total_tokens": summary.total_tokens,
        "estimated_cost_usd": summary.estimated_cost_usd,
        "cost_complete": summary.cost_complete,
    }


def extract_usage(output: Any) -> TokenUsage | None:
    if not isinstance(output, dict):
        return None
    value = output.get("usage")
    if not isinstance(value, dict):
        return None
    try:
        return TokenUsage(
            input_tokens=_nonnegative_int(value.get("input_tokens", 0)),
            output_tokens=_nonnegative_int(value.get("output_tokens", 0)),
            total_tokens=_nonnegative_int(value.get("total_tokens", 0)),
            estimated_cost_usd=_optional_cost(value.get("estimated_cost_usd")),
        )
    except (TypeError, ValueError):
        return None


def aggregate_task_outputs(outputs: list[Any]) -> dict[str, Any]:
    usages = [usage for output in outputs if (usage := extract_usage(output)) is not None]
    return usage_summary_output(summarize_usage(usages))


def _nonnegative_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("token counts must be nonnegative integers")
    return int(value)


def _optional_cost(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        raise ValueError("cost must be a nonnegative number or null")
    return float(value)
