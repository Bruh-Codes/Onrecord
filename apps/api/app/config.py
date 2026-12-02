from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://sme:sme@localhost:5432/sme"
    database_url_sync: str = "postgresql+psycopg://sme:sme@localhost:5432/sme"
    environment: Literal["development", "test", "production"] = "production"
    demo_mode_enabled: bool = False

    redis_url: str = "redis://localhost:6379/0"
    task_always_eager: bool = False

    # Optional semantic pass. Without a provider key, financial extraction
    # stays fully local and unknown structure/concepts remain unclassified.
    openai_api_key: str = ""
    financial_mapping_model: str = "gpt-6-luna"
    ona_model: str = ""
    voice_transcription_model: str = "gpt-transcribe"
    ona_max_questions_per_hour: int = 20
    ona_web_search_enabled: bool = True
    ona_max_web_results: int = 5
    # Search runs server-side before Ona answers; Tavily or Brave is recommended
    # in production, with DuckDuckGo as a fallback.
    tavily_api_key: str = ""
    brave_search_api_key: str = ""

    # Statements whose balances reconcile are accepted without a manual
    # review step; everything else waits for the owner to confirm the rows.
    ai_ingest_auto_confirm_reconciled: bool = True

    @property
    def llm_api_key(self) -> str:
        return self.openai_api_key

    @property
    def agent_model(self) -> str:
        return self.ona_model or self.financial_mapping_model

    @property
    def responses_api_url(self) -> str:
        return "https://api.openai.com/v1/responses"

    def responses_options(self) -> dict:
        return {"store": False, "reasoning": {"effort": "low"}}

    def ona_responses_options(self) -> dict:
        """Slightly higher reasoning for conversational business Q&A."""
        return {"store": False, "reasoning": {"effort": "medium"}}

    # Better Auth (apps/web) issues these tokens via its `jwt` plugin, which
    # defaults to EdDSA/Ed25519 and is verified against its JWKS endpoint —
    # apps/api never holds a shared secret. iss/aud default to the web app's
    # BASE_URL on the Better Auth side; keep these two in sync with it.
    better_auth_jwks_url: str = "http://localhost:3000/api/auth/jwks"
    # Comma-separated exact allowlists support a local web client and the
    # deployed Vercel client without accepting arbitrary issuers.
    better_auth_issuer: str = "http://localhost:3000"
    better_auth_audience: str = "http://localhost:3000"

    # Same Google OAuth client as apps/web's Better Auth (GOOGLE_CLIENT_ID /
    # GOOGLE_CLIENT_SECRET). The worker refreshes the owner's Google token with
    # it so connected spreadsheets keep syncing while the owner is away.
    google_client_id: str = ""
    google_client_secret: str = ""
    sheet_sync_interval_minutes: int = 15

    # Paystack secret keys are encrypted with a key derived from this value
    # before they are stored. Any long random string; set the same value on
    # the api and worker services. Without it, connecting Paystack is refused.
    paystack_key_secret: str = ""
    paystack_api_url: str = "https://api.paystack.co"
    paystack_sync_interval_minutes: int = 5
    # How far back the first sync reads.
    paystack_backfill_days: int = 365

    max_document_size_bytes: int = 25 * 1024 * 1024
    max_documents_per_batch: int = 50

    # Comma-separated browser origins allowed to call this API. The web app
    # calls every endpoint cross-origin with an Authorization header, so this
    # must include its production URL (e.g. https://web-production-1234.up.railway.app).
    cors_allow_origins: str = "http://localhost:3000"

# S3-compatible object store (Agent.md §4: storage sits behind an
    # interface-see app/services/storage/). Local dev default is the
    # docker-compose MinIO. `storage_endpoint_url` deliberately points at
    # whatever the *browser* can reach (not the docker-network hostname):
    # generate_presigned_url() is a local signature computation, it never
    # dials the endpoint, so this only needs to be resolvable by whoever
    # eventually PUTs to the URL-see app/services/storage/s3.py.
    storage_endpoint_url: str = "http://localhost:9000"
    storage_access_key: str = "minioadmin"
    storage_secret_key: str = "minioadmin"
    storage_bucket: str = "sme-documents"
    storage_region: str = "us-east-1"

    # When storage_bucket is unset (e.g. running the API without docker or an
    # object store), the storage backend falls back to a local directory
    # backend instead-see app/services/storage/local.py.
    local_storage_dir: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
