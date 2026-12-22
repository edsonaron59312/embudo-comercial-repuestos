let _almLastData = null;
let _almModoVista = 'yoy';

// Estado de Facturacion Almacen (USD)
let _almFacLista = [];
let _almFacPage = 1;
let _almFacTotalPages = 1;
let _almFacTotalDocs = 0;
let _almFacSeleccionada = null;
let _almFacAbort = null;
let _almFacDebounce = null;
let _almFacInitDone = false;
let _almFacMaxFecha = '';

function _almFmtCant(v) {
  const n = Number(v || 0);
  if (Number.isInteger(n)) return fmtInt(n);
  return new Intl.NumberFormat('en-US', { minimumFractionDigits: 0, maximumFractionDigits: 2 }).format(n);
}

function _almFmtVarPct(v) {
  if (v === null || v === undefined || Number.isNaN(Number(v))) {
    return '<span class="text-slate-400">-</span>';
  }
  const n = Number(v);
  const cls = n >= 0 ? 'text-emerald-700 bg-emerald-50 border-emerald-200' : 'text-rose-700 bg-rose-50 border-rose-200';
  return `<span class="inline-flex items-center px-2 py-0.5 rounded border text-[11px] font-bold tabular-nums ${cls}">${n >= 0 ? '+' : ''}${n.toFixed(1)}%</span>`;
}

function _almFmtDeltaUsd(v) {
  const n = Number(v || 0);
  const cls = n >= 0 ? 'text-emerald-700' : 'text-rose-700';
  return `<span class="font-semibold tabular-nums ${cls}">${n >= 0 ? '+' : '-'}${fmtUSD0(Math.abs(n))}</span>`;
}

function _almBadgeSit(sit) {
  const s = String(sit || '').toUpperCase();
  if (s === 'CRECIENDO') return '<span class="px-2 py-0.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-700 text-[10.5px] font-bold">Creciendo</span>';
  if (s === 'NUEVO_2026') return '<span class="px-2 py-0.5 rounded bg-sky-50 border border-sky-200 text-sky-700 text-[10.5px] font-bold">Nuevo 2026</span>';
  if (s === 'SIN_VENTA_2026') return '<span class="px-2 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-600 text-[10.5px] font-bold">Sin venta 26</span>';
  return '<span class="px-2 py-0.5 rounded bg-amber-50 border border-amber-200 text-amber-800 text-[10.5px] font-bold">Por debajo</span>';
}

function _almBadgeTipoComp(tipo) {
  const t = String(tipo || 'FA').trim().toUpperCase();
  if (t === 'NC') return '<span class="px-1.5 py-0.5 rounded bg-rose-50 border border-rose-200 text-rose-700 text-[10px] font-extrabold">NC</span>';
  if (t === 'BV') return '<span class="px-1.5 py-0.5 rounded bg-indigo-50 border border-indigo-200 text-indigo-700 text-[10px] font-extrabold">BV</span>';
  return '<span class="px-1.5 py-0.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-800 text-[10px] font-extrabold">FA</span>';
}

function _sincronizarNavAlmacenSidebar() {
  const navDash = document.getElementById('nav-almacen-dashboard');
  const navEvo = document.getElementById('nav-almacen');
  const navFac = document.getElementById('nav-almacen-facturas');
  const enAlmacen = (typeof vistaActual !== 'undefined' && vistaActual === 'almacen');
  if (!enAlmacen) return;

  const clsAct = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition bg-brand-teal text-white';
  const clsInact = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800 hover:text-white';
  const esDash = (_almModoVista === 'indicadores');
  const esFac = (_almModoVista === 'facturas');

  if (navDash && !navDash.classList.contains('hidden') && navDash.style.display !== 'none') {
    navDash.className = esDash ? clsAct : clsInact;
  }
  if (navEvo && !navEvo.classList.contains('hidden') && navEvo.style.display !== 'none') {
    navEvo.className = (!esFac && !esDash) ? clsAct : clsInact;
  }
  if (navFac && !navFac.classList.contains('hidden') && navFac.style.display !== 'none') {
    navFac.className = esFac ? clsAct : clsInact;
  }
}

function irAEvolutivoAlmacen() {
  if (_almModoVista === 'facturas') _almModoVista = 'yoy';
  if (typeof cambiarVista === 'function') cambiarVista('almacen');
  cambiarModoVistaAlmacen(_almModoVista);
}

function irAFacturacionAlmacen() {
  _almModoVista = 'facturas';
  if (typeof cambiarVista === 'function') cambiarVista('almacen');
  cambiarModoVistaAlmacen('facturas');
}

function cambiarModoVistaAlmacen(modo) {
  if (modo === 'zonas26') _almModoVista = 'zonas26';
  else if (modo === 'facturas') _almModoVista = 'facturas';
  else if (modo === 'indicadores') _almModoVista = 'indicadores';
  else _almModoVista = 'yoy';

  const clsOn = 'px-2.5 py-1 rounded-md text-xs font-bold bg-slate-900 text-white shadow-xs transition';
  const clsOff = 'px-2.5 py-1 rounded-md text-xs font-bold text-slate-600 hover:text-slate-900 transition';
  const btnYoy = document.getElementById('alm-tab-yoy');
  const btnZ26 = document.getElementById('alm-tab-zonas26');
  const btnFac = document.getElementById('alm-tab-facturas');
  const btnInd = document.getElementById('alm-tab-indicadores');
  if (btnYoy) btnYoy.className = (_almModoVista === 'yoy') ? clsOn : clsOff;
  if (btnZ26) btnZ26.className = (_almModoVista === 'zonas26') ? clsOn : clsOff;
  if (btnFac) btnFac.className = (_almModoVista === 'facturas') ? clsOn : clsOff;
  if (btnInd) btnInd.className = (_almModoVista === 'indicadores') ? clsOn : clsOff;

  const esFac = (_almModoVista === 'facturas');
  const esInd = (_almModoVista === 'indicadores');
  const ctrlEvo = document.getElementById('alm-ctrl-evolutivo');
  const kpisEvo = document.getElementById('alm-kpis-evolutivo');
  const kpisFac = document.getElementById('alm-kpis-facturas');
  if (ctrlEvo) ctrlEvo.classList.toggle('hidden', esFac || esInd);
  if (kpisEvo) kpisEvo.classList.toggle('hidden', esFac || esInd);
  if (kpisFac) kpisFac.classList.toggle('hidden', !esFac);

  ['alm-sec-chart-yoy', 'alm-sec-sedes-yoy', 'alm-sec-asesores-yoy'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.classList.toggle('hidden', _almModoVista !== 'yoy');
  });
  const secMat = document.getElementById('alm-sec-matriz-zonas');
  if (secMat) secMat.classList.toggle('hidden', _almModoVista !== 'zonas26');
  const secFac = document.getElementById('alm-sec-facturacion');
  if (secFac) secFac.classList.toggle('hidden', !esFac);
  const secInd = document.getElementById('alm-sec-indicadores');
  if (secInd) secInd.classList.toggle('hidden', !esInd);

  const hMain = document.getElementById('alm-main-heading');
  const subT = document.getElementById('alm-subtitulo');
  const badgeC = document.getElementById('alm-badge-corte');
  const pageT = document.getElementById('page-title');

  if (esFac) {
    if (hMain) hMain.textContent = 'Facturacion Almacen — Comprobantes y Detalle de Items (USD)';
    if (subT) subT.textContent = 'Consulta cada factura emitida en dolares (USD): cliente, cantidad despachada por repuesto, Valor Venta USD, IGV y Total.';
    if (badgeC) {
      badgeC.textContent = '100% Dolares (USD)';
      badgeC.className = 'px-2 py-0.5 rounded-full text-[10px] font-bold bg-sky-100 text-sky-800';
    }
    if (pageT) pageT.textContent = 'Facturacion Almacen — Nivel Comprobante e Items (USD)';
    cargarFacturasAlmacen(false);
  } else if (esInd) {
    if (hMain) hMain.textContent = 'Dashboard de Almacén — Facturación, Documentos y Zonas';
    if (subT) subT.textContent = 'Resumen ejecutivo rápido: ventas netas (USD), facturas emitidas, notas de crédito y participación por zona.';
    if (badgeC) {
      badgeC.textContent = 'Dashboard';
      badgeC.className = 'px-2 py-0.5 rounded-full text-[10px] font-bold bg-blue-100 text-blue-800';
    }
    if (pageT) pageT.textContent = 'Dashboard de Almacén';
    cargarIndicadoresAlmacen();
  } else {
    if (hMain) hMain.textContent = 'Evolutivo de Ventas Almacen (2025 vs. 2026)';
    if (subT) subT.textContent = 'Comparativo interanual de ventas netas por asesor y por sede (anio actual vs. anio pasado).';
    if (badgeC) badgeC.className = 'px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-100 text-emerald-800';
    if (pageT) pageT.textContent = 'Evolutivo de Ventas Almacen (2025 vs 2026)';
    if (!_almLastData) cargarVistaAlmacen(true);
    else if (_almModoVista === 'zonas26') renderMatrizZonas2026();
    else renderVistaAlmacen();
  }

  _sincronizarNavAlmacenSidebar();
}

function renderMatrizZonas2026() {
  const tb = document.getElementById('alm-tbody-matriz-zonas');
  const tf = document.getElementById('alm-tfoot-matriz-zonas');
  if (!tb || !tf || !_almLastData) return;

  const mat = _almLastData.matriz_zonas_2026 || {};
  const zonas = mat.zonas || [];
  const totGen = mat.total_general || { meses: Array(12).fill(0), total_2026: 0 };

  if (!zonas.length) {
    tb.innerHTML = '<tr><td colspan="14" class="px-4 py-8 text-center text-slate-400">Sin ventas 2026 para mostrar.</td></tr>';
    tf.innerHTML = '';
    return;
  }

  const fmtM = (v) => {
    const n = Number(v || 0);
    return Math.abs(n) < 0.01 ? '<span class="text-slate-300">-</span>' : fmtUSD0(n);
  };

  let html = '';
  zonas.forEach(z => {
    html += `<tr class="bg-slate-100/90 border-t border-slate-300 font-extrabold text-slate-900">
      <td class="px-3.5 py-2.5 sticky left-0 bg-slate-100 z-10 whitespace-nowrap">ZONA ${escHtml(z.zona)}</td>
      ${(z.meses || []).map(v => `<td class="px-2.5 py-2.5 text-right tabular-nums">${fmtM(v)}</td>`).join('')}
      <td class="px-3.5 py-2.5 text-right tabular-nums bg-sky-100/80 text-brand-dark font-extrabold">${fmtUSD0(z.total_2026)}</td>
    </tr>`;
    (z.sedes || []).forEach(sd => {
      html += `<tr onclick="abrirDetalleSedeAlmacen('${escHtml(sd.sede)}')" class="cursor-pointer hover:bg-sky-50/70 transition">
        <td class="px-3.5 py-2 pl-7 sticky left-0 bg-white z-10 text-slate-700 font-semibold whitespace-nowrap">${escHtml(sd.sede)}</td>
        ${(sd.meses || []).map(v => `<td class="px-2.5 py-2 text-right tabular-nums text-slate-600">${fmtM(v)}</td>`).join('')}
        <td class="px-3.5 py-2 text-right tabular-nums font-bold text-slate-900 bg-slate-50/80">${fmtUSD0(sd.total_2026)}</td>
      </tr>`;
    });
  });
  tb.innerHTML = html;

  tf.innerHTML = `<tr>
    <td class="px-3.5 py-3 sticky left-0 bg-sky-50 z-10 whitespace-nowrap">TOTAL GENERAL 2026</td>
    ${(totGen.meses || []).map(v => `<td class="px-2.5 py-3 text-right tabular-nums">${fmtUSD0(v)}</td>`).join('')}
    <td class="px-3.5 py-3 text-right tabular-nums bg-brand-dark text-white font-extrabold">${fmtUSD0(totGen.total_2026)}</td>
  </tr>`;
}

async function cargarVistaAlmacen(forzar = false) {
  const el = document.getElementById('vista-almacen');
  if (!el || el.classList.contains('hidden')) return;
  _sincronizarNavAlmacenSidebar();

  if (_almModoVista === 'facturas') {
    return cargarFacturasAlmacen(forzar);
  }

  if (_almLastData && !forzar) {
    renderVistaAlmacen();
    return;
  }

  const modoCorte = document.getElementById('alm-f-corte')?.value || 'comparable';
  const mesFoco = document.getElementById('alm-f-mes')?.value || '0';
  const canal = document.getElementById('alm-f-canal')?.value || 'mostrador';
  const qs = new URLSearchParams({
    modo_corte: modoCorte,
    mes_foco: mesFoco,
    canal,
    reglas: (typeof aplicarReglas !== 'undefined' && !aplicarReglas) ? '0' : '1',
  });

  const tbSedes = document.getElementById('alm-tbody-sedes');
  const tbAse = document.getElementById('alm-tbody-asesores');
  if (tbSedes) tbSedes.innerHTML = '<tr><td colspan="6" class="px-4 py-8 text-center text-slate-400">Cargando evolutivo por sede...</td></tr>';
  if (tbAse) tbAse.innerHTML = '<tr><td colspan="9" class="px-4 py-8 text-center text-slate-400">Cargando evolutivo por asesor...</td></tr>';

  try {
    const res = await fetch('/api/almacen/evolutivo?' + qs.toString());
    const data = await res.json();
    if (!res.ok || data.detail || data.error) {
      throw new Error(data.detail || data.error || `HTTP ${res.status}`);
    }
    _almLastData = data;
    renderVistaAlmacen();
  } catch (err) {
    if (typeof mostrarAlerta === 'function') mostrarAlerta('Error cargando Almacen: ' + (err.message || err), true);
  }
}

function renderVistaAlmacen() {
  if (!_almLastData) return;
  const d = _almLastData;
  const k = d.kpis || {};
  const series = d.serie_meses || [];
  const sedes = d.resumen_sedes || [];
  const vendedores = d.ranking_vendedores || [];

  const badgeCorte = document.getElementById('alm-badge-corte');
  if (badgeCorte && _almModoVista !== 'facturas') {
    badgeCorte.textContent = d.modo_corte === 'comparable'
      ? `Corte Comparable (Al dia ${String(d.dia_corte || 1).padStart(2, '0')})`
      : 'Anio Completo (12M)';
  }

  document.getElementById('alm-kpi-v26').textContent = fmtUSD0(k.venta_2026_usd);
  document.getElementById('alm-kpi-v25').textContent = `2025 mismo corte: ${fmtUSD0(k.venta_2025_usd)}`;

  const yoyPct = k.var_yoy_pct;
  const elYoyPct = document.getElementById('alm-kpi-yoy-pct');
  elYoyPct.textContent = yoyPct !== null && yoyPct !== undefined ? `${yoyPct >= 0 ? '+' : ''}${Number(yoyPct).toFixed(1)}%` : 'N/D';
  elYoyPct.className = `text-xl font-extrabold mt-0.5 tabular-nums ${Number(yoyPct || 0) >= 0 ? 'text-emerald-700' : 'text-rose-700'}`;
  document.getElementById('alm-kpi-yoy-usd').textContent = `Diferencia: ${Number(k.delta_venta_usd || 0) >= 0 ? '+' : '-'}${fmtUSD0(Math.abs(Number(k.delta_venta_usd || 0)))}`;

  document.getElementById('alm-kpi-vivo-lbl').textContent = k.mes_vivo_label || 'Mes en Curso';
  document.getElementById('alm-kpi-vivo-val').textContent = fmtUSD0(k.vivo_2026_usd);
  const vy = k.vivo_yoy_pct;
  document.getElementById('alm-kpi-vivo-sub').textContent = `vs 2025: ${fmtUSD0(k.vivo_2025_usd)} (${vy !== null && vy !== undefined ? (vy >= 0 ? '+' : '') + Number(vy).toFixed(1) + '%' : 'N/D'})`;

  document.getElementById('alm-kpi-full25').textContent = fmtUSD0(k.venta_2025_anual_full_usd);
  document.getElementById('alm-kpi-alc25').textContent = k.alcance_vs_2025_full_pct !== null && k.alcance_vs_2025_full_pct !== undefined
    ? `Alcance 2026 vs 2025 total: ${k.alcance_vs_2025_full_pct}%`
    : '-';

  const thMom = document.getElementById('alm-th-mom');
  if (thMom && d.label_columna_mom) thMom.textContent = d.label_columna_mom;

  const tbSedes = document.getElementById('alm-tbody-sedes');
  if (tbSedes) {
    tbSedes.innerHTML = sedes.map(s => `
      <tr onclick="abrirDetalleSedeAlmacen('${escHtml(s.sede)}')" class="cursor-pointer hover:bg-sky-50/80 transition">
        <td class="px-3.5 py-2.5 font-bold text-slate-900">${escHtml(s.sede)}</td>
        <td class="px-3 py-2.5 text-right tabular-nums text-slate-600">${fmtUSD0(s.venta_2025_usd)}</td>
        <td class="px-3 py-2.5 text-right tabular-nums font-bold text-slate-900">${fmtUSD0(s.venta_2026_usd)}</td>
        <td class="px-3 py-2.5 text-right">${_almFmtDeltaUsd(s.delta_yoy_usd)}</td>
        <td class="px-3 py-2.5 text-right">${_almFmtVarPct(s.var_yoy_pct)}</td>
        <td class="px-3 py-2.5 text-center">
          <button type="button" onclick="event.stopPropagation(); abrirDetalleSedeAlmacen('${escHtml(s.sede)}')" class="px-2.5 py-1 rounded-lg border border-sky-200 bg-sky-50 hover:bg-brand-teal hover:text-white text-brand-dark text-[11px] font-bold transition">Ver meses</button>
        </td>
      </tr>
    `).join('') || '<tr><td colspan="6" class="px-4 py-8 text-center text-slate-400">Sin datos por sede.</td></tr>';
  }

  const selSede = document.getElementById('alm-f-sede-tabla');
  if (selSede) {
    const prev = selSede.value;
    const unicas = [...new Set(vendedores.map(v => v.sede).filter(Boolean))].sort();
    selSede.innerHTML = '<option value="">Todas las sedes</option>' + unicas.map(s => `<option value="${escHtml(s)}">${escHtml(s)}</option>`).join('');
    if (prev && unicas.includes(prev)) selSede.value = prev;
  }

  filtrarTablaAsesoresAlmacen();
  if (_almModoVista === 'zonas26') renderMatrizZonas2026();

  renderChart('chartAlmacenMeses', {
    type: 'bar',
    data: {
      labels: series.map(m => m.mes_corto),
      datasets: [
        {
          label: 'Venta Neta 2025',
          data: series.map(m => Number(m.venta_2025_usd || 0)),
          backgroundColor: 'rgba(148, 163, 184, 0.75)',
          borderRadius: 5,
          maxBarThickness: 26,
        },
        {
          label: 'Venta Neta 2026',
          data: series.map(m => Number(m.venta_2026_usd || 0)),
          backgroundColor: '#074F69',
          borderRadius: 5,
          maxBarThickness: 26,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      onClick: (_evt, elems) => {
        if (elems && elems.length > 0) {
          const m = series[elems[0].index];
          const selM = document.getElementById('alm-f-mes');
          if (m && selM) {
            selM.value = String(selM.value) === String(m.mes_num) ? '0' : String(m.mes_num);
            cargarVistaAlmacen(true);
          }
        }
      },
      plugins: {
        legend: { position: 'top', align: 'end' },
        tooltip: {
          callbacks: { label: ctx => `${ctx.dataset.label}: ${fmtUSD0(ctx.parsed.y)}` },
        },
      },
      scales: {
        y: { ticks: { callback: v => fmtUSDk(v) }, grid: { color: '#F1F5F9' } },
        x: { grid: { display: false } },
      },
    },
  });

  const topSedes = sedes.slice(0, 12);
  renderChart('chartAlmacenSedes', {
    type: 'bar',
    data: {
      labels: topSedes.map(s => s.sede),
      datasets: [
        { label: '2025', data: topSedes.map(s => Number(s.venta_2025_usd || 0)), backgroundColor: 'rgba(148, 163, 184, 0.75)', borderRadius: 4 },
        { label: '2026', data: topSedes.map(s => Number(s.venta_2026_usd || 0)), backgroundColor: '#0D9488', borderRadius: 4 },
      ],
    },
    options: {
      indexAxis: 'y',
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { position: 'top', align: 'end' },
        tooltip: { callbacks: { label: ctx => `${ctx.dataset.label}: ${fmtUSD0(ctx.parsed.x)}` } },
      },
      scales: {
        x: { ticks: { callback: v => fmtUSDk(v) }, grid: { color: '#F1F5F9' } },
        y: { grid: { display: false } },
      },
    },
  });
}

function filtrarTablaAsesoresAlmacen() {
  if (!_almLastData) return;
  const q = (document.getElementById('alm-buscar-asesor')?.value || '').trim().toLowerCase();
  const sedeFiltro = (document.getElementById('alm-f-sede-tabla')?.value || '').trim();
  const lista = (_almLastData.ranking_vendedores || []).filter(v => {
    if (sedeFiltro && v.sede !== sedeFiltro) return false;
    if (q) {
      const hay = `${v.asesor || ''} ${v.sede || ''} ${v.cod_asesor || ''}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const tb = document.getElementById('alm-tbody-asesores');
  if (!tb) return;
  tb.innerHTML = lista.map(v => `
    <tr onclick="abrirDetalleAsesorAlmacen('${escHtml(v.cod_asesor)}')" class="cursor-pointer hover:bg-sky-50/80 transition">
      <td class="px-3.5 py-2.5">
        <div class="font-bold text-slate-900">${escHtml(v.asesor)}</div>
        <div class="text-[10.5px] text-slate-400 font-mono">Cod: ${escHtml(v.cod_asesor)}</div>
      </td>
      <td class="px-3 py-2.5 text-slate-700 font-medium">${escHtml(v.sede || '-')}</td>
      <td class="px-3 py-2.5 text-center">${_almBadgeSit(v.situacion_yoy)}</td>
      <td class="px-3 py-2.5 text-right tabular-nums text-slate-600">${fmtUSD0(v.venta_2025_usd)}</td>
      <td class="px-3 py-2.5 text-right tabular-nums font-bold text-slate-900">${fmtUSD0(v.venta_2026_usd)}</td>
      <td class="px-3 py-2.5 text-right">${_almFmtDeltaUsd(v.delta_yoy_usd)}</td>
      <td class="px-3 py-2.5 text-right">${_almFmtVarPct(v.var_yoy_pct)}</td>
      <td class="px-3 py-2.5 text-right">${_almFmtVarPct(v.var_mom_pct)}</td>
      <td class="px-3 py-2.5 text-center">
        <button type="button" onclick="event.stopPropagation(); abrirDetalleAsesorAlmacen('${escHtml(v.cod_asesor)}')" class="px-2.5 py-1 rounded-lg border border-sky-200 bg-sky-50 hover:bg-brand-teal hover:text-white text-brand-dark text-[11px] font-bold transition">Ver meses</button>
      </td>
    </tr>
  `).join('') || '<tr><td colspan="9" class="px-4 py-8 text-center text-slate-400">Sin asesores para los filtros actuales.</td></tr>';
}

function _abrirDrawerDetalleAlmacen(titulo, subtitulo, meses) {
  const bd = document.getElementById('alm-drawer-backdrop');
  const pn = document.getElementById('alm-drawer-panel');
  if (bd) bd.classList.remove('hidden');
  if (pn) pn.classList.remove('hidden');
  document.getElementById('alm-det-titulo').textContent = titulo;
  document.getElementById('alm-det-sub').textContent = subtitulo;
  document.body.classList.add('overflow-hidden');

  const tb = document.getElementById('alm-det-tbody');
  tb.innerHTML = (meses || []).map(m => `
    <tr class="hover:bg-slate-50">
      <td class="px-3 py-2 font-bold text-slate-800">${escHtml(m.mes_corto)}</td>
      <td class="px-3 py-2 text-right tabular-nums text-slate-600">${fmtUSD0(m.venta_2025_usd)}</td>
      <td class="px-3 py-2 text-right tabular-nums text-slate-400">${fmtUSD0(m.venta_2025_full_usd)}</td>
      <td class="px-3 py-2 text-right tabular-nums font-bold text-slate-900">${fmtUSD0(m.venta_2026_usd)}</td>
      <td class="px-3 py-2 text-right">${_almFmtDeltaUsd(m.delta_yoy_usd)}</td>
      <td class="px-3 py-2 text-right">${_almFmtVarPct(m.var_yoy_pct)}</td>
      <td class="px-3 py-2 text-right">${_almFmtVarPct(m.var_mom_pct)}</td>
    </tr>
  `).join('');

  renderChart('chartAlmacenDetalle', {
    type: 'bar',
    data: {
      labels: (meses || []).map(m => m.mes_corto),
      datasets: [
        { label: '2025', data: (meses || []).map(m => Number(m.venta_2025_usd || 0)), backgroundColor: 'rgba(148, 163, 184, 0.75)', borderRadius: 4 },
        { label: '2026', data: (meses || []).map(m => Number(m.venta_2026_usd || 0)), backgroundColor: '#074F69', borderRadius: 4 },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: { legend: { position: 'top', align: 'end' } },
      scales: {
        y: { ticks: { callback: v => fmtUSDk(v) }, grid: { color: '#F1F5F9' } },
        x: { grid: { display: false } },
      },
    },
  });
}

function cerrarDetalleAlmacen() {
  const bd = document.getElementById('alm-drawer-backdrop');
  const pn = document.getElementById('alm-drawer-panel');
  if (bd) bd.classList.add('hidden');
  if (pn) pn.classList.add('hidden');
  document.body.classList.remove('overflow-hidden');
}

async function abrirDetalleAsesorAlmacen(codAsesor) {
  const modoCorte = document.getElementById('alm-f-corte')?.value || 'comparable';
  const reglas = (typeof aplicarReglas !== 'undefined' && !aplicarReglas) ? '0' : '1';
  const res = await fetch(`/api/almacen/evolutivo/asesor/${encodeURIComponent(codAsesor)}?modo_corte=${encodeURIComponent(modoCorte)}&reglas=${reglas}`);
  const data = await res.json();
  if (!res.ok || data.detail || data.error) {
    if (typeof mostrarAlerta === 'function') mostrarAlerta(data.detail || data.error || 'Error', true);
    return;
  }
  _abrirDrawerDetalleAlmacen(
    `${data.asesor} (${data.sede || '-'})`,
    'Evolutivo Mensual por Asesor · 2025 vs 2026',
    data.meses || []
  );
}

async function abrirDetalleSedeAlmacen(sede) {
  const modoCorte = document.getElementById('alm-f-corte')?.value || 'comparable';
  const canal = document.getElementById('alm-f-canal')?.value || 'mostrador';
  const reglas = (typeof aplicarReglas !== 'undefined' && !aplicarReglas) ? '0' : '1';
  const res = await fetch(`/api/almacen/evolutivo/sede?sede=${encodeURIComponent(sede)}&modo_corte=${encodeURIComponent(modoCorte)}&canal=${encodeURIComponent(canal)}&reglas=${reglas}`);
  const data = await res.json();
  if (!res.ok || data.detail || data.error) {
    if (typeof mostrarAlerta === 'function') mostrarAlerta(data.detail || data.error || 'Error', true);
    return;
  }
  _abrirDrawerDetalleAlmacen(
    `Sede: ${data.sede}`,
    'Evolutivo Mensual por Sede · 2025 vs 2026',
    data.meses || []
  );
}

async function exportarAlmacenExcel() {
  if (!_almLastData) return;
  const d = _almLastData;
  const sedes = d.resumen_sedes || [];
  const asesores = d.ranking_vendedores || [];
  const payload = {
    titulo: 'Evolutivo de Ventas Almacen (2025 vs 2026)',
    subtitulo: `Corte: ${d.modo_corte} | Canal: ${d.canal}`,
    nombre_archivo: 'Evolutivo_Almacen_2025_2026',
    hojas: [
      {
        nombre: 'Por_Sede',
        columnas: ['Sede', 'Venta 2025 USD', 'Venta 2026 USD', 'Variacion USD', 'Var YoY %'],
        filas: sedes.map(s => [s.sede, s.venta_2025_usd, s.venta_2026_usd, s.delta_yoy_usd, s.var_yoy_pct ?? '']),
      },
      {
        nombre: 'Por_Asesor',
        columnas: ['Cod Asesor', 'Asesor', 'Sede', 'Situacion', 'Venta 2025 USD', 'Venta 2026 USD', 'Variacion USD', 'Var YoY %'],
        filas: asesores.map(a => [a.cod_asesor, a.asesor, a.sede, a.situacion_yoy, a.venta_2025_usd, a.venta_2026_usd, a.delta_yoy_usd, a.var_yoy_pct ?? '']),
      },
      {
        nombre: 'Matriz_Zonas_2026',
        columnas: ['Zona / Sede', 'Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic', 'Total 2026'],
        filas: (() => {
          const out = [];
          const mat = d.matriz_zonas_2026 || {};
          (mat.zonas || []).forEach(z => {
            out.push([`ZONA ${z.zona}`, ...(z.meses || []), z.total_2026]);
            (z.sedes || []).forEach(s => {
              out.push([`  ${s.sede}`, ...(s.meses || []), s.total_2026]);
            });
          });
          if (mat.total_general) {
            out.push(['TOTAL GENERAL 2026', ...(mat.total_general.meses || []), mat.total_general.total_2026]);
          }
          return out;
        })(),
      },
    ],
  };

  const token = localStorage.getItem('tc_auth_token') || '';
  const headers = { 'Content-Type': 'application/json' };
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const res = await fetch('/api/exportar_excel_modulo', {
    method: 'POST',
    headers,
    credentials: 'same-origin',
    body: JSON.stringify(payload),
  });
  if (!res.ok) return;
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'Evolutivo_Almacen_2025_2026.xlsx';
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// ============================================================================
// FACTURACION A NIVEL FACTURA E ITEMS EN USD (SIN COSTOS NI MARGENES)
// ============================================================================
function aplicarRangoRapidoFacturasAlmacen(preset) {
  const refStr = _almFacMaxFecha || new Date().toISOString().slice(0, 10);
  const [yy, mm] = refStr.split('-').map(Number);
  const inpD = document.getElementById('alm-fac-desde');
  const inpH = document.getElementById('alm-fac-hasta');
  if (!inpD || !inpH) return;

  if (preset === 'hoy') {
    inpD.value = refStr;
    inpH.value = refStr;
  } else if (preset === 'mes_actual') {
    inpD.value = `${refStr.slice(0, 7)}-01`;
    inpH.value = refStr;
  } else if (preset === 'mes_anterior') {
    const prevY = mm === 1 ? yy - 1 : yy;
    const prevM = mm === 1 ? 12 : mm - 1;
    const lastDay = new Date(prevY, prevM, 0).getDate();
    const ym = `${prevY}-${String(prevM).padStart(2, '0')}`;
    inpD.value = `${ym}-01`;
    inpH.value = `${ym}-${String(lastDay).padStart(2, '0')}`;
  } else if (preset === 'anio_2026') {
    inpD.value = '2026-01-01';
    inpH.value = refStr.startsWith('2026') ? refStr : '2026-12-31';
  } else if (preset === 'anio_2025') {
    inpD.value = '2025-01-01';
    inpH.value = '2025-12-31';
  }
  cargarFacturasAlmacen(true);
}

function buscarFacturasAlmacenDebounced() {
  const inp = document.getElementById('alm-fac-buscar');
  const btnClr = document.getElementById('alm-fac-clear-q');
  if (btnClr && inp) btnClr.classList.toggle('hidden', !inp.value.trim());
  if (_almFacDebounce) clearTimeout(_almFacDebounce);
  _almFacDebounce = setTimeout(() => {
    cargarFacturasAlmacen(true);
  }, 130);
}

function limpiarBusquedaFacturasAlmacen() {
  const inp = document.getElementById('alm-fac-buscar');
  if (inp) inp.value = '';
  document.getElementById('alm-fac-clear-q')?.classList.add('hidden');
  cargarFacturasAlmacen(true);
}

async function verODescargarFacturaAlmacen(comprobante, nroDoc = '', descargar = 0) {
  const comp = String(comprobante || '').trim();
  if (!comp) return;
  const etiqueta = String(nroDoc || ('#' + comp)).trim();
  const win = !descargar ? window.open('', '_blank') : null;
  if (win && win.document) {
    win.document.title = `Cargando ${etiqueta}...`;
    win.document.body.innerHTML = `<div style="font-family:Segoe UI,sans-serif;padding:32px;color:#334155;font-size:14px;">Generando comprobante <strong>${escHtml(etiqueta)}</strong>...</div>`;
  }
  if (descargar && typeof mostrarToast === 'function') {
    mostrarToast(`Descargando PDF de ${etiqueta}...`, 'info');
  }
  try {
    const token =
      localStorage.getItem('tc_auth_token') ||
      localStorage.getItem('tc_token') ||
      localStorage.getItem('token') ||
      sessionStorage.getItem('tc_token') ||
      '';
    const headers = token ? { 'Authorization': 'Bearer ' + token } : {};
    const url = `/api/factura_pdf/${encodeURIComponent(comp)}?download=${descargar ? 1 : 0}`;
    const resp = await fetch(url, { headers, credentials: 'same-origin' });
    if (!resp.ok) {
      if (win) win.close();
      const msg = await resp.text();
      if (typeof mostrarAlerta === 'function') mostrarAlerta(`No se pudo obtener el PDF (${resp.status}): ${msg}`, true);
      else alert(`No se pudo obtener el PDF (${resp.status}): ${msg}`);
      return;
    }
    const disp = resp.headers.get('Content-Disposition') || '';
    const mFn = disp.match(/filename\*?=(?:UTF-8''|"?)([^";]+)/i);
    const cleanLbl = etiqueta.replace(/[^A-Za-z0-9_-]+/g, '_').replace(/^_+|_+$/g, '') || comp;
    const fileName = (mFn && mFn[1]) ? decodeURIComponent(mFn[1].replace(/"/g, '').trim()) : `Comprobante_${cleanLbl}.pdf`;

    const blob = await resp.blob();
    const blobUrl = URL.createObjectURL(blob);
    if (descargar) {
      const a = document.createElement('a');
      a.href = blobUrl;
      a.download = fileName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      if (typeof mostrarToast === 'function') mostrarToast(`PDF descargado: ${fileName}`, 'ok');
    } else if (win) {
      win.location.href = blobUrl;
    } else {
      window.open(blobUrl, '_blank', 'noopener');
    }
    setTimeout(() => URL.revokeObjectURL(blobUrl), 90000);
  } catch (err) {
    if (win) win.close();
    if (typeof mostrarAlerta === 'function') mostrarAlerta('Error abriendo PDF: ' + (err.message || err), true);
  }
}

function irAPaginaFacturasAlmacen(p) {
  const target = Math.max(1, Math.min(_almFacTotalPages, Number(p) || 1));
  if (target === _almFacPage) return;
  _almFacPage = target;
  cargarFacturasAlmacen(false);
}

function _construirParamsFacturasAlmacen() {
  return new URLSearchParams({
    fecha_desde: document.getElementById('alm-fac-desde')?.value || '',
    fecha_hasta: document.getElementById('alm-fac-hasta')?.value || '',
    canal: document.getElementById('alm-fac-canal')?.value || 'mostrador',
    ubi: document.getElementById('alm-fac-ubi')?.value || '',
    sede: document.getElementById('alm-fac-sede')?.value || '',
    asesor: document.getElementById('alm-fac-asesor')?.value || '',
    tipo: document.getElementById('alm-fac-tipo')?.value || '',
    q: (document.getElementById('alm-fac-buscar')?.value || '').trim(),
    orden: document.getElementById('alm-fac-orden')?.value || 'fecha_desc',
    reglas: (typeof aplicarReglas !== 'undefined' && !aplicarReglas) ? '0' : '1',
    page: String(_almFacPage),
    page_size: '100',
  });
}

async function cargarFacturasAlmacen(resetPage = false) {
  const tbody = document.getElementById('alm-tbody-facturas');
  if (!tbody) return;
  if (resetPage) _almFacPage = 1;

  if (_almFacAbort) _almFacAbort.abort();
  _almFacAbort = new AbortController();

  const qs = _construirParamsFacturasAlmacen();
  tbody.innerHTML = '<tr><td colspan="11" class="px-4 py-10 text-center text-slate-400 text-xs">Cargando comprobantes facturados en USD...</td></tr>';

  let data;
  try {
    const res = await fetch('/api/almacen/facturas?' + qs.toString(), { signal: _almFacAbort.signal });
    data = await res.json();
    if (!res.ok || data.detail || data.error) {
      throw new Error(data.detail || data.error || `HTTP ${res.status}`);
    }
  } catch (err) {
    if (err && err.name === 'AbortError') return;
    tbody.innerHTML = `<tr><td colspan="11" class="px-4 py-8 text-center text-rose-600 text-xs font-semibold">Error: ${escHtml(err.message || err)}</td></tr>`;
    return;
  }

  const inpD = document.getElementById('alm-fac-desde');
  const inpH = document.getElementById('alm-fac-hasta');
  if (inpD && !inpD.value && data.fecha_desde) inpD.value = data.fecha_desde;
  if (inpH && !inpH.value && data.fecha_hasta) inpH.value = data.fecha_hasta;

  const fDisp = data.filtros_disponibles || {};
  if (fDisp.max_fecha) _almFacMaxFecha = fDisp.max_fecha;

  const selSede = document.getElementById('alm-fac-sede');
  if (selSede && (!_almFacInitDone || selSede.options.length <= 1)) {
    const prevS = selSede.value;
    selSede.innerHTML = '<option value="">Todas las Sedes</option>' + (fDisp.sedes || []).map(s => `<option value="${escHtml(s)}">${escHtml(s)}</option>`).join('');
    if (prevS) selSede.value = prevS;
  }
  const selAse = document.getElementById('alm-fac-asesor');
  if (selAse && (!_almFacInitDone || selAse.options.length <= 1)) {
    const prevA = selAse.value;
    selAse.innerHTML = '<option value="">Todos los Asesores</option>' + (fDisp.asesores || []).map(a => `<option value="${escHtml(a)}">${escHtml(a)}</option>`).join('');
    if (prevA) selAse.value = prevA;
  }
  _almFacInitDone = true;

  _almFacPage = Number(data.page || 1);
  _almFacTotalPages = Number(data.total_pages || 1);
  _almFacTotalDocs = Number(data.total_filtrado || 0);
  _almFacLista = Array.isArray(data.items) ? data.items : [];

  const k = data.kpis || {};
  document.getElementById('alm-fkpi-docs').textContent = fmtInt(k.total_comprobantes || 0);
  document.getElementById('alm-fkpi-docs-sub').textContent = `FA/BV: ${fmtInt(k.facturas_boletas_docs || 0)} · NC: ${fmtInt(k.nc_docs || 0)}`;
  document.getElementById('alm-fkpi-cant').textContent = _almFmtCant(k.cantidad_total || 0);
  document.getElementById('alm-fkpi-lineas').textContent = `${fmtInt(k.total_lineas_sku || 0)} lineas de repuesto`;
  document.getElementById('alm-fkpi-vv').textContent = fmtUSD(k.valor_venta_usd || 0);
  document.getElementById('alm-fkpi-igv').textContent = fmtUSD(k.igv_usd || 0);
  document.getElementById('alm-fkpi-tot').textContent = fmtUSD(k.total_con_igv_usd || 0);

  _pintarTablaFacturasAlmacen();
  _pintarPaginacionFacturasAlmacen(Number(data.page_size || 100));
  _actualizarNavDrawerFacturaAlmacen();
}

function _pintarTablaFacturasAlmacen() {
  const tbody = document.getElementById('alm-tbody-facturas');
  if (!tbody) return;
  if (!_almFacLista.length) {
    tbody.innerHTML = '<tr><td colspan="11" class="px-4 py-12 text-center text-slate-400 text-xs">No se encontraron comprobantes para el rango y filtros seleccionados.</td></tr>';
    return;
  }

  tbody.innerHTML = _almFacLista.map(f => {
    const act = _almFacSeleccionada === f.comprobante;
    const esNc = String(f.tipo || '').toUpperCase() === 'NC' || Number(f.valor_venta_usd || 0) < 0;
    const clsMonto = esNc ? 'text-rose-700' : 'text-slate-900';
    const clsTot = esNc ? 'text-rose-700' : 'text-emerald-700';

    return `<tr onclick="abrirDetalleFacturaAlmacen('${escHtml(f.comprobante)}')"
      class="cursor-pointer transition-colors ${act ? 'bg-sky-50/90 ring-1 ring-inset ring-sky-300' : 'hover:bg-slate-50/90'}">
      <td class="px-3.5 py-2.5 whitespace-nowrap">
        <div class="flex items-center gap-1.5">
          ${_almBadgeTipoComp(f.tipo)}
          <span class="font-mono font-bold text-slate-900">${escHtml(f.nro_documento || ('#' + f.comprobante))}</span>
        </div>
        ${f.nro_documento && f.nro_documento !== ('#' + f.comprobante) ? `<div class="text-[10px] font-mono text-slate-400">ERP #${escHtml(f.comprobante)}</div>` : ''}
      </td>
      <td class="px-3 py-2.5 whitespace-nowrap text-slate-600 tabular-nums">${escHtml(String(f.fecha_hora || f.fecha || '').slice(0, 16))}</td>
      <td class="px-3 py-2.5 max-w-[260px]">
        <div class="font-semibold text-slate-900 truncate" title="${escHtml(f.cliente || 'SIN CLIENTE')}">${escHtml(f.cliente || 'SIN CLIENTE')}</div>
        <div class="text-[10.5px] font-mono text-slate-400">${escHtml(f.cliente_ruc || 'Sin RUC')}</div>
      </td>
      <td class="px-3 py-2.5 whitespace-nowrap">
        <div class="font-medium text-slate-800">${escHtml(f.asesor || '-')}</div>
        <div class="text-[10.5px] text-slate-400">${escHtml(f.sede || '')}${f.ubi ? ` &middot; ${escHtml(f.ubi)}` : ''}</div>
      </td>
      <td class="px-3 py-2.5 whitespace-nowrap font-mono text-[11px] text-sky-800">${escHtml(f.pedido_ref || '-')}</td>
      <td class="px-3 py-2.5 text-center whitespace-nowrap">
        <span class="inline-flex items-center justify-center px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-bold text-[11px] tabular-nums" title="${escHtml(f.skus_resumen || '')}">${fmtInt(f.lineas_sku)}</span>
      </td>
      <td class="px-3 py-2.5 text-right whitespace-nowrap font-bold text-slate-800 tabular-nums">${_almFmtCant(f.cantidad_total)}</td>
      <td class="px-3 py-2.5 text-right whitespace-nowrap font-semibold tabular-nums ${clsMonto}">${fmtUSD(f.valor_venta_usd)}</td>
      <td class="px-3 py-2.5 text-right whitespace-nowrap text-slate-500 tabular-nums">${fmtUSD(f.igv_usd)}</td>
      <td class="px-3 py-2.5 text-right whitespace-nowrap font-extrabold tabular-nums ${clsTot}">${fmtUSD(f.total_con_igv_usd)}</td>
      <td class="px-3 py-2.5 text-center whitespace-nowrap sticky-col-r ${act ? 'bg-sky-50' : 'bg-white'}">
        <div class="inline-flex items-center gap-1">
          <button type="button" onclick="event.stopPropagation(); abrirDetalleFacturaAlmacen('${escHtml(f.comprobante)}')"
            title="Ver detalle de items y cantidades"
            class="px-2 py-1 rounded-md border border-sky-200 bg-sky-50 hover:bg-brand-teal hover:text-white hover:border-brand-teal text-brand-dark text-[11px] font-bold transition">
            Items
          </button>
          <button type="button" onclick="event.stopPropagation(); verODescargarFacturaAlmacen('${escHtml(f.comprobante)}', '${escHtml(f.nro_documento || '')}', 0)"
            title="Ver factura PDF en nueva pestaña"
            class="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-slate-300 bg-white hover:bg-slate-900 hover:text-white hover:border-slate-900 text-slate-700 text-[11px] font-bold transition">
            <svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"/><path stroke-linecap="round" stroke-linejoin="round" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"/></svg>
            <span>PDF</span>
          </button>
          <button type="button" onclick="event.stopPropagation(); verODescargarFacturaAlmacen('${escHtml(f.comprobante)}', '${escHtml(f.nro_documento || '')}', 1)"
            title="Descargar archivo PDF"
            class="inline-flex items-center justify-center p-1.5 rounded-md border border-emerald-300 bg-emerald-50 hover:bg-emerald-600 hover:text-white hover:border-emerald-600 text-emerald-800 transition">
            <svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M7 10l5 5m0 0l5-5m-5 5V3"/></svg>
          </button>
        </div>
      </td>
    </tr>`;
  }).join('');
}

function _pintarPaginacionFacturasAlmacen(pageSize) {
  const info = document.getElementById('alm-fac-pag-info');
  const ctrl = document.getElementById('alm-fac-pag-ctrl');
  if (!info || !ctrl) return;
  if (_almFacTotalDocs === 0) {
    info.textContent = 'Mostrando 0 de 0 comprobantes';
    ctrl.innerHTML = '';
    return;
  }
  const start = (_almFacPage - 1) * pageSize + 1;
  const end = Math.min(_almFacTotalDocs, _almFacPage * pageSize);
  info.textContent = `Mostrando ${fmtInt(start)}-${fmtInt(end)} de ${fmtInt(_almFacTotalDocs)} comprobantes (Pagina ${fmtInt(_almFacPage)} de ${fmtInt(_almFacTotalPages)})`;

  const btns = [];
  const mk = (lbl, p, dis, act = false) => {
    const cls = act
      ? 'px-2.5 py-1 rounded-md bg-slate-900 text-white font-bold'
      : 'px-2.5 py-1 rounded-md border border-slate-300 bg-white hover:bg-slate-100 text-slate-700 font-semibold disabled:opacity-40 disabled:pointer-events-none';
    return `<button type="button" ${dis ? 'disabled' : ''} onclick="irAPaginaFacturasAlmacen(${p})" class="${cls}">${lbl}</button>`;
  };
  btns.push(mk('Inicio', 1, _almFacPage <= 1));
  btns.push(mk('Anterior', _almFacPage - 1, _almFacPage <= 1));
  const ws = Math.max(1, _almFacPage - 2);
  const we = Math.min(_almFacTotalPages, ws + 4);
  for (let p = ws; p <= we; p++) btns.push(mk(String(p), p, false, p === _almFacPage));
  btns.push(mk('Siguiente', _almFacPage + 1, _almFacPage >= _almFacTotalPages));
  btns.push(mk('Final', _almFacTotalPages, _almFacPage >= _almFacTotalPages));
  ctrl.innerHTML = btns.join('');
}

function _actualizarNavDrawerFacturaAlmacen() {
  const idx = _almFacLista.findIndex(x => x.comprobante === _almFacSeleccionada);
  const pos = document.getElementById('alm-fac-nav-pos');
  const bPrev = document.getElementById('alm-fac-btn-prev');
  const bNext = document.getElementById('alm-fac-btn-next');
  if (pos) pos.textContent = idx >= 0 ? `(${idx + 1} de ${_almFacLista.length} en pagina)` : '';
  if (bPrev) bPrev.disabled = idx <= 0;
  if (bNext) bNext.disabled = idx < 0 || idx >= _almFacLista.length - 1;
}

function navegarFacturaAlmacen(delta) {
  if (!_almFacLista.length) return;
  const idx = _almFacLista.findIndex(x => x.comprobante === _almFacSeleccionada);
  const nextIdx = idx < 0 ? 0 : Math.max(0, Math.min(_almFacLista.length - 1, idx + delta));
  if (nextIdx !== idx && _almFacLista[nextIdx]) {
    abrirDetalleFacturaAlmacen(_almFacLista[nextIdx].comprobante);
  }
}

function cerrarDetalleFacturaAlmacen() {
  document.getElementById('alm-fac-drawer-backdrop')?.classList.add('hidden');
  document.getElementById('alm-fac-drawer-panel')?.classList.add('hidden');
  document.body.classList.remove('overflow-hidden');
  _almFacSeleccionada = null;
  _pintarTablaFacturasAlmacen();
}

function _filtrarItemsFacturaAlmacen(val) {
  const q = String(val || '').trim().toLowerCase();
  document.querySelectorAll('#alm-fac-items-tbody tr[data-sku-search]').forEach(tr => {
    const txt = tr.getAttribute('data-sku-search') || '';
    tr.classList.toggle('hidden', Boolean(q && !txt.includes(q)));
  });
}

async function abrirDetalleFacturaAlmacen(comprobante) {
  _almFacSeleccionada = String(comprobante || '');
  _pintarTablaFacturasAlmacen();
  _actualizarNavDrawerFacturaAlmacen();

  const bd = document.getElementById('alm-fac-drawer-backdrop');
  const pn = document.getElementById('alm-fac-drawer-panel');
  const box = document.getElementById('alm-fac-drawer-body');
  if (bd) bd.classList.remove('hidden');
  if (pn) pn.classList.remove('hidden');
  document.body.classList.add('overflow-hidden');
  if (box) box.innerHTML = '<div class="py-12 text-center text-xs text-slate-400">Cargando items facturados en USD...</div>';

  const reglas = (typeof aplicarReglas !== 'undefined' && !aplicarReglas) ? '0' : '1';
  const res = await fetch(`/api/almacen/facturas/detalle/${encodeURIComponent(_almFacSeleccionada)}?reglas=${reglas}`);
  const data = await res.json();
  if (!res.ok || data.detail || data.error) {
    if (box) box.innerHTML = `<div class="py-10 text-center text-xs text-rose-600 font-semibold">${escHtml(data.detail || data.error || 'Error cargando comprobante')}</div>`;
    return;
  }

  const r = data.resumen || {};
  const items = data.items || [];
  const esNc = String(r.tipo || '').toUpperCase() === 'NC' || Number(r.valor_venta_usd || 0) < 0;
  const tipoNombre = r.tipo === 'NC' ? 'NOTA DE CREDITO' : (r.tipo === 'BV' ? 'BOLETA DE VENTA' : 'FACTURA ELECTRONICA');

  box.innerHTML = `<div class="space-y-5">
    <div class="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-4">
      <div>
        <div class="flex items-center gap-2 flex-wrap">
          <span class="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">${escHtml(tipoNombre)} &middot; REPORTE EN DOLARES (USD)</span>
          ${_almBadgeTipoComp(r.tipo)}
          <span class="px-2 py-0.5 rounded bg-slate-100 text-slate-600 font-mono text-[10.5px] font-semibold">Comprobante ERP #${escHtml(r.comprobante)}</span>
        </div>
        <h2 class="text-2xl font-extrabold font-mono tracking-tight text-slate-900 mt-1">${escHtml(r.nro_documento || ('#' + r.comprobante))}</h2>
        <p class="text-xs text-slate-500 mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
          <span>Emision: <strong class="text-slate-800 tabular-nums">${escHtml(String(r.fecha_hora || r.fecha || '').slice(0, 19))}</strong></span>
          ${r.pedido_ref ? `<span class="text-slate-300">|</span><span>Pedido Ref: <strong class="font-mono text-sky-800">${escHtml(r.pedido_ref)}</strong></span>` : ''}
          <span class="text-slate-300">|</span>
          <span>Sede: <strong class="text-slate-800">${escHtml(r.sede || '-')}</strong> (${escHtml(r.ubi || '-')})</span>
        </p>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <button type="button" onclick="verODescargarFacturaAlmacen('${escHtml(r.comprobante)}', '${escHtml(r.nro_documento || '')}', 0)"
          class="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-brand-dark hover:bg-slate-800 text-white text-xs font-bold transition shadow-xs">
          <svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"/><path stroke-linecap="round" stroke-linejoin="round" d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"/></svg>
          <span>Ver Factura PDF</span>
        </button>
        <button type="button" onclick="verODescargarFacturaAlmacen('${escHtml(r.comprobante)}', '${escHtml(r.nro_documento || '')}', 1)"
          class="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg border border-emerald-600/40 bg-emerald-50 hover:bg-emerald-600 hover:text-white text-emerald-800 text-xs font-bold transition shadow-xs">
          <svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M7 10l5 5m0 0l5-5m-5 5V3"/></svg>
          <span>Descargar PDF</span>
        </button>
      </div>
    </div>

    <!-- Cliente y Asesor -->
    <div class="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
      <div class="bg-slate-50/80 rounded-xl p-4 border border-slate-200/90 space-y-1">
        <p class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Cliente Facturado</p>
        <p class="text-sm font-bold text-slate-900">${escHtml(r.cliente || 'SIN CLIENTE')}</p>
        <p class="text-slate-600">RUC / Doc: <strong class="font-mono text-slate-800">${escHtml(r.cliente_ruc || 'N/D')}</strong></p>
      </div>
      <div class="bg-slate-50/80 rounded-xl p-4 border border-slate-200/90 space-y-1">
        <p class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Responsable Comercial y Despacho</p>
        <p class="text-sm font-bold text-slate-900">${escHtml(r.asesor || 'N/D')}</p>
        <p class="text-slate-600">Sede: <strong class="text-slate-800">${escHtml(r.sede || '-')}</strong> &middot; Cantidad Total: <strong class="text-slate-900 tabular-nums">${_almFmtCant(r.cantidad_total)} und.</strong> (${fmtInt(r.total_lineas)} items)</p>
      </div>
    </div>

    <!-- Filtro de items -->
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h3 class="text-xs font-extrabold uppercase tracking-wide text-slate-800">Detalle de Repuestos Facturados (${fmtInt(items.length)} lineas)</h3>
      ${items.length > 5 ? `<input type="text" oninput="_filtrarItemsFacturaAlmacen(this.value)" placeholder="Filtrar codigo o descripcion en esta factura..." class="border border-slate-300 rounded-lg px-3 py-1 text-xs w-full sm:w-72 bg-white" />` : ''}
    </div>

    <!-- Tabla de Items en USD (Sin Costos) -->
    <div class="overflow-x-auto border border-slate-200 rounded-xl thin-scroll">
      <table class="w-full text-xs text-left border-collapse">
        <thead class="bg-slate-900 text-slate-100">
          <tr>
            <th class="px-3 py-2.5 font-semibold w-10">#</th>
            <th class="px-3 py-2.5 font-semibold">Codigo / Descripcion de Repuesto</th>
            <th class="px-3 py-2.5 text-right font-semibold whitespace-nowrap">Cantidad</th>
            <th class="px-3 py-2.5 text-right font-semibold whitespace-nowrap">P. Unit. (Sin IGV)</th>
            <th class="px-3 py-2.5 text-right font-semibold whitespace-nowrap">Valor Venta USD</th>
            <th class="px-3 py-2.5 text-right font-semibold whitespace-nowrap">IGV USD</th>
            <th class="px-3 py-2.5 text-right font-extrabold text-emerald-300 whitespace-nowrap">Total c/ IGV USD</th>
          </tr>
        </thead>
        <tbody id="alm-fac-items-tbody" class="divide-y divide-slate-100 bg-white">${items.map((it, idx) => {
          const sKey = `${it.codigo_repuesto || ''} ${it.descripcion_repuesto || ''}`.toLowerCase();
          return `<tr data-sku-search="${escHtml(sKey)}" class="hover:bg-slate-50/80">
            <td class="px-3 py-2.5 font-mono text-slate-400">${idx + 1}</td>
            <td class="px-3 py-2.5">
              <div class="font-mono font-bold text-slate-900">${escHtml(it.codigo_repuesto || '-')}</div>
              <div class="text-[11px] text-slate-500 mt-0.5">${escHtml(it.descripcion_repuesto || '')}</div>
            </td>
            <td class="px-3 py-2.5 text-right font-bold text-slate-900 tabular-nums">${_almFmtCant(it.cantidad)}</td>
            <td class="px-3 py-2.5 text-right text-slate-600 tabular-nums whitespace-nowrap">${fmtUSD(it.precio_unit_usd)}</td>
            <td class="px-3 py-2.5 text-right font-semibold text-slate-900 tabular-nums whitespace-nowrap">${fmtUSD(it.valor_venta_usd)}</td>
            <td class="px-3 py-2.5 text-right text-slate-500 tabular-nums whitespace-nowrap">${fmtUSD(it.igv_usd)}</td>
            <td class="px-3 py-2.5 text-right font-extrabold ${esNc ? 'text-rose-700' : 'text-emerald-700'} tabular-nums whitespace-nowrap">${fmtUSD(it.total_con_igv_usd)}</td>
          </tr>`;
        }).join('')}</tbody>
      </table>
    </div>

    <!-- Pie de Totales en USD -->
    <div class="flex justify-end pt-1">
      <div class="bg-slate-900 text-white rounded-xl p-4 w-full sm:w-96 space-y-1.5 text-xs shadow-lg">
        <div class="flex justify-between text-slate-300">
          <span>Cantidad Total Despachada</span>
          <span class="font-bold text-white tabular-nums">${_almFmtCant(r.cantidad_total)} und. (${fmtInt(r.total_lineas)} items)</span>
        </div>
        <div class="flex justify-between text-sky-300 pt-1">
          <span>Valor Venta (Sin IGV) USD</span>
          <span class="font-bold tabular-nums">${fmtUSD(r.valor_venta_usd)}</span>
        </div>
        <div class="flex justify-between text-slate-300">
          <span>IGV (${Number(r.tasa_igv_pct ?? 18).toFixed(0)}%) USD</span>
          <span class="font-semibold tabular-nums">${fmtUSD(r.igv_usd)}</span>
        </div>
        <div class="flex justify-between items-baseline border-t border-slate-700 pt-2.5 mt-1">
          <span class="text-xs font-bold uppercase tracking-wider text-slate-200">Monto Total c/ IGV (USD)</span>
          <span class="text-lg font-extrabold ${esNc ? 'text-rose-400' : 'text-emerald-400'} tabular-nums">${fmtUSD(r.total_con_igv_usd)}</span>
        </div>
      </div>
    </div>
  </div>`;
}

async function exportarFacturasAlmacenExcel() {
  const qs = _construirParamsFacturasAlmacen();
  if (typeof mostrarToast === 'function') mostrarToast('Generando Excel de Facturas + Detalle de Items en USD...', 'info');
  try {
    const token = localStorage.getItem('tc_auth_token') || '';
    const headers = {};
    if (token) headers['Authorization'] = `Bearer ${token}`;
    const res = await fetch('/api/almacen/facturas/exportar-xlsx?' + qs.toString(), {
      method: 'GET',
      headers,
      credentials: 'same-origin',
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    const d1 = document.getElementById('alm-fac-desde')?.value || 'inicio';
    const d2 = document.getElementById('alm-fac-hasta')?.value || 'fin';
    a.href = url;
    a.download = `Facturacion_Almacen_USD_${d1}_${d2}.xlsx`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    if (typeof mostrarToast === 'function') mostrarToast('Excel de Facturacion Almacen (USD) descargado.', 'ok');
  } catch (err) {
    if (typeof mostrarAlerta === 'function') mostrarAlerta('Error exportando facturas: ' + (err.message || err), true);
  }
}

if (!window._almEscBound) {
  window._almEscBound = true;
  document.addEventListener('keydown', (e) => {
    const pnFac = document.getElementById('alm-fac-drawer-panel');
    if (pnFac && !pnFac.classList.contains('hidden')) {
      if (e.key === 'Escape') {
        e.preventDefault();
        cerrarDetalleFacturaAlmacen();
        return;
      }
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        const tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : '';
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
        e.preventDefault();
        navegarFacturaAlmacen(e.key === 'ArrowDown' ? 1 : -1);
        return;
      }
    }
    if (e.key === 'Escape') {
      const pn = document.getElementById('alm-drawer-panel');
      if (pn && !pn.classList.contains('hidden')) cerrarDetalleAlmacen();
    }
  });
}

// [MODULO_INDICADORES_ALMACEN_START]
let _chartIndicadoresAlmacen = null;
let _chartAlmacenZonasPie = null;
let _chartAlmacenFacVsNC = null;
let _chartAlmacenTopSedes = null;
let _chartAlmacenVentasUnidades = null;
let _almIndLastData = null;
const _ALM_DARK_TOOLTIP = {
  backgroundColor: 'rgba(15, 23, 42, 0.96)',
  titleColor: '#F8FAFC',
  bodyColor: '#E2E8F0',
  footerColor: '#CBD5E1',
  borderColor: 'rgba(148, 163, 184, 0.35)',
  borderWidth: 1,
  padding: 10,
  cornerRadius: 8,
  boxPadding: 5,
  titleFont: { size: 11.5, weight: 'bold' },
  bodyFont: { size: 11, weight: '500' },
};
const _almIndClientCache = new Map();

function irADashboardAlmacen() {
  if (typeof cambiarVista === 'function' && (typeof vistaActual === 'undefined' || vistaActual !== 'almacen')) {
    cambiarVista('almacen');
  }
  cambiarModoVistaAlmacen('indicadores');
}
window.irADashboardAlmacen = irADashboardAlmacen;

function _almIndFmtUSD(v) {
  const n = Number(v || 0);
  return '$' + n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function _almIndFmtInt(v) {
  const n = Number(v || 0);
  return Math.round(n).toLocaleString('en-US');
}

function _almIndDrawRoundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.lineTo(x + w - r, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + r);
  ctx.lineTo(x + w, y + h - r);
  ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  ctx.lineTo(x + r, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - r);
  ctx.lineTo(x, y + r);
  ctx.quadraticCurveTo(x, y, x + r, y);
  ctx.closePath();
}

const _indicadoresAlmacenLabelsPlugin = {
  id: 'indicadoresAlmacenLabels',
  afterDatasetsDraw(chart) {
    const { ctx } = chart;
    const dsBar = chart.data.datasets[0];
    const metaBar = chart.getDatasetMeta(0);
    const dsLine = chart.data.datasets[1];
    const metaLine = chart.getDatasetMeta(1);

    ctx.save();

    // Montos USD verticales en blanco dentro de las barras azules
    if (metaBar && !metaBar.hidden && dsBar) {
      ctx.fillStyle = '#FFFFFF';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      metaBar.data.forEach((bar, i) => {
        const val = Number(dsBar.data[i] || 0);
        if (val <= 0) return;
        const barH = Math.abs(bar.base - bar.y);
        if (barH < 34) return;
        ctx.font = (barH < 85 ? '600 9px' : '700 9.5px') + ' "Inter", "Segoe UI", system-ui, sans-serif';
        const cy = bar.y + barH * 0.54;
        ctx.save();
        ctx.translate(bar.x, cy);
        ctx.rotate(-Math.PI / 2);
        const kLbl = val >= 1000 ? '$' + Math.round(val / 1000).toLocaleString('en-US') + 'k' : _almIndFmtUSD(val);
        ctx.fillText(barH >= 115 ? _almIndFmtUSD(val) : kLbl, 0, 0);
        ctx.restore();
      });
    }

    // Recuadros compactos con cantidad de FACTURAS emitidas sobre cada punto de la linea
    if (metaLine && !metaLine.hidden && dsLine) {
      ctx.font = '700 9.5px "Inter", "Segoe UI", system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      metaLine.data.forEach((pt, i) => {
        const q = Number(dsLine.data[i] || 0);
        const txt = _almIndFmtInt(q);
        const tw = ctx.measureText(txt).width;
        const padX = 5;
        const boxW = tw + padX * 2;
        const boxH = 17;
        const bx = pt.x - boxW / 2;
        const by = pt.y - boxH - 9;

        _almIndDrawRoundRect(ctx, bx, by, boxW, boxH, 3);
        ctx.fillStyle = '#ECFDF5';
        ctx.fill();
        ctx.lineWidth = 1;
        ctx.strokeStyle = '#6EE7B7';
        ctx.stroke();

        ctx.fillStyle = '#065F46';
        ctx.fillText(txt, pt.x, by + boxH / 2 + 0.5);
      });
    }

    ctx.restore();
  },
};

async function cargarIndicadoresAlmacen(forzar = false) {
  const anio = document.getElementById('alm-ind-anio')?.value || '2026';
  const corte = document.getElementById('alm-ind-corte')?.value || 'completo';
  const canal = document.getElementById('alm-ind-canal')?.value || 'mostrador';
  const key = `${anio}|${corte}|${canal}`;
  const loadEl = document.getElementById('alm-ind-load-time');

  if (!forzar && _almIndClientCache.has(key)) {
    const cached = _almIndClientCache.get(key);
    _almIndLastData = cached;
    if (loadEl) loadEl.textContent = 'Caché local';
    renderIndicadoresAlmacen(cached);
    return;
  }

  const url = `/api/almacen/indicadores-anual?anio=${encodeURIComponent(anio)}&corte=${encodeURIComponent(corte)}&canal=${encodeURIComponent(canal)}${forzar ? '&force=1' : ''}`;

  const regEl = document.getElementById('alm-ind-registro');
  if (regEl) regEl.textContent = 'Actualizando dashboard...';
  const t0 = performance.now();

  try {
    const headers = {};
    if (typeof authHeaders === 'function') {
      Object.assign(headers, authHeaders());
    } else {
      const tok = localStorage.getItem('access_token') || localStorage.getItem('token') || localStorage.getItem('pulso_token');
      if (tok) headers['Authorization'] = 'Bearer ' + tok;
    }

    const resp = await fetch(url, { credentials: 'include', headers });
    if (!resp.ok) throw new Error('HTTP ' + resp.status);
    const data = await resp.json();
    if (!data || !data.ok) throw new Error(data?.detail || 'Respuesta inválida');

    const ms = Math.round(performance.now() - t0);
    if (loadEl) loadEl.textContent = `${ms} ms`;

    _almIndClientCache.set(key, data);
    _almIndLastData = data;
    renderIndicadoresAlmacen(data);
  } catch (err) {
    console.error('Error cargarIndicadoresAlmacen:', err);
    if (regEl) regEl.textContent = 'Error al cargar dashboard: ' + err.message;
  }
}

function renderIndicadoresAlmacen(data) {
  const meses = data.meses || [];
  const labels = meses.map(m => m.label);
  const ventas = meses.map(m => Number(m.ventas_usd || 0));
  const facturas = meses.map(m => Number(m.facturas || 0));
  const notasCredito = meses.map(m => Number(m.notas_credito || 0));
  const totFac = Number(data.total_facturas || 0);
  const totNC = Number(data.total_notas_credito || 0);

  const regEl = document.getElementById('alm-ind-registro');
  const subEl = document.getElementById('alm-ind-subtitulo');
  const mesUlt = labels.length ? labels[labels.length - 1] : 'Dic';

  if (regEl) {
    regEl.textContent = `Registro: Ene–${mesUlt} ${data.anio} (${data.modo_label} · Neto Post-NC)  |  Facturas: ${_almIndFmtInt(totFac)}  |  Notas de Crédito: ${_almIndFmtInt(totNC)}  |  Unidades: ${_almIndFmtInt(data.total_unidades)} und.`;
  }
  if (subEl) {
    subEl.textContent = `${data.rango_texto} · ${data.canal_label} (USD)`;
  }

  // KPIs compactos
  const setTxt = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
  setTxt('alm-ind-kpi-venta', _almIndFmtUSD(data.total_ventas_usd));
  setTxt('alm-ind-kpi-fac', _almIndFmtInt(totFac));
  setTxt('alm-ind-kpi-fac-sub', `${_almIndFmtInt(totFac + totNC)} documentos totales`);
  setTxt('alm-ind-kpi-nc', _almIndFmtInt(totNC));
  const ratioNC = totFac > 0 ? ((totNC * 100) / totFac).toFixed(1) : '0.0';
  setTxt('alm-ind-kpi-nc-sub', `${ratioNC}% respecto a facturas`);
  setTxt('alm-ind-kpi-und', _almIndFmtInt(data.total_unidades));
  setTxt('alm-ind-kpi-ticket', _almIndFmtUSD(data.ticket_prom_fac_usd || 0));
  setTxt('alm-ind-kpi-tund', `Prom. por und.: ${_almIndFmtUSD(data.ticket_prom_usd || 0)}`);

  if (typeof Chart === 'undefined') return;
  const isDark = document.documentElement.classList.contains('dark');
  const gridCol = isDark ? 'rgba(148, 163, 184, 0.22)' : 'rgba(203, 213, 225, 0.75)';
  const xTickCol = isDark ? '#E2E8F0' : '#1F2937';
  const barAxisCol = isDark ? '#93C5FD' : '#1E3A8A';
  const lineAxisCol = isDark ? '#6EE7B7' : '#065F46';

  // 1. GRAFICO PRINCIPAL COMPACTO: Ventas USD (barras) + Facturas emitidas + Notas de Credito (lineas)
  const canvas = document.getElementById('chartIndicadoresAlmacen');
  if (canvas) {
    if (_chartIndicadoresAlmacen) {
      _chartIndicadoresAlmacen.destroy();
      _chartIndicadoresAlmacen = null;
    }

    const maxV = Math.max(...ventas, 100000);
    const maxD = Math.max(...facturas, ...notasCredito, 100);
    const stepV = maxV > 1200000 ? 500000 : 250000;
    const topV = Math.ceil((maxV * 1.28) / stepV) * stepV;
    const stepD = maxD > 2000 ? 500 : (maxD > 800 ? 250 : 100);
    const topD = Math.ceil((maxD * 1.32) / stepD) * stepD;

    _chartIndicadoresAlmacen = new Chart(canvas.getContext('2d'), {
      data: {
        labels,
        datasets: [
          {
            type: 'bar',
            label: 'Facturado Neto (USD)',
            data: ventas,
            yAxisID: 'yVentas',
            backgroundColor: '#2563EB',
            hoverBackgroundColor: '#1D4ED8',
            borderRadius: 3,
            barPercentage: 0.62,
            categoryPercentage: 0.84,
            order: 3,
          },
          {
            type: 'line',
            label: 'Facturas Emitidas',
            data: facturas,
            yAxisID: 'yDocs',
            borderColor: '#059669',
            backgroundColor: '#059669',
            borderWidth: 2.2,
            pointRadius: 4,
            pointHoverRadius: 6,
            tension: 0.15,
            fill: false,
            order: 1,
          },
          {
            type: 'line',
            label: 'Notas de Crédito',
            data: notasCredito,
            yAxisID: 'yDocs',
            borderColor: '#E11D48',
            backgroundColor: '#E11D48',
            borderWidth: 2,
            borderDash: [4, 3],
            pointRadius: 3.5,
            pointHoverRadius: 5.5,
            tension: 0.15,
            fill: false,
            order: 2,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 180 },
        layout: { padding: { top: 22, right: 8, left: 4, bottom: 2 } },
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: {
            position: 'bottom',
            labels: {
              boxWidth: 16,
              boxHeight: 9,
              padding: 14,
              color: xTickCol,
              font: { size: 10.5, weight: '700' },
            },
          },
          tooltip: Object.assign({}, _ALM_DARK_TOOLTIP, {
            callbacks: {
              label(ctx) {
                if (ctx.dataset.yAxisID === 'yVentas') {
                  return ' Ventas Netas: ' + _almIndFmtUSD(ctx.parsed.y) + ' USD';
                }
                return ` ${ctx.dataset.label}: ${_almIndFmtInt(ctx.parsed.y)} doc.`;
              },
            },
          }),
        },
        scales: {
          x: {
            grid: { display: false },
            border: { color: '#CBD5E1' },
            ticks: { color: xTickCol, font: { size: 11, weight: '600' }, padding: 4 },
          },
          yVentas: {
            type: 'linear',
            position: 'left',
            min: 0,
            max: topV,
            grid: { color: gridCol, borderDash: [4, 4] },
            border: { color: '#93C5FD' },
            ticks: {
              stepSize: stepV,
              color: barAxisCol,
              font: { size: 10, weight: '600' },
              callback: (v) => v >= 1000 ? '$' + Math.round(v / 1000).toLocaleString('en-US') + 'k' : '$' + v,
            },
          },
          yDocs: {
            type: 'linear',
            position: 'right',
            min: 0,
            max: topD,
            grid: { drawOnChartArea: false },
            border: { color: '#6EE7B7' },
            ticks: {
              stepSize: stepD,
              color: lineAxisCol,
              font: { size: 10, weight: '600' },
              callback: (v) => Number(v).toLocaleString('en-US'),
            },
          },
        },
      },
      plugins: [_indicadoresAlmacenLabelsPlugin],
    });
  }

  // 2. GRAFICO DE TORTA / DOUGHNUT: Ventas por Zona
  const zonas = data.por_zona || [];
  const pieCanvas = document.getElementById('chartAlmacenZonasPie');
  const legEl = document.getElementById('alm-ind-zonas-legend');
  const zonaColors = {
    'CENTRO': '#2563EB',
    'NORTE': '#0D9488',
    'SUR': '#F59E0B',
    'ORIENTE': '#8B5CF6',
  };
  const fallbackPalette = ['#2563EB', '#0D9488', '#F59E0B', '#8B5CF6', '#EC4899', '#64748B'];
  const zLabels = zonas.map(z => z.zona);
  const zValues = zonas.map(z => Math.max(0, Number(z.ventas_usd || 0)));
  const zCols = zonas.map((z, idx) => zonaColors[String(z.zona).toUpperCase()] || fallbackPalette[idx % fallbackPalette.length]);

  if (pieCanvas) {
    if (_chartAlmacenZonasPie) {
      _chartAlmacenZonasPie.destroy();
      _chartAlmacenZonasPie = null;
    }
    _chartAlmacenZonasPie = new Chart(pieCanvas.getContext('2d'), {
      type: 'doughnut',
      data: {
        labels: zLabels,
        datasets: [{
          data: zValues,
          backgroundColor: zCols,
          borderColor: isDark ? '#0F172A' : '#FFFFFF',
          borderWidth: 2,
          hoverOffset: 6,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: '56%',
        animation: { duration: 180 },
        plugins: {
          legend: { display: false },
          tooltip: Object.assign({}, _ALM_DARK_TOOLTIP, {
            callbacks: {
              label(ctx) {
                const z = zonas[ctx.dataIndex];
                return ` ${z.zona}: ${_almIndFmtUSD(z.ventas_usd)} (${z.porcentaje}%) · ${_almIndFmtInt(z.facturas)} fac.`;
              },
            },
          }),
        },
      },
    });
  }
  if (legEl) {
    if (!zonas.length) {
      legEl.innerHTML = '<p class="text-slate-400 text-center py-2">Sin datos por zona</p>';
    } else {
      legEl.innerHTML = zonas.map((z, idx) => `
        <div class="flex items-center justify-between gap-2">
          <div class="flex items-center gap-1.5 min-w-0">
            <span class="w-2.5 h-2.5 rounded-full shrink-0" style="background:${zCols[idx]}"></span>
            <span class="font-bold text-slate-800 truncate">${z.zona}</span>
            <span class="text-[10px] font-semibold text-slate-500">${z.porcentaje}%</span>
          </div>
          <div class="text-right tabular-nums shrink-0">
            <span class="font-bold text-slate-900">${_almIndFmtUSD(z.ventas_usd)}</span>
            <span class="text-[10px] text-slate-400 ml-1">${_almIndFmtInt(z.facturas)} fac.</span>
          </div>
        </div>
      `).join('');
    }
  }

  // 3. FACTURAS VS NOTAS DE CREDITO (Mensual)
  const fnCanvas = document.getElementById('chartAlmacenFacVsNC');
  if (fnCanvas) {
    if (_chartAlmacenFacVsNC) {
      _chartAlmacenFacVsNC.destroy();
      _chartAlmacenFacVsNC = null;
    }
    _chartAlmacenFacVsNC = new Chart(fnCanvas.getContext('2d'), {
      type: 'bar',
      data: {
        labels,
        datasets: [
          {
            label: 'Facturas Emitidas',
            data: facturas,
            backgroundColor: '#10B981',
            borderRadius: 3,
          },
          {
            label: 'Notas de Crédito',
            data: notasCredito,
            backgroundColor: '#F43F5E',
            borderRadius: 3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 180 },
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: {
            position: 'bottom',
            labels: { boxWidth: 14, boxHeight: 9, padding: 12, color: xTickCol, font: { size: 10.5, weight: '700' } },
          },
          tooltip: Object.assign({}, _ALM_DARK_TOOLTIP),
        },
        scales: {
          x: { grid: { display: false }, ticks: { color: xTickCol, font: { size: 10.5, weight: '600' } } },
          y: {
            beginAtZero: true,
            grid: { color: gridCol, borderDash: [4, 4] },
            ticks: { color: xTickCol, font: { size: 10 } },
          },
        },
      },
    });
  }

  // 4. TOP SEDES POR FACTURACION (USD)
  const sedes = data.por_sede || [];
  const sdCanvas = document.getElementById('chartAlmacenTopSedes');
  if (sdCanvas) {
    if (_chartAlmacenTopSedes) {
      _chartAlmacenTopSedes.destroy();
      _chartAlmacenTopSedes = null;
    }
    _chartAlmacenTopSedes = new Chart(sdCanvas.getContext('2d'), {
      type: 'bar',
      data: {
        labels: sedes.map(s => s.sede),
        datasets: [{
          label: 'Ventas Netas (USD)',
          data: sedes.map(s => Number(s.ventas_usd || 0)),
          backgroundColor: sedes.map((s, idx) => zonaColors[String(s.zona).toUpperCase()] || fallbackPalette[idx % fallbackPalette.length]),
          borderRadius: 3,
        }],
      },
      options: {
        indexAxis: 'y',
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 180 },
        plugins: {
          legend: { display: false },
          tooltip: Object.assign({}, _ALM_DARK_TOOLTIP, {
            callbacks: {
              label(ctx) {
                const s = sedes[ctx.dataIndex];
                return ` ${_almIndFmtUSD(s.ventas_usd)} (${s.porcentaje}%) · ${_almIndFmtInt(s.facturas)} fac.`;
              },
            },
          }),
        },
        scales: {
          x: {
            beginAtZero: true,
            grid: { color: gridCol, borderDash: [4, 4] },
            ticks: {
              color: xTickCol,
              font: { size: 10 },
              callback: (v) => v >= 1000 ? '$' + Math.round(v / 1000).toLocaleString('en-US') + 'k' : '$' + v,
            },
          },
          y: {
            grid: { display: false },
            ticks: { color: xTickCol, font: { size: 10.5, weight: '600' } },
          },
        },
      },
    });
  }

  // 5. VENTAS NETAS (USD) VS UNIDADES NETAS VENDIDAS (POST-NC)
  const vuCanvas = document.getElementById('chartAlmacenVentasUnidades');
  if (vuCanvas) {
    if (_chartAlmacenVentasUnidades) {
      _chartAlmacenVentasUnidades.destroy();
      _chartAlmacenVentasUnidades = null;
    }
    const unidades = meses.map(m => Number(m.unidades || 0));
    const maxV2 = Math.max(...ventas, 100000);
    const maxQ2 = Math.max(...unidades, 1000);
    const stepV2 = maxV2 > 1200000 ? 500000 : 250000;
    const topV2 = Math.ceil((maxV2 * 1.28) / stepV2) * stepV2;
    const stepQ2 = maxQ2 > 20000 ? 5000 : 2500;
    const topQ2 = Math.ceil((maxQ2 * 1.32) / stepQ2) * stepQ2;
    const redAxisCol = isDark ? '#FCA5A5' : '#991B1B';

    const _vuLabelsPlugin = {
      id: 'almVentasUnidadesLabels',
      afterDatasetsDraw(chart) {
        const { ctx } = chart;
        const dsBar = chart.data.datasets[0];
        const metaBar = chart.getDatasetMeta(0);
        const dsLine = chart.data.datasets[1];
        const metaLine = chart.getDatasetMeta(1);
        ctx.save();
        if (metaBar && !metaBar.hidden && dsBar) {
          ctx.fillStyle = '#FFFFFF';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          metaBar.data.forEach((bar, i) => {
            const val = Number(dsBar.data[i] || 0);
            if (val <= 0) return;
            const barH = Math.abs(bar.base - bar.y);
            if (barH < 34) return;
            ctx.font = (barH < 85 ? '600 9px' : '700 9.5px') + ' "Inter", "Segoe UI", system-ui, sans-serif';
            const cy = bar.y + barH * 0.54;
            ctx.save();
            ctx.translate(bar.x, cy);
            ctx.rotate(-Math.PI / 2);
            const kLbl = val >= 1000 ? '$' + Math.round(val / 1000).toLocaleString('en-US') + 'k' : _almIndFmtUSD(val);
            ctx.fillText(barH >= 110 ? _almIndFmtUSD(val) : kLbl, 0, 0);
            ctx.restore();
          });
        }
        if (metaLine && !metaLine.hidden && dsLine) {
          ctx.font = '700 9.5px "Inter", "Segoe UI", system-ui, sans-serif';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          metaLine.data.forEach((pt, i) => {
            const q = Number(dsLine.data[i] || 0);
            const txt = _almIndFmtInt(q);
            const tw = ctx.measureText(txt).width;
            const boxW = tw + 10;
            const boxH = 17;
            const bx = pt.x - boxW / 2;
            const by = pt.y - boxH - 9;
            _almIndDrawRoundRect(ctx, bx, by, boxW, boxH, 3);
            ctx.fillStyle = '#FEF2F2';
            ctx.fill();
            ctx.lineWidth = 1;
            ctx.strokeStyle = '#FCA5A5';
            ctx.stroke();
            ctx.fillStyle = '#991B1B';
            ctx.fillText(txt, pt.x, by + boxH / 2 + 0.5);
          });
        }
        ctx.restore();
      },
    };

    _chartAlmacenVentasUnidades = new Chart(vuCanvas.getContext('2d'), {
      data: {
        labels,
        datasets: [
          {
            type: 'bar',
            label: 'Ventas Netas Post-NC (USD)',
            data: ventas,
            yAxisID: 'yVentas2',
            backgroundColor: '#2563EB',
            hoverBackgroundColor: '#1D4ED8',
            borderRadius: 3,
            barPercentage: 0.58,
            categoryPercentage: 0.82,
            order: 2,
          },
          {
            type: 'line',
            label: 'Unidades Netas Vendidas (Post-NC)',
            data: unidades,
            yAxisID: 'yUnidades2',
            borderColor: '#DC2626',
            backgroundColor: '#DC2626',
            borderWidth: 2.4,
            pointRadius: 4.5,
            pointHoverRadius: 6.5,
            pointBackgroundColor: '#DC2626',
            tension: 0.12,
            fill: false,
            order: 1,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 180 },
        layout: { padding: { top: 24, right: 10, left: 6, bottom: 2 } },
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: {
            position: 'bottom',
            labels: { boxWidth: 16, boxHeight: 9, padding: 14, color: xTickCol, font: { size: 10.5, weight: '700' } },
          },
          tooltip: Object.assign({}, _ALM_DARK_TOOLTIP, {
            callbacks: {
              label(ctx) {
                if (ctx.dataset.yAxisID === 'yVentas2') {
                  return ' Ventas Netas (Post-NC): ' + _almIndFmtUSD(ctx.parsed.y) + ' USD';
                }
                return ' Unidades Netas (Post-NC): ' + _almIndFmtInt(ctx.parsed.y) + ' und.';
              },
            },
          }),
        },
        scales: {
          x: {
            grid: { display: false },
            border: { color: '#CBD5E1' },
            ticks: { color: xTickCol, font: { size: 11, weight: '600' }, padding: 4 },
          },
          yVentas2: {
            type: 'linear',
            position: 'left',
            min: 0,
            max: topV2,
            grid: { color: gridCol, borderDash: [4, 4] },
            border: { color: '#93C5FD' },
            ticks: {
              stepSize: stepV2,
              color: barAxisCol,
              font: { size: 10, weight: '600' },
              callback: (v) => v >= 1000 ? '$' + Math.round(v / 1000).toLocaleString('en-US') + 'k' : '$' + v,
            },
          },
          yUnidades2: {
            type: 'linear',
            position: 'right',
            min: 0,
            max: topQ2,
            grid: { drawOnChartArea: false },
            border: { color: '#FCA5A5' },
            ticks: {
              stepSize: stepQ2,
              color: redAxisCol,
              font: { size: 10, weight: '600' },
              callback: (v) => Number(v).toLocaleString('en-US'),
            },
          },
        },
      },
      plugins: [_vuLabelsPlugin],
    });
  }

  // Tabla resumen compacta
  const tb = document.getElementById('alm-ind-tbody');
  const tf = document.getElementById('alm-ind-tfoot');
  if (tb) {
    tb.innerHTML = meses
      .map(
        (m) => `
      <tr class="hover:bg-slate-50">
        <td class="px-3 py-2 font-bold text-slate-800">${m.label} ${data.anio}</td>
        <td class="px-3 py-2 text-right font-semibold text-blue-700 tabular-nums">${_almIndFmtUSD(m.ventas_usd)}</td>
        <td class="px-3 py-2 text-right font-semibold text-emerald-700 tabular-nums">${_almIndFmtInt(m.facturas || 0)}</td>
        <td class="px-3 py-2 text-right font-semibold text-rose-700 tabular-nums">${_almIndFmtInt(m.notas_credito || 0)}</td>
        <td class="px-3 py-2 text-right text-slate-600 tabular-nums">${_almIndFmtInt(m.unidades)}</td>
        <td class="px-3 py-2 text-right text-slate-600 tabular-nums">${_almIndFmtUSD(m.ticket_prom_fac_usd || 0)}</td>
      </tr>`
      )
      .join('');
  }
  if (tf) {
    tf.innerHTML = `
      <tr>
        <td class="px-3 py-2.5 uppercase">Total Acumulado</td>
        <td class="px-3 py-2.5 text-right text-blue-800 tabular-nums">${_almIndFmtUSD(data.total_ventas_usd)}</td>
        <td class="px-3 py-2.5 text-right text-emerald-800 tabular-nums">${_almIndFmtInt(totFac)}</td>
        <td class="px-3 py-2.5 text-right text-rose-800 tabular-nums">${_almIndFmtInt(totNC)}</td>
        <td class="px-3 py-2.5 text-right tabular-nums">${_almIndFmtInt(data.total_unidades)}</td>
        <td class="px-3 py-2.5 text-right tabular-nums">${_almIndFmtUSD(data.ticket_prom_fac_usd || 0)}</td>
      </tr>`;
  }
}

function descargarGraficaIndicadoresAlmacen() {
  const srcCanvas = document.getElementById('chartIndicadoresAlmacen');
  if (!srcCanvas || !_almIndLastData) return;

  const padTop = 96;
  const padSide = 28;
  const padBottom = 24;
  const out = document.createElement('canvas');
  out.width = srcCanvas.width + padSide * 2;
  out.height = srcCanvas.height + padTop + padBottom;
  const ctx = out.getContext('2d');

  ctx.fillStyle = '#FFFFFF';
  ctx.fillRect(0, 0, out.width, out.height);

  ctx.fillStyle = '#0F172A';
  ctx.font = 'bold 26px "Inter", "Segoe UI", sans-serif';
  ctx.textAlign = 'center';
  ctx.fillText('INDICADORES DE ALMACEN', out.width / 2, 36);

  const regTxt = document.getElementById('alm-ind-registro')?.textContent || '';
  ctx.fillStyle = '#64748B';
  ctx.font = '500 13.5px "Inter", "Segoe UI", sans-serif';
  ctx.fillText(regTxt, out.width / 2, 62);

  const subTxt = document.getElementById('alm-ind-subtitulo')?.textContent || '';
  ctx.fillStyle = '#1E293B';
  ctx.font = '600 15.5px "Inter", "Segoe UI", sans-serif';
  ctx.fillText(subTxt, out.width / 2, 86);

  ctx.drawImage(srcCanvas, padSide, padTop);

  const link = document.createElement('a');
  link.download = `indicadores_almacen_${_almIndLastData.anio}_${_almIndLastData.corte}.png`;
  link.href = out.toDataURL('image/png', 1.0);
  link.click();
}
// [MODULO_INDICADORES_ALMACEN_END]
