"""Application settings, validated at boot.

All configuration comes from environment variables (see `.env.example`).
Production refuses to boot with missing secrets or test-only switches.
"""

from __future__ import annotations

import base64
from functools import lru_cache
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ConfigError(RuntimeError):
    """Raised when the environment is not safe to boot."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=None, extra="ignore", case_sensitive=False)

    app_env: Literal["development", "test", "production"] = "development"
    app_base_url: str = "http://localhost:8080"
    app_timezone: str = "America/Sao_Paulo"
    log_level: str = "INFO"

    database_url: str = "postgresql+psycopg://junin:junin@localhost:5432/junin"
    redis_url: str = "redis://localhost:6379/0"

    session_secret: str = ""
    session_ttl_hours: int = 24 * 14
    reauth_window_minutes: int = 10
    data_encryption_key: str = ""
    data_encryption_key_version: int = 1
    # Older keys kept for decryption after rotation: "1:base64,2:base64"
    data_encryption_keys_previous: str = ""
    csrf_secret: str = ""
    allowed_origins: str = "http://localhost:8080"
    cookie_secure: bool | None = None

    wa_mode: Literal["disabled", "import", "web"] = "disabled"
    wa_service_token: str = ""
    wa_hmac_key: str = ""
    wa_audio_enabled: bool = False
    wa_ingest_max_skew_seconds: int = 300

    ai_mode: Literal["rules", "provider"] = "rules"
    llm_api_key: str = ""
    llm_base_url: str = ""
    llm_model: str = ""
    llm_timeout_seconds: float = 30.0
    llm_allowed_hosts: str = "api.x.ai"
    ai_daily_token_limit: int = 2_000_000
    # Gemini free tier allows 500 requests/day; stay under it so the day never ends in 429s. 0 = no cap.
    ai_daily_request_limit: int = 450
    ai_monthly_cost_limit_usd: float = 10.0
    ai_cost_per_1k_input_usd: float = 0.0
    ai_cost_per_1k_output_usd: float = 0.0

    # Semantic search (R19, ADR-008): "local" uses the private `embedder` service (nothing leaves
    # the server); "provider" uses an OpenAI-compatible external API (e.g. Gemini) and sends text out.
    embeddings_mode: Literal["disabled", "local", "provider"] = "disabled"
    embeddings_url: str = ""
    embeddings_api_key: str = ""
    embeddings_model: str = ""
    embeddings_dimensions: int | None = None
    embeddings_timeout_seconds: float = 20.0
    embeddings_allowed_hosts: str = "generativelanguage.googleapis.com"

    grok_webhook_enabled: bool = False
    grok_webhook_url: str = ""
    grok_webhook_token: str = ""
    grok_webhook_allowed_hosts: str = ""

    mcp_enabled: bool = False

    # Monitored chats: turn a clear commitment with a due date into a task + reminder without a click.
    auto_actions: bool = False
    auto_actions_min_confidence: float = 0.65
    # WhatsApp: monitor every direct chat (never groups) instead of only the ones picked one by one.
    wa_monitor_all_direct: bool = False

    web_push_enabled: bool = False
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = ""

    transcriber_url: str = ""
    media_dir: str = "/data/media"
    media_max_bytes: int = 15 * 1024 * 1024
    media_max_seconds: int = 600

    tombstone_file: str = "/data/tombstones/tombstones.jsonl"
    backup_dir: str = "/backups"
    backup_encryption_key: str = ""

    retention_messages_days: int = 90
    retention_backups_days: int = 14
    retention_audio_hours: int = 24
    retention_audit_days: int = 180

    analysis_debounce_seconds: int = 15
    analysis_max_wait_seconds: int = 60
    outbox_lease_seconds: int = 120
    scheduler_grace_hours: int = 12

    fixture_mode: bool = Field(default=False)

    @field_validator("app_base_url")
    @classmethod
    def _strip_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @field_validator("embeddings_dimensions", "cookie_secure", mode="before")
    @classmethod
    def _blank_is_unset(cls, v: object) -> object:
        # `.env.example` ships optional keys as `KEY=`; an empty value means "not set", not a parse error.
        return None if isinstance(v, str) and not v.strip() else v

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def secure_cookies(self) -> bool:
        if self.cookie_secure is not None:
            return self.cookie_secure
        return self.app_base_url.startswith("https://")

    @property
    def origins(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def llm_configured(self) -> bool:
        return self.ai_mode == "provider" and bool(self.llm_api_key and self.llm_base_url and self.llm_model)

    @property
    def embeddings_configured(self) -> bool:
        if self.embeddings_mode == "disabled" or not (self.embeddings_url and self.embeddings_model):
            return False
        return bool(self.embeddings_key)

    @property
    def embeddings_key(self) -> str:
        # The local embedder authenticates with the internal service token, like the transcriber.
        return self.embeddings_api_key or (self.wa_service_token if self.embeddings_mode == "local" else "")

    @property
    def embeddings_hosts(self) -> set[str]:
        return {h.strip().lower() for h in self.embeddings_allowed_hosts.split(",") if h.strip()}

    @property
    def push_configured(self) -> bool:
        return self.web_push_enabled and bool(self.vapid_public_key and self.vapid_private_key and self.vapid_subject)

    @property
    def webhook_configured(self) -> bool:
        return self.grok_webhook_enabled and bool(self.grok_webhook_url and self.grok_webhook_token)

    def validate_for_boot(self) -> None:
        problems: list[str] = []
        for name in ("session_secret", "csrf_secret", "data_encryption_key"):
            if len(getattr(self, name)) < 32:
                problems.append(f"{name.upper()} ausente ou curto (mínimo 32 caracteres)")
        if self.data_encryption_key:
            try:
                if len(base64.urlsafe_b64decode(_pad(self.data_encryption_key))) != 32:
                    problems.append("DATA_ENCRYPTION_KEY deve ser base64 de 32 bytes")
            except ValueError:
                problems.append("DATA_ENCRYPTION_KEY inválida (base64)")
        if self.wa_mode == "web" and (len(self.wa_service_token) < 32 or len(self.wa_hmac_key) < 32):
            problems.append("WA_MODE=web exige WA_SERVICE_TOKEN e WA_HMAC_KEY fortes")
        if self.ai_mode == "provider" and self.llm_base_url:
            host = urlparse(self.llm_base_url).hostname or ""
            if host not in self.llm_hosts:
                problems.append("LLM_BASE_URL fora de LLM_ALLOWED_HOSTS")
        if self.embeddings_mode == "provider" and self.embeddings_url:
            if (urlparse(self.embeddings_url).hostname or "").lower() not in self.embeddings_hosts:
                problems.append("EMBEDDINGS_URL fora de EMBEDDINGS_ALLOWED_HOSTS")
            if not self.embeddings_url.startswith("https://"):
                problems.append("EMBEDDINGS_URL de provedor externo deve usar HTTPS")
        if self.embeddings_mode == "local" and self.embeddings_url and not self.embeddings_api_key and len(self.wa_service_token) < 24:
            problems.append("EMBEDDINGS_MODE=local exige WA_SERVICE_TOKEN (autentica o embedder)")
        if self.is_production:
            if self.fixture_mode:
                problems.append("FIXTURE_MODE é proibido em produção")
            if not self.app_base_url.startswith("https://"):
                problems.append("APP_BASE_URL deve usar HTTPS em produção")
            if self.ai_mode == "provider" and not self.llm_base_url.startswith("https://"):
                problems.append("LLM_BASE_URL deve usar HTTPS em produção")
            if self.grok_webhook_enabled and not self.grok_webhook_url.startswith("https://"):
                problems.append("GROK_WEBHOOK_URL deve usar HTTPS em produção")
        if problems:
            raise ConfigError("; ".join(problems))

    @property
    def llm_hosts(self) -> set[str]:
        return {h.strip().lower() for h in self.llm_allowed_hosts.split(",") if h.strip()}

    @property
    def webhook_hosts(self) -> set[str]:
        return {h.strip().lower() for h in self.grok_webhook_allowed_hosts.split(",") if h.strip()}


def _pad(value: str) -> str:
    return value + "=" * (-len(value) % 4)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
