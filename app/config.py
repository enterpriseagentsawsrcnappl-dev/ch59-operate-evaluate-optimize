"""Runtime settings, read from environment variables (12-factor)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OPSREVIEW_", extra="ignore")

    database_url: str | None = None           # None: in-memory store (tests, local demo)
    model_provider: str = "offline"           # "offline" or "bedrock" (report wording only)
    bedrock_model_id: str = "anthropic.claude-3-5-haiku-20241022-v1:0"
    aws_region: str = "us-east-1"
    quality_floor: float = 85.0               # eval pass rate (%) below which a proposal is raised
    latency_ceiling_ms: float = 3000.0        # p95 latency above which a proposal is raised
    cost_growth_limit: float = 0.15           # month-on-month cost growth above which a proposal is raised
    max_proposals: int = 5
    max_agent_steps: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()
