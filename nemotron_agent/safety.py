"""Path rules: what the agent may see and touch."""

from pathlib import Path

IGNORED_DIRS = {
    ".git", ".hg", ".svn", ".venv", "venv", "node_modules",
    "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build",
    ".next", ".nuxt", ".turbo", ".agent_backups",
}
SENSITIVE_NAMES = {
    ".env", ".env.local", ".env.production", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519",
    "credentials.json", "secrets.json", ".npmrc", ".pypirc", ".netrc", ".git-credentials",
}
SENSITIVE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".keystore"}
SOURCE_SUFFIXES = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".json",
    ".md", ".txt", ".toml", ".yaml", ".yml", ".ini", ".cfg", ".html",
    ".css", ".scss", ".sql", ".sh", ".ps1", ".bat", ".xml", ".java",
    ".kt", ".cs", ".cpp", ".c", ".h", ".hpp", ".go", ".rs", ".php",
    ".rb", ".swift", ".dart", ".vue", ".svelte",
}


def is_sensitive(path: Path) -> bool:
    name = path.name.lower()
    return name in SENSITIVE_NAMES or path.suffix.lower() in SENSITIVE_SUFFIXES or name.startswith(".env")


def is_ignored(path: Path, root: Path | None = None) -> bool:
    """True if any folder in the path is ignored.

    Pass ``root`` so only the part *inside* the project is checked. Otherwise a project that
    lives under e.g. ``C:\\build\\myapp`` would be treated as entirely ignored.
    """
    parts = path.relative_to(root).parts if root is not None else path.parts
    return any(part.lower() in IGNORED_DIRS for part in parts)


def safe_project_path(root: Path, relative: str) -> Path:
    """Resolve ``relative`` inside ``root`` or raise ValueError."""
    root_resolved = root.resolve()
    candidate = (root_resolved / relative).resolve()
    try:
        inside = candidate.relative_to(root_resolved)
    except ValueError:
        raise ValueError("Path is outside the selected project.") from None
    if is_ignored(candidate, root_resolved) or any(is_sensitive(Path(p)) for p in inside.parts):
        raise ValueError("This path is excluded for safety.")
    return candidate
