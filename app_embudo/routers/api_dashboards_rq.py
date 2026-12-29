"""Endpoints analiticos (Dashboard Senior) para Requisiciones OC/Importaciones y Transito entre Almacenes."""
from __future__ import annotations

import re
import time
from collections import Counter, defaultdict
from datetime import datetime
from statistics import median
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app_embudo.core.security import DataScope, get_data_scope, require_module_or_roles
from app_embudo.core.zona_asesores_scope import coincide_asesor_zona, obtener_zona_jefe_scope
from app_embudo.integrations.spring_erp import open_spring_connection
from app_embudo.routers.api_ordenes_compra import (
    _clasificar_area_consulta_oc,
    _clasificar_area_rq_oc,
    _clean_str,
    _es_no_repuesto_oc,
    _fmt_date,
    _obtener_dep_map,
    _to_float,
)
from app_embudo.routers.api_transito_almacenes import (
    _es_no_repuesto_transferencia,
    _normalizar_zona_almacen,
    _resolver_zona_jefe_scope,
)

oc_dash_router = APIRouter(
    prefix="/api/ordenes-compra",
    tags=["Dashboard Analitico OC y RQ"],
    dependencies=[
        Depends(
            require_module_or_roles(
                "ordenes_compra",
                "ADMIN_MAESTRO",
                "GERENCIA_REPUESTOS",
                "JEFE_ABASTECIMIENTO",
                "JEFE_COMERCIAL",
                "JEFE_ZONA",
            )
        )
    ],
)

tr_dash_router = APIRouter(
    prefix="/api/transito-almacenes",
    tags=["Dashboard Analitico Transito Almacenes"],
    dependencies=[
        Depends(
            require_module_or_roles(
                "transito_almacenes",
                "ADMIN_MAESTRO",
                "GERENCIA_REPUESTOS",
                "JEFE_ABASTECIMIENTO",
                "JEFE_ZONA",
            )
        )
    ],
)

EST_SP_MAP = {
    "PR": "En Preparación",
    "RV": "Revisada",
    "RE": "Rechazada",
    "AP": "Aprobada",
    "CO": "Completada",
    "CE": "Cerrada",
    "AN": "Anulada",
    "CA": "Anulada",
}

PRIO_MAP = {"3": "Muy Urgente", "2": "Urgente", "1": "Normal"}

_DASH_CACHE: dict[tuple, dict[str, Any]] = {}
_CACHE_TTL_SEC = 120.0


def _cache_get(key: tuple, forzar: bool = False):
    if forzar:
        return None
    ent = _DASH_CACHE.get(key)
    if ent and (time.monotonic() - ent["ts"]) < _CACHE_TTL_SEC:
        return ent["data"]
    return None


def _cache_set(key: tuple, data: Any):
    if len(_DASH_CACHE) >= 16:
        oldest = min(_DASH_CACHE, key=lambda k: _DASH_CACHE[k]["ts"])
        _DASH_CACHE.pop(oldest, None)
    _DASH_CACHE[key] = {"ts": time.monotonic(), "data": data}


def _cargar_raw_oc_rq_dashboard(dias_i: int, solo_rep: bool, forzar: bool = False) -> list[dict[str, Any]]:
    ck = ("oc_rq_dash", dias_i, solo_rep)
    cached = _cache_get(ck, forzar=forzar)
    if cached is not None:
        return cached

    conn = open_spring_connection()
    docs_out: list[dict[str, Any]] = []
    try:
        cur = conn.cursor()
        dep_map = _obtener_dep_map(cur)
        rep_filter = (
            "AND ISNULL(rc.AlmacenCodigo, '') NOT IN ('UTILES','ALMBARINSU','ALMATOLINS','OBSOLETOS','OBSOLETOGB','OBSOLETOSH','ALMASDATE','SUMHIGER','SUMSUPTOLV','SUMTRACUSA','COMMODITIE')"
            " AND ISNULL(rc.AlmacenCodigo, '') NOT LIKE 'HERR%'"
            if solo_rep
            else ""
        )
        sql = f"""
            SELECT
                LTRIM(RTRIM(rc.RequisicionNumero)) AS NroRQ,
                LTRIM(RTRIM(ISNULL(rc.Estado, 'AP'))) AS EstadoRQ,
                LTRIM(RTRIM(ISNULL(rc.ClasificacionCompras, ''))) AS ClasifComp,
                LTRIM(RTRIM(ISNULL(rc.LocalForeignFlag, 'L'))) AS LF,
                LTRIM(RTRIM(ISNULL(rc.NumeroOrden, ''))) AS NroOC,
                LTRIM(RTRIM(ISNULL(oc.LocalForeignFlag, ''))) AS LFOC,
                LTRIM(RTRIM(ISNULL(oc.Estado, ''))) AS EstadoOC,
                rc.FechaPreparacion AS FechaRQ,
                rc.FechaAprobacion AS FechaAprRQ,
                oc.FechaPreparacion AS FechaOC,
                COALESCE(oc.FechaPrometida, rc.FechaRequerida) AS FechaProm,
                LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, ''))) AS AlmCod,
                LTRIM(RTRIM(ISNULL(rc.Departamento, ''))) AS DeptoCod,
                LTRIM(RTRIM(ISNULL(rc.CentroCosto, ''))) AS CCCod,
                LTRIM(RTRIM(ISNULL(cc_m.LocalName, ISNULL(rc.CentroCosto, '')))) AS CCDesc,
                LTRIM(RTRIM(ISNULL(rc.UnidadNegocio, ''))) AS UnidNeg,
                LTRIM(RTRIM(ISNULL(rc.PrioridadCodigo, '1'))) AS PrioCod,
                LTRIM(RTRIM(ISNULL(oc.ViaTransporte, ISNULL(rc.ViaTransporte, '')))) AS ViaReal,
                LTRIM(RTRIM(ISNULL(cro.DescripcionLocal, ISNULL(rc.Clasificacion, '')))) AS ClasifDesc,
                LTRIM(RTRIM(ISNULL(p_prep.NombreCompleto, rc.UltimoUsuario))) AS CreadorRQ,
                LTRIM(RTRIM(ISNULL(p_apr.NombreCompleto, ''))) AS AprobadorRQ,
                LTRIM(RTRIM(ISNULL(p_comp.NombreCompleto, ''))) AS CompradorRQ,
                LTRIM(RTRIM(ISNULL(p_oc.NombreCompleto, ISNULL(oc.UltimoUsuario, '')))) AS PreparadorOC,
                LTRIM(RTRIM(ISNULL(rc.Comentarios, ''))) AS Obs,
                ISNULL(ag.Lineas, 0) AS Lineas,
                ISNULL(ag.UndPed, 0) AS UndPed,
                ISNULL(ag.UndRec, 0) AS UndRec,
                ISNULL(ag.ValUSD, 0) AS ValUSD,
                ISNULL(ag.RepLineas, 0) AS RepLineas,
                LTRIM(RTRIM(ISNULL(oc.MonedaCodigo, 'EX'))) AS MonedaOC,
                ISNULL(oc.TipodeCambio, 3.5) AS TC,
                ISNULL(oc.MontoTotal, 0) AS MontoOC,
                CASE WHEN oc.NumeroOrden IS NOT NULL AND ISNULL(oc.Estado, '') NOT IN ('CO','CE','AN')
                          AND oc.FechaPrometida IS NOT NULL AND oc.FechaPrometida < GETDATE()
                     THEN DATEDIFF(DAY, oc.FechaPrometida, GETDATE())
                     ELSE 0 END AS DiasAtrasoOC
            FROM WH_Requisiciones rc WITH (NOLOCK)
            LEFT JOIN WH_OrdenCompra oc WITH (NOLOCK)
                ON oc.CompaniaSocio = rc.CompaniaSocio
               AND ISNULL(rc.NumeroOrden, '') <> ''
               AND oc.NumeroOrden = rc.NumeroOrden
            LEFT JOIN PersonaMast p_prep WITH (NOLOCK) ON p_prep.Persona = rc.PreparadaPor
            LEFT JOIN PersonaMast p_apr WITH (NOLOCK) ON p_apr.Persona = rc.AprobadaPor
            LEFT JOIN PersonaMast p_comp WITH (NOLOCK) ON p_comp.Persona = rc.Comprador
            LEFT JOIN PersonaMast p_oc WITH (NOLOCK) ON p_oc.Persona = oc.PreparadaPor
            LEFT JOIN AC_CostCenterMst cc_m WITH (NOLOCK)
                ON cc_m.CostCenter = COALESCE(NULLIF(rc.DefaultPrime, ''), rc.CentroCosto)
            LEFT JOIN WH_ClasificacionRequOrden cro WITH (NOLOCK)
                ON cro.Clasificacion = rc.Clasificacion AND cro.RequisicionOrdenCompraFlag = 'R'
            OUTER APPLY (
                SELECT
                    COUNT(*) AS Lineas,
                    SUM(ISNULL(rd.CantidadPedida, 0)) AS UndPed,
                    SUM(ISNULL(rd.CantidadRecibida, 0)) AS UndRec,
                    SUM(ISNULL(rd.CantidadPedida, 0) * ISNULL(m.PrecioUnitarioDolares, 0)) AS ValUSD,
                    SUM(CASE WHEN ISNULL(m.Linea, '') NOT IN ('03','04','05','07','08','09','10','11','12','13','14','18','22','MCNA') THEN 1 ELSE 0 END) AS RepLineas
                FROM WH_RequisicionDetalle rd WITH (NOLOCK)
                LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = rd.Item
                WHERE rd.CompaniaSocio = rc.CompaniaSocio
                  AND rd.RequisicionNumero = rc.RequisicionNumero
            ) ag
            WHERE rc.CompaniaSocio IN ('00000000', '00000100', '00000200', '00000400')
              AND rc.ComprasAlmacenFlag = 'C'
              AND rc.FechaPreparacion >= DATEADD(DAY, -{dias_i}, GETDATE())
              {rep_filter}
            ORDER BY rc.FechaPreparacion DESC
        """
        cur.execute(sql)
        rows = cur.fetchall()
        now_d = datetime.now().date()
        for r in rows:
            lineas = int(_to_float(r[24], 0))
            rep_lineas = int(_to_float(r[28], 0))
            if solo_rep and lineas > 0 and rep_lineas == 0:
                continue

            nro_rq = _clean_str(r[0])
            est_rq = _clean_str(r[1]).upper() or "AP"
            clasif_comp = _clean_str(r[2]).upper()
            lf_rq = _clean_str(r[3]).upper()
            nro_oc = _clean_str(r[4])
            lf_oc = _clean_str(r[5]).upper()
            est_oc = _clean_str(r[6]).upper()
            f_rq = _fmt_date(r[7])
            f_apr = _fmt_date(r[8])
            f_oc = _fmt_date(r[9])
            alm_cod = _clean_str(r[11])
            depto_c = _clean_str(r[12])
            cc_c = _clean_str(r[13])
            cc_desc = _clean_str(r[14]) or cc_c
            unid_neg = _clean_str(r[15]).upper() or "SIN SEDE"
            prio_cod = _clean_str(r[16]) or "1"
            via_real = _clean_str(r[17]).upper()
            clasif_desc = _clean_str(r[18]) or "Sin Clasif."
            creador = _clean_str(r[19]) or "SIN ASIGNAR"
            aprobador = _clean_str(r[20])
            comprador = _clean_str(r[21])
            preparador_oc = _clean_str(r[22])
            obs = re.sub(r"\s+", " ", _clean_str(r[23]))
            und_ped = round(_to_float(r[25], 0.0), 2)
            und_rec = round(_to_float(r[26], 0.0), 2)
            val_ref_usd = _to_float(r[27], 0.0)
            mon_oc = _clean_str(r[29]) or "EX"
            tc = _to_float(r[30], 3.5) or 3.5
            monto_oc = _to_float(r[31], 0.0)
            dias_atraso = max(0, int(_to_float(r[32], 0)))

            es_imp = (
                clasif_comp == "FOR"
                or nro_oc.upper().startswith("FOR")
                or lf_oc == "F"
                or lf_rq == "F"
                or alm_cod.upper() in ("TRANSITO", "ADUANERO", "ALMTEMIMPO")
            )
            flujo = "IMPORTACION" if es_imp else "LOCAL"
            tiene_oc = bool(nro_oc)

            # Valor USD prioriza Monto OC convertido si existe; si no, valor ref. Maestro
            if tiene_oc and monto_oc > 0:
                val_usd = round(monto_oc / tc if mon_oc == "LO" else monto_oc, 2)
            else:
                val_usd = round(val_ref_usd, 2)

            area_sol = _clasificar_area_rq_oc(
                depto_c,
                dep_map.get(depto_c, ""),
                cc_c,
                obs,
                alm_cod,
                preparador_oc=preparador_oc,
                creador_rq=creador,
                aprobador_rq=aprobador,
                comprador_rq=comprador,
            )
            area_cons = _clasificar_area_consulta_oc(
                comprador, preparador_oc, area_sol, flujo, aprobador_rq=aprobador, creador_rq=creador
            )

            lead_apr_oc = None
            if f_oc and (f_apr or f_rq):
                try:
                    d0 = datetime.strptime((f_apr or f_rq)[:10], "%Y-%m-%d").date()
                    d1 = datetime.strptime(f_oc[:10], "%Y-%m-%d").date()
                    lead_apr_oc = max(0, (d1 - d0).days)
                except Exception:
                    lead_apr_oc = None

            dias_sin_oc = 0
            if (not tiene_oc) and est_rq == "AP" and (f_apr or f_rq):
                try:
                    d0 = datetime.strptime((f_apr or f_rq)[:10], "%Y-%m-%d").date()
                    dias_sin_oc = max(0, (now_d - d0).days)
                except Exception:
                    dias_sin_oc = 0

            mes = f_rq[:7] if len(f_rq) >= 7 else ""
            docs_out.append({
                "nro_rq": nro_rq,
                "nro_oc": nro_oc,
                "mes": mes,
                "estado_rq": est_rq,
                "estado_rq_lbl": EST_SP_MAP.get(est_rq, est_rq),
                "estado_oc": est_oc,
                "flujo": flujo,
                "tiene_oc": tiene_oc,
                "area_sol": area_sol,
                "area_cons": area_cons,
                "unid_neg": unid_neg,
                "cc_desc": cc_desc,
                "clasif_desc": clasif_desc,
                "prio_cod": prio_cod,
                "prio_lbl": PRIO_MAP.get(prio_cod, "Normal"),
                "mod_for": ("DHL" if prio_cod == "3" else ("AEREO" if prio_cod == "2" else "MARITIMO")) if flujo == "IMPORTACION" else "",
                "via_real": via_real,
                "creador": creador,
                "aprobador": aprobador,
                "und_ped": und_ped,
                "und_rec": und_rec,
                "lineas": lineas,
                "val_usd": val_usd,
                "lead_apr_oc": lead_apr_oc,
                "dias_atraso": dias_atraso,
                "dias_sin_oc": dias_sin_oc,
                "vencida": dias_atraso > 0,
            })
    finally:
        conn.close()

    _cache_set(ck, docs_out)
    return docs_out


def _cargar_top_skus_oc_dashboard(dias_i: int, solo_rep: bool, forzar: bool = False) -> list[dict[str, Any]]:
    """Top repuestos mas importados (FOR) y comprados localmente (OC) con desglose Maritimo/Aereo/DHL."""
    ck = ("oc_top_skus", dias_i, solo_rep)
    cached = _cache_get(ck, forzar=forzar)
    if cached is not None:
        return cached

    conn = open_spring_connection()
    out: list[dict[str, Any]] = []
    try:
        cur = conn.cursor()
        rep_sql = (
            "AND ISNULL(m.Linea, '') NOT IN ('01','02','03','04','05','07','08','09','10','11','12','13','14','18','22','MCNA')"
            " AND ISNULL(oc.AlmacenCodigo, '') NOT IN ('UTILES','ALMBARINSU','ALMATOLINS','OBSOLETOS','OBSOLETOGB','OBSOLETOSH','ALMASDATE','SUMHIGER','SUMSUPTOLV','SUMTRACUSA','COMMODITIE','LIMAC','CAMTRACUSA','CAMTRACUCH','TRANSITC','TRANCTRACU','LIMAB','BUSHIGER','ALMSERESP','TRANSITB','TRANHIGER','BUSMART','PDISHACMAN','ALMCABINA','ALMATOLVAS','ALMAAQP','EXHUNTRA','EXHUNTRC')"
            " AND ISNULL(oc.AlmacenCodigo, '') NOT LIKE 'HERR%'"
            if solo_rep
            else ""
        )
        cur.execute(
            f"""
            SELECT TOP 60
                LTRIM(RTRIM(d.Item)) AS SKU,
                LTRIM(RTRIM(MAX(ISNULL(m.DescripcionLocal, d.Descripcion)))) AS DescRep,
                LTRIM(RTRIM(MAX(ISNULL(cl.DescripcionLocal, ISNULL(m.Linea, ''))))) AS LineaDesc,
                COUNT(DISTINCT oc.NumeroOrden) AS OCsCnt,
                SUM(ISNULL(d.CantidadPedida, 0)) AS UndTot,
                SUM(CASE WHEN oc.LocalForeignFlag = 'F' OR LEFT(oc.NumeroOrden, 3) = 'FOR' THEN ISNULL(d.CantidadPedida, 0) ELSE 0 END) AS UndFOR,
                SUM(CASE WHEN NOT (oc.LocalForeignFlag = 'F' OR LEFT(oc.NumeroOrden, 3) = 'FOR') THEN ISNULL(d.CantidadPedida, 0) ELSE 0 END) AS UndLoc,
                SUM(CASE WHEN (oc.LocalForeignFlag = 'F' OR LEFT(oc.NumeroOrden, 3) = 'FOR') AND ISNULL(rc.PrioridadCodigo, '1') = '1' THEN ISNULL(d.CantidadPedida, 0) ELSE 0 END) AS UndMar,
                SUM(CASE WHEN (oc.LocalForeignFlag = 'F' OR LEFT(oc.NumeroOrden, 3) = 'FOR') AND ISNULL(rc.PrioridadCodigo, '1') = '2' THEN ISNULL(d.CantidadPedida, 0) ELSE 0 END) AS UndAer,
                SUM(CASE WHEN (oc.LocalForeignFlag = 'F' OR LEFT(oc.NumeroOrden, 3) = 'FOR') AND ISNULL(rc.PrioridadCodigo, '1') = '3' THEN ISNULL(d.CantidadPedida, 0) ELSE 0 END) AS UndDHL,
                SUM(ISNULL(d.CantidadPedida, 0) * (CASE WHEN oc.MonedaCodigo = 'LO' THEN ISNULL(d.PrecioUnitario, 0) / NULLIF(oc.TipodeCambio, 0) ELSE ISNULL(d.PrecioUnitario, 0) END)) AS ValUSD,
                SUM(CASE WHEN oc.LocalForeignFlag = 'F' OR LEFT(oc.NumeroOrden, 3) = 'FOR' THEN ISNULL(d.CantidadPedida, 0) * (CASE WHEN oc.MonedaCodigo = 'LO' THEN ISNULL(d.PrecioUnitario, 0) / NULLIF(oc.TipodeCambio, 0) ELSE ISNULL(d.PrecioUnitario, 0) END) ELSE 0 END) AS ValFORUSD,
                SUM(CASE WHEN NOT (oc.LocalForeignFlag = 'F' OR LEFT(oc.NumeroOrden, 3) = 'FOR') THEN ISNULL(d.CantidadPedida, 0) * (CASE WHEN oc.MonedaCodigo = 'LO' THEN ISNULL(d.PrecioUnitario, 0) / NULLIF(oc.TipodeCambio, 0) ELSE ISNULL(d.PrecioUnitario, 0) END) ELSE 0 END) AS ValLocUSD,
                MAX(oc.FechaPreparacion) AS UltCompra
            FROM WH_OrdenCompraDetalle d WITH (NOLOCK)
            INNER JOIN WH_OrdenCompra oc WITH (NOLOCK)
                ON oc.CompaniaSocio = d.CompaniaSocio AND oc.NumeroOrden = d.NumeroOrden
            LEFT JOIN WH_Requisiciones rc WITH (NOLOCK)
                ON rc.CompaniaSocio = oc.CompaniaSocio
               AND oc.RequisicionNumero > ''
               AND rc.RequisicionNumero = LEFT(LTRIM(oc.RequisicionNumero), 10)
            LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = d.Item
            LEFT JOIN WH_ClaseLinea cl WITH (NOLOCK) ON cl.Linea = m.Linea
            WHERE oc.CompaniaSocio IN ('00000000', '00000100', '00000200', '00000400')
              AND ISNULL(oc.Estado, '') NOT IN ('AN', 'CA')
              AND ISNULL(d.Item, '') <> ''
              AND oc.FechaPreparacion >= DATEADD(DAY, -{dias_i}, GETDATE())
              {rep_sql}
            GROUP BY LTRIM(RTRIM(d.Item))
            ORDER BY SUM(ISNULL(d.CantidadPedida, 0) * (CASE WHEN oc.MonedaCodigo = 'LO' THEN ISNULL(d.PrecioUnitario, 0) / NULLIF(oc.TipodeCambio, 0) ELSE ISNULL(d.PrecioUnitario, 0) END)) DESC
            """
        )
        for r in cur.fetchall():
            und_tot = round(_to_float(r[4], 0.0), 1)
            val_usd = round(_to_float(r[10], 0.0), 2)
            out.append({
                "sku": _clean_str(r[0]),
                "descripcion": _clean_str(r[1]),
                "linea": _clean_str(r[2]),
                "ocs": int(_to_float(r[3], 0)),
                "und": und_tot,
                "und_for": round(_to_float(r[5], 0.0), 1),
                "und_loc": round(_to_float(r[6], 0.0), 1),
                "und_mar": round(_to_float(r[7], 0.0), 1),
                "und_aer": round(_to_float(r[8], 0.0), 1),
                "und_dhl": round(_to_float(r[9], 0.0), 1),
                "usd": val_usd,
                "usd_for": round(_to_float(r[11], 0.0), 2),
                "usd_loc": round(_to_float(r[12], 0.0), 2),
                "pu_prom": round(val_usd / und_tot, 2) if und_tot > 0 else 0.0,
                "ult_compra": _fmt_date(r[13]),
            })
    finally:
        conn.close()

    _cache_set(ck, out)
    return out


@oc_dash_router.get("/dashboard-analitico")
def api_dashboard_analitico_oc_rq(
    dias_ventana: int = Query(365, ge=30, le=1095),
    solo_repuestos: int = Query(1, ge=0, le=1),
    flujo: str = Query("todos"),
    area: str = "",
    unidad_negocio: str = "",
    creador_rq: str = "",
    prioridad: str = "",
    mes: str = "",
    forzar: int = Query(0, ge=0, le=1),
    scope: DataScope = Depends(get_data_scope),
):
    t0 = time.perf_counter()
    ver_costos = bool(getattr(scope, "ver_costos", False))
    zona_jefe = obtener_zona_jefe_scope(scope)
    try:
        base_docs = _cargar_raw_oc_rq_dashboard(dias_ventana, bool(solo_repuestos), forzar=bool(forzar))
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Error cargando dashboard analitico OC/RQ: {exc}")

    if zona_jefe:
        base_docs = [d for d in base_docs if coincide_asesor_zona(d.get("creador", ""), zona_jefe)]

    # Opciones globales de filtros (sobre la ventana completa / zona del jefe)
    areas_opts = sorted({d["area_sol"] for d in base_docs if d["area_sol"]})
    sedes_cnt = Counter(d["unid_neg"] for d in base_docs if d["unid_neg"])
    cread_cnt = Counter(d["creador"] for d in base_docs if d["creador"])
    meses_cnt = Counter(d["mes"] for d in base_docs if d["mes"])

    fl_f = _clean_str(flujo).lower()
    area_f = _clean_str(area).upper()
    uneg_f = _clean_str(unidad_negocio).upper()
    cr_f = _clean_str(creador_rq).upper()
    pr_f = _clean_str(prioridad)
    mes_f = _clean_str(mes)[:7]

    # Docs filtrados SIN mes -> mantienen la Evolucion Historica Mensual intacta!
    docs_hist = [
        d for d in base_docs
        if (fl_f in ("", "todos") or (fl_f == "importacion" and d["flujo"] == "IMPORTACION") or (fl_f == "local" and d["flujo"] == "LOCAL"))
        and (not area_f or d["area_sol"].upper() == area_f)
        and (not uneg_f or d["unid_neg"].upper() == uneg_f)
        and (not cr_f or d["creador"].upper() == cr_f)
        and (not pr_f or d["prio_cod"] == pr_f)
    ]
    # Docs filtrados CON mes -> alimentan KPIs, graficos operativos, tablas e insights
    docs = [d for d in docs_hist if d["mes"] == mes_f] if mes_f else docs_hist

    total_rq = len(docs)
    rq_for = sum(1 for d in docs if d["flujo"] == "IMPORTACION")
    rq_loc = total_rq - rq_for
    rq_con_oc = sum(1 for d in docs if d["tiene_oc"])
    rq_sin_oc_apr = sum(1 for d in docs if (not d["tiene_oc"]) and d["estado_rq"] == "AP")
    rq_sin_oc_3d = sum(1 for d in docs if (not d["tiene_oc"]) and d["estado_rq"] == "AP" and d["dias_sin_oc"] > 3)
    ocs_venc = sum(1 for d in docs if d["vencida"])
    urgentes = sum(1 for d in docs if d["prio_cod"] in ("2", "3"))
    muy_urg = sum(1 for d in docs if d["prio_cod"] == "3")
    leads = [d["lead_apr_oc"] for d in docs if d["lead_apr_oc"] is not None]
    lead_prom = round(sum(leads) / len(leads), 1) if leads else 0.0
    lead_med = round(float(median(leads)), 1) if leads else 0.0
    sla_3d = round(sum(1 for x in leads if x <= 3) * 100.0 / len(leads), 1) if leads else 0.0
    val_tot = round(sum(d["val_usd"] for d in docs), 2) if ver_costos else 0.0
    val_for = round(sum(d["val_usd"] for d in docs if d["flujo"] == "IMPORTACION"), 2) if ver_costos else 0.0
    val_loc = round(sum(d["val_usd"] for d in docs if d["flujo"] == "LOCAL"), 2) if ver_costos else 0.0
    conv_pct = round(rq_con_oc * 100.0 / total_rq, 1) if total_rq else 0.0

    # 1. Serie mensual (SIEMPRE historico completo docs_hist, sin recortar por el filtro de mes!)
    mes_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"for": 0, "loc": 0, "con_oc": 0, "usd": 0.0, "und": 0.0})
    for d in docs_hist:
        if not d["mes"]:
            continue
        m = mes_acc[d["mes"]]
        if d["flujo"] == "IMPORTACION":
            m["for"] += 1
        else:
            m["loc"] += 1
        if d["tiene_oc"]:
            m["con_oc"] += 1
        m["usd"] += d["val_usd"] if ver_costos else 0.0
        m["und"] += d["und_ped"]
    serie_mensual = []
    for mk in sorted(mes_acc.keys()):
        mv = mes_acc[mk]
        tot_m = mv["for"] + mv["loc"]
        serie_mensual.append({
            "mes": mk,
            "for_cnt": mv["for"],
            "loc_cnt": mv["loc"],
            "total": tot_m,
            "conv_pct": round(mv["con_oc"] * 100.0 / tot_m, 1) if tot_m else 0.0,
            "usd": round(mv["usd"], 2) if ver_costos else None,
            "und": round(mv["und"], 1),
        })

    # 2. Embudo / Status Spring ERP
    est_cnt: dict[str, dict[str, Any]] = defaultdict(lambda: {"cnt": 0, "usd": 0.0})
    for d in docs:
        ek = d["estado_rq"]
        est_cnt[ek]["cnt"] += 1
        est_cnt[ek]["usd"] += d["val_usd"] if ver_costos else 0.0
    orden_est = [("PR", "En Preparación"), ("RV", "Revisada"), ("AP", "Aprobada"), ("CO", "Completada"), ("CE", "Cerrada"), ("RE", "Rechazada"), ("AN", "Anulada")]
    estados_serie = [
        {
            "codigo": k,
            "nombre": lbl,
            "cnt": est_cnt[k]["cnt"],
            "pct": round(est_cnt[k]["cnt"] * 100.0 / total_rq, 1) if total_rq else 0.0,
            "usd": round(est_cnt[k]["usd"], 2) if ver_costos else None,
        }
        for k, lbl in orden_est
        if est_cnt[k]["cnt"] > 0
    ]

    # 3. Top 12 Vendedores / Creadores RQ
    cr_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"for": 0, "loc": 0, "con_oc": 0, "urg": 0, "leads": [], "usd": 0.0, "und": 0.0})
    for d in docs:
        a = cr_acc[d["creador"]]
        if d["flujo"] == "IMPORTACION":
            a["for"] += 1
        else:
            a["loc"] += 1
        if d["tiene_oc"]:
            a["con_oc"] += 1
        if d["prio_cod"] in ("2", "3"):
            a["urg"] += 1
        if d["lead_apr_oc"] is not None:
            a["leads"].append(d["lead_apr_oc"])
        a["usd"] += d["val_usd"] if ver_costos else 0.0
        a["und"] += d["und_ped"]
    top_creadores = []
    for nom, a in sorted(cr_acc.items(), key=lambda kv: -(kv[1]["for"] + kv[1]["loc"]))[:12]:
        tot_c = a["for"] + a["loc"]
        top_creadores.append({
            "nombre": nom,
            "for_cnt": a["for"],
            "loc_cnt": a["loc"],
            "total": tot_c,
            "conv_pct": round(a["con_oc"] * 100.0 / tot_c, 1) if tot_c else 0.0,
            "urg_pct": round(a["urg"] * 100.0 / tot_c, 1) if tot_c else 0.0,
            "lead_prom": round(sum(a["leads"]) / len(a["leads"]), 1) if a["leads"] else 0.0,
            "usd": round(a["usd"], 2) if ver_costos else None,
        })

    # 4. Participación por Área Solicitante + 5. Prioridad por Área
    ar_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"cnt": 0, "for": 0, "loc": 0, "p3": 0, "p2": 0, "p1": 0, "usd": 0.0})
    for d in docs:
        a = ar_acc[d["area_sol"]]
        a["cnt"] += 1
        if d["flujo"] == "IMPORTACION":
            a["for"] += 1
        else:
            a["loc"] += 1
        if d["prio_cod"] == "3":
            a["p3"] += 1
        elif d["prio_cod"] == "2":
            a["p2"] += 1
        else:
            a["p1"] += 1
        a["usd"] += d["val_usd"] if ver_costos else 0.0
    areas_serie = [
        {
            "area": k,
            "total": v["cnt"],
            "for_cnt": v["for"],
            "loc_cnt": v["loc"],
            "muy_urg": v["p3"],
            "urgente": v["p2"],
            "normal": v["p1"],
            "usd": round(v["usd"], 2) if ver_costos else None,
        }
        for k, v in sorted(ar_acc.items(), key=lambda kv: -kv[1]["cnt"])
    ]

    # 6. Carga y Lead Time por Área Compradora (Consultar a)
    co_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"cnt": 0, "con_oc": 0, "venc": 0, "leads": [], "usd": 0.0})
    for d in docs:
        c = co_acc[d["area_cons"]]
        c["cnt"] += 1
        if d["tiene_oc"]:
            c["con_oc"] += 1
        if d["vencida"]:
            c["venc"] += 1
        if d["lead_apr_oc"] is not None:
            c["leads"].append(d["lead_apr_oc"])
        c["usd"] += d["val_usd"] if ver_costos else 0.0
    compradores_serie = [
        {
            "area": k,
            "total": v["cnt"],
            "con_oc": v["con_oc"],
            "vencidas": v["venc"],
            "lead_prom": round(sum(v["leads"]) / len(v["leads"]), 1) if v["leads"] else 0.0,
            "usd": round(v["usd"], 2) if ver_costos else None,
        }
        for k, v in sorted(co_acc.items(), key=lambda kv: -kv[1]["cnt"])[:10]
    ]

    # 7. Ranking por Sede (Unidad de Negocio)
    sd_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"for": 0, "loc": 0, "mar": 0, "aer": 0, "dhl": 0, "und": 0.0, "usd": 0.0, "urg": 0})
    for d in docs:
        s = sd_acc[d["unid_neg"]]
        if d["flujo"] == "IMPORTACION":
            s["for"] += 1
            mf = d.get("mod_for", "MARITIMO")
            if mf == "DHL":
                s["dhl"] += 1
            elif mf == "AEREO":
                s["aer"] += 1
            else:
                s["mar"] += 1
        else:
            s["loc"] += 1
        if d["prio_cod"] in ("2", "3"):
            s["urg"] += 1
        s["und"] += d["und_ped"]
        s["usd"] += d["val_usd"] if ver_costos else 0.0
    sedes_serie = []
    for sk, sv in sorted(sd_acc.items(), key=lambda kv: -(kv[1]["for"] + kv[1]["loc"])):
        tot_s = sv["for"] + sv["loc"]
        sedes_serie.append({
            "sede": sk,
            "total": tot_s,
            "for_cnt": sv["for"],
            "loc_cnt": sv["loc"],
            "mar_cnt": sv["mar"],
            "aer_cnt": sv["aer"],
            "dhl_cnt": sv["dhl"],
            "und": round(sv["und"], 1),
            "urg_pct": round(sv["urg"] * 100.0 / tot_s, 1) if tot_s else 0.0,
            "usd": round(sv["usd"], 2) if ver_costos else None,
        })

    # 8. Modalidades de Importación FOR (por Prioridad: Normal=Marítimo 3m, Urgente=Aéreo Consol., Muy Urgente=DHL)
    mf_meta = [
        ("MARITIMO", "Marítimo (Normal · ~3m)"),
        ("AEREO", "Aéreo Consolidado (Urgente)"),
        ("DHL", "DHL / Express (Muy Urgente)"),
    ]
    mf_acc: dict[str, dict[str, Any]] = {k: {"cnt": 0, "und": 0.0, "usd": 0.0, "via_m": 0, "via_a": 0, "via_c": 0} for k, _ in mf_meta}
    for d in docs:
        if d["flujo"] != "IMPORTACION":
            continue
        mk = d.get("mod_for") or "MARITIMO"
        b = mf_acc[mk]
        b["cnt"] += 1
        b["und"] += d["und_ped"]
        b["usd"] += d["val_usd"] if ver_costos else 0.0
        vr = d.get("via_real", "")
        if vr == "M":
            b["via_m"] += 1
        elif vr == "A":
            b["via_a"] += 1
        elif vr == "C":
            b["via_c"] += 1
    tot_for_m = sum(v["cnt"] for v in mf_acc.values())
    tot_for_usd = sum(v["usd"] for v in mf_acc.values())
    modalidades_for = [
        {
            "codigo": k,
            "nombre": lbl,
            "cnt": mf_acc[k]["cnt"],
            "pct_cnt": round(mf_acc[k]["cnt"] * 100.0 / tot_for_m, 1) if tot_for_m else 0.0,
            "und": round(mf_acc[k]["und"], 1),
            "usd": round(mf_acc[k]["usd"], 2) if ver_costos else None,
            "pct_usd": round(mf_acc[k]["usd"] * 100.0 / tot_for_usd, 1) if (ver_costos and tot_for_usd) else None,
            "via_m": mf_acc[k]["via_m"],
            "via_a": mf_acc[k]["via_a"],
            "via_c": mf_acc[k]["via_c"],
        }
        for k, lbl in mf_meta
    ]

    # 9. Tabla ejecutiva COMPLETA por Asesor / Solicitante (con Marítimo / Aéreo / DHL / Valorizado)
    ta_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "for": 0, "loc": 0, "mar": 0, "aer": 0, "dhl": 0,
        "con_oc": 0, "urg": 0, "und": 0.0, "usd": 0.0, "usd_dhl": 0.0, "usd_aer": 0.0, "usd_mar": 0.0,
        "leads": [], "areas": Counter(), "sedes": Counter(),
    })
    for d in docs:
        a = ta_acc[d["creador"]]
        a["areas"][d["area_sol"]] += 1
        a["sedes"][d["unid_neg"]] += 1
        if d["flujo"] == "IMPORTACION":
            a["for"] += 1
            mf = d.get("mod_for", "MARITIMO")
            if mf == "DHL":
                a["dhl"] += 1
                a["usd_dhl"] += d["val_usd"] if ver_costos else 0.0
            elif mf == "AEREO":
                a["aer"] += 1
                a["usd_aer"] += d["val_usd"] if ver_costos else 0.0
            else:
                a["mar"] += 1
                a["usd_mar"] += d["val_usd"] if ver_costos else 0.0
        else:
            a["loc"] += 1
        if d["tiene_oc"]:
            a["con_oc"] += 1
        if d["prio_cod"] in ("2", "3"):
            a["urg"] += 1
        a["und"] += d["und_ped"]
        a["usd"] += d["val_usd"] if ver_costos else 0.0
        if d["lead_apr_oc"] is not None:
            a["leads"].append(d["lead_apr_oc"])

    tabla_asesores = []
    for nom, a in sorted(ta_acc.items(), key=lambda kv: -(kv[1]["for"] + kv[1]["loc"])):
        tot_a = a["for"] + a["loc"]
        tabla_asesores.append({
            "nombre": nom,
            "area_principal": a["areas"].most_common(1)[0][0] if a["areas"] else "",
            "sede_principal": a["sedes"].most_common(1)[0][0] if a["sedes"] else "",
            "total": tot_a,
            "pct_total": round(tot_a * 100.0 / total_rq, 1) if total_rq else 0.0,
            "for_cnt": a["for"],
            "loc_cnt": a["loc"],
            "mar_cnt": a["mar"],
            "aer_cnt": a["aer"],
            "dhl_cnt": a["dhl"],
            "und": round(a["und"], 1),
            "conv_pct": round(a["con_oc"] * 100.0 / tot_a, 1) if tot_a else 0.0,
            "urg_pct": round(a["urg"] * 100.0 / tot_a, 1) if tot_a else 0.0,
            "lead_prom": round(sum(a["leads"]) / len(a["leads"]), 1) if a["leads"] else 0.0,
            "usd": round(a["usd"], 2) if ver_costos else None,
            "usd_mar": round(a["usd_mar"], 2) if ver_costos else None,
            "usd_aer": round(a["usd_aer"], 2) if ver_costos else None,
            "usd_dhl": round(a["usd_dhl"], 2) if ver_costos else None,
        })

    # Senior Analyst Auto-Insights
    insights = []
    if total_rq > 0:
        if top_creadores:
            tc0 = top_creadores[0]
            pct0 = round(tc0["total"] * 100.0 / total_rq, 1)
            insights.append(f"<strong>{tc0['nombre']}</strong> lidera las solicitudes con <strong>{tc0['total']:,} RQs ({pct0}%)</strong> ({tc0['urg_pct']}% urgentes).")
        if sedes_serie:
            s0 = sedes_serie[0]
            insights.append(f"Sede con más demanda: <strong>{s0['sede']}</strong> (<strong>{s0['total']:,} RQs</strong> · {s0['for_cnt']} FOR / {s0['loc_cnt']} Local).")
        dhl_m = mf_acc["DHL"]
        if tot_for_m > 0:
            pct_dhl = round(dhl_m["cnt"] * 100.0 / tot_for_m, 1)
            usd_txt = f" · <strong>${dhl_m['usd']:,.0f}</strong> en repuesto (sin aduanas)" if ver_costos else ""
            insights.append(f"Importación FOR vía <strong>DHL (Muy Urg.)</strong>: <strong>{dhl_m['cnt']:,} RQs ({pct_dhl}%)</strong>{usd_txt} vs Marítimo <strong>{mf_acc['MARITIMO']['cnt']:,}</strong>.")
        if rq_sin_oc_3d > 0:
            insights.append(f"⚠️ Atención: <strong>{rq_sin_oc_3d:,} RQs aprobadas</strong> llevan más de <strong>3 días sin OC</strong> generada.")
        elif areas_serie:
            ar_u = max(areas_serie, key=lambda x: ((x["muy_urg"] + x["urgente"]) / x["total"]) if x["total"] >= 10 else 0)
            pct_u = round((ar_u["muy_urg"] + ar_u["urgente"]) * 100.0 / max(1, ar_u["total"]), 1)
            if pct_u > 0:
                insights.append(f"Área más reactiva: <strong>{ar_u['area']}</strong> con <strong>{pct_u}%</strong> de RQs urgentes.")

    # 10. Top repuestos mas importados / comprados (cruzado con ventas mensuales reales)
    # Para JEFE_ZONA se oculta el top global (contiene SKUs de todas las zonas/Lima sin dueño por asesor)
    if zona_jefe:
        top_skus_raw = []
    else:
        try:
            top_skus_raw = _cargar_top_skus_oc_dashboard(dias_ventana, bool(solo_repuestos), forzar=bool(forzar))
        except Exception:
            top_skus_raw = []
    if fl_f == "importacion":
        top_skus_filt = [s for s in top_skus_raw if s["und_for"] > 0]
    elif fl_f == "local":
        top_skus_filt = [s for s in top_skus_raw if s["und_loc"] > 0]
    else:
        top_skus_filt = top_skus_raw
    meses_venta_hdr, ventas_sku_map = _cruzar_ventas_mensuales_skus([s["sku"] for s in top_skus_filt], n_meses=6)
    top_skus_oc = []
    for s in top_skus_filt:
        vi = ventas_sku_map.get(s["sku"].upper(), {})
        tot_v = round(float(vi.get("tot_und") or 0.0), 1)
        prom_m = round(tot_v / max(1, len(meses_venta_hdr)), 1) if meses_venta_hdr else 0.0
        und_ref = s["und_for"] if fl_f == "importacion" else (s["und_loc"] if fl_f == "local" else s["und"])
        # Ratio justo: compara unidades compradas/importadas en la ventana contra la venta esperada
        # en el mismo numero de meses (evita inflar 2x cuando ventana=365d y ventas=6m)
        meses_ventana = max(1.0, dias_ventana / 30.4375)
        vend_equiv = prom_m * meses_ventana
        ratio_cv = round(und_ref / vend_equiv, 2) if vend_equiv > 0 else 99.0
        top_skus_oc.append({
            "sku": s["sku"],
            "descripcion": s["descripcion"],
            "linea": s["linea"],
            "ocs": s["ocs"],
            "und": s["und"],
            "und_for": s["und_for"],
            "und_loc": s["und_loc"],
            "und_mar": s["und_mar"],
            "und_aer": s["und_aer"],
            "und_dhl": s["und_dhl"],
            "ult_compra": s["ult_compra"],
            "usd": s["usd"] if ver_costos else None,
            "usd_for": s["usd_for"] if ver_costos else None,
            "usd_loc": s["usd_loc"] if ver_costos else None,
            "pu_prom": s["pu_prom"] if ver_costos else None,
            "meses_und": [round(float(vi.get("meses", {}).get(mh, 0.0)), 1) for mh in meses_venta_hdr],
            "vend_6m_und": tot_v,
            "vend_prom_mes": prom_m,
            "vend_6m_usd": round(float(vi.get("tot_usd") or 0.0), 2) if ver_costos else None,
            "ratio_compra_venta": ratio_cv,
            "meses_cobertura": round(und_ref / prom_m, 1) if prom_m > 0 else None,
            "alerta_rotacion": "SIN_VENTA" if tot_v <= 0 else ("EXCESO" if ratio_cv > 1.35 else "OK"),
        })

    return {
        "ok": True,
        "latency_ms": int((time.perf_counter() - t0) * 1000),
        "ver_costos": ver_costos,
        "dias_ventana": dias_ventana,
        "kpis": {
            "total_rq": total_rq,
            "rq_for": rq_for,
            "rq_loc": rq_loc,
            "rq_con_oc": rq_con_oc,
            "rq_sin_oc_apr": rq_sin_oc_apr,
            "rq_sin_oc_3d": rq_sin_oc_3d,
            "conv_pct": conv_pct,
            "lead_prom": lead_prom,
            "lead_med": lead_med,
            "sla_3d_pct": sla_3d,
            "urgentes_cnt": urgentes,
            "muy_urg_cnt": muy_urg,
            "urgentes_pct": round(urgentes * 100.0 / total_rq, 1) if total_rq else 0.0,
            "ocs_vencidas": ocs_venc,
            "valor_total_usd": val_tot if ver_costos else None,
            "valor_for_usd": val_for if ver_costos else None,
            "valor_loc_usd": val_loc if ver_costos else None,
        },
        "filtros": {
            "areas": areas_opts,
            "unidades": [{"codigo": k, "cnt": v} for k, v in sedes_cnt.most_common()],
            "creadores": [{"nombre": k, "cnt": v} for k, v in sorted(cread_cnt.items())],
            "meses": [{"mes": k, "cnt": meses_cnt[k]} for k in sorted(meses_cnt.keys(), reverse=True)],
        },
        "mes_filtro": mes_f,
        "serie_mensual": serie_mensual,
        "estados": estados_serie,
        "top_creadores": top_creadores,
        "areas": areas_serie,
        "compradores": compradores_serie,
        "sedes": sedes_serie,
        "modalidades_for": modalidades_for,
        "tabla_asesores": tabla_asesores,
        "meses_venta_hdr": meses_venta_hdr,
        "top_skus_oc": top_skus_oc,
        "insights": insights,
    }


@oc_dash_router.get("/dashboard-asesor-detalle")
def api_dashboard_asesor_detalle(
    asesor: str = Query(..., min_length=2),
    dias_ventana: int = Query(365, ge=30, le=1095),
    solo_repuestos: int = Query(1, ge=0, le=1),
    flujo: str = Query("todos"),
    unidad_negocio: str = "",
    prioridad: str = "",
    mes: str = "",
    scope: DataScope = Depends(get_data_scope),
):
    """Drill-down detallado por Asesor/Solicitante: que RQs y repuestos pidio, cantidades, modalidad (Mar/Aer/DHL/Local) y valorizado."""
    t0 = time.perf_counter()
    asesor_f = _clean_str(asesor).upper()
    zona_jefe = obtener_zona_jefe_scope(scope)
    if zona_jefe and not coincide_asesor_zona(asesor_f, zona_jefe):
        raise HTTPException(status_code=403, detail="Asesor fuera del alcance de tu zona")
    fl_f = _clean_str(flujo).lower()
    uneg_f = _clean_str(unidad_negocio).upper()
    pr_f = _clean_str(prioridad)
    mes_f = _clean_str(mes)[:7]
    ver_costos = bool(getattr(scope, "ver_costos", False))
    solo_rep = bool(solo_repuestos)

    conn = open_spring_connection()
    lineas: list[dict[str, Any]] = []
    try:
        cur = conn.cursor()
        dep_map = _obtener_dep_map(cur)
        rep_sql = (
            "AND ISNULL(m.Linea, '') NOT IN ('01','02','03','04','05','07','08','09','10','11','12','13','14','18','22','MCNA')"
            " AND ISNULL(rc.AlmacenCodigo, '') NOT IN ('UTILES','ALMBARINSU','ALMATOLINS','OBSOLETOS','OBSOLETOGB','OBSOLETOSH','ALMASDATE','SUMHIGER','SUMSUPTOLV','SUMTRACUSA','COMMODITIE')"
            " AND ISNULL(rc.AlmacenCodigo, '') NOT LIKE 'HERR%'"
            if solo_rep
            else ""
        )
        cur.execute(
            f"""
            SELECT TOP 2500
                LTRIM(RTRIM(rc.RequisicionNumero)) AS NroRQ,
                LTRIM(RTRIM(ISNULL(rc.NumeroOrden, ''))) AS NroOC,
                rc.FechaPreparacion AS FechaRQ,
                rc.FechaAprobacion AS FechaApr,
                LTRIM(RTRIM(ISNULL(rc.Estado, 'AP'))) AS EstRQ,
                LTRIM(RTRIM(ISNULL(oc.Estado, ''))) AS EstOC,
                LTRIM(RTRIM(ISNULL(rc.ClasificacionCompras, ''))) AS ClasifComp,
                LTRIM(RTRIM(ISNULL(rc.LocalForeignFlag, 'L'))) AS LFRQ,
                LTRIM(RTRIM(ISNULL(oc.LocalForeignFlag, ''))) AS LFOC,
                LTRIM(RTRIM(ISNULL(rc.PrioridadCodigo, '1'))) AS PrioCod,
                LTRIM(RTRIM(ISNULL(oc.ViaTransporte, ISNULL(rc.ViaTransporte, '')))) AS ViaReal,
                LTRIM(RTRIM(ISNULL(rc.UnidadNegocio, ''))) AS UnidNeg,
                LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, ''))) AS AlmCod,
                LTRIM(RTRIM(ISNULL(rc.Departamento, ''))) AS DeptoCod,
                LTRIM(RTRIM(ISNULL(rc.CentroCosto, ''))) AS CCCod,
                LTRIM(RTRIM(ISNULL(cc_m.LocalName, ISNULL(rc.CentroCosto, '')))) AS CCDesc,
                LTRIM(RTRIM(ISNULL(cro.DescripcionLocal, ISNULL(rc.Clasificacion, '')))) AS ClasifDesc,
                LTRIM(RTRIM(ISNULL(p_apr.NombreCompleto, ''))) AS Aprobador,
                LTRIM(RTRIM(ISNULL(p_comp.NombreCompleto, ''))) AS Comprador,
                LTRIM(RTRIM(ISNULL(rc.Comentarios, ''))) AS Obs,
                LTRIM(RTRIM(ISNULL(rd.Item, ''))) AS SKU,
                LTRIM(RTRIM(ISNULL(m.DescripcionLocal, rd.Descripcion))) AS DescRep,
                LTRIM(RTRIM(ISNULL(cl.DescripcionLocal, ISNULL(m.Linea, '')))) AS LineaDesc,
                LTRIM(RTRIM(ISNULL(m.UnidadCodigo, rd.UnidadCodigo))) AS Und,
                ISNULL(rd.CantidadPedida, 0) AS CantPed,
                ISNULL(rd.CantidadRecibida, 0) AS CantRec,
                ISNULL(m.PrecioUnitarioDolares, 0) AS PU_Mast,
                LTRIM(RTRIM(ISNULL(oc.MonedaCodigo, 'EX'))) AS MonOC,
                ISNULL(oc.TipodeCambio, 3.5) AS TC,
                ISNULL(ocd.PrecioUnitario, 0) AS PU_OC
            FROM WH_Requisiciones rc WITH (NOLOCK)
            INNER JOIN WH_RequisicionDetalle rd WITH (NOLOCK)
                ON rd.CompaniaSocio = rc.CompaniaSocio AND rd.RequisicionNumero = rc.RequisicionNumero
            LEFT JOIN PersonaMast p_prep WITH (NOLOCK) ON p_prep.Persona = rc.PreparadaPor
            LEFT JOIN PersonaMast p_apr WITH (NOLOCK) ON p_apr.Persona = rc.AprobadaPor
            LEFT JOIN PersonaMast p_comp WITH (NOLOCK) ON p_comp.Persona = rc.Comprador
            LEFT JOIN WH_OrdenCompra oc WITH (NOLOCK)
                ON oc.CompaniaSocio = rc.CompaniaSocio
               AND ISNULL(rc.NumeroOrden, '') <> ''
               AND oc.NumeroOrden = rc.NumeroOrden
            LEFT JOIN WH_OrdenCompraDetalle ocd WITH (NOLOCK)
                ON ocd.CompaniaSocio = oc.CompaniaSocio
               AND ocd.NumeroOrden = oc.NumeroOrden
               AND ocd.Item = rd.Item
            LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = rd.Item
            LEFT JOIN WH_ClaseLinea cl WITH (NOLOCK) ON cl.Linea = m.Linea
            LEFT JOIN AC_CostCenterMst cc_m WITH (NOLOCK)
                ON cc_m.CostCenter = COALESCE(NULLIF(rc.DefaultPrime, ''), rc.CentroCosto)
            LEFT JOIN WH_ClasificacionRequOrden cro WITH (NOLOCK)
                ON cro.Clasificacion = rc.Clasificacion AND cro.RequisicionOrdenCompraFlag = 'R'
            WHERE rc.CompaniaSocio IN ('00000000', '00000100', '00000200', '00000400')
              AND rc.ComprasAlmacenFlag = 'C'
              AND rc.FechaPreparacion >= DATEADD(DAY, -{dias_ventana}, GETDATE())
              AND UPPER(LTRIM(RTRIM(ISNULL(p_prep.NombreCompleto, rc.UltimoUsuario)))) = ?
              {rep_sql}
            ORDER BY rc.FechaPreparacion DESC, rc.RequisicionNumero DESC, rd.Secuencia ASC
            """,
            (asesor_f,),
        )
        seen_keys = set()
        for r in cur.fetchall():
            nro_rq = _clean_str(r[0])
            sku = _clean_str(r[20]) or "-"
            cant_ped = round(_to_float(r[24], 0.0), 2)
            # Evitar duplicados por join ocd cuando una OC tiene mismo SKU en 2 secuencias
            uk = (nro_rq, sku, cant_ped, _clean_str(r[21])[:20])
            if uk in seen_keys:
                continue
            seen_keys.add(uk)

            nro_oc = _clean_str(r[1])
            clasif_comp = _clean_str(r[6]).upper()
            lf_rq = _clean_str(r[7]).upper()
            lf_oc = _clean_str(r[8]).upper()
            alm_cod = _clean_str(r[12])
            es_imp = (
                clasif_comp == "FOR"
                or nro_oc.upper().startswith("FOR")
                or lf_oc == "F"
                or lf_rq == "F"
                or alm_cod.upper() in ("TRANSITO", "ADUANERO", "ALMTEMIMPO")
            )
            flujo_row = "IMPORTACION" if es_imp else "LOCAL"
            unid_neg = _clean_str(r[11]).upper() or "SIN SEDE"
            prio_cod = _clean_str(r[9]) or "1"

            if fl_f == "importacion" and flujo_row != "IMPORTACION":
                continue
            if fl_f == "local" and flujo_row != "LOCAL":
                continue
            if uneg_f and unid_neg != uneg_f:
                continue
            if pr_f and prio_cod != pr_f:
                continue
            f_rq_row = _fmt_date(r[2])
            if mes_f and f_rq_row[:7] != mes_f:
                continue

            mod_cod = ("DHL" if prio_cod == "3" else ("AEREO" if prio_cod == "2" else "MARITIMO")) if es_imp else "LOCAL"
            mod_lbl = {"MARITIMO": "Marítimo (3m)", "AEREO": "Aéreo Consol.", "DHL": "DHL Express", "LOCAL": "Compra Local"}[mod_cod]

            mon_oc = _clean_str(r[27]) or "EX"
            tc = _to_float(r[28], 3.5) or 3.5
            pu_oc = _to_float(r[29], 0.0)
            pu_mast = _to_float(r[26], 0.0)
            if pu_oc > 0:
                pu_usd = round(pu_oc / tc if mon_oc == "LO" else pu_oc, 2)
            else:
                pu_usd = round(pu_mast, 2)
            val_usd = round(pu_usd * cant_ped, 2)

            depto_c = _clean_str(r[13])
            obs = re.sub(r"\s+", " ", _clean_str(r[19]))
            aprob = _clean_str(r[17])
            compr = _clean_str(r[18])
            area_sol = _clasificar_area_rq_oc(
                depto_c, dep_map.get(depto_c, ""), _clean_str(r[14]), obs, alm_cod,
                creador_rq=asesor_f, aprobador_rq=aprob, comprador_rq=compr,
            )

            est_rq_c = _clean_str(r[4]).upper()
            est_oc_c = _clean_str(r[5]).upper()
            lineas.append({
                "nro_rq": nro_rq,
                "nro_oc": nro_oc,
                "fecha_rq": _fmt_date(r[2]),
                "fecha_aprob": _fmt_date(r[3]),
                "estado_rq": EST_SP_MAP.get(est_rq_c, est_rq_c),
                "estado_oc": EST_SP_MAP.get(est_oc_c, est_oc_c) if est_oc_c else "",
                "flujo": flujo_row,
                "modalidad": mod_cod,
                "modalidad_lbl": mod_lbl,
                "via_real": _clean_str(r[10]).upper(),
                "prio_cod": prio_cod,
                "prio_lbl": PRIO_MAP.get(prio_cod, "Normal"),
                "sede": unid_neg,
                "area": area_sol,
                "cc_desc": _clean_str(r[15]),
                "clasif_desc": _clean_str(r[16]),
                "aprobador": aprob,
                "comprador": compr,
                "comentario": obs,
                "sku": sku,
                "descripcion": _clean_str(r[21]),
                "linea": _clean_str(r[22]),
                "unidad": _clean_str(r[23]) or "UND",
                "cantidad": cant_ped,
                "recibida": round(_to_float(r[25], 0.0), 2),
                "pu_usd": pu_usd if ver_costos else None,
                "valor_usd": val_usd if ver_costos else None,
            })
    finally:
        conn.close()

    # Resumen KPI y agrupado por SKU
    rqs_set = {x["nro_rq"] for x in lineas}
    rqs_for_set = {x["nro_rq"] for x in lineas if x["flujo"] == "IMPORTACION"}
    rqs_loc_set = rqs_set - rqs_for_set
    rqs_mar = {x["nro_rq"] for x in lineas if x["modalidad"] == "MARITIMO"}
    rqs_aer = {x["nro_rq"] for x in lineas if x["modalidad"] == "AEREO"}
    rqs_dhl = {x["nro_rq"] for x in lineas if x["modalidad"] == "DHL"}
    rqs_oc = {x["nro_rq"] for x in lineas if x["nro_oc"]}
    skus_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "sku": "", "descripcion": "", "linea": "", "unidad": "",
        "rqs_set": set(), "und_tot": 0.0, "und_loc": 0.0, "und_mar": 0.0, "und_aer": 0.0, "und_dhl": 0.0,
        "usd": 0.0, "usd_dhl": 0.0,
    })
    val_tot = 0.0
    val_mar = 0.0
    val_aer = 0.0
    val_dhl = 0.0
    und_tot = 0.0
    for x in lineas:
        q = float(x["cantidad"] or 0.0)
        v = float(x.get("valor_usd") or 0.0) if ver_costos else 0.0
        und_tot += q
        val_tot += v
        if x["modalidad"] == "MARITIMO":
            val_mar += v
        elif x["modalidad"] == "AEREO":
            val_aer += v
        elif x["modalidad"] == "DHL":
            val_dhl += v
        sk = skus_acc[x["sku"]]
        sk["sku"] = x["sku"]
        sk["descripcion"] = x["descripcion"]
        sk["linea"] = x["linea"]
        sk["unidad"] = x["unidad"]
        sk["rqs_set"].add(x["nro_rq"])
        sk["und_tot"] += q
        if x["modalidad"] == "LOCAL":
            sk["und_loc"] += q
        elif x["modalidad"] == "MARITIMO":
            sk["und_mar"] += q
        elif x["modalidad"] == "AEREO":
            sk["und_aer"] += q
        elif x["modalidad"] == "DHL":
            sk["und_dhl"] += q
            sk["usd_dhl"] += v
        sk["usd"] += v

    top_skus = []
    for sk in sorted(skus_acc.values(), key=lambda z: -(z["usd"] if ver_costos else z["und_tot"])):
        top_skus.append({
            "sku": sk["sku"],
            "descripcion": sk["descripcion"],
            "linea": sk["linea"],
            "unidad": sk["unidad"],
            "rqs": len(sk["rqs_set"]),
            "und_total": round(sk["und_tot"], 1),
            "und_loc": round(sk["und_loc"], 1),
            "und_mar": round(sk["und_mar"], 1),
            "und_aer": round(sk["und_aer"], 1),
            "und_dhl": round(sk["und_dhl"], 1),
            "usd": round(sk["usd"], 2) if ver_costos else None,
            "usd_dhl": round(sk["usd_dhl"], 2) if ver_costos else None,
        })

    return {
        "ok": True,
        "latency_ms": int((time.perf_counter() - t0) * 1000),
        "asesor": _clean_str(asesor),
        "ver_costos": ver_costos,
        "dias_ventana": dias_ventana,
        "resumen": {
            "total_rqs": len(rqs_set),
            "total_lineas": len(lineas),
            "skus_unicos": len(top_skus),
            "und_total": round(und_tot, 1),
            "rq_for": len(rqs_for_set),
            "rq_loc": len(rqs_loc_set),
            "rq_mar": len(rqs_mar),
            "rq_aer": len(rqs_aer),
            "rq_dhl": len(rqs_dhl),
            "rqs_con_oc": len(rqs_oc),
            "conv_pct": round(len(rqs_oc) * 100.0 / len(rqs_set), 1) if rqs_set else 0.0,
            "valor_usd": round(val_tot, 2) if ver_costos else None,
            "valor_mar": round(val_mar, 2) if ver_costos else None,
            "valor_aer": round(val_aer, 2) if ver_costos else None,
            "valor_dhl": round(val_dhl, 2) if ver_costos else None,
        },
        "top_skus": top_skus,
        "lineas": lineas,
    }


def _cargar_raw_transito_dashboard(dias_i: int, solo_rep: bool, forzar: bool = False) -> dict[str, Any]:
    ck = ("tr_dash", dias_i, solo_rep)
    cached = _cache_get(ck, forzar=forzar)
    if cached is not None:
        return cached

    conn = open_spring_connection()
    docs_out: list[dict[str, Any]] = []
    skus_out: list[dict[str, Any]] = []
    try:
        cur = conn.cursor()
        # 1. Transferencias NT (TIE + TRA) agrupadas por documento
        sql_nt = f"""
            SELECT
                LTRIM(RTRIM(h.NumeroDocumento)) AS NroNT,
                LTRIM(RTRIM(ISNULL(h.TransaccionCodigo, 'TIE'))) AS TransCod,
                h.FechaDocumento AS FechaSal,
                h_in.FechaDocumento AS FechaRec,
                CASE
                    WHEN h.TransaccionCodigo = 'TRA' THEN 0
                    WHEN ISNULL(h.TransferenciaRecibidaFlag, 'N') = 'S' AND h_in.FechaDocumento IS NOT NULL
                        THEN CASE WHEN DATEDIFF(DAY, h.FechaDocumento, h_in.FechaDocumento) < 0 THEN 0
                                  ELSE DATEDIFF(DAY, h.FechaDocumento, h_in.FechaDocumento) END
                    ELSE DATEDIFF(DAY, h.FechaDocumento, GETDATE())
                END AS DiasTr,
                CASE WHEN h.TransaccionCodigo = 'TRA' THEN 'S' ELSE LTRIM(RTRIM(ISNULL(h.TransferenciaRecibidaFlag, 'N'))) END AS RecFlag,
                LTRIM(RTRIM(ISNULL(h.AlmacenCodigo, ''))) AS OrigCod,
                LTRIM(RTRIM(ISNULL(ao.DescripcionLocal, h.AlmacenCodigo))) AS OrigDesc,
                LTRIM(RTRIM(ISNULL(ao.AlmacenRegion, ''))) AS RegOrig,
                CASE WHEN h.TransaccionCodigo = 'TRA' THEN LTRIM(RTRIM(ISNULL(h.AlmacenTraslado, '')))
                     ELSE LTRIM(RTRIM(ISNULL(h.TransferenciaAlmacenCodigo, ''))) END AS DestCod,
                LTRIM(RTRIM(ISNULL(ad.DescripcionLocal, CASE WHEN h.TransaccionCodigo = 'TRA' THEN h.AlmacenTraslado ELSE h.TransferenciaAlmacenCodigo END))) AS DestDesc,
                LTRIM(RTRIM(ISNULL(ad.AlmacenRegion, ''))) AS RegDest,
                LTRIM(RTRIM(ISNULL(p_prep.NombreCompleto, ISNULL(rc.UltimoUsuario, h.UltimoUsuario)))) AS Creador,
                LTRIM(RTRIM(ISNULL(rc.UnidadNegocio, ''))) AS UnidNeg,
                LTRIM(RTRIM(ISNULL(rc.PrioridadCodigo, '1'))) AS PrioCod,
                LTRIM(RTRIM(ISNULL(rc.Estado, ''))) AS EstRQ,
                LTRIM(RTRIM(ISNULL(cc_m.LocalName, ISNULL(rc.CentroCosto, '')))) AS CCDesc,
                ISNULL(ag.UndEnv, 0) AS UndEnv,
                ISNULL(ag.UndRec, 0) AS UndRec,
                ISNULL(ag.ValUSD, 0) AS ValUSD,
                ISNULL(ag.Lineas, 0) AS Lineas
            FROM WH_TransaccionHeader h WITH (NOLOCK)
            LEFT JOIN WH_AlmacenMast ao WITH (NOLOCK) ON ao.AlmacenCodigo = h.AlmacenCodigo
            LEFT JOIN WH_AlmacenMast ad WITH (NOLOCK)
                ON ad.AlmacenCodigo = CASE WHEN h.TransaccionCodigo = 'TRA' THEN h.AlmacenTraslado ELSE h.TransferenciaAlmacenCodigo END
            LEFT JOIN WH_Requisiciones rc WITH (NOLOCK)
                ON rc.CompaniaSocio = h.CompaniaSocio
               AND LTRIM(RTRIM(ISNULL(h.ReferenciaTipoDocumento, ''))) = 'RQ'
               AND LTRIM(RTRIM(ISNULL(h.ReferenciaNumeroDocumento, ''))) <> ''
               AND rc.RequisicionNumero = h.ReferenciaNumeroDocumento
            LEFT JOIN PersonaMast p_prep WITH (NOLOCK) ON p_prep.Persona = rc.PreparadaPor
            LEFT JOIN AC_CostCenterMst cc_m WITH (NOLOCK)
                ON cc_m.CostCenter = COALESCE(NULLIF(rc.DefaultPrime, ''), rc.CentroCosto)
            OUTER APPLY (
                SELECT TOP 1 tii.FechaDocumento
                FROM WH_TransaccionHeader tii WITH (NOLOCK)
                WHERE h.TransaccionCodigo = 'TIE'
                  AND ISNULL(h.TransferenciaNumeroDocumento, '') <> ''
                  AND tii.CompaniaSocio = h.CompaniaSocio
                  AND tii.TipoDocumento = 'NT'
                  AND tii.NumeroDocumento = h.TransferenciaNumeroDocumento
                  AND tii.TransaccionCodigo = 'TII'
            ) h_in
            OUTER APPLY (
                SELECT
                    COUNT(*) AS Lineas,
                    SUM(ISNULL(d.Cantidad, 0)) AS UndEnv,
                    SUM(ISNULL(d.CantidadRecibida, 0)) AS UndRec,
                    SUM(ISNULL(d.Cantidad, 0) * COALESCE(NULLIF(d.PrecioUnitarioDolares, 0), NULLIF(m.PrecioUnitarioDolares, 0), 0)) AS ValUSD
                FROM WH_TransaccionDetalle d WITH (NOLOCK)
                LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = d.Item
                WHERE d.CompaniaSocio = h.CompaniaSocio
                  AND d.TipoDocumento = h.TipoDocumento
                  AND d.NumeroDocumento = h.NumeroDocumento
                  {"AND ISNULL(m.Linea, '') NOT IN ('03','04','05','07','08','09','10','11','12','13','14','18','22','MCNA')" if solo_rep else ""}
            ) ag
            WHERE h.TransaccionCodigo = 'TIE'
              AND ISNULL(h.TransferenciaAlmacenCodigo, '') <> ''
              AND ISNULL(h.Estado, '') <> 'AN'
              AND ISNULL(h.TransferenciaAnuladaFlag, 'N') <> 'S'
              AND h.FechaDocumento >= DATEADD(DAY, -{dias_i}, GETDATE())
        """
        cur.execute(sql_nt)
        for r in cur.fetchall():
            lineas = int(_to_float(r[20], 0))
            if solo_rep and lineas == 0:
                continue
            orig_cod = _clean_str(r[6])
            dest_cod = _clean_str(r[9])
            if solo_rep and _es_no_repuesto_transferencia(orig_cod, dest_cod, "", ""):
                continue
            f_sal = _fmt_date(r[2])
            rec_b = _clean_str(r[5]).upper() == "S"
            dias_t = max(0, int(_to_float(r[4], 0)))
            und_env = round(_to_float(r[17], 0.0), 2)
            und_rec = und_env if rec_b else round(_to_float(r[18], 0.0), 2)
            und_pend = 0.0 if rec_b else round(max(0.0, und_env - und_rec), 2)
            docs_out.append({
                "tipo": "NT",
                "mes": f_sal[:7] if len(f_sal) >= 7 else "",
                "recibido": rec_b,
                "demorada": (not rec_b) and dias_t > 7,
                "dias": dias_t,
                "orig_cod": orig_cod,
                "orig_desc": _clean_str(r[7]) or orig_cod,
                "reg_orig": _clean_str(r[8]),
                "dest_cod": dest_cod,
                "dest_desc": _clean_str(r[10]) or dest_cod,
                "reg_dest": _clean_str(r[11]),
                "creador": _clean_str(r[12]) or "SIN ASIGNAR",
                "unid_neg": _clean_str(r[13]).upper() or "SIN SEDE",
                "prio_cod": _clean_str(r[14]) or "1",
                "est_rq": _clean_str(r[15]).upper(),
                "cc_desc": _clean_str(r[16]) or "Sin Área/CC",
                "und_env": und_env,
                "und_rec": und_rec,
                "und_pend": und_pend,
                "usd": round(_to_float(r[19], 0.0), 2),
                "lineas": lineas,
            })

        # 2. RQ pendientes de despacho (ComprasAlmacenFlag='A')
        cur.execute(
            f"""
            SELECT
                LTRIM(RTRIM(rc.RequisicionNumero)) AS NroRQ,
                rc.FechaPreparacion,
                DATEDIFF(DAY, rc.FechaPreparacion, GETDATE()) AS DiasEsp,
                LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, ''))) AS OrigCod,
                LTRIM(RTRIM(ISNULL(ao.DescripcionLocal, rc.AlmacenCodigo))) AS OrigDesc,
                LTRIM(RTRIM(ISNULL(ao.AlmacenRegion, ''))) AS RegOrig,
                LTRIM(RTRIM(ISNULL(rc.DireccionDestino, ''))) AS DestCod,
                LTRIM(RTRIM(ISNULL(ad.DescripcionLocal, rc.DireccionDestino))) AS DestDesc,
                LTRIM(RTRIM(ISNULL(ad.AlmacenRegion, ''))) AS RegDest,
                LTRIM(RTRIM(ISNULL(p_prep.NombreCompleto, rc.UltimoUsuario))) AS Creador,
                LTRIM(RTRIM(ISNULL(rc.UnidadNegocio, ''))) AS UnidNeg,
                LTRIM(RTRIM(ISNULL(rc.PrioridadCodigo, '1'))) AS PrioCod,
                LTRIM(RTRIM(ISNULL(rc.Estado, 'AP'))) AS EstRQ,
                LTRIM(RTRIM(ISNULL(cc_m.LocalName, ISNULL(rc.CentroCosto, '')))) AS CCDesc,
                SUM(ISNULL(rd.CantidadPedida, 0)) AS UndPed,
                SUM(ISNULL(rd.CantidadRecibida, 0)) AS UndAte,
                SUM((ISNULL(rd.CantidadPedida, 0) - ISNULL(rd.CantidadRecibida, 0)) * ISNULL(m.PrecioUnitarioDolares, 0)) AS ValUSD,
                COUNT(*) AS Lineas
            FROM WH_Requisiciones rc WITH (NOLOCK)
            INNER JOIN WH_RequisicionDetalle rd WITH (NOLOCK)
                ON rd.CompaniaSocio = rc.CompaniaSocio AND rd.RequisicionNumero = rc.RequisicionNumero
            LEFT JOIN WH_AlmacenMast ao WITH (NOLOCK) ON ao.AlmacenCodigo = rc.AlmacenCodigo
            LEFT JOIN WH_AlmacenMast ad WITH (NOLOCK) ON ad.AlmacenCodigo = rc.DireccionDestino
            LEFT JOIN PersonaMast p_prep WITH (NOLOCK) ON p_prep.Persona = rc.PreparadaPor
            LEFT JOIN AC_CostCenterMst cc_m WITH (NOLOCK)
                ON cc_m.CostCenter = COALESCE(NULLIF(rc.DefaultPrime, ''), rc.CentroCosto)
            LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = rd.Item
            WHERE rc.ComprasAlmacenFlag = 'A'
              AND ISNULL(rc.Estado, '') IN ('AP', 'RV', 'PR')
              AND ISNULL(rd.Estado, '') NOT IN ('AN', 'CE', 'CO')
              AND (ISNULL(rd.CantidadPedida, 0) - ISNULL(rd.CantidadRecibida, 0)) > 0
              AND ISNULL(rc.DireccionDestino, '') <> ''
              AND rc.FechaPreparacion >= DATEADD(DAY, -{min(dias_i, 365)}, GETDATE())
              {"AND ISNULL(m.Linea, '') NOT IN ('03','04','05','07','08','09','10','11','12','13','14','18','22','MCNA')" if solo_rep else ""}
            GROUP BY
                rc.RequisicionNumero, rc.FechaPreparacion, rc.AlmacenCodigo, ao.DescripcionLocal, ao.AlmacenRegion,
                rc.DireccionDestino, ad.DescripcionLocal, ad.AlmacenRegion, p_prep.NombreCompleto, rc.UltimoUsuario,
                rc.UnidadNegocio, rc.PrioridadCodigo, rc.Estado, cc_m.LocalName, rc.CentroCosto
            """
        )
        for r in cur.fetchall():
            orig_cod = _clean_str(r[3])
            dest_cod = _clean_str(r[6])
            if solo_rep and _es_no_repuesto_transferencia(orig_cod, dest_cod, "", ""):
                continue
            f_rq = _fmt_date(r[1])
            dias_e = max(0, int(_to_float(r[2], 0)))
            und_ped = round(_to_float(r[14], 0.0), 2)
            und_ate = round(_to_float(r[15], 0.0), 2)
            und_pend = round(max(0.0, und_ped - und_ate), 2)
            docs_out.append({
                "tipo": "RQ_PEND",
                "mes": f_rq[:7] if len(f_rq) >= 7 else "",
                "recibido": False,
                "demorada": dias_e > 5,
                "dias": dias_e,
                "orig_cod": orig_cod,
                "orig_desc": _clean_str(r[4]) or orig_cod,
                "reg_orig": _clean_str(r[5]),
                "dest_cod": dest_cod,
                "dest_desc": _clean_str(r[7]) or dest_cod,
                "reg_dest": _clean_str(r[8]),
                "creador": _clean_str(r[9]) or "SIN ASIGNAR",
                "unid_neg": _clean_str(r[10]).upper() or "SIN SEDE",
                "prio_cod": _clean_str(r[11]) or "1",
                "est_rq": _clean_str(r[12]).upper(),
                "cc_desc": _clean_str(r[13]) or "Sin Área/CC",
                "und_env": und_ped,
                "und_rec": und_ate,
                "und_pend": und_pend,
                "usd": round(_to_float(r[16], 0.0), 2),
                "lineas": int(_to_float(r[17], 0)),
            })

        # 3. Top 25 SKUs mas transferidos en la ventana (con linea y destino principal)
        cur.execute(
            f"""
            SELECT TOP 25
                LTRIM(RTRIM(d.Item)) AS SKU,
                LTRIM(RTRIM(MAX(ISNULL(m.DescripcionLocal, '')))) AS DescRep,
                LTRIM(RTRIM(MAX(ISNULL(cl.DescripcionLocal, ISNULL(m.Linea, ''))))) AS LineaDesc,
                COUNT(DISTINCT h.NumeroDocumento) AS DocsCnt,
                SUM(ISNULL(d.Cantidad, 0)) AS UndTot,
                SUM(ISNULL(d.Cantidad, 0) * COALESCE(NULLIF(d.PrecioUnitarioDolares, 0), NULLIF(m.PrecioUnitarioDolares, 0), 0)) AS ValUSD,
                LTRIM(RTRIM(MAX(ISNULL(h.TransferenciaAlmacenCodigo, '')))) AS DestTop
            FROM WH_TransaccionHeader h WITH (NOLOCK)
            INNER JOIN WH_TransaccionDetalle d WITH (NOLOCK)
                ON d.CompaniaSocio = h.CompaniaSocio AND d.TipoDocumento = h.TipoDocumento AND d.NumeroDocumento = h.NumeroDocumento
            LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = d.Item
            LEFT JOIN WH_ClaseLinea cl WITH (NOLOCK) ON cl.Linea = m.Linea
            WHERE h.TransaccionCodigo = 'TIE'
              AND ISNULL(h.TransferenciaAlmacenCodigo, '') <> ''
              AND ISNULL(h.Estado, '') <> 'AN'
              AND ISNULL(h.TransferenciaAnuladaFlag, 'N') <> 'S'
              AND h.FechaDocumento >= DATEADD(DAY, -{dias_i}, GETDATE())
              {"AND ISNULL(m.Linea, '') NOT IN ('03','04','05','07','08','09','10','11','12','13','14','18','22','MCNA') AND h.AlmacenCodigo NOT LIKE 'HERR%' AND h.TransferenciaAlmacenCodigo NOT LIKE 'HERR%' AND h.AlmacenCodigo NOT IN ('UTILES','ALMBARINSU','ALMATOLINS','OBSOLETOS','OBSOLETOGB','OBSOLETOSH','ALMASDATE','SUMHIGER','SUMSUPTOLV','SUMTRACUSA','COMMODITIE') AND h.TransferenciaAlmacenCodigo NOT IN ('UTILES','ALMBARINSU','ALMATOLINS','OBSOLETOS','OBSOLETOGB','OBSOLETOSH','ALMASDATE','SUMHIGER','SUMSUPTOLV','SUMTRACUSA','COMMODITIE')" if solo_rep else ""}
            GROUP BY LTRIM(RTRIM(d.Item))
            ORDER BY SUM(ISNULL(d.Cantidad, 0)) DESC
            """
        )
        for sr in cur.fetchall():
            skus_out.append({
                "sku": _clean_str(sr[0]),
                "descripcion": _clean_str(sr[1]),
                "linea": _clean_str(sr[2]),
                "docs": int(_to_float(sr[3], 0)),
                "und": round(_to_float(sr[4], 0.0), 1),
                "usd": round(_to_float(sr[5], 0.0), 2),
                "dest_top": _clean_str(sr[6]),
            })
    finally:
        conn.close()

    res = {"docs": docs_out, "top_skus": skus_out}
    _cache_set(ck, res)
    return res


def _cruzar_ventas_mensuales_skus(skus_list: list[str], n_meses: int = 6) -> tuple[list[str], dict[str, dict[str, Any]]]:
    """Cruza SKUs contra velocimetro_oficial_detalle (ultimos n_meses) para ver si se venden en mostrador."""
    import sqlite3
    from app_embudo.core.settings import settings

    if not skus_list:
        return [], {}
    skus_up = sorted({s.strip().upper() for s in skus_list if s and s.strip()})
    if not skus_up:
        return [], {}

    db_path = getattr(settings, "db_cache", "cache_embudo_spring.db")
    meses_hdr: list[str] = []
    out_map: dict[str, dict[str, Any]] = {}
    try:
        with sqlite3.connect(db_path, timeout=10) as con:
            max_ym = con.execute("SELECT MAX(anno * 100 + mes) FROM velocimetro_oficial_detalle").fetchone()
            if not max_ym or not max_ym[0]:
                return [], {}
            y_cur, m_cur = divmod(int(max_ym[0]), 100)
            yms = []
            y, m = y_cur, m_cur
            for _ in range(n_meses):
                yms.append((y, m, f"{y:04d}-{m:02d}"))
                m -= 1
                if m <= 0:
                    m = 12
                    y -= 1
            yms.reverse()
            min_ym = yms[0][0] * 100 + yms[0][1]
            meses_hdr = [x[2] for x in yms]

            ph = ",".join("?" for _ in skus_up)
            rows = con.execute(
                f"""
                SELECT
                    UPPER(TRIM(codigo_repuesto)) AS sku,
                    anno,
                    mes,
                    SUM(COALESCE(cantidad, 0)) AS q_vend,
                    SUM(COALESCE(venta_neta_usd, 0)) AS v_neta
                FROM velocimetro_oficial_detalle
                WHERE UPPER(TRIM(codigo_repuesto)) IN ({ph})
                  AND (anno * 100 + mes) >= ?
                GROUP BY sku, anno, mes
                """,
                tuple(skus_up) + (min_ym,),
            ).fetchall()
            for sku, anno, mes, q_v, v_n in rows:
                mk = f"{int(anno):04d}-{int(mes):02d}"
                d_s = out_map.setdefault(sku, {"meses": {mh: 0.0 for mh in meses_hdr}, "tot_und": 0.0, "tot_usd": 0.0})
                if mk in d_s["meses"]:
                    d_s["meses"][mk] = round(float(q_v or 0.0), 1)
                d_s["tot_und"] += float(q_v or 0.0)
                d_s["tot_usd"] += float(v_n or 0.0)
    except Exception:
        return meses_hdr, {}
    return meses_hdr, out_map


@tr_dash_router.get("/dashboard-analitico")
def api_dashboard_analitico_transito(
    dias_ventana: int = Query(365, ge=30, le=1095),
    solo_repuestos: int = Query(1, ge=0, le=1),
    unidad_negocio: str = "",
    cc_desc: str = "",
    creador_rq: str = "",
    prioridad: str = "",
    mes: str = "",
    forzar: int = Query(0, ge=0, le=1),
    scope: DataScope = Depends(get_data_scope),
):
    t0 = time.perf_counter()
    ver_costos = bool(getattr(scope, "ver_costos", False))
    zona_jefe = _resolver_zona_jefe_scope(scope)
    try:
        raw = _cargar_raw_transito_dashboard(dias_ventana, bool(solo_repuestos), forzar=bool(forzar))
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Error cargando dashboard analitico de transito: {exc}")

    base_docs = raw["docs"]
    if zona_jefe in ("SUR", "NORTE"):
        base_docs = [d for d in base_docs if coincide_asesor_zona(d.get("creador", ""), zona_jefe)]

    sedes_cnt = Counter(d["unid_neg"] for d in base_docs if d["unid_neg"])
    areas_cnt = Counter(d["cc_desc"] for d in base_docs if d["cc_desc"])
    cread_cnt = Counter(d["creador"] for d in base_docs if d["creador"])
    meses_cnt = Counter(d["mes"] for d in base_docs if d["mes"] and d["tipo"] == "NT")

    uneg_f = _clean_str(unidad_negocio).upper()
    cc_f = _clean_str(cc_desc).upper()
    cr_f = _clean_str(creador_rq).upper()
    pr_f = _clean_str(prioridad)
    mes_f = _clean_str(mes)[:7]

    # docs_hist SIN mes -> mantiene la Evolucion Historica Mensual completa!
    docs_hist = [
        d for d in base_docs
        if (not uneg_f or d["unid_neg"].upper() == uneg_f)
        and (not cc_f or d["cc_desc"].upper() == cc_f)
        and (not cr_f or d["creador"].upper() == cr_f)
        and (not pr_f or d["prio_cod"] == pr_f)
    ]
    # docs CON mes -> filtran KPIs, corredores, sedes, asesores, SLA, insights
    docs = [d for d in docs_hist if d["mes"] == mes_f] if mes_f else docs_hist

    nts = [d for d in docs if d["tipo"] == "NT"]
    nts_hist = [d for d in docs_hist if d["tipo"] == "NT"]
    rqs_p = [d for d in docs if d["tipo"] == "RQ_PEND"]
    rec_cnt = sum(1 for d in nts if d["recibido"])
    cam_cnt = sum(1 for d in nts if not d["recibido"])
    dem_nt_cnt = sum(1 for d in nts if d["demorada"])
    dem_rq_cnt = sum(1 for d in rqs_p if d["demorada"])
    und_mov = round(sum(d["und_env"] for d in nts), 1)
    und_rec = round(sum(d["und_rec"] for d in nts), 1)
    und_cam = round(sum(d["und_pend"] for d in nts), 1)
    und_rq_p = round(sum(d["und_pend"] for d in rqs_p), 1)
    dias_rec = [d["dias"] for d in nts if d["recibido"]]
    lead_prom = round(sum(dias_rec) / len(dias_rec), 1) if dias_rec else 0.0
    sla_3d = round(sum(1 for x in dias_rec if x <= 3) * 100.0 / len(dias_rec), 1) if dias_rec else 0.0
    val_mov = round(sum(d["usd"] for d in nts), 2) if ver_costos else 0.0

    # 1. Serie mensual de transferencias NT (SIEMPRE historico completo nts_hist!)
    mes_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"rec": 0, "cam": 0, "dem": 0, "und": 0.0, "usd": 0.0})
    for d in nts_hist:
        if not d["mes"]:
            continue
        m = mes_acc[d["mes"]]
        if d["recibido"]:
            m["rec"] += 1
        elif d["demorada"]:
            m["dem"] += 1
        else:
            m["cam"] += 1
        m["und"] += d["und_env"]
        m["usd"] += d["usd"] if ver_costos else 0.0
    serie_mensual = [
        {
            "mes": mk,
            "recibidas": mv["rec"],
            "en_camino": mv["cam"],
            "demoradas": mv["dem"],
            "und": round(mv["und"], 1),
            "usd": round(mv["usd"], 2) if ver_costos else None,
        }
        for mk, mv in sorted(mes_acc.items())
    ]

    # 2. Flujo Top 20 Corredores (Matriz Calor / Ranking Top 20 / Sankey) + SLA por ruta
    ruta_acc: dict[tuple[str, str], dict[str, Any]] = defaultdict(lambda: {"docs": 0, "dem": 0, "und": 0.0, "dias": [], "usd": 0.0, "orig_desc": "", "dest_desc": ""})
    for d in nts:
        rk = (d["orig_cod"], d["dest_cod"])
        if not rk[0] or not rk[1] or rk[0] == rk[1]:
            continue
        ra = ruta_acc[rk]
        ra["docs"] += 1
        if d["demorada"]:
            ra["dem"] += 1
        ra["und"] += d["und_env"]
        ra["dias"].append(d["dias"])
        ra["usd"] += d["usd"] if ver_costos else 0.0
        ra["orig_desc"] = d["orig_desc"]
        ra["dest_desc"] = d["dest_desc"]

    top_rutas_20 = sorted(ruta_acc.items(), key=lambda kv: -kv[1]["und"])[:20]
    sankey_nodes_set = set()
    sankey_links = []
    rutas_top20 = []
    rutas_sla = []
    hm_orig_set = set()
    hm_dest_set = set()
    for (o_c, d_c), ra in top_rutas_20:
        o_lbl = f"ORIG: {o_c}"
        d_lbl = f"DEST: {d_c}"
        sankey_nodes_set.add(o_lbl)
        sankey_nodes_set.add(d_lbl)
        hm_orig_set.add(o_c)
        hm_dest_set.add(d_c)
        d_prom = round(sum(ra["dias"]) / len(ra["dias"]), 1) if ra["dias"] else 0.0
        dem_pct = round(ra["dem"] * 100.0 / ra["docs"], 1) if ra["docs"] else 0.0
        sankey_links.append({
            "source": o_lbl,
            "target": d_lbl,
            "value": max(1, round(ra["und"], 1)),
            "docs": ra["docs"],
            "dias_prom": d_prom,
            "usd": round(ra["usd"], 2) if ver_costos else None,
        })
        item_r = {
            "ruta": f"{o_c} → {d_c}",
            "orig": o_c,
            "orig_desc": ra["orig_desc"],
            "dest": d_c,
            "dest_desc": ra["dest_desc"],
            "docs": ra["docs"],
            "demoradas": ra["dem"],
            "dem_pct": dem_pct,
            "und": round(ra["und"], 1),
            "dias_prom": d_prom,
            "usd": round(ra["usd"], 2) if ver_costos else None,
        }
        rutas_top20.append(item_r)
        rutas_sla.append(item_r)
    rutas_sla = sorted(rutas_sla, key=lambda x: -x["dias_prom"])
    sankey_nodes = [{"name": n} for n in sorted(sankey_nodes_set)]

    # Datos para Heatmap Origen x Destino
    hm_origs = sorted(hm_orig_set)
    hm_dests = sorted(hm_dest_set)
    hm_data = []
    for r_i in rutas_top20:
        xi = hm_dests.index(r_i["dest"])
        yi = hm_origs.index(r_i["orig"])
        hm_data.append({
            "value": [xi, yi, round(r_i["und"], 0)],
            "docs": r_i["docs"],
            "dias_prom": r_i["dias_prom"],
            "dem_pct": r_i["dem_pct"],
            "ruta": r_i["ruta"],
            "usd": r_i["usd"],
        })

    # 2b. Flujo por Sede -> Almacén Destino (para ver hacia dónde mueve cada sede)
    dest_global_cnt = Counter(d["dest_cod"] for d in nts if d["dest_cod"])
    top_dest_cols = [k for k, _ in dest_global_cnt.most_common(7)]
    sd_dest_acc: dict[str, Counter] = defaultdict(Counter)
    for d in nts:
        dk = d["dest_cod"] if d["dest_cod"] in top_dest_cols else "OTROS"
        sd_dest_acc[d["unid_neg"]][dk] += round(d["und_env"], 1)
    sede_orden = [k for k, _ in sorted(sd_dest_acc.items(), key=lambda kv: -sum(kv[1].values()))[:8]]
    dest_series_cols = top_dest_cols + (["OTROS"] if any("OTROS" in sd_dest_acc[s] for s in sede_orden) else [])
    sede_hacia_destino = {
        "sedes": sede_orden,
        "destinos": dest_series_cols,
        "matrix": {dc: [round(sd_dest_acc[s].get(dc, 0.0), 1) for s in sede_orden] for dc in dest_series_cols},
    }

    # 3. Top 12 Asesores / Solicitantes (Recibidas vs En Camino vs RQ Pend.)
    cr_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"rec": 0, "cam": 0, "rq": 0, "und": 0.0, "usd": 0.0})
    for d in docs:
        a = cr_acc[d["creador"]]
        if d["tipo"] == "RQ_PEND":
            a["rq"] += 1
        elif d["recibido"]:
            a["rec"] += 1
        else:
            a["cam"] += 1
        a["und"] += d["und_env"]
        a["usd"] += d["usd"] if ver_costos else 0.0
    top_creadores = [
        {
            "nombre": k,
            "recibidas": v["rec"],
            "en_camino": v["cam"],
            "rq_pend": v["rq"],
            "total": v["rec"] + v["cam"] + v["rq"],
            "und": round(v["und"], 1),
            "usd": round(v["usd"], 2) if ver_costos else None,
        }
        for k, v in sorted(cr_acc.items(), key=lambda kv: -(kv[1]["rec"] + kv[1]["cam"] + kv[1]["rq"]))[:12]
    ]

    # 4. Distribución por Sede / Unidad de Negocio
    un_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"docs": 0, "und": 0.0, "usd": 0.0})
    for d in docs:
        u = un_acc[d["unid_neg"]]
        u["docs"] += 1
        u["und"] += d["und_env"]
        u["usd"] += d["usd"] if ver_costos else 0.0
    sedes_serie = [
        {"sede": k, "docs": v["docs"], "und": round(v["und"], 1), "usd": round(v["usd"], 2) if ver_costos else None}
        for k, v in sorted(un_acc.items(), key=lambda kv: -kv[1]["docs"])
    ]

    # 6. Top 25 SKUs cruzados contra ventas reales mensuales (velocimetro_oficial_detalle)
    # Para JEFE_ZONA se oculta el top global (contiene movimientos de Lima/otras zonas)
    skus_raw = [] if zona_jefe in ("SUR", "NORTE") else raw["top_skus"][:25]
    meses_venta_hdr, ventas_sku_map = _cruzar_ventas_mensuales_skus([s["sku"] for s in skus_raw], n_meses=6)
    top_skus = []
    for s in skus_raw:
        v_info = ventas_sku_map.get(s["sku"].upper(), {})
        tot_v = round(float(v_info.get("tot_und") or 0.0), 1)
        prom_m = round(tot_v / max(1, len(meses_venta_hdr)), 1) if meses_venta_hdr else 0.0
        meses_ventana_tr = max(1.0, dias_ventana / 30.4375)
        vend_equiv_tr = prom_m * meses_ventana_tr
        ratio_tv = round(s["und"] / vend_equiv_tr, 2) if vend_equiv_tr > 0 else 99.0
        top_skus.append({
            "sku": s["sku"],
            "descripcion": s["descripcion"],
            "linea": s.get("linea", ""),
            "dest_top": s.get("dest_top", ""),
            "docs": s["docs"],
            "und": s["und"],
            "usd": s["usd"] if ver_costos else None,
            "meses_und": [round(float(v_info.get("meses", {}).get(mh, 0.0)), 1) for mh in meses_venta_hdr],
            "vend_6m_und": tot_v,
            "vend_prom_mes": prom_m,
            "vend_6m_usd": round(float(v_info.get("tot_usd") or 0.0), 2) if ver_costos else None,
            "ratio_transf_venta": ratio_tv,
            "alerta_rotacion": "SIN_VENTA" if tot_v <= 0 else ("EXCESO" if ratio_tv > 1.35 else "OK"),
        })

    # Insights automaticos
    insights = []
    if nts:
        if top_creadores:
            c0 = top_creadores[0]
            insights.append(f"<strong>{c0['nombre']}</strong> concentra más movimientos: <strong>{c0['total']:,} docs</strong> ({c0['rq_pend']} RQs pendientes, {c0['und']:,.0f} und.).")
        if rutas_top20:
            rt0 = rutas_top20[0]
            insights.append(f"Corredor líder: <strong>{rt0['ruta']}</strong> con <strong>{rt0['und']:,.0f} und.</strong> en {rt0['docs']} NTs ({rt0['dias_prom']}d prom.).")
        if rutas_sla:
            r_slow = rutas_sla[0]
            insights.append(f"Cuello de botella: <strong>{r_slow['ruta']}</strong> promedia <strong>{r_slow['dias_prom']} días</strong> ({r_slow['docs']} NTs).")
        sin_venta_cnt = sum(1 for x in top_skus if x["alerta_rotacion"] == "SIN_VENTA")
        if sin_venta_cnt > 0:
            insights.append(f"⚠️ <strong>{sin_venta_cnt} SKUs</strong> del Top 25 transferido no registran venta en mostrador (6m) — revisar uso taller/stock.")
        elif top_skus:
            insights.append(f"SKU más transferido: <strong>{top_skus[0]['sku']}</strong> (<strong>{top_skus[0]['und']:,.0f} und.</strong> vs <strong>{top_skus[0]['vend_6m_und']:,.0f}</strong> vend. 6m).")

    return {
        "ok": True,
        "latency_ms": int((time.perf_counter() - t0) * 1000),
        "ver_costos": ver_costos,
        "dias_ventana": dias_ventana,
        "kpis": {
            "total_nt": len(nts),
            "recibidas": rec_cnt,
            "en_camino": cam_cnt,
            "demoradas_nt": dem_nt_cnt,
            "tasa_demora_pct": round(dem_nt_cnt * 100.0 / len(nts), 1) if nts else 0.0,
            "rq_pendientes": len(rqs_p),
            "demoradas_rq": dem_rq_cnt,
            "und_movilizadas": und_mov,
            "und_recibidas": und_rec,
            "und_en_camino": und_cam,
            "und_rq_pend": und_rq_p,
            "lead_prom": lead_prom,
            "sla_3d_pct": sla_3d,
            "valor_mov_usd": val_mov if ver_costos else None,
        },
        "filtros": {
            "unidades": [{"codigo": k, "cnt": v} for k, v in sedes_cnt.most_common()],
            "areas": [{"nombre": k, "cnt": v} for k, v in areas_cnt.most_common(25)],
            "creadores": [{"nombre": k, "cnt": v} for k, v in sorted(cread_cnt.items())],
            "meses": [{"mes": k, "cnt": meses_cnt[k]} for k in sorted(meses_cnt.keys(), reverse=True)],
        },
        "mes_filtro": mes_f,
        "serie_mensual": serie_mensual,
        "sankey": {"nodes": sankey_nodes, "links": sankey_links},
        "rutas_top20": rutas_top20,
        "heatmap": {"origs": hm_origs, "dests": hm_dests, "data": hm_data},
        "sede_hacia_destino": sede_hacia_destino,
        "rutas_sla": rutas_sla,
        "top_creadores": top_creadores,
        "sedes": sedes_serie,
        "meses_venta_hdr": meses_venta_hdr,
        "top_skus": top_skus,
        "insights": insights,
    }
