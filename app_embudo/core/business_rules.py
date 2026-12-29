import re
import pandas as pd
from app_embudo.core.db import get_config_conn


def obtener_reglas_activas():
    conn = get_config_conn()
    cli = [dict(r) for r in conn.execute("SELECT * FROM reglas_clientes_excluidos ORDER BY id DESC").fetchall()]
    prod = [dict(r) for r in conn.execute("SELECT * FROM reglas_productos_especiales ORDER BY id DESC").fetchall()]
    conn.close()
    return {"clientes": cli, "productos": prod}


def _match_texto(serie, patron, tipo_match):
    s = serie.fillna("").astype(str).str.upper().str.strip()
    pat = str(patron or "").strip().upper()
    if not pat:
        return pd.Series(False, index=serie.index)
    if tipo_match == "EXACTO":
        return s == pat
    return s.str.contains(re.escape(pat), regex=True, na=False)


def aplicar_exclusion_clientes(df, reglas_cli):
    if df is not None and not df.empty and 'Cliente_Nombre' in df.columns:
        mask_hard = df['Cliente_Nombre'].astype(str).str.upper().str.contains('DEL CASTILLO', na=False)
        if mask_hard.any():
            df = df[~mask_hard].copy()
    if df.empty or not reglas_cli:
        return df, 0
    activas = [r for r in reglas_cli if int(r.get("activo", 0)) == 1]
    if not activas:
        return df, 0

    excluir = pd.Series(False, index=df.index)
    has_nom = "Cliente_Nombre" in df.columns
    has_ruc = "Cliente_RUC" in df.columns
    has_cod = "Cliente_Cod" in df.columns
    has_ase = "Cod_Asesor_Norm" in df.columns
    has_mes = "Mes" in df.columns

    for r in activas:
        m = pd.Series(False, index=df.index)
        pat_clean = str(r["patron_cliente"] or "").strip().upper()
        if has_nom:
            m |= _match_texto(df["Cliente_Nombre"], r["patron_cliente"], r["tipo_match"])
        if has_ruc and pat_clean:
            m |= df["Cliente_RUC"].fillna("").astype(str).str.strip().str.replace(r"\.0$", "", regex=True).str.upper() == pat_clean
        if has_cod and pat_clean:
            m |= df["Cliente_Cod"].fillna("").astype(str).str.strip().str.replace(r"\.0$", "", regex=True).str.upper() == pat_clean

        scope = str(r.get("cod_asesor_scope") or "").strip()
        if scope and has_ase:
            m &= df["Cod_Asesor_Norm"].fillna("").astype(str) == scope.zfill(3)

        p_desde = str(r.get("periodo_desde") or "").strip()
        if p_desde and has_mes:
            m &= df["Mes"].fillna("").astype(str) >= p_desde

        p_hasta = str(r.get("periodo_hasta") or "").strip()
        if p_hasta and has_mes:
            m &= df["Mes"].fillna("").astype(str) <= p_hasta

        excluir |= m

    n_exc = int(excluir.sum())
    return (df[~excluir], n_exc) if n_exc > 0 else (df, 0)


def aplicar_exclusion_productos(df, reglas_prod):
    if df.empty or not reglas_prod:
        return df, 0
    activas = [
        r for r in reglas_prod
        if int(r.get("activo", 0)) == 1 and int(r.get("excluir_de_embudo", 0)) == 1
    ]
    if not activas:
        return df, 0

    excluir = pd.Series(False, index=df.index)
    # Evaluar primero CODIGO exacto para que tenga prioridad de campaña sobre DESCRIPCION generica (ej. ENJPAN01 vs PANETON)
    activas_ord = sorted(
        activas,
        key=lambda r: 0 if str(r.get("tipo_match") or "").upper() in ("CODIGO", "CODIGO_CONTIENE") else 1,
    )
    for r in activas_ord:
        tmatch = str(r.get("tipo_match") or "DESCRIPCION").upper()
        if tmatch == "CODIGO" and "Codigo_Repuesto" in df.columns:
            m = _match_texto(df["Codigo_Repuesto"], r["patron_producto"], "EXACTO")
        elif tmatch == "CODIGO_CONTIENE" and "Codigo_Repuesto" in df.columns:
            m = _match_texto(df["Codigo_Repuesto"], r["patron_producto"], "CONTIENE")
        elif "Descripcion_Repuesto" in df.columns:
            m = _match_texto(df["Descripcion_Repuesto"], r["patron_producto"], "CONTIENE")
        else:
            m = pd.Series(False, index=df.index)
        excluir |= m

    n_exc = int(excluir.sum())
    return (df[~excluir], n_exc) if n_exc > 0 else (df, 0)


def filtrar_items_promocion(df, reglas_prod):
    if df.empty or not reglas_prod:
        return df.iloc[0:0].copy()
    activas = [
        r for r in reglas_prod
        if int(r.get("activo", 0)) == 1 and int(r.get("rastrear_en_promos", 0)) == 1
    ]
    if not activas:
        return df.iloc[0:0].copy()

    incluir = pd.Series(False, index=df.index)
    campana = pd.Series("", index=df.index, dtype="object")

    # Evaluar primero CODIGO exacto para que tenga prioridad de campaña sobre DESCRIPCION generica (ej. ENJPAN01 vs PANETON)
    activas_ord = sorted(
        activas,
        key=lambda r: 0 if str(r.get("tipo_match") or "").upper() in ("CODIGO", "CODIGO_CONTIENE") else 1,
    )
    for r in activas_ord:
        tmatch = str(r.get("tipo_match") or "DESCRIPCION").upper()
        if tmatch == "CODIGO" and "Codigo_Repuesto" in df.columns:
            m = _match_texto(df["Codigo_Repuesto"], r["patron_producto"], "EXACTO")
        elif tmatch == "CODIGO_CONTIENE" and "Codigo_Repuesto" in df.columns:
            m = _match_texto(df["Codigo_Repuesto"], r["patron_producto"], "CONTIENE")
        elif "Descripcion_Repuesto" in df.columns:
            m = _match_texto(df["Descripcion_Repuesto"], r["patron_producto"], "CONTIENE")
        else:
            m = pd.Series(False, index=df.index)

        if m.any():
            etq = str(r.get("etiqueta_campana") or r["patron_producto"]).strip()
            campana = campana.where(~(m & (campana == "")), etq)
            incluir |= m

    if not incluir.any():
        return df.iloc[0:0].copy()

    out = df[incluir].copy()
    out["Campana_Promo"] = campana[incluir]
    return out
