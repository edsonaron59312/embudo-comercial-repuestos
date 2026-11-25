# Sistema de Flujo de Ventas para TRACTOCAMIONES

Plataforma analitica comercial y de rentabilidad desarrollada para el seguimiento del embudo de repuestos, cumplimiento de cuotas por zona y auditoria de margenes con costos reales de Spring ERP.

**Autoria:** Edson Aron Velasquez Aguado

## Arquitectura y Stack Tecnologico

- **Backend:** Python, FastAPI, Uvicorn, Pandas, NumPy.
- **Almacenamiento Local:**
  - `cache_embudo_spring.db` (SQLite): cache incremental sincronizado desde Spring ERP por periodo.
  - `config_negocio.db` (SQLite): reglas de exclusion de clientes, productos especiales y metas versionadas por periodo.
- **Frontend:** HTML5, Tailwind CSS, Chart.js y JavaScript modular.
- **Exposicion segura:** Cloudflare Tunnel + autenticacion Basic Auth.

## Modulos Principales

1. **Tablero General:** Embudo de cotizaciones, pedidos totales, pendientes por facturar, facturacion neta post-NC y notas de credito.
2. **Velocimetros Zonas:** Tarjetas por sede y zona (`Centro`, `Norte`, `Sur`) con avance esperado al corte y `% Margen` real frente al objetivo individual.
3. **Rentabilidad y Margen:** Consolidado por zona con costos reales de Spring ERP, metas de margen individual, meta global al 40%, semaforizacion, sparklines de 7 dias, exportacion a Excel, copia de resumen ejecutivo e impresion PDF.
4. **Slide-Over Drawer:** Radiografia del asesor con Top 5 clientes, pedidos pendientes, tendencia diaria y radar de SKUs con menor margen.
5. **Administrador:** Gestion persistente de exclusiones, regalos y metas/vigencias por periodo con clonacion mensual.
6. **Automatizacion:** Auto-Sync cada 30 minutos (Lun-Sab 08:00-19:00) y respaldo diario de `config_negocio.db` en `backups/`.

## Ejecucion Local

    python -m app_embudo.main

El servidor queda disponible en `http://127.0.0.1:5050`.
