import io
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app_embudo.core.security import require_roles
from app_embudo.domains.metas_admin.engine import (
    actualizar_meta_puntual,
    exportar_bytes_excel_metas,
    guardar_matriz_metas_anual,
    obtener_matriz_metas_anual,
    sincronizar_archivos_excel_metas,
)

router = APIRouter(prefix="/metas-anuales", tags=["metas_anuales"])

_require_lectura_metas = require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL")
_require_edicion_metas = require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS")


class FilaMetaAnualPayload(BaseModel):
    cod_asesor: str
    asesor: str
    zona: str = "Ate"
    ubi: str = "CENTRO"
    estado: str = "ACTIVO"
    meta_mg_pct: float = 38.0
    meses: List[float]


class GuardarMatrizAnualPayload(BaseModel):
    anio: int
    filas: List[FilaMetaAnualPayload]
    sync_excels: bool = True
    regla_sabado: Optional[float] = None


class SyncExcelPayload(BaseModel):
    anios: List[int] = [2026, 2027]
    regla_sabado: Optional[float] = None


@router.get("/matriz")
def api_obtener_matriz_metas_anual(
    anio: int = 2026,
    _user: dict = Depends(_require_lectura_metas),
):
    return obtener_matriz_metas_anual(anio=anio)


@router.post("/guardar-matriz")
def api_guardar_matriz_metas_anual(
    payload: GuardarMatrizAnualPayload,
    _user: dict = Depends(_require_edicion_metas),
):
    if payload.anio < 2024 or payload.anio > 2035:
        raise HTTPException(status_code=400, detail="Anio fuera de rango permitido (2024-2035)")
    filas_dicts = [f.model_dump() if hasattr(f, "model_dump") else f.dict() for f in payload.filas]
    return guardar_matriz_metas_anual(
        anio=payload.anio,
        filas_payload=filas_dicts,
        sync_excels=payload.sync_excels,
        regla_sabado=payload.regla_sabado,
    )


@router.post("/sync-excel")
def api_sincronizar_excels_metas(
    payload: SyncExcelPayload,
    _user: dict = Depends(_require_edicion_metas),
):
    res = sincronizar_archivos_excel_metas(anios_sync=payload.anios, regla_sabado=payload.regla_sabado)
    return {"ok": True, **res}


@router.get("/export-xlsx")
def api_exportar_metas_xlsx(
    anios: str = "2026,2027",
    regla_sabado: Optional[float] = None,
    _user: dict = Depends(_require_lectura_metas),
):
    lista_anios = [int(x.strip()) for x in str(anios or "2026").split(",") if x.strip().isdigit()]
    if not lista_anios:
        lista_anios = [2026]
    xlsx_bytes = exportar_bytes_excel_metas(anios=lista_anios, regla_sabado=regla_sabado)
    tag = "_".join(str(a) for a in lista_anios)
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=Metas_Diarias_{tag}.xlsx"},
    )
