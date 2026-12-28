"""Modulo en vivo: Ventas y Salidas Diarias de Repuestos (Mostrador, Taller, PDI, Siniestros, Garantia).

Fuente en tiempo real: Spring ERP (WH_TransaccionHeader + WH_TransaccionDetalle).
Incluye:
  - COE (Comercializacion Egreso -> Mostrador)
  - DEV / CEI (Devoluciones de venta -> Mostrador, resta cantidad/USD)
  - MEE (Egresos por Mant. de Equipo -> Taller / PDI / Siniestros / Garantia / Proyectos)
  - MEI (Ingresos/Devoluciones de OT -> resta cantidad/USD)

Valorizacion (sin IGV):
  - Si Spring ya valorizo la transaccion (MontoTotalDolares > 0), usa el valor real contable.
  - Para movimientos recientes (ej. hoy) aun en 0.00, usa Cantidad * WH_ItemMast.PrecioUnitarioDolares
    (costo promedio vigente en Spring) y marca valor_estimado=True.
"""
from __future__ import annotations

import io
import re
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from app_embudo.core.security import DataScope, get_data_scope, require_roles
from app_embudo.integrations.spring_erp import open_spring_connection

router = APIRouter(
    prefix="/api/salidas-diarias",
    tags=["Salidas y Ventas Diarias de Repuestos"],
    dependencies=[
        Depends(
            require_roles(
                "ADMIN_MAESTRO",
                "GERENCIA_REPUESTOS",
                "JEFE_ABASTECIMIENTO",
                "JEFE_COMERCIAL",
                "JEFE_ZONA",
            )
        )
    ],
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
    "01", "02", "03", "04", "05", "07", "08", "09", "10", "11", "12", "13", "14", "18", "22", "MCNA",
}

CANALES_ORDEN = [
    "MOSTRADOR",
    "TALLER",
    "PDI",
    "SINIESTROS",
    "GARANTIA",
    "PROYECTOS",
    "OTROS OT",
]

CANAL_LABEL = {
    "MOSTRADOR": "Mostrador",
    "TALLER": "Taller",
    "PDI": "PDI / Pre-Entrega",
    "SINIESTROS": "Siniestros",
    "GARANTIA": "Garantía",
    "PROYECTOS": "Proyectos / Ens.",
    "OTROS OT": "Otros OT",
}

_CACHE_SALIDAS: dict[tuple, dict[str, Any]] = {}
_CACHE_TTL = 45.0


def _clean_str(val) -> str:
    if val is None:
        return ""
    s = str(val).strip()
    return "" if s in ("None", "nan", "NaT") else s


def _to_float(val, default: float = 0.0) -> float:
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


def _normalizar_zona_almacen(alm_cod: str, alm_desc: str = "", reg_sql: str = "") -> str:
    r = (reg_sql or "").strip().upper()
    if any(k in r for k in ("SUR", "AREQUIPA", "CUSCO", "TACNA", "JULIACA", "PUNO")):
        return "SUR"
    if any(k in r for k in ("NOR", "NORTE", "TRUJILLO", "CHICLAYO", "PIURA", "CAJAMARCA", "CHIMBOTE")):
        return "NORTE"
    txt_u = f"{alm_cod or ''} {alm_desc or ''}".upper()
    if any(k in txt_u for k in ("SUR", "AQP", "AREQUIPA", "CUSCO", "TACNA", "JULIACA", "PUNO")):
        return "SUR"
    if any(k in txt_u for k in ("NORTE", "TRU", "TRUJILLO", "CHICLAYO", "PIURA", "CAJAMARCA", "CHIMBOTE")):
        return "NORTE"
    return "CENTRO"


def _clasificar_canal(tc: str, cc_desc: str, alm_cod: str, comentario: str) -> str:
    tc_u = (tc or "").upper()
    if tc_u in ("COE", "DEV", "CEI"):
        return "MOSTRADOR"
    blob = f"{cc_desc or ''} {alm_cod or ''} {comentario or ''}".upper()
    if "SINIESTRO" in blob:
        return "SINIESTROS"
    if "PDI" in blob or "PRE-ENTREGA" in blob or "PRE_ENTREGA" in blob or "PRE ENTREGA" in blob:
        return "PDI"
    if "GARANTIA" in blob or "GARANTÍA" in blob:
        return "GARANTIA"
    if "TALLER" in blob:
        return "TALLER"
    if any(k in blob for k in ("PROYECTO", "ENSAMBLAD", "VTA. CAMIONES", "VTA CAMIONES", "USADOS", "FABRICACION")):
        return "PROYECTOS"
    return "OTROS OT"


def _es_no_repuesto(alm_cod: str, linea_cod: str, linea_desc: str) -> bool:
    a_u = (alm_cod or "").upper()
    lc_u = (linea_cod or "").upper()
    ld_u = (linea_desc or "").upper()
    if a_u in ALMACENES_VEHICULOS_SET or a_u in ALMACENES_INSUMOS_SET or a_u.startswith("HERR"):
        return True
    if lc_u in LINEAS_NO_REPUESTOS_SET:
        return True
    if any(kw in ld_u for kw in ("HERRAMIENTA", "ACTIVO FIJO", "UTILES", "UNIDADES ESPECIALES")):
        return True
    return False


def _parse_fecha(s: str, default: date) -> date:
    raw = _clean_str(s)[:10]
    if not raw:
        return default
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except Exception:
        return default


def _zona_jefe(scope) -> str:
    if not scope:
        return ""
    rol = str(getattr(scope, "rol", "") or "").strip().upper()
    if rol != "JEFE_ZONA":
        return ""
    ubi = str(getattr(scope, "ubi_scope", "") or "").strip().upper()
    return ubi if ubi in ("SUR", "NORTE", "CENTRO") else ""


def _cargar_raw_salidas_spring(
    f_desde: date,
    f_hasta: date,
    *,
    solo_repuestos: bool = True,
    forzar: bool = False,
) -> list[dict[str, Any]]:
    hoy = date.today()
    if f_hasta > hoy:
        f_hasta = hoy
    if f_desde > f_hasta:
        f_desde = f_hasta
    # Limite maximo de seguridad: 120 dias por consulta en vivo
    if (f_hasta - f_desde).days > 120:
        f_desde = f_hasta - timedelta(days=120)

    ck = (f_desde.isoformat(), f_hasta.isoformat(), bool(solo_repuestos))
    now_m = time.monotonic()
    if not forzar:
        hit = _CACHE_SALIDAS.get(ck)
        if hit and (now_m - hit["ts"]) < _CACHE_TTL:
            return hit["rows"]

    f_desde_s = f_desde.isoformat()
    f_hasta_excl_s = (f_hasta + timedelta(days=1)).isoformat()

    conn = open_spring_connection()
    rows_out: list[dict[str, Any]] = []
    try:
        cur = conn.cursor()
        sql = """
            SELECT
                CAST(h.FechaDocumento AS DATE) AS FechaDoc,
                h.FechaDocumento AS FechaHora,
                LTRIM(RTRIM(ISNULL(h.TransaccionCodigo, ''))) AS TC,
                LTRIM(RTRIM(ISNULL(h.TipoDocumento, ''))) AS TipoDoc,
                LTRIM(RTRIM(ISNULL(h.NumeroDocumento, ''))) AS NroDoc,
                ISNULL(d.Secuencia, 1) AS Sec,
                LTRIM(RTRIM(ISNULL(h.AlmacenCodigo, ''))) AS AlmCod,
                LTRIM(RTRIM(ISNULL(ao.DescripcionLocal, ISNULL(h.AlmacenCodigo, '')))) AS AlmDesc,
                LTRIM(RTRIM(ISNULL(ao.AlmacenRegion, ''))) AS AlmReg,
                LTRIM(RTRIM(ISNULL(h.UnidadNegocio, ''))) AS UnidNeg,
                LTRIM(RTRIM(ISNULL(h.CentroCostoConsumo, ''))) AS CCCod,
                LTRIM(RTRIM(ISNULL(cc.LocalName, ''))) AS CCDesc,
                LTRIM(RTRIM(ISNULL(h.ReferenciaTipoDocumento, ''))) AS RefTipo,
                LTRIM(RTRIM(ISNULL(h.ReferenciaNumeroDocumento, ''))) AS RefNro,
                LTRIM(RTRIM(ISNULL(h.ComercialPedidoNumero, ''))) AS PedidoNro,
                LTRIM(RTRIM(ISNULL(h.ComercialGuiaNumero, ''))) AS GuiaNro,
                LTRIM(RTRIM(ISNULL(p_cli.NombreCompleto, ''))) AS Cliente,
                LTRIM(RTRIM(ISNULL(p_sol.NombreCompleto, ISNULL(h.UltimoUsuario, '')))) AS Solicitante,
                LTRIM(RTRIM(ISNULL(h.UltimoUsuario, ''))) AS Usuario,
                LTRIM(RTRIM(ISNULL(h.Comentario, ''))) AS Comentario,
                LTRIM(RTRIM(ISNULL(d.Item, ''))) AS SKU,
                LTRIM(RTRIM(ISNULL(m.DescripcionLocal, ''))) AS DescRep,
                LTRIM(RTRIM(ISNULL(m.NumeroDeParte, ''))) AS NroParte,
                LTRIM(RTRIM(ISNULL(m.Linea, ''))) AS LineaCod,
                LTRIM(RTRIM(ISNULL(cl.DescripcionLocal, ISNULL(m.Linea, '')))) AS LineaDesc,
                LTRIM(RTRIM(ISNULL(m.UnidadCodigo, ISNULL(d.UnidadCodigo, 'UND')))) AS Unidad,
                ISNULL(d.Cantidad, 0) AS Cant,
                ISNULL(d.PrecioUnitarioDolares, 0) AS PU_Tx,
                ISNULL(d.MontoTotalDolares, 0) AS Tot_Tx,
                ISNULL(m.PrecioUnitarioDolares, 0) AS PU_Mast
            FROM WH_TransaccionHeader h WITH (NOLOCK)
            INNER JOIN WH_TransaccionDetalle d WITH (NOLOCK)
                ON d.CompaniaSocio = h.CompaniaSocio
               AND d.TipoDocumento = h.TipoDocumento
               AND d.NumeroDocumento = h.NumeroDocumento
            LEFT JOIN WH_AlmacenMast ao WITH (NOLOCK) ON ao.AlmacenCodigo = h.AlmacenCodigo
            LEFT JOIN AC_CostCenterMst cc WITH (NOLOCK) ON cc.CostCenter = h.CentroCostoConsumo
            LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = d.Item
            LEFT JOIN WH_ClaseLinea cl WITH (NOLOCK) ON cl.Linea = m.Linea
            LEFT JOIN PersonaMast p_cli WITH (NOLOCK) ON p_cli.Persona = h.ComercialCliente
            LEFT JOIN PersonaMast p_sol WITH (NOLOCK) ON p_sol.Persona = h.SolicitadoPor
            WHERE h.FechaDocumento >= ?
              AND h.FechaDocumento < ?
              AND ISNULL(h.Estado, '') <> 'AN'
              AND h.TransaccionCodigo IN ('COE', 'DEV', 'CEI', 'MEE', 'MEI')
              AND ISNULL(d.Cantidad, 0) <> 0
            ORDER BY h.FechaDocumento DESC, h.NumeroDocumento DESC, d.Secuencia ASC
        """
        cur.execute(sql, (f_desde_s, f_hasta_excl_s))
        for r in cur.fetchall():
            alm_cod = _clean_str(r[6])
            linea_cod = _clean_str(r[23])
            linea_desc = _clean_str(r[24]) or linea_cod or "SIN LINEA"
            if solo_repuestos and _es_no_repuesto(alm_cod, linea_cod, linea_desc):
                continue

            tc = _clean_str(r[2]).upper()
            es_dev = tc in ("DEV", "CEI", "MEI")
            signo = -1.0 if es_dev else 1.0
            cant_abs = abs(_to_float(r[26], 0.0))
            cant_net = round(cant_abs * signo, 2)

            pu_tx = abs(_to_float(r[27], 0.0))
            tot_tx = abs(_to_float(r[28], 0.0))
            pu_mast = abs(_to_float(r[29], 0.0))
            if tot_tx > 0:
                pu_eff = pu_tx if pu_tx > 0 else (tot_tx / cant_abs if cant_abs > 0 else 0.0)
                val_abs = tot_tx
                val_est = False
            else:
                pu_eff = pu_mast
                val_abs = cant_abs * pu_mast
                val_est = pu_mast > 0
            val_net = round(val_abs * signo, 2)

            alm_desc = _clean_str(r[7]) or alm_cod
            alm_reg = _clean_str(r[8])
            cc_desc = _clean_str(r[11])
            comentario = re.sub(r"\s+", " ", _clean_str(r[19]))
            canal = _clasificar_canal(tc, cc_desc, alm_cod, comentario)
            zona = _normalizar_zona_almacen(alm_cod, alm_desc, alm_reg)

            ref_tipo = _clean_str(r[12])
            ref_nro = _clean_str(r[13])
            ped_nro = _clean_str(r[14])
            guia_nro = _clean_str(r[15])
            doc_ref = ped_nro or (f"{ref_tipo}-{ref_nro}" if ref_nro else guia_nro)

            f_dt = r[1]
            hora_txt = f_dt.strftime("%H:%M") if hasattr(f_dt, "strftime") else ""

            rows_out.append({
                "fecha": _fmt_date(r[0]),
                "hora": hora_txt,
                "trans_cod": tc,
                "tipo_mov": "DEVOLUCION" if es_dev else "SALIDA",
                "es_devolucion": es_dev,
                "doc_label": f"{_clean_str(r[3])}-{_clean_str(r[4])}",
                "secuencia": int(_to_float(r[5], 1)),
                "doc_ref": doc_ref,
                "canal": canal,
                "canal_lbl": CANAL_LABEL.get(canal, canal),
                "almacen_cod": alm_cod,
                "almacen": alm_desc,
                "zona": zona,
                "unidad_negocio": _clean_str(r[9]).upper() or zona,
                "cc_cod": _clean_str(r[10]),
                "cc_desc": cc_desc,
                "cliente": _clean_str(r[16]),
                "solicitante": _clean_str(r[17]),
                "usuario": _clean_str(r[18]),
                "comentario": comentario[:180],
                "codigo_repuesto": _clean_str(r[20]),
                "descripcion_repuesto": _clean_str(r[21]),
                "numero_parte": _clean_str(r[22]),
                "linea_cod": linea_cod,
                "linea": linea_desc,
                "unidad": _clean_str(r[25]) or "UND",
                "cantidad": cant_net,
                "cantidad_abs": round(cant_abs, 2),
                "pu_usd": round(pu_eff, 4),
                "valorizado_usd": val_net,
                "valor_estimado": val_est,
            })
    finally:
        conn.close()

    if len(_CACHE_SALIDAS) >= 12:
        oldest = min(_CACHE_SALIDAS, key=lambda k: _CACHE_SALIDAS[k]["ts"])
        _CACHE_SALIDAS.pop(oldest, None)
    _CACHE_SALIDAS[ck] = {"ts": now_m, "rows": rows_out}
    return rows_out


def _filtrar_y_agregar(
    raw_rows: list[dict[str, Any]],
    *,
    canal: str = "",
    almacen: str = "",
    linea: str = "",
    tipo_mov: str = "todos",
    q: str = "",
    zona_jefe: str = "",
    ver_costos: bool = False,
):
    c_f = _clean_str(canal).upper()
    a_f = _clean_str(almacen).upper()
    l_f = _clean_str(linea).upper()
    tm_f = _clean_str(tipo_mov).lower() or "todos"
    q_f = _clean_str(q).lower()

    base = raw_rows if not zona_jefe else [r for r in raw_rows if r["zona"] == zona_jefe]

    # Opciones de filtros sobre el rango base
    alm_opts_map: dict[str, str] = {}
    lin_opts_set: set[str] = set()
    for r in base:
        if r["almacen_cod"]:
            alm_opts_map[r["almacen_cod"]] = r["almacen"]
        if r["linea"]:
            lin_opts_set.add(r["linea"])

    filtrados: list[dict[str, Any]] = []
    for r in base:
        if c_f and r["canal"] != c_f:
            continue
        if a_f and r["almacen_cod"].upper() != a_f:
            continue
        if l_f and r["linea"].upper() != l_f:
            continue
        if tm_f == "salidas" and r["es_devolucion"]:
            continue
        if tm_f == "devoluciones" and not r["es_devolucion"]:
            continue
        if q_f:
            hay = (
                f"{r['codigo_repuesto']} {r['descripcion_repuesto']} {r['numero_parte']} "
                f"{r['linea']} {r['doc_label']} {r['doc_ref']} {r['almacen_cod']} {r['almacen']} "
                f"{r['cc_desc']} {r['cliente']} {r['solicitante']} {r['comentario']}"
            ).lower()
            if q_f not in hay:
                continue
        filtrados.append(r)

    docs_set: set[str] = set()
    skus_set: set[str] = set()
    und_sal = 0.0
    und_dev = 0.0
    usd_sal = 0.0
    usd_dev = 0.0
    est_cnt = 0

    por_canal_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"docs": set(), "lineas": 0, "und": 0.0, "usd": 0.0, "dev_und": 0.0})
    por_sede_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"almacen": "", "zona": "", "docs": set(), "und": 0.0, "usd": 0.0, "mostrador": 0.0, "taller": 0.0, "pdi": 0.0, "siniestros": 0.0})
    por_dia_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"mostrador": 0.0, "taller": 0.0, "pdi": 0.0, "siniestros": 0.0, "otros": 0.0, "und": 0.0, "usd": 0.0})
    por_sku_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "sku": "", "descripcion": "", "nro_parte": "", "linea": "", "unidad": "UND",
        "canales": set(), "sedes": set(), "docs": set(),
        "und_sal": 0.0, "und_dev": 0.0, "und_net": 0.0, "usd_net": 0.0,
    })

    for r in filtrados:
        docs_set.add(r["doc_label"])
        sk = r["codigo_repuesto"]
        if sk:
            skus_set.add(sk)
        if r["es_devolucion"]:
            und_dev += r["cantidad_abs"]
            usd_dev += abs(r["valorizado_usd"])
        else:
            und_sal += r["cantidad_abs"]
            usd_sal += abs(r["valorizado_usd"])
        if r["valor_estimado"]:
            est_cnt += 1

        ck = r["canal"]
        bc = por_canal_acc[ck]
        bc["docs"].add(r["doc_label"])
        bc["lineas"] += 1
        bc["und"] += r["cantidad"]
        bc["usd"] += r["valorizado_usd"]
        if r["es_devolucion"]:
            bc["dev_und"] += r["cantidad_abs"]

        ak = r["almacen_cod"]
        bs = por_sede_acc[ak]
        bs["almacen"] = r["almacen"]
        bs["zona"] = r["zona"]
        bs["docs"].add(r["doc_label"])
        bs["und"] += r["cantidad"]
        bs["usd"] += r["valorizado_usd"]
        if ck == "MOSTRADOR":
            bs["mostrador"] += r["cantidad"]
        elif ck == "TALLER":
            bs["taller"] += r["cantidad"]
        elif ck == "PDI":
            bs["pdi"] += r["cantidad"]
        elif ck == "SINIESTROS":
            bs["siniestros"] += r["cantidad"]

        dk = r["fecha"]
        bd = por_dia_acc[dk]
        bd["und"] += r["cantidad"]
        bd["usd"] += r["valorizado_usd"]
        if ck == "MOSTRADOR":
            bd["mostrador"] += r["cantidad"]
        elif ck == "TALLER":
            bd["taller"] += r["cantidad"]
        elif ck == "PDI":
            bd["pdi"] += r["cantidad"]
        elif ck == "SINIESTROS":
            bd["siniestros"] += r["cantidad"]
        else:
            bd["otros"] += r["cantidad"]

        if sk:
            bsk = por_sku_acc[sk]
            bsk["sku"] = sk
            bsk["descripcion"] = r["descripcion_repuesto"]
            bsk["nro_parte"] = r["numero_parte"]
            bsk["linea"] = r["linea"]
            bsk["unidad"] = r["unidad"]
            bsk["canales"].add(CANAL_LABEL.get(ck, ck))
            bsk["sedes"].add(r["almacen_cod"])
            bsk["docs"].add(r["doc_label"])
            if r["es_devolucion"]:
                bsk["und_dev"] += r["cantidad_abs"]
            else:
                bsk["und_sal"] += r["cantidad_abs"]
            bsk["und_net"] += r["cantidad"]
            bsk["usd_net"] += r["valorizado_usd"]

    por_canal = []
    for ck in CANALES_ORDEN:
        if ck not in por_canal_acc:
            continue
        v = por_canal_acc[ck]
        por_canal.append({
            "canal": ck,
            "label": CANAL_LABEL.get(ck, ck),
            "docs": len(v["docs"]),
            "lineas": v["lineas"],
            "und": round(v["und"], 2),
            "dev_und": round(v["dev_und"], 2),
            "usd": round(v["usd"], 2) if ver_costos else None,
        })

    por_sede = sorted(
        [
            {
                "almacen_cod": k,
                "almacen": v["almacen"],
                "zona": v["zona"],
                "docs": len(v["docs"]),
                "und": round(v["und"], 2),
                "mostrador": round(v["mostrador"], 2),
                "taller": round(v["taller"], 2),
                "pdi": round(v["pdi"], 2),
                "siniestros": round(v["siniestros"], 2),
                "usd": round(v["usd"], 2) if ver_costos else None,
            }
            for k, v in por_sede_acc.items()
        ],
        key=lambda x: -(x["usd"] if ver_costos and x["usd"] is not None else x["und"]),
    )

    por_dia = [
        {
            "fecha": dk,
            "mostrador": round(v["mostrador"], 1),
            "taller": round(v["taller"], 1),
            "pdi": round(v["pdi"], 1),
            "siniestros": round(v["siniestros"], 1),
            "otros": round(v["otros"], 1),
            "und": round(v["und"], 1),
            "usd": round(v["usd"], 2) if ver_costos else None,
        }
        for dk, v in sorted(por_dia_acc.items())
    ]

    por_sku = sorted(
        [
            {
                "sku": v["sku"],
                "descripcion": v["descripcion"],
                "nro_parte": v["nro_parte"],
                "linea": v["linea"],
                "unidad": v["unidad"],
                "canales": ", ".join(sorted(v["canales"])),
                "sedes": ", ".join(sorted(v["sedes"])),
                "docs": len(v["docs"]),
                "und_sal": round(v["und_sal"], 2),
                "und_dev": round(v["und_dev"], 2),
                "und_net": round(v["und_net"], 2),
                "usd_net": round(v["usd_net"], 2) if ver_costos else None,
            }
            for v in por_sku_acc.values()
        ],
        key=lambda x: -(x["usd_net"] if ver_costos and x["usd_net"] is not None else x["und_net"]),
    )

    kpis = {
        "total_lineas": len(filtrados),
        "total_docs": len(docs_set),
        "skus_unicos": len(skus_set),
        "und_salidas": round(und_sal, 2),
        "und_devoluciones": round(und_dev, 2),
        "und_netas": round(und_sal - und_dev, 2),
        "usd_salidas": round(usd_sal, 2) if ver_costos else None,
        "usd_devoluciones": round(usd_dev, 2) if ver_costos else None,
        "usd_neto": round(usd_sal - usd_dev, 2) if ver_costos else None,
        "lineas_valor_estimado": est_cnt,
    }

    filtros = {
        "canales": [{"codigo": ck, "label": CANAL_LABEL.get(ck, ck)} for ck in CANALES_ORDEN],
        "almacenes": [{"codigo": k, "descripcion": v} for k, v in sorted(alm_opts_map.items())],
        "lineas": sorted(lin_opts_set),
    }

    return filtrados, kpis, por_canal, por_sede, por_dia, por_sku, filtros


@router.get("/listado")
def api_listar_salidas_diarias(
    fecha_desde: str = "",
    fecha_hasta: str = "",
    canal: str = "",
    almacen: str = "",
    linea: str = "",
    tipo_mov: str = Query("todos"),
    q: str = "",
    solo_repuestos: int = Query(1, ge=0, le=1),
    forzar: int = Query(0, ge=0, le=1),
    scope: DataScope = Depends(get_data_scope),
):
    t0 = time.perf_counter()
    hoy = date.today()
    fd = _parse_fecha(fecha_desde, hoy)
    fh = _parse_fecha(fecha_hasta, hoy)
    ver_costos = bool(getattr(scope, "ver_costos", False))
    zj = _zona_jefe(scope)

    try:
        raw_rows = _cargar_raw_salidas_spring(fd, fh, solo_repuestos=bool(solo_repuestos), forzar=bool(forzar))
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"No se pudo consultar salidas diarias en Spring ERP: {exc}")

    filtrados, kpis, por_canal, por_sede, por_dia, por_sku, filtros = _filtrar_y_agregar(
        raw_rows,
        canal=canal,
        almacen=almacen,
        linea=linea,
        tipo_mov=tipo_mov,
        q=q,
        zona_jefe=zj,
        ver_costos=ver_costos,
    )

    items_out = []
    for r in filtrados[:5000]:
        if ver_costos:
            items_out.append(r)
        else:
            cp = dict(r)
            cp.pop("pu_usd", None)
            cp.pop("valorizado_usd", None)
            items_out.append(cp)

    return {
        "ok": True,
        "latency_ms": int((time.perf_counter() - t0) * 1000),
        "fecha_desde": fd.isoformat(),
        "fecha_hasta": fh.isoformat(),
        "ver_costos": ver_costos,
        "solo_repuestos": bool(solo_repuestos),
        "total_disponible": len(filtrados),
        "truncado": len(filtrados) > 5000,
        "kpis": kpis,
        "por_canal": por_canal,
        "por_sede": por_sede,
        "por_dia": por_dia,
        "por_sku": por_sku[:300],
        "filtros": filtros,
        "items": items_out,
    }


@router.get("/exportar-xlsx")
def api_exportar_salidas_diarias_xlsx(
    fecha_desde: str = "",
    fecha_hasta: str = "",
    canal: str = "",
    almacen: str = "",
    linea: str = "",
    tipo_mov: str = Query("todos"),
    q: str = "",
    solo_repuestos: int = Query(1, ge=0, le=1),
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

    hoy = date.today()
    fd = _parse_fecha(fecha_desde, hoy)
    fh = _parse_fecha(fecha_hasta, hoy)
    ver_costos = bool(getattr(scope, "ver_costos", False))
    zj = _zona_jefe(scope)

    raw_rows = _cargar_raw_salidas_spring(fd, fh, solo_repuestos=bool(solo_repuestos), forzar=False)
    filtrados, kpis, por_canal, por_sede, _por_dia, por_sku, _filtros = _filtrar_y_agregar(
        raw_rows,
        canal=canal,
        almacen=almacen,
        linea=linea,
        tipo_mov=tipo_mov,
        q=q,
        zona_jefe=zj,
        ver_costos=ver_costos,
    )

    output = io.BytesIO()
    wb = xlsxwriter.Workbook(output, {"in_memory": True, "strings_to_urls": False})
    fmts = _crear_formatos_corporativos(wb)

    f_hdr = fmts["hdr_center"]
    f_dev = wb.add_format({"font_name": "Calibri", "font_size": 9, "bg_color": "#FFF1F2", "font_color": "#BE123C", "border": 1, "border_color": "#FECDD3", "valign": "vcenter"})
    f_dev_num = wb.add_format({"font_name": "Calibri", "font_size": 9, "bg_color": "#FFF1F2", "font_color": "#BE123C", "border": 1, "border_color": "#FECDD3", "num_format": "#,##0.00", "align": "right", "valign": "vcenter"})
    f_dev_usd = wb.add_format({"font_name": "Calibri", "font_size": 9, "bg_color": "#FFF1F2", "font_color": "#BE123C", "border": 1, "border_color": "#FECDD3", "num_format": "$#,##0.00", "align": "right", "valign": "vcenter"})
    f_ctr = wb.add_format({"font_name": "Calibri", "font_size": 9, "align": "center", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0"})
    f_ctr_z = wb.add_format({"font_name": "Calibri", "font_size": 9, "align": "center", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0", "bg_color": "#F8FAFC"})
    f_txt = wb.add_format({"font_name": "Calibri", "font_size": 9, "align": "left", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0"})
    f_txt_z = wb.add_format({"font_name": "Calibri", "font_size": 9, "align": "left", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0", "bg_color": "#F8FAFC"})
    f_dec = wb.add_format({"font_name": "Calibri", "font_size": 9, "num_format": "#,##0.00", "align": "right", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0"})
    f_dec_z = wb.add_format({"font_name": "Calibri", "font_size": 9, "num_format": "#,##0.00", "align": "right", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0", "bg_color": "#F8FAFC"})
    f_usd = wb.add_format({"font_name": "Calibri", "font_size": 9, "num_format": "$#,##0.00", "align": "right", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0"})
    f_usd_z = wb.add_format({"font_name": "Calibri", "font_size": 9, "num_format": "$#,##0.00", "align": "right", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0", "bg_color": "#F8FAFC"})
    f_tot_t = fmts["tot_txt"]
    f_tot_d = fmts["tot_dec"]
    f_tot_u = fmts["tot_usd"]

    def _init_ws(name: str, color: str, cols: list[tuple[str, int, str]], titulo: str, sub: str, freeze_c: int = 3):
        ws = wb.add_worksheet(name[:31])
        ws.set_tab_color(color)
        ws.hide_gridlines(2)
        for i, (_, w, _) in enumerate(cols):
            ws.set_column(i, i, w)
        _escribir_cabecera_ejecutiva(ws, len(cols), titulo, sub, kpi_banner, fmts)
        ws.set_row(3, 24)
        for i, (cn, _, _) in enumerate(cols):
            ws.write(3, i, cn, f_hdr)
        ws.freeze_panes(4, freeze_c)
        return ws

    sub_txt = f"Rango: {fd.isoformat()} al {fh.isoformat()} | Canal: {canal or 'TODOS'} | Sede/Alm: {almacen or 'TODOS'} | Registros: {len(filtrados):,} | Valorizado costo USD sin IGV (Spring ERP en vivo)"
    kpi_banner = (
        f"Docs: {kpis['total_docs']:,}   ·   SKUs: {kpis['skus_unicos']:,}   ·   "
        f"Salidas: {kpis['und_salidas']:,.2f} und   ·   Devol.: -{kpis['und_devoluciones']:,.2f} und   ·   "
        f"Neto: {kpis['und_netas']:,.2f} und"
        + (f"   ·   Valorizado Neto: ${(kpis['usd_neto'] or 0):,.2f} USD" if ver_costos else "")
    )

    # HOJA 1: DETALLE DIARIO
    cols1 = [
        ("Fecha", 12, "ctr"),
        ("Hora", 8, "ctr"),
        ("Canal", 16, "ctr"),
        ("Mov.", 11, "ctr"),
        ("Tx", 6, "ctr"),
        ("Documento", 14, "ctr"),
        ("Doc. Ref / OT", 15, "ctr"),
        ("Código (SKU)", 18, "txt"),
        ("Nombre del Repuesto", 40, "txt"),
        ("Nro Parte", 18, "txt"),
        ("Línea", 20, "txt"),
        ("Und", 7, "ctr"),
        ("Cantidad Neta", 13, "dec"),
    ]
    if ver_costos:
        cols1.extend([
            ("Costo Unit. USD", 14, "usd"),
            ("Valorizado USD", 15, "usd"),
            ("Base Val.", 10, "ctr"),
        ])
    cols1.extend([
        ("Cód. Almacén", 14, "ctr"),
        ("Sede / Almacén Salida", 28, "txt"),
        ("Zona", 10, "ctr"),
        ("Centro Costo / Área", 24, "txt"),
        ("Cliente / Referencia", 28, "txt"),
        ("Solicitante / Usuario", 22, "txt"),
        ("Observaciones", 34, "txt"),
    ])

    ws1 = _init_ws("Salidas_Diarias_Detalle", "#0F766E", cols1, "Salidas y Ventas Diarias de Repuestos (Todos los Canales)", sub_txt, freeze_c=3)
    r_idx = 4
    rows_xl = filtrados[:30000]
    for idx, it in enumerate(rows_xl):
        z = idx % 2 == 1
        es_d = it["es_devolucion"]
        vals = [
            it["fecha"], it["hora"], it["canal_lbl"], it["tipo_mov"], it["trans_cod"],
            it["doc_label"], it["doc_ref"], it["codigo_repuesto"], it["descripcion_repuesto"],
            it["numero_parte"], it["linea"], it["unidad"], it["cantidad"],
        ]
        if ver_costos:
            vals.extend([it["pu_usd"], it["valorizado_usd"], "Est. Mast" if it["valor_estimado"] else "Contable"])
        vals.extend([
            it["almacen_cod"], it["almacen"], it["zona"], it["cc_desc"],
            it["cliente"], it["solicitante"] or it["usuario"], it["comentario"],
        ])
        for ci, v in enumerate(vals):
            ct = cols1[ci][2]
            if es_d:
                fmt = f_dev_usd if ct == "usd" else (f_dev_num if ct == "dec" else f_dev)
            elif ct == "ctr":
                fmt = f_ctr_z if z else f_ctr
            elif ct == "dec":
                fmt = f_dec_z if z else f_dec
            elif ct == "usd":
                fmt = f_usd_z if z else f_usd
            else:
                fmt = f_txt_z if z else f_txt
            ws1.write(r_idx, ci, v, fmt)
        ws1.set_row(r_idx, 18)
        r_idx += 1

    if rows_xl:
        for ci, (cname, _, ct) in enumerate(cols1):
            if ci == 0:
                ws1.write(r_idx, ci, "TOTAL", f_tot_t)
            elif ci == 8:
                ws1.write(r_idx, ci, f"{len(rows_xl):,} líneas", f_tot_t)
            elif cname == "Cantidad Neta":
                cl = xl_col_to_name(ci)
                ws1.write_formula(r_idx, ci, f"=SUM({cl}5:{cl}{r_idx})", f_tot_d, kpis["und_netas"])
            elif cname == "Valorizado USD":
                cl = xl_col_to_name(ci)
                ws1.write_formula(r_idx, ci, f"=SUM({cl}5:{cl}{r_idx})", f_tot_u, kpis["usd_neto"] or 0.0)
            else:
                ws1.write(r_idx, ci, "", f_tot_t)
        ws1.set_row(r_idx, 22)
    ws1.autofilter(3, 0, max(3, r_idx - 1), len(cols1) - 1)

    # HOJA 2: RESUMEN POR SEDE Y CANAL
    cols2 = [
        ("Cód. Almacén", 15, "ctr"),
        ("Sede / Almacén Salida", 30, "txt"),
        ("Zona", 10, "ctr"),
        ("Docs", 10, "dec"),
        ("Mostrador (Und)", 15, "dec"),
        ("Taller (Und)", 13, "dec"),
        ("PDI (Und)", 12, "dec"),
        ("Siniestros (Und)", 14, "dec"),
        ("Total Und. Netas", 16, "dec"),
    ]
    if ver_costos:
        cols2.append(("Valorizado USD", 16, "usd"))
    ws2 = _init_ws("Resumen_Por_Sede", "#2563EB", cols2, "Resumen de Salidas por Sede / Almacén y Canal", sub_txt, freeze_c=2)
    r2 = 4
    for idx, s in enumerate(por_sede):
        z = idx % 2 == 1
        vals = [s["almacen_cod"], s["almacen"], s["zona"], s["docs"], s["mostrador"], s["taller"], s["pdi"], s["siniestros"], s["und"]]
        if ver_costos:
            vals.append(s["usd"] or 0.0)
        for ci, v in enumerate(vals):
            ct = cols2[ci][2]
            fmt = (f_ctr_z if z else f_ctr) if ct == "ctr" else ((f_dec_z if z else f_dec) if ct == "dec" else ((f_usd_z if z else f_usd) if ct == "usd" else (f_txt_z if z else f_txt)))
            ws2.write(r2, ci, v, fmt)
        ws2.set_row(r2, 18.5)
        r2 += 1
    if por_sede:
        for ci, (cname, _, ct) in enumerate(cols2):
            if ci == 0:
                ws2.write(r2, ci, "TOTAL", f_tot_t)
            elif ct in ("dec", "usd"):
                cl = xl_col_to_name(ci)
                ws2.write_formula(r2, ci, f"=SUM({cl}5:{cl}{r2})", f_tot_u if ct == "usd" else f_tot_d)
            else:
                ws2.write(r2, ci, "", f_tot_t)
    ws2.autofilter(3, 0, max(3, r2 - 1), len(cols2) - 1)

    # HOJA 3: RESUMEN POR SKU
    cols3 = [
        ("Código (SKU)", 18, "txt"),
        ("Nombre del Repuesto", 42, "txt"),
        ("Nro Parte", 18, "txt"),
        ("Línea", 20, "txt"),
        ("Canales", 24, "txt"),
        ("Sedes / Almacenes", 24, "txt"),
        ("Docs", 9, "dec"),
        ("Salidas Und", 13, "dec"),
        ("Devol. Und", 12, "dec"),
        ("Neto Und", 13, "dec"),
    ]
    if ver_costos:
        cols3.append(("Valorizado Neto USD", 17, "usd"))
    ws3 = _init_ws("Resumen_Por_SKU", "#7C3AED", cols3, "Ranking de Repuestos Consumidos / Vendidos", sub_txt, freeze_c=2)
    r3 = 4
    for idx, s in enumerate(por_sku[:2000]):
        z = idx % 2 == 1
        vals = [s["sku"], s["descripcion"], s["nro_parte"], s["linea"], s["canales"], s["sedes"], s["docs"], s["und_sal"], s["und_dev"], s["und_net"]]
        if ver_costos:
            vals.append(s["usd_net"] or 0.0)
        for ci, v in enumerate(vals):
            ct = cols3[ci][2]
            fmt = (f_dec_z if z else f_dec) if ct == "dec" else ((f_usd_z if z else f_usd) if ct == "usd" else (f_txt_z if z else f_txt))
            ws3.write(r3, ci, v, fmt)
        ws3.set_row(r3, 18.5)
        r3 += 1
    if por_sku:
        for ci, (cname, _, ct) in enumerate(cols3):
            if ci == 0:
                ws3.write(r3, ci, "TOTAL", f_tot_t)
            elif cname in ("Salidas Und", "Devol. Und", "Neto Und", "Valorizado Neto USD"):
                cl = xl_col_to_name(ci)
                ws3.write_formula(r3, ci, f"=SUM({cl}5:{cl}{r3})", f_tot_u if ct == "usd" else f_tot_d)
            else:
                ws3.write(r3, ci, "", f_tot_t)
    ws3.autofilter(3, 0, max(3, r3 - 1), len(cols3) - 1)

    wb.close()
    output.seek(0)
    fn_canal = f"_{canal.upper()}" if canal else ""
    fname = f"Salidas_Ventas_Repuestos_{fd.isoformat()}_al_{fh.isoformat()}{fn_canal}.xlsx"
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )
