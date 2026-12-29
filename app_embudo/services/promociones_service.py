import numpy as np
import pandas as pd
from app_embudo.core.business_rules import filtrar_items_promocion


def _clean_records(df):
    if df.empty:
        return []
    return df.replace({np.nan: None}).to_dict(orient="records")


def _docs_con_lubricante(df, col_doc):
    if df.empty or col_doc not in df.columns:
        return set()
    lin = df["Linea_Producto"].fillna("").astype(str).str.upper() if "Linea_Producto" in df.columns else pd.Series("", index=df.index)
    desc = df["Descripcion_Repuesto"].fillna("").astype(str).str.upper() if "Descripcion_Repuesto" in df.columns else pd.Series("", index=df.index)
    mask = lin.str.contains("LUBRICANTE|ACEITE", regex=True) | desc.str.contains("ACEITE|LUBRICANTE", regex=True)
    return set(df.loc[mask, col_doc].dropna().unique().tolist())


def _docs_con_bateria(df, col_doc):
    if df.empty or col_doc not in df.columns:
        return set()
    lin = df["Linea_Producto"].fillna("").astype(str).str.upper() if "Linea_Producto" in df.columns else pd.Series("", index=df.index)
    desc = df["Descripcion_Repuesto"].fillna("").astype(str).str.upper() if "Descripcion_Repuesto" in df.columns else pd.Series("", index=df.index)
    mask = desc.str.contains("BATERIA|ENERJET", regex=True) | lin.str.contains("BATERIA|ELECTRIC", regex=True)
    return set(df.loc[mask, col_doc].dropna().unique().tolist())


def construir_reporte_promociones(df_cot_raw, df_ped_raw, reglas_prod):
    act_c = df_cot_raw[df_cot_raw["Estado_Cotizacion"] != "AN"] if not df_cot_raw.empty else df_cot_raw
    act_p = df_ped_raw[df_ped_raw["Estado_Pedido"] != "AN"] if not df_ped_raw.empty else df_ped_raw

    peds_con_lub = _docs_con_lubricante(act_p, "Nro_Pedido")
    peds_con_bat = _docs_con_bateria(act_p, "Nro_Pedido")

    promo_c = filtrar_items_promocion(act_c, reglas_prod)
    promo_p = filtrar_items_promocion(act_p, reglas_prod)

    und_cot = float(promo_c["Cantidad_Cotizada"].sum()) if not promo_c.empty else 0.0
    usd_cot = float(promo_c["Monto_Cotizado_Neto_USD"].sum()) if not promo_c.empty else 0.0

    und_ped = float(promo_p["Cantidad_Pedida"].sum()) if not promo_p.empty else 0.0
    und_fac = float(promo_p["Cantidad_Facturada_Real"].sum()) if not promo_p.empty else 0.0
    usd_ped = float(promo_p["Monto_Pedido_Neto_USD"].sum()) if not promo_p.empty else 0.0
    usd_fac = float(promo_p["Monto_Neto_Efectivo_USD"].sum()) if not promo_p.empty else 0.0

    clientes_u = int(promo_p["Cliente_Nombre"].nunique()) if not promo_p.empty else 0
    docs_ped_u = set(promo_p["Nro_Pedido"].dropna().unique().tolist()) if not promo_p.empty else set()
    docs_con_aceite = len(docs_ped_u.intersection(peds_con_lub))
    docs_sin_aceite = len(docs_ped_u) - docs_con_aceite

    kpis = {
        "und_cotizadas": round(und_cot, 1),
        "und_pedidas": round(und_ped, 1),
        "und_facturadas": round(und_fac, 1),
        "usd_cotizado": round(usd_cot, 2),
        "usd_pedido": round(usd_ped, 2),
        "usd_facturado": round(usd_fac, 2),
        "clientes_unicos": clientes_u,
        "total_pedidos": len(docs_ped_u),
        "pedidos_con_aceite": docs_con_aceite,
        "pedidos_sin_aceite": docs_sin_aceite,
    }

    # Resumen por Producto / Regalo (ej. ENJPAN01, ENJTOM01, PANETON, PANETPROM)
    por_producto = []
    if not promo_p.empty:
        gp = promo_p.groupby(["Codigo_Repuesto", "Descripcion_Repuesto", "Campana_Promo"], as_index=False, sort=False).agg(
            Pedidos=("Nro_Pedido", "nunique"),
            Clientes=("Cliente_Nombre", "nunique"),
            Und_Pedidas=("Cantidad_Pedida", "sum"),
            Und_Facturadas=("Cantidad_Facturada_Real", "sum"),
            USD_Facturado=("Monto_Neto_Efectivo_USD", "sum"),
        ).sort_values(["Und_Pedidas", "Und_Facturadas"], ascending=False)
        gp["Und_Pendientes"] = (gp["Und_Pedidas"] - gp["Und_Facturadas"]).clip(lower=0)
        gp["Pct_Entrega"] = np.where(gp["Und_Pedidas"] > 0, (gp["Und_Facturadas"] * 100.0 / gp["Und_Pedidas"]).round(1), 0.0)
        tot_ped_p = float(gp["Und_Pedidas"].sum()) or 1.0
        gp["Pct_Part"] = (gp["Und_Pedidas"] * 100.0 / tot_ped_p).round(1)
        por_producto = _clean_records(gp.round(2))

    # Serie diaria por producto (para grafico apilado por regalo y dia)
    por_dia_producto = []
    if not promo_p.empty:
        gdp = promo_p.groupby(["Dia", "Codigo_Repuesto", "Descripcion_Repuesto"], as_index=False).agg(
            Und_Pedidas=("Cantidad_Pedida", "sum"),
            Und_Facturadas=("Cantidad_Facturada_Real", "sum"),
        ).sort_values(["Dia", "Und_Pedidas"], ascending=[True, False])
        por_dia_producto = _clean_records(gdp.round(2))

    por_asesor = []
    if not promo_p.empty:
        ga = promo_p.groupby(["Cod_Asesor_Norm", "Asesor", "Zona_Asesor"], as_index=False, sort=False).agg(
            Pedidos=("Nro_Pedido", "nunique"),
            Clientes=("Cliente_Nombre", "nunique"),
            Und_Pedidas=("Cantidad_Pedida", "sum"),
            Und_Facturadas=("Cantidad_Facturada_Real", "sum"),
            USD_Pedido=("Monto_Pedido_Neto_USD", "sum"),
            USD_Facturado=("Monto_Neto_Efectivo_USD", "sum"),
        ).sort_values(["Und_Facturadas", "Und_Pedidas"], ascending=False)
        por_asesor = _clean_records(ga.round(2))

    por_dia = []
    if not promo_p.empty:
        gd = promo_p.groupby("Dia", as_index=False).agg(
            Pedidos=("Nro_Pedido", "nunique"),
            Und_Pedidas=("Cantidad_Pedida", "sum"),
            Und_Facturadas=("Cantidad_Facturada_Real", "sum"),
            USD_Facturado=("Monto_Neto_Efectivo_USD", "sum"),
        ).sort_values("Dia", ascending=True)
        por_dia = _clean_records(gd.round(2))

    detalle_docs = []
    if not promo_p.empty:
        det = promo_p.sort_values("Fecha_Pedido", ascending=False).head(400).copy()
        det["Con_Aceite"] = np.where(det["Nro_Pedido"].isin(peds_con_lub), "SI", "NO")
        det["Con_Bateria"] = np.where(det["Nro_Pedido"].isin(peds_con_bat), "SI", "NO")
        cols = [
            "Nro_Pedido", "Fecha_Pedido", "Campana_Promo", "Asesor", "Zona_Asesor",
            "Cliente_Nombre", "Codigo_Repuesto", "Descripcion_Repuesto",
            "Cantidad_Pedida", "Cantidad_Facturada_Real", "Monto_Pedido_Neto_USD",
            "Monto_Neto_Efectivo_USD", "Con_Aceite", "Con_Bateria", "Estatus_Pedido_Embudo",
        ]
        cols_ok = [c for c in cols if c in det.columns]
        detalle_docs = _clean_records(det[cols_ok].round(2))

    return {
        "kpis": kpis,
        "por_producto": por_producto,
        "por_dia_producto": por_dia_producto,
        "por_asesor": por_asesor,
        "por_dia": por_dia,
        "detalle_docs": detalle_docs,
    }
