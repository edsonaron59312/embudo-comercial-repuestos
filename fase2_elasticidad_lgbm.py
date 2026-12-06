import sqlite3
import warnings
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.model_selection import KFold

warnings.filterwarnings("ignore")

DB_PATH = "cache_embudo_spring.db"
RUCS_EXCLUIDOS = {"20293774308", "20548366942"}

MESES_FIT = [f"2026_{m:02d}" for m in range(1, 8)]   # 2026-01 .. 2026-07
MESES_VAL = ["2026_08", "2026_09"]                   # 2026-08 .. 2026-09 (early stop + calibracion)
MESES_TEST = ["2026_10", "2026_11"]                  # 2026-10 .. 2026-11 (evaluacion + simulador)

CAT_COLS = ["Linea_Producto", "Familia_Producto", "Marca", "Ubi_Asesor", "Zona_Asesor"]
PRICE_COLS = ["ratio_lista", "ratio_vs_sku_hist", "brecha_piso"]
STATIC_NUM_COLS = [
    "log_costo_ref",
    "margen_lista_base",
    "log_cantidad",
    "log_monto_base_linea",
    "n_items_cot",
    "log_monto_total_cot",
    "peso_linea_cot",
    "Hora_Cotizacion",
    "dia_semana",
    "log_cli_cots_hist",
    "log_sku_cots_hist",
    "cli_te",
    "sku_te",
    "asesor_te",
]
FEATURE_COLS = PRICE_COLS + STATIC_NUM_COLS + CAT_COLS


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
        "Descripcion_Repuesto",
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
            df_m = pd.read_sql_query(f'SELECT {col_sql} FROM "cotizaciones_{mes}"', con)
            df_m["periodo"] = mes
            frames.append(df_m)
    return pd.concat(frames, ignore_index=True)


def limpiar_y_features_base(df_raw):
    df = df_raw.copy()
    df["Cliente_RUC"] = df["Cliente_RUC"].fillna("").astype(str).str.strip()
    df["Codigo_Repuesto"] = df["Codigo_Repuesto"].fillna("").astype(str).str.strip()
    df["Cod_Asesor"] = df["Cod_Asesor"].fillna("").astype(str).str.strip()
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

    df["y"] = (
        (df["Tiene_Pedido"].fillna("").astype(str).str.upper() == "SI")
        | (df["Tiene_Factura"].fillna("").astype(str).str.upper() == "SI")
    ).astype(int)

    # Normalizar precio minimo si viene nulo o invalido
    pmin = pd.to_numeric(df["Precio_Minimo_USD"], errors="coerce")
    pmin = np.where((pmin.isna()) | (pmin <= 0), df["Precio_Base_USD"] * 0.90, pmin)
    df["Precio_Minimo_Clean"] = pmin

    # Variables de precio y margen
    df["ratio_lista"] = df["Precio_Cotizado_Unit_USD"] / df["Precio_Base_USD"]
    df["margen_cot"] = (
        df["Precio_Cotizado_Unit_USD"] - df["Costo_Ref_Unit_USD"]
    ) / df["Precio_Cotizado_Unit_USD"]
    df["brecha_piso"] = (
        (df["Precio_Cotizado_Unit_USD"] - df["Precio_Minimo_Clean"]) / df["Precio_Base_USD"]
    ).clip(-0.50, 0.50)

    mask_out = df["ratio_lista"].between(0.50, 1.50) & df["margen_cot"].between(-0.50, 0.95)
    df = df.loc[mask_out].copy()

    # Controles estaticos (independientes de la decision puntual de descuento)
    df["log_costo_ref"] = np.log1p(df["Costo_Ref_Unit_USD"])
    df["margen_lista_base"] = (
        (df["Precio_Base_USD"] - df["Costo_Ref_Unit_USD"]) / df["Precio_Base_USD"]
    ).clip(-0.50, 0.95)
    df["log_cantidad"] = np.log1p(df["Cantidad_Cotizada"])
    df["monto_base_linea"] = df["Precio_Base_USD"] * df["Cantidad_Cotizada"]
    df["log_monto_base_linea"] = np.log1p(df["monto_base_linea"])

    # Contexto a nivel documento (Nro_Cotizacion)
    cot_agg = df.groupby("Nro_Cotizacion").agg(
        n_items_cot=("Codigo_Repuesto", "count"),
        monto_total_cot=("monto_base_linea", "sum"),
    )
    df = df.join(cot_agg, on="Nro_Cotizacion")
    df["log_monto_total_cot"] = np.log1p(df["monto_total_cot"].clip(lower=0))
    df["peso_linea_cot"] = (df["monto_base_linea"] / df["monto_total_cot"].replace(0, np.nan)).fillna(1.0)

    # Temporales
    fechas = pd.to_datetime(df["Fecha_Cotizacion"], errors="coerce")
    df["dia_semana"] = fechas.dt.dayofweek.fillna(2).astype(int)
    df["Hora_Cotizacion"] = pd.to_numeric(df["Hora_Cotizacion"], errors="coerce").fillna(12)

    for col in CAT_COLS:
        df[col] = df[col].fillna("SIN_DATO").astype(str).str.strip().replace("", "SIN_DATO")

    return df.reset_index(drop=True)


def aplicar_target_encoding_oof(df_fit, df_val, df_test, col, out_col, smooth=20.0):
    prior = float(df_fit["y"].mean())
    kf = KFold(n_splits=5, shuffle=True, random_state=42)
    oof = np.full(len(df_fit), prior, dtype=float)

    for tr_idx, va_idx in kf.split(df_fit):
        tr_slice = df_fit.iloc[tr_idx]
        stats = tr_slice.groupby(col)["y"].agg(["count", "mean"])
        enc = (stats["count"] * stats["mean"] + smooth * prior) / (stats["count"] + smooth)
        oof[va_idx] = df_fit.iloc[va_idx][col].map(enc).fillna(prior).values

    df_fit[out_col] = oof

    # Para validacion usar fit; para test usar fit + val (historia completa previa a octubre)
    stats_fit = df_fit.groupby(col)["y"].agg(["count", "mean"])
    enc_fit = (stats_fit["count"] * stats_fit["mean"] + smooth * prior) / (stats_fit["count"] + smooth)
    df_val[out_col] = df_val[col].map(enc_fit).fillna(prior).values

    df_hist = pd.concat([df_fit[[col, "y"]], df_val[[col, "y"]]], ignore_index=True)
    prior_hist = float(df_hist["y"].mean())
    stats_hist = df_hist.groupby(col)["y"].agg(["count", "mean"])
    enc_hist = (stats_hist["count"] * stats_hist["mean"] + smooth * prior_hist) / (stats_hist["count"] + smooth)
    df_test[out_col] = df_test[col].map(enc_hist).fillna(prior_hist).values


def agregar_features_historicas(df_fit, df_val, df_test):
    # Mediana historica de precio por SKU y volumenes (sin fuga temporal)
    sku_med_fit = df_fit.groupby("Codigo_Repuesto")["Precio_Cotizado_Unit_USD"].median()
    cli_cnt_fit = df_fit.groupby("Cliente_RUC")["Nro_Cotizacion"].nunique()
    sku_cnt_fit = df_fit.groupby("Codigo_Repuesto")["Nro_Cotizacion"].nunique()

    df_hist = pd.concat([df_fit, df_val], ignore_index=True)
    sku_med_hist = df_hist.groupby("Codigo_Repuesto")["Precio_Cotizado_Unit_USD"].median()
    cli_cnt_hist = df_hist.groupby("Cliente_RUC")["Nro_Cotizacion"].nunique()
    sku_cnt_hist = df_hist.groupby("Codigo_Repuesto")["Nro_Cotizacion"].nunique()

    for d, smed, ccnt, scnt in (
        (df_fit, sku_med_fit, cli_cnt_fit, sku_cnt_fit),
        (df_val, sku_med_fit, cli_cnt_fit, sku_cnt_fit),
        (df_test, sku_med_hist, cli_cnt_hist, sku_cnt_hist),
    ):
        d["sku_med_hist"] = d["Codigo_Repuesto"].map(smed).fillna(d["Precio_Base_USD"])
        d["ratio_vs_sku_hist"] = (d["Precio_Cotizado_Unit_USD"] / d["sku_med_hist"]).clip(0.50, 1.50)
        d["log_cli_cots_hist"] = np.log1p(d["Cliente_RUC"].map(ccnt).fillna(0))
        d["log_sku_cots_hist"] = np.log1p(d["Codigo_Repuesto"].map(scnt).fillna(0))

    aplicar_target_encoding_oof(df_fit, df_val, df_test, "Cliente_RUC", "cli_te", smooth=15.0)
    aplicar_target_encoding_oof(df_fit, df_val, df_test, "Codigo_Repuesto", "sku_te", smooth=20.0)
    aplicar_target_encoding_oof(df_fit, df_val, df_test, "Cod_Asesor", "asesor_te", smooth=30.0)

    # Alinear categorias consistentes para LightGBM
    for col in CAT_COLS:
        cats = sorted(set(df_fit[col].unique()) | set(df_val[col].unique()) | set(df_test[col].unique()))
        dtype_cat = pd.CategoricalDtype(categories=cats)
        df_fit[col] = df_fit[col].astype(dtype_cat)
        df_val[col] = df_val[col].astype(dtype_cat)
        df_test[col] = df_test[col].astype(dtype_cat)

    return df_fit, df_val, df_test


def entrenar_lgbm_monotonico(df_fit, df_val, df_test):
    # Restriccion -1 en las 3 variables de precio: subir precio nunca aumenta prob. de cierre
    monotone = [-1 if c in PRICE_COLS else 0 for c in FEATURE_COLS]

    model = lgb.LGBMClassifier(
        objective="binary",
        n_estimators=1200,
        learning_rate=0.03,
        num_leaves=31,
        min_child_samples=80,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_alpha=1.0,
        reg_lambda=5.0,
        monotone_constraints=monotone,
        random_state=42,
        n_jobs=-1,
        verbose=-1,
    )

    model.fit(
        df_fit[FEATURE_COLS],
        df_fit["y"],
        eval_set=[(df_val[FEATURE_COLS], df_val["y"])],
        eval_metric="binary_logloss",
        callbacks=[lgb.early_stopping(stopping_rounds=50, verbose=False)],
    )

    p_val_raw = model.predict_proba(df_val[FEATURE_COLS])[:, 1]
    p_test_raw = model.predict_proba(df_test[FEATURE_COLS])[:, 1]

    # Calibracion isotonica entrenada en 2026-08..09 (preserva monotonicidad)
    iso = IsotonicRegression(y_min=0.01, y_max=0.99, out_of_bounds="clip")
    iso.fit(p_val_raw, df_val["y"].values)

    p_val_cal = iso.transform(p_val_raw)
    p_test_cal = iso.transform(p_test_raw)

    print("\n=== 1. EVALUACION LIGHTGBM MONOTONICO + CALIBRACION ISOTONICA ===")
    print(f"  Best iteration: {model.best_iteration_}")
    print(
        f"  Val  (2026-08..09) n={len(df_val):,}  | AUC={roc_auc_score(df_val['y'], p_val_cal):.4f} "
        f"| Brier={brier_score_loss(df_val['y'], p_val_cal):.4f} | LogLoss={log_loss(df_val['y'], p_val_cal):.4f}"
    )
    print(
        f"  Test (2026-10..11) n={len(df_test):,} | AUC={roc_auc_score(df_test['y'], p_test_cal):.4f} "
        f"| Brier={brier_score_loss(df_test['y'], p_test_cal):.4f} | LogLoss={log_loss(df_test['y'], p_test_cal):.4f}"
    )
    print(
        f"  Calibracion Test -> WinRate real: {df_test['y'].mean()*100:.2f}% "
        f"| Prob. promedio predicha: {p_test_cal.mean()*100:.2f}%"
    )

    # Top importancias por ganancia
    imp = pd.DataFrame(
        {"feature": FEATURE_COLS, "gain": model.booster_.feature_importance(importance_type="gain")}
    ).sort_values("gain", ascending=False)
    imp["gain_pct"] = imp["gain"] / imp["gain"].sum() * 100.0
    print("\n  Top 10 variables por ganancia (gain %):")
    for _, r in imp.head(10).iterrows():
        print(f"    {r['feature']:<22}: {r['gain_pct']:5.1f}%")

    return model, iso, p_test_cal


def simular_optimizacion_test(df_test, model, iso, p_base_cal):
    n = len(df_test)
    # Grilla de variacion sobre precio cotizado: -10% a +12% en pasos de 1%
    mults = np.round(np.linspace(0.90, 1.12, 23), 2)

    p_actual = df_test["Precio_Cotizado_Unit_USD"].values
    p_lista = df_test["Precio_Base_USD"].values
    p_min_clean = df_test["Precio_Minimo_Clean"].values
    costo = df_test["Costo_Ref_Unit_USD"].values
    qty = df_test["Cantidad_Cotizada"].values
    sku_med = df_test["sku_med_hist"].values

    # Guardrails comerciales:
    # - Piso: maximo entre precio minimo de lista y costo * 1.08 (margen >= 7.4%), nunca mayor al actual si ya se cotizo abajo
    piso_abs = np.minimum(p_actual, np.maximum(p_min_clean, costo * 1.08))
    # - Techo: maximo +15% sobre precio de lista (y nunca menor que el precio actual)
    techo_abs = np.maximum(p_actual, p_lista * 1.15)

    mg_actual_esp = p_base_cal * (p_actual - costo) * qty
    mg_actual_real = df_test["y"].values * (p_actual - costo) * qty

    best_mg_esp = mg_actual_esp.copy()
    best_precio = p_actual.copy()
    best_prob = p_base_cal.copy()

    X_sim = df_test[FEATURE_COLS].copy()

    for m in mults:
        p_cand = np.clip(p_actual * m, piso_abs, techo_abs)
        X_sim["ratio_lista"] = np.clip(p_cand / p_lista, 0.50, 1.50)
        X_sim["ratio_vs_sku_hist"] = np.clip(p_cand / sku_med, 0.50, 1.50)
        X_sim["brecha_piso"] = np.clip((p_cand - p_min_clean) / p_lista, -0.50, 0.50)

        prob_cand = iso.transform(model.predict_proba(X_sim)[:, 1])
        mg_cand = prob_cand * (p_cand - costo) * qty

        mejora = mg_cand > best_mg_esp
        best_mg_esp[mejora] = mg_cand[mejora]
        best_precio[mejora] = p_cand[mejora]
        best_prob[mejora] = prob_cand[mejora]

    sim = pd.DataFrame(
        {
            "Linea_Producto": df_test["Linea_Producto"].astype(str).values,
            "Codigo_Repuesto": df_test["Codigo_Repuesto"].values,
            "Descripcion_Repuesto": df_test["Descripcion_Repuesto"].fillna("").astype(str).values,
            "y_real": df_test["y"].values,
            "p_actual": p_actual,
            "p_opt": best_precio,
            "delta_precio_pct": (best_precio / p_actual - 1.0) * 100.0,
            "prob_actual": p_base_cal,
            "prob_opt": best_prob,
            "mg_real_usd": mg_actual_real,
            "mg_esp_actual_usd": mg_actual_esp,
            "mg_esp_opt_usd": best_mg_esp,
            "delta_mg_usd": best_mg_esp - mg_actual_esp,
        }
    )

    tot_real = sim["mg_real_usd"].sum()
    tot_esp_act = sim["mg_esp_actual_usd"].sum()
    tot_esp_opt = sim["mg_esp_opt_usd"].sum()
    tot_delta = tot_esp_opt - tot_esp_act

    print("\n=== 2. SIMULACION DE MARGEN ESPERADO EN TEST (2026-10 .. 2026-11) ===")
    print(f"  Margen bruto REAL observado (Oct-Nov)    : ${tot_real:,.2f}")
    print(f"  Margen bruto ESPERADO actual (calibrado) : ${tot_esp_act:,.2f}")
    print(f"  Margen bruto ESPERADO optimo (modelo)    : ${tot_esp_opt:,.2f}")
    print(
        f"  UPSIDE ESTIMADO (2 meses)                : +${tot_delta:,.2f} "
        f"(+{tot_delta / tot_esp_act * 100:.2f}% sobre margen actual)"
    )
    print(
        f"  Cambio promedio de precio                : {sim['delta_precio_pct'].mean():+.2f}% "
        f"| WinRate esp: {sim['prob_actual'].mean()*100:.2f}% -> {sim['prob_opt'].mean()*100:.2f}%"
    )

    res_linea = (
        sim.groupby("Linea_Producto")
        .agg(
            Lineas=("y_real", "count"),
            WinAct=("prob_actual", "mean"),
            WinOpt=("prob_opt", "mean"),
            DeltaP_Pct=("delta_precio_pct", "mean"),
            MgAct_USD=("mg_esp_actual_usd", "sum"),
            MgOpt_USD=("mg_esp_opt_usd", "sum"),
            Upside_USD=("delta_mg_usd", "sum"),
        )
        .reset_index()
    )
    res_linea = res_linea[res_linea["Lineas"] >= 200].copy()
    res_linea["Upside_Pct"] = res_linea["Upside_USD"] / res_linea["MgAct_USD"].replace(0, np.nan) * 100.0
    res_linea["WinAct"] = (res_linea["WinAct"] * 100).round(1)
    res_linea["WinOpt"] = (res_linea["WinOpt"] * 100).round(1)
    res_linea["DeltaP_Pct"] = res_linea["DeltaP_Pct"].round(2)
    res_linea["MgAct_USD"] = res_linea["MgAct_USD"].round(0).astype(int)
    res_linea["MgOpt_USD"] = res_linea["MgOpt_USD"].round(0).astype(int)
    res_linea["Upside_USD"] = res_linea["Upside_USD"].round(0).astype(int)
    res_linea["Upside_Pct"] = res_linea["Upside_Pct"].round(2)
    res_linea["Linea_Producto"] = res_linea["Linea_Producto"].str.slice(0, 26)
    res_linea = res_linea.sort_values("Upside_USD", ascending=False)

    print("\n=== 3. IMPACTO SIMULADO POR LINEA DE PRODUCTO (TEST OCT-NOV) ===")
    print(res_linea.to_string(index=False))

    # Exportar recomendaciones agregadas por SKU (minimo 5 cotizaciones en test)
    sku_rec = (
        sim.groupby(["Codigo_Repuesto", "Descripcion_Repuesto", "Linea_Producto"])
        .agg(
            Cotizaciones_Test=("y_real", "count"),
            WinRate_Real_Pct=("y_real", lambda s: round(s.mean() * 100, 1)),
            Precio_Prom_Actual=("p_actual", lambda s: round(s.mean(), 2)),
            Precio_Prom_Opt=("p_opt", lambda s: round(s.mean(), 2)),
            Delta_Precio_Pct=("delta_precio_pct", lambda s: round(s.mean(), 2)),
            Mg_Esp_Actual_USD=("mg_esp_actual_usd", lambda s: round(s.sum(), 2)),
            Mg_Esp_Opt_USD=("mg_esp_opt_usd", lambda s: round(s.sum(), 2)),
            Upside_USD=("delta_mg_usd", lambda s: round(s.sum(), 2)),
        )
        .reset_index()
    )
    sku_rec = sku_rec[sku_rec["Cotizaciones_Test"] >= 5].sort_values("Upside_USD", ascending=False)
    out_csv = "fase2_recomendaciones_sku.csv"
    sku_rec.to_csv(out_csv, index=False, encoding="utf-8-sig")

    print(f"\n=== 4. TOP 15 SKUs CON MAYOR OPORTUNIDAD DE MARGEN (exportado a {out_csv}) ===")
    cols_show = [
        "Codigo_Repuesto",
        "Linea_Producto",
        "Cotizaciones_Test",
        "Precio_Prom_Actual",
        "Precio_Prom_Opt",
        "Delta_Precio_Pct",
        "Upside_USD",
    ]
    top15 = sku_rec[cols_show].head(15).copy()
    top15["Linea_Producto"] = top15["Linea_Producto"].str.slice(0, 22)
    print(top15.to_string(index=False))


def main():
    print("Cargando bloques temporales desde SQLite (Fit: 01..07 | Val: 08..09 | Test: 10..11)...")
    df_fit = limpiar_y_features_base(cargar_cotizaciones(MESES_FIT))
    df_val = limpiar_y_features_base(cargar_cotizaciones(MESES_VAL))
    df_test = limpiar_y_features_base(cargar_cotizaciones(MESES_TEST))

    print(f"Filas limpias -> Fit: {len(df_fit):,} | Val: {len(df_val):,} | Test: {len(df_test):,}")
    df_fit, df_val, df_test = agregar_features_historicas(df_fit, df_val, df_test)

    model, iso, p_test_cal = entrenar_lgbm_monotonico(df_fit, df_val, df_test)
    simular_optimizacion_test(df_test, model, iso, p_test_cal)


if __name__ == "__main__":
    main()
