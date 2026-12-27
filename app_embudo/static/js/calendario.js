
(function _inyectarEstilosHoverCalendario() {
  if (document.getElementById('cal-hover-style')) return;
  const st = document.createElement('style');
  st.id = 'cal-hover-style';
  st.textContent = `
    tr.cal-row-hover:hover > td:not(.bg-sky-800):not(.bg-emerald-700) {
      background-color: #e0f2fe !important;
      color: #0f172a !important;
      transition: background-color 0.08s ease;
    }
    tr.cal-row-hover:hover > td:first-child {
      box-shadow: inset 4px 0 0 #074F69;
      font-weight: 700 !important;
    }
  `;
  document.head.appendChild(st);
})();

function _ordenarYAgruparFilasCal(filas, esAsesor) {
  if (!esAsesor) return [{ zona: null, items: filas }];
  const mapaAse = {};
  (lastData && Array.isArray(lastData.resumen_asesores) ? lastData.resumen_asesores : []).forEach(a => {
    const fact = Number(a.Oficial_Venta_Neta_USD || a.Neto_Post_NC_USD || 0);
    const zonaRaw = String(a.Ubi || a.Zona || 'OTROS').trim().toUpperCase();
    const info = { zona: zonaRaw, fact };
    const cod = String(a.Cod_Asesor_Norm || '').trim();
    if (cod) {
      mapaAse[cod] = info;
      if (/^\d+$/.test(cod)) mapaAse[cod.padStart(3, '0')] = info;
    }
    const nom = String(a.Asesor || '').trim().toUpperCase();
    if (nom) mapaAse[nom] = info;
  });

  const ordenZonas = ['CENTRO', 'NORTE', 'SUR'];
  const grupos = {};
  filas.forEach(r => {
    const cod = String(r.id || '').trim();
    const nom = String(r.label || '').trim().toUpperCase();
    const info = mapaAse[cod] || mapaAse[cod.padStart(3, '0')] || mapaAse[nom];
    const zona = (info && info.zona) ? info.zona : (String(r.sub || 'OTROS').trim().toUpperCase() || 'OTROS');
    const fact = info ? info.fact : Number(r.total_usd || 0);
    if (!grupos[zona]) grupos[zona] = [];
    grupos[zona].push({ ...r, _zonaSort: zona, _factSort: fact });
  });

  const claves = Object.keys(grupos).sort((a, b) => {
    const ia = ordenZonas.indexOf(a);
    const ib = ordenZonas.indexOf(b);
    if (ia !== -1 && ib !== -1) return ia - ib;
    if (ia !== -1) return -1;
    if (ib !== -1) return 1;
    return a.localeCompare(b);
  });

  return claves.map(z => ({
    zona: z,
    items: grupos[z].sort((a, b) => (b._factSort - a._factSort) || (Number(b.total_usd || 0) - Number(a.total_usd || 0)))
  }));
}

function ensureCalUpgradeUI() {
  const btnUsd = document.getElementById('cal-met-usd');
  if (btnUsd && !document.getElementById('cal-met-peds')) {
    const btnPeds = document.createElement('button');
    btnPeds.id = 'cal-met-peds';
    btnPeds.type = 'button';
    btnPeds.textContent = 'Pedidos';
    btnPeds.className = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700';
    btnPeds.onclick = () => cambiarCalMetrica('peds');

    const btnFacs = document.createElement('button');
    btnFacs.id = 'cal-met-facs';
    btnFacs.type = 'button';
    btnFacs.textContent = 'Facturados';
    btnFacs.className = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700';
    btnFacs.onclick = () => cambiarCalMetrica('facs');

    const btnConv = document.createElement('button');
    btnConv.id = 'cal-met-conv';
    btnConv.type = 'button';
    btnConv.textContent = '% Conversion';
    btnConv.className = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700';
    btnConv.onclick = () => cambiarCalMetrica('conv');

    btnUsd.insertAdjacentElement('afterend', btnConv);
    btnUsd.insertAdjacentElement('afterend', btnFacs);
    btnUsd.insertAdjacentElement('afterend', btnPeds);
  }

  const dimBtn = document.getElementById('cal-dim-asesor');
  if (dimBtn && !document.getElementById('cal-kpis-operativos')) {
    const cardControles = dimBtn.closest('.bg-white') || dimBtn.parentElement;
    if (cardControles && cardControles.parentElement) {
      const kpiWrap = document.createElement('div');
      kpiWrap.id = 'cal-kpis-operativos';
      kpiWrap.className = 'grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3 my-4';
      cardControles.parentElement.insertBefore(kpiWrap, cardControles);
    }
  }
}

let calFactModo = 'neto';
let calFactData = null;
let calNcFiltro = { cod: '', label: '', hora: '' };
let _calFactReqId = 0;

function onCalBuscarInput() {
  if (calDim === 'fact_hora') {
    renderFacturacionPorHora();
  } else {
    renderMatricesCalendario();
  }
}

function cambiarCalDim(dim) {
  calDim = dim;
  const bAse = document.getElementById('cal-dim-asesor');
  const bUsr = document.getElementById('cal-dim-usuario');
  const bFact = document.getElementById('cal-dim-fact-hora');
  if (bAse) bAse.className = dim === 'asesor'
    ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-brand-dark text-white'
    : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
  if (bUsr) bUsr.className = dim === 'usuario'
    ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-brand-dark text-white'
    : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
  if (bFact) bFact.className = dim === 'fact_hora'
    ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-emerald-700 text-white shadow-sm flex items-center gap-1.5'
    : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-emerald-700 hover:bg-emerald-50 flex items-center gap-1.5';

  const metWrap = document.getElementById('cal-met-wrap');
  const factModoWrap = document.getElementById('cal-fact-modo-wrap');
  const embPanel = document.getElementById('cal-embudo-horas-panel');
  const factPanel = document.getElementById('cal-fact-horas-panel');
  const kpiOp = document.getElementById('cal-kpis-operativos');

  if (dim === 'fact_hora') {
    if (metWrap) { metWrap.classList.add('hidden'); metWrap.style.display = 'none'; }
    if (factModoWrap) { factModoWrap.classList.remove('hidden'); factModoWrap.style.display = ''; }
    if (embPanel) embPanel.classList.add('hidden');
    if (factPanel) factPanel.classList.remove('hidden');
    if (kpiOp) kpiOp.classList.add('hidden');
    cargarFacturacionPorHora();
  } else {
    if (metWrap) { metWrap.classList.remove('hidden'); metWrap.style.display = ''; }
    if (factModoWrap) { factModoWrap.classList.add('hidden'); factModoWrap.style.display = 'none'; }
    if (embPanel) embPanel.classList.remove('hidden');
    if (factPanel) factPanel.classList.add('hidden');
    if (kpiOp) kpiOp.classList.remove('hidden');
    renderMatricesCalendario();
  }
}

function cambiarCalFactModo(modo) {
  calFactModo = modo;
  const map = {
    neto: 'cal-fact-modo-neto',
    bruto: 'cal-fact-modo-bruto',
    docs: 'cal-fact-modo-docs'
  };
  Object.keys(map).forEach(k => {
    const el = document.getElementById(map[k]);
    if (!el) return;
    el.className = k === modo
      ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-emerald-700 text-white'
      : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
  });
  renderFacturacionPorHora();
}

function filtrarNcBox(cod, label, hora) {
  if (calNcFiltro.cod === cod && calNcFiltro.hora === (hora || '')) {
    limpiarFiltroNcBox();
    return;
  }
  calNcFiltro = { cod: cod || '', label: label || '', hora: hora || '' };
  _renderNcBox();
}

function limpiarFiltroNcBox() {
  calNcFiltro = { cod: '', label: '', hora: '' };
  _renderNcBox();
}

function _buildFactHoraQuery() {
  const getV = id => {
    const el = document.getElementById(id);
    return el ? String(el.value || '').trim() : '';
  };
  const qs = new URLSearchParams({
    periodo: getV('f-periodo'),
    dia: typeof fechaFiltro !== 'undefined' ? String(fechaFiltro || '') : '',
    corte_hasta: typeof corteHastaFiltro !== 'undefined' ? String(corteHastaFiltro || '') : '',
    ubi: getV('f-ubi'),
    zona: getV('f-zona'),
    estado_asesor: getV('f-estado-ase'),
    asesor: getV('f-asesor'),
    reglas: (typeof aplicarReglas === 'undefined' || aplicarReglas) ? '1' : '0',
  });
  return qs;
}

async function cargarFacturacionPorHora() {
  const tbody = document.getElementById('tbody-matriz-fact-horas');
  if (tbody && !calFactData) {
    tbody.innerHTML = '<tr><td colspan="20" class="p-6 text-center text-slate-500">Cargando facturación real por hora...</td></tr>';
  }
  const reqId = ++_calFactReqId;
  try {
    const res = await fetch('/api/dashboard/facturacion-horas?' + _buildFactHoraQuery().toString());
    if (reqId !== _calFactReqId) return;
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    calFactData = await res.json();
    calNcFiltro = { cod: '', label: '', hora: '' };
    renderFacturacionPorHora();
  } catch (err) {
    if (reqId !== _calFactReqId) return;
    if (tbody) {
      tbody.innerHTML = `<tr><td colspan="20" class="p-5 text-center text-rose-700 font-semibold">Error cargando facturación por hora: ${escHtml(err.message || err)}</td></tr>`;
    }
  }
}

function _heatFactClass(val, maxVal, esNeg) {
  if (esNeg) return 'bg-rose-100 text-rose-900 font-bold';
  if (!val || val <= 0 || !maxVal) return 'text-slate-300';
  const r = val / maxVal;
  if (r >= 0.72) return 'bg-emerald-700 text-white font-bold';
  if (r >= 0.42) return 'bg-emerald-200 text-emerald-950 font-semibold';
  if (r >= 0.16) return 'bg-emerald-100 text-emerald-900 font-medium';
  return 'bg-emerald-50 text-slate-800';
}

function _fmtFactCell(v, modo) {
  if (modo === 'docs') return v > 0 ? fmtInt(v) : '-';
  if (Math.abs(v) < 0.01) return '-';
  if (v < 0) return '-' + fmtUSDk(Math.abs(v));
  return fmtUSDk(v);
}

function _renderNcBox() {
  const tbody = document.getElementById('tbody-cal-nc-list');
  const badge = document.getElementById('cal-nc-count-badge');
  const lbl = document.getElementById('cal-nc-filtro-label');
  const btn = document.getElementById('cal-nc-limpiar-btn');
  if (!tbody || !calFactData) return;

  const q = String((document.getElementById('cal-buscar-persona') || {}).value || '').toLowerCase().trim();
  const raw = Array.isArray(calFactData.notas_credito) ? calFactData.notas_credito : [];
  const filtradas = raw.filter(nc => {
    if (calNcFiltro.cod && nc.cod_asesor !== calNcFiltro.cod) return false;
    if (calNcFiltro.hora && nc.hora !== calNcFiltro.hora) return false;
    if (q) {
      const hay = `${nc.asesor} ${nc.cliente} ${nc.doc_fiscal} ${nc.motivo} ${nc.factura_origen}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const totMonto = filtradas.reduce((s, x) => s + Number(x.monto_usd || 0), 0);
  if (badge) badge.textContent = `${fmtInt(filtradas.length)} NC · ${totMonto < 0 ? '-' : ''}${fmtUSD0(Math.abs(totMonto))}`;

  const hayFiltro = Boolean(calNcFiltro.cod || calNcFiltro.hora);
  if (lbl) {
    if (hayFiltro) {
      const parts = [];
      if (calNcFiltro.label) parts.push(calNcFiltro.label);
      if (calNcFiltro.hora) parts.push(`${calNcFiltro.hora}h`);
      lbl.textContent = parts.join(' · ');
      lbl.classList.remove('hidden');
    } else {
      lbl.classList.add('hidden');
    }
  }
  if (btn) btn.classList.toggle('hidden', !hayFiltro);

  if (!filtradas.length) {
    tbody.innerHTML = '<tr><td colspan="6" class="px-3 py-5 text-center text-slate-400">No ingresaron Notas de Crédito en este corte/filtro.</td></tr>';
    return;
  }

  tbody.innerHTML = filtradas.map(nc => `
    <tr class="hover:bg-rose-50/60 transition">
      <td class="px-2 py-1.5 whitespace-nowrap text-slate-600">
        <span class="font-semibold text-slate-800">${escHtml(nc.fecha.slice(5))}</span>
        <span class="ml-1 font-mono text-[10px] px-1 py-0.5 rounded bg-slate-100 text-slate-700">${escHtml(nc.hhmm)}</span>
      </td>
      <td class="px-2 py-1.5 whitespace-nowrap font-bold text-rose-700">${escHtml(nc.doc_fiscal)}</td>
      <td class="px-2 py-1.5 whitespace-nowrap text-slate-800 font-medium">${escHtml(nc.asesor)}</td>
      <td class="px-2 py-1.5 text-slate-700 max-w-[180px] truncate" title="${escHtml(nc.cliente)}">${escHtml(nc.cliente)}</td>
      <td class="px-2 py-1.5 text-right whitespace-nowrap font-bold text-rose-700">-${fmtUSD0(Math.abs(nc.monto_usd))}</td>
      <td class="px-2 py-1.5 text-[10px] text-slate-500 max-w-[200px] truncate" title="${escHtml(nc.motivo)}${nc.factura_origen ? ' | Orig: ' + escHtml(nc.factura_origen) : ''}">
        ${nc.factura_origen ? `<span class="font-semibold text-slate-700">${escHtml(nc.factura_origen)}</span>` : ''}
        ${nc.motivo ? `<span class="${nc.factura_origen ? 'ml-1' : ''}">${escHtml(nc.motivo)}</span>` : (!nc.factura_origen ? '-' : '')}
      </td>
    </tr>
  `).join('');
}

function renderFacturacionPorHora() {
  if (!calFactData) return;
  const d = calFactData;
  const q = String((document.getElementById('cal-buscar-persona') || {}).value || '').toLowerCase().trim();
  const horas = Array.isArray(d.horas) ? d.horas : [];
  const tieneFuera = Boolean(d.tiene_fuera_horario);
  const totEq = d.totales_equipo || {};
  const modo = calFactModo || 'neto';

  const titulo = document.getElementById('cal-fact-titulo');
  const sub = document.getElementById('cal-fact-subtitulo');
  const lblModo = modo === 'neto'
    ? 'Facturación Neta Post-NC — Valor Venta (sin IGV, USD)'
    : (modo === 'bruto' ? 'Facturación Bruta — Valor Venta (sin IGV, USD)' : 'Cantidad de Facturas/Boletas Emitidas');
  if (titulo) titulo.textContent = `${lblModo} por Hora de Emisión — ${d.etiqueta || ''}`;
  if (sub) sub.textContent = 'Todos los montos están a Valor Venta sin IGV (MontoBrutoExt − MontoDescuentoExt en Spring ERP). Haz clic en una fila o celda con NC para filtrar el cuadro inferior.';

  // 4 KPI cards compactos
  const kpiWrap = document.getElementById('cal-fact-kpis');
  if (kpiWrap) {
    const ncPct = Number(totEq.bruto || 0) > 0 ? (Math.abs(Number(totEq.nc || 0)) / Number(totEq.bruto) * 100) : 0;
    const hPico = totEq.hora_pico ? `${totEq.hora_pico}:00 h` : 'Sin datos';
    kpiWrap.innerHTML = `
      <div class="rounded-xl border border-emerald-200/80 bg-emerald-50/70 p-3">
        <p class="text-[10px] font-bold uppercase tracking-wider text-emerald-800">Neto Post-NC (sin IGV)</p>
        <p class="text-lg font-extrabold text-emerald-950 mt-0.5">${fmtUSD0(totEq.neto || 0)}</p>
        <p class="text-[10.5px] text-emerald-800/80 mt-0.5">${fmtInt(totEq.fac_docs || 0)} FA/BV · ${fmtInt(totEq.nc_docs || 0)} NC · Valor Venta</p>
      </div>
      <div class="rounded-xl border border-sky-200/80 bg-sky-50/70 p-3">
        <p class="text-[10px] font-bold uppercase tracking-wider text-sky-800">Bruto Facturado (sin IGV)</p>
        <p class="text-lg font-extrabold text-sky-950 mt-0.5">${fmtUSD0(totEq.bruto || 0)}</p>
        <p class="text-[10.5px] text-sky-800/80 mt-0.5">Ticket prom.: ${totEq.fac_docs > 0 ? fmtUSD0(totEq.bruto / totEq.fac_docs) : '$0'} sin IGV</p>
      </div>
      <div class="rounded-xl border border-rose-200/80 bg-rose-50/70 p-3">
        <p class="text-[10px] font-bold uppercase tracking-wider text-rose-800">Notas de Crédito (sin IGV)</p>
        <p class="text-lg font-extrabold text-rose-900 mt-0.5">-${fmtUSD0(Math.abs(totEq.nc || 0))}</p>
        <p class="text-[10.5px] text-rose-800/80 mt-0.5">${fmtInt(totEq.nc_docs || 0)} NC · ${ncPct.toFixed(1)}% s/ bruto</p>
      </div>
      <div class="rounded-xl border border-amber-200/80 bg-amber-50/70 p-3">
        <p class="text-[10px] font-bold uppercase tracking-wider text-amber-800">Hora Pico (sin IGV)</p>
        <p class="text-lg font-extrabold text-amber-950 mt-0.5">${hPico}</p>
        <p class="text-[10.5px] text-amber-800/80 mt-0.5">${fmtUSD0(totEq.hora_pico_neto || 0)} · ${fmtInt(totEq.hora_pico_fac_docs || 0)} FA/BV</p>
      </div>
    `;
  }

  const filas = (Array.isArray(d.filas) ? d.filas : [])
    .filter(r => !q || `${r.label} ${r.id} ${r.ubi} ${r.zona}`.toLowerCase().includes(q));

  const valCell = c => {
    if (!c) return 0;
    if (modo === 'bruto') return Number(c.bruto || 0);
    if (modo === 'docs') return Number(c.fac_docs || 0);
    return Number(c.neto || 0);
  };

  let maxVal = 0;
  const totCol = {};
  horas.forEach(hk => { totCol[hk] = { bruto: 0, nc: 0, neto: 0, fac_docs: 0, nc_docs: 0 }; });
  let sumBruto = 0, sumNc = 0, sumNeto = 0, sumFa = 0, sumNcDocs = 0, sumFueraVal = 0;

  filas.forEach(r => {
    sumBruto += Number(r.total_bruto || 0);
    sumNc += Number(r.total_nc || 0);
    sumNeto += Number(r.total_neto || 0);
    sumFa += Number(r.total_fac_docs || 0);
    sumNcDocs += Number(r.total_nc_docs || 0);
    sumFueraVal += modo === 'bruto' ? Number(r.fuera_bruto || 0) : (modo === 'docs' ? Number(r.fuera_fac_docs || 0) : Number(r.fuera_neto || 0));
    horas.forEach(hk => {
      const c = r.horas && r.horas[hk];
      if (!c) return;
      totCol[hk].bruto += Number(c.bruto || 0);
      totCol[hk].nc += Number(c.nc || 0);
      totCol[hk].neto += Number(c.neto || 0);
      totCol[hk].fac_docs += Number(c.fac_docs || 0);
      totCol[hk].nc_docs += Number(c.nc_docs || 0);
      const v = valCell(c);
      if (v > maxVal) maxVal = v;
    });
  });

  const thead = document.getElementById('thead-matriz-fact-horas');
  const tbody = document.getElementById('tbody-matriz-fact-horas');
  const colCount = horas.length + (tieneFuera ? 7 : 6);
  if (thead) {
    thead.innerHTML = `<tr>
      <th class="px-2.5 py-2 min-w-[180px] sticky left-0 bg-brand-dark z-20">Asesor Comercial</th>
      ${horas.map(hk => `<th class="p-1.5 text-center">${hk}h</th>`).join('')}
      ${tieneFuera ? `<th class="p-1.5 text-center bg-amber-950/80 text-amber-200 whitespace-nowrap">Fuera</th>` : ''}
      <th class="px-2 py-2 text-right bg-slate-950">FA</th>
      <th class="px-2 py-2 text-right bg-slate-950">NC</th>
      <th class="px-2.5 py-2 text-right bg-slate-950 whitespace-nowrap">Bruto</th>
      <th class="px-2.5 py-2 text-right bg-slate-950 whitespace-nowrap">NC USD</th>
      <th class="px-2.5 py-2 text-right bg-slate-950 whitespace-nowrap">Neto USD</th>
    </tr>`;
  }

  // Agrupar por Ubi (CENTRO / NORTE / SUR)
  const ordenUbi = ['CENTRO', 'NORTE', 'SUR'];
  const grupos = {};
  filas.forEach(r => {
    const z = String(r.ubi || 'OTROS').toUpperCase();
    if (!grupos[z]) grupos[z] = [];
    grupos[z].push(r);
  });
  const keysUbi = Object.keys(grupos).sort((a, b) => {
    const ia = ordenUbi.indexOf(a), ib = ordenUbi.indexOf(b);
    if (ia !== -1 && ib !== -1) return ia - ib;
    if (ia !== -1) return -1;
    if (ib !== -1) return 1;
    return a.localeCompare(b);
  });

  const rowsHtml = [];
  keysUbi.forEach(z => {
    const items = grupos[z].sort((a, b) => Number(b.total_neto || 0) - Number(a.total_neto || 0));
    rowsHtml.push(`<tr class="bg-slate-200/90 text-slate-800 text-[11px] font-bold uppercase tracking-wide border-y border-slate-300">
      <td colspan="${colCount}" class="px-2.5 py-1.5 sticky left-0 bg-slate-200/90">ZONA ${escHtml(z)} (${items.length})</td>
    </tr>`);
    items.forEach(r => {
      const rNet = Number(r.total_neto || 0);
      const rNc = Number(r.total_nc || 0);
      const rOutside = modo === 'bruto' ? Number(r.fuera_bruto || 0) : (modo === 'docs' ? Number(r.fuera_fac_docs || 0) : Number(r.fuera_neto || 0));
      rowsHtml.push(`<tr class="cal-row-hover border-b border-slate-100 cursor-pointer" data-cod="${escHtml(r.id)}" data-lbl="${escHtml(r.label)}" onclick="filtrarNcBox(this.dataset.cod, this.dataset.lbl, '')">
        <td class="px-2.5 py-1.5 font-medium text-brand-teal sticky left-0 bg-white border-r whitespace-nowrap">${escHtml(r.label)}</td>
        ${horas.map(hk => {
          const c = r.horas && r.horas[hk];
          const v = valCell(c);
          const hasNc = c && Number(c.nc_docs || 0) > 0;
          const esNeg = modo === 'neto' && v < -0.001;
          const tip = c ? `title="${escHtml(r.label)} · ${hk}h | Bruto: ${fmtUSD0(c.bruto)} (${c.fac_docs} FA) | NC: -${fmtUSD0(Math.abs(c.nc))} (${c.nc_docs} NC) | Neto: ${fmtUSD0(c.neto)}"` : '';
          const clickAttr = hasNc ? `onclick="event.stopPropagation(); filtrarNcBox('${escHtml(r.id)}', '${escHtml(r.label)}', '${hk}')"` : '';
          const ncDot = hasNc
            ? `<span class="block text-[9px] leading-none font-bold ${v >= maxVal * 0.72 && !esNeg ? 'text-rose-200' : 'text-rose-600'} mt-0.5">-${c.nc_docs}NC</span>`
            : '';
          return `<td ${tip} ${clickAttr} class="p-1.5 text-center border-l border-slate-100 leading-tight ${_heatFactClass(v, maxVal, esNeg)}">${_fmtFactCell(v, modo)}${ncDot}</td>`;
        }).join('')}
        ${tieneFuera ? `<td class="p-1.5 text-center border-l border-amber-200/70 bg-amber-50/40 text-amber-900 font-semibold">${_fmtFactCell(rOutside, modo)}</td>` : ''}
        <td class="px-2 py-1.5 text-right font-semibold text-slate-700 bg-slate-50">${fmtInt(r.total_fac_docs || 0)}</td>
        <td class="px-2 py-1.5 text-right font-bold ${Number(r.total_nc_docs || 0) > 0 ? 'text-rose-700' : 'text-slate-300'} bg-slate-50">${fmtInt(r.total_nc_docs || 0)}</td>
        <td class="px-2.5 py-1.5 text-right text-slate-700 bg-slate-50 whitespace-nowrap">${fmtUSD0(r.total_bruto || 0)}</td>
        <td class="px-2.5 py-1.5 text-right ${Math.abs(rNc) > 0.01 ? 'text-rose-700 font-semibold' : 'text-slate-300'} bg-slate-50 whitespace-nowrap">${Math.abs(rNc) > 0.01 ? '-' + fmtUSD0(Math.abs(rNc)) : '-'}</td>
        <td class="px-2.5 py-1.5 text-right font-bold ${rNet >= 0 ? 'text-emerald-700' : 'text-rose-700'} bg-slate-50 whitespace-nowrap">${rNet < 0 ? '-' : ''}${fmtUSD0(Math.abs(rNet))}</td>
      </tr>`);
    });
  });

  if (filas.length > 0) {
    const basePart = Math.max(1, horas.reduce((s, hk) => {
      const t = totCol[hk];
      return s + Math.max(0, modo === 'bruto' ? t.bruto : (modo === 'docs' ? t.fac_docs : t.neto));
    }, 0));

    rowsHtml.push(`<tr class="bg-slate-900 text-white font-bold">
      <td class="px-2.5 py-2 sticky left-0 bg-slate-900 border-r border-slate-700 whitespace-nowrap">TOTAL EQUIPO (${filas.length})</td>
      ${horas.map(hk => {
        const t = totCol[hk];
        const v = valCell(t);
        const ncTag = t.nc_docs > 0 ? `<span class="block text-[9px] text-rose-300 leading-none mt-0.5">-${t.nc_docs}NC</span>` : '';
        return `<td class="p-1.5 text-center border-l border-slate-800 leading-tight">${_fmtFactCell(v, modo)}${ncTag}</td>`;
      }).join('')}
      ${tieneFuera ? `<td class="p-1.5 text-center border-l border-slate-700 text-amber-300">${_fmtFactCell(sumFueraVal, modo)}</td>` : ''}
      <td class="px-2 py-2 text-right text-sky-300">${fmtInt(sumFa)}</td>
      <td class="px-2 py-2 text-right text-rose-300">${fmtInt(sumNcDocs)}</td>
      <td class="px-2.5 py-2 text-right whitespace-nowrap">${fmtUSD0(sumBruto)}</td>
      <td class="px-2.5 py-2 text-right text-rose-300 whitespace-nowrap">${Math.abs(sumNc) > 0.01 ? '-' + fmtUSD0(Math.abs(sumNc)) : '-'}</td>
      <td class="px-2.5 py-2 text-right text-emerald-300 whitespace-nowrap">${sumNeto < 0 ? '-' : ''}${fmtUSD0(Math.abs(sumNeto))}</td>
    </tr>`);

    rowsHtml.push(`<tr class="bg-slate-100 text-slate-600 text-[10.5px] font-semibold">
      <td class="px-2.5 py-1.5 sticky left-0 bg-slate-100 border-r whitespace-nowrap">% Participación por Hora</td>
      ${horas.map(hk => {
        const t = totCol[hk];
        const v = Math.max(0, valCell(t));
        const pct = v / basePart * 100;
        return `<td class="p-1.5 text-center border-l border-slate-200">${pct > 0 ? pct.toFixed(1) + '%' : '-'}</td>`;
      }).join('')}
      <td colspan="${tieneFuera ? 6 : 5}" class="px-2.5 py-1.5 text-right text-slate-500">100.0% en jornada 07h–20h</td>
    </tr>`);
  }

  if (tbody) {
    tbody.innerHTML = rowsHtml.join('') || `<tr><td colspan="${colCount}" class="p-5 text-center text-slate-500">Sin facturación registrada en este corte.</td></tr>`;
  }

  // Resumen rapido lateral por hora
  const resWrap = document.getElementById('cal-fact-resumen-horas');
  if (resWrap) {
    const itemsH = horas
      .map(hk => ({ hk, ...totCol[hk] }))
      .filter(x => x.fac_docs > 0 || x.nc_docs > 0)
      .sort((a, b) => b.neto - a.neto);
    const maxNetH = Math.max(1, ...itemsH.map(x => Math.max(0, x.neto)));
    resWrap.innerHTML = itemsH.length ? itemsH.map(x => {
      const pctW = Math.max(3, Math.round(Math.max(0, x.neto) / maxNetH * 100));
      return `<div class="rounded-lg border border-slate-200/80 bg-white px-2.5 py-1.5 cursor-pointer hover:border-emerald-300" onclick="filtrarNcBox('', '', '${x.hk}')">
        <div class="flex items-center justify-between text-[11px]">
          <span class="font-bold text-slate-800">${x.hk}:00 h <span class="font-normal text-slate-400">(${x.fac_docs} FA${x.nc_docs > 0 ? ` · <span class="text-rose-600 font-semibold">${x.nc_docs} NC</span>` : ''})</span></span>
          <span class="font-bold text-emerald-700">${fmtUSD0(x.neto)}</span>
        </div>
        <div class="w-full h-1.5 bg-slate-100 rounded-full overflow-hidden mt-1">
          <div class="h-full bg-emerald-500 rounded-full" style="width:${pctW}%"></div>
        </div>
      </div>`;
    }).join('') : '<p class="text-xs text-slate-400 py-4 text-center">Sin movimientos.</p>';
  }

  _renderNcBox();
}

function cambiarCalMetrica(met) {
  calMetrica = met;
  const ids = {
    cots: 'cal-met-cots',
    usd: 'cal-met-usd',
    peds: 'cal-met-peds',
    facs: 'cal-met-facs',
    conv: 'cal-met-conv'
  };
  Object.keys(ids).forEach(k => {
    const el = document.getElementById(ids[k]);
    if (el) {
      el.className = met === k
        ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-brand-teal text-white'
        : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700';
    }
  });
  renderMatricesCalendario();
}

function heatClass(val, maxVal, esConv) {
  if (val === null || val === undefined || val <= 0 || (!esConv && !maxVal)) return 'text-slate-300';
  if (esConv) {
    if (val >= 65) return 'bg-emerald-700 text-white font-bold';
    if (val >= 50) return 'bg-emerald-200 text-emerald-950 font-semibold';
    if (val >= 35) return 'bg-amber-100 text-amber-900 font-medium';
    return 'bg-rose-50 text-rose-800';
  }
  const r = val / maxVal;
  if (r >= 0.72) return 'bg-sky-800 text-white font-bold';
  if (r >= 0.42) return 'bg-sky-200 text-sky-950 font-semibold';
  if (r >= 0.16) return 'bg-sky-100 text-sky-900 font-medium';
  return 'bg-sky-50 text-slate-800';
}

function _calHeatBg(mCot, maxUsd) {
  if (!mCot || mCot <= 0 || !maxUsd) return 'bg-white border-slate-200';
  const r = mCot / maxUsd;
  if (r >= 0.80) return 'bg-sky-200/80 border-sky-400';
  if (r >= 0.60) return 'bg-sky-100 border-sky-300';
  if (r >= 0.35) return 'bg-sky-50 border-sky-200';
  return 'bg-slate-50/80 border-slate-200';
}

function _actualizarEncabezadosSemana(dowStats) {
  const grid = document.getElementById('cal-grid');
  if (!grid || !grid.previousElementSibling) return;
  const hdr = grid.previousElementSibling;
  const cols = hdr.children;
  if (!cols || cols.length !== 7) return;
  const nombres = ['LUN', 'MAR', 'MIE', 'JUE', 'VIE', 'SAB', 'DOM'];
  for (let i = 0; i < 7; i++) {
    const st = dowStats[i];
    const esDom = i === 6;
    const promCot = st.dias > 0 ? Math.round(st.cots / st.dias) : 0;
    const promUsd = st.dias > 0 ? (st.usd / st.dias) : 0;
    cols[i].innerHTML = `
      <div class="flex flex-col items-center leading-tight py-0.5">
        <span class="text-[11px] font-bold ${esDom ? 'text-rose-600' : 'text-slate-600'}">${nombres[i]}</span>
        <span class="text-[9.5px] font-medium text-slate-400 mt-0.5">
          ${st.dias > 0 ? `Prom: ${fmtInt(promCot)} cot &middot; ${fmtUSDk(promUsd)}` : 'Sin mov.'}
        </span>
      </div>
    `;
  }
}

function renderCalendario() {
  if (!lastData) return;
  ensureCalUpgradeUI();
  const calMap = lastData.calendario || {};
  const picker = document.getElementById('cal-mes-picker');
  let targetYm = '';
  if (/^\d{4}_\d{2}$/.test(lastData.periodo)) {
    targetYm = lastData.periodo.replace('_', '-');
    picker.classList.add('hidden');
  } else {
    const mesesDisp = (lastData.filtros && lastData.filtros.meses) || [];
    picker.classList.remove('hidden');
    if (picker.dataset.periodo !== lastData.periodo) {
      picker.innerHTML = mesesDisp.map(m => `<option value="${escHtml(m)}">${escHtml(m)}</option>`).join('');
      picker.dataset.periodo = lastData.periodo;
    }
    if (fechaFiltro && fechaFiltro.length >= 7 && mesesDisp.includes(fechaFiltro.slice(0, 7))) {
      picker.value = fechaFiltro.slice(0, 7);
    }
    targetYm = picker.value || mesesDisp[0] || '2026-11';
  }

  const [anioStr, mesStr] = targetYm.split('-');
  const anio = parseInt(anioStr, 10);
  const mesIdx = parseInt(mesStr, 10) - 1;
  document.getElementById('cal-titulo').textContent = `Calendario de Cotizaciones - ${MESES_ES[mesIdx] || mesStr} ${anio}`;
  document.getElementById('cal-dia-badge').textContent = fechaFiltro ? `Filtro activo: ${fechaFiltro}` : 'Vista: Periodo completo';

  const primerDia = new Date(anio, mesIdx, 1);
  const totalDias = new Date(anio, mesIdx + 1, 0).getDate();
  const offset = (primerDia.getDay() + 6) % 7;

  const diasMes = Object.values(calMap).filter(x => x.dia && x.dia.startsWith(targetYm));
  const maxUsd = Math.max(1, ...diasMes.map(x => Number(x.m_cot || 0)));

  const dowStats = Array.from({ length: 7 }, () => ({ dias: 0, cots: 0, usd: 0 }));
  let cells = [];
  for (let i = 0; i < offset; i++) {
    cells.push('<div class="min-h-[86px] rounded-lg bg-slate-50 border border-dashed border-slate-200"></div>');
  }

  for (let d = 1; d <= totalDias; d++) {
    const dStr = `${anioStr}-${mesStr}-${String(d).padStart(2, '0')}`;
    const info = calMap[dStr];
    const activo = fechaFiltro === dStr;
    const cots = info ? Number(info.cots || 0) : 0;
    const mCot = info ? Number(info.m_cot || 0) : 0;
    const peds = info ? Number(info.peds || 0) : 0;
    const conv = cots > 0 ? (peds / cots * 100) : 0;

    const dow = (new Date(anio, mesIdx, d).getDay() + 6) % 7;
    if (cots > 0) {
      dowStats[dow].dias += 1;
      dowStats[dow].cots += cots;
      dowStats[dow].usd += mCot;
    }

    const bg = activo
      ? 'bg-brand-teal text-white border-sky-900 ring-2 ring-sky-300'
      : _calHeatBg(mCot, maxUsd);

    const convBadgeCls = activo
      ? 'bg-white/20 text-white'
      : (conv >= 55 ? 'bg-emerald-100 text-emerald-800' : (conv >= 40 ? 'bg-amber-100 text-amber-800' : 'bg-rose-100 text-rose-800'));

    cells.push(`<button type="button" onclick="seleccionarDiaCalendario('${dStr}')" class="min-h-[86px] text-left rounded-lg border p-2 transition flex flex-col justify-between hover:shadow-sm ${bg}">
      <div class="flex items-center justify-between w-full">
        <span class="text-xs font-bold ${activo ? 'text-white' : 'text-slate-700'}">${d}</span>
        ${cots > 0 ? `<span class="text-[10px] font-bold px-1.5 py-0.5 rounded ${activo ? 'bg-white/20 text-white' : 'bg-brand-teal text-white'}">${fmtInt(cots)} cot</span>` : ''}
      </div>
      ${cots > 0 || peds > 0 ? `
      <div class="mt-1.5">
        <p class="text-xs font-bold ${activo ? 'text-white' : 'text-slate-900'}">${fmtUSD0(mCot)}</p>
        <div class="flex items-center justify-between gap-1 mt-0.5">
          <span class="text-[10px] ${activo ? 'text-sky-100' : 'text-emerald-700 font-semibold'}">${fmtInt(peds)} ped</span>
          ${cots > 0 ? `<span class="text-[9.5px] font-bold px-1.5 py-0.5 rounded ${convBadgeCls}">${conv.toFixed(0)}%</span>` : ''}
        </div>
      </div>` : `<p class="text-[10px] text-slate-300">Sin mov.</p>`}
    </button>`);
  }

  document.getElementById('cal-grid').innerHTML = cells.join('');
  _actualizarEncabezadosSemana(dowStats);
}

function _renderKpisOperativos(filasH, filasD, ejeCols, esModoMes) {
  const wrap = document.getElementById('cal-kpis-operativos');
  if (!wrap) return;

  const porHoraCots = {};
  const porHoraUsd = {};
  let amCots = 0, pmCots = 0, fueraHoraCots = 0, fueraHoraUsd = 0, totCots = 0, totPeds = 0, totFacs = 0;

  HORAS_LAB.forEach(h => { porHoraCots[h] = 0; porHoraUsd[h] = 0; });
  filasH.forEach(r => {
    totCots += Number(r.total_cots || 0);
    totPeds += Number(r.total_peds || 0);
    totFacs += Number(r.total_facs || 0);
    HORAS_LAB.forEach(h => {
      const p = r.horas[String(h)];
      if (!p) return;
      const c = Number(p[0] || 0), u = Number(p[1] || 0);
      porHoraCots[h] += c;
      porHoraUsd[h] += u;
      if (h <= 13) amCots += c; else pmCots += c;
      if (h >= 18) { fueraHoraCots += c; fueraHoraUsd += u; }
    });
  });

  let domCots = 0, domUsd = 0;
  const calMap = (lastData && lastData.calendario) || {};
  const fDiaAct = String(fechaFiltro || '').trim();
  const [fIni, fFin] = fDiaAct.includes('..') ? fDiaAct.split('..') : [fDiaAct, fDiaAct];
  Object.values(calMap).forEach(info => {
    if (!info || !info.dia) return;
    const dIso = String(info.dia);
    if (fDiaAct) {
      if (fDiaAct.includes('..')) {
        if (dIso < fIni || dIso > fFin) return;
      } else if (fDiaAct.length === 10) {
        if (dIso !== fDiaAct) return;
      } else if (!dIso.startsWith(fDiaAct)) {
        return;
      }
    }
    const dt = new Date(dIso + 'T00:00:00');
    if (dt.getDay() === 0) {
      domCots += Number(info.cots || 0);
      domUsd += Number(info.m_cot || 0);
    }
  });

  let horaPico = null, maxHoraCots = 0;
  HORAS_LAB.forEach(h => {
    if (porHoraCots[h] > maxHoraCots) {
      maxHoraCots = porHoraCots[h];
      horaPico = h;
    }
  });

  const totHorario = amCots + pmCots;
  const pctAm = totHorario > 0 ? (amCots / totHorario * 100) : 0;
  const pctPm = totHorario > 0 ? (pmCots / totHorario * 100) : 0;

  let diasHabiles = 1;
  if (fDiaAct && fDiaAct.includes('|')) {
    const [fIniR, fFinR] = fDiaAct.split('|');
    const colsR = ejeCols.filter(t => t >= fIniR && t <= fFinR && new Date(t + 'T00:00:00').getDay() !== 0);
    diasHabiles = Math.max(1, colsR.length);
  } else if (fDiaAct && fDiaAct.length === 10) {
    diasHabiles = 1;
  } else if (esModoMes) {
    diasHabiles = Math.max(1, ejeCols.length);
  } else {
    diasHabiles = Math.max(1, ejeCols.filter(t => new Date(t + 'T00:00:00').getDay() !== 0).length);
  }
  const personasAct = Math.max(1, filasH.filter(r => Number(r.total_cots || 0) > 0).length);
  const promPersonaDia = totCots / (diasHabiles * personasAct);
  const unitRitmo = (fDiaAct && fDiaAct.length === 10) ? 'cot/ase' : 'cot/dia';
  const convGlobal = totCots > 0 ? (totPeds / totCots * 100) : 0;
  const facGlobal = totPeds > 0 ? (totFacs / totPeds * 100) : 0;

  wrap.innerHTML = `
    <div class="bg-white rounded-xl border border-slate-200 p-3.5">
      <p class="text-[10px] font-bold uppercase tracking-wider text-slate-500">Hora Pico del Periodo</p>
      <div class="flex items-baseline justify-between mt-1">
        <p class="text-xl font-bold text-slate-900">${maxHoraCots > 0 && horaPico !== null ? String(horaPico).padStart(2, '0') + ':00 h' : 'Sin datos'}</p>
        <span class="text-xs font-bold text-brand-teal">${fmtInt(maxHoraCots)} cots</span>
      </div>
      <p class="text-[11px] text-slate-500 mt-1">Monto en franja: ${fmtUSD0(horaPico !== null ? (porHoraUsd[horaPico] || 0) : 0)}</p>
    </div>

    <div class="bg-white rounded-xl border border-slate-200 p-3.5">
      <p class="text-[10px] font-bold uppercase tracking-wider text-slate-500">Distribucion AM vs PM</p>
      <div class="flex items-baseline justify-between mt-1">
        <p class="text-sm font-bold text-slate-900">AM ${pctAm.toFixed(0)}% <span class="text-slate-400 font-normal">|</span> PM ${pctPm.toFixed(0)}%</p>
        <span class="text-[11px] text-slate-500">${fmtInt(amCots)} / ${fmtInt(pmCots)}</span>
      </div>
      <div class="w-full h-2 rounded-full bg-slate-100 overflow-hidden flex mt-2">
        <div style="width:${pctAm.toFixed(1)}%" class="bg-brand-teal h-full"></div>
        <div style="width:${pctPm.toFixed(1)}%" class="bg-sky-400 h-full"></div>
      </div>
      <p class="text-[10.5px] text-slate-400 mt-1">AM: 07h-13h | PM: 14h-20h</p>
    </div>

    <div class="bg-white rounded-xl border border-slate-200 p-3.5">
      <p class="text-[10px] font-bold uppercase tracking-wider text-slate-500">Fuera de Horario (&gt;=18h + Dom)</p>
      <div class="flex items-baseline justify-between mt-1">
        <p class="text-xl font-bold text-amber-700">${fmtInt(fueraHoraCots + domCots)} cots</p>
        <span class="text-xs font-semibold text-slate-600">${fmtUSD0(fueraHoraUsd + domUsd)}</span>
      </div>
      <p class="text-[11px] text-slate-500 mt-1">Post-18h: ${fmtInt(fueraHoraCots)} | Domingos: ${fmtInt(domCots)}</p>
    </div>

    <div class="bg-white rounded-xl border border-slate-200 p-3.5">
      <p class="text-[10px] font-bold uppercase tracking-wider text-slate-500">Ritmo y Cierre del Equipo</p>
      <div class="flex items-baseline justify-between mt-1">
        <p class="text-xl font-bold text-emerald-700">${promPersonaDia.toFixed(1)} <span class="text-xs font-semibold text-slate-500">${unitRitmo}</span></p>
        <span class="text-xs font-bold text-slate-700">Fac/Ped: ${facGlobal.toFixed(1)}%</span>
      </div>
      <p class="text-[11px] text-slate-500 mt-1">${fmtInt(totFacs)} facturados de ${fmtInt(totPeds)} peds (Conv ${convGlobal.toFixed(1)}%)</p>
    </div>
  `;
}

function _valCelda(p, met) {
  if (!p) return 0;
  const c = Number(p[0] || 0);
  const u = Number(p[1] || 0);
  const pd = Number(p[2] || 0);
  const fc = Number(p[3] || 0);
  if (met === 'cots') return c;
  if (met === 'usd') return u;
  if (met === 'peds') return pd;
  if (met === 'facs') return fc;
  return c > 0 ? (pd / c * 100) : 0;
}

function _fmtCelda(v, met) {
  if (v <= 0) return '-';
  if (met === 'cots' || met === 'peds' || met === 'facs') return fmtInt(v);
  if (met === 'usd') return fmtUSDk(v);
  return v.toFixed(0) + '%';
}

function renderMatricesCalendario() {
  if (!lastData) return;
  ensureCalUpgradeUI();
  if (calDim === 'fact_hora') {
    cargarFacturacionPorHora();
    return;
  }

  const q = (document.getElementById('cal-buscar-persona').value || '').toLowerCase().trim();
  const esAsesor = calDim === 'asesor';
  const esConv = calMetrica === 'conv';
  const labelDim = esAsesor ? 'Asesor Comercial' : 'Cotizador';
  const labelMetMap = {
    cots: 'Cant. Cotizaciones',
    usd: 'Monto USD',
    peds: 'Pedidos Totales',
    facs: 'Pedidos Facturados',
    conv: '% Conversion (Ped/Cot)'
  };
  const labelMet = labelMetMap[calMetrica] || 'Cant. Cotizaciones';

  // --- MATRIZ POR HORA ---
  document.getElementById('titulo-matriz-horas').textContent = `${labelMet} por Hora (07h - 20h) - ${labelDim}`;
  let baseH = ((esAsesor ? lastData.matriz_horas_asesor : lastData.matriz_horas_usuario) || []).slice();
  if (esAsesor && Array.isArray(lastData.resumen_asesores)) {
    const vistosH = new Set(baseH.map(r => String(r.label || '').trim().toUpperCase()));
    lastData.resumen_asesores.forEach(a => {
      const est = String(a.Estado_Asesor || '').trim().toUpperCase();
      if (est === 'INACTIVO') return;
      const nom = String(a.Asesor || '').trim();
      if (!nom) return;
      const key = nom.toUpperCase();
      if (vistosH.has(key)) return;
      vistosH.add(key);
      baseH.push({
        id: String(a.Cod_Asesor_Norm || nom).trim(),
        label: nom,
        sub: String(a.Zona || a.Ubi || '').trim(),
        horas: {},
        total_cots: 0,
        total_usd: 0,
        total_peds: 0,
        total_facs: 0,
        reasig_recib_peds: Number(a.Reasig_Recib_Peds || 0),
        reasig_recib_usd: Number(a.Reasig_Recib_USD || 0),
        reasig_recib_det: String(a.Reasig_Recib_Detalle || ''),
        reasig_ced_peds: Number(a.Reasig_Ced_Peds || 0),
        reasig_ced_usd: Number(a.Reasig_Ced_USD || 0),
        reasig_ced_det: String(a.Reasig_Ced_Detalle || '')
      });
    });
  }
  const filasH = baseH
    .filter(r => !q || `${r.label} ${r.id} ${r.sub}`.toLowerCase().includes(q));

  let maxH = 0;
  const totColH = {};
  HORAS_LAB.forEach(h => { totColH[h] = { c: 0, u: 0, p: 0, f: 0 }; });
  const factUsdMap = {};
  if (esAsesor) {
    const aseRows = Array.isArray(lastData.resumen_asesores) ? lastData.resumen_asesores : [];
    const usaOfCal = aseRows.some(a => Math.abs(Number(a.Oficial_Venta_Neta_USD || 0)) > 0.01);
    aseRows.forEach(a => {
      const valF = usaOfCal ? Number(a.Oficial_Venta_Neta_USD || 0) : Number(a.Neto_Post_NC_USD || 0);
      const codK = String(a.Cod_Asesor_Norm || '').trim();
      const nomK = String(a.Asesor || '').trim().toUpperCase();
      if (codK) factUsdMap[codK] = valF;
      if (nomK) factUsdMap[nomK] = valF;
    });
  } else {
    const usrRows = Array.isArray(lastData.resumen_usuarios) ? lastData.resumen_usuarios : [];
    usrRows.forEach(u => {
      const valF = Number(u.Neto_Post_NC_USD ?? u.Monto_Facturado_USD ?? 0);
      const idK = String(u.Usuario_Creador || '').trim().toUpperCase();
      if (idK) factUsdMap[idK] = valF;
    });
  }
  const getFactUsdRow = r => {
    const kId = String(r.id || '').trim();
    const kIdUp = kId.toUpperCase();
    const kLbl = String(r.label || '').trim().toUpperCase();
    if (Object.prototype.hasOwnProperty.call(factUsdMap, kId)) return factUsdMap[kId];
    if (Object.prototype.hasOwnProperty.call(factUsdMap, kIdUp)) return factUsdMap[kIdUp];
    if (Object.prototype.hasOwnProperty.call(factUsdMap, kLbl)) return factUsdMap[kLbl];
    return 0;
  };

  let sumCotsH = 0, sumUsdH = 0, sumFactUsdH = 0, sumPedsH = 0, sumFacsH = 0;

  filasH.forEach(r => {
    sumCotsH += Number(r.total_cots || 0);
    sumUsdH += Number(r.total_usd || 0);
    sumFactUsdH += getFactUsdRow(r);
    sumPedsH += Number(r.total_peds || 0);
    sumFacsH += Number(r.total_facs || 0);
    HORAS_LAB.forEach(h => {
      const p = r.horas[String(h)];
      if (p) {
        totColH[h].c += Number(p[0] || 0);
        totColH[h].u += Number(p[1] || 0);
        totColH[h].p += Number(p[2] || 0);
        totColH[h].f += Number(p[3] || 0);
        const v = _valCelda(p, calMetrica);
        if (v > maxH) maxH = v;
      }
    });
  });

  document.getElementById('thead-matriz-horas').innerHTML = `<tr>
    <th class="px-2.5 py-2 min-w-[180px] sticky left-0 bg-brand-dark z-20">${labelDim}</th>
    ${HORAS_LAB.map(h => `<th class="p-1.5 text-center">${String(h).padStart(2, '0')}h</th>`).join('')}
    <th class="px-2.5 py-2 text-right bg-slate-950">Cots</th>
    <th class="px-2.5 py-2 text-right bg-slate-950">Peds</th>
    <th class="px-2.5 py-2 text-right bg-slate-950">Facs</th>
    <th class="px-2.5 py-2 text-right bg-slate-950">Fac%</th>
    <th class="px-2.5 py-2 text-right bg-slate-950">Conv%</th>
    <th class="px-2.5 py-2 text-right bg-slate-950 whitespace-nowrap">Cotiz. USD</th>
    <th class="px-2.5 py-2 text-right bg-slate-950 whitespace-nowrap">Fact. USD</th>
  </tr>`;

  const rowsH = [];
  _ordenarYAgruparFilasCal(filasH, esAsesor).forEach(grp => {
    if (grp.zona) {
      rowsH.push(`<tr class="bg-slate-200/90 text-slate-800 text-[11px] font-bold uppercase tracking-wide border-y border-slate-300">
        <td colspan="${HORAS_LAB.length + 8}" class="px-2.5 py-1.5 sticky left-0 bg-slate-200/90">ZONA ${escHtml(grp.zona)} (${grp.items.length})</td>
      </tr>`);
    }
    grp.items.forEach(r => {
      const attr = esAsesor
        ? `data-val="${escHtml(r.label)}" onclick="seleccionarAsesor(this.dataset.val)"`
        : `data-val="${escHtml(r.id)}" onclick="seleccionarUsuario(this.dataset.val)"`;
      const rCots = Number(r.total_cots || 0);
      const rPeds = Number(r.total_peds || 0);
      const rFacs = Number(r.total_facs || 0);
      const rRecib = esAsesor ? Number(r.reasig_recib_peds || 0) : 0;
      const rCed = esAsesor ? Number(r.reasig_ced_peds || 0) : 0;
      const rRecibDet = String(r.reasig_recib_det || '');
      const rCedDet = String(r.reasig_ced_det || '');
      const rConvBruto = rCots > 0 ? (rPeds / rCots * 100) : 0;
      const pedsConvReal = Math.max(0, rPeds - rRecib + rCed);
      const rConv = rCots > 0 ? (pedsConvReal / rCots * 100) : 0;
      const rFacPct = rPeds > 0 ? (rFacs / rPeds * 100) : 0;

      const tagCedH = rCed > 0
        ? `<span title="Incluido en Cots | Cotizaciones cerradas por otro asesor: ${rCed} (${fmtUSD0(r.reasig_ced_usd || 0)}) hacia ${escHtml(rCedDet)}" class="block text-[9px] font-semibold text-indigo-700">(${fmtInt(rCed)} ced.)</span>`
        : '';
      const tagRecH = rRecib > 0
        ? `<span title="Incluido en Peds | Pedidos recibidos por reasignacion: ${rRecib} (${fmtUSD0(r.reasig_recib_usd || 0)}) de ${escHtml(rRecibDet)}" class="block text-[9px] font-semibold text-amber-700">(${fmtInt(rRecib)} reasig.)</span>`
        : '';
      const rFactUsd = getFactUsdRow(r);
      const tieneAjusteConv = (rRecib > 0 || rCed > 0);
      const tipConvH = tieneAjusteConv
        ? `title="Conv. ajustada por reasignacion: ${rConv.toFixed(0)}% | Bruto (Ped/Cot): ${rConvBruto.toFixed(0)}%"`
        : '';

      rowsH.push(`<tr ${attr} class="cal-row-hover cursor-pointer border-b border-slate-100">
        <td class="px-2.5 py-1.5 font-medium text-brand-teal sticky left-0 bg-white border-r whitespace-nowrap">${escHtml(r.label)}</td>
        ${HORAS_LAB.map(h => {
          const p = r.horas[String(h)];
          const v = _valCelda(p, calMetrica);
          return `<td class="p-1.5 text-center border-l border-slate-100 ${heatClass(v, maxH, esConv)}">${_fmtCelda(v, calMetrica)}</td>`;
        }).join('')}
        <td class="px-2.5 py-1.5 text-right font-bold bg-slate-50 leading-tight">${fmtInt(rCots)}${tagCedH}</td>
        <td class="px-2.5 py-1.5 text-right font-semibold text-brand-teal bg-slate-50 leading-tight">${fmtInt(rPeds)}${tagRecH}</td>
        <td class="px-2.5 py-1.5 text-right font-bold text-emerald-700 bg-slate-50">${fmtInt(rFacs)}</td>
        <td class="px-2.5 py-1.5 text-right font-semibold text-emerald-700 bg-slate-50">${rFacPct.toFixed(0)}%</td>
        <td ${tipConvH} class="px-2.5 py-1.5 text-right font-semibold ${tieneAjusteConv ? 'text-indigo-700' : 'text-slate-700'} bg-slate-50">${rConv.toFixed(0)}%${tieneAjusteConv ? '*' : ''}</td>
        <td class="px-2.5 py-1.5 text-right font-bold bg-slate-50 whitespace-nowrap">${fmtUSD0(r.total_usd)}</td>
        <td class="px-2.5 py-1.5 text-right font-bold ${rFactUsd > 0 ? 'text-emerald-700' : 'text-slate-400'} bg-slate-50 whitespace-nowrap">${fmtUSD0(rFactUsd)}</td>
      </tr>`);
    });
  });

  if (filasH.length > 0) {
    const convTotH = sumCotsH > 0 ? (sumPedsH / sumCotsH * 100) : 0;
    const facTotH = sumPedsH > 0 ? (sumFacsH / sumPedsH * 100) : 0;
    const totalBasePart = calMetrica === 'usd'
      ? Math.max(1, HORAS_LAB.reduce((s, h) => s + totColH[h].u, 0))
      : Math.max(1, HORAS_LAB.reduce((s, h) => s + (calMetrica === 'peds' ? totColH[h].p : (calMetrica === 'facs' ? totColH[h].f : totColH[h].c)), 0));

    rowsH.push(`<tr class="bg-slate-900 text-white font-bold">
      <td class="px-2.5 py-2 sticky left-0 bg-slate-900 border-r border-slate-700 whitespace-nowrap">TOTAL EQUIPO (${filasH.length})</td>
      ${HORAS_LAB.map(h => {
        const t = totColH[h];
        const v = _valCelda([t.c, t.u, t.p, t.f], calMetrica);
        return `<td class="p-1.5 text-center border-l border-slate-800">${_fmtCelda(v, calMetrica)}</td>`;
      }).join('')}
      <td class="px-2.5 py-2 text-right">${fmtInt(sumCotsH)}</td>
      <td class="px-2.5 py-2 text-right text-sky-300">${fmtInt(sumPedsH)}</td>
      <td class="px-2.5 py-2 text-right text-emerald-300">${fmtInt(sumFacsH)}</td>
      <td class="px-2.5 py-2 text-right text-emerald-300">${facTotH.toFixed(1)}%</td>
      <td class="px-2.5 py-2 text-right">${convTotH.toFixed(1)}%</td>
      <td class="px-2.5 py-2 text-right whitespace-nowrap">${fmtUSD0(sumUsdH)}</td>
      <td class="px-2.5 py-2 text-right text-emerald-300 whitespace-nowrap">${fmtUSD0(sumFactUsdH)}</td>
    </tr>`);

    rowsH.push(`<tr class="bg-slate-100 text-slate-600 text-[10.5px] font-semibold">
      <td class="px-2.5 py-1.5 sticky left-0 bg-slate-100 border-r whitespace-nowrap">% Participacion por Hora</td>
      ${HORAS_LAB.map(h => {
        const t = totColH[h];
        const num = calMetrica === 'usd' ? t.u : (calMetrica === 'peds' ? t.p : (calMetrica === 'facs' ? t.f : t.c));
        const pct = (num / totalBasePart * 100);
        return `<td class="p-1.5 text-center border-l border-slate-200">${pct > 0 ? pct.toFixed(1) + '%' : '-'}</td>`;
      }).join('')}
      <td colspan="7" class="px-2.5 py-1.5 text-right text-slate-500">100.0% en jornada 07h-20h</td>
    </tr>`);

    if (esAsesor) {
      rowsH.push(`<tr class="bg-white text-[10px] text-slate-500 border-t border-slate-200">
        <td colspan="${HORAS_LAB.length + 8}" class="px-2.5 py-1.5">
          Nota: <strong class="text-amber-700">(N reasig.)</strong> ya esta incluido en Peds &middot; <strong class="text-indigo-700">(N ced.)</strong> ya esta incluido en Cots &middot; <strong class="text-indigo-700">*</strong> Conv% ajustada por apoyo entre asesores &middot; <strong>Fact. USD</strong> refleja Facturado Neto oficial.
        </td>
      </tr>`);
    }
  }

  document.getElementById('tbody-matriz-horas').innerHTML = rowsH.join('') || '<tr><td colspan="22" class="p-4 text-center text-slate-500">Sin cotizaciones.</td></tr>';

  // --- MATRIZ POR DIA / MES ---
  const rawT = (esAsesor ? lastData.matriz_tiempo_asesor : lastData.matriz_tiempo_usuario) || { modo: 'dia', eje: [], filas: [] };
  const esModoMes = rawT.modo === 'mes';
  const ejeCols = rawT.eje || [];
  document.getElementById('titulo-matriz-dias').textContent = `${labelMet} por ${esModoMes ? 'Mes' : 'Dia'} - ${labelDim}`;

  const filasD = (rawT.filas || []).filter(r => !q || `${r.label} ${r.id} ${r.sub}`.toLowerCase().includes(q));
  let maxD = 0;
  const totColD = {};
  ejeCols.forEach(t => { totColD[t] = { c: 0, u: 0, p: 0, f: 0 }; });
  let sumCotsD = 0, sumUsdD = 0, sumPedsD = 0, sumFacsD = 0;

  filasD.forEach(r => {
    sumCotsD += Number(r.total_cots || 0);
    sumUsdD += Number(r.total_usd || 0);
    sumPedsD += Number(r.total_peds || 0);
    sumFacsD += Number(r.total_facs || 0);
    ejeCols.forEach(t => {
      const p = r.celdas[t];
      if (p) {
        totColD[t].c += Number(p[0] || 0);
        totColD[t].u += Number(p[1] || 0);
        totColD[t].p += Number(p[2] || 0);
        totColD[t].f += Number(p[3] || 0);
        const v = _valCelda(p, calMetrica);
        if (v > maxD) maxD = v;
      }
    });
  });

  if (!esModoMes && ejeCols.length) {
    const diasNom = ['Dom', 'Lun', 'Mar', 'Mie', 'Jue', 'Vie', 'Sab'];
    const gruposSem = [];
    ejeCols.forEach(t => {
      const parts = String(t).split('-');
      const y = parseInt(parts[0], 10), m = parseInt(parts[1], 10), d = parseInt(parts[2], 10);
      const dt = new Date(y, m - 1, d);
      const dow = dt.getDay();
      const firstDow = new Date(y, m - 1, 1).getDay();
      const offsetLun = firstDow === 0 ? 6 : firstDow - 1;
      const semNum = Math.floor((d + offsetLun - 1) / 7) + 1;
      const semKey = `Sem ${semNum}`;
      const ult = gruposSem[gruposSem.length - 1];
      if (ult && ult.label === semKey) ult.span += 1;
      else gruposSem.push({ label: semKey, span: 1 });
    });

    const rowSem = `<tr class="border-b border-slate-700/80">
      <th rowspan="2" class="px-2.5 py-2 min-w-[180px] sticky left-0 bg-brand-dark z-20 align-bottom">${labelDim}</th>
      ${gruposSem.map((g, idx) => `<th colspan="${g.span}" class="px-1 py-1 text-center text-[10px] font-bold tracking-wide uppercase ${idx % 2 === 0 ? 'bg-slate-800 text-sky-200' : 'bg-slate-900 text-slate-300'} border-l border-slate-700/70">${g.label}</th>`).join('')}
      <th rowspan="2" class="px-2.5 py-2 text-right bg-slate-950 align-bottom">Cots</th>
      <th rowspan="2" class="px-2.5 py-2 text-right bg-slate-950 align-bottom">Peds</th>
      <th rowspan="2" class="px-2.5 py-2 text-right bg-slate-950 align-bottom">Facs</th>
      <th rowspan="2" class="px-2.5 py-2 text-right bg-slate-950 align-bottom">Fac%</th>
      <th rowspan="2" class="px-2.5 py-2 text-right bg-slate-950 align-bottom">Conv%</th>
      <th rowspan="2" class="px-2.5 py-2 text-right bg-slate-950 align-bottom">USD</th>
    </tr>`;

    const rowDias = `<tr>
      ${ejeCols.map(t => {
        const parts = String(t).split('-');
        const dt = new Date(parseInt(parts[0], 10), parseInt(parts[1], 10) - 1, parseInt(parts[2], 10));
        const dow = dt.getDay();
        const nom = diasNom[dow] || '';
        const num = parts[2] || t.slice(8, 10);
        const esDom = dow === 0;
        const esLun = dow === 1;
        return `<th onclick="seleccionarDiaCalendario('${t}')" class="px-1 py-1.5 text-center cursor-pointer hover:bg-brand-teal leading-tight ${esLun ? 'border-l border-slate-700/70' : ''} ${fechaFiltro === t ? 'bg-brand-teal' : ''}">
          <div class="text-[9px] font-semibold ${esDom ? 'text-rose-300' : 'text-slate-300'}">${nom}</div>
          <div class="text-[11px] font-bold">${num}</div>
        </th>`;
      }).join('')}
    </tr>`;

    document.getElementById('thead-matriz-dias').innerHTML = rowSem + rowDias;
  } else {
    document.getElementById('thead-matriz-dias').innerHTML = `<tr>
      <th class="px-2.5 py-2 min-w-[180px] sticky left-0 bg-brand-dark z-20">${labelDim}</th>
      ${ejeCols.map(t => `<th onclick="seleccionarDiaCalendario('${t}')" class="p-1.5 text-center cursor-pointer hover:bg-brand-teal ${fechaFiltro === t ? 'bg-brand-teal' : ''}">${t}</th>`).join('')}
      <th class="px-2.5 py-2 text-right bg-slate-950">Cots</th>
      <th class="px-2.5 py-2 text-right bg-slate-950">Peds</th>
      <th class="px-2.5 py-2 text-right bg-slate-950">Facs</th>
      <th class="px-2.5 py-2 text-right bg-slate-950">Fac%</th>
      <th class="px-2.5 py-2 text-right bg-slate-950">Conv%</th>
      <th class="px-2.5 py-2 text-right bg-slate-950">USD</th>
    </tr>`;
  }

  const rowsD = [];
  _ordenarYAgruparFilasCal(filasD, esAsesor).forEach(grp => {
    if (grp.zona) {
      rowsD.push(`<tr class="bg-slate-200/90 text-slate-800 text-[11px] font-bold uppercase tracking-wide border-y border-slate-300">
        <td colspan="${ejeCols.length + 7}" class="px-2.5 py-1.5 sticky left-0 bg-slate-200/90">ZONA ${escHtml(grp.zona)} (${grp.items.length})</td>
      </tr>`);
    }
    grp.items.forEach(r => {
      const attr = esAsesor
        ? `data-val="${escHtml(r.label)}" onclick="seleccionarAsesor(this.dataset.val)"`
        : `data-val="${escHtml(r.id)}" onclick="seleccionarUsuario(this.dataset.val)"`;
      const rPeds = Number(r.total_peds || 0);
      const rFacs = Number(r.total_facs || 0);
      const rConv = Number(r.total_cots || 0) > 0 ? (rPeds / Number(r.total_cots) * 100) : 0;
      const rFacPct = rPeds > 0 ? (rFacs / rPeds * 100) : 0;
      rowsD.push(`<tr ${attr} class="cal-row-hover cursor-pointer border-b border-slate-100">
      <td class="px-2.5 py-1.5 font-medium text-brand-teal sticky left-0 bg-white border-r whitespace-nowrap">${escHtml(r.label)}</td>
      ${ejeCols.map(t => {
        const p = r.celdas[t];
        const v = _valCelda(p, calMetrica);
        const esDiaHabilSinMov = !esModoMes && v <= 0 && (new Date(t + 'T00:00:00').getDay() !== 0) && (totColD[t].c >= 20);
        const cls = v > 0
          ? heatClass(v, maxD, esConv)
          : (esDiaHabilSinMov ? 'bg-amber-50/50 text-amber-300' : 'text-slate-300');
        return `<td class="p-1.5 text-center border-l border-slate-100 ${cls}">${_fmtCelda(v, calMetrica)}</td>`;
      }).join('')}
      <td class="px-2.5 py-1.5 text-right font-bold bg-slate-50">${fmtInt(r.total_cots)}</td>
      <td class="px-2.5 py-1.5 text-right font-semibold text-brand-teal bg-slate-50">${fmtInt(rPeds)}</td>
      <td class="px-2.5 py-1.5 text-right font-bold text-emerald-700 bg-slate-50">${fmtInt(rFacs)}</td>
      <td class="px-2.5 py-1.5 text-right font-semibold text-emerald-700 bg-slate-50">${rFacPct.toFixed(0)}%</td>
      <td class="px-2.5 py-1.5 text-right font-semibold text-slate-700 bg-slate-50">${rConv.toFixed(0)}%</td>
      <td class="px-2.5 py-1.5 text-right font-bold bg-slate-50">${fmtUSD0(r.total_usd)}</td>
      </tr>`);
    });
  });

  if (filasD.length > 0) {
    const convTotD = sumCotsD > 0 ? (sumPedsD / sumCotsD * 100) : 0;
    const facTotD = sumPedsD > 0 ? (sumFacsD / sumPedsD * 100) : 0;
    rowsD.push(`<tr class="bg-slate-900 text-white font-bold">
      <td class="px-2.5 py-2 sticky left-0 bg-slate-900 border-r border-slate-700 whitespace-nowrap">TOTAL EQUIPO (${filasD.length})</td>
      ${ejeCols.map(t => {
        const tc = totColD[t];
        const v = _valCelda([tc.c, tc.u, tc.p, tc.f], calMetrica);
        return `<td class="p-1.5 text-center border-l border-slate-800">${_fmtCelda(v, calMetrica)}</td>`;
      }).join('')}
      <td class="px-2.5 py-2 text-right">${fmtInt(sumCotsD)}</td>
      <td class="px-2.5 py-2 text-right text-sky-300">${fmtInt(sumPedsD)}</td>
      <td class="px-2.5 py-2 text-right text-emerald-300">${fmtInt(sumFacsD)}</td>
      <td class="px-2.5 py-2 text-right text-emerald-300">${facTotD.toFixed(1)}%</td>
      <td class="px-2.5 py-2 text-right">${convTotD.toFixed(1)}%</td>
      <td class="px-2.5 py-2 text-right">${fmtUSD0(sumUsdD)}</td>
    </tr>`);
  }

  document.getElementById('tbody-matriz-dias').innerHTML = rowsD.join('') || `<tr><td colspan="${ejeCols.length + 7}" class="p-4 text-center text-slate-500">Sin cotizaciones.</td></tr>`;

  _renderKpisOperativos(filasH, filasD, ejeCols, esModoMes);
}
