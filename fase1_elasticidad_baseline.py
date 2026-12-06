import sqlite3
import warnings
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

warnings.filterwarnings("ignore")

DB_PATH = "cache_embudo_spring.db"
RUCS_EXCLUIDOS = {"20293774308", "20548366942"}
MESES_TRAIN = [f"2026_{m:02d}" for m in range(1, 10)]
MESES_TEST = ["2026_10", "2026_11"]


def cargar_cotizaciones(meses):
    cols = [
        "Nro_Cotizacion",
        "Fecha_Cotizacion",
        "Hora_Cotizacion",
        "Estado_Cotizacion",
        "Cod_Asesor",
        "Zona_Asesor",
        "Ubi_Asesor",
        "Cliente_RUC",
        "Codigo_Repuesto",
        "Marca",
        "Linea_Producto",
        "Familia_Producto",
        "Cantidad_Cotizada",
        "Precio_Base_USD",
        "Precio_Minimo_USD",
        "Precio_Cotizado_Unit_USD",
        "Monto_Cotizado_Neto_USD",
        "Costo_Ref_Unit_USD",
        "Tiene_Pedido",
        "Tiene_Factura",
        "Es_Asesor_Repuestos",
    ]
    col_sql = ", ".join(f'"{c}"' for c in cols)
    frames = []
    with sqlite3.connect(DB_PATH, timeout=60) as con:
        for mes in meses:
            tabla = f"cotizaciones_{mes}"
            df_m = pd.read_sql_query(f'SELECT {col_sql} FROM "{tabla}"', con)
            df_m["periodo"] = mes
            frames.append(df_m)
    return pd.concat(frames, ignore_index=True)


def limpiar_y_crear_features(df_raw):
    n_ini = len(df_raw)
    df = df_raw.copy()

    df["Cliente_RUC"] = df["Cliente_RUC"].fillna("").astype(str).str.strip()
    df["Estado_Cotizacion"] = df["Estado_Cotizacion"].fillna("").astype(str).str.upper().str.strip()
    df["Es_Asesor_Repuestos"] = df["Es_Asesor_Repuestos"].fillna("").astype(str).str.upper().str.strip()

    mask = (
        (df["Es_Asesor_Repuestos"] == "SI")
        & (~df["Cliente_RUC"].isin(RUCS_EXCLUIDOS))
        & (df["Estado_Cotizacion"] != "AN")
        & (df["Precio_Cotizado_Unit_USD"] > 0)
        & (df["Precio_Base_USD"] > 0)
        & (df["Costo_Ref_Unit_USD"] > 0)
        & (df["Cantidad_Cotizada"] > 0)
    )
    df = df.loc[mask].copy()

    # Variable objetivo: 1 si genero pedido o factura, 0 si murio en cotizacion
    df["y"] = (
        (df["Tiene_Pedido"].fillna("").astype(str).str.upper() == "SI")
        | (df["Tiene_Factura"].fillna("").astype(str).str.upper() == "SI")
    ).astype(int)

    # Variables de precio y margen
    df["ratio_lista"] = df["Precio_Cotizado_Unit_USD"] / df["Precio_Base_USD"]
    df["descuento_pct"] = 1.0 - df["ratio_lista"]
    df["margen_cot"] = (
        df["Precio_Cotizado_Unit_USD"] - df["Costo_Ref_Unit_USD"]
    ) / df["Precio_Cotizado_Unit_USD"]
    df["log_markup"] = np.log(df["Precio_Cotizado_Unit_USD"] / df["Costo_Ref_Unit_USD"])

    # Recorte de outliers extremos de digitacion
    mask_out = (
        df["ratio_lista"].between(0.50, 1.50)
        & df["margen_cot"].between(-0.50, 0.95)
    )
    df = df.loc[mask_out].copy()

    # Controles operativos
    df["log_cantidad"] = np.log1p(df["Cantidad_Cotizada"])
    df["log_monto_linea"] = np.log1p(df["Monto_Cotizado_Neto_USD"].clip(lower=0))
    df["Hora_Cotizacion"] = pd.to_numeric(df["Hora_Cotizacion"], errors="coerce").fillna(12)
    for col in ("Linea_Producto", "Familia_Producto", "Zona_Asesor", "Ubi_Asesor", "Marca"):
        df[col] = df[col].fillna("SIN_DATO").astype(str).str.strip().replace("", "SIN_DATO")

    print(f"Filas brutas: {n_ini:,} | Filas limpias modelables: {len(df):,} ({len(df)/n_ini*100:.1f}%)")
    return df


def agregar_features_sin_fuga(df_train, df_test):
    # Mediana historica de precio por SKU y actividad del cliente calculadas SOLO en train
    sku_med = df_train.groupby("Codigo_Repuesto")["Precio_Cotizado_Unit_USD"].median()
    cli_cnt = df_train.groupby("Cliente_RUC")["Nro_Cotizacion"].nunique()

    for d in (df_train, df_test):
        med_sku = d["Codigo_Repuesto"].map(sku_med).fillna(d["Precio_Base_USD"])
        d["ratio_vs_sku_hist"] = (d["Precio_Cotizado_Unit_USD"] / med_sku).clip(0.50, 1.50)
        d["log_cli_cots_hist"] = np.log1p(d["Cliente_RUC"].map(cli_cnt).fillna(0))
    return df_train, df_test


def evaluar_modelo_global(df_train, df_test):
    num_cols = [
        "ratio_lista",
        "log_markup",
        "ratio_vs_sku_hist",
        "log_cantidad",
        "log_monto_linea",
        "log_cli_cots_hist",
    ]
    cat_cols = ["Linea_Producto", "Ubi_Asesor"]

    pre = ColumnTransformer(
        transformers=[
            ("num", StandardScaler(), num_cols),
            ("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=50), cat_cols),
        ]
    )
    pipe = Pipeline(
        steps=[
            ("pre", pre),
            ("clf", LogisticRegression(C=1.0, max_iter=500)),
        ]
    )
    pipe.fit(df_train[num_cols + cat_cols], df_train["y"])

    p_tr = pipe.predict_proba(df_train[num_cols + cat_cols])[:, 1]
    p_te = pipe.predict_proba(df_test[num_cols + cat_cols])[:, 1]

    print("\n=== 1. MODELO GLOBAL BASELINE (Regresion Logistica L2) ===")
    print(f"  Train (2026-01..09): n={len(df_train):,} | WinRate={df_train['y'].mean()*100:.2f}% | AUC={roc_auc_score(df_train['y'], p_tr):.4f} | Brier={brier_score_loss(df_train['y'], p_tr):.4f}")
    print(f"  Test  (2026-10..11): n={len(df_test):,}  | WinRate={df_test['y'].mean()*100:.2f}% | AUC={roc_auc_score(df_test['y'], p_te):.4f} | Brier={brier_score_loss(df_test['y'], p_te):.4f}")

    # Coeficientes estandarizados de variables numericas
    coefs = pipe.named_steps["clf"].coef_[0][: len(num_cols)]
    print("\n  Coeficientes estandarizados (signo negativo = mayor precio reduce conversion):")
    for name, c in zip(num_cols, coefs):
        print(f"    {name:<20}: {c:+.4f}")


def analizar_elasticidad_por_linea(df_train, df_test):
    num_cols = ["ratio_lista", "log_cantidad", "log_monto_linea", "log_cli_cots_hist"]
    cat_cols = ["Ubi_Asesor"]

    resultados = []
    for linea, g_tr in df_train.groupby("Linea_Producto"):
        if len(g_tr) < 800 or g_tr["y"].nunique() < 2:
            continue
        g_te = df_test[df_test["Linea_Producto"] == linea]
        if len(g_te) < 100 or g_te["y"].nunique() < 2:
            continue

        std_precio = g_tr["ratio_lista"].std()
        if std_precio < 0.005:
            continue

        # Ajustar sin escalar ratio_lista para interpretar beta directo sobre +1% de precio
        pre = ColumnTransformer(
            transformers=[
                ("precio", "passthrough", ["ratio_lista"]),
                ("ctrl", StandardScaler(), ["log_cantidad", "log_monto_linea", "log_cli_cots_hist"]),
                ("cat", OneHotEncoder(handle_unknown="ignore"), cat_cols),
            ]
        )
        pipe = Pipeline(
            steps=[
                ("pre", pre),
                ("clf", LogisticRegression(C=2.0, max_iter=500)),
            ]
        )
        pipe.fit(g_tr[num_cols + cat_cols], g_tr["y"])

        beta_ratio = float(pipe.named_steps["clf"].coef_[0][0])
        win_rate = float(g_tr["y"].mean())
        ratio_prom = float(g_tr["ratio_lista"].mean())
        # Elasticidad puntual en la media: % cambio en prob. cierre ante +1% en precio
        elasticidad = beta_ratio * (1.0 - win_rate) * ratio_prom
        p_te = pipe.predict_proba(g_te[num_cols + cat_cols])[:, 1]
        auc_te = roc_auc_score(g_te["y"], p_te)

        if beta_ratio >= 0:
            diag = "REVISAR_ENDOGENEIDAD"
        elif elasticidad > -0.8:
            diag = "INELASTICA (SUBIR_MG)"
        elif elasticidad > -1.8:
            diag = "MODERADA (OPTIMIZAR)"
        else:
            diag = "ELASTICA (CUIDAR_CONV)"

        resultados.append(
            {
                "Linea_Producto": linea[:28],
                "N_Train": len(g_tr),
                "WinRate%": round(win_rate * 100, 1),
                "MgProm%": round(g_tr["margen_cot"].mean() * 100, 1),
                "DescProm%": round(g_tr["descuento_pct"].mean() * 100, 1),
                "StdPrecio": round(std_precio, 3),
                "Elasticidad": round(elasticidad, 2),
                "AUC_Test": round(auc_te, 3),
                "Diagnostico": diag,
            }
        )

    res_df = pd.DataFrame(resultados).sort_values("Elasticidad", ascending=False)
    print("\n=== 2. ELASTICIDAD DE CONVERSION POR LINEA DE PRODUCTO (ORDENADA DE MENOR A MAYOR SENSIBILIDAD) ===")
    print(res_df.to_string(index=False))


def main():
    print("Cargando cotizaciones 2026-01 .. 2026-11 desde SQLite...")
    df_tr_raw = cargar_cotizaciones(MESES_TRAIN)
    df_te_raw = cargar_cotizaciones(MESES_TEST)

    print("\nLimpieza Train:")
    df_tr = limpiar_y_crear_features(df_tr_raw)
    print("Limpieza Test:")
    df_te = limpiar_y_crear_features(df_te_raw)

    df_tr, df_te = agregar_features_sin_fuga(df_tr, df_te)
    evaluar_modelo_global(df_tr, df_te)
    analizar_elasticidad_por_linea(df_tr, df_te)


if __name__ == "__main__":
    main()
