import argparse
from datetime import date, datetime, timedelta
import json
import os
import sqlite3
from typing import Any, Dict, List, Optional    
import pandas as pd
import pyodbc

from app_embudo.config import ASESORES_REPUESTOS, DB_CACHE
from app_embudo.core.business_rules import (
    aplicar_exclusion_clientes,
    aplicar_exclusion_productos,
    obtener_reglas_activas,
)


try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

SQL_SERVER_HOST = os.getenv("SQL_SERVER_HOST") or os.getenv("SPRING_DB_SERVER", "172.16.70.51,1433")
SQL_SERVER_DB = os.getenv("SQL_SERVER_DB") or os.getenv("SPRING_DB_NAME", "Spring")
SQL_SERVER_USER = os.getenv("SQL_SERVER_USER") or os.getenv("SPRING_DB_USER", "uvis")
SQL_SERVER_PASS = os.getenv("SQL_SERVER_PASS") or os.getenv("SPRING_DB_PWD", "")
SQLITE_DB_PATH = DB_CACHE


SQL_VELOCIMETRO_DIARIO_HIBRIDO = """
WITH CatalogoVendedores AS (
    SELECT
        LTRIM(RTRIM(CAST(Vendedor AS VARCHAR(20)))) AS id_vendedor,
        MAX(LTRIM(RTRIM(Nvendedor))) AS vendedor
    FROM CR_inComprobanteAcum WITH (NOLOCK)
    WHERE FechaEmision >= DATEADD(MONTH, -6, GETDATE())
    GROUP BY LTRIM(RTRIM(CAST(Vendedor AS VARCHAR(20))))
),
Movimientos AS (
    -- 1. Dias cerrados desde acumulado oficial excluyendo transferencias gratuitas (TipoVenta = 013)
    SELECT
        CONVERT(VARCHAR(10), CR.FechaEmision, 23) AS fecha,
        CONVERT(VARCHAR(19), CR.FechaEmision, 120) AS fecha_hora,
        LTRIM(RTRIM(CAST(CR.Comprobante AS VARCHAR(30)))) AS comprobante,
        LTRIM(RTRIM(COALESCE(CR.TipoComprobante, ''))) AS tipo_comprobante,
        COALESCE(
            NULLIF(LTRIM(RTRIM(CAST(IC_REF.Vendedor AS VARCHAR(20)))), ''),
            LTRIM(RTRIM(CAST(CR.Vendedor AS VARCHAR(20))))
        ) AS id_vendedor,
        CASE
            WHEN NULLIF(LTRIM(RTRIM(CAST(IC_REF.Vendedor AS VARCHAR(20)))), '') IS NOT NULL
                 AND LTRIM(RTRIM(CAST(IC_REF.Vendedor AS VARCHAR(20)))) <> LTRIM(RTRIM(CAST(CR.Vendedor AS VARCHAR(20))))
            THEN COALESCE(CV_IC.vendedor, LTRIM(RTRIM(CAST(IC_REF.Vendedor AS VARCHAR(20)))))
            ELSE LTRIM(RTRIM(CR.Nvendedor))
        END AS vendedor,
        LTRIM(RTRIM(CR.Nsucursal)) AS sucursal,
        CASE GM.DescripcionLocal
            WHEN 'LIMA'  THEN 'CENTRO'
            WHEN 'NORTE' THEN 'NORTE'
            WHEN 'SUR'   THEN 'SUR'
            ELSE 'OTROS'
        END AS region_mayor,
        LTRIM(RTRIM(COALESCE(CR.NCliente, ''))) AS cliente_nombre,
        LTRIM(RTRIM(COALESCE(CR.clienteruc, ''))) AS cliente_ruc,
        LTRIM(RTRIM(COALESCE(CD.Componente, ''))) AS codigo_repuesto,
        LTRIM(RTRIM(COALESCE(IM.DescripcionLocal, ''))) AS descripcion_repuesto,
        CASE WHEN CR.TipoComprobante <> 'NC'
             THEN (CD.MontoBrutoExt - CD.MontoDescuentoExt)
             ELSE 0
        END AS venta_bruta_usd,
        CASE WHEN CR.TipoComprobante = 'NC'
             THEN (CD.MontoBrutoExt - CD.MontoDescuentoExt) * -1
             ELSE 0
        END AS notas_credito_usd,
        (CD.MontoBrutoExt - CD.MontoDescuentoExt) *
            CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END AS venta_neta_usd,
        IM.Item AS item_raw,
        COALESCE(IM.PrecioUnitarioDolares, 0) AS costo_mast_usd,
        CD.Cantidad * CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END AS cantidad
    FROM IN_ComprobanteDetalle CD WITH (NOLOCK)
    INNER JOIN CR_inComprobanteAcum CR WITH (NOLOCK)
        ON CD.UnidadReplicacion = CR.UnidadReplicacion
        AND CD.companyowner = CR.companyowner
        AND CD.Comprobante = CR.Comprobante
    LEFT JOIN IN_Comprobante IC_REF WITH (NOLOCK)
        ON IC_REF.UnidadReplicacion = CR.UnidadReplicacion
        AND IC_REF.companyowner = CR.companyowner
        AND IC_REF.Comprobante = CR.Comprobante
    LEFT JOIN CatalogoVendedores CV_IC
        ON CV_IC.id_vendedor = LTRIM(RTRIM(CAST(IC_REF.Vendedor AS VARCHAR(20))))
    INNER JOIN WH_ItemMast IM WITH (NOLOCK)
        ON CD.Componente = IM.Item
    INNER JOIN WH_ClaseLinea CL WITH (NOLOCK)
        ON IM.Linea = CL.Linea
    INNER JOIN WH_ClaseFamilia CF WITH (NOLOCK)
        ON CF.Linea = IM.Linea
        AND CF.Familia = IM.Familia
    INNER JOIN WH_ClaseGrupoLinea GGL WITH (NOLOCK)
        ON CL.GrupoLinea = GGL.GrupoLinea
    LEFT JOIN AC_Sucursal S WITH (NOLOCK)
        ON CR.Sucursal = S.Sucursal
    LEFT JOIN AC_SucursalGrupo SG WITH (NOLOCK)
        ON S.SucursalGrupo = SG.SucursalGrupo
    LEFT JOIN AC_SucursalGrupoMAYOR GM WITH (NOLOCK)
        ON SG.SucursalGrupoMayor = GM.SucursalGrupoMayor
    WHERE
        CD.TipoComponente = 'A'
        AND IM.linea NOT IN ('03','09','10','05','08','13','11','12','14','18')
        AND LTRIM(RTRIM(COALESCE(IC_REF.Estado, ''))) <> 'AN'
        AND (
            LTRIM(RTRIM(COALESCE(IC_REF.TipoVenta, ''))) <> '013'
            OR (
                COALESCE(NULLIF(LTRIM(RTRIM(CAST(IC_REF.Vendedor AS VARCHAR(20)))), ''), LTRIM(RTRIM(CAST(CR.Vendedor AS VARCHAR(20))))) = '449'
                AND UPPER(LTRIM(RTRIM(COALESCE(CR.NCliente, '')))) LIKE '%ATAUCUSI SILVA RONAL%'
            )
        )
        AND CR.FechaEmision >= ?
        AND CR.FechaEmision < ?

    UNION ALL

    -- 2. Movimientos en vivo del dia en curso excluyendo transferencias gratuitas (TipoVenta = 013)
    SELECT
        CONVERT(VARCHAR(10), IC.FechaEmision, 23) AS fecha,
        CONVERT(VARCHAR(19), IC.FechaEmision, 120) AS fecha_hora,
        LTRIM(RTRIM(CAST(IC.Comprobante AS VARCHAR(30)))) AS comprobante,
        LTRIM(RTRIM(COALESCE(IC.TipoComprobante, ''))) AS tipo_comprobante,
        LTRIM(RTRIM(CAST(IC.Vendedor AS VARCHAR(20)))) AS id_vendedor,
        COALESCE(CV.vendedor, LTRIM(RTRIM(CAST(IC.Vendedor AS VARCHAR(20))))) AS vendedor,
        LTRIM(RTRIM(COALESCE(S.DescripcionLocal, ''))) AS sucursal,
        CASE GM.DescripcionLocal
            WHEN 'LIMA'  THEN 'CENTRO'
            WHEN 'NORTE' THEN 'NORTE'
            WHEN 'SUR'   THEN 'SUR'
            ELSE 'OTROS'
        END AS region_mayor,
        LTRIM(RTRIM(COALESCE(IC.ClienteNombres, ''))) AS cliente_nombre,
        LTRIM(RTRIM(COALESCE(IC.ClienteRUC, ''))) AS cliente_ruc,
        LTRIM(RTRIM(COALESCE(CD.Componente, ''))) AS codigo_repuesto,
        LTRIM(RTRIM(COALESCE(IM.DescripcionLocal, ''))) AS descripcion_repuesto,
        CASE WHEN IC.TipoComprobante <> 'NC'
             THEN (CD.MontoBrutoExt - CD.MontoDescuentoExt)
             ELSE 0
        END AS venta_bruta_usd,
        CASE WHEN IC.TipoComprobante = 'NC'
             THEN (CD.MontoBrutoExt - CD.MontoDescuentoExt) * -1
             ELSE 0
        END AS notas_credito_usd,
        (CD.MontoBrutoExt - CD.MontoDescuentoExt) *
            CASE WHEN IC.TipoComprobante = 'NC' THEN -1 ELSE 1 END AS venta_neta_usd,
        IM.Item AS item_raw,
        COALESCE(IM.PrecioUnitarioDolares, 0) AS costo_mast_usd,
        CD.Cantidad * CASE WHEN IC.TipoComprobante = 'NC' THEN -1 ELSE 1 END AS cantidad
    FROM IN_Comprobante IC WITH (NOLOCK)
    INNER JOIN IN_ComprobanteDetalle CD WITH (NOLOCK)
        ON CD.UnidadReplicacion = IC.UnidadReplicacion
        AND CD.companyowner = IC.companyowner
        AND CD.Comprobante = IC.Comprobante
    INNER JOIN WH_ItemMast IM WITH (NOLOCK)
        ON CD.Componente = IM.Item
    INNER JOIN WH_ClaseLinea CL WITH (NOLOCK)
        ON IM.Linea = CL.Linea
    INNER JOIN WH_ClaseFamilia CF WITH (NOLOCK)
        ON CF.Linea = IM.Linea
        AND CF.Familia = IM.Familia
    INNER JOIN WH_ClaseGrupoLinea GGL WITH (NOLOCK)
        ON CL.GrupoLinea = GGL.GrupoLinea
    LEFT JOIN CatalogoVendedores CV
        ON CV.id_vendedor = LTRIM(RTRIM(CAST(IC.Vendedor AS VARCHAR(20))))
    LEFT JOIN AC_Sucursal S WITH (NOLOCK)
        ON IC.Sucursal = S.Sucursal
    LEFT JOIN AC_SucursalGrupo SG WITH (NOLOCK)
        ON S.SucursalGrupo = SG.SucursalGrupo
    LEFT JOIN AC_SucursalGrupoMAYOR GM WITH (NOLOCK)
        ON SG.SucursalGrupoMayor = GM.SucursalGrupoMayor
    WHERE
        CD.TipoComponente = 'A'
        AND IM.linea NOT IN ('03','09','10','05','08','13','11','12','14','18')
        AND IC.Estado <> 'AN'
        AND (
            LTRIM(RTRIM(COALESCE(IC.TipoVenta, ''))) <> '013'
            OR (
                LTRIM(RTRIM(CAST(IC.Vendedor AS VARCHAR(20)))) = '449'
                AND UPPER(LTRIM(RTRIM(COALESCE(IC.ClienteNombres, '')))) LIKE '%ATAUCUSI SILVA RONAL%'
            )
        )
        AND IC.TipoComprobante IN ('FA', 'BV', 'NC', 'DR', 'LD')
        AND IC.FechaEmision >= ?
        AND IC.FechaEmision < ?
        AND NOT EXISTS (
            SELECT 1
            FROM CR_inComprobanteAcum CR2 WITH (NOLOCK)
            WHERE CR2.UnidadReplicacion = IC.UnidadReplicacion
              AND CR2.companyowner = IC.companyowner
              AND CR2.Comprobante = IC.Comprobante
              AND CR2.FechaEmision >= ?
              AND CR2.FechaEmision < ?
        )
),
SkusFecha AS (
    SELECT DISTINCT item_raw, fecha
    FROM Movimientos
),
CostoKardexFecha AS (
    SELECT
        SF.item_raw,
        SF.fecha,
        K.PrecioUnitarioDolares AS costo_kardex_usd
    FROM SkusFecha SF
    OUTER APPLY (
        SELECT TOP 1
            K1.PrecioUnitarioDolares
        FROM WH_Kardex K1 WITH (NOLOCK)
        WHERE K1.Item = SF.item_raw
          AND K1.Periodo >= CONVERT(VARCHAR(6), DATEADD(MONTH, -24, CAST(SF.fecha AS DATE)), 112)
          AND K1.Fecha < DATEADD(DAY, 1, CAST(SF.fecha AS DATE))
          AND ISNULL(K1.PrecioUnitarioDolares, 0) > 0
        ORDER BY K1.Periodo DESC, K1.Fecha DESC
    ) K
)
SELECT
    M.fecha,
    MAX(M.fecha_hora) AS fecha_hora,
    M.comprobante,
    M.tipo_comprobante,
    M.id_vendedor,
    MAX(M.vendedor) AS vendedor,
    M.sucursal,
    M.region_mayor,
    M.cliente_nombre,
    M.cliente_ruc,
    M.codigo_repuesto,
    M.descripcion_repuesto,
    CAST(SUM(M.venta_bruta_usd) AS DECIMAL(18, 2)) AS venta_bruta_usd,
    CAST(SUM(M.notas_credito_usd) AS DECIMAL(18, 2)) AS notas_credito_usd,
    CAST(SUM(M.venta_neta_usd) AS DECIMAL(18, 2)) AS venta_neta_usd,
    CAST(SUM(COALESCE(NULLIF(CK.costo_kardex_usd, 0), M.costo_mast_usd, 0) * M.cantidad) AS DECIMAL(18, 2)) AS costo_usd,
    CAST(SUM(COALESCE(M.costo_mast_usd, 0) * M.cantidad) AS DECIMAL(18, 2)) AS costo_maestro_usd,
    CAST(SUM(M.cantidad) AS DECIMAL(18, 2)) AS cantidad
FROM Movimientos M
LEFT JOIN CostoKardexFecha CK
    ON CK.item_raw = M.item_raw
   AND CK.fecha = M.fecha
GROUP BY
    M.fecha,
    M.comprobante,
    M.tipo_comprobante,
    M.id_vendedor,
    M.sucursal,
    M.region_mayor,
    M.cliente_nombre,
    M.cliente_ruc,
    M.codigo_repuesto,
    M.descripcion_repuesto
"""


DDL_SQLITE_VELOCIMETRO = """
CREATE TABLE IF NOT EXISTS velocimetro_oficial (
    anno                INTEGER NOT NULL,
    mes                 INTEGER NOT NULL,
    id_vendedor         TEXT    NOT NULL,
    vendedor            TEXT    NOT NULL,
    tipo_entidad        TEXT    NOT NULL,
    region_principal    TEXT,
    sucursal_principal  TEXT,
    venta_bruta_usd     REAL    NOT NULL DEFAULT 0,
    notas_credito_usd   REAL    NOT NULL DEFAULT 0,
    venta_neta_usd      REAL    NOT NULL DEFAULT 0,
    costo_usd           REAL    NOT NULL DEFAULT 0,
    utilidad_usd        REAL    NOT NULL DEFAULT 0,
    margen_pct          REAL    NOT NULL DEFAULT 0,
    cuota_usd           REAL    NOT NULL DEFAULT 0,
    avance_pct          REAL    NOT NULL DEFAULT 0,
    dif_cuota_usd       REAL    NOT NULL DEFAULT 0,
    actualizado_en      TEXT    NOT NULL,
    PRIMARY KEY (anno, mes, id_vendedor)
);
"""


DDL_SQLITE_VELOCIMETRO_DIARIO = """
CREATE TABLE IF NOT EXISTS velocimetro_oficial_diario (
    anno                INTEGER NOT NULL,
    mes                 INTEGER NOT NULL,
    fecha               TEXT    NOT NULL,
    id_vendedor         TEXT    NOT NULL,
    venta_bruta_usd     REAL    NOT NULL DEFAULT 0,
    notas_credito_usd   REAL    NOT NULL DEFAULT 0,
    venta_neta_usd      REAL    NOT NULL DEFAULT 0,
    costo_usd           REAL    NOT NULL DEFAULT 0,
    actualizado_en      TEXT    NOT NULL,
    PRIMARY KEY (anno, mes, fecha, id_vendedor)
);
"""


DDL_SQLITE_VELOCIMETRO_DETALLE = """
CREATE TABLE IF NOT EXISTS velocimetro_oficial_detalle (
    anno                 INTEGER NOT NULL,
    mes                  INTEGER NOT NULL,
    fecha                TEXT    NOT NULL,
    fecha_hora           TEXT    NOT NULL DEFAULT '',
    comprobante          TEXT    NOT NULL DEFAULT '',
    tipo_comprobante     TEXT    NOT NULL DEFAULT '',
    id_vendedor          TEXT    NOT NULL,
    vendedor             TEXT    NOT NULL,
    sucursal             TEXT    NOT NULL DEFAULT '',
    region_mayor         TEXT    NOT NULL DEFAULT '',
    cliente_nombre       TEXT    NOT NULL DEFAULT '',
    cliente_ruc          TEXT    NOT NULL DEFAULT '',
    codigo_repuesto      TEXT    NOT NULL DEFAULT '',
    descripcion_repuesto TEXT    NOT NULL DEFAULT '',
    venta_bruta_usd      REAL    NOT NULL DEFAULT 0,
    notas_credito_usd    REAL    NOT NULL DEFAULT 0,
    venta_neta_usd       REAL    NOT NULL DEFAULT 0,
    costo_usd            REAL    NOT NULL DEFAULT 0,
    costo_maestro_usd    REAL    NOT NULL DEFAULT 0,
    cantidad             REAL    NOT NULL DEFAULT 1,
    actualizado_en       TEXT    NOT NULL
);
"""


def obtener_driver_sqlserver() -> str:
    drivers = pyodbc.drivers()
    preferidos = [
        "ODBC Driver 18 for SQL Server",
        "ODBC Driver 17 for SQL Server",
        "SQL Server Native Client 11.0",
        "SQL Server",
    ]
    for drv in preferidos:
        if drv in drivers:
            return drv
    raise RuntimeError(f"No se encontro driver ODBC de SQL Server. Instalados: {drivers}")


def get_sqlserver_connection() -> pyodbc.Connection:
    driver = obtener_driver_sqlserver()
    partes = [
        f"DRIVER={{{driver}}}",
        f"SERVER={SQL_SERVER_HOST}",
        f"DATABASE={SQL_SERVER_DB}",
        f"UID={SQL_SERVER_USER}",
        f"PWD={SQL_SERVER_PASS}",
    ]
    if "18" in driver or "17" in driver:
        partes.append("TrustServerCertificate=yes")
        partes.append("Encrypt=no")
    conn_str = ";".join(partes) + ";"
    return pyodbc.connect(conn_str, timeout=30)


def calcular_rango_mes(anno: int, mes: int) -> tuple[str, str]:
    fecha_inicio = date(anno, mes, 1)
    hoy = datetime.now().date()
    if mes == 12:
        fecha_fin = date(anno + 1, 1, 1)
    else:
        fecha_fin = date(anno, mes + 1, 1)
    if anno == hoy.year and mes == hoy.month:
        fecha_fin = hoy + timedelta(days=1)
    return fecha_inicio.isoformat(), fecha_fin.isoformat()


def clasificar_entidad(nombre_vendedor: str) -> str:
    upper = (nombre_vendedor or "").upper()
    if "TALLER" in upper:
        return "TALLER"
    if "CONCESI" in upper:
        return "CONCESIONARIO"
    if "OFICINA" in upper:
        return "OFICINA"
    return "ASESOR"


def aplicar_reglas_a_detalle(df_raw: pd.DataFrame, anno: int, mes: int) -> pd.DataFrame:
    if df_raw.empty:
        return df_raw
    try:
        reglas = obtener_reglas_activas()
    except Exception:
        return df_raw

    df_eval = df_raw.copy()
    df_eval["Cliente_Nombre"] = df_eval["cliente_nombre"]
    df_eval["Cliente_RUC"] = df_eval["cliente_ruc"]
    df_eval["Cod_Asesor_Norm"] = df_eval["id_vendedor"].map(
        lambda x: str(x).strip().zfill(3) if str(x).strip().isdigit() else str(x).strip()
    )
    df_eval["Mes"] = f"{anno}-{mes:02d}"
    df_eval["Codigo_Repuesto"] = df_eval["codigo_repuesto"]
    df_eval["Descripcion_Repuesto"] = df_eval["descripcion_repuesto"]

    df_eval, _ = aplicar_exclusion_clientes(df_eval, reglas.get("clientes", []))
    df_eval, _ = aplicar_exclusion_productos(df_eval, reglas.get("productos", []))
    return df_eval[df_raw.columns].copy()


def obtener_velocimetro_diario_raw(anno: int, mes: int) -> pd.DataFrame:
    fecha_inicio, fecha_fin = calcular_rango_mes(anno, mes)
    with get_sqlserver_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            SQL_VELOCIMETRO_DIARIO_HIBRIDO,
            [fecha_inicio, fecha_fin, fecha_inicio, fecha_fin, fecha_inicio, fecha_fin],
        )
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()

    df = pd.DataFrame.from_records(rows, columns=columns)
    if df.empty:
        return df

    for col in ["venta_bruta_usd", "notas_credito_usd", "venta_neta_usd", "costo_usd", "costo_maestro_usd"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).round(2)

    for col in [
        "fecha", "fecha_hora", "comprobante", "tipo_comprobante", "id_vendedor", "vendedor", "sucursal", "region_mayor",
        "cliente_nombre", "cliente_ruc", "codigo_repuesto", "descripcion_repuesto",
    ]:
        df[col] = df[col].fillna("").astype(str).str.strip()

    # Normalizar nombre oficial del asesor cuando Sistemas reasigna Vendedor directo en IN_Comprobante
    mapa_oficial = {
        (str(k).strip().zfill(3) if str(k).strip().isdigit() else str(k).strip()): str(v.get("nombre") or "").strip()
        for k, v in ASESORES_REPUESTOS.items()
        if v.get("nombre")
    }
    def _resolver_nombre_vendedor(row):
        cod_raw = str(row["id_vendedor"] or "").strip()
        cod_norm = cod_raw.zfill(3) if cod_raw.isdigit() else cod_raw
        if cod_norm in mapa_oficial:
            return mapa_oficial[cod_norm]
        return str(row["vendedor"] or cod_raw).strip()

    df["vendedor"] = df.apply(_resolver_nombre_vendedor, axis=1)
    return df


def consolidar_mensual_desde_diario(df_raw: pd.DataFrame) -> pd.DataFrame:
    if df_raw.empty:
        return pd.DataFrame()

    base_reg = (
        df_raw.groupby(["id_vendedor", "vendedor", "sucursal", "region_mayor"], as_index=False)
        .agg(venta_neta_usd=("venta_neta_usd", "sum"))
        .sort_values(["id_vendedor", "venta_neta_usd"], ascending=[True, False])
        .drop_duplicates(subset=["id_vendedor"], keep="first")
        .rename(columns={"sucursal": "sucursal_principal", "region_mayor": "region_principal"})
    )

    cons = df_raw.groupby("id_vendedor", as_index=False).agg(
        venta_bruta_usd=("venta_bruta_usd", "sum"),
        notas_credito_usd=("notas_credito_usd", "sum"),
        venta_neta_usd=("venta_neta_usd", "sum"),
        costo_usd=("costo_maestro_usd", "sum"),
    )

    df = pd.merge(
        cons,
        base_reg[["id_vendedor", "vendedor", "sucursal_principal", "region_principal"]],
        on="id_vendedor",
        how="left",
    )
    df["utilidad_usd"] = (df["venta_neta_usd"] - df["costo_usd"]).round(2)
    df["margen_pct"] = df.apply(
        lambda r: round(((r["venta_neta_usd"] - r["costo_usd"]) / r["venta_neta_usd"]) * 100.0, 2)
        if r["venta_neta_usd"] != 0
        else 0.0,
        axis=1,
    )
    for col in ["venta_bruta_usd", "notas_credito_usd", "venta_neta_usd", "costo_usd", "utilidad_usd", "margen_pct"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).round(2)

    df["tipo_entidad"] = df["vendedor"].apply(clasificar_entidad)
    return df


def obtener_velocimetro_oficial(anno: int, mes: int) -> pd.DataFrame:
    df_raw = obtener_velocimetro_diario_raw(anno, mes)
    df_filtrado = aplicar_reglas_a_detalle(df_raw, anno, mes)
    return consolidar_mensual_desde_diario(df_filtrado)


def construir_payload(
    df: pd.DataFrame,
    anno: int,
    mes: int,
    cuotas_por_id: Optional[Dict[str, float]] = None,
) -> List[Dict[str, Any]]:
    cuotas_por_id = cuotas_por_id or {}
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    records: List[Dict[str, Any]] = []

    for row in df.to_dict(orient="records"):
        id_vend = row["id_vendedor"]
        id_norm = id_vend.zfill(3) if id_vend.isdigit() else id_vend
        cuota = float(cuotas_por_id.get(id_norm, cuotas_por_id.get(id_vend, 0.0)))
        venta_neta = float(row["venta_neta_usd"])
        avance_pct = round((venta_neta / cuota) * 100, 2) if cuota > 0 else 0.0
        dif_cuota = round(venta_neta - cuota, 2) if cuota > 0 else 0.0

        records.append({
            "anno": anno,
            "mes": mes,
            "id_vendedor": id_vend,
            "vendedor": row["vendedor"],
            "tipo_entidad": row["tipo_entidad"],
            "region_principal": row["region_principal"],
            "sucursal_principal": row["sucursal_principal"],
            "venta_bruta_usd": float(row["venta_bruta_usd"]),
            "notas_credito_usd": float(row["notas_credito_usd"]),
            "venta_neta_usd": venta_neta,
            "costo_usd": float(row["costo_usd"]),
            "utilidad_usd": float(row["utilidad_usd"]),
            "margen_pct": float(row["margen_pct"]),
            "cuota_usd": cuota,
            "avance_pct": avance_pct,
            "dif_cuota_usd": dif_cuota,
            "actualizado_en": timestamp,
        })
    return records


def construir_payload_diario(df_raw: pd.DataFrame, anno: int, mes: int) -> List[Dict[str, Any]]:
    if df_raw.empty:
        return []
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    g = df_raw.groupby(["fecha", "id_vendedor"], as_index=False).agg(
        venta_bruta_usd=("venta_bruta_usd", "sum"),
        notas_credito_usd=("notas_credito_usd", "sum"),
        venta_neta_usd=("venta_neta_usd", "sum"),
        costo_usd=("costo_maestro_usd", "sum"),
    )
    records: List[Dict[str, Any]] = []
    for row in g.to_dict(orient="records"):
        records.append({
            "anno": anno,
            "mes": mes,
            "fecha": str(row["fecha"]),
            "fecha_hora": str(row.get("fecha_hora") or ""),
            "comprobante": str(row.get("comprobante") or "").strip(),
            "tipo_comprobante": str(row.get("tipo_comprobante") or "").strip(),
            "id_vendedor": str(row["id_vendedor"]).strip(),
            "venta_bruta_usd": round(float(row["venta_bruta_usd"]), 2),
            "notas_credito_usd": round(float(row["notas_credito_usd"]), 2),
            "venta_neta_usd": round(float(row["venta_neta_usd"]), 2),
            "costo_usd": round(float(row["costo_usd"]), 2),
            "cantidad": round(float(row.get("cantidad", 1) or 1), 2),
            "actualizado_en": timestamp,
        })
    return records


def construir_payload_detalle(df_raw: pd.DataFrame, anno: int, mes: int) -> List[Dict[str, Any]]:
    if df_raw.empty:
        return []
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    records: List[Dict[str, Any]] = []
    for row in df_raw.to_dict(orient="records"):
        records.append({
            "anno": anno,
            "mes": mes,
            "fecha": str(row["fecha"]),
            "fecha_hora": str(row.get("fecha_hora") or ""),
            "comprobante": str(row.get("comprobante") or "").strip(),
            "tipo_comprobante": str(row.get("tipo_comprobante") or "").strip(),
            "id_vendedor": str(row["id_vendedor"]).strip(),
            "vendedor": str(row["vendedor"]).strip(),
            "sucursal": str(row["sucursal"]).strip(),
            "region_mayor": str(row["region_mayor"]).strip(),
            "cliente_nombre": str(row["cliente_nombre"]).strip(),
            "cliente_ruc": str(row["cliente_ruc"]).strip(),
            "codigo_repuesto": str(row["codigo_repuesto"]).strip(),
            "descripcion_repuesto": str(row["descripcion_repuesto"]).strip(),
            "venta_bruta_usd": round(float(row["venta_bruta_usd"]), 2),
            "notas_credito_usd": round(float(row["notas_credito_usd"]), 2),
            "venta_neta_usd": round(float(row["venta_neta_usd"]), 2),
            "costo_usd": round(float(row["costo_usd"]), 2),
            "costo_maestro_usd": round(float(row["costo_maestro_usd"]), 2),
            "cantidad": round(float(row.get("cantidad", 1) or 1), 2),
            "actualizado_en": timestamp,
        })
    return records


def guardar_en_sqlite(
    records: List[Dict[str, Any]],
    records_diarios: Optional[List[Dict[str, Any]]] = None,
    records_detalle: Optional[List[Dict[str, Any]]] = None,
    anno: Optional[int] = None,
    mes: Optional[int] = None,
    db_path: str = SQLITE_DB_PATH,
) -> int:
    if not records and not records_diarios and not records_detalle:
        return 0

    sql_insert = """
    INSERT INTO velocimetro_oficial (
        anno, mes, id_vendedor, vendedor, tipo_entidad,
        region_principal, sucursal_principal,
        venta_bruta_usd, notas_credito_usd, venta_neta_usd,
        costo_usd, utilidad_usd, margen_pct,
        cuota_usd, avance_pct, dif_cuota_usd, actualizado_en
    )
    VALUES (
        :anno, :mes, :id_vendedor, :vendedor, :tipo_entidad,
        :region_principal, :sucursal_principal,
        :venta_bruta_usd, :notas_credito_usd, :venta_neta_usd,
        :costo_usd, :utilidad_usd, :margen_pct,
        :cuota_usd, :avance_pct, :dif_cuota_usd, :actualizado_en
    )
    ON CONFLICT(anno, mes, id_vendedor) DO UPDATE SET
        vendedor = excluded.vendedor,
        tipo_entidad = excluded.tipo_entidad,
        region_principal = excluded.region_principal,
        sucursal_principal = excluded.sucursal_principal,
        venta_bruta_usd = excluded.venta_bruta_usd,
        notas_credito_usd = excluded.notas_credito_usd,
        venta_neta_usd = excluded.venta_neta_usd,
        costo_usd = excluded.costo_usd,
        utilidad_usd = excluded.utilidad_usd,
        margen_pct = excluded.margen_pct,
        cuota_usd = excluded.cuota_usd,
        avance_pct = excluded.avance_pct,
        dif_cuota_usd = excluded.dif_cuota_usd,
        actualizado_en = excluded.actualizado_en;
    """

    sql_insert_diario = """
    INSERT INTO velocimetro_oficial_diario (
        anno, mes, fecha, id_vendedor,
        venta_bruta_usd, notas_credito_usd, venta_neta_usd, costo_usd, actualizado_en
    )
    VALUES (
        :anno, :mes, :fecha, :id_vendedor,
        :venta_bruta_usd, :notas_credito_usd, :venta_neta_usd, :costo_usd, :actualizado_en
    )
    ON CONFLICT(anno, mes, fecha, id_vendedor) DO UPDATE SET
        venta_bruta_usd = excluded.venta_bruta_usd,
        notas_credito_usd = excluded.notas_credito_usd,
        venta_neta_usd = excluded.venta_neta_usd,
        costo_usd = excluded.costo_usd,
        actualizado_en = excluded.actualizado_en;
    """

    sql_insert_detalle = """
    INSERT INTO velocimetro_oficial_detalle (
        anno, mes, fecha, fecha_hora, comprobante, tipo_comprobante, id_vendedor, vendedor, sucursal, region_mayor,
        cliente_nombre, cliente_ruc, codigo_repuesto, descripcion_repuesto,
        venta_bruta_usd, notas_credito_usd, venta_neta_usd, costo_usd, costo_maestro_usd, cantidad, actualizado_en
    )
    VALUES (
        :anno, :mes, :fecha, :fecha_hora, :comprobante, :tipo_comprobante, :id_vendedor, :vendedor, :sucursal, :region_mayor,
        :cliente_nombre, :cliente_ruc, :codigo_repuesto, :descripcion_repuesto,
        :venta_bruta_usd, :notas_credito_usd, :venta_neta_usd, :costo_usd, :costo_maestro_usd, :cantidad, :actualizado_en
    );
    """

    with sqlite3.connect(db_path, timeout=60) as conn:
        conn.execute("PRAGMA busy_timeout = 60000")
        conn.execute(DDL_SQLITE_VELOCIMETRO)
        conn.execute(DDL_SQLITE_VELOCIMETRO_DIARIO)
        _cols_det = [r[1] for r in conn.execute("PRAGMA table_info(velocimetro_oficial_detalle)").fetchall()]
        if _cols_det and "comprobante" not in _cols_det:
            conn.execute("DROP TABLE velocimetro_oficial_detalle")
        _cols_det = [r[1] for r in conn.execute("PRAGMA table_info(velocimetro_oficial_detalle)").fetchall()]
        if _cols_det and "comprobante" not in _cols_det:
            conn.execute("DROP TABLE velocimetro_oficial_detalle")
        conn.execute(DDL_SQLITE_VELOCIMETRO_DETALLE)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_vel_det_per_fecha ON velocimetro_oficial_detalle (anno, mes, fecha)"
        )
        if anno is not None and mes is not None:
            conn.execute("DELETE FROM velocimetro_oficial WHERE anno = ? AND mes = ?", (anno, mes))
            conn.execute("DELETE FROM velocimetro_oficial_diario WHERE anno = ? AND mes = ?", (anno, mes))
            conn.execute("DELETE FROM velocimetro_oficial_detalle WHERE anno = ? AND mes = ?", (anno, mes))
        if records:
            conn.executemany(sql_insert, records)
        if records_diarios:
            conn.executemany(sql_insert_diario, records_diarios)
        if records_detalle:
            conn.executemany(sql_insert_detalle, records_detalle)
        conn.commit()
    return len(records)


def cargar_cuotas_desde_config(anno: int, mes: int, config_db: str = "config_negocio.db") -> Dict[str, float]:
    cuotas: Dict[str, float] = {}
    if not os.path.exists(config_db):
        return cuotas
    with sqlite3.connect(config_db) as conn:
        rows = conn.execute(
            "SELECT cod_asesor, meta_venta_usd FROM metas_asesores_periodo WHERE periodo IN (?, ?) AND meta_venta_usd > 0",
            (f"{anno}_{mes:02d}", f"{anno}-{mes:02d}"),
        ).fetchall()
    for cod, meta in rows:
        k = str(cod or "").strip()
        if k.isdigit():
            k = k.zfill(3)
        if k:
            cuotas[k] = float(meta or 0.0)
    return cuotas


def sincronizar_mes(
    anno: int,
    mes: int,
    cuotas_por_id: Optional[Dict[str, float]] = None,
    exportar_json: bool = True,
) -> List[Dict[str, Any]]:
    if cuotas_por_id is None:
        cuotas_por_id = cargar_cuotas_desde_config(anno, mes)
    df_raw = obtener_velocimetro_diario_raw(anno, mes)
    df_filtrado = aplicar_reglas_a_detalle(df_raw, anno, mes)
    df_mes = consolidar_mensual_desde_diario(df_filtrado)
    records = construir_payload(df_mes, anno, mes, cuotas_por_id=cuotas_por_id)
    records_diarios = construir_payload_diario(df_filtrado, anno, mes)
    records_detalle = construir_payload_detalle(df_raw, anno, mes)
    guardar_en_sqlite(
        records,
        records_diarios=records_diarios,
        records_detalle=records_detalle,
        anno=anno,
        mes=mes,
    )

    if exportar_json:
        output_file = f"velocimetro_{anno}_{mes:02d}.json"
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(records, f, ensure_ascii=False, indent=2)

    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sincroniza el velocimetro oficial y detalle de ventas.")
    parser.add_argument("--mes", type=str, default=None, help="Periodo en formato YYYY-MM (por defecto: mes actual).")
    args = parser.parse_args()

    hoy = datetime.now()
    if args.mes:
        partes = args.mes.strip().replace("_", "-").split("-")
        anno_obj, mes_obj = int(partes[0]), int(partes[1])
    else:
        anno_obj, mes_obj = hoy.year, hoy.month

    print(f"Driver seleccionado: {obtener_driver_sqlserver()} | Periodo: {anno_obj}-{mes_obj:02d}")
    registros = sincronizar_mes(anno_obj, mes_obj, cuotas_por_id=None, exportar_json=True)
    tot_neto = sum(r["venta_neta_usd"] for r in registros)
    print(f"Registros sincronizados ({anno_obj}-{mes_obj:02d}) en {SQLITE_DB_PATH}: {len(registros)} | Total neto mes (sin gratuitas/excluidos): ${tot_neto:,.2f}")
