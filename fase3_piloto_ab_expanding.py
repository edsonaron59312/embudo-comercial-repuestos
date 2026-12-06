import sqlite3
import warnings
import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit, logit
from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
from sklearn.model_selection import GroupKFold

warnings.filterwarnings("ignore")

DB_PATH = "cache_embudo_spring.db"
RUCS_EXCLUIDOS = {"20293774308", "20548366942"}

MESES_HIST = [f"2026_{m:02d}" for m in range(1, 10)]
MESES_OOT_EVAL = [f"2026_{m:02d}" for m in range(3, 10)]  # Burn-in: 01..02; OOT estricto: 03..09
MESES_TEST = ["2026_10", "2026_11"]
TICKET_MAX_AUTO = 5000.0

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
    df["ticket_linea_usd"] = df["Precio_Cotizado_Unit_USD"] * df["Cantidad_Cotizada"]

    mask_out = (
        df["ratio_lista"].between(0.50, 1.50)
        & df["margen_cot"].between(-0.50, 0.95)
        & (df["ticket_linea_usd"] <= TICKET_MAX_AUTO)
    )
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


def construir_features_ventana(df_train, df_eval, cat_dtypes):
    tr = df_train.copy()
    ev = df_eval.copy()

    # Conteos historicos calculados solo en train
    cli_cnt = tr.groupby("Cliente_RUC")["Nro_Cotizacion"].nunique()
    sku_cnt = tr.groupby("Codigo_Repuesto")["Nro_Cotizacion"].nunique()
    for d in (tr, ev):
        d["log_cli_cots_hist"] = np.log1p(d["Cliente_RUC"].map(cli_cnt).fillna(0))
        d["log_sku_cots_hist"] = np.log1p(d["Codigo_Repuesto"].map(sku_cnt).fillna(0))

    # Target encoding interno con GroupKFold por Nro_Cotizacion (sin fuga intra-documento)
    prior = float(tr["y"].mean())
    gkf = GroupKFold(n_splits=5)
    groups = tr["Nro_Cotizacion"].values
    splits = list(gkf.split(tr, tr["y"], groups))

    for col, out_col, smooth in (
        ("Cliente_RUC", "cli_te", 15.0),
        ("Codigo_Repuesto", "sku_te", 20.0),
        ("Cod_Asesor", "asesor_te", 30.0),
    ):
        oof = np.full(len(tr), prior, dtype=float)
        for tr_i, va_i in splits:
            sl = tr.iloc[tr_i]
            st = sl.groupby(col)["y"].agg(["count", "mean"])
            enc = (st["count"] * st["mean"] + smooth * prior) / (st["count"] + smooth)
            oof[va_i] = tr.iloc[va_i][col].map(enc).fillna(prior).values
        tr[out_col] = oof

        st_all = tr.groupby(col)["y"].agg(["count", "mean"])
        enc_all = (st_all["count"] * st_all["mean"] + smooth * prior) / (st_all["count"] + smooth)
        ev[out_col] = ev[col].map(enc_all).fillna(prior).values

    for col in CAT_COLS:
        tr[col] = tr[col].astype(cat_dtypes[col])
        ev[col] = ev[col].astype(cat_dtypes[col])

    return tr, ev


def entrenar_etapa1_expanding(df_hist, df_test):
    cat_dtypes = {}
    for col in CAT_COLS:
        cats = sorted(set(df_hist[col].unique()) | set(df_test[col].unique()))
        cat_dtypes[col] = pd.CategoricalDtype(categories=cats)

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

    # 1) Early stopping en split temporal estricto (01..07 -> 08..09)
    tr_es, va_es = construir_features_ventana(
        df_hist[df_hist["periodo"] <= "2026_07"],
        df_hist[df_hist["periodo"] >= "2026_08"],
        cat_dtypes,
    )
    m_es = lgb.LGBMClassifier(n_estimators=1000, **params)
    m_es.fit(
        tr_es[CONTEXT_FEATURES],
        tr_es["y"],
        eval_set=[(va_es[CONTEXT_FEATURES], va_es["y"])],
        eval_metric="binary_logloss",
        callbacks=[lgb.early_stopping(stopping_rounds=40, verbose=False)],
    )
    best_iter = max(int(m_es.best_iteration_), 40)

    # 2) Expanding-window mensual estrictamente causal (01..m-1 -> m) para m in 03..09
    oot_frames = []
    eps = 1e-4
    for mes in MESES_OOT_EVAL:
        df_tr_m = df_hist[df_hist["periodo"] < mes]
        df_ev_m = df_hist[df_hist["periodo"] == mes]
        tr_f, ev_f = construir_features_ventana(df_tr_m, df_ev_m, cat_dtypes)

        model_m = lgb.LGBMClassifier(n_estimators=best_iter, **params)
        model_m.fit(tr_f[CONTEXT_FEATURES], tr_f["y"])
        p_m = model_m.predict_proba(ev_f[CONTEXT_FEATURES])[:, 1]

        ev_out = df_ev_m.copy()
        ev_out["p_ctx"] = p_m
        ev_out["offset_ctx"] = logit(np.clip(p_m, eps, 1.0 - eps))
        oot_frames.append(ev_out)

    df_oot = pd.concat(oot_frames, ignore_index=True)

    # 3) Modelo final entrenado en 01..09 para generar offset de Test (10..11)
    tr_full, te_full = construir_features_ventana(df_hist, df_test, cat_dtypes)
    m_full = lgb.LGBMClassifier(n_estimators=best_iter, **params)
    m_full.fit(tr_full[CONTEXT_FEATURES], tr_full["y"])
    p_test = m_full.predict_proba(te_full[CONTEXT_FEATURES])[:, 1]

    df_test_out = df_test.copy()
    df_test_out["p_ctx"] = p_test
    df_test_out["offset_ctx"] = logit(np.clip(p_test, eps, 1.0 - eps))

    print("\n=== ETAPA 1: CONTEXTO SIN FUGA (EXPANDING WINDOW 01..m-1 -> m, TICKET <= $5,000) ===")
    print(f"  Best iteration (01..07 -> 08..09): {best_iter}")
    print(
        f"  Hist OOT (2026-03..09) n={len(df_oot):,} | AUC={roc_auc_score(df_oot['y'], df_oot['p_ctx']):.4f} "
        f"| Brier={brier_score_loss(df_oot['y'], df_oot['p_ctx']):.4f} | LogLoss={log_loss(df_oot['y'], df_oot['p_ctx']):.4f}"
    )
    print(
        f"  Test     (2026-10..11) n={len(df_test_out):,} | AUC={roc_auc_score(df_test_out['y'], p_test):.4f} "
        f"| Brier={brier_score_loss(df_test_out['y'], p_test):.4f} | LogLoss={log_loss(df_test_out['y'], p_test):.4f}"
    )
    return df_oot, df_test_out


def ajustar_logit_con_offset(y, offset, x, l2_beta=0.5):
    def nll_and_grad(params):
        alpha, beta = params
        z = offset + alpha + beta * x
        loss = np.sum(np.logaddexp(0.0, z) - y * z) + 0.5 * l2_beta * (beta ** 2)
        p = expit(z)
        diff = p - y
        return loss, np.array([np.sum(diff), np.sum(diff * x) + l2_beta * beta])

    res = minimize(nll_and_grad, x0=np.array([0.0, -2.0]), jac=True, method="BFGS")
    alpha, beta = float(res.x[0]), float(res.x[1])

    p = expit(offset + alpha + beta * x)
    w = p * (1.0 - p)
    h00 = float(np.sum(w))
    h01 = float(np.sum(w * x))
    h11 = float(np.sum(w * x * x) + l2_beta)
    det = h00 * h11 - h01 * h01
    se_beta = float(np.sqrt(max(h00 / det, 1e-12))) if det > 1e-12 else float("nan")
    z_stat = beta / se_beta if np.isfinite(se_beta) and se_beta > 0 else 0.0
    return alpha, beta, se_beta, z_stat


def entrenar_etapa2_elasticidad(df_oot, df_test):
    a_glob, b_glob, se_glob, z_glob = ajustar_logit_con_offset(
        df_oot["y"].values,
        df_oot["offset_ctx"].values,
        df_oot["log_ratio_lista"].values,
        l2_beta=0.5,
    )
    print("\n=== ETAPA 2: ELASTICIDAD CONDICIONAL REAL (SIN FUGA, OOT 2026-03..09) ===")
    print(f"  Global (2026-03..09): beta_logP={b_glob:+.3f} (SE={se_glob:.3f}, z={z_glob:+.2f})")

    params_linea = {}
    filas = []

    for linea, g in df_oot.groupby("Linea_Producto"):
        if len(g) < 500 or g["y"].nunique() < 2:
            continue
        if float(g["log_ratio_lista"].std()) < 0.005:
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

        if beta >= 0:
            estado, opt_ok = "CONGELAR_ENDOG", False
        elif z_stat > -1.64:
            estado, opt_ok = "CONGELAR_NO_SIGNIF", False
        else:
            estado, opt_ok = "OPTIMIZABLE", True

        params_linea[str(linea)] = {
            "alpha": alpha,
            "beta": beta if opt_ok else 0.0,
            "opt_ok": opt_ok,
        }
        filas.append(
            {
                "Linea_Producto": str(linea)[:26],
                "N_OOT": len(g),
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

    alphas_te = np.array([params_linea.get(str(l), {"alpha": a_glob})["alpha"] for l in df_test["Linea_Producto"]])
    betas_te = np.array([params_linea.get(str(l), {"beta": 0.0})["beta"] for l in df_test["Linea_Producto"]])
    opt_flags_te = np.array([params_linea.get(str(l), {"opt_ok": False})["opt_ok"] for l in df_test["Linea_Producto"]])

    p_test_hib = expit(df_test["offset_ctx"].values + alphas_te + betas_te * df_test["log_ratio_lista"].values)

    print("\n=== EVALUACION MODELO HIBRIDO SIN FUGA EN TEST (2026-10..11) ===")
    print(
        f"  Test AUC={roc_auc_score(df_test['y'], p_test_hib):.4f} "
        f"| Brier={brier_score_loss(df_test['y'], p_test_hib):.4f} "
        f"| LogLoss={log_loss(df_test['y'], p_test_hib):.4f}"
    )
    print(
        f"  WinRate real: {df_test['y'].mean()*100:.2f}% "
        f"| Prob. promedio predicha: {p_test_hib.mean()*100:.2f}%"
    )
    return alphas_te, betas_te, opt_flags_te, p_test_hib


def simular_y_disenar_piloto_ab(df_test, alphas_te, betas_te, opt_flags_te, p_base):
    p_actual = df_test["Precio_Cotizado_Unit_USD"].values
    p_lista = df_test["Precio_Base_USD"].values
    p_min = df_test["Precio_Minimo_Clean"].values
    costo = df_test["Costo_Ref_Unit_USD"].values
    qty = df_test["Cantidad_Cotizada"].values
    offset = df_test["offset_ctx"].values

    mg_real = df_test["y"].values * (p_actual - costo) * qty
    mg_esp_act = p_base * (p_actual - costo) * qty

    # Politica pura de disciplina de descuentos (sin subir precio de lista):
    # - Piso: maximo entre precio minimo y costo * 1.08 (sin subir si ya estaba debajo)
    # - Techo: Precio_Lista (100% de lista), nunca menor que p_actual
    # - Cambio individual acotado a [-10%, +10%]
    piso_abs = np.maximum(np.minimum(p_actual, np.maximum(p_min, costo * 1.08)), p_actual * 0.90)
    techo_abs = np.minimum(np.maximum(p_actual, p_lista), p_actual * 1.10)

    mults = np.round(np.linspace(0.90, 1.10, 41), 3)
    best_mg = mg_esp_act.copy()
    best_p = p_actual.copy()
    best_prob = p_base.copy()

    for m in mults:
        p_cand = np.where(opt_flags_te, np.clip(p_actual * m, piso_abs, techo_abs), p_actual)
        prob_cand = expit(offset + alphas_te + betas_te * np.log(p_cand / p_lista))
        mg_cand = prob_cand * (p_cand - costo) * qty

        mejora = opt_flags_te & (mg_cand > best_mg)
        best_mg[mejora] = mg_cand[mejora]
        best_p[mejora] = p_cand[mejora]
        best_prob[mejora] = prob_cand[mejora]

    sim = pd.DataFrame(
        {
            "Linea_Producto": df_test["Linea_Producto"].values,
            "Codigo_Repuesto": df_test["Codigo_Repuesto"].values,
            "Descripcion_Repuesto": df_test["Descripcion_Repuesto"].fillna("").astype(str).values,
            "y_real": df_test["y"].values,
            "opt_ok": opt_flags_te,
            "p_lista": p_lista,
            "p_min": p_min,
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
    brecha_cal = (tot_act / tot_real - 1.0) * 100.0 if tot_real else 0.0

    print("\n=== ETAPA 3: SIMULACION DE DISCIPLINA DE DESCUENTOS (TECHO = PRECIO LISTA, TICKET <= $5K) ===")
    print(f"  Margen bruto REAL observado (Oct-Nov)    : ${tot_real:,.2f}")
    print(f"  Margen bruto ESPERADO actual (hibrido)   : ${tot_act:,.2f} (brecha cal USD: {brecha_cal:+.2f}%)")
    print(f"  Margen bruto ESPERADO optimo (<= Lista)  : ${tot_opt:,.2f}")
    print(
        f"  UPSIDE PURO POR DESCUENTOS (2 meses)     : +${tot_up:,.2f} "
        f"(+{tot_up / tot_act * 100:.2f}% sobre margen esperado actual)"
    )

    res_l = (
        sim.groupby("Linea_Producto")
        .agg(
            Lineas=("y_real", "count"),
            Opt=("opt_ok", "first"),
            WinAct=("prob_act", lambda s: round(s.mean() * 100, 1)),
            WinOpt=("prob_opt", lambda s: round(s.mean() * 100, 1)),
            DeltaP_Pct=("delta_p_pct", lambda s: round(s.mean(), 2)),
            MgAct_USD=("mg_esp_act_usd", lambda s: int(round(s.sum()))),
            Upside_USD=("upside_usd", lambda s: int(round(s.sum()))),
        )
        .reset_index()
    )
    res_l = res_l[res_l["Lineas"] >= 200].copy()
    res_l["Upside_Pct"] = (res_l["Upside_USD"] / res_l["MgAct_USD"].replace(0, np.nan) * 100.0).round(2)
    res_l["Linea_Producto"] = res_l["Linea_Producto"].str.slice(0, 26)
    print("\n=== IMPACTO POR LINEA (SOLO DISCIPLINA DE DESCUENTOS) ===")
    print(res_l.sort_values("Upside_USD", ascending=False).to_string(index=False))

    # ETAPA 4: Diseno de Piloto Controlado A/B por pares estratificados por Linea_Producto
    sim_opt = sim[sim["opt_ok"]].copy()
    sku_agg = (
        sim_opt.groupby(["Codigo_Repuesto", "Descripcion_Repuesto", "Linea_Producto"])
        .agg(
            Cotizaciones_2m=("y_real", "count"),
            WinRate_Real_Pct=("y_real", lambda s: round(s.mean() * 100, 1)),
            Precio_Lista=("p_lista", lambda s: round(s.mean(), 2)),
            Precio_Min_Actual=("p_min", lambda s: round(s.mean(), 2)),
            Precio_Cot_Actual=("p_actual", lambda s: round(s.mean(), 2)),
            Nuevo_Piso_Sugerido=("p_opt", lambda s: round(s.mean(), 2)),
            Delta_Precio_Pct=("delta_p_pct", lambda s: round(s.mean(), 2)),
            Mg_Real_2m_USD=("mg_real_usd", lambda s: round(s.sum(), 2)),
            Upside_2m_USD=("upside_usd", lambda s: round(s.sum(), 2)),
        )
        .reset_index()
    )

    # Criterios de elegibilidad para poder estadistico en 30 dias:
    # >= 10 cotizaciones en 2 meses (~5+/mes), upside >= $50, mejora de precio >= 1.5%
    elig = sku_agg[
        (sku_agg["Cotizaciones_2m"] >= 10)
        & (sku_agg["Upside_2m_USD"] >= 50.0)
        & (sku_agg["Delta_Precio_Pct"] >= 1.5)
    ].sort_values("Upside_2m_USD", ascending=False)

    # Tomar hasta 100 SKUs top manteniendo pares completos por linea
    elig_top = elig.head(100).copy()
    rng = np.random.default_rng(42)
    asignaciones = []

    for linea, g in elig_top.groupby("Linea_Producto"):
        g_ord = g.sort_values("Upside_2m_USD", ascending=False).reset_index(drop=True)
        n_pares = len(g_ord) // 2
        if n_pares == 0:
            continue
        g_pares = g_ord.iloc[: n_pares * 2].copy()
        grupos = []
        pares_id = []
        for idx_par in range(n_pares):
            orden = ["TRATAMIENTO", "CONTROL"] if rng.random() < 0.5 else ["CONTROL", "TRATAMIENTO"]
            grupos.extend(orden)
            pares_id.extend([f"{linea[:10]}_{idx_par + 1:02d}"] * 2)
        g_pares["Grupo_AB"] = grupos
        g_pares["Par_Estratificado"] = pares_id
        # En CONTROL se mantiene el piso actual; en TRATAMIENTO se aplica el nuevo piso sugerido
        g_pares["Accion_Piloto"] = np.where(
            g_pares["Grupo_AB"] == "TRATAMIENTO",
            "SUBIR_PISO_DESCUENTO",
            "MANTENER_POLITICA_ACTUAL",
        )
        asignaciones.append(g_pares)

    if not asignaciones:
        print("\nAVISO: No hubo suficientes SKUs elegibles para armar pares A/B.")
        return

    df_ab = pd.concat(asignaciones, ignore_index=True).sort_values(
        ["Grupo_AB", "Upside_2m_USD"], ascending=[False, False]
    )
    out_ab = "fase3_piloto_ab_skus.csv"
    df_ab.to_csv(out_ab, index=False, encoding="utf-8-sig")

    print(f"\n=== ETAPA 4: VERIFICACION DE BALANCE BASAL DEL PILOTO A/B (exportado a {out_ab}) ===")
    bal = (
        df_ab.groupby("Grupo_AB")
        .agg(
            SKUs=("Codigo_Repuesto", "count"),
            Cotizaciones_2m=("Cotizaciones_2m", "sum"),
            WinRate_Prom_Pct=("WinRate_Real_Pct", lambda s: round(s.mean(), 2)),
            Mg_Real_2m_USD=("Mg_Real_2m_USD", lambda s: round(s.sum(), 2)),
            Upside_Est_2m_USD=("Upside_2m_USD", lambda s: round(s.sum(), 2)),
            DeltaP_Prom_Pct=("Delta_Precio_Pct", lambda s: round(s.mean(), 2)),
        )
        .reset_index()
    )
    print(bal.to_string(index=False))

    print("\n  Top 10 SKUs asignados a TRATAMIENTO (reducir descuento hacia Precio Lista):")
    cols_t = [
        "Codigo_Repuesto",
        "Linea_Producto",
        "Cotizaciones_2m",
        "Precio_Lista",
        "Precio_Cot_Actual",
        "Nuevo_Piso_Sugerido",
        "Delta_Precio_Pct",
        "Upside_2m_USD",
    ]
    top_t = df_ab[df_ab["Grupo_AB"] == "TRATAMIENTO"][cols_t].head(10).copy()
    top_t["Linea_Producto"] = top_t["Linea_Producto"].str.slice(0, 22)
    print(top_t.to_string(index=False))


def main():
    print("Cargando cotizaciones 2026 (Hist: 01..09 | Test: 10..11)...")
    df_hist = limpiar_y_features_base(cargar_cotizaciones(MESES_HIST))
    df_test = limpiar_y_features_base(cargar_cotizaciones(MESES_TEST))
    print(f"Filas limpias (ticket <= $5,000) -> Hist: {len(df_hist):,} | Test: {len(df_test):,}")

    df_oot, df_test_ctx = entrenar_etapa1_expanding(df_hist, df_test)
    alphas_te, betas_te, opt_flags_te, p_test_hib = entrenar_etapa2_elasticidad(df_oot, df_test_ctx)
    simular_y_disenar_piloto_ab(df_test_ctx, alphas_te, betas_te, opt_flags_te, p_test_hib)


if __name__ == "__main__":
    main()
