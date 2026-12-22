import os
import re
import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException

from app_embudo.config import ASESORES_REPUESTOS
from app_embudo.core.business_rules import (
    aplicar_exclusion_clientes,
    aplicar_exclusion_productos,
    obtener_reglas_activas,
)
from app_embudo.core.security import DataScope, get_data_scope
from app_embudo.core.settings import settings
from app_embudo.domains.embudo.service import filtrar_fecha as _filtrar_fecha

router = APIRouter(prefix="/api", tags=["rentabilidad"])


def _cargar_movimientos_oficiales_asesor(
    db_path: str,
    per_clean: str,
    cod_norm: str,
    dia: str,
    usar_reglas: bool = True,
) -> dict:
    import sqlite3

    vacio = {
        "venta_bruta_usd": 0.0,
        "notas_credito_usd": 0.0,
        "venta_neta_usd": 0.0,
        "cant_fa": 0,
        "cant_nc": 0,
        "cant_refact_pares": 0,
        "refacturaciones": [],
        "documentos": [],
    }
    partes = per_clean.split("_")
    if len(partes) != 2 or not (partes[0].isdigit() and partes[1].isdigit()):
        return vacio

    anno_v, mes_v = int(partes[0]), int(partes[1])
    cod_sin_ceros = cod_norm.lstrip("0") or cod_norm

    con = sqlite3.connect(db_path, timeout=20)
    try:
        has_tbl = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='velocimetro_oficial_detalle'"
        ).fetchone()
        if not has_tbl:
            return vacio

        df_det = pd.read_sql_query(
            """
            SELECT fecha, fecha_hora, id_vendedor, comprobante, tipo_comprobante, doc_fiscal,
                   cliente_nombre, cliente_ruc, codigo_repuesto, descripcion_repuesto,
                   venta_bruta_usd, notas_credito_usd, venta_neta_usd, costo_usd
            FROM velocimetro_oficial_detalle
            WHERE anno = ?
              AND mes = ?
              AND (
                  TRIM(CAST(id_vendedor AS TEXT)) = ?
                  OR LTRIM(TRIM(CAST(id_vendedor AS TEXT)), '0') = ?
              )
            """,
            con,
            params=(anno_v, mes_v, cod_norm, cod_sin_ceros),
        )
    finally:
        con.close()

    if df_det.empty:
        return vacio

    for col in ("venta_bruta_usd", "notas_credito_usd", "venta_neta_usd", "costo_usd"):
        df_det[col] = pd.to_numeric(df_det[col], errors="coerce").fillna(0.0)

    if usar_reglas:
        reglas_dyn = obtener_reglas_activas()
        df_det["Cliente_Nombre"] = df_det["cliente_nombre"].fillna("").astype(str)
        df_det["Cliente_RUC"] = df_det["cliente_ruc"].fillna("").astype(str)
        df_det["Cod_Asesor_Norm"] = cod_norm
        df_det["Mes"] = f"{anno_v}-{mes_v:02d}"
        df_det["Codigo_Repuesto"] = df_det["codigo_repuesto"].fillna("").astype(str)
        df_det["Descripcion_Repuesto"] = df_det["descripcion_repuesto"].fillna("").astype(str)
        df_det, _ = aplicar_exclusion_clientes(df_det, reglas_dyn.get("clientes", []))
        df_det, _ = aplicar_exclusion_productos(df_det, reglas_dyn.get("productos", []))
        if not df_det.empty:
            es_simbolico = (
                (df_det["venta_neta_usd"] >= 0.0)
                & (df_det["venta_neta_usd"] < 0.25)
                & (df_det["costo_usd"].abs() > 1.0)
            )
            df_det = df_det[~es_simbolico].copy()

    if df_det.empty:
        return vacio

    df_det["Dia"] = df_det["fecha"].fillna("").astype(str).str.slice(0, 10)
    if dia and dia.strip():
        df_det = _filtrar_fecha(df_det, dia.strip())
    if df_det.empty:
        return vacio

    df_det["tipo_norm"] = df_det["tipo_comprobante"].fillna("FA").astype(str).str.strip().str.upper()
    df_det["comp_str"] = df_det["comprobante"].fillna("").astype(str).str.strip()
    df_det["doc_str"] = df_det["doc_fiscal"].fillna("").astype(str).str.strip()
    df_det["cli_str"] = df_det["cliente_nombre"].fillna("-").astype(str).str.strip()
    df_det["ruc_str"] = df_det["cliente_ruc"].fillna("").astype(str).str.strip()
    df_det["fh_str"] = df_det["fecha_hora"].fillna("").astype(str).str.strip()

    grp = df_det.groupby(["comp_str", "tipo_norm"], as_index=False).agg(
        doc_fiscal=("doc_str", "first"),
        fecha=("Dia", "first"),
        fecha_hora=("fh_str", "max"),
        cliente=("cli_str", "first"),
        cliente_ruc=("ruc_str", "first"),
        venta_bruta_usd=("venta_bruta_usd", "sum"),
        notas_credito_usd=("notas_credito_usd", "sum"),
        venta_neta_usd=("venta_neta_usd", "sum"),
        costo_usd=("costo_usd", "sum"),
        items=("comp_str", "size"),
    )

    if usar_reglas and not grp.empty:
        grp = grp[
            (grp["venta_bruta_usd"].abs() >= 0.50)
            | (grp["notas_credito_usd"].abs() >= 0.50)
            | (grp["venta_neta_usd"].abs() >= 0.50)
        ].copy()

    if grp.empty:
        return vacio

    docs = []
    for _, r in grp.iterrows():
        tipo = str(r["tipo_norm"])
        bruta = round(float(r["venta_bruta_usd"]), 2)
        nc_val = round(float(r["notas_credito_usd"]), 2)
        neta = round(float(r["venta_neta_usd"]), 2)
        costo = round(float(r["costo_usd"]), 2)
        es_nc = (tipo == "NC") or (nc_val < 0 and bruta == 0)
        monto_doc = nc_val if es_nc else bruta
        nro_mostrar = str(r["doc_fiscal"] or r["comp_str"] or "-")
        docs.append({
            "comprobante": str(r["comp_str"]),
            "nro": nro_mostrar,
            "tipo": "NC" if es_nc else tipo,
            "fecha": str(r["fecha"] or "-"),
            "fecha_hora": str(r["fecha_hora"] or ""),
            "cliente": str(r["cliente"] or "-"),
            "cliente_ruc": str(r["cliente_ruc"] or ""),
            "monto_usd": round(monto_doc, 2),
            "venta_neta_usd": neta,
            "costo_usd": costo,
            "items": int(r["items"]),
            "es_refacturacion": False,
            "etiqueta": "NC" if es_nc else tipo,
        })

    ncs = [d for d in docs if d["tipo"] == "NC"]
    fas = [d for d in docs if d["tipo"] != "NC"]
    usados_fa = set()
    refacturaciones = []

    for d_nc in ncs:
        cli_key = (d_nc["cliente_ruc"] or d_nc["cliente"]).upper()
        abs_nc = abs(d_nc["monto_usd"])
        if abs_nc <= 0:
            continue
        for idx_fa, d_fa in enumerate(fas):
            if idx_fa in usados_fa:
                continue
            cli_fa_key = (d_fa["cliente_ruc"] or d_fa["cliente"]).upper()
            if cli_fa_key == cli_key and abs(abs(d_fa["monto_usd"]) - abs_nc) <= 0.05:
                usados_fa.add(idx_fa)
                d_nc["es_refacturacion"] = True
                d_nc["etiqueta"] = "NC REFACTURACION"
                d_fa["es_refacturacion"] = True
                d_fa["etiqueta"] = "FA REFACTURACION"
                refacturaciones.append({
                    "cliente": d_nc["cliente"],
                    "cliente_ruc": d_nc["cliente_ruc"],
                    "monto_usd": round(abs_nc, 2),
                    "nc_nro": d_nc["nro"],
                    "nc_comp": d_nc["comprobante"],
                    "nc_fecha": d_nc["fecha_hora"] or d_nc["fecha"],
                    "fa_nro": d_fa["nro"],
                    "fa_comp": d_fa["comprobante"],
                    "fa_fecha": d_fa["fecha_hora"] or d_fa["fecha"],
                    "efecto_neto_usd": round(d_fa["monto_usd"] + d_nc["monto_usd"], 2),
                })
                break

    docs.sort(key=lambda x: (x["fecha"], 1 if x["es_refacturacion"] else 0, x["tipo"] == "NC", x["comprobante"]), reverse=True)

    return {
        "venta_bruta_usd": round(float(grp["venta_bruta_usd"].sum()), 2),
        "notas_credito_usd": round(float(grp["notas_credito_usd"].sum()), 2),
        "venta_neta_usd": round(float(grp["venta_neta_usd"].sum()), 2),
        "cant_fa": len(fas),
        "cant_nc": len(ncs),
        "cant_refact_pares": len(refacturaciones),
        "refacturaciones": refacturaciones,
        "documentos": docs[:150],
    }


@router.get("/asesor_radiografia")
def get_asesor_radiografia(
    periodo: str = "",
    dia: str = "",
    cod_asesor: str = "",
    reglas: int = 1,
    scope: DataScope = Depends(get_data_scope),
):
    import sqlite3

    per_clean = (periodo or "").strip().replace("-", "_")
    if not per_clean:
        return {"ok": False, "error": "Periodo requerido"}

    usar_reglas = int(reglas or 0) == 1
    cod_norm = str(cod_asesor or "").strip().zfill(3) if str(cod_asesor or "").strip().isdigit() else str(cod_asesor or "").strip()
    if cod_norm and not scope.can_access_advisor(cod_norm):
        raise HTTPException(
            status_code=403,
            detail="No tienes permisos para consultar asesores fuera de tu zona o cartera",
        )

    cfg_ase = ASESORES_REPUESTOS.get(cod_norm, {})
    asesor_lbl = str(cfg_ase.get("nombre") or cod_norm)
    zona_lbl = str(cfg_ase.get("zona") or "-")
    ubi_lbl = str(cfg_ase.get("ubi") or "-")

    tabla = f"pedidos_{per_clean}"
    db_path = settings.db_cache
    if not os.path.exists(db_path):
        return {"ok": False, "error": "Base de datos no encontrada"}

    conn = sqlite3.connect(db_path)
    try:
        existe = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tabla,)
        ).fetchone()
        if not existe:
            return {"ok": False, "error": f"Tabla {tabla} no encontrada"}
        df = pd.read_sql_query(f"SELECT * FROM {tabla}", conn)
    finally:
        conn.close()

    def _respuesta_vacia(movs_of_val):
        return {
            "ok": True,
            "resumen": {
                "asesor": asesor_lbl,
                "zona": zona_lbl,
                "ubi": ubi_lbl,
                "venta_usd": 0.0,
                "costo_usd": 0.0,
                "margen_usd": 0.0,
                "margen_pct": 0.0,
                "pedidos": 0,
                "pendientes": 0,
                "clientes_unicos": 0,
                "facturas_emitidas": 0,
                "fac_por_cliente": 0.0,
                "ticket_prom_fac": 0.0,
                "top5_pct": 0.0,
            },
            "top_clientes": [],
            "clientes_todos": [],
            "facturas_detalle": [],
            "movimientos_oficiales": movs_of_val,
            "pendientes": [],
            "skus_bajo_mg": [],
            "serie_diaria": [],
        }

    if df.empty:
        return _respuesta_vacia(_cargar_movimientos_oficiales_asesor(db_path, per_clean, cod_norm, dia, usar_reglas))

    df["Cod_Norm"] = df["Cod_Asesor"].astype(str).str.extract(r"(\d+)")[0].fillna("").str.zfill(3)
    df = df[df["Cod_Norm"] == cod_norm].copy()

    if not df.empty:
        if "Asesor" in df.columns and not df["Asesor"].dropna().empty:
            asesor_lbl = str(df["Asesor"].dropna().iloc[0])
        if "Zona_Asesor" in df.columns and not df["Zona_Asesor"].dropna().empty:
            zona_lbl = str(df["Zona_Asesor"].dropna().iloc[0])
        if "Ubi_Asesor" in df.columns and not df["Ubi_Asesor"].dropna().empty:
            ubi_lbl = str(df["Ubi_Asesor"].dropna().iloc[0])

    if usar_reglas and not df.empty:
        reglas_dyn = obtener_reglas_activas()
        df["Cliente_Nombre"] = df["Cliente_Nombre"].fillna("").astype(str) if "Cliente_Nombre" in df.columns else ""
        df["Cliente_RUC"] = df["Cliente_RUC"].fillna("").astype(str) if "Cliente_RUC" in df.columns else ""
        df["Cod_Asesor_Norm"] = df["Cod_Norm"]
        df["Mes"] = per_clean.replace("_", "-")
        df["Codigo_Repuesto"] = df["Codigo_Repuesto"].fillna("").astype(str) if "Codigo_Repuesto" in df.columns else ""
        df["Descripcion_Repuesto"] = df["Descripcion_Repuesto"].fillna("").astype(str) if "Descripcion_Repuesto" in df.columns else ""
        df, _ = aplicar_exclusion_clientes(df, reglas_dyn.get("clientes", []))
        df, _ = aplicar_exclusion_productos(df, reglas_dyn.get("productos", []))

    if df.empty:
        return _respuesta_vacia(_cargar_movimientos_oficiales_asesor(db_path, per_clean, cod_norm, dia, usar_reglas))

    fec_fac = (
        df["Fecha_Factura"].fillna("").astype(str).str.slice(0, 10)
        if "Fecha_Factura" in df.columns
        else pd.Series("", index=df.index)
    )
    fec_ped = (
        df["Fecha_Pedido"].fillna("").astype(str).str.slice(0, 10)
        if "Fecha_Pedido" in df.columns
        else pd.Series("", index=df.index)
    )
    fec_fac_ok = fec_fac.where(fec_fac.str.match(r"^\d{4}-\d{2}-\d{2}$"), "")
    df["Dia"] = fec_fac_ok.where(fec_fac_ok != "", fec_ped)

    df = _filtrar_fecha(df, dia.strip())
    if df.empty:
        return _respuesta_vacia(_cargar_movimientos_oficiales_asesor(db_path, per_clean, cod_norm, dia, usar_reglas))

    cant_fac = pd.to_numeric(df.get("Cantidad_Facturada_Real", 0), errors="coerce").fillna(0.0)
    cant_nc = pd.to_numeric(df.get("Cantidad_NC_Real", 0), errors="coerce").fillna(0.0).abs()
    costo_u = pd.to_numeric(df.get("Costo_Ref_Unit_USD", 0), errors="coerce").fillna(0.0)
    precio_ped_u = pd.to_numeric(df.get("Precio_Pedido_Unit_USD", 0), errors="coerce").fillna(0.0)

    df["Venta_Real_USD"] = pd.to_numeric(df.get("Monto_Neto_Post_NC_USD", 0), errors="coerce").fillna(0.0)
    df["Costo_Real_USD"] = (cant_fac - cant_nc).clip(lower=0.0) * costo_u
    df["Monto_Ped_USD"] = pd.to_numeric(df.get("Monto_Pedido_Neto_USD", 0), errors="coerce").fillna(0.0)

    # Limpieza de lineas gratuitas/simbolicas y documentos de monto $0 (< $0.50)
    if usar_reglas and not df.empty:
        es_regalo_linea = (
            ((precio_ped_u >= 0.0) & (precio_ped_u < 0.25) & (costo_u > 1.0))
            | ((df["Venta_Real_USD"] >= 0.0) & (df["Venta_Real_USD"] < 0.25) & (df["Costo_Real_USD"] > 1.0))
        )
        df = df[~es_regalo_linea].copy()

        if not df.empty and "Nro_Pedido" in df.columns:
            tot_ped_mto = df.groupby("Nro_Pedido")["Monto_Ped_USD"].transform("sum").abs()
            tot_ped_fac = df.groupby("Nro_Pedido")["Venta_Real_USD"].transform("sum").abs()
            df = df[(tot_ped_mto >= 0.50) | (tot_ped_fac >= 0.50)].copy()

    if df.empty:
        return _respuesta_vacia(_cargar_movimientos_oficiales_asesor(db_path, per_clean, cod_norm, dia, usar_reglas))

    col_doc_fac = next(
        (
            c for c in ["Nro_Factura", "Nro_Comprobante", "Documento_Factura", "Nro_Pedido"]
            if c in df.columns and df[c].astype(str).str.strip().ne("").any()
        ),
        "Nro_Pedido",
    )

    if usar_reglas and col_doc_fac in df.columns:
        m_tiene_doc = df[col_doc_fac].fillna("").astype(str).str.strip().ne("")
        if m_tiene_doc.any():
            tot_doc_v = df.loc[m_tiene_doc].groupby(col_doc_fac)["Venta_Real_USD"].transform("sum").abs()
            docs_cero_idx = tot_doc_v[tot_doc_v < 0.50].index
            if len(docs_cero_idx) > 0:
                df.loc[docs_cero_idx, "Venta_Real_USD"] = 0.0
                df.loc[docs_cero_idx, "Costo_Real_USD"] = 0.0

    df["Margen_Real_USD"] = df["Venta_Real_USD"] - df["Costo_Real_USD"]

    df_comercial = df[df["Venta_Real_USD"].abs() >= 0.50].copy() if usar_reglas else df.copy()
    tot_v = float(df_comercial["Venta_Real_USD"].sum()) if not df_comercial.empty else 0.0
    tot_c = float(df_comercial["Costo_Real_USD"].sum()) if not df_comercial.empty else 0.0
    if abs(tot_v) < 0.50 and usar_reglas:
        tot_v, tot_c = 0.0, 0.0
    tot_mg = tot_v - tot_c
    mg_pct = round((tot_mg / tot_v * 100), 2) if tot_v > 0 else 0.0

    df_pend = df[df.get("Estatus_Pedido_Embudo", "") == "PENDIENTE_DE_FACTURAR"].copy()
    if usar_reglas and not df_pend.empty and "Nro_Pedido" in df_pend.columns:
        tot_p_pend = df_pend.groupby("Nro_Pedido")["Monto_Ped_USD"].transform("sum")
        df_pend = df_pend[tot_p_pend >= 0.50].copy()

    n_pend = int(df_pend["Nro_Pedido"].nunique()) if not df_pend.empty and "Nro_Pedido" in df_pend.columns else 0
    if "Nro_Pedido" in df.columns:
        if usar_reglas:
            peds_validos = set(df_comercial["Nro_Pedido"].dropna().tolist()) | set(df_pend["Nro_Pedido"].dropna().tolist())
            peds_con_mto = df.groupby("Nro_Pedido")["Monto_Ped_USD"].sum()
            peds_validos |= set(peds_con_mto[peds_con_mto >= 0.50].index.tolist())
            n_ped = len(peds_validos)
        else:
            n_ped = int(df["Nro_Pedido"].nunique())
    else:
        n_ped = 0

    df_fac_ok = df[df["Venta_Real_USD"] > 0].copy()
    if usar_reglas and not df_fac_ok.empty and col_doc_fac in df_fac_ok.columns:
        tot_f_ok = df_fac_ok.groupby(col_doc_fac)["Venta_Real_USD"].transform("sum")
        df_fac_ok = df_fac_ok[tot_f_ok >= 0.50].copy()

    col_fec_fac = "Fecha_Factura" if "Fecha_Factura" in df_fac_ok.columns else "Dia"

    clientes_todos = []
    top_cli = []
    n_cli_unicos = 0
    n_fac_emitidas = int(df_fac_ok[col_doc_fac].nunique()) if (not df_fac_ok.empty and col_doc_fac in df_fac_ok.columns) else 0

    if not df_fac_ok.empty and "Cliente_Nombre" in df_fac_ok.columns:
        g_cli = df_fac_ok.groupby("Cliente_Nombre", as_index=False).agg(
            venta_usd=("Venta_Real_USD", "sum"),
            costo_usd=("Costo_Real_USD", "sum"),
            pedidos=("Nro_Pedido", "nunique"),
            facturas=(col_doc_fac, "nunique"),
        )
        min_cli_v = 0.50 if usar_reglas else 0.0
        g_cli = g_cli[g_cli["venta_usd"] >= min_cli_v].sort_values("venta_usd", ascending=False)
        n_cli_unicos = int(len(g_cli))
        for _, r in g_cli.iterrows():
            v = float(r["venta_usd"])
            c = float(r["costo_usd"])
            clientes_todos.append({
                "cliente": str(r["Cliente_Nombre"] or "-"),
                "venta_usd": round(v, 2),
                "pedidos": int(r["pedidos"]),
                "facturas": int(r["facturas"]),
                "margen_pct": round(((v - c) / v * 100), 1) if v > 0 else 0.0,
            })
        top_cli = clientes_todos[:5]

    top5_sum = sum(x["venta_usd"] for x in top_cli)
    top5_pct = round((top5_sum / tot_v * 100), 1) if tot_v > 0 else 0.0
    fac_por_cli = round((n_fac_emitidas / n_cli_unicos), 2) if n_cli_unicos > 0 else 0.0
    ticket_prom_fac = round((tot_v / n_fac_emitidas), 2) if n_fac_emitidas > 0 else 0.0

    facturas_detalle = []
    if not df_fac_ok.empty and col_doc_fac in df_fac_ok.columns:
        df_fac_ok["_doc_clean"] = df_fac_ok[col_doc_fac].astype(str).str.strip()
        df_fac_ok["_fec_clean"] = df_fac_ok[col_fec_fac].astype(str).str.slice(0, 10)
        g_f = df_fac_ok.groupby("_doc_clean", as_index=False).agg(
            fecha=("_fec_clean", "first"),
            cliente=("Cliente_Nombre", "first"),
            venta_usd=("Venta_Real_USD", "sum"),
            costo_usd=("Costo_Real_USD", "sum"),
            items=("_doc_clean", "size"),
        )
        if usar_reglas:
            g_f = g_f[g_f["venta_usd"] >= 0.50].copy()
        g_f = g_f.sort_values(["fecha", "venta_usd"], ascending=[False, False]).head(120)
        for _, r in g_f.iterrows():
            v = float(r["venta_usd"])
            c = float(r["costo_usd"])
            facturas_detalle.append({
                "nro": str(r["_doc_clean"] or "-"),
                "fecha": str(r["fecha"] or "-"),
                "cliente": str(r["cliente"] or "-"),
                "venta_usd": round(v, 2),
                "items": int(r["items"]),
                "margen_pct": round(((v - c) / v * 100), 1) if v > 0 else 0.0,
            })

    pend_list = []
    if not df_pend.empty and "Nro_Pedido" in df_pend.columns:
        g_p = df_pend.groupby("Nro_Pedido", as_index=False).agg(
            fecha=("Dia", "first"),
            cliente=("Cliente_Nombre", "first"),
            monto_usd=("Monto_Ped_USD", "sum"),
        )
        if usar_reglas:
            g_p = g_p[g_p["monto_usd"] >= 0.50].copy()
        g_p = g_p.sort_values("monto_usd", ascending=False).head(8)
        for _, r in g_p.iterrows():
            pend_list.append({
                "nro": str(r["Nro_Pedido"]),
                "fecha": str(r["fecha"] or "-"),
                "cliente": str(r["cliente"] or "-"),
                "monto_usd": round(float(r["monto_usd"]), 2),
            })

    skus_bajo = []
    if not df_comercial.empty and "Codigo_Repuesto" in df_comercial.columns:
        g_sku = df_comercial[df_comercial["Venta_Real_USD"] > 0].groupby(["Codigo_Repuesto", "Descripcion_Repuesto"], as_index=False).agg(
            linea=("Linea_Producto", "first"),
            venta_usd=("Venta_Real_USD", "sum"),
            costo_usd=("Costo_Real_USD", "sum"),
        )
        g_sku = g_sku[g_sku["venta_usd"] >= 50].copy()
        if not g_sku.empty:
            g_sku["margen_pct"] = ((g_sku["venta_usd"] - g_sku["costo_usd"]) / g_sku["venta_usd"] * 100)
            g_sku = g_sku.sort_values(["margen_pct", "venta_usd"], ascending=[True, False]).head(6)
            for _, r in g_sku.iterrows():
                skus_bajo.append({
                    "codigo": str(r["Codigo_Repuesto"] or "-"),
                    "descripcion": str(r["Descripcion_Repuesto"] or "-"),
                    "linea": str(r["linea"] or "-"),
                    "venta_usd": round(float(r["venta_usd"]), 2),
                    "margen_pct": round(float(r["margen_pct"]), 1),
                })

    serie_diaria = []
    if not df_comercial.empty:
        g_d = df_comercial[df_comercial["Dia"] != ""].groupby("Dia", as_index=False).agg(venta_usd=("Venta_Real_USD", "sum")).sort_values("Dia")
        for _, r in g_d.iterrows():
            v_d = round(float(r["venta_usd"]), 2)
            if not usar_reglas or abs(v_d) >= 0.50:
                serie_diaria.append({"dia": str(r["Dia"]), "venta_usd": v_d})

    return {
        "ok": True,
        "resumen": {
            "asesor": asesor_lbl,
            "zona": zona_lbl,
            "ubi": ubi_lbl,
            "venta_usd": round(tot_v, 2),
            "costo_usd": round(tot_c, 2),
            "margen_usd": round(tot_mg, 2),
            "margen_pct": mg_pct,
            "pedidos": n_ped,
            "pendientes": n_pend,
            "clientes_unicos": n_cli_unicos,
            "facturas_emitidas": n_fac_emitidas,
            "fac_por_cliente": fac_por_cli,
            "ticket_prom_fac": ticket_prom_fac,
            "top5_pct": top5_pct,
        },
        "top_clientes": top_cli,
        "clientes_todos": clientes_todos,
        "facturas_detalle": facturas_detalle,
        "movimientos_oficiales": _cargar_movimientos_oficiales_asesor(db_path, per_clean, cod_norm, dia, usar_reglas),
        "pendientes": pend_list,
        "skus_bajo_mg": skus_bajo,
        "serie_diaria": serie_diaria,
    }


@router.post("/exportar_rentabilidad_xlsx")
def exportar_rentabilidad_xlsx(payload: dict, scope: DataScope = Depends(get_data_scope)):
    if not scope.exportar:
        raise HTTPException(status_code=403, detail="Sin permiso para exportar reportes")
    import io
    from fastapi.responses import StreamingResponse
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    from datetime import datetime

    periodo = str(payload.get("periodo") or "2026-11").strip()
    corte = str(payload.get("corte") or "Mes completo").strip()
    zona_filtro = str(payload.get("zona_filtro") or "TODAS").strip()
    reglas_lbl = str(payload.get("reglas_lbl") or "ON").strip()
    filtros_extra = str(payload.get("filtros_extra") or "").strip()
    filas = payload.get("filas") or []

    wb = Workbook()
    ws = wb.active
    ws.title = "Rentabilidad"
    ws.sheet_properties.tabColor = "074F69"
    ws.views.sheetView[0].showGridLines = True

    # Estilos corporativos unificados (Segoe UI)
    fill_banner = PatternFill("solid", fgColor="0B192C")
    fill_dark = PatternFill("solid", fgColor="0F172A")
    fill_teal = PatternFill("solid", fgColor="074F69")
    fill_kpi = PatternFill("solid", fgColor="F1F5F9")
    fill_zone = PatternFill("solid", fgColor="E2E8F0")
    fill_sub = PatternFill("solid", fgColor="F1F5F9")
    fill_ofi = PatternFill("solid", fgColor="FEFCE8")
    fill_tot = PatternFill("solid", fgColor="E0F2FE")

    font_title = Font(name="Segoe UI", size=12, bold=True, color="FFFFFF")
    font_sub_title = Font(name="Segoe UI", size=9, color="E0F2FE")
    font_kpi = Font(name="Segoe UI", size=9, bold=True, color="0F172A")
    font_hdr = Font(name="Segoe UI", size=9.5, bold=True, color="FFFFFF")
    font_zone = Font(name="Segoe UI", size=9.5, bold=True, color="0F172A")
    font_row = Font(name="Segoe UI", size=9.5, color="1E293B")
    font_bold = Font(name="Segoe UI", size=9.5, bold=True, color="0F172A")
    font_tot = Font(name="Segoe UI", size=10, bold=True, color="0B192C")
    font_green = Font(name="Segoe UI", size=9.5, bold=True, color="047857")
    font_red = Font(name="Segoe UI", size=9.5, bold=True, color="BE123C")

    thin = Side(border_style="thin", color="E2E8F0")
    accent_hdr = Side(border_style="medium", color="0284C7")
    tot_top = Side(border_style="thin", color="074F69")
    tot_bot = Side(border_style="double", color="074F69")
    border_cell = Border(left=thin, right=thin, top=thin, bottom=thin)
    border_hdr = Border(left=thin, right=thin, top=thin, bottom=accent_hdr)
    border_tot = Border(top=tot_top, bottom=tot_bot, left=thin, right=thin)

    pre_meta = sum(0.0 if r.get("es_oficina") else float(r.get("meta_mes") or 0.0) for r in filas)
    pre_venta = sum(float(r.get("venta_neta") or 0.0) for r in filas)
    pre_costo = sum(float(r.get("costo_real") or 0.0) for r in filas)
    pre_mg = pre_venta - pre_costo
    pre_mg_pct = (pre_mg / pre_venta * 100.0) if pre_venta > 0 else 0.0
    pre_cumpl = (pre_venta / pre_meta * 100.0) if pre_meta > 0 else 0.0

    # Bloque de Cabecera Ejecutiva (Filas 1 a 3)
    ws.merge_cells("A1:L1")
    ws["A1"] = f"TRACTO CAMIONES USA   |   REPORTE EJECUTIVO DE RENTABILIDAD Y MARGEN ({periodo})   ·   TRACTO PULSO — INTELIGENCIA COMERCIAL"
    ws["A1"].font = font_title
    ws["A1"].fill = fill_banner
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 28

    ws.merge_cells("A2:L2")
    extra_f = f"   •   {filtros_extra}" if filtros_extra else ""
    ws["A2"] = f"Corte: {corte}   •   Zona: {zona_filtro}   •   Reglas Negocio: {reglas_lbl}{extra_f}   •   Emitido: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
    ws["A2"].font = font_sub_title
    ws["A2"].fill = fill_teal
    ws["A2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[2].height = 19

    ws.merge_cells("A3:L3")
    ws["A3"] = (
        f"RESUMEN EJECUTIVO   |   Meta Total: ${pre_meta:,.0f}   |   Venta Neta: ${pre_venta:,.0f} ({pre_cumpl:.1f}%)   |   "
        f"Margen Real: ${pre_mg:,.0f} ({pre_mg_pct:.2f}% vs Meta Global 40.00%)"
    )
    ws["A3"].font = font_kpi
    ws["A3"].fill = fill_kpi
    ws["A3"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[3].height = 21

    headers = [
        "Cod", "Asesor Comercial", "Sede", "Meta Mes", "Venta Neta",
        "% Cumpl.", "Costo Real", "Meta Mg % Indiv.", "Meta Mg USD",
        "Margen USD", "% Margen", "% Cumpl. Mg"
    ]
    row_idx = 4
    for col_i, h in enumerate(headers, 1):
        cell = ws.cell(row=row_idx, column=col_i, value=h)
        cell.font = font_hdr
        cell.fill = fill_teal if col_i in (8, 9) else fill_dark
        cell.alignment = Alignment(horizontal="center" if col_i in (1, 3) else ("left" if col_i == 2 else "right"), vertical="center")
        cell.border = border_hdr
    ws.row_dimensions[row_idx].height = 25
    row_idx += 1

    # Agrupar por zona en orden estricto
    orden_zonas = ["CENTRO", "NORTE", "SUR"]
    tot_meta_g = 0.0
    tot_venta_g = 0.0
    tot_costo_g = 0.0
    tot_ase_g = 0
    tiene_ofi_g = False

    for z in orden_zonas:
        sub = [r for r in filas if str(r.get("ubi") or "").upper() == z]
        if not sub:
            continue

        solo_ase = [r for r in sub if not r.get("es_oficina")]
        tiene_ofi = any(r.get("es_oficina") for r in sub)
        if tiene_ofi:
            tiene_ofi_g = True
        tot_ase_g += len(solo_ase)

        # Banda de zona
        ws.merge_cells(start_row=row_idx, start_column=1, end_row=row_idx, end_column=12)
        c_z = ws.cell(
            row=row_idx,
            column=1,
            value=f"ZONA {z} ({len(solo_ase)} ASESORES{' + OFICINA LIMA' if tiene_ofi else ''})",
        )
        c_z.font = font_zone
        c_z.fill = fill_zone
        c_z.alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[row_idx].height = 20
        row_idx += 1

        z_meta = 0.0
        z_venta = 0.0
        z_costo = 0.0
        z_meta_mg_usd = 0.0

        for r in sub:
            es_ofi = bool(r.get("es_oficina"))
            meta = 0.0 if es_ofi else float(r.get("meta_mes") or 0.0)
            venta = float(r.get("venta_neta") or 0.0)
            costo = float(r.get("costo_real") or 0.0)
            margen = venta - costo
            meta_mg_pct = 0.0 if es_ofi else float(r.get("meta_mg_pct") or 0.0)
            meta_mg_usd = 0.0 if es_ofi else (meta * meta_mg_pct / 100.0)

            cumpl_v = (venta / meta) if (not es_ofi and meta > 0) else None
            mg_pct = (margen / venta) if venta > 0 else None
            cumpl_mg = (margen / meta_mg_usd) if (not es_ofi and meta_mg_usd > 0) else None

            z_meta += meta
            z_venta += venta
            z_costo += costo
            z_meta_mg_usd += meta_mg_usd

            vals = [
                "-" if es_ofi else str(r.get("cod") or ""),
                str(r.get("asesor") or ""),
                "Oficina" if es_ofi else str(r.get("sede") or ""),
                None if es_ofi else meta,
                venta,
                cumpl_v,
                costo,
                None if (es_ofi or meta <= 0) else (meta_mg_pct / 100.0),
                None if (es_ofi or meta <= 0) else meta_mg_usd,
                margen,
                mg_pct,
                cumpl_mg,
            ]
            for col_i, val in enumerate(vals, 1):
                cell = ws.cell(row=row_idx, column=col_i, value=val)
                cell.font = font_row
                cell.border = border_cell
                if es_ofi:
                    cell.fill = fill_ofi
                if col_i in (1, 3):
                    cell.alignment = Alignment(horizontal="center")
                elif col_i == 2:
                    cell.alignment = Alignment(horizontal="left")
                    if not es_ofi:
                        cell.font = font_bold
                else:
                    cell.alignment = Alignment(horizontal="right")

                if col_i in (4, 5, 7, 9, 10) and val is not None:
                    cell.number_format = "$#,##0"
                elif col_i in (6, 12) and val is not None:
                    cell.number_format = "0.0%"
                elif col_i in (8, 11) and val is not None:
                    cell.number_format = "0.00%"

                if col_i == 5 and venta > 0:
                    cell.font = font_green
                if col_i == 11 and mg_pct is not None:
                    obj = 0.40 if es_ofi else (meta_mg_pct / 100.0)
                    cell.font = font_green if mg_pct >= obj else font_red

            row_idx += 1

        # Subtotal de zona
        z_margen = z_venta - z_costo
        z_cumpl_v = (z_venta / z_meta) if z_meta > 0 else None
        z_mg_pct = (z_margen / z_venta) if z_venta > 0 else None
        z_meta_mg_pct = (z_meta_mg_usd / z_meta) if z_meta > 0 else None
        z_cumpl_mg = (z_margen / z_meta_mg_usd) if z_meta_mg_usd > 0 else None

        sub_vals = [
            "",
            f"SUBTOTAL ZONA {z} ({len(solo_ase)}{' + OFI.' if tiene_ofi else ''})",
            "",
            z_meta,
            z_venta,
            z_cumpl_v,
            z_costo,
            z_meta_mg_pct,
            z_meta_mg_usd,
            z_margen,
            z_mg_pct,
            z_cumpl_mg,
        ]
        for col_i, val in enumerate(sub_vals, 1):
            cell = ws.cell(row=row_idx, column=col_i, value=val)
            cell.font = font_bold
            cell.fill = fill_sub
            cell.border = border_cell
            cell.alignment = Alignment(horizontal="left" if col_i == 2 else "right")
            if col_i in (4, 5, 7, 9, 10) and val is not None:
                cell.number_format = "$#,##0"
            elif col_i in (6, 12) and val is not None:
                cell.number_format = "0.0%"
            elif col_i in (8, 11) and val is not None:
                cell.number_format = "0.00%"
        row_idx += 1

        tot_meta_g += z_meta
        tot_venta_g += z_venta
        tot_costo_g += z_costo

    # Fila Total General (Meta Global 40%)
    tot_margen_g = tot_venta_g - tot_costo_g
    tot_meta_mg_40 = tot_meta_g * 0.40
    tot_cumpl_v = (tot_venta_g / tot_meta_g) if tot_meta_g > 0 else None
    tot_mg_pct = (tot_margen_g / tot_venta_g) if tot_venta_g > 0 else None
    tot_cumpl_mg = (tot_margen_g / tot_meta_mg_40) if tot_meta_mg_40 > 0 else None

    tot_vals = [
        "",
        f"TOTAL GENERAL ({tot_ase_g}{' + OFI.' if tiene_ofi_g else ''}) - META 40%",
        "",
        tot_meta_g,
        tot_venta_g,
        tot_cumpl_v,
        tot_costo_g,
        0.40,
        tot_meta_mg_40,
        tot_margen_g,
        tot_mg_pct,
        tot_cumpl_mg,
    ]
    for col_i, val in enumerate(tot_vals, 1):
        cell = ws.cell(row=row_idx, column=col_i, value=val)
        cell.font = font_tot
        cell.fill = fill_tot
        cell.border = border_tot
        cell.alignment = Alignment(horizontal="left" if col_i == 2 else "right", vertical="center")
        if col_i in (4, 5, 7, 9, 10) and val is not None:
            cell.number_format = "$#,##0"
        elif col_i in (6, 12) and val is not None:
            cell.number_format = "0.0%"
        elif col_i in (8, 11) and val is not None:
            cell.number_format = "0.00%"
    ws.row_dimensions[row_idx].height = 23

    # Anchos de columna, impresion horizontal y congelar encabezados
    widths = [9, 34, 14, 15, 15, 11, 15, 16, 15, 15, 12, 13]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A5"
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    fname = f"Rentabilidad_Tractocamiones_{periodo}_{zona_filtro}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{fname}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


# ==============================================================================
# AUDITORIA DE MARGEN POR CLIENTE Y ASESOR (CON DRILL-DOWN A FACTURAS Y SKUS)
# ==============================================================================
_COMP_FISCAL_CACHE: dict[str, dict] = {}


def _clasificar_intercompany_cli(ruc_raw: str, nombre_raw: str) -> str:
    ruc = str(ruc_raw or "").strip()
    nom = str(nombre_raw or "").strip().upper()
    if "20548366942" in ruc or "TRACUSA" in nom:
        return "TRACUSA"
    if "20517501019" in ruc or "GLOBAL BUS" in nom:
        return "GLOBAL_BUS"
    if (
        "20293774308" in ruc
        or "TRACTO CAMIONES" in nom
        or "SUPER TOLVAS" in nom
        or "TRACTO FINANCE" in nom
        or "TRACTO INMOBILIARIA" in nom
        or "MARTINEZ MOTORS" in nom
        or "MARTINEZ BUS" in nom
    ):
        return "OTRA_VINCULADA"
    return ""


def _enriquecer_comprobantes_spring(comp_ids: list[str]) -> dict[str, dict]:
    """Obtiene Serie-Numero (FF03-...) y ClienteNumero (ej. 116431) desde Spring ERP con cache en memoria."""
    limpios = [str(c).strip() for c in comp_ids if str(c or "").strip().isdigit()]
    faltantes = [int(c) for c in set(limpios) if c not in _COMP_FISCAL_CACHE]
    if faltantes:
        try:
            from app_embudo.integrations.spring_erp import spring_erp_cursor

            with spring_erp_cursor() as cur:
                for i in range(0, len(faltantes), 150):
                    chunk = tuple(faltantes[i : i + 150])
                    ph = ",".join("?" for _ in chunk)
                    cur.execute(
                        f"""
                        SELECT Comprobante, SerieDocumento, NumeroDocumento, Cliente
                        FROM IN_Comprobante WITH (NOLOCK)
                        WHERE Comprobante IN ({ph})
                        """,
                        chunk,
                    )
                    for cid, serie, num, cli_num in cur.fetchall():
                        s = str(serie or "").strip().upper()
                        n = str(num or "").strip()
                        cn = str(cli_num or "").strip()
                        if cn.endswith(".0"):
                            cn = cn[:-2]
                        _COMP_FISCAL_CACHE[str(cid).strip()] = {
                            "nro_documento": f"{s}-{n}" if (s and n) else f"#{cid}",
                            "cliente_cod": cn,
                        }
        except Exception:
            pass
    return _COMP_FISCAL_CACHE


def _cargar_df_margen_clientes_base(
    db_path: str,
    modo_fecha: str,
    periodo: str,
    dia: str,
    corte_hasta: str,
    fecha_inicio: str,
    fecha_fin: str,
    ubi: str,
    incluir_nc: int,
    reglas: int,
    filtro_intercompany: str,
    scope: DataScope,
) -> tuple[pd.DataFrame, str]:
    import sqlite3

    if not os.path.exists(db_path):
        return pd.DataFrame(), ""

    modo = (modo_fecha or "periodo").strip().lower()
    per_clean = (periodo or "").strip().replace("_", "-")
    dia_clean = (dia or "").strip()
    corte_clean = (corte_hasta or "").strip()[:10]
    f_ini = (fecha_inicio or "").strip()[:10]
    f_fin = (fecha_fin or "").strip()[:10]

    with sqlite3.connect(db_path, timeout=20) as con:
        has_tbl = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='velocimetro_oficial_detalle'"
        ).fetchone()
        if not has_tbl:
            return pd.DataFrame(), ""

        cols_exist = {
            str(r[1]).lower(): str(r[1])
            for r in con.execute("PRAGMA table_info(velocimetro_oficial_detalle)").fetchall()
        }
        def _sel_col(name: str, fallback_sql: str) -> str:
            real = cols_exist.get(name.lower())
            return f"{real} AS {name}" if real else f"{fallback_sql} AS {name}"

        row_max = con.execute(
            "SELECT MAX(substr(CAST(fecha AS TEXT), 1, 10)) FROM velocimetro_oficial_detalle"
        ).fetchone()
        max_fecha = str((row_max and row_max[0]) or "")[:10]

        where_sql = ""
        params: list = []
        etiqueta = ""

        if modo == "rango":
            fi = f_ini or (max_fecha[:8] + "01" if max_fecha else "")
            ff = f_fin or max_fecha
            if fi and ff and fi > ff:
                fi, ff = ff, fi
            where_sql = "substr(CAST(fecha AS TEXT), 1, 10) BETWEEN ? AND ?"
            params = [fi, ff]
            etiqueta = f"Rango {fi} al {ff}"
        elif modo == "dia":
            fd = dia_clean[:10] if len(dia_clean) >= 10 else max_fecha
            where_sql = "substr(CAST(fecha AS TEXT), 1, 10) = ?"
            params = [fd]
            etiqueta = f"Día {fd}"
        elif modo == "mes":
            ym = per_clean[:7] if re.match(r"^\d{4}-\d{2}", per_clean) else (max_fecha[:7] if max_fecha else "")
            partes = ym.split("-")
            if len(partes) == 2 and partes[0].isdigit() and partes[1].isdigit():
                where_sql = "anno = ? AND mes = ?"
                params = [int(partes[0]), int(partes[1])]
                etiqueta = f"Mes {ym}"
            else:
                where_sql = "substr(CAST(fecha AS TEXT), 1, 7) = ?"
                params = [ym]
                etiqueta = f"Mes {ym}"
        else:
            # Modo sincronizado con filtros globales del tablero (periodo + dia/rango + corte_hasta)
            if ".." in dia_clean:
                a, b = [x.strip()[:10] for x in dia_clean.split("..", 1)]
                if a > b:
                    a, b = b, a
                where_sql = "substr(CAST(fecha AS TEXT), 1, 10) BETWEEN ? AND ?"
                params = [a, b]
                etiqueta = f"Rango {a} al {b}"
            elif re.match(r"^\d{4}-\d{2}-\d{2}$", dia_clean):
                where_sql = "substr(CAST(fecha AS TEXT), 1, 10) = ?"
                params = [dia_clean]
                etiqueta = f"Día {dia_clean}"
            elif re.match(r"^\d{4}-\d{2}$", per_clean):
                anno_v, mes_v = int(per_clean[:4]), int(per_clean[5:7])
                if corte_clean and re.match(r"^\d{4}-\d{2}-\d{2}$", corte_clean):
                    where_sql = "anno = ? AND mes = ? AND substr(CAST(fecha AS TEXT), 1, 10) <= ?"
                    params = [anno_v, mes_v, corte_clean]
                    etiqueta = f"{per_clean} (corte al {corte_clean})"
                else:
                    where_sql = "anno = ? AND mes = ?"
                    params = [anno_v, mes_v]
                    etiqueta = f"Periodo {per_clean}"
            elif re.match(r"^\d{4}$", per_clean):
                where_sql = "anno = ?"
                params = [int(per_clean)]
                etiqueta = f"Año {per_clean}"
            else:
                ym_def = max_fecha[:7] if max_fecha else "2026-12"
                anno_v, mes_v = int(ym_def[:4]), int(ym_def[5:7])
                where_sql = "anno = ? AND mes = ?"
                params = [anno_v, mes_v]
                etiqueta = f"Periodo {ym_def}"

        has_costo_mast = "costo_maestro_usd" in cols_exist
        costo_expr = (
            f"COALESCE({cols_exist['costo_maestro_usd']}, 0) AS costo_oficial_usd"
            if has_costo_mast
            else (_sel_col("costo_usd", "0").replace(" AS costo_usd", " AS costo_oficial_usd"))
        )

        select_exprs = ", ".join([
            _sel_col("fecha", "''"),
            _sel_col("fecha_hora", "''"),
            _sel_col("comprobante", "''"),
            _sel_col("tipo_comprobante", "'FA'"),
            _sel_col("doc_fiscal", "''"),
            _sel_col("id_vendedor", "''"),
            _sel_col("vendedor", "''"),
            _sel_col("sucursal", "''"),
            _sel_col("region_mayor", "''"),
            _sel_col("cliente_nombre", "''"),
            _sel_col("cliente_ruc", "''"),
            _sel_col("codigo_repuesto", "''"),
            _sel_col("descripcion_repuesto", "''"),
            _sel_col("cantidad", "1"),
            _sel_col("venta_bruta_usd", "0"),
            _sel_col("notas_credito_usd", "0"),
            _sel_col("venta_neta_usd", "0"),
            costo_expr,
        ])

        df = pd.read_sql_query(
            f"""
            SELECT {select_exprs}
            FROM velocimetro_oficial_detalle
            WHERE {where_sql}
            """,
            con,
            params=params,
        )

    if df.empty:
        return df, etiqueta

    df["costo_usd"] = pd.to_numeric(df["costo_oficial_usd"], errors="coerce").fillna(0.0)

    for col in ("cantidad", "venta_bruta_usd", "notas_credito_usd", "venta_neta_usd", "costo_usd"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    df["Cod_Asesor_Norm"] = df["id_vendedor"].map(
        lambda x: str(x or "").strip().zfill(3) if str(x or "").strip().isdigit() else str(x or "").strip()
    )

    # Filtrar solo asesores comerciales de Repuestos (igual que Tablero General y Velocimetros)
    cods_repuestos = {"001"}
    for k in ASESORES_REPUESTOS.keys():
        s = str(k).strip()
        cods_repuestos.add(s.zfill(3) if s.isdigit() else s)

    vend_up = df["vendedor"].fillna("").astype(str).str.upper()
    es_taller_siniestro = (
        vend_up.str.contains("TALLER", na=False)
        | vend_up.str.contains("SINIESTRO", na=False)
        | vend_up.str.contains("CONCESI", na=False)
    )
    df = df[df["Cod_Asesor_Norm"].isin(cods_repuestos) & (~es_taller_siniestro)].copy()
    if df.empty:
        return df, etiqueta

    # Enriquecer nombre oficial y Ubi desde catalogo de asesores
    def _ubi_row(row):
        info = ASESORES_REPUESTOS.get(row["Cod_Asesor_Norm"])
        if info and info.get("ubi"):
            return str(info["ubi"]).strip().upper()
        reg = str(row.get("region_mayor") or "").strip().upper()
        return reg if reg in {"CENTRO", "NORTE", "SUR"} else "CENTRO"

    def _nom_ase(row):
        info = ASESORES_REPUESTOS.get(row["Cod_Asesor_Norm"])
        if info and info.get("nombre"):
            return str(info["nombre"]).strip()
        return str(row.get("vendedor") or row["Cod_Asesor_Norm"]).strip()

    df["Ubi_Norm"] = df.apply(_ubi_row, axis=1)
    df["Asesor_Nombre"] = df.apply(_nom_ase, axis=1)

    # Blindaje RBAC por alcance de zona / asesor
    if scope.cod_asesor:
        cod_sc = str(scope.cod_asesor).strip().zfill(3) if str(scope.cod_asesor).strip().isdigit() else str(scope.cod_asesor).strip()
        df = df[df["Cod_Asesor_Norm"] == cod_sc].copy()
    elif scope.ubi_scope:
        df = df[df["Ubi_Norm"] == str(scope.ubi_scope).strip().upper()].copy()

    ubi_filt = str(ubi or "").strip().upper()
    if ubi_filt and ubi_filt not in {"TODAS", "TODOS"}:
        df = df[df["Ubi_Norm"] == ubi_filt].copy()

    if df.empty:
        return df, etiqueta

    if not int(incluir_nc or 0):
        tipo_up = df["tipo_comprobante"].fillna("").astype(str).str.strip().str.upper()
        df = df[(tipo_up != "NC") & (df["venta_neta_usd"] >= 0)].copy()

    if df.empty:
        return df, etiqueta

    # Filtro Intercompany (Tracusa / Global Bus / vinculadas)
    ft_mode = str(filtro_intercompany or "excluir").strip().lower()
    if ft_mode != "todos":
        ic_tags = [
            _clasificar_intercompany_cli(r, n)
            for r, n in zip(df["cliente_ruc"].fillna(""), df["cliente_nombre"].fillna(""))
        ]
        if ft_mode == "excluir":
            mask_ic = [t == "" for t in ic_tags]
        elif ft_mode == "solo":
            mask_ic = [t != "" for t in ic_tags]
        elif ft_mode == "solo_tracusa":
            mask_ic = [t == "TRACUSA" for t in ic_tags]
        elif ft_mode == "solo_globalbus":
            mask_ic = [t == "GLOBAL_BUS" for t in ic_tags]
        else:
            mask_ic = [True] * len(ic_tags)
        df = df[mask_ic].copy()

    if df.empty:
        return df, etiqueta

    # Reglas dinamicas de negocio (exclusiones configuradas en Administrador)
    if int(reglas or 0) == 1:
        reglas_dyn = obtener_reglas_activas()
        df["Cliente_Nombre"] = df["cliente_nombre"].fillna("").astype(str)
        df["Cliente_RUC"] = df["cliente_ruc"].fillna("").astype(str)
        df["Mes"] = df["fecha"].fillna("").astype(str).str.slice(0, 7)
        df["Codigo_Repuesto"] = df["codigo_repuesto"].fillna("").astype(str)
        df["Descripcion_Repuesto"] = df["descripcion_repuesto"].fillna("").astype(str)
        df, _ = aplicar_exclusion_clientes(df, reglas_dyn.get("clientes", []))
        df, _ = aplicar_exclusion_productos(df, reglas_dyn.get("productos", []))

    if df.empty:
        return df, etiqueta

    df["cliente_ruc_clean"] = df["cliente_ruc"].fillna("").astype(str).str.strip()
    df["cliente_nom_clean"] = df["cliente_nombre"].fillna("SIN NOMBRE").astype(str).str.strip()
    df["cliente_key"] = np.where(
        df["cliente_ruc_clean"] != "",
        df["cliente_ruc_clean"],
        df["cliente_nom_clean"].str.upper(),
    )
    return df, etiqueta


@router.get("/margen_clientes")
def listar_margen_clientes(
    modo_fecha: str = "periodo",
    periodo: str = "",
    dia: str = "",
    corte_hasta: str = "",
    fecha_inicio: str = "",
    fecha_fin: str = "",
    ubi: str = "",
    asesor: str = "",
    umbral_mg: float = 20.0,
    solo_bajos: int = 0,
    incluir_nc: int = 1,
    reglas: int = 1,
    filtro_intercompany: str = "todos",
    scope: DataScope = Depends(get_data_scope),
):
    if not (scope.ver_costos and scope.ver_margen):
        raise HTTPException(
            status_code=403,
            detail="Acceso restringido: tu rol no tiene permisos para auditar costos y márgenes por cliente.",
        )

    df_all, etiqueta = _cargar_df_margen_clientes_base(
        db_path=settings.db_cache,
        modo_fecha=modo_fecha,
        periodo=periodo,
        dia=dia,
        corte_hasta=corte_hasta,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        ubi=ubi,
        incluir_nc=incluir_nc,
        reglas=reglas,
        filtro_intercompany=filtro_intercompany,
        scope=scope,
    )

    vacio = {
        "ok": True,
        "etiqueta_periodo": etiqueta,
        "umbral_mg": umbral_mg,
        "asesores": [],
        "kpis": {
            "total_clientes": 0,
            "clientes_bajos": 0,
            "clientes_negativos": 0,
            "venta_bruta_usd": 0.0,
            "nc_usd": 0.0,
            "venta_neta_usd": 0.0,
            "costo_usd": 0.0,
            "margen_usd": 0.0,
            "mg_pct": 0.0,
            "mg_sin_bajos_pct": 0.0,
            "arrastre_bajos_pts": 0.0,
        },
        "clientes": [],
    }
    if df_all.empty:
        return vacio

    # Resumen de asesores disponibles en el rango seleccionado (para el selector Nvendedor)
    grp_ase = df_all.groupby(["Cod_Asesor_Norm", "Asesor_Nombre", "Ubi_Norm"], as_index=False).agg(
        venta_neta_usd=("venta_neta_usd", "sum"),
        costo_usd=("costo_usd", "sum"),
    )
    grp_ase_cli = df_all.groupby(["Cod_Asesor_Norm", "cliente_key"], as_index=False).agg(
        v_cli=("venta_neta_usd", "sum"),
        c_cli=("costo_usd", "sum"),
    )
    bajos_por_ase: dict[str, int] = {}
    for _, rc in grp_ase_cli.iterrows():
        vn = float(rc["v_cli"] or 0.0)
        cs = float(rc["c_cli"] or 0.0)
        if vn > 0.5:
            mp = ((vn - cs) / vn) * 100.0
            if mp < umbral_mg:
                ca = str(rc["Cod_Asesor_Norm"])
                bajos_por_ase[ca] = bajos_por_ase.get(ca, 0) + 1

    asesores_out = []
    for _, ra in grp_ase.iterrows():
        vn = round(float(ra["venta_neta_usd"] or 0.0), 2)
        cs = round(float(ra["costo_usd"] or 0.0), 2)
        if abs(vn) < 0.01 and abs(cs) < 0.01:
            continue
        mg = round(vn - cs, 2)
        mp = round((mg / vn) * 100.0, 2) if vn > 0 else 0.0
        ca = str(ra["Cod_Asesor_Norm"])
        asesores_out.append({
            "cod": ca,
            "nombre": str(ra["Asesor_Nombre"]),
            "ubi": str(ra["Ubi_Norm"]),
            "venta_neta_usd": vn,
            "margen_usd": mg,
            "mg_pct": mp,
            "clientes_bajos": bajos_por_ase.get(ca, 0),
        })
    asesores_out.sort(key=lambda x: (-x["clientes_bajos"], -x["venta_neta_usd"]))

    # Filtrar por asesor si se especifico (por codigo 576 o nombre Deybi Lopez)
    ase_q = str(asesor or "").strip()
    df = df_all
    if ase_q:
        if ase_q.isdigit():
            df = df_all[df_all["Cod_Asesor_Norm"] == ase_q.zfill(3)].copy()
        else:
            ase_up = ase_q.upper()
            df = df_all[
                (df_all["Asesor_Nombre"].str.upper() == ase_up)
                | (df_all["vendedor"].fillna("").astype(str).str.strip().str.upper() == ase_up)
                | (df_all["Cod_Asesor_Norm"].str.upper() == ase_up)
            ].copy()

    if df.empty:
        vacio["asesores"] = asesores_out
        return vacio

    df["es_nc_flag"] = df["tipo_comprobante"].fillna("").astype(str).str.strip().str.upper() == "NC"
    df["comp_clean"] = df["comprobante"].fillna("").astype(str).str.strip()

    tot_bruta = float(df["venta_bruta_usd"].sum())
    tot_nc = float(df["notas_credito_usd"].sum())
    tot_neta = float(df["venta_neta_usd"].sum())
    tot_costo = float(df["costo_usd"].sum())
    tot_mg = tot_neta - tot_costo
    tot_mg_pct = (tot_mg / tot_neta * 100.0) if tot_neta > 0 else 0.0

    # Agrupar exactamente por Cliente (igual a la tabla dinamica de Spring ERP)
    grp_cli = df.groupby("cliente_key", as_index=False).agg(
        cliente_ruc=("cliente_ruc_clean", "first"),
        cliente_nombre=("cliente_nom_clean", "first"),
        asesor_principal=("Asesor_Nombre", "first"),
        cod_asesor=("Cod_Asesor_Norm", "first"),
        ubi=("Ubi_Norm", "first"),
        sede=("sucursal", "first"),
        ult_fecha=("fecha", "max"),
        monto_bruto_usd=("venta_bruta_usd", "sum"),
        nc_usd=("notas_credito_usd", "sum"),
        venta_neta_usd=("venta_neta_usd", "sum"),
        costo_usd=("costo_usd", "sum"),
        items_cnt=("codigo_repuesto", "size"),
        docs_total=("comp_clean", "nunique"),
    )

    # Contar FA vs NC por cliente
    docs_nc_map = (
        df[df["es_nc_flag"]].groupby("cliente_key")["comp_clean"].nunique().to_dict()
    )

    clientes_all = []
    neta_sin_bajos = tot_neta
    costo_sin_bajos = tot_costo
    cnt_bajos = 0
    cnt_neg = 0

    for _, r in grp_cli.iterrows():
        bruta = round(float(r["monto_bruto_usd"] or 0.0), 2)
        nc_v = round(float(r["nc_usd"] or 0.0), 2)
        neta = round(float(r["venta_neta_usd"] or 0.0), 2)
        costo = round(float(r["costo_usd"] or 0.0), 2)
        if abs(neta) < 0.01 and abs(bruta) < 0.01 and abs(costo) < 0.01:
            continue

        mg = round(neta - costo, 2)
        ckey = str(r["cliente_key"])
        n_nc = int(docs_nc_map.get(ckey, 0))
        n_tot = int(r["docs_total"] or 0)
        n_fa = max(0, n_tot - n_nc)

        es_devolucion_pura = (neta < 0) and (bruta < 0.01 or n_fa == 0)
        if neta > 0:
            mg_pct = round((mg / neta) * 100.0, 2)
        elif neta < 0:
            # En devolucion neta (NC de factura de otro mes), mostrar el % MG real del documento devuelto
            mg_pct = round(((abs(neta) - abs(costo)) / abs(neta)) * 100.0, 2)
        else:
            mg_pct = 0.0

        # Cuantos puntos porcentuales mueve este cliente al % MG total del asesor/seleccion
        rem_neta = tot_neta - neta
        rem_mg = tot_mg - mg
        mg_pct_sin_cli = (rem_mg / rem_neta * 100.0) if rem_neta > 1.0 else tot_mg_pct
        impacto_pts = round(tot_mg_pct - mg_pct_sin_cli, 2)

        # Solo marcar como "MG BAJO" ventas reales con margen bajo o perdida comercial real (no devoluciones NC puras de margen normal)
        es_bajo = (not es_devolucion_pura) and ((neta > 0.5 and mg_pct < umbral_mg) or (neta >= 0 and mg < -0.5))
        if es_bajo:
            cnt_bajos += 1
            neta_sin_bajos -= neta
            costo_sin_bajos -= costo
        if (not es_devolucion_pura) and (mg < -0.01 or (neta > 0 and mg_pct < 0)):
            cnt_neg += 1

        clientes_all.append({
            "cliente_key": ckey,
            "cliente_ruc": str(r["cliente_ruc"] or ""),
            "cliente_nombre": str(r["cliente_nombre"] or "-"),
            "asesor": str(r["asesor_principal"] or "-"),
            "cod_asesor": str(r["cod_asesor"] or ""),
            "ubi": str(r["ubi"] or ""),
            "sede": str(r["sede"] or ""),
            "ult_fecha": str(r["ult_fecha"] or "")[:10],
            "docs_fa": n_fa,
            "docs_nc": n_nc,
            "items_cnt": int(r["items_cnt"] or 0),
            "monto_bruto_usd": bruta,
            "nc_usd": nc_v,
            "venta_neta_usd": neta,
            "costo_usd": costo,
            "margen_usd": mg,
            "mg_pct": mg_pct,
            "impacto_mg_pts": impacto_pts,
            "es_bajo": bool(es_bajo),
            "es_nc_pura": bool(es_devolucion_pura),
        })

    mg_sin_bajos_pct = (
        round(((neta_sin_bajos - costo_sin_bajos) / neta_sin_bajos) * 100.0, 2)
        if neta_sin_bajos > 1.0
        else round(tot_mg_pct, 2)
    )
    arrastre_pts = round(tot_mg_pct - mg_sin_bajos_pct, 2)

    salida = [c for c in clientes_all if c["es_bajo"]] if int(solo_bajos or 0) == 1 else clientes_all
    # Orden por defecto: igual que la tabla dinamica de Excel (por Venta Neta descendente)
    salida.sort(key=lambda x: -x["venta_neta_usd"])

    return {
        "ok": True,
        "etiqueta_periodo": etiqueta,
        "umbral_mg": umbral_mg,
        "asesores": asesores_out,
        "kpis": {
            "total_clientes": len(clientes_all),
            "clientes_bajos": cnt_bajos,
            "clientes_negativos": cnt_neg,
            "venta_bruta_usd": round(tot_bruta, 2),
            "nc_usd": round(tot_nc, 2),
            "venta_neta_usd": round(tot_neta, 2),
            "costo_usd": round(tot_costo, 2),
            "margen_usd": round(tot_mg, 2),
            "mg_pct": round(tot_mg_pct, 2),
            "mg_sin_bajos_pct": round(mg_sin_bajos_pct, 2),
            "arrastre_bajos_pts": arrastre_pts,
        },
        "clientes": salida,
    }


@router.get("/margen_clientes/detalle")
def obtener_detalle_margen_cliente(
    cliente_key: str,
    modo_fecha: str = "periodo",
    periodo: str = "",
    dia: str = "",
    corte_hasta: str = "",
    fecha_inicio: str = "",
    fecha_fin: str = "",
    ubi: str = "",
    asesor: str = "",
    incluir_nc: int = 1,
    reglas: int = 1,
    filtro_intercompany: str = "todos",
    scope: DataScope = Depends(get_data_scope),
):
    if not (scope.ver_costos and scope.ver_margen):
        raise HTTPException(
            status_code=403,
            detail="Acceso restringido: tu rol no tiene permisos para auditar costos y repuestos por factura.",
        )

    ck = str(cliente_key or "").strip()
    if not ck:
        return {"ok": False, "error": "cliente_key requerido", "facturas": [], "repuestos": []}

    df_all, etiqueta = _cargar_df_margen_clientes_base(
        db_path=settings.db_cache,
        modo_fecha=modo_fecha,
        periodo=periodo,
        dia=dia,
        corte_hasta=corte_hasta,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        ubi=ubi,
        incluir_nc=incluir_nc,
        reglas=reglas,
        filtro_intercompany=filtro_intercompany,
        scope=scope,
    )
    if df_all.empty:
        return {"ok": True, "etiqueta_periodo": etiqueta, "cliente_cod": "", "facturas": [], "repuestos": []}

    ase_q = str(asesor or "").strip()
    df = df_all
    if ase_q:
        if ase_q.isdigit():
            df = df_all[df_all["Cod_Asesor_Norm"] == ase_q.zfill(3)].copy()
        else:
            ase_up = ase_q.upper()
            df = df_all[
                (df_all["Asesor_Nombre"].str.upper() == ase_up)
                | (df_all["vendedor"].fillna("").astype(str).str.strip().str.upper() == ase_up)
                | (df_all["Cod_Asesor_Norm"].str.upper() == ase_up)
            ].copy()

    df_cli = df[
        (df["cliente_key"] == ck)
        | (df["cliente_ruc_clean"] == ck)
        | (df["cliente_nom_clean"].str.upper() == ck.upper())
    ].copy()

    if df_cli.empty:
        return {"ok": True, "etiqueta_periodo": etiqueta, "cliente_cod": "", "facturas": [], "repuestos": []}

    comp_ids = df_cli["comprobante"].fillna("").astype(str).str.strip().unique().tolist()
    fiscal_map = _enriquecer_comprobantes_spring(comp_ids)

    cliente_cod_spring = ""
    for cid in comp_ids:
        info_f = fiscal_map.get(cid)
        if info_f and info_f.get("cliente_cod"):
            cliente_cod_spring = info_f["cliente_cod"]
            break

    facturas_acc: dict[str, dict] = {}
    repuestos_out = []

    for _, r in df_cli.iterrows():
        cid = str(r["comprobante"] or "").strip()
        doc_f = str(r.get("doc_fiscal") or "").strip()
        info_sp = fiscal_map.get(cid, {})
        nro_doc = info_sp.get("nro_documento") or doc_f or (f"#{cid}" if cid else "-")
        tipo = str(r["tipo_comprobante"] or "FA").strip().upper()
        fecha_d = str(r["fecha"] or "")[:10]
        fh = str(r["fecha_hora"] or "")
        hora_d = fh[11:16] if len(fh) >= 16 else ""
        vend = str(r["Asesor_Nombre"] or r["vendedor"] or "-")
        suc = str(r["sucursal"] or r["Ubi_Norm"] or "-")
        cant = round(float(r["cantidad"] or 0.0), 2)
        bruta = round(float(r["venta_bruta_usd"] or 0.0), 2)
        nc_v = round(float(r["notas_credito_usd"] or 0.0), 2)
        neta = round(float(r["venta_neta_usd"] or 0.0), 2)
        costo = round(float(r["costo_usd"] or 0.0), 2)
        mg = round(neta - costo, 2)
        es_nc_item = (tipo == "NC") or (neta < 0)
        if abs(neta) > 0.01:
            mg_pct = round(((abs(neta) - abs(costo)) / abs(neta)) * 100.0, 2) if es_nc_item else round((mg / neta) * 100.0, 2)
        else:
            mg_pct = 0.0

        qty_abs = abs(cant) if abs(cant) > 0 else 1.0
        p_unit = round(abs(neta) / qty_abs, 2)
        c_unit = round(abs(costo) / qty_abs, 2)

        fkey = f"{cid}|{tipo}"
        if fkey not in facturas_acc:
            facturas_acc[fkey] = {
                "comprobante": cid,
                "nro_documento": nro_doc,
                "tipo": tipo,
                "fecha": fecha_d,
                "hora": hora_d,
                "asesor": vend,
                "sucursal": suc,
                "items_cnt": 0,
                "unidades": 0.0,
                "monto_bruto_usd": 0.0,
                "nc_usd": 0.0,
                "venta_neta_usd": 0.0,
                "costo_usd": 0.0,
                "margen_usd": 0.0,
                "mg_pct": 0.0,
            }
        fa = facturas_acc[fkey]
        fa["items_cnt"] += 1
        fa["unidades"] = round(fa["unidades"] + cant, 2)
        fa["monto_bruto_usd"] = round(fa["monto_bruto_usd"] + bruta, 2)
        fa["nc_usd"] = round(fa["nc_usd"] + nc_v, 2)
        fa["venta_neta_usd"] = round(fa["venta_neta_usd"] + neta, 2)
        fa["costo_usd"] = round(fa["costo_usd"] + costo, 2)

        repuestos_out.append({
            "comprobante": cid,
            "nro_documento": nro_doc,
            "tipo": tipo,
            "fecha": fecha_d,
            "hora": hora_d,
            "asesor": vend,
            "sucursal": suc,
            "codigo": str(r["codigo_repuesto"] or "-").strip(),
            "descripcion": str(r["descripcion_repuesto"] or "-").strip(),
            "cantidad": cant,
            "precio_unit_usd": p_unit,
            "costo_unit_usd": c_unit,
            "monto_bruto_usd": bruta,
            "nc_usd": nc_v,
            "venta_neta_usd": neta,
            "costo_usd": costo,
            "margen_usd": mg,
            "mg_pct": mg_pct,
        })

    facturas_out = []
    for fa in facturas_acc.values():
        fa["margen_usd"] = round(fa["venta_neta_usd"] - fa["costo_usd"], 2)
        if abs(fa["venta_neta_usd"]) > 0.01:
            if fa["tipo"] == "NC" or fa["venta_neta_usd"] < 0:
                fa["mg_pct"] = round(((abs(fa["venta_neta_usd"]) - abs(fa["costo_usd"])) / abs(fa["venta_neta_usd"])) * 100.0, 2)
            else:
                fa["mg_pct"] = round((fa["margen_usd"] / fa["venta_neta_usd"]) * 100.0, 2)
        else:
            fa["mg_pct"] = 0.0
        facturas_out.append(fa)

    facturas_out.sort(key=lambda x: (x["fecha"], x["hora"], x["comprobante"]), reverse=True)
    repuestos_out.sort(key=lambda x: (1 if (x["tipo"] == "NC" or x["venta_neta_usd"] < 0) else 0, x["mg_pct"], -abs(x["venta_neta_usd"])))

    return {
        "ok": True,
        "etiqueta_periodo": etiqueta,
        "cliente_cod": cliente_cod_spring,
        "facturas": facturas_out,
        "repuestos": repuestos_out,
    }


@router.get("/auditoria_cambios_vendedor_erp")
def auditar_cambios_vendedor_erp(
    periodo: str = "",
    scope: DataScope = Depends(get_data_scope),
):
    """Compara en vivo IN_Comprobante.Vendedor contra CR_inComprobanteAcum.Vendedor y el cache local SQLite
    para validar reasignaciones de facturas realizadas por Sistemas en Spring ERP."""
    import sqlite3
    from datetime import date, datetime

    if scope.rol not in {"ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL", "JEFE_ZONA"}:
        raise HTTPException(status_code=403, detail="Permiso insuficiente para auditar cambios ERP.")

    per = (periodo or "").strip().replace("_", "-")
    hoy = datetime.now()
    if re.match(r"^\d{4}-\d{2}$", per):
        anno_v, mes_v = int(per[:4]), int(per[5:7])
    else:
        anno_v, mes_v = hoy.year, hoy.month
        per = f"{anno_v}-{mes_v:02d}"

    f_ini = date(anno_v, mes_v, 1).isoformat()
    f_fin = (date(anno_v + 1, 1, 1) if mes_v == 12 else date(anno_v, mes_v + 1, 1)).isoformat()

    mapa_nom = {
        (str(k).strip().zfill(3) if str(k).strip().isdigit() else str(k).strip()): str(v.get("nombre") or k)
        for k, v in ASESORES_REPUESTOS.items()
    }
    def _nom(cod_raw: str, fallback: str = "") -> str:
        c = str(cod_raw or "").strip()
        cn = c.zfill(3) if c.isdigit() else c
        return mapa_nom.get(cn) or (fallback.strip() if fallback else cn)

    cambios_raw = []
    try:
        from app_embudo.integrations.spring_erp import spring_erp_cursor

        with spring_erp_cursor() as cur:
            cur.execute(
                """
                SELECT
                    IC.Comprobante,
                    LTRIM(RTRIM(ISNULL(IC.TipoComprobante, 'FA'))) AS Tipo,
                    LTRIM(RTRIM(ISNULL(IC.SerieDocumento, ''))) AS Serie,
                    LTRIM(RTRIM(CAST(ISNULL(IC.NumeroDocumento, '') AS VARCHAR(30)))) AS Numero,
                    CONVERT(VARCHAR(10), IC.FechaEmision, 23) AS Fecha,
                    LTRIM(RTRIM(ISNULL(IC.ClienteNombres, ''))) AS Cliente,
                    LTRIM(RTRIM(ISNULL(IC.ClienteRUC, ''))) AS RUC,
                    LTRIM(RTRIM(ISNULL(CAST(CR.Vendedor AS VARCHAR(20)), ''))) AS Vend_Cubo_Anterior,
                    LTRIM(RTRIM(ISNULL(CR.Nvendedor, ''))) AS Nom_Cubo_Anterior,
                    LTRIM(RTRIM(ISNULL(CAST(IC.Vendedor AS VARCHAR(20)), ''))) AS Vend_Factura_Actual,
                    CAST(ISNULL((
                        SELECT SUM(CD.MontoBrutoExt - CD.MontoDescuentoExt)
                        FROM IN_ComprobanteDetalle CD WITH (NOLOCK)
                        WHERE CD.UnidadReplicacion = IC.UnidadReplicacion
                          AND CD.companyowner = IC.companyowner
                          AND CD.Comprobante = IC.Comprobante
                          AND CD.TipoComponente = 'A'
                    ), 0) * CASE WHEN LTRIM(RTRIM(ISNULL(IC.TipoComprobante, ''))) = 'NC' THEN -1 ELSE 1 END AS FLOAT) AS Venta_Neta_USD
                FROM IN_Comprobante IC WITH (NOLOCK)
                INNER JOIN CR_inComprobanteAcum CR WITH (NOLOCK)
                    ON CR.UnidadReplicacion = IC.UnidadReplicacion
                   AND CR.companyowner = IC.companyowner
                   AND CR.Comprobante = IC.Comprobante
                WHERE IC.FechaEmision >= ? AND IC.FechaEmision < ?
                  AND LTRIM(RTRIM(ISNULL(IC.Estado, ''))) <> 'AN'
                  AND LTRIM(RTRIM(ISNULL(CAST(IC.Vendedor AS VARCHAR(20)), ''))) <> LTRIM(RTRIM(ISNULL(CAST(CR.Vendedor AS VARCHAR(20)), '')))
                ORDER BY IC.FechaEmision DESC, IC.Comprobante DESC
                """,
                (f_ini, f_fin),
            )
            cambios_raw = cur.fetchall()
    except Exception as exc:
        return {"ok": False, "error": f"No se pudo consultar Spring ERP en vivo: {exc}", "periodo": per, "items": []}

    # Consultar estado actual en nuestro cache local SQLite
    local_vod = {}
    if os.path.exists(settings.db_cache) and cambios_raw:
        cids = [str(r[0]).strip() for r in cambios_raw]
        ph = ",".join("?" for _ in cids)
        try:
            with sqlite3.connect(settings.db_cache, timeout=15) as con:
                for cid_s, id_v, nom_v in con.execute(
                    f"SELECT DISTINCT TRIM(CAST(comprobante AS TEXT)), TRIM(CAST(id_vendedor AS TEXT)), vendedor FROM velocimetro_oficial_detalle WHERE TRIM(CAST(comprobante AS TEXT)) IN ({ph})",
                    tuple(cids),
                ).fetchall():
                    local_vod[str(cid_s)] = (str(id_v or "").zfill(3) if str(id_v or "").isdigit() else str(id_v or ""), str(nom_v or ""))
        except Exception:
            pass

    items = []
    pendientes_sync = 0
    for r in cambios_raw:
        cid = str(r[0]).strip()
        serie, num = str(r[2] or "").strip(), str(r[3] or "").strip()
        nro_doc = f"{serie}-{num}" if (serie and num) else f"#{cid}"
        cod_ant = str(r[7] or "").strip()
        cod_ant_n = cod_ant.zfill(3) if cod_ant.isdigit() else cod_ant
        cod_act = str(r[9] or "").strip()
        cod_act_n = cod_act.zfill(3) if cod_act.isdigit() else cod_act

        loc_cod, loc_nom = local_vod.get(cid, ("", ""))
        contabilizado = (loc_cod == cod_act_n)
        if not contabilizado:
            pendientes_sync += 1

        items.append({
            "comprobante": cid,
            "tipo": str(r[1] or "FA"),
            "nro_documento": nro_doc,
            "fecha": str(r[4] or ""),
            "cliente": str(r[5] or "-"),
            "ruc": str(r[6] or ""),
            "cod_anterior": cod_ant_n,
            "asesor_anterior": _nom(cod_ant_n, str(r[8] or "")),
            "cod_actual_erp": cod_act_n,
            "asesor_actual_erp": _nom(cod_act_n),
            "cod_en_sistema": loc_cod or "-",
            "asesor_en_sistema": loc_nom or (_nom(loc_cod) if loc_cod else "Pendiente sync"),
            "venta_neta_usd": round(float(r[10] or 0.0), 2),
            "contabilizado": contabilizado,
        })

    return {
        "ok": True,
        "periodo": per,
        "total_cambios": len(items),
        "pendientes_sync": pendientes_sync,
        "total_reasignado_usd": round(sum(x["venta_neta_usd"] for x in items), 2),
        "items": items,
    }
