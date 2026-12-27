from collections import OrderedDict
import os
import sqlite3
import threading
import time
from typing import Any

from app_embudo.core.settings import settings

_RESP_LOCK = threading.Lock()
RESP_CACHE: OrderedDict = OrderedDict()
RESP_CACHE_MAX = 192

_CFG_META_LOCK = threading.Lock()
_CFG_META_STATE: dict[str, Any] = {
    "wal_sig": None,
    "last_probe_ts": 0.0,
    "biz_sig": (0, 0, 0, 0.0),
    "sync_ver": 0,
}


def _file_wal_sig(path: str) -> tuple[float, float, int]:
    """Firma sensible a SQLite WAL: detecta escrituras incluso antes del checkpoint."""
    try:
        mt_main = round(os.path.getmtime(path), 3)
    except OSError:
        mt_main = 0.0
    wal = f"{path}-wal"
    try:
        return (mt_main, round(os.path.getmtime(wal), 3), os.path.getsize(wal))
    except OSError:
        # SQLite puede hacer checkpoint y borrar el archivo -wal entre exists() y getmtime().
        return (mt_main, 0.0, 0)


def _probe_config_business_and_sync(db_cfg: str) -> tuple[tuple[Any, ...], int]:
    """Lee unicamente tablas de negocio (reglas + metas) y last_sync_version.

    Ignora escrituras frecuentes de telemetria/heartbeat/actividad de sesion en
    config_negocio.db para que RESP_CACHE no se invalide en cada clic o latido.
    """
    if not db_cfg or not os.path.exists(db_cfg):
        return (0, 0, 0, 0.0), 0
    wal_now = _file_wal_sig(db_cfg)
    now_ts = time.monotonic()
    with _CFG_META_LOCK:
        if _CFG_META_STATE["wal_sig"] == wal_now:
            return _CFG_META_STATE["biz_sig"], _CFG_META_STATE["sync_ver"]
        if (now_ts - float(_CFG_META_STATE["last_probe_ts"])) < 1.5 and _CFG_META_STATE["wal_sig"] is not None:
            return _CFG_META_STATE["biz_sig"], _CFG_META_STATE["sync_ver"]

        c_cli = c_prd = c_met = sync_v = 0
        s_met = 0.0
        try:
            with sqlite3.connect(db_cfg, timeout=5) as conn:
                tbls = {
                    r[0]
                    for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                }
                if "reglas_clientes_excluidos" in tbls:
                    r = conn.execute(
                        "SELECT COUNT(*), COALESCE(SUM(activo), 0), COALESCE(MAX(id), 0) FROM reglas_clientes_excluidos"
                    ).fetchone()
                    c_cli = (int(r[0] or 0), int(r[1] or 0), int(r[2] or 0))
                if "reglas_productos_especiales" in tbls:
                    r = conn.execute(
                        "SELECT COUNT(*), COALESCE(SUM(activo), 0), COALESCE(MAX(id), 0) FROM reglas_productos_especiales"
                    ).fetchone()
                    c_prd = (int(r[0] or 0), int(r[1] or 0), int(r[2] or 0))
                if "metas_asesores_periodo" in tbls:
                    r = conn.execute(
                        "SELECT COUNT(*), ROUND(COALESCE(SUM(meta_venta_usd), 0), 2), ROUND(COALESCE(SUM(meta_mg_pct), 0), 2) FROM metas_asesores_periodo"
                    ).fetchone()
                    c_met = int(r[0] or 0)
                    s_met = (float(r[1] or 0.0), float(r[2] or 0.0))
                if "sync_metadata" in tbls:
                    rv = conn.execute(
                        "SELECT value FROM sync_metadata WHERE key = 'last_sync_version'"
                    ).fetchone()
                    if rv and str(rv[0]).isdigit():
                        sync_v = int(rv[0])
        except Exception:
            return _CFG_META_STATE["biz_sig"], _CFG_META_STATE["sync_ver"]

        biz_sig = (c_cli, c_prd, c_met, s_met)
        _CFG_META_STATE["wal_sig"] = wal_now
        _CFG_META_STATE["last_probe_ts"] = now_ts
        _CFG_META_STATE["biz_sig"] = biz_sig
        _CFG_META_STATE["sync_ver"] = sync_v
        return biz_sig, sync_v


def business_config_sig(db_cfg: str | None = None) -> tuple[Any, ...]:
    target = db_cfg or settings.db_config
    biz_sig, _ = _probe_config_business_and_sync(target)
    return biz_sig


def version_dbs() -> tuple[Any, ...]:
    mt_xlsx = round(os.path.getmtime(settings.meta_xlsx), 3) if os.path.exists(settings.meta_xlsx) else 0.0
    biz_sig, sync_v = _probe_config_business_and_sync(settings.db_config)
    return (
        _file_wal_sig(settings.db_cache),
        biz_sig,
        mt_xlsx,
        sync_v,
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
