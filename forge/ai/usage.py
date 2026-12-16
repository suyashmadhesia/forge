"""Explicit token/cost aggregation with unavailable costs left unknown."""

from dataclasses import dataclass

from forge.ai.models import TokenUsage


@dataclass(frozen=True, slots=True)
class UsageSummary:
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_usd: float | None
    cost_complete: bool


def summarize_usage(usages: list[TokenUsage]) -> UsageSummary:
    costs = [usage.estimated_cost_usd for usage in usages]
    return UsageSummary(
        input_tokens=sum(usage.input_tokens for usage in usages),
        output_tokens=sum(usage.output_tokens for usage in usages),
        total_tokens=sum(usage.total_tokens for usage in usages),
        estimated_cost_usd=sum(cost for cost in costs if cost is not None) if costs else None,
        cost_complete=all(cost is not None for cost in costs),
    )
