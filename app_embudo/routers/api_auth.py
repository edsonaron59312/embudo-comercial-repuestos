import os
import secrets
import sqlite3
import threading
import time
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response

from app_embudo.core.db import get_config_conn
from app_embudo.core.logging_config import log_event
from app_embudo.core.security import (
    check_login_rate_limit,
    clear_login_failures,
    extract_token_from_headers_and_cookies,
    get_current_user,
    hash_password_compat,
    record_login_failure,
    require_editar_admin,
    sign_token,
    verify_password,
    verify_token,
)
from app_embudo.core.settings import settings

router = APIRouter(prefix="/api/auth", tags=["auth"])

PERMISOS_POR_ROL = {
    "ADMIN_MAESTRO": {
        "vistas": ["general", "velocimetros", "rentabilidad", "clientes", "control15d", "historico", "calendario", "cotizaciones", "promociones", "admin"],
        "ver_margen": True,
        "ver_costos": True,
        "exportar": True,
        "editar_admin": True,
    },
    "GERENCIA_REPUESTOS": {
        "vistas": ["general", "velocimetros", "rentabilidad", "clientes", "control15d", "historico", "calendario", "cotizaciones", "promociones"],
        "ver_margen": True,
        "ver_costos": True,
        "exportar": True,
        "editar_admin": False,
    },
    "JEFE_COMERCIAL": {
        "vistas": ["general", "velocimetros", "rentabilidad", "clientes", "control15d", "historico", "calendario", "cotizaciones"],
        "ver_margen": True,
        "ver_costos": True,
        "exportar": True,
        "editar_admin": False,
    },
    "JEFE_ZONA": {
        "vistas": ["general", "velocimetros", "rentabilidad", "clientes", "control15d", "historico", "calendario", "cotizaciones"],
        "ver_margen": True,
        "ver_costos": False,
        "exportar": True,
        "editar_admin": False,
    },
    "JEFE_ABASTECIMIENTO": {
        "vistas": ["general", "cotizaciones", "promociones", "historico"],
        "ver_margen": False,
        "ver_costos": True,
        "exportar": True,
        "editar_admin": False,
    },
    "ASESOR": {
        "vistas": ["general", "velocimetros", "cotizaciones", "calendario"],
        "ver_margen": True,
        "ver_costos": False,
        "exportar": False,
        "editar_admin": False,
    },
}


def init_users_db():
    conn = get_config_conn()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS usuarios_sistema (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                nombre_completo TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                rol TEXT NOT NULL,
                ubi_scope TEXT DEFAULT '',
                cod_asesor TEXT DEFAULT '',
                activo INTEGER NOT NULL DEFAULT 1
            )
            """
        )
        cur = conn.execute("SELECT COUNT(*) FROM usuarios_sistema")
        if cur.fetchone()[0] == 0:
            init_pwd = os.getenv("ADMIN_INIT_PASSWORD", "").strip()
            generated = False
            if not init_pwd:
                init_pwd = secrets.token_urlsafe(12)
                generated = True
            conn.execute(
                """
                INSERT INTO usuarios_sistema
                (username, nombre_completo, password_hash, rol, ubi_scope, cod_asesor, activo)
                VALUES (?, ?, ?, 'ADMIN_MAESTRO', 'TODAS', '', 1)
                """,
                ("edson.admin", "Edson Velasquez (Admin Maestro)", hash_password_compat(init_pwd)),
            )
            conn.commit()
            if generated:
                print(
                    f"[SECURITY] Tabla usuarios_sistema vacia. Usuario 'edson.admin' inicializado con clave temporal: {init_pwd}"
                )
        else:
            conn.commit()
    finally:
        conn.close()


def _get_current_user(
    authorization: str = Header(default=""),
    cookie: Optional[str] = Header(default=None),
) -> dict:
    """Compatibilidad con endpoints que invocan _get_current_user(authorization) directamente."""
    cookie_hdr = cookie if isinstance(cookie, str) else ""
    token = extract_token_from_headers_and_cookies(authorization, cookie_hdr)
    if not token:
        raise HTTPException(status_code=401, detail="Token requerido")
    return verify_token(token)


def _is_https_request(request: Request) -> bool:
    proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "").lower()
    return "https" in proto or bool(request.headers.get("cf-connecting-ip"))


@router.post("/login")
def login(payload: dict, request: Request, response: Response):
    headers_lower = {k.lower(): v for k, v in request.headers.items()}
    client_host = request.client.host if request.client else ""
    ip, _ = _extraer_ip_y_origen(headers_lower, client_host)

    check_login_rate_limit(ip)

    username = str(payload.get("username") or "").strip().lower()
    password = str(payload.get("password") or "")

    conn = get_config_conn()
    try:
        row = conn.execute(
            "SELECT * FROM usuarios_sistema WHERE lower(username) = ? AND activo = 1",
            (username,),
        ).fetchone()
    finally:
        conn.close()

    if not row or not verify_password(password, row["password_hash"]):
        record_login_failure(ip)
        log_event("web", "Intento de inicio de sesion fallido", level="WARNING", event="auth.login_failed", username=username, ip=ip)
        raise HTTPException(status_code=401, detail="Usuario o contrasena incorrectos")

    clear_login_failures(ip)

    rol = row["rol"]
    user_data = {
        "id": row["id"],
        "username": row["username"],
        "nombre": row["nombre_completo"],
        "rol": rol,
        "ubi_scope": row["ubi_scope"] or "",
        "cod_asesor": row["cod_asesor"] or "",
        "permisos": PERMISOS_POR_ROL.get(rol, PERMISOS_POR_ROL["ASESOR"]),
    }
    token = sign_token(user_data)
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        max_age=settings.token_ttl_sec,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        path="/",
    )
    registrar_actividad_request(user_data, request, path_override="/api/auth/login")
    log_event("web", "Inicio de sesion exitoso", event="auth.login_ok", username=row["username"], rol=rol, ip=ip)
    return {"ok": True, "token": token, "user": user_data}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(key=settings.cookie_name, path="/")
    return {"ok": True}


@router.get("/me")
def get_me(user: dict = Depends(get_current_user)):
    # [RBAC_REFRESH_ME]
    u_out = dict(user)
    rol_u = str(u_out.get('rol') or '').strip().upper()
    if rol_u in PERMISOS_POR_ROL:
        u_out['permisos'] = dict(PERMISOS_POR_ROL[rol_u])
    return {'ok': True, 'user': u_out}

@router.get("/usuarios")
def listar_usuarios(_user: dict = Depends(require_editar_admin)):
    conn = get_config_conn()
    try:
        rows = conn.execute(
            "SELECT id, username, nombre_completo, rol, ubi_scope, cod_asesor, activo FROM usuarios_sistema ORDER BY id ASC"
        ).fetchall()
    finally:
        conn.close()
    return {"ok": True, "items": [dict(r) for r in rows]}


@router.post("/usuarios")
def crear_usuario(payload: dict, _user: dict = Depends(require_editar_admin)):
    username = str(payload.get("username") or "").strip().lower()
    nombre = str(payload.get("nombre_completo") or "").strip()
    password = str(payload.get("password") or "").strip()
    rol = str(payload.get("rol") or "ASESOR").strip().upper()
    ubi_scope = str(payload.get("ubi_scope") or "").strip().upper()
    cod_asesor = str(payload.get("cod_asesor") or "").strip()

    if not username or not nombre or not password or rol not in PERMISOS_POR_ROL:
        raise HTTPException(status_code=400, detail="Datos incompletos o rol invalido")
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="La contrasena debe tener al menos 8 caracteres")

    conn = get_config_conn()
    try:
        conn.execute(
            """
            INSERT INTO usuarios_sistema (username, nombre_completo, password_hash, rol, ubi_scope, cod_asesor, activo)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            """,
            (username, nombre, hash_password_compat(password), rol, ubi_scope, cod_asesor),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="El nombre de usuario ya existe")
    finally:
        conn.close()
    return {"ok": True, "mensaje": f"Usuario {username} creado con rol {rol}."}


@router.post("/usuarios/{user_id}/toggle")
def toggle_usuario(user_id: int, user: dict = Depends(require_editar_admin)):
    if user.get("id") == user_id:
        raise HTTPException(status_code=400, detail="No puedes desactivar tu propio usuario")
    conn = get_config_conn()
    try:
        conn.execute(
            "UPDATE usuarios_sistema SET activo = CASE WHEN activo = 1 THEN 0 ELSE 1 END WHERE id = ?",
            (user_id,),
        )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "mensaje": "Estado de usuario actualizado."}


# ==============================================================================
# MONITOR DE SESIONES ACTIVAS (USUARIO + IP REAL + DISPOSITIVO)
# ==============================================================================
_SESIONES_LOCK = threading.Lock()
_SESIONES_ACTIVAS = {}
_VENTANA_ONLINE_SEG = 300  # 5 minutos


def _parse_user_agent(ua: str) -> str:
    u = str(ua or "")
    if not u:
        return "Desconocido"
    ul = u.lower()
    if "android" in ul:
        so = "Android"
    elif "iphone" in ul or "ipad" in ul:
        so = "iOS"
    elif "windows" in ul:
        so = "Windows"
    elif "mac os" in ul or "macintosh" in ul:
        so = "macOS"
    elif "linux" in ul:
        so = "Linux"
    else:
        so = "Otro"

    if "edg/" in ul:
        nav = "Edge"
    elif "opr/" in ul or "opera" in ul:
        nav = "Opera"
    elif "chrome/" in ul:
        nav = "Chrome"
    elif "firefox/" in ul:
        nav = "Firefox"
    elif "safari/" in ul:
        nav = "Safari"
    else:
        nav = "Navegador"
    return f"{so} / {nav}"


def _etiquetar_modulo(path: str) -> str:
    p = str(path or "").lower()
    if "comprobantes-electronicos" in p:
        return "Listado Comprobantes"
    if "factura_pdf" in p:
        return "Descarga PDF"
    if "alertas-facturacion" in p:
        return "Alertas Facturacion"
    if "radar_margen" in p or "radar_preventivo" in p:
        return "Radar Pricing"
    if "clientes" in p:
        return "Clientes y Pareto"
    if "historico" in p:
        return "Evolucion Historica"
    if "promociones" in p:
        return "Promociones"
    if "velocimetro" in p or "metas" in p:
        return "Metas y Rentabilidad"
    if "exportar" in p:
        return "Exportacion Excel"
    if "/api/admin" in p:
        return "Administrador"
    if "/api/auth/login" in p:
        return "Inicio de Sesion"
    if "/api/dashboard" in p:
        return "Tablero General"
    return path or "General"


def _extraer_ip_y_origen(headers_lower: dict, client_host: str = ""):
    cf_ip = str(headers_lower.get("cf-connecting-ip") or "").strip()
    if cf_ip:
        return cf_ip, "Cloudflare"
    xff = str(headers_lower.get("x-forwarded-for") or "").strip()
    if xff:
        return xff.split(",")[0].strip(), "Proxy/Tunel"
    xri = str(headers_lower.get("x-real-ip") or "").strip()
    if xri:
        return xri, "Proxy/Tunel"
    ip_local = str(client_host or "desconocida").strip()
    return ip_local, "Red Local"


def registrar_actividad_sesion(user: dict, ip: str, origen: str = "Red Local", user_agent: str = "", path: str = ""):
    if not isinstance(user, dict):
        return
    username = str(user.get("username") or user.get("usuario") or user.get("sub") or "desconocido").strip()
    nombre = str(user.get("nombre") or user.get("nombre_completo") or username).strip()
    rol = str(user.get("rol") or user.get("role") or "USUARIO").strip()
    ahora = time.time()
    clave = f"{username}|{ip}"
    es_poll_monitor = "sesiones-activas" in str(path or "").lower()

    with _SESIONES_LOCK:
        prev = _SESIONES_ACTIVAS.get(clave)
        if prev is None:
            _SESIONES_ACTIVAS[clave] = {
                "username": username,
                "nombre": nombre,
                "rol": rol,
                "ip": ip,
                "origen": origen,
                "dispositivo": _parse_user_agent(user_agent),
                "primer_ingreso_ts": ahora,
                "ultima_actividad_ts": ahora,
                "ultimo_modulo": _etiquetar_modulo(path),
                "hits": 1,
            }
        else:
            prev["nombre"] = nombre or prev["nombre"]
            prev["rol"] = rol or prev["rol"]
            prev["origen"] = origen or prev["origen"]
            if user_agent:
                prev["dispositivo"] = _parse_user_agent(user_agent)
            prev["ultima_actividad_ts"] = ahora
            if path and not es_poll_monitor:
                prev["ultimo_modulo"] = _etiquetar_modulo(path)
                prev["hits"] = int(prev.get("hits", 0)) + 1


def registrar_actividad_desde_scope(user: dict, scope: dict):
    raw_headers = scope.get("headers") or []
    headers_lower = {
        k.decode("latin-1").lower(): v.decode("latin-1")
        for k, v in raw_headers
    }
    client_host = (scope.get("client") or ("", 0))[0]
    ip, origen = _extraer_ip_y_origen(headers_lower, client_host)
    ua = headers_lower.get("user-agent", "")
    path = scope.get("path", "")
    registrar_actividad_sesion(user, ip=ip, origen=origen, user_agent=ua, path=path)


def registrar_actividad_request(user: dict, request: Request, path_override: str = ""):
    headers_lower = {k.lower(): v for k, v in request.headers.items()}
    client_host = request.client.host if request.client else ""
    ip, origen = _extraer_ip_y_origen(headers_lower, client_host)
    ua = headers_lower.get("user-agent", "")
    path = path_override or str(request.url.path)
    registrar_actividad_sesion(user, ip=ip, origen=origen, user_agent=ua, path=path)


@router.get("/sesiones-activas")
def obtener_sesiones_activas(user: dict = Depends(get_current_user)):
    from datetime import datetime

    rol_u = str(user.get("rol") or user.get("role") or "").upper()
    if "ADMIN" not in rol_u:
        raise HTTPException(status_code=403, detail="Solo administradores pueden ver sesiones activas")

    ahora = time.time()
    lista = []
    ips_online = set()
    total_online = 0

    with _SESIONES_LOCK:
        expiradas = [k for k, v in _SESIONES_ACTIVAS.items() if (ahora - v["ultima_actividad_ts"]) > 86400]
        for k in expiradas:
            del _SESIONES_ACTIVAS[k]

        for v in _SESIONES_ACTIVAS.values():
            diff_seg = max(0, int(ahora - v["ultima_actividad_ts"]))
            en_linea = diff_seg <= _VENTANA_ONLINE_SEG
            if en_linea:
                total_online += 1
                ips_online.add(v["ip"])
            lista.append({
                "username": v["username"],
                "nombre": v["nombre"],
                "rol": v["rol"],
                "ip": v["ip"],
                "origen": v["origen"],
                "dispositivo": v["dispositivo"],
                "en_linea": en_linea,
                "hace_segundos": diff_seg,
                "primer_ingreso": datetime.fromtimestamp(v["primer_ingreso_ts"]).strftime("%Y-%m-%d %H:%M:%S"),
                "ultima_actividad": datetime.fromtimestamp(v["ultima_actividad_ts"]).strftime("%H:%M:%S"),
                "ultimo_modulo": v["ultimo_modulo"],
                "hits": v["hits"],
            })

    lista.sort(key=lambda x: (not x["en_linea"], x["hace_segundos"]))
    return {
        "total_online": total_online,
        "total_sesiones": len(lista),
        "ips_online": len(ips_online),
        "ventana_minutos": int(_VENTANA_ONLINE_SEG // 60),
        "sesiones": lista,
    }
