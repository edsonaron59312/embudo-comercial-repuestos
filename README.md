# Sistema de Flujo de Ventas para TRACTOCAMIONES (Arquitectura v5)

Plataforma analítica comercial y de rentabilidad desarrollada para el seguimiento en tiempo real del embudo de repuestos, cumplimiento de cuotas por zona y auditoría de márgenes con costos reales de Spring ERP.

**Autoría:** Edson Aron Velasquez Aguado

---

## Arquitectura Modular (v5)

```text
app_embudo/
├── main.py                  # Servidor Web FastAPI puro (lifespan, middlewares ASGI, healthchecks)
├── worker.py                # Proceso ETL dedicado (sync incremental, indexación, backups WAL, heartbeat)
├── core/
│   ├── settings.py          # Configuración tipada desde .env (Pydantic)
│   ├── security.py          # Zero-Trust RBAC, cookies HttpOnly + Bearer, DataScope y rate-limiting
│   ├── db.py                # Conexiones SQLite con busy_timeout y respaldos atómicos en caliente
│   ├── analytics_engine.py  # 128 índices compuestos + vistas canónicas (vw_fact_*) + soporte DuckDB
│   ├── data_loader.py       # Caché granular por mes (MONTH_CACHE) sensible a SQLite WAL
│   ├── response_cache.py    # Caché LRU thread-safe reactivo a versión de sincronización
│   ├── sync_tracker.py      # Bitácora persistente de corridas ETL (sync_runs y sync_metadata)
│   ├── assets.py            # Versionado automático SHA-256 (?v=<hash>) y Cache-Control immutable
│   └── logging_config.py    # Logs JSONL estructurados con rotación automática en logs/
├── domains/                 # Dominios desacoplados de negocio
│   ├── embudo/              # Tablero general, evolución histórica, detalle documento, sync
│   ├── rentabilidad/        # Radiografía de asesor y exportación de rentabilidad
│   ├── clientes/            # Pareto ABC, retención, clientes inactivos, radiografía 360
│   ├── comprobantes/        # Comprobantes electrónicos FE, alertas en vivo y emisión PDF SUNAT
│   ├── pricing_radar/       # Radar de margen diario y radar preventivo
│   ├── promociones/         # Seguimiento de campañas y obsequios
│   └── exportaciones/       # Exportador Excel corporativo multi-módulo
├── integrations/
│   └── spring_erp.py        # Adaptador resiliente de conexiones/cursores hacia SQL Server Spring ERP
├── routers/                 # Autenticación RBAC, administración, velocímetro oficial y stock live
├── templates/               # Layout modular Jinja2 (partials/ y views/ por módulo)
└── static/                  # CSS corporativo y módulos JS con AppStore y auto-refresh inteligente
```

---

## Operación y Comandos Principales

### 1. Diagnóstico y Ejecución en Producción
- **Consultar estado de salud en vivo y últimos logs estructurados (`web.log` y `worker.log`):**
  ```powershell
  python -m app_embudo.ops_cli status
  ```
- **Scripts auxiliares PowerShell en `ops/`:** `iniciar_produccion.ps1`, `estado_produccion.ps1`, `detener_produccion.ps1`.

### 2. Ejecución individual por consola
- **Worker ETL e Indexador Analítico:** `python -m app_embudo.worker`
- **Servidor Web (`http://127.0.0.1:5050`):** `python -m app_embudo.main`

### 3. Observabilidad y Logs Rotativos
- `logs/web.log`: Telemetría JSONL de peticiones HTTP (`req_id`, `duration_ms`, usuario, rol, alertas de lentitud `>1500 ms` y auditoría administrativa), rotación automática `5 MB × 5`.
- `logs/worker.log`: Trazabilidad JSONL de ciclos de sincronización Spring ERP, vistas canónicas y respaldos diarios.
- Endpoints de monitoreo: `/api/health`, `/api/health/deep?check_erp=1`, `/api/sync/status` y `/api/admin/logs`.

### 4. Suite Oficial de Pruebas Automatizadas
Ejecuta todas las pruebas de seguridad RBAC, reglas de negocio, backups SQLite WAL, motor analítico, plantillas modulares y logs en una base temporal aislada (sin tocar datos de producción):

```powershell
python -m unittest discover -s tests -v
```
