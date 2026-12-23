"""Runtime configuration, read from environment variables (and an optional .env)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

_BACKEND_DIR = Path(__file__).resolve().parent.parent

Effort = Literal["low", "medium", "high", "xhigh", "max"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    database_url: str = "postgresql://carbuyer:carbuyer@localhost:5439/carbuyer"

    # auto: use Claude when credentials validate at startup, otherwise offline rules.
    # claude: require Claude and fail fast if it is unreachable.
    # offline: never call a model.
    agent_brain: Literal["auto", "claude", "offline"] = "auto"
    anthropic_model: str = "claude-opus-5-6"
    anthropic_effort: Effort = "low"
    # Re-run a request declined by a safety classifier on Anthropic's recommended fallback model.
    anthropic_fallbacks: bool = True

    web_search: bool = True
    # Search engines to try, in order (see app/research.py). Comma-separated in the environment.
    web_search_engines: str = "duckduckgo,yahoo,startpage,brave,mojeek"
    auto_seed: bool = True
    seed_size: int = 1500
    log_level: str = "INFO"

    @property
    def search_engines(self) -> list[str]:
        return [name.strip() for name in self.web_search_engines.split(",") if name.strip()]


@lru_cache
def get_settings() -> Settings:
    # The Anthropic SDK reads credentials from os.environ, so .env files are loaded
    # into the process environment rather than only into this settings object.
    for env_file in (_BACKEND_DIR / ".env", _BACKEND_DIR.parent / ".env"):
        load_dotenv(env_file, override=False)
    return Settings()
