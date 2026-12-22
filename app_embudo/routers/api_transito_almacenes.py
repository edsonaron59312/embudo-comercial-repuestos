import io
import re
import time
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from app_embudo.core.security import DataScope, get_data_scope, require_roles
from app_embudo.integrations.spring_erp import open_spring_connection

router = APIRouter(
    prefix="/api/transito-almacenes",
    tags=["Repuestos en Transito entre Almacenes"],
    dependencies=[
        Depends(
            require_roles(
                "ADMIN_MAESTRO",
                "GERENCIA_REPUESTOS",
                "JEFE_ZONA")
        )
    ],
)

ALMACENES_VEHICULOS_SET = {
    "LIMAC", "CAMTRACUSA", "CAMTRACUCH", "TRANSITC", "TRANCTRACU", "LIMAB",
    "BUSHIGER", "ALMSERESP", "TRANSITB", "TRANHIGER", "BUSMART", "PDISHACMAN",
    "ALMCABINA", "ALMATOLVAS", "ALMAAQP", "EXHUNTRA", "EXHUNTRC",
}

ALMACENES_HERR_INSUMOS_SET = {
    "UTILES", "ALMBARINSU", "ALMATOLINS", "OBSOLETOS", "OBSOLETOGB", "OBSOLETOSH",
    "ALMASDATE", "SUMHIGER", "SUMSUPTOLV", "SUMTRACUSA", "COMMODITIE",
}

LINEAS_NO_REPUESTOS_SET = {
    "03", "04", "05", "07", "08", "09", "10", "11", "12", "13", "14", "18", "22", "MCNA",
}


def _resolver_zona_jefe_scope(scope) -> str:
    if not scope:
        return ""
    rol = str(getattr(scope, "rol", "") or "").strip().upper()
    if rol != "JEFE_ZONA":
        return ""
    ubi = str(getattr(scope, "ubi_scope", "") or "").strip().upper()
    return ubi if ubi in ("SUR", "NORTE") else ""


def _normalizar_zona_almacen(alm_cod: str, alm_desc: str = "", reg_sql: str = "") -> str:
    r = (reg_sql or "").strip().upper()
    if "SUR" in r or "AREQUIPA" in r or "CUSCO" in r or "TACNA" in r or "JULIACA" in r or "PUNO" in r:
        return "SUR"
    if "NORTE" in r or "TRUJILLO" in r or "CHICLAYO" in r or "PIURA" in r or "CAJAMARCA" in r or "CHIMBOTE" in r:
        return "NORTE"
    txt_u = f"{alm_cod or ''} {alm_desc or ''}".upper()
    if any(k in txt_u for k in ("SUR", "AQP", "AREQUIPA", "CUSCO", "TACNA", "JULIACA", "PUNO")):
        return "SUR"
    if any(k in txt_u for k in ("NORTE", "TRU", "TRUJILLO", "CHICLAYO", "PIURA", "CAJAMARCA", "CHIMBOTE")):
        return "NORTE"
    return r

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


def _fmt_dt(val) -> str:
    if val is None:
        return ""
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d %H:%M")
    return str(val)[:16]


def _fmt_date(val) -> str:
    if val is None:
        return ""
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d")
    return str(val)[:10]


def _es_no_repuesto_transferencia(orig_cod: str, dest_cod: str, linea_cod: str, linea_desc: str) -> bool:
    o_up = (orig_cod or "").upper()
    d_up = (dest_cod or "").upper()
    lc_up = (linea_cod or "").upper()
    ld_up = (linea_desc or "").upper()

    if o_up in ALMACENES_VEHICULOS_SET or d_up in ALMACENES_VEHICULOS_SET:
        return True
    if o_up in ALMACENES_HERR_INSUMOS_SET or d_up in ALMACENES_HERR_INSUMOS_SET:
        return True
    if o_up.startswith("HERR") or d_up.startswith("HERR"):
        return True
    if lc_up in LINEAS_NO_REPUESTOS_SET:
        return True
    if any(kw in ld_up for kw in ("HERRAMIENTA", "ACTIVO FIJO", "UTILES", "UNIDADES ESPECIALES", "SUMINISTRO")):
        return True
    return False


def _consultar_requisiciones_pendientes_spring(
    cur,
    *,
    dias_i: int,
    orig_f: str,
    dest_f: str,
    q_f: str,
    solo_rep_b: bool,
    ver_costos: bool,
    almacenes_origen_map: dict,
    almacenes_destino_map: dict,
):
    where_rq = [
        "rc.ComprasAlmacenFlag = 'A'",
        "ISNULL(rc.Estado, '') IN ('AP', 'RV', 'PR')",
        "ISNULL(rd.Estado, '') NOT IN ('AN', 'CE', 'CO')",
        "(ISNULL(rd.CantidadPedida, 0) - ISNULL(rd.CantidadRecibida, 0)) > 0",
        "ISNULL(rc.DireccionDestino, '') <> ''",
        f"rc.FechaPreparacion >= DATEADD(DAY, -{dias_i}, GETDATE())",
    ]
    params_rq = []
    if orig_f:
        where_rq.append("LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, ''))) = ?")
        params_rq.append(orig_f)
    if dest_f:
        where_rq.append("LTRIM(RTRIM(ISNULL(rc.DireccionDestino, ''))) = ?")
        params_rq.append(dest_f)

    sql_rq = f"""
        SELECT TOP 3000
            LTRIM(RTRIM(ISNULL(rc.RequisicionNumero, ''))) AS NroRQ,
            LTRIM(RTRIM(ISNULL(rc.Clasificacion, 'TIE'))) AS Clasif,
            LTRIM(RTRIM(ISNULL(rc.Estado, 'AP'))) AS EstadoCab,
            rc.FechaPreparacion,
            rc.FechaAprobacion,
            DATEDIFF(DAY, rc.FechaPreparacion, GETDATE()) AS DiasEspera,
            LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, ''))) AS AlmacenOrigenCod,
            LTRIM(RTRIM(ISNULL(ao.DescripcionLocal, rc.AlmacenCodigo))) AS AlmacenOrigenDesc,
            LTRIM(RTRIM(ISNULL(ao.AlmacenRegion, ''))) AS RegionOrigen,
            LTRIM(RTRIM(ISNULL(rc.DireccionDestino, ''))) AS AlmacenDestinoCod,
            LTRIM(RTRIM(ISNULL(ad.DescripcionLocal, rc.DireccionDestino))) AS AlmacenDestinoDesc,
            LTRIM(RTRIM(ISNULL(ad.AlmacenRegion, ''))) AS RegionDestino,
            LTRIM(RTRIM(ISNULL(rc.UltimoUsuario, ''))) AS UsuarioSolicita,
            LTRIM(RTRIM(ISNULL(rc.Comentarios, ''))) AS Comentarios,
            ISNULL(rd.Secuencia, 1) AS Secuencia,
            LTRIM(RTRIM(ISNULL(rd.Item, ''))) AS CodigoRepuesto,
            LTRIM(RTRIM(ISNULL(m.DescripcionLocal, rd.Descripcion))) AS DescripcionRepuesto,
            LTRIM(RTRIM(ISNULL(m.UnidadCodigo, rd.UnidadCodigo))) AS Unidad,
            LTRIM(RTRIM(ISNULL(m.Linea, ''))) AS LineaCod,
            LTRIM(RTRIM(ISNULL(cl.DescripcionLocal, ISNULL(m.Linea, '')))) AS LineaDesc,
            LTRIM(RTRIM(ISNULL(m.NumeroDeParte, ''))) AS NumeroParte,
            ISNULL(rd.CantidadPedida, 0) AS CantidadPedida,
            ISNULL(rd.CantidadRecibida, 0) AS CantidadAtendida,
            ISNULL(m.PrecioUnitarioDolares, 0) AS CostoMastUSD,
            ISNULL(st_orig.StockOrigDisp, 0) AS StockOrigenDisp
        FROM WH_Requisiciones rc WITH (NOLOCK)
        INNER JOIN WH_RequisicionDetalle rd WITH (NOLOCK)
            ON rd.CompaniaSocio = rc.CompaniaSocio
           AND rd.RequisicionNumero = rc.RequisicionNumero
        LEFT JOIN WH_AlmacenMast ao WITH (NOLOCK)
            ON ao.AlmacenCodigo = rc.AlmacenCodigo
        LEFT JOIN WH_AlmacenMast ad WITH (NOLOCK)
            ON ad.AlmacenCodigo = rc.DireccionDestino
        LEFT JOIN WH_ItemMast m WITH (NOLOCK)
            ON m.Item = rd.Item
        LEFT JOIN WH_ClaseLinea cl WITH (NOLOCK)
            ON cl.Linea = m.Linea
        OUTER APPLY (
            SELECT SUM(
                CASE
                    WHEN ISNULL(l.StockActual, 0) - ISNULL(l.StockComprometido, 0) < 0 THEN 0
                    ELSE ISNULL(l.StockActual, 0) - ISNULL(l.StockComprometido, 0)
                END
            ) AS StockOrigDisp
            FROM WH_ItemAlmacenLote l WITH (NOLOCK)
            WHERE l.Item = rd.Item
              AND l.AlmacenCodigo = rc.AlmacenCodigo
        ) st_orig
        WHERE {' AND '.join(where_rq)}
        ORDER BY rc.FechaPreparacion DESC, rc.RequisicionNumero DESC, rd.Secuencia ASC
    """
    cur.execute(sql_rq, tuple(params_rq))
    raw_rq = cur.fetchall()

    items_out = []
    for r in raw_rq:
        nro_rq = _clean_str(r[0])
        clasif = _clean_str(r[1]) or "TIE"
        est_cab = _clean_str(r[2]).upper() or "AP"
        f_prep_dt = _fmt_dt(r[3])
        f_prep_d = _fmt_date(r[3])
        f_aprob_dt = _fmt_dt(r[4])
        dias_esp = max(0, int(_to_float(r[5], 0)))
        orig_cod = _clean_str(r[6])
        orig_desc = _clean_str(r[7]) or orig_cod
        reg_orig = _clean_str(r[8])
        dest_cod = _clean_str(r[9])
        dest_desc = _clean_str(r[10]) or dest_cod
        reg_dest = _clean_str(r[11])
        usuario = _clean_str(r[12])
        comentario = re.sub(r"\s+", " ", _clean_str(r[13]))
        sec = int(_to_float(r[14], 1))
        sku = _clean_str(r[15])
        desc_rep = _clean_str(r[16])
        unidad = _clean_str(r[17]) or "UND"
        linea_cod = _clean_str(r[18])
        linea_desc = _clean_str(r[19])
        nro_parte = _clean_str(r[20])
        cant_ped = round(_to_float(r[21]), 2)
        cant_ate = round(_to_float(r[22]), 2)
        cant_pend = round(max(0.0, cant_ped - cant_ate), 2)
        costo_u = round(_to_float(r[23]), 2)
        stock_orig_disp = round(_to_float(r[24]), 2)

        if cant_pend <= 0:
            continue

        es_no_rep = _es_no_repuesto_transferencia(orig_cod, dest_cod, linea_cod, linea_desc)
        if solo_rep_b and es_no_rep:
            continue

        if orig_cod:
            almacenes_origen_map[orig_cod] = orig_desc
        if dest_cod:
            almacenes_destino_map[dest_cod] = dest_desc

        if est_cab == "AP":
            if dias_esp > 5:
                estado_lbl = "RQ APROBADA DEMORADA (>5D)"
                semaforo = "demorado"
            elif cant_ate > 0:
                estado_lbl = "RQ DESPACHO PARCIAL"
                semaforo = "parcial"
            else:
                estado_lbl = "RQ APROBADA POR DESPACHAR"
                semaforo = "rq_aprobada"
        elif est_cab == "RV":
            estado_lbl = "RQ EN REVISION"
            semaforo = "alerta"
        else:
            estado_lbl = f"RQ EN PREPARACION ({est_cab})"
            semaforo = "normal"

        ref_doc = f"RQ-{nro_rq}"
        if q_f:
            haystack = (
                f"{nro_rq} {ref_doc} {clasif} {orig_cod} {orig_desc} {dest_cod} {dest_desc} "
                f"{sku} {desc_rep} {nro_parte} {linea_desc} {comentario} {usuario}"
            ).lower()
            if q_f not in haystack:
                continue

        rec = {
            "etapa": "RQ",
            "transaccion_cod": clasif,
            "tipo_doc": "RQ",
            "nro_transferencia": nro_rq,
            "doc_label": f"RQ-{nro_rq}",
            "fecha_salida": f_prep_dt,
            "fecha_dia": f_prep_d,
            "fecha_aprobacion": f_aprob_dt,
            "dias_transito": dias_esp,
            "almacen_origen_cod": orig_cod,
            "almacen_origen": orig_desc,
            "region_origen": reg_orig,
            "almacen_intermedio": "POR DESPACHAR",
            "almacen_destino_cod": dest_cod,
            "almacen_destino": dest_desc,
            "region_destino": reg_dest,
            "guia_remision": "",
            "requisicion_ref": ref_doc,
            "nro_ingreso_destino": "",
            "fecha_recepcion": "",
            "usuario_recepcion": "",
            "recibido_por": "",
            "usuario_despacho": usuario,
            "comentario": comentario,
            "secuencia": sec,
            "codigo_repuesto": sku,
            "descripcion_repuesto": desc_rep,
            "numero_parte": nro_parte,
            "linea_cod": linea_cod,
            "linea": linea_desc,
            "unidad": unidad,
            "lote_origen": "",
            "ubicacion_origen": "",
            "cantidad_enviada": cant_ped,
            "cantidad_recibida": cant_ate,
            "cantidad_en_transito": cant_pend,
            "stock_origen_disp": stock_orig_disp,
            "es_recibido": False,
            "es_rq_pendiente": True,
            "es_no_repuesto": es_no_rep,
            "estado_cabecera": est_cab,
            "estado_transito": estado_lbl,
            "semaforo": semaforo,
        }
        if ver_costos:
            rec["costo_unit_usd"] = costo_u
            rec["valor_transito_usd"] = round(costo_u * cant_pend, 2)
        items_out.append(rec)

    return items_out


def _consultar_transito_spring(
    *,
    estado: str = "en_transito",
    dias_ventana: int = 180,
    almacen_origen: str = "",
    almacen_destino: str = "",
    zona_filtro: str = "",
    q: str = "",
    solo_repuestos: bool = True,
    incluir_directas: bool = False,
    ver_costos: bool = False,
):
    """
    Consulta en vivo el ciclo completo de transferencias entre almacenes en Spring ERP:
      1) estado='rq_pendientes': WH_Requisiciones + WH_RequisicionDetalle (ComprasAlmacenFlag='A') pendientes de despacho.
      2) estado='en_transito' | 'recibidos' | 'todos': WH_TransaccionHeader + WH_TransaccionDetalle
         (TIE -> INTERMEDIO -> TII, y opcionalmente TRA directas entre almacenes distintos).
    """
    est_norm = _clean_str(estado).lower() or "en_transito"
    dias_i = max(7, min(1500, int(dias_ventana or 180)))
    orig_f = _clean_str(almacen_origen).upper()
    dest_f = _clean_str(almacen_destino).upper()
    q_f = _clean_str(q).lower()
    solo_rep_b = bool(solo_repuestos)
    inc_dir_b = bool(incluir_directas)

    t0 = time.perf_counter()
    conn = open_spring_connection()
    almacenes_origen_map = {}
    almacenes_destino_map = {}
    items = []
    rq_kpis_extra = {"rq_pendientes_docs": 0, "rq_pendientes_und": 0.0}

    try:
        cur = conn.cursor()

        # Conteo rapido de RQ pendientes para el badge/KPI superior
        try:
            cur.execute(
                f"""
                SELECT
                    COUNT(DISTINCT rc.RequisicionNumero),
                    SUM(ISNULL(rd.CantidadPedida, 0) - ISNULL(rd.CantidadRecibida, 0))
                FROM WH_Requisiciones rc WITH (NOLOCK)
                INNER JOIN WH_RequisicionDetalle rd WITH (NOLOCK)
                    ON rd.CompaniaSocio = rc.CompaniaSocio AND rd.RequisicionNumero = rc.RequisicionNumero
                LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = rd.Item
                WHERE rc.ComprasAlmacenFlag = 'A'
                  AND ISNULL(rc.Estado, '') IN ('AP', 'RV')
                  AND ISNULL(rd.Estado, '') NOT IN ('AN', 'CE', 'CO')
                  AND (ISNULL(rd.CantidadPedida, 0) - ISNULL(rd.CantidadRecibida, 0)) > 0
                  AND ISNULL(rc.DireccionDestino, '') <> ''
                  AND rc.FechaPreparacion >= DATEADD(DAY, -{min(dias_i, 180)}, GETDATE())
                  {"AND ISNULL(m.Linea, '') NOT IN ('03','04','05','07','08','09','10','11','12','13','14','18','22','MCNA') AND rc.AlmacenCodigo NOT LIKE 'HERR%' AND rc.DireccionDestino NOT LIKE 'HERR%'" if solo_rep_b else ""}
                """
            )
            rr_cnt = cur.fetchone()
            if rr_cnt:
                rq_kpis_extra["rq_pendientes_docs"] = int(_to_float(rr_cnt[0], 0))
                rq_kpis_extra["rq_pendientes_und"] = round(_to_float(rr_cnt[1], 0.0), 2)
        except Exception:
            pass

        if est_norm == "rq_pendientes":
            items = _consultar_requisiciones_pendientes_spring(
                cur,
                dias_i=dias_i,
                orig_f=orig_f,
                dest_f=dest_f,
                q_f=q_f,
                solo_rep_b=solo_rep_b,
                ver_costos=ver_costos,
                almacenes_origen_map=almacenes_origen_map,
                almacenes_destino_map=almacenes_destino_map,
            )
        else:
            dest_expr = (
                "CASE WHEN h.TransaccionCodigo = 'TRA' "
                "THEN LTRIM(RTRIM(ISNULL(h.AlmacenTraslado, ''))) "
                "ELSE LTRIM(RTRIM(ISNULL(h.TransferenciaAlmacenCodigo, ''))) END"
            )
            if inc_dir_b and est_norm in ("recibidos", "todos"):
                tc_clause = (
                    "( (h.TransaccionCodigo = 'TIE' AND ISNULL(h.TransferenciaAlmacenCodigo, '') <> '') "
                    "OR (h.TransaccionCodigo = 'TRA' AND ISNULL(h.AlmacenTraslado, '') <> '' "
                    "AND LTRIM(RTRIM(ISNULL(h.AlmacenCodigo, ''))) <> LTRIM(RTRIM(ISNULL(h.AlmacenTraslado, '')))) )"
                )
            else:
                tc_clause = "(h.TransaccionCodigo = 'TIE' AND ISNULL(h.TransferenciaAlmacenCodigo, '') <> '')"

            where_parts = [
                tc_clause,
                "ISNULL(h.Estado, '') <> 'AN'",
                "ISNULL(h.TransferenciaAnuladaFlag, 'N') <> 'S'",
                "ISNULL(d.TransferenciaAnuladaFlag, 'N') <> 'S'",
                f"h.FechaDocumento >= DATEADD(DAY, -{dias_i}, GETDATE())",
            ]
            params = []

            if est_norm == "en_transito":
                where_parts.append("h.TransaccionCodigo = 'TIE'")
                where_parts.append("ISNULL(h.TransferenciaRecibidaFlag, 'N') = 'N'")
                where_parts.append("(ISNULL(d.Cantidad, 0) - ISNULL(d.CantidadRecibida, 0)) > 0")
            elif est_norm == "recibidos":
                where_parts.append(
                    "(h.TransaccionCodigo = 'TRA' OR ISNULL(h.TransferenciaRecibidaFlag, 'N') = 'S' "
                    "OR (ISNULL(d.Cantidad, 0) > 0 AND ISNULL(d.CantidadRecibida, 0) >= ISNULL(d.Cantidad, 0)))"
                )

            if orig_f:
                where_parts.append("LTRIM(RTRIM(ISNULL(h.AlmacenCodigo, ''))) = ?")
                params.append(orig_f)
            if dest_f:
                where_parts.append(f"{dest_expr} = ?")
                params.append(dest_f)

            sql = f"""
                SELECT TOP 5000
                    LTRIM(RTRIM(ISNULL(h.TransaccionCodigo, 'TIE'))) AS TransCod,
                    LTRIM(RTRIM(ISNULL(h.TipoDocumento, 'NT'))) AS TipoDoc,
                    LTRIM(RTRIM(ISNULL(h.NumeroDocumento, ''))) AS NroTransferencia,
                    h.FechaDocumento,
                    CASE
                        WHEN h.TransaccionCodigo = 'TRA' THEN 0
                        WHEN ISNULL(h.TransferenciaRecibidaFlag, 'N') = 'S' AND h_in.FechaDocumento IS NOT NULL
                            THEN CASE WHEN DATEDIFF(DAY, h.FechaDocumento, h_in.FechaDocumento) < 0 THEN 0
                                      ELSE DATEDIFF(DAY, h.FechaDocumento, h_in.FechaDocumento) END
                        ELSE DATEDIFF(DAY, h.FechaDocumento, GETDATE())
                    END AS DiasTransito,
                    LTRIM(RTRIM(ISNULL(h.AlmacenCodigo, ''))) AS AlmacenOrigenCod,
                    LTRIM(RTRIM(ISNULL(ao.DescripcionLocal, h.AlmacenCodigo))) AS AlmacenOrigenDesc,
                    LTRIM(RTRIM(ISNULL(ao.AlmacenRegion, ''))) AS RegionOrigen,
                    CASE
                        WHEN h.TransaccionCodigo = 'TRA' THEN 'DIRECTO'
                        ELSE LTRIM(RTRIM(ISNULL(h.AlmacenTraslado, 'INTERMEDIO')))
                    END AS AlmacenIntermedio,
                    {dest_expr} AS AlmacenDestinoCod,
                    LTRIM(RTRIM(ISNULL(ad.DescripcionLocal, {dest_expr}))) AS AlmacenDestinoDesc,
                    LTRIM(RTRIM(ISNULL(ad.AlmacenRegion, ''))) AS RegionDestino,
                    CASE
                        WHEN h.TransaccionCodigo = 'TRA' THEN 'S'
                        ELSE LTRIM(RTRIM(ISNULL(h.TransferenciaRecibidaFlag, 'N')))
                    END AS RecibidaFlag,
                    LTRIM(RTRIM(ISNULL(h.TransferenciaNumeroDocumento, ''))) AS NroDocIngreso,
                    LTRIM(RTRIM(ISNULL(h.ComercialGuiaNumero, ''))) AS GuiaRemision,
                    LTRIM(RTRIM(ISNULL(h.ReferenciaTipoDocumento, ''))) AS RefTipo,
                    LTRIM(RTRIM(ISNULL(h.ReferenciaNumeroDocumento, ''))) AS RefNumero,
                    LTRIM(RTRIM(ISNULL(h.Comentario, ''))) AS Comentario,
                    LTRIM(RTRIM(ISNULL(h.UltimoUsuario, ''))) AS UsuarioDespacho,
                    LTRIM(RTRIM(ISNULL(h.RecibidoPor, ''))) AS RecibidoPor,
                    ISNULL(d.Secuencia, 1) AS Secuencia,
                    LTRIM(RTRIM(ISNULL(d.Item, ''))) AS CodigoRepuesto,
                    LTRIM(RTRIM(ISNULL(m.DescripcionLocal, ''))) AS DescripcionRepuesto,
                    LTRIM(RTRIM(ISNULL(m.UnidadCodigo, d.UnidadCodigo))) AS Unidad,
                    LTRIM(RTRIM(ISNULL(m.Linea, ''))) AS LineaCod,
                    LTRIM(RTRIM(ISNULL(cl.DescripcionLocal, ISNULL(m.Linea, '')))) AS LineaDesc,
                    LTRIM(RTRIM(ISNULL(m.NumeroDeParte, ''))) AS NumeroParte,
                    LTRIM(RTRIM(ISNULL(d.Lote, ''))) AS LoteOrigen,
                    LTRIM(RTRIM(ISNULL(d.Ubicacion, ''))) AS UbicacionOrigen,
                    ISNULL(d.Cantidad, 0) AS CantidadEnviada,
                    CASE
                        WHEN h.TransaccionCodigo = 'TRA' THEN ISNULL(d.Cantidad, 0)
                        ELSE ISNULL(d.CantidadRecibida, 0)
                    END AS CantidadRecibida,
                    ISNULL(d.PrecioUnitarioDolares, 0) AS CostoUnitUSD,
                    ISNULL(d.MontoTotalDolares, 0) AS CostoTotalUSD,
                    ISNULL(m.PrecioUnitarioDolares, 0) AS CostoMastUSD,
                    h_in.FechaDocumento AS FechaRecepcion,
                    LTRIM(RTRIM(ISNULL(h_in.UltimoUsuario, ''))) AS UsuarioRecepcion
                FROM WH_TransaccionHeader h WITH (NOLOCK)
                INNER JOIN WH_TransaccionDetalle d WITH (NOLOCK)
                    ON d.CompaniaSocio = h.CompaniaSocio
                   AND d.TipoDocumento = h.TipoDocumento
                   AND d.NumeroDocumento = h.NumeroDocumento
                LEFT JOIN WH_AlmacenMast ao WITH (NOLOCK)
                    ON ao.AlmacenCodigo = h.AlmacenCodigo
                LEFT JOIN WH_AlmacenMast ad WITH (NOLOCK)
                    ON ad.AlmacenCodigo = (
                        CASE WHEN h.TransaccionCodigo = 'TRA'
                             THEN h.AlmacenTraslado
                             ELSE h.TransferenciaAlmacenCodigo END
                    )
                LEFT JOIN WH_ItemMast m WITH (NOLOCK)
                    ON m.Item = d.Item
                LEFT JOIN WH_ClaseLinea cl WITH (NOLOCK)
                    ON cl.Linea = m.Linea
                OUTER APPLY (
                    SELECT TOP 1 tii.FechaDocumento, tii.UltimoUsuario
                    FROM WH_TransaccionHeader tii WITH (NOLOCK)
                    WHERE h.TransaccionCodigo = 'TIE'
                      AND h.TransferenciaNumeroDocumento IS NOT NULL
                      AND h.TransferenciaNumeroDocumento <> ''
                      AND tii.CompaniaSocio = h.CompaniaSocio
                      AND tii.TipoDocumento = 'NT'
                      AND tii.NumeroDocumento = h.TransferenciaNumeroDocumento
                      AND tii.TransaccionCodigo = 'TII'
                ) h_in
                WHERE {' AND '.join(where_parts)}
                ORDER BY
                    CASE WHEN h.TransaccionCodigo = 'TIE' AND ISNULL(h.TransferenciaRecibidaFlag, 'N') = 'N' THEN 0 ELSE 1 END ASC,
                    h.FechaDocumento DESC,
                    h.NumeroDocumento DESC,
                    d.Secuencia ASC
            """
            cur.execute(sql, tuple(params))
            raw_rows = cur.fetchall()

            for r in raw_rows:
                trans_cod = _clean_str(r[0]) or "TIE"
                tipo_doc = _clean_str(r[1]) or "NT"
                nro_tr = _clean_str(r[2])
                fecha_dt = _fmt_dt(r[3])
                fecha_d = _fmt_date(r[3])
                dias_tr = max(0, int(_to_float(r[4], 0)))
                orig_cod = _clean_str(r[5])
                orig_desc = _clean_str(r[6]) or orig_cod
                reg_orig = _clean_str(r[7])
                alm_inter = _clean_str(r[8]) or "INTERMEDIO"
                dest_cod = _clean_str(r[9])
                dest_desc = _clean_str(r[10]) or dest_cod
                reg_dest = _clean_str(r[11])
                rec_flag = _clean_str(r[12]).upper()
                nro_tii = _clean_str(r[13])
                guia = _clean_str(r[14])
                ref_tipo = _clean_str(r[15])
                ref_nro = _clean_str(r[16])
                comentario = re.sub(r"\s+", " ", _clean_str(r[17]))
                usuario = _clean_str(r[18])
                recibido_por = _clean_str(r[19])
                sec = int(_to_float(r[20], 1))
                sku = _clean_str(r[21])
                desc_rep = _clean_str(r[22])
                unidad = _clean_str(r[23]) or "UND"
                linea_cod = _clean_str(r[24])
                linea = _clean_str(r[25])
                nro_parte = _clean_str(r[26])
                lote_orig = _clean_str(r[27])
                ubic_orig = _clean_str(r[28])
                cant_env = round(_to_float(r[29]), 2)
                cant_rec = round(_to_float(r[30]), 2)
                es_recibido = (trans_cod == "TRA") or (rec_flag == "S") or (cant_env > 0 and cant_rec >= cant_env)
                if es_recibido and cant_rec <= 0:
                    cant_rec = cant_env
                cant_transito = round(max(0.0, cant_env - cant_rec), 2) if not es_recibido else 0.0

                costo_u = round(_to_float(r[31]), 2)
                costo_tot = round(_to_float(r[32]), 2)
                costo_mast = round(_to_float(r[33]), 2)
                if costo_u <= 0 and costo_mast > 0:
                    costo_u = costo_mast
                if costo_tot <= 0 and costo_u > 0:
                    costo_tot = round(costo_u * (cant_transito if cant_transito > 0 else cant_env), 2)

                fecha_rec = _fmt_dt(r[34]) if trans_cod != "TRA" else fecha_dt
                usuario_rec = _clean_str(r[35])

                es_no_rep = _es_no_repuesto_transferencia(orig_cod, dest_cod, linea_cod, linea)
                if solo_rep_b and es_no_rep:
                    continue

                if orig_cod:
                    almacenes_origen_map[orig_cod] = orig_desc
                if dest_cod:
                    almacenes_destino_map[dest_cod] = dest_desc

                if trans_cod == "TRA":
                    estado_lbl = "TRASLADO DIRECTO (TRA)"
                    semaforo = "recibido"
                elif es_recibido:
                    estado_lbl = "RECIBIDO EN DESTINO"
                    semaforo = "recibido"
                elif cant_rec > 0 and cant_transito > 0:
                    estado_lbl = "RECEPCION PARCIAL"
                    semaforo = "parcial"
                elif dias_tr > 7:
                    estado_lbl = "DEMORADO (>7 DIAS)"
                    semaforo = "demorado"
                elif dias_tr >= 3:
                    estado_lbl = "EN CAMINO (3-7 DIAS)"
                    semaforo = "alerta"
                else:
                    estado_lbl = "EN TRANSITO (<3 DIAS)"
                    semaforo = "normal"

                ref_doc = f"{ref_tipo}-{ref_nro}" if (ref_tipo and ref_nro) else (ref_nro or "")

                if q_f:
                    haystack = (
                        f"{nro_tr} {guia} {ref_doc} {orig_cod} {orig_desc} {dest_cod} {dest_desc} "
                        f"{sku} {desc_rep} {nro_parte} {linea} {comentario} {usuario} {usuario_rec} {recibido_por} {nro_tii}"
                    ).lower()
                    if q_f not in haystack:
                        continue

                rec = {
                    "etapa": "DIRECTO" if trans_cod == "TRA" else ("RECIBIDO" if es_recibido else "TRANSITO"),
                    "transaccion_cod": trans_cod,
                    "tipo_doc": tipo_doc,
                    "nro_transferencia": nro_tr,
                    "doc_label": f"{tipo_doc}-{nro_tr}",
                    "fecha_salida": fecha_dt,
                    "fecha_dia": fecha_d,
                    "fecha_aprobacion": "",
                    "dias_transito": dias_tr,
                    "almacen_origen_cod": orig_cod,
                    "almacen_origen": orig_desc,
                    "region_origen": reg_orig,
                    "almacen_intermedio": alm_inter,
                    "almacen_destino_cod": dest_cod,
                    "almacen_destino": dest_desc,
                    "region_destino": reg_dest,
                    "guia_remision": guia,
                    "requisicion_ref": ref_doc,
                    "nro_ingreso_destino": nro_tii,
                    "fecha_recepcion": fecha_rec,
                    "usuario_recepcion": usuario_rec,
                    "recibido_por": recibido_por,
                    "usuario_despacho": usuario,
                    "comentario": comentario,
                    "secuencia": sec,
                    "codigo_repuesto": sku,
                    "descripcion_repuesto": desc_rep,
                    "numero_parte": nro_parte,
                    "linea_cod": linea_cod,
                    "linea": linea,
                    "unidad": unidad,
                    "lote_origen": lote_orig,
                    "ubicacion_origen": ubic_orig,
                    "cantidad_enviada": cant_env,
                    "cantidad_recibida": cant_rec,
                    "cantidad_en_transito": cant_transito,
                    "stock_origen_disp": None,
                    "es_recibido": es_recibido,
                    "es_rq_pendiente": False,
                    "es_no_repuesto": es_no_rep,
                    "estado_cabecera": "PR",
                    "estado_transito": estado_lbl,
                    "semaforo": semaforo,
                }
                if ver_costos:
                    rec["costo_unit_usd"] = costo_u
                    rec["valor_transito_usd"] = round(
                        costo_u * (cant_transito if not es_recibido else cant_env), 2
                    ) if costo_u > 0 else costo_tot
                items.append(rec)
    finally:
        conn.close()

    latency_ms = int((time.perf_counter() - t0) * 1000)

    # KPIs, Resumen de Rutas (Origen -> Destino) y Resumen por Documento (Guia / NT / RQ)
    zf = _clean_str(zona_filtro).upper()
    if zf in ("SUR", "NORTE"):
        items = [
            it for it in items
            if _normalizar_zona_almacen(it.get("almacen_origen_cod", ""), it.get("almacen_origen", ""), it.get("region_origen", "")) == zf
            or _normalizar_zona_almacen(it.get("almacen_destino_cod", ""), it.get("almacen_destino", ""), it.get("region_destino", "")) == zf
        ]

    docs_unicos = {it["doc_label"] for it in items}
    skus_unicos = {it["codigo_repuesto"] for it in items if it["codigo_repuesto"]}
    und_transito = round(sum(it["cantidad_en_transito"] for it in items), 2)
    und_enviadas = round(sum(it["cantidad_enviada"] for it in items), 2)
    und_recibidas = round(sum(it["cantidad_recibida"] for it in items), 2)
    umbral_demora = 5 if est_norm == "rq_pendientes" else 7
    docs_demorados = {
        it["doc_label"]
        for it in items
        if not it["es_recibido"] and it["dias_transito"] > umbral_demora
    }
    val_transito_usd = (
        round(sum(float(it.get("valor_transito_usd") or 0.0) for it in items), 2)
        if ver_costos
        else 0.0
    )

    rutas_acc = {}
    docs_acc = {}

    for it in items:
        rk = (it["almacen_origen_cod"], it["almacen_destino_cod"])
        if rk not in rutas_acc:
            rutas_acc[rk] = {
                "origen_cod": it["almacen_origen_cod"],
                "origen_desc": it["almacen_origen"],
                "destino_cod": it["almacen_destino_cod"],
                "destino_desc": it["almacen_destino"],
                "docs_set": set(),
                "docs_dem_set": set(),
                "skus_set": set(),
                "lineas": 0,
                "unidades_enviadas": 0.0,
                "unidades_recibidas": 0.0,
                "unidades_en_transito": 0.0,
                "valor_usd": 0.0,
                "max_dias": 0,
                "sum_dias": 0,
            }
        b = rutas_acc[rk]
        b["docs_set"].add(it["doc_label"])
        if not it["es_recibido"] and it["dias_transito"] > umbral_demora:
            b["docs_dem_set"].add(it["doc_label"])
        if it["codigo_repuesto"]:
            b["skus_set"].add(it["codigo_repuesto"])
        b["lineas"] += 1
        b["unidades_enviadas"] += it["cantidad_enviada"]
        b["unidades_recibidas"] += it["cantidad_recibida"]
        b["unidades_en_transito"] += it["cantidad_en_transito"]
        b["sum_dias"] += it["dias_transito"]
        if ver_costos:
            b["valor_usd"] += float(it.get("valor_transito_usd") or 0.0)
        if it["dias_transito"] > b["max_dias"]:
            b["max_dias"] = it["dias_transito"]

        dk = (it["tipo_doc"], it["nro_transferencia"])
        if dk not in docs_acc:
            docs_acc[dk] = {
                "etapa": it["etapa"],
                "transaccion_cod": it["transaccion_cod"],
                "tipo_doc": it["tipo_doc"],
                "nro_transferencia": it["nro_transferencia"],
                "doc_label": it["doc_label"],
                "fecha_salida": it["fecha_salida"],
                "dias_transito": it["dias_transito"],
                "almacen_origen_cod": it["almacen_origen_cod"],
                "almacen_origen": it["almacen_origen"],
                "almacen_intermedio": it["almacen_intermedio"],
                "almacen_destino_cod": it["almacen_destino_cod"],
                "almacen_destino": it["almacen_destino"],
                "guia_remision": it["guia_remision"],
                "requisicion_ref": it["requisicion_ref"],
                "nro_ingreso_destino": it["nro_ingreso_destino"],
                "fecha_recepcion": it["fecha_recepcion"],
                "usuario_despacho": it["usuario_despacho"],
                "usuario_recepcion": it["usuario_recepcion"],
                "recibido_por": it["recibido_por"],
                "comentario": it["comentario"],
                "es_recibido": it["es_recibido"],
                "es_rq_pendiente": it["es_rq_pendiente"],
                "estado_transito": it["estado_transito"],
                "semaforo": it["semaforo"],
                "skus_set": set(),
                "lineas": 0,
                "unidades_enviadas": 0.0,
                "unidades_recibidas": 0.0,
                "unidades_en_transito": 0.0,
                "valor_usd": 0.0,
            }
        d_obj = docs_acc[dk]
        if it["codigo_repuesto"]:
            d_obj["skus_set"].add(it["codigo_repuesto"])
        d_obj["lineas"] += 1
        d_obj["unidades_enviadas"] += it["cantidad_enviada"]
        d_obj["unidades_recibidas"] += it["cantidad_recibida"]
        d_obj["unidades_en_transito"] += it["cantidad_en_transito"]
        if ver_costos:
            d_obj["valor_usd"] += float(it.get("valor_transito_usd") or 0.0)
        if it["semaforo"] == "demorado":
            d_obj["semaforo"] = "demorado"
            d_obj["estado_transito"] = it["estado_transito"]
        elif it["semaforo"] == "parcial" and d_obj["semaforo"] not in ("demorado",):
            d_obj["semaforo"] = "parcial"
            d_obj["estado_transito"] = "RECEPCION PARCIAL"

    rutas = []
    for b in rutas_acc.values():
        r_obj = {
            "origen_cod": b["origen_cod"],
            "origen_desc": b["origen_desc"],
            "destino_cod": b["destino_cod"],
            "destino_desc": b["destino_desc"],
            "guias_docs": len(b["docs_set"]),
            "docs_demorados": len(b["docs_dem_set"]),
            "skus_unicos": len(b["skus_set"]),
            "lineas": b["lineas"],
            "unidades_enviadas": round(b["unidades_enviadas"], 2),
            "unidades_recibidas": round(b["unidades_recibidas"], 2),
            "unidades_en_transito": round(b["unidades_en_transito"], 2),
            "max_dias_transito": b["max_dias"],
            "prom_dias_transito": round(b["sum_dias"] / b["lineas"], 1) if b["lineas"] > 0 else 0.0,
        }
        if ver_costos:
            r_obj["valor_usd"] = round(b["valor_usd"], 2)
        rutas.append(r_obj)

    rutas.sort(key=lambda x: (-x["guias_docs"], -x["unidades_en_transito"], -x["unidades_enviadas"]))

    documentos = []
    for d_obj in docs_acc.values():
        skus_s = d_obj.pop("skus_set")
        val_d = round(d_obj.pop("valor_usd"), 2)
        d_obj["skus_unicos"] = len(skus_s)
        d_obj["unidades_enviadas"] = round(d_obj["unidades_enviadas"], 2)
        d_obj["unidades_recibidas"] = round(d_obj["unidades_recibidas"], 2)
        d_obj["unidades_en_transito"] = round(d_obj["unidades_en_transito"], 2)
        if ver_costos:
            d_obj["valor_usd"] = val_d
        documentos.append(d_obj)

    kpis = {
        "total_transferencias": len(docs_unicos),
        "total_lineas": len(items),
        "skus_unicos": len(skus_unicos),
        "unidades_en_transito": und_transito,
        "unidades_enviadas": und_enviadas,
        "unidades_recibidas": und_recibidas,
        "transferencias_demoradas_7d": len(docs_demorados),
        "rutas_activas": len(rutas),
        "rq_pendientes_docs": rq_kpis_extra["rq_pendientes_docs"],
        "rq_pendientes_und": rq_kpis_extra["rq_pendientes_und"],
    }
    if ver_costos:
        kpis["valor_transito_usd"] = val_transito_usd

    filtros_disponibles = {
        "origenes": [
            {"codigo": k, "descripcion": v}
            for k, v in sorted(almacenes_origen_map.items(), key=lambda kv: kv[0])
        ],
        "destinos": [
            {"codigo": k, "descripcion": v}
            for k, v in sorted(almacenes_destino_map.items(), key=lambda kv: kv[0])
        ],
    }

    return {
        "ok": True,
        "latency_ms": latency_ms,
        "estado_filtro": est_norm,
        "dias_ventana": dias_i,
        "solo_repuestos": solo_rep_b,
        "incluir_directas": inc_dir_b,
        "ver_costos": ver_costos,
        "kpis": kpis,
        "rutas": rutas,
        "documentos": documentos,
        "filtros": filtros_disponibles,
        "items": items,
    }


@router.get("/listado")
def api_listar_transito_almacenes(
    estado: str = Query("en_transito", description="en_transito | rq_pendientes | recibidos | todos"),
    dias_ventana: int = Query(180, ge=7, le=1500),
    almacen_origen: str = "",
    almacen_destino: str = "",
    q: str = "",
    solo_repuestos: int = Query(1, ge=0, le=1),
    incluir_directas: int = Query(0, ge=0, le=1),
    scope: DataScope = Depends(get_data_scope),
):
    try:
        return _consultar_transito_spring(
            estado=estado,
            dias_ventana=dias_ventana,
            almacen_origen=almacen_origen,
            almacen_destino=almacen_destino,
            q=q,
            solo_repuestos=bool(solo_repuestos),
            incluir_directas=bool(incluir_directas),
            ver_costos=bool(getattr(scope, "ver_costos", False)),
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"No se pudo consultar transferencias en transito en Spring ERP: {exc}",
        )


@router.get("/documento/{tipo_doc}/{numero}")
def api_detalle_documento_transferencia(
    tipo_doc: str,
    numero: str,
    scope: DataScope = Depends(get_data_scope),
):
    """Devuelve la ficha completa y todas las lineas de una Nota de Transferencia (NT) o Requisicion (RQ) en Spring ERP."""
    tdoc = _clean_str(tipo_doc).upper() or "NT"
    nro = _clean_str(numero)
    if not nro:
        raise HTTPException(status_code=400, detail="Numero de documento requerido")

    ver_costos = bool(getattr(scope, "ver_costos", False))
    conn = open_spring_connection()
    try:
        cur = conn.cursor()

        if tdoc == "RQ":
            cur.execute(
                """
                SELECT TOP 1
                    LTRIM(RTRIM(rc.RequisicionNumero)) AS NroRQ,
                    LTRIM(RTRIM(ISNULL(rc.Clasificacion, 'TIE'))) AS Clasif,
                    LTRIM(RTRIM(ISNULL(rc.Estado, ''))) AS Estado,
                    rc.FechaPreparacion,
                    rc.FechaAprobacion,
                    rc.FechaRequerida,
                    DATEDIFF(DAY, rc.FechaPreparacion, GETDATE()) AS DiasEspera,
                    LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, ''))) AS OrigCod,
                    LTRIM(RTRIM(ISNULL(ao.DescripcionLocal, rc.AlmacenCodigo))) AS OrigDesc,
                    LTRIM(RTRIM(ISNULL(rc.DireccionDestino, ''))) AS DestCod,
                    LTRIM(RTRIM(ISNULL(ad.DescripcionLocal, rc.DireccionDestino))) AS DestDesc,
                    LTRIM(RTRIM(ISNULL(rc.UltimoUsuario, ''))) AS Usuario,
                    LTRIM(RTRIM(ISNULL(rc.Comentarios, ''))) AS Comentarios
                FROM WH_Requisiciones rc WITH (NOLOCK)
                LEFT JOIN WH_AlmacenMast ao WITH (NOLOCK) ON ao.AlmacenCodigo = rc.AlmacenCodigo
                LEFT JOIN WH_AlmacenMast ad WITH (NOLOCK) ON ad.AlmacenCodigo = rc.DireccionDestino
                WHERE LTRIM(RTRIM(rc.RequisicionNumero)) = ?
                   OR LTRIM(RTRIM(rc.RequisicionNumero)) = RIGHT('0000000000' + ?, 10)
                """,
                (nro, nro),
            )
            cab_r = cur.fetchone()
            if not cab_r:
                raise HTTPException(status_code=404, detail=f"Requisicion RQ-{nro} no encontrada en Spring ERP")

            nro_real = _clean_str(cab_r[0])
            orig_cod = _clean_str(cab_r[7])

            # Transferencias NT despachadas a partir de esta RQ
            cur.execute(
                """
                SELECT
                    LTRIM(RTRIM(h.TipoDocumento)) AS TipoDoc,
                    LTRIM(RTRIM(h.NumeroDocumento)) AS NroNT,
                    h.FechaDocumento,
                    LTRIM(RTRIM(ISNULL(h.ComercialGuiaNumero, ''))) AS Guia,
                    LTRIM(RTRIM(ISNULL(h.TransferenciaRecibidaFlag, 'N'))) AS RecFlag,
                    LTRIM(RTRIM(ISNULL(h.TransferenciaNumeroDocumento, ''))) AS NroTII
                FROM WH_TransaccionHeader h WITH (NOLOCK)
                WHERE h.ReferenciaTipoDocumento = 'RQ'
                  AND LTRIM(RTRIM(ISNULL(h.ReferenciaNumeroDocumento, ''))) = ?
                  AND ISNULL(h.Estado, '') <> 'AN'
                ORDER BY h.FechaDocumento DESC
                """,
                (nro_real,),
            )
            nts_vinculadas = [
                {
                    "doc_label": f"{_clean_str(x[0])}-{_clean_str(x[1])}",
                    "nro_transferencia": _clean_str(x[1]),
                    "fecha_salida": _fmt_dt(x[2]),
                    "guia_remision": _clean_str(x[3]),
                    "recibida": _clean_str(x[4]).upper() == "S",
                    "nro_ingreso_destino": _clean_str(x[5]),
                }
                for x in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT
                    ISNULL(rd.Secuencia, 1) AS Secuencia,
                    LTRIM(RTRIM(ISNULL(rd.Item, ''))) AS SKU,
                    LTRIM(RTRIM(ISNULL(m.DescripcionLocal, rd.Descripcion))) AS Descripcion,
                    LTRIM(RTRIM(ISNULL(m.UnidadCodigo, rd.UnidadCodigo))) AS Unidad,
                    LTRIM(RTRIM(ISNULL(cl.DescripcionLocal, ISNULL(m.Linea, '')))) AS Linea,
                    LTRIM(RTRIM(ISNULL(m.NumeroDeParte, ''))) AS NroParte,
                    ISNULL(rd.CantidadPedida, 0) AS Pedida,
                    ISNULL(rd.CantidadRecibida, 0) AS Atendida,
                    LTRIM(RTRIM(ISNULL(rd.Estado, ''))) AS EstadoDet,
                    ISNULL(m.PrecioUnitarioDolares, 0) AS CostoMastUSD,
                    ISNULL(st_o.StockDisp, 0) AS StockOrigenDisp,
                    ISNULL(st_d.StockDisp, 0) AS StockDestinoDisp
                FROM WH_RequisicionDetalle rd WITH (NOLOCK)
                LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = rd.Item
                LEFT JOIN WH_ClaseLinea cl WITH (NOLOCK) ON cl.Linea = m.Linea
                OUTER APPLY (
                    SELECT SUM(CASE WHEN ISNULL(l.StockActual,0)-ISNULL(l.StockComprometido,0)<0 THEN 0 ELSE ISNULL(l.StockActual,0)-ISNULL(l.StockComprometido,0) END) AS StockDisp
                    FROM WH_ItemAlmacenLote l WITH (NOLOCK)
                    WHERE l.Item = rd.Item AND l.AlmacenCodigo = ?
                ) st_o
                OUTER APPLY (
                    SELECT SUM(CASE WHEN ISNULL(l.StockActual,0)-ISNULL(l.StockComprometido,0)<0 THEN 0 ELSE ISNULL(l.StockActual,0)-ISNULL(l.StockComprometido,0) END) AS StockDisp
                    FROM WH_ItemAlmacenLote l WITH (NOLOCK)
                    WHERE l.Item = rd.Item AND l.AlmacenCodigo = ?
                ) st_d
                WHERE LTRIM(RTRIM(rd.RequisicionNumero)) = ?
                ORDER BY rd.Secuencia ASC
                """,
                (orig_cod, _clean_str(cab_r[9]), nro_real),
            )
            lineas = []
            for lr in cur.fetchall():
                c_ped = round(_to_float(lr[6]), 2)
                c_ate = round(_to_float(lr[7]), 2)
                c_pend = round(max(0.0, c_ped - c_ate), 2)
                cu = round(_to_float(lr[9]), 2)
                it_l = {
                    "secuencia": int(_to_float(lr[0], 1)),
                    "codigo_repuesto": _clean_str(lr[1]),
                    "descripcion_repuesto": _clean_str(lr[2]),
                    "unidad": _clean_str(lr[3]) or "UND",
                    "linea": _clean_str(lr[4]),
                    "numero_parte": _clean_str(lr[5]),
                    "lote": "",
                    "ubicacion": "",
                    "cantidad_enviada": c_ped,
                    "cantidad_recibida": c_ate,
                    "cantidad_pendiente": c_pend,
                    "stock_origen_disp": round(_to_float(lr[10]), 2),
                    "stock_destino_disp": round(_to_float(lr[11]), 2),
                    "estado_linea": _clean_str(lr[8]),
                }
                if ver_costos:
                    it_l["costo_unit_usd"] = cu
                    it_l["valor_usd"] = round(cu * (c_pend if c_pend > 0 else c_ped), 2)
                lineas.append(it_l)

            return {
                "ok": True,
                "ver_costos": ver_costos,
                "cabecera": {
                    "tipo_doc": "RQ",
                    "transaccion_cod": _clean_str(cab_r[1]),
                    "numero": nro_real,
                    "doc_label": f"RQ-{nro_real}",
                    "estado": _clean_str(cab_r[2]),
                    "fecha_salida": _fmt_dt(cab_r[3]),
                    "fecha_aprobacion": _fmt_dt(cab_r[4]),
                    "fecha_requerida": _fmt_date(cab_r[5]),
                    "dias_transito": max(0, int(_to_float(cab_r[6], 0))),
                    "almacen_origen_cod": orig_cod,
                    "almacen_origen": _clean_str(cab_r[8]),
                    "almacen_intermedio": "POR DESPACHAR",
                    "almacen_destino_cod": _clean_str(cab_r[9]),
                    "almacen_destino": _clean_str(cab_r[10]),
                    "guia_remision": "",
                    "requisicion_ref": f"RQ-{nro_real}",
                    "nro_ingreso_destino": "",
                    "fecha_recepcion": "",
                    "usuario_despacho": _clean_str(cab_r[11]),
                    "usuario_recepcion": "",
                    "recibido_por": "",
                    "comentario": re.sub(r"\s+", " ", _clean_str(cab_r[12])),
                    "nts_vinculadas": nts_vinculadas,
                },
                "lineas": lineas,
            }

        # Documento NT (TIE / TRA / TII)
        cur.execute(
            """
            SELECT TOP 1
                LTRIM(RTRIM(ISNULL(h.TransaccionCodigo, 'TIE'))) AS TransCod,
                LTRIM(RTRIM(ISNULL(h.TipoDocumento, 'NT'))) AS TipoDoc,
                LTRIM(RTRIM(h.NumeroDocumento)) AS NroNT,
                LTRIM(RTRIM(ISNULL(h.Estado, 'PR'))) AS Estado,
                h.FechaDocumento,
                LTRIM(RTRIM(ISNULL(h.AlmacenCodigo, ''))) AS OrigCod,
                LTRIM(RTRIM(ISNULL(ao.DescripcionLocal, h.AlmacenCodigo))) AS OrigDesc,
                LTRIM(RTRIM(ISNULL(h.AlmacenTraslado, ''))) AS AlmInter,
                LTRIM(RTRIM(ISNULL(h.TransferenciaAlmacenCodigo, ''))) AS DestTransCod,
                LTRIM(RTRIM(ISNULL(h.TransferenciaRecibidaFlag, 'N'))) AS RecFlag,
                LTRIM(RTRIM(ISNULL(h.TransferenciaNumeroDocumento, ''))) AS NroTII,
                LTRIM(RTRIM(ISNULL(h.ComercialGuiaNumero, ''))) AS Guia,
                LTRIM(RTRIM(ISNULL(h.ReferenciaTipoDocumento, ''))) AS RefTipo,
                LTRIM(RTRIM(ISNULL(h.ReferenciaNumeroDocumento, ''))) AS RefNro,
                LTRIM(RTRIM(ISNULL(h.UltimoUsuario, ''))) AS UsuarioDespacho,
                LTRIM(RTRIM(ISNULL(h.RecibidoPor, ''))) AS RecibidoPor,
                LTRIM(RTRIM(ISNULL(h.Comentario, ''))) AS Comentario,
                h_in.FechaDocumento AS FechaRecepcion,
                LTRIM(RTRIM(ISNULL(h_in.UltimoUsuario, ''))) AS UsuarioRecepcion
            FROM WH_TransaccionHeader h WITH (NOLOCK)
            LEFT JOIN WH_AlmacenMast ao WITH (NOLOCK) ON ao.AlmacenCodigo = h.AlmacenCodigo
            OUTER APPLY (
                SELECT TOP 1 tii.FechaDocumento, tii.UltimoUsuario
                FROM WH_TransaccionHeader tii WITH (NOLOCK)
                WHERE h.TransferenciaNumeroDocumento IS NOT NULL
                  AND h.TransferenciaNumeroDocumento <> ''
                  AND tii.CompaniaSocio = h.CompaniaSocio
                  AND tii.TipoDocumento = 'NT'
                  AND tii.NumeroDocumento = h.TransferenciaNumeroDocumento
                  AND tii.TransaccionCodigo = 'TII'
            ) h_in
            WHERE h.TipoDocumento = ?
              AND LTRIM(RTRIM(h.NumeroDocumento)) = ?
            ORDER BY h.FechaDocumento DESC
            """,
            (tdoc, nro),
        )
        cab_nt = cur.fetchone()
        if not cab_nt:
            raise HTTPException(status_code=404, detail=f"Transferencia {tdoc}-{nro} no encontrada en Spring ERP")

        trans_cod = _clean_str(cab_nt[0])
        nro_nt_real = _clean_str(cab_nt[2])
        orig_cod = _clean_str(cab_nt[5])
        dest_cod = _clean_str(cab_nt[7]) if trans_cod == "TRA" else (_clean_str(cab_nt[8]) or _clean_str(cab_nt[7]))

        dest_desc = dest_cod
        if dest_cod:
            cur.execute("SELECT TOP 1 LTRIM(RTRIM(ISNULL(DescripcionLocal, ?))) FROM WH_AlmacenMast WITH (NOLOCK) WHERE AlmacenCodigo = ?", (dest_cod, dest_cod))
            rd_a = cur.fetchone()
            if rd_a:
                dest_desc = _clean_str(rd_a[0]) or dest_cod

        f_sal = cab_nt[4]
        f_rec = cab_nt[17]
        rec_flag = "S" if trans_cod == "TRA" else _clean_str(cab_nt[9]).upper()
        if f_sal and f_rec and rec_flag == "S":
            dias_tr = max(0, (f_rec - f_sal).days)
        elif f_sal:
            dias_tr = max(0, (datetime.now() - f_sal).days) if rec_flag != "S" else 0
        else:
            dias_tr = 0

        cur.execute(
            """
            SELECT
                ISNULL(d.Secuencia, 1) AS Secuencia,
                LTRIM(RTRIM(ISNULL(d.Item, ''))) AS SKU,
                LTRIM(RTRIM(ISNULL(m.DescripcionLocal, ''))) AS Descripcion,
                LTRIM(RTRIM(ISNULL(m.UnidadCodigo, d.UnidadCodigo))) AS Unidad,
                LTRIM(RTRIM(ISNULL(cl.DescripcionLocal, ISNULL(m.Linea, '')))) AS Linea,
                LTRIM(RTRIM(ISNULL(m.NumeroDeParte, ''))) AS NroParte,
                LTRIM(RTRIM(ISNULL(d.Lote, ''))) AS Lote,
                LTRIM(RTRIM(ISNULL(d.Ubicacion, ''))) AS Ubicacion,
                ISNULL(d.Cantidad, 0) AS Enviada,
                ISNULL(d.CantidadRecibida, 0) AS Recibida,
                ISNULL(d.PrecioUnitarioDolares, 0) AS CostoUnitUSD,
                ISNULL(m.PrecioUnitarioDolares, 0) AS CostoMastUSD,
                ISNULL(st_o.StockDisp, 0) AS StockOrigenDisp,
                ISNULL(st_d.StockDisp, 0) AS StockDestinoDisp
            FROM WH_TransaccionDetalle d WITH (NOLOCK)
            LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = d.Item
            LEFT JOIN WH_ClaseLinea cl WITH (NOLOCK) ON cl.Linea = m.Linea
            OUTER APPLY (
                SELECT SUM(CASE WHEN ISNULL(l.StockActual,0)-ISNULL(l.StockComprometido,0)<0 THEN 0 ELSE ISNULL(l.StockActual,0)-ISNULL(l.StockComprometido,0) END) AS StockDisp
                FROM WH_ItemAlmacenLote l WITH (NOLOCK)
                WHERE l.Item = d.Item AND l.AlmacenCodigo = ?
            ) st_o
            OUTER APPLY (
                SELECT SUM(CASE WHEN ISNULL(l.StockActual,0)-ISNULL(l.StockComprometido,0)<0 THEN 0 ELSE ISNULL(l.StockActual,0)-ISNULL(l.StockComprometido,0) END) AS StockDisp
                FROM WH_ItemAlmacenLote l WITH (NOLOCK)
                WHERE l.Item = d.Item AND l.AlmacenCodigo = ?
            ) st_d
            WHERE d.TipoDocumento = ?
              AND LTRIM(RTRIM(d.NumeroDocumento)) = ?
            ORDER BY d.Secuencia ASC
            """,
            (orig_cod, dest_cod, tdoc, nro_nt_real),
        )

        lineas = []
        for lr in cur.fetchall():
            c_env = round(_to_float(lr[8]), 2)
            c_rec = c_env if (trans_cod == "TRA" or (rec_flag == "S" and _to_float(lr[9]) <= 0)) else round(_to_float(lr[9]), 2)
            c_pend = round(max(0.0, c_env - c_rec), 2) if rec_flag != "S" else 0.0
            cu = round(_to_float(lr[10]) or _to_float(lr[11]), 2)
            it_l = {
                "secuencia": int(_to_float(lr[0], 1)),
                "codigo_repuesto": _clean_str(lr[1]),
                "descripcion_repuesto": _clean_str(lr[2]),
                "unidad": _clean_str(lr[3]) or "UND",
                "linea": _clean_str(lr[4]),
                "numero_parte": _clean_str(lr[5]),
                "lote": _clean_str(lr[6]),
                "ubicacion": _clean_str(lr[7]),
                "cantidad_enviada": c_env,
                "cantidad_recibida": c_rec,
                "cantidad_pendiente": c_pend,
                "stock_origen_disp": round(_to_float(lr[12]), 2),
                "stock_destino_disp": round(_to_float(lr[13]), 2),
                "estado_linea": "RECIBIDO" if c_pend <= 0 else ("PARCIAL" if c_rec > 0 else "EN CAMINO"),
            }
            if ver_costos:
                it_l["costo_unit_usd"] = cu
                it_l["valor_usd"] = round(cu * (c_pend if c_pend > 0 else c_env), 2)
            lineas.append(it_l)

        ref_t = _clean_str(cab_nt[12])
        ref_n = _clean_str(cab_nt[13])
        return {
            "ok": True,
            "ver_costos": ver_costos,
            "cabecera": {
                "tipo_doc": _clean_str(cab_nt[1]) or "NT",
                "transaccion_cod": trans_cod,
                "numero": nro_nt_real,
                "doc_label": f"{_clean_str(cab_nt[1]) or 'NT'}-{nro_nt_real}",
                "estado": "RECIBIDO" if rec_flag == "S" else "EN TRANSITO",
                "fecha_salida": _fmt_dt(f_sal),
                "fecha_aprobacion": "",
                "fecha_requerida": "",
                "dias_transito": dias_tr,
                "almacen_origen_cod": orig_cod,
                "almacen_origen": _clean_str(cab_nt[6]) or orig_cod,
                "almacen_intermedio": "DIRECTO" if trans_cod == "TRA" else (_clean_str(cab_nt[7]) or "INTERMEDIO"),
                "almacen_destino_cod": dest_cod,
                "almacen_destino": dest_desc,
                "guia_remision": _clean_str(cab_nt[11]),
                "requisicion_ref": f"{ref_t}-{ref_n}" if (ref_t and ref_n) else ref_n,
                "nro_ingreso_destino": _clean_str(cab_nt[10]),
                "fecha_recepcion": _fmt_dt(f_rec) if trans_cod != "TRA" else _fmt_dt(f_sal),
                "usuario_despacho": _clean_str(cab_nt[14]),
                "usuario_recepcion": _clean_str(cab_nt[18]),
                "recibido_por": _clean_str(cab_nt[15]),
                "comentario": re.sub(r"\s+", " ", _clean_str(cab_nt[16])),
                "nts_vinculadas": [],
            },
            "lineas": lineas,
        }
    finally:
        conn.close()


@router.get("/exportar-xlsx")
def api_exportar_transito_almacenes_xlsx(
    estado: str = Query("en_transito"),
    dias_ventana: int = Query(180, ge=7, le=1500),
    almacen_origen: str = "",
    almacen_destino: str = "",
    q: str = "",
    solo_repuestos: int = Query(1, ge=0, le=1),
    incluir_directas: int = Query(0, ge=0, le=1),
    scope: DataScope = Depends(get_data_scope),
):
    import xlsxwriter
    from app_embudo.domains.exportaciones.router import (
        _crear_formatos_corporativos,
        _escribir_cabecera_ejecutiva,
    )

    if not scope.exportar:
        raise HTTPException(status_code=403, detail="Sin permiso para exportar reportes")

    ver_costos = bool(getattr(scope, "ver_costos", False))
    try:
        data = _consultar_transito_spring(
            estado=estado,
            dias_ventana=dias_ventana,
            almacen_origen=almacen_origen,
            almacen_destino=almacen_destino,
            q=q,
            solo_repuestos=bool(solo_repuestos),
            incluir_directas=bool(incluir_directas),
            ver_costos=ver_costos,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"No se pudo consultar transferencias en transito en Spring ERP: {exc}",
        )

    items = data["items"]
    rutas = data["rutas"]
    docs = data.get("documentos", [])
    k = data["kpis"]

    filtros_txt = [
        f"Estado: {estado.upper()}",
        f"Ventana: ultimos {dias_ventana} dias",
        f"Alcance: {'Solo Repuestos/Lub/Neu' if solo_repuestos else 'Todo (Incl. Herramientas/Insumos)'}",
    ]
    if incluir_directas and estado in ("recibidos", "todos"):
        filtros_txt.append("Incluye Traslados Directos (TRA)")
    if almacen_origen.strip():
        filtros_txt.append(f"Origen: {almacen_origen.strip().upper()}")
    if almacen_destino.strip():
        filtros_txt.append(f"Destino: {almacen_destino.strip().upper()}")
    if q.strip():
        filtros_txt.append(f"Buscar: {q.strip()}")
    filtros_txt.append(f"Emitido: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    meta_txt = "   •   ".join(filtros_txt)

    kpi_partes = [
        f"Documentos: {k['total_transferencias']:,}",
        f"Lineas Repuesto: {k['total_lineas']:,}",
        f"SKUs Unicos: {k['skus_unicos']:,}",
        f"Unidades Pendientes/Camino: {k['unidades_en_transito']:,.2f}",
        f"Demoradas: {k['transferencias_demoradas_7d']:,}",
    ]
    if ver_costos:
        kpi_partes.append(f"Valorizado Costo USD: ${k.get('valor_transito_usd', 0.0):,.2f}")
    kpi_txt = "RESUMEN TRANSFERENCIAS ENTRE ALMACENES   |   " + "   |   ".join(kpi_partes)

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"constant_memory": True, "nan_inf_to_errors": True})
    fmts = _crear_formatos_corporativos(wb)
    col_fmt_map = {
        "str": fmts["col_txt"],
        "ctr": fmts["col_ctr"],
        "int": fmts["col_int"],
        "usd": fmts["col_usd"],
    }

    # Hoja 1: Detalle por Linea de Repuesto
    ws = wb.add_worksheet("Repuestos_En_Transito")
    ws.set_tab_color("#074F69")
    ws.hide_gridlines(0)
    ws.set_landscape()
    ws.fit_to_pages(1, 0)
    ws.repeat_rows(0, 3)

    cols_det = [
        ("Nro Transferencia / RQ", 19, "ctr"),
        ("Guia Remision", 18, "ctr"),
        ("Requisicion Ref", 16, "ctr"),
        ("Fecha Salida / RQ", 18, "ctr"),
        ("Dias en Transito", 15, "int"),
        ("Estado Transito", 25, "ctr"),
        ("Cod. Origen", 13, "ctr"),
        ("Almacen Salida (Origen)", 28, "str"),
        ("Cod. Destino", 13, "ctr"),
        ("Almacen Llegada (Destino)", 28, "str"),
        ("Codigo Repuesto", 18, "ctr"),
        ("Descripcion Repuesto", 38, "str"),
        ("Nro Parte", 16, "ctr"),
        ("Linea", 18, "str"),
        ("Unidad", 9, "ctr"),
        ("Cant. Solicitada/Enviada", 16, "int"),
        ("Cant. Atendida/Recibida", 16, "int"),
        ("Cant. en Transito", 17, "int"),
    ]
    if ver_costos:
        cols_det.extend([
            ("Costo Unit. USD", 15, "usd"),
            ("Valorizado USD", 18, "usd"),
        ])
    cols_det.extend([
        ("Etapa", 13, "ctr"),
        ("Doc. Ingreso (TII)", 17, "ctr"),
        ("Fecha Recepcion", 18, "ctr"),
        ("Usuario Despacho/RQ", 17, "ctr"),
        ("Usuario Recepcion", 17, "ctr"),
        ("Observacion / Comentario", 38, "str"),
    ])

    _escribir_cabecera_ejecutiva(
        ws,
        len(cols_det),
        "Transferencias y Transito entre Almacenes — Spring ERP en Vivo",
        meta_txt,
        kpi_txt,
        fmts,
    )
    for ci, (cname, cwidth, ctype) in enumerate(cols_det):
        ws.set_column(ci, ci, cwidth, col_fmt_map[ctype])
        h_fmt = fmts["hdr_right"] if ctype in ("int", "usd") else (fmts["hdr_center"] if ctype == "ctr" else fmts["hdr_left"])
        ws.write(3, ci, cname, h_fmt)
    ws.set_row(3, 25)

    r_idx = 4
    for it in items:
        row_vals = [
            it.get("doc_label") or f"{it['tipo_doc']}-{it['nro_transferencia']}",
            it["guia_remision"],
            it["requisicion_ref"],
            it["fecha_salida"],
            int(it["dias_transito"]),
            it["estado_transito"],
            it["almacen_origen_cod"],
            it["almacen_origen"],
            it["almacen_destino_cod"],
            it["almacen_destino"],
            it["codigo_repuesto"],
            it["descripcion_repuesto"],
            it["numero_parte"],
            it["linea"],
            it["unidad"],
            float(it["cantidad_enviada"]),
            float(it["cantidad_recibida"]),
            float(it["cantidad_en_transito"]),
        ]
        if ver_costos:
            row_vals.extend([
                float(it.get("costo_unit_usd") or 0.0),
                float(it.get("valor_transito_usd") or 0.0),
            ])
        row_vals.extend([
            it.get("etapa", "TRANSITO"),
            it["nro_ingreso_destino"],
            it["fecha_recepcion"],
            it["usuario_despacho"],
            it.get("usuario_recepcion", ""),
            it["comentario"],
        ])
        ws.write_row(r_idx, 0, row_vals)
        sem = it["semaforo"]
        st_fmt = (
            fmts["st_pos"] if sem == "recibido" else
            fmts["st_crit"] if sem == "demorado" else
            fmts["st_warn"] if sem in ("alerta", "parcial") else
            fmts["st_info"]
        )
        ws.write(r_idx, 5, it["estado_transito"], st_fmt)
        r_idx += 1

    if not items:
        ws.write(4, 0, "Sin registros de transferencia para los filtros seleccionados.", fmts["txt"])
        r_idx = 5

    ws.freeze_panes(4, 0)
    ws.autofilter(3, 0, max(3, r_idx - 1), len(cols_det) - 1)

    # Hoja 2: Resumen por Guia / Documento (NT / RQ)
    ws_d = wb.add_worksheet("Guias_y_Documentos")
    ws_d.set_tab_color("#2563EB")
    ws_d.hide_gridlines(0)
    ws_d.set_landscape()
    ws_d.fit_to_pages(1, 0)
    ws_d.repeat_rows(0, 3)

    cols_d = [
        ("Documento", 18, "ctr"),
        ("Guia Remision", 18, "ctr"),
        ("Requisicion Ref", 16, "ctr"),
        ("Fecha Salida / RQ", 18, "ctr"),
        ("Dias", 10, "int"),
        ("Estado", 24, "ctr"),
        ("Almacen Origen", 26, "str"),
        ("Almacen Destino", 26, "str"),
        ("SKUs", 10, "int"),
        ("Und. Enviadas", 15, "int"),
        ("Und. Recibidas", 15, "int"),
        ("Und. Pendientes", 16, "int"),
    ]
    if ver_costos:
        cols_d.append(("Valorizado USD", 18, "usd"))
    cols_d.extend([
        ("Doc. Ingreso TII", 16, "ctr"),
        ("Fecha Recepcion", 18, "ctr"),
        ("Usuario", 16, "ctr"),
        ("Comentario", 34, "str"),
    ])

    _escribir_cabecera_ejecutiva(
        ws_d,
        len(cols_d),
        "Resumen por Guia / Nota de Transferencia (NT / RQ)",
        meta_txt,
        kpi_txt,
        fmts,
    )
    for ci, (cname, cwidth, ctype) in enumerate(cols_d):
        ws_d.set_column(ci, ci, cwidth, col_fmt_map[ctype])
        h_fmt = fmts["hdr_right"] if ctype in ("int", "usd") else (fmts["hdr_center"] if ctype == "ctr" else fmts["hdr_left"])
        ws_d.write(3, ci, cname, h_fmt)
    ws_d.set_row(3, 25)

    rd_idx = 4
    for dc in docs:
        dv = [
            dc["doc_label"],
            dc["guia_remision"],
            dc["requisicion_ref"],
            dc["fecha_salida"],
            int(dc["dias_transito"]),
            dc["estado_transito"],
            f"{dc['almacen_origen_cod']} - {dc['almacen_origen']}",
            f"{dc['almacen_destino_cod']} - {dc['almacen_destino']}",
            int(dc["skus_unicos"]),
            float(dc["unidades_enviadas"]),
            float(dc["unidades_recibidas"]),
            float(dc["unidades_en_transito"]),
        ]
        if ver_costos:
            dv.append(float(dc.get("valor_usd") or 0.0))
        dv.extend([
            dc["nro_ingreso_destino"],
            dc["fecha_recepcion"],
            dc["usuario_despacho"],
            dc["comentario"],
        ])
        ws_d.write_row(rd_idx, 0, dv)
        rd_idx += 1

    ws_d.freeze_panes(4, 0)
    ws_d.autofilter(3, 0, max(3, rd_idx - 1), len(cols_d) - 1)

    # Hoja 3: Resumen por Ruta (Almacen Origen -> Almacen Destino)
    ws_r = wb.add_worksheet("Resumen_Rutas_Almacen")
    ws_r.set_tab_color("#0D9488")
    ws_r.hide_gridlines(0)
    ws_r.set_landscape()
    ws_r.fit_to_pages(1, 0)
    ws_r.repeat_rows(0, 3)

    cols_r = [
        ("Cod. Origen", 14, "ctr"),
        ("Almacen Salida (Origen)", 30, "str"),
        ("Cod. Destino", 14, "ctr"),
        ("Almacen Llegada (Destino)", 30, "str"),
        ("Documentos (NT/RQ)", 18, "int"),
        ("Demorados", 12, "int"),
        ("SKUs Unicos", 14, "int"),
        ("Lineas Items", 14, "int"),
        ("Unidades Enviadas", 18, "int"),
        ("Unidades Pend./Camino", 20, "int"),
        ("Prom. Dias", 13, "int"),
        ("Max. Dias", 13, "int"),
    ]
    if ver_costos:
        cols_r.append(("Valorizado Costo USD", 20, "usd"))

    _escribir_cabecera_ejecutiva(
        ws_r,
        len(cols_r),
        "Resumen de Rutas de Transferencia (Almacen Salida -> Almacen Destino)",
        meta_txt,
        kpi_txt,
        fmts,
    )
    for ci, (cname, cwidth, ctype) in enumerate(cols_r):
        ws_r.set_column(ci, ci, cwidth, col_fmt_map[ctype])
        h_fmt = fmts["hdr_right"] if ctype in ("int", "usd") else (fmts["hdr_center"] if ctype == "ctr" else fmts["hdr_left"])
        ws_r.write(3, ci, cname, h_fmt)
    ws_r.set_row(3, 25)

    rr_idx = 4
    for rt in rutas:
        rv = [
            rt["origen_cod"],
            rt["origen_desc"],
            rt["destino_cod"],
            rt["destino_desc"],
            int(rt["guias_docs"]),
            int(rt.get("docs_demorados", 0)),
            int(rt["skus_unicos"]),
            int(rt["lineas"]),
            float(rt["unidades_enviadas"]),
            float(rt["unidades_en_transito"]),
            float(rt.get("prom_dias_transito", 0.0)),
            int(rt["max_dias_transito"]),
        ]
        if ver_costos:
            rv.append(float(rt.get("valor_usd") or 0.0))
        ws_r.write_row(rr_idx, 0, rv)
        rr_idx += 1

    if rutas:
        ws_r.set_row(rr_idx, 22)
        ws_r.write(rr_idx, 0, "TOTAL GENERAL", fmts["tot_txt"])
        ws_r.write(rr_idx, 1, f"{len(rutas)} rutas activas", fmts["tot_txt"])
        ws_r.write(rr_idx, 2, "", fmts["tot_txt"])
        ws_r.write(rr_idx, 3, "", fmts["tot_txt"])
        ws_r.write(rr_idx, 4, int(k["total_transferencias"]), fmts["tot_int"])
        ws_r.write(rr_idx, 5, int(k["transferencias_demoradas_7d"]), fmts["tot_int"])
        ws_r.write(rr_idx, 6, int(k["skus_unicos"]), fmts["tot_int"])
        ws_r.write(rr_idx, 7, int(k["total_lineas"]), fmts["tot_int"])
        ws_r.write(rr_idx, 8, float(k["unidades_enviadas"]), fmts["tot_dec"])
        ws_r.write(rr_idx, 9, float(k["unidades_en_transito"]), fmts["tot_dec"])
        ws_r.write(rr_idx, 10, "", fmts["tot_txt"])
        ws_r.write(rr_idx, 11, max((x["max_dias_transito"] for x in rutas), default=0), fmts["tot_int"])
        if ver_costos:
            ws_r.write(rr_idx, 12, float(k.get("valor_transito_usd") or 0.0), fmts["tot_usd"])
        rr_idx += 1

    ws_r.freeze_panes(4, 0)
    ws_r.autofilter(3, 0, max(3, rr_idx - 2 if rutas else 4), len(cols_r) - 1)

    wb.close()
    buf.seek(0)
    fname = f"Transferencias_Entre_Almacenes_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )
