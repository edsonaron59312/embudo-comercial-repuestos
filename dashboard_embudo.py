import gzip
import hmac
import os
import re
import socket
import sqlite3
import subprocess
import sys
import threading
from datetime import datetime

from dotenv import load_dotenv
load_dotenv()

import numpy as np
import pandas as pd
from flask import Flask, Response, jsonify, render_template_string, request

DB_CACHE = "cache_embudo_spring.db"
SYNC_SCRIPT = "sync_incremental_embudo.py"
DIAS_VIGENCIA_COT = 15

DASH_USER = os.getenv("DASH_USER", "").strip()
DASH_PWD = os.getenv("DASH_PWD", "").strip()

DATA_CACHE = {}
CACHE_LOCK = threading.Lock()
SYNC_LOCK = threading.Lock()

# Maestro oficial de asesores comerciales de repuestos (clave: codigo 3 digitos)
ASESORES_REPUESTOS = {
    "575": {"nombre": "Luis Quispe", "c_vendedor": "C_575", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO", "ingreso": "", "salida": ""},
    "895": {"nombre": "Carlos Saguanay Cruz", "c_vendedor": "C_895", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO", "ingreso": "", "salida": ""},
    "869": {"nombre": "Nuria Azpilcueta Martinez", "c_vendedor": "C_869", "zona": "Ate", "ubi": "CENTRO", "estado": "INACTIVO", "ingreso": "", "salida": ""},
    "576": {"nombre": "Deybi Lopez", "c_vendedor": "C_576", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO", "ingreso": "", "salida": ""},
    "069": {"nombre": "Felipe Valladares", "c_vendedor": "C_069", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO", "ingreso": "", "salida": ""},
    "449": {"nombre": "Sergio Trillo", "c_vendedor": "C_449", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO", "ingreso": "", "salida": ""},
    "288": {"nombre": "Manuel Mendez", "c_vendedor": "C_288", "zona": "Trujillo", "ubi": "NORTE", "estado": "INACTIVO", "ingreso": "", "salida": "1/07/2026"},
    "896": {"nombre": "Sergio Cervantes Nunez", "c_vendedor": "C_896", "zona": "Arequipa", "ubi": "SUR", "estado": "ACTIVO", "ingreso": "1/01/2025", "salida": ""},
    "010": {"nombre": "Carlos Malpartida", "c_vendedor": "C_010", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO", "ingreso": "", "salida": ""},
    "361": {"nombre": "Gladys Sanchez", "c_vendedor": "C_361", "zona": "Trujillo", "ubi": "NORTE", "estado": "ACTIVO", "ingreso": "", "salida": ""},
    "021": {"nombre": "Javier Solis", "c_vendedor": "C_021", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO", "ingreso": "", "salida": ""},
    "877": {"nombre": "Firo Valdivia llerena", "c_vendedor": "C_877", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO", "ingreso": "", "salida": "30/06/2026"},
    "890": {"nombre": "Donny Guillen Postigo", "c_vendedor": "C_890", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO", "ingreso": "", "salida": ""},
    "042": {"nombre": "Raul Luperdi", "c_vendedor": "C_042", "zona": "Trujillo", "ubi": "NORTE", "estado": "ACTIVO", "ingreso": "", "salida": ""},
    "569": {"nombre": "Manuel Zamora", "c_vendedor": "C_569", "zona": "Chiclayo", "ubi": "NORTE", "estado": "ACTIVO", "ingreso": "", "salida": ""},
    "296": {"nombre": "William Campos Tuanama", "c_vendedor": "C_296", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO", "ingreso": "", "salida": "1/07/2026"},
    "461": {"nombre": "Eduardo Javier Valdiviezo Nima", "c_vendedor": "C_461", "zona": "Arequipa", "ubi": "SUR", "estado": "ACTIVO", "ingreso": "", "salida": ""},
    "882": {"nombre": "Gonzalo Bejarano Alvarez", "c_vendedor": "C_882", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO", "ingreso": "", "salida": "31/05/2026"},
    "401": {"nombre": "Melissa de Flor Calsina", "c_vendedor": "C_401", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO", "ingreso": "", "salida": ""},
    "163": {"nombre": "Carlos Larco Chilo", "c_vendedor": "C_163", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO", "ingreso": "", "salida": ""},
    "808": {"nombre": "Jorge Sardon Vasquez", "c_vendedor": "C_808", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO", "ingreso": "", "salida": ""},
    "419": {"nombre": "Jorge Luis Angel Aquino", "c_vendedor": "C_419", "zona": "Trujillo", "ubi": "NORTE", "estado": "INACTIVO", "ingreso": "", "salida": ""},
    "799": {"nombre": "Edgar Taboada", "c_vendedor": "C_799", "zona": "Ate", "ubi": "CENTRO", "estado": "INACTIVO", "ingreso": "", "salida": ""},
    "831": {"nombre": "Henry Bryan Payano Chavez", "c_vendedor": "C_831", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO", "ingreso": "", "salida": ""},
    "870": {"nombre": "Franz Perez Concha", "c_vendedor": "C_870", "zona": "Arequipa", "ubi": "SUR", "estado": "INACTIVO", "ingreso": "", "salida": ""},
    "001": {"nombre": "OFICINA LIMA", "c_vendedor": "C_001", "zona": "Ate", "ubi": "CENTRO", "estado": "ACTIVO", "ingreso": "", "salida": ""},
    "941": {"nombre": "Freddy Alarcon Baldeon", "c_vendedor": "C_941", "zona": "Ayacucho", "ubi": "CENTRO", "estado": "ACTIVO", "ingreso": "15/07/2026", "salida": ""},
    "942": {"nombre": "Rene Ticona Coila", "c_vendedor": "C_942", "zona": "Arequipa", "ubi": "SUR", "estado": "ACTIVO", "ingreso": "15/07/2026", "salida": ""},
    "999": {"nombre": "Nuevo", "c_vendedor": "C_999", "zona": "Trujillo", "ubi": "NORTE", "estado": "ACTIVO", "ingreso": "", "salida": ""},
    "946": {"nombre": "Astrid Garrido Arizola", "c_vendedor": "C_946", "zona": "Piura", "ubi": "NORTE", "estado": "ACTIVO", "ingreso": "12/08/2026", "salida": ""},
    "947": {"nombre": "Jose Maco Sanchez", "c_vendedor": "C_947", "zona": "Trujillo", "ubi": "NORTE", "estado": "INACTIVO", "ingreso": "1/09/2026", "salida": ""},
    "030": {"nombre": "OFICINA AREQUIPA", "c_vendedor": "C_030", "zona": "Arequipa", "ubi": "SUR", "estado": "ACTIVO", "ingreso": "", "salida": ""},
}

COTIZADORES_NOMBRES = {
    "LAQUINO": "Luis Aquino",
    "EVELASQUEZ": "Edson Velasquez",
    "JSOLIS": "Javier Solis",
    "LQUISPE": "Luis Quispe",
    "DLOPEZ": "Deybi Lopez",
    "CSAGUANAY": "Carlos Saguanay Cruz",
    "STRILLO": "Sergio Trillo",
    "GSANCHEZ": "Gladys Sanchez",
    "EVALDIVIEZ": "Eduardo Valdiviezo Nima",
    "FVALLADARE": "Felipe Valladares",
    "CMALPARTID": "Carlos Malpartida",
    "MZAMORA": "Manuel Zamora",
    "RTICONA": "Rene Ticona Coila",
    "SCERVANTES": "Sergio Cervantes Nunez",
    "AGARRIDO": "Astrid Garrido Arizola",
    "JMACO": "Jose Maco Sanchez",
    "FALARCON": "Freddy Alarcon Baldeon",
    "RLUPERDI": "Raul Luperdi",
    "WCAMPOS": "William Campos Tuanama",
}

app = Flask(__name__)


@app.before_request
def exigir_autenticacion():
    if not DASH_USER or not DASH_PWD:
        return None
    auth = request.authorization
    if (
        auth
        and hmac.compare_digest(auth.username or "", DASH_USER)
        and hmac.compare_digest(auth.password or "", DASH_PWD)
    ):
        return None
    return Response(
        "Acceso restringido. Ingresa tus credenciales.",
        401,
        {"WWW-Authenticate": 'Basic realm="Dashboard Embudo Comercial"'},
    )


@app.after_request
def comprimir_respuesta(response):
    if (
        response.status_code < 200
        or response.status_code >= 300
        or response.direct_passthrough
        or "Content-Encoding" in response.headers
        or "gzip" not in request.headers.get("Accept-Encoding", "").lower()
    ):
        return response
    data = response.get_data()
    if len(data) < 1024:
        return response
    compressed = gzip.compress(data, compresslevel=5)
    response.set_data(compressed)
    response.headers["Content-Encoding"] = "gzip"
    response.headers["Content-Length"] = str(len(compressed))
    response.headers["Vary"] = "Accept-Encoding"
    return response


def get_conn():
    if not os.path.exists(DB_CACHE):
        raise FileNotFoundError(
            f"No existe {DB_CACHE}. Ejecuta primero: python sync_incremental_embudo.py --full"
        )
    return sqlite3.connect(DB_CACHE, timeout=15)


def listar_periodos(conn):
    cur = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE 'cotizaciones_%' OR name LIKE 'pedidos_%' OR name LIKE 'facturas_%')"
    )
    periodos = set()
    for (name,) in cur.fetchall():
        m = re.match(r"^(?:cotizaciones|pedidos|facturas)_(\d{4}_\d{2})$", name)
        if m:
            periodos.add(m.group(1))
    return sorted(periodos, reverse=True)


def construir_opciones_periodo(periodos_mes):
    opciones = []
    if len(periodos_mes) > 1:
        opciones.append({
            "value": "HISTORICO",
            "label": f"Todo el Historico ({len(periodos_mes)} meses)",
        })
    anios = sorted({p.split("_")[0] for p in periodos_mes}, reverse=True)
    for anio in anios:
        meses_anio = [p for p in periodos_mes if p.startswith(f"{anio}_")]
        if len(meses_anio) > 1:
            opciones.append({
                "value": f"ANIO_{anio}",
                "label": f"Todo el Ano {anio} ({len(meses_anio)} meses)",
            })
    for p in periodos_mes:
        opciones.append({
            "value": p,
            "label": p.replace("_", "-"),
        })
    return opciones


def tabla_existe(conn, table_name):
    cur = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table_name,)
    )
    return cur.fetchone() is not None


def obtener_ultima_sync(conn, periodo):
    for tbl in ("sync_control_v4", "sync_control_v3", "sync_control_v2"):
        if tabla_existe(conn, tbl):
            if re.match(r"^\d{4}_\d{2}$", periodo):
                cur = conn.execute(
                    f"SELECT MAX(ultima_sync_sql) FROM {tbl} WHERE clave LIKE ?",
                    (f"%_{periodo}",),
                )
            elif periodo.startswith("ANIO_"):
                anio = periodo.replace("ANIO_", "")
                cur = conn.execute(
                    f"SELECT MAX(ultima_sync_sql) FROM {tbl} WHERE clave LIKE ?",
                    (f"%_{anio}_%",),
                )
            else:
                cur = conn.execute(f"SELECT MAX(ultima_sync_sql) FROM {tbl}")
            row = cur.fetchone()
            if row and row[0]:
                return row[0]
    return "Carga Historica"


def normalizar_cod_vendedor(val):
    if val is None or val is pd.NaT:
        return None
    if isinstance(val, (float, np.floating)):
        if np.isnan(val):
            return None
        return str(int(val)).zfill(3) if val.is_integer() else str(val).strip()
    if isinstance(val, (int, np.integer)):
        return str(int(val)).zfill(3)
    s = str(val).strip()
    if s == "":
        return None
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s.zfill(3) if s.isdigit() else s


def etiqueta_cotizador(login):
    if not login:
        return None
    u = str(login).strip().upper()
    if not u:
        return None
    nombre = COTIZADORES_NOMBRES.get(u)
    return f"{nombre} ({u})" if nombre else u


def nombre_cotizador_corto(login):
    if not login:
        return "SIN_USUARIO"
    u = str(login).strip().upper()
    return COTIZADORES_NOMBRES.get(u, u)


def filtrar_y_enriquecer_asesores(df, col_nombre_asesor):
    if df.empty or "Cod_Asesor" not in df.columns:
        return df.iloc[0:0].copy() if not df.empty else df
    df = df.copy()
    df["Cod_Asesor_Norm"] = df["Cod_Asesor"].apply(normalizar_cod_vendedor)
    df = df[df["Cod_Asesor_Norm"].isin(ASESORES_REPUESTOS.keys())].copy()
    if df.empty:
        return df
    df[col_nombre_asesor] = df["Cod_Asesor_Norm"].map(lambda c: ASESORES_REPUESTOS[c]["nombre"])
    df["C_Vendedor"] = df["Cod_Asesor_Norm"].map(lambda c: ASESORES_REPUESTOS[c]["c_vendedor"])
    df["Zona_Asesor"] = df["Cod_Asesor_Norm"].map(lambda c: ASESORES_REPUESTOS[c]["zona"])
    df["Ubi_Asesor"] = df["Cod_Asesor_Norm"].map(lambda c: ASESORES_REPUESTOS[c]["ubi"])
    df["Estado_Asesor"] = df["Cod_Asesor_Norm"].map(lambda c: ASESORES_REPUESTOS[c]["estado"])
    return df


def limpiar_columnas_texto(df, cols, id_cols=None):
    if df.empty:
        return df
    id_set = set(id_cols or [])
    for col in cols:
        if col not in df.columns:
            continue
        is_id = col in id_set

        def _clean(v, _is_id=is_id):
            if v is None or v is pd.NaT:
                return None
            if isinstance(v, (float, np.floating)):
                if np.isnan(v):
                    return None
                return str(int(v)) if (_is_id and v.is_integer()) else v
            if isinstance(v, (int, np.integer)):
                return str(int(v)) if _is_id else v
            if isinstance(v, str):
                s = v.strip()
                return s if s != "" else None
            return v

        df[col] = df[col].apply(_clean)
    return df


def asegurar_columnas(df, defaults):
    for col, val in defaults.items():
        if col not in df.columns:
            df[col] = val
    return df


def normalizar_esquema_facturas(df):
    if df.empty:
        return df
    renames = {}
    alias_map = {
        "Nro_Factura": ["NumeroDocumento", "NumeroDocumento_Fac", "Documento_Factura", "Nro_Doc"],
        "Fecha_Factura": ["FechaDocumento", "Fecha_Emision", "Fecha"],
        "Cod_Asesor": ["Vendedor", "Cod_Vendedor"],
        "Cantidad_Facturada": ["Cantidad", "Cant_Facturada"],
        "Monto_Facturado_Neto_USD": ["Monto_Facturado_USD", "Monto_Neto_USD", "Total_USD", "Monto_USD"],
        "Precio_Unit_USD": ["Precio_Factura_Unit_USD", "Precio_Unitario_USD"],
        "Nro_Pedido_Origen": ["Nro_Pedido_Ref", "Pedido_Ref"],
        "Nro_Cotizacion_Origen": ["Nro_Cotizacion_Ref", "Cotizacion_Ref"],
        "Estado_Factura": ["Estado", "Estado_Doc"],
        "Estatus_Factura_Embudo": ["Estatus_Embudo", "Estatus"],
    }
    for target, candidates in alias_map.items():
        if target not in df.columns:
            for cand in candidates:
                if cand in df.columns:
                    renames[cand] = target
                    break
    if renames:
        df = df.rename(columns=renames)
    return df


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


def construir_matriz_horas(df_act, key_col, label_col, sub_col=None):
    if df_act.empty:
        return []
    sub = df_act[df_act[key_col].notna()].copy()
    if sub.empty:
        return []

    agg_tot = {
        "label": (label_col, "first"),
        "total_cots": ("Nro_Cotizacion", "nunique"),
        "total_usd": ("Monto_Cotizado_Neto_USD", "sum"),
    }
    if sub_col:
        agg_tot["sub"] = (sub_col, "first")

    tot = (
        sub.groupby(key_col, as_index=False, sort=False)
        .agg(**agg_tot)
        .sort_values(["total_cots", "total_usd"], ascending=False)
    )

    sub_h = sub[(sub["Hora_Int"] >= 7) & (sub["Hora_Int"] <= 20)]
    celdas = {}
    if not sub_h.empty:
        gh = sub_h.groupby([key_col, "Hora_Int"], as_index=False, sort=False).agg(
            cots=("Nro_Cotizacion", "nunique"),
            usd=("Monto_Cotizado_Neto_USD", "sum"),
        )
        for k, h, c, u in zip(gh[key_col], gh["Hora_Int"], gh["cots"], gh["usd"]):
            d = celdas.setdefault(k, {})
            d[str(int(h))] = [int(c), round(float(u), 2)]

    out = []
    for row in tot.itertuples(index=False):
        k = getattr(row, key_col)
        out.append({
            "id": str(k),
            "label": str(row.label),
            "sub": str(getattr(row, "sub", "")) if sub_col else "",
            "total_cots": int(row.total_cots),
            "total_usd": round(float(row.total_usd), 2),
            "horas": celdas.get(k, {}),
        })
    return out


def construir_matriz_tiempo(df_act_scope, key_col, label_col, sub_col=None, modo_mes=False):
    col_eje = "Mes" if modo_mes else "Dia"
    len_esperada = 7 if modo_mes else 10
    if df_act_scope.empty or col_eje not in df_act_scope.columns:
        return {"modo": "mes" if modo_mes else "dia", "eje": [], "filas": []}
    sub = df_act_scope[df_act_scope[key_col].notna()].copy()
    if sub.empty:
        return {"modo": "mes" if modo_mes else "dia", "eje": [], "filas": []}

    eje_ord = sorted([d for d in sub[col_eje].dropna().unique().tolist() if len(d) == len_esperada])

    agg_tot = {
        "label": (label_col, "first"),
        "total_cots": ("Nro_Cotizacion", "nunique"),
        "total_usd": ("Monto_Cotizado_Neto_USD", "sum"),
    }
    if sub_col:
        agg_tot["sub"] = (sub_col, "first")

    tot = (
        sub.groupby(key_col, as_index=False, sort=False)
        .agg(**agg_tot)
        .sort_values(["total_cots", "total_usd"], ascending=False)
    )

    gd = sub.groupby([key_col, col_eje], as_index=False, sort=False).agg(
        cots=("Nro_Cotizacion", "nunique"),
        usd=("Monto_Cotizado_Neto_USD", "sum"),
    )
    celdas = {}
    for k, t_str, c, u in zip(gd[key_col], gd[col_eje], gd["cots"], gd["usd"]):
        bucket = celdas.setdefault(k, {})
        bucket[t_str] = [int(c), round(float(u), 2)]

    filas = []
    for row in tot.itertuples(index=False):
        k = getattr(row, key_col)
        filas.append({
            "id": str(k),
            "label": str(row.label),
            "sub": str(getattr(row, "sub", "")) if sub_col else "",
            "total_cots": int(row.total_cots),
            "total_usd": round(float(row.total_usd), 2),
            "celdas": celdas.get(k, {}),
        })
    return {"modo": "mes" if modo_mes else "dia", "eje": eje_ord, "filas": filas}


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

    if ordenar_por_clave:
        g_all = g_all.sort_values(key_col, ascending=True)
    else:
        g_all = g_all.sort_values(["cot_usd", "cot_docs"], ascending=False).head(top_n)

    out = []
    for r in g_all.itertuples(index=False):
        cd, pd_c, fd = int(r.cot_docs), int(r.ped_docs), int(r.fac_docs)
        cu, pu, fu = round(float(r.cot_usd), 2), round(float(r.ped_usd), 2), round(float(r.fac_usd), 2)
        out.append({
            "id": str(getattr(r, key_col)),
            "label": str(r.label),
            "cot_docs": cd,
            "ped_docs": pd_c,
            "fac_docs": fd,
            "cot_usd": cu,
            "ped_usd": pu,
            "fac_usd": fu,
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
                label_c=(label_c, "first"),
                cot_docs=("Nro_Cotizacion", "nunique"),
                cot_usd=("Monto_Cotizado_Neto_USD", "sum"),
            ).rename(columns={key_c: "id"})
            gc["id"] = gc["id"].astype(str)

    gp = pd.DataFrame(columns=["id", "label_p", "ped_docs", "fac_docs", "ped_usd", "fac_usd"])
    if not df_p.empty and key_p in df_p.columns:
        sub_p = df_p[df_p[key_p].notna()].copy()
        if not sub_p.empty:
            if label_p not in sub_p.columns:
                if key_p == "Usuario_Creador":
                    sub_p[label_p] = sub_p[key_p].apply(etiqueta_cotizador)
                else:
                    sub_p[label_p] = sub_p[key_p]
            gp = sub_p.groupby(key_p, as_index=False, sort=False).agg(
                label_p=(label_p, "first"),
                ped_docs=("Nro_Pedido", "nunique"),
                ped_usd=("Monto_Pedido_Neto_USD", "sum"),
                fac_usd=("Monto_Neto_Efectivo_USD", "sum"),
            ).rename(columns={key_p: "id"})
            gp["id"] = gp["id"].astype(str)
            fac_raw = sub_p.loc[sub_p["Tiene_Factura"] == "SI"].groupby(key_p)["Nro_Pedido"].nunique().to_dict()
            fac_map = {str(k): int(v) for k, v in fac_raw.items()}
            gp["fac_docs"] = gp["id"].map(fac_map).fillna(0).astype(int)

    if gc.empty and gp.empty:
        return []

    m = pd.merge(gc, gp, on="id", how="outer")
    m["label"] = m["label_c"].fillna(m["label_p"]).fillna(m["id"]).astype(str)
    for col_i in ("cot_docs", "ped_docs", "fac_docs"):
        m[col_i] = m[col_i].fillna(0).astype(int)
    for col_f in ("cot_usd", "ped_usd", "fac_usd"):
        m[col_f] = m[col_f].fillna(0.0)

    if ordenar_por_clave:
        m = m.sort_values("id", ascending=True)
    else:
        m = m.sort_values(["fac_usd", "ped_usd", "cot_usd"], ascending=False).head(top_n)

    out = []
    for r in m.itertuples(index=False):
        cd, pd_c, fd = int(r.cot_docs), int(r.ped_docs), int(r.fac_docs)
        cu, pu, fu = round(float(r.cot_usd), 2), round(float(r.ped_usd), 2), round(float(r.fac_usd), 2)
        out.append({
            "id": str(r.id),
            "label": str(r.label),
            "cot_docs": cd,
            "ped_docs": pd_c,
            "fac_docs": fd,
            "cot_usd": cu,
            "ped_usd": pu,
            "fac_usd": fu,
            "conv_ped_docs_pct": round(pd_c / cd * 100, 1) if cd else 0.0,
            "conv_fac_docs_pct": round(fd / cd * 100, 1) if cd else 0.0,
            "conv_ped_usd_pct": round(pu / cu * 100, 1) if cu else 0.0,
            "conv_fac_usd_pct": round(fu / cu * 100, 1) if cu else 0.0,
            "efec_ped_fac_docs_pct": round(fd / pd_c * 100, 1) if pd_c else 0.0,
            "efec_ped_fac_usd_pct": round(fu / pu * 100, 1) if pu else 0.0,
        })
    return out


def construir_reporte_estado_15d(act_c_scope, act_p_scope, df_cot_base, act_c_balas, act_p_balas, es_multimes=False, dias_vigencia=15):
    hoy = pd.Timestamp.today().normalize()
    col_t = "Mes" if es_multimes else "Dia"

    cohorte = []
    semaforo = {
        "critico_docs": 0, "critico_usd": 0.0,
        "prioritario_docs": 0, "prioritario_usd": 0.0,
        "normal_docs": 0, "normal_usd": 0.0,
        "vencidas_docs": 0, "vencidas_usd": 0.0,
    }
    por_vencer = []

    mapa_dia_cot = {}
    if not df_cot_base.empty:
        base_no_an = df_cot_base[df_cot_base["Estado_Cotizacion"] != "AN"]
        if not base_no_an.empty:
            mapa_dia_cot = base_no_an.groupby("Nro_Cotizacion", sort=False)["Dia"].first().to_dict()

    if not act_c_scope.empty:
        docs_c = act_c_scope.groupby("Nro_Cotizacion", as_index=False, sort=False).agg(
            Dia_Cot=("Dia", "first"),
            Mes_Cot=("Mes", "first"),
            Dt_Cot=("Dt_Cot", "first"),
            Dt_Ped=("Dt_Ped", "min"),
            Asesor=("Asesor_Cotizo", "first"),
            Zona=("Zona_Asesor", "first"),
            Usuario_Creador=("Usuario_Creador", "first"),
            Cotizador_Nombre=("Cotizador_Nombre", "first"),
            Cliente=("Cliente_Nombre", "first"),
            Tiene_Pedido=("Es_Ped_Int", "max"),
            Tiene_Factura=("Es_Fac_Int", "max"),
            Monto_Cot_USD=("Monto_Cotizado_Neto_USD", "sum"),
            USD_Con_Pedido=("Monto_Ped_Cot_Helper", "sum"),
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
            Cot_Creadas=("Nro_Cotizacion", "count"),
            Aprob_Mismo_Dia=("Aprob_Mismo_Dia", "sum"),
            Aprob_Posterior=("Aprob_Posterior", "sum"),
            Total_Con_Pedido=("Tiene_Pedido", "sum"),
            Total_Facturadas=("Tiene_Factura", "sum"),
            Vigentes_15d=("Vigentes_15d", "sum"),
            Vencidas_15d=("Vencidas_15d", "sum"),
            Monto_Cot_USD=("Monto_Cot_USD", "sum"),
            USD_Con_Pedido=("USD_Con_Pedido", "sum"),
            USD_Facturado_Cot=("USD_Facturado_Cot", "sum"),
            USD_Aprob_Mismo_Dia=("USD_Aprob_Mismo_Dia", "sum"),
            USD_Aprob_Posterior=("USD_Aprob_Posterior", "sum"),
            USD_Vigentes_15d=("USD_Vigentes_15d", "sum"),
            USD_Vencidas_15d=("USD_Vencidas_15d", "sum"),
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
            Dia_Ped=("Dia", "first"),
            Mes_Ped=("Mes", "first"),
            Nro_Cot_Origen=("Nro_Cotizacion_Origen", "first"),
            Tiene_Factura=("Es_Fac_Int", "max"),
            Monto_Ped_USD=("Monto_Pedido_Neto_USD", "sum"),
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
            Total_Pedidos=("Nro_Pedido", "count"),
            Ped_Cot_Mismo_Dia=("Ped_Cot_Mismo_Dia", "sum"),
            Ped_Cot_Arrastre=("Ped_Cot_Arrastre", "sum"),
            Ped_Directo=("Ped_Directo", "sum"),
            Pedidos_Facturados=("Tiene_Factura", "sum"),
            Monto_Ped_USD=("Monto_Ped_USD", "sum"),
            USD_Cot_Mismo_Dia=("USD_Cot_Mismo_Dia", "sum"),
            USD_Cot_Arrastre=("USD_Cot_Arrastre", "sum"),
            USD_Directo=("USD_Directo", "sum"),
            Monto_Neto_USD=("Monto_Neto_USD", "sum"),
        ).rename(columns={col_clave_p: "Clave_Tiempo"}).sort_values("Clave_Tiempo", ascending=False)
        gestion = clean_records(gest.round(2))

    balas_asesor = construir_balas_agrupadas(act_c_balas, "Cod_Asesor_Norm", "Asesor_Cotizo", False, 25)
    balas_usuario = construir_balas_agrupadas(act_c_balas, "Usuario_Creador", "Cotizador_Label", False, 25)
    balas_tiempo = construir_balas_agrupadas(act_c_scope, col_t, col_t, True, 35)

    balas_op_asesor = construir_balas_operativas(act_c_balas, act_p_balas, "Cod_Asesor_Norm", "Asesor_Cotizo", "Cod_Asesor_Norm", "Asesor", False, 25)
    balas_op_usuario = construir_balas_operativas(act_c_balas, act_p_balas, "Usuario_Creador", "Cotizador_Label", "Usuario_Creador", "Cotizador_Label", False, 25)
    balas_op_tiempo = construir_balas_operativas(act_c_scope, act_p_scope, col_t, col_t, col_t, col_t, True, 35)

    return {
        "fecha_corte": hoy.strftime("%Y-%m-%d"),
        "dias_vigencia": dias_vigencia,
        "modo_tiempo": "mes" if es_multimes else "dia",
        "cohorte": cohorte,
        "gestion": gestion,
        "semaforo": semaforo,
        "por_vencer": por_vencer,
        "balas_asesor": balas_asesor,
        "balas_usuario": balas_usuario,
        "balas_tiempo": balas_tiempo,
        "balas_op_asesor": balas_op_asesor,
        "balas_op_usuario": balas_op_usuario,
        "balas_op_tiempo": balas_op_tiempo,
    }


def leer_tablas_periodo_raw(conn, periodos_lista):
    dfs_cot, dfs_ped, dfs_fac, dfs_nc = [], [], [], []
    for p in periodos_lista:
        if tabla_existe(conn, f"cotizaciones_{p}"):
            d = pd.read_sql(f"SELECT * FROM cotizaciones_{p}", conn)
            if not d.empty:
                d["Periodo_Tabla"] = p
                dfs_cot.append(d)
        if tabla_existe(conn, f"pedidos_{p}"):
            d = pd.read_sql(f"SELECT * FROM pedidos_{p}", conn)
            if not d.empty:
                d["Periodo_Tabla"] = p
                dfs_ped.append(d)
        if tabla_existe(conn, f"facturas_{p}"):
            d = pd.read_sql(f"SELECT * FROM facturas_{p}", conn)
            if not d.empty:
                d["Periodo_Tabla"] = p
                dfs_fac.append(d)
        if tabla_existe(conn, f"notas_credito_{p}"):
            d = pd.read_sql(f"SELECT * FROM notas_credito_{p}", conn)
            if not d.empty:
                d["Periodo_Tabla"] = p
                dfs_nc.append(d)

    if not periodos_lista:
        for base_tbl, target_list in [
            ("cotizaciones", dfs_cot),
            ("pedidos", dfs_ped),
            ("facturas", dfs_fac),
            ("notas_credito", dfs_nc),
        ]:
            if tabla_existe(conn, base_tbl):
                d = pd.read_sql(f"SELECT * FROM {base_tbl}", conn)
                if not d.empty:
                    d["Periodo_Tabla"] = "CONSOLIDADO"
                    target_list.append(d)

    df_cot = pd.concat(dfs_cot, ignore_index=True) if dfs_cot else pd.DataFrame()
    df_ped = pd.concat(dfs_ped, ignore_index=True) if dfs_ped else pd.DataFrame()
    df_fac = pd.concat(dfs_fac, ignore_index=True) if dfs_fac else pd.DataFrame()
    df_nc = pd.concat(dfs_nc, ignore_index=True) if dfs_nc else pd.DataFrame()
    return df_cot, df_ped, df_fac, df_nc


def preprocesar_dataframes(df_cot, df_ped, df_fac, df_nc, meta_global):
    df_cot = filtrar_y_enriquecer_asesores(df_cot, "Asesor_Cotizo")
    df_ped = filtrar_y_enriquecer_asesores(df_ped, "Asesor")
    df_fac = normalizar_esquema_facturas(df_fac)
    df_fac = filtrar_y_enriquecer_asesores(df_fac, "Asesor_Fac")
    df_nc = filtrar_y_enriquecer_asesores(df_nc, "Asesor_NC")

    if not df_cot.empty:
        asegurar_columnas(
            df_cot,
            {
                "Periodo_Tabla": None, "NumeroDocumento_Cot": None, "Fecha_Vencimiento": None,
                "Situacion_Cotizacion": None, "Motivo_Rechazo": None, "Motivo_Anulacion": None,
                "Usuario_Creador": None, "Ultimo_Usuario": None, "Cliente_Cod": None,
                "Cliente_RUC": None, "Moneda": "EX", "Tipo_Cambio": 1.0,
                "Monto_Descuento_Cot_USD": 0.0, "Monto_Pedido_USD": 0.0,
                "Monto_Facturado_USD": 0.0, "Costo_Ref_Unit_USD": 0.0,
                "Horas_Cot_a_Pedido": None, "Fecha_Pedido": None,
                "Fecha_Factura": None, "Hora_Cotizacion": -1,
            },
        )
        f_str = df_cot["Fecha_Cotizacion"].astype(str)
        df_cot["Dia"] = f_str.str.slice(0, 10)
        df_cot["Mes"] = f_str.str.slice(0, 7)
        limpiar_columnas_texto(
            df_cot,
            [
                "Nro_Cotizacion", "NumeroDocumento_Cot", "Estado_Cotizacion",
                "Situacion_Cotizacion", "Motivo_Rechazo", "Motivo_Anulacion",
                "Asesor_Cotizo", "Usuario_Creador", "Ultimo_Usuario",
                "Sucursal", "Zona_Asesor", "Ubi_Asesor", "Estado_Asesor",
                "Cliente_Cod", "Cliente_Nombre", "Cliente_RUC", "Codigo_Repuesto",
                "Descripcion_Repuesto", "Marca", "Linea_Producto", "Almacen",
                "Moneda", "Tiene_Pedido", "Nro_Pedido_Ref", "Tiene_Factura",
                "Nro_Factura_Ref", "Estatus_Embudo",
            ],
            id_cols=[
                "Nro_Cotizacion", "NumeroDocumento_Cot", "Cliente_Cod",
                "Cliente_RUC", "Codigo_Repuesto", "Nro_Pedido_Ref", "Nro_Factura_Ref",
            ],
        )
        df_cot["Usuario_Creador"] = df_cot["Usuario_Creador"].apply(lambda v: v.upper() if isinstance(v, str) else None)
        df_cot["Ultimo_Usuario"] = df_cot["Ultimo_Usuario"].apply(lambda v: v.upper() if isinstance(v, str) else None)
        df_cot["Cotizador_Nombre"] = df_cot["Usuario_Creador"].apply(nombre_cotizador_corto)
        df_cot["Cotizador_Label"] = df_cot["Usuario_Creador"].apply(etiqueta_cotizador)
        df_cot["Linea_Clean"] = df_cot["Linea_Producto"].fillna("SIN LINEA")
        df_cot["Hora_Int"] = pd.to_numeric(df_cot["Hora_Cotizacion"], errors="coerce").fillna(-1).astype(int)
        df_cot["Dt_Cot"] = pd.to_datetime(df_cot["Fecha_Cotizacion"], errors="coerce")
        df_cot["Dt_Ped"] = pd.to_datetime(df_cot["Fecha_Pedido"], errors="coerce")
        df_cot["Dt_Fac"] = pd.to_datetime(df_cot["Fecha_Factura"], errors="coerce")
        df_cot["Es_Ped_Int"] = (df_cot["Tiene_Pedido"] == "SI").astype(int)
        df_cot["Es_Fac_Int"] = (df_cot["Tiene_Factura"] == "SI").astype(int)

        for num_col in [
            "Cantidad_Cotizada", "Monto_Cotizado_Neto_USD", "Monto_Descuento_Cot_USD",
            "Monto_Pedido_USD", "Monto_Facturado_USD", "Costo_Ref_Unit_USD",
        ]:
            df_cot[num_col] = pd.to_numeric(df_cot[num_col], errors="coerce").fillna(0.0)
        df_cot["Monto_Ped_Cot_Helper"] = np.where(df_cot["Tiene_Pedido"] == "SI", df_cot["Monto_Cotizado_Neto_USD"], 0.0)
        df_cot["Monto_Fact_Cot_Helper"] = np.where(df_cot["Tiene_Factura"] == "SI", df_cot["Monto_Cotizado_Neto_USD"], 0.0)

        if meta_global["tiene_stock"] and not meta_global["df_st"].empty:
            df_cot = df_cot.merge(meta_global["df_st"], on=["Codigo_Repuesto", "Almacen"], how="left")
        else:
            df_cot["Stock_Disponible"] = None

    if not df_ped.empty:
        asegurar_columnas(
            df_ped,
            {
                "Periodo_Tabla": None, "NumeroDocumento_Ped": None, "Usuario_Creador": None,
                "Ultimo_Usuario": None, "Cliente_RUC": None, "Cantidad_Facturada_Real": 0.0,
                "Cantidad_Por_Atender": 0.0, "Monto_NC_USD": 0.0,
                "Monto_Neto_Post_NC_USD": None, "Fecha_Factura": None, "Hora_Pedido": -1,
            },
        )
        fp_str = df_ped["Fecha_Pedido"].astype(str)
        df_ped["Dia"] = fp_str.str.slice(0, 10)
        df_ped["Mes"] = fp_str.str.slice(0, 7)
        limpiar_columnas_texto(
            df_ped,
            [
                "Nro_Pedido", "NumeroDocumento_Ped", "Estado_Pedido",
                "Origen_Pedido", "Nro_Cotizacion_Origen", "Asesor",
                "Usuario_Creador", "Ultimo_Usuario", "Sucursal",
                "Zona_Asesor", "Ubi_Asesor", "Estado_Asesor",
                "Cliente_Nombre", "Cliente_RUC", "Codigo_Repuesto",
                "Descripcion_Repuesto", "Marca", "Linea_Producto", "Almacen",
                "Tiene_Factura", "Nro_Factura_Ref", "Nro_NC_Ref",
                "Estatus_Pedido_Embudo",
            ],
            id_cols=[
                "Nro_Pedido", "NumeroDocumento_Ped", "Nro_Cotizacion_Origen",
                "Cliente_RUC", "Codigo_Repuesto", "Nro_Factura_Ref", "Nro_NC_Ref",
            ],
        )
        df_ped["Usuario_Creador"] = df_ped["Usuario_Creador"].apply(lambda v: v.upper() if isinstance(v, str) else None)
        df_ped["Ultimo_Usuario"] = df_ped["Ultimo_Usuario"].apply(lambda v: v.upper() if isinstance(v, str) else None)
        df_ped["Cotizador_Nombre"] = df_ped["Usuario_Creador"].apply(nombre_cotizador_corto)
        df_ped["Hora_Int"] = pd.to_numeric(df_ped["Hora_Pedido"], errors="coerce").fillna(-1).astype(int)
        df_ped["Es_Fac_Int"] = (df_ped["Tiene_Factura"] == "SI").astype(int)

        for num_col in [
            "Cantidad_Pedida", "Cantidad_Facturada_Real", "Cantidad_Por_Atender",
            "Monto_Pedido_Neto_USD", "Monto_Facturado_Pedido_USD", "Monto_NC_USD",
        ]:
            df_ped[num_col] = pd.to_numeric(df_ped[num_col], errors="coerce").fillna(0.0)
        if df_ped["Monto_Neto_Post_NC_USD"].notna().any():
            df_ped["Monto_Neto_Efectivo_USD"] = pd.to_numeric(df_ped["Monto_Neto_Post_NC_USD"], errors="coerce").fillna(0.0)
        else:
            df_ped["Monto_Neto_Efectivo_USD"] = df_ped["Monto_Facturado_Pedido_USD"]
        if meta_global["tiene_stock"] and not meta_global["df_st"].empty:
            df_ped = df_ped.merge(meta_global["df_st"], on=["Codigo_Repuesto", "Almacen"], how="left")
        else:
            df_ped["Stock_Disponible"] = None

    if not df_fac.empty:
        asegurar_columnas(
            df_fac,
            {
                "Periodo_Tabla": None, "Nro_Factura": None, "Fecha_Factura": None,
                "Estado_Factura": "FA", "Estatus_Factura_Embudo": "FACTURADO",
                "Nro_Pedido_Origen": None, "Nro_Cotizacion_Origen": None,
                "Usuario_Creador": None, "Cliente_Nombre": None, "Cliente_RUC": None,
                "Codigo_Repuesto": None, "Descripcion_Repuesto": None, "Marca": None,
                "Linea_Producto": None, "Almacen": None, "Cantidad_Facturada": 0.0,
                "Precio_Unit_USD": 0.0, "Monto_Facturado_Neto_USD": 0.0, "Monto_NC_USD": 0.0,
            },
        )
        ff_str = df_fac["Fecha_Factura"].astype(str)
        df_fac["Dia"] = ff_str.str.slice(0, 10)
        df_fac["Mes"] = ff_str.str.slice(0, 7)
        limpiar_columnas_texto(
            df_fac,
            [
                "Nro_Factura", "Estado_Factura", "Estatus_Factura_Embudo",
                "Nro_Pedido_Origen", "Nro_Cotizacion_Origen", "Asesor_Fac",
                "Usuario_Creador", "Sucursal", "Zona_Asesor", "Ubi_Asesor",
                "Estado_Asesor", "Cliente_Nombre", "Cliente_RUC",
                "Codigo_Repuesto", "Descripcion_Repuesto", "Marca",
                "Linea_Producto", "Almacen",
            ],
            id_cols=["Nro_Factura", "Nro_Pedido_Origen", "Nro_Cotizacion_Origen", "Cliente_RUC", "Codigo_Repuesto"],
        )
        df_fac["Usuario_Creador"] = df_fac["Usuario_Creador"].apply(lambda v: v.upper() if isinstance(v, str) else None)
        df_fac["Cotizador_Nombre"] = df_fac["Usuario_Creador"].apply(nombre_cotizador_corto)
        for num_col in ["Cantidad_Facturada", "Precio_Unit_USD", "Monto_Facturado_Neto_USD", "Monto_NC_USD"]:
            df_fac[num_col] = pd.to_numeric(df_fac[num_col], errors="coerce").fillna(0.0)
        df_fac["Monto_Neto_Post_NC_Fac_USD"] = df_fac["Monto_Facturado_Neto_USD"] - df_fac["Monto_NC_USD"].abs()
        if meta_global["tiene_stock"] and not meta_global["df_st"].empty:
            df_fac = df_fac.merge(meta_global["df_st"], on=["Codigo_Repuesto", "Almacen"], how="left")
        else:
            df_fac["Stock_Disponible"] = None

    if not df_nc.empty:
        asegurar_columnas(df_nc, {"Periodo_Tabla": None, "Nro_Pedido_Origen": None})
        fn_str = df_nc["Fecha_NC"].astype(str)
        df_nc["Dia"] = fn_str.str.slice(0, 10)
        df_nc["Mes"] = fn_str.str.slice(0, 7)
        limpiar_columnas_texto(
            df_nc,
            [
                "Nro_NC", "Nro_Pedido_Origen", "Asesor_NC", "Vendedor_Asignado",
                "Sucursal", "Zona_Asesor", "Ubi_Asesor", "Estado_Asesor",
                "Linea_Producto", "Cliente_Nombre", "Motivo_NC_SUNAT",
            ],
            id_cols=["Nro_NC", "Nro_Pedido_Origen"],
        )
        df_nc["Monto_NC_Neto_USD"] = pd.to_numeric(df_nc["Monto_NC_Neto_USD"], errors="coerce").fillna(0.0)

    return df_cot, df_ped, df_fac, df_nc


def _asegurar_meta_locked():
    if not os.path.exists(DB_CACHE):
        raise FileNotFoundError(
            f"No existe {DB_CACHE}. Ejecuta primero: python sync_incremental_embudo.py --full"
        )
    mtime = os.path.getmtime(DB_CACHE)
    meta_global = DATA_CACHE.get("__meta__")
    if not meta_global or meta_global["mtime"] != mtime:
        DATA_CACHE.clear()
        conn = get_conn()
        periodos_mes = listar_periodos(conn)
        opciones_periodo = construir_opciones_periodo(periodos_mes)
        tiene_stock = tabla_existe(conn, "stock_actual")
        df_st = (
            pd.read_sql("SELECT Codigo_Repuesto, Almacen, Stock_Disponible FROM stock_actual", conn)
            if tiene_stock
            else pd.DataFrame()
        )
        conn.close()
        if not df_st.empty:
            limpiar_columnas_texto(df_st, ["Codigo_Repuesto", "Almacen"], id_cols=["Codigo_Repuesto"])
        meta_global = {
            "mtime": mtime,
            "periodos_mes": periodos_mes,
            "opciones_periodo": opciones_periodo,
            "tiene_stock": tiene_stock,
            "df_st": df_st,
        }
        DATA_CACHE["__meta__"] = meta_global
    return meta_global


def _cargar_historico_locked(meta_global):
    cached_hist = DATA_CACHE.get("__HISTORICO__")
    if cached_hist is not None:
        return cached_hist
    conn = get_conn()
    df_cot_raw, df_ped_raw, df_fac_raw, df_nc_raw = leer_tablas_periodo_raw(conn, meta_global["periodos_mes"])
    ultima_sync = obtener_ultima_sync(conn, "HISTORICO")
    conn.close()

    df_cot, df_ped, df_fac, df_nc = preprocesar_dataframes(
        df_cot_raw, df_ped_raw, df_fac_raw, df_nc_raw, meta_global
    )
    hist_pack = {
        "ultima_sync": ultima_sync,
        "df_cot": df_cot,
        "df_ped": df_ped,
        "df_fac": df_fac,
        "df_nc": df_nc,
    }
    DATA_CACHE["__HISTORICO__"] = hist_pack
    return hist_pack


def obtener_historico_seguro():
    with CACHE_LOCK:
        meta_global = _asegurar_meta_locked()
        hist = _cargar_historico_locked(meta_global)
        return meta_global, hist


def construir_pack_vista(periodo_label, es_multimes, ultima_sync, meta_global, df_cot, df_ped, df_fac, df_nc):
    dias_set, meses_set, lin_set, usr_set = set(), set(), set(), set()
    for d_frame in (df_cot, df_ped, df_fac):
        if not d_frame.empty:
            if "Dia" in d_frame.columns:
                dias_set.update(d_frame["Dia"].dropna().unique().tolist())
            if "Mes" in d_frame.columns:
                meses_set.update(d_frame["Mes"].dropna().unique().tolist())
            if "Linea_Producto" in d_frame.columns:
                lin_set.update(d_frame["Linea_Producto"].dropna().unique().tolist())
            if "Usuario_Creador" in d_frame.columns:
                usr_set.update(d_frame["Usuario_Creador"].dropna().unique().tolist())

    ase_activos = {v["nombre"] for v in ASESORES_REPUESTOS.values() if v["estado"] == "ACTIVO"}
    ase_con_mov = set()
    if not df_cot.empty:
        ase_con_mov.update(df_cot["Asesor_Cotizo"].dropna().unique().tolist())
    if not df_ped.empty:
        ase_con_mov.update(df_ped["Asesor"].dropna().unique().tolist())
    if not df_fac.empty:
        ase_con_mov.update(df_fac["Asesor_Fac"].dropna().unique().tolist())

    usuarios_opts = sorted(
        [{"login": u, "label": etiqueta_cotizador(u)} for u in usr_set],
        key=lambda x: x["label"].lower(),
    )

    filtros_meta = {
        "es_multimes": es_multimes,
        "meses": sorted([m for m in meses_set if len(m) == 7], reverse=True),
        "dias": sorted([d for d in dias_set if len(d) == 10], reverse=True),
        "ubis": sorted({v["ubi"] for v in ASESORES_REPUESTOS.values()}),
        "zonas": sorted({v["zona"] for v in ASESORES_REPUESTOS.values()}),
        "lineas": sorted(lin_set),
        "asesores": sorted(ase_activos.union(ase_con_mov)),
        "usuarios": usuarios_opts,
    }

    return {
        "periodo": periodo_label,
        "es_multimes": es_multimes,
        "periodos_mes": meta_global["periodos_mes"],
        "opciones_periodo": meta_global["opciones_periodo"],
        "ultima_sync": ultima_sync,
        "tiene_stock": meta_global["tiene_stock"],
        "tiene_facturas_tbl": not df_fac.empty,
        "filtros": filtros_meta,
        "df_cot": df_cot,
        "df_ped": df_ped,
        "df_fac": df_fac,
        "df_nc": df_nc,
    }


def cargar_periodo_en_memoria(periodo_solicitado=None):
    with CACHE_LOCK:
        meta_global = _asegurar_meta_locked()
        periodos_mes = meta_global["periodos_mes"]
        valores_validos = {o["value"] for o in meta_global["opciones_periodo"]}

        if not valores_validos:
            hist = _cargar_historico_locked(meta_global)
            if hist["df_cot"].empty and hist["df_ped"].empty and hist["df_fac"].empty:
                return None
            return construir_pack_vista(
                "HISTORICO", True, hist["ultima_sync"], meta_global,
                hist["df_cot"], hist["df_ped"], hist["df_fac"], hist["df_nc"]
            )

        default_p = periodos_mes[0] if periodos_mes else "HISTORICO"
        periodo = periodo_solicitado if periodo_solicitado in valores_validos else default_p

        cached = DATA_CACHE.get(periodo)
        if cached is not None:
            return cached

        if periodo == "HISTORICO":
            hist = _cargar_historico_locked(meta_global)
            pack = construir_pack_vista(
                "HISTORICO", True, hist["ultima_sync"], meta_global,
                hist["df_cot"], hist["df_ped"], hist["df_fac"], hist["df_nc"]
            )
            DATA_CACHE[periodo] = pack
            return pack

        if periodo.startswith("ANIO_"):
            anio = periodo.replace("ANIO_", "")
            meses_anio = [p for p in periodos_mes if p.startswith(f"{anio}_")]
            conn = get_conn()
            df_cot_raw, df_ped_raw, df_fac_raw, df_nc_raw = leer_tablas_periodo_raw(conn, meses_anio)
            ultima_sync = obtener_ultima_sync(conn, periodo)
            conn.close()
            df_cot, df_ped, df_fac, df_nc = preprocesar_dataframes(
                df_cot_raw, df_ped_raw, df_fac_raw, df_nc_raw, meta_global
            )
            pack = construir_pack_vista(
                periodo, True, ultima_sync, meta_global,
                df_cot, df_ped, df_fac, df_nc
            )
            DATA_CACHE[periodo] = pack
            return pack

        conn = get_conn()
        df_cot_raw, df_ped_raw, df_fac_raw, df_nc_raw = leer_tablas_periodo_raw(conn, [periodo])
        ultima_sync = obtener_ultima_sync(conn, periodo)
        conn.close()
        df_cot, df_ped, df_fac, df_nc = preprocesar_dataframes(
            df_cot_raw, df_ped_raw, df_fac_raw, df_nc_raw, meta_global
        )
        pack = construir_pack_vista(
            periodo, False, ultima_sync, meta_global,
            df_cot, df_ped, df_fac, df_nc
        )
        DATA_CACHE[periodo] = pack
        return pack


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
    if asesor_f and col_asesor in df.columns:
        m &= df[col_asesor] == asesor_f
    if usuario_f and "Usuario_Creador" in df.columns:
        m &= df["Usuario_Creador"] == usuario_f
    return df[m]


def construir_serie_historica(ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f):
    meta_global, hist = obtener_historico_seguro()
    df_c = aplicar_filtros_estructurales(hist["df_cot"], ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor_Cotizo")
    df_p = aplicar_filtros_estructurales(hist["df_ped"], ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor")
    df_f = aplicar_filtros_estructurales(hist["df_fac"], ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor_Fac")
    df_n = hist["df_nc"]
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

    act_c = df_c[df_c["Estado_Cotizacion"] != "AN"] if not df_c.empty else df_c
    act_p = df_p[df_p["Estado_Pedido"] != "AN"] if not df_p.empty else df_p
    act_f = df_f[df_f["Estado_Factura"] != "AN"] if not df_f.empty else df_f

    meses_set = set(p.replace("_", "-") for p in meta_global["periodos_mes"])
    for d_frame in (act_c, act_p, act_f, df_n):
        if not d_frame.empty and "Mes" in d_frame.columns:
            meses_set.update([m for m in d_frame["Mes"].dropna().unique().tolist() if len(m) == 7])

    meses_ord = sorted(meses_set)
    if not meses_ord:
        return {"kpis": {}, "series": []}

    cot_by_m, ped_by_m, fac_by_m, nc_by_m = {}, {}, {}, {}
    if not act_c.empty:
        gc = act_c.groupby("Mes", as_index=False, sort=False).agg(
            cot_docs=("Nro_Cotizacion", "nunique"),
            m_cot=("Monto_Cotizado_Neto_USD", "sum"),
            m_cot_fac=("Monto_Fact_Cot_Helper", "sum"),
        )
        for r in gc.itertuples(index=False):
            cot_by_m[r.Mes] = (int(r.cot_docs), float(r.m_cot), float(r.m_cot_fac))

    if not act_p.empty:
        gp = act_p.groupby("Mes", as_index=False, sort=False).agg(
            ped_docs=("Nro_Pedido", "nunique"),
            m_ped=("Monto_Pedido_Neto_USD", "sum"),
            m_ped_fac=("Monto_Facturado_Pedido_USD", "sum"),
            m_neto=("Monto_Neto_Efectivo_USD", "sum"),
        )
        for r in gp.itertuples(index=False):
            ped_by_m[r.Mes] = (int(r.ped_docs), float(r.m_ped), float(r.m_ped_fac), float(r.m_neto))

    if not act_f.empty:
        gf = act_f.groupby("Mes", as_index=False, sort=False).agg(
            fac_docs=("Nro_Factura", "nunique"),
            m_fac_dir=("Monto_Facturado_Neto_USD", "sum"),
        )
        for r in gf.itertuples(index=False):
            fac_by_m[r.Mes] = (int(r.fac_docs), float(r.m_fac_dir))

    if not df_n.empty:
        gn = df_n.groupby("Mes", as_index=False, sort=False).agg(
            nc_docs=("Nro_NC", "nunique"),
            m_nc=("Monto_NC_Neto_USD", "sum"),
        )
        for r in gn.itertuples(index=False):
            nc_by_m[r.Mes] = (int(r.nc_docs), float(r.m_nc))

    series = []
    prev_neto = None
    for m in meses_ord:
        c_docs, m_cot, m_cot_fac = cot_by_m.get(m, (0, 0.0, 0.0))
        p_docs, m_ped, m_ped_fac, m_neto = ped_by_m.get(m, (0, 0.0, 0.0, 0.0))
        f_docs, m_fac_dir = fac_by_m.get(m, (0, 0.0))
        n_docs, m_nc = nc_by_m.get(m, (0, 0.0))

        if p_docs > 0:
            neto_final = m_neto
            bruto_final = m_ped_fac
        elif f_docs > 0:
            neto_final = max(0.0, m_fac_dir - abs(m_nc))
            bruto_final = m_fac_dir
        else:
            neto_final = 0.0
            bruto_final = 0.0

        conv_cot = round((m_cot_fac / m_cot * 100), 1) if m_cot > 0 else 0.0
        conv_ped = round((neto_final / m_ped * 100), 1) if m_ped > 0 else 0.0
        ticket = round((m_cot / c_docs), 2) if c_docs > 0 else 0.0
        var_mom = round(((neto_final - prev_neto) / prev_neto * 100), 1) if (prev_neto and prev_neto > 0) else None
        prev_neto = neto_final

        series.append({
            "mes": m,
            "periodo_key": m.replace("-", "_"),
            "cot_docs": c_docs,
            "monto_cotizado_usd": round(m_cot, 2),
            "conv_cot_pct": conv_cot,
            "ped_docs": p_docs,
            "monto_pedido_usd": round(m_ped, 2),
            "fac_docs": f_docs,
            "monto_facturado_bruto_usd": round(bruto_final, 2),
            "nc_docs": n_docs,
            "monto_nc_usd": round(m_nc, 2),
            "monto_neto_post_nc_usd": round(neto_final, 2),
            "conv_ped_pct": conv_ped,
            "ticket_prom_usd": ticket,
            "var_mom_pct": var_mom,
        })

    meses_activos = [s for s in series if (s["monto_cotizado_usd"] > 0 or s["monto_neto_post_nc_usd"] > 0)]
    n_meses = max(1, len(meses_activos))
    tot_cot_hist = sum(s["monto_cotizado_usd"] for s in series)
    tot_neto_hist = sum(s["monto_neto_post_nc_usd"] for s in series)
    mejor_mes = max(series, key=lambda x: x["monto_neto_post_nc_usd"], default=None)
    ultimo_mes = series[-1] if series else None

    kpis_hist = {
        "meses_cargados": len(series),
        "tot_cot_docs": sum(s["cot_docs"] for s in series),
        "tot_cotizado_usd": round(tot_cot_hist, 2),
        "prom_mensual_cot_usd": round(tot_cot_hist / n_meses, 2),
        "tot_ped_docs": sum(s["ped_docs"] for s in series),
        "tot_neto_usd": round(tot_neto_hist, 2),
        "prom_mensual_neto_usd": round(tot_neto_hist / n_meses, 2),
        "mejor_mes": mejor_mes["mes"] if mejor_mes else "-",
        "mejor_mes_usd": mejor_mes["monto_neto_post_nc_usd"] if mejor_mes else 0.0,
        "ultimo_mes": ultimo_mes["mes"] if ultimo_mes else "-",
        "ultimo_var_mom_pct": ultimo_mes["var_mom_pct"] if ultimo_mes else None,
    }
    return {"kpis": kpis_hist, "series": series}


@app.route("/")
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route("/api/historico")
def api_historico():
    try:
        ubi_f = request.args.get("ubi", "").strip()
        zona_f = request.args.get("zona", "").strip()
        estado_ase_f = request.args.get("estado_asesor", "").strip()
        linea_f = request.args.get("linea", "").strip()
        asesor_f = request.args.get("asesor", "").strip()
        usuario_f = request.args.get("usuario", "").strip().upper()
        data = construir_serie_historica(ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f)
        return jsonify(data)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/dashboard")
def api_dashboard():
    try:
        periodo_req = request.args.get("periodo", "").strip()
        pack = cargar_periodo_en_memoria(periodo_req)
        if pack is None:
            return jsonify({"error": "No hay tablas sincronizadas en cache_embudo_spring.db"}), 404

        dia_f = request.args.get("dia", "").strip()
        ubi_f = request.args.get("ubi", "").strip()
        zona_f = request.args.get("zona", "").strip()
        estado_ase_f = request.args.get("estado_asesor", "").strip()
        linea_f = request.args.get("linea", "").strip()
        asesor_f = request.args.get("asesor", "").strip()
        usuario_f = request.args.get("usuario", "").strip().upper()

        df_cot_base = pack["df_cot"]
        df_ped_base = pack["df_ped"]
        df_fac_base = pack["df_fac"]
        df_nc_base = pack["df_nc"]

        df_cot_scope = aplicar_filtros_estructurales(df_cot_base, ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor_Cotizo")
        df_ped_scope = aplicar_filtros_estructurales(df_ped_base, ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor")
        df_fac_scope = aplicar_filtros_estructurales(df_fac_base, ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor_Fac")

        def filtrar_fecha(df, fecha_val):
            if not fecha_val or df.empty:
                return df
            if len(fecha_val) == 7 and "Mes" in df.columns:
                return df[df["Mes"] == fecha_val]
            if "Dia" in df.columns:
                return df[df["Dia"] == fecha_val]
            return df

        df_cot = filtrar_fecha(df_cot_scope, dia_f)
        df_ped = filtrar_fecha(df_ped_scope, dia_f)
        df_fac = filtrar_fecha(df_fac_scope, dia_f)

        if not df_nc_base.empty:
            m_n = pd.Series(True, index=df_nc_base.index)
            if dia_f:
                m_n &= (df_nc_base["Mes"] == dia_f) if len(dia_f) == 7 else (df_nc_base["Dia"] == dia_f)
            if ubi_f:
                m_n &= df_nc_base["Ubi_Asesor"] == ubi_f
            if zona_f:
                m_n &= df_nc_base["Zona_Asesor"] == zona_f
            if estado_ase_f:
                m_n &= df_nc_base["Estado_Asesor"] == estado_ase_f
            if linea_f:
                m_n &= df_nc_base["Linea_Producto"] == linea_f
            if asesor_f:
                m_n &= df_nc_base["Asesor_NC"] == asesor_f
            if usuario_f:
                peds_usr = set(df_ped["Nro_Pedido"].dropna().unique()) if not df_ped.empty else set()
                m_n &= df_nc_base["Nro_Pedido_Origen"].isin(peds_usr)
            df_nc = df_nc_base[m_n]
        else:
            df_nc = df_nc_base

        act_c_scope = df_cot_scope[df_cot_scope["Estado_Cotizacion"] != "AN"] if not df_cot_scope.empty else df_cot_scope
        act_p_scope = df_ped_scope[df_ped_scope["Estado_Pedido"] != "AN"] if not df_ped_scope.empty else df_ped_scope
        act_c = df_cot[df_cot["Estado_Cotizacion"] != "AN"] if not df_cot.empty else df_cot
        act_p = df_ped[df_ped["Estado_Pedido"] != "AN"] if not df_ped.empty else df_ped
        act_f = df_fac[df_fac["Estado_Factura"] != "AN"] if not df_fac.empty else df_fac

        # KPIs coherentes con tablas por Asesor / Cotizador
        cot_u = int(act_c["Nro_Cotizacion"].nunique()) if not act_c.empty else 0
        cot_ped_u = int(act_c.loc[act_c["Tiene_Pedido"] == "SI", "Nro_Cotizacion"].nunique()) if not act_c.empty else 0
        cot_fac_u = int(act_c.loc[act_c["Tiene_Factura"] == "SI", "Nro_Cotizacion"].nunique()) if not act_c.empty else 0
        cot_vig_u = int(act_c.loc[act_c["Estatus_Embudo"] == "VIGENTE_EN_GESTION", "Nro_Cotizacion"].nunique()) if not act_c.empty else 0
        m_cot = float(act_c["Monto_Cotizado_Neto_USD"].sum()) if not act_c.empty else 0.0
        m_cot_fac = float(act_c["Monto_Fact_Cot_Helper"].sum()) if not act_c.empty else 0.0
        ticket_prom_cot = round(m_cot / cot_u, 2) if cot_u else 0.0

        ped_u = int(act_p["Nro_Pedido"].nunique()) if not act_p.empty else 0
        ped_pend_u = int(act_p.loc[act_p["Estatus_Pedido_Embudo"] == "PENDIENTE_DE_FACTURAR", "Nro_Pedido"].nunique()) if not act_p.empty else 0
        m_ped = float(act_p["Monto_Pedido_Neto_USD"].sum()) if not act_p.empty else 0.0
        m_ped_fac_coh = float(act_p["Monto_Facturado_Pedido_USD"].sum()) if not act_p.empty else 0.0
        m_ped_nc = float(act_p["Monto_NC_USD"].sum()) if not act_p.empty else 0.0
        m_ped_neto_coh = float(act_p["Monto_Neto_Efectivo_USD"].sum()) if not act_p.empty else 0.0

        fac_u = int(act_f["Nro_Factura"].nunique()) if not act_f.empty else 0
        m_fac_dir = float(act_f["Monto_Facturado_Neto_USD"].sum()) if not act_f.empty else 0.0
        nc_docs = int(df_nc["Nro_NC"].nunique()) if not df_nc.empty else 0
        nc_usd = float(df_nc["Monto_NC_Neto_USD"].sum()) if not df_nc.empty else 0.0

        if not act_f.empty:
            m_fac_fecha_real = max(0.0, m_fac_dir - abs(nc_usd))
        elif dia_f and not act_p_scope.empty and "Fecha_Factura" in act_p_scope.columns:
            mask_ff = act_p_scope["Fecha_Factura"].astype(str).str.startswith(dia_f)
            m_fac_fecha_real = float(act_p_scope.loc[mask_ff, "Monto_Neto_Efectivo_USD"].sum())
        else:
            m_fac_fecha_real = m_ped_neto_coh

        m_ped_fac = m_ped_fac_coh if ped_u > 0 else m_fac_dir
        m_ped_neto = m_ped_neto_coh if ped_u > 0 else max(0.0, m_fac_dir - abs(nc_usd))

        kpis = {
            "cot_unicas": cot_u,
            "cot_con_pedido": cot_ped_u,
            "cot_facturadas": cot_fac_u,
            "cot_vigentes": cot_vig_u,
            "monto_cotizado_usd": round(m_cot, 2),
            "monto_cot_facturado_usd": round(m_cot_fac, 2),
            "ticket_prom_cot_usd": ticket_prom_cot,
            "conv_cot_docs_pct": round((cot_fac_u / cot_u * 100), 1) if cot_u else 0.0,
            "conv_cot_usd_pct": round((m_cot_fac / m_cot * 100), 1) if m_cot else 0.0,
            "ped_unicos": ped_u,
            "ped_pendientes": ped_pend_u,
            "monto_pedido_usd": round(m_ped, 2),
            "monto_facturado_ped_usd": round(m_ped_fac, 2),
            "monto_nc_ped_usd": round(m_ped_nc, 2),
            "monto_neto_post_nc_usd": round(m_ped_neto, 2),
            "monto_facturado_fecha_real_usd": round(m_fac_fecha_real, 2),
            "conv_ped_usd_pct": round((m_ped_neto / m_ped * 100), 1) if m_ped else 0.0,
            "fac_unicas": fac_u,
            "monto_facturado_dir_usd": round(m_fac_dir, 2),
            "nc_docs_mes": nc_docs,
            "nc_usd_mes": round(nc_usd, 2),
        }

        # Calendario diario dentro del scope
        cal_map = {}
        if not act_c_scope.empty:
            gc_cal = act_c_scope.groupby("Dia", as_index=False, sort=False).agg(
                cots=("Nro_Cotizacion", "nunique"),
                m_cot=("Monto_Cotizado_Neto_USD", "sum"),
                m_fac_cot=("Monto_Fact_Cot_Helper", "sum"),
            )
            for row in gc_cal.itertuples(index=False):
                cal_map[row.Dia] = {
                    "dia": row.Dia, "cots": int(row.cots),
                    "m_cot": round(float(row.m_cot), 2), "m_fac_cot": round(float(row.m_fac_cot), 2),
                    "peds": 0, "m_neto": 0.0,
                }
        if not act_p_scope.empty:
            gp_cal = act_p_scope.groupby("Dia", as_index=False, sort=False).agg(
                peds=("Nro_Pedido", "nunique"),
                m_neto=("Monto_Neto_Efectivo_USD", "sum"),
            )
            for row in gp_cal.itertuples(index=False):
                slot = cal_map.setdefault(
                    row.Dia,
                    {"dia": row.Dia, "cots": 0, "m_cot": 0.0, "m_fac_cot": 0.0, "peds": 0, "m_neto": 0.0},
                )
                slot["peds"] = int(row.peds)
                slot["m_neto"] = round(float(row.m_neto), 2)

        es_multimes = pack["es_multimes"]
        matriz_horas_asesor = construir_matriz_horas(act_c, "Cod_Asesor_Norm", "Asesor_Cotizo", "Zona_Asesor")
        matriz_horas_usuario = construir_matriz_horas(act_c, "Usuario_Creador", "Cotizador_Label")
        matriz_tiempo_asesor = construir_matriz_tiempo(act_c_scope, "Cod_Asesor_Norm", "Asesor_Cotizo", "Zona_Asesor", modo_mes=es_multimes)
        matriz_tiempo_usuario = construir_matriz_tiempo(act_c_scope, "Usuario_Creador", "Cotizador_Label", modo_mes=es_multimes)

        estado_15d = construir_reporte_estado_15d(
            act_c_scope, act_p_scope, df_cot_base, act_c, act_p,
            es_multimes=es_multimes, dias_vigencia=DIAS_VIGENCIA_COT
        )

        # Grafico Top 10 Lineas
        chart_lineas = []
        if not act_c.empty:
            g_lin = (
                act_c.groupby("Linea_Clean", as_index=False, sort=False)
                .agg(Monto_Cotizado=("Monto_Cotizado_Neto_USD", "sum"), Monto_Facturado=("Monto_Fact_Cot_Helper", "sum"))
                .rename(columns={"Linea_Clean": "Linea_Producto"})
                .sort_values("Monto_Cotizado", ascending=False)
                .head(10)
            )
            chart_lineas = clean_records(g_lin)

        # Grafico Ritmo por Hora
        horas = list(range(7, 21))
        cot_h = act_c.groupby("Hora_Int")["Nro_Cotizacion"].nunique().to_dict() if not act_c.empty else {}
        ped_h = act_p.groupby("Hora_Int")["Nro_Pedido"].nunique().to_dict() if not act_p.empty else {}
        chart_horas = [
            {"hora": f"{h:02d}:00", "cotizaciones": int(cot_h.get(h, 0)), "pedidos": int(ped_h.get(h, 0))}
            for h in horas
        ]

        # Resumen por Asesor Comercial
        g_ase_c = pd.DataFrame(columns=["Cod_Asesor_Norm", "Asesor", "Zona", "Ubi", "Estado_Asesor", "Cotizaciones", "Monto_Cotizado_USD", "Monto_Cot_Fact_USD"])
        if not act_c.empty:
            g_ase_c = act_c.groupby("Cod_Asesor_Norm", as_index=False, sort=False).agg(
                Asesor=("Asesor_Cotizo", "first"), Zona=("Zona_Asesor", "first"),
                Ubi=("Ubi_Asesor", "first"), Estado_Asesor=("Estado_Asesor", "first"),
                Cotizaciones=("Nro_Cotizacion", "nunique"),
                Monto_Cotizado_USD=("Monto_Cotizado_Neto_USD", "sum"),
                Monto_Cot_Fact_USD=("Monto_Fact_Cot_Helper", "sum"),
            )

        g_ase_p = pd.DataFrame(columns=["Cod_Asesor_Norm", "Asesor_P", "Zona_P", "Ubi_P", "Estado_P", "Pedidos", "Ped_Pendientes", "Monto_Pedido_USD", "Neto_Post_NC_USD"])
        if not act_p.empty:
            g_ase_p = act_p.groupby("Cod_Asesor_Norm", as_index=False, sort=False).agg(
                Asesor_P=("Asesor", "first"), Zona_P=("Zona_Asesor", "first"),
                Ubi_P=("Ubi_Asesor", "first"), Estado_P=("Estado_Asesor", "first"),
                Pedidos=("Nro_Pedido", "nunique"),
                Monto_Pedido_USD=("Monto_Pedido_Neto_USD", "sum"),
                Neto_Post_NC_USD=("Monto_Neto_Efectivo_USD", "sum"),
            )
            pend_ase = act_p.loc[act_p["Estatus_Pedido_Embudo"] == "PENDIENTE_DE_FACTURAR"].groupby("Cod_Asesor_Norm")["Nro_Pedido"].nunique().to_dict()
            g_ase_p["Ped_Pendientes"] = g_ase_p["Cod_Asesor_Norm"].map(pend_ase).fillna(0).astype(int)

        res_ase = pd.merge(g_ase_c, g_ase_p, on="Cod_Asesor_Norm", how="outer")
        if not res_ase.empty:
            res_ase["Asesor"] = res_ase["Asesor"].fillna(res_ase["Asesor_P"])
            res_ase["Zona"] = res_ase["Zona"].fillna(res_ase["Zona_P"])
            res_ase["Ubi"] = res_ase["Ubi"].fillna(res_ase["Ubi_P"])
            res_ase["Estado_Asesor"] = res_ase["Estado_Asesor"].fillna(res_ase["Estado_P"])
            for c_num in ["Cotizaciones", "Pedidos", "Ped_Pendientes"]:
                res_ase[c_num] = res_ase[c_num].fillna(0).astype(int)
            for c_flt in ["Monto_Cotizado_USD", "Monto_Cot_Fact_USD", "Monto_Pedido_USD", "Neto_Post_NC_USD"]:
                res_ase[c_flt] = res_ase[c_flt].fillna(0.0).round(2)
            res_ase["Conv_Cot_USD_Pct"] = np.where(res_ase["Monto_Cotizado_USD"] > 0, (res_ase["Monto_Cot_Fact_USD"] / res_ase["Monto_Cotizado_USD"] * 100).round(1), 0.0)
            res_ase = res_ase.sort_values(["Monto_Cotizado_USD", "Monto_Pedido_USD"], ascending=False).drop(columns=["Asesor_P", "Zona_P", "Ubi_P", "Estado_P"])
        resumen_asesores = clean_records(res_ase)

        # Resumen por Cotizador (PreparadoPor)
        g_usr_c = pd.DataFrame(columns=["Usuario", "Asesores_Ref", "Cotizaciones", "Monto_Cotizado_USD", "Monto_Cot_Fact_USD"])
        if not act_c.empty and act_c["Usuario_Creador"].notna().any():
            sub_uc = act_c[act_c["Usuario_Creador"].notna()]
            g_usr_c = sub_uc.groupby("Usuario_Creador", as_index=False, sort=False).agg(
                Cotizaciones=("Nro_Cotizacion", "nunique"),
                Monto_Cotizado_USD=("Monto_Cotizado_Neto_USD", "sum"),
                Monto_Cot_Fact_USD=("Monto_Fact_Cot_Helper", "sum"),
            ).rename(columns={"Usuario_Creador": "Usuario"})
            g_usr_c["Asesores_Ref"] = g_usr_c["Usuario"].map(mapa_unicos_rapido(sub_uc["Usuario_Creador"], sub_uc["Asesor_Cotizo"], ", ", 3))

        g_usr_p = pd.DataFrame(columns=["Usuario", "Asesores_P", "Pedidos", "Ped_Pendientes", "Monto_Pedido_USD", "Neto_Post_NC_USD"])
        if not act_p.empty and act_p["Usuario_Creador"].notna().any():
            sub_up = act_p[act_p["Usuario_Creador"].notna()]
            g_usr_p = sub_up.groupby("Usuario_Creador", as_index=False, sort=False).agg(
                Pedidos=("Nro_Pedido", "nunique"),
                Monto_Pedido_USD=("Monto_Pedido_Neto_USD", "sum"),
                Neto_Post_NC_USD=("Monto_Neto_Efectivo_USD", "sum"),
            ).rename(columns={"Usuario_Creador": "Usuario"})
            g_usr_p["Asesores_P"] = g_usr_p["Usuario"].map(mapa_unicos_rapido(sub_up["Usuario_Creador"], sub_up["Asesor"], ", ", 3))
            pend_usr = sub_up.loc[sub_up["Estatus_Pedido_Embudo"] == "PENDIENTE_DE_FACTURAR"].groupby("Usuario_Creador")["Nro_Pedido"].nunique().to_dict()
            g_usr_p["Ped_Pendientes"] = g_usr_p["Usuario"].map(pend_usr).fillna(0).astype(int)

        res_usr = pd.merge(g_usr_c, g_usr_p, on="Usuario", how="outer")
        if not res_usr.empty:
            res_usr["Cotizador_Nombre"] = res_usr["Usuario"].map(nombre_cotizador_corto)
            res_usr["Asesores_Ref"] = res_usr["Asesores_Ref"].fillna(res_usr["Asesores_P"]).fillna("-")
            for c_num in ["Cotizaciones", "Pedidos", "Ped_Pendientes"]:
                res_usr[c_num] = res_usr[c_num].fillna(0).astype(int)
            for c_flt in ["Monto_Cotizado_USD", "Monto_Cot_Fact_USD", "Monto_Pedido_USD", "Neto_Post_NC_USD"]:
                res_usr[c_flt] = res_usr[c_flt].fillna(0.0).round(2)
            res_usr["Conv_Cot_USD_Pct"] = np.where(res_usr["Monto_Cotizado_USD"] > 0, (res_usr["Monto_Cot_Fact_USD"] / res_usr["Monto_Cotizado_USD"] * 100).round(1), 0.0)
            res_usr = res_usr.sort_values(["Monto_Cotizado_USD", "Monto_Pedido_USD"], ascending=False).head(80).drop(columns=["Asesores_P"])
        resumen_usuarios = clean_records(res_usr)

        # Documentos de Cotizaciones (top 500)
        docs_cot, total_docs_cot = [], 0
        if not df_cot.empty:
            total_docs_cot = int(df_cot["Nro_Cotizacion"].nunique())
            g_dc = df_cot.groupby("Nro_Cotizacion", as_index=False, sort=False).agg(
                NumeroDocumento_Cot=("NumeroDocumento_Cot", "first"), Fecha_Cotizacion=("Fecha_Cotizacion", "first"),
                Fecha_Vencimiento=("Fecha_Vencimiento", "first"), Estado_Cotizacion=("Estado_Cotizacion", "first"),
                Situacion_Cotizacion=("Situacion_Cotizacion", "first"), Cod_Asesor=("Cod_Asesor_Norm", "first"),
                Asesor=("Asesor_Cotizo", "first"), Zona=("Zona_Asesor", "first"), Ubi=("Ubi_Asesor", "first"),
                Usuario_Creador=("Usuario_Creador", "first"), Cotizador_Nombre=("Cotizador_Nombre", "first"),
                Ultimo_Usuario=("Ultimo_Usuario", "first"), Cliente=("Cliente_Nombre", "first"),
                Cliente_RUC=("Cliente_RUC", "first"), Moneda=("Moneda", "first"),
                Items=("Codigo_Repuesto", "count"), Cant_Total=("Cantidad_Cotizada", "sum"),
                Monto_Descuento_USD=("Monto_Descuento_Cot_USD", "sum"), Monto_Cot_USD=("Monto_Cotizado_Neto_USD", "sum"),
                Monto_Pedido_USD=("Monto_Pedido_USD", "sum"), Monto_Facturado_USD=("Monto_Facturado_USD", "sum"),
                Estatus=("Estatus_Embudo", "first"),
            ).sort_values("Fecha_Cotizacion", ascending=False).head(500)
            sub_c = df_cot[df_cot["Nro_Cotizacion"].isin(set(g_dc["Nro_Cotizacion"]))]
            g_dc["Nro_Pedido_Ref"] = g_dc["Nro_Cotizacion"].map(mapa_unicos_rapido(sub_c["Nro_Cotizacion"], sub_c["Nro_Pedido_Ref"], ", ", 4))
            g_dc["Nro_Factura_Ref"] = g_dc["Nro_Cotizacion"].map(mapa_unicos_rapido(sub_c["Nro_Cotizacion"], sub_c["Nro_Factura_Ref"], ", ", 4))
            g_dc["Codigos"] = g_dc["Nro_Cotizacion"].map(mapa_unicos_rapido(sub_c["Nro_Cotizacion"], sub_c["Codigo_Repuesto"], " ", 10))
            for c_r in ["Monto_Descuento_USD", "Monto_Cot_USD", "Monto_Pedido_USD", "Monto_Facturado_USD"]:
                g_dc[c_r] = g_dc[c_r].round(2)
            docs_cot = clean_records(g_dc)

        # Documentos de Pedidos (top 500)
        docs_ped, total_docs_ped = [], 0
        if not df_ped.empty:
            total_docs_ped = int(df_ped["Nro_Pedido"].nunique())
            g_dp = df_ped.groupby("Nro_Pedido", as_index=False, sort=False).agg(
                Fecha_Pedido=("Fecha_Pedido", "first"), Origen_Pedido=("Origen_Pedido", "first"),
                Nro_Cot_Origen=("Nro_Cotizacion_Origen", "first"), Cod_Asesor=("Cod_Asesor_Norm", "first"),
                Asesor=("Asesor", "first"), Zona=("Zona_Asesor", "first"), Ubi=("Ubi_Asesor", "first"),
                Usuario_Creador=("Usuario_Creador", "first"), Cotizador_Nombre=("Cotizador_Nombre", "first"),
                Ultimo_Usuario=("Ultimo_Usuario", "first"), Cliente=("Cliente_Nombre", "first"),
                Items=("Codigo_Repuesto", "count"), Cant_Pedida=("Cantidad_Pedida", "sum"),
                Cant_Facturada=("Cantidad_Facturada_Real", "sum"), Cant_Pendiente=("Cantidad_Por_Atender", "sum"),
                Monto_Pedido_USD=("Monto_Pedido_Neto_USD", "sum"), Neto_Post_NC_USD=("Monto_Neto_Efectivo_USD", "sum"),
                Estatus=("Estatus_Pedido_Embudo", "first"),
            ).sort_values("Fecha_Pedido", ascending=False).head(500)
            sub_p = df_ped[df_ped["Nro_Pedido"].isin(set(g_dp["Nro_Pedido"]))]
            g_dp["Nro_Factura_Ref"] = g_dp["Nro_Pedido"].map(mapa_unicos_rapido(sub_p["Nro_Pedido"], sub_p["Nro_Factura_Ref"], ", ", 4))
            g_dp["Codigos"] = g_dp["Nro_Pedido"].map(mapa_unicos_rapido(sub_p["Nro_Pedido"], sub_p["Codigo_Repuesto"], " ", 10))
            for c_r in ["Monto_Pedido_USD", "Neto_Post_NC_USD"]:
                g_dp[c_r] = g_dp[c_r].round(2)
            docs_ped = clean_records(g_dp)

        # Documentos de Facturas (top 500)
        docs_fac, total_docs_fac = [], 0
        if not df_fac.empty:
            total_docs_fac = int(df_fac["Nro_Factura"].nunique())
            g_df = df_fac.groupby("Nro_Factura", as_index=False, sort=False).agg(
                Fecha_Factura=("Fecha_Factura", "first"), Nro_Pedido_Origen=("Nro_Pedido_Origen", "first"),
                Nro_Cot_Origen=("Nro_Cotizacion_Origen", "first"), Cod_Asesor=("Cod_Asesor_Norm", "first"),
                Asesor=("Asesor_Fac", "first"), Zona=("Zona_Asesor", "first"), Ubi=("Ubi_Asesor", "first"),
                Usuario_Creador=("Usuario_Creador", "first"), Cotizador_Nombre=("Cotizador_Nombre", "first"),
                Cliente=("Cliente_Nombre", "first"), Items=("Codigo_Repuesto", "count"),
                Cant_Facturada=("Cantidad_Facturada", "sum"), Monto_Facturado_USD=("Monto_Facturado_Neto_USD", "sum"),
                Monto_NC_USD=("Monto_NC_USD", "sum"), Neto_Post_NC_USD=("Monto_Neto_Post_NC_Fac_USD", "sum"),
                Estatus=("Estatus_Factura_Embudo", "first"),
            ).sort_values("Fecha_Factura", ascending=False).head(500)
            sub_f = df_fac[df_fac["Nro_Factura"].isin(set(g_df["Nro_Factura"]))]
            g_df["Codigos"] = g_df["Nro_Factura"].map(mapa_unicos_rapido(sub_f["Nro_Factura"], sub_f["Codigo_Repuesto"], " ", 10))
            for c_r in ["Monto_Facturado_USD", "Monto_NC_USD", "Neto_Post_NC_USD"]:
                g_df[c_r] = g_df[c_r].round(2)
            docs_fac = clean_records(g_df)

        return jsonify({
            "periodo": pack["periodo"],
            "es_multimes": pack["es_multimes"],
            "periodos_mes": pack["periodos_mes"],
            "opciones_periodo": pack["opciones_periodo"],
            "ultima_sync": pack["ultima_sync"],
            "tiene_stock": pack["tiene_stock"],
            "tiene_facturas_tbl": pack["tiene_facturas_tbl"],
            "tiene_usuario": len(pack["filtros"]["usuarios"]) > 0,
            "filtros": pack["filtros"],
            "kpis": kpis,
            "estado_15d": estado_15d,
            "calendario": cal_map,
            "matriz_horas_asesor": matriz_horas_asesor,
            "matriz_horas_usuario": matriz_horas_usuario,
            "matriz_tiempo_asesor": matriz_tiempo_asesor,
            "matriz_tiempo_usuario": matriz_tiempo_usuario,
            "chart_lineas": chart_lineas,
            "chart_horas": chart_horas,
            "resumen_asesores": resumen_asesores,
            "resumen_usuarios": resumen_usuarios,
            "total_docs_cot": total_docs_cot,
            "total_docs_ped": total_docs_ped,
            "total_docs_fac": total_docs_fac,
            "docs_cot": docs_cot,
            "docs_ped": docs_ped,
            "docs_fac": docs_fac,
        })
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/detalle")
def api_detalle():
    try:
        periodo = request.args.get("periodo", "").strip()
        tipo = request.args.get("tipo", "").strip().lower()
        nro = request.args.get("nro", "").strip()

        if not (re.match(r"^\d{4}_\d{2}$", periodo) or re.match(r"^ANIO_\d{4}$", periodo) or periodo == "HISTORICO"):
            return jsonify({"error": "Periodo invalido"}), 400
        if tipo not in ("cotizacion", "pedido", "factura"):
            return jsonify({"error": "Tipo debe ser cotizacion, pedido o factura"}), 400

        pack = cargar_periodo_en_memoria(periodo)
        if pack is None:
            return jsonify({"error": "No hay datos sincronizados"}), 404

        if tipo == "cotizacion":
            src, col_id = pack["df_cot"], "Nro_Cotizacion"
        elif tipo == "pedido":
            src, col_id = pack["df_ped"], "Nro_Pedido"
        else:
            src, col_id = pack["df_fac"], "Nro_Factura"

        df = src[src[col_id] == nro] if not src.empty else pd.DataFrame()
        if df.empty:
            return jsonify({"error": f"No se encontro el documento {nro}"}), 404

        cod_norm = first_valid(df["Cod_Asesor_Norm"]) if "Cod_Asesor_Norm" in df.columns else None
        info_ase = ASESORES_REPUESTOS.get(cod_norm)
        usr_creador = first_valid(df["Usuario_Creador"])

        if tipo == "cotizacion":
            m_neto = float(df["Monto_Cotizado_Neto_USD"].sum())
            m_desc = float(df["Monto_Descuento_Cot_USD"].sum())
            costo_tot = float((df["Costo_Ref_Unit_USD"] * df["Cantidad_Cotizada"]).sum())
            margen_pond = round(((m_neto - costo_tot) / m_neto) * 100, 1) if (m_neto > 0 and costo_tot > 0) else None
            resumen_doc = {
                "nro": nro, "numero_documento": first_valid(df["NumeroDocumento_Cot"]),
                "fecha_emision": first_valid(df["Fecha_Cotizacion"]), "fecha_vencimiento": first_valid(df["Fecha_Vencimiento"]),
                "estado": first_valid(df["Estado_Cotizacion"]), "situacion": first_valid(df["Situacion_Cotizacion"]),
                "motivo_rechazo": first_valid(df["Motivo_Rechazo"]), "motivo_anulacion": first_valid(df["Motivo_Anulacion"]),
                "estatus": first_valid(df["Estatus_Embudo"]), "cod_asesor": cod_norm,
                "asesor": info_ase["nombre"] if info_ase else first_valid(df["Asesor_Cotizo"]),
                "zona": info_ase["zona"] if info_ase else first_valid(df["Sucursal"]),
                "ubi": info_ase["ubi"] if info_ase else None,
                "usuario_creador": usr_creador, "usuario_creador_label": etiqueta_cotizador(usr_creador),
                "ultimo_usuario": first_valid(df["Ultimo_Usuario"]), "cliente_cod": first_valid(df["Cliente_Cod"]),
                "cliente_nombre": first_valid(df["Cliente_Nombre"]), "cliente_ruc": first_valid(df["Cliente_RUC"]),
                "moneda": first_valid(df["Moneda"]), "tipo_cambio": first_valid(df["Tipo_Cambio"]),
                "pedidos_ref": join_unique(df["Nro_Pedido_Ref"]), "fecha_pedido": first_valid(df["Fecha_Pedido"]),
                "horas_a_pedido": first_valid(df["Horas_Cot_a_Pedido"]), "facturas_ref": join_unique(df["Nro_Factura_Ref"]),
                "fecha_factura": first_valid(df["Fecha_Factura"]), "total_items": int(len(df)),
                "total_unidades": float(df["Cantidad_Cotizada"].sum()), "monto_bruto_usd": round(m_neto + m_desc, 2),
                "monto_descuento_usd": round(m_desc, 2), "monto_total_usd": round(m_neto, 2),
                "monto_pedido_usd": round(float(df["Monto_Pedido_USD"].sum()), 2),
                "monto_facturado_usd": round(float(df["Monto_Facturado_USD"].sum()), 2),
                "costo_total_usd": round(costo_tot, 2), "margen_ponderado_pct": margen_pond,
            }
        elif tipo == "pedido":
            resumen_doc = {
                "nro": nro, "numero_documento": first_valid(df["NumeroDocumento_Ped"]),
                "fecha_emision": first_valid(df["Fecha_Pedido"]), "origen": first_valid(df["Origen_Pedido"]),
                "cotizacion_origen": first_valid(df["Nro_Cotizacion_Origen"]), "estatus": first_valid(df["Estatus_Pedido_Embudo"]),
                "cod_asesor": cod_norm, "asesor": info_ase["nombre"] if info_ase else first_valid(df["Asesor"]),
                "zona": info_ase["zona"] if info_ase else first_valid(df["Sucursal"]),
                "ubi": info_ase["ubi"] if info_ase else None,
                "usuario_creador": usr_creador, "usuario_creador_label": etiqueta_cotizador(usr_creador),
                "ultimo_usuario": first_valid(df["Ultimo_Usuario"]), "cliente_nombre": first_valid(df["Cliente_Nombre"]),
                "cliente_ruc": first_valid(df["Cliente_RUC"]), "facturas_ref": join_unique(df["Nro_Factura_Ref"]),
                "fecha_factura": first_valid(df["Fecha_Factura"]), "nc_ref": join_unique(df["Nro_NC_Ref"]),
                "total_items": int(len(df)), "total_unidades": float(df["Cantidad_Pedida"].sum()),
                "monto_total_usd": round(float(df["Monto_Pedido_Neto_USD"].sum()), 2),
                "monto_facturado_usd": round(float(df["Monto_Facturado_Pedido_USD"].sum()), 2),
                "monto_nc_usd": round(float(df["Monto_NC_USD"].sum()), 2),
                "monto_neto_post_nc_usd": round(float(df["Monto_Neto_Efectivo_USD"].sum()), 2),
            }
        else:
            resumen_doc = {
                "nro": nro, "fecha_emision": first_valid(df["Fecha_Factura"]),
                "pedido_origen": first_valid(df["Nro_Pedido_Origen"]), "cotizacion_origen": first_valid(df["Nro_Cotizacion_Origen"]),
                "estatus": first_valid(df["Estatus_Factura_Embudo"]), "cod_asesor": cod_norm,
                "asesor": info_ase["nombre"] if info_ase else first_valid(df["Asesor_Fac"]),
                "zona": info_ase["zona"] if info_ase else first_valid(df["Sucursal"]),
                "ubi": info_ase["ubi"] if info_ase else None,
                "usuario_creador": usr_creador, "usuario_creador_label": etiqueta_cotizador(usr_creador),
                "cliente_nombre": first_valid(df["Cliente_Nombre"]), "cliente_ruc": first_valid(df["Cliente_RUC"]),
                "total_items": int(len(df)), "total_unidades": float(df["Cantidad_Facturada"].sum()),
                "monto_facturado_usd": round(float(df["Monto_Facturado_Neto_USD"].sum()), 2),
                "monto_nc_usd": round(float(df["Monto_NC_USD"].sum()), 2),
                "monto_neto_post_nc_usd": round(float(df["Monto_Neto_Post_NC_Fac_USD"].sum()), 2),
            }

        excluir = {"Dt_Cot", "Dt_Ped", "Dt_Fac", "Es_Ped_Int", "Es_Fac_Int", "Monto_Ped_Cot_Helper", "Monto_Fact_Cot_Helper"}
        df_out = df[[c for c in df.columns if c not in excluir]]
        return jsonify({
            "tipo": tipo,
            "nro": nro,
            "tiene_stock": pack["tiene_stock"],
            "resumen": resumen_doc,
            "items": clean_records(df_out),
        })
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/api/sync", methods=["POST"])
def api_sync():
    if not SYNC_LOCK.acquire(blocking=False):
        return jsonify({"ok": False, "error": "Ya hay una sincronizacion en curso. Espera unos segundos."}), 429
    try:
        periodo = (request.json or {}).get("periodo", "").strip()
        cmd = [sys.executable, SYNC_SCRIPT]
        if re.match(r"^\d{4}_\d{2}$", periodo):
            cmd.extend(["--mes", periodo.replace("_", "-")])
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if proc.returncode == 0:
            with CACHE_LOCK:
                DATA_CACHE.clear()
        return jsonify({
            "ok": proc.returncode == 0,
            "stdout": proc.stdout[-1500:],
            "stderr": proc.stderr[-1500:],
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        })
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 500
    finally:
        SYNC_LOCK.release()

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Embudo Comercial Repuestos - Spring ERP</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.3/dist/chart.umd.min.js"></script>
  <style>
    .thin-scroll::-webkit-scrollbar { height: 7px; width: 7px; }
    .thin-scroll::-webkit-scrollbar-track { background: #f1f5f9; }
    .thin-scroll::-webkit-scrollbar-thumb { background: #cbd5e1; border-radius: 4px; }
    .thin-scroll::-webkit-scrollbar-thumb:hover { background: #94a3b8; }
    .sticky-col-r { position: sticky; right: 0; box-shadow: -4px 0 6px -2px rgba(15, 23, 42, 0.08); }
    .sidebar-collapsed .sb-label { display: none; }
    .sidebar-collapsed .sb-item { justify-content: center; padding-left: 0; padding-right: 0; }
    @media print {
      #sidebar, #sidebar-overlay, #topbar, #vista-general, #vista-estado15d, #vista-historico, #vista-calendario, #cot-panel-lista, #cot-kpis-bar, .no-print { display: none !important; }
      #vista-cotizaciones { display: block !important; }
      #cot-panel-doc { width: 100% !important; max-width: 100% !important; border: none !important; box-shadow: none !important; }
      body { background: white !important; }
    }
  </style>
</head>
<body class="bg-slate-100 text-slate-900 font-sans antialiased">
  <div class="min-h-screen flex w-full">
    <!-- Backdrop movil -->
    <div id="sidebar-overlay" onclick="toggleMobileSidebar(false)" class="hidden fixed inset-0 bg-slate-950/60 z-40 lg:hidden"></div>

    <!-- SIDEBAR NAVEGACION -->
    <aside id="sidebar" class="fixed lg:sticky top-0 left-0 z-50 h-screen w-60 bg-slate-950 text-slate-200 flex flex-col shrink-0 border-r border-slate-800 transform -translate-x-full lg:translate-x-0 transition-all duration-200">
      <div class="h-14 px-3.5 flex items-center justify-between border-b border-slate-800">
        <div class="flex items-center gap-2.5 min-w-0">
          <div class="w-8 h-8 rounded-lg bg-blue-600 text-white font-bold text-xs flex items-center justify-center shrink-0 tracking-tight">SP</div>
          <div class="sb-label min-w-0">
            <p class="text-xs font-bold text-white truncate">Embudo Repuestos</p>
            <p class="text-[10px] text-slate-400 truncate">Spring ERP Analytics</p>
          </div>
        </div>
        <button onclick="toggleMobileSidebar(false)" class="lg:hidden text-slate-400 hover:text-white p-1" title="Cerrar menu">
          <svg class="w-5 h-5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"/></svg>
        </button>
      </div>

      <nav class="flex-1 p-2.5 space-y-1 overflow-y-auto thin-scroll">
        <p class="sb-label px-2.5 pt-1 pb-1.5 text-[10px] font-bold uppercase tracking-wider text-slate-500">Hojas del Tablero</p>

        <button id="nav-general" onclick="cambiarVista('general')" title="Tablero General" class="sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition bg-blue-600 text-white">
          <svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0h6"/></svg>
          <span class="sb-label truncate">Tablero General</span>
        </button>

        <button id="nav-estado15d" onclick="cambiarVista('estado15d')" title="Control 15d y Balas" class="sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800 hover:text-white">
          <svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z"/></svg>
          <span class="sb-label truncate">Control 15d y Balas</span>
        </button>

        <button id="nav-historico" onclick="cambiarVista('historico')" title="Evolucion Historica" class="sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800 hover:text-white">
          <svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M13 7h8m0 0v8m0-8l-8 8-4-4-6 6"/></svg>
          <span class="sb-label truncate">Evolucion Historica</span>
        </button>

        <button id="nav-calendario" onclick="cambiarVista('calendario')" title="Calendario y Horas" class="sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800 hover:text-white">
          <svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z"/></svg>
          <span class="sb-label truncate">Calendario y Horas</span>
        </button>

        <button id="nav-cotizaciones" onclick="cambiarVista('cotizaciones')" title="Cotizaciones (Documentos)" class="sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800 hover:text-white">
          <svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg>
          <span class="sb-label truncate">Cotizaciones (Doc)</span>
        </button>
      </nav>

      <div class="p-2.5 border-t border-slate-800 space-y-2">
        <div class="sb-label px-2.5 py-2 rounded-lg bg-slate-900 border border-slate-800 text-[10px] text-slate-400 space-y-0.5">
          <p class="font-semibold text-slate-300">Maestro Comercial</p>
          <p>33 Asesores de Repuestos</p>
          <p id="sb-sync-time" class="text-emerald-400 truncate">Sync: cargando...</p>
        </div>
        <button onclick="toggleDesktopSidebar()" title="Contraer o expandir menu" class="hidden lg:flex sb-item w-full items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium text-slate-400 hover:bg-slate-800 hover:text-white transition">
          <svg id="icon-collapse" class="w-4 h-4 shrink-0 transition-transform" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M11 19l-7-7 7-7m8 14l-7-7 7-7"/></svg>
          <span class="sb-label">Contraer menu</span>
        </button>
      </div>
    </aside>

    <!-- CONTENIDO PRINCIPAL ANCHO COMPLETO -->
    <div class="flex-1 min-w-0 flex flex-col">
      <header id="topbar" class="bg-white border-b border-slate-200 shadow-sm sticky top-0 z-30">
        <div class="w-full px-4 lg:px-6 py-2.5 space-y-2">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-2.5 min-w-0">
              <button onclick="toggleMobileSidebar(true)" class="lg:hidden p-1.5 rounded-lg bg-slate-900 text-white" title="Abrir menu">
                <svg class="w-5 h-5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 6h16M4 12h16M4 18h16"/></svg>
              </button>
              <div class="min-w-0">
                <h1 id="page-title" class="text-sm sm:text-base font-bold text-slate-900 truncate">Tablero General - Embudo Comercial</h1>
                <p id="sync-info" class="text-[11px] text-slate-500 truncate">Cargando...</p>
              </div>
            </div>

            <div class="flex items-center gap-2 shrink-0">
              <span id="badge-filtro-activo" class="hidden xl:inline-block text-[11px] text-blue-800 bg-blue-50 border border-blue-200 px-2.5 py-1 rounded font-semibold"></span>
              <button onclick="limpiarFiltros()" class="bg-slate-100 hover:bg-slate-200 text-slate-700 border border-slate-300 text-xs font-semibold px-3 py-1.5 rounded-lg transition">Limpiar</button>
              <button id="btn-sync" onclick="ejecutarSync()" class="bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold px-3.5 py-1.5 rounded-lg shadow-sm transition">Sincronizar Spring</button>
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-1.5 pt-1 border-t border-slate-100">
            <select id="f-periodo" title="Periodo / Historico" class="bg-slate-900 text-white border border-slate-900 text-xs font-semibold rounded-md px-2.5 py-1.5"></select>
            <select id="f-dia" title="Dia o Mes" class="bg-white border border-slate-300 text-xs rounded-md px-2.5 py-1.5 text-slate-800 font-medium"><option value="">Todo el periodo</option></select>
            <select id="f-ubi" title="Ubicacion" class="bg-white border border-slate-300 text-xs rounded-md px-2 py-1.5 text-slate-800"><option value="">Todas las Ubi</option></select>
            <select id="f-zona" title="Zona" class="bg-white border border-slate-300 text-xs rounded-md px-2 py-1.5 text-slate-800"><option value="">Todas las Zonas</option></select>
            <select id="f-estado-ase" title="Estado" class="bg-white border border-slate-300 text-xs rounded-md px-2 py-1.5 text-slate-800">
              <option value="">Activos e Inactivos</option>
              <option value="ACTIVO">Solo Activos</option>
              <option value="INACTIVO">Solo Inactivos</option>
            </select>
            <select id="f-asesor" title="Asesor" class="bg-white border border-slate-300 text-xs rounded-md px-2 py-1.5 text-slate-800 max-w-[190px]"><option value="">Todos los Asesores</option></select>
            <select id="f-usuario" title="Cotizador" class="bg-white border border-blue-400 text-xs rounded-md px-2 py-1.5 text-slate-800 max-w-[200px]"><option value="">Todos los Cotizadores</option></select>
            <select id="f-linea" title="Linea" class="bg-white border border-slate-300 text-xs rounded-md px-2 py-1.5 text-slate-800 max-w-[175px]"><option value="">Todas las Lineas</option></select>
          </div>
        </div>
      </header>

      <main class="flex-1 w-full px-4 lg:px-6 py-4 space-y-5 min-w-0">
        <div id="alert-box" class="hidden rounded-lg p-3 text-sm font-medium no-print"></div>

        <!-- VISTA 1: TABLERO GENERAL -->
        <div id="vista-general" class="space-y-5">
          <section class="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-5 gap-3">
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
              <p class="text-[11px] font-bold text-slate-500 uppercase tracking-wide">Cotizaciones Unicas</p>
              <p id="kpi-cot-u" class="text-2xl font-bold text-slate-900 mt-1">-</p>
              <p id="kpi-cot-vig" class="text-xs text-blue-700 mt-1">-</p>
            </div>
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
              <p class="text-[11px] font-bold text-slate-500 uppercase tracking-wide">Monto Cotizado</p>
              <p id="kpi-m-cot" class="text-2xl font-bold text-slate-900 mt-1">-</p>
              <p id="kpi-conv-cot" class="text-xs text-slate-600 mt-1">-</p>
            </div>
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
              <p class="text-[11px] font-bold text-slate-500 uppercase tracking-wide">Pedidos Totales</p>
              <p id="kpi-ped-u" class="text-2xl font-bold text-slate-900 mt-1">-</p>
              <p id="kpi-ped-pend" class="text-xs text-amber-700 mt-1">-</p>
            </div>
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
              <p class="text-[11px] font-bold text-slate-500 uppercase tracking-wide">Facturado Neto Post-NC</p>
              <p id="kpi-m-neto" class="text-2xl font-bold text-emerald-700 mt-1">-</p>
              <p id="kpi-conv-ped" class="text-xs text-slate-600 mt-1">-</p>
              <p id="kpi-fac-real" class="text-[11px] text-blue-700 font-medium mt-0.5 hidden"></p>
            </div>
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4 col-span-2 sm:col-span-1">
              <p class="text-[11px] font-bold text-slate-500 uppercase tracking-wide">Notas de Credito</p>
              <p id="kpi-nc-usd" class="text-2xl font-bold text-red-700 mt-1">-</p>
              <p id="kpi-nc-docs" class="text-xs text-slate-600 mt-1">-</p>
            </div>
          </section>

          <!-- EMBUDO COMERCIAL POR DIA / MES -->
          <section class="bg-white rounded-xl shadow-sm border border-slate-200 p-4 space-y-4">
            <div class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
              <div>
                <h2 id="titulo-embudo-dia" class="text-sm font-bold text-slate-900">Venta Real por Dia: Cotizado vs Pedidos Totales vs Facturado Neto</h2>
                <p class="text-xs text-slate-500">Haz clic sobre cualquier barra para filtrar ese dia (o mes en vista anual/historica).</p>
              </div>
              <div class="flex flex-wrap items-center gap-1.5">
                <button id="btn-emb-operativo" onclick="cambiarModoEmbudoDia('operativo')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-900 text-white">Venta Real (Pedidos + Arrastre)</button>
                <button id="btn-emb-flujo" onclick="cambiarModoEmbudoDia('flujo')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200">Cohorte (Cotiz. / Pedido / Fact.)</button>
                <button id="btn-emb-estado" onclick="cambiarModoEmbudoDia('estado')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200">Estado 15d</button>
              </div>
            </div>
            <div class="grid grid-cols-1 xl:grid-cols-2 gap-4">
              <div class="border border-slate-200 rounded-lg p-3">
                <h3 id="sub-emb-cant" class="text-xs font-bold uppercase text-slate-700 mb-2">Venta Real - Cantidad (Documentos)</h3>
                <div class="h-72"><canvas id="chartEmbudoDiaCant"></canvas></div>
              </div>
              <div class="border border-slate-200 rounded-lg p-3">
                <h3 id="sub-emb-usd" class="text-xs font-bold uppercase text-slate-700 mb-2">Venta Real - Valorizado (USD)</h3>
                <div class="h-72"><canvas id="chartEmbudoDiaUsd"></canvas></div>
              </div>
            </div>
          </section>

          <section class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
            <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
              <div class="flex flex-wrap items-center gap-2">
                <button id="btn-dim-asesor" onclick="cambiarDimResumen('asesor')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-900 text-white">Por Asesor Comercial (Repuestos)</button>
                <button id="btn-dim-usuario" onclick="cambiarDimResumen('usuario')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200">Por Cotizador (Nombre / PreparadoPor)</button>
              </div>
              <span class="text-[11px] text-slate-500">Clic en una fila para filtrar todo el tablero</span>
            </div>
            <div class="overflow-x-auto max-h-[360px] overflow-y-auto thin-scroll border border-slate-200 rounded-lg">
              <table class="w-full text-xs text-left border-collapse">
                <thead id="thead-resumen-persona" class="bg-slate-900 text-white sticky top-0 z-10"></thead>
                <tbody id="tbl-resumen-persona" class="divide-y divide-slate-200"></tbody>
              </table>
            </div>
          </section>

          <section class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
            <div class="flex flex-wrap items-center justify-between gap-3 mb-3">
              <div class="flex flex-wrap items-center gap-2">
                <button id="tab-ped" onclick="cambiarTab('pedidos')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-900 text-white">Pedidos (<span id="cnt-tab-ped">0</span>)</button>
                <button id="tab-cot" onclick="cambiarTab('cotizaciones')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200">Cotizaciones (<span id="cnt-tab-cot">0</span>)</button>
                <button id="tab-fac" onclick="cambiarTab('facturas')" class="hidden px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200">Facturas (<span id="cnt-tab-fac">0</span>)</button>
                <span id="aviso-limite-docs" class="text-[11px] text-slate-500"></span>
              </div>
              <div class="flex flex-wrap items-center gap-2">
                <select id="f-estatus-doc" onchange="renderTablaDocs()" class="border border-slate-300 text-xs rounded-md px-2.5 py-1.5 bg-white"><option value="">Todos los Estatus</option></select>
                <input id="f-buscar-doc" oninput="renderTablaDocs()" type="text" placeholder="Buscar Nro, cotizador, cliente o codigo..." class="border border-slate-300 text-xs rounded-md px-3 py-1.5 w-64" />
              </div>
            </div>
            <div class="overflow-x-auto max-h-[460px] overflow-y-auto thin-scroll border border-slate-200 rounded-lg">
              <table class="w-full text-xs text-left border-collapse">
                <thead id="thead-docs" class="bg-slate-900 text-white sticky top-0 z-10"></thead>
                <tbody id="tbody-docs" class="divide-y divide-slate-200"></tbody>
              </table>
            </div>
          </section>

          <section class="grid grid-cols-1 xl:grid-cols-2 gap-4">
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
              <h2 class="text-sm font-bold text-slate-800 mb-3">Top 10 Lineas: Cotizado vs Facturado (USD)</h2>
              <div class="h-64"><canvas id="chartLineas"></canvas></div>
            </div>
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
              <h2 class="text-sm font-bold text-slate-800 mb-3">Ritmo Operativo por Hora (Cotizaciones vs Pedidos)</h2>
              <div class="h-64"><canvas id="chartHoras"></canvas></div>
            </div>
          </section>
        </div>

        <!-- VISTA 2: CONTROL 15 DIAS Y BALAS -->
        <div id="vista-estado15d" class="hidden space-y-5">
          <section class="grid grid-cols-2 xl:grid-cols-4 gap-3">
            <div class="bg-white rounded-xl shadow-sm border-l-4 border-l-red-600 border border-slate-200 p-4">
              <p class="text-[11px] font-bold text-red-700 uppercase">Criticas por Vencer (0 - 2 dias)</p>
              <p id="sem-crit-docs" class="text-2xl font-bold text-slate-900 mt-1">-</p>
              <p id="sem-crit-usd" class="text-xs font-semibold text-red-700 mt-1">-</p>
            </div>
            <div class="bg-white rounded-xl shadow-sm border-l-4 border-l-amber-500 border border-slate-200 p-4">
              <p class="text-[11px] font-bold text-amber-700 uppercase">Seguimiento Prioritario (3 - 7 dias)</p>
              <p id="sem-prio-docs" class="text-2xl font-bold text-slate-900 mt-1">-</p>
              <p id="sem-prio-usd" class="text-xs font-semibold text-amber-700 mt-1">-</p>
            </div>
            <div class="bg-white rounded-xl shadow-sm border-l-4 border-l-blue-600 border border-slate-200 p-4">
              <p class="text-[11px] font-bold text-blue-700 uppercase">Vigentes Normales (8 - 15 dias)</p>
              <p id="sem-norm-docs" class="text-2xl font-bold text-slate-900 mt-1">-</p>
              <p id="sem-norm-usd" class="text-xs font-semibold text-blue-700 mt-1">-</p>
            </div>
            <div class="bg-white rounded-xl shadow-sm border-l-4 border-l-slate-700 border border-slate-200 p-4">
              <p class="text-[11px] font-bold text-slate-600 uppercase">Vencidas / Canceladas (&gt; 15 dias)</p>
              <p id="sem-venc-docs" class="text-2xl font-bold text-slate-900 mt-1">-</p>
              <p id="sem-venc-usd" class="text-xs font-semibold text-slate-600 mt-1">-</p>
            </div>
          </section>

          <section class="bg-white rounded-xl shadow-sm border border-slate-200 p-4 space-y-2.5">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 class="text-sm font-bold text-slate-900">1. Estado de Cotizaciones por Creacion (Cohorte 100% Cuadrada - Regla 15 Dias)</h2>
                <p class="text-xs text-slate-500">Creadas = Aprob. Mismo Dia + Aprob. Dias Post. + Vigentes (&lt;=15d) + Vencidas (&gt;15d). Clic en una fila para filtrar.</p>
              </div>
              <span id="badge-corte-15d" class="text-xs font-semibold text-slate-600 bg-slate-100 px-2.5 py-1 rounded"></span>
            </div>
            <div class="overflow-x-auto max-h-[360px] overflow-y-auto thin-scroll border border-slate-200 rounded-lg">
              <table class="w-full text-xs text-left border-collapse">
                <thead class="bg-slate-900 text-white sticky top-0 z-10">
                  <tr>
                    <th id="th-coh-tiempo" class="px-2.5 py-2 whitespace-nowrap">Dia Creacion</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Creadas</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Aprob. Mismo Dia</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Aprob. Dias Post.</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Facturadas (Univ.)</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Vigentes (&lt;=15d)</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Vencidas (&gt;15d)</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Monto Cotizado</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap" title="Facturado correspondiente solo a las cotizaciones creadas en esa fecha">Fact. de esas Cotiz.</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">% Cierre D0</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">% Pedido</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">% Factura</th>
                  </tr>
                </thead>
                <tbody id="tbody-cohorte" class="divide-y divide-slate-200"></tbody>
              </table>
            </div>
          </section>

          <section class="bg-white rounded-xl shadow-sm border border-slate-200 p-4 space-y-2.5">
            <div>
              <h2 class="text-sm font-bold text-slate-900">2. Pedidos Aprobados: Cierre Mismo Dia vs Arrastre de Dias Pasados (Venta Real del Dia)</h2>
              <p class="text-xs text-slate-500">Agrupado por Fecha de Pedido. Suma todos los pedidos del dia: cotizaciones del mismo dia + arrastre + directos.</p>
            </div>
            <div class="overflow-x-auto max-h-[360px] overflow-y-auto thin-scroll border border-slate-200 rounded-lg">
              <table class="w-full text-xs text-left border-collapse">
                <thead class="bg-slate-900 text-white sticky top-0 z-10">
                  <tr>
                    <th id="th-ges-tiempo" class="px-2.5 py-2 whitespace-nowrap">Dia Aprobacion</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Total Pedidos</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">De Cotiz. Mismo Dia</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">De Cotiz. Arrastre</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Pedidos Directos</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Ped. Facturados</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">USD Mismo Dia</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">USD Arrastre</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">USD Directos</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Total Pedido USD</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Neto Post-NC USD</th>
                  </tr>
                </thead>
                <tbody id="tbody-gestion" class="divide-y divide-slate-200"></tbody>
              </table>
            </div>
          </section>

          <section class="bg-white rounded-xl shadow-sm border border-slate-200 p-4 space-y-2.5">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 class="text-sm font-bold text-slate-900">3. Cartera Abierta en Riesgo de Cancelacion (Ordenada por Dias Restantes)</h2>
                <p class="text-xs text-slate-500">Cotizaciones sin pedido dentro de la ventana de 15 dias.</p>
              </div>
              <div class="flex flex-wrap items-center gap-2">
                <select id="f-sem-cartera" onchange="renderTablaPorVencer()" class="border border-slate-300 text-xs rounded-md px-2.5 py-1.5 bg-white">
                  <option value="">Todos los Semaforos</option>
                  <option value="CRITICO_0_2D">Solo Criticas (0 - 2 dias)</option>
                  <option value="PRIORITARIO_3_7D">Solo Prioritarias (3 - 7 dias)</option>
                  <option value="NORMAL_8_15D">Solo Normales (8 - 15 dias)</option>
                </select>
                <input id="f-buscar-cartera" oninput="renderTablaPorVencer()" type="text" placeholder="Buscar Nro, asesor, cotizador o cliente..." class="border border-slate-300 text-xs rounded-md px-3 py-1.5 w-64" />
              </div>
            </div>
            <div class="overflow-x-auto max-h-[340px] overflow-y-auto thin-scroll border border-slate-200 rounded-lg">
              <table class="w-full text-xs text-left border-collapse">
                <thead class="bg-slate-900 text-white sticky top-0 z-10">
                  <tr>
                    <th class="px-2.5 py-2 whitespace-nowrap">Nro Cotizacion</th>
                    <th class="px-2.5 py-2 whitespace-nowrap">Fecha Creacion</th>
                    <th class="px-2.5 py-2 text-center whitespace-nowrap">Antiguedad</th>
                    <th class="px-2.5 py-2 text-center whitespace-nowrap">Dias Rest.</th>
                    <th class="px-2.5 py-2 text-center whitespace-nowrap">Semaforo</th>
                    <th class="px-2.5 py-2 whitespace-nowrap">Asesor</th>
                    <th class="px-2.5 py-2 whitespace-nowrap">Cotizador</th>
                    <th class="px-2.5 py-2">Cliente</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Monto USD</th>
                    <th class="px-2.5 py-2 text-center whitespace-nowrap sticky-col-r bg-slate-900">Doc</th>
                  </tr>
                </thead>
                <tbody id="tbody-por-vencer" class="divide-y divide-slate-200"></tbody>
              </table>
            </div>
          </section>

          <section class="bg-white rounded-xl shadow-sm border border-slate-200 p-4 space-y-4">
            <div class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
              <div>
                <h2 class="text-base font-bold text-slate-900">4. Graficos de Balas: Cotizaciones vs Pedido vs Facturado</h2>
                <p id="subtitulo-balas" class="text-xs text-slate-500">Modo Venta Real: Barra gris = Cotizado | Barra azul = Pedidos Aprobados (D0 + Arrastre + Directos) | Bala verde = Facturado Neto</p>
              </div>
              <div class="flex flex-wrap items-center gap-1.5">
                <button id="btn-balas-modo-op" onclick="cambiarModoBalas('operativo')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-emerald-700 text-white">Venta Real (Mismo Dia + Arrastre)</button>
                <button id="btn-balas-modo-coh" onclick="cambiarModoBalas('cohorte')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200">Cohorte Cotizaciones</button>
                <span class="text-slate-300 px-1">|</span>
                <button id="btn-balas-asesor" onclick="cambiarDimBalas('asesor')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-900 text-white">Por Asesor</button>
                <button id="btn-balas-usuario" onclick="cambiarDimBalas('usuario')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200">Por Cotizador</button>
                <button id="btn-balas-tiempo" onclick="cambiarDimBalas('tiempo')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200">Por Dia / Mes</button>
              </div>
            </div>

            <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div class="bg-slate-50 rounded-lg border border-slate-200 p-3.5 space-y-2">
                <div class="flex items-center justify-between text-xs">
                  <span class="font-bold text-slate-800 uppercase">Bala Global - Cantidad (Documentos)</span>
                  <span id="bala-glob-cant-pct" class="font-bold text-emerald-700">-</span>
                </div>
                <div class="relative h-7 bg-slate-300 rounded overflow-hidden">
                  <div id="bala-glob-cant-ped" class="absolute inset-y-1 left-0 bg-blue-400 rounded-r transition-all" style="width: 0%"></div>
                  <div id="bala-glob-cant-fac" class="absolute inset-y-2 left-0 bg-emerald-600 rounded-r transition-all" style="width: 0%"></div>
                </div>
                <div id="bala-glob-cant-det" class="flex flex-wrap justify-between text-[11px] text-slate-600"></div>
              </div>

              <div class="bg-slate-50 rounded-lg border border-slate-200 p-3.5 space-y-2">
                <div class="flex items-center justify-between text-xs">
                  <span class="font-bold text-slate-800 uppercase">Bala Global - Valorizado (USD)</span>
                  <span id="bala-glob-usd-pct" class="font-bold text-emerald-700">-</span>
                </div>
                <div class="relative h-7 bg-slate-300 rounded overflow-hidden">
                  <div id="bala-glob-usd-ped" class="absolute inset-y-1 left-0 bg-blue-400 rounded-r transition-all" style="width: 0%"></div>
                  <div id="bala-glob-usd-fac" class="absolute inset-y-2 left-0 bg-emerald-600 rounded-r transition-all" style="width: 0%"></div>
                </div>
                <div id="bala-glob-usd-det" class="flex flex-wrap justify-between text-[11px] text-slate-600"></div>
              </div>
            </div>

            <div class="grid grid-cols-1 xl:grid-cols-2 gap-5 pt-1">
              <div class="border border-slate-200 rounded-lg p-3.5">
                <h3 id="titulo-bala-cant" class="text-sm font-bold text-slate-800 mb-2">Grafico de Balas - Cantidad</h3>
                <div id="wrap-chart-balas-cant" class="relative w-full" style="height: 420px;"><canvas id="chartBalasCant"></canvas></div>
              </div>
              <div class="border border-slate-200 rounded-lg p-3.5">
                <h3 id="titulo-bala-usd" class="text-sm font-bold text-slate-800 mb-2">Grafico de Balas - Valorizado USD</h3>
                <div id="wrap-chart-balas-usd" class="relative w-full" style="height: 420px;"><canvas id="chartBalasUsd"></canvas></div>
              </div>
            </div>
          </section>
        </div>

        <!-- VISTA 3: EVOLUCION HISTORICA MENSUAL -->
        <div id="vista-historico" class="hidden space-y-5">
          <section class="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-5 gap-3">
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
              <p class="text-[11px] font-bold text-slate-500 uppercase">Cotizado Historico</p>
              <p id="hkpi-tot-cot" class="text-2xl font-bold text-slate-900 mt-1">-</p>
              <p id="hkpi-prom-cot" class="text-xs text-slate-600 mt-1">-</p>
            </div>
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
              <p class="text-[11px] font-bold text-slate-500 uppercase">Facturado Neto Historico</p>
              <p id="hkpi-tot-neto" class="text-2xl font-bold text-emerald-700 mt-1">-</p>
              <p id="hkpi-prom-neto" class="text-xs text-slate-600 mt-1">-</p>
            </div>
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
              <p class="text-[11px] font-bold text-slate-500 uppercase">Volumen Documentos</p>
              <p id="hkpi-docs" class="text-2xl font-bold text-slate-900 mt-1">-</p>
              <p id="hkpi-meses" class="text-xs text-blue-700 mt-1">-</p>
            </div>
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
              <p class="text-[11px] font-bold text-slate-500 uppercase">Mejor Mes Facturado</p>
              <p id="hkpi-mejor-mes" class="text-2xl font-bold text-blue-900 mt-1">-</p>
              <p id="hkpi-mejor-usd" class="text-xs text-emerald-700 font-semibold mt-1">-</p>
            </div>
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4 col-span-2 sm:col-span-1">
              <p class="text-[11px] font-bold text-slate-500 uppercase">Variacion Ultimo Mes</p>
              <p id="hkpi-var-mom" class="text-2xl font-bold text-slate-900 mt-1">-</p>
              <p id="hkpi-ultimo-mes" class="text-xs text-slate-600 mt-1">-</p>
            </div>
          </section>

          <section class="grid grid-cols-1 xl:grid-cols-2 gap-4">
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
              <h2 class="text-sm font-bold text-slate-800 mb-3">Evolucion Mensual: Cotizado vs Pedido vs Facturado Neto (USD)</h2>
              <div class="h-72"><canvas id="chartHistMontos"></canvas></div>
            </div>
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
              <h2 class="text-sm font-bold text-slate-800 mb-3">Evolucion Mensual: Cotizaciones vs Pedidos y % Conversion</h2>
              <div class="h-72"><canvas id="chartHistDocs"></canvas></div>
            </div>
          </section>

          <section class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
            <div class="mb-3">
              <h2 class="text-sm font-bold text-slate-800">Comparativo Mensual Historico</h2>
              <p class="text-xs text-slate-500">Haz clic en cualquier fila para abrir el Tablero General de ese mes.</p>
            </div>
            <div class="overflow-x-auto max-h-[460px] overflow-y-auto thin-scroll border border-slate-200 rounded-lg">
              <table class="w-full text-xs text-left border-collapse">
                <thead class="bg-slate-900 text-white sticky top-0 z-10">
                  <tr>
                    <th class="px-2.5 py-2 whitespace-nowrap">Mes</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Cotizaciones</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Monto Cotizado</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Ticket Prom.</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Conv. Cot USD</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Pedidos</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Monto Pedido</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Facturado Bruto</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Notas Credito</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Neto Post-NC</th>
                    <th class="px-2.5 py-2 text-right whitespace-nowrap">Var. MoM</th>
                  </tr>
                </thead>
                <tbody id="tbody-historico" class="divide-y divide-slate-200"></tbody>
              </table>
            </div>
          </section>
        </div>

        <!-- VISTA 4: CALENDARIO Y HORAS -->
        <div id="vista-calendario" class="hidden space-y-5">
          <section class="bg-white rounded-xl shadow-sm border border-slate-200 p-4 space-y-3">
            <div class="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 id="cal-titulo" class="text-base font-bold text-slate-900">Calendario de Cotizaciones</h2>
                <p class="text-xs text-slate-500">Haz clic en cualquier dia para filtrar las horas y documentos de esa fecha. Clic de nuevo para ver todo el periodo.</p>
              </div>
              <div class="flex flex-wrap items-center gap-2">
                <select id="cal-mes-picker" onchange="renderCalendario()" class="hidden border border-slate-300 text-xs rounded-md px-2.5 py-1.5 bg-white font-semibold"></select>
                <span id="cal-dia-badge" class="text-xs font-semibold text-blue-800 bg-blue-50 border border-blue-200 px-2.5 py-1 rounded">Periodo completo</span>
                <button onclick="seleccionarDiaCalendario('')" class="bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold px-3 py-1.5 rounded-lg">Ver todo el periodo</button>
              </div>
            </div>
            <div class="grid grid-cols-7 gap-1.5 text-center text-[11px] font-bold uppercase text-slate-500">
              <div class="py-1 bg-slate-100 rounded">Lun</div><div class="py-1 bg-slate-100 rounded">Mar</div>
              <div class="py-1 bg-slate-100 rounded">Mie</div><div class="py-1 bg-slate-100 rounded">Jue</div>
              <div class="py-1 bg-slate-100 rounded">Vie</div><div class="py-1 bg-slate-100 rounded">Sab</div>
              <div class="py-1 bg-slate-100 rounded text-red-600">Dom</div>
            </div>
            <div id="cal-grid" class="grid grid-cols-7 gap-1.5"></div>
          </section>

          <section class="bg-white rounded-xl shadow-sm border border-slate-200 p-4 space-y-4">
            <div class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-3">
              <div class="flex flex-wrap items-center gap-2">
                <button id="cal-dim-asesor" onclick="cambiarCalDim('asesor')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-900 text-white">Comparar Asesores</button>
                <button id="cal-dim-usuario" onclick="cambiarCalDim('usuario')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200">Comparar Cotizadores (Aquino, etc.)</button>
                <span class="text-slate-300">|</span>
                <button id="cal-met-cots" onclick="cambiarCalMetrica('cots')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-blue-600 text-white">Cant. Cotizaciones</button>
                <button id="cal-met-usd" onclick="cambiarCalMetrica('usd')" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200">Monto USD</button>
              </div>
              <input id="cal-buscar-persona" oninput="renderMatricesCalendario()" type="text" placeholder="Filtrar nombre (ej. Aquino, Solis, Quispe)..." class="border border-slate-300 text-xs rounded-md px-3 py-1.5 w-72 bg-white" />
            </div>

            <div class="space-y-2">
              <div class="flex items-center justify-between">
                <h3 id="titulo-matriz-horas" class="text-sm font-bold text-slate-800">Cotizaciones por Hora (07:00 - 20:00)</h3>
                <span class="text-[11px] text-slate-500">Clic en cualquier fila para aplicar filtro global</span>
              </div>
              <div class="overflow-x-auto max-h-[420px] overflow-y-auto thin-scroll border border-slate-200 rounded-lg">
                <table class="w-full text-[11px] text-left border-collapse">
                  <thead id="thead-matriz-horas" class="bg-slate-900 text-white sticky top-0 z-10"></thead>
                  <tbody id="tbody-matriz-horas" class="divide-y divide-slate-200"></tbody>
                </table>
              </div>
            </div>

            <div class="space-y-2 pt-2">
              <div class="flex items-center justify-between">
                <h3 id="titulo-matriz-dias" class="text-sm font-bold text-slate-800">Cotizaciones por Dia / Mes</h3>
                <span class="text-[11px] text-slate-500">Clic en el encabezado de un dia o mes para filtrar</span>
              </div>
              <div class="overflow-x-auto max-h-[440px] overflow-y-auto thin-scroll border border-slate-200 rounded-lg">
                <table class="w-full text-[11px] text-left border-collapse">
                  <thead id="thead-matriz-dias" class="bg-slate-900 text-white sticky top-0 z-10"></thead>
                  <tbody id="tbody-matriz-dias" class="divide-y divide-slate-200"></tbody>
                </table>
              </div>
            </div>
          </section>
        </div>

        <!-- VISTA 5: COTIZACIONES (DOCUMENTOS) -->
        <div id="vista-cotizaciones" class="hidden space-y-4">
          <section id="cot-kpis-bar" class="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-5 gap-3">
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-3"><p class="text-[11px] font-bold text-slate-500 uppercase">Cotizaciones Generadas</p><p id="vc-kpi-total" class="text-xl font-bold text-slate-900 mt-0.5">-</p></div>
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-3"><p class="text-[11px] font-bold text-slate-500 uppercase">Monto Total Cotizado</p><p id="vc-kpi-monto" class="text-xl font-bold text-blue-800 mt-0.5">-</p></div>
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-3"><p class="text-[11px] font-bold text-slate-500 uppercase">Ticket Promedio</p><p id="vc-kpi-ticket" class="text-xl font-bold text-slate-800 mt-0.5">-</p></div>
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-3"><p class="text-[11px] font-bold text-slate-500 uppercase">Con Pedido / Facturadas</p><p id="vc-kpi-cerradas" class="text-xl font-bold text-emerald-700 mt-0.5">-</p></div>
            <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-3 col-span-2 sm:col-span-1"><p class="text-[11px] font-bold text-slate-500 uppercase">Conversion USD</p><p id="vc-kpi-conv" class="text-xl font-bold text-slate-900 mt-0.5">-</p></div>
          </section>

          <section class="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
            <div id="cot-panel-lista" class="xl:col-span-4 bg-white rounded-xl shadow-sm border border-slate-200 flex flex-col max-h-[78vh]">
              <div class="p-3 border-b border-slate-200 space-y-2 bg-slate-50 rounded-t-xl">
                <div class="flex items-center justify-between">
                  <h2 class="text-xs font-bold uppercase text-slate-700">Listado de Cotizaciones (<span id="vc-count-list">0</span>)</h2>
                  <select id="vc-orden" onchange="renderListaCotizacionesDoc()" class="border border-slate-300 text-xs rounded px-2 py-1 bg-white">
                    <option value="fecha_desc">Mas recientes</option>
                    <option value="monto_desc">Mayor monto USD</option>
                    <option value="monto_asc">Menor monto USD</option>
                  </select>
                </div>
                <div class="flex gap-2">
                  <input id="vc-buscar" oninput="renderListaCotizacionesDoc()" type="text" placeholder="Buscar Nro, Aquino/LAQUINO, cliente o repuesto..." class="border border-slate-300 text-xs rounded px-2.5 py-1.5 flex-1 bg-white" />
                  <select id="vc-estatus" onchange="renderListaCotizacionesDoc()" class="border border-slate-300 text-xs rounded px-2 py-1.5 bg-white"><option value="">Todos</option></select>
                </div>
              </div>
              <div id="vc-lista-cards" class="divide-y divide-slate-200 overflow-y-auto thin-scroll flex-1"></div>
            </div>

            <div id="cot-panel-doc" class="xl:col-span-8 bg-white rounded-xl shadow-sm border border-slate-200 min-h-[78vh]">
              <div id="doc-placeholder" class="p-12 text-center text-slate-400">
                <p class="text-sm font-semibold text-slate-600">Selecciona una cotizacion del panel izquierdo</p>
                <p class="text-xs mt-1">Aqui veras la proforma completa con cotizador, asesor, cliente, repuestos, precios, margen y monto total.</p>
              </div>
              <div id="doc-render" class="hidden"></div>
            </div>
          </section>
        </div>
      </main>
    </div>
  </div>

  <!-- MODAL DETALLE DE PEDIDO / FACTURA -->
  <div id="modal-detalle" class="hidden fixed inset-0 bg-slate-950/60 z-50 flex items-center justify-center p-3 sm:p-5 no-print">
    <div class="bg-white rounded-xl shadow-2xl w-full max-w-7xl max-h-[90vh] flex flex-col">
      <div class="px-5 py-3.5 bg-slate-900 text-white rounded-t-xl flex items-center justify-between gap-3">
        <div class="min-w-0">
          <h3 id="modal-titulo" class="text-base font-bold truncate">Detalle del Documento</h3>
          <p id="modal-subtitulo" class="text-xs text-slate-300 mt-0.5 truncate"></p>
        </div>
        <button onclick="cerrarModal()" class="bg-slate-700 hover:bg-slate-600 px-3 py-1.5 rounded-lg text-xs font-semibold shrink-0">Cerrar</button>
      </div>
      <div class="p-4 overflow-auto thin-scroll flex-1">
        <div id="modal-totales" class="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4"></div>
        <div id="modal-aviso-stock" class="hidden mb-3 p-2.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-900 text-xs">
          Stock Actual aparecera automaticamente en cuanto sincronicemos la tabla de stock de Spring ERP en SQLite.
        </div>
        <div class="overflow-x-auto border border-slate-200 rounded-lg">
          <table class="w-full text-xs text-left border-collapse">
            <thead id="modal-thead" class="bg-slate-900 text-white sticky top-0"></thead>
            <tbody id="modal-tbody" class="divide-y divide-slate-200"></tbody>
          </table>
        </div>
      </div>
    </div>
  </div>

  <script>
    const fmtUSD = (v) => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v || 0);
    const fmtUSD0 = (v) => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(v || 0);
    const fmtUSDk = (v) => { const n = Number(v || 0); if (n >= 1000000) return '$' + (n / 1000000).toFixed(2) + 'M'; if (n >= 1000) return '$' + (n / 1000).toFixed(1) + 'k'; return '$' + Math.round(n); };
    const fmtInt = (v) => new Intl.NumberFormat('en-US').format(v || 0);
    const escHtml = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

    const MESES_ES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre'];
    const MESES_CORTO = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic'];
    const HORAS_LAB = [7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20];
    const TITULOS_VISTA = {
      general: 'Tablero General - Embudo Comercial',
      estado15d: 'Control 15 Dias, Arrastre y Graficos de Balas',
      historico: 'Evolucion Historica Mensual',
      calendario: 'Calendario Operativo y Matrices por Hora',
      cotizaciones: 'Visor de Cotizaciones (Documentos)'
    };

    let charts = {}, filtrosInit = false, vistaActual = 'general', dimResumen = 'asesor', calDim = 'asesor', calMetrica = 'cots', dimBalas = 'asesor', modoBalas = 'operativo', modoEmbudoDia = 'operativo', tabActiva = 'pedidos', lastData = null, lastHistorico = null, lastHistQuery = '', cotSeleccionada = null, fechaFiltro = '', sbColapsado = false;

    function toggleMobileSidebar(abrir) {
      const sb = document.getElementById('sidebar'), ov = document.getElementById('sidebar-overlay');
      if (abrir) { sb.classList.remove('-translate-x-full'); ov.classList.remove('hidden'); }
      else { sb.classList.add('-translate-x-full'); ov.classList.add('hidden'); }
    }

    function toggleDesktopSidebar() {
      sbColapsado = !sbColapsado;
      const sb = document.getElementById('sidebar'), ic = document.getElementById('icon-collapse');
      sb.classList.toggle('sidebar-collapsed', sbColapsado);
      sb.classList.toggle('w-60', !sbColapsado);
      sb.classList.toggle('w-16', sbColapsado);
      ic.classList.toggle('rotate-180', sbColapsado);
      setTimeout(() => Object.values(charts).forEach(c => c && c.resize()), 240);
    }

    function badgeEstatus(est) {
      const map = {
        'FACTURADO': 'bg-emerald-100 text-emerald-800', 'FACTURADO_TOTAL': 'bg-emerald-100 text-emerald-800',
        'FACTURADO_PARCIAL': 'bg-amber-100 text-amber-800', 'FACTURADO_CON_NC_PARCIAL': 'bg-amber-100 text-amber-800',
        'EN_PEDIDO_SIN_FACTURA': 'bg-amber-100 text-amber-800', 'VIGENTE_EN_GESTION': 'bg-blue-100 text-blue-800',
        'DEVUELTO_NC': 'bg-purple-100 text-purple-800', 'PENDIENTE_DE_FACTURAR': 'bg-red-100 text-red-800',
        'VENCIDA_NO_CONVERTIDA': 'bg-red-100 text-red-800', 'ANULADA': 'bg-slate-200 text-slate-700',
        'ANULADO': 'bg-slate-200 text-slate-700', 'ACTIVO': 'bg-emerald-100 text-emerald-800',
        'INACTIVO': 'bg-slate-200 text-slate-600', 'CRITICO_0_2D': 'bg-red-100 text-red-800',
        'PRIORITARIO_3_7D': 'bg-amber-100 text-amber-800', 'NORMAL_8_15D': 'bg-blue-100 text-blue-800'
      };
      return `<span class="px-2 py-0.5 rounded text-[11px] font-semibold whitespace-nowrap ${map[est] || 'bg-slate-100 text-slate-700'}">${escHtml(est || '')}</span>`;
    }

    function labelMesCorto(ym) {
      const i = parseInt(String(ym).slice(5, 7), 10) - 1;
      return MESES_CORTO[i] ? `${MESES_CORTO[i]} ${String(ym).slice(0, 4)}` : ym;
    }

    function sincronizarSelectFecha(val) {
      fechaFiltro = val || '';
      const sel = document.getElementById('f-dia');
      sel.querySelectorAll('option[data-temp="1"]').forEach(o => o.remove());
      if (fechaFiltro && !Array.from(sel.options).some(o => o.value === fechaFiltro)) {
        const opt = document.createElement('option');
        opt.value = fechaFiltro;
        opt.textContent = (fechaFiltro.length === 7 ? 'Mes: ' : 'Dia: ') + fechaFiltro;
        opt.dataset.temp = '1';
        sel.appendChild(opt);
      }
      sel.value = fechaFiltro;
    }

    function seleccionarDiaCalendario(val) {
      const nuevo = (fechaFiltro === val) ? '' : val;
      sincronizarSelectFecha(nuevo);
      cargarDashboard();
    }

    function cambiarVista(vista) {
      vistaActual = vista;
      toggleMobileSidebar(false);
      document.getElementById('page-title').textContent = TITULOS_VISTA[vista] || 'Embudo Comercial';
      ['general', 'estado15d', 'historico', 'calendario', 'cotizaciones'].forEach(v => {
        document.getElementById('vista-' + v).classList.toggle('hidden', vista !== v);
        const btn = document.getElementById('nav-' + v);
        btn.className = vista === v
          ? 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition bg-blue-600 text-white'
          : 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800 hover:text-white';
      });
      if (vista === 'estado15d' && lastData) renderEstado15d();
      if (vista === 'historico') cargarHistorico();
      if (vista === 'calendario' && lastData) { renderCalendario(); renderMatricesCalendario(); }
      if (vista === 'cotizaciones' && lastData) {
        renderListaCotizacionesDoc();
        if (!cotSeleccionada && lastData.docs_cot.length > 0) cargarDocumentoCotizacion(lastData.docs_cot[0].Nro_Cotizacion);
      }
      setTimeout(() => Object.values(charts).forEach(c => c && c.resize()), 80);
    }

    function irAPeriodoMes(periodoKey) {
      document.getElementById('f-periodo').value = periodoKey;
      filtrosInit = false;
      sincronizarSelectFecha('');
      cotSeleccionada = null;
      cambiarVista('general');
      cargarDashboard();
    }

    function cambiarModoEmbudoDia(modo) {
      modoEmbudoDia = modo;
      const clsOn = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-900 text-white';
      const clsOff = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
      document.getElementById('btn-emb-operativo').className = modo === 'operativo' ? clsOn : clsOff;
      document.getElementById('btn-emb-flujo').className = modo === 'flujo' ? clsOn : clsOff;
      document.getElementById('btn-emb-estado').className = modo === 'estado' ? clsOn : clsOff;
      renderEmbudoDiario();
    }

    function cambiarModoBalas(modo) {
      modoBalas = modo;
      document.getElementById('btn-balas-modo-op').className = modo === 'operativo' ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-emerald-700 text-white' : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
      document.getElementById('btn-balas-modo-coh').className = modo === 'cohorte' ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-emerald-700 text-white' : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
      renderGraficosBalas();
    }

    function cambiarDimResumen(dim) {
      dimResumen = dim;
      document.getElementById('btn-dim-asesor').className = dim === 'asesor' ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-900 text-white' : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
      document.getElementById('btn-dim-usuario').className = dim === 'usuario' ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-900 text-white' : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
      renderTablaResumenPersona();
    }

    function cambiarDimBalas(dim) {
      dimBalas = dim;
      ['asesor', 'usuario', 'tiempo'].forEach(d => {
        document.getElementById('btn-balas-' + d).className = dim === d ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-900 text-white' : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
      });
      renderGraficosBalas();
    }

    function cambiarCalDim(dim) {
      calDim = dim;
      document.getElementById('cal-dim-asesor').className = dim === 'asesor' ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-900 text-white' : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
      document.getElementById('cal-dim-usuario').className = dim === 'usuario' ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-900 text-white' : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
      renderMatricesCalendario();
    }

    function cambiarCalMetrica(met) {
      calMetrica = met;
      document.getElementById('cal-met-cots').className = met === 'cots' ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-blue-600 text-white' : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
      document.getElementById('cal-met-usd').className = met === 'usd' ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-blue-600 text-white' : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
      renderMatricesCalendario();
    }

    function abrirCotizacionComoDocumento(nro) { cambiarVista('cotizaciones'); cargarDocumentoCotizacion(nro); }
    function renderChart(id, cfg) { if (charts[id]) charts[id].destroy(); charts[id] = new Chart(document.getElementById(id), cfg); }
    function seleccionarAsesor(nombre) { const s = document.getElementById('f-asesor'); s.value = (s.value === nombre) ? '' : nombre; cargarDashboard(); }
    function seleccionarUsuario(login) { const s = document.getElementById('f-usuario'); s.value = (s.value === login) ? '' : login; cargarDashboard(); }

    function limpiarFiltros() {
      sincronizarSelectFecha('');
      ['f-ubi', 'f-zona', 'f-estado-ase', 'f-usuario', 'f-asesor', 'f-linea', 'f-buscar-doc', 'vc-buscar', 'cal-buscar-persona', 'f-buscar-cartera', 'f-sem-cartera'].forEach(id => {
        const el = document.getElementById(id); if (el) el.value = '';
      });
      cargarDashboard();
    }

    function cambiarTab(tab) {
      tabActiva = tab;
      const on = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-900 text-white';
      const off = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
      document.getElementById('tab-ped').className = tab === 'pedidos' ? on : off;
      document.getElementById('tab-cot').className = tab === 'cotizaciones' ? on : off;
      const btnFac = document.getElementById('tab-fac');
      if (!btnFac.classList.contains('hidden')) btnFac.className = tab === 'facturas' ? on : off;
      poblarEstatusDocs(); renderTablaDocs();
    }

    // EMBUDO POR DIA / MES EN TABLERO GENERAL
    function renderEmbudoDiario() {
      if (!lastData || !lastData.estado_15d) return;
      const esMes = lastData.es_multimes, unidad = esMes ? 'Mes' : 'Dia';

      if (modoEmbudoDia === 'operativo') {
        const serieOp = [...(lastData.estado_15d.balas_op_tiempo || [])].sort((a, b) => String(a.id).localeCompare(String(b.id)));
        const labelsOp = serieOp.map(r => esMes ? labelMesCorto(r.id) : r.id.slice(5));

        document.getElementById('titulo-embudo-dia').textContent = `Venta Real por ${unidad}: Cotizado vs Pedidos Totales (D0 + Arrastre + Directos) vs Facturado Neto`;
        document.getElementById('sub-emb-cant').textContent = `Venta Real por ${unidad} - Cantidad (Documentos)`;
        document.getElementById('sub-emb-usd').textContent = `Venta Real por ${unidad} - Valorizado (USD)`;

        const onClickOp = (evt, elems) => { if (!elems.length) return; const r = serieOp[elems[0].index]; if (r) seleccionarDiaCalendario(r.id); };

        renderChart('chartEmbudoDiaCant', {
          type: 'bar',
          data: {
            labels: labelsOp,
            datasets: [
              { label: 'Cotizaciones Creadas', data: serieOp.map(r => r.cot_docs), backgroundColor: '#CBD5E1', borderRadius: 2, order: 4 },
              { label: 'Pedidos Totales', data: serieOp.map(r => r.ped_docs), backgroundColor: '#3B82F6', borderRadius: 2, order: 3 },
              { label: 'Pedidos Facturados', data: serieOp.map(r => r.fac_docs), backgroundColor: '#059669', borderRadius: 2, order: 2 },
              { label: '% Fact. / Pedido', type: 'line', yAxisID: 'y1', data: serieOp.map(r => r.efec_ped_fac_docs_pct), borderColor: '#B45309', backgroundColor: '#F59E0B', borderWidth: 2, pointRadius: 3, tension: 0.25, order: 1 }
            ]
          },
          options: {
            responsive: true, maintainAspectRatio: false, onClick: onClickOp, interaction: { mode: 'index', intersect: false },
            plugins: {
              legend: { position: 'top', labels: { boxWidth: 11, font: { size: 11 } } },
              tooltip: { callbacks: { afterBody: (items) => { const r = serieOp[items[0].dataIndex]; return r ? [`Ratio Fact. / Cotiz.: ${r.conv_fac_docs_pct}%`] : ''; } } }
            },
            scales: { y: { beginAtZero: true }, y1: { position: 'right', beginAtZero: true, max: 100, grid: { drawOnChartArea: false }, ticks: { callback: v => v + '%' } } }
          }
        });

        renderChart('chartEmbudoDiaUsd', {
          type: 'bar',
          data: {
            labels: labelsOp,
            datasets: [
              { label: 'Cotizado USD', data: serieOp.map(r => r.cot_usd), backgroundColor: '#CBD5E1', borderRadius: 2, order: 4 },
              { label: 'Pedidos Totales USD', data: serieOp.map(r => r.ped_usd), backgroundColor: '#3B82F6', borderRadius: 2, order: 3 },
              { label: 'Facturado Neto Post-NC', data: serieOp.map(r => r.fac_usd), backgroundColor: '#059669', borderRadius: 2, order: 2 },
              { label: '% Fact. / Pedido USD', type: 'line', yAxisID: 'y1', data: serieOp.map(r => r.efec_ped_fac_usd_pct), borderColor: '#B45309', backgroundColor: '#F59E0B', borderWidth: 2, pointRadius: 3, tension: 0.25, order: 1 }
            ]
          },
          options: {
            responsive: true, maintainAspectRatio: false, onClick: onClickOp, interaction: { mode: 'index', intersect: false },
            plugins: {
              legend: { position: 'top', labels: { boxWidth: 11, font: { size: 11 } } },
              tooltip: {
                callbacks: {
                  label: ctx => ctx.dataset.yAxisID === 'y1' ? `${ctx.dataset.label}: ${ctx.parsed.y}%` : `${ctx.dataset.label}: ${fmtUSD0(ctx.parsed.y)}`,
                  afterBody: (items) => { const r = serieOp[items[0].dataIndex]; return r ? [`Ratio Venta Real / Cotizado: ${r.conv_fac_usd_pct}%`] : ''; }
                }
              }
            },
            scales: { y: { beginAtZero: true, ticks: { callback: v => fmtUSDk(v) } }, y1: { position: 'right', beginAtZero: true, max: 100, grid: { drawOnChartArea: false }, ticks: { callback: v => v + '%' } } }
          }
        });
        return;
      }

      const serie = [...(lastData.estado_15d.cohorte || [])].sort((a, b) => String(a.Clave_Tiempo).localeCompare(String(b.Clave_Tiempo)));
      const labels = serie.map(r => esMes ? labelMesCorto(r.Clave_Tiempo) : r.Clave_Tiempo.slice(5));
      const onClickBarra = (evt, elems) => { if (!elems.length) return; const r = serie[elems[0].index]; if (r) seleccionarDiaCalendario(r.Clave_Tiempo); };

      document.getElementById('titulo-embudo-dia').textContent = modoEmbudoDia === 'flujo'
        ? `Embudo Cohorte por ${unidad}: Cotizadas -> Con Pedido -> Facturadas (de esas cotizaciones)`
        : `Estado 15 Dias por ${unidad}: Aprob. Mismo Dia / Dias Post. / Vigentes / Vencidas`;
      document.getElementById('sub-emb-cant').textContent = `Embudo por ${unidad} - Cantidad (Documentos)`;
      document.getElementById('sub-emb-usd').textContent = `Embudo por ${unidad} - Valorizado (USD)`;

      if (modoEmbudoDia === 'flujo') {
        renderChart('chartEmbudoDiaCant', {
          type: 'bar',
          data: {
            labels,
            datasets: [
              { label: 'Cotizadas', data: serie.map(r => r.Cot_Creadas), backgroundColor: '#CBD5E1', borderRadius: 2, order: 4 },
              { label: 'Con Pedido', data: serie.map(r => r.Total_Con_Pedido), backgroundColor: '#3B82F6', borderRadius: 2, order: 3 },
              { label: 'Facturadas', data: serie.map(r => r.Total_Facturadas), backgroundColor: '#059669', borderRadius: 2, order: 2 },
              { label: '% Conv. Factura', type: 'line', yAxisID: 'y1', data: serie.map(r => r.Conv_Factura_Pct), borderColor: '#B45309', backgroundColor: '#F59E0B', borderWidth: 2, pointRadius: 3, tension: 0.25, order: 1 }
            ]
          },
          options: {
            responsive: true, maintainAspectRatio: false, onClick: onClickBarra, interaction: { mode: 'index', intersect: false },
            plugins: { legend: { position: 'top', labels: { boxWidth: 11, font: { size: 11 } } } },
            scales: { y: { beginAtZero: true }, y1: { position: 'right', beginAtZero: true, max: 100, grid: { drawOnChartArea: false }, ticks: { callback: v => v + '%' } } }
          }
        });

        renderChart('chartEmbudoDiaUsd', {
          type: 'bar',
          data: {
            labels,
            datasets: [
              { label: 'Cotizado USD', data: serie.map(r => r.Monto_Cot_USD), backgroundColor: '#CBD5E1', borderRadius: 2, order: 4 },
              { label: 'Con Pedido USD', data: serie.map(r => r.USD_Con_Pedido), backgroundColor: '#3B82F6', borderRadius: 2, order: 3 },
              { label: 'Facturado USD', data: serie.map(r => r.USD_Facturado_Cot), backgroundColor: '#059669', borderRadius: 2, order: 2 },
              { label: '% Conv. USD', type: 'line', yAxisID: 'y1', data: serie.map(r => r.Conv_USD_Pct), borderColor: '#B45309', backgroundColor: '#F59E0B', borderWidth: 2, pointRadius: 3, tension: 0.25, order: 1 }
            ]
          },
          options: {
            responsive: true, maintainAspectRatio: false, onClick: onClickBarra, interaction: { mode: 'index', intersect: false },
            plugins: {
              legend: { position: 'top', labels: { boxWidth: 11, font: { size: 11 } } },
              tooltip: { callbacks: { label: ctx => ctx.dataset.yAxisID === 'y1' ? `${ctx.dataset.label}: ${ctx.parsed.y}%` : `${ctx.dataset.label}: ${fmtUSD0(ctx.parsed.y)}` } }
            },
            scales: { y: { beginAtZero: true, ticks: { callback: v => fmtUSDk(v) } }, y1: { position: 'right', beginAtZero: true, max: 100, grid: { drawOnChartArea: false }, ticks: { callback: v => v + '%' } } }
          }
        });
      } else {
        renderChart('chartEmbudoDiaCant', {
          type: 'bar',
          data: {
            labels,
            datasets: [
              { label: 'Aprob. Mismo Dia (D0)', data: serie.map(r => r.Aprob_Mismo_Dia), backgroundColor: '#1D4ED8', stack: 'st', order: 2 },
              { label: 'Aprob. Dias Post.', data: serie.map(r => r.Aprob_Posterior), backgroundColor: '#6366F1', stack: 'st', order: 2 },
              { label: 'Vigentes (<=15d)', data: serie.map(r => r.Vigentes_15d), backgroundColor: '#38BDF8', stack: 'st', order: 2 },
              { label: 'Vencidas (>15d)', data: serie.map(r => r.Vencidas_15d), backgroundColor: '#EF4444', stack: 'st', order: 2 },
              { label: 'Facturadas (Linea)', type: 'line', data: serie.map(r => r.Total_Facturadas), borderColor: '#059669', backgroundColor: '#059669', borderWidth: 2.5, pointRadius: 3, tension: 0.25, order: 1 }
            ]
          },
          options: {
            responsive: true, maintainAspectRatio: false, onClick: onClickBarra, interaction: { mode: 'index', intersect: false },
            plugins: { legend: { position: 'top', labels: { boxWidth: 11, font: { size: 10 } } } },
            scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true } }
          }
        });

        renderChart('chartEmbudoDiaUsd', {
          type: 'bar',
          data: {
            labels,
            datasets: [
              { label: 'USD Aprob. D0', data: serie.map(r => r.USD_Aprob_Mismo_Dia), backgroundColor: '#1D4ED8', stack: 'st', order: 2 },
              { label: 'USD Aprob. Post.', data: serie.map(r => r.USD_Aprob_Posterior), backgroundColor: '#6366F1', stack: 'st', order: 2 },
              { label: 'USD Vigentes (<=15d)', data: serie.map(r => r.USD_Vigentes_15d), backgroundColor: '#38BDF8', stack: 'st', order: 2 },
              { label: 'USD Vencidas (>15d)', data: serie.map(r => r.USD_Vencidas_15d), backgroundColor: '#EF4444', stack: 'st', order: 2 },
              { label: 'USD Facturado (Linea)', type: 'line', data: serie.map(r => r.USD_Facturado_Cot), borderColor: '#059669', backgroundColor: '#059669', borderWidth: 2.5, pointRadius: 3, tension: 0.25, order: 1 }
            ]
          },
          options: {
            responsive: true, maintainAspectRatio: false, onClick: onClickBarra, interaction: { mode: 'index', intersect: false },
            plugins: {
              legend: { position: 'top', labels: { boxWidth: 11, font: { size: 10 } } },
              tooltip: { callbacks: { label: ctx => `${ctx.dataset.label}: ${fmtUSD0(ctx.parsed.y)}` } }
            },
            scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true, ticks: { callback: v => fmtUSDk(v) } } }
          }
        });
      }
    }

    // VISTA CONTROL 15 DIAS Y BALAS
    function renderEstado15d() {
      if (!lastData || !lastData.estado_15d) return;
      const e = lastData.estado_15d, s = e.semaforo || {}, esMes = lastData.es_multimes;

      document.getElementById('badge-corte-15d').textContent = `Corte antiguedad: ${e.fecha_corte} | Vigencia: ${e.dias_vigencia} dias`;
      document.getElementById('th-coh-tiempo').textContent = esMes ? 'Mes Creacion' : 'Dia Creacion';
      document.getElementById('th-ges-tiempo').textContent = esMes ? 'Mes Aprobacion' : 'Dia Aprobacion';
      document.getElementById('btn-balas-tiempo').textContent = esMes ? 'Por Mes' : 'Por Dia del Mes';

      document.getElementById('sem-crit-docs').textContent = fmtInt(s.critico_docs); document.getElementById('sem-crit-usd').textContent = fmtUSD0(s.critico_usd);
      document.getElementById('sem-prio-docs').textContent = fmtInt(s.prioritario_docs); document.getElementById('sem-prio-usd').textContent = fmtUSD0(s.prioritario_usd);
      document.getElementById('sem-norm-docs').textContent = fmtInt(s.normal_docs); document.getElementById('sem-norm-usd').textContent = fmtUSD0(s.normal_usd);
      document.getElementById('sem-venc-docs').textContent = fmtInt(s.vencidas_docs); document.getElementById('sem-venc-usd').textContent = fmtUSD0(s.vencidas_usd);

      const coh = e.cohorte || [];
      let tc = { cre: 0, d0: 0, post: 0, ped: 0, fac: 0, vig: 0, ven: 0, mcot: 0, mfac: 0 };
      const rowsCoh = coh.map(r => {
        tc.cre += r.Cot_Creadas || 0; tc.d0 += r.Aprob_Mismo_Dia || 0; tc.post += r.Aprob_Posterior || 0;
        tc.ped += r.Total_Con_Pedido || 0; tc.fac += r.Total_Facturadas || 0; tc.vig += r.Vigentes_15d || 0;
        tc.ven += r.Vencidas_15d || 0; tc.mcot += r.Monto_Cot_USD || 0; tc.mfac += r.USD_Facturado_Cot || 0;
        const isSel = fechaFiltro === r.Clave_Tiempo;
        const etq = esMes ? labelMesCorto(r.Clave_Tiempo) : r.Clave_Tiempo;
        return `<tr onclick="seleccionarDiaCalendario('${escHtml(r.Clave_Tiempo)}')" class="cursor-pointer hover:bg-blue-50 ${isSel ? 'bg-blue-100 font-semibold' : ''}">
          <td class="px-2.5 py-2 font-mono font-semibold text-blue-900 whitespace-nowrap">${escHtml(etq)}</td>
          <td class="px-2.5 py-2 text-right font-bold">${fmtInt(r.Cot_Creadas)}</td>
          <td class="px-2.5 py-2 text-right text-blue-800 font-semibold">${fmtInt(r.Aprob_Mismo_Dia)}</td>
          <td class="px-2.5 py-2 text-right text-indigo-700 font-semibold">${fmtInt(r.Aprob_Posterior)}</td>
          <td class="px-2.5 py-2 text-right text-emerald-700 font-bold">${fmtInt(r.Total_Facturadas)}</td>
          <td class="px-2.5 py-2 text-right text-sky-700">${fmtInt(r.Vigentes_15d)}</td>
          <td class="px-2.5 py-2 text-right text-red-700 font-semibold">${fmtInt(r.Vencidas_15d)}</td>
          <td class="px-2.5 py-2 text-right whitespace-nowrap">${fmtUSD0(r.Monto_Cot_USD)}</td>
          <td class="px-2.5 py-2 text-right text-emerald-700 font-semibold whitespace-nowrap">${fmtUSD0(r.USD_Facturado_Cot)}</td>
          <td class="px-2.5 py-2 text-right">${r.Conv_Mismo_Dia_Pct}%</td>
          <td class="px-2.5 py-2 text-right font-semibold">${r.Conv_Pedido_Pct}%</td>
          <td class="px-2.5 py-2 text-right font-bold text-emerald-700">${r.Conv_Factura_Pct}%</td>
        </tr>`;
      });
      if (coh.length > 0) {
        rowsCoh.push(`<tr class="bg-slate-900 text-white font-bold">
          <td class="px-2.5 py-2">TOTAL</td>
          <td class="px-2.5 py-2 text-right">${fmtInt(tc.cre)}</td><td class="px-2.5 py-2 text-right">${fmtInt(tc.d0)}</td>
          <td class="px-2.5 py-2 text-right">${fmtInt(tc.post)}</td><td class="px-2.5 py-2 text-right text-emerald-400">${fmtInt(tc.fac)}</td>
          <td class="px-2.5 py-2 text-right">${fmtInt(tc.vig)}</td><td class="px-2.5 py-2 text-right text-red-300">${fmtInt(tc.ven)}</td>
          <td class="px-2.5 py-2 text-right">${fmtUSD0(tc.mcot)}</td><td class="px-2.5 py-2 text-right text-emerald-400">${fmtUSD0(tc.mfac)}</td>
          <td class="px-2.5 py-2 text-right">${tc.cre ? (tc.d0 / tc.cre * 100).toFixed(1) : '0.0'}%</td>
          <td class="px-2.5 py-2 text-right">${tc.cre ? (tc.ped / tc.cre * 100).toFixed(1) : '0.0'}%</td>
          <td class="px-2.5 py-2 text-right text-emerald-400">${tc.cre ? (tc.fac / tc.cre * 100).toFixed(1) : '0.0'}%</td>
        </tr>`);
      }
      document.getElementById('tbody-cohorte').innerHTML = rowsCoh.join('') || '<tr><td colspan="12" class="p-4 text-center text-slate-500">Sin cotizaciones.</td></tr>';

      const gest = e.gestion || [];
      let tg = { tot: 0, d0: 0, arr: 0, dir: 0, fac: 0, u0: 0, uarr: 0, udir: 0, uped: 0, uneto: 0 };
      const rowsGest = gest.map(r => {
        tg.tot += r.Total_Pedidos || 0; tg.d0 += r.Ped_Cot_Mismo_Dia || 0; tg.arr += r.Ped_Cot_Arrastre || 0;
        tg.dir += r.Ped_Directo || 0; tg.fac += r.Pedidos_Facturados || 0; tg.u0 += r.USD_Cot_Mismo_Dia || 0;
        tg.uarr += r.USD_Cot_Arrastre || 0; tg.udir += r.USD_Directo || 0; tg.uped += r.Monto_Ped_USD || 0; tg.uneto += r.Monto_Neto_USD || 0;
        const isSel = fechaFiltro === r.Clave_Tiempo;
        const etq = esMes ? labelMesCorto(r.Clave_Tiempo) : r.Clave_Tiempo;
        return `<tr onclick="seleccionarDiaCalendario('${escHtml(r.Clave_Tiempo)}')" class="cursor-pointer hover:bg-blue-50 ${isSel ? 'bg-blue-100 font-semibold' : ''}">
          <td class="px-2.5 py-2 font-mono font-semibold text-blue-900 whitespace-nowrap">${escHtml(etq)}</td>
          <td class="px-2.5 py-2 text-right font-bold">${fmtInt(r.Total_Pedidos)}</td>
          <td class="px-2.5 py-2 text-right text-blue-800 font-semibold">${fmtInt(r.Ped_Cot_Mismo_Dia)}</td>
          <td class="px-2.5 py-2 text-right text-indigo-700 font-semibold">${fmtInt(r.Ped_Cot_Arrastre)}</td>
          <td class="px-2.5 py-2 text-right text-slate-600">${fmtInt(r.Ped_Directo)}</td>
          <td class="px-2.5 py-2 text-right text-emerald-700 font-bold">${fmtInt(r.Pedidos_Facturados)}</td>
          <td class="px-2.5 py-2 text-right whitespace-nowrap">${fmtUSD0(r.USD_Cot_Mismo_Dia)}</td>
          <td class="px-2.5 py-2 text-right text-indigo-700 whitespace-nowrap">${fmtUSD0(r.USD_Cot_Arrastre)}</td>
          <td class="px-2.5 py-2 text-right text-slate-600 whitespace-nowrap">${fmtUSD0(r.USD_Directo)}</td>
          <td class="px-2.5 py-2 text-right font-semibold whitespace-nowrap">${fmtUSD0(r.Monto_Ped_USD)}</td>
          <td class="px-2.5 py-2 text-right text-emerald-700 font-bold whitespace-nowrap">${fmtUSD0(r.Monto_Neto_USD)}</td>
        </tr>`;
      });
      if (gest.length > 0) {
        rowsGest.push(`<tr class="bg-slate-900 text-white font-bold">
          <td class="px-2.5 py-2">TOTAL</td>
          <td class="px-2.5 py-2 text-right">${fmtInt(tg.tot)}</td><td class="px-2.5 py-2 text-right">${fmtInt(tg.d0)}</td>
          <td class="px-2.5 py-2 text-right text-indigo-300">${fmtInt(tg.arr)}</td><td class="px-2.5 py-2 text-right">${fmtInt(tg.dir)}</td>
          <td class="px-2.5 py-2 text-right text-emerald-400">${fmtInt(tg.fac)}</td><td class="px-2.5 py-2 text-right">${fmtUSD0(tg.u0)}</td>
          <td class="px-2.5 py-2 text-right text-indigo-300">${fmtUSD0(tg.uarr)}</td><td class="px-2.5 py-2 text-right">${fmtUSD0(tg.udir)}</td>
          <td class="px-2.5 py-2 text-right">${fmtUSD0(tg.uped)}</td><td class="px-2.5 py-2 text-right text-emerald-400">${fmtUSD0(tg.uneto)}</td>
        </tr>`);
      }
      document.getElementById('tbody-gestion').innerHTML = rowsGest.join('') || '<tr><td colspan="11" class="p-4 text-center text-slate-500">Sin pedidos.</td></tr>';

      renderTablaPorVencer();
      renderGraficosBalas();
    }

    function renderTablaPorVencer() {
      if (!lastData || !lastData.estado_15d) return;
      const semF = document.getElementById('f-sem-cartera').value;
      const q = (document.getElementById('f-buscar-cartera').value || '').toLowerCase().trim();
      const rows = (lastData.estado_15d.por_vencer || []).filter(r => (!semF || r.Semaforo === semF) && (!q || `${r.Nro_Cotizacion} ${r.Asesor || ''} ${r.Usuario_Creador || ''} ${r.Cotizador_Nombre || ''} ${r.Cliente || ''}`.toLowerCase().includes(q)));
      document.getElementById('tbody-por-vencer').innerHTML = rows.map(r => `
        <tr class="group hover:bg-blue-50/70">
          <td class="px-2.5 py-2 font-mono font-bold text-slate-900 whitespace-nowrap">${escHtml(r.Nro_Cotizacion)}</td>
          <td class="px-2.5 py-2 font-mono text-slate-600 whitespace-nowrap">${escHtml(r.Dia_Cot)}</td>
          <td class="px-2.5 py-2 text-center whitespace-nowrap">${r.Dias_Antiguedad} d</td>
          <td class="px-2.5 py-2 text-center font-bold whitespace-nowrap ${r.Dias_Restantes <= 2 ? 'text-red-700' : (r.Dias_Restantes <= 7 ? 'text-amber-700' : 'text-blue-700')}">${r.Dias_Restantes} d</td>
          <td class="px-2.5 py-2 text-center">${badgeEstatus(r.Semaforo)}</td>
          <td class="px-2.5 py-2 whitespace-nowrap">${escHtml(r.Asesor || '')} <span class="text-[10px] text-slate-400">(${escHtml(r.Zona || '')})</span></td>
          <td class="px-2.5 py-2 text-blue-800 font-medium whitespace-nowrap">${escHtml(r.Cotizador_Nombre || r.Usuario_Creador || '-')}</td>
          <td class="px-2.5 py-2 truncate max-w-[260px]" title="${escHtml(r.Cliente || '')}">${escHtml(r.Cliente || '')}</td>
          <td class="px-2.5 py-2 text-right font-bold whitespace-nowrap">${fmtUSD(r.Monto_Cot_USD)}</td>
          <td class="px-2.5 py-2 text-center sticky-col-r bg-white group-hover:bg-blue-50 whitespace-nowrap"><button onclick="abrirCotizacionComoDocumento('${escHtml(r.Nro_Cotizacion)}')" class="bg-blue-700 hover:bg-blue-600 text-white px-2.5 py-1 rounded text-[11px] font-semibold">Ver doc</button></td>
        </tr>`).join('') || '<tr><td colspan="10" class="p-4 text-center text-slate-500">Sin cotizaciones vigentes abiertas.</td></tr>';
    }

    function renderGraficosBalas() {
      if (!lastData || !lastData.estado_15d) return;
      const e = lastData.estado_15d, esMes = lastData.es_multimes, esOp = modoBalas === 'operativo';
      let rows = [], etiquetaDim = '';

      if (dimBalas === 'asesor') {
        rows = (esOp ? e.balas_op_asesor : e.balas_asesor) || [];
        etiquetaDim = fechaFiltro ? `Por Asesor (${fechaFiltro})` : 'Por Asesor';
      } else if (dimBalas === 'usuario') {
        rows = (esOp ? e.balas_op_usuario : e.balas_usuario) || [];
        etiquetaDim = fechaFiltro ? `Por Cotizador (${fechaFiltro})` : 'Por Cotizador';
      } else {
        rows = (esOp ? e.balas_op_tiempo : e.balas_tiempo) || [];
        etiquetaDim = esMes ? 'Por Mes' : 'Por Dia del Mes';
      }

      document.getElementById('subtitulo-balas').textContent = esOp
        ? 'Modo Venta Real: Barra gris = Cotizado | Barra azul = Pedidos Aprobados (Mismo Dia + Arrastre + Directos) | Bala verde = Facturado Neto Post-NC'
        : 'Modo Cohorte Cotizaciones: Barra gris = Cotizado (100%) | Barra azul = Con Pedido de esas cotiz. | Bala verde = Facturado de esas cotiz.';

      const tagModo = esOp ? 'Venta Real' : 'Cohorte';
      document.getElementById('titulo-bala-cant').textContent = `Grafico de Balas [${tagModo}] - Cantidad (${etiquetaDim})`;
      document.getElementById('titulo-bala-usd').textContent = `Grafico de Balas [${tagModo}] - Valorizado USD (${etiquetaDim})`;

      const totCotD = rows.reduce((s, r) => s + (r.cot_docs || 0), 0), totPedD = rows.reduce((s, r) => s + (r.ped_docs || 0), 0), totFacD = rows.reduce((s, r) => s + (r.fac_docs || 0), 0);
      const totCotU = rows.reduce((s, r) => s + (r.cot_usd || 0), 0), totPedU = rows.reduce((s, r) => s + (r.ped_usd || 0), 0), totFacU = rows.reduce((s, r) => s + (r.fac_usd || 0), 0);
      const pctPedD = totCotD ? (totPedD / totCotD * 100) : 0, pctFacD = totCotD ? (totFacD / totCotD * 100) : 0;
      const pctPedU = totCotU ? (totPedU / totCotU * 100) : 0, pctFacU = totCotU ? (totFacU / totCotU * 100) : 0;

      document.getElementById('bala-glob-cant-pct').textContent = esOp
        ? `Fact./Cotiz.: ${pctFacD.toFixed(1)}% | Fact./Ped.: ${totPedD ? (totFacD / totPedD * 100).toFixed(1) : '0.0'}%`
        : `Facturado: ${pctFacD.toFixed(1)}% | Pedido: ${pctPedD.toFixed(1)}%`;
      document.getElementById('bala-glob-cant-ped').style.width = `${Math.min(100, pctPedD)}%`;
      document.getElementById('bala-glob-cant-fac').style.width = `${Math.min(100, pctFacD)}%`;
      document.getElementById('bala-glob-cant-det').innerHTML = `<span>Cotizaciones: <strong>${fmtInt(totCotD)}</strong></span><span class="text-blue-700">${esOp ? 'Pedidos Totales' : 'Con Pedido'}: <strong>${fmtInt(totPedD)}</strong></span><span class="text-emerald-700">${esOp ? 'Ped. Facturados' : 'Facturadas'}: <strong>${fmtInt(totFacD)}</strong></span>`;

      document.getElementById('bala-glob-usd-pct').textContent = esOp
        ? `Venta/Cotiz.: ${pctFacU.toFixed(1)}% | Fact./Ped.: ${totPedU ? (totFacU / totPedU * 100).toFixed(1) : '0.0'}%`
        : `Facturado: ${pctFacU.toFixed(1)}% | Pedido: ${pctPedU.toFixed(1)}%`;
      document.getElementById('bala-glob-usd-ped').style.width = `${Math.min(100, pctPedU)}%`;
      document.getElementById('bala-glob-usd-fac').style.width = `${Math.min(100, pctFacU)}%`;
      document.getElementById('bala-glob-usd-det').innerHTML = `<span>Cotizado: <strong>${fmtUSD0(totCotU)}</strong></span><span class="text-blue-700">${esOp ? 'Pedidos Totales' : 'Con Pedido'}: <strong>${fmtUSD0(totPedU)}</strong></span><span class="text-emerald-700">${esOp ? 'Facturado Neto' : 'Facturado'}: <strong>${fmtUSD0(totFacU)}</strong></span>`;

      const hPx = Math.max(300, Math.min(860, rows.length * 32 + 70));
      document.getElementById('wrap-chart-balas-cant').style.height = hPx + 'px';
      document.getElementById('wrap-chart-balas-usd').style.height = hPx + 'px';
      const labels = rows.map(r => dimBalas !== 'tiempo' ? r.label : (esMes ? labelMesCorto(r.label) : r.label.slice(5)));

      renderChart('chartBalasCant', {
        type: 'bar',
        data: {
          labels,
          datasets: [
            { label: esOp ? 'Cotizaciones Creadas' : 'Cotizadas (Universo)', data: rows.map(r => r.cot_docs), backgroundColor: '#CBD5E1', borderColor: '#94A3B8', borderWidth: 1, barPercentage: 0.86, categoryPercentage: 0.82, grouped: false, order: 3 },
            { label: esOp ? 'Pedidos Totales (D0+Arr.+Dir.)' : 'Con Pedido', data: rows.map(r => r.ped_docs), backgroundColor: '#60A5FA', barPercentage: 0.56, categoryPercentage: 0.82, grouped: false, order: 2 },
            { label: esOp ? 'Pedidos Facturados' : 'Facturadas', data: rows.map(r => r.fac_docs), backgroundColor: '#059669', barPercentage: 0.30, categoryPercentage: 0.82, grouped: false, order: 1 }
          ]
        },
        options: {
          indexAxis: 'y', responsive: true, maintainAspectRatio: false, interaction: { mode: 'index', intersect: false },
          plugins: {
            legend: { position: 'top', labels: { boxWidth: 12, font: { size: 11 } } },
            tooltip: {
              callbacks: {
                afterBody: (items) => {
                  const r = rows[items[0].dataIndex];
                  if (!r) return '';
                  return esOp
                    ? [`Ratio Ped./Cotiz.: ${r.conv_ped_docs_pct}%`, `Ratio Fact./Cotiz.: ${r.conv_fac_docs_pct}%`, `Cierre Fact./Ped.: ${r.efec_ped_fac_docs_pct}%`]
                    : [`Conv. Pedido: ${r.conv_ped_docs_pct}%`, `Conv. Factura: ${r.conv_fac_docs_pct}%`];
                }
              }
            }
          },
          scales: { x: { beginAtZero: true, stacked: false, grid: { color: '#F1F5F9' } }, y: { stacked: false, grid: { display: false }, ticks: { font: { size: 11 } } } }
        }
      });

      renderChart('chartBalasUsd', {
        type: 'bar',
        data: {
          labels,
          datasets: [
            { label: 'Monto Cotizado USD', data: rows.map(r => r.cot_usd), backgroundColor: '#CBD5E1', borderColor: '#94A3B8', borderWidth: 1, barPercentage: 0.86, categoryPercentage: 0.82, grouped: false, order: 3 },
            { label: esOp ? 'Pedidos Totales USD' : 'Monto Con Pedido USD', data: rows.map(r => r.ped_usd), backgroundColor: '#60A5FA', barPercentage: 0.56, categoryPercentage: 0.82, grouped: false, order: 2 },
            { label: esOp ? 'Facturado Neto Post-NC' : 'Monto Facturado USD', data: rows.map(r => r.fac_usd), backgroundColor: '#059669', barPercentage: 0.30, categoryPercentage: 0.82, grouped: false, order: 1 }
          ]
        },
        options: {
          indexAxis: 'y', responsive: true, maintainAspectRatio: false, interaction: { mode: 'index', intersect: false },
          plugins: {
            legend: { position: 'top', labels: { boxWidth: 12, font: { size: 11 } } },
            tooltip: {
              callbacks: {
                label: (ctx) => `${ctx.dataset.label}: ${fmtUSD0(ctx.parsed.x)}`,
                afterBody: (items) => {
                  const r = rows[items[0].dataIndex];
                  if (!r) return '';
                  return esOp
                    ? [`Ratio Ped./Cotiz. USD: ${r.conv_ped_usd_pct}%`, `Ratio Venta Real/Cotiz.: ${r.conv_fac_usd_pct}%`, `Cierre Fact./Ped. USD: ${r.efec_ped_fac_usd_pct}%`]
                    : [`Conv. Pedido USD: ${r.conv_ped_usd_pct}%`, `Conv. Factura USD: ${r.conv_fac_usd_pct}%`];
                }
              }
            }
          },
          scales: { x: { beginAtZero: true, stacked: false, grid: { color: '#F1F5F9' }, ticks: { callback: (v) => fmtUSDk(v) } }, y: { stacked: false, grid: { display: false }, ticks: { font: { size: 11 } } } }
        }
      });
    }

    // VISTA EVOLUCION HISTORICA
    async function cargarHistorico(forzar = false) {
      const qs = new URLSearchParams({
        ubi: document.getElementById('f-ubi').value,
        zona: document.getElementById('f-zona').value,
        estado_asesor: document.getElementById('f-estado-ase').value,
        linea: document.getElementById('f-linea').value,
        asesor: document.getElementById('f-asesor').value,
        usuario: document.getElementById('f-usuario').value
      }).toString();

      if (!forzar && lastHistorico && lastHistQuery === qs) {
        renderVistaHistorico();
        return;
      }
      const res = await fetch('/api/historico?' + qs);
      const data = await res.json();
      if (data.error) { mostrarAlerta(data.error, true); return; }
      lastHistorico = data;
      lastHistQuery = qs;
      renderVistaHistorico();
    }

    function renderVistaHistorico() {
      if (!lastHistorico) return;
      const hk = lastHistorico.kpis || {}, series = lastHistorico.series || [];
      document.getElementById('hkpi-tot-cot').textContent = fmtUSD0(hk.tot_cotizado_usd);
      document.getElementById('hkpi-prom-cot').textContent = `Prom. mensual: ${fmtUSD0(hk.prom_mensual_cot_usd)}`;
      document.getElementById('hkpi-tot-neto').textContent = fmtUSD0(hk.tot_neto_usd);
      document.getElementById('hkpi-prom-neto').textContent = `Prom. mensual: ${fmtUSD0(hk.prom_mensual_neto_usd)}`;
      document.getElementById('hkpi-docs').textContent = `${fmtInt(hk.tot_cot_docs)} / ${fmtInt(hk.tot_ped_docs)}`;
      document.getElementById('hkpi-meses').textContent = `Cotizaciones / Pedidos (${hk.meses_cargados || 0} meses)`;
      document.getElementById('hkpi-mejor-mes').textContent = hk.mejor_mes || '-';
      document.getElementById('hkpi-mejor-usd').textContent = fmtUSD0(hk.mejor_mes_usd);

      const vMom = hk.ultimo_var_mom_pct, elVar = document.getElementById('hkpi-var-mom');
      if (vMom !== null && vMom !== undefined) {
        elVar.textContent = `${vMom >= 0 ? '+' : ''}${vMom}%`;
        elVar.className = `text-2xl font-bold mt-1 ${vMom >= 0 ? 'text-emerald-700' : 'text-red-700'}`;
      } else {
        elVar.textContent = 'N/D';
        elVar.className = 'text-2xl font-bold text-slate-900 mt-1';
      }
      document.getElementById('hkpi-ultimo-mes').textContent = `Ultimo mes: ${hk.ultimo_mes || '-'}`;

      document.getElementById('tbody-historico').innerHTML = [...series].reverse().map(r => {
        const vc = (r.var_mom_pct !== null && r.var_mom_pct !== undefined)
          ? `<span class="font-semibold ${r.var_mom_pct >= 0 ? 'text-emerald-700' : 'text-red-700'}">${r.var_mom_pct >= 0 ? '+' : ''}${r.var_mom_pct}%</span>`
          : '<span class="text-slate-400">-</span>';
        return `<tr onclick="irAPeriodoMes('${escHtml(r.periodo_key)}')" class="cursor-pointer hover:bg-blue-50">
          <td class="px-2.5 py-2 font-mono font-bold text-blue-900 whitespace-nowrap">${escHtml(r.mes)}</td>
          <td class="px-2.5 py-2 text-right">${fmtInt(r.cot_docs)}</td>
          <td class="px-2.5 py-2 text-right font-semibold whitespace-nowrap">${fmtUSD0(r.monto_cotizado_usd)}</td>
          <td class="px-2.5 py-2 text-right text-slate-600 whitespace-nowrap">${fmtUSD(r.ticket_prom_usd)}</td>
          <td class="px-2.5 py-2 text-right font-semibold">${r.conv_cot_pct}%</td>
          <td class="px-2.5 py-2 text-right">${fmtInt(r.ped_docs)}</td>
          <td class="px-2.5 py-2 text-right whitespace-nowrap">${fmtUSD0(r.monto_pedido_usd)}</td>
          <td class="px-2.5 py-2 text-right text-blue-800 whitespace-nowrap">${fmtUSD0(r.monto_facturado_bruto_usd)}</td>
          <td class="px-2.5 py-2 text-right text-red-700 whitespace-nowrap">${fmtUSD0(r.monto_nc_usd)}</td>
          <td class="px-2.5 py-2 text-right font-bold text-emerald-700 whitespace-nowrap">${fmtUSD0(r.monto_neto_post_nc_usd)}</td>
          <td class="px-2.5 py-2 text-right whitespace-nowrap">${vc}</td>
        </tr>`;
      }).join('') || '<tr><td colspan="11" class="p-4 text-center text-slate-500">Sin datos historicos.</td></tr>';

      renderChart('chartHistMontos', {
        type: 'bar',
        data: {
          labels: series.map(x => x.mes),
          datasets: [
            { label: 'Cotizado USD', data: series.map(x => x.monto_cotizado_usd), backgroundColor: '#94A3B8' },
            { label: 'Pedido USD', data: series.map(x => x.monto_pedido_usd), backgroundColor: '#3B82F6' },
            { label: 'Facturado Neto Post-NC', data: series.map(x => x.monto_neto_post_nc_usd), backgroundColor: '#059669' }
          ]
        },
        options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true, ticks: { callback: v => fmtUSDk(v) } } } }
      });

      renderChart('chartHistDocs', {
        type: 'line',
        data: {
          labels: series.map(x => x.mes),
          datasets: [
            { label: 'Cotizaciones', data: series.map(x => x.cot_docs), borderColor: '#1E40AF', backgroundColor: '#DBEAFE', tension: 0.25, yAxisID: 'y' },
            { label: 'Pedidos', data: series.map(x => x.ped_docs), borderColor: '#059669', backgroundColor: '#D1FAE5', tension: 0.25, yAxisID: 'y' },
            { label: '% Conv. Cot USD', data: series.map(x => x.conv_cot_pct), borderColor: '#D97706', borderDash: [5, 5], tension: 0.25, yAxisID: 'y1' }
          ]
        },
        options: {
          responsive: true, maintainAspectRatio: false,
          scales: { y: { beginAtZero: true, position: 'left' }, y1: { beginAtZero: true, position: 'right', grid: { drawOnChartArea: false }, ticks: { callback: v => v + '%' } } }
        }
      });
    }

    // CALENDARIO Y MATRICES
    function heatClass(val, maxVal) {
      if (!val || val <= 0 || !maxVal) return 'text-slate-300';
      const r = val / maxVal;
      if (r >= 0.7) return 'bg-blue-700 text-white font-bold';
      if (r >= 0.4) return 'bg-blue-200 text-blue-950 font-semibold';
      if (r >= 0.15) return 'bg-blue-100 text-blue-900 font-medium';
      return 'bg-blue-50 text-slate-800';
    }

    function renderCalendario() {
      if (!lastData) return;
      const calMap = lastData.calendario || {}, picker = document.getElementById('cal-mes-picker');
      let targetYm = '';
      if (/^\d{4}_\d{2}$/.test(lastData.periodo)) {
        targetYm = lastData.periodo.replace('_', '-');
        picker.classList.add('hidden');
      } else {
        const mesesDisp = (lastData.filtros && lastData.filtros.meses) || [];
        picker.classList.remove('hidden');
        if (picker.dataset.periodo !== lastData.periodo) {
          picker.innerHTML = mesesDisp.map(m => `<option value="${escHtml(m)}">${escHtml(m)}</option>`).join('');
          picker.dataset.periodo = lastData.periodo;
        }
        if (fechaFiltro && fechaFiltro.length >= 7 && mesesDisp.includes(fechaFiltro.slice(0, 7))) {
          picker.value = fechaFiltro.slice(0, 7);
        }
        targetYm = picker.value || mesesDisp[0] || '2026-11';
      }

      const [anioStr, mesStr] = targetYm.split('-'), anio = parseInt(anioStr, 10), mesIdx = parseInt(mesStr, 10) - 1;
      document.getElementById('cal-titulo').textContent = `Calendario de Cotizaciones - ${MESES_ES[mesIdx] || mesStr} ${anio}`;
      document.getElementById('cal-dia-badge').textContent = fechaFiltro ? `Filtro activo: ${fechaFiltro}` : 'Vista: Periodo completo';

      const primerDia = new Date(anio, mesIdx, 1), totalDias = new Date(anio, mesIdx + 1, 0).getDate(), offset = (primerDia.getDay() + 6) % 7;
      const cotsMes = Object.values(calMap).filter(x => x.dia.startsWith(targetYm)).map(x => x.cots || 0);
      const maxCots = Math.max(1, ...cotsMes);

      let cells = [];
      for (let i = 0; i < offset; i++) cells.push('<div class="min-h-[82px] rounded-lg bg-slate-50 border border-dashed border-slate-200"></div>');

      for (let d = 1; d <= totalDias; d++) {
        const dStr = `${anioStr}-${mesStr}-${String(d).padStart(2, '0')}`, info = calMap[dStr], activo = fechaFiltro === dStr;
        const cots = info ? info.cots : 0, mCot = info ? info.m_cot : 0, peds = info ? info.peds : 0;
        let bg = 'bg-white border-slate-200 hover:border-blue-400';
        if (activo) bg = 'bg-blue-600 text-white border-blue-700 ring-2 ring-blue-300';
        else if (cots > 0) { const r = cots / maxCots; bg = r >= 0.7 ? 'bg-blue-100 border-blue-300 hover:border-blue-500' : (r >= 0.3 ? 'bg-blue-50 border-blue-200 hover:border-blue-400' : 'bg-slate-50 border-slate-200 hover:border-blue-400'); }
        cells.push(`<button type="button" onclick="seleccionarDiaCalendario('${dStr}')" class="min-h-[82px] text-left rounded-lg border p-2 transition flex flex-col justify-between ${bg}">
          <div class="flex items-center justify-between w-full"><span class="text-xs font-bold ${activo ? 'text-white' : 'text-slate-700'}">${d}</span>${cots > 0 ? `<span class="text-[10px] font-bold px-1.5 py-0.5 rounded ${activo ? 'bg-white/20 text-white' : 'bg-blue-600 text-white'}">${fmtInt(cots)} cot</span>` : ''}</div>
          ${cots > 0 || peds > 0 ? `<div class="mt-1 space-y-0.5"><p class="text-xs font-bold ${activo ? 'text-white' : 'text-slate-900'}">${fmtUSD0(mCot)}</p><p class="text-[10px] ${activo ? 'text-blue-100' : 'text-emerald-700 font-semibold'}">${fmtInt(peds)} ped</p></div>` : `<p class="text-[10px] ${activo ? 'text-blue-100' : 'text-slate-300'}">Sin mov.</p>`}
        </button>`);
      }
      document.getElementById('cal-grid').innerHTML = cells.join('');
    }

    function renderMatricesCalendario() {
      if (!lastData) return;
      const q = (document.getElementById('cal-buscar-persona').value || '').toLowerCase().trim();
      const esAsesor = calDim === 'asesor', idxMet = calMetrica === 'cots' ? 0 : 1;
      const labelDim = esAsesor ? 'Asesor Comercial' : 'Cotizador (PreparadoPor)', labelMet = calMetrica === 'cots' ? 'Cant. Cotizaciones' : 'Monto Cotizado USD';
      document.getElementById('titulo-matriz-horas').textContent = `${labelMet} por Hora (07:00 - 20:00) - ${labelDim} ${fechaFiltro ? '(' + fechaFiltro + ')' : '(Periodo completo)'}`;

      const rawH = (esAsesor ? lastData.matriz_horas_asesor : lastData.matriz_horas_usuario) || [];
      const filasH = rawH.filter(r => !q || `${r.label} ${r.id} ${r.sub}`.toLowerCase().includes(q));
      let maxH = 0;
      filasH.forEach(r => HORAS_LAB.forEach(h => { const v = r.horas[String(h)] ? r.horas[String(h)][idxMet] : 0; if (v > maxH) maxH = v; }));

      document.getElementById('thead-matriz-horas').innerHTML = `<tr><th class="px-2.5 py-2 min-w-[190px] sticky left-0 bg-slate-900 z-20">${labelDim}</th>${HORAS_LAB.map(h => `<th class="p-1.5 text-center">${String(h).padStart(2, '0')}h</th>`).join('')}<th class="px-2.5 py-2 text-right bg-slate-950">Cots</th><th class="px-2.5 py-2 text-right bg-slate-950">Monto USD</th></tr>`;
      const totH = {}; HORAS_LAB.forEach(h => totH[h] = 0);
      let sumCotsH = 0, sumUsdH = 0;
      const htmlH = filasH.map(r => {
        sumCotsH += r.total_cots; sumUsdH += r.total_usd;
        const attr = esAsesor ? `data-val="${escHtml(r.label)}" onclick="seleccionarAsesor(this.dataset.val)"` : `data-val="${escHtml(r.id)}" onclick="seleccionarUsuario(this.dataset.val)"`;
        const celdas = HORAS_LAB.map(h => {
          const par = r.horas[String(h)], v = par ? par[idxMet] : 0; totH[h] += v;
          return `<td title="${par ? par[0] + ' cots | ' + fmtUSD(par[1]) : 'Sin actividad'}" class="p-1.5 text-center border-l border-slate-100 ${heatClass(v, maxH)}">${v > 0 ? (idxMet === 0 ? fmtInt(v) : fmtUSDk(v)) : '-'}</td>`;
        }).join('');
        return `<tr ${attr} class="cursor-pointer hover:bg-blue-50/70"><td class="px-2.5 py-1.5 font-medium text-blue-950 sticky left-0 bg-white border-r border-slate-200 whitespace-nowrap">${escHtml(r.label)} ${r.sub ? `<span class="text-[10px] text-slate-400">(${escHtml(r.sub)})</span>` : ''}</td>${celdas}<td class="px-2.5 py-1.5 text-right font-bold bg-slate-50 border-l border-slate-200">${fmtInt(r.total_cots)}</td><td class="px-2.5 py-1.5 text-right font-bold text-blue-900 bg-slate-50">${fmtUSD0(r.total_usd)}</td></tr>`;
      });
      if (filasH.length > 0) htmlH.push(`<tr class="bg-slate-900 text-white font-bold"><td class="px-2.5 py-2 sticky left-0 bg-slate-900">TOTAL FILTRADO</td>${HORAS_LAB.map(h => `<td class="p-1.5 text-center">${totH[h] > 0 ? (idxMet === 0 ? fmtInt(totH[h]) : fmtUSDk(totH[h])) : '-'}</td>`).join('')}<td class="px-2.5 py-2 text-right">${fmtInt(sumCotsH)}</td><td class="px-2.5 py-2 text-right text-emerald-400">${fmtUSD0(sumUsdH)}</td></tr>`);
      document.getElementById('tbody-matriz-horas').innerHTML = htmlH.join('') || '<tr><td colspan="17" class="p-4 text-center text-slate-500">Sin cotizaciones.</td></tr>';

      const rawT = (esAsesor ? lastData.matriz_tiempo_asesor : lastData.matriz_tiempo_usuario) || { modo: 'dia', eje: [], filas: [] };
      const esModoMes = rawT.modo === 'mes', ejeCols = rawT.eje || [];
      document.getElementById('titulo-matriz-dias').textContent = `${labelMet} por ${esModoMes ? 'Mes (YYYY-MM)' : 'Dia del Mes'} - ${labelDim}`;

      const filasD = (rawT.filas || []).filter(r => !q || `${r.label} ${r.id} ${r.sub}`.toLowerCase().includes(q));
      let maxD = 0;
      filasD.forEach(r => ejeCols.forEach(t => { const v = r.celdas[t] ? r.celdas[t][idxMet] : 0; if (v > maxD) maxD = v; }));

      document.getElementById('thead-matriz-dias').innerHTML = `<tr><th class="px-2.5 py-2 min-w-[190px] sticky left-0 bg-slate-900 z-20">${labelDim}</th>${ejeCols.map(t => `<th onclick="seleccionarDiaCalendario('${t}')" title="Clic para filtrar ${t}" class="p-1.5 text-center cursor-pointer hover:bg-blue-600 whitespace-nowrap ${fechaFiltro === t ? 'bg-blue-600 text-white' : ''}">${esModoMes ? t : t.slice(8, 10)}</th>`).join('')}<th class="px-2.5 py-2 text-right bg-slate-950">Cots</th><th class="px-2.5 py-2 text-right bg-slate-950">Monto USD</th></tr>`;
      const totD = {}; ejeCols.forEach(t => totD[t] = 0);
      let sumCotsD = 0, sumUsdD = 0;
      const htmlD = filasD.map(r => {
        sumCotsD += r.total_cots; sumUsdD += r.total_usd;
        const attr = esAsesor ? `data-val="${escHtml(r.label)}" onclick="seleccionarAsesor(this.dataset.val)"` : `data-val="${escHtml(r.id)}" onclick="seleccionarUsuario(this.dataset.val)"`;
        const celdas = ejeCols.map(t => {
          const par = r.celdas[t], v = par ? par[idxMet] : 0; totD[t] += v;
          const ring = fechaFiltro === t ? 'ring-1 ring-inset ring-blue-500' : '';
          return `<td title="${par ? t + ': ' + par[0] + ' cots | ' + fmtUSD(par[1]) : t + ': sin actividad'}" class="p-1.5 text-center border-l border-slate-100 ${heatClass(v, maxD)} ${ring}">${v > 0 ? (idxMet === 0 ? fmtInt(v) : fmtUSDk(v)) : '-'}</td>`;
        }).join('');
        return `<tr ${attr} class="cursor-pointer hover:bg-blue-50/70"><td class="px-2.5 py-1.5 font-medium text-blue-950 sticky left-0 bg-white border-r border-slate-200 whitespace-nowrap">${escHtml(r.label)} ${r.sub ? `<span class="text-[10px] text-slate-400">(${escHtml(r.sub)})</span>` : ''}</td>${celdas}<td class="px-2.5 py-1.5 text-right font-bold bg-slate-50 border-l border-slate-200">${fmtInt(r.total_cots)}</td><td class="px-2.5 py-1.5 text-right font-bold text-blue-900 bg-slate-50">${fmtUSD0(r.total_usd)}</td></tr>`;
      });
      if (filasD.length > 0) htmlD.push(`<tr class="bg-slate-900 text-white font-bold"><td class="px-2.5 py-2 sticky left-0 bg-slate-900">TOTAL FILTRADO</td>${ejeCols.map(t => `<td class="p-1.5 text-center">${totD[t] > 0 ? (idxMet === 0 ? fmtInt(totD[t]) : fmtUSDk(totD[t])) : '-'}</td>`).join('')}<td class="px-2.5 py-2 text-right">${fmtInt(sumCotsD)}</td><td class="px-2.5 py-2 text-right text-emerald-400">${fmtUSD0(sumUsdD)}</td></tr>`);
      document.getElementById('tbody-matriz-dias').innerHTML = htmlD.join('') || `<tr><td colspan="${ejeCols.length + 3}" class="p-4 text-center text-slate-500">Sin cotizaciones.</td></tr>`;
    }

    // TABLA RESUMEN POR ASESOR / COTIZADOR
    function renderTablaResumenPersona() {
      if (!lastData) return;
      const thead = document.getElementById('thead-resumen-persona'), tbody = document.getElementById('tbl-resumen-persona');
      const asesorSel = document.getElementById('f-asesor').value, usuarioSel = document.getElementById('f-usuario').value;
      if (dimResumen === 'asesor') {
        thead.innerHTML = `<tr><th class="px-2.5 py-2 whitespace-nowrap">Cod</th><th class="px-2.5 py-2 whitespace-nowrap">Asesor Comercial</th><th class="px-2.5 py-2 whitespace-nowrap">Zona / Ubi</th><th class="px-2.5 py-2 text-center whitespace-nowrap">Estado</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Cotizaciones</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Monto Cotizado</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Conv Cot USD</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Pedidos</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Ped. Pendientes</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Facturado Neto</th></tr>`;
        tbody.innerHTML = lastData.resumen_asesores.map(r => `<tr data-val="${escHtml(r.Asesor)}" onclick="seleccionarAsesor(this.dataset.val)" class="cursor-pointer hover:bg-blue-50 ${asesorSel === r.Asesor ? 'bg-blue-100 font-semibold' : ''}">
          <td class="px-2.5 py-2 font-mono text-slate-500 whitespace-nowrap">${escHtml(r.Cod_Asesor_Norm || '')}</td>
          <td class="px-2.5 py-2 font-medium text-blue-900 whitespace-nowrap">${escHtml(r.Asesor)}</td>
          <td class="px-2.5 py-2 text-slate-600 whitespace-nowrap">${escHtml(r.Zona || '')} <span class="text-[10px] text-slate-400">(${escHtml(r.Ubi || '')})</span></td>
          <td class="px-2.5 py-2 text-center">${badgeEstatus(r.Estado_Asesor)}</td>
          <td class="px-2.5 py-2 text-right">${fmtInt(r.Cotizaciones)}</td>
          <td class="px-2.5 py-2 text-right whitespace-nowrap">${fmtUSD0(r.Monto_Cotizado_USD)}</td>
          <td class="px-2.5 py-2 text-right font-semibold">${r.Conv_Cot_USD_Pct}%</td>
          <td class="px-2.5 py-2 text-right font-semibold">${fmtInt(r.Pedidos)}</td>
          <td class="px-2.5 py-2 text-right text-amber-700 font-semibold">${fmtInt(r.Ped_Pendientes)}</td>
          <td class="px-2.5 py-2 text-right text-emerald-700 font-semibold whitespace-nowrap">${fmtUSD0(r.Neto_Post_NC_USD)}</td></tr>`).join('') || '<tr><td colspan="10" class="p-4 text-center text-slate-500">Sin datos.</td></tr>';
      } else {
        thead.innerHTML = `<tr><th class="px-2.5 py-2 whitespace-nowrap">Cotizador</th><th class="px-2.5 py-2 whitespace-nowrap">Usuario ERP</th><th class="px-2.5 py-2">Asesores Atendidos</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Cotizaciones</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Monto Cotizado</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Conv Cot USD</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Pedidos</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Ped. Pendientes</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Facturado Neto</th></tr>`;
        tbody.innerHTML = lastData.resumen_usuarios.map(r => `<tr data-val="${escHtml(r.Usuario)}" onclick="seleccionarUsuario(this.dataset.val)" class="cursor-pointer hover:bg-blue-50 ${usuarioSel === r.Usuario ? 'bg-blue-100 font-semibold' : ''}">
          <td class="px-2.5 py-2 font-medium text-blue-900 whitespace-nowrap">${escHtml(r.Cotizador_Nombre || r.Usuario)}</td>
          <td class="px-2.5 py-2 font-mono text-slate-600 whitespace-nowrap">${escHtml(r.Usuario)}</td>
          <td class="px-2.5 py-2 text-slate-600 truncate max-w-[280px]" title="${escHtml(r.Asesores_Ref)}">${escHtml(r.Asesores_Ref)}</td>
          <td class="px-2.5 py-2 text-right">${fmtInt(r.Cotizaciones)}</td>
          <td class="px-2.5 py-2 text-right whitespace-nowrap">${fmtUSD0(r.Monto_Cotizado_USD)}</td>
          <td class="px-2.5 py-2 text-right font-semibold">${r.Conv_Cot_USD_Pct}%</td>
          <td class="px-2.5 py-2 text-right font-semibold">${fmtInt(r.Pedidos)}</td>
          <td class="px-2.5 py-2 text-right text-amber-700 font-semibold">${fmtInt(r.Ped_Pendientes)}</td>
          <td class="px-2.5 py-2 text-right text-emerald-700 font-semibold whitespace-nowrap">${fmtUSD0(r.Neto_Post_NC_USD)}</td></tr>`).join('') || '<tr><td colspan="9" class="p-4 text-center text-slate-500">Sin datos.</td></tr>';
      }
    }

    function poblarEstatusDocs() {
      if (!lastData) return;
      let lista = lastData.docs_ped;
      if (tabActiva === 'cotizaciones') lista = lastData.docs_cot;
      else if (tabActiva === 'facturas') lista = lastData.docs_fac || [];
      const est = [...new Set(lista.map(x => x.Estatus).filter(Boolean))].sort();
      document.getElementById('f-estatus-doc').innerHTML = '<option value="">Todos los Estatus</option>' + est.map(e => `<option value="${escHtml(e)}">${escHtml(e)}</option>`).join('');
      const estC = [...new Set(lastData.docs_cot.map(x => x.Estatus).filter(Boolean))].sort();
      const selVc = document.getElementById('vc-estatus'), prevVc = selVc.value;
      selVc.innerHTML = '<option value="">Todos</option>' + estC.map(e => `<option value="${escHtml(e)}">${escHtml(e)}</option>`).join('');
      if (estC.includes(prevVc)) selVc.value = prevVc;
    }

    // TABLA DOCUMENTOS CON COLUMNA ACCION FIJA A LA DERECHA
    function renderTablaDocs() {
      if (!lastData) return;
      const estF = document.getElementById('f-estatus-doc').value, q = (document.getElementById('f-buscar-doc').value || '').toLowerCase().trim();
      const thead = document.getElementById('thead-docs'), tbody = document.getElementById('tbody-docs'), aviso = document.getElementById('aviso-limite-docs');

      if (tabActiva === 'pedidos') {
        aviso.textContent = lastData.total_docs_ped > lastData.docs_ped.length ? `Mostrando ${lastData.docs_ped.length} de ${fmtInt(lastData.total_docs_ped)}` : '';
        thead.innerHTML = `<tr><th class="px-2.5 py-2 whitespace-nowrap">Nro Pedido</th><th class="px-2.5 py-2 whitespace-nowrap">Fecha y Hora</th><th class="px-2.5 py-2 whitespace-nowrap">Origen</th><th class="px-2.5 py-2 whitespace-nowrap">Creador</th><th class="px-2.5 py-2 whitespace-nowrap">Asesor</th><th class="px-2.5 py-2 whitespace-nowrap">Zona</th><th class="px-2.5 py-2">Cliente</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Items</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Pedida</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Fact.</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Monto Ped.</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Neto Post-NC</th><th class="px-2.5 py-2 text-center whitespace-nowrap">Estatus</th><th class="px-2.5 py-2 text-center whitespace-nowrap sticky-col-r bg-slate-900">Detalle</th></tr>`;
        const rows = lastData.docs_ped.filter(r => (!estF || r.Estatus === estF) && (!q || `${r.Nro_Pedido} ${r.Nro_Cot_Origen || ''} ${r.Usuario_Creador || ''} ${r.Cotizador_Nombre || ''} ${r.Cliente || ''} ${r.Asesor || ''} ${r.Zona || ''} ${r.Codigos || ''}`.toLowerCase().includes(q)));
        tbody.innerHTML = rows.map(r => `<tr class="group hover:bg-blue-50/70">
          <td class="px-2.5 py-2 font-mono font-semibold whitespace-nowrap">${escHtml(r.Nro_Pedido)}</td>
          <td class="px-2.5 py-2 text-slate-600 whitespace-nowrap">${escHtml((r.Fecha_Pedido || '').toString().slice(0, 16))}</td>
          <td class="px-2.5 py-2 text-slate-600 whitespace-nowrap">${escHtml(r.Origen_Pedido || '')}</td>
          <td class="px-2.5 py-2 font-mono text-blue-800 font-semibold whitespace-nowrap">${escHtml(r.Usuario_Creador || '')}</td>
          <td class="px-2.5 py-2 whitespace-nowrap">${escHtml(r.Asesor || '')}</td>
          <td class="px-2.5 py-2 text-slate-500 whitespace-nowrap">${escHtml(r.Zona || '')}</td>
          <td class="px-2.5 py-2 truncate max-w-[230px]" title="${escHtml(r.Cliente || '')}">${escHtml(r.Cliente || '')}</td>
          <td class="px-2.5 py-2 text-right">${fmtInt(r.Items)}</td>
          <td class="px-2.5 py-2 text-right">${fmtInt(r.Cant_Pedida)}</td>
          <td class="px-2.5 py-2 text-right text-emerald-700 font-semibold">${fmtInt(r.Cant_Facturada)}</td>
          <td class="px-2.5 py-2 text-right whitespace-nowrap">${fmtUSD(r.Monto_Pedido_USD)}</td>
          <td class="px-2.5 py-2 text-right font-semibold text-emerald-700 whitespace-nowrap">${fmtUSD(r.Neto_Post_NC_USD)}</td>
          <td class="px-2.5 py-2 text-center">${badgeEstatus(r.Estatus)}</td>
          <td class="px-2.5 py-2 text-center sticky-col-r bg-white group-hover:bg-blue-50 whitespace-nowrap"><button onclick="abrirDetalleDocumento('pedido', '${escHtml(r.Nro_Pedido)}')" class="bg-slate-900 hover:bg-blue-600 text-white px-2.5 py-1 rounded text-[11px] font-semibold whitespace-nowrap">Ver items</button></td></tr>`).join('') || '<tr><td colspan="14" class="p-4 text-center text-slate-500">Sin pedidos.</td></tr>';
      } else if (tabActiva === 'cotizaciones') {
        aviso.textContent = lastData.total_docs_cot > lastData.docs_cot.length ? `Mostrando ${lastData.docs_cot.length} de ${fmtInt(lastData.total_docs_cot)}` : '';
        thead.innerHTML = `<tr><th class="px-2.5 py-2 whitespace-nowrap">Nro Cotizacion</th><th class="px-2.5 py-2 whitespace-nowrap">Fecha y Hora</th><th class="px-2.5 py-2 whitespace-nowrap">Cotizador</th><th class="px-2.5 py-2 whitespace-nowrap">Asesor</th><th class="px-2.5 py-2 whitespace-nowrap">Zona</th><th class="px-2.5 py-2">Cliente</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Items</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Cant.</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Monto Total</th><th class="px-2.5 py-2 whitespace-nowrap">Pedido Ref</th><th class="px-2.5 py-2 whitespace-nowrap">Factura Ref</th><th class="px-2.5 py-2 text-center whitespace-nowrap">Estatus</th><th class="px-2.5 py-2 text-center whitespace-nowrap sticky-col-r bg-slate-900">Documento</th></tr>`;
        const rows = lastData.docs_cot.filter(r => (!estF || r.Estatus === estF) && (!q || `${r.Nro_Cotizacion} ${r.Usuario_Creador || ''} ${r.Cotizador_Nombre || ''} ${r.Nro_Pedido_Ref || ''} ${r.Cliente || ''} ${r.Asesor || ''} ${r.Zona || ''} ${r.Codigos || ''}`.toLowerCase().includes(q)));
        tbody.innerHTML = rows.map(r => `<tr class="group hover:bg-blue-50/70">
          <td class="px-2.5 py-2 font-mono font-semibold whitespace-nowrap">${escHtml(r.Nro_Cotizacion)}</td>
          <td class="px-2.5 py-2 text-slate-600 whitespace-nowrap">${escHtml((r.Fecha_Cotizacion || '').toString().slice(0, 16))}</td>
          <td class="px-2.5 py-2 text-blue-800 font-semibold whitespace-nowrap">${escHtml(r.Cotizador_Nombre || r.Usuario_Creador || '')}</td>
          <td class="px-2.5 py-2 whitespace-nowrap">${escHtml(r.Asesor || '')}</td>
          <td class="px-2.5 py-2 text-slate-500 whitespace-nowrap">${escHtml(r.Zona || '')}</td>
          <td class="px-2.5 py-2 truncate max-w-[230px]" title="${escHtml(r.Cliente || '')}">${escHtml(r.Cliente || '')}</td>
          <td class="px-2.5 py-2 text-right">${fmtInt(r.Items)}</td>
          <td class="px-2.5 py-2 text-right">${fmtInt(r.Cant_Total)}</td>
          <td class="px-2.5 py-2 text-right font-bold text-slate-900 whitespace-nowrap">${fmtUSD(r.Monto_Cot_USD)}</td>
          <td class="px-2.5 py-2 font-mono text-slate-600 whitespace-nowrap">${escHtml(r.Nro_Pedido_Ref || '')}</td>
          <td class="px-2.5 py-2 font-mono text-slate-600 whitespace-nowrap">${escHtml(r.Nro_Factura_Ref || '')}</td>
          <td class="px-2.5 py-2 text-center">${badgeEstatus(r.Estatus)}</td>
          <td class="px-2.5 py-2 text-center sticky-col-r bg-white group-hover:bg-blue-50 whitespace-nowrap"><button onclick="abrirCotizacionComoDocumento('${escHtml(r.Nro_Cotizacion)}')" class="bg-blue-700 hover:bg-blue-600 text-white px-2.5 py-1 rounded text-[11px] font-semibold whitespace-nowrap">Ver doc</button></td></tr>`).join('') || '<tr><td colspan="13" class="p-4 text-center text-slate-500">Sin cotizaciones.</td></tr>';
      } else {
        const listaFac = lastData.docs_fac || [];
        aviso.textContent = lastData.total_docs_fac > listaFac.length ? `Mostrando ${listaFac.length} de ${fmtInt(lastData.total_docs_fac)}` : '';
        thead.innerHTML = `<tr><th class="px-2.5 py-2 whitespace-nowrap">Nro Factura</th><th class="px-2.5 py-2 whitespace-nowrap">Fecha</th><th class="px-2.5 py-2 whitespace-nowrap">Pedido Ref</th><th class="px-2.5 py-2 whitespace-nowrap">Cotiz. Ref</th><th class="px-2.5 py-2 whitespace-nowrap">Asesor</th><th class="px-2.5 py-2 whitespace-nowrap">Zona</th><th class="px-2.5 py-2">Cliente</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Items</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Facturado</th><th class="px-2.5 py-2 text-right whitespace-nowrap">NC</th><th class="px-2.5 py-2 text-right whitespace-nowrap">Neto Post-NC</th><th class="px-2.5 py-2 text-center whitespace-nowrap">Estatus</th><th class="px-2.5 py-2 text-center whitespace-nowrap sticky-col-r bg-slate-900">Detalle</th></tr>`;
        const rows = listaFac.filter(r => (!estF || r.Estatus === estF) && (!q || `${r.Nro_Factura} ${r.Nro_Pedido_Origen || ''} ${r.Nro_Cot_Origen || ''} ${r.Cliente || ''} ${r.Asesor || ''} ${r.Zona || ''} ${r.Codigos || ''}`.toLowerCase().includes(q)));
        tbody.innerHTML = rows.map(r => `<tr class="group hover:bg-blue-50/70">
          <td class="px-2.5 py-2 font-mono font-semibold whitespace-nowrap">${escHtml(r.Nro_Factura)}</td>
          <td class="px-2.5 py-2 text-slate-600 whitespace-nowrap">${escHtml((r.Fecha_Factura || '').toString().slice(0, 16))}</td>
          <td class="px-2.5 py-2 font-mono text-slate-600 whitespace-nowrap">${escHtml(r.Nro_Pedido_Origen || '')}</td>
          <td class="px-2.5 py-2 font-mono text-slate-600 whitespace-nowrap">${escHtml(r.Nro_Cot_Origen || '')}</td>
          <td class="px-2.5 py-2 whitespace-nowrap">${escHtml(r.Asesor || '')}</td>
          <td class="px-2.5 py-2 text-slate-500 whitespace-nowrap">${escHtml(r.Zona || '')}</td>
          <td class="px-2.5 py-2 truncate max-w-[230px]" title="${escHtml(r.Cliente || '')}">${escHtml(r.Cliente || '')}</td>
          <td class="px-2.5 py-2 text-right">${fmtInt(r.Items)}</td>
          <td class="px-2.5 py-2 text-right font-semibold whitespace-nowrap">${fmtUSD(r.Monto_Facturado_USD)}</td>
          <td class="px-2.5 py-2 text-right text-red-700 whitespace-nowrap">${fmtUSD(r.Monto_NC_USD)}</td>
          <td class="px-2.5 py-2 text-right font-bold text-emerald-700 whitespace-nowrap">${fmtUSD(r.Neto_Post_NC_USD)}</td>
          <td class="px-2.5 py-2 text-center">${badgeEstatus(r.Estatus)}</td>
          <td class="px-2.5 py-2 text-center sticky-col-r bg-white group-hover:bg-blue-50 whitespace-nowrap"><button onclick="abrirDetalleDocumento('factura', '${escHtml(r.Nro_Factura)}')" class="bg-slate-900 hover:bg-blue-600 text-white px-2.5 py-1 rounded text-[11px] font-semibold whitespace-nowrap">Ver items</button></td></tr>`).join('') || '<tr><td colspan="13" class="p-4 text-center text-slate-500">Sin facturas.</td></tr>';
      }
    }

    function renderListaCotizacionesDoc() {
      if (!lastData) return;
      const q = (document.getElementById('vc-buscar').value || '').toLowerCase().trim(), est = document.getElementById('vc-estatus').value, orden = document.getElementById('vc-orden').value;
      let lista = lastData.docs_cot.filter(r => (!est || r.Estatus === est) && (!q || `${r.Nro_Cotizacion} ${r.NumeroDocumento_Cot || ''} ${r.Usuario_Creador || ''} ${r.Cotizador_Nombre || ''} ${r.Cliente || ''} ${r.Cliente_RUC || ''} ${r.Asesor || ''} ${r.Zona || ''} ${r.Codigos || ''}`.toLowerCase().includes(q)));
      if (orden === 'monto_desc') lista.sort((a, b) => (b.Monto_Cot_USD || 0) - (a.Monto_Cot_USD || 0));
      else if (orden === 'monto_asc') lista.sort((a, b) => (a.Monto_Cot_USD || 0) - (b.Monto_Cot_USD || 0));
      else lista.sort((a, b) => String(b.Fecha_Cotizacion || '').localeCompare(String(a.Fecha_Cotizacion || '')));

      document.getElementById('vc-count-list').textContent = fmtInt(lista.length);
      document.getElementById('vc-lista-cards').innerHTML = lista.map(r => `<div onclick="cargarDocumentoCotizacion('${escHtml(r.Nro_Cotizacion)}')" class="p-3 cursor-pointer transition ${cotSeleccionada === r.Nro_Cotizacion ? 'bg-blue-50 border-l-4 border-l-blue-600' : 'hover:bg-slate-50'}">
        <div class="flex items-start justify-between gap-2"><div><span class="font-mono text-xs font-bold text-slate-900">COT #${escHtml(r.Nro_Cotizacion)}</span>${r.Usuario_Creador ? `<span class="ml-1.5 px-1.5 py-0.5 rounded bg-slate-200 text-slate-800 text-[10px] font-bold">${escHtml(r.Cotizador_Nombre || r.Usuario_Creador)}</span>` : ''}</div><span class="text-sm font-bold text-blue-900 whitespace-nowrap">${fmtUSD(r.Monto_Cot_USD)}</span></div>
        <p class="text-xs font-medium text-slate-800 truncate mt-1">${escHtml(r.Cliente || 'SIN CLIENTE')}</p>
        <div class="flex flex-wrap items-center justify-between gap-2 mt-1.5 text-[11px] text-slate-500"><span>${escHtml((r.Fecha_Cotizacion || '').toString().slice(0, 16))} | ${escHtml(r.Asesor || 'N/D')} (${escHtml(r.Zona || '')})</span><span>${fmtInt(r.Items)} items (${fmtInt(r.Cant_Total)} und)</span></div>
        <div class="flex items-center justify-between mt-2">${badgeEstatus(r.Estatus)}<span class="text-[11px] font-mono text-slate-500">${r.Nro_Pedido_Ref ? 'Ped: ' + escHtml(r.Nro_Pedido_Ref) : ''}${r.Nro_Factura_Ref ? ' | Fac: ' + escHtml(r.Nro_Factura_Ref) : ''}</span></div>
      </div>`).join('') || '<div class="p-6 text-center text-xs text-slate-500">Sin cotizaciones.</div>';
    }

    async function cargarDocumentoCotizacion(nro) {
      cotSeleccionada = nro; renderListaCotizacionesDoc();
      const periodo = document.getElementById('f-periodo').value;
      const res = await fetch(`/api/detalle?periodo=${encodeURIComponent(periodo)}&tipo=cotizacion&nro=${encodeURIComponent(nro)}`);
      const data = await res.json();
      if (data.error) { mostrarAlerta(data.error, true); return; }

      const d = data.resumen, items = data.items || [];
      document.getElementById('doc-placeholder').classList.add('hidden');
      const box = document.getElementById('doc-render'); box.classList.remove('hidden');
      const cambioUsr = d.ultimo_usuario && d.usuario_creador && d.ultimo_usuario !== d.usuario_creador;

      box.innerHTML = `<div class="p-6 space-y-5">
        <div class="flex flex-wrap items-start justify-between gap-4 border-b-2 border-slate-800 pb-4">
          <div>
            <p class="text-[11px] font-bold uppercase tracking-wider text-slate-500">Documento de Cotizacion - Spring ERP</p>
            <h2 class="text-2xl font-bold text-slate-900 font-mono mt-0.5">COTIZACION #${escHtml(d.nro)}</h2>
            <p class="text-xs text-slate-600 mt-1">Nro. Interno: <strong class="font-mono">${escHtml(d.numero_documento || 'N/D')}</strong> | Estado ERP: <strong>${escHtml(d.estado || 'N/D')}</strong> | Situacion: <strong>${escHtml(d.situacion || 'N/D')}</strong></p>
            <p class="text-xs text-slate-700 mt-1">Creado por (PreparadoPor): <strong class="text-blue-800 bg-blue-50 px-1.5 py-0.5 rounded">${escHtml(d.usuario_creador_label || d.usuario_creador || 'N/D')}</strong>${cambioUsr ? ` | Ult. modif.: <strong class="font-mono text-amber-800">${escHtml(d.ultimo_usuario)}</strong>` : ''}</p>
          </div>
          <div class="text-right space-y-1.5">
            <div>${badgeEstatus(d.estatus)}</div>
            <p class="text-xs text-slate-600">Emision: <strong>${escHtml((d.fecha_emision || '').toString().slice(0, 16))}</strong></p>
            <p class="text-xs text-slate-600">Vencimiento: <strong>${escHtml((d.fecha_vencimiento || '').toString().slice(0, 10) || 'N/D')}</strong></p>
            <button onclick="window.print()" class="no-print mt-1 bg-slate-900 hover:bg-slate-800 text-white text-[11px] font-semibold px-3 py-1 rounded">Imprimir / PDF</button>
          </div>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <div class="bg-slate-50 rounded-lg p-3.5 border border-slate-200 space-y-1">
            <p class="text-[10px] font-bold uppercase tracking-wider text-slate-500">Datos del Cliente</p>
            <p class="text-sm font-bold text-slate-900">${escHtml(d.cliente_nombre || 'SIN CLIENTE')}</p>
            <p class="text-slate-600">RUC / Doc: <strong class="font-mono">${escHtml(d.cliente_ruc || 'N/D')}</strong> | Cod: <strong>${escHtml(d.cliente_cod || 'N/D')}</strong></p>
            <p class="text-slate-600">Asesor Comercial: <strong>${escHtml(d.asesor || 'SIN ASESOR')}</strong> ${d.cod_asesor ? `(${escHtml(d.cod_asesor)})` : ''}</p>
            <p class="text-slate-600">Zona / Ubi: <strong>${escHtml(d.zona || 'N/D')}</strong> (${escHtml(d.ubi || 'OTROS')})</p>
            <p class="text-slate-600">Moneda: <strong>${escHtml(d.moneda || 'EX')}</strong> | T.C.: <strong>${d.tipo_cambio || 1}</strong></p>
          </div>
          <div class="bg-slate-50 rounded-lg p-3.5 border border-slate-200 space-y-1">
            <p class="text-[10px] font-bold uppercase tracking-wider text-slate-500">Trazabilidad del Embudo</p>
            <p class="text-slate-700">Pedido(s) Ref: <strong class="font-mono text-blue-800">${escHtml(d.pedidos_ref || 'Sin pedido generado')}</strong></p>
            <p class="text-slate-600">Fecha Pedido: <strong>${escHtml((d.fecha_pedido || '').toString().slice(0, 16) || '-')}</strong>${d.horas_a_pedido !== null && d.horas_a_pedido !== undefined ? ` (${d.horas_a_pedido} hrs)` : ''}</p>
            <p class="text-slate-700">Factura(s) Ref: <strong class="font-mono text-emerald-800">${escHtml(d.facturas_ref || 'Sin facturar')}</strong></p>
            <p class="text-slate-600">Fecha Factura: <strong>${escHtml((d.fecha_factura || '').toString().slice(0, 16) || '-')}</strong></p>
            ${d.motivo_rechazo ? `<p class="text-red-700">Motivo Rechazo: <strong>${escHtml(d.motivo_rechazo)}</strong></p>` : ''}
            ${d.motivo_anulacion ? `<p class="text-red-700">Motivo Anulacion: <strong>${escHtml(d.motivo_anulacion)}</strong></p>` : ''}
          </div>
        </div>
        <div class="overflow-x-auto border border-slate-200 rounded-lg thin-scroll">
          <table class="w-full text-xs text-left border-collapse">
            <thead class="bg-slate-900 text-white"><tr><th class="p-2 text-center">#</th><th class="p-2">Codigo / Repuesto</th><th class="p-2">Almacen</th><th class="p-2 text-right">Stock</th><th class="p-2 text-right">Cant.</th><th class="p-2 text-right">P. Base</th><th class="p-2 text-right">P. Cotiz.</th><th class="p-2 text-right">Desc.</th><th class="p-2 text-right">Total USD</th><th class="p-2 text-right">Margen</th><th class="p-2 text-center">Estatus</th></tr></thead>
            <tbody class="divide-y divide-slate-200">${items.map((it, idx) => `<tr class="hover:bg-slate-50">
              <td class="p-2 text-center text-slate-500">${idx + 1}</td>
              <td class="p-2"><div class="font-mono font-bold text-slate-900">${escHtml(it.Codigo_Repuesto || '')}</div><div class="text-[11px] text-slate-600">${escHtml(it.Descripcion_Repuesto || '')}</div><div class="text-[10px] text-slate-400">${escHtml(it.Marca || '')} | ${escHtml(it.Linea_Producto || '')}</div></td>
              <td class="p-2 text-slate-600 whitespace-nowrap">${escHtml(it.Almacen || '')}</td>
              <td class="p-2 text-right font-semibold ${it.Stock_Disponible === 0 ? 'text-red-700' : 'text-slate-700'}">${it.Stock_Disponible !== null && it.Stock_Disponible !== undefined ? fmtInt(it.Stock_Disponible) : 'N/D'}</td>
              <td class="p-2 text-right font-semibold">${fmtInt(it.Cantidad_Cotizada)}</td>
              <td class="p-2 text-right text-slate-500 whitespace-nowrap">${it.Precio_Base_USD !== null ? fmtUSD(it.Precio_Base_USD) : '-'}</td>
              <td class="p-2 text-right font-medium whitespace-nowrap">${fmtUSD(it.Precio_Cotizado_Unit_USD)}</td>
              <td class="p-2 text-right text-amber-700 whitespace-nowrap">${it.Monto_Descuento_Cot_USD ? fmtUSD(it.Monto_Descuento_Cot_USD) : '-'}</td>
              <td class="p-2 text-right font-bold text-slate-900 whitespace-nowrap">${fmtUSD(it.Monto_Cotizado_Neto_USD)}</td>
              <td class="p-2 text-right font-semibold ${(it.Margen_Cotizado_Pct !== null && it.Margen_Cotizado_Pct < 0.15) ? 'text-red-700' : 'text-emerald-700'}">${it.Margen_Cotizado_Pct !== null && it.Margen_Cotizado_Pct !== undefined ? (it.Margen_Cotizado_Pct * 100).toFixed(1) + '%' : '-'}</td>
              <td class="p-2 text-center">${badgeEstatus(it.Estatus_Embudo)}</td>
            </tr>`).join('')}</tbody>
          </table>
        </div>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4 items-end">
          <div class="bg-slate-50 rounded-lg p-3.5 border border-slate-200 text-xs space-y-1">
            <p class="text-[10px] font-bold uppercase tracking-wider text-slate-500">Avance Financiero del Documento</p>
            <div class="flex justify-between"><span>Items / Unidades:</span><strong>${fmtInt(d.total_items)} items / ${fmtInt(d.total_unidades)} und</strong></div>
            <div class="flex justify-between"><span>Convertido a Pedido:</span><strong class="text-blue-800">${fmtUSD(d.monto_pedido_usd)}</strong></div>
            <div class="flex justify-between"><span>Facturado Real:</span><strong class="text-emerald-700">${fmtUSD(d.monto_facturado_usd)}</strong></div>
            <div class="flex justify-between"><span>Margen Ponderado:</span><strong>${d.margen_ponderado_pct !== null ? d.margen_ponderado_pct + '%' : 'N/D'}</strong></div>
          </div>
          <div class="bg-slate-900 text-white rounded-lg p-4 space-y-1.5 text-xs">
            <div class="flex justify-between text-slate-300"><span>Subtotal Bruto (USD):</span><span>${fmtUSD(d.monto_bruto_usd)}</span></div>
            <div class="flex justify-between text-amber-300"><span>Total Descuentos (USD):</span><span>-${fmtUSD(d.monto_descuento_usd)}</span></div>
            <div class="flex justify-between items-center border-t border-slate-700 pt-2 mt-1"><span class="text-sm font-bold uppercase">Monto Total Cotizacion</span><span class="text-xl font-bold text-emerald-400">${fmtUSD(d.monto_total_usd)}</span></div>
          </div>
        </div>
      </div>`;
    }

    async function abrirDetalleDocumento(tipo, nro) {
      const periodo = document.getElementById('f-periodo').value;
      const res = await fetch(`/api/detalle?periodo=${encodeURIComponent(periodo)}&tipo=${encodeURIComponent(tipo)}&nro=${encodeURIComponent(nro)}`);
      const data = await res.json();
      if (data.error) { mostrarAlerta(data.error, true); return; }

      const d = data.resumen, items = data.items || [];
      document.getElementById('modal-aviso-stock').classList.toggle('hidden', !!data.tiene_stock);

      if (tipo === 'pedido') {
        document.getElementById('modal-titulo').textContent = `Pedido #${nro} (${items.length} repuestos)`;
        document.getElementById('modal-subtitulo').textContent = `Cliente: ${d.cliente_nombre || 'N/D'} | Creado por: ${d.usuario_creador_label || d.usuario_creador || 'N/D'} | Asesor: ${d.asesor || 'N/D'} (${d.zona || 'N/D'}) | Origen: ${d.origen || 'N/D'}${d.cotizacion_origen ? ' (Cot #' + d.cotizacion_origen + ')' : ''}`;
        document.getElementById('modal-totales').innerHTML = `
          <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Monto Pedido</p><p class="text-base font-bold">${fmtUSD(d.monto_total_usd)}</p></div>
          <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Facturado Bruto</p><p class="text-base font-bold text-blue-800">${fmtUSD(d.monto_facturado_usd)}</p></div>
          <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Notas de Credito</p><p class="text-base font-bold text-red-700">${fmtUSD(d.monto_nc_usd)}</p></div>
          <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Neto Post-NC</p><p class="text-base font-bold text-emerald-700">${fmtUSD(d.monto_neto_post_nc_usd)}</p></div>`;
        document.getElementById('modal-thead').innerHTML = `<tr><th class="p-2">Codigo</th><th class="p-2">Descripcion</th><th class="p-2">Almacen</th><th class="p-2 text-right">Stock</th><th class="p-2 text-right">Pedida</th><th class="p-2 text-right">Fact.</th><th class="p-2 text-right">Por Atender</th><th class="p-2 text-right">Precio Unit.</th><th class="p-2 text-right">Monto Ped.</th><th class="p-2 text-right">Neto Post-NC</th><th class="p-2">Factura / NC</th><th class="p-2 text-center">Estatus</th></tr>`;
        document.getElementById('modal-tbody').innerHTML = items.map(it => `<tr class="hover:bg-slate-50">
          <td class="p-2 font-mono font-semibold whitespace-nowrap">${escHtml(it.Codigo_Repuesto || '')}</td><td class="p-2">${escHtml(it.Descripcion_Repuesto || '')}</td>
          <td class="p-2 text-slate-600 whitespace-nowrap">${escHtml(it.Almacen || '')}</td>
          <td class="p-2 text-right font-semibold ${it.Stock_Disponible === 0 ? 'text-red-700' : 'text-slate-700'}">${it.Stock_Disponible !== null && it.Stock_Disponible !== undefined ? fmtInt(it.Stock_Disponible) : 'N/D'}</td>
          <td class="p-2 text-right">${fmtInt(it.Cantidad_Pedida)}</td><td class="p-2 text-right text-emerald-700 font-semibold">${it.Cantidad_Facturada_Real !== null ? fmtInt(it.Cantidad_Facturada_Real) : ''}</td>
          <td class="p-2 text-right text-amber-700 font-semibold">${it.Cantidad_Por_Atender !== null ? fmtInt(it.Cantidad_Por_Atender) : ''}</td>
          <td class="p-2 text-right whitespace-nowrap">${fmtUSD(it.Precio_Pedido_Unit_USD)}</td><td class="p-2 text-right whitespace-nowrap">${fmtUSD(it.Monto_Pedido_Neto_USD)}</td>
          <td class="p-2 text-right font-semibold text-emerald-700 whitespace-nowrap">${it.Monto_Neto_Post_NC_USD !== null ? fmtUSD(it.Monto_Neto_Post_NC_USD) : ''}</td>
          <td class="p-2 font-mono text-[11px] whitespace-nowrap">${escHtml(it.Nro_Factura_Ref || '')}${it.Nro_NC_Ref ? ' / NC:' + escHtml(it.Nro_NC_Ref) : ''}</td>
          <td class="p-2 text-center">${badgeEstatus(it.Estatus_Pedido_Embudo)}</td></tr>`).join('');
      } else {
        document.getElementById('modal-titulo').textContent = `Factura #${nro} (${items.length} repuestos)`;
        document.getElementById('modal-subtitulo').textContent = `Cliente: ${d.cliente_nombre || 'N/D'} | Asesor: ${d.asesor || 'N/D'} (${d.zona || 'N/D'}) | Pedido Ref: ${d.pedido_origen || 'N/D'} | Cotiz. Ref: ${d.cotizacion_origen || 'N/D'}`;
        document.getElementById('modal-totales').innerHTML = `
          <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Unidades Facturadas</p><p class="text-base font-bold">${fmtInt(d.total_unidades)}</p></div>
          <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Facturado Bruto</p><p class="text-base font-bold text-blue-800">${fmtUSD(d.monto_facturado_usd)}</p></div>
          <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Notas de Credito</p><p class="text-base font-bold text-red-700">${fmtUSD(d.monto_nc_usd)}</p></div>
          <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Neto Post-NC</p><p class="text-base font-bold text-emerald-700">${fmtUSD(d.monto_neto_post_nc_usd)}</p></div>`;
        document.getElementById('modal-thead').innerHTML = `<tr><th class="p-2">Codigo</th><th class="p-2">Descripcion</th><th class="p-2">Almacen</th><th class="p-2 text-right">Stock</th><th class="p-2 text-right">Cant. Fact.</th><th class="p-2 text-right">Precio Unit.</th><th class="p-2 text-right">Facturado USD</th><th class="p-2 text-right">NC USD</th><th class="p-2 text-right">Neto Post-NC</th><th class="p-2 text-center">Estatus</th></tr>`;
        document.getElementById('modal-tbody').innerHTML = items.map(it => `<tr class="hover:bg-slate-50">
          <td class="p-2 font-mono font-semibold whitespace-nowrap">${escHtml(it.Codigo_Repuesto || '')}</td><td class="p-2">${escHtml(it.Descripcion_Repuesto || '')}</td>
          <td class="p-2 text-slate-600 whitespace-nowrap">${escHtml(it.Almacen || '')}</td>
          <td class="p-2 text-right font-semibold ${it.Stock_Disponible === 0 ? 'text-red-700' : 'text-slate-700'}">${it.Stock_Disponible !== null && it.Stock_Disponible !== undefined ? fmtInt(it.Stock_Disponible) : 'N/D'}</td>
          <td class="p-2 text-right font-semibold">${fmtInt(it.Cantidad_Facturada)}</td><td class="p-2 text-right whitespace-nowrap">${fmtUSD(it.Precio_Unit_USD)}</td>
          <td class="p-2 text-right whitespace-nowrap">${fmtUSD(it.Monto_Facturado_Neto_USD)}</td><td class="p-2 text-right text-red-700 whitespace-nowrap">${fmtUSD(it.Monto_NC_USD)}</td>
          <td class="p-2 text-right font-semibold text-emerald-700 whitespace-nowrap">${fmtUSD(it.Monto_Neto_Post_NC_Fac_USD)}</td>
          <td class="p-2 text-center">${badgeEstatus(it.Estatus_Factura_Embudo)}</td></tr>`).join('');
      }
      document.getElementById('modal-detalle').classList.remove('hidden');
    }

    function cerrarModal() { document.getElementById('modal-detalle').classList.add('hidden'); }

    async function cargarDashboard() {
      const periodo = document.getElementById('f-periodo').value;
      const dia = fechaFiltro;
      const ubi = document.getElementById('f-ubi').value;
      const zona = document.getElementById('f-zona').value;
      const estado_asesor = document.getElementById('f-estado-ase').value;
      const linea = document.getElementById('f-linea').value;
      const asesor = document.getElementById('f-asesor').value;
      const usuario = document.getElementById('f-usuario').value;
      const qs = new URLSearchParams({ periodo, dia, ubi, zona, estado_asesor, linea, asesor, usuario });

      const res = await fetch('/api/dashboard?' + qs.toString());
      const data = await res.json();
      if (data.error) { mostrarAlerta(data.error, true); return; }
      lastData = data;

      document.getElementById('sync-info').textContent = `Periodo: ${data.periodo} ${dia ? '| Subfiltro: ' + dia : '| Periodo completo'} | Ultima sync SQL: ${data.ultima_sync}`;
      document.getElementById('sb-sync-time').textContent = `Sync: ${data.ultima_sync}`;

      const fTxt = [];
      if (dia) fTxt.push(`Fecha: ${dia}`); if (ubi) fTxt.push(`Ubi: ${ubi}`); if (zona) fTxt.push(`Zona: ${zona}`);
      if (estado_asesor) fTxt.push(`Estado: ${estado_asesor}`);
      if (usuario) { const uo = (data.filtros.usuarios || []).find(x => x.login === usuario); fTxt.push(`Cotizador: ${uo ? uo.label : usuario}`); }
      if (asesor) fTxt.push(`Asesor: ${asesor}`);
      const badge = document.getElementById('badge-filtro-activo');
      if (fTxt.length) { badge.textContent = fTxt.join(' | '); badge.classList.remove('hidden'); }
      else { badge.textContent = ''; badge.classList.add('hidden'); }

      if (!filtrosInit) {
        const selP = document.getElementById('f-periodo');
        selP.innerHTML = (data.opciones_periodo || []).map(o => `<option value="${escHtml(o.value)}">${escHtml(o.label)}</option>`).join('');
        selP.value = data.periodo;

        const selD = document.getElementById('f-dia');
        if (data.es_multimes) {
          selD.innerHTML = '<option value="">Todos los meses del periodo</option>' + (data.filtros.meses || []).map(m => `<option value="${escHtml(m)}">Mes: ${escHtml(m)}</option>`).join('');
        } else {
          selD.innerHTML = '<option value="">Todo el mes</option>' + (data.filtros.dias || []).map(d => `<option value="${escHtml(d)}">${escHtml(d)}</option>`).join('');
        }
        sincronizarSelectFecha(dia);

        const selUbi = document.getElementById('f-ubi');
        selUbi.innerHTML = '<option value="">Todas las Ubi</option>' + data.filtros.ubis.map(u => `<option value="${escHtml(u)}">${escHtml(u)}</option>`).join('');
        if (ubi) selUbi.value = ubi;

        const selZona = document.getElementById('f-zona');
        selZona.innerHTML = '<option value="">Todas las Zonas</option>' + data.filtros.zonas.map(z => `<option value="${escHtml(z)}">${escHtml(z)}</option>`).join('');
        if (zona) selZona.value = zona;

        const selU = document.getElementById('f-usuario');
        selU.innerHTML = '<option value="">Todos los Cotizadores</option>' + data.filtros.usuarios.map(u => `<option value="${escHtml(u.login)}">${escHtml(u.label)}</option>`).join('');
        if (usuario) selU.value = usuario;

        const selA = document.getElementById('f-asesor');
        selA.innerHTML = '<option value="">Todos los Asesores</option>' + data.filtros.asesores.map(a => `<option value="${escHtml(a)}">${escHtml(a)}</option>`).join('');
        if (asesor) selA.value = asesor;

        const selL = document.getElementById('f-linea');
        selL.innerHTML = '<option value="">Todas las Lineas</option>' + data.filtros.lineas.map(l => `<option value="${escHtml(l)}">${escHtml(l)}</option>`).join('');
        if (linea) selL.value = linea;

        selP.onchange = () => { filtrosInit = false; sincronizarSelectFecha(''); cotSeleccionada = null; cargarDashboard(); };
        selD.onchange = () => { fechaFiltro = selD.value; cargarDashboard(); };
        selUbi.onchange = cargarDashboard; selZona.onchange = cargarDashboard;
        document.getElementById('f-estado-ase').onchange = cargarDashboard;
        selU.onchange = cargarDashboard; selA.onchange = cargarDashboard; selL.onchange = cargarDashboard;
        filtrosInit = true;
      }

      const k = data.kpis;
      document.getElementById('kpi-cot-u').textContent = fmtInt(k.cot_unicas);
      document.getElementById('kpi-cot-vig').textContent = `Vigentes en gestion: ${fmtInt(k.cot_vigentes)}`;
      document.getElementById('kpi-m-cot').textContent = fmtUSD0(k.monto_cotizado_usd);
      document.getElementById('kpi-conv-cot').textContent = `Conv. USD: ${k.conv_cot_usd_pct}% | Docs: ${k.conv_cot_docs_pct}%`;
      document.getElementById('kpi-ped-u').textContent = fmtInt(k.ped_unicos);
      document.getElementById('kpi-ped-pend').textContent = `Pendientes facturar: ${fmtInt(k.ped_pendientes)}`;
      document.getElementById('kpi-m-neto').textContent = fmtUSD0(k.monto_neto_post_nc_usd);
      document.getElementById('kpi-conv-ped').textContent = `Bruto: ${fmtUSD0(k.monto_facturado_ped_usd)} | Conv: ${k.conv_ped_usd_pct}%`;

      const elFacReal = document.getElementById('kpi-fac-real');
      if (dia && Math.abs((k.monto_facturado_fecha_real_usd || 0) - (k.monto_neto_post_nc_usd || 0)) >= 1) {
        elFacReal.textContent = `Emitido en fecha (Fecha Fact.): ${fmtUSD0(k.monto_facturado_fecha_real_usd)}`;
        elFacReal.classList.remove('hidden');
      } else {
        elFacReal.classList.add('hidden');
      }

      document.getElementById('kpi-nc-usd').textContent = fmtUSD0(k.nc_usd_mes);
      document.getElementById('kpi-nc-docs').textContent = `${fmtInt(k.nc_docs_mes)} NC emitidas`;

      document.getElementById('vc-kpi-total').textContent = fmtInt(k.cot_unicas);
      document.getElementById('vc-kpi-monto').textContent = fmtUSD0(k.monto_cotizado_usd);
      document.getElementById('vc-kpi-ticket').textContent = fmtUSD(k.ticket_prom_cot_usd);
      document.getElementById('vc-kpi-cerradas').textContent = `${fmtInt(k.cot_con_pedido)} / ${fmtInt(k.cot_facturadas)}`;
      document.getElementById('vc-kpi-conv').textContent = `${k.conv_cot_usd_pct}%`;

      document.getElementById('cnt-tab-ped').textContent = fmtInt(data.total_docs_ped ?? data.docs_ped.length);
      document.getElementById('cnt-tab-cot').textContent = fmtInt(data.total_docs_cot ?? data.docs_cot.length);

      const btnFac = document.getElementById('tab-fac');
      if (data.tiene_facturas_tbl) {
        btnFac.classList.remove('hidden');
        document.getElementById('cnt-tab-fac').textContent = fmtInt(data.total_docs_fac ?? data.docs_fac.length);
      } else {
        btnFac.classList.add('hidden');
        if (tabActiva === 'facturas') tabActiva = 'pedidos';
      }

      renderEmbudoDiario();
      renderTablaResumenPersona();
      poblarEstatusDocs();
      renderTablaDocs();
      renderListaCotizacionesDoc();

      if (vistaActual === 'estado15d') renderEstado15d();
      if (vistaActual === 'historico') cargarHistorico();
      if (vistaActual === 'calendario') { renderCalendario(); renderMatricesCalendario(); }
      if (vistaActual === 'cotizaciones') {
        if (data.docs_cot.length > 0) {
          const ok = data.docs_cot.some(x => x.Nro_Cotizacion === cotSeleccionada);
          cargarDocumentoCotizacion(ok ? cotSeleccionada : data.docs_cot[0].Nro_Cotizacion);
        } else {
          cotSeleccionada = null;
          document.getElementById('doc-placeholder').classList.remove('hidden');
          document.getElementById('doc-render').classList.add('hidden');
        }
      }

      renderChart('chartLineas', {
        type: 'bar',
        data: {
          labels: data.chart_lineas.map(x => x.Linea_Producto),
          datasets: [
            { label: 'Cotizado USD', data: data.chart_lineas.map(x => x.Monto_Cotizado), backgroundColor: '#94A3B8' },
            { label: 'Facturado USD', data: data.chart_lineas.map(x => x.Monto_Facturado), backgroundColor: '#1E40AF' }
          ]
        },
        options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true, ticks: { callback: v => fmtUSDk(v) } } } }
      });

      renderChart('chartHoras', {
        type: 'line',
        data: {
          labels: data.chart_horas.map(x => x.hora),
          datasets: [
            { label: 'Cotizaciones', data: data.chart_horas.map(x => x.cotizaciones), borderColor: '#1E40AF', backgroundColor: '#DBEAFE', tension: 0.3 },
            { label: 'Pedidos', data: data.chart_horas.map(x => x.pedidos), borderColor: '#166534', backgroundColor: '#DCFCE7', tension: 0.3 }
          ]
        },
        options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true } } }
      });
    }

    function mostrarAlerta(msg, esError = false) {
      const box = document.getElementById('alert-box');
      box.textContent = msg;
      box.className = esError ? 'rounded-lg p-3 text-sm font-medium bg-red-100 text-red-800 border border-red-200 no-print' : 'rounded-lg p-3 text-sm font-medium bg-emerald-100 text-emerald-800 border border-emerald-200 no-print';
      box.classList.remove('hidden');
      setTimeout(() => box.classList.add('hidden'), 8000);
    }

    async function ejecutarSync() {
      const btn = document.getElementById('btn-sync');
      btn.disabled = true; btn.textContent = 'Sincronizando...';
      try {
        let periodo = document.getElementById('f-periodo').value;
        if (!/^\d{4}_\d{2}$/.test(periodo) && lastData && lastData.periodos_mes && lastData.periodos_mes.length > 0) {
          periodo = lastData.periodos_mes[0];
        }
        const res = await fetch('/api/sync', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ periodo }) });
        const out = await res.json();
        if (out.ok) {
          mostrarAlerta('Sincronizacion incremental completada (' + out.timestamp + ').');
          filtrosInit = false;
          lastHistorico = null;
          await cargarDashboard();
        } else {
          mostrarAlerta('Error al sincronizar: ' + (out.stderr || out.error || 'Revisar consola'), true);
        }
      } finally { btn.disabled = false; btn.textContent = 'Sincronizar Spring'; }
    }

    cargarDashboard();
    setInterval(cargarDashboard, 300000);
  </script>
</body>
</html>
"""


if __name__ == "__main__":
    PORT = 5050
    hostname = socket.gethostname()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("172.16.70.51", 1433))
        ip_lan = s.getsockname()[0]
    except Exception:
        ip_lan = socket.gethostbyname(hostname)
    finally:
        s.close()

    print("Precargando datos en memoria RAM...")
    try:
        pack_init = cargar_periodo_en_memoria()
        if pack_init:
            print(f"Cache RAM listo para periodo {pack_init['periodo']} ({len(pack_init['periodos_mes'])} meses detectados).")
    except Exception as exc:
        print(f"Aviso precarga RAM: {exc}")

    print(f"Local:             http://127.0.0.1:{PORT}")
    print(f"Compartir (IP):    http://{ip_lan}:{PORT}")
    print(f"Compartir (Host):  http://{hostname}:{PORT}")

    try:
        from waitress import serve
        print("Servidor Waitress multi-hilo activo (8 hilos)...")
        serve(app, host="0.0.0.0", port=PORT, threads=8)
    except ImportError:
        print("Waitress no instalado. Usando Flask threaded (instala con: pip install waitress)")
        app.run(host="0.0.0.0", port=PORT, debug=False, threaded=True)