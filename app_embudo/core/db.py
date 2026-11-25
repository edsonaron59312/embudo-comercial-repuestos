import os
import sqlite3
from datetime import datetime
from app_embudo.config import DB_CACHE, DB_CONFIG


def get_cache_conn():
    if not os.path.exists(DB_CACHE):
        raise FileNotFoundError(
            f"No existe {DB_CACHE}. Ejecuta primero: python sync_incremental_embudo.py --full"
        )
    return sqlite3.connect(DB_CACHE, timeout=15)


def get_config_conn():
    conn = sqlite3.connect(DB_CONFIG, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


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
