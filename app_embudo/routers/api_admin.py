import hmac
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from app_embudo.config import ASESORES_REPUESTOS
from app_embudo.core.business_rules import obtener_reglas_activas
from app_embudo.core.db import get_config_conn
from app_embudo.core.logging_config import log_event, tail_structured_logs
from app_embudo.core.security import require_editar_admin, require_module_or_roles, require_roles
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

# === [MODULO_ADMIN_ALMACENES_START] ===
import csv as _csv_alm
import io as _io_alm
import sqlite3 as _sq_alm
from fastapi.responses import StreamingResponse as _StreamRespAlm

_require_solo_admin_maestro = require_module_or_roles("admin_almacenes", "ADMIN_MAESTRO")

SEDE_COL_KEYS = [
    ("LIMA_ATE", "ALMATER (Ate)", "LIMA"),
    ("LIMA_SHACMAN", "Shacman Ate", "LIMA"),
    ("LIMA_STACLARA", "Santa Clara", "LIMA"),
    ("AREQUIPA", "Arequipa", "PROVINCIA"),
    ("TRUJILLO", "Trujillo", "PROVINCIA"),
    ("PIURA", "Piura", "PROVINCIA"),
    ("CHICLAYO", "Chiclayo", "PROVINCIA"),
    ("AYACUCHO", "Ayacucho", "PROVINCIA"),
    ("TRANSITO_RECEP", "Recep. / Transito", "TRANSITO"),
    ("OTROS_LIMA_REP", "Otros Alm. Lima", "LIMA"),
]

SEDE_LABELS_MAP = {k: lbl for k, lbl, _ in SEDE_COL_KEYS}
SEDE_REGION_MAP = {k: reg for k, _, reg in SEDE_COL_KEYS}

ALMACEN_A_SEDE = {
    "ALMATER": "LIMA_ATE",
    "EXHREPATE": "LIMA_ATE",
    "ALMSHACATE": "LIMA_SHACMAN",
    "ALMSTACLAR": "LIMA_STACLARA",
    "AQP": "AREQUIPA",
    "AQPPERU03": "AREQUIPA",
    "EXHREPAQP": "AREQUIPA",
    "ALMTRUR": "TRUJILLO",
    "ALMAPIUR": "PIURA",
    "ALMAPIUR3": "PIURA",
    "CHICLAREP": "CHICLAYO",
    "ALMACHICL": "CHICLAYO",
    "ALMAYACUCH": "AYACUCHO",
    "ALMRECEPT": "TRANSITO_RECEP",
    "TRANSITO": "TRANSITO_RECEP",
    "INTERMEDIO": "TRANSITO_RECEP",
    "ALMTEMIMPO": "TRANSITO_RECEP",
    "TRANRTRACU": "TRANSITO_RECEP",
    "TRANHIGER": "TRANSITO_RECEP",
    "TRANREPGLO": "TRANSITO_RECEP",
}

MARCA_LINEA_ATALHOS = {
    "FOTON": ("ROT", "FOTON"),
    "SHACMAN": ("RS", "SHACMAN"),
    "GOLDEN": ("RGD", "GOLDEN"),
    "CUMMINS": ("RCL", "CUMMINS"),
    "IMPORTADOS": ("RIP", "IMPORTADOS OTROS"),
    "LOCAL": ("RV", "VARIOS LOCAL"),
    "VOLARE": ("RVO", "VOLARE"),
    "LUBRICANTES": ("ACH", "LUBRICANTES"),
    "NEUMATICOS": ("NEU", "NEUMATICOS"),
}


def _resolver_sede_almacen(alm_upper: str) -> str:
    if alm_upper in ALMACEN_A_SEDE:
        return ALMACEN_A_SEDE[alm_upper]
    if "AQP" in alm_upper:
        return "AREQUIPA"
    if "TRU" in alm_upper:
        return "TRUJILLO"
    if "PIU" in alm_upper:
        return "PIURA"
    if "CHIC" in alm_upper:
        return "CHICLAYO"
    if "AYAC" in alm_upper:
        return "AYACUCHO"
    if "SHAC" in alm_upper:
        return "LIMA_SHACMAN"
    if "STACLA" in alm_upper:
        return "LIMA_STACLARA"
    if "TRAN" in alm_upper or "RECEPT" in alm_upper:
        return "TRANSITO_RECEP"
    return "OTROS_LIMA_REP"


def _construir_distribucion_almacenes_admin(
    marca: str = "",
    linea: str = "",
    sede: str = "",
    almacen: str = "",
    modo_dist: str = "",
    buscar: str = "",
    incluir_transito: int = 1,
    refrescar_erp: int = 0,
):
    from app_embudo.config import DB_CACHE
    from app_embudo.domains.ml_pricing.router import (
        _asegurar_cache_maestro_stock_erp,
        _es_almacen_no_repuesto,
        _motivo_exclusion_no_repuesto,
    )

    inc_trans = (int(incluir_transito) == 1)

    with _sq_alm.connect(DB_CACHE) as con:
        con.row_factory = _sq_alm.Row
        erp_sync = _asegurar_cache_maestro_stock_erp(con, forzar=(int(refrescar_erp) == 1))

        raw_stock = con.execute(
            """
            SELECT
                UPPER(TRIM(Codigo_Repuesto)) AS sku,
                UPPER(TRIM(Almacen)) AS alm,
                COALESCE(Stock_Actual, 0.0) AS st_act,
                COALESCE(Stock_Disponible, 0.0) AS st_disp
            FROM stock_actual
            WHERE COALESCE(Stock_Actual, 0.0) > 0
            """
        ).fetchall()

        erp_map = {}
        for r in con.execute("SELECT * FROM cache_maestro_stock_erp").fetchall():
            erp_map[str(r["codigo"]).strip().upper()] = dict(r)

        ml_map = {}
        if con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='ml_catalogo_skus'").fetchone()[0]:
            for r in con.execute(
                "SELECT Codigo_Repuesto, Descripcion_Repuesto, Linea_Producto, Costo_Kardex_Ref FROM ml_catalogo_skus"
            ).fetchall():
                ml_map[str(r["Codigo_Repuesto"]).strip().upper()] = dict(r)

    marca_f = marca.strip().upper()
    linea_f = linea.strip().upper()
    sede_f = sede.strip().upper()
    alm_f = almacen.strip().upper()
    dist_f = modo_dist.strip().upper()
    busc_f = buscar.strip().upper()

    sku_data = {}
    sede_agg = {
        k: {
            "sede": k,
            "label": lbl,
            "region": reg,
            "skus_set": set(),
            "almacenes_set": set(),
            "unidades": 0.0,
            "valor_usd": 0.0,
        }
        for k, lbl, reg in SEDE_COL_KEYS
    }
    alm_agg = {}
    linea_matriz = {}

    for r in raw_stock:
        alm = str(r["alm"])
        if _es_almacen_no_repuesto(alm):
            continue
        sede_k = _resolver_sede_almacen(alm)
        if not inc_trans and sede_k == "TRANSITO_RECEP":
            continue

        sku = str(r["sku"])
        st_a = float(r["st_act"] or 0.0)
        st_d = float(r["st_disp"] or 0.0)
        if st_a <= 0:
            continue

        erp = erp_map.get(sku)
        ml = ml_map.get(sku)

        lcod = str(erp.get("linea_cod") or "").strip().upper() if erp else ""
        ldesc = str(erp.get("linea_desc") or "").strip().upper() if erp else ""
        fdesc = str(erp.get("familia_desc") or "").strip().upper() if erp else ""
        linea_ml = str(ml.get("Linea_Producto") or "").strip().upper() if ml else ""
        desc = str(
            (ml.get("Descripcion_Repuesto") if ml else None)
            or (erp.get("descripcion") if erp else None)
            or "SIN DESCRIPCION"
        ).strip()

        motivo = _motivo_exclusion_no_repuesto(lcod, ldesc or linea_ml, fdesc, desc, incluir_lub_neu=True)
        if motivo:
            continue

        linea_lbl = (ldesc or linea_ml or fdesc or "SIN LINEA").upper()

        # Filtro por marca rapida o linea especifica (afecta tablas de sedes/almacenes y detalle)
        if marca_f:
            atajo = MARCA_LINEA_ATALHOS.get(marca_f)
            if atajo:
                c_match, txt_match = atajo
                if not (lcod == c_match or txt_match in linea_lbl or txt_match in fdesc):
                    continue
            elif marca_f not in linea_lbl and marca_f not in fdesc:
                continue

        if linea_f and linea_lbl != linea_f:
            continue

        costo_ml = float(ml.get("Costo_Kardex_Ref") or 0.0) if ml else 0.0
        costo_erp = float(erp.get("costo_usd") or 0.0) if erp else 0.0
        costo_u = costo_ml if costo_ml > 0 else costo_erp
        val_usd = st_a * costo_u

        # Acumular matriz Linea x Sede (antes de filtrar por sede/almacen individual)
        lm = linea_matriz.get(linea_lbl)
        if lm is None:
            lm = {
                "linea": linea_lbl,
                "linea_cod": lcod or "-",
                "skus_set": set(),
                "unidades": 0.0,
                "valor_total_usd": 0.0,
                "sedes_usd": {k: 0.0 for k, _, _ in SEDE_COL_KEYS},
                "sedes_und": {k: 0.0 for k, _, _ in SEDE_COL_KEYS},
            }
            linea_matriz[linea_lbl] = lm
        lm["skus_set"].add(sku)
        lm["unidades"] += st_a
        lm["valor_total_usd"] += val_usd
        lm["sedes_usd"][sede_k] += val_usd
        lm["sedes_und"][sede_k] += st_a

        # Acumular totales por sede y almacen
        sa = sede_agg[sede_k]
        sa["skus_set"].add(sku)
        sa["almacenes_set"].add(alm)
        sa["unidades"] += st_a
        sa["valor_usd"] += val_usd

        aa = alm_agg.get(alm)
        if aa is None:
            aa = {
                "almacen": alm,
                "sede": sede_k,
                "sede_label": SEDE_LABELS_MAP.get(sede_k, sede_k),
                "region": SEDE_REGION_MAP.get(sede_k, "LIMA"),
                "skus_set": set(),
                "unidades": 0.0,
                "valor_usd": 0.0,
            }
            alm_agg[alm] = aa
        aa["skus_set"].add(sku)
        aa["unidades"] += st_a
        aa["valor_usd"] += val_usd

        # Acumular detalle por SKU
        sd = sku_data.get(sku)
        if sd is None:
            sd = {
                "sku": sku,
                "descripcion": desc,
                "linea": linea_lbl,
                "familia": fdesc or linea_lbl,
                "costo_unit_usd": round(costo_u, 2),
                "stock_total": 0.0,
                "stock_disp": 0.0,
                "valor_total_usd": 0.0,
                "sedes_qty": {k: 0.0 for k, _, _ in SEDE_COL_KEYS},
                "sedes_usd": {k: 0.0 for k, _, _ in SEDE_COL_KEYS},
                "alm_qty": {},
                "alm_usd": {},
            }
            sku_data[sku] = sd
        sd["stock_total"] += st_a
        sd["stock_disp"] += st_d
        sd["valor_total_usd"] += val_usd
        sd["sedes_qty"][sede_k] += st_a
        sd["sedes_usd"][sede_k] += val_usd
        sd["alm_qty"][alm] = sd["alm_qty"].get(alm, 0.0) + st_a
        sd["alm_usd"][alm] = sd["alm_usd"].get(alm, 0.0) + val_usd

    # KPIs globales sobre la seleccion de marca/linea
    tot_usd = sum(sa["valor_usd"] for sa in sede_agg.values())
    tot_und = sum(sa["unidades"] for sa in sede_agg.values())
    tot_skus = len(sku_data)
    usd_lima = sum(sa["valor_usd"] for sa in sede_agg.values() if sa["region"] == "LIMA")
    usd_prov = sum(sa["valor_usd"] for sa in sede_agg.values() if sa["region"] == "PROVINCIA")
    usd_trans = sum(sa["valor_usd"] for sa in sede_agg.values() if sa["region"] == "TRANSITO")

    skus_solo_lima_transf = 0
    usd_solo_lima_transf = 0.0
    items_filtrados = []

    for sd in sku_data.values():
        qty_lima = sd["sedes_qty"]["LIMA_ATE"] + sd["sedes_qty"]["LIMA_SHACMAN"] + sd["sedes_qty"]["LIMA_STACLARA"] + sd["sedes_qty"]["OTROS_LIMA_REP"]
        qty_prov = sd["sedes_qty"]["AREQUIPA"] + sd["sedes_qty"]["TRUJILLO"] + sd["sedes_qty"]["PIURA"] + sd["sedes_qty"]["CHICLAYO"] + sd["sedes_qty"]["AYACUCHO"]
        usd_lima_sku = sd["sedes_usd"]["LIMA_ATE"] + sd["sedes_usd"]["LIMA_SHACMAN"] + sd["sedes_usd"]["LIMA_STACLARA"] + sd["sedes_usd"]["OTROS_LIMA_REP"]
        usd_prov_sku = sd["sedes_usd"]["AREQUIPA"] + sd["sedes_usd"]["TRUJILLO"] + sd["sedes_usd"]["PIURA"] + sd["sedes_usd"]["CHICLAYO"] + sd["sedes_usd"]["AYACUCHO"]

        es_solo_lima = (qty_lima > 0 and qty_prov <= 0)
        if es_solo_lima and (qty_lima >= 3 or usd_lima_sku >= 300.0):
            skus_solo_lima_transf += 1
            usd_solo_lima_transf += usd_lima_sku

        if sede_f and sd["sedes_qty"].get(sede_f, 0.0) <= 0:
            continue
        if alm_f and alm_f not in sd["alm_qty"]:
            continue
        if dist_f == "SOLO_LIMA" and not es_solo_lima:
            continue
        if dist_f == "EN_PROVINCIAS" and qty_prov <= 0:
            continue
        if dist_f == "MULTI_ALMACEN" and len(sd["alm_qty"]) < 2:
            continue
        if dist_f == "REDISTRIBUIR" and not (es_solo_lima and (qty_lima >= 3 or usd_lima_sku >= 300.0)):
            continue
        if busc_f:
            hay = (
                busc_f in sd["sku"]
                or busc_f in sd["descripcion"].upper()
                or busc_f in sd["linea"]
                or busc_f in sd["familia"]
                or any(busc_f in a_k for a_k in sd["alm_qty"].keys())
            )
            if not hay:
                continue

        det_partes = []
        for a_k, q_a in sorted(sd["alm_qty"].items(), key=lambda kv: -sd["alm_usd"].get(kv[0], 0.0)):
            q_txt = int(q_a) if float(q_a).is_integer() else round(q_a, 1)
            u_txt = int(round(sd["alm_usd"].get(a_k, 0.0)))
            det_partes.append(f"{a_k}: {q_txt} (${u_txt:,})")

        estado_dist = "SOLO LIMA" if es_solo_lima else ("LIMA + PROV." if (qty_lima > 0 and qty_prov > 0) else ("SOLO PROV." if qty_prov > 0 else "TRANSITO"))

        items_filtrados.append({
            "sku": sd["sku"],
            "descripcion": sd["descripcion"][:80],
            "linea": sd["linea"],
            "familia": sd["familia"],
            "costo_unit_usd": sd["costo_unit_usd"],
            "stock_total": round(sd["stock_total"], 1),
            "valor_total_usd": round(sd["valor_total_usd"], 2),
            "valor_lima_usd": round(usd_lima_sku, 2),
            "valor_prov_usd": round(usd_prov_sku, 2),
            "n_almacenes": len(sd["alm_qty"]),
            "estado_dist": estado_dist,
            "qty_almater": round(sd["sedes_qty"]["LIMA_ATE"], 1),
            "qty_shacman": round(sd["sedes_qty"]["LIMA_SHACMAN"], 1),
            "qty_staclara": round(sd["sedes_qty"]["LIMA_STACLARA"], 1),
            "qty_arequipa": round(sd["sedes_qty"]["AREQUIPA"], 1),
            "qty_trujillo": round(sd["sedes_qty"]["TRUJILLO"], 1),
            "qty_piura": round(sd["sedes_qty"]["PIURA"], 1),
            "qty_chiclayo": round(sd["sedes_qty"]["CHICLAYO"], 1),
            "qty_ayacucho": round(sd["sedes_qty"]["AYACUCHO"], 1),
            "qty_otros_trans": round(sd["sedes_qty"]["TRANSITO_RECEP"] + sd["sedes_qty"]["OTROS_LIMA_REP"], 1),
            "usd_almater": round(sd["sedes_usd"]["LIMA_ATE"], 2),
            "usd_shacman": round(sd["sedes_usd"]["LIMA_SHACMAN"], 2),
            "usd_staclara": round(sd["sedes_usd"]["LIMA_STACLARA"], 2),
            "usd_arequipa": round(sd["sedes_usd"]["AREQUIPA"], 2),
            "usd_trujillo": round(sd["sedes_usd"]["TRUJILLO"], 2),
            "usd_piura": round(sd["sedes_usd"]["PIURA"], 2),
            "usd_chiclayo": round(sd["sedes_usd"]["CHICLAYO"], 2),
            "usd_ayacucho": round(sd["sedes_usd"]["AYACUCHO"], 2),
            "almacenes_detalle": " | ".join(det_partes),
        })

    if sede_f:
        sede_usd_field = {
            "LIMA_ATE": "usd_almater",
            "LIMA_SHACMAN": "usd_shacman",
            "LIMA_STACLARA": "usd_staclara",
            "AREQUIPA": "usd_arequipa",
            "TRUJILLO": "usd_trujillo",
            "PIURA": "usd_piura",
            "CHICLAYO": "usd_chiclayo",
            "AYACUCHO": "usd_ayacucho",
        }.get(sede_f, "valor_total_usd")
        items_filtrados.sort(key=lambda x: (-x.get(sede_usd_field, x["valor_total_usd"]), -x["valor_total_usd"]))
    else:
        items_filtrados.sort(key=lambda x: (-x["valor_total_usd"], -x["stock_total"]))

    resumen_sedes = []
    for k, _, _ in SEDE_COL_KEYS:
        sa = sede_agg[k]
        if sa["valor_usd"] <= 0 and sa["unidades"] <= 0:
            continue
        resumen_sedes.append({
            "sede": sa["sede"],
            "label": sa["label"],
            "region": sa["region"],
            "n_almacenes": len(sa["almacenes_set"]),
            "almacenes_lista": ", ".join(sorted(sa["almacenes_set"])),
            "skus": len(sa["skus_set"]),
            "unidades": round(sa["unidades"], 1),
            "valor_usd": round(sa["valor_usd"], 2),
            "pct_total": round((sa["valor_usd"] / tot_usd) * 100.0, 2) if tot_usd > 0 else 0.0,
        })
    resumen_sedes.sort(key=lambda x: -x["valor_usd"])

    resumen_almacenes = []
    for aa in alm_agg.values():
        resumen_almacenes.append({
            "almacen": aa["almacen"],
            "sede": aa["sede"],
            "sede_label": aa["sede_label"],
            "region": aa["region"],
            "skus": len(aa["skus_set"]),
            "unidades": round(aa["unidades"], 1),
            "valor_usd": round(aa["valor_usd"], 2),
            "pct_total": round((aa["valor_usd"] / tot_usd) * 100.0, 2) if tot_usd > 0 else 0.0,
        })
    resumen_almacenes.sort(key=lambda x: -x["valor_usd"])

    matriz_lineas = []
    for lm in linea_matriz.values():
        vt = lm["valor_total_usd"]
        vp = (
            lm["sedes_usd"]["AREQUIPA"]
            + lm["sedes_usd"]["TRUJILLO"]
            + lm["sedes_usd"]["PIURA"]
            + lm["sedes_usd"]["CHICLAYO"]
            + lm["sedes_usd"]["AYACUCHO"]
        )
        matriz_lineas.append({
            "linea": lm["linea"],
            "linea_cod": lm["linea_cod"],
            "skus": len(lm["skus_set"]),
            "unidades": round(lm["unidades"], 1),
            "valor_total_usd": round(vt, 2),
            "pct_provincias": round((vp / vt) * 100.0, 1) if vt > 0 else 0.0,
            "LIMA_ATE": round(lm["sedes_usd"]["LIMA_ATE"], 2),
            "LIMA_SHACMAN": round(lm["sedes_usd"]["LIMA_SHACMAN"], 2),
            "LIMA_STACLARA": round(lm["sedes_usd"]["LIMA_STACLARA"], 2),
            "AREQUIPA": round(lm["sedes_usd"]["AREQUIPA"], 2),
            "TRUJILLO": round(lm["sedes_usd"]["TRUJILLO"], 2),
            "PIURA": round(lm["sedes_usd"]["PIURA"], 2),
            "CHICLAYO": round(lm["sedes_usd"]["CHICLAYO"], 2),
            "AYACUCHO": round(lm["sedes_usd"]["AYACUCHO"], 2),
            "TRANSITO_RECEP": round(lm["sedes_usd"]["TRANSITO_RECEP"], 2),
            "OTROS_LIMA_REP": round(lm["sedes_usd"]["OTROS_LIMA_REP"], 2),
        })
    matriz_lineas.sort(key=lambda x: -x["valor_total_usd"])

    return {
        "ok": True,
        "erp_sync": erp_sync,
        "sedes_catalogo": [{"sede": k, "label": lbl, "region": reg} for k, lbl, reg in SEDE_COL_KEYS],
        "almacenes_catalogo": [a["almacen"] for a in resumen_almacenes],
        "lineas_catalogo": [m["linea"] for m in matriz_lineas],
        "kpis": {
            "valor_total_usd": round(tot_usd, 2),
            "total_skus": tot_skus,
            "total_unidades": round(tot_und, 1),
            "valor_lima_usd": round(usd_lima, 2),
            "pct_lima": round((usd_lima / tot_usd) * 100.0, 1) if tot_usd > 0 else 0.0,
            "valor_provincias_usd": round(usd_prov, 2),
            "pct_provincias": round((usd_prov / tot_usd) * 100.0, 1) if tot_usd > 0 else 0.0,
            "valor_transito_usd": round(usd_trans, 2),
            "pct_transito": round((usd_trans / tot_usd) * 100.0, 1) if tot_usd > 0 else 0.0,
            "skus_redistribuibles": skus_solo_lima_transf,
            "valor_redistribuible_usd": round(usd_solo_lima_transf, 2),
            "skus_filtrados": len(items_filtrados),
        },
        "resumen_sedes": resumen_sedes,
        "resumen_almacenes": resumen_almacenes,
        "matriz_lineas": matriz_lineas,
        "items_all": items_filtrados,
    }


@router.get("/almacenes-valorizado")
def api_admin_almacenes_valorizado(
    marca: str = "",
    linea: str = "",
    sede: str = "",
    almacen: str = "",
    modo_dist: str = "",
    buscar: str = "",
    incluir_transito: int = 1,
    refrescar_erp: int = 0,
    limit: int = 350,
    _user: dict = Depends(_require_solo_admin_maestro),
):
    res = _construir_distribucion_almacenes_admin(
        marca=marca,
        linea=linea,
        sede=sede,
        almacen=almacen,
        modo_dist=modo_dist,
        buscar=buscar,
        incluir_transito=incluir_transito,
        refrescar_erp=refrescar_erp,
    )
    lim = max(50, min(1500, int(limit or 350)))
    items = res.pop("items_all")
    res["items"] = items[:lim]
    return res


@router.get("/almacenes-valorizado/export-csv")
def api_admin_almacenes_export_csv(
    tipo: str = "skus",
    marca: str = "",
    linea: str = "",
    sede: str = "",
    almacen: str = "",
    modo_dist: str = "",
    buscar: str = "",
    incluir_transito: int = 1,
    _user: dict = Depends(_require_solo_admin_maestro),
):
    res = _construir_distribucion_almacenes_admin(
        marca=marca,
        linea=linea,
        sede=sede,
        almacen=almacen,
        modo_dist=modo_dist,
        buscar=buscar,
        incluir_transito=incluir_transito,
        refrescar_erp=0,
    )
    buf = _io_alm.StringIO()
    writer = _csv_alm.writer(buf)

    if tipo == "matriz":
        writer.writerow([
            "Linea", "Cod", "SKUs", "Unidades", "Total_USD", "ALMATER_Ate_USD",
            "Shacman_Ate_USD", "Santa_Clara_USD", "Arequipa_USD", "Trujillo_USD",
            "Piura_USD", "Chiclayo_USD", "Ayacucho_USD", "Recep_Transito_USD",
            "Otros_Lima_USD", "Pct_Provincias",
        ])
        for m in res["matriz_lineas"]:
            writer.writerow([
                m["linea"], m["linea_cod"], m["skus"], m["unidades"], m["valor_total_usd"],
                m["LIMA_ATE"], m["LIMA_SHACMAN"], m["LIMA_STACLARA"], m["AREQUIPA"],
                m["TRUJILLO"], m["PIURA"], m["CHICLAYO"], m["AYACUCHO"],
                m["TRANSITO_RECEP"], m["OTROS_LIMA_REP"], m["pct_provincias"],
            ])
        fname = "matriz_lineas_por_sede_admin.csv"
    else:
        writer.writerow([
            "SKU", "Descripcion", "Linea", "Familia", "Estado_Distribucion",
            "Costo_Unit_USD", "Stock_Total", "Valor_Total_USD", "Valor_Lima_USD",
            "Valor_Provincias_USD", "Qty_ALMATER", "Qty_Shacman_Ate", "Qty_Santa_Clara",
            "Qty_Arequipa", "Qty_Trujillo", "Qty_Piura", "Qty_Chiclayo", "Qty_Ayacucho",
            "Qty_Otros_Transito", "Desglose_Almacenes_USD",
        ])
        for it in res["items_all"]:
            writer.writerow([
                it["sku"], it["descripcion"], it["linea"], it["familia"], it["estado_dist"],
                it["costo_unit_usd"], it["stock_total"], it["valor_total_usd"],
                it["valor_lima_usd"], it["valor_prov_usd"], it["qty_almater"],
                it["qty_shacman"], it["qty_staclara"], it["qty_arequipa"],
                it["qty_trujillo"], it["qty_piura"], it["qty_chiclayo"],
                it["qty_ayacucho"], it["qty_otros_trans"], it["almacenes_detalle"],
            ])
        fname = "distribucion_skus_almacenes_admin.csv"

    data_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return _StreamRespAlm(
        _io_alm.BytesIO(data_bytes),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )
# === [MODULO_ADMIN_ALMACENES_END] ===

# === [MODULO_ADMIN_INSUMOS_START] ===
import csv as _csv_ins
import io as _io_ins
import sqlite3 as _sq_ins
from fastapi.responses import StreamingResponse as _StreamRespIns

_require_solo_admin_insumos = require_module_or_roles("admin_insumos", "ADMIN_MAESTRO")

SEDE_LOG_COL_KEYS = [
    ("LIMA_ATE", "Ate (HERRAM / ALMATER)", "LIMA"),
    ("LIMA_BARBADILLO", "Barbadillo Insumos", "LIMA"),
    ("LIMA_STACLARA", "Santa Clara", "LIMA"),
    ("LIMA_UTILES_OTR", "Utiles / Otros Lima", "LIMA"),
    ("AREQUIPA", "Arequipa", "PROVINCIA"),
    ("TRUJILLO", "Trujillo", "PROVINCIA"),
    ("PIURA", "Piura", "PROVINCIA"),
    ("CHICLAYO", "Chiclayo", "PROVINCIA"),
    ("AYACUCHO", "Ayacucho", "PROVINCIA"),
    ("CHINCHA", "Chincha", "PROVINCIA"),
    ("TRANSITO_INTERM", "Intermedio / Transito", "TRANSITO"),
]

SEDE_LOG_LABELS_MAP = {k: lbl for k, lbl, _ in SEDE_LOG_COL_KEYS}
SEDE_LOG_REGION_MAP = {k: reg for k, _, reg in SEDE_LOG_COL_KEYS}

ALMACEN_LOG_A_SEDE = {
    "HERRAM": "LIMA_ATE",
    "ALMATER": "LIMA_ATE",
    "ALMSHACATE": "LIMA_ATE",
    "EXHREPATE": "LIMA_ATE",
    "ALM00": "LIMA_ATE",
    "ALMBARINSU": "LIMA_BARBADILLO",
    "HERRABAR": "LIMA_BARBADILLO",
    "ALMEXTRBAR": "LIMA_BARBADILLO",
    "ALMABARSEM": "LIMA_BARBADILLO",
    "ALMSTACLAR": "LIMA_STACLARA",
    "HERRSTACLA": "LIMA_STACLARA",
    "ALMATOLINS": "LIMA_STACLARA",
    "UTILES": "LIMA_UTILES_OTR",
    "HERROLIVOS": "LIMA_UTILES_OTR",
    "OBSOLETOS": "LIMA_UTILES_OTR",
    "ALMAINDU": "LIMA_UTILES_OTR",
    "HERRAREMOL": "LIMA_UTILES_OTR",
    "HERRAQP": "AREQUIPA",
    "AQP": "AREQUIPA",
    "AQPPERU03": "AREQUIPA",
    "EXHREPAQP": "AREQUIPA",
    "HERRTRUJ": "TRUJILLO",
    "ALMTRUR": "TRUJILLO",
    "HERRPIU": "PIURA",
    "ALMAPIUR": "PIURA",
    "ALMAPIUR3": "PIURA",
    "CHICLAREP": "CHICLAYO",
    "ALMACHICL": "CHICLAYO",
    "HERRAAYACU": "AYACUCHO",
    "ALMAYACUCH": "AYACUCHO",
    "HERRCHINCH": "CHINCHA",
    "INTERMEDIO": "TRANSITO_INTERM",
    "TRANSITO": "TRANSITO_INTERM",
    "ALMRECEPT": "TRANSITO_INTERM",
    "ALMTEMIMPO": "TRANSITO_INTERM",
    "TRANRTRACU": "TRANSITO_INTERM",
    "TRANHIGER": "TRANSITO_INTERM",
    "TRANREPGLO": "TRANSITO_INTERM",
}


def _resolver_sede_logistica(alm_upper: str) -> str:
    if alm_upper in ALMACEN_LOG_A_SEDE:
        return ALMACEN_LOG_A_SEDE[alm_upper]
    if "AQP" in alm_upper:
        return "AREQUIPA"
    if "TRU" in alm_upper:
        return "TRUJILLO"
    if "PIU" in alm_upper:
        return "PIURA"
    if "CHIC" in alm_upper:
        return "CHICLAYO"
    if "AYAC" in alm_upper:
        return "AYACUCHO"
    if "CHINCH" in alm_upper:
        return "CHINCHA"
    if "BAR" in alm_upper:
        return "LIMA_BARBADILLO"
    if "STACLA" in alm_upper or "TOLINS" in alm_upper:
        return "LIMA_STACLARA"
    if "TRAN" in alm_upper or "RECEPT" in alm_upper or "INTERM" in alm_upper:
        return "TRANSITO_INTERM"
    if "ATE" in alm_upper or "SHAC" in alm_upper:
        return "LIMA_ATE"
    return "LIMA_UTILES_OTR"


def _construir_distribucion_insumos_admin(
    categoria: str = "",
    linea_familia: str = "",
    sede: str = "",
    almacen: str = "",
    control_ubic: str = "",
    agrupar_matriz: str = "linea_familia",
    incluir_activo_fijo: int = 1,
    buscar: str = "",
    refrescar_erp: int = 0,
):
    from app_embudo.config import DB_CACHE
    from app_embudo.domains.ml_pricing.router import (
        LOGISTICA_CAT_LABELS,
        _asegurar_cache_maestro_stock_erp,
        _clasificar_categoria_logistica,
        _es_almacen_logistica,
        _es_almacen_vehiculo,
        _es_item_vehiculo,
        _motivo_exclusion_no_repuesto,
    )

    inc_af = (int(incluir_activo_fijo) == 1)
    modo_mat = "categoria" if str(agrupar_matriz or "").strip().lower() == "categoria" else "linea_familia"

    with _sq_ins.connect(DB_CACHE) as con:
        con.row_factory = _sq_ins.Row
        erp_sync = _asegurar_cache_maestro_stock_erp(con, forzar=(int(refrescar_erp) == 1))

        raw_stock = con.execute(
            """
            SELECT
                UPPER(TRIM(Codigo_Repuesto)) AS sku,
                UPPER(TRIM(Almacen)) AS alm,
                COALESCE(Stock_Actual, 0.0) AS st_act,
                COALESCE(Stock_Disponible, 0.0) AS st_disp
            FROM stock_actual
            WHERE COALESCE(Stock_Actual, 0.0) > 0
            """
        ).fetchall()

        erp_map = {}
        for r in con.execute("SELECT * FROM cache_maestro_stock_erp").fetchall():
            erp_map[str(r["codigo"]).strip().upper()] = dict(r)

        ml_map = {}
        if con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='ml_catalogo_skus'").fetchone()[0]:
            for r in con.execute(
                "SELECT Codigo_Repuesto, Descripcion_Repuesto, Linea_Producto, Costo_Kardex_Ref FROM ml_catalogo_skus"
            ).fetchall():
                ml_map[str(r["Codigo_Repuesto"]).strip().upper()] = dict(r)

    cat_f = categoria.strip().upper()
    lf_f = linea_familia.strip().upper()
    sede_f = sede.strip().upper()
    alm_f = almacen.strip().upper()
    ctrl_f = control_ubic.strip().upper()
    busc_f = buscar.strip().upper()

    prioridad_cat = {
        "PINTURAS_THINNER_CINTAS": 1,
        "UTILES_OFICINA_LIMPIEZA": 2,
        "HERRAMIENTAS_ACTIVO_FIJO": 3,
        "INSUMOS_TALLER_EPP": 4,
        "OBSOLETOS_FLOTA_INT": 5,
    }

    sede_agg = {
        k: {
            "sede": k,
            "label": lbl,
            "region": reg,
            "skus_set": set(),
            "almacenes_set": set(),
            "unidades": 0.0,
            "valor_usd": 0.0,
            "valor_mezclado_usd": 0.0,
        }
        for k, lbl, reg in SEDE_LOG_COL_KEYS
    }
    alm_agg = {}
    matriz_agg = {}
    sku_data = {}
    lineas_fam_set = set()

    for r in raw_stock:
        alm = str(r["alm"])
        if _es_almacen_vehiculo(alm):
            continue
        sku = str(r["sku"])
        st_a = float(r["st_act"] or 0.0)
        st_d = float(r["st_disp"] or 0.0)
        if st_a <= 0:
            continue

        erp = erp_map.get(sku)
        ml = ml_map.get(sku)

        lcod = str(erp.get("linea_cod") or "").strip().upper() if erp else ""
        ldesc = str(erp.get("linea_desc") or "").strip().upper() if erp else ""
        fdesc = str(erp.get("familia_desc") or "").strip().upper() if erp else ""
        desc = str(
            (erp.get("descripcion") if erp else None)
            or (ml.get("Descripcion_Repuesto") if ml else None)
            or "SIN DESCRIPCION"
        ).strip()

        if _es_item_vehiculo(lcod, ldesc, fdesc):
            continue

        es_alm_log = _es_almacen_logistica(alm)
        motivo_regla = _motivo_exclusion_no_repuesto(lcod, ldesc, fdesc, desc, incluir_lub_neu=True)
        es_item_log = bool(motivo_regla and motivo_regla != "vehiculos")

        if not es_alm_log and not es_item_log:
            continue

        cat_k = _clasificar_categoria_logistica(alm, lcod, ldesc, fdesc, desc)
        if not inc_af and cat_k == "HERRAMIENTAS_ACTIVO_FIJO":
            continue

        linea_lbl = ldesc or "SIN LINEA"
        fam_lbl = fdesc or linea_lbl
        lf_lbl = f"{linea_lbl} / {fam_lbl}" if fam_lbl != linea_lbl else linea_lbl
        lineas_fam_set.add(lf_lbl)

        if cat_f and cat_k != cat_f:
            continue
        if lf_f and lf_lbl != lf_f:
            continue

        costo_erp = float(erp.get("costo_usd") or 0.0) if erp else 0.0
        costo_ml = float(ml.get("Costo_Kardex_Ref") or 0.0) if ml else 0.0
        costo_u = costo_ml if costo_ml > 0 else costo_erp
        val_usd = st_a * costo_u

        sede_k = _resolver_sede_logistica(alm)

        # Acumular sede
        sa = sede_agg[sede_k]
        sa["skus_set"].add(sku)
        sa["almacenes_set"].add(alm)
        sa["unidades"] += st_a
        sa["valor_usd"] += val_usd
        if not es_alm_log:
            sa["valor_mezclado_usd"] += val_usd

        # Acumular almacen ERP exacto
        aa = alm_agg.get(alm)
        if aa is None:
            aa = {
                "almacen": alm,
                "sede": sede_k,
                "sede_label": SEDE_LOG_LABELS_MAP.get(sede_k, sede_k),
                "region": SEDE_LOG_REGION_MAP.get(sede_k, "LIMA"),
                "tipo_almacen": "LOGISTICA" if es_alm_log else "REP. MEZCLADO",
                "skus_set": set(),
                "unidades": 0.0,
                "valor_usd": 0.0,
            }
            alm_agg[alm] = aa
        aa["skus_set"].add(sku)
        aa["unidades"] += st_a
        aa["valor_usd"] += val_usd

        # Acumular matriz (Categoria o Linea/Familia ERP x Sede)
        m_key = LOGISTICA_CAT_LABELS.get(cat_k, cat_k) if modo_mat == "categoria" else lf_lbl
        m_filter_val = cat_k if modo_mat == "categoria" else lf_lbl
        mm = matriz_agg.get(m_key)
        if mm is None:
            mm = {
                "grupo": m_key,
                "filter_val": m_filter_val,
                "categoria_ref": LOGISTICA_CAT_LABELS.get(cat_k, cat_k),
                "linea_cod": lcod or "-",
                "skus_set": set(),
                "unidades": 0.0,
                "valor_total_usd": 0.0,
                "valor_mezclado_usd": 0.0,
                "sedes_usd": {k: 0.0 for k, _, _ in SEDE_LOG_COL_KEYS},
            }
            matriz_agg[m_key] = mm
        mm["skus_set"].add(sku)
        mm["unidades"] += st_a
        mm["valor_total_usd"] += val_usd
        if not es_alm_log:
            mm["valor_mezclado_usd"] += val_usd
        mm["sedes_usd"][sede_k] += val_usd

        # Acumular SKU
        sd = sku_data.get(sku)
        if sd is None:
            sd = {
                "sku": sku,
                "descripcion": desc,
                "categoria": cat_k,
                "categoria_label": LOGISTICA_CAT_LABELS.get(cat_k, cat_k),
                "linea_cod": lcod or "-",
                "linea": linea_lbl,
                "familia": fam_lbl,
                "linea_familia": lf_lbl,
                "costo_unit_usd": round(costo_u, 2),
                "stock_total": 0.0,
                "stock_disp": 0.0,
                "valor_total_usd": 0.0,
                "sedes_qty": {k: 0.0 for k, _, _ in SEDE_LOG_COL_KEYS},
                "sedes_usd": {k: 0.0 for k, _, _ in SEDE_LOG_COL_KEYS},
                "alm_qty": {},
                "alm_usd": {},
                "en_alm_log": False,
                "en_alm_rep": False,
            }
            sku_data[sku] = sd
        elif prioridad_cat.get(cat_k, 9) < prioridad_cat.get(sd["categoria"], 9):
            sd["categoria"] = cat_k
            sd["categoria_label"] = LOGISTICA_CAT_LABELS.get(cat_k, cat_k)

        sd["stock_total"] += st_a
        sd["stock_disp"] += st_d
        sd["valor_total_usd"] += val_usd
        sd["sedes_qty"][sede_k] += st_a
        sd["sedes_usd"][sede_k] += val_usd
        sd["alm_qty"][alm] = sd["alm_qty"].get(alm, 0.0) + st_a
        sd["alm_usd"][alm] = sd["alm_usd"].get(alm, 0.0) + val_usd
        if es_alm_log:
            sd["en_alm_log"] = True
        else:
            sd["en_alm_rep"] = True

    tot_usd = sum(sa["valor_usd"] for sa in sede_agg.values())
    tot_und = sum(sa["unidades"] for sa in sede_agg.values())
    tot_skus = len(sku_data)
    usd_lima = sum(sa["valor_usd"] for sa in sede_agg.values() if sa["region"] == "LIMA")
    usd_prov = sum(sa["valor_usd"] for sa in sede_agg.values() if sa["region"] == "PROVINCIA")
    usd_alm_log = sum(aa["valor_usd"] for aa in alm_agg.values() if aa["tipo_almacen"] == "LOGISTICA")
    usd_mezclado = sum(aa["valor_usd"] for aa in alm_agg.values() if aa["tipo_almacen"] != "LOGISTICA")
    skus_alm_log = sum(1 for sd in sku_data.values() if sd["en_alm_log"])
    skus_mezclados = sum(1 for sd in sku_data.values() if sd["en_alm_rep"])

    items_filtrados = []
    for sd in sku_data.values():
        qty_lima = (
            sd["sedes_qty"]["LIMA_ATE"]
            + sd["sedes_qty"]["LIMA_BARBADILLO"]
            + sd["sedes_qty"]["LIMA_STACLARA"]
            + sd["sedes_qty"]["LIMA_UTILES_OTR"]
        )
        qty_prov = (
            sd["sedes_qty"]["AREQUIPA"]
            + sd["sedes_qty"]["TRUJILLO"]
            + sd["sedes_qty"]["PIURA"]
            + sd["sedes_qty"]["CHICLAYO"]
            + sd["sedes_qty"]["AYACUCHO"]
            + sd["sedes_qty"]["CHINCHA"]
        )

        if sede_f and sd["sedes_qty"].get(sede_f, 0.0) <= 0:
            continue
        if alm_f and alm_f not in sd["alm_qty"]:
            continue
        if ctrl_f == "SOLO_LOGISTICA" and not (sd["en_alm_log"] and not sd["en_alm_rep"]):
            continue
        if ctrl_f == "MEZCLADO_REP" and not sd["en_alm_rep"]:
            continue
        if ctrl_f == "EN_PROVINCIAS" and qty_prov <= 0:
            continue
        if ctrl_f == "SOLO_LIMA" and not (qty_lima > 0 and qty_prov <= 0):
            continue
        if busc_f:
            hay = (
                busc_f in sd["sku"]
                or busc_f in sd["descripcion"].upper()
                or busc_f in sd["linea_familia"]
                or busc_f in sd["categoria_label"].upper()
                or any(busc_f in a_k for a_k in sd["alm_qty"].keys())
            )
            if not hay:
                continue

        det_partes = []
        for a_k, q_a in sorted(sd["alm_qty"].items(), key=lambda kv: -sd["alm_usd"].get(kv[0], 0.0)):
            q_txt = int(q_a) if float(q_a).is_integer() else round(q_a, 1)
            u_txt = int(round(sd["alm_usd"].get(a_k, 0.0)))
            det_partes.append(f"{a_k}: {q_txt} (${u_txt:,})")

        ubic_tipo = (
            "EN ALM. REPUESTOS"
            if (sd["en_alm_rep"] and not sd["en_alm_log"])
            else ("MIXTO (LOG+REP)" if (sd["en_alm_rep"] and sd["en_alm_log"]) else "ALM. LOGISTICA")
        )

        items_filtrados.append({
            "sku": sd["sku"],
            "descripcion": sd["descripcion"][:85],
            "categoria": sd["categoria"],
            "categoria_label": sd["categoria_label"],
            "linea_cod": sd["linea_cod"],
            "linea": sd["linea"],
            "familia": sd["familia"],
            "linea_familia": sd["linea_familia"],
            "ubicacion_tipo": ubic_tipo,
            "en_alm_rep": sd["en_alm_rep"],
            "costo_unit_usd": sd["costo_unit_usd"],
            "stock_total": round(sd["stock_total"], 1),
            "valor_total_usd": round(sd["valor_total_usd"], 2),
            "qty_ate": round(sd["sedes_qty"]["LIMA_ATE"], 1),
            "qty_barbadillo": round(sd["sedes_qty"]["LIMA_BARBADILLO"], 1),
            "qty_staclara": round(sd["sedes_qty"]["LIMA_STACLARA"], 1),
            "qty_utiles_otr": round(sd["sedes_qty"]["LIMA_UTILES_OTR"], 1),
            "qty_arequipa": round(sd["sedes_qty"]["AREQUIPA"], 1),
            "qty_trujillo": round(sd["sedes_qty"]["TRUJILLO"], 1),
            "qty_piura": round(sd["sedes_qty"]["PIURA"], 1),
            "qty_chiclayo": round(sd["sedes_qty"]["CHICLAYO"], 1),
            "qty_ayacucho": round(sd["sedes_qty"]["AYACUCHO"], 1),
            "qty_chincha": round(sd["sedes_qty"]["CHINCHA"], 1),
            "qty_transito": round(sd["sedes_qty"]["TRANSITO_INTERM"], 1),
            "usd_sede_sel": round(sd["sedes_usd"].get(sede_f, sd["valor_total_usd"]), 2) if sede_f else round(sd["valor_total_usd"], 2),
            "almacenes_detalle": " | ".join(det_partes),
        })

    items_filtrados.sort(key=lambda x: (-x["usd_sede_sel"], -x["valor_total_usd"], -x["stock_total"]))

    resumen_sedes = []
    for k, _, _ in SEDE_LOG_COL_KEYS:
        sa = sede_agg[k]
        if sa["valor_usd"] <= 0 and sa["unidades"] <= 0:
            continue
        resumen_sedes.append({
            "sede": sa["sede"],
            "label": sa["label"],
            "region": sa["region"],
            "almacenes_lista": ", ".join(sorted(sa["almacenes_set"])),
            "skus": len(sa["skus_set"]),
            "unidades": round(sa["unidades"], 1),
            "valor_usd": round(sa["valor_usd"], 2),
            "valor_mezclado_usd": round(sa["valor_mezclado_usd"], 2),
            "pct_total": round((sa["valor_usd"] / tot_usd) * 100.0, 2) if tot_usd > 0 else 0.0,
        })
    resumen_sedes.sort(key=lambda x: -x["valor_usd"])

    resumen_almacenes = []
    for aa in alm_agg.values():
        resumen_almacenes.append({
            "almacen": aa["almacen"],
            "sede": aa["sede"],
            "sede_label": aa["sede_label"],
            "region": aa["region"],
            "tipo_almacen": aa["tipo_almacen"],
            "skus": len(aa["skus_set"]),
            "unidades": round(aa["unidades"], 1),
            "valor_usd": round(aa["valor_usd"], 2),
            "pct_total": round((aa["valor_usd"] / tot_usd) * 100.0, 2) if tot_usd > 0 else 0.0,
        })
    resumen_almacenes.sort(key=lambda x: -x["valor_usd"])

    matriz_grupos = []
    for mm in matriz_agg.values():
        vt = mm["valor_total_usd"]
        vp = (
            mm["sedes_usd"]["AREQUIPA"]
            + mm["sedes_usd"]["TRUJILLO"]
            + mm["sedes_usd"]["PIURA"]
            + mm["sedes_usd"]["CHICLAYO"]
            + mm["sedes_usd"]["AYACUCHO"]
            + mm["sedes_usd"]["CHINCHA"]
        )
        matriz_grupos.append({
            "grupo": mm["grupo"],
            "filter_val": mm["filter_val"],
            "categoria_ref": mm["categoria_ref"],
            "linea_cod": mm["linea_cod"],
            "skus": len(mm["skus_set"]),
            "unidades": round(mm["unidades"], 1),
            "valor_total_usd": round(vt, 2),
            "valor_mezclado_usd": round(mm["valor_mezclado_usd"], 2),
            "pct_provincias": round((vp / vt) * 100.0, 1) if vt > 0 else 0.0,
            "LIMA_ATE": round(mm["sedes_usd"]["LIMA_ATE"], 2),
            "LIMA_BARBADILLO": round(mm["sedes_usd"]["LIMA_BARBADILLO"], 2),
            "LIMA_STACLARA": round(mm["sedes_usd"]["LIMA_STACLARA"], 2),
            "LIMA_UTILES_OTR": round(mm["sedes_usd"]["LIMA_UTILES_OTR"], 2),
            "AREQUIPA": round(mm["sedes_usd"]["AREQUIPA"], 2),
            "TRUJILLO": round(mm["sedes_usd"]["TRUJILLO"], 2),
            "PIURA": round(mm["sedes_usd"]["PIURA"], 2),
            "CHICLAYO": round(mm["sedes_usd"]["CHICLAYO"], 2),
            "AYACUCHO": round(mm["sedes_usd"]["AYACUCHO"], 2),
            "CHINCHA": round(mm["sedes_usd"]["CHINCHA"], 2),
            "TRANSITO_INTERM": round(mm["sedes_usd"]["TRANSITO_INTERM"], 2),
        })
    matriz_grupos.sort(key=lambda x: -x["valor_total_usd"])

    return {
        "ok": True,
        "erp_sync": erp_sync,
        "agrupar_matriz": modo_mat,
        "incluir_activo_fijo": inc_af,
        "sedes_catalogo": [{"sede": k, "label": lbl, "region": reg} for k, lbl, reg in SEDE_LOG_COL_KEYS],
        "almacenes_catalogo": [a["almacen"] for a in resumen_almacenes],
        "lineas_familia_catalogo": sorted(lineas_fam_set),
        "kpis": {
            "valor_total_usd": round(tot_usd, 2),
            "total_skus": tot_skus,
            "total_unidades": round(tot_und, 1),
            "valor_lima_usd": round(usd_lima, 2),
            "pct_lima": round((usd_lima / tot_usd) * 100.0, 1) if tot_usd > 0 else 0.0,
            "valor_provincias_usd": round(usd_prov, 2),
            "pct_provincias": round((usd_prov / tot_usd) * 100.0, 1) if tot_usd > 0 else 0.0,
            "valor_alm_logistica_usd": round(usd_alm_log, 2),
            "skus_alm_logistica": skus_alm_log,
            "valor_mezclado_rep_usd": round(usd_mezclado, 2),
            "skus_mezclados_rep": skus_mezclados,
            "skus_filtrados": len(items_filtrados),
        },
        "resumen_sedes": resumen_sedes,
        "resumen_almacenes": resumen_almacenes,
        "matriz_grupos": matriz_grupos,
        "items_all": items_filtrados,
    }


@router.get("/insumos-valorizado")
def api_admin_insumos_valorizado(
    categoria: str = "",
    linea_familia: str = "",
    sede: str = "",
    almacen: str = "",
    control_ubic: str = "",
    agrupar_matriz: str = "linea_familia",
    incluir_activo_fijo: int = 1,
    buscar: str = "",
    refrescar_erp: int = 0,
    limit: int = 400,
    _user: dict = Depends(_require_solo_admin_insumos),
):
    res = _construir_distribucion_insumos_admin(
        categoria=categoria,
        linea_familia=linea_familia,
        sede=sede,
        almacen=almacen,
        control_ubic=control_ubic,
        agrupar_matriz=agrupar_matriz,
        incluir_activo_fijo=incluir_activo_fijo,
        buscar=buscar,
        refrescar_erp=refrescar_erp,
    )
    lim = max(50, min(2000, int(limit or 400)))
    items = res.pop("items_all")
    res["items"] = items[:lim]
    return res


@router.get("/insumos-valorizado/export-csv")
def api_admin_insumos_export_csv(
    tipo: str = "codigos",
    categoria: str = "",
    linea_familia: str = "",
    sede: str = "",
    almacen: str = "",
    control_ubic: str = "",
    agrupar_matriz: str = "linea_familia",
    incluir_activo_fijo: int = 1,
    buscar: str = "",
    _user: dict = Depends(_require_solo_admin_insumos),
):
    res = _construir_distribucion_insumos_admin(
        categoria=categoria,
        linea_familia=linea_familia,
        sede=sede,
        almacen=almacen,
        control_ubic=control_ubic,
        agrupar_matriz=agrupar_matriz,
        incluir_activo_fijo=incluir_activo_fijo,
        buscar=buscar,
        refrescar_erp=0,
    )
    buf = _io_ins.StringIO()
    writer = _csv_ins.writer(buf)

    if tipo == "matriz":
        writer.writerow([
            "Division_Grupo", "Categoria_Ref", "Cod_Linea", "Codigos", "Unidades",
            "Total_USD", "Ate_USD", "Barbadillo_USD", "Santa_Clara_USD", "Utiles_Otros_Lima_USD",
            "Arequipa_USD", "Trujillo_USD", "Piura_USD", "Chiclayo_USD", "Ayacucho_USD",
            "Chincha_USD", "Intermedio_Transito_USD", "En_Alm_Repuestos_USD", "Pct_Provincias",
        ])
        for m in res["matriz_grupos"]:
            writer.writerow([
                m["grupo"], m["categoria_ref"], m["linea_cod"], m["skus"], m["unidades"],
                m["valor_total_usd"], m["LIMA_ATE"], m["LIMA_BARBADILLO"], m["LIMA_STACLARA"],
                m["LIMA_UTILES_OTR"], m["AREQUIPA"], m["TRUJILLO"], m["PIURA"], m["CHICLAYO"],
                m["AYACUCHO"], m["CHINCHA"], m["TRANSITO_INTERM"], m["valor_mezclado_usd"],
                m["pct_provincias"],
            ])
        fname = "matriz_insumos_logistica_sedes_admin.csv"
    else:
        writer.writerow([
            "Codigo", "Descripcion", "Categoria", "Cod_Linea", "Linea_ERP", "Familia_ERP",
            "Control_Ubicacion", "Costo_Unit_USD", "Cantidad_Total", "Valor_Total_USD",
            "Qty_Ate", "Qty_Barbadillo", "Qty_Santa_Clara", "Qty_Utiles_Otros_Lima",
            "Qty_Arequipa", "Qty_Trujillo", "Qty_Piura", "Qty_Chiclayo", "Qty_Ayacucho",
            "Qty_Chincha", "Qty_Intermedio_Transito", "Desglose_Almacenes_USD",
        ])
        for it in res["items_all"]:
            writer.writerow([
                it["sku"], it["descripcion"], it["categoria_label"], it["linea_cod"],
                it["linea"], it["familia"], it["ubicacion_tipo"], it["costo_unit_usd"],
                it["stock_total"], it["valor_total_usd"], it["qty_ate"], it["qty_barbadillo"],
                it["qty_staclara"], it["qty_utiles_otr"], it["qty_arequipa"], it["qty_trujillo"],
                it["qty_piura"], it["qty_chiclayo"], it["qty_ayacucho"], it["qty_chincha"],
                it["qty_transito"], it["almacenes_detalle"],
            ])
        fname = "padron_codigos_insumos_logistica_admin.csv"

    data_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return _StreamRespIns(
        _io_ins.BytesIO(data_bytes),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )
# === [MODULO_ADMIN_INSUMOS_END] ===

# === [MODULO_ADMIN_PRECIOS_MG_START] ===
import csv as _csv_pm
import io as _io_pm
import sqlite3 as _sq_pm
from fastapi.responses import StreamingResponse as _StreamRespPm

_require_solo_admin_pm = require_roles("ADMIN_MAESTRO")


_ERP_PRICE_WM_CHECK = {"ts": 0.0, "wm_precios": "", "wm_costos": ""}


def _asegurar_cache_precios_globales_erp(con: _sq_pm.Connection, forzar: bool = False) -> dict:
    import time as _time
    from datetime import datetime as _dt

    con.execute(
        """
        CREATE TABLE IF NOT EXISTS cache_precios_globales_erp (
            codigo TEXT PRIMARY KEY,
            moneda_orig TEXT,
            precio_global_usd REAL,
            precio_moneda_orig REAL,
            precio_base_raw REAL,
            precio_venta_raw REAL,
            precio_lista_raw REAL,
            tc_aplicado REAL,
            regla_columna TEXT,
            ultimo_usuario TEXT,
            ultima_fecha_modif TEXT,
            actualizado_en TEXT
        )
        """
    )
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS cache_erp_watermarks (
            fuente TEXT PRIMARY KEY,
            max_modif_erp TEXT,
            total_filas_erp INTEGER,
            actualizado_en TEXT
        )
        """
    )

    cnt_actual = int(con.execute("SELECT COUNT(*) FROM cache_precios_globales_erp").fetchone()[0])
    ahora_ts = _time.time()

    # Auto-detectar si hubo modificaciones recientes en IN_ComponenteCompany en Spring ERP (cada 45s)
    if cnt_actual > 0 and not forzar and (ahora_ts - _ERP_PRICE_WM_CHECK["ts"] >= 45.0):
        try:
            from app_embudo.integrations.spring_erp import open_spring_connection
            conn_chk = open_spring_connection()
            cur_chk = conn_chk.cursor()
            cur_chk.execute(
                """
                SELECT CONVERT(VARCHAR(19), MAX(UltimaFechaModif), 120), COUNT(*)
                FROM IN_ComponenteCompany WITH (NOLOCK)
                WHERE UPPER(LTRIM(RTRIM(ISNULL(Estado, 'A')))) IN ('A', 'PR')
                """
            )
            r_wm = cur_chk.fetchone()
            conn_chk.close()
            _ERP_PRICE_WM_CHECK["ts"] = ahora_ts
            if r_wm and r_wm[0]:
                wm_live = f"{r_wm[0]}|{r_wm[1]}"
                row_saved = con.execute(
                    "SELECT max_modif_erp, total_filas_erp FROM cache_erp_watermarks WHERE fuente = 'IN_ComponenteCompany'"
                ).fetchone()
                wm_saved = f"{row_saved[0]}|{row_saved[1]}" if row_saved else ""
                if wm_live != wm_saved:
                    forzar = True
        except Exception:
            _ERP_PRICE_WM_CHECK["ts"] = ahora_ts

    if cnt_actual > 0 and not forzar:
        row_meta = con.execute(
            "SELECT MAX(actualizado_en), MAX(tc_aplicado), MAX(regla_columna) FROM cache_precios_globales_erp"
        ).fetchone()
        return {
            "origen": "cache_sqlite",
            "filas": cnt_actual,
            "actualizado_en": row_meta[0],
            "tc_venta": float(row_meta[1] or 3.75),
            "regla_columna": str(row_meta[2] or "PrecioBase"),
        }

    try:
        from app_embudo.integrations.spring_erp import open_spring_connection
        conn_sp = open_spring_connection()
        cur = conn_sp.cursor()

        # 1. Obtener ultimo Tipo de Cambio vigente en TipoCambioMast
        tc_venta = 3.75
        tc_fecha = ""
        try:
            cur.execute(
                """
                SELECT TOP 1
                    CAST(ISNULL(FactorVenta, 0) AS FLOAT),
                    CAST(ISNULL(FactorPromedio, 0) AS FLOAT),
                    CONVERT(VARCHAR(10), FechaCambio, 120)
                FROM TipoCambioMast WITH (NOLOCK)
                WHERE FechaCambio <= GETDATE()
                  AND (ISNULL(FactorVenta, 0) BETWEEN 2.5 AND 5.5 OR ISNULL(FactorPromedio, 0) BETWEEN 2.5 AND 5.5)
                ORDER BY FechaCambio DESC
                """
            )
            r_tc = cur.fetchone()
            if r_tc:
                tc_cand = float(r_tc[0] or 0.0) if (2.5 <= float(r_tc[0] or 0.0) <= 5.5) else float(r_tc[1] or 3.75)
                if 2.5 <= tc_cand <= 5.5:
                    tc_venta = round(tc_cand, 4)
                tc_fecha = str(r_tc[2] or "")
        except Exception:
            pass

        # Watermark exacto de IN_ComponenteCompany
        cur.execute(
            """
            SELECT CONVERT(VARCHAR(19), MAX(UltimaFechaModif), 120), COUNT(*)
            FROM IN_ComponenteCompany WITH (NOLOCK)
            WHERE UPPER(LTRIM(RTRIM(ISNULL(Estado, 'A')))) IN ('A', 'PR')
            """
        )
        wm_row = cur.fetchone()
        wm_max_str = str(wm_row[0] or "") if wm_row else ""
        wm_cnt_int = int(wm_row[1] or 0) if wm_row else 0

        # 2. Consolidar 1 fila por SKU priorizando Compania Global '00000000' y UltimaFechaModif mas reciente
        cur.execute(
            """
            WITH RankedPrecios AS (
                SELECT
                    UPPER(LTRIM(RTRIM(ic.Componente))) AS codigo,
                    UPPER(LTRIM(RTRIM(ISNULL(ic.Moneda, 'EX')))) AS moneda,
                    CAST(ISNULL(ic.PrecioBase, 0) AS FLOAT) AS p_base,
                    CAST(ISNULL(ic.PrecioVenta, 0) AS FLOAT) AS p_venta,
                    CAST(ISNULL(ic.PrecioLista, 0) AS FLOAT) AS p_lista,
                    LTRIM(RTRIM(ISNULL(ic.UltimoUsuario, ''))) AS ult_usr,
                    CONVERT(VARCHAR(10), ic.UltimaFechaModif, 120) AS ult_f,
                    ROW_NUMBER() OVER (
                        PARTITION BY UPPER(LTRIM(RTRIM(ic.Componente)))
                        ORDER BY
                            CASE WHEN (ISNULL(ic.PrecioBase, 0) > 0 OR ISNULL(ic.PrecioVenta, 0) > 0 OR ISNULL(ic.PrecioLista, 0) > 0) THEN 0 ELSE 1 END ASC,
                            CASE WHEN LTRIM(RTRIM(ISNULL(ic.companyowner, ''))) = '00000000' THEN 0 ELSE 1 END ASC,
                            ISNULL(ic.UltimaFechaModif, '1900-01-01') DESC
                    ) AS rn
                FROM IN_ComponenteCompany ic WITH (NOLOCK)
                WHERE UPPER(LTRIM(RTRIM(ISNULL(ic.Estado, 'A')))) IN ('A', 'PR')
                  AND LTRIM(RTRIM(ISNULL(ic.Componente, ''))) <> ''
            )
            SELECT codigo, moneda, p_base, p_venta, p_lista, ult_usr, ult_f
            FROM RankedPrecios
            WHERE rn = 1
            """
        )
        rows_sp = cur.fetchall()
        conn_sp.close()

        ahora_str = _dt.now().strftime("%Y-%m-%d %H:%M:%S")
        regla_col = "PrecioBase"
        lote = []

        for cod, mon, pb, pv, pl, usr, uf in rows_sp:
            if not cod:
                continue
            pb_f = float(pb or 0.0)
            pv_f = float(pv or 0.0)
            pl_f = float(pl or 0.0)
            p_orig = pb_f if pb_f > 0 else (pv_f if pv_f > 0 else pl_f)
            mon_c = str(mon or "EX").strip().upper()
            if mon_c in ("LO", "MN", "SOL", "PEN", "S/"):
                p_usd = round(p_orig / tc_venta, 4) if tc_venta > 0 else round(p_orig, 4)
            else:
                p_usd = round(p_orig, 4)

            lote.append((
                str(cod),
                mon_c,
                round(p_usd, 4),
                round(p_orig, 4),
                round(pb_f, 4),
                round(pv_f, 4),
                round(pl_f, 4),
                tc_venta,
                regla_col,
                str(usr or ""),
                str(uf or ""),
                ahora_str,
            ))

        con.execute("DELETE FROM cache_precios_globales_erp")
        if lote:
            con.executemany(
                "INSERT OR REPLACE INTO cache_precios_globales_erp VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                lote,
            )
        con.execute(
            "INSERT OR REPLACE INTO cache_erp_watermarks VALUES ('IN_ComponenteCompany', ?, ?, ?)",
            (wm_max_str, wm_cnt_int, ahora_str),
        )
        con.commit()
        _ERP_PRICE_WM_CHECK["ts"] = ahora_ts

        return {
            "origen": "spring_erp_live",
            "filas": len(lote),
            "actualizado_en": ahora_str,
            "tc_venta": tc_venta,
            "tc_fecha": tc_fecha,
            "regla_columna": regla_col,
        }
    except Exception as exc:
        return {
            "origen": "error_fallback_cache",
            "filas": cnt_actual,
            "actualizado_en": None,
            "tc_venta": 3.75,
            "regla_columna": "PrecioBase",
            "error": str(exc)[:180],
        }


def _es_vehiculo_estricto_auditoria(alm_u: str, lcod: str, ldesc: str, fdesc: str) -> bool:
    from app_embudo.domains.ml_pricing.router import _es_almacen_vehiculo, _es_item_vehiculo
    if _es_almacen_vehiculo(alm_u) or _es_item_vehiculo(lcod, ldesc, fdesc):
        return True
    if ldesc in ("CAMIONES", "AUTOS", "BUSES", "VEHICULOS") or fdesc in ("AUTOS", "CAMIONES", "TRACTOCAMIONES"):
        return True
    return False


def _construir_auditoria_precios_mg_global(
    universo: str = "repuestos",
    diagnostico: str = "TODOS_PROBLEMAS",
    linea: str = "",
    sede: str = "",
    almacen: str = "",
    moneda: str = "",
    solo_comprometido: int = 0,
    mg_objetivo_pct: float = 35.0,
    buscar: str = "",
    refrescar_erp: int = 0,
):
    from datetime import datetime as _dt
    from app_embudo.config import DB_CACHE
    from app_embudo.domains.ml_pricing.router import (
        _asegurar_cache_maestro_stock_erp,
        _es_almacen_logistica,
        _motivo_exclusion_no_repuesto,
    )

    univ = str(universo or "repuestos").strip().lower()
    mg_obj = max(0.10, min(0.75, float(mg_objetivo_pct or 35.0) / 100.0))
    forzar_sync = (int(refrescar_erp) == 1)

    with _sq_pm.connect(DB_CACHE) as con:
        con.row_factory = _sq_pm.Row
        erp_cost_sync = _asegurar_cache_maestro_stock_erp(con, forzar=forzar_sync)
        erp_price_sync = _asegurar_cache_precios_globales_erp(con, forzar=forzar_sync)
        tc_venta = float(erp_price_sync.get("tc_venta") or 3.75)

        ref_row = con.execute(
            "SELECT MAX(substr(CAST(fecha AS TEXT), 1, 10)) FROM velocimetro_oficial_detalle"
        ).fetchone()
        fecha_ref_str = str(ref_row[0] or _dt.now().strftime("%Y-%m-%d"))[:10]

        raw_stock = con.execute(
            """
            SELECT
                UPPER(TRIM(Codigo_Repuesto)) AS sku,
                UPPER(TRIM(Almacen)) AS alm,
                COALESCE(Stock_Actual, 0.0) AS st_act,
                COALESCE(Stock_Comprometido, 0.0) AS st_comp,
                COALESCE(Stock_Disponible, 0.0) AS st_disp
            FROM stock_actual
            WHERE COALESCE(Stock_Actual, 0.0) > 0
            """
        ).fetchall()

        erp_map = {}
        for r in con.execute("SELECT * FROM cache_maestro_stock_erp").fetchall():
            erp_map[str(r["codigo"]).strip().upper()] = dict(r)

        price_map = {}
        for r in con.execute("SELECT * FROM cache_precios_globales_erp").fetchall():
            price_map[str(r["codigo"]).strip().upper()] = dict(r)

        ml_map = {}
        if con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='ml_catalogo_skus'").fetchone()[0]:
            for r in con.execute(
                "SELECT Codigo_Repuesto, Descripcion_Repuesto, Linea_Producto, Precio_Lista_Ref, Costo_Kardex_Ref FROM ml_catalogo_skus"
            ).fetchall():
                ml_map[str(r["Codigo_Repuesto"]).strip().upper()] = dict(r)

        vel_map = {}
        for r in con.execute(
            """
            SELECT
                UPPER(TRIM(codigo_repuesto)) AS sku,
                MAX(substr(CAST(fecha AS TEXT), 1, 10)) AS ult_fecha,
                SUM(CASE WHEN anno = 2026 THEN COALESCE(cantidad, 0.0) ELSE 0.0 END) AS und_2026,
                SUM(CASE WHEN anno = 2026 THEN COALESCE(venta_neta_usd, 0.0) ELSE 0.0 END) AS venta_2026,
                SUM(CASE WHEN substr(CAST(fecha AS TEXT), 1, 10) >= date(?, '-60 day') THEN COALESCE(cantidad, 0.0) ELSE 0.0 END) AS und_60d,
                SUM(CASE WHEN substr(CAST(fecha AS TEXT), 1, 10) >= date(?, '-60 day') THEN COALESCE(venta_neta_usd, 0.0) ELSE 0.0 END) AS venta_60d
            FROM velocimetro_oficial_detalle
            WHERE TRIM(COALESCE(codigo_repuesto, '')) <> ''
              AND COALESCE(venta_neta_usd, 0.0) > 0
              AND COALESCE(cantidad, 0.0) > 0
            GROUP BY UPPER(TRIM(codigo_repuesto))
            """,
            (fecha_ref_str, fecha_ref_str),
        ).fetchall():
            vel_map[str(r["sku"])] = dict(r)

    # 1. Consolidar stock nacional por SKU segun el universo elegido
    sku_stock = {}
    almacenes_cat = set()

    for r in raw_stock:
        alm = str(r["alm"])
        sku = str(r["sku"])
        st_a = float(r["st_act"] or 0.0)
        st_c = float(r["st_comp"] or 0.0)
        st_d = float(r["st_disp"] or 0.0)
        if st_a <= 0:
            continue

        erp = erp_map.get(sku)
        ml = ml_map.get(sku)
        lcod = str(erp.get("linea_cod") or "").strip().upper() if erp else ""
        ldesc = str(erp.get("linea_desc") or "").strip().upper() if erp else ""
        fdesc = str(erp.get("familia_desc") or "").strip().upper() if erp else ""
        linea_ml = str(ml.get("Linea_Producto") or "").strip().upper() if ml else ""
        desc = str(
            (erp.get("descripcion") if erp else None)
            or (ml.get("Descripcion_Repuesto") if ml else None)
            or "SIN DESCRIPCION"
        ).strip()

        es_veh = _es_vehiculo_estricto_auditoria(alm, lcod, ldesc or linea_ml, fdesc)
        if univ in ("repuestos", "insumos") and es_veh:
            continue

        es_alm_log = _es_almacen_logistica(alm)
        motivo_no_rep = _motivo_exclusion_no_repuesto(lcod, ldesc or linea_ml, fdesc, desc, incluir_lub_neu=True)

        if univ == "repuestos":
            if es_alm_log or motivo_no_rep:
                continue
        elif univ == "insumos":
            if not es_alm_log and not motivo_no_rep:
                continue

        almacenes_cat.add(alm)
        sede_k = _resolver_sede_almacen(alm)

        b = sku_stock.get(sku)
        if b is None:
            b = {
                "sku": sku,
                "descripcion": desc,
                "linea": (ldesc or linea_ml or fdesc or "SIN LINEA").upper(),
                "familia": (fdesc or ldesc or linea_ml or "SIN FAMILIA").upper(),
                "st_act": 0.0,
                "st_comp": 0.0,
                "st_disp": 0.0,
                "alm_qty": {},
                "sedes_qty": {},
            }
            sku_stock[sku] = b

        b["st_act"] += st_a
        b["st_comp"] += max(0.0, st_c)
        b["st_disp"] += st_d
        b["alm_qty"][alm] = b["alm_qty"].get(alm, 0.0) + st_a
        b["sedes_qty"][sede_k] = b["sedes_qty"].get(sede_k, 0.0) + st_a

    # 2. Calcular precios globales, costos Kardex, margenes y perdida latente
    diag_f = str(diagnostico or "").strip().upper()
    linea_f = linea.strip().upper()
    sede_f = sede.strip().upper()
    alm_f = almacen.strip().upper()
    mon_f = moneda.strip().upper()
    comp_f = (int(solo_comprometido) == 1)
    busc_f = buscar.strip().upper()

    kpis = {
        "total_skus": 0,
        "valor_stock_total_usd": 0.0,
        "skus_mg_neg_lista": 0,
        "stock_mg_neg_lista_usd": 0.0,
        "skus_error_kardex": 0,
        "skus_mg_neg_venta": 0,
        "stock_mg_neg_venta_usd": 0.0,
        "skus_mg_critico": 0,
        "stock_mg_critico_usd": 0.0,
        "skus_sin_precio": 0,
        "stock_sin_precio_usd": 0.0,
        "skus_sin_costo": 0,
        "perdida_latente_usd": 0.0,
        "skus_comprometidos_riesgo": 0,
        "und_comprometidas_riesgo": 0.0,
        "skus_filtrados": 0,
    }

    lineas_agg = {}
    items_filtrados = []

    for sku, b in sku_stock.items():
        if sede_f and b["sedes_qty"].get(sede_f, 0.0) <= 0:
            continue
        if alm_f and alm_f not in b["alm_qty"]:
            continue

        erp = erp_map.get(sku)
        pr = price_map.get(sku)
        ml = ml_map.get(sku)
        vel = vel_map.get(sku)

        st_act = float(b["st_act"])
        st_comp = float(b["st_comp"])
        st_disp = float(b["st_disp"])

        # Regla estricta: solo calcular costo si Stock_Actual > 0
        if st_act > 0:
            costo_prom = float(erp.get("costo_promedio_usd") or erp.get("costo_usd") or 0.0) if erp else 0.0
            ult_costo_ent = float(erp.get("ultimo_costo_entrada_usd") or 0.0) if erp else 0.0
            fecha_ult_ent = str(erp.get("fecha_ultima_entrada") or "") if erp else ""
            costo_techo = float(erp.get("costo_techo_usd") or 0.0) if erp else 0.0
            if costo_techo <= 0:
                costo_techo = max(costo_prom, ult_costo_ent)
            costo_ml = float(ml.get("Costo_Kardex_Ref") or 0.0) if ml else 0.0
            costo_u = costo_techo if costo_techo > 0 else costo_ml
            fuente_costo = str(erp.get("fuente_costo") or ("MAESTRO_PROM" if costo_prom > 0 else "SIN_COSTO")) if erp else ("ML_REF" if costo_ml > 0 else "SIN_COSTO")
        else:
            costo_prom = 0.0
            ult_costo_ent = 0.0
            fecha_ult_ent = ""
            costo_techo = 0.0
            costo_u = 0.0
            fuente_costo = "SIN_STOCK"

        mon_erp = str(pr.get("moneda_orig") or "EX").upper() if pr else "EX"
        if mon_f and mon_erp != mon_f:
            continue

        precio_erp_usd = float(pr.get("precio_global_usd") or 0.0) if pr else 0.0
        precio_ml_usd = float(ml.get("Precio_Lista_Ref") or 0.0) if ml else 0.0
        precio_global_usd = precio_erp_usd if precio_erp_usd > 0 else precio_ml_usd
        precio_mon_orig = float(pr.get("precio_moneda_orig") or 0.0) if pr else precio_global_usd
        ult_modif_erp = str(pr.get("ultima_fecha_modif") or "") if pr else ""
        ult_usr_erp = str(pr.get("ultimo_usuario") or "") if pr else ""

        valor_stock = round(st_act * costo_u, 2)

        # Ultimo precio real facturado sin IGV
        ult_precio_venta = 0.0
        ult_fecha_venta = ""
        und_2026 = 0.0
        if vel:
            ult_fecha_venta = str(vel.get("ult_fecha") or "")
            und_2026 = float(vel.get("und_2026") or 0.0)
            u60 = float(vel.get("und_60d") or 0.0)
            v60 = float(vel.get("venta_60d") or 0.0)
            v26 = float(vel.get("venta_2026") or 0.0)
            if u60 > 0 and v60 > 0:
                ult_precio_venta = v60 / u60
            elif und_2026 > 0 and v26 > 0:
                ult_precio_venta = v26 / und_2026

        mg_lista_pct = None
        if precio_global_usd > 0 and costo_u > 0:
            mg_lista_pct = round(((precio_global_usd - costo_u) / precio_global_usd) * 100.0, 1)

        mg_real_pct = None
        if ult_precio_venta > 0 and costo_u > 0:
            mg_real_pct = round(((ult_precio_venta - costo_u) / ult_precio_venta) * 100.0, 1)

        # Clasificacion de auditoria global
        if costo_u <= 0:
            diag_sku = "SIN_COSTO_KARDEX"
        elif precio_global_usd <= 0:
            diag_sku = "SIN_PRECIO_ERP"
        elif costo_u > precio_global_usd * 3.0:
            diag_sku = "POSIBLE_ERROR_KARDEX"
        elif precio_global_usd < costo_u:
            diag_sku = "MG_NEGATIVO_LISTA"
        elif mg_real_pct is not None and mg_real_pct < 0.0:
            diag_sku = "MG_NEGATIVO_VENTA"
        elif mg_lista_pct is not None and mg_lista_pct < 15.0:
            diag_sku = "MG_CRITICO_0_15"
        else:
            diag_sku = "MARGEN_SALUDABLE"

        # Perdida latente directa sobre el stock actual
        perdida_unit = 0.0
        if costo_u > 0:
            if precio_global_usd > 0 and precio_global_usd < costo_u:
                perdida_unit = costo_u - precio_global_usd
            elif ult_precio_venta > 0 and ult_precio_venta < costo_u:
                perdida_unit = costo_u - ult_precio_venta
        perdida_latente = round(perdida_unit * st_act, 2)

        # Nuevo precio global sugerido respetando Mg% Objetivo
        nuevo_precio_usd = round(costo_u / (1.0 - mg_obj), 2) if costo_u > 0 else 0.0
        requiere_subida = (nuevo_precio_usd > 0 and (precio_global_usd <= 0 or precio_global_usd < nuevo_precio_usd))
        precio_propuesto_usd = nuevo_precio_usd if requiere_subida else round(precio_global_usd, 2)
        precio_propuesto_mon_erp = round(precio_propuesto_usd * tc_venta, 2) if mon_erp == "LO" else precio_propuesto_usd
        inc_req_pct = (
            round(((precio_propuesto_usd / precio_global_usd) - 1.0) * 100.0, 1)
            if (requiere_subida and precio_global_usd > 0)
            else 0.0
        )

        # Acumular KPIs globales (antes de filtrar por linea/diagnostico puntual)
        kpis["total_skus"] += 1
        kpis["valor_stock_total_usd"] += valor_stock
        kpis["perdida_latente_usd"] += perdida_latente

        es_riesgo = (diag_sku != "MARGEN_SALUDABLE")
        if diag_sku in ("MG_NEGATIVO_LISTA", "POSIBLE_ERROR_KARDEX"):
            kpis["skus_mg_neg_lista"] += 1
            kpis["stock_mg_neg_lista_usd"] += valor_stock
            if diag_sku == "POSIBLE_ERROR_KARDEX":
                kpis["skus_error_kardex"] += 1
        elif diag_sku == "MG_NEGATIVO_VENTA":
            kpis["skus_mg_neg_venta"] += 1
            kpis["stock_mg_neg_venta_usd"] += valor_stock
        elif diag_sku == "MG_CRITICO_0_15":
            kpis["skus_mg_critico"] += 1
            kpis["stock_mg_critico_usd"] += valor_stock
        elif diag_sku == "SIN_PRECIO_ERP":
            kpis["skus_sin_precio"] += 1
            kpis["stock_sin_precio_usd"] += valor_stock
        elif diag_sku == "SIN_COSTO_KARDEX":
            kpis["skus_sin_costo"] += 1

        if st_comp > 0 and diag_sku in ("MG_NEGATIVO_LISTA", "POSIBLE_ERROR_KARDEX", "MG_NEGATIVO_VENTA", "SIN_PRECIO_ERP"):
            kpis["skus_comprometidos_riesgo"] += 1
            kpis["und_comprometidas_riesgo"] += st_comp

        # Acumular resumen por Linea Comercial
        lin_k = b["linea"]
        la = lineas_agg.get(lin_k)
        if la is None:
            la = {
                "linea": lin_k,
                "skus": 0,
                "valor_stock_usd": 0.0,
                "sum_pond_mg": 0.0,
                "sum_pond_peso": 0.0,
                "mg_neg_lista": 0,
                "mg_neg_venta": 0,
                "mg_critico": 0,
                "sin_precio": 0,
                "perdida_latente_usd": 0.0,
            }
            lineas_agg[lin_k] = la
        la["skus"] += 1
        la["valor_stock_usd"] += valor_stock
        la["perdida_latente_usd"] += perdida_latente
        if mg_lista_pct is not None and -200.0 <= mg_lista_pct <= 99.0 and valor_stock > 0:
            la["sum_pond_mg"] += mg_lista_pct * valor_stock
            la["sum_pond_peso"] += valor_stock
        if diag_sku in ("MG_NEGATIVO_LISTA", "POSIBLE_ERROR_KARDEX"):
            la["mg_neg_lista"] += 1
        elif diag_sku == "MG_NEGATIVO_VENTA":
            la["mg_neg_venta"] += 1
        elif diag_sku == "MG_CRITICO_0_15":
            la["mg_critico"] += 1
        elif diag_sku == "SIN_PRECIO_ERP":
            la["sin_precio"] += 1

        # Filtros para la tabla de SKUs
        if linea_f and lin_k != linea_f:
            continue
        if comp_f and st_comp <= 0:
            continue
        if diag_f:
            if diag_f == "TODOS_PROBLEMAS":
                if not es_riesgo:
                    continue
            elif diag_f == "MG_NEGATIVO_ALL":
                if diag_sku not in ("MG_NEGATIVO_LISTA", "POSIBLE_ERROR_KARDEX"):
                    continue
            elif diag_f != "ALL" and diag_sku != diag_f:
                continue
        if busc_f:
            hay = (
                busc_f in sku
                or busc_f in b["descripcion"].upper()
                or busc_f in lin_k
                or any(busc_f in a_n for a_n in b["alm_qty"].keys())
            )
            if not hay:
                continue

        alm_det = " | ".join(
            f"{a_k}: {int(q) if float(q).is_integer() else round(q, 1)}"
            for a_k, q in sorted(b["alm_qty"].items(), key=lambda kv: -kv[1])
        )

        items_filtrados.append({
            "sku": sku,
            "descripcion": b["descripcion"][:80],
            "linea": lin_k,
            "familia": b["familia"],
            "moneda_erp": mon_erp,
            "stock_actual": round(st_act, 1),
            "stock_disp": round(st_disp, 1),
            "stock_comp": round(st_comp, 1),
            "n_almacenes": len(b["alm_qty"]),
            "almacenes_detalle": alm_det,
            "costo_unit_usd": round(costo_u, 2),
            "costo_promedio_usd": round(costo_prom, 4),
            "ultimo_costo_entrada_usd": round(ult_costo_ent, 4),
            "fecha_ultima_entrada": fecha_ult_ent or "-",
            "costo_techo_usd": round(costo_techo, 4),
            "fuente_costo": fuente_costo,
            "valor_stock_usd": valor_stock,
            "precio_global_usd": round(precio_global_usd, 2),
            "precio_moneda_orig": round(precio_mon_orig, 2),
            "mg_lista_pct": mg_lista_pct,
            "ult_modif_erp": ult_modif_erp or "-",
            "ult_usuario_erp": ult_usr_erp or "-",
            "ult_precio_venta_usd": round(ult_precio_venta, 2),
            "ult_fecha_venta": ult_fecha_venta or "-",
            "und_2026": round(und_2026, 1),
            "mg_real_pct": mg_real_pct,
            "diagnostico": diag_sku,
            "perdida_latente_usd": perdida_latente,
            "nuevo_precio_usd": precio_propuesto_usd,
            "nuevo_precio_mon_erp": precio_propuesto_mon_erp,
            "requiere_subida": requiere_subida,
            "inc_req_pct": inc_req_pct,
        })

    # Ordenar SKUs por prioridad financiera: comprometidos en perdida / perdida latente / valor stock
    items_filtrados.sort(
        key=lambda x: (
            -(1 if (x["stock_comp"] > 0 and x["diagnostico"] != "MARGEN_SALUDABLE") else 0),
            -x["perdida_latente_usd"],
            -x["valor_stock_usd"],
        )
    )

    resumen_lineas = []
    for la in lineas_agg.values():
        mg_pond = round(la["sum_pond_mg"] / la["sum_pond_peso"], 1) if la["sum_pond_peso"] > 0 else None
        resumen_lineas.append({
            "linea": la["linea"],
            "skus": la["skus"],
            "valor_stock_usd": round(la["valor_stock_usd"], 2),
            "mg_lista_pond_pct": mg_pond,
            "mg_neg_lista": la["mg_neg_lista"],
            "mg_neg_venta": la["mg_neg_venta"],
            "mg_critico": la["mg_critico"],
            "sin_precio": la["sin_precio"],
            "perdida_latente_usd": round(la["perdida_latente_usd"], 2),
        })
    resumen_lineas.sort(key=lambda x: (-x["perdida_latente_usd"], -x["mg_neg_lista"], -x["valor_stock_usd"]))

    kpis["valor_stock_total_usd"] = round(kpis["valor_stock_total_usd"], 2)
    kpis["stock_mg_neg_lista_usd"] = round(kpis["stock_mg_neg_lista_usd"], 2)
    kpis["stock_mg_neg_venta_usd"] = round(kpis["stock_mg_neg_venta_usd"], 2)
    kpis["stock_mg_critico_usd"] = round(kpis["stock_mg_critico_usd"], 2)
    kpis["stock_sin_precio_usd"] = round(kpis["stock_sin_precio_usd"], 2)
    kpis["perdida_latente_usd"] = round(kpis["perdida_latente_usd"], 2)
    kpis["und_comprometidas_riesgo"] = round(kpis["und_comprometidas_riesgo"], 1)
    kpis["skus_filtrados"] = len(items_filtrados)

    return {
        "ok": True,
        "universo": univ,
        "mg_objetivo_pct": round(mg_obj * 100.0, 1),
        "erp_cost_sync": erp_cost_sync,
        "erp_price_sync": erp_price_sync,
        "sedes_catalogo": [{"sede": k, "label": lbl} for k, lbl, _ in SEDE_COL_KEYS],
        "almacenes_catalogo": sorted(almacenes_cat),
        "lineas_catalogo": sorted(lineas_agg.keys()),
        "kpis": kpis,
        "resumen_lineas": resumen_lineas,
        "items_all": items_filtrados,
    }


@router.get("/precios-margen-global")
def api_admin_precios_margen_global(
    universo: str = "repuestos",
    diagnostico: str = "TODOS_PROBLEMAS",
    linea: str = "",
    sede: str = "",
    almacen: str = "",
    moneda: str = "",
    solo_comprometido: int = 0,
    mg_objetivo_pct: float = 35.0,
    buscar: str = "",
    refrescar_erp: int = 0,
    limit: int = 400,
    _user: dict = Depends(_require_solo_admin_pm),
):
    res = _construir_auditoria_precios_mg_global(
        universo=universo,
        diagnostico=diagnostico,
        linea=linea,
        sede=sede,
        almacen=almacen,
        moneda=moneda,
        solo_comprometido=solo_comprometido,
        mg_objetivo_pct=mg_objetivo_pct,
        buscar=buscar,
        refrescar_erp=refrescar_erp,
    )
    lim = max(50, min(2000, int(limit or 400)))
    items = res.pop("items_all")
    res["items"] = items[:lim]
    return res


@router.get("/precios-margen-global/export-csv")
def api_admin_precios_margen_export_csv(
    tipo: str = "plantilla_erp",
    universo: str = "repuestos",
    diagnostico: str = "TODOS_PROBLEMAS",
    linea: str = "",
    sede: str = "",
    almacen: str = "",
    moneda: str = "",
    solo_comprometido: int = 0,
    mg_objetivo_pct: float = 35.0,
    buscar: str = "",
    _user: dict = Depends(_require_solo_admin_pm),
):
    res = _construir_auditoria_precios_mg_global(
        universo=universo,
        diagnostico=diagnostico,
        linea=linea,
        sede=sede,
        almacen=almacen,
        moneda=moneda,
        solo_comprometido=solo_comprometido,
        mg_objetivo_pct=mg_objetivo_pct,
        buscar=buscar,
        refrescar_erp=0,
    )
    buf = _io_pm.StringIO()
    writer = _csv_pm.writer(buf)

    if tipo == "lineas":
        writer.writerow([
            "Linea_Comercial", "SKUs_Con_Stock", "Valor_Stock_USD", "Mg_Lista_Pond_Pct",
            "SKUs_Mg_Negativo_Lista", "SKUs_Mg_Negativo_Venta", "SKUs_Mg_Critico_0_15",
            "SKUs_Sin_Precio_ERP", "Perdida_Latente_USD",
        ])
        for r in res["resumen_lineas"]:
            writer.writerow([
                r["linea"], r["skus"], r["valor_stock_usd"], r["mg_lista_pond_pct"] or 0,
                r["mg_neg_lista"], r["mg_neg_venta"], r["mg_critico"], r["sin_precio"],
                r["perdida_latente_usd"],
            ])
        fname = "resumen_margen_global_por_linea.csv"
    else:
        writer.writerow([
            "SKU", "Descripcion", "Linea", "Familia", "Diagnostico",
            "Moneda_ERP", "Costo_Promedio_Actual_USD", "Ultimo_Costo_Entrada_USD",
            "Fecha_Ultima_Entrada", "Costo_Techo_Pricing_USD", "Fuente_Costo",
            "Precio_Global_Actual_USD",
            "Precio_Actual_Moneda_ERP", "Mg_Lista_Pct", "Ult_Modif_Precio_ERP",
            "Ult_Precio_Venta_USD", "Ult_Fecha_Venta", "Mg_Real_Venta_Pct",
            f"Nuevo_Precio_Sugerido_USD_Mg{int(res['mg_objetivo_pct'])}",
            f"Nuevo_Precio_Moneda_ERP_Mg{int(res['mg_objetivo_pct'])}",
            "Incremento_Requerido_Pct", "Stock_Actual_Nacional", "Stock_Disponible",
            "Stock_Comprometido", "Valor_Stock_Kardex_USD", "Perdida_Latente_USD",
            "Almacenes_Con_Saldo",
        ])
        for it in res["items_all"]:
            writer.writerow([
                it["sku"], it["descripcion"], it["linea"], it["familia"], it["diagnostico"],
                it["moneda_erp"], it.get("costo_promedio_usd", it["costo_unit_usd"]),
                it.get("ultimo_costo_entrada_usd", 0), it.get("fecha_ultima_entrada", "-"),
                it.get("costo_techo_usd", it["costo_unit_usd"]), it.get("fuente_costo", ""),
                it["precio_global_usd"],
                it["precio_moneda_orig"], it["mg_lista_pct"] if it["mg_lista_pct"] is not None else "",
                it["ult_modif_erp"], it["ult_precio_venta_usd"], it["ult_fecha_venta"],
                it["mg_real_pct"] if it["mg_real_pct"] is not None else "",
                it["nuevo_precio_usd"], it["nuevo_precio_mon_erp"], it["inc_req_pct"],
                it["stock_actual"], it["stock_disp"], it["stock_comp"],
                it["valor_stock_usd"], it["perdida_latente_usd"], it["almacenes_detalle"],
            ])
        fname = "plantilla_global_precios_margen_erp.csv"

    data_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return _StreamRespPm(
        _io_pm.BytesIO(data_bytes),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )
@router.get("/precios-margen-global/export-xlsx")
async def api_admin_precios_margen_export_xlsx(
    universo: str = "repuestos",
    diagnostico: str = "TODOS_PROBLEMAS",
    linea: str = "",
    sede: str = "",
    almacen: str = "",
    moneda: str = "",
    solo_comprometido: int = 0,
    mg_objetivo_pct: float = 35.0,
    buscar: str = "",
    _user: dict = Depends(_require_solo_admin_pm),
):
    from datetime import datetime as _dt_xl
    import openpyxl as _oxl
    from openpyxl.styles import Alignment as _Align, Font as _Font, PatternFill as _Fill, Border as _Border, Side as _Side
    from openpyxl.utils import get_column_letter as _col_letter

    async def _leer_csv_interno(tipo_csv: str):
        resp_csv = api_admin_precios_margen_export_csv(
            tipo=tipo_csv,
            universo=universo,
            diagnostico=diagnostico,
            linea=linea,
            sede=sede,
            almacen=almacen,
            moneda=moneda,
            solo_comprometido=solo_comprometido,
            mg_objetivo_pct=mg_objetivo_pct,
            buscar=buscar,
        )
        partes = []
        if hasattr(resp_csv, "body_iterator"):
            async for ch in resp_csv.body_iterator:
                if isinstance(ch, (bytes, bytearray)):
                    partes.append(ch.decode("utf-8-sig", errors="replace"))
                else:
                    partes.append(str(ch))
        elif hasattr(resp_csv, "body"):
            raw_b = resp_csv.body
            partes.append(raw_b.decode("utf-8-sig", errors="replace") if isinstance(raw_b, (bytes, bytearray)) else str(raw_b))
        texto = "".join(partes).lstrip("\ufeff")
        if not texto.strip():
            return []
        primera_linea = texto.splitlines()[0]
        delim = ";" if primera_linea.count(";") > primera_linea.count(",") else ","
        return list(_csv_pm.reader(_io_pm.StringIO(texto), delimiter=delim))

    def _poblar_hoja(ws, filas):
        if not filas:
            ws.append(["Sin registros para los filtros seleccionados"])
            return
        headers = [str(h or "").strip() for h in filas[0]]
        ws.append(headers)

        header_fill = _Fill(start_color="0F172A", end_color="0F172A", fill_type="solid")
        header_font = _Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        zebra_fill = _Fill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
        thin_side = _Side(border_style="thin", color="E2E8F0")
        cell_border = _Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

        cols_texto = set()
        cols_pct = set()
        cols_moneda = set()
        cols_entero = set()

        for idx_c, h_txt in enumerate(headers, 1):
            hu = h_txt.upper()
            cell = ws.cell(row=1, column=idx_c)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = _Align(horizontal="center", vertical="center", wrap_text=True)
            cell.border = cell_border

            if any(k in hu for k in ("SKU", "CODIGO", "COMPONENTE", "DESCRIP", "LINEA", "FAMILIA", "ALMACEN", "SEDE", "MONEDA", "DIAG", "USUARIO", "FECHA", "COMPANIA", "ESTADO")):
                cols_texto.add(idx_c)
            elif "%" in hu or "MG_" in hu or "MARGEN" in hu:
                cols_pct.add(idx_c)
            elif any(k in hu for k in ("COSTO", "PRECIO", "VALOR", "PERDIDA", "VENTA", "USD", "SOLES", "TC")):
                cols_moneda.add(idx_c)
            elif any(k in hu for k in ("STOCK", "COMPROM", "SKUS", "CANT", "UND")):
                cols_entero.add(idx_c)

        max_widths = [len(h) for h in headers]

        for r_idx, row in enumerate(filas[1:], 2):
            vals_out = []
            for c_idx in range(1, len(headers) + 1):
                raw_v = row[c_idx - 1] if (c_idx - 1) < len(row) else ""
                s_v = str(raw_v).strip() if raw_v is not None else ""
                if c_idx in cols_texto or s_v == "" or s_v == "-":
                    val_final = s_v
                else:
                    clean_num = s_v.replace("$", "").replace("%", "").replace(",", "").strip()
                    try:
                        f_v = float(clean_num)
                        val_final = int(f_v) if (c_idx in cols_entero and f_v.is_integer()) else f_v
                    except ValueError:
                        val_final = s_v
                vals_out.append(val_final)
                w_len = len(s_v)
                if w_len > max_widths[c_idx - 1]:
                    max_widths[c_idx - 1] = w_len

            ws.append(vals_out)
            is_zebra = (r_idx % 2 == 1)
            for c_idx in range(1, len(headers) + 1):
                cell = ws.cell(row=r_idx, column=c_idx)
                cell.border = cell_border
                if is_zebra:
                    cell.fill = zebra_fill
                if c_idx in cols_texto:
                    cell.number_format = "@"
                elif isinstance(cell.value, (int, float)):
                    if c_idx in cols_moneda:
                        cell.number_format = "#,##0.00"
                    elif c_idx in cols_pct:
                        cell.number_format = "0.0"
                    elif c_idx in cols_entero:
                        cell.number_format = "#,##0"

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = f"A1:{_col_letter(len(headers))}{len(filas)}"
        ws.row_dimensions[1].height = 24
        for c_idx, mw in enumerate(max_widths, 1):
            ws.column_dimensions[_col_letter(c_idx)].width = min(max(mw + 3, 11), 46)

    filas_skus = await _leer_csv_interno("plantilla_erp")
    filas_lineas = await _leer_csv_interno("lineas")

    wb = _oxl.Workbook()
    ws_skus = wb.active
    ws_skus.title = "SKUs_Filtrados"
    _poblar_hoja(ws_skus, filas_skus)

    ws_lin = wb.create_sheet(title="Resumen_Lineas")
    _poblar_hoja(ws_lin, filas_lineas)

    out_buf = _io_pm.BytesIO()
    wb.save(out_buf)
    out_buf.seek(0)

    diag_clean = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in (diagnostico or "ALL").upper())
    fecha_tag = _dt_xl.now().strftime("%Y%m%d_%H%M")
    filename = f"Auditoria_Precios_{diag_clean}_{fecha_tag}.xlsx"

    return _StreamRespPm(
        out_buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
# === [MODULO_ADMIN_PRECIOS_MG_END] ===

# === [MODULO_EQUIVALENCIAS_ML_START] ===
from app_embudo.domains.equivalencias_ml.router import router as _equivalencias_ml_router
router.include_router(_equivalencias_ml_router)
# === [MODULO_EQUIVALENCIAS_ML_END] ===

# === [MODULO_METAS_ANUALES_START] ===
from app_embudo.domains.metas_admin.router import router as _metas_anuales_router
router.include_router(_metas_anuales_router)
# === [MODULO_METAS_ANUALES_END] ===
