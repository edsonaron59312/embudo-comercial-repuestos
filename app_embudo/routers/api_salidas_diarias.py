"""Modulo en vivo: Ventas y Salidas Diarias de Repuestos (Mostrador, Taller, PDI, Siniestros, Garantia).

Arquitectura hibrida de maxima exactitud y velocidad:
  - MOSTRADOR (Venta Real Facturada sin IGV):
      Lee `velocimetro_oficial_detalle` (SQLite cache) + lookup PK en Spring ERP `IN_Comprobante`
      para obtener el numero fiscal exacto (ej. FF03-107659, BB41-10, FC03-xxxx).
      Cuadra al centavo con `Facturado Neto` del Tablero General (FA + BV - NC).
      Incluye columna `es_asesor_repuestos` (SI/NO) para conciliar Facturado Neto Zona vs Total.
  - TALLER, PDI, SINIESTROS, GARANTIA, PROYECTOS, OTROS OT:
      Lee en tiempo real Spring ERP (`WH_TransaccionHeader` MEE/MEI + `WH_TransaccionDetalle`).
      Valorizado a costo USD sin IGV (si aun no hay cierre contable del dia, usa costo maestro vigente).

Nota Excel: las columnas numericas (Cantidad, Valor Unit., Valorizado, Costo) se exportan
como NUMERO LIMPIO (`#,##0.00`, sin simbolo `$`) para facilitar sumas, cruces y tablas dinamicas.
"""
from __future__ import annotations

import io
import re
import sqlite3
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from app_embudo.core.security import DataScope, get_data_scope, require_module_or_roles
from app_embudo.core.settings import settings
from app_embudo.integrations.spring_erp import open_spring_connection

router = APIRouter(
    prefix="/api/salidas-diarias",
    tags=["Salidas y Ventas Diarias de Repuestos"],
    dependencies=[
        Depends(
            require_module_or_roles(
                "salidas_diarias",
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
    "TALLER_FACT",
    "TALLER",
    "PDI",
    "SINIESTROS",
    "GARANTIA",
    "PROYECTOS",
    "OTROS OT",
]

CANAL_LABEL = {
    "MOSTRADOR": "Mostrador",
    "TALLER_FACT": "Taller (Facturado)",
    "TALLER": "Taller (OT)",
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


def _clasificar_canal_ot(cc_desc: str, alm_cod: str, comentario: str) -> str:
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


_VEHICULO_SKU_PREFIX = ("BUSTA", "FOTTM", "CAMIO", "VOLQU")
_VEHICULO_DESC_KW = ("BUS TURISTICO", "BUS URBANO", "BUS ESCOLAR", "CHASIS DIESEL", "TRACTO CAMION", "VOLQUETE ", "CAMION BARANDA", "CAMION FURGON")


def _es_no_repuesto(alm_cod: str, linea_cod: str, linea_desc: str, sku: str = "", item_desc: str = "") -> bool:
    a_u = (alm_cod or "").upper()
    lc_u = (linea_cod or "").upper()
    ld_u = (linea_desc or "").upper()
    sk_u = (sku or "").upper()
    id_u = (item_desc or "").upper()
    if a_u in ALMACENES_VEHICULOS_SET or a_u in ALMACENES_INSUMOS_SET or a_u.startswith("HERR"):
        return True
    if lc_u in LINEAS_NO_REPUESTOS_SET:
        return True
    if any(kw in ld_u for kw in ("HERRAMIENTA", "ACTIVO FIJO", "UTILES", "UNIDADES ESPECIALES")):
        return True
    if sk_u and any(sk_u.startswith(p) for p in _VEHICULO_SKU_PREFIX):
        return True
    if id_u and any(kw in id_u for kw in _VEHICULO_DESC_KW):
        return True
    return False


def _cargar_reglas_productos_excluidos() -> list[tuple[str, str]]:
    """Lee reglas_productos_especiales activas con excluir_de_embudo=1 desde config_negocio.db."""
    out = []
    try:
        with sqlite3.connect(settings.db_config, timeout=10) as con:
            for pat, tmatch in con.execute(
                """
                SELECT UPPER(TRIM(COALESCE(patron_producto,''))),
                       UPPER(TRIM(COALESCE(tipo_match,'DESCRIPCION')))
                FROM reglas_productos_especiales
                WHERE activo = 1 AND excluir_de_embudo = 1
                """
            ).fetchall():
                if pat:
                    out.append((pat, tmatch))
    except Exception:
        pass
    return out


def _producto_excluido_por_regla(sku: str, desc: str, reglas: list[tuple[str, str]]) -> bool:
    if not reglas:
        return False
    sk_u = (sku or "").strip().upper()
    ds_u = (desc or "").strip().upper()
    for pat, tmatch in reglas:
        if tmatch == "CODIGO":
            if sk_u == pat:
                return True
        elif tmatch == "CODIGO_CONTIENE":
            if pat in sk_u:
                return True
        else:
            if pat in ds_u or pat in sk_u:
                return True
    return False


def _cargar_reglas_clientes_excluidos() -> list[tuple[str, str, str, str, str]]:
    """Lee reglas_clientes_excluidos activas desde config_negocio.db."""
    out = []
    try:
        with sqlite3.connect(settings.db_config, timeout=10) as con:
            for pat, tmatch, vcod, p_ini, p_fin in con.execute(
                """
                SELECT UPPER(TRIM(COALESCE(patron,''))),
                       UPPER(TRIM(COALESCE(tipo_match,'CONTIENE'))),
                       TRIM(COALESCE(cod_asesor,'')),
                       TRIM(COALESCE(periodo_desde,'')),
                       TRIM(COALESCE(periodo_hasta,''))
                FROM reglas_clientes_excluidos
                WHERE activo = 1
                """
            ).fetchall():
                if pat:
                    out.append((pat, tmatch, vcod, p_ini, p_fin))
    except Exception:
        pass
    return out


def _cliente_excluido_por_regla(
    cli_nom: str, cli_ruc: str, vend_cod: str, fecha_iso: str, reglas: list[tuple[str, str, str, str, str]]
) -> bool:
    if not reglas:
        return False
    per = (fecha_iso or "")[:7]
    blob = f"{cli_nom or ''} {cli_ruc or ''}".upper()
    vc = (vend_cod or "").strip().lstrip("0") or "0"
    for pat, tmatch, r_vcod, p_ini, p_fin in reglas:
        if p_ini and per < p_ini:
            continue
        if p_fin and per > p_fin:
            continue
        if r_vcod and (r_vcod.lstrip("0") or "0") != vc:
            continue
        if tmatch == "EXACTO":
            if (cli_nom or "").strip().upper() == pat or (cli_ruc or "").strip().upper() == pat:
                return True
        elif pat in blob:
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


def _cargar_mostrador_facturado(f_desde: date, f_hasta: date, cur_spring) -> list[dict[str, Any]]:
    """Lee facturas/boletas/NC reales desde `velocimetro_oficial_detalle` y adjunta numero fiscal + almacen."""
    fd_s = f_desde.isoformat()
    fh_s = f_hasta.isoformat()
    rows_vel = []
    rep_ids: set[str] = set()
    try:
        with sqlite3.connect(settings.db_cache, timeout=15) as con:
            try:
                for (cv,) in con.execute("SELECT C_Vendedor FROM dim_asesores_repuestos WHERE C_Vendedor IS NOT NULL").fetchall():
                    s_cv = str(cv or "").replace("C_", "").strip().lstrip("0") or "0"
                    rep_ids.add(s_cv)
            except Exception:
                pass
            rows_vel = con.execute(
                """
                SELECT
                    fecha, fecha_hora, comprobante, tipo_comprobante, doc_fiscal,
                    id_vendedor, vendedor, sucursal, region_mayor,
                    cliente_nombre, cliente_ruc, codigo_repuesto, descripcion_repuesto,
                    cantidad, venta_bruta_usd, notas_credito_usd, venta_neta_usd, costo_usd
                FROM velocimetro_oficial_detalle
                WHERE fecha >= ? AND fecha <= ?
                ORDER BY fecha_hora DESC, comprobante DESC
                """,
                (fd_s, fh_s),
            ).fetchall()
    except Exception:
        return []

    if not rows_vel:
        return []

    # 1. Lookup rapido por PK en IN_Comprobante para numero fiscal exacto (ej. FF03-107659) y pedido ref
    comps = sorted({int(r[2]) for r in rows_vel if r[2] and str(r[2]).strip().isdigit()})
    comp_map: dict[str, tuple[str, str, str]] = {}
    for i in range(0, len(comps), 800):
        chunk = comps[i : i + 800]
        ph = ",".join("?" for _ in chunk)
        try:
            cur_spring.execute(
                f"""
                SELECT
                    C.Comprobante,
                    LTRIM(RTRIM(ISNULL(C.SerieDocumento, ''))),
                    C.NumeroDocumento,
                    LTRIM(RTRIM(ISNULL(C.PedidoReferencia, '')))
                FROM IN_Comprobante C WITH (NOLOCK)
                WHERE C.Comprobante IN ({ph})
                """,
                tuple(chunk),
            )
            for comp_id, serie, num, ped in cur_spring.fetchall():
                num_s = str(int(num)) if num is not None and str(num).replace(".", "", 1).isdigit() else _clean_str(num)
                doc_f = f"{serie}-{num_s}" if serie else num_s
                comp_map[str(comp_id)] = (doc_f, _clean_str(ped), _clean_str(serie))
        except Exception:
            pass

    # 2. Lookup rapido de Linea y Descripcion oficial por SKU (WH_ItemMast)
    skus = sorted({_clean_str(r[11]) for r in rows_vel if _clean_str(r[11])})
    sku_meta: dict[str, tuple[str, str, str]] = {}
    for i in range(0, len(skus), 500):
        chunk = skus[i : i + 500]
        ph = ",".join("?" for _ in chunk)
        try:
            cur_spring.execute(
                f"""
                SELECT
                    LTRIM(RTRIM(m.Item)),
                    LTRIM(RTRIM(ISNULL(m.Linea, ''))),
                    LTRIM(RTRIM(ISNULL(cl.DescripcionLocal, ISNULL(m.Linea, '')))),
                    LTRIM(RTRIM(ISNULL(m.NumeroDeParte, '')))
                FROM WH_ItemMast m WITH (NOLOCK)
                LEFT JOIN WH_ClaseLinea cl WITH (NOLOCK) ON cl.Linea = m.Linea
                WHERE m.Item IN ({ph})
                """,
                tuple(chunk),
            )
            for it_cod, l_cod, l_desc, np in cur_spring.fetchall():
                sku_meta[it_cod.upper()] = (l_cod, l_desc or l_cod or "REPUESTOS", np)
        except Exception:
            pass

    # 3. Lookup rapido de almacen de salida desde IN_ComprobanteDetalle por comprobante+item
    comp_alm_map: dict[tuple[str, str], tuple[str, str]] = {}
    for i in range(0, len(comps), 800):
        chunk = comps[i : i + 800]
        ph = ",".join("?" for _ in chunk)
        try:
            cur_spring.execute(
                f"""
                SELECT
                    CD.Comprobante,
                    LTRIM(RTRIM(ISNULL(CD.Componente, ''))),
                    LTRIM(RTRIM(ISNULL(NULLIF(CD.almacencodigo, ''), ISNULL(CD.Almacen, '')))),
                    LTRIM(RTRIM(ISNULL(a.DescripcionLocal, '')))
                FROM IN_ComprobanteDetalle CD WITH (NOLOCK)
                LEFT JOIN WH_AlmacenMast a WITH (NOLOCK) ON a.AlmacenCodigo = NULLIF(CD.almacencodigo, '')
                WHERE CD.Comprobante IN ({ph})
                """,
                tuple(chunk),
            )
            for comp_id, sku_c, alm_c, alm_d in cur_spring.fetchall():
                if sku_c and alm_c:
                    comp_alm_map[(str(comp_id), sku_c.upper())] = (alm_c, alm_d or alm_c)
        except Exception:
            pass

    reglas_cli = _cargar_reglas_clientes_excluidos()
    out: list[dict[str, Any]] = []
    for r in rows_vel:
        fecha_s = _clean_str(r[0])[:10]
        fh_s = _clean_str(r[1])
        hora_s = fh_s[11:16] if len(fh_s) >= 16 else ""
        comp_id = _clean_str(r[2])
        tipo_c = _clean_str(r[3]).upper() or "FA"
        es_dev = tipo_c == "NC"
        id_vend = _clean_str(r[5]).lstrip("0") or "0"
        es_asesor_rep = id_vend in rep_ids
        vend_nom = _clean_str(r[6])
        suc = _clean_str(r[7]).upper()
        reg_m = _clean_str(r[8]).upper()
        cli_nom = _clean_str(r[9])
        cli_ruc = _clean_str(r[10])
        sku = _clean_str(r[11])
        desc_rep = _clean_str(r[12])
        cant_raw = _to_float(r[13], 0.0)
        cant_abs = abs(cant_raw)
        cant_net = round(-cant_abs if es_dev else cant_abs, 2)
        venta_neta = round(_to_float(r[16], 0.0), 2)
        costo_val = round(_to_float(r[17], 0.0), 2)
        if es_dev and venta_neta > 0:
            venta_neta = -abs(venta_neta)
        if es_dev and costo_val > 0:
            costo_val = -abs(costo_val)
        pu_venta = round(abs(venta_neta) / cant_abs, 4) if cant_abs > 0 else 0.0

        doc_f, ped_ref, _ = comp_map.get(comp_id, (_clean_str(r[4]) or comp_id, "", ""))
        nro_factura = f"{tipo_c}-{doc_f}" if doc_f else comp_id
        alm_cod, alm_desc = comp_alm_map.get((comp_id, sku.upper()), (suc or "LIMA", suc or "LIMA"))
        l_cod, l_desc, nro_parte = sku_meta.get(sku.upper(), ("", "REPUESTOS", ""))
        zona = reg_m if reg_m in ("CENTRO", "NORTE", "SUR") else _normalizar_zona_almacen(alm_cod, alm_desc, reg_m)

        # Separar facturacion directa de TALLER (TALLER_LIMA, TALLER_AQP, TALLER_TRUJILLO) de MOSTRADOR puro
        es_taller_fact = (not es_asesor_rep) and ("TALLER" in vend_nom.upper())
        canal_k = "TALLER_FACT" if es_taller_fact else "MOSTRADOR"
        excluido_regla = _cliente_excluido_por_regla(cli_nom, cli_ruc, id_vend, fecha_s, reglas_cli)

        out.append({
            "fecha": fecha_s,
            "hora": hora_s,
            "trans_cod": tipo_c,
            "tipo_mov": "DEVOLUCION" if es_dev else "VENTA",
            "es_devolucion": es_dev,
            "doc_label": nro_factura,
            "nro_factura": nro_factura,
            "comprobante_id": comp_id,
            "doc_ref": ped_ref,
            "canal": canal_k,
            "canal_lbl": CANAL_LABEL.get(canal_k, canal_k),
            "almacen_cod": alm_cod,
            "almacen": alm_desc,
            "zona": zona,
            "unidad_negocio": suc or zona,
            "cc_cod": "",
            "cc_desc": "Taller Facturado" if es_taller_fact else "Venta Mostrador",
            "cliente": cli_nom,
            "solicitante": vend_nom,
            "usuario": vend_nom,
            "es_asesor_repuestos": es_asesor_rep,
            "excluido_regla": excluido_regla,
            "comentario": f"RUC: {cli_ruc}" if cli_ruc else "",
            "codigo_repuesto": sku,
            "descripcion_repuesto": desc_rep,
            "numero_parte": nro_parte,
            "linea_cod": l_cod,
            "linea": l_desc,
            "unidad": "UND",
            "cantidad": cant_net,
            "cantidad_abs": round(cant_abs, 2),
            "pu_usd": pu_venta,
            "valorizado_usd": venta_neta,
            "costo_usd": costo_val,
            "valor_estimado": False,
            "base_valor": "Venta Facturada",
        })
    return out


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

        # 1. MOSTRADOR: facturas/boletas/NC exactas (cuadra con Facturado Neto del Tablero General)
        reglas_prod_exc = _cargar_reglas_productos_excluidos()
        rows_mos = _cargar_mostrador_facturado(f_desde, f_hasta, cur)
        if solo_repuestos:
            rows_mos = [
                r for r in rows_mos
                if not _es_no_repuesto(r["almacen_cod"], r["linea_cod"], r["linea"], r["codigo_repuesto"], r["descripcion_repuesto"])
                and not r.get("excluido_regla")
                and not _producto_excluido_por_regla(r["codigo_repuesto"], r["descripcion_repuesto"], reglas_prod_exc)
            ]
        rows_out.extend(rows_mos)

        # 2. TALLER / PDI / SINIESTROS / GARANTIA / PROYECTOS: salidas internas MEE y devoluciones MEI
        sql_ot = """
            SELECT
                CAST(h.FechaDocumento AS DATE) AS FechaDoc,
                h.FechaDocumento AS FechaHora,
                LTRIM(RTRIM(ISNULL(h.TransaccionCodigo, ''))) AS TC,
                LTRIM(RTRIM(ISNULL(h.TipoDocumento, ''))) AS TipoDoc,
                LTRIM(RTRIM(ISNULL(h.NumeroDocumento, ''))) AS NroDoc,
                LTRIM(RTRIM(ISNULL(h.AlmacenCodigo, ''))) AS AlmCod,
                LTRIM(RTRIM(ISNULL(ao.DescripcionLocal, ISNULL(h.AlmacenCodigo, '')))) AS AlmDesc,
                LTRIM(RTRIM(ISNULL(ao.AlmacenRegion, ''))) AS AlmReg,
                LTRIM(RTRIM(ISNULL(h.UnidadNegocio, ''))) AS UnidNeg,
                LTRIM(RTRIM(ISNULL(h.CentroCostoConsumo, ''))) AS CCCod,
                LTRIM(RTRIM(ISNULL(cc.LocalName, ''))) AS CCDesc,
                LTRIM(RTRIM(ISNULL(h.ReferenciaTipoDocumento, ''))) AS RefTipo,
                LTRIM(RTRIM(ISNULL(h.ReferenciaNumeroDocumento, ''))) AS RefNro,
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
            LEFT JOIN PersonaMast p_sol WITH (NOLOCK) ON p_sol.Persona = h.SolicitadoPor
            WHERE h.FechaDocumento >= ?
              AND h.FechaDocumento < ?
              AND ISNULL(h.Estado, '') <> 'AN'
              AND h.TransaccionCodigo IN ('MEE', 'MEI')
              AND ISNULL(d.Cantidad, 0) <> 0
            ORDER BY h.FechaDocumento DESC, h.NumeroDocumento DESC, d.Secuencia ASC
        """
        cur.execute(sql_ot, (f_desde_s, f_hasta_excl_s))
        for r in cur.fetchall():
            alm_cod = _clean_str(r[5])
            linea_cod = _clean_str(r[19])
            linea_desc = _clean_str(r[20]) or linea_cod or "SIN LINEA"
            if solo_repuestos and (
                _es_no_repuesto(alm_cod, linea_cod, linea_desc, _clean_str(r[16]), _clean_str(r[17]))
                or _producto_excluido_por_regla(_clean_str(r[16]), _clean_str(r[17]), reglas_prod_exc)
            ):
                continue

            tc = _clean_str(r[2]).upper()
            es_dev = tc == "MEI"
            signo = -1.0 if es_dev else 1.0
            cant_abs = abs(_to_float(r[22], 0.0))
            cant_net = round(cant_abs * signo, 2)

            pu_tx = abs(_to_float(r[23], 0.0))
            tot_tx = abs(_to_float(r[24], 0.0))
            pu_mast = abs(_to_float(r[25], 0.0))
            if tot_tx > 0:
                pu_eff = pu_tx if pu_tx > 0 else (tot_tx / cant_abs if cant_abs > 0 else 0.0)
                val_abs = tot_tx
                val_est = False
                base_val = "Costo Contable"
            else:
                pu_eff = pu_mast
                val_abs = cant_abs * pu_mast
                val_est = pu_mast > 0
                base_val = "Est. Maestro" if val_est else "Sin Costo"
            val_net = round(val_abs * signo, 2)

            alm_desc = _clean_str(r[6]) or alm_cod
            alm_reg = _clean_str(r[7])
            cc_desc = _clean_str(r[10])
            comentario = re.sub(r"\s+", " ", _clean_str(r[15]))
            canal = _clasificar_canal_ot(cc_desc, alm_cod, comentario)
            zona = _normalizar_zona_almacen(alm_cod, alm_desc, alm_reg)

            ref_tipo = _clean_str(r[11])
            ref_nro = _clean_str(r[12])
            doc_ref = f"{ref_tipo}-{ref_nro}" if ref_nro else ""
            doc_lbl = f"{_clean_str(r[3])}-{_clean_str(r[4])}"
            f_dt = r[1]
            hora_txt = f_dt.strftime("%H:%M") if hasattr(f_dt, "strftime") else ""

            rows_out.append({
                "fecha": _fmt_date(r[0]),
                "hora": hora_txt,
                "trans_cod": tc,
                "tipo_mov": "DEVOLUCION" if es_dev else "SALIDA",
                "es_devolucion": es_dev,
                "doc_label": doc_lbl,
                "nro_factura": "",
                "comprobante_id": "",
                "doc_ref": doc_ref,
                "canal": canal,
                "canal_lbl": CANAL_LABEL.get(canal, canal),
                "almacen_cod": alm_cod,
                "almacen": alm_desc,
                "zona": zona,
                "unidad_negocio": _clean_str(r[8]).upper() or zona,
                "cc_cod": _clean_str(r[9]),
                "cc_desc": cc_desc,
                "cliente": "",
                "solicitante": _clean_str(r[13]),
                "usuario": _clean_str(r[14]),
                "es_asesor_repuestos": False,
                "comentario": comentario[:180],
                "codigo_repuesto": _clean_str(r[16]),
                "descripcion_repuesto": _clean_str(r[17]),
                "numero_parte": _clean_str(r[18]),
                "linea_cod": linea_cod,
                "linea": linea_desc,
                "unidad": _clean_str(r[21]) or "UND",
                "cantidad": cant_net,
                "cantidad_abs": round(cant_abs, 2),
                "pu_usd": round(pu_eff, 4),
                "valorizado_usd": val_net,
                "costo_usd": val_net,
                "valor_estimado": val_est,
                "base_valor": base_val,
            })
    finally:
        conn.close()

    rows_out.sort(key=lambda r: (r["fecha"], r["hora"], r["nro_factura"] or r["doc_label"]), reverse=True)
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
    solo_asesores_rep: bool = False,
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

    # Conciliacion global de Mostrador (independiente del filtro de canal para mostrar siempre el cuadre)
    mos_total_usd = sum(r["valorizado_usd"] for r in base if r["canal"] == "MOSTRADOR")
    mos_ases_usd = sum(r["valorizado_usd"] for r in base if r["canal"] == "MOSTRADOR" and r.get("es_asesor_repuestos"))
    mos_otros_usd = mos_total_usd - mos_ases_usd

    alm_opts_map: dict[str, str] = {}
    lin_opts_set: set[str] = set()
    for r in base:
        if r["almacen_cod"]:
            alm_opts_map[r["almacen_cod"]] = r["almacen"]
        if r["linea"]:
            lin_opts_set.add(r["linea"])

    # Base sin filtro de canal -> alimenta la Tabla Global de Segmentacion (siempre muestra todos los canales)
    base_sin_canal: list[dict[str, Any]] = []
    filtrados: list[dict[str, Any]] = []
    for r in base:
        if a_f and r["almacen_cod"].upper() != a_f:
            continue
        if l_f and r["linea"].upper() != l_f:
            continue
        if tm_f == "salidas" and r["es_devolucion"]:
            continue
        if tm_f == "devoluciones" and not r["es_devolucion"]:
            continue
        if solo_asesores_rep and r["canal"] == "MOSTRADOR" and not r.get("es_asesor_repuestos"):
            continue
        if q_f:
            hay = (
                f"{r['codigo_repuesto']} {r['descripcion_repuesto']} {r['numero_parte']} "
                f"{r['linea']} {r['nro_factura']} {r['comprobante_id']} {r['doc_label']} {r['doc_ref']} "
                f"{r['almacen_cod']} {r['almacen']} {r['cc_desc']} {r['cliente']} {r['solicitante']} {r['comentario']}"
            ).lower()
            if q_f not in hay:
                continue
        base_sin_canal.append(r)
        if c_f and r["canal"] != c_f:
            continue
        filtrados.append(r)

    # Tabla Global de Segmentacion por Canal (sobre base_sin_canal)
    g_acc: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"docs": set(), "skus": set(), "lineas": 0, "und_sal": 0.0, "und_dev": 0.0, "und": 0.0, "val": 0.0, "costo": 0.0}
    )
    g_docs_all: set[str] = set()
    g_skus_all: set[str] = set()
    for r in base_sin_canal:
        ck = r["canal"]
        gb = g_acc[ck]
        dk_doc = r["nro_factura"] or r["doc_label"]
        gb["docs"].add(dk_doc)
        g_docs_all.add(dk_doc)
        if r["codigo_repuesto"]:
            gb["skus"].add(r["codigo_repuesto"])
            g_skus_all.add(r["codigo_repuesto"])
        gb["lineas"] += 1
        if r["es_devolucion"]:
            gb["und_dev"] += r["cantidad_abs"]
        else:
            gb["und_sal"] += r["cantidad_abs"]
        gb["und"] += r["cantidad"]
        gb["val"] += r["valorizado_usd"]
        gb["costo"] += r["costo_usd"]

    g_tot_und = sum(v["und"] for v in g_acc.values())
    g_tot_val = sum(v["val"] for v in g_acc.values())
    g_tot_costo = sum(v["costo"] for v in g_acc.values())
    g_tot_lineas = sum(v["lineas"] for v in g_acc.values())
    g_tot_sal = sum(v["und_sal"] for v in g_acc.values())
    g_tot_dev = sum(v["und_dev"] for v in g_acc.values())

    resumen_global_canales = []
    for ck in CANALES_ORDEN:
        if ck not in g_acc:
            continue
        v = g_acc[ck]
        es_fact = ck in ("MOSTRADOR", "TALLER_FACT")
        resumen_global_canales.append({
            "canal": ck,
            "label": CANAL_LABEL.get(ck, ck),
            "base_tipo": "Venta Fact. (sin IGV)" if es_fact else "Costo OT (MEE−MEI)",
            "docs": len(v["docs"]),
            "skus": len(v["skus"]),
            "lineas": v["lineas"],
            "und_sal": round(v["und_sal"], 2),
            "und_dev": round(v["und_dev"], 2),
            "und": round(v["und"], 2),
            "pct_und": round(v["und"] * 100.0 / g_tot_und, 1) if g_tot_und > 0 else 0.0,
            "val_usd": round(v["val"], 2) if ver_costos else None,
            "costo_usd": round(v["costo"], 2) if ver_costos else None,
            "pct_costo": round(v["costo"] * 100.0 / g_tot_costo, 1) if (ver_costos and g_tot_costo > 0) else 0.0,
        })

    total_global_canales = {
        "docs": len(g_docs_all),
        "skus": len(g_skus_all),
        "lineas": g_tot_lineas,
        "und_sal": round(g_tot_sal, 2),
        "und_dev": round(g_tot_dev, 2),
        "und": round(g_tot_und, 2),
        "val_usd": round(g_tot_val, 2) if ver_costos else None,
        "costo_usd": round(g_tot_costo, 2) if ver_costos else None,
    }

    docs_set: set[str] = set()
    skus_set: set[str] = set()
    und_sal = 0.0
    und_dev = 0.0
    usd_sal = 0.0
    usd_dev = 0.0
    costo_net = 0.0
    est_cnt = 0

    por_canal_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"docs": set(), "lineas": 0, "und": 0.0, "usd": 0.0, "costo": 0.0, "dev_und": 0.0})
    por_sede_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"almacen": "", "zona": "", "docs": set(), "und": 0.0, "usd": 0.0, "costo": 0.0, "mostrador": 0.0, "taller": 0.0, "pdi": 0.0, "siniestros": 0.0})
    por_dia_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {"mostrador": 0.0, "taller": 0.0, "pdi": 0.0, "siniestros": 0.0, "otros": 0.0, "und": 0.0, "usd": 0.0})
    por_sku_acc: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "sku": "", "descripcion": "", "nro_parte": "", "linea": "", "unidad": "UND",
        "canales": set(), "sedes": set(), "docs": set(),
        "und_sal": 0.0, "und_dev": 0.0, "und_net": 0.0, "usd_net": 0.0, "costo_net": 0.0,
    })

    for r in filtrados:
        docs_set.add(r["nro_factura"] or r["doc_label"])
        sk = r["codigo_repuesto"]
        if sk:
            skus_set.add(sk)
        if r["es_devolucion"]:
            und_dev += r["cantidad_abs"]
            usd_dev += abs(r["valorizado_usd"])
        else:
            und_sal += r["cantidad_abs"]
            usd_sal += abs(r["valorizado_usd"])
        costo_net += r["costo_usd"]
        if r["valor_estimado"]:
            est_cnt += 1

        ck = r["canal"]
        bc = por_canal_acc[ck]
        bc["docs"].add(r["nro_factura"] or r["doc_label"])
        bc["lineas"] += 1
        bc["und"] += r["cantidad"]
        bc["usd"] += r["valorizado_usd"]
        bc["costo"] += r["costo_usd"]
        if r["es_devolucion"]:
            bc["dev_und"] += r["cantidad_abs"]

        ak = r["almacen_cod"]
        bs = por_sede_acc[ak]
        bs["almacen"] = r["almacen"]
        bs["zona"] = r["zona"]
        bs["docs"].add(r["nro_factura"] or r["doc_label"])
        bs["und"] += r["cantidad"]
        bs["usd"] += r["valorizado_usd"]
        bs["costo"] += r["costo_usd"]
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
            bsk["docs"].add(r["nro_factura"] or r["doc_label"])
            if r["es_devolucion"]:
                bsk["und_dev"] += r["cantidad_abs"]
            else:
                bsk["und_sal"] += r["cantidad_abs"]
            bsk["und_net"] += r["cantidad"]
            bsk["usd_net"] += r["valorizado_usd"]
            bsk["costo_net"] += r["costo_usd"]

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
            "costo_usd": round(v["costo"], 2) if ver_costos else None,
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
                "costo_usd": round(v["costo"], 2) if ver_costos else None,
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
                "costo_net": round(v["costo_net"], 2) if ver_costos else None,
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
        "costo_neto_usd": round(costo_net, 2) if ver_costos else None,
        "mostrador_asesores_rep_usd": round(mos_ases_usd, 2) if ver_costos else None,
        "mostrador_otros_usd": round(mos_otros_usd, 2) if ver_costos else None,
        "mostrador_total_usd": round(mos_total_usd, 2) if ver_costos else None,
        "lineas_valor_estimado": est_cnt,
        "resumen_global_canales": resumen_global_canales,
        "total_global_canales": total_global_canales,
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
    solo_asesores_rep: int = Query(0, ge=0, le=1),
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
        solo_asesores_rep=bool(solo_asesores_rep),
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
            cp.pop("costo_usd", None)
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
    solo_asesores_rep: int = Query(0, ge=0, le=1),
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
        solo_asesores_rep=bool(solo_asesores_rep),
        q=q,
        zona_jefe=zj,
        ver_costos=ver_costos,
    )

    output = io.BytesIO()
    wb = xlsxwriter.Workbook(output, {"in_memory": True, "strings_to_urls": False})
    fmts = _crear_formatos_corporativos(wb)

    # Formatos NUMERICOS LIMPIOS (sin simbolo '$' en la celda, tal como solicito el usuario)
    f_hdr = fmts["hdr_center"]
    f_ctr = wb.add_format({"font_name": "Calibri", "font_size": 9, "align": "center", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0"})
    f_ctr_z = wb.add_format({"font_name": "Calibri", "font_size": 9, "align": "center", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0", "bg_color": "#F8FAFC"})
    f_txt = wb.add_format({"font_name": "Calibri", "font_size": 9, "align": "left", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0"})
    f_txt_z = wb.add_format({"font_name": "Calibri", "font_size": 9, "align": "left", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0", "bg_color": "#F8FAFC"})
    f_num = wb.add_format({"font_name": "Calibri", "font_size": 9, "num_format": "#,##0.00", "align": "right", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0"})
    f_num_z = wb.add_format({"font_name": "Calibri", "font_size": 9, "num_format": "#,##0.00", "align": "right", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0", "bg_color": "#F8FAFC"})
    f_num_4 = wb.add_format({"font_name": "Calibri", "font_size": 9, "num_format": "#,##0.0000", "align": "right", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0"})
    f_num_4z = wb.add_format({"font_name": "Calibri", "font_size": 9, "num_format": "#,##0.0000", "align": "right", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0", "bg_color": "#F8FAFC"})
    f_dev = wb.add_format({"font_name": "Calibri", "font_size": 9, "bg_color": "#FFF1F2", "font_color": "#BE123C", "border": 1, "border_color": "#FECDD3", "valign": "vcenter"})
    f_dev_c = wb.add_format({"font_name": "Calibri", "font_size": 9, "bg_color": "#FFF1F2", "font_color": "#BE123C", "border": 1, "border_color": "#FECDD3", "align": "center", "valign": "vcenter"})
    f_dev_n = wb.add_format({"font_name": "Calibri", "font_size": 9, "bg_color": "#FFF1F2", "font_color": "#BE123C", "border": 1, "border_color": "#FECDD3", "num_format": "#,##0.00", "align": "right", "valign": "vcenter"})
    f_tot_t = fmts["tot_txt"]
    f_tot_n = wb.add_format({"font_name": "Calibri", "font_size": 10, "bold": True, "font_color": "#0B192C", "bg_color": "#E0F2FE", "num_format": "#,##0.00", "align": "right", "top": 1, "top_color": "#074F69", "bottom": 6, "bottom_color": "#074F69", "valign": "vcenter"})

    sub_txt = f"Rango: {fd.isoformat()} al {fh.isoformat()} | Canal: {canal or 'TODOS'} | Sede/Alm: {almacen or 'TODOS'} | Registros: {len(filtrados):,} | Valores en USD sin IGV (formato numerico limpio)"
    kpi_banner = (
        f"Docs: {kpis['total_docs']:,}   ·   SKUs: {kpis['skus_unicos']:,}   ·   "
        f"Und Netas: {kpis['und_netas']:,.2f}"
        + (f"   ·   Mostrador Asesores Rep.: {(kpis['mostrador_asesores_rep_usd'] or 0):,.2f}   ·   Mostrador Total: {(kpis['mostrador_total_usd'] or 0):,.2f}   ·   Total General: {(kpis['usd_neto'] or 0):,.2f}" if ver_costos else "")
    )

    def _init_ws(name: str, color: str, cols: list[tuple[str, int, str]], titulo: str, freeze_c: int = 3):
        ws = wb.add_worksheet(name[:31])
        ws.set_tab_color(color)
        ws.hide_gridlines(2)
        for i, (_, w, _) in enumerate(cols):
            ws.set_column(i, i, w)
        _escribir_cabecera_ejecutiva(ws, len(cols), titulo, sub_txt, kpi_banner, fmts)
        ws.set_row(3, 25)
        for i, (cn, _, _) in enumerate(cols):
            ws.write(3, i, cn, f_hdr)
        ws.freeze_panes(4, freeze_c)
        return ws

    # HOJA 1: DETALLE COMPLETO DE ITEMS + NRO FACTURA (SKUs y Docs forzados a TEXTO para no formatear 5491994 -> 5,491,994)
    f_pct = wb.add_format({"font_name": "Calibri", "font_size": 9, "num_format": "0.0%", "align": "right", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0"})
    f_pct_z = wb.add_format({"font_name": "Calibri", "font_size": 9, "num_format": "0.0%", "align": "right", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0", "bg_color": "#F8FAFC"})
    f_tot_p = wb.add_format({"font_name": "Calibri", "font_size": 10, "bold": True, "font_color": "#0B192C", "bg_color": "#E0F2FE", "num_format": "0.0%", "align": "right", "top": 1, "top_color": "#074F69", "bottom": 6, "bottom_color": "#074F69", "valign": "vcenter"})
    f_int = wb.add_format({"font_name": "Calibri", "font_size": 9, "num_format": "#,##0", "align": "right", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0"})
    f_int_z = wb.add_format({"font_name": "Calibri", "font_size": 9, "num_format": "#,##0", "align": "right", "valign": "vcenter", "border": 1, "border_color": "#E2E8F0", "bg_color": "#F8FAFC"})
    f_tot_i = wb.add_format({"font_name": "Calibri", "font_size": 10, "bold": True, "font_color": "#0B192C", "bg_color": "#E0F2FE", "num_format": "#,##0", "align": "right", "top": 1, "top_color": "#074F69", "bottom": 6, "bottom_color": "#074F69", "valign": "vcenter"})

    cols1 = [
        ("Fecha", 11, "str_c"),
        ("Hora", 7, "str_c"),
        ("Canal", 17, "str_c"),
        ("Mov.", 11, "str_c"),
        ("Tipo", 6, "str_c"),
        ("Nro Factura / Comp.", 17, "str_c"),
        ("ID Comp.", 10, "str_c"),
        ("Doc. Ref / Pedido / OT", 18, "str_c"),
        ("Código (SKU)", 18, "str"),
        ("Nombre del Repuesto", 42, "str"),
        ("Nro Parte", 17, "str"),
        ("Línea", 20, "str"),
        ("Cantidad Neta", 13, "num"),
    ]
    if ver_costos:
        cols1.extend([
            ("Valor Unit.", 12, "num4"),
            ("Valorizado Neto", 15, "num"),
            ("Costo USD", 13, "num"),
            ("Margen USD", 13, "num"),
            ("Base Valor.", 15, "str_c"),
        ])
    cols1.extend([
        ("Cód. Sede/Alm", 14, "str_c"),
        ("Sede / Almacén Salida", 27, "str"),
        ("Zona", 10, "str_c"),
        ("Asesor Rep.?", 11, "str_c"),
        ("Vendedor / Solicitante", 24, "str"),
        ("Cliente / Área", 30, "str"),
        ("Observaciones", 30, "str"),
    ])

    def _w_cell(ws, r, c, v, ct, z=False, es_d=False):
        if ct in ("num", "num4", "int", "pct"):
            if es_d:
                fmt = f_dev_n if ct in ("num", "num4") else f_dev_c
            elif ct == "num":
                fmt = f_num_z if z else f_num
            elif ct == "num4":
                fmt = f_num_4z if z else f_num_4
            elif ct == "int":
                fmt = f_int_z if z else f_int
            else:
                fmt = f_pct_z if z else f_pct
            ws.write_number(r, c, float(v or 0.0), fmt)
        else:
            if es_d:
                fmt = f_dev_c if ct == "str_c" else f_dev
            else:
                fmt = (f_ctr_z if z else f_ctr) if ct == "str_c" else (f_txt_z if z else f_txt)
            ws.write_string(r, c, str("" if v is None else v), fmt)

    ws1 = _init_ws("Detalle_Items", "#0F766E", cols1, "Detalle Diario de Ventas y Salidas por Ítem (Con Factura)", freeze_c=6)
    r_idx = 4
    rows_xl = filtrados[:30000]
    for idx, it in enumerate(rows_xl):
        z = idx % 2 == 1
        es_d = it["es_devolucion"]
        es_fact = it["canal"] in ("MOSTRADOR", "TALLER_FACT")
        mg_u = round(float(it["valorizado_usd"]) - float(it["costo_usd"]), 2) if es_fact else 0.0
        vals = [
            it["fecha"], it["hora"], it["canal_lbl"], it["tipo_mov"], it["trans_cod"],
            it["nro_factura"] or it["doc_label"], it["comprobante_id"], it["doc_ref"],
            it["codigo_repuesto"], it["descripcion_repuesto"], it["numero_parte"], it["linea"],
            float(it["cantidad"]),
        ]
        if ver_costos:
            vals.extend([
                float(it["pu_usd"]),
                float(it["valorizado_usd"]),
                float(it["costo_usd"]),
                mg_u,
                it.get("base_valor", ""),
            ])
        vals.extend([
            it["almacen_cod"], it["almacen"], it["zona"],
            "SI" if it.get("es_asesor_repuestos") else ("NO" if it["canal"] == "MOSTRADOR" else "-"),
            it["solicitante"] or it["usuario"],
            it["cliente"] or it["cc_desc"],
            it["comentario"],
        ])
        for ci, v in enumerate(vals):
            _w_cell(ws1, r_idx, ci, v, cols1[ci][2], z=z, es_d=es_d)
        ws1.set_row(r_idx, 18)
        r_idx += 1

    if rows_xl:
        for ci, (cname, _, ct) in enumerate(cols1):
            if ci == 0:
                ws1.write(r_idx, ci, "TOTAL", f_tot_t)
            elif ci == 9:
                ws1.write(r_idx, ci, f"{len(rows_xl):,} líneas", f_tot_t)
            elif cname in ("Cantidad Neta", "Valorizado Neto", "Costo USD", "Margen USD"):
                cl = xl_col_to_name(ci)
                ws1.write_formula(r_idx, ci, f"=SUM({cl}5:{cl}{r_idx})", f_tot_n)
            else:
                ws1.write(r_idx, ci, "", f_tot_t)
        ws1.set_row(r_idx, 22)
    ws1.autofilter(3, 0, max(3, r_idx - 1), len(cols1) - 1)

    # HOJA 2: RESUMEN POR FACTURA / DOCUMENTO (1 fila por FA / BV / NC / Guía OT)
    fac_acc: dict[str, dict[str, Any]] = {}
    for it in filtrados:
        fk = it["nro_factura"] or it["doc_label"]
        if fk not in fac_acc:
            fac_acc[fk] = {
                "fecha": it["fecha"], "hora": it["hora"], "canal": it["canal"], "canal_lbl": it["canal_lbl"],
                "tipo": it["trans_cod"], "mov": it["tipo_mov"], "es_dev": it["es_devolucion"],
                "doc": fk, "comp_id": it["comprobante_id"], "doc_ref": it["doc_ref"],
                "almacen_cod": it["almacen_cod"], "almacen": it["almacen"], "zona": it["zona"],
                "asesor_rep": "SI" if it.get("es_asesor_repuestos") else ("NO" if it["canal"] == "MOSTRADOR" else "-"),
                "vendedor": it["solicitante"] or it["usuario"],
                "cliente": it["cliente"] or it["cc_desc"],
                "lineas": 0, "skus": set(), "und": 0.0, "val": 0.0, "costo": 0.0,
            }
        b = fac_acc[fk]
        b["lineas"] += 1
        if it["codigo_repuesto"]:
            b["skus"].add(it["codigo_repuesto"])
        b["und"] += float(it["cantidad"])
        b["val"] += float(it["valorizado_usd"])
        b["costo"] += float(it["costo_usd"])

    fac_rows = sorted(fac_acc.values(), key=lambda x: (x["fecha"], x["hora"], x["doc"]), reverse=True)
    cols_f = [
        ("Fecha", 11, "str_c"), ("Hora", 7, "str_c"), ("Canal", 17, "str_c"), ("Tipo", 6, "str_c"),
        ("Nro Factura / Doc", 18, "str_c"), ("ID Comp.", 10, "str_c"), ("Doc. Ref / OT", 18, "str_c"),
        ("Sede / Almacén", 15, "str_c"), ("Zona", 9, "str_c"), ("Asesor Rep.?", 11, "str_c"),
        ("Vendedor / Solicitante", 24, "str"), ("Cliente / Área", 30, "str"),
        ("Ítems", 8, "int"), ("SKUs", 8, "int"), ("Und. Netas", 12, "num"),
    ]
    if ver_costos:
        cols_f.extend([
            ("Valorizado Neto", 15, "num"), ("Costo USD", 14, "num"),
            ("Margen USD", 13, "num"), ("% Margen", 10, "pct"),
        ])
    ws_f = _init_ws("Resumen_Por_Factura", "#0891B2", cols_f, "Resumen Ejecutivo por Factura / Boleta / NC / Guía OT", freeze_c=5)
    rf = 4
    for idx, b in enumerate(fac_rows):
        z = idx % 2 == 1
        es_fact = b["canal"] in ("MOSTRADOR", "TALLER_FACT")
        mg_f = (b["val"] - b["costo"]) if es_fact else 0.0
        pct_f = (mg_f / b["val"]) if (es_fact and abs(b["val"]) > 0.01) else 0.0
        vals = [
            b["fecha"], b["hora"], b["canal_lbl"], b["tipo"], b["doc"], b["comp_id"], b["doc_ref"],
            b["almacen_cod"], b["zona"], b["asesor_rep"], b["vendedor"], b["cliente"],
            b["lineas"], len(b["skus"]), round(b["und"], 2),
        ]
        if ver_costos:
            vals.extend([round(b["val"], 2), round(b["costo"], 2), round(mg_f, 2), pct_f])
        for ci, v in enumerate(vals):
            _w_cell(ws_f, rf, ci, v, cols_f[ci][2], z=z, es_d=b["es_dev"])
        ws_f.set_row(rf, 18.5)
        rf += 1
    if fac_rows:
        for ci, (cname, _, ct) in enumerate(cols_f):
            if ci == 0:
                ws_f.write(rf, ci, "TOTAL", f_tot_t)
            elif ci == 4:
                ws_f.write(rf, ci, f"{len(fac_rows):,} docs", f_tot_t)
            elif cname in ("Ítems", "SKUs"):
                cl = xl_col_to_name(ci)
                ws_f.write_formula(rf, ci, f"=SUM({cl}5:{cl}{rf})", f_tot_i)
            elif cname in ("Und. Netas", "Valorizado Neto", "Costo USD", "Margen USD"):
                cl = xl_col_to_name(ci)
                ws_f.write_formula(rf, ci, f"=SUM({cl}5:{cl}{rf})", f_tot_n)
            else:
                ws_f.write(rf, ci, "", f_tot_t)
        ws_f.set_row(rf, 22)
    ws_f.autofilter(3, 0, max(3, rf - 1), len(cols_f) - 1)

    # HOJA 3: CUADRE MOSTRADOR (FACTURADO NETO) Y CANALES
    cols_c = [("Canal / Concepto", 36, "str"), ("Docs", 10, "int"), ("Líneas", 10, "int"), ("Und. Netas", 14, "num")]
    if ver_costos:
        cols_c.extend([("Valorizado Neto (Num)", 20, "num"), ("Costo USD (Num)", 17, "num")])
    cols_c.append(("Nota", 42, "str"))
    ws_c = _init_ws("Cuadre_Mostrador_y_Canales", "#0284C7", cols_c, "Cuadre Ejecutivo: Mostrador (Facturado Neto) y Salidas Internas", freeze_c=1)
    rc = 4
    base_all = raw_rows if not zj else [r for r in raw_rows if r["zona"] == zj]
    mos_si_rows = [r for r in base_all if r["canal"] == "MOSTRADOR" and r.get("es_asesor_repuestos")]
    mos_no_rows = [r for r in base_all if r["canal"] == "MOSTRADOR" and not r.get("es_asesor_repuestos")]

    def _w_cuadre(lbl: str, subset: list[dict], nota: str, bold: bool = False):
        nonlocal rc
        docs_n = len({r["nro_factura"] or r["doc_label"] for r in subset})
        und_n = round(sum(r["cantidad"] for r in subset), 2)
        val_n = round(sum(r["valorizado_usd"] for r in subset), 2)
        cos_n = round(sum(r["costo_usd"] for r in subset), 2)
        ft = f_tot_t if bold else f_txt
        fi = f_tot_i if bold else f_int
        fn = f_tot_n if bold else f_num
        ws_c.write_string(rc, 0, lbl, ft)
        ws_c.write_number(rc, 1, docs_n, fi)
        ws_c.write_number(rc, 2, len(subset), fi)
        ws_c.write_number(rc, 3, und_n, fn)
        ci_n = 4
        if ver_costos:
            ws_c.write_number(rc, 4, val_n, fn)
            ws_c.write_number(rc, 5, cos_n, fn)
            ci_n = 6
        ws_c.write_string(rc, ci_n, nota, ft)
        ws_c.set_row(rc, 20)
        rc += 1

    _w_cuadre("MOSTRADOR · Asesores Repuestos (SI)", mos_si_rows, "Cuadra con 'Facturado Neto' de Metas y Rentabilidad", bold=True)
    _w_cuadre("MOSTRADOR · Otros / No Asignados (NO)", mos_no_rows, "Facturas/BV de repuestos fuera de dim_asesores_repuestos")
    _w_cuadre("TOTAL MOSTRADOR (FA + BV - NC)", mos_si_rows + mos_no_rows, "Venta neta sin IGV (Spring IN_Comprobante)", bold=True)
    for ck in CANALES_ORDEN:
        if ck == "MOSTRADOR":
            continue
        sub = [r for r in base_all if r["canal"] == ck]
        if sub:
            nota_c = "Facturación directa taller (sin IGV)" if ck == "TALLER_FACT" else "Valorizado a costo USD sin IGV (MEE - MEI)"
            _w_cuadre(f"{'FACTURADO' if ck == 'TALLER_FACT' else 'SALIDA INTERNA'} · {CANAL_LABEL.get(ck, ck)}", sub, nota_c)
    _w_cuadre("TOTAL CONSOLIDADO TODOS LOS CANALES", base_all, "Ver col. 'Costo USD' para comparar 100% misma base", bold=True)

    # HOJA 4: RESUMEN POR VENDEDOR / SOLICITANTE
    as_acc: dict[str, dict[str, Any]] = {}
    for it in filtrados:
        ak = (it["solicitante"] or it["usuario"] or "SIN ASIGNAR").strip()
        if ak not in as_acc:
            as_acc[ak] = {
                "nombre": ak, "asesor_rep": "SI" if it.get("es_asesor_repuestos") else "NO",
                "canales": set(), "docs": set(), "lineas": 0, "und": 0.0, "val": 0.0, "costo": 0.0,
            }
        b = as_acc[ak]
        b["canales"].add(it["canal_lbl"])
        b["docs"].add(it["nro_factura"] or it["doc_label"])
        b["lineas"] += 1
        b["und"] += float(it["cantidad"])
        b["val"] += float(it["valorizado_usd"])
        b["costo"] += float(it["costo_usd"])
    as_rows = sorted(as_acc.values(), key=lambda x: -(x["val"] if ver_costos else x["und"]))
    cols_a = [
        ("Vendedor / Solicitante", 30, "str"), ("Asesor Rep.?", 11, "str_c"), ("Canales", 26, "str"),
        ("Docs", 9, "int"), ("Ítems", 9, "int"), ("Und. Netas", 13, "num"),
    ]
    if ver_costos:
        cols_a.extend([("Valorizado Neto", 16, "num"), ("Costo USD", 14, "num"), ("Margen USD", 13, "num"), ("% Margen", 10, "pct")])
    ws_a = _init_ws("Resumen_Por_Asesor", "#DB2777", cols_a, "Ranking por Vendedor / Solicitante", freeze_c=1)
    ra = 4
    for idx, b in enumerate(as_rows):
        z = idx % 2 == 1
        mg_a = b["val"] - b["costo"] if ("Mostrador" in b["canales"] or "Taller (Facturado)" in b["canales"]) else 0.0
        pct_a = (mg_a / b["val"]) if (mg_a != 0 and abs(b["val"]) > 0.01) else 0.0
        vals = [b["nombre"], b["asesor_rep"], ", ".join(sorted(b["canales"])), len(b["docs"]), b["lineas"], round(b["und"], 2)]
        if ver_costos:
            vals.extend([round(b["val"], 2), round(b["costo"], 2), round(mg_a, 2), pct_a])
        for ci, v in enumerate(vals):
            _w_cell(ws_a, ra, ci, v, cols_a[ci][2], z=z)
        ws_a.set_row(ra, 18.5)
        ra += 1
    if as_rows:
        for ci, (cname, _, ct) in enumerate(cols_a):
            if ci == 0:
                ws_a.write(ra, ci, "TOTAL", f_tot_t)
            elif cname in ("Docs", "Ítems"):
                cl = xl_col_to_name(ci)
                ws_a.write_formula(ra, ci, f"=SUM({cl}5:{cl}{ra})", f_tot_i)
            elif cname in ("Und. Netas", "Valorizado Neto", "Costo USD", "Margen USD"):
                cl = xl_col_to_name(ci)
                ws_a.write_formula(ra, ci, f"=SUM({cl}5:{cl}{ra})", f_tot_n)
            else:
                ws_a.write(ra, ci, "", f_tot_t)
        ws_a.set_row(ra, 22)
    ws_a.autofilter(3, 0, max(3, ra - 1), len(cols_a) - 1)

    # HOJA 5: RESUMEN POR SEDE Y CANAL
    cols2 = [
        ("Cód. Almacén", 15, "str_c"),
        ("Sede / Almacén Salida", 30, "str"),
        ("Zona", 10, "str_c"),
        ("Docs", 10, "int"),
        ("Mostrador (Und)", 15, "num"),
        ("Taller (Und)", 13, "num"),
        ("PDI (Und)", 12, "num"),
        ("Siniestros (Und)", 14, "num"),
        ("Total Und. Netas", 16, "num"),
    ]
    if ver_costos:
        cols2.extend([("Valorizado Neto", 16, "num"), ("Costo USD", 15, "num")])
    ws2 = _init_ws("Resumen_Por_Sede", "#2563EB", cols2, "Resumen de Salidas por Sede / Almacén y Canal", freeze_c=2)
    r2 = 4
    for idx, s in enumerate(por_sede):
        z = idx % 2 == 1
        vals = [s["almacen_cod"], s["almacen"], s["zona"], s["docs"], s["mostrador"], s["taller"], s["pdi"], s["siniestros"], s["und"]]
        if ver_costos:
            vals.extend([s["usd"] or 0.0, s["costo_usd"] or 0.0])
        for ci, v in enumerate(vals):
            _w_cell(ws2, r2, ci, v, cols2[ci][2], z=z)
        ws2.set_row(r2, 18.5)
        r2 += 1
    if por_sede:
        for ci, (cname, _, ct) in enumerate(cols2):
            if ci == 0:
                ws2.write(r2, ci, "TOTAL", f_tot_t)
            elif ct == "int":
                cl = xl_col_to_name(ci)
                ws2.write_formula(r2, ci, f"=SUM({cl}5:{cl}{r2})", f_tot_i)
            elif ct == "num":
                cl = xl_col_to_name(ci)
                ws2.write_formula(r2, ci, f"=SUM({cl}5:{cl}{r2})", f_tot_n)
            else:
                ws2.write(r2, ci, "", f_tot_t)
        ws2.set_row(r2, 22)
    ws2.autofilter(3, 0, max(3, r2 - 1), len(cols2) - 1)

    # HOJA 6: RESUMEN POR SKU
    cols3 = [
        ("Código (SKU)", 18, "str"),
        ("Nombre del Repuesto", 42, "str"),
        ("Nro Parte", 18, "str"),
        ("Línea", 20, "str"),
        ("Canales", 26, "str"),
        ("Sedes / Almacenes", 24, "str"),
        ("Docs", 9, "int"),
        ("Salidas Und", 13, "num"),
        ("Devol. Und", 12, "num"),
        ("Neto Und", 13, "num"),
    ]
    if ver_costos:
        cols3.extend([("Valorizado Neto", 16, "num"), ("Costo USD", 15, "num")])
    ws3 = _init_ws("Resumen_Por_SKU", "#7C3AED", cols3, "Ranking de Repuestos Vendidos / Consumidos", freeze_c=2)
    r3 = 4
    for idx, s in enumerate(por_sku[:2500]):
        z = idx % 2 == 1
        vals = [s["sku"], s["descripcion"], s["nro_parte"], s["linea"], s["canales"], s["sedes"], s["docs"], s["und_sal"], s["und_dev"], s["und_net"]]
        if ver_costos:
            vals.extend([s["usd_net"] or 0.0, s["costo_net"] or 0.0])
        for ci, v in enumerate(vals):
            _w_cell(ws3, r3, ci, v, cols3[ci][2], z=z)
        ws3.set_row(r3, 18.5)
        r3 += 1
    if por_sku:
        for ci, (cname, _, ct) in enumerate(cols3):
            if ci == 0:
                ws3.write(r3, ci, "TOTAL", f_tot_t)
            elif cname == "Docs":
                cl = xl_col_to_name(ci)
                ws3.write_formula(r3, ci, f"=SUM({cl}5:{cl}{r3})", f_tot_i)
            elif cname in ("Salidas Und", "Devol. Und", "Neto Und", "Valorizado Neto", "Costo USD"):
                cl = xl_col_to_name(ci)
                ws3.write_formula(r3, ci, f"=SUM({cl}5:{cl}{r3})", f_tot_n)
            else:
                ws3.write(r3, ci, "", f_tot_t)
        ws3.set_row(r3, 22)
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
