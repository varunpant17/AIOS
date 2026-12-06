from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str
    APP_VERSION: str
    APP_DESCRIPTION: str

    DATABASE_URL: str = Field(repr=False)

    SECRET_KEY: str = Field(repr=False)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(gt=0)

    ENVIRONMENT: Literal["development", "test", "production"] = "development"
    DEBUG: bool = False
    CORS_ORIGINS: list[str] = Field(default_factory=list)
    TRUSTED_HOSTS: list[str] = Field(default_factory=list)

    GEMINI_API_KEY: str | None = Field(default=None, repr=False)
    DEFAULT_LLM_MODEL: str = "gemini-flash-latest"
    # Tried in order when the requested model is overloaded, rate limited,
    # timing out, or retired. Duplicates of the requested model are skipped.
    FALLBACK_LLM_MODELS: list[str] = Field(
        default_factory=lambda: ["gemini-flash-latest", "gemini-flash-lite-latest"]
    )
    # Upper bound for a single LLM HTTP request. Without it an overloaded
    # provider can hold a research step open indefinitely.
    LLM_TIMEOUT_SECONDS: float = Field(default=30, gt=0, le=600)
    # After a model fails with an overload/timeout it is skipped for this long
    # (0 disables), so later calls go straight to a model that is working.
    LLM_MODEL_COOLDOWN_SECONDS: float = Field(default=120, ge=0)
    DEFAULT_LLM_PROVIDER: str = "google"

    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        case_sensitive=False,
    )

    @model_validator(mode="after")
    def validate_deployment_security(self):
        if self.ENVIRONMENT != "development" and self.DEBUG:
            raise ValueError("DEBUG must be disabled outside development.")
        if "*" in self.CORS_ORIGINS:
            raise ValueError("CORS_ORIGINS must list explicit origins, not a wildcard.")
        if self.ENVIRONMENT == "production":
            secret = self.SECRET_KEY.strip().casefold()
            placeholders = (
                "change-me", "changeme", "replace", "placeholder", "example",
                "not-for-production", "test-only", "development-only",
            )
            if len(self.SECRET_KEY) < 32 or any(marker in secret for marker in placeholders):
                raise ValueError("Production SECRET_KEY must be a non-placeholder value of at least 32 characters.")
            if not self.TRUSTED_HOSTS or "*" in self.TRUSTED_HOSTS:
                raise ValueError("Production must configure explicit TRUSTED_HOSTS.")
        return self


settings = Settings()
