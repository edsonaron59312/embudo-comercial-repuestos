import warnings
import numpy as np
import pandas as pd
import pyodbc

warnings.filterwarnings("ignore", category=UserWarning)

SERVER = "172.16.70.51,1433"
DATABASE = "Spring"
UID = "uvis"
PWD = "S@$pTr$qL*"


def conectar_spring():
    drivers = [d for d in pyodbc.drivers() if "SQL Server" in d]
    drv = drivers[-1] if drivers else "SQL Server"
    conn_str = (
        f"DRIVER={{{drv}}};SERVER={SERVER};DATABASE={DATABASE};"
        f"UID={UID};PWD={PWD};TrustServerCertificate=yes;Connection Timeout=20;"
    )
    return pyodbc.connect(conn_str)


def detectar_columna_compania(con):
    cols = pd.read_sql_query(
        """
        SELECT COLUMN_NAME
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE TABLE_NAME = 'IN_ComponenteCompany'
        """,
        con,
    )["COLUMN_NAME"].tolist()

    for cand in ("CompaniaSocio", "CompanyOwner", "companyowner", "Compania", "Company"):
        for c in cols:
            if c.lower() == cand.lower():
                return c, cols
    raise RuntimeError(f"No se encontro columna de compania en IN_ComponenteCompany. Columnas: {cols}")


def obtener_mapa_companias(con):
    for tbl, col_cod, col_nom in [
        ("CompanyOwner", "companyowner", "description"),
        ("CompaniaMast", "CompaniaCodigo", "DescripcionCorta"),
        ("CompaniaMast", "CompaniaCodigo", "DescripcionLarga"),
    ]:
        try:
            df_c = pd.read_sql_query(
                f"SELECT LTRIM(RTRIM({col_cod})) AS Cod, LTRIM(RTRIM({col_nom})) AS Nombre FROM {tbl} WITH (NOLOCK)",
                con,
            )
            if not df_c.empty:
                return dict(zip(df_c["Cod"], df_c["Nombre"]))
        except Exception:
            continue
    return {}


def ejecutar_auditoria():
    with conectar_spring() as con:
        col_comp, _ = detectar_columna_compania(con)
        mapa_comp = obtener_mapa_companias(con)
        print(f"[INFO] Columna de compania detectada en IN_ComponenteCompany: {col_comp}")

        sql_resumen = f"""
        SELECT
            LTRIM(RTRIM(CAST({col_comp} AS VARCHAR(30)))) AS Cod_Compania,
            COUNT(*) AS Total_Filas,
            SUM(CASE WHEN ISNULL(PrecioBase, 0) > 0 OR ISNULL(PrecioVenta, 0) > 0 THEN 1 ELSE 0 END) AS SKUs_Con_Precio,
            SUM(CASE WHEN UltimaFechaModif >= '2026-01-01' THEN 1 ELSE 0 END) AS Modificados_2026,
            MAX(UltimaFechaModif) AS Ultima_Actualizacion
        FROM IN_ComponenteCompany WITH (NOLOCK)
        GROUP BY LTRIM(RTRIM(CAST({col_comp} AS VARCHAR(30))))
        ORDER BY Modificados_2026 DESC, Total_Filas DESC
        """
        df_res = pd.read_sql_query(sql_resumen, con)
        df_res["Nombre_Compania"] = df_res["Cod_Compania"].map(lambda x: mapa_comp.get(x, mapa_comp.get(x[:6], "SIN_NOMBRE")))
        print("\n=== 1. RESUMEN DE PRECIOS POR COMPANIA EN SPRING ERP ===")
        print(df_res[["Cod_Compania", "Nombre_Compania", "Total_Filas", "SKUs_Con_Precio", "Modificados_2026", "Ultima_Actualizacion"]].to_string(index=False))

        comp_principal = str(df_res.iloc[0]["Cod_Compania"])
        nom_principal = str(df_res.iloc[0]["Nombre_Compania"])
        print(f"\n[INFO] Compania referencia tomada como principal: {comp_principal} ({nom_principal})")

        sql_cruce = f"""
        WITH KardexVivo AS (
            SELECT
                LTRIM(RTRIM(Item)) AS Item,
                SUM(ISNULL(Cantidad, 0)) AS Stock_Actual,
                SUM(CASE WHEN ISNULL(Cantidad, 0) > 0 THEN ISNULL(Cantidad, 0) * ISNULL(PrecioUnitarioDolares, 0) ELSE 0 END)
                / NULLIF(SUM(CASE WHEN ISNULL(Cantidad, 0) > 0 THEN ISNULL(Cantidad, 0) ELSE 0 END), 0) AS Costo_Ponderado_USD,
                MAX(CASE WHEN ISNULL(PrecioUnitarioDolares, 0) > 0 THEN PrecioUnitarioDolares END) AS Ultimo_Costo_Kardex_USD
            FROM WH_Kardex WITH (NOLOCK)
            GROUP BY LTRIM(RTRIM(Item))
        ),
        PreciosPrincipal AS (
            SELECT
                LTRIM(RTRIM(Componente)) AS Item,
                CAST(ISNULL(PrecioVenta, 0) AS DECIMAL(18, 2)) AS Precio_Min_Principal,
                CAST(ISNULL(PrecioBase, 0) AS DECIMAL(18, 2)) AS Precio_Max_Principal,
                LTRIM(RTRIM(ISNULL(UltimoUsuario, ''))) AS Usuario_Principal,
                UltimaFechaModif AS Fecha_Modif_Principal
            FROM IN_ComponenteCompany WITH (NOLOCK)
            WHERE LTRIM(RTRIM(CAST({col_comp} AS VARCHAR(30)))) = ?
        )
        SELECT
            LTRIM(RTRIM(CAST(CC.{col_comp} AS VARCHAR(30)))) AS Cod_Compania,
            LTRIM(RTRIM(CC.Componente)) AS Codigo,
            LTRIM(RTRIM(ISNULL(IM.DescripcionLocal, ''))) AS Nombre_Repuesto,
            LTRIM(RTRIM(ISNULL(CL.DescripcionLocal, 'SIN LINEA'))) AS Linea,
            CAST(ISNULL(K.Stock_Actual, 0) AS DECIMAL(18, 2)) AS Stock_Total_Grupo,
            CAST(
                COALESCE(
                    NULLIF(K.Costo_Ponderado_USD, 0),
                    NULLIF(K.Ultimo_Costo_Kardex_USD, 0),
                    NULLIF(IM.PrecioUnitarioDolares, 0),
                    0
                ) AS DECIMAL(18, 4)
            ) AS Costo_Kardex_USD,
            CAST(ISNULL(CC.PrecioVenta, 0) AS DECIMAL(18, 2)) AS Precio_Min_Empresa,
            CAST(ISNULL(CC.PrecioBase, 0) AS DECIMAL(18, 2)) AS Precio_Max_Empresa,
            ISNULL(PP.Precio_Min_Principal, 0) AS Precio_Min_TractoUSA,
            ISNULL(PP.Precio_Max_Principal, 0) AS Precio_Max_TractoUSA,
            LTRIM(RTRIM(ISNULL(CC.UltimoUsuario, ''))) AS Usuario_Modif_Empresa,
            CC.UltimaFechaModif AS Fecha_Modif_Empresa,
            ISNULL(PP.Usuario_Principal, '') AS Usuario_Modif_TractoUSA,
            PP.Fecha_Modif_Principal AS Fecha_Modif_TractoUSA
        FROM IN_ComponenteCompany CC WITH (NOLOCK)
        INNER JOIN WH_ItemMast IM WITH (NOLOCK)
            ON LTRIM(RTRIM(IM.Item)) = LTRIM(RTRIM(CC.Componente))
        LEFT JOIN WH_ClaseLinea CL WITH (NOLOCK)
            ON IM.Linea = CL.Linea
        LEFT JOIN KardexVivo K
            ON K.Item = LTRIM(RTRIM(CC.Componente))
        LEFT JOIN PreciosPrincipal PP
            ON PP.Item = LTRIM(RTRIM(CC.Componente))
        WHERE IM.Estado = 'A'
          AND ISNULL(IM.Linea, '') NOT IN ('03','09','10','05','08','13','11','12','14','18')
          AND LTRIM(RTRIM(CAST(CC.{col_comp} AS VARCHAR(30)))) <> ?
          AND (ISNULL(CC.PrecioBase, 0) > 0 OR ISNULL(CC.PrecioVenta, 0) > 0)
        """
        df = pd.read_sql_query(sql_cruce, con, params=(comp_principal, comp_principal))

    if df.empty:
        print("\n[AVISO] No se encontraron precios en companias secundarias.")
        return

    num_cols = (
        "Stock_Total_Grupo",
        "Costo_Kardex_USD",
        "Precio_Min_Empresa",
        "Precio_Max_Empresa",
        "Precio_Min_TractoUSA",
        "Precio_Max_TractoUSA",
    )
    for col_n in num_cols:
        df[col_n] = pd.to_numeric(df[col_n], errors="coerce").fillna(0.0).astype(float)

    df["Nombre_Compania"] = df["Cod_Compania"].map(lambda x: mapa_comp.get(x, mapa_comp.get(x[:6], x)))
    df["Margen_Min_Pct"] = np.where(
        df["Precio_Min_Empresa"] > 0,
        np.round((df["Precio_Min_Empresa"] - df["Costo_Kardex_USD"]) / df["Precio_Min_Empresa"] * 100.0, 2),
        np.nan,
    )
    df["Margen_Max_Pct"] = np.where(
        df["Precio_Max_Empresa"] > 0,
        np.round((df["Precio_Max_Empresa"] - df["Costo_Kardex_USD"]) / df["Precio_Max_Empresa"] * 100.0, 2),
        np.nan,
    )
    df["Brecha_vs_TractoUSA_USD"] = np.round(df["Precio_Max_TractoUSA"] - df["Precio_Max_Empresa"], 2)
    df["Brecha_vs_TractoUSA_Pct"] = np.where(
        df["Precio_Max_TractoUSA"] > 0,
        np.round((df["Precio_Max_TractoUSA"] - df["Precio_Max_Empresa"]) / df["Precio_Max_TractoUSA"] * 100.0, 2),
        np.nan,
    )

    df_neg = df[
        (df["Costo_Kardex_USD"] > 0)
        & ((df["Precio_Min_Empresa"] <= df["Costo_Kardex_USD"]) | (df["Precio_Max_Empresa"] <= df["Costo_Kardex_USD"]))
    ].sort_values(["Stock_Total_Grupo", "Margen_Min_Pct"], ascending=[False, True])

    df_desf = df[
        (df["Precio_Max_TractoUSA"] > 0)
        & (df["Brecha_vs_TractoUSA_Pct"] >= 5.0)
    ].sort_values(["Stock_Total_Grupo", "Brecha_vs_TractoUSA_USD"], ascending=[False, False])

    print("\n=== 2. CONTEO DE PROBLEMAS POR COMPANIA SECUNDARIA ===")
    res_prob = df.groupby(["Cod_Compania", "Nombre_Compania"], as_index=False).agg(
        SKUs_Con_Precio=("Codigo", "count"),
        SKUs_Margen_Negativo_Min=("Margen_Min_Pct", lambda s: int((s <= 0).sum())),
        SKUs_Margen_Negativo_Max=("Margen_Max_Pct", lambda s: int((s <= 0).sum())),
        SKUs_Desfasados_Mas_5Pct=("Brecha_vs_TractoUSA_Pct", lambda s: int((s >= 5).sum())),
    )
    print(res_prob.to_string(index=False))

    print(f"\n=== 3. TOP 15 SKUs CON MARGEN NEGATIVO Y STOCK ({len(df_neg)} totales) ===")
    cols_show = [
        "Nombre_Compania", "Codigo", "Stock_Total_Grupo", "Costo_Kardex_USD",
        "Precio_Min_Empresa", "Precio_Max_Empresa", "Precio_Max_TractoUSA", "Margen_Min_Pct", "Fecha_Modif_Empresa",
    ]
    print(df_neg[cols_show].head(15).to_string(index=False))

    out_xlsx = "auditoria_precios_multicompania.xlsx"
    with pd.ExcelWriter(out_xlsx, engine="openpyxl") as writer:
        df_res.to_excel(writer, sheet_name="Resumen_Empresas", index=False)
        res_prob.to_excel(writer, sheet_name="Resumen_Problemas", index=False)
        df_neg.to_excel(writer, sheet_name="Criticos_Margen_Negativo", index=False)
        df_desf.to_excel(writer, sheet_name="Desfasados_vs_TractoUSA", index=False)

    print(f"\n[OK] Reporte exportado: {out_xlsx}")


if __name__ == "__main__":
    ejecutar_auditoria()
