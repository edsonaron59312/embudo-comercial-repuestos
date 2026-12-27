from datetime import datetime
import os
import re
import subprocess
import sys
from typing import Optional
import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException

from app_embudo.config import ASESORES_REPUESTOS, DB_CACHE, DB_CONFIG, DIAS_VIGENCIA_COT
from app_embudo.core.business_rules import (
    aplicar_exclusion_clientes,
    aplicar_exclusion_productos,
    obtener_reglas_activas,
)
from app_embudo.core.analytics_engine import get_analytical_engine_diagnostics
from app_embudo.core.data_loader import (
    SYNC_LOCK,
    cargar_periodo_en_memoria,
    etiqueta_cotizador,
    get_ram_cache_stats,
    limpiar_cache_ram,
    nombre_cotizador_corto,
)
from app_embudo.core.metas_loader import calcular_metas_scope
from app_embudo.core.response_cache import clear_resp_cache, get_resp_cache, set_resp_cache
from app_embudo.core.security import DataScope, get_current_user, get_data_scope, get_optional_user
from app_embudo.core.settings import settings
from app_embudo.core.sync_tracker import get_sync_status_summary
from app_embudo.domains.embudo.schemas import SyncOut, SyncReq
from app_embudo.domains.embudo.service import (
    _enriquecer_resumen_con_velocimetro_oficial,
    _filtrar_fecha,
    sanitizar_detalle_por_permisos,
)
from app_embudo.services.analytics_service import (
    aplicar_filtros_estructurales,
    clean_records,
    construir_matriz_horas,
    construir_matriz_tiempo,
    construir_reporte_estado_15d,
    construir_serie_historica,
    first_valid,
    join_unique,
    mapa_unicos_rapido,
)

router = APIRouter(prefix="/api", tags=["embudo"])


@router.get("/historico")
def api_historico(
    ubi: str = "", zona: str = "", estado_asesor: str = "",
    linea: str = "", asesor: str = "", usuario: str = "", reglas: int = 1,
    scope: DataScope = Depends(get_data_scope),
):
    if isinstance(scope, DataScope) and scope.ubi_scope:
        ubi = scope.ubi_scope
    cache_key = ("hist", ubi.strip(), zona.strip(), estado_asesor.strip(), linea.strip(), asesor.strip(), usuario.strip().upper(), reglas)
    cached_res = get_resp_cache(cache_key)
    if cached_res is not None:
        return cached_res
    res = construir_serie_historica(
        ubi.strip(), zona.strip(), estado_ase_f=estado_asesor.strip(),
        linea_f=linea.strip(), asesor_f=asesor.strip(), usuario_f=usuario.strip().upper(),
        aplicar_reglas=(reglas == 1),
    )
    return set_resp_cache(cache_key, res)



@router.get("/dashboard")
def api_dashboard(
    periodo: str = "", dia: str = "", ubi: str = "", zona: str = "",
    estado_asesor: str = "", linea: str = "", asesor: str = "", usuario: str = "", reglas: int = 1,
    corte_hasta: str = "",
):
    cache_key = ("dash", periodo.strip(), dia.strip(), ubi.strip(), zona.strip(), estado_asesor.strip(), linea.strip(), asesor.strip(), usuario.strip().upper(), reglas, corte_hasta.strip())
    cached_res = get_resp_cache(cache_key)
    if cached_res is not None:
        return cached_res
    pack = cargar_periodo_en_memoria(periodo.strip())
    if pack is None:
        raise HTTPException(status_code=404, detail="No hay tablas sincronizadas en cache_embudo_spring.db")

    dia_f, ubi_f, zona_f = dia.strip(), ubi.strip(), zona.strip()
    estado_ase_f, linea_f, asesor_f, usuario_f = estado_asesor.strip(), linea.strip(), asesor.strip(), usuario.strip().upper()
    usar_reglas = (reglas == 1)

    corte_f = corte_hasta.strip()
    _mes_pack_iso = str(pack["periodo"] or "").strip().replace("_", "-")
    modo_corte_mes = bool(
        corte_f
        and not dia_f
        and not pack["es_multimes"]
        and re.match(r"^\d{4}-\d{2}-\d{2}$", corte_f)
        and corte_f.startswith(_mes_pack_iso + "-")
    )
    if not modo_corte_mes:
        corte_f = ""
    dia_datos = f"{_mes_pack_iso}-01..{corte_f}" if modo_corte_mes else dia_f

    df_cot_base = pack["df_cot"]
    df_ped_base = pack["df_ped"]
    df_fac_base = pack["df_fac"]
    df_nc_base = pack["df_nc"]

    excl_cli_total, excl_prod_total = 0, 0
    if usar_reglas:
        reglas_cfg = obtener_reglas_activas()
        df_cot_base, ec1 = aplicar_exclusion_clientes(df_cot_base, reglas_cfg["clientes"])
        df_ped_base, ec2 = aplicar_exclusion_clientes(df_ped_base, reglas_cfg["clientes"])
        df_fac_base, ec3 = aplicar_exclusion_clientes(df_fac_base, reglas_cfg["clientes"])
        df_nc_base, _ = aplicar_exclusion_clientes(df_nc_base, reglas_cfg["clientes"])
        df_cot_base, ep1 = aplicar_exclusion_productos(df_cot_base, reglas_cfg["productos"])
        df_ped_base, ep2 = aplicar_exclusion_productos(df_ped_base, reglas_cfg["productos"])
        df_fac_base, ep3 = aplicar_exclusion_productos(df_fac_base, reglas_cfg["productos"])
        excl_cli_total = ec1 + ec2 + ec3
        excl_prod_total = ep1 + ep2 + ep3
        for _df_name in ("df_ped_base", "df_fac_base"):
            _df_cur = locals()[_df_name]
            if not _df_cur.empty:
                _pu = pd.to_numeric(_df_cur.get("Precio_Pedido_Unit_USD", 0), errors="coerce").fillna(0.0)
                _cu = pd.to_numeric(_df_cur.get("Costo_Ref_Unit_USD", 0), errors="coerce").fillna(0.0)
                _m_gift = (_pu >= 0.0) & (_pu < 0.25) & (_cu > 1.0)
                if _m_gift.any():
                    _df_cur = _df_cur[~_m_gift].copy()
                if not _df_cur.empty and "Nro_Pedido" in _df_cur.columns:
                    _mp = pd.to_numeric(_df_cur.get("Monto_Pedido_Neto_USD", 0), errors="coerce").fillna(0.0)
                    _mv = pd.to_numeric(_df_cur.get("Monto_Neto_Post_NC_USD", 0), errors="coerce").fillna(0.0)
                    _tp = _mp.groupby(_df_cur["Nro_Pedido"]).transform("sum").abs()
                    _tv = _mv.groupby(_df_cur["Nro_Pedido"]).transform("sum").abs()
                    _df_cur = _df_cur[(_tp >= 0.50) | (_tv >= 0.50)].copy()
                if _df_name == "df_ped_base":
                    df_ped_base = _df_cur
                else:
                    df_fac_base = _df_cur

    df_cot_scope = aplicar_filtros_estructurales(df_cot_base, ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor_Cotizo")
    df_ped_scope = aplicar_filtros_estructurales(df_ped_base, ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor")
    df_fac_scope = aplicar_filtros_estructurales(df_fac_base, ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor_Fac")

    if modo_corte_mes:
        df_cot_scope = _filtrar_fecha(df_cot_scope, dia_datos)
        df_ped_scope = _filtrar_fecha(df_ped_scope, dia_datos)
        df_fac_scope = _filtrar_fecha(df_fac_scope, dia_datos)

    df_cot = _filtrar_fecha(df_cot_scope, dia_datos)
    df_ped = _filtrar_fecha(df_ped_scope, dia_datos)
    df_fac = _filtrar_fecha(df_fac_scope, dia_datos)

    if not df_nc_base.empty:
        m_n = pd.Series(True, index=df_nc_base.index)
        if dia_datos:
            if ".." in dia_datos:
                _ni, _nf = sorted([x.strip() for x in dia_datos.split("..", 1)])
                m_n &= (df_nc_base["Dia"] >= _ni) & (df_nc_base["Dia"] <= _nf)
            elif len(dia_datos) == 7:
                m_n &= df_nc_base["Mes"] == dia_datos
            else:
                m_n &= df_nc_base["Dia"] == dia_datos
        if ubi_f:
            m_n &= df_nc_base["Ubi_Asesor"] == ubi_f
        if zona_f:
            m_n &= df_nc_base["Zona_Asesor"] == zona_f
        if estado_ase_f:
            m_n &= df_nc_base["Estado_Asesor"] == estado_ase_f
        if linea_f:
            m_n &= df_nc_base["Linea_Producto"] == linea_f
        if asesor_f:
            m_n &= df_nc_base["Asesor_NC"] == asesor_f
        if usuario_f:
            peds_usr = set(df_ped["Nro_Pedido"].dropna().unique()) if not df_ped.empty else set()
            m_n &= df_nc_base["Nro_Pedido_Origen"].isin(peds_usr)
        df_nc = df_nc_base[m_n]
    else:
        df_nc = df_nc_base

    act_c_scope = df_cot_scope[df_cot_scope["Estado_Cotizacion"] != "AN"] if not df_cot_scope.empty else df_cot_scope
    act_p_scope = df_ped_scope[df_ped_scope["Estado_Pedido"] != "AN"] if not df_ped_scope.empty else df_ped_scope
    act_c = df_cot[df_cot["Estado_Cotizacion"] != "AN"] if not df_cot.empty else df_cot
    act_p = df_ped[df_ped["Estado_Pedido"] != "AN"] if not df_ped.empty else df_ped
    act_f = df_fac[df_fac["Estado_Factura"] != "AN"] if not df_fac.empty else df_fac

    cot_u = int(act_c["Nro_Cotizacion"].nunique()) if not act_c.empty else 0
    cot_ped_u = int(act_c.loc[act_c["Tiene_Pedido"] == "SI", "Nro_Cotizacion"].nunique()) if not act_c.empty else 0
    cot_fac_u = int(act_c.loc[act_c["Tiene_Factura"] == "SI", "Nro_Cotizacion"].nunique()) if not act_c.empty else 0
    cot_vig_u = int(act_c.loc[act_c["Estatus_Embudo"] == "VIGENTE_EN_GESTION", "Nro_Cotizacion"].nunique()) if not act_c.empty else 0
    m_cot = float(act_c["Monto_Cotizado_Neto_USD"].sum()) if not act_c.empty else 0.0
    m_cot_fac = float(act_c["Monto_Fact_Cot_Helper"].sum()) if not act_c.empty else 0.0

    ped_u = int(act_p["Nro_Pedido"].nunique()) if not act_p.empty else 0
    ped_pend_u = int(act_p.loc[act_p["Estatus_Pedido_Embudo"] == "PENDIENTE_DE_FACTURAR", "Nro_Pedido"].nunique()) if not act_p.empty else 0
    m_ped = float(act_p["Monto_Pedido_Neto_USD"].sum()) if not act_p.empty else 0.0
    m_ped_fac_coh = float(act_p["Monto_Facturado_Pedido_USD"].sum()) if not act_p.empty else 0.0
    m_ped_nc = float(act_p["Monto_NC_USD"].sum()) if not act_p.empty else 0.0
    m_ped_neto_coh = float(act_p["Monto_Neto_Efectivo_USD"].sum()) if not act_p.empty else 0.0

    fac_u = int(act_f["Nro_Factura"].nunique()) if not act_f.empty else 0
    m_fac_dir = float(act_f["Monto_Facturado_Neto_USD"].sum()) if not act_f.empty else 0.0
    nc_docs = int(df_nc["Nro_NC"].nunique()) if not df_nc.empty else 0
    nc_usd = float(df_nc["Monto_NC_Neto_USD"].sum()) if not df_nc.empty else 0.0

    if not act_f.empty:
        m_fac_fecha_real = max(0.0, m_fac_dir - abs(nc_usd))
    elif dia_datos and not act_p_scope.empty and "Fecha_Factura" in act_p_scope.columns:
        if ".." in dia_datos:
            _ffi, _fff = sorted([x.strip() for x in dia_datos.split("..", 1)])
            _ff_col = act_p_scope["Fecha_Factura"].astype(str).str.slice(0, 10)
            mask_ff = (_ff_col >= _ffi) & (_ff_col <= _fff)
        else:
            mask_ff = act_p_scope["Fecha_Factura"].astype(str).str.startswith(dia_datos)
        m_fac_fecha_real = float(act_p_scope.loc[mask_ff, "Monto_Neto_Efectivo_USD"].sum())
    else:
        m_fac_fecha_real = m_ped_neto_coh

    m_ped_fac = m_ped_fac_coh if ped_u > 0 else m_fac_dir
    m_ped_neto = m_ped_neto_coh if ped_u > 0 else max(0.0, m_fac_dir - abs(nc_usd))

    kpis = {
        "cot_unicas": cot_u, "cot_con_pedido": cot_ped_u, "cot_facturadas": cot_fac_u, "cot_vigentes": cot_vig_u,
        "monto_cotizado_usd": round(m_cot, 2), "monto_cot_facturado_usd": round(m_cot_fac, 2),
        "ticket_prom_cot_usd": round(m_cot / cot_u, 2) if cot_u else 0.0,
        "conv_cot_docs_pct": round((cot_fac_u / cot_u * 100), 1) if cot_u else 0.0,
        "conv_cot_usd_pct": round((m_cot_fac / m_cot * 100), 1) if m_cot else 0.0,
        "ped_unicos": ped_u, "ped_pendientes": ped_pend_u, "monto_pedido_usd": round(m_ped, 2),
        "monto_facturado_ped_usd": round(m_ped_fac, 2), "monto_nc_ped_usd": round(m_ped_nc, 2),
        "monto_neto_post_nc_usd": round(m_ped_neto, 2), "monto_facturado_fecha_real_usd": round(m_fac_fecha_real, 2),
        "conv_ped_usd_pct": round((m_ped_neto / m_ped * 100), 1) if m_ped else 0.0,
        "fac_unicas": fac_u, "monto_facturado_dir_usd": round(m_fac_dir, 2),
        "nc_docs_mes": nc_docs, "nc_usd_mes": round(nc_usd, 2),
    }

    cal_map = {}
    if not act_c_scope.empty:
        gc_cal = act_c_scope.groupby("Dia", as_index=False, sort=False).agg(cots=("Nro_Cotizacion", "nunique"), m_cot=("Monto_Cotizado_Neto_USD", "sum"), m_fac_cot=("Monto_Fact_Cot_Helper", "sum"))
        for row in gc_cal.itertuples(index=False):
            cal_map[row.Dia] = {"dia": row.Dia, "cots": int(row.cots), "m_cot": round(float(row.m_cot), 2), "m_fac_cot": round(float(row.m_fac_cot), 2), "peds": 0, "m_neto": 0.0}
    if not act_p_scope.empty:
        gp_cal = act_p_scope.groupby("Dia", as_index=False, sort=False).agg(peds=("Nro_Pedido", "nunique"), m_neto=("Monto_Neto_Efectivo_USD", "sum"))
        for row in gp_cal.itertuples(index=False):
            slot = cal_map.setdefault(row.Dia, {"dia": row.Dia, "cots": 0, "m_cot": 0.0, "m_fac_cot": 0.0, "peds": 0, "m_neto": 0.0})
            slot["peds"] = int(row.peds)
            slot["m_neto"] = round(float(row.m_neto), 2)

    es_multimes = pack["es_multimes"]
    estado_15d = construir_reporte_estado_15d(act_c_scope, act_p_scope, df_cot_base, act_c, act_p, es_multimes=es_multimes, dias_vigencia=DIAS_VIGENCIA_COT)

    chart_lineas = []
    if not act_c.empty:
        g_lin = act_c.groupby("Linea_Clean", as_index=False, sort=False).agg(Monto_Cotizado=("Monto_Cotizado_Neto_USD", "sum"), Monto_Facturado=("Monto_Fact_Cot_Helper", "sum")).rename(columns={"Linea_Clean": "Linea_Producto"}).sort_values("Monto_Cotizado", ascending=False).head(10)
        chart_lineas = clean_records(g_lin)

    cot_h = act_c.groupby("Hora_Int")["Nro_Cotizacion"].nunique().to_dict() if not act_c.empty else {}
    ped_h = act_p.groupby("Hora_Int")["Nro_Pedido"].nunique().to_dict() if not act_p.empty else {}
    chart_horas = [{"hora": f"{h:02d}:00", "cotizaciones": int(cot_h.get(h, 0)), "pedidos": int(ped_h.get(h, 0))} for h in range(7, 21)]

    # Resumen por Asesor
    g_ase_c = pd.DataFrame(columns=["Cod_Asesor_Norm", "Asesor", "Zona", "Ubi", "Estado_Asesor", "Cotizaciones", "Monto_Cotizado_USD", "Monto_Cot_Fact_USD"])
    if not act_c.empty:
        g_ase_c = act_c.groupby("Cod_Asesor_Norm", as_index=False, sort=False).agg(
            Asesor=("Asesor_Cotizo", "first"), Zona=("Zona_Asesor", "first"), Ubi=("Ubi_Asesor", "first"),
            Estado_Asesor=("Estado_Asesor", "first"), Cotizaciones=("Nro_Cotizacion", "nunique"),
            Monto_Cotizado_USD=("Monto_Cotizado_Neto_USD", "sum"), Monto_Cot_Fact_USD=("Monto_Fact_Cot_Helper", "sum"),
        )
    g_ase_p = pd.DataFrame(columns=["Cod_Asesor_Norm", "Asesor_P", "Zona_P", "Ubi_P", "Estado_P", "Pedidos", "Ped_Pendientes", "Monto_Pedido_USD", "Neto_Post_NC_USD", "Costo_Total_USD"])
    if not act_p.empty:
        act_p = act_p.copy()
        cant_fac = pd.to_numeric(act_p["Cantidad_Facturada_Real"], errors="coerce").fillna(0.0) if "Cantidad_Facturada_Real" in act_p.columns else 0.0
        cant_nc = pd.to_numeric(act_p["Cantidad_NC_Real"], errors="coerce").fillna(0.0).abs() if "Cantidad_NC_Real" in act_p.columns else 0.0
        costo_u = pd.to_numeric(act_p["Costo_Ref_Unit_USD"], errors="coerce").fillna(0.0) if "Costo_Ref_Unit_USD" in act_p.columns else 0.0
        act_p["Costo_Neto_Post_NC_USD"] = (cant_fac - cant_nc).clip(lower=0.0) * costo_u

        g_ase_p = act_p.groupby("Cod_Asesor_Norm", as_index=False, sort=False).agg(
            Asesor_P=("Asesor", "first"), Zona_P=("Zona_Asesor", "first"), Ubi_P=("Ubi_Asesor", "first"),
            Estado_P=("Estado_Asesor", "first"), Pedidos=("Nro_Pedido", "nunique"),
            Monto_Pedido_USD=("Monto_Pedido_Neto_USD", "sum"), Neto_Post_NC_USD=("Monto_Neto_Efectivo_USD", "sum"),
            Costo_Total_USD=("Costo_Neto_Post_NC_USD", "sum"),
        )
        pend_ase = act_p.loc[act_p["Estatus_Pedido_Embudo"] == "PENDIENTE_DE_FACTURAR"].groupby("Cod_Asesor_Norm")["Nro_Pedido"].nunique().to_dict()
        g_ase_p["Ped_Pendientes"] = g_ase_p["Cod_Asesor_Norm"].map(pend_ase).fillna(0).astype(int)

    maestro_activos = [
        {
            "Cod_Asesor_Norm": cod,
            "Asesor_M": info["nombre"],
            "Zona_M": info["zona"],
            "Ubi_M": info["ubi"],
            "Estado_M": info["estado"],
        }
        for cod, info in ASESORES_REPUESTOS.items()
        if info["estado"] == "ACTIVO"
        and (not ubi_f or info["ubi"] == ubi_f)
        and (not zona_f or info["zona"] == zona_f)
        and (not estado_ase_f or info["estado"] == estado_ase_f)
        and (not asesor_f or info["nombre"] == asesor_f)
    ]
    df_maestro_ase = pd.DataFrame(
        maestro_activos,
        columns=["Cod_Asesor_Norm", "Asesor_M", "Zona_M", "Ubi_M", "Estado_M"],
    )

    res_ase = pd.merge(g_ase_c, g_ase_p, on="Cod_Asesor_Norm", how="outer")
    res_ase = pd.merge(df_maestro_ase, res_ase, on="Cod_Asesor_Norm", how="outer")
    if not res_ase.empty:
        for base_c, alt1, alt2 in [
            ("Asesor", "Asesor_P", "Asesor_M"),
            ("Zona", "Zona_P", "Zona_M"),
            ("Ubi", "Ubi_P", "Ubi_M"),
            ("Estado_Asesor", "Estado_P", "Estado_M"),
        ]:
            res_ase[base_c] = res_ase[base_c].fillna(res_ase[alt1]).fillna(res_ase[alt2])
        for c_num in ["Cotizaciones", "Pedidos", "Ped_Pendientes"]:
            res_ase[c_num] = pd.to_numeric(res_ase[c_num], errors="coerce").fillna(0).astype(int)
        for c_flt in ["Monto_Cotizado_USD", "Monto_Cot_Fact_USD", "Monto_Pedido_USD", "Neto_Post_NC_USD", "Costo_Total_USD"]:
            res_ase[c_flt] = pd.to_numeric(res_ase[c_flt], errors="coerce").fillna(0.0).astype(float).round(2)
        res_ase["Margen_USD"] = (res_ase["Neto_Post_NC_USD"] - res_ase["Costo_Total_USD"]).round(2)
        _den_mg = res_ase["Neto_Post_NC_USD"].where(res_ase["Neto_Post_NC_USD"] > 0, np.nan)
        res_ase["Margen_Pct"] = ((res_ase["Margen_USD"] / _den_mg) * 100).fillna(0.0).round(2)
        spark_map = {}
        if not act_p.empty and "Dia" in act_p.columns and "Cod_Asesor_Norm" in act_p.columns:
            col_neto_sp = "Monto_Neto_Efectivo_USD" if "Monto_Neto_Efectivo_USD" in act_p.columns else "Monto_Neto_Post_NC_USD"
            dias_ord = sorted([d for d in act_p["Dia"].dropna().astype(str).unique() if len(d) >= 10])[-7:]
            if dias_ord:
                piv_sp = act_p[act_p["Dia"].isin(dias_ord)].groupby(["Cod_Asesor_Norm", "Dia"])[col_neto_sp].sum().unstack(fill_value=0.0)
                for cod_k, row_sp in piv_sp.iterrows():
                    spark_map[str(cod_k).strip()] = [round(float(row_sp.get(d, 0.0)), 2) for d in dias_ord]
        res_ase["Spark_7d"] = res_ase["Cod_Asesor_Norm"].astype(str).str.strip().map(lambda c: spark_map.get(c, []))

        # Aplicar metas y vigencias configuradas en config_negocio.db para el periodo
        try:
            import sqlite3 as _sq_m
            _per_m = str(periodo or "").strip().replace("_", "-")
            if os.path.exists(settings.db_config) and _per_m:
                _cm = _sq_m.connect(settings.db_config)
                _cm.row_factory = _sq_m.Row
                _ex_m = _cm.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='metas_asesores_periodo'"
                ).fetchone()
                _rows_m = _cm.execute(
                    "SELECT cod_asesor, asesor, zona, ubi, meta_venta_usd, meta_mg_pct, estado FROM metas_asesores_periodo WHERE periodo = ?",
                    (_per_m,),
                ).fetchall() if _ex_m else []
                _cm.close()

                if _rows_m:
                    _base_f = res_ase[(res_ase["Meta_Mes_USD"].fillna(0.0) > 0) & (res_ase["Meta_Esperada_USD"].fillna(0.0) > 0)] if "Meta_Esperada_USD" in res_ase.columns else pd.DataFrame()
                    _fac_esp = float(_base_f["Meta_Esperada_USD"].sum() / _base_f["Meta_Mes_USD"].sum()) if not _base_f.empty else 0.0

                    # Prorrateo proporcional para asesores nuevos cuando hay filtro de dia o rango
                    _fac_dia_rango = 1.0
                    _es_filtro_submes = False
                    _dia_chk = str(dia_f or "").strip()
                    if _dia_chk and (".." in _dia_chk or len(_dia_chk) == 10):
                        _es_filtro_submes = True
                        try:
                            from app_embudo.core.metas_loader import cargar_metas_diarias
                            _df_md = cargar_metas_diarias()
                            _df_md_mes = _df_md[_df_md["Mes"] == _per_m] if not _df_md.empty else pd.DataFrame()
                            _dias_tot_mes = int(_df_md_mes["Dia"].nunique()) if not _df_md_mes.empty else 0
                            if _dias_tot_mes > 0:
                                if ".." in _dia_chk:
                                    _d_ini, _d_fin = [x.strip() for x in _dia_chk.split("..", 1)]
                                    _dias_sel = int(_df_md_mes[(_df_md_mes["Dia"] >= _d_ini) & (_df_md_mes["Dia"] <= _d_fin)]["Dia"].nunique())
                                else:
                                    _dias_sel = int(_df_md_mes[_df_md_mes["Dia"] == _dia_chk]["Dia"].nunique())
                                _fac_dia_rango = _dias_sel / _dias_tot_mes
                        except Exception:
                            _fac_dia_rango = 1.0

                    if "Meta_Mg_Pct" not in res_ase.columns:
                        res_ase["Meta_Mg_Pct"] = 40.0

                    _exist_cods = set(res_ase["Cod_Asesor_Norm"].astype(str).str.strip().tolist())
                    _nuevas_filas = []
                    for _rm in _rows_m:
                        _c = str(_rm["cod_asesor"]).strip()
                        _rm_ubi = str(_rm["ubi"] or "").strip().upper()
                        _rm_zona = str(_rm["zona"] or "").strip().upper()
                        _rm_est = str(_rm["estado"] or "ACTIVO").strip().upper()
                        _rm_ase = str(_rm["asesor"] or "").strip().upper()
                        if ubi_f and _rm_ubi != ubi_f.strip().upper():
                            continue
                        if zona_f and _rm_zona != zona_f.strip().upper():
                            continue
                        if estado_ase_f and _rm_est != estado_ase_f.strip().upper():
                            continue
                        if asesor_f and _rm_ase != asesor_f.strip().upper():
                            continue
                        _mv_base = float(_rm["meta_venta_usd"] or 0.0)
                        _mv = round(_mv_base * _fac_dia_rango, 2) if _es_filtro_submes else _mv_base
                        _mv_esp = _mv if _es_filtro_submes else round(_mv_base * _fac_esp, 2)
                        _mmg = float(_rm["meta_mg_pct"] or 40.0)
                        _est = str(_rm["estado"] or "ACTIVO").strip().upper()
                        if _c in _exist_cods:
                            _msk = res_ase["Cod_Asesor_Norm"].astype(str).str.strip() == _c
                            res_ase.loc[_msk, "Meta_Mes_USD"] = _mv if _est == "ACTIVO" else 0.0
                            if "Meta_Esperada_USD" in res_ase.columns:
                                res_ase.loc[_msk, "Meta_Esperada_USD"] = _mv_esp if _est == "ACTIVO" else 0.0
                            res_ase.loc[_msk, "Meta_Mg_Pct"] = _mmg
                            res_ase.loc[_msk, "Estado_Asesor"] = _est
                            res_ase.loc[_msk, "Zona"] = str(_rm["zona"] or "")
                            res_ase.loc[_msk, "Ubi"] = str(_rm["ubi"] or "")
                            if _rm["asesor"]:
                                res_ase.loc[_msk, "Asesor"] = str(_rm["asesor"])
                        elif _est == "ACTIVO":
                            _row_new = {col: 0 for col in res_ase.columns}
                            _row_new.update({
                                "Cod_Asesor_Norm": _c,
                                "Asesor": str(_rm["asesor"]),
                                "Zona": str(_rm["zona"] or ""),
                                "Ubi": str(_rm["ubi"] or ""),
                                "Estado_Asesor": "ACTIVO",
                                "Meta_Mes_USD": _mv,
                                "Meta_Esperada_USD": _mv_esp,
                                "Meta_Mg_Pct": _mmg,
                                "Neto_Post_NC_USD": 0.0,
                                "Costo_Total_USD": 0.0,
                                "Margen_USD": 0.0,
                                "Margen_Pct": 0.0,
                                "Spark_7d": [],
                            })
                            _nuevas_filas.append(_row_new)
                    if _nuevas_filas:
                        res_ase = pd.concat([res_ase, pd.DataFrame(_nuevas_filas)], ignore_index=True)
        except Exception as _e_m:
            print("Aviso metas_asesores_periodo:", _e_m)

        res_ase["Conv_Cot_USD_Pct"] = np.where(
            res_ase["Monto_Cotizado_USD"] > 0,
            (res_ase["Monto_Cot_Fact_USD"] / res_ase["Monto_Cotizado_USD"] * 100).round(1),
            0.0,
        )
        res_ase = res_ase.sort_values(
            ["Monto_Cotizado_USD", "Monto_Pedido_USD", "Asesor"],
            ascending=[False, False, True],
        ).drop(columns=["Asesor_P", "Zona_P", "Ubi_P", "Estado_P", "Asesor_M", "Zona_M", "Ubi_M", "Estado_M"])

    # Inyectar Metas Diarias / Mensuales desde META DIARIA.xlsx
    cods_scope = set(res_ase["Cod_Asesor_Norm"].dropna().tolist()) if not res_ase.empty else set()
    fecha_corte_datos = ""
    fechas_cand = []
    if not act_p_scope.empty and "Dia" in act_p_scope.columns:
        fechas_cand.append(str(act_p_scope["Dia"].max()))
    if not act_c_scope.empty and "Dia" in act_c_scope.columns:
        fechas_cand.append(str(act_c_scope["Dia"].max()))
    fechas_cand = [x for x in fechas_cand if re.match(r"^\d{4}-\d{2}-\d{2}$", x)]
    if fechas_cand:
        fecha_corte_datos = max(fechas_cand)

    metas_info = calcular_metas_scope(
        pack["periodo"],
        dia_f,
        cods_scope,
        fecha_corte_datos=(corte_f if modo_corte_mes else fecha_corte_datos),
        corte_hasta=corte_f,
    )
    metas_ase_map = metas_info["por_asesor"]
    _f_tot = float(metas_info.get("factor_tot", 1.0))
    _f_esp = float(metas_info.get("factor_esp", 1.0))
    if not res_ase.empty:
        _prev_mm = res_ase["Meta_Mes_USD"].fillna(0.0) if "Meta_Mes_USD" in res_ase.columns else pd.Series(0.0, index=res_ase.index)
        _prev_me = res_ase["Meta_Esperada_USD"].fillna(0.0) if "Meta_Esperada_USD" in res_ase.columns else pd.Series(0.0, index=res_ase.index)
        _en_excel = res_ase["Cod_Asesor_Norm"].isin(metas_ase_map)
        _fallback_mm = (_prev_mm * _f_tot) if dia_f else _prev_mm
        _fallback_me = np.where(_prev_mm > 0, _prev_mm * _f_esp, _prev_me)
        res_ase["Meta_Mes_USD"] = np.where(
            _en_excel,
            res_ase["Cod_Asesor_Norm"].map(lambda c: metas_ase_map.get(c, {}).get("meta_mes", 0.0)),
            _fallback_mm,
        ).round(2)
        res_ase["Meta_Esperada_USD"] = np.where(
            _en_excel,
            res_ase["Cod_Asesor_Norm"].map(lambda c: metas_ase_map.get(c, {}).get("meta_esperada", 0.0)),
            _fallback_me,
        ).round(2)
        res_ase["Avance_Meta_Pct"] = np.where(
            res_ase["Meta_Mes_USD"] > 0,
            (res_ase["Neto_Post_NC_USD"] / res_ase["Meta_Mes_USD"] * 100).round(2),
            0.0,
        )
        res_ase["Dif_Meta_USD"] = (res_ase["Neto_Post_NC_USD"] - res_ase["Meta_Mes_USD"]).round(2)
        res_ase["Dif_Esperada_USD"] = (res_ase["Neto_Post_NC_USD"] - res_ase["Meta_Esperada_USD"]).round(2)

    # Resumen por Cotizador
    g_usr_c = pd.DataFrame(columns=["Usuario", "Asesores_Ref", "Cotizaciones", "Monto_Cotizado_USD", "Monto_Cot_Fact_USD"])
    if not act_c.empty and act_c["Usuario_Creador"].notna().any():
        sub_uc = act_c[act_c["Usuario_Creador"].notna()]
        g_usr_c = sub_uc.groupby("Usuario_Creador", as_index=False, sort=False).agg(Cotizaciones=("Nro_Cotizacion", "nunique"), Monto_Cotizado_USD=("Monto_Cotizado_Neto_USD", "sum"), Monto_Cot_Fact_USD=("Monto_Fact_Cot_Helper", "sum")).rename(columns={"Usuario_Creador": "Usuario"})
        g_usr_c["Asesores_Ref"] = g_usr_c["Usuario"].map(mapa_unicos_rapido(sub_uc["Usuario_Creador"], sub_uc["Asesor_Cotizo"], ", ", 3))
    g_usr_p = pd.DataFrame(columns=["Usuario", "Asesores_P", "Pedidos", "Ped_Pendientes", "Monto_Pedido_USD", "Neto_Post_NC_USD"])
    if not act_p.empty and act_p["Usuario_Creador"].notna().any():
        sub_up = act_p[act_p["Usuario_Creador"].notna()]
        g_usr_p = sub_up.groupby("Usuario_Creador", as_index=False, sort=False).agg(Pedidos=("Nro_Pedido", "nunique"), Monto_Pedido_USD=("Monto_Pedido_Neto_USD", "sum"), Neto_Post_NC_USD=("Monto_Neto_Efectivo_USD", "sum")).rename(columns={"Usuario_Creador": "Usuario"})
        g_usr_p["Asesores_P"] = g_usr_p["Usuario"].map(mapa_unicos_rapido(sub_up["Usuario_Creador"], sub_up["Asesor"], ", ", 3))
        pend_usr = sub_up.loc[sub_up["Estatus_Pedido_Embudo"] == "PENDIENTE_DE_FACTURAR"].groupby("Usuario_Creador")["Nro_Pedido"].nunique().to_dict()
        g_usr_p["Ped_Pendientes"] = g_usr_p["Usuario"].map(pend_usr).fillna(0).astype(int)

    res_usr = pd.merge(g_usr_c, g_usr_p, on="Usuario", how="outer")
    if not res_usr.empty:
        res_usr["Cotizador_Nombre"] = res_usr["Usuario"].map(nombre_cotizador_corto)
        res_usr["Asesores_Ref"] = res_usr["Asesores_Ref"].fillna(res_usr["Asesores_P"]).fillna("-")
        for c_num in ["Cotizaciones", "Pedidos", "Ped_Pendientes"]:
            res_usr[c_num] = res_usr[c_num].fillna(0).astype(int)
        for c_flt in ["Monto_Cotizado_USD", "Monto_Cot_Fact_USD", "Monto_Pedido_USD", "Neto_Post_NC_USD"]:
            res_usr[c_flt] = res_usr[c_flt].fillna(0.0).round(2)
        res_usr["Conv_Cot_USD_Pct"] = np.where(res_usr["Monto_Cotizado_USD"] > 0, (res_usr["Monto_Cot_Fact_USD"] / res_usr["Monto_Cotizado_USD"] * 100).round(1), 0.0)
        res_usr = res_usr.sort_values(["Monto_Cotizado_USD", "Monto_Pedido_USD"], ascending=False).head(80).drop(columns=["Asesores_P"])

    # Documentos (top 500) - incluye cotizaciones de arrastre cerradas en la fecha filtrada
    docs_cot, total_docs_cot = [], 0
    _cots_hoy_set = set(df_cot["Nro_Cotizacion"].dropna().astype(str)) if not df_cot.empty else set()
    _cots_arr_set = set()
    if not df_ped.empty and "Nro_Cotizacion_Origen" in df_ped.columns:
        _cots_ped_set = {
            s for s in df_ped["Nro_Cotizacion_Origen"].dropna().astype(str).str.strip()
            if s
        }
        _cots_arr_set = _cots_ped_set - _cots_hoy_set

    _df_cot_visor = df_cot
    if _cots_arr_set and not df_cot_base.empty:
        _df_cot_arr = df_cot_base[df_cot_base["Nro_Cotizacion"].astype(str).isin(_cots_arr_set)]
        if not _df_cot_arr.empty:
            _df_cot_visor = pd.concat([df_cot, _df_cot_arr], ignore_index=True) if not df_cot.empty else _df_cot_arr.copy()

    if not _df_cot_visor.empty:
        total_docs_cot = int(_df_cot_visor["Nro_Cotizacion"].nunique())
        g_dc = _df_cot_visor.groupby("Nro_Cotizacion", as_index=False, sort=False).agg(
            NumeroDocumento_Cot=("NumeroDocumento_Cot", "first"), Fecha_Cotizacion=("Fecha_Cotizacion", "first"),
            Fecha_Vencimiento=("Fecha_Vencimiento", "first"), Estado_Cotizacion=("Estado_Cotizacion", "first"),
            Situacion_Cotizacion=("Situacion_Cotizacion", "first"), Cod_Asesor=("Cod_Asesor_Norm", "first"),
            Asesor=("Asesor_Cotizo", "first"), Zona=("Zona_Asesor", "first"), Ubi=("Ubi_Asesor", "first"),
            Usuario_Creador=("Usuario_Creador", "first"), Cotizador_Nombre=("Cotizador_Nombre", "first"),
            Ultimo_Usuario=("Ultimo_Usuario", "first"), Cliente=("Cliente_Nombre", "first"),
            Cliente_RUC=("Cliente_RUC", "first"), Moneda=("Moneda", "first"), Items=("Codigo_Repuesto", "count"),
            Cant_Total=("Cantidad_Cotizada", "sum"), Monto_Descuento_USD=("Monto_Descuento_Cot_USD", "sum"),
            Monto_Cot_USD=("Monto_Cotizado_Neto_USD", "sum"), Monto_Pedido_USD=("Monto_Pedido_USD", "sum"),
            Monto_Facturado_USD=("Monto_Facturado_USD", "sum"), Estatus=("Estatus_Embudo", "first"),
        ).sort_values("Fecha_Cotizacion", ascending=False).head(500)
        g_dc["Es_Arrastre"] = g_dc["Nro_Cotizacion"].astype(str).isin(_cots_arr_set)

        # Deteccion de reasignacion comercial (Cod_Asesor cotizacion != Cod_Asesor pedido)
        def _norm_doc_key(v):
            s = str(v or "").strip()
            return re.sub(r"\.0$", "", s)

        _ped_por_cot = {}
        if not df_ped_base.empty and "Nro_Cotizacion_Origen" in df_ped_base.columns:
            _df_pb_act = df_ped_base
            if "Estado_Pedido" in _df_pb_act.columns:
                _df_pb_act = _df_pb_act[_df_pb_act["Estado_Pedido"].fillna("").astype(str).str.strip().str.upper() != "AN"]
            if not _df_pb_act.empty:
                _col_cod_p = "Cod_Asesor_Norm" if "Cod_Asesor_Norm" in _df_pb_act.columns else "Cod_Asesor"
                _col_nom_p = "Asesor" if "Asesor" in _df_pb_act.columns else _col_cod_p
                _sub_pb = _df_pb_act[["Nro_Cotizacion_Origen", _col_cod_p, _col_nom_p]].dropna(subset=["Nro_Cotizacion_Origen"])
                for _nc, _cp, _np_ in _sub_pb.itertuples(index=False, name=None):
                    _k = _norm_doc_key(_nc)
                    _c = str(_cp or "").strip()
                    if _c.isdigit():
                        _c = _c.zfill(3)
                    _n = str(_np_ or "").strip()
                    if _k and _c:
                        _ped_por_cot.setdefault(_k, []).append((_c, _n))

        _es_reasig_list, _ase_fac_list, _cod_fac_list = [], [], []
        for _nc_row, _ca_row in zip(g_dc["Nro_Cotizacion"], g_dc["Cod_Asesor"]):
            _k = _norm_doc_key(_nc_row)
            _c_cot = str(_ca_row or "").strip()
            if _c_cot.isdigit():
                _c_cot = _c_cot.zfill(3)
            _dests = []
            _vistos_d = set()
            for _cp, _np_ in _ped_por_cot.get(_k, []):
                if _cp and _cp != _c_cot and _cp not in _vistos_d:
                    _vistos_d.add(_cp)
                    _dests.append((_cp, _np_ or _cp))
            _es_reasig_list.append(bool(_dests))
            _ase_fac_list.append(", ".join(x[1] for x in _dests))
            _cod_fac_list.append(", ".join(x[0] for x in _dests))

        g_dc["Es_Reasignada"] = _es_reasig_list
        g_dc["Asesor_Facturo"] = _ase_fac_list
        g_dc["Cod_Asesor_Facturo"] = _cod_fac_list

        sub_c = _df_cot_visor[_df_cot_visor["Nro_Cotizacion"].isin(set(g_dc["Nro_Cotizacion"]))]
        g_dc["Nro_Pedido_Ref"] = g_dc["Nro_Cotizacion"].map(mapa_unicos_rapido(sub_c["Nro_Cotizacion"], sub_c["Nro_Pedido_Ref"], ", ", 4))
        g_dc["Nro_Factura_Ref"] = g_dc["Nro_Cotizacion"].map(mapa_unicos_rapido(sub_c["Nro_Cotizacion"], sub_c["Nro_Factura_Ref"], ", ", 4))
        g_dc["Codigos"] = g_dc["Nro_Cotizacion"].map(mapa_unicos_rapido(sub_c["Nro_Cotizacion"], sub_c["Codigo_Repuesto"], " ", 10))
        docs_cot = clean_records(g_dc.round(2))

    docs_ped, total_docs_ped = [], 0
    if not df_ped.empty:
        total_docs_ped = int(df_ped["Nro_Pedido"].nunique())
        g_dp = df_ped.groupby("Nro_Pedido", as_index=False, sort=False).agg(
            Fecha_Pedido=("Fecha_Pedido", "first"), Origen_Pedido=("Origen_Pedido", "first"),
            Nro_Cot_Origen=("Nro_Cotizacion_Origen", "first"), Cod_Asesor=("Cod_Asesor_Norm", "first"),
            Asesor=("Asesor", "first"), Zona=("Zona_Asesor", "first"), Ubi=("Ubi_Asesor", "first"),
            Usuario_Creador=("Usuario_Creador", "first"), Cotizador_Nombre=("Cotizador_Nombre", "first"),
            Ultimo_Usuario=("Ultimo_Usuario", "first"), Cliente=("Cliente_Nombre", "first"),
            Items=("Codigo_Repuesto", "count"), Cant_Pedida=("Cantidad_Pedida", "sum"),
            Cant_Facturada=("Cantidad_Facturada_Real", "sum"), Cant_Pendiente=("Cantidad_Por_Atender", "sum"),
            Monto_Pedido_USD=("Monto_Pedido_Neto_USD", "sum"), Neto_Post_NC_USD=("Monto_Neto_Efectivo_USD", "sum"),
            Estatus=("Estatus_Pedido_Embudo", "first"),
        ).sort_values("Fecha_Pedido", ascending=False).head(500)
        sub_p = df_ped[df_ped["Nro_Pedido"].isin(set(g_dp["Nro_Pedido"]))]
        g_dp["Nro_Factura_Ref"] = g_dp["Nro_Pedido"].map(mapa_unicos_rapido(sub_p["Nro_Pedido"], sub_p["Nro_Factura_Ref"], ", ", 4))
        g_dp["Codigos"] = g_dp["Nro_Pedido"].map(mapa_unicos_rapido(sub_p["Nro_Pedido"], sub_p["Codigo_Repuesto"], " ", 10))
        docs_ped = clean_records(g_dp.round(2))

    docs_fac, total_docs_fac = [], 0
    if not df_fac.empty:
        total_docs_fac = int(df_fac["Nro_Factura"].nunique())
        g_df = df_fac.groupby("Nro_Factura", as_index=False, sort=False).agg(
            Fecha_Factura=("Fecha_Factura", "first"), Nro_Pedido_Origen=("Nro_Pedido_Origen", "first"),
            Nro_Cot_Origen=("Nro_Cotizacion_Origen", "first"), Cod_Asesor=("Cod_Asesor_Norm", "first"),
            Asesor=("Asesor_Fac", "first"), Zona=("Zona_Asesor", "first"), Ubi=("Ubi_Asesor", "first"),
            Usuario_Creador=("Usuario_Creador", "first"), Cotizador_Nombre=("Cotizador_Nombre", "first"),
            Cliente=("Cliente_Nombre", "first"), Items=("Codigo_Repuesto", "count"),
            Cant_Facturada=("Cantidad_Facturada", "sum"), Monto_Facturado_USD=("Monto_Facturado_Neto_USD", "sum"),
            Monto_NC_USD=("Monto_NC_USD", "sum"), Neto_Post_NC_USD=("Monto_Neto_Post_NC_Fac_USD", "sum"),
            Estatus=("Estatus_Factura_Embudo", "first"),
        ).sort_values("Fecha_Factura", ascending=False).head(500)
        sub_f = df_fac[df_fac["Nro_Factura"].isin(set(g_df["Nro_Factura"]))]
        g_df["Codigos"] = g_df["Nro_Factura"].map(mapa_unicos_rapido(sub_f["Nro_Factura"], sub_f["Codigo_Repuesto"], " ", 10))
        docs_fac = clean_records(g_df.round(2))

    def _filtrar_resumen_scope(rows):
        out = []
        for r in (rows or []):
            r_ubi = str(r.get("Ubi") or "").strip().upper()
            r_zona = str(r.get("Zona") or "").strip().upper()
            r_est = str(r.get("Estado_Asesor") or "").strip().upper()
            r_ase = str(r.get("Asesor") or "").strip().upper()
            if ubi_f and r_ubi != ubi_f.strip().upper():
                continue
            if zona_f and r_zona != zona_f.strip().upper():
                continue
            if estado_ase_f and r_est != estado_ase_f.strip().upper():
                continue
            if asesor_f and r_ase != asesor_f.strip().upper():
                continue
            out.append(r)
        return out

    def _cuadrar_balas_op_con_oficial(est_15d, res_asesores):
        if es_multimes or linea_f or usuario_f or not isinstance(est_15d, dict):
            return est_15d
        balas = est_15d.get("balas_op_tiempo")
        if not balas:
            return est_15d
        m_per = re.match(r"^(\d{4})_(\d{2})$", str(pack["periodo"] or "").strip())
        if not m_per:
            return est_15d
        anno_v, mes_v = int(m_per.group(1)), int(m_per.group(2))
        try:
            import sqlite3
            with sqlite3.connect(DB_CACHE) as c_vel:
                ex_det = c_vel.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='velocimetro_oficial_detalle'"
                ).fetchone()
                if not ex_det:
                    return est_15d
                df_d = pd.read_sql_query(
                    """SELECT fecha, id_vendedor, cliente_nombre, cliente_ruc,
                              codigo_repuesto, descripcion_repuesto, venta_neta_usd
                       FROM velocimetro_oficial_detalle
                       WHERE anno = ? AND mes = ?""",
                    c_vel,
                    params=(anno_v, mes_v),
                )
            if df_d.empty:
                return est_15d

            df_d["Cod_Asesor_Norm"] = df_d["id_vendedor"].map(
                lambda x: str(x).strip().zfill(3) if str(x).strip().isdigit() else str(x).strip()
            )
            if bool(reglas):
                reglas_dyn = obtener_reglas_activas()
                df_d["Cliente_Nombre"] = df_d["cliente_nombre"].fillna("").astype(str)
                df_d["Cliente_RUC"] = df_d["cliente_ruc"].fillna("").astype(str)
                df_d["Mes"] = f"{anno_v}-{mes_v:02d}"
                df_d["Codigo_Repuesto"] = df_d["codigo_repuesto"].fillna("").astype(str)
                df_d["Descripcion_Repuesto"] = df_d["descripcion_repuesto"].fillna("").astype(str)
                df_d, _ = aplicar_exclusion_clientes(df_d, reglas_dyn.get("clientes", []))
                df_d, _ = aplicar_exclusion_productos(df_d, reglas_dyn.get("productos", []))

            cods_ok = {
                str(r.get("Cod_Asesor_Norm") or "").strip().zfill(3)
                if str(r.get("Cod_Asesor_Norm") or "").strip().isdigit()
                else str(r.get("Cod_Asesor_Norm") or "").strip()
                for r in (res_asesores or [])
            }
            df_d = df_d[df_d["Cod_Asesor_Norm"].isin(cods_ok)]

            df_d["Dia_Of"] = df_d["fecha"].astype(str).str.slice(0, 10)
            if modo_corte_mes and corte_f:
                df_d = df_d[df_d["Dia_Of"] <= corte_f]
            mapa_dia = df_d.groupby("Dia_Of")["venta_neta_usd"].sum().to_dict() if not df_d.empty else {}

            for b in balas:
                dia_k = str(b.get("id") or "").strip()
                v_of = round(float(mapa_dia.get(dia_k, 0.0) or 0.0), 2)
                b["fac_usd"] = v_of
                ped_u_v = float(b.get("ped_usd") or 0.0)
                if "efec_ped_fac_usd_pct" in b:
                    b["efec_ped_fac_usd_pct"] = round((v_of / ped_u_v * 100.0), 1) if ped_u_v > 0 else 0.0

            # Cuadrar Tabla de Arrastre (gestion) por dia contra Venta Neta Oficial
            for g_row in (est_15d.get("gestion") or []):
                dia_g = str(g_row.get("Clave_Tiempo") or "").strip()
                if dia_g in mapa_dia:
                    g_row["Monto_Neto_USD"] = round(float(mapa_dia.get(dia_g, 0.0) or 0.0), 2)

            # Cuadrar Graficas de Balas por Asesor (balas_op_asesor) contra Venta Neta Oficial
            mapa_ase_of = {
                (
                    str(r.get("Cod_Asesor_Norm") or "").strip().zfill(3)
                    if str(r.get("Cod_Asesor_Norm") or "").strip().isdigit()
                    else str(r.get("Cod_Asesor_Norm") or "").strip()
                ): round(float(r.get("Oficial_Venta_Neta_USD") or 0.0), 2)
                for r in (res_asesores or [])
            }
            usa_of_ase = any(abs(float(r.get("Oficial_Venta_Neta_USD") or 0.0)) > 0.01 for r in (res_asesores or []))
            if usa_of_ase:
                for b_ase in (est_15d.get("balas_op_asesor") or []):
                    cod_b = str(b_ase.get("id") or "").strip()
                    cod_b = cod_b.zfill(3) if cod_b.isdigit() else cod_b
                    if cod_b in mapa_ase_of:
                        v_ase_of = mapa_ase_of[cod_b]
                        b_ase["fac_usd"] = v_ase_of
                        ped_a = float(b_ase.get("ped_usd") or 0.0)
                        cot_a = float(b_ase.get("cot_usd") or 0.0)
                        if "efec_ped_fac_usd_pct" in b_ase:
                            b_ase["efec_ped_fac_usd_pct"] = round((v_ase_of / ped_a * 100.0), 1) if ped_a > 0 else 0.0
                        if "conv_fac_usd_pct" in b_ase:
                            b_ase["conv_fac_usd_pct"] = round((v_ase_of / cot_a * 100.0), 1) if cot_a > 0 else 0.0
        except Exception as _e_of:
            print("Aviso cuadre diario oficial:", _e_of)
        return est_15d

    _res_ase_final = _filtrar_resumen_scope(
        _enriquecer_resumen_con_velocimetro_oficial(
            clean_records(res_ase), pack["periodo"], es_multimes, dia_datos, linea_f, usuario_f,
            ubi_f=ubi_f, zona_f=zona_f, estado_ase_f=estado_ase_f, asesor_f=asesor_f,
            aplicar_reglas=bool(reglas), mantener_cuota_mes=modo_corte_mes,
        )
    )
    # Conteo de Facturas y Notas de Credito por asesor + limpieza de meta en INACTIVOS
    def _norm_cod_ase(val):
        s = str(val or "").strip()
        return s.zfill(3) if s.isdigit() else s

    _map_fac_ase = {}
    if not act_f.empty and "Cod_Asesor_Norm" in act_f.columns and "Nro_Factura" in act_f.columns:
        _tmp_f = act_f[act_f["Nro_Factura"].astype(str).str.strip().ne("")].copy()
        if not _tmp_f.empty:
            _tmp_f["_ck"] = _tmp_f["Cod_Asesor_Norm"].map(_norm_cod_ase)
            _map_fac_ase = _tmp_f.groupby("_ck")["Nro_Factura"].nunique().to_dict()

    if not _map_fac_ase and not act_p.empty and "Cod_Asesor_Norm" in act_p.columns:
        _col_fac_p = next(
            (
                c for c in ["Nro_Factura", "Nro_Comprobante", "Documento_Factura"]
                if c in act_p.columns and act_p[c].astype(str).str.strip().ne("").any()
            ),
            None,
        )
        if _col_fac_p:
            _tmp_p = act_p[act_p[_col_fac_p].astype(str).str.strip().ne("")].copy()
            _tmp_p["_ck"] = _tmp_p["Cod_Asesor_Norm"].map(_norm_cod_ase)
            _map_fac_ase = _tmp_p.groupby("_ck")[_col_fac_p].nunique().to_dict()
        elif "Nro_Pedido" in act_p.columns:
            _mask_f = pd.Series(False, index=act_p.index)
            if "Tiene_Factura" in act_p.columns:
                _mask_f |= act_p["Tiene_Factura"].astype(str).str.upper().eq("SI")
            if "Monto_Facturado_Pedido_USD" in act_p.columns:
                _mask_f |= pd.to_numeric(act_p["Monto_Facturado_Pedido_USD"], errors="coerce").fillna(0.0) > 0
            _tmp_p = act_p[_mask_f].copy()
            if not _tmp_p.empty:
                _tmp_p["_ck"] = _tmp_p["Cod_Asesor_Norm"].map(_norm_cod_ase)
                _map_fac_ase = _tmp_p.groupby("_ck")["Nro_Pedido"].nunique().to_dict()

    _map_nc_ase = {}
    if not df_nc.empty and "Cod_Asesor_Norm" in df_nc.columns and "Nro_NC" in df_nc.columns:
        _tmp_nc = df_nc[df_nc["Nro_NC"].astype(str).str.strip().ne("")].copy()
        if not _tmp_nc.empty:
            _tmp_nc["_ck"] = _tmp_nc["Cod_Asesor_Norm"].map(_norm_cod_ase)
            _map_nc_ase = _tmp_nc.groupby("_ck")["Nro_NC"].nunique().to_dict()

    # Metricas de reasignacion comercial por asesor (recibidos vs cedidos) en el rango activo
    def _norm_doc_id(v):
        return re.sub(r"\.0$", "", str(v or "").strip())

    _reasig_recib = {}
    _reasig_ced = {}
    if not act_p.empty and not df_cot_base.empty and "Nro_Cotizacion_Origen" in act_p.columns:
        _col_cc = "Cod_Asesor_Norm" if "Cod_Asesor_Norm" in df_cot_base.columns else "Cod_Asesor"
        _col_nc = "Asesor_Cotizo" if "Asesor_Cotizo" in df_cot_base.columns else _col_cc
        _cot_info_map = {}
        _sub_cb = df_cot_base[["Nro_Cotizacion", _col_cc, _col_nc]].dropna(subset=["Nro_Cotizacion"]).drop_duplicates(subset=["Nro_Cotizacion"])
        for _nc_v, _cc_v, _ac_v in _sub_cb.itertuples(index=False, name=None):
            _dk = _norm_doc_id(_nc_v)
            _ck = _norm_cod_ase(_cc_v)
            if _dk and _ck:
                _cot_info_map[_dk] = (_ck, str(_ac_v or _ck).strip())

        _col_cp = "Cod_Asesor_Norm" if "Cod_Asesor_Norm" in act_p.columns else "Cod_Asesor"
        _col_np = "Asesor" if "Asesor" in act_p.columns else _col_cp
        _col_mp = "Monto_Neto_Efectivo_USD" if "Monto_Neto_Efectivo_USD" in act_p.columns else (
            "Monto_Pedido_Neto_USD" if "Monto_Pedido_Neto_USD" in act_p.columns else None
        )
        _sub_ap = act_p[act_p["Nro_Cotizacion_Origen"].notna()].copy()
        if not _sub_ap.empty:
            _agg_p = {
                "cot_orig": ("Nro_Cotizacion_Origen", "first"),
                "cod_p": (_col_cp, "first"),
                "nom_p": (_col_np, "first"),
            }
            if _col_mp:
                _agg_p["usd"] = (_col_mp, "sum")
            _gp_r = _sub_ap.groupby("Nro_Pedido", as_index=False, sort=False).agg(**_agg_p)
            for _row in _gp_r.itertuples(index=False):
                _dk = _norm_doc_id(_row.cot_orig)
                if _dk not in _cot_info_map:
                    continue
                _c_cot, _n_cot = _cot_info_map[_dk]
                _c_ped = _norm_cod_ase(_row.cod_p)
                _n_ped = str(_row.nom_p or _c_ped).strip()
                if not _c_ped or _c_cot == _c_ped:
                    continue
                _usd = float(getattr(_row, "usd", 0.0) or 0.0)

                _rec = _reasig_recib.setdefault(_c_ped, {"peds": 0, "usd": 0.0, "pares": {}})
                _rec["peds"] += 1
                _rec["usd"] += _usd
                _rec["pares"][_n_cot] = _rec["pares"].get(_n_cot, 0) + 1

                _ced = _reasig_ced.setdefault(_c_cot, {"peds": 0, "usd": 0.0, "pares": {}})
                _ced["peds"] += 1
                _ced["usd"] += _usd
                _ced["pares"][_n_ped] = _ced["pares"].get(_n_ped, 0) + 1

    def _fmt_pares_reasig(pares_dict):
        if not pares_dict:
            return ""
        items = sorted(pares_dict.items(), key=lambda x: x[1], reverse=True)
        return ", ".join(f"{nom} ({cnt})" for nom, cnt in items[:4])

    for _ra in (_res_ase_final or []):
        _cod_k = _norm_cod_ase(_ra.get("Cod_Asesor_Norm"))
        _of_fac_d = _ra.get("Oficial_Facturas_Docs")
        _of_nc_d = _ra.get("Oficial_NC_Docs")
        _ra["Facturas_Mes"] = int(_of_fac_d) if (_of_fac_d is not None and int(_of_fac_d) > 0) else int(_map_fac_ase.get(_cod_k, 0) or 0)
        _ra["NC_Docs"] = int(_of_nc_d) if (_of_nc_d is not None and (_ra.get("Oficial_Activo") and (_of_nc_d > 0 or abs(float(_ra.get("Oficial_NC_USD") or 0.0)) < 0.01))) else int(_map_nc_ase.get(_cod_k, 0) or 0)
        _rr = _reasig_recib.get(_cod_k)
        _rc = _reasig_ced.get(_cod_k)
        _ra["Reasig_Recib_Peds"] = int(_rr["peds"]) if _rr else 0
        _ra["Reasig_Recib_USD"] = round(float(_rr["usd"]), 2) if _rr else 0.0
        _ra["Reasig_Recib_Detalle"] = _fmt_pares_reasig(_rr["pares"]) if _rr else ""
        _ra["Reasig_Ced_Peds"] = int(_rc["peds"]) if _rc else 0
        _ra["Reasig_Ced_USD"] = round(float(_rc["usd"]), 2) if _rc else 0.0
        _ra["Reasig_Ced_Detalle"] = _fmt_pares_reasig(_rc["pares"]) if _rc else "" 
        if str(_ra.get("Estado_Asesor") or "").strip().upper() == "INACTIVO":
            _ra["Meta_Mes_USD"] = 0.0
            _ra["Meta_Esperada_USD"] = 0.0
            _ra["Avance_Meta_Pct"] = 0.0
            _ra["Dif_Meta_USD"] = 0.0
            _ra["Dif_Esperada_USD"] = 0.0

    estado_15d = _cuadrar_balas_op_con_oficial(estado_15d, _res_ase_final)

    _mat_h_ase = construir_matriz_horas(act_c, "Cod_Asesor_Norm", "Asesor_Cotizo", "Zona_Asesor", df_ped=act_p)
    for _mh in _mat_h_ase:
        _ck_h = _norm_cod_ase(_mh.get("id"))
        _rr_h = _reasig_recib.get(_ck_h)
        _rc_h = _reasig_ced.get(_ck_h)
        _mh["reasig_recib_peds"] = int(_rr_h["peds"]) if _rr_h else 0
        _mh["reasig_recib_usd"] = round(float(_rr_h["usd"]), 2) if _rr_h else 0.0
        _mh["reasig_recib_det"] = _fmt_pares_reasig(_rr_h["pares"]) if _rr_h else ""
        _mh["reasig_ced_peds"] = int(_rc_h["peds"]) if _rc_h else 0
        _mh["reasig_ced_usd"] = round(float(_rc_h["usd"]), 2) if _rc_h else 0.0
        _mh["reasig_ced_det"] = _fmt_pares_reasig(_rc_h["pares"]) if _rc_h else ""

    resp = {
        "periodo": pack["periodo"], "es_multimes": es_multimes, "periodos_mes": pack["periodos_mes"],
        "opciones_periodo": pack["opciones_periodo"], "ultima_sync": pack["ultima_sync"],
        "tiene_stock": pack["tiene_stock"], "tiene_facturas_tbl": pack["tiene_facturas_tbl"],
        "reglas_aplicadas": usar_reglas,
        "reglas_resumen": {"filas_cli_excluidas": excl_cli_total, "filas_prod_excluidas": excl_prod_total},
        "filtros": pack["filtros"], "kpis": kpis, "estado_15d": estado_15d, "calendario": cal_map, "metas_tiempo": metas_info["por_tiempo"], "metas_fecha_corte": metas_info["fecha_corte"],
        "matriz_horas_asesor": _mat_h_ase,
        "matriz_horas_usuario": construir_matriz_horas(act_c, "Usuario_Creador", "Cotizador_Label", df_ped=act_p),
        "matriz_tiempo_asesor": construir_matriz_tiempo(act_c_scope, "Cod_Asesor_Norm", "Asesor_Cotizo", "Zona_Asesor", modo_mes=es_multimes, df_ped_scope=act_p_scope),
        "matriz_tiempo_usuario": construir_matriz_tiempo(act_c_scope, "Usuario_Creador", "Cotizador_Label", modo_mes=es_multimes, df_ped_scope=act_p_scope),
        "chart_lineas": chart_lineas, "chart_horas": chart_horas,
        "resumen_asesores": _res_ase_final, "resumen_usuarios": clean_records(res_usr),
        "corte_hasta_activo": corte_f,
        "meta_factor_tot": round(float(metas_info.get("factor_tot", 1.0)), 6),
        "meta_factor_esp": round(float(metas_info.get("factor_esp", 1.0)), 6),
        "total_docs_cot": total_docs_cot, "total_docs_ped": total_docs_ped, "total_docs_fac": total_docs_fac,
        "docs_cot": docs_cot, "docs_ped": docs_ped, "docs_fac": docs_fac,
    }
    set_resp_cache(cache_key, resp)
    return resp



@router.get("/detalle")
def api_detalle(
    periodo: str = "",
    tipo: str = "",
    nro: str = "",
    scope: DataScope = Depends(get_data_scope),
):
    periodo, tipo, nro = periodo.strip(), tipo.strip().lower(), nro.strip()
    if not (re.match(r"^\d{4}_\d{2}$", periodo) or re.match(r"^ANIO_\d{4}$", periodo) or periodo == "HISTORICO"):
        raise HTTPException(status_code=400, detail="Periodo invalido")
    if tipo not in ("cotizacion", "pedido", "factura"):
        raise HTTPException(status_code=400, detail="Tipo invalido")

    pack = cargar_periodo_en_memoria(periodo)
    if pack is None:
        raise HTTPException(status_code=404, detail="No hay datos sincronizados")

    src, col_id = (pack["df_cot"], "Nro_Cotizacion") if tipo == "cotizacion" else ((pack["df_ped"], "Nro_Pedido") if tipo == "pedido" else (pack["df_fac"], "Nro_Factura"))
    df = src[src[col_id] == nro] if not src.empty else pd.DataFrame()
    if df.empty:
        raise HTTPException(status_code=404, detail=f"No se encontro el documento {nro}")

    cod_norm = first_valid(df["Cod_Asesor_Norm"]) if "Cod_Asesor_Norm" in df.columns else None
    info_ase = ASESORES_REPUESTOS.get(cod_norm)
    if not scope.can_access_advisor(cod_norm, info_ase["ubi"] if info_ase else None):
        raise HTTPException(
            status_code=403,
            detail="No tienes permisos para consultar documentos fuera de tu zona o cartera asignada",
        )
    usr_creador = first_valid(df["Usuario_Creador"])

    if tipo == "cotizacion":
        m_neto = float(df["Monto_Cotizado_Neto_USD"].sum())
        m_desc = float(df["Monto_Descuento_Cot_USD"].sum())
        costo_tot = float((df["Costo_Ref_Unit_USD"] * df["Cantidad_Cotizada"]).sum())
        resumen_doc = {
            "nro": nro, "numero_documento": first_valid(df["NumeroDocumento_Cot"]),
            "fecha_emision": first_valid(df["Fecha_Cotizacion"]), "fecha_vencimiento": first_valid(df["Fecha_Vencimiento"]),
            "estado": first_valid(df["Estado_Cotizacion"]), "situacion": first_valid(df["Situacion_Cotizacion"]),
            "motivo_rechazo": first_valid(df["Motivo_Rechazo"]), "motivo_anulacion": first_valid(df["Motivo_Anulacion"]),
            "estatus": first_valid(df["Estatus_Embudo"]), "cod_asesor": cod_norm,
            "asesor": info_ase["nombre"] if info_ase else first_valid(df["Asesor_Cotizo"]),
            "zona": info_ase["zona"] if info_ase else first_valid(df["Sucursal"]), "ubi": info_ase["ubi"] if info_ase else None,
            "usuario_creador": usr_creador, "usuario_creador_label": etiqueta_cotizador(usr_creador),
            "ultimo_usuario": first_valid(df["Ultimo_Usuario"]), "cliente_cod": first_valid(df["Cliente_Cod"]),
            "cliente_nombre": first_valid(df["Cliente_Nombre"]), "cliente_ruc": first_valid(df["Cliente_RUC"]),
            "moneda": first_valid(df["Moneda"]), "tipo_cambio": first_valid(df["Tipo_Cambio"]),
            "pedidos_ref": join_unique(df["Nro_Pedido_Ref"]), "fecha_pedido": first_valid(df["Fecha_Pedido"]),
            "horas_a_pedido": first_valid(df["Horas_Cot_a_Pedido"]), "facturas_ref": join_unique(df["Nro_Factura_Ref"]),
            "fecha_factura": first_valid(df["Fecha_Factura"]), "total_items": int(len(df)),
            "total_unidades": float(df["Cantidad_Cotizada"].sum()), "monto_bruto_usd": round(m_neto + m_desc, 2),
            "monto_descuento_usd": round(m_desc, 2), "monto_total_usd": round(m_neto, 2),
            "monto_pedido_usd": round(float(df["Monto_Pedido_USD"].sum()), 2),
            "monto_facturado_usd": round(float(df["Monto_Facturado_USD"].sum()), 2),
            "costo_total_usd": round(costo_tot, 2),
            "margen_ponderado_pct": round(((m_neto - costo_tot) / m_neto) * 100, 1) if (m_neto > 0 and costo_tot > 0) else None,
        }
    elif tipo == "pedido":
        resumen_doc = {
            "nro": nro, "numero_documento": first_valid(df["NumeroDocumento_Ped"]),
            "fecha_emision": first_valid(df["Fecha_Pedido"]), "origen": first_valid(df["Origen_Pedido"]),
            "cotizacion_origen": first_valid(df["Nro_Cotizacion_Origen"]), "estatus": first_valid(df["Estatus_Pedido_Embudo"]),
            "cod_asesor": cod_norm, "asesor": info_ase["nombre"] if info_ase else first_valid(df["Asesor"]),
            "zona": info_ase["zona"] if info_ase else first_valid(df["Sucursal"]), "ubi": info_ase["ubi"] if info_ase else None,
            "usuario_creador": usr_creador, "usuario_creador_label": etiqueta_cotizador(usr_creador),
            "ultimo_usuario": first_valid(df["Ultimo_Usuario"]), "cliente_nombre": first_valid(df["Cliente_Nombre"]),
            "cliente_ruc": first_valid(df["Cliente_RUC"]), "facturas_ref": join_unique(df["Nro_Factura_Ref"]),
            "fecha_factura": first_valid(df["Fecha_Factura"]), "nc_ref": join_unique(df["Nro_NC_Ref"]),
            "total_items": int(len(df)), "total_unidades": float(df["Cantidad_Pedida"].sum()),
            "monto_total_usd": round(float(df["Monto_Pedido_Neto_USD"].sum()), 2),
            "monto_facturado_usd": round(float(df["Monto_Facturado_Pedido_USD"].sum()), 2),
            "monto_nc_usd": round(float(df["Monto_NC_USD"].sum()), 2),
            "monto_neto_post_nc_usd": round(float(df["Monto_Neto_Efectivo_USD"].sum()), 2),
        }
    else:
        resumen_doc = {
            "nro": nro, "fecha_emision": first_valid(df["Fecha_Factura"]),
            "pedido_origen": first_valid(df["Nro_Pedido_Origen"]), "cotizacion_origen": first_valid(df["Nro_Cotizacion_Origen"]),
            "estatus": first_valid(df["Estatus_Factura_Embudo"]), "cod_asesor": cod_norm,
            "asesor": info_ase["nombre"] if info_ase else first_valid(df["Asesor_Fac"]),
            "zona": info_ase["zona"] if info_ase else first_valid(df["Sucursal"]), "ubi": info_ase["ubi"] if info_ase else None,
            "usuario_creador": usr_creador, "usuario_creador_label": etiqueta_cotizador(usr_creador),
            "cliente_nombre": first_valid(df["Cliente_Nombre"]), "cliente_ruc": first_valid(df["Cliente_RUC"]),
            "total_items": int(len(df)), "total_unidades": float(df["Cantidad_Facturada"].sum()),
            "monto_facturado_usd": round(float(df["Monto_Facturado_Neto_USD"].sum()), 2),
            "monto_nc_usd": round(float(df["Monto_NC_USD"].sum()), 2),
            "monto_neto_post_nc_usd": round(float(df["Monto_Neto_Post_NC_Fac_USD"].sum()), 2),
        }

    excluir = {"Dt_Cot", "Dt_Ped", "Dt_Fac", "Es_Ped_Int", "Es_Fac_Int", "Monto_Ped_Cot_Helper", "Monto_Fact_Cot_Helper"}
    df_out = df[[c for c in df.columns if c not in excluir]]
    resumen_doc, df_out = sanitizar_detalle_por_permisos(resumen_doc, df_out, scope)

    items_conciliados = []
    resumen_conciliacion = None
    if tipo == "cotizacion":
        from app_embudo.domains.exportaciones.router import _conciliar_items_cotizaciones

        df_conc = _conciliar_items_cotizaciones(
            df,
            pack.get("df_ped"),
            ver_costos=bool(getattr(scope, "ver_costos", False)),
        )
        if not df_conc.empty:
            items_conciliados = clean_records(df_conc)
            resumen_conciliacion = {
                "total_lineas": int(len(df_conc)),
                "vendidos_total": int((df_conc["Resultado_Item"] == "VENDIDO TOTAL").sum()),
                "facturados_parcial": int((df_conc["Resultado_Item"] == "FACTURADO PARCIAL").sum()),
                "quitados_no_vendidos": int((df_conc["Resultado_Item"] == "QUITADO / NO VENDIDO").sum()),
                "agregados_en_pedido_fac": int(df_conc["Origen_Item"].astype(str).str.startswith("AGREGADO").sum()),
                "monto_cotizado_usd": round(float(df_conc["Monto_Cotizado_USD"].sum()), 2),
                "monto_facturado_neto_usd": round(float(df_conc["Monto_Facturado_Neto_USD"].sum()), 2),
                "monto_no_vendido_usd": round(float(df_conc["Monto_No_Vendido_USD"].sum()), 2),
            }
            if not resumen_doc.get("pedidos_ref"):
                p_refs = join_unique(df_conc["Nro_Pedido_Ref"])
                if p_refs:
                    resumen_doc["pedidos_ref"] = p_refs
            if not resumen_doc.get("facturas_ref"):
                f_refs = join_unique(df_conc["Nro_Factura_Ref"])
                if f_refs:
                    resumen_doc["facturas_ref"] = f_refs

    return {
        "tipo": tipo,
        "nro": nro,
        "tiene_stock": pack["tiene_stock"],
        "resumen": resumen_doc,
        "items": clean_records(df_out),
        "items_conciliados": items_conciliados,
        "resumen_conciliacion": resumen_conciliacion,
    }



@router.post("/sync", response_model=SyncOut)
def api_sync(payload: SyncReq, user: Optional[dict] = Depends(get_optional_user)):
    from app_embudo.worker import run_embudo_sync_job

    trigger = "api_localhost"
    if user is not None:
        rol_u = str(user.get("rol") or "").strip().upper()
        if rol_u not in {"ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL"}:
            raise HTTPException(
                status_code=403,
                detail="Solo perfiles de administracion o gerencia pueden ejecutar sincronizaciones manuales.",
            )
        trigger = f"manual:{user.get('username', 'user')}"
    if not SYNC_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Ya hay una sincronizacion en curso.")
    try:
        periodo = payload.periodo.strip().replace('-', '_')
        res = run_embudo_sync_job(periodo=periodo, trigger_source=trigger)
        if res["ok"]:
            limpiar_cache_ram(solo_vistas=True)
            clear_resp_cache()
        return {
            "ok": res["ok"],
            "stdout": res["stdout"],
            "stderr": res["stderr"],
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
    finally:
        SYNC_LOCK.release()


@router.get("/sync/status")
def api_sync_status(user: dict = Depends(get_current_user)):
    rol_u = str(user.get("rol") or "").strip().upper()
    summary = get_sync_status_summary(limit_runs=20)
    if rol_u in {"ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL"}:
        summary["data_engine"] = get_analytical_engine_diagnostics()
        summary["ram_cache"] = get_ram_cache_stats()
    return summary


@router.get("/alertas-proactivas")
def api_alertas_proactivas(
    periodo: str = "",
    umbral_pedido: float = 3000.0,
    umbral_margen: float = 15.0,
    scope: DataScope = Depends(get_data_scope),
):
    from app_embudo.core.duckdb_engine import calcular_alertas_proactivas

    ck = ("alertas_pro", scope.rol, scope.ubi_scope, scope.cod_asesor, periodo.strip(), round(umbral_pedido, 0), round(umbral_margen, 1))
    cached = get_resp_cache(ck)
    if cached is not None:
        return cached
    res = calcular_alertas_proactivas(
        scope=scope,
        periodo=periodo,
        umbral_pedido_usd=umbral_pedido,
        umbral_margen_pct=umbral_margen,
    )
    return set_resp_cache(ck, res)


@router.get("/analytics/duckdb-resumen")
def api_analytics_duckdb_resumen(
    top_n: int = 10,
    scope: DataScope = Depends(get_data_scope),
):
    from app_embudo.core.duckdb_engine import resumen_historico_duckdb

    ck = ("duckdb_hist_res", scope.rol, scope.ubi_scope, scope.cod_asesor, int(top_n))
    cached = get_resp_cache(ck)
    if cached is not None:
        return cached
    res = resumen_historico_duckdb(scope=scope, top_n=top_n)
    return set_resp_cache(ck, res)

@router.get("/dashboard/facturacion-horas")
def api_dashboard_facturacion_horas(
    periodo: str = "",
    dia: str = "",
    corte_hasta: str = "",
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    asesor: str = "",
    reglas: int = 1,
    scope: DataScope = Depends(get_data_scope),
):
    """Facturacion real y Notas de Credito por hora exacta de emision (Spring ERP)."""
    import sqlite3

    ubi_eff = str(scope.ubi_scope or ubi or "").strip().upper()
    ase_eff = str(scope.cod_asesor or asesor or "").strip()
    zona_eff = str(zona or "").strip().upper()
    est_eff = str(estado_asesor or "").strip().upper()
    per_raw = str(periodo or "").strip().replace("-", "_")
    dia_raw = str(dia or "").strip()
    corte_raw = str(corte_hasta or "").strip()
    reglas_on = 1 if int(reglas or 0) == 1 else 0

    ck = (
        "dash_fact_horas_v1",
        scope.rol,
        scope.ubi_scope,
        scope.cod_asesor,
        per_raw,
        dia_raw,
        corte_raw,
        ubi_eff,
        zona_eff,
        est_eff,
        ase_eff,
        reglas_on,
    )
    cached = get_resp_cache(ck)
    if cached is not None:
        return cached

    def _norm_cod(val) -> str:
        s = str(val or "").strip()
        return s.zfill(3) if s.isdigit() else s

    horas_lab = list(range(7, 21))
    horas_keys = [str(h).zfill(2) for h in horas_lab]

    if not os.path.exists(DB_CACHE):
        return {
            "etiqueta": "Sin cache ERP",
            "horas": horas_keys,
            "filas": [],
            "totales_hora": {hk: {"bruto": 0.0, "nc": 0.0, "neto": 0.0, "fac_docs": 0, "nc_docs": 0} for hk in horas_keys},
            "totales_equipo": {
                "bruto": 0.0, "nc": 0.0, "neto": 0.0, "fac_docs": 0, "nc_docs": 0,
                "fuera_bruto": 0.0, "fuera_nc": 0.0, "fuera_neto": 0.0, "fuera_fac_docs": 0, "fuera_nc_docs": 0,
                "hora_pico": "", "hora_pico_neto": 0.0, "hora_pico_fac_docs": 0,
            },
            "notas_credito": [],
            "tiene_fuera_horario": False,
        }

    with sqlite3.connect(DB_CACHE, timeout=15) as con:
        tbls = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if "velocimetro_oficial_detalle" not in tbls:
            return {
                "etiqueta": "Sin tabla oficial",
                "horas": horas_keys,
                "filas": [],
                "totales_hora": {hk: {"bruto": 0.0, "nc": 0.0, "neto": 0.0, "fac_docs": 0, "nc_docs": 0} for hk in horas_keys},
                "totales_equipo": {
                    "bruto": 0.0, "nc": 0.0, "neto": 0.0, "fac_docs": 0, "nc_docs": 0,
                    "fuera_bruto": 0.0, "fuera_nc": 0.0, "fuera_neto": 0.0, "fuera_fac_docs": 0, "fuera_nc_docs": 0,
                    "hora_pico": "", "hora_pico_neto": 0.0, "hora_pico_fac_docs": 0,
                },
                "notas_credito": [],
                "tiene_fuera_horario": False,
            }

        cols_exist = {r[1].lower(): r[1] for r in con.execute("PRAGMA table_info(velocimetro_oficial_detalle)").fetchall()}

        def _sel(name: str, fallback: str) -> str:
            real = cols_exist.get(name.lower())
            return f"{real} AS {name}" if real else f"{fallback} AS {name}"

        max_fecha_row = con.execute("SELECT MAX(substr(CAST(fecha AS TEXT), 1, 10)) FROM velocimetro_oficial_detalle").fetchone()
        max_fecha = str(max_fecha_row[0] or "")[:10] if max_fecha_row else ""

        where_sql = "1=1"
        params = []
        etiqueta = ""

        if dia_raw and ".." in dia_raw:
            a, b = [x.strip()[:10] for x in dia_raw.split("..", 1)]
            if a > b:
                a, b = b, a
            where_sql = "substr(CAST(fecha AS TEXT), 1, 10) BETWEEN ? AND ?"
            params = [a, b]
            etiqueta = f"Rango {a} al {b}"
        elif re.match(r"^\d{4}-\d{2}-\d{2}$", dia_raw):
            where_sql = "substr(CAST(fecha AS TEXT), 1, 10) = ?"
            params = [dia_raw]
            etiqueta = f"Dia {dia_raw}"
        elif re.match(r"^\d{4}_\d{2}$", per_raw):
            anno_v, mes_v = int(per_raw[:4]), int(per_raw[5:7])
            if corte_raw and re.match(r"^\d{4}-\d{2}-\d{2}$", corte_raw):
                where_sql = "anno = ? AND mes = ? AND substr(CAST(fecha AS TEXT), 1, 10) <= ?"
                params = [anno_v, mes_v, corte_raw]
                etiqueta = f"{per_raw.replace('_', '-')} (corte al {corte_raw})"
            else:
                where_sql = "anno = ? AND mes = ?"
                params = [anno_v, mes_v]
                etiqueta = f"Mes {per_raw.replace('_', '-')}"
        elif re.match(r"^ANIO_(\d{4})$", per_raw.upper()):
            anno_v = int(per_raw[5:9])
            where_sql = "anno = ?"
            params = [anno_v]
            etiqueta = f"Anio {anno_v}"
        elif per_raw.upper() == "HISTORICO":
            where_sql = "1=1"
            params = []
            etiqueta = "Historico completo"
        else:
            ym_def = max_fecha[:7] if len(max_fecha) >= 7 else datetime.now().strftime("%Y-%m")
            anno_v, mes_v = int(ym_def[:4]), int(ym_def[5:7])
            if corte_raw and re.match(r"^\d{4}-\d{2}-\d{2}$", corte_raw):
                where_sql = "anno = ? AND mes = ? AND substr(CAST(fecha AS TEXT), 1, 10) <= ?"
                params = [anno_v, mes_v, corte_raw]
                etiqueta = f"{ym_def} (corte al {corte_raw})"
            else:
                where_sql = "anno = ? AND mes = ?"
                params = [anno_v, mes_v]
                etiqueta = f"Mes {ym_def}"

        sql = f"""
            SELECT
                {_sel("anno", "0")},
                {_sel("mes", "0")},
                {_sel("fecha", "''")},
                {_sel("fecha_hora", "''")},
                {_sel("comprobante", "''")},
                {_sel("tipo_comprobante", "'FA'")},
                {_sel("doc_fiscal", "''")},
                {_sel("id_vendedor", "''")},
                {_sel("vendedor", "''")},
                {_sel("region_mayor", "''")},
                {_sel("cliente_nombre", "''")},
                {_sel("cliente_ruc", "''")},
                {_sel("codigo_repuesto", "''")},
                {_sel("descripcion_repuesto", "''")},
                {_sel("venta_bruta_usd", "0")},
                {_sel("notas_credito_usd", "0")},
                {_sel("venta_neta_usd", "0")}
            FROM velocimetro_oficial_detalle
            WHERE {where_sql}
        """
        df = pd.read_sql_query(sql, con, params=params)

        nc_meta_map: dict[str, dict] = {}
        if not df.empty:
            ym_pairs = sorted({
                f"{int(a):04d}_{int(m):02d}"
                for a, m in zip(df["anno"].fillna(0), df["mes"].fillna(0))
                if int(a or 0) > 0 and int(m or 0) > 0
            })
            for ym in ym_pairs:
                t_nc = f"notas_credito_{ym}"
                if t_nc not in tbls:
                    continue
                for r in con.execute(
                    f"""
                    SELECT
                        TRIM(CAST(Nro_NC AS TEXT)) AS nro_nc,
                        MAX(TRIM(COALESCE(Serie_NC, ''))) AS serie,
                        MAX(COALESCE(Numero_NC, '')) AS numero,
                        MAX(TRIM(COALESCE(Motivo_NC_SUNAT, ''))) AS motivo,
                        MAX(TRIM(COALESCE(Documento_Factura_Origen, ''))) AS fac_orig
                    FROM {t_nc}
                    GROUP BY TRIM(CAST(Nro_NC AS TEXT))
                    """
                ).fetchall():
                    nro_k = str(r[0] or "").strip()
                    if not nro_k:
                        continue
                    ser = str(r[1] or "").strip()
                    num = str(r[2] or "").strip()
                    dfisc = f"{ser}-{num}" if (ser and num) else (ser or num)
                    nc_meta_map[nro_k] = {
                        "doc_fiscal": dfisc,
                        "motivo": str(r[3] or "").strip(),
                        "factura_origen": str(r[4] or "").strip(),
                    }

    if df.empty:
        return set_resp_cache(ck, {
            "etiqueta": etiqueta,
            "horas": horas_keys,
            "filas": [],
            "totales_hora": {hk: {"bruto": 0.0, "nc": 0.0, "neto": 0.0, "fac_docs": 0, "nc_docs": 0} for hk in horas_keys},
            "totales_equipo": {
                "bruto": 0.0, "nc": 0.0, "neto": 0.0, "fac_docs": 0, "nc_docs": 0,
                "fuera_bruto": 0.0, "fuera_nc": 0.0, "fuera_neto": 0.0, "fuera_fac_docs": 0, "fuera_nc_docs": 0,
                "hora_pico": "", "hora_pico_neto": 0.0, "hora_pico_fac_docs": 0,
            },
            "notas_credito": [],
            "tiene_fuera_horario": False,
        })

    for col in ("venta_bruta_usd", "notas_credito_usd", "venta_neta_usd"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    df["Cod_Asesor_Norm"] = df["id_vendedor"].map(_norm_cod)
    cods_repuestos = {"001"} | {_norm_cod(k) for k in ASESORES_REPUESTOS.keys()}
    vend_up = df["vendedor"].fillna("").astype(str).str.upper()
    es_taller = (
        vend_up.str.contains("TALLER", na=False)
        | vend_up.str.contains("SINIESTRO", na=False)
        | vend_up.str.contains("CONCESI", na=False)
    )
    df = df[df["Cod_Asesor_Norm"].isin(cods_repuestos) & (~es_taller)].copy()

    if not df.empty:
        def _cfg_field(cod: str, fld: str, fallback: str = "") -> str:
            info = ASESORES_REPUESTOS.get(cod)
            if info and info.get(fld):
                return str(info[fld]).strip()
            return fallback

        df["Asesor_Nombre"] = df["Cod_Asesor_Norm"].map(
            lambda c: _cfg_field(c, "nombre", "")
        )
        df["Asesor_Nombre"] = np.where(
            df["Asesor_Nombre"] != "",
            df["Asesor_Nombre"],
            df["vendedor"].fillna(df["Cod_Asesor_Norm"]).astype(str).str.strip(),
        )
        df["Ubi_Norm"] = [
            (_cfg_field(c, "ubi", "") or (str(rm or "").strip().upper() if str(rm or "").strip().upper() in {"CENTRO", "NORTE", "SUR"} else "CENTRO")).upper()
            for c, rm in zip(df["Cod_Asesor_Norm"], df["region_mayor"])
        ]
        df["Zona_Norm"] = [_cfg_field(c, "zona", "").strip() for c in df["Cod_Asesor_Norm"]]
        df["Estado_Norm"] = [_cfg_field(c, "estado", "ACTIVO").upper() for c in df["Cod_Asesor_Norm"]]

        if ubi_eff and ubi_eff not in {"TODAS", "TODOS"}:
            df = df[df["Ubi_Norm"] == ubi_eff].copy()
        if zona_eff and zona_eff not in {"TODAS", "TODOS"}:
            df = df[df["Zona_Norm"].str.upper() == zona_eff].copy()
        if est_eff and est_eff not in {"TODOS", "TODAS"}:
            df = df[df["Estado_Norm"] == est_eff].copy()
        if ase_eff:
            ase_up = ase_eff.upper()
            ase_cod = _norm_cod(ase_eff)
            df = df[
                (df["Cod_Asesor_Norm"] == ase_cod)
                | (df["Asesor_Nombre"].str.upper() == ase_up)
            ].copy()

    if not df.empty and reglas_on == 1:
        reglas_dyn = obtener_reglas_activas()
        df["Cliente_Nombre"] = df["cliente_nombre"].fillna("").astype(str)
        df["Cliente_RUC"] = df["cliente_ruc"].fillna("").astype(str)
        df["Mes"] = df["fecha"].fillna("").astype(str).str.slice(0, 7)
        df["Codigo_Repuesto"] = df["codigo_repuesto"].fillna("").astype(str)
        df["Descripcion_Repuesto"] = df["descripcion_repuesto"].fillna("").astype(str)
        df, _ = aplicar_exclusion_clientes(df, reglas_dyn.get("clientes", []))
        df, _ = aplicar_exclusion_productos(df, reglas_dyn.get("productos", []))

    if df.empty:
        return set_resp_cache(ck, {
            "etiqueta": etiqueta,
            "horas": horas_keys,
            "filas": [],
            "totales_hora": {hk: {"bruto": 0.0, "nc": 0.0, "neto": 0.0, "fac_docs": 0, "nc_docs": 0} for hk in horas_keys},
            "totales_equipo": {
                "bruto": 0.0, "nc": 0.0, "neto": 0.0, "fac_docs": 0, "nc_docs": 0,
                "fuera_bruto": 0.0, "fuera_nc": 0.0, "fuera_neto": 0.0, "fuera_fac_docs": 0, "fuera_nc_docs": 0,
                "hora_pico": "", "hora_pico_neto": 0.0, "hora_pico_fac_docs": 0,
            },
            "notas_credito": [],
            "tiene_fuera_horario": False,
        })

    # Extraer hora exacta de emision (HH) desde fecha_hora
    fh_s = df["fecha_hora"].fillna("").astype(str).str.strip()
    hh_raw = fh_s.str.slice(11, 13)
    df["hh_int_col"] = pd.to_numeric(hh_raw, errors="coerce").fillna(-1).astype(int)
    df["comp_id"] = df["comprobante"].fillna("").astype(str).str.strip()
    df["tipo_col"] = df["tipo_comprobante"].fillna("FA").astype(str).str.strip().str.upper()

    # Agrupar por comprobante para evitar duplicar conteos o partir una factura con linea negativa
    grp_ase: dict[str, dict] = {}
    tot_hora = {hk: {"bruto": 0.0, "nc": 0.0, "neto": 0.0, "fac_docs": 0, "nc_docs": 0} for hk in horas_keys}
    tot_eq = {
        "bruto": 0.0, "nc": 0.0, "neto": 0.0, "fac_docs": 0, "nc_docs": 0,
        "fuera_bruto": 0.0, "fuera_nc": 0.0, "fuera_neto": 0.0, "fuera_fac_docs": 0, "fuera_nc_docs": 0,
    }
    notas_credito_list = []

    docs_df = df.groupby(["comp_id"], as_index=False, sort=False).agg(
        cod=("Cod_Asesor_Norm", "first"),
        asesor=("Asesor_Nombre", "first"),
        ubi=("Ubi_Norm", "first"),
        zona=("Zona_Norm", "first"),
        fecha=("fecha", "first"),
        fecha_hora=("fecha_hora", "first"),
        hh_int=("hh_int_col", "first"),
        tipo=("tipo_col", "first"),
        doc_fiscal=("doc_fiscal", "first"),
        cliente=("cliente_nombre", "first"),
        bruto=("venta_bruta_usd", "sum"),
        nc=("notas_credito_usd", "sum"),
        neto=("venta_neta_usd", "sum"),
    )

    for row in docs_df.itertuples(index=False):
        cod = str(row.cod or "")
        nom = str(row.asesor or cod)
        ubi_v = str(row.ubi or "CENTRO")
        zona_v = str(row.zona or "")
        hh = int(row.hh_int)
        en_rango = 7 <= hh <= 20
        hk = str(hh).zfill(2) if en_rango else "FUERA"
        bruto_v = float(row.bruto or 0.0)
        nc_v = float(row.nc or 0.0)
        neto_v = float(row.neto or 0.0)
        tipo_doc = str(row.tipo or "").strip().upper()
        es_nc = (tipo_doc == "NC") or (neto_v < -0.001) or (abs(nc_v) > 0.001 and bruto_v <= 0.001)
        comp = str(row.comp_id or "")

        slot_a = grp_ase.setdefault(cod, {
            "id": cod,
            "label": nom,
            "ubi": ubi_v,
            "zona": zona_v,
            "horas": {},
            "total_bruto": 0.0,
            "total_nc": 0.0,
            "total_neto": 0.0,
            "total_fac_docs": 0,
            "total_nc_docs": 0,
            "fuera_bruto": 0.0,
            "fuera_nc": 0.0,
            "fuera_neto": 0.0,
            "fuera_fac_docs": 0,
            "fuera_nc_docs": 0,
        })

        slot_a["total_bruto"] += bruto_v
        slot_a["total_nc"] += nc_v
        slot_a["total_neto"] += neto_v
        tot_eq["bruto"] += bruto_v
        tot_eq["nc"] += nc_v
        tot_eq["neto"] += neto_v

        if es_nc:
            slot_a["total_nc_docs"] += 1
            tot_eq["nc_docs"] += 1
            fh_str = str(row.fecha_hora or "")
            hhmm = fh_str[11:16] if len(fh_str) >= 16 else (f"{hk}:00" if en_rango else "--:--")
            meta_nc = nc_meta_map.get(comp, {})
            dfisc_nc = meta_nc.get("doc_fiscal") or str(row.doc_fiscal or "").strip() or comp
            notas_credito_list.append({
                "comprobante": comp,
                "doc_fiscal": dfisc_nc,
                "fecha": str(row.fecha or "")[:10],
                "fecha_hora": fh_str[:19],
                "hora": hk,
                "hhmm": hhmm,
                "cod_asesor": cod,
                "asesor": nom,
                "ubi": ubi_v,
                "cliente": str(row.cliente or "SIN CLIENTE").strip(),
                "monto_usd": round(nc_v if abs(nc_v) > 0.001 else neto_v, 2),
                "motivo": meta_nc.get("motivo", ""),
                "factura_origen": meta_nc.get("factura_origen", ""),
            })
        else:
            slot_a["total_fac_docs"] += 1
            tot_eq["fac_docs"] += 1

        if en_rango:
            cell = slot_a["horas"].setdefault(hk, {"bruto": 0.0, "nc": 0.0, "neto": 0.0, "fac_docs": 0, "nc_docs": 0})
            cell["bruto"] += bruto_v
            cell["nc"] += nc_v
            cell["neto"] += neto_v
            tot_hora[hk]["bruto"] += bruto_v
            tot_hora[hk]["nc"] += nc_v
            tot_hora[hk]["neto"] += neto_v
            if es_nc:
                cell["nc_docs"] += 1
                tot_hora[hk]["nc_docs"] += 1
            else:
                cell["fac_docs"] += 1
                tot_hora[hk]["fac_docs"] += 1
        else:
            slot_a["fuera_bruto"] += bruto_v
            slot_a["fuera_nc"] += nc_v
            slot_a["fuera_neto"] += neto_v
            tot_eq["fuera_bruto"] += bruto_v
            tot_eq["fuera_nc"] += nc_v
            tot_eq["fuera_neto"] += neto_v
            if es_nc:
                slot_a["fuera_nc_docs"] += 1
                tot_eq["fuera_nc_docs"] += 1
            else:
                slot_a["fuera_fac_docs"] += 1
                tot_eq["fuera_fac_docs"] += 1

    filas_out = []
    for a in grp_ase.values():
        horas_clean = {}
        for hk, cv in a["horas"].items():
            horas_clean[hk] = {
                "bruto": round(cv["bruto"], 2),
                "nc": round(cv["nc"], 2),
                "neto": round(cv["neto"], 2),
                "fac_docs": int(cv["fac_docs"]),
                "nc_docs": int(cv["nc_docs"]),
            }
        filas_out.append({
            "id": a["id"],
            "label": a["label"],
            "ubi": a["ubi"],
            "zona": a["zona"],
            "horas": horas_clean,
            "total_bruto": round(a["total_bruto"], 2),
            "total_nc": round(a["total_nc"], 2),
            "total_neto": round(a["total_neto"], 2),
            "total_fac_docs": int(a["total_fac_docs"]),
            "total_nc_docs": int(a["total_nc_docs"]),
            "fuera_bruto": round(a["fuera_bruto"], 2),
            "fuera_nc": round(a["fuera_nc"], 2),
            "fuera_neto": round(a["fuera_neto"], 2),
            "fuera_fac_docs": int(a["fuera_fac_docs"]),
            "fuera_nc_docs": int(a["fuera_nc_docs"]),
        })

    filas_out.sort(key=lambda x: (x["total_neto"], x["total_bruto"]), reverse=True)
    notas_credito_list.sort(key=lambda x: x["fecha_hora"], reverse=True)

    hora_pico = ""
    hora_pico_neto = -1e18
    hora_pico_fac = 0
    for hk in horas_keys:
        th = tot_hora[hk]
        th["bruto"] = round(th["bruto"], 2)
        th["nc"] = round(th["nc"], 2)
        th["neto"] = round(th["neto"], 2)
        if th["neto"] > hora_pico_neto and (th["fac_docs"] > 0 or th["nc_docs"] > 0):
            hora_pico_neto = th["neto"]
            hora_pico = hk
            hora_pico_fac = int(th["fac_docs"])

    tiene_fuera = (tot_eq["fuera_fac_docs"] > 0 or tot_eq["fuera_nc_docs"] > 0)
    resp = {
        "etiqueta": etiqueta,
        "horas": horas_keys,
        "filas": filas_out,
        "totales_hora": tot_hora,
        "totales_equipo": {
            "bruto": round(tot_eq["bruto"], 2),
            "nc": round(tot_eq["nc"], 2),
            "neto": round(tot_eq["neto"], 2),
            "fac_docs": int(tot_eq["fac_docs"]),
            "nc_docs": int(tot_eq["nc_docs"]),
            "fuera_bruto": round(tot_eq["fuera_bruto"], 2),
            "fuera_nc": round(tot_eq["fuera_nc"], 2),
            "fuera_neto": round(tot_eq["fuera_neto"], 2),
            "fuera_fac_docs": int(tot_eq["fuera_fac_docs"]),
            "fuera_nc_docs": int(tot_eq["fuera_nc_docs"]),
            "hora_pico": hora_pico,
            "hora_pico_neto": round(hora_pico_neto, 2) if hora_pico else 0.0,
            "hora_pico_fac_docs": hora_pico_fac,
        },
        "notas_credito": notas_credito_list,
        "tiene_fuera_horario": tiene_fuera,
    }
    return set_resp_cache(ck, resp)


# === [MODULO_MATRIZ_ANUAL_2026_START] ===
@router.get("/historico/matriz-anual-2026")
def api_matriz_anual_2026(
    anio: int = 2026,
    incluir_ambos_anios: int = 0,
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    asesor: str = "",
    reglas: int = 1,
    scope: DataScope = Depends(get_data_scope),
):
    if isinstance(scope, DataScope):
        if scope.ubi_scope:
            ubi = scope.ubi_scope
        if scope.cod_asesor:
            asesor = scope.cod_asesor
    import sqlite3
    import pandas as pd
    from app_embudo.config import ASESORES_REPUESTOS, DB_CACHE, DB_CONFIG
    from app_embudo.core.metas_loader import cargar_metas_diarias
    from app_embudo.core.business_rules import (
        obtener_reglas_activas,
        aplicar_exclusion_clientes,
        aplicar_exclusion_productos,
    )

    anio_req = int(anio or 2026)
    inc_ambos = int(incluir_ambos_anios or 0)

    cache_key = (
        "matriz_anual_multianio_v3",
        anio_req,
        inc_ambos,
        ubi.strip().upper(),
        zona.strip().upper(),
        estado_asesor.strip().upper(),
        asesor.strip().upper(),
        int(reglas),
    )
    cached_res = get_resp_cache(cache_key)
    if cached_res is not None:
        return cached_res

    def _norm_cod(val) -> str:
        s = str(val or "").strip()
        if s.endswith(".0"):
            s = s[:-2]
        return s.zfill(3) if s.isdigit() else s.upper()

    def _pct_var(act: float, base: float):
        if base is None or abs(float(base)) < 0.01:
            return None
        return round(((float(act) - float(base)) / abs(float(base))) * 100.0, 1)

    meses_nums = list(range(1, 13))
    meses_labels = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]

    # 1. Cargar detalle 2025 y 2026 aplicando exactamente las mismas reglas de negocio
    with sqlite3.connect(DB_CACHE) as conn:
        df_all = pd.read_sql_query(
            """
            SELECT
                anno,
                mes,
                substr(CAST(fecha AS TEXT), 1, 10) AS fecha,
                id_vendedor,
                vendedor,
                sucursal,
                region_mayor,
                cliente_nombre AS Cliente_Nombre,
                cliente_ruc AS Cliente_RUC,
                codigo_repuesto AS Codigo_Repuesto,
                descripcion_repuesto AS Descripcion_Repuesto,
                COALESCE(venta_bruta_usd, 0.0) AS venta_bruta_usd,
                COALESCE(notas_credito_usd, 0.0) AS notas_credito_usd,
                COALESCE(venta_neta_usd, 0.0) AS venta_neta_usd,
                COALESCE(costo_usd, 0.0) AS costo_usd
            FROM velocimetro_oficial_detalle
            WHERE anno IN (2025, 2026)
            """,
            conn,
        )

    reglas_excluidas_cli = 0
    reglas_excluidas_prod = 0
    if int(reglas) == 1 and not df_all.empty:
        reg = obtener_reglas_activas()
        res_c = aplicar_exclusion_clientes(df_all, reg.get("clientes", []))
        if isinstance(res_c, tuple):
            df_all, reglas_excluidas_cli = res_c[0], int(res_c[1] or 0)
        else:
            df_all = res_c
        res_p = aplicar_exclusion_productos(df_all, reg.get("productos", []))
        if isinstance(res_p, tuple):
            df_all, reglas_excluidas_prod = res_p[0], int(res_p[1] or 0)
        else:
            df_all = res_p

    if not df_all.empty:
        df_all["anno_int"] = pd.to_numeric(df_all["anno"], errors="coerce").fillna(0).astype(int)
        df_all["mes_int"] = pd.to_numeric(df_all["mes"], errors="coerce").fillna(0).astype(int)
        df_all["dia_int"] = pd.to_numeric(df_all["fecha"].str.slice(8, 10), errors="coerce").fillna(1).astype(int)
        df_all["cod_norm"] = df_all["id_vendedor"].map(_norm_cod)
    else:
        df_all["anno_int"] = pd.Series(dtype=int)
        df_all["mes_int"] = pd.Series(dtype=int)
        df_all["dia_int"] = pd.Series(dtype=int)
        df_all["cod_norm"] = pd.Series(dtype=str)

    max_anio_bd = int(df_all["anno_int"].max()) if not df_all.empty else 2026
    es_anio_cerrado = (anio_req < max_anio_bd)

    df_26_ref = df_all[df_all["anno_int"] == 2026]
    if not df_26_ref.empty:
        mes_vivo_26 = int(df_26_ref["mes_int"].max())
        max_fecha_vivo_26 = str(df_26_ref[df_26_ref["mes_int"] == mes_vivo_26]["fecha"].dropna().max() or f"2026-{mes_vivo_26:02d}-05")
        dia_corte_26 = int(max_fecha_vivo_26[8:10]) if len(max_fecha_vivo_26) >= 10 else 5
    else:
        mes_vivo_26 = 12
        max_fecha_vivo_26 = "2026-12-05"
        dia_corte_26 = 5

    df_det = df_all[df_all["anno_int"] == anio_req]
    if es_anio_cerrado:
        mes_en_vivo = 0
        max_fecha_vivo = str(df_det["fecha"].dropna().max() or f"{anio_req}-12-31") if not df_det.empty else f"{anio_req}-12-31"
    else:
        mes_en_vivo = int(df_det["mes_int"].max()) if not df_det.empty else 12
        max_fecha_vivo = str(df_det[df_det["mes_int"] == mes_en_vivo]["fecha"].dropna().max() or f"{anio_req}-{mes_en_vivo:02d}-01") if not df_det.empty else f"{anio_req}-12-01"

    # 2. Cargar metas mensuales y ritmo diario esperado para el anio solicitado
    metas_mes_map = {}
    meta_esp_vivo_map = {}
    ritmo_esperado_pct = 100.0 if es_anio_cerrado else 0.0

    try:
        df_md = cargar_metas_diarias()
    except Exception:
        df_md = pd.DataFrame()

    if df_md is not None and not df_md.empty:
        df_md = df_md.copy()
        df_md["Anio_Int"] = pd.to_numeric(df_md.get("Anio"), errors="coerce").fillna(0).astype(int)
        df_md = df_md[df_md["Anio_Int"] == anio_req]
        if not df_md.empty:
            df_md["cod_norm"] = df_md["Cod_Asesor_Norm"].map(_norm_cod)
            df_md["mes_int"] = pd.to_numeric(df_md["Mes"].astype(str).str.slice(5, 7), errors="coerce").fillna(0).astype(int)
            df_md["Dia_Str"] = pd.to_datetime(df_md["Dia"], errors="coerce").dt.strftime("%Y-%m-%d").fillna(df_md["Dia"].astype(str).str.slice(0, 10))
            df_md["MetaMes_Num"] = pd.to_numeric(df_md["MetaMes"], errors="coerce").fillna(0.0)
            df_md["MetaDia_Num"] = pd.to_numeric(df_md["MetaDia"], errors="coerce").fillna(0.0)

            grp_mm = df_md.groupby(["cod_norm", "mes_int"])["MetaMes_Num"].max()
            for (c_k, m_k), val_m in grp_mm.items():
                if m_k in meses_nums and val_m > 0:
                    metas_mes_map[(c_k, int(m_k))] = float(val_m)

            if not es_anio_cerrado and mes_en_vivo > 0:
                df_md_vivo = df_md[df_md["mes_int"] == mes_en_vivo]
                if not df_md_vivo.empty:
                    df_corte = df_md_vivo[df_md_vivo["Dia_Str"] <= max_fecha_vivo]
                    grp_esp = df_corte.groupby("cod_norm")["MetaDia_Num"].sum()
                    for c_k, val_e in grp_esp.items():
                        meta_esp_vivo_map[c_k] = float(val_e)
                    tot_meta_vivo = float(df_md_vivo.groupby("cod_norm")["MetaMes_Num"].max().sum())
                    tot_esp_vivo = float(grp_esp.sum())
                    if tot_meta_vivo > 0:
                        ritmo_esperado_pct = round((tot_esp_vivo / tot_meta_vivo) * 100.0, 2)

    # 3. Overrides desde config_negocio.db (metas_asesores_periodo)
    meta_cfg_extra_info = {}
    meta_cfg_any_year = {}
    if os.path.exists(DB_CONFIG):
        with sqlite3.connect(DB_CONFIG) as c_cfg:
            c_cfg.row_factory = sqlite3.Row
            ex_t = c_cfg.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='metas_asesores_periodo'"
            ).fetchone()
            if ex_t:
                for r_all in c_cfg.execute("SELECT cod_asesor, asesor, zona, ubi, estado FROM metas_asesores_periodo"):
                    ck_a = _norm_cod(r_all["cod_asesor"])
                    meta_cfg_any_year[ck_a] = {
                        "nombre": str(r_all["asesor"] or "").strip(),
                        "zona": str(r_all["zona"] or "").strip(),
                        "ubi": str(r_all["ubi"] or "").strip().upper(),
                        "estado": str(r_all["estado"] or "ACTIVO").strip().upper(),
                    }
                rows_cfg = c_cfg.execute(
                    """
                    SELECT periodo, cod_asesor, asesor, zona, ubi, meta_venta_usd, estado
                    FROM metas_asesores_periodo
                    WHERE periodo LIKE ? OR periodo LIKE ?
                    """,
                    (f"{anio_req}-%", f"{anio_req}_%"),
                ).fetchall()
                for r in rows_cfg:
                    per_txt = str(r["periodo"] or "").strip().replace("_", "-")
                    if len(per_txt) >= 7 and per_txt[5:7].isdigit():
                        m_cfg = int(per_txt[5:7])
                        c_cfg_k = _norm_cod(r["cod_asesor"])
                        est_cfg = str(r["estado"] or "ACTIVO").strip().upper()
                        # Conservar la meta historica del mes aunque el asesor luego haya pasado a INACTIVO.
                        # Si en un mes no corresponde meta, el registro debe tener meta_venta_usd = 0.
                        mv_cfg = float(r["meta_venta_usd"] or 0.0)
                        metas_mes_map[(c_cfg_k, m_cfg)] = mv_cfg
                        meta_cfg_extra_info[c_cfg_k] = {
                            "nombre": str(r["asesor"] or "").strip(),
                            "zona": str(r["zona"] or "").strip(),
                            "ubi": str(r["ubi"] or "").strip().upper(),
                            "estado": est_cfg,
                        }

    tiene_metas_anio = any(v > 0 for v in metas_mes_map.values())

    # 4. Agregar ventas y costos por (anno, cod_norm, mes_int) + corte comparable 2025 para el mes vivo de 2026
    ventas_anio_map = {}
    costos_anio_map = {}
    ventas_25_corte_vivo = {}

    if not df_all.empty:
        grp_all = df_all.groupby(["anno_int", "cod_norm", "mes_int"]).agg(
            venta=("venta_neta_usd", "sum"),
            costo=("costo_usd", "sum"),
        )
        for (a_k, c_k, m_k), row_v in grp_all.iterrows():
            ventas_anio_map[(int(a_k), c_k, int(m_k))] = float(row_v["venta"] or 0.0)
            costos_anio_map[(int(a_k), c_k, int(m_k))] = float(row_v["costo"] or 0.0)

        df_25_mtd = df_all[
            (df_all["anno_int"] == 2025)
            & (df_all["mes_int"] == mes_vivo_26)
            & (df_all["dia_int"] <= dia_corte_26)
        ]
        if not df_25_mtd.empty:
            for c_k, val_s in df_25_mtd.groupby("cod_norm")["venta_neta_usd"].sum().items():
                ventas_25_corte_vivo[c_k] = float(val_s or 0.0)

    # 5. Universo oficial de asesores de Mostrador Repuestos
    cods_mostrador = set(_norm_cod(k) for k in ASESORES_REPUESTOS.keys())
    for c_k in meta_cfg_any_year.keys():
        if c_k != "000":
            cods_mostrador.add(c_k)
    for (c_k, _) in metas_mes_map.keys():
        if c_k != "000":
            cods_mostrador.add(c_k)

    ubi_f = ubi.strip().upper()
    zona_f = zona.strip().upper()
    est_f = estado_asesor.strip().upper()
    ase_f = asesor.strip().upper()

    orden_ubi = {"CENTRO": 1, "NORTE": 2, "SUR": 3}
    filas = []

    tot_mes_venta = {m: 0.0 for m in meses_nums}
    tot_mes_meta = {m: 0.0 for m in meses_nums}
    tot_mes_costo = {m: 0.0 for m in meses_nums}
    tot_esp_vivo_global = 0.0
    tot_2025_corte_global = 0.0
    tot_2026_ytd_global = 0.0

    for c_k in sorted(cods_mostrador):
        info_base = meta_cfg_extra_info.get(c_k) or ASESORES_REPUESTOS.get(c_k) or meta_cfg_any_year.get(c_k) or {}
        nombre_ase = str(info_base.get("nombre") or f"Asesor {c_k}").strip()
        sede_ase = str(info_base.get("zona") or "Ate").strip()
        ubi_ase = str(info_base.get("ubi") or "CENTRO").strip().upper()
        est_ase = str(info_base.get("estado") or "ACTIVO").strip().upper()

        if ubi_f and ubi_ase != ubi_f:
            continue
        if zona_f and sede_ase.upper() != zona_f:
            continue
        if est_f and est_ase != est_f:
            continue
        if ase_f and ase_f not in nombre_ase.upper() and ase_f != c_k.upper():
            continue

        venta_ytd = sum(ventas_anio_map.get((anio_req, c_k, m), 0.0) for m in meses_nums)
        costo_ytd = sum(costos_anio_map.get((anio_req, c_k, m), 0.0) for m in meses_nums)
        meta_ytd = sum(metas_mes_map.get((c_k, m), 0.0) for m in meses_nums)

        v25_full_ase = sum(ventas_anio_map.get((2025, c_k, m), 0.0) for m in meses_nums)
        v25_corte_ase = (
            sum(ventas_anio_map.get((2025, c_k, m), 0.0) for m in meses_nums if m < mes_vivo_26)
            + ventas_25_corte_vivo.get(c_k, 0.0)
        )
        v26_ytd_ase = sum(ventas_anio_map.get((2026, c_k, m), 0.0) for m in meses_nums)

        if inc_ambos == 1:
            if abs(v25_full_ase) < 0.01 and abs(v26_ytd_ase) < 0.01 and meta_ytd <= 0:
                continue
        else:
            if abs(venta_ytd) < 0.01 and meta_ytd <= 0:
                continue

        meses_arr = []
        meses_con_meta = 0
        meses_cumplidos = 0
        meses_con_venta = 0
        venta_vivo_ase = 0.0
        meta_vivo_ase = 0.0
        esp_vivo_ase = float(meta_esp_vivo_map.get(c_k, 0.0))
        if not es_anio_cerrado and mes_en_vivo > 0 and esp_vivo_ase <= 0 and metas_mes_map.get((c_k, mes_en_vivo), 0.0) > 0 and ritmo_esperado_pct > 0:
            esp_vivo_ase = metas_mes_map[(c_k, mes_en_vivo)] * (ritmo_esperado_pct / 100.0)

        for m in meses_nums:
            v_m = float(ventas_anio_map.get((anio_req, c_k, m), 0.0))
            c_m = float(costos_anio_map.get((anio_req, c_k, m), 0.0))
            mt_m = float(metas_mes_map.get((c_k, m), 0.0))
            mg_m = round(((v_m - c_m) / v_m) * 100.0, 1) if v_m > 0 else 0.0
            es_vivo_m = (not es_anio_cerrado and m == mes_en_vivo)

            v25_m_full = float(ventas_anio_map.get((2025, c_k, m), 0.0))
            v25_m_comp = float(ventas_25_corte_vivo.get(c_k, 0.0)) if m == mes_vivo_26 else (0.0 if m > mes_vivo_26 else v25_m_full)
            v26_m = float(ventas_anio_map.get((2026, c_k, m), 0.0))
            yoy_m_pct = _pct_var(v26_m, v25_m_comp)

            if v_m > 0.01:
                meses_con_venta += 1

            cumpl_m = round((v_m / mt_m) * 100.0, 1) if mt_m > 0 else None

            if es_vivo_m:
                venta_vivo_ase = v_m
                meta_vivo_ase = mt_m
                if mt_m > 0 and esp_vivo_ase > 0:
                    ratio_esp = (v_m / esp_vivo_ase) * 100.0
                    sem_m = "verde" if ratio_esp >= 100.0 else ("ambar" if ratio_esp >= 85.0 else "rojo")
                elif v_m > 0 and not tiene_metas_anio:
                    sem_m = "verde" if mg_m >= 38.0 else ("ambar" if mg_m >= 30.0 else "rojo")
                else:
                    sem_m = "gris"
            else:
                if mt_m > 0:
                    meses_con_meta += 1
                    if v_m >= mt_m - 0.01:
                        meses_cumplidos += 1
                    sem_m = "verde" if cumpl_m >= 100.0 else ("ambar" if cumpl_m >= 85.0 else "rojo")
                elif v_m > 0 and not tiene_metas_anio:
                    sem_m = "verde" if mg_m >= 38.0 else ("ambar" if mg_m >= 30.0 else "rojo")
                else:
                    sem_m = "gris"

            tot_mes_venta[m] += v_m
            tot_mes_costo[m] += c_m
            tot_mes_meta[m] += mt_m

            meses_arr.append({
                "mes": m,
                "periodo_key": f"{anio_req}_{m:02d}",
                "venta_usd": round(v_m, 2),
                "costo_usd": round(c_m, 2),
                "margen_pct": mg_m,
                "meta_usd": round(mt_m, 2),
                "cumpl_pct": cumpl_m,
                "es_vivo": es_vivo_m,
                "semaforo": sem_m,
                "venta_2025_usd": round(v25_m_full, 2),
                "venta_2025_comp_usd": round(v25_m_comp, 2),
                "venta_2026_usd": round(v26_m, 2),
                "var_yoy_pct": yoy_m_pct,
            })

        tot_esp_vivo_global += esp_vivo_ase
        tot_2025_corte_global += v25_corte_ase
        tot_2026_ytd_global += v26_ytd_ase

        cumpl_ytd_ase = round((venta_ytd / meta_ytd) * 100.0, 1) if meta_ytd > 0 else None
        mg_ytd_ase = round(((venta_ytd - costo_ytd) / venta_ytd) * 100.0, 1) if venta_ytd > 0 else 0.0
        prom_mes_ase = round(venta_ytd / max(1, meses_con_venta), 2) if venta_ytd > 0 else 0.0
        falta_vivo_ase = max(0.0, meta_vivo_ase - venta_vivo_ase) if (not es_anio_cerrado and meta_vivo_ase > 0) else 0.0
        brecha_vivo_ase = (venta_vivo_ase - esp_vivo_ase) if (not es_anio_cerrado and meta_vivo_ase > 0) else 0.0

        filas.append({
            "cod_asesor": c_k,
            "asesor": nombre_ase,
            "sede": sede_ase,
            "ubi": ubi_ase,
            "estado": est_ase,
            "venta_ytd_usd": round(venta_ytd, 2),
            "costo_ytd_usd": round(costo_ytd, 2),
            "margen_ytd_pct": mg_ytd_ase,
            "meta_ytd_usd": round(meta_ytd, 2),
            "cumpl_ytd_pct": cumpl_ytd_ase,
            "meses_cumplidos": meses_cumplidos,
            "meses_con_meta": meses_con_meta,
            "meses_con_venta": meses_con_venta,
            "prom_mensual_usd": prom_mes_ase,
            "meta_esp_vivo_usd": round(esp_vivo_ase, 2),
            "falta_cerrar_vivo_usd": round(falta_vivo_ase, 2),
            "brecha_ritmo_vivo_usd": round(brecha_vivo_ase, 2),
            "venta_2025_total_usd": round(v25_full_ase, 2),
            "venta_2025_corte_usd": round(v25_corte_ase, 2),
            "venta_2026_ytd_usd": round(v26_ytd_ase, 2),
            "delta_yoy_usd": round(v26_ytd_ase - v25_corte_ase, 2),
            "var_yoy_pct": _pct_var(v26_ytd_ase, v25_corte_ase),
            "meses": meses_arr,
        })

    if es_anio_cerrado and inc_ambos == 0:
        filas.sort(key=lambda r: (orden_ubi.get(r["ubi"], 9), -r["venta_ytd_usd"], r["asesor"]))
    else:
        filas.sort(key=lambda r: (orden_ubi.get(r["ubi"], 9), 0 if r["estado"] == "ACTIVO" else 1, -max(r["venta_ytd_usd"], r["venta_2026_ytd_usd"]), r["asesor"]))

    tot_venta_ytd = round(sum(tot_mes_venta.values()), 2)
    tot_costo_ytd = round(sum(tot_mes_costo.values()), 2)
    tot_meta_ytd = round(sum(tot_mes_meta.values()), 2)
    mg_global_ytd = round(((tot_venta_ytd - tot_costo_ytd) / tot_venta_ytd) * 100.0, 1) if tot_venta_ytd > 0 else 0.0

    mejor_m_num = max(meses_nums, key=lambda m: tot_mes_venta[m]) if tot_venta_ytd > 0 else 1
    mejor_mes_lbl = f"{meses_labels[mejor_m_num - 1]} {anio_req}"
    mejor_mes_usd = round(tot_mes_venta[mejor_m_num], 2)

    resp_out = {
        "ok": True,
        "anio": anio_req,
        "es_anio_cerrado": es_anio_cerrado,
        "tiene_metas_anio": tiene_metas_anio,
        "mes_en_vivo": mes_en_vivo,
        "mes_vivo_2026": mes_vivo_26,
        "dia_corte_2026": dia_corte_26,
        "fecha_corte_vivo": max_fecha_vivo,
        "fecha_corte_2026": max_fecha_vivo_26,
        "ritmo_esperado_pct": ritmo_esperado_pct,
        "meses_labels": meses_labels,
        "reglas_excluidas": {"clientes": reglas_excluidas_cli, "productos": reglas_excluidas_prod},
        "kpis": {
            "venta_ytd_usd": tot_venta_ytd,
            "costo_ytd_usd": tot_costo_ytd,
            "margen_ytd_pct": mg_global_ytd,
            "meta_ytd_usd": tot_meta_ytd,
            "cumpl_ytd_pct": round((tot_venta_ytd / tot_meta_ytd) * 100.0, 1) if tot_meta_ytd > 0 else None,
            "mejor_mes_label": mejor_mes_lbl,
            "mejor_mes_usd": mejor_mes_usd,
            "dic_cerrado_usd": round(tot_mes_venta[12], 2),
            "dic_cerrado_mg_pct": round(((tot_mes_venta[12] - tot_mes_costo[12]) / tot_mes_venta[12]) * 100.0, 1) if tot_mes_venta[12] > 0 else 0.0,
            "venta_2025_corte_usd": round(tot_2025_corte_global, 2),
            "venta_2026_ytd_usd": round(tot_2026_ytd_global, 2),
            "delta_yoy_usd": round(tot_2026_ytd_global - tot_2025_corte_global, 2),
            "var_yoy_pct": _pct_var(tot_2026_ytd_global, tot_2025_corte_global),
        },
        "filas": filas,
    }
    return set_resp_cache(cache_key, resp_out)
# === [MODULO_MATRIZ_ANUAL_2026_END] ===

# === [MODULO_HISTORICO_YOY_START] ===
from app_embudo.domains.historico_yoy.router import router as _historico_yoy_router
router.include_router(_historico_yoy_router)
# === [MODULO_HISTORICO_YOY_END] ===
