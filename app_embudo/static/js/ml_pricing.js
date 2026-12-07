let _mlDataCache = null;
let _mlSubtabActiva = 'fugas';
let _mlAbortCtrl = null;
let _mlChartSim = null;
let _simSkuTimer = null;
let _simCliTimer = null;

function cambiarSubtabML(tab) {
  _mlSubtabActiva = tab;
  const tabs = ['fugas', 'simulador', 'listas', 'skus', 'lineas', 'stock'];
  const clsOn = 'px-3 py-1.5 rounded-lg text-xs font-bold bg-brand-dark text-white';
  const clsOff = 'px-3 py-1.5 rounded-lg text-xs font-bold bg-white text-slate-700 border border-slate-200 hover:bg-slate-100';

  tabs.forEach(t => {
    const btn = document.getElementById('ml-subtab-' + t);
    const pane = document.getElementById('ml-pane-' + t);
    if (btn) btn.className = (t === tab) ? clsOn : clsOff;
    if (pane) pane.classList.toggle('hidden', t !== tab);
  });

  const boxFiltros = document.getElementById('ml-filtros-skus');
  if (boxFiltros) boxFiltros.classList.toggle('hidden', tab !== 'skus');

  if (tab === 'simulador' && !_mlChartSim) {
    ejecutarSimulacionML();
  }
}

function _badgeEstadoML(est) {
  if (est === 'OPTIMIZABLE') {
    return '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800">OPTIMIZABLE</span>';
  }
  if (est === 'CONGELAR_ENDOG') {
    return '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-800">CONGELAR (ENDOGENEIDAD)</span>';
  }
  return '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-slate-200 text-slate-700">CONGELAR (NO SIGNIF.)</span>';
}

async function cargarMLPricingRealtime() {
  if (_mlAbortCtrl) _mlAbortCtrl.abort();
  _mlAbortCtrl = new AbortController();

  const qs = new URLSearchParams();
  const elPer = document.getElementById('f-periodo');
  const elUbi = document.getElementById('f-ubi');
  const elZona = document.getElementById('f-zona');
  const elAse = document.getElementById('f-asesor');

  if (elPer && elPer.value) qs.set('periodo', elPer.value);
  if (elUbi && elUbi.value) qs.set('ubi', elUbi.value);
  if (elZona && elZona.value) qs.set('zona', elZona.value);
  if (elAse && elAse.value) qs.set('asesor', elAse.value);
  if (typeof fechaFiltro !== 'undefined' && fechaFiltro) qs.set('dia', fechaFiltro);
  qs.set('reglas', (typeof aplicarReglas !== 'undefined' && !aplicarReglas) ? '0' : '1');

  try {
    const res = await fetch('/api/ml-pricing/realtime?' + qs.toString(), { signal: _mlAbortCtrl.signal });
    if (!res.ok) return;
    const data = await res.json();
    if (!data.ok) return;
    _mlDataCache = data;
    renderVistaMLPricing(data);
  } catch (err) {
    if (err && err.name === 'AbortError') return;
    console.error('Error cargando ML Pricing v2:', err);
  }
}

function cargarCasoEnSimulador(sku, ruc, nombreCli, cant, precioCot) {
  const rucClean = String(ruc || '').replace(/\.0$/, '').trim();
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
}

function renderVistaMLPricing(d) {
  const m = d.modelo || {};
  const ab = d.resumen_ab || {};
  const tr = ab.TRATAMIENTO || {};
  const ct = ab.CONTROL || {};

  const elPer = document.getElementById('ml-lbl-periodo');
  if (elPer) elPer.textContent = d.periodo_activo || '--';
  const elMs = document.getElementById('ml-badge-ms');
  if (elMs) elMs.textContent = (d.query_ms ?? '--') + ' ms';

  document.getElementById('ml-kpi-auc').textContent = Number(m.auc_test || 0.7433).toFixed(4);
  document.getElementById('ml-kpi-beta').textContent = `Brier: ${Number(m.brier_test || 0.2031).toFixed(4)} · Beta: ${Number(m.beta_global || -1.024).toFixed(2)} (z=${Number(m.z_global || -8.02).toFixed(2)})`;
  document.getElementById('ml-kpi-upside').textContent = '+' + fmtUSD0(m.upside_2m_usd || 41964);

  const wTr = tr.cots_live > 0 ? tr.winrate_live_pct.toFixed(1) + '%' : 'S/M';
  const wCt = ct.cots_live > 0 ? ct.winrate_live_pct.toFixed(1) + '%' : 'S/M';
  document.getElementById('ml-kpi-ab-win').textContent = `${wTr} vs ${wCt}`;
  document.getElementById('ml-kpi-ab-cots').textContent = `Lineas mes: ${fmtInt(tr.cots_live || 0)} Trat / ${fmtInt(ct.cots_live || 0)} Ctrl`;

  const adh = tr.cots_live > 0 ? tr.adherencia_live_pct.toFixed(1) + '%' : 'Sin cots';
  document.getElementById('ml-kpi-adherencia').textContent = adh;
  document.getElementById('ml-kpi-mg-trat').textContent = `Margen real capturado: ${fmtUSD0(tr.mg_live_usd || 0)}`;

  const fugas = d.alertas_fuga || [];
  const listasAlt = d.auditoria_listas || [];
  document.getElementById('ml-kpi-fuga').textContent = fmtUSD(tr.fuga_usd || 0);
  document.getElementById('ml-kpi-fuga-cnt').textContent = `${fmtInt(fugas.length)} alertas · ${fmtInt(listasAlt.length)} SKUs lista rebajada`;
  document.getElementById('ml-cnt-fugas').textContent = fmtInt(fugas.length);
  document.getElementById('ml-cnt-listas').textContent = fmtInt(listasAlt.length);

  // Tabla comparativa A/B
  const tbResumen = document.getElementById('ml-tbody-ab-resumen');
  tbResumen.innerHTML = [
    { g: 'TRATAMIENTO', pol: 'Piso dinamico por lote (1-3 / 4-9 / 10+)', r: tr, badge: 'bg-emerald-100 text-emerald-800' },
    { g: 'CONTROL', pol: 'Mantener politica actual (Testigo)', r: ct, badge: 'bg-slate-200 text-slate-800' }
  ].map(x => `
    <tr class="hover:bg-slate-50">
      <td class="px-3 py-2.5"><span class="px-2 py-0.5 rounded text-[11px] font-bold ${x.badge}">${x.g}</span></td>
      <td class="px-3 py-2.5 text-slate-600">${escHtml(x.pol)}</td>
      <td class="px-3 py-2.5 text-right font-semibold">${fmtInt(x.r.skus || 0)}</td>
      <td class="px-3 py-2.5 text-right">${fmtInt(x.r.skus_activos || 0)}</td>
      <td class="px-3 py-2.5 text-right font-bold text-slate-900">${fmtInt(x.r.cots_live || 0)}</td>
      <td class="px-3 py-2.5 text-right text-emerald-700 font-semibold">${fmtInt(x.r.wins_live || 0)}</td>
      <td class="px-3 py-2.5 text-right font-bold">${x.r.cots_live > 0 ? x.r.winrate_live_pct.toFixed(1) + '%' : '--'}</td>
      <td class="px-3 py-2.5 text-right font-semibold ${x.g === 'TRATAMIENTO' && x.r.adherencia_live_pct < 70 ? 'text-amber-700' : 'text-emerald-700'}">
        ${x.r.cots_live > 0 ? x.r.adherencia_live_pct.toFixed(1) + '%' : '--'}
      </td>
      <td class="px-3 py-2.5 text-right font-bold ${(x.r.listas_alt_cnt || 0) > 0 ? 'text-amber-700' : 'text-slate-400'}">${fmtInt(x.r.listas_alt_cnt || 0)}</td>
      <td class="px-3 py-2.5 text-right font-extrabold text-emerald-700">${fmtUSD(x.r.mg_live_usd || 0)}</td>
    </tr>
  `).join('');

  // Panel 1: Fugas ajustadas por tramo de lote
  const tbFugas = document.getElementById('ml-tbody-fugas');
  if (!fugas.length) {
    tbFugas.innerHTML = '<tr><td colspan="12" class="px-3 py-8 text-center text-slate-400">Sin fugas ni listas alteradas detectadas en este corte.</td></tr>';
  } else {
    tbFugas.innerHTML = fugas.map((f, idx) => {
      const tagTramo = f.Cantidad >= 10
        ? '<span class="px-1.5 py-0.5 rounded bg-indigo-100 text-indigo-800 text-[9px] font-bold">10+u</span>'
        : (f.Cantidad >= 4 ? '<span class="px-1.5 py-0.5 rounded bg-sky-100 text-sky-800 text-[9px] font-bold">4-9u</span>' : '<span class="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 text-[9px] font-semibold">1-3u</span>');
      const tagLista = f.Lista_Alterada
        ? `<div class="text-[10px] text-amber-700 font-bold">ERP: ${fmtUSD(f.Precio_Lista_ERP)} <span class="px-1 rounded bg-amber-100 text-amber-800 text-[9px]">LISTA REBAJADA</span></div>`
        : `<div class="text-[10px] text-slate-400">ERP: ${fmtUSD(f.Precio_Lista_ERP)}</div>`;
      const fugaVal = Number(f.Fuga_Dinamica_USD || 0);
      const safeCli = String(f.Cliente || '').replace(/'/g, "\'");
      return `
        <tr class="hover:bg-rose-50/40">
          <td class="px-2 py-2 font-mono font-bold text-brand-teal cursor-pointer hover:underline" onclick="abrirCotizacionComoDocumento(${Number(f.Nro_Cotizacion)})">
            #${escHtml(f.NumeroDocumento_Cot || f.Nro_Cotizacion)}
          </td>
          <td class="px-2 py-2 text-slate-500 whitespace-nowrap text-[11px]">${escHtml(f.Fecha_Hora || '')}</td>
          <td class="px-2 py-2 font-medium text-slate-800 truncate max-w-[135px]">${escHtml(f.Asesor || '')}</td>
          <td class="px-2 py-2 text-slate-600 truncate max-w-[170px]" title="${escHtml(f.Cliente)}">${escHtml(f.Cliente || '')}</td>
          <td class="px-2 py-2 font-mono font-semibold text-slate-900">${escHtml(f.Codigo_Repuesto)}</td>
          <td class="px-2 py-2 text-right whitespace-nowrap"><span class="font-bold">${Number(f.Cantidad || 0)}</span> ${tagTramo}</td>
          <td class="px-2 py-2 text-right whitespace-nowrap">
            <div class="font-semibold text-slate-700">Ref: ${fmtUSD(f.Precio_Lista_Ref)}</div>
            ${tagLista}
          </td>
          <td class="px-2 py-2 text-right whitespace-nowrap">
            <div class="font-extrabold text-emerald-700">${fmtUSD(f.Piso_Dinamico_ML)}</div>
            ${f.Cantidad >= 4 ? `<div class="text-[10px] text-slate-400">1-3u: ${fmtUSD(f.Piso_Unitario)}</div>` : ''}
          </td>
          <td class="px-2 py-2 text-right font-bold text-rose-700">${fmtUSD(f.Precio_Cotizado)}</td>
          <td class="px-2 py-2 text-right font-extrabold ${fugaVal > 0 ? 'text-rose-700' : 'text-amber-700'}">
            ${fugaVal > 0 ? '-' + fmtUSD(fugaVal) : 'Solo Lista'}
          </td>
          <td class="px-2 py-2">${typeof badgeEstatus === 'function' ? badgeEstatus(f.Estatus) : escHtml(f.Estatus)}</td>
          <td class="px-2 py-2 text-center">
            <button type="button" onclick="simularFilaFuga(${idx})" class="px-2 py-1 rounded bg-slate-900 text-white text-[10px] font-bold hover:bg-brand-teal transition">
              Simular
            </button>
          </td>
        </tr>
      `;
    }).join('');
  }

  // Panel 3: Auditoria de Listas Rebajadas en ERP
  const tbListas = document.getElementById('ml-tbody-listas');
  if (!listasAlt.length) {
    tbListas.innerHTML = '<tr><td colspan="11" class="px-3 py-8 text-center text-slate-400">No se detectaron precios de lista rebajados (>8%) en el periodo seleccionado.</td></tr>';
  } else {
    tbListas.innerHTML = listasAlt.map(r => `
      <tr class="hover:bg-amber-50/40">
        <td class="px-3 py-2 font-mono font-bold text-slate-900">${escHtml(r.Codigo_Repuesto)}</td>
        <td class="px-3 py-2 text-slate-600 truncate max-w-[220px]" title="${escHtml(r.Descripcion_Repuesto)}">${escHtml(r.Descripcion_Repuesto)}</td>
        <td class="px-3 py-2 text-slate-500">${escHtml(r.Linea_Producto)}</td>
        <td class="px-3 py-2"><span class="px-2 py-0.5 rounded text-[10px] font-bold ${r.Grupo_AB === 'TRATAMIENTO' ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 text-slate-600'}">${escHtml(r.Grupo_AB)}</span></td>
        <td class="px-3 py-2 text-right font-bold">${fmtInt(r.Lineas_Afectadas)}</td>
        <td class="px-3 py-2 text-right font-semibold text-slate-800">${fmtUSD(r.Lista_Historica_USD)}</td>
        <td class="px-3 py-2 text-right font-bold text-amber-700">${fmtUSD(r.Lista_Min_Detectada_ERP)}</td>
        <td class="px-3 py-2 text-right font-extrabold text-rose-700">-${Number(r.Erosion_Lista_Pct).toFixed(1)}%</td>
        <td class="px-3 py-2 text-right font-semibold">${fmtUSD(r.Precio_Cot_Prom_USD)}</td>
        <td class="px-3 py-2 text-right text-slate-500">${fmtUSD(r.Costo_Kardex_USD)}</td>
        <td class="px-3 py-2 text-center">
          <button type="button" onclick="cargarCasoEnSimulador('${escHtml(r.Codigo_Repuesto)}', '', '', 1, ${Number(r.Precio_Cot_Prom_USD || 0)})" class="px-2 py-1 rounded bg-slate-900 text-white text-[10px] font-bold hover:bg-brand-teal transition">
            Simular
          </button>
        </td>
      </tr>
    `).join('');
  }

  renderTablaSKUsML();

  // Panel 5: Lineas
  const tbLin = document.getElementById('ml-tbody-lineas');
  tbLin.innerHTML = (d.elasticidad_lineas || []).map(l => `
    <tr class="hover:bg-slate-50">
      <td class="px-3 py-2 font-bold text-slate-900">${escHtml(l.Linea_Producto)}</td>
      <td class="px-3 py-2 text-right text-slate-600">${fmtInt(l.N_OOT)}</td>
      <td class="px-3 py-2 text-right">${Number(l.Win_Pct).toFixed(1)}%</td>
      <td class="px-3 py-2 text-right">${Number(l.Mg_Pct).toFixed(1)}%</td>
      <td class="px-3 py-2 text-right font-mono ${l.Beta_LogP < 0 ? 'text-slate-900' : 'text-amber-700'}">${Number(l.Beta_LogP).toFixed(2)}</td>
      <td class="px-3 py-2 text-right text-slate-400">${Number(l.SE).toFixed(2)}</td>
      <td class="px-3 py-2 text-right font-semibold ${l.z_stat <= -1.64 ? 'text-emerald-700' : 'text-slate-400'}">${Number(l.z_stat).toFixed(2)}</td>
      <td class="px-3 py-2 text-right font-bold">${Number(l.Elasticidad).toFixed(2)}</td>
      <td class="px-3 py-2 text-right">${Number(l.Indice_Lerner).toFixed(2)}</td>
      <td class="px-3 py-2">${_badgeEstadoML(l.Estado_Opt)}</td>
      <td class="px-3 py-2 text-right font-semibold">${l.DeltaP_Sugerido_Pct > 0 ? '+' + Number(l.DeltaP_Sugerido_Pct).toFixed(2) + '%' : '0.00%'}</td>
      <td class="px-3 py-2 text-right font-extrabold ${l.Upside_Test_2m_USD > 0 ? 'text-emerald-700' : 'text-slate-400'}">${l.Upside_Test_2m_USD > 0 ? '+' + fmtUSD0(l.Upside_Test_2m_USD) : '$0'}</td>
    </tr>
  `).join('');
}

function renderTablaSKUsML() {
  if (!_mlDataCache) return;
  const filtroGrp = (document.getElementById('ml-sel-grupo')?.value || '').trim();
  const q = (document.getElementById('ml-inp-buscar')?.value || '').trim().toLowerCase();

  const rows = (_mlDataCache.skus_piloto || []).filter(r => {
    if (filtroGrp && r.Grupo_AB !== filtroGrp) return false;
    if (q) {
      const txt = `${r.Codigo_Repuesto} ${r.Descripcion_Repuesto} ${r.Linea_Producto}`.toLowerCase();
      if (!txt.includes(q)) return false;
    }
    return true;
  });

  const tb = document.getElementById('ml-tbody-skus');
  tb.innerHTML = rows.map(r => {
    const esTrat = r.Grupo_AB === 'TRATAMIENTO';
    const clsGrp = esTrat ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-200 text-slate-700';
    return `
      <tr class="hover:bg-slate-50 cursor-pointer" onclick="cargarCasoEnSimulador('${escHtml(r.Codigo_Repuesto)}', '', '', 1, ${Number(r.Precio_Cot_Actual || 0)})" title="Clic para abrir en el Simulador Pre-Envio">
        <td class="px-2 py-2"><span class="px-2 py-0.5 rounded text-[10px] font-bold ${clsGrp}">${escHtml(r.Grupo_AB)}</span></td>
        <td class="px-2 py-2 font-mono font-bold text-slate-900">${escHtml(r.Codigo_Repuesto)}</td>
        <td class="px-2 py-2 text-slate-600 truncate max-w-[195px]">${escHtml(r.Descripcion_Repuesto)}</td>
        <td class="px-2 py-2 text-slate-500 truncate max-w-[130px]">${escHtml(r.Linea_Producto)}</td>
        <td class="px-2 py-2 text-right font-medium">${fmtUSD(r.Precio_Lista_Ref || r.Precio_Lista)}</td>
        <td class="px-2 py-2 text-right text-slate-500">${fmtUSD(r.Costo_Kardex_Ref)}</td>
        <td class="px-2 py-2 text-right font-bold text-emerald-700 bg-emerald-50/40">${fmtUSD(r.Piso_ML_1_3)}</td>
        <td class="px-2 py-2 text-right font-bold text-sky-700 bg-sky-50/40">${fmtUSD(r.Piso_ML_4_9)}</td>
        <td class="px-2 py-2 text-right font-bold text-indigo-700 bg-indigo-50/40">${fmtUSD(r.Piso_ML_10_Mas)}</td>
        <td class="px-2 py-2 text-right font-bold ${r.cots_live > 0 ? 'text-slate-900' : 'text-slate-300'}">${fmtInt(r.cots_live)}</td>
        <td class="px-2 py-2 text-right">${r.p_cot_live !== null ? fmtUSD(r.p_cot_live) : '--'}</td>
        <td class="px-2 py-2 text-right">${r.win_live_pct !== null ? r.win_live_pct.toFixed(1) + '%' : '--'}</td>
        <td class="px-2 py-2 text-right font-semibold ${r.adherencia_piso_pct !== null && r.adherencia_piso_pct < 70 ? 'text-rose-700' : 'text-emerald-700'}">
          ${r.adherencia_piso_pct !== null ? r.adherencia_piso_pct.toFixed(0) + '%' : '--'}
        </td>
        <td class="px-2 py-2 text-right font-bold">${r.cots_live > 0 ? fmtUSD(r.mg_live_usd) : '$0.00'}</td>
      </tr>
    `;
  }).join('');
}

// === AUTOCOMPLETADO Y LOGICA DEL SIMULADOR PRE-ENVIO ===
function buscarAutocompleteSKU(val) {
  clearTimeout(_simSkuTimer);
  const dd = document.getElementById('sim-dd-sku');
  if (!val || val.trim().length < 2) { dd.classList.add('hidden'); return; }
  _simSkuTimer = setTimeout(async () => {
    try {
      const res = await fetch('/api/ml-pricing/buscar-sku?q=' + encodeURIComponent(val.trim()));
      const d = await res.json();
      if (!d.ok || !d.items.length) { dd.classList.add('hidden'); return; }
      dd.innerHTML = d.items.map(it => `
        <div onclick="seleccionarSKUSimulador('${escHtml(it.Codigo_Repuesto)}', ${Number(it.Piso_ML_1_3)})" class="px-3 py-2 hover:bg-slate-100 cursor-pointer border-b border-slate-100 last:border-0">
          <div class="flex justify-between font-bold text-slate-900">
            <span class="font-mono">${escHtml(it.Codigo_Repuesto)}</span>
            <span class="text-emerald-700">Lista: ${fmtUSD(it.Precio_Lista_Ref)}</span>
          </div>
          <div class="text-[11px] text-slate-500 truncate">${escHtml(it.Descripcion_Repuesto)} · ${escHtml(it.Linea_Producto)}</div>
        </div>
      `).join('');
      dd.classList.remove('hidden');
    } catch (e) {}
  }, 180);
}

function seleccionarSKUSimulador(cod, pisoRef) {
  document.getElementById('sim-inp-sku').value = cod;
  document.getElementById('sim-dd-sku').classList.add('hidden');
  if (pisoRef > 0) document.getElementById('sim-inp-precio').value = Number(pisoRef).toFixed(2);
  ejecutarSimulacionML();
}

function buscarAutocompleteCliente(val) {
  clearTimeout(_simCliTimer);
  const dd = document.getElementById('sim-dd-cli');
  if (!val || val.trim().length < 2) {
    document.getElementById('sim-hid-ruc').value = '';
    dd.classList.add('hidden');
    return;
  }
  _simCliTimer = setTimeout(async () => {
    try {
      const res = await fetch('/api/ml-pricing/buscar-cliente?q=' + encodeURIComponent(val.trim()));
      const d = await res.json();
      if (!d.ok || !d.items.length) { dd.classList.add('hidden'); return; }
      dd.innerHTML = d.items.map(c => {
        const safeName = String(c.Cliente_Nombre || '').replace(/'/g, "\'");
        return `
          <div onclick="seleccionarClienteSimulador('${escHtml(c.Cliente_RUC)}', '${safeName}')" class="px-3 py-2 hover:bg-slate-100 cursor-pointer border-b border-slate-100 last:border-0">
            <div class="flex justify-between font-bold text-slate-900">
              <span class="truncate max-w-[210px]">${escHtml(c.Cliente_Nombre)}</span>
              <span class="text-[10px] px-1.5 py-0.5 rounded bg-sky-100 text-sky-800">${escHtml(c.Segmento_ML)}</span>
            </div>
            <div class="text-[11px] text-slate-500">RUC: ${escHtml(c.Cliente_RUC)} · WinRate: ${Number(c.WinRate_Cli_Pct).toFixed(1)}% · Compras 2026: ${fmtUSD0(c.Monto_Ganado_2026_USD)}</div>
          </div>
        `;
      }).join('');
      dd.classList.remove('hidden');
    } catch (e) {}
  }, 180);
}

function seleccionarClienteSimulador(ruc, nombre) {
  const rucClean = String(ruc || '').replace(/\.0$/, '').trim();
  document.getElementById('sim-hid-ruc').value = rucClean;
  const elNom = document.getElementById('sim-hid-clinom');
  if (elNom) elNom.value = nombre || '';
  document.getElementById('sim-inp-cli').value = `${nombre} (${rucClean})`;
  document.getElementById('sim-dd-cli').classList.add('hidden');
  ejecutarSimulacionML();
}

async function ejecutarSimulacionML() {
  const cod = (document.getElementById('sim-inp-sku')?.value || '').trim();
  if (!cod) return;
  const ruc = (document.getElementById('sim-hid-ruc')?.value || '').trim();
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
    });
    const d = await res.json();
    const boxDec = document.getElementById('sim-box-decision');
    if (!d.ok) {
      boxDec.className = 'rounded-lg border p-3 text-xs bg-rose-50 border-rose-200 text-rose-800';
      boxDec.innerHTML = `<p class="font-bold">SKU no disponible</p><p class="mt-0.5">${escHtml(d.error || 'Verifica el codigo')}</p>`;
      return;
    }

    const sku = d.sku;
    const par = d.parametros_lote;
    const opt = d.optimo_ml;
    const ev = d.evaluacion_propuesta;
    const cli = d.cliente;

    document.getElementById('sim-res-lista').textContent = `${fmtUSD(sku.Precio_Lista_Ref)} / ${fmtUSD(sku.Costo_Kardex_Ref)}`;
    document.getElementById('sim-res-sku-desc').textContent = `${sku.Codigo_Repuesto} · ${sku.Descripcion_Repuesto}`;
    document.getElementById('sim-res-piso').textContent = fmtUSD(par.piso_dinamico_lote_usd);
    document.getElementById('sim-res-tramo').textContent = `${par.tramo_aplicado} (Elast: ${par.elasticidad_efectiva})`;

    document.getElementById('sim-res-opt').textContent = fmtUSD(opt.precio_unit);
    document.getElementById('sim-res-opt-sub').textContent = `Win: ${opt.prob_cierre_pct}% · Util esp: ${fmtUSD(opt.utilidad_esperada_usd)} (Si cierra: ${fmtUSD(opt.utilidad_si_cierra_usd)})`;

    document.getElementById('sim-res-prop').textContent = fmtUSD(ev.precio_unit);
    const difPiso = ev.diferencia_vs_piso_tramo_usd;
    document.getElementById('sim-res-prop-sub').textContent = `Mg Kardex: ${ev.margen_kardex_pct}% · vs Piso Lote: ${difPiso >= 0 ? '+' : ''}${fmtUSD(difPiso)}`;

    document.getElementById('sim-res-cli-badge').textContent = `${cli.Cliente_Nombre} [${cli.Segmento_ML} · WinHist: ${cli.WinRate_Cli_Pct}%] · ${d.sim_ms} ms`;

    const sem = d.decision.semaforo;
    if (sem === 'APROBADO_AUTONOMO') {
      boxDec.className = 'rounded-lg border p-3 text-xs bg-emerald-50 border-emerald-300 text-emerald-900';
      boxDec.innerHTML = `<p class="font-extrabold uppercase">APROBADO AUTONOMO</p><p class="mt-0.5">${escHtml(d.decision.mensaje)}</p>`;
    } else if (sem === 'REQUIERE_APROBACION_GERENCIA') {
      boxDec.className = 'rounded-lg border p-3 text-xs bg-amber-50 border-amber-300 text-amber-900';
      boxDec.innerHTML = `<p class="font-extrabold uppercase">REQUIERE APROBACION JEFATURA / GERENCIA</p><p class="mt-0.5">${escHtml(d.decision.mensaje)}</p>`;
    } else {
      boxDec.className = 'rounded-lg border p-3 text-xs bg-rose-50 border-rose-300 text-rose-900';
      boxDec.innerHTML = `<p class="font-extrabold uppercase">RECHAZAR - RIESGO KARDEX</p><p class="mt-0.5">${escHtml(d.decision.mensaje)}</p>`;
    }

    const elEsc = document.getElementById('sim-res-escenarios');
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
    const pointColors = d.curva.map((_, i) => i === idxOpt ? '#059669' : (i === idxProp ? '#E11D48' : '#0F766E'));

    if (_mlChartSim) _mlChartSim.destroy();
    const ctx = document.getElementById('chart-ml-simulador');
    _mlChartSim = new Chart(ctx, {
      type: 'line',
      data: {
        labels,
        datasets: [
          {
            label: 'Utilidad Esperada Lote (USD)',
            data: dataUtil,
            borderColor: '#0F766E',
            backgroundColor: 'rgba(15, 118, 110, 0.12)',
            fill: true,
            tension: 0.3,
            borderWidth: 2.5,
            pointRadius: pointRadii,
            pointBackgroundColor: pointColors,
            yAxisID: 'y'
          },
          {
            label: 'Probabilidad de Cierre (%)',
            data: dataProb,
            borderColor: '#0284C7',
            borderDash: [5, 4],
            fill: false,
            tension: 0.3,
            borderWidth: 2,
            yAxisID: 'y1'
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { position: 'top', labels: { boxWidth: 12, font: { size: 11 } } }
        },
        scales: {
          x: { ticks: { maxTicksLimit: 10, font: { size: 10 } } },
          y: { type: 'linear', position: 'left', title: { display: true, text: 'Utilidad Esperada USD', font: { size: 10 } } },
          y1: { type: 'linear', position: 'right', min: 0, max: 100, grid: { drawOnChartArea: false }, title: { display: true, text: 'WinRate %', font: { size: 10 } } }
        }
      }
    });
  } catch (err) {
    console.error('Error en simulador ML:', err);
  }
}

document.addEventListener('click', (e) => {
  const ddSku = document.getElementById('sim-dd-sku');
  const inpSku = document.getElementById('sim-inp-sku');
  if (ddSku && !ddSku.contains(e.target) && e.target !== inpSku) ddSku.classList.add('hidden');

  const ddCli = document.getElementById('sim-dd-cli');
  const inpCli = document.getElementById('sim-inp-cli');
  if (ddCli && !ddCli.contains(e.target) && e.target !== inpCli) ddCli.classList.add('hidden');
});

/* === [MODULO_STOCK_ML_START] === */
let _mlStockCache = null;
let _mlStockTimer = null;
let _mlLogCache = null;
let _mlLogTimer = null;
let _mlStockModo = 'repuestos';

function _stEsc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function _stUSD(n, dec = 0) {
  return '$' + Number(n || 0).toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec });
}

function cambiarModoVistaStock(modo) {
  _mlStockModo = (modo === 'logistica') ? 'logistica' : 'repuestos';
  const btnRep = document.getElementById('ml-st-modo-rep');
  const btnLog = document.getElementById('ml-st-modo-log');
  const bRep = document.getElementById('ml-st-bloque-repuestos');
  const bLog = document.getElementById('ml-st-bloque-logistica');

  const clsOn = 'px-3.5 py-2 bg-brand-dark text-white';
  const clsOff = 'px-3.5 py-2 bg-white text-slate-700 hover:bg-slate-50';

  if (btnRep) btnRep.className = (_mlStockModo === 'repuestos') ? clsOn : clsOff;
  if (btnLog) btnLog.className = (_mlStockModo === 'logistica') ? clsOn : clsOff;
  if (bRep) bRep.classList.toggle('hidden', _mlStockModo !== 'repuestos');
  if (bLog) bLog.classList.toggle('hidden', _mlStockModo !== 'logistica');

  if (_mlStockModo === 'logistica' && !_mlLogCache) {
    cargarMapaLogisticaML(false);
  }
}

function sincronizarCostosStockActual() {
  if (_mlStockModo === 'logistica') {
    cargarMapaLogisticaML(true);
  } else {
    cargarStockValorizadoML(true);
  }
}

function _debouncedCargarStockML() {
  clearTimeout(_mlStockTimer);
  _mlStockTimer = setTimeout(() => cargarStockValorizadoML(false), 300);
}

function _debouncedCargarLogML() {
  clearTimeout(_mlLogTimer);
  _mlLogTimer = setTimeout(() => cargarMapaLogisticaML(false), 300);
}

function cambiarFiltroEstructuraStockML() {
  const selFam = document.getElementById('ml-st-f-familia');
  if (selFam) selFam.value = '';
  const selAlm = document.getElementById('ml-st-f-almacen');
  if (selAlm) selAlm.value = '';
  cargarStockValorizadoML(false);
}

function seleccionarFamiliaStockML(fam) {
  const sel = document.getElementById('ml-st-f-familia');
  if (!sel) return;
  sel.value = (sel.value === fam) ? '' : fam;
  cargarStockValorizadoML(false);
}

function seleccionarCatLogistica(cat) {
  const sel = document.getElementById('ml-log-f-cat');
  if (!sel) return;
  sel.value = (sel.value === cat) ? '' : cat;
  cargarMapaLogisticaML(false);
}

function seleccionarAlmLogistica(alm) {
  const sel = document.getElementById('ml-log-f-alm');
  if (!sel) return;
  sel.value = (sel.value === alm) ? '' : alm;
  cargarMapaLogisticaML(false);
}

function _badgeDiagStockML(diag) {
  if (diag === 'FRICCION_PRECIO') return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-900">FRICCION PRECIO</span>';
  if (diag === 'OPORTUNIDAD_ML') return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800">OPORTUNIDAD ML</span>';
  if (diag === 'SKU_FRENADO') return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-orange-100 text-orange-800">SKU FRENADO</span>';
  if (diag === 'INMOVILIZADO_SIN_DEMANDA') return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-800">INMOVILIZADO</span>';
  return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-slate-100 text-slate-600">SALUDABLE</span>';
}

function _badgeCatLog(cat, lbl) {
  if (cat === 'PINTURAS_THINNER_CINTAS') return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-900">${_stEsc(lbl)}</span>`;
  if (cat === 'UTILES_OFICINA_LIMPIEZA') return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-sky-100 text-sky-900">${_stEsc(lbl)}</span>`;
  if (cat === 'HERRAMIENTAS_ACTIVO_FIJO') return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-slate-200 text-slate-800">${_stEsc(lbl)}</span>`;
  if (cat === 'OBSOLETOS_FLOTA_INT') return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-800">${_stEsc(lbl)}</span>`;
  return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800">${_stEsc(lbl)}</span>`;
}

async function cargarStockValorizadoML(refrescarErp = false) {
  const tbodySkus = document.getElementById('ml-st-tbody-skus');
  if (tbodySkus) {
    tbodySkus.innerHTML = '<tr><td colspan="13" class="p-4 text-center text-slate-500">Calculando stock valorizado de repuestos y optimizador ML...</td></tr>';
  }

  const soloRep = document.getElementById('ml-st-f-solorep')?.checked ?? true;
  const incLub = document.getElementById('ml-st-f-lubneu')?.checked ?? true;
  const agrupar = document.getElementById('ml-st-f-agrupar')?.value || 'linea';

  const qs = new URLSearchParams({
    almacen: document.getElementById('ml-st-f-almacen')?.value || '',
    familia: document.getElementById('ml-st-f-familia')?.value || '',
    diagnostico: document.getElementById('ml-st-f-diag')?.value ?? 'OPORTUNIDADES_ALL',
    tramo: document.getElementById('ml-st-f-tramo')?.value || '',
    piso_mg_pct: document.getElementById('ml-st-f-pisomg')?.value || '30',
    buscar: document.getElementById('ml-st-f-buscar')?.value || '',
    solo_repuestos: soloRep ? '1' : '0',
    incluir_lub_neu: incLub ? '1' : '0',
    agrupar_por: agrupar,
    refrescar_erp: refrescarErp ? '1' : '0',
    limit: '300',
  }).toString();

  try {
    const res = await fetch('/api/ml-pricing/stock-valorizado?' + qs);
    const data = await res.json();
    if (!data || !data.ok) return;
    _mlStockCache = data;
    renderStockValorizadoML(data);
  } catch (err) {
    console.error('Error cargando Stock Valorizado ML:', err);
    if (tbodySkus) {
      tbodySkus.innerHTML = '<tr><td colspan="13" class="p-4 text-center text-rose-600">Error consultando el optimizador de stock.</td></tr>';
    }
  }
}

function renderStockValorizadoML(data) {
  const k = data.kpis || {};
  const ex = data.exclusiones || {};
  const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };

  setTxt('ml-st-kpi-total', _stUSD(k.valor_total_usd, 0));
  setTxt('ml-st-kpi-skus', `${Number(k.total_skus || 0).toLocaleString('en-US')} SKUs repuestos${data.incluir_lub_neu ? ' + lubr./neum.' : ''}`);
  setTxt('ml-st-kpi-inmov', _stUSD(k.inmovilizado_180_usd, 0));
  setTxt('ml-st-kpi-inmov-pct', `${k.pct_inmovilizado_180 || 0}% del inventario filtrado`);
  setTxt('ml-st-kpi-friccion', `${Number(k.skus_friccion_precio || 0).toLocaleString('en-US')} SKUs`);
  setTxt('ml-st-kpi-frenados', `SKUs frenados (sin venta ult. 90d): ${k.skus_frenados || 0}`);
  setTxt('ml-st-kpi-caja', _stUSD(k.caja_liberable_usd, 0));
  setTxt('ml-st-kpi-mg', `${k.margen_protegido_prom_pct || 0}% (Piso ${data.piso_mg_pct || 30}%)`);
  const syncOrig = data.erp_sync?.origen || 'sqlite';
  setTxt('ml-st-kpi-erp', `Ref: ${data.fecha_referencia || '-'} | Fuente: ${syncOrig}`);

  const banner = document.getElementById('ml-st-banner-excl');
  const bannerTxt = document.getElementById('ml-st-banner-excl-txt');
  if (banner && bannerTxt) {
    if (data.solo_repuestos) {
      banner.classList.remove('hidden');
      const partes = [
        `Depuracion activa: ${_stUSD(ex.total_depurado_usd, 0)} fuera de repuestos`,
        `Almacenes vehiculos/logistica: ${_stUSD(ex.almacenes_no_rep_usd, 0)}`,
        `Activo fijo/herram.: ${_stUSD(ex.activo_fijo_usd, 0)}`,
        `Pinturas/utiles/insumos: ${_stUSD(ex.insumos_usd, 0)}`,
      ];
      if (!data.incluir_lub_neu && ex.lubricantes_neum_usd > 0) {
        partes.push(`Lubricantes/Neumaticos: ${_stUSD(ex.lubricantes_neum_usd, 0)}`);
      }
      bannerTxt.textContent = partes.join(' | ');
    } else {
      banner.classList.add('hidden');
    }
  }

  const selAlm = document.getElementById('ml-st-f-almacen');
  if (selAlm && Array.isArray(data.almacenes)) {
    const valAct = selAlm.value;
    selAlm.innerHTML = `<option value="">${data.solo_repuestos ? 'Todos los Almacenes Rep.' : 'Todos los Almacenes'}</option>`;
    data.almacenes.forEach(a => {
      const opt = document.createElement('option');
      opt.value = a;
      opt.textContent = a;
      selAlm.appendChild(opt);
    });
    if (data.almacenes.includes(valAct)) selAlm.value = valAct;
  }

  const selFam = document.getElementById('ml-st-f-familia');
  if (selFam && Array.isArray(data.resumen_familias)) {
    const valAct = selFam.value;
    selFam.innerHTML = `<option value="">${data.agrupar_por === 'familia' ? 'Todas las Familias ERP' : 'Todas las Lineas Comerciales'}</option>`;
    const validFams = new Set();
    data.resumen_familias.forEach(f => {
      validFams.add(f.familia);
      const opt = document.createElement('option');
      opt.value = f.familia;
      opt.textContent = `${f.familia} (${_stUSD(f.valor_total_usd, 0)})`;
      selFam.appendChild(opt);
    });
    if (validFams.has(valAct)) selFam.value = valAct;
  }

  const famSel = selFam ? selFam.value : '';
  const fams = data.resumen_familias || [];
  setTxt('ml-st-cnt-fam', `${fams.length} ${data.agrupar_por === 'familia' ? 'familias ERP' : 'lineas comerciales'}`);
  const tbFam = document.getElementById('ml-st-tbody-fam');
  if (tbFam) {
    tbFam.innerHTML = fams.map(f => {
      const selCls = (famSel && famSel === f.familia) ? 'bg-sky-50 font-semibold' : 'hover:bg-slate-50';
      return `<tr onclick="seleccionarFamiliaStockML('${_stEsc(f.familia)}')" class="cursor-pointer ${selCls}">
        <td class="px-2.5 py-1.5 font-bold text-slate-800 whitespace-nowrap">${_stEsc(f.familia)}</td>
        <td class="px-2.5 py-1.5 text-right">${Number(f.skus).toLocaleString('en-US')}</td>
        <td class="px-2.5 py-1.5 text-right">${Number(f.stock_total).toLocaleString('en-US')}</td>
        <td class="px-2.5 py-1.5 text-right font-bold text-slate-900 whitespace-nowrap">${_stUSD(f.valor_total_usd, 0)}</td>
        <td class="px-2.5 py-1.5 text-right text-emerald-700 whitespace-nowrap">${_stUSD(f.val_0_90, 0)}</td>
        <td class="px-2.5 py-1.5 text-right text-amber-700 whitespace-nowrap">${_stUSD(f.val_91_180, 0)}</td>
        <td class="px-2.5 py-1.5 text-right text-orange-700 whitespace-nowrap">${_stUSD(f.val_181_365, 0)}</td>
        <td class="px-2.5 py-1.5 text-right text-rose-700 whitespace-nowrap">${_stUSD(f.val_gt_365, 0)}</td>
        <td class="px-2.5 py-1.5 text-right font-bold ${f.pct_inmov_180 >= 50 ? 'text-rose-700' : 'text-slate-700'}">${f.pct_inmov_180}%</td>
        <td class="px-2.5 py-1.5 text-right font-semibold text-amber-800">${f.skus_friccion}</td>
        <td class="px-2.5 py-1.5 text-right font-bold text-emerald-700 whitespace-nowrap">${_stUSD(f.caja_liberable_usd, 0)}</td>
      </tr>`;
    }).join('') || '<tr><td colspan="11" class="p-4 text-center text-slate-500">Sin datos de lineas.</td></tr>';
  }

  const items = data.items || [];
  setTxt('ml-st-cnt-skus', `Mostrando ${items.length} de ${Number(k.skus_filtrados || items.length).toLocaleString('en-US')} SKUs filtrados`);
  const tbSkus = document.getElementById('ml-st-tbody-skus');
  if (tbSkus) {
    tbSkus.innerHTML = items.map(it => {
      const diasTxt = (it.dias_sin_venta !== null && it.dias_sin_venta !== undefined) ? `${it.dias_sin_venta}d` : '>365d';
      const sugHtml = it.delta_precio_pct < 0
        ? `<div class="font-bold text-emerald-700">${_stUSD(it.precio_sugerido_usd, 2)}</div><div class="text-[10px] text-amber-700 font-semibold">${it.delta_precio_pct}%</div>`
        : `<span class="text-slate-400">-</span>`;
      const btnSim = (typeof cargarCasoEnSimulador === 'function' && it.precio_sugerido_usd > 0)
        ? `<button type="button" onclick="cargarCasoEnSimulador('${_stEsc(it.sku)}','','',1,${Number(it.precio_sugerido_usd)})" class="px-2 py-1 rounded bg-brand-dark text-white text-[10px] font-bold hover:bg-slate-700">Simular</button>`
        : '<span class="text-slate-300">-</span>';

      return `<tr class="hover:bg-slate-50">
        <td class="px-2 py-1.5 max-w-[240px]">
          <div class="font-mono font-bold text-slate-900">${_stEsc(it.sku)}</div>
          <div class="text-[10px] text-slate-500 truncate" title="${_stEsc(it.descripcion)}">${_stEsc(it.descripcion)}</div>
        </td>
        <td class="px-2 py-1.5 text-slate-700 whitespace-nowrap">${_stEsc(it.familia)}</td>
        <td class="px-2 py-1.5 text-right font-semibold">${it.stock_disp}</td>
        <td class="px-2 py-1.5 text-right text-slate-600">${_stUSD(it.costo_unit_usd, 2)}</td>
        <td class="px-2 py-1.5 text-right font-bold text-slate-900">${_stUSD(it.valor_stock_usd, 0)}</td>
        <td class="px-2 py-1.5 text-right font-semibold ${it.dias_sin_venta === null || it.dias_sin_venta > 180 ? 'text-rose-700' : 'text-slate-700'}">${diasTxt}</td>
        <td class="px-2 py-1.5 text-right whitespace-nowrap">${it.cots_hist} / ${it.win_rate_pct}%</td>
        <td class="px-2 py-1.5 text-center whitespace-nowrap">${_badgeDiagStockML(it.diagnostico)}</td>
        <td class="px-2 py-1.5 text-right">${it.precio_base_usd > 0 ? _stUSD(it.precio_base_usd, 2) : '-'}</td>
        <td class="px-2 py-1.5 text-right whitespace-nowrap">${sugHtml}</td>
        <td class="px-2 py-1.5 text-right font-semibold text-brand-teal">${it.mg_sugerido_pct > 0 ? it.mg_sugerido_pct + '%' : '-'}</td>
        <td class="px-2 py-1.5 text-right font-bold text-emerald-700">${it.caja_liberable_usd > 0 ? _stUSD(it.caja_liberable_usd, 0) : '-'}</td>
        <td class="px-2 py-1.5 text-center">${btnSim}</td>
      </tr>`;
    }).join('') || '<tr><td colspan="13" class="p-4 text-center text-slate-500">Sin SKUs para los filtros seleccionados.</td></tr>';
  }
}

async function cargarMapaLogisticaML(refrescarErp = false) {
  const tbItems = document.getElementById('ml-log-tbody-items');
  if (tbItems) {
    tbItems.innerHTML = '<tr><td colspan="8" class="p-4 text-center text-slate-500">Mapeando codigos de logistica, pinturas, utiles e insumos...</td></tr>';
  }

  const qs = new URLSearchParams({
    categoria: document.getElementById('ml-log-f-cat')?.value || '',
    almacen: document.getElementById('ml-log-f-alm')?.value || '',
    solo_en_alm_repuestos: document.getElementById('ml-log-f-solorep')?.checked ? '1' : '0',
    buscar: document.getElementById('ml-log-f-buscar')?.value || '',
    refrescar_erp: refrescarErp ? '1' : '0',
    limit: '500',
  }).toString();

  try {
    const res = await fetch('/api/ml-pricing/stock-logistica?' + qs);
    const data = await res.json();
    if (!data || !data.ok) return;
    _mlLogCache = data;
    renderMapaLogisticaML(data);
  } catch (err) {
    console.error('Error cargando Mapa Logistica:', err);
    if (tbItems) {
      tbItems.innerHTML = '<tr><td colspan="8" class="p-4 text-center text-rose-600">Error consultando mapa de logistica.</td></tr>';
    }
  }
}

function renderMapaLogisticaML(data) {
  const k = data.kpis || {};
  const cats = data.resumen_categorias || [];
  const alms = data.resumen_almacenes || [];
  const items = data.items || [];
  const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };

  const catMap = {};
  cats.forEach(c => { catMap[c.categoria] = c; });

  setTxt('ml-log-kpi-total', _stUSD(k.valor_total_usd, 0));
  setTxt('ml-log-kpi-skus', `${Number(k.total_skus || 0).toLocaleString('en-US')} codigos | ${Number(k.total_unidades || 0).toLocaleString('en-US')} und.`);

  const cPint = catMap['PINTURAS_THINNER_CINTAS'] || { valor_total_usd: 0, skus: 0, stock_total: 0 };
  setTxt('ml-log-kpi-pint', _stUSD(cPint.valor_total_usd, 0));
  setTxt('ml-log-kpi-pint-cnt', `${cPint.skus} codigos | ${Number(cPint.stock_total).toLocaleString('en-US')} und.`);

  const cUtil = catMap['UTILES_OFICINA_LIMPIEZA'] || { valor_total_usd: 0, skus: 0, stock_total: 0 };
  setTxt('ml-log-kpi-util', _stUSD(cUtil.valor_total_usd, 0));
  setTxt('ml-log-kpi-util-cnt', `${cUtil.skus} codigos | ${Number(cUtil.stock_total).toLocaleString('en-US')} und.`);

  const cHerr = catMap['HERRAMIENTAS_ACTIVO_FIJO'] || { valor_total_usd: 0, skus: 0, stock_total: 0 };
  setTxt('ml-log-kpi-herr', _stUSD(cHerr.valor_total_usd, 0));
  setTxt('ml-log-kpi-herr-cnt', `${cHerr.skus} codigos | ${Number(cHerr.stock_total).toLocaleString('en-US')} und.`);

  setTxt('ml-log-kpi-mez', _stUSD(k.en_alm_rep_usd, 0));
  setTxt('ml-log-kpi-mez-cnt', `${Number(k.en_alm_rep_skus || 0).toLocaleString('en-US')} codigos en alm. repuestos`);

  const selAlm = document.getElementById('ml-log-f-alm');
  if (selAlm && Array.isArray(data.almacenes)) {
    const valAct = selAlm.value;
    selAlm.innerHTML = '<option value="">Todos los Almacenes</option>';
    data.almacenes.forEach(a => {
      const opt = document.createElement('option');
      opt.value = a;
      opt.textContent = a;
      selAlm.appendChild(opt);
    });
    if (data.almacenes.includes(valAct)) selAlm.value = valAct;
  }

  const catSel = document.getElementById('ml-log-f-cat')?.value || '';
  const tbCat = document.getElementById('ml-log-tbody-cat');
  if (tbCat) {
    tbCat.innerHTML = cats.map(c => {
      const cls = (catSel === c.categoria) ? 'bg-sky-50 font-semibold' : 'hover:bg-slate-50';
      return `<tr onclick="seleccionarCatLogistica('${_stEsc(c.categoria)}')" class="cursor-pointer ${cls}">
        <td class="px-2.5 py-1.5 font-bold text-slate-800">${_stEsc(c.label)}</td>
        <td class="px-2.5 py-1.5 text-right">${Number(c.skus).toLocaleString('en-US')}</td>
        <td class="px-2.5 py-1.5 text-right">${Number(c.stock_total).toLocaleString('en-US')}</td>
        <td class="px-2.5 py-1.5 text-right font-bold text-slate-900">${_stUSD(c.valor_total_usd, 0)}</td>
        <td class="px-2.5 py-1.5 text-right text-rose-700 font-semibold">${c.skus_en_alm_rep} (${_stUSD(c.valor_en_alm_rep_usd, 0)})</td>
      </tr>`;
    }).join('');
  }

  const almSel = selAlm ? selAlm.value : '';
  const tbAlm = document.getElementById('ml-log-tbody-alm');
  if (tbAlm) {
    tbAlm.innerHTML = alms.map(a => {
      const cls = (almSel === a.almacen) ? 'bg-sky-50 font-semibold' : 'hover:bg-slate-50';
      const badgeTipo = a.tipo_almacen === 'LOGISTICA'
        ? '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-slate-200 text-slate-700">LOGISTICA</span>'
        : '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-800">REP. MEZCLADO</span>';
      return `<tr onclick="seleccionarAlmLogistica('${_stEsc(a.almacen)}')" class="cursor-pointer ${cls}">
        <td class="px-2.5 py-1.5 font-mono font-bold text-slate-800">${_stEsc(a.almacen)}</td>
        <td class="px-2.5 py-1.5">${badgeTipo}</td>
        <td class="px-2.5 py-1.5 text-right">${Number(a.skus).toLocaleString('en-US')}</td>
        <td class="px-2.5 py-1.5 text-right">${Number(a.stock_total).toLocaleString('en-US')}</td>
        <td class="px-2.5 py-1.5 text-right font-bold text-slate-900">${_stUSD(a.valor_total_usd, 0)}</td>
      </tr>`;
    }).join('');
  }

  setTxt('ml-log-cnt-items', `Mostrando ${items.length} de ${Number(k.skus_filtrados || items.length).toLocaleString('en-US')} codigos (CSV exporta el 100%)`);
  const tbItems = document.getElementById('ml-log-tbody-items');
  if (tbItems) {
    tbItems.innerHTML = items.map(it => {
      const ubCls = it.en_alm_repuestos
        ? 'bg-rose-100 text-rose-800'
        : 'bg-slate-100 text-slate-700';
      return `<tr class="hover:bg-slate-50">
        <td class="px-2 py-1.5 max-w-[260px]">
          <div class="font-mono font-bold text-slate-900">${_stEsc(it.sku)}</div>
          <div class="text-[10px] text-slate-500 truncate" title="${_stEsc(it.descripcion)}">${_stEsc(it.descripcion)}</div>
        </td>
        <td class="px-2 py-1.5 whitespace-nowrap">${_badgeCatLog(it.categoria, it.categoria_label)}</td>
        <td class="px-2 py-1.5 max-w-[180px]">
          <div class="font-semibold text-slate-800 truncate">${_stEsc(it.linea_desc)}</div>
          <div class="text-[10px] text-slate-500 truncate">${_stEsc(it.familia_desc)}</div>
        </td>
        <td class="px-2 py-1.5 font-mono text-[10px] text-slate-700 max-w-[210px] break-words">${_stEsc(it.almacenes_detalle)}</td>
        <td class="px-2 py-1.5 text-center whitespace-nowrap"><span class="px-1.5 py-0.5 rounded text-[10px] font-bold ${ubCls}">${_stEsc(it.ubicacion_tipo)}</span></td>
        <td class="px-2 py-1.5 text-right font-bold text-slate-900">${Number(it.stock_actual).toLocaleString('en-US')}</td>
        <td class="px-2 py-1.5 text-right text-slate-600">${_stUSD(it.costo_unit_usd, 2)}</td>
        <td class="px-2 py-1.5 text-right font-bold text-emerald-700">${_stUSD(it.valor_stock_usd, 2)}</td>
      </tr>`;
    }).join('') || '<tr><td colspan="8" class="p-4 text-center text-slate-500">Sin codigos para los filtros seleccionados.</td></tr>';
  }
}

function exportarLogisticaCSVCompleto() {
  const qs = new URLSearchParams({
    categoria: document.getElementById('ml-log-f-cat')?.value || '',
    almacen: document.getElementById('ml-log-f-alm')?.value || '',
    solo_en_alm_repuestos: document.getElementById('ml-log-f-solorep')?.checked ? '1' : '0',
    buscar: document.getElementById('ml-log-f-buscar')?.value || '',
  }).toString();
  window.location.href = '/api/ml-pricing/stock-logistica/export-csv?' + qs;
}

function exportarStockOptCSV() {
  if (!_mlStockCache || !_mlStockCache.items) return;
  const headers = ['SKU', 'Descripcion', 'Linea_Familia', 'Stock_Disp', 'Costo_Unit_USD', 'Valor_Stock_USD', 'Ultima_Venta', 'Dias_Sin_Venta', 'Cots_Hist', 'WinRate_Pct', 'Diagnostico', 'Precio_Actual_USD', 'Precio_Sugerido_ML', 'Delta_Pct', 'Margen_Protegido_Pct', 'Caja_Liberable_USD'];
  const lines = [headers.join(',')];
  _mlStockCache.items.forEach(it => {
    lines.push([
      `"${it.sku}"`, `"${String(it.descripcion || '').replace(/"/g, '')}"`, `"${it.familia}"`,
      it.stock_disp, it.costo_unit_usd, it.valor_stock_usd, `"${it.ultima_venta}"`,
      it.dias_sin_venta ?? 999, it.cots_hist, it.win_rate_pct, `"${it.diagnostico}"`,
      it.precio_base_usd, it.precio_sugerido_usd, it.delta_precio_pct, it.mg_sugerido_pct, it.caja_liberable_usd
    ].join(','));
  });
  const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'stock_repuestos_lub_neum_optimizador_ml.csv';
  a.click();
  URL.revokeObjectURL(url);
}

if (typeof cambiarSubtabML === 'function' && !cambiarSubtabML.__stockWrapped) {
  const _origCambiarSubtabML = cambiarSubtabML;
  cambiarSubtabML = function (tab) {
    _origCambiarSubtabML(tab);
    const btn = document.getElementById('ml-subtab-stock');
    const pane = document.getElementById('ml-pane-stock');
    const clsOn = 'px-3 py-1.5 rounded-lg text-xs font-bold bg-brand-dark text-white';
    const clsOff = 'px-3 py-1.5 rounded-lg text-xs font-bold bg-white text-slate-700 border border-slate-200 hover:bg-slate-100';
    if (btn) btn.className = (tab === 'stock') ? clsOn : clsOff;
    if (pane) pane.classList.toggle('hidden', tab !== 'stock');
    if (tab === 'stock' && !_mlStockCache) {
      cargarStockValorizadoML(false);
    }
  };
  cambiarSubtabML.__stockWrapped = true;
}
/* === [MODULO_STOCK_ML_END] === */
