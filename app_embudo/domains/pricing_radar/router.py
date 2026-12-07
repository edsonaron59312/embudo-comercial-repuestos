from fastapi import Depends
import os
import re
from fastapi import APIRouter, Header, HTTPException, Request

from app_embudo.config import ASESORES_REPUESTOS
from app_embudo.core.security import get_current_user, require_roles
from app_embudo.core.settings import settings

router = APIRouter(prefix="/api", tags=["pricing_radar"], dependencies=[Depends(require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS"))])


def _clasificar_intercompany(ruc_raw: str, nombre_raw: str) -> str:
    ruc = str(ruc_raw or "").strip()
    nom = str(nombre_raw or "").strip().upper()
    if "20548366942" in ruc or "TRACUSA" in nom:
        return "TRACUSA"
    if "20517501019" in ruc or "GLOBAL BUS" in nom:
        return "GLOBAL_BUS"
    if (
        "20293774308" in ruc
        or "TRACTO CAMIONES" in nom
        or "SUPER TOLVAS" in nom
        or "TRACTO FINANCE" in nom
        or "TRACTO INMOBILIARIA" in nom
        or "MARTINEZ MOTORS" in nom
        or "MARTINEZ BUS" in nom
    ):
        return "OTRA_VINCULADA"
    return ""


def _pasa_filtro_intercompany(grupo_ic: str, modo_filtro: str) -> bool:
    modo = str(modo_filtro or "excluir").strip().lower()
    if modo == "excluir":
        return grupo_ic == ""
    if modo == "solo":
        return grupo_ic != ""
    if modo == "solo_tracusa":
        return grupo_ic == "TRACUSA"
    if modo == "solo_globalbus":
        return grupo_ic == "GLOBAL_BUS"
    return True


def _sql_condicion_intercompany(col_ruc: str, col_nom: str, modo_filtro: str) -> str:
    modo = str(modo_filtro or "excluir").strip().lower()
    cond_tracusa = f"(COALESCE({col_ruc}, '') LIKE '%20548366942%' OR UPPER(COALESCE({col_nom}, '')) LIKE '%TRACUSA%')"
    cond_global = f"(COALESCE({col_ruc}, '') LIKE '%20517501019%' OR UPPER(COALESCE({col_nom}, '')) LIKE '%GLOBAL BUS%')"
    cond_otras = (
        f"(COALESCE({col_ruc}, '') LIKE '%20293774308%'"
        f" OR UPPER(COALESCE({col_nom}, '')) LIKE '%TRACTO CAMIONES%'"
        f" OR UPPER(COALESCE({col_nom}, '')) LIKE '%SUPER TOLVAS%'"
        f" OR UPPER(COALESCE({col_nom}, '')) LIKE '%TRACTO FINANCE%'"
        f" OR UPPER(COALESCE({col_nom}, '')) LIKE '%TRACTO INMOBILIARIA%'"
        f" OR UPPER(COALESCE({col_nom}, '')) LIKE '%MARTINEZ MOTORS%'"
        f" OR UPPER(COALESCE({col_nom}, '')) LIKE '%MARTINEZ BUS%')"
    )
    cond_any = f"({cond_tracusa} OR {cond_global} OR {cond_otras})"

    if modo == "excluir":
        return f"NOT {cond_any}"
    if modo == "solo":
        return cond_any
    if modo == "solo_tracusa":
        return cond_tracusa
    if modo == "solo_globalbus":
        return cond_global
    return "1=1"


@router.get("/radar_margen_diario")
def obtener_radar_margen_diario(
    area: str = "repuestos",
    modo_fecha: str = "dia",
    dia: str = "",
    fecha_inicio: str = "",
    fecha_fin: str = "",
    mes: str = "",
    umbral: float = 15.0,
    solo_alertas: int = 1,
    incluir_nc: int = 0,
    asesor: str = "",
    objetivo_mg: float = 35.0,
    filtro_tracusa: str = "excluir",
    request: Request = None,
    authorization: str = Header(default=""),
):
    _user = get_current_user(request)
    if _user.get("rol") not in {"ADMIN_MAESTRO", "GERENCIA_REPUESTOS"}:
        raise HTTPException(
            status_code=403,
            detail="Acceso restringido: solo ADMIN_MAESTRO y GERENCIA_REPUESTOS pueden ver el Radar de Margen",
        )
    import sqlite3
    from collections import defaultdict

    db_path = settings.db_cache
    if not os.path.exists(db_path):
        return {"ok": False, "error": "Base de datos no encontrada"}

    cods_repuestos = {"001"}
    if isinstance(ASESORES_REPUESTOS, dict):
        for k in ASESORES_REPUESTOS.keys():
            s = str(k).strip()
            cods_repuestos.add(s.zfill(3) if s.isdigit() else s)
    elif isinstance(ASESORES_REPUESTOS, (list, set, tuple)):
        for k in ASESORES_REPUESTOS:
            s = str(k).strip()
            cods_repuestos.add(s.zfill(3) if s.isdigit() else s)

    def clasificar_area(cod_raw, vend_raw):
        c = str(cod_raw or "").strip()
        c_norm = c.zfill(3) if c.isdigit() else c
        v_up = str(vend_raw or "").strip().upper()
        if "SINIESTRO" in v_up or c_norm in {"090", "091", "092"}:
            return "siniestros"
        if "TALLER" in v_up or c_norm in {"017", "088", "089", "930", "152"}:
            return "taller"
        if c_norm in cods_repuestos or "OFICINA LIMA" in v_up:
            return "repuestos"
        return "otros"

    with sqlite3.connect(db_path) as con:
        con.row_factory = sqlite3.Row
        cols_info = [r[1] for r in con.execute("PRAGMA table_info(velocimetro_oficial_detalle)").fetchall()]
        cols_low = {c.lower(): c for c in cols_info}

        def pick(candidates, default_sql="''"):
            for cand in candidates:
                if cand.lower() in cols_low:
                    return cols_low[cand.lower()]
            return default_sql

        col_fecha = pick(["fecha"], "''")
        col_fhora = pick(["fecha_hora", "fecha"], "''")
        col_comp = pick(["comprobante", "nro_documento", "documento"], "''")
        col_tipo = pick(["tipo_comprobante", "tipo_doc", "tipo"], "'FA'")
        col_vend = pick(["vendedor", "asesor"], "''")
        col_idv = pick(["id_vendedor", "cod_asesor"], "''")
        col_cli = pick(["cliente_nombre", "cliente"], "''")
        col_ruc = pick(["cliente_ruc", "ruc"], "''")
        col_cod = pick(["codigo_repuesto", "item", "cod_item", "codigo", "sku", "articulo"], "''")
        col_desc = pick(["descripcion_repuesto", "descripcion", "desc_item", "repuesto", "nombre_item"], "''")
        col_cant = pick(["cantidad", "cant", "qty"], "1")
        col_sede = pick(["sede", "ubi", "sucursal", "almacen", "zona"], "''")
        col_venta = pick(["venta_neta_usd", "venta_usd", "monto_usd"], "0")
        col_costo = pick(["costo_usd", "costo_total_usd", "costo"], "0")

        row_max = con.execute(
            f"SELECT MAX(substr(CAST({col_fecha} AS TEXT), 1, 10)) AS max_f FROM velocimetro_oficial_detalle"
        ).fetchone()
        max_fecha = str(row_max["max_f"] or "")[:10] if row_max else ""

        modo_clean = (modo_fecha or "dia").strip().lower()
        area_clean = (area or "repuestos").strip().lower()
        where_sql = ""
        params = []
        etiqueta_periodo = ""

        if modo_clean == "mes":
            mes_clean = (mes or "").strip().replace("_", "-")[:7]
            if not mes_clean and max_fecha:
                mes_clean = max_fecha[:7]
            where_sql = f"substr(CAST({col_fecha} AS TEXT), 1, 7) = ?"
            params = [mes_clean]
            etiqueta_periodo = f"Mes {mes_clean}"
        elif modo_clean == "rango":
            f_ini = (fecha_inicio or "").strip()[:10] or (max_fecha[:8] + "01" if max_fecha else "")
            f_fin = (fecha_fin or "").strip()[:10] or max_fecha
            if f_ini and f_fin and f_ini > f_fin:
                f_ini, f_fin = f_fin, f_ini
            where_sql = f"substr(CAST({col_fecha} AS TEXT), 1, 10) BETWEEN ? AND ?"
            params = [f_ini, f_fin]
            etiqueta_periodo = f"{f_ini} al {f_fin}"
        else:
            dia_clean = (dia or "").strip()[:10] or max_fecha
            where_sql = f"substr(CAST({col_fecha} AS TEXT), 1, 10) = ?"
            params = [dia_clean]
            etiqueta_periodo = dia_clean

        if not params or not params[0]:
            return {
                "ok": True,
                "dia": "",
                "etiqueta_periodo": "",
                "kpis": {},
                "asesores": [],
                "bandas": [],
                "top_asesores": [],
                "top_skus": [],
                "top_clientes": [],
                "items": [],
            }

        q = f"""
            SELECT
                substr(CAST({col_fecha} AS TEXT), 1, 10) AS fecha_doc,
                {col_fhora} AS fecha_hora,
                {col_comp} AS comprobante,
                {col_tipo} AS tipo_comprobante,
                {col_idv} AS id_vendedor,
                {col_vend} AS vendedor,
                {col_sede} AS sede,
                {col_cli} AS cliente,
                {col_ruc} AS cliente_ruc,
                {col_cod} AS codigo,
                {col_desc} AS descripcion,
                {col_cant} AS cantidad,
                COALESCE({col_venta}, 0) AS venta_usd,
                COALESCE({col_costo}, 0) AS costo_usd
            FROM velocimetro_oficial_detalle
            WHERE {where_sql}
        """
        rows = con.execute(q, params).fetchall()

    items_all = []
    asesores_set = set()
    asesor_filt = (asesor or "").strip().upper()
    ft_clean = (filtro_tracusa or "excluir").strip().lower()

    bandas_def = [
        ("neg", "< 0% (Perdida)"),
        ("b0_15", "0% a 15%"),
        ("b15_25", "15% a 25%"),
        ("b25_35", "25% a 35%"),
        ("b35_mas", ">= 35% (Meta)"),
    ]
    bandas_acc = {k: {"key": k, "label": lbl, "ops": 0, "venta_usd": 0.0} for k, lbl in bandas_def}

    for r in rows:
        tipo = str(r["tipo_comprobante"] or "").strip().upper()
        venta = float(r["venta_usd"] or 0.0)
        costo = float(r["costo_usd"] or 0.0)
        vend = str(r["vendedor"] or "").strip()
        area_row = clasificar_area(r["id_vendedor"], vend)

        if area_clean != "todos" and area_row != area_clean:
            continue
        if not incluir_nc and (tipo == "NC" or venta < 0):
            continue
        if venta == 0 and costo == 0:
            continue

        grupo_ic = _clasificar_intercompany(r["cliente_ruc"], r["cliente"])
        if not _pasa_filtro_intercompany(grupo_ic, ft_clean):
            continue

        if vend:
            asesores_set.add(vend)
        if asesor_filt and asesor_filt not in vend.upper():
            continue

        margen_usd = venta - costo
        margen_pct = round((margen_usd / venta) * 100.0, 2) if venta != 0 else 0.0
        oportunidad_usd = round(max(0.0, (venta * (objetivo_mg / 100.0)) - margen_usd), 2) if venta > 0 else 0.0

        if margen_pct < 0:
            bkey = "neg"
        elif margen_pct < 15.0:
            bkey = "b0_15"
        elif margen_pct < 25.0:
            bkey = "b15_25"
        elif margen_pct < 35.0:
            bkey = "b25_35"
        else:
            bkey = "b35_mas"

        bandas_acc[bkey]["ops"] += 1
        bandas_acc[bkey]["venta_usd"] += venta

        fhora = str(r["fecha_hora"] or "")
        hora = fhora[11:16] if len(fhora) >= 16 else ""
        cant_val = float(r["cantidad"] or 0.0)

        items_all.append({
            "area": area_row.upper(),
            "fecha": str(r["fecha_doc"] or ""),
            "hora": hora,
            "comprobante": str(r["comprobante"] or ""),
            "tipo": tipo,
            "vendedor": vend or "-",
            "sede": str(r["sede"] or "-"),
            "cliente": str(r["cliente"] or "-"),
            "codigo": str(r["codigo"] or "-"),
            "descripcion": str(r["descripcion"] or "-"),
            "cantidad": round(cant_val, 2),
            "costo_unit_usd": round(costo / cant_val, 2) if cant_val != 0 else round(costo, 2),
            "venta_unit_usd": round(venta / cant_val, 2) if cant_val != 0 else round(venta, 2),
            "venta_usd": round(venta, 2),
            "costo_usd": round(costo, 2),
            "margen_usd": round(margen_usd, 2),
            "margen_pct": margen_pct,
            "oportunidad_usd": oportunidad_usd,
        })

    tot_venta = round(sum(x["venta_usd"] for x in items_all), 2)
    tot_costo = round(sum(x["costo_usd"] for x in items_all), 2)
    tot_mg = round(tot_venta - tot_costo, 2)
    tot_mg_pct = round((tot_mg / tot_venta) * 100.0, 2) if tot_venta != 0 else 0.0

    negativos = [x for x in items_all if x["margen_pct"] < 0]
    bajos = [x for x in items_all if 0 <= x["margen_pct"] < umbral]
    alertas = [x for x in items_all if x["margen_pct"] < umbral]
    oportunidad_tot = round(sum(x["oportunidad_usd"] for x in alertas), 2)

    def top_agrupado(lista, key_fn, label_fn):
        acc = defaultdict(lambda: {"label": "", "ops": 0, "venta_usd": 0.0, "margen_usd": 0.0, "oportunidad_usd": 0.0})
        for x in lista:
            k = key_fn(x)
            acc[k]["label"] = label_fn(x)
            acc[k]["ops"] += 1
            acc[k]["venta_usd"] += x["venta_usd"]
            acc[k]["margen_usd"] += x["margen_usd"]
            acc[k]["oportunidad_usd"] += x["oportunidad_usd"]
        out = []
        for k, d in acc.items():
            v = d["venta_usd"]
            out.append({
                "key": k,
                "label": d["label"],
                "ops": d["ops"],
                "venta_usd": round(v, 2),
                "margen_pct": round((d["margen_usd"] / v) * 100.0, 1) if v != 0 else 0.0,
                "oportunidad_usd": round(d["oportunidad_usd"], 2),
            })
        out.sort(key=lambda r: (-r["oportunidad_usd"], r["margen_pct"]))
        return out[:5]

    top_asesores = top_agrupado(alertas, lambda x: x["vendedor"], lambda x: x["vendedor"])
    top_skus = top_agrupado(alertas, lambda x: x["codigo"], lambda x: f"{x['codigo']} - {x['descripcion'][:32]}")
    top_clientes = top_agrupado(alertas, lambda x: x["cliente"], lambda x: x["cliente"])

    bandas = []
    tot_ops = max(1, len(items_all))
    for k, _ in bandas_def:
        b = bandas_acc[k]
        bandas.append({
            "key": b["key"],
            "label": b["label"],
            "ops": b["ops"],
            "pct_ops": round((b["ops"] / tot_ops) * 100.0, 1),
            "venta_usd": round(b["venta_usd"], 2),
        })

    lista_salida = alertas if int(solo_alertas) == 1 else items_all
    lista_salida.sort(key=lambda x: (x["margen_pct"], -x["oportunidad_usd"]))

    return {
        "ok": True,
        "area": area_clean,
        "modo_fecha": modo_clean,
        "dia": max_fecha if modo_clean == "dia" and not dia else (dia or max_fecha),
        "mes": (mes or max_fecha[:7]),
        "etiqueta_periodo": etiqueta_periodo,
        "umbral": umbral,
        "objetivo_mg": objetivo_mg,
        "asesores": sorted(asesores_set),
        "bandas": bandas,
        "top_asesores": top_asesores,
        "top_skus": top_skus,
        "top_clientes": top_clientes,
        "kpis": {
            "total_ops": len(items_all),
            "venta_usd": tot_venta,
            "costo_usd": tot_costo,
            "margen_usd": tot_mg,
            "margen_pct": tot_mg_pct,
            "negativos_cnt": len(negativos),
            "negativos_usd": round(sum(x["margen_usd"] for x in negativos), 2),
            "bajos_cnt": len(bajos),
            "bajos_venta_usd": round(sum(x["venta_usd"] for x in bajos), 2),
            "alertas_cnt": len(alertas),
            "oportunidad_usd": oportunidad_tot,
        },
        "items": lista_salida,
    }


@router.get("/radar_preventivo")
def obtener_radar_preventivo(
    request: Request,
    mes: str = "",
    umbral: float = 10.0,
    filtro_tracusa: str = "excluir",
    authorization: str = Header(default=""),
):
    import sqlite3

    _user = get_current_user(request)
    if _user.get("rol") not in {"ADMIN_MAESTRO", "GERENCIA_REPUESTOS"}:
        raise HTTPException(status_code=403, detail="Acceso restringido")

    db_path = settings.db_cache
    if not os.path.exists(db_path):
        return {"ok": False, "error": "Base de datos no encontrada"}

    cond_ic_det = _sql_condicion_intercompany("cliente_ruc", "cliente_nombre", filtro_tracusa)
    cond_ic_doc = _sql_condicion_intercompany("Cliente_RUC", "Cliente_Nombre", filtro_tracusa)

    with sqlite3.connect(db_path) as con:
        con.row_factory = sqlite3.Row
        tablas = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}

        mes_clean = (mes or "").strip().replace("_", "-")[:7]
        if not mes_clean:
            row_m = con.execute("SELECT MAX(substr(CAST(fecha AS TEXT), 1, 7)) AS m FROM velocimetro_oficial_detalle").fetchone()
            mes_clean = row_m["m"] if row_m and row_m["m"] else "2026-12"
        mes_tbl = mes_clean.replace("-", "_")

        q_skus = f"""
            SELECT
                codigo_repuesto AS codigo,
                MAX(descripcion_repuesto) AS descripcion,
                COUNT(*) AS ops,
                COUNT(DISTINCT vendedor) AS asesores_cnt,
                ROUND(AVG(CASE WHEN COALESCE(cantidad, 1) != 0 THEN costo_usd / COALESCE(cantidad, 1) ELSE costo_usd END), 2) AS costo_prom,
                ROUND(AVG(CASE WHEN COALESCE(cantidad, 1) != 0 THEN venta_neta_usd / COALESCE(cantidad, 1) ELSE venta_neta_usd END), 2) AS venta_prom,
                ROUND(SUM(venta_neta_usd), 2) AS venta_total,
                ROUND(((SUM(venta_neta_usd) - SUM(costo_usd)) / NULLIF(SUM(venta_neta_usd), 0)) * 100.0, 2) AS mg_prom_pct
            FROM velocimetro_oficial_detalle
            WHERE substr(CAST(fecha AS TEXT), 1, 7) = ?
              AND UPPER(COALESCE(tipo_comprobante, '')) != 'NC'
              AND COALESCE(venta_neta_usd, 0) > 0
              AND {cond_ic_det}
              AND (((venta_neta_usd - costo_usd) / venta_neta_usd) * 100.0) < ?
            GROUP BY codigo_repuesto
            HAVING COUNT(*) >= 2
            ORDER BY ops DESC, venta_total DESC
            LIMIT 50
        """
        skus_desfasados = []
        for r in con.execute(q_skus, [mes_clean, float(umbral)]).fetchall():
            c_prom = float(r["costo_prom"] or 0)
            skus_desfasados.append({
                "codigo": r["codigo"] or "-",
                "descripcion": r["descripcion"] or "-",
                "ops": int(r["ops"] or 0),
                "asesores_cnt": int(r["asesores_cnt"] or 0),
                "costo_prom": round(c_prom, 2),
                "venta_prom": round(float(r["venta_prom"] or 0), 2),
                "venta_total": round(float(r["venta_total"] or 0), 2),
                "mg_prom_pct": round(float(r["mg_prom_pct"] or 0), 1),
                "precio_sug_35": round(c_prom / 0.65, 2) if c_prom > 0 else 0.0,
            })

        pedidos_riesgo = []
        tbl_ped = f"pedidos_{mes_tbl}"
        if tbl_ped in tablas:
            q_ped = f"""
                SELECT
                    Nro_Pedido AS doc,
                    substr(CAST(Fecha_Pedido AS TEXT), 1, 10) AS fecha,
                    COALESCE(Asesor, '') AS asesor,
                    COALESCE(Cliente_Nombre, '') AS cliente,
                    COALESCE(Codigo_Repuesto, '') AS codigo,
                    COALESCE(Descripcion_Repuesto, '') AS descripcion,
                    COALESCE(Cantidad_Pedida, 1) AS cantidad,
                    COALESCE(Costo_Ref_Unit_USD, 0) AS costo_unit,
                    COALESCE(Precio_Pedido_Unit_USD, 0) AS venta_unit,
                    ROUND(((Precio_Pedido_Unit_USD - Costo_Ref_Unit_USD) / Precio_Pedido_Unit_USD) * 100.0, 2) AS mg_pct
                FROM {tbl_ped}
                WHERE COALESCE(Tiene_Factura, 0) = 0
                  AND UPPER(COALESCE(Estado_Pedido, '')) NOT IN ('ANULADO', 'AN', 'RECHAZADO')
                  AND COALESCE(Costo_Ref_Unit_USD, 0) > 0
                  AND COALESCE(Precio_Pedido_Unit_USD, 0) > 0
                  AND {cond_ic_doc}
                  AND (((Precio_Pedido_Unit_USD - Costo_Ref_Unit_USD) / Precio_Pedido_Unit_USD) * 100.0) < ?
                ORDER BY mg_pct ASC, Fecha_Pedido DESC
                LIMIT 100
            """
            for r in con.execute(q_ped, [float(umbral)]).fetchall():
                pedidos_riesgo.append(dict(r))

        cotiz_riesgo = []
        tbl_cot = f"cotizaciones_{mes_tbl}"
        if tbl_cot in tablas:
            q_cot = f"""
                SELECT
                    Nro_Cotizacion AS doc,
                    substr(CAST(Fecha_Cotizacion AS TEXT), 1, 10) AS fecha,
                    COALESCE(Asesor_Cotizo, '') AS asesor,
                    COALESCE(Cliente_Nombre, '') AS cliente,
                    COALESCE(Codigo_Repuesto, '') AS codigo,
                    COALESCE(Descripcion_Repuesto, '') AS descripcion,
                    COALESCE(Cantidad_Cotizada, 1) AS cantidad,
                    COALESCE(Costo_Ref_Unit_USD, 0) AS costo_unit,
                    COALESCE(Precio_Cotizado_Unit_USD, 0) AS venta_unit,
                    ROUND(((Precio_Cotizado_Unit_USD - Costo_Ref_Unit_USD) / Precio_Cotizado_Unit_USD) * 100.0, 2) AS mg_pct
                FROM {tbl_cot}
                WHERE COALESCE(Tiene_Factura, 0) = 0
                  AND UPPER(COALESCE(Estado_Cotizacion, '')) NOT IN ('ANULADO', 'AN', 'RECHAZADO')
                  AND COALESCE(Costo_Ref_Unit_USD, 0) > 0
                  AND COALESCE(Precio_Cotizado_Unit_USD, 0) > 0
                  AND {cond_ic_doc}
                  AND (((Precio_Cotizado_Unit_USD - Costo_Ref_Unit_USD) / Precio_Cotizado_Unit_USD) * 100.0) < ?
                ORDER BY mg_pct ASC, Fecha_Cotizacion DESC
                LIMIT 100
            """
            for r in con.execute(q_cot, [float(umbral)]).fetchall():
                cotiz_riesgo.append(dict(r))

    return {
        "ok": True,
        "mes": mes_clean,
        "umbral": float(umbral),
        "skus_desfasados": skus_desfasados,
        "pedidos_riesgo": pedidos_riesgo,
        "cotiz_riesgo": cotiz_riesgo,
    }
