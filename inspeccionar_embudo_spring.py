import os
import urllib.parse
import pandas as pd
import pyodbc
from sqlalchemy import create_engine, text

SERVER = "172.16.70.51,1433"
DATABASE = "Spring"
USERNAME = "uvis"
PASSWORD = os.getenv("SPRING_DB_PWD", "")
OUT_FILE = "Inspeccion_Embudo_Spring.xlsx"

TABLAS_EMBUDO = [
    "CM_PedidoCotizacion",
    "CM_Pedido",
    "CM_PedidoDetalle",
    "CM_PedidoComprobante",
    "CM_PedidoSituacion",
]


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
        raise RuntimeError("No se encontro ningun driver ODBC de SQL Server.")
    return drivers[0]


def crear_engine():
    if not PASSWORD:
        raise ValueError("Define $env:SPRING_DB_PWD antes de ejecutar.")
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


def main():
    engine = crear_engine()
    lista_sql = ",".join(f"'{t}'" for t in TABLAS_EMBUDO)

    q_cols = text(f"""
        SELECT
            c.TABLE_NAME AS Tabla,
            c.ORDINAL_POSITION AS Orden,
            c.COLUMN_NAME AS Columna,
            c.DATA_TYPE AS Tipo_Dato,
            CASE WHEN kcu.COLUMN_NAME IS NOT NULL THEN 'PK' ELSE '' END AS Es_PK
        FROM INFORMATION_SCHEMA.COLUMNS c
        LEFT JOIN INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
            ON c.TABLE_SCHEMA = tc.TABLE_SCHEMA
            AND c.TABLE_NAME = tc.TABLE_NAME
            AND tc.CONSTRAINT_TYPE = 'PRIMARY KEY'
        LEFT JOIN INFORMATION_SCHEMA.KEY_COLUMN_USAGE kcu
            ON tc.CONSTRAINT_NAME = kcu.CONSTRAINT_NAME
            AND c.TABLE_NAME = kcu.TABLE_NAME
            AND c.COLUMN_NAME = kcu.COLUMN_NAME
        WHERE c.TABLE_NAME IN ({lista_sql})
        ORDER BY c.TABLE_NAME, c.ORDINAL_POSITION;
    """)

    with engine.connect() as conn:
        df_cols = pd.read_sql(q_cols, conn)

        print("=== 1. ESTRUCTURA Y RANGO DE FECHAS POR TABLA ===")
        resumen_fechas = []
        muestras = {}

        for tbl in TABLAS_EMBUDO:
            sub = df_cols[df_cols["Tabla"] == tbl]
            pks = sub.loc[sub["Es_PK"] == "PK", "Columna"].tolist()
            cols = sub["Columna"].tolist()
            date_cols = sub.loc[
                sub["Tipo_Dato"].isin(["datetime", "datetime2", "smalldatetime", "date"]),
                "Columna"
            ].tolist()

            print(f"\n[{tbl}] ({len(cols)} columnas)")
            print(f"  PKs      : {pks}")
            print(f"  Columnas : {cols}")

            # Verificar vigencia (fecha minima y maxima) usando la primera columna de fecha
            fecha_col = next((c for c in date_cols if "emision" in c.lower() or "doc" in c.lower() or "fecha" in c.lower()), None)
            if fecha_col:
                q_rng = text(f"""
                    SELECT
                        MIN([{fecha_col}]) AS Fecha_Min,
                        MAX([{fecha_col}]) AS Fecha_Max,
                        SUM(CASE WHEN [{fecha_col}] >= '2026-01-01' THEN 1 ELSE 0 END) AS Filas_2026
                    FROM [dbo].[{tbl}] WITH(NOLOCK)
                """)
                rng = pd.read_sql(q_rng, conn).iloc[0]
                print(f"  Vigencia ({fecha_col}): Min={rng['Fecha_Min']} | Max={rng['Fecha_Max']} | Filas_2026={rng['Filas_2026']}")
                resumen_fechas.append({
                    "Tabla": tbl,
                    "Col_Fecha": fecha_col,
                    "Fecha_Min": rng["Fecha_Min"],
                    "Fecha_Max": rng["Fecha_Max"],
                    "Filas_2026": rng["Filas_2026"],
                })
                q_top = text(f"SELECT TOP 5 * FROM [dbo].[{tbl}] WITH(NOLOCK) ORDER BY [{fecha_col}] DESC")
            else:
                q_top = text(f"SELECT TOP 5 * FROM [dbo].[{tbl}] WITH(NOLOCK)")

            muestras[tbl] = pd.read_sql(q_top, conn)

        # 2. Analizar columnas de Tipo, Estado y Situacion en CM_Pedido (para ver como distingue Cotizacion vs Pedido)
        print("\n=== 2. DISTRIBUCION DE TIPOS Y ESTADOS EN CM_Pedido ===")
        ped_cols = df_cols.loc[df_cols["Tabla"] == "CM_Pedido", "Columna"].tolist()
        cat_cols = [
            c for c in ped_cols
            if any(k in c.lower() for k in ["tipo", "estado", "situacion", "flag", "clase"])
            and "fecha" not in c.lower()
            and "monto" not in c.lower()
        ][:8]

        dist_frames = []
        for col in cat_cols:
            q_dist = text(f"""
                SELECT TOP 15
                    '{col}' AS Columna,
                    CAST([{col}] AS VARCHAR(100)) AS Valor,
                    COUNT(*) AS Registros
                FROM [dbo].[CM_Pedido] WITH(NOLOCK)
                GROUP BY [{col}]
                ORDER BY Registros DESC
            """)
            df_d = pd.read_sql(q_dist, conn)
            dist_frames.append(df_d)
            print(f"\n  CM_Pedido.{col}:")
            print(df_d[["Valor", "Registros"]].to_string(index=False))

        # 3. Mostrar muestra de enlace en CM_PedidoComprobante y CM_PedidoCotizacion
        print("\n=== 3. MUESTRA TOP 3 DE CM_PedidoComprobante (PUENTE A FACTURACION) ===")
        print(muestras["CM_PedidoComprobante"].head(3).to_string(index=False))

        print("\n=== 4. MUESTRA TOP 3 DE CM_PedidoCotizacion ===")
        print(muestras["CM_PedidoCotizacion"].head(3).to_string(index=False))

    with pd.ExcelWriter(OUT_FILE, engine="openpyxl") as writer:
        df_cols.to_excel(writer, sheet_name="Columnas_y_PKs", index=False)
        if resumen_fechas:
            pd.DataFrame(resumen_fechas).to_excel(writer, sheet_name="Vigencia_Fechas", index=False)
        if dist_frames:
            pd.concat(dist_frames, ignore_index=True).to_excel(writer, sheet_name="Estados_CM_Pedido", index=False)
        for tbl, df_m in muestras.items():
            df_m.to_excel(writer, sheet_name=f"M_{tbl}"[:31], index=False)

    print(f"\nExcel detallado guardado en: {OUT_FILE}")


if __name__ == "__main__":
    main()