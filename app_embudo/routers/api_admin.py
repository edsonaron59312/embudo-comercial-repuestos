import hmac
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from app_embudo.config import ASESORES_REPUESTOS
from app_embudo.core.business_rules import obtener_reglas_activas
from app_embudo.core.db import get_config_conn
from app_embudo.core.logging_config import log_event, tail_structured_logs
from app_embudo.core.security import require_editar_admin, require_roles
from app_embudo.core.settings import settings

router = APIRouter(prefix="/api/admin", tags=["admin"])

_require_lectura_admin = require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL")


def _validar_pin(x_admin_pin: Optional[str]):
    if settings.admin_pin and not hmac.compare_digest((x_admin_pin or "").strip(), settings.admin_pin):
        raise HTTPException(status_code=403, detail="PIN de administrador incorrecto")


class ClienteRuleIn(BaseModel):
    patron_cliente: str
    tipo_match: str = "CONTIENE"
    cod_asesor_scope: str = ""
    periodo_desde: str = ""
    periodo_hasta: str = ""
    motivo: str = ""
    activo: int = 1


class ProductoRuleIn(BaseModel):
    patron_producto: str
    tipo_match: str = "DESCRIPCION"
    etiqueta_campana: str = "PROMOCION"
    excluir_de_embudo: int = 1
    rastrear_en_promos: int = 1
    motivo: str = ""
    activo: int = 1


class ProductoToggleIn(BaseModel):
    campo: str
    valor: int


@router.get("/reglas")
def listar_reglas(_user: dict = Depends(_require_lectura_admin)):
    reglas = obtener_reglas_activas()
    asesores_lista = sorted(
        [{"cod": k, "nombre": v["nombre"], "zona": v["zona"]} for k, v in ASESORES_REPUESTOS.items()],
        key=lambda x: x["nombre"],
    )
    return {
        "requiere_pin": bool(settings.admin_pin),
        "clientes": reglas["clientes"],
        "productos": reglas["productos"],
        "asesores": asesores_lista,
    }


@router.post("/clientes")
def crear_regla_cliente(
    payload: ClienteRuleIn,
    x_admin_pin: Optional[str] = Header(default=None),
    _user: dict = Depends(require_editar_admin),
):
    _validar_pin(x_admin_pin)
    pat = payload.patron_cliente.strip()
    if not pat:
        raise HTTPException(status_code=400, detail="El patron de cliente es obligatorio")
    conn = get_config_conn()
    try:
        cur = conn.execute(
            """
            INSERT INTO reglas_clientes_excluidos
            (patron_cliente, tipo_match, cod_asesor_scope, periodo_desde, periodo_hasta, motivo, activo, creado_en)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pat.upper(),
                payload.tipo_match.upper(),
                payload.cod_asesor_scope.strip(),
                payload.periodo_desde.strip(),
                payload.periodo_hasta.strip(),
                payload.motivo.strip(),
                1 if payload.activo else 0,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
        conn.commit()
        new_id = cur.lastrowid
    finally:
        conn.close()
    return {"ok": True, "id": new_id}


@router.patch("/clientes/{rule_id}/toggle")
def toggle_regla_cliente(
    rule_id: int,
    x_admin_pin: Optional[str] = Header(default=None),
    _user: dict = Depends(require_editar_admin),
):
    _validar_pin(x_admin_pin)
    conn = get_config_conn()
    try:
        conn.execute(
            "UPDATE reglas_clientes_excluidos SET activo = CASE WHEN activo = 1 THEN 0 ELSE 1 END WHERE id = ?",
            (rule_id,),
        )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True}


@router.delete("/clientes/{rule_id}")
def eliminar_regla_cliente(
    rule_id: int,
    x_admin_pin: Optional[str] = Header(default=None),
    _user: dict = Depends(require_editar_admin),
):
    _validar_pin(x_admin_pin)
    conn = get_config_conn()
    try:
        conn.execute("DELETE FROM reglas_clientes_excluidos WHERE id = ?", (rule_id,))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True}


@router.post("/productos")
def crear_regla_producto(
    payload: ProductoRuleIn,
    x_admin_pin: Optional[str] = Header(default=None),
    _user: dict = Depends(require_editar_admin),
):
    _validar_pin(x_admin_pin)
    pat = payload.patron_producto.strip()
    if not pat:
        raise HTTPException(status_code=400, detail="El patron de producto es obligatorio")
    conn = get_config_conn()
    try:
        cur = conn.execute(
            """
            INSERT INTO reglas_productos_especiales
            (patron_producto, tipo_match, etiqueta_campana, excluir_de_embudo, rastrear_en_promos, motivo, activo, creado_en)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                pat.upper(),
                payload.tipo_match.upper(),
                (payload.etiqueta_campana or "PROMOCION").strip().upper(),
                1 if payload.excluir_de_embudo else 0,
                1 if payload.rastrear_en_promos else 0,
                payload.motivo.strip(),
                1 if payload.activo else 0,
                datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
        conn.commit()
        new_id = cur.lastrowid
    finally:
        conn.close()
    return {"ok": True, "id": new_id}


@router.patch("/productos/{rule_id}")
def actualizar_flag_producto(
    rule_id: int,
    payload: ProductoToggleIn,
    x_admin_pin: Optional[str] = Header(default=None),
    _user: dict = Depends(require_editar_admin),
):
    _validar_pin(x_admin_pin)
    if payload.campo not in ("activo", "excluir_de_embudo", "rastrear_en_promos"):
        raise HTTPException(status_code=400, detail="Campo no permitido")
    conn = get_config_conn()
    try:
        conn.execute(
            f"UPDATE reglas_productos_especiales SET {payload.campo} = ? WHERE id = ?",
            (1 if payload.valor else 0, rule_id),
        )
        conn.commit()
    finally:
        conn.close()
    return {"ok": True}


@router.delete("/productos/{rule_id}")
def eliminar_regla_producto(
    rule_id: int,
    x_admin_pin: Optional[str] = Header(default=None),
    _user: dict = Depends(require_editar_admin),
):
    _validar_pin(x_admin_pin)
    conn = get_config_conn()
    try:
        conn.execute("DELETE FROM reglas_productos_especiales WHERE id = ?", (rule_id,))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True}


# ==============================================================================
# GESTION DE METAS MENSUALES Y VIGENCIAS DE ASESORES POR PERIODO
# ==============================================================================
def _ensure_metas_table(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS metas_asesores_periodo (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            periodo TEXT NOT NULL,
            cod_asesor TEXT NOT NULL,
            asesor TEXT NOT NULL,
            zona TEXT NOT NULL,
            ubi TEXT NOT NULL,
            meta_venta_usd REAL NOT NULL DEFAULT 0.0,
            meta_mg_pct REAL NOT NULL DEFAULT 40.0,
            estado TEXT NOT NULL DEFAULT 'ACTIVO',
            observacion TEXT DEFAULT '',
            UNIQUE(periodo, cod_asesor)
        )
        """
    )


@router.get("/metas")
def listar_metas_periodo(
    periodo: str = "2026-11",
    _user: dict = Depends(_require_lectura_admin),
):
    per = (periodo or "2026-11").strip().replace("_", "-")
    conn = get_config_conn()
    try:
        _ensure_metas_table(conn)
        rows = conn.execute(
            """
            SELECT id, periodo, cod_asesor, asesor, zona, ubi,
                   meta_venta_usd, meta_mg_pct, estado, observacion
            FROM metas_asesores_periodo
            WHERE periodo = ?
            ORDER BY
                CASE ubi WHEN 'CENTRO' THEN 1 WHEN 'NORTE' THEN 2 WHEN 'SUR' THEN 3 ELSE 4 END,
                meta_venta_usd DESC,
                asesor ASC
            """,
            (per,),
        ).fetchall()
        periodos = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT periodo FROM metas_asesores_periodo ORDER BY periodo DESC"
            ).fetchall()
        ]
    finally:
        conn.close()

    items = [dict(r) for r in rows]
    activos = [x for x in items if str(x.get("estado", "")).upper() == "ACTIVO"]
    tot_venta = round(sum(float(x.get("meta_venta_usd") or 0) for x in activos), 2)
    tot_mg_usd = round(
        sum(float(x.get("meta_venta_usd") or 0) * float(x.get("meta_mg_pct") or 0) / 100.0 for x in activos),
        2,
    )
    mg_pct_pond = round((tot_mg_usd / tot_venta * 100.0), 2) if tot_venta > 0 else 0.0

    return {
        "ok": True,
        "periodo": per,
        "periodos": periodos,
        "items": items,
        "totales": {
            "activos": len(activos),
            "meta_venta_usd": tot_venta,
            "meta_mg_usd": tot_mg_usd,
            "meta_mg_pct_pond": mg_pct_pond,
        },
    }


@router.post("/metas")
def guardar_meta_asesor(
    payload: dict,
    x_admin_pin: Optional[str] = Header(default=None),
    _user: dict = Depends(require_editar_admin),
):
    _validar_pin(x_admin_pin)
    per = str(payload.get("periodo") or "").strip().replace("_", "-")
    cod_raw = str(payload.get("cod_asesor") or "").strip()
    cod = cod_raw.zfill(3) if cod_raw.isdigit() else cod_raw
    asesor = str(payload.get("asesor") or "").strip()
    zona = str(payload.get("zona") or "Ate").strip()
    ubi = str(payload.get("ubi") or "CENTRO").strip().upper()
    meta_v = float(payload.get("meta_venta_usd") or 0.0)
    meta_mg = float(payload.get("meta_mg_pct") or 40.0)
    estado = str(payload.get("estado") or "ACTIVO").strip().upper()
    obs = str(payload.get("observacion") or "").strip()

    if not per or not cod or not asesor:
        return {"ok": False, "error": "Periodo, codigo y nombre del asesor son obligatorios."}

    conn = get_config_conn()
    try:
        _ensure_metas_table(conn)
        conn.execute(
            """
            INSERT INTO metas_asesores_periodo
            (periodo, cod_asesor, asesor, zona, ubi, meta_venta_usd, meta_mg_pct, estado, observacion)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(periodo, cod_asesor) DO UPDATE SET
                asesor = excluded.asesor,
                zona = excluded.zona,
                ubi = excluded.ubi,
                meta_venta_usd = excluded.meta_venta_usd,
                meta_mg_pct = excluded.meta_mg_pct,
                estado = excluded.estado,
                observacion = excluded.observacion
            """,
            (per, cod, asesor, zona, ubi, meta_v, meta_mg, estado, obs),
        )
        conn.commit()
    finally:
        conn.close()
    log_event("web", "Meta de asesor actualizada", event="admin.meta_upsert", actor=_user.get("username"), periodo=per, cod_asesor=cod, meta_venta_usd=meta_v)
    return {"ok": True, "mensaje": f"Meta guardada para {cod} - {asesor} ({per})."}


@router.delete("/metas/{meta_id}")
def eliminar_meta_asesor(
    meta_id: int,
    x_admin_pin: Optional[str] = Header(default=None),
    _user: dict = Depends(require_editar_admin),
):
    _validar_pin(x_admin_pin)
    conn = get_config_conn()
    try:
        _ensure_metas_table(conn)
        conn.execute("DELETE FROM metas_asesores_periodo WHERE id = ?", (meta_id,))
        conn.commit()
    finally:
        conn.close()
    return {"ok": True, "mensaje": "Registro eliminado."}


@router.post("/metas/clonar")
def clonar_metas_periodo(
    payload: dict,
    x_admin_pin: Optional[str] = Header(default=None),
    _user: dict = Depends(require_editar_admin),
):
    _validar_pin(x_admin_pin)
    origen = str(payload.get("periodo_origen") or "").strip().replace("_", "-")
    destino = str(payload.get("periodo_destino") or "").strip().replace("_", "-")
    if not origen or not destino or origen == destino:
        return {"ok": False, "error": "Debe indicar periodo origen y periodo destino distintos."}

    conn = get_config_conn()
    try:
        _ensure_metas_table(conn)
        rows = conn.execute(
            """
            SELECT cod_asesor, asesor, zona, ubi, meta_venta_usd, meta_mg_pct, estado, observacion
            FROM metas_asesores_periodo
            WHERE periodo = ?
            """,
            (origen,),
        ).fetchall()
        if not rows:
            return {"ok": False, "error": f"No hay metas configuradas en {origen}."}
        insertados = 0
        for r in rows:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO metas_asesores_periodo
                (periodo, cod_asesor, asesor, zona, ubi, meta_venta_usd, meta_mg_pct, estado, observacion)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (destino, r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7]),
            )
            insertados += cur.rowcount
        conn.commit()
    finally:
        conn.close()
    log_event("web", "Clonacion de metas por periodo", event="admin.meta_clone", actor=_user.get("username"), origen=origen, destino=destino, insertados=insertados)
    return {"ok": True, "mensaje": f"Se clonaron {insertados} asesores de {origen} a {destino}."}


@router.get("/logs")
def consultar_logs_sistema(
    channel: str = "web",
    limit: int = 100,
    level: str = "",
    q: str = "",
    _user: dict = Depends(require_editar_admin),
):
    canal = "worker" if str(channel or "").strip().lower() == "worker" else "web"
    items = tail_structured_logs(channel=canal, limit=limit, level_filter=level, search=q)
    return {
        "ok": True,
        "channel": canal,
        "count": len(items),
        "items": items,
    }
