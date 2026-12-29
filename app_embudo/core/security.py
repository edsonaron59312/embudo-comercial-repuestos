import base64
import hashlib
import hmac
import json
import secrets
import threading
import time
from http.cookies import SimpleCookie
from typing import Callable, Optional, Set
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel

from app_embudo.config import ASESORES_REPUESTOS
from app_embudo.core.settings import settings

# ==============================================================================
# CONTROL DE INTENTOS FALLIDOS DE LOGIN (RATE LIMIT EN MEMORIA)
# ==============================================================================
_LOGIN_LOCK = threading.Lock()
_LOGIN_FAILURES: dict[str, list[float]] = {}
MAX_LOGIN_ATTEMPTS = 8
LOGIN_WINDOW_SEC = 300  # 5 minutos


def check_login_rate_limit(ip: str) -> None:
    key = (ip or "unknown").strip()
    now = time.time()
    with _LOGIN_LOCK:
        attempts = [ts for ts in _LOGIN_FAILURES.get(key, []) if (now - ts) < LOGIN_WINDOW_SEC]
        _LOGIN_FAILURES[key] = attempts
        if len(attempts) >= MAX_LOGIN_ATTEMPTS:
            raise HTTPException(
                status_code=429,
                detail="Demasiados intentos fallidos. Espera 5 minutos antes de volver a intentar.",
            )


def record_login_failure(ip: str) -> None:
    key = (ip or "unknown").strip()
    now = time.time()
    with _LOGIN_LOCK:
        attempts = [ts for ts in _LOGIN_FAILURES.get(key, []) if (now - ts) < LOGIN_WINDOW_SEC]
        attempts.append(now)
        _LOGIN_FAILURES[key] = attempts


def clear_login_failures(ip: str) -> None:
    key = (ip or "unknown").strip()
    with _LOGIN_LOCK:
        _LOGIN_FAILURES.pop(key, None)


# ==============================================================================
# HASH DE CONTRASENAS Y FIRMA DE TOKENS CON SOPORTE DE ROTACION DE CLAVE
# ==============================================================================
def hash_password(password: str, salt: Optional[str] = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000)
    return f"{salt}.{dk.hex()}" if "$" not in salt else f"{salt}${dk.hex()}"


def hash_password_compat(password: str, salt: Optional[str] = None) -> str:
    salt = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        sep = "$" if "$" in stored else "."
        salt, expected_hex = stored.split(sep, 1)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000)
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def sign_token(payload: dict) -> str:
    body = dict(payload)
    body["exp"] = int(time.time()) + int(settings.token_ttl_sec)
    raw = base64.urlsafe_b64encode(
        json.dumps(body, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")
    sig = hmac.new(
        settings.jwt_secret_key.encode("utf-8"), raw.encode("ascii"), hashlib.sha256
    ).hexdigest()
    return f"{raw}.{sig}"


def verify_token(token: str) -> dict:
    try:
        raw, sig = token.split(".", 1)
        keys_to_try = [settings.jwt_secret_key]
        if settings.jwt_previous_secret_key:
            keys_to_try.append(settings.jwt_previous_secret_key)

        valid_sig = False
        for key in keys_to_try:
            if not key:
                continue
            expected = hmac.new(
                key.encode("utf-8"), raw.encode("ascii"), hashlib.sha256
            ).hexdigest()
            if hmac.compare_digest(sig, expected):
                valid_sig = True
                break

        if not valid_sig:
            raise ValueError("Firma invalida")

        data = json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
        if int(data.get("exp", 0)) < int(time.time()):
            raise ValueError("Token expirado")
        return data
    except Exception:
        raise HTTPException(status_code=401, detail="Sesion invalida o expirada")


# ==============================================================================
# EXTRACCION UNIFICADA DE TOKEN (BEARER HEADER O COOKIE HTTPONLY)
# ==============================================================================
def extract_token_from_headers_and_cookies(auth_header: str = "", cookie_header: str = "") -> str:
    auth = (auth_header or "").strip()
    if auth.lower().startswith("bearer "):
        tok = auth.split(" ", 1)[1].strip()
        if tok:
            return tok

    if cookie_header:
        try:
            jar = SimpleCookie()
            jar.load(cookie_header)
            morsel = jar.get(settings.cookie_name)
            if morsel and morsel.value:
                return morsel.value.strip()
        except Exception:
            pass
    return ""


def extract_token_from_scope(scope: dict) -> str:
    headers = {k.lower(): v for k, v in scope.get("headers", [])}
    auth_hdr = headers.get(b"authorization", b"").decode("latin-1", errors="ignore")
    cookie_hdr = headers.get(b"cookie", b"").decode("latin-1", errors="ignore")
    return extract_token_from_headers_and_cookies(auth_hdr, cookie_hdr)


def extract_token_from_request(request: Request) -> str:
    auth_hdr = request.headers.get("authorization", "")
    if auth_hdr.lower().startswith("bearer "):
        tok = auth_hdr.split(" ", 1)[1].strip()
        if tok:
            return tok
    cookie_tok = request.cookies.get(settings.cookie_name, "").strip()
    return cookie_tok


# ==============================================================================
# MODELOS Y DEPENDENCIAS RBAC DECLARATIVAS
# ==============================================================================
def _norm_cod(val: Optional[str]) -> str:
    s = str(val or "").strip()
    if not s:
        return ""
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s.zfill(3) if s.isdigit() else s


class DataScope(BaseModel):
    username: str = ""
    rol: str = "ASESOR"
    ubi_scope: str = ""
    cod_asesor: str = ""
    ver_margen: bool = False
    ver_costos: bool = False
    exportar: bool = False
    editar_admin: bool = False

    @property
    def is_unrestricted(self) -> bool:
        return not self.ubi_scope and not self.cod_asesor

    def allowed_advisor_codes(self) -> Optional[Set[str]]:
        if self.cod_asesor:
            return {_norm_cod(self.cod_asesor)}
        if self.ubi_scope:
            ubi_target = self.ubi_scope.strip().upper()
            permitidos = {
                _norm_cod(cod)
                for cod, info in ASESORES_REPUESTOS.items()
                if str(info.get("ubi") or "").strip().upper() == ubi_target
            }
            return permitidos
        return None

    def can_access_advisor(self, cod_asesor_doc: Optional[str], ubi_doc: Optional[str] = None) -> bool:
        if self.is_unrestricted:
            return True
        cod_norm = _norm_cod(cod_asesor_doc)
        if self.cod_asesor:
            return cod_norm == _norm_cod(self.cod_asesor)
        if self.ubi_scope:
            target = self.ubi_scope.strip().upper()
            if ubi_doc and str(ubi_doc).strip().upper() == target:
                return True
            info = ASESORES_REPUESTOS.get(cod_norm)
            if info and str(info.get("ubi") or "").strip().upper() == target:
                return True
            return False
        return True


def get_current_user(request: Request) -> dict:
    state_user = getattr(request.state, "user", None)
    if isinstance(state_user, dict) and state_user.get("username"):
        return state_user
    token = extract_token_from_request(request)
    if not token:
        raise HTTPException(status_code=401, detail="Sesion requerida")
    user = verify_token(token)
    request.state.user = user
    return user


def get_optional_user(request: Request) -> Optional[dict]:
    state_user = getattr(request.state, "user", None)
    if isinstance(state_user, dict) and state_user.get("username"):
        return state_user
    token = extract_token_from_request(request)
    if not token:
        return None
    try:
        user = verify_token(token)
        request.state.user = user
        return user
    except HTTPException:
        return None


def build_data_scope(user: dict) -> DataScope:
    ubi = str(user.get("ubi_scope") or "").strip().upper()
    if ubi in {"TODAS", "TODOS", "ALL", "*"}:
        ubi = ""
    rol = str(user.get("rol") or "ASESOR").strip().upper()
    cod = "" if rol == "ALMACEN" else _norm_cod(user.get("cod_asesor"))
    permisos = user.get("permisos") or {}
    return DataScope(
        username=str(user.get("username") or ""),
        rol=rol,
        ubi_scope=ubi,
        cod_asesor=cod,
        ver_margen=bool(permisos.get("ver_margen", rol not in {"JEFE_ABASTECIMIENTO", "ALMACEN"})),
        ver_costos=bool(permisos.get("ver_costos", rol in {"ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL", "JEFE_ABASTECIMIENTO"})),
        exportar=bool(permisos.get("exportar", rol != "ASESOR")),
        editar_admin=bool(permisos.get("editar_admin", rol == "ADMIN_MAESTRO")),
    )


def get_data_scope(user: dict = Depends(get_current_user)) -> DataScope:
    return build_data_scope(user)


def require_roles(*allowed_roles: str) -> Callable:
    allowed_upper = {r.strip().upper() for r in allowed_roles}

    def _dep(user: dict = Depends(get_current_user)) -> dict:
        rol = str(user.get("rol") or "").strip().upper()
        if rol not in allowed_upper:
            raise HTTPException(
                status_code=403,
                detail=f"Permiso denegado para el rol {rol or 'DESCONOCIDO'}",
            )
        return user

    return _dep


def require_module_or_roles(modulo_key: str, *allowed_roles: str) -> Callable:
    """Permite acceso si el rol esta en allowed_roles O si el modulo dinamico esta habilitado en RBAC."""
    allowed_upper = {r.strip().upper() for r in allowed_roles}
    mod_k = str(modulo_key or "").strip().lower()

    def _dep(user: dict = Depends(get_current_user)) -> dict:
        rol = str(user.get("rol") or "").strip().upper()
        if rol in allowed_upper:
            return user
        vistas = (user.get("permisos") or {}).get("vistas") or []
        if mod_k and mod_k in {str(v).strip().lower() for v in vistas}:
            return user
        raise HTTPException(
            status_code=403,
            detail=f"Permiso denegado para el rol {rol or 'DESCONOCIDO'} en modulo {mod_k}",
        )

    return _dep


def require_editar_admin(user: dict = Depends(get_current_user)) -> dict:
    rol = str(user.get("rol") or "").strip().upper()
    permisos = user.get("permisos") or {}
    if rol != "ADMIN_MAESTRO" and not permisos.get("editar_admin"):
        raise HTTPException(
            status_code=403,
            detail="Acceso restringido: se requiere rol ADMIN_MAESTRO",
        )
    return user
