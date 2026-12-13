"""Read-only project inspection: file listing, reading and searching."""

import os
from collections.abc import Iterator
from pathlib import Path

from .config import MAX_FILE_BYTES, MAX_SCAN_FILES, MAX_SEARCH_HITS
from .safety import IGNORED_DIRS, SOURCE_SUFFIXES, is_sensitive, safe_project_path


def iter_source_files(root: Path) -> Iterator[Path]:
    """Yield source files in a stable order, pruning ignored folders *before* descending.

    Symlinked files are skipped so a link cannot expose files outside the project.
    """
    for dirpath, dirnames, filenames in os.walk(root.resolve()):
        dirnames[:] = sorted(d for d in dirnames if d.lower() not in IGNORED_DIRS)
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if path.suffix.lower() not in SOURCE_SUFFIXES:
                continue
            if is_sensitive(path) or path.is_symlink():
                continue
            yield path


def scan_project(root: Path) -> str:
    root = root.resolve()
    lines: list[str] = []
    for path in iter_source_files(root):
        if len(lines) >= MAX_SCAN_FILES:
            lines.append("... scan truncated at file limit ...")
            break
        lines.append(path.relative_to(root).as_posix())
    return "\n".join(lines) if lines else "(No source files found.)"


def read_project_file(root: Path, relative: str) -> str:
    path = safe_project_path(root, relative)
    if not path.is_file():
        raise ValueError("File does not exist.")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"File is too large (limit {MAX_FILE_BYTES} bytes).")
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ValueError("File is not valid UTF-8 text.") from None


def search_project(root: Path, query: str) -> str:
    if not query.strip():
        return "Search query is empty."
    root = root.resolve()
    needle = query.casefold()
    hits: list[str] = []
    for scanned, path in enumerate(iter_source_files(root), 1):
        if scanned > MAX_SCAN_FILES:
            break
        try:
            if path.stat().st_size > MAX_FILE_BYTES:
                continue
            content = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for line_no, line in enumerate(content.splitlines(), 1):
            if needle in line.casefold():
                hits.append(f"{path.relative_to(root).as_posix()}:{line_no}: {line[:240]}")
                if len(hits) >= MAX_SEARCH_HITS:
                    return "\n".join(hits) + "\n... results truncated ..."
    return "\n".join(hits) if hits else "No matches found."
