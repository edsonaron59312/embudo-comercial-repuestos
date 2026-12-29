import io
import re
import sqlite3
import time
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse

from app_embudo.core.security import DataScope, get_data_scope, require_module_or_roles
from app_embudo.core.settings import settings
from app_embudo.core.zona_asesores_scope import coincide_asesor_zona, obtener_zona_jefe_scope
from app_embudo.integrations.spring_erp import open_spring_connection

router = APIRouter(
    prefix="/api/ordenes-compra",
    tags=["Ordenes de Compra e Importaciones"],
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

ALMACENES_ADUANA_TRANSITO = (
    "TRANSITO",
    "ADUANERO1",
    "ADUANERO2",
    "ALMPORTUA",
    "ALMTEMIMPO",
    "TRANRTRACU",
    "TRANREPGLO",
)

ALMACENES_VEHICULOS_SET = {
    "LIMAC", "CAMTRACUSA", "CAMTRACUCH", "TRANSITC", "TRANCTRACU", "LIMAB",
    "BUSHIGER", "ALMSERESP", "TRANSITB", "TRANHIGER", "BUSMART", "PDISHACMAN",
    "ALMCABINA", "ALMATOLVAS", "ALMAAQP", "EXHUNTRA", "EXHUNTRC",
}

ALMACENES_INSUMOS_SET = {
    "UTILES", "ALMATOLINS", "OBSOLETOS", "OBSOLETOGB", "OBSOLETOSH",
    "ALMASDATE", "SUMHIGER", "SUMSUPTOLV", "SUMTRACUSA", "COMMODITIE",
}

LINEAS_NO_REPUESTOS_SET = {
    "03", "04", "05", "07", "08", "09", "10", "11", "12", "13", "14", "18", "22", "MCNA",
}

VIA_LABELS = {
    "M": "Maritimo",
    "A": "Aereo",
    "C": "Courier",
    "T": "Terrestre",
    "*": "Otros",
    "": "Sin especificar",
}


def _zona_jefe_oc(scope) -> str:
    return obtener_zona_jefe_scope(scope)


def _map_almacenes_zona_spring(conn) -> dict:
    mapa = {}
    try:
        cur = conn.cursor()
        cur.execute(
            "SELECT LTRIM(RTRIM(ISNULL(AlmacenCodigo, ''))), LTRIM(RTRIM(ISNULL(DescripcionLocal, ''))), LTRIM(RTRIM(ISNULL(AlmacenRegion, ''))) "
            "FROM WH_AlmacenMast WITH (NOLOCK)"
        )
        for cod, desc, reg in cur.fetchall():
            if not cod:
                continue
            r_u = (reg or "").strip().upper()
            d_u = f"{cod} {desc}".upper()
            if "SUR" in r_u or any(k in d_u for k in ("SUR", "AQP", "AREQUIPA", "CUSCO", "TACNA", "JULIACA", "PUNO")):
                mapa[cod.upper()] = "SUR"
            elif "NORTE" in r_u or any(k in d_u for k in ("NORTE", "TRU", "TRUJILLO", "CHICLAYO", "PIURA", "CAJAMARCA", "CHIMBOTE")):
                mapa[cod.upper()] = "NORTE"
    except Exception:
        pass
    return mapa

def _clean_str(val) -> str:
    if val is None:
        return ""
    s = str(val).strip()
    return "" if s in ("None", "nan", "NaT") else s


def _to_float(val, default=0.0) -> float:
    try:
        return float(val) if val is not None else default
    except Exception:
        return default


def _fmt_date(val) -> str:
    if val is None:
        return ""
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d")
    return str(val)[:10]


def _es_no_repuesto_oc(alm_cod: str, linea_cod: str, linea_desc: str) -> bool:
    a_up = (alm_cod or "").upper()
    lc_up = (linea_cod or "").upper()
    ld_up = (linea_desc or "").upper()
    if a_up in ALMACENES_VEHICULOS_SET or a_up in ALMACENES_INSUMOS_SET or a_up.startswith("HERR"):
        return True
    if lc_up in LINEAS_NO_REPUESTOS_SET:
        return True
    if any(kw in ld_up for kw in ("HERRAMIENTA", "ACTIVO FIJO", "UTILES", "UNIDADES ESPECIALES", "SUMINISTRO")):
        return True
    return False


REGEX_LOGISTICA_OC = re.compile(
    r"\b(LOGISTICA|INSUMOS?\s+LOGISTICA|SUMINISTROS?|ENVASES?|EMBALAJES?|STRETCH\s+FILM|"
    r"PRECINTOS?|CINTA\s+AISLANTE|CINTA\s+MASKING|CINTA\s+EMBALAJE|PINTURAS?|THINNER|THINER|"
    r"BARNIZ|ESMALTE|LIJA|HERRAMIENTAS?|EPP|GUANTES?|MASCARILLA|TRAPO|WAYPE|WAIPE|UTILES|"
    r"BOLSA\s+PLASTICA|CAJA\s+CARTON|PAPEL\s+BOND|TONER)\b",
    re.IGNORECASE,
)


CREADORES_COMERCIAL_MOSTRADOR = (
    "SAGUANAY CRUZ",
    "LUPERDI ALVITES",
    "VELASQUEZ AGUADO",
    "QUISPE AVENDA",
    "HERNANDEZ HERNANDEZ, ADELMO",
    "ZAMORA PEREZ",
    "TICONA COILA",
    "VALDIVIEZO NIMA",
    "JAMANCA TORRES",
)

APROBADORES_COMERCIAL_MOSTRADOR = (
    "VELASQUEZ AGUADO",
    "SALINAS LUZA",
    "MORALES DAVILA, JOSE LUIS",
)

CREADORES_TALLER = (
    "TELLO HUAMAN",
    "LIZARBE CRUZ",
    "GOMEZ SULCA, FERNANDO",  # Codificador Taller Barbadillo (usa ALMBARINSU / Dept 07 en Spring)
    "LLUMPO CASTRO",
)

APROBADORES_TALLER = (
    "LLUMPO CASTRO",
)

PERSONAL_SINIESTROS = (
    "GIRON SOBREVILLA",
    "ESCALANTE SALDARRIAGA",
)


def _clasificar_area_rq_oc(
    depto_cod: str,
    depto_desc: str,
    cc: str,
    obs: str,
    alm_cod: str,
    *,
    preparador_oc: str = "",
    creador_rq: str = "",
    aprobador_rq: str = "",
    comprador_rq: str = "",
    linea_cod: str = "",
    item_desc: str = "",
) -> str:
    d_c = (depto_cod or "").strip().upper()
    d_d = (depto_desc or "").strip().upper()
    c_c = (cc or "").strip().upper()
    a_u = (alm_cod or "").strip().upper()
    l_c = (linea_cod or "").strip().upper()
    prep_u = (preparador_oc or "").strip().upper()
    crea_u = (creador_rq or "").strip().upper()
    aprob_u = (aprobador_rq or "").strip().upper()
    comp_u = (comprador_rq or "").strip().upper()
    obs_u = (obs or "").strip().upper()
    desc_u = (item_desc or "").strip().upper()

    # 1. Siniestros (Depto 12, David Giron, Gerente Miguel Escalante)
    if (
        d_c == "12"
        or any(p in crea_u for p in PERSONAL_SINIESTROS)
        or any(p in aprob_u for p in PERSONAL_SINIESTROS)
    ):
        return "SINIESTRO"

    # 2. Logistica pura por item/linea/depto o Andre Pereyra
    if (
        d_c in ("10", "11", "AL", "01", "WH")
        or a_u in ALMACENES_INSUMOS_SET
        or a_u.startswith("HERR")
        or l_c in ("05", "07", "22")
        or "PEREYRA MORALES" in crea_u
        or "PEREYRA MORALES" in comp_u
        or "AQUIJE PILLACA" in crea_u
        or REGEX_LOGISTICA_OC.search(desc_u)
    ):
        return "LOGISTICA"

    # 3. Kevin Valderrama: antes Taller (Dept 06 / Jhimy Llumpo), ahora Abastecimiento / Reposicion Stock
    if "VALDERRAMA CONDORI" in crea_u:
        if d_c in ("06", "OP") or any(p in aprob_u for p in APROBADORES_TALLER):
            return "TALLER"
        return "REPUESTOS MOSTRADOR"

    # 4. Asesores y Jefes Comerciales / Repuestos Mostrador (inmune a glosas 'PARA TALLER' o OCs consolidadas)
    if (
        any(p in crea_u for p in CREADORES_COMERCIAL_MOSTRADOR)
        or any(p in aprob_u for p in APROBADORES_COMERCIAL_MOSTRADOR)
    ):
        return "REPUESTOS MOSTRADOR"

    # 5. Taller (Edisson Tello, Jhimy Llumpo, Arturo Lizarbe, Fernando Gomez Sulca Barbadillo, Depto 06/OP)
    if (
        any(p in crea_u for p in CREADORES_TALLER)
        or any(p in aprob_u for p in APROBADORES_TALLER)
        or d_c in ("06", "OP")
    ):
        return "TALLER"

    if "PEREYRA MORALES" in prep_u or "AQUIJE PILLACA" in prep_u:
        return "LOGISTICA"

    # 6. Departamentos explicitos de Spring ERP (WH_Requisiciones.Departamento -> departmentmst)
    if d_c in ("05", "RE", "02") or "REPUESTO" in d_d:
        return "REPUESTOS MOSTRADOR"
    if d_c == "07" or c_c == "1131" or a_u == "PDISHACMAN":
        return "PDI"
    if d_c == "09":
        return "GARANTIA"

    # 7. Fallback por texto libre SOLO cuando la OC no tiene Departamento/RQ asociado
    txt_fb = f"{d_d} {obs_u}"
    if REGEX_LOGISTICA_OC.search(txt_fb):
        return "LOGISTICA"
    if "SINIESTRO" in txt_fb:
        return "SINIESTRO"
    if "PDI" in txt_fb:
        return "PDI"
    if "TALLER" in txt_fb:
        return "TALLER"
    if "GARANTIA" in txt_fb:
        return "GARANTIA"
    if "MOSTRADOR" in txt_fb:
        return "REPUESTOS MOSTRADOR"
    if d_d:
        return d_d[:24]
    return "OTROS"


def _clasificar_area_consulta_oc(
    comprador_rq: str,
    preparador_oc: str,
    area_solicitante: str,
    tipo_origen: str,
    aprobador_rq: str = "",
    creador_rq: str = "",
) -> str:
    """Determina a que area/responsable se le hace la consulta por el estado de la compra."""
    comp_u = (comprador_rq or "").strip().upper()
    prep_u = (preparador_oc or "").strip().upper()
    aprob_u = (aprobador_rq or "").strip().upper()
    crea_u = (creador_rq or "").strip().upper()

    if (
        "TAPARA TAPIA" in comp_u
        or "PEREYRA MORALES" in comp_u
        or "AQUIJE PILLACA" in comp_u
        or "PEREYRA MORALES" in prep_u
        or "AQUIJE PILLACA" in prep_u
        or area_solicitante == "LOGISTICA"
    ):
        return "LOGISTICA (Roxana Tapara)"
    if "VILCHEZ" in comp_u and "ROGGER" in comp_u:
        return "COMPRAS ATE (Roger Vilchez)"
    if "ARANDA CHUPA" in comp_u or "AXEL" in comp_u:
        return "COMPRAS PROVINCIA (Axel Aranda)"
    if "VALDERRAMA CONDORI" in comp_u or "VALDERRAMA CONDORI" in prep_u or (tipo_origen == "IMPORTACION" and "VALDERRAMA CONDORI" in crea_u):
        return "IMPORTACIONES (Kevin Valderrama)"
    if "VILLANUEVA" in comp_u or "VILLANUEVA" in prep_u or "VILLANUEVA" in aprob_u or tipo_origen == "IMPORTACION":
        return "IMPORTACIONES (Villanueva / Ext.)"
    if "VENTE QUISPE" in comp_u or "VENTE QUISPE" in aprob_u:
        return "COMPRAS (Jef. Martin Vente)"
    if "HIDALGO BARZOLA" in comp_u or "HIDALGO BARZOLA" in prep_u or (not comp_u and "HIDALGO BARZOLA" in aprob_u):
        return "ABASTECIMIENTO (Jessica Hidalgo)"
    if comp_u:
        return f"COMPRAS ({comprador_rq.strip()[:22]})"
    return "POR ASIGNAR"


_CACHE_PEDIDOS = {"ts": 0.0, "data": {}}
_CACHE_ADUANA_STATS = {"ts": 0.0, "data": {"skus": 0, "unidades": 0.0}}
_CACHE_DEP_MAP = {"ts": 0.0, "data": {}}
_CACHE_SPRING_RAW = {}  # key -> {"ts": float, "rows": list, "extra": dict}


def _cargar_pedidos_pendientes_map(*, forzar: bool = False) -> dict:
    """Devuelve {SKU: {'pedidos': cnt, 'unidades': sum_pend, 'top_cliente': '...', 'fecha_mas_antigua': '...'}} desde cache_embudo_spring.db (cacheado 60s)."""
    now = time.monotonic()
    if not forzar and _CACHE_PEDIDOS["data"] and (now - _CACHE_PEDIDOS["ts"]) < 60.0:
        return _CACHE_PEDIDOS["data"]

    ped_map = {}
    try:
        with sqlite3.connect(settings.db_cache, timeout=15) as con:
            tbls = [
                r[0]
                for r in con.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'pedidos_20%' ORDER BY name DESC LIMIT 2"
                ).fetchall()
            ]
            for tbl in tbls:
                rows = con.execute(
                    f"""
                    SELECT
                        UPPER(TRIM(Codigo_Repuesto)) AS SKU,
                        COUNT(DISTINCT Nro_Pedido) AS Pedidos,
                        SUM(COALESCE(Cantidad_Pedida, 0) - COALESCE(Cantidad_Facturada_Real, 0)) AS UndPend,
                        MAX(TRIM(COALESCE(Cliente_Nombre, ''))) AS TopCli,
                        MIN(substr(CAST(Fecha_Pedido AS TEXT), 1, 10)) AS MinFecha
                    FROM "{tbl}"
                    WHERE TRIM(COALESCE(Estado_Pedido, '')) NOT IN ('AN', 'CE', 'CO')
                      AND Estatus_Pedido_Embudo IN ('PENDIENTE_DE_FACTURAR', 'FACTURADO_PARCIAL')
                      AND (COALESCE(Cantidad_Pedida, 0) - COALESCE(Cantidad_Facturada_Real, 0)) > 0
                      AND TRIM(COALESCE(Codigo_Repuesto, '')) <> ''
                    GROUP BY UPPER(TRIM(Codigo_Repuesto))
                    """
                ).fetchall()
                for r in rows:
                    sku = _clean_str(r[0]).upper()
                    if not sku:
                        continue
                    prev = ped_map.get(sku)
                    cnt = int(_to_float(r[1], 0))
                    und = round(_to_float(r[2], 0.0), 2)
                    cli = _clean_str(r[3])
                    f_min = _clean_str(r[4])
                    if not prev:
                        ped_map[sku] = {
                            "pedidos": cnt,
                            "unidades": und,
                            "top_cliente": cli,
                            "fecha_mas_antigua": f_min,
                        }
                    else:
                        prev["pedidos"] += cnt
                        prev["unidades"] = round(prev["unidades"] + und, 2)
                        if not prev["top_cliente"] and cli:
                            prev["top_cliente"] = cli
        _CACHE_PEDIDOS["ts"] = now
        _CACHE_PEDIDOS["data"] = ped_map
    except Exception:
        if _CACHE_PEDIDOS["data"]:
            return _CACHE_PEDIDOS["data"]
    return ped_map


def _obtener_dep_map(cur) -> dict:
    now = time.monotonic()
    if _CACHE_DEP_MAP["data"] and (now - _CACHE_DEP_MAP["ts"]) < 600.0:
        return _CACHE_DEP_MAP["data"]
    try:
        cur.execute("SELECT LTRIM(RTRIM(department)), LTRIM(RTRIM(ISNULL(description, ''))) FROM departmentmst WITH (NOLOCK)")
        dm = {_clean_str(r[0]): _clean_str(r[1]) for r in cur.fetchall() if _clean_str(r[0])}
        _CACHE_DEP_MAP["ts"] = now
        _CACHE_DEP_MAP["data"] = dm
        return dm
    except Exception:
        return _CACHE_DEP_MAP["data"] or {}


def _obtener_aduana_stats(cur, *, forzar: bool = False) -> dict:
    now = time.monotonic()
    if not forzar and _CACHE_ADUANA_STATS["ts"] > 0 and (now - _CACHE_ADUANA_STATS["ts"]) < 60.0:
        return dict(_CACHE_ADUANA_STATS["data"])
    stats = {"skus": 0, "unidades": 0.0}
    try:
        in_sql = ",".join(f"'{a}'" for a in ALMACENES_ADUANA_TRANSITO if re.fullmatch(r"[A-Z0-9_]{1,15}", a))
        cur.execute(
            f"""
            SELECT
                COUNT(DISTINCT l.Item) AS skus,
                SUM(ISNULL(l.StockActual, 0)) AS und
            FROM WH_ItemAlmacenLote l WITH (NOLOCK)
            WHERE ISNULL(l.StockActual, 0) > 0
              AND l.AlmacenCodigo IN ({in_sql})
            """
        )
        ra = cur.fetchone()
        if ra:
            stats["skus"] = int(_to_float(ra[0], 0))
            stats["unidades"] = round(_to_float(ra[1], 0.0), 2)
        _CACHE_ADUANA_STATS["ts"] = now
        _CACHE_ADUANA_STATS["data"] = stats
    except Exception:
        if _CACHE_ADUANA_STATS["ts"] > 0:
            return dict(_CACHE_ADUANA_STATS["data"])
    return stats


def _resolver_multi_rq_items_pk(cur, rqs_set: set[str]) -> dict:
    """Resuelve en ~45ms (via PK CompaniaSocio + RequisicionNumero) el mapeo (RQ, SKU) -> metadatos de esa RQ."""
    valid_rqs = sorted(x for x in rqs_set if re.fullmatch(r"[A-Z0-9]{1,15}", x))
    if not valid_rqs:
        return {}
    rq_item_map = {}
    for i in range(0, len(valid_rqs), 500):
        chunk = valid_rqs[i : i + 500]
        in_sql = ",".join(f"'{x}'" for x in chunk)
        cur.execute(
            f"""
            SELECT
                LTRIM(RTRIM(rd.RequisicionNumero)),
                LTRIM(RTRIM(ISNULL(rd.Item, ''))),
                LTRIM(RTRIM(ISNULL(p_ip.NombreCompleto, ''))),
                LTRIM(RTRIM(ISNULL(p_ia.NombreCompleto, ''))),
                LTRIM(RTRIM(ISNULL(p_ic.NombreCompleto, ''))),
                LTRIM(RTRIM(ISNULL(r_i.Departamento, ''))),
                LTRIM(RTRIM(ISNULL(r_i.CentroCosto, ''))),
                LTRIM(RTRIM(ISNULL(r_i.Estado, ''))),
                r_i.FechaPreparacion,
                r_i.FechaAprobacion,
                LTRIM(RTRIM(ISNULL(r_i.PrioridadCodigo, '1'))),
                LTRIM(RTRIM(ISNULL(r_i.UnidadNegocio, ''))),
                LTRIM(RTRIM(ISNULL(cc_i.LocalName, ISNULL(r_i.CentroCosto, '')))),
                LTRIM(RTRIM(ISNULL(cro_i.DescripcionLocal, ISNULL(r_i.Clasificacion, '')))),
                LTRIM(RTRIM(ISNULL(r_i.ComprasAlmacenFlag, 'C'))),
                LTRIM(RTRIM(ISNULL(r_i.ClasificacionCompras, '')))
            FROM WH_RequisicionDetalle rd WITH (NOLOCK)
            INNER JOIN WH_Requisiciones r_i WITH (NOLOCK)
                ON r_i.CompaniaSocio = rd.CompaniaSocio
               AND r_i.RequisicionNumero = rd.RequisicionNumero
            LEFT JOIN PersonaMast p_ip WITH (NOLOCK) ON p_ip.Persona = r_i.PreparadaPor
            LEFT JOIN PersonaMast p_ia WITH (NOLOCK) ON p_ia.Persona = r_i.AprobadaPor
            LEFT JOIN PersonaMast p_ic WITH (NOLOCK) ON p_ic.Persona = r_i.Comprador
            LEFT JOIN AC_CostCenterMst cc_i WITH (NOLOCK)
                ON cc_i.CostCenter = COALESCE(NULLIF(r_i.DefaultPrime, ''), r_i.CentroCosto)
            LEFT JOIN WH_ClasificacionRequOrden cro_i WITH (NOLOCK)
                ON cro_i.Clasificacion = r_i.Clasificacion AND cro_i.RequisicionOrdenCompraFlag = 'R'
            WHERE rd.CompaniaSocio IN ('00000000', '00000100', '00000200', '00000400')
              AND rd.RequisicionNumero IN ({in_sql})
            ORDER BY rd.RequisicionNumero ASC
            """
        )
        for rr in cur.fetchall():
            rq_item_map[(_clean_str(rr[0]), _clean_str(rr[1]))] = (
                _clean_str(rr[2]),
                _clean_str(rr[3]),
                _clean_str(rr[4]),
                _clean_str(rr[5]),
                _clean_str(rr[6]),
                _clean_str(rr[7]).upper(),
                _fmt_date(rr[8]),
                _fmt_date(rr[9]),
                _clean_str(rr[10]) or "1",
                _clean_str(rr[11]).upper(),
                _clean_str(rr[12]),
                _clean_str(rr[13]),
                _clean_str(rr[14]).upper() or "C",
                _clean_str(rr[15]).upper(),
            )
    return rq_item_map


def _consultar_ordenes_compra_spring(
    *,
    estado: str = "pendientes",
    tipo: str = "todos",
    via: str = "",
    almacen: str = "",
    area: str = "",
    area_consulta: str = "",
    q: str = "",
    dias_ventana: int = 365,
    solo_repuestos: bool = True,
    solo_con_pedidos: bool = False,
    ver_costos: bool = False,
    forzar: bool = False,
    limite_items: int = 0,
    zona_filtro: str = "",
):
    est_norm = _clean_str(estado).lower() or "pendientes"
    tipo_norm = _clean_str(tipo).lower() or "todos"
    via_f = _clean_str(via).upper()
    alm_f = _clean_str(almacen).upper()
    area_f = _clean_str(area).upper()
    area_cons_f = _clean_str(area_consulta).upper()
    q_f = _clean_str(q).lower()
    dias_i = max(7, min(1825, int(dias_ventana or 365)))
    solo_rep_b = bool(solo_repuestos) and area_f != "LOGISTICA" and "LOGISTICA" not in area_cons_f
    solo_ped_b = bool(solo_con_pedidos)
    zf = _clean_str(zona_filtro).upper()
    es_jefe_zona = zf in ("SUR", "NORTE")

    t0 = time.perf_counter()
    items = []
    almacenes_map = {}
    chips_consulta_ocs = {}

    if est_norm == "aduana":
        fuente = "aduana"
        cache_key = ("aduana", 0, "", "", "")
    elif est_norm == "requisiciones":
        fuente = "requisiciones"
        cache_key = ("requisiciones", dias_i, tipo_norm, via_f, alm_f)
    elif est_norm in ("pendientes", "vencidas", "parciales"):
        fuente = "abiertas"
        cache_key = ("abiertas", dias_i, tipo_norm, via_f, alm_f)
    elif est_norm == "historico":
        fuente = "historico"
        cache_key = ("historico", dias_i, tipo_norm, via_f, alm_f)
    else:
        fuente = "todos"
        cache_key = ("todos", dias_i, tipo_norm, via_f, alm_f)

    if forzar:
        _CACHE_SPRING_RAW.clear()

    now_m = time.monotonic()
    cached_entry = None if forzar else _CACHE_SPRING_RAW.get(cache_key)
    cache_hit = bool(cached_entry and (now_m - cached_entry["ts"]) < 30.0)
    ped_map = _cargar_pedidos_pendientes_map(forzar=forzar)

    if cache_hit:
        raw_rows = cached_entry["rows"]
        dep_map = cached_entry["dep_map"]
        rq_item_map = cached_entry["rq_item_map"]
        aduana_stats = dict(_CACHE_ADUANA_STATS["data"]) if _CACHE_ADUANA_STATS["ts"] > 0 else cached_entry["aduana_stats"]
    else:
        conn = open_spring_connection()
        try:
            cur = conn.cursor()
            aduana_stats = _obtener_aduana_stats(cur, forzar=forzar)
            dep_map = _obtener_dep_map(cur)
            rq_item_map = {}

            if fuente == "aduana":
                in_sql = ",".join(f"'{a}'" for a in ALMACENES_ADUANA_TRANSITO if re.fullmatch(r"[A-Z0-9_]{1,15}", a))
                sql_ad = f"""
                    SELECT
                        LTRIM(RTRIM(l.AlmacenCodigo)) AS AlmCod,
                        LTRIM(RTRIM(ISNULL(a.DescripcionLocal, l.AlmacenCodigo))) AS AlmDesc,
                        LTRIM(RTRIM(l.Item)) AS SKU,
                        LTRIM(RTRIM(ISNULL(m.DescripcionLocal, ''))) AS Descripcion,
                        LTRIM(RTRIM(ISNULL(m.UnidadCodigo, 'UND'))) AS Unidad,
                        LTRIM(RTRIM(ISNULL(m.Linea, ''))) AS LineaCod,
                        LTRIM(RTRIM(ISNULL(cl.DescripcionLocal, ISNULL(m.Linea, '')))) AS LineaDesc,
                        LTRIM(RTRIM(ISNULL(m.NumeroDeParte, ''))) AS NroParte,
                        SUM(ISNULL(l.StockActual, 0)) AS StockAct,
                        SUM(ISNULL(l.StockComprometido, 0)) AS StockComp,
                        MIN(l.FechaIngreso) AS FechaIngreso,
                        DATEDIFF(DAY, MIN(l.FechaIngreso), GETDATE()) AS DiasAduana,
                        MAX(COALESCE(NULLIF(l.PrecioPromedioDolares, 0), NULLIF(l.PrecioUnitarioDolares, 0), m.PrecioUnitarioDolares, 0)) AS CostoUSD
                    FROM WH_ItemAlmacenLote l WITH (NOLOCK)
                    LEFT JOIN WH_AlmacenMast a WITH (NOLOCK) ON a.AlmacenCodigo = l.AlmacenCodigo
                    LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = l.Item
                    LEFT JOIN WH_ClaseLinea cl WITH (NOLOCK) ON cl.Linea = m.Linea
                    WHERE ISNULL(l.StockActual, 0) > 0
                      AND l.AlmacenCodigo IN ({in_sql})
                    GROUP BY
                        LTRIM(RTRIM(l.AlmacenCodigo)),
                        LTRIM(RTRIM(ISNULL(a.DescripcionLocal, l.AlmacenCodigo))),
                        LTRIM(RTRIM(l.Item)),
                        LTRIM(RTRIM(ISNULL(m.DescripcionLocal, ''))),
                        LTRIM(RTRIM(ISNULL(m.UnidadCodigo, 'UND'))),
                        LTRIM(RTRIM(ISNULL(m.Linea, ''))),
                        LTRIM(RTRIM(ISNULL(cl.DescripcionLocal, ISNULL(m.Linea, '')))),
                        LTRIM(RTRIM(ISNULL(m.NumeroDeParte, '')))
                    ORDER BY MIN(l.FechaIngreso) ASC, SUM(ISNULL(l.StockActual, 0)) DESC
                """
                cur.execute(sql_ad)
                raw_rows = cur.fetchall()
            elif fuente == "requisiciones":
                where_rq = [
                    "ISNULL(rc.ComprasAlmacenFlag, 'C') = 'C'",
                    "ISNULL(rc.Estado, '') <> 'AN'",
                    "ISNULL(rd.Estado, '') <> 'AN'",
                    f"rc.FechaPreparacion >= DATEADD(DAY, -{dias_i}, GETDATE())",
                ]
                params_rq = []
                if tipo_norm == "importacion":
                    where_rq.append(
                        "(UPPER(LTRIM(RTRIM(ISNULL(rc.ClasificacionCompras, '')))) = 'FOR' "
                        "OR LEFT(LTRIM(ISNULL(oc.NumeroOrden, rc.NumeroOrden)), 3) = 'FOR' "
                        "OR ISNULL(oc.LocalForeignFlag, '') = 'F' "
                        "OR UPPER(LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, '')))) IN ('TRANSITO','ADUANERO','ALMTEMIMPO'))"
                    )
                elif tipo_norm == "local":
                    where_rq.append(
                        "(UPPER(LTRIM(RTRIM(ISNULL(rc.ClasificacionCompras, '')))) <> 'FOR' "
                        "AND LEFT(LTRIM(ISNULL(oc.NumeroOrden, rc.NumeroOrden)), 3) <> 'FOR' "
                        "AND ISNULL(oc.LocalForeignFlag, 'L') <> 'F' "
                        "AND UPPER(LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, '')))) NOT IN ('TRANSITO','ADUANERO','ALMTEMIMPO'))"
                    )
                if via_f and re.fullmatch(r"[A-Z0-9]{1,5}", via_f):
                    where_rq.append(f"LTRIM(RTRIM(COALESCE(NULLIF(oc.ViaTransporte, ''), rc.ViaTransporte, ''))) = '{via_f}'")
                elif via_f:
                    where_rq.append("LTRIM(RTRIM(COALESCE(NULLIF(oc.ViaTransporte, ''), rc.ViaTransporte, ''))) = ?")
                    params_rq.append(via_f)
                if alm_f and re.fullmatch(r"[A-Z0-9_]{1,15}", alm_f):
                    where_rq.append(f"LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, ''))) = '{alm_f}'")
                elif alm_f:
                    where_rq.append("LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, ''))) = ?")
                    params_rq.append(alm_f)

                sql_rq = f"""
                    SELECT TOP 5000
                        LTRIM(RTRIM(rc.RequisicionNumero)) AS NroRQ,
                        LTRIM(RTRIM(ISNULL(rc.LocalForeignFlag, 'L'))) AS LF,
                        LTRIM(RTRIM(ISNULL(rc.ViaTransporte, ''))) AS ViaTrans,
                        LTRIM(RTRIM(ISNULL(rc.Estado, ''))) AS EstCab,
                        LTRIM(RTRIM(ISNULL(rc.NumeroOrden, ''))) AS NroOC,
                        LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, ''))) AS AlmCod,
                        LTRIM(RTRIM(ISNULL(a.DescripcionLocal, rc.AlmacenCodigo))) AS AlmDesc,
                        rc.FechaPreparacion,
                        rc.FechaRequerida,
                        DATEDIFF(DAY, rc.FechaPreparacion, GETDATE()) AS DiasEspera,
                        LTRIM(RTRIM(ISNULL(rc.Departamento, ''))) AS DeptoCod,
                        LTRIM(RTRIM(ISNULL(rc.CentroCosto, ''))) AS CC,
                        LTRIM(RTRIM(ISNULL(rc.DefaultPrime, ''))) AS DefPrime,
                        LTRIM(RTRIM(ISNULL(p_prep.NombreCompleto, rc.UltimoUsuario))) AS CreadorRQ,
                        LTRIM(RTRIM(ISNULL(p_apr.NombreCompleto, ''))) AS AprobadorRQ,
                        LTRIM(RTRIM(ISNULL(p_comp.NombreCompleto, ''))) AS CompradorRQ,
                        LTRIM(RTRIM(ISNULL(p_oc.NombreCompleto, oc.UltimoUsuario))) AS PreparadorOC,
                        LTRIM(RTRIM(ISNULL(rc.Comentarios, ''))) AS Comentarios,
                        ISNULL(rd.Secuencia, 1) AS Secuencia,
                        LTRIM(RTRIM(ISNULL(rd.Item, ''))) AS SKU,
                        LTRIM(RTRIM(ISNULL(m.DescripcionLocal, rd.Descripcion))) AS Descripcion,
                        LTRIM(RTRIM(ISNULL(m.UnidadCodigo, rd.UnidadCodigo))) AS Unidad,
                        LTRIM(RTRIM(ISNULL(m.Linea, ''))) AS LineaCod,
                        LTRIM(RTRIM(ISNULL(cl.DescripcionLocal, ISNULL(m.Linea, '')))) AS LineaDesc,
                        LTRIM(RTRIM(ISNULL(m.NumeroDeParte, ''))) AS NroParte,
                        ISNULL(rd.CantidadPedida, 0) AS Pedida,
                        ISNULL(rd.CantidadRecibida, 0) AS Recibida,
                        ISNULL(m.PrecioUnitarioDolares, 0) AS CostoMastUSD,
                        rc.FechaAprobacion AS FechaAprRQ,
                        oc.FechaPreparacion AS FechaOC,
                        LTRIM(RTRIM(ISNULL(oc.LocalForeignFlag, ''))) AS LF_OC,
                        LTRIM(RTRIM(ISNULL(oc.ViaTransporte, ''))) AS Via_OC,
                        LTRIM(RTRIM(ISNULL(oc.Estado, ''))) AS EstOC,
                        oc.FechaPrometida AS PromOC,
                        LTRIM(RTRIM(ISNULL(rc.ClasificacionCompras, ''))) AS ClasifComp,
                        LTRIM(RTRIM(ISNULL(cro.DescripcionLocal, ISNULL(rc.Clasificacion, '')))) AS ClasifDesc,
                        LTRIM(RTRIM(ISNULL(rc.PrioridadCodigo, '1'))) AS PrioCod,
                        LTRIM(RTRIM(ISNULL(rc.UnidadNegocio, ''))) AS UnidNeg,
                        LTRIM(RTRIM(ISNULL(cc_m.LocalName, ISNULL(rc.DefaultPrime, '')))) AS CCDesc,
                        LTRIM(RTRIM(ISNULL(rc.ComprasAlmacenFlag, 'C'))) AS CAFlag
                    FROM WH_RequisicionDetalle rd WITH (NOLOCK)
                    INNER JOIN WH_Requisiciones rc WITH (NOLOCK)
                        ON rc.CompaniaSocio = rd.CompaniaSocio
                       AND rc.RequisicionNumero = rd.RequisicionNumero
                    LEFT JOIN WH_AlmacenMast a WITH (NOLOCK) ON a.AlmacenCodigo = rc.AlmacenCodigo
                    LEFT JOIN WH_ClasificacionRequOrden cro WITH (NOLOCK) ON cro.Clasificacion = rc.Clasificacion AND cro.RequisicionOrdenCompraFlag = 'R'
                    LEFT JOIN AC_CostCenterMst cc_m WITH (NOLOCK) ON cc_m.CostCenter = COALESCE(NULLIF(rc.DefaultPrime, ''), rc.CentroCosto)
                    LEFT JOIN PersonaMast p_prep WITH (NOLOCK) ON p_prep.Persona = rc.PreparadaPor
                    LEFT JOIN PersonaMast p_apr WITH (NOLOCK) ON p_apr.Persona = rc.AprobadaPor
                    LEFT JOIN PersonaMast p_comp WITH (NOLOCK) ON p_comp.Persona = rc.Comprador
                    LEFT JOIN WH_OrdenCompra oc WITH (NOLOCK)
                        ON oc.CompaniaSocio = rc.CompaniaSocio
                       AND oc.NumeroOrden = rc.NumeroOrden
                    LEFT JOIN PersonaMast p_oc WITH (NOLOCK) ON p_oc.Persona = oc.PreparadaPor
                    LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = rd.Item
                    LEFT JOIN WH_ClaseLinea cl WITH (NOLOCK) ON cl.Linea = m.Linea
                    WHERE {' AND '.join(where_rq)}
                    ORDER BY rc.FechaPreparacion DESC, rc.RequisicionNumero DESC, rd.Secuencia ASC
                """
                cur.execute(sql_rq, tuple(params_rq))
                raw_rows = cur.fetchall()
            else:
                where_parts = [
                    "ISNULL(oc.Estado, '') NOT IN ('AN', 'CA')",
                    "ISNULL(d.Estado, '') NOT IN ('AN', 'CA')",
                    f"oc.FechaPreparacion >= DATEADD(DAY, -{dias_i}, GETDATE())",
                ]
                params = []
                if fuente == "abiertas":
                    where_parts.append("ISNULL(oc.Estado, '') NOT IN ('CO', 'CE')")
                    where_parts.append("ISNULL(d.Estado, '') NOT IN ('CO', 'CE')")
                    where_parts.append("(ISNULL(d.CantidadPedida, 0) - ISNULL(d.CantidadRecibida, 0)) > 0")
                elif fuente == "historico":
                    where_parts.append(
                        "(ISNULL(oc.Estado, '') IN ('CO', 'CE') OR ISNULL(d.Estado, '') IN ('CO', 'CE') "
                        "OR (ISNULL(d.CantidadPedida, 0) > 0 AND ISNULL(d.CantidadRecibida, 0) >= ISNULL(d.CantidadPedida, 0)))"
                    )

                if tipo_norm == "importacion":
                    where_parts.append("ISNULL(oc.LocalForeignFlag, 'L') = 'F'")
                elif tipo_norm == "local":
                    where_parts.append("ISNULL(oc.LocalForeignFlag, 'L') = 'L'")

                if via_f and re.fullmatch(r"[A-Z0-9]{1,5}", via_f):
                    where_parts.append(f"LTRIM(RTRIM(ISNULL(oc.ViaTransporte, ''))) = '{via_f}'")
                elif via_f:
                    where_parts.append("LTRIM(RTRIM(ISNULL(oc.ViaTransporte, ''))) = ?")
                    params.append(via_f)

                if alm_f and re.fullmatch(r"[A-Z0-9_]{1,15}", alm_f):
                    where_parts.append(f"LTRIM(RTRIM(ISNULL(oc.AlmacenCodigo, ''))) = '{alm_f}'")
                elif alm_f:
                    where_parts.append("LTRIM(RTRIM(ISNULL(oc.AlmacenCodigo, ''))) = ?")
                    params.append(alm_f)

                sql = f"""
                    SELECT TOP 5000
                        LTRIM(RTRIM(oc.NumeroOrden)) AS NroOC,
                        LTRIM(RTRIM(ISNULL(oc.LocalForeignFlag, 'L'))) AS LocalForeign,
                        LTRIM(RTRIM(ISNULL(oc.ViaTransporte, ''))) AS ViaTrans,
                        LTRIM(RTRIM(ISNULL(oc.Estado, ''))) AS EstadoCab,
                        CAST(oc.Proveedor AS VARCHAR(20)) AS ProvCod,
                        LTRIM(RTRIM(ISNULL(p.NombreCompleto, CAST(oc.Proveedor AS VARCHAR(20))))) AS ProvNombre,
                        LTRIM(RTRIM(ISNULL(oc.AlmacenCodigo, ''))) AS AlmCod,
                        LTRIM(RTRIM(ISNULL(a.DescripcionLocal, oc.AlmacenCodigo))) AS AlmDesc,
                        oc.FechaPreparacion,
                        COALESCE(d.FechaPrometida, oc.FechaPrometida) AS FechaProm,
                        DATEDIFF(DAY, COALESCE(d.FechaPrometida, oc.FechaPrometida), GETDATE()) AS DiasAtraso,
                        LTRIM(RTRIM(ISNULL(oc.MonedaCodigo, 'EX'))) AS Moneda,
                        ISNULL(oc.TipodeCambio, 3.5) AS TC,
                        LTRIM(RTRIM(ISNULL(oc.RequisicionNumero, ''))) AS ReqNro,
                        LTRIM(RTRIM(ISNULL(oc.Observaciones, ''))) AS Obs,
                        ISNULL(d.Secuencia, 1) AS Secuencia,
                        LTRIM(RTRIM(ISNULL(d.Item, ''))) AS SKU,
                        LTRIM(RTRIM(ISNULL(m.DescripcionLocal, d.Descripcion))) AS Descripcion,
                        LTRIM(RTRIM(ISNULL(m.UnidadCodigo, d.UnidadCodigo))) AS Unidad,
                        LTRIM(RTRIM(ISNULL(m.Linea, ''))) AS LineaCod,
                        LTRIM(RTRIM(ISNULL(cl.DescripcionLocal, ISNULL(m.Linea, '')))) AS LineaDesc,
                        LTRIM(RTRIM(ISNULL(m.NumeroDeParte, ''))) AS NroParte,
                        ISNULL(d.CantidadPedida, 0) AS Pedida,
                        ISNULL(d.CantidadRecibida, 0) AS Recibida,
                        ISNULL(d.PrecioUnitario, 0) AS PrecioUnit,
                        LTRIM(RTRIM(ISNULL(d.Estado, ''))) AS EstadoDet,
                        LTRIM(RTRIM(ISNULL(p_oc.NombreCompleto, oc.UltimoUsuario))) AS PreparadorOC,
                        LTRIM(RTRIM(ISNULL(p_rq_prep.NombreCompleto, oc.RequisicionSolicitante))) AS CreadorRQ,
                        LTRIM(RTRIM(ISNULL(p_rq_apr.NombreCompleto, ''))) AS AprobadorRQ,
                        LTRIM(RTRIM(ISNULL(p_rq_comp.NombreCompleto, ''))) AS CompradorRQ,
                        LTRIM(RTRIM(ISNULL(rc.Departamento, ''))) AS DeptoCod,
                        LTRIM(RTRIM(ISNULL(COALESCE(NULLIF(oc.CentroCosto, ''), rc.CentroCosto), ''))) AS CC,
                        LTRIM(RTRIM(ISNULL(rc.RequisicionNumero, ''))) AS RcReq,
                        LTRIM(RTRIM(ISNULL(rc.Estado, ''))) AS EstRQ,
                        rc.FechaPreparacion AS FechaPrepRQ,
                        rc.FechaAprobacion AS FechaAprobRQ,
                        LTRIM(RTRIM(ISNULL(rc.PrioridadCodigo, '1'))) AS PrioCodRQ,
                        LTRIM(RTRIM(ISNULL(rc.UnidadNegocio, ''))) AS UnidNegRQ,
                        LTRIM(RTRIM(ISNULL(cc_m.LocalName, ISNULL(COALESCE(NULLIF(oc.CentroCosto, ''), rc.CentroCosto), '')))) AS CCDescRQ,
                        LTRIM(RTRIM(ISNULL(cro.DescripcionLocal, ISNULL(rc.Clasificacion, '')))) AS ClasifDescRQ,
                        LTRIM(RTRIM(ISNULL(rc.ComprasAlmacenFlag, 'C'))) AS CAFlagRQ,
                        LTRIM(RTRIM(ISNULL(rc.ClasificacionCompras, ''))) AS ClasifCompRQ,
                        oc.FechaAprobacion AS FechaAprobOC
                    FROM WH_OrdenCompraDetalle d WITH (NOLOCK)
                    INNER JOIN WH_OrdenCompra oc WITH (NOLOCK)
                        ON oc.CompaniaSocio = d.CompaniaSocio
                       AND oc.NumeroOrden = d.NumeroOrden
                    LEFT JOIN PersonaMast p WITH (NOLOCK)
                        ON p.Persona = oc.Proveedor
                    LEFT JOIN PersonaMast p_oc WITH (NOLOCK)
                        ON p_oc.Persona = oc.PreparadaPor
                    LEFT JOIN WH_Requisiciones rc WITH (NOLOCK)
                        ON rc.CompaniaSocio = oc.CompaniaSocio
                       AND oc.RequisicionNumero > ''
                       AND rc.RequisicionNumero = LEFT(LTRIM(oc.RequisicionNumero), 10)
                    LEFT JOIN AC_CostCenterMst cc_m WITH (NOLOCK)
                        ON cc_m.CostCenter = COALESCE(NULLIF(rc.DefaultPrime, ''), NULLIF(oc.CentroCosto, ''), rc.CentroCosto)
                    LEFT JOIN WH_ClasificacionRequOrden cro WITH (NOLOCK)
                        ON cro.Clasificacion = rc.Clasificacion AND cro.RequisicionOrdenCompraFlag = 'R'
                    LEFT JOIN PersonaMast p_rq_prep WITH (NOLOCK)
                        ON p_rq_prep.Persona = rc.PreparadaPor
                    LEFT JOIN PersonaMast p_rq_apr WITH (NOLOCK)
                        ON p_rq_apr.Persona = rc.AprobadaPor
                    LEFT JOIN PersonaMast p_rq_comp WITH (NOLOCK)
                        ON p_rq_comp.Persona = rc.Comprador
                    LEFT JOIN WH_AlmacenMast a WITH (NOLOCK)
                        ON a.AlmacenCodigo = oc.AlmacenCodigo
                    LEFT JOIN WH_ItemMast m WITH (NOLOCK)
                        ON m.Item = d.Item
                    LEFT JOIN WH_ClaseLinea cl WITH (NOLOCK)
                        ON cl.Linea = m.Linea
                    WHERE {' AND '.join(where_parts)}
                    ORDER BY
                        CASE WHEN ISNULL(oc.Estado, '') IN ('CO', 'CE') THEN 1 ELSE 0 END ASC,
                        oc.FechaPreparacion DESC,
                        oc.NumeroOrden DESC,
                        d.Secuencia ASC
                """
                cur.execute(sql, tuple(params))
                raw_rows = cur.fetchall()

                multi_rqs = set()
                for r in raw_rows:
                    rn = _clean_str(r[13]).strip("/")
                    if "/" in rn:
                        for tok in rn.split("/"):
                            t_c = tok.strip()
                            if len(t_c) >= 6:
                                multi_rqs.add(t_c)
                if multi_rqs:
                    rq_item_map = _resolver_multi_rq_items_pk(cur, multi_rqs)

            if len(_CACHE_SPRING_RAW) >= 10:
                oldest_k = min(_CACHE_SPRING_RAW, key=lambda k: _CACHE_SPRING_RAW[k]["ts"])
                _CACHE_SPRING_RAW.pop(oldest_k, None)
            _CACHE_SPRING_RAW[cache_key] = {
                "ts": time.monotonic(),
                "rows": raw_rows,
                "dep_map": dep_map,
                "rq_item_map": rq_item_map,
                "aduana_stats": aduana_stats,
            }
        finally:
            conn.close()

    if fuente == "aduana":
        for r in raw_rows:
            alm_cod = _clean_str(r[0])
            alm_desc = _clean_str(r[1]) or alm_cod
            sku = _clean_str(r[2])
            desc = _clean_str(r[3])
            unidad = _clean_str(r[4]) or "UND"
            lcod = _clean_str(r[5])
            ldesc = _clean_str(r[6])
            nparte = _clean_str(r[7])
            st_act = round(_to_float(r[8]), 2)
            st_comp = round(_to_float(r[9]), 2)
            f_ing = _fmt_date(r[10])
            dias_ad = max(0, int(_to_float(r[11], 0)))
            costo_u = round(_to_float(r[12]), 2)

            if solo_rep_b and _es_no_repuesto_oc(alm_cod, lcod, ldesc):
                continue
            if alm_f and alm_cod.upper() != alm_f:
                continue
            # Stock global aduana/transito no tiene creador RQ por asesor -> no exponer a JEFE_ZONA
            if es_jefe_zona:
                continue

            almacenes_map[alm_cod] = alm_desc
            ped_info = ped_map.get(sku.upper(), {})
            ped_cnt = int(ped_info.get("pedidos") or 0)
            ped_und = float(ped_info.get("unidades") or 0.0)
            top_cli = ped_info.get("top_cliente", "")
            if solo_ped_b and ped_cnt <= 0:
                continue

            if q_f:
                hay = f"{alm_cod} {alm_desc} {sku} {desc} {nparte} {ldesc} {top_cli}".lower()
                if q_f not in hay:
                    continue

            if dias_ad > 30:
                est_lbl, sem = "EN ADUANA / TRANSITO (>30D)", "vencida"
            elif dias_ad >= 10:
                est_lbl, sem = "EN TRANSITO / DESADUANAJE", "alerta"
            else:
                est_lbl, sem = "INGRESO RECIENTE TRANSITO", "en_plazo"

            area_cons = "IMPORTACIONES (Aduana / Transito)"
            chips_consulta_ocs.setdefault(area_cons, set()).add(f"ALM-{alm_cod}")
            if area_cons_f and area_cons_f not in area_cons.upper():
                continue

            rec = {
                "numero_orden": f"ALM-{alm_cod}",
                "tipo_origen": "IMPORTACION",
                "local_foreign": "F",
                "via_cod": "M",
                "via_desc": "Aduana / Transito",
                "proveedor_cod": alm_cod,
                "proveedor": alm_desc,
                "almacen_cod": alm_cod,
                "almacen": alm_desc,
                "fecha_emision": f_ing,
                "fecha_prometida": f_ing,
                "dias_atraso": dias_ad,
                "estado_cab": "TRANSITO",
                "estado_lbl": est_lbl,
                "semaforo": sem,
                "secuencia": 1,
                "codigo_repuesto": sku,
                "descripcion_repuesto": desc,
                "numero_parte": nparte,
                "linea": ldesc,
                "unidad": unidad,
                "cantidad_pedida": st_act,
                "cantidad_recibida": st_comp,
                "cantidad_pendiente": st_act,
                "nro_oc_doc": f"ALM-{alm_cod}",
                "nro_rq_doc": "",
                "requisicion_ref": "",
                "preparador_oc": "",
                "creador_rq": "",
                "aprobador_rq": "",
                "comprador_dirigido": "",
                "area_solicitante": "IMPORTACION / ADUANA",
                "area_consulta": area_cons,
                "observaciones": f"Stock fisico en {alm_desc}",
                "pedidos_clientes_cnt": ped_cnt,
                "unidades_pedidos_clientes": ped_und,
                "top_cliente_esperando": top_cli,
                "es_completada": False,
            }
            if ver_costos:
                rec["costo_unit_usd"] = costo_u
                rec["valor_pendiente_usd"] = round(costo_u * st_act, 2)
            items.append(rec)
    elif fuente == "requisiciones":
        for r in raw_rows:
            nro_rq = _clean_str(r[0])
            lf = _clean_str(r[1]).upper() or "L"
            via_c = _clean_str(r[2]).upper()
            est_cab = _clean_str(r[3]).upper()
            nro_oc_link = _clean_str(r[4])
            alm_cod = _clean_str(r[5])
            alm_desc = _clean_str(r[6]) or alm_cod
            f_prep = _fmt_date(r[7])
            f_req = _fmt_date(r[8])
            dias_e = max(0, int(_to_float(r[9], 0)))
            depto_c = _clean_str(r[10])
            depto_d = dep_map.get(depto_c, "")
            cc_c = _clean_str(r[11]) or _clean_str(r[12])
            creador_rq = _clean_str(r[13])
            if es_jefe_zona and not coincide_asesor_zona(creador_rq, zf):
                continue
            aprobador_rq = _clean_str(r[14])
            comprador_rq = _clean_str(r[15])
            preparador_oc = _clean_str(r[16])
            obs = re.sub(r"\s+", " ", _clean_str(r[17]))
            sec = int(_to_float(r[18], 1))
            sku = _clean_str(r[19])
            desc = _clean_str(r[20])
            unidad = _clean_str(r[21]) or "UND"
            lcod = _clean_str(r[22])
            ldesc = _clean_str(r[23])
            nparte = _clean_str(r[24])
            ped = round(_to_float(r[25]), 2)
            rec_q = round(_to_float(r[26]), 2)
            pend_q = round(max(0.0, ped - rec_q), 2)
            costo_u = round(_to_float(r[27]), 2)
            f_apr_rq = _fmt_date(r[28]) if len(r) > 28 else ""
            f_oc_gen = _fmt_date(r[29]) if len(r) > 29 else ""
            lf_oc = _clean_str(r[30]).upper() if len(r) > 30 else ""
            via_oc = _clean_str(r[31]).upper() if len(r) > 31 else ""
            est_oc_link = _clean_str(r[32]).upper() if len(r) > 32 else ""
            f_prom_oc = _fmt_date(r[33]) if len(r) > 33 else ""
            clasif_comp = _clean_str(r[34]).upper() if len(r) > 34 else ""
            clasif_desc = _clean_str(r[35]) if len(r) > 35 else ""
            prio_cod = _clean_str(r[36]) if len(r) > 36 else "1"
            unid_neg = _clean_str(r[37]).upper() if len(r) > 37 else ""
            cc_desc = _clean_str(r[38]) if len(r) > 38 else ""
            ca_flag = _clean_str(r[39]).upper() if len(r) > 39 else "C"
            prio_lbl = {"3": "Muy Urgente", "2": "Urgente", "1": "Normal"}.get(prio_cod, "Normal")
            dirigido_a = "Compras" if ca_flag == "C" else "Almacén"
            estado_rq_map = {
                "PR": "En Preparación",
                "RV": "Revisada",
                "RE": "Rechazada",
                "AP": "Aprobada",
                "CO": "Completada",
                "CE": "Cerrada",
                "AN": "Anulada",
                "CA": "Anulada",
            }
            estado_rq_lbl = estado_rq_map.get(est_cab, est_cab or "Activa")

            es_imp_real = (
                clasif_comp == "FOR"
                or nro_oc_link.upper().startswith("FOR")
                or lf_oc == "F"
                or lf == "F"
                or alm_cod.upper() in ("TRANSITO", "ADUANERO", "ALMTEMIMPO")
            )
            tipo_orig_rq = "IMPORTACION" if es_imp_real else "LOCAL"
            lf_eff = "F" if es_imp_real else "L"
            via_eff = via_oc or via_c
            tiene_oc = bool(nro_oc_link)

            dias_apr_a_oc = None
            if f_oc_gen and (f_apr_rq or f_prep):
                try:
                    _d0 = datetime.strptime((f_apr_rq or f_prep)[:10], "%Y-%m-%d").date()
                    _d1 = datetime.strptime(f_oc_gen[:10], "%Y-%m-%d").date()
                    dias_apr_a_oc = max(0, (_d1 - _d0).days)
                except Exception:
                    dias_apr_a_oc = None

            area_sol = _clasificar_area_rq_oc(
                depto_c,
                depto_d,
                cc_c,
                obs,
                alm_cod,
                preparador_oc=preparador_oc,
                creador_rq=creador_rq,
                aprobador_rq=aprobador_rq,
                comprador_rq=comprador_rq,
                linea_cod=lcod,
                item_desc=desc,
            )
            if area_f and area_sol != area_f:
                continue
            if solo_rep_b and _es_no_repuesto_oc(alm_cod, lcod, ldesc):
                continue
            if alm_cod:
                almacenes_map[alm_cod] = alm_desc

            ped_info = ped_map.get(sku.upper(), {}) if sku else {}
            ped_cnt = int(ped_info.get("pedidos") or 0)
            ped_und = float(ped_info.get("unidades") or 0.0)
            top_cli = ped_info.get("top_cliente", "")
            if solo_ped_b and ped_cnt <= 0:
                continue

            area_cons = _clasificar_area_consulta_oc(
                comprador_rq,
                preparador_oc,
                area_sol,
                tipo_orig_rq,
                aprobador_rq=aprobador_rq,
                creador_rq=creador_rq,
            )
            if q_f:
                hay = (
                    f"RQ-{nro_rq} {nro_oc_link} {tipo_orig_rq} {creador_rq} {aprobador_rq} {comprador_rq} {preparador_oc} "
                    f"{area_sol} {area_cons} {alm_cod} {sku} {desc} {nparte} {ldesc} {obs} {top_cli}"
                ).lower()
                if q_f not in hay:
                    continue

            chips_consulta_ocs.setdefault(area_cons, set()).add(f"RQ-{nro_rq}")
            if area_cons_f and area_cons_f not in area_cons.upper():
                continue

            es_comp = est_cab in ("CO", "CE") or (est_oc_link in ("CO", "CE")) or (ped > 0 and pend_q <= 0 and tiene_oc)
            if est_cab == "CO":
                est_lbl, sem = "Completada", "recibido"
            elif est_cab == "CE":
                est_lbl, sem = "Cerrada", "recibido"
            elif est_cab == "RE":
                est_lbl, sem = "Rechazada", "vencida"
            elif est_cab in ("AN", "CA"):
                est_lbl, sem = "Anulada", "vencida"
            elif est_cab == "AP" and not tiene_oc:
                est_lbl, sem = ("Aprobada · Sin OC" if dias_e <= 3 else "Aprobada · Sin OC (>3d)"), ("alerta" if dias_e <= 3 else "vencida")
            elif est_cab == "AP":
                est_lbl, sem = "Aprobada · Con OC", "en_plazo"
            elif est_cab == "RV":
                est_lbl, sem = "Revisada", "parcial"
            elif est_cab == "PR":
                est_lbl, sem = "En Preparación", "parcial"
            else:
                est_lbl, sem = estado_rq_lbl, "parcial"

            flujo_lbl = "IMPORTACIÓN (FOR)" if es_imp_real else "COMPRA LOCAL"

            rec = {
                "numero_orden": f"RQ-{nro_rq}",
                "tipo_origen": tipo_orig_rq,
                "flujo_lbl": flujo_lbl,
                "estado_rq_lbl": estado_rq_lbl,
                "clasificacion_compras": clasif_comp or ("FOR" if es_imp_real else "LOC"),
                "clasificacion_desc": clasif_desc,
                "prioridad_cod": prio_cod,
                "prioridad_lbl": prio_lbl,
                "unidad_negocio": unid_neg,
                "centro_costo_desc": cc_desc,
                "dirigido_a": dirigido_a,
                "local_foreign": lf_eff,
                "via_cod": via_eff,
                "via_desc": VIA_LABELS.get(via_eff, via_eff or "Otros"),
                "proveedor_cod": comprador_rq or creador_rq,
                "proveedor": comprador_rq or f"Solicita: {creador_rq}",
                "almacen_cod": alm_cod,
                "almacen": alm_desc,
                "fecha_emision": f_prep,
                "fecha_aprobacion": f_apr_rq,
                "fecha_oc": f_oc_gen,
                "dias_apr_a_oc": dias_apr_a_oc,
                "fecha_prometida": f_prom_oc or f_req,
                "dias_atraso": dias_e,
                "estado_cab": est_cab,
                "estado_oc_link": est_oc_link,
                "tiene_oc": tiene_oc,
                "estado_lbl": est_lbl,
                "semaforo": sem,
                "secuencia": sec,
                "codigo_repuesto": sku or "-",
                "descripcion_repuesto": desc,
                "numero_parte": nparte,
                "linea": ldesc,
                "unidad": unidad,
                "cantidad_pedida": ped,
                "cantidad_recibida": rec_q,
                "cantidad_pendiente": 0.0 if es_comp else pend_q,
                "nro_oc_doc": nro_oc_link or "SIN OC",
                "nro_rq_doc": nro_rq,
                "requisicion_ref": nro_rq,
                "preparador_oc": preparador_oc,
                "creador_rq": creador_rq,
                "aprobador_rq": aprobador_rq,
                "comprador_dirigido": comprador_rq,
                "area_solicitante": area_sol,
                "area_consulta": area_cons,
                "observaciones": obs,
                "pedidos_clientes_cnt": ped_cnt,
                "unidades_pedidos_clientes": ped_und,
                "top_cliente_esperando": top_cli,
                "es_completada": es_comp,
            }
            if ver_costos:
                rec["costo_unit_usd"] = costo_u
                rec["valor_pendiente_usd"] = round(costo_u * (ped if es_comp else pend_q), 2)
            items.append(rec)
    else:
        for r in raw_rows:
            nro_oc = _clean_str(r[0])
            lf = _clean_str(r[1]).upper() or "L"
            via_c = _clean_str(r[2]).upper()
            est_cab = _clean_str(r[3]).upper()
            prov_cod = _clean_str(r[4])
            prov_nom = _clean_str(r[5]) or prov_cod
            alm_cod = _clean_str(r[6])
            alm_desc = _clean_str(r[7]) or alm_cod
            f_emi = _fmt_date(r[8])
            f_prom = _fmt_date(r[9])
            dias_at = int(_to_float(r[10], 0))
            mon = _clean_str(r[11]) or "EX"
            tc = _to_float(r[12], 3.5) or 3.5
            req_nro_cab = _clean_str(r[13]).strip("/")
            obs = re.sub(r"\s+", " ", _clean_str(r[14]))
            sec = int(_to_float(r[15], 1))
            sku = _clean_str(r[16])
            desc = _clean_str(r[17])
            unidad = _clean_str(r[18]) or "UND"
            lcod = _clean_str(r[19])
            ldesc = _clean_str(r[20])
            nparte = _clean_str(r[21])
            ped = round(_to_float(r[22]), 2)
            rec_q = round(_to_float(r[23]), 2)
            pend_q = round(max(0.0, ped - rec_q), 2)
            p_unit_orig = _to_float(r[24])
            p_unit_usd = round(p_unit_orig / tc if mon == "LO" else p_unit_orig, 2)
            est_det = _clean_str(r[25]).upper()
            preparador_oc = _clean_str(r[26])
            creador_rq = _clean_str(r[27])
            aprobador_rq = _clean_str(r[28])
            comprador_rq = _clean_str(r[29])
            depto_c = _clean_str(r[30])
            cc_c = _clean_str(r[31])
            rc_req = _clean_str(r[32])
            est_rq_cod = _clean_str(r[33]).upper() if len(r) > 33 else ""
            f_prep_rq = _fmt_date(r[34]) if len(r) > 34 else ""
            f_apr_rq = _fmt_date(r[35]) if len(r) > 35 else ""
            prio_cod_rq = _clean_str(r[36]) if len(r) > 36 else ""
            unid_neg_rq = _clean_str(r[37]).upper() if len(r) > 37 else ""
            cc_desc_rq = _clean_str(r[38]) if len(r) > 38 else ""
            clasif_desc_rq = _clean_str(r[39]) if len(r) > 39 else ""
            ca_flag_rq = _clean_str(r[40]).upper() if len(r) > 40 else ""
            clasif_comp_rq = _clean_str(r[41]).upper() if len(r) > 41 else ""
            f_apr_oc = _fmt_date(r[42]) if len(r) > 42 else ""
            _est_sp_map = {
                "PR": "En Preparación",
                "RV": "Revisada",
                "RE": "Rechazada",
                "AP": "Aprobada",
                "CO": "Completada",
                "CE": "Cerrada",
                "AN": "Anulada",
                "CA": "Anulada",
            }
            est_oc_lbl = _est_sp_map.get(est_cab, est_cab) if est_cab else ""

            if est_norm == "vencidas" and not (f_prom and dias_at > 0):
                continue
            if est_norm == "parciales" and not (rec_q > 0 and pend_q > 0):
                continue

            req_nro = rc_req or (req_nro_cab.split("/")[0].strip() if req_nro_cab else "")
            if "/" in req_nro_cab and rq_item_map:
                tokens = sorted({t.strip() for t in req_nro_cab.split("/") if len(t.strip()) >= 6}, reverse=True)
                for tok in tokens:
                    hit = rq_item_map.get((tok, sku))
                    if hit:
                        req_nro = tok
                        if hit[0]:
                            creador_rq = hit[0]
                        if hit[1]:
                            aprobador_rq = hit[1]
                        if hit[2]:
                            comprador_rq = hit[2]
                        if hit[3]:
                            depto_c = hit[3]
                        if hit[4]:
                            cc_c = hit[4]
                        if len(hit) > 13:
                            if hit[5]:
                                est_rq_cod = hit[5]
                            if hit[6]:
                                f_prep_rq = hit[6]
                            if hit[7]:
                                f_apr_rq = hit[7]
                            if hit[8]:
                                prio_cod_rq = hit[8]
                            if hit[9]:
                                unid_neg_rq = hit[9]
                            if hit[10]:
                                cc_desc_rq = hit[10]
                            if hit[11]:
                                clasif_desc_rq = hit[11]
                            if hit[12]:
                                ca_flag_rq = hit[12]
                            if hit[13]:
                                clasif_comp_rq = hit[13]
                        break

            est_rq_lbl = _est_sp_map.get(est_rq_cod, est_rq_cod) if est_rq_cod else ""
            has_rq_link = bool(req_nro)
            prio_lbl_rq = {"3": "Muy Urgente", "2": "Urgente", "1": "Normal"}.get(prio_cod_rq, "Normal") if (prio_cod_rq or has_rq_link) else ""
            dirigido_a_rq = ("Compras" if ca_flag_rq == "C" else "Almacén") if (ca_flag_rq or has_rq_link) else "Compras"
            f_apr_eff = f_apr_rq or f_apr_oc
            dias_apr_a_oc = None
            if f_emi and (f_apr_rq or f_prep_rq):
                try:
                    _d0 = datetime.strptime((f_apr_rq or f_prep_rq)[:10], "%Y-%m-%d").date()
                    _d1 = datetime.strptime(f_emi[:10], "%Y-%m-%d").date()
                    dias_apr_a_oc = max(0, (_d1 - _d0).days)
                except Exception:
                    dias_apr_a_oc = None

            depto_d = dep_map.get(depto_c, "")
            area_sol = _clasificar_area_rq_oc(
                depto_c,
                depto_d,
                cc_c,
                obs,
                alm_cod,
                preparador_oc=preparador_oc,
                creador_rq=creador_rq,
                aprobador_rq=aprobador_rq,
                comprador_rq=comprador_rq,
                linea_cod=lcod,
                item_desc=desc,
            )

            if es_jefe_zona and not coincide_asesor_zona(creador_rq, zf):
                continue
            if area_f and area_sol != area_f:
                continue
            if solo_rep_b and _es_no_repuesto_oc(alm_cod, lcod, ldesc):
                continue

            if alm_cod:
                almacenes_map[alm_cod] = alm_desc

            ped_info = ped_map.get(sku.upper(), {})
            ped_cnt = int(ped_info.get("pedidos") or 0)
            ped_und = float(ped_info.get("unidades") or 0.0)
            top_cli = ped_info.get("top_cliente", "")
            if solo_ped_b and ped_cnt <= 0:
                continue

            area_cons = _clasificar_area_consulta_oc(
                comprador_rq,
                preparador_oc,
                area_sol,
                "IMPORTACION" if lf == "F" else "LOCAL",
                aprobador_rq=aprobador_rq,
                creador_rq=creador_rq,
            )
            if q_f:
                hay = (
                    f"{nro_oc} {prov_nom} {alm_cod} {alm_desc} {sku} {desc} {nparte} {ldesc} "
                    f"{req_nro} {req_nro_cab} {obs} {top_cli} {preparador_oc} {creador_rq} {aprobador_rq} {comprador_rq} {area_sol} {area_cons}"
                ).lower()
                if q_f not in hay:
                    continue

            chips_consulta_ocs.setdefault(area_cons, set()).add(nro_oc)
            if area_cons_f and area_cons_f not in area_cons.upper():
                continue

            es_comp = (est_cab in ("CO", "CE")) or (est_det in ("CO", "CE")) or (ped > 0 and pend_q <= 0)
            if es_comp:
                est_lbl, sem, dias_eff = "RECIBIDA / COMPLETADA", "recibido", 0
            elif rec_q > 0 and pend_q > 0 and dias_at > 0:
                est_lbl, sem, dias_eff = f"PARCIAL VENCIDA (+{dias_at}D)", "vencida", dias_at
            elif rec_q > 0 and pend_q > 0:
                est_lbl, sem, dias_eff = "RECEPCION PARCIAL", "parcial", dias_at
            elif f_prom and dias_at > 0:
                est_lbl, sem, dias_eff = f"VENCIDA (+{dias_at}D)", "vencida", dias_at
            elif f_prom and dias_at >= -5:
                est_lbl, sem, dias_eff = "POR VENCER (<=5D)", "alerta", dias_at
            else:
                est_lbl, sem, dias_eff = "EN PLAZO", "en_plazo", dias_at

            rec = {
                "numero_orden": nro_oc,
                "tipo_origen": "IMPORTACION" if lf == "F" else "LOCAL",
                "local_foreign": lf,
                "via_cod": via_c,
                "via_desc": VIA_LABELS.get(via_c, via_c or "Otros"),
                "proveedor_cod": prov_cod,
                "proveedor": prov_nom,
                "almacen_cod": alm_cod,
                "almacen": alm_desc,
                "fecha_emision": f_emi,
                "fecha_rq": f_prep_rq,
                "fecha_aprobacion": f_apr_eff,
                "dias_apr_a_oc": dias_apr_a_oc,
                "fecha_prometida": f_prom,
                "dias_atraso": dias_eff,
                "estado_cab": est_cab,
                "estado_oc_lbl": est_oc_lbl,
                "estado_rq_cod": est_rq_cod,
                "estado_rq_lbl": est_rq_lbl,
                "clasificacion_compras": clasif_comp_rq or ("FOR" if lf == "F" else "LOC"),
                "clasificacion_desc": clasif_desc_rq or ("OC Directa (sin RQ)" if not has_rq_link else ""),
                "prioridad_cod": prio_cod_rq or "1",
                "prioridad_lbl": prio_lbl_rq,
                "unidad_negocio": unid_neg_rq,
                "centro_costo_desc": cc_desc_rq,
                "dirigido_a": dirigido_a_rq,
                "estado_lbl": est_lbl,
                "semaforo": sem,
                "secuencia": sec,
                "codigo_repuesto": sku,
                "descripcion_repuesto": desc,
                "numero_parte": nparte,
                "linea": ldesc,
                "unidad": unidad,
                "cantidad_pedida": ped,
                "cantidad_recibida": rec_q,
                "cantidad_pendiente": 0.0 if es_comp else pend_q,
                "nro_oc_doc": nro_oc,
                "nro_rq_doc": req_nro,
                "requisicion_ref": req_nro,
                "requisicion_ref_cab": req_nro_cab,
                "preparador_oc": preparador_oc,
                "creador_rq": creador_rq,
                "aprobador_rq": aprobador_rq,
                "comprador_dirigido": comprador_rq,
                "area_solicitante": area_sol,
                "area_consulta": area_cons,
                "observaciones": obs,
                "pedidos_clientes_cnt": ped_cnt,
                "unidades_pedidos_clientes": ped_und,
                "top_cliente_esperando": top_cli,
                "es_completada": es_comp,
            }
            if ver_costos:
                rec["costo_unit_usd"] = p_unit_usd
                rec["valor_pendiente_usd"] = round(p_unit_usd * (ped if es_comp else pend_q), 2)
            items.append(rec)

    latency_ms = int((time.perf_counter() - t0) * 1000)

    docs_acc = {}
    prov_acc = {}
    skus_unicos = set()
    skus_con_ped = set()
    und_pedidas = 0.0
    und_recibidas = 0.0
    und_pendientes = 0.0
    val_pend_usd = 0.0
    und_esp_clientes = 0.0

    for it in items:
        sk = it["codigo_repuesto"]
        if sk:
            skus_unicos.add(sk)
            if it["pedidos_clientes_cnt"] > 0 and sk not in skus_con_ped:
                skus_con_ped.add(sk)
                und_esp_clientes += float(it["unidades_pedidos_clientes"] or 0.0)

        und_pedidas += it["cantidad_pedida"]
        und_recibidas += it["cantidad_recibida"]
        und_pendientes += it["cantidad_pendiente"]
        if ver_costos:
            val_pend_usd += float(it.get("valor_pendiente_usd") or 0.0)

        oc_k = it["numero_orden"]
        if oc_k not in docs_acc:
            docs_acc[oc_k] = {
                "numero_orden": oc_k,
                "tipo_origen": it["tipo_origen"],
                "flujo_lbl": it.get("flujo_lbl") or ("IMPORTACIÓN (FOR)" if it["tipo_origen"] == "IMPORTACION" else "COMPRA LOCAL"),
                "via_desc": it["via_desc"],
                "proveedor": it["proveedor"],
                "almacen_cod": it["almacen_cod"],
                "almacen": it["almacen"],
                "fecha_emision": it["fecha_emision"],
                "fecha_aprobacion": it.get("fecha_aprobacion", ""),
                "fecha_oc": it.get("fecha_oc", ""),
                "dias_apr_a_oc": it.get("dias_apr_a_oc"),
                "fecha_prometida": it["fecha_prometida"],
                "dias_atraso": it["dias_atraso"],
                "estado_cab": it["estado_cab"],
                "estado_oc_lbl": it.get("estado_oc_lbl", ""),
                "estado_rq_cod": it.get("estado_rq_cod", ""),
                "estado_rq_lbl": it.get("estado_rq_lbl", ""),
                "clasificacion_compras": it.get("clasificacion_compras", ""),
                "clasificacion_desc": it.get("clasificacion_desc", ""),
                "prioridad_cod": it.get("prioridad_cod", "1"),
                "prioridad_lbl": it.get("prioridad_lbl", ""),
                "unidad_negocio": it.get("unidad_negocio", ""),
                "centro_costo_desc": it.get("centro_costo_desc", ""),
                "dirigido_a": it.get("dirigido_a", ""),
                "estado_oc_link": it.get("estado_oc_link", ""),
                "tiene_oc": bool(it.get("tiene_oc", bool(it.get("nro_oc_doc") and it.get("nro_oc_doc") != "SIN OC"))),
                "estado_lbl": it["estado_lbl"],
                "semaforo": it["semaforo"],
                "es_completada": it["es_completada"],
                "nro_oc_doc": it.get("nro_oc_doc", it["numero_orden"]),
                "nro_rq_doc": it.get("requisicion_ref_cab") or it.get("nro_rq_doc", ""),
                "requisicion_ref": it.get("requisicion_ref_cab") or it["requisicion_ref"],
                "preparador_oc": it.get("preparador_oc", ""),
                "creador_rq": it.get("creador_rq", ""),
                "aprobador_rq": it.get("aprobador_rq", ""),
                "comprador_dirigido": it.get("comprador_dirigido", ""),
                "area_solicitante": it.get("area_solicitante", ""),
                "area_consulta": it.get("area_consulta", ""),
                "observaciones": it["observaciones"],
                "skus_set": set(),
                "lineas": 0,
                "cantidad_pedida": 0.0,
                "cantidad_recibida": 0.0,
                "cantidad_pendiente": 0.0,
                "pedidos_clientes_lineas": 0,
                "valor_usd": 0.0,
            }
        d_o = docs_acc[oc_k]
        if sk:
            d_o["skus_set"].add(sk)
        d_o["lineas"] += 1
        d_o["cantidad_pedida"] += it["cantidad_pedida"]
        d_o["cantidad_recibida"] += it["cantidad_recibida"]
        d_o["cantidad_pendiente"] += it["cantidad_pendiente"]
        if it["pedidos_clientes_cnt"] > 0:
            d_o["pedidos_clientes_lineas"] += 1
        if ver_costos:
            d_o["valor_usd"] += float(it.get("valor_pendiente_usd") or 0.0)
        if it["semaforo"] == "vencida":
            d_o["semaforo"] = "vencida"
            d_o["estado_lbl"] = it["estado_lbl"]
            d_o["dias_atraso"] = max(d_o["dias_atraso"], it["dias_atraso"])

        pk = it["proveedor"]
        if pk not in prov_acc:
            prov_acc[pk] = {
                "proveedor": pk,
                "tipo_origen": it["tipo_origen"],
                "ocs_set": set(),
                "ocs_venc_set": set(),
                "skus_set": set(),
                "lineas": 0,
                "cantidad_pedida": 0.0,
                "cantidad_recibida": 0.0,
                "cantidad_pendiente": 0.0,
                "valor_usd": 0.0,
            }
        p_o = prov_acc[pk]
        p_o["ocs_set"].add(oc_k)
        if it["semaforo"] == "vencida":
            p_o["ocs_venc_set"].add(oc_k)
        if sk:
            p_o["skus_set"].add(sk)
        p_o["lineas"] += 1
        p_o["cantidad_pedida"] += it["cantidad_pedida"]
        p_o["cantidad_recibida"] += it["cantidad_recibida"]
        p_o["cantidad_pendiente"] += it["cantidad_pendiente"]
        if ver_costos:
            p_o["valor_usd"] += float(it.get("valor_pendiente_usd") or 0.0)

    ordenes = []
    ocs_vencidas = 0
    ocs_parciales = 0
    for d_o in docs_acc.values():
        sk_s = d_o.pop("skus_set")
        val_d = round(d_o.pop("valor_usd"), 2)
        d_o["skus_unicos"] = len(sk_s)
        d_o["cantidad_pedida"] = round(d_o["cantidad_pedida"], 2)
        d_o["cantidad_recibida"] = round(d_o["cantidad_recibida"], 2)
        d_o["cantidad_pendiente"] = round(d_o["cantidad_pendiente"], 2)
        d_o["avance_pct"] = round((d_o["cantidad_recibida"] / d_o["cantidad_pedida"]) * 100.0, 1) if d_o["cantidad_pedida"] > 0 else 0.0
        if ver_costos:
            d_o["valor_usd"] = val_d
        if d_o["semaforo"] == "vencida":
            ocs_vencidas += 1
        if d_o["cantidad_recibida"] > 0 and d_o["cantidad_pendiente"] > 0:
            ocs_parciales += 1
        ordenes.append(d_o)

    proveedores = []
    for p_o in prov_acc.values():
        pr_rec = {
            "proveedor": p_o["proveedor"],
            "tipo_origen": p_o["tipo_origen"],
            "ocs_cnt": len(p_o["ocs_set"]),
            "ocs_vencidas": len(p_o["ocs_venc_set"]),
            "skus_unicos": len(p_o["skus_set"]),
            "lineas": p_o["lineas"],
            "cantidad_pedida": round(p_o["cantidad_pedida"], 2),
            "cantidad_recibida": round(p_o["cantidad_recibida"], 2),
            "cantidad_pendiente": round(p_o["cantidad_pendiente"], 2),
        }
        if ver_costos:
            pr_rec["valor_usd"] = round(p_o["valor_usd"], 2)
        proveedores.append(pr_rec)
    proveedores.sort(key=lambda x: (-x.get("valor_usd", x["cantidad_pendiente"]), -x["ocs_cnt"]))

    docs_imp = sum(1 for d_o in ordenes if d_o["tipo_origen"] == "IMPORTACION")
    docs_loc = sum(1 for d_o in ordenes if d_o["tipo_origen"] != "IMPORTACION")
    rq_con_oc = sum(1 for d_o in ordenes if d_o.get("tiene_oc"))
    rq_sin_oc = sum(1 for d_o in ordenes if (not d_o.get("tiene_oc") and d_o.get("estado_cab") == "AP"))
    rq_pend_apr = sum(1 for d_o in ordenes if (not d_o.get("tiene_oc") and d_o.get("estado_cab") in ("RV", "PR")))

    kpis = {
        "total_ocs": len(ordenes),
        "docs_importacion": docs_imp,
        "docs_local": docs_loc,
        "rq_con_oc": rq_con_oc,
        "rq_sin_oc": rq_sin_oc,
        "rq_pend_apr": rq_pend_apr,
        "total_lineas": len(items),
        "skus_unicos": len(skus_unicos),
        "unidades_pedidas": round(und_pedidas, 2),
        "unidades_recibidas": round(und_recibidas, 2),
        "unidades_pendientes": round(und_pendientes, 2),
        "ocs_vencidas": ocs_vencidas,
        "ocs_parciales": ocs_parciales,
        "skus_con_pedidos": len(skus_con_ped),
        "unidades_esperadas_clientes": round(und_esp_clientes, 2),
        "stock_aduana_skus": aduana_stats["skus"],
        "stock_aduana_und": aduana_stats["unidades"],
    }
    if ver_costos:
        kpis["valor_pendiente_usd"] = round(val_pend_usd, 2)

    resumen_consulta = [
        {"area_consulta": k, "ocs": len(v)}
        for k, v in sorted(chips_consulta_ocs.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    ]
    items_out = items[:limite_items] if (limite_items and limite_items > 0) else items

    return {
        "ok": True,
        "latency_ms": latency_ms,
        "cache_hit": cache_hit,
        "estado_filtro": est_norm,
        "ver_costos": ver_costos,
        "kpis": kpis,
        "resumen_consulta": resumen_consulta,
        "ordenes": ordenes,
        "proveedores": proveedores,
        "filtros": {
            "almacenes": [{"codigo": k, "descripcion": v} for k, v in sorted(almacenes_map.items())],
        },
        "items": items_out,
    }


@router.get("/listado")
def api_listar_ordenes_compra(
    estado: str = Query("pendientes", description="pendientes | vencidas | parciales | historico | aduana | requisiciones | todos"),
    tipo: str = Query("todos", description="todos | importacion | local"),
    via: str = "",
    almacen: str = "",
    area: str = "",
    area_consulta: str = "",
    q: str = "",
    dias_ventana: int = Query(365, ge=7, le=1825),
    solo_repuestos: int = Query(1, ge=0, le=1),
    solo_con_pedidos: int = Query(0, ge=0, le=1),
    forzar: int = Query(0, ge=0, le=1),
    scope: DataScope = Depends(get_data_scope),
):
    try:
        return _consultar_ordenes_compra_spring(
            estado=estado,
            tipo=tipo,
            via=via,
            almacen=almacen,
            area=area,
            area_consulta=area_consulta,
            q=q,
            dias_ventana=dias_ventana,
            solo_repuestos=bool(solo_repuestos),
            solo_con_pedidos=bool(solo_con_pedidos),
            ver_costos=bool(getattr(scope, "ver_costos", False)),
            forzar=bool(forzar),
            limite_items=2500,
            zona_filtro=_zona_jefe_oc(scope),
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"No se pudo consultar Ordenes de Compra en Spring ERP: {exc}",
        )


@router.get("/orden/{numero_orden}")
def api_detalle_orden_compra(
    numero_orden: str,
    scope: DataScope = Depends(get_data_scope),
):
    """Ficha completa de una Orden de Compra o Requisicion (RQ-xxxx) con stock actual en destino y pedidos esperando."""
    nro = _clean_str(numero_orden)
    if not nro or not re.fullmatch(r"[A-Za-z0-9\-_]{1,25}", nro):
        raise HTTPException(status_code=400, detail="Numero de orden invalido")

    es_rq = nro.upper().startswith("RQ-")
    doc_key = nro[3:].strip() if es_rq else nro.strip()
    if not re.fullmatch(r"[A-Za-z0-9]{1,15}", doc_key):
        raise HTTPException(status_code=400, detail="Codigo de documento invalido")

    ver_costos = bool(getattr(scope, "ver_costos", False))
    zona_jefe = _zona_jefe_oc(scope)
    conn = open_spring_connection()
    try:
        cur = conn.cursor()
        dep_map = _obtener_dep_map(cur)
        rq_item_map = {}

        if es_rq:
            cur.execute(
                f"""
                SELECT TOP 1
                    LTRIM(RTRIM(rc.RequisicionNumero)) AS NroRQ,
                    LTRIM(RTRIM(ISNULL(rc.LocalForeignFlag, 'L'))) AS LF,
                    LTRIM(RTRIM(ISNULL(rc.ViaTransporte, ''))) AS Via,
                    LTRIM(RTRIM(ISNULL(rc.Estado, ''))) AS Estado,
                    LTRIM(RTRIM(ISNULL(rc.NumeroOrden, ''))) AS NroOC,
                    LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, ''))) AS AlmCod,
                    LTRIM(RTRIM(ISNULL(a.DescripcionLocal, rc.AlmacenCodigo))) AS AlmDesc,
                    rc.FechaPreparacion,
                    rc.FechaRequerida,
                    LTRIM(RTRIM(ISNULL(rc.Departamento, ''))) AS DeptoCod,
                    LTRIM(RTRIM(ISNULL(rc.CentroCosto, ''))) AS CC,
                    LTRIM(RTRIM(ISNULL(p_prep.NombreCompleto, rc.UltimoUsuario))) AS CreadorRQ,
                    LTRIM(RTRIM(ISNULL(p_apr.NombreCompleto, ''))) AS AprobadorRQ,
                    LTRIM(RTRIM(ISNULL(p_comp.NombreCompleto, ''))) AS CompradorRQ,
                    LTRIM(RTRIM(ISNULL(p_oc.NombreCompleto, oc.UltimoUsuario))) AS PreparadorOC,
                    LTRIM(RTRIM(ISNULL(rc.Comentarios, ''))) AS Obs
                FROM WH_Requisiciones rc WITH (NOLOCK)
                LEFT JOIN WH_AlmacenMast a WITH (NOLOCK) ON a.AlmacenCodigo = rc.AlmacenCodigo
                LEFT JOIN PersonaMast p_prep WITH (NOLOCK) ON p_prep.Persona = rc.PreparadaPor
                LEFT JOIN PersonaMast p_apr WITH (NOLOCK) ON p_apr.Persona = rc.AprobadaPor
                LEFT JOIN PersonaMast p_comp WITH (NOLOCK) ON p_comp.Persona = rc.Comprador
                LEFT JOIN WH_OrdenCompra oc WITH (NOLOCK)
                    ON oc.CompaniaSocio = rc.CompaniaSocio AND oc.NumeroOrden = rc.NumeroOrden
                LEFT JOIN PersonaMast p_oc WITH (NOLOCK) ON p_oc.Persona = oc.PreparadaPor
                WHERE rc.CompaniaSocio IN ('00000000', '00000100', '00000200', '00000400')
                  AND rc.RequisicionNumero = '{doc_key}'
                """
            )
            cab_rq = cur.fetchone()
            if not cab_rq:
                raise HTTPException(status_code=404, detail=f"Requisicion RQ-{doc_key} no encontrada en Spring ERP")

            alm_cod = _clean_str(cab_rq[5])
            alm_sql = f"'{alm_cod}'" if re.fullmatch(r"[A-Z0-9_]{1,15}", alm_cod.upper()) else "''"
            lf = _clean_str(cab_rq[1]).upper() or "L"
            via_c = _clean_str(cab_rq[2]).upper()
            mon, tc = "EX", 1.0
            creador_rq = _clean_str(cab_rq[11])
            if zona_jefe and not coincide_asesor_zona(creador_rq, zona_jefe):
                raise HTTPException(status_code=403, detail="Requisicion fuera del alcance de tus asesores de zona")
            aprobador_rq = _clean_str(cab_rq[12])
            comprador_rq = _clean_str(cab_rq[13])
            preparador_oc = _clean_str(cab_rq[14])
            depto_c = _clean_str(cab_rq[9])
            obs_cab = re.sub(r"\s+", " ", _clean_str(cab_rq[15]))
            area_sol_cab = _clasificar_area_rq_oc(
                depto_c, dep_map.get(depto_c, ""), _clean_str(cab_rq[10]), obs_cab, alm_cod,
                preparador_oc=preparador_oc, creador_rq=creador_rq, aprobador_rq=aprobador_rq, comprador_rq=comprador_rq,
            )
            area_cons_cab = _clasificar_area_consulta_oc(
                comprador_rq, preparador_oc, area_sol_cab, "IMPORTACION" if lf == "F" else "LOCAL", aprobador_rq=aprobador_rq, creador_rq=creador_rq
            )

            cur.execute(
                f"""
                SELECT
                    ISNULL(rd.Secuencia, 1) AS Secuencia,
                    LTRIM(RTRIM(ISNULL(rd.Item, ''))) AS SKU,
                    LTRIM(RTRIM(ISNULL(m.DescripcionLocal, rd.Descripcion))) AS Descripcion,
                    LTRIM(RTRIM(ISNULL(m.UnidadCodigo, rd.UnidadCodigo))) AS Unidad,
                    LTRIM(RTRIM(ISNULL(cl.DescripcionLocal, ISNULL(m.Linea, '')))) AS Linea,
                    LTRIM(RTRIM(ISNULL(m.NumeroDeParte, ''))) AS NroParte,
                    ISNULL(rd.CantidadPedida, 0) AS Pedida,
                    ISNULL(rd.CantidadRecibida, 0) AS Recibida,
                    ISNULL(m.PrecioUnitarioDolares, 0) AS PrecioUnit,
                    rc_f.FechaRequerida,
                    LTRIM(RTRIM(ISNULL(rd.Estado, ''))) AS EstadoDet,
                    ISNULL(st.StockDisp, 0) AS StockDispAlm
                FROM WH_RequisicionDetalle rd WITH (NOLOCK)
                INNER JOIN WH_Requisiciones rc_f WITH (NOLOCK)
                    ON rc_f.CompaniaSocio = rd.CompaniaSocio AND rc_f.RequisicionNumero = rd.RequisicionNumero
                LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = rd.Item
                LEFT JOIN WH_ClaseLinea cl WITH (NOLOCK) ON cl.Linea = m.Linea
                OUTER APPLY (
                    SELECT SUM(CASE WHEN ISNULL(l.StockActual,0)-ISNULL(l.StockComprometido,0)<0 THEN 0 ELSE ISNULL(l.StockActual,0)-ISNULL(l.StockComprometido,0) END) AS StockDisp
                    FROM WH_ItemAlmacenLote l WITH (NOLOCK)
                    WHERE l.Item = rd.Item AND l.AlmacenCodigo = {alm_sql}
                ) st
                WHERE rd.CompaniaSocio IN ('00000000', '00000100', '00000200', '00000400')
                  AND rd.RequisicionNumero = '{doc_key}'
                ORDER BY rd.Secuencia ASC
                """
            )
            raw_lines = cur.fetchall()
            req_nro_cab = doc_key
            cab_dict = {
                "numero_orden": f"RQ-{_clean_str(cab_rq[0])}",
                "tipo_origen": "IMPORTACION" if lf == "F" else "LOCAL",
                "via_desc": VIA_LABELS.get(via_c, via_c or "Otros"),
                "estado": _clean_str(cab_rq[3]),
                "proveedor_cod": comprador_rq or creador_rq,
                "proveedor": comprador_rq or f"Solicita: {creador_rq}",
                "almacen_cod": alm_cod,
                "almacen": _clean_str(cab_rq[6]),
                "fecha_emision": _fmt_date(cab_rq[7]),
                "fecha_prometida": _fmt_date(cab_rq[8]),
                "moneda": "USD",
                "forma_pago": f"OC Vinc.: {_clean_str(cab_rq[4])}" if _clean_str(cab_rq[4]) else "Sin OC",
                "usuario": creador_rq,
                "preparador_oc": preparador_oc,
                "creador_rq": creador_rq,
                "aprobador_rq": aprobador_rq,
                "comprador_dirigido": comprador_rq,
                "area_solicitante": area_sol_cab,
                "area_consulta": area_cons_cab,
                "requisicion_ref": doc_key,
                "observaciones": obs_cab,
            }
        else:
            cur.execute(
                f"""
                SELECT TOP 1
                    LTRIM(RTRIM(oc.NumeroOrden)) AS NroOC,
                    LTRIM(RTRIM(ISNULL(oc.LocalForeignFlag, 'L'))) AS LF,
                    LTRIM(RTRIM(ISNULL(oc.ViaTransporte, ''))) AS Via,
                    LTRIM(RTRIM(ISNULL(oc.Estado, ''))) AS Estado,
                    CAST(oc.Proveedor AS VARCHAR(20)) AS ProvCod,
                    LTRIM(RTRIM(ISNULL(p.NombreCompleto, CAST(oc.Proveedor AS VARCHAR(20))))) AS ProvNombre,
                    LTRIM(RTRIM(ISNULL(oc.AlmacenCodigo, ''))) AS AlmCod,
                    LTRIM(RTRIM(ISNULL(a.DescripcionLocal, oc.AlmacenCodigo))) AS AlmDesc,
                    oc.FechaPreparacion,
                    oc.FechaPrometida,
                    LTRIM(RTRIM(ISNULL(oc.MonedaCodigo, 'EX'))) AS Moneda,
                    ISNULL(oc.TipodeCambio, 3.5) AS TC,
                    ISNULL(oc.MontoTotal, 0) AS MontoTotal,
                    LTRIM(RTRIM(ISNULL(oc.FormadePago, ''))) AS FormaPago,
                    LTRIM(RTRIM(ISNULL(oc.UltimoUsuario, ''))) AS Usuario,
                    LTRIM(RTRIM(ISNULL(oc.RequisicionNumero, ''))) AS ReqNro,
                    LTRIM(RTRIM(ISNULL(oc.Observaciones, ''))) AS Obs,
                    LTRIM(RTRIM(ISNULL(p_oc.NombreCompleto, oc.UltimoUsuario))) AS PreparadorOC,
                    LTRIM(RTRIM(ISNULL(p_rq_prep.NombreCompleto, oc.RequisicionSolicitante))) AS CreadorRQ,
                    LTRIM(RTRIM(ISNULL(p_rq_apr.NombreCompleto, ''))) AS AprobadorRQ,
                    LTRIM(RTRIM(ISNULL(p_rq_comp.NombreCompleto, ''))) AS CompradorRQ,
                    LTRIM(RTRIM(ISNULL(rc.Departamento, ''))) AS DeptoCod,
                    LTRIM(RTRIM(ISNULL(COALESCE(NULLIF(oc.CentroCosto, ''), rc.CentroCosto), ''))) AS CC
                FROM WH_OrdenCompra oc WITH (NOLOCK)
                LEFT JOIN PersonaMast p WITH (NOLOCK) ON p.Persona = oc.Proveedor
                LEFT JOIN PersonaMast p_oc WITH (NOLOCK) ON p_oc.Persona = oc.PreparadaPor
                LEFT JOIN WH_Requisiciones rc WITH (NOLOCK)
                    ON rc.CompaniaSocio = oc.CompaniaSocio
                   AND oc.RequisicionNumero > ''
                   AND rc.RequisicionNumero = LEFT(LTRIM(oc.RequisicionNumero), 10)
                LEFT JOIN PersonaMast p_rq_prep WITH (NOLOCK) ON p_rq_prep.Persona = rc.PreparadaPor
                LEFT JOIN PersonaMast p_rq_apr WITH (NOLOCK) ON p_rq_apr.Persona = rc.AprobadaPor
                LEFT JOIN PersonaMast p_rq_comp WITH (NOLOCK) ON p_rq_comp.Persona = rc.Comprador
                LEFT JOIN WH_AlmacenMast a WITH (NOLOCK) ON a.AlmacenCodigo = oc.AlmacenCodigo
                WHERE oc.CompaniaSocio IN ('00000000', '00000100', '00000200', '00000400')
                  AND oc.NumeroOrden = '{doc_key}'
                """
            )
            cab = cur.fetchone()
            if not cab:
                raise HTTPException(status_code=404, detail=f"Orden de Compra {nro} no encontrada en Spring ERP")

            alm_cod = _clean_str(cab[6])
            alm_sql = f"'{alm_cod}'" if re.fullmatch(r"[A-Z0-9_]{1,15}", alm_cod.upper()) else "''"
            mon = _clean_str(cab[10]) or "EX"
            tc = _to_float(cab[11], 3.5) or 3.5
            lf = _clean_str(cab[1]).upper() or "L"
            via_c = _clean_str(cab[2]).upper()
            req_nro_cab = _clean_str(cab[15]).strip("/")
            obs_cab = re.sub(r"\s+", " ", _clean_str(cab[16]))
            preparador_oc = _clean_str(cab[17])
            creador_rq = _clean_str(cab[18])
            aprobador_rq = _clean_str(cab[19])
            comprador_rq = _clean_str(cab[20])
            depto_c = _clean_str(cab[21])
            area_sol_cab = _clasificar_area_rq_oc(
                depto_c, dep_map.get(depto_c, ""), _clean_str(cab[22]), obs_cab, alm_cod,
                preparador_oc=preparador_oc, creador_rq=creador_rq, aprobador_rq=aprobador_rq, comprador_rq=comprador_rq,
            )
            area_cons_cab = _clasificar_area_consulta_oc(
                comprador_rq, preparador_oc, area_sol_cab, "IMPORTACION" if lf == "F" else "LOCAL", aprobador_rq=aprobador_rq, creador_rq=creador_rq
            )

            if "/" in req_nro_cab:
                rqs_oc = {t.strip() for t in req_nro_cab.split("/") if len(t.strip()) >= 6}
                rq_item_map = _resolver_multi_rq_items_pk(cur, rqs_oc)

            if zona_jefe:
                _ok_z = coincide_asesor_zona(creador_rq, zona_jefe)
                if not _ok_z and rq_item_map:
                    _ok_z = any(coincide_asesor_zona(hit[0], zona_jefe) for hit in rq_item_map.values() if hit)
                if not _ok_z:
                    raise HTTPException(status_code=403, detail="Orden de Compra fuera del alcance de tus asesores de zona")

            cur.execute(
                f"""
                SELECT
                    ISNULL(d.Secuencia, 1) AS Secuencia,
                    LTRIM(RTRIM(ISNULL(d.Item, ''))) AS SKU,
                    LTRIM(RTRIM(ISNULL(m.DescripcionLocal, d.Descripcion))) AS Descripcion,
                    LTRIM(RTRIM(ISNULL(m.UnidadCodigo, d.UnidadCodigo))) AS Unidad,
                    LTRIM(RTRIM(ISNULL(cl.DescripcionLocal, ISNULL(m.Linea, '')))) AS Linea,
                    LTRIM(RTRIM(ISNULL(m.NumeroDeParte, ''))) AS NroParte,
                    ISNULL(d.CantidadPedida, 0) AS Pedida,
                    ISNULL(d.CantidadRecibida, 0) AS Recibida,
                    ISNULL(d.PrecioUnitario, 0) AS PrecioUnit,
                    d.FechaPrometida,
                    LTRIM(RTRIM(ISNULL(d.Estado, ''))) AS EstadoDet,
                    ISNULL(st.StockDisp, 0) AS StockDispAlm
                FROM WH_OrdenCompraDetalle d WITH (NOLOCK)
                LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = d.Item
                LEFT JOIN WH_ClaseLinea cl WITH (NOLOCK) ON cl.Linea = m.Linea
                OUTER APPLY (
                    SELECT SUM(CASE WHEN ISNULL(l.StockActual,0)-ISNULL(l.StockComprometido,0)<0 THEN 0 ELSE ISNULL(l.StockActual,0)-ISNULL(l.StockComprometido,0) END) AS StockDisp
                    FROM WH_ItemAlmacenLote l WITH (NOLOCK)
                    WHERE l.Item = d.Item AND l.AlmacenCodigo = {alm_sql}
                ) st
                WHERE d.CompaniaSocio IN ('00000000', '00000100', '00000200', '00000400')
                  AND d.NumeroOrden = '{doc_key}'
                ORDER BY d.Secuencia ASC
                """
            )
            raw_lines = cur.fetchall()
            cab_dict = {
                "numero_orden": _clean_str(cab[0]),
                "tipo_origen": "IMPORTACION" if lf == "F" else "LOCAL",
                "via_desc": VIA_LABELS.get(via_c, via_c or "Otros"),
                "estado": _clean_str(cab[3]),
                "proveedor_cod": _clean_str(cab[4]),
                "proveedor": _clean_str(cab[5]),
                "almacen_cod": alm_cod,
                "almacen": _clean_str(cab[7]),
                "fecha_emision": _fmt_date(cab[8]),
                "fecha_prometida": _fmt_date(cab[9]),
                "moneda": mon,
                "forma_pago": _clean_str(cab[13]),
                "usuario": _clean_str(cab[14]),
                "preparador_oc": preparador_oc,
                "creador_rq": creador_rq,
                "aprobador_rq": aprobador_rq,
                "comprador_dirigido": comprador_rq,
                "area_solicitante": area_sol_cab,
                "area_consulta": area_cons_cab,
                "requisicion_ref": req_nro_cab,
                "observaciones": obs_cab,
            }
        skus_list = list({_clean_str(lr[1]) for lr in raw_lines if _clean_str(lr[1])})

        # Pedidos de clientes esperando cualquiera de los SKUs de esta OC (desde SQLite)
        pedidos_clientes = []
        ped_por_sku = {}
        if skus_list:
            try:
                skus_up = [s.upper() for s in skus_list]
                ph = ",".join("?" for _ in skus_up)
                with sqlite3.connect(settings.db_cache, timeout=15) as con_sq:
                    tbls = [
                        r[0]
                        for r in con_sq.execute(
                            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'pedidos_20%' ORDER BY name DESC LIMIT 2"
                        ).fetchall()
                    ]
                    seen_ped_keys = set()
                    for tbl in tbls:
                        rows_p = con_sq.execute(
                            f"""
                            SELECT
                                UPPER(TRIM(Codigo_Repuesto)) AS SKU,
                                Nro_Pedido,
                                substr(CAST(Fecha_Pedido AS TEXT), 1, 10) AS Fecha,
                                TRIM(COALESCE(Cliente_Nombre, '')) AS Cliente,
                                TRIM(COALESCE(Almacen, '')) AS AlmPed,
                                (COALESCE(Cantidad_Pedida, 0) - COALESCE(Cantidad_Facturada_Real, 0)) AS PorAtender,
                                TRIM(COALESCE(Estado_Pedido, '')) AS EstPed
                            FROM "{tbl}"
                            WHERE UPPER(TRIM(Codigo_Repuesto)) IN ({ph})
                              AND TRIM(COALESCE(Estado_Pedido, '')) NOT IN ('AN', 'CE', 'CO')
                              AND Estatus_Pedido_Embudo IN ('PENDIENTE_DE_FACTURAR', 'FACTURADO_PARCIAL')
                              AND (COALESCE(Cantidad_Pedida, 0) - COALESCE(Cantidad_Facturada_Real, 0)) > 0
                            ORDER BY Fecha_Pedido ASC
                            LIMIT 150
                            """,
                            tuple(skus_up),
                        ).fetchall()
                        for pr in rows_p:
                            sk_p = _clean_str(pr[0])
                            nro_p = str(pr[1]).strip()
                            pk_u = (nro_p, sk_p)
                            if pk_u in seen_ped_keys:
                                continue
                            seen_ped_keys.add(pk_u)
                            q_p = round(_to_float(pr[5]), 2)
                            ped_por_sku[sk_p] = round(ped_por_sku.get(sk_p, 0.0) + q_p, 2)
                            pedidos_clientes.append({
                                "codigo_repuesto": sk_p,
                                "nro_pedido": nro_p,
                                "fecha": _clean_str(pr[2]),
                                "cliente": _clean_str(pr[3]),
                                "almacen": _clean_str(pr[4]),
                                "por_atender": q_p,
                                "estado": _clean_str(pr[6]),
                            })
            except Exception:
                pass

        lineas = []
        rqs_tokens_sorted = (
            sorted({t.strip() for t in req_nro_cab.split("/") if len(t.strip()) >= 6}, reverse=True)
            if "/" in req_nro_cab
            else []
        )
        for lr in raw_lines:
            sk = _clean_str(lr[1])
            c_ped = round(_to_float(lr[6]), 2)
            c_rec = round(_to_float(lr[7]), 2)
            c_pend = round(max(0.0, c_ped - c_rec), 2)
            pu_orig = _to_float(lr[8])
            pu_usd = round(pu_orig / tc if mon == "LO" else pu_orig, 2)
            rq_linea = req_nro_cab.split("/")[0].strip() if req_nro_cab else ""
            if rqs_tokens_sorted and rq_item_map:
                for tok in rqs_tokens_sorted:
                    if (tok, sk) in rq_item_map:
                        rq_linea = tok
                        break
            it = {
                "secuencia": int(_to_float(lr[0], 1)),
                "codigo_repuesto": sk,
                "descripcion_repuesto": _clean_str(lr[2]),
                "unidad": _clean_str(lr[3]) or "UND",
                "linea": _clean_str(lr[4]),
                "numero_parte": _clean_str(lr[5]),
                "cantidad_pedida": c_ped,
                "cantidad_recibida": c_rec,
                "cantidad_pendiente": c_pend,
                "fecha_prometida": _fmt_date(lr[9]),
                "estado_linea": _clean_str(lr[10]),
                "stock_disp_almacen": round(_to_float(lr[11]), 2),
                "esperado_clientes": ped_por_sku.get(sk, 0.0),
                "requisicion_ref": rq_linea,
            }
            if ver_costos:
                it["precio_unit_usd"] = pu_usd
                it["valor_pendiente_usd"] = round(pu_usd * (c_pend if c_pend > 0 else c_ped), 2)
            lineas.append(it)

        return {
            "ok": True,
            "ver_costos": ver_costos,
            "cabecera": cab_dict,
            "lineas": lineas,
            "pedidos_clientes": pedidos_clientes,
        }
    finally:
        conn.close()


@router.get("/orden/{numero_orden}/pdf")
def api_pdf_orden_compra(
    numero_orden: str,
    download: int = Query(0, ge=0, le=1),
    scope: DataScope = Depends(get_data_scope),
):
    """Recrea el documento oficial PDF de una Orden de Compra (OC) o Requisicion (RQ-xxxx) desde Spring ERP."""
    from app_embudo.routers.oc_pdf_builder import generar_pdf_orden_compra

    nro = _clean_str(numero_orden)
    if not nro or not re.fullmatch(r"[A-Za-z0-9\-_]{1,25}", nro):
        raise HTTPException(status_code=400, detail="Numero de documento invalido")

    es_rq = nro.upper().startswith("RQ-")
    doc_key = nro[3:].strip() if es_rq else nro.strip()
    if not re.fullmatch(r"[A-Za-z0-9]{1,15}", doc_key):
        raise HTTPException(status_code=400, detail="Codigo de documento invalido")

    ver_costos = bool(getattr(scope, "ver_costos", False))
    zona_jefe = _zona_jefe_oc(scope)
    conn = open_spring_connection()
    try:
        cur = conn.cursor()
        dep_map = _obtener_dep_map(cur)
        rq_item_map = {}

        if es_rq:
            cur.execute(
                f"""
                SELECT TOP 1
                    LTRIM(RTRIM(rc.CompaniaSocio)) AS CompSocio,
                    LTRIM(RTRIM(rc.RequisicionNumero)) AS NroRQ,
                    LTRIM(RTRIM(ISNULL(rc.LocalForeignFlag, 'L'))) AS LF,
                    LTRIM(RTRIM(ISNULL(rc.ViaTransporte, ''))) AS Via,
                    LTRIM(RTRIM(ISNULL(rc.Estado, ''))) AS Estado,
                    LTRIM(RTRIM(ISNULL(rc.NumeroOrden, ''))) AS NroOC,
                    LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, ''))) AS AlmCod,
                    LTRIM(RTRIM(ISNULL(a.DescripcionLocal, rc.AlmacenCodigo))) AS AlmDesc,
                    rc.FechaPreparacion,
                    rc.FechaRequerida,
                    LTRIM(RTRIM(ISNULL(rc.Departamento, ''))) AS DeptoCod,
                    LTRIM(RTRIM(ISNULL(rc.CentroCosto, ''))) AS CC,
                    LTRIM(RTRIM(ISNULL(p_prep.NombreCompleto, rc.UltimoUsuario))) AS CreadorRQ,
                    LTRIM(RTRIM(ISNULL(p_apr.NombreCompleto, ''))) AS AprobadorRQ,
                    LTRIM(RTRIM(ISNULL(p_comp.NombreCompleto, ''))) AS CompradorRQ,
                    LTRIM(RTRIM(ISNULL(p_oc.NombreCompleto, oc.UltimoUsuario))) AS PreparadorOC,
                    LTRIM(RTRIM(ISNULL(rc.Comentarios, ''))) AS Obs,
                    LTRIM(RTRIM(ISNULL(cm.DescripcionLarga, 'TRACTO CAMIONES USA S.A.C.'))) AS EmpNom,
                    LTRIM(RTRIM(ISNULL(cm.DocumentoFiscal, '20293774308'))) AS EmpRuc,
                    LTRIM(RTRIM(ISNULL(cm.DireccionComun, 'Av. Nicolas Ayllon N° 3904 - 3968 Ate - Lima'))) AS EmpDir,
                    LTRIM(RTRIM(ISNULL(cm.Telefono1, '319-9555'))) AS EmpTel,
                    LTRIM(RTRIM(ISNULL(cm.PaginaWeb, 'www.tracusape.com'))) AS EmpWeb,
                    rc.FechaAprobacion,
                    rc.FechaRevision,
                    LTRIM(RTRIM(ISNULL(p_rev.NombreCompleto, ''))) AS RevisorRQ,
                    LTRIM(RTRIM(ISNULL(cro.DescripcionLocal, ISNULL(rc.Clasificacion, '')))) AS ClasifDesc,
                    LTRIM(RTRIM(ISNULL(rc.ClasificacionCompras, ''))) AS ClasifComp,
                    LTRIM(RTRIM(ISNULL(rc.PrioridadCodigo, '1'))) AS PrioCod,
                    LTRIM(RTRIM(ISNULL(rc.UnidadNegocio, ''))) AS UnidNeg,
                    LTRIM(RTRIM(ISNULL(cc_m.LocalName, ISNULL(rc.DefaultPrime, '')))) AS CCDesc,
                    LTRIM(RTRIM(ISNULL(rc.ComprasAlmacenFlag, 'C'))) AS CAFlag
                FROM WH_Requisiciones rc WITH (NOLOCK)
                LEFT JOIN CompaniaMast cm WITH (NOLOCK) ON cm.CompaniaCodigo = LEFT(rc.CompaniaSocio, 6)
                LEFT JOIN WH_AlmacenMast a WITH (NOLOCK) ON a.AlmacenCodigo = rc.AlmacenCodigo
                LEFT JOIN WH_ClasificacionRequOrden cro WITH (NOLOCK) ON cro.Clasificacion = rc.Clasificacion AND cro.RequisicionOrdenCompraFlag = 'R'
                LEFT JOIN AC_CostCenterMst cc_m WITH (NOLOCK) ON cc_m.CostCenter = COALESCE(NULLIF(rc.DefaultPrime, ''), rc.CentroCosto)
                LEFT JOIN PersonaMast p_prep WITH (NOLOCK) ON p_prep.Persona = rc.PreparadaPor
                LEFT JOIN PersonaMast p_rev WITH (NOLOCK) ON p_rev.Persona = rc.RevisadaPor
                LEFT JOIN PersonaMast p_apr WITH (NOLOCK) ON p_apr.Persona = rc.AprobadaPor
                LEFT JOIN PersonaMast p_comp WITH (NOLOCK) ON p_comp.Persona = rc.Comprador
                LEFT JOIN WH_OrdenCompra oc WITH (NOLOCK)
                    ON oc.CompaniaSocio = rc.CompaniaSocio AND oc.NumeroOrden = rc.NumeroOrden
                LEFT JOIN PersonaMast p_oc WITH (NOLOCK) ON p_oc.Persona = oc.PreparadaPor
                WHERE rc.CompaniaSocio IN ('00000000', '00000100', '00000200', '00000400')
                  AND rc.RequisicionNumero = '{doc_key}'
                """
            )
            cr = cur.fetchone()
            if not cr:
                raise HTTPException(status_code=404, detail=f"Requisicion RQ-{doc_key} no encontrada")

            comp_socio = _clean_str(cr[0]) or "00000000"
            lf = _clean_str(cr[2]).upper() or "L"
            via_c = _clean_str(cr[3]).upper()
            alm_cod = _clean_str(cr[6])
            depto_c = _clean_str(cr[10])
            creador_rq = _clean_str(cr[12])
            if zona_jefe and not coincide_asesor_zona(creador_rq, zona_jefe):
                raise HTTPException(status_code=403, detail="Requisicion fuera del alcance de tus asesores de zona")
            aprobador_rq = _clean_str(cr[13])
            comprador_rq = _clean_str(cr[14])
            preparador_oc = _clean_str(cr[15])
            obs_cab = re.sub(r"\s+", " ", _clean_str(cr[16]))
            area_sol = _clasificar_area_rq_oc(
                depto_c, dep_map.get(depto_c, ""), _clean_str(cr[11]), obs_cab, alm_cod,
                preparador_oc=preparador_oc, creador_rq=creador_rq, aprobador_rq=aprobador_rq, comprador_rq=comprador_rq,
            )
            area_cons = _clasificar_area_consulta_oc(
                comprador_rq, preparador_oc, area_sol, "IMPORTACION" if lf == "F" else "LOCAL", aprobador_rq=aprobador_rq, creador_rq=creador_rq
            )

            cur.execute(
                f"""
                SELECT
                    ISNULL(rd.Secuencia, 1),
                    LTRIM(RTRIM(ISNULL(rd.Item, ''))),
                    LTRIM(RTRIM(ISNULL(m.DescripcionLocal, rd.Descripcion))),
                    LTRIM(RTRIM(ISNULL(m.UnidadCodigo, rd.UnidadCodigo))),
                    LTRIM(RTRIM(ISNULL(m.NumeroDeParte, ''))),
                    ISNULL(rd.CantidadPedida, 0),
                    ISNULL(rd.CantidadRecibida, 0),
                    ISNULL(m.PrecioUnitarioDolares, 0)
                FROM WH_RequisicionDetalle rd WITH (NOLOCK)
                LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = rd.Item
                WHERE rd.CompaniaSocio = '{comp_socio}'
                  AND rd.RequisicionNumero = '{doc_key}'
                ORDER BY rd.Secuencia ASC
                """
            )
            lineas_pdf = []
            for lr in cur.fetchall():
                ped = round(_to_float(lr[5]), 2)
                rec = round(_to_float(lr[6]), 2)
                pu = round(_to_float(lr[7]), 2)
                lineas_pdf.append(
                    {
                        "secuencia": int(_to_float(lr[0], 1)),
                        "codigo_repuesto": _clean_str(lr[1]),
                        "descripcion_repuesto": _clean_str(lr[2]),
                        "unidad": _clean_str(lr[3]) or "UND",
                        "numero_parte": _clean_str(lr[4]),
                        "cantidad_pedida": ped,
                        "cantidad_recibida": rec,
                        "cantidad_pendiente": round(max(0.0, ped - rec), 2),
                        "fecha_prometida": _fmt_date(cr[9]),
                        "requisicion_ref": doc_key,
                        "precio_unit_orig": pu,
                        "subtotal_orig": round(pu * ped, 2),
                    }
                )

            clasif_comp_pdf = _clean_str(cr[26]).upper() if len(cr) > 26 else ""
            prio_cod_pdf = _clean_str(cr[27]) if len(cr) > 27 else "1"
            prio_lbl_pdf = {"3": "Muy Urgente", "2": "Urgente", "1": "Normal"}.get(prio_cod_pdf, "Normal")
            ca_pdf = _clean_str(cr[30]).upper() if len(cr) > 30 else "C"
            oc_vinc_pdf = _clean_str(cr[5])
            es_imp_pdf = clasif_comp_pdf == "FOR" or oc_vinc_pdf.upper().startswith("FOR") or lf == "F"
            comp_fmt = f"{comp_socio[:6]}-{comp_socio[6:8]}" if len(comp_socio) >= 8 else "000000-00"

            doc_data = {
                "es_rq": True,
                "nro_rq_raw": _clean_str(cr[1]),
                "compania_cod": comp_fmt,
                "numero_orden": f"RQ-{_clean_str(cr[1])}",
                "tipo_origen": "IMPORTACION" if es_imp_pdf else "LOCAL",
                "clasificacion_compras": clasif_comp_pdf or ("FOR" if es_imp_pdf else "LOC"),
                "clasificacion_desc": _clean_str(cr[25]) if len(cr) > 25 else "",
                "prioridad_lbl": prio_lbl_pdf,
                "unidad_negocio": _clean_str(cr[28]).upper() if len(cr) > 28 else "LIMA",
                "centro_costo_desc": _clean_str(cr[29]) if len(cr) > 29 else area_sol,
                "dirigido_a": "Compras" if ca_pdf == "C" else "Almacén",
                "via_desc": VIA_LABELS.get(via_c, via_c or "Otros"),
                "estado": _clean_str(cr[4]),
                "oc_vinculada": oc_vinc_pdf,
                "almacen_cod": alm_cod,
                "almacen": _clean_str(cr[7]),
                "fecha_emision": _fmt_date(cr[8]),
                "fecha_prometida": _fmt_date(cr[9]),
                "fecha_aprobacion": _fmt_date(cr[22]) if len(cr) > 22 else "",
                "fecha_revision": _fmt_date(cr[23]) if len(cr) > 23 else "",
                "revisor_rq": _clean_str(cr[24]) if len(cr) > 24 else "",
                "moneda_cod": "EX",
                "tc": 0.0,
                "forma_pago_desc": f"OC Vinc.: {oc_vinc_pdf}" if oc_vinc_pdf else "Requisicion Interna",
                "creador_rq": creador_rq,
                "aprobador_rq": aprobador_rq,
                "comprador_dirigido": comprador_rq,
                "preparador_oc": preparador_oc or comprador_rq,
                "aprobador_oc": aprobador_rq,
                "area_solicitante": area_sol,
                "area_consulta": area_cons,
                "requisicion_ref": doc_key,
                "observaciones": obs_cab,
                "empresa_nombre": _clean_str(cr[17]),
                "empresa_ruc": _clean_str(cr[18]),
                "empresa_direccion": _clean_str(cr[19]),
                "empresa_telefono": _clean_str(cr[20]),
                "empresa_web": _clean_str(cr[21]),
                "lineas": lineas_pdf,
            }
            fname = f"RQ_{_clean_str(cr[1])}.pdf"
        else:
            cur.execute(
                f"""
                SELECT TOP 1
                    LTRIM(RTRIM(oc.CompaniaSocio)) AS CompSocio,
                    LTRIM(RTRIM(oc.NumeroOrden)) AS NroOC,
                    LTRIM(RTRIM(ISNULL(oc.LocalForeignFlag, 'L'))) AS LF,
                    LTRIM(RTRIM(ISNULL(oc.ViaTransporte, ''))) AS Via,
                    LTRIM(RTRIM(ISNULL(oc.Estado, ''))) AS Estado,
                    CAST(oc.Proveedor AS VARCHAR(20)) AS ProvCod,
                    LTRIM(RTRIM(ISNULL(p.NombreCompleto, CAST(oc.Proveedor AS VARCHAR(20))))) AS ProvNombre,
                    LTRIM(RTRIM(ISNULL(COALESCE(NULLIF(p.DocumentoFiscal, ''), p.Documento), ''))) AS ProvRuc,
                    LTRIM(RTRIM(ISNULL(p.Direccion, ''))) AS ProvDir,
                    LTRIM(RTRIM(ISNULL(p.Telefono, ''))) AS ProvTel,
                    LTRIM(RTRIM(ISNULL(p.CorreoElectronico, ''))) AS ProvMail,
                    LTRIM(RTRIM(ISNULL(oc.ProveedorContacto, ''))) AS ProvContacto,
                    LTRIM(RTRIM(ISNULL(oc.AlmacenCodigo, ''))) AS AlmCod,
                    LTRIM(RTRIM(ISNULL(a.DescripcionLocal, oc.AlmacenCodigo))) AS AlmDesc,
                    oc.FechaPreparacion,
                    oc.FechaPrometida,
                    oc.FechaAprobacion,
                    LTRIM(RTRIM(ISNULL(oc.MonedaCodigo, 'EX'))) AS Moneda,
                    ISNULL(oc.TipodeCambio, 3.5) AS TC,
                    LTRIM(RTRIM(ISNULL(oc.FormadePago, ''))) AS FormaPagoCod,
                    LTRIM(RTRIM(ISNULL(fp.Descripcion, ''))) AS FormaPagoDesc,
                    ISNULL(oc.MontoBruto, 0) AS MontoBruto,
                    ISNULL(oc.MontoNoAfecto, 0) AS MontoNoAfecto,
                    ISNULL(oc.MontoIGV, 0) AS MontoIGV,
                    ISNULL(oc.MontoFlete, 0) AS MontoFlete,
                    ISNULL(oc.MontoOtros, 0) AS MontoOtros,
                    ISNULL(oc.MontoTotal, 0) AS MontoTotal,
                    LTRIM(RTRIM(ISNULL(oc.Incoterm, ''))) AS Incoterm,
                    LTRIM(RTRIM(ISNULL(oc.EntregaDireccion1, ''))) AS DirEntrega,
                    LTRIM(RTRIM(ISNULL(oc.RequisicionNumero, ''))) AS ReqNro,
                    LTRIM(RTRIM(ISNULL(oc.Observaciones, ''))) AS Obs,
                    LTRIM(RTRIM(ISNULL(oc.ObservacionesEntrega, ''))) AS ObsEntrega,
                    LTRIM(RTRIM(ISNULL(p_oc.NombreCompleto, oc.UltimoUsuario))) AS PreparadorOC,
                    LTRIM(RTRIM(ISNULL(p_oc_apr.NombreCompleto, ''))) AS AprobadorOC,
                    LTRIM(RTRIM(ISNULL(p_rq_prep.NombreCompleto, oc.RequisicionSolicitante))) AS CreadorRQ,
                    LTRIM(RTRIM(ISNULL(p_rq_apr.NombreCompleto, ''))) AS AprobadorRQ,
                    LTRIM(RTRIM(ISNULL(p_rq_comp.NombreCompleto, ''))) AS CompradorRQ,
                    LTRIM(RTRIM(ISNULL(rc.Departamento, ''))) AS DeptoCod,
                    LTRIM(RTRIM(ISNULL(COALESCE(NULLIF(oc.CentroCosto, ''), rc.CentroCosto), ''))) AS CC,
                    LTRIM(RTRIM(ISNULL(cm.DescripcionLarga, 'TRACTO CAMIONES USA S.A.C.'))) AS EmpNom,
                    LTRIM(RTRIM(ISNULL(cm.DocumentoFiscal, '20293774308'))) AS EmpRuc,
                    LTRIM(RTRIM(ISNULL(cm.DireccionComun, 'Av. Nicolas Ayllon N° 3904 - 3968 Ate - Lima'))) AS EmpDir,
                    LTRIM(RTRIM(ISNULL(cm.Telefono1, '319-9555'))) AS EmpTel,
                    LTRIM(RTRIM(ISNULL(cm.PaginaWeb, 'www.tracusape.com'))) AS EmpWeb
                FROM WH_OrdenCompra oc WITH (NOLOCK)
                LEFT JOIN CompaniaMast cm WITH (NOLOCK) ON cm.CompaniaCodigo = LEFT(oc.CompaniaSocio, 6)
                LEFT JOIN PersonaMast p WITH (NOLOCK) ON p.Persona = oc.Proveedor
                LEFT JOIN PersonaMast p_oc WITH (NOLOCK) ON p_oc.Persona = oc.PreparadaPor
                LEFT JOIN PersonaMast p_oc_apr WITH (NOLOCK) ON p_oc_apr.Persona = oc.AprobadaPor
                LEFT JOIN MA_FormadePago fp WITH (NOLOCK) ON fp.FormadePago = oc.FormadePago
                LEFT JOIN WH_Requisiciones rc WITH (NOLOCK)
                    ON rc.CompaniaSocio = oc.CompaniaSocio
                   AND oc.RequisicionNumero > ''
                   AND rc.RequisicionNumero = LEFT(LTRIM(oc.RequisicionNumero), 10)
                LEFT JOIN PersonaMast p_rq_prep WITH (NOLOCK) ON p_rq_prep.Persona = rc.PreparadaPor
                LEFT JOIN PersonaMast p_rq_apr WITH (NOLOCK) ON p_rq_apr.Persona = rc.AprobadaPor
                LEFT JOIN PersonaMast p_rq_comp WITH (NOLOCK) ON p_rq_comp.Persona = rc.Comprador
                LEFT JOIN WH_AlmacenMast a WITH (NOLOCK) ON a.AlmacenCodigo = oc.AlmacenCodigo
                WHERE oc.CompaniaSocio IN ('00000000', '00000100', '00000200', '00000400')
                  AND oc.NumeroOrden = '{doc_key}'
                """
            )
            cab = cur.fetchone()
            if not cab:
                raise HTTPException(status_code=404, detail=f"Orden de Compra {nro} no encontrada")

            comp_socio = _clean_str(cab[0]) or "00000000"
            nro_oc_clean = _clean_str(cab[1])
            lf = _clean_str(cab[2]).upper() or "L"
            via_c = _clean_str(cab[3]).upper()
            alm_cod = _clean_str(cab[12])
            req_nro_cab = _clean_str(cab[29]).strip("/")
            obs_cab = re.sub(r"\s+", " ", _clean_str(cab[30]))
            preparador_oc = _clean_str(cab[32])
            aprobador_oc = _clean_str(cab[33])
            creador_rq = _clean_str(cab[34])
            aprobador_rq = _clean_str(cab[35])
            comprador_rq = _clean_str(cab[36])
            depto_c = _clean_str(cab[37])
            area_sol = _clasificar_area_rq_oc(
                depto_c, dep_map.get(depto_c, ""), _clean_str(cab[38]), obs_cab, alm_cod,
                preparador_oc=preparador_oc, creador_rq=creador_rq, aprobador_rq=aprobador_rq, comprador_rq=comprador_rq,
            )
            area_cons = _clasificar_area_consulta_oc(
                comprador_rq, preparador_oc, area_sol, "IMPORTACION" if lf == "F" else "LOCAL", aprobador_rq=aprobador_rq, creador_rq=creador_rq
            )

            if "/" in req_nro_cab:
                rqs_oc = {t.strip() for t in req_nro_cab.split("/") if len(t.strip()) >= 6}
                rq_item_map = _resolver_multi_rq_items_pk(cur, rqs_oc)

            if zona_jefe:
                _ok_z = coincide_asesor_zona(creador_rq, zona_jefe)
                if not _ok_z and rq_item_map:
                    _ok_z = any(coincide_asesor_zona(hit[0], zona_jefe) for hit in rq_item_map.values() if hit)
                if not _ok_z:
                    raise HTTPException(status_code=403, detail="Orden de Compra fuera del alcance de tus asesores de zona")

            cur.execute(
                f"""
                SELECT
                    ISNULL(d.Secuencia, 1),
                    LTRIM(RTRIM(ISNULL(d.Item, ''))),
                    LTRIM(RTRIM(ISNULL(m.DescripcionLocal, d.Descripcion))),
                    LTRIM(RTRIM(ISNULL(m.UnidadCodigo, d.UnidadCodigo))),
                    LTRIM(RTRIM(ISNULL(m.NumeroDeParte, ''))),
                    ISNULL(d.CantidadPedida, 0),
                    ISNULL(d.CantidadRecibida, 0),
                    ISNULL(d.PrecioUnitario, 0),
                    ISNULL(d.PrecioXCantidad, 0),
                    d.FechaPrometida
                FROM WH_OrdenCompraDetalle d WITH (NOLOCK)
                LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = d.Item
                WHERE d.CompaniaSocio = '{comp_socio}'
                  AND d.NumeroOrden = '{doc_key}'
                ORDER BY d.Secuencia ASC
                """
            )
            rqs_tokens_sorted = (
                sorted({t.strip() for t in req_nro_cab.split("/") if len(t.strip()) >= 6}, reverse=True)
                if "/" in req_nro_cab
                else []
            )
            lineas_pdf = []
            for lr in cur.fetchall():
                sk = _clean_str(lr[1])
                ped = round(_to_float(lr[5]), 2)
                rec = round(_to_float(lr[6]), 2)
                pu = round(_to_float(lr[7]), 4)
                sub = round(_to_float(lr[8]) or (pu * ped), 2)
                rq_ln = req_nro_cab.split("/")[0].strip() if req_nro_cab else ""
                if rqs_tokens_sorted and rq_item_map:
                    for tok in rqs_tokens_sorted:
                        if (tok, sk) in rq_item_map:
                            rq_ln = tok
                            break
                lineas_pdf.append(
                    {
                        "secuencia": int(_to_float(lr[0], 1)),
                        "codigo_repuesto": sk,
                        "descripcion_repuesto": _clean_str(lr[2]),
                        "unidad": _clean_str(lr[3]) or "UND",
                        "numero_parte": _clean_str(lr[4]),
                        "cantidad_pedida": ped,
                        "cantidad_recibida": rec,
                        "cantidad_pendiente": round(max(0.0, ped - rec), 2),
                        "fecha_prometida": _fmt_date(lr[9]) or _fmt_date(cab[15]),
                        "requisicion_ref": rq_ln,
                        "precio_unit_orig": pu,
                        "subtotal_orig": sub,
                    }
                )

            fp_cod = _clean_str(cab[19])
            fp_desc = _clean_str(cab[20])
            fp_full = f"{fp_cod} — {fp_desc}".strip(" —") if (fp_cod or fp_desc) else "-"

            doc_data = {
                "es_rq": False,
                "numero_orden": nro_oc_clean,
                "tipo_origen": "IMPORTACION" if lf == "F" else "LOCAL",
                "via_desc": VIA_LABELS.get(via_c, via_c or "Otros"),
                "estado": _clean_str(cab[4]),
                "proveedor_cod": _clean_str(cab[5]),
                "proveedor": _clean_str(cab[6]),
                "proveedor_ruc": _clean_str(cab[7]),
                "proveedor_direccion": _clean_str(cab[8]),
                "proveedor_telefono": _clean_str(cab[9]),
                "proveedor_correo": _clean_str(cab[10]),
                "proveedor_contacto": _clean_str(cab[11]),
                "almacen_cod": alm_cod,
                "almacen": _clean_str(cab[13]),
                "fecha_emision": _fmt_date(cab[14]),
                "fecha_prometida": _fmt_date(cab[15]),
                "fecha_aprobacion": _fmt_date(cab[16]),
                "moneda_cod": _clean_str(cab[17]) or "EX",
                "tc": _to_float(cab[18], 0.0),
                "forma_pago": fp_cod,
                "forma_pago_desc": fp_full,
                "monto_bruto": _to_float(cab[21], 0.0),
                "monto_no_afecto": _to_float(cab[22], 0.0),
                "monto_igv": _to_float(cab[23], 0.0),
                "monto_flete": _to_float(cab[24], 0.0),
                "monto_otros": _to_float(cab[25], 0.0),
                "monto_total": _to_float(cab[26], 0.0),
                "incoterm": _clean_str(cab[27]),
                "direccion_entrega": _clean_str(cab[28]),
                "requisicion_ref": req_nro_cab,
                "observaciones": obs_cab,
                "observaciones_entrega": re.sub(r"\s+", " ", _clean_str(cab[31])),
                "preparador_oc": preparador_oc,
                "aprobador_oc": aprobador_oc,
                "creador_rq": creador_rq,
                "aprobador_rq": aprobador_rq,
                "comprador_dirigido": comprador_rq,
                "area_solicitante": area_sol,
                "area_consulta": area_cons,
                "empresa_nombre": _clean_str(cab[39]),
                "empresa_ruc": _clean_str(cab[40]),
                "empresa_direccion": _clean_str(cab[41]),
                "empresa_telefono": _clean_str(cab[42]),
                "empresa_web": _clean_str(cab[43]),
                "lineas": lineas_pdf,
            }
            fname = f"OC_{nro_oc_clean}.pdf"
    finally:
        conn.close()

    pdf_bytes = generar_pdf_orden_compra(doc_data, ver_costos=ver_costos)
    disp = "attachment" if download else "inline"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disp}; filename="{fname}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.get("/exportar-xlsx")
def api_exportar_ordenes_compra_xlsx(
    estado: str = Query("pendientes"),
    tipo: str = Query("todos"),
    via: str = "",
    almacen: str = "",
    area: str = "",
    area_consulta: str = "",
    creador_rq: str = "",
    rq_estado: str = Query("todas"),
    q: str = "",
    dias_ventana: int = Query(365, ge=7, le=1825),
    solo_repuestos: int = Query(1, ge=0, le=1),
    solo_con_pedidos: int = Query(0, ge=0, le=1),
    scope: DataScope = Depends(get_data_scope),
):
    import xlsxwriter
    from xlsxwriter.utility import xl_col_to_name
    from app_embudo.domains.exportaciones.router import (
        _crear_formatos_corporativos,
        _escribir_cabecera_ejecutiva,
    )

    if not scope.exportar:
        raise HTTPException(status_code=403, detail="Sin permiso para exportar reportes")

    est_norm = _clean_str(estado).lower() or "pendientes"
    tipo_norm = _clean_str(tipo).lower() or "todos"
    rq_est_raw = _clean_str(rq_estado)
    rq_est_norm = rq_est_raw.lower() if rq_est_raw.lower() in ("", "todas", "todos", "con_oc", "sin_oc", "pend_apr") else rq_est_raw.upper()
    if rq_est_norm in ("", "todos"):
        rq_est_norm = "todas"
    creador_f = _clean_str(creador_rq).upper()
    es_rq_tab = est_norm == "requisiciones"
    es_adu_tab = est_norm == "aduana"

    ver_costos = bool(getattr(scope, "ver_costos", False))
    try:
        data = _consultar_ordenes_compra_spring(
            estado=estado,
            tipo=tipo,
            via=via,
            almacen=almacen,
            area=area,
            area_consulta=area_consulta,
            q=q,
            dias_ventana=dias_ventana,
            solo_repuestos=bool(solo_repuestos),
            solo_con_pedidos=bool(solo_con_pedidos),
            ver_costos=ver_costos,
            zona_filtro=_zona_jefe_oc(scope),
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Error exportando reporte: {exc}")

    est_sp_map = {
        "PR": "En Preparación",
        "RV": "Revisada",
        "RE": "Rechazada",
        "AP": "Aprobada",
        "CO": "Completada",
        "CE": "Cerrada",
        "AN": "Anulada",
        "CA": "Anulada",
    }

    def _match_filtros_client(row: dict) -> bool:
        if es_adu_tab:
            return True
        if creador_f:
            if _clean_str(row.get("creador_rq")).upper() != creador_f:
                return False
        if rq_est_norm == "todas":
            return True
        tiene_oc = bool(row.get("tiene_oc") or (row.get("nro_oc_doc") and row.get("nro_oc_doc") != "SIN OC"))
        est_c = _clean_str(row.get("estado_cab")).upper()
        est_rq_c = _clean_str(row.get("estado_rq_cod") or est_c).upper()
        tokens_est = {est_c} if es_rq_tab else {est_c, est_rq_c}
        if rq_est_norm == "con_oc":
            return tiene_oc
        if rq_est_norm == "sin_oc":
            return (not tiene_oc) and est_c == "AP"
        if rq_est_norm == "pend_apr":
            return (not tiene_oc) and est_c in ("RV", "PR")
        if rq_est_norm in ("PR", "RV", "RE", "AP", "CO", "CE", "AN"):
            return rq_est_norm in tokens_est
        return True

    items = [it for it in data["items"] if _match_filtros_client(it)]

    # Reconstruir resumen de documentos, proveedores y KPIs exclusivamente sobre las filas filtradas
    docs_acc = {}
    prov_acc = {}
    skus_unicos = set()
    skus_con_ped = set()
    und_pedidas = 0.0
    und_recibidas = 0.0
    und_pendientes = 0.0
    und_esp_clientes = 0.0
    val_pend_usd = 0.0
    docs_imp_set = set()
    docs_loc_set = set()
    rq_con_oc_set = set()
    rq_sin_oc_set = set()
    rq_pend_apr_set = set()

    for it in items:
        sk = _clean_str(it.get("codigo_repuesto"))
        if sk and sk != "-":
            skus_unicos.add(sk)
            if int(it.get("pedidos_clientes_cnt") or 0) > 0 and sk not in skus_con_ped:
                skus_con_ped.add(sk)
                und_esp_clientes += float(it.get("unidades_pedidos_clientes") or 0.0)

        c_ped = float(it.get("cantidad_pedida") or 0.0)
        c_rec = float(it.get("cantidad_recibida") or 0.0)
        c_pend = float(it.get("cantidad_pendiente") or 0.0)
        v_usd = float(it.get("valor_pendiente_usd") or 0.0) if ver_costos else 0.0
        und_pedidas += c_ped
        und_recibidas += c_rec
        und_pendientes += c_pend
        val_pend_usd += v_usd

        oc_k = it["numero_orden"]
        t_orig = it.get("tipo_origen", "LOCAL")
        if t_orig == "IMPORTACION":
            docs_imp_set.add(oc_k)
        else:
            docs_loc_set.add(oc_k)

        tiene_oc = bool(it.get("tiene_oc") or (it.get("nro_oc_doc") and it.get("nro_oc_doc") != "SIN OC"))
        est_c = _clean_str(it.get("estado_cab")).upper()
        if tiene_oc:
            rq_con_oc_set.add(oc_k)
        elif est_c == "AP":
            rq_sin_oc_set.add(oc_k)
        elif est_c in ("PR", "RV"):
            rq_pend_apr_set.add(oc_k)

        if oc_k not in docs_acc:
            est_oc_txt = (
                est_sp_map.get(_clean_str(it.get("estado_oc_link")).upper(), _clean_str(it.get("estado_oc_link")).upper())
                if es_rq_tab
                else (_clean_str(it.get("estado_oc_lbl")) or est_sp_map.get(est_c, est_c))
            )
            est_rq_txt = _clean_str(it.get("estado_rq_lbl")) or (est_sp_map.get(est_c, est_c) if es_rq_tab else "")
            docs_acc[oc_k] = {
                "numero_orden": oc_k,
                "nro_oc_doc": it.get("nro_oc_doc", oc_k),
                "nro_rq_doc": it.get("requisicion_ref_cab") or it.get("nro_rq_doc", ""),
                "tipo_origen": t_orig,
                "flujo_lbl": it.get("flujo_lbl") or ("IMPORTACIÓN (FOR)" if t_orig == "IMPORTACION" else "COMPRA LOCAL"),
                "via_desc": it.get("via_desc", ""),
                "estado_oc_lbl": est_oc_txt or ("SIN OC" if es_rq_tab and not tiene_oc else "-"),
                "estado_rq_lbl": est_rq_txt or "-",
                "estado_lbl": it.get("estado_lbl", ""),
                "semaforo": it.get("semaforo", "en_plazo"),
                "prioridad_lbl": it.get("prioridad_lbl", ""),
                "clasificacion_desc": it.get("clasificacion_desc", ""),
                "unidad_negocio": it.get("unidad_negocio", ""),
                "centro_costo_desc": it.get("centro_costo_desc", ""),
                "dirigido_a": it.get("dirigido_a", ""),
                "area_solicitante": it.get("area_solicitante", ""),
                "area_consulta": it.get("area_consulta", ""),
                "proveedor": it.get("proveedor", ""),
                "almacen_cod": it.get("almacen_cod", ""),
                "almacen": it.get("almacen", ""),
                "fecha_emision": it.get("fecha_emision", ""),
                "fecha_aprobacion": it.get("fecha_aprobacion", ""),
                "fecha_oc": it.get("fecha_oc", ""),
                "fecha_prometida": it.get("fecha_prometida", ""),
                "dias_apr_a_oc": it.get("dias_apr_a_oc"),
                "dias_atraso": int(it.get("dias_atraso") or 0),
                "preparador_oc": it.get("preparador_oc", ""),
                "creador_rq": it.get("creador_rq", ""),
                "aprobador_rq": it.get("aprobador_rq", ""),
                "comprador_dirigido": it.get("comprador_dirigido", ""),
                "observaciones": it.get("observaciones", ""),
                "skus_set": set(),
                "lineas": 0,
                "cantidad_pedida": 0.0,
                "cantidad_recibida": 0.0,
                "cantidad_pendiente": 0.0,
                "valor_usd": 0.0,
            }
        d_o = docs_acc[oc_k]
        if sk and sk != "-":
            d_o["skus_set"].add(sk)
        d_o["lineas"] += 1
        d_o["cantidad_pedida"] += c_ped
        d_o["cantidad_recibida"] += c_rec
        d_o["cantidad_pendiente"] += c_pend
        d_o["valor_usd"] += v_usd
        if it.get("semaforo") == "vencida":
            d_o["semaforo"] = "vencida"
            d_o["estado_lbl"] = it.get("estado_lbl", d_o["estado_lbl"])
            d_o["dias_atraso"] = max(d_o["dias_atraso"], int(it.get("dias_atraso") or 0))

        pk = it.get("proveedor") or "SIN ASIGNAR"
        if pk not in prov_acc:
            prov_acc[pk] = {
                "proveedor": pk,
                "tipo_origen": t_orig,
                "docs_imp": set(),
                "docs_loc": set(),
                "ocs_set": set(),
                "ocs_venc_set": set(),
                "skus_set": set(),
                "lineas": 0,
                "cantidad_pedida": 0.0,
                "cantidad_recibida": 0.0,
                "cantidad_pendiente": 0.0,
                "valor_usd": 0.0,
            }
        p_o = prov_acc[pk]
        p_o["ocs_set"].add(oc_k)
        if t_orig == "IMPORTACION":
            p_o["docs_imp"].add(oc_k)
        else:
            p_o["docs_loc"].add(oc_k)
        if it.get("semaforo") == "vencida":
            p_o["ocs_venc_set"].add(oc_k)
        if sk and sk != "-":
            p_o["skus_set"].add(sk)
        p_o["lineas"] += 1
        p_o["cantidad_pedida"] += c_ped
        p_o["cantidad_recibida"] += c_rec
        p_o["cantidad_pendiente"] += c_pend
        p_o["valor_usd"] += v_usd

    ordenes = []
    ocs_vencidas = 0
    for d in docs_acc.values():
        if d["semaforo"] == "vencida":
            ocs_vencidas += 1
        ped_d = round(d["cantidad_pedida"], 2)
        rec_d = round(d["cantidad_recibida"], 2)
        pend_d = round(d["cantidad_pendiente"], 2)
        av_pct = (rec_d / ped_d) if ped_d > 0 else (1.0 if pend_d <= 0 else 0.0)
        d["skus_unicos"] = len(d.pop("skus_set"))
        d["cantidad_pedida"] = ped_d
        d["cantidad_recibida"] = rec_d
        d["cantidad_pendiente"] = pend_d
        d["avance_pct"] = round(min(1.0, max(0.0, av_pct)), 4)
        d["valor_usd"] = round(d["valor_usd"], 2)
        ordenes.append(d)
    ordenes.sort(key=lambda x: (0 if x["semaforo"] == "vencida" else 1, x["fecha_emision"] or ""), reverse=False)
    ordenes.sort(key=lambda x: x["fecha_emision"] or "", reverse=True)
    ordenes.sort(key=lambda x: 0 if x["semaforo"] == "vencida" else 1)

    provs = []
    for p in prov_acc.values():
        provs.append({
            "proveedor": p["proveedor"],
            "tipo_origen": "MIXTO" if (p["docs_imp"] and p["docs_loc"]) else p["tipo_origen"],
            "docs_imp": len(p["docs_imp"]),
            "docs_loc": len(p["docs_loc"]),
            "ocs_cnt": len(p["ocs_set"]),
            "ocs_vencidas": len(p["ocs_venc_set"]),
            "skus_unicos": len(p["skus_set"]),
            "lineas": p["lineas"],
            "cantidad_pedida": round(p["cantidad_pedida"], 2),
            "cantidad_recibida": round(p["cantidad_recibida"], 2),
            "cantidad_pendiente": round(p["cantidad_pendiente"], 2),
            "valor_usd": round(p["valor_usd"], 2),
        })
    provs.sort(key=lambda x: (x["valor_usd"] if ver_costos else x["cantidad_pendiente"], x["ocs_cnt"]), reverse=True)

    # Construir resumen de filtros aplicados
    rq_est_labels = {
        "todas": "TODOS",
        "sin_oc": "APROB. SIN OC",
        "con_oc": "CON OC GENERADA",
        "pend_apr": "PEND. APROBACIÓN",
        "PR": "EN PREPARACIÓN",
        "RV": "REVISADA",
        "RE": "RECHAZADA",
        "AP": "APROBADA",
        "CO": "COMPLETADA",
        "CE": "CERRADA",
        "AN": "ANULADA",
    }
    vista_lbl = "REQUISICIONES (RQ → OC)" if es_rq_tab else ("TRÁNSITO / ADUANA" if es_adu_tab else est_norm.upper())
    flujo_meta = "IMPORTACIÓN (FOR)" if tipo_norm == "importacion" else ("COMPRA LOCAL · REPOS." if tipo_norm == "local" else "TODOS")
    filtro_partes = [f"Vista: {vista_lbl}", f"Flujo: {flujo_meta}"]
    if rq_est_norm != "todas":
        filtro_partes.append(f"Status: {rq_est_labels.get(rq_est_norm, rq_est_norm)}")
    if creador_f:
        filtro_partes.append(f"Creador RQ: {creador_f}")
    if _clean_str(area):
        filtro_partes.append(f"Solicita: {_clean_str(area).upper()}")
    if _clean_str(area_consulta):
        filtro_partes.append(f"Consultar a: {_clean_str(area_consulta).upper()}")
    if _clean_str(via):
        filtro_partes.append(f"Vía: {VIA_LABELS.get(_clean_str(via).upper(), _clean_str(via).upper())}")
    if _clean_str(almacen):
        filtro_partes.append(f"Almacén: {_clean_str(almacen).upper()}")
    if _clean_str(q):
        filtro_partes.append(f'Buscar: "{_clean_str(q)}"')
    if int(solo_con_pedidos):
        filtro_partes.append("Con Clientes Esperando: SÍ")
    if not int(solo_repuestos):
        filtro_partes.append("Incluye No-Repuestos")
    filtro_partes.append(f"Ventana: {dias_ventana}d")
    filtro_partes.append(f"Emitido: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    meta_txt = "   •   ".join(filtro_partes)

    if es_rq_tab:
        titulo_banner = "Reporte de Requisiciones (RQ → OC) y Trazabilidad"
        kpi_partes = [
            f"Requisiciones (RQ): {len(ordenes):,}",
            f"IMP (FOR): {len(docs_imp_set):,}",
            f"Local: {len(docs_loc_set):,}",
            f"Con OC: {len(rq_con_oc_set):,}",
            f"Aprob. sin OC: {len(rq_sin_oc_set):,}",
            f"Pend. Aprob.: {len(rq_pend_apr_set):,}",
            f"SKUs: {len(skus_unicos):,}",
            f"Líneas: {len(items):,}",
            f"Und. Pend.: {und_pendientes:,.2f}",
        ]
        if ver_costos:
            kpi_partes.append(f"Valor Ref. USD: ${val_pend_usd:,.2f}")
        kpi_txt = "RESUMEN REQUISICIONES (RQ → OC)   |   " + "   |   ".join(kpi_partes)
    elif es_adu_tab:
        titulo_banner = "Reporte de Stock en Tránsito y Aduana"
        kpi_partes = [
            f"Almacenes: {len(ordenes):,}",
            f"SKUs: {len(skus_unicos):,}",
            f"Líneas: {len(items):,}",
            f"Und. Tránsito: {und_pedientes:,.2f}",
            f"SKUs con Clientes Esp.: {len(skus_con_ped):,}",
        ]
        if ver_costos:
            kpi_partes.append(f"Valor USD: ${val_pend_usd:,.2f}")
        kpi_txt = "RESUMEN TRÁNSITO / ADUANA   |   " + "   |   ".join(kpi_partes)
    else:
        titulo_banner = "Reporte de Requisiciones, Órdenes de Compra e Importaciones"
        kpi_partes = [
            f"Docs (OC/RQ): {len(ordenes):,}",
            f"IMP (FOR): {len(docs_imp_set):,}",
            f"Local: {len(docs_loc_set):,}",
            f"Vencidas: {ocs_vencidas:,}",
            f"SKUs: {len(skus_unicos):,}",
            f"Líneas: {len(items):,}",
            f"Und. Pend.: {und_pendientes:,.2f}",
            f"SKUs Clientes Esp.: {len(skus_con_ped):,}",
        ]
        if ver_costos:
            kpi_partes.append(f"Valor Pend. USD: ${val_pend_usd:,.2f}")
        kpi_txt = "RESUMEN REQUISICIONES / OC E IMPORTACIONES   |   " + "   |   ".join(kpi_partes)

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"constant_memory": False, "nan_inf_to_errors": True})
    fmts = _crear_formatos_corporativos(wb)
    f_ind = wb.add_format({"font_name": "Segoe UI", "font_size": 9, "bold": True, "font_color": "#3730A3", "bg_color": "#EEF2FF", "align": "center", "bottom": 1, "bottom_color": "#C7D2FE", "valign": "vcenter"})
    f_teal = wb.add_format({"font_name": "Segoe UI", "font_size": 9, "bold": True, "font_color": "#115E59", "bg_color": "#F0FDFA", "align": "center", "bottom": 1, "bottom_color": "#99F6E4", "valign": "vcenter"})
    f_muted = wb.add_format({"font_name": "Segoe UI", "font_size": 9, "bold": True, "font_color": "#475569", "bg_color": "#F1F5F9", "align": "center", "bottom": 1, "bottom_color": "#CBD5E1", "valign": "vcenter"})
    f_mono = wb.add_format({"font_name": "Consolas", "font_size": 9, "bold": True, "font_color": "#0F172A", "align": "center", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"})
    f_mono_z = wb.add_format({"font_name": "Consolas", "font_size": 9, "bold": True, "font_color": "#0F172A", "bg_color": "#F8FAFC", "align": "center", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"})
    f_obs = wb.add_format({"font_name": "Segoe UI", "font_size": 8.5, "font_color": "#334155", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"})
    f_obs_z = wb.add_format({"font_name": "Segoe UI", "font_size": 8.5, "font_color": "#334155", "bg_color": "#F8FAFC", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"})

    def _fmt_status_badge(val: str, sem: str = ""):
        u = _clean_str(val).upper()
        if not u or u == "-":
            return f_muted
        if sem == "recibido" or any(k in u for k in ("COMPLETAD", "RECIBIDA", "CON OC")):
            return fmts["st_pos"]
        if any(k in u for k in ("CERRAD", "PREPARACI")):
            return f_muted
        if sem == "vencida" or any(k in u for k in ("VENCIDA", "RECHAZAD", "ANULAD", ">3D", "MUY URGENTE")):
            return fmts["st_crit"]
        if any(k in u for k in ("SIN OC", "PARCIAL", "REVISAD", "POR VENCER", "URGENTE", "ALERTA")):
            return fmts["st_warn"]
        if any(k in u for k in ("APROBAD",)):
            return f_ind
        return fmts["st_info"]

    def _fmt_cell(ctype: str, zebra: bool):
        if ctype == "mono":
            return f_mono_z if zebra else f_mono
        if ctype == "obs":
            return f_obs_z if zebra else f_obs
        if ctype == "ctr":
            return fmts["ctr_z"] if zebra else fmts["ctr"]
        if ctype == "int":
            return fmts["int_z"] if zebra else fmts["int"]
        if ctype == "dec":
            return fmts["dec_z"] if zebra else fmts["dec"]
        if ctype == "usd":
            return fmts["usd_z"] if zebra else fmts["usd"]
        if ctype == "pct":
            return fmts["pct_z"] if zebra else fmts["pct"]
        return fmts["txt_z"] if zebra else fmts["txt"]

    def _init_sheet(name: str, tab_color: str, cols_def: list, title: str, freeze_cols: int = 2):
        ws_x = wb.add_worksheet(name[:31])
        ws_x.set_tab_color(tab_color)
        ws_x.set_landscape()
        ws_x.set_zoom(85)
        ws_x.fit_to_pages(1, 0)
        ws_x.repeat_rows(0, 3)
        ws_x.hide_gridlines(0)
        _escribir_cabecera_ejecutiva(ws_x, len(cols_def), title, meta_txt, kpi_txt, fmts)
        for ci, (cname, cwidth, ctype) in enumerate(cols_def):
            ws_x.set_column(ci, ci, cwidth)
            h_fmt = fmts["hdr_right"] if ctype in ("int", "dec", "usd", "pct") else (fmts["hdr_center"] if ctype in ("ctr", "mono", "st", "flow", "prio") else fmts["hdr_left"])
            ws_x.write(3, ci, cname, h_fmt)
        ws_x.set_row(3, 29)
        ws_x.freeze_panes(4, freeze_cols)
        return ws_x

    # === HOJA 1: DETALLE POR ITEM ===
    sh1_name = "Detalle_Items_RQ" if es_rq_tab else ("Detalle_Transito_Aduana" if es_adu_tab else "Detalle_Items_RQ_OC")
    doc_first_cols = (
        [("Nro RQ (Requisición)", 16, "mono"), ("Nro OC Generada", 17, "mono")]
        if es_rq_tab
        else [("Nro OC (Compra)", 16, "mono"), ("Nro RQ (Requisición)", 22, "mono")]
    )
    cols1 = doc_first_cols + [
        ("Flujo (FOR / LOCAL)", 19, "flow"),
        ("Vía", 12, "ctr"),
        ("Status OC (Spring)", 16, "st"),
        ("Status RQ (Spring)", 16, "st"),
        ("Situación / Plazo", 23, "st"),
        ("Prioridad", 14, "prio"),
        ("Clasificación RQ", 24, "str"),
        ("Unid. Negocio", 14, "ctr"),
        ("Centro Costo", 22, "str"),
        ("Dirigido a", 12, "ctr"),
        ("Área Solicitante", 21, "ctr"),
        ("Área Consulta (Atiende)", 29, "str"),
        ("Proveedor / Comprador", 34, "str"),
        ("Almacén", 11, "ctr"),
        ("F. Creación RQ" if es_rq_tab else "F. Emisión OC", 13, "ctr"),
        ("F. Aprob. RQ", 13, "ctr"),
        ("F. OC / Req." if es_rq_tab else "F. Prometida OC", 14, "ctr"),
        ("Días Apr→OC", 12, "int"),
        ("Días Atraso", 11, "int"),
        ("SKU", 17, "mono"),
        ("Nro Parte (OEM)", 19, "str"),
        ("Descripción Repuesto", 40, "str"),
        ("Línea", 19, "str"),
        ("Und", 7, "ctr"),
        ("Pedida", 11, "dec"),
        ("Recibida", 11, "dec"),
        ("Pendiente", 11, "dec"),
        ("Ped. Clientes", 12, "int"),
        ("Und. Esp. Cli", 12, "dec"),
        ("Cliente Principal Esperando", 30, "str"),
        ("Creador RQ", 28, "str"),
        ("Aprobador RQ", 28, "str"),
        ("Preparador OC", 28, "str"),
        ("Comprador Asignado", 28, "str"),
        ("Observaciones", 40, "obs"),
    ]
    if ver_costos:
        cols1.extend([("P. Unit USD", 13, "usd"), ("Valor USD", 15, "usd")])

    ws1 = _init_sheet(sh1_name, "#074F69", cols1, f"{titulo_banner} — Detalle por Ítem")
    r_idx = 4
    sum_cols1_map = {"Pedida": 0.0, "Recibida": 0.0, "Pendiente": 0.0, "Ped. Clientes": 0.0, "Und. Esp. Cli": 0.0}
    if ver_costos:
        sum_cols1_map["Valor USD"] = 0.0
    for i_row, it in enumerate(items):
        z = (i_row % 2 == 1)
        est_c = _clean_str(it.get("estado_cab")).upper()
        tiene_oc_r = bool(it.get("tiene_oc") or (it.get("nro_oc_doc") and it.get("nro_oc_doc") != "SIN OC"))
        est_oc_txt = (
            est_sp_map.get(_clean_str(it.get("estado_oc_link")).upper(), _clean_str(it.get("estado_oc_link")).upper())
            if es_rq_tab
            else (_clean_str(it.get("estado_oc_lbl")) or est_sp_map.get(est_c, est_c))
        )
        if es_rq_tab and not tiene_oc_r:
            est_oc_txt = "SIN OC"
        est_rq_txt = _clean_str(it.get("estado_rq_lbl")) or (est_sp_map.get(est_c, est_c) if es_rq_tab else "-")
        flujo_txt = it.get("flujo_lbl") or ("IMPORTACIÓN (FOR)" if it.get("tipo_origen") == "IMPORTACION" else "COMPRA LOCAL")
        pair_doc = (
            [it.get("nro_rq_doc", it.get("requisicion_ref", "")), it.get("nro_oc_doc", "SIN OC")]
            if es_rq_tab
            else [it.get("nro_oc_doc", it["numero_orden"]), it.get("nro_rq_doc", it.get("requisicion_ref", ""))]
        )
        c_ped = float(it.get("cantidad_pedida") or 0.0)
        c_rec = float(it.get("cantidad_recibida") or 0.0)
        c_pend = float(it.get("cantidad_pendiente") or 0.0)
        p_cnt = int(it.get("pedidos_clientes_cnt") or 0)
        p_und = float(it.get("unidades_pedidos_clientes") or 0.0)
        d_ao = it.get("dias_apr_a_oc")
        rv = pair_doc + [
            flujo_txt,
            it.get("via_desc", ""),
            est_oc_txt or "-",
            est_rq_txt or "-",
            it.get("estado_lbl", ""),
            it.get("prioridad_lbl", ""),
            it.get("clasificacion_desc", ""),
            it.get("unidad_negocio", ""),
            it.get("centro_costo_desc", ""),
            it.get("dirigido_a", ""),
            it.get("area_solicitante", ""),
            it.get("area_consulta", ""),
            it.get("proveedor", ""),
            it.get("almacen_cod", ""),
            it.get("fecha_emision", ""),
            it.get("fecha_aprobacion", ""),
            it.get("fecha_oc", "") if es_rq_tab and it.get("fecha_oc") else it.get("fecha_prometida", ""),
            int(d_ao) if d_ao is not None else "",
            int(it.get("dias_atraso") or 0),
            it.get("codigo_repuesto", ""),
            it.get("numero_parte", ""),
            it.get("descripcion_repuesto", ""),
            it.get("linea", ""),
            it.get("unidad", ""),
            c_ped,
            c_rec,
            c_pend,
            p_cnt,
            p_und,
            it.get("top_cliente_esperando", ""),
            it.get("creador_rq", ""),
            it.get("aprobador_rq", ""),
            it.get("preparador_oc", ""),
            it.get("comprador_dirigido", ""),
            it.get("observaciones", ""),
        ]
        sum_cols1_map["Pedida"] += c_ped
        sum_cols1_map["Recibida"] += c_rec
        sum_cols1_map["Pendiente"] += c_pend
        sum_cols1_map["Ped. Clientes"] += p_cnt
        sum_cols1_map["Und. Esp. Cli"] += p_und
        if ver_costos:
            v_u = float(it.get("costo_unit_usd") or 0.0)
            v_t = float(it.get("valor_pendiente_usd") or 0.0)
            rv.extend([v_u, v_t])
            sum_cols1_map["Valor USD"] += v_t

        for ci, val in enumerate(rv):
            ctype = cols1[ci][2]
            if ctype == "flow":
                f_use = f_ind if "FOR" in str(val).upper() else f_teal
            elif ctype == "st":
                f_use = _fmt_status_badge(str(val), it.get("semaforo", "") if cols1[ci][0] == "Situación / Plazo" else "")
            elif ctype == "prio":
                f_use = _fmt_status_badge(str(val)) if str(val) in ("Muy Urgente", "Urgente") else _fmt_cell("ctr", z)
            else:
                f_use = _fmt_cell(ctype, z)
            ws1.write(r_idx, ci, val, f_use)
        ws1.set_row(r_idx, 18.5)
        r_idx += 1

    # Fila TOTALES hoja 1
    if items:
        for ci, (cname, _, ctype) in enumerate(cols1):
            if ci == 0:
                ws1.write(r_idx, ci, "TOTAL", fmts["tot_txt"])
            elif ci == 1:
                ws1.write(r_idx, ci, f"{len(items):,} líneas", fmts["tot_txt"])
            elif cname in sum_cols1_map:
                col_l = xl_col_to_name(ci)
                fmt_t = fmts["tot_usd"] if ctype == "usd" else (fmts["tot_int"] if ctype == "int" else fmts["tot_dec"])
                ws1.write_formula(r_idx, ci, f"=SUM({col_l}5:{col_l}{r_idx})", fmt_t, round(sum_cols1_map[cname], 2))
            else:
                ws1.write(r_idx, ci, "", fmts["tot_txt"])
        ws1.set_row(r_idx, 22)
    ws1.autofilter(3, 0, max(3, r_idx - 1), len(cols1) - 1)

    # === HOJA 2: RESUMEN POR DOCUMENTO (RQ o OC) ===
    sh2_name = "Resumen_Requisiciones_RQ" if es_rq_tab else ("Resumen_Almacenes" if es_adu_tab else "Resumen_Documentos")
    doc_first_cols2 = (
        [("Nro RQ (Requisición)", 16, "mono"), ("Nro OC Generada", 17, "mono")]
        if es_rq_tab
        else [("Nro OC (Compra)", 16, "mono"), ("Nro RQ (Requisición)", 24, "mono")]
    )
    cols2 = doc_first_cols2 + [
        ("Flujo (FOR / LOCAL)", 19, "flow"),
        ("Vía", 12, "ctr"),
        ("Status OC (Spring)", 16, "st"),
        ("Status RQ (Spring)", 16, "st"),
        ("Situación / Plazo", 23, "st"),
        ("Prioridad", 14, "prio"),
        ("Clasificación RQ", 24, "str"),
        ("Unid. Negocio", 14, "ctr"),
        ("Centro Costo", 22, "str"),
        ("Dirigido a", 12, "ctr"),
        ("Área Solicitante", 21, "ctr"),
        ("Área Consulta (Atiende)", 29, "str"),
        ("Proveedor / Comprador", 34, "str"),
        ("Almacén", 11, "ctr"),
        ("F. Creación RQ" if es_rq_tab else "F. Emisión OC", 13, "ctr"),
        ("F. Aprob. RQ", 13, "ctr"),
        ("F. OC / Req." if es_rq_tab else "F. Prometida OC", 14, "ctr"),
        ("Días Apr→OC", 12, "int"),
        ("Días Atraso", 11, "int"),
        ("SKUs", 9, "int"),
        ("Líneas", 9, "int"),
        ("Pedida", 12, "dec"),
        ("Recibida", 12, "dec"),
        ("Pendiente", 12, "dec"),
        ("Avance %", 11, "pct"),
        ("Creador RQ", 28, "str"),
        ("Aprobador RQ", 28, "str"),
        ("Preparador OC", 28, "str"),
        ("Comprador Asignado", 28, "str"),
        ("Observaciones", 40, "obs"),
    ]
    if ver_costos:
        cols2.append(("Valor USD", 16, "usd"))

    ws2 = _init_sheet(sh2_name, "#2563EB", cols2, f"{titulo_banner} — Resumen por Documento")
    r2 = 4
    sum_cols2 = {"SKUs": 0, "Líneas": 0, "Pedida": 0.0, "Recibida": 0.0, "Pendiente": 0.0}
    if ver_costos:
        sum_cols2["Valor USD"] = 0.0
    for i_row, oc in enumerate(ordenes):
        z = (i_row % 2 == 1)
        pair_doc2 = (
            [oc.get("nro_rq_doc", oc["numero_orden"]), oc.get("nro_oc_doc", "SIN OC")]
            if es_rq_tab
            else [oc.get("nro_oc_doc", oc["numero_orden"]), oc.get("nro_rq_doc", "")]
        )
        d_ao = oc.get("dias_apr_a_oc")
        rv2 = pair_doc2 + [
            oc["flujo_lbl"],
            oc["via_desc"],
            oc["estado_oc_lbl"],
            oc["estado_rq_lbl"],
            oc["estado_lbl"],
            oc["prioridad_lbl"],
            oc["clasificacion_desc"],
            oc["unidad_negocio"],
            oc["centro_costo_desc"],
            oc["dirigido_a"],
            oc["area_solicitante"],
            oc["area_consulta"],
            oc["proveedor"],
            oc["almacen_cod"],
            oc["fecha_emision"],
            oc["fecha_aprobacion"],
            oc["fecha_oc"] if es_rq_tab and oc["fecha_oc"] else oc["fecha_prometida"],
            int(d_ao) if d_ao is not None else "",
            int(oc["dias_atraso"]),
            int(oc["skus_unicos"]),
            int(oc["lineas"]),
            float(oc["cantidad_pedida"]),
            float(oc["cantidad_recibida"]),
            float(oc["cantidad_pendiente"]),
            float(oc["avance_pct"]),
            oc["creador_rq"],
            oc["aprobador_rq"],
            oc["preparador_oc"],
            oc["comprador_dirigido"],
            oc["observaciones"],
        ]
        sum_cols2["SKUs"] += int(oc["skus_unicos"])
        sum_cols2["Líneas"] += int(oc["lineas"])
        sum_cols2["Pedida"] += float(oc["cantidad_pedida"])
        sum_cols2["Recibida"] += float(oc["cantidad_recibida"])
        sum_cols2["Pendiente"] += float(oc["cantidad_pendiente"])
        if ver_costos:
            rv2.append(float(oc["valor_usd"]))
            sum_cols2["Valor USD"] += float(oc["valor_usd"])

        for ci, val in enumerate(rv2):
            ctype = cols2[ci][2]
            if ctype == "flow":
                f_use = f_ind if "FOR" in str(val).upper() else f_teal
            elif ctype == "st":
                f_use = _fmt_status_badge(str(val), oc.get("semaforo", "") if cols2[ci][0] == "Situación / Plazo" else "")
            elif ctype == "prio":
                f_use = _fmt_status_badge(str(val)) if str(val) in ("Muy Urgente", "Urgente") else _fmt_cell("ctr", z)
            else:
                f_use = _fmt_cell(ctype, z)
            ws2.write(r2, ci, val, f_use)
        ws2.set_row(r2, 18.5)
        r2 += 1

    if ordenes:
        av_tot = (sum_cols2["Recibida"] / sum_cols2["Pedida"]) if sum_cols2["Pedida"] > 0 else 0.0
        for ci, (cname, _, ctype) in enumerate(cols2):
            if ci == 0:
                ws2.write(r2, ci, "TOTAL", fmts["tot_txt"])
            elif ci == 1:
                ws2.write(r2, ci, f"{len(ordenes):,} docs", fmts["tot_txt"])
            elif cname in sum_cols2:
                col_l = xl_col_to_name(ci)
                fmt_t = fmts["tot_usd"] if ctype == "usd" else (fmts["tot_int"] if ctype == "int" else fmts["tot_dec"])
                ws2.write_formula(r2, ci, f"=SUM({col_l}5:{col_l}{r2})", fmt_t, round(sum_cols2[cname], 2))
            elif cname == "Avance %":
                ws2.write(r2, ci, round(min(1.0, max(0.0, av_tot)), 4), fmts["tot_pct"])
            else:
                ws2.write(r2, ci, "", fmts["tot_txt"])
        ws2.set_row(r2, 22)
    ws2.autofilter(3, 0, max(3, r2 - 1), len(cols2) - 1)

    # === HOJA 3: RESUMEN POR PROVEEDOR / COMPRADOR ===
    sh3_name = "Proveedores_Compradores" if es_rq_tab else "Proveedores_Resumen"
    cols3 = [
        ("Proveedor / Comprador", 40, "str"),
        ("Flujo", 14, "ctr"),
        ("Docs FOR", 11, "int"),
        ("Docs Local", 11, "int"),
        ("Total Docs", 12, "int"),
        ("Vencidas", 11, "int"),
        ("SKUs", 10, "int"),
        ("Líneas", 10, "int"),
        ("Pedida", 13, "dec"),
        ("Recibida", 13, "dec"),
        ("Pendiente", 13, "dec"),
    ]
    if ver_costos:
        cols3.append(("Valor USD", 17, "usd"))

    ws3 = _init_sheet(sh3_name, "#0D9488", cols3, f"{titulo_banner} — Resumen por Proveedor / Comprador", freeze_cols=1)
    r3 = 4
    sum_cols3 = {"Docs FOR": 0, "Docs Local": 0, "Total Docs": 0, "Vencidas": 0, "SKUs": 0, "Líneas": 0, "Pedida": 0.0, "Recibida": 0.0, "Pendiente": 0.0}
    if ver_costos:
        sum_cols3["Valor USD"] = 0.0
    for i_row, pr in enumerate(provs):
        z = (i_row % 2 == 1)
        rv3 = [
            pr["proveedor"], pr["tipo_origen"], int(pr["docs_imp"]), int(pr["docs_loc"]),
            int(pr["ocs_cnt"]), int(pr["ocs_vencidas"]), int(pr["skus_unicos"]), int(pr["lineas"]),
            float(pr["cantidad_pedida"]), float(pr["cantidad_recibida"]), float(pr["cantidad_pendiente"]),
        ]
        sum_cols3["Docs FOR"] += int(pr["docs_imp"])
        sum_cols3["Docs Local"] += int(pr["docs_loc"])
        sum_cols3["Total Docs"] += int(pr["ocs_cnt"])
        sum_cols3["Vencidas"] += int(pr["ocs_vencidas"])
        sum_cols3["SKUs"] += int(pr["skus_unicos"])
        sum_cols3["Líneas"] += int(pr["lineas"])
        sum_cols3["Pedida"] += float(pr["cantidad_pedida"])
        sum_cols3["Recibida"] += float(pr["cantidad_recibida"])
        sum_cols3["Pendiente"] += float(pr["cantidad_pendiente"])
        if ver_costos:
            rv3.append(float(pr["valor_usd"]))
            sum_cols3["Valor USD"] += float(pr["valor_usd"])
        for ci, val in enumerate(rv3):
            ctype = cols3[ci][2]
            if ci == 1:
                f_use = f_ind if val == "IMPORTACION" else (f_teal if val == "LOCAL" else fmts["st_warn"])
            else:
                f_use = _fmt_cell(ctype, z)
            ws3.write(r3, ci, val, f_use)
        ws3.set_row(r3, 18.5)
        r3 += 1

    if provs:
        for ci, (cname, _, ctype) in enumerate(cols3):
            if ci == 0:
                ws3.write(r3, ci, f"TOTAL ({len(provs):,} proveedores)", fmts["tot_txt"])
            elif cname in sum_cols3:
                col_l = xl_col_to_name(ci)
                fmt_t = fmts["tot_usd"] if ctype == "usd" else (fmts["tot_int"] if ctype == "int" else fmts["tot_dec"])
                ws3.write_formula(r3, ci, f"=SUM({col_l}5:{col_l}{r3})", fmt_t, round(sum_cols3[cname], 2))
            else:
                ws3.write(r3, ci, "", fmts["tot_txt"])
        ws3.set_row(r3, 22)
    ws3.autofilter(3, 0, max(3, r3 - 1), len(cols3) - 1)

    wb.close()
    buf.seek(0)

    def _slug_tag(s: str, max_len: int = 18) -> str:
        t = re.sub(r"[^A-Za-z0-9]+", "_", _clean_str(s)).strip("_")
        return t[:max_len]

    base_fname = "Requisiciones_RQ_OC" if es_rq_tab else ("Transito_Aduana" if es_adu_tab else "OC_y_Requisiciones")
    tags = []
    if tipo_norm == "importacion":
        tags.append("FOR")
    elif tipo_norm == "local":
        tags.append("LOCAL")
    if rq_est_norm != "todas":
        tags.append(_slug_tag(rq_est_labels.get(rq_est_norm, rq_est_norm), 14))
    if creador_f:
        tags.append(_slug_tag(creador_f.split(",")[0], 14))
    tag_str = ("_" + "_".join(t for t in tags if t)) if tags else ""
    fname = f"{base_fname}{tag_str}_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )
