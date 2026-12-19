"""Configuration. Everything comes from environment variables."""

import os
from collections.abc import Mapping
from dataclasses import dataclass


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    database_url: str
    secret_key: str
    usage_token: str = ""
    cookie_secure: bool = False
    db_pool_max: int = 5
    version: str = "dev"


def load(env: Mapping[str, str] = os.environ) -> Settings:
    missing = [name for name in ("DATABASE_URL", "SECRET_KEY") if not env.get(name)]
    if missing:
        raise ConfigError(f"Missing required environment variables: {', '.join(missing)}")
    if len(env["SECRET_KEY"]) < 32:
        raise ConfigError("SECRET_KEY must be at least 32 characters long")
    secure = env.get("COOKIE_SECURE", "false").lower()
    if secure not in ("true", "false"):
        raise ConfigError("COOKIE_SECURE must be true or false")
    try:
        pool_max = int(env.get("DB_POOL_MAX", "5"))
    except ValueError:
        pool_max = 0
    if pool_max < 1:
        raise ConfigError("DB_POOL_MAX must be a whole number of at least 1")
    return Settings(
        database_url=env["DATABASE_URL"],
        secret_key=env["SECRET_KEY"],
        usage_token=env.get("USAGE_TOKEN", ""),
        cookie_secure=secure == "true",
        db_pool_max=pool_max,
        version=env.get("APP_VERSION") or "dev",
    )
