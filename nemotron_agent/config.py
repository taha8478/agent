"""Central configuration. Override with environment variables or a .env file."""

import os
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent

# Load .env *before* reading any setting below.
load_dotenv(REPO_ROOT / ".env")
load_dotenv()


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


BASE_URL = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
MODEL = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")

# Agent loop
MAX_TOOL_ROUNDS = 8
MAX_TOOL_OUTPUT_CHARS = 24_000
MAX_CONTEXT_TOKENS = _int_env("NEMOTRON_MAX_CONTEXT_TOKENS", 100_000)  # rough estimate, not exact

# Reading / searching
MAX_FILE_BYTES = 180_000  # whole-file reads
MAX_RANGE_FILE_BYTES = 5_000_000  # ranged reads (start_line/end_line)
MAX_READ_LINES = 800  # lines returned per read_file call
MAX_LIST_FILES = 350  # files shown in the project listing
MAX_SEARCH_FILES = 5_000
MAX_SEARCH_HITS = 60

# Writing / running
MAX_WRITE_BYTES = 500_000
TEST_TIMEOUT_SECONDS = 300

# API client (the OpenAI SDK retries 429/5xx/timeouts with exponential backoff)
API_MAX_RETRIES = 5
API_TIMEOUT_SECONDS = 120

# Never passed to commands started by the agent.
SECRET_ENV_VARS = {"NVIDIA_API_KEY"}

# Session transcripts live outside the project so they never end up in your repo.
AGENT_HOME = Path(os.getenv("NEMOTRON_AGENT_HOME", Path.home() / ".nemotron-agent"))
