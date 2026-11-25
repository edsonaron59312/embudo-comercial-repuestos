import os
import re
from collections import OrderedDict
import subprocess
import sys
from datetime import datetime
import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app_embudo.config import ASESORES_REPUESTOS, DB_CACHE, DB_CONFIG, DIAS_VIGENCIA_COT, META_XLSX, SYNC_SCRIPT
from app_embudo.core.business_rules import (
    aplicar_exclusion_clientes,
    aplicar_exclusion_productos,
    obtener_reglas_activas,
)
from app_embudo.core.data_loader import (
    SYNC_LOCK,
    cargar_periodo_en_memoria,
    etiqueta_cotizador,
    limpiar_cache_ram,
    nombre_cotizador_corto,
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
from app_embudo.services.promociones_service import construir_reporte_promociones
from app_embudo.core.metas_loader import calcular_metas_scope

router = APIRouter(prefix="/api", tags=["dashboard"])

RESP_CACHE = OrderedDict()
RESP_CACHE_MAX = 48


def _version_dbs():
    m1 = os.path.getmtime(DB_CACHE) if os.path.exists(DB_CACHE) else 0
    m2 = os.path.getmtime(DB_CONFIG) if os.path.exists(DB_CONFIG) else 0
    m3 = os.path.getmtime(META_XLSX) if os.path.exists(META_XLSX) else 0
    return (m1, m2, m3)


def _get_resp_cache(key):
    val = RESP_CACHE.get(key)
    if val is not None:
        RESP_CACHE.move_to_end(key)
    return val


def _set_resp_cache(key, val):
    RESP_CACHE[key] = val
    RESP_CACHE.move_to_end(key)
    while len(RESP_CACHE) > RESP_CACHE_MAX:
        RESP_CACHE.popitem(last=False)


def _filtrar_fecha(df, fecha_val):
    if not fecha_val or df.empty:
        return df
    val = str(fecha_val).strip()
    if ".." in val and "Dia" in df.columns:
        partes = [x.strip() for x in val.split("..", 1)]
        if len(partes) == 2 and partes[0] and partes[1]:
            d_ini, d_fin = sorted(partes)
            return df[(df["Dia"] >= d_ini) & (df["Dia"] <= d_fin)]
    if len(val) == 7 and "Mes" in df.columns:
        return df[df["Mes"] == val]
    if "Dia" in df.columns:
        return df[df["Dia"] == val]
    return df

@router.get("/historico")
def api_historico(
    ubi: str = "", zona: str = "", estado_asesor: str = "",
    linea: str = "", asesor: str = "", usuario: str = "", reglas: int = 1,
):
    return construir_serie_historica(
        ubi.strip(), zona.strip(), estado_ase_f=estado_asesor.strip(),
        linea_f=linea.strip(), asesor_f=asesor.strip(), usuario_f=usuario.strip().upper(),
        aplicar_reglas=(reglas == 1),
    )


@router.get("/promociones")
def api_promociones(
    periodo: str = "", dia: str = "", ubi: str = "", zona: str = "",
    estado_asesor: str = "", linea: str = "", asesor: str = "", usuario: str = "",
):
    pack = cargar_periodo_en_memoria(periodo.strip())
    if pack is None:
        raise HTTPException(status_code=404, detail="No hay tablas sincronizadas")
    reglas_cfg = obtener_reglas_activas()

    df_c = aplicar_filtros_estructurales(pack["df_cot"], ubi.strip(), zona.strip(), estado_asesor.strip(), linea.strip(), asesor.strip(), usuario.strip().upper(), "Asesor_Cotizo")
    df_p = aplicar_filtros_estructurales(pack["df_ped"], ubi.strip(), zona.strip(), estado_asesor.strip(), linea.strip(), asesor.strip(), usuario.strip().upper(), "Asesor")
    df_c = _filtrar_fecha(df_c, dia.strip())
    df_p = _filtrar_fecha(df_p, dia.strip())
    df_c, _ = aplicar_exclusion_clientes(df_c, reglas_cfg["clientes"])
    df_p, _ = aplicar_exclusion_clientes(df_p, reglas_cfg["clientes"])

    return construir_reporte_promociones(df_c, df_p, reglas_cfg["productos"])


def _enriquecer_resumen_con_velocimetro_oficial(
    resumen_list,
    periodo_lbl,
    es_multimes,
    dia_f,
    linea_f,
    usuario_f,
    ubi_f="",
    zona_f="",
    estado_ase_f="",
    asesor_f="",
    aplicar_reglas=True,
):
    if es_multimes or linea_f or usuario_f:
        return resumen_list
    per_norm = str(periodo_lbl or "").strip().replace("-", "_")
    if not re.match(r"^\d{4}_\d{2}$", per_norm):
        return resumen_list
    anno_v, mes_v = [int(x) for x in per_norm.split("_")]

    f_ini, f_fin = None, None
    dia_clean = str(dia_f or "").strip()
    if ".." in dia_clean:
        partes = [p.strip() for p in dia_clean.split("..", 1)]
        if len(partes) == 2 and re.match(r"^\d{4}-\d{2}-\d{2}$", partes[0]) and re.match(r"^\d{4}-\d{2}-\d{2}$", partes[1]):
            f_ini, f_fin = partes[0], partes[1]
    elif re.match(r"^\d{4}-\d{2}-\d{2}$", dia_clean):
        f_ini, f_fin = dia_clean, dia_clean

    mapa_mes = {}
    mapa_rango = None
    try:
        import sqlite3
        with sqlite3.connect(DB_CACHE) as c_vel:
            c_vel.row_factory = sqlite3.Row
            rows_mes = c_vel.execute(
                """SELECT id_vendedor, venta_bruta_usd, notas_credito_usd, venta_neta_usd,
                          costo_usd, margen_pct, cuota_usd, actualizado_en
                   FROM velocimetro_oficial
                   WHERE anno = ? AND mes = ?""",
                (anno_v, mes_v),
            ).fetchall()
            for r in rows_mes:
                k = str(r["id_vendedor"]).strip()
                mapa_mes[k.zfill(3) if k.isdigit() else k] = dict(r)

            existe_det = c_vel.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='velocimetro_oficial_detalle'"
            ).fetchone()

            if existe_det:
                df_det = pd.read_sql_query(
                    """SELECT fecha, id_vendedor, cliente_nombre, cliente_ruc,
                              codigo_repuesto, descripcion_repuesto,
                              venta_bruta_usd, notas_credito_usd, venta_neta_usd,
                              costo_usd, actualizado_en
                       FROM velocimetro_oficial_detalle
                       WHERE anno = ? AND mes = ?""",
                    c_vel,
                    params=(anno_v, mes_v),
                )
                if not df_det.empty:
                    if aplicar_reglas:
                        reglas_dyn = obtener_reglas_activas()
                        df_det["Cliente_Nombre"] = df_det["cliente_nombre"].fillna("").astype(str)
                        df_det["Cliente_RUC"] = df_det["cliente_ruc"].fillna("").astype(str)
                        df_det["Cod_Asesor_Norm"] = df_det["id_vendedor"].map(
                            lambda x: str(x).strip().zfill(3) if str(x).strip().isdigit() else str(x).strip()
                        )
                        df_det["Mes"] = f"{anno_v}-{mes_v:02d}"
                        df_det["Codigo_Repuesto"] = df_det["codigo_repuesto"].fillna("").astype(str)
                        df_det["Descripcion_Repuesto"] = df_det["descripcion_repuesto"].fillna("").astype(str)
                        df_det, _ = aplicar_exclusion_clientes(df_det, reglas_dyn.get("clientes", []))
                        df_det, _ = aplicar_exclusion_productos(df_det, reglas_dyn.get("productos", []))

                    def _agrupar_por_vend(df_sub):
                        out = {}
                        if df_sub.empty:
                            return out
                        g = df_sub.groupby("id_vendedor", as_index=False).agg(
                            venta_bruta_usd=("venta_bruta_usd", "sum"),
                            notas_credito_usd=("notas_credito_usd", "sum"),
                            venta_neta_usd=("venta_neta_usd", "sum"),
                            costo_usd=("costo_usd", "sum"),
                            actualizado_en=("actualizado_en", "max"),
                        )
                        for row in g.to_dict(orient="records"):
                            k = str(row["id_vendedor"]).strip()
                            kk = k.zfill(3) if k.isdigit() else k
                            vn = round(float(row["venta_neta_usd"] or 0.0), 2)
                            co = round(float(row["costo_usd"] or 0.0), 2)
                            cuota_m = float(mapa_mes.get(kk, {}).get("cuota_usd") or 0.0)
                            out[kk] = {
                                "id_vendedor": k,
                                "venta_bruta_usd": round(float(row["venta_bruta_usd"] or 0.0), 2),
                                "notas_credito_usd": round(float(row["notas_credito_usd"] or 0.0), 2),
                                "venta_neta_usd": vn,
                                "costo_usd": co,
                                "margen_pct": round(((vn - co) / vn) * 100.0, 2) if vn != 0 else 0.0,
                                "cuota_usd": cuota_m,
                                "actualizado_en": row.get("actualizado_en") or "",
                            }
                        return out

                    # Preservar cuotas de asesores que quedaron en 0 tras exclusiones
                    cuotas_prev = {k: v.get("cuota_usd", 0.0) for k, v in mapa_mes.items()}
                    mapa_mes = _agrupar_por_vend(df_det)
                    for k, cq in cuotas_prev.items():
                        if k not in mapa_mes and cq > 0:
                            mapa_mes[k] = {
                                "id_vendedor": k,
                                "venta_bruta_usd": 0.0,
                                "notas_credito_usd": 0.0,
                                "venta_neta_usd": 0.0,
                                "costo_usd": 0.0,
                                "margen_pct": 0.0,
                                "cuota_usd": cq,
                                "actualizado_en": "",
                            }
                    if f_ini and f_fin:
                        df_r = df_det[(df_det["fecha"] >= f_ini) & (df_det["fecha"] <= f_fin)]
                        mapa_rango = _agrupar_por_vend(df_r)
            elif f_ini and f_fin:
                existe_d = c_vel.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='velocimetro_oficial_diario'"
                ).fetchone()
                if existe_d:
                    rows_rango = c_vel.execute(
                        """SELECT id_vendedor,
                                  SUM(venta_bruta_usd) AS venta_bruta_usd,
                                  SUM(notas_credito_usd) AS notas_credito_usd,
                                  SUM(venta_neta_usd) AS venta_neta_usd,
                                  SUM(costo_usd) AS costo_usd,
                                  MAX(actualizado_en) AS actualizado_en
                           FROM velocimetro_oficial_diario
                           WHERE anno = ? AND mes = ? AND fecha >= ? AND fecha <= ?
                           GROUP BY id_vendedor""",
                        (anno_v, mes_v, f_ini, f_fin),
                    ).fetchall()
                    mapa_rango = {}
                    for r in rows_rango:
                        k = str(r["id_vendedor"]).strip()
                        d = dict(r)
                        vn = float(d.get("venta_neta_usd") or 0.0)
                        co = float(d.get("costo_usd") or 0.0)
                        d["margen_pct"] = round(((vn - co) / vn) * 100.0, 2) if vn != 0 else 0.0
                        mapa_rango[k.zfill(3) if k.isdigit() else k] = d
    except Exception:
        return resumen_list

    if not mapa_mes and not mapa_rango:
        return resumen_list

    # Factor de prorrateo de respaldo para asesores con cuota mensual pero sin fila en META DIARIA.xlsx
    factor_rango = 0.0
    if f_ini and f_fin:
        sum_esp = 0.0
        sum_mes = 0.0
        for rec in resumen_list:
            cod = str(rec.get("Cod_Asesor_Norm") or "").strip()
            cod_k = cod.zfill(3) if cod.isdigit() else cod
            vm_i = mapa_mes.get(cod_k)
            c_mes = float(vm_i.get("cuota_usd") or 0.0) if vm_i else 0.0
            m_esp = float(rec.get("Meta_Esperada_USD") or 0.0)
            if c_mes > 0 and m_esp > 0:
                sum_esp += m_esp
                sum_mes += c_mes
        if sum_mes > 0:
            factor_rango = sum_esp / sum_mes

    for rec in resumen_list:
        cod = str(rec.get("Cod_Asesor_Norm") or "").strip()
        cod_k = cod.zfill(3) if cod.isdigit() else cod
        vm = mapa_mes.get(cod_k)
        if mapa_rango is not None:
            vr = mapa_rango.get(cod_k)
            if vr or vm:
                cuota_mes_v = float(vm.get("cuota_usd") or 0.0) if vm else 0.0
                meta_esp_v = float(rec.get("Meta_Esperada_USD") or 0.0)
                meta_mes_v = float(rec.get("Meta_Mes_USD") or 0.0)
                if meta_esp_v > 0:
                    cuota_din = round(meta_esp_v, 2)
                elif meta_mes_v > 0:
                    cuota_din = round(meta_mes_v, 2)
                elif cuota_mes_v > 0 and factor_rango > 0:
                    cuota_din = round(cuota_mes_v * factor_rango, 2)
                else:
                    cuota_din = 0.0

                rec["Oficial_Activo"] = True
                rec["Oficial_Venta_Bruta_USD"] = round(float(vr.get("venta_bruta_usd") or 0.0), 2) if vr else 0.0
                rec["Oficial_NC_USD"] = round(float(vr.get("notas_credito_usd") or 0.0), 2) if vr else 0.0
                rec["Oficial_Venta_Neta_USD"] = round(float(vr.get("venta_neta_usd") or 0.0), 2) if vr else 0.0
                rec["Oficial_Costo_USD"] = round(float(vr.get("costo_usd") or 0.0), 2) if vr else 0.0
                rec["Oficial_Cuota_USD"] = cuota_din
                rec["Oficial_Margen_Pct"] = round(float(vr.get("margen_pct") or 0.0), 2) if vr else 0.0
                rec["Oficial_Actualizado_En"] = (vr.get("actualizado_en") if vr else (vm.get("actualizado_en") if vm else "")) or ""
        elif vm:
            rec["Oficial_Activo"] = True
            rec["Oficial_Venta_Bruta_USD"] = round(float(vm.get("venta_bruta_usd") or 0.0), 2)
            rec["Oficial_NC_USD"] = round(float(vm.get("notas_credito_usd") or 0.0), 2)
            rec["Oficial_Venta_Neta_USD"] = round(float(vm.get("venta_neta_usd") or 0.0), 2)
            rec["Oficial_Costo_USD"] = round(float(vm.get("costo_usd") or 0.0), 2)
            rec["Oficial_Cuota_USD"] = round(float(vm.get("cuota_usd") or 0.0), 2)
            rec["Oficial_Margen_Pct"] = round(float(vm.get("margen_pct") or 0.0), 2)
            rec["Oficial_Actualizado_En"] = vm.get("actualizado_en") or ""

    # Inyectar asesores inactivos de ASESORES_REPUESTOS que tengan NC o movimiento oficial en el rango
    cods_presentes = set()
    for rec in resumen_list:
        c = str(rec.get("Cod_Asesor_Norm") or "").strip()
        cods_presentes.add(c.zfill(3) if c.isdigit() else c)

    mapa_fuente = mapa_rango if mapa_rango is not None else mapa_mes
    for cod_m, info in ASESORES_REPUESTOS.items():
        est_m = str(info.get("estado") or "").strip().upper()
        if est_m == "ACTIVO":
            continue
        cod_k = str(cod_m).strip()
        cod_k = cod_k.zfill(3) if cod_k.isdigit() else cod_k
        if cod_k in cods_presentes:
            continue
        if ubi_f and info.get("ubi") != ubi_f:
            continue
        if zona_f and info.get("zona") != zona_f:
            continue
        if estado_ase_f and est_m != estado_ase_f.upper():
            continue
        if asesor_f and info.get("nombre") != asesor_f:
            continue

        v_inact = mapa_fuente.get(cod_k)
        if not v_inact:
            continue
        vn = round(float(v_inact.get("venta_neta_usd") or 0.0), 2)
        vb = round(float(v_inact.get("venta_bruta_usd") or 0.0), 2)
        nc = round(float(v_inact.get("notas_credito_usd") or 0.0), 2)
        co = round(float(v_inact.get("costo_usd") or 0.0), 2)
        if vn == 0.0 and vb == 0.0 and nc == 0.0:
            continue

        resumen_list.append({
            "Cod_Asesor_Norm": cod_k,
            "Asesor": info.get("nombre") or cod_k,
            "Zona": info.get("zona") or "",
            "Ubi": info.get("ubi") or "",
            "Estado_Asesor": est_m or "INACTIVO",
            "Cotizaciones": 0,
            "Pedidos": 0,
            "Ped_Pendientes": 0,
            "Monto_Cotizado_USD": 0.0,
            "Monto_Cot_Fact_USD": 0.0,
            "Monto_Pedido_USD": 0.0,
            "Neto_Post_NC_USD": vn,
            "Costo_Total_USD": co,
            "Margen_USD": round(vn - co, 2),
            "Margen_Pct": round(float(v_inact.get("margen_pct") or 0.0), 2),
            "Meta_Mes_USD": 0.0,
            "Meta_Esperada_USD": 0.0,
            "Meta_Mg_Pct": 0.0,
            "Avance_Meta_Pct": 0.0,
            "Dif_Meta_USD": vn,
            "Dif_Esperada_USD": vn,
            "Conv_Cot_USD_Pct": 0.0,
            "Spark_7d": [],
            "Oficial_Activo": True,
            "Oficial_Venta_Bruta_USD": vb,
            "Oficial_NC_USD": nc,
            "Oficial_Venta_Neta_USD": vn,
            "Oficial_Costo_USD": co,
            "Oficial_Cuota_USD": 0.0,
            "Oficial_Margen_Pct": round(float(v_inact.get("margen_pct") or 0.0), 2),
            "Oficial_Actualizado_En": v_inact.get("actualizado_en") or "",
        })
    return resumen_list


@router.get("/dashboard")
def api_dashboard(
    periodo: str = "", dia: str = "", ubi: str = "", zona: str = "",
    estado_asesor: str = "", linea: str = "", asesor: str = "", usuario: str = "", reglas: int = 1,
):
    cache_key = ("dash", _version_dbs(), periodo.strip(), dia.strip(), ubi.strip(), zona.strip(), estado_asesor.strip(), linea.strip(), asesor.strip(), usuario.strip().upper(), reglas)
    cached_res = _get_resp_cache(cache_key)
    if cached_res is not None:
        return cached_res
    pack = cargar_periodo_en_memoria(periodo.strip())
    if pack is None:
        raise HTTPException(status_code=404, detail="No hay tablas sincronizadas en cache_embudo_spring.db")

    dia_f, ubi_f, zona_f = dia.strip(), ubi.strip(), zona.strip()
    estado_ase_f, linea_f, asesor_f, usuario_f = estado_asesor.strip(), linea.strip(), asesor.strip(), usuario.strip().upper()
    usar_reglas = (reglas == 1)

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

    df_cot_scope = aplicar_filtros_estructurales(df_cot_base, ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor_Cotizo")
    df_ped_scope = aplicar_filtros_estructurales(df_ped_base, ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor")
    df_fac_scope = aplicar_filtros_estructurales(df_fac_base, ubi_f, zona_f, estado_ase_f, linea_f, asesor_f, usuario_f, "Asesor_Fac")

    df_cot = _filtrar_fecha(df_cot_scope, dia_f)
    df_ped = _filtrar_fecha(df_ped_scope, dia_f)
    df_fac = _filtrar_fecha(df_fac_scope, dia_f)

    if not df_nc_base.empty:
        m_n = pd.Series(True, index=df_nc_base.index)
        if dia_f:
            m_n &= (df_nc_base["Mes"] == dia_f) if len(dia_f) == 7 else (df_nc_base["Dia"] == dia_f)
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
    elif dia_f and not act_p_scope.empty and "Fecha_Factura" in act_p_scope.columns:
        mask_ff = act_p_scope["Fecha_Factura"].astype(str).str.startswith(dia_f)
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
            res_ase[c_num] = res_ase[c_num].fillna(0).astype(int)
        for c_flt in ["Monto_Cotizado_USD", "Monto_Cot_Fact_USD", "Monto_Pedido_USD", "Neto_Post_NC_USD", "Costo_Total_USD"]:
            res_ase[c_flt] = res_ase[c_flt].fillna(0.0).round(2)
        res_ase["Margen_USD"] = (res_ase["Neto_Post_NC_USD"] - res_ase["Costo_Total_USD"]).round(2)
        res_ase["Margen_Pct"] = np.where(
            res_ase["Neto_Post_NC_USD"] > 0,
            (res_ase["Margen_USD"] / res_ase["Neto_Post_NC_USD"] * 100).round(2),
            0.0,
        )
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
            if os.path.exists("config_negocio.db") and _per_m:
                _cm = _sq_m.connect("config_negocio.db")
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

    metas_info = calcular_metas_scope(pack["periodo"], dia_f, cods_scope, fecha_corte_datos=fecha_corte_datos)
    metas_ase_map = metas_info["por_asesor"]
    if not res_ase.empty:
        _prev_mm = res_ase["Meta_Mes_USD"].fillna(0.0) if "Meta_Mes_USD" in res_ase.columns else pd.Series(0.0, index=res_ase.index)
        _prev_me = res_ase["Meta_Esperada_USD"].fillna(0.0) if "Meta_Esperada_USD" in res_ase.columns else pd.Series(0.0, index=res_ase.index)
        _en_excel = res_ase["Cod_Asesor_Norm"].isin(metas_ase_map)
        res_ase["Meta_Mes_USD"] = np.where(
            _en_excel,
            res_ase["Cod_Asesor_Norm"].map(lambda c: metas_ase_map.get(c, {}).get("meta_mes", 0.0)),
            _prev_mm,
        ).round(2)
        res_ase["Meta_Esperada_USD"] = np.where(
            _en_excel,
            res_ase["Cod_Asesor_Norm"].map(lambda c: metas_ase_map.get(c, {}).get("meta_esperada", 0.0)),
            _prev_me,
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

    # Documentos (top 500)
    docs_cot, total_docs_cot = [], 0
    if not df_cot.empty:
        total_docs_cot = int(df_cot["Nro_Cotizacion"].nunique())
        g_dc = df_cot.groupby("Nro_Cotizacion", as_index=False, sort=False).agg(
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
        sub_c = df_cot[df_cot["Nro_Cotizacion"].isin(set(g_dc["Nro_Cotizacion"]))]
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

    resp = {
        "periodo": pack["periodo"], "es_multimes": es_multimes, "periodos_mes": pack["periodos_mes"],
        "opciones_periodo": pack["opciones_periodo"], "ultima_sync": pack["ultima_sync"],
        "tiene_stock": pack["tiene_stock"], "tiene_facturas_tbl": pack["tiene_facturas_tbl"],
        "reglas_aplicadas": usar_reglas,
        "reglas_resumen": {"filas_cli_excluidas": excl_cli_total, "filas_prod_excluidas": excl_prod_total},
        "filtros": pack["filtros"], "kpis": kpis, "estado_15d": estado_15d, "calendario": cal_map, "metas_tiempo": metas_info["por_tiempo"], "metas_fecha_corte": metas_info["fecha_corte"],
        "matriz_horas_asesor": construir_matriz_horas(act_c, "Cod_Asesor_Norm", "Asesor_Cotizo", "Zona_Asesor", df_ped=act_p),
        "matriz_horas_usuario": construir_matriz_horas(act_c, "Usuario_Creador", "Cotizador_Label", df_ped=act_p),
        "matriz_tiempo_asesor": construir_matriz_tiempo(act_c_scope, "Cod_Asesor_Norm", "Asesor_Cotizo", "Zona_Asesor", modo_mes=es_multimes, df_ped_scope=act_p_scope),
        "matriz_tiempo_usuario": construir_matriz_tiempo(act_c_scope, "Usuario_Creador", "Cotizador_Label", modo_mes=es_multimes, df_ped_scope=act_p_scope),
        "chart_lineas": chart_lineas, "chart_horas": chart_horas,
        "resumen_asesores": _enriquecer_resumen_con_velocimetro_oficial(clean_records(res_ase), pack["periodo"], es_multimes, dia_f, linea_f, usuario_f, ubi_f=ubi_f, zona_f=zona_f, estado_ase_f=estado_ase_f, asesor_f=asesor_f, aplicar_reglas=bool(reglas)), "resumen_usuarios": clean_records(res_usr),
        "total_docs_cot": total_docs_cot, "total_docs_ped": total_docs_ped, "total_docs_fac": total_docs_fac,
        "docs_cot": docs_cot, "docs_ped": docs_ped, "docs_fac": docs_fac,
    }
    _set_resp_cache(cache_key, resp)
    return resp


@router.get("/detalle")
def api_detalle(periodo: str = "", tipo: str = "", nro: str = ""):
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
    return {"tipo": tipo, "nro": nro, "tiene_stock": pack["tiene_stock"], "resumen": resumen_doc, "items": clean_records(df_out)}


class SyncReq(BaseModel):
    periodo: str = ""


@router.post("/sync")
def api_sync(payload: SyncReq):
    if not SYNC_LOCK.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Ya hay una sincronizacion en curso.")
    try:
        periodo = payload.periodo.strip().replace('-', '_')
        cmd = [sys.executable, SYNC_SCRIPT]
        if re.match(r"^\d{4}_\d{2}$", periodo):
            cmd.extend(["--mes", periodo.replace("_", "-")])
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if proc.returncode == 0:
            limpiar_cache_ram()
        return {
            "ok": proc.returncode == 0,
            "stdout": proc.stdout[-1500:],
            "stderr": proc.stderr[-1500:],
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
    finally:
        SYNC_LOCK.release()

@router.get("/asesor_radiografia")
def get_asesor_radiografia(periodo: str = "", dia: str = "", cod_asesor: str = ""):
    import sqlite3
    per_clean = (periodo or "").strip().replace("-", "_")
    if not per_clean:
        return {"ok": False, "error": "Periodo requerido"}
    cod_norm = str(cod_asesor or "").strip().zfill(3) if str(cod_asesor or "").strip().isdigit() else str(cod_asesor or "").strip()
    tabla = f"pedidos_{per_clean}"

    db_path = "cache_embudo_spring.db"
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

    if df.empty:
        return {"ok": True, "resumen": {}, "top_clientes": [], "pendientes": [], "skus_bajo_mg": [], "serie_diaria": []}

    df["Cod_Norm"] = df["Cod_Asesor"].astype(str).str.extract(r"(\d+)")[0].fillna("").str.zfill(3)
    df = df[df["Cod_Norm"] == cod_norm].copy()

    if "Fecha_Pedido" in df.columns:
        df["Dia"] = df["Fecha_Pedido"].astype(str).str.slice(0, 10)
    elif "Fecha_Factura" in df.columns:
        df["Dia"] = df["Fecha_Factura"].astype(str).str.slice(0, 10)
    else:
        df["Dia"] = ""

    df = _filtrar_fecha(df, dia.strip())

    if df.empty:
        return {"ok": True, "resumen": {"venta_usd": 0, "costo_usd": 0, "margen_usd": 0, "margen_pct": 0, "pedidos": 0, "pendientes": 0}, "top_clientes": [], "pendientes": [], "skus_bajo_mg": [], "serie_diaria": []}

    cant_fac = pd.to_numeric(df.get("Cantidad_Facturada_Real", 0), errors="coerce").fillna(0.0)
    cant_nc = pd.to_numeric(df.get("Cantidad_NC_Real", 0), errors="coerce").fillna(0.0).abs()
    costo_u = pd.to_numeric(df.get("Costo_Ref_Unit_USD", 0), errors="coerce").fillna(0.0)
    df["Venta_Real_USD"] = pd.to_numeric(df.get("Monto_Neto_Post_NC_USD", 0), errors="coerce").fillna(0.0)
    df["Costo_Real_USD"] = (cant_fac - cant_nc).clip(lower=0.0) * costo_u
    df["Margen_Real_USD"] = df["Venta_Real_USD"] - df["Costo_Real_USD"]
    df["Monto_Ped_USD"] = pd.to_numeric(df.get("Monto_Pedido_Neto_USD", 0), errors="coerce").fillna(0.0)

    tot_v = float(df["Venta_Real_USD"].sum())
    tot_c = float(df["Costo_Real_USD"].sum())
    tot_mg = tot_v - tot_c
    mg_pct = round((tot_mg / tot_v * 100), 2) if tot_v > 0 else 0.0
    n_ped = int(df["Nro_Pedido"].nunique()) if "Nro_Pedido" in df.columns else 0

    df_pend = df[df.get("Estatus_Pedido_Embudo", "") == "PENDIENTE_DE_FACTURAR"].copy()
    n_pend = int(df_pend["Nro_Pedido"].nunique()) if not df_pend.empty and "Nro_Pedido" in df_pend.columns else 0

    # Top 5 clientes
    top_cli = []
    if "Cliente_Nombre" in df.columns:
        g_cli = df.groupby("Cliente_Nombre", as_index=False).agg(
            venta_usd=("Venta_Real_USD", "sum"),
            costo_usd=("Costo_Real_USD", "sum"),
            pedidos=("Nro_Pedido", "nunique"),
        )
        g_cli = g_cli[g_cli["venta_usd"] > 0].sort_values("venta_usd", ascending=False).head(5)
        for _, r in g_cli.iterrows():
            v = float(r["venta_usd"])
            c = float(r["costo_usd"])
            top_cli.append({
                "cliente": str(r["Cliente_Nombre"] or "-"),
                "venta_usd": round(v, 2),
                "pedidos": int(r["pedidos"]),
                "margen_pct": round(((v - c) / v * 100), 1) if v > 0 else 0.0,
            })

    # Pedidos pendientes por facturar (top 8 por monto)
    pend_list = []
    if not df_pend.empty and "Nro_Pedido" in df_pend.columns:
        g_p = df_pend.groupby("Nro_Pedido", as_index=False).agg(
            fecha=("Dia", "first"),
            cliente=("Cliente_Nombre", "first"),
            monto_usd=("Monto_Ped_USD", "sum"),
        ).sort_values("monto_usd", ascending=False).head(8)
        for _, r in g_p.iterrows():
            pend_list.append({
                "nro": str(r["Nro_Pedido"]),
                "fecha": str(r["fecha"] or "-"),
                "cliente": str(r["cliente"] or "-"),
                "monto_usd": round(float(r["monto_usd"]), 2),
            })

    # Top 6 SKUs con menor margen (con venta >= $50 para evitar ruido)
    skus_bajo = []
    if "Codigo_Repuesto" in df.columns:
        g_sku = df[df["Venta_Real_USD"] > 0].groupby(["Codigo_Repuesto", "Descripcion_Repuesto"], as_index=False).agg(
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

    # Serie diaria
    serie_diaria = []
    g_d = df[df["Dia"] != ""].groupby("Dia", as_index=False).agg(venta_usd=("Venta_Real_USD", "sum")).sort_values("Dia")
    for _, r in g_d.iterrows():
        serie_diaria.append({"dia": str(r["Dia"]), "venta_usd": round(float(r["venta_usd"]), 2)})

    return {
        "ok": True,
        "resumen": {
            "asesor": str(df["Asesor"].dropna().iloc[0]) if "Asesor" in df.columns and not df["Asesor"].dropna().empty else cod_norm,
            "zona": str(df["Zona_Asesor"].dropna().iloc[0]) if "Zona_Asesor" in df.columns and not df["Zona_Asesor"].dropna().empty else "-",
            "ubi": str(df["Ubi_Asesor"].dropna().iloc[0]) if "Ubi_Asesor" in df.columns and not df["Ubi_Asesor"].dropna().empty else "-",
            "venta_usd": round(tot_v, 2),
            "costo_usd": round(tot_c, 2),
            "margen_usd": round(tot_mg, 2),
            "margen_pct": mg_pct,
            "pedidos": n_ped,
            "pendientes": n_pend,
        },
        "top_clientes": top_cli,
        "pendientes": pend_list,
        "skus_bajo_mg": skus_bajo,
        "serie_diaria": serie_diaria,
    }

@router.post("/exportar_rentabilidad_xlsx")
def exportar_rentabilidad_xlsx(payload: dict):
    import io
    from fastapi.responses import StreamingResponse
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    periodo = str(payload.get("periodo") or "2026-11").strip()
    corte = str(payload.get("corte") or "Mes completo").strip()
    zona_filtro = str(payload.get("zona_filtro") or "TODAS").strip()
    filas = payload.get("filas") or []

    wb = Workbook()
    ws = wb.active
    ws.title = "Rentabilidad"
    ws.views.sheetView[0].showGridLines = True

    # Estilos corporativos
    fill_dark = PatternFill("solid", fgColor="0F172A")
    fill_teal = PatternFill("solid", fgColor="074F69")
    fill_zone = PatternFill("solid", fgColor="E2E8F0")
    fill_sub = PatternFill("solid", fgColor="F1F5F9")
    fill_ofi = PatternFill("solid", fgColor="FEFCE8")

    font_title = Font(name="Calibri", size=13, bold=True, color="0F172A")
    font_sub_title = Font(name="Calibri", size=10, color="475569")
    font_hdr = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    font_zone = Font(name="Calibri", size=10, bold=True, color="0F172A")
    font_row = Font(name="Calibri", size=10, color="1E293B")
    font_bold = Font(name="Calibri", size=10, bold=True, color="0F172A")
    font_tot = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    font_green = Font(name="Calibri", size=10, bold=True, color="047857")
    font_red = Font(name="Calibri", size=10, bold=True, color="BE123C")

    thin = Side(border_style="thin", color="CBD5E1")
    border_cell = Border(left=thin, right=thin, top=thin, bottom=thin)

    # Titulo
    ws["A1"] = f"REPORTE DE RENTABILIDAD Y MARGEN - TRACTOCAMIONES ({periodo})"
    ws["A1"].font = font_title
    ws["A2"] = f"Corte: {corte} | Filtro Zona: {zona_filtro} | Meta Margen Global: 40.00%"
    ws["A2"].font = font_sub_title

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
        cell.alignment = Alignment(horizontal="center" if col_i <= 3 else "right", vertical="center")
        cell.border = border_cell
    ws.row_dimensions[row_idx].height = 24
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
        cell.fill = fill_dark
        cell.border = border_cell
        cell.alignment = Alignment(horizontal="left" if col_i == 2 else "right")
        if col_i in (4, 5, 7, 9, 10) and val is not None:
            cell.number_format = "$#,##0"
        elif col_i in (6, 12) and val is not None:
            cell.number_format = "0.0%"
        elif col_i in (8, 11) and val is not None:
            cell.number_format = "0.00%"
    ws.row_dimensions[row_idx].height = 24

    # Anchos de columna y congelar encabezados
    widths = [8, 34, 14, 14, 14, 11, 14, 16, 14, 14, 12, 13]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A5"

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    fname = f"Rentabilidad_Tractocamiones_{periodo}_{zona_filtro}.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )

# ==============================================================================
# INTELIGENCIA DE CLIENTES: PARETO ABC, RETENCION Y RADIOGRAFIA 360
# ==============================================================================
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

    return df[df["Cli_Norm"] != ""].copy()


def _filtrar_scope_clientes(df, ubi="", asesor=""):
    if df.empty:
        return df
    out = df
    u = (ubi or "").strip().upper()
    if u and u not in ("TODAS", "ALL") and "Ubi_Norm" in out.columns and (out["Ubi_Norm"] != "").any():
        out = out[out["Ubi_Norm"] == u]
    a = (asesor or "").strip().upper()
    if a and "Ase_Norm" in out.columns and (out["Ase_Norm"] != "").any():
        out = out[out["Ase_Norm"].str.upper() == a]
    return out


@router.get("/clientes_analytics")
def get_clientes_analytics(
    periodo: str = "",
    ubi: str = "TODAS",
    asesor: str = "",
    dia: str = "",
    meses_hist: int = 6,
    aplicar_reglas: int = 1,
):
    import sqlite3
    from app_embudo.core.business_rules import obtener_reglas_activas

    db_path = "cache_embudo_spring.db"
    if not os.path.exists(db_path):
        return {"ok": False, "error": "Base de datos no encontrada"}

    per_clean = (periodo or "").strip().replace("-", "_")
    meses_hist = max(3, min(12, int(meses_hist or 6)))
    usar_reglas = bool(int(aplicar_reglas))
    reglas_act = obtener_reglas_activas() if usar_reglas else {"clientes": [], "productos": []}

    conn = sqlite3.connect(db_path)
    try:
        rows_tbl = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'pedidos_%' ORDER BY name ASC"
        ).fetchall()
        tablas_all = [r[0] for r in rows_tbl if re.match(r"^pedidos_\d{4}_\d{2}$", r[0])]
        if not tablas_all:
            return {"ok": False, "error": "No hay tablas de pedidos disponibles"}

        if not per_clean or f"pedidos_{per_clean}" not in tablas_all:
            tabla_act = tablas_all[-1]
            per_clean = tabla_act.replace("pedidos_", "")
        else:
            tabla_act = f"pedidos_{per_clean}"

        idx_act = tablas_all.index(tabla_act)
        tablas_win = tablas_all[max(0, idx_act - meses_hist + 1): idx_act + 1]
        periodos_win = [t.replace("pedidos_", "").replace("_", "-") for t in tablas_win]

        dfs_por_mes = {}
        for t, p_lbl in zip(tablas_win, periodos_win):
            raw = pd.read_sql_query(f"SELECT * FROM {t}", conn)
            prep = _preparar_df_clientes(raw, periodo_lbl=p_lbl, aplicar_reglas=usar_reglas, reglas_activas=reglas_act)
            prep = _filtrar_scope_clientes(prep, ubi=ubi, asesor=asesor)
            if t == tabla_act and dia.strip():
                prep = _filtrar_fecha(prep, dia.strip())
            dfs_por_mes[p_lbl] = prep
    finally:
        conn.close()

    per_act_lbl = per_clean.replace("_", "-")
    df_act = dfs_por_mes.get(per_act_lbl, pd.DataFrame())

    ventas_mes_cli = {}
    ultima_fecha_cli = {}
    ruc_cli = {}
    ase_cli = {}
    zona_cli = {}
    ubi_cli = {}

    vistos_previos = set()
    set_mes_anterior = set()
    evolucion_retencion = []

    for p_lbl in periodos_win:
        d_m = dfs_por_mes.get(p_lbl, pd.DataFrame())
        if d_m.empty:
            evolucion_retencion.append({
                "periodo": p_lbl, "recurrente_usd": 0.0, "nuevo_usd": 0.0, "recuperado_usd": 0.0,
                "clientes_activos": 0, "retencion_pct": 0.0,
            })
            set_mes_anterior = set()
            continue

        g_m = d_m.groupby("Cli_Norm", as_index=False).agg(
            venta_usd=("Venta_Real_USD", "sum"),
            ult_dia=("Dia", "max"),
            ruc=("Ruc_Norm", "first"),
            ase=("Ase_Norm", "first"),
            zona=("Zona_Norm", "first"),
            ubi=("Ubi_Norm", "first"),
        )
        g_m_pos = g_m[g_m["venta_usd"] > 0].copy()
        activos_m = set(g_m_pos["Cli_Norm"].tolist())

        rec_usd = 0.0
        nvo_usd = 0.0
        rcp_usd = 0.0
        for _, r in g_m_pos.iterrows():
            cli = r["Cli_Norm"]
            v = float(r["venta_usd"])
            ventas_mes_cli.setdefault(cli, {})[p_lbl] = v
            if r["ult_dia"] and r["ult_dia"] > ultima_fecha_cli.get(cli, ""):
                ultima_fecha_cli[cli] = str(r["ult_dia"])
            if r["ruc"]:
                ruc_cli[cli] = str(r["ruc"])
            if r["ase"]:
                ase_cli[cli] = str(r["ase"])
            if r["zona"]:
                zona_cli[cli] = str(r["zona"])
            if r["ubi"]:
                ubi_cli[cli] = str(r["ubi"])

            if not vistos_previos:
                rec_usd += v
            elif cli in set_mes_anterior:
                rec_usd += v
            elif cli in vistos_previos:
                rcp_usd += v
            else:
                nvo_usd += v

        ret_pct = round((len(activos_m & set_mes_anterior) / len(set_mes_anterior) * 100), 1) if set_mes_anterior else 0.0
        evolucion_retencion.append({
            "periodo": p_lbl,
            "recurrente_usd": round(rec_usd, 2),
            "nuevo_usd": round(nvo_usd, 2),
            "recuperado_usd": round(rcp_usd, 2),
            "clientes_activos": len(activos_m),
            "retencion_pct": ret_pct,
        })
        vistos_previos.update(activos_m)
        set_mes_anterior = activos_m

    fecha_ref_str = ""
    if not df_act.empty and (df_act["Dia"] != "").any():
        fecha_ref_str = str(df_act["Dia"].max())
    else:
        fecha_ref_str = datetime.now().strftime("%Y-%m-%d")
    try:
        dt_ref = datetime.strptime(fecha_ref_str[:10], "%Y-%m-%d")
    except Exception:
        dt_ref = datetime.now()

    def _calc_recencia(cli_name):
        ult = ultima_fecha_cli.get(cli_name, "")
        if not ult or len(ult) < 10:
            return 999, "-"
        try:
            dt_u = datetime.strptime(ult[:10], "%Y-%m-%d")
            return max(0, (dt_ref - dt_u).days), ult[:10]
        except Exception:
            return 999, ult[:10]

    periodos_previos = periodos_win[:-1]
    prev_3m = periodos_previos[-3:] if periodos_previos else []

    matriz = []
    tot_venta_act = 0.0
    tot_costo_act = 0.0
    tot_pedidos_act = 0
    nuevos_cnt = 0
    recurrentes_cnt = 0

    if not df_act.empty:
        g_act = df_act.groupby("Cli_Norm", as_index=False).agg(
            venta_usd=("Venta_Real_USD", "sum"),
            costo_usd=("Costo_Real_USD", "sum"),
            pedidos=("Nro_Pedido", "nunique") if "Nro_Pedido" in df_act.columns else ("Venta_Real_USD", "count"),
            ult_dia=("Dia", "max"),
            ruc=("Ruc_Norm", "first"),
            ase=("Ase_Norm", "first"),
            zona=("Zona_Norm", "first"),
            ubi=("Ubi_Norm", "first"),
        )
        g_act = g_act[g_act["venta_usd"] > 0].sort_values("venta_usd", ascending=False).reset_index(drop=True)
        tot_venta_act = float(g_act["venta_usd"].sum())
        tot_costo_act = float(g_act["costo_usd"].sum())
        tot_pedidos_act = int(g_act["pedidos"].sum())

        acum_usd = 0.0
        for idx_r, r in g_act.iterrows():
            cli = r["Cli_Norm"]
            v = float(r["venta_usd"])
            c = float(r["costo_usd"])
            mg_usd = v - c
            mg_pct = round((mg_usd / v * 100), 2) if v > 0 else 0.0
            pct_part = (v / tot_venta_act * 100) if tot_venta_act > 0 else 0.0
            prev_acum_pct = (acum_usd / tot_venta_act * 100) if tot_venta_act > 0 else 0.0
            acum_usd += v
            pct_acum = (acum_usd / tot_venta_act * 100) if tot_venta_act > 0 else 0.0

            if prev_acum_pct < 80.0:
                clase = "A"
            elif prev_acum_pct < 95.0:
                clase = "B"
            else:
                clase = "C"

            hist_map = ventas_mes_cli.get(cli, {})
            spark = [round(float(hist_map.get(p, 0.0)), 2) for p in periodos_win]
            prev_vals = [float(hist_map.get(p, 0.0)) for p in prev_3m]
            prom_3m = (sum(prev_vals) / len(prev_vals)) if prev_vals else 0.0
            tuvo_prev = any(float(hist_map.get(p, 0.0)) > 0 for p in periodos_previos)

            if tuvo_prev:
                recurrentes_cnt += 1
            else:
                nuevos_cnt += 1

            var_3m = round(((v - prom_3m) / prom_3m * 100), 1) if prom_3m > 0 else None
            dias_rec, ult_f = _calc_recencia(cli)
            en_riesgo = bool((prom_3m >= 800 and var_3m is not None and var_3m <= -40.0) or (clase in ("A", "B") and dias_rec > 30))

            matriz.append({
                "rank": int(idx_r + 1),
                "clase_abc": clase,
                "cliente": cli,
                "ruc": str(r["ruc"] or ruc_cli.get(cli, "")),
                "asesor": str(r["ase"] or ase_cli.get(cli, "-")),
                "zona": str(r["zona"] or zona_cli.get(cli, "-")),
                "ubi": str(r["ubi"] or ubi_cli.get(cli, "-")),
                "venta_usd": round(v, 2),
                "costo_usd": round(c, 2),
                "margen_usd": round(mg_usd, 2),
                "margen_pct": mg_pct,
                "pedidos": int(r["pedidos"]),
                "pct_part": round(pct_part, 2),
                "pct_acum": round(pct_acum, 2),
                "prom_3m_usd": round(prom_3m, 2),
                "var_vs_3m_pct": var_3m,
                "dias_recencia": dias_rec,
                "ultima_compra": ult_f,
                "es_nuevo": not tuvo_prev,
                "en_riesgo": en_riesgo,
                "inactivo_mes": False,
                "spark_6m": spark,
            })

    activos_set = {m["cliente"] for m in matriz}
    silenciosos = []
    for cli, hist_map in ventas_mes_cli.items():
        if cli in activos_set:
            continue
        prev_vals = [float(hist_map.get(p, 0.0)) for p in prev_3m]
        prom_3m = (sum(prev_vals) / len(prev_vals)) if prev_vals else 0.0
        if prom_3m >= 1000.0:
            dias_rec, ult_f = _calc_recencia(cli)
            silenciosos.append({
                "rank": 0,
                "clase_abc": "R",
                "cliente": cli,
                "ruc": ruc_cli.get(cli, ""),
                "asesor": ase_cli.get(cli, "-"),
                "zona": zona_cli.get(cli, "-"),
                "ubi": ubi_cli.get(cli, "-"),
                "venta_usd": 0.0,
                "costo_usd": 0.0,
                "margen_usd": 0.0,
                "margen_pct": 0.0,
                "pedidos": 0,
                "pct_part": 0.0,
                "pct_acum": 100.0,
                "prom_3m_usd": round(prom_3m, 2),
                "var_vs_3m_pct": -100.0,
                "dias_recencia": dias_rec,
                "ultima_compra": ult_f,
                "es_nuevo": False,
                "en_riesgo": True,
                "inactivo_mes": True,
                "spark_6m": [round(float(hist_map.get(p, 0.0)), 2) for p in periodos_win],
            })
    silenciosos.sort(key=lambda x: x["prom_3m_usd"], reverse=True)

    pareto_a = [m for m in matriz if m["clase_abc"] == "A"]
    n_cli = len(matriz)
    tot_mg_act = tot_venta_act - tot_costo_act
    riesgo_todos = [m for m in matriz if m["en_riesgo"]] + silenciosos
    monto_riesgo = sum(max(0.0, r["prom_3m_usd"] - r["venta_usd"]) for r in riesgo_todos)

    kpis = {
        "periodo": per_act_lbl,
        "clientes_facturados": n_cli,
        "clientes_nuevos": nuevos_cnt,
        "clientes_recurrentes": recurrentes_cnt,
        "pareto_80_cant": len(pareto_a),
        "pareto_80_pct_clientes": round((len(pareto_a) / n_cli * 100), 1) if n_cli > 0 else 0.0,
        "ticket_promedio_usd": round((tot_venta_act / n_cli), 2) if n_cli > 0 else 0.0,
        "pedidos_prom_cliente": round((tot_pedidos_act / n_cli), 1) if n_cli > 0 else 0.0,
        "venta_total_usd": round(tot_venta_act, 2),
        "margen_total_usd": round(tot_mg_act, 2),
        "margen_ponderado_pct": round((tot_mg_act / tot_venta_act * 100), 2) if tot_venta_act > 0 else 0.0,
        "en_riesgo_cant": len(riesgo_todos),
        "en_riesgo_monto_usd": round(monto_riesgo, 2),
        "meta_mg_global_pct": 40.0,
        "promedio_venta_cli_usd": round((tot_venta_act / n_cli), 2) if n_cli > 0 else 0.0,
    }

    return {
        "ok": True,
        "periodos_ventana": periodos_win,
        "kpis": kpis,
        "evolucion_retencion": evolucion_retencion,
        "matriz_clientes": matriz,
        "clientes_silenciosos": silenciosos[:60],
    }


@router.get("/cliente_radiografia")
def get_cliente_radiografia(cliente: str = "", periodo: str = "", meses_hist: int = 12, aplicar_reglas: int = 1):
    import sqlite3
    from app_embudo.core.business_rules import obtener_reglas_activas

    cli_target = (cliente or "").strip().upper()
    if not cli_target:
        return {"ok": False, "error": "Cliente requerido"}

    db_path = "cache_embudo_spring.db"
    if not os.path.exists(db_path):
        return {"ok": False, "error": "Base de datos no encontrada"}

    per_clean = (periodo or "").strip().replace("-", "_")
    meses_hist = max(6, min(12, int(meses_hist or 12)))
    usar_reglas = bool(int(aplicar_reglas))
    reglas_act = obtener_reglas_activas() if usar_reglas else {"clientes": [], "productos": []}

    conn = sqlite3.connect(db_path)
    try:
        rows_tbl = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'pedidos_%' ORDER BY name ASC"
        ).fetchall()
        tablas_all = [r[0] for r in rows_tbl if re.match(r"^pedidos_\d{4}_\d{2}$", r[0])]
        if not tablas_all:
            return {"ok": False, "error": "Sin tablas de pedidos"}

        if not per_clean or f"pedidos_{per_clean}" not in tablas_all:
            tabla_act = tablas_all[-1]
            per_clean = tabla_act.replace("pedidos_", "")
        else:
            tabla_act = f"pedidos_{per_clean}"

        idx_act = tablas_all.index(tabla_act)
        tablas_win = tablas_all[max(0, idx_act - meses_hist + 1): idx_act + 1]

        hist_mensual = []
        df_act_cli = pd.DataFrame()
        df_all_cli = []

        for t in tablas_win:
            p_lbl = t.replace("pedidos_", "").replace("_", "-")
            raw = pd.read_sql_query(f"SELECT * FROM {t}", conn)
            prep = _preparar_df_clientes(raw, periodo_lbl=p_lbl, aplicar_reglas=usar_reglas, reglas_activas=reglas_act)
            sub = prep[prep["Cli_Norm"].str.upper() == cli_target].copy()
            if t == tabla_act:
                df_act_cli = sub
            if not sub.empty:
                df_all_cli.append(sub)
                v = float(sub["Venta_Real_USD"].sum())
                c = float(sub["Costo_Real_USD"].sum())
                n_p = int(sub["Nro_Pedido"].nunique()) if "Nro_Pedido" in sub.columns else len(sub)
                hist_mensual.append({
                    "periodo": p_lbl,
                    "venta_usd": round(v, 2),
                    "margen_pct": round(((v - c) / v * 100), 1) if v > 0 else 0.0,
                    "pedidos": n_p,
                })
            else:
                hist_mensual.append({"periodo": p_lbl, "venta_usd": 0.0, "margen_pct": 0.0, "pedidos": 0})
    finally:
        conn.close()

    df_tot = pd.concat(df_all_cli, ignore_index=True) if df_all_cli else pd.DataFrame()
    if df_tot.empty:
        return {"ok": False, "error": "No se encontro historial de Repuestos para este cliente"}

    v_per = float(df_act_cli["Venta_Real_USD"].sum()) if not df_act_cli.empty else 0.0
    c_per = float(df_act_cli["Costo_Real_USD"].sum()) if not df_act_cli.empty else 0.0
    mg_per = v_per - c_per
    ped_per = int(df_act_cli["Nro_Pedido"].nunique()) if (not df_act_cli.empty and "Nro_Pedido" in df_act_cli.columns) else 0
    v_12m = float(df_tot["Venta_Real_USD"].sum())
    ult_compra = str(df_tot["Dia"].max()) if (df_tot["Dia"] != "").any() else "-"

    base_sku = df_act_cli if (not df_act_cli.empty and v_per > 0) else df_tot
    col_sku = _col_primera_disponible(base_sku, ["Codigo_Repuesto", "Cod_Producto", "Item_Codigo", "Codigo_Producto", "SKU", "Item", "Articulo"])
    col_desc = _col_primera_disponible(base_sku, ["Descripcion_Repuesto", "Descripcion", "Item_Descripcion", "Producto_Nombre", "Nombre_Producto"])
    top_skus = []
    if col_sku:
        base_sku = base_sku.copy()
        base_sku["_sku"] = base_sku[col_sku].fillna("-").astype(str).str.strip()
        base_sku["_desc"] = base_sku[col_desc].fillna("").astype(str).str.strip() if col_desc else ""
        g_sku = base_sku.groupby(["_sku", "_desc"], as_index=False).agg(
            venta_usd=("Venta_Real_USD", "sum"),
            costo_usd=("Costo_Real_USD", "sum"),
            veces=("Nro_Pedido", "nunique") if "Nro_Pedido" in base_sku.columns else ("Venta_Real_USD", "count"),
        )
        g_sku = g_sku[g_sku["venta_usd"] > 0].sort_values("venta_usd", ascending=False).head(8)
        for _, rs in g_sku.iterrows():
            vs = float(rs["venta_usd"])
            cs = float(rs["costo_usd"])
            top_skus.append({
                "sku": rs["_sku"],
                "descripcion": rs["_desc"] or "-",
                "venta_usd": round(vs, 2),
                "margen_pct": round(((vs - cs) / vs * 100), 1) if vs > 0 else 0.0,
                "veces": int(rs["veces"]),
            })

    pend_list = []
    if not df_act_cli.empty and "Estatus_Pedido_Embudo" in df_act_cli.columns and "Nro_Pedido" in df_act_cli.columns:
        df_p = df_act_cli[df_act_cli["Estatus_Pedido_Embudo"] == "PENDIENTE_DE_FACTURAR"]
        if not df_p.empty:
            gp = df_p.groupby("Nro_Pedido", as_index=False).agg(
                fecha=("Dia", "max"),
                monto_usd=("Monto_Ped_USD", "sum"),
            ).sort_values("monto_usd", ascending=False).head(8)
            for _, rp in gp.iterrows():
                pend_list.append({
                    "nro_pedido": str(rp["Nro_Pedido"]),
                    "fecha": str(rp["fecha"]),
                    "monto_usd": round(float(rp["monto_usd"]), 2),
                })

    nc_cnt = 0
    if not df_act_cli.empty and "Cantidad_NC_Real" in df_act_cli.columns:
        nc_cnt = int((pd.to_numeric(df_act_cli["Cantidad_NC_Real"], errors="coerce").fillna(0).abs() > 0).sum())

    resumen = {
        "cliente": str(df_tot["Cli_Norm"].iloc[-1]),
        "ruc": str(df_tot["Ruc_Norm"].replace("", pd.NA).dropna().iloc[-1]) if df_tot["Ruc_Norm"].replace("", pd.NA).dropna().any() else "-",
        "asesor": str(df_tot["Ase_Norm"].replace("", pd.NA).dropna().iloc[-1]) if df_tot["Ase_Norm"].replace("", pd.NA).dropna().any() else "-",
        "zona": str(df_tot["Zona_Norm"].replace("", pd.NA).dropna().iloc[-1]) if df_tot["Zona_Norm"].replace("", pd.NA).dropna().any() else "-",
        "ubi": str(df_tot["Ubi_Norm"].replace("", pd.NA).dropna().iloc[-1]) if df_tot["Ubi_Norm"].replace("", pd.NA).dropna().any() else "-",
        "venta_periodo_usd": round(v_per, 2),
        "margen_periodo_usd": round(mg_per, 2),
        "margen_periodo_pct": round((mg_per / v_per * 100), 2) if v_per > 0 else 0.0,
        "pedidos_periodo": ped_per,
        "pendientes_periodo": len(pend_list),
        "nc_items_periodo": nc_cnt,
        "venta_12m_usd": round(v_12m, 2),
        "ultima_compra": ult_compra,
        "skus_fuente": "Periodo actual" if (not df_act_cli.empty and v_per > 0) else "Acumulado 12M",
    }

    return {
        "ok": True,
        "resumen": resumen,
        "historico_mensual": hist_mensual,
        "top_skus": top_skus,
        "pendientes": pend_list,
    }


@router.get("/dashboard/alertas-facturacion")
def obtener_alertas_facturacion(
    periodo: str = "",
    dia: str = "",
    reglas: int = 1,
    limite: int = 500,
):
    import sqlite3
    from datetime import datetime

    hoy = datetime.now()
    per_clean = str(periodo or "").strip().replace("-", "_")
    if re.match(r"^\d{4}_\d{2}$", per_clean):
        anno_v, mes_v = [int(x) for x in per_clean.split("_")]
    else:
        anno_v, mes_v = hoy.year, hoy.month

    fecha_obj = str(dia or "").strip()
    if ".." in fecha_obj:
        fecha_obj = fecha_obj.split("..", 1)[1].strip()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", fecha_obj):
        fecha_obj = hoy.strftime("%Y-%m-%d")

    vacio = {
        "fecha": fecha_obj,
        "items": [],
        "resumen": {
            "total_docs": 0,
            "ventas_docs": 0,
            "nc_docs": 0,
            "ventas_usd": 0.0,
            "nc_usd": 0.0,
            "neto_usd": 0.0,
        },
    }

    try:
        with sqlite3.connect(DB_CACHE) as conn:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(velocimetro_oficial_detalle)").fetchall()]
            if "comprobante" not in cols:
                return vacio

            cnt_f = conn.execute(
                "SELECT COUNT(*) FROM velocimetro_oficial_detalle WHERE anno = ? AND mes = ? AND fecha = ?",
                (anno_v, mes_v, fecha_obj),
            ).fetchone()[0]
            if cnt_f == 0:
                max_f = conn.execute(
                    "SELECT MAX(fecha) FROM velocimetro_oficial_detalle WHERE anno = ? AND mes = ?",
                    (anno_v, mes_v),
                ).fetchone()[0]
                if max_f:
                    fecha_obj = str(max_f)

            df = pd.read_sql_query(
                """SELECT fecha, fecha_hora, comprobante, tipo_comprobante,
                          id_vendedor, vendedor, sucursal, region_mayor,
                          cliente_nombre, cliente_ruc, codigo_repuesto, descripcion_repuesto,
                          venta_bruta_usd, notas_credito_usd, venta_neta_usd, actualizado_en
                   FROM velocimetro_oficial_detalle
                   WHERE anno = ? AND mes = ? AND fecha = ?""",
                conn,
                params=(anno_v, mes_v, fecha_obj),
            )
    except Exception as exc:
        vacio["error"] = str(exc)
        return vacio

    if df.empty:
        vacio["fecha"] = fecha_obj
        return vacio

    # Filtrar solo asesores reales (excluir talleres, concesionarios y oficinas)
    df["Cod_Asesor_Norm"] = df["id_vendedor"].map(
        lambda x: str(x).strip().zfill(3) if str(x).strip().isdigit() else str(x).strip()
    )
    _cods_validos = {
        str(k).strip().zfill(3) if str(k).strip().isdigit() else str(k).strip()
        for k in ASESORES_REPUESTOS.keys()
    }
    try:
        if os.path.exists("config_negocio.db"):
            with sqlite3.connect("config_negocio.db") as _cm_al:
                _ex_m = _cm_al.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='metas_asesores_periodo'"
                ).fetchone()
                if _ex_m:
                    for (_cod_m,) in _cm_al.execute("SELECT DISTINCT cod_asesor FROM metas_asesores_periodo").fetchall():
                        _ck = str(_cod_m or "").strip()
                        if _ck:
                            _cods_validos.add(_ck.zfill(3) if _ck.isdigit() else _ck)
    except Exception:
        pass

    _vend_up = df["vendedor"].fillna("").astype(str).str.upper()
    _es_no_asesor = (
        _vend_up.str.contains("TALLER", na=False)
        | _vend_up.str.contains("CONCESI", na=False)
        | _vend_up.str.contains("OFICINA", na=False)
        | df["Cod_Asesor_Norm"].isin({"001", "030"})
    )
    df = df[df["Cod_Asesor_Norm"].isin(_cods_validos) & (~_es_no_asesor)].copy()

    if df.empty:
        vacio["fecha"] = fecha_obj
        return vacio

    if int(reglas or 0) == 1:
        reglas_dyn = obtener_reglas_activas()
        df["Cliente_Nombre"] = df["cliente_nombre"].fillna("").astype(str)
        df["Cliente_RUC"] = df["cliente_ruc"].fillna("").astype(str)
        df["Cod_Asesor_Norm"] = df["id_vendedor"].map(
            lambda x: str(x).strip().zfill(3) if str(x).strip().isdigit() else str(x).strip()
        )
        df["Mes"] = f"{anno_v}-{mes_v:02d}"
        df["Codigo_Repuesto"] = df["codigo_repuesto"].fillna("").astype(str)
        df["Descripcion_Repuesto"] = df["descripcion_repuesto"].fillna("").astype(str)
        df, _ = aplicar_exclusion_clientes(df, reglas_dyn.get("clientes", []))
        df, _ = aplicar_exclusion_productos(df, reglas_dyn.get("productos", []))

    if df.empty:
        vacio["fecha"] = fecha_obj
        return vacio

    g = (
        df.groupby(
            ["comprobante", "tipo_comprobante", "cliente_nombre", "cliente_ruc"],
            as_index=False,
        )
        .agg(
            fecha_hora=("fecha_hora", "max"),
            monto_sin_igv_usd=("venta_neta_usd", "sum"),
            vendedores=("vendedor", lambda s: sorted({str(x).strip() for x in s if str(x).strip()})),
            ids_vendedor=("id_vendedor", lambda s: sorted({str(x).strip().zfill(3) if str(x).strip().isdigit() else str(x).strip() for x in s if str(x).strip()})),
            sucursales=("sucursal", lambda s: sorted({str(x).strip() for x in s if str(x).strip()})),
            actualizado_en=("actualizado_en", "max"),
        )
        .sort_values(["fecha_hora", "comprobante"], ascending=[False, False])
    )

    items = []
    ventas_docs = 0
    nc_docs = 0
    ventas_usd = 0.0
    nc_usd = 0.0
    lim_items = max(1, min(int(limite or 80), 250))

    for row in g.to_dict(orient="records"):
        tipo = str(row["tipo_comprobante"] or "").strip().upper()
        monto = round(float(row["monto_sin_igv_usd"] or 0.0), 2)
        if abs(monto) < 0.01:
            continue
        es_nc = (tipo == "NC") or (monto < 0)
        if es_nc:
            nc_docs += 1
            nc_usd += monto
        else:
            ventas_docs += 1
            ventas_usd += monto

        if len(items) < lim_items:
            fh = str(row.get("fecha_hora") or "")
            hora_lbl = fh[11:16] if len(fh) >= 16 else ""
            items.append({
                "id_evento": f"{fecha_obj}_{tipo}_{row['comprobante']}",
                "comprobante": str(row["comprobante"]),
                "tipo": tipo,
                "es_nc": es_nc,
                "fecha": fecha_obj,
                "fecha_hora": fh,
                "hora": hora_lbl,
                "cliente": str(row["cliente_nombre"] or "CLIENTE SIN NOMBRE"),
                "ruc": str(row["cliente_ruc"] or ""),
                "monto_sin_igv_usd": monto,
                "asesores": row["vendedores"],
                "cods_asesor": row["ids_vendedor"],
                "sucursales": row["sucursales"],
                "ticket_alto": (not es_nc) and (monto >= 5000.0),
            })

    return {
        "fecha": fecha_obj,
        "items": items,
        "resumen": {
            "total_docs": ventas_docs + nc_docs,
            "ventas_docs": ventas_docs,
            "nc_docs": nc_docs,
            "ventas_usd": round(ventas_usd, 2),
            "nc_usd": round(nc_usd, 2),
            "neto_usd": round(ventas_usd + nc_usd, 2),
        },
    }
