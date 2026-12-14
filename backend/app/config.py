from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Infrastructure
    database_url: str = "sqlite:///./dev.db"

    # Auth
    secret_key: str = "dev-only-change-me"
    token_ttl_hours: int = 12
    admin_email: str = "admin@example.com"
    admin_password: str = "change-me-now"

    # Limits
    default_daily_limit: int = 2000  # tasks per user per rolling 24h (admins exempt)
    max_active_per_user: int = 1500  # queued + running per user (admins exempt)
    max_bulk: int = 1000  # prompts accepted by one bulk request
    task_timeout_s: int = 600
    max_output_tokens: int = 4096

    # Providers
    anthropic_api_key: str = ""
    xai_api_key: str = ""
    claude_model: str = "anthropic/claude-sonnet-5-5"
    grok_model: str = "xai/grok-4.7"
    # Ollama: ollama/llama3.1 + http://localhost:11434
    # vLLM / LM Studio / llama.cpp server: hosted_vllm/<name> or openai/<name> + http://host:8000/v1
    local_model: str = "ollama/llama3.1"
    local_api_base: str = "http://localhost:11434"
    local_api_key: str = ""  # only if your local server requires one
    enable_web_tools: bool = True  # fetch weather / linked pages / web search for the model (see web_tools.py)
    enable_demo_model: bool = True  # echo model so the dashboard works without any LLM

    # "claude-setup" service on the LAN (for example a Mac mini): text Q&A only, one request at a time.
    setup_url: str = ""  # SETUP_URL in .env
    setup_key: str = ""  # SETUP_KEY in .env; the models stay switched off until it is set
    setup_concurrency: int = 1

    # Worker processes per lane = max parallel calls to that provider
    local_concurrency: int = 2
    anthropic_concurrency: int = 6
    xai_concurrency: int = 6


@lru_cache
def get_settings() -> Settings:
    return Settings()
