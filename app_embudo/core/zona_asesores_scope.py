"""Alcance estricto por asesores de zona (SUR / NORTE) para rol JEFE_ZONA.

Lee dinamicamente dim_asesores_repuestos en cache_embudo_spring.db y exige coincidencia
por (apellido + nombre) normalizado sin tildes para evitar falsos positivos (ej. otros
colaboradores que comparten un solo apellido).
"""
from __future__ import annotations

import re
import sqlite3
import time
import unicodedata

from app_embudo.core.settings import settings

_CACHE_ZONA: dict[tuple[str, bool], tuple[float, list[tuple[str, ...]]]] = {}
_TTL_SEC = 300.0

_SKIP_TOKENS = {"DE", "DEL", "LA", "LAS", "LOS", "Y", "EL"}
_SKIP_NAMES_PREFIX = ("OFICINA ", "NUEVO", "SIN ", "MOSTRADOR", "TALLER")


def _norm(txt: str) -> str:
    if not txt:
        return ""
    s = unicodedata.normalize("NFKD", str(txt)).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Z0-9\s]+", " ", s.upper())
    return re.sub(r"\s+", " ", s).strip()


def _tokens_clave(nvendedor: str) -> tuple[str, ...]:
    """Extrae primer nombre + primer apellido significativos de 'Nombre [Nombre2] Apellido1 [Apellido2]'."""
    raw = _norm(nvendedor)
    if not raw or any(raw.startswith(p) for p in _SKIP_NAMES_PREFIX):
        return ()
    parts = [p for p in raw.split(" ") if len(p) >= 3 and p not in _SKIP_TOKENS]
    if len(parts) < 2:
        return ()
    # Caso normal: 'Sergio Cervantes Nunez' -> ('SERGIO', 'CERVANTES')
    # Caso 2 nombres + 2 apellidos: 'Eduardo Javier Valdiviezo Nima' -> ('EDUARDO', 'VALDIVIEZO')
    if len(parts) >= 4:
        return (parts[0], parts[2])
    return (parts[0], parts[1])


def obtener_zona_jefe_scope(scope) -> str:
    if not scope:
        return ""
    rol = str(getattr(scope, "rol", "") or "").strip().upper()
    if rol != "JEFE_ZONA":
        return ""
    ubi = str(getattr(scope, "ubi_scope", "") or "").strip().upper()
    return ubi if ubi in ("SUR", "NORTE") else ""


def obtener_pares_asesores_zona(zona: str, *, solo_activos: bool = True) -> list[tuple[str, ...]]:
    zf = _norm(zona)
    if zf not in ("SUR", "NORTE"):
        return []
    ck = (zf, bool(solo_activos))
    now = time.monotonic()
    hit = _CACHE_ZONA.get(ck)
    if hit and (now - hit[0]) < _TTL_SEC:
        return hit[1]

    pares: list[tuple[str, ...]] = []
    seen = set()
    try:
        with sqlite3.connect(settings.db_cache, timeout=10) as con:
            sql = (
                "SELECT Nvendedor, UPPER(TRIM(COALESCE(Estado_Asesor, ''))) "
                "FROM dim_asesores_repuestos "
                "WHERE UPPER(TRIM(COALESCE(Ubi_Asesor, ''))) = ?"
            )
            for nom, est in con.execute(sql, (zf,)).fetchall():
                if solo_activos and est != "ACTIVO":
                    continue
                tk = _tokens_clave(nom or "")
                if tk and tk not in seen:
                    seen.add(tk)
                    pares.append(tk)
    except Exception:
        pass

    _CACHE_ZONA[ck] = (now, pares)
    return pares


def coincide_asesor_zona(nombre_erp: str, zona: str, *, solo_activos: bool = True) -> bool:
    """True si nombre_erp (ej. 'VALDIVIEZO NIMA, EDUARDO JAVIER') pertenece a un asesor de la zona."""
    if not zona:
        return True
    pares = obtener_pares_asesores_zona(zona, solo_activos=solo_activos)
    if not pares:
        return False
    norm_txt = _norm(nombre_erp)
    if not norm_txt:
        return False
    palabras = set(norm_txt.split(" "))
    return any(all(tk in palabras for tk in par) for par in pares)


def filtrar_por_asesor_zona(rows: list[dict], zona: str, campo_creador: str = "creador_rq", *, solo_activos: bool = True) -> list[dict]:
    if not zona:
        return rows
    return [r for r in rows if coincide_asesor_zona(r.get(campo_creador, ""), zona, solo_activos=solo_activos)]
