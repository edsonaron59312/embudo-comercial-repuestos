from collections import OrderedDict
import os
import threading
from typing import Any

from app_embudo.core.settings import settings
from app_embudo.core.sync_tracker import get_sync_version

_RESP_LOCK = threading.Lock()
RESP_CACHE: OrderedDict = OrderedDict()
RESP_CACHE_MAX = 64


def _file_wal_sig(path: str) -> tuple[float, float, int]:
    """Firma sensible a SQLite WAL: detecta escrituras incluso antes del checkpoint."""
    mt_main = round(os.path.getmtime(path), 3) if os.path.exists(path) else 0.0
    wal = f"{path}-wal"
    if os.path.exists(wal):
        return (mt_main, round(os.path.getmtime(wal), 3), os.path.getsize(wal))
    return (mt_main, 0.0, 0)


def version_dbs() -> tuple[Any, ...]:
    mt_xlsx = round(os.path.getmtime(settings.meta_xlsx), 3) if os.path.exists(settings.meta_xlsx) else 0.0
    return (
        _file_wal_sig(settings.db_cache),
        _file_wal_sig(settings.db_config),
        mt_xlsx,
        get_sync_version(),
    )


def get_resp_cache(key: Any) -> Any:
    full_key = (version_dbs(), key)
    with _RESP_LOCK:
        if full_key in RESP_CACHE:
            RESP_CACHE.move_to_end(full_key)
            return RESP_CACHE[full_key]
    return None


def set_resp_cache(key: Any, val: Any) -> Any:
    full_key = (version_dbs(), key)
    with _RESP_LOCK:
        RESP_CACHE[full_key] = val
        RESP_CACHE.move_to_end(full_key)
        while len(RESP_CACHE) > RESP_CACHE_MAX:
            RESP_CACHE.popitem(last=False)
    return val


def clear_resp_cache() -> None:
    with _RESP_LOCK:
        RESP_CACHE.clear()
