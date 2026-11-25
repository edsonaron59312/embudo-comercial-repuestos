import base64
import hmac
import os
import socket
import threading
import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from app_embudo.routers import api_admin, api_auth, api_dashboard, api_velocimetro

from app_embudo.config import DASH_PWD, DASH_USER, PORT
from app_embudo.core.data_loader import cargar_periodo_en_memoria
from app_embudo.core.db import init_config_db
from app_embudo.core.automation import start_automation_worker

APP_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(APP_DIR, "templates")
STATIC_DIR = os.path.join(APP_DIR, "static")

os.makedirs(TEMPLATES_DIR, exist_ok=True)
os.makedirs(os.path.join(STATIC_DIR, "js"), exist_ok=True)
os.makedirs(os.path.join(STATIC_DIR, "css"), exist_ok=True)

init_config_db()
start_automation_worker()

app = FastAPI(title="Embudo Comercial Repuestos - Spring ERP", docs_url="/api/docs")
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
templates = Jinja2Templates(directory=TEMPLATES_DIR)


class BasicAuthASGIMiddleware:
    def __init__(self, app):
        self.app = app
    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or not DASH_USER or not DASH_PWD:
            await self.app(scope, receive, send)
            return
        headers = {k.lower(): v for k, v in scope.get('headers', [])}
        auth = headers.get(b'authorization', b'').decode('latin-1')
        if auth.startswith('Basic '):
            try:
                decoded = base64.b64decode(auth[6:]).decode('utf-8')
                user, pwd = decoded.split(':', 1)
                if hmac.compare_digest(user, DASH_USER) and hmac.compare_digest(pwd, DASH_PWD):
                    await self.app(scope, receive, send)
                    return
            except Exception:
                pass
        resp = Response(content='Acceso restringido. Ingresa tus credenciales.', status_code=401, headers={'WWW-Authenticate': 'Basic realm=EmbudoComercial'})
        await resp(scope, receive, send)

app.add_middleware(BasicAuthASGIMiddleware)


app.include_router(api_dashboard.router)
app.include_router(api_admin.router)
app.include_router(api_auth.router)
app.include_router(api_velocimetro.router)


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")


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
            threading.Thread(target=_precargar_otros_periodos, args=(pack_init["periodos_mes"],), daemon=True).start()
    except Exception as exc:
        print(f"Aviso precarga RAM: {exc}")

    ip_lan, hostname = _obtener_ip_lan()
    print(f"Local:             http://127.0.0.1:{PORT}")
    print(f"Compartir (IP):    http://{ip_lan}:{PORT}")
    print(f"Compartir (Host):  http://{hostname}:{PORT}")
    uvicorn.run(app, host="0.0.0.0", port=PORT, log_level="warning")
