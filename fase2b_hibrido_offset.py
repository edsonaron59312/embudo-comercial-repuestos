import sqlite3
import warnings
import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit, logit
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.model_selection import KFold

warnings.filterwarnings("ignore")

DB_PATH = "cache_embudo_spring.db"
RUCS_EXCLUIDOS = {"20293774308", "20548366942"}

MESES_FIT = [f"2026_{m:02d}" for m in range(1, 8)]
MESES_VAL = ["2026_08", "2026_09"]
MESES_HIST = MESES_FIT + MESES_VAL
MESES_TEST = ["2026_10", "2026_11"]

CAT_COLS = ["Linea_Producto", "Familia_Producto", "Marca", "Ubi_Asesor", "Zona_Asesor"]
CONTEXT_NUM_COLS = [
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
CONTEXT_FEATURES = CONTEXT_NUM_COLS + CAT_COLS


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

    pmin = pd.to_numeric(df["Precio_Minimo_USD"], errors="coerce")
    pmin = np.where((pmin.isna()) | (pmin <= 0), df["Precio_Base_USD"] * 0.90, pmin)
    df["Precio_Minimo_Clean"] = pmin

    df["ratio_lista"] = df["Precio_Cotizado_Unit_USD"] / df["Precio_Base_USD"]
    df["log_ratio_lista"] = np.log(df["ratio_lista"])
    df["margen_cot"] = (
        df["Precio_Cotizado_Unit_USD"] - df["Costo_Ref_Unit_USD"]
    ) / df["Precio_Cotizado_Unit_USD"]

    mask_out = df["ratio_lista"].between(0.50, 1.50) & df["margen_cot"].between(-0.50, 0.95)
    df = df.loc[mask_out].copy()

    df["log_costo_ref"] = np.log1p(df["Costo_Ref_Unit_USD"])
    df["margen_lista_base"] = (
        (df["Precio_Base_USD"] - df["Costo_Ref_Unit_USD"]) / df["Precio_Base_USD"]
    ).clip(-0.50, 0.95)
    df["log_cantidad"] = np.log1p(df["Cantidad_Cotizada"])
    df["monto_base_linea"] = df["Precio_Base_USD"] * df["Cantidad_Cotizada"]
    df["log_monto_base_linea"] = np.log1p(df["monto_base_linea"])

    cot_agg = df.groupby("Nro_Cotizacion").agg(
        n_items_cot=("Codigo_Repuesto", "count"),
        monto_total_cot=("monto_base_linea", "sum"),
    )
    df = df.join(cot_agg, on="Nro_Cotizacion")
    df["log_monto_total_cot"] = np.log1p(df["monto_total_cot"].clip(lower=0))
    df["peso_linea_cot"] = (df["monto_base_linea"] / df["monto_total_cot"].replace(0, np.nan)).fillna(1.0)

    fechas = pd.to_datetime(df["Fecha_Cotizacion"], errors="coerce")
    df["dia_semana"] = fechas.dt.dayofweek.fillna(2).astype(int)
    df["Hora_Cotizacion"] = pd.to_numeric(df["Hora_Cotizacion"], errors="coerce").fillna(12)

    for col in CAT_COLS:
        df[col] = df[col].fillna("SIN_DATO").astype(str).str.strip().replace("", "SIN_DATO")

    return df.reset_index(drop=True)


def aplicar_te_oof_hist(df_hist, df_test, col, out_col, smooth=20.0):
    prior = float(df_hist["y"].mean())
    kf = KFold(n_splits=5, shuffle=True, random_state=42)
    oof = np.full(len(df_hist), prior, dtype=float)

    for tr_idx, va_idx in kf.split(df_hist):
        tr_slice = df_hist.iloc[tr_idx]
        stats = tr_slice.groupby(col)["y"].agg(["count", "mean"])
        enc = (stats["count"] * stats["mean"] + smooth * prior) / (stats["count"] + smooth)
        oof[va_idx] = df_hist.iloc[va_idx][col].map(enc).fillna(prior).values

    df_hist[out_col] = oof
    stats_all = df_hist.groupby(col)["y"].agg(["count", "mean"])
    enc_all = (stats_all["count"] * stats_all["mean"] + smooth * prior) / (stats_all["count"] + smooth)
    df_test[out_col] = df_test[col].map(enc_all).fillna(prior).values


def agregar_features_contexto(df_hist, df_test):
    cli_cnt = df_hist.groupby("Cliente_RUC")["Nro_Cotizacion"].nunique()
    sku_cnt = df_hist.groupby("Codigo_Repuesto")["Nro_Cotizacion"].nunique()

    for d in (df_hist, df_test):
        d["log_cli_cots_hist"] = np.log1p(d["Cliente_RUC"].map(cli_cnt).fillna(0))
        d["log_sku_cots_hist"] = np.log1p(d["Codigo_Repuesto"].map(sku_cnt).fillna(0))

    aplicar_te_oof_hist(df_hist, df_test, "Cliente_RUC", "cli_te", smooth=15.0)
    aplicar_te_oof_hist(df_hist, df_test, "Codigo_Repuesto", "sku_te", smooth=20.0)
    aplicar_te_oof_hist(df_hist, df_test, "Cod_Asesor", "asesor_te", smooth=30.0)

    for col in CAT_COLS:
        cats = sorted(set(df_hist[col].unique()) | set(df_test[col].unique()))
        dtype_cat = pd.CategoricalDtype(categories=cats)
        df_hist[col] = df_hist[col].astype(dtype_cat)
        df_test[col] = df_test[col].astype(dtype_cat)

    return df_hist, df_test


def entrenar_etapa1_offset(df_hist, df_test):
    # 1) Determinar best_iteration con split temporal estricto (01..07 -> 08..09)
    mask_val = df_hist["periodo"].isin(MESES_VAL).values
    df_fit = df_hist.loc[~mask_val]
    df_val = df_hist.loc[mask_val]

    params = dict(
        objective="binary",
        learning_rate=0.03,
        num_leaves=31,
        min_child_samples=80,
        subsample=0.8,
        colsample_bytree=0.8,
        reg_alpha=1.0,
        reg_lambda=5.0,
        random_state=42,
        n_jobs=-1,
        verbose=-1,
    )

    m_es = lgb.LGBMClassifier(n_estimators=1000, **params)
    m_es.fit(
        df_fit[CONTEXT_FEATURES],
        df_fit["y"],
        eval_set=[(df_val[CONTEXT_FEATURES], df_val["y"])],
        eval_metric="binary_logloss",
        callbacks=[lgb.early_stopping(stopping_rounds=40, verbose=False)],
    )
    best_iter = max(int(m_es.best_iteration_), 40)

    # 2) Generar offset 100% fuera de muestra en Hist (5-fold OOF) para entrenar Etapa 2 sin sobreajuste
    kf = KFold(n_splits=5, shuffle=True, random_state=42)
    p_oof = np.zeros(len(df_hist), dtype=float)
    for fold, (tr_idx, va_idx) in enumerate(kf.split(df_hist)):
        mf = lgb.LGBMClassifier(n_estimators=best_iter, **{**params, "random_state": 42 + fold})
        mf.fit(df_hist.iloc[tr_idx][CONTEXT_FEATURES], df_hist.iloc[tr_idx]["y"])
        p_oof[va_idx] = mf.predict_proba(df_hist.iloc[va_idx][CONTEXT_FEATURES])[:, 1]

    # 3) Modelo final en todo 2026-01..09 para generar offset limpio en Test (2026-10..11)
    m_full = lgb.LGBMClassifier(n_estimators=best_iter, **params)
    m_full.fit(df_hist[CONTEXT_FEATURES], df_hist["y"])
    p_test_ctx = m_full.predict_proba(df_test[CONTEXT_FEATURES])[:, 1]

    eps = 1e-4
    df_hist["offset_ctx"] = logit(np.clip(p_oof, eps, 1.0 - eps))
    df_test["offset_ctx"] = logit(np.clip(p_test_ctx, eps, 1.0 - eps))

    print("\n=== ETAPA 1: MODELO DE CONTEXTO (LightGBM SIN VARIABLES DE PRECIO) ===")
    print(f"  Best iteration (early stop 08..09): {best_iter}")
    print(
        f"  Hist OOF (2026-01..09) n={len(df_hist):,} | AUC={roc_auc_score(df_hist['y'], p_oof):.4f} "
        f"| Brier={brier_score_loss(df_hist['y'], p_oof):.4f} | LogLoss={log_loss(df_hist['y'], p_oof):.4f}"
    )
    print(
        f"  Test     (2026-10..11) n={len(df_test):,} | AUC={roc_auc_score(df_test['y'], p_test_ctx):.4f} "
        f"| Brier={brier_score_loss(df_test['y'], p_test_ctx):.4f} | LogLoss={log_loss(df_test['y'], p_test_ctx):.4f}"
    )
    return df_hist, df_test


def ajustar_logit_con_offset(y, offset, x, l2_beta=0.5):
    def nll_and_grad(params):
        alpha, beta = params
        z = offset + alpha + beta * x
        # Estabilidad numerica: log(1 + exp(z)) = logaddexp(0, z)
        loss = np.sum(np.logaddexp(0.0, z) - y * z) + 0.5 * l2_beta * (beta ** 2)
        p = expit(z)
        diff = p - y
        g_alpha = np.sum(diff)
        g_beta = np.sum(diff * x) + l2_beta * beta
        return loss, np.array([g_alpha, g_beta])

    res = minimize(nll_and_grad, x0=np.array([0.0, -2.0]), jac=True, method="BFGS")
    alpha, beta = float(res.x[0]), float(res.x[1])

    # Matriz Hessiana exacta para Error Estandar y estadistico z de beta
    p = expit(offset + alpha + beta * x)
    w = p * (1.0 - p)
    h00 = float(np.sum(w))
    h01 = float(np.sum(w * x))
    h11 = float(np.sum(w * x * x) + l2_beta)
    det = h00 * h11 - h01 * h01
    if det > 1e-12:
        var_beta = h00 / det
        se_beta = float(np.sqrt(max(var_beta, 1e-12)))
    else:
        se_beta = float("nan")
    z_stat = beta / se_beta if np.isfinite(se_beta) and se_beta > 0 else 0.0
    return alpha, beta, se_beta, z_stat


def entrenar_etapa2_elasticidad(df_hist, df_test):
    # Ajuste global de respaldo
    a_glob, b_glob, se_glob, z_glob = ajustar_logit_con_offset(
        df_hist["y"].values,
        df_hist["offset_ctx"].values,
        df_hist["log_ratio_lista"].values,
        l2_beta=0.5,
    )
    print("\n=== ETAPA 2: CURVA CONTINUA DE ELASTICIDAD CONDICIONAL (LOGIT CON OFFSET) ===")
    print(f"  Global (2026-01..09): beta_logP={b_glob:+.3f} (SE={se_glob:.3f}, z={z_glob:+.2f})")

    params_linea = {}
    filas = []

    for linea, g in df_hist.groupby("Linea_Producto", observed=True):
        if len(g) < 600 or g["y"].nunique() < 2:
            continue
        std_x = float(g["log_ratio_lista"].std())
        if std_x < 0.005:
            continue

        alpha, beta, se, z_stat = ajustar_logit_con_offset(
            g["y"].values,
            g["offset_ctx"].values,
            g["log_ratio_lista"].values,
            l2_beta=0.5,
        )
        win_rate = float(g["y"].mean())
        mg_prom = float(g["margen_cot"].mean())
        elast = beta * (1.0 - win_rate)
        lerner = 1.0 + elast * mg_prom

        # Guardrail estadistico: solo optimizamos si beta < 0 y es significativo (z < -1.64, p < 0.05 unilateral)
        if beta >= 0:
            estado = "CONGELAR_ENDOG"
            opt_ok = False
        elif z_stat > -1.64:
            estado = "CONGELAR_NO_SIGNIF"
            opt_ok = False
        else:
            estado = "OPTIMIZABLE"
            opt_ok = True

        params_linea[str(linea)] = {
            "alpha": alpha,
            "beta": beta if opt_ok else 0.0,
            "beta_raw": beta,
            "opt_ok": opt_ok,
        }

        filas.append(
            {
                "Linea_Producto": str(linea)[:26],
                "N_Hist": len(g),
                "Win%": round(win_rate * 100, 1),
                "Mg%": round(mg_prom * 100, 1),
                "Beta_LogP": round(beta, 2),
                "SE": round(se, 2),
                "z_stat": round(z_stat, 2),
                "Elast": round(elast, 2),
                "Lerner": round(lerner, 2),
                "Estado_Opt": estado,
            }
        )

    tab = pd.DataFrame(filas).sort_values("Elast", ascending=False)
    print(tab.to_string(index=False))

    # Evaluar modelo hibrido completo en Test (2026-10..11)
    alphas_te = np.array([params_linea.get(str(l), {"alpha": a_glob})["alpha"] for l in df_test["Linea_Producto"]])
    betas_te = np.array([params_linea.get(str(l), {"beta": 0.0})["beta"] for l in df_test["Linea_Producto"]])
    opt_flags_te = np.array([params_linea.get(str(l), {"opt_ok": False})["opt_ok"] for l in df_test["Linea_Producto"]])

    p_test_hib = expit(df_test["offset_ctx"].values + alphas_te + betas_te * df_test["log_ratio_lista"].values)

    print("\n=== EVALUACION MODELO HIBRIDO EN TEST (2026-10..11) ===")
    print(
        f"  Test AUC={roc_auc_score(df_test['y'], p_test_hib):.4f} "
        f"| Brier={brier_score_loss(df_test['y'], p_test_hib):.4f} "
        f"| LogLoss={log_loss(df_test['y'], p_test_hib):.4f}"
    )
    print(
        f"  WinRate real: {df_test['y'].mean()*100:.2f}% "
        f"| Prob. promedio predicha: {p_test_hib.mean()*100:.2f}%"
    )

    return params_linea, alphas_te, betas_te, opt_flags_te, p_test_hib


def simular_en_soporte(df_test, alphas_te, betas_te, opt_flags_te, p_base):
    p_actual = df_test["Precio_Cotizado_Unit_USD"].values
    p_lista = df_test["Precio_Base_USD"].values
    p_min = df_test["Precio_Minimo_Clean"].values
    costo = df_test["Costo_Ref_Unit_USD"].values
    qty = df_test["Cantidad_Cotizada"].values
    offset = df_test["offset_ctx"].values

    mg_real = df_test["y"].values * (p_actual - costo) * qty
    mg_esp_act = p_base * (p_actual - costo) * qty

    # Guardrails estrictamente dentro del soporte comercial observado:
    # - Piso: maximo entre precio minimo de lista y costo * 1.08 (sin subir si ya estaba debajo)
    # - Techo: maximo +3% sobre lista (foco en gestion de descuentos, no extrapolacion irreal)
    # - Limite de cambio individual vs precio cotizado actual: [-10%, +10%]
    piso_abs = np.minimum(p_actual, np.maximum(p_min, costo * 1.08))
    techo_abs = np.maximum(p_actual, p_lista * 1.03)
    piso_abs = np.maximum(piso_abs, p_actual * 0.90)
    techo_abs = np.minimum(techo_abs, p_actual * 1.10)

    # Grilla fina de 41 puntos dentro de [-10%, +10%]
    mults = np.round(np.linspace(0.90, 1.10, 41), 3)

    best_mg = mg_esp_act.copy()
    best_p = p_actual.copy()
    best_prob = p_base.copy()

    for m in mults:
        p_cand = np.clip(p_actual * m, piso_abs, techo_abs)
        # Congelar lineas no optimizables en su precio actual
        p_cand = np.where(opt_flags_te, p_cand, p_actual)
        log_r_cand = np.log(p_cand / p_lista)
        prob_cand = expit(offset + alphas_te + betas_te * log_r_cand)
        mg_cand = prob_cand * (p_cand - costo) * qty

        mejora = opt_flags_te & (mg_cand > best_mg)
        best_mg[mejora] = mg_cand[mejora]
        best_p[mejora] = p_cand[mejora]
        best_prob[mejora] = prob_cand[mejora]

    sim = pd.DataFrame(
        {
            "Linea_Producto": df_test["Linea_Producto"].astype(str).values,
            "Codigo_Repuesto": df_test["Codigo_Repuesto"].values,
            "Descripcion_Repuesto": df_test["Descripcion_Repuesto"].fillna("").astype(str).values,
            "y_real": df_test["y"].values,
            "opt_ok": opt_flags_te,
            "p_lista": p_lista,
            "p_actual": p_actual,
            "p_opt": best_p,
            "delta_p_pct": (best_p / p_actual - 1.0) * 100.0,
            "prob_act": p_base,
            "prob_opt": best_prob,
            "mg_real_usd": mg_real,
            "mg_esp_act_usd": mg_esp_act,
            "mg_esp_opt_usd": best_mg,
            "upside_usd": best_mg - mg_esp_act,
        }
    )

    tot_real = sim["mg_real_usd"].sum()
    tot_act = sim["mg_esp_act_usd"].sum()
    tot_opt = sim["mg_esp_opt_usd"].sum()
    tot_up = tot_opt - tot_act
    brecha_cal_pct = (tot_act / tot_real - 1.0) * 100.0 if tot_real else 0.0

    print("\n=== ETAPA 3: SIMULACION EN SOPORTE REAL (TEST 2026-10 .. 2026-11) ===")
    print(f"  Margen bruto REAL observado (Oct-Nov)    : ${tot_real:,.2f}")
    print(f"  Margen bruto ESPERADO actual (hibrido)   : ${tot_act:,.2f} (brecha cal USD: {brecha_cal_pct:+.2f}%)")
    print(f"  Margen bruto ESPERADO optimo (en soporte): ${tot_opt:,.2f}")
    print(
        f"  UPSIDE CONSERVADOR (2 meses)             : +${tot_up:,.2f} "
        f"(+{tot_up / tot_act * 100:.2f}% sobre margen esperado actual)"
    )

    # Diagnostico de calibracion en dolares por tramo de ticket
    sim["tramo_ticket"] = pd.cut(
        sim["p_actual"] * qty,
        bins=[0, 50, 200, 1000, 5000, np.inf],
        labels=["0-50", "50-200", "200-1k", "1k-5k", ">5k"],
    )
    cal_t = (
        sim.groupby("tramo_ticket", observed=True)
        .agg(
            Lineas=("y_real", "count"),
            WinReal=("y_real", lambda s: round(s.mean() * 100, 1)),
            WinPred=("prob_act", lambda s: round(s.mean() * 100, 1)),
            MgReal_USD=("mg_real_usd", lambda s: int(round(s.sum()))),
            MgPred_USD=("mg_esp_act_usd", lambda s: int(round(s.sum()))),
        )
        .reset_index()
    )
    print("\n=== AUDITORIA DE CALIBRACION EN DOLARES POR TRAMO DE TICKET ===")
    print(cal_t.to_string(index=False))

    res_l = (
        sim.groupby("Linea_Producto")
        .agg(
            Lineas=("y_real", "count"),
            Opt=("opt_ok", "first"),
            WinAct=("prob_act", lambda s: round(s.mean() * 100, 1)),
            WinOpt=("prob_opt", lambda s: round(s.mean() * 100, 1)),
            DeltaP_Pct=("delta_p_pct", lambda s: round(s.mean(), 2)),
            MgAct_USD=("mg_esp_act_usd", lambda s: int(round(s.sum()))),
            MgOpt_USD=("mg_esp_opt_usd", lambda s: int(round(s.sum()))),
            Upside_USD=("upside_usd", lambda s: int(round(s.sum()))),
        )
        .reset_index()
    )
    res_l = res_l[res_l["Lineas"] >= 200].copy()
    res_l["Upside_Pct"] = (res_l["Upside_USD"] / res_l["MgAct_USD"].replace(0, np.nan) * 100.0).round(2)
    res_l["Linea_Producto"] = res_l["Linea_Producto"].str.slice(0, 26)
    res_l = res_l.sort_values("Upside_USD", ascending=False)

    print("\n=== IMPACTO CONSERVADOR POR LINEA DE PRODUCTO (EN SOPORTE) ===")
    print(res_l.to_string(index=False))

    # Exportar SKUs candidatos a piloto (solo lineas estadisticamente optimizables y >= 5 cotizaciones)
    sim_opt = sim[sim["opt_ok"]].copy()
    sku_rec = (
        sim_opt.groupby(["Codigo_Repuesto", "Descripcion_Repuesto", "Linea_Producto"])
        .agg(
            Cotizaciones_Test=("y_real", "count"),
            WinRate_Real_Pct=("y_real", lambda s: round(s.mean() * 100, 1)),
            Precio_Lista=("p_lista", lambda s: round(s.mean(), 2)),
            Precio_Cot_Actual=("p_actual", lambda s: round(s.mean(), 2)),
            Precio_Sugerido=("p_opt", lambda s: round(s.mean(), 2)),
            Delta_Precio_Pct=("delta_p_pct", lambda s: round(s.mean(), 2)),
            Upside_USD=("upside_usd", lambda s: round(s.sum(), 2)),
        )
        .reset_index()
    )
    sku_rec = sku_rec[sku_rec["Cotizaciones_Test"] >= 5].sort_values("Upside_USD", ascending=False)
    out_csv = "fase2b_recomendaciones_sku.csv"
    sku_rec.to_csv(out_csv, index=False, encoding="utf-8-sig")

    print(f"\n=== TOP 15 SKUs CANDIDATOS A PILOTO CONTROLADO (exportado a {out_csv}) ===")
    cols_show = [
        "Codigo_Repuesto",
        "Linea_Producto",
        "Cotizaciones_Test",
        "Precio_Lista",
        "Precio_Cot_Actual",
        "Precio_Sugerido",
        "Delta_Precio_Pct",
        "Upside_USD",
    ]
    top15 = sku_rec[cols_show].head(15).copy()
    top15["Linea_Producto"] = top15["Linea_Producto"].str.slice(0, 22)
    print(top15.to_string(index=False))


def main():
    print("Cargando cotizaciones 2026 (Hist: 01..09 | Test: 10..11)...")
    df_hist = limpiar_y_features_base(cargar_cotizaciones(MESES_HIST))
    df_test = limpiar_y_features_base(cargar_cotizaciones(MESES_TEST))
    print(f"Filas limpias -> Hist: {len(df_hist):,} | Test: {len(df_test):,}")

    df_hist, df_test = agregar_features_contexto(df_hist, df_test)
    df_hist, df_test = entrenar_etapa1_offset(df_hist, df_test)
    _, alphas_te, betas_te, opt_flags_te, p_test_hib = entrenar_etapa2_elasticidad(df_hist, df_test)
    simular_en_soporte(df_test, alphas_te, betas_te, opt_flags_te, p_test_hib)


if __name__ == "__main__":
    main()
