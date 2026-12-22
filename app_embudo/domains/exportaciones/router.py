from fastapi import APIRouter, Depends, HTTPException

from app_embudo.core.security import DataScope, get_data_scope

router = APIRouter(prefix="/api", tags=["exportaciones"])


_STATUS_POSITIVE = {
    "FACTURADO", "FACTURADO_TOTAL", "ACTIVO", "SI", "A", "CLASE A", "VERDE", "CUMPLIDO", "OK",
    "VENDIDO TOTAL", "AGREGADO EN FACTURA",
}
_STATUS_INFO = {
    "VIGENTE_EN_GESTION", "VIGENTE EN GESTION", "CON PEDIDO", "CON_PEDIDO", "NORMAL_8_15D", "B", "CLASE B", "NUEVO",
    "AGREGADO EN PEDIDO", "SIN PEDIDO (VIGENTE)",
}
_STATUS_WARN = {
    "EN_PEDIDO_SIN_FACTURA", "FACTURADO_PARCIAL", "FACTURADO_CON_NC_PARCIAL",
    "PRIORITARIO_3_7D", "AMBAR", "PARCIAL", "REASIGNADA",
    "FACTURADO PARCIAL", "EN PEDIDO (PEND. FACT.)", "CON NOTA CREDITO",
}
_STATUS_CRIT = {
    "PENDIENTE_DE_FACTURAR", "VENCIDA_NO_CONVERTIDA", "VENCIDA", "ANULADA", "ANULADO",
    "CRITICO_0_2D", "DEVUELTO_NC", "FUGA", "EN RIESGO", "RIESGO", "ROJO", "INACTIVO",
    "QUITADO / NO VENDIDO", "NO VENDIDO (VENCIDA)", "ANULADO EN COTIZACION", "DEVUELTO TOTAL (NC)",
}


def _crear_formatos_corporativos(wb):
    font_family = "Segoe UI"
    return {
        "banner": wb.add_format({
            "font_name": font_family, "font_size": 12, "bold": True,
            "font_color": "#FFFFFF", "bg_color": "#0B192C", "valign": "vcenter", "indent": 1,
        }),
        "meta": wb.add_format({
            "font_name": font_family, "font_size": 9, "bold": False,
            "font_color": "#E0F2FE", "bg_color": "#074F69", "valign": "vcenter", "indent": 1,
        }),
        "kpi": wb.add_format({
            "font_name": font_family, "font_size": 9, "bold": True,
            "font_color": "#0F172A", "bg_color": "#F1F5F9", "valign": "vcenter", "indent": 1,
            "bottom": 1, "bottom_color": "#CBD5E1",
        }),
        "hdr_left": wb.add_format({
            "font_name": font_family, "font_size": 9.5, "bold": True,
            "font_color": "#FFFFFF", "bg_color": "#0F172A",
            "align": "left", "valign": "vcenter", "text_wrap": True, "indent": 1,
            "top": 1, "top_color": "#0F172A", "bottom": 2, "bottom_color": "#0284C7",
            "left": 1, "left_color": "#1E293B", "right": 1, "right_color": "#1E293B",
        }),
        "hdr_center": wb.add_format({
            "font_name": font_family, "font_size": 9.5, "bold": True,
            "font_color": "#FFFFFF", "bg_color": "#0F172A",
            "align": "center", "valign": "vcenter", "text_wrap": True,
            "top": 1, "top_color": "#0F172A", "bottom": 2, "bottom_color": "#0284C7",
            "left": 1, "left_color": "#1E293B", "right": 1, "right_color": "#1E293B",
        }),
        "hdr_right": wb.add_format({
            "font_name": font_family, "font_size": 9.5, "bold": True,
            "font_color": "#FFFFFF", "bg_color": "#0F172A",
            "align": "right", "valign": "vcenter", "text_wrap": True,
            "top": 1, "top_color": "#0F172A", "bottom": 2, "bottom_color": "#0284C7",
            "left": 1, "left_color": "#1E293B", "right": 1, "right_color": "#1E293B",
        }),
        # Formatos de columna rapidos para hojas masivas (>5,000 filas)
        "col_txt": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "valign": "vcenter"}),
        "col_ctr": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "align": "center", "valign": "vcenter"}),
        "col_int": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "num_format": "#,##0", "align": "right", "valign": "vcenter"}),
        "col_usd": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "num_format": "$#,##0.00;[Red]-$#,##0.00", "align": "right", "valign": "vcenter"}),
        "col_pct": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "num_format": "0.0%;[Red]-0.0%", "align": "right", "valign": "vcenter"}),
        # Formatos con zebra suave y linea divisoria horizontal sutil para hojas ejecutivas
        "txt": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "txt_z": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "bg_color": "#F8FAFC", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "ctr": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#334155", "align": "center", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "ctr_z": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#334155", "bg_color": "#F8FAFC", "align": "center", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "int": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "num_format": "#,##0", "align": "right", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "int_z": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "bg_color": "#F8FAFC", "num_format": "#,##0", "align": "right", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "dec": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "num_format": "#,##0.00", "align": "right", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "dec_z": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "bg_color": "#F8FAFC", "num_format": "#,##0.00", "align": "right", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "usd": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "num_format": "$#,##0.00", "align": "right", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "usd_z": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "bg_color": "#F8FAFC", "num_format": "$#,##0.00", "align": "right", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "usd_neg": wb.add_format({"font_name": font_family, "font_size": 9.5, "bold": True, "font_color": "#BE123C", "num_format": "-$#,##0.00;$#,##0.00", "align": "right", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "usd_neg_z": wb.add_format({"font_name": font_family, "font_size": 9.5, "bold": True, "font_color": "#BE123C", "bg_color": "#F8FAFC", "num_format": "-$#,##0.00;$#,##0.00", "align": "right", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "pen": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "num_format": '"S/" #,##0.00', "align": "right", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "pen_z": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "bg_color": "#F8FAFC", "num_format": '"S/" #,##0.00', "align": "right", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "pen_neg": wb.add_format({"font_name": font_family, "font_size": 9.5, "bold": True, "font_color": "#BE123C", "num_format": '"S/" #,##0.00;-"S/" #,##0.00', "align": "right", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "pct": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "num_format": "0.0%", "align": "right", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "pct_z": wb.add_format({"font_name": font_family, "font_size": 9.5, "font_color": "#0F172A", "bg_color": "#F8FAFC", "num_format": "0.0%", "align": "right", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "pct_neg": wb.add_format({"font_name": font_family, "font_size": 9.5, "bold": True, "font_color": "#BE123C", "num_format": "0.0%", "align": "right", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        "pct_neg_z": wb.add_format({"font_name": font_family, "font_size": 9.5, "bold": True, "font_color": "#BE123C", "bg_color": "#F8FAFC", "num_format": "0.0%", "align": "right", "bottom": 1, "bottom_color": "#E2E8F0", "valign": "vcenter"}),
        # Badges semanticos de estatus
        "st_pos": wb.add_format({"font_name": font_family, "font_size": 9, "bold": True, "font_color": "#047857", "bg_color": "#ECFDF5", "align": "center", "bottom": 1, "bottom_color": "#A7F3D0", "valign": "vcenter"}),
        "st_info": wb.add_format({"font_name": font_family, "font_size": 9, "bold": True, "font_color": "#0369A1", "bg_color": "#F0F9FF", "align": "center", "bottom": 1, "bottom_color": "#BAE6FD", "valign": "vcenter"}),
        "st_warn": wb.add_format({"font_name": font_family, "font_size": 9, "bold": True, "font_color": "#B45309", "bg_color": "#FFFBEB", "align": "center", "bottom": 1, "bottom_color": "#FDE68A", "valign": "vcenter"}),
        "st_crit": wb.add_format({"font_name": font_family, "font_size": 9, "bold": True, "font_color": "#BE123C", "bg_color": "#FFF1F2", "align": "center", "bottom": 1, "bottom_color": "#FECDD3", "valign": "vcenter"}),
        # Agrupadores de Zona, Subtotales y Totales Contables (doble borde inferior)
        "zone": wb.add_format({
            "font_name": font_family, "font_size": 9.5, "bold": True,
            "font_color": "#0F172A", "bg_color": "#E2E8F0", "valign": "vcenter",
            "top": 1, "top_color": "#CBD5E1", "bottom": 1, "bottom_color": "#94A3B8",
        }),
        "sub_txt": wb.add_format({"font_name": font_family, "font_size": 9.5, "bold": True, "font_color": "#0F172A", "bg_color": "#F1F5F9", "top": 1, "top_color": "#94A3B8", "bottom": 1, "bottom_color": "#94A3B8", "valign": "vcenter"}),
        "sub_int": wb.add_format({"font_name": font_family, "font_size": 9.5, "bold": True, "font_color": "#0F172A", "bg_color": "#F1F5F9", "num_format": "#,##0", "align": "right", "top": 1, "top_color": "#94A3B8", "bottom": 1, "bottom_color": "#94A3B8", "valign": "vcenter"}),
        "sub_usd": wb.add_format({"font_name": font_family, "font_size": 9.5, "bold": True, "font_color": "#0F172A", "bg_color": "#F1F5F9", "num_format": "$#,##0.00", "align": "right", "top": 1, "top_color": "#94A3B8", "bottom": 1, "bottom_color": "#94A3B8", "valign": "vcenter"}),
        "sub_pct": wb.add_format({"font_name": font_family, "font_size": 9.5, "bold": True, "font_color": "#0F172A", "bg_color": "#F1F5F9", "num_format": "0.0%", "align": "right", "top": 1, "top_color": "#94A3B8", "bottom": 1, "bottom_color": "#94A3B8", "valign": "vcenter"}),
        "tot_txt": wb.add_format({"font_name": font_family, "font_size": 10, "bold": True, "font_color": "#0B192C", "bg_color": "#E0F2FE", "top": 1, "top_color": "#074F69", "bottom": 6, "bottom_color": "#074F69", "valign": "vcenter"}),
        "tot_int": wb.add_format({"font_name": font_family, "font_size": 10, "bold": True, "font_color": "#0B192C", "bg_color": "#E0F2FE", "num_format": "#,##0", "align": "right", "top": 1, "top_color": "#074F69", "bottom": 6, "bottom_color": "#074F69", "valign": "vcenter"}),
        "tot_dec": wb.add_format({"font_name": font_family, "font_size": 10, "bold": True, "font_color": "#0B192C", "bg_color": "#E0F2FE", "num_format": "#,##0.00", "align": "right", "top": 1, "top_color": "#074F69", "bottom": 6, "bottom_color": "#074F69", "valign": "vcenter"}),
        "tot_usd": wb.add_format({"font_name": font_family, "font_size": 10, "bold": True, "font_color": "#0B192C", "bg_color": "#E0F2FE", "num_format": "$#,##0.00", "align": "right", "top": 1, "top_color": "#074F69", "bottom": 6, "bottom_color": "#074F69", "valign": "vcenter"}),
        "tot_pen": wb.add_format({"font_name": font_family, "font_size": 10, "bold": True, "font_color": "#0B192C", "bg_color": "#E0F2FE", "num_format": '"S/" #,##0.00', "align": "right", "top": 1, "top_color": "#074F69", "bottom": 6, "bottom_color": "#074F69", "valign": "vcenter"}),
        "tot_pct": wb.add_format({"font_name": font_family, "font_size": 10, "bold": True, "font_color": "#0B192C", "bg_color": "#E0F2FE", "num_format": "0.0%", "align": "right", "top": 1, "top_color": "#074F69", "bottom": 6, "bottom_color": "#074F69", "valign": "vcenter"}),
    }


def _escribir_cabecera_ejecutiva(ws, n_cols: int, titulo: str, meta_txt: str, kpi_txt: str, fmts: dict):
    banner_txt = f"TRACTO CAMIONES USA   |   {titulo.upper()}   ·   TRACTO PULSO — INTELIGENCIA COMERCIAL"
    if n_cols > 1:
        ws.merge_range(0, 0, 0, n_cols - 1, banner_txt, fmts["banner"])
        ws.merge_range(1, 0, 1, n_cols - 1, meta_txt, fmts["meta"])
        ws.merge_range(2, 0, 2, n_cols - 1, kpi_txt, fmts["kpi"])
    else:
        ws.write(0, 0, banner_txt, fmts["banner"])
        ws.write(1, 0, meta_txt, fmts["meta"])
        ws.write(2, 0, kpi_txt, fmts["kpi"])
    ws.set_row(0, 28)
    ws.set_row(1, 19)
    ws.set_row(2, 21)


def _normalizar_periodo_req(periodo: str) -> str:
    import re

    per_req = str(periodo or "").strip()
    if re.match(r"^\d{4}-\d{2}$", per_req):
        return per_req.replace("-", "_")
    if re.match(r"^\d{4}$", per_req):
        return f"ANIO_{per_req}"
    if per_req.upper() == "HISTORICO" or per_req.upper().startswith("ANIO_"):
        return per_req.upper()
    return per_req


@router.post("/exportar_excel_modulo")
def exportar_excel_modulo(
    payload: dict,
    scope: DataScope = Depends(get_data_scope),
):
    import io
    import re
    from datetime import datetime
    import xlsxwriter
    from fastapi.responses import StreamingResponse

    if not scope.exportar:
        raise HTTPException(status_code=403, detail="Sin permiso para exportar reportes")

    titulo = str(payload.get("titulo") or "Reporte Comercial").strip()
    subtitulo = str(payload.get("subtitulo") or "").strip()
    hojas = payload.get("hojas") or []
    nombre_base = re.sub(r"[^A-Za-z0-9_-]+", "_", str(payload.get("nombre_archivo") or "Reporte_Embudo")).strip("_")
    if not nombre_base:
        nombre_base = "Reporte_Embudo"

    if not hojas:
        hojas = [{"nombre": "Resumen", "columnas": ["Mensaje"], "filas": [["Sin datos para exportar"]]}]

    re_usd = re.compile(r"^([+-]?)\$([\d,]+(?:\.\d+)?)\s*(?:USD)?$", re.IGNORECASE)
    re_pen = re.compile(r"^([+-]?)S/\s*([\d,]+(?:\.\d+)?)\s*(?:PEN)?$", re.IGNORECASE)
    re_pct = re.compile(r"^([+-]?[\d,]+(?:\.\d+)?)%$")
    re_num = re.compile(r"^([+-]?[\d,]+(?:\.\d+)?)$")

    def _parse_cell(val, col_name_upper: str):
        if val is None:
            return "", "str", 0
        if isinstance(val, bool):
            return ("SI" if val else "NO"), "status", 2
        if isinstance(val, int):
            es_cod_col = any(w in col_name_upper for w in ("RUC", "DNI", "COD", "NRO", "DOCUMENTO", "PEDIDO", "COTIZ", "COMPROBANTE", "TELEFONO", "CELULAR"))
            if es_cod_col and len(str(abs(val))) >= 3:
                s_id = str(val)
                return s_id, "ctr", len(s_id)
            if any(w in col_name_upper for w in ("USD", "MONTO", "VENTA", "FACTUR", "COSTO", "MARGEN", "NETO", "META", "TICKET", "BRECHA", "SUBTOTAL")):
                if "PCT" not in col_name_upper and "%" not in col_name_upper:
                    return float(val), "usd", len(f"${val:,.2f}")
            return val, "int", len(f"{val:,}")
        if isinstance(val, float):
            if val != val:  # NaN
                return "", "str", 0
            if "%" in col_name_upper or "PCT" in col_name_upper or "MARGEN %" in col_name_upper or "CUMPL" in col_name_upper or "VAR" in col_name_upper or "PART" in col_name_upper or "ACUM" in col_name_upper or "CONV" in col_name_upper:
                p_val = val / 100.0 if abs(val) > 1.5 else val
                return p_val, "pct", 7
            if any(w in col_name_upper for w in ("USD", "MONTO", "VENTA", "FACTUR", "COSTO", "MARGEN", "NETO", "META", "TICKET", "BRECHA", "PROM", "SUBTOTAL", "VALOR")):
                return round(val, 2), "usd", len(f"${val:,.2f}")
            if val.is_integer():
                return int(val), "int", len(f"{int(val):,}")
            return round(val, 2), "dec", len(f"{val:,.2f}")

        raw_s = str(val).strip()
        if not raw_s or raw_s in ("None", "nan", "NaT"):
            return "", "str", 0

        compact = raw_s.replace(" ", "")
        m_u = re_usd.match(compact)
        if m_u:
            sign = -1.0 if m_u.group(1) == "-" else 1.0
            fv = round(sign * float(m_u.group(2).replace(",", "")), 2)
            return fv, "usd", len(f"${fv:,.2f}")

        m_p = re_pen.match(raw_s)
        if m_p:
            sign = -1.0 if m_p.group(1) == "-" else 1.0
            fv = round(sign * float(m_p.group(2).replace(",", "")), 2)
            return fv, "pen", len(f"S/ {fv:,.2f}")

        m_pct = re_pct.match(compact)
        if m_pct:
            fv = float(m_pct.group(1).replace(",", "")) / 100.0
            return fv, "pct", 8

        # Preservar codigos con ceros a la izquierda, RUCs, telefonos y documentos
        es_cod_col = any(w in col_name_upper for w in ("RUC", "DNI", "COD", "NRO", "DOCUMENTO", "COMPROBANTE", "TELEFONO", "CELULAR", "SERIE"))
        tiene_cero_izq = len(raw_s) > 1 and raw_s[0] == "0" and raw_s.isdigit()
        if not es_cod_col and not tiene_cero_izq:
            m_n = re_num.match(compact)
            if m_n and not (len(compact) >= 8 and compact.lstrip("+-").isdigit()):
                num_clean = m_n.group(1).replace(",", "")
                if "." in num_clean:
                    fv = round(float(num_clean), 2)
                    return fv, "dec", len(f"{fv:,.2f}")
                iv = int(num_clean)
                return iv, "int", len(f"{iv:,}")

        up_s = raw_s.upper()
        if up_s in _STATUS_POSITIVE or up_s in _STATUS_INFO or up_s in _STATUS_WARN or up_s in _STATUS_CRIT:
            return raw_s, "status", len(raw_s) + 2
        if es_cod_col or len(raw_s) <= 4 or re.match(r"^\d{4}-\d{2}(-\d{2})?$", raw_s):
            return raw_s, "ctr", len(raw_s)
        return raw_s, "str", len(raw_s)

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"nan_inf_to_errors": True})
    fmts = _crear_formatos_corporativos(wb)
    tab_colors = ["#074F69", "#0D9488", "#1E293B", "#0369A1", "#475569"]
    usados_nombres = set()

    for idx_h, h in enumerate(hojas, 1):
        raw_name = re.sub(r"[\/*?:\[\]]+", "", str(h.get("nombre") or f"Hoja_{idx_h}")).strip() or f"Hoja_{idx_h}"
        sheet_title = raw_name[:31]
        if sheet_title.upper() in usados_nombres:
            suf = f"_{idx_h}"
            sheet_title = f"{raw_name[:31 - len(suf)]}{suf}"
        usados_nombres.add(sheet_title.upper())

        ws = wb.add_worksheet(sheet_title)
        ws.set_tab_color(tab_colors[(idx_h - 1) % len(tab_colors)])
        ws.hide_gridlines(0)
        ws.set_landscape()
        ws.fit_to_pages(1, 0)
        ws.repeat_rows(0, 3)

        cols = [str(c).strip() for c in (h.get("columnas") or [])]
        filas = h.get("filas") or []
        if not cols and filas:
            cols = [f"Col_{i + 1}" for i in range(len(filas[0]))]
        n_cols = max(1, len(cols))
        cols_upper = [c.upper() for c in cols]

        # Pre-analizar filas para detectar alineacion de columnas, anchos y KPIs automaticos
        parsed_rows = []
        col_types_count = [{t: 0 for t in ("usd", "pen", "pct", "int", "dec", "ctr", "status", "str")} for _ in range(n_cols)]
        col_max_w = [max(len(c) + 3, 10) for c in (cols or ["Mensaje"])]
        col_sums_usd = [0.0] * n_cols
        col_has_usd = [False] * n_cols
        n_data_rows = 0
        last_non_total_offset = -1

        for r_off, fila in enumerate(filas):
            primera = str(fila[0] if fila else "").strip().upper()
            segunda = str(fila[1] if len(fila) > 1 else "").strip().upper()
            es_zona = primera.startswith("ZONA ") and all(str(x or "").strip() == "" for x in fila[1:])
            es_subtotal = ("SUBTOTAL" in primera) or ("SUBTOTAL" in segunda)
            es_total = (not es_subtotal) and (
                primera.startswith("TOTAL") or segunda.startswith("TOTAL")
            )
            row_kind = "zone" if es_zona else ("subtotal" if es_subtotal else ("total" if es_total else "data"))
            if row_kind == "data":
                n_data_rows += 1
                last_non_total_offset = r_off
            elif row_kind in ("zone", "subtotal"):
                last_non_total_offset = r_off

            p_cells = []
            for ci in range(n_cols):
                raw_v = fila[ci] if ci < len(fila) else ""
                c_up = cols_upper[ci] if ci < len(cols_upper) else ""
                pv, pt, pw = _parse_cell(raw_v, c_up)
                p_cells.append((pv, pt))
                if row_kind == "data" and pv != "":
                    col_types_count[ci][pt] = col_types_count[ci].get(pt, 0) + 1
                    if pt == "usd" and isinstance(pv, (int, float)):
                        col_sums_usd[ci] += float(pv)
                        col_has_usd[ci] = True
                if not es_zona and r_off < 400:
                    if pw + 4 > col_max_w[ci]:
                        col_max_w[ci] = pw + 4
            parsed_rows.append((row_kind, p_cells))

        kpi_txt = str(h.get("kpis_texto") or "").strip()
        if not kpi_txt:
            partes_kpi = [f"Registros: {n_data_rows:,}"]
            usd_added = 0
            for ci in range(n_cols):
                c_lbl = cols[ci] if ci < len(cols) else f"Col {ci + 1}"
                c_up = c_lbl.upper()
                if col_has_usd[ci] and not any(x in c_up for x in ("UNIT", "TICKET", "PROM", "PRECIO")):
                    partes_kpi.append(f"{c_lbl}: ${col_sums_usd[ci]:,.2f}")
                    usd_added += 1
                    if usd_added >= 4:
                        break
            kpi_txt = "RESUMEN EJECUTIVO   |   " + "   |   ".join(partes_kpi)

        meta_txt = subtitulo or f"Emitido: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        _escribir_cabecera_ejecutiva(ws, n_cols, f"{titulo} — {sheet_title.replace('_', ' ')}", meta_txt, kpi_txt, fmts)

        row_hdr = 3
        ws.set_row(row_hdr, 25)
        for ci in range(n_cols):
            cname = cols[ci] if ci < len(cols) else f"Col_{ci + 1}"
            ws.set_column(ci, ci, min(max(col_max_w[ci], 10), 46))
            cnts = col_types_count[ci]
            num_votes = cnts["usd"] + cnts["pen"] + cnts["pct"] + cnts["int"] + cnts["dec"]
            ctr_votes = cnts["ctr"] + cnts["status"]
            if num_votes > 0 and num_votes >= max(cnts["str"], ctr_votes):
                h_fmt = fmts["hdr_right"]
            elif ctr_votes > 0 and ctr_votes >= cnts["str"]:
                h_fmt = fmts["hdr_center"]
            else:
                h_fmt = fmts["hdr_left"]
            ws.write(row_hdr, ci, cname, h_fmt)

        usar_altura_fila = len(parsed_rows) <= 5000
        for r_off, (row_kind, p_cells) in enumerate(parsed_rows):
            ri = row_hdr + 1 + r_off
            if row_kind == "zone":
                ws.set_row(ri, 20)
                z_txt = str(p_cells[0][0] or "")
                if n_cols > 1:
                    ws.merge_range(ri, 0, ri, n_cols - 1, z_txt, fmts["zone"])
                else:
                    ws.write(ri, 0, z_txt, fmts["zone"])
                continue

            if usar_altura_fila:
                ws.set_row(ri, 22 if row_kind in ("total", "subtotal") else 18.5)

            z = (r_off % 2 == 1)
            for ci, (pv, pt) in enumerate(p_cells):
                if row_kind == "total":
                    c_fmt = (
                        fmts["tot_usd"] if pt == "usd" else
                        fmts["tot_pen"] if pt == "pen" else
                        fmts["tot_pct"] if pt == "pct" else
                        fmts["tot_int"] if pt == "int" else
                        fmts["tot_dec"] if pt == "dec" else
                        fmts["tot_txt"]
                    )
                    ws.write(ri, ci, pv, c_fmt)
                elif row_kind == "subtotal":
                    c_fmt = (
                        fmts["sub_usd"] if pt in ("usd", "pen") else
                        fmts["sub_pct"] if pt == "pct" else
                        fmts["sub_int"] if pt in ("int", "dec") else
                        fmts["sub_txt"]
                    )
                    ws.write(ri, ci, pv, c_fmt)
                else:
                    if pt == "usd":
                        if isinstance(pv, (int, float)) and pv < 0:
                            c_fmt = fmts["usd_neg_z"] if z else fmts["usd_neg"]
                        else:
                            c_fmt = fmts["usd_z"] if z else fmts["usd"]
                    elif pt == "pen":
                        if isinstance(pv, (int, float)) and pv < 0:
                            c_fmt = fmts["pen_neg"]
                        else:
                            c_fmt = fmts["pen_z"] if z else fmts["pen"]
                    elif pt == "pct":
                        if isinstance(pv, (int, float)) and pv < 0:
                            c_fmt = fmts["pct_neg_z"] if z else fmts["pct_neg"]
                        else:
                            c_fmt = fmts["pct_z"] if z else fmts["pct"]
                    elif pt == "int":
                        c_fmt = fmts["int_z"] if z else fmts["int"]
                    elif pt == "dec":
                        c_fmt = fmts["dec_z"] if z else fmts["dec"]
                    elif pt == "status":
                        up_v = str(pv).upper()
                        c_fmt = (
                            fmts["st_pos"] if up_v in _STATUS_POSITIVE else
                            fmts["st_info"] if up_v in _STATUS_INFO else
                            fmts["st_warn"] if up_v in _STATUS_WARN else
                            fmts["st_crit"]
                        )
                    elif pt == "ctr":
                        c_fmt = fmts["ctr_z"] if z else fmts["ctr"]
                    else:
                        c_fmt = fmts["txt_z"] if z else fmts["txt"]
                    ws.write(ri, ci, pv, c_fmt)

        ws.freeze_panes(row_hdr + 1, 0)
        end_filter_row = row_hdr + 1 + max(0, last_non_total_offset) if last_non_total_offset >= 0 else row_hdr
        ws.autofilter(row_hdr, 0, max(row_hdr, end_filter_row), n_cols - 1)

    wb.close()
    buf.seek(0)
    fname = f"{nombre_base}_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


def _conciliar_items_cotizaciones(
    df_cot_src,
    df_ped_src,
    *,
    g_dc_meta=None,
    ver_costos: bool = False,
):
    """
    Construye el desglose y conciliacion linea por linea (Cotizacion x SKU) cruzando
    la cotizacion original contra todos los pedidos/facturas/NC derivados de ella.
    Detecta exactamente:
      - Items vendidos al 100% (VENDIDO TOTAL)
      - Items con facturacion parcial o recorte de cantidad (FACTURADO PARCIAL)
      - Items quitados / no comprados en una cotizacion que si tuvo pedido/factura (QUITADO / NO VENDIDO)
      - Items agregados directamente en el pedido/factura que no estaban en la cotizacion (AGREGADO EN FACTURA / PEDIDO)
      - Items con devolucion por Nota de Credito (DEVUELTO TOTAL (NC) / CON NOTA CREDITO)
      - Items pendientes en pedido o en cotizaciones vigentes/vencidas/anuladas.
    """
    import re
    import numpy as np
    import pandas as pd

    def _norm_key(v):
        if v is None or (isinstance(v, float) and np.isnan(v)):
            return ""
        s = str(v).strip()
        if s in ("None", "nan", "NaT"):
            return ""
        return re.sub(r"\.0$", "", s)

    def _join_uniq(vals):
        out = []
        seen = set()
        for x in vals:
            s = _norm_key(x)
            if not s or s.upper() in ("SIN PEDIDO", "SIN FACTURAR"):
                continue
            for part in s.split(","):
                p = part.strip()
                if p and p not in seen:
                    seen.add(p)
                    out.append(p)
        return ", ".join(out)

    if df_cot_src is None or df_cot_src.empty:
        return pd.DataFrame()

    cots_validas = set(df_cot_src["Nro_Cotizacion"].dropna().map(_norm_key)) - {""}
    if not cots_validas:
        return pd.DataFrame()

    # Mapa de metadatos de cabecera por cotizacion
    hdr_map = {}
    if g_dc_meta is not None and not g_dc_meta.empty:
        for r in g_dc_meta.itertuples(index=False):
            nk = _norm_key(getattr(r, "Nro_Cotizacion", ""))
            if nk:
                hdr_map[nk] = {
                    "nro": nk,
                    "fecha": _norm_key(getattr(r, "Fecha_Cotizacion", "")),
                    "estado_erp": _norm_key(getattr(r, "Estado_Cotizacion", "")),
                    "estatus_cot": _norm_key(getattr(r, "Estatus", "")),
                    "cod_asesor": _norm_key(getattr(r, "Cod_Asesor", "")),
                    "asesor": _norm_key(getattr(r, "Asesor", "")),
                    "zona": _norm_key(getattr(r, "Zona", "")),
                    "ubi": _norm_key(getattr(r, "Ubi", "")),
                    "cotizador": _norm_key(getattr(r, "Cotizador_Nombre", "")) or _norm_key(getattr(r, "Usuario_Creador", "")),
                    "ruc": _norm_key(getattr(r, "Cliente_RUC", "")),
                    "cliente": _norm_key(getattr(r, "Cliente", "")),
                    "ped_hdr": _norm_key(getattr(r, "Nro_Pedido_Ref", "")),
                    "fac_hdr": _norm_key(getattr(r, "Nro_Factura_Ref", "")),
                    "tiene_cierre_cot": (
                        float(getattr(r, "Monto_Pedido_USD", 0) or 0) > 0.01
                        or float(getattr(r, "Monto_Facturado_USD", 0) or 0) > 0.01
                        or bool(_norm_key(getattr(r, "Nro_Pedido_Ref", "")))
                        or bool(_norm_key(getattr(r, "Nro_Factura_Ref", "")))
                    ),
                }

    def _num_series(df_obj, col_name, default_val=0.0):
        if col_name in df_obj.columns:
            return pd.to_numeric(df_obj[col_name], errors="coerce").fillna(default_val)
        return pd.Series(default_val, index=df_obj.index, dtype="float64")

    # Agrupar cotizaciones por (Nro_Cotizacion, Codigo_Repuesto) preservando orden de aparicion
    dfc = df_cot_src.copy()
    dfc["nk_cot"] = dfc["Nro_Cotizacion"].map(_norm_key)
    dfc = dfc[dfc["nk_cot"].isin(cots_validas)].copy()
    dfc["sku_k"] = dfc["Codigo_Repuesto"].fillna("").astype(str).str.strip().replace({"nan": "", "None": ""})
    dfc["cant_c"] = _num_series(dfc, "Cantidad_Cotizada", 0.0)
    dfc["m_cot"] = _num_series(dfc, "Monto_Cotizado_Neto_USD", 0.0)
    dfc["m_desc"] = _num_series(dfc, "Monto_Descuento_Cot_USD", 0.0)
    dfc["costo_u"] = _num_series(dfc, "Costo_Ref_Unit_USD", 0.0)
    dfc["costo_tot_c"] = dfc["cant_c"] * dfc["costo_u"]
    dfc["c_ped_fallback"] = _num_series(dfc, "Cantidad_Pedida", 0.0)
    dfc["m_ped_fallback"] = _num_series(dfc, "Monto_Pedido_USD", 0.0)
    dfc["c_fac_fallback"] = _num_series(dfc, "Cantidad_Facturada_Real", 0.0)
    dfc["m_fac_fallback"] = _num_series(dfc, "Monto_Facturado_USD", 0.0)
    if "Nro_Pedido_Ref" not in dfc.columns:
        dfc["Nro_Pedido_Ref"] = ""
    if "Nro_Factura_Ref" not in dfc.columns:
        dfc["Nro_Factura_Ref"] = ""

    if not hdr_map:
        for nk, grp_h in dfc.groupby("nk_cot", sort=False):
            r0 = grp_h.iloc[0]
            ped_h = _join_uniq(grp_h["Nro_Pedido_Ref"])
            fac_h = _join_uniq(grp_h["Nro_Factura_Ref"])
            hdr_map[nk] = {
                "nro": nk,
                "fecha": _norm_key(r0.get("Fecha_Cotizacion", "")),
                "estado_erp": _norm_key(r0.get("Estado_Cotizacion", "")),
                "estatus_cot": _norm_key(r0.get("Estatus_Embudo", "")),
                "cod_asesor": _norm_key(r0.get("Cod_Asesor_Norm", "")),
                "asesor": _norm_key(r0.get("Asesor_Cotizo", "")),
                "zona": _norm_key(r0.get("Zona_Asesor", "")),
                "ubi": _norm_key(r0.get("Ubi_Asesor", "")),
                "cotizador": _norm_key(r0.get("Cotizador_Nombre", "")) or _norm_key(r0.get("Usuario_Creador", "")),
                "ruc": _norm_key(r0.get("Cliente_RUC", "")),
                "cliente": _norm_key(r0.get("Cliente_Nombre", "")),
                "ped_hdr": ped_h,
                "fac_hdr": fac_h,
                "tiene_cierre_cot": (
                    float(grp_h["m_ped_fallback"].sum()) > 0.01
                    or float(grp_h["m_fac_fallback"].sum()) > 0.01
                    or bool(ped_h)
                    or bool(fac_h)
                ),
            }

    cot_grp = (
        dfc.groupby(["nk_cot", "sku_k"], as_index=False, sort=False)
        .agg(
            desc_rep=("Descripcion_Repuesto", "first"),
            marca=("Marca", "first"),
            linea=("Linea_Clean" if "Linea_Clean" in dfc.columns else "Linea_Producto", "first"),
            almacen=("Almacen", "first"),
            stock=("Stock_Disponible", "first") if "Stock_Disponible" in dfc.columns else ("Almacen", lambda _: None),
            cant_cot=("cant_c", "sum"),
            desc_usd=("m_desc", "sum"),
            monto_cot=("m_cot", "sum"),
            costo_u_cot=("costo_u", "first"),
            costo_tot_cot=("costo_tot_c", "sum"),
            c_ped_fb=("c_ped_fallback", "sum"),
            m_ped_fb=("m_ped_fallback", "sum"),
            c_fac_fb=("c_fac_fallback", "sum"),
            m_fac_fb=("m_fac_fallback", "sum"),
            ped_ref_fb=("Nro_Pedido_Ref", _join_uniq),
            fac_ref_fb=("Nro_Factura_Ref", _join_uniq),
            est_item_fb=("Estatus_Embudo", "first"),
        )
    )

    # Agrupar pedidos activos vinculados por Nro_Cotizacion_Origen + Codigo_Repuesto
    ped_map = {}
    cots_con_ped_real = set()
    if df_ped_src is not None and not df_ped_src.empty and "Nro_Cotizacion_Origen" in df_ped_src.columns:
        dfp = df_ped_src.copy()
        dfp["nk_orig"] = dfp["Nro_Cotizacion_Origen"].map(_norm_key)
        dfp = dfp[dfp["nk_orig"].isin(cots_validas)]
        if not dfp.empty and "Estado_Pedido" in dfp.columns:
            dfp = dfp[dfp["Estado_Pedido"].fillna("").astype(str).str.strip().str.upper() != "AN"]
        if not dfp.empty:
            dfp = dfp.copy()
            dfp["sku_k"] = dfp["Codigo_Repuesto"].fillna("").astype(str).str.strip().replace({"nan": "", "None": ""})
            dfp["c_ped_v"] = _num_series(dfp, "Cantidad_Pedida", 0.0)
            dfp["m_ped_v"] = _num_series(dfp, "Monto_Pedido_Neto_USD", 0.0)
            dfp["c_fac_v"] = _num_series(dfp, "Cantidad_Facturada_Real", 0.0)
            dfp["m_fac_v"] = _num_series(dfp, "Monto_Facturado_Pedido_USD", 0.0)
            dfp["c_nc_v"] = _num_series(dfp, "Cantidad_NC_Real", 0.0).abs()
            dfp["m_nc_v"] = _num_series(dfp, "Monto_NC_USD", 0.0).abs()
            _col_neto_ef = "Monto_Neto_Efectivo_USD" if "Monto_Neto_Efectivo_USD" in dfp.columns else "Monto_Neto_Post_NC_USD"
            dfp["m_neto_v"] = _num_series(dfp, _col_neto_ef, 0.0)
            dfp["costo_u_pv"] = _num_series(dfp, "Costo_Ref_Unit_USD", 0.0)
            if "Nro_Factura_Ref" not in dfp.columns:
                dfp["Nro_Factura_Ref"] = ""

            ped_grp = (
                dfp.groupby(["nk_orig", "sku_k"], as_index=False, sort=False)
                .agg(
                    desc_rep=("Descripcion_Repuesto", "first"),
                    marca=("Marca", "first"),
                    linea=("Linea_Producto", "first"),
                    almacen=("Almacen", "first"),
                    stock=("Stock_Disponible", "first") if "Stock_Disponible" in dfp.columns else ("Almacen", lambda _: None),
                    c_ped=("c_ped_v", "sum"),
                    m_ped=("m_ped_v", "sum"),
                    c_fac=("c_fac_v", "sum"),
                    m_fac=("m_fac_v", "sum"),
                    c_nc=("c_nc_v", "sum"),
                    m_nc=("m_nc_v", "sum"),
                    m_neto=("m_neto_v", "sum"),
                    costo_u_p=("costo_u_pv", "first"),
                    ped_refs=("Nro_Pedido", _join_uniq),
                    fac_refs=("Nro_Factura_Ref", _join_uniq),
                    nc_refs=("Nro_NC_Ref", _join_uniq) if "Nro_NC_Ref" in dfp.columns else ("Nro_Pedido", lambda _: ""),
                )
            )
            for rp in ped_grp.itertuples(index=False):
                cots_con_ped_real.add(rp.nk_orig)
                ped_map[(rp.nk_orig, rp.sku_k)] = rp
                if rp.nk_orig in hdr_map:
                    hdr_map[rp.nk_orig]["tiene_cierre_cot"] = True
                    if not hdr_map[rp.nk_orig]["ped_hdr"] and rp.ped_refs:
                        hdr_map[rp.nk_orig]["ped_hdr"] = rp.ped_refs
                    if not hdr_map[rp.nk_orig]["fac_hdr"] and rp.fac_refs:
                        hdr_map[rp.nk_orig]["fac_hdr"] = rp.fac_refs

    # Indexar items de cotizacion por Nro_Cotizacion
    cot_items_by_nro = {}
    for rc in cot_grp.itertuples(index=False):
        cot_items_by_nro.setdefault(rc.nk_cot, []).append(rc)

    ped_extra_by_nro = {}
    for (nk_p, sku_p), rp in ped_map.items():
        ped_extra_by_nro.setdefault(nk_p, []).append((sku_p, rp))

    # Orden de cotizaciones siguiendo g_dc_meta si existe, o orden natural
    if g_dc_meta is not None and not g_dc_meta.empty:
        orden_nros = [_norm_key(x) for x in g_dc_meta["Nro_Cotizacion"] if _norm_key(x) in cots_validas]
    else:
        orden_nros = list(dict.fromkeys(dfc["nk_cot"].tolist()))

    registros = []
    for nk in orden_nros:
        hm = hdr_map.get(nk) or {
            "nro": nk, "fecha": "", "estado_erp": "", "estatus_cot": "",
            "cod_asesor": "", "asesor": "", "zona": "", "ubi": "",
            "cotizador": "", "ruc": "", "cliente": "",
            "ped_hdr": "", "fac_hdr": "", "tiene_cierre_cot": False,
        }
        est_cot_up = hm["estatus_cot"].upper()
        erp_up = hm["estado_erp"].upper()
        es_anulada_cot = (erp_up == "AN") or ("ANUL" in est_cot_up)
        es_vencida_cot = ("VENCID" in est_cot_up) or ("PERDID" in est_cot_up)
        tiene_cierre_cot = bool(hm["tiene_cierre_cot"]) or (nk in cots_con_ped_real)

        vistos_skus = set()
        item_seq = 0

        # 1) Items originalmente cotizados
        for rc in cot_items_by_nro.get(nk, []):
            item_seq += 1
            sku = rc.sku_k
            vistos_skus.add(sku)
            rp = ped_map.get((nk, sku))

            cant_cot = round(float(rc.cant_cot or 0.0), 2)
            m_cot = round(float(rc.monto_cot or 0.0), 2)
            p_unit_cot = round(m_cot / cant_cot, 2) if cant_cot > 0 else 0.0

            if rp is not None:
                cant_ped = round(float(rp.c_ped or 0.0), 2)
                m_ped = round(float(rp.m_ped or 0.0), 2)
                cant_fac = round(float(rp.c_fac or 0.0), 2)
                m_fac = round(float(rp.m_fac or 0.0), 2)
                cant_nc = round(float(rp.c_nc or 0.0), 2)
                m_nc = round(float(rp.m_nc or 0.0), 2)
                m_neto = round(float(rp.m_neto or 0.0), 2)
                ped_ref = rp.ped_refs or rc.ped_ref_fb or hm["ped_hdr"]
                fac_ref = rp.fac_refs or rc.fac_ref_fb
                nc_ref = rp.nc_refs
            elif nk not in cots_con_ped_real:
                # Respaldo de columnas ya trazadas en df_cot (p.ej. pedido en otro mes)
                cant_ped = round(float(rc.c_ped_fb or 0.0), 2)
                m_ped = round(float(rc.m_ped_fb or 0.0), 2)
                cant_fac = round(float(rc.c_fac_fb or 0.0), 2)
                m_fac = round(float(rc.m_fac_fb or 0.0), 2)
                cant_nc = 0.0
                m_nc = 0.0
                m_neto = m_fac
                ped_ref = rc.ped_ref_fb
                fac_ref = rc.fac_ref_fb
                nc_ref = ""
            else:
                # La cotizacion SI genero pedido en este periodo, pero este SKU fue QUITADO del pedido!
                cant_ped = 0.0
                m_ped = 0.0
                cant_fac = 0.0
                m_fac = 0.0
                cant_nc = 0.0
                m_nc = 0.0
                m_neto = 0.0
                ped_ref = hm["ped_hdr"]
                fac_ref = ""
                nc_ref = ""

            cant_neta_vend = round(max(0.0, cant_fac - cant_nc), 2)
            p_unit_fac = round(m_fac / cant_fac, 2) if cant_fac > 0 else 0.0
            cant_no_vend = round(max(0.0, cant_cot - cant_neta_vend), 2)
            monto_no_vend = round(max(0.0, m_cot - max(0.0, m_neto)), 2)
            delta_usd = round(m_neto - m_cot, 2)

            if es_anulada_cot and cant_fac <= 0 and cant_ped <= 0:
                res_item = "ANULADO EN COTIZACION"
            elif cant_fac > 0:
                if cant_nc >= cant_fac and m_neto <= 0.01:
                    res_item = "DEVUELTO TOTAL (NC)"
                elif cant_nc > 0:
                    res_item = "CON NOTA CREDITO"
                elif cant_fac + 0.001 < cant_cot:
                    res_item = "FACTURADO PARCIAL"
                else:
                    res_item = "VENDIDO TOTAL"
            elif cant_ped > 0:
                res_item = "EN PEDIDO (PEND. FACT.)"
            elif tiene_cierre_cot:
                res_item = "QUITADO / NO VENDIDO"
            elif es_vencida_cot:
                res_item = "NO VENDIDO (VENCIDA)"
            else:
                res_item = "SIN PEDIDO (VIGENTE)"

            costo_u = round(float(rc.costo_u_cot or 0.0), 2)
            mg_cot = round((m_cot - float(rc.costo_tot_cot or 0.0)) / m_cot, 4) if (m_cot > 0 and costo_u > 0) else None

            rec = {
                "Nro_Cotizacion": nk,
                "Fecha_Cotizacion": hm["fecha"],
                "Estatus_Cotizacion": hm["estatus_cot"],
                "Estado_ERP": hm["estado_erp"],
                "Cod_Asesor": hm["cod_asesor"],
                "Asesor": hm["asesor"],
                "Zona": hm["zona"],
                "Ubi": hm["ubi"],
                "Cotizador": hm["cotizador"],
                "Cliente_RUC": hm["ruc"],
                "Cliente": hm["cliente"],
                "Item_Nro": item_seq,
                "Origen_Item": "COTIZADO",
                "Resultado_Item": res_item,
                "Codigo_Repuesto": sku,
                "Descripcion_Repuesto": _norm_key(rc.desc_rep),
                "Marca": _norm_key(rc.marca),
                "Linea": _norm_key(rc.linea),
                "Almacen": _norm_key(rc.almacen),
                "Stock_Disponible": rc.stock,
                "Cant_Cotizada": cant_cot,
                "Precio_Unit_Cot_USD": p_unit_cot,
                "Descuento_Cot_USD": round(float(rc.desc_usd or 0.0), 2),
                "Monto_Cotizado_USD": m_cot,
                "Cant_Pedida": cant_ped,
                "Monto_Pedido_USD": m_ped,
                "Cant_Facturada": cant_fac,
                "Precio_Unit_Fact_USD": p_unit_fac,
                "Monto_Facturado_Bruto_USD": m_fac,
                "Cant_NC": cant_nc,
                "Monto_NC_USD": -m_nc if m_nc > 0 else 0.0,
                "Cant_Vendida_Neta": cant_neta_vend,
                "Monto_Facturado_Neto_USD": m_neto,
                "Cant_No_Vendida": cant_no_vend,
                "Monto_No_Vendido_USD": monto_no_vend,
                "Diferencia_Neto_vs_Cot_USD": delta_usd,
                "Nro_Pedido_Ref": ped_ref,
                "Nro_Factura_Ref": fac_ref,
                "Nro_NC_Ref": nc_ref,
            }
            if ver_costos:
                rec["Costo_Unit_USD"] = costo_u
                rec["Margen_Cot_Pct"] = mg_cot
            registros.append(rec)

        # 2) Items AGREGADOS directamente en el Pedido/Factura que NO estaban en la cotizacion original
        for sku_p, rp in ped_extra_by_nro.get(nk, []):
            if sku_p in vistos_skus:
                continue
            item_seq += 1
            cant_ped = round(float(rp.c_ped or 0.0), 2)
            m_ped = round(float(rp.m_ped or 0.0), 2)
            cant_fac = round(float(rp.c_fac or 0.0), 2)
            m_fac = round(float(rp.m_fac or 0.0), 2)
            cant_nc = round(float(rp.c_nc or 0.0), 2)
            m_nc = round(float(rp.m_nc or 0.0), 2)
            m_neto = round(float(rp.m_neto or 0.0), 2)
            cant_neta_vend = round(max(0.0, cant_fac - cant_nc), 2)
            p_unit_fac = round(m_fac / cant_fac, 2) if cant_fac > 0 else (round(m_ped / cant_ped, 2) if cant_ped > 0 else 0.0)

            if cant_fac > 0:
                if cant_nc >= cant_fac and m_neto <= 0.01:
                    res_item = "DEVUELTO TOTAL (NC)"
                else:
                    res_item = "AGREGADO EN FACTURA"
            else:
                res_item = "AGREGADO EN PEDIDO"

            costo_u = round(float(rp.costo_u_p or 0.0), 2)
            mg_fac = round((m_neto - (cant_neta_vend * costo_u)) / m_neto, 4) if (m_neto > 0 and costo_u > 0) else None

            rec = {
                "Nro_Cotizacion": nk,
                "Fecha_Cotizacion": hm["fecha"],
                "Estatus_Cotizacion": hm["estatus_cot"],
                "Estado_ERP": hm["estado_erp"],
                "Cod_Asesor": hm["cod_asesor"],
                "Asesor": hm["asesor"],
                "Zona": hm["zona"],
                "Ubi": hm["ubi"],
                "Cotizador": hm["cotizador"],
                "Cliente_RUC": hm["ruc"],
                "Cliente": hm["cliente"],
                "Item_Nro": item_seq,
                "Origen_Item": "AGREGADO EN PEDIDO/FACT.",
                "Resultado_Item": res_item,
                "Codigo_Repuesto": sku_p,
                "Descripcion_Repuesto": _norm_key(rp.desc_rep),
                "Marca": _norm_key(rp.marca),
                "Linea": _norm_key(rp.linea),
                "Almacen": _norm_key(rp.almacen),
                "Stock_Disponible": rp.stock,
                "Cant_Cotizada": 0.0,
                "Precio_Unit_Cot_USD": 0.0,
                "Descuento_Cot_USD": 0.0,
                "Monto_Cotizado_USD": 0.0,
                "Cant_Pedida": cant_ped,
                "Monto_Pedido_USD": m_ped,
                "Cant_Facturada": cant_fac,
                "Precio_Unit_Fact_USD": p_unit_fac,
                "Monto_Facturado_Bruto_USD": m_fac,
                "Cant_NC": cant_nc,
                "Monto_NC_USD": -m_nc if m_nc > 0 else 0.0,
                "Cant_Vendida_Neta": cant_neta_vend,
                "Monto_Facturado_Neto_USD": m_neto,
                "Cant_No_Vendida": 0.0,
                "Monto_No_Vendido_USD": 0.0,
                "Diferencia_Neto_vs_Cot_USD": round(m_neto, 2),
                "Nro_Pedido_Ref": rp.ped_refs or hm["ped_hdr"],
                "Nro_Factura_Ref": rp.fac_refs or hm["fac_hdr"],
                "Nro_NC_Ref": rp.nc_refs,
            }
            if ver_costos:
                rec["Costo_Unit_USD"] = costo_u
                rec["Margen_Cot_Pct"] = mg_fac
            registros.append(rec)

    return pd.DataFrame(registros)


def _consultar_cotizaciones_periodo(
    *,
    periodo: str = "",
    dia: str = "",
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    linea: str = "",
    asesor: str = "",
    usuario: str = "",
    reglas: int = 1,
    grupo_estatus: str = "",
    estatus: str = "",
    q: str = "",
    solo_reasignadas: int = 0,
    orden: str = "fecha_desc",
    incluir_fuentes_items: bool = False,
    scope: DataScope | None = None,
):
    import re
    import numpy as np
    import pandas as pd

    from app_embudo.core.business_rules import (
        aplicar_exclusion_clientes,
        aplicar_exclusion_productos,
        obtener_reglas_activas,
    )
    from app_embudo.core.data_loader import cargar_periodo_en_memoria
    from app_embudo.core.response_cache import get_resp_cache, set_resp_cache
    from app_embudo.domains.embudo.service import filtrar_fecha
    from app_embudo.services.analytics_service import (
        aplicar_filtros_estructurales,
        mapa_unicos_rapido,
    )

    if isinstance(scope, DataScope):
        if scope.ubi_scope:
            ubi = scope.ubi_scope
        if scope.cod_asesor:
            asesor = scope.cod_asesor

    per_req = _normalizar_periodo_req(periodo)
    pack = cargar_periodo_en_memoria(per_req)
    if pack is None:
        raise HTTPException(status_code=404, detail="No hay tablas sincronizadas en cache_embudo_spring.db")

    valores_validos = {o["value"] for o in (pack.get("opciones_periodo") or [])}
    if per_req and valores_validos and per_req not in valores_validos:
        raise HTTPException(status_code=400, detail=f"Periodo no disponible: {periodo}")

    dia_f = str(dia or "").strip()
    ubi_f = str(ubi or "").strip()
    zona_f = str(zona or "").strip()
    estado_ase_f = str(estado_asesor or "").strip()
    linea_f = str(linea or "").strip()
    asesor_f = str(asesor or "").strip()
    usuario_f = str(usuario or "").strip().upper()
    usar_reglas = int(reglas or 0) == 1
    ver_costos = bool(getattr(scope, "ver_costos", False))

    def _norm_doc_key(v):
        s = str(v or "").strip()
        return re.sub(r"\.0$", "", s)

    def _construir_cotizaciones_agrupadas(df_cot_src, df_ped_rules, cots_arr_set):
        if df_cot_src.empty:
            return pd.DataFrame()
        _df_work = df_cot_src.copy()
        _costo_u = pd.to_numeric(_df_work.get("Costo_Ref_Unit_USD", 0), errors="coerce").fillna(0.0)
        _cant_c = pd.to_numeric(_df_work.get("Cantidad_Cotizada", 0), errors="coerce").fillna(0.0)
        _df_work["_Costo_Linea_USD"] = _costo_u * _cant_c

        agg_spec = dict(
            Mes=("Mes", "first"),
            NumeroDocumento_Cot=("NumeroDocumento_Cot", "first"),
            Fecha_Cotizacion=("Fecha_Cotizacion", "first"),
            Fecha_Vencimiento=("Fecha_Vencimiento", "first"),
            Estado_Cotizacion=("Estado_Cotizacion", "first"),
            Situacion_Cotizacion=("Situacion_Cotizacion", "first"),
            Cod_Asesor=("Cod_Asesor_Norm", "first"),
            Asesor=("Asesor_Cotizo", "first"),
            Zona=("Zona_Asesor", "first"),
            Ubi=("Ubi_Asesor", "first"),
            Estado_Asesor=("Estado_Asesor", "first"),
            Usuario_Creador=("Usuario_Creador", "first"),
            Cotizador_Nombre=("Cotizador_Nombre", "first"),
            Cliente=("Cliente_Nombre", "first"),
            Cliente_RUC=("Cliente_RUC", "first"),
            Moneda=("Moneda", "first"),
            Items=("Codigo_Repuesto", "count"),
            Cant_Total=("Cantidad_Cotizada", "sum"),
            Monto_Descuento_USD=("Monto_Descuento_Cot_USD", "sum"),
            Monto_Cot_USD=("Monto_Cotizado_Neto_USD", "sum"),
            Monto_Pedido_USD=("Monto_Pedido_USD", "sum"),
            Monto_Facturado_USD=("Monto_Facturado_USD", "sum"),
            Costo_Est_USD=("_Costo_Linea_USD", "sum"),
            Estatus=("Estatus_Embudo", "first"),
        )
        res_dc = _df_work.groupby("Nro_Cotizacion", as_index=False, sort=False).agg(**agg_spec)
        res_dc["Margen_Pct"] = np.where(
            res_dc["Monto_Cot_USD"] > 0,
            (res_dc["Monto_Cot_USD"] - res_dc["Costo_Est_USD"]) / res_dc["Monto_Cot_USD"],
            np.nan,
        )
        res_dc["Es_Arrastre"] = (
            res_dc["Nro_Cotizacion"].astype(str).isin(cots_arr_set) if cots_arr_set else False
        )

        _ped_por_cot = {}
        if not df_ped_rules.empty and "Nro_Cotizacion_Origen" in df_ped_rules.columns:
            _df_pb_act = df_ped_rules
            if "Estado_Pedido" in _df_pb_act.columns:
                _df_pb_act = _df_pb_act[
                    _df_pb_act["Estado_Pedido"].fillna("").astype(str).str.strip().str.upper() != "AN"
                ]
            if not _df_pb_act.empty:
                _col_cod_p = "Cod_Asesor_Norm" if "Cod_Asesor_Norm" in _df_pb_act.columns else "Cod_Asesor"
                _col_nom_p = "Asesor" if "Asesor" in _df_pb_act.columns else _col_cod_p
                _sub_pb = _df_pb_act[["Nro_Cotizacion_Origen", _col_cod_p, _col_nom_p]].dropna(
                    subset=["Nro_Cotizacion_Origen"]
                )
                for _nc, _cp, _np_ in _sub_pb.itertuples(index=False, name=None):
                    _k = _norm_doc_key(_nc)
                    _c = str(_cp or "").strip()
                    if _c.isdigit():
                        _c = _c.zfill(3)
                    _n = str(_np_ or "").strip()
                    if _k and _c:
                        _ped_por_cot.setdefault(_k, []).append((_c, _n))

        _es_reasig_list, _ase_fac_list = [], []
        for _nc_row, _ca_row in zip(res_dc["Nro_Cotizacion"], res_dc["Cod_Asesor"]):
            _k = _norm_doc_key(_nc_row)
            _c_cot = str(_ca_row or "").strip()
            if _c_cot.isdigit():
                _c_cot = _c_cot.zfill(3)
            _dests = []
            _vistos_d = set()
            for _cp, _np_ in _ped_por_cot.get(_k, []):
                if _cp and _cp != _c_cot and _cp not in _vistos_d:
                    _vistos_d.add(_cp)
                    _dests.append(_np_ or _cp)
            _es_reasig_list.append(bool(_dests))
            _ase_fac_list.append(", ".join(_dests))

        res_dc["Es_Reasignada"] = _es_reasig_list
        res_dc["Asesor_Facturo"] = _ase_fac_list
        res_dc["Nro_Pedido_Ref"] = res_dc["Nro_Cotizacion"].map(
            mapa_unicos_rapido(_df_work["Nro_Cotizacion"], _df_work["Nro_Pedido_Ref"], ", ", 4)
        )
        res_dc["Nro_Factura_Ref"] = res_dc["Nro_Cotizacion"].map(
            mapa_unicos_rapido(_df_work["Nro_Cotizacion"], _df_work["Nro_Factura_Ref"], ", ", 4)
        )
        res_dc["Codigos"] = res_dc["Nro_Cotizacion"].map(
            mapa_unicos_rapido(_df_work["Nro_Cotizacion"], _df_work["Codigo_Repuesto"], " ", 10)
        )
        return res_dc

    def _preparar_bases_reglas():
        _dfc = pack["df_cot"]
        _dfp = pack["df_ped"]
        if usar_reglas:
            reglas_cfg = obtener_reglas_activas()
            _dfc, _ = aplicar_exclusion_clientes(_dfc, reglas_cfg["clientes"])
            _dfp, _ = aplicar_exclusion_clientes(_dfp, reglas_cfg["clientes"])
            _dfc, _ = aplicar_exclusion_productos(_dfc, reglas_cfg["productos"])
            _dfp, _ = aplicar_exclusion_productos(_dfp, reglas_cfg["productos"])
            if not _dfp.empty:
                _pu = pd.to_numeric(_dfp.get("Precio_Pedido_Unit_USD", 0), errors="coerce").fillna(0.0)
                _cu = pd.to_numeric(_dfp.get("Costo_Ref_Unit_USD", 0), errors="coerce").fillna(0.0)
                _m_gift = (_pu >= 0.0) & (_pu < 0.25) & (_cu > 1.0)
                if _m_gift.any():
                    _dfp = _dfp[~_m_gift].copy()
                if not _dfp.empty and "Nro_Pedido" in _dfp.columns:
                    _mp = pd.to_numeric(_dfp.get("Monto_Pedido_Neto_USD", 0), errors="coerce").fillna(0.0)
                    _mv = pd.to_numeric(_dfp.get("Monto_Neto_Post_NC_USD", 0), errors="coerce").fillna(0.0)
                    _tp = _mp.groupby(_dfp["Nro_Pedido"]).transform("sum").abs()
                    _tv = _mv.groupby(_dfp["Nro_Pedido"]).transform("sum").abs()
                    _dfp = _dfp[(_tp >= 0.50) | (_tv >= 0.50)].copy()
        return _dfc, _dfp

    df_cot_base_src = None
    df_ped_base_src = None
    g_dc = pd.DataFrame()
    if not linea_f and len(dia_f) < 10:
        cache_k = ("cot_xlsx_base_v1", pack["periodo"], int(usar_reglas))
        g_base = get_resp_cache(cache_k)
        if g_base is None or incluir_fuentes_items:
            df_cot_base_src, df_ped_base_src = _preparar_bases_reglas()
            if g_base is None:
                g_base = _construir_cotizaciones_agrupadas(df_cot_base_src, df_ped_base_src, set())
                set_resp_cache(cache_k, g_base)
        if not g_base.empty:
            m = pd.Series(True, index=g_base.index)
            if len(dia_f) == 7:
                m &= g_base["Mes"].fillna("").astype(str) == dia_f
            if ubi_f:
                m &= g_base["Ubi"].fillna("").astype(str) == ubi_f
            if zona_f:
                m &= g_base["Zona"].fillna("").astype(str) == zona_f
            if estado_ase_f:
                m &= g_base["Estado_Asesor"].fillna("").astype(str) == estado_ase_f
            if asesor_f:
                af_cod = asesor_f.zfill(3) if asesor_f.isdigit() else asesor_f
                m &= (
                    (g_base["Asesor"].fillna("").astype(str) == asesor_f)
                    | (g_base["Cod_Asesor"].fillna("").astype(str) == af_cod)
                )
            if usuario_f:
                m &= g_base["Usuario_Creador"].fillna("").astype(str) == usuario_f
            g_dc = g_base.loc[m].copy()
    else:
        df_cot_base_src, df_ped_base_src = _preparar_bases_reglas()
        df_cot_scope = aplicar_filtros_estructurales(
            df_cot_base_src, ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor_Cotizo"
        )
        df_ped_scope = aplicar_filtros_estructurales(
            df_ped_base_src, ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor"
        )
        df_cot = filtrar_fecha(df_cot_scope, dia_f)
        df_ped = filtrar_fecha(df_ped_scope, dia_f)

        _cots_arr_set = set()
        _df_cot_visor = df_cot
        if len(dia_f) >= 10 and not df_ped.empty and "Nro_Cotizacion_Origen" in df_ped.columns:
            _cots_hoy_set = set(df_cot["Nro_Cotizacion"].dropna().astype(str)) if not df_cot.empty else set()
            _cots_ped_set = {
                s for s in df_ped["Nro_Cotizacion_Origen"].dropna().astype(str).str.strip() if s
            }
            _cots_arr_set = _cots_ped_set - _cots_hoy_set
            if _cots_arr_set and not df_cot_base_src.empty:
                _df_cot_arr = df_cot_base_src[df_cot_base_src["Nro_Cotizacion"].astype(str).isin(_cots_arr_set)]
                if not _df_cot_arr.empty:
                    _df_cot_visor = (
                        pd.concat([df_cot, _df_cot_arr], ignore_index=True)
                        if not df_cot.empty
                        else _df_cot_arr.copy()
                    )
        g_dc = _construir_cotizaciones_agrupadas(_df_cot_visor, df_ped_base_src, _cots_arr_set)
        df_cot_base_src = _df_cot_visor

    if not ver_costos and not g_dc.empty:
        drop_cols = [c for c in ("Costo_Est_USD", "Margen_Pct") if c in g_dc.columns]
        if drop_cols:
            g_dc = g_dc.drop(columns=drop_cols)

    conteos_chips = {
        "todas": 0, "vigentes": 0, "pedido": 0, "facturadas": 0,
        "vencidas": 0, "anuladas": 0, "reasignadas": 0, "arrastre": 0,
    }

    if not g_dc.empty:
        est_f = str(estatus or "").strip()
        if est_f:
            g_dc = g_dc[g_dc["Estatus"].fillna("").astype(str) == est_f]
        q_f = str(q or "").strip()
        if q_f and not g_dc.empty:
            cols_busq = [
                "Nro_Cotizacion", "NumeroDocumento_Cot", "Usuario_Creador", "Cotizador_Nombre",
                "Cliente", "Cliente_RUC", "Asesor", "Asesor_Facturo",
                "Nro_Pedido_Ref", "Nro_Factura_Ref", "Codigos",
            ]
            txt_comb = g_dc["Nro_Cotizacion"].fillna("").astype(str)
            for _cb in cols_busq[1:]:
                if _cb in g_dc.columns:
                    txt_comb = txt_comb + " " + g_dc[_cb].fillna("").astype(str)
            g_dc = g_dc[txt_comb.str.contains(q_f, case=False, na=False, regex=False)]

        if not g_dc.empty:
            _est_u = g_dc["Estatus"].fillna("").astype(str).str.upper()
            _erp_u = g_dc["Estado_Cotizacion"].fillna("").astype(str).str.upper()
            _m_anu = (_erp_u == "AN") | _est_u.str.contains("ANUL", regex=False)
            _m_fac = (~_m_anu) & (_est_u.str.contains("FACTUR", regex=False) | (pd.to_numeric(g_dc["Monto_Facturado_USD"], errors="coerce").fillna(0.0) > 0))
            _m_ped = (~_m_anu) & (~_m_fac) & (_est_u.str.contains("PEDIDO|APROB", regex=True) | (pd.to_numeric(g_dc["Monto_Pedido_USD"], errors="coerce").fillna(0.0) > 0))
            _m_vig = (~_m_anu) & _est_u.str.contains("VIGENTE|GESTION", regex=True)
            _m_ven = (~_m_anu) & _est_u.str.contains("VENCID|PERDID", regex=True)
            _m_rea = g_dc["Es_Reasignada"].fillna(False).astype(bool)
            _m_arr = g_dc["Es_Arrastre"].fillna(False).astype(bool)

            conteos_chips = {
                "todas": int(len(g_dc)),
                "vigentes": int(_m_vig.sum()),
                "pedido": int(_m_ped.sum()),
                "facturadas": int(_m_fac.sum()),
                "vencidas": int(_m_ven.sum()),
                "anuladas": int(_m_anu.sum()),
                "reasignadas": int(_m_rea.sum()),
                "arrastre": int(_m_arr.sum()),
            }

            grp_f = str(grupo_estatus or "").strip().lower()
            if grp_f == "vigentes":
                g_dc = g_dc[_m_vig]
            elif grp_f == "pedido":
                g_dc = g_dc[_m_ped]
            elif grp_f == "facturadas":
                g_dc = g_dc[_m_fac]
            elif grp_f == "vencidas":
                g_dc = g_dc[_m_ven]
            elif grp_f == "anuladas":
                g_dc = g_dc[_m_anu]
            elif grp_f == "reasignadas":
                g_dc = g_dc[_m_rea]
            elif grp_f == "arrastre":
                g_dc = g_dc[_m_arr]

            if int(solo_reasignadas or 0) == 1 and not g_dc.empty:
                g_dc = g_dc[g_dc["Es_Reasignada"].fillna(False).astype(bool)]

        if not g_dc.empty:
            ord_clean = str(orden or "fecha_desc").strip().lower()
            if ord_clean == "fecha_asc":
                g_dc = g_dc.sort_values("Fecha_Cotizacion", ascending=True)
            elif ord_clean == "monto_desc":
                g_dc = g_dc.sort_values(["Monto_Cot_USD", "Fecha_Cotizacion"], ascending=[False, False])
            elif ord_clean == "monto_asc":
                g_dc = g_dc.sort_values(["Monto_Cot_USD", "Fecha_Cotizacion"], ascending=[True, False])
            elif ord_clean == "items_desc":
                g_dc = g_dc.sort_values(["Items", "Monto_Cot_USD"], ascending=[False, False])
            else:
                g_dc = g_dc.sort_values("Fecha_Cotizacion", ascending=False)

    meta_filtros = {
        "dia": dia_f,
        "ubi": ubi_f,
        "zona": zona_f,
        "estado_asesor": estado_ase_f,
        "linea": linea_f,
        "asesor": asesor_f,
        "usuario": usuario_f,
        "usar_reglas": usar_reglas,
        "ver_costos": ver_costos,
    }
    if incluir_fuentes_items:
        meta_filtros["_df_cot_src"] = df_cot_base_src
        meta_filtros["_df_ped_src"] = df_ped_base_src
    return pack, g_dc, conteos_chips, meta_filtros


@router.get("/cotizaciones_listado")
def listar_cotizaciones_completo(
    periodo: str = "",
    dia: str = "",
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    linea: str = "",
    asesor: str = "",
    usuario: str = "",
    reglas: int = 1,
    grupo_estatus: str = "",
    estatus: str = "",
    q: str = "",
    solo_reasignadas: int = 0,
    orden: str = "fecha_desc",
    page: int = 1,
    page_size: int = 100,
    scope: DataScope = Depends(get_data_scope),
):
    from app_embudo.services.analytics_service import clean_records

    pack, g_dc, conteos_chips, meta_f = _consultar_cotizaciones_periodo(
        periodo=periodo,
        dia=dia,
        ubi=ubi,
        zona=zona,
        estado_asesor=estado_asesor,
        linea=linea,
        asesor=asesor,
        usuario=usuario,
        reglas=reglas,
        grupo_estatus=grupo_estatus,
        estatus=estatus,
        q=q,
        solo_reasignadas=solo_reasignadas,
        orden=orden,
        scope=scope,
    )

    page_i = max(1, int(page or 1))
    page_sz = min(250, max(20, int(page_size or 100)))
    total_filtrado = int(len(g_dc))
    total_pages = max(1, (total_filtrado + page_sz - 1) // page_sz) if total_filtrado > 0 else 1
    if page_i > total_pages:
        page_i = total_pages

    monto_cot_usd = float(g_dc["Monto_Cot_USD"].sum()) if total_filtrado else 0.0
    monto_ped_usd = float(g_dc["Monto_Pedido_USD"].sum()) if total_filtrado else 0.0
    monto_fac_usd = float(g_dc["Monto_Facturado_USD"].sum()) if total_filtrado else 0.0
    ticket_prom = (monto_cot_usd / total_filtrado) if total_filtrado else 0.0
    conv_usd = (monto_fac_usd / monto_cot_usd * 100.0) if monto_cot_usd > 0 else 0.0

    start = (page_i - 1) * page_sz
    end = start + page_sz
    df_page = g_dc.iloc[start:end].copy() if total_filtrado else g_dc

    return {
        "periodo": pack["periodo"],
        "ver_costos": meta_f["ver_costos"],
        "page": page_i,
        "page_size": page_sz,
        "total_filtrado": total_filtrado,
        "total_pages": total_pages,
        "conteos_chips": conteos_chips,
        "resumen_filtrado": {
            "total_docs": total_filtrado,
            "monto_cot_usd": round(monto_cot_usd, 2),
            "monto_ped_usd": round(monto_ped_usd, 2),
            "monto_fac_usd": round(monto_fac_usd, 2),
            "ticket_prom_usd": round(ticket_prom, 2),
            "conv_usd_pct": round(conv_usd, 1),
        },
        "items": clean_records(df_page),
    }


@router.get("/exportar_cotizaciones_xlsx")
def exportar_cotizaciones_xlsx(
    periodo: str = "",
    dia: str = "",
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    linea: str = "",
    asesor: str = "",
    usuario: str = "",
    reglas: int = 1,
    grupo_estatus: str = "",
    estatus: str = "",
    q: str = "",
    solo_reasignadas: int = 0,
    orden: str = "fecha_desc",
    scope: DataScope = Depends(get_data_scope),
):
    import io
    import re
    from datetime import datetime
    import numpy as np
    import pandas as pd
    import xlsxwriter
    from fastapi.responses import StreamingResponse

    if not scope.exportar:
        raise HTTPException(status_code=403, detail="Sin permiso para exportar reportes")

    pack, g_dc, _conteos, meta_f = _consultar_cotizaciones_periodo(
        periodo=periodo,
        dia=dia,
        ubi=ubi,
        zona=zona,
        estado_asesor=estado_asesor,
        linea=linea,
        asesor=asesor,
        usuario=usuario,
        reglas=reglas,
        grupo_estatus=grupo_estatus,
        estatus=estatus,
        q=q,
        solo_reasignadas=solo_reasignadas,
        orden=orden,
        incluir_fuentes_items=True,
        scope=scope,
    )

    dia_f = meta_f["dia"]
    ubi_f = meta_f["ubi"]
    zona_f = meta_f["zona"]
    estado_ase_f = meta_f["estado_asesor"]
    linea_f = meta_f["linea"]
    asesor_f = meta_f["asesor"]
    usuario_f = meta_f["usuario"]
    usar_reglas = meta_f["usar_reglas"]
    ver_costos = meta_f["ver_costos"]

    def _safe_str(v):
        if v is None or (isinstance(v, float) and np.isnan(v)):
            return ""
        s = str(v).strip()
        return "" if s in ("None", "nan", "NaT") else s

    periodo_out = pack["periodo"]
    filtros_desc = []
    if dia_f:
        filtros_desc.append(f"Fecha: {dia_f}")
    if ubi_f:
        filtros_desc.append(f"Ubi: {ubi_f}")
    if zona_f:
        filtros_desc.append(f"Zona: {zona_f}")
    if estado_ase_f:
        filtros_desc.append(f"Estado: {estado_ase_f}")
    if asesor_f:
        filtros_desc.append(f"Asesor: {asesor_f}")
    if usuario_f:
        filtros_desc.append(f"Cotizador: {usuario_f}")
    if linea_f:
        filtros_desc.append(f"Linea: {linea_f}")
    if str(grupo_estatus or "").strip():
        filtros_desc.append(f"Grupo: {str(grupo_estatus).strip()}")
    if estatus.strip():
        filtros_desc.append(f"Estatus: {estatus.strip()}")
    if int(solo_reasignadas or 0) == 1:
        filtros_desc.append("Solo Reasignadas")
    if q.strip():
        filtros_desc.append(f"Buscar: {q.strip()}")

    total_docs = int(len(g_dc))
    monto_tot_usd = float(g_dc["Monto_Cot_USD"].sum()) if total_docs else 0.0
    monto_ped_usd = float(g_dc["Monto_Pedido_USD"].sum()) if total_docs else 0.0
    monto_fac_usd = float(g_dc["Monto_Facturado_USD"].sum()) if total_docs else 0.0
    conv_usd_pct = (monto_fac_usd / monto_tot_usd * 100.0) if monto_tot_usd > 0 else 0.0

    meta_txt = (
        f"Periodo: {periodo_out}   •   Reglas Negocio: {'ON' if usar_reglas else 'OFF'}   •   "
        + (f"Filtros activos: {', '.join(filtros_desc)}   •   " if filtros_desc else "Vista completa del periodo   •   ")
        + f"Emitido: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    )
    kpi_txt = (
        f"RESUMEN EJECUTIVO   |   Cotizaciones: {total_docs:,}   |   "
        f"Total Cotizado: ${monto_tot_usd:,.2f}   |   Con Pedido: ${monto_ped_usd:,.2f}   |   "
        f"Facturado: ${monto_fac_usd:,.2f}   |   Conversion USD: {conv_usd_pct:.1f}%"
    )

    cols_def = [
        ("Nro Cotizacion", 15, "ctr"),
        ("Nro Documento", 16, "ctr"),
        ("Mes", 10, "ctr"),
        ("Fecha Cotizacion", 19, "ctr"),
        ("Fecha Vencimiento", 14, "ctr"),
        ("Estado ERP", 11, "ctr"),
        ("Situacion", 14, "ctr"),
        ("Estatus Embudo", 22, "ctr"),
        ("Cod Asesor", 11, "ctr"),
        ("Asesor", 24, "str"),
        ("Zona", 14, "str"),
        ("Ubi", 10, "ctr"),
        ("Usuario Creador", 16, "ctr"),
        ("Cotizador", 22, "str"),
        ("RUC / DNI", 14, "ctr"),
        ("Cliente", 34, "str"),
        ("Moneda", 9, "ctr"),
        ("Items", 9, "int"),
        ("Cant Total", 11, "int"),
        ("Descuento USD", 15, "usd"),
        ("Monto Cotizado USD", 18, "usd"),
        ("Monto Pedido USD", 17, "usd"),
        ("Monto Facturado USD", 19, "usd"),
    ]
    if ver_costos:
        cols_def.extend([
            ("Costo Est. USD", 16, "usd"),
            ("Margen Est. %", 14, "pct"),
        ])
    cols_def.extend([
        ("Reasignada", 12, "ctr"),
        ("Asesor Facturo", 24, "str"),
        ("Arrastre", 10, "ctr"),
        ("Pedidos Ref", 20, "str"),
        ("Facturas Ref", 22, "str"),
        ("Codigos Repuesto", 36, "str"),
    ])

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"constant_memory": True, "nan_inf_to_errors": True})
    fmts = _crear_formatos_corporativos(wb)
    col_fmt_map = {
        "str": fmts["col_txt"],
        "ctr": fmts["col_ctr"],
        "int": fmts["col_int"],
        "usd": fmts["col_usd"],
        "pct": fmts["col_pct"],
    }

    ws = wb.add_worksheet("Resumen_Cotizaciones")
    ws.set_tab_color("#074F69")
    ws.hide_gridlines(0)
    ws.set_landscape()
    ws.fit_to_pages(1, 0)
    ws.repeat_rows(0, 3)
    n_cols = len(cols_def)
    _escribir_cabecera_ejecutiva(ws, n_cols, f"Vista 1: Resumen de Cotizaciones y Estatus ({periodo_out})", meta_txt, kpi_txt, fmts)

    for ci, (cname, cwidth, ctype) in enumerate(cols_def):
        ws.set_column(ci, ci, cwidth, col_fmt_map[ctype])
        h_fmt = fmts["hdr_right"] if ctype in ("int", "usd", "pct") else (fmts["hdr_center"] if ctype == "ctr" else fmts["hdr_left"])
        ws.write(3, ci, cname, h_fmt)
    ws.set_row(3, 25)

    row_idx = 4
    if total_docs > 0:
        col_keys = [
            "Nro_Cotizacion", "NumeroDocumento_Cot", "Mes", "Fecha_Cotizacion", "Fecha_Vencimiento",
            "Estado_Cotizacion", "Situacion_Cotizacion", "Estatus", "Cod_Asesor", "Asesor",
            "Zona", "Ubi", "Usuario_Creador", "Cotizador_Nombre", "Cliente_RUC", "Cliente",
            "Moneda", "Items", "Cant_Total", "Monto_Descuento_USD", "Monto_Cot_USD",
            "Monto_Pedido_USD", "Monto_Facturado_USD",
        ]
        if ver_costos:
            col_keys.extend(["Costo_Est_USD", "Margen_Pct"])
        col_keys.extend([
            "Es_Reasignada", "Asesor_Facturo", "Es_Arrastre",
            "Nro_Pedido_Ref", "Nro_Factura_Ref", "Codigos",
        ])

        _out_df = pd.DataFrame(index=g_dc.index)
        for ci, col_k in enumerate(col_keys):
            ctype = cols_def[ci][2]
            if col_k in ("Es_Reasignada", "Es_Arrastre"):
                _out_df[col_k] = np.where(g_dc[col_k].fillna(False).astype(bool), "SI", "NO")
            elif ctype == "int":
                _out_df[col_k] = pd.to_numeric(g_dc[col_k], errors="coerce").fillna(0).round(0).astype(int)
            elif ctype == "usd":
                _out_df[col_k] = pd.to_numeric(g_dc[col_k], errors="coerce").fillna(0.0).round(2)
            elif ctype == "pct":
                _s_pct = pd.to_numeric(g_dc[col_k], errors="coerce")
                _out_df[col_k] = _s_pct.astype(object).where(_s_pct.notna(), None)
            else:
                _out_df[col_k] = g_dc[col_k].fillna("").astype(str).replace({"None": "", "nan": "", "NaT": ""})

        for r_off, rec in enumerate(_out_df[col_keys].itertuples(index=False, name=None)):
            ws.write_row(4 + r_off, 0, rec)
        row_idx = 4 + total_docs
    else:
        ws.write(4, 0, "Sin cotizaciones para los filtros seleccionados.", fmts["txt"])
        row_idx = 5

    ws.freeze_panes(4, 0)
    ws.autofilter(3, 0, max(3, row_idx - 1), n_cols - 1)

    # Hoja 2: Vista Detalle de Items y Conciliacion (Cotizado vs Pedido/Facturado/No Vendido/Agregado)
    df_items_conc = pd.DataFrame()
    if total_docs > 0 and meta_f.get("_df_cot_src") is not None:
        cots_set_xlsx = set(g_dc["Nro_Cotizacion"].dropna().astype(str).str.strip())
        df_cot_sub = meta_f["_df_cot_src"][
            meta_f["_df_cot_src"]["Nro_Cotizacion"].astype(str).str.strip().isin(cots_set_xlsx)
        ]
        df_items_conc = _conciliar_items_cotizaciones(
            df_cot_sub,
            meta_f.get("_df_ped_src"),
            g_dc_meta=g_dc,
            ver_costos=ver_costos,
        )

    ws_det = wb.add_worksheet("Detalle_Items_Cotizados")
    ws_det.set_tab_color("#0D9488")
    ws_det.hide_gridlines(0)
    ws_det.set_landscape()
    ws_det.fit_to_pages(1, 0)
    ws_det.repeat_rows(0, 3)

    det_cols = [
        ("Nro Cotizacion", 15, "ctr"),
        ("Fecha Cotizacion", 18, "ctr"),
        ("Estatus Cotizacion", 21, "ctr"),
        ("Asesor", 23, "str"),
        ("Sede", 13, "str"),
        ("Zona", 10, "ctr"),
        ("Cotizador", 20, "str"),
        ("RUC / DNI", 14, "ctr"),
        ("Cliente", 34, "str"),
        ("Item #", 8, "int"),
        ("Origen Item", 22, "ctr"),
        ("Resultado Item", 23, "ctr"),
        ("Codigo Repuesto", 18, "ctr"),
        ("Descripcion Repuesto", 38, "str"),
        ("Marca", 14, "str"),
        ("Linea", 16, "str"),
        ("Almacen", 11, "ctr"),
        ("Cant. Cotizada", 13, "int"),
        ("P. Unit. Cotizado USD", 18, "usd"),
        ("Monto Cotizado USD", 18, "usd"),
        ("Cant. Pedida", 12, "int"),
        ("Monto Pedido USD", 17, "usd"),
        ("Cant. Facturada", 14, "int"),
        ("P. Unit. Facturado USD", 19, "usd"),
        ("Facturado Bruto USD", 18, "usd"),
        ("Cant. NC", 10, "int"),
        ("Notas Credito USD", 17, "usd"),
        ("Cant. Vendida Neta", 16, "int"),
        ("Facturado Neto USD", 18, "usd"),
        ("Cant. No Vendida", 15, "int"),
        ("Monto No Vendido USD", 19, "usd"),
        ("Diferencia vs Cot. USD", 19, "usd"),
    ]
    if ver_costos:
        det_cols.extend([
            ("Costo Unit. USD", 15, "usd"),
            ("Margen %", 12, "pct"),
        ])
    det_cols.extend([
        ("Pedido Ref", 18, "ctr"),
        ("Factura Ref", 20, "ctr"),
        ("NC Ref", 16, "ctr"),
    ])

    n_items_tot = int(len(df_items_conc))
    if n_items_tot > 0:
        _cnt_vend = int((df_items_conc["Resultado_Item"] == "VENDIDO TOTAL").sum())
        _cnt_parc = int((df_items_conc["Resultado_Item"] == "FACTURADO PARCIAL").sum())
        _cnt_quit = int((df_items_conc["Resultado_Item"] == "QUITADO / NO VENDIDO").sum())
        _cnt_agre = int(df_items_conc["Origen_Item"].astype(str).str.startswith("AGREGADO").sum())
        _usd_novend = float(df_items_conc["Monto_No_Vendido_USD"].sum())
        _usd_neto_it = float(df_items_conc["Monto_Facturado_Neto_USD"].sum())
        kpi_det_txt = (
            f"CONCILIACION DE ITEMS   |   Lineas: {n_items_tot:,}   |   "
            f"Vendidos 100%: {_cnt_vend:,}   |   Fact. Parcial: {_cnt_parc:,}   |   "
            f"Quitados en Pedido/Fact.: {_cnt_quit:,}   |   Agregados en Pedido/Fact.: {_cnt_agre:,}   |   "
            f"Facturado Neto: ${_usd_neto_it:,.2f}   |   No Vendido USD: ${_usd_novend:,.2f}"
        )
    else:
        kpi_det_txt = kpi_txt

    _escribir_cabecera_ejecutiva(
        ws_det,
        len(det_cols),
        f"Vista 2: Detalle de Items por Cotizacion — Cotizado vs Vendido / No Vendido / Agregado ({periodo_out})",
        meta_txt,
        kpi_det_txt,
        fmts,
    )
    for ci, (cname, cwidth, ctype) in enumerate(det_cols):
        ws_det.set_column(ci, ci, cwidth, col_fmt_map[ctype])
        h_fmt = fmts["hdr_right"] if ctype in ("int", "usd", "pct") else (fmts["hdr_center"] if ctype == "ctr" else fmts["hdr_left"])
        ws_det.write(3, ci, cname, h_fmt)
    ws_det.set_row(3, 25)

    r_det = 4
    if n_items_tot > 0:
        det_keys = [
            "Nro_Cotizacion", "Fecha_Cotizacion", "Estatus_Cotizacion",
            "Asesor", "Zona", "Ubi", "Cotizador", "Cliente_RUC", "Cliente",
            "Item_Nro", "Origen_Item", "Resultado_Item",
            "Codigo_Repuesto", "Descripcion_Repuesto", "Marca", "Linea", "Almacen",
            "Cant_Cotizada", "Precio_Unit_Cot_USD", "Monto_Cotizado_USD",
            "Cant_Pedida", "Monto_Pedido_USD",
            "Cant_Facturada", "Precio_Unit_Fact_USD", "Monto_Facturado_Bruto_USD",
            "Cant_NC", "Monto_NC_USD",
            "Cant_Vendida_Neta", "Monto_Facturado_Neto_USD",
            "Cant_No_Vendida", "Monto_No_Vendido_USD", "Diferencia_Neto_vs_Cot_USD",
        ]
        if ver_costos:
            det_keys.extend(["Costo_Unit_USD", "Margen_Cot_Pct"])
        det_keys.extend(["Nro_Pedido_Ref", "Nro_Factura_Ref", "Nro_NC_Ref"])

        _det_out = pd.DataFrame(index=df_items_conc.index)
        for ci, col_k in enumerate(det_keys):
            ctype = det_cols[ci][2]
            if ctype == "int":
                _s_num = pd.to_numeric(df_items_conc[col_k], errors="coerce").fillna(0.0)
                if (_s_num % 1 != 0).any():
                    _det_out[col_k] = _s_num.round(2)
                else:
                    _det_out[col_k] = _s_num.round(0).astype(int)
            elif ctype == "usd":
                _det_out[col_k] = pd.to_numeric(df_items_conc[col_k], errors="coerce").fillna(0.0).round(2)
            elif ctype == "pct":
                _s_pct = pd.to_numeric(df_items_conc[col_k], errors="coerce")
                _det_out[col_k] = _s_pct.astype(object).where(_s_pct.notna(), None)
            else:
                _det_out[col_k] = df_items_conc[col_k].fillna("").astype(str).replace({"None": "", "nan": "", "NaT": ""})

        # Formato semantico para la columna Resultado_Item (indice 11)
        res_col_idx = 11
        for r_off, rec in enumerate(_det_out[det_keys].itertuples(index=False, name=None)):
            ws_det.write_row(4 + r_off, 0, rec)
            res_up = str(rec[res_col_idx] or "").upper()
            if res_up in _STATUS_POSITIVE:
                ws_det.write(4 + r_off, res_col_idx, rec[res_col_idx], fmts["st_pos"])
            elif res_up in _STATUS_WARN:
                ws_det.write(4 + r_off, res_col_idx, rec[res_col_idx], fmts["st_warn"])
            elif res_up in _STATUS_CRIT:
                ws_det.write(4 + r_off, res_col_idx, rec[res_col_idx], fmts["st_crit"])
            elif res_up in _STATUS_INFO:
                ws_det.write(4 + r_off, res_col_idx, rec[res_col_idx], fmts["st_info"])
        r_det = 4 + n_items_tot
    else:
        ws_det.write(4, 0, "Sin detalle de items para los filtros seleccionados.", fmts["txt"])
        r_det = 5

    ws_det.freeze_panes(4, 0)
    ws_det.autofilter(3, 0, max(3, r_det - 1), len(det_cols) - 1)

    # Hoja 3: Resumen Mensual cronologico
    ws_res = wb.add_worksheet("Resumen_Mensual")
    ws_res.set_tab_color("#059669")
    ws_res.hide_gridlines(0)
    ws_res.set_landscape()
    ws_res.fit_to_pages(1, 0)
    ws_res.repeat_rows(0, 3)
    res_cols = [
        ("Mes", 12, "ctr"),
        ("Total Docs", 13, "int"),
        ("Activas (Sin Anular)", 20, "int"),
        ("Con Pedido", 14, "int"),
        ("Facturadas", 14, "int"),
        ("Vigentes en Gestion", 20, "int"),
        ("Monto Cotizado USD", 20, "usd"),
        ("Monto Pedido USD", 19, "usd"),
        ("Monto Facturado USD", 20, "usd"),
        ("% Conversion USD", 18, "pct"),
    ]
    _escribir_cabecera_ejecutiva(ws_res, len(res_cols), f"Resumen Mensual de Cotizaciones ({periodo_out})", meta_txt, kpi_txt, fmts)
    for ci, (cname, cwidth, ctype) in enumerate(res_cols):
        ws_res.set_column(ci, ci, cwidth)
        h_fmt = fmts["hdr_right"] if ctype in ("int", "usd", "pct") else fmts["hdr_center"]
        ws_res.write(3, ci, cname, h_fmt)
    ws_res.set_row(3, 25)

    r_res = 4
    if total_docs > 0:
        _g_m = g_dc.copy()
        _g_m["_mes_k"] = _g_m["Mes"].fillna("").astype(str).str.slice(0, 7)
        _es_an = _g_m["Estado_Cotizacion"].fillna("").astype(str).str.upper() == "AN"
        _g_m["_act"] = (~_es_an).astype(int)
        _est_u = _g_m["Estatus"].fillna("").astype(str).str.upper()
        _g_m["_con_ped"] = ((~_es_an) & ((_g_m["Monto_Pedido_USD"] > 0) | _est_u.str.contains("PEDIDO|FACTUR"))).astype(int)
        _g_m["_fac"] = ((~_es_an) & ((_g_m["Monto_Facturado_USD"] > 0) | _est_u.str.contains("FACTUR"))).astype(int)
        _g_m["_vig"] = ((~_es_an) & (_est_u == "VIGENTE_EN_GESTION")).astype(int)
        _g_m["_m_cot_act"] = np.where(~_es_an, _g_m["Monto_Cot_USD"], 0.0)
        _g_m["_m_ped_act"] = np.where(~_es_an, _g_m["Monto_Pedido_USD"], 0.0)
        _g_m["_m_fac_act"] = np.where(~_es_an, _g_m["Monto_Facturado_USD"], 0.0)

        grp_mes = (
            _g_m.groupby("_mes_k", as_index=False)
            .agg(
                tot_docs=("Nro_Cotizacion", "count"),
                activas=("_act", "sum"),
                con_ped=("_con_ped", "sum"),
                facturadas=("_fac", "sum"),
                vigentes=("_vig", "sum"),
                m_cot=("_m_cot_act", "sum"),
                m_ped=("_m_ped_act", "sum"),
                m_fac=("_m_fac_act", "sum"),
            )
            .sort_values("_mes_k", ascending=True)
        )

        tot_acc = [0, 0, 0, 0, 0, 0.0, 0.0, 0.0]
        for row_m in grp_mes.itertuples(index=False, name=None):
            mes_lbl, td, act_c, cp_c, fac_c, vig_c, mc, mp, mf = row_m
            conv = (mf / mc) if mc > 0 else 0.0
            z = ((r_res - 4) % 2 == 1)
            ws_res.set_row(r_res, 19)
            ws_res.write(r_res, 0, _safe_str(mes_lbl) or "N/D", fmts["ctr_z"] if z else fmts["ctr"])
            ws_res.write(r_res, 1, int(td), fmts["int_z"] if z else fmts["int"])
            ws_res.write(r_res, 2, int(act_c), fmts["int_z"] if z else fmts["int"])
            ws_res.write(r_res, 3, int(cp_c), fmts["int_z"] if z else fmts["int"])
            ws_res.write(r_res, 4, int(fac_c), fmts["int_z"] if z else fmts["int"])
            ws_res.write(r_res, 5, int(vig_c), fmts["int_z"] if z else fmts["int"])
            ws_res.write(r_res, 6, round(float(mc), 2), fmts["usd_z"] if z else fmts["usd"])
            ws_res.write(r_res, 7, round(float(mp), 2), fmts["usd_z"] if z else fmts["usd"])
            ws_res.write(r_res, 8, round(float(mf), 2), fmts["usd_z"] if z else fmts["usd"])
            ws_res.write(r_res, 9, float(conv), fmts["pct_z"] if z else fmts["pct"])
            tot_acc[0] += int(td)
            tot_acc[1] += int(act_c)
            tot_acc[2] += int(cp_c)
            tot_acc[3] += int(fac_c)
            tot_acc[4] += int(vig_c)
            tot_acc[5] += float(mc)
            tot_acc[6] += float(mp)
            tot_acc[7] += float(mf)
            r_res += 1

        conv_tot = (tot_acc[7] / tot_acc[5]) if tot_acc[5] > 0 else 0.0
        ws_res.set_row(r_res, 22)
        ws_res.write(r_res, 0, "TOTAL GENERAL", fmts["tot_txt"])
        ws_res.write(r_res, 1, tot_acc[0], fmts["tot_int"])
        ws_res.write(r_res, 2, tot_acc[1], fmts["tot_int"])
        ws_res.write(r_res, 3, tot_acc[2], fmts["tot_int"])
        ws_res.write(r_res, 4, tot_acc[3], fmts["tot_int"])
        ws_res.write(r_res, 5, tot_acc[4], fmts["tot_int"])
        ws_res.write(r_res, 6, round(tot_acc[5], 2), fmts["tot_usd"])
        ws_res.write(r_res, 7, round(tot_acc[6], 2), fmts["tot_usd"])
        ws_res.write(r_res, 8, round(tot_acc[7], 2), fmts["tot_usd"])
        ws_res.write(r_res, 9, float(conv_tot), fmts["tot_pct"])
        r_res += 1
    else:
        ws_res.write(4, 0, "Sin datos", fmts["txt"])
        r_res = 5

    ws_res.freeze_panes(4, 0)
    ws_res.autofilter(3, 0, max(3, r_res - 2 if total_docs > 0 else 4), len(res_cols) - 1)

    wb.close()
    buf.seek(0)
    per_clean_fn = re.sub(r"[^A-Za-z0-9_-]+", "_", str(periodo_out or "actual")).strip("_") or "actual"
    fname = f"Cotizaciones_{per_clean_fn}_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.get("/exportar_pedidos_xlsx")
def exportar_pedidos_xlsx(
    periodo: str = "",
    dia: str = "",
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    linea: str = "",
    asesor: str = "",
    usuario: str = "",
    reglas: int = 1,
    estatus: str = "",
    q: str = "",
    orden: str = "fecha_desc",
    scope: DataScope = Depends(get_data_scope),
):
    import io
    import re
    from datetime import datetime
    import numpy as np
    import pandas as pd
    import xlsxwriter
    from fastapi.responses import StreamingResponse

    from app_embudo.core.business_rules import (
        aplicar_exclusion_clientes,
        aplicar_exclusion_productos,
        obtener_reglas_activas,
    )
    from app_embudo.core.data_loader import cargar_periodo_en_memoria
    from app_embudo.core.response_cache import get_resp_cache, set_resp_cache
    from app_embudo.domains.embudo.service import filtrar_fecha
    from app_embudo.services.analytics_service import (
        aplicar_filtros_estructurales,
        mapa_unicos_rapido,
    )

    if not scope.exportar:
        raise HTTPException(status_code=403, detail="Sin permiso para exportar reportes")

    if isinstance(scope, DataScope):
        if scope.ubi_scope:
            ubi = scope.ubi_scope
        if scope.cod_asesor:
            asesor = scope.cod_asesor

    per_req = _normalizar_periodo_req(periodo)
    pack = cargar_periodo_en_memoria(per_req)
    if pack is None:
        raise HTTPException(status_code=404, detail="No hay tablas sincronizadas en cache_embudo_spring.db")

    valores_validos = {o["value"] for o in (pack.get("opciones_periodo") or [])}
    if per_req and valores_validos and per_req not in valores_validos:
        raise HTTPException(status_code=400, detail=f"Periodo no disponible: {periodo}")

    dia_f = str(dia or "").strip()
    ubi_f = str(ubi or "").strip()
    zona_f = str(zona or "").strip()
    estado_ase_f = str(estado_asesor or "").strip()
    linea_f = str(linea or "").strip()
    asesor_f = str(asesor or "").strip()
    usuario_f = str(usuario or "").strip().upper()
    usar_reglas = int(reglas or 0) == 1
    ver_costos = bool(getattr(scope, "ver_costos", False))

    def _preparar_pedidos_reglas():
        _dfp = pack["df_ped"]
        if usar_reglas and not _dfp.empty:
            reglas_cfg = obtener_reglas_activas()
            _dfp, _ = aplicar_exclusion_clientes(_dfp, reglas_cfg["clientes"])
            _dfp, _ = aplicar_exclusion_productos(_dfp, reglas_cfg["productos"])
            if not _dfp.empty:
                _pu = pd.to_numeric(_dfp.get("Precio_Pedido_Unit_USD", 0), errors="coerce").fillna(0.0)
                _cu = pd.to_numeric(_dfp.get("Costo_Ref_Unit_USD", 0), errors="coerce").fillna(0.0)
                _m_gift = (_pu >= 0.0) & (_pu < 0.25) & (_cu > 1.0)
                if _m_gift.any():
                    _dfp = _dfp[~_m_gift].copy()
                if not _dfp.empty and "Nro_Pedido" in _dfp.columns:
                    _mp = pd.to_numeric(_dfp.get("Monto_Pedido_Neto_USD", 0), errors="coerce").fillna(0.0)
                    _mv = pd.to_numeric(_dfp.get("Monto_Neto_Post_NC_USD", 0), errors="coerce").fillna(0.0)
                    _tp = _mp.groupby(_dfp["Nro_Pedido"]).transform("sum").abs()
                    _tv = _mv.groupby(_dfp["Nro_Pedido"]).transform("sum").abs()
                    _dfp = _dfp[(_tp >= 0.50) | (_tv >= 0.50)].copy()
        return _dfp

    def _agrupar_pedidos(df_src):
        if df_src.empty:
            return pd.DataFrame()
        _w = df_src.copy()
        cant_fac = pd.to_numeric(_w.get("Cantidad_Facturada_Real", 0), errors="coerce").fillna(0.0)
        cant_nc = pd.to_numeric(_w.get("Cantidad_NC_Real", 0), errors="coerce").fillna(0.0).abs()
        costo_u = pd.to_numeric(_w.get("Costo_Ref_Unit_USD", 0), errors="coerce").fillna(0.0)
        _w["_Costo_Neto_USD"] = (cant_fac - cant_nc).clip(lower=0.0) * costo_u

        res_p = _w.groupby("Nro_Pedido", as_index=False, sort=False).agg(
            NumeroDocumento_Ped=("NumeroDocumento_Ped", "first"),
            Mes=("Mes", "first"),
            Fecha_Pedido=("Fecha_Pedido", "first"),
            Estado_Pedido=("Estado_Pedido", "first"),
            Origen_Pedido=("Origen_Pedido", "first"),
            Nro_Cot_Origen=("Nro_Cotizacion_Origen", "first"),
            Estatus=("Estatus_Pedido_Embudo", "first"),
            Cod_Asesor=("Cod_Asesor_Norm", "first"),
            Asesor=("Asesor", "first"),
            Zona=("Zona_Asesor", "first"),
            Ubi=("Ubi_Asesor", "first"),
            Estado_Asesor=("Estado_Asesor", "first"),
            Usuario_Creador=("Usuario_Creador", "first"),
            Cotizador_Nombre=("Cotizador_Nombre", "first"),
            Cliente_RUC=("Cliente_RUC", "first"),
            Cliente=("Cliente_Nombre", "first"),
            Items=("Codigo_Repuesto", "count"),
            Cant_Pedida=("Cantidad_Pedida", "sum"),
            Cant_Facturada=("Cantidad_Facturada_Real", "sum"),
            Cant_Pendiente=("Cantidad_Por_Atender", "sum"),
            Monto_Pedido_USD=("Monto_Pedido_Neto_USD", "sum"),
            Monto_Facturado_USD=("Monto_Facturado_Pedido_USD", "sum"),
            Monto_NC_USD=("Monto_NC_USD", "sum"),
            Neto_Post_NC_USD=("Monto_Neto_Efectivo_USD", "sum"),
            Costo_Neto_USD=("_Costo_Neto_USD", "sum"),
        )
        res_p["Margen_Neto_Pct"] = np.where(
            res_p["Neto_Post_NC_USD"] > 0,
            (res_p["Neto_Post_NC_USD"] - res_p["Costo_Neto_USD"]) / res_p["Neto_Post_NC_USD"],
            np.nan,
        )
        res_p["Nro_Factura_Ref"] = res_p["Nro_Pedido"].map(
            mapa_unicos_rapido(_w["Nro_Pedido"], _w["Nro_Factura_Ref"], ", ", 4)
        )
        res_p["Nro_NC_Ref"] = res_p["Nro_Pedido"].map(
            mapa_unicos_rapido(_w["Nro_Pedido"], _w["Nro_NC_Ref"], ", ", 4)
        )
        res_p["Codigos"] = res_p["Nro_Pedido"].map(
            mapa_unicos_rapido(_w["Nro_Pedido"], _w["Codigo_Repuesto"], " ", 10)
        )
        return res_p

    g_dp = pd.DataFrame()
    if not linea_f and len(dia_f) < 10:
        cache_k = ("ped_xlsx_base_v1", pack["periodo"], int(usar_reglas))
        g_base = get_resp_cache(cache_k)
        if g_base is None:
            g_base = _agrupar_pedidos(_preparar_pedidos_reglas())
            set_resp_cache(cache_k, g_base)
        if not g_base.empty:
            m = pd.Series(True, index=g_base.index)
            if len(dia_f) == 7:
                m &= g_base["Mes"].fillna("").astype(str) == dia_f
            if ubi_f:
                m &= g_base["Ubi"].fillna("").astype(str) == ubi_f
            if zona_f:
                m &= g_base["Zona"].fillna("").astype(str) == zona_f
            if estado_ase_f:
                m &= g_base["Estado_Asesor"].fillna("").astype(str) == estado_ase_f
            if asesor_f:
                af_cod = asesor_f.zfill(3) if asesor_f.isdigit() else asesor_f
                m &= (
                    (g_base["Asesor"].fillna("").astype(str) == asesor_f)
                    | (g_base["Cod_Asesor"].fillna("").astype(str) == af_cod)
                )
            if usuario_f:
                m &= g_base["Usuario_Creador"].fillna("").astype(str) == usuario_f
            g_dp = g_base.loc[m].copy()
    else:
        df_ped_rules = _preparar_pedidos_reglas()
        df_ped_scope = aplicar_filtros_estructurales(
            df_ped_rules, ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor"
        )
        g_dp = _agrupar_pedidos(filtrar_fecha(df_ped_scope, dia_f))

    if not ver_costos and not g_dp.empty:
        drop_cols = [c for c in ("Costo_Neto_USD", "Margen_Neto_Pct") if c in g_dp.columns]
        if drop_cols:
            g_dp = g_dp.drop(columns=drop_cols)

    if not g_dp.empty:
        est_f = str(estatus or "").strip()
        if est_f:
            g_dp = g_dp[g_dp["Estatus"].fillna("").astype(str) == est_f]
        q_f = str(q or "").strip()
        if q_f and not g_dp.empty:
            cols_busq = ["Nro_Pedido", "Nro_Cot_Origen", "Usuario_Creador", "Cotizador_Nombre", "Cliente", "Cliente_RUC", "Asesor", "Zona", "Codigos"]
            txt_comb = g_dp["Nro_Pedido"].fillna("").astype(str)
            for _cb in cols_busq[1:]:
                txt_comb = txt_comb + " " + g_dp[_cb].fillna("").astype(str)
            g_dp = g_dp[txt_comb.str.contains(q_f, case=False, na=False, regex=False)]
        if not g_dp.empty:
            ord_clean = str(orden or "fecha_desc").strip().lower()
            if ord_clean == "monto_desc":
                g_dp = g_dp.sort_values(["Neto_Post_NC_USD", "Fecha_Pedido"], ascending=[False, False])
            elif ord_clean == "monto_asc":
                g_dp = g_dp.sort_values(["Neto_Post_NC_USD", "Fecha_Pedido"], ascending=[True, False])
            else:
                g_dp = g_dp.sort_values("Fecha_Pedido", ascending=False)

    periodo_out = pack["periodo"]
    filtros_desc = []
    if dia_f:
        filtros_desc.append(f"Fecha: {dia_f}")
    if ubi_f:
        filtros_desc.append(f"Ubi: {ubi_f}")
    if zona_f:
        filtros_desc.append(f"Zona: {zona_f}")
    if estado_ase_f:
        filtros_desc.append(f"Estado: {estado_ase_f}")
    if asesor_f:
        filtros_desc.append(f"Asesor: {asesor_f}")
    if usuario_f:
        filtros_desc.append(f"Cotizador: {usuario_f}")
    if linea_f:
        filtros_desc.append(f"Linea: {linea_f}")
    if estatus.strip():
        filtros_desc.append(f"Estatus: {estatus.strip()}")
    if q.strip():
        filtros_desc.append(f"Buscar: {q.strip()}")

    total_docs = int(len(g_dp))
    m_ped_tot = float(g_dp["Monto_Pedido_USD"].sum()) if total_docs else 0.0
    m_fac_tot = float(g_dp["Monto_Facturado_USD"].sum()) if total_docs else 0.0
    m_nc_tot = float(g_dp["Monto_NC_USD"].sum()) if total_docs else 0.0
    m_neto_tot = float(g_dp["Neto_Post_NC_USD"].sum()) if total_docs else 0.0

    meta_txt = (
        f"Periodo: {periodo_out}   •   Reglas Negocio: {'ON' if usar_reglas else 'OFF'}   •   "
        + (f"Filtros activos: {', '.join(filtros_desc)}   •   " if filtros_desc else "Vista completa del periodo   •   ")
        + f"Emitido: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    )
    kpi_txt = (
        f"RESUMEN EJECUTIVO   |   Pedidos: {total_docs:,}   |   Monto Pedido: ${m_ped_tot:,.2f}   |   "
        f"Facturado Bruto: ${m_fac_tot:,.2f}   |   Notas Credito: ${m_nc_tot:,.2f}   |   Neto Post-NC: ${m_neto_tot:,.2f}"
    )

    cols_def = [
        ("Nro Pedido", 15, "ctr"),
        ("Nro Documento", 16, "ctr"),
        ("Mes", 10, "ctr"),
        ("Fecha Pedido", 19, "ctr"),
        ("Origen", 13, "ctr"),
        ("Cotizacion Origen", 16, "ctr"),
        ("Estado ERP", 11, "ctr"),
        ("Estatus Embudo", 22, "ctr"),
        ("Cod Asesor", 11, "ctr"),
        ("Asesor", 24, "str"),
        ("Zona", 14, "str"),
        ("Ubi", 10, "ctr"),
        ("Usuario Creador", 16, "ctr"),
        ("Cotizador", 22, "str"),
        ("RUC / DNI", 14, "ctr"),
        ("Cliente", 34, "str"),
        ("Items", 9, "int"),
        ("Cant Pedida", 12, "int"),
        ("Cant Facturada", 14, "int"),
        ("Cant Pendiente", 14, "int"),
        ("Monto Pedido USD", 18, "usd"),
        ("Facturado Bruto USD", 19, "usd"),
        ("Notas Credito USD", 18, "usd"),
        ("Neto Post-NC USD", 18, "usd"),
    ]
    if ver_costos:
        cols_def.extend([
            ("Costo Neto USD", 16, "usd"),
            ("Margen Neto %", 14, "pct"),
        ])
    cols_def.extend([
        ("Facturas Ref", 22, "str"),
        ("NC Ref", 18, "str"),
        ("Codigos Repuesto", 36, "str"),
    ])

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"constant_memory": True, "nan_inf_to_errors": True})
    fmts = _crear_formatos_corporativos(wb)
    col_fmt_map = {
        "str": fmts["col_txt"],
        "ctr": fmts["col_ctr"],
        "int": fmts["col_int"],
        "usd": fmts["col_usd"],
        "pct": fmts["col_pct"],
    }

    ws = wb.add_worksheet("Pedidos")
    ws.set_tab_color("#074F69")
    ws.hide_gridlines(0)
    ws.set_landscape()
    ws.fit_to_pages(1, 0)
    ws.repeat_rows(0, 3)
    n_cols = len(cols_def)
    _escribir_cabecera_ejecutiva(ws, n_cols, f"Reporte Completo de Pedidos ({periodo_out})", meta_txt, kpi_txt, fmts)

    for ci, (cname, cwidth, ctype) in enumerate(cols_def):
        ws.set_column(ci, ci, cwidth, col_fmt_map[ctype])
        h_fmt = fmts["hdr_right"] if ctype in ("int", "usd", "pct") else (fmts["hdr_center"] if ctype == "ctr" else fmts["hdr_left"])
        ws.write(3, ci, cname, h_fmt)
    ws.set_row(3, 25)

    row_idx = 4
    if total_docs > 0:
        col_keys = [
            "Nro_Pedido", "NumeroDocumento_Ped", "Mes", "Fecha_Pedido", "Origen_Pedido",
            "Nro_Cot_Origen", "Estado_Pedido", "Estatus", "Cod_Asesor", "Asesor",
            "Zona", "Ubi", "Usuario_Creador", "Cotizador_Nombre", "Cliente_RUC", "Cliente",
            "Items", "Cant_Pedida", "Cant_Facturada", "Cant_Pendiente",
            "Monto_Pedido_USD", "Monto_Facturado_USD", "Monto_NC_USD", "Neto_Post_NC_USD",
        ]
        if ver_costos:
            col_keys.extend(["Costo_Neto_USD", "Margen_Neto_Pct"])
        col_keys.extend(["Nro_Factura_Ref", "Nro_NC_Ref", "Codigos"])

        _out_df = pd.DataFrame(index=g_dp.index)
        for ci, col_k in enumerate(col_keys):
            ctype = cols_def[ci][2]
            if ctype == "int":
                _out_df[col_k] = pd.to_numeric(g_dp[col_k], errors="coerce").fillna(0).round(0).astype(int)
            elif ctype == "usd":
                _out_df[col_k] = pd.to_numeric(g_dp[col_k], errors="coerce").fillna(0.0).round(2)
            elif ctype == "pct":
                _s_pct = pd.to_numeric(g_dp[col_k], errors="coerce")
                _out_df[col_k] = _s_pct.astype(object).where(_s_pct.notna(), None)
            else:
                _out_df[col_k] = g_dp[col_k].fillna("").astype(str).replace({"None": "", "nan": "", "NaT": ""})

        for r_off, rec in enumerate(_out_df[col_keys].itertuples(index=False, name=None)):
            ws.write_row(4 + r_off, 0, rec)
        row_idx = 4 + total_docs
    else:
        ws.write(4, 0, "Sin pedidos para los filtros seleccionados.", fmts["txt"])
        row_idx = 5

    ws.freeze_panes(4, 0)
    ws.autofilter(3, 0, max(3, row_idx - 1), n_cols - 1)

    # Hoja 2: Resumen Mensual de Pedidos
    ws_res = wb.add_worksheet("Resumen_Mensual")
    ws_res.set_tab_color("#059669")
    ws_res.hide_gridlines(0)
    ws_res.set_landscape()
    ws_res.fit_to_pages(1, 0)
    ws_res.repeat_rows(0, 3)
    res_cols = [
        ("Mes", 12, "ctr"),
        ("Total Pedidos", 14, "int"),
        ("Activos (Sin Anular)", 20, "int"),
        ("Pendientes Facturar", 19, "int"),
        ("Monto Pedido USD", 19, "usd"),
        ("Facturado Bruto USD", 20, "usd"),
        ("Notas Credito USD", 19, "usd"),
        ("Neto Post-NC USD", 19, "usd"),
        ("% Conv. Pedido", 16, "pct"),
    ]
    _escribir_cabecera_ejecutiva(ws_res, len(res_cols), f"Resumen Mensual de Pedidos ({periodo_out})", meta_txt, kpi_txt, fmts)
    for ci, (cname, cwidth, ctype) in enumerate(res_cols):
        ws_res.set_column(ci, ci, cwidth)
        h_fmt = fmts["hdr_right"] if ctype in ("int", "usd", "pct") else fmts["hdr_center"]
        ws_res.write(3, ci, cname, h_fmt)
    ws_res.set_row(3, 25)

    r_res = 4
    if total_docs > 0:
        _g_m = g_dp.copy()
        _g_m["_mes_k"] = _g_m["Mes"].fillna("").astype(str).str.slice(0, 7)
        _es_an = _g_m["Estado_Pedido"].fillna("").astype(str).str.upper() == "AN"
        _g_m["_act"] = (~_es_an).astype(int)
        _g_m["_pend"] = ((~_es_an) & (_g_m["Estatus"].fillna("").astype(str) == "PENDIENTE_DE_FACTURAR")).astype(int)
        _g_m["_mp"] = np.where(~_es_an, _g_m["Monto_Pedido_USD"], 0.0)
        _g_m["_mf"] = np.where(~_es_an, _g_m["Monto_Facturado_USD"], 0.0)
        _g_m["_mnc"] = np.where(~_es_an, _g_m["Monto_NC_USD"], 0.0)
        _g_m["_mnet"] = np.where(~_es_an, _g_m["Neto_Post_NC_USD"], 0.0)

        grp_mes = (
            _g_m.groupby("_mes_k", as_index=False)
            .agg(
                tot=("Nro_Pedido", "count"),
                act=("_act", "sum"),
                pend=("_pend", "sum"),
                mp=("_mp", "sum"),
                mf=("_mf", "sum"),
                mnc=("_mnc", "sum"),
                mnet=("_mnet", "sum"),
            )
            .sort_values("_mes_k", ascending=True)
        )

        tot_acc = [0, 0, 0, 0.0, 0.0, 0.0, 0.0]
        for row_m in grp_mes.itertuples(index=False, name=None):
            mes_lbl, td, act_p, pend_p, mp_v, mf_v, mnc_v, mnet_v = row_m
            conv = (mnet_v / mp_v) if mp_v > 0 else 0.0
            z = ((r_res - 4) % 2 == 1)
            ws_res.set_row(r_res, 19)
            ws_res.write(r_res, 0, str(mes_lbl or "N/D"), fmts["ctr_z"] if z else fmts["ctr"])
            ws_res.write(r_res, 1, int(td), fmts["int_z"] if z else fmts["int"])
            ws_res.write(r_res, 2, int(act_p), fmts["int_z"] if z else fmts["int"])
            ws_res.write(r_res, 3, int(pend_p), fmts["int_z"] if z else fmts["int"])
            ws_res.write(r_res, 4, round(float(mp_v), 2), fmts["usd_z"] if z else fmts["usd"])
            ws_res.write(r_res, 5, round(float(mf_v), 2), fmts["usd_z"] if z else fmts["usd"])
            ws_res.write(r_res, 6, round(float(mnc_v), 2), fmts["usd_z"] if z else fmts["usd"])
            ws_res.write(r_res, 7, round(float(mnet_v), 2), fmts["usd_z"] if z else fmts["usd"])
            ws_res.write(r_res, 8, float(conv), fmts["pct_z"] if z else fmts["pct"])
            tot_acc[0] += int(td)
            tot_acc[1] += int(act_p)
            tot_acc[2] += int(pend_p)
            tot_acc[3] += float(mp_v)
            tot_acc[4] += float(mf_v)
            tot_acc[5] += float(mnc_v)
            tot_acc[6] += float(mnet_v)
            r_res += 1

        conv_tot = (tot_acc[6] / tot_acc[3]) if tot_acc[3] > 0 else 0.0
        ws_res.set_row(r_res, 22)
        ws_res.write(r_res, 0, "TOTAL GENERAL", fmts["tot_txt"])
        ws_res.write(r_res, 1, tot_acc[0], fmts["tot_int"])
        ws_res.write(r_res, 2, tot_acc[1], fmts["tot_int"])
        ws_res.write(r_res, 3, tot_acc[2], fmts["tot_int"])
        ws_res.write(r_res, 4, round(tot_acc[3], 2), fmts["tot_usd"])
        ws_res.write(r_res, 5, round(tot_acc[4], 2), fmts["tot_usd"])
        ws_res.write(r_res, 6, round(tot_acc[5], 2), fmts["tot_usd"])
        ws_res.write(r_res, 7, round(tot_acc[6], 2), fmts["tot_usd"])
        ws_res.write(r_res, 8, float(conv_tot), fmts["tot_pct"])
        r_res += 1
    else:
        ws_res.write(4, 0, "Sin datos", fmts["txt"])
        r_res = 5

    ws_res.freeze_panes(4, 0)
    ws_res.autofilter(3, 0, max(3, r_res - 2 if total_docs > 0 else 4), len(res_cols) - 1)

    wb.close()
    buf.seek(0)
    per_clean_fn = re.sub(r"[^A-Za-z0-9_-]+", "_", str(periodo_out or "actual")).strip("_") or "actual"
    fname = f"Pedidos_{per_clean_fn}_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )
