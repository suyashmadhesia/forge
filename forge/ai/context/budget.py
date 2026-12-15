"""Explicit context size controls for model inputs."""

from forge.ai.models import AIContextBudgetError


def enforce_context_budget(prompt: str, max_characters: int) -> None:
    if max_characters < 1:
        raise ValueError("max_characters must be at least 1")
    if len(prompt) > max_characters:
        raise AIContextBudgetError(
            f"Prompt contains {len(prompt)} characters; limit is {max_characters}"
        )
