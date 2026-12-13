"""Optional per-project settings from ``.nemotron.toml`` in the project root."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

CONFIG_NAME = ".nemotron.toml"
MAX_INSTRUCTIONS_CHARS = 4_000


class ConfigError(ValueError):
    """The project's .nemotron.toml is invalid."""


@dataclass(frozen=True)
class ProjectConfig:
    instructions: str = ""
    model: str | None = None
    ignore_dirs: tuple[str, ...] = ()
    ignore_globs: tuple[str, ...] = ()
    sensitive_names: tuple[str, ...] = ()
    extra_test_commands: tuple[str, ...] = ()
    respect_gitignore: bool = True
    sandbox_image: str | None = None
    sandbox_network: str = "none"


def _str_list(table: dict, key: str) -> tuple[str, ...]:
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{CONFIG_NAME}: '{key}' must be a list of strings.")
    return tuple(value)


def load_project_config(root: Path) -> ProjectConfig:
    path = root / CONFIG_NAME
    if not path.is_file():
        return ProjectConfig()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{CONFIG_NAME}: {exc}") from None
    table = data.get("agent", {})
    if not isinstance(table, dict):
        raise ConfigError(f"{CONFIG_NAME}: [agent] must be a table.")

    instructions = table.get("instructions", "")
    if not isinstance(instructions, str):
        raise ConfigError(f"{CONFIG_NAME}: 'instructions' must be a string.")
    if len(instructions) > MAX_INSTRUCTIONS_CHARS:
        raise ConfigError(
            f"{CONFIG_NAME}: 'instructions' is longer than {MAX_INSTRUCTIONS_CHARS} characters."
        )

    respect = table.get("respect_gitignore", True)
    if not isinstance(respect, bool):
        raise ConfigError(f"{CONFIG_NAME}: 'respect_gitignore' must be true or false.")

    network = table.get("sandbox_network", "none")
    if network not in {"none", "bridge"}:
        raise ConfigError(f'{CONFIG_NAME}: \'sandbox_network\' must be "none" or "bridge".')

    optional = {}
    for key in ("model", "sandbox_image"):
        value = table.get(key)
        if value is not None and not isinstance(value, str):
            raise ConfigError(f"{CONFIG_NAME}: '{key}' must be a string.")
        optional[key] = value

    return ProjectConfig(
        instructions=instructions.strip(),
        model=optional["model"],
        ignore_dirs=_str_list(table, "ignore_dirs"),
        ignore_globs=_str_list(table, "ignore_globs"),
        sensitive_names=_str_list(table, "sensitive_names"),
        extra_test_commands=_str_list(table, "extra_test_commands"),
        respect_gitignore=respect,
        sandbox_image=optional["sandbox_image"],
        sandbox_network=network,
    )
