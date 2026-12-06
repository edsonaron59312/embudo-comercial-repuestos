from collections import deque
from datetime import datetime
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import threading
from typing import Any

from app_embudo.core.settings import settings

_INIT_LOCK = threading.Lock()
_CONFIGURED_LOGGERS: set[str] = set()

SLOW_REQUEST_THRESHOLD_MS = 1500


class JsonLineFormatter(logging.Formatter):
    """Formateador JSON estructurado de una linea por evento para facil auditoria y parseo."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        extra_data = getattr(record, "extra_data", None)
        if isinstance(extra_data, dict):
            payload.update(extra_data)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def _resolve_log_path(channel: str) -> str:
    os.makedirs(settings.log_dir, exist_ok=True)
    filename = "worker.log" if channel == "worker" else "web.log"
    return os.path.join(settings.log_dir, filename)


def get_app_logger(channel: str = "web") -> logging.Logger:
    """Obtiene un logger con rotacion automatica (5 MB x 5 archivos) en `logs/web.log` o `logs/worker.log`."""
    logger_name = f"embudo.{channel}"
    log_path = os.path.abspath(_resolve_log_path(channel))
    cache_key = f"{logger_name}:{log_path}"

    logger = logging.getLogger(logger_name)
    if cache_key in _CONFIGURED_LOGGERS:
        return logger

    with _INIT_LOCK:
        if cache_key in _CONFIGURED_LOGGERS:
            return logger

        logger.setLevel(logging.INFO)
        logger.propagate = False

        # Reemplazar handlers previos si cambio settings.log_dir (ej. en tests aislados)
        for h in list(logger.handlers):
            try:
                h.close()
            except Exception:
                pass
            logger.removeHandler(h)

        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=5 * 1024 * 1024,  # 5 MB por archivo
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setFormatter(JsonLineFormatter())
        logger.addHandler(file_handler)

        _CONFIGURED_LOGGERS.add(cache_key)
        return logger


def log_event(
    channel: str,
    message: str,
    level: str = "INFO",
    **fields: Any,
) -> None:
    logger = get_app_logger(channel)
    lvl = getattr(logging, str(level or "INFO").upper(), logging.INFO)
    logger.log(lvl, message, extra={"extra_data": fields} if fields else None)


def tail_structured_logs(
    channel: str = "web",
    limit: int = 100,
    level_filter: str = "",
    search: str = "",
) -> list[dict[str, Any]]:
    """Lee las ultimas lineas del log rotativo filtrando opcionalmente por nivel o texto."""
    log_path = _resolve_log_path(channel)
    if not os.path.exists(log_path):
        return []

    max_items = max(1, min(500, int(limit or 100)))
    lvl_up = str(level_filter or "").strip().upper()
    q_low = str(search or "").strip().lower()

    # Leer cola amplia del archivo sin cargar megabytes innecesarios
    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
        recent_lines = deque(f, maxlen=max_items * 8)

    items: list[dict[str, Any]] = []
    for raw in reversed(recent_lines):
        line = raw.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except Exception:
            obj = {"ts": "", "level": "RAW", "logger": channel, "msg": line}

        if lvl_up and str(obj.get("level") or "").upper() != lvl_up:
            continue
        if q_low and q_low not in line.lower():
            continue

        items.append(obj)
        if len(items) >= max_items:
            break
    return items
