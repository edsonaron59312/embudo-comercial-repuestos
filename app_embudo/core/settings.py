import os
import secrets
import warnings
from dotenv import load_dotenv
from pydantic import BaseModel, Field

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ENV_PATH = os.path.join(BASE_DIR, ".env")
load_dotenv(ENV_PATH)


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "on"}


def _resolve_jwt_secret() -> str:
    secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if secret:
        return secret
    warnings.warn(
        "[SECURITY] JWT_SECRET_KEY no esta definido en .env; se genero una clave efimera en memoria. "
        "Defina JWT_SECRET_KEY en .env para persistir sesiones entre reinicios.",
        RuntimeWarning,
        stacklevel=2,
    )
    return secrets.token_hex(32)


class AppSettings(BaseModel):
    base_dir: str = Field(default=BASE_DIR)
    db_cache: str = Field(
        default_factory=lambda: os.getenv(
            "EMBUDO_DB_CACHE", os.path.join(BASE_DIR, "cache_embudo_spring.db")
        )
    )
    db_config: str = Field(
        default_factory=lambda: os.getenv(
            "EMBUDO_DB_CONFIG", os.path.join(BASE_DIR, "config_negocio.db")
        )
    )
    backup_dir: str = Field(
        default_factory=lambda: os.getenv(
            "EMBUDO_BACKUP_DIR", os.path.join(BASE_DIR, "backups")
        )
    )
    log_dir: str = Field(
        default_factory=lambda: os.getenv(
            "EMBUDO_LOG_DIR", os.path.join(BASE_DIR, "logs")
        )
    )
    meta_xlsx: str = Field(
        default_factory=lambda: os.path.join(BASE_DIR, "META DIARIA.xlsx")
    )
    sync_script: str = Field(
        default_factory=lambda: os.path.join(BASE_DIR, "sync_incremental_embudo.py")
    )
    velocimetro_script: str = Field(
        default_factory=lambda: os.path.join(BASE_DIR, "velocimetro_oficial.py")
    )
    port: int = Field(default_factory=lambda: int(os.getenv("DASH_PORT", "5050")))
    dash_user: str = Field(default_factory=lambda: os.getenv("DASH_USER", "").strip())
    dash_pwd: str = Field(default_factory=lambda: os.getenv("DASH_PWD", "").strip())
    admin_pin: str = Field(default_factory=lambda: os.getenv("ADMIN_PIN", "").strip())
    jwt_secret_key: str = Field(default_factory=_resolve_jwt_secret)
    jwt_previous_secret_key: str = Field(
        default_factory=lambda: os.getenv("JWT_PREVIOUS_SECRET_KEY", "").strip()
    )
    token_ttl_sec: int = Field(
        default_factory=lambda: int(os.getenv("JWT_TTL_SEC", str(60 * 60 * 12)))
    )
    cookie_name: str = Field(default="tc_session")
    disable_auto_sync: bool = Field(
        default_factory=lambda: _env_bool("DISABLE_AUTO_SYNC", False)
    )
    external_etl_worker: bool = Field(
        default_factory=lambda: _env_bool("EXTERNAL_ETL_WORKER", False)
    )
    preload_ram_on_startup: bool = Field(
        default_factory=lambda: _env_bool("PRELOAD_RAM_ON_STARTUP", False)
    )


settings = AppSettings()
