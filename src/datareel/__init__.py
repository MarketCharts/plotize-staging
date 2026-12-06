"""Plotize package."""

from collections.abc import Mapping

__all__ = ["__version__"]

__version__ = "0.1.0"


def compatible_environment(
    values: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Prefer PLOTIZE_* settings while retaining deprecated DATAREEL_* aliases."""
    from os import environ

    source = environ if values is None else values
    legacy = {
        key.replace("DATAREEL_", "PLOTIZE_", 1): value
        for key, value in source.items() if key.startswith("DATAREEL_")
    }
    return {**legacy, **source}


def environment_value(name: str, default: str | None = None) -> str | None:
    """Read a canonical setting; an explicit empty value disables its old alias."""
    return compatible_environment().get(name, default)
