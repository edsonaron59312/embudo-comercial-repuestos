"""Fachada de compatibilidad (Fase 2).

La logica de negocio y los endpoints fueron descompuestos por dominio en `app_embudo/domains/`:
- `embudo`: /api/dashboard, /api/historico, /api/detalle, /api/sync
- `promociones`: /api/promociones
- `rentabilidad`: /api/asesor_radiografia, /api/exportar_rentabilidad_xlsx
- `clientes`: /api/clientes_analytics, /api/cliente_radiografia, /api/clientes_inactivos
- `comprobantes`: /api/dashboard/alertas-facturacion, /api/dashboard/comprobantes-electronicos, /api/factura_pdf/{comprobante}
- `pricing_radar`: /api/radar_margen_diario, /api/radar_preventivo
- `exportaciones`: /api/exportar_excel_modulo
"""

from fastapi import APIRouter

from app_embudo.domains.clientes.router import (
    get_cliente_radiografia,
    get_clientes_analytics,
    get_clientes_inactivos,
    router as clientes_router,
)
from app_embudo.domains.comprobantes.router import (
    api_descargar_factura_pdf,
    listar_comprobantes_electronicos,
    obtener_alertas_facturacion,
    router as comprobantes_router,
)
from app_embudo.domains.embudo.router import (
    api_dashboard,
    api_detalle,
    api_historico,
    api_sync,
    router as embudo_router,
)
from app_embudo.domains.exportaciones.router import (
    exportar_cotizaciones_xlsx,
    exportar_excel_modulo,
    exportar_pedidos_xlsx,
    listar_cotizaciones_completo,
    router as exportaciones_router,
)
from app_embudo.domains.pricing_radar.router import (
    obtener_radar_margen_diario,
    obtener_radar_preventivo,
    router as pricing_radar_router,
)
from app_embudo.domains.promociones.router import (
    api_promociones,
    router as promociones_router,
)
from app_embudo.domains.rentabilidad.router import (
    exportar_rentabilidad_xlsx,
    get_asesor_radiografia,
    router as rentabilidad_router,
)

router = APIRouter()
router.include_router(embudo_router)
router.include_router(promociones_router)
router.include_router(rentabilidad_router)
router.include_router(clientes_router)
router.include_router(comprobantes_router)
router.include_router(pricing_radar_router)
router.include_router(exportaciones_router)
