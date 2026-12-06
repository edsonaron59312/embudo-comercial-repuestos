import os
import py_compile
import shutil

ROUTER_PATH = os.path.join("app_embudo", "domains", "rentabilidad", "router.py")
JS_PATH = os.path.join("app_embudo", "static", "js", "ui_enterprise.js")
SCRIPTS_PATH = os.path.join("app_embudo", "templates", "partials", "_scripts.html")


def backup_file(path: str):
    bak = path + ".bak_refact"
    if not os.path.exists(bak):
        shutil.copy2(path, bak)


def parchar_router():
    backup_file(ROUTER_PATH)
    with open(ROUTER_PATH, "r", encoding="utf-8") as fh:
        txt = fh.read()

    if "def _cargar_movimientos_oficiales_asesor(" in txt:
        print("[SKIP] router.py ya tiene _cargar_movimientos_oficiales_asesor")
        return

    helper_code = '''def _cargar_movimientos_oficiales_asesor(db_path: str, per_clean: str, cod_norm: str, dia: str) -> dict:
    import sqlite3

    vacio = {
        "venta_bruta_usd": 0.0,
        "notas_credito_usd": 0.0,
        "venta_neta_usd": 0.0,
        "cant_fa": 0,
        "cant_nc": 0,
        "cant_refact_pares": 0,
        "refacturaciones": [],
        "documentos": [],
    }
    partes = per_clean.split("_")
    if len(partes) != 2 or not (partes[0].isdigit() and partes[1].isdigit()):
        return vacio

    anno_v, mes_v = int(partes[0]), int(partes[1])
    cod_sin_ceros = cod_norm.lstrip("0") or cod_norm

    con = sqlite3.connect(db_path, timeout=20)
    try:
        has_tbl = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='velocimetro_oficial_detalle'"
        ).fetchone()
        if not has_tbl:
            return vacio

        df_det = pd.read_sql_query(
            """
            SELECT fecha, fecha_hora, comprobante, tipo_comprobante, doc_fiscal,
                   cliente_nombre, cliente_ruc, venta_bruta_usd, notas_credito_usd,
                   venta_neta_usd, costo_usd
            FROM velocimetro_oficial_detalle
            WHERE anno = ?
              AND mes = ?
              AND (
                  TRIM(CAST(id_vendedor AS TEXT)) = ?
                  OR LTRIM(TRIM(CAST(id_vendedor AS TEXT)), '0') = ?
              )
            """,
            con,
            params=(anno_v, mes_v, cod_norm, cod_sin_ceros),
        )
    finally:
        con.close()

    if df_det.empty:
        return vacio

    df_det["Dia"] = df_det["fecha"].fillna("").astype(str).str.slice(0, 10)
    if dia and dia.strip():
        df_det = _filtrar_fecha(df_det, dia.strip())
    if df_det.empty:
        return vacio

    for col in ("venta_bruta_usd", "notas_credito_usd", "venta_neta_usd", "costo_usd"):
        df_det[col] = pd.to_numeric(df_det[col], errors="coerce").fillna(0.0)

    df_det["tipo_norm"] = df_det["tipo_comprobante"].fillna("FA").astype(str).str.strip().str.upper()
    df_det["comp_str"] = df_det["comprobante"].fillna("").astype(str).str.strip()
    df_det["doc_str"] = df_det["doc_fiscal"].fillna("").astype(str).str.strip()
    df_det["cli_str"] = df_det["cliente_nombre"].fillna("-").astype(str).str.strip()
    df_det["ruc_str"] = df_det["cliente_ruc"].fillna("").astype(str).str.strip()
    df_det["fh_str"] = df_det["fecha_hora"].fillna("").astype(str).str.strip()

    grp = df_det.groupby(["comp_str", "tipo_norm"], as_index=False).agg(
        doc_fiscal=("doc_str", "first"),
        fecha=("Dia", "first"),
        fecha_hora=("fh_str", "max"),
        cliente=("cli_str", "first"),
        cliente_ruc=("ruc_str", "first"),
        venta_bruta_usd=("venta_bruta_usd", "sum"),
        notas_credito_usd=("notas_credito_usd", "sum"),
        venta_neta_usd=("venta_neta_usd", "sum"),
        costo_usd=("costo_usd", "sum"),
        items=("comp_str", "size"),
    )

    docs = []
    for _, r in grp.iterrows():
        tipo = str(r["tipo_norm"])
        bruta = round(float(r["venta_bruta_usd"]), 2)
        nc_val = round(float(r["notas_credito_usd"]), 2)
        neta = round(float(r["venta_neta_usd"]), 2)
        costo = round(float(r["costo_usd"]), 2)
        es_nc = (tipo == "NC") or (nc_val < 0 and bruta == 0)
        monto_doc = nc_val if es_nc else bruta
        nro_mostrar = str(r["doc_fiscal"] or r["comp_str"] or "-")
        docs.append({
            "comprobante": str(r["comp_str"]),
            "nro": nro_mostrar,
            "tipo": "NC" if es_nc else tipo,
            "fecha": str(r["fecha"] or "-"),
            "fecha_hora": str(r["fecha_hora"] or ""),
            "cliente": str(r["cliente"] or "-"),
            "cliente_ruc": str(r["cliente_ruc"] or ""),
            "monto_usd": round(monto_doc, 2),
            "venta_neta_usd": neta,
            "costo_usd": costo,
            "items": int(r["items"]),
            "es_refacturacion": False,
            "etiqueta": "NC" if es_nc else tipo,
        })

    # Emparejar pares NC + FA por mismo cliente y mismo monto absoluto (tolerancia $0.05)
    ncs = [d for d in docs if d["tipo"] == "NC"]
    fas = [d for d in docs if d["tipo"] != "NC"]
    usados_fa = set()
    refacturaciones = []

    for d_nc in ncs:
        cli_key = (d_nc["cliente_ruc"] or d_nc["cliente"]).upper()
        abs_nc = abs(d_nc["monto_usd"])
        if abs_nc <= 0:
            continue
        for idx_fa, d_fa in enumerate(fas):
            if idx_fa in usados_fa:
                continue
            cli_fa_key = (d_fa["cliente_ruc"] or d_fa["cliente"]).upper()
            if cli_fa_key == cli_key and abs(abs(d_fa["monto_usd"]) - abs_nc) <= 0.05:
                usados_fa.add(idx_fa)
                d_nc["es_refacturacion"] = True
                d_nc["etiqueta"] = "NC REFACTURACION"
                d_fa["es_refacturacion"] = True
                d_fa["etiqueta"] = "FA REFACTURACION"
                refacturaciones.append({
                    "cliente": d_nc["cliente"],
                    "cliente_ruc": d_nc["cliente_ruc"],
                    "monto_usd": round(abs_nc, 2),
                    "nc_nro": d_nc["nro"],
                    "nc_comp": d_nc["comprobante"],
                    "nc_fecha": d_nc["fecha_hora"] or d_nc["fecha"],
                    "fa_nro": d_fa["nro"],
                    "fa_comp": d_fa["comprobante"],
                    "fa_fecha": d_fa["fecha_hora"] or d_fa["fecha"],
                    "efecto_neto_usd": round(d_fa["monto_usd"] + d_nc["monto_usd"], 2),
                })
                break

    docs.sort(key=lambda x: (x["fecha"], 1 if x["es_refacturacion"] else 0, x["tipo"] == "NC", x["comprobante"]), reverse=True)

    return {
        "venta_bruta_usd": round(float(df_det["venta_bruta_usd"].sum()), 2),
        "notas_credito_usd": round(float(df_det["notas_credito_usd"].sum()), 2),
        "venta_neta_usd": round(float(df_det["venta_neta_usd"].sum()), 2),
        "cant_fa": len(fas),
        "cant_nc": len(ncs),
        "cant_refact_pares": len(refacturaciones),
        "refacturaciones": refacturaciones,
        "documentos": docs[:150],
    }


@router.get("/asesor_radiografia")'''

    anchor_route = '@router.get("/asesor_radiografia")'
    if anchor_route not in txt:
        raise RuntimeError("No se encontro @router.get('/asesor_radiografia') en router.py")
    txt = txt.replace(anchor_route, helper_code, 1)

    anchor_empty = '        return {"ok": True, "resumen": {"venta_usd": 0, "costo_usd": 0, "margen_usd": 0, "margen_pct": 0, "pedidos": 0, "pendientes": 0}, "top_clientes": [], "pendientes": [], "skus_bajo_mg": [], "serie_diaria": []}'
    new_empty = '''        movs_of = _cargar_movimientos_oficiales_asesor(db_path, per_clean, cod_norm, dia)
        return {"ok": True, "resumen": {"venta_usd": 0, "costo_usd": 0, "margen_usd": 0, "margen_pct": 0, "pedidos": 0, "pendientes": 0}, "top_clientes": [], "clientes_todos": [], "facturas_detalle": [], "movimientos_oficiales": movs_of, "pendientes": [], "skus_bajo_mg": [], "serie_diaria": []}'''
    if anchor_empty in txt:
        txt = txt.replace(anchor_empty, new_empty, 1)

    anchor_ret = '''        "top_clientes": top_cli, "clientes_todos": clientes_todos, "facturas_detalle": facturas_detalle,
        "pendientes": pend_list,'''
    new_ret = '''        "top_clientes": top_cli, "clientes_todos": clientes_todos, "facturas_detalle": facturas_detalle,
        "movimientos_oficiales": _cargar_movimientos_oficiales_asesor(db_path, per_clean, cod_norm, dia),
        "pendientes": pend_list,'''
    if anchor_ret not in txt:
        raise RuntimeError("No se encontro el bloque de retorno final en get_asesor_radiografia")
    txt = txt.replace(anchor_ret, new_ret, 1)

    with open(ROUTER_PATH, "w", encoding="utf-8") as fh:
        fh.write(txt)
    py_compile.compile(ROUTER_PATH, doraise=True)
    print("[OK] router.py actualizado y validado sin errores de sintaxis.")


def parchar_js():
    backup_file(JS_PATH)
    with open(JS_PATH, "r", encoding="utf-8") as fh:
        js = fh.read()

    if "drw-tab-mov" in js:
        print("[SKIP] ui_enterprise.js ya tiene la pestana NC / Refact")
        return

    old_vars = '''      const listaClientes = (d.clientes_todos && d.clientes_todos.length) ? d.clientes_todos : (d.top_clientes || []);
      const listaFacturas = d.facturas_detalle || [];'''

    new_vars = '''      const listaClientes = (d.clientes_todos && d.clientes_todos.length) ? d.clientes_todos : (d.top_clientes || []);
      const listaFacturas = d.facturas_detalle || [];
      const movsOf = d.movimientos_oficiales || {};
      const listaDocsOf = movsOf.documentos || [];
      const listaRefact = movsOf.refacturaciones || [];
      const cantNC = Number(movsOf.cant_nc || 0);
      const cantRefactPares = Number(movsOf.cant_refact_pares || 0);

      const refactCardsHTML = listaRefact.length
        ? `<div class="mb-2.5 space-y-1.5">${listaRefact.map(rf => `
            <div class="rounded-lg border border-amber-200 bg-amber-50/70 p-2 text-[11px]">
              <div class="flex items-center justify-between gap-2">
                <span class="font-bold text-amber-900 truncate">${escHtml(rf.cliente)}</span>
                <span class="px-1.5 py-0.5 rounded bg-amber-200/80 text-amber-950 font-extrabold text-[9px] shrink-0">REFACTURACION NETA $0</span>
              </div>
              <div class="mt-1 grid grid-cols-2 gap-1.5 text-[10px] tabular-nums">
                <div class="bg-white/80 rounded px-1.5 py-1 border border-rose-200">
                  <span class="font-bold text-rose-700">1. NC #${escHtml(rf.nc_nro || rf.nc_comp)}</span>
                  <div class="text-rose-700 font-extrabold">-${fmtUSD(rf.monto_usd)}</div>
                  <div class="text-slate-400 text-[9px]">${escHtml(String(rf.nc_fecha || '').slice(0, 16))}</div>
                </div>
                <div class="bg-white/80 rounded px-1.5 py-1 border border-emerald-200">
                  <span class="font-bold text-emerald-700">2. FA #${escHtml(rf.fa_nro || rf.fa_comp)}</span>
                  <div class="text-emerald-700 font-extrabold">+${fmtUSD(rf.monto_usd)}</div>
                  <div class="text-slate-400 text-[9px]">${escHtml(String(rf.fa_fecha || '').slice(0, 16))}</div>
                </div>
              </div>
            </div>`).join('')}</div>`
        : '';

      const movHTML = (listaDocsOf.length || listaRefact.length)
        ? refactCardsHTML + listaDocsOf.map(m => {
            const esNC = m.tipo === 'NC';
            const badgeCls = m.es_refacturacion
              ? 'bg-amber-100 text-amber-900 border border-amber-300'
              : (esNC ? 'bg-rose-100 text-rose-800 border border-rose-200' : 'bg-emerald-100 text-emerald-800 border border-emerald-200');
            const montoCls = esNC ? 'text-rose-700' : 'text-emerald-700';
            const signo = esNC ? '' : '+';
            return `
              <div class="flex items-center justify-between py-1.5 border-b border-slate-100 last:border-0 text-xs">
                <div class="min-w-0 pr-2">
                  <div class="flex items-center gap-1.5 flex-wrap">
                    <span class="px-1.5 py-0.5 rounded text-[9px] font-extrabold ${badgeCls}">${escHtml(m.etiqueta || m.tipo)}</span>
                    <span class="font-mono font-bold text-slate-800">${escHtml(m.nro || m.comprobante)}</span>
                    <span class="text-[10px] text-slate-400">${escHtml(String(m.fecha_hora || m.fecha || '').slice(0, 16))}</span>
                  </div>
                  <p class="text-[10px] text-slate-500 truncate mt-0.5">${escHtml(m.cliente)} (${m.items || 0} items)</p>
                </div>
                <div class="text-right shrink-0 tabular-nums">
                  <p class="font-bold ${montoCls}">${signo}${fmtUSD(m.monto_usd)}</p>
                  <p class="text-[9px] text-slate-400">Comp. ${escHtml(m.comprobante)}</p>
                </div>
              </div>`;
          }).join('')
        : '<p class="text-xs text-slate-400">Sin comprobantes oficiales registrados en este corte.</p>';'''

    if old_vars not in js:
        raise RuntimeError("No se encontro listaClientes/listaFacturas en ui_enterprise.js")
    js = js.replace(old_vars, new_vars, 1)

    old_kpi_venta = '''          <div class="bg-white rounded-xl border border-slate-200 p-3">
            <p class="text-[10px] font-bold uppercase text-slate-500">Venta Neta</p>
            <p class="text-lg font-bold text-emerald-700">${fmtUSD0(r.venta_usd || 0)}</p>
          </div>'''

    new_kpi_venta = '''          <div class="bg-white rounded-xl border border-slate-200 p-3">
            <p class="text-[10px] font-bold uppercase text-slate-500">Venta Neta</p>
            <p class="text-lg font-bold text-emerald-700">${fmtUSD0(r.venta_usd || 0)}</p>
            ${cantNC > 0 ? `<p class="text-[10px] text-slate-500 mt-0.5 tabular-nums">Bruta: ${fmtUSD0(movsOf.venta_bruta_usd || 0)} | NC: <span class="text-rose-700 font-semibold">${fmtUSD0(movsOf.notas_credito_usd || 0)}</span>${cantRefactPares > 0 ? ` <span class="px-1 rounded bg-amber-100 text-amber-800 font-bold text-[9px]">${cantRefactPares} Refact.</span>` : ''}</p>` : ''}
          </div>'''

    if old_kpi_venta not in js:
        raise RuntimeError("No se encontro el bloque KPI Venta Neta en ui_enterprise.js")
    js = js.replace(old_kpi_venta, new_kpi_venta, 1)

    old_tabs = '''        <div class="bg-white rounded-xl border border-slate-200 p-3.5">
          <div class="flex items-center justify-between gap-2 mb-2">
            <h4 class="text-[11px] font-bold uppercase text-slate-700">Cartera Facturada</h4>
            <div class="inline-flex bg-slate-100 p-0.5 rounded-md">
              <button type="button" id="drw-tab-cli" onclick="document.getElementById('drw-pane-cli').classList.remove('hidden');document.getElementById('drw-pane-fac').classList.add('hidden');this.className='px-2 py-0.5 text-[10px] font-bold rounded bg-brand-dark text-white';document.getElementById('drw-tab-fac').className='px-2 py-0.5 text-[10px] font-semibold rounded text-slate-600';" class="px-2 py-0.5 text-[10px] font-bold rounded bg-brand-dark text-white">Clientes (${listaClientes.length})</button>
              <button type="button" id="drw-tab-fac" onclick="document.getElementById('drw-pane-fac').classList.remove('hidden');document.getElementById('drw-pane-cli').classList.add('hidden');this.className='px-2 py-0.5 text-[10px] font-bold rounded bg-brand-dark text-white';document.getElementById('drw-tab-cli').className='px-2 py-0.5 text-[10px] font-semibold rounded text-slate-600';" class="px-2 py-0.5 text-[10px] font-semibold rounded text-slate-600">Facturas (${listaFacturas.length})</button>
            </div>
          </div>
          <div id="drw-pane-cli" class="max-h-60 overflow-y-auto pr-1">${cliHTML}</div>
          <div id="drw-pane-fac" class="hidden max-h-60 overflow-y-auto pr-1">${facHTML}</div>
        </div>'''

    new_tabs = '''        <div class="bg-white rounded-xl border border-slate-200 p-3.5">
          <div class="flex items-center justify-between gap-2 mb-2 flex-wrap">
            <h4 class="text-[11px] font-bold uppercase text-slate-700">Cartera y Comprobantes</h4>
            <div class="inline-flex bg-slate-100 p-0.5 rounded-md">
              <button type="button" id="drw-tab-cli" onclick="['cli','fac','mov'].forEach(k=>{document.getElementById('drw-pane-'+k).classList.toggle('hidden',k!=='cli');document.getElementById('drw-tab-'+k).className=k==='cli'?'px-2 py-0.5 text-[10px] font-bold rounded bg-brand-dark text-white':'px-2 py-0.5 text-[10px] font-semibold rounded text-slate-600';});" class="px-2 py-0.5 text-[10px] font-bold rounded bg-brand-dark text-white">Clientes (${listaClientes.length})</button>
              <button type="button" id="drw-tab-fac" onclick="['cli','fac','mov'].forEach(k=>{document.getElementById('drw-pane-'+k).classList.toggle('hidden',k!=='fac');document.getElementById('drw-tab-'+k).className=k==='fac'?'px-2 py-0.5 text-[10px] font-bold rounded bg-brand-dark text-white':'px-2 py-0.5 text-[10px] font-semibold rounded text-slate-600';});" class="px-2 py-0.5 text-[10px] font-semibold rounded text-slate-600">Facturas (${listaFacturas.length})</button>
              <button type="button" id="drw-tab-mov" onclick="['cli','fac','mov'].forEach(k=>{document.getElementById('drw-pane-'+k).classList.toggle('hidden',k!=='mov');document.getElementById('drw-tab-'+k).className=k==='mov'?'px-2 py-0.5 text-[10px] font-bold rounded bg-brand-dark text-white':'px-2 py-0.5 text-[10px] font-semibold rounded text-slate-600';});" class="px-2 py-0.5 text-[10px] font-semibold rounded ${cantNC > 0 ? 'text-amber-800 bg-amber-100/80' : 'text-slate-600'}">NC / Refact (${listaDocsOf.length})</button>
            </div>
          </div>
          <div id="drw-pane-cli" class="max-h-60 overflow-y-auto pr-1">${cliHTML}</div>
          <div id="drw-pane-fac" class="hidden max-h-60 overflow-y-auto pr-1">${facHTML}</div>
          <div id="drw-pane-mov" class="hidden max-h-72 overflow-y-auto pr-1">${movHTML}</div>
        </div>'''

    if old_tabs not in js:
        raise RuntimeError("No se encontro el bloque Cartera Facturada en ui_enterprise.js")
    js = js.replace(old_tabs, new_tabs, 1)

    with open(JS_PATH, "w", encoding="utf-8") as fh:
        fh.write(js)
    print("[OK] ui_enterprise.js actualizado con pestana NC / Refact y desglose en Venta Neta.")

    if os.path.exists(SCRIPTS_PATH):
        with open(SCRIPTS_PATH, "r", encoding="utf-8") as fh:
            sc = fh.read()
        sc_new = sc.replace("ui_enterprise.js?v=60", "ui_enterprise.js?v=61")
        if sc_new != sc:
            with open(SCRIPTS_PATH, "w", encoding="utf-8") as fh:
                fh.write(sc_new)
            print("[OK] Cache-buster actualizado en _scripts.html")


if __name__ == "__main__":
    parchar_router()
    parchar_js()
    print("\n=== RADIOGRAFIA ACTUALIZADA CON TRAZABILIDAD DE NC Y REFACTURACION ===")
