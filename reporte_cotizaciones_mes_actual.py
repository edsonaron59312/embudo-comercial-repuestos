import argparse
import calendar
import os
import time
import urllib.parse
from datetime import date

import numpy as np
import openpyxl
import pandas as pd
import pyodbc
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import create_engine, text

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

SERVER = "172.16.70.51,1433"
DATABASE = "Spring"
USERNAME = "uvis"
PASSWORD = os.getenv("SPRING_DB_PWD", "")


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
        raise RuntimeError("No se encontro ningun driver ODBC de SQL Server instalado.")
    return drivers[0]


def crear_engine():
    if not PASSWORD:
        raise ValueError("Define $env:SPRING_DB_PWD en PowerShell (o en .env) antes de ejecutar.")
    driver = detectar_driver()
    conn_str = (
        f"DRIVER={{{driver}}};"
        f"SERVER={SERVER};"
        f"DATABASE={DATABASE};"
        f"UID={USERNAME};"
        f"PWD={PASSWORD};"
        "Encrypt=no;"
        "TrustServerCertificate=yes;"
    )
    params = urllib.parse.quote_plus(conn_str)
    return create_engine(f"mssql+pyodbc:///?odbc_connect={params}")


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


def limpiar_valor_excel(val):
    if val is None or val is pd.NaT:
        return None
    if isinstance(val, (float, np.floating)):
        return None if np.isnan(val) else float(val)
    if isinstance(val, np.integer):
        return int(val)
    if isinstance(val, str):
        return ILLEGAL_CHARACTERS_RE.sub("", val)
    return val


SQL_COTIZACIONES_MES = text("""
WITH Dim_Vendedor AS (
    SELECT
        Vendedor,
        MAX(Nvendedor) AS NombreAsesor
    FROM dbo.CR_InComprobanteAcum WITH(NOLOCK)
    WHERE Vendedor IS NOT NULL AND Nvendedor IS NOT NULL
    GROUP BY Vendedor
),
Cot_Items AS (
    SELECT
        C.UnidadReplicacion,
        C.companyowner,
        C.PedidoCotizacion AS Nro_Cotizacion,
        C.NumeroDocumento AS NumeroDocumento_Cot,
        CAST(C.FechaEmision AS DATE) AS Fecha_Cotizacion,
        CAST(C.FechaVencimiento AS DATE) AS Fecha_Vencimiento,
        C.Estado AS Estado_Cotizacion,
        ISNULL(C.SituacionCotizacion, 'SIN_CLASIF') AS Situacion_Cotizacion,
        ISNULL(C.MotivoRechazo, '') AS Motivo_Rechazo,
        ISNULL(C.MotivoAnulacionCotizacion, '') AS Motivo_Anulacion,
        C.Vendedor AS Cod_Asesor,
        C.Sucursal AS Cod_Sucursal,
        C.Cliente AS Cliente_Cod,
        C.ClienteNombres AS Cliente_Nombre,
        C.ClienteRUC AS Cliente_RUC,
        C.Moneda,
        ISNULL(NULLIF(C.Tipocambio, 0), 1) AS Tipo_Cambio,
        D.Componente AS Codigo_Repuesto,
        MAX(D.DescripcionComponente) AS Descripcion_Repuesto,
        MAX(D.Unidad) AS Unidad,
        MAX(D.AlmacenCodigo) AS Almacen,
        COUNT(*) AS Lineas_En_Cot,
        SUM(ISNULL(D.Cantidad, 0)) AS Cantidad_Cotizada,
        AVG(
            CASE
                WHEN C.Moneda = 'LO' THEN ISNULL(D.PrecioBase, 0) / ISNULL(NULLIF(C.Tipocambio, 0), 1)
                ELSE ISNULL(D.PrecioBase, 0)
            END
        ) AS Precio_Base_USD,
        AVG(
            CASE
                WHEN C.Moneda = 'LO' THEN ISNULL(D.PrecioMinimo, 0) / ISNULL(NULLIF(C.Tipocambio, 0), 1)
                ELSE ISNULL(D.PrecioMinimo, 0)
            END
        ) AS Precio_Minimo_USD,
        SUM(
            CASE
                WHEN C.Moneda = 'LO' THEN ISNULL(D.MontoBruto, 0) / ISNULL(NULLIF(C.Tipocambio, 0), 1)
                ELSE ISNULL(D.MontoBruto, 0)
            END
        ) AS Monto_Bruto_Cot_USD,
        SUM(
            CASE
                WHEN C.Moneda = 'LO' THEN ISNULL(D.MontoDescuento, 0) / ISNULL(NULLIF(C.Tipocambio, 0), 1)
                ELSE ISNULL(D.MontoDescuento, 0)
            END
        ) AS Monto_Descuento_Cot_USD,
        SUM(
            CASE
                WHEN C.Moneda = 'LO' THEN (ISNULL(D.MontoBruto, 0) - ISNULL(D.MontoDescuento, 0)) / ISNULL(NULLIF(C.Tipocambio, 0), 1)
                ELSE (ISNULL(D.MontoBruto, 0) - ISNULL(D.MontoDescuento, 0))
            END
        ) AS Monto_Cotizado_Neto_USD
    FROM dbo.CM_Pedido C WITH(NOLOCK)
    INNER JOIN dbo.CM_PedidoDetalle D WITH(NOLOCK)
        ON C.UnidadReplicacion = D.UnidadReplicacion
        AND C.companyowner = D.companyowner
        AND C.PedidoCotizacion = D.PedidoCotizacion
    WHERE
        C.TipoPedidoCotizacion = 'CT'
        AND D.TipoComponente = 'A'
        AND C.FechaEmision >= :fecha_inicio
        AND C.FechaEmision < :fecha_fin
    GROUP BY
        C.UnidadReplicacion, C.companyowner, C.PedidoCotizacion, C.NumeroDocumento,
        CAST(C.FechaEmision AS DATE), CAST(C.FechaVencimiento AS DATE),
        C.Estado, ISNULL(C.SituacionCotizacion, 'SIN_CLASIF'),
        ISNULL(C.MotivoRechazo, ''), ISNULL(C.MotivoAnulacionCotizacion, ''),
        C.Vendedor, C.Sucursal, C.Cliente, C.ClienteNombres, C.ClienteRUC,
        C.Moneda, ISNULL(NULLIF(C.Tipocambio, 0), 1), D.Componente
),
Pedidos_Rel AS (
    SELECT
        PC.UnidadReplicacion,
        PC.CompanyOwner AS companyowner,
        PC.Cotizacion AS Nro_Cotizacion,
        PD.Componente AS Codigo_Repuesto,
        COUNT(DISTINCT P.PedidoCotizacion) AS Nro_Pedidos_Gen,
        MAX(P.PedidoCotizacion) AS Nro_Pedido_Ref,
        MIN(CAST(P.FechaEmision AS DATE)) AS Fecha_Pedido,
        MAX(P.Estado) AS Estado_Pedido,
        SUM(ISNULL(PD.Cantidad, 0)) AS Cantidad_Pedida,
        SUM(ISNULL(PD.CantidadFacturada, 0)) AS Cantidad_Facturada_ERP,
        SUM(
            CASE
                WHEN P.Moneda = 'LO' THEN (ISNULL(PD.MontoBruto, 0) - ISNULL(PD.MontoDescuento, 0)) / ISNULL(NULLIF(P.Tipocambio, 0), 1)
                ELSE (ISNULL(PD.MontoBruto, 0) - ISNULL(PD.MontoDescuento, 0))
            END
        ) AS Monto_Pedido_USD
    FROM dbo.CM_PedidoCotizacion PC WITH(NOLOCK)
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
        AND EXISTS (
            SELECT 1 FROM Cot_Items CI
            WHERE CI.UnidadReplicacion = PC.UnidadReplicacion
              AND CI.companyowner = PC.CompanyOwner
              AND CI.Nro_Cotizacion = PC.Cotizacion
        )
    GROUP BY
        PC.UnidadReplicacion, PC.CompanyOwner, PC.Cotizacion, PD.Componente
),
Comp_Unicos AS (
    SELECT DISTINCT
        PC.UnidadReplicacion,
        PC.CompanyOwner AS companyowner,
        PC.Cotizacion AS Nro_Cotizacion,
        PComp.Comprobante
    FROM dbo.CM_PedidoCotizacion PC WITH(NOLOCK)
    INNER JOIN dbo.CM_Pedido P WITH(NOLOCK)
        ON PC.UnidadReplicacion = P.UnidadReplicacion
        AND PC.CompanyOwner = P.companyowner
        AND PC.Pedido = P.PedidoCotizacion
    INNER JOIN dbo.CM_PedidoComprobante PComp WITH(NOLOCK)
        ON P.UnidadReplicacion = PComp.UnidadReplicacion
        AND P.companyowner = PComp.Companyowner
        AND P.PedidoCotizacion = PComp.PedidoCotizacion
    WHERE
        P.TipoPedidoCotizacion = 'PE'
        AND P.Estado <> 'AN'
        AND EXISTS (
            SELECT 1 FROM Cot_Items CI
            WHERE CI.UnidadReplicacion = PC.UnidadReplicacion
              AND CI.companyowner = PC.CompanyOwner
              AND CI.Nro_Cotizacion = PC.Cotizacion
        )
),
Fact_Rel AS (
    SELECT
        CU.UnidadReplicacion,
        CU.companyowner,
        CU.Nro_Cotizacion,
        CD.Componente AS Codigo_Repuesto,
        COUNT(DISTINCT CU.Comprobante) AS Nro_Facturas_Gen,
        MAX(CU.Comprobante) AS Nro_Factura_Ref,
        MIN(CAST(CR.FechaEmision AS DATE)) AS Fecha_Factura,
        SUM(CD.Cantidad * (CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END)) AS Cantidad_Facturada_Comp,
        SUM((CD.MontoBrutoExt - CD.MontoDescuentoExt) * (CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END)) AS Monto_Facturado_USD
    FROM Comp_Unicos CU
    INNER JOIN dbo.IN_ComprobanteDetalle CD WITH(NOLOCK)
        ON CU.UnidadReplicacion = CD.UnidadReplicacion
        AND CU.companyowner = CD.companyowner
        AND CU.Comprobante = CD.Comprobante
    INNER JOIN dbo.CR_InComprobanteAcum CR WITH(NOLOCK)
        ON CD.UnidadReplicacion = CR.UnidadReplicacion
        AND CD.companyowner = CR.companyowner
        AND CD.Comprobante = CR.Comprobante
    WHERE CD.TipoComponente = 'A'
    GROUP BY CU.UnidadReplicacion, CU.companyowner, CU.Nro_Cotizacion, CD.Componente
)
SELECT
    CI.Nro_Cotizacion,
    CI.NumeroDocumento_Cot,
    CI.Fecha_Cotizacion,
    CI.Fecha_Vencimiento,
    CI.Estado_Cotizacion,
    CI.Situacion_Cotizacion,
    CI.Motivo_Rechazo,
    CI.Motivo_Anulacion,
    CI.Cod_Asesor,
    COALESCE(V.NombreAsesor, CAST(CI.Cod_Asesor AS VARCHAR(50)), 'SIN ASESOR') AS Asesor_Cotizo,
    S.DescripcionLocal AS Sucursal,
    CASE S.DescripcionLocal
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
    CASE GM.DescripcionLocal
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
    M.DescripcionLocal AS Marca,
    CL.DescripcionLocal AS Linea_Producto,
    CF.DescripcionLocal AS Familia_Producto,
    CI.Unidad,
    CI.Almacen,
    CI.Moneda,
    CI.Tipo_Cambio,
    CI.Cantidad_Cotizada,
    CI.Precio_Base_USD,
    CI.Precio_Minimo_USD,
    CASE WHEN CI.Cantidad_Cotizada > 0 THEN CI.Monto_Cotizado_Neto_USD / CI.Cantidad_Cotizada ELSE 0 END AS Precio_Cotizado_Unit_USD,
    CI.Monto_Descuento_Cot_USD,
    CI.Monto_Cotizado_Neto_USD,
    ISNULL(IM.PrecioUnitarioDolares, 0) AS Costo_Ref_Unit_USD,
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
    ISNULL(PR.Cantidad_Pedida, 0) AS Cantidad_Pedida,
    ISNULL(PR.Monto_Pedido_USD, 0) AS Monto_Pedido_USD,
    CASE WHEN FR.Nro_Factura_Ref IS NOT NULL THEN 'SI' ELSE 'NO' END AS Tiene_Factura,
    FR.Nro_Factura_Ref,
    FR.Fecha_Factura,
    ISNULL(PR.Cantidad_Facturada_ERP, 0) AS Cantidad_Facturada_ERP,
    ISNULL(FR.Monto_Facturado_USD, 0) AS Monto_Facturado_USD,
    CASE
        WHEN CI.Estado_Cotizacion = 'AN' THEN 'ANULADA'
        WHEN FR.Nro_Factura_Ref IS NOT NULL THEN 'FACTURADO'
        WHEN PR.Nro_Pedido_Ref IS NOT NULL THEN 'EN_PEDIDO_SIN_FACTURA'
        WHEN CI.Estado_Cotizacion = 'RE' THEN 'RECHAZADA'
        ELSE 'PENDIENTE_O_PERDIDA'
    END AS Estatus_Embudo
FROM Cot_Items CI
INNER JOIN dbo.WH_ItemMast IM WITH(NOLOCK)
    ON CI.Codigo_Repuesto = IM.Item
LEFT JOIN dbo.WH_Marcas M WITH(NOLOCK)
    ON IM.MarcaCodigo = M.MarcaCodigo
INNER JOIN dbo.WH_ClaseLinea CL WITH(NOLOCK)
    ON IM.Linea = CL.Linea
INNER JOIN dbo.WH_ClaseFamilia CF WITH(NOLOCK)
    ON CF.Linea = IM.Linea AND CF.Familia = IM.Familia
LEFT JOIN dbo.AC_Sucursal S WITH(NOLOCK)
    ON CI.Cod_Sucursal = S.Sucursal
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
    IM.linea NOT IN ('03','09','10','05','08','13','11','12','14','18')
ORDER BY CI.Fecha_Cotizacion DESC, CI.Nro_Cotizacion DESC, CI.Codigo_Repuesto;
""")


SQL_PEDIDOS_MES = text("""
WITH Dim_Vendedor AS (
    SELECT
        Vendedor,
        MAX(Nvendedor) AS NombreAsesor
    FROM dbo.CR_InComprobanteAcum WITH(NOLOCK)
    WHERE Vendedor IS NOT NULL AND Nvendedor IS NOT NULL
    GROUP BY Vendedor
),
Ped_Items AS (
    SELECT
        P.UnidadReplicacion,
        P.companyowner,
        P.PedidoCotizacion AS Nro_Pedido,
        P.NumeroDocumento AS NumeroDocumento_Ped,
        CAST(P.FechaEmision AS DATE) AS Fecha_Pedido,
        P.Estado AS Estado_Pedido,
        P.Vendedor AS Cod_Asesor,
        P.Sucursal AS Cod_Sucursal,
        P.Cliente AS Cliente_Cod,
        P.ClienteNombres AS Cliente_Nombre,
        P.Moneda,
        ISNULL(NULLIF(P.Tipocambio, 0), 1) AS Tipo_Cambio,
        D.Componente AS Codigo_Repuesto,
        MAX(D.DescripcionComponente) AS Descripcion_Repuesto,
        MAX(D.Unidad) AS Unidad,
        MAX(D.AlmacenCodigo) AS Almacen,
        SUM(ISNULL(D.Cantidad, 0)) AS Cantidad_Pedida,
        SUM(ISNULL(D.CantidadFacturada, 0)) AS Cantidad_Facturada_ERP,
        SUM(ISNULL(D.CantidadPorAtender, 0)) AS Cantidad_Por_Atender,
        SUM(
            CASE
                WHEN P.Moneda = 'LO' THEN (ISNULL(D.MontoBruto, 0) - ISNULL(D.MontoDescuento, 0)) / ISNULL(NULLIF(P.Tipocambio, 0), 1)
                ELSE (ISNULL(D.MontoBruto, 0) - ISNULL(D.MontoDescuento, 0))
            END
        ) AS Monto_Pedido_Neto_USD
    FROM dbo.CM_Pedido P WITH(NOLOCK)
    INNER JOIN dbo.CM_PedidoDetalle D WITH(NOLOCK)
        ON P.UnidadReplicacion = D.UnidadReplicacion
        AND P.companyowner = D.companyowner
        AND P.PedidoCotizacion = D.PedidoCotizacion
    WHERE
        P.TipoPedidoCotizacion = 'PE'
        AND D.TipoComponente = 'A'
        AND P.FechaEmision >= :fecha_inicio
        AND P.FechaEmision < :fecha_fin
    GROUP BY
        P.UnidadReplicacion, P.companyowner, P.PedidoCotizacion, P.NumeroDocumento,
        CAST(P.FechaEmision AS DATE), P.Estado, P.Vendedor, P.Sucursal,
        P.Cliente, P.ClienteNombres, P.Moneda, ISNULL(NULLIF(P.Tipocambio, 0), 1),
        D.Componente
),
Cot_Origen AS (
    SELECT
        PC.UnidadReplicacion,
        PC.CompanyOwner AS companyowner,
        PC.Pedido AS Nro_Pedido,
        MAX(PC.Cotizacion) AS Nro_Cotizacion_Origen
    FROM dbo.CM_PedidoCotizacion PC WITH(NOLOCK)
    WHERE EXISTS (
        SELECT 1 FROM Ped_Items PI
        WHERE PI.UnidadReplicacion = PC.UnidadReplicacion
          AND PI.companyowner = PC.CompanyOwner
          AND PI.Nro_Pedido = PC.Pedido
    )
    GROUP BY PC.UnidadReplicacion, PC.CompanyOwner, PC.Pedido
),
Fact_Ped AS (
    SELECT
        PComp.UnidadReplicacion,
        PComp.Companyowner AS companyowner,
        PComp.PedidoCotizacion AS Nro_Pedido,
        CD.Componente AS Codigo_Repuesto,
        MAX(PComp.Comprobante) AS Nro_Factura_Ref,
        MIN(CAST(CR.FechaEmision AS DATE)) AS Fecha_Factura,
        SUM((CD.MontoBrutoExt - CD.MontoDescuentoExt) * (CASE WHEN CR.TipoComprobante = 'NC' THEN -1 ELSE 1 END)) AS Monto_Facturado_USD
    FROM dbo.CM_PedidoComprobante PComp WITH(NOLOCK)
    INNER JOIN dbo.IN_ComprobanteDetalle CD WITH(NOLOCK)
        ON PComp.UnidadReplicacion = CD.UnidadReplicacion
        AND PComp.Companyowner = CD.companyowner
        AND PComp.Comprobante = CD.Comprobante
    INNER JOIN dbo.CR_InComprobanteAcum CR WITH(NOLOCK)
        ON CD.UnidadReplicacion = CR.UnidadReplicacion
        AND CD.companyowner = CR.companyowner
        AND CD.Comprobante = CR.Comprobante
    WHERE
        CD.TipoComponente = 'A'
        AND EXISTS (
            SELECT 1 FROM Ped_Items PI
            WHERE PI.UnidadReplicacion = PComp.UnidadReplicacion
              AND PI.companyowner = PComp.Companyowner
              AND PI.Nro_Pedido = PComp.PedidoCotizacion
        )
    GROUP BY PComp.UnidadReplicacion, PComp.Companyowner, PComp.PedidoCotizacion, CD.Componente
)
SELECT
    PI.Nro_Pedido,
    PI.NumeroDocumento_Ped,
    PI.Fecha_Pedido,
    PI.Estado_Pedido,
    CASE WHEN CO.Nro_Cotizacion_Origen IS NOT NULL THEN 'DESDE_COTIZACION' ELSE 'PEDIDO_DIRECTO' END AS Origen_Pedido,
    CO.Nro_Cotizacion_Origen,
    PI.Cod_Asesor,
    COALESCE(V.NombreAsesor, CAST(PI.Cod_Asesor AS VARCHAR(50)), 'SIN ASESOR') AS Asesor,
    S.DescripcionLocal AS Sucursal,
    PI.Cliente_Cod,
    PI.Cliente_Nombre,
    PI.Codigo_Repuesto,
    PI.Descripcion_Repuesto,
    M.DescripcionLocal AS Marca,
    CL.DescripcionLocal AS Linea_Producto,
    CF.DescripcionLocal AS Familia_Producto,
    PI.Unidad,
    PI.Almacen,
    PI.Cantidad_Pedida,
    PI.Cantidad_Facturada_ERP,
    PI.Cantidad_Por_Atender,
    PI.Monto_Pedido_Neto_USD,
    CASE WHEN FP.Nro_Factura_Ref IS NOT NULL THEN 'SI' ELSE 'NO' END AS Tiene_Factura,
    FP.Nro_Factura_Ref,
    FP.Fecha_Factura,
    ISNULL(FP.Monto_Facturado_USD, 0) AS Monto_Facturado_USD
FROM Ped_Items PI
INNER JOIN dbo.WH_ItemMast IM WITH(NOLOCK)
    ON PI.Codigo_Repuesto = IM.Item
LEFT JOIN dbo.WH_Marcas M WITH(NOLOCK)
    ON IM.MarcaCodigo = M.MarcaCodigo
INNER JOIN dbo.WH_ClaseLinea CL WITH(NOLOCK)
    ON IM.Linea = CL.Linea
INNER JOIN dbo.WH_ClaseFamilia CF WITH(NOLOCK)
    ON CF.Linea = IM.Linea AND CF.Familia = IM.Familia
LEFT JOIN dbo.AC_Sucursal S WITH(NOLOCK)
    ON PI.Cod_Sucursal = S.Sucursal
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
WHERE
    IM.linea NOT IN ('03','09','10','05','08','13','11','12','14','18')
ORDER BY PI.Fecha_Pedido DESC, PI.Nro_Pedido DESC, PI.Codigo_Repuesto;
""")


def estilizar_tabla(ws, df, usd_cols=(), int_cols=(), pct_cols=(), date_cols=(), center_cols=(), freeze="B2"):
    font_name = "Calibri"
    f_hdr = Font(name=font_name, size=10, bold=True, color="FFFFFF")
    f_body = Font(name=font_name, size=10, color="0F172A")
    fill_navy = PatternFill("solid", fgColor="1E293B")
    fill_zebra = PatternFill("solid", fgColor="F8FAFC")
    fill_white = PatternFill("solid", fgColor="FFFFFF")
    thin = Side(style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    al_hdr = Alignment(horizontal="center", vertical="center", wrap_text=True)
    al_left = Alignment(horizontal="left", vertical="center")
    al_right = Alignment(horizontal="right", vertical="center")
    al_center = Alignment(horizontal="center", vertical="center")

    cols = list(df.columns)
    ws.row_dimensions[1].height = 28
    for ci, col_name in enumerate(cols, 1):
        cell = ws.cell(1, ci, col_name)
        cell.font, cell.fill, cell.alignment, cell.border = f_hdr, fill_navy, al_hdr, border

    for ri, row in enumerate(df.itertuples(index=False), start=2):
        zfill = fill_zebra if ri % 2 == 1 else fill_white
        for ci, val in enumerate(row, 1):
            col_name = cols[ci - 1]
            cell = ws.cell(ri, ci, limpiar_valor_excel(val))
            cell.font, cell.fill, cell.border = f_body, zfill, border
            if col_name in usd_cols:
                cell.number_format = '$#,##0.00;($#,##0.00);"-"'
                cell.alignment = al_right
            elif col_name in int_cols:
                cell.number_format = "#,##0"
                cell.alignment = al_right
            elif col_name in pct_cols:
                cell.number_format = "0.0%"
                cell.alignment = al_right
            elif col_name in date_cols:
                cell.number_format = "yyyy-mm-dd"
                cell.alignment = al_center
            elif col_name in center_cols:
                cell.alignment = al_center
            else:
                cell.alignment = al_left

    last_row = max(len(df) + 1, 2)
    last_col_letter = get_column_letter(len(cols))
    ws.freeze_panes = freeze
    ws.auto_filter.ref = f"A1:{last_col_letter}{last_row}"

    for ci, col_name in enumerate(cols, 1):
        if len(df) > 0:
            q = df[col_name].fillna("").astype(str).str.len().quantile(0.95)
            col_len = int(q) if pd.notna(q) else 10
        else:
            col_len = 10
        max_len = max(len(str(col_name)), col_len)
        ws.column_dimensions[get_column_letter(ci)].width = min(max(max_len + 3, 11), 42)


def construir_resumen(ws, df_cot, df_ped, periodo_lbl):
    ws.views.sheetView[0].showGridLines = False
    font_name = "Calibri"
    f_title = Font(name=font_name, size=14, bold=True, color="FFFFFF")
    f_sec = Font(name=font_name, size=11, bold=True, color="1E293B")
    f_hdr = Font(name=font_name, size=10, bold=True, color="FFFFFF")
    f_body = Font(name=font_name, size=10, color="0F172A")
    f_bold = Font(name=font_name, size=10, bold=True, color="0F172A")
    fill_navy = PatternFill("solid", fgColor="1E293B")
    fill_slate = PatternFill("solid", fgColor="334155")
    fill_sec = PatternFill("solid", fgColor="E2E8F0")
    fill_card = PatternFill("solid", fgColor="F1F5F9")
    fill_zebra = PatternFill("solid", fgColor="F8FAFC")
    fill_white = PatternFill("solid", fgColor="FFFFFF")
    thin = Side(style="thin", color="CBD5E1")
    b_thin = Border(left=thin, right=thin, top=thin, bottom=thin)

    ws.merge_cells("B2:J2")
    ws["B2"] = f"REPORTE DE COTIZACIONES Y EMBUDO COMERCIAL - PERIODO {periodo_lbl}"
    ws["B2"].font, ws["B2"].fill = f_title, fill_navy
    ws["B2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[2].height = 28

    act = df_cot[df_cot["Estado_Cotizacion"] != "AN"].copy()
    act["Linea_Producto"] = act["Linea_Producto"].fillna("SIN LINEA")
    act["Asesor_Cotizo"] = act["Asesor_Cotizo"].fillna("SIN ASESOR")
    act["Sucursal"] = act["Sucursal"].fillna("SIN SUCURSAL")

    cot_unicas = int(act["Nro_Cotizacion"].nunique())
    cot_con_ped = int(act.loc[act["Tiene_Pedido"] == "SI", "Nro_Cotizacion"].nunique())
    cot_con_fac = int(act.loc[act["Tiene_Factura"] == "SI", "Nro_Cotizacion"].nunique())
    monto_cot = float(act["Monto_Cotizado_Neto_USD"].sum())
    monto_fac = float(act.loc[act["Tiene_Factura"] == "SI", "Monto_Cotizado_Neto_USD"].sum())
    monto_no_fac = monto_cot - monto_fac
    ped_unicos = int(df_ped.loc[df_ped["Estado_Pedido"] != "AN", "Nro_Pedido"].nunique())
    ped_directos = int(
        df_ped.loc[
            (df_ped["Estado_Pedido"] != "AN") & (df_ped["Origen_Pedido"] == "PEDIDO_DIRECTO"),
            "Nro_Pedido",
        ].nunique()
    )

    kpis = [
        ("Cotizaciones Unicas", cot_unicas, "#,##0"),
        ("Pasaron a Pedido", cot_con_ped, "#,##0"),
        ("Conv. Docs (Cot -> Fact)", (cot_con_fac / cot_unicas) if cot_unicas else 0.0, "0.0%"),
        ("Monto Cotizado (USD)", monto_cot, "$#,##0"),
        ("Monto Cot. Facturado (USD)", monto_fac, "$#,##0"),
        ("Monto No Facturado (USD)", monto_no_fac, "$#,##0"),
        ("Conv. USD (Cot -> Fact)", (monto_fac / monto_cot) if monto_cot else 0.0, "0.0%"),
        ("Pedidos Totales Mes", ped_unicos, "#,##0"),
        ("Pedidos Directos (Sin Cot.)", ped_directos, "#,##0"),
    ]
    ws.row_dimensions[4].height = 26
    ws.row_dimensions[5].height = 24
    for idx, (lbl, val, fmt) in enumerate(kpis):
        col = 2 + idx
        c1 = ws.cell(4, col, lbl)
        c1.font = Font(name=font_name, size=9, bold=True, color="475569")
        c1.fill, c1.border = fill_card, b_thin
        c1.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

        c2 = ws.cell(5, col, val)
        c2.font = Font(name=font_name, size=11, bold=True, color="0F172A")
        c2.fill, c2.border, c2.number_format = fill_card, b_thin, fmt
        c2.alignment = Alignment(horizontal="center", vertical="center")

    # Tabla 1: Resumen por Linea de Producto
    ws.merge_cells("B7:J7")
    ws["B7"] = "1. EMBUDO POR LINEA DE PRODUCTO (SIN ANULADAS)"
    ws["B7"].font, ws["B7"].fill = f_sec, fill_sec
    ws.row_dimensions[7].height = 22

    res_lin = act.groupby("Linea_Producto", as_index=False).agg(
        Cotizaciones=("Nro_Cotizacion", "nunique"),
        Con_Pedido=("Nro_Cotizacion", lambda s: s[act.loc[s.index, "Tiene_Pedido"] == "SI"].nunique()),
        Facturadas=("Nro_Cotizacion", lambda s: s[act.loc[s.index, "Tiene_Factura"] == "SI"].nunique()),
        Items_Cotizados=("Codigo_Repuesto", "count"),
        Monto_Cotizado_USD=("Monto_Cotizado_Neto_USD", "sum"),
        Monto_Cot_Fact_USD=("Monto_Cotizado_Neto_USD", lambda s: s[act.loc[s.index, "Tiene_Factura"] == "SI"].sum()),
    ).sort_values("Monto_Cotizado_USD", ascending=False)
    res_lin["Conv_Docs_Pct"] = np.where(res_lin["Cotizaciones"] > 0, res_lin["Facturadas"] / res_lin["Cotizaciones"], 0.0)
    res_lin["Conv_USD_Pct"] = np.where(
        res_lin["Monto_Cotizado_USD"] > 0, res_lin["Monto_Cot_Fact_USD"] / res_lin["Monto_Cotizado_USD"], 0.0
    )

    ws.row_dimensions[8].height = 26
    for ci, h in enumerate(res_lin.columns, 2):
        c = ws.cell(8, ci, h)
        c.font, c.fill, c.border = f_hdr, fill_navy, b_thin
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    r_cur = 9
    for idx, row in enumerate(res_lin.itertuples(index=False)):
        zfill = fill_zebra if idx % 2 == 1 else fill_white
        for ci, val in enumerate(row, 2):
            c = ws.cell(r_cur, ci, limpiar_valor_excel(val))
            c.font = f_bold if ci == 2 else f_body
            c.fill, c.border = zfill, b_thin
            if ci == 2:
                c.alignment = Alignment(horizontal="left", vertical="center")
            elif ci in (3, 4, 5, 6):
                c.number_format, c.alignment = "#,##0", Alignment(horizontal="right", vertical="center")
            elif ci in (7, 8):
                c.number_format, c.alignment = "$#,##0", Alignment(horizontal="right", vertical="center")
            else:
                c.number_format, c.alignment = "0.0%", Alignment(horizontal="right", vertical="center")
        r_cur += 1

    # Tabla 2: Ranking por Asesor
    r_cur += 1
    ws.merge_cells(start_row=r_cur, start_column=2, end_row=r_cur, end_column=10)
    ws.cell(r_cur, 2, "2. DESEMPENO POR ASESOR QUE COTIZO (TOP 30 POR MONTO COTIZADO)").font = f_sec
    ws.cell(r_cur, 2).fill = fill_sec
    ws.row_dimensions[r_cur].height = 22
    r_cur += 1

    res_ase = act.groupby(["Asesor_Cotizo", "Sucursal"], as_index=False).agg(
        Cotizaciones=("Nro_Cotizacion", "nunique"),
        Con_Pedido=("Nro_Cotizacion", lambda s: s[act.loc[s.index, "Tiene_Pedido"] == "SI"].nunique()),
        Facturadas=("Nro_Cotizacion", lambda s: s[act.loc[s.index, "Tiene_Factura"] == "SI"].nunique()),
        Monto_Cotizado_USD=("Monto_Cotizado_Neto_USD", "sum"),
        Monto_Cot_Fact_USD=("Monto_Cotizado_Neto_USD", lambda s: s[act.loc[s.index, "Tiene_Factura"] == "SI"].sum()),
    ).sort_values("Monto_Cotizado_USD", ascending=False).head(30)
    res_ase["Conv_Docs_Pct"] = np.where(res_ase["Cotizaciones"] > 0, res_ase["Facturadas"] / res_ase["Cotizaciones"], 0.0)
    res_ase["Conv_USD_Pct"] = np.where(
        res_ase["Monto_Cotizado_USD"] > 0, res_ase["Monto_Cot_Fact_USD"] / res_ase["Monto_Cotizado_USD"], 0.0
    )

    ws.row_dimensions[r_cur].height = 26
    for ci, h in enumerate(res_ase.columns, 2):
        c = ws.cell(r_cur, ci, h)
        c.font, c.fill, c.border = f_hdr, fill_slate, b_thin
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    r_cur += 1

    for idx, row in enumerate(res_ase.itertuples(index=False)):
        zfill = fill_zebra if idx % 2 == 1 else fill_white
        for ci, val in enumerate(row, 2):
            c = ws.cell(r_cur, ci, limpiar_valor_excel(val))
            c.font = f_bold if ci == 2 else f_body
            c.fill, c.border = zfill, b_thin
            if ci in (2, 3):
                c.alignment = Alignment(horizontal="left", vertical="center")
            elif ci in (4, 5, 6):
                c.number_format, c.alignment = "#,##0", Alignment(horizontal="right", vertical="center")
            elif ci in (7, 8):
                c.number_format, c.alignment = "$#,##0", Alignment(horizontal="right", vertical="center")
            else:
                c.number_format, c.alignment = "0.0%", Alignment(horizontal="right", vertical="center")
        r_cur += 1

    widths = {"A": 3, "B": 28, "C": 20, "D": 16, "E": 17, "F": 18, "G": 19, "H": 17, "I": 16, "J": 18}
    for col_l, w in widths.items():
        ws.column_dimensions[col_l].width = w


def main():
    parser = argparse.ArgumentParser(
        description="Genera reporte Excel mensual de Cotizaciones y Pedidos desde Spring ERP."
    )
    parser.add_argument(
        "--mes",
        type=str,
        default=None,
        help="Mes objetivo en formato YYYY-MM (por defecto: mes actual).",
    )
    args = parser.parse_args()

    t0 = time.time()
    fecha_inicio, fecha_fin, tag_mes, periodo_lbl = rango_mes(args.mes)
    out_file = f"Reporte_Cotizaciones_{tag_mes}.xlsx"

    print(f"Extrayendo periodo {periodo_lbl} ({fecha_inicio} a {fecha_fin}) desde Spring ERP...")
    engine = crear_engine()

    with engine.connect() as conn:
        df_cot = pd.read_sql(
            SQL_COTIZACIONES_MES, conn, params={"fecha_inicio": fecha_inicio, "fecha_fin": fecha_fin}
        )
        df_ped = pd.read_sql(
            SQL_PEDIDOS_MES, conn, params={"fecha_inicio": fecha_inicio, "fecha_fin": fecha_fin}
        )

    print(f"Filas extraidas -> Cotizaciones detalle: {len(df_cot):,} | Pedidos detalle: {len(df_ped):,}")

    # Ranking de fugas por SKU (repuestos mas cotizados y no facturados en el mes)
    act = df_cot[df_cot["Estado_Cotizacion"] != "AN"].copy()
    act["Marca"] = act["Marca"].fillna("SIN MARCA")
    act["Linea_Producto"] = act["Linea_Producto"].fillna("SIN LINEA")
    act["Descripcion_Repuesto"] = act["Descripcion_Repuesto"].fillna("")
    act["Monto_No_Facturado_USD"] = np.where(act["Tiene_Factura"] == "SI", 0.0, act["Monto_Cotizado_Neto_USD"])

    df_fugas = act.groupby(
        ["Codigo_Repuesto", "Descripcion_Repuesto", "Marca", "Linea_Producto"], as_index=False
    ).agg(
        Veces_Cotizado=("Nro_Cotizacion", "nunique"),
        Veces_Facturado=("Nro_Cotizacion", lambda s: s[act.loc[s.index, "Tiene_Factura"] == "SI"].nunique()),
        Cant_Cotizada=("Cantidad_Cotizada", "sum"),
        Cant_Facturada=("Cantidad_Facturada_ERP", "sum"),
        Precio_Base_Prom_USD=("Precio_Base_USD", "mean"),
        Precio_Minimo_Prom_USD=("Precio_Minimo_USD", "mean"),
        Precio_Cot_Prom_USD=("Precio_Cotizado_Unit_USD", "mean"),
        Costo_Ref_Unit_USD=("Costo_Ref_Unit_USD", "max"),
        Monto_Cotizado_USD=("Monto_Cotizado_Neto_USD", "sum"),
        Monto_No_Facturado_USD=("Monto_No_Facturado_USD", "sum"),
    )
    df_fugas["Conv_USD_Pct"] = np.where(
        df_fugas["Monto_Cotizado_USD"] > 0,
        (df_fugas["Monto_Cotizado_USD"] - df_fugas["Monto_No_Facturado_USD"]) / df_fugas["Monto_Cotizado_USD"],
        0.0,
    )
    df_fugas = df_fugas.sort_values("Monto_No_Facturado_USD", ascending=False).head(300)

    print("Construyendo libro Excel estilizado...")
    wb = openpyxl.Workbook()
    ws_res = wb.active
    ws_res.title = "Resumen_Embudo_Mes"
    ws_cot = wb.create_sheet("Detalle_Cotizaciones_Mes")
    ws_ped = wb.create_sheet("Detalle_Pedidos_Mes")
    ws_fug = wb.create_sheet("Fugas_Por_SKU_Mes")

    construir_resumen(ws_res, df_cot, df_ped, periodo_lbl)

    estilizar_tabla(
        ws_cot,
        df_cot,
        usd_cols={
            "Precio_Base_USD", "Precio_Minimo_USD", "Precio_Cotizado_Unit_USD",
            "Monto_Descuento_Cot_USD", "Monto_Cotizado_Neto_USD", "Costo_Ref_Unit_USD",
            "Monto_Pedido_USD", "Monto_Facturado_USD",
        },
        int_cols={"Cantidad_Cotizada", "Cantidad_Pedida", "Cantidad_Facturada_ERP", "Dias_Cot_a_Pedido"},
        pct_cols={"Margen_Cotizado_Pct"},
        date_cols={"Fecha_Cotizacion", "Fecha_Vencimiento", "Fecha_Pedido", "Fecha_Factura"},
        center_cols={
            "Estado_Cotizacion", "Situacion_Cotizacion", "Moneda", "Unidad",
            "Tiene_Pedido", "Estado_Pedido", "Tiene_Factura", "Estatus_Embudo",
        },
        freeze="D2",
    )

    if len(df_cot) > 0:
        last_cot = len(df_cot) + 1
        col_est = get_column_letter(list(df_cot.columns).index("Estatus_Embudo") + 1)
        col_mg = get_column_letter(list(df_cot.columns).index("Margen_Cotizado_Pct") + 1)
        ws_cot.conditional_formatting.add(
            f"{col_est}2:{col_est}{last_cot}",
            CellIsRule(
                operator="equal",
                formula=['"FACTURADO"'],
                fill=PatternFill("solid", fgColor="DCFCE7"),
                font=Font(name="Calibri", size=10, bold=True, color="166534"),
            ),
        )
        ws_cot.conditional_formatting.add(
            f"{col_est}2:{col_est}{last_cot}",
            CellIsRule(
                operator="equal",
                formula=['"EN_PEDIDO_SIN_FACTURA"'],
                fill=PatternFill("solid", fgColor="FEF3C7"),
                font=Font(name="Calibri", size=10, bold=True, color="92400E"),
            ),
        )
        ws_cot.conditional_formatting.add(
            f"{col_est}2:{col_est}{last_cot}",
            CellIsRule(
                operator="equal",
                formula=['"PENDIENTE_O_PERDIDA"'],
                fill=PatternFill("solid", fgColor="FEE2E2"),
                font=Font(name="Calibri", size=10, bold=True, color="991B1B"),
            ),
        )
        ws_cot.conditional_formatting.add(
            f"{col_mg}2:{col_mg}{last_cot}",
            CellIsRule(
                operator="lessThan",
                formula=["0.15"],
                fill=PatternFill("solid", fgColor="FEE2E2"),
                font=Font(name="Calibri", size=10, bold=True, color="991B1B"),
            ),
        )

    estilizar_tabla(
        ws_ped,
        df_ped,
        usd_cols={"Monto_Pedido_Neto_USD", "Monto_Facturado_USD"},
        int_cols={"Cantidad_Pedida", "Cantidad_Facturada_ERP", "Cantidad_Por_Atender"},
        date_cols={"Fecha_Pedido", "Fecha_Factura"},
        center_cols={"Estado_Pedido", "Origen_Pedido", "Unidad", "Tiene_Factura"},
        freeze="D2",
    )

    estilizar_tabla(
        ws_fug,
        df_fugas,
        usd_cols={
            "Precio_Base_Prom_USD", "Precio_Minimo_Prom_USD", "Precio_Cot_Prom_USD",
            "Costo_Ref_Unit_USD", "Monto_Cotizado_USD", "Monto_No_Facturado_USD",
        },
        int_cols={"Veces_Cotizado", "Veces_Facturado", "Cant_Cotizada", "Cant_Facturada"},
        pct_cols={"Conv_USD_Pct"},
        center_cols={"Marca"},
        freeze="C2",
    )

    wb.save(out_file)
    print(f"Reporte generado exitosamente: {out_file} ({time.time() - t0:.2f}s)")


if __name__ == "__main__":
    main()