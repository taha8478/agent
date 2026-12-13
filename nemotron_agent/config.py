"""Central configuration. Override with environment variables or a .env file."""

import os
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent

# Load .env *before* reading any setting below (previously NVIDIA_MODEL in .env was ignored).
load_dotenv(REPO_ROOT / ".env")
load_dotenv()

BASE_URL = os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1")
MODEL = os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3-ultra-550b-a55b")

MAX_TOOL_ROUNDS = 8
MAX_FILE_BYTES = 180_000
MAX_WRITE_BYTES = 500_000
MAX_SCAN_FILES = 350
MAX_SEARCH_HITS = 60
MAX_HISTORY_MESSAGES = 60
MAX_TOOL_OUTPUT_CHARS = 24_000
TEST_TIMEOUT_SECONDS = 300

# Never passed to commands started by the agent.
SECRET_ENV_VARS = {"NVIDIA_API_KEY"}
