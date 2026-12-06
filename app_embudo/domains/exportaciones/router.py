from fastapi import APIRouter, Depends, HTTPException

from app_embudo.core.security import DataScope, get_data_scope

router = APIRouter(prefix="/api", tags=["exportaciones"])


@router.post("/exportar_excel_modulo")
def exportar_excel_modulo(
    payload: dict,
    scope: DataScope = Depends(get_data_scope),
):
    import io
    import re
    from datetime import datetime
    from fastapi.responses import StreamingResponse
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    if not scope.exportar:
        raise HTTPException(status_code=403, detail="Sin permiso para exportar reportes")

    titulo = str(payload.get("titulo") or "Reporte Comercial").strip()
    subtitulo = str(payload.get("subtitulo") or "").strip()
    hojas = payload.get("hojas") or []
    nombre_base = re.sub(r"[^A-Za-z0-9_-]+", "_", str(payload.get("nombre_archivo") or "Reporte_Embudo")).strip("_")
    if not nombre_base:
        nombre_base = "Reporte_Embudo"

    wb = Workbook()
    wb.remove(wb.active)

    fill_title = PatternFill("solid", fgColor="074F69")
    fill_header = PatternFill("solid", fgColor="0B5D7A")
    fill_zebra = PatternFill("solid", fgColor="F8FAFC")
    fill_total = PatternFill("solid", fgColor="E2E8F0")
    font_title = Font(name="Calibri", size=13, bold=True, color="FFFFFF")
    font_sub = Font(name="Calibri", size=9, italic=True, color="334155")
    font_header = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    font_body = Font(name="Calibri", size=10, color="0F172A")
    font_bold = Font(name="Calibri", size=10, bold=True, color="0F172A")
    thin = Side(border_style="thin", color="CBD5E1")
    border_cell = Border(left=thin, right=thin, top=thin, bottom=thin)

    if not hojas:
        hojas = [{"nombre": "Resumen", "columnas": ["Mensaje"], "filas": [["Sin datos para exportar"]]}]

    for idx_h, h in enumerate(hojas, 1):
        raw_name = re.sub(r"[\/*?:\[\]]+", "", str(h.get("nombre") or f"Hoja_{idx_h}")).strip() or f"Hoja_{idx_h}"
        ws = wb.create_sheet(title=raw_name[:31])
        ws.views.sheetView[0].showGridLines = True

        cols = [str(c) for c in (h.get("columnas") or [])]
        filas = h.get("filas") or []
        n_cols = max(1, len(cols))

        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n_cols)
        c_tit = ws.cell(row=1, column=1, value=titulo)
        c_tit.fill = fill_title
        c_tit.font = font_title
        c_tit.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws.row_dimensions[1].height = 26

        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=n_cols)
        meta_txt = subtitulo or f"Generado: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        c_sub = ws.cell(row=2, column=1, value=meta_txt)
        c_sub.font = font_sub
        c_sub.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws.row_dimensions[2].height = 18

        row_hdr = 4
        for ci, col_name in enumerate(cols, 1):
            cell = ws.cell(row=row_hdr, column=ci, value=col_name)
            cell.fill = fill_header
            cell.font = font_header
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = border_cell
        ws.row_dimensions[row_hdr].height = 24

        for ri, fila in enumerate(filas, start=row_hdr + 1):
            primera = str(fila[0] if fila else "").upper()
            es_total = ("SUBTOTAL" in primera) or (primera.startswith("TOTAL"))
            for ci, val in enumerate(fila, 1):
                raw_s = "" if val is None else str(val).strip()
                parsed_val = val
                num_fmt = None

                if isinstance(val, (int, float)):
                    parsed_val = val
                elif raw_s:
                    m_usd = re.match(r"^(-?)\$([\d,]+(?:\.\d+)?)$", raw_s.replace(" ", ""))
                    m_pct = re.match(r"^(-?[\d,]+(?:\.\d+)?)%$", raw_s.replace(" ", ""))
                    m_num = re.match(r"^(-?[\d,]+(?:\.\d+)?)$", raw_s.replace(" ", ""))
                    if m_usd:
                        sign = -1.0 if m_usd.group(1) == "-" else 1.0
                        parsed_val = sign * float(m_usd.group(2).replace(",", ""))
                        num_fmt = "$#,##0.00"
                    elif m_pct:
                        parsed_val = float(m_pct.group(1).replace(",", "")) / 100.0
                        num_fmt = "0.0%"
                    elif m_num and not (len(raw_s) >= 8 and raw_s.isdigit()):
                        num_clean = m_num.group(1).replace(",", "")
                        parsed_val = float(num_clean) if "." in num_clean else int(num_clean)
                        num_fmt = "#,##0.00" if "." in num_clean else "#,##0"

                cell = ws.cell(row=ri, column=ci, value=parsed_val)
                cell.font = font_bold if es_total else font_body
                cell.border = border_cell
                if es_total:
                    cell.fill = fill_total
                elif (ri - row_hdr) % 2 == 0:
                    cell.fill = fill_zebra
                if num_fmt:
                    cell.number_format = num_fmt
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center")

        if cols:
            last_col_letter = get_column_letter(n_cols)
            ws.auto_filter.ref = f"A{row_hdr}:{last_col_letter}{max(row_hdr, row_hdr + len(filas))}"
            ws.freeze_panes = f"A{row_hdr + 1}"

        for ci in range(1, n_cols + 1):
            max_len = len(cols[ci - 1]) if ci - 1 < len(cols) else 10
            for ri in range(row_hdr + 1, row_hdr + 1 + min(len(filas), 200)):
                v = ws.cell(row=ri, column=ci).value
                if v is not None:
                    max_len = max(max_len, len(str(v)))
            ws.column_dimensions[get_column_letter(ci)].width = min(max(max_len + 4, 12), 42)

        ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    fname = f"{nombre_base}_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )
