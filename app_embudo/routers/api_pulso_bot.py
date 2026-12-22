import asyncio
import calendar
import hashlib
import json
import math
import os
import re
import sqlite3
import time
from collections import OrderedDict
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from app_embudo.config import ASESORES_REPUESTOS
from app_embudo.core.response_cache import version_dbs
from app_embudo.core.security import DataScope, get_data_scope
from app_embudo.core.settings import settings

router = APIRouter(prefix="/api/bot", tags=["pulso-bot"])

_BOT_CACHE: Dict[Tuple, Tuple[float, dict]] = {}
_BOT_CACHE_TTL_SEG = 300

_TTS_CACHE: "OrderedDict[str, bytes]" = OrderedDict()
_TTS_CACHE_MAX = 40

VOCES_NEURALES = [
    {"id": "es-PE-CamilaNeural", "nombre": "Camila — Perú (Natural HD ⭐)", "rate": "+6%", "pitch": "+2Hz"},
    {"id": "es-MX-DaliaNeural", "nombre": "Dalia — México (Estilo Siri)", "rate": "+5%", "pitch": "+1Hz"},
    {"id": "es-CO-SalomeNeural", "nombre": "Salomé — Colombia (Juvenil)", "rate": "+6%", "pitch": "+2Hz"},
    {"id": "es-AR-ElenaNeural", "nombre": "Elena — Argentina (Cálida)", "rate": "+5%", "pitch": "+1Hz"},
    {"id": "es-ES-ElviraNeural", "nombre": "Elvira — España (Ejecutiva)", "rate": "+4%", "pitch": "+0Hz"},
]
_VOCES_MAP = {v["id"]: v for v in VOCES_NEURALES}


def _norm_cod(val: Any) -> str:
    s = str(val or "").strip()
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s.zfill(3) if s.isdigit() else s


def _fmt_usd(val: float) -> str:
    return f"${val:,.0f}" if abs(val) >= 1000 else f"${val:,.2f}"


def _cargar_metas_periodo(periodo_ym: str) -> Tuple[Dict[str, float], Dict[str, dict]]:
    metas_zona: Dict[str, float] = {}
    metas_asesor: Dict[str, dict] = {}
    db_path = settings.db_config
    if not db_path or not os.path.exists(db_path):
        return metas_zona, metas_asesor
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute(
            """
            SELECT cod_asesor, asesor, UPPER(TRIM(COALESCE(ubi, ''))), TRIM(COALESCE(zona, '')), COALESCE(meta_venta_usd, 0), COALESCE(meta_mg_pct, 0)
            FROM metas_asesores_periodo
            WHERE periodo = ?
            """,
            (periodo_ym,),
        ).fetchall()
        for cod, nom, ubi, sede, m_usd, m_mg in rows:
            ck = _norm_cod(cod)
            val = float(m_usd or 0.0)
            if ubi:
                metas_zona[ubi] = metas_zona.get(ubi, 0.0) + val
            if ck:
                metas_asesor[ck] = {
                    "cod": ck,
                    "asesor": str(nom or ck).strip(),
                    "ubi": ubi,
                    "sede": str(sede or "").strip(),
                    "meta_usd": val,
                    "meta_mg_pct": float(m_mg or 0.0),
                }
    except Exception:
        pass
    finally:
        conn.close()
    return metas_zona, metas_asesor


def _limites_iqr(serie: pd.Series) -> Tuple[float, float, float]:
    vals = pd.to_numeric(serie, errors="coerce").dropna()
    if len(vals) < 8:
        return 0.0, float("inf"), 0.0
    q1 = float(vals.quantile(0.25))
    q3 = float(vals.quantile(0.75))
    iqr = max(0.0, q3 - q1)
    upper = q3 + 1.5 * iqr
    mediana = float(vals.median())
    return q1, upper, mediana


def _calcular_churn_clientes(
    df_fac: pd.DataFrame,
    fechas_dt: pd.Series,
    ref_date: date,
    scope: DataScope,
    limite: int = 12,
) -> Tuple[List[dict], float]:
    """Detector de Clientes en Riesgo de Fuga (Churn Early Warning).
    Aprende la cadencia mediana de compra de cada cliente sobre los ultimos 365 dias
    y alerta cuando supera 1.6x-2.2x su frecuencia normal antes de volverse inactivo.
    """
    if not isinstance(df_fac, pd.DataFrame) or df_fac.empty or "cliente" not in df_fac.columns:
        return [], 0.0

    # Ventana de aprendizaje: ultimos 365 dias hasta ref_date
    inicio_ts = pd.Timestamp(ref_date) - pd.Timedelta(days=365)
    fin_ts = pd.Timestamp(ref_date)
    mask = (fechas_dt >= inicio_ts) & (fechas_dt <= fin_ts)

    if "canal_rep" in df_fac.columns:
        mask &= df_fac["canal_rep"].fillna("").astype(str).str.strip().str.upper() == "MOSTRADOR"

    sub = df_fac.loc[mask].copy()
    if sub.empty:
        return [], 0.0

    if scope.cod_asesor:
        target_cod = _norm_cod(scope.cod_asesor)
        sub = sub[sub["cod_asesor"].fillna("").astype(str).map(_norm_cod) == target_cod]
    elif scope.ubi_scope:
        target_ubi = scope.ubi_scope.strip().upper()
        sub = sub[sub["ubi"].fillna("").astype(str).str.strip().str.upper() == target_ubi]
    if sub.empty:
        return [], 0.0

    sub["_venta"] = pd.to_numeric(sub["valor_venta_usd"], errors="coerce").fillna(0.0)
    sub = sub[sub["_venta"] > 0]
    if sub.empty:
        return [], 0.0

    # Excluir clientes genericos/oficina y agrupar por RUC o nombre normalizado
    # (evita falsos positivos por variaciones como "S.A.C." vs "S. A. C.")
    sub["_cli_raw"] = sub["cliente"].fillna("").astype(str).str.strip()
    sub = sub[(sub["_cli_raw"] != "") & (~sub["_cli_raw"].str.upper().str.contains("TRACTO CAMIONES|CLIENTES VARIOS|SIN NOMBRE", na=False))]
    sub["_cod"] = sub["cod_asesor"].fillna("").astype(str).map(_norm_cod)
    sub = sub[sub["_cod"] != "001"]
    if sub.empty:
        return [], 0.0

    def _norm_entity_key(nom: str, ruc: str) -> str:
        r_clean = re.sub(r"\D+", "", str(ruc or ""))
        if len(r_clean) >= 8:
            return f"RUC:{r_clean}"
        return "NOM:" + re.sub(r"[^A-Z0-9]+", "", str(nom or "").upper())

    rucs = sub["cliente_ruc"].tolist() if "cliente_ruc" in sub.columns else [""] * len(sub)
    sub["_cli_key"] = [_norm_entity_key(n, r) for n, r in zip(sub["_cli_raw"].tolist(), rucs)]

    sub["_fdt"] = pd.to_datetime(sub["fecha"], errors="coerce").dt.normalize()
    sub = sub.dropna(subset=["_fdt"])

    # Ventas totales y ultimo nombre/asesor/zona/sede por entidad cliente
    sub_ord = sub.sort_values("_fdt")
    meta_cli = sub_ord.groupby("_cli_key", sort=False).agg(
        cli_nombre=("_cli_raw", "last"),
        venta_hist=("_venta", "sum"),
        ultima_fecha=("_fdt", "max"),
        asesor=("asesor", "last"),
        zona=("ubi", "last"),
        sede=("sede", "last"),
        n_docs=("_venta", "count"),
    )
    # Solo clientes recurrentes (>= 4 compras distintas y >= $1,500 en el año)
    candidatos = meta_cli[(meta_cli["n_docs"] >= 4) & (meta_cli["venta_hist"] >= 1500.0)]
    if candidatos.empty:
        return [], 0.0

    sub_cand = sub_ord[sub_ord["_cli_key"].isin(candidatos.index)]
    fechas_unicas = sub_cand[["_cli_key", "_fdt"]].drop_duplicates().sort_values(["_cli_key", "_fdt"])

    churn_list: List[dict] = []
    valor_riesgo_total = 0.0

    for cli_key, grp_f in fechas_unicas.groupby("_cli_key", sort=False):
        ds = grp_f["_fdt"].tolist()
        if len(ds) < 4:
            continue
        gaps = [(ds[i] - ds[i - 1]).days for i in range(1, len(ds)) if (ds[i] - ds[i - 1]).days > 0]
        if len(gaps) < 3:
            continue
        freq_med = float(pd.Series(gaps).median())
        if freq_med < 2 or freq_med > 90:
            continue

        info = candidatos.loc[cli_key]
        cli_nom = str(info["cli_nombre"])
        ult_dt = info["ultima_fecha"]
        dias_sin = int((fin_ts - ult_dt).days)
        if dias_sin < max(10, int(round(freq_med * 1.45))):
            continue
        # Si lleva mas de 120 dias, ya es inactivo historico; aqui queremos alerta TEMPRANA de fuga
        if dias_sin > 120:
            continue

        ratio = round(dias_sin / freq_med, 2)
        if ratio < 1.45:
            continue
        riesgo = "CRITICO" if (ratio >= 2.2 or dias_sin - freq_med >= 25) else "ALTO"
        venta_hist = round(float(info["venta_hist"]), 2)
        venta_mensual_est = round(venta_hist / 12.0, 2)
        valor_riesgo_total += venta_mensual_est

        churn_list.append({
            "cliente": str(cli_nom)[:40],
            "asesor": str(info["asesor"] or "-")[:26],
            "zona": str(info["zona"] or "-").strip().upper(),
            "sede": str(info["sede"] or "-").strip(),
            "frecuencia_dias": int(round(freq_med)),
            "dias_sin_comprar": dias_sin,
            "atraso_dias": max(1, int(round(dias_sin - freq_med))),
            "ratio_fuga": ratio,
            "riesgo": riesgo,
            "venta_hist_usd": venta_hist,
            "venta_mensual_est_usd": venta_mensual_est,
            "ultima_fecha": ult_dt.strftime("%Y-%m-%d"),
            "score_impacto": venta_mensual_est * ratio,
        })

    churn_list.sort(key=lambda x: x["score_impacto"], reverse=True)
    for x in churn_list:
        x.pop("score_impacto", None)

    return churn_list[:limite], round(valor_riesgo_total, 2)


_MAESTRO_REF_CACHE: Dict[str, Any] = {
    "db_sig": None,
    "costos": {},
}


def _obtener_costos_techo_maestro() -> Dict[str, Tuple[float, float]]:
    """Mapa SKU -> (stock_actual, costo_techo_usd). Respeta regla: SIN STOCK => costo 0."""
    db_path = settings.db_cache
    if not db_path or not os.path.exists(db_path):
        return {}
    sig = version_dbs()[0]
    if _MAESTRO_REF_CACHE["db_sig"] == sig and _MAESTRO_REF_CACHE["costos"]:
        return _MAESTRO_REF_CACHE["costos"]
    out: Dict[str, Tuple[float, float]] = {}
    try:
        with sqlite3.connect(db_path, timeout=10) as cn:
            ex = cn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cache_maestro_stock_erp'"
            ).fetchone()
            if ex:
                cols = {r[1] for r in cn.execute("PRAGMA table_info(cache_maestro_stock_erp)").fetchall()}
                c_stk = "COALESCE(stock_actual, 0)" if "stock_actual" in cols else "1"
                c_tec = (
                    "COALESCE(NULLIF(costo_techo_usd, 0), costo_usd, 0)"
                    if "costo_techo_usd" in cols
                    else "COALESCE(costo_usd, 0)"
                )
                for sku, stk, tec in cn.execute(
                    f"SELECT UPPER(TRIM(codigo)), {c_stk}, {c_tec} FROM cache_maestro_stock_erp WHERE codigo IS NOT NULL"
                ):
                    if not sku:
                        continue
                    stk_f = float(stk or 0.0)
                    tec_f = float(tec or 0.0) if stk_f > 0 else 0.0
                    out[str(sku)] = (stk_f, tec_f)
    except Exception:
        return _MAESTRO_REF_CACHE["costos"] or {}
    _MAESTRO_REF_CACHE["db_sig"] = sig
    _MAESTRO_REF_CACHE["costos"] = out
    return out


def _detectar_precios_bajos_hoy(
    pack: dict,
    pack_emb: Optional[dict],
    fecha_foco: str,
    scope: DataScope,
) -> dict:
    """Detecta repuestos vendidos HOY con precios anormalmente bajos vs Precio Minimo, Lista o Costo Techo.

    Seguridad RBAC: costo_techo_usd y margen_pct SOLO se incluyen para ADMIN_MAESTRO,
    GERENCIA_REPUESTOS y JEFE_COMERCIAL. Roles operativos solo ven comparacion contra Precio Minimo / Lista.
    """
    rol_u = str(scope.rol or "").strip().upper()
    puede_ver_costo = rol_u in ("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL")
    vacio = {
        "puede_ver_costo": puede_ver_costo,
        "total_alertas": 0,
        "bajo_costo_cnt": 0,
        "bajo_minimo_cnt": 0,
        "margen_bajo_cnt": 0,
        "fuga_bajo_minimo_usd": 0.0,
        "items": [],
    }
    df_items = pack.get("df_items") if isinstance(pack, dict) else None
    if not isinstance(df_items, pd.DataFrame) or df_items.empty or "fecha" not in df_items.columns:
        return vacio

    mask = (df_items["fecha"].astype(str).str[:10] == fecha_foco) & (df_items["tipo_clean"] != "NC")
    if "canal_rep" in df_items.columns:
        mask &= df_items["canal_rep"] == "MOSTRADOR"
    sub = df_items.loc[mask].copy()
    if sub.empty:
        return vacio

    if scope.cod_asesor:
        t_cod = _norm_cod(scope.cod_asesor)
        sub = sub[sub["cod_norm"].astype(str) == t_cod]
    elif scope.ubi_scope:
        t_ubi = scope.ubi_scope.strip().upper()
        sub = sub[sub["ubi_display"].fillna("").astype(str).str.upper() == t_ubi]
    sub = sub[(sub["cod_norm"] != "001") & (sub["cantidad"] > 0) & (sub["valor_venta_usd"] > 0)]
    if sub.empty:
        return vacio

    # Precios de referencia (Minimo y Lista) desde cotizaciones y pedidos del periodo en RAM
    p_min_map: Dict[str, float] = {}
    p_lista_map: Dict[str, float] = {}
    if isinstance(pack_emb, dict):
        df_c = pack_emb.get("df_cot")
        if isinstance(df_c, pd.DataFrame) and not df_c.empty and "Codigo_Repuesto" in df_c.columns:
            cols_c = set(df_c.columns)
            if "Precio_Minimo_USD" in cols_c or "Precio_Base_USD" in cols_c:
                tmp_c = pd.DataFrame({
                    "sku": df_c["Codigo_Repuesto"].fillna("").astype(str).str.strip().str.upper(),
                    "pmin": pd.to_numeric(df_c.get("Precio_Minimo_USD", 0.0), errors="coerce").fillna(0.0),
                    "plis": pd.to_numeric(df_c.get("Precio_Base_USD", 0.0), errors="coerce").fillna(0.0),
                })
                tmp_c = tmp_c[(tmp_c["sku"] != "") & ((tmp_c["pmin"] > 0) | (tmp_c["plis"] > 0))]
                if not tmp_c.empty:
                    gc_p = tmp_c.groupby("sku", sort=False).max()
                    for sk_k, r_p in gc_p.iterrows():
                        if float(r_p["pmin"]) > 0:
                            p_min_map[str(sk_k)] = float(r_p["pmin"])
                        if float(r_p["plis"]) > 0:
                            p_lista_map[str(sk_k)] = float(r_p["plis"])
        df_p = pack_emb.get("df_ped")
        if isinstance(df_p, pd.DataFrame) and not df_p.empty and "Codigo_Repuesto" in df_p.columns and "Precio_Base_USD" in df_p.columns:
            tmp_p = pd.DataFrame({
                "sku": df_p["Codigo_Repuesto"].fillna("").astype(str).str.strip().str.upper(),
                "plis": pd.to_numeric(df_p["Precio_Base_USD"], errors="coerce").fillna(0.0),
            })
            tmp_p = tmp_p[(tmp_p["sku"] != "") & (tmp_p["plis"] > 0)]
            if not tmp_p.empty:
                for sk_k, val_l in tmp_p.groupby("sku", sort=False)["plis"].max().items():
                    if str(sk_k) not in p_lista_map and float(val_l) > 0:
                        p_lista_map[str(sk_k)] = float(val_l)

    costos_map = _obtener_costos_techo_maestro() if puede_ver_costo else {}
    doc_map = {}
    df_fac_all = pack.get("df_fac")
    if isinstance(df_fac_all, pd.DataFrame) and not df_fac_all.empty:
        f_hoy = df_fac_all[df_fac_all["fecha"].astype(str).str[:10] == fecha_foco]
        doc_map = dict(zip(f_hoy["comprobante_clean"].astype(str), f_hoy["nro_documento"].astype(str)))

    alertas: List[dict] = []
    bajo_costo_cnt = 0
    bajo_minimo_cnt = 0
    margen_bajo_cnt = 0
    fuga_total_usd = 0.0
    vistos_doc_sku = set()

    for r in sub.to_dict("records"):
        sku = str(r.get("Codigo_Repuesto") or "").strip().upper()
        if not sku:
            continue
        comp_id = str(r.get("comprobante_clean") or "")
        key_ds = (comp_id, sku)
        if key_ds in vistos_doc_sku:
            continue
        cant = float(r.get("cantidad") or 0.0)
        venta_l = float(r.get("valor_venta_usd") or 0.0)
        if cant <= 0 or venta_l <= 1.0:
            continue
        p_unit = round(venta_l / cant, 2)
        p_min = round(p_min_map.get(sku, 0.0), 2)
        p_lis = round(p_lista_map.get(sku, 0.0), 2)
        stk_m, c_techo = costos_map.get(sku, (0.0, 0.0)) if puede_ver_costo else (0.0, 0.0)

        es_bajo_costo = bool(puede_ver_costo and stk_m > 0 and c_techo > 0 and p_unit <= c_techo)
        es_bajo_min = bool(p_min > 0 and p_unit < (p_min * 0.985) and (p_min - p_unit) >= 0.30)
        mg_pct = (
            round(((p_unit - c_techo) / p_unit) * 100.0, 1)
            if (puede_ver_costo and stk_m > 0 and c_techo > 0 and p_unit > 0)
            else None
        )
        es_mg_bajo = bool(puede_ver_costo and mg_pct is not None and mg_pct < 12.0)
        dcto_lista_pct = round(((p_lis - p_unit) / p_lis) * 100.0, 1) if (p_lis > p_unit and p_lis > 0) else 0.0
        es_dcto_extremo = bool(p_min <= 0 and dcto_lista_pct >= 32.0 and venta_l >= 15.0)

        if not (es_bajo_costo or es_bajo_min or es_mg_bajo or es_dcto_extremo):
            continue

        vistos_doc_sku.add(key_ds)
        fuga_item = round(max(0.0, (p_min - p_unit) * cant), 2) if es_bajo_min else 0.0
        fuga_total_usd += fuga_item

        if es_bajo_costo:
            bajo_costo_cnt += 1
            motivo = "BAJO COSTO"
            severidad = "CRITICO"
            prioridad = 1000 + abs(c_techo - p_unit) * cant
        elif es_bajo_min:
            bajo_minimo_cnt += 1
            diff_min_pct = round(((p_min - p_unit) / p_min) * 100.0, 1)
            motivo = f"BAJO MÍNIMO (-{diff_min_pct}%)"
            severidad = "CRITICO" if (diff_min_pct >= 8.0 or (mg_pct is not None and mg_pct < 10.0)) else "ALERTA"
            prioridad = 500 + fuga_item + (20.0 - (mg_pct if mg_pct is not None else 15.0))
        elif es_mg_bajo:
            margen_bajo_cnt += 1
            motivo = f"MARGEN BAJO ({mg_pct}%)"
            severidad = "CRITICO" if (mg_pct is not None and mg_pct < 7.0) else "ALERTA"
            prioridad = 250 + (15.0 - float(mg_pct or 0.0)) * 5.0
        else:
            motivo = f"DCTO. ALTO (-{dcto_lista_pct}%)"
            severidad = "ALERTA"
            prioridad = 100 + dcto_lista_pct

        fh_s = str(r.get("fecha_hora") or "")
        hora_s = fh_s[11:16] if len(fh_s) >= 16 and fh_s[11:13].isdigit() else "Hoy"
        nro_doc = doc_map.get(comp_id) or str(r.get("doc_fiscal") or f"#{comp_id}")

        item_out = {
            "sku": sku,
            "descripcion": str(r.get("Descripcion_Repuesto") or "")[:38],
            "doc": nro_doc,
            "hora": hora_s,
            "asesor": str(r.get("asesor_display") or "-")[:24],
            "sede": str(r.get("sede_display") or "-"),
            "zona": str(r.get("ubi_display") or "-"),
            "cliente": str(r.get("cliente_clean") or "-")[:32],
            "cantidad": round(cant, 2),
            "precio_vendido_usd": p_unit,
            "precio_minimo_usd": p_min,
            "precio_lista_usd": p_lis,
            "dcto_lista_pct": dcto_lista_pct,
            "fuga_minimo_usd": fuga_item,
            "motivo": motivo,
            "severidad": severidad,
            "_prio": prioridad,
        }
        if puede_ver_costo:
            item_out["costo_techo_usd"] = round(c_techo, 2) if stk_m > 0 else 0.0
            item_out["margen_pct"] = mg_pct
        alertas.append(item_out)

    alertas.sort(key=lambda x: x["_prio"], reverse=True)
    for x in alertas:
        x.pop("_prio", None)

    return {
        "puede_ver_costo": puede_ver_costo,
        "total_alertas": len(alertas),
        "bajo_costo_cnt": bajo_costo_cnt,
        "bajo_minimo_cnt": bajo_minimo_cnt,
        "margen_bajo_cnt": margen_bajo_cnt,
        "fuga_bajo_minimo_usd": round(fuga_total_usd, 2),
        "items": alertas[:12],
    }


def _calcular_pulso_hoy_en_vivo(
    pack: dict,
    sub_meta: pd.DataFrame,
    p_clean: str,
    hoy: date,
    scope: DataScope,
    metas_asesor: Dict[str, dict],
    ritmo_diario_actual: float,
    ritmo_diario_necesario: float,
    meta_total: float,
    dias_mes: int,
    serie_diaria: List[dict],
) -> dict:
    """Construye radiografia en tiempo real de HOY: facturacion, NC, cotizaciones, pedidos, horas y ultimas ventas."""
    from app_embudo.core.data_loader import cargar_periodo_en_memoria

    hoy_iso = hoy.strftime("%Y-%m-%d")
    es_mes_actual = p_clean == hoy.strftime("%Y-%m")

    # Si se consulta un mes historico cerrado, tomar el ultimo dia con actividad de ese mes
    fecha_foco = hoy_iso
    if not es_mes_actual and serie_diaria:
        fecha_foco = str(serie_diaria[-1]["fecha"])

    sub_hoy = (
        sub_meta[sub_meta["fecha"].astype(str).str[:10] == fecha_foco].copy()
        if (isinstance(sub_meta, pd.DataFrame) and not sub_meta.empty and "fecha" in sub_meta.columns)
        else pd.DataFrame()
    )

    fac_h = sub_hoy[~sub_hoy["_es_nc"]] if not sub_hoy.empty else pd.DataFrame()
    nc_h = sub_hoy[sub_hoy["_es_nc"]] if not sub_hoy.empty else pd.DataFrame()

    venta_neta_hoy = round(float(sub_hoy["_venta"].sum()), 2) if not sub_hoy.empty else 0.0
    venta_bruta_hoy = round(float(fac_h["_venta"].sum()), 2) if not fac_h.empty else 0.0
    monto_nc_hoy = round(abs(float(nc_h["_venta"].sum())), 2) if not nc_h.empty else 0.0
    n_fac_hoy = int(len(fac_h))
    n_nc_hoy = int(len(nc_h))
    ticket_hoy = round(venta_bruta_hoy / n_fac_hoy, 2) if n_fac_hoy > 0 else 0.0

    meta_diaria_base = round(meta_total / max(1, dias_mes), 2) if meta_total > 0 else 0.0
    meta_hoy_obj = round(ritmo_diario_necesario if ritmo_diario_necesario > 0 else meta_diaria_base, 2)
    avance_hoy_pct = round((venta_neta_hoy * 100.0 / meta_hoy_obj), 1) if meta_hoy_obj > 0 else 0.0

    # Comparar contra el ultimo dia activo anterior (ej. ayer o sabado)
    prev_dias = [d for d in serie_diaria if str(d.get("fecha")) < fecha_foco and float(d.get("venta_usd") or 0) > 0]
    ayer_fecha = prev_dias[-1]["fecha"] if prev_dias else ""
    venta_ayer = round(float(prev_dias[-1]["venta_usd"]), 2) if prev_dias else 0.0
    vs_prom_pct = (
        round(((venta_neta_hoy - ritmo_diario_actual) * 100.0 / ritmo_diario_actual), 1)
        if ritmo_diario_actual > 1
        else 0.0
    )

    # Ventas de HOY por zona
    zonas_hoy: List[dict] = []
    zonas_orden = ["CENTRO", "NORTE", "SUR"]
    if scope.ubi_scope:
        zonas_orden = [scope.ubi_scope.strip().upper()]
    if not sub_hoy.empty:
        gz_h = sub_hoy.groupby("_ubi", sort=False).agg(
            venta_usd=("_venta", "sum"),
            fac_cnt=("_es_nc", lambda s: int((~s).sum())),
            nc_cnt=("_es_nc", "sum"),
            nc_usd=("_venta", lambda s: abs(float(s[s < 0].sum()))),
        )
        for zk in zonas_orden:
            vz = round(float(gz_h.loc[zk, "venta_usd"]), 2) if zk in gz_h.index else 0.0
            fz = int(gz_h.loc[zk, "fac_cnt"]) if zk in gz_h.index else 0
            nz = int(gz_h.loc[zk, "nc_cnt"]) if zk in gz_h.index else 0
            pct_z = round((vz * 100.0 / venta_neta_hoy), 1) if venta_neta_hoy > 0 else 0.0
            zonas_hoy.append({"zona": zk, "venta_usd": vz, "facturas": fz, "nc_cnt": nz, "pct_hoy": pct_z})
    else:
        for zk in zonas_orden:
            zonas_hoy.append({"zona": zk, "venta_usd": 0.0, "facturas": 0, "nc_cnt": 0, "pct_hoy": 0.0})

    # Top asesores que ya vendieron HOY y conteo de asesores con $0 hoy
    top_asesores_hoy: List[dict] = []
    cods_con_venta_hoy = set()
    if not sub_hoy.empty:
        ga_h = (
            sub_hoy.groupby(["_cod", "asesor", "_ubi", "_sede"], sort=False)
            .agg(
                venta_usd=("_venta", "sum"),
                fac_cnt=("_es_nc", lambda s: int((~s).sum())),
                nc_cnt=("_es_nc", "sum"),
            )
            .reset_index()
            .rename(columns={"_cod": "cod_g", "_ubi": "ubi_g", "_sede": "sede_g"})
        )
        cods_con_venta_hoy = {str(r.cod_g) for r in ga_h.itertuples(index=False) if float(r.venta_usd) > 0}
        ga_top = ga_h[ga_h["venta_usd"] > 0].sort_values("venta_usd", ascending=False).head(6)
        for r in ga_top.itertuples(index=False):
            top_asesores_hoy.append({
                "cod": str(r.cod_g),
                "asesor": str(r.asesor or r.cod_g)[:28],
                "zona": str(r.ubi_g),
                "sede": str(r.sede_g),
                "venta_usd": round(float(r.venta_usd), 2),
                "facturas": int(r.fac_cnt),
                "nc_cnt": int(r.nc_cnt),
            })

    activos_con_meta = [ck for ck, inf in metas_asesor.items() if float(inf.get("meta_usd") or 0) > 0]
    asesores_sin_venta_hoy = sum(1 for ck in activos_con_meta if ck not in cods_con_venta_hoy)

    # Curva horaria de HOY (07h a hora actual / 20h)
    hora_max = min(20, max(12, datetime.now().hour)) if es_mes_actual else 20
    mapa_horas: Dict[int, Tuple[float, int]] = {}
    if not sub_hoy.empty and "fecha_hora" in sub_hoy.columns:
        fh_s = sub_hoy["fecha_hora"].fillna("").astype(str)
        horas_ext = pd.to_numeric(fh_s.str.slice(11, 13), errors="coerce").fillna(-1).astype(int)
        sub_h_valid = sub_hoy[(horas_ext >= 7) & (horas_ext <= 21)].assign(_hh=horas_ext[(horas_ext >= 7) & (horas_ext <= 21)])
        if not sub_h_valid.empty:
            gh = sub_h_valid.groupby("_hh", sort=True).agg(
                venta=("_venta", "sum"),
                docs=("_es_nc", lambda s: int((~s).sum())),
            )
            for hh_k, row_h in gh.iterrows():
                hh_i = int(hh_k)
                hora_max = max(hora_max, hh_i)
                mapa_horas[hh_i] = (round(float(row_h["venta"]), 2), int(row_h["docs"]))

    por_hora_hoy: List[dict] = []
    for hh in range(7, hora_max + 1):
        v_h, d_h = mapa_horas.get(hh, (0.0, 0))
        por_hora_hoy.append({"hora": f"{hh:02d}:00", "venta_usd": v_h, "facturas": d_h})

    # Ultimas 8 operaciones emitidas HOY (FA/BV/NC)
    ultimas_ops: List[dict] = []
    if not sub_hoy.empty:
        ord_cols = ["fecha_hora", "comprobante_clean"] if "fecha_hora" in sub_hoy.columns else ["comprobante_clean"]
        recientes = sub_hoy.sort_values(ord_cols, ascending=False).head(8)
        for r in recientes.to_dict("records"):
            fh_txt = str(r.get("fecha_hora") or "")
            hh_mm = fh_txt[11:16] if len(fh_txt) >= 16 and fh_txt[11:13].isdigit() else "Hoy"
            es_nc_op = bool(r.get("_es_nc"))
            ultimas_ops.append({
                "hora": hh_mm,
                "doc": str(r.get("nro_documento") or r.get("comprobante_clean") or "-"),
                "tipo": "NC" if es_nc_op else "FACTURA",
                "cliente": str(r.get("cliente") or "-")[:36],
                "asesor": str(r.get("asesor") or "-")[:24],
                "sede": str(r.get("_sede") or "-"),
                "zona": str(r.get("_ubi") or "-"),
                "monto_usd": round(float(r.get("_venta") or 0.0), 2),
            })

    # Embudo comercial de HOY (cotizaciones + pedidos + pendientes de facturar) desde RAM
    cot_hoy_docs = 0
    cot_hoy_usd = 0.0
    ped_hoy_docs = 0
    ped_hoy_usd = 0.0
    ped_pend_hoy_docs = 0
    ped_pend_hoy_usd = 0.0
    ped_pend_mes_docs = 0
    ped_pend_mes_usd = 0.0
    ultima_sync_sql = ""
    pack_emb = None

    try:
        pack_emb = cargar_periodo_en_memoria(p_clean.replace("-", "_"))
        if pack_emb:
            ultima_sync_sql = str(pack_emb.get("ultima_sync") or "")
            df_c = pack_emb.get("df_cot")
            df_p = pack_emb.get("df_ped")

            if isinstance(df_c, pd.DataFrame) and not df_c.empty:
                mc = df_c["Estado_Cotizacion"].fillna("") != "AN"
                if scope.cod_asesor and "Cod_Asesor_Norm" in df_c.columns:
                    mc &= df_c["Cod_Asesor_Norm"].astype(str) == _norm_cod(scope.cod_asesor)
                elif scope.ubi_scope and "Ubi_Asesor" in df_c.columns:
                    mc &= df_c["Ubi_Asesor"].fillna("").astype(str).str.upper() == scope.ubi_scope.strip().upper()
                mc_hoy = mc & (df_c["Dia"].fillna("").astype(str) == fecha_foco)
                sub_c_hoy = df_c.loc[mc_hoy]
                if not sub_c_hoy.empty:
                    cot_hoy_docs = int(sub_c_hoy["Nro_Cotizacion"].nunique())
                    cot_hoy_usd = round(float(sub_c_hoy["Monto_Cotizado_Neto_USD"].sum()), 2)

            if isinstance(df_p, pd.DataFrame) and not df_p.empty:
                mp = df_p["Estado_Pedido"].fillna("") != "AN"
                if scope.cod_asesor and "Cod_Asesor_Norm" in df_p.columns:
                    mp &= df_p["Cod_Asesor_Norm"].astype(str) == _norm_cod(scope.cod_asesor)
                elif scope.ubi_scope and "Ubi_Asesor" in df_p.columns:
                    mp &= df_p["Ubi_Asesor"].fillna("").astype(str).str.upper() == scope.ubi_scope.strip().upper()

                sub_p_mes = df_p.loc[mp]
                if not sub_p_mes.empty:
                    m_pend_m = (sub_p_mes["Tiene_Factura"].fillna("NO") != "SI") | (
                        sub_p_mes.get("Estatus_Pedido_Embudo", pd.Series("", index=sub_p_mes.index)).fillna("")
                        == "PENDIENTE_DE_FACTURAR"
                    )
                    sub_pend_m = sub_p_mes.loc[m_pend_m]
                    if not sub_pend_m.empty:
                        ped_pend_mes_docs = int(sub_pend_m["Nro_Pedido"].nunique())
                        pend_val_m = (
                            sub_pend_m["Monto_Pedido_Neto_USD"] - sub_pend_m["Monto_Facturado_Pedido_USD"].fillna(0.0)
                        ).clip(lower=0.0)
                        ped_pend_mes_usd = round(float(pend_val_m.sum()), 2)

                    sub_p_hoy = sub_p_mes[sub_p_mes["Dia"].fillna("").astype(str) == fecha_foco]
                    if not sub_p_hoy.empty:
                        ped_hoy_docs = int(sub_p_hoy["Nro_Pedido"].nunique())
                        ped_hoy_usd = round(float(sub_p_hoy["Monto_Pedido_Neto_USD"].sum()), 2)
                        m_pend_h = (sub_p_hoy["Tiene_Factura"].fillna("NO") != "SI") | (
                            sub_p_hoy.get("Estatus_Pedido_Embudo", pd.Series("", index=sub_p_hoy.index)).fillna("")
                            == "PENDIENTE_DE_FACTURAR"
                        )
                        sub_pend_h = sub_p_hoy.loc[m_pend_h]
                        if not sub_pend_h.empty:
                            ped_pend_hoy_docs = int(sub_pend_h["Nro_Pedido"].nunique())
                            pend_val_h = (
                                sub_pend_h["Monto_Pedido_Neto_USD"] - sub_pend_h["Monto_Facturado_Pedido_USD"].fillna(0.0)
                            ).clip(lower=0.0)
                            ped_pend_hoy_usd = round(float(pend_val_h.sum()), 2)
    except Exception:
        pass

    precios_bajos = _detectar_precios_bajos_hoy(
        pack=pack,
        pack_emb=pack_emb,
        fecha_foco=fecha_foco,
        scope=scope,
    )

    return {
        "fecha": fecha_foco,
        "es_hoy_real": es_mes_actual,
        "ultima_sync_sql": ultima_sync_sql,
        "hora_servidor": datetime.now().strftime("%H:%M:%S"),
        "venta_neta_usd": venta_neta_hoy,
        "venta_bruta_usd": venta_bruta_hoy,
        "facturas": n_fac_hoy,
        "nc_cnt": n_nc_hoy,
        "monto_nc_usd": monto_nc_hoy,
        "ticket_hoy_usd": ticket_hoy,
        "meta_hoy_usd": meta_hoy_obj,
        "avance_hoy_pct": avance_hoy_pct,
        "ayer_fecha": ayer_fecha,
        "venta_ayer_usd": venta_ayer,
        "vs_promedio_diario_pct": vs_prom_pct,
        "cotizaciones_hoy": cot_hoy_docs,
        "monto_cotizado_hoy_usd": cot_hoy_usd,
        "pedidos_hoy": ped_hoy_docs,
        "monto_pedido_hoy_usd": ped_hoy_usd,
        "pedidos_pendientes_hoy": ped_pend_hoy_docs,
        "monto_pendiente_hoy_usd": ped_pend_hoy_usd,
        "pedidos_pendientes_mes": ped_pend_mes_docs,
        "monto_pendiente_mes_usd": ped_pend_mes_usd,
        "asesores_activos_hoy": len(cods_con_venta_hoy),
        "asesores_sin_venta_hoy": asesores_sin_venta_hoy,
        "zonas_hoy": zonas_hoy,
        "top_asesores_hoy": top_asesores_hoy,
        "por_hora_hoy": por_hora_hoy,
        "ultimas_operaciones": ultimas_ops,
        "precios_bajos": precios_bajos,
    }


def _generar_diagnostico(periodo: str, scope: DataScope) -> dict:
    from app_embudo.domains.historico_yoy.engine import _obtener_pack_facturas_almacen

    hoy = date.today()
    p_clean = str(periodo or "").strip().replace("_", "-")
    if not re.match(r"^\d{4}-\d{2}$", p_clean):
        p_clean = hoy.strftime("%Y-%m")
    anio_i, mes_i = int(p_clean[:4]), int(p_clean[5:7])
    dias_mes = calendar.monthrange(anio_i, mes_i)[1]
    if anio_i == hoy.year and mes_i == hoy.month:
        dia_corte = min(hoy.day, dias_mes)
    elif (anio_i, mes_i) < (hoy.year, hoy.month):
        dia_corte = dias_mes
    else:
        dia_corte = 0
    ritmo_esperado_pct = round((dia_corte / dias_mes) * 100.0, 1) if dias_mes > 0 else 0.0

    ver_tuple = version_dbs()
    sync_ver = ver_tuple[3]
    pack = _obtener_pack_facturas_almacen(reglas=1)
    pack_id = id(pack)
    cache_key = (
        p_clean,
        scope.rol,
        scope.ubi_scope,
        scope.cod_asesor,
        dia_corte,
        pack_id,
        ver_tuple[0],
        sync_ver,
    )
    ahora = time.monotonic()
    hit = _BOT_CACHE.get(cache_key)
    if hit and (ahora - hit[0]) < _BOT_CACHE_TTL_SEG:
        return hit[1]

    df_fac = pack.get("df_fac") if isinstance(pack, dict) else None
    if not isinstance(df_fac, pd.DataFrame) or df_fac.empty:
        return {
            "ok": True,
            "periodo": p_clean,
            "score": 50,
            "estado": "SIN_DATOS",
            "saludo": "Aún no hay datos sincronizados para analizar.",
            "texto_voz": "Aún no hay datos sincronizados para analizar.",
            "hallazgos": [],
            "outliers_venta": [],
            "outliers_nc": [],
            "zonas": [],
            "asesores_riesgo": [],
            "asesores_estrella": [],
            "sedes_nc_alta": [],
            "kpis": {},
        }

    # Optimizar: filtrar por fecha y scope ANTES de copiar o mapear strings (20x mas rapido)
    fechas_dt = pd.to_datetime(df_fac["fecha"], errors="coerce")
    mask_mes = (fechas_dt.dt.year == anio_i) & (fechas_dt.dt.month == mes_i)

    # Periodo anterior para comparacion MoM al mismo corte
    if mes_i == 1:
        p_ant_y, p_ant_m = anio_i - 1, 12
    else:
        p_ant_y, p_ant_m = anio_i, mes_i - 1
    mask_ant = (fechas_dt.dt.year == p_ant_y) & (fechas_dt.dt.month == p_ant_m) & (fechas_dt.dt.day <= max(1, dia_corte))

    # Filtrar por canal mostrador para coherencia con metas de repuestos
    if "canal_rep" in df_fac.columns:
        c_ser = df_fac["canal_rep"].fillna("").astype(str).str.strip().str.upper()
        mask_most = c_ser == "MOSTRADOR"
        mask_mes &= mask_most
        mask_ant &= mask_most

    # Aplicar RBAC DataScope estricto (solo sobre filas filtradas del periodo!)
    sub = df_fac.loc[mask_mes].copy()
    sub_ant = df_fac.loc[mask_ant].copy()
    if scope.cod_asesor:
        target_cod = _norm_cod(scope.cod_asesor)
        if not sub.empty:
            sub = sub[sub["cod_asesor"].fillna("").astype(str).map(_norm_cod) == target_cod]
        if not sub_ant.empty:
            sub_ant = sub_ant[sub_ant["cod_asesor"].fillna("").astype(str).map(_norm_cod) == target_cod]
    elif scope.ubi_scope:
        target_ubi = scope.ubi_scope.strip().upper()
        if not sub.empty:
            sub = sub[sub["ubi"].fillna("").astype(str).str.strip().str.upper() == target_ubi]
        if not sub_ant.empty:
            sub_ant = sub_ant[sub_ant["ubi"].fillna("").astype(str).str.strip().str.upper() == target_ubi]

    # Excluir oficina 001 en metricas de asesores/metas
    if not sub.empty:
        sub["_cod"] = sub["cod_asesor"].fillna("").astype(str).map(_norm_cod)
        sub["_venta"] = pd.to_numeric(sub["valor_venta_usd"], errors="coerce").fillna(0.0)
        sub["_cant"] = pd.to_numeric(sub.get("cantidad_total", 0.0), errors="coerce").fillna(0.0)
        tipo_s = sub.get("tipo", pd.Series("", index=sub.index)).fillna("").astype(str).str.strip().str.upper()
        sub["_es_nc"] = tipo_s.str.contains("NC|NOT", na=False) | (tipo_s.eq("") & (sub["_venta"] < 0))
        sub["_ubi"] = sub.get("ubi", pd.Series("OTROS", index=sub.index)).fillna("OTROS").astype(str).str.strip().str.upper()
        sub["_sede"] = sub.get("sede", pd.Series("Sin Sede", index=sub.index)).fillna("Sin Sede").astype(str).str.strip()
        sub_meta = sub[sub["_cod"] != "001"].copy()
    else:
        sub_meta = sub

    venta_mes = float(sub_meta["_venta"].sum()) if not sub_meta.empty else 0.0
    venta_ant = float(pd.to_numeric(sub_ant["valor_venta_usd"], errors="coerce").fillna(0.0).sum()) if not sub_ant.empty else 0.0
    var_mom_pct = round(((venta_mes - venta_ant) * 100.0 / abs(venta_ant)), 1) if abs(venta_ant) > 1 else 0.0

    fac_df = sub_meta[~sub_meta["_es_nc"]] if not sub_meta.empty else pd.DataFrame()
    nc_df = sub_meta[sub_meta["_es_nc"]] if not sub_meta.empty else pd.DataFrame()

    total_fac = int(len(fac_df))
    total_nc = int(len(nc_df))
    monto_bruto = float(fac_df["_venta"].sum()) if not fac_df.empty else 0.0
    monto_nc = abs(float(nc_df["_venta"].sum())) if not nc_df.empty else 0.0
    tasa_nc_pct = round((monto_nc * 100.0 / monto_bruto), 2) if monto_bruto > 0 else 0.0
    unidades_netas = float(sub_meta["_cant"].sum()) if not sub_meta.empty else 0.0
    ticket_prom = round(monto_bruto / total_fac, 2) if total_fac > 0 else 0.0

    # Metas filtradas al scope
    metas_zona_all, metas_asesor_all = _cargar_metas_periodo(p_clean)
    if scope.cod_asesor:
        ma = metas_asesor_all.get(_norm_cod(scope.cod_asesor))
        meta_total = float(ma["meta_usd"]) if ma else 0.0
        metas_zona = {ma["ubi"]: meta_total} if (ma and ma.get("ubi")) else {}
        metas_asesor = {_norm_cod(scope.cod_asesor): ma} if ma else {}
    elif scope.ubi_scope:
        u_sc = scope.ubi_scope.strip().upper()
        meta_total = float(metas_zona_all.get(u_sc, 0.0))
        metas_zona = {u_sc: meta_total} if meta_total > 0 else {}
        metas_asesor = {k: v for k, v in metas_asesor_all.items() if v.get("ubi") == u_sc}
    else:
        meta_total = sum(metas_zona_all.values())
        metas_zona = metas_zona_all
        metas_asesor = metas_asesor_all

    avance_pct = round((venta_mes * 100.0 / meta_total), 1) if meta_total > 0 else 0.0
    brecha_usd = round(venta_mes - (meta_total * (ritmo_esperado_pct / 100.0)), 2) if meta_total > 0 else 0.0

    # Analisis por Zonas
    zonas_out: List[dict] = []
    if not sub_meta.empty:
        gz = sub_meta.groupby("_ubi", sort=False).agg(
            venta_usd=("_venta", "sum"),
            docs=("_es_nc", lambda s: int((~s).sum())),
            nc_cnt=("_es_nc", "sum"),
            nc_usd=("_venta", lambda s: abs(float(s[s < 0].sum()))),
        )
        for z_k in sorted(set(gz.index.tolist()) | set(metas_zona.keys())):
            if not z_k or z_k == "OTROS":
                continue
            vz = round(float(gz.loc[z_k, "venta_usd"]), 2) if z_k in gz.index else 0.0
            mz = round(float(metas_zona.get(z_k, 0.0)), 2)
            pz = round((vz * 100.0 / mz), 1) if mz > 0 else 0.0
            fz = int(gz.loc[z_k, "docs"]) if z_k in gz.index else 0
            ncz = int(gz.loc[z_k, "nc_cnt"]) if z_k in gz.index else 0
            ncz_usd = round(float(gz.loc[z_k, "nc_usd"]), 2) if z_k in gz.index else 0.0
            bruto_z = vz + ncz_usd
            tasa_z = round((ncz_usd * 100.0 / bruto_z), 2) if bruto_z > 0 else 0.0
            gap_ritmo = round(pz - ritmo_esperado_pct, 1) if mz > 0 else 0.0
            estado_z = "OK" if gap_ritmo >= 0 else ("ALERTA" if gap_ritmo >= -12 else "CRITICO")
            zonas_out.append({
                "zona": z_k,
                "venta_usd": vz,
                "meta_usd": mz,
                "avance_pct": pz,
                "gap_ritmo_pct": gap_ritmo,
                "facturas": fz,
                "nc_cnt": ncz,
                "nc_usd": ncz_usd,
                "tasa_nc_pct": tasa_z,
                "estado": estado_z,
            })
        zonas_out.sort(key=lambda x: x["gap_ritmo_pct"])

    # Analisis por Asesores (riesgo y estrellas)
    asesores_riesgo: List[dict] = []
    asesores_estrella: List[dict] = []
    if not sub_meta.empty and metas_asesor:
        ga = sub_meta.groupby("_cod", sort=False).agg(
            venta_usd=("_venta", "sum"),
            nc_cnt=("_es_nc", "sum"),
            nc_usd=("_venta", lambda s: abs(float(s[s < 0].sum()))),
            fac_cnt=("_es_nc", lambda s: int((~s).sum())),
        )
        filas_ase = []
        for ck, minfo in metas_asesor.items():
            m_usd = float(minfo["meta_usd"] or 0.0)
            if m_usd <= 0:
                continue
            v_usd = round(float(ga.loc[ck, "venta_usd"]), 2) if ck in ga.index else 0.0
            p_usd = round((v_usd * 100.0 / m_usd), 1)
            gap = round(p_usd - ritmo_esperado_pct, 1)
            falta_ritmo = round(max(0.0, m_usd * (ritmo_esperado_pct / 100.0) - v_usd), 2)
            nc_c = int(ga.loc[ck, "nc_cnt"]) if ck in ga.index else 0
            nc_u = round(float(ga.loc[ck, "nc_usd"]), 2) if ck in ga.index else 0.0
            bruto_a = v_usd + nc_u
            tasa_nc_a = round((nc_u * 100.0 / bruto_a), 2) if bruto_a > 0 else 0.0
            filas_ase.append({
                "cod": ck,
                "asesor": minfo["asesor"],
                "zona": minfo["ubi"],
                "sede": minfo["sede"],
                "venta_usd": v_usd,
                "meta_usd": round(m_usd, 2),
                "avance_pct": p_usd,
                "gap_ritmo_pct": gap,
                "falta_ritmo_usd": falta_ritmo,
                "nc_cnt": nc_c,
                "nc_usd": nc_u,
                "tasa_nc_pct": tasa_nc_a,
            })
        asesores_riesgo = sorted([a for a in filas_ase if a["gap_ritmo_pct"] < -5], key=lambda x: x["gap_ritmo_pct"])[:6]
        asesores_estrella = sorted([a for a in filas_ase if a["gap_ritmo_pct"] >= 0], key=lambda x: x["avance_pct"], reverse=True)[:5]

    # Sedes con mayor tasa de Notas de Credito
    sedes_nc_alta: List[dict] = []
    if not sub_meta.empty:
        gs = sub_meta.groupby(["_sede", "_ubi"], sort=False).agg(
            venta_neta=("_venta", "sum"),
            nc_cnt=("_es_nc", "sum"),
            nc_usd=("_venta", lambda s: abs(float(s[s < 0].sum()))),
            fac_cnt=("_es_nc", lambda s: int((~s).sum())),
        ).reset_index().rename(columns={"_sede": "sede_g", "_ubi": "ubi_g"})
        for r in gs.itertuples(index=False):
            bruto_s = float(r.venta_neta) + float(r.nc_usd)
            if bruto_s < 5000 or int(r.nc_cnt) == 0:
                continue
            tasa_s = round((float(r.nc_usd) * 100.0 / bruto_s), 2)
            sedes_nc_alta.append({
                "sede": str(r.sede_g),
                "zona": str(r.ubi_g),
                "venta_neta_usd": round(float(r.venta_neta), 2),
                "nc_cnt": int(r.nc_cnt),
                "nc_usd": round(float(r.nc_usd), 2),
                "tasa_nc_pct": tasa_s,
            })
        sedes_nc_alta.sort(key=lambda x: x["tasa_nc_pct"], reverse=True)
        sedes_nc_alta = sedes_nc_alta[:5]

    # OUTLIERS ESTADISTICOS (IQR) - Facturas atipicas muy altas y Notas de Credito atipicas
    outliers_venta: List[dict] = []
    iqr_upper_v = 0.0
    mediana_v = 0.0
    if not fac_df.empty:
        _, iqr_upper_v, mediana_v = _limites_iqr(fac_df["_venta"])
        umbral_v = max(iqr_upper_v, mediana_v * 5.0, 2500.0)
        top_out = fac_df[fac_df["_venta"] >= umbral_v].sort_values("_venta", ascending=False).head(6)
        for r in top_out.to_dict("records"):
            ratio = round(float(r["_venta"]) / max(mediana_v, 1.0), 1)
            outliers_venta.append({
                "doc": str(r.get("nro_documento") or r.get("comprobante_clean") or "-"),
                "fecha": str(r.get("fecha") or "")[:10],
                "cliente": str(r.get("cliente") or "-")[:42],
                "asesor": str(r.get("asesor") or "-")[:28],
                "sede": str(r.get("_sede") or "-"),
                "zona": str(r.get("_ubi") or "-"),
                "monto_usd": round(float(r["_venta"]), 2),
                "ratio_vs_mediana": ratio,
            })

    outliers_nc: List[dict] = []
    if not nc_df.empty:
        nc_abs = nc_df["_venta"].abs()
        _, iqr_upper_nc, med_nc = _limites_iqr(nc_abs)
        umbral_nc = max(iqr_upper_nc, med_nc * 3.0, 500.0)
        top_nc = nc_df.assign(_abs=nc_abs).sort_values("_abs", ascending=False).head(6)
        for r in top_nc.to_dict("records"):
            if float(r["_abs"]) < umbral_nc and len(outliers_nc) >= 3:
                break
            outliers_nc.append({
                "doc": str(r.get("nro_documento") or r.get("comprobante_clean") or "-"),
                "fecha": str(r.get("fecha") or "")[:10],
                "cliente": str(r.get("cliente") or "-")[:42],
                "asesor": str(r.get("asesor") or "-")[:28],
                "sede": str(r.get("_sede") or "-"),
                "zona": str(r.get("_ubi") or "-"),
                "monto_usd": round(float(r["_abs"]), 2),
                "es_extremo": float(r["_abs"]) >= umbral_nc,
            })

    # --- ANALITICA AVANZADA DE IA (Proyeccion, Momentum, Pareto, Ticket sin Outliers) ---
    dias_transcurridos = max(1, dia_corte)
    dias_restantes = max(0, dias_mes - dia_corte)
    ritmo_diario_actual = round(venta_mes / dias_transcurridos, 2)
    proyeccion_cierre_usd = round(ritmo_diario_actual * dias_mes, 2) if dia_corte > 0 else round(venta_mes, 2)
    proyeccion_pct = round((proyeccion_cierre_usd * 100.0 / meta_total), 1) if meta_total > 0 else 0.0
    falta_meta_usd = max(0.0, meta_total - venta_mes)
    ritmo_diario_necesario = round(falta_meta_usd / dias_restantes, 2) if (dias_restantes > 0 and meta_total > 0) else 0.0

    # Ticket promedio sin top 3 outliers (distorsion estadistica)
    ticket_sin_outliers = ticket_prom
    distorsion_outlier_pct = 0.0
    if not fac_df.empty and len(fac_df) > 6:
        fac_sin_top = fac_df.sort_values("_venta", ascending=False).iloc[3:]
        ticket_sin_outliers = round(float(fac_sin_top["_venta"].mean()), 2)
        if ticket_sin_outliers > 0:
            distorsion_outlier_pct = round(((ticket_prom - ticket_sin_outliers) * 100.0 / ticket_sin_outliers), 1)

    # Concentracion Pareto (Top 3 clientes sobre facturado bruto)
    top_clientes: List[dict] = []
    concentracion_top3_pct = 0.0
    if not fac_df.empty and "cliente" in fac_df.columns and monto_bruto > 0:
        gc = (
            fac_df.groupby(fac_df["cliente"].fillna("SIN NOMBRE").astype(str).str.strip(), sort=False)["_venta"]
            .sum()
            .sort_values(ascending=False)
            .head(5)
        )
        for idx_c, (cli_n, cli_v) in enumerate(gc.items()):
            pct_c = round(float(cli_v) * 100.0 / monto_bruto, 1)
            if idx_c < 3:
                concentracion_top3_pct += pct_c
            top_clientes.append({"cliente": cli_n[:38], "monto_usd": round(float(cli_v), 2), "pct": pct_c})
        concentracion_top3_pct = round(concentracion_top3_pct, 1)

    # Momentum: ultimos 5 dias activos vs 5 dias activos previos + serie diaria para graficos en chat
    momentum_pct = 0.0
    momentum_estado = "ESTABLE"
    serie_diaria: List[dict] = []
    if not sub_meta.empty and "fecha" in sub_meta.columns:
        gd = sub_meta.groupby(sub_meta["fecha"].astype(str).str[:10])["_venta"].sum().sort_index()
        for f_str, v_dia in gd.items():
            serie_diaria.append({"fecha": f_str, "label": f_str[8:10], "venta_usd": round(float(v_dia), 2)})
        if len(gd) >= 6:
            ult_5 = float(gd.iloc[-5:].sum())
            prev_5 = float(gd.iloc[-10:-5].sum()) if len(gd) >= 10 else float(gd.iloc[:-5].sum()) * (5.0 / max(1, len(gd) - 5))
            if abs(prev_5) > 1:
                momentum_pct = round(((ult_5 - prev_5) * 100.0 / abs(prev_5)), 1)
                momentum_estado = "ACELERANDO" if momentum_pct >= 6 else ("FRENANDO" if momentum_pct <= -6 else "ESTABLE")

    # Correlacion doble riesgo: asesores con bajo avance Y alta tasa de NC (>=3%)
    doble_riesgo = [a for a in asesores_riesgo if a.get("tasa_nc_pct", 0) >= 3.0][:4]

    # Construir Hallazgos Inteligentes + Score de Salud Comercial (0-100)
    hallazgos: List[dict] = []
    score = 100

    if meta_total > 0:
        gap_tot = round(avance_pct - ritmo_esperado_pct, 1)
        if gap_tot < -10:
            score -= 22
            hallazgos.append({
                "tipo": "CRITICO",
                "titulo": f"Venta global {abs(gap_tot):.1f} pts por debajo del ritmo",
                "detalle": f"Llevas {_fmt_usd(venta_mes)} ({avance_pct:.1f}%) frente a {_fmt_usd(meta_total)} de meta. Deberías ir en {ritmo_esperado_pct:.1f}% (brecha de {_fmt_usd(abs(brecha_usd))}).",
                "accion": "Revisar asesores en riesgo y pedidos pendientes de facturar hoy.",
            })
        elif gap_tot < 0:
            score -= 10
            hallazgos.append({
                "tipo": "ALERTA",
                "titulo": f"Ligeramente por debajo del ritmo ({gap_tot:.1f} pts)",
                "detalle": f"Vas en {avance_pct:.1f}% ({_fmt_usd(venta_mes)}) vs {ritmo_esperado_pct:.1f}% esperado calendario.",
                "accion": "Impulsar cierres de cotizaciones abiertas esta semana.",
            })
        else:
            hallazgos.append({
                "tipo": "OK",
                "titulo": f"¡Excelente ritmo! +{gap_tot:.1f} pts sobre lo esperado",
                "detalle": f"Llevas {_fmt_usd(venta_mes)} ({avance_pct:.1f}% de {_fmt_usd(meta_total)}), superando el {ritmo_esperado_pct:.1f}% calendario.",
                "accion": "Mantener el empuje y cuidar la tasa de Notas de Crédito.",
            })

    for z in zonas_out:
        if z["estado"] == "CRITICO":
            score -= 12
            hallazgos.append({
                "tipo": "CRITICO",
                "titulo": f"Zona {z['zona']} rezagada ({z['avance_pct']:.1f}% vs {ritmo_esperado_pct:.1f}%)",
                "detalle": f"Facturó {_fmt_usd(z['venta_usd'])} de {_fmt_usd(z['meta_usd'])} ({z['gap_ritmo_pct']:.1f} pts). Tiene {z['nc_cnt']} NC ({z['tasa_nc_pct']:.1f}%).",
                "accion": f"Priorizar seguimiento comercial y cotizaciones en Zona {z['zona']}.",
            })
        elif z["estado"] == "ALERTA":
            score -= 6
            hallazgos.append({
                "tipo": "ALERTA",
                "titulo": f"Zona {z['zona']} necesita empuje ({z['avance_pct']:.1f}%)",
                "detalle": f"Está {abs(z['gap_ritmo_pct']):.1f} pts bajo el ritmo esperado ({_fmt_usd(z['venta_usd'])} / {_fmt_usd(z['meta_usd'])}).",
                "accion": f"Reforzar seguimiento de cartera en Zona {z['zona']}.",
            })

    if tasa_nc_pct >= 4.5:
        score -= 14
        hallazgos.append({
            "tipo": "CRITICO",
            "titulo": f"Tasa alta de Notas de Crédito: {tasa_nc_pct:.1f}%",
            "detalle": f"Se registraron {total_nc} NC por {_fmt_usd(monto_nc)} sobre {_fmt_usd(monto_bruto)} facturado bruto.",
            "accion": "Auditar las NC atípicas y errores de despacho/facturación en la sede líder en NC.",
        })
    elif tasa_nc_pct >= 3.0:
        score -= 7
        hallazgos.append({
            "tipo": "ALERTA",
            "titulo": f"Tasa de Notas de Crédito en observación: {tasa_nc_pct:.1f}%",
            "detalle": f"{total_nc} NC emitidas por {_fmt_usd(monto_nc)} este mes.",
            "accion": "Revisar causas recurrentes de devolución o refacturación.",
        })

    if outliers_venta:
        top_ov = outliers_venta[0]
        hallazgos.append({
            "tipo": "INSIGHT",
            "titulo": f"Outlier de venta detectado: {top_ov['doc']} ({_fmt_usd(top_ov['monto_usd'])})",
            "detalle": f"{top_ov['cliente']} ({top_ov['sede']}) equivale a {top_ov['ratio_vs_mediana']}× la mediana de una factura normal ({_fmt_usd(mediana_v)}). Puede inflar el promedio.",
            "accion": "Analizar tus promedios también sin outliers para ver la tendencia real.",
        })

    if outliers_nc and outliers_nc[0]["es_extremo"]:
        top_on = outliers_nc[0]
        score -= 6
        hallazgos.append({
            "tipo": "ALERTA",
            "titulo": f"Outlier de Nota de Crédito: {top_on['doc']} (-{_fmt_usd(top_on['monto_usd'])})",
            "detalle": f"Devolución/NC muy alta en {top_on['sede']} — {top_on['cliente']} (Asesor: {top_on['asesor']}).",
            "accion": "Validar motivo de anulación o refacturación en Spring ERP.",
        })

    if asesores_riesgo:
        nombres_r = ", ".join(a["asesor"].split()[0] for a in asesores_riesgo[:3])
        hallazgos.append({
            "tipo": "INSIGHT",
            "titulo": f"{len(asesores_riesgo)} asesor(es) por debajo de ritmo",
            "detalle": f"Principales rezagados: {nombres_r}. El más bajo es {asesores_riesgo[0]['asesor']} con {asesores_riesgo[0]['avance_pct']:.1f}%.",
            "accion": "Hacer revisión rápida de cotizaciones pendientes y clientes inactivos.",
        })

    if var_mom_pct <= -10:
        score -= 8
        hallazgos.append({
            "tipo": "ALERTA",
            "titulo": f"Caída vs. mes anterior: {var_mom_pct:+.1f}%",
            "detalle": f"Al mismo corte llevas {_fmt_usd(venta_mes)} frente a {_fmt_usd(venta_ant)} del mes previo.",
            "accion": "Comparar qué sedes o clientes dejaron de comprar este mes.",
        })
    elif var_mom_pct >= 8:
        hallazgos.append({
            "tipo": "OK",
            "titulo": f"Crecimiento vs. mes anterior: {var_mom_pct:+.1f}%",
            "detalle": f"Superas los {_fmt_usd(venta_ant)} del mes pasado al mismo día de corte.",
            "accion": "Identificar qué impulsó el alza para replicarlo.",
        })

    if momentum_estado == "FRENANDO":
        score -= 6
        hallazgos.append({
            "tipo": "ALERTA",
            "titulo": f"Momentum frenando ({momentum_pct:+.1f}% últimos 5 días)",
            "detalle": "El ritmo de facturación de los últimos 5 días cayó frente al bloque previo.",
            "accion": "Activar seguimiento urgente a cotizaciones calientes.",
        })
    elif momentum_estado == "ACELERANDO":
        hallazgos.append({
            "tipo": "OK",
            "titulo": f"Momentum acelerando ({momentum_pct:+.1f}% últimos 5 días)",
            "detalle": "Tu equipo viene cerrando con más fuerza esta semana.",
            "accion": "Aprovechar la racha para asegurar el cierre de mes.",
        })

    if meta_total > 0 and proyeccion_pct < 95:
        score -= 5
        hallazgos.append({
            "tipo": "ALERTA",
            "titulo": f"Proyección de cierre: {_fmt_usd(proyeccion_cierre_usd)} ({proyeccion_pct:.1f}%)",
            "detalle": f"Al ritmo actual ({_fmt_usd(ritmo_diario_actual)}/día) cerrarías bajo meta. Necesitas {_fmt_usd(ritmo_diario_necesario)}/día los próximos {dias_restantes} días.",
            "accion": "Priorizar clientes A y pedidos aprobados por facturar.",
        })

    # Detector de Clientes en Riesgo de Fuga (Churn Early Warning)
    ref_churn = min(hoy, date(anio_i, mes_i, max(1, dia_corte)))
    clientes_churn, churn_valor_riesgo_usd = _calcular_churn_clientes(df_fac, fechas_dt, ref_churn, scope, limite=12)

    if clientes_churn:
        ch0 = clientes_churn[0]
        score -= 5
        hallazgos.append({
            "tipo": "ALERTA",
            "titulo": f"{len(clientes_churn)} cliente(s) en riesgo de fuga ({_fmt_usd(churn_valor_riesgo_usd)}/mes)",
            "detalle": f"{ch0['cliente']} suele comprar cada {ch0['frecuencia_dias']} días y lleva {ch0['dias_sin_comprar']} días sin compra ({ch0['riesgo']}).",
            "accion": f"Llamar hoy junto a {ch0['asesor']} antes de perderlo.",
        })

    # Radiografia en tiempo real de HOY (ventas, NC, cotizaciones, pedidos, curva horaria, ultimas operaciones y precios bajos)
    hoy_vivo = _calcular_pulso_hoy_en_vivo(
        pack=pack,
        sub_meta=sub_meta,
        p_clean=p_clean,
        hoy=hoy,
        scope=scope,
        metas_asesor=metas_asesor,
        ritmo_diario_actual=ritmo_diario_actual,
        ritmo_diario_necesario=ritmo_diario_necesario,
        meta_total=meta_total,
        dias_mes=dias_mes,
        serie_diaria=serie_diaria,
    )

    pb_hoy = hoy_vivo.get("precios_bajos") or {}
    if int(pb_hoy.get("total_alertas") or 0) > 0:
        it0 = pb_hoy["items"][0]
        es_crit_pb = int(pb_hoy.get("bajo_costo_cnt") or 0) > 0 or it0.get("severidad") == "CRITICO"
        score -= 6 if es_crit_pb else 3
        mg_extra = f" (Mg {it0['margen_pct']}%)" if (pb_hoy.get("puede_ver_costo") and it0.get("margen_pct") is not None) else ""
        min_extra = f" vs mín. {_fmt_usd(it0['precio_minimo_usd'])}" if float(it0.get("precio_minimo_usd") or 0) > 0 else ""
        hallazgos.insert(
            1 if hallazgos else 0,
            {
                "tipo": "CRITICO" if es_crit_pb else "ALERTA",
                "titulo": f"💸 {pb_hoy['total_alertas']} repuesto(s) vendidos HOY con precio muy bajo",
                "detalle": f"Ej.: {it0['sku']} ({it0['descripcion']}) vendido a {_fmt_usd(it0['precio_vendido_usd'])}{min_extra}{mg_extra} por {it0['asesor']}.",
                "accion": "Toca '💸 Precios bajos hoy' para auditar descuentos y pisos de precio.",
            },
        )

    score = max(15, min(100, int(score)))
    estado = "SALUDABLE" if score >= 80 else ("ATENCION" if score >= 60 else "CRITICO")
    n_alertas = sum(1 for h in hallazgos if h["tipo"] in ("CRITICO", "ALERTA"))

    # Briefing ejecutivo hablado (20-30 seg) con voz neural Camila (incluye pulso en vivo de HOY)
    brief_parts = [
        f"Aquí tienes tu briefing ejecutivo en vivo de {p_clean}.",
        f"Hoy llevas {_fmt_usd(hoy_vivo['venta_neta_usd'])} facturados en {hoy_vivo['facturas']} facturas, además de {hoy_vivo['cotizaciones_hoy']} cotizaciones y {hoy_vivo['pedidos_hoy']} pedidos ingresados hoy.",
        f"En el acumulado mensual tu salud comercial es de {score} puntos, estado {estado.lower()}.",
    ]
    if meta_total > 0:
        brief_parts.append(
            f"Llevas {_fmt_usd(venta_mes)} de {_fmt_usd(meta_total)}, equivalente al {avance_pct:.1f} por ciento frente al {ritmo_esperado_pct:.1f} esperado. Proyectamos cerrar en {_fmt_usd(proyeccion_cierre_usd)}, un {proyeccion_pct:.1f} por ciento de la meta."
        )
    else:
        brief_parts.append(f"Has facturado {_fmt_usd(venta_mes)} en {total_fac} facturas.")
    if zonas_out:
        peor_z = zonas_out[0]
        brief_parts.append(
            f"La zona que requiere mayor foco es {peor_z['zona']}, con {peor_z['avance_pct']:.1f} por ciento."
        )
    if clientes_churn:
        ch0 = clientes_churn[0]
        brief_parts.append(
            f"Alerta temprana de fuga: {len(clientes_churn)} clientes en riesgo. Prioriza a {ch0['cliente']}, que compra cada {ch0['frecuencia_dias']} días y ya lleva {ch0['dias_sin_comprar']} sin pedir."
        )
    brief_parts.append("Puedes descargar la tarjeta resumen en imagen para compartirla con gerencia.")
    briefing_texto_voz = " ".join(brief_parts)

    # Resumen hablado natural, fresco y juvenil (femenino) con foco en HOY + mes
    partes_voz = [
        f"¡Hola! Soy Pulso, tu analista en vivo. Hoy llevas {_fmt_usd(hoy_vivo['venta_neta_usd'])} en {hoy_vivo['facturas']} facturas y {hoy_vivo['pedidos_pendientes_hoy']} pedidos pendientes de facturar.",
    ]
    if meta_total > 0:
        partes_voz.append(
            f"En el mes vas en {_fmt_usd(venta_mes)}, un {avance_pct:.1f} por ciento frente al {ritmo_esperado_pct:.1f} esperado, con salud comercial de {score} puntos."
        )
    if zonas_out and zonas_out[0]["estado"] != "OK":
        partes_voz.append(
            f"Sugiero dar foco a Zona {zonas_out[0]['zona']}, que está en {zonas_out[0]['avance_pct']:.1f} por ciento."
        )
    texto_voz = " ".join(partes_voz)

    live_fp = (
        f"{sync_ver}|{round(venta_mes, 2)}|{total_fac}|{total_nc}|"
        f"{hoy_vivo['venta_neta_usd']}|{hoy_vivo['facturas']}|{hoy_vivo['nc_cnt']}|"
        f"{hoy_vivo['cotizaciones_hoy']}|{hoy_vivo['pedidos_hoy']}|{hoy_vivo['pedidos_pendientes_mes']}"
    )

    res = {
        "ok": True,
        "periodo": p_clean,
        "sync_version": sync_ver,
        "live_fingerprint": live_fp,
        "ultima_sync_sql": hoy_vivo["ultima_sync_sql"],
        "actualizado_hora": hoy_vivo["hora_servidor"],
        "dia_corte": dia_corte,
        "dias_mes": dias_mes,
        "dias_restantes": dias_restantes,
        "ritmo_esperado_pct": ritmo_esperado_pct,
        "score": score,
        "estado": estado,
        "alertas_count": n_alertas,
        "saludo": f"🟢 Hoy: {_fmt_usd(hoy_vivo['venta_neta_usd'])} ({hoy_vivo['facturas']} fac.) · {n_alertas} alerta(s) activas ✨",
        "texto_voz": texto_voz,
        "briefing_texto_voz": briefing_texto_voz,
        "hoy": hoy_vivo,
        "kpis": {
            "venta_mes_usd": round(venta_mes, 2),
            "meta_mes_usd": round(meta_total, 2),
            "avance_pct": avance_pct,
            "brecha_usd": brecha_usd,
            "var_mom_pct": var_mom_pct,
            "proyeccion_cierre_usd": proyeccion_cierre_usd,
            "proyeccion_pct": proyeccion_pct,
            "ritmo_diario_actual_usd": ritmo_diario_actual,
            "ritmo_diario_necesario_usd": ritmo_diario_necesario,
            "momentum_pct": momentum_pct,
            "momentum_estado": momentum_estado,
            "facturas": total_fac,
            "notas_credito": total_nc,
            "monto_nc_usd": round(monto_nc, 2),
            "tasa_nc_pct": tasa_nc_pct,
            "unidades_netas": round(unidades_netas, 2),
            "ticket_prom_usd": ticket_prom,
            "ticket_sin_outliers_usd": ticket_sin_outliers,
            "distorsion_outlier_pct": distorsion_outlier_pct,
            "concentracion_top3_pct": concentracion_top3_pct,
            "mediana_factura_usd": round(mediana_v, 2),
            "churn_count": len(clientes_churn),
            "churn_valor_riesgo_usd": churn_valor_riesgo_usd,
        },
        "hallazgos": hallazgos,
        "zonas": zonas_out,
        "asesores_riesgo": asesores_riesgo,
        "asesores_estrella": asesores_estrella,
        "doble_riesgo": doble_riesgo,
        "top_clientes": top_clientes,
        "clientes_churn": clientes_churn,
        "sedes_nc_alta": sedes_nc_alta,
        "outliers_venta": outliers_venta,
        "outliers_nc": outliers_nc,
        "serie_diaria": serie_diaria,
    }

    if len(_BOT_CACHE) > 40:
        _BOT_CACHE.clear()
    _BOT_CACHE[cache_key] = (ahora, res)
    return res


def prewarm_bot_cache() -> None:
    try:
        scope_adm = DataScope(username="system", rol="ADMIN_MAESTRO", ubi_scope="", cod_asesor="")
        _generar_diagnostico("", scope_adm)
    except Exception:
        pass


@router.get("/diagnostico")
def api_bot_diagnostico(
    periodo: str = "",
    scope: DataScope = Depends(get_data_scope),
):
    return _generar_diagnostico(periodo, scope)


@router.get("/stream")
async def api_bot_stream(
    request: Request,
    periodo: str = "",
    scope: DataScope = Depends(get_data_scope),
):
    """Stream Server-Sent Events (SSE) en tiempo real para Pulso IA.

    Empuja instantaneamente al navegador cada cambio de ventas, NC, cotizaciones o pedidos
    apenas el worker ETL sincroniza Spring ERP, manteniendo vivo el tunel Cloudflare con pings.
    """
    async def _event_gen():
        last_fp = ""
        last_sync_sql = ""
        last_ver = None
        ticks_ping = 0
        try:
            diag0 = await asyncio.to_thread(_generar_diagnostico, periodo, scope)
            last_fp = str(diag0.get("live_fingerprint") or "")
            last_sync_sql = str(diag0.get("ultima_sync_sql") or "")
            last_ver = version_dbs()
            yield f"event: pulso_sync\ndata: {json.dumps(diag0, ensure_ascii=False)}\n\n"
        except Exception:
            yield ": init-retry\n\n"

        while True:
            await asyncio.sleep(2.5)
            if await request.is_disconnected():
                break
            ticks_ping += 1
            try:
                cur_ver = version_dbs()
                if cur_ver != last_ver:
                    last_ver = cur_ver
                    diag_n = await asyncio.to_thread(_generar_diagnostico, periodo, scope)
                    fp_n = str(diag_n.get("live_fingerprint") or "")
                    sync_n = str(diag_n.get("ultima_sync_sql") or "")
                    if fp_n != last_fp or sync_n != last_sync_sql:
                        last_fp = fp_n
                        last_sync_sql = sync_n
                        ticks_ping = 0
                        yield f"event: pulso_sync\ndata: {json.dumps(diag_n, ensure_ascii=False)}\n\n"
                        continue
            except Exception:
                pass

            if ticks_ping >= 6:  # ~15s keepalive para Cloudflare Tunnel
                ticks_ping = 0
                yield f": ping {int(time.time())}\n\n"

    return StreamingResponse(
        _event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/chat")
def api_bot_chat(
    payload: dict,
    scope: DataScope = Depends(get_data_scope),
):
    pregunta = str(payload.get("pregunta") or "").strip()
    periodo = str(payload.get("periodo") or "").strip()
    diag = _generar_diagnostico(periodo, scope)
    q = pregunta.lower()

    tarjetas: List[dict] = []
    # Busqueda inteligente adicional sobre sub_meta (clientes, asesores, sedes, documentos)
    q_clean = re.sub(r"[^a-z0-9áéíóúñ\-\s]", " ", q).strip()
    stop_words = {
        "como", "cómo", "va", "van", "el", "la", "los", "las", "de", "del", "en", "mi", "mis",
        "por", "para", "dame", "ver", "que", "qué", "quien", "quién", "cuanto", "cuánto",
        "esta", "está", "estan", "están", "hay", "tengo", "sobre", "con", "sin", "un", "una",
        "cliente", "asesor", "vendedor", "sede", "factura", "documento", "doc", "busca", "buscar",
    }
    tokens = [t for t in q_clean.split() if len(t) >= 3 and t not in stop_words]

    # Buscar coincidencia exacta de asesor/sede/cliente/doc si no calzo en intents rapidos
    match_especifico = False
    if not any(k in q for k in (
        "outlier", "atipic", "raro", "anomal", "extremo", "pico", "grande",
        "nc", "nota", "credito", "crédito", "devol", "anul",
        "zona", "norte", "sur", "centro",
        "riesgo", "bajo", "rezag", "peor", "quien va mal", "quién va mal",
        "estrella", "mejor", "top", "lider", "líder", "bien",
        "mal", "problem", "alerta", "error", "falla", "foco", "que pasa", "qué pasa", "insight", "hallazgo",
        "resumen", "hola", "buenas", "estado", "score", "salud",
    )) and tokens:
        all_ase = diag["asesores_riesgo"] + diag["asesores_estrella"]
        hits_ase = [a for a in all_ase if any(t in a["asesor"].lower() for t in tokens)]
        hits_sed = [s for s in diag["sedes_nc_alta"] if any(t in s["sede"].lower() for t in tokens)]
        hits_out = [
            x for x in (diag["outliers_venta"] + diag["outliers_nc"])
            if any(t in f"{x['doc']} {x['cliente']} {x['asesor']} {x['sede']}".lower() for t in tokens)
        ]
        if hits_ase or hits_sed or hits_out:
            match_especifico = True
            msg = f"Esto encontré sobre **\"{pregunta}\"** en **{diag['periodo']}**:"
            voz = f"Encontré resultados para {pregunta}."
            if hits_ase:
                a0 = hits_ase[0]
                voz = f"{a0['asesor']} lleva {_fmt_usd(a0['venta_usd'])} de {_fmt_usd(a0['meta_usd'])}, un {a0['avance_pct']:.1f} por ciento."
            tarjetas = (
                [
                    {
                        "categoria": "OK" if a["gap_ritmo_pct"] >= 0 else ("CRITICO" if a["gap_ritmo_pct"] < -15 else "ALERTA"),
                        "titulo": f"Asesor {a['asesor']} ({a['zona']}) · {a['avance_pct']:.1f}%",
                        "sub": f"{_fmt_usd(a['venta_usd'])} / {_fmt_usd(a['meta_usd'])} · {a['nc_cnt']} NC ({a['tasa_nc_pct']:.1f}%)",
                    }
                    for a in hits_ase[:4]
                ]
                + [
                    {
                        "categoria": "ALERTA",
                        "titulo": f"Sede {s['sede']} ({s['zona']}) · NC {s['tasa_nc_pct']:.1f}%",
                        "sub": f"Venta neta {_fmt_usd(s['venta_neta_usd'])} · {s['nc_cnt']} NC por {_fmt_usd(s['nc_usd'])}",
                    }
                    for s in hits_sed[:3]
                ]
                + [
                    {
                        "categoria": "OUTLIER_VENTA" if "ratio_vs_mediana" in x else "OUTLIER_NC",
                        "titulo": f"{x['doc']} · {_fmt_usd(x['monto_usd'])}",
                        "sub": f"{x['cliente']} · {x['sede']} · {x['asesor']}",
                    }
                    for x in hits_out[:4]
                ]
            )

    if match_especifico:
        pass
    elif any(k in q for k in ("precio", "precios bajos", "repuestos bajos", "bajo minimo", "bajo mínimo", "bajo costo", "mal vendido", "margen bajo")):
        hv = diag.get("hoy") or {}
        pb = hv.get("precios_bajos") or {}
        items_pb = pb.get("items") or []
        ver_c = bool(pb.get("puede_ver_costo"))
        if not items_pb:
            msg = f"¡Excelente! En **{hv.get('fecha', 'hoy')}** no detecté repuestos vendidos por debajo del precio mínimo ni con margen crítico."
            voz = "Excelente, hoy no detecté repuestos vendidos con precio demasiado bajo."
            tarjetas = []
        else:
            bc_txt = f", {pb.get('bajo_costo_cnt', 0)} bajo costo" if ver_c else ""
            msg = (
                f"**💸 Repuestos vendidos HOY ({hv.get('fecha', '')}) con precio demasiado bajo:** "
                f"**{pb.get('total_alertas', 0)} alerta(s)** ({pb.get('bajo_minimo_cnt', 0)} bajo precio mínimo"
                f"{bc_txt} · Fuga bajo mín.: **{_fmt_usd(pb.get('fuga_bajo_minimo_usd', 0))}**)."
            )
            it0 = items_pb[0]
            voz = (
                f"Detecté {pb.get('total_alertas', 0)} repuestos vendidos hoy con precio demasiado bajo. "
                f"El caso más crítico es el código {it0['sku']} vendido por {it0['asesor']} a {_fmt_usd(it0['precio_vendido_usd'])}."
            )
            tarjetas = [
                {
                    "categoria": it["severidad"],
                    "titulo": f"{it['sku']} · Vendido {_fmt_usd(it['precio_vendido_usd'])}"
                    + (f" (Mín. {_fmt_usd(it['precio_minimo_usd'])})" if it.get("precio_minimo_usd") else "")
                    + (f" · Mg {it['margen_pct']}%" if (ver_c and it.get("margen_pct") is not None) else f" · {it['motivo']}"),
                    "sub": f"{it['descripcion']} · Cant. {it['cantidad']} · {it['doc']} ({it['hora']}) · {it['asesor']} ({it['sede']})",
                }
                for it in items_pb[:8]
            ]
    elif any(k in q for k in ("hoy", "en vivo", "ahora", "ultimas ventas", "últimas ventas", "ultimas facturas", "últimas facturas", "dia de hoy", "día de hoy")):
        hv = diag.get("hoy") or {}
        ops = hv.get("ultimas_operaciones") or []
        msg = (
            f"**⚡ Pulso EN VIVO de HOY ({hv.get('fecha', '')})** — Corte `{hv.get('ultima_sync_sql') or hv.get('hora_servidor', '')}`:\n"
            f"Facturado neto: **{_fmt_usd(hv.get('venta_neta_usd', 0))}** ({hv.get('facturas', 0)} fac. · {hv.get('nc_cnt', 0)} NC) · "
            f"Embudo hoy: **{hv.get('cotizaciones_hoy', 0)} cot.** ({_fmt_usd(hv.get('monto_cotizado_hoy_usd', 0))}) y **{hv.get('pedidos_hoy', 0)} ped.** ({hv.get('pedidos_pendientes_hoy', 0)} pend.)."
        )
        voz = (
            f"En vivo hoy llevas {_fmt_usd(hv.get('venta_neta_usd', 0))} en {hv.get('facturas', 0)} facturas, "
            f"{hv.get('cotizaciones_hoy', 0)} cotizaciones y {hv.get('pedidos_hoy', 0)} pedidos ingresados hoy."
        )
        tarjetas = [
            {
                "categoria": "OK" if hv.get("avance_hoy_pct", 0) >= 75 else "INSIGHT",
                "titulo": f"Meta diaria objetivo: {_fmt_usd(hv.get('meta_hoy_usd', 0))} ({hv.get('avance_hoy_pct', 0)}% hoy)",
                "sub": f"Ticket hoy: {_fmt_usd(hv.get('ticket_hoy_usd', 0))} · Pedidos por facturar en el mes: {hv.get('pedidos_pendientes_mes', 0)} ({_fmt_usd(hv.get('monto_pendiente_mes_usd', 0))})",
            }
        ] + [
            {
                "categoria": "OUTLIER_NC" if op["tipo"] == "NC" else "OK",
                "titulo": f"{op['hora']} · {op['doc']} · {_fmt_usd(op['monto_usd'])}",
                "sub": f"{op['cliente']} · {op['asesor']} ({op['sede']})",
            }
            for op in ops[:5]
        ]
    elif any(k in q for k in ("outlier", "atipic", "raro", "anomal", "extremo", "pico", "grande")):
        ov = diag["outliers_venta"]
        on = diag["outliers_nc"]
        msg = f"Encontré **{len(ov)} facturas outlier** (muy por encima de la mediana de {_fmt_usd(diag['kpis'].get('mediana_factura_usd', 0))}) y **{len(on)} Notas de Crédito destacadas**."
        voz = f"Encontré {len(ov)} facturas outlier y {len(on)} notas de crédito destacadas."
        if ov:
            voz += f" La más alta es de {_fmt_usd(ov[0]['monto_usd'])} a {ov[0]['cliente']}."
        tarjetas = [
            {"categoria": "OUTLIER_VENTA", "titulo": f"{x['doc']} · {_fmt_usd(x['monto_usd'])} ({x['ratio_vs_mediana']}×)", "sub": f"{x['cliente']} · {x['sede']} · {x['asesor']}"}
            for x in ov[:5]
        ] + [
            {"categoria": "OUTLIER_NC", "titulo": f"NC {x['doc']} · -{_fmt_usd(x['monto_usd'])}", "sub": f"{x['cliente']} · {x['sede']} · {x['asesor']}"}
            for x in on[:4]
        ]
    elif any(k in q for k in ("nc", "nota", "credito", "crédito", "devol", "anul")):
        k = diag["kpis"]
        msg = f"En **{diag['periodo']}** van **{k['notas_credito']} Notas de Crédito** por **{_fmt_usd(k['monto_nc_usd'])}** (**{k['tasa_nc_pct']:.1f}%** de la venta bruta)."
        voz = f"Van {k['notas_credito']} notas de crédito por {_fmt_usd(k['monto_nc_usd'])}, un {k['tasa_nc_pct']:.1f} por ciento de la venta bruta."
        tarjetas = [
            {"categoria": "ALERTA", "titulo": f"{s['sede']} ({s['zona']}) · {s['tasa_nc_pct']:.1f}% NC", "sub": f"{s['nc_cnt']} NC por {_fmt_usd(s['nc_usd'])}"}
            for s in diag["sedes_nc_alta"]
        ] + [
            {"categoria": "OUTLIER_NC", "titulo": f"NC {x['doc']} · -{_fmt_usd(x['monto_usd'])}", "sub": f"{x['cliente']} · {x['sede']}"}
            for x in diag["outliers_nc"][:3]
        ]
    elif any(k in q for k in ("zona", "norte", "sur", "centro")):
        zonas = diag["zonas"]
        filtro_z = [z for z in zonas if z["zona"].lower() in q]
        usar = filtro_z or zonas
        msg = f"Así van tus zonas al ritmo esperado de **{diag['ritmo_esperado_pct']:.1f}%**:"
        voz = " ".join(f"Zona {z['zona']} va en {z['avance_pct']:.1f} por ciento." for z in usar)
        tarjetas = [
            {
                "categoria": z["estado"],
                "titulo": f"Zona {z['zona']} · {z['avance_pct']:.1f}% ({z['gap_ritmo_pct']:+.1f} pts)",
                "sub": f"{_fmt_usd(z['venta_usd'])} / {_fmt_usd(z['meta_usd'])} · {z['facturas']} fac. · {z['nc_cnt']} NC ({z['tasa_nc_pct']:.1f}%)",
            }
            for z in usar
        ]
    elif any(k in q for k in ("asesor", "vendedor", "riesgo", "bajo", "rezag", "peor", "quien va mal", "quién va mal")):
        ar = diag["asesores_riesgo"]
        if ar:
            msg = f"Detecté **{len(ar)} asesor(es) por debajo del ritmo esperado ({diag['ritmo_esperado_pct']:.1f}%)**:"
            voz = f"El asesor más rezagado es {ar[0]['asesor']} con {ar[0]['avance_pct']:.1f} por ciento."
            tarjetas = [
                {
                    "categoria": "CRITICO" if a["gap_ritmo_pct"] < -20 else "ALERTA",
                    "titulo": f"{a['asesor']} ({a['zona']}) · {a['avance_pct']:.1f}%",
                    "sub": f"{_fmt_usd(a['venta_usd'])} / {_fmt_usd(a['meta_usd'])} · Falta al ritmo: {_fmt_usd(a['falta_ritmo_usd'])}",
                }
                for a in ar
            ]
        else:
            msg = "¡Excelente! Ningún asesor está rezagado frente al ritmo esperado."
            voz = "Excelente, ningún asesor está rezagado frente al ritmo esperado."
    elif any(k in q for k in ("estrella", "mejor", "top", "lider", "líder", "bien")):
        ae = diag["asesores_estrella"]
        msg = f"Tus **{len(ae)} asesores líderes** en **{diag['periodo']}**:" if ae else "Aún no hay asesores sobre el ritmo esperado este mes."
        voz = f"El líder es {ae[0]['asesor']} con {ae[0]['avance_pct']:.1f} por ciento." if ae else msg
        tarjetas = [
            {
                "categoria": "OK",
                "titulo": f"{a['asesor']} ({a['zona']}) · {a['avance_pct']:.1f}%",
                "sub": f"{_fmt_usd(a['venta_usd'])} / {_fmt_usd(a['meta_usd'])} (+{a['gap_ritmo_pct']:.1f} pts)",
            }
            for a in ae
        ]
    elif any(k in q for k in ("mal", "problem", "alerta", "error", "falla", "foco", "que pasa", "qué pasa", "insight", "hallazgo")):
        crit = [h for h in diag["hallazgos"] if h["tipo"] in ("CRITICO", "ALERTA", "INSIGHT")]
        if crit:
            msg = f"Estos son los **{len(crit)} hallazgos principales** que detecté en **{diag['periodo']}**:"
            voz = f"Detecté {len(crit)} hallazgos. Principal: {crit[0]['titulo']}."
            tarjetas = [
                {"categoria": h["tipo"], "titulo": h["titulo"], "sub": f"{h['detalle']} → {h['accion']}"}
                for h in crit
            ]
        else:
            msg = "¡Todo se ve muy bien! No detecté alertas críticas en tus ventas este mes."
            voz = "Todo se ve muy bien, no detecté alertas críticas."
    else:
        msg = f"**Diagnóstico rápido ({diag['periodo']})** — Salud comercial: **{diag['score']}/100 ({diag['estado']})**."
        voz = diag["texto_voz"]
        tarjetas = [
            {"categoria": h["tipo"], "titulo": h["titulo"], "sub": h["detalle"]}
            for h in diag["hallazgos"][:4]
        ]

    return {
        "ok": True,
        "respuesta": msg,
        "texto_voz": voz,
        "tarjetas": tarjetas,
        "sugerencias": ["Proyección de cierre", "Top clientes (Pareto)", "Ver outliers", "¿Quién va mal?"],
        "score": diag["score"],
        "estado": diag["estado"],
    }


def _limpiar_texto_tts(texto: str) -> str:
    s = str(texto or "")
    s = re.sub(r"[*_#`✨⚠📊↩🗺👤🏆📋🚀➡🔥💡🎯📈🎙]+", " ", s)
    s = s.replace("$", " dólares ")
    s = re.sub(r"\bpts\b", "puntos", s, flags=re.IGNORECASE)
    s = re.sub(r"\bNC\b", "notas de crédito", s)
    s = re.sub(r"\bUSD\b", "dólares", s, flags=re.IGNORECASE)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:720]


@router.get("/voces")
def api_bot_voces(_scope: DataScope = Depends(get_data_scope)):
    return {"ok": True, "voces": VOCES_NEURALES}


@router.post("/voz")
async def api_bot_voz(payload: dict, _scope: DataScope = Depends(get_data_scope)):
    texto = _limpiar_texto_tts(payload.get("texto") or "")
    if not texto:
        raise HTTPException(status_code=400, detail="Texto requerido")

    voz_id = str(payload.get("voz") or "es-PE-CamilaNeural").strip()
    cfg = _VOCES_MAP.get(voz_id, VOCES_NEURALES[0])
    key = hashlib.sha1(f"{cfg['id']}|{texto}".encode("utf-8")).hexdigest()

    cached = _TTS_CACHE.get(key)
    if cached:
        _TTS_CACHE.move_to_end(key)
        return Response(content=cached, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=3600"})

    try:
        import edge_tts
    except ImportError:
        raise HTTPException(status_code=503, detail="edge-tts no esta instalado en el servidor")

    try:
        comm = edge_tts.Communicate(texto, cfg["id"], rate=cfg["rate"], pitch=cfg["pitch"])
        chunks: List[bytes] = []
        async for ch in comm.stream():
            if ch.get("type") == "audio" and ch.get("data"):
                chunks.append(ch["data"])
        audio_bytes = b"".join(chunks)
        if not audio_bytes:
            raise RuntimeError("Audio vacio")
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"No se pudo sintetizar voz neural: {exc}")

    _TTS_CACHE[key] = audio_bytes
    _TTS_CACHE.move_to_end(key)
    while len(_TTS_CACHE) > _TTS_CACHE_MAX:
        _TTS_CACHE.popitem(last=False)

    return Response(content=audio_bytes, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=3600"})
