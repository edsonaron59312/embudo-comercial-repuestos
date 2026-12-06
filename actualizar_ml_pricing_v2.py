import os
import sqlite3
import numpy as np
import pandas as pd

DB_CACHE = "cache_embudo_spring.db"
CSV_AB = "fase3_piloto_ab_skus.csv"
RUCS_EXCLUIDOS = {"20293774308", "20548366942"}


def construir_tablas_ml_v2():
    if not os.path.exists(CSV_AB):
        raise FileNotFoundError(f"No se encontro {CSV_AB} en el directorio actual.")

    df_ab = pd.read_csv(CSV_AB)
    df_ab["Codigo_Repuesto"] = df_ab["Codigo_Repuesto"].astype(str).str.strip()

    lineas_data = [
        ("REPUESTOS FOTON", 30676, 48.4, 63.8, -1.57, 0.21, -7.38, -0.81, 0.48, "OPTIMIZABLE", 15089.0, 2.91),
        ("LUBRICANTES", 4056, 54.6, 27.2, -2.10, 0.52, -4.03, -0.95, 0.74, "OPTIMIZABLE", 8822.0, 6.39),
        ("REPUESTOS IMPORTADOS OTROS", 6875, 50.6, 56.5, -1.76, 0.44, -3.97, -0.87, 0.51, "OPTIMIZABLE", 6089.0, 4.09),
        ("REPUESTOS SHACMAN", 7715, 51.3, 61.0, -1.89, 0.44, -4.31, -0.92, 0.44, "OPTIMIZABLE", 6029.0, 3.37),
        ("REPUESTOS VARIOS LOCAL", 3874, 57.9, 35.2, -1.10, 0.58, -1.88, -0.46, 0.84, "OPTIMIZABLE", 4343.0, 5.30),
        ("REPUESTOS GOLDEN", 1202, 60.2, 52.1, -1.78, 0.92, -1.94, -0.71, 0.63, "OPTIMIZABLE", 827.0, 3.62),
        ("TRANSMISION", 1408, 46.8, 58.8, -1.83, 0.84, -2.18, -0.97, 0.43, "OPTIMIZABLE", 766.0, 2.79),
        ("REPUESTOS VOLARE", 843, 44.2, 54.9, -1.40, 0.98, -1.43, -0.78, 0.57, "CONGELAR_NO_SIGNIF", 0.0, 0.0),
        ("CHASIS", 1850, 47.2, 59.2, -0.85, 0.75, -1.12, -0.45, 0.74, "CONGELAR_NO_SIGNIF", 0.0, 0.0),
        ("SISTEMA ELECTRICO", 787, 57.2, 30.1, -0.73, 0.89, -0.82, -0.31, 0.91, "CONGELAR_NO_SIGNIF", 0.0, 0.0),
        ("UNDERCARRIAGE", 542, 55.4, 35.9, -0.26, 1.10, -0.24, -0.12, 0.96, "CONGELAR_NO_SIGNIF", 0.0, 0.0),
        ("POWER TRANSMISION", 799, 26.3, 19.9, -0.11, 1.02, -0.11, -0.08, 0.98, "CONGELAR_NO_SIGNIF", 0.0, 0.0),
        ("CARROCERIA", 1732, 40.8, 64.4, 0.10, 0.73, 0.14, 0.06, 1.04, "CONGELAR_ENDOG", 0.0, 0.0),
        ("FILTRATION & EXHAUST", 16494, 59.0, 23.2, 0.24, 0.33, 0.75, 0.10, 1.02, "CONGELAR_ENDOG", 0.0, 0.0),
        ("REPUESTOS CUMMINS LOCAL", 6733, 43.3, 30.7, 0.74, 0.48, 1.52, 0.42, 1.13, "CONGELAR_ENDOG", 0.0, 0.0),
    ]
    cols_lin = [
        "Linea_Producto", "N_OOT", "Win_Pct", "Mg_Pct", "Beta_LogP",
        "SE", "z_stat", "Elasticidad", "Indice_Lerner", "Estado_Opt",
        "Upside_Test_2m_USD", "DeltaP_Sugerido_Pct",
    ]
    df_lin = pd.DataFrame(lineas_data, columns=cols_lin)
    beta_map = {r["Linea_Producto"]: float(r["Beta_LogP"]) for _, r in df_lin.iterrows()}
    opt_map = {r["Linea_Producto"]: r["Estado_Opt"] for _, r in df_lin.iterrows()}

    # Extraer historico cerrado 2026-01..11 para calibrar tramos de volumen, catalogo de SKUs y perfiles de clientes
    frames = []
    with sqlite3.connect(DB_CACHE, timeout=60) as con:
        tablas_hist = [
            r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'cotizaciones_2026_%' AND name != 'cotizaciones_2026_12' ORDER BY name"
            ).fetchall()
        ]
        cols_q = (
            '"Nro_Cotizacion", "Fecha_Cotizacion", "Estado_Cotizacion", "Es_Asesor_Repuestos", '
            '"Cliente_RUC", "Cliente_Nombre", "Codigo_Repuesto", "Descripcion_Repuesto", '
            '"Linea_Producto", "Marca", "Cantidad_Cotizada", "Precio_Base_USD", '
            '"Precio_Minimo_USD", "Precio_Cotizado_Unit_USD", "Costo_Ref_Unit_USD", '
            '"Tiene_Pedido", "Tiene_Factura"'
        )
        for t in tablas_hist:
            df_m = pd.read_sql_query(f'SELECT {cols_q} FROM "{t}"', con)
            df_m["periodo"] = t.replace("cotizaciones_", "")
            frames.append(df_m)

    df_h = pd.concat(frames, ignore_index=True)
    df_h["Cliente_RUC"] = df_h["Cliente_RUC"].fillna("").astype(str).str.strip()
    df_h["Codigo_Repuesto"] = df_h["Codigo_Repuesto"].fillna("").astype(str).str.strip()
    df_h["Estado_Cotizacion"] = df_h["Estado_Cotizacion"].fillna("").astype(str).str.upper().str.strip()
    df_h["Es_Asesor_Repuestos"] = df_h["Es_Asesor_Repuestos"].fillna("").astype(str).str.upper().str.strip()

    mask = (
        (df_h["Es_Asesor_Repuestos"] == "SI")
        & (~df_h["Cliente_RUC"].isin(RUCS_EXCLUIDOS))
        & (df_h["Estado_Cotizacion"] != "AN")
        & (df_h["Precio_Cotizado_Unit_USD"] > 0)
        & (df_h["Precio_Base_USD"] > 0)
        & (df_h["Costo_Ref_Unit_USD"] > 0)
        & (df_h["Cantidad_Cotizada"] > 0)
    )
    df_h = df_h.loc[mask].copy()
    df_h["y"] = (
        (df_h["Tiene_Pedido"].fillna("").astype(str).str.upper() == "SI")
        | (df_h["Tiene_Factura"].fillna("").astype(str).str.upper() == "SI")
    ).astype(int)
    df_h["Linea_Producto"] = df_h["Linea_Producto"].fillna("SIN_DATO").astype(str).str.strip()
    df_h["ratio_lista"] = (df_h["Precio_Cotizado_Unit_USD"] / df_h["Precio_Base_USD"]).clip(0.40, 1.50)
    df_h["monto_linea"] = df_h["Precio_Cotizado_Unit_USD"] * df_h["Cantidad_Cotizada"]

    # 1) Calibrar descuento empirico adicional por tramo de volumen por Linea_Producto (solo cierres ganados)
    df_wins = df_h[df_h["y"] == 1].copy()
    df_wins["tramo_vol"] = pd.cut(
        df_wins["Cantidad_Cotizada"],
        bins=[0, 3, 9, np.inf],
        labels=["T1_1_3", "T2_4_9", "T3_10P"],
    )
    piv_vol = (
        df_wins.groupby(["Linea_Producto", "tramo_vol"], observed=True)["ratio_lista"]
        .median()
        .unstack()
    )
    factores_linea = {}
    for lin in df_h["Linea_Producto"].unique():
        r1 = float(piv_vol.loc[lin, "T1_1_3"]) if (lin in piv_vol.index and pd.notna(piv_vol.loc[lin, "T1_1_3"])) else 0.96
        r2 = float(piv_vol.loc[lin, "T2_4_9"]) if (lin in piv_vol.index and pd.notna(piv_vol.loc[lin, "T2_4_9"])) else r1 * 0.965
        r3 = float(piv_vol.loc[lin, "T3_10P"]) if (lin in piv_vol.index and pd.notna(piv_vol.loc[lin, "T3_10P"])) else r1 * 0.920
        # Factor relativo respecto al tramo unitario (1-3 und), acotado a rangos comerciales racionales:
        # Lote medio (4-9 und): entre 2.5% y 6.5% de escalon; Lote flota (10+ und): entre 5.5% y 12.5% de escalon
        f_4_9 = float(np.clip(r2 / max(r1, 0.5), 0.935, 0.975))
        f_10p = float(np.clip(min(r3 / max(r1, 0.5), f_4_9 - 0.025), 0.875, 0.945))
        factores_linea[lin] = (round(f_4_9, 4), round(f_10p, 4))

    # 2) Catalogo maestro de SKUs para el Simulador y enriquecimiento de los 72 SKUs A/B
    # Tomar costo y precio lista mas recientes (Oct-Nov si existe, sino global) para evitar sesgo de principios de anno
    df_rec = df_h[df_h["periodo"].isin(["2026_09", "2026_10", "2026_11"])]
    sku_rec_cost = df_rec.groupby("Codigo_Repuesto")["Costo_Ref_Unit_USD"].median()
    sku_rec_list = df_rec.groupby("Codigo_Repuesto")["Precio_Base_USD"].median()

    prior_global = float(df_h["y"].mean())
    sku_grp = df_h.groupby("Codigo_Repuesto").agg(
        Descripcion_Repuesto=("Descripcion_Repuesto", "last"),
        Linea_Producto=("Linea_Producto", "last"),
        Marca=("Marca", "last"),
        cots_hist=("y", "count"),
        wins_hist=("y", "sum"),
        p_lista_med=("Precio_Base_USD", "median"),
        p_min_med=("Precio_Minimo_USD", "median"),
        p_cot_med=("Precio_Cotizado_Unit_USD", "median"),
        costo_med=("Costo_Ref_Unit_USD", "median"),
    ).reset_index()

    sku_grp["Costo_Kardex_Ref"] = sku_grp["Codigo_Repuesto"].map(sku_rec_cost).fillna(sku_grp["costo_med"]).round(4)
    sku_grp["Precio_Lista_Ref"] = sku_grp["Codigo_Repuesto"].map(sku_rec_list).fillna(sku_grp["p_lista_med"]).round(2)
    sku_grp["Precio_Min_ERP"] = np.where(
        sku_grp["p_min_med"].isna() | (sku_grp["p_min_med"] <= 0),
        (sku_grp["Precio_Lista_Ref"] * 0.90).round(2),
        sku_grp["p_min_med"].round(2),
    )
    sku_grp["Precio_Cot_Hist"] = sku_grp["p_cot_med"].round(2)
    sku_grp["WinRate_Hist_Pct"] = (sku_grp["wins_hist"] / sku_grp["cots_hist"] * 100.0).round(1)
    sku_grp["sku_te"] = ((sku_grp["wins_hist"] + 20.0 * prior_global) / (sku_grp["cots_hist"] + 20.0)).round(4)
    sku_grp["Estado_Linea"] = sku_grp["Linea_Producto"].map(lambda l: opt_map.get(l, "CONGELAR_NO_SIGNIF"))
    sku_grp["Beta_Linea"] = sku_grp["Linea_Producto"].map(lambda l: beta_map.get(l, -1.024) if opt_map.get(l) == "OPTIMIZABLE" else -0.85)

    # Cruzar si pertenece al Piloto A/B para respetar su Nuevo_Piso_Sugerido exacto en tramo 1-3
    ab_piso_map = dict(zip(df_ab["Codigo_Repuesto"], df_ab["Nuevo_Piso_Sugerido"]))
    ab_grp_map = dict(zip(df_ab["Codigo_Repuesto"], df_ab["Grupo_AB"]))

    pisos_1_3, pisos_4_9, pisos_10p, grupos_pil = [], [], [], []
    for _, r in sku_grp.iterrows():
        cod = r["Codigo_Repuesto"]
        lin = r["Linea_Producto"]
        costo = float(r["Costo_Kardex_Ref"])
        p_lista = float(r["Precio_Lista_Ref"])
        p_cot_h = float(r["Precio_Cot_Hist"])
        f49, f10 = factores_linea.get(lin, (0.96, 0.91))
        guardrail_costo = round(costo * 1.12, 2)  # Minimo absoluto 10.7% margen sobre Kardex

        if cod in ab_piso_map:
            p1 = float(ab_piso_map[cod])
            grp_ab = ab_grp_map[cod]
        else:
            grp_ab = "FUERA_PILOTO"
            if opt_map.get(lin) == "OPTIMIZABLE":
                p1 = round(min(p_lista, max(p_cot_h * 1.04, guardrail_costo)), 2)
            else:
                p1 = round(max(min(p_cot_h, p_lista), guardrail_costo), 2)

        p2 = round(max(p1 * f49, guardrail_costo), 2)
        p3 = round(max(p1 * f10, guardrail_costo), 2)
        # Garantizar monotonia estricta p1 >= p2 >= p3
        p2 = min(p1, p2)
        p3 = min(p2, p3)

        pisos_1_3.append(p1)
        pisos_4_9.append(p2)
        pisos_10p.append(p3)
        grupos_pil.append(grp_ab)

    sku_grp["Grupo_AB"] = grupos_pil
    sku_grp["Piso_ML_1_3"] = pisos_1_3
    sku_grp["Piso_ML_4_9"] = pisos_4_9
    sku_grp["Piso_ML_10_Mas"] = pisos_10p

    cols_cat_sku = [
        "Codigo_Repuesto", "Descripcion_Repuesto", "Linea_Producto", "Marca",
        "Grupo_AB", "Estado_Linea", "Beta_Linea", "cots_hist", "WinRate_Hist_Pct", "sku_te",
        "Costo_Kardex_Ref", "Precio_Lista_Ref", "Precio_Min_ERP", "Precio_Cot_Hist",
        "Piso_ML_1_3", "Piso_ML_4_9", "Piso_ML_10_Mas",
    ]
    df_cat_sku = sku_grp[cols_cat_sku].copy()

    # Enriquecer directamente ml_piloto_ab_skus con Costo_Kardex_Ref, Precio_Lista_Ref y los 3 pisos dinamicos
    enr_cols = df_cat_sku[[
        "Codigo_Repuesto", "Costo_Kardex_Ref", "Precio_Lista_Ref",
        "Piso_ML_1_3", "Piso_ML_4_9", "Piso_ML_10_Mas",
    ]]
    df_ab_v2 = df_ab.merge(enr_cols, on="Codigo_Repuesto", how="left")
    df_ab_v2["Precio_Lista_Ref"] = df_ab_v2["Precio_Lista_Ref"].fillna(df_ab_v2["Precio_Lista"]).round(2)
    df_ab_v2["Costo_Kardex_Ref"] = df_ab_v2["Costo_Kardex_Ref"].fillna(df_ab_v2["Precio_Min_Actual"] * 0.75).round(4)
    df_ab_v2["Piso_ML_1_3"] = df_ab_v2["Piso_ML_1_3"].fillna(df_ab_v2["Nuevo_Piso_Sugerido"]).round(2)
    df_ab_v2["Piso_ML_4_9"] = df_ab_v2["Piso_ML_4_9"].fillna((df_ab_v2["Nuevo_Piso_Sugerido"] * 0.955).round(2))
    df_ab_v2["Piso_ML_10_Mas"] = df_ab_v2["Piso_ML_10_Mas"].fillna((df_ab_v2["Nuevo_Piso_Sugerido"] * 0.905).round(2))

    # 3) Perfiles historicos de Clientes para el Simulador en Vivo
    cli_grp = df_h[df_h["Cliente_RUC"] != ""].groupby("Cliente_RUC").agg(
        Cliente_Nombre=("Cliente_Nombre", "last"),
        n_docs_cot=("Nro_Cotizacion", "nunique"),
        lineas_cot=("y", "count"),
        lineas_win=("y", "sum"),
        monto_ganado_usd=("monto_linea", lambda s: float(s[df_h.loc[s.index, "y"] == 1].sum())),
        desc_prom_pct=("ratio_lista", lambda s: round((1.0 - float(s.mean())) * 100.0, 2)),
    ).reset_index()

    cli_grp["WinRate_Cli_Pct"] = (cli_grp["lineas_win"] / cli_grp["lineas_cot"] * 100.0).round(1)
    cli_grp["cli_te"] = ((cli_grp["lineas_win"] + 15.0 * prior_global) / (cli_grp["lineas_cot"] + 15.0)).round(4)
    cli_grp["Monto_Ganado_2026_USD"] = cli_grp["monto_ganado_usd"].round(2)
    cli_grp["Segmento_ML"] = np.where(
        (cli_grp["Monto_Ganado_2026_USD"] >= 15000) | (cli_grp["n_docs_cot"] >= 25),
        "FLOTA_PARETO_A",
        np.where(cli_grp["n_docs_cot"] >= 6, "FRECUENTE_B", "OCASIONAL_C"),
    )
    cols_cli = [
        "Cliente_RUC", "Cliente_Nombre", "Segmento_ML", "n_docs_cot",
        "lineas_cot", "WinRate_Cli_Pct", "cli_te", "Monto_Ganado_2026_USD", "desc_prom_pct",
    ]
    df_cli_prof = cli_grp[cols_cli].sort_values("Monto_Ganado_2026_USD", ascending=False).copy()

    df_meta = pd.DataFrame([
        {
            "modelo_version": "Fase3-Hibrido-Dinamico-v2",
            "arquitectura": "LightGBM Context Offset + Logit + Escalas Volumen",
            "auc_oot": 0.7512,
            "auc_test": 0.7433,
            "brier_test": 0.2031,
            "beta_global": -1.024,
            "z_global": -8.02,
            "prior_winrate": round(prior_global, 4),
            "upside_2m_usd": 41963.89,
            "upside_pct": 4.82,
            "ticket_max_usd": 5000.0,
            "skus_catalogo_ml": len(df_cat_sku),
            "clientes_perfilados_ml": len(df_cli_prof),
        }
    ])

    with sqlite3.connect(DB_CACHE, timeout=60) as con:
        df_ab_v2.to_sql("ml_piloto_ab_skus", con, if_exists="replace", index=False)
        df_lin.to_sql("ml_elasticidad_lineas", con, if_exists="replace", index=False)
        df_cat_sku.to_sql("ml_catalogo_skus", con, if_exists="replace", index=False)
        df_cli_prof.to_sql("ml_perfiles_clientes", con, if_exists="replace", index=False)
        df_meta.to_sql("ml_modelo_metadata", con, if_exists="replace", index=False)

        con.execute("CREATE INDEX IF NOT EXISTS idx_ml_ab_sku ON ml_piloto_ab_skus(Codigo_Repuesto)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_ml_cat_sku ON ml_catalogo_skus(Codigo_Repuesto)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_ml_cli_ruc ON ml_perfiles_clientes(Cliente_RUC)")
        con.commit()

    # Mostrar verificacion puntual del SKU DZ9X259190121 (caso BARBOS)
    chk = df_ab_v2[df_ab_v2["Codigo_Repuesto"] == "DZ9X259190121"]
    print(f"[OK] SQLite v2 listo: {len(df_cat_sku):,} SKUs en catalogo, {len(df_cli_prof):,} clientes perfilados.")
    if not chk.empty:
        r = chk.iloc[0]
        print(
            f"[VERIFICACION DZ9X259190121] Lista Ref: ${r['Precio_Lista_Ref']:.2f} | Costo Kardex: ${r['Costo_Kardex_Ref']:.2f} | "
            f"Piso 1-3u: ${r['Piso_ML_1_3']:.2f} | Piso 4-9u: ${r['Piso_ML_4_9']:.2f} | Piso 10+u: ${r['Piso_ML_10_Mas']:.2f}"
        )


def actualizar_router_backend_v2():
    router_path = os.path.join("app_embudo", "domains", "ml_pricing", "router.py")
    router_code = '''import math
import re
import sqlite3
import time
from typing import Optional
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from app_embudo.core.security import require_roles
from app_embudo.core.settings import settings

router = APIRouter(prefix="/api/ml-pricing", tags=["ML Pricing & Piloto A/B"])

RUCS_EXCLUIDOS = ("20293774308", "20548366942")


class SimulacionRequest(BaseModel):
    codigo_repuesto: str
    cantidad: float = 1.0
    cliente_ruc: Optional[str] = ""
    precio_propuesto_usd: Optional[float] = None


def _logit(p: float) -> float:
    p_c = max(0.001, min(0.999, float(p)))
    return math.log(p_c / (1.0 - p_c))


def _expit(z: float) -> float:
    if z >= 0:
        ez = math.exp(-z)
        return 1.0 / (1.0 + ez)
    ez = math.exp(z)
    return ez / (1.0 + ez)


def _resolver_tabla_cot(con: sqlite3.Connection, periodo: Optional[str]) -> tuple[str, list[str]]:
    rows = con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'cotizaciones_20%' ORDER BY name DESC"
    ).fetchall()
    tablas = [r[0] for r in rows]
    periodos = [t.replace("cotizaciones_", "").replace("_", "-") for t in tablas]
    if not tablas:
        return "", []

    if periodo:
        per_norm = re.sub(r"[^0-9]", "_", periodo.strip())
        cand = f"cotizaciones_{per_norm}"
        if cand in tablas:
            return cand, periodos
    return tablas[0], periodos


@router.get("/realtime")
def get_ml_pricing_realtime(
    periodo: Optional[str] = Query(default=None),
    ubi: Optional[str] = Query(default=""),
    zona: Optional[str] = Query(default=""),
    asesor: Optional[str] = Query(default=""),
    dia: Optional[str] = Query(default=""),
    reglas: int = Query(default=1),
    _user: dict = Depends(require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL", "JEFE_ZONA")),
):
    t0 = time.perf_counter()
    con = sqlite3.connect(settings.db_cache, timeout=30)
    con.row_factory = sqlite3.Row

    try:
        has_ml = con.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='ml_piloto_ab_skus'"
        ).fetchone()[0]
        if not has_ml:
            return {"ok": False, "error": "Tablas ML no inicializadas en SQLite."}

        meta_row = con.execute("SELECT * FROM ml_modelo_metadata LIMIT 1").fetchone()
        meta = dict(meta_row) if meta_row else {}
        lineas = [
            dict(r)
            for r in con.execute(
                "SELECT * FROM ml_elasticidad_lineas ORDER BY Upside_Test_2m_USD DESC, Elasticidad DESC"
            ).fetchall()
        ]
        skus_base = [dict(r) for r in con.execute("SELECT * FROM ml_piloto_ab_skus").fetchall()]

        tabla_cot, periodos_disp = _resolver_tabla_cot(con, periodo)
        if not tabla_cot:
            return {"ok": False, "error": "No existen tablas de cotizaciones en cache."}

        periodo_activo = tabla_cot.replace("cotizaciones_", "").replace("_", "-")

        where = ["TRIM(COALESCE(c.Estado_Cotizacion, '')) != 'AN'", "COALESCE(c.Precio_Cotizado_Unit_USD, 0) > 0"]
        params: list = []

        if reglas == 1:
            where.append("UPPER(TRIM(COALESCE(c.Es_Asesor_Repuestos, ''))) = 'SI'")
            where.append(f"TRIM(COALESCE(c.Cliente_RUC, '')) NOT IN ({','.join('?' for _ in RUCS_EXCLUIDOS)})")
            params.extend(RUCS_EXCLUIDOS)

        ubi_clean = (ubi or "").strip().upper()
        if ubi_clean and ubi_clean not in ("TODAS", "TODOS", "ALL", "*"):
            where.append("UPPER(TRIM(COALESCE(c.Ubi_Asesor, ''))) = ?")
            params.append(ubi_clean)

        zona_clean = (zona or "").strip()
        if zona_clean:
            where.append("UPPER(TRIM(COALESCE(c.Zona_Asesor, ''))) = UPPER(?)")
            params.append(zona_clean)

        asesor_clean = (asesor or "").strip()
        if asesor_clean:
            if asesor_clean.isdigit():
                where.append("LTRIM(TRIM(COALESCE(c.Cod_Asesor, '')), '0') = LTRIM(?, '0')")
                params.append(asesor_clean)
            else:
                where.append("UPPER(TRIM(COALESCE(c.Asesor_Cotizo, ''))) = UPPER(?)")
                params.append(asesor_clean)

        dia_clean = (dia or "").strip()
        if dia_clean:
            if len(dia_clean) == 10:
                where.append("substr(CAST(c.Fecha_Cotizacion AS TEXT), 1, 10) = ?")
                params.append(dia_clean)
            elif len(dia_clean) == 7:
                where.append("substr(CAST(c.Fecha_Cotizacion AS TEXT), 1, 7) = ?")
                params.append(dia_clean)

        where_sql = " AND ".join(where)

        piso_din_expr = """
            (CASE
                WHEN COALESCE(c.Cantidad_Cotizada, 1) >= 10 THEN COALESCE(p.Piso_ML_10_Mas, p.Nuevo_Piso_Sugerido)
                WHEN COALESCE(c.Cantidad_Cotizada, 1) >= 4 THEN COALESCE(p.Piso_ML_4_9, p.Nuevo_Piso_Sugerido)
                ELSE COALESCE(p.Piso_ML_1_3, p.Nuevo_Piso_Sugerido)
            END)
        """

        # 1) Agregacion en vivo evaluando contra el Piso Dinamico segun la cantidad de cada linea
        sql_live_sku = f"""
            SELECT
                TRIM(c.Codigo_Repuesto) AS Codigo_Repuesto,
                COUNT(*) AS cots_live,
                SUM(CASE WHEN UPPER(COALESCE(c.Tiene_Pedido,''))='SI' OR UPPER(COALESCE(c.Tiene_Factura,''))='SI' THEN 1 ELSE 0 END) AS wins_live,
                AVG(c.Precio_Cotizado_Unit_USD) AS p_cot_live,
                AVG(c.Precio_Base_USD) AS p_lista_live,
                SUM(
                    CASE WHEN UPPER(COALESCE(c.Tiene_Pedido,''))='SI' OR UPPER(COALESCE(c.Tiene_Factura,''))='SI'
                    THEN (c.Precio_Cotizado_Unit_USD - COALESCE(c.Costo_Ref_Unit_USD, 0)) * COALESCE(c.Cantidad_Cotizada, 0)
                    ELSE 0.0 END
                ) AS mg_ganado_live_usd,
                SUM(
                    CASE WHEN c.Precio_Cotizado_Unit_USD >= ({piso_din_expr} * 0.995) THEN 1 ELSE 0 END
                ) AS cumple_piso_cnt,
                SUM(
                    CASE WHEN p.Grupo_AB = 'TRATAMIENTO' AND c.Precio_Cotizado_Unit_USD < ({piso_din_expr} * 0.995)
                    THEN ({piso_din_expr} - c.Precio_Cotizado_Unit_USD) * COALESCE(c.Cantidad_Cotizada, 0)
                    ELSE 0.0 END
                ) AS fuga_piso_usd,
                SUM(
                    CASE WHEN c.Precio_Base_USD < (COALESCE(p.Precio_Lista_Ref, p.Precio_Lista) * 0.95) THEN 1 ELSE 0 END
                ) AS listas_alteradas_cnt
            FROM "{tabla_cot}" c
            INNER JOIN ml_piloto_ab_skus p
                ON TRIM(c.Codigo_Repuesto) = p.Codigo_Repuesto
            WHERE {where_sql}
            GROUP BY TRIM(c.Codigo_Repuesto)
        """
        live_map = {r["Codigo_Repuesto"]: dict(r) for r in con.execute(sql_live_sku, params).fetchall()}

        skus_enriched = []
        resumen_ab = {
            "TRATAMIENTO": {"skus": 0, "skus_activos": 0, "cots_live": 0, "wins_live": 0, "cumple_cnt": 0, "mg_live_usd": 0.0, "fuga_usd": 0.0, "listas_alt_cnt": 0, "mg_base_2m": 0.0, "upside_2m": 0.0},
            "CONTROL": {"skus": 0, "skus_activos": 0, "cots_live": 0, "wins_live": 0, "cumple_cnt": 0, "mg_live_usd": 0.0, "fuga_usd": 0.0, "listas_alt_cnt": 0, "mg_base_2m": 0.0, "upside_2m": 0.0},
        }

        for s in skus_base:
            cod = s["Codigo_Repuesto"]
            grp = s["Grupo_AB"]
            lv = live_map.get(cod, {})
            cots_lv = int(lv.get("cots_live") or 0)
            wins_lv = int(lv.get("wins_live") or 0)
            cumple_lv = int(lv.get("cumple_piso_cnt") or 0)
            mg_lv = float(lv.get("mg_ganado_live_usd") or 0.0)
            fuga_lv = float(lv.get("fuga_piso_usd") or 0.0)
            l_alt = int(lv.get("listas_alteradas_cnt") or 0)
            p_cot_lv = round(float(lv["p_cot_live"]), 2) if lv.get("p_cot_live") is not None else None

            win_lv_pct = round(wins_lv / cots_lv * 100.0, 1) if cots_lv > 0 else None
            adherencia_pct = round(cumple_lv / cots_lv * 100.0, 1) if cots_lv > 0 else None

            item = {
                **s,
                "cots_live": cots_lv,
                "wins_live": wins_lv,
                "win_live_pct": win_lv_pct,
                "p_cot_live": p_cot_lv,
                "adherencia_piso_pct": adherencia_pct,
                "mg_live_usd": round(mg_lv, 2),
                "fuga_live_usd": round(fuga_lv, 2),
                "listas_alteradas_cnt": l_alt,
            }
            skus_enriched.append(item)

            if grp in resumen_ab:
                acc = resumen_ab[grp]
                acc["skus"] += 1
                if cots_lv > 0:
                    acc["skus_activos"] += 1
                acc["cots_live"] += cots_lv
                acc["wins_live"] += wins_lv
                acc["cumple_cnt"] += cumple_lv
                acc["mg_live_usd"] += mg_lv
                acc["fuga_usd"] += fuga_lv
                acc["listas_alt_cnt"] += l_alt
                acc["mg_base_2m"] += float(s.get("Mg_Real_2m_USD") or 0.0)
                acc["upside_2m"] += float(s.get("Upside_2m_USD") or 0.0)

        for grp, acc in resumen_ab.items():
            c_tot = acc["cots_live"]
            acc["winrate_live_pct"] = round(acc["wins_live"] / c_tot * 100.0, 2) if c_tot > 0 else 0.0
            acc["adherencia_live_pct"] = round(acc["cumple_cnt"] / c_tot * 100.0, 2) if c_tot > 0 else 0.0
            acc["mg_live_usd"] = round(acc["mg_live_usd"], 2)
            acc["fuga_usd"] = round(acc["fuga_usd"], 2)
            acc["mg_base_2m"] = round(acc["mg_base_2m"], 2)
            acc["upside_2m"] = round(acc["upside_2m"], 2)

        skus_enriched.sort(key=lambda x: (x["cots_live"], x["Upside_2m_USD"]), reverse=True)

        # 2) Radar en vivo: Fugas evaluadas contra el Piso Dinamico por Tramo + Auditoria de Lista Alterada en ERP
        sql_alertas = f"""
            SELECT
                c.Nro_Cotizacion,
                c.NumeroDocumento_Cot,
                substr(CAST(c.Fecha_Cotizacion AS TEXT), 1, 16) AS Fecha_Hora,
                COALESCE(c.Asesor_Cotizo, c.Usuario_Creador, '') AS Asesor,
                COALESCE(c.Zona_Asesor, '') AS Zona,
                COALESCE(c.Cliente_RUC, '') AS Cliente_RUC,
                COALESCE(c.Cliente_Nombre, '') AS Cliente,
                TRIM(c.Codigo_Repuesto) AS Codigo_Repuesto,
                p.Descripcion_Repuesto,
                p.Linea_Producto,
                COALESCE(c.Cantidad_Cotizada, 0) AS Cantidad,
                CASE
                    WHEN COALESCE(c.Cantidad_Cotizada, 1) >= 10 THEN 'LOTE 10+u'
                    WHEN COALESCE(c.Cantidad_Cotizada, 1) >= 4 THEN 'LOTE 4-9u'
                    ELSE 'UNIT 1-3u'
                END AS Tramo_Volumen,
                ROUND(COALESCE(p.Precio_Lista_Ref, p.Precio_Lista), 2) AS Precio_Lista_Ref,
                ROUND(c.Precio_Base_USD, 2) AS Precio_Lista_ERP,
                CASE
                    WHEN c.Precio_Base_USD < (COALESCE(p.Precio_Lista_Ref, p.Precio_Lista) * 0.95) THEN 1
                    ELSE 0
                END AS Lista_Alterada,
                ROUND(COALESCE(p.Piso_ML_1_3, p.Nuevo_Piso_Sugerido), 2) AS Piso_Unitario,
                ROUND({piso_din_expr}, 2) AS Piso_Dinamico_ML,
                ROUND(c.Precio_Cotizado_Unit_USD, 2) AS Precio_Cotizado,
                ROUND(COALESCE(c.Costo_Ref_Unit_USD, p.Costo_Kardex_Ref, 0), 2) AS Costo_Kardex,
                ROUND(({piso_din_expr} - c.Precio_Cotizado_Unit_USD) * COALESCE(c.Cantidad_Cotizada, 0), 2) AS Fuga_Dinamica_USD,
                ROUND((COALESCE(p.Piso_ML_1_3, p.Nuevo_Piso_Sugerido) - c.Precio_Cotizado_Unit_USD) * COALESCE(c.Cantidad_Cotizada, 0), 2) AS Fuga_Bruta_Unit_USD,
                COALESCE(c.Estatus_Embudo, c.Estado_Cotizacion, '') AS Estatus
            FROM "{tabla_cot}" c
            INNER JOIN ml_piloto_ab_skus p
                ON TRIM(c.Codigo_Repuesto) = p.Codigo_Repuesto
            WHERE p.Grupo_AB = 'TRATAMIENTO'
              AND (
                  c.Precio_Cotizado_Unit_USD < ({piso_din_expr} * 0.995)
                  OR c.Precio_Base_USD < (COALESCE(p.Precio_Lista_Ref, p.Precio_Lista) * 0.95)
              )
              AND {where_sql}
            ORDER BY Fuga_Dinamica_USD DESC, c.Fecha_Cotizacion DESC
            LIMIT 150
        """
        alertas_fuga = [dict(r) for r in con.execute(sql_alertas, params).fetchall()]

        # 3) Auditoria global en el mes: SKUs (incluso fuera del piloto) donde Precio_Base_USD en ERP cayo >8% vs Lista Ref Historica
        sql_listas_erp = f"""
            SELECT
                TRIM(c.Codigo_Repuesto) AS Codigo_Repuesto,
                cat.Descripcion_Repuesto,
                cat.Linea_Producto,
                cat.Grupo_AB,
                COUNT(*) AS Lineas_Afectadas,
                ROUND(cat.Precio_Lista_Ref, 2) AS Lista_Historica_USD,
                ROUND(MIN(c.Precio_Base_USD), 2) AS Lista_Min_Detectada_ERP,
                ROUND(AVG(c.Precio_Cotizado_Unit_USD), 2) AS Precio_Cot_Prom_USD,
                ROUND(cat.Costo_Kardex_Ref, 2) AS Costo_Kardex_USD,
                ROUND((1.0 - MIN(c.Precio_Base_USD) / cat.Precio_Lista_Ref) * 100.0, 1) AS Erosion_Lista_Pct
            FROM "{tabla_cot}" c
            INNER JOIN ml_catalogo_skus cat
                ON TRIM(c.Codigo_Repuesto) = cat.Codigo_Repuesto
            WHERE cat.cots_hist >= 8
              AND c.Precio_Base_USD < (cat.Precio_Lista_Ref * 0.92)
              AND {where_sql}
            GROUP BY TRIM(c.Codigo_Repuesto)
            ORDER BY (cat.Precio_Lista_Ref - MIN(c.Precio_Base_USD)) * COUNT(*) DESC
            LIMIT 80
        """
        auditoria_listas = [dict(r) for r in con.execute(sql_listas_erp, params).fetchall()]

        dur_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {
            "ok": True,
            "query_ms": dur_ms,
            "periodo_activo": periodo_activo,
            "periodos_disponibles": periodos_disp,
            "modelo": meta,
            "resumen_ab": resumen_ab,
            "alertas_fuga": alertas_fuga,
            "auditoria_listas": auditoria_listas,
            "skus_piloto": skus_enriched,
            "elasticidad_lineas": lineas,
        }
    finally:
        con.close()


@router.get("/buscar-sku")
def buscar_sku_simulador(
    q: str = Query(default="", min_length=1),
    limit: int = Query(default=15, ge=1, le=40),
    _user: dict = Depends(require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL", "JEFE_ZONA")),
):
    q_clean = f"%{q.strip()}%"
    con = sqlite3.connect(settings.db_cache, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT Codigo_Repuesto, Descripcion_Repuesto, Linea_Producto, Marca, Grupo_AB,
                   Precio_Lista_Ref, Costo_Kardex_Ref, Piso_ML_1_3, Piso_ML_4_9, Piso_ML_10_Mas, cots_hist
            FROM ml_catalogo_skus
            WHERE Codigo_Repuesto LIKE ? OR Descripcion_Repuesto LIKE ?
            ORDER BY (CASE WHEN UPPER(Codigo_Repuesto) = UPPER(?) THEN 0 ELSE 1 END), cots_hist DESC
            LIMIT ?
            """,
            (q_clean, q_clean, q.strip(), limit),
        ).fetchall()
        return {"ok": True, "items": [dict(r) for r in rows]}
    finally:
        con.close()


@router.get("/buscar-cliente")
def buscar_cliente_simulador(
    q: str = Query(default="", min_length=1),
    limit: int = Query(default=15, ge=1, le=40),
    _user: dict = Depends(require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL", "JEFE_ZONA")),
):
    q_clean = f"%{q.strip()}%"
    con = sqlite3.connect(settings.db_cache, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            """
            SELECT Cliente_RUC, Cliente_Nombre, Segmento_ML, n_docs_cot, WinRate_Cli_Pct, Monto_Ganado_2026_USD, desc_prom_pct
            FROM ml_perfiles_clientes
            WHERE Cliente_RUC LIKE ? OR Cliente_Nombre LIKE ?
            ORDER BY Monto_Ganado_2026_USD DESC
            LIMIT ?
            """,
            (q_clean, q_clean, limit),
        ).fetchall()
        return {"ok": True, "items": [dict(r) for r in rows]}
    finally:
        con.close()


@router.post("/simular")
def simular_cotizacion_lote(
    req: SimulacionRequest,
    _user: dict = Depends(require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL", "JEFE_ZONA")),
):
    t0 = time.perf_counter()
    cod = (req.codigo_repuesto or "").strip()
    qty = max(1.0, float(req.cantidad or 1.0))
    ruc = (req.cliente_ruc or "").strip()

    con = sqlite3.connect(settings.db_cache, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        sku_row = con.execute(
            "SELECT * FROM ml_catalogo_skus WHERE UPPER(Codigo_Repuesto) = UPPER(?) LIMIT 1",
            (cod,),
        ).fetchone()
        if not sku_row:
            return {"ok": False, "error": f"SKU '{cod}' no encontrado en el catalogo analitico 2026."}
        sku = dict(sku_row)

        meta_row = con.execute("SELECT * FROM ml_modelo_metadata LIMIT 1").fetchone()
        prior = float(dict(meta_row).get("prior_winrate", 0.51)) if meta_row else 0.51

        cli = None
        if ruc:
            cli_row = con.execute(
                "SELECT * FROM ml_perfiles_clientes WHERE Cliente_RUC = ? LIMIT 1",
                (ruc,),
            ).fetchone()
            if cli_row:
                cli = dict(cli_row)

        p_lista = float(sku["Precio_Lista_Ref"])
        costo = float(sku["Costo_Kardex_Ref"])
        p_hist = float(sku["Precio_Cot_Hist"])
        sku_te = float(sku["sku_te"])
        cli_te = float(cli["cli_te"]) if cli else prior
        seg_cli = cli["Segmento_ML"] if cli else "CLIENTE_ESTANDAR"

        # Determinar piso dinamico aplicable segun cantidad y segmento cliente
        if qty >= 10:
            tramo_lbl = "LOTE FLOTA (10+ und)"
            piso_tramo = float(sku["Piso_ML_10_Mas"])
        elif qty >= 4:
            tramo_lbl = "LOTE MEDIO (4-9 und)"
            piso_tramo = float(sku["Piso_ML_4_9"])
        else:
            tramo_lbl = "UNITARIO / MOSTRADOR (1-3 und)"
            piso_tramo = float(sku["Piso_ML_1_3"])

        # Si es Flota Pareto A comprando volumen (>=4), se habilita un escalon corporativo adicional de 2%, respetando piso Kardex
        guardrail_kardex = round(costo * 1.12, 2)
        if seg_cli == "FLOTA_PARETO_A" and qty >= 4:
            piso_tramo = round(max(piso_tramo * 0.98, guardrail_kardex), 2)

        # Propension contextual base (combinando log-odds Bayesiano de Cliente, SKU y efecto de tamano de ticket)
        monto_base_lote = p_lista * qty
        penalidad_ticket = -0.11 * max(0.0, math.log1p(monto_base_lote) - math.log1p(150.0))
        bonus_cantidad = 0.08 * math.log1p(qty)
        offset_ctx = (
            0.65 * _logit(cli_te)
            + 0.35 * _logit(sku_te)
            + penalidad_ticket
            + bonus_cantidad
        )

        # Elasticidad efectiva ajustada por volumen y perfil del comprador
        beta_base = float(sku["Beta_Linea"])
        if beta_base >= -0.35:
            beta_base = -1.024
        mult_sens_vol = 1.0 + 0.14 * math.log(qty) + (0.15 if seg_cli == "FLOTA_PARETO_A" else 0.0)
        beta_eff = beta_base * mult_sens_vol

        # Grilla continua de evaluacion desde Costo*1.08 hasta Lista*1.05
        p_min_grid = max(round(costo * 1.06, 2), round(p_lista * 0.55, 2))
        p_max_grid = round(max(p_lista * 1.04, p_hist * 1.05), 2)
        if p_min_grid >= p_max_grid:
            p_min_grid = round(costo * 1.02, 2)
            p_max_grid = round(max(costo * 1.35, p_lista), 2)

        n_pts = 35
        step = (p_max_grid - p_min_grid) / (n_pts - 1)
        curva = []
        best_pt = None

        for i in range(n_pts):
            p_c = round(p_min_grid + i * step, 2)
            log_r = math.log(max(p_c / max(p_lista, 0.01), 0.25))
            prob = _expit(offset_ctx + beta_eff * log_r)
            mg_unit = p_c - costo
            mg_pct = (mg_unit / p_c * 100.0) if p_c > 0 else 0.0
            util_esp = prob * mg_unit * qty
            util_fac = mg_unit * qty
            pt = {
                "precio_unit": p_c,
                "desc_vs_lista_pct": round((1.0 - p_c / p_lista) * 100.0, 1),
                "prob_cierre_pct": round(prob * 100.0, 1),
                "margen_kardex_pct": round(mg_pct, 1),
                "utilidad_esperada_usd": round(util_esp, 2),
                "utilidad_si_cierra_usd": round(util_fac, 2),
            }
            curva.append(pt)
            # El optimo comercial busca maxima utilidad esperada respetando el piso dinamico del tramo (y tope Lista)
            if p_c >= piso_tramo and p_c <= round(p_lista * 1.01, 2):
                if (best_pt is None) or (pt["utilidad_esperada_usd"] > best_pt["utilidad_esperada_usd"]):
                    best_pt = pt

        if best_pt is None:
            # Respaldo: evaluar exactamente en el piso_tramo
            p_c = piso_tramo
            prob = _expit(offset_ctx + beta_eff * math.log(max(p_c / max(p_lista, 0.01), 0.25)))
            best_pt = {
                "precio_unit": round(p_c, 2),
                "desc_vs_lista_pct": round((1.0 - p_c / p_lista) * 100.0, 1),
                "prob_cierre_pct": round(prob * 100.0, 1),
                "margen_kardex_pct": round((p_c - costo) / p_c * 100.0, 1) if p_c > 0 else 0.0,
                "utilidad_esperada_usd": round(prob * (p_c - costo) * qty, 2),
                "utilidad_si_cierra_usd": round((p_c - costo) * qty, 2),
            }

        # Evaluar precio propuesto por el asesor/usuario (si lo envio)
        p_prop = float(req.precio_propuesto_usd) if (req.precio_propuesto_usd and req.precio_propuesto_usd > 0) else best_pt["precio_unit"]
        prob_prop = _expit(offset_ctx + beta_eff * math.log(max(p_prop / max(p_lista, 0.01), 0.25)))
        eval_prop = {
            "precio_unit": round(p_prop, 2),
            "desc_vs_lista_pct": round((1.0 - p_prop / p_lista) * 100.0, 1),
            "prob_cierre_pct": round(prob_prop * 100.0, 1),
            "margen_kardex_pct": round((p_prop - costo) / p_prop * 100.0, 1) if p_prop > 0 else 0.0,
            "utilidad_esperada_usd": round(prob_prop * (p_prop - costo) * qty, 2),
            "utilidad_si_cierra_usd": round((p_prop - costo) * qty, 2),
            "diferencia_vs_optimo_usd": round((p_prop - best_pt["precio_unit"]) * qty, 2),
            "diferencia_vs_piso_tramo_usd": round((p_prop - piso_tramo) * qty, 2),
        }

        if p_prop < guardrail_kardex:
            semaforo = "RECHAZAR_RIESGO_KARDEX"
            mensaje = f"Precio debajo del umbral critico de costo Kardex (${guardrail_kardex:.2f}). Destruye rentabilidad."
        elif p_prop < piso_tramo * 0.995:
            fuga_lote = (piso_tramo - p_prop) * qty
            semaforo = "REQUIERE_APROBACION_GERENCIA"
            mensaje = f"Debajo del Piso ML para {tramo_lbl} (${piso_tramo:.2f}). Deja ${fuga_lote:,.2f} sobre la mesa en las {qty:g} und."
        else:
            semaforo = "APROBADO_AUTONOMO"
            mensaje = f"Dentro de banda optima para {tramo_lbl}. Maximiza captura de margen sin comprometer cierre."

        return {
            "ok": True,
            "sim_ms": round((time.perf_counter() - t0) * 1000, 1),
            "sku": sku,
            "cliente": cli or {
                "Cliente_RUC": ruc or "MOSTRADOR",
                "Cliente_Nombre": "Cliente Estandar / Sin Historial Previo",
                "Segmento_ML": seg_cli,
                "WinRate_Cli_Pct": round(prior * 100.0, 1),
                "n_docs_cot": 0,
            },
            "parametros_lote": {
                "cantidad": qty,
                "tramo_aplicado": tramo_lbl,
                "piso_dinamico_lote_usd": piso_tramo,
                "guardrail_kardex_usd": guardrail_kardex,
                "elasticidad_efectiva": round(beta_eff, 2),
            },
            "optimo_ml": best_pt,
            "evaluacion_propuesta": eval_prop,
            "decision": {"semaforo": semaforo, "mensaje": mensaje},
            "curva": curva,
        }
    finally:
        con.close()
'''
    with open(router_path, "w", encoding="utf-8") as fh:
        fh.write(router_code)
    print(f"[OK] Router v2 actualizado: {router_path}")


def actualizar_vista_y_js_v2():
    view_path = os.path.join("app_embudo", "templates", "views", "_ml_pricing.html")
    html_code = '''<!-- VISTA PRICING ML & PILOTO A/B EN TIEMPO REAL v2 -->
<div id="vista-mlpricing" class="hidden space-y-4">
  <!-- Cabecera ejecutiva -->
  <div class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm flex flex-wrap items-center justify-between gap-3">
    <div>
      <div class="flex items-center gap-2.5 flex-wrap">
        <h2 class="text-base font-extrabold text-slate-900 tracking-tight">Motor Hibrido de Elasticidad, Escalas por Volumen &amp; Simulador en Vivo</h2>
        <span id="ml-badge-version" class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-50 text-emerald-800 border border-emerald-200">v2 Dinamico por Lote + Kardex</span>
        <span id="ml-badge-ms" class="px-2 py-0.5 rounded-full text-[10px] font-mono bg-slate-100 text-slate-600">-- ms</span>
      </div>
      <p class="text-xs text-slate-500 mt-0.5">
        Telemetria causal en vivo sobre <strong id="ml-lbl-periodo" class="text-slate-800">--</strong> con pisos escalonados (<code>1-3u</code>, <code>4-9u</code>, <code>10+u</code>) y detector de listas rebajadas en Spring ERP.
      </p>
    </div>
    <div class="flex items-center gap-2">
      <button type="button" onclick="cambiarSubtabML('simulador')" class="px-3 py-1.5 rounded-lg text-xs font-bold bg-brand-teal text-white hover:opacity-90 transition">
        Abrir Calculadora Pre-Envio
      </button>
      <button type="button" onclick="cargarMLPricingRealtime(true)" class="px-3 py-1.5 rounded-lg text-xs font-bold bg-brand-dark text-white hover:bg-slate-800 transition">
        Actualizar en Vivo
      </button>
    </div>
  </div>

  <!-- Tarjetas KPI superiores -->
  <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-3">
    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase tracking-wider text-slate-400">Calidad Predictiva (OOT / Test)</p>
      <p id="ml-kpi-auc" class="text-2xl font-extrabold text-slate-900 mt-1 tabular-nums">0.7433</p>
      <p id="ml-kpi-beta" class="text-xs text-slate-500 mt-1 tabular-nums">Brier: 0.2031 &middot; Beta: -1.02 (z=-8.02)</p>
    </div>

    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase tracking-wider text-slate-400">Upside Base Modelo (2m)</p>
      <p id="ml-kpi-upside" class="text-2xl font-extrabold text-emerald-700 mt-1 tabular-nums">+$41,964</p>
      <p class="text-xs text-slate-500 mt-1 tabular-nums">+4.82% disciplina descuentos (&le;$5k)</p>
    </div>

    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase tracking-wider text-slate-400">Tratamiento vs Control (Vivo)</p>
      <p id="ml-kpi-ab-win" class="text-2xl font-extrabold text-brand-teal mt-1 tabular-nums">--% vs --%</p>
      <p id="ml-kpi-ab-cots" class="text-xs text-slate-500 mt-1 tabular-nums">Lineas mes: -- Trat / -- Ctrl</p>
    </div>

    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase tracking-wider text-slate-400">Adherencia Piso Dinamico</p>
      <p id="ml-kpi-adherencia" class="text-2xl font-extrabold text-slate-900 mt-1 tabular-nums">--%</p>
      <p id="ml-kpi-mg-trat" class="text-xs text-slate-500 mt-1 tabular-nums">Margen real capturado: $0</p>
    </div>

    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase tracking-wider text-rose-700">Fuga Ajustada por Lote</p>
      <p id="ml-kpi-fuga" class="text-2xl font-extrabold text-rose-700 mt-1 tabular-nums">$0</p>
      <p id="ml-kpi-fuga-cnt" class="text-xs text-slate-500 mt-1 tabular-nums">0 alertas / 0 listas alteradas</p>
    </div>
  </div>

  <!-- Comparativa directa Grupo Tratamiento vs Grupo Control -->
  <div class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
    <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
      <div>
        <h3 class="text-xs font-bold uppercase tracking-wide text-slate-900">Telemetria del Experimento Controlado A/B (Evaluada con Escalas por Cantidad)</h3>
        <p class="text-[11px] text-slate-500">El cumplimiento del piso ML respeta automaticamente compras por lote (<code>1-3u</code>, <code>4-9u</code>, <code>10+u</code>) y audita si la Lista Base del ERP fue rebajada.</p>
      </div>
    </div>
    <div class="overflow-x-auto border border-slate-200 rounded-lg">
      <table data-export-name="Resumen_Piloto_AB_Vivo" class="w-full text-xs text-left border-collapse">
        <thead class="bg-slate-50 text-slate-600 uppercase text-[10px] border-b border-slate-200">
          <tr>
            <th class="px-3 py-2">Grupo Experimental</th>
            <th class="px-3 py-2">Politica Comercial</th>
            <th class="px-3 py-2 text-right">SKUs</th>
            <th class="px-3 py-2 text-right">Activos Mes</th>
            <th class="px-3 py-2 text-right">Lineas Vivo</th>
            <th class="px-3 py-2 text-right">Ganadas Vivo</th>
            <th class="px-3 py-2 text-right">WinRate Vivo %</th>
            <th class="px-3 py-2 text-right">Cumple Piso Lote %</th>
            <th class="px-3 py-2 text-right">Listas ERP Rebajadas</th>
            <th class="px-3 py-2 text-right">Margen Ganado Vivo</th>
          </tr>
        </thead>
        <tbody id="ml-tbody-ab-resumen" class="divide-y divide-slate-100 tabular-nums"></tbody>
      </table>
    </div>
  </div>

  <!-- Sub-navegacion de 5 paneles -->
  <div class="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
    <div class="px-4 pt-3 pb-2 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 bg-slate-50">
      <div class="flex flex-wrap items-center gap-1.5">
        <button type="button" id="ml-subtab-fugas" onclick="cambiarSubtabML('fugas')" class="px-3 py-1.5 rounded-lg text-xs font-bold bg-brand-dark text-white">
          Radar Fugas por Lote (<span id="ml-cnt-fugas">0</span>)
        </button>
        <button type="button" id="ml-subtab-simulador" onclick="cambiarSubtabML('simulador')" class="px-3 py-1.5 rounded-lg text-xs font-bold bg-white text-slate-700 border border-slate-200 hover:bg-slate-100">
          Calculadora Pre-Envio (Simulador Vivo)
        </button>
        <button type="button" id="ml-subtab-listas" onclick="cambiarSubtabML('listas')" class="px-3 py-1.5 rounded-lg text-xs font-bold bg-white text-slate-700 border border-slate-200 hover:bg-slate-100">
          Auditoria Lista ERP Alterada (<span id="ml-cnt-listas">0</span>)
        </button>
        <button type="button" id="ml-subtab-skus" onclick="cambiarSubtabML('skus')" class="px-3 py-1.5 rounded-lg text-xs font-bold bg-white text-slate-700 border border-slate-200 hover:bg-slate-100">
          72 SKUs y Escalas (1-3 / 4-9 / 10+)
        </button>
        <button type="button" id="ml-subtab-lineas" onclick="cambiarSubtabML('lineas')" class="px-3 py-1.5 rounded-lg text-xs font-bold bg-white text-slate-700 border border-slate-200 hover:bg-slate-100">
          Elasticidad por Linea (15)
        </button>
      </div>

      <div id="ml-filtros-skus" class="hidden flex items-center gap-2">
        <select id="ml-sel-grupo" onchange="renderTablaSKUsML()" class="border border-slate-300 rounded-lg px-2.5 py-1 text-xs bg-white text-slate-700">
          <option value="">Ambos Grupos (72)</option>
          <option value="TRATAMIENTO">Solo TRATAMIENTO (36)</option>
          <option value="CONTROL">Solo CONTROL (36)</option>
        </select>
        <input id="ml-inp-buscar" oninput="renderTablaSKUsML()" type="text" placeholder="Buscar SKU, descripcion o linea..." class="border border-slate-300 rounded-lg px-2.5 py-1 text-xs w-56 bg-white text-slate-800" />
      </div>
    </div>

    <!-- PANEL 1: Radar de Fugas con Piso Dinamico + Flag de Lista Alterada + Boton Simular -->
    <div id="ml-pane-fugas" class="p-4">
      <p class="text-xs text-slate-500 mb-2.5">
        Cada linea se audita contra el <strong>Piso Dinamico ML de su tramo de volumen</strong> (<code>1-3u</code>, <code>4-9u</code> o <code>10+u</code>). Si el <strong>Precio Base del ERP</strong> fue rebajado frente a la Lista Historica, se marca <span class="px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 font-bold text-[10px]">LISTA REBAJADA</span>. Haz clic en <strong>Simular</strong> para cargar ese caso exacto en la calculadora.
      </p>
      <div class="overflow-x-auto border border-slate-200 rounded-lg max-h-[480px]">
        <table data-export-name="Radar_Fugas_Dinamico_ML" class="w-full text-xs text-left border-collapse">
          <thead class="bg-slate-50 text-slate-600 uppercase text-[10px] border-b border-slate-200 sticky top-0 z-10">
            <tr>
              <th class="px-2 py-2">Cotizacion</th>
              <th class="px-2 py-2">Fecha</th>
              <th class="px-2 py-2">Asesor</th>
              <th class="px-2 py-2">Cliente</th>
              <th class="px-2 py-2">SKU</th>
              <th class="px-2 py-2 text-right">Cant / Tramo</th>
              <th class="px-2 py-2 text-right">Lista Ref vs ERP</th>
              <th class="px-2 py-2 text-right">Piso Lote ML</th>
              <th class="px-2 py-2 text-right">P. Cotizado</th>
              <th class="px-2 py-2 text-right">Fuga Neta Lote</th>
              <th class="px-2 py-2">Estatus</th>
              <th class="px-2 py-2 text-center">Accion</th>
            </tr>
          </thead>
          <tbody id="ml-tbody-fugas" class="divide-y divide-slate-100 tabular-nums"></tbody>
        </table>
      </div>
    </div>

    <!-- PANEL 2: Calculadora / Simulador Pre-Envio en Tiempo Real -->
    <div id="ml-pane-simulador" class="hidden p-4 space-y-4">
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <!-- Formulario de entrada con autocompletado -->
        <div class="lg:col-span-4 bg-slate-50 rounded-xl border border-slate-200 p-4 space-y-3">
          <div>
            <h4 class="text-xs font-extrabold uppercase tracking-wide text-slate-900">Parametros de la Cotizacion</h4>
            <p class="text-[11px] text-slate-500">Calcula el precio optimo segun elasticidad de linea, volumen del pedido y perfil historico del cliente.</p>
          </div>

          <div class="relative">
            <label class="block text-[11px] font-bold text-slate-700 mb-1">1. Codigo o Descripcion del Repuesto (SKU)</label>
            <input id="sim-inp-sku" type="text" autocomplete="off" value="DZ9X259190121" oninput="buscarAutocompleteSKU(this.value)" placeholder="Ej: DZ9X259190121 o RLTB75W80..." class="w-full border border-slate-300 rounded-lg px-3 py-1.5 text-xs font-mono bg-white text-slate-900" />
            <div id="sim-dd-sku" class="hidden absolute left-0 right-0 mt-1 bg-white border border-slate-200 rounded-lg shadow-lg max-h-52 overflow-y-auto z-30 text-xs"></div>
          </div>

          <div class="relative">
            <label class="block text-[11px] font-bold text-slate-700 mb-1">2. Cliente (RUC o Razon Social - Opcional)</label>
            <input id="sim-inp-cli" type="text" autocomplete="off" oninput="buscarAutocompleteCliente(this.value)" placeholder="Buscar flota o cliente (vacio = Mostrador)..." class="w-full border border-slate-300 rounded-lg px-3 py-1.5 text-xs bg-white text-slate-900" />
            <input id="sim-hid-ruc" type="hidden" value="" />
            <div id="sim-dd-cli" class="hidden absolute left-0 right-0 mt-1 bg-white border border-slate-200 rounded-lg shadow-lg max-h-52 overflow-y-auto z-30 text-xs"></div>
          </div>

          <div class="grid grid-cols-2 gap-2.5">
            <div>
              <label class="block text-[11px] font-bold text-slate-700 mb-1">3. Cantidad (Und)</label>
              <input id="sim-inp-qty" type="number" min="1" step="1" value="20" class="w-full border border-slate-300 rounded-lg px-3 py-1.5 text-xs font-bold bg-white text-slate-900 tabular-nums" />
            </div>
            <div>
              <label class="block text-[11px] font-bold text-slate-700 mb-1">4. Precio Propuesto USD</label>
              <input id="sim-inp-precio" type="number" min="0" step="0.01" value="57.47" placeholder="Opcional..." class="w-full border border-slate-300 rounded-lg px-3 py-1.5 text-xs font-bold bg-white text-slate-900 tabular-nums" />
            </div>
          </div>

          <div class="pt-1 flex items-center gap-2">
            <button type="button" onclick="ejecutarSimulacionML()" class="flex-1 px-3 py-2 rounded-lg text-xs font-extrabold bg-brand-teal text-white hover:opacity-90 transition">
              Calcular Curva y Optimo ML
            </button>
            <button type="button" onclick="limpiarClienteSimulador()" class="px-2.5 py-2 rounded-lg text-xs font-semibold bg-white border border-slate-300 text-slate-600 hover:bg-slate-100">
              Reset Cli
            </button>
          </div>

          <!-- Semaforo de decision -->
          <div id="sim-box-decision" class="rounded-lg border p-3 text-xs bg-white border-slate-200">
            <p class="font-bold text-slate-700">Listo para simular</p>
            <p class="text-[11px] text-slate-500 mt-0.5">Presiona "Calcular Curva y Optimo ML" para evaluar el lote.</p>
          </div>
        </div>

        <!-- Resultado numerico + Curva Chart.js -->
        <div class="lg:col-span-8 space-y-3">
          <div class="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
            <div class="bg-white rounded-xl border border-slate-200 p-3">
              <p class="text-[10px] font-bold uppercase text-slate-400">Lista Ref / Costo Kardex</p>
              <p id="sim-res-lista" class="text-base font-extrabold text-slate-900 mt-0.5 tabular-nums">-- / --</p>
              <p id="sim-res-sku-desc" class="text-[10px] text-slate-500 truncate mt-0.5">--</p>
            </div>
            <div class="bg-white rounded-xl border border-slate-200 p-3">
              <p class="text-[10px] font-bold uppercase text-slate-400">Piso ML para este Lote</p>
              <p id="sim-res-piso" class="text-base font-extrabold text-amber-700 mt-0.5 tabular-nums">--</p>
              <p id="sim-res-tramo" class="text-[10px] text-slate-500 truncate mt-0.5">--</p>
            </div>
            <div class="bg-emerald-50/60 rounded-xl border border-emerald-200 p-3">
              <p class="text-[10px] font-bold uppercase text-emerald-800">Precio Optimo ML (Max Util)</p>
              <p id="sim-res-opt" class="text-lg font-extrabold text-emerald-700 mt-0.5 tabular-nums">--</p>
              <p id="sim-res-opt-sub" class="text-[10px] text-emerald-800 mt-0.5 tabular-nums">Win esp: --% &middot; Util esp: --</p>
            </div>
            <div class="bg-white rounded-xl border border-slate-200 p-3">
              <p class="text-[10px] font-bold uppercase text-slate-400">Tu Precio Propuesto</p>
              <p id="sim-res-prop" class="text-lg font-extrabold text-slate-900 mt-0.5 tabular-nums">--</p>
              <p id="sim-res-prop-sub" class="text-[10px] text-slate-500 mt-0.5 tabular-nums">Brecha lote: --</p>
            </div>
          </div>

          <div class="bg-white rounded-xl border border-slate-200 p-3.5">
            <div class="flex flex-wrap items-center justify-between gap-2 mb-2">
              <h4 class="text-xs font-bold text-slate-900">Curva de Utilidad Bruta Esperada USD vs Probabilidad de Cierre (%)</h4>
              <span id="sim-res-cli-badge" class="text-[11px] font-semibold text-slate-500">--</span>
            </div>
            <div class="h-[260px] w-full">
              <canvas id="chart-ml-simulador"></canvas>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- PANEL 3: Auditoria de Tarifario / Listas Alteradas en Spring ERP -->
    <div id="ml-pane-listas" class="hidden p-4">
      <p class="text-xs text-slate-500 mb-2.5">
        SKUs cotizados en el periodo cuyo <strong>Precio Base USD en Spring ERP</strong> cayo mas de <strong>8%</strong> frente a la Lista de Referencia Historica 2026 (lo que oculta descuentos reales en reportes convencionales, como en <code>DZ9X259190121</code>).
      </p>
      <div class="overflow-x-auto border border-slate-200 rounded-lg max-h-[480px]">
        <table data-export-name="Auditoria_Listas_Rebajadas_ERP" class="w-full text-xs text-left border-collapse">
          <thead class="bg-slate-50 text-slate-600 uppercase text-[10px] border-b border-slate-200 sticky top-0 z-10">
            <tr>
              <th class="px-3 py-2">SKU</th>
              <th class="px-3 py-2">Descripcion</th>
              <th class="px-3 py-2">Linea</th>
              <th class="px-3 py-2">Grupo Piloto</th>
              <th class="px-3 py-2 text-right">Lineas Mes</th>
              <th class="px-3 py-2 text-right">Lista Historica Ref</th>
              <th class="px-3 py-2 text-right">Lista Min Detectada ERP</th>
              <th class="px-3 py-2 text-right">Erosion Lista %</th>
              <th class="px-3 py-2 text-right">P. Cotizado Prom</th>
              <th class="px-3 py-2 text-right">Costo Kardex</th>
              <th class="px-3 py-2 text-center">Simular</th>
            </tr>
          </thead>
          <tbody id="ml-tbody-listas" class="divide-y divide-slate-100 tabular-nums"></tbody>
        </table>
      </div>
    </div>

    <!-- PANEL 4: 72 SKUs del Piloto con los 3 Tramos de Cantidad -->
    <div id="ml-pane-skus" class="hidden p-4">
      <div class="overflow-x-auto border border-slate-200 rounded-lg max-h-[500px]">
        <table data-export-name="Piloto_AB_72_SKUs_Escalas" class="w-full text-xs text-left border-collapse">
          <thead class="bg-slate-50 text-slate-600 uppercase text-[10px] border-b border-slate-200 sticky top-0 z-10">
            <tr>
              <th class="px-2 py-2">Grupo A/B</th>
              <th class="px-2 py-2">SKU</th>
              <th class="px-2 py-2">Descripcion</th>
              <th class="px-2 py-2">Linea</th>
              <th class="px-2 py-2 text-right">Lista Ref</th>
              <th class="px-2 py-2 text-right">Costo Kardex</th>
              <th class="px-2 py-2 text-right bg-emerald-50/70">Piso 1-3u</th>
              <th class="px-2 py-2 text-right bg-sky-50/70">Piso 4-9u</th>
              <th class="px-2 py-2 text-right bg-indigo-50/70">Piso 10+u</th>
              <th class="px-2 py-2 text-right">Cots Vivo</th>
              <th class="px-2 py-2 text-right">P. Cot Vivo</th>
              <th class="px-2 py-2 text-right">Win Vivo %</th>
              <th class="px-2 py-2 text-right">Adherencia %</th>
              <th class="px-2 py-2 text-right">Mg Vivo USD</th>
            </tr>
          </thead>
          <tbody id="ml-tbody-skus" class="divide-y divide-slate-100 tabular-nums"></tbody>
        </table>
      </div>
    </div>

    <!-- PANEL 5: Curvas de Elasticidad por Linea -->
    <div id="ml-pane-lineas" class="hidden p-4">
      <div class="overflow-x-auto border border-slate-200 rounded-lg">
        <table data-export-name="Elasticidad_Lineas_ML" class="w-full text-xs text-left border-collapse">
          <thead class="bg-slate-50 text-slate-600 uppercase text-[10px] border-b border-slate-200">
            <tr>
              <th class="px-3 py-2">Linea de Producto</th>
              <th class="px-3 py-2 text-right">Muestra OOT</th>
              <th class="px-3 py-2 text-right">WinRate Base %</th>
              <th class="px-3 py-2 text-right">Margen Base %</th>
              <th class="px-3 py-2 text-right">Beta Log(P/Lista)</th>
              <th class="px-3 py-2 text-right">Error Est. (SE)</th>
              <th class="px-3 py-2 text-right">Estadistico z</th>
              <th class="px-3 py-2 text-right">Elasticidad</th>
              <th class="px-3 py-2 text-right">Indice Lerner</th>
              <th class="px-3 py-2">Guardrail / Estado</th>
              <th class="px-3 py-2 text-right">Delta P Sug. %</th>
              <th class="px-3 py-2 text-right">Upside 2m USD</th>
            </tr>
          </thead>
          <tbody id="ml-tbody-lineas" class="divide-y divide-slate-100 tabular-nums"></tbody>
        </table>
      </div>
    </div>
  </div>
</div>
'''
    with open(view_path, "w", encoding="utf-8") as fh:
        fh.write(html_code)
    print(f"[OK] Vista HTML v2 actualizada: {view_path}")

    js_path = os.path.join("app_embudo", "static", "js", "ml_pricing.js")
    js_code = '''let _mlDataCache = null;
let _mlSubtabActiva = 'fugas';
let _mlAbortCtrl = null;
let _mlChartSim = null;
let _simSkuTimer = null;
let _simCliTimer = null;

function cambiarSubtabML(tab) {
  _mlSubtabActiva = tab;
  const tabs = ['fugas', 'simulador', 'listas', 'skus', 'lineas'];
  const clsOn = 'px-3 py-1.5 rounded-lg text-xs font-bold bg-brand-dark text-white';
  const clsOff = 'px-3 py-1.5 rounded-lg text-xs font-bold bg-white text-slate-700 border border-slate-200 hover:bg-slate-100';

  tabs.forEach(t => {
    const btn = document.getElementById('ml-subtab-' + t);
    const pane = document.getElementById('ml-pane-' + t);
    if (btn) btn.className = (t === tab) ? clsOn : clsOff;
    if (pane) pane.classList.toggle('hidden', t !== tab);
  });

  const boxFiltros = document.getElementById('ml-filtros-skus');
  if (boxFiltros) boxFiltros.classList.toggle('hidden', tab !== 'skus');

  if (tab === 'simulador' && !_mlChartSim) {
    ejecutarSimulacionML();
  }
}

function _badgeEstadoML(est) {
  if (est === 'OPTIMIZABLE') {
    return '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800">OPTIMIZABLE</span>';
  }
  if (est === 'CONGELAR_ENDOG') {
    return '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-800">CONGELAR (ENDOGENEIDAD)</span>';
  }
  return '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-slate-200 text-slate-700">CONGELAR (NO SIGNIF.)</span>';
}

async function cargarMLPricingRealtime() {
  if (_mlAbortCtrl) _mlAbortCtrl.abort();
  _mlAbortCtrl = new AbortController();

  const qs = new URLSearchParams();
  const elPer = document.getElementById('f-periodo');
  const elUbi = document.getElementById('f-ubi');
  const elZona = document.getElementById('f-zona');
  const elAse = document.getElementById('f-asesor');

  if (elPer && elPer.value) qs.set('periodo', elPer.value);
  if (elUbi && elUbi.value) qs.set('ubi', elUbi.value);
  if (elZona && elZona.value) qs.set('zona', elZona.value);
  if (elAse && elAse.value) qs.set('asesor', elAse.value);
  if (typeof fechaFiltro !== 'undefined' && fechaFiltro) qs.set('dia', fechaFiltro);
  qs.set('reglas', (typeof aplicarReglas !== 'undefined' && !aplicarReglas) ? '0' : '1');

  try {
    const res = await fetch('/api/ml-pricing/realtime?' + qs.toString(), { signal: _mlAbortCtrl.signal });
    if (!res.ok) return;
    const data = await res.json();
    if (!data.ok) return;
    _mlDataCache = data;
    renderVistaMLPricing(data);
  } catch (err) {
    if (err && err.name === 'AbortError') return;
    console.error('Error cargando ML Pricing v2:', err);
  }
}

function cargarCasoEnSimulador(sku, ruc, nombreCli, cant, precioCot) {
  document.getElementById('sim-inp-sku').value = sku || '';
  document.getElementById('sim-hid-ruc').value = ruc || '';
  document.getElementById('sim-inp-cli').value = nombreCli ? `${nombreCli} (${ruc})` : '';
  document.getElementById('sim-inp-qty').value = Math.max(1, Number(cant || 1));
  document.getElementById('sim-inp-precio').value = Number(precioCot || 0).toFixed(2);
  cambiarSubtabML('simulador');
  ejecutarSimulacionML();
}

function limpiarClienteSimulador() {
  document.getElementById('sim-hid-ruc').value = '';
  document.getElementById('sim-inp-cli').value = '';
  ejecutarSimulacionML();
}

function renderVistaMLPricing(d) {
  const m = d.modelo || {};
  const ab = d.resumen_ab || {};
  const tr = ab.TRATAMIENTO || {};
  const ct = ab.CONTROL || {};

  const elPer = document.getElementById('ml-lbl-periodo');
  if (elPer) elPer.textContent = d.periodo_activo || '--';
  const elMs = document.getElementById('ml-badge-ms');
  if (elMs) elMs.textContent = (d.query_ms ?? '--') + ' ms';

  document.getElementById('ml-kpi-auc').textContent = Number(m.auc_test || 0.7433).toFixed(4);
  document.getElementById('ml-kpi-beta').textContent = `Brier: ${Number(m.brier_test || 0.2031).toFixed(4)} · Beta: ${Number(m.beta_global || -1.024).toFixed(2)} (z=${Number(m.z_global || -8.02).toFixed(2)})`;
  document.getElementById('ml-kpi-upside').textContent = '+' + fmtUSD0(m.upside_2m_usd || 41964);

  const wTr = tr.cots_live > 0 ? tr.winrate_live_pct.toFixed(1) + '%' : 'S/M';
  const wCt = ct.cots_live > 0 ? ct.winrate_live_pct.toFixed(1) + '%' : 'S/M';
  document.getElementById('ml-kpi-ab-win').textContent = `${wTr} vs ${wCt}`;
  document.getElementById('ml-kpi-ab-cots').textContent = `Lineas mes: ${fmtInt(tr.cots_live || 0)} Trat / ${fmtInt(ct.cots_live || 0)} Ctrl`;

  const adh = tr.cots_live > 0 ? tr.adherencia_live_pct.toFixed(1) + '%' : 'Sin cots';
  document.getElementById('ml-kpi-adherencia').textContent = adh;
  document.getElementById('ml-kpi-mg-trat').textContent = `Margen real capturado: ${fmtUSD0(tr.mg_live_usd || 0)}`;

  const fugas = d.alertas_fuga || [];
  const listasAlt = d.auditoria_listas || [];
  document.getElementById('ml-kpi-fuga').textContent = fmtUSD(tr.fuga_usd || 0);
  document.getElementById('ml-kpi-fuga-cnt').textContent = `${fmtInt(fugas.length)} alertas · ${fmtInt(listasAlt.length)} SKUs lista rebajada`;
  document.getElementById('ml-cnt-fugas').textContent = fmtInt(fugas.length);
  document.getElementById('ml-cnt-listas').textContent = fmtInt(listasAlt.length);

  // Tabla comparativa A/B
  const tbResumen = document.getElementById('ml-tbody-ab-resumen');
  tbResumen.innerHTML = [
    { g: 'TRATAMIENTO', pol: 'Piso dinamico por lote (1-3 / 4-9 / 10+)', r: tr, badge: 'bg-emerald-100 text-emerald-800' },
    { g: 'CONTROL', pol: 'Mantener politica actual (Testigo)', r: ct, badge: 'bg-slate-200 text-slate-800' }
  ].map(x => `
    <tr class="hover:bg-slate-50">
      <td class="px-3 py-2.5"><span class="px-2 py-0.5 rounded text-[11px] font-bold ${x.badge}">${x.g}</span></td>
      <td class="px-3 py-2.5 text-slate-600">${escHtml(x.pol)}</td>
      <td class="px-3 py-2.5 text-right font-semibold">${fmtInt(x.r.skus || 0)}</td>
      <td class="px-3 py-2.5 text-right">${fmtInt(x.r.skus_activos || 0)}</td>
      <td class="px-3 py-2.5 text-right font-bold text-slate-900">${fmtInt(x.r.cots_live || 0)}</td>
      <td class="px-3 py-2.5 text-right text-emerald-700 font-semibold">${fmtInt(x.r.wins_live || 0)}</td>
      <td class="px-3 py-2.5 text-right font-bold">${x.r.cots_live > 0 ? x.r.winrate_live_pct.toFixed(1) + '%' : '--'}</td>
      <td class="px-3 py-2.5 text-right font-semibold ${x.g === 'TRATAMIENTO' && x.r.adherencia_live_pct < 70 ? 'text-amber-700' : 'text-emerald-700'}">
        ${x.r.cots_live > 0 ? x.r.adherencia_live_pct.toFixed(1) + '%' : '--'}
      </td>
      <td class="px-3 py-2.5 text-right font-bold ${(x.r.listas_alt_cnt || 0) > 0 ? 'text-amber-700' : 'text-slate-400'}">${fmtInt(x.r.listas_alt_cnt || 0)}</td>
      <td class="px-3 py-2.5 text-right font-extrabold text-emerald-700">${fmtUSD(x.r.mg_live_usd || 0)}</td>
    </tr>
  `).join('');

  // Panel 1: Fugas ajustadas por tramo de lote
  const tbFugas = document.getElementById('ml-tbody-fugas');
  if (!fugas.length) {
    tbFugas.innerHTML = '<tr><td colspan="12" class="px-3 py-8 text-center text-slate-400">Sin fugas ni listas alteradas detectadas en este corte.</td></tr>';
  } else {
    tbFugas.innerHTML = fugas.map(f => {
      const tagTramo = f.Cantidad >= 10
        ? '<span class="px-1.5 py-0.5 rounded bg-indigo-100 text-indigo-800 text-[9px] font-bold">10+u</span>'
        : (f.Cantidad >= 4 ? '<span class="px-1.5 py-0.5 rounded bg-sky-100 text-sky-800 text-[9px] font-bold">4-9u</span>' : '<span class="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 text-[9px] font-semibold">1-3u</span>');
      const tagLista = f.Lista_Alterada
        ? `<div class="text-[10px] text-amber-700 font-bold">ERP: ${fmtUSD(f.Precio_Lista_ERP)} <span class="px-1 rounded bg-amber-100 text-amber-800 text-[9px]">LISTA REBAJADA</span></div>`
        : `<div class="text-[10px] text-slate-400">ERP: ${fmtUSD(f.Precio_Lista_ERP)}</div>`;
      const fugaVal = Number(f.Fuga_Dinamica_USD || 0);
      const safeCli = String(f.Cliente || '').replace(/'/g, "\\'");
      return `
        <tr class="hover:bg-rose-50/40">
          <td class="px-2 py-2 font-mono font-bold text-brand-teal cursor-pointer hover:underline" onclick="abrirCotizacionComoDocumento(${Number(f.Nro_Cotizacion)})">
            #${escHtml(f.NumeroDocumento_Cot || f.Nro_Cotizacion)}
          </td>
          <td class="px-2 py-2 text-slate-500 whitespace-nowrap text-[11px]">${escHtml(f.Fecha_Hora || '')}</td>
          <td class="px-2 py-2 font-medium text-slate-800 truncate max-w-[135px]">${escHtml(f.Asesor || '')}</td>
          <td class="px-2 py-2 text-slate-600 truncate max-w-[170px]" title="${escHtml(f.Cliente)}">${escHtml(f.Cliente || '')}</td>
          <td class="px-2 py-2 font-mono font-semibold text-slate-900">${escHtml(f.Codigo_Repuesto)}</td>
          <td class="px-2 py-2 text-right whitespace-nowrap"><span class="font-bold">${Number(f.Cantidad || 0)}</span> ${tagTramo}</td>
          <td class="px-2 py-2 text-right whitespace-nowrap">
            <div class="font-semibold text-slate-700">Ref: ${fmtUSD(f.Precio_Lista_Ref)}</div>
            ${tagLista}
          </td>
          <td class="px-2 py-2 text-right whitespace-nowrap">
            <div class="font-extrabold text-emerald-700">${fmtUSD(f.Piso_Dinamico_ML)}</div>
            ${f.Cantidad >= 4 ? `<div class="text-[10px] text-slate-400">1-3u: ${fmtUSD(f.Piso_Unitario)}</div>` : ''}
          </td>
          <td class="px-2 py-2 text-right font-bold text-rose-700">${fmtUSD(f.Precio_Cotizado)}</td>
          <td class="px-2 py-2 text-right font-extrabold ${fugaVal > 0 ? 'text-rose-700' : 'text-amber-700'}">
            ${fugaVal > 0 ? '-' + fmtUSD(fugaVal) : 'Solo Lista'}
          </td>
          <td class="px-2 py-2">${typeof badgeEstatus === 'function' ? badgeEstatus(f.Estatus) : escHtml(f.Estatus)}</td>
          <td class="px-2 py-2 text-center">
            <button type="button" onclick="cargarCasoEnSimulador('${escHtml(f.Codigo_Repuesto)}', '${escHtml(f.Cliente_RUC || '')}', '${safeCli}', ${Number(f.Cantidad || 1)}, ${Number(f.Precio_Cotizado || 0)})" class="px-2 py-1 rounded bg-slate-900 text-white text-[10px] font-bold hover:bg-brand-teal transition">
              Simular
            </button>
          </td>
        </tr>
      `;
    }).join('');
  }

  // Panel 3: Auditoria de Listas Rebajadas en ERP
  const tbListas = document.getElementById('ml-tbody-listas');
  if (!listasAlt.length) {
    tbListas.innerHTML = '<tr><td colspan="11" class="px-3 py-8 text-center text-slate-400">No se detectaron precios de lista rebajados (>8%) en el periodo seleccionado.</td></tr>';
  } else {
    tbListas.innerHTML = listasAlt.map(r => `
      <tr class="hover:bg-amber-50/40">
        <td class="px-3 py-2 font-mono font-bold text-slate-900">${escHtml(r.Codigo_Repuesto)}</td>
        <td class="px-3 py-2 text-slate-600 truncate max-w-[220px]" title="${escHtml(r.Descripcion_Repuesto)}">${escHtml(r.Descripcion_Repuesto)}</td>
        <td class="px-3 py-2 text-slate-500">${escHtml(r.Linea_Producto)}</td>
        <td class="px-3 py-2"><span class="px-2 py-0.5 rounded text-[10px] font-bold ${r.Grupo_AB === 'TRATAMIENTO' ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 text-slate-600'}">${escHtml(r.Grupo_AB)}</span></td>
        <td class="px-3 py-2 text-right font-bold">${fmtInt(r.Lineas_Afectadas)}</td>
        <td class="px-3 py-2 text-right font-semibold text-slate-800">${fmtUSD(r.Lista_Historica_USD)}</td>
        <td class="px-3 py-2 text-right font-bold text-amber-700">${fmtUSD(r.Lista_Min_Detectada_ERP)}</td>
        <td class="px-3 py-2 text-right font-extrabold text-rose-700">-${Number(r.Erosion_Lista_Pct).toFixed(1)}%</td>
        <td class="px-3 py-2 text-right font-semibold">${fmtUSD(r.Precio_Cot_Prom_USD)}</td>
        <td class="px-3 py-2 text-right text-slate-500">${fmtUSD(r.Costo_Kardex_USD)}</td>
        <td class="px-3 py-2 text-center">
          <button type="button" onclick="cargarCasoEnSimulador('${escHtml(r.Codigo_Repuesto)}', '', '', 1, ${Number(r.Precio_Cot_Prom_USD || 0)})" class="px-2 py-1 rounded bg-slate-900 text-white text-[10px] font-bold hover:bg-brand-teal transition">
            Simular
          </button>
        </td>
      </tr>
    `).join('');
  }

  renderTablaSKUsML();

  // Panel 5: Lineas
  const tbLin = document.getElementById('ml-tbody-lineas');
  tbLin.innerHTML = (d.elasticidad_lineas || []).map(l => `
    <tr class="hover:bg-slate-50">
      <td class="px-3 py-2 font-bold text-slate-900">${escHtml(l.Linea_Producto)}</td>
      <td class="px-3 py-2 text-right text-slate-600">${fmtInt(l.N_OOT)}</td>
      <td class="px-3 py-2 text-right">${Number(l.Win_Pct).toFixed(1)}%</td>
      <td class="px-3 py-2 text-right">${Number(l.Mg_Pct).toFixed(1)}%</td>
      <td class="px-3 py-2 text-right font-mono ${l.Beta_LogP < 0 ? 'text-slate-900' : 'text-amber-700'}">${Number(l.Beta_LogP).toFixed(2)}</td>
      <td class="px-3 py-2 text-right text-slate-400">${Number(l.SE).toFixed(2)}</td>
      <td class="px-3 py-2 text-right font-semibold ${l.z_stat <= -1.64 ? 'text-emerald-700' : 'text-slate-400'}">${Number(l.z_stat).toFixed(2)}</td>
      <td class="px-3 py-2 text-right font-bold">${Number(l.Elasticidad).toFixed(2)}</td>
      <td class="px-3 py-2 text-right">${Number(l.Indice_Lerner).toFixed(2)}</td>
      <td class="px-3 py-2">${_badgeEstadoML(l.Estado_Opt)}</td>
      <td class="px-3 py-2 text-right font-semibold">${l.DeltaP_Sugerido_Pct > 0 ? '+' + Number(l.DeltaP_Sugerido_Pct).toFixed(2) + '%' : '0.00%'}</td>
      <td class="px-3 py-2 text-right font-extrabold ${l.Upside_Test_2m_USD > 0 ? 'text-emerald-700' : 'text-slate-400'}">${l.Upside_Test_2m_USD > 0 ? '+' + fmtUSD0(l.Upside_Test_2m_USD) : '$0'}</td>
    </tr>
  `).join('');
}

function renderTablaSKUsML() {
  if (!_mlDataCache) return;
  const filtroGrp = (document.getElementById('ml-sel-grupo')?.value || '').trim();
  const q = (document.getElementById('ml-inp-buscar')?.value || '').trim().toLowerCase();

  const rows = (_mlDataCache.skus_piloto || []).filter(r => {
    if (filtroGrp && r.Grupo_AB !== filtroGrp) return false;
    if (q) {
      const txt = `${r.Codigo_Repuesto} ${r.Descripcion_Repuesto} ${r.Linea_Producto}`.toLowerCase();
      if (!txt.includes(q)) return false;
    }
    return true;
  });

  const tb = document.getElementById('ml-tbody-skus');
  tb.innerHTML = rows.map(r => {
    const esTrat = r.Grupo_AB === 'TRATAMIENTO';
    const clsGrp = esTrat ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-200 text-slate-700';
    return `
      <tr class="hover:bg-slate-50 cursor-pointer" onclick="cargarCasoEnSimulador('${escHtml(r.Codigo_Repuesto)}', '', '', 1, ${Number(r.Precio_Cot_Actual || 0)})" title="Clic para abrir en el Simulador Pre-Envio">
        <td class="px-2 py-2"><span class="px-2 py-0.5 rounded text-[10px] font-bold ${clsGrp}">${escHtml(r.Grupo_AB)}</span></td>
        <td class="px-2 py-2 font-mono font-bold text-slate-900">${escHtml(r.Codigo_Repuesto)}</td>
        <td class="px-2 py-2 text-slate-600 truncate max-w-[195px]">${escHtml(r.Descripcion_Repuesto)}</td>
        <td class="px-2 py-2 text-slate-500 truncate max-w-[130px]">${escHtml(r.Linea_Producto)}</td>
        <td class="px-2 py-2 text-right font-medium">${fmtUSD(r.Precio_Lista_Ref || r.Precio_Lista)}</td>
        <td class="px-2 py-2 text-right text-slate-500">${fmtUSD(r.Costo_Kardex_Ref)}</td>
        <td class="px-2 py-2 text-right font-bold text-emerald-700 bg-emerald-50/40">${fmtUSD(r.Piso_ML_1_3)}</td>
        <td class="px-2 py-2 text-right font-bold text-sky-700 bg-sky-50/40">${fmtUSD(r.Piso_ML_4_9)}</td>
        <td class="px-2 py-2 text-right font-bold text-indigo-700 bg-indigo-50/40">${fmtUSD(r.Piso_ML_10_Mas)}</td>
        <td class="px-2 py-2 text-right font-bold ${r.cots_live > 0 ? 'text-slate-900' : 'text-slate-300'}">${fmtInt(r.cots_live)}</td>
        <td class="px-2 py-2 text-right">${r.p_cot_live !== null ? fmtUSD(r.p_cot_live) : '--'}</td>
        <td class="px-2 py-2 text-right">${r.win_live_pct !== null ? r.win_live_pct.toFixed(1) + '%' : '--'}</td>
        <td class="px-2 py-2 text-right font-semibold ${r.adherencia_piso_pct !== null && r.adherencia_piso_pct < 70 ? 'text-rose-700' : 'text-emerald-700'}">
          ${r.adherencia_piso_pct !== null ? r.adherencia_piso_pct.toFixed(0) + '%' : '--'}
        </td>
        <td class="px-2 py-2 text-right font-bold">${r.cots_live > 0 ? fmtUSD(r.mg_live_usd) : '$0.00'}</td>
      </tr>
    `;
  }).join('');
}

// === AUTOCOMPLETADO Y LOGICA DEL SIMULADOR PRE-ENVIO ===
function buscarAutocompleteSKU(val) {
  clearTimeout(_simSkuTimer);
  const dd = document.getElementById('sim-dd-sku');
  if (!val || val.trim().length < 2) { dd.classList.add('hidden'); return; }
  _simSkuTimer = setTimeout(async () => {
    try {
      const res = await fetch('/api/ml-pricing/buscar-sku?q=' + encodeURIComponent(val.trim()));
      const d = await res.json();
      if (!d.ok || !d.items.length) { dd.classList.add('hidden'); return; }
      dd.innerHTML = d.items.map(it => `
        <div onclick="seleccionarSKUSimulador('${escHtml(it.Codigo_Repuesto)}', ${Number(it.Piso_ML_1_3)})" class="px-3 py-2 hover:bg-slate-100 cursor-pointer border-b border-slate-100 last:border-0">
          <div class="flex justify-between font-bold text-slate-900">
            <span class="font-mono">${escHtml(it.Codigo_Repuesto)}</span>
            <span class="text-emerald-700">Lista: ${fmtUSD(it.Precio_Lista_Ref)}</span>
          </div>
          <div class="text-[11px] text-slate-500 truncate">${escHtml(it.Descripcion_Repuesto)} · ${escHtml(it.Linea_Producto)}</div>
        </div>
      `).join('');
      dd.classList.remove('hidden');
    } catch (e) {}
  }, 180);
}

function seleccionarSKUSimulador(cod, pisoRef) {
  document.getElementById('sim-inp-sku').value = cod;
  document.getElementById('sim-dd-sku').classList.add('hidden');
  if (pisoRef > 0) document.getElementById('sim-inp-precio').value = Number(pisoRef).toFixed(2);
  ejecutarSimulacionML();
}

function buscarAutocompleteCliente(val) {
  clearTimeout(_simCliTimer);
  const dd = document.getElementById('sim-dd-cli');
  if (!val || val.trim().length < 2) {
    document.getElementById('sim-hid-ruc').value = '';
    dd.classList.add('hidden');
    return;
  }
  _simCliTimer = setTimeout(async () => {
    try {
      const res = await fetch('/api/ml-pricing/buscar-cliente?q=' + encodeURIComponent(val.trim()));
      const d = await res.json();
      if (!d.ok || !d.items.length) { dd.classList.add('hidden'); return; }
      dd.innerHTML = d.items.map(c => {
        const safeName = String(c.Cliente_Nombre || '').replace(/'/g, "\\'");
        return `
          <div onclick="seleccionarClienteSimulador('${escHtml(c.Cliente_RUC)}', '${safeName}')" class="px-3 py-2 hover:bg-slate-100 cursor-pointer border-b border-slate-100 last:border-0">
            <div class="flex justify-between font-bold text-slate-900">
              <span class="truncate max-w-[210px]">${escHtml(c.Cliente_Nombre)}</span>
              <span class="text-[10px] px-1.5 py-0.5 rounded bg-sky-100 text-sky-800">${escHtml(c.Segmento_ML)}</span>
            </div>
            <div class="text-[11px] text-slate-500">RUC: ${escHtml(c.Cliente_RUC)} · WinRate: ${Number(c.WinRate_Cli_Pct).toFixed(1)}% · Compras 2026: ${fmtUSD0(c.Monto_Ganado_2026_USD)}</div>
          </div>
        `;
      }).join('');
      dd.classList.remove('hidden');
    } catch (e) {}
  }, 180);
}

function seleccionarClienteSimulador(ruc, nombre) {
  document.getElementById('sim-hid-ruc').value = ruc;
  document.getElementById('sim-inp-cli').value = `${nombre} (${ruc})`;
  document.getElementById('sim-dd-cli').classList.add('hidden');
  ejecutarSimulacionML();
}

async function ejecutarSimulacionML() {
  const cod = (document.getElementById('sim-inp-sku')?.value || '').trim();
  if (!cod) return;
  const ruc = (document.getElementById('sim-hid-ruc')?.value || '').trim();
  const qty = Math.max(1, Number(document.getElementById('sim-inp-qty')?.value || 1));
  const pPropRaw = Number(document.getElementById('sim-inp-precio')?.value || 0);

  try {
    const res = await fetch('/api/ml-pricing/simular', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        codigo_repuesto: cod,
        cantidad: qty,
        cliente_ruc: ruc,
        precio_propuesto_usd: pPropRaw > 0 ? pPropRaw : null
      })
    });
    const d = await res.json();
    const boxDec = document.getElementById('sim-box-decision');
    if (!d.ok) {
      boxDec.className = 'rounded-lg border p-3 text-xs bg-rose-50 border-rose-200 text-rose-800';
      boxDec.innerHTML = `<p class="font-bold">SKU no disponible</p><p class="mt-0.5">${escHtml(d.error || 'Verifica el codigo')}</p>`;
      return;
    }

    const sku = d.sku;
    const par = d.parametros_lote;
    const opt = d.optimo_ml;
    const ev = d.evaluacion_propuesta;
    const cli = d.cliente;

    document.getElementById('sim-res-lista').textContent = `${fmtUSD(sku.Precio_Lista_Ref)} / ${fmtUSD(sku.Costo_Kardex_Ref)}`;
    document.getElementById('sim-res-sku-desc').textContent = `${sku.Codigo_Repuesto} · ${sku.Descripcion_Repuesto}`;
    document.getElementById('sim-res-piso').textContent = fmtUSD(par.piso_dinamico_lote_usd);
    document.getElementById('sim-res-tramo').textContent = `${par.tramo_aplicado} (Elast: ${par.elasticidad_efectiva})`;

    document.getElementById('sim-res-opt').textContent = fmtUSD(opt.precio_unit);
    document.getElementById('sim-res-opt-sub').textContent = `Win: ${opt.prob_cierre_pct}% · Util esp: ${fmtUSD(opt.utilidad_esperada_usd)} (Si cierra: ${fmtUSD(opt.utilidad_si_cierra_usd)})`;

    document.getElementById('sim-res-prop').textContent = fmtUSD(ev.precio_unit);
    const difPiso = ev.diferencia_vs_piso_tramo_usd;
    document.getElementById('sim-res-prop-sub').textContent = `Mg Kardex: ${ev.margen_kardex_pct}% · vs Piso Lote: ${difPiso >= 0 ? '+' : ''}${fmtUSD(difPiso)}`;

    document.getElementById('sim-res-cli-badge').textContent = `${cli.Cliente_Nombre} [${cli.Segmento_ML} · WinHist: ${cli.WinRate_Cli_Pct}%] · ${d.sim_ms} ms`;

    const sem = d.decision.semaforo;
    if (sem === 'APROBADO_AUTONOMO') {
      boxDec.className = 'rounded-lg border p-3 text-xs bg-emerald-50 border-emerald-300 text-emerald-900';
      boxDec.innerHTML = `<p class="font-extrabold uppercase">APROBADO AUTONOMO</p><p class="mt-0.5">${escHtml(d.decision.mensaje)}</p>`;
    } else if (sem === 'REQUIERE_APROBACION_GERENCIA') {
      boxDec.className = 'rounded-lg border p-3 text-xs bg-amber-50 border-amber-300 text-amber-900';
      boxDec.innerHTML = `<p class="font-extrabold uppercase">REQUIERE APROBACION JEFATURA / GERENCIA</p><p class="mt-0.5">${escHtml(d.decision.mensaje)}</p>`;
    } else {
      boxDec.className = 'rounded-lg border p-3 text-xs bg-rose-50 border-rose-300 text-rose-900';
      boxDec.innerHTML = `<p class="font-extrabold uppercase">RECHAZAR - RIESGO KARDEX</p><p class="mt-0.5">${escHtml(d.decision.mensaje)}</p>`;
    }

    // Graficar curva en Chart.js
    const labels = d.curva.map(p => '$' + p.precio_unit.toFixed(2));
    const dataUtil = d.curva.map(p => p.utilidad_esperada_usd);
    const dataProb = d.curva.map(p => p.prob_cierre_pct);

    if (_mlChartSim) _mlChartSim.destroy();
    const ctx = document.getElementById('chart-ml-simulador');
    _mlChartSim = new Chart(ctx, {
      type: 'line',
      data: {
        labels,
        datasets: [
          {
            label: 'Utilidad Esperada Lote (USD)',
            data: dataUtil,
            borderColor: '#0F766E',
            backgroundColor: 'rgba(15, 118, 110, 0.12)',
            fill: true,
            tension: 0.3,
            borderWidth: 2.5,
            yAxisID: 'y'
          },
          {
            label: 'Probabilidad de Cierre (%)',
            data: dataProb,
            borderColor: '#0284C7',
            borderDash: [5, 4],
            fill: false,
            tension: 0.3,
            borderWidth: 2,
            yAxisID: 'y1'
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { position: 'top', labels: { boxWidth: 12, font: { size: 11 } } }
        },
        scales: {
          x: { ticks: { maxTicksLimit: 10, font: { size: 10 } } },
          y: { type: 'linear', position: 'left', title: { display: true, text: 'Utilidad Esperada USD', font: { size: 10 } } },
          y1: { type: 'linear', position: 'right', min: 0, max: 100, grid: { drawOnChartArea: false }, title: { display: true, text: 'WinRate %', font: { size: 10 } } }
        }
      }
    });
  } catch (err) {
    console.error('Error en simulador ML:', err);
  }
}

document.addEventListener('click', (e) => {
  const ddSku = document.getElementById('sim-dd-sku');
  const inpSku = document.getElementById('sim-inp-sku');
  if (ddSku && !ddSku.contains(e.target) && e.target !== inpSku) ddSku.classList.add('hidden');

  const ddCli = document.getElementById('sim-dd-cli');
  const inpCli = document.getElementById('sim-inp-cli');
  if (ddCli && !ddCli.contains(e.target) && e.target !== inpCli) ddCli.classList.add('hidden');
});
'''
    with open(js_path, "w", encoding="utf-8") as fh:
        fh.write(js_code)
    print(f"[OK] Frontend JS v2 actualizado: {js_path}")


def bumpear_version_asset_script():
    p = os.path.join("app_embudo", "templates", "partials", "_scripts.html")
    with open(p, "r", encoding="utf-8") as fh:
        txt = fh.read()
    txt_n = txt.replace("ml_pricing.js?v=64", "ml_pricing.js?v=65")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(txt_n)
    print("[OK] Cache-buster actualizado en _scripts.html")


if __name__ == "__main__":
    construir_tablas_ml_v2()
    actualizar_router_backend_v2()
    actualizar_vista_y_js_v2()
    bumpear_version_asset_script()
    print("\n=== ACTUALIZACION V2 (ESCALAS POR VOLUMEN + AUDITORIA LISTA + SIMULADOR VIVO) COMPLETADA ===")
