import os
import urllib.parse
import pandas as pd
import pyodbc
from sqlalchemy import create_engine, text

SERVER = "172.16.70.51,1433"
DATABASE = "Spring"
USERNAME = "uvis"
PASSWORD = os.getenv("SPRING_DB_PWD", "")
OUT_EXCEL = "Resumen_Embudo_Ventas_2026.xlsx"


def crear_engine():
    if not PASSWORD:
        raise ValueError("Define $env:SPRING_DB_PWD antes de ejecutar.")
    drivers = [d for d in pyodbc.drivers() if "SQL Server" in d]
    driver = next(
        (d for d in ["ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server", "SQL Server"] if d in drivers),
        drivers[0],
    )
    conn_str = (
        f"DRIVER={{{driver}}};SERVER={SERVER};DATABASE={DATABASE};"
        f"UID={USERNAME};PWD={PASSWORD};Encrypt=no;TrustServerCertificate=yes;"
    )
    return create_engine(f"mssql+pyodbc:///?odbc_connect={urllib.parse.quote_plus(conn_str)}")


def main():
    engine = crear_engine()

    # 1. Verificar codigos de Moneda y Top 10 cotizaciones con MontoTotal extremo en 2026
    q_moneda = text("""
        SELECT Moneda, COUNT(*) AS Docs, MAX(MontoTotal) AS Max_MontoTotal
        FROM dbo.CM_Pedido WITH(NOLOCK)
        WHERE TipoPedidoCotizacion = 'CT' AND FechaEmision >= '2026-01-01'
        GROUP BY Moneda;
    """)

    q_outliers_ct = text("""
        SELECT TOP 10
            PedidoCotizacion, FechaEmision, Estado, SituacionCotizacion,
            Moneda, Tipocambio, MontoTotal, Vendedor, Sucursal, ClienteNombres
        FROM dbo.CM_Pedido WITH(NOLOCK)
        WHERE TipoPedidoCotizacion = 'CT' AND FechaEmision >= '2026-01-01'
        ORDER BY MontoTotal DESC;
    """)

    # 2. Embudo agregado por Mes y Linea (solo repuestos, excluyendo tus lineas no-repuesto)
    q_embudo_resumen = text("""
        WITH Cot_Cab AS (
            SELECT
                C.UnidadReplicacion,
                C.companyowner,
                C.PedidoCotizacion AS Cotizacion,
                YEAR(C.FechaEmision) AS Anno,
                MONTH(C.FechaEmision) AS Mes,
                CL.DescripcionLocal AS Dlinea,
                SUM(ISNULL(D.Cantidad, 0)) AS Cant_Cotizada,
                SUM(
                    CASE
                        WHEN C.Moneda = 'LO' THEN (ISNULL(D.MontoBruto, 0) - ISNULL(D.MontoDescuento, 0)) / ISNULL(NULLIF(C.Tipocambio, 0), 1)
                        ELSE (ISNULL(D.MontoBruto, 0) - ISNULL(D.MontoDescuento, 0))
                    END
                ) AS MontoCotizado_USD
            FROM dbo.CM_Pedido C WITH(NOLOCK)
            INNER JOIN dbo.CM_PedidoDetalle D WITH(NOLOCK)
                ON C.UnidadReplicacion = D.UnidadReplicacion
                AND C.companyowner = D.companyowner
                AND C.PedidoCotizacion = D.PedidoCotizacion
            INNER JOIN dbo.WH_ItemMast IM WITH(NOLOCK)
                ON D.Componente = IM.Item
            INNER JOIN dbo.WH_ClaseLinea CL WITH(NOLOCK)
                ON IM.Linea = CL.Linea
            WHERE
                C.TipoPedidoCotizacion = 'CT'
                AND C.Estado <> 'AN'
                AND D.TipoComponente = 'A'
                AND IM.linea NOT IN ('03','09','10','05','08','13','11','12','14','18')
                AND C.FechaEmision >= '2026-01-01'
                AND C.FechaEmision < '2027-02-01'
            GROUP BY
                C.UnidadReplicacion, C.companyowner, C.PedidoCotizacion,
                YEAR(C.FechaEmision), MONTH(C.FechaEmision), CL.DescripcionLocal
        ),
        Cot_Con_Pedido AS (
            SELECT DISTINCT
                PC.UnidadReplicacion,
                PC.CompanyOwner AS companyowner,
                PC.Cotizacion
            FROM dbo.CM_PedidoCotizacion PC WITH(NOLOCK)
            INNER JOIN dbo.CM_Pedido P WITH(NOLOCK)
                ON PC.UnidadReplicacion = P.UnidadReplicacion
                AND PC.CompanyOwner = P.companyowner
                AND PC.Pedido = P.PedidoCotizacion
            WHERE P.TipoPedidoCotizacion = 'PE' AND P.Estado <> 'AN'
        ),
        Cot_Con_Factura AS (
            SELECT DISTINCT
                PC.UnidadReplicacion,
                PC.CompanyOwner AS companyowner,
                PC.Cotizacion
            FROM dbo.CM_PedidoCotizacion PC WITH(NOLOCK)
            INNER JOIN dbo.CM_Pedido P WITH(NOLOCK)
                ON PC.UnidadReplicacion = P.UnidadReplicacion
                AND PC.CompanyOwner = P.companyowner
                AND PC.Pedido = P.PedidoCotizacion
            INNER JOIN dbo.CM_PedidoComprobante PComp WITH(NOLOCK)
                ON P.UnidadReplicacion = PComp.UnidadReplicacion
                AND P.companyowner = PComp.Companyowner
                AND P.PedidoCotizacion = PComp.PedidoCotizacion
            WHERE P.TipoPedidoCotizacion = 'PE' AND P.Estado <> 'AN'
        )
        SELECT
            C.Anno,
            C.Mes,
            C.Dlinea,
            COUNT(DISTINCT C.Cotizacion) AS Cotizaciones,
            COUNT(DISTINCT CASE WHEN P.Cotizacion IS NOT NULL THEN C.Cotizacion END) AS Pasaron_a_Pedido,
            COUNT(DISTINCT CASE WHEN F.Cotizacion IS NOT NULL THEN C.Cotizacion END) AS Facturadas,
            SUM(C.MontoCotizado_USD) AS MontoCotizado_USD,
            SUM(CASE WHEN P.Cotizacion IS NOT NULL THEN C.MontoCotizado_USD ELSE 0 END) AS MontoCot_ConPedido_USD,
            SUM(CASE WHEN F.Cotizacion IS NOT NULL THEN C.MontoCotizado_USD ELSE 0 END) AS MontoCot_Facturado_USD
        FROM Cot_Cab C
        LEFT JOIN Cot_Con_Pedido P
            ON C.UnidadReplicacion = P.UnidadReplicacion
            AND C.companyowner = P.companyowner
            AND C.Cotizacion = P.Cotizacion
        LEFT JOIN Cot_Con_Factura F
            ON C.UnidadReplicacion = F.UnidadReplicacion
            AND C.companyowner = F.companyowner
            AND C.Cotizacion = F.Cotizacion
        GROUP BY C.Anno, C.Mes, C.Dlinea
        ORDER BY C.Anno, C.Mes, MontoCotizado_USD DESC;
    """)

    with engine.connect() as conn:
        df_mon = pd.read_sql(q_moneda, conn)
        df_out = pd.read_sql(q_outliers_ct, conn)
        df_emb = pd.read_sql(q_embudo_resumen, conn)

    # Resumen por Mes
    res_mes = df_emb.groupby(["Anno", "Mes"], as_index=False).agg(
        Cotizaciones=("Cotizaciones", "sum"),
        Pasaron_a_Pedido=("Pasaron_a_Pedido", "sum"),
        Facturadas=("Facturadas", "sum"),
        MontoCotizado_USD=("MontoCotizado_USD", "sum"),
        MontoCot_ConPedido_USD=("MontoCot_ConPedido_USD", "sum"),
        MontoCot_Facturado_USD=("MontoCot_Facturado_USD", "sum"),
    )
    res_mes["Conv_Cot_Pedido_Pct"] = (res_mes["Pasaron_a_Pedido"] / res_mes["Cotizaciones"] * 100).round(1)
    res_mes["Conv_Pedido_Fact_Pct"] = (res_mes["Facturadas"] / res_mes["Pasaron_a_Pedido"].replace(0, pd.NA) * 100).round(1)
    res_mes["Conv_Total_Pct"] = (res_mes["Facturadas"] / res_mes["Cotizaciones"] * 100).round(1)

    # Resumen por Linea (Top 15)
    res_lin = df_emb.groupby("Dlinea", as_index=False).agg(
        Cotizaciones=("Cotizaciones", "sum"),
        Pasaron_a_Pedido=("Pasaron_a_Pedido", "sum"),
        Facturadas=("Facturadas", "sum"),
        MontoCotizado_USD=("MontoCotizado_USD", "sum"),
        MontoCot_Facturado_USD=("MontoCot_Facturado_USD", "sum"),
    ).sort_values("Cotizaciones", ascending=False)
    res_lin["Conv_Cot_Pedido_Pct"] = (res_lin["Pasaron_a_Pedido"] / res_lin["Cotizaciones"] * 100).round(1)
    res_lin["Conv_Total_Pct"] = (res_lin["Facturadas"] / res_lin["Cotizaciones"] * 100).round(1)

    with pd.ExcelWriter(OUT_EXCEL, engine="openpyxl") as writer:
        res_mes.to_excel(writer, sheet_name="Embudo_Mensual", index=False)
        res_lin.to_excel(writer, sheet_name="Embudo_Por_Linea", index=False)
        df_emb.to_excel(writer, sheet_name="Detalle_Mes_Linea", index=False)
        df_out.to_excel(writer, sheet_name="Outliers_Cotizacion", index=False)
        df_mon.to_excel(writer, sheet_name="Codigos_Moneda", index=False)

    print("=== 1. CODIGOS DE MONEDA EN COTIZACIONES 2026 ===")
    print(df_mon.to_string(index=False))
    print("\n=== 2. EMBUDO MENSUAL 2026 (REPUESTOS) ===")
    print(res_mes.to_string(index=False))
    print("\n=== 3. TOP 15 LINEAS DEL EMBUDO 2026 ===")
    print(res_lin.head(15).to_string(index=False))
    print(f"\nExcel generado: {OUT_EXCEL}")


if __name__ == "__main__":
    main()