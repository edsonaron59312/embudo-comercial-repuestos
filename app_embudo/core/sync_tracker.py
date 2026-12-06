from datetime import datetime
import os
import time
from typing import Any, Optional

from app_embudo.core.db import get_config_conn
from app_embudo.core.settings import settings

WORKER_ONLINE_THRESHOLD_SEC = 360  # 6 minutos


def init_sync_tracking_tables() -> None:
    conn = get_config_conn()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sync_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_type TEXT NOT NULL,
                periodo TEXT NOT NULL DEFAULT '',
                trigger_source TEXT NOT NULL DEFAULT 'worker',
                started_at TEXT NOT NULL,
                finished_at TEXT DEFAULT '',
                duration_ms INTEGER DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'RUNNING',
                details TEXT DEFAULT '',
                error_msg TEXT DEFAULT ''
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_sync_runs_started ON sync_runs(started_at DESC)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sync_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "INSERT OR IGNORE INTO sync_metadata (key, value, updated_at) VALUES ('last_sync_version', '1', ?)",
            (now_str,),
        )
        conn.commit()
    finally:
        conn.close()


def _upsert_meta(conn, key: str, value: str, now_str: Optional[str] = None) -> None:
    ts = now_str or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """
        INSERT INTO sync_metadata (key, value, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
        """,
        (key, str(value), ts),
    )


def update_worker_heartbeat(pid: Optional[int] = None) -> None:
    init_sync_tracking_tables()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_config_conn()
    try:
        _upsert_meta(conn, "worker_heartbeat_ts", str(int(time.time())), now_str)
        _upsert_meta(conn, "worker_heartbeat_at", now_str, now_str)
        _upsert_meta(conn, "worker_pid", str(pid or os.getpid()), now_str)
        conn.commit()
    finally:
        conn.close()


def start_sync_run(job_type: str, periodo: str = "", trigger_source: str = "worker") -> tuple[int, float]:
    init_sync_tracking_tables()
    t0 = time.perf_counter()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_config_conn()
    try:
        cur = conn.execute(
            """
            INSERT INTO sync_runs (job_type, periodo, trigger_source, started_at, status)
            VALUES (?, ?, ?, ?, 'RUNNING')
            """,
            (job_type, periodo, trigger_source, now_str),
        )
        run_id = int(cur.lastrowid)
        # Retener solo las ultimas 500 ejecuciones para mantener liviana la tabla
        conn.execute(
            "DELETE FROM sync_runs WHERE id NOT IN (SELECT id FROM sync_runs ORDER BY id DESC LIMIT 500)"
        )
        conn.commit()
        return run_id, t0
    finally:
        conn.close()


def finish_sync_run(
    run_id: int,
    t0: float,
    status: str = "SUCCESS",
    details: str = "",
    error_msg: str = "",
    bump_version: bool = True,
    job_type: str = "",
) -> None:
    dur_ms = max(0, int((time.perf_counter() - t0) * 1000))
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_config_conn()
    try:
        conn.execute(
            """
            UPDATE sync_runs
            SET finished_at = ?, duration_ms = ?, status = ?, details = ?, error_msg = ?
            WHERE id = ?
            """,
            (now_str, dur_ms, status, details[:500], error_msg[:1000], run_id),
        )
        if status == "SUCCESS":
            if bump_version:
                row = conn.execute(
                    "SELECT value FROM sync_metadata WHERE key = 'last_sync_version'"
                ).fetchone()
                cur_ver = int(row["value"]) if row and str(row["value"]).isdigit() else 1
                _upsert_meta(conn, "last_sync_version", str(cur_ver + 1), now_str)
            if job_type in ("embudo_mes", "manual_sync"):
                _upsert_meta(conn, "last_embudo_ok_at", now_str, now_str)
            if job_type in ("velocimetro", "embudo_mes", "manual_sync"):
                _upsert_meta(conn, "last_velocimetro_ok_at", now_str, now_str)
        conn.commit()
    finally:
        conn.close()


def get_sync_version() -> int:
    if not os.path.exists(settings.db_config):
        return 0
    try:
        conn = get_config_conn()
        try:
            row = conn.execute(
                "SELECT value FROM sync_metadata WHERE key = 'last_sync_version'"
            ).fetchone()
            return int(row["value"]) if row and str(row["value"]).isdigit() else 1
        finally:
            conn.close()
    except Exception:
        return 0


def get_sync_status_summary(limit_runs: int = 15) -> dict[str, Any]:
    if not os.path.exists(settings.db_config):
        return {
            "last_sync_version": 0,
            "worker_online": False,
            "worker_pid": None,
            "worker_heartbeat_at": None,
            "last_embudo_ok_at": None,
            "last_velocimetro_ok_at": None,
            "recent_runs": [],
        }

    init_sync_tracking_tables()
    conn = get_config_conn()
    try:
        meta_rows = conn.execute("SELECT key, value FROM sync_metadata").fetchall()
        meta = {r["key"]: r["value"] for r in meta_rows}
        runs_rows = conn.execute(
            """
            SELECT id, job_type, periodo, trigger_source, started_at, finished_at,
                   duration_ms, status, details, error_msg
            FROM sync_runs
            ORDER BY id DESC
            LIMIT ?
            """,
            (max(1, min(100, int(limit_runs))),),
        ).fetchall()
    finally:
        conn.close()

    hb_ts = int(meta.get("worker_heartbeat_ts", "0")) if str(meta.get("worker_heartbeat_ts", "")).isdigit() else 0
    worker_online = (int(time.time()) - hb_ts) <= WORKER_ONLINE_THRESHOLD_SEC if hb_ts > 0 else False
    wpid = int(meta["worker_pid"]) if str(meta.get("worker_pid", "")).isdigit() else None
    ver = int(meta.get("last_sync_version", "1")) if str(meta.get("last_sync_version", "")).isdigit() else 1

    return {
        "last_sync_version": ver,
        "worker_online": worker_online,
        "worker_pid": wpid,
        "worker_heartbeat_at": meta.get("worker_heartbeat_at"),
        "last_embudo_ok_at": meta.get("last_embudo_ok_at"),
        "last_velocimetro_ok_at": meta.get("last_velocimetro_ok_at"),
        "recent_runs": [dict(r) for r in runs_rows],
    }
