import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from fastapi import APIRouter, Header, HTTPException

router = APIRouter(prefix="/api/auth", tags=["auth"])

DB_CONFIG = "config_negocio.db"
SECRET_KEY = os.getenv("JWT_SECRET_KEY", "tractocamiones_rbac_secret_2026_prod")
TOKEN_TTL_SEC = 60 * 60 * 12  # 12 horas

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
        "vistas": ["general", "velocimetros", "rentabilidad", "clientes", "control15d", "calendario", "cotizaciones"],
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


def _hash_password(password: str, salt: str = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000)
    return f"{salt}${dk.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        salt, expected_hex = stored.split("$", 1)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000)
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def _sign_token(payload: dict) -> str:
    body = dict(payload)
    body["exp"] = int(time.time()) + TOKEN_TTL_SEC
    raw = base64.urlsafe_b64encode(json.dumps(body, separators=(",", ":")).encode("utf-8")).decode("ascii")
    sig = hmac.new(SECRET_KEY.encode("utf-8"), raw.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def verify_token(token: str) -> dict:
    try:
        raw, sig = token.split(".", 1)
        expected = hmac.new(SECRET_KEY.encode("utf-8"), raw.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise ValueError("Firma invalida")
        data = json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
        if int(data.get("exp", 0)) < int(time.time()):
            raise ValueError("Token expirado")
        return data
    except Exception:
        raise HTTPException(status_code=401, detail="Sesion invalida o expirada")


def init_users_db():
    conn = sqlite3.connect(DB_CONFIG)
    conn.execute("""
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
    """)
    cur = conn.execute("SELECT COUNT(*) FROM usuarios_sistema")
    if cur.fetchone()[0] == 0:
        usuarios_iniciales = [
            ("edson.admin", "Edson Velasquez (Admin Maestro)", _hash_password("Admin2026*"), "ADMIN_MAESTRO", "TODAS", ""),
            ("gerencia.rep", "Gerencia de Repuestos", _hash_password("Gerencia2026*"), "GERENCIA_REPUESTOS", "TODAS", ""),
            ("jefe.comercial", "Jefe Comercial", _hash_password("Comercial2026*"), "JEFE_COMERCIAL", "TODAS", ""),
            ("jefe.norte", "Jefe Zona Norte", _hash_password("Norte2026*"), "JEFE_ZONA", "NORTE", ""),
            ("jefe.sur", "Jefe Zona Sur", _hash_password("Sur2026*"), "JEFE_ZONA", "SUR", ""),
            ("jefe.abastecimiento", "Jefe de Abastecimiento", _hash_password("Abast2026*"), "JEFE_ABASTECIMIENTO", "TODAS", ""),
            ("asesor.575", "Luis Quispe", _hash_password("Asesor575*"), "ASESOR", "CENTRO", "575"),
        ]
        conn.executemany(
            """
            INSERT INTO usuarios_sistema
            (username, nombre_completo, password_hash, rol, ubi_scope, cod_asesor, activo)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            """,
            usuarios_iniciales,
        )
        conn.commit()
    conn.close()


init_users_db()


def _get_current_user(authorization: str = Header(default="")) -> dict:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Token requerido")
    return verify_token(authorization.split(" ", 1)[1].strip())


@router.post("/login")
def login(payload: dict):
    username = str(payload.get("username") or "").strip().lower()
    password = str(payload.get("password") or "")
    conn = sqlite3.connect(DB_CONFIG)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT * FROM usuarios_sistema WHERE lower(username) = ? AND activo = 1",
        (username,),
    ).fetchone()
    conn.close()

    if not row or not _verify_password(password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Usuario o contrasena incorrectos")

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
    token = _sign_token(user_data)
    return {"ok": True, "token": token, "user": user_data}


@router.get("/me")
def get_me(authorization: str = Header(default="")):
    user = _get_current_user(authorization)
    return {"ok": True, "user": user}


@router.get("/usuarios")
def listar_usuarios(authorization: str = Header(default="")):
    user = _get_current_user(authorization)
    if user.get("rol") != "ADMIN_MAESTRO":
        raise HTTPException(status_code=403, detail="Solo ADMIN_MAESTRO puede gestionar usuarios")
    conn = sqlite3.connect(DB_CONFIG)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id, username, nombre_completo, rol, ubi_scope, cod_asesor, activo FROM usuarios_sistema ORDER BY id ASC"
    ).fetchall()
    conn.close()
    return {"ok": True, "items": [dict(r) for r in rows]}


@router.post("/usuarios")
def crear_usuario(payload: dict, authorization: str = Header(default="")):
    user = _get_current_user(authorization)
    if user.get("rol") != "ADMIN_MAESTRO":
        raise HTTPException(status_code=403, detail="Solo ADMIN_MAESTRO puede crear usuarios")

    username = str(payload.get("username") or "").strip().lower()
    nombre = str(payload.get("nombre_completo") or "").strip()
    password = str(payload.get("password") or "").strip()
    rol = str(payload.get("rol") or "ASESOR").strip().upper()
    ubi_scope = str(payload.get("ubi_scope") or "").strip().upper()
    cod_asesor = str(payload.get("cod_asesor") or "").strip()

    if not username or not nombre or not password or rol not in PERMISOS_POR_ROL:
        raise HTTPException(status_code=400, detail="Datos incompletos o rol invalido")

    conn = sqlite3.connect(DB_CONFIG)
    try:
        conn.execute(
            """
            INSERT INTO usuarios_sistema (username, nombre_completo, password_hash, rol, ubi_scope, cod_asesor, activo)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            """,
            (username, nombre, _hash_password(password), rol, ubi_scope, cod_asesor),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        raise HTTPException(status_code=409, detail="El nombre de usuario ya existe")
    conn.close()
    return {"ok": True, "mensaje": f"Usuario {username} creado con rol {rol}."}


@router.post("/usuarios/{user_id}/toggle")
def toggle_usuario(user_id: int, authorization: str = Header(default="")):
    user = _get_current_user(authorization)
    if user.get("rol") != "ADMIN_MAESTRO":
        raise HTTPException(status_code=403, detail="Solo ADMIN_MAESTRO puede modificar usuarios")
    if user.get("id") == user_id:
        raise HTTPException(status_code=400, detail="No puedes desactivar tu propio usuario")
    conn = sqlite3.connect(DB_CONFIG)
    conn.execute("UPDATE usuarios_sistema SET activo = CASE WHEN activo = 1 THEN 0 ELSE 1 END WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()
    return {"ok": True, "mensaje": "Estado de usuario actualizado."}
