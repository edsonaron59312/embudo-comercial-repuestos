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

CATALOGO_MODULOS = [
    {"key": "general", "nav_id": "nav-general", "nombre": "Tablero General", "grupo": "Análisis Comercial", "descripcion": "Embudo comercial consolidado, KPIs y resumen diario.", "orden": 10},
    {"key": "calendario", "nav_id": "nav-calendario", "nombre": "Calendario y Horas", "grupo": "Análisis Comercial", "descripcion": "Calendario operativo y matrices de actividad por hora.", "orden": 20},
    {"key": "velocimetros", "nav_id": "nav-velocimetros", "nombre": "Metas y Rentabilidad", "grupo": "Análisis Comercial", "descripcion": "Velocímetros de cumplimiento por zona y asesor.", "orden": 30},
    {"key": "rentabilidad", "nav_id": "nav-rentabilidad", "nombre": "Rentabilidad y Margen", "grupo": "Análisis Comercial", "descripcion": "Vista detallada de márgenes y rentabilidad.", "orden": 40},
    {"key": "margen_clientes", "nav_id": "nav-margen-clientes", "nombre": "Margen por Cliente", "grupo": "Análisis Comercial", "descripcion": "Auditoría de clientes con margen bajo por asesor, facturas amarradas y repuestos.", "orden": 45},
    {"key": "clientes", "nav_id": "nav-clientes", "nombre": "Clientes y Pareto", "grupo": "Análisis Comercial", "descripcion": "Análisis Pareto ABC, retención y cartera de clientes.", "orden": 50},
    {"key": "control15d", "nav_id": "nav-estado15d", "nombre": "Control 15d y Balas", "grupo": "Análisis Comercial", "descripcion": "Seguimiento de avance a 15 días y gráficos de balas.", "orden": 60},
    {"key": "historico", "nav_id": "nav-historico", "nombre": "Evolución Histórica", "grupo": "Análisis Comercial", "descripcion": "Comparativo histórico mensual y evolución diaria.", "orden": 70},
    {"key": "cotizaciones", "nav_id": "nav-cotizaciones", "nombre": "Cotizaciones (Doc)", "grupo": "Análisis Comercial", "descripcion": "Visor de documentos de cotización y conciliación.", "orden": 80},
    {"key": "comprobantes", "nav_id": "nav-comprobantes", "nombre": "Listado de Comprobantes", "grupo": "Análisis Comercial", "descripcion": "Comprobantes electrónicos emitidos y descarga PDF.", "orden": 90},
    {"key": "almacen", "nav_id": "nav-almacen", "nombre": "Evolutivo Almacén", "grupo": "Operaciones y Stock", "descripcion": "Seguimiento de ventas almacén (2025 vs 2026) y facturación USD.", "orden": 100},
    {"key": "salidas_diarias", "nav_id": "nav-salidas-diarias", "nombre": "Salidas y Ventas Diarias", "grupo": "Operaciones y Stock", "descripcion": "Detalle diario de repuestos (Mostrador, Taller, PDI, Siniestros) con descarga Excel.", "orden": 105},
    {"key": "consulta_stock", "nav_id": "nav-consulta-stock", "nombre": "Stock y Precio (Live)", "grupo": "Operaciones y Stock", "descripcion": "Consulta de stock multialmacén y precios en vivo.", "orden": 110},
    {"key": "transito_almacenes", "nav_id": "nav-transito-almacenes", "nombre": "Tránsito Almacenes", "grupo": "Operaciones y Stock", "descripcion": "Traslados entre sedes (RQ, TIE, TII).", "orden": 120},
    {"key": "ordenes_compra", "nav_id": "nav-ordenes-compra", "nombre": "Órdenes de Compra", "grupo": "Operaciones y Stock", "descripcion": "Gestión y seguimiento de órdenes de compra.", "orden": 130},
    {"key": "promociones", "nav_id": "nav-promociones", "nombre": "Promociones / Regalos", "grupo": "Gestión y Reglas", "descripcion": "Control de campañas, obsequios y bonificaciones.", "orden": 140},
    {"key": "mlpricing", "nav_id": "nav-mlpricing", "nombre": "Precios IA y Piloto A/B", "grupo": "Gestión y Reglas", "descripcion": "Motor híbrido de elasticidad y piloto A/B en tiempo real.", "orden": 150},
    {"key": "radar_margen", "nav_id": "nav-radar-margen", "nombre": "Radar de Margen", "grupo": "Gestión y Reglas", "descripcion": "Alertas de margen bajo y auditoría de pricing.", "orden": 160},
    {"key": "equivalencias_ml", "nav_id": "nav-equivalencias-ml", "nombre": "Equivalencias IA (SKUs)", "grupo": "Gestión y Reglas", "descripcion": "Homologación y equivalencias para pricing inteligente.", "orden": 170},
    {"key": "admin", "nav_id": "nav-admin", "nombre": "Administrador de Reglas", "grupo": "Administración", "descripcion": "Reglas de exclusión, sesiones activas y logs del sistema.", "orden": 180},
    {"key": "roles_cuentas", "nav_id": "nav-roles-cuentas", "nombre": "Roles y Cuentas", "grupo": "Administración", "descripcion": "Gestión separada de cuentas, roles, módulos y permisos.", "orden": 190},
    {"key": "admin_almacenes", "nav_id": "nav-admin-almacenes", "nombre": "Mapa Almacenes (Admin)", "grupo": "Administración", "descripcion": "Configuración y mantenimiento de almacenes.", "orden": 200},
    {"key": "admin_insumos", "nav_id": "nav-admin-insumos", "nombre": "Insumos y Logística (Admin)", "grupo": "Administración", "descripcion": "Configuración de insumos y logística.", "orden": 210},
    {"key": "admin_precios_mg", "nav_id": "nav-admin-precios-mg", "nombre": "Auditoría Precios y Mg (Admin)", "grupo": "Administración", "descripcion": "Auditoría de listas de precios, márgenes negativos y kardex.", "orden": 220},
    {"key": "admin_metas_anual", "nav_id": "nav-admin-metas-anual", "nombre": "Metas Anuales (2026-2027)", "grupo": "Administración", "descripcion": "Gestión de metas anuales y matriz 12M por zona y asesor.", "orden": 230},
]

_MODULOS_BY_KEY = {m["key"]: m for m in CATALOGO_MODULOS}

_ROLES_META_DEFAULT = {
    "ADMIN_MAESTRO": ("Admin Maestro", "Acceso total al sistema, reglas, roles y cuentas.", 1),
    "GERENCIA_REPUESTOS": ("Gerencia de Repuestos", "Supervisión comercial, márgenes, costos y pricing IA.", 1),
    "JEFE_COMERCIAL": ("Jefe Comercial", "Gestión comercial, costos, stock y tránsito.", 1),
    "JEFE_ZONA": ("Jefe de Zona", "Seguimiento por zona asignada (sin ver costos).", 1),
    "JEFE_ABASTECIMIENTO": ("Jefe de Abastecimiento", "Control de stock, tránsito, órdenes y costos.", 1),
    "ASESOR": ("Asesor Comercial", "Vista personal de ventas, metas y cotizaciones.", 1),
    "ALMACEN": ("Almacén", "Acceso exclusivo a módulos operativos de almacén.", 1),
}

PERMISOS_POR_ROL = {
    "ADMIN_MAESTRO": {
        "vistas": [m["key"] for m in CATALOGO_MODULOS],
        "ver_margen": True,
        "ver_costos": True,
        "exportar": True,
        "editar_admin": True,
    },
    "GERENCIA_REPUESTOS": {
        "vistas": ["general", "velocimetros", "rentabilidad", "margen_clientes", "clientes", "control15d", "historico", "calendario", "cotizaciones", "comprobantes", "promociones", "mlpricing", "radar_margen", "salidas_diarias", "consulta_stock", "transito_almacenes", "ordenes_compra"],
        "ver_margen": True,
        "ver_costos": True,
        "exportar": True,
        "editar_admin": False,
    },
    "JEFE_COMERCIAL": {
        "vistas": ["general", "velocimetros", "rentabilidad", "margen_clientes", "clientes", "control15d", "historico", "calendario", "cotizaciones", "comprobantes", "salidas_diarias", "consulta_stock", "transito_almacenes", "ordenes_compra"],
        "ver_margen": True,
        "ver_costos": True,
        "exportar": True,
        "editar_admin": False,
    },
    "JEFE_ZONA": {
        "vistas": ["general", "velocimetros", "rentabilidad", "clientes", "control15d", "historico", "calendario", "cotizaciones", "comprobantes"],
        "ver_margen": True,
        "ver_costos": False,
        "exportar": True,
        "editar_admin": False,
    },
    "JEFE_ABASTECIMIENTO": {
        "vistas": ["salidas_diarias", "transito_almacenes", "ordenes_compra", "consulta_stock", "general", "cotizaciones", "comprobantes", "promociones", "historico"],
        "ver_margen": False,
        "ver_costos": True,
        "exportar": True,
        "editar_admin": False,
    },
    "ASESOR": {
        "vistas": ["general", "velocimetros", "cotizaciones", "comprobantes", "calendario"],
        "ver_margen": True,
        "ver_costos": False,
        "exportar": False,
        "editar_admin": False,
    },
    "ALMACEN": {
        "vistas": ["almacen"],
        "ver_margen": False,
        "ver_costos": False,
        "exportar": True,
        "editar_admin": False,
    },
}


def init_rbac_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS rbac_modulos (
            modulo_key TEXT PRIMARY KEY,
            nav_id TEXT NOT NULL,
            nombre TEXT NOT NULL,
            grupo TEXT NOT NULL,
            descripcion TEXT DEFAULT '',
            orden INTEGER NOT NULL DEFAULT 100,
            activo INTEGER NOT NULL DEFAULT 1
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS rbac_roles (
            codigo TEXT PRIMARY KEY,
            nombre TEXT NOT NULL,
            descripcion TEXT DEFAULT '',
            ver_margen INTEGER NOT NULL DEFAULT 0,
            ver_costos INTEGER NOT NULL DEFAULT 0,
            exportar INTEGER NOT NULL DEFAULT 0,
            editar_admin INTEGER NOT NULL DEFAULT 0,
            es_sistema INTEGER NOT NULL DEFAULT 0,
            activo INTEGER NOT NULL DEFAULT 1
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS rbac_rol_modulos (
            rol_codigo TEXT NOT NULL,
            modulo_key TEXT NOT NULL,
            habilitado INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (rol_codigo, modulo_key)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS rbac_usuario_modulos (
            user_id INTEGER NOT NULL,
            modulo_key TEXT NOT NULL,
            modo TEXT NOT NULL CHECK (modo IN ('ALLOW', 'DENY')),
            PRIMARY KEY (user_id, modulo_key)
        )
        """
    )

    # Seed/sync catalogo de modulos (preserva el estado 'activo' si ya existe)
    for mod in CATALOGO_MODULOS:
        conn.execute(
            """
            INSERT INTO rbac_modulos (modulo_key, nav_id, nombre, grupo, descripcion, orden, activo)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            ON CONFLICT(modulo_key) DO UPDATE SET
                nav_id = excluded.nav_id,
                nombre = excluded.nombre,
                grupo = excluded.grupo,
                descripcion = excluded.descripcion,
                orden = excluded.orden
            """,
            (mod["key"], mod["nav_id"], mod["nombre"], mod["grupo"], mod["descripcion"], mod["orden"]),
        )

    # Seed roles base y sus modulos (solo si no existen, para no pisar personalizaciones)
    for rol_cod, perms in PERMISOS_POR_ROL.items():
        nombre, desc, es_sis = _ROLES_META_DEFAULT.get(rol_cod, (rol_cod, "", 0))
        cur_r = conn.execute("SELECT 1 FROM rbac_roles WHERE codigo = ?", (rol_cod,)).fetchone()
        if not cur_r:
            conn.execute(
                """
                INSERT INTO rbac_roles (codigo, nombre, descripcion, ver_margen, ver_costos, exportar, editar_admin, es_sistema, activo)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    rol_cod,
                    nombre,
                    desc,
                    1 if perms.get("ver_margen") else 0,
                    1 if perms.get("ver_costos") else 0,
                    1 if perms.get("exportar") else 0,
                    1 if perms.get("editar_admin") else 0,
                    es_sis,
                ),
            )
            vistas_set = set(perms.get("vistas") or [])
            for mod in CATALOGO_MODULOS:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO rbac_rol_modulos (rol_codigo, modulo_key, habilitado)
                    VALUES (?, ?, ?)
                    """,
                    (rol_cod, mod["key"], 1 if mod["key"] in vistas_set else 0),
                )
        else:
            # Asegurar que modulos nuevos agregados al catalogo tengan fila para roles existentes
            # Para ADMIN_MAESTRO los nuevos modulos se activan por defecto.
            default_on = 1 if rol_cod == "ADMIN_MAESTRO" else 0
            vistas_def = set(perms.get("vistas") or [])
            for mod in CATALOGO_MODULOS:
                val = 1 if (rol_cod == "ADMIN_MAESTRO" or (mod["key"] in vistas_def and mod["key"] in {"roles_cuentas", "margen_clientes", "salidas_diarias"})) else default_on
                conn.execute(
                    """
                    INSERT OR IGNORE INTO rbac_rol_modulos (rol_codigo, modulo_key, habilitado)
                    VALUES (?, ?, ?)
                    """,
                    (rol_cod, mod["key"], val),
                )
    conn.commit()


def _ensure_rbac_ready(conn: sqlite3.Connection) -> None:
    cur = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='rbac_roles'"
    ).fetchone()
    if not cur:
        init_rbac_db(conn)


def resolver_permisos_usuario(conn: sqlite3.Connection, rol: str, user_id: Optional[int] = None) -> dict:
    _ensure_rbac_ready(conn)
    rol_u = str(rol or "ASESOR").strip().upper()
    row_rol = conn.execute(
        "SELECT * FROM rbac_roles WHERE upper(codigo) = ?", (rol_u,)
    ).fetchone()

    if not row_rol:
        fallback = PERMISOS_POR_ROL.get(rol_u, PERMISOS_POR_ROL["ASESOR"])
        return {
            "vistas": list(fallback.get("vistas") or []),
            "ver_margen": bool(fallback.get("ver_margen")),
            "ver_costos": bool(fallback.get("ver_costos")),
            "exportar": bool(fallback.get("exportar")),
            "editar_admin": bool(fallback.get("editar_admin")),
            "overrides": {},
        }

    modulos_activos = {
        r["modulo_key"]
        for r in conn.execute("SELECT modulo_key FROM rbac_modulos WHERE activo = 1").fetchall()
    }
    rol_mods = {
        r["modulo_key"]
        for r in conn.execute(
            "SELECT modulo_key FROM rbac_rol_modulos WHERE upper(rol_codigo) = ? AND habilitado = 1",
            (rol_u,),
        ).fetchall()
    }

    overrides = {}
    if user_id is not None:
        for r in conn.execute(
            "SELECT modulo_key, modo FROM rbac_usuario_modulos WHERE user_id = ?", (user_id,)
        ).fetchall():
            overrides[r["modulo_key"]] = r["modo"]

    efectivas = set()
    if row_rol["activo"]:
        efectivas = {m for m in rol_mods if m in modulos_activos}
        for mk, modo in overrides.items():
            if modo == "ALLOW" and mk in modulos_activos:
                efectivas.add(mk)
            elif modo == "DENY":
                efectivas.discard(mk)

    # Guardia de seguridad: ADMIN_MAESTRO siempre conserva acceso a roles_cuentas y editar_admin
    if rol_u == "ADMIN_MAESTRO":
        efectivas.add("roles_cuentas")

    vistas_ordenadas = [m["key"] for m in CATALOGO_MODULOS if m["key"] in efectivas]
    return {
        "vistas": vistas_ordenadas,
        "ver_margen": bool(row_rol["ver_margen"]),
        "ver_costos": bool(row_rol["ver_costos"]),
        "exportar": bool(row_rol["exportar"]),
        "editar_admin": True if rol_u == "ADMIN_MAESTRO" else bool(row_rol["editar_admin"]),
        "overrides": overrides,
    }


def _normalizar_codigo_rol(raw: str) -> str:
    import re
    s = re.sub(r"[^A-Z0-9_]+", "_", str(raw or "").strip().upper())
    return re.sub(r"_+", "_", s).strip("_")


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
        init_rbac_db(conn)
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
        permisos_login = resolver_permisos_usuario(conn, row["rol"], row["id"]) if row else None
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
        "permisos": permisos_login or PERMISOS_POR_ROL.get(rol, PERMISOS_POR_ROL["ASESOR"]),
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
    # [RBAC_REFRESH_ME] - Recalcula permisos vivos desde config_negocio.db
    u_out = dict(user)
    conn = get_config_conn()
    try:
        uid = u_out.get("id")
        if uid:
            row_u = conn.execute(
                "SELECT id, username, nombre_completo, rol, ubi_scope, cod_asesor, activo FROM usuarios_sistema WHERE id = ?",
                (uid,),
            ).fetchone()
            if row_u:
                if not row_u["activo"]:
                    raise HTTPException(status_code=401, detail="Cuenta desactivada")
                u_out["rol"] = row_u["rol"]
                u_out["nombre"] = row_u["nombre_completo"]
                u_out["ubi_scope"] = row_u["ubi_scope"] or ""
                u_out["cod_asesor"] = row_u["cod_asesor"] or ""
        u_out["permisos"] = resolver_permisos_usuario(conn, u_out.get("rol"), u_out.get("id"))
    finally:
        conn.close()
    return {"ok": True, "user": u_out}


@router.get("/rbac/resumen")
def obtener_resumen_rbac(_user: dict = Depends(require_editar_admin)):
    conn = get_config_conn()
    try:
        _ensure_rbac_ready(conn)
        mod_rows = conn.execute(
            "SELECT modulo_key, nav_id, nombre, grupo, descripcion, orden, activo FROM rbac_modulos ORDER BY orden ASC, nombre ASC"
        ).fetchall()
        rol_rows = conn.execute(
            "SELECT codigo, nombre, descripcion, ver_margen, ver_costos, exportar, editar_admin, es_sistema, activo FROM rbac_roles ORDER BY es_sistema DESC, codigo ASC"
        ).fetchall()
        rm_rows = conn.execute(
            "SELECT rol_codigo, modulo_key, habilitado FROM rbac_rol_modulos"
        ).fetchall()
        u_rows = conn.execute(
            "SELECT id, username, nombre_completo, rol, ubi_scope, cod_asesor, activo FROM usuarios_sistema ORDER BY id ASC"
        ).fetchall()
        um_rows = conn.execute(
            "SELECT user_id, modulo_key, modo FROM rbac_usuario_modulos"
        ).fetchall()

        rol_mods_map = {}
        mod_role_count = {}
        for r in rm_rows:
            if r["habilitado"]:
                rol_mods_map.setdefault(r["rol_codigo"], []).append(r["modulo_key"])
                mod_role_count[r["modulo_key"]] = mod_role_count.get(r["modulo_key"], 0) + 1

        user_count_by_rol = {}
        for u in u_rows:
            rc = str(u["rol"] or "").upper()
            user_count_by_rol[rc] = user_count_by_rol.get(rc, 0) + 1

        user_overrides_map = {}
        for r in um_rows:
            user_overrides_map.setdefault(r["user_id"], {})[r["modulo_key"]] = r["modo"]

        modulos = [
            {
                "key": m["modulo_key"],
                "nav_id": m["nav_id"],
                "nombre": m["nombre"],
                "grupo": m["grupo"],
                "descripcion": m["descripcion"],
                "orden": m["orden"],
                "activo": bool(m["activo"]),
                "roles_con_acceso": mod_role_count.get(m["modulo_key"], 0),
            }
            for m in mod_rows
        ]
        modulos_orden = [m["key"] for m in modulos]
        orden_idx = {k: i for i, k in enumerate(modulos_orden)}

        roles = [
            {
                "codigo": r["codigo"],
                "nombre": r["nombre"],
                "descripcion": r["descripcion"],
                "ver_margen": bool(r["ver_margen"]),
                "ver_costos": bool(r["ver_costos"]),
                "exportar": bool(r["exportar"]),
                "editar_admin": bool(r["editar_admin"]),
                "es_sistema": bool(r["es_sistema"]),
                "activo": bool(r["activo"]),
                "usuarios_count": user_count_by_rol.get(str(r["codigo"]).upper(), 0),
                "modulos": sorted(rol_mods_map.get(r["codigo"], []), key=lambda k: orden_idx.get(k, 999)),
            }
            for r in rol_rows
        ]

        usuarios = []
        for u in u_rows:
            perms = resolver_permisos_usuario(conn, u["rol"], u["id"])
            usuarios.append(
                {
                    "id": u["id"],
                    "username": u["username"],
                    "nombre_completo": u["nombre_completo"],
                    "rol": u["rol"],
                    "ubi_scope": u["ubi_scope"] or "",
                    "cod_asesor": u["cod_asesor"] or "",
                    "activo": bool(u["activo"]),
                    "overrides": user_overrides_map.get(u["id"], {}),
                    "modulos_efectivos": perms["vistas"],
                }
            )

        return {"ok": True, "modulos": modulos, "roles": roles, "usuarios": usuarios}
    finally:
        conn.close()


@router.post("/roles")
def crear_rol(payload: dict, _user: dict = Depends(require_editar_admin)):
    codigo = _normalizar_codigo_rol(payload.get("codigo") or payload.get("nombre") or "")
    nombre = str(payload.get("nombre") or codigo).strip()
    descripcion = str(payload.get("descripcion") or "").strip()
    ver_margen = 1 if payload.get("ver_margen") else 0
    ver_costos = 1 if payload.get("ver_costos") else 0
    exportar = 1 if payload.get("exportar") else 0
    editar_admin = 1 if payload.get("editar_admin") else 0
    modulos_req = set(payload.get("modulos") or [])

    if not codigo or len(codigo) < 2:
        raise HTTPException(status_code=400, detail="Codigo de rol invalido (minimo 2 caracteres)")

    conn = get_config_conn()
    try:
        _ensure_rbac_ready(conn)
        conn.execute(
            """
            INSERT INTO rbac_roles (codigo, nombre, descripcion, ver_margen, ver_costos, exportar, editar_admin, es_sistema, activo)
            VALUES (?, ?, ?, ?, ?, ?, ?, 0, 1)
            """,
            (codigo, nombre, descripcion, ver_margen, ver_costos, exportar, editar_admin),
        )
        for mod in CATALOGO_MODULOS:
            conn.execute(
                "INSERT OR REPLACE INTO rbac_rol_modulos (rol_codigo, modulo_key, habilitado) VALUES (?, ?, ?)",
                (codigo, mod["key"], 1 if mod["key"] in modulos_req else 0),
            )
        conn.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail=f"El rol {codigo} ya existe")
    finally:
        conn.close()
    return {"ok": True, "codigo": codigo, "mensaje": f"Rol {codigo} creado correctamente."}


@router.put("/roles/{rol_codigo}")
def actualizar_rol(rol_codigo: str, payload: dict, _user: dict = Depends(require_editar_admin)):
    cod = str(rol_codigo or "").strip().upper()
    conn = get_config_conn()
    try:
        _ensure_rbac_ready(conn)
        row = conn.execute("SELECT * FROM rbac_roles WHERE upper(codigo) = ?", (cod,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Rol no encontrado")

        nombre = str(payload.get("nombre") if payload.get("nombre") is not None else row["nombre"]).strip()
        descripcion = str(payload.get("descripcion") if payload.get("descripcion") is not None else row["descripcion"]).strip()
        ver_margen = 1 if (payload["ver_margen"] if "ver_margen" in payload else row["ver_margen"]) else 0
        ver_costos = 1 if (payload["ver_costos"] if "ver_costos" in payload else row["ver_costos"]) else 0
        exportar = 1 if (payload["exportar"] if "exportar" in payload else row["exportar"]) else 0
        editar_admin = 1 if cod == "ADMIN_MAESTRO" else (1 if (payload["editar_admin"] if "editar_admin" in payload else row["editar_admin"]) else 0)
        activo = 1 if cod == "ADMIN_MAESTRO" else (1 if (payload["activo"] if "activo" in payload else row["activo"]) else 0)

        conn.execute(
            """
            UPDATE rbac_roles
            SET nombre = ?, descripcion = ?, ver_margen = ?, ver_costos = ?, exportar = ?, editar_admin = ?, activo = ?
            WHERE upper(codigo) = ?
            """,
            (nombre, descripcion, ver_margen, ver_costos, exportar, editar_admin, activo, cod),
        )

        if "modulos" in payload and isinstance(payload["modulos"], list):
            modulos_req = set(payload["modulos"])
            if cod == "ADMIN_MAESTRO":
                modulos_req.add("roles_cuentas")
            for mod in CATALOGO_MODULOS:
                conn.execute(
                    "INSERT OR REPLACE INTO rbac_rol_modulos (rol_codigo, modulo_key, habilitado) VALUES (?, ?, ?)",
                    (row["codigo"], mod["key"], 1 if mod["key"] in modulos_req else 0),
                )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "mensaje": f"Rol {cod} actualizado."}


@router.put("/roles/{rol_codigo}/modulos")
def actualizar_modulos_rol(rol_codigo: str, payload: dict, _user: dict = Depends(require_editar_admin)):
    cod = str(rol_codigo or "").strip().upper()
    conn = get_config_conn()
    try:
        _ensure_rbac_ready(conn)
        row = conn.execute("SELECT codigo FROM rbac_roles WHERE upper(codigo) = ?", (cod,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Rol no encontrado")

        if "modulo_key" in payload:
            mk = str(payload.get("modulo_key") or "").strip()
            if mk not in _MODULOS_BY_KEY:
                raise HTTPException(status_code=400, detail="Modulo invalido")
            hab = 1 if payload.get("habilitado") else 0
            if cod == "ADMIN_MAESTRO" and mk == "roles_cuentas" and not hab:
                raise HTTPException(status_code=400, detail="No puedes quitar 'Roles y Cuentas' del rol ADMIN_MAESTRO")
            conn.execute(
                "INSERT OR REPLACE INTO rbac_rol_modulos (rol_codigo, modulo_key, habilitado) VALUES (?, ?, ?)",
                (row["codigo"], mk, hab),
            )
        elif isinstance(payload.get("modulos"), list):
            modulos_req = set(payload["modulos"])
            if cod == "ADMIN_MAESTRO":
                modulos_req.add("roles_cuentas")
            for mod in CATALOGO_MODULOS:
                conn.execute(
                    "INSERT OR REPLACE INTO rbac_rol_modulos (rol_codigo, modulo_key, habilitado) VALUES (?, ?, ?)",
                    (row["codigo"], mod["key"], 1 if mod["key"] in modulos_req else 0),
                )
        else:
            raise HTTPException(status_code=400, detail="Especifica 'modulo_key' o 'modulos'")
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "mensaje": f"Modulos del rol {cod} actualizados."}


@router.post("/roles/{rol_codigo}/toggle")
def toggle_rol(rol_codigo: str, _user: dict = Depends(require_editar_admin)):
    cod = str(rol_codigo or "").strip().upper()
    if cod == "ADMIN_MAESTRO":
        raise HTTPException(status_code=400, detail="No puedes desactivar el rol ADMIN_MAESTRO")
    conn = get_config_conn()
    try:
        _ensure_rbac_ready(conn)
        row = conn.execute("SELECT activo FROM rbac_roles WHERE upper(codigo) = ?", (cod,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Rol no encontrado")
        nuevo = 0 if row["activo"] else 1
        conn.execute("UPDATE rbac_roles SET activo = ? WHERE upper(codigo) = ?", (nuevo, cod))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "activo": bool(nuevo), "mensaje": f"Rol {cod} {'activado' if nuevo else 'desactivado'}."}


@router.delete("/roles/{rol_codigo}")
def eliminar_rol(rol_codigo: str, _user: dict = Depends(require_editar_admin)):
    cod = str(rol_codigo or "").strip().upper()
    conn = get_config_conn()
    try:
        _ensure_rbac_ready(conn)
        row = conn.execute("SELECT codigo, es_sistema FROM rbac_roles WHERE upper(codigo) = ?", (cod,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Rol no encontrado")
        if row["es_sistema"]:
            raise HTTPException(status_code=400, detail="No puedes eliminar un rol base del sistema")
        cnt = conn.execute("SELECT COUNT(*) FROM usuarios_sistema WHERE upper(rol) = ?", (cod,)).fetchone()[0]
        if cnt > 0:
            raise HTTPException(status_code=400, detail=f"Hay {cnt} cuenta(s) usando este rol. Reasignalos primero.")
        conn.execute("DELETE FROM rbac_rol_modulos WHERE upper(rol_codigo) = ?", (cod,))
        conn.execute("DELETE FROM rbac_roles WHERE upper(codigo) = ?", (cod,))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "mensaje": f"Rol {cod} eliminado."}


@router.post("/modulos/{modulo_key}/toggle")
def toggle_modulo_global(modulo_key: str, _user: dict = Depends(require_editar_admin)):
    mk = str(modulo_key or "").strip()
    if mk == "roles_cuentas":
        raise HTTPException(status_code=400, detail="No puedes desactivar el modulo de Roles y Cuentas")
    conn = get_config_conn()
    try:
        _ensure_rbac_ready(conn)
        row = conn.execute("SELECT nombre, activo FROM rbac_modulos WHERE modulo_key = ?", (mk,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Modulo no encontrado")
        nuevo = 0 if row["activo"] else 1
        conn.execute("UPDATE rbac_modulos SET activo = ? WHERE modulo_key = ?", (nuevo, mk))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "activo": bool(nuevo), "mensaje": f"Modulo '{row['nombre']}' {'activado' if nuevo else 'desactivado'} globalmente."}


@router.get("/usuarios")
def listar_usuarios(_user: dict = Depends(require_editar_admin)):
    conn = get_config_conn()
    try:
        _ensure_rbac_ready(conn)
        rows = conn.execute(
            "SELECT id, username, nombre_completo, rol, ubi_scope, cod_asesor, activo FROM usuarios_sistema ORDER BY id ASC"
        ).fetchall()
        um_rows = conn.execute("SELECT user_id, modulo_key, modo FROM rbac_usuario_modulos").fetchall()
        ov_map = {}
        for r in um_rows:
            ov_map.setdefault(r["user_id"], {})[r["modulo_key"]] = r["modo"]
        items = []
        for r in rows:
            d = dict(r)
            d["overrides"] = ov_map.get(r["id"], {})
            d["modulos_efectivos"] = resolver_permisos_usuario(conn, r["rol"], r["id"])["vistas"]
            items.append(d)
    finally:
        conn.close()
    return {"ok": True, "items": items}


@router.post("/usuarios")
def crear_usuario(payload: dict, _user: dict = Depends(require_editar_admin)):
    username = str(payload.get("username") or "").strip().lower()
    nombre = str(payload.get("nombre_completo") or "").strip()
    password = str(payload.get("password") or "").strip()
    rol = str(payload.get("rol") or "ASESOR").strip().upper()
    ubi_scope = str(payload.get("ubi_scope") or "").strip().upper()
    cod_asesor = str(payload.get("cod_asesor") or "").strip()

    if not username or not nombre or not password:
        raise HTTPException(status_code=400, detail="Datos incompletos")
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="La contrasena debe tener al menos 8 caracteres")

    conn = get_config_conn()
    try:
        _ensure_rbac_ready(conn)
        existe_rol = conn.execute("SELECT 1 FROM rbac_roles WHERE upper(codigo) = ?", (rol,)).fetchone()
        if not existe_rol and rol not in PERMISOS_POR_ROL:
            raise HTTPException(status_code=400, detail="Rol invalido")
        cur = conn.execute(
            """
            INSERT INTO usuarios_sistema (username, nombre_completo, password_hash, rol, ubi_scope, cod_asesor, activo)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            """,
            (username, nombre, hash_password_compat(password), rol, ubi_scope, cod_asesor),
        )
        new_uid = cur.lastrowid
        overrides = payload.get("overrides")
        if isinstance(overrides, dict):
            for mk, modo in overrides.items():
                if mk in _MODULOS_BY_KEY and modo in ("ALLOW", "DENY"):
                    conn.execute(
                        "INSERT OR REPLACE INTO rbac_usuario_modulos (user_id, modulo_key, modo) VALUES (?, ?, ?)",
                        (new_uid, mk, modo),
                    )
        conn.commit()
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="El nombre de usuario ya existe")
    finally:
        conn.close()
    return {"ok": True, "id": new_uid, "mensaje": f"Usuario {username} creado con rol {rol}."}


@router.put("/usuarios/{user_id}")
def actualizar_usuario(user_id: int, payload: dict, current_user: dict = Depends(require_editar_admin)):
    conn = get_config_conn()
    try:
        _ensure_rbac_ready(conn)
        row = conn.execute("SELECT * FROM usuarios_sistema WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")

        nombre = str(payload.get("nombre_completo") if payload.get("nombre_completo") is not None else row["nombre_completo"]).strip()
        rol = str(payload.get("rol") if payload.get("rol") is not None else row["rol"]).strip().upper()
        ubi_scope = str(payload.get("ubi_scope") if payload.get("ubi_scope") is not None else (row["ubi_scope"] or "")).strip().upper()
        cod_asesor = str(payload.get("cod_asesor") if payload.get("cod_asesor") is not None else (row["cod_asesor"] or "")).strip()
        activo = 1 if (payload["activo"] if "activo" in payload else row["activo"]) else 0

        if current_user.get("id") == user_id and not activo:
            raise HTTPException(status_code=400, detail="No puedes desactivar tu propio usuario")

        existe_rol = conn.execute("SELECT 1 FROM rbac_roles WHERE upper(codigo) = ?", (rol,)).fetchone()
        if not existe_rol:
            raise HTTPException(status_code=400, detail="Rol invalido")

        new_pwd = str(payload.get("password") or "").strip()
        if new_pwd:
            if len(new_pwd) < 8:
                raise HTTPException(status_code=400, detail="La contrasena debe tener al menos 8 caracteres")
            conn.execute(
                """
                UPDATE usuarios_sistema
                SET nombre_completo = ?, rol = ?, ubi_scope = ?, cod_asesor = ?, activo = ?, password_hash = ?
                WHERE id = ?
                """,
                (nombre, rol, ubi_scope, cod_asesor, activo, hash_password_compat(new_pwd), user_id),
            )
        else:
            conn.execute(
                """
                UPDATE usuarios_sistema
                SET nombre_completo = ?, rol = ?, ubi_scope = ?, cod_asesor = ?, activo = ?
                WHERE id = ?
                """,
                (nombre, rol, ubi_scope, cod_asesor, activo, user_id),
            )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "mensaje": "Cuenta actualizada correctamente."}


@router.put("/usuarios/{user_id}/modulos")
def actualizar_modulos_usuario(user_id: int, payload: dict, _user: dict = Depends(require_editar_admin)):
    overrides = payload.get("overrides")
    if not isinstance(overrides, dict):
        raise HTTPException(status_code=400, detail="Se requiere un objeto 'overrides'")

    conn = get_config_conn()
    try:
        _ensure_rbac_ready(conn)
        row = conn.execute("SELECT id, username FROM usuarios_sistema WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")

        conn.execute("DELETE FROM rbac_usuario_modulos WHERE user_id = ?", (user_id,))
        for mk, modo in overrides.items():
            m_up = str(modo or "").strip().upper()
            if mk in _MODULOS_BY_KEY and m_up in ("ALLOW", "DENY"):
                conn.execute(
                    "INSERT INTO rbac_usuario_modulos (user_id, modulo_key, modo) VALUES (?, ?, ?)",
                    (user_id, mk, m_up),
                )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "mensaje": f"Permisos de modulos actualizados para {row['username']}."}


@router.delete("/usuarios/{user_id}")
def eliminar_usuario(user_id: int, current_user: dict = Depends(require_editar_admin)):
    if current_user.get("id") == user_id:
        raise HTTPException(status_code=400, detail="No puedes eliminar tu propio usuario")
    conn = get_config_conn()
    try:
        _ensure_rbac_ready(conn)
        row = conn.execute("SELECT username FROM usuarios_sistema WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Usuario no encontrado")
        conn.execute("DELETE FROM rbac_usuario_modulos WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM usuarios_sistema WHERE id = ?", (user_id,))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "mensaje": f"Cuenta {row['username']} eliminada."}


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
