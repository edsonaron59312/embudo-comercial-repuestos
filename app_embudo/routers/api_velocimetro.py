import os
import sqlite3
from typing import Optional
from fastapi import APIRouter, HTTPException, Query

from app_embudo.config import ASESORES_REPUESTOS, DB_CACHE

router = APIRouter(prefix="/api/velocimetro", tags=["Velocimetro Oficial"])


@router.get("/oficial")
def get_velocimetro_oficial(
    anno: int = Query(..., ge=2024, le=2030),
    mes: int = Query(..., ge=1, le=12),
    ubi: Optional[str] = Query(default=None, description="CENTRO, NORTE o SUR"),
    zona: Optional[str] = Query(default=None, description="Ej: Ate, Ayacucho, Trujillo"),
    solo_config: bool = Query(default=True, description="Filtra solo vendedores en ASESORES_REPUESTOS"),
    solo_activos: bool = Query(default=True, description="Filtra solo asesores con estado ACTIVO"),
    incluir_oficinas: bool = Query(default=False, description="Incluye 001 OFICINA LIMA y 030 OFICINA AREQUIPA"),
):
    if not os.path.exists(DB_CACHE):
        raise HTTPException(
            status_code=500,
            detail=f"No se encontro la base de datos SQLite en: {DB_CACHE}",
        )

    query = """
        SELECT
            id_vendedor,
            vendedor,
            tipo_entidad,
            region_principal,
            sucursal_principal,
            venta_bruta_usd,
            notas_credito_usd,
            venta_neta_usd,
            costo_usd,
            utilidad_usd,
            margen_pct,
            cuota_usd,
            avance_pct,
            dif_cuota_usd,
            actualizado_en
        FROM velocimetro_oficial
        WHERE anno = ? AND mes = ?
        ORDER BY venta_neta_usd DESC
    """

    try:
        with sqlite3.connect(DB_CACHE) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(query, [anno, mes]).fetchall()
    except sqlite3.OperationalError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Error consultando velocimetro_oficial en {DB_CACHE}: {exc}",
        )

    resultado = []
    for r in rows:
        item = dict(r)
        id_vend = str(item["id_vendedor"]).strip().zfill(3)
        cfg = ASESORES_REPUESTOS.get(id_vend)

        if solo_config and not cfg:
            continue

        if cfg:
            if solo_activos and cfg.get("estado") != "ACTIVO":
                continue
            if not incluir_oficinas and id_vend in ("001", "030"):
                continue
            item["vendedor"] = cfg["nombre"]
            item["c_vendedor"] = cfg["c_vendedor"]
            item["zona"] = cfg["zona"]
            item["ubi"] = cfg["ubi"]
            item["estado"] = cfg["estado"]
        else:
            item["c_vendedor"] = f"C_{id_vend}"
            item["zona"] = item["sucursal_principal"]
            item["ubi"] = item["region_principal"]
            item["estado"] = "NO_CONFIGURADO"

        if ubi and item["ubi"].upper() != ubi.strip().upper():
            continue
        if zona and item["zona"].upper() != zona.strip().upper():
            continue

        resultado.append(item)

    resultado.sort(key=lambda x: (x["ubi"], x["zona"], -x["venta_neta_usd"]))

    return {
        "anno": anno,
        "mes": mes,
        "total_vendedores": len(resultado),
        "data": resultado,
    }