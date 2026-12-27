async function cargarHistorico(forzar = false) {
  const qs = new URLSearchParams({
    ubi: document.getElementById('f-ubi').value, zona: document.getElementById('f-zona').value,
    estado_asesor: document.getElementById('f-estado-ase').value, linea: document.getElementById('f-linea').value,
    asesor: document.getElementById('f-asesor').value, usuario: document.getElementById('f-usuario').value,
    reglas: aplicarReglas ? '1' : '0'
  }).toString();

  if (!forzar && lastHistorico && lastHistQuery === qs) { renderVistaHistorico(); return; }
  const res = await fetch('/api/historico?' + qs);
  const data = await res.json();
  if (data.detail || data.error) { mostrarAlerta(data.detail || data.error, true); return; }
  lastHistorico = data; lastHistQuery = qs;
  renderVistaHistorico();
}

function renderVistaHistorico() {
  if (!lastHistorico) return;
  const hk = lastHistorico.kpis || {}, series = lastHistorico.series || [];
  document.getElementById('hkpi-tot-cot').textContent = fmtUSD0(hk.tot_cotizado_usd);
  document.getElementById('hkpi-prom-cot').textContent = `Prom. mensual: ${fmtUSD0(hk.prom_mensual_cot_usd)}`;
  document.getElementById('hkpi-tot-neto').textContent = fmtUSD0(hk.tot_neto_usd);
  document.getElementById('hkpi-prom-neto').textContent = `Prom. mensual: ${fmtUSD0(hk.prom_mensual_neto_usd)}`;
  document.getElementById('hkpi-docs').textContent = `${fmtInt(hk.tot_cot_docs)} / ${fmtInt(hk.tot_ped_docs)}`;
  document.getElementById('hkpi-meses').textContent = `Cotizaciones / Pedidos (${hk.meses_cargados || 0} meses)`;
  document.getElementById('hkpi-mejor-mes').textContent = hk.mejor_mes || '-';
  document.getElementById('hkpi-mejor-usd').textContent = fmtUSD0(hk.mejor_mes_usd);

  const vMom = hk.ultimo_var_mom_pct, elVar = document.getElementById('hkpi-var-mom');
  if (vMom !== null && vMom !== undefined) {
    elVar.textContent = `${vMom >= 0 ? '+' : ''}${vMom}%`;
    elVar.className = `text-2xl font-bold mt-1 ${vMom >= 0 ? 'text-emerald-700' : 'text-rose-700'}`;
  } else { elVar.textContent = 'N/D'; elVar.className = 'text-2xl font-bold text-slate-900 mt-1'; }
  document.getElementById('hkpi-ultimo-mes').textContent = `Ultimo mes: ${hk.ultimo_mes || '-'}`;

  document.getElementById('tbody-historico').innerHTML = [...series].reverse().map(r => {
    const vc = (r.var_mom_pct !== null && r.var_mom_pct !== undefined)
      ? `<span class="font-semibold ${r.var_mom_pct >= 0 ? 'text-emerald-700' : 'text-rose-700'}">${r.var_mom_pct >= 0 ? '+' : ''}${r.var_mom_pct}%</span>` : '<span class="text-slate-400">-</span>';
    return `<tr onclick="irAPeriodoMes('${escHtml(r.periodo_key)}')" class="cursor-pointer hover:bg-sky-50">
      <td class="px-2.5 py-2 font-mono font-bold text-brand-teal whitespace-nowrap">${escHtml(r.mes)}</td>
      <td class="px-2.5 py-2 text-right">${fmtInt(r.cot_docs)}</td>
      <td class="px-2.5 py-2 text-right font-semibold whitespace-nowrap">${fmtUSD0(r.monto_cotizado_usd)}</td>
      <td class="px-2.5 py-2 text-right text-slate-600 whitespace-nowrap">${fmtUSD(r.ticket_prom_usd)}</td>
      <td class="px-2.5 py-2 text-right font-semibold">${r.conv_cot_pct}%</td>
      <td class="px-2.5 py-2 text-right">${fmtInt(r.ped_docs)}</td>
      <td class="px-2.5 py-2 text-right whitespace-nowrap">${fmtUSD0(r.monto_pedido_usd)}</td>
      <td class="px-2.5 py-2 text-right text-brand-teal whitespace-nowrap">${fmtUSD0(r.monto_facturado_bruto_usd)}</td>
      <td class="px-2.5 py-2 text-right text-rose-700 whitespace-nowrap">${fmtUSD0(r.monto_nc_usd)}</td>
      <td class="px-2.5 py-2 text-right font-bold text-emerald-700 whitespace-nowrap">${fmtUSD0(r.monto_neto_post_nc_usd)}</td>
      <td class="px-2.5 py-2 text-right whitespace-nowrap">${vc}</td></tr>`;
  }).join('') || '<tr><td colspan="11" class="p-4 text-center text-slate-500">Sin datos historicos.</td></tr>';

  const _mesesLbl = series.map(x => x.mes);
  const _pctFactPedUsd = series.map(x => {
    const ped = Number(x.monto_pedido_usd || 0);
    const fac = Number(x.monto_neto_post_nc_usd || 0);
    return ped > 0 ? Number(((fac / ped) * 100).toFixed(1)) : 0;
  });
  const _pctCotFactUsd = series.map(x => Number(x.conv_cot_pct || 0));
  const _pctPedCotDocs = series.map(x => {
    const c = Number(x.cot_docs || 0);
    const p = Number(x.ped_docs || 0);
    return c > 0 ? Number(((p / c) * 100).toFixed(1)) : 0;
  });

  const _onClickMesHist = (evt, elems) => {
    if (elems && elems.length > 0) {
      const row = series[elems[0].index];
      if (row && row.periodo_key) irAPeriodoMes(row.periodo_key);
    }
  };

  renderChart('chartHistMontos', {
    type: 'bar',
    data: {
      labels: _mesesLbl,
      datasets: [
        {
          label: 'Cotizado USD',
          data: series.map(x => Number(x.monto_cotizado_usd || 0)),
          backgroundColor: 'rgba(203, 213, 225, 0.85)',
          hoverBackgroundColor: '#94A3B8',
          borderRadius: 5,
          borderSkipped: false,
          maxBarThickness: 28,
          yAxisID: 'y',
          order: 3
        },
        {
          label: 'Pedido USD',
          data: series.map(x => Number(x.monto_pedido_usd || 0)),
          backgroundColor: '#074F69',
          hoverBackgroundColor: '#0F172A',
          borderRadius: 5,
          borderSkipped: false,
          maxBarThickness: 28,
          yAxisID: 'y',
          order: 3
        },
        {
          label: 'Facturado Neto Post-NC',
          data: series.map(x => Number(x.monto_neto_post_nc_usd || 0)),
          backgroundColor: '#059669',
          hoverBackgroundColor: '#047857',
          borderRadius: 5,
          borderSkipped: false,
          maxBarThickness: 28,
          yAxisID: 'y',
          order: 3
        },
        {
          label: '% Facturado / Pedido (USD)',
          type: 'line',
          data: _pctFactPedUsd,
          borderColor: '#D97706',
          backgroundColor: '#D97706',
          borderWidth: 2.2,
          pointRadius: 0,
          pointHoverRadius: 5,
          pointBackgroundColor: '#D97706',
          pointBorderColor: '#FFFFFF',
          pointBorderWidth: 1.5,
          tension: 0.35,
          yAxisID: 'y1',
          order: 1
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      onClick: _onClickMesHist,
      interaction: { mode: 'index', intersect: false },
      layout: { padding: { top: 4, right: 8, left: 2, bottom: 0 } },
      plugins: {
        legend: {
          position: 'top',
          align: 'end',
          labels: {
            usePointStyle: true,
            pointStyle: 'circle',
            boxWidth: 7,
            boxHeight: 7,
            padding: 12,
            color: '#475569',
            font: { size: 10.5, weight: '600' },
          generateLabels: (chart) => {
            const base = Chart.defaults.plugins.legend.labels.generateLabels(chart);
            return base.map(item => {
              const visible = chart.isDatasetVisible(item.datasetIndex);
              const limpio = String(item.text || '').replace(/\s*\(clic para ver\)/i, '').trim();
              if (!visible) {
                return {
                  ...item,
                  hidden: false,
                  text: '+ Ver ' + limpio,
                  fontColor: '#94A3B8',
                  fillStyle: '#FFFFFF',
                  strokeStyle: '#94A3B8',
                  lineWidth: 1.5
                };
              }
              return { ...item, hidden: false, text: limpio };
            });
          }
          }
        },
        tooltip: {
          backgroundColor: '#0F172A',
          titleColor: '#F8FAFC',
          bodyColor: '#E2E8F0',
          borderColor: '#334155',
          borderWidth: 1,
          padding: 10,
          cornerRadius: 8,
          boxPadding: 5,
          usePointStyle: true,
          callbacks: {
            label: (ctx) => ctx.dataset.yAxisID === 'y1'
              ? ` ${ctx.dataset.label}: ${Number(ctx.parsed.y || 0).toFixed(1)}%`
              : ` ${ctx.dataset.label}: ${fmtUSD0(ctx.parsed.y)}`,
            afterBody: (items) => {
              if (!items || !items.length) return '';
              const i = items[0].dataIndex;
              return `Conv. Cot -> Facturado (USD): ${_pctCotFactUsd[i].toFixed(1)}%`;
            }
          }
        }
      },
      scales: {
        x: {
          border: { display: false },
          grid: { display: false },
          ticks: { color: '#475569', font: { size: 10.5, weight: '600' } }
        },
        y: {
          beginAtZero: true,
          border: { display: false },
          grid: { color: '#F1F5F9' },
          ticks: { color: '#64748B', font: { size: 10 }, callback: v => fmtUSDk(v) }
        },
        y1: {
          beginAtZero: true,
          max: 110,
          position: 'right',
          border: { display: false },
          grid: { drawOnChartArea: false },
          ticks: { color: '#D97706', font: { size: 10, weight: '600' }, callback: v => v + '%' }
        }
      }
    }
  });

  renderChart('chartHistDocs', {
    type: 'bar',
    data: {
      labels: _mesesLbl,
      datasets: [
        {
          label: 'Cotizaciones (Docs)',
          data: series.map(x => Number(x.cot_docs || 0)),
          backgroundColor: 'rgba(203, 213, 225, 0.8)',
          hoverBackgroundColor: '#94A3B8',
          borderRadius: 5,
          borderSkipped: false,
          maxBarThickness: 28,
          yAxisID: 'y',
          order: 3
        },
        {
          label: 'Pedidos (Docs)',
          data: series.map(x => Number(x.ped_docs || 0)),
          backgroundColor: 'rgba(7, 79, 105, 0.85)',
          hoverBackgroundColor: '#074F69',
          borderRadius: 5,
          borderSkipped: false,
          maxBarThickness: 28,
          yAxisID: 'y',
          order: 3
        },
        {
          label: '% Cot -> Facturado (USD)',
          type: 'line',
          data: _pctCotFactUsd,
          borderColor: '#D97706',
          backgroundColor: '#D97706',
          borderWidth: 2.4,
          pointRadius: 0,
          pointHoverRadius: 5,
          pointBackgroundColor: '#D97706',
          pointBorderColor: '#FFFFFF',
          pointBorderWidth: 1.5,
          tension: 0.35,
          yAxisID: 'y1',
          order: 1
        },
        {
          label: '% Facturado / Pedido (USD)',
          type: 'line',
          data: _pctFactPedUsd,
          borderColor: '#059669',
          backgroundColor: '#059669',
          borderDash: [4, 4],
          borderWidth: 2,
          pointRadius: 0,
          pointHoverRadius: 5,
          pointBackgroundColor: '#059669',
          pointBorderColor: '#FFFFFF',
          pointBorderWidth: 1.5,
          tension: 0.35,
          yAxisID: 'y1',
          order: 2
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      onClick: _onClickMesHist,
      interaction: { mode: 'index', intersect: false },
      layout: { padding: { top: 4, right: 8, left: 2, bottom: 0 } },
      plugins: {
        legend: {
          position: 'top',
          align: 'end',
          labels: {
            usePointStyle: true,
            pointStyle: 'circle',
            boxWidth: 7,
            boxHeight: 7,
            padding: 12,
            color: '#475569',
            font: { size: 10.5, weight: '600' },
          generateLabels: (chart) => {
            const base = Chart.defaults.plugins.legend.labels.generateLabels(chart);
            return base.map(item => {
              const visible = chart.isDatasetVisible(item.datasetIndex);
              const limpio = String(item.text || '').replace(/\s*\(clic para ver\)/i, '').trim();
              if (!visible) {
                return {
                  ...item,
                  hidden: false,
                  text: '+ Ver ' + limpio,
                  fontColor: '#94A3B8',
                  fillStyle: '#FFFFFF',
                  strokeStyle: '#94A3B8',
                  lineWidth: 1.5
                };
              }
              return { ...item, hidden: false, text: limpio };
            });
          }
          }
        },
        tooltip: {
          backgroundColor: '#0F172A',
          titleColor: '#F8FAFC',
          bodyColor: '#E2E8F0',
          borderColor: '#334155',
          borderWidth: 1,
          padding: 10,
          cornerRadius: 8,
          boxPadding: 5,
          usePointStyle: true,
          callbacks: {
            label: (ctx) => ctx.dataset.yAxisID === 'y1'
              ? ` ${ctx.dataset.label}: ${Number(ctx.parsed.y || 0).toFixed(1)}%`
              : ` ${ctx.dataset.label}: ${fmtInt(ctx.parsed.y)}`,
            afterBody: (items) => {
              if (!items || !items.length) return '';
              const i = items[0].dataIndex;
              return `Ratio Pedidos / Cotiz. (Docs): ${_pctPedCotDocs[i].toFixed(1)}%`;
            }
          }
        }
      },
      scales: {
        x: {
          border: { display: false },
          grid: { display: false },
          ticks: { color: '#475569', font: { size: 10.5, weight: '600' } }
        },
        y: {
          beginAtZero: true,
          border: { display: false },
          grid: { color: '#F1F5F9' },
          ticks: { color: '#64748B', font: { size: 10 } }
        },
        y1: {
          beginAtZero: true,
          max: 110,
          position: 'right',
          border: { display: false },
          grid: { drawOnChartArea: false },
          ticks: { color: '#D97706', font: { size: 10, weight: '600' }, callback: v => v + '%' }
        }
      }
    }
  });
}

/* === [MODULO_MATRIZ_ANUAL_2026_START] === */
let _matriz2026Cache = null;
let _matriz2026Query = '';
let _matriz2026ZonaLocal = '';
let _matriz2026EstadoLocal = '';
let _matrizModoVista = '2026'; // '2026' | '2025' | 'YOY'
let _histEmbudoAnioFiltro = 'ALL'; // 'ALL' | '2026' | '2025'
let _histRawBackup = null;

function _m26Esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function _m26USD0(n) {
  const v = Number(n || 0);
  const sign = v < 0 ? '-' : '';
  return sign + '$' + Math.abs(Math.round(v)).toLocaleString('en-US');
}

function _m26USDk(n) {
  const v = Number(n || 0);
  if (Math.abs(v) < 1000) return _m26USD0(v);
  return (v < 0 ? '-' : '') + '$' + (Math.abs(v) / 1000).toFixed(1) + 'k';
}

function _obtenerSelectPeriodoGlobal() {
  return document.getElementById('f-periodo')
    || document.getElementById('periodo')
    || Array.from(document.querySelectorAll('select')).find(s =>
      Array.from(s.options || []).some(o => o.value === 'HISTORICO' || String(o.value).startsWith('ANIO_'))
    ) || null;
}

function _pintarBotonesModoMatriz() {
  ['2026', '2025', 'YOY'].forEach(m => {
    const b = document.getElementById('m26-modo-' + m);
    if (!b) return;
    b.className = (m === _matrizModoVista)
      ? 'px-3 py-1.5 bg-brand-teal text-white' + (m !== '2026' ? ' border-l border-slate-300' : '')
      : 'px-3 py-1.5 bg-white text-slate-700 hover:bg-slate-100' + (m !== '2026' ? ' border-l border-slate-300' : '');
  });
}

function _asegurarBarraAnioEmbudoHistorico() {
  const vista = document.getElementById('vista-historico');
  if (!vista || document.getElementById('bar-hist-embudo-anio')) return;
  const kpiSec = document.getElementById('hkpi-tot-cot')?.closest('section');
  if (!kpiSec) return;

  const bar = document.createElement('div');
  bar.id = 'bar-hist-embudo-anio';
  bar.className = 'flex flex-wrap items-center justify-between gap-2 bg-white rounded-xl shadow-sm border border-slate-200 px-4 py-2.5';
  bar.innerHTML = `
    <div>
      <span class="text-xs font-bold text-slate-800 uppercase">Embudo Historico Mensual (Cotizaciones &rarr; Pedidos &rarr; Facturacion)</span>
      <span id="lbl-hist-embudo-rango" class="ml-2 text-[11px] font-semibold text-brand-teal">Mostrando 24 meses</span>
    </div>
    <div class="inline-flex rounded-lg border border-slate-300 overflow-hidden text-xs font-bold">
      <button type="button" id="h-emb-ALL" onclick="cambiarAnioEmbudoHistorico('ALL')" class="px-3 py-1 bg-brand-dark text-white">24 Meses (25+26)</button>
      <button type="button" id="h-emb-2026" onclick="cambiarAnioEmbudoHistorico('2026')" class="px-3 py-1 bg-white text-slate-700 hover:bg-slate-100 border-l border-slate-300">Solo 2026</button>
      <button type="button" id="h-emb-2025" onclick="cambiarAnioEmbudoHistorico('2025')" class="px-3 py-1 bg-white text-slate-700 hover:bg-slate-100 border-l border-slate-300">Solo 2025</button>
    </div>`;
  kpiSec.insertAdjacentElement('beforebegin', bar);
}

function _aplicarRenderEmbudoFiltrado() {
  if (!_histRawBackup || typeof _origRenderVistaHistoricoRef !== 'function') return;
  _asegurarBarraAnioEmbudoHistorico();

  ['ALL', '2026', '2025'].forEach(k => {
    const b = document.getElementById('h-emb-' + k);
    if (!b) return;
    b.className = (k === _histEmbudoAnioFiltro)
      ? 'px-3 py-1 bg-brand-dark text-white' + (k !== 'ALL' ? ' border-l border-slate-300' : '')
      : 'px-3 py-1 bg-white text-slate-700 hover:bg-slate-100' + (k !== 'ALL' ? ' border-l border-slate-300' : '');
  });

  const fullSeries = _histRawBackup.series || [];
  const seriesFilt = (_histEmbudoAnioFiltro === 'ALL')
    ? fullSeries
    : fullSeries.filter(r => String(r.mes || '').startsWith(_histEmbudoAnioFiltro));

  const nMeses = seriesFilt.length;
  let totCot = 0, totNeto = 0, totCotDocs = 0, totPedDocs = 0;
  let mejorMes = '-', mejorUsd = 0;
  seriesFilt.forEach(r => {
    const cUsd = Number(r.monto_cotizado_usd || 0);
    const nUsd = Number(r.monto_neto_post_nc_usd || 0);
    totCot += cUsd;
    totNeto += nUsd;
    totCotDocs += Number(r.cot_docs || 0);
    totPedDocs += Number(r.ped_docs || 0);
    if (nUsd > mejorUsd) {
      mejorUsd = nUsd;
      mejorMes = r.mes || '-';
    }
  });
  const ultRow = nMeses > 0 ? seriesFilt[nMeses - 1] : null;
  const kpisCalc = {
    tot_cotizado_usd: totCot,
    prom_mensual_cot_usd: nMeses > 0 ? (totCot / nMeses) : 0,
    tot_neto_usd: totNeto,
    prom_mensual_neto_usd: nMeses > 0 ? (totNeto / nMeses) : 0,
    tot_cot_docs: totCotDocs,
    tot_ped_docs: totPedDocs,
    meses_cargados: nMeses,
    mejor_mes: mejorMes,
    mejor_mes_usd: mejorUsd,
    ultimo_mes: ultRow ? ultRow.mes : '-',
    ultimo_var_mom_pct: ultRow ? ultRow.var_mom_pct : null,
  };

  const lblR = document.getElementById('lbl-hist-embudo-rango');
  if (lblR) {
    lblR.textContent = _histEmbudoAnioFiltro === 'ALL'
      ? `Mostrando ${nMeses} meses (2025 + 2026)`
      : `Filtrado a Anio ${_histEmbudoAnioFiltro} (${nMeses} meses)`;
  }

  lastHistorico = { ..._histRawBackup, kpis: kpisCalc, series: seriesFilt };
  _origRenderVistaHistoricoRef();
}

window.cambiarAnioEmbudoHistorico = function (anioKey) {
  _histEmbudoAnioFiltro = anioKey || 'ALL';
  _aplicarRenderEmbudoFiltrado();
  if (anioKey === '2025' || anioKey === '2026') {
    window.cambiarModoMatrizAnual(anioKey);
  }
};

window.cambiarModoMatrizAnual = function (modo) {
  _matrizModoVista = modo || '2026';
  _pintarBotonesModoMatriz();
  cargarMatrizAnual2026(true);
};

function filtrarEstadoMatriz2026(est) {
  _matriz2026EstadoLocal = est || '';
  ['', 'ACTIVO', 'INACTIVO'].forEach(k => {
    const b = document.getElementById('m26-e-' + (k || 'ALL'));
    if (!b) return;
    b.className = (k === _matriz2026EstadoLocal)
      ? 'px-2.5 py-1.5 bg-brand-dark text-white'
      : 'px-2.5 py-1.5 bg-white text-slate-700 hover:bg-slate-100';
  });
  renderMatrizAnual2026();
}

function filtrarZonaMatriz2026(z) {
  _matriz2026ZonaLocal = z || '';
  ['', 'CENTRO', 'NORTE', 'SUR'].forEach(k => {
    const b = document.getElementById('m26-z-' + (k || 'ALL'));
    if (!b) return;
    b.className = (k === _matriz2026ZonaLocal)
      ? 'px-2.5 py-1.5 bg-brand-dark text-white'
      : 'px-2.5 py-1.5 bg-white text-slate-700 hover:bg-slate-100';
  });
  renderMatrizAnual2026();
}

function _sincronizarEstadoConPeriodoGlobal(esCambioExplicito) {
  const selPer = _obtenerSelectPeriodoGlobal();
  if (!selPer) return;
  const val = String(selPer.value || '').trim().toUpperCase();

  if (val === 'ANIO_2025' || val.startsWith('2025_') || val.startsWith('2025-')) {
    _matrizModoVista = '2025';
    _histEmbudoAnioFiltro = '2025';
    _pintarBotonesModoMatriz();
    if (esCambioExplicito && val.length === 7 && val.slice(5, 7).match(/^\d{2}$/)) {
      const selMesYoy = document.getElementById('yoy-f-mes');
      if (selMesYoy) selMesYoy.value = String(Number(val.slice(5, 7)));
    } else if (esCambioExplicito && val === 'ANIO_2025') {
      const selMesYoy = document.getElementById('yoy-f-mes');
      if (selMesYoy) selMesYoy.value = '0';
    }
  } else if (val === 'ANIO_2026') {
    _matrizModoVista = '2026';
    _histEmbudoAnioFiltro = '2026';
    _pintarBotonesModoMatriz();
    if (esCambioExplicito) {
      const selMesYoy = document.getElementById('yoy-f-mes');
      if (selMesYoy) selMesYoy.value = '0';
    }
  } else if (val === 'HISTORICO') {
    _histEmbudoAnioFiltro = 'ALL';
    if (esCambioExplicito) {
      const selMesYoy = document.getElementById('yoy-f-mes');
      if (selMesYoy) selMesYoy.value = '0';
    }
  } else if (esCambioExplicito && (val.startsWith('2026_') || val.startsWith('2026-'))) {
    _matrizModoVista = '2026';
    _histEmbudoAnioFiltro = '2026';
    _pintarBotonesModoMatriz();
  }
}

async function cargarMatrizAnual2026(forzar = false) {
  const anioBackend = (_matrizModoVista === '2025') ? '2025' : '2026';
  const incAmbos = (_matrizModoVista === 'YOY') ? '1' : '0';

  const qs = new URLSearchParams({
    anio: anioBackend,
    incluir_ambos_anios: incAmbos,
    ubi: document.getElementById('f-ubi')?.value || '',
    zona: document.getElementById('f-zona')?.value || '',
    estado_asesor: document.getElementById('f-estado-ase')?.value || '',
    asesor: document.getElementById('f-asesor')?.value || '',
    reglas: (typeof aplicarReglas !== 'undefined' && aplicarReglas) ? '1' : '0',
  }).toString();

  const cacheTag = `${_matrizModoVista}::${qs}`;
  if (!forzar && _matriz2026Cache && _matriz2026Query === cacheTag) {
    renderMatrizAnual2026();
    return;
  }

  try {
    const res = await fetch('/api/historico/matriz-anual-2026?' + qs, { credentials: 'same-origin' });
    const data = await res.json();
    if (!data || !data.ok) return;
    _matriz2026Cache = data;
    _matriz2026Query = cacheTag;
    renderMatrizAnual2026();
  } catch (err) {
    console.error('Error cargando Matriz Anual:', err);
  }
}

function _m26BadgeCelda(sem, esVivo) {
  if (sem === 'verde') return esVivo ? 'bg-emerald-100 text-emerald-900 border border-emerald-300' : 'bg-emerald-50 text-emerald-800';
  if (sem === 'ambar') return esVivo ? 'bg-amber-100 text-amber-900 border border-amber-300' : 'bg-amber-50 text-amber-800';
  if (sem === 'rojo') return esVivo ? 'bg-rose-100 text-rose-900 border border-rose-300' : 'bg-rose-50 text-rose-800';
  return 'bg-slate-50 text-slate-500';
}

function renderMatrizAnual2026() {
  const data = _matriz2026Cache;
  if (!data) return;
  _pintarBotonesModoMatriz();

  const esModo2025 = (_matrizModoVista === '2025');
  const esModoYoY = (_matrizModoVista === 'YOY');
  const tieneMetas = Boolean(data.tiene_metas_anio);
  const mesVivo = esModo2025 ? 0 : Number(data.mes_en_vivo || 0);
  const mesVivo26 = Number(data.mes_vivo_2026 || 12);
  const diaCorte26 = Number(data.dia_corte_2026 || 5);

  let filas = (data.filas || []).filter(r => {
    if (_matriz2026ZonaLocal && r.ubi !== _matriz2026ZonaLocal) return false;
    if (_matriz2026EstadoLocal && r.estado !== _matriz2026EstadoLocal) return false;
    return true;
  });

  const cntActivos = filas.filter(r => r.estado === 'ACTIVO').length;
  const cntInactivos = filas.filter(r => r.estado !== 'ACTIVO').length;

  let ytdVenta = 0, ytdCosto = 0, ytdMeta = 0, vivoVenta = 0, vivoMeta = 0, vivoEsp = 0;
  let tot25Corte = 0, tot26Ytd = 0, dic25Venta = 0, dic25Costo = 0;
  const totMensual = Array.from({ length: 12 }, () => ({ venta: 0, costo: 0, meta: 0, v25_comp: 0, v26: 0 }));

  filas.forEach(r => {
    ytdVenta += Number(r.venta_ytd_usd || 0);
    ytdCosto += Number(r.costo_ytd_usd || 0);
    ytdMeta += Number(r.meta_ytd_usd || 0);
    vivoEsp += Number(r.meta_esp_vivo_usd || 0);
    tot25Corte += Number(r.venta_2025_corte_usd || 0);
    tot26Ytd += Number(r.venta_2026_ytd_usd || 0);

    (r.meses || []).forEach((m, idx) => {
      totMensual[idx].venta += Number(m.venta_usd || 0);
      totMensual[idx].costo += Number(m.costo_usd || 0);
      totMensual[idx].meta += Number(m.meta_usd || 0);
      totMensual[idx].v25_comp += Number(m.venta_2025_comp_usd || 0);
      totMensual[idx].v26 += Number(m.venta_2026_usd || 0);
      if (Number(m.mes) === mesVivo && mesVivo > 0) {
        vivoVenta += Number(m.venta_usd || 0);
        vivoMeta += Number(m.meta_usd || 0);
      }
      if (idx === 11) {
        dic25Venta += Number(m.venta_usd || 0);
        dic25Costo += Number(m.costo_usd || 0);
      }
    });
  });

  const mgFiltrado = ytdVenta > 0 ? (((ytdVenta - ytdCosto) / ytdVenta) * 100).toFixed(1) : '0.0';
  const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
  const elBrecha = document.getElementById('m26-kpi-vivo-brecha');

  // Actualizar encabezados y 5 KPIs segun el modo activo (2026 vs 2025 vs YoY)
  if (esModo2025) {
    setTxt('m26-titulo-sec', 'Matriz Anual 2025 - Mostrador (Ventas Netas Cerradas por Mes y Asesor Ene - Dic 2025)');
    setTxt('m26-subtitulo-sec', '12 meses cerrados de 2025 sin IGV. Cada celda muestra la venta mensual del asesor y su margen bruto % (Verde >=38%, Ambar 30-37.9%, Rojo <30%).');

    let mejorIdx = 0;
    totMensual.forEach((tm, idx) => { if (tm.venta > totMensual[mejorIdx].venta) mejorIdx = idx; });
    const labelsRef = data.meses_labels || ['Ene','Feb','Mar','Abr','May','Jun','Jul','Ago','Sep','Oct','Nov','Dic'];
    const mgDic25 = dic25Venta > 0 ? (((dic25Venta - dic25Costo) / dic25Venta) * 100).toFixed(1) : '0.0';
    const yoyGlobal = tot25Corte > 0 ? (((tot26Ytd - tot25Corte) / tot25Corte) * 100).toFixed(1) : null;

    setTxt('m26-lbl-kpi1', 'Facturado Total 2025 (12M)');
    setTxt('m26-kpi-ytd', _m26USD0(ytdVenta));
    setTxt('m26-kpi-mg', `Margen global 2025: ${mgFiltrado}%`);

    setTxt('m26-lbl-kpi2', 'Promedio Mensual 2025');
    setTxt('m26-kpi-meta', _m26USD0(ytdVenta / 12));
    setTxt('m26-kpi-cumpl', `Mejor mes: ${labelsRef[mejorIdx]} 2025 (${_m26USDk(totMensual[mejorIdx].venta)})`);

    setTxt('m26-lbl-kpi3', 'Equipo Mostrador 2025');
    setTxt('m26-kpi-falta-anio', `${filas.length} asesores`);
    const elK3 = document.getElementById('m26-kpi-falta-anio');
    if (elK3) elK3.className = 'text-lg font-bold text-slate-900 mt-0.5';
    setTxt('m26-kpi-asesores', `${cntActivos} activos hoy, ${cntInactivos} inactivos`);

    setTxt('m26-lbl-kpi4', 'Cierre Diciembre 2025');
    setTxt('m26-kpi-vivo-venta', _m26USD0(dic25Venta));
    setTxt('m26-kpi-vivo-meta', `Mes completo cerrado | Mg: ${mgDic25}%`);

    setTxt('m26-lbl-kpi5', 'Evolucion Hacia 2026 (Corte)');
    if (elBrecha) {
      const diffY = tot26Ytd - tot25Corte;
      elBrecha.textContent = yoyGlobal !== null ? `${Number(yoyGlobal) >= 0 ? '+' : ''}${yoyGlobal}% YoY` : 'N/D';
      elBrecha.className = `text-lg font-bold mt-0.5 ${diffY >= 0 ? 'text-emerald-700' : 'text-rose-700'}`;
    }
    setTxt('m26-kpi-vivo-corte', `2026 al corte: ${_m26USD0(tot26Ytd)} vs ${_m26USD0(tot25Corte)}`);
  } else if (esModoYoY) {
    setTxt('m26-titulo-sec', 'Matriz Comparativa 2026 vs. 2025 por Mes y Asesor (% Variacion Interanual YoY)');
    setTxt('m26-subtitulo-sec', `Cada celda muestra la venta 2026 arriba y la variacion % YoY contra el mismo mes de 2025 debajo (Dic comparado al dia ${String(diaCorte26).padStart(2, '0')}).`);

    const diffY = tot26Ytd - tot25Corte;
    const pctY = tot25Corte > 0 ? (((tot26Ytd - tot25Corte) / tot25Corte) * 100).toFixed(1) : '0.0';
    const dic26V = totMensual[mesVivo26 - 1]?.v26 || 0;
    const dic25C = totMensual[mesVivo26 - 1]?.v25_comp || 0;
    const pctDic = dic25C > 0 ? (((dic26V - dic25C) / dic25C) * 100).toFixed(1) : '0.0';

    setTxt('m26-lbl-kpi1', 'Facturado 2026 (Al Corte)');
    setTxt('m26-kpi-ytd', _m26USD0(tot26Ytd));
    setTxt('m26-kpi-mg', `Margen 2026: ${mgFiltrado}%`);

    setTxt('m26-lbl-kpi2', 'Facturado 2025 (Mismo Corte)');
    setTxt('m26-kpi-meta', _m26USD0(tot25Corte));
    setTxt('m26-kpi-cumpl', 'Ene-Nov completos + Dic D01-' + String(diaCorte26).padStart(2, '0'));

    setTxt('m26-lbl-kpi3', 'Diferencia Neta YoY ($)');
    setTxt('m26-kpi-falta-anio', (diffY >= 0 ? '+' : '') + _m26USD0(diffY));
    const elK3 = document.getElementById('m26-kpi-falta-anio');
    if (elK3) elK3.className = `text-lg font-bold mt-0.5 ${diffY >= 0 ? 'text-emerald-700' : 'text-rose-700'}`;
    setTxt('m26-kpi-asesores', `${filas.length} asesores comparados`);

    setTxt('m26-lbl-kpi4', `Diciembre MTD (D01-${String(diaCorte26).padStart(2, '0')})`);
    setTxt('m26-kpi-vivo-venta', `${_m26USD0(dic26V)} vs ${_m26USD0(dic25C)}`);
    setTxt('m26-kpi-vivo-meta', `Variacion Dic MTD: ${Number(pctDic) >= 0 ? '+' : ''}${pctDic}% YoY`);

    setTxt('m26-lbl-kpi5', 'Crecimiento Global YoY');
    if (elBrecha) {
      elBrecha.textContent = `${Number(pctY) >= 0 ? '+' : ''}${pctY}%`;
      elBrecha.className = `text-lg font-bold mt-0.5 ${diffY >= 0 ? 'text-emerald-700' : 'text-rose-700'}`;
    }
    setTxt('m26-kpi-vivo-corte', `Corte exacto: ${data.fecha_corte_2026 || '-'}`);
  } else {
    setTxt('m26-titulo-sec', 'Matriz Anual 2026 - Mostrador (Metas vs Facturacion Neta sin IGV + Diciembre en Vivo)');
    setTxt('m26-subtitulo-sec', 'Ene-Nov semaforizado vs meta cerrada (>=100% Verde, 85-99% Ambar, <85% Rojo). Mes en vivo semaforizado contra el ritmo esperado al corte.');

    const cumplYtd = ytdMeta > 0 ? ((ytdVenta / ytdMeta) * 100).toFixed(1) : '0.0';
    const faltaAnio = Math.max(0, ytdMeta - ytdVenta);
    const brechaVivo = vivoVenta - vivoEsp;
    const faltaVivo = Math.max(0, vivoMeta - vivoVenta);

    setTxt('m26-lbl-kpi1', 'Facturado YTD 2026');
    setTxt('m26-kpi-ytd', _m26USD0(ytdVenta));
    setTxt('m26-kpi-mg', `Margen YTD global: ${mgFiltrado}%`);

    setTxt('m26-lbl-kpi2', 'Meta Acumulada 2026');
    setTxt('m26-kpi-meta', _m26USD0(ytdMeta));
    setTxt('m26-kpi-cumpl', `Cumplimiento anual: ${cumplYtd}%`);

    const brechaAnio = ytdVenta - ytdMeta;
    setTxt('m26-lbl-kpi3', faltaAnio > 0 ? 'Falta Cerrar Anio' : 'Excedente Meta Anual');
    setTxt('m26-kpi-falta-anio', faltaAnio > 0 ? _m26USD0(faltaAnio) : ('+' + _m26USD0(Math.max(0, brechaAnio))));
    const elK3 = document.getElementById('m26-kpi-falta-anio');
    if (elK3) elK3.className = `text-lg font-bold mt-0.5 ${faltaAnio > 0 ? 'text-rose-700' : 'text-emerald-700'}`;
    setTxt('m26-kpi-asesores', `${filas.length} asesores (${cntActivos} activos, ${cntInactivos} inactivos)`);

    setTxt('m26-lbl-kpi4', 'Diciembre en Vivo');
    setTxt('m26-kpi-vivo-venta', _m26USD0(vivoVenta));
    setTxt('m26-kpi-vivo-meta', `Meta: ${_m26USD0(vivoMeta)} | Falta: ${_m26USD0(faltaVivo)}`);

    setTxt('m26-lbl-kpi5', 'Ritmo vs Esperado Hoy');
    if (elBrecha) {
      elBrecha.textContent = (brechaVivo >= 0 ? '+' : '-') + _m26USD0(Math.abs(brechaVivo));
      elBrecha.className = `text-lg font-bold mt-0.5 ${brechaVivo >= 0 ? 'text-emerald-700' : 'text-rose-700'}`;
    }
    setTxt('m26-kpi-vivo-corte', `Corte: ${data.fecha_corte_vivo || '-'} (Ritmo esp. ${data.ritmo_esperado_pct || 0}%)`);
  }

  // Renderizar encabezados de tabla
  const labels = data.meses_labels || ['Ene','Feb','Mar','Abr','May','Jun','Jul','Ago','Sep','Oct','Nov','Dic'];
  const thead = document.getElementById('thead-matriz-2026');
  if (thead) {
    let thHtml = '<tr>';
    thHtml += '<th class="px-2.5 py-2 whitespace-nowrap sticky left-0 bg-brand-dark z-30 min-w-[175px]">Asesor / Sede</th>';
    labels.forEach((lbl, i) => {
      const esV = (!esModo2025) && ((esModoYoY ? mesVivo26 : mesVivo) === (i + 1));
      const suf = esModoYoY && esV ? ` (D01-${String(diaCorte26).padStart(2, '0')})` : (esV ? ' (Vivo)' : '');
      thHtml += `<th class="px-2 py-2 text-right whitespace-nowrap ${esV ? 'bg-sky-900 text-sky-100' : ''}">${lbl}${suf}</th>`;
    });
    if (esModo2025) {
      thHtml += '<th class="px-2.5 py-2 text-right whitespace-nowrap bg-slate-900">Total 2025</th>';
      thHtml += '<th class="px-2.5 py-2 text-right whitespace-nowrap bg-slate-900">Prom. Mes</th>';
      thHtml += '<th class="px-2.5 py-2 text-right whitespace-nowrap bg-slate-900">En 2026 (YoY)</th>';
    } else if (esModoYoY) {
      thHtml += '<th class="px-2.5 py-2 text-right whitespace-nowrap bg-slate-900">YTD 2026</th>';
      thHtml += '<th class="px-2.5 py-2 text-right whitespace-nowrap bg-slate-900">2025 (Corte)</th>';
      thHtml += '<th class="px-2.5 py-2 text-right whitespace-nowrap bg-slate-900">Dif. / % YoY</th>';
    } else {
      thHtml += '<th class="px-2.5 py-2 text-right whitespace-nowrap bg-slate-900">YTD 2026</th>';
      thHtml += '<th class="px-2.5 py-2 text-right whitespace-nowrap bg-slate-900">Meta Anual</th>';
      thHtml += '<th class="px-2.5 py-2 text-right whitespace-nowrap bg-slate-900">Falta Dic</th>';
    }
    thHtml += '</tr>';
    thead.innerHTML = thHtml;
  }

  const tbody = document.getElementById('tbody-matriz-2026');
  if (!tbody) return;
  if (!filas.length) {
    tbody.innerHTML = '<tr><td colspan="16" class="p-4 text-center text-slate-500">Sin registros para los filtros seleccionados.</td></tr>';
    return;
  }

  let html = '';
  let ubiActual = null;

  filas.forEach(r => {
    if (r.ubi !== ubiActual) {
      ubiActual = r.ubi;
      html += `<tr class="bg-slate-100"><td colspan="16" class="px-2.5 py-1.5 font-bold text-[10px] tracking-wider text-slate-700 uppercase">ZONA ${_m26Esc(ubiActual)}</td></tr>`;
    }

    const badgeInact = r.estado !== 'ACTIVO'
      ? '<span class="ml-1 px-1 py-0.5 rounded bg-slate-200 text-slate-700 text-[9px] font-bold">INACTIVO</span>'
      : '';

    html += `<tr class="hover:bg-slate-50 ${r.estado !== 'ACTIVO' && !esModo2025 ? 'opacity-80' : ''}">`;
    html += `<td class="px-2.5 py-1.5 sticky left-0 bg-white z-10 border-r border-slate-200 whitespace-nowrap">
      <div class="font-bold text-slate-900">${_m26Esc(r.asesor)}</div>
      <div class="text-[10px] text-slate-500">${_m26Esc(r.cod_asesor)} | ${_m26Esc(r.sede)} ${badgeInact}</div>
    </td>`;

    (r.meses || []).forEach(m => {
      if (esModoYoY) {
        const v26m = Number(m.venta_2026_usd || 0);
        const v25m = Number(m.venta_2025_comp_usd || 0);
        const esV = Number(m.mes) === mesVivo26;
        let semY = 'gris';
        let subY = '-';
        if (v26m > 0 || v25m > 0) {
          semY = v26m >= v25m ? 'verde' : 'rojo';
          if (m.var_yoy_pct !== null && m.var_yoy_pct !== undefined) {
            subY = `${m.var_yoy_pct >= 0 ? '+' : ''}${m.var_yoy_pct}%`;
          } else {
            subY = v26m > 0 ? 'Nuevo' : '-100%';
          }
        }
        const clsY = _m26BadgeCelda(semY, esV);
        const tipY = `Mes ${String(m.mes).padStart(2, '0')} | 2026: ${_m26USD0(v26m)} vs 2025: ${_m26USD0(v25m)}`;
        html += `<td title="${_m26Esc(tipY)}" class="px-1.5 py-1.5 text-right whitespace-nowrap ${clsY}">
          <div class="font-bold leading-tight">${v26m > 0 ? _m26USDk(v26m) : (v25m > 0 ? '$0' : '-')}</div>
          <div class="text-[10px] font-semibold opacity-90 leading-tight">${subY}</div>
        </td>`;
      } else {
        const cls = _m26BadgeCelda(m.semaforo, m.es_vivo);
        let pctTxt = '-';
        if (m.cumpl_pct !== null && m.cumpl_pct !== undefined) {
          pctTxt = `${m.cumpl_pct}%`;
        } else if (m.venta_usd > 0) {
          pctTxt = tieneMetas ? 'S/M' : `Mg ${m.margen_pct}%`;
        }
        const titleTip = `${m.periodo_key} | Venta: ${_m26USD0(m.venta_usd)} | Margen: ${m.margen_pct}%` + (m.meta_usd > 0 ? ` | Meta: ${_m26USD0(m.meta_usd)}` : '');
        const clickAttr = (typeof irAPeriodoMes === 'function') ? `onclick="irAPeriodoMes('${_m26Esc(m.periodo_key)}')"` : '';
        html += `<td ${clickAttr} title="${_m26Esc(titleTip)}" class="px-1.5 py-1.5 text-right whitespace-nowrap cursor-pointer ${cls}">
          <div class="font-bold leading-tight">${m.venta_usd > 0 ? _m26USDk(m.venta_usd) : '-'}</div>
          <div class="text-[10px] font-semibold opacity-90 leading-tight">${pctTxt}</div>
        </td>`;
      }
    });

    if (esModo2025) {
      const yoyAse = r.var_yoy_pct;
      const yoyCls = yoyAse === null ? 'text-slate-500' : (yoyAse >= 0 ? 'text-emerald-700' : 'text-rose-700');
      html += `<td class="px-2.5 py-1.5 text-right whitespace-nowrap bg-slate-50 border-l border-slate-200">
        <div class="font-bold text-slate-900">${_m26USDk(r.venta_ytd_usd)}</div>
        <div class="text-[10px] font-bold text-emerald-700">Mg ${r.margen_ytd_pct}%</div>
      </td>`;
      html += `<td class="px-2.5 py-1.5 text-right whitespace-nowrap bg-slate-50">
        <div class="font-semibold text-slate-700">${_m26USDk(r.prom_mensual_usd)}</div>
        <div class="text-[10px] text-slate-500">${r.meses_con_venta}/12 m act.</div>
      </td>`;
      html += `<td class="px-2.5 py-1.5 text-right whitespace-nowrap bg-slate-50">
        <div class="font-bold text-slate-800">${r.venta_2026_ytd_usd > 0 ? _m26USDk(r.venta_2026_ytd_usd) : '$0'}</div>
        <div class="text-[10px] font-bold ${yoyCls}">${yoyAse !== null ? (yoyAse >= 0 ? '+' : '') + yoyAse + '% YoY' : '-'}</div>
      </td>`;
    } else if (esModoYoY) {
      const dAse = Number(r.delta_yoy_usd || 0);
      const yPct = r.var_yoy_pct;
      const dCls = dAse >= 0 ? 'text-emerald-700' : 'text-rose-700';
      html += `<td class="px-2.5 py-1.5 text-right whitespace-nowrap bg-slate-50 border-l border-slate-200">
        <div class="font-bold text-slate-900">${_m26USDk(r.venta_2026_ytd_usd)}</div>
        <div class="text-[10px] text-slate-500">Mg ${r.margen_ytd_pct}%</div>
      </td>`;
      html += `<td class="px-2.5 py-1.5 text-right whitespace-nowrap bg-slate-50">
        <div class="font-semibold text-slate-700">${_m26USDk(r.venta_2025_corte_usd)}</div>
        <div class="text-[10px] text-slate-500">12M: ${_m26USDk(r.venta_2025_total_usd)}</div>
      </td>`;
      html += `<td class="px-2.5 py-1.5 text-right whitespace-nowrap bg-slate-50">
        <div class="font-bold ${dCls}">${dAse >= 0 ? '+' : ''}${_m26USDk(dAse)}</div>
        <div class="text-[10px] font-bold ${dCls}">${yPct !== null ? (yPct >= 0 ? '+' : '') + yPct + '%' : 'Nuevo'}</div>
      </td>`;
    } else {
      const ytdCls = r.cumpl_ytd_pct === null ? 'text-slate-600' : (r.cumpl_ytd_pct >= 100 ? 'text-emerald-700' : (r.cumpl_ytd_pct >= 85 ? 'text-amber-700' : 'text-rose-700'));
      const faltaTxt = r.falta_cerrar_vivo_usd > 0 ? _m26USDk(r.falta_cerrar_vivo_usd) : 'Meta OK';
      const ritmoSign = r.brecha_ritmo_vivo_usd >= 0 ? '+' : '-';
      html += `<td class="px-2.5 py-1.5 text-right whitespace-nowrap bg-slate-50 border-l border-slate-200">
        <div class="font-bold text-slate-900">${_m26USDk(r.venta_ytd_usd)}</div>
        <div class="text-[10px] font-bold ${ytdCls}">${r.cumpl_ytd_pct !== null ? r.cumpl_ytd_pct + '%' : 'S/M'}</div>
      </td>`;
      html += `<td class="px-2.5 py-1.5 text-right whitespace-nowrap bg-slate-50">
        <div class="font-semibold text-slate-700">${r.meta_ytd_usd > 0 ? _m26USDk(r.meta_ytd_usd) : '-'}</div>
        <div class="text-[10px] text-slate-500">${r.meses_cumplidos}/${r.meses_con_meta} m</div>
      </td>`;
      html += `<td class="px-2.5 py-1.5 text-right whitespace-nowrap bg-slate-50">
        <div class="font-bold ${r.falta_cerrar_vivo_usd > 0 ? 'text-rose-700' : 'text-emerald-700'}">${faltaTxt}</div>
        <div class="text-[10px] ${r.brecha_ritmo_vivo_usd >= 0 ? 'text-emerald-700' : 'text-rose-700'}">Ritmo: ${ritmoSign}${_m26USDk(Math.abs(r.brecha_ritmo_vivo_usd))}</div>
      </td>`;
    }
    html += '</tr>';
  });

  // Fila consolidada inferior
  html += '<tr class="bg-slate-900 text-white font-bold">';
  html += '<td class="px-2.5 py-2 sticky left-0 bg-slate-900 z-10 whitespace-nowrap">TOTAL MOSTRADOR</td>';
  totMensual.forEach((tm, idx) => {
    if (esModoYoY) {
      const esV = (idx + 1) === mesVivo26;
      const pY = tm.v25_comp > 0 ? (((tm.v26 - tm.v25_comp) / tm.v25_comp) * 100).toFixed(1) : null;
      const pTxt = pY !== null ? `${Number(pY) >= 0 ? '+' : ''}${pY}%` : '-';
      html += `<td class="px-1.5 py-2 text-right whitespace-nowrap ${esV ? 'bg-sky-900' : ''}">
        <div>${_m26USDk(tm.v26)}</div>
        <div class="text-[10px] ${Number(pY || 0) >= 0 ? 'text-emerald-300' : 'text-rose-300'}">${pTxt}</div>
      </td>`;
    } else if (esModo2025) {
      const mgT = tm.venta > 0 ? (((tm.venta - tm.costo) / tm.venta) * 100).toFixed(1) + '%' : '-';
      html += `<td class="px-1.5 py-2 text-right whitespace-nowrap">
        <div>${_m26USDk(tm.venta)}</div>
        <div class="text-[10px] text-emerald-300">Mg ${mgT}</div>
      </td>`;
    } else {
      const pct = tm.meta > 0 ? ((tm.venta / tm.meta) * 100).toFixed(1) + '%' : '-';
      const esV = (idx + 1) === mesVivo;
      html += `<td class="px-1.5 py-2 text-right whitespace-nowrap ${esV ? 'bg-sky-900' : ''}">
        <div>${_m26USDk(tm.venta)}</div>
        <div class="text-[10px] opacity-85">${pct}</div>
      </td>`;
    }
  });

  if (esModo2025) {
    const pGlobal = tot25Corte > 0 ? (((tot26Ytd - tot25Corte) / tot25Corte) * 100).toFixed(1) : '0.0';
    html += `<td class="px-2.5 py-2 text-right whitespace-nowrap"><div>${_m26USDk(ytdVenta)}</div><div class="text-[10px] text-emerald-300">Mg ${mgFiltrado}%</div></td>`;
    html += `<td class="px-2.5 py-2 text-right whitespace-nowrap">${_m26USDk(ytdVenta / 12)}</td>`;
    html += `<td class="px-2.5 py-2 text-right whitespace-nowrap text-emerald-300">${Number(pGlobal) >= 0 ? '+' : ''}${pGlobal}% YoY</td>`;
  } else if (esModoYoY) {
    const dTot = tot26Ytd - tot25Corte;
    const pTot = tot25Corte > 0 ? ((dTot / tot25Corte) * 100).toFixed(1) : '0.0';
    html += `<td class="px-2.5 py-2 text-right whitespace-nowrap">${_m26USDk(tot26Ytd)}</td>`;
    html += `<td class="px-2.5 py-2 text-right whitespace-nowrap">${_m26USDk(tot25Corte)}</td>`;
    html += `<td class="px-2.5 py-2 text-right whitespace-nowrap ${dTot >= 0 ? 'text-emerald-300' : 'text-rose-300'}">${dTot >= 0 ? '+' : ''}${_m26USDk(dTot)} (${Number(pTot) >= 0 ? '+' : ''}${pTot}%)</td>`;
  } else {
    const cumplTot = ytdMeta > 0 ? ((ytdVenta / ytdMeta) * 100).toFixed(1) + '%' : '-';
    const faltaVivoTot = Math.max(0, vivoMeta - vivoVenta);
    html += `<td class="px-2.5 py-2 text-right whitespace-nowrap"><div>${_m26USDk(ytdVenta)}</div><div class="text-[10px] text-emerald-300">${cumplTot}</div></td>`;
    html += `<td class="px-2.5 py-2 text-right whitespace-nowrap">${_m26USDk(ytdMeta)}</td>`;
    html += `<td class="px-2.5 py-2 text-right whitespace-nowrap text-amber-300">${_m26USDk(faltaVivoTot)}</td>`;
  }
  html += '</tr>';
  tbody.innerHTML = html;
}

function exportarMatriz2026CSV() {
  if (!_matriz2026Cache || !_matriz2026Cache.filas) return;
  const labels = _matriz2026Cache.meses_labels || ['Ene','Feb','Mar','Abr','May','Jun','Jul','Ago','Sep','Oct','Nov','Dic'];
  const esModo2025 = (_matrizModoVista === '2025');
  const esModoYoY = (_matrizModoVista === 'YOY');

  const headers = esModoYoY
    ? ['Cod_Asesor', 'Asesor', 'Sede', 'Region', 'Estado', ...labels.map(l => `${l}_VarYoY_Pct`), 'YTD_2026_USD', 'Corte_2025_USD', 'Delta_YoY_USD', 'Var_YoY_Pct']
    : (esModo2025
      ? ['Cod_Asesor', 'Asesor', 'Sede', 'Region', 'Estado', ...labels.map(l => `${l}_2025_USD`), 'Total_2025_USD', 'Margen_2025_Pct', 'Prom_Mensual_2025_USD', 'Var_Hacia_2026_Pct']
      : ['Cod_Asesor', 'Asesor', 'Sede', 'Region', 'Estado', ...labels.map(l => `${l}_2026_USD`), 'YTD_2026_USD', 'Meta_2026_USD', 'Cumpl_Pct', 'Falta_Dic_USD']);

  const lines = [headers.join(',')];
  _matriz2026Cache.filas.forEach(r => {
    let row;
    if (esModoYoY) {
      row = [
        `"${r.cod_asesor}"`, `"${r.asesor}"`, `"${r.sede}"`, `"${r.ubi}"`, `"${r.estado}"`,
        ...(r.meses || []).map(m => m.var_yoy_pct ?? ''),
        Number(r.venta_2026_ytd_usd || 0).toFixed(2),
        Number(r.venta_2025_corte_usd || 0).toFixed(2),
        Number(r.delta_yoy_usd || 0).toFixed(2),
        r.var_yoy_pct ?? '',
      ];
    } else if (esModo2025) {
      row = [
        `"${r.cod_asesor}"`, `"${r.asesor}"`, `"${r.sede}"`, `"${r.ubi}"`, `"${r.estado}"`,
        ...(r.meses || []).map(m => Number(m.venta_usd || 0).toFixed(2)),
        Number(r.venta_ytd_usd || 0).toFixed(2),
        r.margen_ytd_pct ?? 0,
        Number(r.prom_mensual_usd || 0).toFixed(2),
        r.var_yoy_pct ?? '',
      ];
    } else {
      row = [
        `"${r.cod_asesor}"`, `"${r.asesor}"`, `"${r.sede}"`, `"${r.ubi}"`, `"${r.estado}"`,
        ...(r.meses || []).map(m => Number(m.venta_usd || 0).toFixed(2)),
        Number(r.venta_ytd_usd || 0).toFixed(2),
        Number(r.meta_ytd_usd || 0).toFixed(2),
        r.cumpl_ytd_pct ?? 0,
        Number(r.falta_cerrar_vivo_usd || 0).toFixed(2),
      ];
    }
    lines.push(row.join(','));
  });

  const blob = new Blob(['\ufeff' + lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `matriz_mostrador_${_matrizModoVista.toLowerCase()}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

// Envolver renderVistaHistorico y cargarHistorico + escuchar cambios del selector global de periodo
const _origRenderVistaHistoricoRef = (typeof renderVistaHistorico === 'function') ? renderVistaHistorico : null;
if (_origRenderVistaHistoricoRef && !renderVistaHistorico.__m26AnioWrapped) {
  renderVistaHistorico = function () {
    if (lastHistorico && (!lastHistorico.__isFilteredCopy)) {
      _histRawBackup = { ...lastHistorico, __isFilteredCopy: true };
    }
    _aplicarRenderEmbudoFiltrado();
  };
  renderVistaHistorico.__m26AnioWrapped = true;
}

if (typeof cargarHistorico === 'function' && !cargarHistorico.__m26Wrapped) {
  const _origCargarHistorico = cargarHistorico;
  cargarHistorico = async function (forzar = false) {
    _sincronizarEstadoConPeriodoGlobal(false);
    await _origCargarHistorico(forzar);
    await cargarMatrizAnual2026(forzar);
  };
  cargarHistorico.__m26Wrapped = true;
}

function _conectarListenerPeriodoGlobal() {
  const selPer = _obtenerSelectPeriodoGlobal();
  if (!selPer || selPer.__m26ListenerAttached) return;
  selPer.addEventListener('change', function () {
    _sincronizarEstadoConPeriodoGlobal(true);
    const vistaHist = document.getElementById('vista-historico');
    if (vistaHist && !vistaHist.classList.contains('hidden')) {
      _aplicarRenderEmbudoFiltrado();
      cargarMatrizAnual2026(true);
      if (typeof window.cargarComparativoYoY === 'function') {
        window.cargarComparativoYoY(true);
      }
    }
  });
  selPer.__m26ListenerAttached = true;
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => {
    _conectarListenerPeriodoGlobal();
    setTimeout(_conectarListenerPeriodoGlobal, 800);
  });
} else {
  _conectarListenerPeriodoGlobal();
  setTimeout(_conectarListenerPeriodoGlobal, 800);
}
/* === [MODULO_MATRIZ_ANUAL_2026_END] === */
