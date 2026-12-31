"""Central settings. Everything comes from .env (see .env.example)."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # SQLite for local Week-1 dev; set to Railway Postgres URL at deploy (Week 3).
    database_url: str = "sqlite:///./kisaniq.db"

    # data.gov.in — empty falls back to the public rate-limited sample key.
    data_gov_in_api_key: str = ""

    anthropic_api_key: str = ""
    sending_enabled: bool = False
    dry_run: bool = True

    # Secret used to sign the login cookie (HMAC). Empty -> a persistent one is
    # generated in .session_secret so cookies can't be forged. See core.security.
    jwt_secret: str = ""

    # --- Production / deployment ---
    # "development" locally, "production" on the server. Controls docs exposure,
    # secure-cookie enforcement and error verbosity.
    environment: str = "development"

    # Comma-separated hostnames allowed to reach the app (TrustedHost middleware).
    # "*" disables the check — fine behind a platform load balancer.
    allowed_hosts: str = "*"

    # Error monitoring — if set, exceptions are reported to Sentry.
    sentry_dsn: str = ""

    # Behind a reverse proxy / platform LB (Railway, Render, Fly), trust the
    # X-Forwarded-* headers so redirects and client IPs are correct.
    behind_proxy: bool = True

    # --- Admin dashboard auth (HTTP Basic) ---
    # /admin is business-internal. Set these to protect it. If admin_password is
    # empty in production the dashboard is locked (fail closed); in development it
    # stays open for convenience.
    admin_user: str = "admin"
    admin_password: str = ""

    # --- Abuse / DoS limits ---
    rate_limit_enabled: bool = True
    max_upload_mb: int = 6          # cap on photo uploads (disease scan)
    max_question_chars: int = 500   # cap on AI-assistant question length

    # --- OTP login ---
    otp_ttl_seconds: int = 300      # code validity window (5 min)
    otp_max_attempts: int = 5       # wrong tries before a code is burned
    otp_resend_cooldown: int = 30   # seconds between resends to one number
    otp_length: int = 6
    # In development (and when WhatsApp/SMS isn't wired) show the code on-screen so
    # you can test the flow. NEVER leave this true in production.
    otp_dev_expose: bool = True

    # --- WhatsApp Cloud API (OTP + advisory delivery) ---
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() in {"production", "prod"}

    @property
    def allowed_hosts_list(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()] or ["*"]


settings = Settings()
