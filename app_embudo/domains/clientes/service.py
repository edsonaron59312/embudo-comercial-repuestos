import pandas as pd


def _col_primera_disponible(df, candidatas):
    for c in candidatas:
        if c in df.columns:
            return c
    return None



def _mapa_asesores_repuestos():
    from app_embudo.config import ASESORES_REPUESTOS
    mapa = {}
    for k, v in (ASESORES_REPUESTOS or {}).items():
        cod = str(k).strip().zfill(3) if str(k).strip().isdigit() else str(k).strip()
        if isinstance(v, dict):
            nom = str(v.get("nombre") or v.get("Asesor") or v.get("name") or cod).strip()
            zona = str(v.get("zona") or v.get("Zona") or "-").strip()
            ubi = str(v.get("ubi") or v.get("Ubi") or "").strip().upper()
            est = str(v.get("estado") or v.get("Estado") or "ACTIVO").strip().upper()
        elif isinstance(v, (tuple, list)):
            nom = str(v[0]).strip() if len(v) > 0 else cod
            zona = str(v[1]).strip() if len(v) > 1 else "-"
            ubi = str(v[2]).strip().upper() if len(v) > 2 else ""
            est = str(v[3]).strip().upper() if len(v) > 3 else "ACTIVO"
        else:
            nom, zona, ubi, est = str(v).strip(), "-", "", "ACTIVO"
        mapa[cod] = {"nombre": nom, "zona": zona, "ubi": ubi, "estado": est}
    return mapa



def _preparar_df_clientes(df, periodo_lbl="", aplicar_reglas=True, reglas_activas=None):
    if df is None or df.empty:
        return pd.DataFrame()
    df = df.copy()

    # 1. Filtro estricto: SOLO ASESORES DE REPUESTOS
    mapa_rep = _mapa_asesores_repuestos()
    cods_permitidos = set(mapa_rep.keys()) - {"030"}

    if "Cod_Asesor" in df.columns:
        df["Cod_Asesor_Norm"] = df["Cod_Asesor"].astype(str).str.extract(r"(\d+)")[0].fillna("").str.zfill(3)
    elif "Cod_Asesor_Norm" in df.columns:
        df["Cod_Asesor_Norm"] = df["Cod_Asesor_Norm"].astype(str).str.extract(r"(\d+)")[0].fillna("").str.zfill(3)
    else:
        return pd.DataFrame()

    df = df[df["Cod_Asesor_Norm"].isin(cods_permitidos)].copy()
    if df.empty:
        return df

    # 2. Aplicar reglas de negocio activas (clientes y productos excluidos)
    if periodo_lbl and "Mes" not in df.columns:
        df["Mes"] = str(periodo_lbl).replace("_", "-")

    if aplicar_reglas:
        from app_embudo.core.business_rules import (
            aplicar_exclusion_clientes,
            aplicar_exclusion_productos,
            obtener_reglas_activas,
        )
        reglas = reglas_activas if reglas_activas is not None else obtener_reglas_activas()
        df, _ = aplicar_exclusion_clientes(df, reglas.get("clientes", []))
        df, _ = aplicar_exclusion_productos(df, reglas.get("productos", []))
        if df.empty:
            return df

    # 3. Calculos financieros y normalizacion con catalogo de Repuestos
    cant_fac = pd.to_numeric(df.get("Cantidad_Facturada_Real", 0), errors="coerce").fillna(0.0)
    cant_nc = pd.to_numeric(df.get("Cantidad_NC_Real", 0), errors="coerce").fillna(0.0).abs()
    costo_u = pd.to_numeric(df.get("Costo_Ref_Unit_USD", 0), errors="coerce").fillna(0.0)
    df["Venta_Real_USD"] = pd.to_numeric(df.get("Monto_Neto_Post_NC_USD", 0), errors="coerce").fillna(0.0)
    df["Costo_Real_USD"] = (cant_fac - cant_nc).clip(lower=0.0) * costo_u
    df["Margen_Real_USD"] = df["Venta_Real_USD"] - df["Costo_Real_USD"]
    df["Monto_Ped_USD"] = pd.to_numeric(df.get("Monto_Pedido_Neto_USD", 0), errors="coerce").fillna(0.0)

    if "Fecha_Pedido" in df.columns:
        df["Dia"] = df["Fecha_Pedido"].astype(str).str.slice(0, 10)
    elif "Fecha_Factura" in df.columns:
        df["Dia"] = df["Fecha_Factura"].astype(str).str.slice(0, 10)
    else:
        df["Dia"] = ""

    col_cli = _col_primera_disponible(df, ["Cliente_Nombre", "Razon_Social", "Cliente"])
    df["Cli_Norm"] = df[col_cli].fillna("").astype(str).str.strip() if col_cli else ""

    col_ruc = _col_primera_disponible(df, ["Cliente_RUC", "RUC", "Documento_Cliente", "Cod_Cliente", "Cliente_Doc"])
    df["Ruc_Norm"] = df[col_ruc].fillna("").astype(str).str.strip() if col_ruc else ""

    df["Ase_Norm"] = df["Cod_Asesor_Norm"].map(lambda c: mapa_rep.get(c, {}).get("nombre", c))
    df["Zona_Norm"] = df["Cod_Asesor_Norm"].map(lambda c: mapa_rep.get(c, {}).get("zona", "-"))
    df["Ubi_Norm"] = df["Cod_Asesor_Norm"].map(lambda c: mapa_rep.get(c, {}).get("ubi", ""))
    df["Est_Norm"] = df["Cod_Asesor_Norm"].map(lambda c: mapa_rep.get(c, {}).get("estado", "ACTIVO"))

    return df[df["Cli_Norm"] != ""].copy()



def _filtrar_scope_clientes(df, ubi="", asesor="", zona="", estado_asesor=""):
    if df.empty:
        return df
    out = df
    u = (ubi or "").strip().upper()
    if u and u not in ("TODAS", "TODOS", "ALL", "*") and "Ubi_Norm" in out.columns and (out["Ubi_Norm"] != "").any():
        out = out[out["Ubi_Norm"] == u]
    z = (zona or "").strip().upper()
    if z and z not in ("TODAS", "TODOS", "ALL", "*") and "Zona_Norm" in out.columns:
        out = out[out["Zona_Norm"].astype(str).str.upper() == z]
    est = (estado_asesor or "").strip().upper()
    if est and est not in ("TODAS", "TODOS", "ALL", "*") and "Est_Norm" in out.columns:
        out = out[out["Est_Norm"].astype(str).str.upper() == est]
    a = (asesor or "").strip()
    if a:
        a_up = a.upper()
        cod_norm = a.zfill(3) if a.isdigit() else a_up
        mask = pd.Series(False, index=out.index)
        if "Ase_Norm" in out.columns:
            mask |= out["Ase_Norm"].astype(str).str.upper() == a_up
        if "Cod_Asesor_Norm" in out.columns:
            mask |= out["Cod_Asesor_Norm"].astype(str).str.upper() == cod_norm
        out = out[mask]
    return out
