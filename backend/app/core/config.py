from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "AI Helpdesk"
    # Defaults are for local development only. Real values come from the environment.
    database_url: str = "postgresql+psycopg2://helpdesk:helpdesk@localhost:5433/helpdesk"
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret: str = "dev-only-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    # Comma-separated list of browser origins allowed to call the API
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Chat model (triage and answers). llm_provider is "ollama", "mock" or "off".
    llm_provider: str = "off"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_timeout_seconds: float = 180.0  # CPU inference is slow, especially the first call
    triage_min_confidence: float = 0.6

    # Knowledge base search (Phase 7)
    embedding_provider: str = "mock"  # "ollama" (real model) or "mock" (keyword hashing)
    embedding_model: str = "nomic-embed-text"
    kb_min_similarity: float = 0.5  # tune with scripts.eval_retrieval
    kb_top_k: int = 3
    help_rate_limit_per_minute: int = 10
    draft_rate_limit_per_minute: int = 6

    # Integrations (Phase 9)
    outbox_events: str = (
        "ticket.created,ticket.updated,ticket.resolved,ticket.urgent,ticket.commented,"
        "ticket.self_resolved,ticket.escalated,ticket.sla_warning,ticket.sla_breached"
    )
    webhook_url: str = ""  # empty means the webhook channel is off
    webhook_secret: str = ""  # signs each payload (HMAC)
    webhook_token: str = ""  # shared token header, for Power Automate later
    outbox_poll_seconds: float = 3.0
    outbox_max_attempts: int = 6

    # Email notifications (Phase 9b). An empty smtp_host turns email off.
    smtp_host: str = ""
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = "helpdesk@example.com"
    staff_notify_email: str = ""
    escalation_level1_email: str = ""
    escalation_level2_email: str = ""
    app_base_url: str = "http://localhost:5173"

    # Hardening (Phase 11)
    environment: str = "development"  # set to "production" on a public deployment
    allow_registration: bool = True
    ticket_rate_limit_per_minute: int = 5
    login_rate_limit_per_minute: int = 10
    register_rate_limit_per_minute: int = 10
    ai_can_set_urgent: bool = False  # AI suggests urgent, but a person must confirm it

    # Business calendar and SLA (Phase 14)
    business_timezone: str = "Pacific/Auckland"
    business_start: str = "09:00"
    business_end: str = "17:00"
    business_days: str = "mon,tue,wed,thu,fri"
    # Resolution targets in business days, one per priority. 0.5 is half a working day
    sla_urgent_days: float = 0.5
    sla_high_days: float = 1
    sla_business_days: int = 2  # medium, the default priority
    sla_low_days: float = 5
    sla_warn_fraction: float = 0.25  # "at risk" when this share of the time is left
    sla_auto_escalate: bool = True
    sla_check_seconds: float = 60.0

    # Image uploads (Phase 15)
    upload_dir: str = "/data/uploads"  # a Docker volume inside the container
    upload_max_bytes: int = 5_000_000  # per file, before processing
    upload_max_pixels: int = 16_000_000
    upload_max_dimension: int = 2560  # larger images are scaled down to this
    upload_max_per_ticket: int = 5
    upload_max_total_bytes: int = 500_000_000  # all images together
    upload_rate_limit_per_minute: int = 10
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
