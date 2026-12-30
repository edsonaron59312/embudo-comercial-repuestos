CODS_SIN_META_VIGENTE = {"001", "030"}

import os
import re
import threading
import pandas as pd
from app_embudo.config import META_XLSX

_METAS_CACHE = {"mtime": None, "df": pd.DataFrame()}
_METAS_LOCK = threading.Lock()


def _parsear_fecha_segura(val, periodo_str):
    p_str = re.sub(r"\D", "", str(periodo_str or ""))[:6]
    if pd.isna(val):
        return None

    dt = None
    if isinstance(val, pd.Timestamp):
        dt = val
    elif isinstance(val, (int, float)):
        try:
            dt = pd.to_datetime(val, unit="D", origin="1899-12-30", errors="coerce")
        except Exception:
            dt = None
    else:
        s = str(val).strip()
        if not s:
            return None
        if re.match(r"^\d{4}-\d{2}-\d{2}", s):
            dt = pd.to_datetime(s[:10], format="%Y-%m-%d", errors="coerce")
        else:
            dt = pd.to_datetime(s, dayfirst=True, errors="coerce")
            if pd.isna(dt):
                dt = pd.to_datetime(s, dayfirst=False, errors="coerce")

    if dt is None or pd.isna(dt):
        return None

    # Correccion automatica si WPS Office invirtio dia y mes (MM/DD vs DD/MM)
    if len(p_str) == 6:
        anio_p = int(p_str[:4])
        mes_p = int(p_str[4:6])
        if dt.year == anio_p and dt.month != mes_p and dt.day == mes_p and 1 <= dt.month <= 12:
            try:
                dt = pd.Timestamp(year=anio_p, month=mes_p, day=dt.month)
            except ValueError:
                pass

    return dt.strftime("%Y-%m-%d")


def cargar_metas_diarias():
    with _METAS_LOCK:
        if not os.path.exists(META_XLSX):
            return pd.DataFrame()
        mtime = os.path.getmtime(META_XLSX)
        if _METAS_CACHE["mtime"] == mtime:
            return _METAS_CACHE["df"]

        df = pd.read_excel(META_XLSX, sheet_name=0)
        if df.empty:
            _METAS_CACHE["mtime"] = mtime
            _METAS_CACHE["df"] = pd.DataFrame()
            return _METAS_CACHE["df"]

        df.columns = [str(c).strip() for c in df.columns]
        col_fecha = next((c for c in df.columns if c.lower() == "fecha"), None)
        col_periodo = next((c for c in df.columns if c.lower() == "periodo"), None)
        col_cod = next((c for c in df.columns if c.lower() == "cod"), None)
        col_meta_mes = next((c for c in df.columns if c.lower() == "metames"), None)
        col_meta_dia = next((c for c in df.columns if c.lower() == "metadia"), None)

        if not all([col_fecha, col_cod, col_meta_mes, col_meta_dia]):
            return pd.DataFrame()

        periodos_col = df[col_periodo] if col_periodo else [""] * len(df)
        fechas_norm = [
            _parsear_fecha_segura(fv, pv)
            for fv, pv in zip(df[col_fecha], periodos_col)
        ]

        out = pd.DataFrame({
            "Dia": fechas_norm,
            "COD_RAW": df[col_cod].astype(str).str.strip(),
            "MetaMes": pd.to_numeric(df[col_meta_mes], errors="coerce").fillna(0.0),
            "MetaDia": pd.to_numeric(df[col_meta_dia], errors="coerce").fillna(0.0),
        })
        out = out[out["Dia"].notna()].copy()
        out["Mes"] = out["Dia"].str.slice(0, 7)
        out["Anio"] = out["Dia"].str.slice(0, 4)

        cod_digits = out["COD_RAW"].str.extract(r"(\d+)")[0].fillna("")
        out["Cod_Asesor_Norm"] = cod_digits.where(cod_digits == "", cod_digits.str.zfill(3))
        out = out[out["Cod_Asesor_Norm"] != ""].copy()

        # Deduplicar posibles filas repetidas en el Excel (Fecha + COD)
        out = out.drop_duplicates(subset=["Cod_Asesor_Norm", "Dia"], keep="last").reset_index(drop=True)

        _METAS_CACHE["mtime"] = mtime
        _METAS_CACHE["df"] = out
        return out


def calcular_metas_scope(periodo, dia_f, cods_permitidos, fecha_corte_datos="", corte_hasta=""):
    df = cargar_metas_diarias()
    if df.empty:
        return {"por_asesor": {}, "por_tiempo": {}, "fecha_corte": ""}

    sub = df
    if cods_permitidos:
        sub = sub[sub["Cod_Asesor_Norm"].isin(cods_permitidos)]

    es_multimes = False
    if re.match(r"^\d{4}_\d{2}$", periodo):
        mes_target = periodo.replace("_", "-")
        sub = sub[sub["Mes"] == mes_target]
    elif periodo.startswith("ANIO_"):
        anio = periodo.replace("ANIO_", "")
        sub = sub[sub["Anio"] == anio]
        es_multimes = True
    else:
        es_multimes = True

    if sub.empty:
        return {"por_asesor": {}, "por_tiempo": {}, "fecha_corte": ""}

    corte_h = str(corte_hasta or "").strip()

    # Serie de meta por dia o por mes para el grafico de Tablero General
    col_eje = "Mes" if es_multimes else "Dia"
    if es_multimes:
        g_m = sub.groupby(["Cod_Asesor_Norm", "Mes"], as_index=False)["MetaMes"].first()
        por_tiempo = g_m.groupby("Mes")["MetaMes"].sum().round(2).to_dict()
    else:
        sub_tiempo = sub[sub["Dia"] <= corte_h] if (not dia_f and len(corte_h) == 10) else sub
        por_tiempo = sub_tiempo.groupby("Dia")["MetaDia"].sum().round(2).to_dict()

    # Subfiltro de fecha (rango, mes puntual o dia puntual)
    if "Dia" in sub.columns:
        sub = sub.copy()
        sub["Dia"] = sub["Dia"].astype(str).str.slice(0, 10)
    if dia_f:
        if ".." in dia_f:
            p_ini, p_fin = [x.strip() for x in dia_f.split("..", 1)]
            sub_calc = sub[(sub["Dia"] >= p_ini) & (sub["Dia"] <= p_fin)]
            corte = p_fin
            meta_esp = sub_calc.groupby("Cod_Asesor_Norm")["MetaDia"].sum().to_dict()
            meta_tot = meta_esp
        elif len(dia_f) == 7:
            sub_calc = sub[sub["Mes"] == dia_f]
            corte = sub_calc["Dia"].max() if not sub_calc.empty else dia_f
            g_mm = sub_calc.groupby(["Cod_Asesor_Norm", "Mes"], as_index=False)["MetaMes"].first()
            meta_tot = g_mm.groupby("Cod_Asesor_Norm")["MetaMes"].sum().to_dict()
            meta_esp = sub_calc.groupby("Cod_Asesor_Norm")["MetaDia"].sum().to_dict()
        else:
            sub_calc = sub[sub["Dia"] == dia_f]
            corte = dia_f
            meta_dia_map = sub_calc.groupby("Cod_Asesor_Norm")["MetaDia"].sum().to_dict()
            meta_tot = meta_dia_map
            meta_esp = meta_dia_map
    else:
        corte_max_periodo = sub["Dia"].max()
        hoy_str = pd.Timestamp.today().strftime("%Y-%m-%d")
        if len(corte_h) == 10:
            corte = min(corte_h, corte_max_periodo)
        else:
            corte = fecha_corte_datos if (fecha_corte_datos and len(fecha_corte_datos) == 10) else min(hoy_str, corte_max_periodo)
        if corte > corte_max_periodo:
            corte = corte_max_periodo

        g_mm = sub.groupby(["Cod_Asesor_Norm", "Mes"], as_index=False)["MetaMes"].first()
        meta_tot = g_mm.groupby("Cod_Asesor_Norm")["MetaMes"].sum().to_dict()
        meta_esp = sub[sub["Dia"] <= corte].groupby("Cod_Asesor_Norm")["MetaDia"].sum().to_dict()

    g_mm_base = sub.groupby(["Cod_Asesor_Norm", "Mes"], as_index=False)["MetaMes"].first()
    sum_mes_base = float(g_mm_base["MetaMes"].sum())
    sum_tot_calc = float(sum(meta_tot.values()))
    sum_esp_calc = float(sum(meta_esp.values()))
    if "Dia" in sub.columns:
        sub = sub.copy()
        sub["Dia"] = sub["Dia"].astype(str).str.slice(0, 10)
    if dia_f:
        factor_tot = (sum_tot_calc / sum_mes_base) if sum_mes_base > 0 else 0.0
        factor_esp = (sum_esp_calc / sum_mes_base) if sum_mes_base > 0 else 0.0
    else:
        factor_tot = 1.0
        factor_esp = (sum_esp_calc / sum_mes_base) if sum_mes_base > 0 else 0.0

    por_asesor = {}
    all_cods = set(meta_tot.keys()).union(meta_esp.keys())
    for c in all_cods:
        por_asesor[c] = {
            "meta_mes": round(float(meta_tot.get(c, 0.0)), 2),
            "meta_esperada": round(float(meta_esp.get(c, 0.0)), 2),
        }

    return {
        "por_asesor": por_asesor,
        "por_tiempo": por_tiempo,
        "fecha_corte": corte,
        "factor_tot": factor_tot,
        "factor_esp": factor_esp,
    }

# === [MODULO_METAS_ADMIN_OVERLAY_START] ===
if "cargar_metas_diarias" in globals() and not getattr(cargar_metas_diarias, "__overlay_wrapped__", False):
    _orig_cargar_metas_diarias = cargar_metas_diarias

    def cargar_metas_diarias(*args, **kwargs):
        df_base = _orig_cargar_metas_diarias(*args, **kwargs)
        from app_embudo.domains.metas_admin.engine import enriquecer_df_metas_diarias_con_db
        return enriquecer_df_metas_diarias_con_db(df_base)

    cargar_metas_diarias.__overlay_wrapped__ = True
# === [MODULO_METAS_ADMIN_OVERLAY_END] ===
