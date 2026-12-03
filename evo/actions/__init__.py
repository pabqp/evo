"""Registro modular de acciones de Evo (core, input, web_tools y suite)."""

from evo.actions.core import (
    ACTION_ALIASES,
    ACTION_REGISTRY,
    CORE_ACTION_NAMES,
    execute_action,
    get_actions_prompt_summary,
    register_action,
    resolve_path,
)

__all__ = [
    "ACTION_ALIASES",
    "ACTION_REGISTRY",
    "CORE_ACTION_NAMES",
    "execute_action",
    "get_actions_prompt_summary",
    "register_action",
    "resolve_path",
]
