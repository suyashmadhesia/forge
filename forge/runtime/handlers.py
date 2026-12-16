"""Explicit loading of trusted application task handlers."""

import importlib
import inspect
from collections.abc import Mapping

from forge.application.scheduler_service import HandlerRegistry


def load_handlers(modules: str) -> HandlerRegistry:
    registry = HandlerRegistry()
    for module_name in (name.strip() for name in modules.split(",")):
        if not module_name:
            continue
        module = importlib.import_module(module_name)
        handlers = getattr(module, "HANDLERS", None)
        if not isinstance(handlers, Mapping):
            raise TypeError(f"{module_name}.HANDLERS must be a mapping of names to handlers")
        for name, handler in handlers.items():
            if (
                not isinstance(name, str)
                or not callable(handler)
                or not inspect.iscoroutinefunction(handler)
            ):
                raise TypeError(f"Handler {name!r} in {module_name} must be an async callable")
            registry.register(name, handler)
    return registry
