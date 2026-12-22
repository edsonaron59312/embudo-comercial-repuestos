import argparse
import calendar
import os
import shutil
import sqlite3
import time
import urllib.parse
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import pyodbc
import xlsxwriter
from sqlalchemy import bindparam, create_engine, text

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

SERVER = "172.16.70.51,1433"
DATABASE = "Spring"
USERNAME = "uvis"
PASSWORD = os.getenv("SPRING_DB_PWD", "")

DB_CACHE = "cache_embudo_spring.db"
SAFETY_OVERLAP_MINUTES = 5
ID_CHUNK_SIZE = 400

# Maestro oficial de Asesores Comerciales de Repuestos
ASESORES_REPUESTOS = [
    ("575", "Luis Quispe", "C_575", "Ate", "CENTRO", "ACTIVO", None, None),
    ("895", "Carlos Saguanay Cruz", "C_895", "Ate", "CENTRO", "ACTIVO", None, None),
    ("869", "Nuria Azpilcueta Martinez", "C_869", "Ate", "CENTRO", "INACTIVO", None, None),
    ("576", "Deybi Lopez", "C_576", "Ate", "CENTRO", "ACTIVO", None, None),
    ("069", "Felipe Valladares", "C_069", "Ate", "CENTRO", "ACTIVO", None, None),
    ("449", "Sergio Trillo", "C_449", "Ate", "CENTRO", "ACTIVO", None, None),
    ("288", "Manuel Mendez", "C_288", "Trujillo", "NORTE", "INACTIVO", None, "2026-07-01"),
    ("896", "Sergio Cervantes Nuñez", "C_896", "Arequipa", "SUR", "ACTIVO", "2025-01-01", None),
    ("010", "Carlos Malpartida", "C_010", "Ate", "CENTRO", "ACTIVO", None, None),
    ("361", "Gladys Sanchez", "C_361", "Trujillo", "NORTE", "ACTIVO", None, None),
    ("021", "Javier Solis", "C_021", "Ate", "CENTRO", "ACTIVO", None, None),
    ("877", "Firo Valdivia llerena", "C_877", "Arequipa", "SUR", "INACTIVO", None, "2026-06-30"),
    ("890", "Donny Guillen Postigo", "C_890", "Arequipa", "SUR", "INACTIVO", None, None),
    ("042", "Raúl Luperdi", "C_042", "Trujillo", "NORTE", "ACTIVO", None, None),
    ("569", "Manuel Zamora", "C_569", "Chiclayo", "NORTE", "ACTIVO", None, None),
    ("296", "William Campos Tuanama", "C_296", "Ate", "CENTRO", "ACTIVO", None, "2026-07-01"),
    ("461", "Eduardo Javier Valdiviezo Nima", "C_461", "Arequipa", "SUR", "ACTIVO", None, None),
    ("882", "Gonzalo Bejarano Alvarez", "C_882", "Arequipa", "SUR", "INACTIVO", None, "2026-05-31"),
    ("401", "Melissa de Flor Calsina", "C_401", "Arequipa", "SUR", "INACTIVO", None, None),
    ("163", "Carlos Larco Chilo", "C_163", "Arequipa", "SUR", "INACTIVO", None, None),
    ("808", "Jorge Sardon Vasquez", "C_808", "Arequipa", "SUR", "INACTIVO", None, None),
    ("419", "Jorge Luis Angel Aquino", "C_419", "Trujillo", "NORTE", "INACTIVO", None, None),
    ("799", "Edgar Taboada", "C_799", "Ate", "CENTRO", "INACTIVO", None, None),
    ("831", "Henry Bryan Payano Chavez", "C_831", "Arequipa", "SUR", "INACTIVO", None, None),
    ("870", "Franz Perez Concha", "C_870", "Arequipa", "SUR", "INACTIVO", None, None),
    ("001", "OFICINA LIMA", "C_001", "Ate", "CENTRO", "ACTIVO", None, None),
    ("941", "Freddy Alarcon Baldeon", "C_941", "Ayacucho", "CENTRO", "ACTIVO", "2026-07-15", None),
    ("942", "Rene Ticona Coila", "C_942", "Arequipa", "SUR", "ACTIVO", "2026-07-15", None),
    ("999", "Nuevo", "C_999", "Trujillo", "NORTE", "ACTIVO", None, None),
    ("946", "Astrid Garrido Arizola", "C_946", "Piura", "NORTE", "ACTIVO", "2026-08-12", None),
    ("947", "Jose Maco Sanchez", "C_947", "Trujillo", "NORTE", "ACTIVO", "2026-09-01", None),
    ("030", "OFICINA AREQUIPA", "C_030", "Arequipa", "SUR", "ACTIVO", None, None),
]


def df_maestro_asesores():
    return pd.DataFrame(
        ASESORES_REPUESTOS,
        columns=[
            "Vendedor", "Nvendedor", "C_Vendedor", "Zona_Asesor",
            "Ubi_Asesor", "Estado_Asesor", "Fecha_Ingreso", "Fecha_Salida",
        ],
    )


def normalizar_cod_vendedor(val):
    if val is None or val is pd.NaT:
        return None
    if isinstance(val, (float, np.floating)):
        if np.isnan(val):
            return None
        if val.is_integer():
            return str(int(val)).zfill(3)
        return str(val).strip()
    if isinstance(val, (int, np.integer)):
        return str(int(val)).zfill(3)
    s = str(val).strip()
    if s == "":
        return None
    if s.endswith(".0") and s[:-2].isdigit():
        return s[:-2].zfill(3)
    if s.isdigit():
        return s.zfill(3)
    return s


def enriquecer_con_asesores(df, col_cod="Cod_Asesor", col_nombre="Asesor"):
    if df.empty or col_cod not in df.columns:
        return df
    out = df.copy()
    out[col_cod] = out[col_cod].apply(normalizar_cod_vendedor)
    dim = df_maestro_asesores()[
        ["Vendedor", "Nvendedor", "C_Vendedor", "Zona_Asesor", "Ubi_Asesor", "Estado_Asesor"]
    ]
    out = out.merge(dim, left_on=col_cod, right_on="Vendedor", how="left")
    out["Es_Asesor_Repuestos"] = np.where(out["Vendedor"].notna(), "SI", "NO")
    if col_nombre in out.columns:
        out[col_nombre] = out["Nvendedor"].combine_first(out[col_nombre])
    out = out.drop(columns=["Vendedor", "Nvendedor"])
    return out


def detectar_driver():
    drivers = [d for d in pyodbc.drivers() if "SQL Server" in d]
    for preferido in [
        "ODBC Driver 18 for SQL Server",
        "ODBC Driver 17 for SQL Server",
        "ODBC Driver 13 for SQL Server",
        "SQL Server Native Client 11.0",
        "SQL Server",
    ]:
        if preferido in drivers:
            return preferido
    if not drivers:
        raise RuntimeError("No se encontro driver ODBC de SQL Server.")
    return drivers[0]


def crear_engine():
    if not PASSWORD:
        raise ValueError("Define SPRING_DB_PWD en .env o variable de entorno antes de ejecutar.")
    driver = detectar_driver()
    conn_str = (
        f"DRIVER={{{driver}}};SERVER={SERVER};DATABASE={DATABASE};"
        f"UID={USERNAME};PWD={PASSWORD};Encrypt=no;TrustServerCertificate=yes;"
    )
    return create_engine(f"mssql+pyodbc:///?odbc_connect={urllib.parse.quote_plus(conn_str)}")


def rango_mes(mes_str=None):
    if mes_str:
        anio, mes = map(int, mes_str.split("-"))
    else:
        hoy = date.today()
        anio, mes = hoy.year, hoy.month
    inicio = date(anio, mes, 1)
    ultimo_dia = calendar.monthrange(anio, mes)[1]
    fin_excl = date(anio + 1, 1, 1) if mes == 12 else date(anio, mes + 1, 1)
    return (
        inicio.strftime("%Y-%m-%d"),
        fin_excl.strftime("%Y-%m-%d"),
        f"{anio}_{mes:02d}",
        f"{anio}-{mes:02d} (01 al {ultimo_dia})",
    )


def init_sqlite(conn_sq):
    conn_sq.execute("""
        CREATE TABLE IF NOT EXISTS sync_control_v5 (
            clave TEXT PRIMARY KEY,
            ultima_sync_sql TEXT NOT NULL,
            ultima_corrida_local TEXT NOT NULL,
            filas_delta INTEGER NOT NULL
        )
    """)
    df_maestro_asesores().to_sql("dim_asesores_repuestos", conn_sq, if_exists="replace", index=False)
    conn_sq.execute("CREATE INDEX IF NOT EXISTS idx_dim_asesores_pk ON dim_asesores_repuestos (Vendedor)")
    conn_sq.commit()


def obtener_watermark(conn_sq, clave):
    cur = conn_sq.execute(
        "SELECT ultima_sync_sql FROM sync_control_v5 WHERE clave = ?", (clave,)
    )
    row = cur.fetchone()
    return row[0] if row else None


def guardar_watermark(conn_sq, clave, sql_now_str, filas_delta):
    conn_sq.execute(
        """
        INSERT INTO sync_control_v5 (clave, ultima_sync_sql, ultima_corrida_local, filas_delta)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(clave) DO UPDATE SET
            ultima_sync_sql = excluded.ultima_sync_sql,
            ultima_corrida_local = excluded.ultima_corrida_local,
            filas_delta = excluded.filas_delta
        """,
        (clave, sql_now_str, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), int(filas_delta)),
    )
    conn_sq.commit()


# ==============================================================================
# CONSULTAS RAPIDAS DE IDS MODIFICADOS (TIEMPO REAL CONTRA dbo.IN_Comprobante)
# ==============================================================================
SQL_IDS_COT_DELTA = text("""
SELECT C.PedidoCotizacion AS id_doc
FROM dbo.CM_Pedido C WITH(NOLOCK)
WHERE C.TipoPedidoCotizacion = 'CT'
  AND C.FechaEmision >= :fecha_inicio AND C.FechaEmision < :fecha_fin
  AND (C.Ultimafechamodif >= :watermark OR C.FechaEmision >= :watermark)
UNION
SELECT C.PedidoCotizacion AS id_doc
FROM dbo.CM_Pedido C WITH(NOLOCK)
INNER JOIN dbo.CM_PedidoCotizacion PC WITH(NOLOCK)
    ON C.UnidadReplicacion = PC.UnidadReplicacion
    AND C.companyowner = PC.CompanyOwner
    AND C.PedidoCotizacion = PC.Cotizacion
WHERE C.TipoPedidoCotizacion = 'CT'
  AND C.FechaEmision >= :fecha_inicio AND C.FechaEmision < :fecha_fin
  AND PC.UltimaFechaModif >= :watermark
UNION
SELECT C.PedidoCotizacion AS id_doc
FROM dbo.CM_Pedido C WITH(NOLOCK)
INNER JOIN dbo.CM_PedidoCotizacion PC WITH(NOLOCK)
    ON C.UnidadReplicacion = PC.UnidadReplicacion
    AND C.companyowner = PC.CompanyOwner
    AND C.PedidoCotizacion = PC.Cotizacion
INNER JOIN dbo.CM_Pedido P WITH(NOLOCK)
    ON PC.UnidadReplicacion = P.UnidadReplicacion
    AND PC.CompanyOwner = P.companyowner
    AND PC.Pedido = P.PedidoCotizacion
WHERE C.TipoPedidoCotizacion = 'CT'
  AND C.FechaEmision >= :fecha_inicio AND C.FechaEmision < :fecha_fin
  AND P.Ultimafechamodif >= :watermark
UNION
SELECT C.PedidoCotizacion AS id_doc
FROM dbo.CM_Pedido C WITH(NOLOCK)
INNER JOIN dbo.CM_PedidoCotizacion PC WITH(NOLOCK)
    ON C.UnidadReplicacion = PC.UnidadReplicacion
    AND C.companyowner = PC.CompanyOwner
    AND C.PedidoCotizacion = PC.Cotizacion
INNER JOIN dbo.CM_PedidoComprobante PComp WITH(NOLOCK)
    ON PC.UnidadReplicacion = PComp.UnidadReplicacion
    AND PC.CompanyOwner = PComp.Companyowner
    AND PC.Pedido = PComp.PedidoCotizacion
INNER JOIN dbo.IN_Comprobante IC WITH(NOLOCK)
    ON PComp.UnidadReplicacion = IC.UnidadReplicacion
    AND PComp.Companyowner = IC.companyowner
    AND PComp.Comprobante = IC.Comprobante
WHERE C.TipoPedidoCotizacion = 'CT'
  AND C.FechaEmision >= :fecha_inicio AND C.FechaEmision < :fecha_fin
  AND (IC.FechaEmision >= :watermark OR IC.Ultimafechamodif >= :watermark);
""")

SQL_IDS_PED_DELTA = text("""
SELECT P.PedidoCotizacion AS id_doc
FROM dbo.CM_Pedido P WITH(NOLOCK)
WHERE P.TipoPedidoCotizacion = 'PE'
  AND P.FechaEmision >= :fecha_inicio AND P.FechaEmision < :fecha_fin
  AND (P.Ultimafechamodif >= :watermark OR P.FechaEmision >= :watermark)
UNION
SELECT P.PedidoCotizacion AS id_doc
FROM dbo.CM_Pedido P WITH(NOLOCK)
INNER JOIN dbo.CM_PedidoCotizacion PC WITH(NOLOCK)
    ON P.UnidadReplicacion = PC.UnidadReplicacion
    AND P.companyowner = PC.CompanyOwner
    AND P.PedidoCotizacion = PC.Pedido
WHERE P.TipoPedidoCotizacion = 'PE'
  AND P.FechaEmision >= :fecha_inicio AND P.FechaEmision < :fecha_fin
  AND PC.UltimaFechaModif >= :watermark
UNION
SELECT P.PedidoCotizacion AS id_doc
FROM dbo.CM_Pedido P WITH(NOLOCK)
INNER JOIN dbo.CM_PedidoComprobante PComp WITH(NOLOCK)
    ON P.UnidadReplicacion = PComp.UnidadReplicacion
    AND P.companyowner = PComp.Companyowner
    AND P.PedidoCotizacion = PComp.PedidoCotizacion
INNER JOIN dbo.IN_Comprobante IC WITH(NOLOCK)
    ON PComp.UnidadReplicacion = IC.UnidadReplicacion
    AND PComp.Companyowner = IC.companyowner
    AND PComp.Comprobante = IC.Comprobante
WHERE P.TipoPedidoCotizacion = 'PE'
  AND P.FechaEmision >= :fecha_inicio AND P.FechaEmision < :fecha_fin
  AND (IC.FechaEmision >= :watermark OR IC.Ultimafechamodif >= :watermark)
UNION
SELECT P.PedidoCotizacion AS id_doc
FROM dbo.IN_Comprobante IC_NC WITH(NOLOCK)
INNER JOIN dbo.CM_PedidoComprobante PComp WITH(NOLOCK)
    ON IC_NC.UnidadReplicacion = PComp.UnidadReplicacion
    AND IC_NC.companyowner = PComp.Companyowner
    AND IC_NC.ComprobanteRelacionado = PComp.Comprobante
INNER JOIN dbo.CM_Pedido P WITH(NOLOCK)
    ON PComp.UnidadReplicacion = P.UnidadReplicacion
    AND PComp.Companyowner = P.companyowner
    AND PComp.PedidoCotizacion = P.PedidoCotizacion
WHERE IC_NC.TipoComprobante = 'NC'
  AND (IC_NC.FechaEmision >= :watermark OR IC_NC.Ultimafechamodif >= :watermark)
  AND P.TipoPedidoCotizacion = 'PE'
  AND P.FechaEmision >= :fecha_inicio AND P.FechaEmision < :fecha_fin;
""")

SQL_IDS_NC_DELTA = text("""
SELECT IC.Comprobante AS id_doc
FROM dbo.IN_Comprobante IC WITH(NOLOCK)
WHERE IC.TipoComprobante = 'NC'
  AND IC.FechaEmision >= :fecha_inicio AND IC.FechaEmision < :fecha_fin
  AND (IC.FechaEmision >= :watermark OR IC.Ultimafechamodif >= :watermark);
""")


# ==============================================================================
# CONSTRUCTORES DE CONSULTA PRINCIPAL (TIEMPO REAL CONTRA dbo.IN_Comprobante)
# ==============================================================================
def build_sql_cotizaciones(con_ids=False):
    filtro_ids = "AND C.PedidoCotizacion IN :ids" if con_ids else ""
    sql = f"""
WITH Dim_Vendedor AS (
    SELECT
        LTRIM(RTRIM(Vendedor)) AS Vendedor,
        MAX(NULLIF(LTRIM(RTRIM(Nvendedor)), '')) AS NombreAsesor
    FROM dbo.CR_InComprobanteAcum WITH(NOLOCK)
    WHERE FechaEmision >= '2025-01-01'
      AND Vendedor IS NOT NULL
      AND Nvendedor IS NOT NULL
    GROUP BY LTRIM(RTRIM(Vendedor))
),
Cot_Cab AS (
    SELECT
        C.UnidadReplicacion,
        C.companyowner,
        C.PedidoCotizacion AS Nro_Cotizacion,
        C.NumeroDocumento AS NumeroDocumento_Cot,
        CONVERT(DATETIME, CONVERT(VARCHAR(19), C.FechaEmision, 120), 120) AS Fecha_Cotizacion,
        DATEPART(HOUR, C.FechaEmision) AS Hora_Cotizacion,
        CAST(C.FechaVencimiento AS DATE) AS Fecha_Vencimiento,
        NULLIF(LTRIM(RTRIM(C.Estado)), '') AS Estado_Cotizacion,
        NULLIF(LTRIM(RTRIM(C.SituacionCotizacion)), '') AS Situacion_Cotizacion,
        NULLIF(LTRIM(RTRIM(C.MotivoRechazo)), '') AS Motivo_Rechazo,
        NULLIF(LTRIM(RTRIM(C.MotivoAnulacionCotizacion)), '') AS Motivo_Anulacion,
        NULLIF(LTRIM(RTRIM(C.Vendedor)), '') AS Cod_Asesor,
        NULLIF(LTRIM(RTRIM(C.PreparadoPor)), '') AS Usuario_Creador,
        NULLIF(LTRIM(RTRIM(C.Ultimousuario)), '') AS Ultimo_Usuario,
        NULLIF(LTRIM(RTRIM(C.Sucursal)), '') AS Cod_Sucursal,
        C.Cliente AS Cliente_Cod,
        NULLIF(LTRIM(RTRIM(C.ClienteNombres)), '') AS Cliente_Nombre,
        NULLIF(LTRIM(RTRIM(C.ClienteRUC)), '') AS Cliente_RUC,
        NULLIF(LTRIM(RTRIM(C.Moneda)), '') AS Moneda,
        ISNULL(NULLIF(C.Tipocambio, 0), 1) AS Tipo_Cambio
    FROM dbo.CM_Pedido C WITH(NOLOCK)
    WHERE
        C.TipoPedidoCotizacion = 'CT'
        AND C.FechaEmision >= :fecha_inicio
        AND C.FechaEmision < :fecha_fin
        {filtro_ids}
),
Cot_Items AS (
    SELECT
        CC.UnidadReplicacion,
        CC.companyowner,
        CC.Nro_Cotizacion,
        CC.NumeroDocumento_Cot,
        CC.Fecha_Cotizacion,
        CC.Hora_Cotizacion,
        CC.Fecha_Vencimiento,
        CC.Estado_Cotizacion,
        CC.Situacion_Cotizacion,
        CC.Motivo_Rechazo,
        CC.Motivo_Anulacion,
        CC.Cod_Asesor,
        CC.Usuario_Creador,
        CC.Ultimo_Usuario,
        CC.Cod_Sucursal,
        CC.Cliente_Cod,
        CC.Cliente_Nombre,
        CC.Cliente_RUC,
        CC.Moneda,
        CC.Tipo_Cambio,
        LTRIM(RTRIM(D.Componente)) AS Codigo_Repuesto,
        MAX(NULLIF(LTRIM(RTRIM(D.DescripcionComponente)), '')) AS Descripcion_Repuesto,
        MAX(NULLIF(LTRIM(RTRIM(D.Unidad)), '')) AS Unidad,
        MAX(NULLIF(LTRIM(RTRIM(D.AlmacenCodigo)), '')) AS Almacen,
        SUM(ISNULL(D.Cantidad, 0)) AS Cantidad_Cotizada,
        AVG(
            CASE
                WHEN NULLIF(D.PrecioBase, 0) IS NULL THEN NULL
                WHEN CC.Moneda = 'LO' THEN D.PrecioBase / CC.Tipo_Cambio
                ELSE D.PrecioBase
            END
        ) AS Precio_Base_USD,
        AVG(
            CASE
                WHEN NULLIF(D.PrecioMinimo, 0) IS NULL THEN NULL
                WHEN CC.Moneda = 'LO' THEN D.PrecioMinimo / CC.Tipo_Cambio
                ELSE D.PrecioMinimo
            END
        ) AS Precio_Minimo_USD,
        SUM(
            CASE
                WHEN CC.Moneda = 'LO' THEN ISNULL(D.MontoDescuento, 0) / CC.Tipo_Cambio
                ELSE ISNULL(D.MontoDescuento, 0)
            END
        ) AS Monto_Descuento_Cot_USD,
        SUM(
            CASE
                WHEN CC.Moneda = 'LO' THEN (ISNULL(D.MontoBruto, 0) - ISNULL(D.MontoDescuento, 0)) / CC.Tipo_Cambio
                ELSE (ISNULL(D.MontoBruto, 0) - ISNULL(D.MontoDescuento, 0))
            END
        ) AS Monto_Cotizado_Neto_USD
    FROM Cot_Cab CC
    INNER JOIN dbo.CM_PedidoDetalle D WITH(NOLOCK)
        ON CC.UnidadReplicacion = D.UnidadReplicacion
        AND CC.companyowner = D.companyowner
        AND CC.Nro_Cotizacion = D.PedidoCotizacion
    WHERE D.TipoComponente = 'A'
    GROUP BY
        CC.UnidadReplicacion, CC.companyowner, CC.Nro_Cotizacion, CC.NumeroDocumento_Cot,
        CC.Fecha_Cotizacion, CC.Hora_Cotizacion, CC.Fecha_Vencimiento, CC.Estado_Cotizacion,
        CC.Situacion_Cotizacion, CC.Motivo_Rechazo, CC.Motivo_Anulacion, CC.Cod_Asesor,
        CC.Usuario_Creador, CC.Ultimo_Usuario, CC.Cod_Sucursal, CC.Cliente_Cod,
        CC.Cliente_Nombre, CC.Cliente_RUC, CC.Moneda, CC.Tipo_Cambio, LTRIM(RTRIM(D.Componente))
),
Pedidos_Rel AS (
    SELECT
        PC.UnidadReplicacion,
        PC.CompanyOwner AS companyowner,
        PC.Cotizacion AS Nro_Cotizacion,
        LTRIM(RTRIM(PD.Componente)) AS Codigo_Repuesto,
        MAX(P.PedidoCotizacion) AS Nro_Pedido_Ref,
        MIN(CONVERT(DATETIME, CONVERT(VARCHAR(19), P.FechaEmision, 120), 120)) AS Fecha_Pedido,
        MAX(NULLIF(LTRIM(RTRIM(P.Estado)), '')) AS Estado_Pedido,
        SUM(ISNULL(PD.Cantidad, 0)) AS Cantidad_Pedida,
        SUM(
            CASE
                WHEN P.Moneda = 'LO' THEN (ISNULL(PD.MontoBruto, 0) - ISNULL(PD.MontoDescuento, 0)) / ISNULL(NULLIF(P.Tipocambio, 0), 1)
                ELSE (ISNULL(PD.MontoBruto, 0) - ISNULL(PD.MontoDescuento, 0))
            END
        ) AS Monto_Pedido_USD
    FROM Cot_Cab CC
    INNER JOIN dbo.CM_PedidoCotizacion PC WITH(NOLOCK)
        ON CC.UnidadReplicacion = PC.UnidadReplicacion
        AND CC.companyowner = PC.CompanyOwner
        AND CC.Nro_Cotizacion = PC.Cotizacion
    INNER JOIN dbo.CM_Pedido P WITH(NOLOCK)
        ON PC.UnidadReplicacion = P.UnidadReplicacion
        AND PC.CompanyOwner = P.companyowner
        AND PC.Pedido = P.PedidoCotizacion
    INNER JOIN dbo.CM_PedidoDetalle PD WITH(NOLOCK)
        ON P.UnidadReplicacion = PD.UnidadReplicacion
        AND P.companyowner = PD.companyowner
        AND P.PedidoCotizacion = PD.PedidoCotizacion
    WHERE
        P.TipoPedidoCotizacion = 'PE'
        AND P.Estado <> 'AN'
        AND PD.TipoComponente = 'A'
    GROUP BY PC.UnidadReplicacion, PC.CompanyOwner, PC.Cotizacion, LTRIM(RTRIM(PD.Componente))
),
Comp_Unicos AS (
    SELECT DISTINCT
        PC.UnidadReplicacion,
        PC.CompanyOwner AS companyowner,
        PC.Cotizacion AS Nro_Cotizacion,
        PComp.Comprobante
    FROM Cot_Cab CC
    INNER JOIN dbo.CM_PedidoCotizacion PC WITH(NOLOCK)
        ON CC.UnidadReplicacion = PC.UnidadReplicacion
        AND CC.companyowner = PC.CompanyOwner
        AND CC.Nro_Cotizacion = PC.Cotizacion
    INNER JOIN dbo.CM_Pedido P WITH(NOLOCK)
        ON PC.UnidadReplicacion = P.UnidadReplicacion
        AND PC.CompanyOwner = P.companyowner
        AND PC.Pedido = P.PedidoCotizacion
    INNER JOIN dbo.CM_PedidoComprobante PComp WITH(NOLOCK)
        ON P.UnidadReplicacion = PComp.UnidadReplicacion
        AND P.companyowner = PComp.Companyowner
        AND P.PedidoCotizacion = PComp.PedidoCotizacion
    WHERE P.TipoPedidoCotizacion = 'PE' AND P.Estado <> 'AN'
),
Fact_Rel AS (
    SELECT
        CU.UnidadReplicacion,
        CU.companyowner,
        CU.Nro_Cotizacion,
        LTRIM(RTRIM(CD.Componente)) AS Codigo_Repuesto,
        MAX(CU.Comprobante) AS Nro_Factura_Ref,
        MIN(CONVERT(DATETIME, CONVERT(VARCHAR(19), IC.FechaEmision, 120), 120)) AS Fecha_Factura,
        SUM(CD.Cantidad * (CASE WHEN IC.TipoComprobante = 'NC' THEN -1 ELSE 1 END)) AS Cantidad_Facturada_Real,
        SUM((CD.MontoBrutoExt - CD.MontoDescuentoExt) * (CASE WHEN IC.TipoComprobante = 'NC' THEN -1 ELSE 1 END)) AS Monto_Facturado_USD
    FROM Comp_Unicos CU
    INNER JOIN dbo.IN_ComprobanteDetalle CD WITH(NOLOCK)
        ON CU.UnidadReplicacion = CD.UnidadReplicacion
        AND CU.companyowner = CD.companyowner
        AND CU.Comprobante = CD.Comprobante
    INNER JOIN dbo.IN_Comprobante IC WITH(NOLOCK)
        ON CD.UnidadReplicacion = IC.UnidadReplicacion
        AND CD.companyowner = IC.companyowner
        AND CD.Comprobante = IC.Comprobante
    WHERE CD.TipoComponente = 'A'
      AND IC.TipoComprobante IN ('FA', 'BV', 'NC')
      AND ISNULL(IC.Estado, '') <> 'AN'
    GROUP BY CU.UnidadReplicacion, CU.companyowner, CU.Nro_Cotizacion, LTRIM(RTRIM(CD.Componente))
)
SELECT
    CI.Nro_Cotizacion,
    CI.NumeroDocumento_Cot,
    CI.Fecha_Cotizacion,
    CI.Hora_Cotizacion,
    CI.Fecha_Vencimiento,
    CI.Estado_Cotizacion,
    CI.Situacion_Cotizacion,
    CI.Motivo_Rechazo,
    CI.Motivo_Anulacion,
    CI.Cod_Asesor,
    COALESCE(V.NombreAsesor, CI.Cod_Asesor) AS Asesor_Cotizo,
    CI.Usuario_Creador,
    CI.Ultimo_Usuario,
    NULLIF(LTRIM(RTRIM(S.DescripcionLocal)), '') AS Sucursal,
    CASE LTRIM(RTRIM(S.DescripcionLocal))
        WHEN 'LIMA OLIVOS' THEN 'SUCURSALES LIMA NORTE'
        WHEN 'LIMA OUTLET OLIVOS' THEN 'SUCURSALES LIMA NORTE'
        WHEN 'CALLAO' THEN 'SUCURSALES LIMA NORTE'
        WHEN 'LIMA' THEN 'SUCURSALES CENTRO'
        WHEN 'LIMA-ARRIOLA' THEN 'SUCURSALES CENTRO'
        WHEN 'SANTA ANITA' THEN 'SUCURSALES CENTRO'
        WHEN 'LIMA-PRIALE' THEN 'SUCURSALES CENTRO'
        WHEN 'PISCO' THEN 'SUCURSALES SUR CHICO'
        WHEN 'CHINCHA' THEN 'SUCURSALES SUR CHICO'
        WHEN 'TRUJILLO' THEN 'SUCURSALES NORTE'
        WHEN 'TRUJILLO 2' THEN 'SUCURSALES NORTE'
        WHEN 'PIURA' THEN 'SUCURSALES NORTE'
        WHEN 'PIURA OUTLET' THEN 'SUCURSALES NORTE'
        WHEN 'CHICLAYO' THEN 'SUCURSALES NORTE'
        WHEN 'AREQUIPA' THEN 'SUCURSALES SUR'
        WHEN 'CUZCO' THEN 'SUCURSALES SUR'
        WHEN 'CUZCO-TRASAN' THEN 'SUCURSALES SUR'
        WHEN 'JULIACA' THEN 'SUCURSALES SUR'
        WHEN 'ESPINAR' THEN 'SUCURSALES SUR'
        ELSE 'OTROS'
    END AS Region_Menor,
    CASE LTRIM(RTRIM(GM.DescripcionLocal))
        WHEN 'LIMA' THEN 'CENTRO'
        WHEN 'NORTE' THEN 'NORTE'
        WHEN 'SUR' THEN 'SUR'
        ELSE 'OTROS'
    END AS Region_Mayor,
    CI.Cliente_Cod,
    CI.Cliente_Nombre,
    CI.Cliente_RUC,
    CI.Codigo_Repuesto,
    CI.Descripcion_Repuesto,
    NULLIF(LTRIM(RTRIM(M.DescripcionLocal)), '') AS Marca,
    NULLIF(LTRIM(RTRIM(CL.DescripcionLocal)), '') AS Linea_Producto,
    NULLIF(LTRIM(RTRIM(CF.DescripcionLocal)), '') AS Familia_Producto,
    CI.Unidad,
    CI.Almacen,
    CI.Moneda,
    CI.Tipo_Cambio,
    CI.Cantidad_Cotizada,
    CI.Precio_Base_USD,
    CI.Precio_Minimo_USD,
    CASE WHEN CI.Cantidad_Cotizada > 0 THEN CI.Monto_Cotizado_Neto_USD / CI.Cantidad_Cotizada ELSE NULL END AS Precio_Cotizado_Unit_USD,
    NULLIF(CI.Monto_Descuento_Cot_USD, 0) AS Monto_Descuento_Cot_USD,
    CI.Monto_Cotizado_Neto_USD,
    NULLIF(IM.PrecioUnitarioDolares, 0) AS Costo_Ref_Unit_USD,
    CASE
        WHEN CI.Monto_Cotizado_Neto_USD > 0 AND ISNULL(IM.PrecioUnitarioDolares, 0) > 0
        THEN (CI.Monto_Cotizado_Neto_USD - (IM.PrecioUnitarioDolares * CI.Cantidad_Cotizada)) / CI.Monto_Cotizado_Neto_USD
        ELSE NULL
    END AS Margen_Cotizado_Pct,
    CASE WHEN PR.Nro_Pedido_Ref IS NOT NULL THEN 'SI' ELSE 'NO' END AS Tiene_Pedido,
    PR.Nro_Pedido_Ref,
    PR.Fecha_Pedido,
    PR.Estado_Pedido,
    DATEDIFF(DAY, CI.Fecha_Cotizacion, PR.Fecha_Pedido) AS Dias_Cot_a_Pedido,
    ROUND(DATEDIFF(MINUTE, CI.Fecha_Cotizacion, PR.Fecha_Pedido) / 60.0, 2) AS Horas_Cot_a_Pedido,
    PR.Cantidad_Pedida,
    PR.Monto_Pedido_USD,
    CASE WHEN FR.Nro_Factura_Ref IS NOT NULL THEN 'SI' ELSE 'NO' END AS Tiene_Factura,
    FR.Nro_Factura_Ref,
    FR.Fecha_Factura,
    FR.Cantidad_Facturada_Real,
    FR.Monto_Facturado_USD,
    CASE
        WHEN CI.Estado_Cotizacion = 'AN' THEN 'ANULADA'
        WHEN FR.Nro_Factura_Ref IS NOT NULL THEN 'FACTURADO'
        WHEN PR.Nro_Pedido_Ref IS NOT NULL THEN 'EN_PEDIDO_SIN_FACTURA'
        WHEN CI.Estado_Cotizacion = 'RE' THEN 'RECHAZADA'
        WHEN CI.Fecha_Vencimiento >= CAST(GETDATE() AS DATE) THEN 'VIGENTE_EN_GESTION'
        ELSE 'VENCIDA_NO_CONVERTIDA'
    END AS Estatus_Embudo
FROM Cot_Items CI
INNER JOIN dbo.WH_ItemMast IM WITH(NOLOCK)
    ON CI.Codigo_Repuesto = LTRIM(RTRIM(IM.Item))
LEFT JOIN dbo.WH_Marcas M WITH(NOLOCK)
    ON IM.MarcaCodigo = M.MarcaCodigo
INNER JOIN dbo.WH_ClaseLinea CL WITH(NOLOCK)
    ON IM.Linea = CL.Linea
INNER JOIN dbo.WH_ClaseFamilia CF WITH(NOLOCK)
    ON CF.Linea = IM.Linea AND CF.Familia = IM.Familia
LEFT JOIN dbo.AC_Sucursal S WITH(NOLOCK)
    ON CI.Cod_Sucursal = LTRIM(RTRIM(S.Sucursal))
LEFT JOIN dbo.AC_SucursalGrupo SG WITH(NOLOCK)
    ON S.SucursalGrupo = SG.SucursalGrupo
LEFT JOIN dbo.AC_SucursalGrupoMAYOR GM WITH(NOLOCK)
    ON SG.SucursalGrupoMayor = GM.SucursalGrupoMayor
LEFT JOIN Dim_Vendedor V
    ON CI.Cod_Asesor = V.Vendedor
LEFT JOIN Pedidos_Rel PR
    ON CI.UnidadReplicacion = PR.UnidadReplicacion
    AND CI.companyowner = PR.companyowner
    AND CI.Nro_Cotizacion = PR.Nro_Cotizacion
    AND CI.Codigo_Repuesto = PR.Codigo_Repuesto
LEFT JOIN Fact_Rel FR
    ON CI.UnidadReplicacion = FR.UnidadReplicacion
    AND CI.companyowner = FR.companyowner
    AND CI.Nro_Cotizacion = FR.Nro_Cotizacion
    AND CI.Codigo_Repuesto = FR.Codigo_Repuesto
WHERE
    IM.linea NOT IN ('03','09','10','05','08','13','11','12','14','18');
"""
    stmt = text(sql)
    if con_ids:
        stmt = stmt.bindparams(bindparam("ids", expanding=True))
    return stmt


def build_sql_pedidos(con_ids=False):
    filtro_ids = "AND P.PedidoCotizacion IN :ids" if con_ids else ""
    sql = f"""
WITH Dim_Vendedor AS (
    SELECT
        LTRIM(RTRIM(Vendedor)) AS Vendedor,
        MAX(NULLIF(LTRIM(RTRIM(Nvendedor)), '')) AS NombreAsesor
    FROM dbo.CR_InComprobanteAcum WITH(NOLOCK)
    WHERE FechaEmision >= '2025-01-01'
      AND Vendedor IS NOT NULL
      AND Nvendedor IS NOT NULL
    GROUP BY LTRIM(RTRIM(Vendedor))
),
Ped_Cab AS (
    SELECT
        P.UnidadReplicacion,
        P.companyowner,
        P.PedidoCotizacion AS Nro_Pedido,
        P.NumeroDocumento AS NumeroDocumento_Ped,
        CONVERT(DATETIME, CONVERT(VARCHAR(19), P.FechaEmision, 120), 120) AS Fecha_Pedido,
        DATEPART(HOUR, P.FechaEmision) AS Hora_Pedido,
        NULLIF(LTRIM(RTRIM(P.Estado)), '') AS Estado_Pedido,
        NULLIF(LTRIM(RTRIM(P.TipoVenta)), '') AS Tipo_Venta_ERP,
        NULLIF(LTRIM(RTRIM(P.SistemaFuente)), '') AS Sistema_Fuente,
        NULLIF(LTRIM(RTRIM(P.Vendedor)), '') AS Cod_Asesor,
        NULLIF(LTRIM(RTRIM(P.PreparadoPor)), '') AS Usuario_Creador,
        NULLIF(LTRIM(RTRIM(P.Ultimousuario)), '') AS Ultimo_Usuario,
        NULLIF(LTRIM(RTRIM(P.Sucursal)), '') AS Cod_Sucursal,
        P.Cliente AS Cliente_Cod,
        NULLIF(LTRIM(RTRIM(P.ClienteNombres)), '') AS Cliente_Nombre,
        NULLIF(LTRIM(RTRIM(P.ClienteRUC)), '') AS Cliente_RUC,
        NULLIF(LTRIM(RTRIM(P.Moneda)), '') AS Moneda,
        ISNULL(NULLIF(P.Tipocambio, 0), 1) AS Tipo_Cambio
    FROM dbo.CM_Pedido P WITH(NOLOCK)
    WHERE
        P.TipoPedidoCotizacion = 'PE'
        AND P.FechaEmision >= :fecha_inicio
        AND P.FechaEmision < :fecha_fin
        {filtro_ids}
),
Ped_Items AS (
    SELECT
        PCab.UnidadReplicacion,
        PCab.companyowner,
        PCab.Nro_Pedido,
        PCab.NumeroDocumento_Ped,
        PCab.Fecha_Pedido,
        PCab.Hora_Pedido,
        PCab.Estado_Pedido,
        PCab.Tipo_Venta_ERP,
        PCab.Sistema_Fuente,
        PCab.Cod_Asesor,
        PCab.Usuario_Creador,
        PCab.Ultimo_Usuario,
        PCab.Cod_Sucursal,
        PCab.Cliente_Cod,
        PCab.Cliente_Nombre,
        PCab.Cliente_RUC,
        PCab.Moneda,
        PCab.Tipo_Cambio,
        LTRIM(RTRIM(D.Componente)) AS Codigo_Repuesto,
        MAX(NULLIF(LTRIM(RTRIM(D.DescripcionComponente)), '')) AS Descripcion_Repuesto,
        MAX(NULLIF(LTRIM(RTRIM(D.Unidad)), '')) AS Unidad,
        MAX(NULLIF(LTRIM(RTRIM(D.AlmacenCodigo)), '')) AS Almacen,
        SUM(ISNULL(D.Cantidad, 0)) AS Cantidad_Pedida,
        SUM(ISNULL(D.CantidadPorAtender, 0)) AS Cantidad_Por_Atender,
        AVG(
            CASE
                WHEN NULLIF(D.PrecioBase, 0) IS NULL THEN NULL
                WHEN PCab.Moneda = 'LO' THEN D.PrecioBase / PCab.Tipo_Cambio
                ELSE D.PrecioBase
            END
        ) AS Precio_Base_USD,
        SUM(
            CASE
                WHEN PCab.Moneda = 'LO' THEN ISNULL(D.MontoDescuento, 0) / PCab.Tipo_Cambio
                ELSE ISNULL(D.MontoDescuento, 0)
            END
        ) AS Monto_Descuento_Ped_USD,
        SUM(
            CASE
                WHEN PCab.Moneda = 'LO' THEN (ISNULL(D.MontoBruto, 0) - ISNULL(D.MontoDescuento, 0)) / PCab.Tipo_Cambio
                ELSE (ISNULL(D.MontoBruto, 0) - ISNULL(D.MontoDescuento, 0))
            END
        ) AS Monto_Pedido_Neto_USD
    FROM Ped_Cab PCab
    INNER JOIN dbo.CM_PedidoDetalle D WITH(NOLOCK)
        ON PCab.UnidadReplicacion = D.UnidadReplicacion
        AND PCab.companyowner = D.companyowner
        AND PCab.Nro_Pedido = D.PedidoCotizacion
    WHERE D.TipoComponente = 'A'
    GROUP BY
        PCab.UnidadReplicacion, PCab.companyowner, PCab.Nro_Pedido, PCab.NumeroDocumento_Ped,
        PCab.Fecha_Pedido, PCab.Hora_Pedido, PCab.Estado_Pedido, PCab.Tipo_Venta_ERP,
        PCab.Sistema_Fuente, PCab.Cod_Asesor, PCab.Usuario_Creador, PCab.Ultimo_Usuario,
        PCab.Cod_Sucursal, PCab.Cliente_Cod, PCab.Cliente_Nombre, PCab.Cliente_RUC,
        PCab.Moneda, PCab.Tipo_Cambio, LTRIM(RTRIM(D.Componente))
),
Cot_Origen AS (
    SELECT
        PC.UnidadReplicacion,
        PC.CompanyOwner AS companyowner,
        PC.Pedido AS Nro_Pedido,
        MAX(PC.Cotizacion) AS Nro_Cotizacion_Origen,
        MIN(CONVERT(DATETIME, CONVERT(VARCHAR(19), C.FechaEmision, 120), 120)) AS Fecha_Cotizacion_Origen
    FROM Ped_Cab PCab
    INNER JOIN dbo.CM_PedidoCotizacion PC WITH(NOLOCK)
        ON PCab.UnidadReplicacion = PC.UnidadReplicacion
        AND PCab.companyowner = PC.CompanyOwner
        AND PCab.Nro_Pedido = PC.Pedido
    LEFT JOIN dbo.CM_Pedido C WITH(NOLOCK)
        ON PC.UnidadReplicacion = C.UnidadReplicacion
        AND PC.CompanyOwner = C.companyowner
        AND PC.Cotizacion = C.PedidoCotizacion
    GROUP BY PC.UnidadReplicacion, PC.CompanyOwner, PC.Pedido
),
Comp_Ped_Unicos AS (
    SELECT DISTINCT
        PComp.UnidadReplicacion,
        PComp.Companyowner AS companyowner,
        PComp.PedidoCotizacion AS Nro_Pedido,
        PComp.Comprobante
    FROM Ped_Cab PCab
    INNER JOIN dbo.CM_PedidoComprobante PComp WITH(NOLOCK)
        ON PCab.UnidadReplicacion = PComp.UnidadReplicacion
        AND PCab.companyowner = PComp.Companyowner
        AND PCab.Nro_Pedido = PComp.PedidoCotizacion
),
Fact_Ped AS (
    SELECT
        CPU.UnidadReplicacion,
        CPU.companyowner,
        CPU.Nro_Pedido,
        LTRIM(RTRIM(CD.Componente)) AS Codigo_Repuesto,
        COUNT(DISTINCT CPU.Comprobante) AS Nro_Facturas_Gen,
        MAX(CPU.Comprobante) AS Nro_Factura_Ref,
        MIN(CONVERT(DATETIME, CONVERT(VARCHAR(19), IC.FechaEmision, 120), 120)) AS Fecha_Factura,
        MAX(NULLIF(LTRIM(RTRIM(IC.ordencompra)), '')) AS NumeroOT_Factura,
        MAX(NULLIF(LTRIM(RTRIM(CR.ntaller)), '')) AS Taller_Factura,
        SUM(CD.Cantidad * (CASE WHEN IC.TipoComprobante = 'NC' THEN -1 ELSE 1 END)) AS Cantidad_Facturada_Real,
        SUM((CD.MontoBrutoExt - CD.MontoDescuentoExt) * (CASE WHEN IC.TipoComprobante = 'NC' THEN -1 ELSE 1 END)) AS Monto_Comprobante_Ref_USD
    FROM Comp_Ped_Unicos CPU
    INNER JOIN dbo.IN_ComprobanteDetalle CD WITH(NOLOCK)
        ON CPU.UnidadReplicacion = CD.UnidadReplicacion
        AND CPU.companyowner = CD.companyowner
        AND CPU.Comprobante = CD.Comprobante
    INNER JOIN dbo.IN_Comprobante IC WITH(NOLOCK)
        ON CD.UnidadReplicacion = IC.UnidadReplicacion
        AND CD.companyowner = IC.companyowner
        AND CD.Comprobante = IC.Comprobante
    LEFT JOIN dbo.CR_InComprobanteAcum CR WITH(NOLOCK)
        ON IC.UnidadReplicacion = CR.UnidadReplicacion
        AND IC.companyowner = CR.companyowner
        AND IC.Comprobante = CR.Comprobante
    WHERE CD.TipoComponente = 'A'
      AND IC.TipoComprobante IN ('FA', 'BV', 'NC')
      AND ISNULL(IC.Estado, '') <> 'AN'
    GROUP BY CPU.UnidadReplicacion, CPU.companyowner, CPU.Nro_Pedido, LTRIM(RTRIM(CD.Componente))
),
NC_Desde_Inicio AS (
    SELECT
        IC.UnidadReplicacion,
        IC.companyowner,
        IC.Comprobante AS Nro_NC,
        IC.ComprobanteRelacionado,
        NULLIF(LTRIM(RTRIM(IC.NotaCreditoMotivo)), '') AS Cod_Motivo_NC,
        CONVERT(DATETIME, CONVERT(VARCHAR(19), IC.FechaEmision, 120), 120) AS Fecha_NC
    FROM dbo.IN_Comprobante IC WITH(NOLOCK)
    WHERE
        IC.TipoComprobante = 'NC'
        AND ISNULL(IC.Estado, '') <> 'AN'
        AND IC.FechaEmision >= :fecha_inicio
        AND IC.ComprobanteRelacionado IS NOT NULL
),
NC_Ped AS (
    SELECT
        CPU.UnidadReplicacion,
        CPU.companyowner,
        CPU.Nro_Pedido,
        LTRIM(RTRIM(CD.Componente)) AS Codigo_Repuesto,
        MAX(NC.Nro_NC) AS Nro_NC_Ref,
        MAX(NC.Fecha_NC) AS Fecha_NC,
        MAX(NC.Cod_Motivo_NC) AS Cod_Motivo_NC,
        SUM(ISNULL(CD.Cantidad, 0)) AS Cantidad_NC_Abs,
        SUM((ISNULL(CD.MontoBrutoExt, 0) - ISNULL(CD.MontoDescuentoExt, 0)) * -1) AS Monto_NC_Comp_USD
    FROM Comp_Ped_Unicos CPU
    INNER JOIN NC_Desde_Inicio NC
        ON CPU.UnidadReplicacion = NC.UnidadReplicacion
        AND CPU.companyowner = NC.companyowner
        AND CPU.Comprobante = NC.ComprobanteRelacionado
    INNER JOIN dbo.IN_ComprobanteDetalle CD WITH(NOLOCK)
        ON NC.UnidadReplicacion = CD.UnidadReplicacion
        AND NC.companyowner = CD.companyowner
        AND NC.Nro_NC = CD.Comprobante
    WHERE CD.TipoComponente = 'A'
    GROUP BY CPU.UnidadReplicacion, CPU.companyowner, CPU.Nro_Pedido, LTRIM(RTRIM(CD.Componente))
),
Base_Pedidos AS (
    SELECT
        PI.Nro_Pedido,
        PI.NumeroDocumento_Ped,
        PI.Fecha_Pedido,
        PI.Hora_Pedido,
        PI.Estado_Pedido,
        CASE
            WHEN CO.Nro_Cotizacion_Origen IS NOT NULL THEN 'DESDE_COTIZACION'
            WHEN FP.NumeroOT_Factura IS NOT NULL THEN 'DIRECTO_CON_OT'
            ELSE 'DIRECTO_MOSTRADOR'
        END AS Origen_Pedido,
        CO.Nro_Cotizacion_Origen,
        CO.Fecha_Cotizacion_Origen,
        PI.Tipo_Venta_ERP,
        PI.Sistema_Fuente,
        PI.Cod_Asesor,
        COALESCE(V.NombreAsesor, PI.Cod_Asesor) AS Asesor,
        PI.Usuario_Creador,
        PI.Ultimo_Usuario,
        NULLIF(LTRIM(RTRIM(S.DescripcionLocal)), '') AS Sucursal,
        CASE LTRIM(RTRIM(S.DescripcionLocal))
            WHEN 'LIMA OLIVOS' THEN 'SUCURSALES LIMA NORTE'
            WHEN 'LIMA OUTLET OLIVOS' THEN 'SUCURSALES LIMA NORTE'
            WHEN 'CALLAO' THEN 'SUCURSALES LIMA NORTE'
            WHEN 'LIMA' THEN 'SUCURSALES CENTRO'
            WHEN 'LIMA-ARRIOLA' THEN 'SUCURSALES CENTRO'
            WHEN 'SANTA ANITA' THEN 'SUCURSALES CENTRO'
            WHEN 'LIMA-PRIALE' THEN 'SUCURSALES CENTRO'
            WHEN 'PISCO' THEN 'SUCURSALES SUR CHICO'
            WHEN 'CHINCHA' THEN 'SUCURSALES SUR CHICO'
            WHEN 'TRUJILLO' THEN 'SUCURSALES NORTE'
            WHEN 'TRUJILLO 2' THEN 'SUCURSALES NORTE'
            WHEN 'PIURA' THEN 'SUCURSALES NORTE'
            WHEN 'PIURA OUTLET' THEN 'SUCURSALES NORTE'
            WHEN 'CHICLAYO' THEN 'SUCURSALES NORTE'
            WHEN 'AREQUIPA' THEN 'SUCURSALES SUR'
            WHEN 'CUZCO' THEN 'SUCURSALES SUR'
            WHEN 'CUZCO-TRASAN' THEN 'SUCURSALES SUR'
            WHEN 'JULIACA' THEN 'SUCURSALES SUR'
            WHEN 'ESPINAR' THEN 'SUCURSALES SUR'
            ELSE 'OTROS'
        END AS Region_Menor,
        CASE LTRIM(RTRIM(GM.DescripcionLocal))
            WHEN 'LIMA' THEN 'CENTRO'
            WHEN 'NORTE' THEN 'NORTE'
            WHEN 'SUR' THEN 'SUR'
            ELSE 'OTROS'
        END AS Region_Mayor,
        PI.Cliente_Cod,
        PI.Cliente_Nombre,
        PI.Cliente_RUC,
        PI.Codigo_Repuesto,
        PI.Descripcion_Repuesto,
        NULLIF(LTRIM(RTRIM(M.DescripcionLocal)), '') AS Marca,
        NULLIF(LTRIM(RTRIM(CL.DescripcionLocal)), '') AS Linea_Producto,
        NULLIF(LTRIM(RTRIM(CF.DescripcionLocal)), '') AS Familia_Producto,
        PI.Unidad,
        PI.Almacen,
        PI.Moneda,
        PI.Cantidad_Pedida,
        FP.Cantidad_Facturada_Real,
        NULLIF(PI.Cantidad_Por_Atender, 0) AS Cantidad_Por_Atender,
        PI.Precio_Base_USD,
        CASE WHEN PI.Cantidad_Pedida > 0 THEN PI.Monto_Pedido_Neto_USD / PI.Cantidad_Pedida ELSE NULL END AS Precio_Pedido_Unit_USD,
        NULLIF(PI.Monto_Descuento_Ped_USD, 0) AS Monto_Descuento_Ped_USD,
        PI.Monto_Pedido_Neto_USD,
        NULLIF(IM.PrecioUnitarioDolares, 0) AS Costo_Ref_Unit_USD,
        CASE
            WHEN FP.Nro_Factura_Ref IS NULL THEN NULL
            WHEN ISNULL(FP.Cantidad_Facturada_Real, 0) <= PI.Cantidad_Pedida THEN ROUND(FP.Monto_Comprobante_Ref_USD, 2)
            WHEN FP.Cantidad_Facturada_Real > 0 THEN ROUND(FP.Monto_Comprobante_Ref_USD * (PI.Cantidad_Pedida * 1.0 / FP.Cantidad_Facturada_Real), 2)
            ELSE ROUND(FP.Monto_Comprobante_Ref_USD, 2)
        END AS Monto_Facturado_Pedido_USD,
        CASE WHEN FP.Nro_Factura_Ref IS NOT NULL THEN 'SI' ELSE 'NO' END AS Tiene_Factura,
        FP.Nro_Facturas_Gen,
        FP.Nro_Factura_Ref,
        FP.Fecha_Factura,
        ROUND(DATEDIFF(MINUTE, PI.Fecha_Pedido, FP.Fecha_Factura) / 60.0, 2) AS Horas_Pedido_a_Factura,
        FP.Monto_Comprobante_Ref_USD,
        NP.Nro_NC_Ref,
        NP.Fecha_NC,
        NP.Cod_Motivo_NC,
        CASE WHEN NP.Nro_NC_Ref IS NOT NULL THEN NP.Cantidad_NC_Abs * -1 ELSE NULL END AS Cantidad_NC_Real,
        CASE
            WHEN NP.Nro_NC_Ref IS NULL THEN NULL
            WHEN ISNULL(NP.Cantidad_NC_Abs, 0) <= PI.Cantidad_Pedida THEN ROUND(NP.Monto_NC_Comp_USD, 2)
            WHEN NP.Cantidad_NC_Abs > 0 THEN ROUND(NP.Monto_NC_Comp_USD * (PI.Cantidad_Pedida * 1.0 / NP.Cantidad_NC_Abs), 2)
            ELSE ROUND(NP.Monto_NC_Comp_USD, 2)
        END AS Monto_NC_USD,
        NP.Cantidad_NC_Abs,
        FP.NumeroOT_Factura,
        FP.Taller_Factura
    FROM Ped_Items PI
    INNER JOIN dbo.WH_ItemMast IM WITH(NOLOCK)
        ON PI.Codigo_Repuesto = LTRIM(RTRIM(IM.Item))
    LEFT JOIN dbo.WH_Marcas M WITH(NOLOCK)
        ON IM.MarcaCodigo = M.MarcaCodigo
    INNER JOIN dbo.WH_ClaseLinea CL WITH(NOLOCK)
        ON IM.Linea = CL.Linea
    INNER JOIN dbo.WH_ClaseFamilia CF WITH(NOLOCK)
        ON CF.Linea = IM.Linea AND CF.Familia = IM.Familia
    LEFT JOIN dbo.AC_Sucursal S WITH(NOLOCK)
        ON PI.Cod_Sucursal = LTRIM(RTRIM(S.Sucursal))
    LEFT JOIN dbo.AC_SucursalGrupo SG WITH(NOLOCK)
        ON S.SucursalGrupo = SG.SucursalGrupo
    LEFT JOIN dbo.AC_SucursalGrupoMAYOR GM WITH(NOLOCK)
        ON SG.SucursalGrupoMayor = GM.SucursalGrupoMayor
    LEFT JOIN Dim_Vendedor V
        ON PI.Cod_Asesor = V.Vendedor
    LEFT JOIN Cot_Origen CO
        ON PI.UnidadReplicacion = CO.UnidadReplicacion
        AND PI.companyowner = CO.companyowner
        AND PI.Nro_Pedido = CO.Nro_Pedido
    LEFT JOIN Fact_Ped FP
        ON PI.UnidadReplicacion = FP.UnidadReplicacion
        AND PI.companyowner = FP.companyowner
        AND PI.Nro_Pedido = FP.Nro_Pedido
        AND PI.Codigo_Repuesto = FP.Codigo_Repuesto
    LEFT JOIN NC_Ped NP
        ON PI.UnidadReplicacion = NP.UnidadReplicacion
        AND PI.companyowner = NP.companyowner
        AND PI.Nro_Pedido = NP.Nro_Pedido
        AND PI.Codigo_Repuesto = NP.Codigo_Repuesto
    WHERE
        IM.linea NOT IN ('03','09','10','05','08','13','11','12','14','18')
)
SELECT
    BP.Nro_Pedido,
    BP.NumeroDocumento_Ped,
    BP.Fecha_Pedido,
    BP.Hora_Pedido,
    BP.Estado_Pedido,
    BP.Origen_Pedido,
    BP.Nro_Cotizacion_Origen,
    BP.Fecha_Cotizacion_Origen,
    BP.Tipo_Venta_ERP,
    BP.Sistema_Fuente,
    BP.Cod_Asesor,
    BP.Asesor,
    BP.Usuario_Creador,
    BP.Ultimo_Usuario,
    BP.Sucursal,
    BP.Region_Menor,
    BP.Region_Mayor,
    BP.Cliente_Cod,
    BP.Cliente_Nombre,
    BP.Cliente_RUC,
    BP.Codigo_Repuesto,
    BP.Descripcion_Repuesto,
    BP.Marca,
    BP.Linea_Producto,
    BP.Familia_Producto,
    BP.Unidad,
    BP.Almacen,
    BP.Moneda,
    BP.Cantidad_Pedida,
    BP.Cantidad_Facturada_Real,
    BP.Cantidad_Por_Atender,
    BP.Precio_Base_USD,
    BP.Precio_Pedido_Unit_USD,
    BP.Monto_Descuento_Ped_USD,
    BP.Monto_Pedido_Neto_USD,
    BP.Costo_Ref_Unit_USD,
    BP.Monto_Facturado_Pedido_USD,
    BP.Tiene_Factura,
    BP.Nro_Facturas_Gen,
    BP.Nro_Factura_Ref,
    BP.Fecha_Factura,
    BP.Horas_Pedido_a_Factura,
    BP.Monto_Comprobante_Ref_USD,
    BP.Nro_NC_Ref,
    BP.Fecha_NC,
    BP.Cod_Motivo_NC,
    BP.Cantidad_NC_Real,
    BP.Monto_NC_USD,
    CASE
        WHEN BP.Monto_Facturado_Pedido_USD IS NULL THEN NULL
        ELSE ROUND(BP.Monto_Facturado_Pedido_USD + ISNULL(BP.Monto_NC_USD, 0), 2)
    END AS Monto_Neto_Post_NC_USD,
    BP.NumeroOT_Factura,
    BP.Taller_Factura,
    CASE
        WHEN BP.Estado_Pedido = 'AN' THEN 'ANULADO'
        WHEN BP.Nro_Factura_Ref IS NOT NULL AND BP.Nro_NC_Ref IS NOT NULL
             AND (
                 ROUND(ISNULL(BP.Monto_Facturado_Pedido_USD, 0) + ISNULL(BP.Monto_NC_USD, 0), 2) <= 0.01
                 OR ISNULL(BP.Cantidad_NC_Abs, 0) >= ISNULL(BP.Cantidad_Facturada_Real, 0)
             ) THEN 'DEVUELTO_NC'
        WHEN BP.Nro_Factura_Ref IS NOT NULL AND BP.Nro_NC_Ref IS NOT NULL THEN 'FACTURADO_CON_NC_PARCIAL'
        WHEN BP.Nro_Factura_Ref IS NOT NULL AND (ISNULL(BP.Cantidad_Facturada_Real, 0) >= BP.Cantidad_Pedida OR BP.Estado_Pedido = 'FA') THEN 'FACTURADO_TOTAL'
        WHEN BP.Nro_Factura_Ref IS NOT NULL OR BP.Estado_Pedido = 'FP' THEN 'FACTURADO_PARCIAL'
        ELSE 'PENDIENTE_DE_FACTURAR'
    END AS Estatus_Pedido_Embudo
FROM Base_Pedidos BP;
"""
    stmt = text(sql)
    if con_ids:
        stmt = stmt.bindparams(bindparam("ids", expanding=True))
    return stmt


def build_sql_notas_credito(con_ids=False):
    filtro_ids = "AND IC.Comprobante IN :ids" if con_ids else ""
    sql = f"""
WITH Dim_Vendedor AS (
    SELECT
        LTRIM(RTRIM(Vendedor)) AS Vendedor,
        MAX(NULLIF(LTRIM(RTRIM(Nvendedor)), '')) AS NombreAsesor
    FROM dbo.CR_InComprobanteAcum WITH(NOLOCK)
    WHERE FechaEmision >= '2025-01-01'
      AND Vendedor IS NOT NULL
      AND Nvendedor IS NOT NULL
    GROUP BY LTRIM(RTRIM(Vendedor))
),
NC_Cab AS (
    SELECT
        IC.UnidadReplicacion,
        IC.companyowner,
        IC.Comprobante AS Nro_NC,
        NULLIF(LTRIM(RTRIM(IC.SerieDocumento)), '') AS Serie_NC,
        IC.NumeroDocumento AS Numero_NC,
        CONVERT(DATETIME, CONVERT(VARCHAR(19), IC.FechaEmision, 120), 120) AS Fecha_NC,
        DATEPART(HOUR, IC.FechaEmision) AS Hora_NC,
        NULLIF(LTRIM(RTRIM(IC.Estado)), '') AS Estado_NC,
        NULLIF(LTRIM(RTRIM(IC.NotaCreditoMotivo)), '') AS Cod_Motivo_SUNAT,
        CASE NULLIF(LTRIM(RTRIM(IC.NotaCreditoMotivo)), '')
            WHEN '01' THEN '01 - Anulacion de la operacion'
            WHEN '02' THEN '02 - Anulacion por error en el RUC'
            WHEN '03' THEN '03 - Correccion por error en la descripcion'
            WHEN '04' THEN '04 - Descuento global'
            WHEN '05' THEN '05 - Descuento por item'
            WHEN '06' THEN '06 - Devolucion total'
            WHEN '07' THEN '07 - Devolucion por item'
            WHEN '08' THEN '08 - Bonificacion'
            WHEN '09' THEN '09 - Disminucion en el valor'
            WHEN '10' THEN '10 - Otros conceptos'
            WHEN '13' THEN '13 - Ajuste de montos o fechas de pago'
            ELSE NULLIF(LTRIM(RTRIM(IC.NotaCreditoMotivo)), '')
        END AS Motivo_NC_SUNAT,
        IC.ComprobanteRelacionado AS Comprobante_Factura_Origen,
        NULLIF(LTRIM(RTRIM(IC.DocumentoReferencia)), '') AS Documento_Factura_Origen,
        NULLIF(LTRIM(RTRIM(IC.ordencompra)), '') AS Orden_Compra_o_NI,
        NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(IC.Observaciones, CHAR(13), ' '), CHAR(10), ' '))), '') AS Observaciones_NC,
        NULLIF(LTRIM(RTRIM(REPLACE(REPLACE(IC.ObservacionesGuia, CHAR(13), ' '), CHAR(10), ' '))), '') AS Observaciones_Guia,
        NULLIF(LTRIM(RTRIM(IC.Vendedor)), '') AS Cod_Asesor,
        NULLIF(LTRIM(RTRIM(CR.Nvendedor)), '') AS Asesor_NC_CR,
        NULLIF(LTRIM(RTRIM(IC.AgenteVenta)), '') AS Vendedor_Asignado,
        NULLIF(LTRIM(RTRIM(IC.Sucursal)), '') AS Cod_Sucursal,
        NULLIF(LTRIM(RTRIM(CR.Nsucursal)), '') AS Sucursal_CR,
        IC.Cliente AS Cliente_Cod,
        NULLIF(LTRIM(RTRIM(IC.ClienteNombres)), '') AS Cliente_Nombre,
        NULLIF(LTRIM(RTRIM(IC.TipoVenta)), '') AS Tipo_Venta,
        NULLIF(LTRIM(RTRIM(IC.ordencompra)), '') AS Numero_OT_o_NI,
        NULLIF(LTRIM(RTRIM(CR.ntaller)), '') AS Taller
    FROM dbo.IN_Comprobante IC WITH(NOLOCK)
    LEFT JOIN dbo.CR_InComprobanteAcum CR WITH(NOLOCK)
        ON IC.UnidadReplicacion = CR.UnidadReplicacion
        AND IC.companyowner = CR.companyowner
        AND IC.Comprobante = CR.Comprobante
    WHERE
        IC.TipoComprobante = 'NC'
        AND ISNULL(IC.Estado, '') <> 'AN'
        AND IC.FechaEmision >= :fecha_inicio
        AND IC.FechaEmision < :fecha_fin
        {filtro_ids}
),
Factura_Origen_Info AS (
    SELECT
        F.UnidadReplicacion,
        F.companyowner,
        F.Comprobante AS Comprobante_Factura_Origen,
        MIN(CONVERT(DATETIME, CONVERT(VARCHAR(19), F.FechaEmision, 120), 120)) AS Fecha_Factura_Origen
    FROM dbo.IN_Comprobante F WITH(NOLOCK)
    INNER JOIN (
        SELECT DISTINCT UnidadReplicacion, companyowner, Comprobante_Factura_Origen
        FROM NC_Cab
        WHERE Comprobante_Factura_Origen IS NOT NULL
    ) U
        ON F.UnidadReplicacion = U.UnidadReplicacion
        AND F.companyowner = U.companyowner
        AND F.Comprobante = U.Comprobante_Factura_Origen
    GROUP BY F.UnidadReplicacion, F.companyowner, F.Comprobante
),
Pedido_Origen_Info AS (
    SELECT
        PComp.UnidadReplicacion,
        PComp.Companyowner AS companyowner,
        PComp.Comprobante AS Comprobante_Factura_Origen,
        MAX(PComp.PedidoCotizacion) AS Nro_Pedido_Origen,
        MAX(PC.Cotizacion) AS Nro_Cotizacion_Origen
    FROM dbo.CM_PedidoComprobante PComp WITH(NOLOCK)
    INNER JOIN (
        SELECT DISTINCT UnidadReplicacion, companyowner, Comprobante_Factura_Origen
        FROM NC_Cab
        WHERE Comprobante_Factura_Origen IS NOT NULL
    ) U
        ON PComp.UnidadReplicacion = U.UnidadReplicacion
        AND PComp.Companyowner = U.companyowner
        AND PComp.Comprobante = U.Comprobante_Factura_Origen
    LEFT JOIN dbo.CM_PedidoCotizacion PC WITH(NOLOCK)
        ON PComp.UnidadReplicacion = PC.UnidadReplicacion
        AND PComp.Companyowner = PC.CompanyOwner
        AND PComp.PedidoCotizacion = PC.Pedido
    GROUP BY PComp.UnidadReplicacion, PComp.Companyowner, PComp.Comprobante
)
SELECT
    NC.Nro_NC,
    NC.Serie_NC,
    NC.Numero_NC,
    NC.Fecha_NC,
    NC.Hora_NC,
    NC.Estado_NC,
    NC.Cod_Motivo_SUNAT,
    NC.Motivo_NC_SUNAT,
    NC.Comprobante_Factura_Origen,
    NC.Documento_Factura_Origen,
    FO.Fecha_Factura_Origen,
    DATEDIFF(DAY, FO.Fecha_Factura_Origen, NC.Fecha_NC) AS Dias_Fact_a_NC,
    PO.Nro_Pedido_Origen,
    PO.Nro_Cotizacion_Origen,
    NC.Tipo_Venta,
    NC.Numero_OT_o_NI,
    NC.Taller,
    NC.Cod_Asesor,
    COALESCE(NC.Asesor_NC_CR, V.NombreAsesor, NC.Cod_Asesor) AS Asesor_NC,
    NC.Vendedor_Asignado,
    COALESCE(NC.Sucursal_CR, NULLIF(LTRIM(RTRIM(S.DescripcionLocal)), '')) AS Sucursal,
    CASE LTRIM(RTRIM(S.DescripcionLocal))
        WHEN 'LIMA OLIVOS' THEN 'SUCURSALES LIMA NORTE'
        WHEN 'LIMA OUTLET OLIVOS' THEN 'SUCURSALES LIMA NORTE'
        WHEN 'CALLAO' THEN 'SUCURSALES LIMA NORTE'
        WHEN 'LIMA' THEN 'SUCURSALES CENTRO'
        WHEN 'LIMA-ARRIOLA' THEN 'SUCURSALES CENTRO'
        WHEN 'SANTA ANITA' THEN 'SUCURSALES CENTRO'
        WHEN 'LIMA-PRIALE' THEN 'SUCURSALES CENTRO'
        WHEN 'PISCO' THEN 'SUCURSALES SUR CHICO'
        WHEN 'CHINCHA' THEN 'SUCURSALES SUR CHICO'
        WHEN 'TRUJILLO' THEN 'SUCURSALES NORTE'
        WHEN 'TRUJILLO 2' THEN 'SUCURSALES NORTE'
        WHEN 'PIURA' THEN 'SUCURSALES NORTE'
        WHEN 'PIURA OUTLET' THEN 'SUCURSALES NORTE'
        WHEN 'CHICLAYO' THEN 'SUCURSALES NORTE'
        WHEN 'AREQUIPA' THEN 'SUCURSALES SUR'
        WHEN 'CUZCO' THEN 'SUCURSALES SUR'
        WHEN 'CUZCO-TRASAN' THEN 'SUCURSALES SUR'
        WHEN 'JULIACA' THEN 'SUCURSALES SUR'
        WHEN 'ESPINAR' THEN 'SUCURSALES SUR'
        ELSE 'OTROS'
    END AS Region_Menor,
    CASE LTRIM(RTRIM(GM.DescripcionLocal))
        WHEN 'LIMA' THEN 'CENTRO'
        WHEN 'NORTE' THEN 'NORTE'
        WHEN 'SUR' THEN 'SUR'
        ELSE 'OTROS'
    END AS Region_Mayor,
    NC.Cliente_Cod,
    NC.Cliente_Nombre,
    LTRIM(RTRIM(CD.Componente)) AS Codigo_Repuesto,
    MAX(NULLIF(LTRIM(RTRIM(CD.DescripcionComponente)), '')) AS Descripcion_Repuesto,
    NULLIF(LTRIM(RTRIM(M.DescripcionLocal)), '') AS Marca,
    NULLIF(LTRIM(RTRIM(CL.DescripcionLocal)), '') AS Linea_Producto,
    NULLIF(LTRIM(RTRIM(CF.DescripcionLocal)), '') AS Familia_Producto,
    MAX(NULLIF(LTRIM(RTRIM(CD.Unidad)), '')) AS Unidad,
    SUM(CD.Cantidad * -1) AS Cantidad_NC,
    SUM((CD.MontoBrutoExt - CD.MontoDescuentoExt) * -1) AS Monto_NC_Neto_USD,
    SUM((CD.MontoBrutoLoc - CD.MontoDescuentoLoc) * -1) AS Monto_NC_Neto_PEN,
    NULLIF(IM.PrecioUnitarioDolares, 0) AS Costo_Ref_Unit_USD,
    NC.Orden_Compra_o_NI,
    NC.Observaciones_NC,
    NC.Observaciones_Guia
FROM NC_Cab NC
INNER JOIN dbo.IN_ComprobanteDetalle CD WITH(NOLOCK)
    ON NC.UnidadReplicacion = CD.UnidadReplicacion
    AND NC.companyowner = CD.companyowner
    AND NC.Nro_NC = CD.Comprobante
INNER JOIN dbo.WH_ItemMast IM WITH(NOLOCK)
    ON LTRIM(RTRIM(CD.Componente)) = LTRIM(RTRIM(IM.Item))
LEFT JOIN dbo.WH_Marcas M WITH(NOLOCK)
    ON IM.MarcaCodigo = M.MarcaCodigo
INNER JOIN dbo.WH_ClaseLinea CL WITH(NOLOCK)
    ON IM.Linea = CL.Linea
INNER JOIN dbo.WH_ClaseFamilia CF WITH(NOLOCK)
    ON CF.Linea = IM.Linea AND CF.Familia = IM.Familia
LEFT JOIN dbo.AC_Sucursal S WITH(NOLOCK)
    ON NC.Cod_Sucursal = LTRIM(RTRIM(S.Sucursal))
LEFT JOIN dbo.AC_SucursalGrupo SG WITH(NOLOCK)
    ON S.SucursalGrupo = SG.SucursalGrupo
LEFT JOIN dbo.AC_SucursalGrupoMAYOR GM WITH(NOLOCK)
    ON SG.SucursalGrupoMayor = GM.SucursalGrupoMayor
LEFT JOIN Dim_Vendedor V
    ON NC.Cod_Asesor = V.Vendedor
LEFT JOIN Factura_Origen_Info FO
    ON NC.UnidadReplicacion = FO.UnidadReplicacion
    AND NC.companyowner = FO.companyowner
    AND NC.Comprobante_Factura_Origen = FO.Comprobante_Factura_Origen
LEFT JOIN Pedido_Origen_Info PO
    ON NC.UnidadReplicacion = PO.UnidadReplicacion
    AND NC.companyowner = PO.companyowner
    AND NC.Comprobante_Factura_Origen = PO.Comprobante_Factura_Origen
WHERE
    CD.TipoComponente = 'A'
    AND IM.linea NOT IN ('03','09','10','05','08','13','11','12','14','18')
GROUP BY
    NC.Nro_NC, NC.Serie_NC, NC.Numero_NC, NC.Fecha_NC, NC.Hora_NC, NC.Estado_NC,
    NC.Cod_Motivo_SUNAT, NC.Motivo_NC_SUNAT, NC.Comprobante_Factura_Origen,
    NC.Documento_Factura_Origen, FO.Fecha_Factura_Origen, PO.Nro_Pedido_Origen,
    PO.Nro_Cotizacion_Origen, NC.Tipo_Venta, NC.Numero_OT_o_NI, NC.Taller,
    NC.Cod_Asesor, NC.Asesor_NC_CR, V.NombreAsesor, NC.Vendedor_Asignado,
    NC.Sucursal_CR, S.DescripcionLocal, GM.DescripcionLocal, NC.Cliente_Cod,
    NC.Cliente_Nombre, LTRIM(RTRIM(CD.Componente)), M.DescripcionLocal,
    CL.DescripcionLocal, CF.DescripcionLocal, IM.PrecioUnitarioDolares,
    NC.Orden_Compra_o_NI, NC.Observaciones_NC, NC.Observaciones_Guia;
"""
    stmt = text(sql)
    if con_ids:
        stmt = stmt.bindparams(bindparam("ids", expanding=True))
    return stmt


def _normalizar_timestamps_para_sqlite(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    out = df.copy()
    for col in out.columns:
        if out[col].dtype == "object":
            sample = out[col].dropna()
            if not sample.empty and hasattr(sample.iloc[0], "isoformat"):
                out[col] = out[col].map(
                    lambda x: None
                    if (x is None or x is pd.NaT or (isinstance(x, float) and np.isnan(x)))
                    else (
                        x.strftime("%Y-%m-%d %H:%M:%S")
                        if hasattr(x, "hour")
                        else (x.isoformat() if hasattr(x, "isoformat") else x)
                    )
                )
    return out


def upsert_sqlite(conn_sq, tabla, key_col, df_delta, es_full, ids_a_reemplazar=None):
    df_delta = _normalizar_timestamps_para_sqlite(df_delta)
    if es_full:
        df_delta.to_sql(tabla, conn_sq, if_exists="replace", index=False)
        conn_sq.execute(f"CREATE INDEX IF NOT EXISTS idx_{tabla}_pk ON {tabla} ({key_col})")
        conn_sq.commit()
        return

    ids = list(ids_a_reemplazar) if ids_a_reemplazar else []
    if not df_delta.empty and key_col in df_delta.columns:
        ids = list(set(ids).union(df_delta[key_col].dropna().unique().tolist()))

    if not ids:
        return

    chunk_size = 500
    for i in range(0, len(ids), chunk_size):
        chunk = ids[i : i + chunk_size]
        placeholders = ",".join("?" for _ in chunk)
        conn_sq.execute(f"DELETE FROM {tabla} WHERE {key_col} IN ({placeholders})", chunk)

    if not df_delta.empty:
        cols_existentes = {
            r[1] for r in conn_sq.execute(f'PRAGMA table_info("{tabla}")').fetchall()
        }
        if cols_existentes:
            faltantes = [c for c in df_delta.columns if c not in cols_existentes]
            if faltantes:
                total_filas = conn_sq.execute(f'SELECT COUNT(*) FROM "{tabla}"').fetchone()[0]
                if total_filas == 0:
                    df_delta.to_sql(tabla, conn_sq, if_exists="replace", index=False)
                    conn_sq.execute(f"CREATE INDEX IF NOT EXISTS idx_{tabla}_pk ON {tabla} ({key_col})")
                    conn_sq.commit()
                    return
                for col in faltantes:
                    dtype = df_delta[col].dtype
                    if pd.api.types.is_integer_dtype(dtype):
                        sql_type = "INTEGER"
                    elif pd.api.types.is_float_dtype(dtype):
                        sql_type = "REAL"
                    else:
                        sql_type = "TEXT"
                    conn_sq.execute(f'ALTER TABLE "{tabla}" ADD COLUMN "{col}" {sql_type}')
        df_delta.to_sql(tabla, conn_sq, if_exists="append", index=False)
    conn_sq.commit()


def es_vacio(val):
    if val is None or val is pd.NaT:
        return True
    if isinstance(val, (float, np.floating)) and np.isnan(val):
        return True
    if isinstance(val, str) and val.strip() == "":
        return True
    return False


def escribir_hoja_tabla(
    wb, sheet_name, df, dt_cols, date_cols, usd_cols, int_cols, dec_cols, pct_cols, ctr_cols, freeze_col=3
):
    ws = wb.add_worksheet(sheet_name)
    fmt_hdr = wb.add_format({"bold": True, "font_size": 10, "font_color": "#FFFFFF", "bg_color": "#1E293B", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1})
    fmt_txt = wb.add_format({"font_size": 10, "border": 1, "border_color": "#CBD5E1"})
    fmt_ctr = wb.add_format({"font_size": 10, "align": "center", "border": 1, "border_color": "#CBD5E1"})
    fmt_int = wb.add_format({"font_size": 10, "num_format": "#,##0", "border": 1, "border_color": "#CBD5E1"})
    fmt_dec = wb.add_format({"font_size": 10, "num_format": "#,##0.00", "border": 1, "border_color": "#CBD5E1"})
    fmt_usd = wb.add_format({"font_size": 10, "num_format": "$#,##0.00;-$#,##0.00;$0.00", "border": 1, "border_color": "#CBD5E1"})
    fmt_pct = wb.add_format({"font_size": 10, "num_format": "0.0%", "border": 1, "border_color": "#CBD5E1"})
    fmt_dt = wb.add_format({"font_size": 10, "align": "center", "num_format": "yyyy-mm-dd hh:mm", "border": 1, "border_color": "#CBD5E1"})
    fmt_date = wb.add_format({"font_size": 10, "align": "center", "num_format": "yyyy-mm-dd", "border": 1, "border_color": "#CBD5E1"})

    df_out = df.copy()
    for c in dt_cols | date_cols:
        if c in df_out.columns:
            df_out[c] = pd.to_datetime(df_out[c], errors="coerce")

    cols = list(df_out.columns)
    ws.set_row(0, 26)
    for ci, col_n in enumerate(cols):
        ws.write(0, ci, col_n, fmt_hdr)

    col_fmts = []
    for c in cols:
        if c in dt_cols:
            col_fmts.append(fmt_dt)
        elif c in date_cols:
            col_fmts.append(fmt_date)
        elif c in usd_cols:
            col_fmts.append(fmt_usd)
        elif c in int_cols:
            col_fmts.append(fmt_int)
        elif c in dec_cols:
            col_fmts.append(fmt_dec)
        elif c in pct_cols:
            col_fmts.append(fmt_pct)
        elif c in ctr_cols:
            col_fmts.append(fmt_ctr)
        else:
            col_fmts.append(fmt_txt)

    dt_idx_set = {i for i, c in enumerate(cols) if c in (dt_cols | date_cols)}

    for ri, row in enumerate(df_out.itertuples(index=False), start=1):
        for ci, val in enumerate(row):
            if es_vacio(val):
                ws.write_blank(ri, ci, None, col_fmts[ci])
            elif ci in dt_idx_set:
                ws.write_datetime(ri, ci, val.to_pydatetime().replace(tzinfo=None), col_fmts[ci])
            else:
                ws.write(ri, ci, val, col_fmts[ci])

    last_r = max(len(df_out), 1)
    ws.autofilter(0, 0, last_r, len(cols) - 1)
    ws.freeze_panes(1, freeze_col)

    for ci, col_n in enumerate(cols):
        if col_n in dt_cols:
            ws.set_column(ci, ci, 19)
        elif col_n in date_cols:
            ws.set_column(ci, ci, 14)
        else:
            q = df_out[col_n].fillna("").astype(str).str.len().quantile(0.95) if len(df_out) > 0 else 10
            w = min(max(len(col_n), int(q) if pd.notna(q) else 10) + 3, 40)
            ws.set_column(ci, ci, w)

    return ws, cols, last_r


def exportar_excel_completo(df_cot, df_ped, df_nc, out_file, periodo_lbl, ultima_sync):
    t_exp = time.time()
    print("  Generando libro Excel con xlsxwriter...", flush=True)
    tmp_file = f"{out_file}.tmp.xlsx"
    wb = xlsxwriter.Workbook(tmp_file, {"nan_inf_to_errors": True, "remove_timezone": True})

    fmt_title = wb.add_format({"bold": True, "font_size": 14, "font_color": "#FFFFFF", "bg_color": "#1E293B", "valign": "vcenter", "indent": 1})
    fmt_sub = wb.add_format({"italic": True, "font_size": 9, "font_color": "#CBD5E1", "bg_color": "#334155", "valign": "vcenter", "indent": 1})
    fmt_sec = wb.add_format({"bold": True, "font_size": 11, "font_color": "#1E293B", "bg_color": "#E2E8F0", "valign": "vcenter"})
    fmt_hdr = wb.add_format({"bold": True, "font_size": 10, "font_color": "#FFFFFF", "bg_color": "#1E293B", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1})
    fmt_hdr2 = wb.add_format({"bold": True, "font_size": 10, "font_color": "#FFFFFF", "bg_color": "#334155", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1})
    fmt_kpi_l = wb.add_format({"bold": True, "font_size": 9, "font_color": "#475569", "bg_color": "#F1F5F9", "align": "center", "valign": "vcenter", "text_wrap": True, "border": 1})
    fmt_kpi_int = wb.add_format({"bold": True, "font_size": 11, "font_color": "#0F172A", "bg_color": "#F1F5F9", "align": "center", "valign": "vcenter", "num_format": "#,##0", "border": 1})
    fmt_kpi_usd = wb.add_format({"bold": True, "font_size": 11, "font_color": "#0F172A", "bg_color": "#F1F5F9", "align": "center", "valign": "vcenter", "num_format": "$#,##0;-$#,##0;$0", "border": 1})
    fmt_kpi_red = wb.add_format({"bold": True, "font_size": 11, "font_color": "#991B1B", "bg_color": "#FEE2E2", "align": "center", "valign": "vcenter", "num_format": "$#,##0;-$#,##0;$0", "border": 1})
    fmt_kpi_pct = wb.add_format({"bold": True, "font_size": 11, "font_color": "#0F172A", "bg_color": "#F1F5F9", "align": "center", "valign": "vcenter", "num_format": "0.0%", "border": 1})

    fmt_txt = wb.add_format({"font_size": 10, "border": 1, "border_color": "#CBD5E1"})
    fmt_int = wb.add_format({"font_size": 10, "num_format": "#,##0", "border": 1, "border_color": "#CBD5E1"})
    fmt_usd0 = wb.add_format({"font_size": 10, "num_format": "$#,##0;-$#,##0;$0", "border": 1, "border_color": "#CBD5E1"})
    fmt_pct = wb.add_format({"font_size": 10, "num_format": "0.0%", "border": 1, "border_color": "#CBD5E1"})

    fmt_green = wb.add_format({"bold": True, "bg_color": "#DCFCE7", "font_color": "#166534"})
    fmt_amber = wb.add_format({"bold": True, "bg_color": "#FEF3C7", "font_color": "#92400E"})
    fmt_blue = wb.add_format({"bold": True, "bg_color": "#DBEAFE", "font_color": "#1E40AF"})
    fmt_red = wb.add_format({"bold": True, "bg_color": "#FEE2E2", "font_color": "#991B1B"})
    fmt_purple = wb.add_format({"bold": True, "bg_color": "#F3E8FF", "font_color": "#6B21A8"})

    # --- HOJA 1: Resumen_Embudo_Mes ---
    ws_res = wb.add_worksheet("Resumen_Embudo_Mes")
    ws_res.hide_gridlines(2)
    ws_res.set_row(1, 28)
    ws_res.set_row(2, 18)
    ws_res.merge_range("B2:K2", f"EMBUDO COMERCIAL (COTIZACIONES -> PEDIDOS -> FACTURAS - NC) - {periodo_lbl}", fmt_title)
    ws_res.merge_range("B3:K3", f"Ultima sincronizacion SQL Server: {ultima_sync} | Fuente: Spring ERP (Tiempo Real IN_Comprobante)", fmt_sub)

    act_c = df_cot[df_cot["Estado_Cotizacion"] != "AN"].copy()
    act_c["Linea_Producto"] = act_c["Linea_Producto"].fillna("SIN LINEA")
    act_c["Asesor_Cotizo"] = act_c["Asesor_Cotizo"].fillna("SIN ASESOR")
    act_c["Zona_Asesor"] = act_c["Zona_Asesor"].fillna("OTROS")
    act_c["Ubi_Asesor"] = act_c["Ubi_Asesor"].fillna("OTROS")

    act_p = df_ped[df_ped["Estado_Pedido"] != "AN"].copy()
    act_p["Origen_Pedido"] = act_p["Origen_Pedido"].fillna("DIRECTO_MOSTRADOR")
    act_p["Linea_Producto"] = act_p["Linea_Producto"].fillna("SIN LINEA")

    for _col in ("Monto_Cotizado_Neto_USD",):
        if _col in act_c.columns:
            act_c[_col] = pd.to_numeric(act_c[_col], errors="coerce").fillna(0.0)
    for _col in ("Monto_Pedido_Neto_USD", "Monto_Facturado_Pedido_USD", "Monto_NC_USD", "Monto_Neto_Post_NC_USD"):
        if _col in act_p.columns:
            act_p[_col] = pd.to_numeric(act_p[_col], errors="coerce").fillna(0.0)
    if len(df_nc) > 0 and "Monto_NC_Neto_USD" in df_nc.columns:
        df_nc = df_nc.copy()
        df_nc["Monto_NC_Neto_USD"] = pd.to_numeric(df_nc["Monto_NC_Neto_USD"], errors="coerce").fillna(0.0)

    cot_u = int(act_c["Nro_Cotizacion"].nunique())
    m_cot = float(act_c["Monto_Cotizado_Neto_USD"].fillna(0).sum())
    m_cot_fac = float(act_c.loc[act_c["Tiene_Factura"] == "SI", "Monto_Cotizado_Neto_USD"].fillna(0).sum())

    ped_u = int(act_p["Nro_Pedido"].nunique())
    m_ped = float(act_p["Monto_Pedido_Neto_USD"].fillna(0).sum())
    m_ped_fac = float(act_p["Monto_Facturado_Pedido_USD"].fillna(0).sum())
    m_ped_nc = float(act_p["Monto_NC_USD"].fillna(0).sum())
    m_ped_neto = float(act_p["Monto_Neto_Post_NC_USD"].fillna(0).sum())

    nc_docs_mes = int(df_nc["Nro_NC"].nunique()) if len(df_nc) > 0 else 0
    nc_usd_mes = float(df_nc["Monto_NC_Neto_USD"].fillna(0).sum()) if len(df_nc) > 0 else 0.0

    kpis = [
        ("Cotizaciones Unicas", cot_u, fmt_kpi_int),
        ("Monto Cotizado USD", m_cot, fmt_kpi_usd),
        ("Conv. USD (Cot->Fact)", (m_cot_fac / m_cot) if m_cot else 0.0, fmt_kpi_pct),
        ("Pedidos Totales Mes", ped_u, fmt_kpi_int),
        ("Monto Pedido USD", m_ped, fmt_kpi_usd),
        ("Facturado Bruto (Ped.)", m_ped_fac, fmt_kpi_usd),
        ("NC Sobre Pedidos Mes", m_ped_nc, fmt_kpi_red),
        ("Neto Post-NC (Ped.)", m_ped_neto, fmt_kpi_usd),
        ("NC Emitidas Mes (Docs)", nc_docs_mes, fmt_kpi_int),
        ("NC Emitidas Mes (USD)", nc_usd_mes, fmt_kpi_red),
    ]
    ws_res.set_row(4, 24)
    ws_res.set_row(5, 25)
    for idx, (lbl, val, fval) in enumerate(kpis):
        ws_res.write(4, 1 + idx, lbl, fmt_kpi_l)
        ws_res.write(5, 1 + idx, val, fval)

    # Tabla 1: Pedidos -> Facturas -> NC por Origen
    r_cur = 7
    ws_res.merge_range(r_cur, 1, r_cur, 10, "1. CONVERSION DE PEDIDOS A FACTURAS Y DESCUENTO DE NC POR ORIGEN (SIN ANULADOS)", fmt_sec)
    r_cur += 1
    res_ori = act_p.groupby("Origen_Pedido", as_index=False).agg(
        Pedidos_Unicos=("Nro_Pedido", "nunique"),
        Facturado_Total=("Nro_Pedido", lambda s: s[act_p.loc[s.index, "Estatus_Pedido_Embudo"] == "FACTURADO_TOTAL"].nunique()),
        Devuelto_NC=("Nro_Pedido", lambda s: s[act_p.loc[s.index, "Estatus_Pedido_Embudo"].isin(["DEVUELTO_NC", "FACTURADO_CON_NC_PARCIAL"])].nunique()),
        Pendiente_Fact=("Nro_Pedido", lambda s: s[act_p.loc[s.index, "Estatus_Pedido_Embudo"] == "PENDIENTE_DE_FACTURAR"].nunique()),
        Monto_Pedido_USD=("Monto_Pedido_Neto_USD", "sum"),
        Monto_Facturado_USD=("Monto_Facturado_Pedido_USD", "sum"),
        Monto_NC_USD=("Monto_NC_USD", "sum"),
        Monto_Neto_Post_NC_USD=("Monto_Neto_Post_NC_USD", "sum"),
    ).sort_values("Monto_Pedido_USD", ascending=False)
    res_ori["Conv_Neta_Pct"] = np.where(
        res_ori["Monto_Pedido_USD"] > 0, res_ori["Monto_Neto_Post_NC_USD"] / res_ori["Monto_Pedido_USD"], 0.0
    )

    ws_res.set_row(r_cur, 24)
    for ci, col_n in enumerate(res_ori.columns):
        ws_res.write(r_cur, 1 + ci, col_n, fmt_hdr)
    r_cur += 1
    for row in res_ori.itertuples(index=False):
        ws_res.write(r_cur, 1, row[0], fmt_txt)
        for ci in range(1, 5):
            ws_res.write(r_cur, 1 + ci, int(row[ci]), fmt_int)
        for ci in range(5, 9):
            ws_res.write(r_cur, 1 + ci, float(row[ci]), fmt_usd0)
        ws_res.write(r_cur, 10, float(row[9]), fmt_pct)
        r_cur += 1

    # Tabla 2: Resumen de Notas de Credito del Mes por Motivo SUNAT
    r_cur += 1
    ws_res.merge_range(r_cur, 1, r_cur, 10, "2. NOTAS DE CREDITO EMITIDAS EN EL MES POR MOTIVO SUNAT", fmt_sec)
    r_cur += 1
    if len(df_nc) > 0:
        nc_tmp = df_nc.copy()
        nc_tmp["Motivo_NC_SUNAT"] = nc_tmp["Motivo_NC_SUNAT"].fillna("SIN_MOTIVO")
        res_nc = nc_tmp.groupby("Motivo_NC_SUNAT", as_index=False).agg(
            NC_Unicas=("Nro_NC", "nunique"),
            Items_Afectados=("Codigo_Repuesto", "count"),
            Con_Pedido_Origen=("Nro_NC", lambda s: s[nc_tmp.loc[s.index, "Nro_Pedido_Origen"].notna()].nunique()),
            Dias_Prom_Fact_NC=("Dias_Fact_a_NC", "mean"),
            Monto_NC_USD=("Monto_NC_Neto_USD", "sum"),
            Monto_NC_PEN=("Monto_NC_Neto_PEN", "sum"),
        ).sort_values("Monto_NC_USD", ascending=True)
        tot_nc_abs = abs(float(res_nc["Monto_NC_USD"].sum()))
        res_nc["Part_USD_Pct"] = np.where(tot_nc_abs > 0, res_nc["Monto_NC_USD"].abs() / tot_nc_abs, 0.0)

        ws_res.set_row(r_cur, 24)
        for ci, col_n in enumerate(res_nc.columns):
            ws_res.write(r_cur, 1 + ci, col_n, fmt_hdr2)
        r_cur += 1
        for row in res_nc.itertuples(index=False):
            ws_res.write(r_cur, 1, row[0], fmt_txt)
            ws_res.write(r_cur, 2, int(row[1]), fmt_int)
            ws_res.write(r_cur, 3, int(row[2]), fmt_int)
            ws_res.write(r_cur, 4, int(row[3]), fmt_int)
            if pd.isna(row[4]):
                ws_res.write_blank(r_cur, 5, None, fmt_int)
            else:
                ws_res.write(r_cur, 5, round(float(row[4]), 1), fmt_int)
            ws_res.write(r_cur, 6, float(row[5]), fmt_usd0)
            ws_res.write(r_cur, 7, float(row[6]), fmt_usd0)
            ws_res.write(r_cur, 8, float(row[7]), fmt_pct)
            r_cur += 1

    # Tabla 3: Embudo de Cotizaciones por Linea de Producto
    r_cur += 1
    ws_res.merge_range(r_cur, 1, r_cur, 10, "3. EMBUDO DE COTIZACIONES POR LINEA DE PRODUCTO (SIN ANULADAS)", fmt_sec)
    r_cur += 1
    res_lin = act_c.groupby("Linea_Producto", as_index=False).agg(
        Cotizaciones=("Nro_Cotizacion", "nunique"),
        Con_Pedido=("Nro_Cotizacion", lambda s: s[act_c.loc[s.index, "Tiene_Pedido"] == "SI"].nunique()),
        Facturadas=("Nro_Cotizacion", lambda s: s[act_c.loc[s.index, "Tiene_Factura"] == "SI"].nunique()),
        Vigentes=("Nro_Cotizacion", lambda s: s[act_c.loc[s.index, "Estatus_Embudo"] == "VIGENTE_EN_GESTION"].nunique()),
        Monto_Cotizado_USD=("Monto_Cotizado_Neto_USD", "sum"),
        Monto_Facturado_USD=("Monto_Cotizado_Neto_USD", lambda s: s[act_c.loc[s.index, "Tiene_Factura"] == "SI"].sum()),
    ).sort_values("Monto_Cotizado_USD", ascending=False)
    res_lin["Conv_Docs_Pct"] = np.where(res_lin["Cotizaciones"] > 0, res_lin["Facturadas"] / res_lin["Cotizaciones"], 0.0)
    res_lin["Conv_USD_Pct"] = np.where(res_lin["Monto_Cotizado_USD"] > 0, res_lin["Monto_Facturado_USD"] / res_lin["Monto_Cotizado_USD"], 0.0)

    ws_res.set_row(r_cur, 24)
    for ci, col_n in enumerate(res_lin.columns):
        ws_res.write(r_cur, 1 + ci, col_n, fmt_hdr)
    r_cur += 1
    for row in res_lin.itertuples(index=False):
        ws_res.write(r_cur, 1, row[0], fmt_txt)
        for ci in range(1, 5):
            ws_res.write(r_cur, 1 + ci, int(row[ci]), fmt_int)
        ws_res.write(r_cur, 6, float(row[5]), fmt_usd0)
        ws_res.write(r_cur, 7, float(row[6]), fmt_usd0)
        ws_res.write(r_cur, 8, float(row[7]), fmt_pct)
        ws_res.write(r_cur, 9, float(row[8]), fmt_pct)
        r_cur += 1

    # Tabla 4: Asesores Comerciales de Repuestos (solo lista oficial)
    r_cur += 1
    ws_res.merge_range(r_cur, 1, r_cur, 10, "4. ASESORES COMERCIALES DE REPUESTOS (COTIZACIONES DEL MES)", fmt_sec)
    r_cur += 1
    act_c_rep = act_c[act_c["Es_Asesor_Repuestos"] == "SI"].copy()
    if len(act_c_rep) > 0:
        res_ase = act_c_rep.groupby(["Asesor_Cotizo", "Zona_Asesor", "Ubi_Asesor"], as_index=False).agg(
            Cotizaciones=("Nro_Cotizacion", "nunique"),
            Con_Pedido=("Nro_Cotizacion", lambda s: s[act_c_rep.loc[s.index, "Tiene_Pedido"] == "SI"].nunique()),
            Facturadas=("Nro_Cotizacion", lambda s: s[act_c_rep.loc[s.index, "Tiene_Factura"] == "SI"].nunique()),
            Monto_Cotizado_USD=("Monto_Cotizado_Neto_USD", "sum"),
            Monto_Facturado_USD=("Monto_Cotizado_Neto_USD", lambda s: s[act_c_rep.loc[s.index, "Tiene_Factura"] == "SI"].sum()),
        ).sort_values("Monto_Cotizado_USD", ascending=False)
        res_ase["Conv_Docs_Pct"] = np.where(res_ase["Cotizaciones"] > 0, res_ase["Facturadas"] / res_ase["Cotizaciones"], 0.0)
        res_ase["Conv_USD_Pct"] = np.where(res_ase["Monto_Cotizado_USD"] > 0, res_ase["Monto_Facturado_USD"] / res_ase["Monto_Cotizado_USD"], 0.0)

        ws_res.set_row(r_cur, 24)
        for ci, col_n in enumerate(res_ase.columns):
            ws_res.write(r_cur, 1 + ci, col_n, fmt_hdr2)
        r_cur += 1
        for row in res_ase.itertuples(index=False):
            ws_res.write(r_cur, 1, row[0], fmt_txt)
            ws_res.write(r_cur, 2, row[1], fmt_txt)
            ws_res.write(r_cur, 3, row[2], fmt_txt)
            for ci in range(3, 6):
                ws_res.write(r_cur, 1 + ci, int(row[ci]), fmt_int)
            ws_res.write(r_cur, 7, float(row[6]), fmt_usd0)
            ws_res.write(r_cur, 8, float(row[7]), fmt_usd0)
            ws_res.write(r_cur, 9, float(row[8]), fmt_pct)
            ws_res.write(r_cur, 10, float(row[9]), fmt_pct)
            r_cur += 1

    ws_res.set_column("A:A", 3)
    ws_res.set_column("B:B", 34)
    ws_res.set_column("C:C", 18)
    ws_res.set_column("D:K", 17)

    # --- HOJA 2: Detalle_Cotizaciones_Mes ---
    df_cot_sorted = df_cot.sort_values(
        ["Fecha_Cotizacion", "Nro_Cotizacion", "Codigo_Repuesto"], ascending=[False, False, True]
    )
    ws_cot, c_cols, c_last = escribir_hoja_tabla(
        wb,
        "Detalle_Cotizaciones_Mes",
        df_cot_sorted,
        dt_cols={"Fecha_Cotizacion", "Fecha_Pedido", "Fecha_Factura"},
        date_cols={"Fecha_Vencimiento"},
        usd_cols={
            "Precio_Base_USD", "Precio_Minimo_USD", "Precio_Cotizado_Unit_USD",
            "Monto_Descuento_Cot_USD", "Monto_Cotizado_Neto_USD", "Costo_Ref_Unit_USD",
            "Monto_Pedido_USD", "Monto_Facturado_USD",
        },
        int_cols={"Hora_Cotizacion", "Cantidad_Cotizada", "Cantidad_Pedida", "Cantidad_Facturada_Real", "Dias_Cot_a_Pedido"},
        dec_cols={"Horas_Cot_a_Pedido"},
        pct_cols={"Margen_Cotizado_Pct"},
        ctr_cols={
            "Estado_Cotizacion", "Situacion_Cotizacion", "Cod_Asesor", "Usuario_Creador",
            "Ultimo_Usuario", "C_Vendedor", "Zona_Asesor", "Ubi_Asesor", "Estado_Asesor",
            "Es_Asesor_Repuestos", "Moneda", "Unidad", "Tiene_Pedido", "Estado_Pedido",
            "Tiene_Factura", "Estatus_Embudo",
        },
        freeze_col=3,
    )
    est_c_idx = c_cols.index("Estatus_Embudo")
    ws_cot.conditional_format(1, est_c_idx, c_last, est_c_idx, {"type": "cell", "criteria": "==", "value": '"FACTURADO"', "format": fmt_green})
    ws_cot.conditional_format(1, est_c_idx, c_last, est_c_idx, {"type": "cell", "criteria": "==", "value": '"EN_PEDIDO_SIN_FACTURA"', "format": fmt_amber})
    ws_cot.conditional_format(1, est_c_idx, c_last, est_c_idx, {"type": "cell", "criteria": "==", "value": '"VIGENTE_EN_GESTION"', "format": fmt_blue})
    ws_cot.conditional_format(1, est_c_idx, c_last, est_c_idx, {"type": "cell", "criteria": "==", "value": '"VENCIDA_NO_CONVERTIDA"', "format": fmt_red})

    # --- HOJA 3: Detalle_Pedidos_Mes ---
    df_ped_sorted = df_ped.sort_values(
        ["Fecha_Pedido", "Nro_Pedido", "Codigo_Repuesto"], ascending=[False, False, True]
    )
    ws_ped, p_cols, p_last = escribir_hoja_tabla(
        wb,
        "Detalle_Pedidos_Mes",
        df_ped_sorted,
        dt_cols={"Fecha_Pedido", "Fecha_Cotizacion_Origen", "Fecha_Factura", "Fecha_NC"},
        date_cols=set(),
        usd_cols={
            "Precio_Base_USD", "Precio_Pedido_Unit_USD", "Monto_Descuento_Ped_USD",
            "Monto_Pedido_Neto_USD", "Costo_Ref_Unit_USD", "Monto_Facturado_Pedido_USD",
            "Monto_Comprobante_Ref_USD", "Monto_NC_USD", "Monto_Neto_Post_NC_USD",
        },
        int_cols={"Hora_Pedido", "Cantidad_Pedida", "Cantidad_Facturada_Real", "Cantidad_Por_Atender", "Nro_Facturas_Gen", "Cantidad_NC_Real"},
        dec_cols={"Horas_Pedido_a_Factura"},
        pct_cols=set(),
        ctr_cols={
            "Estado_Pedido", "Origen_Pedido", "Tipo_Venta_ERP", "Sistema_Fuente",
            "Cod_Asesor", "Usuario_Creador", "Ultimo_Usuario", "C_Vendedor",
            "Zona_Asesor", "Ubi_Asesor", "Estado_Asesor", "Es_Asesor_Repuestos",
            "Unidad", "Moneda", "Tiene_Factura", "Cod_Motivo_NC", "Estatus_Pedido_Embudo",
        },
        freeze_col=3,
    )
    ori_idx = p_cols.index("Origen_Pedido")
    est_p_idx = p_cols.index("Estatus_Pedido_Embudo")
    ws_ped.conditional_format(1, ori_idx, p_last, ori_idx, {"type": "cell", "criteria": "==", "value": '"DESDE_COTIZACION"', "format": fmt_blue})
    ws_ped.conditional_format(1, ori_idx, p_last, ori_idx, {"type": "cell", "criteria": "==", "value": '"DIRECTO_CON_OT"', "format": fmt_amber})
    ws_ped.conditional_format(1, est_p_idx, p_last, est_p_idx, {"type": "cell", "criteria": "==", "value": '"FACTURADO_TOTAL"', "format": fmt_green})
    ws_ped.conditional_format(1, est_p_idx, p_last, est_p_idx, {"type": "cell", "criteria": "==", "value": '"FACTURADO_PARCIAL"', "format": fmt_amber})
    ws_ped.conditional_format(1, est_p_idx, p_last, est_p_idx, {"type": "cell", "criteria": "==", "value": '"FACTURADO_CON_NC_PARCIAL"', "format": fmt_amber})
    ws_ped.conditional_format(1, est_p_idx, p_last, est_p_idx, {"type": "cell", "criteria": "==", "value": '"DEVUELTO_NC"', "format": fmt_purple})
    ws_ped.conditional_format(1, est_p_idx, p_last, est_p_idx, {"type": "cell", "criteria": "==", "value": '"PENDIENTE_DE_FACTURAR"', "format": fmt_red})

    # --- HOJA 4: Detalle_NotasCredito_Mes ---
    df_nc_sorted = df_nc.sort_values(
        ["Fecha_NC", "Nro_NC", "Codigo_Repuesto"], ascending=[False, False, True]
    ) if len(df_nc) > 0 else df_nc
    escribir_hoja_tabla(
        wb,
        "Detalle_NotasCredito_Mes",
        df_nc_sorted,
        dt_cols={"Fecha_NC", "Fecha_Factura_Origen"},
        date_cols=set(),
        usd_cols={"Monto_NC_Neto_USD", "Monto_NC_Neto_PEN", "Costo_Ref_Unit_USD"},
        int_cols={"Hora_NC", "Dias_Fact_a_NC", "Cantidad_NC"},
        dec_cols=set(),
        pct_cols=set(),
        ctr_cols={
            "Serie_NC", "Estado_NC", "Cod_Motivo_SUNAT", "Tipo_Venta", "Cod_Asesor",
            "C_Vendedor", "Zona_Asesor", "Ubi_Asesor", "Estado_Asesor",
            "Es_Asesor_Repuestos", "Unidad",
        },
        freeze_col=4,
    )

    # --- HOJA 5: Fugas_Por_SKU_Mes ---
    act_c["Marca"] = act_c["Marca"].fillna("SIN MARCA")
    act_c["Descripcion_Repuesto"] = act_c["Descripcion_Repuesto"].fillna("")
    act_c["Monto_No_Facturado_USD"] = np.where(act_c["Tiene_Factura"] == "SI", 0.0, act_c["Monto_Cotizado_Neto_USD"])
    df_fug = act_c.groupby(["Codigo_Repuesto", "Descripcion_Repuesto", "Marca", "Linea_Producto"], as_index=False).agg(
        Veces_Cotizado=("Nro_Cotizacion", "nunique"),
        Veces_Facturado=("Nro_Cotizacion", lambda s: s[act_c.loc[s.index, "Tiene_Factura"] == "SI"].nunique()),
        Cant_Cotizada=("Cantidad_Cotizada", "sum"),
        Precio_Base_Prom_USD=("Precio_Base_USD", "mean"),
        Precio_Minimo_Prom_USD=("Precio_Minimo_USD", "mean"),
        Precio_Cot_Prom_USD=("Precio_Cotizado_Unit_USD", "mean"),
        Costo_Ref_Unit_USD=("Costo_Ref_Unit_USD", "max"),
        Monto_Cotizado_USD=("Monto_Cotizado_Neto_USD", "sum"),
        Monto_No_Facturado_USD=("Monto_No_Facturado_USD", "sum"),
    ).sort_values("Monto_No_Facturado_USD", ascending=False).head(300)
    df_fug["Conv_USD_Pct"] = np.where(
        df_fug["Monto_Cotizado_USD"] > 0,
        (df_fug["Monto_Cotizado_USD"] - df_fug["Monto_No_Facturado_USD"]) / df_fug["Monto_Cotizado_USD"],
        0.0,
    )
    escribir_hoja_tabla(
        wb,
        "Fugas_Por_SKU_Mes",
        df_fug,
        dt_cols=set(),
        date_cols=set(),
        usd_cols={
            "Precio_Base_Prom_USD", "Precio_Minimo_Prom_USD", "Precio_Cot_Prom_USD",
            "Costo_Ref_Unit_USD", "Monto_Cotizado_USD", "Monto_No_Facturado_USD",
        },
        int_cols={"Veces_Cotizado", "Veces_Facturado", "Cant_Cotizada"},
        dec_cols=set(),
        pct_cols={"Conv_USD_Pct"},
        ctr_cols={"Marca"},
        freeze_col=2,
    )

    wb.close()

    try:
        shutil.move(tmp_file, out_file)
        print(f"  Excel actualizado: {out_file} ({time.time() - t_exp:.2f}s)", flush=True)
    except PermissionError:
        alt_file = out_file.replace(".xlsx", "_NUEVO.xlsx")
        shutil.move(tmp_file, alt_file)
        print(f"  AVISO: {out_file} esta abierto. Guardado en: {alt_file} ({time.time() - t_exp:.2f}s)", flush=True)


def _detectar_ids_modificados_sin_timestamp(conn_sql, conn_sq, tabla_sq, fecha_inicio, fecha_fin):
    """Detecta documentos donde Sistemas modifico Vendedor o Estado por SQL directo sin actualizar UltimaFechaModif."""
    extra_ids = set()
    try:
        ex_tbl = conn_sq.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tabla_sq,)
        ).fetchone()
        if not ex_tbl:
            return []

        if tabla_sq.startswith("pedidos_"):
            local_map = {}
            for pid, cod_a, est_p in conn_sq.execute(
                f"SELECT DISTINCT Nro_Pedido, COALESCE(Cod_Asesor, ''), COALESCE(Estado_Pedido, '') FROM [{tabla_sq}]"
            ).fetchall():
                local_map[int(pid)] = (normalizar_cod_vendedor(cod_a) or "", str(est_p or "").strip())

            df_erp = pd.read_sql(
                text("""
                    SELECT P.PedidoCotizacion AS id_doc,
                           LTRIM(RTRIM(ISNULL(CAST(P.Vendedor AS VARCHAR(20)), ''))) AS vend,
                           LTRIM(RTRIM(ISNULL(P.Estado, ''))) AS est
                    FROM dbo.CM_Pedido P WITH(NOLOCK)
                    WHERE P.TipoPedidoCotizacion = 'PE'
                      AND P.FechaEmision >= :fecha_inicio AND P.FechaEmision < :fecha_fin
                """),
                conn_sql,
                params={"fecha_inicio": fecha_inicio, "fecha_fin": fecha_fin},
            )
            for row in df_erp.itertuples(index=False):
                doc_id = int(row.id_doc)
                if doc_id not in local_map:
                    continue
                erp_tup = (normalizar_cod_vendedor(row.vend) or "", str(row.est or "").strip())
                if local_map[doc_id] != erp_tup:
                    extra_ids.add(doc_id)

            # Tambien incluir pedidos existentes en cache cuya factura en IN_Comprobante cambio de Vendedor respecto a CR_inComprobanteAcum
            df_ic_diff = pd.read_sql(
                text("""
                    SELECT DISTINCT PComp.PedidoCotizacion AS id_doc,
                           LTRIM(RTRIM(ISNULL(CAST(IC.Vendedor AS VARCHAR(20)), ''))) AS ic_vend
                    FROM dbo.CM_PedidoComprobante PComp WITH(NOLOCK)
                    INNER JOIN dbo.IN_Comprobante IC WITH(NOLOCK)
                        ON IC.UnidadReplicacion = PComp.UnidadReplicacion
                       AND IC.companyowner = PComp.Companyowner
                       AND IC.Comprobante = PComp.Comprobante
                    LEFT JOIN dbo.CR_inComprobanteAcum CR WITH(NOLOCK)
                        ON CR.UnidadReplicacion = IC.UnidadReplicacion
                       AND CR.companyowner = IC.companyowner
                       AND CR.Comprobante = IC.Comprobante
                    INNER JOIN dbo.CM_Pedido P WITH(NOLOCK)
                        ON P.UnidadReplicacion = PComp.UnidadReplicacion
                       AND P.companyowner = PComp.Companyowner
                       AND P.PedidoCotizacion = PComp.PedidoCotizacion
                    WHERE P.TipoPedidoCotizacion = 'PE'
                      AND P.FechaEmision >= :fecha_inicio AND P.FechaEmision < :fecha_fin
                      AND CR.Comprobante IS NOT NULL
                      AND LTRIM(RTRIM(ISNULL(CAST(IC.Vendedor AS VARCHAR(20)), ''))) <> LTRIM(RTRIM(ISNULL(CAST(CR.Vendedor AS VARCHAR(20)), '')))
                """),
                conn_sql,
                params={"fecha_inicio": fecha_inicio, "fecha_fin": fecha_fin},
            )
            for row in df_ic_diff.itertuples(index=False):
                doc_id = int(row.id_doc)
                if doc_id in local_map and local_map[doc_id][0] != (normalizar_cod_vendedor(row.ic_vend) or ""):
                    extra_ids.add(doc_id)

        elif tabla_sq.startswith("cotizaciones_"):
            local_map = {}
            for cid, cod_a, est_c in conn_sq.execute(
                f"SELECT DISTINCT Nro_Cotizacion, COALESCE(Cod_Asesor, ''), COALESCE(Estado_Cotizacion, '') FROM [{tabla_sq}]"
            ).fetchall():
                local_map[int(cid)] = (normalizar_cod_vendedor(cod_a) or "", str(est_c or "").strip())

            df_erp = pd.read_sql(
                text("""
                    SELECT C.PedidoCotizacion AS id_doc,
                           LTRIM(RTRIM(ISNULL(CAST(C.Vendedor AS VARCHAR(20)), ''))) AS vend,
                           LTRIM(RTRIM(ISNULL(C.Estado, ''))) AS est
                    FROM dbo.CM_Pedido C WITH(NOLOCK)
                    WHERE C.TipoPedidoCotizacion = 'CT'
                      AND C.FechaEmision >= :fecha_inicio AND C.FechaEmision < :fecha_fin
                """),
                conn_sql,
                params={"fecha_inicio": fecha_inicio, "fecha_fin": fecha_fin},
            )
            for row in df_erp.itertuples(index=False):
                doc_id = int(row.id_doc)
                if doc_id not in local_map:
                    continue
                erp_tup = (normalizar_cod_vendedor(row.vend) or "", str(row.est or "").strip())
                if local_map[doc_id] != erp_tup:
                    extra_ids.add(doc_id)

            # Re-sincronizar cotizaciones cuyo pedido asociado cambio de Vendedor en SQL Server respecto a nuestro cache
            cols_cot = {r[1] for r in conn_sq.execute(f"PRAGMA table_info([{tabla_sq}])").fetchall()}
            col_ase_ped = "Cod_Asesor_Pedido" if "Cod_Asesor_Pedido" in cols_cot else ("Asesor_Pedido" if "Asesor_Pedido" in cols_cot else "")
            if col_ase_ped and "Nro_Pedido_Gen" in cols_cot:
                ped_local = {}
                for cid, pid, a_ped in conn_sq.execute(
                    f"SELECT DISTINCT Nro_Cotizacion, Nro_Pedido_Gen, COALESCE({col_ase_ped}, '') FROM [{tabla_sq}] WHERE Nro_Pedido_Gen IS NOT NULL"
                ).fetchall():
                    try:
                        ped_local[int(pid)] = (int(cid), str(a_ped or "").strip())
                    except Exception:
                        pass
                if ped_local:
                    dim_nom = dict(df_maestro_asesores()[["Vendedor", "Nvendedor"]].values)
                    df_ped_erp = pd.read_sql(
                        text("""
                            SELECT P.PedidoCotizacion AS ped_id,
                                   LTRIM(RTRIM(ISNULL(CAST(P.Vendedor AS VARCHAR(20)), ''))) AS ped_vend
                            FROM dbo.CM_Pedido P WITH(NOLOCK)
                            WHERE P.TipoPedidoCotizacion = 'PE'
                              AND P.FechaEmision >= :fecha_inicio AND P.FechaEmision < :fecha_fin
                        """),
                        conn_sql,
                        params={"fecha_inicio": fecha_inicio, "fecha_fin": fecha_fin},
                    )
                    for row in df_ped_erp.itertuples(index=False):
                        pid = int(row.ped_id)
                        if pid in ped_local:
                            cid, val_loc = ped_local[pid]
                            vn = normalizar_cod_vendedor(row.ped_vend) or ""
                            esperado = vn if col_ase_ped == "Cod_Asesor_Pedido" else dim_nom.get(vn, vn)
                            if esperado and val_loc and val_loc != esperado:
                                extra_ids.add(cid)

        elif tabla_sq.startswith("notas_credito_"):
            local_map = {}
            for nid, cod_a in conn_sq.execute(
                f"SELECT DISTINCT Nro_NC, COALESCE(Cod_Asesor, '') FROM [{tabla_sq}]"
            ).fetchall():
                local_map[int(nid)] = normalizar_cod_vendedor(cod_a) or ""

            df_erp = pd.read_sql(
                text("""
                    SELECT IC.Comprobante AS id_doc,
                           LTRIM(RTRIM(ISNULL(CAST(IC.Vendedor AS VARCHAR(20)), ''))) AS vend
                    FROM dbo.IN_Comprobante IC WITH(NOLOCK)
                    WHERE IC.TipoComprobante = 'NC'
                      AND IC.Estado <> 'AN'
                      AND IC.FechaEmision >= :fecha_inicio AND IC.FechaEmision < :fecha_fin
                """),
                conn_sql,
                params={"fecha_inicio": fecha_inicio, "fecha_fin": fecha_fin},
            )
            for row in df_erp.itertuples(index=False):
                doc_id = int(row.id_doc)
                if doc_id in local_map and local_map[doc_id] != (normalizar_cod_vendedor(row.vend) or ""):
                    extra_ids.add(doc_id)
    except Exception as exc:
        print(f"  [{tabla_sq}] Aviso verificacion directa Vendedor/Estado: {exc}", flush=True)
    return sorted(extra_ids)


def sincronizar_entidad(
    conn_sql, conn_sq, sql_ids_delta, build_sql_fn, tabla_sq, key_col, clave_wm,
    fecha_inicio, fecha_fin, sql_now, force_full, col_nombre_asesor, skus_out=None
):
    wm_prev = None if force_full else obtener_watermark(conn_sq, clave_wm)
    es_full = wm_prev is None
    t_ent = time.time()

    if es_full:
        print(f"  [{tabla_sq}] Consultando FULL...", flush=True)
        stmt = build_sql_fn(con_ids=False)
        df_delta = pd.read_sql(
            stmt, conn_sql, params={"fecha_inicio": fecha_inicio, "fecha_fin": fecha_fin}
        )
        df_delta = enriquecer_con_asesores(df_delta, col_cod="Cod_Asesor", col_nombre=col_nombre_asesor)
        if skus_out is not None and not df_delta.empty and "Codigo_Repuesto" in df_delta.columns:
            skus_out.update(s for s in df_delta["Codigo_Repuesto"].dropna().astype(str).str.strip().unique() if s)
        upsert_sqlite(conn_sq, tabla_sq, key_col, df_delta, es_full=True)
        guardar_watermark(conn_sq, clave_wm, sql_now, len(df_delta))
        print(f"  [{tabla_sq}] FULL -> {len(df_delta):,} filas en {time.time() - t_ent:.2f}s", flush=True)
        return len(df_delta), True

    dt_wm = datetime.strptime(wm_prev, "%Y-%m-%d %H:%M:%S") - timedelta(minutes=SAFETY_OVERLAP_MINUTES)
    wm_param = dt_wm.strftime("%Y-%m-%d %H:%M:%S")

    df_ids = pd.read_sql(
        sql_ids_delta,
        conn_sql,
        params={"fecha_inicio": fecha_inicio, "fecha_fin": fecha_fin, "watermark": wm_param},
    )
    ids_set = set(df_ids["id_doc"].dropna().unique().tolist())
    ids_direct = _detectar_ids_modificados_sin_timestamp(conn_sql, conn_sq, tabla_sq, fecha_inicio, fecha_fin)
    if ids_direct:
        print(f"  [{tabla_sq}] Detectados {len(ids_direct)} doc(s) con cambio directo de Vendedor/Estado en SQL Server.", flush=True)
        ids_set.update(ids_direct)
    ids = sorted(ids_set)

    if not ids:
        guardar_watermark(conn_sq, clave_wm, sql_now, 0)
        print(f"  [{tabla_sq}] INCREMENTAL desde {wm_param} -> 0 cambios ({time.time() - t_ent:.2f}s)", flush=True)
        return 0, False

    stmt_ids = build_sql_fn(con_ids=True)
    frames = []
    for i in range(0, len(ids), ID_CHUNK_SIZE):
        chunk = ids[i : i + ID_CHUNK_SIZE]
        df_part = pd.read_sql(
            stmt_ids,
            conn_sql,
            params={"fecha_inicio": fecha_inicio, "fecha_fin": fecha_fin, "ids": chunk},
        )
        if not df_part.empty:
            frames.append(df_part)

    df_delta = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    df_delta = enriquecer_con_asesores(df_delta, col_cod="Cod_Asesor", col_nombre=col_nombre_asesor)
    if skus_out is not None and not df_delta.empty and "Codigo_Repuesto" in df_delta.columns:
        skus_out.update(s for s in df_delta["Codigo_Repuesto"].dropna().astype(str).str.strip().unique() if s)
    upsert_sqlite(conn_sq, tabla_sq, key_col, df_delta, es_full=False, ids_a_reemplazar=ids)
    guardar_watermark(conn_sq, clave_wm, sql_now, len(df_delta))
    print(
        f"  [{tabla_sq}] INCREMENTAL desde {wm_param} -> {len(ids):,} docs / {len(df_delta):,} filas en {time.time() - t_ent:.2f}s",
        flush=True,
    )
    return len(df_delta), False




def sincronizar_stock_actual(engine=None):
    """Sincroniza stock por repuesto y almacen desde WH_ItemAlmacenLote hacia SQLite."""
    sql_stock = """
        SELECT
            LTRIM(RTRIM(Item)) AS Codigo_Repuesto,
            LTRIM(RTRIM(AlmacenCodigo)) AS Almacen,
            CAST(SUM(ISNULL(StockActual, 0)) AS FLOAT) AS Stock_Actual,
            CAST(SUM(ISNULL(StockComprometido, 0)) AS FLOAT) AS Stock_Comprometido,
            CAST(
                CASE
                    WHEN SUM(ISNULL(StockActual, 0) - ISNULL(StockComprometido, 0)) < 0 THEN 0
                    ELSE SUM(ISNULL(StockActual, 0) - ISNULL(StockComprometido, 0))
                END AS FLOAT
            ) AS Stock_Disponible
        FROM WH_ItemAlmacenLote WITH (NOLOCK)
        GROUP BY LTRIM(RTRIM(Item)), LTRIM(RTRIM(AlmacenCodigo))
        HAVING SUM(ISNULL(StockActual, 0)) > 0 OR SUM(ISNULL(StockComprometido, 0)) > 0
    """
    eng_local = engine or crear_engine()
    df_stock = pd.read_sql(sql_stock, eng_local)
    conn_st = sqlite3.connect(DB_CACHE, timeout=60)
    try:
        df_stock.to_sql("stock_actual", conn_st, if_exists="replace", index=False)
        conn_st.execute(
            "CREATE INDEX IF NOT EXISTS idx_stock_item_alm ON stock_actual (Codigo_Repuesto, Almacen)"
        )
        conn_st.commit()
    finally:
        conn_st.close()
    print(f"[SYNC] stock_actual sincronizado: {len(df_stock):,} filas (Item+Almacen).")
    return len(df_stock)



def actualizar_costos_kardex_sqlite(
    conn_sql, conn_sq, tablas, tabla_cot=None, tag_mes=None, skus_objetivo=None, es_full=True
):
    """Actualiza Costo_Ref_Unit_USD con el ultimo costo valorizado en USD de WH_Kardex.

    En modo incremental (es_full=False y skus_objetivo provisto), solo consulta e impacta
    los SKUs tocados en el delta usando indice funcional sobre TRIM(Codigo_Repuesto),
    reduciendo el paso de ~195s a <0.2s.
    """
    for tbl in tablas:
        try:
            conn_sq.execute(
                f"CREATE INDEX IF NOT EXISTS idx_{tbl}_cod_trim ON {tbl} (TRIM(Codigo_Repuesto))"
            )
        except Exception:
            pass

    if not es_full and skus_objetivo is not None:
        skus = {str(s).strip() for s in skus_objetivo if s and str(s).strip()}
    else:
        skus = set()
        for tbl in tablas:
            try:
                rows = conn_sq.execute(
                    f"SELECT DISTINCT TRIM(Codigo_Repuesto) FROM {tbl} WHERE Codigo_Repuesto IS NOT NULL AND TRIM(Codigo_Repuesto) <> ''"
                ).fetchall()
                for r in rows:
                    if r[0]:
                        skus.add(str(r[0]).strip())
            except Exception:
                pass

    if not skus:
        return 0

    skus_list = sorted(skus)
    costos_map = {}
    batch_size = 250

    corte_fecha_sql = "DATEADD(DAY, 1, GETDATE())"
    periodo_min_sql = "CONVERT(VARCHAR(6), DATEADD(MONTH, -24, GETDATE()), 112)"
    if tag_mes and "_" in str(tag_mes):
        anio_m, mes_m = [int(x) for x in str(tag_mes).split("_")[:2]]
        corte_iso = f"{anio_m + 1}-01-01" if mes_m == 12 else f"{anio_m}-{mes_m + 1:02d}-01"
        corte_fecha_sql = f"CAST('{corte_iso}' AS DATE)"
        periodo_min_sql = f"CONVERT(VARCHAR(6), DATEADD(MONTH, -24, CAST('{corte_iso}' AS DATE)), 112)"

    for i in range(0, len(skus_list), batch_size):
        lote = skus_list[i : i + batch_size]
        vals = ", ".join("('" + s.replace("'", "''") + "')" for s in lote)
        q_kardex = f"""
            WITH Skus(ItemTrim) AS (
                SELECT v.ItemTrim FROM (VALUES {vals}) AS v(ItemTrim)
            ),
            ItemsRaw AS (
                SELECT DISTINCT IM.Item, S.ItemTrim
                FROM WH_ItemMast IM WITH (NOLOCK)
                INNER JOIN Skus S ON LTRIM(RTRIM(IM.Item)) = S.ItemTrim
            )
            SELECT
                IR.ItemTrim AS Codigo_Repuesto,
                K.PrecioUnitarioDolares AS Costo_Kardex_USD
            FROM ItemsRaw IR
            OUTER APPLY (
                SELECT TOP 1 K1.PrecioUnitarioDolares
                FROM WH_Kardex K1 WITH (NOLOCK)
                WHERE K1.Item = IR.Item
                  AND K1.Periodo >= {periodo_min_sql}
                  AND K1.Fecha < {corte_fecha_sql}
                  AND ISNULL(K1.PrecioUnitarioDolares, 0) > 0
                ORDER BY K1.Periodo DESC, K1.Fecha DESC
            ) K
            WHERE K.PrecioUnitarioDolares IS NOT NULL
              AND K.PrecioUnitarioDolares > 0
        """
        df_k = pd.read_sql(text(q_kardex), conn_sql)
        for _, row in df_k.iterrows():
            cod = str(row["Codigo_Repuesto"]).strip()
            val = float(row["Costo_Kardex_USD"])
            if cod and val > 0:
                costos_map[cod] = round(val, 4)

    if not costos_map:
        return 0

    pares = [(val, cod) for cod, val in costos_map.items()]
    for tbl in tablas:
        try:
            conn_sq.executemany(
                f"UPDATE {tbl} SET Costo_Ref_Unit_USD = ? WHERE TRIM(Codigo_Repuesto) = ?",
                pares,
            )
        except Exception:
            pass

    if tabla_cot:
        try:
            if not es_full and len(costos_map) <= 500:
                cods_upd = list(costos_map.keys())
                ph = ",".join("?" for _ in cods_upd)
                conn_sq.execute(
                    f"""
                    UPDATE {tabla_cot}
                    SET Margen_Cotizado_Pct = CASE
                        WHEN COALESCE(Monto_Cotizado_Neto_USD, 0) > 0 AND COALESCE(Costo_Ref_Unit_USD, 0) > 0
                        THEN (Monto_Cotizado_Neto_USD - (Costo_Ref_Unit_USD * COALESCE(Cantidad_Cotizada, 0))) / Monto_Cotizado_Neto_USD
                        ELSE Margen_Cotizado_Pct
                    END
                    WHERE TRIM(Codigo_Repuesto) IN ({ph})
                    """,
                    cods_upd,
                )
            else:
                conn_sq.execute(
                    f"""
                    UPDATE {tabla_cot}
                    SET Margen_Cotizado_Pct = CASE
                        WHEN COALESCE(Monto_Cotizado_Neto_USD, 0) > 0 AND COALESCE(Costo_Ref_Unit_USD, 0) > 0
                        THEN (Monto_Cotizado_Neto_USD - (Costo_Ref_Unit_USD * COALESCE(Cantidad_Cotizada, 0))) / Monto_Cotizado_Neto_USD
                        ELSE Margen_Cotizado_Pct
                    END
                    """
                )
        except Exception:
            pass

    conn_sq.commit()
    print(f"[SYNC] Costos Kardex actualizados en SQLite: {len(costos_map):,} SKUs.", flush=True)
    return len(costos_map)


def main():
    parser = argparse.ArgumentParser(
        description="Sincronizacion incremental horaria de Cotizaciones, Pedidos, Facturas y Notas de Credito."
    )
    parser.add_argument("--mes", type=str, default=None, help="Formato YYYY-MM (por defecto: mes actual).")
    parser.add_argument("--full", action="store_true", help="Fuerza recarga completa del mes.")
    args = parser.parse_args()

    t0 = time.time()
    fecha_inicio, fecha_fin, tag_mes, periodo_lbl = rango_mes(args.mes)
    tabla_cot = f"cotizaciones_{tag_mes}"
    tabla_ped = f"pedidos_{tag_mes}"
    tabla_nc = f"notas_credito_{tag_mes}"
    out_file = f"Reporte_Embudo_Comercial_{tag_mes}.xlsx"

    conn_sq = sqlite3.connect(DB_CACHE)
    init_sqlite(conn_sq)

    print(f"[{datetime.now():%H:%M:%S}] Iniciando sync del periodo {periodo_lbl}...", flush=True)
    engine = crear_engine()
    skus_delta = set()
    with engine.connect() as conn_sql:
        sql_now = pd.read_sql(text("SELECT CONVERT(VARCHAR(19), GETDATE(), 120) AS Ahora"), conn_sql).iloc[0]["Ahora"]

        n_cot, full_cot = sincronizar_entidad(
            conn_sql, conn_sq, SQL_IDS_COT_DELTA, build_sql_cotizaciones,
            tabla_cot, "Nro_Cotizacion", f"cot_{tag_mes}",
            fecha_inicio, fecha_fin, sql_now, args.full, "Asesor_Cotizo",
            skus_out=skus_delta,
        )
        n_ped, full_ped = sincronizar_entidad(
            conn_sql, conn_sq, SQL_IDS_PED_DELTA, build_sql_pedidos,
            tabla_ped, "Nro_Pedido", f"ped_{tag_mes}",
            fecha_inicio, fecha_fin, sql_now, args.full, "Asesor",
            skus_out=skus_delta,
        )
        n_nc, full_nc = sincronizar_entidad(
            conn_sql, conn_sq, SQL_IDS_NC_DELTA, build_sql_notas_credito,
            tabla_nc, "Nro_NC", f"nc_{tag_mes}",
            fecha_inicio, fecha_fin, sql_now, args.full, "Asesor_NC",
            skus_out=skus_delta,
        )

        es_full_kardex = bool(args.full or full_cot or full_ped or full_nc)
        try:
            actualizar_costos_kardex_sqlite(
                conn_sql,
                conn_sq,
                [tabla_cot, tabla_ped, tabla_nc],
                tabla_cot=tabla_cot,
                tag_mes=tag_mes,
                skus_objetivo=None if es_full_kardex else skus_delta,
                es_full=es_full_kardex,
            )
        except Exception as exc_k:
            print(f"[SYNC] Aviso actualizando costos Kardex: {exc_k}", flush=True)

    skip_excel = os.environ.get("EMBUDO_SKIP_EXCEL") == "1"
    debe_exportar_excel = (not skip_excel) and (
        n_cot > 0 or n_ped > 0 or n_nc > 0 or not os.path.exists(out_file) or full_cot or full_ped or full_nc
    )

    if debe_exportar_excel:
        df_cot_total = pd.read_sql(f"SELECT * FROM {tabla_cot}", conn_sq)
        df_ped_total = pd.read_sql(f"SELECT * FROM {tabla_ped}", conn_sq)
        df_nc_total = pd.read_sql(f"SELECT * FROM {tabla_nc}", conn_sq)
        cnt_cot, cnt_ped, cnt_nc = len(df_cot_total), len(df_ped_total), len(df_nc_total)
        conn_sq.close()
        exportar_excel_completo(df_cot_total, df_ped_total, df_nc_total, out_file, periodo_lbl, sql_now)
    else:
        def _fast_cnt(tbl_name: str) -> int:
            try:
                r = conn_sq.execute(f"SELECT COUNT(*) FROM {tbl_name}").fetchone()
                return int(r[0] or 0) if r else 0
            except Exception:
                return 0
        cnt_cot = _fast_cnt(tabla_cot)
        cnt_ped = _fast_cnt(tabla_ped)
        cnt_nc = _fast_cnt(tabla_nc)
        conn_sq.close()
        if not skip_excel:
            print("  Sin cambios nuevos en Cotizaciones, Pedidos ni NC. Excel ya estaba al dia.", flush=True)

    try:
        try:
            (sincronizar_stock_actual(engine=engine) if os.environ.get("EMBUDO_SKIP_STOCK") != "1" else None)
        except Exception as exc_st:
            print(f'[SYNC] Aviso stock_actual: {exc_st}')
        from velocimetro_oficial import sincronizar_mes as sincronizar_velocimetro_oficial
        anno_v, mes_v = [int(x) for x in tag_mes.split('_')]
        regs_vel = sincronizar_velocimetro_oficial(anno_v, mes_v, cuotas_por_id=None, exportar_json=False)
        print(f'  [VELOCIMETRO OFICIAL] {len(regs_vel)} asesores sincronizados para {periodo_lbl}.', flush=True)
    except Exception as exc_vel:
        print(f'  [VELOCIMETRO OFICIAL] Aviso: {exc_vel}', flush=True)

    print(
        f"Proceso completado en {time.time() - t0:.2f}s | "
        f"Cotizaciones: {cnt_cot:,} | Pedidos: {cnt_ped:,} | NC: {cnt_nc:,}",
        flush=True,
    )


if __name__ == "__main__":
    main()