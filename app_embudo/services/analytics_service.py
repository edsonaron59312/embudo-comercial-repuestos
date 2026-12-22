import sqlite3
import numpy as np
import pandas as pd

from app_embudo.config import ASESORES_REPUESTOS, DB_CACHE, DIAS_VIGENCIA_COT
from app_embudo.core.business_rules import (
    aplicar_exclusion_clientes,
    aplicar_exclusion_productos,
    obtener_reglas_activas,
)
from app_embudo.core.data_loader import (
    etiqueta_cotizador,
    nombre_cotizador_corto,
    obtener_historico_seguro,
)


def mapa_unicos_rapido(keys, values, sep=", ", limit=5):
    acc = {}
    for k, v in zip(keys, values):
        if v is None or (isinstance(v, float) and np.isnan(v)):
            continue
        sv = str(v).strip()
        if not sv:
            continue
        lst = acc.get(k)
        if lst is None:
            acc[k] = [sv]
        elif len(lst) < limit and sv not in lst:
            lst.append(sv)
    return {k: sep.join(v) for k, v in acc.items()}


def first_valid(series):
    s = series.dropna()
    return s.iloc[0] if len(s) > 0 else None


def join_unique(series, sep=", ", limit=5):
    vals = [str(x).strip() for x in series.dropna().unique() if str(x).strip() != ""]
    return sep.join(vals[:limit]) if vals else None


def clean_records(df):
    if df.empty:
        return []
    return df.replace({np.nan: None}).to_dict(orient="records")


def aplicar_filtros_estructurales(df, ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, col_asesor):
    if df.empty:
        return df
    m = pd.Series(True, index=df.index)
    if ubi_f and "Ubi_Asesor" in df.columns:
        m &= df["Ubi_Asesor"] == ubi_f
    if zona_f and "Zona_Asesor" in df.columns:
        m &= df["Zona_Asesor"] == zona_f
    if estado_ase_f and "Estado_Asesor" in df.columns:
        m &= df["Estado_Asesor"] == estado_ase_f
    if linea_f and "Linea_Producto" in df.columns:
        m &= df["Linea_Producto"] == linea_f
    if asesor_f:
        af = str(asesor_f).strip()
        af_cod = af.zfill(3) if af.isdigit() else af
        if col_asesor in df.columns and "Cod_Asesor_Norm" in df.columns:
            m &= (df[col_asesor] == af) | (df["Cod_Asesor_Norm"] == af_cod)
        elif col_asesor in df.columns:
            m &= df[col_asesor] == af
        elif "Cod_Asesor_Norm" in df.columns:
            m &= df["Cod_Asesor_Norm"] == af_cod
    if usuario_f and "Usuario_Creador" in df.columns:
        m &= df["Usuario_Creador"] == usuario_f
    return df[m]


def _hora_int_segura(df):
    if "Hora_Int" in df.columns:
        h = pd.to_numeric(df["Hora_Int"], errors="coerce")
        if h.between(7, 20).any():
            return h
    for col in ("Fecha_Pedido", "Fecha_Documento", "Fecha_Creacion", "Fecha_Cotizacion"):
        if col in df.columns:
            dt = pd.to_datetime(df[col], errors="coerce")
            h = dt.dt.hour
            if h.between(7, 20).any():
                return h
    return pd.Series(-1, index=df.index)


def _serie_tiene_pedido_cot(df):
    if "Tiene_Pedido" in df.columns:
        return df["Tiene_Pedido"].astype(str).str.strip().str.upper().isin(["SI", "1", "TRUE"])
    return pd.Series(False, index=df.index)


def _serie_tiene_factura(df):
    if "Tiene_Factura" in df.columns:
        return df["Tiene_Factura"].astype(str).str.strip().str.upper().isin(["SI", "1", "TRUE"])
    for col in ("Nro_Factura", "Facturas_Vinculadas"):
        if col in df.columns:
            s = df[col].astype(str).str.strip()
            return df[col].notna() & (s != "") & (~s.str.lower().isin(["nan", "none", "null", "0", "-"]))
    if "Estatus_Embudo" in df.columns:
        return df["Estatus_Embudo"].astype(str).str.upper().str.contains("FACTUR", na=False)
    for col in ("Monto_Facturado_Neto_USD", "Monto_Facturado_USD", "Monto_Neto_Efectivo_USD"):
        if col in df.columns:
            return pd.to_numeric(df[col], errors="coerce").fillna(0) > 0
    return pd.Series(False, index=df.index)


def construir_matriz_horas(df_act, key_col, label_col, sub_col=None, df_ped=None):
    has_c = df_act is not None and not df_act.empty and key_col in df_act.columns
    has_p = df_ped is not None and not df_ped.empty and key_col in df_ped.columns and "Nro_Pedido" in df_ped.columns
    if not has_c and not has_p:
        return []

    tot_map = {}
    celdas = {}

    if has_c:
        sub = df_act[df_act[key_col].notna()].copy()
        if not sub.empty:
            agg_tot = {
                "label": (label_col, "first"),
                "total_cots": ("Nro_Cotizacion", "nunique"),
                "total_usd": ("Monto_Cotizado_Neto_USD", "sum"),
            }
            if sub_col and sub_col in sub.columns:
                agg_tot["sub"] = (sub_col, "first")
            tot = sub.groupby(key_col, as_index=False, sort=False).agg(**agg_tot)
            for row in tot.itertuples(index=False):
                k = getattr(row, key_col)
                tot_map[k] = {
                    "id": str(k),
                    "label": str(row.label),
                    "sub": str(getattr(row, "sub", "")) if sub_col else "",
                    "total_cots": int(row.total_cots),
                    "total_usd": round(float(row.total_usd), 2),
                    "total_peds": 0,
                    "total_facs": 0,
                }
            sub_h = sub[(sub["Hora_Int"] >= 7) & (sub["Hora_Int"] <= 20)]
            if not sub_h.empty:
                gh = sub_h.groupby([key_col, "Hora_Int"], as_index=False, sort=False).agg(
                    cots=("Nro_Cotizacion", "nunique"),
                    usd=("Monto_Cotizado_Neto_USD", "sum"),
                )
                for k, h, c, u in zip(gh[key_col], gh["Hora_Int"], gh["cots"], gh["usd"]):
                    celdas.setdefault(k, {})[str(int(h))] = [int(c), round(float(u), 2), 0, 0]

    peds_por_hora_ok = False
    if has_p:
        sub_p = df_ped[df_ped[key_col].notna()].copy()
        if not sub_p.empty:
            sub_p["_es_fac"] = _serie_tiene_factura(sub_p)
            tp = sub_p.groupby(key_col, as_index=False, sort=False).agg(peds=("Nro_Pedido", "nunique"))
            sub_pf = sub_p[sub_p["_es_fac"]]
            tf_map = {}
            if not sub_pf.empty:
                tf = sub_pf.groupby(key_col, as_index=False, sort=False).agg(facs=("Nro_Pedido", "nunique"))
                tf_map = dict(zip(tf[key_col], tf["facs"]))

            label_p_col = next(
                (c for c in (label_col, "Asesor_Ped", "Asesor_Pedido", "Asesor_Cotizo", "Cotizador_Label", "Cotizador_Nombre") if c in sub_p.columns),
                key_col,
            )
            lbl_p_map = sub_p.groupby(key_col, sort=False)[label_p_col].first().to_dict()
            for k, p in zip(tp[key_col], tp["peds"]):
                f_cnt = int(tf_map.get(k, 0))
                if k not in tot_map:
                    tot_map[k] = {
                        "id": str(k),
                        "label": str(lbl_p_map.get(k, k)),
                        "sub": "",
                        "total_cots": 0,
                        "total_usd": 0.0,
                        "total_peds": int(p),
                        "total_facs": f_cnt,
                    }
                else:
                    tot_map[k]["total_peds"] = int(p)
                    tot_map[k]["total_facs"] = f_cnt

            sub_p["_h_int"] = _hora_int_segura(sub_p)
            sub_ph = sub_p[(sub_p["_h_int"] >= 7) & (sub_p["_h_int"] <= 20)]
            if not sub_ph.empty:
                peds_por_hora_ok = True
                gph = sub_ph.groupby([key_col, "_h_int"], as_index=False, sort=False).agg(peds=("Nro_Pedido", "nunique"))
                for k, h, p in zip(gph[key_col], gph["_h_int"], gph["peds"]):
                    slot = celdas.setdefault(k, {}).setdefault(str(int(h)), [0, 0.0, 0, 0])
                    slot[2] = int(p)
                sub_phf = sub_ph[sub_ph["_es_fac"]]
                if not sub_phf.empty:
                    gphf = sub_phf.groupby([key_col, "_h_int"], as_index=False, sort=False).agg(facs=("Nro_Pedido", "nunique"))
                    for k, h, fc in zip(gphf[key_col], gphf["_h_int"], gphf["facs"]):
                        slot = celdas.setdefault(k, {}).setdefault(str(int(h)), [0, 0.0, 0, 0])
                        slot[3] = int(fc)

    # Respaldo horario si los pedidos en ERP no traen hora exacta
    if not peds_por_hora_ok and has_c:
        sub = df_act[df_act[key_col].notna()].copy()
        sub_h_base = sub[(sub["Hora_Int"] >= 7) & (sub["Hora_Int"] <= 20)]
        sub_hc = sub_h_base[_serie_tiene_pedido_cot(sub_h_base)]
        if not sub_hc.empty:
            ghc = sub_hc.groupby([key_col, "Hora_Int"], as_index=False, sort=False).agg(peds=("Nro_Cotizacion", "nunique"))
            for k, h, p in zip(ghc[key_col], ghc["Hora_Int"], ghc["peds"]):
                slot = celdas.setdefault(k, {}).setdefault(str(int(h)), [0, 0.0, 0, 0])
                slot[2] = int(p)
        sub_hf = sub_h_base[_serie_tiene_factura(sub_h_base)]
        if not sub_hf.empty:
            ghf = sub_hf.groupby([key_col, "Hora_Int"], as_index=False, sort=False).agg(facs=("Nro_Cotizacion", "nunique"))
            for k, h, fc in zip(ghf[key_col], ghf["Hora_Int"], ghf["facs"]):
                slot = celdas.setdefault(k, {}).setdefault(str(int(h)), [0, 0.0, 0, 0])
                slot[3] = int(fc)

    filas = []
    for k, info in tot_map.items():
        info["horas"] = celdas.get(k, {})
        filas.append(info)
    filas.sort(key=lambda r: (r["total_cots"], r["total_peds"], r["total_usd"]), reverse=True)
    return filas


def construir_matriz_tiempo(df_act_scope, key_col, label_col, sub_col=None, modo_mes=False, df_ped_scope=None):
    col_eje = "Mes" if modo_mes else "Dia"
    len_esperada = 7 if modo_mes else 10

    has_c = df_act_scope is not None and not df_act_scope.empty and key_col in df_act_scope.columns and col_eje in df_act_scope.columns
    has_p = df_ped_scope is not None and not df_ped_scope.empty and key_col in df_ped_scope.columns and "Nro_Pedido" in df_ped_scope.columns

    if not has_c and not has_p:
        return {"modo": "mes" if modo_mes else "dia", "eje": [], "filas": []}

    eje_set = set()
    tot_map = {}
    celdas = {}

    if has_c:
        sub = df_act_scope[df_act_scope[key_col].notna()].copy()
        if not sub.empty:
            eje_c = [str(d) for d in sub[col_eje].dropna().unique().tolist() if len(str(d)) == len_esperada]
            eje_set.update(eje_c)
            agg_tot = {
                "label": (label_col, "first"),
                "total_cots": ("Nro_Cotizacion", "nunique"),
                "total_usd": ("Monto_Cotizado_Neto_USD", "sum"),
            }
            if sub_col and sub_col in sub.columns:
                agg_tot["sub"] = (sub_col, "first")
            tot = sub.groupby(key_col, as_index=False, sort=False).agg(**agg_tot)
            for row in tot.itertuples(index=False):
                k = getattr(row, key_col)
                tot_map[k] = {
                    "id": str(k),
                    "label": str(row.label),
                    "sub": str(getattr(row, "sub", "")) if sub_col else "",
                    "total_cots": int(row.total_cots),
                    "total_usd": round(float(row.total_usd), 2),
                    "total_peds": 0,
                    "total_facs": 0,
                }
            sub_t = sub[sub[col_eje].astype(str).isin(eje_c)]
            if not sub_t.empty:
                gt = sub_t.groupby([key_col, col_eje], as_index=False, sort=False).agg(
                    cots=("Nro_Cotizacion", "nunique"),
                    usd=("Monto_Cotizado_Neto_USD", "sum"),
                )
                for k, t, c, u in zip(gt[key_col], gt[col_eje], gt["cots"], gt["usd"]):
                    celdas.setdefault(k, {})[str(t)] = [int(c), round(float(u), 2), 0, 0]

    if has_p:
        sub_p = df_ped_scope[df_ped_scope[key_col].notna()].copy()
        if not sub_p.empty:
            sub_p["_es_fac"] = _serie_tiene_factura(sub_p)
            if col_eje not in sub_p.columns and "Dia" in sub_p.columns:
                sub_p[col_eje] = sub_p["Dia"].astype(str).str.slice(0, len_esperada)
            if col_eje in sub_p.columns:
                eje_p = [str(d) for d in sub_p[col_eje].dropna().unique().tolist() if len(str(d)) == len_esperada]
                eje_set.update(eje_p)
                tp = sub_p.groupby(key_col, as_index=False, sort=False).agg(peds=("Nro_Pedido", "nunique"))
                sub_pf = sub_p[sub_p["_es_fac"]]
                tf_map = {}
                if not sub_pf.empty:
                    tf = sub_pf.groupby(key_col, as_index=False, sort=False).agg(facs=("Nro_Pedido", "nunique"))
                    tf_map = dict(zip(tf[key_col], tf["facs"]))

                label_p_col = next(
                    (c for c in (label_col, "Asesor_Ped", "Asesor_Pedido", "Asesor_Cotizo", "Cotizador_Label", "Cotizador_Nombre") if c in sub_p.columns),
                    key_col,
                )
                lbl_p_map = sub_p.groupby(key_col, sort=False)[label_p_col].first().to_dict()
                for k, p in zip(tp[key_col], tp["peds"]):
                    f_cnt = int(tf_map.get(k, 0))
                    if k not in tot_map:
                        tot_map[k] = {
                            "id": str(k),
                            "label": str(lbl_p_map.get(k, k)),
                            "sub": "",
                            "total_cots": 0,
                            "total_usd": 0.0,
                            "total_peds": int(p),
                            "total_facs": f_cnt,
                        }
                    else:
                        tot_map[k]["total_peds"] = int(p)
                        tot_map[k]["total_facs"] = f_cnt

                sub_pt = sub_p[sub_p[col_eje].astype(str).isin(eje_p)]
                if not sub_pt.empty:
                    gpt = sub_pt.groupby([key_col, col_eje], as_index=False, sort=False).agg(peds=("Nro_Pedido", "nunique"))
                    for k, t, p in zip(gpt[key_col], gpt[col_eje], gpt["peds"]):
                        slot = celdas.setdefault(k, {}).setdefault(str(t), [0, 0.0, 0, 0])
                        slot[2] = int(p)
                    sub_ptf = sub_pt[sub_pt["_es_fac"]]
                    if not sub_ptf.empty:
                        gptf = sub_ptf.groupby([key_col, col_eje], as_index=False, sort=False).agg(facs=("Nro_Pedido", "nunique"))
                        for k, t, fc in zip(gptf[key_col], gptf[col_eje], gptf["facs"]):
                            slot = celdas.setdefault(k, {}).setdefault(str(t), [0, 0.0, 0, 0])
                            slot[3] = int(fc)

    eje_ord = sorted(eje_set)
    filas = []
    for k, info in tot_map.items():
        info["celdas"] = celdas.get(k, {})
        filas.append(info)
    filas.sort(key=lambda r: (r["total_cots"], r["total_peds"], r["total_usd"]), reverse=True)
    return {
        "modo": "mes" if modo_mes else "dia",
        "eje": eje_ord,
        "filas": filas,
    }



def construir_balas_agrupadas(df_act, key_col, label_col, ordenar_por_clave=False, top_n=25):
    if df_act.empty:
        return []
    sub = df_act[df_act[key_col].notna()]
    if sub.empty:
        return []
    g_all = sub.groupby(key_col, as_index=False, sort=False).agg(
        label=(label_col, "first"),
        cot_docs=("Nro_Cotizacion", "nunique"),
        cot_usd=("Monto_Cotizado_Neto_USD", "sum"),
        ped_usd=("Monto_Ped_Cot_Helper", "sum"),
        fac_usd=("Monto_Fact_Cot_Helper", "sum"),
    )
    ped_docs = sub.loc[sub["Tiene_Pedido"] == "SI"].groupby(key_col)["Nro_Cotizacion"].nunique().to_dict()
    fac_docs = sub.loc[sub["Tiene_Factura"] == "SI"].groupby(key_col)["Nro_Cotizacion"].nunique().to_dict()
    g_all["ped_docs"] = g_all[key_col].map(ped_docs).fillna(0).astype(int)
    g_all["fac_docs"] = g_all[key_col].map(fac_docs).fillna(0).astype(int)
    g_all = g_all.sort_values(key_col, ascending=True) if ordenar_por_clave else g_all.sort_values(["cot_usd", "cot_docs"], ascending=False).head(top_n)
    out = []
    for r in g_all.itertuples(index=False):
        cd, pd_c, fd = int(r.cot_docs), int(r.ped_docs), int(r.fac_docs)
        cu, pu, fu = round(float(r.cot_usd), 2), round(float(r.ped_usd), 2), round(float(r.fac_usd), 2)
        out.append({
            "id": str(getattr(r, key_col)), "label": str(r.label),
            "cot_docs": cd, "ped_docs": pd_c, "fac_docs": fd,
            "cot_usd": cu, "ped_usd": pu, "fac_usd": fu,
            "conv_ped_docs_pct": round(pd_c / cd * 100, 1) if cd else 0.0,
            "conv_fac_docs_pct": round(fd / cd * 100, 1) if cd else 0.0,
            "conv_ped_usd_pct": round(pu / cu * 100, 1) if cu else 0.0,
            "conv_fac_usd_pct": round(fu / cu * 100, 1) if cu else 0.0,
            "efec_ped_fac_docs_pct": round(fd / pd_c * 100, 1) if pd_c else 0.0,
            "efec_ped_fac_usd_pct": round(fu / pu * 100, 1) if pu else 0.0,
        })
    return out


def construir_balas_operativas(df_c, df_p, key_c, label_c, key_p, label_p, ordenar_por_clave=False, top_n=25):
    gc = pd.DataFrame(columns=["id", "label_c", "cot_docs", "cot_usd"])
    if not df_c.empty and key_c in df_c.columns:
        sub_c = df_c[df_c[key_c].notna()]
        if not sub_c.empty:
            gc = sub_c.groupby(key_c, as_index=False, sort=False).agg(
                label_c=(label_c, "first"), cot_docs=("Nro_Cotizacion", "nunique"), cot_usd=("Monto_Cotizado_Neto_USD", "sum")
            ).rename(columns={key_c: "id"})
            gc["id"] = gc["id"].astype(str)

    gp = pd.DataFrame(columns=["id", "label_p", "ped_docs", "fac_docs", "ped_usd", "fac_usd"])
    if not df_p.empty and key_p in df_p.columns:
        sub_p = df_p[df_p[key_p].notna()].copy()
        if not sub_p.empty:
            if label_p not in sub_p.columns:
                sub_p[label_p] = sub_p[key_p].apply(etiqueta_cotizador) if key_p == "Usuario_Creador" else sub_p[key_p]
            gp = sub_p.groupby(key_p, as_index=False, sort=False).agg(
                label_p=(label_p, "first"), ped_docs=("Nro_Pedido", "nunique"),
                ped_usd=("Monto_Pedido_Neto_USD", "sum"), fac_usd=("Monto_Neto_Efectivo_USD", "sum"),
            ).rename(columns={key_p: "id"})
            gp["id"] = gp["id"].astype(str)
            fac_raw = sub_p.loc[sub_p["Tiene_Factura"] == "SI"].groupby(key_p)["Nro_Pedido"].nunique().to_dict()
            gp["fac_docs"] = gp["id"].map({str(k): int(v) for k, v in fac_raw.items()}).fillna(0).astype(int)

    if gc.empty and gp.empty:
        return []
    m = pd.merge(gc, gp, on="id", how="outer")
    m["label"] = m["label_c"].fillna(m["label_p"]).fillna(m["id"]).astype(str)
    for col_i in ("cot_docs", "ped_docs", "fac_docs"):
        m[col_i] = m[col_i].fillna(0).astype(int)
    for col_f in ("cot_usd", "ped_usd", "fac_usd"):
        m[col_f] = m[col_f].fillna(0.0)
    m = m.sort_values("id", ascending=True) if ordenar_por_clave else m.sort_values(["fac_usd", "ped_usd", "cot_usd"], ascending=False).head(top_n)
    out = []
    for r in m.itertuples(index=False):
        cd, pd_c, fd = int(r.cot_docs), int(r.ped_docs), int(r.fac_docs)
        cu, pu, fu = round(float(r.cot_usd), 2), round(float(r.ped_usd), 2), round(float(r.fac_usd), 2)
        out.append({
            "id": str(r.id), "label": str(r.label),
            "cot_docs": cd, "ped_docs": pd_c, "fac_docs": fd,
            "cot_usd": cu, "ped_usd": pu, "fac_usd": fu,
            "conv_ped_docs_pct": round(pd_c / cd * 100, 1) if cd else 0.0,
            "conv_fac_docs_pct": round(fd / cd * 100, 1) if cd else 0.0,
            "conv_ped_usd_pct": round(pu / cu * 100, 1) if cu else 0.0,
            "conv_fac_usd_pct": round(fu / cu * 100, 1) if cu else 0.0,
            "efec_ped_fac_docs_pct": round(fd / pd_c * 100, 1) if pd_c else 0.0,
            "efec_ped_fac_usd_pct": round(fu / pu * 100, 1) if pu else 0.0,
        })
    return out


def construir_reporte_estado_15d(act_c_scope, act_p_scope, df_cot_base, act_c_balas, act_p_balas, es_multimes=False, dias_vigencia=DIAS_VIGENCIA_COT):
    hoy = pd.Timestamp.today().normalize()
    col_t = "Mes" if es_multimes else "Dia"
    cohorte, por_vencer = [], []
    semaforo = {
        "critico_docs": 0, "critico_usd": 0.0, "prioritario_docs": 0, "prioritario_usd": 0.0,
        "normal_docs": 0, "normal_usd": 0.0, "vencidas_docs": 0, "vencidas_usd": 0.0,
    }
    mapa_dia_cot = {}
    if not df_cot_base.empty:
        base_no_an = df_cot_base[df_cot_base["Estado_Cotizacion"] != "AN"]
        if not base_no_an.empty:
            mapa_dia_cot = base_no_an.groupby("Nro_Cotizacion", sort=False)["Dia"].first().to_dict()

    if not act_c_scope.empty:
        docs_c = act_c_scope.groupby("Nro_Cotizacion", as_index=False, sort=False).agg(
            Dia_Cot=("Dia", "first"), Mes_Cot=("Mes", "first"), Dt_Cot=("Dt_Cot", "first"), Dt_Ped=("Dt_Ped", "min"),
            Asesor=("Asesor_Cotizo", "first"), Zona=("Zona_Asesor", "first"), Usuario_Creador=("Usuario_Creador", "first"),
            Cotizador_Nombre=("Cotizador_Nombre", "first"), Cliente=("Cliente_Nombre", "first"),
            Tiene_Pedido=("Es_Ped_Int", "max"), Tiene_Factura=("Es_Fac_Int", "max"),
            Monto_Cot_USD=("Monto_Cotizado_Neto_USD", "sum"), USD_Con_Pedido=("Monto_Ped_Cot_Helper", "sum"),
            USD_Facturado_Cot=("Monto_Fact_Cot_Helper", "sum"),
        )
        docs_c["Dia_Ped"] = docs_c["Dt_Ped"].dt.strftime("%Y-%m-%d")
        docs_c["Dias_Antiguedad"] = (hoy - docs_c["Dt_Cot"].dt.normalize()).dt.days.fillna(0).astype(int)
        docs_c["Dias_Restantes"] = dias_vigencia - docs_c["Dias_Antiguedad"]

        m_ped = docs_c["Tiene_Pedido"] == 1
        m_d0 = m_ped & (docs_c["Dia_Ped"] == docs_c["Dia_Cot"])
        m_post = m_ped & (~m_d0)
        m_vig = (~m_ped) & (docs_c["Dias_Antiguedad"] <= dias_vigencia)
        m_venc = (~m_ped) & (docs_c["Dias_Antiguedad"] > dias_vigencia)

        docs_c["Aprob_Mismo_Dia"] = m_d0.astype(int)
        docs_c["Aprob_Posterior"] = m_post.astype(int)
        docs_c["Vigentes_15d"] = m_vig.astype(int)
        docs_c["Vencidas_15d"] = m_venc.astype(int)
        docs_c["USD_Aprob_Mismo_Dia"] = np.where(m_d0, docs_c["Monto_Cot_USD"], 0.0)
        docs_c["USD_Aprob_Posterior"] = np.where(m_post, docs_c["Monto_Cot_USD"], 0.0)
        docs_c["USD_Vigentes_15d"] = np.where(m_vig, docs_c["Monto_Cot_USD"], 0.0)
        docs_c["USD_Vencidas_15d"] = np.where(m_venc, docs_c["Monto_Cot_USD"], 0.0)

        col_clave_c = "Mes_Cot" if es_multimes else "Dia_Cot"
        coh = docs_c.groupby(col_clave_c, as_index=False).agg(
            Cot_Creadas=("Nro_Cotizacion", "count"), Aprob_Mismo_Dia=("Aprob_Mismo_Dia", "sum"),
            Aprob_Posterior=("Aprob_Posterior", "sum"), Total_Con_Pedido=("Tiene_Pedido", "sum"),
            Total_Facturadas=("Tiene_Factura", "sum"), Vigentes_15d=("Vigentes_15d", "sum"),
            Vencidas_15d=("Vencidas_15d", "sum"), Monto_Cot_USD=("Monto_Cot_USD", "sum"),
            USD_Con_Pedido=("USD_Con_Pedido", "sum"), USD_Facturado_Cot=("USD_Facturado_Cot", "sum"),
            USD_Aprob_Mismo_Dia=("USD_Aprob_Mismo_Dia", "sum"), USD_Aprob_Posterior=("USD_Aprob_Posterior", "sum"),
            USD_Vigentes_15d=("USD_Vigentes_15d", "sum"), USD_Vencidas_15d=("USD_Vencidas_15d", "sum"),
        ).rename(columns={col_clave_c: "Clave_Tiempo"}).sort_values("Clave_Tiempo", ascending=False)

        coh["Conv_Mismo_Dia_Pct"] = np.where(coh["Cot_Creadas"] > 0, (coh["Aprob_Mismo_Dia"] / coh["Cot_Creadas"] * 100).round(1), 0.0)
        coh["Conv_Pedido_Pct"] = np.where(coh["Cot_Creadas"] > 0, (coh["Total_Con_Pedido"] / coh["Cot_Creadas"] * 100).round(1), 0.0)
        coh["Conv_Factura_Pct"] = np.where(coh["Cot_Creadas"] > 0, (coh["Total_Facturadas"] / coh["Cot_Creadas"] * 100).round(1), 0.0)
        coh["Conv_USD_Pct"] = np.where(coh["Monto_Cot_USD"] > 0, (coh["USD_Facturado_Cot"] / coh["Monto_Cot_USD"] * 100).round(1), 0.0)
        cohorte = clean_records(coh.round(2))

        abiertas = docs_c[m_vig].copy()
        semaforo["vencidas_docs"] = int(m_venc.sum())
        semaforo["vencidas_usd"] = round(float(docs_c.loc[m_venc, "Monto_Cot_USD"].sum()), 2)
        if not abiertas.empty:
            abiertas["Semaforo"] = np.select(
                [abiertas["Dias_Restantes"] <= 2, abiertas["Dias_Restantes"] <= 7],
                ["CRITICO_0_2D", "PRIORITARIO_3_7D"],
                default="NORMAL_8_15D",
            )
            for key_s, pref in [("CRITICO_0_2D", "critico"), ("PRIORITARIO_3_7D", "prioritario"), ("NORMAL_8_15D", "normal")]:
                mask_s = abiertas["Semaforo"] == key_s
                semaforo[f"{pref}_docs"] = int(mask_s.sum())
                semaforo[f"{pref}_usd"] = round(float(abiertas.loc[mask_s, "Monto_Cot_USD"].sum()), 2)
            por_vencer = clean_records(
                abiertas.sort_values(["Dias_Restantes", "Monto_Cot_USD"], ascending=[True, False]).head(150)[
                    ["Nro_Cotizacion", "Dia_Cot", "Dias_Antiguedad", "Dias_Restantes", "Semaforo", "Asesor", "Zona", "Usuario_Creador", "Cotizador_Nombre", "Cliente", "Monto_Cot_USD"]
                ].round(2)
            )

    gestion = []
    if not act_p_scope.empty:
        docs_p = act_p_scope.groupby("Nro_Pedido", as_index=False, sort=False).agg(
            Dia_Ped=("Dia", "first"), Mes_Ped=("Mes", "first"), Nro_Cot_Origen=("Nro_Cotizacion_Origen", "first"),
            Tiene_Factura=("Es_Fac_Int", "max"), Monto_Ped_USD=("Monto_Pedido_Neto_USD", "sum"),
            Monto_Neto_USD=("Monto_Neto_Efectivo_USD", "sum"),
        )
        docs_p["Dia_Cot_Origen"] = docs_p["Nro_Cot_Origen"].map(mapa_dia_cot)
        tiene_cot = docs_p["Nro_Cot_Origen"].notna() & (docs_p["Nro_Cot_Origen"].astype(str).str.strip() != "")
        es_hoy = tiene_cot & (docs_p["Dia_Cot_Origen"] == docs_p["Dia_Ped"])
        es_arrastre = tiene_cot & (~es_hoy)
        es_directo = ~tiene_cot

        docs_p["Ped_Cot_Mismo_Dia"] = es_hoy.astype(int)
        docs_p["Ped_Cot_Arrastre"] = es_arrastre.astype(int)
        docs_p["Ped_Directo"] = es_directo.astype(int)
        docs_p["USD_Cot_Mismo_Dia"] = np.where(es_hoy, docs_p["Monto_Ped_USD"], 0.0)
        docs_p["USD_Cot_Arrastre"] = np.where(es_arrastre, docs_p["Monto_Ped_USD"], 0.0)
        docs_p["USD_Directo"] = np.where(es_directo, docs_p["Monto_Ped_USD"], 0.0)

        col_clave_p = "Mes_Ped" if es_multimes else "Dia_Ped"
        gest = docs_p.groupby(col_clave_p, as_index=False).agg(
            Total_Pedidos=("Nro_Pedido", "count"), Ped_Cot_Mismo_Dia=("Ped_Cot_Mismo_Dia", "sum"),
            Ped_Cot_Arrastre=("Ped_Cot_Arrastre", "sum"), Ped_Directo=("Ped_Directo", "sum"),
            Pedidos_Facturados=("Tiene_Factura", "sum"), Monto_Ped_USD=("Monto_Ped_USD", "sum"),
            USD_Cot_Mismo_Dia=("USD_Cot_Mismo_Dia", "sum"), USD_Cot_Arrastre=("USD_Cot_Arrastre", "sum"),
            USD_Directo=("USD_Directo", "sum"), Monto_Neto_USD=("Monto_Neto_USD", "sum"),
        ).rename(columns={col_clave_p: "Clave_Tiempo"}).sort_values("Clave_Tiempo", ascending=False)
        gestion = clean_records(gest.round(2))

    return {
        "fecha_corte": hoy.strftime("%Y-%m-%d"),
        "dias_vigencia": dias_vigencia,
        "modo_tiempo": "mes" if es_multimes else "dia",
        "cohorte": cohorte,
        "gestion": gestion,
        "semaforo": semaforo,
        "por_vencer": por_vencer,
        "balas_asesor": construir_balas_agrupadas(act_c_balas, "Cod_Asesor_Norm", "Asesor_Cotizo", False, 25),
        "balas_usuario": construir_balas_agrupadas(act_c_balas, "Usuario_Creador", "Cotizador_Label", False, 25),
        "balas_tiempo": construir_balas_agrupadas(act_c_scope, col_t, col_t, True, 35),
        "balas_op_asesor": construir_balas_operativas(act_c_balas, act_p_balas, "Cod_Asesor_Norm", "Asesor_Cotizo", "Cod_Asesor_Norm", "Asesor", False, 25),
        "balas_op_usuario": construir_balas_operativas(act_c_balas, act_p_balas, "Usuario_Creador", "Cotizador_Label", "Usuario_Creador", "Cotizador_Label", False, 25),
        "balas_op_tiempo": construir_balas_operativas(act_c_scope, act_p_scope, col_t, col_t, col_t, col_t, True, 35),
    }



_OFICIAL_HIST_LOCK = __import__("threading").Lock()
_OFICIAL_HIST_CACHE = {
    "hist_sig": None,
    "df_hist": pd.DataFrame(),
}
_SERIE_MONTH_CACHE = {}


def _preprocesar_oficial_det_chunk(df_det: pd.DataFrame, aplicar_reglas: bool) -> pd.DataFrame:
    if df_det.empty:
        return pd.DataFrame()
    s_id = df_det["id_vendedor"].fillna("").astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    df_det["Cod_Asesor_Norm"] = np.where(s_id.str.isdigit(), s_id.str.zfill(3), s_id)
    cods_all = {
        str(k).strip().zfill(3) if str(k).strip().isdigit() else str(k).strip()
        for k in ASESORES_REPUESTOS.keys()
    }
    df_det = df_det[df_det["Cod_Asesor_Norm"].isin(cods_all)].copy()
    if df_det.empty:
        return pd.DataFrame()

    anno_s = pd.to_numeric(df_det["anno"], errors="coerce").fillna(0).astype(int).astype(str).str.zfill(4)
    mes_s = pd.to_numeric(df_det["mes"], errors="coerce").fillna(0).astype(int).astype(str).str.zfill(2)
    df_det["Mes"] = anno_s + "-" + mes_s

    if aplicar_reglas:
        reglas_dyn = obtener_reglas_activas()
        df_det["Cliente_Nombre"] = df_det["cliente_nombre"].fillna("").astype(str)
        df_det["Cliente_RUC"] = df_det["cliente_ruc"].fillna("").astype(str)
        df_det["Codigo_Repuesto"] = df_det["codigo_repuesto"].fillna("").astype(str)
        df_det["Descripcion_Repuesto"] = df_det["descripcion_repuesto"].fillna("").astype(str)
        df_det, _ = aplicar_exclusion_clientes(df_det, reglas_dyn.get("clientes", []))
        df_det, _ = aplicar_exclusion_productos(df_det, reglas_dyn.get("productos", []))
    if df_det.empty:
        return pd.DataFrame()

    df_det["_es_nc"] = (df_det["tipo_comprobante"].fillna("").astype(str).str.upper() == "NC") | (
        pd.to_numeric(df_det["notas_credito_usd"], errors="coerce").fillna(0.0) < 0
    )
    keep = ["Mes", "Cod_Asesor_Norm", "comprobante", "_es_nc", "venta_bruta_usd", "notas_credito_usd", "venta_neta_usd"]
    return df_det[keep].copy()


def _cargar_oficial_historico(ubi_f, zona_f, estado_ase_f, asesor_f, aplicar_reglas=True):
    from datetime import datetime as _dt
    from app_embudo.core.response_cache import business_config_sig
    from app_embudo.core.settings import settings

    cods_permitidos = set()
    for cod_raw, info in ASESORES_REPUESTOS.items():
        cod_n = str(cod_raw).strip().zfill(3) if str(cod_raw).strip().isdigit() else str(cod_raw).strip()
        if ubi_f and str(info.get("ubi", "")).strip() != ubi_f:
            continue
        if zona_f and str(info.get("zona", "")).strip() != zona_f:
            continue
        if estado_ase_f and str(info.get("estado", "")).strip() != estado_ase_f:
            continue
        if asesor_f and str(info.get("nombre", "")).strip() != asesor_f:
            continue
        cods_permitidos.add(cod_n)

    if not cods_permitidos:
        return {}

    db_target = settings.db_cache or DB_CACHE
    hoy = _dt.now()
    cur_y, cur_m = hoy.year, hoy.month
    biz_sig = business_config_sig(settings.db_config)
    sql_sel = """SELECT anno, mes, comprobante, tipo_comprobante, id_vendedor,
                        cliente_nombre, cliente_ruc, codigo_repuesto, descripcion_repuesto,
                        venta_bruta_usd, notas_credito_usd, venta_neta_usd
                 FROM velocimetro_oficial_detalle"""

    try:
        with _OFICIAL_HIST_LOCK:
            with sqlite3.connect(db_target, timeout=30) as cn:
                existe = cn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='velocimetro_oficial_detalle'"
                ).fetchone()
                if not existe:
                    return {}
                cnt_hist = int(
                    cn.execute(
                        "SELECT COUNT(*) FROM velocimetro_oficial_detalle WHERE NOT (anno = ? AND mes = ?)",
                        (cur_y, cur_m),
                    ).fetchone()[0]
                    or 0
                )
                h_sig = (db_target, cnt_hist, biz_sig, bool(aplicar_reglas))
                if _OFICIAL_HIST_CACHE["hist_sig"] != h_sig:
                    df_h_raw = pd.read_sql_query(
                        f"{sql_sel} WHERE NOT (anno = ? AND mes = ?)",
                        cn,
                        params=(cur_y, cur_m),
                    )
                    _OFICIAL_HIST_CACHE["df_hist"] = _preprocesar_oficial_det_chunk(df_h_raw, aplicar_reglas)
                    _OFICIAL_HIST_CACHE["hist_sig"] = h_sig

                df_c_raw = pd.read_sql_query(
                    f"{sql_sel} WHERE anno = ? AND mes = ?",
                    cn,
                    params=(cur_y, cur_m),
                )
            df_c = _preprocesar_oficial_det_chunk(df_c_raw, aplicar_reglas)
            df_h = _OFICIAL_HIST_CACHE["df_hist"]
    except Exception:
        return {}

    if not df_h.empty and not df_c.empty:
        df_det = pd.concat([df_h, df_c], ignore_index=True)
    elif not df_h.empty:
        df_det = df_h
    else:
        df_det = df_c

    if df_det.empty:
        return {}

    df_det = df_det[df_det["Cod_Asesor_Norm"].isin(cods_permitidos)]
    if df_det.empty:
        return {}

    out = {}
    g = df_det.groupby("Mes", as_index=False, sort=False).agg(
        bruto=("venta_bruta_usd", "sum"),
        nc=("notas_credito_usd", "sum"),
        neto=("venta_neta_usd", "sum"),
    )
    nc_sub = df_det[df_det["_es_nc"]]
    nc_docs_map = (
        nc_sub.groupby("Mes")["comprobante"].nunique().to_dict()
        if not nc_sub.empty else {}
    )

    for r in g.itertuples(index=False):
        out[r.Mes] = (
            float(r.bruto or 0.0),
            float(r.nc or 0.0),
            float(r.neto or 0.0),
            int(nc_docs_map.get(r.Mes, 0)),
        )
    return out


def construir_serie_historica(ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, aplicar_reglas=True):
    from app_embudo.core.data_loader import CACHE_LOCK, MONTH_CACHE, _asegurar_meta_locked, _obtener_mes_preprocesado_locked
    from app_embudo.core.response_cache import business_config_sig
    from app_embudo.core.settings import settings

    biz_sig = business_config_sig(settings.db_config)
    filter_sig = (ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, bool(aplicar_reglas), biz_sig)
    reglas = obtener_reglas_activas() if aplicar_reglas else None

    with CACHE_LOCK:
        meta_global = _asegurar_meta_locked()
        periodos_mes = list(meta_global["periodos_mes"])
        if not periodos_mes:
            # Fallback para entornos de test con tablas consolidadas sin sufijo YYYY_MM
            _, hist_fb = obtener_historico_seguro()
            entries_mes = [("CONSOLIDADO", ("CONSOLIDADO", meta_global.get("db_sig")), hist_fb)]
        else:
            entries_mes = []
            conn_lazy = None
            try:
                for p in periodos_mes:
                    entry, conn_lazy = _obtener_mes_preprocesado_locked(conn_lazy, p, meta_global)
                    entries_mes.append((p, entry["firma"], entry))
            finally:
                if conn_lazy is not None:
                    conn_lazy.close()

    meses_set = set(p.replace("_", "-") for p in periodos_mes)
    cot_by_m, ped_by_m, fac_by_m, nc_by_m = {}, {}, {}, {}

    for p, firma_p, entry in entries_mes:
        ck_m = (settings.db_cache, p, firma_p, filter_sig)
        res_m = _SERIE_MONTH_CACHE.get(ck_m)
        if res_m is None:
            df_c = aplicar_filtros_estructurales(entry["df_cot"], ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor_Cotizo")
            df_p = aplicar_filtros_estructurales(entry["df_ped"], ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor")
            df_f = aplicar_filtros_estructurales(entry["df_fac"], ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor_Fac")
            df_n = entry["df_nc"]
            if not df_n.empty:
                mn = pd.Series(True, index=df_n.index)
                if ubi_f:
                    mn &= df_n["Ubi_Asesor"] == ubi_f
                if zona_f:
                    mn &= df_n["Zona_Asesor"] == zona_f
                if estado_ase_f:
                    mn &= df_n["Estado_Asesor"] == estado_ase_f
                if linea_f:
                    mn &= df_n["Linea_Producto"] == linea_f
                if asesor_f:
                    mn &= df_n["Asesor_NC"] == asesor_f
                if usuario_f:
                    peds_usr = set(df_p["Nro_Pedido"].dropna().unique()) if not df_p.empty else set()
                    mn &= df_n["Nro_Pedido_Origen"].isin(peds_usr)
                df_n = df_n[mn]

            if aplicar_reglas and reglas is not None:
                df_c, _ = aplicar_exclusion_clientes(df_c, reglas["clientes"])
                df_p, _ = aplicar_exclusion_clientes(df_p, reglas["clientes"])
                df_f, _ = aplicar_exclusion_clientes(df_f, reglas["clientes"])
                df_n, _ = aplicar_exclusion_clientes(df_n, reglas["clientes"])
                df_c, _ = aplicar_exclusion_productos(df_c, reglas["productos"])
                df_p, _ = aplicar_exclusion_productos(df_p, reglas["productos"])
                df_f, _ = aplicar_exclusion_productos(df_f, reglas["productos"])

            act_c = df_c[df_c["Estado_Cotizacion"] != "AN"] if not df_c.empty else df_c
            act_p = df_p[df_p["Estado_Pedido"] != "AN"] if not df_p.empty else df_p
            act_f = df_f[df_f["Estado_Factura"] != "AN"] if not df_f.empty else df_f

            m_local = set()
            for d_frame in (act_c, act_p, act_f, df_n):
                if not d_frame.empty and "Mes" in d_frame.columns:
                    m_local.update([m for m in d_frame["Mes"].dropna().unique().tolist() if len(m) == 7])

            c_loc, p_loc, f_loc, n_loc = {}, {}, {}, {}
            if not act_c.empty:
                gc = act_c.groupby("Mes", as_index=False, sort=False).agg(
                    cot_docs=("Nro_Cotizacion", "nunique"),
                    m_cot=("Monto_Cotizado_Neto_USD", "sum"),
                    m_cot_fac=("Monto_Fact_Cot_Helper", "sum"),
                )
                for r in gc.itertuples(index=False):
                    c_loc[r.Mes] = (int(r.cot_docs), float(r.m_cot), float(r.m_cot_fac))
            if not act_p.empty:
                gp = act_p.groupby("Mes", as_index=False, sort=False).agg(
                    ped_docs=("Nro_Pedido", "nunique"),
                    m_ped=("Monto_Pedido_Neto_USD", "sum"),
                    m_ped_fac=("Monto_Facturado_Pedido_USD", "sum"),
                    m_neto=("Monto_Neto_Efectivo_USD", "sum"),
                )
                for r in gp.itertuples(index=False):
                    p_loc[r.Mes] = (int(r.ped_docs), float(r.m_ped), float(r.m_ped_fac), float(r.m_neto))
            if not act_f.empty:
                gf = act_f.groupby("Mes", as_index=False, sort=False).agg(
                    fac_docs=("Nro_Factura", "nunique"),
                    m_fac_dir=("Monto_Facturado_Neto_USD", "sum"),
                )
                for r in gf.itertuples(index=False):
                    f_loc[r.Mes] = (int(r.fac_docs), float(r.m_fac_dir))
            if not df_n.empty:
                gn = df_n.groupby("Mes", as_index=False, sort=False).agg(
                    nc_docs=("Nro_NC", "nunique"),
                    m_nc=("Monto_NC_Neto_USD", "sum"),
                )
                for r in gn.itertuples(index=False):
                    n_loc[r.Mes] = (int(r.nc_docs), float(r.m_nc))

            res_m = (m_local, c_loc, p_loc, f_loc, n_loc)
            if len(_SERIE_MONTH_CACHE) > 1200:
                _SERIE_MONTH_CACHE.clear()
            _SERIE_MONTH_CACHE[ck_m] = res_m

        m_local, c_loc, p_loc, f_loc, n_loc = res_m
        meses_set.update(m_local)
        for m_k, tup in c_loc.items():
            prev = cot_by_m.get(m_k, (0, 0.0, 0.0))
            cot_by_m[m_k] = (prev[0] + tup[0], prev[1] + tup[1], prev[2] + tup[2])
        for m_k, tup in p_loc.items():
            prev = ped_by_m.get(m_k, (0, 0.0, 0.0, 0.0))
            ped_by_m[m_k] = (prev[0] + tup[0], prev[1] + tup[1], prev[2] + tup[2], prev[3] + tup[3])
        for m_k, tup in f_loc.items():
            prev = fac_by_m.get(m_k, (0, 0.0))
            fac_by_m[m_k] = (prev[0] + tup[0], prev[1] + tup[1])
        for m_k, tup in n_loc.items():
            prev = nc_by_m.get(m_k, (0, 0.0))
            nc_by_m[m_k] = (prev[0] + tup[0], prev[1] + tup[1])

    meses_ord = sorted(meses_set)
    if not meses_ord:
        return {"kpis": {}, "series": []}

    oficial_by_m = (
        {}
        if (linea_f or usuario_f)
        else _cargar_oficial_historico(ubi_f, zona_f, estado_ase_f, asesor_f, aplicar_reglas=aplicar_reglas)
    )

    series, prev_neto = [], None
    for m in meses_ord:
        c_docs, m_cot, m_cot_fac = cot_by_m.get(m, (0, 0.0, 0.0))
        p_docs, m_ped, m_ped_fac, m_neto = ped_by_m.get(m, (0, 0.0, 0.0, 0.0))
        f_docs, m_fac_dir = fac_by_m.get(m, (0, 0.0))
        n_docs, m_nc = nc_by_m.get(m, (0, 0.0))
        if m in oficial_by_m:
            bruto_final, m_nc, neto_final, n_docs_of = oficial_by_m[m]
            if n_docs_of > 0 or abs(m_nc) > 0:
                n_docs = n_docs_of
        elif p_docs > 0:
            bruto_final = m_ped_fac
            neto_final = m_ped_fac - abs(m_nc)
        elif f_docs > 0:
            bruto_final = m_fac_dir
            neto_final = m_fac_dir - abs(m_nc)
        else:
            neto_final, bruto_final = 0.0, 0.0

        var_mom = round(((neto_final - prev_neto) / prev_neto * 100), 1) if (prev_neto and prev_neto > 0) else None
        prev_neto = neto_final
        series.append({
            "mes": m, "periodo_key": m.replace("-", "_"), "cot_docs": c_docs,
            "monto_cotizado_usd": round(m_cot, 2), "conv_cot_pct": round((m_cot_fac / m_cot * 100), 1) if m_cot > 0 else 0.0,
            "ped_docs": p_docs, "monto_pedido_usd": round(m_ped, 2), "fac_docs": f_docs,
            "monto_facturado_bruto_usd": round(bruto_final, 2), "nc_docs": n_docs, "monto_nc_usd": round(m_nc, 2),
            "monto_neto_post_nc_usd": round(neto_final, 2), "conv_ped_pct": round((neto_final / m_ped * 100), 1) if m_ped > 0 else 0.0,
            "ticket_prom_usd": round((m_cot / c_docs), 2) if c_docs > 0 else 0.0, "var_mom_pct": var_mom,
        })

    meses_activos = [s for s in series if (s["monto_cotizado_usd"] > 0 or s["monto_neto_post_nc_usd"] > 0)]
    n_meses = max(1, len(meses_activos))
    tot_cot_hist = sum(s["monto_cotizado_usd"] for s in series)
    tot_neto_hist = sum(s["monto_neto_post_nc_usd"] for s in series)
    mejor_mes = max(series, key=lambda x: x["monto_neto_post_nc_usd"], default=None)
    ultimo_mes = series[-1] if series else None
    return {
        "kpis": {
            "meses_cargados": len(series), "tot_cot_docs": sum(s["cot_docs"] for s in series),
            "tot_cotizado_usd": round(tot_cot_hist, 2), "prom_mensual_cot_usd": round(tot_cot_hist / n_meses, 2),
            "tot_ped_docs": sum(s["ped_docs"] for s in series), "tot_neto_usd": round(tot_neto_hist, 2),
            "prom_mensual_neto_usd": round(tot_neto_hist / n_meses, 2),
            "mejor_mes": mejor_mes["mes"] if mejor_mes else "-", "mejor_mes_usd": mejor_mes["monto_neto_post_nc_usd"] if mejor_mes else 0.0,
            "ultimo_mes": ultimo_mes["mes"] if ultimo_mes else "-", "ultimo_var_mom_pct": ultimo_mes["var_mom_pct"] if ultimo_mes else None,
        },
        "series": series,
    }
