import pytest

from nemotron_agent.redact import MARK, contains_mask, redact

# Built at runtime so this file itself never looks like a leaked credential.
SAMPLES = {
    "aws-access-key": "AKIA" + "IOSFODNN7EXAMPLE",
    "github-token": "ghp_" + "a1B2" * 9,
    "slack-token": "xoxb-" + "1234567890-abcdef",
    "anthropic-key": "sk-ant-" + "x" * 30,
    "nvidia-key": "nvapi-" + "Ab1_" * 8,
    "openai-key": "sk-" + "a1B2c3D4" * 5,
    "stripe-key": "sk_live_" + "a1B2c3D4" * 3,
    "google-api-key": "AIza" + "a1B2c3D4" * 4 + "xyz",
    "telegram-bot-token": "123456789:" + "AAFd" * 8 + "xyz",
    "jwt": "eyJhbGciOiJIUzI1NiJ9." + "eyJzdWIiOiIxMjM0NTY3ODkwIn0." + "dozjgNryP4J3jVmNHl0w5N",
}


@pytest.mark.parametrize("name", SAMPLES)
def test_known_token_formats_are_masked(name):
    text, count = redact(f"value = {SAMPLES[name]} # end")
    assert SAMPLES[name] not in text
    assert f"{MARK}{name}]" in text and count == 1


def test_private_key_block_is_masked():
    # Assembled at runtime so scanners do not mistake this test file for a leaked key.
    block = "-----BEGIN RSA " + "PRIVATE KEY-----\nMIIabc\ndef\n-----END RSA " + "PRIVATE KEY-----"
    text, count = redact(f"before\n{block}\nafter")
    assert "MIIabc" not in text and "before" in text and "after" in text and count == 1


def test_assignments_keep_the_key_name():
    text, count = redact('API_KEY = "abcdefgh12345"\n"password": "hunter2hunter2"\ntoken = os.environ["T"]')
    assert 'API_KEY = "[REDACTED:credential]"' in text
    assert '"password": "[REDACTED:credential]"' in text
    assert 'os.environ["T"]' in text and count == 2


def test_normal_code_is_untouched_and_redaction_is_idempotent():
    code = 'def f(token):\n    return token.strip()\nname = "short"\nauthor = "Some Person"\n'
    assert redact(code) == (code, 0)
    once, _ = redact('secret = "abcdefgh12345"')
    assert redact(once) == (once, 0)


def test_contains_mask():
    assert contains_mask("x [REDACTED:jwt] y") and not contains_mask("plain")
