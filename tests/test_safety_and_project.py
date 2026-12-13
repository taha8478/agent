import os

import pytest

from nemotron_agent.project import read_project_file, scan_project, search_project
from nemotron_agent.safety import is_ignored, safe_project_path


def make(tmp_path, files):
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


def test_path_escape_is_blocked(tmp_path):
    with pytest.raises(ValueError):
        safe_project_path(tmp_path, "../outside.py")
    with pytest.raises(ValueError):
        safe_project_path(tmp_path, str(tmp_path.parent / "x.py"))


@pytest.mark.parametrize("rel", [".env", "sub/.env.local", "keys/server.pem", "node_modules/a.js"])
def test_sensitive_and_ignored_paths_blocked(tmp_path, rel):
    with pytest.raises(ValueError):
        safe_project_path(tmp_path, rel)


def test_project_inside_ignored_looking_folder_still_works(tmp_path):
    """Regression: a project located under .../build/... used to be fully ignored."""
    root = tmp_path / "build" / "proj"
    make(root, {"app.py": "print('hi')"})
    assert scan_project(root) == "app.py"
    assert read_project_file(root, "app.py") == "print('hi')"
    assert not is_ignored(root / "app.py", root)


def test_scan_skips_ignored_and_sensitive(tmp_path):
    make(tmp_path, {
        "a.py": "x", "node_modules/lib.js": "x", ".env": "SECRET=1",
        "cert.pem": "x", "src/b.ts": "x", "image.png": "x",
    })
    assert scan_project(tmp_path).splitlines() == ["a.py", "src/b.ts"]


def test_search_finds_case_insensitive_and_skips_secrets(tmp_path):
    make(tmp_path, {"a.py": "Hello World\n", ".env": "hello=secret", "node_modules/x.js": "hello"})
    result = search_project(tmp_path, "HELLO")
    assert result == "a.py:1: Hello World"
    assert search_project(tmp_path, "nothing-here") == "No matches found."
    assert search_project(tmp_path, "  ") == "Search query is empty."


def test_search_skips_symlinks(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.py").write_text("needle", encoding="utf-8")
    root = tmp_path / "proj"
    root.mkdir()
    try:
        os.symlink(outside / "secret.py", root / "link.py")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not available")
    assert search_project(root, "needle") == "No matches found."


def test_read_rejects_non_utf8_and_large(tmp_path):
    (tmp_path / "bin.py").write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(ValueError):
        read_project_file(tmp_path, "bin.py")
    (tmp_path / "big.py").write_text("x" * 200_000, encoding="utf-8")
    with pytest.raises(ValueError):
        read_project_file(tmp_path, "big.py")
