import pytest

from nemotron_agent.projectconfig import ConfigError, ProjectConfig, load_project_config


def test_missing_file_gives_defaults(project):
    assert load_project_config(project) == ProjectConfig()


def test_full_config(project, make):
    make(
        project,
        {
            ".nemotron.toml": """
[agent]
instructions = "  Use type hints.  "
model = "some/model"
ignore_dirs = ["vendor"]
ignore_globs = ["*.min.js"]
sensitive_names = ["vault.txt"]
extra_test_commands = ["make test"]
respect_gitignore = false
sandbox_image = "my-image"
sandbox_network = "bridge"
"""
        },
    )
    cfg = load_project_config(project)
    assert cfg.instructions == "Use type hints." and cfg.model == "some/model"
    assert cfg.ignore_dirs == ("vendor",) and cfg.extra_test_commands == ("make test",)
    assert (
        cfg.respect_gitignore is False and cfg.sandbox_image == "my-image" and cfg.sandbox_network == "bridge"
    )


@pytest.mark.parametrize(
    "body",
    [
        "[agent\n",
        'agent = "x"',
        "[agent]\ninstructions = 5",
        '[agent]\ninstructions = "' + "x" * 5000 + '"',
        '[agent]\nignore_dirs = "vendor"',
        "[agent]\nignore_dirs = [1]",
        '[agent]\nrespect_gitignore = "yes"',
        '[agent]\nsandbox_network = "host"',
        "[agent]\nmodel = 3",
    ],
)
def test_invalid_config_is_reported(project, make, body):
    make(project, {".nemotron.toml": body})
    with pytest.raises(ConfigError):
        load_project_config(project)
