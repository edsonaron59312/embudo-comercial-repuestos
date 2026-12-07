import csv
import io
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app_embudo.core.response_cache import get_resp_cache, set_resp_cache
from app_embudo.core.security import DataScope, get_data_scope
from app_embudo.domains.historico_yoy.engine import (
    construir_comparativo_interanual,
    construir_ficha_vendedor_yoy,
)

router = APIRouter(tags=["historico_yoy"])


@router.get("/historico/comparativo-yoy")
def api_historico_comparativo_yoy(
    modo_corte: str = "comparable",
    mes_foco: int = 0,
    canal: str = "mostrador",
    solo_asesores: int = 1,
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    asesor: str = "",
    reglas: int = 1,
    scope: DataScope = Depends(get_data_scope),
):
    canal_eff = canal.strip().lower() if canal else ("mostrador" if int(solo_asesores) == 1 else "repuestos_total")
    ck = (
        "hist_yoy_v2_mostrador",
        scope.rol,
        scope.ubi_scope,
        scope.cod_asesor,
        modo_corte.strip().lower(),
        int(mes_foco or 0),
        canal_eff,
        ubi.strip().upper(),
        zona.strip().upper(),
        estado_asesor.strip().upper(),
        asesor.strip().upper(),
        int(reglas),
    )
    cached = get_resp_cache(ck)
    if cached is not None:
        return cached

    res = construir_comparativo_interanual(
        scope=scope,
        modo_corte=modo_corte,
        mes_foco=mes_foco,
        canal=canal_eff,
        ubi=ubi,
        zona=zona,
        estado_asesor=estado_asesor,
        asesor=asesor,
        reglas=reglas,
    )
    return set_resp_cache(ck, res)


@router.get("/historico/comparativo-yoy/vendedor/{cod_asesor}")
def api_historico_ficha_vendedor_yoy(
    cod_asesor: str,
    modo_corte: str = "comparable",
    reglas: int = 1,
    scope: DataScope = Depends(get_data_scope),
):
    res = construir_ficha_vendedor_yoy(
        cod_asesor=cod_asesor,
        scope=scope,
        modo_corte=modo_corte,
        reglas=reglas,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=403, detail=res.get("error", "Acceso denegado"))
    return res


@router.get("/historico/comparativo-yoy/export-csv")
def api_historico_comparativo_yoy_csv(
    tipo: str = "vendedores",
    modo_corte: str = "comparable",
    mes_foco: int = 0,
    canal: str = "mostrador",
    ubi: str = "",
    zona: str = "",
    estado_asesor: str = "",
    asesor: str = "",
    reglas: int = 1,
    scope: DataScope = Depends(get_data_scope),
):
    res = construir_comparativo_interanual(
        scope=scope,
        modo_corte=modo_corte,
        mes_foco=mes_foco,
        canal=canal,
        ubi=ubi,
        zona=zona,
        estado_asesor=estado_asesor,
        asesor=asesor,
        reglas=reglas,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)

    if tipo == "meses":
        writer.writerow([
            "Mes", "Corte", "Venta_2025_USD", "Venta_2025_Full_USD", "Mg_2025_Pct",
            "Venta_2026_USD", "Mg_2026_Pct", "Delta_YoY_USD", "Var_YoY_Pct",
            "Var_MoM_Pct", "Clientes_2025", "Clientes_2026", "Cotizado_2025_USD", "Cotizado_2026_USD",
        ])
        for m in res["serie_meses"]:
            writer.writerow([
                m["mes_largo"], m["etiqueta_corte"], m["venta_2025_usd"], m["venta_2025_full_usd"],
                m["mg_2025_pct"] or "", m["venta_2026_usd"], m["mg_2026_pct"] or "",
                m["delta_yoy_usd"], m["var_yoy_pct"] if m["var_yoy_pct"] is not None else "",
                m["var_mom_pct"] if m["var_mom_pct"] is not None else "",
                m["clientes_2025"], m["clientes_2026"], m["cotizado_2025_usd"], m["cotizado_2026_usd"],
            ])
        fname = f"comparativo_mensual_{canal}_2025_vs_2026.csv"
    else:
        writer.writerow([
            "Cod_Asesor", "Asesor", "Sede", "Region_Ubi", "Estado", "Situacion_YoY",
            "Venta_2025_USD", "Venta_2026_USD", "Delta_YoY_USD", "Var_YoY_Pct",
            "Venta_MoM_Prev_USD", "Venta_MoM_Actual_USD", "Var_MoM_Pct",
            "Mg_2025_Pct", "Mg_2026_Pct", "Delta_Mg_pp", "Clientes_2025", "Clientes_2026",
        ])
        for r in res["ranking_vendedores"]:
            writer.writerow([
                r["cod_asesor"], r["asesor"], r["sede"], r["ubi"], r["estado"], r["situacion_yoy"],
                r["venta_2025_usd"], r["venta_2026_usd"], r["delta_yoy_usd"],
                r["var_yoy_pct"] if r["var_yoy_pct"] is not None else "",
                r["venta_mom_prev_usd"], r["venta_mom_actual_usd"],
                r["var_mom_pct"] if r["var_mom_pct"] is not None else "",
                r["mg_2025_pct"] if r["mg_2025_pct"] is not None else "",
                r["mg_2026_pct"] if r["mg_2026_pct"] is not None else "",
                r["delta_mg_pp"] if r["delta_mg_pp"] is not None else "",
                r["clientes_2025"], r["clientes_2026"],
            ])
        fname = f"asesores_{canal}_2025_vs_2026.csv"

    data_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return StreamingResponse(
        io.BytesIO(data_bytes),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )
