from datetime import datetime
import os
import re
import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException

from app_embudo.config import ASESORES_REPUESTOS, DB_CACHE
from app_embudo.core.settings import settings
from app_embudo.domains.embudo.service import filtrar_fecha as _filtrar_fecha
from app_embudo.domains.clientes.service import (
    _col_primera_disponible,
    _filtrar_scope_clientes,
    _mapa_asesores_repuestos,
    _preparar_df_clientes,
)

router = APIRouter(prefix="/api", tags=["clientes"])

_CACHE_CLI_ANALYTICS = {}
_CACHE_CLI_TTL_SEC = 300


@router.get("/clientes_analytics")
def get_clientes_analytics(
    periodo: str = "",
    ubi: str = "TODAS",
    zona: str = "",
    estado_asesor: str = "",
    asesor: str = "",
    dia: str = "",
    meses_hist: int = 6,
    aplicar_reglas: int = 1,
):
    import time as _t_cli
    _ck = (periodo, ubi, zona, estado_asesor, asesor, dia, meses_hist, aplicar_reglas)
    _hit = _CACHE_CLI_ANALYTICS.get(_ck)
    if _hit and (_t_cli.time() - _hit[0]) < _CACHE_CLI_TTL_SEC:
        return _hit[1]

    import sqlite3
    from app_embudo.core.business_rules import obtener_reglas_activas

    db_path = settings.db_cache
    if not os.path.exists(db_path):
        return {"ok": False, "error": "Base de datos no encontrada"}

    per_clean = (periodo or "").strip().replace("-", "_")
    meses_hist = max(3, min(12, int(meses_hist or 6)))
    usar_reglas = bool(int(aplicar_reglas))
    reglas_act = obtener_reglas_activas() if usar_reglas else {"clientes": [], "productos": []}

    conn = sqlite3.connect(db_path)
    try:
        rows_tbl = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'pedidos_%' ORDER BY name ASC"
        ).fetchall()
        tablas_all = [r[0] for r in rows_tbl if re.match(r"^pedidos_\d{4}_\d{2}$", r[0])]
        if not tablas_all:
            return {"ok": False, "error": "No hay tablas de pedidos disponibles"}

        es_historico = (per_clean == "HISTORICO")
        m_anio = re.match(r"^ANIO_(\d{4})$", per_clean)
        es_multi = es_historico or bool(m_anio)

        if es_historico:
            tablas_win = list(tablas_all)
            tabla_act = tablas_all[-1]
        elif m_anio:
            anio_sel = m_anio.group(1)
            tablas_anio = [t for t in tablas_all if t.startswith(f"pedidos_{anio_sel}_")]
            if tablas_anio:
                tablas_win = tablas_anio
                tabla_act = tablas_anio[-1]
            else:
                es_multi = False
                tabla_act = tablas_all[-1]
                per_clean = tabla_act.replace("pedidos_", "")
                idx_act = tablas_all.index(tabla_act)
                tablas_win = tablas_all[max(0, idx_act - meses_hist + 1): idx_act + 1]
        else:
            if not per_clean or f"pedidos_{per_clean}" not in tablas_all:
                tabla_act = tablas_all[-1]
                per_clean = tabla_act.replace("pedidos_", "")
            else:
                tabla_act = f"pedidos_{per_clean}"
            idx_act = tablas_all.index(tabla_act)
            tablas_win = tablas_all[max(0, idx_act - meses_hist + 1): idx_act + 1]

        periodos_win = [t.replace("pedidos_", "").replace("_", "-") for t in tablas_win]

        dfs_por_mes = {}
        for t, p_lbl in zip(tablas_win, periodos_win):
            raw = pd.read_sql_query(f"SELECT * FROM {t}", conn)
            prep = _preparar_df_clientes(raw, periodo_lbl=p_lbl, aplicar_reglas=usar_reglas, reglas_activas=reglas_act)
            prep = _filtrar_scope_clientes(prep, ubi=ubi, asesor=asesor, zona=zona, estado_asesor=estado_asesor)
            if (es_multi or t == tabla_act) and dia.strip():
                prep = _filtrar_fecha(prep, dia.strip())
            dfs_por_mes[p_lbl] = prep
    finally:
        conn.close()

    per_act_lbl = per_clean.replace("_", "-")
    if es_multi:
        dfs_validos = [d for d in dfs_por_mes.values() if not d.empty]
        df_act = pd.concat(dfs_validos, ignore_index=True) if dfs_validos else pd.DataFrame()
    else:
        df_act = dfs_por_mes.get(per_act_lbl, pd.DataFrame())

    ventas_mes_cli = {}
    ultima_fecha_cli = {}
    ruc_cli = {}
    ase_cli = {}
    zona_cli = {}
    ubi_cli = {}

    vistos_previos = set()
    set_mes_anterior = set()
    evolucion_retencion = []

    for p_lbl in periodos_win:
        d_m = dfs_por_mes.get(p_lbl, pd.DataFrame())
        if d_m.empty:
            evolucion_retencion.append({
                "periodo": p_lbl, "recurrente_usd": 0.0, "nuevo_usd": 0.0, "recuperado_usd": 0.0,
                "clientes_activos": 0, "retencion_pct": 0.0,
            })
            set_mes_anterior = set()
            continue

        g_m = d_m.groupby("Cli_Norm", as_index=False).agg(
            venta_usd=("Venta_Real_USD", "sum"),
            ult_dia=("Dia", "max"),
            ruc=("Ruc_Norm", "first"),
            ase=("Ase_Norm", "first"),
            zona=("Zona_Norm", "first"),
            ubi=("Ubi_Norm", "first"),
        )
        g_m_pos = g_m[g_m["venta_usd"] > 0].copy()
        activos_m = set(g_m_pos["Cli_Norm"].tolist())

        rec_usd = 0.0
        nvo_usd = 0.0
        rcp_usd = 0.0
        for _, r in g_m_pos.iterrows():
            cli = r["Cli_Norm"]
            v = float(r["venta_usd"])
            ventas_mes_cli.setdefault(cli, {})[p_lbl] = v
            if r["ult_dia"] and r["ult_dia"] > ultima_fecha_cli.get(cli, ""):
                ultima_fecha_cli[cli] = str(r["ult_dia"])
            if r["ruc"]:
                ruc_cli[cli] = str(r["ruc"])
            if r["ase"]:
                ase_cli[cli] = str(r["ase"])
            if r["zona"]:
                zona_cli[cli] = str(r["zona"])
            if r["ubi"]:
                ubi_cli[cli] = str(r["ubi"])

            if not vistos_previos:
                rec_usd += v
            elif cli in set_mes_anterior:
                rec_usd += v
            elif cli in vistos_previos:
                rcp_usd += v
            else:
                nvo_usd += v

        ret_pct = round((len(activos_m & set_mes_anterior) / len(set_mes_anterior) * 100), 1) if set_mes_anterior else 0.0
        evolucion_retencion.append({
            "periodo": p_lbl,
            "recurrente_usd": round(rec_usd, 2),
            "nuevo_usd": round(nvo_usd, 2),
            "recuperado_usd": round(rcp_usd, 2),
            "clientes_activos": len(activos_m),
            "retencion_pct": ret_pct,
        })
        vistos_previos.update(activos_m)
        set_mes_anterior = activos_m

    fecha_ref_str = ""
    if not df_act.empty and (df_act["Dia"] != "").any():
        fecha_ref_str = str(df_act["Dia"].max())
    else:
        fecha_ref_str = datetime.now().strftime("%Y-%m-%d")
    try:
        dt_ref = datetime.strptime(fecha_ref_str[:10], "%Y-%m-%d")
    except Exception:
        dt_ref = datetime.now()

    def _calc_recencia(cli_name):
        ult = ultima_fecha_cli.get(cli_name, "")
        if not ult or len(ult) < 10:
            return 999, "-"
        try:
            dt_u = datetime.strptime(ult[:10], "%Y-%m-%d")
            return max(0, (dt_ref - dt_u).days), ult[:10]
        except Exception:
            return 999, ult[:10]

    periodos_previos = periodos_win[:-1]
    prev_3m = periodos_previos[-3:] if periodos_previos else []

    matriz = []
    tot_venta_act = 0.0
    tot_costo_act = 0.0
    tot_pedidos_act = 0
    nuevos_cnt = 0
    recurrentes_cnt = 0

    if not df_act.empty:
        g_act = df_act.groupby("Cli_Norm", as_index=False).agg(
            venta_usd=("Venta_Real_USD", "sum"),
            costo_usd=("Costo_Real_USD", "sum"),
            pedidos=("Nro_Pedido", "nunique") if "Nro_Pedido" in df_act.columns else ("Venta_Real_USD", "count"),
            ult_dia=("Dia", "max"),
            ruc=("Ruc_Norm", "first"),
            ase=("Ase_Norm", "first"),
            zona=("Zona_Norm", "first"),
            ubi=("Ubi_Norm", "first"),
        )
        g_act = g_act[g_act["venta_usd"] > 0].sort_values("venta_usd", ascending=False).reset_index(drop=True)
        tot_venta_act = float(g_act["venta_usd"].sum())
        tot_costo_act = float(g_act["costo_usd"].sum())
        tot_pedidos_act = int(g_act["pedidos"].sum())

        acum_usd = 0.0
        for idx_r, r in g_act.iterrows():
            cli = r["Cli_Norm"]
            v = float(r["venta_usd"])
            c = float(r["costo_usd"])
            mg_usd = v - c
            mg_pct = round((mg_usd / v * 100), 2) if v > 0 else 0.0
            pct_part = (v / tot_venta_act * 100) if tot_venta_act > 0 else 0.0
            prev_acum_pct = (acum_usd / tot_venta_act * 100) if tot_venta_act > 0 else 0.0
            acum_usd += v
            pct_acum = (acum_usd / tot_venta_act * 100) if tot_venta_act > 0 else 0.0

            if prev_acum_pct < 80.0:
                clase = "A"
            elif prev_acum_pct < 95.0:
                clase = "B"
            else:
                clase = "C"

            hist_map = ventas_mes_cli.get(cli, {})
            spark = [round(float(hist_map.get(p, 0.0)), 2) for p in periodos_win]
            prev_vals = [float(hist_map.get(p, 0.0)) for p in prev_3m]
            prom_3m = (sum(prev_vals) / len(prev_vals)) if prev_vals else 0.0
            tuvo_prev = any(float(hist_map.get(p, 0.0)) > 0 for p in periodos_previos)

            if tuvo_prev:
                recurrentes_cnt += 1
            else:
                nuevos_cnt += 1

            var_3m = round(((v - prom_3m) / prom_3m * 100), 1) if prom_3m > 0 else None
            dias_rec, ult_f = _calc_recencia(cli)
            en_riesgo = bool((prom_3m >= 800 and var_3m is not None and var_3m <= -40.0) or (clase in ("A", "B") and dias_rec > 30))

            matriz.append({
                "rank": int(idx_r + 1),
                "clase_abc": clase,
                "cliente": cli,
                "ruc": str(r["ruc"] or ruc_cli.get(cli, "")),
                "asesor": str(r["ase"] or ase_cli.get(cli, "-")),
                "zona": str(r["zona"] or zona_cli.get(cli, "-")),
                "ubi": str(r["ubi"] or ubi_cli.get(cli, "-")),
                "venta_usd": round(v, 2),
                "costo_usd": round(c, 2),
                "margen_usd": round(mg_usd, 2),
                "margen_pct": mg_pct,
                "pedidos": int(r["pedidos"]),
                "pct_part": round(pct_part, 2),
                "pct_acum": round(pct_acum, 2),
                "prom_3m_usd": round(prom_3m, 2),
                "var_vs_3m_pct": var_3m,
                "dias_recencia": dias_rec,
                "ultima_compra": ult_f,
                "es_nuevo": not tuvo_prev,
                "en_riesgo": en_riesgo,
                "inactivo_mes": False,
                "spark_6m": spark,
            })

    activos_set = {m["cliente"] for m in matriz}
    silenciosos = []
    for cli, hist_map in ventas_mes_cli.items():
        if cli in activos_set:
            continue
        prev_vals = [float(hist_map.get(p, 0.0)) for p in prev_3m]
        prom_3m = (sum(prev_vals) / len(prev_vals)) if prev_vals else 0.0
        if prom_3m >= 1000.0:
            dias_rec, ult_f = _calc_recencia(cli)
            silenciosos.append({
                "rank": 0,
                "clase_abc": "R",
                "cliente": cli,
                "ruc": ruc_cli.get(cli, ""),
                "asesor": ase_cli.get(cli, "-"),
                "zona": zona_cli.get(cli, "-"),
                "ubi": ubi_cli.get(cli, "-"),
                "venta_usd": 0.0,
                "costo_usd": 0.0,
                "margen_usd": 0.0,
                "margen_pct": 0.0,
                "pedidos": 0,
                "pct_part": 0.0,
                "pct_acum": 100.0,
                "prom_3m_usd": round(prom_3m, 2),
                "var_vs_3m_pct": -100.0,
                "dias_recencia": dias_rec,
                "ultima_compra": ult_f,
                "es_nuevo": False,
                "en_riesgo": True,
                "inactivo_mes": True,
                "spark_6m": [round(float(hist_map.get(p, 0.0)), 2) for p in periodos_win],
            })
    silenciosos.sort(key=lambda x: x["prom_3m_usd"], reverse=True)

    pareto_a = [m for m in matriz if m["clase_abc"] == "A"]
    n_cli = len(matriz)
    tot_mg_act = tot_venta_act - tot_costo_act
    riesgo_todos = [m for m in matriz if m["en_riesgo"]] + silenciosos
    monto_riesgo = sum(max(0.0, r["prom_3m_usd"] - r["venta_usd"]) for r in riesgo_todos)

    kpis = {
        "periodo": per_act_lbl,
        "clientes_facturados": n_cli,
        "clientes_nuevos": nuevos_cnt,
        "clientes_recurrentes": recurrentes_cnt,
        "pareto_80_cant": len(pareto_a),
        "pareto_80_pct_clientes": round((len(pareto_a) / n_cli * 100), 1) if n_cli > 0 else 0.0,
        "ticket_promedio_usd": round((tot_venta_act / n_cli), 2) if n_cli > 0 else 0.0,
        "pedidos_prom_cliente": round((tot_pedidos_act / n_cli), 1) if n_cli > 0 else 0.0,
        "venta_total_usd": round(tot_venta_act, 2),
        "margen_total_usd": round(tot_mg_act, 2),
        "margen_ponderado_pct": round((tot_mg_act / tot_venta_act * 100), 2) if tot_venta_act > 0 else 0.0,
        "en_riesgo_cant": len(riesgo_todos),
        "en_riesgo_monto_usd": round(monto_riesgo, 2),
        "meta_mg_global_pct": 40.0,
        "promedio_venta_cli_usd": round((tot_venta_act / n_cli), 2) if n_cli > 0 else 0.0,
    }

    _res_cli_cache = {
        "ok": True,
        "periodos_ventana": periodos_win,
        "kpis": kpis,
        "evolucion_retencion": evolucion_retencion,
        "matriz_clientes": matriz,
        "clientes_silenciosos": silenciosos[:60],
    }
    _CACHE_CLI_ANALYTICS[_ck] = (_t_cli.time(), _res_cli_cache)
    return _res_cli_cache



@router.get("/cliente_radiografia")
def get_cliente_radiografia(cliente: str = "", periodo: str = "", meses_hist: int = 12, aplicar_reglas: int = 1):
    import sqlite3
    from app_embudo.core.business_rules import obtener_reglas_activas

    cli_target = (cliente or "").strip().upper()
    if not cli_target:
        return {"ok": False, "error": "Cliente requerido"}

    db_path = settings.db_cache
    if not os.path.exists(db_path):
        return {"ok": False, "error": "Base de datos no encontrada"}

    per_clean = (periodo or "").strip().replace("-", "_")
    meses_hist = max(6, min(12, int(meses_hist or 12)))
    usar_reglas = bool(int(aplicar_reglas))
    reglas_act = obtener_reglas_activas() if usar_reglas else {"clientes": [], "productos": []}

    conn = sqlite3.connect(db_path)
    try:
        rows_tbl = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'pedidos_%' ORDER BY name ASC"
        ).fetchall()
        tablas_all = [r[0] for r in rows_tbl if re.match(r"^pedidos_\d{4}_\d{2}$", r[0])]
        if not tablas_all:
            return {"ok": False, "error": "Sin tablas de pedidos"}

        if not per_clean or f"pedidos_{per_clean}" not in tablas_all:
            tabla_act = tablas_all[-1]
            per_clean = tabla_act.replace("pedidos_", "")
        else:
            tabla_act = f"pedidos_{per_clean}"

        idx_act = tablas_all.index(tabla_act)
        tablas_win = tablas_all[max(0, idx_act - meses_hist + 1): idx_act + 1]

        hist_mensual = []
        df_act_cli = pd.DataFrame()
        df_all_cli = []

        for t in tablas_win:
            p_lbl = t.replace("pedidos_", "").replace("_", "-")
            raw = pd.read_sql_query(f"SELECT * FROM {t}", conn)
            prep = _preparar_df_clientes(raw, periodo_lbl=p_lbl, aplicar_reglas=usar_reglas, reglas_activas=reglas_act)
            sub = prep[prep["Cli_Norm"].str.upper() == cli_target].copy()
            if t == tabla_act:
                df_act_cli = sub
            if not sub.empty:
                df_all_cli.append(sub)
                v = float(sub["Venta_Real_USD"].sum())
                c = float(sub["Costo_Real_USD"].sum())
                n_p = int(sub["Nro_Pedido"].nunique()) if "Nro_Pedido" in sub.columns else len(sub)
                hist_mensual.append({
                    "periodo": p_lbl,
                    "venta_usd": round(v, 2),
                    "margen_pct": round(((v - c) / v * 100), 1) if v > 0 else 0.0,
                    "pedidos": n_p,
                })
            else:
                hist_mensual.append({"periodo": p_lbl, "venta_usd": 0.0, "margen_pct": 0.0, "pedidos": 0})
    finally:
        conn.close()

    df_tot = pd.concat(df_all_cli, ignore_index=True) if df_all_cli else pd.DataFrame()
    if df_tot.empty:
        return {"ok": False, "error": "No se encontro historial de Repuestos para este cliente"}

    v_per = float(df_act_cli["Venta_Real_USD"].sum()) if not df_act_cli.empty else 0.0
    c_per = float(df_act_cli["Costo_Real_USD"].sum()) if not df_act_cli.empty else 0.0
    mg_per = v_per - c_per
    ped_per = int(df_act_cli["Nro_Pedido"].nunique()) if (not df_act_cli.empty and "Nro_Pedido" in df_act_cli.columns) else 0
    v_12m = float(df_tot["Venta_Real_USD"].sum())
    ult_compra = str(df_tot["Dia"].max()) if (df_tot["Dia"] != "").any() else "-"

    base_sku = df_act_cli if (not df_act_cli.empty and v_per > 0) else df_tot
    col_sku = _col_primera_disponible(base_sku, ["Codigo_Repuesto", "Cod_Producto", "Item_Codigo", "Codigo_Producto", "SKU", "Item", "Articulo"])
    col_desc = _col_primera_disponible(base_sku, ["Descripcion_Repuesto", "Descripcion", "Item_Descripcion", "Producto_Nombre", "Nombre_Producto"])
    top_skus = []
    if col_sku:
        base_sku = base_sku.copy()
        base_sku["_sku"] = base_sku[col_sku].fillna("-").astype(str).str.strip()
        base_sku["_desc"] = base_sku[col_desc].fillna("").astype(str).str.strip() if col_desc else ""
        g_sku = base_sku.groupby(["_sku", "_desc"], as_index=False).agg(
            venta_usd=("Venta_Real_USD", "sum"),
            costo_usd=("Costo_Real_USD", "sum"),
            veces=("Nro_Pedido", "nunique") if "Nro_Pedido" in base_sku.columns else ("Venta_Real_USD", "count"),
        )
        g_sku = g_sku[g_sku["venta_usd"] > 0].sort_values("venta_usd", ascending=False).head(8)
        for _, rs in g_sku.iterrows():
            vs = float(rs["venta_usd"])
            cs = float(rs["costo_usd"])
            top_skus.append({
                "sku": rs["_sku"],
                "descripcion": rs["_desc"] or "-",
                "venta_usd": round(vs, 2),
                "margen_pct": round(((vs - cs) / vs * 100), 1) if vs > 0 else 0.0,
                "veces": int(rs["veces"]),
            })

    pend_list = []
    if not df_act_cli.empty and "Estatus_Pedido_Embudo" in df_act_cli.columns and "Nro_Pedido" in df_act_cli.columns:
        df_p = df_act_cli[df_act_cli["Estatus_Pedido_Embudo"] == "PENDIENTE_DE_FACTURAR"]
        if not df_p.empty:
            gp = df_p.groupby("Nro_Pedido", as_index=False).agg(
                fecha=("Dia", "max"),
                monto_usd=("Monto_Ped_USD", "sum"),
            ).sort_values("monto_usd", ascending=False).head(8)
            for _, rp in gp.iterrows():
                pend_list.append({
                    "nro_pedido": str(rp["Nro_Pedido"]),
                    "fecha": str(rp["fecha"]),
                    "monto_usd": round(float(rp["monto_usd"]), 2),
                })

    nc_cnt = 0
    if not df_act_cli.empty and "Cantidad_NC_Real" in df_act_cli.columns:
        nc_cnt = int((pd.to_numeric(df_act_cli["Cantidad_NC_Real"], errors="coerce").fillna(0).abs() > 0).sum())

    resumen = {
        "cliente": str(df_tot["Cli_Norm"].iloc[-1]),
        "ruc": str(df_tot["Ruc_Norm"].replace("", pd.NA).dropna().iloc[-1]) if df_tot["Ruc_Norm"].replace("", pd.NA).dropna().any() else "-",
        "asesor": str(df_tot["Ase_Norm"].replace("", pd.NA).dropna().iloc[-1]) if df_tot["Ase_Norm"].replace("", pd.NA).dropna().any() else "-",
        "zona": str(df_tot["Zona_Norm"].replace("", pd.NA).dropna().iloc[-1]) if df_tot["Zona_Norm"].replace("", pd.NA).dropna().any() else "-",
        "ubi": str(df_tot["Ubi_Norm"].replace("", pd.NA).dropna().iloc[-1]) if df_tot["Ubi_Norm"].replace("", pd.NA).dropna().any() else "-",
        "venta_periodo_usd": round(v_per, 2),
        "margen_periodo_usd": round(mg_per, 2),
        "margen_periodo_pct": round((mg_per / v_per * 100), 2) if v_per > 0 else 0.0,
        "pedidos_periodo": ped_per,
        "pendientes_periodo": len(pend_list),
        "nc_items_periodo": nc_cnt,
        "venta_12m_usd": round(v_12m, 2),
        "ultima_compra": ult_compra,
        "skus_fuente": "Periodo actual" if (not df_act_cli.empty and v_per > 0) else "Acumulado 12M",
    }

    # Historial de facturas y repuestos desde velocimetro_oficial_detalle
    facturas_hist = []
    try:
        import sqlite3
        ruc_vals = df_tot["Ruc_Norm"].replace("", pd.NA).dropna()
        ruc_cli = str(ruc_vals.iloc[-1]).strip() if len(ruc_vals) > 0 else ""
        with sqlite3.connect(DB_CACHE, timeout=5) as c_fh:
            c_fh.row_factory = sqlite3.Row
            has_det = c_fh.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='velocimetro_oficial_detalle'"
            ).fetchone()
            if has_det:
                cols_det = {r[1] for r in c_fh.execute("PRAGMA table_info(velocimetro_oficial_detalle)").fetchall()}
                qty_expr = "COALESCE(cantidad, 1)" if "cantidad" in cols_det else "1"
                doc_expr = "COALESCE(doc_fiscal, '')" if "doc_fiscal" in cols_det else "''"
                if ruc_cli and ruc_cli != "-":
                    rows_fh = c_fh.execute(
                        f"""
                        SELECT substr(CAST(fecha AS TEXT), 1, 10) AS fecha,
                               COALESCE(tipo_comprobante, '') AS tipo_comprobante,
                               COALESCE(comprobante, '') AS comprobante,
                               {doc_expr} AS doc_fiscal,
                               COALESCE(vendedor, '') AS vendedor,
                               COALESCE(codigo_repuesto, '') AS codigo_repuesto,
                               COALESCE(descripcion_repuesto, '') AS descripcion_repuesto,
                               {qty_expr} AS cantidad,
                               COALESCE(venta_neta_usd, 0) AS venta_neta_usd,
                               COALESCE(costo_usd, 0) AS costo_usd
                        FROM velocimetro_oficial_detalle
                        WHERE TRIM(COALESCE(cliente_ruc, '')) = ?
                           OR UPPER(TRIM(COALESCE(cliente_nombre, ''))) = UPPER(TRIM(?))
                        ORDER BY fecha DESC, comprobante DESC
                        LIMIT 1500
                        """,
                        (ruc_cli, cliente),
                    ).fetchall()
                else:
                    rows_fh = c_fh.execute(
                        f"""
                        SELECT substr(CAST(fecha AS TEXT), 1, 10) AS fecha,
                               COALESCE(tipo_comprobante, '') AS tipo_comprobante,
                               COALESCE(comprobante, '') AS comprobante,
                               {doc_expr} AS doc_fiscal,
                               COALESCE(vendedor, '') AS vendedor,
                               COALESCE(codigo_repuesto, '') AS codigo_repuesto,
                               COALESCE(descripcion_repuesto, '') AS descripcion_repuesto,
                               {qty_expr} AS cantidad,
                               COALESCE(venta_neta_usd, 0) AS venta_neta_usd,
                               COALESCE(costo_usd, 0) AS costo_usd
                        FROM velocimetro_oficial_detalle
                        WHERE UPPER(TRIM(COALESCE(cliente_nombre, ''))) = UPPER(TRIM(?))
                        ORDER BY fecha DESC, comprobante DESC
                        LIMIT 1500
                        """,
                        (cliente,),
                    ).fetchall()

                fac_map = {}
                for rf in rows_fh:
                    doc_key = (rf["fecha"], rf["tipo_comprobante"], rf["comprobante"])
                    if doc_key not in fac_map:
                        fac_map[doc_key] = {
                            "fecha": rf["fecha"],
                            "doc": f"{rf['tipo_comprobante']} {rf['doc_fiscal']}".strip() if str(rf['doc_fiscal'] or "").strip() else f"{rf['tipo_comprobante']} #{rf['comprobante']}".strip(),
                            "vendedor": rf["vendedor"],
                            "venta_usd": 0.0,
                            "costo_usd": 0.0,
                            "items": [],
                        }
                    v_it = float(rf["venta_neta_usd"] or 0.0)
                    c_it = float(rf["costo_usd"] or 0.0)
                    q_it = float(rf["cantidad"] or 1.0)
                    p_unit = (v_it / q_it) if q_it != 0 else v_it
                    mg_it = ((v_it - c_it) / v_it * 100.0) if v_it != 0 else 0.0

                    fac_map[doc_key]["venta_usd"] += v_it
                    fac_map[doc_key]["costo_usd"] += c_it
                    fac_map[doc_key]["items"].append({
                        "codigo": rf["codigo_repuesto"],
                        "descripcion": rf["descripcion_repuesto"],
                        "cantidad": round(q_it, 2),
                        "p_unit": round(p_unit, 2),
                        "venta_usd": round(v_it, 2),
                        "margen_pct": round(mg_it, 1),
                    })

                for fobj in fac_map.values():
                    vt = fobj["venta_usd"]
                    ct = fobj["costo_usd"]
                    fobj["venta_usd"] = round(vt, 2)
                    fobj["costo_usd"] = round(ct, 2)
                    fobj["margen_pct"] = round(((vt - ct) / vt * 100.0), 1) if vt != 0 else 0.0
                    fobj["items_count"] = len(fobj["items"])
                    facturas_hist.append(fobj)
                facturas_hist = facturas_hist[:150]
    except Exception as _e_fh:
        print("Aviso facturas_hist:", _e_fh)

    # Datos maestros de contacto desde clientes_maestro
    contacto_cli = {"telefono": "", "celular": "", "correo": "", "direccion": ""}
    try:
        import sqlite3
        ruc_vals_c = df_tot["Ruc_Norm"].replace("", pd.NA).dropna()
        ruc_c = str(ruc_vals_c.iloc[-1]).strip() if len(ruc_vals_c) > 0 else ""
        if ruc_c and ruc_c != "-":
            with sqlite3.connect(DB_CACHE, timeout=5) as c_cm:
                c_cm.row_factory = sqlite3.Row
                has_cm = c_cm.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='clientes_maestro'"
                ).fetchone()
                if has_cm:
                    rcm = c_cm.execute(
                        "SELECT telefono, celular, correo, direccion FROM clientes_maestro WHERE ruc = ?",
                        (ruc_c,),
                    ).fetchone()
                    if rcm:
                        contacto_cli = {
                            "telefono": str(rcm["telefono"] or "").strip(),
                            "celular": str(rcm["celular"] or "").strip(),
                            "correo": str(rcm["correo"] or "").strip(),
                            "direccion": str(rcm["direccion"] or "").strip(),
                        }
    except Exception as _e_cm:
        print("Aviso clientes_maestro:", _e_cm)

    return {
        "ok": True,
        "resumen": resumen,
        "historico_mensual": hist_mensual,
        "top_skus": top_skus,
        "facturas_hist": facturas_hist,
        "contacto": contacto_cli,
        "pendientes": pend_list,
    }



@router.get("/clientes_inactivos")
def get_clientes_inactivos(
    dias: int = 30,
    dias_max: int = 0,
    ubi: str = "",
    zona: str = "",
    asesor: str = "",
    limit: int = 300,
):
    import sqlite3
    from datetime import datetime
    from app_embudo.config import ASESORES_REPUESTOS

    dias = max(1, min(int(dias or 30), 365))
    limit = max(10, min(int(limit or 300), 2000))
    hoy = datetime.now().date()

    ubi_u = (ubi or "").strip().upper()
    zona_u = (zona or "").strip().upper()
    ase_u = (asesor or "").strip().upper()

    # Filtrar siempre solo por ASESORES_REPUESTOS (excluye talleres y otros)
    cods_permitidos = set()
    filtrar_por_cods = True

    if filtrar_por_cods:
        for cod, info in ASESORES_REPUESTOS.items():
            u_info = str(info.get("ubi", "")).strip().upper()
            z_info = str(info.get("zona", "")).strip().upper()
            n_info = str(info.get("nombre", "")).strip().upper()
            c_norm = str(cod).strip().zfill(3) if str(cod).strip().isdigit() else str(cod).strip()

            if ubi_u and ubi_u not in ("TODOS", "ALL") and u_info != ubi_u:
                continue
            if zona_u and zona_u not in ("TODAS", "TODOS", "ALL") and z_info != zona_u:
                continue
            if ase_u and ase_u not in ("TODOS", "ALL"):
                if ase_u not in n_info and ase_u != c_norm and ase_u != str(cod).strip().upper():
                    continue
            cods_permitidos.add(c_norm)
            if c_norm.isdigit():
                cods_permitidos.add(str(int(c_norm)))

    with sqlite3.connect(DB_CACHE, timeout=5) as con:
        con.row_factory = sqlite3.Row
        has_cm = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='clientes_maestro'"
        ).fetchone()

        join_cm = """
            LEFT JOIN clientes_maestro cm
              ON TRIM(COALESCE(d.cliente_ruc, '')) = cm.ruc
        """ if has_cm else ""
        cols_cm = """
            COALESCE(cm.telefono, '') AS telefono,
            COALESCE(cm.celular, '') AS celular,
            COALESCE(cm.correo, '') AS correo,
            COALESCE(cm.direccion, '') AS direccion
        """ if has_cm else """
            '' AS telefono, '' AS celular, '' AS correo, '' AS direccion
        """

        where_extra = ""
        params = []
        if filtrar_por_cods:
            if not cods_permitidos:
                return {
                    "ok": True,
                    "dias": dias,
                    "total_clientes": 0,
                    "monto_2026_usd": 0.0,
                    "items": [],
                }
            ph = ",".join("?" for _ in cods_permitidos)
            where_extra = f"AND TRIM(COALESCE(CAST(d.id_vendedor AS TEXT), '')) IN ({ph})"
            params.extend(sorted(cods_permitidos))

        rows = con.execute(
            f"""
            SELECT
                TRIM(COALESCE(d.cliente_ruc, '')) AS ruc,
                MAX(TRIM(COALESCE(d.cliente_nombre, ''))) AS cliente,
                MAX(TRIM(COALESCE(d.vendedor, ''))) AS ultimo_asesor,
                MAX(substr(CAST(d.fecha AS TEXT), 1, 10)) AS ultima_compra,
                COUNT(DISTINCT d.comprobante) AS facturas_2026,
                ROUND(SUM(COALESCE(d.venta_neta_usd, 0)), 2) AS venta_2026_usd,
                {cols_cm}
            FROM velocimetro_oficial_detalle d
            {join_cm}
            WHERE TRIM(COALESCE(d.cliente_nombre, '')) <> ''
              {where_extra}
            GROUP BY CASE
                WHEN TRIM(COALESCE(d.cliente_ruc, '')) <> '' THEN TRIM(d.cliente_ruc)
                ELSE UPPER(TRIM(d.cliente_nombre))
            END
            HAVING SUM(COALESCE(d.venta_neta_usd, 0)) > 0
            ORDER BY venta_2026_usd DESC
            """,
            params,
        ).fetchall()

    out = []
    for r in rows:
        ult = str(r["ultima_compra"] or "").strip()
        if not ult:
            continue
        try:
            d_ult = datetime.strptime(ult[:10], "%Y-%m-%d").date()
            diff = (hoy - d_ult).days
        except Exception:
            continue
        if diff >= dias and (dias_max <= 0 or diff < dias_max):
            out.append({
                "ruc": r["ruc"] or "-",
                "cliente": r["cliente"],
                "asesor": r["ultimo_asesor"] or "-",
                "ultima_compra": ult,
                "dias_sin_compra": diff,
                "facturas_2026": int(r["facturas_2026"] or 0),
                "venta_2026_usd": round(float(r["venta_2026_usd"] or 0.0), 2),
                "telefono": str(r["telefono"] or "").strip(),
                "celular": str(r["celular"] or "").strip(),
                "correo": str(r["correo"] or "").strip(),
                "direccion": str(r["direccion"] or "").strip(),
            })

    total_en_riesgo = len(out)
    monto_total = round(sum(x["venta_2026_usd"] for x in out), 2)
    return {
        "ok": True,
        "dias": dias,
        "total_clientes": total_en_riesgo,
        "monto_2026_usd": monto_total,
        "items": out[:limit],
    }
