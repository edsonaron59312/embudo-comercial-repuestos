import os
import re
import threading
from datetime import datetime
import numpy as np
import pandas as pd

from app_embudo.config import ASESORES_REPUESTOS, COTIZADORES_NOMBRES
from app_embudo.core.db import get_cache_conn
from app_embudo.core.settings import settings

DATA_CACHE = {}
MONTH_CACHE = {}
CACHE_LOCK = threading.Lock()
SYNC_LOCK = threading.Lock()


def _db_wal_signature(path: str):
    mt_main = round(os.path.getmtime(path), 3) if os.path.exists(path) else 0.0
    wal = f"{path}-wal"
    if os.path.exists(wal):
        return (mt_main, round(os.path.getmtime(wal), 3), os.path.getsize(wal))
    return (mt_main, 0.0, 0)


def limpiar_cache_ram(solo_vistas: bool = False):
    with CACHE_LOCK:
        DATA_CACHE.clear()
        if not solo_vistas:
            MONTH_CACHE.clear()


def tabla_existe(conn, table_name):
    cur = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table_name,)
    )
    return cur.fetchone() is not None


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
        opciones.append({"value": "HISTORICO", "label": f"Todo el Historico ({len(periodos_mes)} meses)"})
    anios = sorted({p.split("_")[0] for p in periodos_mes}, reverse=True)
    for anio in anios:
        meses_anio = [p for p in periodos_mes if p.startswith(f"{anio}_")]
        if len(meses_anio) > 1:
            opciones.append({"value": f"ANIO_{anio}", "label": f"Todo el Año {anio} ({len(meses_anio)} meses)"})
    for p in periodos_mes:
        opciones.append({"value": p, "label": p.replace("_", "-")})
    return opciones


def obtener_ultima_sync(conn, periodo):
    fechas_ctrl = []
    cur_t = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'sync_control%'"
    )
    tablas_ctrl = [r[0] for r in cur_t.fetchall()]

    p_guion = periodo.replace("_", "-")
    for tbl in tablas_ctrl:
        try:
            cols = {r[1] for r in conn.execute(f"PRAGMA table_info({tbl})").fetchall()}
            col_fecha = next(
                (
                    c
                    for c in ("ultima_corrida_local", "ultima_sync_sql", "ultima_sync", "fecha_sync", "updated_at")
                    if c in cols
                ),
                None,
            )
            if not col_fecha:
                continue
            col_clave = next((c for c in ("clave", "periodo", "tabla") if c in cols), None)

            if col_clave and re.match(r"^\d{4}_\d{2}$", periodo):
                row = conn.execute(
                    f"SELECT MAX({col_fecha}) FROM {tbl} WHERE {col_clave} LIKE ? OR {col_clave} LIKE ?",
                    (f"%{periodo}%", f"%{p_guion}%"),
                ).fetchone()
            elif col_clave and periodo.startswith("ANIO_"):
                anio = periodo.replace("ANIO_", "")
                row = conn.execute(
                    f"SELECT MAX({col_fecha}) FROM {tbl} WHERE {col_clave} LIKE ?",
                    (f"%{anio}%",),
                ).fetchone()
            else:
                row = conn.execute(f"SELECT MAX({col_fecha}) FROM {tbl}").fetchone()

            if row and row[0]:
                fechas_ctrl.append(str(row[0]).strip()[:19])
        except Exception:
            continue

    ahora_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    fechas_validas = [f for f in fechas_ctrl if re.match(r"^\d{4}-\d{2}-\d{2}", f) and f <= ahora_str]
    if fechas_validas:
        return max(fechas_validas)

    # Respaldo solo si no existe registro en sync_control, ignorando horas futuras
    fechas_doc = []
    if re.match(r"^\d{4}_\d{2}$", periodo):
        for tbl_doc, col_doc in ((f"cotizaciones_{periodo}", "Fecha_Cotizacion"), (f"pedidos_{periodo}", "Fecha_Pedido")):
            if tabla_existe(conn, tbl_doc):
                try:
                    row = conn.execute(f"SELECT MAX({col_doc}) FROM {tbl_doc}").fetchone()
                    if row and row[0]:
                        f_str = str(row[0]).strip()[:19]
                        if re.match(r"^\d{4}-\d{2}-\d{2}", f_str) and f_str <= ahora_str:
                            fechas_doc.append(f_str)
                except Exception:
                    continue

    if fechas_doc:
        return max(fechas_doc)
    return datetime.fromtimestamp(os.path.getmtime(settings.db_cache)).strftime("%Y-%m-%d %H:%M:%S")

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


_MAP_ASE_NOMBRE = {k: v["nombre"] for k, v in ASESORES_REPUESTOS.items()}
_MAP_ASE_CVEND = {k: v["c_vendedor"] for k, v in ASESORES_REPUESTOS.items()}
_MAP_ASE_ZONA = {k: v["zona"] for k, v in ASESORES_REPUESTOS.items()}
_MAP_ASE_UBI = {k: v["ubi"] for k, v in ASESORES_REPUESTOS.items()}
_MAP_ASE_ESTADO = {k: v["estado"] for k, v in ASESORES_REPUESTOS.items()}
_MAP_COT_LABEL = {k: f"{v} ({k})" for k, v in COTIZADORES_NOMBRES.items()}


def filtrar_y_enriquecer_asesores(df, col_nombre_asesor):
    if df.empty or "Cod_Asesor" not in df.columns:
        return df.iloc[0:0].copy() if not df.empty else df
    s = df["Cod_Asesor"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    cod_norm = np.where(s.str.isdigit(), s.str.zfill(3), s)
    mask = pd.Series(cod_norm, index=df.index).isin(ASESORES_REPUESTOS.keys())
    if not mask.any():
        return df.iloc[0:0].copy()
    df = df.loc[mask].copy()
    df["Cod_Asesor_Norm"] = cod_norm[mask.to_numpy()]
    df[col_nombre_asesor] = df["Cod_Asesor_Norm"].map(_MAP_ASE_NOMBRE)
    df["C_Vendedor"] = df["Cod_Asesor_Norm"].map(_MAP_ASE_CVEND)
    df["Zona_Asesor"] = df["Cod_Asesor_Norm"].map(_MAP_ASE_ZONA)
    df["Ubi_Asesor"] = df["Cod_Asesor_Norm"].map(_MAP_ASE_UBI)
    df["Estado_Asesor"] = df["Cod_Asesor_Norm"].map(_MAP_ASE_ESTADO)
    return df


def limpiar_columnas_texto(df, cols, id_cols=None):
    if df.empty:
        return df
    id_set = set(id_cols or [])
    for col in cols:
        if col not in df.columns:
            continue
        s = df[col]
        if pd.api.types.is_numeric_dtype(s) and col not in id_set:
            continue
        mask_na = s.isna()
        stripped = s.astype(str).str.strip()
        if col in id_set:
            stripped = stripped.str.replace(r"\.0$", "", regex=True)
        mask_empty = mask_na | (stripped == "") | (stripped == "None") | (stripped == "nan")
        df[col] = stripped.mask(mask_empty, None)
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
    return df.rename(columns=renames) if renames else df


def leer_tablas_periodo_raw(conn, periodos_lista):
    dfs_cot, dfs_ped, dfs_fac, dfs_nc = [], [], [], []
    for p in periodos_lista:
        for pref, lst in [("cotizaciones", dfs_cot), ("pedidos", dfs_ped), ("facturas", dfs_fac), ("notas_credito", dfs_nc)]:
            tbl = f"{pref}_{p}"
            if tabla_existe(conn, tbl):
                d = pd.read_sql(f"SELECT * FROM {tbl}", conn)
                if not d.empty:
                    d["Periodo_Tabla"] = p
                    lst.append(d)
    if not periodos_lista:
        for tbl, lst in [("cotizaciones", dfs_cot), ("pedidos", dfs_ped), ("facturas", dfs_fac), ("notas_credito", dfs_nc)]:
            if tabla_existe(conn, tbl):
                d = pd.read_sql(f"SELECT * FROM {tbl}", conn)
                if not d.empty:
                    d["Periodo_Tabla"] = "CONSOLIDADO"
                    lst.append(d)

    return (
        pd.concat(dfs_cot, ignore_index=True) if dfs_cot else pd.DataFrame(),
        pd.concat(dfs_ped, ignore_index=True) if dfs_ped else pd.DataFrame(),
        pd.concat(dfs_fac, ignore_index=True) if dfs_fac else pd.DataFrame(),
        pd.concat(dfs_nc, ignore_index=True) if dfs_nc else pd.DataFrame(),
    )


def preprocesar_dataframes(df_cot, df_ped, df_fac, df_nc, meta_global):
    df_cot = filtrar_y_enriquecer_asesores(df_cot, "Asesor_Cotizo")
    df_ped = filtrar_y_enriquecer_asesores(df_ped, "Asesor")
    df_fac = filtrar_y_enriquecer_asesores(normalizar_esquema_facturas(df_fac), "Asesor_Fac")
    df_nc = filtrar_y_enriquecer_asesores(df_nc, "Asesor_NC")

    if not df_cot.empty:
        asegurar_columnas(df_cot, {
            "Periodo_Tabla": None, "NumeroDocumento_Cot": None, "Fecha_Vencimiento": None,
            "Situacion_Cotizacion": None, "Motivo_Rechazo": None, "Motivo_Anulacion": None,
            "Usuario_Creador": None, "Ultimo_Usuario": None, "Cliente_Cod": None,
            "Cliente_RUC": None, "Moneda": "EX", "Tipo_Cambio": 1.0,
            "Monto_Descuento_Cot_USD": 0.0, "Monto_Pedido_USD": 0.0,
            "Monto_Facturado_USD": 0.0, "Costo_Ref_Unit_USD": 0.0,
            "Horas_Cot_a_Pedido": None, "Fecha_Pedido": None,
            "Fecha_Factura": None, "Hora_Cotizacion": -1,
        })
        f_str = df_cot["Fecha_Cotizacion"].astype(str)
        df_cot["Dia"] = f_str.str.slice(0, 10)
        df_cot["Mes"] = f_str.str.slice(0, 7)
        limpiar_columnas_texto(
            df_cot,
            ["Nro_Cotizacion", "NumeroDocumento_Cot", "Estado_Cotizacion", "Situacion_Cotizacion",
             "Motivo_Rechazo", "Motivo_Anulacion", "Asesor_Cotizo", "Usuario_Creador", "Ultimo_Usuario",
             "Sucursal", "Zona_Asesor", "Ubi_Asesor", "Estado_Asesor", "Cliente_Cod", "Cliente_Nombre",
             "Cliente_RUC", "Codigo_Repuesto", "Descripcion_Repuesto", "Marca", "Linea_Producto",
             "Almacen", "Moneda", "Tiene_Pedido", "Nro_Pedido_Ref", "Tiene_Factura", "Nro_Factura_Ref", "Estatus_Embudo"],
            id_cols=["Nro_Cotizacion", "NumeroDocumento_Cot", "Cliente_Cod", "Cliente_RUC", "Codigo_Repuesto", "Nro_Pedido_Ref", "Nro_Factura_Ref"],
        )
        df_cot["Usuario_Creador"] = df_cot["Usuario_Creador"].str.upper()
        df_cot["Ultimo_Usuario"] = df_cot["Ultimo_Usuario"].str.upper()
        df_cot["Cotizador_Nombre"] = df_cot["Usuario_Creador"].map(COTIZADORES_NOMBRES).fillna(df_cot["Usuario_Creador"]).fillna("SIN_USUARIO")
        df_cot["Cotizador_Label"] = df_cot["Usuario_Creador"].map(_MAP_COT_LABEL).fillna(df_cot["Usuario_Creador"])
        df_cot["Linea_Clean"] = df_cot["Linea_Producto"].fillna("SIN LINEA")
        df_cot["Hora_Int"] = pd.to_numeric(df_cot["Hora_Cotizacion"], errors="coerce").fillna(-1).astype(int)
        df_cot["Dt_Cot"] = pd.to_datetime(df_cot["Fecha_Cotizacion"], errors="coerce")
        df_cot["Dt_Ped"] = pd.to_datetime(df_cot["Fecha_Pedido"], errors="coerce")
        df_cot["Dt_Fac"] = pd.to_datetime(df_cot["Fecha_Factura"], errors="coerce")
        df_cot["Es_Ped_Int"] = (df_cot["Tiene_Pedido"] == "SI").astype(int)
        df_cot["Es_Fac_Int"] = (df_cot["Tiene_Factura"] == "SI").astype(int)
        for num_col in ["Cantidad_Cotizada", "Monto_Cotizado_Neto_USD", "Monto_Descuento_Cot_USD", "Monto_Pedido_USD", "Monto_Facturado_USD", "Costo_Ref_Unit_USD"]:
            df_cot[num_col] = pd.to_numeric(df_cot[num_col], errors="coerce").fillna(0.0)
        df_cot["Monto_Ped_Cot_Helper"] = np.where(df_cot["Tiene_Pedido"] == "SI", df_cot["Monto_Cotizado_Neto_USD"], 0.0)
        df_cot["Monto_Fact_Cot_Helper"] = np.where(df_cot["Tiene_Factura"] == "SI", df_cot["Monto_Cotizado_Neto_USD"], 0.0)
        if meta_global["tiene_stock"] and not meta_global["df_st"].empty:
            df_cot = df_cot.merge(meta_global["df_st"], on=["Codigo_Repuesto", "Almacen"], how="left")
            df_cot["Stock_Disponible"] = df_cot["Stock_Disponible"].fillna(0)
        else:
            df_cot["Stock_Disponible"] = None

    if not df_ped.empty:
        asegurar_columnas(df_ped, {
            "Periodo_Tabla": None, "NumeroDocumento_Ped": None, "Usuario_Creador": None,
            "Ultimo_Usuario": None, "Cliente_RUC": None, "Cantidad_Facturada_Real": 0.0,
            "Cantidad_Por_Atender": 0.0, "Monto_NC_USD": 0.0,
            "Monto_Neto_Post_NC_USD": None, "Fecha_Factura": None, "Hora_Pedido": -1,
        })
        fp_str = df_ped["Fecha_Pedido"].astype(str)
        df_ped["Dia"] = fp_str.str.slice(0, 10)
        df_ped["Mes"] = fp_str.str.slice(0, 7)
        limpiar_columnas_texto(
            df_ped,
            ["Nro_Pedido", "NumeroDocumento_Ped", "Estado_Pedido", "Origen_Pedido", "Nro_Cotizacion_Origen",
             "Asesor", "Usuario_Creador", "Ultimo_Usuario", "Sucursal", "Zona_Asesor", "Ubi_Asesor",
             "Estado_Asesor", "Cliente_Nombre", "Cliente_RUC", "Codigo_Repuesto", "Descripcion_Repuesto",
             "Marca", "Linea_Producto", "Almacen", "Tiene_Factura", "Nro_Factura_Ref", "Nro_NC_Ref", "Estatus_Pedido_Embudo"],
            id_cols=["Nro_Pedido", "NumeroDocumento_Ped", "Nro_Cotizacion_Origen", "Cliente_RUC", "Codigo_Repuesto", "Nro_Factura_Ref", "Nro_NC_Ref"],
        )
        df_ped["Usuario_Creador"] = df_ped["Usuario_Creador"].str.upper()
        df_ped["Ultimo_Usuario"] = df_ped["Ultimo_Usuario"].str.upper()
        df_ped["Cotizador_Nombre"] = df_ped["Usuario_Creador"].map(COTIZADORES_NOMBRES).fillna(df_ped["Usuario_Creador"]).fillna("SIN_USUARIO")
        df_ped["Hora_Int"] = pd.to_numeric(df_ped["Hora_Pedido"], errors="coerce").fillna(-1).astype(int)
        df_ped["Es_Fac_Int"] = (df_ped["Tiene_Factura"] == "SI").astype(int)
        for num_col in ["Cantidad_Pedida", "Cantidad_Facturada_Real", "Cantidad_Por_Atender", "Monto_Pedido_Neto_USD", "Monto_Facturado_Pedido_USD", "Monto_NC_USD"]:
            df_ped[num_col] = pd.to_numeric(df_ped[num_col], errors="coerce").fillna(0.0)
        if df_ped["Monto_Neto_Post_NC_USD"].notna().any():
            df_ped["Monto_Neto_Efectivo_USD"] = pd.to_numeric(df_ped["Monto_Neto_Post_NC_USD"], errors="coerce").fillna(0.0)
        else:
            df_ped["Monto_Neto_Efectivo_USD"] = df_ped["Monto_Facturado_Pedido_USD"]
        if meta_global["tiene_stock"] and not meta_global["df_st"].empty:
            df_ped = df_ped.merge(meta_global["df_st"], on=["Codigo_Repuesto", "Almacen"], how="left")
            df_ped["Stock_Disponible"] = df_ped["Stock_Disponible"].fillna(0)
        else:
            df_ped["Stock_Disponible"] = None

    if not df_fac.empty:
        asegurar_columnas(df_fac, {
            "Periodo_Tabla": None, "Nro_Factura": None, "Fecha_Factura": None,
            "Estado_Factura": "FA", "Estatus_Factura_Embudo": "FACTURADO",
            "Nro_Pedido_Origen": None, "Nro_Cotizacion_Origen": None,
            "Usuario_Creador": None, "Cliente_Nombre": None, "Cliente_RUC": None,
            "Codigo_Repuesto": None, "Descripcion_Repuesto": None, "Marca": None,
            "Linea_Producto": None, "Almacen": None, "Cantidad_Facturada": 0.0,
            "Precio_Unit_USD": 0.0, "Monto_Facturado_Neto_USD": 0.0, "Monto_NC_USD": 0.0,
        })
        ff_str = df_fac["Fecha_Factura"].astype(str)
        df_fac["Dia"] = ff_str.str.slice(0, 10)
        df_fac["Mes"] = ff_str.str.slice(0, 7)
        limpiar_columnas_texto(
            df_fac,
            ["Nro_Factura", "Estado_Factura", "Estatus_Factura_Embudo", "Nro_Pedido_Origen",
             "Nro_Cotizacion_Origen", "Asesor_Fac", "Usuario_Creador", "Sucursal", "Zona_Asesor",
             "Ubi_Asesor", "Estado_Asesor", "Cliente_Nombre", "Cliente_RUC", "Codigo_Repuesto",
             "Descripcion_Repuesto", "Marca", "Linea_Producto", "Almacen"],
            id_cols=["Nro_Factura", "Nro_Pedido_Origen", "Nro_Cotizacion_Origen", "Cliente_RUC", "Codigo_Repuesto"],
        )
        df_fac["Usuario_Creador"] = df_fac["Usuario_Creador"].str.upper()
        df_fac["Cotizador_Nombre"] = df_fac["Usuario_Creador"].map(COTIZADORES_NOMBRES).fillna(df_fac["Usuario_Creador"]).fillna("SIN_USUARIO")
        for num_col in ["Cantidad_Facturada", "Precio_Unit_USD", "Monto_Facturado_Neto_USD", "Monto_NC_USD"]:
            df_fac[num_col] = pd.to_numeric(df_fac[num_col], errors="coerce").fillna(0.0)
        df_fac["Monto_Neto_Post_NC_Fac_USD"] = df_fac["Monto_Facturado_Neto_USD"] - df_fac["Monto_NC_USD"].abs()
        if meta_global["tiene_stock"] and not meta_global["df_st"].empty:
            df_fac = df_fac.merge(meta_global["df_st"], on=["Codigo_Repuesto", "Almacen"], how="left")
            df_fac["Stock_Disponible"] = df_fac["Stock_Disponible"].fillna(0)
        else:
            df_fac["Stock_Disponible"] = None

    if not df_nc.empty:
        asegurar_columnas(df_nc, {"Periodo_Tabla": None, "Nro_Pedido_Origen": None, "Cliente_RUC": None})
        fn_str = df_nc["Fecha_NC"].astype(str)
        df_nc["Dia"] = fn_str.str.slice(0, 10)
        df_nc["Mes"] = fn_str.str.slice(0, 7)
        limpiar_columnas_texto(
            df_nc,
            ["Nro_NC", "Nro_Pedido_Origen", "Asesor_NC", "Vendedor_Asignado", "Sucursal",
             "Zona_Asesor", "Ubi_Asesor", "Estado_Asesor", "Linea_Producto", "Cliente_Nombre", "Cliente_RUC", "Motivo_NC_SUNAT"],
            id_cols=["Nro_NC", "Nro_Pedido_Origen", "Cliente_RUC"],
        )
        df_nc["Monto_NC_Neto_USD"] = pd.to_numeric(df_nc["Monto_NC_Neto_USD"], errors="coerce").fillna(0.0)

    return df_cot, df_ped, df_fac, df_nc


def _firma_particion_mes(conn, periodo: str, incluir_sumas: bool = False) -> tuple:
    """Firma liviana para detectar si un mes especifico cambio en SQLite.

    En el mes activo (incluir_sumas=True), incluye sumas monetarias para detectar
    transiciones in-place (ej. pedido existente que pasa a facturado sin cambiar COUNT/MAX).
    """
    partes = []
    specs = (
        (f"cotizaciones_{periodo}", "Fecha_Cotizacion", "Monto_Cotizado_Neto_USD"),
        (f"pedidos_{periodo}", "Fecha_Pedido", "Monto_Facturado_Pedido_USD"),
        (f"facturas_{periodo}", "Fecha_Factura", "Monto_Facturado_Neto_USD"),
        (f"notas_credito_{periodo}", "Fecha_NC", "Monto_NC_Neto_USD"),
    )
    for tbl, col_f, col_m in specs:
        if tabla_existe(conn, tbl):
            try:
                if incluir_sumas:
                    r = conn.execute(
                        f'SELECT COUNT(*), MAX("{col_f}"), ROUND(COALESCE(SUM("{col_m}"), 0), 2) FROM "{tbl}"'
                    ).fetchone()
                    partes.append((tbl, int(r[0] or 0), str(r[1] or ""), float(r[2] or 0.0)))
                else:
                    r = conn.execute(f'SELECT COUNT(*), MAX("{col_f}") FROM "{tbl}"').fetchone()
                    partes.append((tbl, int(r[0] or 0), str(r[1] or "")))
            except Exception:
                r = conn.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()
                partes.append((tbl, int(r[0] or 0), ""))
    return tuple(partes)


def _asegurar_meta_locked():
    db_path = settings.db_cache
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"No existe {db_path}.")
    db_sig = _db_wal_signature(db_path)
    prev_meta = DATA_CACHE.get("__meta__")
    if not prev_meta or prev_meta["db_sig"] != db_sig:
        # Invalidar vistas compuestas, pero conservar MONTH_CACHE para meses cerrados cuyas tablas no cambiaron
        DATA_CACHE.clear()
        conn = get_cache_conn()
        try:
            periodos_mes = listar_periodos(conn)
            opciones_periodo = construir_opciones_periodo(periodos_mes)
            tiene_stock = tabla_existe(conn, "stock_actual")
            stock_sig = (0, 0.0)
            df_st = pd.DataFrame()
            if tiene_stock:
                try:
                    rs = conn.execute(
                        "SELECT COUNT(*), ROUND(COALESCE(SUM(Stock_Disponible), 0), 2) FROM stock_actual"
                    ).fetchone()
                    stock_sig = (int(rs[0] or 0), float(rs[1] or 0.0))
                except Exception:
                    stock_sig = (-1, 0.0)
                # Reutilizar DataFrame de stock en RAM si no cambio (ahorra ~350ms de lectura + limpieza)
                if prev_meta and prev_meta.get("stock_sig") == stock_sig and not prev_meta.get("df_st", pd.DataFrame()).empty:
                    df_st = prev_meta["df_st"]
                else:
                    df_st = pd.read_sql("SELECT Codigo_Repuesto, Almacen, Stock_Disponible FROM stock_actual", conn)
                    if not df_st.empty:
                        limpiar_columnas_texto(df_st, ["Codigo_Repuesto", "Almacen"], id_cols=["Codigo_Repuesto"])
                    stock_sig = (len(df_st), round(float(df_st["Stock_Disponible"].sum()), 2)) if not df_st.empty else (0, 0.0)

            mes_activo = periodos_mes[0] if periodos_mes else ""
            prev_firmas = prev_meta.get("firmas_mes", {}) if prev_meta else {}
            firmas_mes = {}
            for p in periodos_mes:
                es_act = (p == mes_activo)
                if (not es_act) and (p in MONTH_CACHE) and (p in prev_firmas):
                    # Mes historico cerrado ya residente en RAM: evitar 4 consultas SQLite por cada mes pasado
                    firmas_mes[p] = prev_firmas[p]
                else:
                    firmas_mes[p] = _firma_particion_mes(conn, p, incluir_sumas=es_act)
            ultima_sync_activo = obtener_ultima_sync(conn, mes_activo) if mes_activo else ""
        finally:
            conn.close()
        meta_global = {
            "db_sig": db_sig,
            "mtime": db_sig[0],
            "stock_sig": stock_sig,
            "mes_activo": mes_activo,
            "ultima_sync_activo": ultima_sync_activo,
            "firmas_mes": firmas_mes,
            "periodos_mes": periodos_mes,
            "opciones_periodo": opciones_periodo,
            "tiene_stock": tiene_stock,
            "df_st": df_st,
        }
        DATA_CACHE["__meta__"] = meta_global
        return meta_global
    return prev_meta


def _obtener_mes_preprocesado_locked(conn_opt, periodo: str, meta_global: dict):
    """Devuelve DataFrames preprocesados de un mes individual reutilizando MONTH_CACHE si no cambio.

    Los meses historicos cerrados NO dependen de stock_sig, evitando recargar 24 meses (45s)
    cada vez que cambia 1 unidad de stock del dia actual.
    """
    es_activo = bool(periodo and periodo == meta_global.get("mes_activo"))
    firma_actual = (
        (meta_global["firmas_mes"].get(periodo), meta_global["stock_sig"])
        if es_activo
        else (meta_global["firmas_mes"].get(periodo),)
    )
    entry = MONTH_CACHE.get(periodo)
    if entry is not None and entry["firma"] == firma_actual:
        if es_activo and meta_global.get("ultima_sync_activo"):
            entry["ultima_sync"] = meta_global["ultima_sync_activo"]
        return entry, conn_opt

    if conn_opt is None:
        conn_opt = get_cache_conn()
    raw = leer_tablas_periodo_raw(conn_opt, [periodo])
    ultima_sync = (
        meta_global.get("ultima_sync_activo")
        if (es_activo and meta_global.get("ultima_sync_activo"))
        else obtener_ultima_sync(conn_opt, periodo)
    )
    df_cot, df_ped, df_fac, df_nc = preprocesar_dataframes(*raw, meta_global)
    entry = {
        "firma": firma_actual,
        "ultima_sync": ultima_sync,
        "df_cot": df_cot,
        "df_ped": df_ped,
        "df_fac": df_fac,
        "df_nc": df_nc,
    }
    MONTH_CACHE[periodo] = entry
    return entry, conn_opt


def _concatenar_meses_locked(periodos_lista: list[str], meta_global: dict, label_sync: str):
    if not periodos_lista:
        conn = get_cache_conn()
        try:
            raw = leer_tablas_periodo_raw(conn, [])
            ultima_sync = obtener_ultima_sync(conn, label_sync)
        finally:
            conn.close()
        df_cot, df_ped, df_fac, df_nc = preprocesar_dataframes(*raw, meta_global)
        return ultima_sync, df_cot, df_ped, df_fac, df_nc

    conn_lazy = None
    cots, peds, facs, ncs, syncs = [], [], [], [], []
    try:
        for p in periodos_lista:
            entry, conn_lazy = _obtener_mes_preprocesado_locked(conn_lazy, p, meta_global)
            if not entry["df_cot"].empty:
                cots.append(entry["df_cot"])
            if not entry["df_ped"].empty:
                peds.append(entry["df_ped"])
            if not entry["df_fac"].empty:
                facs.append(entry["df_fac"])
            if not entry["df_nc"].empty:
                ncs.append(entry["df_nc"])
            if entry["ultima_sync"]:
                syncs.append(entry["ultima_sync"])
    finally:
        if conn_lazy is not None:
            conn_lazy.close()

    ultima_sync = max(syncs) if syncs else datetime.fromtimestamp(os.path.getmtime(settings.db_cache)).strftime("%Y-%m-%d %H:%M:%S")
    return (
        ultima_sync,
        pd.concat(cots, ignore_index=True) if cots else pd.DataFrame(),
        pd.concat(peds, ignore_index=True) if peds else pd.DataFrame(),
        pd.concat(facs, ignore_index=True) if facs else pd.DataFrame(),
        pd.concat(ncs, ignore_index=True) if ncs else pd.DataFrame(),
    )


def _cargar_historico_locked(meta_global):
    cached_hist = DATA_CACHE.get("__HISTORICO__")
    if cached_hist is not None:
        return cached_hist
    ultima_sync, df_cot, df_ped, df_fac, df_nc = _concatenar_meses_locked(
        meta_global["periodos_mes"], meta_global, "HISTORICO"
    )
    hist_pack = {"ultima_sync": ultima_sync, "df_cot": df_cot, "df_ped": df_ped, "df_fac": df_fac, "df_nc": df_nc}
    DATA_CACHE["__HISTORICO__"] = hist_pack
    return hist_pack


def obtener_historico_seguro():
    with CACHE_LOCK:
        meta_global = _asegurar_meta_locked()
        hist = _cargar_historico_locked(meta_global)
        return meta_global, hist


def get_ram_cache_stats() -> dict:
    with CACHE_LOCK:
        return {
            "months_cached_in_ram": sorted(MONTH_CACHE.keys()),
            "months_cached_count": len(MONTH_CACHE),
            "view_packs_cached": [k for k in DATA_CACHE.keys() if not str(k).startswith("__")],
        }


def _construir_pack_vista(periodo_label, es_multimes, ultima_sync, meta_global, df_cot, df_ped, df_fac, df_nc):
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

    return {
        "periodo": periodo_label,
        "es_multimes": es_multimes,
        "periodos_mes": meta_global["periodos_mes"],
        "opciones_periodo": meta_global["opciones_periodo"],
        "ultima_sync": ultima_sync,
        "tiene_stock": meta_global["tiene_stock"],
        "tiene_facturas_tbl": not df_fac.empty,
        "filtros": {
            "es_multimes": es_multimes,
            "meses": sorted([m for m in meses_set if len(m) == 7], reverse=True),
            "dias": sorted([d for d in dias_set if len(d) == 10], reverse=True),
            "ubis": sorted({v["ubi"] for v in ASESORES_REPUESTOS.values()}),
            "zonas": sorted({v["zona"] for v in ASESORES_REPUESTOS.values()}),
            "lineas": sorted(lin_set),
            "asesores": sorted(ase_activos.union(ase_con_mov)),
            "usuarios": usuarios_opts,
        },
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
            return _construir_pack_vista("HISTORICO", True, hist["ultima_sync"], meta_global, hist["df_cot"], hist["df_ped"], hist["df_fac"], hist["df_nc"])

        default_p = periodos_mes[0] if periodos_mes else "HISTORICO"
        periodo = periodo_solicitado if periodo_solicitado in valores_validos else default_p

        cached = DATA_CACHE.get(periodo)
        if cached is not None:
            return cached

        if periodo == "HISTORICO":
            hist = _cargar_historico_locked(meta_global)
            pack = _construir_pack_vista("HISTORICO", True, hist["ultima_sync"], meta_global, hist["df_cot"], hist["df_ped"], hist["df_fac"], hist["df_nc"])
            DATA_CACHE[periodo] = pack
            return pack

        if periodo.startswith("ANIO_"):
            anio = periodo.replace("ANIO_", "")
            meses_anio = [p for p in periodos_mes if p.startswith(f"{anio}_")]
            ultima_sync, df_cot, df_ped, df_fac, df_nc = _concatenar_meses_locked(meses_anio, meta_global, periodo)
            pack = _construir_pack_vista(periodo, True, ultima_sync, meta_global, df_cot, df_ped, df_fac, df_nc)
            DATA_CACHE[periodo] = pack
            return pack

        conn_lazy = None
        try:
            entry, conn_lazy = _obtener_mes_preprocesado_locked(conn_lazy, periodo, meta_global)
        finally:
            if conn_lazy is not None:
                conn_lazy.close()
        pack = _construir_pack_vista(
            periodo,
            False,
            entry["ultima_sync"],
            meta_global,
            entry["df_cot"],
            entry["df_ped"],
            entry["df_fac"],
            entry["df_nc"],
        )
        DATA_CACHE[periodo] = pack
        return pack
