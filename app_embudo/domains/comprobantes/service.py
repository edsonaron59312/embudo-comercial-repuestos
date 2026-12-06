from app_embudo.integrations.spring_erp import spring_erp_cursor


def _enriquecer_serie_numero_alertas(items_lista):
    if not items_lista:
        return items_lista
    ids = []
    for it in items_lista:
        c = str(it.get("comprobante") or "").strip()
        if c.isdigit():
            ids.append(int(c))
    if not ids:
        return items_lista
    mapa = {}
    try:
        unique_ids = tuple(set(ids))
        placeholders = ",".join("?" for _ in unique_ids)
        with spring_erp_cursor() as cur:
            cur.execute(
                f"""
                SELECT Comprobante, TipoComprobante, SerieDocumento, NumeroDocumento
                FROM IN_Comprobante WITH (NOLOCK)
                WHERE Comprobante IN ({placeholders})
                """,
                unique_ids,
            )
            for comp_id, _tdoc, serie, num in cur.fetchall():
                s = str(serie or "").strip().upper()
                n = str(num or "").strip()
                if s and n:
                    mapa[str(comp_id)] = f"{s}-{n}"
    except Exception:
        pass
    for it in items_lista:
        cid = str(it.get("comprobante") or "").strip()
        it["nro_documento"] = mapa.get(cid, f"#{cid}" if cid else "")
    return items_lista
