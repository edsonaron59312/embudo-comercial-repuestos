import base64
from contextlib import asynccontextmanager
import hmac
import os
import secrets
import socket
import threading
import time
import uvicorn
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, Response
from fastapi.templating import Jinja2Templates

from app_embudo.core.analytics_engine import (
    ensure_analytical_indexes_and_views,
    get_analytical_engine_diagnostics,
)
from app_embudo.core.assets import VersionedStaticFiles, asset_url
from app_embudo.core.automation import start_automation_worker, stop_automation_worker
from app_embudo.core.data_loader import cargar_periodo_en_memoria, get_ram_cache_stats
from app_embudo.core.db import init_config_db
from app_embudo.core.logging_config import SLOW_REQUEST_THRESHOLD_MS, get_app_logger, log_event
from app_embudo.core.security import (
    extract_token_from_scope,
    require_roles,
    verify_token,
)
from app_embudo.core.settings import settings
from app_embudo.core.sync_tracker import get_sync_status_summary, init_sync_tracking_tables
from app_embudo.domains.clientes.router import router as clientes_router
from app_embudo.domains.comprobantes.router import router as comprobantes_router
from app_embudo.domains.embudo.router import router as embudo_router
from app_embudo.domains.exportaciones.router import router as exportaciones_router
from app_embudo.domains.pricing_radar.router import router as pricing_radar_router
from app_embudo.domains.ml_pricing.router import router as ml_pricing_router
from app_embudo.domains.promociones.router import router as promociones_router
from app_embudo.domains.rentabilidad.router import router as rentabilidad_router
from app_embudo.routers import api_admin, api_auth, api_pulso_bot, api_velocimetro
from app_embudo.routers.api_consulta_item import router as consulta_item_router
from app_embudo.routers.api_ordenes_compra import router as ordenes_compra_router
from app_embudo.routers.api_transito_almacenes import router as transito_almacenes_router

APP_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(APP_DIR, "templates")
STATIC_DIR = os.path.join(APP_DIR, "static")
_STARTED_AT = time.time()

os.makedirs(TEMPLATES_DIR, exist_ok=True)
os.makedirs(os.path.join(STATIC_DIR, "js"), exist_ok=True)
os.makedirs(os.path.join(STATIC_DIR, "css"), exist_ok=True)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    get_app_logger("web")
    init_config_db()
    init_sync_tracking_tables()
    api_auth.init_users_db()
    if not settings.disable_auto_sync:
        try:
            ensure_analytical_indexes_and_views(settings.db_cache)
        except Exception as exc:
            log_event("web", "Aviso inicializando indices/vistas", level="WARNING", error=str(exc))

        _warmer_stop = threading.Event()

        def _warm_all_hot_caches():
            try:
                cargar_periodo_en_memoria("")
            except Exception:
                pass
            try:
                from app_embudo.domains.embudo.router import api_dashboard, api_historico
                api_dashboard()
                api_historico()
            except Exception:
                pass
            try:
                from app_embudo.domains.historico_yoy.engine import _obtener_base_yoy, _obtener_pack_facturas_almacen
                _obtener_pack_facturas_almacen(reglas=1)
                _obtener_base_yoy(reglas=1)
            except Exception:
                pass
            try:
                from app_embudo.routers.api_pulso_bot import prewarm_bot_cache
                prewarm_bot_cache()
            except Exception:
                pass

        def _sync_cache_watcher():
            from app_embudo.core.sync_tracker import get_sync_version
            _warm_all_hot_caches()
            last_v = get_sync_version()
            while not _warmer_stop.wait(3.0):
                try:
                    cur_v = get_sync_version()
                    if cur_v != last_v:
                        last_v = cur_v
                        _warm_all_hot_caches()
                except Exception:
                    pass

        threading.Thread(target=_sync_cache_watcher, daemon=True).start()
    else:
        _warmer_stop = None
    start_automation_worker()
    log_event("web", "Servidor FastAPI iniciado", event="web_startup", port=settings.port, external_worker=settings.external_etl_worker)
    yield
    if _warmer_stop is not None:
        _warmer_stop.set()
    stop_automation_worker()
    log_event("web", "Servidor FastAPI detenido", event="web_shutdown")


class SmartGZipMiddleware:
    """Aplica GZip excepto en endpoints Server-Sent Events (/stream) para evitar buffering."""

    def __init__(self, app, minimum_size: int = 1024):
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=minimum_size)

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path", "").endswith("/stream"):
            await self.app(scope, receive, send)
            return
        await self.gzip(scope, receive, send)


app = FastAPI(
    title="TRACTO PULSO · Inteligencia Comercial — Spring ERP",
    docs_url="/api/docs",
    lifespan=lifespan,
)
app.add_middleware(SmartGZipMiddleware, minimum_size=1024)
app.mount("/static", VersionedStaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=TEMPLATES_DIR)
templates.env.globals["asset_url"] = asset_url


class RBACScopeASGIMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            path = scope.get("path", "")
            if (
                path.startswith("/api/")
                and not path.startswith("/api/auth/")
                and path != "/api/health"
                and not path.startswith("/api/docs")
                and not path.startswith("/api/openapi")
            ):
                headers = {k.lower(): v for k, v in scope.get("headers", [])}
                client_host = (scope.get("client") or ("", 0))[0]
                es_tunel = bool(headers.get(b"cf-connecting-ip") or headers.get(b"x-forwarded-for"))

                token = extract_token_from_scope(scope)
                if client_host in ("127.0.0.1", "::1") and not es_tunel and path == "/api/sync" and not token:
                    await self.app(scope, receive, send)
                    return

                if not token:
                    resp = Response(
                        content='{"detail":"Sesion requerida"}',
                        status_code=401,
                        media_type="application/json",
                    )
                    await resp(scope, receive, send)
                    return

                try:
                    user = verify_token(token)
                except Exception:
                    resp = Response(
                        content='{"detail":"Token invalido o expirado"}',
                        status_code=401,
                        media_type="application/json",
                    )
                    await resp(scope, receive, send)
                    return

                scope = dict(scope)
                state = dict(scope.get("state") or {})
                state["user"] = user
                scope["state"] = state

                try:
                    api_auth.registrar_actividad_desde_scope(user, scope)
                except Exception:
                    pass

                ubi_scope = str(user.get("ubi_scope") or "").strip().upper()
                if ubi_scope in ("TODAS", "TODOS", "ALL", "*"):
                    ubi_scope = ""
                rol_u = str(user.get("rol") or "").strip().upper()
                cod_asesor = "" if rol_u == "ALMACEN" else str(user.get("cod_asesor") or "").strip()
                if ubi_scope or cod_asesor:
                    from urllib.parse import parse_qsl, urlencode

                    raw_qs = scope.get("query_string", b"").decode("utf-8", errors="ignore")
                    params = dict(parse_qsl(raw_qs, keep_blank_values=True))
                    if ubi_scope:
                        params["ubi"] = ubi_scope
                    if cod_asesor:
                        params["asesor"] = cod_asesor
                    scope["query_string"] = urlencode(params).encode("utf-8")
        await self.app(scope, receive, send)


class BasicAuthASGIMiddleware:
    """Capa perimetral opcional (Basic Auth) que no colisiona con tokens Bearer/Cookies validos."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or not settings.dash_user or not settings.dash_pwd:
            await self.app(scope, receive, send)
            return

        tok = extract_token_from_scope(scope)
        if tok:
            try:
                verify_token(tok)
                await self.app(scope, receive, send)
                return
            except Exception:
                pass

        headers = {k.lower(): v for k, v in scope.get("headers", [])}
        auth = headers.get(b"authorization", b"").decode("latin-1", errors="ignore")
        if auth.startswith("Basic "):
            try:
                decoded = base64.b64decode(auth[6:]).decode("utf-8")
                user, pwd = decoded.split(":", 1)
                if hmac.compare_digest(user, settings.dash_user) and hmac.compare_digest(pwd, settings.dash_pwd):
                    await self.app(scope, receive, send)
                    return
            except Exception:
                pass
        resp = Response(
            content="Acceso restringido. Ingresa tus credenciales.",
            status_code=401,
            headers={"WWW-Authenticate": "Basic realm=EmbudoComercial"},
        )
        await resp(scope, receive, send)


class RequestTelemetryASGIMiddleware:
    """Inyecta X-Request-Id y X-Process-Time-Ms y registra telemetria estructurada en logs/web.log."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if path.startswith("/static/") or path.endswith("/stream"):
            await self.app(scope, receive, send)
            return

        req_id = secrets.token_hex(4)
        t0 = time.perf_counter()
        status_holder = {"code": 500}

        async def _send_wrapper(message):
            if message.get("type") == "http.response.start":
                status_holder["code"] = int(message.get("status", 200))
                dur_ms = int((time.perf_counter() - t0) * 1000)
                hdrs = list(message.get("headers") or [])
                hdrs.append((b"x-request-id", req_id.encode("ascii")))
                hdrs.append((b"x-process-time-ms", str(dur_ms).encode("ascii")))
                message = dict(message)
                message["headers"] = hdrs
            await send(message)

        try:
            await self.app(scope, receive, _send_wrapper)
        except Exception as exc:
            dur_ms = int((time.perf_counter() - t0) * 1000)
            get_app_logger("web").exception(
                "Excepcion no controlada en HTTP request",
                extra={
                    "extra_data": {
                        "event": "http.unhandled_error",
                        "req_id": req_id,
                        "method": scope.get("method", ""),
                        "path": path,
                        "duration_ms": dur_ms,
                        "error": str(exc),
                    }
                },
            )
            raise

        dur_ms = int((time.perf_counter() - t0) * 1000)
        code = status_holder["code"]

        # Omitir polls normales de /api/health para no ensuciar el log salvo lentitud o error
        if path == "/api/health" and code < 400 and dur_ms < SLOW_REQUEST_THRESHOLD_MS:
            return

        user_state = (scope.get("state") or {}).get("user") or {}
        lvl = "ERROR" if code >= 500 else ("WARNING" if (code >= 400 or dur_ms >= SLOW_REQUEST_THRESHOLD_MS) else "INFO")
        log_event(
            "web",
            f"{scope.get('method', 'GET')} {path} -> {code} ({dur_ms} ms)",
            level=lvl,
            event="http.request",
            req_id=req_id,
            method=scope.get("method", "GET"),
            path=path,
            status=code,
            duration_ms=dur_ms,
            user=user_state.get("username", ""),
            rol=user_state.get("rol", ""),
        )


app.add_middleware(RBACScopeASGIMiddleware)
app.add_middleware(BasicAuthASGIMiddleware)
app.add_middleware(RequestTelemetryASGIMiddleware)

# Registro modular por dominios de negocio
app.include_router(embudo_router)
app.include_router(promociones_router)
app.include_router(rentabilidad_router)
app.include_router(clientes_router)
app.include_router(comprobantes_router)
app.include_router(pricing_radar_router)
app.include_router(ml_pricing_router)
app.include_router(exportaciones_router)
app.include_router(api_velocimetro.router)
app.include_router(consulta_item_router)
app.include_router(ordenes_compra_router)
app.include_router(transito_almacenes_router)
app.include_router(api_admin.router)
app.include_router(api_auth.router)
app.include_router(api_pulso_bot.router)


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/sw.js")
def service_worker():
    sw_path = os.path.join(STATIC_DIR, "sw.js")
    if not os.path.exists(sw_path):
        return Response(content="", status_code=404, media_type="application/javascript")
    with open(sw_path, "r", encoding="utf-8") as fh:
        content = fh.read()
    return Response(
        content=content,
        media_type="application/javascript",
        headers={
            "Cache-Control": "no-cache",
            "Service-Worker-Allowed": "/",
        },
    )


@app.get("/api/health")
def api_health():
    sync_info = get_sync_status_summary(limit_runs=1)
    return {
        "ok": True,
        "architecture": "analytical-engine-v3",
        "frontend": "jinja-partials-hashed-v4",
        "observability": "structured-logs-v5",
        "uptime_sec": int(time.time() - _STARTED_AT),
        "db_cache_exists": os.path.exists(settings.db_cache),
        "db_config_exists": os.path.exists(settings.db_config),
        "external_etl_worker": settings.external_etl_worker,
        "worker_online": sync_info.get("worker_online", False),
        "last_sync_version": sync_info.get("last_sync_version", 0),
        "last_embudo_ok_at": sync_info.get("last_embudo_ok_at"),
    }


@app.get("/api/health/deep")
def api_health_deep(
    check_erp: int = 0,
    _user: dict = Depends(require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL")),
):
    erp_status = {"checked": False, "ok": None, "latency_ms": None, "error": None}
    if check_erp:
        erp_status["checked"] = True
        t0 = time.perf_counter()
        try:
            from app_embudo.integrations.spring_erp import spring_erp_cursor

            with spring_erp_cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
            erp_status["ok"] = True
            erp_status["latency_ms"] = int((time.perf_counter() - t0) * 1000)
        except Exception as exc:
            erp_status["ok"] = False
            erp_status["latency_ms"] = int((time.perf_counter() - t0) * 1000)
            erp_status["error"] = str(exc)

    return {
        "ok": True,
        "uptime_sec": int(time.time() - _STARTED_AT),
        "sync": get_sync_status_summary(limit_runs=10),
        "data_engine": get_analytical_engine_diagnostics(),
        "ram_cache": get_ram_cache_stats(),
        "spring_erp": erp_status,
    }


def _obtener_ip_lan():
    hostname = socket.gethostname()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("172.16.70.51", 1433))
        return s.getsockname()[0], hostname
    except Exception:
        return socket.gethostbyname(hostname), hostname
    finally:
        s.close()


if __name__ == "__main__":
    print("Precargando datos en memoria RAM...")
    try:
        pack_init = cargar_periodo_en_memoria()
        if pack_init:
            print(f"Cache RAM listo para periodo {pack_init['periodo']} ({len(pack_init['periodos_mes'])} meses).")

            def _precargar_otros_periodos(periodos):
                for p in periodos[1:6]:
                    try:
                        cargar_periodo_en_memoria(p)
                    except Exception:
                        pass

            threading.Thread(
                target=_precargar_otros_periodos,
                args=(pack_init["periodos_mes"],),
                daemon=True,
            ).start()
    except Exception as exc:
        print(f"Aviso precarga RAM: {exc}")

    ip_lan, hostname = _obtener_ip_lan()
    print(f"Local:             http://127.0.0.1:{settings.port}")
    print(f"Compartir (IP):    http://{ip_lan}:{settings.port}")
    print(f"Compartir (Host):  http://{hostname}:{settings.port}")
    uvicorn.run(app, host="0.0.0.0", port=settings.port, log_level="warning")
