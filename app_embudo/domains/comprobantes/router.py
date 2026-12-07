import os
import re
import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from app_embudo.config import ASESORES_REPUESTOS, DB_CACHE
from app_embudo.core.business_rules import (
    aplicar_exclusion_clientes,
    aplicar_exclusion_productos,
    obtener_reglas_activas,
)
from app_embudo.core.security import DataScope, get_data_scope
from app_embudo.core.settings import settings
from app_embudo.domains.comprobantes.service import _enriquecer_serie_numero_alertas
from app_embudo.integrations.spring_erp import spring_erp_cursor

router = APIRouter(prefix="/api", tags=["comprobantes"])


@router.get("/dashboard/alertas-facturacion")
def obtener_alertas_facturacion(
    periodo: str = "",
    dia: str = "",
    ubi: str = "",
    asesor: str = "",
    reglas: int = 1,
    limite: int = 500,
    scope: DataScope = Depends(get_data_scope),
):
    import sqlite3
    from datetime import datetime

    hoy = datetime.now()
    per_clean = str(periodo or "").strip().replace("-", "_")
    if re.match(r"^\d{4}_\d{2}$", per_clean):
        anno_v, mes_v = [int(x) for x in per_clean.split("_")]
    else:
        anno_v, mes_v = hoy.year, hoy.month

    fecha_obj = str(dia or "").strip()
    if ".." in fecha_obj:
        fecha_obj = fecha_obj.split("..", 1)[1].strip()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", fecha_obj):
        fecha_obj = hoy.strftime("%Y-%m-%d")

    vacio = {
        "fecha": fecha_obj,
        "items": [],
        "resumen": {
            "total_docs": 0,
            "ventas_docs": 0,
            "nc_docs": 0,
            "ventas_usd": 0.0,
            "nc_usd": 0.0,
            "neto_usd": 0.0,
        },
    }

    try:
        with sqlite3.connect(DB_CACHE) as conn:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(velocimetro_oficial_detalle)").fetchall()]
            if "comprobante" not in cols:
                return vacio

            _ahora_al = datetime.now()
            _es_periodo_actual = (int(anno_v), int(mes_v)) >= (_ahora_al.year, _ahora_al.month)
            _param_dia_raw = str(locals().get("fecha") or locals().get("dia") or "").strip()
            _tiene_dia_explicito = bool(re.match(r"^\d{4}-\d{2}-\d{2}$", _param_dia_raw))

            if _es_periodo_actual and not _tiene_dia_explicito:
                fecha_obj = _ahora_al.strftime("%Y-%m-%d")

            cnt_f = conn.execute(
                "SELECT COUNT(*) FROM velocimetro_oficial_detalle WHERE anno = ? AND mes = ? AND fecha = ?",
                (anno_v, mes_v, fecha_obj),
            ).fetchone()[0]
            if cnt_f == 0 and (not _es_periodo_actual) and (not _tiene_dia_explicito):
                max_f = conn.execute(
                    "SELECT MAX(fecha) FROM velocimetro_oficial_detalle WHERE anno = ? AND mes = ?",
                    (anno_v, mes_v),
                ).fetchone()[0]
                if max_f:
                    fecha_obj = str(max_f)

            df = pd.read_sql_query(
                """SELECT fecha, fecha_hora, comprobante, tipo_comprobante,
                          id_vendedor, vendedor, sucursal, region_mayor,
                          cliente_nombre, cliente_ruc, codigo_repuesto, descripcion_repuesto,
                          venta_bruta_usd, notas_credito_usd, venta_neta_usd, actualizado_en
                   FROM velocimetro_oficial_detalle
                   WHERE anno = ? AND mes = ? AND fecha = ?""",
                conn,
                params=(anno_v, mes_v, fecha_obj),
            )
    except Exception as exc:
        vacio["error"] = str(exc)
        return vacio

    if df.empty:
        vacio["fecha"] = fecha_obj
        return vacio

    # Filtrar solo asesores reales (excluir talleres, concesionarios y oficinas)
    df["Cod_Asesor_Norm"] = df["id_vendedor"].map(
        lambda x: str(x).strip().zfill(3) if str(x).strip().isdigit() else str(x).strip()
    )
    _cods_validos = {
        str(k).strip().zfill(3) if str(k).strip().isdigit() else str(k).strip()
        for k in ASESORES_REPUESTOS.keys()
    }
    try:
        if os.path.exists(settings.db_config):
            with sqlite3.connect(settings.db_config) as _cm_al:
                _ex_m = _cm_al.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='metas_asesores_periodo'"
                ).fetchone()
                if _ex_m:
                    for (_cod_m,) in _cm_al.execute("SELECT DISTINCT cod_asesor FROM metas_asesores_periodo").fetchall():
                        _ck = str(_cod_m or "").strip()
                        if _ck:
                            _cods_validos.add(_ck.zfill(3) if _ck.isdigit() else _ck)
    except Exception:
        pass

    _vend_up = df["vendedor"].fillna("").astype(str).str.upper()
    _es_no_asesor = (
        _vend_up.str.contains("TALLER", na=False)
        | _vend_up.str.contains("CONCESI", na=False)
    )
    df = df[df["Cod_Asesor_Norm"].isin(_cods_validos) & (~_es_no_asesor)].copy()

    # Blindaje RBAC global (JEFE_ZONA por region_mayor / ASESOR por cod_asesor)
    ubi_eff = str(ubi or "").strip().upper()
    ase_eff = str(asesor or "").strip()
    if scope.ubi_scope:
        ubi_eff = scope.ubi_scope
    if scope.cod_asesor:
        ase_eff = scope.cod_asesor

    if ubi_eff:
        _reg_up = df["region_mayor"].fillna("").astype(str).str.strip().str.upper()
        _suc_up = df["sucursal"].fillna("").astype(str).str.strip().str.upper()
        df = df[(_reg_up == ubi_eff) | (_suc_up == ubi_eff)].copy()

    if ase_eff:
        if ase_eff.isdigit():
            df = df[df["Cod_Asesor_Norm"] == ase_eff.zfill(3)].copy()
        else:
            df = df[df["vendedor"].fillna("").astype(str).str.strip().str.upper() == ase_eff.upper()].copy()

    if df.empty:
        vacio["fecha"] = fecha_obj
        return vacio

    if int(reglas or 0) == 1:
        reglas_dyn = obtener_reglas_activas()
        df["Cliente_Nombre"] = df["cliente_nombre"].fillna("").astype(str)
        df["Cliente_RUC"] = df["cliente_ruc"].fillna("").astype(str)
        df["Cod_Asesor_Norm"] = df["id_vendedor"].map(
            lambda x: str(x).strip().zfill(3) if str(x).strip().isdigit() else str(x).strip()
        )
        df["Mes"] = f"{anno_v}-{mes_v:02d}"
        df["Codigo_Repuesto"] = df["codigo_repuesto"].fillna("").astype(str)
        df["Descripcion_Repuesto"] = df["descripcion_repuesto"].fillna("").astype(str)
        df, _ = aplicar_exclusion_clientes(df, reglas_dyn.get("clientes", []))
        df, _ = aplicar_exclusion_productos(df, reglas_dyn.get("productos", []))

    if df.empty:
        vacio["fecha"] = fecha_obj
        return vacio

    g = (
        df.groupby(
            ["comprobante", "tipo_comprobante", "cliente_nombre", "cliente_ruc"],
            as_index=False,
        )
        .agg(
            fecha_hora=("fecha_hora", "max"),
            monto_sin_igv_usd=("venta_neta_usd", "sum"),
            vendedores=("vendedor", lambda s: sorted({str(x).strip() for x in s if str(x).strip()})),
            ids_vendedor=("id_vendedor", lambda s: sorted({str(x).strip().zfill(3) if str(x).strip().isdigit() else str(x).strip() for x in s if str(x).strip()})),
            sucursales=("sucursal", lambda s: sorted({str(x).strip() for x in s if str(x).strip()})),
            actualizado_en=("actualizado_en", "max"),
        )
        .sort_values(["fecha_hora", "comprobante"], ascending=[False, False])
    )

    items = []
    ventas_docs = 0
    nc_docs = 0
    ventas_usd = 0.0
    nc_usd = 0.0
    lim_items = max(1, min(int(limite or 80), 250))

    for row in g.to_dict(orient="records"):
        tipo = str(row["tipo_comprobante"] or "").strip().upper()
        monto = round(float(row["monto_sin_igv_usd"] or 0.0), 2)
        if abs(monto) < 0.01:
            continue
        es_nc = (tipo == "NC") or (monto < 0)
        if es_nc:
            nc_docs += 1
            nc_usd += monto
        else:
            ventas_docs += 1
            ventas_usd += monto

        if len(items) < lim_items:
            fh = str(row.get("fecha_hora") or "")
            hora_lbl = fh[11:16] if len(fh) >= 16 else ""
            items.append({
                "id_evento": f"{fecha_obj}_{tipo}_{row['comprobante']}",
                "comprobante": str(row["comprobante"]),
                "tipo": tipo,
                "es_nc": es_nc,
                "fecha": fecha_obj,
                "fecha_hora": fh,
                "hora": hora_lbl,
                "cliente": str(row["cliente_nombre"] or "CLIENTE SIN NOMBRE"),
                "ruc": str(row["cliente_ruc"] or ""),
                "monto_sin_igv_usd": monto,
                "asesores": row["vendedores"],
                "cods_asesor": row["ids_vendedor"],
                "sucursales": row["sucursales"],
                "ticket_alto": (not es_nc) and (monto >= 5000.0),
            })

    return {
        "fecha": fecha_obj,
        "items": _enriquecer_serie_numero_alertas(items),
        "resumen": {
            "total_docs": ventas_docs + nc_docs,
            "ventas_docs": ventas_docs,
            "nc_docs": nc_docs,
            "ventas_usd": round(ventas_usd, 2),
            "nc_usd": round(nc_usd, 2),
            "neto_usd": round(ventas_usd + nc_usd, 2),
        },
    }



_COMP_CACHE_DATA = {}
_COMP_CACHE_TTL_SEC = 45.0
_VEND_MAP_CACHE = {"ts": 0.0, "data": {}}
_VEND_MAP_TTL_SEC = 1800.0


def _obtener_mapa_vendedores_rapido(cur, cods_faltantes):
    import time

    ahora = time.time()
    if (ahora - _VEND_MAP_CACHE["ts"]) > _VEND_MAP_TTL_SEC:
        _VEND_MAP_CACHE["data"] = {}
        _VEND_MAP_CACHE["ts"] = ahora

    cache_map = _VEND_MAP_CACHE["data"]
    pendientes = [c for c in cods_faltantes if c and c not in cache_map]
    if not pendientes:
        return cache_map

    variantes = sorted({v for c in pendientes for v in (c, c.lstrip("0") or "0") if v})
    ph = ",".join("?" for _ in variantes)
    try:
        cur.execute(
            f"""
            SELECT
                LTRIM(RTRIM(CAST(Vendedor AS VARCHAR(20)))) AS CodV,
                MAX(LTRIM(RTRIM(Nvendedor))) AS NomV
            FROM CR_inComprobanteAcum WITH (NOLOCK)
            WHERE FechaEmision >= DATEADD(DAY, -90, GETDATE())
              AND Vendedor IN ({ph})
              AND Nvendedor IS NOT NULL
              AND Nvendedor <> ''
            GROUP BY LTRIM(RTRIM(CAST(Vendedor AS VARCHAR(20))))
            """,
            tuple(variantes),
        )
        for vc, vn in cur.fetchall():
            k = str(vc or "").strip()
            v = str(vn or "").strip()
            if k and v:
                cache_map[k] = v
                if k.isdigit():
                    cache_map[k.zfill(3)] = v
    except Exception:
        pass

    return cache_map


def _inferir_ubi_zona(vcod_norm: str, vnom_up: str, sucursal_raw: str, meta_asesores: dict):
    if vcod_norm in meta_asesores:
        m = meta_asesores[vcod_norm]
        return m["ubi"], m["zona"], m["estado"]

    fijos = {
        "017": ("CENTRO", "Ate", "ACTIVO"),
        "090": ("CENTRO", "Ate", "ACTIVO"),
        "930": ("CENTRO", "Ayacucho", "ACTIVO"),
        "089": ("NORTE", "Trujillo", "ACTIVO"),
        "092": ("NORTE", "Trujillo", "ACTIVO"),
        "129": ("NORTE", "Trujillo", "ACTIVO"),
        "152": ("NORTE", "Piura", "ACTIVO"),
        "088": ("SUR", "Arequipa", "ACTIVO"),
        "091": ("SUR", "Arequipa", "ACTIVO"),
    }
    if vcod_norm in fijos:
        return fijos[vcod_norm]

    ref = f"{vnom_up} {str(sucursal_raw or '').upper()}"
    if "AREQUIPA" in ref or "AQP" in ref or "CUSCO" in ref:
        return "SUR", "Arequipa", "ACTIVO"
    if "TRUJILLO" in ref or "TRU" in ref:
        return "NORTE", "Trujillo", "ACTIVO"
    if "PIURA" in ref:
        return "NORTE", "Piura", "ACTIVO"
    if "CHICLAYO" in ref:
        return "NORTE", "Chiclayo", "ACTIVO"
    if "AYACUCHO" in ref:
        return "CENTRO", "Ayacucho", "ACTIVO"
    if "LIMA" in ref or "ATE" in ref or "HUANCAYO" in ref:
        return "CENTRO", "Ate", "ACTIVO"
    return "", "", "ACTIVO"


def _construir_filtro_sql_productos_excluidos(reglas_prod: list, alias_cd: str = "CD", alias_im: str = "IM"):
    conds = []
    params = []
    for rp in (reglas_prod or []):
        if not isinstance(rp, dict):
            continue
        activo_val = rp.get("activo", 1)
        if str(activo_val).strip().upper() in ("0", "FALSE", "NO", "INACTIVA", "INACTIVO"):
            continue
        excluir_val = rp.get("excluir_de_embudo", rp.get("excluir_embudo", rp.get("excluir_del_embudo", rp.get("excluir", 1))))
        if str(excluir_val).strip().upper() in ("0", "FALSE", "NO"):
            continue
        pat = str(rp.get("patron") or rp.get("patron_producto") or rp.get("codigo") or "").strip().upper()
        if not pat:
            continue
        tmatch = str(rp.get("tipo_match") or rp.get("tipo") or "DESCRIPCION").strip().upper()
        if "COD" in tmatch and "EXACT" in tmatch:
            conds.append(f"UPPER(LTRIM(RTRIM(COALESCE({alias_cd}.Componente, '')))) = ?")
            params.append(pat)
        elif "COD" in tmatch:
            conds.append(f"UPPER(COALESCE({alias_cd}.Componente, '')) LIKE ?")
            params.append(f"%{pat}%")
        else:
            conds.append(
                f"(UPPER(COALESCE({alias_im}.DescripcionLocal, '')) LIKE ? "
                f"OR UPPER(COALESCE({alias_cd}.Componente, '')) LIKE ?)"
            )
            params.extend([f"%{pat}%", f"%{pat}%"])

    if not conds:
        return "", []
    return "NOT (" + " OR ".join(conds) + ")", params


@router.get("/dashboard/comprobantes-electronicos")
def listar_comprobantes_electronicos(
    fecha_desde: str = "",
    fecha_hasta: str = "",
    tipo: str = "",
    buscar: str = "",
    compania: str = "00000000",
    canal: str = "TODOS",
    solo_repuestos: int = 1,
    reglas: int = 1,
    limite: int = 15000,
    scope: DataScope = Depends(get_data_scope),
):
    import hashlib
    import json
    import sqlite3
    import time
    from datetime import datetime

    t0 = time.perf_counter()
    hoy = datetime.now()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(fecha_hasta or "").strip()):
        fecha_hasta = hoy.strftime("%Y-%m-%d")
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(fecha_desde or "").strip()):
        fecha_desde = f"{fecha_hasta[:7]}-01"

    limite = max(10, min(int(limite or 15000), 25000))
    tipo_clean = str(tipo or "").strip().upper()
    buscar_clean = str(buscar or "").strip()
    comp_clean = str(compania or "00000000").strip().upper()
    canal_clean = str(canal or "TODOS").strip().upper()
    solo_rep = int(solo_repuestos or 0) == 1
    usar_reglas = int(reglas or 0) == 1

    reglas_dyn = obtener_reglas_activas() if usar_reglas else {"clientes": [], "productos": []}
    reglas_cli = reglas_dyn.get("clientes", []) if usar_reglas else []
    reglas_prod = reglas_dyn.get("productos", []) if usar_reglas else []
    reglas_sig = hashlib.md5(
        json.dumps(reglas_dyn, sort_keys=True, default=str).encode("utf-8")
    ).hexdigest() if usar_reglas else "OFF"

    cods_scope = scope.allowed_advisor_codes()
    scope_key = None if cods_scope is None else tuple(sorted(cods_scope))
    cache_key = (
        fecha_desde,
        fecha_hasta,
        tipo_clean,
        buscar_clean.upper(),
        comp_clean,
        canal_clean,
        solo_rep,
        usar_reglas,
        reglas_sig,
        limite,
        scope_key,
    )

    ahora = time.time()
    cached = _COMP_CACHE_DATA.get(cache_key)
    if cached and (ahora - cached["ts"]) < _COMP_CACHE_TTL_SEC:
        return cached["payload"]

    cods_siniestros = {"090", "091", "092"}
    cods_taller = {"017", "088", "089", "152", "930"}

    cods_mostrador = {
        str(k).strip().zfill(3) if str(k).strip().isdigit() else str(k).strip()
        for k in ASESORES_REPUESTOS.keys()
    } - cods_taller - cods_siniestros

    mapa_cfg_asesor = {
        "001": "OFICINA LIMA",
        "030": "OFICINA AREQUIPA",
        "129": "OFICINA TRUJILLO",
        "017": "TALLER_LIMA",
        "088": "TALLER_AQP",
        "089": "TALLER_TRUJILLO",
        "090": "TALLER_SINIESTROS LIMA",
        "091": "TALLER_SINIESTROS AQP",
        "092": "TALLER_SINIESTROS TRU",
        "152": "TALLER PIURA",
        "930": "TALLER AYACUCHO",
    }
    meta_asesores = {}
    for k, v in ASESORES_REPUESTOS.items():
        kn = str(k).strip().zfill(3) if str(k).strip().isdigit() else str(k).strip()
        nom = str(v.get("nombre") or "").strip()
        mapa_cfg_asesor[kn] = nom
        meta_asesores[kn] = {
            "ubi": str(v.get("ubi") or "").strip().upper(),
            "zona": str(v.get("zona") or "").strip(),
            "estado": str(v.get("estado") or "ACTIVO").strip().upper(),
        }

    try:
        if os.path.exists(settings.db_config):
            with sqlite3.connect(settings.db_config) as cm:
                ex_m = cm.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='metas_asesores_periodo'"
                ).fetchone()
                if ex_m:
                    for (cod_m,) in cm.execute("SELECT DISTINCT cod_asesor FROM metas_asesores_periodo").fetchall():
                        ck = str(cod_m or "").strip()
                        if ck:
                            ck_n = ck.zfill(3) if ck.isdigit() else ck
                            if ck_n not in cods_taller and ck_n not in cods_siniestros:
                                cods_mostrador.add(ck_n)
    except Exception:
        pass

    where_parts = [
        "C.FechaEmision >= CAST(? AS DATETIME)",
        "C.FechaEmision < DATEADD(DAY, 1, CAST(? AS DATETIME))",
        "C.TipoComprobante IN ('FA', 'BV', 'NC', 'ND')",
        "COALESCE(C.Estado, '') <> 'AN'",
    ]
    params = [fecha_desde, fecha_hasta]

    if comp_clean in ("00000000", "00000400", "00000100"):
        where_parts.append("C.companyowner = ?")
        params.append(comp_clean)
    else:
        comp_clean = "TODAS"
        where_parts.append("C.companyowner IN ('00000000', '00000400', '00000100')")

    sql_prod_not, params_prod_not = (
        _construir_filtro_sql_productos_excluidos(reglas_prod, "CD", "IM")
        if usar_reglas
        else ("", [])
    )

    if solo_rep:
        where_parts.append("COALESCE(C.PedidoReferencia, '') NOT IN ('TRANSF. ACTIVOS', 'EPS')")
        where_parts.append("UPPER(COALESCE(C.PedidoReferencia, '')) NOT LIKE '%ACTIVO%'")
        where_parts.append("UPPER(COALESCE(C.PedidoReferencia, '')) NOT LIKE '%EPS%'")
        extra_prod_sql = f" AND {sql_prod_not}" if sql_prod_not else ""
        where_parts.append(
            f"""(
                C.companyowner <> '00000000'
                OR EXISTS (
                    SELECT 1
                    FROM IN_ComprobanteDetalle CD WITH (NOLOCK)
                    INNER JOIN WH_ItemMast IM WITH (NOLOCK)
                        ON IM.Item = CD.Componente
                    WHERE CD.UnidadReplicacion = C.UnidadReplicacion
                      AND CD.companyowner = C.companyowner
                      AND CD.Comprobante = C.Comprobante
                      AND CD.TipoComponente = 'A'
                      AND ISNULL(IM.Linea, '') NOT IN ('03','09','10','05','08','13','11','12','14','18')
                      {extra_prod_sql}
                )
            )"""
        )
        if params_prod_not:
            params.extend(params_prod_not)
    elif sql_prod_not:
        where_parts.append(
            f"""(
                NOT EXISTS (
                    SELECT 1
                    FROM IN_ComprobanteDetalle CD0 WITH (NOLOCK)
                    WHERE CD0.UnidadReplicacion = C.UnidadReplicacion
                      AND CD0.companyowner = C.companyowner
                      AND CD0.Comprobante = C.Comprobante
                )
                OR EXISTS (
                    SELECT 1
                    FROM IN_ComprobanteDetalle CD WITH (NOLOCK)
                    LEFT JOIN WH_ItemMast IM WITH (NOLOCK)
                        ON IM.Item = CD.Componente
                    WHERE CD.UnidadReplicacion = C.UnidadReplicacion
                      AND CD.companyowner = C.companyowner
                      AND CD.Comprobante = C.Comprobante
                      AND {sql_prod_not}
                )
            )"""
        )
        params.extend(params_prod_not)

    if cods_scope is not None:
        if not cods_scope:
            return {
                "ok": True,
                "fecha_desde": fecha_desde,
                "fecha_hasta": fecha_hasta,
                "compania": comp_clean,
                "canal": canal_clean,
                "reglas_aplicadas": usar_reglas,
                "reglas_resumen": {"cli_excluidos": 0, "reglas_cli_activas": len(reglas_cli), "reglas_prod_activas": len(reglas_prod)},
                "total_docs": 0,
                "total_ventas": 0.0,
                "total_nc": 0.0,
                "total_ventas_pen": 0.0,
                "total_nc_pen": 0.0,
                "conteos_canal": {"MOSTRADOR": 0, "TALLER": 0, "SINIESTROS": 0, "INTERCOMPANY": 0, "TODOS": 0},
                "items": [],
            }
        variantes = sorted({c for cod in cods_scope for c in (cod, cod.lstrip("0") or "0") if c})
        ph_scope = ",".join("?" for _ in variantes)
        where_parts.append(f"C.Vendedor IN ({ph_scope})")
        params.extend(variantes)

    if tipo_clean in ("FA", "BV", "NC", "ND"):
        where_parts.append("C.TipoComprobante = ?")
        params.append(tipo_clean)

    if buscar_clean:
        like_val = f"%{buscar_clean}%"
        where_parts.append(
            """(
                (LTRIM(RTRIM(COALESCE(C.SerieDocumento, ''))) + '-' + CAST(C.NumeroDocumento AS VARCHAR(20))) LIKE ?
                OR CAST(C.Comprobante AS VARCHAR(20)) LIKE ?
                OR C.ClienteNombres LIKE ?
                OR C.ClienteRUC LIKE ?
                OR C.PedidoReferencia LIKE ?
                OR C.DocumentoReferencia LIKE ?
            )"""
        )
        params.extend([like_val] * 6)

    sql = f"""
        SELECT TOP {limite}
            LTRIM(RTRIM(CAST(COALESCE(C.companyowner, '') AS VARCHAR(30)))) AS CompanyOwner,
            C.Comprobante,
            LTRIM(RTRIM(COALESCE(C.TipoComprobante, ''))) AS TipoComprobante,
            LTRIM(RTRIM(COALESCE(C.SerieDocumento, ''))) AS SerieDocumento,
            C.NumeroDocumento,
            CONVERT(VARCHAR(19), C.FechaEmision, 120) AS FechaEmision,
            LTRIM(RTRIM(COALESCE(C.Moneda, 'EX'))) AS Moneda,
            LTRIM(RTRIM(COALESCE(C.ClienteRUC, ''))) AS ClienteRUC,
            LTRIM(RTRIM(COALESCE(C.ClienteNombres, ''))) AS ClienteNombres,
            LTRIM(RTRIM(COALESCE(C.PedidoReferencia, C.DocumentoReferencia, ''))) AS PedidoRef,
            LTRIM(RTRIM(COALESCE(C.Sucursal, ''))) AS Sucursal,
            LTRIM(RTRIM(CAST(COALESCE(C.Vendedor, '') AS VARCHAR(20)))) AS VendedorCod,
            LTRIM(RTRIM(COALESCE(C.TipoVenta, ''))) AS TipoVenta,
            LTRIM(RTRIM(COALESCE(C.Estado, ''))) AS Estado,
            CAST(COALESCE(C.MontoAfecto, 0) AS FLOAT) AS MontoAfecto,
            CAST(COALESCE(C.MontoImpuestos, 0) AS FLOAT) AS MontoImpuestos,
            CAST(COALESCE(C.MontoTotal, 0) AS FLOAT) AS MontoTotal,
            LTRIM(RTRIM(COALESCE(C.FEHashCode, ''))) AS FEHashCode
        FROM IN_Comprobante C WITH (NOLOCK)
        WHERE {" AND ".join(where_parts)}
        ORDER BY C.FechaEmision DESC, C.Comprobante DESC
    """

    rucs_tracusa = {"20548366942"}
    rucs_globalbus = {"20517501019"}
    patrones_otras_vinc = (
        "TRACTO CAMIONES",
        "SUPER TOLVAS",
        "TRACTO FINANCE",
        "TRACTO INMOBILIARIA",
        "MARTINEZ MOTORS",
        "MARTINEZ BUS",
    )
    mapa_emp_corto = {
        "00000000": "Tracto USA",
        "00000400": "TRACUSA",
        "00000100": "GLOBAL BUS",
    }

    conteos_canal = {
        "MOSTRADOR": 0,
        "TALLER": 0,
        "SINIESTROS": 0,
        "INTERCOMPANY": 0,
        "TODOS": 0,
    }

    items = []
    tot_ventas_usd = 0.0
    tot_nc_usd = 0.0
    tot_ventas_pen = 0.0
    tot_nc_pen = 0.0
    excl_cli_cnt = 0

    with spring_erp_cursor() as cur:
        cur.execute(sql, tuple(params))
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]

        idx_vcod = cols.index("VendedorCod")
        cods_desconocidos = []
        for r in rows:
            vc = str(r[idx_vcod] or "").strip()
            if not vc:
                continue
            vc_n = vc.zfill(3) if vc.isdigit() else vc
            if vc_n not in mapa_cfg_asesor:
                cods_desconocidos.append(vc_n)

        mapa_vend_extra = _obtener_mapa_vendedores_rapido(cur, sorted(set(cods_desconocidos)))

        dicts_rows = [dict(zip(cols, r)) for r in rows]

        # Aplicar Reglas de Exclusion de Clientes de Administrador (config_negocio.db)
        if usar_reglas and reglas_cli and dicts_rows:
            df_cli = pd.DataFrame(
                [
                    {
                        "_idx": i,
                        "Cliente_Nombre": str(d.get("ClienteNombres") or "").strip(),
                        "Cliente_RUC": str(d.get("ClienteRUC") or "").strip(),
                        "Cod_Asesor_Norm": (
                            str(d.get("VendedorCod") or "").strip().zfill(3)
                            if str(d.get("VendedorCod") or "").strip().isdigit()
                            else str(d.get("VendedorCod") or "").strip()
                        ),
                        "Mes": str(d.get("FechaEmision") or "")[:7],
                    }
                    for i, d in enumerate(dicts_rows)
                ]
            )
            df_cli_ok, excl_cli_cnt = aplicar_exclusion_clientes(df_cli, reglas_cli)
            idxs_ok = set(df_cli_ok["_idx"].tolist())
            dicts_rows = [d for i, d in enumerate(dicts_rows) if i in idxs_ok]

        for d in dicts_rows:
            comp_item = str(d["CompanyOwner"] or "00000000").strip()
            vcod = str(d["VendedorCod"] or "").strip()
            vcod_norm = vcod.zfill(3) if vcod.isdigit() else vcod

            vnom = mapa_cfg_asesor.get(vcod_norm) or mapa_vend_extra.get(vcod_norm) or mapa_vend_extra.get(vcod) or vcod or "SIN VENDEDOR"
            vnom_up = vnom.strip().upper()
            cli_ruc = str(d["ClienteRUC"] or "").strip()
            cli_nom = str(d["ClienteNombres"] or "").strip()
            cli_up = cli_nom.upper()

            vinculada_grupo = ""
            if cli_ruc in rucs_tracusa or "TRACUSA" in cli_up:
                vinculada_grupo = "TRACUSA"
            elif cli_ruc in rucs_globalbus or "GLOBAL BUS" in cli_up:
                vinculada_grupo = "GLOBAL_BUS"
            elif any(pat in cli_up for pat in patrones_otras_vinc):
                vinculada_grupo = "OTRA_VINCULADA"

            if vinculada_grupo:
                canal_item = "INTERCOMPANY"
            elif vcod_norm in cods_siniestros or "SINIESTRO" in vnom_up:
                canal_item = "SINIESTROS"
            elif vcod_norm in cods_taller or "TALLER" in vnom_up:
                canal_item = "TALLER"
            elif vcod_norm in cods_mostrador and "CONCESI" not in vnom_up:
                canal_item = "MOSTRADOR"
            else:
                canal_item = "OTROS"

            conteos_canal["TODOS"] += 1
            if canal_item in conteos_canal:
                conteos_canal[canal_item] += 1

            if canal_clean not in ("", "TODOS") and canal_item != canal_clean:
                continue

            ubi_item, zona_item, est_item = _inferir_ubi_zona(vcod_norm, vnom_up, d["Sucursal"], meta_asesores)

            serie = d["SerieDocumento"]
            num = str(d["NumeroDocumento"] or "").strip()
            nro_doc = f"{serie}-{num}" if serie else num
            es_nc = d["TipoComprobante"] == "NC"
            mto_afecto = float(d["MontoAfecto"] or 0.0)
            mto_igv = float(d["MontoImpuestos"] or 0.0)
            mto_tot = float(d["MontoTotal"] or 0.0)
            mto_sub = mto_afecto if abs(mto_afecto) > 0.0 else (mto_tot - mto_igv)
            mon_doc = "USD" if d["Moneda"] == "EX" else "PEN"

            if es_nc:
                if mon_doc == "USD":
                    tot_nc_usd += abs(mto_sub)
                else:
                    tot_nc_pen += abs(mto_sub)
            else:
                if mon_doc == "USD":
                    tot_ventas_usd += mto_sub
                else:
                    tot_ventas_pen += mto_sub

            items.append({
                "compania_cod": comp_item,
                "compania_nom": mapa_emp_corto.get(comp_item, comp_item),
                "canal": canal_item,
                "vinculada_grupo": vinculada_grupo,
                "comprobante": str(d["Comprobante"]),
                "tipo": d["TipoComprobante"],
                "nro_documento": nro_doc,
                "fecha_emision": d["FechaEmision"],
                "moneda": mon_doc,
                "ruc": cli_ruc,
                "cliente": cli_nom,
                "pedido": d["PedidoRef"],
                "sucursal": d["Sucursal"],
                "vendedor_cod": vcod_norm,
                "vendedor": vnom,
                "ubi": ubi_item,
                "zona": zona_item,
                "estado_asesor": est_item,
                "tipo_venta": d["TipoVenta"],
                "estado": d["Estado"],
                "subtotal": round(mto_sub, 2),
                "igv": round(mto_igv, 2),
                "total": round(mto_tot, 2),
                "tiene_hash": bool(d["FEHashCode"]),
            })

    payload = {
        "fecha_desde": fecha_desde,
        "fecha_hasta": fecha_hasta,
        "compania": comp_clean,
        "canal": canal_clean,
        "reglas_aplicadas": usar_reglas,
        "reglas_resumen": {
            "cli_excluidos": int(excl_cli_cnt or 0),
            "reglas_cli_activas": len(reglas_cli),
            "reglas_prod_activas": len(reglas_prod) if sql_prod_not else 0,
        },
        "total_docs": len(items),
        "total_ventas": round(tot_ventas_usd, 2),
        "total_nc": round(tot_nc_usd, 2),
        "total_ventas_pen": round(tot_ventas_pen, 2),
        "total_nc_pen": round(tot_nc_pen, 2),
        "conteos_canal": conteos_canal,
        "tiempo_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "items": items,
    }

    if len(_COMP_CACHE_DATA) > 40:
        _COMP_CACHE_DATA.clear()
    _COMP_CACHE_DATA[cache_key] = {"ts": time.time(), "payload": payload}

    return payload


@router.get("/factura_pdf/{comprobante:path}")
def api_descargar_factura_pdf(
    comprobante: str,
    download: int = 0,
    scope: DataScope = Depends(get_data_scope),
):
    from app_embudo.pdf_factura import generar_pdf_factura, obtener_datos_factura

    datos = obtener_datos_factura(comprobante)
    if not datos:
        raise HTTPException(status_code=404, detail=f"Comprobante no encontrado: {comprobante}")

    if not scope.can_access_advisor(datos.get("Vendedor")):
        raise HTTPException(
            status_code=403,
            detail="No tienes permisos para visualizar comprobantes fuera de tu zona o cartera asignada",
        )

    pdf_bytes, filename = generar_pdf_factura(comprobante, data=datos)
    if not pdf_bytes:
        raise HTTPException(status_code=404, detail=f"Comprobante no encontrado: {comprobante}")

    disp = "attachment" if download else "inline"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'{disp}; filename="{filename}"'},
    )
