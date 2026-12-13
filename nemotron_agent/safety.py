"""Path rules: what the agent may see and touch."""

from __future__ import annotations

from pathlib import Path

import pathspec

DEFAULT_IGNORED_DIRS = frozenset(
    {
        ".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
        ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build", ".next",
        ".nuxt", ".turbo", ".agent_backups",
    }
)  # fmt: skip
DEFAULT_SENSITIVE_NAMES = frozenset(
    {
        ".env", ".env.local", ".env.production", "id_rsa", "id_dsa", "id_ecdsa",
        "id_ed25519", "credentials.json", "secrets.json", ".npmrc", ".pypirc",
        ".netrc", ".git-credentials",
    }
)  # fmt: skip
SENSITIVE_SUFFIXES = frozenset({".pem", ".key", ".p12", ".pfx", ".keystore"})
SOURCE_SUFFIXES = frozenset(
    {
        ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".json", ".md", ".txt",
        ".toml", ".yaml", ".yml", ".ini", ".cfg", ".html", ".css", ".scss", ".sql",
        ".sh", ".ps1", ".bat", ".xml", ".java", ".kt", ".cs", ".cpp", ".c", ".h",
        ".hpp", ".go", ".rs", ".php", ".rb", ".swift", ".dart", ".vue", ".svelte",
    }
)  # fmt: skip
# Readable, but the agent may never modify it (it controls what the agent is allowed to run).
PROTECTED_FILES = frozenset({".nemotron.toml"})


def is_sensitive_name(name: str, extra: frozenset[str] = frozenset()) -> bool:
    lowered = name.lower()
    return (
        lowered in DEFAULT_SENSITIVE_NAMES
        or lowered in extra
        or Path(lowered).suffix in SENSITIVE_SUFFIXES
        or lowered.startswith(".env")
    )


class Rules:
    """Decides which paths inside one project folder are visible to the agent."""

    def __init__(
        self,
        root: Path,
        *,
        ignore_dirs: tuple[str, ...] = (),
        ignore_globs: tuple[str, ...] = (),
        sensitive_names: tuple[str, ...] = (),
        respect_gitignore: bool = True,
    ) -> None:
        self.root = root.resolve()
        self.ignored_dirs = DEFAULT_IGNORED_DIRS | {d.lower() for d in ignore_dirs}
        self.sensitive_names = frozenset(n.lower() for n in sensitive_names)
        lines: list[str] = []
        gitignore = self.root / ".gitignore"
        if respect_gitignore and gitignore.is_file():
            lines += gitignore.read_text(encoding="utf-8", errors="ignore").splitlines()
        lines += list(ignore_globs)
        self._spec = pathspec.GitIgnoreSpec.from_lines(lines) if lines else None

    def is_sensitive(self, path: Path) -> bool:
        return is_sensitive_name(path.name, self.sensitive_names)

    def is_ignored(self, rel: Path, *, is_dir: bool = False) -> bool:
        """``rel`` is relative to the project root (only the part inside the project is checked,
        so a project that lives under e.g. ``C:\\build\\app`` still works)."""
        if any(part.lower() in self.ignored_dirs for part in rel.parts):
            return True
        if self._spec is None:
            return False
        posix = rel.as_posix() + ("/" if is_dir else "")
        return self._spec.match_file(posix)

    def resolve(self, relative: str, *, for_write: bool = False) -> Path:
        """Resolve ``relative`` inside the project or raise ValueError."""
        candidate = (self.root / relative).resolve()
        try:
            inside = candidate.relative_to(self.root)
        except ValueError:
            raise ValueError("Path is outside the selected project.") from None
        if self.is_ignored(inside) or any(
            is_sensitive_name(part, self.sensitive_names) for part in inside.parts
        ):
            raise ValueError("This path is excluded for safety.")
        if for_write and inside.as_posix().lower() in PROTECTED_FILES:
            raise ValueError("This file is protected and can only be edited by the user.")
        return candidate
