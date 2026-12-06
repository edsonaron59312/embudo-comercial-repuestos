import argparse
import glob
import json
import os
import smtplib
import sqlite3
import webbrowser
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

DB_PATH = "cache_embudo_spring.db"

CONFIG_PATH = "config_reporte_correo.json"

def cargar_config_correo() -> dict:
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    return {
        "smtp_host": os.getenv("SMTP_HOST", "smtp.office365.com"),
        "smtp_port": int(os.getenv("SMTP_PORT", "587")),
        "smtp_user": os.getenv("SMTP_USER", ""),
        "smtp_pass": os.getenv("SMTP_PASS", ""),
        "para": [x.strip() for x in os.getenv("REPORTE_GERENCIA_TO", "").split(",") if x.strip()],
        "cc": [],
    }


def fmt_usd(val: float) -> str:
    return f"-${abs(val):,.2f}" if val < 0 else f"${val:,.2f}"


def fmt_usd0(val: float, signed: bool = False) -> str:
    if val < 0:
        return f"-${abs(val):,.0f}"
    if signed and val > 0:
        return f"+${val:,.0f}"
    return f"${val:,.0f}"


def cargar_metas_periodo(mes_corte: str) -> dict:
    """Busca metas_asesores_periodo en las BD SQLite del proyecto para incluir cuotas sin venta."""
    metas = {}
    periodos = [mes_corte, mes_corte.replace("-", "_")]
    candidatos = [DB_PATH] + glob.glob("*.db") + glob.glob("app_embudo/*.db")
    vistos = set()

    for db_file in candidatos:
        ap = os.path.abspath(db_file)
        if ap in vistos or not os.path.exists(db_file):
            continue
        vistos.add(ap)
        try:
            with sqlite3.connect(db_file, timeout=3) as c:
                tbls = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
                if "metas_asesores_periodo" in tbls:
                    rows = c.execute(
                        "SELECT cod_asesor, meta_venta_usd FROM metas_asesores_periodo WHERE periodo IN (?, ?) AND meta_venta_usd > 0",
                        periodos,
                    ).fetchall()
                    for cod_raw, meta_val in rows:
                        cod = str(cod_raw or "").strip()
                        if cod:
                            cod_norm = cod.zfill(3) if cod.isdigit() else cod
                            metas[cod_norm] = float(meta_val or 0.0)
                    if metas:
                        break
        except Exception:
            continue
    return metas


def obtener_datos(fecha_corte: str = ""):
    if not os.path.exists(DB_PATH):
        raise FileNotFoundError(f"No se encontro la base de datos: {DB_PATH}")

    with sqlite3.connect(DB_PATH, timeout=5) as con:
        con.row_factory = sqlite3.Row

        # 1. Determinar fecha de corte
        if not fecha_corte:
            row_f = con.execute(
                "SELECT MAX(substr(CAST(fecha AS TEXT), 1, 10)) AS max_f FROM velocimetro_oficial_detalle"
            ).fetchone()
            fecha_corte = str(row_f["max_f"] or datetime.now().strftime("%Y-%m-%d"))[:10]

        mes_corte = fecha_corte[:7]
        anno_num = int(mes_corte[:4])
        mes_num = int(mes_corte[5:7])

        # 2. Catalogo de asesores de Repuestos (dim_asesores_repuestos + 001 Oficina Lima)
        asesores_info = {}
        try:
            for r in con.execute(
                "SELECT Vendedor, Nvendedor, Zona_Asesor, Ubi_Asesor, Estado_Asesor FROM dim_asesores_repuestos"
            ).fetchall():
                cod = str(r["Vendedor"] or "").strip()
                if cod:
                    cod_norm = cod.zfill(3) if cod.isdigit() else cod
                    asesores_info[cod_norm] = {
                        "nombre": str(r["Nvendedor"] or "").strip(),
                        "sede": str(r["Zona_Asesor"] or "-").strip(),
                        "zona": str(r["Ubi_Asesor"] or "CENTRO").strip().upper(),
                        "estado": str(r["Estado_Asesor"] or "ACTIVO").strip().upper(),
                    }
        except Exception:
            pass

        asesores_info["001"] = {
            "nombre": "Oficina Lima",
            "sede": "Oficina",
            "zona": "CENTRO",
            "estado": "ACTIVO",
        }

        # Cargar metas del periodo (incluye asesor fantasma / nuevo como 999)
        metas_periodo = cargar_metas_periodo(mes_corte)
        for cod_m in metas_periodo:
            if cod_m not in asesores_info:
                asesores_info[cod_m] = {
                    "nombre": "Asesor Nuevo" if cod_m == "999" else f"Asesor {cod_m}",
                    "sede": "Trujillo" if cod_m == "999" else "-",
                    "zona": "NORTE" if cod_m == "999" else "CENTRO",
                    "estado": "ACTIVO",
                }

        cods_list = sorted(asesores_info.keys())
        placeholders = ",".join("?" for _ in cods_list)
        filtro_rep_sql = f"printf('%03d', CAST(id_vendedor AS INTEGER)) IN ({placeholders}) OR TRIM(CAST(id_vendedor AS TEXT)) IN ({placeholders})"
        params_rep = cods_list + cods_list

        # 3. Resumen del dia (solo Repuestos, excluyendo Tracusa)
        row_dia = con.execute(
            f"""
            SELECT
                COUNT(*) AS ops,
                COALESCE(SUM(venta_neta_usd), 0) AS venta_usd,
                COALESCE(SUM(costo_usd), 0) AS costo_usd
            FROM velocimetro_oficial_detalle
            WHERE substr(CAST(fecha AS TEXT), 1, 10) = ?
              AND ({filtro_rep_sql})
              AND COALESCE(cliente_ruc, '') NOT LIKE '%20293774308%'
              AND UPPER(COALESCE(cliente_nombre, '')) NOT LIKE '%TRACTO CAMIONES%'
            """,
            [fecha_corte] + params_rep,
        ).fetchone()

        venta_dia = float(row_dia["venta_usd"] or 0.0)
        costo_dia = float(row_dia["costo_usd"] or 0.0)
        margen_dia_usd = venta_dia - costo_dia
        margen_dia_pct = (margen_dia_usd / venta_dia * 100.0) if venta_dia != 0 else 0.0
        ops_dia = int(row_dia["ops"] or 0)

        # 4. Alertas del dia (< 10% margen, solo Repuestos, excluyendo NC y Tracusa)
        alertas_dia = con.execute(
            f"""
            SELECT
                tipo_comprobante || ' #' || comprobante AS doc,
                vendedor,
                cliente_nombre AS cliente,
                codigo_repuesto AS codigo,
                COALESCE(cantidad, 1) AS cantidad,
                ROUND(venta_neta_usd, 2) AS venta_usd,
                ROUND(costo_usd, 2) AS costo_usd,
                ROUND(((venta_neta_usd - costo_usd) / NULLIF(venta_neta_usd, 0)) * 100.0, 1) AS mg_pct
            FROM velocimetro_oficial_detalle
            WHERE substr(CAST(fecha AS TEXT), 1, 10) = ?
              AND ({filtro_rep_sql})
              AND UPPER(COALESCE(tipo_comprobante, '')) != 'NC'
              AND COALESCE(venta_neta_usd, 0) > 0
              AND COALESCE(cliente_ruc, '') NOT LIKE '%20293774308%'
              AND UPPER(COALESCE(cliente_nombre, '')) NOT LIKE '%TRACTO CAMIONES%'
              AND (((venta_neta_usd - costo_usd) / venta_neta_usd) * 100.0) < 10.0
            ORDER BY mg_pct ASC, venta_neta_usd DESC
            LIMIT 15
            """,
            [fecha_corte] + params_rep,
        ).fetchall()

        # 5. Facturacion acumulada por asesor (mes en curso, solo Repuestos)
        rows_vel = con.execute(
            f"""
            SELECT
                id_vendedor,
                vendedor,
                UPPER(COALESCE(region_principal, '')) AS region_principal,
                COALESCE(venta_neta_usd, 0) AS venta_usd,
                COALESCE(costo_usd, 0) AS costo_usd,
                COALESCE(cuota_usd, 0) AS cuota_usd
            FROM velocimetro_oficial
            WHERE anno = ? AND mes = ?
              AND ({filtro_rep_sql})
            """,
            [anno_num, mes_num] + params_rep,
        ).fetchall()

        asesores_map = {}
        for r in rows_vel:
            cod = str(r["id_vendedor"] or "").strip()
            cod_norm = cod.zfill(3) if cod.isdigit() else cod
            info = asesores_info.get(cod_norm, {})
            zona = info.get("zona") or str(r["region_principal"] or "CENTRO").strip().upper() or "CENTRO"
            nombre = info.get("nombre") or str(r["vendedor"] or cod_norm).strip()
            sede = info.get("sede") or "-"
            estado = info.get("estado") or "ACTIVO"
            cuota_val = float(r["cuota_usd"] or 0.0)
            if cuota_val <= 0 and cod_norm in metas_periodo:
                cuota_val = metas_periodo[cod_norm]

            if cod_norm not in asesores_map:
                asesores_map[cod_norm] = {
                    "cod": cod_norm,
                    "nombre": nombre,
                    "sede": sede,
                    "zona": zona,
                    "estado": estado,
                    "venta_usd": 0.0,
                    "costo_usd": 0.0,
                    "cuota_usd": cuota_val,
                }
            asesores_map[cod_norm]["venta_usd"] += float(r["venta_usd"] or 0.0)
            asesores_map[cod_norm]["costo_usd"] += float(r["costo_usd"] or 0.0)
            if cuota_val > asesores_map[cod_norm]["cuota_usd"]:
                asesores_map[cod_norm]["cuota_usd"] = cuota_val

        # Inyectar asesores con meta asignada pero sin ventas aun (ej. 999 Asesor Nuevo $25,000)
        for cod_m, meta_val in metas_periodo.items():
            if cod_m not in asesores_map and meta_val > 0:
                info = asesores_info.get(cod_m, {})
                asesores_map[cod_m] = {
                    "cod": cod_m,
                    "nombre": info.get("nombre") or f"Asesor {cod_m}",
                    "sede": info.get("sede") or "-",
                    "zona": info.get("zona") or "NORTE",
                    "estado": info.get("estado") or "ACTIVO",
                    "venta_usd": 0.0,
                    "costo_usd": 0.0,
                    "cuota_usd": meta_val,
                }

        # Calcular metricas individuales y agrupar por zona
        zonas_acc = {}
        asesores_por_zona = {}
        for a in asesores_map.values():
            v = a["venta_usd"]
            c = a["costo_usd"]
            q = a["cuota_usd"]
            if v == 0 and c == 0 and q == 0:
                continue
            mg_usd = v - c
            mg_pct = (mg_usd / v * 100.0) if v != 0 else 0.0
            av_pct = (v / q * 100.0) if q > 0 else 0.0
            a["margen_usd"] = mg_usd
            a["margen_pct"] = mg_pct
            a["avance_pct"] = av_pct

            z = a["zona"]
            if z not in zonas_acc:
                zonas_acc[z] = {"venta_usd": 0.0, "costo_usd": 0.0, "cuota_usd": 0.0}
                asesores_por_zona[z] = []
            zonas_acc[z]["venta_usd"] += v
            zonas_acc[z]["costo_usd"] += c
            zonas_acc[z]["cuota_usd"] += q
            asesores_por_zona[z].append(a)

        orden = {"CENTRO": 1, "NORTE": 2, "SUR": 3}
        zonas = []
        for z_name in sorted(zonas_acc.keys(), key=lambda x: orden.get(x, 99)):
            v = zonas_acc[z_name]["venta_usd"]
            c = zonas_acc[z_name]["costo_usd"]
            q = zonas_acc[z_name]["cuota_usd"]
            mg_usd = v - c
            mg_pct = (mg_usd / v * 100.0) if v != 0 else 0.0
            av_pct = (v / q * 100.0) if q > 0 else 0.0

            lista_z = sorted(
                asesores_por_zona[z_name],
                key=lambda x: (x["cod"] == "001", -x["venta_usd"], -x["cuota_usd"]),
            )
            zonas.append({
                "zona": z_name,
                "venta_usd": v,
                "costo_usd": c,
                "margen_usd": mg_usd,
                "cuota_usd": q,
                "dif_usd": v - q,
                "avance_pct": av_pct,
                "margen_pct": mg_pct,
                "asesores": lista_z,
            })

    return {
        "fecha_corte": fecha_corte,
        "mes_corte": mes_corte,
        "dia": {
            "ops": ops_dia,
            "venta_usd": venta_dia,
            "costo_usd": costo_dia,
            "margen_usd": margen_dia_usd,
            "margen_pct": margen_dia_pct,
        },
        "zonas": zonas,
        "alertas": [dict(a) for a in alertas_dia],
    }


def construir_html(data: dict) -> str:
    d = data["dia"]
    zonas = data["zonas"]
    alertas = data["alertas"]

    tot_v = sum(z["venta_usd"] for z in zonas)
    tot_c = sum(z.get("costo_usd", 0.0) for z in zonas)
    tot_q = sum(z["cuota_usd"] for z in zonas)
    tot_av = (tot_v / tot_q * 100.0) if tot_q > 0 else 0.0
    tot_dif = tot_v - tot_q
    tot_mg_pct = ((tot_v - tot_c) / tot_v * 100.0) if tot_v != 0 else 0.0

    mg_color = "#065f46" if d["margen_pct"] >= 35.0 else ("#92400e" if d["margen_pct"] >= 25.0 else "#9f1239")
    av_tot_color = "#065f46" if tot_av >= 100.0 else ("#92400e" if tot_av >= 80.0 else "#9f1239")
    dif_tot_color = "#065f46" if tot_dif >= 0 else "#9f1239"

    filas_zonas = ""
    for z in zonas:
        av_color = "#065f46" if z["avance_pct"] >= 100 else ("#92400e" if z["avance_pct"] >= 85 else "#9f1239")
        bar_color = "#074F69" if z["avance_pct"] >= 100 else ("#0284c7" if z["avance_pct"] >= 85 else "#be123c")
        dif_color = "#065f46" if z["dif_usd"] >= 0 else "#9f1239"
        bar_w = min(100, max(0, int(round(z["avance_pct"]))))
        filas_zonas += f"""
        <tr>
          <td style="padding:10px 12px;border-bottom:1px solid #e2e8f0;font-weight:700;color:#0f172a;letter-spacing:0.3px;">{z['zona']}</td>
          <td style="padding:10px 12px;border-bottom:1px solid #e2e8f0;text-align:right;color:#0f172a;font-variant-numeric:tabular-nums;">{fmt_usd0(z['venta_usd'])}</td>
          <td style="padding:10px 12px;border-bottom:1px solid #e2e8f0;text-align:right;color:#64748b;font-variant-numeric:tabular-nums;">{fmt_usd0(z['cuota_usd'])}</td>
          <td style="padding:10px 12px;border-bottom:1px solid #e2e8f0;text-align:right;font-variant-numeric:tabular-nums;">
            <div style="font-weight:700;color:{av_color};">{z['avance_pct']:.1f}%</div>
            <div style="width:76px;height:4px;background:#e2e8f0;border-radius:2px;margin:4px 0 0 auto;overflow:hidden;">
              <div style="width:{bar_w}%;height:4px;background:{bar_color};"></div>
            </div>
          </td>
          <td style="padding:10px 12px;border-bottom:1px solid #e2e8f0;text-align:right;font-weight:600;color:{dif_color};font-variant-numeric:tabular-nums;">{fmt_usd0(z['dif_usd'], signed=True)}</td>
          <td style="padding:10px 12px;border-bottom:1px solid #e2e8f0;text-align:right;font-weight:600;color:#334155;font-variant-numeric:tabular-nums;">{z['margen_pct']:.1f}%</td>
        </tr>"""

    filas_detalle_asesores = ""
    for z in zonas:
        filas_detalle_asesores += f"""
        <tr style="background:#eef2f6;">
          <td colspan="7" style="padding:7px 10px;font-size:11px;font-weight:700;color:#0f172a;text-transform:uppercase;letter-spacing:0.6px;border-top:1px solid #cbd5e1;border-bottom:1px solid #cbd5e1;">
            Zona {z['zona']} ({len(z['asesores'])} asesores)
          </td>
        </tr>"""
        for a in z["asesores"]:
            av_a_color = "#065f46" if a["avance_pct"] >= 100 else ("#92400e" if a["avance_pct"] >= 80 else "#9f1239")
            bar_a_color = "#074F69" if a["avance_pct"] >= 100 else ("#0284c7" if a["avance_pct"] >= 80 else "#be123c")
            bar_a_w = min(100, max(0, int(round(a["avance_pct"]))))
            meta_txt = fmt_usd0(a["cuota_usd"]) if a["cuota_usd"] > 0 else "-"
            av_cell = (
                f'<div style="font-weight:700;color:{av_a_color};">{a["avance_pct"]:.1f}%</div>'
                f'<div style="width:60px;height:3px;background:#e2e8f0;border-radius:2px;margin:3px 0 0 auto;overflow:hidden;">'
                f'<div style="width:{bar_a_w}%;height:3px;background:{bar_a_color};"></div></div>'
                if a["cuota_usd"] > 0 else '<span style="color:#94a3b8;">-</span>'
            )
            mg_txt = f'{a["margen_pct"]:.1f}%' if a["venta_usd"] > 0 else "-"
            tag_inact = (
                ' <span style="font-size:9px;padding:1px 5px;border-radius:3px;background:#fef2f2;color:#9f1239;border:1px solid #fecdd3;font-weight:700;">INACTIVO</span>'
                if a["estado"] == "INACTIVO" else ""
            )
            v_color = "#9f1239" if a["venta_usd"] < 0 else ("#64748b" if a["venta_usd"] == 0 else "#0f172a")
            filas_detalle_asesores += f"""
            <tr>
              <td style="padding:7px 10px;border-bottom:1px solid #f1f5f9;color:#0f172a;font-weight:600;">{a['nombre']}{tag_inact}</td>
              <td style="padding:7px 10px;border-bottom:1px solid #f1f5f9;color:#64748b;font-size:11px;">{a['sede']}</td>
              <td style="padding:7px 10px;border-bottom:1px solid #f1f5f9;text-align:right;color:#64748b;font-variant-numeric:tabular-nums;">{meta_txt}</td>
              <td style="padding:7px 10px;border-bottom:1px solid #f1f5f9;text-align:right;font-weight:700;color:{v_color};font-variant-numeric:tabular-nums;">{fmt_usd0(a['venta_usd'])}</td>
              <td style="padding:7px 10px;border-bottom:1px solid #f1f5f9;text-align:right;font-variant-numeric:tabular-nums;">{av_cell}</td>
              <td style="padding:7px 10px;border-bottom:1px solid #f1f5f9;text-align:right;color:#334155;font-variant-numeric:tabular-nums;">{fmt_usd0(a['margen_usd'])}</td>
              <td style="padding:7px 10px;border-bottom:1px solid #f1f5f9;text-align:right;font-weight:600;color:#334155;font-variant-numeric:tabular-nums;">{mg_txt}</td>
            </tr>"""

        sub_av_color = "#065f46" if z["avance_pct"] >= 100 else ("#92400e" if z["avance_pct"] >= 85 else "#9f1239")
        filas_detalle_asesores += f"""
        <tr style="background:#f8fafc;font-weight:700;">
          <td colspan="2" style="padding:7px 10px;border-bottom:1px solid #cbd5e1;font-size:11px;color:#334155;text-transform:uppercase;">Subtotal Zona {z['zona']}</td>
          <td style="padding:7px 10px;border-bottom:1px solid #cbd5e1;text-align:right;color:#475569;font-variant-numeric:tabular-nums;">{fmt_usd0(z['cuota_usd'])}</td>
          <td style="padding:7px 10px;border-bottom:1px solid #cbd5e1;text-align:right;color:#0f172a;font-variant-numeric:tabular-nums;">{fmt_usd0(z['venta_usd'])}</td>
          <td style="padding:7px 10px;border-bottom:1px solid #cbd5e1;text-align:right;color:{sub_av_color};font-variant-numeric:tabular-nums;">{z['avance_pct']:.1f}%</td>
          <td style="padding:7px 10px;border-bottom:1px solid #cbd5e1;text-align:right;color:#0f172a;font-variant-numeric:tabular-nums;">{fmt_usd0(z['margen_usd'])}</td>
          <td style="padding:7px 10px;border-bottom:1px solid #cbd5e1;text-align:right;color:#0f172a;font-variant-numeric:tabular-nums;">{z['margen_pct']:.1f}%</td>
        </tr>"""

    if alertas:
        filas_al = ""
        for a in alertas:
            filas_al += f"""
            <tr>
              <td style="padding:8px 10px;border-bottom:1px solid #f1f5f9;font-family:Consolas,monospace;font-size:11px;color:#334155;white-space:nowrap;">{a['doc']}</td>
              <td style="padding:8px 10px;border-bottom:1px solid #f1f5f9;color:#0f172a;font-weight:600;white-space:nowrap;">{a['vendedor']}</td>
              <td style="padding:8px 10px;border-bottom:1px solid #f1f5f9;color:#475569;">{a['cliente'][:36]}</td>
              <td style="padding:8px 10px;border-bottom:1px solid #f1f5f9;font-family:Consolas,monospace;font-size:11px;color:#334155;white-space:nowrap;">{a['codigo']}</td>
              <td style="padding:8px 10px;border-bottom:1px solid #f1f5f9;text-align:right;color:#0f172a;font-variant-numeric:tabular-nums;white-space:nowrap;">{fmt_usd(a['venta_usd'])}</td>
              <td style="padding:8px 10px;border-bottom:1px solid #f1f5f9;text-align:right;white-space:nowrap;">
                <span style="display:inline-block;padding:2px 7px;border-radius:3px;background:#fff1f2;color:#9f1239;font-weight:700;font-size:11px;border:1px solid #fecdd3;">{a['mg_pct']:.1f}%</span>
              </td>
            </tr>"""
        bloque_alertas = f"""
        <div style="margin-top:28px;">
          <div style="border-left:3px solid #9f1239;padding-left:10px;margin-bottom:10px;">
            <div style="font-size:12px;font-weight:700;color:#0f172a;text-transform:uppercase;letter-spacing:0.6px;">Control de Margen Critico (&lt; 10%)</div>
            <div style="font-size:11px;color:#64748b;margin-top:2px;">Operaciones facturadas en la fecha de corte por debajo del umbral minimo</div>
          </div>
          <table style="width:100%;border-collapse:collapse;font-size:12px;border-top:2px solid #0f172a;">
            <thead>
              <tr style="background:#f8fafc;">
                <th style="padding:8px 10px;text-align:left;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">Documento</th>
                <th style="padding:8px 10px;text-align:left;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">Asesor</th>
                <th style="padding:8px 10px;text-align:left;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">Cliente</th>
                <th style="padding:8px 10px;text-align:left;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">SKU</th>
                <th style="padding:8px 10px;text-align:right;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">Venta USD</th>
                <th style="padding:8px 10px;text-align:right;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">Margen</th>
              </tr>
            </thead>
            <tbody>{filas_al}</tbody>
          </table>
        </div>"""
    else:
        bloque_alertas = """
        <div style="margin-top:26px;padding:12px 14px;background:#f8fafc;border-left:3px solid #065f46;border-top:1px solid #e2e8f0;border-right:1px solid #e2e8f0;border-bottom:1px solid #e2e8f0;font-size:12px;color:#334155;">
          <strong style="color:#065f46;">Control de Margen:</strong> No se registraron operaciones comerciales por debajo de 10% en la fecha de corte.
        </div>"""

    return f"""
    <html>
      <body style="margin:0;padding:24px 12px;background:#f1f5f9;font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#1e293b;">
        <div style="max-width:820px;margin:0 auto;background:#ffffff;border:1px solid #cbd5e1;border-top:4px solid #074F69;">
          <table style="width:100%;border-collapse:collapse;background:#0f172a;color:#ffffff;">
            <tr>
              <td style="padding:20px 26px;">
                <div style="font-size:10px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase;color:#94a3b8;">TRACTO CAMIONES USA &middot; DIVISION REPUESTOS</div>
                <div style="font-size:19px;font-weight:700;margin-top:4px;letter-spacing:-0.2px;">Informe Ejecutivo de Facturacion y Margen</div>
              </td>
              <td style="padding:20px 26px;text-align:right;vertical-align:middle;white-space:nowrap;">
                <div style="font-size:10px;text-transform:uppercase;letter-spacing:1px;color:#94a3b8;">Fecha de Corte</div>
                <div style="font-size:15px;font-weight:700;color:#ffffff;margin-top:2px;">{data['fecha_corte']}</div>
              </td>
            </tr>
          </table>

          <table style="width:100%;border-collapse:collapse;border-bottom:1px solid #e2e8f0;background:#ffffff;">
            <tr>
              <td style="width:25%;padding:16px 20px;border-right:1px solid #e2e8f0;vertical-align:top;">
                <div style="font-size:10px;font-weight:700;color:#64748b;text-transform:uppercase;letter-spacing:0.6px;">Venta Neta Dia</div>
                <div style="font-size:20px;font-weight:700;color:#0f172a;margin-top:5px;font-variant-numeric:tabular-nums;">{fmt_usd(d['venta_usd'])}</div>
                <div style="font-size:11px;color:#64748b;margin-top:3px;">{d['ops']} lineas facturadas</div>
              </td>
              <td style="width:25%;padding:16px 20px;border-right:1px solid #e2e8f0;vertical-align:top;">
                <div style="font-size:10px;font-weight:700;color:#64748b;text-transform:uppercase;letter-spacing:0.6px;">Margen Dia</div>
                <div style="font-size:20px;font-weight:700;color:{mg_color};margin-top:5px;font-variant-numeric:tabular-nums;">{d['margen_pct']:.1f}%</div>
                <div style="font-size:11px;color:#64748b;margin-top:3px;">Utilidad: {fmt_usd(d['margen_usd'])}</div>
              </td>
              <td style="width:25%;padding:16px 20px;border-right:1px solid #e2e8f0;vertical-align:top;">
                <div style="font-size:10px;font-weight:700;color:#64748b;text-transform:uppercase;letter-spacing:0.6px;">Avance Cuota Mes</div>
                <div style="font-size:20px;font-weight:700;color:{av_tot_color};margin-top:5px;font-variant-numeric:tabular-nums;">{tot_av:.1f}%</div>
                <div style="font-size:11px;color:#64748b;margin-top:3px;">{fmt_usd0(tot_v)} / {fmt_usd0(tot_q)}</div>
              </td>
              <td style="width:25%;padding:16px 20px;vertical-align:top;">
                <div style="font-size:10px;font-weight:700;color:#64748b;text-transform:uppercase;letter-spacing:0.6px;">Alertas &lt; 10%</div>
                <div style="font-size:20px;font-weight:700;color:{'#9f1239' if len(alertas) else '#065f46'};margin-top:5px;font-variant-numeric:tabular-nums;">{len(alertas)} ops</div>
                <div style="font-size:11px;color:#64748b;margin-top:3px;">Solo venta comercial</div>
              </td>
            </tr>
          </table>

          <div style="padding:24px 26px;">
            <div style="border-left:3px solid #074F69;padding-left:10px;margin-bottom:12px;">
              <div style="font-size:12px;font-weight:700;color:#0f172a;text-transform:uppercase;letter-spacing:0.6px;">1. Cumplimiento de Cuotas por Zona (Periodo {data['mes_corte']})</div>
              <div style="font-size:11px;color:#64748b;margin-top:2px;">Facturacion neta acumulada de Repuestos vs. cuota mensual asignada</div>
            </div>

            <table style="width:100%;border-collapse:collapse;font-size:12px;border-top:2px solid #0f172a;">
              <thead>
                <tr style="background:#f8fafc;">
                  <th style="padding:9px 12px;text-align:left;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">Zona</th>
                  <th style="padding:9px 12px;text-align:right;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">Venta Acum.</th>
                  <th style="padding:9px 12px;text-align:right;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">Cuota Mes</th>
                  <th style="padding:9px 12px;text-align:right;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">% Avance</th>
                  <th style="padding:9px 12px;text-align:right;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">Diferencia</th>
                  <th style="padding:9px 12px;text-align:right;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">% Mg Mes</th>
                </tr>
              </thead>
              <tbody>
                {filas_zonas}
                <tr style="background:#f8fafc;border-top:2px solid #0f172a;font-weight:700;">
                  <td style="padding:10px 12px;color:#0f172a;text-transform:uppercase;font-size:11px;letter-spacing:0.4px;">Total Repuestos</td>
                  <td style="padding:10px 12px;text-align:right;color:#0f172a;font-variant-numeric:tabular-nums;">{fmt_usd0(tot_v)}</td>
                  <td style="padding:10px 12px;text-align:right;color:#475569;font-variant-numeric:tabular-nums;">{fmt_usd0(tot_q)}</td>
                  <td style="padding:10px 12px;text-align:right;color:{av_tot_color};font-variant-numeric:tabular-nums;">{tot_av:.1f}%</td>
                  <td style="padding:10px 12px;text-align:right;color:{dif_tot_color};font-variant-numeric:tabular-nums;">{fmt_usd0(tot_dif, signed=True)}</td>
                  <td style="padding:10px 12px;text-align:right;color:#0f172a;font-variant-numeric:tabular-nums;">{tot_mg_pct:.1f}%</td>
                </tr>
              </tbody>
            </table>

            <div style="margin-top:28px;">
              <div style="border-left:3px solid #074F69;padding-left:10px;margin-bottom:12px;">
                <div style="font-size:12px;font-weight:700;color:#0f172a;text-transform:uppercase;letter-spacing:0.6px;">2. Desempeno Individual por Asesor (Mayor a Menor Facturacion)</div>
                <div style="font-size:11px;color:#64748b;margin-top:2px;">Ranking acumulado del mes agrupado por zona comercial</div>
              </div>

              <table style="width:100%;border-collapse:collapse;font-size:12px;border-top:2px solid #0f172a;">
                <thead>
                  <tr style="background:#f8fafc;">
                    <th style="padding:8px 10px;text-align:left;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">Asesor Comercial</th>
                    <th style="padding:8px 10px;text-align:left;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">Sede</th>
                    <th style="padding:8px 10px;text-align:right;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">Meta Mes</th>
                    <th style="padding:8px 10px;text-align:right;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">Venta Neta</th>
                    <th style="padding:8px 10px;text-align:right;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">% Cumpl.</th>
                    <th style="padding:8px 10px;text-align:right;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">Margen USD</th>
                    <th style="padding:8px 10px;text-align:right;font-size:10px;font-weight:700;color:#475569;text-transform:uppercase;letter-spacing:0.5px;border-bottom:1px solid #cbd5e1;">% Mg</th>
                  </tr>
                </thead>
                <tbody>
                  {filas_detalle_asesores}
                </tbody>
              </table>
            </div>

            {bloque_alertas}
          </div>

          <div style="padding:14px 26px;background:#f8fafc;border-top:1px solid #e2e8f0;font-size:10px;color:#64748b;line-height:1.5;">
            <strong>Nota metodologica:</strong> Cifras expresadas en USD (sin IGV). Excluye transferencias y consumos internos de Tracto Camiones USA S.A.C. (RUC 20293774308).<br>
            Generado automaticamente por BI Analytics Repuestos &middot; {datetime.now().strftime('%Y-%m-%d %H:%M')}.
          </div>
        </div>
      </body>
    </html>
    """


def enviar_correo(asunto: str, html: str):
    cfg = cargar_config_correo()
    smtp_host = cfg.get("smtp_host", "smtp.office365.com")
    smtp_port = int(cfg.get("smtp_port", 587))
    smtp_user = cfg.get("smtp_user", "").strip()
    smtp_pass = cfg.get("smtp_pass", "").strip()
    para = [x.strip() for x in cfg.get("para", []) if x.strip()]
    cc = [x.strip() for x in cfg.get("cc", []) if x.strip()]

    if not smtp_user or not smtp_pass or not para:
        raise ValueError("Completa smtp_user, smtp_pass y para en config_reporte_correo.json")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = asunto
    msg["From"] = smtp_user
    msg["To"] = ", ".join(para)
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg.attach(MIMEText(html, "html", "utf-8"))

    todos = para + cc
    smtp_pass_clean = smtp_pass.replace(" ", "")
    if smtp_port == 465:
        with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=30) as server:
            server.login(smtp_user, smtp_pass_clean)
            server.sendmail(smtp_user, todos, msg.as_string())
    else:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=30) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(smtp_user, smtp_pass_clean)
            server.sendmail(smtp_user, todos, msg.as_string())
    return todos


def main():
    parser = argparse.ArgumentParser(description="Envia reporte diario de cuotas y margen a gerencia.")
    parser.add_argument("--fecha", default="", help="Fecha de corte YYYY-MM-DD (por defecto ultima disponible)")
    parser.add_argument("--preview", action="store_true", help="Guarda y abre vista previa HTML sin enviar correo")
    args = parser.parse_args()

    data = obtener_datos(args.fecha)
    html = construir_html(data)
    asunto = f"Informe Ejecutivo Repuestos | Cuotas y Margen ({data['fecha_corte']})"

    if args.preview:
        out = "preview_correo_gerencia.html"
        with open(out, "w", encoding="utf-8") as f:
            f.write(html)
        print(f"OK: Vista previa generada en {out}")
        webbrowser.open(os.path.abspath(out))
        return

    enviados = enviar_correo(asunto, html)
    print(f"OK: Correo enviado a {', '.join(enviados)} ({data['fecha_corte']})")


if __name__ == "__main__":
    main()