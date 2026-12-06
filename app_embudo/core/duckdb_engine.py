import os
import sqlite3
import time
from typing import Any

import duckdb
import pandas as pd

from app_embudo.config import ASESORES_REPUESTOS
from app_embudo.core.data_loader import cargar_periodo_en_memoria, obtener_historico_seguro
from app_embudo.core.security import DataScope
from app_embudo.core.settings import settings


def _apply_scope_df(df: pd.DataFrame, scope: DataScope) -> pd.DataFrame:
    if df is None or df.empty or scope.is_unrestricted:
        return df
    allowed = scope.allowed_advisor_codes()
    if allowed is None:
        return df
    if "Cod_Asesor_Norm" in df.columns:
        return df[df["Cod_Asesor_Norm"].astype(str).isin(allowed)]
    return df.iloc[0:0]


def calcular_alertas_proactivas(
    scope: DataScope,
    periodo: str = "",
    umbral_pedido_usd: float = 3000.0,
    umbral_margen_pct: float = 15.0,
) -> dict[str, Any]:
    """Calcula alertas comerciales accionables filtradas por rol/zona usando DuckDB en memoria."""
    t0 = time.perf_counter()
    pack = cargar_periodo_en_memoria(periodo.strip() if periodo else None)
    if pack is None:
        return {
            "ok": True,
            "periodo": periodo or "",
            "total": 0,
            "conteos": {"cot_por_vencer": 0, "pedidos_pendientes": 0, "margen_bajo": 0},
            "items": [],
            "engine": "duckdb",
            "elapsed_ms": 0,
        }

    per_actual = str(pack.get("periodo") or "")
    df_cot = _apply_scope_df(pack["df_cot"], scope)
    df_ped = _apply_scope_df(pack["df_ped"], scope)

    alertas: list[dict[str, Any]] = []
    cnt_cot = 0
    cnt_ped = 0
    cnt_mg = 0

    con = duckdb.connect(database=":memory:")
    try:
        # 1. Cotizaciones vigentes proximas a vencer (0 a 3 dias) sin pedido convertido
        if df_cot is not None and not df_cot.empty:
            hoy_str = pd.Timestamp.today().strftime("%Y-%m-%d")
            lim_str = (pd.Timestamp.today() + pd.Timedelta(days=3)).strftime("%Y-%m-%d")
            cols_c = [
                c
                for c in (
                    "Nro_Cotizacion",
                    "Cliente_Nombre",
                    "Asesor_Cotizo",
                    "Fecha_Vencimiento",
                    "Estado_Cotizacion",
                    "Tiene_Pedido",
                    "Monto_Cotizado_Neto_USD",
                )
                if c in df_cot.columns
            ]
            if {"Nro_Cotizacion", "Fecha_Vencimiento", "Monto_Cotizado_Neto_USD"}.issubset(cols_c):
                con.register("t_cot", df_cot[cols_c])
                rows_c = con.execute(
                    """
                    SELECT
                        Nro_Cotizacion AS nro,
                        COALESCE(ANY_VALUE(Cliente_Nombre), 'SIN CLIENTE') AS cliente,
                        COALESCE(ANY_VALUE(Asesor_Cotizo), '') AS asesor,
                        SUBSTR(CAST(ANY_VALUE(Fecha_Vencimiento) AS VARCHAR), 1, 10) AS f_venc,
                        ROUND(SUM(CAST(Monto_Cotizado_Neto_USD AS DOUBLE)), 2) AS monto_usd
                    FROM t_cot
                    WHERE COALESCE(Estado_Cotizacion, '') <> 'AN'
                      AND COALESCE(Tiene_Pedido, 'NO') <> 'SI'
                      AND SUBSTR(CAST(Fecha_Vencimiento AS VARCHAR), 1, 10) >= ?
                      AND SUBSTR(CAST(Fecha_Vencimiento AS VARCHAR), 1, 10) <= ?
                    GROUP BY Nro_Cotizacion
                    HAVING SUM(CAST(Monto_Cotizado_Neto_USD AS DOUBLE)) > 0
                    ORDER BY f_venc ASC, monto_usd DESC
                    LIMIT 15
                    """,
                    [hoy_str, lim_str],
                ).fetchall()
                cnt_cot = len(rows_c)
                for nro, cli, ase, fv, mto in rows_c:
                    alertas.append({
                        "categoria": "cot_por_vencer",
                        "severidad": "CRITICO" if fv == hoy_str else "ATENCION",
                        "titulo": f"Cotizacion #{nro} vence {fv}",
                        "subtitulo": f"{cli} · {ase}",
                        "monto_usd": float(mto or 0.0),
                        "accion_tipo": "detalle_cotizacion",
                        "accion_id": str(nro),
                        "periodo": per_actual,
                    })

        # 2. Pedidos pendientes de facturar de alto valor (>= umbral_pedido_usd)
        if df_ped is not None and not df_ped.empty:
            cols_p = [
                c
                for c in (
                    "Nro_Pedido",
                    "Cliente_Nombre",
                    "Asesor",
                    "Estado_Pedido",
                    "Tiene_Factura",
                    "Estatus_Pedido_Embudo",
                    "Monto_Pedido_Neto_USD",
                    "Monto_Facturado_Pedido_USD",
                )
                if c in df_ped.columns
            ]
            if {"Nro_Pedido", "Monto_Pedido_Neto_USD"}.issubset(cols_p):
                con.register("t_ped", df_ped[cols_p])
                rows_p = con.execute(
                    """
                    SELECT
                        Nro_Pedido AS nro,
                        COALESCE(ANY_VALUE(Cliente_Nombre), 'SIN CLIENTE') AS cliente,
                        COALESCE(ANY_VALUE(Asesor), '') AS asesor,
                        ROUND(SUM(CAST(Monto_Pedido_Neto_USD AS DOUBLE) - COALESCE(CAST(Monto_Facturado_Pedido_USD AS DOUBLE), 0)), 2) AS pend_usd
                    FROM t_ped
                    WHERE COALESCE(Estado_Pedido, '') <> 'AN'
                      AND (COALESCE(Tiene_Factura, 'NO') <> 'SI' OR COALESCE(Estatus_Pedido_Embudo, '') = 'PENDIENTE_DE_FACTURAR')
                    GROUP BY Nro_Pedido
                    HAVING pend_usd >= ?
                    ORDER BY pend_usd DESC
                    LIMIT 15
                    """,
                    [float(umbral_pedido_usd)],
                ).fetchall()
                cnt_ped = len(rows_p)
                for nro, cli, ase, pend in rows_p:
                    alertas.append({
                        "categoria": "pedidos_pendientes",
                        "severidad": "CRITICO" if float(pend or 0) >= 10000 else "ATENCION",
                        "titulo": f"Pedido #{nro} pendiente por facturar",
                        "subtitulo": f"{cli} · {ase}",
                        "monto_usd": float(pend or 0.0),
                        "accion_tipo": "detalle_pedido",
                        "accion_id": str(nro),
                        "periodo": per_actual,
                    })

        # 3. Alertas de margen bajo en facturacion reciente (solo roles gerenciales/jefatura con ver_margen)
        if (
            scope.ver_margen
            and scope.rol in {"ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL", "JEFE_ZONA"}
            and os.path.exists(settings.db_cache)
        ):
            mes_target = per_actual.replace("_", "-") if len(per_actual) == 7 else pd.Timestamp.today().strftime("%Y-%m")
            allowed_cods = scope.allowed_advisor_codes()
            with sqlite3.connect(f"file:{settings.db_cache}?mode=ro", uri=True, timeout=10) as sq:
                has_vod = sq.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='velocimetro_oficial_detalle'"
                ).fetchone()
                if has_vod:
                    df_vod = pd.read_sql_query(
                        """
                        SELECT comprobante, tipo_comprobante, fecha, id_vendedor, vendedor,
                               cliente_nombre, venta_neta_usd, costo_usd
                        FROM velocimetro_oficial_detalle
                        WHERE substr(CAST(fecha AS TEXT), 1, 7) = ?
                          AND UPPER(COALESCE(tipo_comprobante, '')) <> 'NC'
                          AND COALESCE(venta_neta_usd, 0) >= 200
                          AND COALESCE(costo_usd, 0) > 0
                        """,
                        sq,
                        params=(mes_target,),
                    )
                    if not df_vod.empty:
                        df_vod["cod_norm"] = df_vod["id_vendedor"].map(
                            lambda x: str(x).strip().zfill(3) if str(x).strip().isdigit() else str(x).strip()
                        )
                        if allowed_cods is not None:
                            df_vod = df_vod[df_vod["cod_norm"].isin(allowed_cods)]
                        else:
                            df_vod = df_vod[df_vod["cod_norm"].isin(ASESORES_REPUESTOS.keys())]

                        if not df_vod.empty:
                            con.register("t_vod", df_vod)
                            rows_m = con.execute(
                                """
                                SELECT
                                    CAST(comprobante AS VARCHAR) AS comp,
                                    ANY_VALUE(cliente_nombre) AS cli,
                                    ANY_VALUE(vendedor) AS vend,
                                    ROUND(SUM(venta_neta_usd), 2) AS venta,
                                    ROUND(((SUM(venta_neta_usd) - SUM(costo_usd)) / NULLIF(SUM(venta_neta_usd), 0)) * 100.0, 1) AS mg_pct
                                FROM t_vod
                                GROUP BY comprobante
                                HAVING SUM(venta_neta_usd) >= 200
                                   AND ((SUM(venta_neta_usd) - SUM(costo_usd)) / NULLIF(SUM(venta_neta_usd), 0)) * 100.0 < ?
                                ORDER BY mg_pct ASC, venta DESC
                                LIMIT 12
                                """,
                                [float(umbral_margen_pct)],
                            ).fetchall()
                            cnt_mg = len(rows_m)
                            for comp, cli, vend, vta, mg in rows_m:
                                mg_val = float(mg or 0.0)
                                alertas.append({
                                    "categoria": "margen_bajo",
                                    "severidad": "CRITICO" if mg_val < 5.0 else "ATENCION",
                                    "titulo": f"Comprobante #{comp} · Margen {mg_val:.1f}%",
                                    "subtitulo": f"{cli or 'SIN CLIENTE'} · {vend or ''}",
                                    "monto_usd": float(vta or 0.0),
                                    "margen_pct": mg_val,
                                    "accion_tipo": "factura_pdf",
                                    "accion_id": str(comp),
                                    "periodo": per_actual,
                                })
    finally:
        con.close()

    return {
        "ok": True,
        "periodo": per_actual,
        "total": len(alertas),
        "conteos": {
            "cot_por_vencer": cnt_cot,
            "pedidos_pendientes": cnt_ped,
            "margen_bajo": cnt_mg,
        },
        "items": alertas,
        "engine": f"duckdb-{duckdb.__version__}",
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }


def resumen_historico_duckdb(scope: DataScope, top_n: int = 10) -> dict[str, Any]:
    """Agregacion historica vectorizada con DuckDB sobre todos los meses cargados en memoria."""
    t0 = time.perf_counter()
    meta_global, hist = obtener_historico_seguro()
    df_ped = _apply_scope_df(hist["df_ped"], scope)

    if df_ped is None or df_ped.empty:
        return {
            "ok": True,
            "engine": f"duckdb-{duckdb.__version__}",
            "meses": len(meta_global.get("periodos_mes", [])),
            "top_clientes": [],
            "top_lineas": [],
            "elapsed_ms": int((time.perf_counter() - t0) * 1000),
        }

    cols_req = [
        c
        for c in (
            "Mes",
            "Cliente_Nombre",
            "Linea_Producto",
            "Estado_Pedido",
            "Nro_Pedido",
            "Monto_Pedido_Neto_USD",
            "Monto_Neto_Efectivo_USD",
        )
        if c in df_ped.columns
    ]
    con = duckdb.connect(database=":memory:")
    try:
        con.register("hist_ped", df_ped[cols_req])
        lim = max(3, min(50, int(top_n or 10)))

        top_cli = con.execute(
            f"""
            SELECT
                COALESCE(Cliente_Nombre, 'SIN CLIENTE') AS cliente,
                COUNT(DISTINCT Nro_Pedido) AS pedidos,
                ROUND(SUM(CAST(Monto_Neto_Efectivo_USD AS DOUBLE)), 2) AS venta_neta_usd
            FROM hist_ped
            WHERE COALESCE(Estado_Pedido, '') <> 'AN'
            GROUP BY 1
            ORDER BY venta_neta_usd DESC
            LIMIT {lim}
            """
        ).fetchall()

        top_lin = con.execute(
            f"""
            SELECT
                COALESCE(NULLIF(TRIM(Linea_Producto), ''), 'SIN LINEA') AS linea,
                COUNT(DISTINCT Nro_Pedido) AS pedidos,
                ROUND(SUM(CAST(Monto_Neto_Efectivo_USD AS DOUBLE)), 2) AS venta_neta_usd
            FROM hist_ped
            WHERE COALESCE(Estado_Pedido, '') <> 'AN'
            GROUP BY 1
            ORDER BY venta_neta_usd DESC
            LIMIT {lim}
            """
        ).fetchall()
    finally:
        con.close()

    return {
        "ok": True,
        "engine": f"duckdb-{duckdb.__version__}",
        "meses": len(meta_global.get("periodos_mes", [])),
        "filas_procesadas": int(len(df_ped)),
        "top_clientes": [
            {"cliente": r[0], "pedidos": int(r[1]), "venta_neta_usd": float(r[2] or 0.0)}
            for r in top_cli
        ],
        "top_lineas": [
            {"linea": r[0], "pedidos": int(r[1]), "venta_neta_usd": float(r[2] or 0.0)}
            for r in top_lin
        ],
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
    }
