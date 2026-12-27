import io
import os
import re
from datetime import datetime
from xml.sax.saxutils import escape as _xml_esc

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

NAVY = colors.HexColor("#0B1F3A")
TEAL = colors.HexColor("#074F69")
SLATE_800 = colors.HexColor("#1E293B")
SLATE_600 = colors.HexColor("#475569")
SLATE_400 = colors.HexColor("#94A3B8")
BORDER = colors.HexColor("#CBD5E1")
BG_SOFT = colors.HexColor("#F4F7FA")
BG_INDIGO = colors.HexColor("#EEF2FF")
EMERALD = colors.HexColor("#047857")
AMBER = colors.HexColor("#B45309")
ROSE = colors.HexColor("#BE123C")

ESTADO_OC_LABELS = {
    "AP": "APROBADA",
    "PR": "EN PREPARACIÓN",
    "RV": "REVISADA",
    "RE": "RECHAZADA",
    "CO": "COMPLETADA",
    "CE": "CERRADA",
    "AN": "ANULADA",
    "CA": "CANCELADA",
}

ESTADO_RQ_LABELS = {
    "PR": "En Preparación",
    "RV": "Revisada",
    "RE": "Rechazada",
    "AP": "Aprobada",
    "CO": "Completada",
    "CE": "Cerrada",
    "AN": "Anulada",
    "CA": "Anulada",
}


def _esc(val) -> str:
    if val is None:
        return ""
    return _xml_esc(re.sub(r"\s+", " ", str(val)).strip())


def _fmt_num(val, dec: int = 2) -> str:
    try:
        n = float(val or 0.0)
    except Exception:
        n = 0.0
    return f"{n:,.{dec}f}"


class _NumberedCanvas(canvas.Canvas):
    """Dibuja pie corporativo con numeracion 'Pagina X de Y' en todas las hojas."""

    def __init__(self, *args, doc_label: str = "", emit_ts: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []
        self._doc_label = doc_label
        self._emit_ts = emit_ts

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(total_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, total_pages: int):
        self.saveState()
        w, _ = A4
        self.setStrokeColor(BORDER)
        self.setLineWidth(0.5)
        self.line(12 * mm, 12 * mm, w - 12 * mm, 12 * mm)

        self.setFont("Helvetica", 7.2)
        self.setFillColor(SLATE_600)
        left_txt = f"Spring ERP en Vivo · Tracto Pulso Commercial & Inventory Hub · {self._doc_label}"
        self.drawString(12 * mm, 8.2 * mm, left_txt)
        right_txt = f"Emitido: {self._emit_ts}   |   Página {self._pageNumber} de {total_pages}"
        self.drawRightString(w - 12 * mm, 8.2 * mm, right_txt)
        self.restoreState()


def _generar_pdf_requisicion_spring(doc_data: dict, *, ver_costos: bool = True) -> bytes:
    """Recrea el formato habitual sencillo de Requisicion de Spring ERP (A4) con marco azul fino."""
    buf = io.BytesIO()
    raw_nro = str(doc_data.get("nro_rq_raw") or doc_data.get("numero_orden") or "").replace("RQ-", "").strip()
    comp_cod = str(doc_data.get("compania_cod") or "000000-00").strip()
    emp_nom = _esc(doc_data.get("empresa_nombre") or "Tracto Camiones USA S.A.C.")
    emit_dt = datetime.now().strftime("%d-%m-%Y %H:%M")

    est_cod = str(doc_data.get("estado") or "").upper().strip()
    est_lbl = ESTADO_RQ_LABELS.get(est_cod, est_cod or "Activa")

    def _dmy(s: str) -> str:
        t = str(s or "").strip()[:10]
        if len(t) == 10 and t[4] == "-" and t[7] == "-":
            return f"{t[8:10]}-{t[5:7]}-{t[0:4]}"
        return t or ""

    f_prep = _dmy(doc_data.get("fecha_emision") or "")
    f_rev = _dmy(doc_data.get("fecha_revision") or "")
    f_apr = _dmy(doc_data.get("fecha_aprobacion") or "")
    f_req = _dmy(doc_data.get("fecha_prometida") or "")
    prep_txt = f"{f_prep}  {_esc(doc_data.get('creador_rq') or '')}".strip()
    rev_txt = f"{f_rev}  {_esc(doc_data.get('revisor_rq') or '')}".strip()
    apr_txt = f"{f_apr}  {_esc(doc_data.get('aprobador_rq') or '')}".strip()
    clasif_txt = _esc(doc_data.get("clasificacion_desc") or "Reposición Stock Repuestos")
    cc_txt = _esc(doc_data.get("centro_costo_desc") or doc_data.get("area_solicitante") or "-")
    obs_txt = _esc(doc_data.get("observaciones") or "")
    dirigido_txt = _esc(doc_data.get("dirigido_a") or "Compras")
    alm_txt = _esc(doc_data.get("almacen") or doc_data.get("almacen_cod") or "-")
    prio_txt = _esc(doc_data.get("prioridad_lbl") or "Normal")
    unid_neg = _esc(doc_data.get("unidad_negocio") or "LIMA")
    flujo_cod = str(doc_data.get("clasificacion_compras") or "").upper().strip()
    oc_vinc = _esc(doc_data.get("oc_vinculada") or "")
    alm_dest_lbl = _esc(doc_data.get("almacen_destino") or "")
    if flujo_cod in ("TIE", "TRA") or str(doc_data.get("dirigido_a") or "").upper().startswith("ALMAC"):
        flujo_txt = f"Destino: {alm_dest_lbl}" if alm_dest_lbl else "Traslado Almacén"
    elif flujo_cod == "FOR" or str(doc_data.get("tipo_origen") or "").upper() == "IMPORTACION":
        flujo_txt = "FOR (Importación)"
    else:
        flujo_txt = "LOC (Compra Local)"

    frame_blue = colors.HexColor("#1E3A8A")
    black = colors.HexColor("#111827")

    class _RqFrameCanvas(canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._pages = []

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._pages)
            for st in self._pages:
                self.__dict__.update(st)
                w, h = A4
                # Marco azul fino tipo Spring ERP alrededor de toda la hoja
                self.setStrokeColor(frame_blue)
                self.setLineWidth(0.9)
                self.rect(10 * mm, 12 * mm, w - 20 * mm, h - 22 * mm)
                # Linea superior derecha: Fecha + Pagina X de Y
                self.setFont("Helvetica", 7.8)
                self.setFillColor(black)
                self.drawRightString(w - 14 * mm, h - 16 * mm, f"Fecha :  {emit_dt}")
                self.drawRightString(w - 14 * mm, h - 20 * mm, f"Página :  {self._pageNumber} de {total}")
                super().showPage()
            super().save()

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=16 * mm,
        title=f"Requisición Nro. {raw_nro}",
        author="Tracto Camiones USA S.A.C. - Spring ERP",
    )

    styles = getSampleStyleSheet()
    st_top = ParagraphStyle("RqTop", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9.2, leading=11, textColor=black)
    st_bar = ParagraphStyle("RqBar", parent=styles["Normal"], fontName="Helvetica", fontSize=22, leading=26, textColor=black)
    st_tit = ParagraphStyle("RqTit", parent=styles["Normal"], fontName="Helvetica", fontSize=15, leading=18, textColor=black, alignment=TA_LEFT)
    st_lbl = ParagraphStyle("RqLbl", parent=styles["Normal"], fontName="Helvetica", fontSize=8.0, leading=10.6, textColor=black)
    st_val = ParagraphStyle("RqVal", parent=styles["Normal"], fontName="Helvetica", fontSize=8.0, leading=10.6, textColor=black)
    st_val_b = ParagraphStyle("RqValB", parent=st_val, fontName="Helvetica-Bold")
    st_th = ParagraphStyle("RqTH", parent=styles["Normal"], fontName="Helvetica", fontSize=8.0, leading=10, textColor=black, alignment=TA_CENTER)
    st_td = ParagraphStyle("RqTD", parent=styles["Normal"], fontName="Helvetica", fontSize=7.8, leading=10, textColor=black)
    st_td_r = ParagraphStyle("RqTDR", parent=st_td, alignment=TA_RIGHT)
    st_td_c = ParagraphStyle("RqTDC", parent=st_td, alignment=TA_CENTER)

    usable_w = A4[0] - 28 * mm  # 182 mm
    story = []

    # 1. Linea superior: 000000-00  Tracto Camiones USA S.A.C.
    story.append(Paragraph(f"{_esc(comp_cod)} &nbsp;&nbsp;&nbsp;&nbsp; {emp_nom}", st_top))
    story.append(Spacer(1, 5.5 * mm))

    # 2. Numero tipo *0000192753* + Requisicion Nro. 0000192753
    hero_tbl = Table(
        [[Paragraph(f"*{_esc(raw_nro)}*", st_bar), Paragraph(f"Requisición Nro. &nbsp;{_esc(raw_nro)}", st_tit)]],
        colWidths=[76 * mm, usable_w - 76 * mm],
    )
    hero_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    story.append(hero_tbl)
    story.append(Spacer(1, 2.5 * mm))

    # 3. Bloque cabecera 3 columnas identico a Spring ERP
    meta_rows = [
        [
            Paragraph("Clasificación", st_lbl), Paragraph(f": &nbsp;<b>{clasif_txt}</b>", st_val),
            Paragraph("Dirigido a", st_lbl), Paragraph(dirigido_txt, st_val),
            Paragraph(f"Unidad Negocio &nbsp;<b>{unid_neg}</b>", st_val),
        ],
        [
            Paragraph("Centro de Costo", st_lbl), Paragraph(f": &nbsp;<b>{cc_txt}</b>", st_val),
            Paragraph("", st_lbl), Paragraph(alm_txt, st_val),
            Paragraph(f"Flujo: {flujo_txt}", st_val),
        ],
        [
            Paragraph("Preparada por", st_lbl), Paragraph(f": &nbsp;{prep_txt or '-'}", st_val),
            Paragraph("Prioridad", st_lbl), Paragraph(prio_txt, st_val_b if "Urgente" in prio_txt else st_val),
            Paragraph(f"OC: <b>{oc_vinc}</b>" if oc_vinc else "OC: <i>Sin generar</i>", st_val),
        ],
        [
            Paragraph("Revisada por", st_lbl), Paragraph(f": &nbsp;{rev_txt}", st_val),
            Paragraph("Fecha Requerida", st_lbl), Paragraph(f_req or "-", st_val),
            Paragraph("", st_val),
        ],
        [
            Paragraph("Aprobada por", st_lbl), Paragraph(f": &nbsp;{apr_txt}", st_val),
            Paragraph("Estado", st_lbl), Paragraph(f"<b>{_esc(est_lbl)}</b>", st_val_b),
            Paragraph("", st_val),
        ],
        [
            Paragraph("Comentarios", st_lbl), Paragraph(f": &nbsp;{obs_txt or '-'}", st_val),
            Paragraph("", st_lbl), Paragraph("", st_val),
            Paragraph("", st_val),
        ],
    ]
    meta_tbl = Table(meta_rows, colWidths=[24 * mm, 64 * mm, 24 * mm, 34 * mm, 36 * mm])
    meta_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, -1), 1.3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.3),
        ("SPAN", (1, 5), (4, 5)),
    ]))
    story.append(meta_tbl)
    story.append(Spacer(1, 3.5 * mm))

    # 4. Tabla de items identica a Spring ERP (+ P. Unit / Subtotal ref. USD si ver_costos=True)
    lineas = doc_data.get("lineas") or []
    st_th_r = ParagraphStyle("RqTHR", parent=st_th, alignment=TA_RIGHT)
    st_td_rb = ParagraphStyle("RqTDRB", parent=st_td_r, fontName="Helvetica-Bold")
    if ver_costos:
        t_rows = [[
            Paragraph("Cantidad<br/>Pedida", st_th),
            Paragraph("Unidad", st_th),
            Paragraph("Item/Commodity", st_th),
            Paragraph("Cnd.", st_th),
            Paragraph("Descripción", st_th),
            Paragraph("Cód. Interno", st_th),
            Paragraph("P. Unit.<br/>US$", st_th_r),
            Paragraph("Subtotal<br/>US$", st_th_r),
        ]]
    else:
        t_rows = [[
            Paragraph("Cantidad<br/>Pedida", st_th),
            Paragraph("Unidad", st_th),
            Paragraph("Item/Commodity", st_th),
            Paragraph("Cnd.", st_th),
            Paragraph("Descripción", st_th),
            Paragraph("Cód. Interno", st_th),
        ]]
    tot_ref_usd = 0.0
    for ln in lineas:
        sku = _esc(ln.get("codigo_repuesto") or "-")
        und = _esc(ln.get("unidad") or "UND")
        ped = float(ln.get("cantidad_pedida") or 0.0)
        desc = _esc(ln.get("descripcion_repuesto") or "-")
        nparte = _esc(ln.get("numero_parte") or "")
        desc_full = f"{desc}<br/><font size='7' color='#374151'>ver {nparte}</font>" if (nparte and nparte != sku) else desc
        row_cells = [
            Paragraph(_fmt_num(ped, 3), st_td_r),
            Paragraph(und, st_td_c),
            Paragraph(sku, st_td),
            Paragraph(_esc(ln.get("condicion") or "0"), st_td_c),
            Paragraph(desc_full, st_td),
            Paragraph(sku, st_td),
        ]
        if ver_costos:
            p_u = float(ln.get("precio_unit_orig") or 0.0)
            sub_u = float(ln.get("subtotal_orig") or round(p_u * ped, 2))
            tot_ref_usd += sub_u
            row_cells.append(Paragraph(_fmt_num(p_u, 2), st_td_r))
            row_cells.append(Paragraph(_fmt_num(sub_u, 2), st_td_rb))
        t_rows.append(row_cells)
    n_cols = 8 if ver_costos else 6
    if len(t_rows) == 1:
        t_rows.append([Paragraph("-", st_td_c)] * n_cols)

    if ver_costos:
        col_w = [16 * mm, 12 * mm, 24 * mm, 9 * mm, usable_w - 117 * mm, 24 * mm, 15 * mm, 17 * mm]
    else:
        col_w = [19 * mm, 14 * mm, 29 * mm, 10 * mm, usable_w - 101 * mm, 29 * mm]
    it_tbl = Table(t_rows, colWidths=col_w, repeatRows=1)
    it_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("VALIGN", (0, 0), (-1, 0), "MIDDLE"),
        ("BOX", (0, 0), (-1, 0), 0.7, black),
        ("INNERGRID", (0, 0), (-1, 0), 0.5, black),
        ("TOPPADDING", (0, 0), (-1, 0), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 3.5),
        ("TOPPADDING", (0, 1), (-1, -1), 3.0),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 2.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]))
    story.append(it_tbl)
    story.append(Spacer(1, 3.5 * mm))

    # 5. Total Items pedidos (+ Total Referencial USD si ver_costos=True)
    if ver_costos:
        foot_tbl = Table(
            [[
                Paragraph(f"<b>Total Items pedidos</b> &nbsp;&nbsp;&nbsp;&nbsp; <b>{len(lineas)}</b>", st_val_b),
                Paragraph(f"<b>Total Ref. Valor Venta (sin IGV): &nbsp; US$ {_fmt_num(tot_ref_usd, 2)}</b>", ParagraphStyle("RqTotR", parent=st_val_b, alignment=TA_RIGHT)),
            ]],
            colWidths=[usable_w * 0.45, usable_w * 0.55],
        )
        foot_tbl.setStyle(TableStyle([
            ("LINEABOVE", (0, 0), (-1, 0), 0.6, black),
            ("TOPPADDING", (0, 0), (-1, 0), 3.5),
            ("LEFTPADDING", (0, 0), (-1, 0), 0),
            ("RIGHTPADDING", (0, 0), (-1, 0), 0),
        ]))
        story.append(foot_tbl)
    else:
        story.append(Paragraph(f"<b>Total Items pedidos</b> &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; <b>{len(lineas)}</b>", st_val_b))

    doc.build(story, canvasmaker=_RqFrameCanvas)
    return buf.getvalue()


def generar_pdf_orden_compra(doc_data: dict, *, ver_costos: bool = True) -> bytes:
    """
    Construye un PDF corporativo A4 para una Orden de Compra (OC) o Requisicion (RQ)
    recreado directamente desde las tablas WH_OrdenCompra / WH_Requisiciones de Spring ERP.
    """
    if bool(doc_data.get("es_rq")):
        return _generar_pdf_requisicion_spring(doc_data, ver_costos=ver_costos)
    buf = io.BytesIO()
    es_rq = bool(doc_data.get("es_rq"))
    nro_doc = str(doc_data.get("numero_orden") or "").strip()
    tipo_origen = str(doc_data.get("tipo_origen") or "LOCAL").upper()
    mon_cod = str(doc_data.get("moneda_cod") or "EX").upper()
    simbolo = "S/" if mon_cod == "LO" else "US$"
    moneda_lbl = "SOLES (PEN)" if mon_cod == "LO" else "DÓLARES AMERICANOS (USD)"

    if es_rq:
        titulo_box = "REQUISICIÓN DE COMPRA"
    elif tipo_origen == "IMPORTACION":
        titulo_box = "ORDEN DE COMPRA IMPORTACIÓN"
    else:
        titulo_box = "ORDEN DE COMPRA LOCAL"

    emit_ts = datetime.now().strftime("%Y-%m-%d %H:%M")

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=11 * mm,
        bottomMargin=16 * mm,
        title=f"{titulo_box} {nro_doc}",
        author="Tracto Camiones USA - Spring ERP",
    )

    styles = getSampleStyleSheet()
    st_emp_title = ParagraphStyle("EmpTitle", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=11, leading=13, textColor=NAVY)
    st_emp_sub = ParagraphStyle("EmpSub", parent=styles["Normal"], fontName="Helvetica", fontSize=7.8, leading=10, textColor=SLATE_600)
    st_box_ruc = ParagraphStyle("BoxRuc", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9, leading=11, alignment=TA_CENTER, textColor=NAVY)
    st_box_tit = ParagraphStyle("BoxTit", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9.2, leading=11.5, alignment=TA_CENTER, textColor=colors.white)
    st_box_nro = ParagraphStyle("BoxNro", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=11.5, leading=14, alignment=TA_CENTER, textColor=NAVY)
    st_box_est = ParagraphStyle("BoxEst", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.5, leading=9.5, alignment=TA_CENTER, textColor=TEAL)

    st_sec_hdr = ParagraphStyle("SecHdr", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.6, leading=9.5, textColor=TEAL)
    st_kv = ParagraphStyle("KV", parent=styles["Normal"], fontName="Helvetica", fontSize=7.8, leading=10.3, textColor=SLATE_800)
    st_th = ParagraphStyle("TH", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.2, leading=9, textColor=colors.white)
    st_th_r = ParagraphStyle("THR", parent=st_th, alignment=TA_RIGHT)
    st_th_c = ParagraphStyle("THC", parent=st_th, alignment=TA_CENTER)

    st_td = ParagraphStyle("TD", parent=styles["Normal"], fontName="Helvetica", fontSize=7.3, leading=9.3, textColor=SLATE_800)
    st_td_b = ParagraphStyle("TDB", parent=st_td, fontName="Helvetica-Bold", textColor=NAVY)
    st_td_c = ParagraphStyle("TDC", parent=st_td, alignment=TA_CENTER)
    st_td_r = ParagraphStyle("TDR", parent=st_td, alignment=TA_RIGHT)
    st_td_rb = ParagraphStyle("TDRB", parent=st_td_b, alignment=TA_RIGHT)

    story = []
    usable_w = A4[0] - 24 * mm  # ~186 mm

    # 1. CABECERA EMPRESA + RECUADRO RUC / NRO ORDEN
    emp_nombre = _esc(doc_data.get("empresa_nombre") or "TRACTO CAMIONES USA S.A.C.")
    emp_ruc = _esc(doc_data.get("empresa_ruc") or "20293774308")
    emp_dir = _esc(doc_data.get("empresa_direccion") or "Av. Nicolas Ayllon N° 3904 - 3968 Ate - Lima")
    emp_tel = _esc(doc_data.get("empresa_telefono") or "319-9555")
    emp_web = _esc(doc_data.get("empresa_web") or "www.tracusape.com")

    logo_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "static", "img", "logo_tracto.png")
    )
    emp_info_para = [
        Paragraph(emp_nombre, st_emp_title),
        Paragraph(f"{emp_dir}", st_emp_sub),
        Paragraph(f"Central: {emp_tel} &nbsp;&middot;&nbsp; Web: {emp_web}", st_emp_sub),
    ]
    if os.path.isfile(logo_path):
        try:
            img = Image(logo_path, width=26 * mm, height=13 * mm, kind="proportional")
            left_hdr = Table([[img, emp_info_para]], colWidths=[29 * mm, 93 * mm])
            left_hdr.setStyle(
                TableStyle(
                    [
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 0),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                        ("TOPPADDING", (0, 0), (-1, -1), 0),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                    ]
                )
            )
        except Exception:
            left_hdr = emp_info_para
    else:
        left_hdr = emp_info_para

    est_cod = str(doc_data.get("estado") or "").upper()
    est_desc = ESTADO_OC_LABELS.get(est_cod, est_cod or "ACTIVA")
    right_box = Table(
        [
            [Paragraph(f"R.U.C. {emp_ruc}", st_box_ruc)],
            [Paragraph(_esc(titulo_box), st_box_tit)],
            [Paragraph(f"N° {_esc(nro_doc)}", st_box_nro)],
            [Paragraph(f"ESTADO: {_esc(est_desc)}", st_box_est)],
        ],
        colWidths=[62 * mm],
    )
    right_box.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 1.1, NAVY),
                ("BACKGROUND", (0, 0), (0, 0), BG_SOFT),
                ("BACKGROUND", (0, 1), (0, 1), NAVY),
                ("BACKGROUND", (0, 2), (0, 2), colors.white),
                ("BACKGROUND", (0, 3), (0, 3), BG_SOFT),
                ("LINEABOVE", (0, 3), (0, 3), 0.5, BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ]
        )
    )

    hdr_tbl = Table([[left_hdr, right_box]], colWidths=[usable_w - 62 * mm, 62 * mm])
    hdr_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    story.append(hdr_tbl)
    story.append(Spacer(1, 3.5 * mm))

    # 2. BLOQUE PROVEEDOR + CONDICIONES COMERCIALES
    prov_nom = _esc(doc_data.get("proveedor") or "-")
    prov_ruc = _esc(doc_data.get("proveedor_ruc") or doc_data.get("proveedor_cod") or "-")
    prov_dir = _esc(doc_data.get("proveedor_direccion") or "-")
    prov_tel = _esc(doc_data.get("proveedor_telefono") or "-")
    prov_mail = _esc(doc_data.get("proveedor_correo") or "-")
    prov_cont = _esc(doc_data.get("proveedor_contacto") or "")

    if es_rq:
        left_card_lines = [
            Paragraph("DATOS DE LA SOLICITUD INTERNA (RQ)", st_sec_hdr),
            Paragraph(f"<b>Área Solicitante:</b> {_esc(doc_data.get('area_solicitante') or '-')}", st_kv),
            Paragraph(f"<b>Solicitado / Creado por:</b> {_esc(doc_data.get('creador_rq') or '-')}", st_kv),
            Paragraph(f"<b>Aprobado Jefatura por:</b> {_esc(doc_data.get('aprobador_rq') or 'Pendiente')}", st_kv),
            Paragraph(f"<b>Dirigido a (Comprador):</b> {_esc(doc_data.get('comprador_dirigido') or 'Por asignar')}", st_kv),
            Paragraph(f"<b>OC Vinculada:</b> {_esc(doc_data.get('oc_vinculada') or 'SIN OC GENERADA AÚN')}", st_kv),
        ]
    else:
        left_card_lines = [
            Paragraph("DATOS DEL PROVEEDOR", st_sec_hdr),
            Paragraph(f"<b>Razón Social:</b> {prov_nom}", st_kv),
            Paragraph(f"<b>RUC / Tax ID:</b> {prov_ruc} &nbsp;&nbsp; <b>Código ERP:</b> {_esc(doc_data.get('proveedor_cod') or '-')}", st_kv),
            Paragraph(f"<b>Dirección:</b> {prov_dir}", st_kv),
            Paragraph(
                f"<b>Teléfono:</b> {prov_tel}"
                + (f" &nbsp;&middot;&nbsp; <b>Email:</b> {prov_mail}" if prov_mail and prov_mail != "-" else ""),
                st_kv,
            ),
        ]
        if prov_cont:
            left_card_lines.append(Paragraph(f"<b>Contacto:</b> {prov_cont}", st_kv))

    fp_txt = _esc(doc_data.get("forma_pago_desc") or doc_data.get("forma_pago") or "-")
    incoterm = _esc(doc_data.get("incoterm") or "")
    via_txt = _esc(doc_data.get("via_desc") or "-") + (f" ({incoterm})" if incoterm else "")
    alm_txt = f"{_esc(doc_data.get('almacen_cod') or '')} — {_esc(doc_data.get('almacen') or '')}".strip(" —")
    dir_ent = _esc(doc_data.get("direccion_entrega") or "")

    right_card_lines = [
        Paragraph("CONDICIONES COMERCIALES Y ENTREGA", st_sec_hdr),
        Paragraph(
            f"<b>F. Emisión:</b> {_esc(doc_data.get('fecha_emision') or '-')} &nbsp;&nbsp; "
            f"<b>F. Prometida:</b> {_esc(doc_data.get('fecha_prometida') or '-')}",
            st_kv,
        ),
        Paragraph(
            f"<b>Moneda:</b> {moneda_lbl}"
            + (f" &nbsp;(T.C. {_fmt_num(doc_data.get('tc'), 3)})" if doc_data.get("tc") else ""),
            st_kv,
        ),
        Paragraph(f"<b>Condición de Pago:</b> {fp_txt}", st_kv),
        Paragraph(f"<b>Modalidad / Vía:</b> {_esc(tipo_origen)} &middot; {via_txt}", st_kv),
        Paragraph(f"<b>Almacén Destino:</b> {alm_txt}" + (f" ({dir_ent})" if dir_ent else ""), st_kv),
    ]

    info_grid = Table(
        [[left_card_lines, right_card_lines]],
        colWidths=[usable_w * 0.52 - 1.5 * mm, usable_w * 0.48 - 1.5 * mm],
    )
    info_grid_wrap = Table(
        [[left_card_lines, "", right_card_lines]],
        colWidths=[usable_w * 0.51, 3 * mm, usable_w * 0.49 - 3 * mm],
    )
    info_grid_wrap.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOX", (0, 0), (0, 0), 0.7, BORDER),
                ("BACKGROUND", (0, 0), (0, 0), BG_SOFT),
                ("BOX", (2, 0), (2, 0), 0.7, BORDER),
                ("BACKGROUND", (2, 0), (2, 0), BG_SOFT),
                ("LEFTPADDING", (0, 0), (0, 0), 7),
                ("RIGHTPADDING", (0, 0), (0, 0), 7),
                ("TOPPADDING", (0, 0), (0, 0), 5),
                ("BOTTOMPADDING", (0, 0), (0, 0), 5),
                ("LEFTPADDING", (2, 0), (2, 0), 7),
                ("RIGHTPADDING", (2, 0), (2, 0), 7),
                ("TOPPADDING", (2, 0), (2, 0), 5),
                ("BOTTOMPADDING", (2, 0), (2, 0), 5),
            ]
        )
    )
    story.append(info_grid_wrap)
    story.append(Spacer(1, 2.5 * mm))

    # 3. FRANJA DE TRAZABILIDAD INTERNA (SOLICITA -> CONSULTAR A / RQ ORIGEN)
    rq_cab_txt = _esc(doc_data.get("requisicion_ref") or "Sin RQ vinculada")
    traz_txt = (
        f"<b>TRAZABILIDAD INTERNA:</b> &nbsp; "
        f"<b>Solicita:</b> {_esc(doc_data.get('area_solicitante') or '-')} &nbsp;&rarr;&nbsp; "
        f"<b>Atiende / Consultar a:</b> {_esc(doc_data.get('area_consulta') or '-')} &nbsp;&nbsp;|&nbsp;&nbsp; "
        f"<b>RQ(s) Origen:</b> {rq_cab_txt}"
    )
    traz_tbl = Table([[Paragraph(traz_txt, st_kv)]], colWidths=[usable_w])
    traz_tbl.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#C7D2FE")),
                ("BACKGROUND", (0, 0), (-1, -1), BG_INDIGO),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ]
        )
    )
    story.append(traz_tbl)
    story.append(Spacer(1, 3 * mm))

    # 4. TABLA DE ITEMS
    lineas = doc_data.get("lineas") or []
    if ver_costos:
        headers = [
            Paragraph("#", st_th_c),
            Paragraph("Código / SKU", st_th),
            Paragraph("Nro RQ", st_th_c),
            Paragraph("Descripción del Repuesto / Suministro", st_th),
            Paragraph("Und", st_th_c),
            Paragraph("Pedida", st_th_r),
            Paragraph("Recib.", st_th_r),
            Paragraph(f"P. Unit ({simbolo})", st_th_r),
            Paragraph(f"Importe ({simbolo})", st_th_r),
        ]
        col_widths = [8 * mm, 27 * mm, 19 * mm, 63 * mm, 10 * mm, 14 * mm, 13 * mm, 15 * mm, 17 * mm]
    else:
        headers = [
            Paragraph("#", st_th_c),
            Paragraph("Código / SKU", st_th),
            Paragraph("Nro RQ", st_th_c),
            Paragraph("Descripción del Repuesto / Suministro", st_th),
            Paragraph("Und", st_th_c),
            Paragraph("F. Prom.", st_th_c),
            Paragraph("Cant. Pedida", st_th_r),
            Paragraph("Recibida", st_th_r),
            Paragraph("Pendiente", st_th_r),
        ]
        col_widths = [9 * mm, 29 * mm, 21 * mm, 62 * mm, 11 * mm, 17 * mm, 13 * mm, 12 * mm, 12 * mm]

    table_rows = [headers]
    sum_calc = 0.0
    for idx, ln in enumerate(lineas, start=1):
        sec = _esc(ln.get("secuencia") or idx)
        sku = _esc(ln.get("codigo_repuesto") or "-")
        nparte = _esc(ln.get("numero_parte") or "")
        rq_ln = _esc(ln.get("requisicion_ref") or "-")
        desc = _esc(ln.get("descripcion_repuesto") or "-")
        if nparte and nparte != sku:
            desc_full = f"{desc} <font color='#64748B' size='6.5'>[N/P: {nparte}]</font>"
        else:
            desc_full = desc
        und = _esc(ln.get("unidad") or "UND")
        ped = float(ln.get("cantidad_pedida") or 0.0)
        rec = float(ln.get("cantidad_recibida") or 0.0)
        pend = float(ln.get("cantidad_pendiente") or max(0.0, ped - rec))

        if ver_costos:
            p_u = float(ln.get("precio_unit_orig") or 0.0)
            imp = float(ln.get("subtotal_orig") or round(p_u * ped, 2))
            sum_calc += imp
            table_rows.append(
                [
                    Paragraph(sec, st_td_c),
                    Paragraph(sku, st_td_b),
                    Paragraph(rq_ln, st_td_c),
                    Paragraph(desc_full, st_td),
                    Paragraph(und, st_td_c),
                    Paragraph(_fmt_num(ped, 2), st_td_r),
                    Paragraph(_fmt_num(rec, 2), st_td_r),
                    Paragraph(_fmt_num(p_u, 2), st_td_r),
                    Paragraph(_fmt_num(imp, 2), st_td_rb),
                ]
            )
        else:
            table_rows.append(
                [
                    Paragraph(sec, st_td_c),
                    Paragraph(sku, st_td_b),
                    Paragraph(rq_ln, st_td_c),
                    Paragraph(desc_full, st_td),
                    Paragraph(und, st_td_c),
                    Paragraph(_esc(ln.get("fecha_prometida") or "-"), st_td_c),
                    Paragraph(_fmt_num(ped, 2), st_td_r),
                    Paragraph(_fmt_num(rec, 2), st_td_r),
                    Paragraph(_fmt_num(pend, 2), st_td_rb),
                ]
            )

    if len(table_rows) == 1:
        table_rows.append(
            [Paragraph("-", st_td_c)] * len(col_widths)
        )

    items_tbl = Table(table_rows, colWidths=col_widths, repeatRows=1)
    t_style = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("TOPPADDING", (0, 0), (-1, 0), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 4.5),
        ("TOPPADDING", (0, 1), (-1, -1), 3.2),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 3.2),
        ("LEFTPADDING", (0, 0), (-1, -1), 3.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
    ]
    for r_i in range(1, len(table_rows)):
        if r_i % 2 == 0:
            t_style.append(("BACKGROUND", (0, r_i), (-1, r_i), BG_SOFT))
    items_tbl.setStyle(TableStyle(t_style))
    story.append(items_tbl)
    story.append(Spacer(1, 3.5 * mm))

    # 5. OBSERVACIONES + CUADRO DE TOTALES + FIRMAS
    obs_txt = _esc(doc_data.get("observaciones") or "Sin observaciones adicionales.")
    obs_entrega = _esc(doc_data.get("observaciones_entrega") or "")
    obs_paras = [
        Paragraph("OBSERVACIONES Y CONDICIONES", st_sec_hdr),
        Paragraph(obs_txt, st_kv),
    ]
    if obs_entrega:
        obs_paras.append(Paragraph(f"<b>Nota de Entrega:</b> {obs_entrega}", st_kv))
    obs_paras.append(
        Spacer(1, 1.5 * mm)
    )
    obs_paras.append(
        Paragraph(
            "<font size='6.8' color='#64748B'>Sirvase indicar el número de esta Orden de Compra en su Guía de Remisión y Factura Electrónica.</font>",
            st_kv,
        )
    )

    if ver_costos:
        m_bruto = float(doc_data.get("monto_bruto") or 0.0)
        m_no_af = float(doc_data.get("monto_no_afecto") or 0.0)
        m_igv = float(doc_data.get("monto_igv") or 0.0)
        m_flete = float(doc_data.get("monto_flete") or 0.0) + float(doc_data.get("monto_otros") or 0.0)
        m_total = float(doc_data.get("monto_total") or 0.0)
        if m_total <= 0 and sum_calc > 0:
            m_bruto = sum_calc
            m_total = sum_calc + m_igv

        tot_rows = [
            [Paragraph("Subtotal / Afecto:", st_td), Paragraph(f"{simbolo} {_fmt_num(m_bruto, 2)}", st_td_r)],
        ]
        if m_no_af > 0:
            tot_rows.append([Paragraph("Inafecto / Exonerado:", st_td), Paragraph(f"{simbolo} {_fmt_num(m_no_af, 2)}", st_td_r)])
        if m_flete > 0:
            tot_rows.append([Paragraph("Flete / Otros:", st_td), Paragraph(f"{simbolo} {_fmt_num(m_flete, 2)}", st_td_r)])
        tot_rows.append([Paragraph("I.G.V. (18%):", st_td), Paragraph(f"{simbolo} {_fmt_num(m_igv, 2)}", st_td_r)])
        tot_rows.append(
            [
                Paragraph("<b>TOTAL DOCUMENTO:</b>", ParagraphStyle("TotL", parent=st_td_b, textColor=colors.white, fontSize=8)),
                Paragraph(f"<b>{simbolo} {_fmt_num(m_total, 2)}</b>", ParagraphStyle("TotR", parent=st_td_rb, textColor=colors.white, fontSize=8.5)),
            ]
        )

        tot_tbl = Table(tot_rows, colWidths=[34 * mm, 28 * mm])
        last_r = len(tot_rows) - 1
        tot_tbl.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.8, NAVY),
                    ("GRID", (0, 0), (-1, last_r - 1), 0.4, BORDER),
                    ("BACKGROUND", (0, 0), (-1, last_r - 1), BG_SOFT),
                    ("BACKGROUND", (0, last_r), (-1, last_r), NAVY),
                    ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        obs_tot_wrap = Table([[obs_paras, "", tot_tbl]], colWidths=[usable_w - 65 * mm, 3 * mm, 62 * mm])
    else:
        obs_tot_wrap = Table([[obs_paras]], colWidths=[usable_w])

    obs_tot_wrap.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOX", (0, 0), (0, 0), 0.6, BORDER),
                ("BACKGROUND", (0, 0), (0, 0), colors.white),
                ("LEFTPADDING", (0, 0), (0, 0), 7),
                ("RIGHTPADDING", (0, 0), (0, 0), 7),
                ("TOPPADDING", (0, 0), (0, 0), 5),
                ("BOTTOMPADDING", (0, 0), (0, 0), 5),
            ]
        )
    )

    # 6. RECUADROS DE RESPONSABLES / APROBACIONES
    st_sig_lbl = ParagraphStyle("SigLbl", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, alignment=TA_CENTER, textColor=SLATE_600)
    st_sig_nom = ParagraphStyle("SigNom", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.4, leading=9.5, alignment=TA_CENTER, textColor=NAVY)
    st_sig_sub = ParagraphStyle("SigSub", parent=styles["Normal"], fontName="Helvetica", fontSize=6.8, leading=8.5, alignment=TA_CENTER, textColor=SLATE_600)

    prep_oc_nom = _esc(doc_data.get("preparador_oc") or doc_data.get("usuario") or "-")
    creador_rq_nom = _esc(doc_data.get("creador_rq") or "-")
    aprob_rq_nom = _esc(doc_data.get("aprobador_rq") or "-")
    aprob_oc_nom = _esc(doc_data.get("aprobador_oc") or doc_data.get("comprador_dirigido") or "Pendiente de Firma")
    f_apr_oc = _esc(doc_data.get("fecha_aprobacion") or "")

    sig_w = (usable_w - 6 * mm) / 3.0
    sig_tbl = Table(
        [
            [
                [
                    Spacer(1, 6 * mm),
                    Paragraph(prep_oc_nom, st_sig_nom),
                    Paragraph("ELABORADO / COMPRAS (OC)", st_sig_lbl),
                    Paragraph(f"Emisión: {_esc(doc_data.get('fecha_emision') or '-')}", st_sig_sub),
                ],
                "",
                [
                    Spacer(1, 6 * mm),
                    Paragraph(aprob_rq_nom if aprob_rq_nom != "-" else creador_rq_nom, st_sig_nom),
                    Paragraph("SOLICITUD / APROBACIÓN RQ", st_sig_lbl),
                    Paragraph(f"Solicita: {creador_rq_nom[:32]}", st_sig_sub),
                ],
                "",
                [
                    Spacer(1, 6 * mm),
                    Paragraph(aprob_oc_nom, st_sig_nom),
                    Paragraph("APROBACIÓN ORDEN DE COMPRA", st_sig_lbl),
                    Paragraph(f"Fecha Aprob.: {f_apr_oc or 'En proceso'}", st_sig_sub),
                ],
            ]
        ],
        colWidths=[sig_w, 3 * mm, sig_w, 3 * mm, sig_w],
    )
    sig_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
                ("BOX", (0, 0), (0, 0), 0.6, BORDER),
                ("BOX", (2, 0), (2, 0), 0.6, BORDER),
                ("BOX", (4, 0), (4, 0), 0.6, BORDER),
                ("BACKGROUND", (0, 0), (0, 0), BG_SOFT),
                ("BACKGROUND", (2, 0), (2, 0), BG_SOFT),
                ("BACKGROUND", (4, 0), (4, 0), BG_SOFT),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )

    story.append(KeepTogether([obs_tot_wrap, Spacer(1, 4 * mm), sig_tbl]))

    doc.build(
        story,
        canvasmaker=lambda *a, **kw: _NumberedCanvas(
            *a, doc_label=f"{titulo_box} {nro_doc}", emit_ts=emit_ts, **kw
        ),
    )
    return buf.getvalue()
