import calendar
import inspect
import io
import os
import re
import shutil
import sqlite3
import threading
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Set, Tuple

import pandas as pd

from app_embudo.config import ASESORES_REPUESTOS, DB_CACHE, DB_CONFIG

SUPABASE_METAS_XLSX = r"C:\Users\mcardenas\Desktop\Cientifico de Datos\Carga_SQL_SUPABASE\Metas.xlsx"

# Feriados nacionales del Peru (MM-DD fijos + Semana Santa movil 2025-2028)
FERIADOS_FIJOS_PERU = {
    "01-01", "05-01", "06-07", "06-29", "07-23",
    "07-28", "07-29", "08-06", "08-30", "10-08",
    "11-01", "12-08", "12-09", "12-25",
}
SEMANA_SANTA_PERU = {
    2025: {"2025-04-17", "2025-04-18"},
    2026: {"2026-04-02", "2026-04-03"},
    2027: {"2027-03-25", "2027-03-26"},
    2028: {"2028-04-13", "2028-04-14"},
}

_OVERLAY_LOCK = threading.Lock()
_OVERLAY_CACHE: Dict[str, Any] = {"sig": None, "df": None}


def norm_cod_asesor(val: Any) -> str:
    s = str(val or "").strip().upper()
    if s.startswith("C_"):
        s = s[2:]
    if s.endswith(".0"):
        s = s[:-2]
    if not s or s in ("NONE", "NAN", "NULL"):
        return "000"
    return s.zfill(3) if s.isdigit() else s


def detectar_excel_metas_local() -> Optional[str]:
    candidatos = []
    try:
        import app_embudo.core.metas_loader as ml
        for val in ml.__dict__.values():
            if isinstance(val, str) and val.lower().endswith(".xlsx") and os.path.exists(val):
                candidatos.append(val)
        src = inspect.getsource(ml)
        for m in re.findall(r'["\']([^"\']+\.xlsx)["\']', src, flags=re.IGNORECASE):
            p = m if os.path.isabs(m) else os.path.join(os.getcwd(), m)
            if os.path.exists(p):
                candidatos.append(p)
    except Exception:
        pass

    for nombre in ("META DIARIA.xlsx", "Metas.xlsx", "META_DIARIA.xlsx", "metas_diarias.xlsx"):
        p = os.path.join(os.getcwd(), nombre)
        if os.path.exists(p):
            candidatos.append(p)

    vistos = []
    for c in candidatos:
        ap = os.path.abspath(c)
        if ap not in vistos and os.path.exists(ap):
            vistos.append(ap)
    return vistos[0] if vistos else None


def asegurar_tabla_metas_db(con: sqlite3.Connection) -> List[str]:
    con.execute("PRAGMA journal_mode=WAL;")
    con.execute("PRAGMA busy_timeout=45000;")
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS metas_asesores_periodo (
            periodo TEXT NOT NULL,
            cod_asesor TEXT NOT NULL,
            asesor TEXT,
            zona TEXT,
            ubi TEXT,
            meta_venta_usd REAL DEFAULT 0.0,
            meta_mg_pct REAL DEFAULT 38.0,
            meta_mg_usd REAL DEFAULT 0.0,
            estado TEXT DEFAULT 'ACTIVO',
            observacion TEXT DEFAULT '',
            updated_at TEXT,
            PRIMARY KEY (periodo, cod_asesor)
        )
        """
    )
    cols = [r[1] for r in con.execute("PRAGMA table_info(metas_asesores_periodo)").fetchall()]
    return cols


def leer_overrides_metas_db() -> Dict[Tuple[str, str], dict]:
    if not os.path.exists(DB_CONFIG):
        return {}
    out: Dict[Tuple[str, str], dict] = {}
    with sqlite3.connect(DB_CONFIG, timeout=20) as con:
        con.row_factory = sqlite3.Row
        ex = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='metas_asesores_periodo'").fetchone()
        if not ex:
            return {}
        cols = set(r[1] for r in con.execute("PRAGMA table_info(metas_asesores_periodo)").fetchall())
        for r in con.execute("SELECT * FROM metas_asesores_periodo"):
            rk = dict(r)
            per = str(rk.get("periodo") or "").strip().replace("_", "-")
            cod = norm_cod_asesor(rk.get("cod_asesor"))
            if len(per) != 7 or cod == "000":
                continue
            est = str(rk.get("estado") or "ACTIVO").strip().upper()
            mv = float(rk.get("meta_venta_usd") or 0.0)
            mg_pct = float(rk.get("meta_mg_pct") if "meta_mg_pct" in cols and rk.get("meta_mg_pct") is not None else 38.0)
            obs_col = "observacion" if "observacion" in cols else ("obs" if "obs" in cols else "")
            out[(per, cod)] = {
                "periodo": per,
                "cod_asesor": cod,
                "asesor": str(rk.get("asesor") or "").strip(),
                "zona": str(rk.get("zona") or "").strip(),
                "ubi": str(rk.get("ubi") or "CENTRO").strip().upper(),
                "meta_venta_usd": round(mv, 2),
                "meta_mg_pct": round(mg_pct, 2),
                "estado": est,
                "observacion": str(rk.get(obs_col) or "") if obs_col else "",
            }
    return out


def _es_feriado_peru(d: date) -> bool:
    s_full = d.strftime("%Y-%m-%d")
    s_md = d.strftime("%m-%d")
    if s_md in FERIADOS_FIJOS_PERU:
        return True
    if s_full in SEMANA_SANTA_PERU.get(d.year, set()):
        return True
    return False


def construir_pesos_calendario_mes(anio: int, mes: int, regla_sabado: float = 0.0) -> List[Tuple[date, float]]:
    n_dias = calendar.monthrange(anio, mes)[1]
    pesos = []
    for d_num in range(1, n_dias + 1):
        dt = date(anio, mes, d_num)
        wd = dt.weekday()  # 0=Lun .. 5=Sab, 6=Dom
        if wd == 6 or _es_feriado_peru(dt):
            p = 0.0
        elif wd == 5:
            p = float(regla_sabado)
        else:
            p = 1.0
        pesos.append((dt, p))
    if sum(p for _, p in pesos) <= 0:
        pesos = [(dt, 1.0 if dt.weekday() < 5 else 0.0) for dt, _ in pesos]
    return pesos


def _inferir_peso_sabado_desde_df(df_base: pd.DataFrame) -> float:
    if df_base is None or df_base.empty:
        return 0.0
    col_dia = "Dia" if "Dia" in df_base.columns else ("Fecha" if "Fecha" in df_base.columns else None)
    if not col_dia:
        return 0.0
    sub = df_base.tail(4000).copy()
    dts = pd.to_datetime(sub[col_dia], errors="coerce")
    if "PesoDia" in sub.columns:
        sabs = pd.to_numeric(sub.loc[dts.dt.weekday == 5, "PesoDia"], errors="coerce").dropna()
        if not sabs.empty:
            med = float(sabs.median())
            if med >= 0.85:
                return 1.0
            if med >= 0.35:
                return 0.5
            return 0.0
    if "MetaDia" in sub.columns and "MetaMes" in sub.columns:
        act = sub[pd.to_numeric(sub["MetaMes"], errors="coerce").fillna(0) > 0]
        dts_a = pd.to_datetime(act[col_dia], errors="coerce")
        md_lv = pd.to_numeric(act.loc[dts_a.dt.weekday < 5, "MetaDia"], errors="coerce").median()
        md_sa = pd.to_numeric(act.loc[dts_a.dt.weekday == 5, "MetaDia"], errors="coerce").median()
        if md_lv and md_lv > 0 and pd.notna(md_sa):
            ratio = float(md_sa / md_lv)
            if ratio >= 0.85:
                return 1.0
            if ratio >= 0.35:
                return 0.5
    return 0.0


def _cargar_df_metas_raw_sin_overlay() -> pd.DataFrame:
    try:
        import app_embudo.core.metas_loader as ml
        fn_raw = getattr(ml, "_orig_cargar_metas_diarias", None) or getattr(ml, "cargar_metas_diarias", None)
        if fn_raw:
            df = fn_raw()
            return df.copy() if df is not None else pd.DataFrame()
    except Exception:
        pass
    return pd.DataFrame()


def enriquecer_df_metas_diarias_con_db(df_base: Optional[pd.DataFrame]) -> pd.DataFrame:
    """Superpone metas_asesores_periodo sobre el DataFrame diario y sintetiza meses futuros (ej. 2027)."""
    base = df_base if df_base is not None else pd.DataFrame()
    mtime_cfg = round(os.path.getmtime(DB_CONFIG), 3) if os.path.exists(DB_CONFIG) else 0.0
    sig = (len(base), mtime_cfg)

    with _OVERLAY_LOCK:
        if _OVERLAY_CACHE["sig"] == sig and _OVERLAY_CACHE["df"] is not None:
            return _OVERLAY_CACHE["df"].copy()

        overrides = leer_overrides_metas_db()
        if not overrides:
            _OVERLAY_CACHE["sig"] = sig
            _OVERLAY_CACHE["df"] = base
            return base.copy()

        df = base.copy()
        peso_sab = _inferir_peso_sabado_desde_df(df)

        # Identificar columnas clave del DataFrame de metas_loader
        cols = list(df.columns) if not df.empty else [
            "Fecha", "Periodo", "COD", "Cod_Asesor_Norm", "Asesor",
            "Anio", "Mes", "Dia", "MetaMes", "PesoDia", "DiasLaboralesMes", "MetaDia",
        ]
        tiene_cod_norm = "Cod_Asesor_Norm" in cols
        tiene_mes = "Mes" in cols
        tiene_dia = "Dia" in cols
        tiene_fecha = "Fecha" in cols

        if not df.empty:
            if not tiene_cod_norm and "COD" in df.columns:
                df["Cod_Asesor_Norm"] = df["COD"].map(norm_cod_asesor)
            else:
                df["Cod_Asesor_Norm"] = df["Cod_Asesor_Norm"].map(norm_cod_asesor)

            if not tiene_mes and tiene_fecha:
                df["Mes"] = pd.to_datetime(df["Fecha"], errors="coerce").dt.strftime("%Y-%m")
            else:
                df["Mes"] = df["Mes"].astype(str).str.slice(0, 7).str.replace("_", "-")

        # Plantillas de pesos diarios existentes por Mes ('YYYY-MM') para respetar feriados/sabados exactos
        plantilla_mes: Dict[str, List[Tuple[Any, float]]] = {}
        if not df.empty and "MetaDia" in df.columns:
            col_d_ref = "Dia" if "Dia" in df.columns else ("Fecha" if "Fecha" in df.columns else None)
            if col_d_ref:
                df_pos = df[pd.to_numeric(df["MetaMes"], errors="coerce").fillna(0) > 0]
                for per_m, grp_m in df_pos.groupby("Mes"):
                    cod_ej = grp_m["Cod_Asesor_Norm"].iloc[0]
                    sub_ej = grp_m[grp_m["Cod_Asesor_Norm"] == cod_ej].sort_values(col_d_ref)
                    if "PesoDia" in sub_ej.columns:
                        ps = pd.to_numeric(sub_ej["PesoDia"], errors="coerce").fillna(0.0).tolist()
                    else:
                        mds = pd.to_numeric(sub_ej["MetaDia"], errors="coerce").fillna(0.0).tolist()
                        mx = max(mds) if mds and max(mds) > 0 else 1.0
                        ps = [round(v / mx, 4) for v in mds]
                    plantilla_mes[str(per_m)] = list(zip(sub_ej[col_d_ref].tolist(), ps))

        nuevas_filas = []
        pares_existentes = set()
        if not df.empty:
            pares_existentes = set(zip(df["Mes"].astype(str), df["Cod_Asesor_Norm"].astype(str)))

        for (per, cod), ov in overrides.items():
            meta_eff = float(ov["meta_venta_usd"]) if ov["estado"] == "ACTIVO" else 0.0

            if (per, cod) in pares_existentes:
                mask = (df["Mes"] == per) & (df["Cod_Asesor_Norm"] == cod)
                df.loc[mask, "MetaMes"] = meta_eff
                if "Asesor" in df.columns and ov["asesor"]:
                    df.loc[mask, "Asesor"] = ov["asesor"]

                if meta_eff <= 0:
                    df.loc[mask, "MetaDia"] = 0.0
                else:
                    if "PesoDia" in df.columns:
                        pesos_s = pd.to_numeric(df.loc[mask, "PesoDia"], errors="coerce").fillna(0.0)
                    else:
                        pesos_s = pd.to_numeric(df.loc[mask, "MetaDia"], errors="coerce").fillna(0.0)
                    suma_p = float(pesos_s.sum())
                    if suma_p > 0:
                        df.loc[mask, "MetaDia"] = (pesos_s / suma_p * meta_eff).round(2)
                    else:
                        # Reconstruir pesos si antes tenia 0 en todos los dias
                        anio_i, mes_i = int(per[:4]), int(per[5:7])
                        cal_p = dict(
                            (dt.strftime("%Y-%m-%d"), p)
                            for dt, p in construir_pesos_calendario_mes(anio_i, mes_i, regla_sabado=peso_sab)
                        )
                        col_d = "Dia" if "Dia" in df.columns else ("Fecha" if "Fecha" in df.columns else None)
                        if col_d:
                            d_strs = pd.to_datetime(df.loc[mask, col_d], errors="coerce").dt.strftime("%Y-%m-%d")
                            p_vec = d_strs.map(lambda s: cal_p.get(str(s), 0.0))
                            tot_pv = float(p_vec.sum()) or 1.0
                            if "PesoDia" in df.columns:
                                df.loc[mask, "PesoDia"] = p_vec
                            if "DiasLaboralesMes" in df.columns:
                                df.loc[mask, "DiasLaboralesMes"] = tot_pv
                            df.loc[mask, "MetaDia"] = (p_vec / tot_pv * meta_eff).round(2)
            elif meta_eff > 0:
                # Sintetizar calendario diario completo para meses nuevos (ej. 2027 o asesor nuevo)
                try:
                    anio_i, mes_i = int(per[:4]), int(per[5:7])
                except Exception:
                    continue

                if per in plantilla_mes:
                    dias_pesos = [
                        (pd.to_datetime(d_val).date(), float(p_val))
                        for d_val, p_val in plantilla_mes[per]
                    ]
                else:
                    dias_pesos = construir_pesos_calendario_mes(anio_i, mes_i, regla_sabado=peso_sab)

                tot_lab = sum(p for _, p in dias_pesos) or 1.0
                per_int = anio_i * 100 + mes_i
                cod_c = f"C_{cod}"
                nom_ase = ov["asesor"] or ASESORES_REPUESTOS.get(cod, {}).get("nombre", f"Asesor {cod}")

                for dt_obj, p_dia in dias_pesos:
                    md_val = round(meta_eff * (p_dia / tot_lab), 2) if p_dia > 0 else 0.0
                    ts_val = pd.Timestamp(dt_obj)
                    d_str = dt_obj.strftime("%Y-%m-%d")
                    row_new = {}
                    for c_name in cols:
                        cl = c_name.lower()
                        if c_name == "Fecha":
                            row_new[c_name] = ts_val
                        elif c_name == "Dia":
                            row_new[c_name] = d_str if (df.empty or df["Dia"].dtype == object) else ts_val
                        elif c_name == "Periodo":
                            row_new[c_name] = per_int
                        elif c_name == "Anio":
                            row_new[c_name] = anio_i
                        elif c_name == "Mes":
                            row_new[c_name] = per
                        elif c_name == "COD":
                            row_new[c_name] = cod_c
                        elif c_name == "Cod_Asesor_Norm":
                            row_new[c_name] = cod
                        elif c_name == "Asesor":
                            row_new[c_name] = nom_ase
                        elif c_name == "MetaMes":
                            row_new[c_name] = meta_eff
                        elif c_name == "PesoDia":
                            row_new[c_name] = p_dia
                        elif c_name == "DiasLaboralesMes":
                            row_new[c_name] = tot_lab
                        elif c_name == "MetaDia":
                            row_new[c_name] = md_val
                        elif "llave" in cl:
                            row_new[c_name] = f"{cod_c}{per_int}"
                        elif c_name == "Zona_Asesor":
                            row_new[c_name] = ov["zona"]
                        elif c_name == "Ubi_Asesor":
                            row_new[c_name] = ov["ubi"]
                        else:
                            row_new[c_name] = None
                    nuevas_filas.append(row_new)

        if nuevas_filas:
            df_add = pd.DataFrame(nuevas_filas)
            df = pd.concat([df, df_add], ignore_index=True) if not df.empty else df_add

        _OVERLAY_CACHE["sig"] = sig
        _OVERLAY_CACHE["df"] = df
        return df.copy()


def _upsert_fila_meta_sqlite(con: sqlite3.Connection, cols_tabla: List[str], item: dict):
    per = str(item["periodo"]).strip().replace("_", "-")
    cod = norm_cod_asesor(item["cod_asesor"])
    mv = round(float(item.get("meta_venta_usd") or 0.0), 2)
    mg_pct = round(float(item.get("meta_mg_pct") if item.get("meta_mg_pct") is not None else 38.0), 2)
    mg_usd = round(mv * (mg_pct / 100.0), 2)
    est = str(item.get("estado") or ("ACTIVO" if mv > 0 else "INACTIVO")).strip().upper()
    ahora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Limpiar posibles duplicados sin zfill o con guion bajo
    con.execute(
        """
        DELETE FROM metas_asesores_periodo
        WHERE REPLACE(TRIM(periodo), '_', '-') = ?
          AND (
            TRIM(CAST(cod_asesor AS TEXT)) = ?
            OR TRIM(REPLACE(UPPER(CAST(cod_asesor AS TEXT)), 'C_', '')) = ?
            OR (CAST(cod_asesor AS TEXT) GLOB '[0-9]*' AND PRINTF('%03d', CAST(cod_asesor AS INTEGER)) = ?)
          )
        """,
        (per, cod, cod.lstrip("0") or "0", cod),
    )

    valores_posibles = {
        "periodo": per,
        "cod_asesor": cod,
        "asesor": str(item.get("asesor") or f"Asesor {cod}").strip(),
        "zona": str(item.get("zona") or "Ate").strip(),
        "ubi": str(item.get("ubi") or "CENTRO").strip().upper(),
        "meta_venta_usd": mv,
        "meta_mg_pct": mg_pct,
        "meta_mg_usd": mg_usd,
        "estado": est,
        "observacion": str(item.get("observacion") or ""),
        "obs": str(item.get("observacion") or ""),
        "updated_at": ahora,
        "actualizado_en": ahora,
        "fecha_actualizacion": ahora,
    }

    cols_ins = [c for c in cols_tabla if c in valores_posibles]
    placeholders = ", ".join(["?"] * len(cols_ins))
    col_sql = ", ".join([f"[{c}]" for c in cols_ins])
    con.execute(
        f"INSERT INTO metas_asesores_periodo ({col_sql}) VALUES ({placeholders})",
        [valores_posibles[c] for c in cols_ins],
    )


def _sincronizar_cuotas_velocimetro_sqlite(cambios: List[dict]):
    if not cambios or not os.path.exists(DB_CACHE):
        return 0

    por_mes: Dict[Tuple[int, int], Dict[str, float]] = {}
    for c in cambios:
        per = str(c["periodo"]).replace("_", "-")
        a_i, m_i = int(per[:4]), int(per[5:7])
        cod = norm_cod_asesor(c["cod_asesor"])
        est = str(c.get("estado") or "ACTIVO").upper()
        cuota = float(c.get("meta_venta_usd") or 0.0) if est == "ACTIVO" else 0.0
        por_mes.setdefault((a_i, m_i), {})[cod] = round(cuota, 2)

    import time
    ultimo_err = None
    for intento in range(6):
        try:
            with sqlite3.connect(DB_CACHE, timeout=60) as con:
                con.execute("PRAGMA busy_timeout = 60000;")
                ex = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='velocimetro_oficial'").fetchone()
                if not ex:
                    return 0
                cols_vo = {r[1] for r in con.execute("PRAGMA table_info(velocimetro_oficial)").fetchall()}
                if "cuota_usd" not in cols_vo:
                    return 0

                tiene_alcance = "alcance_pct" in cols_vo
                updates_alc = []
                updates_simple = []

                for (a_i, m_i), mapa_c in por_mes.items():
                    rows_v = con.execute(
                        "SELECT id_vendedor, COALESCE(venta_neta_usd, 0.0), COALESCE(cuota_usd, -1.0) FROM velocimetro_oficial WHERE anno = ? AND mes = ?",
                        (a_i, m_i),
                    ).fetchall()
                    for raw_id, v_neta, cuota_act in rows_v:
                        cn = norm_cod_asesor(raw_id)
                        if cn in mapa_c:
                            nueva_c = mapa_c[cn]
                            if abs(float(cuota_act) - nueva_c) > 0.005:
                                if tiene_alcance:
                                    alc = round((float(v_neta) / nueva_c) * 100.0, 2) if nueva_c > 0 else 0.0
                                    updates_alc.append((nueva_c, alc, a_i, m_i, raw_id))
                                else:
                                    updates_simple.append((nueva_c, a_i, m_i, raw_id))

                if updates_alc:
                    con.executemany(
                        "UPDATE velocimetro_oficial SET cuota_usd = ?, alcance_pct = ? WHERE anno = ? AND mes = ? AND id_vendedor = ?",
                        updates_alc,
                    )
                if updates_simple:
                    con.executemany(
                        "UPDATE velocimetro_oficial SET cuota_usd = ? WHERE anno = ? AND mes = ? AND id_vendedor = ?",
                        updates_simple,
                    )
                con.commit()
                return len(updates_alc) + len(updates_simple)
        except sqlite3.OperationalError as exc:
            ultimo_err = exc
            if "locked" in str(exc).lower() and intento < 5:
                time.sleep(2.0 * (intento + 1))
                continue
            break
    print(f"[METAS_ADMIN] Aviso lock temporal en cache_embudo_spring.db: {ultimo_err}")
    return 0


def invalidar_caches_sistema(detalle: str = "Actualizacion de metas"):
    with _OVERLAY_LOCK:
        _OVERLAY_CACHE["sig"] = None
        _OVERLAY_CACHE["df"] = None
    try:
        from app_embudo.core.response_cache import clear_resp_cache
        clear_resp_cache()
    except Exception:
        pass
    try:
        from app_embudo.core.data_loader import limpiar_cache_ram
        limpiar_cache_ram(solo_vistas=True)
    except Exception:
        pass
    try:
        from app_embudo.core.sync_tracker import finish_sync_run, start_sync_run
        rid, rt0 = start_sync_run("manual_sync", "METAS_ADMIN", trigger_source="gestor_metas")
        finish_sync_run(rid, rt0, status="SUCCESS", details=detalle[:180], bump_version=True, job_type="manual_sync")
    except Exception:
        pass


def obtener_matriz_metas_anual(anio: int = 2026) -> dict:
    anio_req = int(anio or 2026)
    df_raw = _cargar_df_metas_raw_sin_overlay()
    overrides = leer_overrides_metas_db()

    # 1. Metas base en Excel para ese anio y para 2026 (referencia)
    excel_map: Dict[Tuple[int, str, int], float] = {}
    excel_names: Dict[str, str] = {}
    if not df_raw.empty:
        col_cod = "Cod_Asesor_Norm" if "Cod_Asesor_Norm" in df_raw.columns else ("COD" if "COD" in df_raw.columns else None)
        col_mes = "Mes" if "Mes" in df_raw.columns else None
        if col_cod and col_mes and "MetaMes" in df_raw.columns:
            tmp = df_raw.copy()
            tmp["_cn"] = tmp[col_cod].map(norm_cod_asesor)
            tmp["_per"] = tmp[col_mes].astype(str).str.slice(0, 7).str.replace("_", "-")
            tmp["_mm"] = pd.to_numeric(tmp["MetaMes"], errors="coerce").fillna(0.0)
            for (per_s, cn_s), val_m in tmp.groupby(["_per", "_cn"])["_mm"].max().items():
                if len(str(per_s)) == 7 and str(per_s)[:4].isdigit() and str(per_s)[5:7].isdigit():
                    excel_map[(int(per_s[:4]), str(cn_s), int(per_s[5:7]))] = round(float(val_m), 2)
            if "Asesor" in tmp.columns:
                for cn_s, nom_s in tmp.groupby("_cn")["Asesor"].last().items():
                    if nom_s:
                        excel_names[str(cn_s)] = str(nom_s).strip()

    # 2. Ventas reales 2025 y 2026 desde velocimetro_oficial_detalle (con reglas activas) para referencia
    ventas_ref: Dict[Tuple[int, str, int], float] = {}
    if os.path.exists(DB_CACHE):
        with sqlite3.connect(DB_CACHE, timeout=20) as con:
            df_v = pd.read_sql_query(
                """
                SELECT anno, mes, id_vendedor,
                       cliente_nombre AS Cliente_Nombre, cliente_ruc AS Cliente_RUC,
                       codigo_repuesto AS Codigo_Repuesto, descripcion_repuesto AS Descripcion_Repuesto,
                       COALESCE(venta_neta_usd, 0.0) AS venta_neta_usd
                FROM velocimetro_oficial_detalle
                WHERE anno IN (2025, 2026)
                """,
                con,
            )
        if not df_v.empty:
            try:
                from app_embudo.core.business_rules import (
                    aplicar_exclusion_clientes,
                    aplicar_exclusion_productos,
                    obtener_reglas_activas,
                )
                reg = obtener_reglas_activas()
                rc = aplicar_exclusion_clientes(df_v, reg.get("clientes", []))
                df_v = rc[0] if isinstance(rc, tuple) else rc
                rp = aplicar_exclusion_productos(df_v, reg.get("productos", []))
                df_v = rp[0] if isinstance(rp, tuple) else rp
            except Exception:
                pass
            df_v["_cn"] = df_v["id_vendedor"].map(norm_cod_asesor)
            for (a_v, c_v, m_v), s_v in df_v.groupby(["anno", "_cn", "mes"])["venta_neta_usd"].sum().items():
                ventas_ref[(int(a_v), str(c_v), int(m_v))] = round(float(s_v or 0.0), 2)

    # 3. Universo de asesores de Mostrador
    catalogo_ase: Dict[str, dict] = {}
    for k_raw, inf in ASESORES_REPUESTOS.items():
        ck = norm_cod_asesor(k_raw)
        if ck in ("000", "001", "030") and "OFICINA" in str(inf.get("nombre", "")).upper():
            continue
        catalogo_ase[ck] = {
            "cod_asesor": ck,
            "asesor": str(inf.get("nombre") or f"Asesor {ck}").strip(),
            "zona": str(inf.get("zona") or "Ate").strip(),
            "ubi": str(inf.get("ubi") or "CENTRO").strip().upper(),
            "estado": str(inf.get("estado") or "ACTIVO").strip().upper(),
            "meta_mg_pct": 38.0,
        }

    # Incorporar asesores creados o actualizados en metas_asesores_periodo
    for (per_k, ck), ov in sorted(overrides.items()):
        if ck in ("000", "001", "030"):
            continue
        base_i = catalogo_ase.get(ck, {
            "cod_asesor": ck,
            "asesor": ov["asesor"] or excel_names.get(ck, f"Asesor {ck}"),
            "zona": ov["zona"] or "Ate",
            "ubi": ov["ubi"] or "CENTRO",
            "estado": ov["estado"] or "ACTIVO",
            "meta_mg_pct": ov["meta_mg_pct"] or 38.0,
        })
        if per_k.startswith(f"{anio_req}-"):
            if ov["asesor"]:
                base_i["asesor"] = ov["asesor"]
            if ov["zona"]:
                base_i["zona"] = ov["zona"]
            if ov["ubi"]:
                base_i["ubi"] = ov["ubi"]
            base_i["estado"] = ov["estado"]
            base_i["meta_mg_pct"] = ov["meta_mg_pct"]
        catalogo_ase[ck] = base_i

    orden_ubi = {"CENTRO": 1, "NORTE": 2, "SUR": 3}
    filas = []
    tot_meses = [0.0] * 12

    for ck, inf in catalogo_ase.items():
        meses_vals = []
        fuentes_mes = []
        for m in range(1, 13):
            per_m = f"{anio_req}-{m:02d}"
            if (per_m, ck) in overrides:
                ov_m = overrides[(per_m, ck)]
                val_m = ov_m["meta_venta_usd"] if ov_m["estado"] == "ACTIVO" else 0.0
                fte_m = "DB"
            else:
                val_m = excel_map.get((anio_req, ck, m), 0.0)
                fte_m = "EXCEL" if val_m > 0 else "VACIO"
            meses_vals.append(round(val_m, 2))
            fuentes_mes.append(fte_m)
            tot_meses[m - 1] += val_m

        # Referencia 2026 para facilitar proyeccion 2027
        metas_2026_ref = []
        for m in range(1, 13):
            p26 = f"2026-{m:02d}"
            if (p26, ck) in overrides:
                ov26 = overrides[(p26, ck)]
                v26_m = ov26["meta_venta_usd"] if ov26["estado"] == "ACTIVO" else 0.0
            else:
                v26_m = excel_map.get((2026, ck, m), 0.0)
            metas_2026_ref.append(round(v26_m, 2))

        venta_2026_tot = round(sum(ventas_ref.get((2026, ck, m), 0.0) for m in range(1, 13)), 2)
        meses_v26_act = sum(1 for m in range(1, 13) if ventas_ref.get((2026, ck, m), 0.0) > 100)
        prom_venta_2026 = round(venta_2026_tot / max(1, meses_v26_act), 2) if venta_2026_tot > 0 else 0.0
        venta_anio_req = round(sum(ventas_ref.get((anio_req, ck, m), 0.0) for m in range(1, 13)), 2)

        tot_anual_ase = round(sum(meses_vals), 2)
        meses_con_cuota = sum(1 for v in meses_vals if v > 0)

        filas.append({
            "cod_asesor": ck,
            "asesor": inf["asesor"],
            "zona": inf["zona"],
            "ubi": inf["ubi"],
            "estado": inf["estado"],
            "meta_mg_pct": round(float(inf.get("meta_mg_pct") or 38.0), 2),
            "meses": meses_vals,
            "fuentes": fuentes_mes,
            "total_anual_usd": tot_anual_ase,
            "meses_con_cuota": meses_con_cuota,
            "ultima_meta_2026_usd": metas_2026_ref[11],
            "metas_2026_ref": metas_2026_ref,
            "total_meta_2026_usd": round(sum(metas_2026_ref), 2),
            "venta_2026_usd": venta_2026_tot,
            "prom_venta_2026_usd": prom_venta_2026,
            "venta_anio_usd": venta_anio_req,
        })

    filas.sort(key=lambda r: (
        orden_ubi.get(r["ubi"], 9),
        0 if r["estado"] == "ACTIVO" else 1,
        -max(r["total_anual_usd"], r["total_meta_2026_usd"], r["venta_2026_usd"]),
        r["asesor"],
    ))

    # Anios disponibles en DB + 2025, 2026, 2027
    anios_set = {2025, 2026, 2027}
    for (per_k, _) in overrides.keys():
        if per_k[:4].isdigit():
            anios_set.add(int(per_k[:4]))

    excel_local = detectar_excel_metas_local()
    tot_anual_global = round(sum(tot_meses), 2)
    tot_meta_2026_global = round(sum(f["total_meta_2026_usd"] for f in filas), 2)
    tot_venta_2026_global = round(sum(f["venta_2026_usd"] for f in filas), 2)

    return {
        "ok": True,
        "anio": anio_req,
        "anios_disponibles": sorted(anios_set),
        "peso_sabado_detectado": _inferir_peso_sabado_desde_df(df_raw),
        "archivos_excel": {
            "local_path": excel_local or "",
            "local_existe": bool(excel_local and os.path.exists(excel_local)),
            "supabase_path": SUPABASE_METAS_XLSX,
            "supabase_existe": os.path.exists(SUPABASE_METAS_XLSX),
        },
        "kpis": {
            "meta_anual_total_usd": tot_anual_global,
            "prom_mensual_equipo_usd": round(tot_anual_global / 12.0, 2),
            "asesores_con_meta": sum(1 for f in filas if f["total_anual_usd"] > 0),
            "asesores_activos": sum(1 for f in filas if f["estado"] == "ACTIVO"),
            "total_asesores": len(filas),
            "meta_2026_referencia_usd": tot_meta_2026_global,
            "venta_2026_referencia_usd": tot_venta_2026_global,
            "totales_mes": [round(x, 2) for x in tot_meses],
        },
        "filas": filas,
    }


def guardar_matriz_metas_anual(anio: int, filas_payload: List[dict], sync_excels: bool = True, regla_sabado: Optional[float] = None) -> dict:
    anio_req = int(anio)
    cambios_db = []

    with sqlite3.connect(DB_CONFIG, timeout=30) as con:
        cols_tabla = asegurar_tabla_metas_db(con)
        for f in filas_payload:
            cod = norm_cod_asesor(f.get("cod_asesor"))
            if cod == "000":
                continue
            asesor = str(f.get("asesor") or f"Asesor {cod}").strip()
            zona = str(f.get("zona") or "Ate").strip()
            ubi = str(f.get("ubi") or "CENTRO").strip().upper()
            est_fila = str(f.get("estado") or "ACTIVO").strip().upper()
            mg_pct = float(f.get("meta_mg_pct") if f.get("meta_mg_pct") is not None else 38.0)
            meses = f.get("meses") or []

            for idx_m in range(12):
                m_num = idx_m + 1
                per_m = f"{anio_req}-{m_num:02d}"
                val_m = round(max(0.0, float(meses[idx_m] or 0.0)), 2) if idx_m < len(meses) else 0.0
                est_mes = "ACTIVO" if (est_fila == "ACTIVO" and val_m > 0) else ("INACTIVO" if val_m <= 0 and est_fila != "ACTIVO" else est_fila)
                rec = {
                    "periodo": per_m,
                    "cod_asesor": cod,
                    "asesor": asesor,
                    "zona": zona,
                    "ubi": ubi,
                    "meta_venta_usd": val_m,
                    "meta_mg_pct": mg_pct,
                    "estado": est_mes,
                    "observacion": f"Gestor Anual {anio_req}",
                }
                _upsert_fila_meta_sqlite(con, cols_tabla, rec)
                cambios_db.append(rec)
        con.commit()

    n_vel = _sincronizar_cuotas_velocimetro_sqlite(cambios_db)
    res_excel = {"archivos_actualizados": [], "avisos": []}
    if sync_excels:
        res_excel = sincronizar_archivos_excel_metas(anios_sync=[anio_req], regla_sabado=regla_sabado)

    invalidar_caches_sistema(f"Guardado masivo metas anio {anio_req} ({len(cambios_db)} celdas)")
    return {
        "ok": True,
        "anio": anio_req,
        "registros_guardados": len(cambios_db),
        "velocimetro_actualizados": n_vel,
        "excel_sync": res_excel,
    }


def actualizar_meta_puntual(
    periodo: str,
    cod_asesor: str,
    nueva_meta_usd: float,
    asesor: str = "",
    zona: str = "",
    ubi: str = "",
    meta_mg_pct: float = 38.0,
    estado: str = "ACTIVO",
    observacion: str = "",
    sync_excels: bool = True,
) -> dict:
    per = str(periodo).strip().replace("_", "-")
    anio_i = int(per[:4])
    cod = norm_cod_asesor(cod_asesor)
    inf_ref = ASESORES_REPUESTOS.get(cod, {})

    rec = {
        "periodo": per,
        "cod_asesor": cod,
        "asesor": asesor or inf_ref.get("nombre") or f"Asesor {cod}",
        "zona": zona or inf_ref.get("zona") or "Ate",
        "ubi": (ubi or inf_ref.get("ubi") or "CENTRO").upper(),
        "meta_venta_usd": round(float(nueva_meta_usd or 0.0), 2),
        "meta_mg_pct": round(float(meta_mg_pct or 38.0), 2),
        "estado": estado.strip().upper(),
        "observacion": observacion or f"Actualizacion puntual {per}",
    }

    with sqlite3.connect(DB_CONFIG, timeout=30) as con:
        cols_tabla = asegurar_tabla_metas_db(con)
        _upsert_fila_meta_sqlite(con, cols_tabla, rec)
        con.commit()

    n_vel = _sincronizar_cuotas_velocimetro_sqlite([rec])
    res_excel = {"archivos_actualizados": [], "avisos": []}
    if sync_excels:
        res_excel = sincronizar_archivos_excel_metas(anios_sync=[anio_i])

    invalidar_caches_sistema(f"Meta {cod} ({per}) -> ${rec['meta_venta_usd']:,.0f}")
    return {"ok": True, "registro": rec, "velocimetro_actualizados": n_vel, "excel_sync": res_excel}


def _construir_df_formato_supabase_anio(anio: int, regla_sabado: Optional[float] = None, df_ref_pesos: Optional[pd.DataFrame] = None) -> pd.DataFrame:
    mat = obtener_matriz_metas_anual(anio=anio)
    peso_sab = float(regla_sabado) if regla_sabado is not None else float(mat.get("peso_sabado_detectado") or 0.0)

    # Extraer pesos por fecha existentes en el Excel original para ese anio (si existen)
    pesos_existentes_mes: Dict[int, List[Tuple[date, float]]] = {}
    if df_ref_pesos is not None and not df_ref_pesos.empty and "Fecha" in df_ref_pesos.columns and "PesoDia" in df_ref_pesos.columns:
        tmp = df_ref_pesos.copy()
        tmp["_dt"] = pd.to_datetime(tmp["Fecha"], errors="coerce")
        tmp = tmp[tmp["_dt"].dt.year == int(anio)]
        if not tmp.empty and "MetaMes" in tmp.columns:
            tmp_pos = tmp[pd.to_numeric(tmp["MetaMes"], errors="coerce").fillna(0) > 0]
            for m_num, grp_m in tmp_pos.groupby(tmp_pos["_dt"].dt.month):
                c0 = grp_m["COD"].iloc[0]
                s0 = grp_m[grp_m["COD"] == c0].sort_values("_dt")
                pesos_existentes_mes[int(m_num)] = [
                    (d_val.date(), float(p_val))
                    for d_val, p_val in zip(s0["_dt"], pd.to_numeric(s0["PesoDia"], errors="coerce").fillna(0.0))
                ]

    rows_out = []
    for f in mat["filas"]:
        cod_c = f"C_{f['cod_asesor']}"
        nom_ase = f["asesor"]
        for m_idx, meta_mes in enumerate(f["meses"]):
            m_num = m_idx + 1
            mm = round(float(meta_mes or 0.0), 2)
            if mm <= 0:
                continue
            per_int = int(anio) * 100 + m_num
            cal_mes = pesos_existentes_mes.get(m_num) or construir_pesos_calendario_mes(int(anio), m_num, regla_sabado=peso_sab)
            dias_lab = round(sum(p for _, p in cal_mes), 2) or 1.0
            llave = f"{cod_c}{per_int}"
            for dt_obj, p_dia in cal_mes:
                md_val = round(mm * (p_dia / dias_lab), 2) if p_dia > 0 else 0.0
                rows_out.append({
                    "Fecha": pd.Timestamp(dt_obj),
                    "Periodo": per_int,
                    "COD": cod_c,
                    "Asesor": nom_ase,
                    "MetaMes": mm,
                    "PesoDia": p_dia,
                    "DiasLaboralesMes": dias_lab,
                    "MetaDia": md_val,
                    "LLAVE-AUXILIAR": llave,
                })

    cols_exact = ["Fecha", "Periodo", "COD", "Asesor", "MetaMes", "PesoDia", "DiasLaboralesMes", "MetaDia", "LLAVE-AUXILIAR"]
    return pd.DataFrame(rows_out, columns=cols_exact)


def sincronizar_archivos_excel_metas(anios_sync: Optional[List[int]] = None, regla_sabado: Optional[float] = None) -> dict:
    anios = sorted(set(int(a) for a in (anios_sync or [2026])))
    rutas_objetivo = []
    loc = detectar_excel_metas_local()
    if loc and os.path.exists(loc):
        rutas_objetivo.append(loc)
    if os.path.exists(SUPABASE_METAS_XLSX) and os.path.abspath(SUPABASE_METAS_XLSX) not in [os.path.abspath(x) for x in rutas_objetivo]:
        rutas_objetivo.append(SUPABASE_METAS_XLSX)

    actualizados = []
    avisos = []
    cols_req = {"Fecha", "Periodo", "COD", "Asesor", "MetaMes", "MetaDia"}

    for ruta in rutas_objetivo:
        try:
            xl = pd.ExcelFile(ruta)
            sheet0 = xl.sheet_names[0]
            df_old = xl.parse(sheet0)
            xl.close()

            if not cols_req.issubset(set(df_old.columns)):
                avisos.append(f"Esquema distinto en {os.path.basename(ruta)} (se mantiene intacto, activo via DB overlay).")
                continue

            # Respaldo automatico antes de escribir
            bak_path = ruta + ".bak_metas"
            if not os.path.exists(bak_path):
                shutil.copy2(ruta, bak_path)

            df_keep = df_old.copy()
            per_num = pd.to_numeric(df_keep["Periodo"], errors="coerce").fillna(0).astype(int)
            anios_col = (per_num // 100)
            df_keep = df_keep[~anios_col.isin(anios)].copy()

            bloques = [df_keep]
            for a_i in anios:
                df_a = _construir_df_formato_supabase_anio(a_i, regla_sabado=regla_sabado, df_ref_pesos=df_old)
                if not df_a.empty:
                    # Alinear columnas exactas del archivo original
                    for c_orig in df_old.columns:
                        if c_orig not in df_a.columns:
                            df_a[c_orig] = None
                    df_a = df_a[list(df_old.columns)]
                    bloques.append(df_a)

            df_final = pd.concat(bloques, ignore_index=True)
            df_final = df_final.sort_values(["Periodo", "COD", "Fecha"]).reset_index(drop=True)

            with pd.ExcelWriter(ruta, engine="openpyxl") as writer:
                df_final.to_excel(writer, sheet_name=sheet0, index=False)

            actualizados.append(ruta)
        except PermissionError:
            avisos.append(f"Archivo abierto en Excel ({os.path.basename(ruta)}). Cierra Excel y pulsa Sincronizar Excel.")
        except Exception as exc:
            avisos.append(f"Aviso en {os.path.basename(ruta)}: {str(exc)[:120]}")

    # Si metas_loader cachea el Excel internamente, limpiar sus atributos de cache
    try:
        import app_embudo.core.metas_loader as ml
        for k_attr, v_attr in list(ml.__dict__.items()):
            if "CACHE" in k_attr.upper() and isinstance(v_attr, dict):
                v_attr.clear()
    except Exception:
        pass

    return {"archivos_actualizados": actualizados, "avisos": avisos}


def exportar_bytes_excel_metas(anios: List[int], regla_sabado: Optional[float] = None) -> bytes:
    df_ref = None
    loc = detectar_excel_metas_local() or (SUPABASE_METAS_XLSX if os.path.exists(SUPABASE_METAS_XLSX) else None)
    if loc:
        try:
            df_ref = pd.read_excel(loc)
        except Exception:
            df_ref = None

    partes = []
    for a_i in sorted(set(int(a) for a in anios)):
        df_a = _construir_df_formato_supabase_anio(a_i, regla_sabado=regla_sabado, df_ref_pesos=df_ref)
        if not df_a.empty:
            partes.append(df_a)
    df_out = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(
        columns=["Fecha", "Periodo", "COD", "Asesor", "MetaMes", "PesoDia", "DiasLaboralesMes", "MetaDia", "LLAVE-AUXILIAR"]
    )
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        df_out.to_excel(writer, sheet_name="Hoja1", index=False)
    return buf.getvalue()
