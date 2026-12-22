import os
import re
from typing import Any
import numpy as np
import pandas as pd

from app_embudo.config import ASESORES_REPUESTOS, DB_CACHE
from app_embudo.core.business_rules import (
    aplicar_exclusion_clientes,
    aplicar_exclusion_productos,
    obtener_reglas_activas,
)
from app_embudo.core.security import DataScope


def filtrar_fecha(df, fecha_val):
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



# Alias de compatibilidad interna
_filtrar_fecha = filtrar_fecha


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
    mantener_cuota_mes=False,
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

            # Inyectar metas de metas_asesores_periodo (incluye asesores sin venta como 999)
            try:
                periodo_str = f"{anno_v}-{mes_v:02d}"
                existe_meta = c_vel.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='metas_asesores_periodo'"
                ).fetchone()
                if existe_meta:
                    rows_metas = c_vel.execute(
                        "SELECT cod_asesor, meta_venta_usd FROM metas_asesores_periodo WHERE periodo IN (?, ?) AND meta_venta_usd > 0",
                        (periodo_str, periodo_str.replace("-", "_")),
                    ).fetchall()
                    for rm in rows_metas:
                        km_raw = str(rm["cod_asesor"] or "").strip()
                        km = km_raw.zfill(3) if km_raw.isdigit() else km_raw
                        mv = round(float(rm["meta_venta_usd"] or 0.0), 2)
                        if km in mapa_mes:
                            if float(mapa_mes[km].get("cuota_usd") or 0.0) <= 0:
                                mapa_mes[km]["cuota_usd"] = mv
                        else:
                            mapa_mes[km] = {
                                "id_vendedor": km,
                                "venta_bruta_usd": 0.0,
                                "notas_credito_usd": 0.0,
                                "venta_neta_usd": 0.0,
                                "costo_usd": 0.0,
                                "margen_pct": 0.0,
                                "cuota_usd": mv,
                                "actualizado_en": "",
                            }
            except Exception as _e_meta_tg:
                print("Aviso metas Tablero General:", _e_meta_tg)

            existe_det = c_vel.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='velocimetro_oficial_detalle'"
            ).fetchone()

            if existe_det:
                df_det = pd.read_sql_query(
                    """SELECT fecha, id_vendedor, comprobante, cliente_nombre, cliente_ruc,
                              codigo_repuesto, descripcion_repuesto,
                              venta_bruta_usd, notas_credito_usd, venta_neta_usd,
                              COALESCE(costo_maestro_usd, 0) AS costo_usd, actualizado_en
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
                        if not df_det.empty:
                            _vn_s = pd.to_numeric(df_det["venta_neta_usd"], errors="coerce").fillna(0.0)
                            _co_s = pd.to_numeric(df_det["costo_usd"], errors="coerce").fillna(0.0)
                            df_det = df_det[~((_vn_s >= 0.0) & (_vn_s < 0.25) & (_co_s.abs() > 1.0))].copy()
                        if not df_det.empty and "comprobante" in df_det.columns:
                            _tot_c = df_det.groupby("comprobante")["venta_neta_usd"].transform("sum").abs()
                            df_det = df_det[_tot_c >= 0.50].copy()

                    def _agrupar_por_vend(df_sub):
                        out = {}
                        if df_sub.empty:
                            return out
                        df_w = df_sub.copy()
                        _vb_num = pd.to_numeric(df_w["venta_bruta_usd"], errors="coerce").fillna(0.0)
                        _nc_num = pd.to_numeric(df_w["notas_credito_usd"], errors="coerce").fillna(0.0)
                        _vn_num = pd.to_numeric(df_w["venta_neta_usd"], errors="coerce").fillna(0.0)
                        _comp_s = df_w["comprobante"].fillna("").astype(str).str.strip() if "comprobante" in df_w.columns else pd.Series("", index=df_w.index)
                        df_w["_comp_fa"] = _comp_s.where((_vb_num > 0.001) & (_comp_s != ""), None)
                        df_w["_comp_nc"] = _comp_s.where(((_nc_num.abs() > 0.001) | (_vn_num < -0.001)) & (_comp_s != ""), None)

                        g = df_w.groupby("id_vendedor", as_index=False).agg(
                            venta_bruta_usd=("venta_bruta_usd", "sum"),
                            notas_credito_usd=("notas_credito_usd", "sum"),
                            venta_neta_usd=("venta_neta_usd", "sum"),
                            costo_usd=("costo_usd", "sum"),
                            fac_docs=("_comp_fa", "nunique"),
                            nc_docs=("_comp_nc", "nunique"),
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
                                "fac_docs": int(row.get("fac_docs") or 0),
                                "nc_docs": int(row.get("nc_docs") or 0),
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
                        _f_dia_col = df_det["fecha"].astype(str).str.slice(0, 10)
                        df_r = df_det[(_f_dia_col >= f_ini) & (_f_dia_col <= f_fin)]
                        mapa_rango = _agrupar_por_vend(df_r)
            if mapa_rango is None and f_ini and f_fin:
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
                if mantener_cuota_mes:
                    cuota_din = round(cuota_mes_v if cuota_mes_v > 0 else meta_mes_v, 2)
                elif meta_esp_v > 0:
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
                rec["Oficial_Facturas_Docs"] = int(vr.get("fac_docs") or 0) if vr else 0
                rec["Oficial_NC_Docs"] = int(vr.get("nc_docs") or 0) if vr else 0
                rec["Oficial_Cuota_USD"] = cuota_din
                rec["Oficial_Margen_Pct"] = round(float(vr.get("margen_pct") or 0.0), 2) if vr else 0.0
                rec["Oficial_Actualizado_En"] = (vr.get("actualizado_en") if vr else (vm.get("actualizado_en") if vm else "")) or ""
        elif vm and not (f_ini and f_fin):
            rec["Oficial_Activo"] = True
            rec["Oficial_Venta_Bruta_USD"] = round(float(vm.get("venta_bruta_usd") or 0.0), 2)
            rec["Oficial_NC_USD"] = round(float(vm.get("notas_credito_usd") or 0.0), 2)
            rec["Oficial_Venta_Neta_USD"] = round(float(vm.get("venta_neta_usd") or 0.0), 2)
            rec["Oficial_Costo_USD"] = round(float(vm.get("costo_usd") or 0.0), 2)
            if "fac_docs" in vm:
                rec["Oficial_Facturas_Docs"] = int(vm.get("fac_docs") or 0)
            if "nc_docs" in vm:
                rec["Oficial_NC_Docs"] = int(vm.get("nc_docs") or 0)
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



def sanitizar_detalle_por_permisos(
    resumen_doc: dict[str, Any],
    df_out: pd.DataFrame,
    scope: DataScope,
) -> tuple[dict[str, Any], pd.DataFrame]:
    """Oculta campos sensibles de costo/margen segun los permisos del rol autenticado."""
    resumen = dict(resumen_doc)
    cols_drop = set()

    if not scope.ver_costos:
        if "costo_total_usd" in resumen:
            resumen["costo_total_usd"] = None
        for col in df_out.columns:
            if "costo" in col.lower():
                cols_drop.add(col)

    if not scope.ver_margen:
        if "margen_ponderado_pct" in resumen:
            resumen["margen_ponderado_pct"] = None
        for col in df_out.columns:
            if "margen" in col.lower():
                cols_drop.add(col)

    if cols_drop:
        df_out = df_out[[c for c in df_out.columns if c not in cols_drop]]

    return resumen, df_out
