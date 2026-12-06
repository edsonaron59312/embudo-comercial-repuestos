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
    _user: dict = Depends(require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL", "JEFE_ZONA")),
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
                ROUND(cat.Costo_Kardex_Ref, 2) AS Costo_Kardex_USD,
                ROUND((1.0 - MIN(c.Precio_Base_USD) / cat.Precio_Lista_Ref) * 100.0, 1) AS Erosion_Lista_Pct
            FROM "{tabla_cot}" c
            INNER JOIN ml_catalogo_skus cat
                ON TRIM(c.Codigo_Repuesto) = cat.Codigo_Repuesto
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
    _user: dict = Depends(require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL", "JEFE_ZONA")),
):
    q_clean = f"%{q.strip()}%"
    con = sqlite3.connect(settings.db_cache, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT Codigo_Repuesto, Descripcion_Repuesto, Linea_Producto, Marca, Grupo_AB,
                   Precio_Lista_Ref, Costo_Kardex_Ref, Piso_ML_1_3, Piso_ML_4_9, Piso_ML_10_Mas, cots_hist
            FROM ml_catalogo_skus
            WHERE Codigo_Repuesto LIKE ? OR Descripcion_Repuesto LIKE ?
            ORDER BY (CASE WHEN UPPER(Codigo_Repuesto) = UPPER(?) THEN 0 ELSE 1 END), cots_hist DESC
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
    _user: dict = Depends(require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL", "JEFE_ZONA")),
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
    _user: dict = Depends(require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL", "JEFE_ZONA")),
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
        costo = float(sku["Costo_Kardex_Ref"])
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

        # Si es Flota Pareto A comprando volumen (>=4), se habilita un escalon corporativo adicional de 2%, respetando piso Kardex
        guardrail_kardex = round(costo * 1.12, 2)
        if seg_cli == "FLOTA_PARETO_A" and qty >= 4:
            piso_tramo = round(max(piso_tramo * 0.98, guardrail_kardex), 2)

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
            mg_unit = p_c - costo
            mg_pct = (mg_unit / p_c * 100.0) if p_c > 0 else 0.0
            util_esp = prob * mg_unit * qty
            util_fac = mg_unit * qty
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
            "margen_kardex_pct": round((p_prop - costo) / p_prop * 100.0, 1) if p_prop > 0 else 0.0,
            "utilidad_esperada_usd": round(prob_prop * (p_prop - costo) * qty, 2),
            "utilidad_si_cierra_usd": round((p_prop - costo) * qty, 2),
            "diferencia_vs_optimo_usd": round((p_prop - best_pt["precio_unit"]) * qty, 2),
            "diferencia_vs_piso_tramo_usd": round((p_prop - piso_tramo) * qty, 2),
        }

        if p_prop < guardrail_kardex:
            semaforo = "RECHAZAR_RIESGO_KARDEX"
            mensaje = f"Precio debajo del umbral critico de costo Kardex (${guardrail_kardex:.2f}). Destruye rentabilidad."
        elif p_prop < piso_tramo * 0.995:
            fuga_lote = (piso_tramo - p_prop) * qty
            semaforo = "REQUIERE_APROBACION_GERENCIA"
            mensaje = f"Debajo del Piso ML para {tramo_lbl} (${piso_tramo:.2f}). Deja ${fuga_lote:,.2f} sobre la mesa en las {qty:g} und."
        else:
            semaforo = "APROBADO_AUTONOMO"
            mensaje = f"Dentro de banda optima para {tramo_lbl}. Maximiza captura de margen sin comprometer cierre."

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
