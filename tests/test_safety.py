import pytest

from nemotron_agent.safety import Rules, is_sensitive_name


def test_path_escape_is_blocked(project):
    rules = Rules(project)
    with pytest.raises(ValueError, match="outside"):
        rules.resolve("../outside.py")
    with pytest.raises(ValueError, match="outside"):
        rules.resolve(str(project.parent / "x.py"))


@pytest.mark.parametrize(
    "rel", [".env", "sub/.env.local", "keys/server.pem", "node_modules/a.js", ".ssh/id_rsa"]
)
def test_sensitive_and_ignored_paths_blocked(project, rel):
    with pytest.raises(ValueError, match="excluded"):
        Rules(project).resolve(rel)


def test_sensitive_name_helper():
    assert is_sensitive_name(".ENV")
    assert is_sensitive_name("cert.PEM")
    assert not is_sensitive_name("app.py")
    assert is_sensitive_name("mysecret.yaml", frozenset({"mysecret.yaml"}))


def test_project_inside_ignored_looking_folder_still_works(tmp_path, make):
    root = tmp_path / "build" / "proj"
    make(root, {"app.py": "x"})
    assert Rules(root).resolve("app.py").name == "app.py"


def test_gitignore_is_respected(project, make):
    make(
        project,
        {".gitignore": "generated/\n*.log\n!keep.log\n", "generated/a.py": "x", "a.log": "x", "ok.py": "x"},
    )
    rules = Rules(project)
    for rel in ("generated/a.py", "a.log"):
        with pytest.raises(ValueError):
            rules.resolve(rel)
    assert rules.resolve("ok.py")
    assert rules.resolve("keep.log")


def test_gitignore_can_be_disabled_and_extra_rules_apply(project, make):
    make(project, {".gitignore": "ignored.py\n"})
    assert Rules(project, respect_gitignore=False).resolve("ignored.py")
    rules = Rules(
        project, ignore_dirs=("vendor",), ignore_globs=("*.min.js",), sensitive_names=("vault.txt",)
    )
    for rel in ("vendor/x.py", "a.min.js", "vault.txt"):
        with pytest.raises(ValueError):
            rules.resolve(rel)


def test_protected_file_is_readable_but_not_writable(project):
    rules = Rules(project)
    assert rules.resolve(".nemotron.toml")
    with pytest.raises(ValueError, match="protected"):
        rules.resolve(".nemotron.toml", for_write=True)
