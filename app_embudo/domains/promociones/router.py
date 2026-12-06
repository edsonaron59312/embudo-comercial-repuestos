from fastapi import APIRouter, HTTPException

from app_embudo.core.business_rules import aplicar_exclusion_clientes, obtener_reglas_activas
from app_embudo.core.data_loader import cargar_periodo_en_memoria
from app_embudo.domains.embudo.service import filtrar_fecha as _filtrar_fecha
from app_embudo.services.analytics_service import aplicar_filtros_estructurales
from app_embudo.services.promociones_service import construir_reporte_promociones

router = APIRouter(prefix="/api", tags=["promociones"])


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
