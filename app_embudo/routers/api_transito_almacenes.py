import io
import re
import time
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse

from app_embudo.core.security import DataScope, get_data_scope, require_module_or_roles
from app_embudo.core.zona_asesores_scope import coincide_asesor_zona, obtener_zona_jefe_scope
from app_embudo.integrations.spring_erp import open_spring_connection

router = APIRouter(
    prefix="/api/transito-almacenes",
    tags=["Repuestos en Transito entre Almacenes"],
    dependencies=[
        Depends(
            require_module_or_roles(
                "transito_almacenes",
                "ADMIN_MAESTRO",
                "GERENCIA_REPUESTOS",
                "JEFE_ABASTECIMIENTO",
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

ESTADO_RQ_MAP = {
    "PR": "En Preparación",
    "RV": "Revisada",
    "RE": "Rechazada",
    "AP": "Aprobada",
    "CO": "Completada",
    "CE": "Cerrada",
    "AN": "Anulada",
    "CA": "Anulada",
}

PRIORIDAD_MAP = {
    "3": "Muy Urgente",
    "2": "Urgente",
    "1": "Normal",
}


def _resolver_zona_jefe_scope(scope) -> str:
    return obtener_zona_jefe_scope(scope)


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
            ISNULL(st_orig.StockOrigDisp, 0) AS StockOrigenDisp,
            LTRIM(RTRIM(ISNULL(p_prep.NombreCompleto, rc.UltimoUsuario))) AS CreadorRQ,
            LTRIM(RTRIM(ISNULL(p_rev.NombreCompleto, ''))) AS RevisorRQ,
            LTRIM(RTRIM(ISNULL(p_apr.NombreCompleto, ''))) AS AprobadorRQ,
            rc.FechaRevision,
            LTRIM(RTRIM(ISNULL(rc.PrioridadCodigo, '1'))) AS PrioCod,
            LTRIM(RTRIM(ISNULL(rc.UnidadNegocio, ''))) AS UnidNeg,
            LTRIM(RTRIM(ISNULL(cc_m.LocalName, ISNULL(rc.CentroCosto, '')))) AS CCDesc,
            LTRIM(RTRIM(ISNULL(cro.DescripcionLocal, ISNULL(rc.Clasificacion, '')))) AS ClasifDesc
        FROM WH_Requisiciones rc WITH (NOLOCK)
        INNER JOIN WH_RequisicionDetalle rd WITH (NOLOCK)
            ON rd.CompaniaSocio = rc.CompaniaSocio
           AND rd.RequisicionNumero = rc.RequisicionNumero
        LEFT JOIN WH_AlmacenMast ao WITH (NOLOCK)
            ON ao.AlmacenCodigo = rc.AlmacenCodigo
        LEFT JOIN WH_AlmacenMast ad WITH (NOLOCK)
            ON ad.AlmacenCodigo = rc.DireccionDestino
        LEFT JOIN PersonaMast p_prep WITH (NOLOCK)
            ON p_prep.Persona = rc.PreparadaPor
        LEFT JOIN PersonaMast p_rev WITH (NOLOCK)
            ON p_rev.Persona = rc.RevisadaPor
        LEFT JOIN PersonaMast p_apr WITH (NOLOCK)
            ON p_apr.Persona = rc.AprobadaPor
        LEFT JOIN AC_CostCenterMst cc_m WITH (NOLOCK)
            ON cc_m.CostCenter = COALESCE(NULLIF(rc.DefaultPrime, ''), rc.CentroCosto)
        LEFT JOIN WH_ClasificacionRequOrden cro WITH (NOLOCK)
            ON cro.Clasificacion = rc.Clasificacion AND cro.RequisicionOrdenCompraFlag = 'R'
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
        creador_rq = _clean_str(r[25]) or usuario
        revisor_rq = _clean_str(r[26])
        aprobador_rq = _clean_str(r[27])
        f_rev_dt = _fmt_dt(r[28])
        prio_cod = _clean_str(r[29]) or "1"
        unid_neg = _clean_str(r[30]).upper()
        cc_desc = _clean_str(r[31])
        clasif_desc = _clean_str(r[32])
        prio_lbl = PRIORIDAD_MAP.get(prio_cod, "Normal")
        est_rq_lbl = ESTADO_RQ_MAP.get(est_cab, est_cab or "Activa")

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
                f"{nro_rq} {ref_doc} {clasif} {clasif_desc} {orig_cod} {orig_desc} {dest_cod} {dest_desc} "
                f"{sku} {desc_rep} {nro_parte} {linea_desc} {comentario} {usuario} {creador_rq} {aprobador_rq} {revisor_rq} {unid_neg} {cc_desc} {prio_lbl}"
            ).lower()
            if q_f not in haystack:
                continue

        rec = {
            "etapa": "RQ",
            "transaccion_cod": clasif,
            "tipo_doc": "RQ",
            "nro_transferencia": nro_rq,
            "nro_rq_raw": nro_rq,
            "doc_label": f"RQ-{nro_rq}",
            "fecha_salida": f_prep_dt,
            "fecha_dia": f_prep_d,
            "fecha_aprobacion": f_aprob_dt,
            "fecha_revision": f_rev_dt,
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
            "creador_rq": creador_rq,
            "revisor_rq": revisor_rq,
            "aprobador_rq": aprobador_rq,
            "prioridad_cod": prio_cod,
            "prioridad_lbl": prio_lbl,
            "unidad_negocio": unid_neg,
            "centro_costo_desc": cc_desc,
            "clasificacion_desc": clasif_desc,
            "estado_rq_cod": est_cab,
            "estado_rq_lbl": est_rq_lbl,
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

        # Conteo rapido de RQ pendientes para el badge/KPI superior (estricto por zona si aplica)
        zf_pre = _clean_str(zona_filtro).upper()
        try:
            _rep_sql = (
                "AND ISNULL(m.Linea, '') NOT IN ('03','04','05','07','08','09','10','11','12','13','14','18','22','MCNA') AND rc.AlmacenCodigo NOT LIKE 'HERR%' AND rc.DireccionDestino NOT LIKE 'HERR%'"
                if solo_rep_b
                else ""
            )
            if zf_pre in ("SUR", "NORTE"):
                cur.execute(
                    f"""
                    SELECT
                        LTRIM(RTRIM(rc.RequisicionNumero)),
                        LTRIM(RTRIM(ISNULL(p_prep.NombreCompleto, rc.UltimoUsuario))),
                        ISNULL(rd.CantidadPedida, 0) - ISNULL(rd.CantidadRecibida, 0)
                    FROM WH_Requisiciones rc WITH (NOLOCK)
                    INNER JOIN WH_RequisicionDetalle rd WITH (NOLOCK)
                        ON rd.CompaniaSocio = rc.CompaniaSocio AND rd.RequisicionNumero = rc.RequisicionNumero
                    LEFT JOIN PersonaMast p_prep WITH (NOLOCK) ON p_prep.Persona = rc.PreparadaPor
                    LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = rd.Item
                    WHERE rc.ComprasAlmacenFlag = 'A'
                      AND ISNULL(rc.Estado, '') IN ('AP', 'RV')
                      AND ISNULL(rd.Estado, '') NOT IN ('AN', 'CE', 'CO')
                      AND (ISNULL(rd.CantidadPedida, 0) - ISNULL(rd.CantidadRecibida, 0)) > 0
                      AND ISNULL(rc.DireccionDestino, '') <> ''
                      AND rc.FechaPreparacion >= DATEADD(DAY, -{min(dias_i, 180)}, GETDATE())
                      {_rep_sql}
                    """
                )
                _rq_z_set = set()
                _rq_z_und = 0.0
                for _rn, _cr_n, _pq in cur.fetchall():
                    if coincide_asesor_zona(_clean_str(_cr_n), zf_pre):
                        _rq_z_set.add(_clean_str(_rn))
                        _rq_z_und += _to_float(_pq, 0.0)
                rq_kpis_extra["rq_pendientes_docs"] = len(_rq_z_set)
                rq_kpis_extra["rq_pendientes_und"] = round(_rq_z_und, 2)
            else:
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
                      {_rep_sql}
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
                    LTRIM(RTRIM(ISNULL(h_in.UltimoUsuario, ''))) AS UsuarioRecepcion,
                    LTRIM(RTRIM(ISNULL(rc.RequisicionNumero, ''))) AS NroRQRaw,
                    LTRIM(RTRIM(ISNULL(rc.Estado, ''))) AS EstadoRQ,
                    rc.FechaAprobacion AS FechaAprobRQ,
                    rc.FechaRevision AS FechaRevRQ,
                    LTRIM(RTRIM(ISNULL(p_prep.NombreCompleto, ISNULL(rc.UltimoUsuario, '')))) AS CreadorRQ,
                    LTRIM(RTRIM(ISNULL(p_rev.NombreCompleto, ''))) AS RevisorRQ,
                    LTRIM(RTRIM(ISNULL(p_apr.NombreCompleto, ''))) AS AprobadorRQ,
                    LTRIM(RTRIM(ISNULL(rc.PrioridadCodigo, ''))) AS PrioCod,
                    LTRIM(RTRIM(ISNULL(rc.UnidadNegocio, ''))) AS UnidNeg,
                    LTRIM(RTRIM(ISNULL(cc_m.LocalName, ISNULL(rc.CentroCosto, '')))) AS CCDesc,
                    LTRIM(RTRIM(ISNULL(cro.DescripcionLocal, ISNULL(rc.Clasificacion, '')))) AS ClasifDesc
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
                LEFT JOIN WH_Requisiciones rc WITH (NOLOCK)
                    ON rc.CompaniaSocio = h.CompaniaSocio
                   AND LTRIM(RTRIM(ISNULL(h.ReferenciaTipoDocumento, ''))) = 'RQ'
                   AND LTRIM(RTRIM(ISNULL(h.ReferenciaNumeroDocumento, ''))) <> ''
                   AND rc.RequisicionNumero = h.ReferenciaNumeroDocumento
                LEFT JOIN PersonaMast p_prep WITH (NOLOCK)
                    ON p_prep.Persona = rc.PreparadaPor
                LEFT JOIN PersonaMast p_rev WITH (NOLOCK)
                    ON p_rev.Persona = rc.RevisadaPor
                LEFT JOIN PersonaMast p_apr WITH (NOLOCK)
                    ON p_apr.Persona = rc.AprobadaPor
                LEFT JOIN AC_CostCenterMst cc_m WITH (NOLOCK)
                    ON cc_m.CostCenter = COALESCE(NULLIF(rc.DefaultPrime, ''), rc.CentroCosto)
                LEFT JOIN WH_ClasificacionRequOrden cro WITH (NOLOCK)
                    ON cro.Clasificacion = rc.Clasificacion AND cro.RequisicionOrdenCompraFlag = 'R'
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
                nro_rq_raw = _clean_str(r[36]) if len(r) > 36 else ""
                est_rq_cod = _clean_str(r[37]).upper() if len(r) > 37 else ""
                f_apr_rq = _fmt_dt(r[38]) if len(r) > 38 else ""
                f_rev_rq = _fmt_dt(r[39]) if len(r) > 39 else ""
                creador_rq = _clean_str(r[40]) if len(r) > 40 else ""
                revisor_rq = _clean_str(r[41]) if len(r) > 41 else ""
                aprobador_rq = _clean_str(r[42]) if len(r) > 42 else ""
                prio_cod = _clean_str(r[43]) if len(r) > 43 else ""
                unid_neg = _clean_str(r[44]).upper() if len(r) > 44 else ""
                cc_desc = _clean_str(r[45]) if len(r) > 45 else ""
                clasif_desc = _clean_str(r[46]) if len(r) > 46 else ""
                est_rq_lbl = ESTADO_RQ_MAP.get(est_rq_cod, est_rq_cod) if est_rq_cod else ""
                prio_lbl = PRIORIDAD_MAP.get(prio_cod, "Normal") if prio_cod else ""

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
                if not nro_rq_raw and ref_tipo.upper() == "RQ" and ref_nro:
                    nro_rq_raw = ref_nro

                if q_f:
                    haystack = (
                        f"{nro_tr} {guia} {ref_doc} {nro_rq_raw} {orig_cod} {orig_desc} {dest_cod} {dest_desc} "
                        f"{sku} {desc_rep} {nro_parte} {linea} {comentario} {usuario} {usuario_rec} {recibido_por} {nro_tii} "
                        f"{creador_rq} {aprobador_rq} {revisor_rq} {unid_neg} {cc_desc} {clasif_desc} {prio_lbl}"
                    ).lower()
                    if q_f not in haystack:
                        continue

                rec = {
                    "etapa": "DIRECTO" if trans_cod == "TRA" else ("RECIBIDO" if es_recibido else "TRANSITO"),
                    "transaccion_cod": trans_cod,
                    "tipo_doc": tipo_doc,
                    "nro_transferencia": nro_tr,
                    "nro_rq_raw": nro_rq_raw,
                    "doc_label": f"{tipo_doc}-{nro_tr}",
                    "fecha_salida": fecha_dt,
                    "fecha_dia": fecha_d,
                    "fecha_aprobacion": f_apr_rq,
                    "fecha_revision": f_rev_rq,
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
                    "creador_rq": creador_rq,
                    "revisor_rq": revisor_rq,
                    "aprobador_rq": aprobador_rq,
                    "prioridad_cod": prio_cod,
                    "prioridad_lbl": prio_lbl,
                    "unidad_negocio": unid_neg,
                    "centro_costo_desc": cc_desc,
                    "clasificacion_desc": clasif_desc,
                    "estado_rq_cod": est_rq_cod,
                    "estado_rq_lbl": est_rq_lbl,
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
                    "estado_cabecera": est_rq_cod or "PR",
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
        items = [it for it in items if coincide_asesor_zona(it.get("creador_rq", ""), zf)]
        almacenes_origen_map = {}
        almacenes_destino_map = {}
        for _it in items:
            if _it.get("almacen_origen_cod"):
                almacenes_origen_map[_it["almacen_origen_cod"]] = _it.get("almacen_origen") or _it["almacen_origen_cod"]
            if _it.get("almacen_destino_cod"):
                almacenes_destino_map[_it["almacen_destino_cod"]] = _it.get("almacen_destino") or _it["almacen_destino_cod"]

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
                "nro_rq_raw": it.get("nro_rq_raw", ""),
                "doc_label": it["doc_label"],
                "fecha_salida": it["fecha_salida"],
                "fecha_aprobacion": it.get("fecha_aprobacion", ""),
                "fecha_revision": it.get("fecha_revision", ""),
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
                "creador_rq": it.get("creador_rq", ""),
                "revisor_rq": it.get("revisor_rq", ""),
                "aprobador_rq": it.get("aprobador_rq", ""),
                "prioridad_cod": it.get("prioridad_cod", ""),
                "prioridad_lbl": it.get("prioridad_lbl", ""),
                "unidad_negocio": it.get("unidad_negocio", ""),
                "centro_costo_desc": it.get("centro_costo_desc", ""),
                "clasificacion_desc": it.get("clasificacion_desc", ""),
                "estado_rq_cod": it.get("estado_rq_cod", ""),
                "estado_rq_lbl": it.get("estado_rq_lbl", ""),
                "estado_cabecera": it.get("estado_cabecera", ""),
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

    creadores_cnt = {}
    unidades_cnt = {}
    for d_c in documentos:
        cr_n = _clean_str(d_c.get("creador_rq"))
        if cr_n:
            creadores_cnt[cr_n] = creadores_cnt.get(cr_n, 0) + 1
        un_n = _clean_str(d_c.get("unidad_negocio")).upper()
        if un_n:
            unidades_cnt[un_n] = unidades_cnt.get(un_n, 0) + 1

    filtros_disponibles = {
        "origenes": [
            {"codigo": k, "descripcion": v}
            for k, v in sorted(almacenes_origen_map.items(), key=lambda kv: kv[0])
        ],
        "destinos": [
            {"codigo": k, "descripcion": v}
            for k, v in sorted(almacenes_destino_map.items(), key=lambda kv: kv[0])
        ],
        "creadores": [
            {"nombre": k, "docs": v}
            for k, v in sorted(creadores_cnt.items(), key=lambda kv: kv[0])
        ],
        "unidades": [
            {"codigo": k, "docs": v}
            for k, v in sorted(unidades_cnt.items(), key=lambda kv: kv[0])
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


def _recalcular_resumen_transito(items: list, *, est_norm: str, ver_costos: bool, rq_kpis_extra: dict):
    umbral_demora = 5 if est_norm == "rq_pendientes" else 7
    docs_unicos = {it["doc_label"] for it in items}
    skus_unicos = {it["codigo_repuesto"] for it in items if it.get("codigo_repuesto")}
    und_transito = round(sum(float(it.get("cantidad_en_transito") or 0.0) for it in items), 2)
    und_enviadas = round(sum(float(it.get("cantidad_enviada") or 0.0) for it in items), 2)
    und_recibidas = round(sum(float(it.get("cantidad_recibida") or 0.0) for it in items), 2)
    docs_demorados = {
        it["doc_label"]
        for it in items
        if (not it.get("es_recibido")) and int(it.get("dias_transito") or 0) > umbral_demora
    }
    val_transito_usd = (
        round(sum(float(it.get("valor_transito_usd") or 0.0) for it in items), 2)
        if ver_costos
        else 0.0
    )

    rutas_acc = {}
    docs_acc = {}
    asesores_acc = {}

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
        if (not it.get("es_recibido")) and int(it.get("dias_transito") or 0) > umbral_demora:
            b["docs_dem_set"].add(it["doc_label"])
        if it.get("codigo_repuesto"):
            b["skus_set"].add(it["codigo_repuesto"])
        b["lineas"] += 1
        b["unidades_enviadas"] += float(it.get("cantidad_enviada") or 0.0)
        b["unidades_recibidas"] += float(it.get("cantidad_recibida") or 0.0)
        b["unidades_en_transito"] += float(it.get("cantidad_en_transito") or 0.0)
        b["sum_dias"] += int(it.get("dias_transito") or 0)
        if ver_costos:
            b["valor_usd"] += float(it.get("valor_transito_usd") or 0.0)
        if int(it.get("dias_transito") or 0) > b["max_dias"]:
            b["max_dias"] = int(it.get("dias_transito") or 0)

        dk = (it["tipo_doc"], it["nro_transferencia"])
        if dk not in docs_acc:
            docs_acc[dk] = {
                "etapa": it["etapa"],
                "transaccion_cod": it["transaccion_cod"],
                "tipo_doc": it["tipo_doc"],
                "nro_transferencia": it["nro_transferencia"],
                "nro_rq_raw": it.get("nro_rq_raw", ""),
                "doc_label": it["doc_label"],
                "fecha_salida": it["fecha_salida"],
                "fecha_aprobacion": it.get("fecha_aprobacion", ""),
                "fecha_revision": it.get("fecha_revision", ""),
                "dias_transito": int(it.get("dias_transito") or 0),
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
                "creador_rq": it.get("creador_rq", ""),
                "revisor_rq": it.get("revisor_rq", ""),
                "aprobador_rq": it.get("aprobador_rq", ""),
                "prioridad_cod": it.get("prioridad_cod", ""),
                "prioridad_lbl": it.get("prioridad_lbl", ""),
                "unidad_negocio": it.get("unidad_negocio", ""),
                "centro_costo_desc": it.get("centro_costo_desc", ""),
                "clasificacion_desc": it.get("clasificacion_desc", ""),
                "estado_rq_cod": it.get("estado_rq_cod", ""),
                "estado_rq_lbl": it.get("estado_rq_lbl", ""),
                "estado_cabecera": it.get("estado_cabecera", ""),
                "comentario": it["comentario"],
                "es_recibido": bool(it.get("es_recibido")),
                "es_rq_pendiente": bool(it.get("es_rq_pendiente")),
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
        if it.get("codigo_repuesto"):
            d_obj["skus_set"].add(it["codigo_repuesto"])
        d_obj["lineas"] += 1
        d_obj["unidades_enviadas"] += float(it.get("cantidad_enviada") or 0.0)
        d_obj["unidades_recibidas"] += float(it.get("cantidad_recibida") or 0.0)
        d_obj["unidades_en_transito"] += float(it.get("cantidad_en_transito") or 0.0)
        if ver_costos:
            d_obj["valor_usd"] += float(it.get("valor_transito_usd") or 0.0)
        if it["semaforo"] == "demorado":
            d_obj["semaforo"] = "demorado"
            d_obj["estado_transito"] = it["estado_transito"]
        elif it["semaforo"] == "parcial" and d_obj["semaforo"] != "demorado":
            d_obj["semaforo"] = "parcial"
            d_obj["estado_transito"] = "RECEPCION PARCIAL"

        ak = _clean_str(it.get("creador_rq")) or _clean_str(it.get("usuario_despacho")) or "SIN ASIGNAR"
        if ak not in asesores_acc:
            asesores_acc[ak] = {
                "asesor": ak,
                "unidad_negocio": _clean_str(it.get("unidad_negocio")),
                "docs_set": set(),
                "docs_dem_set": set(),
                "skus_set": set(),
                "lineas": 0,
                "unidades_enviadas": 0.0,
                "unidades_recibidas": 0.0,
                "unidades_en_transito": 0.0,
                "valor_usd": 0.0,
            }
        a_o = asesores_acc[ak]
        a_o["docs_set"].add(it["doc_label"])
        if (not it.get("es_recibido")) and int(it.get("dias_transito") or 0) > umbral_demora:
            a_o["docs_dem_set"].add(it["doc_label"])
        if it.get("codigo_repuesto"):
            a_o["skus_set"].add(it["codigo_repuesto"])
        a_o["lineas"] += 1
        a_o["unidades_enviadas"] += float(it.get("cantidad_enviada") or 0.0)
        a_o["unidades_recibidas"] += float(it.get("cantidad_recibida") or 0.0)
        a_o["unidades_en_transito"] += float(it.get("cantidad_en_transito") or 0.0)
        if ver_costos:
            a_o["valor_usd"] += float(it.get("valor_transito_usd") or 0.0)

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

    asesores = []
    for a_o in asesores_acc.values():
        asesores.append({
            "asesor": a_o["asesor"],
            "unidad_negocio": a_o["unidad_negocio"],
            "docs_cnt": len(a_o["docs_set"]),
            "docs_demorados": len(a_o["docs_dem_set"]),
            "skus_unicos": len(a_o["skus_set"]),
            "lineas": a_o["lineas"],
            "unidades_enviadas": round(a_o["unidades_enviadas"], 2),
            "unidades_recibidas": round(a_o["unidades_recibidas"], 2),
            "unidades_en_transito": round(a_o["unidades_en_transito"], 2),
            "valor_usd": round(a_o["valor_usd"], 2),
        })
    asesores.sort(key=lambda x: (-x["docs_cnt"], -x["unidades_en_transito"], x["asesor"]))

    kpis = {
        "total_transferencias": len(docs_unicos),
        "total_lineas": len(items),
        "skus_unicos": len(skus_unicos),
        "unidades_en_transito": und_transito,
        "unidades_enviadas": und_enviadas,
        "unidades_recibidas": und_recibidas,
        "transferencias_demoradas_7d": len(docs_demorados),
        "rutas_activas": len(rutas),
        "rq_pendientes_docs": rq_kpis_extra.get("rq_pendientes_docs", 0),
        "rq_pendientes_und": rq_kpis_extra.get("rq_pendientes_und", 0.0),
    }
    if ver_costos:
        kpis["valor_transito_usd"] = val_transito_usd
    return documentos, rutas, asesores, kpis


def _match_filtros_transito_client(row: dict, *, creador_f: str, rq_est_norm: str, prio_f: str, uneg_f: str) -> bool:
    if creador_f:
        cr = _clean_str(row.get("creador_rq")).upper()
        ud = _clean_str(row.get("usuario_despacho")).upper()
        if cr != creador_f and ud != creador_f:
            return False
    if prio_f and _clean_str(row.get("prioridad_cod")) != prio_f:
        return False
    if uneg_f and _clean_str(row.get("unidad_negocio")).upper() != uneg_f:
        return False
    if rq_est_norm in ("", "todas", "todos"):
        return True
    sem = _clean_str(row.get("semaforo")).lower()
    est_rq_c = _clean_str(row.get("estado_rq_cod") or "").upper()
    if rq_est_norm == "demoradas":
        return (not row.get("es_recibido")) and sem == "demorado"
    if rq_est_norm == "en_camino":
        return (not row.get("es_recibido")) and row.get("etapa") == "TRANSITO"
    if rq_est_norm == "parcial":
        return sem == "parcial"
    if rq_est_norm == "recibidos":
        return bool(row.get("es_recibido"))
    if rq_est_norm in ("PR", "RV", "RE", "AP", "CO", "CE", "AN"):
        return est_rq_c == rq_est_norm
    return True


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
            zona_filtro=_resolver_zona_jefe_scope(scope),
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


@router.get("/rq/{nro_rq}/pdf")
def api_pdf_requisicion_transito(
    nro_rq: str,
    download: int = Query(0, ge=0, le=1),
    scope: DataScope = Depends(get_data_scope),
):
    """Genera el PDF oficial estilo Spring ERP de una Requisicion (RQ) vinculada a transferencias entre almacenes."""
    from app_embudo.routers.oc_pdf_builder import generar_pdf_orden_compra

    doc_key = _clean_str(nro_rq)
    if doc_key.upper().startswith("RQ-"):
        doc_key = doc_key[3:].strip()
    if not doc_key or not re.fullmatch(r"[A-Za-z0-9]{1,15}", doc_key):
        raise HTTPException(status_code=400, detail="Numero de Requisicion invalido")

    ver_costos = bool(getattr(scope, "ver_costos", False))
    zona_jefe = _resolver_zona_jefe_scope(scope)
    conn = open_spring_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT TOP 1
                LTRIM(RTRIM(rc.CompaniaSocio)) AS CompSocio,
                LTRIM(RTRIM(rc.RequisicionNumero)) AS NroRQ,
                LTRIM(RTRIM(ISNULL(rc.Estado, ''))) AS Estado,
                LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, ''))) AS OrigCod,
                LTRIM(RTRIM(ISNULL(ao.DescripcionLocal, rc.AlmacenCodigo))) AS OrigDesc,
                LTRIM(RTRIM(ISNULL(ao.AlmacenRegion, ''))) AS RegOrig,
                LTRIM(RTRIM(ISNULL(rc.DireccionDestino, ''))) AS DestCod,
                LTRIM(RTRIM(ISNULL(ad.DescripcionLocal, rc.DireccionDestino))) AS DestDesc,
                LTRIM(RTRIM(ISNULL(ad.AlmacenRegion, ''))) AS RegDest,
                rc.FechaPreparacion,
                rc.FechaRequerida,
                rc.FechaAprobacion,
                rc.FechaRevision,
                LTRIM(RTRIM(ISNULL(p_prep.NombreCompleto, rc.UltimoUsuario))) AS CreadorRQ,
                LTRIM(RTRIM(ISNULL(p_rev.NombreCompleto, ''))) AS RevisorRQ,
                LTRIM(RTRIM(ISNULL(p_apr.NombreCompleto, ''))) AS AprobadorRQ,
                LTRIM(RTRIM(ISNULL(rc.Comentarios, ''))) AS Obs,
                LTRIM(RTRIM(ISNULL(cm.DescripcionLarga, 'TRACTO CAMIONES USA S.A.C.'))) AS EmpNom,
                LTRIM(RTRIM(ISNULL(cro.DescripcionLocal, ISNULL(rc.Clasificacion, '')))) AS ClasifDesc,
                LTRIM(RTRIM(ISNULL(rc.ClasificacionCompras, ''))) AS ClasifComp,
                LTRIM(RTRIM(ISNULL(rc.PrioridadCodigo, '1'))) AS PrioCod,
                LTRIM(RTRIM(ISNULL(rc.UnidadNegocio, ''))) AS UnidNeg,
                LTRIM(RTRIM(ISNULL(cc_m.LocalName, ISNULL(rc.CentroCosto, '')))) AS CCDesc,
                LTRIM(RTRIM(ISNULL(rc.ComprasAlmacenFlag, 'A'))) AS CAFlag,
                LTRIM(RTRIM(ISNULL(rc.NumeroOrden, ''))) AS NroOC
            FROM WH_Requisiciones rc WITH (NOLOCK)
            LEFT JOIN CompaniaMast cm WITH (NOLOCK) ON cm.CompaniaCodigo = LEFT(rc.CompaniaSocio, 6)
            LEFT JOIN WH_AlmacenMast ao WITH (NOLOCK) ON ao.AlmacenCodigo = rc.AlmacenCodigo
            LEFT JOIN WH_AlmacenMast ad WITH (NOLOCK) ON ad.AlmacenCodigo = rc.DireccionDestino
            LEFT JOIN WH_ClasificacionRequOrden cro WITH (NOLOCK)
                ON cro.Clasificacion = rc.Clasificacion AND cro.RequisicionOrdenCompraFlag = 'R'
            LEFT JOIN AC_CostCenterMst cc_m WITH (NOLOCK)
                ON cc_m.CostCenter = COALESCE(NULLIF(rc.DefaultPrime, ''), rc.CentroCosto)
            LEFT JOIN PersonaMast p_prep WITH (NOLOCK) ON p_prep.Persona = rc.PreparadaPor
            LEFT JOIN PersonaMast p_rev WITH (NOLOCK) ON p_rev.Persona = rc.RevisadaPor
            LEFT JOIN PersonaMast p_apr WITH (NOLOCK) ON p_apr.Persona = rc.AprobadaPor
            WHERE LTRIM(RTRIM(rc.RequisicionNumero)) = ?
               OR LTRIM(RTRIM(rc.RequisicionNumero)) = RIGHT('0000000000' + ?, 10)
            """,
            (doc_key, doc_key),
        )
        cr = cur.fetchone()
        if not cr:
            raise HTTPException(status_code=404, detail=f"Requisicion RQ-{doc_key} no encontrada en Spring ERP")

        orig_cod = _clean_str(cr[3])
        orig_desc = _clean_str(cr[4])
        dest_cod = _clean_str(cr[6])
        dest_desc = _clean_str(cr[7])
        if zona_jefe in ("SUR", "NORTE") and not coincide_asesor_zona(_clean_str(cr[13]), zona_jefe):
            raise HTTPException(status_code=403, detail="Requisicion fuera del alcance de tus asesores de zona")

        comp_socio = _clean_str(cr[0]) or "00000000"
        nro_real = _clean_str(cr[1])
        cur.execute(
            """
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
            WHERE rd.CompaniaSocio = ?
              AND rd.RequisicionNumero = ?
            ORDER BY rd.Secuencia ASC
            """,
            (comp_socio, nro_real),
        )
        lineas_pdf = []
        for lr in cur.fetchall():
            ped = round(_to_float(lr[5]), 2)
            rec = round(_to_float(lr[6]), 2)
            pu = round(_to_float(lr[7]), 2)
            lineas_pdf.append({
                "secuencia": int(_to_float(lr[0], 1)),
                "codigo_repuesto": _clean_str(lr[1]),
                "descripcion_repuesto": _clean_str(lr[2]),
                "unidad": _clean_str(lr[3]) or "UND",
                "numero_parte": _clean_str(lr[4]),
                "cantidad_pedida": ped,
                "cantidad_recibida": rec,
                "cantidad_pendiente": round(max(0.0, ped - rec), 2),
                "fecha_prometida": _fmt_date(cr[10]),
                "requisicion_ref": nro_real,
                "precio_unit_orig": pu,
                "subtotal_orig": round(pu * ped, 2),
            })

        comp_fmt = f"{comp_socio[:6]}-{comp_socio[6:8]}" if len(comp_socio) >= 8 else "000000-00"
        ca_flag = _clean_str(cr[23]).upper() or "A"
        prio_cod = _clean_str(cr[20]) or "1"
        dest_lbl = f"{dest_cod} - {dest_desc}" if (dest_cod and dest_desc and dest_desc != dest_cod) else (dest_cod or dest_desc)
        doc_data = {
            "es_rq": True,
            "nro_rq_raw": nro_real,
            "compania_cod": comp_fmt,
            "numero_orden": f"RQ-{nro_real}",
            "tipo_origen": "LOCAL",
            "clasificacion_compras": "TIE" if ca_flag == "A" else (_clean_str(cr[19]).upper() or "LOC"),
            "clasificacion_desc": _clean_str(cr[18]) or "Requerimiento Transferencia",
            "prioridad_lbl": PRIORIDAD_MAP.get(prio_cod, "Normal"),
            "unidad_negocio": _clean_str(cr[21]).upper() or "LIMA",
            "centro_costo_desc": _clean_str(cr[22]) or dest_lbl or orig_desc,
            "dirigido_a": "Almacén" if ca_flag == "A" else "Compras",
            "almacen_cod": orig_cod,
            "almacen": orig_desc,
            "almacen_destino": dest_lbl,
            "estado": _clean_str(cr[2]),
            "oc_vinculada": _clean_str(cr[24]),
            "fecha_emision": _fmt_date(cr[9]),
            "fecha_prometida": _fmt_date(cr[10]),
            "fecha_aprobacion": _fmt_date(cr[11]),
            "fecha_revision": _fmt_date(cr[12]),
            "creador_rq": _clean_str(cr[13]),
            "revisor_rq": _clean_str(cr[14]),
            "aprobador_rq": _clean_str(cr[15]),
            "observaciones": re.sub(r"\s+", " ", _clean_str(cr[16])),
            "empresa_nombre": _clean_str(cr[17]),
            "lineas": lineas_pdf,
        }
    finally:
        conn.close()

    pdf_bytes = generar_pdf_orden_compra(doc_data, ver_costos=ver_costos)
    disp = "attachment" if download else "inline"
    fname = f"RQ_{nro_real}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disp}; filename="{fname}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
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
    zona_jefe = _resolver_zona_jefe_scope(scope)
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
                    LTRIM(RTRIM(ISNULL(rc.Comentarios, ''))) AS Comentarios,
                    LTRIM(RTRIM(ISNULL(p_prep.NombreCompleto, rc.UltimoUsuario))) AS CreadorRQ
                FROM WH_Requisiciones rc WITH (NOLOCK)
                LEFT JOIN WH_AlmacenMast ao WITH (NOLOCK) ON ao.AlmacenCodigo = rc.AlmacenCodigo
                LEFT JOIN WH_AlmacenMast ad WITH (NOLOCK) ON ad.AlmacenCodigo = rc.DireccionDestino
                LEFT JOIN PersonaMast p_prep WITH (NOLOCK) ON p_prep.Persona = rc.PreparadaPor
                WHERE LTRIM(RTRIM(rc.RequisicionNumero)) = ?
                   OR LTRIM(RTRIM(rc.RequisicionNumero)) = RIGHT('0000000000' + ?, 10)
                """,
                (nro, nro),
            )
            cab_r = cur.fetchone()
            if not cab_r:
                raise HTTPException(status_code=404, detail=f"Requisicion RQ-{nro} no encontrada en Spring ERP")
            if zona_jefe and not coincide_asesor_zona(_clean_str(cab_r[13]), zona_jefe):
                raise HTTPException(status_code=403, detail="Requisicion fuera del alcance de tus asesores de zona")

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
                LTRIM(RTRIM(ISNULL(h_in.UltimoUsuario, ''))) AS UsuarioRecepcion,
                LTRIM(RTRIM(ISNULL(p_rq.NombreCompleto, ISNULL(rc_nt.UltimoUsuario, '')))) AS CreadorRQ
            FROM WH_TransaccionHeader h WITH (NOLOCK)
            LEFT JOIN WH_AlmacenMast ao WITH (NOLOCK) ON ao.AlmacenCodigo = h.AlmacenCodigo
            LEFT JOIN WH_Requisiciones rc_nt WITH (NOLOCK)
                ON rc_nt.CompaniaSocio = h.CompaniaSocio
               AND h.ReferenciaTipoDocumento = 'RQ'
               AND LTRIM(RTRIM(rc_nt.RequisicionNumero)) = LTRIM(RTRIM(ISNULL(h.ReferenciaNumeroDocumento, '')))
            LEFT JOIN PersonaMast p_rq WITH (NOLOCK) ON p_rq.Persona = rc_nt.PreparadaPor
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
        if zona_jefe and not coincide_asesor_zona(_clean_str(cab_nt[19]), zona_jefe):
            raise HTTPException(status_code=403, detail="Transferencia fuera del alcance de tus asesores de zona")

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
    creador_rq: str = "",
    rq_estado: str = Query("todas"),
    prioridad: str = "",
    unidad_negocio: str = "",
    q: str = "",
    solo_repuestos: int = Query(1, ge=0, le=1),
    incluir_directas: int = Query(0, ge=0, le=1),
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

    est_norm = _clean_str(estado).lower() or "en_transito"
    es_rq_tab = est_norm == "rq_pendientes"
    creador_f = _clean_str(creador_rq).upper()
    rq_est_raw = _clean_str(rq_estado)
    rq_est_norm = rq_est_raw.lower() if rq_est_raw.lower() in ("", "todas", "todos", "demoradas", "en_camino", "parcial", "recibidos") else rq_est_raw.upper()
    if rq_est_norm in ("", "todos"):
        rq_est_norm = "todas"
    prio_f = _clean_str(prioridad)
    uneg_f = _clean_str(unidad_negocio).upper()

    ver_costos = bool(getattr(scope, "ver_costos", False))
    try:
        data = _consultar_transito_spring(
            estado=estado,
            dias_ventana=dias_ventana,
            almacen_origen=almacen_origen,
            almacen_destino=almacen_destino,
            zona_filtro=_resolver_zona_jefe_scope(scope),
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

    items = [
        it for it in data["items"]
        if _match_filtros_transito_client(
            it,
            creador_f=creador_f,
            rq_est_norm=rq_est_norm,
            prio_f=prio_f,
            uneg_f=uneg_f,
        )
    ]
    rq_k_extra = {
        "rq_pendientes_docs": data["kpis"].get("rq_pendientes_docs", 0),
        "rq_pendientes_und": data["kpis"].get("rq_pendientes_und", 0.0),
    }
    docs, rutas, asesores, k = _recalcular_resumen_transito(
        items,
        est_norm=est_norm,
        ver_costos=ver_costos,
        rq_kpis_extra=rq_k_extra,
    )

    rq_est_labels = {
        "todas": "TODOS",
        "demoradas": "DEMORADAS",
        "en_camino": "EN CAMINO",
        "parcial": "PARCIAL",
        "recibidos": "RECIBIDOS",
        "PR": "EN PREPARACIÓN",
        "RV": "REVISADA",
        "AP": "APROBADA",
        "CO": "COMPLETADA",
        "CE": "CERRADA",
        "RE": "RECHAZADA",
        "AN": "ANULADA",
    }
    vista_lbl = "REQUISICIONES DE TRASLADO (RQ)" if es_rq_tab else est_norm.upper().replace("_", " ")
    filtros_txt = [
        f"Vista: {vista_lbl}",
        f"Ventana: {dias_ventana}d",
        f"Alcance: {'Solo Repuestos/Lub/Neu' if solo_repuestos else 'Todo (Incl. Herr./Insumos)'}",
    ]
    if incluir_directas and est_norm in ("recibidos", "todos"):
        filtros_txt.append("Incluye Directas (TRA)")
    if rq_est_norm != "todas":
        filtros_txt.append(f"Status: {rq_est_labels.get(rq_est_norm, rq_est_norm)}")
    if creador_f:
        filtros_txt.append(f"Asesor/Creador RQ: {creador_f}")
    if prio_f:
        filtros_txt.append(f"Prioridad: {PRIORIDAD_MAP.get(prio_f, prio_f)}")
    if uneg_f:
        filtros_txt.append(f"Unid. Negocio: {uneg_f}")
    if almacen_origen.strip():
        filtros_txt.append(f"Origen: {almacen_origen.strip().upper()}")
    if almacen_destino.strip():
        filtros_txt.append(f"Destino: {almacen_destino.strip().upper()}")
    if q.strip():
        filtros_txt.append(f'Buscar: "{q.strip()}"')
    filtros_txt.append(f"Emitido: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    meta_txt = "   •   ".join(filtros_txt)

    titulo_banner = (
        "Requisiciones de Traslado entre Almacenes (RQ)"
        if es_rq_tab
        else "Transferencias y Tránsito entre Almacenes (NT / RQ)"
    )
    kpi_partes = [
        f"{'Requisiciones' if es_rq_tab else 'Documentos'}: {k['total_transferencias']:,}",
        f"Líneas: {k['total_lineas']:,}",
        f"SKUs: {k['skus_unicos']:,}",
        f"Und. {'por Despachar' if es_rq_tab else 'Pend./Camino'}: {k['unidades_en_transito']:,.2f}",
        f"Demoradas: {k['transferencias_demoradas_7d']:,}",
        f"Rutas: {len(rutas):,}",
        f"Asesores/Sol.: {len(asesores):,}",
    ]
    if ver_costos:
        kpi_partes.append(f"Valorizado USD: ${k.get('valor_transito_usd', 0.0):,.2f}")
    kpi_txt = ("RESUMEN REQUISICIONES DE TRASLADO   |   " if es_rq_tab else "RESUMEN TRANSFERENCIAS ENTRE ALMACENES   |   ") + "   |   ".join(kpi_partes)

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

    def _fmt_st(val: str, sem: str = ""):
        u = _clean_str(val).upper()
        if not u or u == "-":
            return f_muted
        if sem == "recibido" or any(t in u for t in ("COMPLETAD", "RECIBID", "DIRECTO (TRA)")):
            return fmts["st_pos"]
        if any(t in u for t in ("CERRAD", "PREPARACI")):
            return f_muted
        if sem == "demorado" or any(t in u for t in ("DEMORAD", "RECHAZAD", "ANULAD", ">7", ">5", "MUY URGENTE")):
            return fmts["st_crit"]
        if sem in ("parcial", "alerta") or any(t in u for t in ("PARCIAL", "REVIS", "3-7", "URGENTE")):
            return fmts["st_warn"]
        if sem == "rq_aprobada" or "APROBAD" in u:
            return f_ind
        return fmts["st_info"]

    def _fmt_cell(ctype: str, z: bool):
        if ctype == "mono":
            return f_mono_z if z else f_mono
        if ctype == "obs":
            return f_obs_z if z else f_obs
        if ctype == "ctr":
            return fmts["ctr_z"] if z else fmts["ctr"]
        if ctype == "int":
            return fmts["int_z"] if z else fmts["int"]
        if ctype == "dec":
            return fmts["dec_z"] if z else fmts["dec"]
        if ctype == "usd":
            return fmts["usd_z"] if z else fmts["usd"]
        return fmts["txt_z"] if z else fmts["txt"]

    def _init_ws(name: str, tab_color: str, cols_def: list, title: str, freeze_cols: int = 1):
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
            h_fmt = fmts["hdr_right"] if ctype in ("int", "dec", "usd") else (fmts["hdr_center"] if ctype in ("ctr", "mono", "st", "prio") else fmts["hdr_left"])
            ws_x.write(3, ci, cname, h_fmt)
        ws_x.set_row(3, 29)
        ws_x.freeze_panes(4, freeze_cols)
        return ws_x

    # === HOJA 1: DETALLE POR ITEM ===
    sh1_name = "Detalle_Items_RQ" if es_rq_tab else "Detalle_Repuestos_Transito"
    cols_det = [
        ("Nro RQ (Requisición)" if es_rq_tab else "Documento (NT / RQ)", 18, "mono"),
        ("Guía Remisión", 16, "mono"),
        ("Nro RQ Ref", 15, "mono"),
        ("Etapa", 12, "ctr"),
        ("Status Tránsito / Despacho", 24, "st"),
        ("Status RQ (Spring)", 16, "st"),
        ("Prioridad", 14, "prio"),
        ("Clasificación RQ", 24, "str"),
        ("Unid. Negocio", 13, "ctr"),
        ("Centro Costo", 22, "str"),
        ("Fecha Salida / RQ", 17, "ctr"),
        ("F. Aprob. RQ", 17, "ctr"),
        ("Días", 9, "int"),
        ("Cod. Origen", 12, "ctr"),
        ("Almacén Salida (Origen)", 27, "str"),
        ("Cod. Destino", 12, "ctr"),
        ("Almacén Llegada (Destino)", 27, "str"),
        ("SKU", 16, "mono"),
        ("Nro Parte", 17, "str"),
        ("Descripción Repuesto", 39, "str"),
        ("Línea", 18, "str"),
        ("Und", 7, "ctr"),
        ("Solicit. / Enviada", 14, "dec"),
        ("Atend. / Recibida", 14, "dec"),
        ("Pend. / En Camino", 14, "dec"),
    ]
    if es_rq_tab:
        cols_det.append(("Disp. Origen", 12, "dec"))
    if ver_costos:
        cols_det.extend([("Costo Unit. USD", 14, "usd"), ("Valorizado USD", 16, "usd")])
    cols_det.extend([
        ("Doc. Ingreso TII", 15, "mono"),
        ("F. Recepción", 17, "ctr"),
        ("Asesor / Creador RQ", 28, "str"),
        ("Aprobador RQ", 28, "str"),
        ("Revisor RQ", 26, "str"),
        ("Usuario Despacho", 18, "ctr"),
        ("Usuario Recepción", 18, "ctr"),
        ("Observaciones", 38, "obs"),
    ])

    ws1 = _init_ws(sh1_name, "#074F69", cols_det, f"{titulo_banner} — Detalle por Repuesto", freeze_cols=2)
    r_idx = 4
    sum1 = {"Solicit. / Enviada": 0.0, "Atend. / Recibida": 0.0, "Pend. / En Camino": 0.0}
    if ver_costos:
        sum1["Valorizado USD"] = 0.0
    for i_r, it in enumerate(items):
        z = (i_r % 2 == 1)
        c_env = float(it.get("cantidad_enviada") or 0.0)
        c_rec = float(it.get("cantidad_recibida") or 0.0)
        c_tr = float(it.get("cantidad_en_transito") or 0.0)
        rv = [
            it.get("doc_label") or f"{it['tipo_doc']}-{it['nro_transferencia']}",
            it.get("guia_remision", ""),
            it.get("requisicion_ref", ""),
            it.get("etapa", ""),
            it.get("estado_transito", ""),
            it.get("estado_rq_lbl", "") or "-",
            it.get("prioridad_lbl", ""),
            it.get("clasificacion_desc", ""),
            it.get("unidad_negocio", ""),
            it.get("centro_costo_desc", ""),
            it.get("fecha_salida", ""),
            it.get("fecha_aprobacion", ""),
            int(it.get("dias_transito") or 0),
            it.get("almacen_origen_cod", ""),
            it.get("almacen_origen", ""),
            it.get("almacen_destino_cod", ""),
            it.get("almacen_destino", ""),
            it.get("codigo_repuesto", ""),
            it.get("numero_parte", ""),
            it.get("descripcion_repuesto", ""),
            it.get("linea", ""),
            it.get("unidad", ""),
            c_env, c_rec, c_tr,
        ]
        sum1["Solicit. / Enviada"] += c_env
        sum1["Atend. / Recibida"] += c_rec
        sum1["Pend. / En Camino"] += c_tr
        if es_rq_tab:
            rv.append(float(it.get("stock_origen_disp") or 0.0))
        if ver_costos:
            cu = float(it.get("costo_unit_usd") or 0.0)
            vt = float(it.get("valor_transito_usd") or 0.0)
            rv.extend([cu, vt])
            sum1["Valorizado USD"] += vt
        rv.extend([
            it.get("nro_ingreso_destino", ""),
            it.get("fecha_recepcion", ""),
            it.get("creador_rq", ""),
            it.get("aprobador_rq", ""),
            it.get("revisor_rq", ""),
            it.get("usuario_despacho", ""),
            it.get("usuario_recepcion", ""),
            it.get("comentario", ""),
        ])
        for ci, val in enumerate(rv):
            ctype = cols_det[ci][2]
            if ctype == "st":
                f_use = _fmt_st(str(val), it.get("semaforo", "") if cols_det[ci][0].startswith("Status Tr") else "")
            elif ctype == "prio":
                f_use = _fmt_st(str(val)) if str(val) in ("Muy Urgente", "Urgente") else _fmt_cell("ctr", z)
            elif ci == 3:
                f_use = f_ind if val == "RQ" else (f_teal if val == "DIRECTO" else _fmt_cell("ctr", z))
            else:
                f_use = _fmt_cell(ctype, z)
            ws1.write(r_idx, ci, val, f_use)
        ws1.set_row(r_idx, 18.5)
        r_idx += 1

    if items:
        for ci, (cname, _, ctype) in enumerate(cols_det):
            if ci == 0:
                ws1.write(r_idx, ci, "TOTAL", fmts["tot_txt"])
            elif ci == 1:
                ws1.write(r_idx, ci, f"{len(items):,} líneas", fmts["tot_txt"])
            elif cname in sum1:
                cl = xl_col_to_name(ci)
                fmt_t = fmts["tot_usd"] if ctype == "usd" else fmts["tot_dec"]
                ws1.write_formula(r_idx, ci, f"=SUM({cl}5:{cl}{r_idx})", fmt_t, round(sum1[cname], 2))
            else:
                ws1.write(r_idx, ci, "", fmts["tot_txt"])
        ws1.set_row(r_idx, 22)
    ws1.autofilter(3, 0, max(3, r_idx - 1), len(cols_det) - 1)

    # === HOJA 2: RESUMEN POR GUIA / DOCUMENTO ===
    sh2_name = "Resumen_Requisiciones_RQ" if es_rq_tab else "Resumen_Guias_NT"
    cols_d = [
        ("Documento", 17, "mono"),
        ("Guía Remisión", 16, "mono"),
        ("Nro RQ Ref", 15, "mono"),
        ("Status Tránsito / Despacho", 24, "st"),
        ("Status RQ (Spring)", 16, "st"),
        ("Prioridad", 14, "prio"),
        ("Clasificación RQ", 24, "str"),
        ("Unid. Negocio", 13, "ctr"),
        ("Centro Costo", 22, "str"),
        ("Fecha Salida / RQ", 17, "ctr"),
        ("F. Aprob. RQ", 17, "ctr"),
        ("Días", 9, "int"),
        ("Almacén Origen", 27, "str"),
        ("Almacén Destino", 27, "str"),
        ("SKUs", 9, "int"),
        ("Líneas", 9, "int"),
        ("Enviada / Solicit.", 14, "dec"),
        ("Recibida / Atend.", 14, "dec"),
        ("Pend. / Camino", 14, "dec"),
    ]
    if ver_costos:
        cols_d.append(("Valorizado USD", 16, "usd"))
    cols_d.extend([
        ("Doc. Ingreso TII", 15, "mono"),
        ("F. Recepción", 17, "ctr"),
        ("Asesor / Creador RQ", 28, "str"),
        ("Aprobador RQ", 28, "str"),
        ("Usuario Despacho", 18, "ctr"),
        ("Observaciones", 36, "obs"),
    ])

    ws2 = _init_ws(sh2_name, "#2563EB", cols_d, f"{titulo_banner} — Resumen por Documento", freeze_cols=1)
    rd_idx = 4
    sum2 = {"SKUs": 0, "Líneas": 0, "Enviada / Solicit.": 0.0, "Recibida / Atend.": 0.0, "Pend. / Camino": 0.0}
    if ver_costos:
        sum2["Valorizado USD"] = 0.0
    for i_r, dc in enumerate(docs):
        z = (i_r % 2 == 1)
        dv = [
            dc["doc_label"], dc["guia_remision"], dc["requisicion_ref"],
            dc["estado_transito"], dc.get("estado_rq_lbl", "") or "-",
            dc.get("prioridad_lbl", ""), dc.get("clasificacion_desc", ""),
            dc.get("unidad_negocio", ""), dc.get("centro_costo_desc", ""),
            dc["fecha_salida"], dc.get("fecha_aprobacion", ""), int(dc["dias_transito"]),
            f"{dc['almacen_origen_cod']} - {dc['almacen_origen']}",
            f"{dc['almacen_destino_cod']} - {dc['almacen_destino']}",
            int(dc["skus_unicos"]), int(dc["lineas"]),
            float(dc["unidades_enviadas"]), float(dc["unidades_recibidas"]), float(dc["unidades_en_transito"]),
        ]
        sum2["SKUs"] += int(dc["skus_unicos"])
        sum2["Líneas"] += int(dc["lineas"])
        sum2["Enviada / Solicit."] += float(dc["unidades_enviadas"])
        sum2["Recibida / Atend."] += float(dc["unidades_recibidas"])
        sum2["Pend. / Camino"] += float(dc["unidades_en_transito"])
        if ver_costos:
            v_d = float(dc.get("valor_usd") or 0.0)
            dv.append(v_d)
            sum2["Valorizado USD"] += v_d
        dv.extend([
            dc["nro_ingreso_destino"], dc["fecha_recepcion"],
            dc.get("creador_rq", ""), dc.get("aprobador_rq", ""),
            dc["usuario_despacho"], dc["comentario"],
        ])
        for ci, val in enumerate(dv):
            ctype = cols_d[ci][2]
            if ctype == "st":
                f_use = _fmt_st(str(val), dc.get("semaforo", "") if ci == 3 else "")
            elif ctype == "prio":
                f_use = _fmt_st(str(val)) if str(val) in ("Muy Urgente", "Urgente") else _fmt_cell("ctr", z)
            else:
                f_use = _fmt_cell(ctype, z)
            ws2.write(rd_idx, ci, val, f_use)
        ws2.set_row(rd_idx, 18.5)
        rd_idx += 1

    if docs:
        for ci, (cname, _, ctype) in enumerate(cols_d):
            if ci == 0:
                ws2.write(rd_idx, ci, "TOTAL", fmts["tot_txt"])
            elif ci == 1:
                ws2.write(rd_idx, ci, f"{len(docs):,} docs", fmts["tot_txt"])
            elif cname in sum2:
                cl = xl_col_to_name(ci)
                fmt_t = fmts["tot_usd"] if ctype == "usd" else (fmts["tot_int"] if ctype == "int" else fmts["tot_dec"])
                ws2.write_formula(rd_idx, ci, f"=SUM({cl}5:{cl}{rd_idx})", fmt_t, round(sum2[cname], 2))
            else:
                ws2.write(rd_idx, ci, "", fmts["tot_txt"])
        ws2.set_row(rd_idx, 22)
    ws2.autofilter(3, 0, max(3, rd_idx - 1), len(cols_d) - 1)

    # === HOJA 3: RESUMEN POR RUTA ===
    cols_r = [
        ("Cod. Origen", 13, "mono"),
        ("Almacén Salida (Origen)", 29, "str"),
        ("Cod. Destino", 13, "mono"),
        ("Almacén Llegada (Destino)", 29, "str"),
        ("Docs (NT/RQ)", 14, "int"),
        ("Demorados", 11, "int"),
        ("SKUs", 10, "int"),
        ("Líneas", 10, "int"),
        ("Und. Enviadas", 14, "dec"),
        ("Und. Recibidas", 14, "dec"),
        ("Und. Pend./Camino", 16, "dec"),
        ("Prom. Días", 11, "dec"),
        ("Máx. Días", 11, "int"),
    ]
    if ver_costos:
        cols_r.append(("Valorizado USD", 17, "usd"))
    ws3 = _init_ws("Resumen_Rutas_Almacen", "#0D9488", cols_r, f"{titulo_banner} — Resumen por Ruta", freeze_cols=2)
    rr_idx = 4
    sum3 = {"Docs (NT/RQ)": 0, "Demorados": 0, "SKUs": 0, "Líneas": 0, "Und. Enviadas": 0.0, "Und. Recibidas": 0.0, "Und. Pend./Camino": 0.0}
    if ver_costos:
        sum3["Valorizado USD"] = 0.0
    for i_r, rt in enumerate(rutas):
        z = (i_r % 2 == 1)
        rv = [
            rt["origen_cod"], rt["origen_desc"], rt["destino_cod"], rt["destino_desc"],
            int(rt["guias_docs"]), int(rt.get("docs_demorados", 0)),
            int(rt["skus_unicos"]), int(rt["lineas"]),
            float(rt["unidades_enviadas"]), float(rt.get("unidades_recibidas", 0.0)), float(rt["unidades_en_transito"]),
            float(rt.get("prom_dias_transito", 0.0)), int(rt["max_dias_transito"]),
        ]
        sum3["Docs (NT/RQ)"] += int(rt["guias_docs"])
        sum3["Demorados"] += int(rt.get("docs_demorados", 0))
        sum3["SKUs"] += int(rt["skus_unicos"])
        sum3["Líneas"] += int(rt["lineas"])
        sum3["Und. Enviadas"] += float(rt["unidades_enviadas"])
        sum3["Und. Recibidas"] += float(rt.get("unidades_recibidas", 0.0))
        sum3["Und. Pend./Camino"] += float(rt["unidades_en_transito"])
        if ver_costos:
            v_r = float(rt.get("valor_usd") or 0.0)
            rv.append(v_r)
            sum3["Valorizado USD"] += v_r
        for ci, val in enumerate(rv):
            ws3.write(rr_idx, ci, val, _fmt_cell(cols_r[ci][2], z))
        ws3.set_row(rr_idx, 18.5)
        rr_idx += 1

    if rutas:
        for ci, (cname, _, ctype) in enumerate(cols_r):
            if ci == 0:
                ws3.write(rr_idx, ci, "TOTAL", fmts["tot_txt"])
            elif ci == 1:
                ws3.write(rr_idx, ci, f"{len(rutas):,} rutas activas", fmts["tot_txt"])
            elif cname in sum3:
                cl = xl_col_to_name(ci)
                fmt_t = fmts["tot_usd"] if ctype == "usd" else (fmts["tot_int"] if ctype == "int" else fmts["tot_dec"])
                ws3.write_formula(rr_idx, ci, f"=SUM({cl}5:{cl}{rr_idx})", fmt_t, round(sum3[cname], 2))
            elif cname == "Máx. Días":
                ws3.write(rr_idx, ci, max((x["max_dias_transito"] for x in rutas), default=0), fmts["tot_int"])
            else:
                ws3.write(rr_idx, ci, "", fmts["tot_txt"])
        ws3.set_row(rr_idx, 22)
    ws3.autofilter(3, 0, max(3, rr_idx - 1), len(cols_r) - 1)

    # === HOJA 4: RESUMEN POR ASESOR / CREADOR RQ ===
    cols_a = [
        ("Asesor / Creador RQ", 36, "str"),
        ("Unid. Negocio", 14, "ctr"),
        ("Docs (NT/RQ)", 14, "int"),
        ("Demorados", 11, "int"),
        ("SKUs", 10, "int"),
        ("Líneas", 10, "int"),
        ("Solicit. / Enviada", 15, "dec"),
        ("Atend. / Recibida", 15, "dec"),
        ("Pend. / Camino", 15, "dec"),
    ]
    if ver_costos:
        cols_a.append(("Valorizado USD", 17, "usd"))
    ws4 = _init_ws("Resumen_Por_Asesor", "#6366F1", cols_a, f"{titulo_banner} — Resumen por Asesor / Solicitante", freeze_cols=1)
    ra_idx = 4
    sum4 = {"Docs (NT/RQ)": 0, "Demorados": 0, "SKUs": 0, "Líneas": 0, "Solicit. / Enviada": 0.0, "Atend. / Recibida": 0.0, "Pend. / Camino": 0.0}
    if ver_costos:
        sum4["Valorizado USD"] = 0.0
    for i_r, a in enumerate(asesores):
        z = (i_r % 2 == 1)
        av = [
            a["asesor"], a["unidad_negocio"] or "-",
            int(a["docs_cnt"]), int(a["docs_demorados"]),
            int(a["skus_unicos"]), int(a["lineas"]),
            float(a["unidades_enviadas"]), float(a["unidades_recibidas"]), float(a["unidades_en_transito"]),
        ]
        sum4["Docs (NT/RQ)"] += int(a["docs_cnt"])
        sum4["Demorados"] += int(a["docs_demorados"])
        sum4["SKUs"] += int(a["skus_unicos"])
        sum4["Líneas"] += int(a["lineas"])
        sum4["Solicit. / Enviada"] += float(a["unidades_enviadas"])
        sum4["Atend. / Recibida"] += float(a["unidades_recibidas"])
        sum4["Pend. / Camino"] += float(a["unidades_en_transito"])
        if ver_costos:
            av.append(float(a["valor_usd"]))
            sum4["Valorizado USD"] += float(a["valor_usd"])
        for ci, val in enumerate(av):
            ws4.write(ra_idx, ci, val, _fmt_cell(cols_a[ci][2], z))
        ws4.set_row(ra_idx, 18.5)
        ra_idx += 1

    if asesores:
        for ci, (cname, _, ctype) in enumerate(cols_a):
            if ci == 0:
                ws4.write(ra_idx, ci, f"TOTAL ({len(asesores):,} asesores/sol.)", fmts["tot_txt"])
            elif cname in sum4:
                cl = xl_col_to_name(ci)
                fmt_t = fmts["tot_usd"] if ctype == "usd" else (fmts["tot_int"] if ctype == "int" else fmts["tot_dec"])
                ws4.write_formula(ra_idx, ci, f"=SUM({cl}5:{cl}{ra_idx})", fmt_t, round(sum4[cname], 2))
            else:
                ws4.write(ra_idx, ci, "", fmts["tot_txt"])
        ws4.set_row(ra_idx, 22)
    ws4.autofilter(3, 0, max(3, ra_idx - 1), len(cols_a) - 1)

    wb.close()
    buf.seek(0)

    def _slug_t(s: str, max_len: int = 16) -> str:
        return re.sub(r"[^A-Za-z0-9]+", "_", _clean_str(s)).strip("_")[:max_len]

    base_fn = "Requisiciones_Traslado" if es_rq_tab else "Transito_Almacenes"
    tags = []
    if rq_est_norm != "todas":
        tags.append(_slug_t(rq_est_labels.get(rq_est_norm, rq_est_norm), 14))
    if prio_f:
        tags.append(_slug_t(PRIORIDAD_MAP.get(prio_f, prio_f), 12))
    if uneg_f:
        tags.append(_slug_t(uneg_f, 10))
    if creador_f:
        tags.append(_slug_t(creador_f.split(",")[0], 14))
    if almacen_origen.strip():
        tags.append(f"DE_{_slug_t(almacen_origen, 8)}")
    if almacen_destino.strip():
        tags.append(f"A_{_slug_t(almacen_destino, 8)}")
    tag_s = ("_" + "_".join(t for t in tags if t)) if tags else ""
    fname = f"{base_fn}{tag_s}_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )
