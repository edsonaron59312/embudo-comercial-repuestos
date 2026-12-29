from fastapi import APIRouter, Depends, HTTPException, Query
from app_embudo.core.security import DataScope, get_data_scope, require_module_or_roles
from app_embudo.integrations.spring_erp import open_spring_connection

router = APIRouter(
    prefix="/api/consulta-item",
    tags=["Consulta Stock y Precio Live"],
    dependencies=[
        Depends(
            require_module_or_roles(
                "consulta_stock",
                "ADMIN_MAESTRO",
                "GERENCIA_REPUESTOS",
                "JEFE_ABASTECIMIENTO",
                "JEFE_COMERCIAL",
            )
        )
    ],
)


def _clean_str(val):
    return str(val).strip() if val is not None else ""


def _to_float(val, default=0.0):
    try:
        return float(val) if val is not None else default
    except Exception:
        return default


def _fmt_date(val):
    if val is None:
        return ""
    if hasattr(val, "strftime"):
        return val.strftime("%Y-%m-%d")
    return str(val)[:10]


@router.get("/buscar")
def buscar_items_live(
    q: str = Query(..., min_length=2, description="Codigo o descripcion del repuesto"),
    limit: int = Query(20, ge=1, le=50),
):
    term = _clean_str(q)
    if len(term) < 2:
        return {"items": []}

    like_start = f"{term}%"
    like_any = f"%{term}%"

    conn = open_spring_connection()
    try:
        cur = conn.cursor()
        # CTE limita primero a TOP(limit) para que los cruces de stock/precio corran solo sobre esas filas
        sql = f"""
            WITH Base AS (
                SELECT TOP ({int(limit)})
                    m.Item,
                    ISNULL(m.DescripcionLocal, '') AS Descripcion,
                    ISNULL(m.UnidadCodigo, '') AS Unidad,
                    ISNULL(m.Linea, '') AS Linea,
                    ISNULL(m.Familia, '') AS Familia,
                    CASE
                        WHEN m.Item = ? THEN 0
                        WHEN m.Item LIKE ? THEN 1
                        ELSE 2
                    END AS Prioridad
                FROM WH_ItemMast m WITH (NOLOCK)
                WHERE m.Item LIKE ?
                   OR m.CodigoInterno LIKE ?
                   OR m.DescripcionLocal LIKE ?
                ORDER BY
                    CASE
                        WHEN m.Item = ? THEN 0
                        WHEN m.Item LIKE ? THEN 1
                        ELSE 2
                    END,
                    m.Item ASC
            )
            SELECT
                LTRIM(RTRIM(b.Item)) AS Codigo,
                LTRIM(RTRIM(b.Descripcion)) AS Descripcion,
                LTRIM(RTRIM(b.Unidad)) AS Unidad,
                LTRIM(RTRIM(b.Linea)) AS Linea,
                LTRIM(RTRIM(b.Familia)) AS Familia,
                ISNULL(st.StockActual, 0) AS StockActual,
                ISNULL(st.StockComprometido, 0) AS StockComprometido,
                ISNULL(st.StockDisponible, 0) AS StockDisponible,
                ISNULL(pr.PrecioBase, 0) AS PrecioBase,
                LTRIM(RTRIM(ISNULL(pr.Moneda, 'EX'))) AS Moneda
            FROM Base b
            OUTER APPLY (
                SELECT
                    SUM(ISNULL(l.StockActual, 0)) AS StockActual,
                    SUM(ISNULL(l.StockComprometido, 0)) AS StockComprometido,
                    SUM(
                        CASE
                            WHEN ISNULL(l.StockActual, 0) - ISNULL(l.StockComprometido, 0) < 0 THEN 0
                            ELSE ISNULL(l.StockActual, 0) - ISNULL(l.StockComprometido, 0)
                        END
                    ) AS StockDisponible
                FROM WH_ItemAlmacenLote l WITH (NOLOCK)
                WHERE l.Item = b.Item
            ) st
            OUTER APPLY (
                SELECT TOP 1 c.PrecioBase, c.Moneda
                FROM IN_ComponenteCompany c WITH (NOLOCK)
                WHERE c.Componente = b.Item
                ORDER BY CASE WHEN c.Estado = 'A' THEN 0 ELSE 1 END, c.UltimaFechaModif DESC
            ) pr
            ORDER BY b.Prioridad ASC, ISNULL(st.StockDisponible, 0) DESC, b.Item ASC
        """
        cur.execute(sql, (term, like_start, like_start, like_start, like_any, term, like_start))
        rows = cur.fetchall()
        if not rows:
            # Segundo intento buscando codigo contenido si no hubo coincidencia por prefijo
            cur.execute(sql, (term, like_start, like_any, like_any, like_any, term, like_start))
            rows = cur.fetchall()

        items = []
        for r in rows:
            items.append({
                "codigo": _clean_str(r[0]),
                "descripcion": _clean_str(r[1]),
                "unidad": _clean_str(r[2]),
                "linea": _clean_str(r[3]),
                "familia": _clean_str(r[4]),
                "stock_actual": round(_to_float(r[5]), 2),
                "stock_comprometido": round(_to_float(r[6]), 2),
                "stock_disponible": round(_to_float(r[7]), 2),
                "precio_base": round(_to_float(r[8]), 2),
                "moneda": _clean_str(r[9]) or "EX",
            })
        return {"items": items}
    finally:
        conn.close()


@router.get("/resumen/{codigo}")
def resumen_item_live(codigo: str, scope: DataScope = Depends(get_data_scope)):
    """Carga rapida inicial: solo Ficha + Precio Base + Detalle x Almacen (con lotes y estados)."""
    cod = _clean_str(codigo)
    if not cod:
        raise HTTPException(status_code=400, detail="Codigo de repuesto requerido")

    conn = open_spring_connection()
    try:
        cur = conn.cursor()

        # 1. Ficha Maestra
        cur.execute("""
            SELECT TOP 1
                LTRIM(RTRIM(m.Item)) AS Codigo,
                LTRIM(RTRIM(ISNULL(m.CodigoInterno, ''))) AS CodigoInterno,
                LTRIM(RTRIM(ISNULL(m.DescripcionLocal, ''))) AS Descripcion,
                LTRIM(RTRIM(ISNULL(m.UnidadCodigo, ''))) AS Unidad,
                LTRIM(RTRIM(ISNULL(m.ItemTipo, ''))) AS TipoItem,
                LTRIM(RTRIM(ISNULL(m.Linea, ''))) AS CodLinea,
                LTRIM(RTRIM(ISNULL(cl.DescripcionLocal, m.Linea))) AS LineaDesc,
                LTRIM(RTRIM(ISNULL(m.Familia, ''))) AS CodFamilia,
                LTRIM(RTRIM(ISNULL(cf.DescripcionLocal, m.Familia))) AS FamiliaDesc,
                LTRIM(RTRIM(ISNULL(m.SubFamilia, ''))) AS CodSubFamilia,
                LTRIM(RTRIM(ISNULL(csf.DescripcionLocal, m.SubFamilia))) AS SubFamiliaDesc,
                LTRIM(RTRIM(ISNULL(m.NumeroDeParte, ''))) AS NumeroParte
            FROM WH_ItemMast m WITH (NOLOCK)
            LEFT JOIN WH_ClaseLinea cl WITH (NOLOCK) ON cl.Linea = m.Linea
            LEFT JOIN WH_ClaseFamilia cf WITH (NOLOCK) ON cf.Linea = m.Linea AND cf.Familia = m.Familia
            LEFT JOIN WH_ClaseSubFamilia csf WITH (NOLOCK)
                ON csf.Linea = m.Linea AND csf.Familia = m.Familia AND csf.SubFamilia = m.SubFamilia
            WHERE m.Item = ?
        """, (cod,))
        row_m = cur.fetchone()
        if not row_m:
            raise HTTPException(status_code=404, detail=f"Repuesto '{cod}' no encontrado en Spring ERP")

        # 2. Precio Base / Venta
        cur.execute("""
            SELECT TOP 1
                LTRIM(RTRIM(ISNULL(Moneda, 'EX'))) AS Moneda,
                ISNULL(PrecioLista, 0) AS PrecioLista,
                ISNULL(PrecioVenta, 0) AS PrecioVenta,
                ISNULL(PrecioBase, 0) AS PrecioBase,
                UltimaFechaModif
            FROM IN_ComponenteCompany WITH (NOLOCK)
            WHERE Componente = ?
            ORDER BY CASE WHEN Estado = 'A' THEN 0 ELSE 1 END, UltimaFechaModif DESC
        """, (cod,))
        row_pr = cur.fetchone()
        moneda_pr = _clean_str(row_pr[0]) if row_pr else "EX"
        precio_lista = round(_to_float(row_pr[1]), 2) if row_pr else 0.0
        precio_venta = round(_to_float(row_pr[2]), 2) if row_pr else 0.0
        precio_base = round(_to_float(row_pr[3]), 2) if row_pr else 0.0
        fecha_precio = _fmt_date(row_pr[4]) if row_pr else ""

        # 3. Stock Protegido / Pedido por almacen desde WH_ItemAlmacen
        protegido_map = {}
        try:
            cur.execute("""
                SELECT
                    LTRIM(RTRIM(AlmacenCodigo)) AS Alm,
                    ISNULL(cantidadMinimaProteccion, 0) AS Protegido,
                    ISNULL(StockPedido, 0) AS StockPedido
                FROM WH_ItemAlmacen WITH (NOLOCK)
                WHERE Item = ?
            """, (cod,))
            for r in cur.fetchall():
                protegido_map[_clean_str(r[0])] = (round(_to_float(r[1]), 2), round(_to_float(r[2]), 2))
        except Exception:
            pass

        # 4. Comprometidos y Pendientes en Pedidos activos por almacen (solo PE vigentes, nunca CT)
        ped_alm_map = {}
        try:
            cur.execute("""
                SELECT
                    LTRIM(RTRIM(ISNULL(d.AlmacenCodigo, ''))) AS Alm,
                    SUM(ISNULL(d.CantidadComprometida, 0)) AS Comp,
                    SUM(ISNULL(d.CantidadPorAtender, 0)) AS Pend
                FROM CM_PedidoDetalle d WITH (NOLOCK)
                INNER JOIN CM_Pedido p WITH (NOLOCK)
                    ON d.companyowner = p.companyowner AND d.PedidoCotizacion = p.PedidoCotizacion
                WHERE d.Componente = ?
                  AND p.TipoPedidoCotizacion = 'PE'
                  AND p.Estado IN ('AP', 'PE', 'PA')
                  AND ISNULL(d.Estado, '') NOT IN ('AN', 'CE', 'CO', 'FA')
                  AND (ISNULL(d.CantidadComprometida, 0) > 0 OR ISNULL(d.CantidadPorAtender, 0) > 0)
                GROUP BY LTRIM(RTRIM(ISNULL(d.AlmacenCodigo, '')))
            """, (cod,))
            for r in cur.fetchall():
                alm_k = _clean_str(r[0])
                if alm_k:
                    ped_alm_map[alm_k] = (round(_to_float(r[1]), 2), round(_to_float(r[2]), 2))
        except Exception:
            pass

        # 5. En Requisicion por almacen (WH_RequisicionDetalle + WH_Requisiciones)
        req_alm_map = {}
        try:
            cur.execute("""
                SELECT
                    LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, ''))) AS Alm,
                    SUM(
                        CASE
                            WHEN ISNULL(rd.CantidadPedida, 0) - ISNULL(rd.CantidadRecibida, 0) > 0
                            THEN ISNULL(rd.CantidadPedida, 0) - ISNULL(rd.CantidadRecibida, 0)
                            ELSE 0
                        END
                    ) AS EnReq
                FROM WH_RequisicionDetalle rd WITH (NOLOCK)
                INNER JOIN WH_Requisiciones rc WITH (NOLOCK)
                    ON rd.CompaniaSocio = rc.CompaniaSocio AND rd.RequisicionNumero = rc.RequisicionNumero
                WHERE rd.Item = ?
                  AND rc.Estado = 'AP'
                  AND rd.Estado = 'AP' 
                GROUP BY LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, '')))
            """, (cod,))
            for r in cur.fetchall():
                alm_k = _clean_str(r[0])
                if alm_k:
                    req_alm_map[alm_k] = round(_to_float(r[1]), 2)
        except Exception:
            pass

        # 6. Pendientes en Ordenes de Compra abiertas (total y por almacen)
        oc_alm_map = {}
        total_en_oc = 0.0
        try:
            cur.execute("""
                SELECT
                    LTRIM(RTRIM(ISNULL(oc.AlmacenCodigo, ''))) AS Alm,
                    SUM(
                        CASE
                            WHEN ISNULL(d.CantidadPedida, 0) - ISNULL(d.CantidadRecibida, 0) > 0
                            THEN ISNULL(d.CantidadPedida, 0) - ISNULL(d.CantidadRecibida, 0)
                            ELSE 0
                        END
                    ) AS PendOC
                FROM WH_OrdenCompraDetalle d WITH (NOLOCK)
                LEFT JOIN WH_OrdenCompra oc WITH (NOLOCK)
                    ON oc.CompaniaSocio = d.CompaniaSocio AND oc.NumeroOrden = d.NumeroOrden
                WHERE d.Item = ?
                  AND ISNULL(d.Estado, '') NOT IN ('AN', 'CA', 'CO', 'CE')
                GROUP BY LTRIM(RTRIM(ISNULL(oc.AlmacenCodigo, '')))
            """, (cod,))
            for r in cur.fetchall():
                alm_k = _clean_str(r[0])
                val_oc = round(_to_float(r[1]), 2)
                total_en_oc += val_oc
                if alm_k:
                    oc_alm_map[alm_k] = val_oc
        except Exception:
            pass

        # 6b. En Transito entre Almacenes hacia destino (WH_TransaccionHeader TIE pendientes)
        trans_dest_map = {}
        total_en_transito_alm = 0.0
        try:
            cur.execute("""
                SELECT
                    LTRIM(RTRIM(ISNULL(h.TransferenciaAlmacenCodigo, ''))) AS AlmDest,
                    LTRIM(RTRIM(ISNULL(ad.DescripcionLocal, h.TransferenciaAlmacenCodigo))) AS AlmDestDesc,
                    LTRIM(RTRIM(ISNULL(ad.AlmacenRegion, ''))) AS RegCod,
                    SUM(
                        CASE
                            WHEN ISNULL(d.Cantidad, 0) - ISNULL(d.CantidadRecibida, 0) > 0
                            THEN ISNULL(d.Cantidad, 0) - ISNULL(d.CantidadRecibida, 0)
                            ELSE 0
                        END
                    ) AS EnCamino
                FROM WH_TransaccionDetalle d WITH (NOLOCK)
                INNER JOIN WH_TransaccionHeader h WITH (NOLOCK)
                    ON d.CompaniaSocio = h.CompaniaSocio
                   AND d.TipoDocumento = h.TipoDocumento
                   AND d.NumeroDocumento = h.NumeroDocumento
                LEFT JOIN WH_AlmacenMast ad WITH (NOLOCK)
                    ON ad.AlmacenCodigo = h.TransferenciaAlmacenCodigo
                WHERE d.Item = ?
                  AND h.TransaccionCodigo = 'TIE'
                  AND ISNULL(h.Estado, '') <> 'AN'
                  AND ISNULL(h.TransferenciaAnuladaFlag, 'N') <> 'S'
                  AND ISNULL(d.TransferenciaAnuladaFlag, 'N') <> 'S'
                  AND ISNULL(h.TransferenciaRecibidaFlag, 'N') = 'N'
                  AND ISNULL(h.TransferenciaAlmacenCodigo, '') <> ''
                  AND h.FechaDocumento >= DATEADD(DAY, -365, GETDATE())
                GROUP BY
                    LTRIM(RTRIM(ISNULL(h.TransferenciaAlmacenCodigo, ''))),
                    LTRIM(RTRIM(ISNULL(ad.DescripcionLocal, h.TransferenciaAlmacenCodigo))),
                    LTRIM(RTRIM(ISNULL(ad.AlmacenRegion, '')))
            """, (cod,))
            for r in cur.fetchall():
                alm_k = _clean_str(r[0])
                val_tr = round(_to_float(r[3]), 2)
                if alm_k and val_tr > 0:
                    total_en_transito_alm += val_tr
                    trans_dest_map[alm_k] = (val_tr, _clean_str(r[1]) or alm_k, _clean_str(r[2]) or "OTROS")
        except Exception:
            pass

        # 7. Detalle x Almacen y Lotes (WH_ItemAlmacenLote)
        cur.execute("""
            SELECT
                LTRIM(RTRIM(l.AlmacenCodigo)) AS AlmacenCodigo,
                LTRIM(RTRIM(ISNULL(a.DescripcionLocal, l.AlmacenCodigo))) AS AlmacenDesc,
                LTRIM(RTRIM(ISNULL(a.AlmacenRegion, ''))) AS RegionCod,
                LTRIM(RTRIM(ISNULL(r.DescripcionLocal, ISNULL(a.AlmacenRegion, '')))) AS RegionDesc,
                LTRIM(RTRIM(ISNULL(l.Condicion, '0'))) AS Condicion,
                LTRIM(RTRIM(ISNULL(l.Lote, ''))) AS Lote,
                ISNULL(l.StockActual, 0) AS StockActual,
                ISNULL(l.StockComprometido, 0) AS StockComprometido,
                ISNULL(l.PrecioPromedioDolares, 0) AS CostoPromUSD,
                ISNULL(l.PrecioUnitarioDolares, 0) AS CostoUnitUSD,
                l.FechaIngreso,
                LTRIM(RTRIM(ISNULL(a.AlmacenVentaFlag, ''))) AS VentaFlag
            FROM WH_ItemAlmacenLote l WITH (NOLOCK)
            LEFT JOIN WH_AlmacenMast a WITH (NOLOCK) ON a.AlmacenCodigo = l.AlmacenCodigo
            LEFT JOIN WH_AlmacenRegion r WITH (NOLOCK) ON r.AlmacenRegion = a.AlmacenRegion
            WHERE l.Item = ?
              AND (ISNULL(l.StockActual, 0) <> 0 OR ISNULL(l.StockComprometido, 0) <> 0)
            ORDER BY ISNULL(a.AlmacenRegion, ''), l.AlmacenCodigo, ISNULL(l.StockActual, 0) DESC
        """, (cod,))

        almacenes_map = {}
        costo_num = 0.0
        costo_den = 0.0

        for r in cur.fetchall():
            alm_cod = _clean_str(r[0])
            alm_desc = _clean_str(r[1])
            reg_cod = _clean_str(r[2]) or "OTROS"
            reg_desc = _clean_str(r[3]) or reg_cod
            st_act = round(_to_float(r[6]), 2)
            st_comp = round(_to_float(r[7]), 2)
            st_disp = round(max(0.0, st_act - st_comp), 2)
            c_prom = _to_float(r[8]) or _to_float(r[9])

            if st_act > 0 and c_prom > 0:
                costo_num += st_act * c_prom
                costo_den += st_act

            if alm_cod not in almacenes_map:
                st_prot, st_ped = protegido_map.get(alm_cod, (0.0, 0.0))
                comp_ped, pend_ped = ped_alm_map.get(alm_cod, (0.0, 0.0))
                pend_oc = oc_alm_map.get(alm_cod, 0.0)
                en_req = req_alm_map.get(alm_cod, 0.0)
                almacenes_map[alm_cod] = {
                    "almacen": alm_cod,
                    "descripcion": alm_desc,
                    "region": reg_cod,
                    "region_desc": reg_desc,
                    "venta_flag": _clean_str(r[11]) == "S",
                    "stock_actual": 0.0,
                    "stock_protegido": st_prot,
                    "stock_comprometido": 0.0,
                    "stock_comprometido_ped": comp_ped,
                    "pendientes": round(max(pend_ped, pend_oc, st_ped), 2),
                    "en_requisicion": en_req,
                    "en_transito_llegada": trans_dest_map.get(alm_cod, (0.0, "", ""))[0],
                    "stock_disponible": 0.0,
                    "lotes": [],
                }
            entry = almacenes_map[alm_cod]
            entry["stock_actual"] = round(entry["stock_actual"] + st_act, 2)
            entry["stock_comprometido"] = round(entry["stock_comprometido"] + st_comp, 2)
            entry["lotes"].append({
                "condicion": _clean_str(r[4]),
                "lote": _clean_str(r[5]),
                "stock_actual": st_act,
                "stock_protegido": 0.0,
                "stock_comprometido": st_comp,
                "pendientes": 0.0,
                "en_requisicion": 0.0,
                "stock_disponible": st_disp,
                "costo_usd": round(c_prom, 2) if scope.ver_costos else 0.0,
                "fecha_ingreso": _fmt_date(r[10]),
            })

        # Asegurar que almacenes destino con mercaderia en camino aparezcan aunque hoy tengan 0 stock fisico
        for alm_dest_k, (val_tr, desc_dest, reg_dest) in trans_dest_map.items():
            if alm_dest_k not in almacenes_map:
                st_prot, st_ped = protegido_map.get(alm_dest_k, (0.0, 0.0))
                comp_ped, pend_ped = ped_alm_map.get(alm_dest_k, (0.0, 0.0))
                pend_oc = oc_alm_map.get(alm_dest_k, 0.0)
                en_req = req_alm_map.get(alm_dest_k, 0.0)
                almacenes_map[alm_dest_k] = {
                    "almacen": alm_dest_k,
                    "descripcion": desc_dest,
                    "region": reg_dest,
                    "region_desc": reg_dest,
                    "venta_flag": True,
                    "stock_actual": 0.0,
                    "stock_protegido": st_prot,
                    "stock_comprometido": 0.0,
                    "stock_comprometido_ped": comp_ped,
                    "pendientes": round(max(pend_ped, pend_oc, st_ped), 2),
                    "en_requisicion": en_req,
                    "en_transito_llegada": val_tr,
                    "stock_disponible": 0.0,
                    "lotes": [],
                }

        total_stock_actual = 0.0
        total_protegido = 0.0
        total_comprometido = 0.0
        total_pendientes = 0.0
        total_requisicion = 0.0
        total_disponible = 0.0

        almacenes = []
        for entry in almacenes_map.values():
            comp_eff = round(max(entry["stock_comprometido"], entry["stock_comprometido_ped"]), 2)
            entry["stock_comprometido"] = comp_eff
            entry["stock_disponible"] = round(max(0.0, entry["stock_actual"] - entry["stock_protegido"] - comp_eff), 2)
            total_stock_actual += entry["stock_actual"]
            total_protegido += entry["stock_protegido"]
            total_comprometido += comp_eff
            total_pendientes += entry["pendientes"]
            total_requisicion += entry["en_requisicion"]
            total_disponible += entry["stock_disponible"]
            almacenes.append(entry)

        costo_prom_real = round(costo_num / costo_den, 2) if costo_den > 0 else 0.0
        margen_base_pct = (
            round(((precio_base - costo_prom_real) / precio_base) * 100.0, 1)
            if scope.ver_margen and precio_base > 0 and costo_prom_real > 0
            else None
        )
        costo_prom_usd = costo_prom_real if scope.ver_costos else 0.0

        # 8. Ultima venta rapida (TOP 1 indexado) para mostrar en KPI sin esperar la pestana Ventas
        ultimo_precio_vendido = 0.0
        ultima_fecha_venta = ""
        try:
            cur.execute("""
                SELECT TOP 1
                    c.FechaEmision,
                    LTRIM(RTRIM(ISNULL(c.Moneda, 'EX'))) AS Moneda,
                    ISNULL(c.TipoCambio, 1) AS TC,
                    ISNULL(d.Cantidad, 0) AS Cantidad,
                    ISNULL(d.PrecioBase, 0) AS PrecioBase,
                    ISNULL(d.PrecioBaseExt, 0) AS PrecioBaseExt,
                    ISNULL(d.MontoBrutoExt, 0) AS MontoBrutoExt
                FROM IN_ComprobanteDetalle d WITH (NOLOCK)
                INNER JOIN IN_Comprobante c WITH (NOLOCK)
                    ON d.Companyowner = c.companyowner AND d.Comprobante = c.Comprobante
                WHERE d.Componente = ?
                  AND ISNULL(c.Estado, '') <> 'AN'
                  AND ISNULL(c.TipoComprobante, '') <> 'NC'
                ORDER BY c.FechaEmision DESC
            """, (cod,))
            rv = cur.fetchone()
            if rv:
                ultima_fecha_venta = _fmt_date(rv[0])
                mon = _clean_str(rv[1]) or "EX"
                tc = _to_float(rv[2], 1.0) or 1.0
                cant = _to_float(rv[3])
                p_ext = _to_float(rv[5])
                p_base = _to_float(rv[4])
                m_ext = _to_float(rv[6])
                if p_ext > 0:
                    ultimo_precio_vendido = round(p_ext, 2)
                elif p_base > 0:
                    ultimo_precio_vendido = round(p_base / tc if mon == "LO" else p_base, 2)
                elif cant > 0 and m_ext > 0:
                    ultimo_precio_vendido = round(m_ext / cant, 2)
        except Exception:
            pass

        return {
            "ficha": {
                "codigo": _clean_str(row_m[0]),
                "codigo_interno": _clean_str(row_m[1]),
                "descripcion": _clean_str(row_m[2]),
                "unidad": _clean_str(row_m[3]),
                "tipo_item": _clean_str(row_m[4]),
                "linea": _clean_str(row_m[6]) or _clean_str(row_m[5]),
                "familia": _clean_str(row_m[8]) or _clean_str(row_m[7]),
                "subfamilia": _clean_str(row_m[10]) or _clean_str(row_m[9]),
                "numero_parte": _clean_str(row_m[11]),
                "moneda": moneda_pr,
                "precio_base": precio_base,
                "precio_venta": precio_venta,
                "precio_lista": precio_lista,
                "fecha_precio": fecha_precio,
                "costo_prom_usd": costo_prom_usd,
                "margen_base_pct": margen_base_pct,
                "ultimo_precio_vendido": ultimo_precio_vendido,
                "ultima_fecha_venta": ultima_fecha_venta,
                "total_stock_actual": round(total_stock_actual, 2),
                "total_protegido": round(total_protegido, 2),
                "total_comprometido": round(total_comprometido, 2),
                "total_pendientes": round(total_pendientes, 2),
                "total_requisicion": round(total_requisicion, 2),
                "total_disponible": round(total_disponible, 2),
                "total_en_oc": round(total_en_oc, 2),
                "total_en_transito_alm": round(total_en_transito_alm, 2),
            },
            "almacenes": almacenes,
        }
    finally:
        conn.close()


@router.get("/tab/{tab_name}/{codigo}")
def cargar_tab_item_live(tab_name: str, codigo: str):
    """Carga bajo demanda solo la pestana solicitada (ventas, precios, oc, comprometidos, alternativos)."""
    cod = _clean_str(codigo)
    tab = _clean_str(tab_name).lower()
    if not cod:
        raise HTTPException(status_code=400, detail="Codigo requerido")
    if tab not in ("ventas", "precios", "oc", "comprometidos", "alternativos", "transferencias"):
        raise HTTPException(status_code=400, detail="Pestana no valida")

    conn = open_spring_connection()
    try:
        cur = conn.cursor()

        if tab == "ventas":
            cur.execute("""
                SELECT TOP 150
                    LTRIM(RTRIM(ISNULL(c.TipoComprobante, ''))) AS TipoDoc,
                    LTRIM(RTRIM(ISNULL(c.SerieDocumento, ''))) AS Serie,
                    ISNULL(c.NumeroDocumento, 0) AS NroDoc,
                    c.FechaEmision,
                    LTRIM(RTRIM(ISNULL(c.ClienteNombres, ''))) AS Cliente,
                    LTRIM(RTRIM(ISNULL(c.ClienteRUC, ''))) AS RUC,
                    LTRIM(RTRIM(ISNULL(c.Moneda, 'EX'))) AS Moneda,
                    ISNULL(c.TipoCambio, 1) AS TC,
                    ISNULL(d.Cantidad, 0) AS Cantidad,
                    ISNULL(d.PrecioBase, 0) AS PrecioBase,
                    ISNULL(d.PrecioBaseExt, 0) AS PrecioBaseExt,
                    ISNULL(d.MontoBruto, 0) AS MontoBruto,
                    ISNULL(d.MontoBrutoExt, 0) AS MontoBrutoExt,
                    ISNULL(d.MontoTotalExt, 0) AS MontoTotalExt,
                    ISNULL(c.MontoBrutoExt, 0) AS DocBrutoExt,
                    ISNULL(c.MontoBruto, 0) AS DocBruto,
                    LTRIM(RTRIM(ISNULL(c.Estado, ''))) AS Estado,
                    LTRIM(RTRIM(ISNULL(d.Almacen, ISNULL(d.almacencodigo, '')))) AS Almacen
                FROM IN_ComprobanteDetalle d WITH (NOLOCK)
                INNER JOIN IN_Comprobante c WITH (NOLOCK)
                    ON d.Companyowner = c.companyowner AND d.Comprobante = c.Comprobante
                WHERE d.Componente = ?
                  AND ISNULL(c.Estado, '') <> 'AN'
                ORDER BY c.FechaEmision DESC, c.NumeroDocumento DESC
            """, (cod,))
            rows_out = []
            for r in cur.fetchall():
                tipo_d = _clean_str(r[0])
                serie_d = _clean_str(r[1])
                nro_d = str(r[2]).strip()
                doc_str = f"{tipo_d}-{serie_d}-{nro_d}" if serie_d else f"{tipo_d}-{nro_d}"
                mon = _clean_str(r[6]) or "EX"
                tc = _to_float(r[7], 1.0) or 1.0
                cant = round(_to_float(r[8]), 2)
                p_base = _to_float(r[9])
                p_ext = _to_float(r[10])
                m_bruto = _to_float(r[11])
                m_bruto_ext = _to_float(r[12])
                m_tot_ext = _to_float(r[13])
                doc_bruto_ext = _to_float(r[14])
                doc_bruto = _to_float(r[15])

                if m_bruto_ext > 0:
                    total_linea_usd = m_bruto_ext
                elif m_tot_ext > 0:
                    total_linea_usd = m_tot_ext
                elif m_bruto > 0:
                    total_linea_usd = m_bruto / tc if mon == "LO" else m_bruto
                else:
                    total_linea_usd = 0.0

                if p_ext > 0:
                    precio_unit_usd = p_ext
                elif p_base > 0:
                    precio_unit_usd = p_base / tc if mon == "LO" else p_base
                elif cant > 0 and total_linea_usd > 0:
                    precio_unit_usd = total_linea_usd / cant
                else:
                    precio_unit_usd = 0.0

                if doc_bruto_ext > 0:
                    monto_doc_usd = doc_bruto_ext
                elif doc_bruto > 0:
                    monto_doc_usd = doc_bruto / tc if mon == "LO" else doc_bruto
                else:
                    monto_doc_usd = total_linea_usd

                rows_out.append({
                    "documento": doc_str,
                    "tipo": tipo_d,
                    "fecha": _fmt_date(r[3]),
                    "cliente": _clean_str(r[4]),
                    "ruc": _clean_str(r[5]),
                    "cantidad": cant,
                    "precio_unit_usd": round(precio_unit_usd, 2),
                    "total_linea_usd": round(total_linea_usd, 2),
                    "monto_doc_usd": round(monto_doc_usd, 2),
                    "almacen": _clean_str(r[17]),
                    "estado": _clean_str(r[16]),
                })
            return {"tab": tab, "rows": rows_out}

        if tab == "precios":
            cur.execute("""
                SELECT TOP 1
                    LTRIM(RTRIM(ISNULL(Moneda, 'EX'))) AS Moneda,
                    ISNULL(PrecioVenta, 0) AS PrecioVenta,
                    ISNULL(PrecioBase, 0) AS PrecioBase
                FROM IN_ComponenteCompany WITH (NOLOCK)
                WHERE Componente = ?
                ORDER BY CASE WHEN Estado = 'A' THEN 0 ELSE 1 END, UltimaFechaModif DESC
            """, (cod,))
            rp = cur.fetchone()
            mon_pr = _clean_str(rp[0]) if rp else "EX"
            p_vta = round(_to_float(rp[1]), 2) if rp else 0.0
            p_base = round(_to_float(rp[2]), 2) if rp else 0.0
            mon_lbl = "Extranjera (USD)" if mon_pr == "EX" else "Local (PEN)"

            rows_out = []
            try:
                cur.execute("""
                    SELECT LTRIM(RTRIM(SistemaVenta)), LTRIM(RTRIM(ISNULL(DescripcionLocal, SistemaVenta)))
                    FROM IN_SistemaVenta WITH (NOLOCK)
                    WHERE ISNULL(Estado, 'A') = 'A'
                    ORDER BY SistemaVenta
                """)
                for c_cod, c_desc in cur.fetchall():
                    rows_out.append({
                        "codigo": _clean_str(c_cod),
                        "canal": _clean_str(c_desc),
                        "moneda": mon_lbl,
                        "precio_base": p_base,
                        "precio_venta": p_vta,
                    })
            except Exception:
                rows_out = [{"codigo": "001", "canal": "Default", "moneda": mon_lbl, "precio_base": p_base, "precio_venta": p_vta}]
            return {"tab": tab, "rows": rows_out}

        if tab == "oc":
            cur.execute("""
                SELECT TOP 60
                    LTRIM(RTRIM(d.NumeroOrden)) AS NumeroOrden,
                    oc.FechaPreparacion,
                    COALESCE(d.FechaPrometida, oc.FechaPrometida) AS FechaPrometida,
                    LTRIM(RTRIM(ISNULL(oc.AlmacenCodigo, ''))) AS Almacen,
                    LTRIM(RTRIM(ISNULL(oc.MonedaCodigo, 'EX'))) AS Moneda,
                    ISNULL(d.CantidadPedida, 0) AS CantidadPedida,
                    ISNULL(d.CantidadRecibida, 0) AS CantidadRecibida,
                    ISNULL(d.PrecioUnitario, 0) AS PrecioUnitario,
                    LTRIM(RTRIM(ISNULL(d.Estado, ''))) AS Estado
                FROM WH_OrdenCompraDetalle d WITH (NOLOCK)
                LEFT JOIN WH_OrdenCompra oc WITH (NOLOCK)
                    ON oc.CompaniaSocio = d.CompaniaSocio AND oc.NumeroOrden = d.NumeroOrden
                WHERE d.Item = ?
                  AND ISNULL(d.Estado, '') NOT IN ('AN', 'CA')
                ORDER BY
                    CASE WHEN (ISNULL(d.CantidadPedida, 0) - ISNULL(d.CantidadRecibida, 0)) > 0 THEN 0 ELSE 1 END,
                    oc.FechaPreparacion DESC
            """, (cod,))
            rows_out = []
            for r in cur.fetchall():
                pedida = round(_to_float(r[5]), 2)
                recibida = round(_to_float(r[6]), 2)
                rows_out.append({
                    "numero_orden": _clean_str(r[0]),
                    "fecha_emision": _fmt_date(r[1]),
                    "fecha_prometida": _fmt_date(r[2]),
                    "almacen": _clean_str(r[3]),
                    "moneda": _clean_str(r[4]),
                    "cantidad_pedida": pedida,
                    "cantidad_recibida": recibida,
                    "pendiente": round(max(0.0, pedida - recibida), 2),
                    "precio_unitario": round(_to_float(r[7]), 2),
                    "estado": _clean_str(r[8]),
                })
            return {"tab": tab, "rows": rows_out}

        if tab == "comprometidos":
            cur.execute("""
                SELECT TOP 60
                    LTRIM(RTRIM(ISNULL(p.TipoPedidoCotizacion, ''))) AS Tipo,
                    ISNULL(p.NumeroDocumento, p.PedidoCotizacion) AS NroPedido,
                    p.FechaEmision,
                    LTRIM(RTRIM(ISNULL(p.ClienteNombres, ''))) AS Cliente,
                    LTRIM(RTRIM(ISNULL(d.AlmacenCodigo, ''))) AS Almacen,
                    ISNULL(d.Cantidad, 0) AS Cantidad,
                    ISNULL(d.CantidadComprometida, 0) AS Comprometida,
                    ISNULL(d.CantidadPorAtender, 0) AS PorAtender,
                    ISNULL(d.PrecioBase, 0) AS PrecioBase,
                    LTRIM(RTRIM(ISNULL(p.Estado, ''))) AS Estado
                FROM CM_PedidoDetalle d WITH (NOLOCK)
                INNER JOIN CM_Pedido p WITH (NOLOCK)
                    ON d.companyowner = p.companyowner AND d.PedidoCotizacion = p.PedidoCotizacion
                WHERE d.Componente = ?
                  AND p.TipoPedidoCotizacion = 'PE'
                  AND p.Estado IN ('AP', 'PE', 'PA')
                  AND ISNULL(d.Estado, '') NOT IN ('AN', 'CE', 'CO', 'FA')
                  AND (ISNULL(d.CantidadComprometida, 0) > 0 OR ISNULL(d.CantidadPorAtender, 0) > 0)
                ORDER BY p.FechaEmision DESC
            """, (cod,))
            rows_out = []
            for r in cur.fetchall():
                rows_out.append({
                    "tipo": _clean_str(r[0]),
                    "numero": str(r[1]).strip(),
                    "fecha": _fmt_date(r[2]),
                    "cliente": _clean_str(r[3]),
                    "almacen": _clean_str(r[4]),
                    "cantidad": round(_to_float(r[5]), 2),
                    "comprometida": round(_to_float(r[6]), 2),
                    "por_atender": round(_to_float(r[7]), 2),
                    "precio_base": round(_to_float(r[8]), 2),
                    "estado": _clean_str(r[9]),
                })
            return {"tab": tab, "rows": rows_out}

        if tab == "transferencias":
            rows_out = []
            # 1) Transferencias NT despachadas (TIE / TRA)
            cur.execute("""
                SELECT TOP 80
                    LTRIM(RTRIM(ISNULL(h.TransaccionCodigo, 'TIE'))) AS TransCod,
                    LTRIM(RTRIM(ISNULL(h.TipoDocumento, 'NT'))) AS TipoDoc,
                    LTRIM(RTRIM(ISNULL(h.NumeroDocumento, ''))) AS NroDoc,
                    h.FechaDocumento,
                    DATEDIFF(DAY, h.FechaDocumento, GETDATE()) AS Dias,
                    LTRIM(RTRIM(ISNULL(h.AlmacenCodigo, ''))) AS OrigCod,
                    LTRIM(RTRIM(ISNULL(ao.DescripcionLocal, h.AlmacenCodigo))) AS OrigDesc,
                    CASE WHEN h.TransaccionCodigo = 'TRA'
                         THEN LTRIM(RTRIM(ISNULL(h.AlmacenTraslado, '')))
                         ELSE LTRIM(RTRIM(ISNULL(h.TransferenciaAlmacenCodigo, ''))) END AS DestCod,
                    LTRIM(RTRIM(ISNULL(h.TransferenciaRecibidaFlag, 'N'))) AS RecFlag,
                    LTRIM(RTRIM(ISNULL(h.TransferenciaNumeroDocumento, ''))) AS NroTII,
                    LTRIM(RTRIM(ISNULL(h.ComercialGuiaNumero, ''))) AS Guia,
                    LTRIM(RTRIM(ISNULL(h.ReferenciaNumeroDocumento, ''))) AS RefRQ,
                    ISNULL(d.Cantidad, 0) AS Enviada,
                    ISNULL(d.CantidadRecibida, 0) AS Recibida,
                    LTRIM(RTRIM(ISNULL(h.UltimoUsuario, ''))) AS Usuario,
                    LTRIM(RTRIM(ISNULL(h.Comentario, ''))) AS Comentario
                FROM WH_TransaccionDetalle d WITH (NOLOCK)
                INNER JOIN WH_TransaccionHeader h WITH (NOLOCK)
                    ON d.CompaniaSocio = h.CompaniaSocio
                   AND d.TipoDocumento = h.TipoDocumento
                   AND d.NumeroDocumento = h.NumeroDocumento
                LEFT JOIN WH_AlmacenMast ao WITH (NOLOCK) ON ao.AlmacenCodigo = h.AlmacenCodigo
                WHERE d.Item = ?
                  AND ISNULL(h.Estado, '') <> 'AN'
                  AND ISNULL(h.TransferenciaAnuladaFlag, 'N') <> 'S'
                  AND (
                      (h.TransaccionCodigo = 'TIE' AND ISNULL(h.TransferenciaAlmacenCodigo, '') <> '')
                      OR (h.TransaccionCodigo = 'TRA' AND ISNULL(h.AlmacenTraslado, '') <> '' AND h.AlmacenCodigo <> h.AlmacenTraslado)
                  )
                ORDER BY
                    CASE WHEN h.TransaccionCodigo = 'TIE' AND ISNULL(h.TransferenciaRecibidaFlag, 'N') = 'N' THEN 0 ELSE 1 END ASC,
                    h.FechaDocumento DESC
            """, (cod,))
            for r in cur.fetchall():
                tcod = _clean_str(r[0])
                tdoc = _clean_str(r[1])
                ndoc = _clean_str(r[2])
                rec_f = "S" if tcod == "TRA" else _clean_str(r[8]).upper()
                env = round(_to_float(r[12]), 2)
                rec = env if (tcod == "TRA" or (rec_f == "S" and _to_float(r[13]) <= 0)) else round(_to_float(r[13]), 2)
                pend = round(max(0.0, env - rec), 2) if rec_f != "S" else 0.0
                rows_out.append({
                    "etapa": "DIRECTO (TRA)" if tcod == "TRA" else ("RECIBIDO" if rec_f == "S" else "EN CAMINO (TIE)"),
                    "documento": f"{tdoc}-{ndoc}",
                    "tipo_doc": tdoc,
                    "numero": ndoc,
                    "guia": _clean_str(r[10]),
                    "rq_ref": f"RQ-{_clean_str(r[11])}" if _clean_str(r[11]) else "",
                    "fecha": _fmt_date(r[3]),
                    "dias": int(_to_float(r[4], 0)) if rec_f != "S" else 0,
                    "origen": _clean_str(r[5]),
                    "origen_desc": _clean_str(r[6]),
                    "destino": _clean_str(r[7]),
                    "ingreso_tii": _clean_str(r[9]),
                    "enviada": env,
                    "recibida": rec,
                    "en_camino": pend,
                    "usuario": _clean_str(r[14]),
                    "comentario": _clean_str(r[15]),
                })

            # 2) Requisiciones RQ de transferencia aprobadas/en revision pendientes de despachar
            try:
                cur.execute("""
                    SELECT TOP 30
                        LTRIM(RTRIM(rc.RequisicionNumero)) AS NroRQ,
                        LTRIM(RTRIM(ISNULL(rc.Estado, ''))) AS EstCab,
                        rc.FechaPreparacion,
                        DATEDIFF(DAY, rc.FechaPreparacion, GETDATE()) AS Dias,
                        LTRIM(RTRIM(ISNULL(rc.AlmacenCodigo, ''))) AS OrigCod,
                        LTRIM(RTRIM(ISNULL(rc.DireccionDestino, ''))) AS DestCod,
                        ISNULL(rd.CantidadPedida, 0) AS Pedida,
                        ISNULL(rd.CantidadRecibida, 0) AS Atendida,
                        LTRIM(RTRIM(ISNULL(rc.UltimoUsuario, ''))) AS Usuario,
                        LTRIM(RTRIM(ISNULL(rc.Comentarios, ''))) AS Coment
                    FROM WH_RequisicionDetalle rd WITH (NOLOCK)
                    INNER JOIN WH_Requisiciones rc WITH (NOLOCK)
                        ON rc.CompaniaSocio = rd.CompaniaSocio AND rc.RequisicionNumero = rd.RequisicionNumero
                    WHERE rd.Item = ?
                      AND rc.ComprasAlmacenFlag = 'A'
                      AND ISNULL(rc.Estado, '') IN ('AP', 'RV')
                      AND ISNULL(rd.Estado, '') NOT IN ('AN', 'CE', 'CO')
                      AND (ISNULL(rd.CantidadPedida, 0) - ISNULL(rd.CantidadRecibida, 0)) > 0
                    ORDER BY rc.FechaPreparacion DESC
                """, (cod,))
                for r in cur.fetchall():
                    ped = round(_to_float(r[6]), 2)
                    ate = round(_to_float(r[7]), 2)
                    pend = round(max(0.0, ped - ate), 2)
                    rows_out.insert(0, {
                        "etapa": f"RQ POR DESPACHAR ({_clean_str(r[1])})",
                        "documento": f"RQ-{_clean_str(r[0])}",
                        "tipo_doc": "RQ",
                        "numero": _clean_str(r[0]),
                        "guia": "",
                        "rq_ref": f"RQ-{_clean_str(r[0])}",
                        "fecha": _fmt_date(r[2]),
                        "dias": int(_to_float(r[3], 0)),
                        "origen": _clean_str(r[4]),
                        "origen_desc": _clean_str(r[4]),
                        "destino": _clean_str(r[5]),
                        "ingreso_tii": "",
                        "enviada": ped,
                        "recibida": ate,
                        "en_camino": pend,
                        "usuario": _clean_str(r[8]),
                        "comentario": _clean_str(r[9]),
                    })
            except Exception:
                pass
            return {"tab": tab, "rows": rows_out}

        # tab == "alternativos"
        cur.execute("""
            WITH AltCod AS (
                SELECT LTRIM(RTRIM(ItemAlternativo)) AS AltItem
                FROM WH_ItemAlternativo WITH (NOLOCK)
                WHERE Item = ? AND ISNULL(Estado, 'A') = 'A'
                UNION
                SELECT LTRIM(RTRIM(Item)) AS AltItem
                FROM WH_ItemAlternativo WITH (NOLOCK)
                WHERE ItemAlternativo = ? AND ISNULL(Estado, 'A') = 'A'
            )
            SELECT
                a.AltItem,
                LTRIM(RTRIM(ISNULL(m.DescripcionLocal, ''))) AS Descripcion,
                LTRIM(RTRIM(ISNULL(m.UnidadCodigo, ''))) AS Unidad,
                ISNULL(st.StockActual, 0) AS StockActual,
                ISNULL(st.StockDisponible, 0) AS StockDisponible,
                ISNULL(pr.PrecioBase, 0) AS PrecioBase
            FROM AltCod a
            LEFT JOIN WH_ItemMast m WITH (NOLOCK) ON m.Item = a.AltItem
            OUTER APPLY (
                SELECT
                    SUM(ISNULL(l.StockActual, 0)) AS StockActual,
                    SUM(
                        CASE
                            WHEN ISNULL(l.StockActual, 0) - ISNULL(l.StockComprometido, 0) < 0 THEN 0
                            ELSE ISNULL(l.StockActual, 0) - ISNULL(l.StockComprometido, 0)
                        END
                    ) AS StockDisponible
                FROM WH_ItemAlmacenLote l WITH (NOLOCK)
                WHERE l.Item = a.AltItem
            ) st
            OUTER APPLY (
                SELECT TOP 1 c.PrecioBase
                FROM IN_ComponenteCompany c WITH (NOLOCK)
                WHERE c.Componente = a.AltItem
                ORDER BY CASE WHEN c.Estado = 'A' THEN 0 ELSE 1 END, c.UltimaFechaModif DESC
            ) pr
            WHERE a.AltItem <> ?
            ORDER BY ISNULL(st.StockDisponible, 0) DESC, a.AltItem
        """, (cod, cod, cod))
        rows_out = []
        for r in cur.fetchall():
            rows_out.append({
                "codigo": _clean_str(r[0]),
                "descripcion": _clean_str(r[1]),
                "unidad": _clean_str(r[2]),
                "stock_actual": round(_to_float(r[3]), 2),
                "stock_disponible": round(_to_float(r[4]), 2),
                "precio_base": round(_to_float(r[5]), 2),
            })
        return {"tab": tab, "rows": rows_out}
    finally:
        conn.close()
