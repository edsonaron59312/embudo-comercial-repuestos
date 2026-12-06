import os

def parchar_router_ruc_cliente():
    router_path = os.path.join("app_embudo", "domains", "ml_pricing", "router.py")
    with open(router_path, "r", encoding="utf-8") as fh:
        txt = fh.read()

    old_model = '''class SimulacionRequest(BaseModel):
    codigo_repuesto: str
    cantidad: float = 1.0
    cliente_ruc: Optional[str] = ""
    precio_propuesto_usd: Optional[float] = None'''

    new_model = '''class SimulacionRequest(BaseModel):
    codigo_repuesto: str
    cantidad: float = 1.0
    cliente_ruc: Optional[str] = ""
    cliente_nombre: Optional[str] = ""
    precio_propuesto_usd: Optional[float] = None'''

    old_cli_lookup = '''        cli = None
        if ruc:
            cli_row = con.execute(
                "SELECT * FROM ml_perfiles_clientes WHERE Cliente_RUC = ? LIMIT 1",
                (ruc,),
            ).fetchone()
            if cli_row:
                cli = dict(cli_row)'''

    new_cli_lookup = '''        cli = None
        ruc_norm = re.sub(r"\\.0$", "", ruc)
        nom_clean = (req.cliente_nombre or "").strip()
        if ruc_norm:
            cli_row = con.execute(
                "SELECT * FROM ml_perfiles_clientes WHERE REPLACE(Cliente_RUC, '.0', '') = ? LIMIT 1",
                (ruc_norm,),
            ).fetchone()
            if cli_row:
                cli = dict(cli_row)
        if (cli is None) and nom_clean:
            cli_row = con.execute(
                "SELECT * FROM ml_perfiles_clientes WHERE UPPER(TRIM(Cliente_Nombre)) = UPPER(TRIM(?)) LIMIT 1",
                (nom_clean,),
            ).fetchone()
            if cli_row:
                cli = dict(cli_row)'''

    if old_model in txt:
        txt = txt.replace(old_model, new_model, 1)
    if old_cli_lookup in txt:
        txt = txt.replace(old_cli_lookup, new_cli_lookup, 1)

    with open(router_path, "w", encoding="utf-8") as fh:
        fh.write(txt)
    print("[OK] Router actualizado: normalizacion de RUC y busqueda exacta de cliente al simular.")


def actualizar_html_simulador():
    view_path = os.path.join("app_embudo", "templates", "views", "_ml_pricing.html")
    with open(view_path, "r", encoding="utf-8") as fh:
        html = fh.read()

    css_scopado = '''<!-- VISTA PRICING ML & PILOTO A/B EN TIEMPO REAL v2 -->
<style>
  #ml-sim-layout {
    display: grid;
    grid-template-columns: 1fr;
    gap: 1rem;
    align-items: start;
  }
  @media (min-width: 1024px) {
    #ml-sim-layout {
      grid-template-columns: 360px minmax(0, 1fr);
    }
  }
  #ml-sim-kpis {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.75rem;
  }
  @media (min-width: 768px) {
    #ml-sim-kpis {
      grid-template-columns: repeat(4, minmax(0, 1fr));
    }
  }
  #ml-sim-inputs-2col {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.65rem;
  }
  #ml-sim-chart-box {
    position: relative;
    width: 100%;
    height: 310px;
  }
  html.dark-mode #vista-mlpricing .ml-card-soft {
    background-color: #0f172a !important;
    border-color: #334155 !important;
  }
</style>'''

    inicio_panel2 = "    <!-- PANEL 2: Calculadora / Simulador Pre-Envio en Tiempo Real -->"
    inicio_panel3 = "    <!-- PANEL 3: Auditoria de Tarifario / Listas Alteradas en Spring ERP -->"

    nuevo_panel2 = '''    <!-- PANEL 2: Calculadora / Simulador Pre-Envio en Tiempo Real -->
    <div id="ml-pane-simulador" class="hidden p-4">
      <div id="ml-sim-layout">
        <!-- Columna Izquierda (360px fijos en desktop): Parametros -->
        <div class="ml-card-soft bg-slate-50 rounded-xl border border-slate-200 p-4 space-y-3">
          <div>
            <h4 class="text-xs font-extrabold uppercase tracking-wide text-slate-900">Parametros de Cotizacion</h4>
            <p class="text-[11px] text-slate-500 mt-0.5">Evalua elasticidad de linea, escala por lote y perfil real del cliente antes de enviar precio.</p>
          </div>

          <div class="relative">
            <label class="block text-[11px] font-bold text-slate-700 mb-1">1. Codigo o Descripcion del Repuesto (SKU)</label>
            <input id="sim-inp-sku" type="text" autocomplete="off" value="DZ9X259190121" oninput="buscarAutocompleteSKU(this.value)" placeholder="Ej: DZ9X259190121 o RLTB75W80..." class="w-full border border-slate-300 rounded-lg px-3 py-2 text-xs font-mono font-bold bg-white text-slate-900" />
            <div id="sim-dd-sku" class="hidden absolute left-0 right-0 mt-1 bg-white border border-slate-200 rounded-lg shadow-lg max-h-52 overflow-y-auto z-30 text-xs"></div>
          </div>

          <div class="relative">
            <label class="block text-[11px] font-bold text-slate-700 mb-1">2. Cliente (RUC o Razon Social - Opcional)</label>
            <input id="sim-inp-cli" type="text" autocomplete="off" oninput="buscarAutocompleteCliente(this.value)" placeholder="Buscar flota o cliente (vacio = Mostrador)..." class="w-full border border-slate-300 rounded-lg px-3 py-2 text-xs bg-white text-slate-900" />
            <input id="sim-hid-ruc" type="hidden" value="" />
            <input id="sim-hid-clinom" type="hidden" value="" />
            <div id="sim-dd-cli" class="hidden absolute left-0 right-0 mt-1 bg-white border border-slate-200 rounded-lg shadow-lg max-h-52 overflow-y-auto z-30 text-xs"></div>
          </div>

          <div id="ml-sim-inputs-2col">
            <div>
              <label class="block text-[11px] font-bold text-slate-700 mb-1">3. Cantidad (Und)</label>
              <input id="sim-inp-qty" type="number" min="1" step="1" value="20" onchange="ejecutarSimulacionML()" class="w-full border border-slate-300 rounded-lg px-3 py-2 text-xs font-bold bg-white text-slate-900 tabular-nums" />
            </div>
            <div>
              <label class="block text-[11px] font-bold text-slate-700 mb-1">4. Precio Propuesto USD</label>
              <input id="sim-inp-precio" type="number" min="0" step="0.01" value="57.47" onchange="ejecutarSimulacionML()" placeholder="Opcional..." class="w-full border border-slate-300 rounded-lg px-3 py-2 text-xs font-bold bg-white text-slate-900 tabular-nums" />
            </div>
          </div>

          <div class="pt-1 flex items-center gap-2">
            <button type="button" onclick="ejecutarSimulacionML()" class="flex-1 px-3 py-2 rounded-lg text-xs font-extrabold bg-brand-teal text-white hover:opacity-90 transition">
              Calcular Curva y Optimo ML
            </button>
            <button type="button" onclick="limpiarClienteSimulador()" class="px-3 py-2 rounded-lg text-xs font-semibold bg-white border border-slate-300 text-slate-600 hover:bg-slate-100">
              Limpiar Cli
            </button>
          </div>

          <!-- Semaforo de decision -->
          <div id="sim-box-decision" class="rounded-lg border p-3 text-xs bg-white border-slate-200">
            <p class="font-bold text-slate-700">Listo para simular</p>
            <p class="text-[11px] text-slate-500 mt-0.5">Presiona "Calcular Curva y Optimo ML" para evaluar el lote.</p>
          </div>
        </div>

        <!-- Columna Derecha (100% fluido): 4 KPIs horizontales + Grafico ancho completo -->
        <div class="space-y-3 min-w-0">
          <div id="ml-sim-kpis">
            <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
              <p class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Lista Ref / Costo Kardex</p>
              <p id="sim-res-lista" class="text-lg font-extrabold text-slate-900 mt-1 tabular-nums">-- / --</p>
              <p id="sim-res-sku-desc" class="text-[11px] text-slate-500 truncate mt-1">--</p>
            </div>
            <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
              <p class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Piso ML para este Lote</p>
              <p id="sim-res-piso" class="text-lg font-extrabold text-amber-700 mt-1 tabular-nums">--</p>
              <p id="sim-res-tramo" class="text-[11px] text-slate-500 truncate mt-1">--</p>
            </div>
            <div class="bg-emerald-50 rounded-xl border border-emerald-200 p-3.5 shadow-sm">
              <p class="text-[10px] font-bold uppercase tracking-wider text-emerald-800">Precio Optimo ML (Max Util)</p>
              <p id="sim-res-opt" class="text-xl font-extrabold text-emerald-700 mt-1 tabular-nums">--</p>
              <p id="sim-res-opt-sub" class="text-[11px] text-emerald-800 mt-1 tabular-nums">Win: --% &middot; Util esp: --</p>
            </div>
            <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
              <p class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Tu Precio Propuesto</p>
              <p id="sim-res-prop" class="text-xl font-extrabold text-rose-700 mt-1 tabular-nums">--</p>
              <p id="sim-res-prop-sub" class="text-[11px] text-slate-500 mt-1 tabular-nums">Brecha lote: --</p>
            </div>
          </div>

          <div class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
            <div class="flex flex-wrap items-center justify-between gap-2 mb-2">
              <div>
                <h4 class="text-xs font-extrabold uppercase tracking-wide text-slate-900">Curva de Utilidad Bruta Esperada USD vs Probabilidad de Cierre (%)</h4>
                <p id="sim-res-escenarios" class="text-[11px] text-slate-500 mt-0.5 tabular-nums">--</p>
              </div>
              <span id="sim-res-cli-badge" class="px-2.5 py-1 rounded-full bg-slate-100 text-[11px] font-bold text-slate-700">--</span>
            </div>
            <div id="ml-sim-chart-box">
              <canvas id="chart-ml-simulador"></canvas>
            </div>
          </div>
        </div>
      </div>
    </div>

'''

    html = html.replace("<!-- VISTA PRICING ML & PILOTO A/B EN TIEMPO REAL v2 -->", css_scopado, 1)
    idx1 = html.find(inicio_panel2)
    idx2 = html.find(inicio_panel3)
    if idx1 == -1 or idx2 == -1:
        raise RuntimeError("No se encontraron los marcadores del Panel 2 en _ml_pricing.html")

    html = html[:idx1] + nuevo_panel2 + html[idx2:]
    with open(view_path, "w", encoding="utf-8") as fh:
        fh.write(html)
    print("[OK] _ml_pricing.html actualizado con CSS Grid nativo de ancho completo.")


def actualizar_js_simulador():
    js_path = os.path.join("app_embudo", "static", "js", "ml_pricing.js")
    with open(js_path, "r", encoding="utf-8") as fh:
        js = fh.read()

    # 1) Funciones limpias por indice para evitar fallos de comillas y cargar siempre el cliente real
    old_fn = '''function cargarCasoEnSimulador(sku, ruc, nombreCli, cant, precioCot) {
  document.getElementById('sim-inp-sku').value = sku || '';
  document.getElementById('sim-hid-ruc').value = ruc || '';
  document.getElementById('sim-inp-cli').value = nombreCli ? `${nombreCli} (${ruc})` : '';
  document.getElementById('sim-inp-qty').value = Math.max(1, Number(cant || 1));
  document.getElementById('sim-inp-precio').value = Number(precioCot || 0).toFixed(2);
  cambiarSubtabML('simulador');
  ejecutarSimulacionML();
}

function limpiarClienteSimulador() {
  document.getElementById('sim-hid-ruc').value = '';
  document.getElementById('sim-inp-cli').value = '';
  ejecutarSimulacionML();
}'''

    new_fn = '''function cargarCasoEnSimulador(sku, ruc, nombreCli, cant, precioCot) {
  const rucClean = String(ruc || '').replace(/\\.0$/, '').trim();
  const nomClean = String(nombreCli || '').trim();
  document.getElementById('sim-inp-sku').value = sku || '';
  document.getElementById('sim-hid-ruc').value = rucClean;
  const elNom = document.getElementById('sim-hid-clinom');
  if (elNom) elNom.value = nomClean;
  document.getElementById('sim-inp-cli').value = nomClean ? (rucClean ? `${nomClean} (${rucClean})` : nomClean) : '';
  document.getElementById('sim-inp-qty').value = Math.max(1, Number(cant || 1));
  document.getElementById('sim-inp-precio').value = Number(precioCot || 0).toFixed(2);
  cambiarSubtabML('simulador');
  setTimeout(() => ejecutarSimulacionML(), 40);
}

function simularFilaFuga(idx) {
  if (!_mlDataCache || !_mlDataCache.alertas_fuga || !_mlDataCache.alertas_fuga[idx]) return;
  const f = _mlDataCache.alertas_fuga[idx];
  cargarCasoEnSimulador(f.Codigo_Repuesto, f.Cliente_RUC, f.Cliente, f.Cantidad, f.Precio_Cotizado);
}

function limpiarClienteSimulador() {
  document.getElementById('sim-hid-ruc').value = '';
  const elNom = document.getElementById('sim-hid-clinom');
  if (elNom) elNom.value = '';
  document.getElementById('sim-inp-cli').value = '';
  ejecutarSimulacionML();
}'''

    if old_fn in js:
        js = js.replace(old_fn, new_fn, 1)

    # 2) Usar indice en el map de alertas_fuga para el boton Simular
    js = js.replace("tbFugas.innerHTML = fugas.map(f => {", "tbFugas.innerHTML = fugas.map((f, idx) => {", 1)
    old_btn = '''onclick="cargarCasoEnSimulador('${escHtml(f.Codigo_Repuesto)}', '${escHtml(f.Cliente_RUC || '')}', '${safeCli}', ${Number(f.Cantidad || 1)}, ${Number(f.Precio_Cotizado || 0)})"'''
    new_btn = '''onclick="simularFilaFuga(${idx})"'''
    if old_btn in js:
        js = js.replace(old_btn, new_btn, 1)

    # 3) Mejorar seleccionarClienteSimulador y ejecutarSimulacionML con marcadores destacados en la curva Chart.js
    old_sel_cli = '''function seleccionarClienteSimulador(ruc, nombre) {
  document.getElementById('sim-hid-ruc').value = ruc;
  document.getElementById('sim-inp-cli').value = `${nombre} (${ruc})`;
  document.getElementById('sim-dd-cli').classList.add('hidden');
  ejecutarSimulacionML();
}'''

    new_sel_cli = '''function seleccionarClienteSimulador(ruc, nombre) {
  const rucClean = String(ruc || '').replace(/\\.0$/, '').trim();
  document.getElementById('sim-hid-ruc').value = rucClean;
  const elNom = document.getElementById('sim-hid-clinom');
  if (elNom) elNom.value = nombre || '';
  document.getElementById('sim-inp-cli').value = `${nombre} (${rucClean})`;
  document.getElementById('sim-dd-cli').classList.add('hidden');
  ejecutarSimulacionML();
}'''

    if old_sel_cli in js:
        js = js.replace(old_sel_cli, new_sel_cli, 1)

    old_exec_start = '''  const ruc = (document.getElementById('sim-hid-ruc')?.value || '').trim();
  const qty = Math.max(1, Number(document.getElementById('sim-inp-qty')?.value || 1));
  const pPropRaw = Number(document.getElementById('sim-inp-precio')?.value || 0);

  try {
    const res = await fetch('/api/ml-pricing/simular', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        codigo_repuesto: cod,
        cantidad: qty,
        cliente_ruc: ruc,
        precio_propuesto_usd: pPropRaw > 0 ? pPropRaw : null
      })
    });'''

    new_exec_start = '''  const ruc = (document.getElementById('sim-hid-ruc')?.value || '').trim();
  const cliNom = (document.getElementById('sim-hid-clinom')?.value || '').trim();
  const qty = Math.max(1, Number(document.getElementById('sim-inp-qty')?.value || 1));
  const pPropRaw = Number(document.getElementById('sim-inp-precio')?.value || 0);

  try {
    const res = await fetch('/api/ml-pricing/simular', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        codigo_repuesto: cod,
        cantidad: qty,
        cliente_ruc: ruc,
        cliente_nombre: cliNom,
        precio_propuesto_usd: pPropRaw > 0 ? pPropRaw : null
      })
    });'''

    if old_exec_start in js:
        js = js.replace(old_exec_start, new_exec_start, 1)

    old_chart_block = '''    // Graficar curva en Chart.js
    const labels = d.curva.map(p => '$' + p.precio_unit.toFixed(2));
    const dataUtil = d.curva.map(p => p.utilidad_esperada_usd);
    const dataProb = d.curva.map(p => p.prob_cierre_pct);'''

    new_chart_block = '''    const elEsc = document.getElementById('sim-res-escenarios');
    if (elEsc) {
      elEsc.textContent = `Si cierra a Optimo ML (${fmtUSD(opt.precio_unit)}): Utilidad Neta = ${fmtUSD(opt.utilidad_si_cierra_usd)} | Si cierra a Propuesto (${fmtUSD(ev.precio_unit)}): Utilidad Neta = ${fmtUSD(ev.utilidad_si_cierra_usd)}`;
    }
    const elPropTxt = document.getElementById('sim-res-prop');
    if (elPropTxt) {
      elPropTxt.className = 'text-xl font-extrabold mt-1 tabular-nums ' + (ev.diferencia_vs_piso_tramo_usd < 0 ? 'text-rose-700' : 'text-emerald-700');
    }

    // Graficar curva en Chart.js destacando el Punto Optimo ML y el Precio Propuesto
    const labels = d.curva.map(p => '$' + p.precio_unit.toFixed(2));
    const dataUtil = d.curva.map(p => p.utilidad_esperada_usd);
    const dataProb = d.curva.map(p => p.prob_cierre_pct);

    let idxOpt = 0, minDiffOpt = Infinity;
    let idxProp = 0, minDiffProp = Infinity;
    d.curva.forEach((p, i) => {
      const do1 = Math.abs(p.precio_unit - opt.precio_unit);
      if (do1 < minDiffOpt) { minDiffOpt = do1; idxOpt = i; }
      const dp1 = Math.abs(p.precio_unit - ev.precio_unit);
      if (dp1 < minDiffProp) { minDiffProp = dp1; idxProp = i; }
    });
    const pointRadii = d.curva.map((_, i) => (i === idxOpt || i === idxProp) ? 6 : 2);
    const pointColors = d.curva.map((_, i) => i === idxOpt ? '#059669' : (i === idxProp ? '#E11D48' : '#0F766E'));'''

    if old_chart_block in js:
        js = js.replace(old_chart_block, new_chart_block, 1)
        js = js.replace(
            "borderWidth: 2.5,\n            yAxisID: 'y'",
            "borderWidth: 2.5,\n            pointRadius: pointRadii,\n            pointBackgroundColor: pointColors,\n            yAxisID: 'y'",
            1,
        )

    with open(js_path, "w", encoding="utf-8") as fh:
        fh.write(js)
    print("[OK] ml_pricing.js actualizado con paso limpio de cliente y puntos destacados en la curva.")

    p_scr = os.path.join("app_embudo", "templates", "partials", "_scripts.html")
    with open(p_scr, "r", encoding="utf-8") as fh:
        s_txt = fh.read()
    with open(p_scr, "w", encoding="utf-8") as fh:
        fh.write(s_txt.replace("ml_pricing.js?v=65", "ml_pricing.js?v=66"))


if __name__ == "__main__":
    parchar_router_ruc_cliente()
    actualizar_html_simulador()
    actualizar_js_simulador()
    print("\n=== FIX VISUAL DE CALCULADORA COMPLETADO ===")
