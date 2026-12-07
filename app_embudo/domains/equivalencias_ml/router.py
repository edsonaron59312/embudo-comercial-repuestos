import csv
import io
import json
import sqlite3
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app_embudo.config import DB_CACHE
from app_embudo.core.security import require_roles
from app_embudo.domains.equivalencias_ml.engine import (
    _asegurar_tabla_feedback,
    buscar_equivalencias_hibrido,
    cargar_artefacto_en_memoria,
    entrenar_y_construir_indice_equivalencias,
    registrar_feedback_equivalencia,
)

router = APIRouter(prefix="/equivalencias", tags=["equivalencias_ml"])

_require_lectura_eq = require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL")
_require_admin_eq = require_roles("ADMIN_MAESTRO")


class FeedbackEquivPayload(BaseModel):
    sku_a: str
    sku_b: str
    decision: str
    motivo: str = ""


def _asegurar_tablas_equivalencias() -> dict:
    with sqlite3.connect(DB_CACHE) as con:
        cols = [r[1] for r in con.execute("PRAGMA table_info(ml_equivalencias_grupos)").fetchall()]
        if "pack_clase" in cols:
            row = con.execute("SELECT valor FROM ml_equivalencias_meta WHERE clave='resumen_modelo'").fetchone()
            if row and row[0]:
                return json.loads(row[0])
    return entrenar_y_construir_indice_equivalencias(forzar_erp=False)


@router.get("/resumen")
def api_equivalencias_resumen(
    vista: str = "rescate",
    linea: str = "",
    origen: str = "",
    pack_clase: str = "",
    buscar: str = "",
    limit: int = 300,
    _user: dict = Depends(_require_lectura_eq),
):
    resumen = _asegurar_tablas_equivalencias()
    lim = max(30, min(1000, int(limit or 300)))
    lin_f = linea.strip().upper()
    orig_f = origen.strip().upper()
    pack_f = pack_clase.strip().upper()
    busc_f = buscar.strip().upper()

    with sqlite3.connect(DB_CACHE) as con:
        con.row_factory = sqlite3.Row
        _asegurar_tabla_feedback(con)

        lineas_cat = [
            str(r[0]) for r in con.execute(
                "SELECT DISTINCT linea_lider FROM ml_equivalencias_grupos WHERE TRIM(COALESCE(linea_lider,'')) <> '' ORDER BY 1"
            ).fetchall()
        ]
        feedback_list = [
            dict(r) for r in con.execute(
                "SELECT * FROM ml_equivalencias_feedback ORDER BY creado_en DESC LIMIT 100"
            ).fetchall()
        ]

        if vista == "rescate":
            sql = "SELECT * FROM ml_equivalencias_rescate WHERE 1=1"
            params = []
            if lin_f:
                sql += " AND UPPER(linea_desc) = ?"
                params.append(lin_f)
            if orig_f:
                sql += " AND UPPER(tipo_origen) = ?"
                params.append(orig_f)
            if pack_f:
                sql += " AND UPPER(pack_clase) = ?"
                params.append(pack_f)
            if busc_f:
                sql += " AND (UPPER(sku_agotado) LIKE ? OR UPPER(sku_disponible) LIKE ? OR UPPER(desc_agotado) LIKE ? OR UPPER(almacenes_hermano) LIKE ?)"
                lk = f"%{busc_f}%"
                params.extend([lk, lk, lk, lk])
            sql += " ORDER BY caja_rescatable_usd DESC LIMIT ?"
            params.append(lim)
            items = [dict(r) for r in con.execute(sql, params).fetchall()]
        else:
            sql = "SELECT * FROM ml_equivalencias_grupos WHERE 1=1"
            params = []
            if vista == "arbitraje":
                sql += " AND (tiene_arbitraje = 1 OR tiene_heredable = 1)"
            elif vista == "heredable":
                sql += " AND tiene_heredable = 1"
            elif vista == "canibalizacion":
                sql += " AND tiene_canibalizacion = 1"

            if lin_f:
                sql += " AND UPPER(linea_lider) = ?"
                params.append(lin_f)
            if orig_f:
                sql += " AND UPPER(tipo_origen) = ?"
                params.append(orig_f)
            if pack_f:
                sql += " AND UPPER(pack_clase) = ?"
                params.append(pack_f)
            if busc_f:
                sql += " AND (UPPER(skus_resumen) LIKE ? OR UPPER(descripcion_lider) LIKE ? OR UPPER(grupo_id) LIKE ?)"
                lk = f"%{busc_f}%"
                params.extend([lk, lk, lk])

            if vista in ("arbitraje", "heredable"):
                sql += " ORDER BY tiene_heredable DESC, spread_precio_pct DESC, spread_costo_pct DESC, valor_stock_usd DESC LIMIT ?"
            else:
                sql += " ORDER BY valor_stock_usd DESC, venta_2026_usd DESC LIMIT ?"
            params.append(lim)
            items = [dict(r) for r in con.execute(sql, params).fetchall()]

    return {
        "ok": True,
        "vista": vista,
        "modelo": resumen,
        "lineas_catalogo": lineas_cat,
        "feedback_humano": feedback_list,
        "items": items,
    }


@router.get("/buscar")
def api_equivalencias_buscar(
    q: str = "",
    solo_con_stock: int = 0,
    pack_clase: str = "",
    limit: int = 25,
    _user: dict = Depends(_require_lectura_eq),
):
    return buscar_equivalencias_hibrido(
        query=q,
        solo_con_stock_grupo=(int(solo_con_stock) == 1),
        pack_clase=pack_clase,
        top_k=max(5, min(60, int(limit or 25))),
    )


@router.get("/grupo/{grupo_id}")
def api_equivalencias_detalle_grupo(
    grupo_id: str,
    _user: dict = Depends(_require_lectura_eq),
):
    gid = str(grupo_id or "").strip().upper()
    with sqlite3.connect(DB_CACHE) as con:
        con.row_factory = sqlite3.Row
        grp = con.execute("SELECT * FROM ml_equivalencias_grupos WHERE grupo_id = ?", (gid,)).fetchone()
        if not grp:
            raise HTTPException(status_code=404, detail="Grupo de equivalencia no encontrado")
        miembros = [
            dict(r) for r in con.execute(
                "SELECT * FROM ml_equivalencias_miembros WHERE grupo_id = ? ORDER BY es_lider DESC, stock_disp DESC",
                (gid,),
            ).fetchall()
        ]
        pares = [
            dict(r) for r in con.execute(
                "SELECT * FROM ml_equivalencias_pares WHERE grupo_id = ? ORDER BY confianza_pct DESC",
                (gid,),
            ).fetchall()
        ]
    return {"ok": True, "grupo": dict(grp), "miembros": miembros, "pares": pares}


@router.post("/feedback")
def api_equivalencias_feedback(
    payload: FeedbackEquivPayload,
    user: dict = Depends(_require_admin_eq),
):
    try:
        usr = str(user.get("username") or user.get("nombre") or "ADMIN_MAESTRO")
        return registrar_feedback_equivalencia(
            sku_1=payload.sku_a,
            sku_2=payload.sku_b,
            decision=payload.decision,
            usuario=usr,
            motivo=payload.motivo,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/reentrenar")
def api_equivalencias_reentrenar(
    sync_spring: int = 1,
    _user: dict = Depends(_require_admin_eq),
):
    resumen = entrenar_y_construir_indice_equivalencias(forzar_erp=(int(sync_spring) == 1))
    cargar_artefacto_en_memoria()
    return {"ok": True, "modelo": resumen}


@router.get("/export-csv")
def api_equivalencias_export_csv(
    tipo: str = "rescate",
    linea: str = "",
    origen: str = "",
    pack_clase: str = "",
    buscar: str = "",
    _user: dict = Depends(_require_lectura_eq),
):
    _asegurar_tablas_equivalencias()
    lin_f = linea.strip().upper()
    orig_f = origen.strip().upper()
    pack_f = pack_clase.strip().upper()
    busc_f = buscar.strip().upper()

    buf = io.StringIO()
    writer = csv.writer(buf)

    with sqlite3.connect(DB_CACHE) as con:
        con.row_factory = sqlite3.Row
        if tipo == "rescate":
            sql = "SELECT * FROM ml_equivalencias_rescate WHERE 1=1"
            params = []
            if lin_f:
                sql += " AND UPPER(linea_desc) = ?"
                params.append(lin_f)
            if orig_f:
                sql += " AND UPPER(tipo_origen) = ?"
                params.append(orig_f)
            if pack_f:
                sql += " AND UPPER(pack_clase) = ?"
                params.append(pack_f)
            if busc_f:
                lk = f"%{busc_f}%"
                sql += " AND (UPPER(sku_agotado) LIKE ? OR UPPER(sku_disponible) LIKE ? OR UPPER(desc_agotado) LIKE ?)"
                params.extend([lk, lk, lk])
            sql += " ORDER BY caja_rescatable_usd DESC"
            writer.writerow([
                "Grupo_ID", "SKU_Agotado", "Descripcion_Agotado", "Presentacion", "Linea",
                "Cotizaciones_Hist", "Und_Vendidas_2026", "SKU_Hermano_Disponible",
                "Descripcion_Hermano", "Stock_Disp_Hermano", "Almacenes_Con_Saldo",
                "Costo_Hermano_USD", "Precio_Hermano_USD", "Origen_Vinculo",
                "Confianza_Pct", "Caja_Rescatable_USD",
            ])
            for r in con.execute(sql, params):
                writer.writerow([
                    r["grupo_id"], r["sku_agotado"], r["desc_agotado"], r["presentacion"], r["linea_desc"],
                    r["cots_hist"], r["und_2026"], r["sku_disponible"], r["desc_disponible"],
                    r["stock_disp_hermano"], r["almacenes_hermano"], r["costo_hermano_usd"],
                    r["precio_hermano_usd"], r["tipo_origen"], r["confianza_pct"], r["caja_rescatable_usd"],
                ])
            fname = "rescate_quiebres_equivalencias_v2.csv"
        else:
            sql = """
                SELECT m.*, g.tipo_origen, g.spread_costo_pct, g.spread_precio_pct,
                       g.tiene_arbitraje, g.tiene_heredable, g.precio_max_usd AS precio_ref_grupo
                FROM ml_equivalencias_miembros m
                JOIN ml_equivalencias_grupos g ON g.grupo_id = m.grupo_id
                WHERE 1=1
            """
            params = []
            if tipo == "arbitraje":
                sql += " AND (g.tiene_arbitraje = 1 OR g.tiene_heredable = 1)"
            if lin_f:
                sql += " AND UPPER(g.linea_lider) = ?"
                params.append(lin_f)
            if orig_f:
                sql += " AND UPPER(g.tipo_origen) = ?"
                params.append(orig_f)
            if pack_f:
                sql += " AND UPPER(g.pack_clase) = ?"
                params.append(pack_f)
            sql += " ORDER BY g.valor_stock_usd DESC, m.grupo_id, m.es_lider DESC"
            writer.writerow([
                "Grupo_ID", "SKU", "Es_Lider", "Origen_Grupo", "Vinculo_Miembro",
                "Confianza_Pct", "Descripcion", "Presentacion", "Linea", "Numero_Parte", "Unidad",
                "Stock_Actual", "Stock_Disponible", "Almacenes", "Costo_Kardex_USD",
                "Precio_Global_USD", "Moneda_ERP", "Precio_Ref_Hermano_USD",
                "Spread_Costo_Grupo_Pct", "Spread_Precio_Grupo_Pct", "Taxonomia_Foton",
            ])
            for r in con.execute(sql, params):
                writer.writerow([
                    r["grupo_id"], r["sku"], r["es_lider"], r["tipo_origen"], r["fuente_vinculo"],
                    r["confianza_pct"], r["descripcion"], r["presentacion"], r["linea_desc"], r["numero_parte"],
                    r["unidad_cod"], r["stock_actual"], r["stock_disp"], r["almacenes_detalle"],
                    r["costo_usd"], r["precio_global_usd"], r["moneda_erp"], r["precio_ref_grupo"],
                    r["spread_costo_pct"], r["spread_precio_pct"], r["taxonomia_foton"],
                ])
            fname = "catalogo_familias_equivalentes_v2.csv"

    data_bytes = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return StreamingResponse(
        io.BytesIO(data_bytes),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )
