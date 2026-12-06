import numpy as np
import pandas as pd

EXCEL_IN = "auditoria_precios_multicompania.xlsx"
SOLO_CON_STOCK = False  # Cambiar a True si deseas cargar solo SKUs con Stock_Total_Grupo > 0

EMPRESAS = {
    "00000100": ("GLOBAL BUS E.I.R.L.", "masivo_homologacion_GLOBAL_BUS.xlsx"),
    "00000400": ("TRACUSA E.I.R.L.", "masivo_homologacion_TRACUSA.xlsx"),
}


def generar_masivos():
    xls = pd.ExcelFile(EXCEL_IN)
    df_neg = pd.read_excel(xls, "Criticos_Margen_Negativo")
    df_desf = pd.read_excel(xls, "Desfasados_vs_TractoUSA")

    df = pd.concat([df_neg, df_desf], ignore_index=True)
    df["Cod_Compania"] = df["Cod_Compania"].astype(str).str.strip().str.zfill(8)
    df["Codigo"] = df["Codigo"].astype(str).str.strip()
    df = df.drop_duplicates(subset=["Cod_Compania", "Codigo"], keep="first")

    num_cols = [
        "Stock_Total_Grupo",
        "Costo_Kardex_USD",
        "Precio_Min_Empresa",
        "Precio_Max_Empresa",
        "Precio_Min_TractoUSA",
        "Precio_Max_TractoUSA",
    ]
    for col in num_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0).astype(float)

    # Regla estricta: solo precios sanos de Tracto Camiones USA (00000000)
    mask_sano_usa = (
        (df["Precio_Max_TractoUSA"] > 0)
        & (df["Precio_Min_TractoUSA"] > 0)
        & (df["Precio_Min_TractoUSA"] <= df["Precio_Max_TractoUSA"])
        & (
            (df["Costo_Kardex_USD"] <= 0)
            | (
                (df["Precio_Min_TractoUSA"] > df["Costo_Kardex_USD"])
                & (df["Precio_Max_TractoUSA"] > df["Costo_Kardex_USD"])
            )
        )
    )

    # Solo subir precios cuando la empresa secundaria esta por debajo de Tracto USA
    mask_necesita_ajuste = (
        (df["Precio_Max_Empresa"] < df["Precio_Max_TractoUSA"])
        | (df["Precio_Min_Empresa"] < df["Precio_Min_TractoUSA"])
    )

    for cod_emp, (nom_emp, out_xlsx) in EMPRESAS.items():
        sub = df[df["Cod_Compania"] == cod_emp].copy()
        if SOLO_CON_STOCK:
            sub = sub[sub["Stock_Total_Grupo"] > 0].copy()

        ok_mask = mask_sano_usa.loc[sub.index] & mask_necesita_ajuste.loc[sub.index]
        df_ok = sub[ok_mask].copy()
        df_exc = sub[~mask_sano_usa.loc[sub.index]].copy()

        df_ok["Nuevo_PrecioVenta"] = np.round(df_ok["Precio_Min_TractoUSA"], 2)
        df_ok["Nuevo_PrecioBase"] = np.round(df_ok["Precio_Max_TractoUSA"], 2)
        df_ok["Nuevo_Margen_Min_Pct"] = np.where(
            df_ok["Nuevo_PrecioVenta"] > 0,
            np.round((df_ok["Nuevo_PrecioVenta"] - df_ok["Costo_Kardex_USD"]) / df_ok["Nuevo_PrecioVenta"] * 100.0, 2),
            np.nan,
        )
        df_ok["Prioridad"] = np.where(
            (df_ok["Costo_Kardex_USD"] > 0)
            & (
                (df_ok["Precio_Min_Empresa"] <= df_ok["Costo_Kardex_USD"])
                | (df_ok["Precio_Max_Empresa"] <= df_ok["Costo_Kardex_USD"])
            ),
            "1_CRITICO_NEGATIVO",
            "2_DESFASADO_VS_USA",
        )
        df_ok = df_ok.sort_values(["Prioridad", "Stock_Total_Grupo"], ascending=[True, False])

        # Hoja 1: Estructura limpia para carga masiva en Spring ERP
        df_carga = pd.DataFrame({
            "Compania": df_ok["Cod_Compania"],
            "Componente": df_ok["Codigo"],
            "PrecioVenta": df_ok["Nuevo_PrecioVenta"],
            "PrecioBase": df_ok["Nuevo_PrecioBase"],
        })

        # Hoja 2: Trazabilidad antes vs despues
        cols_aud = [
            "Prioridad", "Cod_Compania", "Codigo", "Nombre_Repuesto", "Linea",
            "Stock_Total_Grupo", "Costo_Kardex_USD",
            "Precio_Min_Empresa", "Precio_Max_Empresa", "Margen_Min_Pct",
            "Nuevo_PrecioVenta", "Nuevo_PrecioBase", "Nuevo_Margen_Min_Pct",
            "Fecha_Modif_Empresa", "Fecha_Modif_TractoUSA",
        ]
        df_aud = df_ok[cols_aud]

        # Hoja 3: Excluidos por no estar sanos en Tracto USA
        df_exc["Motivo_Exclusion"] = np.where(
            df_exc["Precio_Min_TractoUSA"] <= 0,
            "TractoUSA sin PrecioVenta",
            np.where(
                df_exc["Precio_Min_TractoUSA"] > df_exc["Precio_Max_TractoUSA"],
                "TractoUSA con PrecioVenta > PrecioBase",
                "TractoUSA debajo o igual al Costo Kardex",
            ),
        )
        cols_exc = [
            "Cod_Compania", "Codigo", "Nombre_Repuesto", "Linea",
            "Stock_Total_Grupo", "Costo_Kardex_USD",
            "Precio_Min_Empresa", "Precio_Max_Empresa",
            "Precio_Min_TractoUSA", "Precio_Max_TractoUSA",
            "Motivo_Exclusion",
        ]
        df_exc = df_exc[cols_exc].sort_values("Stock_Total_Grupo", ascending=False)

        with pd.ExcelWriter(out_xlsx, engine="openpyxl") as writer:
            df_carga.to_excel(writer, sheet_name="Carga_Masiva", index=False)
            df_aud.to_excel(writer, sheet_name="Auditoria_Antes_Despues", index=False)
            df_exc.to_excel(writer, sheet_name="Excluidos_Revisar", index=False)

        print(f"[OK] {nom_emp} ({cod_emp}) -> {out_xlsx}")
        print(f"     Listos para masivo: {len(df_carga)} | Excluidos (TractoUSA no sano): {len(df_exc)}")


if __name__ == "__main__":
    generar_masivos()
