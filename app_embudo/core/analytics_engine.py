import os
import re
import sqlite3
import threading
import time
from typing import Any, Optional

from app_embudo.core.settings import settings

_ENGINE_LOCK = threading.Lock()
_LAST_INDEXED_PARTITIONS: set[str] = set()


def _table_columns(conn: sqlite3.Connection, table_name: str) -> list[str]:
    return [r[1] for r in conn.execute(f'PRAGMA table_info("{table_name}")').fetchall()]


def _build_aligned_union_view(
    conn: sqlite3.Connection,
    view_name: str,
    prefix: str,
) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE ? ORDER BY name ASC",
        (f"{prefix}_%",),
    ).fetchall()
    tables = [
        r[0]
        for r in rows
        if re.match(rf"^{re.escape(prefix)}_(\d{{4}}_\d{{2}})$", r[0])
    ]
    if not tables:
        return {"view": view_name, "partitions": 0, "columns": 0}

    # Construir superconjunto ordenado de columnas preservando el orden del ultimo mes
    cols_by_tbl: dict[str, list[str]] = {t: _table_columns(conn, t) for t in tables}
    canonical_cols: list[str] = []
    seen: set[str] = set()
    for t in reversed(tables):
        for c in cols_by_tbl[t]:
            if c == "Periodo_Tabla":
                continue
            if c not in seen:
                seen.add(c)
                canonical_cols.append(c)

    selects = []
    for t in tables:
        per = t[len(prefix) + 1 :]
        present = set(cols_by_tbl[t])
        exprs = [f"'{per}' AS \"Periodo_Tabla\""]
        for col in canonical_cols:
            if col in present:
                exprs.append(f'"{col}"')
            else:
                exprs.append(f'NULL AS "{col}"')
        selects.append(f'SELECT {", ".join(exprs)} FROM "{t}"')

    union_sql = " UNION ALL ".join(selects)
    conn.execute(f'DROP VIEW IF EXISTS "{view_name}"')
    conn.execute(f'CREATE VIEW "{view_name}" AS {union_sql}')
    return {"view": view_name, "partitions": len(tables), "columns": len(canonical_cols) + 1}


def ensure_analytical_indexes_and_views(
    db_path: Optional[str] = None,
    force: bool = False,
) -> dict[str, Any]:
    """Garantiza indices analiticos compuestos y vistas canonicas unificadas sobre las particiones mensuales."""
    target_db = db_path or settings.db_cache
    if not os.path.exists(target_db):
        return {"ok": False, "reason": "db_cache_missing"}

    t0 = time.perf_counter()
    with _ENGINE_LOCK:
        conn = sqlite3.connect(target_db, timeout=30)
        try:
            conn.execute("PRAGMA busy_timeout=15000;")
            all_tables = {
                r[0]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            partitions = {
                t
                for t in all_tables
                if re.match(r"^(?:cotizaciones|pedidos|notas_credito)_\d{4}_\d{2}$", t)
            }

            existing_views = {
                r[0]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='view'").fetchall()
            }
            views_ready = {"vw_fact_cotizaciones", "vw_fact_pedidos", "vw_fact_notas_credito"}.issubset(
                existing_views
            )

            if not force and partitions == _LAST_INDEXED_PARTITIONS and views_ready:
                total_idx = conn.execute(
                    "SELECT COUNT(*) FROM sqlite_master WHERE type='index' AND sql IS NOT NULL"
                ).fetchone()[0]
                return {
                    "ok": True,
                    "skipped": True,
                    "partitions": len(partitions),
                    "total_indexes": int(total_idx),
                    "elapsed_ms": int((time.perf_counter() - t0) * 1000),
                }

            created_indexes = 0
            index_specs = [
                ("cotizaciones", [("ase_fecha", ["Cod_Asesor", "Fecha_Cotizacion"]), ("nro", ["Nro_Cotizacion"])]),
                ("pedidos", [("ase_fecha", ["Cod_Asesor", "Fecha_Pedido"]), ("nro", ["Nro_Pedido"]), ("cli", ["Cliente_Nombre"])]),
                ("notas_credito", [("ase_fecha", ["Cod_Asesor", "Fecha_NC"]), ("nro", ["Nro_NC"])]),
            ]

            for t in sorted(partitions):
                cols_present = set(_table_columns(conn, t))
                for prefix, specs in index_specs:
                    if t.startswith(f"{prefix}_"):
                        for suffix, req_cols in specs:
                            if all(c in cols_present for c in req_cols):
                                idx_name = f"idx_{t}_{suffix}"
                                cols_sql = ", ".join(f'"{c}"' for c in req_cols)
                                conn.execute(f'CREATE INDEX IF NOT EXISTS "{idx_name}" ON "{t}" ({cols_sql})')
                                created_indexes += 1

            if "velocimetro_oficial" in all_tables:
                vo_cols = set(_table_columns(conn, "velocimetro_oficial"))
                if {"anno", "mes", "id_vendedor"}.issubset(vo_cols):
                    conn.execute(
                        'CREATE INDEX IF NOT EXISTS "idx_vo_periodo_vend" ON "velocimetro_oficial" ("anno", "mes", "id_vendedor")'
                    )
                    created_indexes += 1

            views_info = [
                _build_aligned_union_view(conn, "vw_fact_cotizaciones", "cotizaciones"),
                _build_aligned_union_view(conn, "vw_fact_pedidos", "pedidos"),
                _build_aligned_union_view(conn, "vw_fact_notas_credito", "notas_credito"),
            ]
            conn.commit()
            _LAST_INDEXED_PARTITIONS.clear()
            _LAST_INDEXED_PARTITIONS.update(partitions)

            total_idx = conn.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='index' AND sql IS NOT NULL"
            ).fetchone()[0]
            return {
                "ok": True,
                "skipped": False,
                "partitions": len(partitions),
                "ensured_indexes": created_indexes,
                "total_indexes": int(total_idx),
                "views": views_info,
                "elapsed_ms": int((time.perf_counter() - t0) * 1000),
            }
        finally:
            conn.close()


def get_analytical_engine_diagnostics() -> dict[str, Any]:
    """Devuelve telemetria del motor de datos (particiones, vistas canonicas, indices y soporte DuckDB)."""
    db_path = settings.db_cache
    duckdb_ver = None
    try:
        import duckdb

        duckdb_ver = getattr(duckdb, "__version__", "installed")
    except Exception:
        duckdb_ver = None

    if not os.path.exists(db_path):
        return {"ok": False, "duckdb_version": duckdb_ver, "db_cache_exists": False}

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=15)
    try:
        views = [
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='view' ORDER BY name"
            ).fetchall()
        ]
        total_idx = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='index' AND sql IS NOT NULL"
        ).fetchone()[0]
        total_tbls = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table'"
        ).fetchone()[0]
        wal_path = f"{db_path}-wal"
        return {
            "ok": True,
            "db_size_mb": round(os.path.getsize(db_path) / (1024 * 1024), 2),
            "wal_size_mb": round(os.path.getsize(wal_path) / (1024 * 1024), 2) if os.path.exists(wal_path) else 0.0,
            "total_tables": int(total_tbls),
            "total_indexes": int(total_idx),
            "canonical_views": views,
            "duckdb_available": bool(duckdb_ver),
            "duckdb_version": duckdb_ver,
        }
    finally:
        conn.close()
