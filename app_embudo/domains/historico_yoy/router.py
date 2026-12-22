import csv
import io
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app_embudo.core.response_cache import get_resp_cache, set_resp_cache
from app_embudo.core.security import DataScope, get_data_scope, require_roles
from app_embudo.domains.historico_yoy.engine import (
    construir_comparativo_interanual,
    construir_evolucion_diaria_mes,
    construir_ficha_sede_yoy,
    construir_ficha_vendedor_yoy,
    consultar_detalle_factura_almacen,
    consultar_facturas_almacen,
)

router = APIRouter(tags=["historico_yoy"])


@router.get("/historico/comparativo-yoy")
def api_historico_comparativo_yoy(
    modo_corte: str = "comparable",
    mes_foco: int = 0,
    canal: str = "mostrador",
    solo_asesores: int = 1,
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    asesor: str = "",
    reglas: int = 1,
    scope: DataScope = Depends(get_data_scope),
):
    canal_eff = canal.strip().lower() if canal else ("mostrador" if int(solo_asesores) == 1 else "repuestos_total")
    ck = (
        "hist_yoy_v2_mostrador",
        scope.rol,
        scope.ubi_scope,
        scope.cod_asesor,
        modo_corte.strip().lower(),
        int(mes_foco or 0),
        canal_eff,
        ubi.strip().upper(),
        zona.strip().upper(),
        estado_asesor.strip().upper(),
        asesor.strip().upper(),
        int(reglas),
    )
    cached = get_resp_cache(ck)
    if cached is not None:
        return cached

    res = construir_comparativo_interanual(
        scope=scope,
        modo_corte=modo_corte,
        mes_foco=mes_foco,
        canal=canal_eff,
        ubi=ubi,
        zona=zona,
        estado_asesor=estado_asesor,
        asesor=asesor,
        reglas=reglas,
    )
    return set_resp_cache(ck, res)


@router.get("/historico/comparativo-yoy/vendedor/{cod_asesor}")
def api_historico_ficha_vendedor_yoy(
    cod_asesor: str,
    modo_corte: str = "comparable",
    reglas: int = 1,
    scope: DataScope = Depends(get_data_scope),
):
    res = construir_ficha_vendedor_yoy(
        cod_asesor=cod_asesor,
        scope=scope,
        modo_corte=modo_corte,
        reglas=reglas,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=403, detail=res.get("error", "Acceso denegado"))
    return res


def _sanitizar_yoy_almacen(res: dict) -> dict:
    """Elimina metricas de costo, margen y utilidad para la vista de Almacen."""
    k = dict(res.get("kpis") or {})
    for ck in ("utilidad_2026_usd", "utilidad_2025_usd", "var_utilidad_yoy_pct", "mg_2026_pct", "mg_2025_pct", "delta_mg_pp"):
        k.pop(ck, None)

    serie = []
    for m in (res.get("serie_meses") or []):
        m_c = dict(m)
        for ck in ("mg_2025_pct", "mg_2026_pct", "utilidad_2025_usd", "utilidad_2026_usd"):
            m_c.pop(ck, None)
        serie.append(m_c)

    sedes = []
    for s in (res.get("resumen_sedes") or []):
        s_c = dict(s)
        for ck in ("mg_2025_pct", "mg_2026_pct"):
            s_c.pop(ck, None)
        sedes.append(s_c)

    vendedores = []
    for v in (res.get("ranking_vendedores") or []):
        v_c = dict(v)
        for ck in ("mg_2025_pct", "mg_2026_pct", "delta_mg_pp", "utilidad_2025_usd", "utilidad_2026_usd"):
            v_c.pop(ck, None)
        vendedores.append(v_c)

    out = dict(res)
    out["kpis"] = k
    out["serie_meses"] = serie
    out["resumen_sedes"] = sedes
    out["ranking_vendedores"] = vendedores
    return out


@router.get("/almacen/evolutivo")
def api_almacen_evolutivo(
    modo_corte: str = "comparable",
    mes_foco: int = 0,
    canal: str = "mostrador",
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    asesor: str = "",
    reglas: int = 1,
    _user: dict = Depends(require_roles("ALMACEN", "ADMIN_MAESTRO")),
    scope: DataScope = Depends(get_data_scope),
):
    if scope.rol == "ALMACEN" and scope.cod_asesor:
        cod_u = scope.cod_asesor.strip().lstrip("0")
        if asesor.strip().lstrip("0") == cod_u:
            asesor = ""
    scope_eff = scope.model_copy(update={"cod_asesor": ""}) if scope.rol == "ALMACEN" else scope
    canal_eff = canal.strip().lower() or "mostrador"
    ck = (
        "almacen_evo_v2",
        scope_eff.ubi_scope,
        modo_corte.strip().lower(),
        int(mes_foco or 0),
        canal_eff,
        ubi.strip().upper(),
        zona.strip().upper(),
        estado_asesor.strip().upper(),
        asesor.strip().upper(),
        int(reglas),
    )
    cached = get_resp_cache(ck)
    if cached is not None:
        return cached

    res = construir_comparativo_interanual(
        scope=scope_eff,
        modo_corte=modo_corte,
        mes_foco=mes_foco,
        canal=canal_eff,
        ubi=ubi,
        zona=zona,
        estado_asesor=estado_asesor,
        asesor=asesor,
        reglas=reglas,
    )
    return set_resp_cache(ck, _sanitizar_yoy_almacen(res))


@router.get("/almacen/evolutivo/asesor/{cod_asesor}")
def api_almacen_evolutivo_asesor(
    cod_asesor: str,
    modo_corte: str = "comparable",
    reglas: int = 1,
    _user: dict = Depends(require_roles("ALMACEN", "ADMIN_MAESTRO")),
    scope: DataScope = Depends(get_data_scope),
):
    res = construir_ficha_vendedor_yoy(
        cod_asesor=cod_asesor,
        scope=scope,
        modo_corte=modo_corte,
        reglas=reglas,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=403, detail=res.get("error", "Acceso denegado"))

    meses_clean = []
    for m in (res.get("meses") or []):
        mc = dict(m)
        mc.pop("mg_2025_pct", None)
        mc.pop("mg_2026_pct", None)
        meses_clean.append(mc)

    return {
        "ok": True,
        "cod_asesor": res.get("cod_asesor"),
        "asesor": res.get("asesor"),
        "sede": res.get("sede"),
        "meses": meses_clean,
    }


@router.get("/almacen/evolutivo/sede")
def api_almacen_evolutivo_sede(
    sede: str = "",
    modo_corte: str = "comparable",
    canal: str = "mostrador",
    reglas: int = 1,
    _user: dict = Depends(require_roles("ALMACEN", "ADMIN_MAESTRO")),
    scope: DataScope = Depends(get_data_scope),
):
    res = construir_ficha_sede_yoy(
        sede=sede,
        scope=scope,
        modo_corte=modo_corte,
        canal=canal,
        reglas=reglas,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error", "Sede invalida"))
    return res


@router.get("/almacen/facturas")
def api_almacen_facturas(
    fecha_desde: str = "",
    fecha_hasta: str = "",
    canal: str = "mostrador",
    ubi: str = "",
    sede: str = "",
    asesor: str = "",
    tipo: str = "",
    q: str = "",
    orden: str = "fecha_desc",
    reglas: int = 1,
    page: int = 1,
    page_size: int = 100,
    _user: dict = Depends(require_roles("ALMACEN", "ADMIN_MAESTRO")),
    scope: DataScope = Depends(get_data_scope),
):
    res = consultar_facturas_almacen(
        scope=scope,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        canal=canal,
        ubi=ubi,
        sede=sede,
        asesor=asesor,
        tipo=tipo,
        q=q,
        orden=orden,
        reglas=reglas,
        page=page,
        page_size=page_size,
        incluir_todas_sin_paginar=False,
    )
    res.pop("_df_items_filtrado", None)
    res.pop("_erp_meta", None)
    return res


@router.get("/almacen/facturas/detalle/{comprobante}")
def api_almacen_factura_detalle(
    comprobante: str,
    reglas: int = 1,
    _user: dict = Depends(require_roles("ALMACEN", "ADMIN_MAESTRO")),
    scope: DataScope = Depends(get_data_scope),
):
    res = consultar_detalle_factura_almacen(
        comprobante=comprobante,
        scope=scope,
        reglas=reglas,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=404, detail=res.get("error", "Comprobante no encontrado"))
    return res


@router.get("/almacen/facturas/exportar-xlsx")
def api_almacen_facturas_exportar_xlsx(
    fecha_desde: str = "",
    fecha_hasta: str = "",
    canal: str = "mostrador",
    ubi: str = "",
    sede: str = "",
    asesor: str = "",
    tipo: str = "",
    q: str = "",
    orden: str = "fecha_desc",
    reglas: int = 1,
    _user: dict = Depends(require_roles("ALMACEN", "ADMIN_MAESTRO")),
    scope: DataScope = Depends(get_data_scope),
):
    from datetime import datetime
    import xlsxwriter
    from app_embudo.domains.exportaciones.router import (
        _crear_formatos_corporativos,
        _escribir_cabecera_ejecutiva,
    )

    res = consultar_facturas_almacen(
        scope=scope,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        canal=canal,
        ubi=ubi,
        sede=sede,
        asesor=asesor,
        tipo=tipo,
        q=q,
        orden=orden,
        reglas=reglas,
        page=1,
        page_size=100,
        incluir_todas_sin_paginar=True,
    )

    facturas = res.get("items") or []
    df_items = res.get("_df_items_filtrado")
    erp_meta = res.get("_erp_meta") or {}
    k = res.get("kpis") or {}

    meta_txt = (
        f"Rango: {res.get('fecha_desde')} al {res.get('fecha_hasta')}   •   "
        f"Canal: {str(canal or 'mostrador').upper()}   •   "
        f"Moneda de Reporte: USD (Dolares)   •   "
        f"Emitido: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    )
    kpi_txt = (
        f"RESUMEN FACTURACION USD   |   Comprobantes: {int(k.get('total_comprobantes') or 0):,}   |   "
        f"Cantidad Total: {float(k.get('cantidad_total') or 0.0):,.2f} und.   |   "
        f"Valor Venta (Sin IGV): ${float(k.get('valor_venta_usd') or 0.0):,.2f}   |   "
        f"IGV: ${float(k.get('igv_usd') or 0.0):,.2f}   |   "
        f"Total con IGV: ${float(k.get('total_con_igv_usd') or 0.0):,.2f}"
    )

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"constant_memory": True, "nan_inf_to_errors": True})
    fmts = _crear_formatos_corporativos(wb)
    col_fmt_map = {
        "str": fmts["col_txt"],
        "ctr": fmts["col_ctr"],
        "int": fmts["col_int"],
        "usd": fmts["col_usd"],
    }

    # Hoja 1: Facturas Resumen USD
    ws_f = wb.add_worksheet("Facturas_USD")
    ws_f.set_tab_color("#074F69")
    ws_f.hide_gridlines(0)
    ws_f.set_landscape()
    ws_f.fit_to_pages(1, 0)
    ws_f.repeat_rows(0, 3)

    cols_fac = [
        ("Nro Fiscal", 16, "ctr"),
        ("Comprobante ERP", 15, "ctr"),
        ("Tipo", 8, "ctr"),
        ("Fecha Hora", 19, "ctr"),
        ("Pedido Ref", 18, "ctr"),
        ("Zona", 11, "ctr"),
        ("Sede", 14, "str"),
        ("Asesor", 24, "str"),
        ("RUC / DNI", 14, "ctr"),
        ("Cliente", 36, "str"),
        ("Lineas SKU", 11, "int"),
        ("Cantidad Total", 14, "int"),
        ("Valor Venta USD", 17, "usd"),
        ("IGV USD", 15, "usd"),
        ("Total con IGV USD", 19, "usd"),
    ]
    _escribir_cabecera_ejecutiva(ws_f, len(cols_fac), "Reporte de Facturacion Almacen — Nivel Comprobante (USD)", meta_txt, kpi_txt, fmts)
    for ci, (cname, cwidth, ctype) in enumerate(cols_fac):
        ws_f.set_column(ci, ci, cwidth, col_fmt_map[ctype])
        h_fmt = fmts["hdr_right"] if ctype in ("int", "usd") else (fmts["hdr_center"] if ctype == "ctr" else fmts["hdr_left"])
        ws_f.write(3, ci, cname, h_fmt)
    ws_f.set_row(3, 25)

    r_idx = 4
    for f in facturas:
        ws_f.write_row(r_idx, 0, (
            f["nro_documento"], f["comprobante"], f["tipo"], f["fecha_hora"], f["pedido_ref"],
            f["ubi"], f["sede"], f["asesor"], f["cliente_ruc"], f["cliente"],
            int(f["lineas_sku"]), float(f["cantidad_total"]),
            float(f["valor_venta_usd"]), float(f["igv_usd"]), float(f["total_con_igv_usd"]),
        ))
        r_idx += 1

    if facturas:
        ws_f.set_row(r_idx, 22)
        ws_f.write(r_idx, 0, "TOTAL GENERAL", fmts["tot_txt"])
        for ci_b in range(1, 10):
            ws_f.write(r_idx, ci_b, "", fmts["tot_txt"])
        ws_f.write(r_idx, 10, int(k.get("total_lineas_sku") or 0), fmts["tot_int"])
        ws_f.write(r_idx, 11, round(float(k.get("cantidad_total") or 0.0), 2), fmts["tot_dec"])
        ws_f.write(r_idx, 12, round(float(k.get("valor_venta_usd") or 0.0), 2), fmts["tot_usd"])
        ws_f.write(r_idx, 13, round(float(k.get("igv_usd") or 0.0), 2), fmts["tot_usd"])
        ws_f.write(r_idx, 14, round(float(k.get("total_con_igv_usd") or 0.0), 2), fmts["tot_usd"])
    ws_f.freeze_panes(4, 0)
    ws_f.autofilter(3, 0, max(3, r_idx - 1), len(cols_fac) - 1)

    # Hoja 2: Detalle por Item / Repuesto en USD (hasta 60,000 filas)
    ws_d = wb.add_worksheet("Detalle_Items_USD")
    ws_d.set_tab_color("#0D9488")
    ws_d.hide_gridlines(0)
    ws_d.set_landscape()
    ws_d.fit_to_pages(1, 0)
    ws_d.repeat_rows(0, 3)

    cols_det = [
        ("Nro Fiscal", 16, "ctr"),
        ("Comprobante ERP", 15, "ctr"),
        ("Tipo", 8, "ctr"),
        ("Fecha", 13, "ctr"),
        ("Sede", 14, "str"),
        ("Asesor", 24, "str"),
        ("RUC / DNI", 14, "ctr"),
        ("Cliente", 34, "str"),
        ("Codigo Repuesto", 18, "ctr"),
        ("Descripcion Repuesto", 40, "str"),
        ("Cantidad", 12, "int"),
        ("Precio Unit. USD", 16, "usd"),
        ("Valor Venta USD", 17, "usd"),
        ("IGV USD", 15, "usd"),
        ("Total con IGV USD", 19, "usd"),
    ]
    _escribir_cabecera_ejecutiva(ws_d, len(cols_det), "Detalle de Items Facturados Almacen (USD — Sin Costos)", meta_txt, kpi_txt, fmts)
    for ci, (cname, cwidth, ctype) in enumerate(cols_det):
        ws_d.set_column(ci, ci, cwidth, col_fmt_map[ctype])
        h_fmt = fmts["hdr_right"] if ctype in ("int", "usd") else (fmts["hdr_center"] if ctype == "ctr" else fmts["hdr_left"])
        ws_d.write(3, ci, cname, h_fmt)
    ws_d.set_row(3, 25)

    rd_idx = 4
    if df_items is not None and not df_items.empty:
        df_det_out = df_items.sort_values(["fecha_hora", "comprobante_clean"], ascending=[False, False]).iloc[:60000]
        for row in df_det_out.itertuples(index=False):
            cid = str(row.comprobante_clean)
            mc = erp_meta.get(cid) or {}
            tasa = float(mc.get("tasa_igv", 0.18))
            doc_f = str(mc.get("nro_documento") or row.doc_fiscal or f"#{cid}").strip()
            cant = round(float(row.cantidad or 0.0), 2)
            vv = round(float(row.valor_venta_usd or 0.0), 2)
            igv = round(vv * tasa, 2)
            tot_c = round(vv + igv, 2)
            p_u = round(abs(vv) / abs(cant), 2) if abs(cant) > 0.0001 else round(abs(vv), 2)
            if vv < 0 and p_u > 0:
                p_u = -p_u
            ws_d.write_row(rd_idx, 0, (
                doc_f, cid, str(mc.get("tipo_erp") or row.tipo_clean or "FA"), str(row.fecha or ""),
                str(row.sede_display or ""), str(row.asesor_display or ""),
                str(row.ruc_clean or ""), str(row.cliente_clean or ""),
                str(row.Codigo_Repuesto or ""), str(row.Descripcion_Repuesto or ""),
                cant, p_u, vv, igv, tot_c,
            ))
            rd_idx += 1
    ws_d.freeze_panes(4, 0)
    ws_d.autofilter(3, 0, max(3, rd_idx - 1), len(cols_det) - 1)

    wb.close()
    buf.seek(0)
    fname = f"Facturacion_Almacen_USD_{res.get('fecha_desde')}_{res.get('fecha_hasta')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.get("/historico/comparativo-yoy/export-csv")
def api_historico_comparativo_yoy_csv(
    tipo: str = "vendedores",
    modo_corte: str = "comparable",
    mes_foco: int = 0,
    canal: str = "mostrador",
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    asesor: str = "",
    reglas: int = 1,
    scope: DataScope = Depends(get_data_scope),
):
    res = construir_comparativo_interanual(
        scope=scope,
        modo_corte=modo_corte,
        mes_foco=mes_foco,
        canal=canal,
        ubi=ubi,
        zona=zona,
        estado_asesor=estado_asesor,
        asesor=asesor,
        reglas=reglas,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)

    if tipo == "meses":
        writer.writerow([
            "Mes", "Corte", "Venta_2025_USD", "Venta_2025_Full_USD", "Mg_2025_Pct",
            "Venta_2026_USD", "Mg_2026_Pct", "Delta_YoY_USD", "Var_YoY_Pct",
            "Var_MoM_Pct", "Clientes_2025", "Clientes_2026", "Cotizado_2025_USD", "Cotizado_2026_USD",
        ])
        for m in res["serie_meses"]:
            writer.writerow([
                m["mes_largo"], m["etiqueta_corte"], m["venta_2025_usd"], m["venta_2025_full_usd"],
                m["mg_2025_pct"] or "", m["venta_2026_usd"], m["mg_2026_pct"] or "",
                m["delta_yoy_usd"], m["var_yoy_pct"] if m["var_yoy_pct"] is not None else "",
                m["var_mom_pct"] if m["var_mom_pct"] is not None else "",
                m["clientes_2025"], m["clientes_2026"], m["cotizado_2025_usd"], m["cotizado_2026_usd"],
            ])
        fname = f"comparativo_mensual_{canal}_2025_vs_2026.csv"
    else:
        writer.writerow([
            "Cod_Asesor", "Asesor", "Sede", "Region_Ubi", "Estado", "Situacion_YoY",
            "Venta_2025_USD", "Venta_2026_USD", "Delta_YoY_USD", "Var_YoY_Pct",
            "Venta_MoM_Prev_USD", "Venta_MoM_Actual_USD", "Var_MoM_Pct",
            "Mg_2025_Pct", "Mg_2026_Pct", "Delta_Mg_pp", "Clientes_2025", "Clientes_2026",
        ])
        for r in res["ranking_vendedores"]:
            writer.writerow([
                r["cod_asesor"], r["asesor"], r["sede"], r["ubi"], r["estado"], r["situacion_yoy"],
                r["venta_2025_usd"], r["venta_2026_usd"], r["delta_yoy_usd"],
                r["var_yoy_pct"] if r["var_yoy_pct"] is not None else "",
                r["venta_mom_prev_usd"], r["venta_mom_actual_usd"],
                r["var_mom_pct"] if r["var_mom_pct"] is not None else "",
                r["mg_2025_pct"] if r["mg_2025_pct"] is not None else "",
                r["mg_2026_pct"] if r["mg_2026_pct"] is not None else "",
                r["delta_mg_pp"] if r["delta_mg_pp"] is not None else "",
                r["clientes_2025"], r["clientes_2026"],
            ])
        fname = f"asesores_{canal}_2025_vs_2026.csv"

    data_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return StreamingResponse(
        io.BytesIO(data_bytes),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )


@router.get("/historico/evolucion-diaria")
def api_historico_evolucion_diaria(
    periodo: str = "",
    canal: str = "mostrador",
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    asesor: str = "",
    reglas: int = 1,
    excluir_hoy: int = 0,
    corte_hasta: str = "",
    scope: DataScope = Depends(get_data_scope),
):
    ver_mg = bool(getattr(scope, "ver_margen", False))
    ver_co = bool(getattr(scope, "ver_costos", False))
    ck = (
        "hist_diario_v2",
        scope.rol,
        scope.ubi_scope,
        scope.cod_asesor,
        ver_mg,
        ver_co,
        periodo.strip().replace("_", "-"),
        canal.strip().lower(),
        ubi.strip().upper(),
        zona.strip().upper(),
        estado_asesor.strip().upper(),
        asesor.strip().upper(),
        int(reglas),
        int(excluir_hoy),
        corte_hasta.strip(),
    )
    cached = get_resp_cache(ck)
    if cached is not None:
        return cached

    res = construir_evolucion_diaria_mes(
        scope=scope,
        periodo=periodo,
        canal=canal,
        ubi=ubi,
        zona=zona,
        estado_asesor=estado_asesor,
        asesor=asesor,
        reglas=reglas,
        excluir_hoy=excluir_hoy,
        corte_hasta=corte_hasta,
        ver_margen=ver_mg,
        ver_costos=ver_co,
    )
    return set_resp_cache(ck, res)


@router.get("/historico/evolucion-diaria/exportar-xlsx")
def api_historico_evolucion_diaria_xlsx(
    periodo: str = "",
    canal: str = "mostrador",
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    asesor: str = "",
    reglas: int = 1,
    excluir_hoy: int = 0,
    corte_hasta: str = "",
    scope: DataScope = Depends(get_data_scope),
):
    from datetime import datetime
    import xlsxwriter
    from app_embudo.domains.exportaciones.router import _crear_formatos_corporativos, _escribir_cabecera_ejecutiva

    if not getattr(scope, "exportar", True):
        raise HTTPException(status_code=403, detail="Tu perfil no tiene permiso para exportar reportes")

    ver_mg = bool(getattr(scope, "ver_margen", False))
    ver_co = bool(getattr(scope, "ver_costos", False))
    res = construir_evolucion_diaria_mes(
        scope=scope,
        periodo=periodo,
        canal=canal,
        ubi=ubi,
        zona=zona,
        estado_asesor=estado_asesor,
        asesor=asesor,
        reglas=reglas,
        excluir_hoy=excluir_hoy,
        corte_hasta=corte_hasta,
        ver_margen=ver_mg,
        ver_costos=ver_co,
    )
    k = res.get("kpis") or {}
    dias_trans = [d for d in (res.get("dias_serie") or []) if d.get("transcurrido")]

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True, "constant_memory": False})
    fmts = _crear_formatos_corporativos(wb)
    col_pct_fmt = fmts.get("col_pct") or wb.add_format({"font_name": "Segoe UI", "font_size": 9.5, "num_format": "0.0%", "align": "right", "valign": "vcenter"})
    col_fmt_map = {
        "str": fmts["col_txt"],
        "ctr": fmts["col_ctr"],
        "int": fmts["col_int"],
        "usd": fmts["col_usd"],
        "pct": col_pct_fmt,
    }

    filtros_meta = [f"Periodo: {res.get('mes_titulo')} ({res.get('periodo')})", f"Corte: {res.get('dia_corte_label')} ({res.get('fecha_corte')})"]
    if ubi:
        filtros_meta.append(f"Region: {ubi}")
    if zona:
        filtros_meta.append(f"Sede: {zona}")
    if asesor:
        filtros_meta.append(f"Asesor: {asesor}")
    filtros_meta.append(f"Reglas Negocio: {'ON' if int(reglas) == 1 else 'OFF'}")
    filtros_meta.append(f"Emitido: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    meta_txt = "   •   ".join(filtros_meta)

    kpi_txt = (
        f"RESUMEN PULSO DIARIO   |   Venta Acum.: ${float(k.get('venta_acum_usd') or 0):,.2f}   |   "
        f"Meta Mes: ${float(k.get('meta_mes_usd') or 0):,.2f} ({float(k.get('avance_meta_mes_pct') or 0):.1f}%)   |   "
        f"Prom. Dia Habil: ${float(k.get('prom_diario_habil_usd') or 0):,.2f}   |   "
        f"Comprobantes: {int(k.get('comprobantes_acum') or 0):,}"
    )

    # Hoja 1: Cronologia Diaria (lun-01, mar-02, ...)
    ws_c = wb.add_worksheet("Cronologia_Diaria")
    ws_c.set_tab_color("#074F69")
    ws_c.hide_gridlines(0)
    ws_c.set_landscape()
    ws_c.fit_to_pages(1, 0)
    ws_c.repeat_rows(0, 3)

    cols_cron = [
        ("Dia Semana", 13, "ctr"),
        ("Fecha", 13, "ctr"),
        ("Cotiz.", 10, "int"),
        ("Monto Cotizado USD", 18, "usd"),
        ("Pedidos", 10, "int"),
        ("Comprobantes", 13, "int"),
        ("Clientes RUC", 13, "int"),
        ("Venta Bruta USD", 16, "usd"),
        ("Notas Credito USD", 16, "usd"),
        ("Venta Neta USD", 17, "usd"),
        ("Meta Dia USD", 15, "usd"),
        ("% Cumpl. Dia", 13, "pct"),
        ("Acumulado Mes USD", 18, "usd"),
        ("% Avance Mes", 13, "pct"),
    ]
    if ver_co:
        cols_cron.append(("Utilidad USD", 15, "usd"))
    if ver_mg:
        cols_cron.append(("% Margen Real", 13, "pct"))

    _escribir_cabecera_ejecutiva(ws_c, len(cols_cron), f"Pulso Diario del Mes — {res.get('mes_titulo')}", meta_txt, kpi_txt, fmts)
    for ci, (cname, cwidth, ctype) in enumerate(cols_cron):
        ws_c.set_column(ci, ci, cwidth, col_fmt_map[ctype])
        h_fmt = fmts["hdr_right"] if ctype in ("int", "usd", "pct") else (fmts["hdr_center"] if ctype == "ctr" else fmts["hdr_left"])
        ws_c.write(3, ci, cname, h_fmt)
    ws_c.set_row(3, 25)

    r_idx = 4
    tot_vb = 0.0
    tot_nc = 0.0
    for d in dias_trans:
        tot_vb += float(d.get("venta_bruta_usd") or 0.0)
        tot_nc += float(d.get("nc_usd") or 0.0)
        c_dia = (float(d["cumpl_dia_pct"]) / 100.0) if d.get("cumpl_dia_pct") is not None else 0.0
        a_mes = (float(d["avance_mes_pct"]) / 100.0) if d.get("avance_mes_pct") is not None else 0.0
        fila_c = [
            d["dia_label"],
            d["fecha"],
            int(d.get("cot_docs") or 0),
            float(d.get("cot_usd") or 0.0),
            int(d.get("ped_docs") or 0),
            int(d.get("comprobantes") or 0),
            int(d.get("clientes_ruc") or 0),
            float(d.get("venta_bruta_usd") or 0.0),
            float(d.get("nc_usd") or 0.0),
            float(d.get("venta_neta_usd") or 0.0),
            float(d.get("meta_dia_usd") or 0.0),
            c_dia,
            float(d.get("acum_venta_usd") or 0.0),
            a_mes,
        ]
        if ver_co:
            fila_c.append(float(d.get("utilidad_usd") or 0.0))
        if ver_mg:
            mg_p = (float(d["margen_pct"]) / 100.0) if d.get("margen_pct") is not None else 0.0
            fila_c.append(mg_p)
        ws_c.write_row(r_idx, 0, fila_c)
        r_idx += 1

    if dias_trans:
        ws_c.set_row(r_idx, 22)
        ws_c.write(r_idx, 0, "TOTAL ACUMULADO", fmts["tot_txt"])
        ws_c.write(r_idx, 1, res.get("dia_corte_label") or "", fmts["tot_txt"])
        ws_c.write(r_idx, 2, int(k.get("cot_acum_docs") or 0), fmts["tot_int"])
        ws_c.write(r_idx, 3, float(k.get("cot_acum_usd") or 0.0), fmts["tot_usd"])
        ws_c.write(r_idx, 4, int(k.get("ped_acum_docs") or 0), fmts["tot_int"])
        ws_c.write(r_idx, 5, int(k.get("comprobantes_acum") or 0), fmts["tot_int"])
        ws_c.write(r_idx, 6, int(k.get("clientes_unicos_mes") or 0), fmts["tot_int"])
        ws_c.write(r_idx, 7, round(tot_vb, 2), fmts["tot_usd"])
        ws_c.write(r_idx, 8, round(tot_nc, 2), fmts["tot_usd"])
        ws_c.write(r_idx, 9, float(k.get("venta_acum_usd") or 0.0), fmts["tot_usd"])
        ws_c.write(r_idx, 10, float(k.get("meta_esperada_corte_usd") or 0.0), fmts["tot_usd"])
        ws_c.write(r_idx, 11, float(k.get("cumpl_esperado_pct") or 0.0) / 100.0, fmts["tot_pct"])
        ws_c.write(r_idx, 12, float(k.get("venta_acum_usd") or 0.0), fmts["tot_usd"])
        ws_c.write(r_idx, 13, float(k.get("avance_meta_mes_pct") or 0.0) / 100.0, fmts["tot_pct"])
        c_extra = 14
        if ver_co:
            ws_c.write(r_idx, c_extra, float(k.get("utilidad_acum_usd") or 0.0), fmts["tot_usd"])
            c_extra += 1
        if ver_mg:
            ws_c.write(r_idx, c_extra, float(k.get("margen_acum_pct") or 0.0) / 100.0, fmts["tot_pct"])

    ws_c.freeze_panes(4, 2)
    ws_c.autofilter(3, 0, max(3, r_idx - 1), len(cols_cron) - 1)

    # Hoja 2: Matriz Zonas y Asesores x Dia (lun-01 | mar-02 | ...)
    mat = res.get("matriz_diaria") or {}
    cols_d = mat.get("columnas_dias") or []
    ws_m = wb.add_worksheet("Matriz_Diaria_Asesores")
    ws_m.set_tab_color("#0D9488")
    ws_m.hide_gridlines(0)
    ws_m.set_landscape()
    ws_m.fit_to_pages(1, 0)
    ws_m.repeat_rows(0, 3)

    cols_mat = [
        ("Cod", 8, "ctr"),
        ("Zona / Asesor Comercial", 28, "str"),
        ("Sede", 13, "str"),
    ]
    for cd in cols_d:
        cols_mat.append((cd["dia_label"], 12, "usd"))
    cols_mat.extend([
        ("Total Acum. USD", 16, "usd"),
        ("Prom. Dia Habil", 15, "usd"),
        ("Meta Mes USD", 15, "usd"),
        ("% Avance Mes", 13, "pct"),
    ])

    _escribir_cabecera_ejecutiva(ws_m, len(cols_mat), f"Matriz Diaria por Zona y Asesor — {res.get('mes_titulo')}", meta_txt, kpi_txt, fmts)
    for ci, (cname, cwidth, ctype) in enumerate(cols_mat):
        ws_m.set_column(ci, ci, cwidth, col_fmt_map[ctype])
        h_fmt = fmts["hdr_right"] if ctype in ("int", "usd", "pct") else (fmts["hdr_center"] if ctype == "ctr" else fmts["hdr_left"])
        ws_m.write(3, ci, cname, h_fmt)
    ws_m.set_row(3, 25)

    rm = 4
    for zn in (mat.get("zonas") or []):
        ws_m.set_row(rm, 20)
        ws_m.write(rm, 0, "", fmts["sub_txt"])
        ws_m.write(rm, 1, f"{zn['label']} ({zn['asesores_count']} asesores)", fmts["sub_txt"])
        ws_m.write(rm, 2, "", fmts["sub_txt"])
        for idx_c, vd in enumerate(zn.get("dias_usd") or []):
            ws_m.write(rm, 3 + idx_c, float(vd or 0.0), fmts["sub_usd"])
        base_end = 3 + len(cols_d)
        ws_m.write(rm, base_end, float(zn.get("total_usd") or 0.0), fmts["sub_usd"])
        ws_m.write(rm, base_end + 1, float(zn.get("prom_habil_usd") or 0.0), fmts["sub_usd"])
        ws_m.write(rm, base_end + 2, float(zn.get("meta_mes_usd") or 0.0), fmts["sub_usd"])
        ws_m.write(rm, base_end + 3, (float(zn["avance_pct"]) / 100.0) if zn.get("avance_pct") is not None else 0.0, fmts["sub_pct"])
        rm += 1

        for ase in (zn.get("asesores") or []):
            fila_a = [ase["cod_asesor"], ase["asesor"], ase["sede"]]
            fila_a.extend(float(v or 0.0) for v in (ase.get("dias_usd") or []))
            fila_a.extend([
                float(ase.get("total_usd") or 0.0),
                float(ase.get("prom_habil_usd") or 0.0),
                float(ase.get("meta_mes_usd") or 0.0),
                (float(ase["avance_pct"]) / 100.0) if ase.get("avance_pct") is not None else 0.0,
            ])
            ws_m.write_row(rm, 0, fila_a)
            rm += 1

    tg = mat.get("total_general") or {}
    if cols_d:
        ws_m.set_row(rm, 22)
        ws_m.write(rm, 0, "", fmts["tot_txt"])
        ws_m.write(rm, 1, "TOTAL GENERAL", fmts["tot_txt"])
        ws_m.write(rm, 2, "", fmts["tot_txt"])
        for idx_c, vd in enumerate(tg.get("dias_usd") or []):
            ws_m.write(rm, 3 + idx_c, float(vd or 0.0), fmts["tot_usd"])
        base_end = 3 + len(cols_d)
        ws_m.write(rm, base_end, float(tg.get("total_usd") or 0.0), fmts["tot_usd"])
        ws_m.write(rm, base_end + 1, float(tg.get("prom_habil_usd") or 0.0), fmts["tot_usd"])
        ws_m.write(rm, base_end + 2, float(tg.get("meta_mes_usd") or 0.0), fmts["tot_usd"])
        ws_m.write(rm, base_end + 3, (float(tg["avance_pct"]) / 100.0) if tg.get("avance_pct") is not None else 0.0, fmts["tot_pct"])

    ws_m.freeze_panes(4, 3)

    wb.close()
    buf.seek(0)
    fname = f"Pulso_Diario_{res.get('periodo')}_{res.get('dia_corte_label')}.xlsx".replace(" ", "_")
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


# [MODULO_INDICADORES_ALMACEN_START]
_CACHE_INDICADORES_ALMACEN = {}
_CACHE_IND_TTL_SEG = 900


@router.get("/almacen/indicadores-anual")
def api_almacen_indicadores_anual(
    anio: int = 2026,
    canal: str = "mostrador",
    corte: str = "completo",
    reglas: int = 1,
    force: int = 0,
    _user: dict = Depends(require_roles("ALMACEN", "ADMIN_MAESTRO")),
    scope: DataScope = Depends(get_data_scope),
):
    from datetime import date as _date
    import calendar as _calendar
    import time as _time
    import pandas as _pd
    from app_embudo.domains.historico_yoy.engine import _obtener_pack_facturas_almacen

    ubi_scope = getattr(scope, "ubi_scope", None)
    rol_sc = getattr(scope, "rol", "")
    ubi_key = (
        ",".join(
            sorted(
                str(u).strip().upper()
                for u in (ubi_scope.split(",") if isinstance(ubi_scope, str) else ubi_scope)
                if str(u).strip()
            )
        )
        if (rol_sc == "ALMACEN" and ubi_scope)
        else ""
    )

    hoy = _date.today()
    canal_norm = str(canal or "mostrador").strip().lower()
    if canal_norm not in ("mostrador", "talleres", "repuestos_total", "todos"):
        canal_norm = "mostrador"
    corte_norm = str(corte or "completo").strip().lower()
    if corte_norm not in ("completo", "cerrado"):
        corte_norm = "completo"

    pack = _obtener_pack_facturas_almacen(reglas=reglas)
    pack_id = id(pack)
    cache_key = (int(anio), canal_norm, corte_norm, int(reglas), ubi_key, hoy.isoformat(), pack_id)
    ahora = _time.monotonic()
    if not force:
        hit = _CACHE_INDICADORES_ALMACEN.get(cache_key)
        if hit and (ahora - hit[0]) < _CACHE_IND_TTL_SEG:
            return hit[1]

    # Usar df_fac pre-agregado (1 fila por comprobante) => 20-50x mas rapido que df_items
    df_fac = pack.get("df_fac") if isinstance(pack, dict) else None
    use_fac = isinstance(df_fac, _pd.DataFrame) and not df_fac.empty

    meses_label = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Set", "Oct", "Nov", "Dic"]
    mes_fin = (hoy.month - 1) if (corte_norm == "cerrado" and int(anio) == hoy.year and hoy.month > 1) else 12

    if canal_norm == "talleres":
        canal_lbl = "Solo Talleres"
    elif canal_norm in ("repuestos_total", "todos"):
        canal_lbl = "Mostrador + Talleres"
    else:
        canal_lbl = "Canal Mostrador"

    if use_fac:
        fechas_dt = _pd.to_datetime(df_fac["fecha"], errors="coerce")
        anno_num = fechas_dt.dt.year
        mes_num = fechas_dt.dt.month
        mask = (anno_num == int(anio)) & (mes_num >= 1) & (mes_num <= mes_fin)

        if "canal_rep" in df_fac.columns:
            c_ser = df_fac["canal_rep"].fillna("").astype(str).str.strip().str.upper()
            if canal_norm == "mostrador":
                mask &= c_ser == "MOSTRADOR"
            elif canal_norm == "talleres":
                mask &= c_ser.str.contains("TALLER", na=False)

        if ubi_key and "ubi" in df_fac.columns:
            ubis_permitidas = set(ubi_key.split(","))
            mask &= df_fac["ubi"].fillna("").astype(str).str.strip().str.upper().isin(ubis_permitidas)

        sub = df_fac.loc[mask].copy()
        if not sub.empty:
            sub["_mes"] = mes_num.loc[mask].astype(int).values
            sub["_venta"] = _pd.to_numeric(sub["valor_venta_usd"], errors="coerce").fillna(0.0)
            sub["_cant"] = _pd.to_numeric(sub.get("cantidad_total", 0.0), errors="coerce").fillna(0.0)
            tipo_s = (
                sub["tipo"] if "tipo" in sub.columns else sub.get("tipo_base", _pd.Series("", index=sub.index))
            ).fillna("").astype(str).str.strip().str.upper()
            sub["_es_nc"] = tipo_s.str.contains("NC|NOT", na=False) | (tipo_s.eq("") & (sub["_venta"] < 0))
            sub["_es_fac"] = ~sub["_es_nc"]
            sub["_ubi"] = (
                sub["ubi"].fillna("SIN ZONA").astype(str).str.strip().str.upper()
                if "ubi" in sub.columns else "SIN ZONA"
            )
            sub["_sede"] = (
                sub["sede"].fillna("Sin Sede").astype(str).str.strip()
                if "sede" in sub.columns else "Sin Sede"
            )
            sub.loc[sub["_ubi"].eq(""), "_ubi"] = "SIN ZONA"
            sub.loc[sub["_sede"].eq(""), "_sede"] = "Sin Sede"
            grp = sub.groupby("_mes", sort=True).agg(
                ventas_usd=("_venta", "sum"),
                unidades=("_cant", "sum"),
                facturas=("_es_fac", "sum"),
                notas_credito=("_es_nc", "sum"),
            )
            fmax = fechas_dt.loc[mask].max()
            # Agrupado por Zona (para grafico de torta)
            grp_zona = (
                sub.groupby("_ubi", sort=False)
                .agg(
                    ventas_usd=("_venta", "sum"),
                    unidades=("_cant", "sum"),
                    facturas=("_es_fac", "sum"),
                    notas_credito=("_es_nc", "sum"),
                )
                .sort_values("ventas_usd", ascending=False)
            )
            # Agrupado por Sede (top 10)
            grp_sede = (
                sub.groupby(["_sede", "_ubi"], sort=False)
                .agg(
                    ventas_usd=("_venta", "sum"),
                    facturas=("_es_fac", "sum"),
                    notas_credito=("_es_nc", "sum"),
                )
                .sort_values("ventas_usd", ascending=False)
                .head(10)
                .reset_index()
                .rename(columns={"_sede": "sede_g", "_ubi": "ubi_g"})
            )
        else:
            grp = _pd.DataFrame()
            grp_zona = _pd.DataFrame()
            grp_sede = _pd.DataFrame()
            fmax = None
    else:
        df = (
            pack["df"]
            if isinstance(pack, dict) and isinstance(pack.get("df"), _pd.DataFrame)
            else next(v for v in pack.values() if isinstance(v, _pd.DataFrame))
        )
        anno_num = _pd.to_numeric(df["anno"], errors="coerce")
        mes_num = _pd.to_numeric(df["mes"], errors="coerce")
        mask = (anno_num == int(anio)) & (mes_num >= 1) & (mes_num <= mes_fin)
        if "canal_rep" in df.columns:
            c_ser = df["canal_rep"].fillna("").astype(str).str.strip().str.upper()
            if canal_norm == "mostrador":
                mask &= c_ser == "MOSTRADOR"
            elif canal_norm == "talleres":
                mask &= c_ser.str.contains("TALLER", na=False)
        if ubi_key and "ubi_display" in df.columns:
            ubis_permitidas = set(ubi_key.split(","))
            mask &= df["ubi_display"].fillna("").astype(str).str.strip().str.upper().isin(ubis_permitidas)
        sub = df.loc[mask]
        if not sub.empty:
            tmp = _pd.DataFrame({
                "_mes": _pd.to_numeric(sub["mes"], errors="coerce"),
                "_venta": _pd.to_numeric(sub["valor_venta_usd"], errors="coerce").fillna(0.0),
                "_cant": _pd.to_numeric(sub["cantidad"], errors="coerce").fillna(0.0),
            })
            grp = tmp.groupby("_mes", sort=True).agg(ventas_usd=("_venta", "sum"), unidades=("_cant", "sum"))
            grp["facturas"] = 0
            grp["notas_credito"] = 0
            fmax = _pd.to_datetime(sub["fecha"], errors="coerce").max() if "fecha" in sub.columns else None
        else:
            grp = _pd.DataFrame()
            fmax = None
        grp_zona = _pd.DataFrame()
        grp_sede = _pd.DataFrame()

    serie = []
    tot_v = 0.0
    tot_q = 0.0
    tot_fac = 0
    tot_nc = 0

    for m in range(1, mes_fin + 1):
        if not grp.empty and m in grp.index:
            v_usd = round(float(grp.loc[m, "ventas_usd"]), 2)
            q_und = round(float(grp.loc[m, "unidades"]), 2)
            n_fac = int(grp.loc[m, "facturas"]) if "facturas" in grp.columns else 0
            n_nc = int(grp.loc[m, "notas_credito"]) if "notas_credito" in grp.columns else 0
        else:
            v_usd, q_und, n_fac, n_nc = 0.0, 0.0, 0, 0
        n_docs = n_fac + n_nc
        ticket_fac = round(v_usd / n_fac, 2) if n_fac > 0 else 0.0
        ticket_und = round(v_usd / q_und, 2) if q_und > 0 else 0.0
        tot_v += v_usd
        tot_q += q_und
        tot_fac += n_fac
        tot_nc += n_nc
        serie.append({
            "mes": m,
            "label": meses_label[m - 1],
            "ventas_usd": v_usd,
            "unidades": q_und,
            "docs": n_docs,
            "facturas": n_fac,
            "notas_credito": n_nc,
            "ticket_prom_usd": ticket_und,
            "ticket_prom_fac_usd": ticket_fac,
        })

    tot_v = round(tot_v, 2)
    tot_q = round(tot_q, 2)
    tot_docs = tot_fac + tot_nc
    ticket_total = round(tot_v / tot_q, 2) if tot_q > 0 else 0.0
    ticket_fac_total = round(tot_v / tot_fac, 2) if tot_fac > 0 else 0.0

    por_zona = []
    if not grp_zona.empty:
        base_z = sum(max(0.0, float(v)) for v in grp_zona["ventas_usd"].tolist()) or 1.0
        for z_name, row_z in grp_zona.iterrows():
            zv = round(float(row_z["ventas_usd"]), 2)
            por_zona.append({
                "zona": str(z_name),
                "ventas_usd": zv,
                "porcentaje": round(max(0.0, zv) * 100.0 / base_z, 1),
                "unidades": round(float(row_z["unidades"]), 2),
                "facturas": int(row_z["facturas"]),
                "notas_credito": int(row_z["notas_credito"]),
            })

    por_sede = []
    if not grp_sede.empty:
        base_s = tot_v if tot_v > 0 else 1.0
        for row_s in grp_sede.itertuples(index=False):
            sv = round(float(row_s.ventas_usd), 2)
            por_sede.append({
                "sede": str(row_s.sede_g),
                "zona": str(row_s.ubi_g),
                "ventas_usd": sv,
                "porcentaje": round(max(0.0, sv) * 100.0 / base_s, 1),
                "facturas": int(row_s.facturas),
                "notas_credito": int(row_s.notas_credito),
            })

    if corte_norm == "cerrado":
        ult_dia = _calendar.monthrange(int(anio), mes_fin)[1]
        fecha_fin_lbl = f"{ult_dia:02d}/{mes_fin:02d}/{anio}"
        modo_lbl = "Corte Cerrado"
    else:
        fecha_fin_lbl = fmax.strftime("%d/%m/%Y") if (fmax is not None and _pd.notna(fmax)) else f"31/12/{anio}"
        modo_lbl = "Año Completo"

    res = {
        "ok": True,
        "anio": int(anio),
        "canal": canal_norm,
        "canal_label": canal_lbl,
        "corte": corte_norm,
        "modo_label": modo_lbl,
        "mes_fin": mes_fin,
        "rango_texto": f"01/01/{anio} al {fecha_fin_lbl}",
        "meses": serie,
        "total_ventas_usd": tot_v,
        "total_unidades": tot_q,
        "total_docs": tot_docs,
        "total_facturas": tot_fac,
        "total_notas_credito": tot_nc,
        "ticket_prom_usd": ticket_total,
        "ticket_prom_fac_usd": ticket_fac_total,
        "por_zona": por_zona,
        "por_sede": por_sede,
    }
    if len(_CACHE_INDICADORES_ALMACEN) > 60:
        _CACHE_INDICADORES_ALMACEN.clear()
    _CACHE_INDICADORES_ALMACEN[cache_key] = (ahora, res)
    return res
# [MODULO_INDICADORES_ALMACEN_END]
