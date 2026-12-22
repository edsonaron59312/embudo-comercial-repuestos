import math
import re
import sqlite3
import time
from typing import Optional
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from app_embudo.core.security import require_roles
from app_embudo.core.settings import settings

router = APIRouter(prefix="/api/ml-pricing", tags=["ML Pricing & Piloto A/B"])

RUCS_EXCLUIDOS = ("20293774308", "20548366942")


class SimulacionRequest(BaseModel):
    codigo_repuesto: str
    cantidad: float = 1.0
    cliente_ruc: Optional[str] = ""
    cliente_nombre: Optional[str] = ""
    precio_propuesto_usd: Optional[float] = None


def _logit(p: float) -> float:
    p_c = max(0.001, min(0.999, float(p)))
    return math.log(p_c / (1.0 - p_c))


def _expit(z: float) -> float:
    if z >= 0:
        ez = math.exp(-z)
        return 1.0 / (1.0 + ez)
    ez = math.exp(z)
    return ez / (1.0 + ez)


def _resolver_tabla_cot(con: sqlite3.Connection, periodo: Optional[str]) -> tuple[str, list[str]]:
    rows = con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'cotizaciones_20%' ORDER BY name DESC"
    ).fetchall()
    tablas = [r[0] for r in rows]
    periodos = [t.replace("cotizaciones_", "").replace("_", "-") for t in tablas]
    if not tablas:
        return "", []

    if periodo:
        per_norm = re.sub(r"[^0-9]", "_", periodo.strip())
        cand = f"cotizaciones_{per_norm}"
        if cand in tablas:
            return cand, periodos
    return tablas[0], periodos


@router.get("/realtime")
def get_ml_pricing_realtime(
    periodo: Optional[str] = Query(default=None),
    ubi: Optional[str] = Query(default=""),
    zona: Optional[str] = Query(default=""),
    asesor: Optional[str] = Query(default=""),
    dia: Optional[str] = Query(default=""),
    reglas: int = Query(default=1),
    _user: dict = Depends(require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS")),
):
    t0 = time.perf_counter()
    con = sqlite3.connect(settings.db_cache, timeout=30)
    con.row_factory = sqlite3.Row

    try:
        has_ml = con.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='ml_piloto_ab_skus'"
        ).fetchone()[0]
        if not has_ml:
            return {"ok": False, "error": "Tablas ML no inicializadas en SQLite."}

        meta_row = con.execute("SELECT * FROM ml_modelo_metadata LIMIT 1").fetchone()
        meta = dict(meta_row) if meta_row else {}
        lineas = [
            dict(r)
            for r in con.execute(
                "SELECT * FROM ml_elasticidad_lineas ORDER BY Upside_Test_2m_USD DESC, Elasticidad DESC"
            ).fetchall()
        ]
        skus_base = [dict(r) for r in con.execute("SELECT * FROM ml_piloto_ab_skus").fetchall()]

        tabla_cot, periodos_disp = _resolver_tabla_cot(con, periodo)
        if not tabla_cot:
            return {"ok": False, "error": "No existen tablas de cotizaciones en cache."}

        periodo_activo = tabla_cot.replace("cotizaciones_", "").replace("_", "-")

        where = ["TRIM(COALESCE(c.Estado_Cotizacion, '')) != 'AN'", "COALESCE(c.Precio_Cotizado_Unit_USD, 0) > 0"]
        params: list = []

        if reglas == 1:
            where.append("UPPER(TRIM(COALESCE(c.Es_Asesor_Repuestos, ''))) = 'SI'")
            where.append(f"TRIM(COALESCE(c.Cliente_RUC, '')) NOT IN ({','.join('?' for _ in RUCS_EXCLUIDOS)})")
            params.extend(RUCS_EXCLUIDOS)

        ubi_clean = (ubi or "").strip().upper()
        if ubi_clean and ubi_clean not in ("TODAS", "TODOS", "ALL", "*"):
            where.append("UPPER(TRIM(COALESCE(c.Ubi_Asesor, ''))) = ?")
            params.append(ubi_clean)

        zona_clean = (zona or "").strip()
        if zona_clean:
            where.append("UPPER(TRIM(COALESCE(c.Zona_Asesor, ''))) = UPPER(?)")
            params.append(zona_clean)

        asesor_clean = (asesor or "").strip()
        if asesor_clean:
            if asesor_clean.isdigit():
                where.append("LTRIM(TRIM(COALESCE(c.Cod_Asesor, '')), '0') = LTRIM(?, '0')")
                params.append(asesor_clean)
            else:
                where.append("UPPER(TRIM(COALESCE(c.Asesor_Cotizo, ''))) = UPPER(?)")
                params.append(asesor_clean)

        dia_clean = (dia or "").strip()
        if dia_clean:
            if len(dia_clean) == 10:
                where.append("substr(CAST(c.Fecha_Cotizacion AS TEXT), 1, 10) = ?")
                params.append(dia_clean)
            elif len(dia_clean) == 7:
                where.append("substr(CAST(c.Fecha_Cotizacion AS TEXT), 1, 7) = ?")
                params.append(dia_clean)

        where_sql = " AND ".join(where)

        piso_din_expr = """
            (CASE
                WHEN COALESCE(c.Cantidad_Cotizada, 1) >= 10 THEN COALESCE(p.Piso_ML_10_Mas, p.Nuevo_Piso_Sugerido)
                WHEN COALESCE(c.Cantidad_Cotizada, 1) >= 4 THEN COALESCE(p.Piso_ML_4_9, p.Nuevo_Piso_Sugerido)
                ELSE COALESCE(p.Piso_ML_1_3, p.Nuevo_Piso_Sugerido)
            END)
        """

        # 1) Agregacion en vivo evaluando contra el Piso Dinamico segun la cantidad de cada linea
        sql_live_sku = f"""
            SELECT
                TRIM(c.Codigo_Repuesto) AS Codigo_Repuesto,
                COUNT(*) AS cots_live,
                SUM(CASE WHEN UPPER(COALESCE(c.Tiene_Pedido,''))='SI' OR UPPER(COALESCE(c.Tiene_Factura,''))='SI' THEN 1 ELSE 0 END) AS wins_live,
                AVG(c.Precio_Cotizado_Unit_USD) AS p_cot_live,
                AVG(c.Precio_Base_USD) AS p_lista_live,
                SUM(
                    CASE WHEN UPPER(COALESCE(c.Tiene_Pedido,''))='SI' OR UPPER(COALESCE(c.Tiene_Factura,''))='SI'
                    THEN (c.Precio_Cotizado_Unit_USD - COALESCE(c.Costo_Ref_Unit_USD, 0)) * COALESCE(c.Cantidad_Cotizada, 0)
                    ELSE 0.0 END
                ) AS mg_ganado_live_usd,
                SUM(
                    CASE WHEN c.Precio_Cotizado_Unit_USD >= ({piso_din_expr} * 0.995) THEN 1 ELSE 0 END
                ) AS cumple_piso_cnt,
                SUM(
                    CASE WHEN p.Grupo_AB = 'TRATAMIENTO' AND c.Precio_Cotizado_Unit_USD < ({piso_din_expr} * 0.995)
                    THEN ({piso_din_expr} - c.Precio_Cotizado_Unit_USD) * COALESCE(c.Cantidad_Cotizada, 0)
                    ELSE 0.0 END
                ) AS fuga_piso_usd,
                SUM(
                    CASE WHEN c.Precio_Base_USD < (COALESCE(p.Precio_Lista_Ref, p.Precio_Lista) * 0.95) THEN 1 ELSE 0 END
                ) AS listas_alteradas_cnt
            FROM "{tabla_cot}" c
            INNER JOIN ml_piloto_ab_skus p
                ON TRIM(c.Codigo_Repuesto) = p.Codigo_Repuesto
            WHERE {where_sql}
            GROUP BY TRIM(c.Codigo_Repuesto)
        """
        live_map = {r["Codigo_Repuesto"]: dict(r) for r in con.execute(sql_live_sku, params).fetchall()}

        skus_enriched = []
        resumen_ab = {
            "TRATAMIENTO": {"skus": 0, "skus_activos": 0, "cots_live": 0, "wins_live": 0, "cumple_cnt": 0, "mg_live_usd": 0.0, "fuga_usd": 0.0, "listas_alt_cnt": 0, "mg_base_2m": 0.0, "upside_2m": 0.0},
            "CONTROL": {"skus": 0, "skus_activos": 0, "cots_live": 0, "wins_live": 0, "cumple_cnt": 0, "mg_live_usd": 0.0, "fuga_usd": 0.0, "listas_alt_cnt": 0, "mg_base_2m": 0.0, "upside_2m": 0.0},
        }

        for s in skus_base:
            cod = s["Codigo_Repuesto"]
            grp = s["Grupo_AB"]
            lv = live_map.get(cod, {})
            cots_lv = int(lv.get("cots_live") or 0)
            wins_lv = int(lv.get("wins_live") or 0)
            cumple_lv = int(lv.get("cumple_piso_cnt") or 0)
            mg_lv = float(lv.get("mg_ganado_live_usd") or 0.0)
            fuga_lv = float(lv.get("fuga_piso_usd") or 0.0)
            l_alt = int(lv.get("listas_alteradas_cnt") or 0)
            p_cot_lv = round(float(lv["p_cot_live"]), 2) if lv.get("p_cot_live") is not None else None

            win_lv_pct = round(wins_lv / cots_lv * 100.0, 1) if cots_lv > 0 else None
            adherencia_pct = round(cumple_lv / cots_lv * 100.0, 1) if cots_lv > 0 else None

            item = {
                **s,
                "cots_live": cots_lv,
                "wins_live": wins_lv,
                "win_live_pct": win_lv_pct,
                "p_cot_live": p_cot_lv,
                "adherencia_piso_pct": adherencia_pct,
                "mg_live_usd": round(mg_lv, 2),
                "fuga_live_usd": round(fuga_lv, 2),
                "listas_alteradas_cnt": l_alt,
            }
            skus_enriched.append(item)

            if grp in resumen_ab:
                acc = resumen_ab[grp]
                acc["skus"] += 1
                if cots_lv > 0:
                    acc["skus_activos"] += 1
                acc["cots_live"] += cots_lv
                acc["wins_live"] += wins_lv
                acc["cumple_cnt"] += cumple_lv
                acc["mg_live_usd"] += mg_lv
                acc["fuga_usd"] += fuga_lv
                acc["listas_alt_cnt"] += l_alt
                acc["mg_base_2m"] += float(s.get("Mg_Real_2m_USD") or 0.0)
                acc["upside_2m"] += float(s.get("Upside_2m_USD") or 0.0)

        for grp, acc in resumen_ab.items():
            c_tot = acc["cots_live"]
            acc["winrate_live_pct"] = round(acc["wins_live"] / c_tot * 100.0, 2) if c_tot > 0 else 0.0
            acc["adherencia_live_pct"] = round(acc["cumple_cnt"] / c_tot * 100.0, 2) if c_tot > 0 else 0.0
            acc["mg_live_usd"] = round(acc["mg_live_usd"], 2)
            acc["fuga_usd"] = round(acc["fuga_usd"], 2)
            acc["mg_base_2m"] = round(acc["mg_base_2m"], 2)
            acc["upside_2m"] = round(acc["upside_2m"], 2)

        skus_enriched.sort(key=lambda x: (x["cots_live"], x["Upside_2m_USD"]), reverse=True)

        # 2) Radar en vivo: Fugas evaluadas contra el Piso Dinamico por Tramo + Auditoria de Lista Alterada en ERP
        sql_alertas = f"""
            SELECT
                c.Nro_Cotizacion,
                c.NumeroDocumento_Cot,
                substr(CAST(c.Fecha_Cotizacion AS TEXT), 1, 16) AS Fecha_Hora,
                COALESCE(c.Asesor_Cotizo, c.Usuario_Creador, '') AS Asesor,
                COALESCE(c.Zona_Asesor, '') AS Zona,
                COALESCE(c.Cliente_RUC, '') AS Cliente_RUC,
                COALESCE(c.Cliente_Nombre, '') AS Cliente,
                TRIM(c.Codigo_Repuesto) AS Codigo_Repuesto,
                p.Descripcion_Repuesto,
                p.Linea_Producto,
                COALESCE(c.Cantidad_Cotizada, 0) AS Cantidad,
                CASE
                    WHEN COALESCE(c.Cantidad_Cotizada, 1) >= 10 THEN 'LOTE 10+u'
                    WHEN COALESCE(c.Cantidad_Cotizada, 1) >= 4 THEN 'LOTE 4-9u'
                    ELSE 'UNIT 1-3u'
                END AS Tramo_Volumen,
                ROUND(COALESCE(p.Precio_Lista_Ref, p.Precio_Lista), 2) AS Precio_Lista_Ref,
                ROUND(c.Precio_Base_USD, 2) AS Precio_Lista_ERP,
                CASE
                    WHEN c.Precio_Base_USD < (COALESCE(p.Precio_Lista_Ref, p.Precio_Lista) * 0.95) THEN 1
                    ELSE 0
                END AS Lista_Alterada,
                ROUND(COALESCE(p.Piso_ML_1_3, p.Nuevo_Piso_Sugerido), 2) AS Piso_Unitario,
                ROUND({piso_din_expr}, 2) AS Piso_Dinamico_ML,
                ROUND(c.Precio_Cotizado_Unit_USD, 2) AS Precio_Cotizado,
                ROUND(COALESCE(c.Costo_Ref_Unit_USD, p.Costo_Kardex_Ref, 0), 2) AS Costo_Kardex,
                ROUND(({piso_din_expr} - c.Precio_Cotizado_Unit_USD) * COALESCE(c.Cantidad_Cotizada, 0), 2) AS Fuga_Dinamica_USD,
                ROUND((COALESCE(p.Piso_ML_1_3, p.Nuevo_Piso_Sugerido) - c.Precio_Cotizado_Unit_USD) * COALESCE(c.Cantidad_Cotizada, 0), 2) AS Fuga_Bruta_Unit_USD,
                COALESCE(c.Estatus_Embudo, c.Estado_Cotizacion, '') AS Estatus
            FROM "{tabla_cot}" c
            INNER JOIN ml_piloto_ab_skus p
                ON TRIM(c.Codigo_Repuesto) = p.Codigo_Repuesto
            WHERE p.Grupo_AB = 'TRATAMIENTO'
              AND (
                  c.Precio_Cotizado_Unit_USD < ({piso_din_expr} * 0.995)
                  OR c.Precio_Base_USD < (COALESCE(p.Precio_Lista_Ref, p.Precio_Lista) * 0.95)
              )
              AND {where_sql}
            ORDER BY Fuga_Dinamica_USD DESC, c.Fecha_Cotizacion DESC
            LIMIT 150
        """
        alertas_fuga = [dict(r) for r in con.execute(sql_alertas, params).fetchall()]

        # 3) Auditoria global en el mes: SKUs (incluso fuera del piloto) donde Precio_Base_USD en ERP cayo >8% vs Lista Ref Historica
        # Respeta regla Costo Techo Pricing solo cuando stock_actual > 0
        sql_listas_erp = f"""
            SELECT
                TRIM(c.Codigo_Repuesto) AS Codigo_Repuesto,
                cat.Descripcion_Repuesto,
                cat.Linea_Producto,
                cat.Grupo_AB,
                COUNT(*) AS Lineas_Afectadas,
                ROUND(cat.Precio_Lista_Ref, 2) AS Lista_Historica_USD,
                ROUND(MIN(c.Precio_Base_USD), 2) AS Lista_Min_Detectada_ERP,
                ROUND(AVG(c.Precio_Cotizado_Unit_USD), 2) AS Precio_Cot_Prom_USD,
                ROUND(COALESCE(ce.stock_actual, 0), 2) AS Stock_Actual,
                ROUND(
                    CASE
                        WHEN COALESCE(ce.stock_actual, 0) > 0 THEN
                            MAX(COALESCE(ce.costo_techo_usd, ce.costo_usd, 0), COALESCE(cat.Costo_Kardex_Ref, 0))
                        ELSE 0
                    END, 2
                ) AS Costo_Kardex_USD,
                CASE WHEN COALESCE(ce.stock_actual, 0) > 0 THEN 0 ELSE 1 END AS Sin_Stock,
                ROUND((1.0 - MIN(c.Precio_Base_USD) / cat.Precio_Lista_Ref) * 100.0, 1) AS Erosion_Lista_Pct
            FROM "{tabla_cot}" c
            INNER JOIN ml_catalogo_skus cat
                ON TRIM(c.Codigo_Repuesto) = cat.Codigo_Repuesto
            LEFT JOIN cache_maestro_stock_erp ce
                ON UPPER(TRIM(ce.codigo)) = UPPER(TRIM(cat.Codigo_Repuesto))
            WHERE cat.cots_hist >= 8
              AND c.Precio_Base_USD < (cat.Precio_Lista_Ref * 0.92)
              AND {where_sql}
            GROUP BY TRIM(c.Codigo_Repuesto)
            ORDER BY (cat.Precio_Lista_Ref - MIN(c.Precio_Base_USD)) * COUNT(*) DESC
            LIMIT 80
        """
        auditoria_listas = [dict(r) for r in con.execute(sql_listas_erp, params).fetchall()]

        dur_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {
            "ok": True,
            "query_ms": dur_ms,
            "periodo_activo": periodo_activo,
            "periodos_disponibles": periodos_disp,
            "modelo": meta,
            "resumen_ab": resumen_ab,
            "alertas_fuga": alertas_fuga,
            "auditoria_listas": auditoria_listas,
            "skus_piloto": skus_enriched,
            "elasticidad_lineas": lineas,
        }
    finally:
        con.close()


@router.get("/buscar-sku")
def buscar_sku_simulador(
    q: str = Query(default="", min_length=1),
    limit: int = Query(default=15, ge=1, le=40),
    _user: dict = Depends(require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS")),
):
    q_clean = f"%{q.strip()}%"
    con = sqlite3.connect(settings.db_cache, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT cat.Codigo_Repuesto, cat.Descripcion_Repuesto, cat.Linea_Producto, cat.Marca, cat.Grupo_AB,
                   cat.Precio_Lista_Ref,
                   ROUND(COALESCE(ce.stock_actual, 0), 2) AS stock_actual,
                   CASE
                       WHEN COALESCE(ce.stock_actual, 0) > 0 THEN
                           ROUND(MAX(COALESCE(ce.costo_techo_usd, ce.costo_usd, 0), COALESCE(cat.Costo_Kardex_Ref, 0)), 4)
                       ELSE 0
                   END AS Costo_Kardex_Ref,
                   ROUND(COALESCE(ce.costo_techo_usd, 0), 4) AS costo_techo_usd,
                   ROUND(COALESCE(ce.costo_promedio_usd, 0), 4) AS costo_promedio_usd,
                   ROUND(COALESCE(ce.ultimo_costo_entrada_usd, 0), 4) AS ultimo_costo_entrada_usd,
                   CASE WHEN COALESCE(ce.stock_actual, 0) > 0 THEN 0 ELSE 1 END AS sin_stock,
                   cat.Piso_ML_1_3, cat.Piso_ML_4_9, cat.Piso_ML_10_Mas, cat.cots_hist
            FROM ml_catalogo_skus cat
            LEFT JOIN cache_maestro_stock_erp ce
                ON UPPER(TRIM(ce.codigo)) = UPPER(TRIM(cat.Codigo_Repuesto))
            WHERE cat.Codigo_Repuesto LIKE ? OR cat.Descripcion_Repuesto LIKE ?
            ORDER BY (CASE WHEN UPPER(cat.Codigo_Repuesto) = UPPER(?) THEN 0 ELSE 1 END), cat.cots_hist DESC
            LIMIT ?
            """,
            (q_clean, q_clean, q.strip(), limit),
        ).fetchall()
        return {"ok": True, "items": [dict(r) for r in rows]}
    finally:
        con.close()


@router.get("/buscar-cliente")
def buscar_cliente_simulador(
    q: str = Query(default="", min_length=1),
    limit: int = Query(default=15, ge=1, le=40),
    _user: dict = Depends(require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS")),
):
    q_clean = f"%{q.strip()}%"
    con = sqlite3.connect(settings.db_cache, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT Cliente_RUC, Cliente_Nombre, Segmento_ML, n_docs_cot, WinRate_Cli_Pct, Monto_Ganado_2026_USD, desc_prom_pct
            FROM ml_perfiles_clientes
            WHERE Cliente_RUC LIKE ? OR Cliente_Nombre LIKE ?
            ORDER BY Monto_Ganado_2026_USD DESC
            LIMIT ?
            """,
            (q_clean, q_clean, limit),
        ).fetchall()
        return {"ok": True, "items": [dict(r) for r in rows]}
    finally:
        con.close()


@router.post("/simular")
def simular_cotizacion_lote(
    req: SimulacionRequest,
    _user: dict = Depends(require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS")),
):
    t0 = time.perf_counter()
    cod = (req.codigo_repuesto or "").strip()
    qty = max(1.0, float(req.cantidad or 1.0))
    ruc = (req.cliente_ruc or "").strip()

    con = sqlite3.connect(settings.db_cache, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        sku_row = con.execute(
            "SELECT * FROM ml_catalogo_skus WHERE UPPER(Codigo_Repuesto) = UPPER(?) LIMIT 1",
            (cod,),
        ).fetchone()
        if not sku_row:
            return {"ok": False, "error": f"SKU '{cod}' no encontrado en el catalogo analitico 2026."}
        sku = dict(sku_row)

        meta_row = con.execute("SELECT * FROM ml_modelo_metadata LIMIT 1").fetchone()
        prior = float(dict(meta_row).get("prior_winrate", 0.51)) if meta_row else 0.51

        cli = None
        ruc_norm = re.sub(r"\.0$", "", ruc)
        nom_clean = (req.cliente_nombre or "").strip()
        if ruc_norm:
            cli_row = con.execute(
                "SELECT * FROM ml_perfiles_clientes WHERE REPLACE(Cliente_RUC, '.0', '') = ? LIMIT 1",
                (ruc_norm,),
            ).fetchone()
            if cli_row:
                cli = dict(cli_row)
        if (cli is None) and nom_clean:
            cli_row = con.execute(
                "SELECT * FROM ml_perfiles_clientes WHERE UPPER(TRIM(Cliente_Nombre)) = UPPER(TRIM(?)) LIMIT 1",
                (nom_clean,),
            ).fetchone()
            if cli_row:
                cli = dict(cli_row)

        p_lista = float(sku["Precio_Lista_Ref"])
        costo_kardex_ref = float(sku["Costo_Kardex_Ref"] or 0.0)
        # Consultar stock real y Costo_Techo_Pricing en cache_maestro_stock_erp
        st_info_row = None
        try:
            st_info_row = con.execute(
                """
                SELECT COALESCE(stock_actual, 0) AS stock_actual,
                       COALESCE(costo_techo_usd, costo_usd, 0) AS costo_techo_usd,
                       COALESCE(costo_promedio_usd, 0) AS costo_promedio_usd,
                       COALESCE(ultimo_costo_entrada_usd, 0) AS ultimo_costo_entrada_usd,
                       COALESCE(fecha_ultima_entrada, '') AS fecha_ultima_entrada,
                       COALESCE(fuente_costo, '') AS fuente_costo
                FROM cache_maestro_stock_erp
                WHERE UPPER(TRIM(codigo)) = UPPER(TRIM(?))
                LIMIT 1
                """,
                (sku["Codigo_Repuesto"],),
            ).fetchone()
        except Exception:
            st_info_row = None

        stock_actual_sku = float(st_info_row["stock_actual"]) if st_info_row else 0.0
        costo_techo_erp = float(st_info_row["costo_techo_usd"]) if st_info_row else 0.0
        costo_prom_erp = float(st_info_row["costo_promedio_usd"]) if st_info_row else 0.0
        ult_ent_erp = float(st_info_row["ultimo_costo_entrada_usd"]) if st_info_row else 0.0
        fecha_ult_ent = str(st_info_row["fecha_ultima_entrada"] or "") if st_info_row else ""
        fuente_costo_erp = str(st_info_row["fuente_costo"] or "") if st_info_row else "SIN_STOCK"

        sin_stock = stock_actual_sku <= 0
        if sin_stock:
            # Regla estricta: sin stock NO calcular costo
            costo = 0.0
            guardrail_kardex = 0.0
            fuente_costo_eff = "SIN_STOCK"
        else:
            costo = max(costo_techo_erp, costo_kardex_ref)
            guardrail_kardex = round(costo * 1.12, 2)
            fuente_costo_eff = (
                "TECHO_ULT_ENTRADA" if (ult_ent_erp > costo_prom_erp and ult_ent_erp >= costo_kardex_ref and ult_ent_erp > 0)
                else ("COSTO_TECHO_ERP" if costo_techo_erp >= costo_kardex_ref and costo_techo_erp > 0 else "KARDEX_REF_ML")
            )

        # Enriquecer dict sku para que la UI vea los valores exactos
        sku["stock_actual"] = round(stock_actual_sku, 2)
        sku["sin_stock"] = sin_stock
        sku["costo_techo_usd"] = round(costo_techo_erp, 4) if not sin_stock else 0.0
        sku["costo_promedio_usd"] = round(costo_prom_erp, 4) if not sin_stock else 0.0
        sku["ultimo_costo_entrada_usd"] = round(ult_ent_erp, 4) if not sin_stock else 0.0
        sku["fecha_ultima_entrada"] = fecha_ult_ent if not sin_stock else ""
        sku["fuente_costo"] = fuente_costo_eff
        sku["Costo_Kardex_Ref"] = round(costo, 4)

        p_hist = float(sku["Precio_Cot_Hist"])
        sku_te = float(sku["sku_te"])
        cli_te = float(cli["cli_te"]) if cli else prior
        seg_cli = cli["Segmento_ML"] if cli else "CLIENTE_ESTANDAR"

        # Determinar piso dinamico aplicable segun cantidad y segmento cliente
        if qty >= 10:
            tramo_lbl = "LOTE FLOTA (10+ und)"
            piso_tramo = float(sku["Piso_ML_10_Mas"])
        elif qty >= 4:
            tramo_lbl = "LOTE MEDIO (4-9 und)"
            piso_tramo = float(sku["Piso_ML_4_9"])
        else:
            tramo_lbl = "UNITARIO / MOSTRADOR (1-3 und)"
            piso_tramo = float(sku["Piso_ML_1_3"])

        # Proteger pisos dinamicos contra el Costo Techo Pricing cuando hay stock
        if not sin_stock:
            if seg_cli == "FLOTA_PARETO_A" and qty >= 4:
                piso_tramo = round(max(piso_tramo * 0.98, guardrail_kardex), 2)
            else:
                piso_tramo = round(max(piso_tramo, guardrail_kardex), 2)

        # Propension contextual base (combinando log-odds Bayesiano de Cliente, SKU y efecto de tamano de ticket)
        monto_base_lote = p_lista * qty
        penalidad_ticket = -0.11 * max(0.0, math.log1p(monto_base_lote) - math.log1p(150.0))
        bonus_cantidad = 0.08 * math.log1p(qty)
        offset_ctx = (
            0.65 * _logit(cli_te)
            + 0.35 * _logit(sku_te)
            + penalidad_ticket
            + bonus_cantidad
        )

        # Elasticidad efectiva ajustada por volumen y perfil del comprador
        beta_base = float(sku["Beta_Linea"])
        if beta_base >= -0.35:
            beta_base = -1.024
        mult_sens_vol = 1.0 + 0.14 * math.log(qty) + (0.15 if seg_cli == "FLOTA_PARETO_A" else 0.0)
        beta_eff = beta_base * mult_sens_vol

        # Grilla continua de evaluacion desde Costo*1.08 hasta Lista*1.05
        p_min_grid = max(round(costo * 1.06, 2), round(p_lista * 0.55, 2))
        p_max_grid = round(max(p_lista * 1.04, p_hist * 1.05), 2)
        if p_min_grid >= p_max_grid:
            p_min_grid = round(costo * 1.02, 2)
            p_max_grid = round(max(costo * 1.35, p_lista), 2)

        n_pts = 35
        step = (p_max_grid - p_min_grid) / (n_pts - 1)
        curva = []
        best_pt = None

        for i in range(n_pts):
            p_c = round(p_min_grid + i * step, 2)
            log_r = math.log(max(p_c / max(p_lista, 0.01), 0.25))
            prob = _expit(offset_ctx + beta_eff * log_r)
            mg_unit = (p_c - costo) if not sin_stock else 0.0
            mg_pct = (mg_unit / p_c * 100.0) if (not sin_stock and p_c > 0) else 0.0
            util_esp = (prob * mg_unit * qty) if not sin_stock else 0.0
            util_fac = (mg_unit * qty) if not sin_stock else 0.0
            pt = {
                "precio_unit": p_c,
                "desc_vs_lista_pct": round((1.0 - p_c / p_lista) * 100.0, 1),
                "prob_cierre_pct": round(prob * 100.0, 1),
                "margen_kardex_pct": round(mg_pct, 1),
                "utilidad_esperada_usd": round(util_esp, 2),
                "utilidad_si_cierra_usd": round(util_fac, 2),
            }
            curva.append(pt)
            # El optimo comercial busca maxima utilidad esperada respetando el piso dinamico del tramo (y tope Lista)
            if p_c >= piso_tramo and p_c <= round(p_lista * 1.01, 2):
                if (best_pt is None) or (pt["utilidad_esperada_usd"] > best_pt["utilidad_esperada_usd"]):
                    best_pt = pt

        if best_pt is None:
            # Respaldo: evaluar exactamente en el piso_tramo
            p_c = piso_tramo
            prob = _expit(offset_ctx + beta_eff * math.log(max(p_c / max(p_lista, 0.01), 0.25)))
            best_pt = {
                "precio_unit": round(p_c, 2),
                "desc_vs_lista_pct": round((1.0 - p_c / p_lista) * 100.0, 1),
                "prob_cierre_pct": round(prob * 100.0, 1),
                "margen_kardex_pct": round((p_c - costo) / p_c * 100.0, 1) if p_c > 0 else 0.0,
                "utilidad_esperada_usd": round(prob * (p_c - costo) * qty, 2),
                "utilidad_si_cierra_usd": round((p_c - costo) * qty, 2),
            }

        # Evaluar precio propuesto por el asesor/usuario (si lo envio)
        p_prop = float(req.precio_propuesto_usd) if (req.precio_propuesto_usd and req.precio_propuesto_usd > 0) else best_pt["precio_unit"]
        prob_prop = _expit(offset_ctx + beta_eff * math.log(max(p_prop / max(p_lista, 0.01), 0.25)))
        eval_prop = {
            "precio_unit": round(p_prop, 2),
            "desc_vs_lista_pct": round((1.0 - p_prop / p_lista) * 100.0, 1),
            "prob_cierre_pct": round(prob_prop * 100.0, 1),
            "margen_kardex_pct": round((p_prop - costo) / p_prop * 100.0, 1) if (not sin_stock and p_prop > 0) else 0.0,
            "utilidad_esperada_usd": round(prob_prop * (p_prop - costo) * qty, 2) if not sin_stock else 0.0,
            "utilidad_si_cierra_usd": round((p_prop - costo) * qty, 2) if not sin_stock else 0.0,
            "diferencia_vs_optimo_usd": round((p_prop - best_pt["precio_unit"]) * qty, 2),
            "diferencia_vs_piso_tramo_usd": round((p_prop - piso_tramo) * qty, 2),
        }

        if sin_stock:
            semaforo = "ALERTA_SIN_STOCK"
            mensaje = (
                f"SIN STOCK actual en almacenes para {sku['Codigo_Repuesto']}. "
                "Por regla de costos, no se calcula costo de reposición ni piso Kardex."
            )
        elif p_prop < guardrail_kardex:
            semaforo = "RECHAZAR_RIESGO_KARDEX"
            mensaje = f"Precio debajo del umbral crítico de Costo Techo Pricing (${guardrail_kardex:.2f}). Destruye rentabilidad."
        elif p_prop < piso_tramo * 0.995:
            fuga_lote = (piso_tramo - p_prop) * qty
            semaforo = "REQUIERE_APROBACION_GERENCIA"
            mensaje = f"Debajo del Piso ML para {tramo_lbl} (${piso_tramo:.2f}). Deja ${fuga_lote:,.2f} sobre la mesa en las {qty:g} und."
        else:
            semaforo = "APROBADO_AUTONOMO"
            mensaje = f"Dentro de banda óptima para {tramo_lbl}. Maximiza captura de margen respetando Costo Techo Pricing."

        return {
            "ok": True,
            "sim_ms": round((time.perf_counter() - t0) * 1000, 1),
            "sku": sku,
            "cliente": cli or {
                "Cliente_RUC": ruc or "MOSTRADOR",
                "Cliente_Nombre": "Cliente Estandar / Sin Historial Previo",
                "Segmento_ML": seg_cli,
                "WinRate_Cli_Pct": round(prior * 100.0, 1),
                "n_docs_cot": 0,
            },
            "parametros_lote": {
                "cantidad": qty,
                "tramo_aplicado": tramo_lbl,
                "piso_dinamico_lote_usd": piso_tramo,
                "guardrail_kardex_usd": guardrail_kardex,
                "elasticidad_efectiva": round(beta_eff, 2),
            },
            "optimo_ml": best_pt,
            "evaluacion_propuesta": eval_prop,
            "decision": {"semaforo": semaforo, "mensaje": mensaje},
            "curva": curva,
        }
    finally:
        con.close()

# === [MODULO_STOCK_ML_START] ===
import csv
import io
import re
from fastapi.responses import StreamingResponse

ALMACENES_VEHICULOS = {
    "LIMAC", "CAMTRACUSA", "TRANSITC", "TRANCTRACU", "LIMAB", "BUSHIGER",
    "ALMSERESP", "TRANSITB", "BUSMART", "PDISHACMAN", "ALMCABINA",
    "ALMATOLVAS",
}

ALMACENES_LOGISTICA = {
    "UTILES", "ALMBARINSU", "ALMATOLINS", "OBSOLETOS", "ALMAINDU",
}

ALMACENES_NO_REPUESTOS = ALMACENES_VEHICULOS | ALMACENES_LOGISTICA

LINEAS_NO_REPUESTOS = {
    "04",    # UNIDADES ESPECIALES
    "05",    # SUMINISTROS Y UTILES
    "07",    # HERRAMIENTAS / ACTIVO FIJO
    "22",    # SUMINISTROS DIVERSOS
    "RFI",   # REPUESTOS FLOTA INTERNA
    "MCNA",  # UNASSIGNED ITEM CODE
}

LINEAS_LUBRICANTES_NEUM = {"ACH", "NEU"}

FAMILIAS_VEHICULOS_KW = (
    "PESADOS", "MEDIANOS", "LIVIANOS", "BUSES", "CAMIONETAS",
    "CHASIS DE BUS", "UNIDADES ESPECIALES",
)

FAMILIAS_NO_REPUESTOS_KW = FAMILIAS_VEHICULOS_KW + (
    "ACTIVO FIJO", "HERRAMIENTA", "UTILES DE ESCRITORIO",
    "UTILES DE LIMPIEZA", "SUMINISTRO", "INSUMO", "PINTURA", "PAPELERIA",
    "MERCHANDISING", "UNIFORME", "SEATS & CHEMICALS",
)

REGEX_PINTURAS_CINTAS = re.compile(
    r"("
    r"\b(THINNER|THINER|TINER|PINTURA|PINTURAS|ESMALTE|BARNIZ|LACA|MASILLA|"
    r"LIJA|LIJAS|IMPRIMANTE|PRIMER|CATALIZADOR|SOLVENTE|DISOLVENTE|DILUYENTE|"
    r"AGUARRAS|BROCHA|RODILLO|HARDENER|ANTICORROSIVO|ZINCROMATO|SIKAFLEX|"
    r"SPRAY\s+PINTURA|BASE\s+COAT|CLEAR\s+COAT)\b"
    r"|\bCINTA\s+(MASKING|AISLANTE|EMBALAJE|DE\s+EMBALAJE|TEFLON|ADHESIVA|"
    r"DOBLE\s+CONTACTO|PINTOR|DUCT|ENMASCARAR|DE\s+ENMASCARAR|SCOTCH|EMPAQUE)\b"
    r"|\b(MASKING\s+TAPE|CINTA\s+TEFLON|TEFLON\s+EN\s+CINTA)\b"
    r")",
    re.IGNORECASE,
)

REGEX_UTILES_OFICINA = re.compile(
    r"\b(PAPEL\s+BOND|TONER|LAPICERO|CUADERNO|ARCHIVADOR|FOLDER|GRAPA|"
    r"ENGRAMPADOR|RESALTADOR|PLUMON|CORRECTOR|ESCOBA|RECOGEDOR|DETERGENTE|"
    r"LEJIA|JABON\s+LIQUIDO|BOLSA\s+PLASTICA|MERCHANDISING|POLO\s+PUBLICITARIO|"
    r"STRETCH\s+FILM|PAPEL\s+HIGIENICO|PAPEL\s+TOALLA|TINTA\s+IMPRESORA)\b",
    re.IGNORECASE,
)

REGEX_HERRAMIENTAS_AF = re.compile(
    r"\b(ACTIVO\s+FIJO|HERRAMIENTA|HERRAMIENTAS|TALADRO|AMOLADORA|ESMERIL|"
    r"COMPRESORA|LLAVE\s+MIXTA|LLAVE\s+STILSON|ALICATE|DESTORNILLADOR|"
    r"MARTILLO|WINCHA|FLEXOMETRO|CANDADO|TORQUIMETRO|MULTIMETRO|GATA\s+HIDRAULICA)\b",
    re.IGNORECASE,
)

REGEX_INSUMOS_TALLER = re.compile(
    r"("
    r"\b(TRAPO\s+INDUSTRIAL|WAYPE|WAIPE|GUANTE|GUANTES|MASCARILLA|RESPIRADOR|"
    r"OVEROL|UNIFORME|EPP|DESENGRASANTE|ELECTRODO|SOLDADURA|DISCO\s+DE\s+CORTE|"
    r"DISCO\s+CORTE|DISCO\s+DESBASTE|HOJA\s+DE\s+SIERRA|SILICONA\s+SPRAY)\b"
    r"|\b(CASCO\s+DE\s+SEGURIDAD|LENTE\s+DE\s+SEGURIDAD|ZAPATO\s+DE\s+SEGURIDAD|"
    r"BOTA\s+DE\s+SEGURIDAD|CHALECO\s+REFLECTIVO)\b"
    r")",
    re.IGNORECASE,
)

REGEX_INSUMO_NO_REPUESTO = re.compile(
    f"({REGEX_PINTURAS_CINTAS.pattern}|{REGEX_UTILES_OFICINA.pattern}|{REGEX_HERRAMIENTAS_AF.pattern}|{REGEX_INSUMOS_TALLER.pattern})",
    re.IGNORECASE,
)

LOGISTICA_CAT_LABELS = {
    "PINTURAS_THINNER_CINTAS": "Pinturas, Thinner y Cintas",
    "UTILES_OFICINA_LIMPIEZA": "Utiles de Oficina y Limpieza",
    "INSUMOS_TALLER_EPP": "Insumos de Taller y EPP",
    "HERRAMIENTAS_ACTIVO_FIJO": "Herramientas y Activo Fijo",
    "OBSOLETOS_FLOTA_INT": "Obsoletos y Flota Interna",
}


def _es_almacen_vehiculo(alm_upper: str) -> bool:
    return alm_upper in ALMACENES_VEHICULOS


def _es_almacen_logistica(alm_upper: str) -> bool:
    if not alm_upper:
        return False
    return (alm_upper in ALMACENES_LOGISTICA) or alm_upper.startswith("HERR")


def _es_almacen_no_repuesto(alm_upper: str) -> bool:
    if not alm_upper:
        return True
    return _es_almacen_vehiculo(alm_upper) or _es_almacen_logistica(alm_upper)


def _es_item_vehiculo(lcod: str, ldesc: str, fdesc: str) -> bool:
    if lcod == "04":
        return True
    txt = f"{ldesc} {fdesc}".upper()
    return any(kw in txt for kw in FAMILIAS_VEHICULOS_KW)


def _motivo_exclusion_no_repuesto(lcod: str, ldesc: str, fdesc: str, desc: str, incluir_lub_neu: bool) -> str:
    if "PANETON PROM" in str(ldesc or "").upper() or "OBSEQUIO PROM" in str(ldesc or "").upper():
        return "OBSEQUIO_PROMOCIONAL"
    if _es_item_vehiculo(lcod, ldesc, fdesc):
        return "vehiculos"
    if lcod in LINEAS_NO_REPUESTOS:
        if lcod == "07":
            return "activo_fijo"
        return "insumos"
    if not incluir_lub_neu and lcod in LINEAS_LUBRICANTES_NEUM:
        return "lubricantes_neum"
    fam_lin_txt = f"{ldesc} {fdesc}".upper()
    for kw in FAMILIAS_NO_REPUESTOS_KW:
        if kw in fam_lin_txt:
            if kw in ("ACTIVO FIJO", "HERRAMIENTA"):
                return "activo_fijo"
            return "insumos"
    if desc and REGEX_INSUMO_NO_REPUESTO.search(desc):
        return "insumos"
    return ""


def _clasificar_categoria_logistica(alm_upper: str, lcod: str, ldesc: str, fdesc: str, desc: str) -> str:
    fam_lin = f"{ldesc} {fdesc}".upper()
    full_txt = f"{fam_lin} {desc}".upper()

    if REGEX_PINTURAS_CINTAS.search(full_txt) or "PINTURA" in fam_lin:
        return "PINTURAS_THINNER_CINTAS"
    if (
        lcod == "05"
        or alm_upper == "UTILES"
        or "UTILES" in fam_lin
        or "PAPELERIA" in fam_lin
        or "LIMPIEZA" in fam_lin
        or REGEX_UTILES_OFICINA.search(full_txt)
    ):
        return "UTILES_OFICINA_LIMPIEZA"
    if (
        lcod == "07"
        or alm_upper.startswith("HERR")
        or "ACTIVO FIJO" in fam_lin
        or "HERRAMIENTA" in fam_lin
        or REGEX_HERRAMIENTAS_AF.search(full_txt)
    ):
        return "HERRAMIENTAS_ACTIVO_FIJO"
    if (
        alm_upper in ("ALMBARINSU", "ALMATOLINS", "ALMAINDU")
        or lcod == "22"
        or "INSUMO" in fam_lin
        or "SUMINISTRO" in fam_lin
        or "SEATS & CHEMICALS" in fam_lin
        or REGEX_INSUMOS_TALLER.search(full_txt)
    ):
        return "INSUMOS_TALLER_EPP"
    if alm_upper == "OBSOLETOS" or lcod in ("RFI", "MCNA"):
        return "OBSOLETOS_FLOTA_INT"
    return "INSUMOS_TALLER_EPP"


def _asegurar_cache_maestro_stock_erp(con: sqlite3.Connection, forzar: bool = False) -> dict:
    from datetime import datetime as _dt
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS cache_maestro_stock_erp (
            codigo TEXT PRIMARY KEY,
            descripcion TEXT,
            linea_cod TEXT,
            linea_desc TEXT,
            familia_cod TEXT,
            familia_desc TEXT,
            costo_usd REAL,
            costo_promedio_usd REAL,
            ultimo_costo_entrada_usd REAL,
            fecha_ultima_entrada TEXT,
            costo_techo_usd REAL,
            stock_actual REAL,
            fuente_costo TEXT,
            actualizado_en TEXT
        )
        """
    )
    # Migracion idempotente de columnas nuevas si la tabla ya existia
    cols_exist = {
        str(r[1]).lower()
        for r in con.execute("PRAGMA table_info(cache_maestro_stock_erp)").fetchall()
    }
    nuevas_cols = [
        ("costo_promedio_usd", "REAL"),
        ("ultimo_costo_entrada_usd", "REAL"),
        ("fecha_ultima_entrada", "TEXT"),
        ("costo_techo_usd", "REAL"),
        ("stock_actual", "REAL"),
        ("fuente_costo", "TEXT"),
    ]
    migrado = False
    for col_n, col_t in nuevas_cols:
        if col_n not in cols_exist:
            con.execute(f"ALTER TABLE cache_maestro_stock_erp ADD COLUMN {col_n} {col_t}")
            migrado = True
    if migrado:
        con.commit()

    cnt_actual = int(con.execute("SELECT COUNT(*) FROM cache_maestro_stock_erp").fetchone()[0])
    cnt_techo = int(
        con.execute("SELECT COUNT(*) FROM cache_maestro_stock_erp WHERE costo_techo_usd IS NOT NULL").fetchone()[0]
    )
    if cnt_actual > 0 and cnt_techo > 0 and not forzar:
        ult = con.execute("SELECT MAX(actualizado_en) FROM cache_maestro_stock_erp").fetchone()[0]
        return {"origen": "cache_sqlite", "filas": cnt_actual, "actualizado_en": ult}

    try:
        from app_embudo.integrations.spring_erp import open_spring_connection
        conn_sp = open_spring_connection()
        cur = conn_sp.cursor()

        mapa_lin = {}
        try:
            cur.execute("SELECT LTRIM(RTRIM(Linea)), LTRIM(RTRIM(DescripcionLocal)) FROM WH_ClaseLinea WITH (NOLOCK)")
            for r in cur.fetchall():
                if r[0]:
                    mapa_lin[str(r[0]).strip().upper()] = str(r[1] or r[0]).strip()
        except Exception:
            pass

        mapa_fam = {}
        try:
            cur.execute("SELECT LTRIM(RTRIM(Linea)), LTRIM(RTRIM(Familia)), LTRIM(RTRIM(DescripcionLocal)) FROM WH_ClaseFamilia WITH (NOLOCK)")
            for r in cur.fetchall():
                if r[1]:
                    mapa_fam[(str(r[0] or "").strip().upper(), str(r[1]).strip().upper())] = str(r[2] or r[1]).strip()
        except Exception:
            try:
                cur.execute("SELECT LTRIM(RTRIM(Familia)), LTRIM(RTRIM(DescripcionLocal)) FROM WH_ClaseFamilia WITH (NOLOCK)")
                for r in cur.fetchall():
                    if r[0]:
                        mapa_fam[("", str(r[0]).strip().upper())] = str(r[1] or r[0]).strip()
            except Exception:
                pass

        # Solo items CON STOCK ACTUAL > 0 (cuando no hay stock no se calcula costo)
        # Costo_Promedio_Actual = COALESCE(m.PrecioUnitarioDolares, UltimoCostoKardex, 0)
        # Ultimo_Costo_Entrada = ultima entrada positiva en WH_Kardex (desempate deterministico)
        # Costo_Techo_Pricing = MAX(Costo_Promedio_Actual, Ultimo_Costo_Entrada)
        cur.execute(
            """
            WITH StockConSaldo AS (
                SELECT
                    LTRIM(RTRIM(Item)) AS Item,
                    SUM(ISNULL(StockActual, 0)) AS Stock_Actual
                FROM WH_ItemAlmacenLote WITH (NOLOCK)
                GROUP BY LTRIM(RTRIM(Item))
                HAVING SUM(ISNULL(StockActual, 0)) > 0
            ),
            UltimoCostoKardex AS (
                SELECT
                    LTRIM(RTRIM(k.Item)) AS Item,
                    k.PrecioUnitarioDolares AS Costo_Ultimo_Mov_USD,
                    ROW_NUMBER() OVER (
                        PARTITION BY LTRIM(RTRIM(k.Item))
                        ORDER BY k.Fecha DESC, k.UltimaFechaModif DESC, k.ReferenciaSecuencia DESC
                    ) AS rn
                FROM WH_Kardex k WITH (NOLOCK)
                INNER JOIN StockConSaldo s ON s.Item = LTRIM(RTRIM(k.Item))
                WHERE ISNULL(k.PrecioUnitarioDolares, 0) > 0
            ),
            UltimoCostoEntrada AS (
                SELECT
                    LTRIM(RTRIM(k.Item)) AS Item,
                    k.PrecioUnitarioDolares AS Ultimo_Costo_Entrada_USD,
                    k.Fecha AS Fecha_Ultima_Entrada,
                    ROW_NUMBER() OVER (
                        PARTITION BY LTRIM(RTRIM(k.Item))
                        ORDER BY k.Fecha DESC, k.UltimaFechaModif DESC, k.ReferenciaSecuencia DESC
                    ) AS rn
                FROM WH_Kardex k WITH (NOLOCK)
                INNER JOIN StockConSaldo s ON s.Item = LTRIM(RTRIM(k.Item))
                WHERE ISNULL(k.Cantidad, 0) > 0
                  AND ISNULL(k.PrecioUnitarioDolares, 0) > 0
            )
            SELECT
                LTRIM(RTRIM(m.Item)) AS Codigo,
                LTRIM(RTRIM(ISNULL(m.DescripcionLocal, ''))) AS Descripcion,
                LTRIM(RTRIM(ISNULL(m.Linea, ''))) AS Linea,
                LTRIM(RTRIM(ISNULL(m.Familia, ''))) AS Familia,
                CAST(s.Stock_Actual AS DECIMAL(18, 2)) AS Stock_Actual,
                CAST(
                    COALESCE(
                        NULLIF(m.PrecioUnitarioDolares, 0),
                        NULLIF(uk.Costo_Ultimo_Mov_USD, 0),
                        0
                    ) AS DECIMAL(18, 4)
                ) AS Costo_Promedio_Actual_USD,
                CAST(ISNULL(ue.Ultimo_Costo_Entrada_USD, 0) AS DECIMAL(18, 4)) AS Ultimo_Costo_Entrada_USD,
                ue.Fecha_Ultima_Entrada,
                CASE
                    WHEN ISNULL(m.PrecioUnitarioDolares, 0) > 0 THEN 'MAESTRO_PROM'
                    WHEN ISNULL(uk.Costo_Ultimo_Mov_USD, 0) > 0 THEN 'KARDEX_ULT_MOV'
                    ELSE 'SIN_COSTO'
                END AS Fuente_Base
            FROM WH_ItemMast m WITH (NOLOCK)
            INNER JOIN StockConSaldo s ON s.Item = LTRIM(RTRIM(m.Item))
            LEFT JOIN UltimoCostoKardex uk ON uk.Item = LTRIM(RTRIM(m.Item)) AND uk.rn = 1
            LEFT JOIN UltimoCostoEntrada ue ON ue.Item = LTRIM(RTRIM(m.Item)) AND ue.rn = 1
            """
        )
        ahora = _dt.now().strftime("%Y-%m-%d %H:%M:%S")
        lote = []
        for row in cur.fetchall():
            cod = str(row[0] or "").strip().upper()
            if not cod:
                continue
            desc = str(row[1] or "").strip()
            lin_c = str(row[2] or "").strip().upper()
            fam_c = str(row[3] or "").strip().upper()
            lin_d = mapa_lin.get(lin_c, lin_c or "SIN LINEA")
            fam_d = mapa_fam.get((lin_c, fam_c)) or mapa_fam.get(("", fam_c)) or fam_c or lin_d
            st_act = float(row[4] or 0.0)
            if st_act > 0:
                costo_prom = float(row[5] or 0.0)
                ult_ent = float(row[6] or 0.0)
                fecha_ent = str(row[7])[:10] if row[7] else ""
                costo_techo = max(costo_prom, ult_ent)
                fuente_base = str(row[8] or "SIN_COSTO")
                fuente = "TECHO_ULT_ENTRADA" if (ult_ent > costo_prom and ult_ent > 0) else fuente_base
            else:
                costo_prom = 0.0
                ult_ent = 0.0
                fecha_ent = ""
                costo_techo = 0.0
                fuente = "SIN_STOCK"
            lote.append((
                cod, desc, lin_c, lin_d, fam_c, fam_d,
                round(costo_techo, 4), round(costo_prom, 4), round(ult_ent, 4),
                fecha_ent, round(costo_techo, 4), round(st_act, 2), fuente, ahora,
            ))
        conn_sp.close()

        if lote:
            con.execute("DELETE FROM cache_maestro_stock_erp")
            con.executemany(
                """
                INSERT OR REPLACE INTO cache_maestro_stock_erp
                (codigo, descripcion, linea_cod, linea_desc, familia_cod, familia_desc,
                 costo_usd, costo_promedio_usd, ultimo_costo_entrada_usd,
                 fecha_ultima_entrada, costo_techo_usd, stock_actual, fuente_costo, actualizado_en)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                lote,
            )
            con.commit()
            return {"origen": "spring_erp_live_techo", "filas": len(lote), "actualizado_en": ahora}
    except Exception as exc:
        return {"origen": "solo_ml_fallback", "filas": cnt_actual, "error": str(exc)[:180]}

    return {"origen": "cache_sqlite", "filas": cnt_actual, "actualizado_en": None}


@router.get("/stock-valorizado")
def get_stock_valorizado_optimizador(
    familia: str = "",
    almacen: str = "",
    diagnostico: str = "",
    tramo: str = "",
    buscar: str = "",
    piso_mg_pct: float = 30.0,
    solo_repuestos: int = 1,
    incluir_lub_neu: int = 1,
    agrupar_por: str = "linea",
    refrescar_erp: int = 0,
    limit: int = 250,
):
    from datetime import datetime as _dt
    from app_embudo.config import DB_CACHE

    piso_mg = max(0.10, min(0.65, float(piso_mg_pct or 30.0) / 100.0))
    es_solo_rep = (int(solo_repuestos) == 1)
    inc_lub_neu = (int(incluir_lub_neu) == 1)
    modo_grupo = "familia" if str(agrupar_por or "").strip().lower() == "familia" else "linea"

    with sqlite3.connect(DB_CACHE) as con:
        con.row_factory = sqlite3.Row
        erp_sync_info = _asegurar_cache_maestro_stock_erp(con, forzar=(int(refrescar_erp) == 1))

        all_alm = [
            str(r[0]).strip().upper()
            for r in con.execute(
                "SELECT DISTINCT TRIM(Almacen) FROM stock_actual WHERE Stock_Actual > 0 AND TRIM(Almacen) <> '' ORDER BY 1"
            ).fetchall()
        ]
        almacenes_disp = [a for a in all_alm if (not es_solo_rep or not _es_almacen_no_repuesto(a))]

        ref_row = con.execute(
            "SELECT MAX(substr(CAST(fecha AS TEXT), 1, 10)) FROM velocimetro_oficial_detalle"
        ).fetchone()
        fecha_ref_str = str(ref_row[0] or _dt.now().strftime("%Y-%m-%d"))[:10]
        try:
            fecha_ref_dt = _dt.strptime(fecha_ref_str, "%Y-%m-%d")
        except Exception:
            fecha_ref_dt = _dt.now()
            fecha_ref_str = fecha_ref_dt.strftime("%Y-%m-%d")

        meses_transcurridos = max(1.0, fecha_ref_dt.month - 1 + (fecha_ref_dt.day / 30.0))

        raw_stock = con.execute(
            """
            SELECT
                UPPER(TRIM(Codigo_Repuesto)) AS sku,
                UPPER(TRIM(Almacen)) AS alm,
                COALESCE(Stock_Actual, 0.0) AS st_act,
                COALESCE(Stock_Comprometido, 0.0) AS st_comp,
                COALESCE(Stock_Disponible, 0.0) AS st_disp
            FROM stock_actual
            WHERE COALESCE(Stock_Actual, 0.0) > 0
            """
        ).fetchall()

        erp_map = {}
        for r in con.execute("SELECT * FROM cache_maestro_stock_erp").fetchall():
            erp_map[str(r["codigo"]).strip().upper()] = dict(r)

        ml_map = {}
        if con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='ml_catalogo_skus'").fetchone()[0]:
            for r in con.execute("SELECT * FROM ml_catalogo_skus").fetchall():
                ml_map[str(r["Codigo_Repuesto"]).strip().upper()] = dict(r)

        elas_map = {}
        if con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='ml_elasticidad_lineas'").fetchone()[0]:
            for r in con.execute("SELECT * FROM ml_elasticidad_lineas").fetchall():
                elas_map[str(r["Linea_Producto"]).strip().upper()] = dict(r)

        vel_map = {}
        vel_rows = con.execute(
            """
            SELECT
                UPPER(TRIM(codigo_repuesto)) AS sku,
                MAX(substr(CAST(fecha AS TEXT), 1, 10)) AS ultima_venta,
                SUM(CASE WHEN anno = 2026 THEN COALESCE(cantidad, 0.0) ELSE 0.0 END) AS und_2026,
                SUM(CASE WHEN anno = 2026 THEN COALESCE(venta_neta_usd, 0.0) ELSE 0.0 END) AS venta_2026,
                SUM(CASE WHEN substr(CAST(fecha AS TEXT), 1, 10) >= date(?, '-90 day') THEN COALESCE(cantidad, 0.0) ELSE 0.0 END) AS und_ult_90d,
                SUM(CASE WHEN substr(CAST(fecha AS TEXT), 1, 10) >= date(?, '-180 day')
                          AND substr(CAST(fecha AS TEXT), 1, 10) < date(?, '-90 day') THEN COALESCE(cantidad, 0.0) ELSE 0.0 END) AS und_prev_90d,
                AVG(CASE
                    WHEN COALESCE(costo_maestro_usd, 0.0) > 0 THEN costo_maestro_usd
                    WHEN COALESCE(cantidad, 0.0) > 0 AND COALESCE(costo_usd, 0.0) > 0 THEN costo_usd / cantidad
                    ELSE NULL
                END) AS costo_vel_usd,
                MAX(descripcion_repuesto) AS desc_vel
            FROM velocimetro_oficial_detalle
            WHERE TRIM(COALESCE(codigo_repuesto, '')) <> '' AND COALESCE(venta_neta_usd, 0.0) > 0
            GROUP BY UPPER(TRIM(codigo_repuesto))
            """,
            (fecha_ref_str, fecha_ref_str, fecha_ref_str),
        ).fetchall()
        for r in vel_rows:
            vel_map[str(r["sku"])] = dict(r)

    alm_f = almacen.strip().upper()
    stock_por_sku = {}
    excl_stats = {
        "almacenes_no_rep_usd": 0.0,
        "almacenes_no_rep_skus": set(),
        "vehiculos_usd": 0.0,
        "activo_fijo_usd": 0.0,
        "insumos_usd": 0.0,
        "lubricantes_neum_usd": 0.0,
        "skus_excluidos_regla": 0,
    }

    for r in raw_stock:
        sku = str(r["sku"])
        alm = str(r["alm"])
        st_a = float(r["st_act"] or 0.0)
        st_d = float(r["st_disp"] or 0.0)
        if st_a <= 0:
            continue

        if alm_f and alm != alm_f:
            continue

        if es_solo_rep and not alm_f and _es_almacen_no_repuesto(alm):
            erp_e = erp_map.get(sku)
            ml_e = ml_map.get(sku)
            c_e = (float(ml_e.get("Costo_Kardex_Ref") or 0.0) if ml_e else 0.0) or (float(erp_e.get("costo_usd") or 0.0) if erp_e else 0.0)
            excl_stats["almacenes_no_rep_usd"] += st_a * c_e
            excl_stats["almacenes_no_rep_skus"].add(sku)
            continue

        agg = stock_por_sku.get(sku)
        if agg is None:
            stock_por_sku[sku] = [st_a, st_d]
        else:
            agg[0] += st_a
            agg[1] += st_d

    fam_agg = {}
    items_filtrados = []

    fam_f = familia.strip().upper()
    diag_f = diagnostico.strip().upper()
    tramo_f = tramo.strip().upper()
    busc_f = buscar.strip().upper()

    tot_valor_usd = 0.0
    tot_inmov_180_usd = 0.0
    tot_skus = 0
    tot_skus_friccion = 0
    tot_skus_frenados = 0
    tot_caja_liberable = 0.0
    sum_mg_sug_pond = 0.0
    sum_venta_sug_pond = 0.0

    for sku, (st_act, st_disp) in stock_por_sku.items():
        if st_act <= 0:
            continue

        ml = ml_map.get(sku)
        erp = erp_map.get(sku)
        vel = vel_map.get(sku)

        desc = str(
            (ml.get("Descripcion_Repuesto") if ml else None)
            or (erp.get("descripcion") if erp else None)
            or (vel.get("desc_vel") if vel else None)
            or "SIN DESCRIPCION"
        ).strip()

        lcod = str(erp.get("linea_cod") or "").strip().upper() if erp else ""
        ldesc_erp = str(erp.get("linea_desc") or "").strip().upper() if erp else ""
        fdesc_erp = str(erp.get("familia_desc") or "").strip().upper() if erp else ""
        linea_ml = str(ml.get("Linea_Producto") or "").strip().upper() if ml else ""

        costo_ml = float(ml.get("Costo_Kardex_Ref") or 0.0) if ml else 0.0
        costo_erp = float(erp.get("costo_usd") or 0.0) if erp else 0.0
        costo_vel = float(vel.get("costo_vel_usd") or 0.0) if vel else 0.0
        costo_unit = costo_ml if costo_ml > 0 else (costo_erp if costo_erp > 0 else costo_vel)
        valor_stock = round(st_act * costo_unit, 2)

        if es_solo_rep:
            motivo = _motivo_exclusion_no_repuesto(lcod, ldesc_erp or linea_ml, fdesc_erp, desc, inc_lub_neu)
            if motivo:
                excl_stats[f"{motivo}_usd"] += valor_stock
                excl_stats["skus_excluidos_regla"] += 1
                continue

        if modo_grupo == "familia":
            familia_lbl = (fdesc_erp or ldesc_erp or linea_ml or "SIN FAMILIA").upper()
        else:
            familia_lbl = (ldesc_erp or linea_ml or fdesc_erp or "SIN LINEA").upper()

        tot_valor_usd += valor_stock
        tot_skus += 1

        ult_venta = vel.get("ultima_venta") if vel else None
        if ult_venta:
            try:
                dias_sv = max(0, (fecha_ref_dt - _dt.strptime(str(ult_venta)[:10], "%Y-%m-%d")).days)
            except Exception:
                dias_sv = 999
        else:
            dias_sv = 999

        und_2026 = float(vel.get("und_2026") or 0.0) if vel else 0.0
        und_u90 = float(vel.get("und_ult_90d") or 0.0) if vel else 0.0
        und_p90 = float(vel.get("und_prev_90d") or 0.0) if vel else 0.0
        prom_mensual_und = und_2026 / meses_transcurridos if und_2026 > 0 else 0.0
        cobertura_m = round(st_act / prom_mensual_und, 1) if prom_mensual_und > 0 else 99.9

        if dias_sv <= 90:
            tramo_lbl = "0-90D"
        elif dias_sv <= 180:
            tramo_lbl = "91-180D"
        elif dias_sv <= 365:
            tramo_lbl = "181-365D"
        else:
            tramo_lbl = ">365D_SIN_VENTA"

        if dias_sv > 180:
            tot_inmov_180_usd += valor_stock

        es_frenado = (und_p90 >= 2.0 and und_u90 <= 0.0)
        if es_frenado:
            tot_skus_frenados += 1

        cots_hist = int(ml.get("cots_hist") or 0) if ml else 0
        win_rate = float(ml.get("WinRate_Hist_Pct") or 0.0) if ml else 0.0
        precio_lista = float(ml.get("Precio_Lista_Ref") or 0.0) if ml else 0.0
        precio_cot = float(ml.get("Precio_Cot_Hist") or precio_lista) if ml else 0.0
        piso_ml_13 = float(ml.get("Piso_ML_1_3") or 0.0) if ml else 0.0
        piso_ml_49 = float(ml.get("Piso_ML_4_9") or 0.0) if ml else 0.0
        beta_lin = float(ml.get("Beta_Linea") or 0.0) if ml else 0.0
        if beta_lin == 0.0 and linea_ml in elas_map:
            beta_lin = float(elas_map[linea_ml].get("Beta_LogP") or -1.5)
        if beta_lin >= -0.2:
            beta_lin = -1.5

        sobrestock = (dias_sv > 180 or cobertura_m >= 6.0)
        if sobrestock and cots_hist >= 3 and win_rate < 15.0:
            diag_lbl = "FRICCION_PRECIO"
        elif (dias_sv > 90 or cobertura_m >= 6.0) and cots_hist >= 2 and win_rate < 35.0:
            diag_lbl = "OPORTUNIDAD_ML"
        elif es_frenado:
            diag_lbl = "SKU_FRENADO"
        elif dias_sv > 180 or und_2026 <= 0:
            diag_lbl = "INMOVILIZADO_SIN_DEMANDA"
        else:
            diag_lbl = "ROTACION_SALUDABLE"

        precio_base = precio_cot if precio_cot > 0 else precio_lista
        piso_protegido_mg = round(costo_unit / (1.0 - piso_mg), 2) if costo_unit > 0 else 0.0
        piso_final = max(piso_protegido_mg, piso_ml_49 if piso_ml_49 > 0 else 0.0)

        precio_sugerido = round(precio_base, 2)
        delta_precio_pct = 0.0
        mg_actual_pct = round(((precio_base - costo_unit) / precio_base) * 100.0, 1) if precio_base > 0 and costo_unit > 0 else 0.0
        mg_sug_pct = mg_actual_pct
        caja_liberable = 0.0

        if diag_lbl in ("FRICCION_PRECIO", "OPORTUNIDAD_ML") and precio_base > 0 and costo_unit > 0:
            factor_desc = 0.14 if diag_lbl == "FRICCION_PRECIO" else 0.08
            if abs(beta_lin) >= 2.2:
                factor_desc = min(0.16, factor_desc + 0.02)
            cand_precio = round(precio_base * (1.0 - factor_desc), 2)
            if piso_ml_13 > 0 and cand_precio < piso_ml_13 and piso_ml_13 < precio_base:
                cand_precio = max(cand_precio, round(piso_ml_13, 2))
            precio_sugerido = round(max(cand_precio, piso_final), 2)
            if precio_sugerido < precio_base:
                delta_precio_pct = round(((precio_sugerido / precio_base) - 1.0) * 100.0, 1)
                mg_sug_pct = round(((precio_sugerido - costo_unit) / precio_sugerido) * 100.0, 1)
                und_objetivo = max(1.0, round(st_disp * 0.35, 1))
                caja_liberable = round(und_objetivo * precio_sugerido, 2)
                tot_caja_liberable += caja_liberable
                sum_mg_sug_pond += caja_liberable * (mg_sug_pct / 100.0)
                sum_venta_sug_pond += caja_liberable

        if diag_lbl == "FRICCION_PRECIO":
            tot_skus_friccion += 1

        fa = fam_agg.get(familia_lbl)
        if fa is None:
            fa = {
                "familia": familia_lbl,
                "skus": 0,
                "stock_total": 0.0,
                "valor_total_usd": 0.0,
                "val_0_90": 0.0,
                "val_91_180": 0.0,
                "val_181_365": 0.0,
                "val_gt_365": 0.0,
                "skus_friccion": 0,
                "skus_frenados": 0,
                "caja_liberable_usd": 0.0,
            }
            fam_agg[familia_lbl] = fa
        fa["skus"] += 1
        fa["stock_total"] += st_act
        fa["valor_total_usd"] += valor_stock
        if tramo_lbl == "0-90D":
            fa["val_0_90"] += valor_stock
        elif tramo_lbl == "91-180D":
            fa["val_91_180"] += valor_stock
        elif tramo_lbl == "181-365D":
            fa["val_181_365"] += valor_stock
        else:
            fa["val_gt_365"] += valor_stock
        if diag_lbl in ("FRICCION_PRECIO", "OPORTUNIDAD_ML"):
            fa["skus_friccion"] += 1
            fa["caja_liberable_usd"] += caja_liberable
        if es_frenado:
            fa["skus_frenados"] += 1

        if fam_f and familia_lbl != fam_f:
            continue
        if diag_f:
            if diag_f == "OPORTUNIDADES_ALL":
                if diag_lbl not in ("FRICCION_PRECIO", "OPORTUNIDAD_ML"):
                    continue
            elif diag_lbl != diag_f:
                continue
        if tramo_f and tramo_lbl != tramo_f:
            continue
        if busc_f and (busc_f not in sku and busc_f not in desc.upper() and busc_f not in familia_lbl):
            continue

        items_filtrados.append({
            "sku": sku,
            "descripcion": desc[:70],
            "familia": familia_lbl,
            "stock_actual": round(st_act, 1),
            "stock_disp": round(st_disp, 1),
            "costo_unit_usd": round(costo_unit, 2),
            "valor_stock_usd": valor_stock,
            "ultima_venta": ult_venta or "Sin venta 2026",
            "dias_sin_venta": dias_sv if dias_sv < 999 else None,
            "tramo": tramo_lbl,
            "und_2026": round(und_2026, 1),
            "cobertura_meses": cobertura_m,
            "cots_hist": cots_hist,
            "win_rate_pct": round(win_rate, 1),
            "diagnostico": diag_lbl,
            "es_frenado": es_frenado,
            "precio_base_usd": round(precio_base, 2),
            "piso_protegido_usd": round(piso_final, 2),
            "precio_sugerido_usd": precio_sugerido,
            "delta_precio_pct": delta_precio_pct,
            "mg_actual_pct": mg_actual_pct,
            "mg_sugerido_pct": mg_sug_pct,
            "caja_liberable_usd": caja_liberable,
        })

    resumen_familias = []
    for fa in fam_agg.values():
        vt = round(fa["valor_total_usd"], 2)
        inm = round(fa["val_181_365"] + fa["val_gt_365"], 2)
        resumen_familias.append({
            "familia": fa["familia"],
            "skus": fa["skus"],
            "stock_total": round(fa["stock_total"], 1),
            "valor_total_usd": vt,
            "val_0_90": round(fa["val_0_90"], 2),
            "val_91_180": round(fa["val_91_180"], 2),
            "val_181_365": round(fa["val_181_365"], 2),
            "val_gt_365": round(fa["val_gt_365"], 2),
            "inmov_180_usd": inm,
            "pct_inmov_180": round((inm / vt) * 100.0, 1) if vt > 0 else 0.0,
            "skus_friccion": fa["skus_friccion"],
            "skus_frenados": fa["skus_frenados"],
            "caja_liberable_usd": round(fa["caja_liberable_usd"], 2),
        })
    resumen_familias.sort(key=lambda x: -x["valor_total_usd"])

    if diag_f in ("FRICCION_PRECIO", "OPORTUNIDAD_ML", "OPORTUNIDADES_ALL"):
        items_filtrados.sort(key=lambda x: (-x["caja_liberable_usd"], -x["valor_stock_usd"]))
    else:
        items_filtrados.sort(key=lambda x: -x["valor_stock_usd"])

    mg_prom_opt = round((sum_mg_sug_pond / sum_venta_sug_pond) * 100.0, 1) if sum_venta_sug_pond > 0 else round(piso_mg * 100.0, 1)
    lim = max(20, min(1000, int(limit or 250)))

    total_depurado_usd = round(
        excl_stats["almacenes_no_rep_usd"]
        + excl_stats["vehiculos_usd"]
        + excl_stats["activo_fijo_usd"]
        + excl_stats["insumos_usd"]
        + excl_stats["lubricantes_neum_usd"],
        2,
    )

    return {
        "ok": True,
        "fecha_referencia": fecha_ref_str,
        "piso_mg_pct": round(piso_mg * 100.0, 1),
        "solo_repuestos": es_solo_rep,
        "incluir_lub_neu": inc_lub_neu,
        "agrupar_por": modo_grupo,
        "erp_sync": erp_sync_info,
        "almacenes": almacenes_disp,
        "exclusiones": {
            "total_depurado_usd": total_depurado_usd,
            "almacenes_no_rep_usd": round(excl_stats["almacenes_no_rep_usd"], 2),
            "almacenes_no_rep_skus": len(excl_stats["almacenes_no_rep_skus"]),
            "vehiculos_usd": round(excl_stats["vehiculos_usd"], 2),
            "activo_fijo_usd": round(excl_stats["activo_fijo_usd"], 2),
            "insumos_usd": round(excl_stats["insumos_usd"], 2),
            "lubricantes_neum_usd": round(excl_stats["lubricantes_neum_usd"], 2),
            "skus_excluidos_regla": excl_stats["skus_excluidos_regla"],
        },
        "kpis": {
            "total_skus": tot_skus,
            "valor_total_usd": round(tot_valor_usd, 2),
            "inmovilizado_180_usd": round(tot_inmov_180_usd, 2),
            "pct_inmovilizado_180": round((tot_inmov_180_usd / tot_valor_usd) * 100.0, 1) if tot_valor_usd > 0 else 0.0,
            "skus_friccion_precio": tot_skus_friccion,
            "skus_frenados": tot_skus_frenados,
            "caja_liberable_usd": round(tot_caja_liberable, 2),
            "margen_protegido_prom_pct": mg_prom_opt,
            "skus_filtrados": len(items_filtrados),
        },
        "resumen_familias": resumen_familias,
        "items": items_filtrados[:lim],
    }


def _construir_mapa_logistica_core(
    categoria: str = "",
    almacen: str = "",
    solo_en_alm_repuestos: int = 0,
    buscar: str = "",
    refrescar_erp: int = 0,
):
    from app_embudo.config import DB_CACHE

    with sqlite3.connect(DB_CACHE) as con:
        con.row_factory = sqlite3.Row
        erp_sync_info = _asegurar_cache_maestro_stock_erp(con, forzar=(int(refrescar_erp) == 1))

        raw_stock = con.execute(
            """
            SELECT
                UPPER(TRIM(Codigo_Repuesto)) AS sku,
                UPPER(TRIM(Almacen)) AS alm,
                COALESCE(Stock_Actual, 0.0) AS st_act,
                COALESCE(Stock_Disponible, 0.0) AS st_disp
            FROM stock_actual
            WHERE COALESCE(Stock_Actual, 0.0) > 0
            """
        ).fetchall()

        erp_map = {}
        for r in con.execute("SELECT * FROM cache_maestro_stock_erp").fetchall():
            erp_map[str(r["codigo"]).strip().upper()] = dict(r)

        ml_map = {}
        if con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='ml_catalogo_skus'").fetchone()[0]:
            for r in con.execute("SELECT Codigo_Repuesto, Descripcion_Repuesto, Linea_Producto, Costo_Kardex_Ref FROM ml_catalogo_skus").fetchall():
                ml_map[str(r["Codigo_Repuesto"]).strip().upper()] = dict(r)

    # Agrupar por SKU unicamente las existencias que corresponden a Logistica/Insumos/Pinturas/Utiles/Herramientas
    sku_buckets = {}
    almacenes_set = set()

    for r in raw_stock:
        sku = str(r["sku"])
        alm = str(r["alm"])
        st_a = float(r["st_act"] or 0.0)
        st_d = float(r["st_disp"] or 0.0)
        if st_a <= 0 or _es_almacen_vehiculo(alm):
            continue

        erp = erp_map.get(sku)
        ml = ml_map.get(sku)
        lcod = str(erp.get("linea_cod") or "").strip().upper() if erp else ""
        ldesc = str(erp.get("linea_desc") or "").strip().upper() if erp else ""
        fdesc = str(erp.get("familia_desc") or "").strip().upper() if erp else ""
        desc = str(
            (erp.get("descripcion") if erp else None)
            or (ml.get("Descripcion_Repuesto") if ml else None)
            or "SIN DESCRIPCION"
        ).strip()

        if _es_item_vehiculo(lcod, ldesc, fdesc):
            continue

        es_alm_log = _es_almacen_logistica(alm)
        motivo_regla = _motivo_exclusion_no_repuesto(lcod, ldesc, fdesc, desc, incluir_lub_neu=True)
        es_item_log = bool(motivo_regla and motivo_regla != "vehiculos")

        if not es_alm_log and not es_item_log:
            continue

        almacenes_set.add(alm)
        cat_fila = _clasificar_categoria_logistica(alm, lcod, ldesc, fdesc, desc)

        costo_erp = float(erp.get("costo_usd") or 0.0) if erp else 0.0
        costo_ml = float(ml.get("Costo_Kardex_Ref") or 0.0) if ml else 0.0
        costo_u = costo_ml if costo_ml > 0 else costo_erp

        b = sku_buckets.get(sku)
        if b is None:
            b = {
                "sku": sku,
                "descripcion": desc,
                "linea_cod": lcod or "-",
                "linea_desc": ldesc or "SIN LINEA",
                "familia_desc": fdesc or ldesc or "SIN FAMILIA",
                "categoria": cat_fila,
                "costo_unit_usd": round(costo_u, 2),
                "stock_actual": 0.0,
                "stock_disp": 0.0,
                "almacenes_qty": {},
                "en_alm_repuestos": False,
                "en_alm_logistica": False,
            }
            sku_buckets[sku] = b
        else:
            # Priorizar categoria especifica sobre generica
            prioridad_cat = {
                "PINTURAS_THINNER_CINTAS": 1,
                "UTILES_OFICINA_LIMPIEZA": 2,
                "HERRAMIENTAS_ACTIVO_FIJO": 3,
                "INSUMOS_TALLER_EPP": 4,
                "OBSOLETOS_FLOTA_INT": 5,
            }
            if prioridad_cat.get(cat_fila, 9) < prioridad_cat.get(b["categoria"], 9):
                b["categoria"] = cat_fila

        b["stock_actual"] += st_a
        b["stock_disp"] += st_d
        b["almacenes_qty"][alm] = b["almacenes_qty"].get(alm, 0.0) + st_a
        if es_alm_log:
            b["en_alm_logistica"] = True
        else:
            b["en_alm_repuestos"] = True

    cat_f = categoria.strip().upper()
    alm_f = almacen.strip().upper()
    solo_rep_f = (int(solo_en_alm_repuestos) == 1)
    busc_f = buscar.strip().upper()

    resumen_cat = {
        k: {
            "categoria": k,
            "label": v,
            "skus": 0,
            "stock_total": 0.0,
            "valor_total_usd": 0.0,
            "skus_en_alm_rep": 0,
            "valor_en_alm_rep_usd": 0.0,
        }
        for k, v in LOGISTICA_CAT_LABELS.items()
    }
    resumen_alm = {}

    tot_skus = 0
    tot_und = 0.0
    tot_usd = 0.0
    tot_en_rep_skus = 0
    tot_en_rep_usd = 0.0

    items_filtrados = []

    for b in sku_buckets.values():
        # Si hay filtro de almacen, calcular solo la cantidad de ese almacen
        if alm_f:
            if alm_f not in b["almacenes_qty"]:
                continue
            st_a_eff = float(b["almacenes_qty"][alm_f])
            st_d_eff = min(float(b["stock_disp"]), st_a_eff)
        else:
            st_a_eff = float(b["stock_actual"])
            st_d_eff = float(b["stock_disp"])

        val_usd = round(st_a_eff * float(b["costo_unit_usd"]), 2)
        cat_k = b["categoria"]
        rc = resumen_cat[cat_k]
        rc["skus"] += 1
        rc["stock_total"] += st_a_eff
        rc["valor_total_usd"] += val_usd
        if b["en_alm_repuestos"]:
            rc["skus_en_alm_rep"] += 1
            rc["valor_en_alm_rep_usd"] += val_usd

        tot_skus += 1
        tot_und += st_a_eff
        tot_usd += val_usd
        if b["en_alm_repuestos"]:
            tot_en_rep_skus += 1
            tot_en_rep_usd += val_usd

        for a_k, q_a in b["almacenes_qty"].items():
            if alm_f and a_k != alm_f:
                continue
            ra = resumen_alm.get(a_k)
            if ra is None:
                ra = {
                    "almacen": a_k,
                    "tipo_almacen": "LOGISTICA" if _es_almacen_logistica(a_k) else "REPUESTOS (MEZCLADO)",
                    "skus": 0,
                    "stock_total": 0.0,
                    "valor_total_usd": 0.0,
                }
                resumen_alm[a_k] = ra
            ra["skus"] += 1
            ra["stock_total"] += q_a
            ra["valor_total_usd"] += round(q_a * float(b["costo_unit_usd"]), 2)

        if cat_f and cat_k != cat_f:
            continue
        if solo_rep_f and not b["en_alm_repuestos"]:
            continue
        if busc_f:
            hay = (
                busc_f in b["sku"]
                or busc_f in b["descripcion"].upper()
                or busc_f in b["linea_desc"]
                or busc_f in b["familia_desc"]
                or any(busc_f in a_n for a_n in b["almacenes_qty"].keys())
            )
            if not hay:
                continue

        alm_det = ", ".join(
            f"{a_k}: {int(q) if float(q).is_integer() else round(q, 1)}"
            for a_k, q in sorted(b["almacenes_qty"].items(), key=lambda kv: -kv[1])
        )
        ubic_flag = "EN ALM. REPUESTOS" if (b["en_alm_repuestos"] and not b["en_alm_logistica"]) else (
            "MIXTO (REP+LOG)" if (b["en_alm_repuestos"] and b["en_alm_logistica"]) else "ALM. LOGISTICA"
        )

        items_filtrados.append({
            "sku": b["sku"],
            "descripcion": b["descripcion"][:85],
            "categoria": cat_k,
            "categoria_label": LOGISTICA_CAT_LABELS.get(cat_k, cat_k),
            "linea_cod": b["linea_cod"],
            "linea_desc": b["linea_desc"],
            "familia_desc": b["familia_desc"],
            "almacenes_detalle": alm_det,
            "n_almacenes": len(b["almacenes_qty"]),
            "stock_actual": round(st_a_eff, 1),
            "stock_disp": round(st_d_eff, 1),
            "costo_unit_usd": round(float(b["costo_unit_usd"]), 2),
            "valor_stock_usd": val_usd,
            "ubicacion_tipo": ubic_flag,
            "en_alm_repuestos": b["en_alm_repuestos"],
        })

    items_filtrados.sort(key=lambda x: (-x["valor_stock_usd"], -x["stock_actual"], x["sku"]))

    lista_cats = []
    for rc in resumen_cat.values():
        lista_cats.append({
            "categoria": rc["categoria"],
            "label": rc["label"],
            "skus": rc["skus"],
            "stock_total": round(rc["stock_total"], 1),
            "valor_total_usd": round(rc["valor_total_usd"], 2),
            "skus_en_alm_rep": rc["skus_en_alm_rep"],
            "valor_en_alm_rep_usd": round(rc["valor_en_alm_rep_usd"], 2),
        })
    lista_cats.sort(key=lambda x: -x["valor_total_usd"])

    lista_alms = sorted(
        [
            {
                "almacen": ra["almacen"],
                "tipo_almacen": ra["tipo_almacen"],
                "skus": ra["skus"],
                "stock_total": round(ra["stock_total"], 1),
                "valor_total_usd": round(ra["valor_total_usd"], 2),
            }
            for ra in resumen_alm.values()
        ],
        key=lambda x: -x["valor_total_usd"],
    )

    return {
        "ok": True,
        "erp_sync": erp_sync_info,
        "almacenes": sorted(almacenes_set),
        "kpis": {
            "total_skus": tot_skus,
            "total_unidades": round(tot_und, 1),
            "valor_total_usd": round(tot_usd, 2),
            "en_alm_rep_skus": tot_en_rep_skus,
            "en_alm_rep_usd": round(tot_en_rep_usd, 2),
            "skus_filtrados": len(items_filtrados),
        },
        "resumen_categorias": lista_cats,
        "resumen_almacenes": lista_alms,
        "items_all": items_filtrados,
    }


@router.get("/stock-logistica")
def get_stock_mapa_logistica(
    categoria: str = "",
    almacen: str = "",
    solo_en_alm_repuestos: int = 0,
    buscar: str = "",
    refrescar_erp: int = 0,
    limit: int = 400,
):
    res = _construir_mapa_logistica_core(
        categoria=categoria,
        almacen=almacen,
        solo_en_alm_repuestos=solo_en_alm_repuestos,
        buscar=buscar,
        refrescar_erp=refrescar_erp,
    )
    lim = max(50, min(2000, int(limit or 400)))
    items = res.pop("items_all")
    res["items"] = items[:lim]
    return res


@router.get("/stock-logistica/export-csv")
def export_stock_mapa_logistica_csv(
    categoria: str = "",
    almacen: str = "",
    solo_en_alm_repuestos: int = 0,
    buscar: str = "",
):
    res = _construir_mapa_logistica_core(
        categoria=categoria,
        almacen=almacen,
        solo_en_alm_repuestos=solo_en_alm_repuestos,
        buscar=buscar,
        refrescar_erp=0,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "SKU",
        "Descripcion",
        "Categoria_Logistica",
        "Linea_Cod",
        "Linea_ERP",
        "Familia_ERP",
        "Ubicacion_Control",
        "Almacenes_y_Cantidades",
        "Stock_Actual_Total",
        "Stock_Disponible",
        "Costo_Unit_USD",
        "Valor_Total_USD",
    ])
    for it in res["items_all"]:
        writer.writerow([
            it["sku"],
            it["descripcion"],
            it["categoria_label"],
            it["linea_cod"],
            it["linea_desc"],
            it["familia_desc"],
            it["ubicacion_tipo"],
            it["almacenes_detalle"],
            it["stock_actual"],
            it["stock_disp"],
            it["costo_unit_usd"],
            it["valor_stock_usd"],
        ])
    data_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return StreamingResponse(
        io.BytesIO(data_bytes),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=mapa_logistica_insumos_utiles_pinturas.csv"},
    )
# === [MODULO_STOCK_ML_END] ===
