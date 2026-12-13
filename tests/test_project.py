import os

import pytest

from nemotron_agent import project as proj
from nemotron_agent.project import read_project_file, scan_project, search_project
from nemotron_agent.safety import Rules


def test_scan_skips_ignored_sensitive_and_unknown(project, make):
    make(
        project,
        {"a.py": "x", "node_modules/l.js": "x", ".env": "S=1", "c.pem": "x", "src/b.ts": "x", "i.png": "x"},
    )
    assert scan_project(Rules(project)).splitlines() == ["a.py", "src/b.ts"]


def test_scan_empty_and_truncated(project, make, monkeypatch):
    assert "No source files" in scan_project(Rules(project))
    make(project, {"a.py": "", "b.py": "", "c.py": ""})
    monkeypatch.setattr(proj, "MAX_LIST_FILES", 2)
    assert "truncated" in scan_project(Rules(project))


def test_scan_respects_gitignore(project, make):
    make(project, {".gitignore": "gen/\n", "gen/a.py": "x", "b.py": "x"})
    assert scan_project(Rules(project)) == "b.py"


def test_read_numbers_lines_and_supports_ranges(project, make):
    make(project, {"a.py": "one\ntwo\nthree\nfour\n"})
    rules = Rules(project)
    full = read_project_file(rules, "a.py")
    assert full.startswith("# a.py (lines 1-4 of 4)") and "     3\tthree" in full
    part = read_project_file(rules, "a.py", start_line=2, end_line=3)
    assert "two" in part and "one" not in part and "four" not in part
    assert "four" in read_project_file(rules, "a.py", start_line=4)


def test_read_truncates_long_files_with_continue_hint(project, make, monkeypatch):
    make(project, {"a.py": "\n".join(f"l{i}" for i in range(1, 11))})
    monkeypatch.setattr(proj, "MAX_READ_LINES", 4)
    out = read_project_file(Rules(project), "a.py")
    assert "lines 1-4 of 10" in out and "continue with start_line=5" in out


def test_read_large_file_needs_a_range(project, make, monkeypatch):
    make(project, {"big.py": "x\n" * 100})
    monkeypatch.setattr(proj, "MAX_FILE_BYTES", 50)
    rules = Rules(project)
    with pytest.raises(ValueError, match="start_line"):
        read_project_file(rules, "big.py")
    assert "lines 1-2 of 100" in read_project_file(rules, "big.py", start_line=1, end_line=2)
    monkeypatch.setattr(proj, "MAX_RANGE_FILE_BYTES", 50)
    with pytest.raises(ValueError, match="too large"):
        read_project_file(rules, "big.py", start_line=1, end_line=2)


def test_read_errors(project, make):
    make(project, {"a.py": "one\ntwo\n", "empty.py": ""})
    (project / "bin.py").write_bytes(b"\xff\xfe\x00bad")
    rules = Rules(project)
    assert "empty file" in read_project_file(rules, "empty.py")
    with pytest.raises(ValueError, match="does not exist"):
        read_project_file(rules, "nope.py")
    with pytest.raises(ValueError, match="UTF-8"):
        read_project_file(rules, "bin.py")
    with pytest.raises(ValueError, match="past the end"):
        read_project_file(rules, "a.py", start_line=9)
    with pytest.raises(ValueError, match="end_line"):
        read_project_file(rules, "a.py", start_line=2, end_line=1)
    with pytest.raises(ValueError, match="excluded"):
        read_project_file(rules, ".env")


def test_search_literal_case_and_secrets(project, make):
    make(project, {"a.py": "Hello World\n", ".env": "hello=secret", "node_modules/x.js": "hello"})
    rules = Rules(project)
    assert search_project(rules, "HELLO") == "a.py:1: Hello World"
    assert search_project(rules, "HELLO", case_sensitive=True) == "No matches found."
    assert search_project(rules, "nothing") == "No matches found."
    assert search_project(rules, "  ") == "Search query is empty."


def test_search_regex_and_invalid_regex(project, make):
    make(project, {"a.py": "def foo_1():\ndef bar():\n"})
    rules = Rules(project)
    assert search_project(rules, r"foo_\d", regex=True) == "a.py:1: def foo_1():"
    assert search_project(rules, "a.b", regex=False) == "No matches found."  # literal dot
    with pytest.raises(ValueError, match="regular expression"):
        search_project(rules, "(", regex=True)


def test_search_context_lines_and_merging(project, make):
    make(
        project, {"a.py": "\n".join(["a", "b", "HIT1", "c", "HIT2", "d", "e", "f", "g", "HIT3", "h"]) + "\n"}
    )
    out = search_project(Rules(project), "hit", context_lines=1).splitlines()
    assert out[:5] == ["a.py:2- b", "a.py:3: HIT1", "a.py:4- c", "a.py:5: HIT2", "a.py:6- d"]
    assert out[5] == "--" and out[6:] == ["a.py:9- g", "a.py:10: HIT3", "a.py:11- h"]


def test_search_scope_path(project, make):
    make(project, {"a/x.py": "needle", "b/y.py": "needle", "top.py": "needle"})
    rules = Rules(project)
    assert search_project(rules, "needle", path="a") == "a/x.py:1: needle"
    assert search_project(rules, "needle", path="top.py") == "top.py:1: needle"
    with pytest.raises(ValueError, match="does not exist"):
        search_project(rules, "needle", path="missing")


def test_search_hit_limit(project, make, monkeypatch):
    make(project, {"a.py": "x\n" * 10, "b.py": "x\n" * 10})
    monkeypatch.setattr(proj, "MAX_SEARCH_HITS", 12)
    out = search_project(Rules(project), "x")
    assert out.count("\n") == 12 and out.endswith("... results truncated ...")


def test_search_file_limit_and_big_files(project, make, monkeypatch):
    make(project, {"a.py": "x", "b.py": "x", "c.py": "x"})
    monkeypatch.setattr(proj, "MAX_SEARCH_FILES", 2)
    assert search_project(Rules(project), "x").endswith("results truncated ...")
    monkeypatch.setattr(proj, "MAX_SEARCH_FILES", 99)
    monkeypatch.setattr(proj, "MAX_FILE_BYTES", 0)
    assert search_project(Rules(project), "x") == "No matches found."


def test_search_skips_symlinks(tmp_path, make):
    make(tmp_path / "outside", {"secret.py": "needle"})
    root = tmp_path / "proj"
    root.mkdir()
    try:
        os.symlink(tmp_path / "outside" / "secret.py", root / "link.py")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not available")
    assert search_project(Rules(root), "needle") == "No matches found."
