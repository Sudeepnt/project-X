"""Configuration. Every value comes from the environment (prefix ``PX_``) or a ``.env`` file.

Defaults are safe for local development only. ``Settings.validate_for_production`` refuses to
start a staging/production process with development secrets or insecure cookies.
"""

from __future__ import annotations

import base64
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET = "dev-only-secret-key-not-for-production-00000000"  # noqa: S105
# 32 bytes, base64. Development only: production must supply its own key (or a KMS key id).
_DEV_VAULT_KEY = base64.b64encode(b"projectx-dev-vault-master-key-32").decode()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PX_", env_file=(".env", "../.env"), env_file_encoding="utf-8", extra="ignore"
    )

    env: Literal["dev", "test", "staging", "prod"] = "dev"
    app_name: str = "Project X"
    base_url: str = "http://localhost:8010"
    # Data region: where this deployment (database, storage, workers) runs, the deployments of other regions, and
    # which regions each model provider may process data in (not listed = no limit). See spine/region.py.
    region: str = "us"
    region_urls: dict[str, str] = {}
    provider_regions: dict[str, list[str]] = {}
    # Proxies allowed to set X-Forwarded-For (comma-separated IPs/CIDRs). "*" only if the API is unreachable
    # except through your proxy.
    forwarded_allow_ips: str = "127.0.0.1"
    web_url: str = "http://localhost:5173"
    log_level: str = "INFO"
    log_json: bool = False

    # --- database ---
    database_url: str = "postgresql+asyncpg://projectx:projectx@localhost:5432/projectx"
    db_pool_size: int = 10
    db_max_overflow: int = 10
    db_echo: bool = False

    # --- security ---
    secret_key: SecretStr = SecretStr(_DEV_SECRET)
    # Earlier values of secret_key, newest first: what they signed stays good after a change (see kernel/keys.py).
    # Never drop the last one: stored hashes come from it.
    secret_keys_old: list[SecretStr] = []
    vault_master_key: SecretStr = SecretStr(_DEV_VAULT_KEY)
    session_ttl_days: int = 30
    cookie_secure: bool = False
    cookie_domain: str | None = None
    trusted_origins: list[str] = Field(default_factory=list)
    signup_enabled: bool = True
    auth_signups_per_hour_per_ip: int = 10
    auth_logins_per_15m_per_ip: int = 30
    auth_logins_per_15m_per_email: int = 12
    # Plan for new businesses. Unset: "scale" in development (everything unlocked), "free" elsewhere.
    default_plan: str | None = None

    # --- model gateway: each rung is "provider:model"; providers: offline, anthropic, openai ---
    llm_small: str = "offline:draft-small"
    llm_mid: str = "offline:draft-mid"
    llm_frontier: str = "offline:draft-frontier"
    # Hard jobs only (coding, long multi-step reasoning): a request must set `hard=True` to reach this rung.
    # Recommended: small/mid/frontier on open-weight models behind an OpenAI-compatible server (vLLM, Ollama),
    # and llm_hard = "anthropic:claude-opus-5-5".
    llm_hard: str = "offline:draft-hard"
    # When true, Anthropic models are used only for hard jobs, even if a normal rung names one.
    llm_claude_for_hard_only: bool = True
    anthropic_api_key: SecretStr | None = None
    openai_compat_base_url: str | None = None
    openai_compat_api_key: SecretStr | None = None
    llm_default_daily_cap_usd: float = 2.0
    llm_task_max_steps: int = 30  # model calls one task (a job) may make before it stops and asks
    llm_task_max_usd: float = 0.5  # what one task may spend on models before it stops and asks
    llm_cache_ttl_hours: int = 72
    llm_log_prompts: bool = True
    # --- our own small models (blueprint §8 stage B) ---
    own_model_min_examples: int = 2000  # approved examples before a task type is worth teaching a model
    own_model_pass_rate: float = 0.9  # share of holdout answers that must agree with approved work
    # Optional trace store: a self-hosted Langfuse. Off unless all three are set; prompts leave only if allowed.
    langfuse_host: str | None = None
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_send_prompts: bool = False

    # --- professional desk: the platform's software fee when a professional is used (blueprint §12) ---
    # Zero means no fee. The professional's own fee is separate: they quote it and bill the business themselves.
    desk_fee_review_usd_cents: int = 0  # per item signed (tier 1)
    desk_fee_managed_usd_cents: int = 0  # per month a professional owns a pack (tier 2)
    desk_fee_takeover_usd_cents: int = 0  # per matter concluded (tier 3)

    # --- human help: Project X operators, paid per touch from a prepaid wallet (spine/bench) ---
    help_touch_price_usd_cents: int = 25  # what one Project X touch costs; fixed per wallet at each top-up
    help_topup_usd_cents: list[int] = [1500, 2000, 5000]  # shown when no top-up products are configured yet
    help_backup_after_minutes: int = 120  # the backup operator sees an unclaimed item after this; anyone after 2x

    # --- success share (blueprint §12): a small cut of revenue collected through the platform, with a cap ---
    success_share_bps: int = 0  # 0: off
    success_share_cap_minor: dict[str, int] = {}  # per currency, per month, e.g. {"USD": 50000}

    # --- the village (blueprint §11): matching and talking are free ---
    village_fee_bps: int = 0  # success fee on deals paid through the platform, in basis points of the price (0: none)
    village_open_min_members: int = 0  # at release: about 50; until then searches answer "not open yet"
    village_max_outreach_per_day: int = 20  # the hard cap above any member's own mandate

    # --- email ---
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str | None = None
    smtp_password: SecretStr | None = None
    smtp_starttls: bool = False
    smtp_use_tls: bool = False
    # A self-hosted install whose customers' mail servers are on its own network sets this; a shared one never should.
    allow_private_mail_servers: bool = False
    email_from: str = "Project X <no-reply@projectx.local>"
    # Delivery reports for mail sent from the platform's address (spine/mailbox/platform_bounces.py): the envelope
    # sender they go back to (default: the From address), and the mailbox they are read from (IMAP, optional).
    bounce_address: str | None = None
    ops_email: str | None = None  # who hears that something of ours broke (spine/platform_health.py)
    bounce_imap_host: str | None = None
    bounce_imap_port: int = 993
    bounce_imap_username: str | None = None
    bounce_imap_password: SecretStr | None = None
    # The same reports from a mail provider that sends them only by webhook (spine/mailbox/bounce_webhooks.py):
    # set the one for the provider in use. Postmark's is the password given to its webhook's basic auth.
    resend_webhook_secret: SecretStr | None = None
    postmark_webhook_password: SecretStr | None = None
    sendgrid_webhook_public_key: str | None = None
    mailgun_webhook_signing_key: SecretStr | None = None

    # --- files ---
    blob_dir: str = ".local/blobs"
    # "s3" for any S3-compatible store (AWS S3, Cloudflare R2, MinIO…); needed once you run more than one server.
    blob_backend: Literal["local", "s3"] = "local"
    s3_bucket: str | None = None
    s3_region: str | None = None
    s3_endpoint_url: str | None = None  # leave empty for AWS; e.g. https://<account>.r2.cloudflarestorage.com
    s3_access_key_id: str | None = None
    s3_secret_access_key: SecretStr | None = None
    max_upload_mb: int = 200

    # --- worker ---
    worker_concurrency: int = 4
    worker_poll_interval_s: float = 1.0
    worker_lease_s: int = 120
    scheduler_enabled: bool = True
    # Look outside (new tools, news, prices rising, exchange rates) at free public sources, with general words only.
    world_enabled: bool = True
    daily_cycle_hour_local: int = 6

    # --- platform apps (empty until each platform approves our app) ---
    meta_app_id: str | None = None
    meta_app_secret: SecretStr | None = None
    meta_webhook_verify_token: SecretStr | None = None
    meta_graph_version: str = "v27.0"
    threads_app_id: str | None = None
    threads_app_secret: SecretStr | None = None
    x_client_id: str | None = None
    x_client_secret: SecretStr | None = None
    linkedin_client_id: str | None = None
    linkedin_client_secret: SecretStr | None = None
    linkedin_api_version: str = "202611"  # LinkedIn retires each version after about a year
    # Posting as company pages: turn on once LinkedIn approves the app for the Community Management API.
    linkedin_pages_enabled: bool = False
    tiktok_client_key: str | None = None
    tiktok_client_secret: SecretStr | None = None
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_ads_developer_token: SecretStr | None = None
    google_ads_api_version: str = "v25"  # each version runs about a year (this one until August 2027)
    # Stripe for the businesses' own customers. "Ours" = Stripe Connect: each business gets a connected account.
    stripe_secret_key: SecretStr | None = None
    stripe_connect_webhook_secret: SecretStr | None = None
    stripe_application_fee_bp: int = 0  # the platform's cut of each payment through "ours", in basis points
    # Customer websites: the hostname their CNAME records point at (the web server in front of the app).
    sites_cname_target: str = "sites.projectx.local"
    # The address customer websites are served on (their /s/<name> pages), kept apart from the cockpit's so a
    # customer's site can never read the cockpit's cookies. Unset: the same as base_url, so /s/<name> works locally.
    sites_base_url: str | None = None
    # The platform's own OAuth apps for connected tools, by provider key (see spine/apps/catalog.py), e.g.
    # PX_OAUTH_CLIENT_IDS='{"slack": "123.456"}' and PX_OAUTH_CLIENT_SECRETS='{"slack": "…"}'. Google and
    # Microsoft fall back to google_client_* and microsoft_client_*.
    oauth_client_ids: dict[str, str] = {}
    oauth_client_secrets: dict[str, SecretStr] = {}
    microsoft_client_id: str | None = None
    microsoft_client_secret: SecretStr | None = None
    pinterest_app_id: str | None = None
    pinterest_app_secret: SecretStr | None = None
    telegram_webhook_secret: SecretStr | None = None
    discord_application_id: str | None = None
    discord_public_key: str | None = None
    discord_bot_token: SecretStr | None = None
    discord_client_secret: SecretStr | None = None
    ayrshare_api_key: SecretStr | None = None
    whatsapp_graph_version: str = "v27.0"
    # Approvals from the founder's phone (spine/founder_channels.py). All optional: without them the app and email work.
    # WhatsApp: the platform's own sender (not a business's customer-facing account).
    founder_whatsapp_token: SecretStr | None = None
    founder_whatsapp_number_id: str | None = None
    founder_whatsapp_app_secret: SecretStr | None = None  # checks Meta's signature on inbound messages
    founder_whatsapp_verify_token: SecretStr | None = None  # answers Meta's webhook handshake
    founder_whatsapp_template: str | None = (
        None  # approved template with one body variable, for messages outside the 24 h window
    )
    # Web push (no content travels through the push service): a P-256 key pair in PEM and base64url.
    vapid_private_key: SecretStr | None = None
    vapid_public_key: str | None = None
    vapid_subject: str = "mailto:admin@localhost"
    founder_prompts_per_day: int = 8

    # --- billing (Project X charging its own customers) ---
    dodo_api_key: SecretStr | None = None
    dodo_webhook_secret: SecretStr | None = None
    dodo_environment: Literal["test_mode", "live_mode"] = "test_mode"
    # Dodo product id per paid plan, e.g. PX_DODO_PRODUCT_IDS='{"autopilot":"pdt_…","growth":"pdt_…","scale":"pdt_…"}'
    dodo_product_ids: dict[str, str] = {}
    # One-time Dodo product per wallet top-up amount in cents, e.g. PX_DODO_WALLET_PRODUCT_IDS='{"1500":"pdt_…"}'
    dodo_wallet_product_ids: dict[str, str] = {}
    # Usage meter event name for Scale's share of ad spend (charged in USD; other currencies are flagged).
    dodo_ad_share_event: str = "ad_spend_share"

    @property
    def is_dev(self) -> bool:
        return self.env in ("dev", "test")

    @property
    def new_business_plan(self) -> str:
        return self.default_plan or ("scale" if self.is_dev else "free")

    @property
    def sites_url(self) -> str:
        return (self.sites_base_url or self.base_url).rstrip("/")

    @property
    def secure_cookies(self) -> bool:
        return self.cookie_secure or not self.is_dev

    @model_validator(mode="after")
    def validate_for_production(self) -> Settings:
        if self.is_dev:
            return self
        problems: list[str] = []
        if self.secret_key.get_secret_value() == _DEV_SECRET or len(self.secret_key.get_secret_value()) < 32:
            problems.append("PX_SECRET_KEY must be a unique value of at least 32 characters")
        if any(len(k.get_secret_value()) < 32 for k in self.secret_keys_old):
            problems.append("every value in PX_SECRET_KEYS_OLD must be at least 32 characters")
        if self.vault_master_key.get_secret_value() == _DEV_VAULT_KEY:
            problems.append("PX_VAULT_MASTER_KEY must be set to a production key")
        if not self.base_url.startswith("https://"):
            problems.append("PX_BASE_URL must use https in staging/production")
        if not self.web_url.startswith("https://"):
            problems.append("PX_WEB_URL must use https in staging/production")
        if self.smtp_host in ("localhost", "127.0.0.1", "mailpit"):
            problems.append("PX_SMTP_HOST must point at a real mail provider (sign-up, reset and invites send email)")
        if self.blob_backend == "s3" and not self.s3_bucket:
            problems.append("PX_S3_BUCKET is required when PX_BLOB_BACKEND=s3")
        if problems:
            raise ValueError("Unsafe production configuration: " + "; ".join(problems))
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
