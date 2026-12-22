import os
import sqlite3
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

import pandas as pd

from app_embudo.config import ASESORES_REPUESTOS, DB_CACHE, DB_CONFIG
from app_embudo.core.business_rules import (
    aplicar_exclusion_clientes,
    aplicar_exclusion_productos,
    obtener_reglas_activas,
)
from app_embudo.core.metas_loader import cargar_metas_diarias
from app_embudo.core.response_cache import business_config_sig

_YOY_LOCK = threading.Lock()
_YOY_MEM_CACHE: Dict[str, Any] = {
    "signature": None,
    "df_base": None,
    "cot_map": None,
    "cods_mostrador": None,
    "cods_talleres": None,
}
_YOY_HIST_CACHE: Dict[str, Any] = {
    "hist_sig": None,
    "df_hist": None,
    "cot_map_hist": None,
    "cods_talleres_hist": set(),
}

MESES_CORTOS = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
MESES_LARGOS = [
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
]

KW_UNIDADES_VEHICULOS = (
    "BUS TURISTICO", "MICROBUS", "MINIBUS", "OMNIBUS", "CHASIS DE BUS",
    "CHASIS  DE BUS", "CHASIS CABINADO", "SEMIRREMOLQUE", "SEMIREMOLQUE",
    "REMOLCADOR", "TRACTOCAMION", "VOLQUETE 25M3", "VOLQUETE 30M3",
    "AUTO SUBARU",
)


def _norm_cod(val: Any) -> str:
    s = str(val or "").strip()
    if s.endswith(".0"):
        s = s[:-2]
    if not s or s.upper() in ("NONE", "NAN", "NULL"):
        return "000"
    return s.zfill(3) if s.isdigit() else s.upper()


def _pct_var(actual: float, base: float) -> Optional[float]:
    if base is None or abs(float(base)) < 0.01:
        return None
    return round(((float(actual) - float(base)) / abs(float(base))) * 100.0, 1)


def _normalizar_sede_taller(suc_raw: str, vend_raw: str) -> Tuple[str, str]:
    txt = f"{suc_raw} {vend_raw}".upper()
    if "AQP" in txt or "AREQUIPA" in txt:
        return "Arequipa", "SUR"
    if "TRUJ" in txt:
        return "Trujillo", "NORTE"
    if "PIUR" in txt:
        return "Piura", "NORTE"
    if "CHIC" in txt:
        return "Chiclayo", "NORTE"
    if "AYAC" in txt:
        return "Ayacucho", "CENTRO"
    return "Ate", "CENTRO"


def _obtener_padron_mostrador() -> Tuple[Set[str], Dict[str, dict]]:
    """Replica exactamente el universo de asesores de Matriz Anual 2026 - Mostrador."""
    info_map: Dict[str, dict] = {}
    for k_raw, inf in ASESORES_REPUESTOS.items():
        ck = _norm_cod(k_raw)
        info_map[ck] = {
            "nombre": str(inf.get("nombre") or f"Asesor {ck}").strip(),
            "zona": str(inf.get("zona") or "Ate").strip(),
            "ubi": str(inf.get("ubi") or "CENTRO").strip().upper(),
            "estado": str(inf.get("estado") or "ACTIVO").strip().upper(),
        }

    try:
        df_md = cargar_metas_diarias()
        if df_md is not None and not df_md.empty and "Cod_Asesor_Norm" in df_md.columns:
            for c_raw in df_md["Cod_Asesor_Norm"].dropna().unique().tolist():
                ck = _norm_cod(c_raw)
                if ck != "000" and ck not in info_map:
                    info_map[ck] = {"nombre": f"Asesor {ck}", "zona": "Ate", "ubi": "CENTRO", "estado": "INACTIVO"}
    except Exception:
        pass

    if os.path.exists(DB_CONFIG):
        try:
            with sqlite3.connect(DB_CONFIG) as c_cfg:
                c_cfg.row_factory = sqlite3.Row
                ex_t = c_cfg.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='metas_asesores_periodo'"
                ).fetchone()
                if ex_t:
                    for r in c_cfg.execute("SELECT cod_asesor, asesor, zona, ubi, estado FROM metas_asesores_periodo"):
                        ck = _norm_cod(r["cod_asesor"])
                        if ck != "000" and ck not in info_map:
                            info_map[ck] = {
                                "nombre": str(r["asesor"] or f"Asesor {ck}").strip(),
                                "zona": str(r["zona"] or "Ate").strip(),
                                "ubi": str(r["ubi"] or "CENTRO").strip().upper(),
                                "estado": str(r["estado"] or "ACTIVO").strip().upper(),
                            }
        except Exception:
            pass

    return set(info_map.keys()), info_map


def _firma_archivos(reglas: int) -> Tuple[Any, ...]:
    m_cache = os.path.getmtime(DB_CACHE) if os.path.exists(DB_CACHE) else 0.0
    wal = f"{DB_CACHE}-wal"
    m_wal = (round(os.path.getmtime(wal), 2), os.path.getsize(wal)) if os.path.exists(wal) else (0.0, 0)
    return (round(m_cache, 2), m_wal, business_config_sig(DB_CONFIG), int(reglas))


def _cargar_cotizaciones_resumen_sqlite(
    con: sqlite3.Connection, solo_periodo: Optional[Tuple[int, int]] = None, excluir_periodo: Optional[Tuple[int, int]] = None
) -> Dict[Tuple[int, int, str], Tuple[int, float]]:
    tablas = [
        r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE 'cotizaciones_2025_%' OR name LIKE 'cotizaciones_2026_%') ORDER BY name"
        ).fetchall()
    ]
    out: Dict[Tuple[int, int, str], Tuple[int, float]] = {}
    for tbl in tablas:
        partes = tbl.split("_")
        if len(partes) != 3:
            continue
        anno_t, mes_t = int(partes[1]), int(partes[2])
        if solo_periodo is not None and (anno_t, mes_t) != solo_periodo:
            continue
        if excluir_periodo is not None and (anno_t, mes_t) == excluir_periodo:
            continue
        cols = {r[1] for r in con.execute(f"PRAGMA table_info([{tbl}])").fetchall()}
        col_nro = "Nro_Cotizacion" if "Nro_Cotizacion" in cols else ("PedidoCotizacion" if "PedidoCotizacion" in cols else None)
        col_cod = "Cod_Asesor" if "Cod_Asesor" in cols else ("Vendedor" if "Vendedor" in cols else None)
        col_usd = next(
            (c for c in ("Monto_Cotizado_Neto_USD", "Monto_Neto_USD", "SubTotal_USD", "Monto_USD") if c in cols),
            None,
        )
        if not col_nro or not col_usd:
            continue
        sel_cod = f"[{col_cod}]" if col_cod else "'000'"
        rows = con.execute(
            f"SELECT {sel_cod}, COUNT(DISTINCT [{col_nro}]), SUM(COALESCE([{col_usd}], 0.0)) FROM [{tbl}] GROUP BY 1"
        ).fetchall()
        for raw_c, n_docs, sum_u in rows:
            cn = _norm_cod(raw_c)
            prev_d, prev_u = out.get((anno_t, mes_t, cn), (0, 0.0))
            out[(anno_t, mes_t, cn)] = (prev_d + int(n_docs or 0), prev_u + float(sum_u or 0.0))
    return out


def _preprocesar_chunk_yoy(
    df: pd.DataFrame,
    reglas: int,
    cods_mostrador: Set[str],
    info_mostrador: Dict[str, dict],
    skus_vehiculos: Set[str],
) -> Tuple[pd.DataFrame, Set[str]]:
    if df.empty:
        return pd.DataFrame(), set()
    if int(reglas) == 1:
        reg = obtener_reglas_activas()
        res_c = aplicar_exclusion_clientes(df, reg.get("clientes", []))
        df = res_c[0] if isinstance(res_c, tuple) else res_c
        res_p = aplicar_exclusion_productos(df, reg.get("productos", []))
        df = res_p[0] if isinstance(res_p, tuple) else res_p
    if df.empty:
        return pd.DataFrame(), set()

    df["anno"] = pd.to_numeric(df["anno"], errors="coerce").fillna(0).astype(int)
    df["mes"] = pd.to_numeric(df["mes"], errors="coerce").fillna(0).astype(int)
    df["dia"] = pd.to_numeric(df["fecha"].str.slice(8, 10), errors="coerce").fillna(1).astype(int)
    df["cod_norm"] = df["id_vendedor"].map(_norm_cod)
    df["vend_upper"] = df["vendedor"].fillna("").astype(str).str.strip().str.upper()
    df["suc_upper"] = df["sucursal"].fillna("").astype(str).str.strip().str.upper()
    df["sku_upper"] = df["Codigo_Repuesto"].fillna("").astype(str).str.strip().str.upper()
    df["desc_upper"] = df["Descripcion_Repuesto"].fillna("").astype(str).str.strip().str.upper()

    es_most = df["cod_norm"].isin(cods_mostrador)
    es_tall = (~es_most) & df["vend_upper"].str.contains("TALLER", na=False)
    df["canal_rep"] = ""
    df.loc[es_most, "canal_rep"] = "MOSTRADOR"
    df.loc[es_tall, "canal_rep"] = "TALLER"
    df = df[df["canal_rep"].isin(("MOSTRADOR", "TALLER"))].copy()
    if df.empty:
        return pd.DataFrame(), set()

    mask_veh_taller = (
        (df["canal_rep"] == "TALLER")
        & (
            df["sku_upper"].isin(skus_vehiculos)
            | (
                (df["venta_neta_usd"].abs() >= 8000)
                & df["desc_upper"].apply(lambda d: any(k in d for k in KW_UNIDADES_VEHICULOS))
            )
        )
    )
    df = df[~mask_veh_taller].copy()
    if df.empty:
        return pd.DataFrame(), set()

    cods_talleres = set(df[df["canal_rep"] == "TALLER"]["cod_norm"].unique().tolist())

    uniq_v = df[["cod_norm", "vendedor", "suc_upper", "canal_rep"]].drop_duplicates()
    m_nom, m_sed, m_ubi, m_est = {}, {}, {}, {}
    for cod_i, vend_i, suc_i, can_i in uniq_v.itertuples(index=False, name=None):
        kv = (cod_i, vend_i, suc_i, can_i)
        if can_i == "MOSTRADOR" and cod_i in info_mostrador:
            inf = info_mostrador[cod_i]
            m_nom[kv], m_sed[kv], m_ubi[kv], m_est[kv] = inf["nombre"], inf["zona"], inf["ubi"], inf["estado"]
        else:
            sede_t, ubi_t = _normalizar_sede_taller(suc_i, str(vend_i or ""))
            m_nom[kv] = str(vend_i or f"Taller {cod_i}").strip()
            m_sed[kv], m_ubi[kv], m_est[kv] = sede_t, ubi_t, "TALLER"

    keys_v = list(zip(df["cod_norm"], df["vendedor"], df["suc_upper"], df["canal_rep"]))
    df["asesor_display"] = [m_nom[k] for k in keys_v]
    df["sede_display"] = [m_sed[k] for k in keys_v]
    df["ubi_display"] = [m_ubi[k] for k in keys_v]
    df["estado_display"] = [m_est[k] for k in keys_v]
    df["ruc_clean"] = df["Cliente_RUC"].fillna("").astype(str).str.strip()

    cols_keep = [
        "anno", "mes", "dia", "fecha", "comprobante", "cod_norm", "canal_rep",
        "asesor_display", "sede_display", "ubi_display", "estado_display",
        "ruc_clean", "Cliente_Nombre", "venta_bruta_usd",
        "notas_credito_usd", "venta_neta_usd", "costo_usd",
    ]
    return df[cols_keep].copy(), cods_talleres


def _obtener_base_yoy(reglas: int = 1):
    sig = _firma_archivos(reglas)
    with _YOY_LOCK:
        if _YOY_MEM_CACHE["signature"] == sig and _YOY_MEM_CACHE["df_base"] is not None:
            return (
                _YOY_MEM_CACHE["df_base"],
                _YOY_MEM_CACHE["cot_map"],
                _YOY_MEM_CACHE["cods_mostrador"],
                _YOY_MEM_CACHE["cods_talleres"],
            )

        hoy = datetime.now()
        cur_y, cur_m = hoy.year, hoy.month
        biz_sig = business_config_sig(DB_CONFIG)
        cods_mostrador, info_mostrador = _obtener_padron_mostrador()

        sql_cols_yoy = """
            SELECT
                anno,
                mes,
                substr(CAST(fecha AS TEXT), 1, 10) AS fecha,
                comprobante,
                id_vendedor,
                vendedor,
                sucursal,
                region_mayor,
                cliente_nombre AS Cliente_Nombre,
                cliente_ruc AS Cliente_RUC,
                codigo_repuesto AS Codigo_Repuesto,
                descripcion_repuesto AS Descripcion_Repuesto,
                COALESCE(venta_bruta_usd, 0.0) AS venta_bruta_usd,
                COALESCE(notas_credito_usd, 0.0) AS notas_credito_usd,
                COALESCE(venta_neta_usd, 0.0) AS venta_neta_usd,
                COALESCE(costo_usd, 0.0) AS costo_usd
            FROM velocimetro_oficial_detalle
        """

        with sqlite3.connect(DB_CACHE, timeout=30) as con:
            skus_vehiculos = set()
            if con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='cache_maestro_stock_erp'").fetchone()[0]:
                for cod_i, lcod, ldesc, fdesc in con.execute(
                    "SELECT UPPER(TRIM(codigo)), UPPER(TRIM(linea_cod)), UPPER(TRIM(linea_desc)), UPPER(TRIM(familia_desc)) FROM cache_maestro_stock_erp"
                ):
                    if (
                        lcod in ("01", "02", "03", "VH", "CM", "AU")
                        or ldesc in ("CAMIONES", "AUTOS", "BUSES", "VEHICULOS", "MAQUINARIA")
                        or fdesc in ("AUTOS", "CAMIONES", "TRACTOCAMIONES", "BUSES")
                    ):
                        skus_vehiculos.add(str(cod_i))

            cnt_hist = int(
                con.execute(
                    "SELECT COUNT(*) FROM velocimetro_oficial_detalle WHERE anno IN (2025, 2026) AND NOT (anno = ? AND mes = ?)",
                    (cur_y, cur_m),
                ).fetchone()[0]
                or 0
            )
            hist_sig = (cnt_hist, biz_sig, int(reglas), len(skus_vehiculos))
            if _YOY_HIST_CACHE["hist_sig"] != hist_sig or _YOY_HIST_CACHE["df_hist"] is None:
                df_h_raw = pd.read_sql_query(
                    f"{sql_cols_yoy} WHERE anno IN (2025, 2026) AND NOT (anno = ? AND mes = ?)",
                    con,
                    params=(cur_y, cur_m),
                )
                df_h, tall_h = _preprocesar_chunk_yoy(df_h_raw, reglas, cods_mostrador, info_mostrador, skus_vehiculos)
                cot_h = _cargar_cotizaciones_resumen_sqlite(con, excluir_periodo=(cur_y, cur_m))
                _YOY_HIST_CACHE.update({
                    "hist_sig": hist_sig,
                    "df_hist": df_h,
                    "cot_map_hist": cot_h,
                    "cods_talleres_hist": tall_h,
                })

            # Solo recargar el mes activo (~21k filas en <150ms en vez de 400k filas en 14.5s)
            df_c_raw = pd.read_sql_query(
                f"{sql_cols_yoy} WHERE anno = ? AND mes = ?",
                con,
                params=(cur_y, cur_m),
            )
            cot_cur = _cargar_cotizaciones_resumen_sqlite(con, solo_periodo=(cur_y, cur_m))

        df_c, tall_c = _preprocesar_chunk_yoy(df_c_raw, reglas, cods_mostrador, info_mostrador, skus_vehiculos)
        df_h_cached = _YOY_HIST_CACHE["df_hist"]
        if not df_h_cached.empty and not df_c.empty:
            df = pd.concat([df_h_cached, df_c], ignore_index=True)
        elif not df_h_cached.empty:
            df = df_h_cached
        else:
            df = df_c

        cot_map = dict(_YOY_HIST_CACHE["cot_map_hist"] or {})
        cot_map.update(cot_cur)
        cods_talleres = set(_YOY_HIST_CACHE["cods_talleres_hist"] or set()) | tall_c

        _YOY_MEM_CACHE["signature"] = sig
        _YOY_MEM_CACHE["df_base"] = df
        _YOY_MEM_CACHE["cot_map"] = cot_map
        _YOY_MEM_CACHE["cods_mostrador"] = cods_mostrador
        _YOY_MEM_CACHE["cods_talleres"] = cods_talleres
        return df, cot_map, cods_mostrador, cods_talleres


def _filtrar_dataframe_canal(
    df: pd.DataFrame,
    cods_mostrador: Set[str],
    cods_talleres: Set[str],
    scope: Any,
    canal: str = "mostrador",
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    asesor: str = "",
) -> Tuple[pd.DataFrame, Set[str]]:
    canal_norm = str(canal or "mostrador").strip().lower()
    if canal_norm in ("1", "mostrador", "solo_asesores"):
        cods_base = set(cods_mostrador)
        sub = df[df["canal_rep"] == "MOSTRADOR"] if not df.empty else df
    elif canal_norm in ("talleres", "taller"):
        cods_base = set(cods_talleres)
        sub = df[df["canal_rep"] == "TALLER"] if not df.empty else df
    else:
        cods_base = set(cods_mostrador) | set(cods_talleres)
        sub = df

    if sub.empty:
        return sub, cods_base

    rol_sc = str(getattr(scope, "rol", "") or "").upper()
    full_acc = rol_sc in ("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL") or (
        rol_sc == "ALMACEN" and not getattr(scope, "ubi_scope", None)
    ) or (
        not getattr(scope, "cod_asesor", None) and not getattr(scope, "ubi_scope", None)
    )
    if not full_acc and hasattr(scope, "can_access_advisor"):
        pares_unicos = sub[["cod_norm", "ubi_display"]].drop_duplicates()
        cods_ok = {
            r.cod_norm for r in pares_unicos.itertuples(index=False)
            if scope.can_access_advisor(r.cod_norm, r.ubi_display)
        }
        sub = sub[sub["cod_norm"].isin(cods_ok)]
        cods_base = cods_base & cods_ok

    ubi_f = ubi.strip().upper()
    if ubi_f:
        sub = sub[sub["ubi_display"].str.upper() == ubi_f]

    zona_f = zona.strip().upper()
    if zona_f:
        sub = sub[sub["sede_display"].str.upper() == zona_f]

    est_f = estado_asesor.strip().upper()
    if est_f:
        sub = sub[sub["estado_display"].str.upper() == est_f]

    ase_f = asesor.strip().upper()
    if ase_f:
        sub = sub[(sub["asesor_display"].str.upper() == ase_f) | (sub["cod_norm"].str.upper() == ase_f)]

    if ubi_f or zona_f or est_f or ase_f:
        cods_base = set(sub["cod_norm"].unique().tolist())

    return sub, cods_base


def construir_comparativo_interanual(
    scope: Any,
    modo_corte: str = "comparable",
    mes_foco: int = 0,
    canal: str = "mostrador",
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    asesor: str = "",
    reglas: int = 1,
) -> dict:
    df_all, cot_map, cods_mostrador, cods_talleres = _obtener_base_yoy(reglas=reglas)
    sub, cods_activos = _filtrar_dataframe_canal(
        df_all, cods_mostrador, cods_talleres,
        scope=scope, canal=canal, ubi=ubi, zona=zona,
        estado_asesor=estado_asesor, asesor=asesor,
    )

    df_26_most = df_all[(df_all["anno"] == 2026) & (df_all["canal_rep"] == "MOSTRADOR")] if not df_all.empty else pd.DataFrame()
    if not df_26_most.empty:
        mes_vivo = int(df_26_most["mes"].max())
        max_fecha_26 = str(df_26_most[df_26_most["mes"] == mes_vivo]["fecha"].max() or f"2026-{mes_vivo:02d}-05")
        dia_corte = int(max_fecha_26[8:10]) if len(max_fecha_26) >= 10 else 5
    else:
        mes_vivo = 12
        dia_corte = 5
        max_fecha_26 = "2026-12-05"

    es_comparable = (str(modo_corte or "comparable").strip().lower() == "comparable")
    mf = int(mes_foco or 0)
    tiene_2025 = bool(not df_all.empty and (df_all["anno"] == 2025).any())

    # 1. Serie mensual 1..12 (2025 vs 2026)
    serie_meses = []
    for m in range(1, 13):
        s25_full = sub[(sub["anno"] == 2025) & (sub["mes"] == m)] if not sub.empty else pd.DataFrame()
        s26_full = sub[(sub["anno"] == 2026) & (sub["mes"] == m)] if not sub.empty else pd.DataFrame()

        if es_comparable and m == mes_vivo:
            s25_cmp = s25_full[s25_full["dia"] <= dia_corte] if not s25_full.empty else s25_full
        elif es_comparable and m > mes_vivo:
            s25_cmp = s25_full.iloc[0:0] if not s25_full.empty else s25_full
        else:
            s25_cmp = s25_full

        v25_full = float(s25_full["venta_neta_usd"].sum()) if not s25_full.empty else 0.0
        v25 = float(s25_cmp["venta_neta_usd"].sum()) if not s25_cmp.empty else 0.0
        c25 = float(s25_cmp["costo_usd"].sum()) if not s25_cmp.empty else 0.0
        u25 = v25 - c25
        mg25 = round((u25 / v25) * 100.0, 1) if v25 > 0 else None
        cli25 = int(s25_cmp[s25_cmp["ruc_clean"] != ""]["ruc_clean"].nunique()) if not s25_cmp.empty else 0

        v26 = float(s26_full["venta_neta_usd"].sum()) if not s26_full.empty else 0.0
        c26 = float(s26_full["costo_usd"].sum()) if not s26_full.empty else 0.0
        u26 = v26 - c26
        mg26 = round((u26 / v26) * 100.0, 1) if v26 > 0 else None
        cli26 = int(s26_full[s26_full["ruc_clean"] != ""]["ruc_clean"].nunique()) if not s26_full.empty else 0

        cot25_usd, cot26_usd = 0.0, 0.0
        cot25_docs, cot26_docs = 0, 0
        for (a_k, m_k, cod_k), (nd, su) in cot_map.items():
            if m_k != m or cod_k not in cods_activos:
                continue
            if a_k == 2025:
                cot25_docs += nd
                cot25_usd += su
            elif a_k == 2026:
                cot26_docs += nd
                cot26_usd += su

        if m == 1 and not sub.empty:
            s_dic25 = sub[(sub["anno"] == 2025) & (sub["mes"] == 12)]
            v_dic25 = float(s_dic25["venta_neta_usd"].sum()) if not s_dic25.empty else 0.0
            var_mom = _pct_var(v26, v_dic25)
        elif m == mes_vivo and m > 1 and not sub.empty:
            s26_prev_mtd = sub[(sub["anno"] == 2026) & (sub["mes"] == (m - 1)) & (sub["dia"] <= dia_corte)]
            v26_prev_mtd = float(s26_prev_mtd["venta_neta_usd"].sum()) if not s26_prev_mtd.empty else 0.0
            var_mom = _pct_var(v26, v26_prev_mtd)
        else:
            prev_v26 = serie_meses[-1]["venta_2026_usd"] if serie_meses else None
            var_mom = _pct_var(v26, prev_v26) if (prev_v26 and m <= mes_vivo) else None

        serie_meses.append({
            "mes_num": m,
            "mes_corto": MESES_CORTOS[m - 1],
            "mes_largo": MESES_LARGOS[m - 1],
            "es_mes_vivo": (m == mes_vivo),
            "etiqueta_corte": f"Al dia {dia_corte:02d}" if (es_comparable and m == mes_vivo) else "Mes completo",
            "venta_2025_usd": round(v25, 2),
            "venta_2025_full_usd": round(v25_full, 2),
            "utilidad_2025_usd": round(u25, 2),
            "mg_2025_pct": mg25,
            "clientes_2025": cli25,
            "cotizado_2025_usd": round(cot25_usd, 2),
            "cot_docs_2025": cot25_docs,
            "venta_2026_usd": round(v26, 2),
            "utilidad_2026_usd": round(u26, 2),
            "mg_2026_pct": mg26,
            "clientes_2026": cli26,
            "cotizado_2026_usd": round(cot26_usd, 2),
            "cot_docs_2026": cot26_docs,
            "delta_yoy_usd": round(v26 - v25, 2),
            "var_yoy_pct": _pct_var(v26, v25),
            "var_mom_pct": var_mom,
        })

    # 2. Subconjunto del foco seleccionado
    if not sub.empty:
        if mf in range(1, 13):
            f26 = sub[(sub["anno"] == 2026) & (sub["mes"] == mf)]
            f25 = sub[(sub["anno"] == 2025) & (sub["mes"] == mf)]
            if es_comparable and mf == mes_vivo:
                f25 = f25[f25["dia"] <= dia_corte]
            if mf == 1:
                f_mom = sub[(sub["anno"] == 2025) & (sub["mes"] == 12)]
                lbl_mom = "vs Dic 2025"
            else:
                f_mom = sub[(sub["anno"] == 2026) & (sub["mes"] == (mf - 1))]
                if es_comparable and mf == mes_vivo:
                    f_mom = f_mom[f_mom["dia"] <= dia_corte]
                lbl_mom = f"vs {MESES_CORTOS[mf - 2]} 2026" + (f" (D01-{dia_corte:02d})" if (es_comparable and mf == mes_vivo) else "")
            f_mom_act = f26
        else:
            f26 = sub[sub["anno"] == 2026]
            if es_comparable:
                f25 = sub[
                    (sub["anno"] == 2025)
                    & ((sub["mes"] < mes_vivo) | ((sub["mes"] == mes_vivo) & (sub["dia"] <= dia_corte)))
                ]
            else:
                f25 = sub[sub["anno"] == 2025]
            f_mom_act = sub[(sub["anno"] == 2026) & (sub["mes"] == mes_vivo) & (sub["dia"] <= dia_corte)]
            mes_prev = mes_vivo - 1 if mes_vivo > 1 else 12
            anno_prev = 2026 if mes_vivo > 1 else 2025
            f_mom = sub[(sub["anno"] == anno_prev) & (sub["mes"] == mes_prev) & (sub["dia"] <= dia_corte)]
            lbl_mom = f"{MESES_CORTOS[mes_vivo - 1]} vs {MESES_CORTOS[mes_prev - 1]} (D01-{dia_corte:02d})"
    else:
        f26 = f25 = f_mom = f_mom_act = pd.DataFrame()
        lbl_mom = "MoM"

    tot_v26 = float(f26["venta_neta_usd"].sum()) if not f26.empty else 0.0
    tot_c26 = float(f26["costo_usd"].sum()) if not f26.empty else 0.0
    tot_u26 = tot_v26 - tot_c26
    tot_mg26 = round((tot_u26 / tot_v26) * 100.0, 1) if tot_v26 > 0 else 0.0
    tot_cli26 = int(f26[f26["ruc_clean"] != ""]["ruc_clean"].nunique()) if not f26.empty else 0

    tot_v25 = float(f25["venta_neta_usd"].sum()) if not f25.empty else 0.0
    tot_c25 = float(f25["costo_usd"].sum()) if not f25.empty else 0.0
    tot_u25 = tot_v25 - tot_c25
    tot_mg25 = round((tot_u25 / tot_v25) * 100.0, 1) if tot_v25 > 0 else 0.0
    tot_cli25 = int(f25[f25["ruc_clean"] != ""]["ruc_clean"].nunique()) if not f25.empty else 0

    tot_2025_anual_full = sum(x["venta_2025_full_usd"] for x in serie_meses)

    s_vivo_26 = sub[(sub["anno"] == 2026) & (sub["mes"] == mes_vivo) & (sub["dia"] <= dia_corte)] if not sub.empty else pd.DataFrame()
    s_vivo_25 = sub[(sub["anno"] == 2025) & (sub["mes"] == mes_vivo) & (sub["dia"] <= dia_corte)] if not sub.empty else pd.DataFrame()
    m_prev_v = mes_vivo - 1 if mes_vivo > 1 else 12
    a_prev_v = 2026 if mes_vivo > 1 else 2025
    s_vivo_prev = sub[(sub["anno"] == a_prev_v) & (sub["mes"] == m_prev_v) & (sub["dia"] <= dia_corte)] if not sub.empty else pd.DataFrame()

    vivo_26_usd = float(s_vivo_26["venta_neta_usd"].sum()) if not s_vivo_26.empty else 0.0
    vivo_25_usd = float(s_vivo_25["venta_neta_usd"].sum()) if not s_vivo_25.empty else 0.0
    vivo_prev_usd = float(s_vivo_prev["venta_neta_usd"].sum()) if not s_vivo_prev.empty else 0.0

    if mf in range(1, 13):
        cot_f25 = serie_meses[mf - 1]["cotizado_2025_usd"]
        cot_f26 = serie_meses[mf - 1]["cotizado_2026_usd"]
    else:
        cot_f25 = sum(x["cotizado_2025_usd"] for x in serie_meses[:mes_vivo]) if es_comparable else sum(x["cotizado_2025_usd"] for x in serie_meses)
        cot_f26 = sum(x["cotizado_2026_usd"] for x in serie_meses)

    # 3. Matriz de Asesores / Talleres
    def _agg_por_vendedor(dframe: pd.DataFrame) -> Dict[str, dict]:
        if dframe.empty:
            return {}
        out_v = {}
        for cod_g, grp in dframe.groupby("cod_norm", sort=False):
            vn = float(grp["venta_neta_usd"].sum())
            cs = float(grp["costo_usd"].sum())
            ut = vn - cs
            n_cli = int(grp[grp["ruc_clean"] != ""]["ruc_clean"].nunique())
            out_v[str(cod_g)] = {
                "venta": vn,
                "costo": cs,
                "util": ut,
                "mg_pct": round((ut / vn) * 100.0, 1) if vn > 0 else None,
                "clientes": n_cli,
                "nombre": str(grp["asesor_display"].iloc[0]),
                "sede": str(grp["sede_display"].iloc[0]),
                "ubi": str(grp["ubi_display"].iloc[0]),
                "estado": str(grp["estado_display"].iloc[0]),
            }
        return out_v

    agg25 = _agg_por_vendedor(f25)
    agg26 = _agg_por_vendedor(f26)
    agg_mom_prev = _agg_por_vendedor(f_mom)
    agg_mom_curr = _agg_por_vendedor(f_mom_act)

    _, info_mostrador = _obtener_padron_mostrador()
    todos_cods = sorted(set(agg25.keys()) | set(agg26.keys()))
    ranking_vendedores = []

    for cod_v in todos_cods:
        d25 = agg25.get(cod_v, {})
        d26 = agg26.get(cod_v, {})
        dm_p = agg_mom_prev.get(cod_v, {})
        dm_c = agg_mom_curr.get(cod_v, {})

        v25_s = float(d25.get("venta") or 0.0)
        v26_s = float(d26.get("venta") or 0.0)
        if abs(v25_s) < 0.01 and abs(v26_s) < 0.01:
            continue

        inf_m = info_mostrador.get(cod_v)
        nombre_s = inf_m["nombre"] if inf_m else (d26.get("nombre") or d25.get("nombre") or cod_v)
        sede_s = inf_m["zona"] if inf_m else (d26.get("sede") or d25.get("sede") or "-")
        ubi_s = inf_m["ubi"] if inf_m else (d26.get("ubi") or d25.get("ubi") or "-")
        est_s = inf_m["estado"] if inf_m else (d26.get("estado") or d25.get("estado") or "TALLER")

        if v25_s <= 1.0 and v26_s > 100.0:
            situacion_yoy = "NUEVO_2026"
        elif v26_s <= 1.0 and v25_s > 100.0:
            situacion_yoy = "SIN_VENTA_2026"
        elif v26_s >= v25_s:
            situacion_yoy = "CRECIENDO"
        else:
            situacion_yoy = "CAYENDO"

        mg25_s = d25.get("mg_pct")
        mg26_s = d26.get("mg_pct")
        delta_mg_pp = round(mg26_s - mg25_s, 1) if (mg25_s is not None and mg26_s is not None) else None

        vm_prev = float(dm_p.get("venta") or 0.0)
        vm_curr = float(dm_c.get("venta") or 0.0)

        ranking_vendedores.append({
            "cod_asesor": cod_v,
            "asesor": nombre_s,
            "sede": sede_s,
            "ubi": ubi_s,
            "estado": est_s,
            "situacion_yoy": situacion_yoy,
            "venta_2025_usd": round(v25_s, 2),
            "venta_2026_usd": round(v26_s, 2),
            "delta_yoy_usd": round(v26_s - v25_s, 2),
            "var_yoy_pct": _pct_var(v26_s, v25_s),
            "venta_mom_actual_usd": round(vm_curr, 2),
            "venta_mom_prev_usd": round(vm_prev, 2),
            "var_mom_pct": _pct_var(vm_curr, vm_prev),
            "mg_2025_pct": mg25_s,
            "mg_2026_pct": mg26_s,
            "delta_mg_pp": delta_mg_pp,
            "utilidad_2025_usd": round(float(d25.get("util") or 0.0), 2),
            "utilidad_2026_usd": round(float(d26.get("util") or 0.0), 2),
            "clientes_2025": int(d25.get("clientes") or 0),
            "clientes_2026": int(d26.get("clientes") or 0),
        })

    ranking_vendedores.sort(key=lambda r: (-r["venta_2026_usd"], -r["venta_2025_usd"]))

    # 4. Sedes consolidadas sin duplicidad de mayusculas/minusculas
    sedes_set = set()
    s25_map: Dict[str, Tuple[float, float, int]] = {}
    s26_map: Dict[str, Tuple[float, float, int]] = {}
    if not f25.empty:
        for sd_n, grp in f25.groupby("sede_display", sort=False):
            sedes_set.add(str(sd_n))
            s25_map[str(sd_n)] = (
                float(grp["venta_neta_usd"].sum()),
                float(grp["costo_usd"].sum()),
                int(grp[grp["ruc_clean"] != ""]["ruc_clean"].nunique()),
            )
    if not f26.empty:
        for sd_n, grp in f26.groupby("sede_display", sort=False):
            sedes_set.add(str(sd_n))
            s26_map[str(sd_n)] = (
                float(grp["venta_neta_usd"].sum()),
                float(grp["costo_usd"].sum()),
                int(grp[grp["ruc_clean"] != ""]["ruc_clean"].nunique()),
            )

    resumen_sedes = []
    for sd_k in sedes_set:
        sv25, sc25, scli25 = s25_map.get(sd_k, (0.0, 0.0, 0))
        sv26, sc26, scli26 = s26_map.get(sd_k, (0.0, 0.0, 0))
        if abs(sv25) < 0.01 and abs(sv26) < 0.01:
            continue
        resumen_sedes.append({
            "sede": sd_k,
            "venta_2025_usd": round(sv25, 2),
            "mg_2025_pct": round(((sv25 - sc25) / sv25) * 100.0, 1) if sv25 > 0 else None,
            "clientes_2025": scli25,
            "venta_2026_usd": round(sv26, 2),
            "mg_2026_pct": round(((sv26 - sc26) / sv26) * 100.0, 1) if sv26 > 0 else None,
            "clientes_2026": scli26,
            "delta_yoy_usd": round(sv26 - sv25, 2),
            "var_yoy_pct": _pct_var(sv26, sv25),
        })
    resumen_sedes.sort(key=lambda x: (-x["venta_2026_usd"], -x["venta_2025_usd"]))

    # 5. Matriz mensual 2026 por Macro-Zona (CENTRO, NORTE, SUR) y Sede
    orden_zonas = ["CENTRO", "NORTE", "SUR"]
    sub_26_all = sub[sub["anno"] == 2026] if not sub.empty else pd.DataFrame()
    zonas_map: Dict[str, Dict[str, List[float]]] = {}
    if not sub_26_all.empty:
        grp_zs = (
            sub_26_all.groupby(["ubi_display", "sede_display", "mes"], sort=False)["venta_neta_usd"]
            .sum()
            .reset_index()
        )
        for u_val, sd_val, m_val, v_val in grp_zs.itertuples(index=False, name=None):
            u_k = str(u_val or "OTROS").strip().upper() or "OTROS"
            sd_k = str(sd_val or "-").strip() or "-"
            m_i = int(m_val)
            if 1 <= m_i <= 12:
                zonas_map.setdefault(u_k, {}).setdefault(sd_k, [0.0] * 12)[m_i - 1] += float(v_val or 0.0)

    zonas_ordenadas = [z for z in orden_zonas if z in zonas_map] + sorted(
        z for z in zonas_map.keys() if z not in orden_zonas
    )
    matriz_zonas = []
    tot_gen_meses = [0.0] * 12
    for z_k in zonas_ordenadas:
        z_meses = [0.0] * 12
        sedes_list = []
        for sd_k, arr_m in zonas_map[z_k].items():
            arr_round = [round(x, 2) for x in arr_m]
            tot_sd = round(sum(arr_round), 2)
            if abs(tot_sd) < 0.01:
                continue
            for idx_m in range(12):
                z_meses[idx_m] += arr_round[idx_m]
            sedes_list.append({
                "sede": sd_k,
                "meses": arr_round,
                "total_2026": tot_sd,
            })
        sedes_list.sort(key=lambda r: -r["total_2026"])
        z_round = [round(x, 2) for x in z_meses]
        for idx_m in range(12):
            tot_gen_meses[idx_m] += z_round[idx_m]
        matriz_zonas.append({
            "zona": z_k,
            "meses": z_round,
            "total_2026": round(sum(z_round), 2),
            "sedes": sedes_list,
        })

    matriz_zonas_2026 = {
        "zonas": matriz_zonas,
        "total_general": {
            "meses": [round(x, 2) for x in tot_gen_meses],
            "total_2026": round(sum(tot_gen_meses), 2),
        },
    }

    return {
        "ok": True,
        "tiene_datos_2025": tiene_2025,
        "canal": str(canal or "mostrador").lower(),
        "modo_corte": "comparable" if es_comparable else "completo",
        "mes_foco": mf,
        "mes_vivo": mes_vivo,
        "dia_corte": dia_corte,
        "fecha_corte_2026": max_fecha_26,
        "label_columna_mom": lbl_mom,
        "kpis": {
            "venta_2026_usd": round(tot_v26, 2),
            "venta_2025_usd": round(tot_v25, 2),
            "delta_venta_usd": round(tot_v26 - tot_v25, 2),
            "var_yoy_pct": _pct_var(tot_v26, tot_v25),
            "venta_2025_anual_full_usd": round(tot_2025_anual_full, 2),
            "alcance_vs_2025_full_pct": round((tot_v26 / tot_2025_anual_full) * 100.0, 1) if tot_2025_anual_full > 0 else None,
            "mes_vivo_label": f"{MESES_CORTOS[mes_vivo - 1]} (D01-{dia_corte:02d})",
            "vivo_2026_usd": round(vivo_26_usd, 2),
            "vivo_2025_usd": round(vivo_25_usd, 2),
            "vivo_yoy_pct": _pct_var(vivo_26_usd, vivo_25_usd),
            "vivo_mom_pct": _pct_var(vivo_26_usd, vivo_prev_usd),
            "utilidad_2026_usd": round(tot_u26, 2),
            "utilidad_2025_usd": round(tot_u25, 2),
            "var_utilidad_yoy_pct": _pct_var(tot_u26, tot_u25),
            "mg_2026_pct": tot_mg26,
            "mg_2025_pct": tot_mg25,
            "delta_mg_pp": round(tot_mg26 - tot_mg25, 1),
            "clientes_2026": tot_cli26,
            "clientes_2025": tot_cli25,
            "var_clientes_yoy_pct": _pct_var(tot_cli26, tot_cli25),
            "cotizado_2026_usd": round(cot_f26, 2),
            "cotizado_2025_usd": round(cot_f25, 2),
            "var_cotizado_yoy_pct": _pct_var(cot_f26, cot_f25),
        },
        "serie_meses": serie_meses,
        "resumen_sedes": resumen_sedes,
        "ranking_vendedores": ranking_vendedores,
        "matriz_zonas_2026": matriz_zonas_2026,
    }


def construir_ficha_vendedor_yoy(
    cod_asesor: str,
    scope: Any,
    modo_corte: str = "comparable",
    reglas: int = 1,
) -> dict:
    cod_q = _norm_cod(cod_asesor)
    df_all, cot_map, _, _ = _obtener_base_yoy(reglas=reglas)
    _, info_mostrador = _obtener_padron_mostrador()
    info_ref = info_mostrador.get(cod_q)

    rol_sc = str(getattr(scope, "rol", "") or "").upper()
    full_acc = rol_sc in ("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL") or (
        rol_sc == "ALMACEN" and not getattr(scope, "ubi_scope", None)
    ) or (
        not getattr(scope, "cod_asesor", None) and not getattr(scope, "ubi_scope", None)
    )
    if not full_acc and hasattr(scope, "can_access_advisor"):
        ubi_ref = info_ref["ubi"] if info_ref else None
        if not scope.can_access_advisor(cod_q, ubi_ref):
            return {"ok": False, "error": "No tienes permisos para consultar este vendedor."}

    sub = df_all[df_all["cod_norm"] == cod_q] if not df_all.empty else pd.DataFrame()
    df_26_most = df_all[(df_all["anno"] == 2026) & (df_all["canal_rep"] == "MOSTRADOR")] if not df_all.empty else pd.DataFrame()
    mes_vivo = int(df_26_most["mes"].max()) if not df_26_most.empty else 12
    max_f26 = str(df_26_most[df_26_most["mes"] == mes_vivo]["fecha"].max() or f"2026-{mes_vivo:02d}-05") if not df_26_most.empty else "2026-12-05"
    dia_corte = int(max_f26[8:10]) if len(max_f26) >= 10 else 5
    es_comp = (str(modo_corte or "comparable").strip().lower() == "comparable")

    nombre_ase = info_ref["nombre"] if info_ref else (str(sub["asesor_display"].iloc[0]) if not sub.empty else cod_q)
    sede_ase = info_ref["zona"] if info_ref else (str(sub["sede_display"].iloc[0]) if not sub.empty else "-")

    meses_det = []
    for m in range(1, 13):
        s25 = sub[(sub["anno"] == 2025) & (sub["mes"] == m)] if not sub.empty else pd.DataFrame()
        s26 = sub[(sub["anno"] == 2026) & (sub["mes"] == m)] if not sub.empty else pd.DataFrame()
        s25_c = s25[s25["dia"] <= dia_corte] if (es_comp and m == mes_vivo and not s25.empty) else (s25.iloc[0:0] if (es_comp and m > mes_vivo and not s25.empty) else s25)

        v25 = float(s25_c["venta_neta_usd"].sum()) if not s25_c.empty else 0.0
        c25 = float(s25_c["costo_usd"].sum()) if not s25_c.empty else 0.0
        v26 = float(s26["venta_neta_usd"].sum()) if not s26.empty else 0.0
        c26 = float(s26["costo_usd"].sum()) if not s26.empty else 0.0

        if m == 1 and not sub.empty:
            s_dic25 = sub[(sub["anno"] == 2025) & (sub["mes"] == 12)]
            mom_p = _pct_var(v26, float(s_dic25["venta_neta_usd"].sum()) if not s_dic25.empty else 0.0)
        elif m == mes_vivo and m > 1 and not sub.empty:
            sp = sub[(sub["anno"] == 2026) & (sub["mes"] == (m - 1)) & (sub["dia"] <= dia_corte)]
            mom_p = _pct_var(v26, float(sp["venta_neta_usd"].sum()) if not sp.empty else 0.0)
        else:
            prev_26 = meses_det[-1]["venta_2026_usd"] if meses_det else None
            mom_p = _pct_var(v26, prev_26) if (prev_26 and m < mes_vivo) else None

        meses_det.append({
            "mes_num": m,
            "mes_corto": MESES_CORTOS[m - 1],
            "venta_2025_usd": round(v25, 2),
            "venta_2025_full_usd": round(float(s25["venta_neta_usd"].sum()) if not s25.empty else 0.0, 2),
            "mg_2025_pct": round(((v25 - c25) / v25) * 100.0, 1) if v25 > 0 else None,
            "clientes_2025": int(s25_c[s25_c["ruc_clean"] != ""]["ruc_clean"].nunique()) if not s25_c.empty else 0,
            "cotizado_2025_usd": round(cot_map.get((2025, m, cod_q), (0, 0.0))[1], 2),
            "venta_2026_usd": round(v26, 2),
            "mg_2026_pct": round(((v26 - c26) / v26) * 100.0, 1) if v26 > 0 else None,
            "clientes_2026": int(s26[s26["ruc_clean"] != ""]["ruc_clean"].nunique()) if not s26.empty else 0,
            "cotizado_2026_usd": round(cot_map.get((2026, m, cod_q), (0, 0.0))[1], 2),
            "delta_yoy_usd": round(v26 - v25, 2),
            "var_yoy_pct": _pct_var(v26, v25),
            "var_mom_pct": mom_p,
        })

    clientes_comp = []
    if not sub.empty:
        sub_c = sub[sub["ruc_clean"] != ""]
        if es_comp:
            sub_25_v = sub_c[(sub_c["anno"] == 2025) & ((sub_c["mes"] < mes_vivo) | ((sub_c["mes"] == mes_vivo) & (sub_c["dia"] <= dia_corte)))]
        else:
            sub_25_v = sub_c[sub_c["anno"] == 2025]
        sub_26_v = sub_c[sub_c["anno"] == 2026]

        c25_g = sub_25_v.groupby("ruc_clean")["venta_neta_usd"].sum().to_dict() if not sub_25_v.empty else {}
        c26_g = sub_26_v.groupby("ruc_clean")["venta_neta_usd"].sum().to_dict() if not sub_26_v.empty else {}
        nom_g = sub_c.groupby("ruc_clean")["Cliente_Nombre"].first().to_dict()

        for ruc_k in (set(c25_g.keys()) | set(c26_g.keys())):
            cv25 = float(c25_g.get(ruc_k, 0.0))
            cv26 = float(c26_g.get(ruc_k, 0.0))
            clientes_comp.append({
                "ruc": ruc_k,
                "cliente": str(nom_g.get(ruc_k) or ruc_k)[:55],
                "venta_2025_usd": round(cv25, 2),
                "venta_2026_usd": round(cv26, 2),
                "delta_usd": round(cv26 - cv25, 2),
                "var_yoy_pct": _pct_var(cv26, cv25),
            })
        clientes_comp.sort(key=lambda x: -max(x["venta_2026_usd"], x["venta_2025_usd"]))

    return {
        "ok": True,
        "cod_asesor": cod_q,
        "asesor": nombre_ase,
        "sede": sede_ase,
        "meses": meses_det,
        "top_clientes": clientes_comp[:25],
    }


def construir_ficha_sede_yoy(
    sede: str,
    scope: Any,
    modo_corte: str = "comparable",
    canal: str = "mostrador",
    reglas: int = 1,
) -> dict:
    sede_q = str(sede or "").strip()
    if not sede_q:
        return {"ok": False, "error": "Sede requerida"}

    df_all, _, _, _ = _obtener_base_yoy(reglas=reglas)
    canal_eff = str(canal or "mostrador").strip().lower()
    if not df_all.empty:
        if canal_eff == "mostrador":
            df_all = df_all[df_all["canal_rep"] == "MOSTRADOR"]
        elif canal_eff == "talleres":
            df_all = df_all[df_all["canal_rep"] == "TALLERES"]

    if not df_all.empty and getattr(scope, "ubi_scope", None):
        ubi_sc = str(scope.ubi_scope).strip().upper()
        df_all = df_all[df_all["ubi_display"].astype(str).str.upper() == ubi_sc]

    df_26_ref = df_all[df_all["anno"] == 2026] if not df_all.empty else pd.DataFrame()
    mes_vivo = int(df_26_ref["mes"].max()) if not df_26_ref.empty else 12
    max_f26 = (
        str(df_26_ref[df_26_ref["mes"] == mes_vivo]["fecha"].max() or f"2026-{mes_vivo:02d}-05")
        if not df_26_ref.empty
        else "2026-12-05"
    )
    dia_corte = int(max_f26[8:10]) if len(max_f26) >= 10 else 5
    es_comp = str(modo_corte or "comparable").strip().lower() == "comparable"

    sub = (
        df_all[df_all["sede_display"].astype(str).str.strip().str.upper() == sede_q.upper()]
        if not df_all.empty
        else pd.DataFrame()
    )
    sede_lbl = str(sub["sede_display"].iloc[0]) if not sub.empty else sede_q

    meses_det = []
    for m in range(1, 13):
        s25 = sub[(sub["anno"] == 2025) & (sub["mes"] == m)] if not sub.empty else pd.DataFrame()
        s26 = sub[(sub["anno"] == 2026) & (sub["mes"] == m)] if not sub.empty else pd.DataFrame()
        s25_c = (
            s25[s25["dia"] <= dia_corte]
            if (es_comp and m == mes_vivo and not s25.empty)
            else (s25.iloc[0:0] if (es_comp and m > mes_vivo and not s25.empty) else s25)
        )

        v25 = float(s25_c["venta_neta_usd"].sum()) if not s25_c.empty else 0.0
        v26 = float(s26["venta_neta_usd"].sum()) if not s26.empty else 0.0

        if m == 1 and not sub.empty:
            s_dic25 = sub[(sub["anno"] == 2025) & (sub["mes"] == 12)]
            mom_p = _pct_var(v26, float(s_dic25["venta_neta_usd"].sum()) if not s_dic25.empty else 0.0)
        elif m == mes_vivo and m > 1 and not sub.empty:
            sp = sub[(sub["anno"] == 2026) & (sub["mes"] == (m - 1)) & (sub["dia"] <= dia_corte)]
            mom_p = _pct_var(v26, float(sp["venta_neta_usd"].sum()) if not sp.empty else 0.0)
        else:
            prev_26 = meses_det[-1]["venta_2026_usd"] if meses_det else None
            mom_p = _pct_var(v26, prev_26) if (prev_26 and m < mes_vivo) else None

        meses_det.append({
            "mes_num": m,
            "mes_corto": MESES_CORTOS[m - 1],
            "venta_2025_usd": round(v25, 2),
            "venta_2025_full_usd": round(float(s25["venta_neta_usd"].sum()) if not s25.empty else 0.0, 2),
            "venta_2026_usd": round(v26, 2),
            "delta_yoy_usd": round(v26 - v25, 2),
            "var_yoy_pct": _pct_var(v26, v25),
            "var_mom_pct": mom_p,
        })

    return {
        "ok": True,
        "sede": sede_lbl,
        "modo_corte": "comparable" if es_comp else "completo",
        "meses": meses_det,
    }


_ALM_FAC_LOCK = threading.Lock()
_ALM_FAC_MEM_CACHE: Dict[str, Any] = {
    "signature": None,
    "last_check_ts": 0.0,
    "db_target": None,
    "reglas": None,
    "pack": None,
}
_ERP_COMP_META_CACHE: Dict[str, dict] = {}
_ERP_META_STATE: Dict[str, Any] = {
    "max_comp": 0,
    "last_sync_ts": 0.0,
}


def _sincronizar_meta_erp_incremental(es_db_produccion: bool) -> None:
    """Sincroniza en bloque e incrementalmente Serie-Numero, PedidoRef e IGV desde Spring ERP."""
    import time

    if not es_db_produccion:
        return
    ahora = time.time()
    if _ERP_META_STATE["max_comp"] > 0 and (ahora - _ERP_META_STATE["last_sync_ts"]) < 25.0:
        return

    try:
        from app_embudo.integrations.spring_erp import spring_erp_cursor

        max_prev = int(_ERP_META_STATE["max_comp"] or 0)
        with spring_erp_cursor() as cur:
            if max_prev <= 0:
                cur.execute(
                    """
                    SELECT
                        Comprobante,
                        LTRIM(RTRIM(COALESCE(TipoComprobante, ''))) AS TipoComprobante,
                        LTRIM(RTRIM(COALESCE(SerieDocumento, ''))) AS SerieDocumento,
                        NumeroDocumento,
                        LTRIM(RTRIM(COALESCE(PedidoReferencia, DocumentoReferencia, ''))) AS PedidoRef,
                        CAST(COALESCE(MontoAfecto, 0) AS FLOAT) AS MontoAfecto,
                        CAST(COALESCE(MontoImpuestos, 0) AS FLOAT) AS MontoImpuestos,
                        CAST(COALESCE(MontoTotal, 0) AS FLOAT) AS MontoTotal
                    FROM IN_Comprobante WITH (NOLOCK)
                    WHERE FechaEmision >= '2025-01-01'
                    """
                )
            else:
                cur.execute(
                    """
                    SELECT
                        Comprobante,
                        LTRIM(RTRIM(COALESCE(TipoComprobante, ''))) AS TipoComprobante,
                        LTRIM(RTRIM(COALESCE(SerieDocumento, ''))) AS SerieDocumento,
                        NumeroDocumento,
                        LTRIM(RTRIM(COALESCE(PedidoReferencia, DocumentoReferencia, ''))) AS PedidoRef,
                        CAST(COALESCE(MontoAfecto, 0) AS FLOAT) AS MontoAfecto,
                        CAST(COALESCE(MontoImpuestos, 0) AS FLOAT) AS MontoImpuestos,
                        CAST(COALESCE(MontoTotal, 0) AS FLOAT) AS MontoTotal
                    FROM IN_Comprobante WITH (NOLOCK)
                    WHERE Comprobante > ?
                    """,
                    (max_prev,),
                )

            nuevo_max = max_prev
            for cid, tcomp, serie, num, ped_ref, m_af, m_igv, m_tot in cur.fetchall():
                if cid is None:
                    continue
                try:
                    cid_int = int(cid)
                    if cid_int > nuevo_max:
                        nuevo_max = cid_int
                except Exception:
                    pass
                ck = str(cid).strip()
                s_clean = str(serie or "").strip().upper()
                n_clean = str(num or "").strip()
                nro_doc = f"{s_clean}-{n_clean}" if (s_clean and n_clean) else (n_clean or f"#{ck}")
                base_sub = float(m_af or 0.0)
                igv_raw = float(m_igv or 0.0)
                tot_raw = float(m_tot or 0.0)
                if abs(base_sub) < 0.01 and abs(tot_raw - igv_raw) > 0.01:
                    base_sub = tot_raw - igv_raw
                if abs(base_sub) > 0.01:
                    tasa = max(0.0, min(0.25, round(abs(igv_raw) / abs(base_sub), 4)))
                else:
                    tasa = 0.0 if abs(igv_raw) < 0.01 and abs(tot_raw) > 0.01 else 0.18
                _ERP_COMP_META_CACHE[ck] = {
                    "nro_documento": nro_doc,
                    "tipo_erp": str(tcomp or "").strip().upper(),
                    "pedido_ref": str(ped_ref or "").strip(),
                    "tasa_igv": tasa,
                }
            _ERP_META_STATE["max_comp"] = nuevo_max
            _ERP_META_STATE["last_sync_ts"] = ahora
    except Exception:
        _ERP_META_STATE["last_sync_ts"] = ahora


_ALM_FAC_HIST_CACHE: Dict[str, Any] = {
    "hist_sig": None,
    "df_items_hist": pd.DataFrame(),
    "df_fac_hist": pd.DataFrame(),
    "idx_comp_hist": {},
    "doc_to_comp_hist": {},
}
_ERP_BG_SYNC_RUNNING = False


def _procesar_chunk_facturas_almacen(
    df: pd.DataFrame,
    reglas: int,
    cods_mostrador: Set[str],
    info_mostrador: Dict[str, dict],
    skus_vehiculos: Set[str],
) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, Any], Dict[str, str]]:
    if df.empty:
        return pd.DataFrame(), pd.DataFrame(), {}, {}

    if int(reglas) == 1:
        reg = obtener_reglas_activas()
        res_c = aplicar_exclusion_clientes(df, reg.get("clientes", []))
        df = res_c[0] if isinstance(res_c, tuple) else res_c
        res_p = aplicar_exclusion_productos(df, reg.get("productos", []))
        df = res_p[0] if isinstance(res_p, tuple) else res_p
    if df.empty:
        return pd.DataFrame(), pd.DataFrame(), {}, {}

    df["anno"] = pd.to_numeric(df["anno"], errors="coerce").fillna(0).astype(int)
    df["mes"] = pd.to_numeric(df["mes"], errors="coerce").fillna(0).astype(int)
    df["cod_norm"] = df["id_vendedor"].map(_norm_cod)
    df["vend_upper"] = df["vendedor"].fillna("").astype(str).str.strip().str.upper()
    df["suc_upper"] = df["sucursal"].fillna("").astype(str).str.strip().str.upper()
    df["sku_upper"] = df["Codigo_Repuesto"].fillna("").astype(str).str.strip().str.upper()
    df["desc_upper"] = df["Descripcion_Repuesto"].fillna("").astype(str).str.strip().str.upper()

    es_most = df["cod_norm"].isin(cods_mostrador)
    es_tall = (~es_most) & df["vend_upper"].str.contains("TALLER", na=False)
    df["canal_rep"] = ""
    df.loc[es_most, "canal_rep"] = "MOSTRADOR"
    df.loc[es_tall, "canal_rep"] = "TALLER"
    df = df[df["canal_rep"].isin(("MOSTRADOR", "TALLER"))].copy()
    if df.empty:
        return pd.DataFrame(), pd.DataFrame(), {}, {}

    mask_veh_taller = (
        (df["canal_rep"] == "TALLER")
        & (
            df["sku_upper"].isin(skus_vehiculos)
            | (
                (df["valor_venta_usd"].abs() >= 8000)
                & df["desc_upper"].apply(lambda d: any(k in d for k in KW_UNIDADES_VEHICULOS))
            )
        )
    )
    df = df[~mask_veh_taller].copy()
    if df.empty:
        return pd.DataFrame(), pd.DataFrame(), {}, {}

    uniq_vend = df[["cod_norm", "vendedor", "suc_upper", "canal_rep"]].drop_duplicates()
    map_ase, map_sede, map_ubi = {}, {}, {}
    for cod_i, vend_i, suc_i, can_i in uniq_vend.itertuples(index=False, name=None):
        key_v = (cod_i, vend_i, suc_i, can_i)
        if can_i == "MOSTRADOR" and cod_i in info_mostrador:
            inf = info_mostrador[cod_i]
            map_ase[key_v] = inf["nombre"]
            map_sede[key_v] = inf["zona"]
            map_ubi[key_v] = inf["ubi"]
        else:
            sede_t, ubi_t = _normalizar_sede_taller(suc_i, str(vend_i or ""))
            map_ase[key_v] = str(vend_i or f"Taller {cod_i}").strip()
            map_sede[key_v] = sede_t
            map_ubi[key_v] = ubi_t

    keys_series = list(zip(df["cod_norm"], df["vendedor"], df["suc_upper"], df["canal_rep"]))
    df["asesor_display"] = [map_ase[k] for k in keys_series]
    df["sede_display"] = [map_sede[k] for k in keys_series]
    df["ubi_display"] = [map_ubi[k] for k in keys_series]
    df["ruc_clean"] = df["Cliente_RUC"].fillna("").astype(str).str.strip()
    df["cliente_clean"] = df["Cliente_Nombre"].fillna("").astype(str).str.strip()
    df["comprobante_clean"] = df["comprobante"].fillna("").astype(str).str.strip()
    df["tipo_clean"] = df["tipo_comprobante"].fillna("FA").astype(str).str.strip().str.upper().replace({"": "FA"})
    df["cantidad"] = pd.to_numeric(df["cantidad"], errors="coerce").fillna(0.0)
    df["valor_venta_usd"] = pd.to_numeric(df["valor_venta_usd"], errors="coerce").fillna(0.0)
    df["Codigo_Repuesto"] = df["Codigo_Repuesto"].fillna("").astype(str).str.strip()
    df["Descripcion_Repuesto"] = df["Descripcion_Repuesto"].fillna("").astype(str).str.strip()

    cols_keep = [
        "anno", "mes", "fecha", "fecha_hora", "comprobante_clean", "tipo_clean", "doc_fiscal",
        "cod_norm", "canal_rep", "asesor_display", "sede_display", "ubi_display",
        "ruc_clean", "cliente_clean", "Codigo_Repuesto", "Descripcion_Repuesto",
        "cantidad", "valor_venta_usd",
    ]
    df = df[cols_keep].reset_index(drop=True)

    sku_prev_map: Dict[str, List[str]] = {}
    sku_blob_map: Dict[str, List[str]] = {}
    for cid_i, sk_i, ds_i in zip(df["comprobante_clean"], df["Codigo_Repuesto"], df["Descripcion_Repuesto"]):
        if sk_i:
            p_lst = sku_prev_map.setdefault(cid_i, [])
            if len(p_lst) < 3 and sk_i not in p_lst:
                p_lst.append(sk_i)
        if sk_i or ds_i:
            sku_blob_map.setdefault(cid_i, []).append(f"{sk_i} {ds_i}")

    df_fac = df.groupby("comprobante_clean", as_index=False, sort=False).agg(
        canal_rep=("canal_rep", "first"),
        tipo_base=("tipo_clean", "first"),
        doc_fiscal=("doc_fiscal", "first"),
        fecha=("fecha", "first"),
        fecha_hora=("fecha_hora", "max"),
        cod_asesor=("cod_norm", "first"),
        asesor=("asesor_display", "first"),
        sede=("sede_display", "first"),
        ubi=("ubi_display", "first"),
        cliente_ruc=("ruc_clean", "first"),
        cliente=("cliente_clean", "first"),
        lineas_sku=("Codigo_Repuesto", "count"),
        cantidad_total=("cantidad", "sum"),
        valor_venta_usd=("valor_venta_usd", "sum"),
    )

    nro_docs, tipos_out, peds_out, tasas_out, igvs_out, tots_out, skus_res_out, blobs_out = (
        [], [], [], [], [], [], [], []
    )
    doc_to_comp: Dict[str, str] = {}

    for row_f in df_fac.itertuples(index=False):
        cid = str(row_f.comprobante_clean)
        mc = _ERP_COMP_META_CACHE.get(cid)
        tasa = float(mc["tasa_igv"]) if mc else 0.18
        doc_f = str((mc["nro_documento"] if mc else "") or row_f.doc_fiscal or f"#{cid}").strip()
        if doc_f == f"#{cid}" and row_f.doc_fiscal:
            doc_f = str(row_f.doc_fiscal).strip()
        t_out = str((mc["tipo_erp"] if (mc and mc["tipo_erp"]) else "") or row_f.tipo_base or "FA")
        ped_out = str(mc["pedido_ref"] if mc else "")
        vv = round(float(row_f.valor_venta_usd or 0.0), 2)
        igv = round(vv * tasa, 2)
        tot_c = round(vv + igv, 2)
        sk_res = ", ".join(sku_prev_map.get(cid, []))
        sk_all = " ".join(sku_blob_map.get(cid, []))

        nro_docs.append(doc_f)
        tipos_out.append(t_out)
        peds_out.append(ped_out)
        tasas_out.append(round(tasa * 100.0, 1))
        igvs_out.append(igv)
        tots_out.append(tot_c)
        skus_res_out.append(sk_res)
        blobs_out.append(
            f"{cid} {doc_f} {ped_out} {row_f.cliente} {row_f.cliente_ruc} {row_f.asesor} {row_f.sede} {sk_all}".lower()
        )
        if doc_f:
            doc_to_comp[doc_f.upper()] = cid

    df_fac["nro_documento"] = nro_docs
    df_fac["tipo"] = tipos_out
    df_fac["pedido_ref"] = peds_out
    df_fac["tasa_igv_pct"] = tasas_out
    df_fac["cantidad_total"] = df_fac["cantidad_total"].round(2)
    df_fac["valor_venta_usd"] = df_fac["valor_venta_usd"].round(2)
    df_fac["igv_usd"] = igvs_out
    df_fac["total_con_igv_usd"] = tots_out
    df_fac["skus_resumen"] = skus_res_out
    df_fac["_search_blob"] = blobs_out

    df_fac = df_fac.sort_values(["fecha_hora", "comprobante_clean"], ascending=[False, False]).reset_index(drop=True)
    idx_comp = df.groupby("comprobante_clean", sort=False).indices
    return df, df_fac, idx_comp, doc_to_comp


def _obtener_pack_facturas_almacen(reglas: int = 1) -> dict:
    """Pre-agrupa facturas e indice de busqueda en RAM (<10ms por busqueda, CERO columnas de costo).

    Mantiene los meses historicos cerrados congelados en _ALM_FAC_HIST_CACHE y solo recalcula
    el mes en curso (~180ms en vez de ~18s) tras cada sincronizacion.
    """
    global _ERP_BG_SYNC_RUNNING
    import time
    from app_embudo.core.settings import settings

    from app_embudo.core.response_cache import version_dbs

    db_target = settings.db_cache or DB_CACHE
    es_prod = os.path.exists(DB_CACHE) and (os.path.abspath(db_target) == os.path.abspath(DB_CACHE))
    ahora = time.time()
    sync_ver_now = version_dbs()[3]

    # Fast-path sin tocar disco si se verifico hace menos de 15s y no hubo nuevo sync ETL
    if (
        _ALM_FAC_MEM_CACHE["pack"] is not None
        and _ALM_FAC_MEM_CACHE["db_target"] == db_target
        and _ALM_FAC_MEM_CACHE["reglas"] == int(reglas)
        and _ALM_FAC_MEM_CACHE.get("sync_ver") == sync_ver_now
        and (ahora - float(_ALM_FAC_MEM_CACHE["last_check_ts"] or 0.0)) < 15.0
    ):
        return _ALM_FAC_MEM_CACHE["pack"]

    if float(_ERP_META_STATE["last_sync_ts"] or 0.0) <= 0.0:
        _sincronizar_meta_erp_incremental(es_prod)
    elif es_prod and (ahora - float(_ERP_META_STATE["last_sync_ts"] or 0.0)) >= 45.0 and not _ERP_BG_SYNC_RUNNING:
        def _bg_erp_meta():
            global _ERP_BG_SYNC_RUNNING
            try:
                _sincronizar_meta_erp_incremental(True)
            finally:
                _ERP_BG_SYNC_RUNNING = False
        _ERP_BG_SYNC_RUNNING = True
        threading.Thread(target=_bg_erp_meta, daemon=True).start()

    biz_sig = business_config_sig(settings.db_config)
    with _ALM_FAC_LOCK:
        if not os.path.exists(db_target):
            return {"df_items": pd.DataFrame(), "df_fac": pd.DataFrame(), "idx_comp": {}, "doc_to_comp": {}}

        hoy = datetime.now()
        cur_y, cur_m = hoy.year, hoy.month

        with sqlite3.connect(db_target, timeout=30) as con:
            tbl_ok = con.execute(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='velocimetro_oficial_detalle'"
            ).fetchone()[0]
            if not tbl_ok:
                return {"df_items": pd.DataFrame(), "df_fac": pd.DataFrame(), "idx_comp": {}, "doc_to_comp": {}}

            cols_tbl = {r[1] for r in con.execute("PRAGMA table_info(velocimetro_oficial_detalle)").fetchall()}
            col_ver = "MAX(actualizado_en)" if "actualizado_en" in cols_tbl else "MAX(fecha)"
            cnt_cur, max_ver_cur = con.execute(
                f"SELECT COUNT(*), {col_ver} FROM velocimetro_oficial_detalle WHERE anno = ? AND mes = ?",
                (cur_y, cur_m),
            ).fetchone()
            cnt_hist = int(
                con.execute(
                    "SELECT COUNT(*) FROM velocimetro_oficial_detalle WHERE anno IN (2025, 2026) AND NOT (anno = ? AND mes = ?)",
                    (cur_y, cur_m),
                ).fetchone()[0]
                or 0
            )

            sig = (
                db_target,
                cnt_hist,
                int(cnt_cur or 0),
                str(max_ver_cur or ""),
                biz_sig,
                int(reglas),
            )
            if _ALM_FAC_MEM_CACHE["signature"] == sig and _ALM_FAC_MEM_CACHE["pack"] is not None:
                _ALM_FAC_MEM_CACHE["last_check_ts"] = ahora
                return _ALM_FAC_MEM_CACHE["pack"]

            cods_mostrador, info_mostrador = _obtener_padron_mostrador()
            sel_fhora = "COALESCE(CAST(fecha_hora AS TEXT), CAST(fecha AS TEXT))" if "fecha_hora" in cols_tbl else "CAST(fecha AS TEXT)"
            sel_tipo = "COALESCE(tipo_comprobante, 'FA')" if "tipo_comprobante" in cols_tbl else "'FA'"
            sel_cant = "COALESCE(cantidad, 1.0)" if "cantidad" in cols_tbl else "1.0"
            sel_docf = "COALESCE(doc_fiscal, '')" if "doc_fiscal" in cols_tbl else "''"

            skus_vehiculos = set()
            if con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='cache_maestro_stock_erp'").fetchone()[0]:
                for cod_i, lcod, ldesc, fdesc in con.execute(
                    "SELECT UPPER(TRIM(codigo)), UPPER(TRIM(linea_cod)), UPPER(TRIM(linea_desc)), UPPER(TRIM(familia_desc)) FROM cache_maestro_stock_erp"
                ):
                    if (
                        lcod in ("01", "02", "03", "VH", "CM", "AU")
                        or ldesc in ("CAMIONES", "AUTOS", "BUSES", "VEHICULOS", "MAQUINARIA")
                        or fdesc in ("AUTOS", "CAMIONES", "TRACTOCAMIONES", "BUSES")
                    ):
                        skus_vehiculos.add(str(cod_i))

            # SEGURIDAD: CERO columnas de costo seleccionadas en SQL
            sql_base_alm = f"""
                SELECT
                    anno,
                    mes,
                    substr(CAST(fecha AS TEXT), 1, 10) AS fecha,
                    substr({sel_fhora}, 1, 19) AS fecha_hora,
                    CAST(comprobante AS TEXT) AS comprobante,
                    UPPER(TRIM({sel_tipo})) AS tipo_comprobante,
                    TRIM({sel_docf}) AS doc_fiscal,
                    id_vendedor,
                    vendedor,
                    sucursal,
                    region_mayor,
                    cliente_nombre AS Cliente_Nombre,
                    cliente_ruc AS Cliente_RUC,
                    codigo_repuesto AS Codigo_Repuesto,
                    descripcion_repuesto AS Descripcion_Repuesto,
                    CAST({sel_cant} AS FLOAT) AS cantidad,
                    COALESCE(venta_neta_usd, 0.0) AS valor_venta_usd
                FROM velocimetro_oficial_detalle
            """

            hist_sig = (db_target, cnt_hist, biz_sig, int(reglas), len(skus_vehiculos))
            if _ALM_FAC_HIST_CACHE["hist_sig"] != hist_sig:
                df_h_raw = pd.read_sql_query(
                    f"{sql_base_alm} WHERE anno IN (2025, 2026) AND NOT (anno = ? AND mes = ?)",
                    con,
                    params=(cur_y, cur_m),
                )
                df_ih, df_fh, idx_h, doc_h = _procesar_chunk_facturas_almacen(
                    df_h_raw, reglas, cods_mostrador, info_mostrador, skus_vehiculos
                )
                _ALM_FAC_HIST_CACHE.update({
                    "hist_sig": hist_sig,
                    "df_items_hist": df_ih,
                    "df_fac_hist": df_fh,
                    "idx_comp_hist": idx_h,
                    "doc_to_comp_hist": doc_h,
                })

            df_c_raw = pd.read_sql_query(
                f"{sql_base_alm} WHERE anno = ? AND mes = ?",
                con,
                params=(cur_y, cur_m),
            )

        df_ic, df_fc, idx_c, doc_c = _procesar_chunk_facturas_almacen(
            df_c_raw, reglas, cods_mostrador, info_mostrador, skus_vehiculos
        )

        df_ih = _ALM_FAC_HIST_CACHE["df_items_hist"]
        df_fh = _ALM_FAC_HIST_CACHE["df_fac_hist"]
        idx_h = _ALM_FAC_HIST_CACHE["idx_comp_hist"]
        doc_h = _ALM_FAC_HIST_CACHE["doc_to_comp_hist"]

        offset = len(df_ih)
        if offset > 0 and not df_ic.empty:
            df = pd.concat([df_ih, df_ic], ignore_index=True)
            idx_comp = dict(idx_h)
            for k_c, arr_c in idx_c.items():
                idx_comp[k_c] = arr_c + offset
        elif offset > 0:
            df = df_ih
            idx_comp = idx_h
        else:
            df = df_ic
            idx_comp = idx_c

        if not df_fc.empty and not df_fh.empty:
            df_fac = pd.concat([df_fc, df_fh], ignore_index=True)
        elif not df_fc.empty:
            df_fac = df_fc
        else:
            df_fac = df_fh

        doc_to_comp = dict(doc_h)
        doc_to_comp.update(doc_c)

        pack = {
            "df_items": df,
            "df_fac": df_fac,
            "idx_comp": idx_comp,
            "doc_to_comp": doc_to_comp,
        }
        _ALM_FAC_MEM_CACHE.update({
            "signature": sig,
            "sync_ver": sync_ver_now,
            "last_check_ts": ahora,
            "db_target": db_target,
            "reglas": int(reglas),
            "pack": pack,
        })
        return pack


def consultar_facturas_almacen(
    *,
    scope: Any,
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
    incluir_todas_sin_paginar: bool = False,
) -> dict:
    pack = _obtener_pack_facturas_almacen(reglas=reglas)
    df_fac = pack["df_fac"]
    df_items = pack["df_items"]

    if df_fac.empty:
        hoy_s = datetime.now().strftime("%Y-%m-%d")
        return {
            "ok": True,
            "fecha_desde": fecha_desde or f"{hoy_s[:7]}-01",
            "fecha_hasta": fecha_hasta or hoy_s,
            "page": 1,
            "page_size": page_size,
            "total_filtrado": 0,
            "total_pages": 1,
            "filtros_disponibles": {"sedes": [], "asesores": [], "max_fecha": hoy_s},
            "kpis": {
                "total_comprobantes": 0,
                "facturas_boletas_docs": 0,
                "nc_docs": 0,
                "total_lineas_sku": 0,
                "cantidad_total": 0.0,
                "valor_venta_usd": 0.0,
                "igv_usd": 0.0,
                "total_con_igv_usd": 0.0,
            },
            "items": [],
            "_df_items_filtrado": df_items,
            "_erp_meta": _ERP_COMP_META_CACHE,
        }

    canal_norm = str(canal or "mostrador").strip().lower()
    if canal_norm in ("1", "mostrador", "solo_asesores"):
        sub_f = df_fac[df_fac["canal_rep"] == "MOSTRADOR"]
    elif canal_norm in ("talleres", "taller"):
        sub_f = df_fac[df_fac["canal_rep"] == "TALLER"]
    else:
        sub_f = df_fac

    if getattr(scope, "ubi_scope", None):
        u_sc = str(scope.ubi_scope).strip().upper()
        sub_f = sub_f[sub_f["ubi"].str.upper() == u_sc]

    max_fecha_db = str(sub_f["fecha"].max() if not sub_f.empty else df_fac["fecha"].max() or datetime.now().strftime("%Y-%m-%d"))
    f_hasta = str(fecha_hasta or "").strip()[:10]
    f_desde = str(fecha_desde or "").strip()[:10]
    if len(f_hasta) != 10:
        f_hasta = max_fecha_db
    if len(f_desde) != 10:
        f_desde = f"{f_hasta[:7]}-01"
    if f_desde > f_hasta:
        f_desde, f_hasta = f_hasta, f_desde

    sub_f = sub_f[(sub_f["fecha"] >= f_desde) & (sub_f["fecha"] <= f_hasta)]

    sedes_disp = sorted({s for s in sub_f["sede"].dropna().unique().tolist() if str(s).strip()}) if not sub_f.empty else []
    asesores_disp = sorted({a for a in sub_f["asesor"].dropna().unique().tolist() if str(a).strip()}) if not sub_f.empty else []

    ubi_f = str(ubi or "").strip().upper()
    if ubi_f and not sub_f.empty:
        sub_f = sub_f[sub_f["ubi"].str.upper() == ubi_f]

    sede_f = str(sede or "").strip().upper()
    if sede_f and not sub_f.empty:
        sub_f = sub_f[sub_f["sede"].str.upper() == sede_f]

    ase_f = str(asesor or "").strip().upper()
    if ase_f and not sub_f.empty:
        sub_f = sub_f[(sub_f["asesor"].str.upper() == ase_f) | (sub_f["cod_asesor"].str.upper() == ase_f)]

    tipo_f = str(tipo or "").strip().upper()
    if tipo_f == "FA_BV" and not sub_f.empty:
        sub_f = sub_f[sub_f["tipo"].isin(("FA", "BV"))]
    elif tipo_f in ("FA", "BV", "NC") and not sub_f.empty:
        sub_f = sub_f[sub_f["tipo"] == tipo_f]

    q_f = str(q or "").strip().lower()
    if q_f and not sub_f.empty:
        tokens = [t for t in q_f.split() if t]
        for tok in tokens:
            sub_f = sub_f[sub_f["_search_blob"].str.contains(tok, case=False, na=False, regex=False)]
            if sub_f.empty:
                break

    if sub_f.empty:
        return {
            "ok": True,
            "fecha_desde": f_desde,
            "fecha_hasta": f_hasta,
            "page": 1,
            "page_size": page_size,
            "total_filtrado": 0,
            "total_pages": 1,
            "filtros_disponibles": {"sedes": sedes_disp, "asesores": asesores_disp, "max_fecha": max_fecha_db},
            "kpis": {
                "total_comprobantes": 0,
                "facturas_boletas_docs": 0,
                "nc_docs": 0,
                "total_lineas_sku": 0,
                "cantidad_total": 0.0,
                "valor_venta_usd": 0.0,
                "igv_usd": 0.0,
                "total_con_igv_usd": 0.0,
            },
            "items": [],
            "_df_items_filtrado": df_items.iloc[0:0],
            "_erp_meta": _ERP_COMP_META_CACHE,
        }

    ord_clean = str(orden or "fecha_desc").strip().lower()
    if ord_clean == "fecha_asc":
        grp = sub_f.sort_values(["fecha_hora", "comprobante_clean"], ascending=[True, True])
    elif ord_clean == "monto_desc":
        grp = sub_f.sort_values(["valor_venta_usd", "fecha_hora"], ascending=[False, False])
    elif ord_clean == "monto_asc":
        grp = sub_f.sort_values(["valor_venta_usd", "fecha_hora"], ascending=[True, False])
    elif ord_clean == "cant_desc":
        grp = sub_f.sort_values(["cantidad_total", "valor_venta_usd"], ascending=[False, False])
    else:
        grp = sub_f  # Ya viene ordenado por fecha_desc en RAM

    total_docs = int(len(grp))
    nc_docs = int((grp["tipo"] == "NC").sum())
    fa_bv_docs = total_docs - nc_docs
    tot_lineas = int(grp["lineas_sku"].sum())
    tot_cant = round(float(grp["cantidad_total"].sum()), 2)
    tot_vv = round(float(grp["valor_venta_usd"].sum()), 2)
    tot_igv_kpi = round(float(grp["igv_usd"].sum()), 2)
    tot_con_igv_kpi = round(float(grp["total_con_igv_usd"].sum()), 2)

    page_i = max(1, int(page or 1))
    page_sz = min(250, max(20, int(page_size or 100)))
    total_pages = max(1, (total_docs + page_sz - 1) // page_sz)
    if page_i > total_pages:
        page_i = total_pages

    if incluir_todas_sin_paginar:
        grp_slice = grp
    else:
        start = (page_i - 1) * page_sz
        grp_slice = grp.iloc[start: start + page_sz]

    cols_json = [
        "comprobante_clean", "nro_documento", "tipo", "pedido_ref", "fecha", "fecha_hora",
        "cod_asesor", "asesor", "sede", "ubi", "cliente_ruc", "cliente",
        "lineas_sku", "cantidad_total", "skus_resumen", "tasa_igv_pct",
        "valor_venta_usd", "igv_usd", "total_con_igv_usd",
    ]
    items_out = [
        {
            "comprobante": str(r[0]),
            "nro_documento": str(r[1]),
            "tipo": str(r[2]),
            "pedido_ref": str(r[3]),
            "fecha": str(r[4]),
            "fecha_hora": str(r[5]),
            "cod_asesor": str(r[6]),
            "asesor": str(r[7]),
            "sede": str(r[8]),
            "ubi": str(r[9]),
            "cliente_ruc": str(r[10]),
            "cliente": str(r[11]),
            "lineas_sku": int(r[12]),
            "cantidad_total": float(r[13]),
            "skus_resumen": str(r[14]),
            "tasa_igv_pct": float(r[15]),
            "valor_venta_usd": float(r[16]),
            "igv_usd": float(r[17]),
            "total_con_igv_usd": float(r[18]),
        }
        for r in grp_slice[cols_json].itertuples(index=False, name=None)
    ]

    df_items_export = None
    if incluir_todas_sin_paginar:
        comps_set = set(grp["comprobante_clean"].tolist())
        df_items_export = df_items[df_items["comprobante_clean"].isin(comps_set)]

    return {
        "ok": True,
        "fecha_desde": f_desde,
        "fecha_hasta": f_hasta,
        "page": page_i,
        "page_size": page_sz,
        "total_filtrado": total_docs,
        "total_pages": total_pages,
        "filtros_disponibles": {
            "sedes": sedes_disp,
            "asesores": asesores_disp,
            "max_fecha": max_fecha_db,
        },
        "kpis": {
            "total_comprobantes": total_docs,
            "facturas_boletas_docs": fa_bv_docs,
            "nc_docs": nc_docs,
            "total_lineas_sku": tot_lineas,
            "cantidad_total": tot_cant,
            "valor_venta_usd": tot_vv,
            "igv_usd": tot_igv_kpi,
            "total_con_igv_usd": tot_con_igv_kpi,
        },
        "items": items_out,
        "_df_items_filtrado": df_items_export,
        "_erp_meta": _ERP_COMP_META_CACHE if incluir_todas_sin_paginar else None,
    }


def consultar_detalle_factura_almacen(
    *,
    comprobante: str,
    scope: Any,
    reglas: int = 1,
) -> dict:
    comp_q = str(comprobante or "").strip()
    if not comp_q:
        return {"ok": False, "error": "Comprobante requerido"}

    pack = _obtener_pack_facturas_almacen(reglas=reglas)
    df_items = pack["df_items"]
    idx_comp = pack["idx_comp"]
    doc_to_comp = pack["doc_to_comp"]

    if df_items.empty:
        return {"ok": False, "error": f"Comprobante no encontrado: {comp_q}"}

    cid = comp_q if comp_q in idx_comp else doc_to_comp.get(comp_q.upper(), "")
    if not cid or cid not in idx_comp:
        return {"ok": False, "error": f"Comprobante no encontrado: {comp_q}"}

    sub = df_items.iloc[idx_comp[cid]]
    if getattr(scope, "ubi_scope", None):
        u_sc = str(scope.ubi_scope).strip().upper()
        if str(sub["ubi_display"].iloc[0]).upper() != u_sc:
            return {"ok": False, "error": "No tienes permiso para ver comprobantes de otra zona"}

    meta_c = _ERP_COMP_META_CACHE.get(cid) or {}
    tasa = float(meta_c.get("tasa_igv", 0.18))
    doc_f = str(meta_c.get("nro_documento") or sub["doc_fiscal"].iloc[0] or f"#{cid}").strip()

    items_det = []
    tot_cant = 0.0
    tot_vv = 0.0
    tot_igv = 0.0
    tot_con_igv = 0.0

    for row in sub.itertuples(index=False):
        cant = round(float(row.cantidad or 0.0), 2)
        vv = round(float(row.valor_venta_usd or 0.0), 2)
        igv = round(vv * tasa, 2)
        con_igv = round(vv + igv, 2)
        p_unit = round(abs(vv) / abs(cant), 2) if abs(cant) > 0.0001 else round(abs(vv), 2)
        if vv < 0 and p_unit > 0:
            p_unit = -p_unit

        tot_cant += cant
        tot_vv += vv
        tot_igv += igv
        tot_con_igv += con_igv

        items_det.append({
            "codigo_repuesto": str(row.Codigo_Repuesto or "").strip(),
            "descripcion_repuesto": str(row.Descripcion_Repuesto or "").strip(),
            "cantidad": cant,
            "precio_unit_usd": p_unit,
            "valor_venta_usd": vv,
            "igv_usd": igv,
            "total_con_igv_usd": con_igv,
        })

    first = sub.iloc[0]
    return {
        "ok": True,
        "resumen": {
            "comprobante": cid,
            "nro_documento": doc_f,
            "tipo": str(meta_c.get("tipo_erp") or first["tipo_clean"] or "FA"),
            "pedido_ref": str(meta_c.get("pedido_ref") or ""),
            "fecha": str(first["fecha"] or ""),
            "fecha_hora": str(sub["fecha_hora"].max() or first["fecha"] or ""),
            "cod_asesor": str(first["cod_norm"] or ""),
            "asesor": str(first["asesor_display"] or ""),
            "sede": str(first["sede_display"] or ""),
            "ubi": str(first["ubi_display"] or ""),
            "cliente_ruc": str(first["ruc_clean"] or ""),
            "cliente": str(first["cliente_clean"] or ""),
            "tasa_igv_pct": round(tasa * 100.0, 1),
            "total_lineas": len(items_det),
            "cantidad_total": round(tot_cant, 2),
            "valor_venta_usd": round(tot_vv, 2),
            "igv_usd": round(tot_igv, 2),
            "total_con_igv_usd": round(tot_con_igv, 2),
        },
        "items": items_det,
    }


DIAS_SEMANA_CORTO_ES = ["lun", "mar", "mie", "jue", "vie", "sab", "dom"]
DIAS_SEMANA_TIT_ES = ["Lun", "Mar", "Mie", "Jue", "Vie", "Sab", "Dom"]
DIAS_SEMANA_LARGO_ES = ["Lunes", "Martes", "Miercoles", "Jueves", "Viernes", "Sabado", "Domingo"]


def construir_evolucion_diaria_mes(
    scope: Any,
    periodo: str = "",
    canal: str = "mostrador",
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    asesor: str = "",
    reglas: int = 1,
    excluir_hoy: int = 0,
    corte_hasta: str = "",
    ver_margen: bool = True,
    ver_costos: bool = True,
) -> Dict[str, Any]:
    import calendar
    import re
    from app_embudo.core.data_loader import cargar_periodo_en_memoria

    try:
        df_base, _cot_map, cods_mostrador, cods_talleres = _obtener_base_yoy(reglas=reglas)
    except Exception:
        df_base = pd.DataFrame()
        cods_mostrador, _ = _obtener_padron_mostrador()
        cods_talleres = set()
    _, info_mostrador = _obtener_padron_mostrador()

    # Descubrir todos los meses disponibles (2025 y 2026)
    meses_set: Set[str] = set()
    if not df_base.empty:
        pares_ym = df_base[["anno", "mes"]].drop_duplicates()
        for r_ym in pares_ym.itertuples(index=False):
            if int(r_ym.anno) >= 2025 and 1 <= int(r_ym.mes) <= 12:
                meses_set.add(f"{int(r_ym.anno):04d}-{int(r_ym.mes):02d}")
    try:
        with sqlite3.connect(DB_CACHE, timeout=15) as con_m:
            for (t_name,) in con_m.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'pedidos_20%'"
            ).fetchall():
                m_t = re.match(r"^pedidos_(\d{4})_(\d{2})$", str(t_name))
                if m_t:
                    meses_set.add(f"{m_t.group(1)}-{m_t.group(2)}")
    except Exception:
        pass

    hoy_dt = datetime.now()
    hoy_iso = hoy_dt.strftime("%Y-%m-%d")
    hoy_ym = hoy_dt.strftime("%Y-%m")
    if not meses_set:
        meses_set.add(hoy_ym)

    periodos_disp = sorted(meses_set, reverse=True)
    periodos_opciones = []
    for ym_opt in periodos_disp:
        a_o, m_o = int(ym_opt[:4]), int(ym_opt[5:7])
        periodos_opciones.append({
            "value": ym_opt,
            "label": f"{MESES_LARGOS[m_o - 1]} {a_o} ({ym_opt})",
        })

    per_req = str(periodo or "").strip().replace("_", "-")
    if re.match(r"^\d{4}-\d{2}$", per_req):
        ym_sel = per_req
    else:
        ym_sel = periodos_disp[0]

    anno_t, mes_t = int(ym_sel[:4]), int(ym_sel[5:7])
    n_dias_mes = calendar.monthrange(anno_t, mes_t)[1]

    # Filtrar base oficial por canal, RBAC y filtros estructurales
    sub_all, cods_scope = _filtrar_dataframe_canal(
        df=df_base,
        cods_mostrador=cods_mostrador,
        cods_talleres=cods_talleres,
        scope=scope,
        canal=canal,
        ubi=ubi,
        zona=zona,
        estado_asesor=estado_asesor,
        asesor=asesor,
    )
    if ubi.strip():
        sub_all = sub_all[sub_all["ubi_display"].str.upper() == ubi.strip().upper()] if not sub_all.empty else sub_all
    if zona.strip():
        sub_all = sub_all[sub_all["sede_display"].str.upper() == zona.strip().upper()] if not sub_all.empty else sub_all
    if estado_asesor.strip() and not sub_all.empty:
        sub_all = sub_all[sub_all["estado_display"].str.upper() == estado_asesor.strip().upper()]
    if asesor.strip() and not sub_all.empty:
        sub_all = sub_all[sub_all["asesor_display"].str.upper() == asesor.strip().upper()]

    sub_mes_raw = sub_all[(sub_all["anno"] == anno_t) & (sub_all["mes"] == mes_t)] if not sub_all.empty else pd.DataFrame()

    # Cargar cotizaciones y pedidos diarios del mes desde particion en memoria (si existe)
    pack_mes = None
    try:
        pack_mes = cargar_periodo_en_memoria(f"{anno_t:04d}_{mes_t:02d}")
        if pack_mes and pack_mes.get("periodo") != f"{anno_t:04d}_{mes_t:02d}":
            pack_mes = None
    except Exception:
        pack_mes = None

    cot_por_dia: Dict[int, Tuple[int, float]] = {}
    ped_por_dia: Dict[int, Tuple[int, float]] = {}
    fallback_ped_df = pd.DataFrame()

    if pack_mes is not None:
        df_c_p = pack_mes.get("df_cot", pd.DataFrame())
        df_p_p = pack_mes.get("df_ped", pd.DataFrame())
        if int(reglas) == 1:
            reg_cfg = obtener_reglas_activas()
            if not df_c_p.empty:
                df_c_p, _ = aplicar_exclusion_clientes(df_c_p, reg_cfg.get("clientes", []))
                df_c_p, _ = aplicar_exclusion_productos(df_c_p, reg_cfg.get("productos", []))
            if not df_p_p.empty:
                df_p_p, _ = aplicar_exclusion_clientes(df_p_p, reg_cfg.get("clientes", []))
                df_p_p, _ = aplicar_exclusion_productos(df_p_p, reg_cfg.get("productos", []))

        def _filtrar_pack_df(df_in: pd.DataFrame, col_ase_nom: str) -> pd.DataFrame:
            if df_in is None or df_in.empty:
                return pd.DataFrame()
            d_f = df_in
            if "Cod_Asesor_Norm" in d_f.columns:
                rol_s = str(getattr(scope, "rol", "") or "").upper()
                full_s = rol_s in ("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL") or (
                    rol_s == "ALMACEN" and not getattr(scope, "ubi_scope", None)
                ) or (not getattr(scope, "cod_asesor", None) and not getattr(scope, "ubi_scope", None))
                if not full_s and hasattr(scope, "can_access_advisor"):
                    u_col = d_f["Ubi_Asesor"] if "Ubi_Asesor" in d_f.columns else pd.Series("", index=d_f.index)
                    pares_p = pd.DataFrame({"c": d_f["Cod_Asesor_Norm"].map(_norm_cod), "u": u_col}).drop_duplicates()
                    ok_c = {r.c for r in pares_p.itertuples(index=False) if scope.can_access_advisor(r.c, str(r.u or ""))}
                    d_f = d_f[d_f["Cod_Asesor_Norm"].map(_norm_cod).isin(ok_c)]
            if ubi.strip() and "Ubi_Asesor" in d_f.columns:
                d_f = d_f[d_f["Ubi_Asesor"].astype(str).str.upper() == ubi.strip().upper()]
            if zona.strip() and "Zona_Asesor" in d_f.columns:
                d_f = d_f[d_f["Zona_Asesor"].astype(str).str.upper() == zona.strip().upper()]
            if estado_asesor.strip() and "Estado_Asesor" in d_f.columns:
                d_f = d_f[d_f["Estado_Asesor"].astype(str).str.upper() == estado_asesor.strip().upper()]
            if asesor.strip() and col_ase_nom in d_f.columns:
                d_f = d_f[d_f[col_ase_nom].astype(str).str.upper() == asesor.strip().upper()]
            return d_f

        df_c_f = _filtrar_pack_df(df_c_p, "Asesor_Cotizo")
        if not df_c_f.empty and "Estado_Cotizacion" in df_c_f.columns:
            df_c_f = df_c_f[df_c_f["Estado_Cotizacion"] != "AN"]
        if not df_c_f.empty and "Dia" in df_c_f.columns:
            df_c_f = df_c_f[df_c_f["Dia"].astype(str).str.startswith(ym_sel + "-")]
            if not df_c_f.empty:
                _d_num_c = pd.to_numeric(df_c_f["Dia"].astype(str).str.slice(8, 10), errors="coerce").fillna(0).astype(int)
                g_cd = df_c_f.assign(dia_n=_d_num_c).groupby("dia_n", as_index=False).agg(
                    docs=("Nro_Cotizacion", "nunique"),
                    usd=("Monto_Cotizado_Neto_USD", "sum"),
                )
                for rc in g_cd.itertuples(index=False):
                    if 1 <= int(rc.dia_n) <= n_dias_mes:
                        cot_por_dia[int(rc.dia_n)] = (int(rc.docs or 0), float(rc.usd or 0.0))

        df_p_f = _filtrar_pack_df(df_p_p, "Asesor")
        if not df_p_f.empty and "Estado_Pedido" in df_p_f.columns:
            df_p_f = df_p_f[df_p_f["Estado_Pedido"] != "AN"]
        if not df_p_f.empty and "Dia" in df_p_f.columns:
            df_p_f = df_p_f[df_p_f["Dia"].astype(str).str.startswith(ym_sel + "-")]
            fallback_ped_df = df_p_f
            if not df_p_f.empty:
                _d_num_p = pd.to_numeric(df_p_f["Dia"].astype(str).str.slice(8, 10), errors="coerce").fillna(0).astype(int)
                g_pd = df_p_f.assign(dia_n=_d_num_p).groupby("dia_n", as_index=False).agg(
                    docs=("Nro_Pedido", "nunique"),
                    usd=("Monto_Pedido_Neto_USD", "sum"),
                )
                for rp in g_pd.itertuples(index=False):
                    if 1 <= int(rp.dia_n) <= n_dias_mes:
                        ped_por_dia[int(rp.dia_n)] = (int(rp.docs or 0), float(rp.usd or 0.0))

    # Respaldo con df_ped si velocimetro_oficial_detalle esta vacio para ese mes
    if sub_mes_raw.empty and not fallback_ped_df.empty:
        fp = fallback_ped_df.copy()
        fp["dia"] = pd.to_numeric(fp["Dia"].astype(str).str.slice(8, 10), errors="coerce").fillna(1).astype(int)
        fp["fecha"] = fp["Dia"].astype(str).str.slice(0, 10)
        fp["comprobante"] = fp["Nro_Pedido"].astype(str)
        fp["cod_norm"] = fp["Cod_Asesor_Norm"].map(_norm_cod) if "Cod_Asesor_Norm" in fp.columns else "000"
        fp["asesor_display"] = fp["Asesor"].astype(str) if "Asesor" in fp.columns else "Asesor"
        fp["sede_display"] = fp["Zona_Asesor"].astype(str) if "Zona_Asesor" in fp.columns else "Ate"
        fp["ubi_display"] = fp["Ubi_Asesor"].astype(str).str.upper() if "Ubi_Asesor" in fp.columns else "CENTRO"
        fp["ruc_clean"] = fp["Cliente_RUC"].fillna("").astype(str).str.strip() if "Cliente_RUC" in fp.columns else ""
        col_vn_fp = "Monto_Neto_Efectivo_USD" if "Monto_Neto_Efectivo_USD" in fp.columns else "Monto_Neto_Post_NC_USD"
        fp["venta_neta_usd"] = pd.to_numeric(fp.get(col_vn_fp, 0.0), errors="coerce").fillna(0.0)
        fp["venta_bruta_usd"] = pd.to_numeric(fp.get("Monto_Facturado_Pedido_USD", fp["venta_neta_usd"]), errors="coerce").fillna(0.0)
        fp["notas_credito_usd"] = pd.to_numeric(fp.get("Monto_NC_USD", 0.0), errors="coerce").fillna(0.0)
        cant_f = pd.to_numeric(fp.get("Cantidad_Facturada_Real", 0.0), errors="coerce").fillna(0.0)
        costo_u = pd.to_numeric(fp.get("Costo_Ref_Unit_USD", 0.0), errors="coerce").fillna(0.0)
        fp["costo_usd"] = (cant_f * costo_u).fillna(0.0)
        sub_mes_raw = fp

    max_dia_datos = int(sub_mes_raw["dia"].max()) if not sub_mes_raw.empty else 0
    if cot_por_dia:
        max_dia_datos = max(max_dia_datos, max(cot_por_dia.keys()))
    if ped_por_dia:
        max_dia_datos = max(max_dia_datos, max(ped_por_dia.keys()))

    corte_h_clean = str(corte_hasta or "").strip()
    es_mes_actual_reloj = (ym_sel == hoy_ym)

    if re.match(r"^\d{4}-\d{2}-\d{2}$", corte_h_clean) and corte_h_clean.startswith(ym_sel + "-"):
        dia_corte = min(n_dias_mes, max(1, int(corte_h_clean[8:10])))
        modo_corte_activo = corte_h_clean
    elif es_mes_actual_reloj:
        d_reloj = hoy_dt.day
        if int(excluir_hoy) == 1 and d_reloj > 1:
            dia_corte = d_reloj - 1
            modo_corte_activo = f"{ym_sel}-{dia_corte:02d}"
        else:
            dia_corte = min(n_dias_mes, max(d_reloj, max_dia_datos))
            modo_corte_activo = ""
    else:
        base_fin = max_dia_datos if (ym_sel > hoy_ym and max_dia_datos > 0) else n_dias_mes
        if int(excluir_hoy) == 1 and max_dia_datos > 1:
            dia_corte = max_dia_datos - 1
            modo_corte_activo = f"{ym_sel}-{dia_corte:02d}"
        else:
            dia_corte = base_fin
            modo_corte_activo = ""

    fecha_corte_iso = f"{ym_sel}-{dia_corte:02d}"
    sub_mes = sub_mes_raw[sub_mes_raw["dia"] <= dia_corte].copy() if not sub_mes_raw.empty else pd.DataFrame()

    # Mes anterior y mismo mes anio anterior para comparativo MoM / YoY al mismo dia de corte
    if mes_t == 1:
        anno_prev, mes_prev = anno_t - 1, 12
    else:
        anno_prev, mes_prev = anno_t, mes_t - 1
    n_dias_prev = calendar.monthrange(anno_prev, mes_prev)[1]
    dia_corte_prev = min(dia_corte, n_dias_prev)
    mes_ant_label = f"{MESES_CORTOS[mes_prev - 1]} {anno_prev}"

    sub_prev_all = sub_all[(sub_all["anno"] == anno_prev) & (sub_all["mes"] == mes_prev)] if not sub_all.empty else pd.DataFrame()
    venta_prev_por_dia: Dict[int, float] = {}
    if not sub_prev_all.empty:
        venta_prev_por_dia = sub_prev_all.groupby("dia")["venta_neta_usd"].sum().to_dict()
    venta_mes_ant_corte = float(sum(v for d_k, v in venta_prev_por_dia.items() if int(d_k) <= dia_corte_prev))

    sub_yoy_corte = (
        sub_all[(sub_all["anno"] == anno_t - 1) & (sub_all["mes"] == mes_t) & (sub_all["dia"] <= dia_corte)]
        if not sub_all.empty else pd.DataFrame()
    )
    venta_yoy_corte = float(sub_yoy_corte["venta_neta_usd"].sum()) if not sub_yoy_corte.empty else 0.0

    # Padron de asesores activos del alcance para Metas Diarias y Matriz Asesor x Dia
    canal_es_mostrador = str(canal or "mostrador").strip().lower() in ("1", "mostrador", "solo_asesores", "repuestos_total")
    cods_excl_cuota = {"000", "001", "030", "947"}
    asesores_meta_cfg: Dict[str, dict] = {}

    if canal_es_mostrador:
        rol_s = str(getattr(scope, "rol", "") or "").upper()
        full_s = rol_s in ("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL") or (
            rol_s == "ALMACEN" and not getattr(scope, "ubi_scope", None)
        ) or (not getattr(scope, "cod_asesor", None) and not getattr(scope, "ubi_scope", None))

        for ck, inf in info_mostrador.items():
            if ck in cods_excl_cuota:
                continue
            if not full_s and hasattr(scope, "can_access_advisor") and not scope.can_access_advisor(ck, inf["ubi"]):
                continue
            if ubi.strip() and inf["ubi"].upper() != ubi.strip().upper():
                continue
            if zona.strip() and inf["zona"].upper() != zona.strip().upper():
                continue
            if estado_asesor.strip() and inf["estado"].upper() != estado_asesor.strip().upper():
                continue
            if asesor.strip() and inf["nombre"].upper() != asesor.strip().upper():
                continue
            asesores_meta_cfg[ck] = dict(inf)

    # Cargar cuotas mensuales oficiales y metas diarias
    cuota_mes_por_ase: Dict[str, float] = {}
    meta_dia_por_ase_dia: Dict[Tuple[str, int], float] = {}
    dias_habiles_excel: Set[int] = set()

    if canal_es_mostrador and asesores_meta_cfg:
        try:
            df_md = cargar_metas_diarias()
            if df_md is not None and not df_md.empty:
                sub_md = df_md[(df_md["Mes"] == ym_sel) & (df_md["Cod_Asesor_Norm"].map(_norm_cod).isin(set(asesores_meta_cfg.keys())))].copy()
                if not sub_md.empty:
                    sub_md["cod_k"] = sub_md["Cod_Asesor_Norm"].map(_norm_cod)
                    sub_md["dia_n"] = pd.to_numeric(sub_md["Dia"].astype(str).str.slice(8, 10), errors="coerce").fillna(0).astype(int)
                    for r_m in sub_md.itertuples(index=False):
                        ck_m = str(r_m.cod_k)
                        if asesores_meta_cfg.get(ck_m, {}).get("estado") != "ACTIVO":
                            continue
                        dn_m = int(r_m.dia_n)
                        md_v = float(r_m.MetaDia or 0.0)
                        mm_v = float(r_m.MetaMes or 0.0)
                        if 1 <= dn_m <= n_dias_mes:
                            meta_dia_por_ase_dia[(ck_m, dn_m)] = md_v
                            if md_v > 0:
                                dias_habiles_excel.add(dn_m)
                        if mm_v > 0 and ck_m not in cuota_mes_por_ase:
                            cuota_mes_por_ase[ck_m] = mm_v
        except Exception:
            pass

        # Enriquecer con velocimetro_oficial / metas_asesores_periodo (ej. asesor 999 o ajustes de cuota oficial)
        try:
            with sqlite3.connect(DB_CACHE, timeout=15) as c_v:
                ex_vo = c_v.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='velocimetro_oficial'").fetchone()
                if ex_vo:
                    for id_v, cq_v in c_v.execute(
                        "SELECT id_vendedor, COALESCE(cuota_usd, 0.0) FROM velocimetro_oficial WHERE anno = ? AND mes = ?",
                        (anno_t, mes_t),
                    ).fetchall():
                        ck_v = _norm_cod(id_v)
                        if ck_v in asesores_meta_cfg and asesores_meta_cfg[ck_v].get("estado") == "ACTIVO" and float(cq_v or 0.0) > 0:
                            cuota_mes_por_ase[ck_v] = float(cq_v)
        except Exception:
            pass

        if os.path.exists(DB_CONFIG):
            try:
                with sqlite3.connect(DB_CONFIG, timeout=15) as c_cf:
                    ex_mp = c_cf.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='metas_asesores_periodo'").fetchone()
                    if ex_mp:
                        for cod_p, mv_p, est_p in c_cf.execute(
                            "SELECT cod_asesor, COALESCE(meta_venta_usd, 0.0), COALESCE(estado, 'ACTIVO') FROM metas_asesores_periodo WHERE periodo IN (?, ?)",
                            (ym_sel, ym_sel.replace("-", "_")),
                        ).fetchall():
                            ck_p = _norm_cod(cod_p)
                            if ck_p in asesores_meta_cfg and str(est_p or "ACTIVO").upper() == "ACTIVO" and float(mv_p or 0.0) > 0:
                                if cuota_mes_por_ase.get(ck_p, 0.0) <= 0:
                                    cuota_mes_por_ase[ck_p] = float(mv_p)
            except Exception:
                pass

    # Dias habiles del mes (del Excel de metas o Lunes a Sabado por calendario)
    if not dias_habiles_excel:
        for d_i in range(1, n_dias_mes + 1):
            if datetime(anno_t, mes_t, d_i).weekday() < 6:
                dias_habiles_excel.add(d_i)

    # Ajustar/escalar metas diarias por asesor para que sumen exactamente su cuota mensual oficial
    meta_dia_total_map: Dict[int, float] = {d_i: 0.0 for d_i in range(1, n_dias_mes + 1)}
    n_hab_mes = max(1, len(dias_habiles_excel))
    for ck_a, cq_tot in cuota_mes_por_ase.items():
        if cq_tot <= 0:
            continue
        suma_ase_md = sum(meta_dia_por_ase_dia.get((ck_a, d_i), 0.0) for d_i in range(1, n_dias_mes + 1))
        if suma_ase_md > 0:
            escala = cq_tot / suma_ase_md
            for d_i in range(1, n_dias_mes + 1):
                meta_dia_total_map[d_i] += meta_dia_por_ase_dia.get((ck_a, d_i), 0.0) * escala
        else:
            cuota_d_unif = cq_tot / n_hab_mes
            for d_i in dias_habiles_excel:
                meta_dia_total_map[d_i] += cuota_d_unif

    meta_mes_total_usd = round(float(sum(cuota_mes_por_ase.values())), 2)

    # Agrupar metricas de facturacion diaria en sub_mes
    fac_dia_map: Dict[int, dict] = {}
    if not sub_mes.empty:
        for d_val, grp in sub_mes.groupby("dia", sort=False):
            d_int = int(d_val)
            vb = float(grp["venta_bruta_usd"].sum())
            nc = float(grp["notas_credito_usd"].sum())
            vn = float(grp["venta_neta_usd"].sum())
            co = float(grp["costo_usd"].sum())
            comps = int(grp["comprobante"].nunique())
            rucs = int(grp.loc[grp["ruc_clean"] != "", "ruc_clean"].nunique()) if "ruc_clean" in grp.columns else 0
            fac_dia_map[d_int] = {
                "venta_bruta_usd": vb,
                "nc_usd": nc,
                "venta_neta_usd": vn,
                "costo_usd": co,
                "comprobantes": comps,
                "clientes_ruc": rucs,
            }

    dias_serie: List[dict] = []
    acum_venta = 0.0
    acum_meta = 0.0
    acum_prev = 0.0
    acum_costo = 0.0
    dias_habiles_trans = 0
    dias_habiles_rest = 0
    dias_sobre_meta = 0

    dow_acc = {
        i: {"dow_idx": i, "nombre": DIAS_SEMANA_LARGO_ES[i], "corto": DIAS_SEMANA_TIT_ES[i], "dias": 0, "venta_usd": 0.0, "meta_usd": 0.0, "pedidos": 0, "cot_docs": 0}
        for i in range(7)
    }

    for d_i in range(1, n_dias_mes + 1):
        dt_i = datetime(anno_t, mes_t, d_i)
        wd_i = dt_i.weekday()  # 0=Lun .. 6=Dom
        dow_c = DIAS_SEMANA_CORTO_ES[wd_i]
        dia_lbl = f"{dow_c}-{d_i:02d}"
        f_iso = f"{ym_sel}-{d_i:02d}"
        transcurrido = (d_i <= dia_corte)
        es_habil = (d_i in dias_habiles_excel) or (wd_i < 6)

        meta_d = round(float(meta_dia_total_map.get(d_i, 0.0)), 2)
        acum_meta += meta_d

        f_info = fac_dia_map.get(d_i, {}) if transcurrido else {}
        vb_d = round(float(f_info.get("venta_bruta_usd", 0.0)), 2)
        nc_d = round(float(f_info.get("nc_usd", 0.0)), 2)
        vn_d = round(float(f_info.get("venta_neta_usd", 0.0)), 2)
        co_d = round(float(f_info.get("costo_usd", 0.0)), 2)
        comp_d = int(f_info.get("comprobantes", 0))
        ruc_d = int(f_info.get("clientes_ruc", 0))
        cot_docs_d, cot_usd_d = cot_por_dia.get(d_i, (0, 0.0)) if transcurrido else (0, 0.0)
        ped_docs_d, ped_usd_d = ped_por_dia.get(d_i, (0, 0.0)) if transcurrido else (0, 0.0)

        v_prev_d = round(float(venta_prev_por_dia.get(d_i, 0.0)), 2) if d_i <= n_dias_prev else 0.0
        acum_prev += v_prev_d

        if transcurrido:
            acum_venta += vn_d
            acum_costo += co_d
            if meta_d > 0 or (meta_mes_total_usd <= 0 and wd_i < 6):
                dias_habiles_trans += 1
            if meta_d > 0 and vn_d >= meta_d:
                dias_sobre_meta += 1

            slot_w = dow_acc[wd_i]
            slot_w["dias"] += 1
            slot_w["venta_usd"] += vn_d
            slot_w["meta_usd"] += meta_d
            slot_w["pedidos"] += ped_docs_d
            slot_w["cot_docs"] += cot_docs_d
        else:
            if meta_d > 0 or (meta_mes_total_usd <= 0 and wd_i < 6):
                dias_habiles_rest += 1

        cumpl_d = round((vn_d / meta_d) * 100.0, 1) if (transcurrido and meta_d > 0) else None
        av_mes_d = round((acum_venta / meta_mes_total_usd) * 100.0, 1) if (transcurrido and meta_mes_total_usd > 0) else None
        mg_d = round(((vn_d - co_d) / vn_d) * 100.0, 1) if (transcurrido and vn_d > 0) else None

        item_dia = {
            "fecha": f_iso,
            "dia_num": d_i,
            "dow_idx": wd_i,
            "dow_corto": dow_c,
            "dow_largo": DIAS_SEMANA_LARGO_ES[wd_i],
            "dia_label": dia_lbl,
            "es_sabado": wd_i == 5,
            "es_domingo": wd_i == 6,
            "es_fin_semana": wd_i >= 5,
            "es_hoy": f_iso == hoy_iso,
            "transcurrido": transcurrido,
            "es_habil": bool(meta_d > 0 or wd_i < 6),
            "cot_docs": int(cot_docs_d),
            "cot_usd": round(float(cot_usd_d), 2),
            "ped_docs": int(ped_docs_d),
            "ped_usd": round(float(ped_usd_d), 2),
            "comprobantes": comp_d,
            "clientes_ruc": ruc_d,
            "venta_bruta_usd": vb_d,
            "nc_usd": nc_d,
            "venta_neta_usd": vn_d,
            "meta_dia_usd": meta_d,
            "cumpl_dia_pct": cumpl_d,
            "acum_venta_usd": round(acum_venta, 2) if transcurrido else None,
            "acum_meta_usd": round(acum_meta, 2),
            "avance_mes_pct": av_mes_d,
            "venta_mes_ant_dia_usd": v_prev_d,
            "acum_mes_ant_usd": round(acum_prev, 2),
            "var_vs_mes_ant_pct": _pct_var(vn_d, v_prev_d) if (transcurrido and v_prev_d > 0) else None,
        }
        if ver_costos:
            item_dia["costo_usd"] = co_d
            item_dia["utilidad_usd"] = round(vn_d - co_d, 2)
        if ver_margen:
            item_dia["margen_pct"] = mg_d
        dias_serie.append(item_dia)

    venta_acum_usd = round(acum_venta, 2)
    meta_esp_corte_usd = round(sum(float(x["meta_dia_usd"]) for x in dias_serie if x["transcurrido"]), 2)
    avance_meta_mes_pct = round((venta_acum_usd / meta_mes_total_usd) * 100.0, 1) if meta_mes_total_usd > 0 else 0.0
    cumpl_esp_pct = round((venta_acum_usd / meta_esp_corte_usd) * 100.0, 1) if meta_esp_corte_usd > 0 else 0.0
    brecha_esp_usd = round(venta_acum_usd - meta_esp_corte_usd, 2)
    falta_meta_mes_usd = round(max(0.0, meta_mes_total_usd - venta_acum_usd), 2)

    prom_diario_habil = round(venta_acum_usd / max(1, dias_habiles_trans), 2) if dias_habiles_trans > 0 else 0.0
    ritmo_req_diario = round(falta_meta_mes_usd / dias_habiles_rest, 2) if (dias_habiles_rest > 0 and falta_meta_mes_usd > 0) else 0.0

    if meta_mes_total_usd > 0 and meta_esp_corte_usd > 0 and meta_esp_corte_usd < meta_mes_total_usd:
        proy_cierre_usd = round(venta_acum_usd / (meta_esp_corte_usd / meta_mes_total_usd), 2)
    else:
        proy_cierre_usd = round(venta_acum_usd + (prom_diario_habil * dias_habiles_rest), 2)
    proy_cierre_pct = round((proy_cierre_usd / meta_mes_total_usd) * 100.0, 1) if meta_mes_total_usd > 0 else 0.0

    # ADN por dia de la semana (Lun..Dom)
    adn_semana = []
    for i in range(7):
        sw = dow_acc[i]
        d_cnt = int(sw["dias"])
        v_tot_w = round(float(sw["venta_usd"]), 2)
        m_tot_w = round(float(sw["meta_usd"]), 2)
        p_ven = round(v_tot_w / d_cnt, 2) if d_cnt > 0 else 0.0
        p_met = round(m_tot_w / d_cnt, 2) if d_cnt > 0 else 0.0
        adn_semana.append({
            "dow_idx": i,
            "corto": sw["corto"],
            "nombre": sw["nombre"],
            "dias_contados": d_cnt,
            "venta_total_usd": v_tot_w,
            "prom_venta_usd": p_ven,
            "prom_meta_usd": p_met,
            "cumpl_pct": round((v_tot_w / m_tot_w) * 100.0, 1) if m_tot_w > 0 else None,
            "share_mes_pct": round((v_tot_w / venta_acum_usd) * 100.0, 1) if venta_acum_usd > 0 else 0.0,
            "prom_pedidos": round(sw["pedidos"] / d_cnt, 1) if d_cnt > 0 else 0.0,
        })

    dias_trans_list = [x for x in dias_serie if x["transcurrido"]]
    dias_con_mov = [x for x in dias_trans_list if x["venta_neta_usd"] > 0]
    mejor_dia_obj = max(dias_con_mov, key=lambda x: x["venta_neta_usd"]) if dias_con_mov else None
    dias_hab_mov = [x for x in dias_trans_list if x["es_habil"] and not x["es_domingo"] and (x["venta_neta_usd"] > 0 or x["meta_dia_usd"] > 0)]
    # Excluir el dia de hoy parcial al evaluar el dia habil mas bajo si aun hay otros dias habiles
    cand_bajo = [x for x in dias_hab_mov if not x["es_hoy"]] or dias_hab_mov
    dia_bajo_obj = min(cand_bajo, key=lambda x: x["venta_neta_usd"]) if cand_bajo else None

    adn_habiles = [a for a in adn_semana if a["dow_idx"] < 6 and a["dias_contados"] > 0 and a["prom_venta_usd"] > 0]
    mejor_dow_obj = max(adn_habiles, key=lambda a: a["prom_venta_usd"]) if adn_habiles else None

    # Matriz Zonas y Asesores x Dia (1..dia_corte)
    columnas_dias = [
        {
            "dia_num": x["dia_num"],
            "dia_label": x["dia_label"],
            "fecha": x["fecha"],
            "es_sabado": x["es_sabado"],
            "es_domingo": x["es_domingo"],
            "es_hoy": x["es_hoy"],
        }
        for x in dias_trans_list
    ]

    piv_ase_dia: Dict[Tuple[str, int], float] = {}
    ase_meta_rows: Dict[str, dict] = {}
    for ck_m, inf_m in asesores_meta_cfg.items():
        if inf_m.get("estado") == "ACTIVO" or cuota_mes_por_ase.get(ck_m, 0.0) > 0:
            ase_meta_rows[ck_m] = {
                "cod_asesor": ck_m,
                "asesor": inf_m["nombre"],
                "sede": inf_m["zona"],
                "ubi": inf_m["ubi"],
                "estado": inf_m["estado"],
            }

    if not sub_mes.empty:
        g_ad = sub_mes.groupby(["cod_norm", "dia"], as_index=False).agg(
            usd=("venta_neta_usd", "sum"),
            nom=("asesor_display", "first"),
            sede=("sede_display", "first"),
            ubi=("ubi_display", "first"),
        )
        for rad in g_ad.itertuples(index=False):
            ck_r = str(rad.cod_norm)
            if ck_r in ("001", "030") and canal_es_mostrador and not asesor.strip():
                # Incluir oficinas con su etiqueta clara dentro de su zona pero sin cuota
                pass
            piv_ase_dia[(ck_r, int(rad.dia))] = round(float(rad.usd or 0.0), 2)
            if ck_r not in ase_meta_rows:
                ase_meta_rows[ck_r] = {
                    "cod_asesor": ck_r,
                    "asesor": str(rad.nom or f"Asesor {ck_r}"),
                    "sede": str(rad.sede or "Ate"),
                    "ubi": str(rad.ubi or "CENTRO").upper(),
                    "estado": info_mostrador.get(ck_r, {}).get("estado", "ACTIVO"),
                }

    zonas_orden = ["CENTRO", "NORTE", "SUR"]
    zonas_matriz = []
    tot_gen_dias = [0.0] * len(columnas_dias)
    tot_gen_usd = 0.0
    tot_gen_meta = 0.0

    dias_hab_nums_corte = [x["dia_num"] for x in dias_trans_list if x["es_habil"] and not x["es_domingo"] and not x["es_hoy"]]

    for z_key in zonas_orden:
        if ubi.strip() and ubi.strip().upper() != z_key:
            continue
        cods_z = [ck for ck, inf in ase_meta_rows.items() if str(inf.get("ubi") or "CENTRO").upper() == z_key]
        filas_ase_z = []
        z_dias = [0.0] * len(columnas_dias)
        z_tot = 0.0
        z_meta = 0.0

        for ck in cods_z:
            inf_a = ase_meta_rows[ck]
            vals_d = [round(float(piv_ase_dia.get((ck, col["dia_num"]), 0.0)), 2) for col in columnas_dias]
            t_ase = round(sum(vals_d), 2)
            m_ase = round(float(cuota_mes_por_ase.get(ck, 0.0)), 2)
            if abs(t_ase) < 0.01 and m_ase <= 0:
                continue

            for idx_d, v_d in enumerate(vals_d):
                z_dias[idx_d] += v_d
                tot_gen_dias[idx_d] += v_d
            z_tot += t_ase
            z_meta += m_ase
            tot_gen_usd += t_ase
            tot_gen_meta += m_ase

            # Mejor dia del asesor y conteo de dias habiles cerrados sin facturacion
            max_v_a = 0.0
            max_lbl_a = "-"
            for idx_d, v_d in enumerate(vals_d):
                if v_d > max_v_a:
                    max_v_a = v_d
                    max_lbl_a = columnas_dias[idx_d]["dia_label"]
            ceros_hab = sum(1 for d_n in dias_hab_nums_corte if piv_ase_dia.get((ck, d_n), 0.0) <= 0.01)

            filas_ase_z.append({
                "cod_asesor": ck,
                "asesor": inf_a["asesor"],
                "sede": inf_a["sede"],
                "ubi": z_key,
                "dias_usd": vals_d,
                "total_usd": t_ase,
                "prom_habil_usd": round(t_ase / max(1, dias_habiles_trans), 2),
                "meta_mes_usd": m_ase,
                "avance_pct": round((t_ase / m_ase) * 100.0, 1) if m_ase > 0 else None,
                "mejor_dia_label": max_lbl_a,
                "mejor_dia_usd": round(max_v_a, 2),
                "dias_sin_venta": int(ceros_hab),
            })

        filas_ase_z.sort(key=lambda r: (-r["total_usd"], -r["meta_mes_usd"], r["asesor"]))
        if filas_ase_z:
            zonas_matriz.append({
                "zona": z_key,
                "label": f"ZONA {z_key}",
                "asesores_count": len(filas_ase_z),
                "dias_usd": [round(x, 2) for x in z_dias],
                "total_usd": round(z_tot, 2),
                "prom_habil_usd": round(z_tot / max(1, dias_habiles_trans), 2),
                "meta_mes_usd": round(z_meta, 2),
                "avance_pct": round((z_tot / z_meta) * 100.0, 1) if z_meta > 0 else None,
                "asesores": filas_ase_z,
            })

    clientes_unicos_mes = int(sub_mes.loc[sub_mes["ruc_clean"] != "", "ruc_clean"].nunique()) if (not sub_mes.empty and "ruc_clean" in sub_mes.columns) else 0
    comprobantes_acum = int(sub_mes["comprobante"].nunique()) if not sub_mes.empty else 0
    cot_acum_docs = sum(x["cot_docs"] for x in dias_trans_list)
    cot_acum_usd = round(sum(x["cot_usd"] for x in dias_trans_list), 2)
    ped_acum_docs = sum(x["ped_docs"] for x in dias_trans_list)

    # Diagnostico ejecutivo automatico en espanol
    mes_titulo = f"{MESES_LARGOS[mes_t - 1]} {anno_t}"
    corte_lbl_sem = dias_serie[dia_corte - 1]["dia_label"] if 1 <= dia_corte <= len(dias_serie) else fecha_corte_iso
    frases_ia = []
    if meta_mes_total_usd > 0:
        ritmo_txt = "por encima del esperado" if brecha_esp_usd >= 0 else "por debajo del esperado"
        signo_b = "+" if brecha_esp_usd >= 0 else "-"
        frases_ia.append(
            f"Al corte {corte_lbl_sem} ({dias_habiles_trans} dias habiles) acumulas ${venta_acum_usd:,.0f} ({avance_meta_mes_pct:.1f}% de la meta mensual de ${meta_mes_total_usd:,.0f}), ubicandote {ritmo_txt} ({signo_b}${abs(brecha_esp_usd):,.0f} vs corte)."
        )
    else:
        frases_ia.append(
            f"Al corte {corte_lbl_sem} ({dias_habiles_trans} dias habiles) la facturacion neta acumulada es de ${venta_acum_usd:,.0f} con un promedio habil de ${prom_diario_habil:,.0f}/dia."
        )

    if mejor_dia_obj and mejor_dow_obj:
        frases_ia.append(
            f"Pico del mes: {mejor_dia_obj['dia_label']} con ${mejor_dia_obj['venta_neta_usd']:,.0f} ({mejor_dia_obj['comprobantes']} comprobantes). Por patron semanal, los {mejor_dow_obj['nombre']} lideran el ritmo con ${mejor_dow_obj['prom_venta_usd']:,.0f} promedio ({mejor_dow_obj['share_mes_pct']:.1f}% del mes)."
        )
    if meta_mes_total_usd > 0 and dias_habiles_rest > 0 and falta_meta_mes_usd > 0:
        frases_ia.append(
            f"Objetivo de cierre: restan {dias_habiles_rest} dias habiles; se requiere facturar ${ritmo_req_diario:,.0f}/dia habil para alcanzar el 100% de la meta (proyeccion actual: ${proy_cierre_usd:,.0f} · {proy_cierre_pct:.1f}%)."
        )
    elif meta_mes_total_usd > 0 and falta_meta_mes_usd <= 0:
        frases_ia.append("Meta mensual superada al 100% antes del cierre del periodo.")

    kpis_out: Dict[str, Any] = {
        "venta_acum_usd": venta_acum_usd,
        "meta_mes_usd": meta_mes_total_usd,
        "meta_esperada_corte_usd": meta_esp_corte_usd,
        "avance_meta_mes_pct": avance_meta_mes_pct,
        "cumpl_esperado_pct": cumpl_esp_pct,
        "brecha_esperada_usd": brecha_esp_usd,
        "falta_meta_mes_usd": falta_meta_mes_usd,
        "dias_habiles_transcurridos": dias_habiles_trans,
        "dias_habiles_restantes": dias_habiles_rest,
        "dias_habiles_totales": dias_habiles_trans + dias_habiles_rest,
        "dias_sobre_meta": dias_sobre_meta,
        "prom_diario_habil_usd": prom_diario_habil,
        "ritmo_requerido_diario_usd": ritmo_req_diario,
        "proyeccion_cierre_usd": proy_cierre_usd,
        "proyeccion_cierre_pct": proy_cierre_pct,
        "mejor_dia": {
            "dia_label": mejor_dia_obj["dia_label"],
            "fecha": mejor_dia_obj["fecha"],
            "venta_usd": mejor_dia_obj["venta_neta_usd"],
            "comprobantes": mejor_dia_obj["comprobantes"],
            "clientes_ruc": mejor_dia_obj["clientes_ruc"],
        } if mejor_dia_obj else None,
        "dia_bajo_habil": {
            "dia_label": dia_bajo_obj["dia_label"],
            "fecha": dia_bajo_obj["fecha"],
            "venta_usd": dia_bajo_obj["venta_neta_usd"],
        } if dia_bajo_obj else None,
        "mejor_dow": {
            "nombre": mejor_dow_obj["nombre"],
            "corto": mejor_dow_obj["corto"],
            "prom_usd": mejor_dow_obj["prom_venta_usd"],
            "share_pct": mejor_dow_obj["share_mes_pct"],
        } if mejor_dow_obj else None,
        "mes_ant_label": mes_ant_label,
        "venta_mes_ant_corte_usd": round(venta_mes_ant_corte, 2),
        "var_mom_corte_pct": _pct_var(venta_acum_usd, venta_mes_ant_corte),
        "venta_yoy_corte_usd": round(venta_yoy_corte, 2),
        "var_yoy_corte_pct": _pct_var(venta_acum_usd, venta_yoy_corte),
        "cot_acum_docs": cot_acum_docs,
        "cot_acum_usd": cot_acum_usd,
        "ped_acum_docs": ped_acum_docs,
        "comprobantes_acum": comprobantes_acum,
        "clientes_unicos_mes": clientes_unicos_mes,
    }
    util_acum = round(venta_acum_usd - acum_costo, 2)
    if ver_costos:
        kpis_out["costo_acum_usd"] = round(acum_costo, 2)
        kpis_out["utilidad_acum_usd"] = util_acum
    if ver_margen:
        kpis_out["margen_acum_pct"] = round((util_acum / venta_acum_usd) * 100.0, 2) if venta_acum_usd > 0 else 0.0

    return {
        "ok": True,
        "periodo": ym_sel,
        "mes_titulo": mes_titulo,
        "anno": anno_t,
        "mes": mes_t,
        "n_dias_mes": n_dias_mes,
        "dia_corte": dia_corte,
        "dia_corte_label": corte_lbl_sem,
        "fecha_corte": fecha_corte_iso,
        "corte_hasta_activo": modo_corte_activo,
        "excluir_hoy": int(excluir_hoy),
        "ver_margen": bool(ver_margen),
        "ver_costos": bool(ver_costos),
        "periodos_opciones": periodos_opciones,
        "kpis": kpis_out,
        "diagnostico_ia": frases_ia,
        "dias_serie": dias_serie,
        "adn_semana": adn_semana,
        "matriz_diaria": {
            "columnas_dias": columnas_dias,
            "zonas": zonas_matriz,
            "total_general": {
                "dias_usd": [round(x, 2) for x in tot_gen_dias],
                "total_usd": round(tot_gen_usd, 2),
                "prom_habil_usd": round(tot_gen_usd / max(1, dias_habiles_trans), 2),
                "meta_mes_usd": round(tot_gen_meta, 2),
                "avance_pct": round((tot_gen_usd / tot_gen_meta) * 100.0, 1) if tot_gen_meta > 0 else None,
            },
        },
    }
