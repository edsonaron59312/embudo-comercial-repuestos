import io
import re
from typing import Any, Dict, List, Optional, Tuple

from reportlab.graphics.barcode import qr
import os
from reportlab.graphics.shapes import Drawing, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app_embudo.config import ASESORES_REPUESTOS
from app_embudo.integrations.spring_erp import open_spring_connection

TIPO_DOC_CONFIG = {
    "FA": ("FACTURA<br/>ELECTR\u00d3NICA", "01", "Factura Electr\u00f3nica"),
    "BV": ("BOLETA DE VENTA<br/>ELECTR\u00d3NICA", "03", "Boleta de Venta Electr\u00f3nica"),
    "NC": ("NOTA DE CR\u00c9DITO<br/>ELECTR\u00d3NICA", "07", "Nota de Cr\u00e9dito Electr\u00f3nica"),
    "ND": ("NOTA DE D\u00c9BITO<br/>ELECTR\u00d3NICA", "08", "Nota de D\u00e9bito Electr\u00f3nica"),
}

MONEDA_CONFIG = {
    "LO": ("SOLES", "SOLES", "S/"),
    "EX": ("DOLAR AMERICANO", "DOLARES AMERICANOS", "US$"),
}


class NumberedCanvas(canvas.Canvas):
    def __init__(self, *args, hash_txt: str = "", cod_est: str = "0000", **kwargs):
        super().__init__(*args, **kwargs)
        self._hash_txt = hash_txt
        self._cod_est = cod_est
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(num_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, page_count: int):
        self.saveState()
        x_left = 12 * mm
        x_right = A4[0] - 12 * mm

        # Linea horizontal superior del pie de pagina
        self.setStrokeColor(colors.black)
        self.setLineWidth(0.75)
        self.line(x_left, 19.5 * mm, x_right, 19.5 * mm)

        # Linea 1: Resolucion (izquierda) y Paginacion (derecha)
        self.setFont("Helvetica", 7.0)
        self.setFillColor(colors.black)
        self.drawString(
            x_left,
            15.6 * mm,
            "Autorizado para ser Emisor electr\u00f3nico mediante la Resoluci\u00f3n de Intendencia N\u00b0 0180050002215/SUNAT",
        )
        self.drawRightString(x_right, 15.6 * mm, f"Pag. {self._pageNumber} de {page_count}")

        # Linea 2: Hash y Codigo de Establecimiento
        self.drawString(
            x_left,
            12.1 * mm,
            f"{self._hash_txt} | C\u00f3d. Establecimiento: {self._cod_est}" if self._hash_txt else f"C\u00f3d. Establecimiento: {self._cod_est}",
        )

        # Linea 3: Consulta web con enlace en azul
        prefijo = "Para consultar el comprobante ingresar a :  "
        self.drawString(x_left, 8.6 * mm, prefijo)
        w_pref = self.stringWidth(prefijo, "Helvetica", 7.0)
        self.setFillColor(colors.HexColor("#0000EE"))
        self.drawString(x_left + w_pref, 8.6 * mm, "www.efacturacion.pe")
        self.restoreState()


def _make_canvas_factory(hash_txt: str, cod_est: str):
    class _SpringCanvas(NumberedCanvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, hash_txt=hash_txt, cod_est=cod_est, **kwargs)
    return _SpringCanvas


def _unidades_a_letras(n: int) -> str:
    especiales = {
        0: "", 1: "UNO", 2: "DOS", 3: "TRES", 4: "CUATRO", 5: "CINCO",
        6: "SEIS", 7: "SIETE", 8: "OCHO", 9: "NUEVE", 10: "DIEZ",
        11: "ONCE", 12: "DOCE", 13: "TRECE", 14: "CATORCE", 15: "QUINCE",
        16: "DIECISEIS", 17: "DIECISIETE", 18: "DIECIOCHO", 19: "DIECINUEVE",
        20: "VEINTE", 21: "VEINTIUNO", 22: "VEINTIDOS", 23: "VEINTITRES",
        24: "VEINTICUATRO", 25: "VEINTICINCO", 26: "VEINTISEIS",
        27: "VEINTISIETE", 28: "VEINTIOCHO", 29: "VEINTINUEVE",
    }
    decenas = {
        30: "TREINTA", 40: "CUARENTA", 50: "CINCUENTA", 60: "SESENTA",
        70: "SETENTA", 80: "OCHENTA", 90: "NOVENTA",
    }
    centenas = {
        100: "CIENTO", 200: "DOSCIENTOS", 300: "TRESCIENTOS",
        400: "CUATROCIENTOS", 500: "QUINIENTOS", 600: "SEISCIENTOS",
        700: "SETECIENTOS", 800: "OCHOCIENTOS", 900: "NOVECIENTOS",
    }
    if n == 0:
        return ""
    if n == 100:
        return "CIEN"
    if n < 30:
        return especiales[n]
    if n < 100:
        d, u = divmod(n, 10)
        return decenas[d * 10] if u == 0 else f"{decenas[d * 10]} Y {especiales[u]}"
    c, r = divmod(n, 100)
    resto = _unidades_a_letras(r)
    return f"{centenas[c * 100]} {resto}".strip()


def _entero_a_letras(n: int) -> str:
    if n == 0:
        return "CERO"
    partes = []
    millones, resto = divmod(n, 1_000_000)
    if millones:
        if millones == 1:
            partes.append("UN MILLON")
        else:
            txt_m = _unidades_a_letras(millones)
            if txt_m.endswith("UNO"):
                txt_m = txt_m[:-1]
            partes.append(f"{txt_m} MILLONES")
    miles, unidades = divmod(resto, 1_000)
    if miles:
        if miles == 1:
            partes.append("MIL")
        else:
            txt_k = _unidades_a_letras(miles)
            if txt_k.endswith("UNO"):
                txt_k = txt_k[:-1]
            partes.append(f"{txt_k} MIL")
    if unidades:
        partes.append(_unidades_a_letras(unidades))
    return " ".join(partes).strip()


def monto_a_letras(monto: float, moneda_plural: str) -> str:
    val = abs(float(monto or 0.0))
    entero = int(val)
    centavos = int(round((val - entero) * 100))
    if centavos == 100:
        entero += 1
        centavos = 0
    return f"SON: {_entero_a_letras(entero)} Y {centavos:02d}/100 {moneda_plural}"


def _parse_comprobante_key(raw: str) -> Tuple[Optional[int], Optional[str], Optional[str], Optional[int]]:
    txt = str(raw or "").strip().upper()
    if txt.isdigit():
        return int(txt), None, None, None
    m = re.match(r"^(?:(FA|BV|NC|ND)[\s\-_]+)?([A-Z0-9]{4})[\s\-_]+0*(\d+)$", txt)
    if m:
        return None, m.group(1), m.group(2), int(m.group(3))
    return None, None, None, None


def _fmt_num(val: Any, dec: int = 2) -> str:
    try:
        return f"{float(val or 0):,.{dec}f}"
    except Exception:
        return f"{0:.{dec}f}"


def _fmt_fecha(val: Any) -> str:
    if not val:
        return ""
    s = str(val).strip()
    if s.startswith("1900-01-01"):
        return ""
    return s[:10] if len(s) >= 10 else s


def _esc(val: Any) -> str:
    s = str(val or "").strip()
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


_CACHE_VENDEDORES: Dict[str, str] = {}


def _resolver_vendedor(cur, vendedor_cod: Any) -> str:
    if vendedor_cod is None or str(vendedor_cod).strip() == "":
        return ""
    cod_str = str(vendedor_cod).strip()
    if cod_str in _CACHE_VENDEDORES:
        return _CACHE_VENDEDORES[cod_str]

    nombre = ""
    try:
        cur.execute(
            """
            SELECT TOP 1 LTRIM(RTRIM(Nvendedor))
            FROM CR_inComprobanteAcum WITH (NOLOCK)
            WHERE LTRIM(RTRIM(CAST(Vendedor AS VARCHAR(20)))) = ?
              AND Nvendedor IS NOT NULL
              AND LTRIM(RTRIM(Nvendedor)) <> ''
            ORDER BY FechaEmision DESC
            """,
            (cod_str,),
        )
        r = cur.fetchone()
        if r and r[0] and str(r[0]).strip():
            nombre = str(r[0]).strip()
    except Exception:
        pass

    if not nombre:
        try:
            asesores = ASESORES_REPUESTOS
            if isinstance(asesores, dict):
                for k in (cod_str, cod_str.zfill(3)):
                    if k in asesores:
                        val = asesores[k]
                        nombre = val.get("nombre", cod_str) if isinstance(val, dict) else str(val)
                        break
        except Exception:
            pass

    res = nombre or cod_str
    _CACHE_VENDEDORES[cod_str] = res
    return res


def _resolver_establecimiento(cur, sucursal_cod: str) -> Tuple[str, str]:
    suc = str(sucursal_cod or "").strip().upper()
    if not suc:
        return "0000", ""
    try:
        cur.execute(
            """
            SELECT TOP 1 EstablecimientoCodigo, Direccion
            FROM CO_FiscalEstablecimiento WITH (NOLOCK)
            WHERE Sucursal = ? AND Estado = 'A'
            """,
            (suc,),
        )
        r = cur.fetchone()
        if r:
            cod = str(r[0] or "0000").strip()
            dir_est = str(r[1] or "").strip()
            if dir_est:
                return cod, dir_est
    except Exception:
        pass
    try:
        cur.execute(
            "SELECT TOP 1 Direccion FROM AC_Sucursal WITH (NOLOCK) WHERE Sucursal = ?",
            (suc,),
        )
        r = cur.fetchone()
        if r and r[0]:
            return "0000", str(r[0]).strip()
    except Exception:
        pass
    return "0000", ""


def obtener_datos_factura(comprobante_key: str) -> Optional[Dict[str, Any]]:
    comp_id, tipo, serie, num = _parse_comprobante_key(comprobante_key)
    conn = open_spring_connection()
    try:
        cur = conn.cursor()
        base_cab = """
            SELECT TOP 1
                Comprobante, TipoComprobante, SerieDocumento, NumeroDocumento,
                FechaEmision, FechaVencimiento, Moneda, TipoCambio,
                ClienteNombres, ClienteRUC, ClienteDireccion,
                Vendedor, Pedido, PedidoReferencia, ordencompra, DocumentoReferencia,
                Sucursal, Estado, Observaciones, ObservacionesGuia, FEHashCode,
                MontoBruto, MontoDescuento, MontoAfecto, MontoNoAfecto,
                MontoImpuestos, MontoTotal
            FROM IN_Comprobante WITH (NOLOCK)
        """
        if comp_id is not None:
            cur.execute(base_cab + " WHERE Comprobante = ?", (comp_id,))
        elif serie and num is not None:
            if tipo:
                cur.execute(
                    base_cab + " WHERE TipoComprobante = ? AND SerieDocumento = ? AND NumeroDocumento = ?",
                    (tipo, serie, num),
                )
            else:
                cur.execute(
                    base_cab + " WHERE SerieDocumento = ? AND NumeroDocumento = ? ORDER BY FechaEmision DESC",
                    (serie, num),
                )
        else:
            return None

        row = cur.fetchone()
        if not row:
            return None

        cols_cab = [d[0] for d in cur.description]
        cab = {c: row[i] for i, c in enumerate(cols_cab)}

        cab["VendedorNombre"] = _resolver_vendedor(cur, cab.get("Vendedor"))
        cod_est, dir_suc = _resolver_establecimiento(cur, str(cab.get("Sucursal") or ""))
        cab["EstablecimientoCodigo"] = cod_est
        cab["SucursalDireccion"] = dir_suc

        cur.execute(
            """
            SELECT
                Linea, Componente, DescripcionComponente,
                Cantidad, Unidad, PrecioBase, TasaItem,
                MontoDescuento, MontoBruto, MontoImpuestos, MontoTotal
            FROM IN_ComprobanteDetalle WITH (NOLOCK)
            WHERE Comprobante = ?
            ORDER BY Linea ASC, Secuencia ASC
            """,
            (cab["Comprobante"],),
        )
        cols_det = [d[0] for d in cur.description]
        cab["detalles"] = [
            {c: r[i] for i, c in enumerate(cols_det)} for r in cur.fetchall()
        ]
        return cab
    finally:
        conn.close()


def _construir_logo_tracto():
    base_dir = os.path.dirname(os.path.abspath(__file__))
    for ext in ("png", "jpg", "jpeg"):
        cand = os.path.join(base_dir, "static", "img", f"logo_tracto.{ext}")
        if os.path.exists(cand):
            img = Image(cand, width=76 * mm, height=17 * mm, kind="proportional")
            img.hAlign = "LEFT"
            return img

    w = 74 * mm
    h = 15.0 * mm
    d = Drawing(w, h)

    box_y = 4.2 * mm
    box_h = 10.0 * mm

    # Marco exterior negro completo
    d.add(Rect(0, box_y, w, box_h, fillColor=colors.black, strokeColor=colors.black, strokeWidth=0.5))

    # Panel derecho gris calido con brillo superior simulando degradado metalico
    rx = 11.4 * mm
    rw = w - rx - 0.9 * mm
    d.add(Rect(rx, box_y + 0.8 * mm, rw, box_h - 1.6 * mm, fillColor=colors.HexColor("#CFCFC6"), strokeColor=None, strokeWidth=0))
    d.add(Rect(rx, box_y + 4.8 * mm, rw, 4.4 * mm, fillColor=colors.HexColor("#E3E3DB"), strokeColor=None, strokeWidth=0))

    # Letra T naranja con serifas y borde blanco sobre el recuadro negro izquierdo
    t_pts_mm = [
        (1.6, 8.9), (10.0, 8.9), (10.0, 6.4), (8.9, 6.4),
        (8.9, 7.0), (7.0, 7.0), (7.0, 2.2), (8.2, 2.2),
        (8.2, 1.1), (3.4, 1.1), (3.4, 2.2), (4.6, 2.2),
        (4.6, 7.0), (2.7, 7.0), (2.7, 6.4), (1.6, 6.4),
    ]
    pts = []
    for px, py in t_pts_mm:
        pts.extend([px * mm, box_y + py * mm])
    d.add(Polygon(pts, fillColor=colors.HexColor("#C95B0C"), strokeColor=colors.white, strokeWidth=1.05))

    # Texto TRACTO CAMIONES USA en serif bold
    d.add(String(
        rx + 2.0 * mm,
        box_y + 2.9 * mm,
        "TRACTO CAMIONES USA",
        fontName="Times-Bold",
        fontSize=12.4,
        fillColor=colors.black,
    ))

    # Slogan inferior
    d.add(String(
        0.4 * mm,
        0.8 * mm,
        "T U   A L I A D O   E N   L A S   R U T A S   D E L   P E R \u00da",
        fontName="Helvetica",
        fontSize=5.8,
        fillColor=colors.HexColor("#4B5563"),
    ))
    return d


def _construir_qr(payload: str, size_mm: float = 25.0) -> Drawing:
    widget = qr.QrCodeWidget(payload)
    bounds = widget.getBounds()
    w = bounds[2] - bounds[0]
    h = bounds[3] - bounds[1]
    side = size_mm * mm
    d = Drawing(side, side, transform=[side / w, 0, 0, side / h, 0, 0])
    d.add(widget)
    return d


def generar_pdf_factura(comprobante_key: str, data: Optional[Dict[str, Any]] = None) -> Tuple[Optional[bytes], str]:
    if data is None:
        data = obtener_datos_factura(comprobante_key)
    if not data:
        return None, ""

    ruc_emisor = "20293774308"
    tipo_cod = str(data.get("TipoComprobante") or "FA").strip().upper()
    serie = str(data.get("SerieDocumento") or "").strip().upper()
    numero = str(data.get("NumeroDocumento") or "").strip()
    titulo_doc, cod_sunat, titulo_pie = TIPO_DOC_CONFIG.get(
        tipo_cod, (f"COMPROBANTE<br/>({tipo_cod})", "01", "Comprobante Electr\u00f3nico")
    )
    num_completo = f"{serie}-{numero}" if serie else numero
    filename = f"{ruc_emisor}_{cod_sunat}_{serie}_{numero}.pdf" if serie else f"{ruc_emisor}_{cod_sunat}_{numero}.pdf"

    moneda_cod = str(data.get("Moneda") or "EX").strip().upper()
    moneda_nom, moneda_plural, _ = MONEDA_CONFIG.get(moneda_cod, (moneda_cod, moneda_cod, ""))

    f_emi = _fmt_fecha(data.get("FechaEmision"))
    f_ven = _fmt_fecha(data.get("FechaVencimiento"))
    cond_pago = "Contado" if (f_emi and f_ven and f_emi == f_ven) else "Cr\u00e9dito"
    cli_doc = str(data.get("ClienteRUC") or "").strip()
    lbl_doc = "RUC:" if len(cli_doc) == 11 else "DNI:"
    tipo_doc_cli_sunat = "6" if len(cli_doc) == 11 else "1"

    nro_pedido = str(
        data.get("PedidoReferencia")
        or data.get("DocumentoReferencia")
        or (data.get("Pedido") if data.get("Pedido") else "")
    ).strip()
    orden_cli = str(data.get("ordencompra") or "").strip()
    guia_rem = str(data.get("ObservacionesGuia") or "").strip()
    if len(guia_rem) > 28:
        guia_rem = ""

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=10 * mm,
        bottomMargin=24 * mm,
        title=filename,
    )

    styles = getSampleStyleSheet()
    blk = colors.black

    st_emp_title = ParagraphStyle("EmpT", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9.5, leading=11.5, textColor=blk)
    st_emp = ParagraphStyle("Emp", parent=styles["Normal"], fontName="Helvetica", fontSize=6.8, leading=9.2, textColor=blk)
    st_emp_b = ParagraphStyle("EmpB", parent=st_emp, fontName="Helvetica-Bold")

    st_box_ruc = ParagraphStyle("BoxRuc", parent=styles["Normal"], fontName="Helvetica", fontSize=9.5, leading=12.5, alignment=1, textColor=blk)
    st_box_doc = ParagraphStyle("BoxDoc", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=10.5, leading=12.8, alignment=1, textColor=blk)
    st_box_num = ParagraphStyle("BoxNum", parent=styles["Normal"], fontName="Helvetica", fontSize=9.8, leading=12.5, alignment=1, textColor=blk)

    st_lbl = ParagraphStyle("Lbl", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.3, leading=9.4, textColor=blk)
    st_val = ParagraphStyle("Val", parent=styles["Normal"], fontName="Helvetica", fontSize=7.3, leading=9.4, textColor=blk)

    st_th = ParagraphStyle("TH", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=6.8, leading=8.4, textColor=blk, alignment=1)
    st_td = ParagraphStyle("TD", parent=styles["Normal"], fontName="Helvetica", fontSize=6.8, leading=8.5, textColor=blk)
    st_td_c = ParagraphStyle("TDC", parent=st_td, alignment=1)
    st_td_r = ParagraphStyle("TDR", parent=st_td, alignment=2)

    st_tot_l = ParagraphStyle("TotL", parent=styles["Normal"], fontName="Helvetica", fontSize=7.3, leading=9.4, alignment=2, textColor=blk)
    st_tot_v = ParagraphStyle("TotV", parent=styles["Normal"], fontName="Helvetica", fontSize=7.4, leading=9.4, alignment=2, textColor=blk)

    st_rep = ParagraphStyle("Rep", parent=styles["Normal"], fontName="Helvetica", fontSize=7.3, leading=9.5, alignment=1, textColor=blk)
    st_son = ParagraphStyle("Son", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.4, leading=9.8, textColor=blk)
    st_legal = ParagraphStyle("Legal", parent=styles["Normal"], fontName="Helvetica", fontSize=6.5, leading=8.4, textColor=blk, alignment=4)
    st_foot_c = ParagraphStyle("FootC", parent=styles["Normal"], fontName="Helvetica", fontSize=7.0, leading=9.2, alignment=1, textColor=blk)

    elems = []

    # 1. Fila superior: Logo a la izquierda + Cuadro RUC a la derecha
    box_block = [
        Paragraph(f"RUC:{ruc_emisor}", st_box_ruc),
        Paragraph(titulo_doc, st_box_doc),
        Paragraph(_esc(num_completo), st_box_num),
    ]
    t_top = Table([[_construir_logo_tracto(), box_block]], colWidths=[122 * mm, 64 * mm])
    t_top.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOX", (1, 0), (1, 0), 0.8, blk),
        ("TOPPADDING", (1, 0), (1, 0), 5),
        ("BOTTOMPADDING", (1, 0), (1, 0), 5),
        ("LEFTPADDING", (0, 0), (0, 0), 0),
        ("RIGHTPADDING", (0, 0), (0, 0), 4),
    ]))
    elems.append(t_top)
    elems.append(Spacer(1, 2 * mm))

    # Datos de empresa y sucursal debajo del logo
    elems.append(Paragraph("TRACTO - CAMIONES USA S.A.C.", st_emp_title))
    elems.append(Paragraph("AV. NICOLAS AYLLON NRO. 3904 Z.I. ZONA INDUSTRIAL (CARRETERA CENTRAL KM.3.5) ATE  - LIMA", st_emp))
    elems.append(Paragraph("Tel\u00e9fono: 319-9555", st_emp))
    dir_suc = str(data.get("SucursalDireccion") or "").strip()
    if dir_suc:
        elems.append(Paragraph(_esc(dir_suc), st_emp_b))
    elems.append(Spacer(1, 2.5 * mm))

    # 2. Cuadro de Cliente y Operacion (formato Spring: Senor(es) y Direccion a ancho completo)
    tc_txt = ""
    meta_rows = [
        [Paragraph("Se\u00f1or(es)", st_lbl), Paragraph(f": {_esc(data.get('ClienteNombres'))}", st_val), "", ""],
        [Paragraph("Direcci\u00f3n", st_lbl), Paragraph(f": {_esc(data.get('ClienteDireccion'))}", st_val), "", ""],
        [Paragraph(lbl_doc, st_lbl), Paragraph(f": {_esc(cli_doc)}", st_val), Paragraph("Moneda", st_lbl), Paragraph(f": {moneda_nom}", st_val)],
        [Paragraph("Fecha de Emisi\u00f3n", st_lbl), Paragraph(f": {f_emi}", st_val), Paragraph("Tipo de Cambio", st_lbl), Paragraph(f": {tc_txt}", st_val)],
        [Paragraph("Vendedor", st_lbl), Paragraph(f": {_esc(data.get('VendedorNombre'))}", st_val), Paragraph("Giro", st_lbl), Paragraph(": Comercial", st_val)],
        [Paragraph("Condici\u00f3n Pago", st_lbl), Paragraph(f": {cond_pago}", st_val), Paragraph("L\u00ednea de Venta", st_lbl), Paragraph(": REPUESTOS", st_val)],
        [Paragraph("Vencimiento", st_lbl), Paragraph(f": {f_ven}", st_val), Paragraph("Gu\u00eda de Remisi\u00f3n", st_lbl), Paragraph(f": {_esc(guia_rem)}", st_val)],
        ["", "", Paragraph("Orden Cliente", st_lbl), Paragraph(f": {_esc(orden_cli)}", st_val)],
        ["", "", Paragraph("Nro. Pedido", st_lbl), Paragraph(f": {_esc(nro_pedido)}", st_val)],
    ]
    t_meta = Table(meta_rows, colWidths=[27 * mm, 66 * mm, 27 * mm, 66 * mm])
    t_meta.setStyle(TableStyle([
        ("SPAN", (1, 0), (3, 0)),
        ("SPAN", (1, 1), (3, 1)),
        ("BOX", (0, 0), (-1, -1), 0.75, blk),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 1.4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.4),
        ("LEFTPADDING", (0, 0), (-1, -1), 3.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
    ]))
    elems.append(t_meta)
    elems.append(Spacer(1, 2.5 * mm))

    # 3. Tabla de 10 columnas (blanco y negro estilo Spring)
    det_rows = [[
        Paragraph("C\u00f3digo", st_th),
        Paragraph("Descripci\u00f3n", st_th),
        Paragraph("Cantidad", st_th),
        Paragraph("Unidad", st_th),
        Paragraph("Precio Lista", st_th),
        Paragraph("Dscto. %", st_th),
        Paragraph("Dscto.", st_th),
        Paragraph("Valor Venta", st_th),
        Paragraph("Precio Unitario", st_th),
        Paragraph("Total", st_th),
    ]]

    for d in data.get("detalles") or []:
        cant = float(d.get("Cantidad") or 0)
        p_lista = float(d.get("PrecioBase") or 0)
        dscto_pct = float(d.get("TasaItem") or 0)
        dscto_mto = float(d.get("MontoDescuento") or 0)
        mto_bruto = float(d.get("MontoBruto") or 0)
        mto_total = float(d.get("MontoTotal") or 0)
        valor_venta = max(0.0, mto_bruto - dscto_mto)
        p_unit_igv = (mto_total / cant) if cant > 0 else 0.0
        und_raw = str(d.get("Unidad") or "NIU").strip().upper()
        und_txt = "NIU" if und_raw in ("UND", "KT", "UNI") else und_raw

        det_rows.append([
            Paragraph(_esc(d.get("Componente")), st_td),
            Paragraph(_esc(d.get("DescripcionComponente")), st_td),
            Paragraph(_fmt_num(cant, 2), st_td_r),
            Paragraph(_esc(und_txt), st_td_c),
            Paragraph(_fmt_num(p_lista, 3), st_td_r),
            Paragraph(_fmt_num(dscto_pct, 2), st_td_r),
            Paragraph(_fmt_num(dscto_mto, 2), st_td_r),
            Paragraph(_fmt_num(valor_venta, 2), st_td_r),
            Paragraph(_fmt_num(p_unit_igv, 2), st_td_r),
            Paragraph(_fmt_num(mto_total, 2), st_td_r),
        ])

    col_w = [20 * mm, 50 * mm, 13 * mm, 11 * mm, 16 * mm, 13 * mm, 13 * mm, 16 * mm, 18 * mm, 16 * mm]
    t_det = Table(det_rows, colWidths=col_w, repeatRows=1)
    t_det.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.55, blk),
        ("BOX", (0, 0), (-1, -1), 0.75, blk),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 2.8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.8),
        ("LEFTPADDING", (0, 0), (-1, -1), 2.2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.2),
    ]))
    elems.append(t_det)
    elems.append(Spacer(1, 3.5 * mm))

    # 4. Bloque Medio: QR SUNAT (izquierda) + Cuadro de Totales (derecha)
    mto_grav = float(data.get("MontoAfecto") or 0)
    mto_inaf = float(data.get("MontoNoAfecto") or 0)
    mto_igv = float(data.get("MontoImpuestos") or 0)
    mto_tot = float(data.get("MontoTotal") or 0)
    hash_txt = str(data.get("FEHashCode") or "").strip()
    cod_est = str(data.get("EstablecimientoCodigo") or "0000").strip()

    qr_payload = f"{ruc_emisor}|{cod_sunat}|{serie}|{numero}|{mto_igv:.2f}|{mto_tot:.2f}|{f_emi}|{tipo_doc_cli_sunat}|{cli_doc}|{hash_txt}|"
    qr_tbl = Table(
        [
            [_construir_qr(qr_payload, size_mm=26.0)],
            [Paragraph(f"Representaci\u00f3n Impresa de la {titulo_pie}", st_rep)],
        ],
        colWidths=[88 * mm],
    )
    qr_tbl.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))

    tot_rows = [
        [Paragraph("Total Valor de Venta - Operaciones Gravadas:", st_tot_l), Paragraph(_fmt_num(mto_grav, 2), st_tot_v)],
    ]
    if mto_inaf > 0:
        tot_rows.append([Paragraph("Total Valor de Venta - Operaciones Inafectas:", st_tot_l), Paragraph(_fmt_num(mto_inaf, 2), st_tot_v)])
    tot_rows.extend([
        [Paragraph("IGV:", st_tot_l), Paragraph(_fmt_num(mto_igv, 2), st_tot_v)],
        [Paragraph("Importe Total:", st_tot_l), Paragraph(_fmt_num(mto_tot, 2), st_tot_v)],
    ])
    t_tot = Table(tot_rows, colWidths=[66 * mm, 26 * mm])
    t_tot.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.55, blk),
        ("BOX", (0, 0), (-1, -1), 0.75, blk),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]))

    t_mid = Table([[qr_tbl, t_tot]], colWidths=[94 * mm, 92 * mm])
    t_mid.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    elems.append(t_mid)
    elems.append(Spacer(1, 2.5 * mm))

    # 5. Importe en letras + Clausulas legales + Pie SUNAT
    son_txt = monto_a_letras(mto_tot, moneda_plural)
    elems.append(Paragraph(_esc(son_txt), st_son))
    elems.append(Spacer(1, 2 * mm))

    obs_txt = _esc(data.get("Observaciones")).replace("\n", "<br/>")
    if obs_txt:
        elems.append(Paragraph(f"<b>Observaciones:</b> {obs_txt}", st_val))
        elems.append(Spacer(1, 1.5 * mm))

    elems.append(Paragraph(
        "La falta de pago total o parcial de la presente factura en la fecha de pago indicada l\u00edneas arriba, "
        "generar\u00e1 la obligaci\u00f3n del cliente de pagar a TRACTO CAMIONES USA S.A.C. intereses calculados a una "
        "tasa equivalente a la suma de las tasas m\u00e1ximas de inter\u00e9s convencional compensatorio y moratorio "
        "permitidas por el Banco Central de Reserva para operaciones ajenas al sistema financiero, sin perjuicio "
        "de la indemnizaci\u00f3n del da\u00f1o ulterior y otros derechos de TRACTO CAMIONES USA S.A.C., pact\u00e1ndose la mora "
        "autom\u00e1tica del cliente. La recepci\u00f3n por el cliente de la presente factura y/o de los bienes descritos "
        "en la misma implicar\u00e1 la aceptaci\u00f3n del pago de los intereses indicados.<br/>"
        "No se acepta devoluci\u00f3n 7 d\u00edas despu\u00e9s de adquirido el producto. No se aceptar\u00e1n productos que no se "
        "encuentren en su estado original.",
        st_legal,
    ))
    doc.build(elems, canvasmaker=_make_canvas_factory(hash_txt, cod_est))
    return buf.getvalue(), filename
