import openpyxl
import pandas as pd
import numpy as np

EXCEL_FILE = "Auditoria_Precios_Foton_Shacman.xlsx"
OUT_REPORT = "Resumen_Outliers_Pricing.xlsx"


def scan_formula_errors(filepath):
    wb_v = openpyxl.load_workbook(filepath, data_only=True)
    errors = []
    for name in wb_v.sheetnames:
        ws = wb_v[name]
        err_counts = {}
        none_formulas = 0
        for row in ws.iter_rows(values_only=True):
            for val in row:
                if isinstance(val, str) and val.startswith("#"):
                    err_counts[val] = err_counts.get(val, 0) + 1
        errors.append({"Hoja": name, "Errores_Formula": str(err_counts) if err_counts else "0"})
    return pd.DataFrame(errors)


def main():
    print("1. Escaneando errores de formula en todas las pestanas...")
    df_err = scan_formula_errors(EXCEL_FILE)
    print(df_err.to_string(index=False))

    # Leer pestanas con valores (asegurate de haber abierto y guardado el Excel al menos una vez)
    df_mat = pd.read_excel(EXCEL_FILE, sheet_name="Matriz_SuperFamilias")
    df_det = pd.read_excel(EXCEL_FILE, sheet_name="Detalle_Codigos_Familia")
    df_anom = pd.read_excel(EXCEL_FILE, sheet_name="Auditoria_BajoCosto_SinCosto")
    df_base = pd.read_excel(EXCEL_FILE, sheet_name="Hoja1")

    # Si el archivo no fue guardado tras abrirlo en Excel, las columnas con formula pueden venir como NaN.
    # Recalculamos en pandas para garantizar el escaneo de outliers incluso sin abrir Excel.
    df_mat["Diff_Calc"] = np.where(
        df_mat["PV_Base_LH"].notna() & df_mat["PV_Base_RH"].notna(),
        (df_mat["PV_Base_LH"] - df_mat["PV_Base_RH"]).abs(),
        0.0
    )
    df_mat["Ratio_Espejo"] = np.where(
        (df_mat["PV_Base_LH"].notna()) & (df_mat["PV_Base_RH"].notna()) & (df_mat[["PV_Base_LH", "PV_Base_RH"]].min(axis=1) > 0),
        df_mat[["PV_Base_LH", "PV_Base_RH"]].max(axis=1) / df_mat[["PV_Base_LH", "PV_Base_RH"]].min(axis=1),
        1.0
    )

    # Outlier 1: Top 25 Asimetrias Espejo (por ratio >= 1.5x o diferencia >= $50)
    out_espejos = df_mat[
        (df_mat["Diff_Calc"] > 0.01) & ((df_mat["Ratio_Espejo"] >= 1.5) | (df_mat["Diff_Calc"] >= 50))
    ].sort_values(["Marca", "Diff_Calc"], ascending=[True, False])[
        ["Grupo_ID", "Marca", "Confianza_Match", "Descripcion_Ref", "Valor_Stock_PV",
         "Cod_Base_LH_Unico", "PV_Base_LH", "Cod_Base_RH", "PV_Base_RH", "Diff_Calc", "Ratio_Espejo"]
    ]

    # Outlier 2: Riesgo de margen negativo si aplicamos tope NA (+35%)
    mat_base_max = df_mat[["Grupo_ID", "PV_Base_LH", "PV_Base_RH"]].copy()
    mat_base_max["PV_Base_Max"] = mat_base_max[["PV_Base_LH", "PV_Base_RH"]].max(axis=1)
    det_na = df_det[df_det["Sufijo"].isin(["NA", "NAC"])].merge(
        mat_base_max[["Grupo_ID", "PV_Base_Max"]], on="Grupo_ID", how="left"
    )
    det_na["Tope_NA_35"] = (det_na["PV_Base_Max"] * 1.35).round(2)
    out_na_riesgo_costo = det_na[
        det_na["Costo_Promedio"].notna()
        & det_na["Tope_NA_35"].notna()
        & (det_na["PV_Actual"] > det_na["Tope_NA_35"])
        & (det_na["Tope_NA_35"] < det_na["Costo_Promedio"])
    ].copy()
    out_na_riesgo_costo["Perdida_Si_Baja_Tope"] = (
        (out_na_riesgo_costo["Tope_NA_35"] - out_na_riesgo_costo["Costo_Promedio"]) * out_na_riesgo_costo["StockActual"]
    )
    out_na_riesgo_costo = out_na_riesgo_costo.sort_values("Perdida_Si_Baja_Tope")[
        ["Grupo_ID", "Marca", "Item", "Desciprcion", "StockActual", "Costo_Promedio",
         "PV_Actual", "PV_Base_Max", "Tope_NA_35", "Perdida_Si_Baja_Tope"]
    ]

    # Outlier 3: Top Perdidas Bajo Costo (foco Shacman y Foton)
    bajo_costo = df_anom[df_anom["Tipo_Anomalia"] == "BAJO COSTO (MG < 0)"].copy()
    bajo_costo["Perdida_Stock_Calc"] = bajo_costo["StockActual"] * (bajo_costo["PV_Actual"] - bajo_costo["Costo_Promedio"])
    out_bajo_costo = bajo_costo.sort_values("Perdida_Stock_Calc")[
        ["Marca", "Item", "Sufijo", "Desciprcion", "Nlinea", "StockActual",
         "Costo_Promedio", "PV_Actual", "Perdida_Stock_Calc"]
    ]

    # Outlier 4: Margenes Extremos en Hoja1 (> 92% con PV >= $10, o entre 0% y 10% con alto valor en stock)
    df_base["Val_Stock_PV"] = df_base["StockActual"] * df_base["Valor venta"]
    valid_cost = df_base[df_base["Costo_Promedio"].notna() & (df_base["Costo_Promedio"] > 0)].copy()
    valid_cost["MG_Calc"] = (valid_cost["Valor venta"] - valid_cost["Costo_Promedio"]) / valid_cost["Valor venta"]

    out_mg_alto = valid_cost[(valid_cost["MG_Calc"] >= 0.92) & (valid_cost["Valor venta"] >= 10)].sort_values(
        "Val_Stock_PV", ascending=False
    )[["Item", "Desciprcion", "Nlinea", "StockActual", "Costo_Promedio", "Valor venta", "MG_Calc", "Val_Stock_PV"]].head(100)

    out_mg_bajo = valid_cost[(valid_cost["MG_Calc"] >= 0) & (valid_cost["MG_Calc"] <= 0.12)].sort_values(
        "Val_Stock_PV", ascending=False
    )[["Item", "Desciprcion", "Nlinea", "StockActual", "Costo_Promedio", "Valor venta", "MG_Calc", "Val_Stock_PV"]].head(100)

    # Exportar reporte de outliers a Excel
    with pd.ExcelWriter(OUT_REPORT, engine="openpyxl") as writer:
        df_err.to_excel(writer, sheet_name="Validacion_Formulas", index=False)
        out_bajo_costo.to_excel(writer, sheet_name="Out_BajoCosto", index=False)
        out_espejos.to_excel(writer, sheet_name="Out_Espejos_Extremos", index=False)
        out_na_riesgo_costo.to_excel(writer, sheet_name="Out_NA_Riesgo_Tope", index=False)
        out_mg_bajo.to_excel(writer, sheet_name="Out_Margen_0_a_12", index=False)
        out_mg_alto.to_excel(writer, sheet_name="Out_Margen_Sobre_92", index=False)

    print("\n=== RESUMEN DE OUTLIERS DETECTADOS ===")
    print(f" - Espejos extremos (>=1.5x o >=$50): {len(out_espejos)} familias")
    print(f" - SKUs NA donde el tope +35% perforaria el costo: {len(out_na_riesgo_costo)} SKUs")
    print(f" - SKUs Bajo Costo: {len(out_bajo_costo)} SKUs | Exposicion total: ${out_bajo_costo['Perdida_Stock_Calc'].sum():,.2f}")
    print(f" - Top 5 Bajo Costo:")
    print(out_bajo_costo.head(5)[["Marca", "Item", "StockActual", "Costo_Promedio", "PV_Actual", "Perdida_Stock_Calc"]].to_string(index=False))
    print(f"\nArchivo exportado: {OUT_REPORT}")


if __name__ == "__main__":
    main()