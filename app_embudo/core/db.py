import os
import sqlite3
from datetime import datetime
from app_embudo.core.settings import settings


def get_cache_conn():
    db_path = settings.db_cache
    if not os.path.exists(db_path):
        raise FileNotFoundError(
            f"No existe {db_path}. Ejecuta primero: python sync_incremental_embudo.py --full"
        )
    conn = sqlite3.connect(db_path, timeout=15)
    conn.execute("PRAGMA busy_timeout=10000;")
    return conn


def get_config_conn():
    db_path = settings.db_config
    conn = sqlite3.connect(db_path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000;")
    return conn


def atomic_sqlite_backup(src_path: str, dst_path: str) -> bool:
    """Realiza un respaldo consistente en caliente usando la API nativa de SQLite (seguro con WAL)."""
    if not os.path.exists(src_path):
        return False
    os.makedirs(os.path.dirname(os.path.abspath(dst_path)), exist_ok=True)
    tmp_dst = f"{dst_path}.tmp"
    src_conn = sqlite3.connect(src_path, timeout=30)
    dst_conn = sqlite3.connect(tmp_dst, timeout=30)
    try:
        with dst_conn:
            src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()
    os.replace(tmp_dst, dst_path)
    return True


def init_config_db():
    conn = get_config_conn()
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS reglas_clientes_excluidos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patron_cliente TEXT NOT NULL,
            tipo_match TEXT NOT NULL DEFAULT 'CONTIENE',
            cod_asesor_scope TEXT NOT NULL DEFAULT '',
            periodo_desde TEXT NOT NULL DEFAULT '',
            periodo_hasta TEXT NOT NULL DEFAULT '',
            motivo TEXT NOT NULL DEFAULT '',
            activo INTEGER NOT NULL DEFAULT 1,
            creado_en TEXT NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS reglas_productos_especiales (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patron_producto TEXT NOT NULL,
            tipo_match TEXT NOT NULL DEFAULT 'DESCRIPCION',
            etiqueta_campana TEXT NOT NULL DEFAULT 'PROMOCION',
            excluir_de_embudo INTEGER NOT NULL DEFAULT 1,
            rastrear_en_promos INTEGER NOT NULL DEFAULT 1,
            motivo TEXT NOT NULL DEFAULT '',
            activo INTEGER NOT NULL DEFAULT 1,
            creado_en TEXT NOT NULL
        )
        """
    )

    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    if cur.execute("SELECT COUNT(*) FROM reglas_clientes_excluidos").fetchone()[0] == 0:
        cur.executemany(
            """
            INSERT INTO reglas_clientes_excluidos
            (patron_cliente, tipo_match, cod_asesor_scope, periodo_desde, periodo_hasta, motivo, activo, creado_en)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("TRACTO CAMIONES", "CONTIENE", "001", "2026-10", "2026-10", "Facturacion interna Oficina Lima octubre", 1, ahora),
                ("TRACUSA", "CONTIENE", "001", "2026-10", "2026-10", "Facturacion interna Oficina Lima octubre", 1, ahora),
            ],
        )

    if cur.execute("SELECT COUNT(*) FROM reglas_productos_especiales").fetchone()[0] == 0:
        cur.execute(
            """
            INSERT INTO reglas_productos_especiales
            (patron_producto, tipo_match, etiqueta_campana, excluir_de_embudo, rastrear_en_promos, motivo, activo, creado_en)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("PANETON", "DESCRIPCION", "CAMPANA_PANETONES", 1, 1, "Obsequio por compra de aceite/lubricantes", 1, ahora),
        )

    conn.commit()
    conn.close()
