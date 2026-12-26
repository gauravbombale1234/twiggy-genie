"""Central configuration. Every tunable lives here and is read from env / .env."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    # --- app ---
    app_name: str = "Twiggy Genie"
    environment: Literal["local", "staging", "production"] = "local"
    public_base_url: str = "http://localhost:8000"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # --- data ---
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'twiggy.db').as_posix()}"
    dataset_dir: Path = PROJECT_DIR / "twiggy_genie_v1"

    # --- auth ---
    token_ttl_hours: int = 24 * 7
    enable_eval_token: bool = True  # POST /api/eval/token (required by the grading contract)

    # --- commerce rules ---
    delivery_fee: int = 0  # flat fee in rupees; 0 keeps "under ₹X" equal to the item subtotal
    high_value_threshold: int = 2000  # above this, the user must be asked again
    confirmation_ttl_seconds: int = 300  # preview_order confirmation id lifetime
    max_item_quantity: int = 20
    enforce_open_hours: bool = False  # is_open is authoritative; open_hours optionally enforced too
    avg_speed_kmph: float = 22.0
    road_factor: float = 1.35  # straight line -> road distance
    pickup_buffer_min: int = 5
    max_delivery_km: float = 25.0  # restaurants sit up to ~16 km (road) from city centre

    # --- order simulator ---
    simulator_enabled: bool = True
    simulator_step_seconds: float = 20.0  # time between lifecycle transitions

    # --- LLM ---
    llm_provider: Literal["gemini", "azure_openai"] = "azure_openai"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_fallback_model: str = "gemini-3.5-flash"  # used when the main model is overloaded (5xx)
    llm_max_rpm: int = 14  # client-side limiter; Gemini free tier allows 15 requests/minute
    llm_max_retries: int = 3
    # USD per 1M tokens, for cost reporting in evals (override when you switch models)
    llm_input_cost_per_m: float = 0.30
    llm_output_cost_per_m: float = 2.50
    azure_openai_endpoint: str = ""
    azure_openai_api_key: str = ""
    azure_openai_api_version: str = "2024-10-21"
    azure_openai_deployment: str = ""
    # Leave empty for reasoning deployments (gpt-5, o-series), which reject a temperature
    azure_openai_temperature: float | None = 0.2
    azure_openai_max_retries: int = 8  # 429s carry retry-after; the SDK waits and retries

    @field_validator("azure_openai_temperature", mode="before")
    @classmethod
    def _blank_is_none(cls, v):
        return None if isinstance(v, str) and v.strip().lower() in ("", "none", "null") else v

    # --- MCP transport (DNS-rebinding protection). Add your public host when deploying. ---
    mcp_allowed_hosts: str = "127.0.0.1:*,localhost:*,[::1]:*"
    mcp_allowed_origins: str = "http://127.0.0.1:*,http://localhost:*,http://[::1]:*"

    # --- agent ---
    agent_max_steps: int = 10
    mcp_internal_url: str = "http://127.0.0.1:8000/mcp"  # Genie talks to the MCP server over HTTP

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
