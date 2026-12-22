function cambiarModoEmbudoDia(modo) {
  modoEmbudoDia = modo;
  const on = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-brand-dark text-white';
  const off = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
  document.getElementById('btn-emb-operativo').className = modo === 'operativo' ? on : off;
  document.getElementById('btn-emb-flujo').className = modo === 'flujo' ? on : off;
  document.getElementById('btn-emb-estado').className = modo === 'estado' ? on : off;
  renderEmbudoDiario();
}

function cambiarDimResumen(dim) {
  dimResumen = dim;
  const on = 'px-2.5 py-1 text-xs font-bold rounded-lg bg-brand-dark text-white';
  const off = 'px-2.5 py-1 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
  document.getElementById('btn-dim-asesor').className = dim === 'asesor' ? on : off;
  document.getElementById('btn-dim-usuario').className = dim === 'usuario' ? on : off;
  const ubiBar = document.getElementById('tg-res-ubi-bar');
  const focoSel = document.getElementById('tg-res-foco');
  const btnColap = document.getElementById('btn-tg-colapsar-zonas');
  if (ubiBar) ubiBar.classList.toggle('hidden', dim !== 'asesor');
  if (focoSel) focoSel.classList.toggle('hidden', dim !== 'asesor');
  if (btnColap) btnColap.classList.toggle('hidden', dim !== 'asesor');
  renderTablaResumenPersona();
}

let tgResZonaActiva = 'TODAS';
let tgResFocoActivo = 'todos';
let tgResBusqueda = '';
let tgResZonasColapsadas = {};
let tgResTablaExpandida = false;

function cambiarZonaResumenGeneral(ubi) {
  tgResZonaActiva = String(ubi || 'TODAS').toUpperCase();
  const actCls = 'px-2 py-0.5 text-[11px] font-bold rounded-md bg-white text-brand-dark shadow-xs';
  const offCls = 'px-2 py-0.5 text-[11px] font-semibold rounded-md text-slate-600 hover:text-slate-900';
  ['TODAS', 'CENTRO', 'NORTE', 'SUR'].forEach(k => {
    const b = document.getElementById(`btn-tg-ubi-${k}`);
    if (b) b.className = (k === tgResZonaActiva) ? actCls : offCls;
  });
  renderTablaResumenPersona();
}

function cambiarFocoResumenGeneral(foco) {
  tgResFocoActivo = String(foco || 'todos');
  renderTablaResumenPersona();
}

function buscarTablaResumenGeneral(q) {
  tgResBusqueda = String(q || '').trim().toLowerCase();
  renderTablaResumenPersona();
}

function toggleZonaResumenGeneral(ubi) {
  const key = String(ubi || '').toUpperCase();
  tgResZonasColapsadas[key] = !tgResZonasColapsadas[key];
  renderTablaResumenPersona();
}

function toggleColapsarZonasResumenGeneral() {
  const orden = ['CENTRO', 'NORTE', 'SUR'];
  const todasColapsadas = orden.every(u => Boolean(tgResZonasColapsadas[u]));
  orden.forEach(u => { tgResZonasColapsadas[u] = !todasColapsadas; });
  const btn = document.getElementById('btn-tg-colapsar-zonas');
  if (btn) btn.textContent = !todasColapsadas ? 'Zonas ▶' : 'Zonas ▼';
  renderTablaResumenPersona();
}

function toggleAlturaTablaResumenGeneral() {
  tgResTablaExpandida = !tgResTablaExpandida;
  const wrap = document.getElementById('wrap-tbl-resumen-general');
  const btn = document.getElementById('btn-tg-altura-tabla');
  if (wrap) {
    if (tgResTablaExpandida) {
      wrap.classList.remove('max-h-[345px]', 'overflow-y-auto');
    } else {
      wrap.classList.add('max-h-[345px]', 'overflow-y-auto');
    }
  }
  if (btn) btn.textContent = tgResTablaExpandida ? 'Compactar ↕' : 'Expandir ↕';
}

function cambiarTab(tab) {
  tabActiva = tab;
  const on = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-brand-dark text-white';
  const off = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
  const elPed = document.getElementById('tab-ped');
  const elCot = document.getElementById('tab-cot');
  const btnFac = document.getElementById('tab-fac');
  if (elPed) elPed.className = tab === 'pedidos' ? on : off;
  if (elCot) elCot.className = tab === 'cotizaciones' ? on : off;
  if (btnFac && !btnFac.classList.contains('hidden')) btnFac.className = tab === 'facturas' ? on : off;
  poblarEstatusDocs(); renderTablaDocs();
}

function renderTableroGeneral() {
  if (!lastData) return;
  const k = lastData.kpis;
  document.getElementById('kpi-cot-u').textContent = fmtInt(k.cot_unicas);
  document.getElementById('kpi-cot-vig').textContent = `Vigentes en gestion: ${fmtInt(k.cot_vigentes)}`;
  document.getElementById('kpi-m-cot').textContent = fmtUSD0(k.monto_cotizado_usd);
  document.getElementById('kpi-conv-cot').textContent = `Conv. USD: ${k.conv_cot_usd_pct}% | Docs: ${k.conv_cot_docs_pct}%`;
  document.getElementById('kpi-ped-u').textContent = fmtInt(k.ped_unicos);
  document.getElementById('kpi-ped-pend').textContent = `Pendientes facturar: ${fmtInt(k.ped_pendientes)}`;
  const asesoresOf = Array.isArray(lastData.resumen_asesores) ? lastData.resumen_asesores : [];
  const ofNeto = asesoresOf.reduce((acc, r) => acc + Number(r.Oficial_Venta_Neta_USD || 0), 0);
  const ofBruto = asesoresOf.reduce((acc, r) => acc + Number(r.Oficial_Venta_Bruta_USD || 0), 0);
  const ofNc = asesoresOf.reduce((acc, r) => acc + Number(r.Oficial_NC_USD || 0), 0);
  const usaOficial = Math.abs(ofNeto) > 0.01 || Math.abs(ofBruto) > 0.01 || Math.abs(ofNc) > 0.01;

  const netoMostrar = usaOficial ? ofNeto : k.monto_neto_post_nc_usd;
  const brutoMostrar = usaOficial ? ofBruto : k.monto_facturado_ped_usd;
  const ncMostrar = usaOficial ? ofNc : k.nc_usd_mes;

  document.getElementById('kpi-m-neto').textContent = fmtUSD0(netoMostrar);
  document.getElementById('kpi-conv-ped').textContent = `Bruto: ${fmtUSD0(brutoMostrar)} | Conv: ${k.conv_ped_usd_pct}%`;

  const elFacReal = document.getElementById('kpi-fac-real');
  if (!usaOficial && fechaFiltro && Math.abs((k.monto_facturado_fecha_real_usd || 0) - (k.monto_neto_post_nc_usd || 0)) >= 1) {
    elFacReal.textContent = `Emitido en fecha (Fecha Fact.): ${fmtUSD0(k.monto_facturado_fecha_real_usd)}`;
    elFacReal.classList.remove('hidden');
  } else elFacReal.classList.add('hidden');

  const ncDocsOf = asesoresOf.reduce((acc, r) => acc + Number(r.NC_Docs || 0), 0);
  const ncDocsMostrar = (usaOficial && ncDocsOf > 0) ? ncDocsOf : Number(k.nc_docs_mes || 0);
  const pctMermaGlobal = brutoMostrar > 0 ? (Math.abs(ncMostrar) / brutoMostrar * 100) : 0;

  document.getElementById('kpi-nc-usd').textContent = fmtUSD0(ncMostrar);
  document.getElementById('kpi-nc-docs').textContent = `${fmtInt(ncDocsMostrar)} NC aplicadas${pctMermaGlobal > 0 ? ' (' + pctMermaGlobal.toFixed(1) + '% s/ Bruto)' : ''}`;

  renderKpiSparklines();

  document.getElementById('vc-kpi-total').textContent = fmtInt(k.cot_unicas);
  document.getElementById('vc-kpi-monto').textContent = fmtUSD0(k.monto_cotizado_usd);
  document.getElementById('vc-kpi-ticket').textContent = fmtUSD(k.ticket_prom_cot_usd);
  document.getElementById('vc-kpi-cerradas').textContent = `${fmtInt(k.cot_con_pedido)} / ${fmtInt(k.cot_facturadas)}`;
  document.getElementById('vc-kpi-conv').textContent = `${k.conv_cot_usd_pct}%`;

  const elCntPed = document.getElementById('cnt-tab-ped');
  const elCntCot = document.getElementById('cnt-tab-cot');
  if (elCntPed) elCntPed.textContent = fmtInt(lastData.total_docs_ped ?? lastData.docs_ped.length);
  if (elCntCot) elCntCot.textContent = fmtInt(lastData.total_docs_cot ?? lastData.docs_cot.length);
  const btnFac = document.getElementById('tab-fac');
  if (btnFac) {
    if (lastData.tiene_facturas_tbl) {
      btnFac.classList.remove('hidden');
      const elCntFac = document.getElementById('cnt-tab-fac');
      if (elCntFac) elCntFac.textContent = fmtInt(lastData.total_docs_fac ?? lastData.docs_fac.length);
    } else {
      btnFac.classList.add('hidden');
      if (tabActiva === 'facturas') tabActiva = 'pedidos';
    }
  }

  renderEmbudoDiario();
  renderTablaResumenPersona();
  renderEmbudoBalasPorZonaGeneral();
  poblarEstatusDocs();
  renderTablaDocs();
  renderListaCotizacionesDoc();

  if (!document.getElementById('chartLineas') || !document.getElementById('chartHoras')) {
    return;
  }

  const _lineasData = (lastData.chart_lineas || []).slice(0, 10);
  const _lineasFull = _lineasData.map(x => String(x.Linea_Producto || '-'));
  const _lineasShort = _lineasFull.map(lbl => {
    const limpio = lbl.replace(/^REPUESTOS\s+/i, '').trim();
    return limpio.length > 20 ? limpio.slice(0, 19) + '...' : limpio;
  });

  renderChart('chartLineas', {
    type: 'bar',
    data: {
      labels: _lineasShort,
      datasets: [
        {
          label: 'Cotizado USD',
          data: _lineasData.map(x => Number(x.Monto_Cotizado || 0)),
          backgroundColor: 'rgba(203, 213, 225, 0.85)',
          hoverBackgroundColor: '#94A3B8',
          borderRadius: 4,
          borderSkipped: false,
          barPercentage: 0.82,
          categoryPercentage: 0.78
        },
        {
          label: 'Facturado USD',
          data: _lineasData.map(x => Number(x.Monto_Facturado || 0)),
          backgroundColor: '#074F69',
          hoverBackgroundColor: '#0F172A',
          borderRadius: 4,
          borderSkipped: false,
          barPercentage: 0.82,
          categoryPercentage: 0.78
        }
      ]
    },
    options: {
      indexAxis: 'y',
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', axis: 'y', intersect: false },
      layout: { padding: { top: 2, right: 12, left: 2, bottom: 0 } },
      plugins: {
        legend: {
          position: 'top',
          align: 'end',
          labels: {
            usePointStyle: true,
            pointStyle: 'circle',
            boxWidth: 7,
            boxHeight: 7,
            padding: 14,
            color: '#475569',
            font: { size: 11, weight: '600' }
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
            title: (items) => {
              if (!items || !items.length) return '';
              return _lineasFull[items[0].dataIndex] || items[0].label || '';
            },
            label: (ctx) => ` ${ctx.dataset.label}: ${fmtUSD0(ctx.parsed.x)}`,
            afterBody: (items) => {
              if (!items || !items.length) return '';
              const row = _lineasData[items[0].dataIndex];
              if (!row) return '';
              const cot = Number(row.Monto_Cotizado || 0);
              const fac = Number(row.Monto_Facturado || 0);
              const conv = cot > 0 ? (fac / cot * 100) : 0;
              return `Conv. USD: ${conv.toFixed(1)}%`;
            }
          }
        }
      },
      scales: {
        x: {
          beginAtZero: true,
          border: { display: false },
          grid: { color: '#F1F5F9' },
          ticks: { color: '#64748B', font: { size: 10 }, maxTicksLimit: 6, callback: v => fmtUSDk(v) }
        },
        y: {
          border: { display: false },
          grid: { display: false },
          ticks: { color: '#334155', font: { size: 10, weight: '600' } }
        }
      }
    }
  });

  const _horasData = lastData.chart_horas || [];
  const _cotHoras = _horasData.map(x => Number(x.cotizaciones || 0));
  const _pedHoras = _horasData.map(x => Number(x.pedidos || 0));
  const _maxCotH = Math.max(0, ..._cotHoras);
  const _peakIdx = _maxCotH > 0 ? _cotHoras.indexOf(_maxCotH) : -1;

  function _gradHora(ctxObj, rgbTop, rgbBot) {
    const ch = ctxObj.chart;
    if (!ch || !ch.chartArea) return rgbTop;
    const g = ch.ctx.createLinearGradient(0, ch.chartArea.top, 0, ch.chartArea.bottom);
    g.addColorStop(0, rgbTop);
    g.addColorStop(1, rgbBot);
    return g;
  }

  renderChart('chartHoras', {
    type: 'line',
    data: {
      labels: _horasData.map(x => x.hora),
      datasets: [
        {
          label: 'Cotizaciones',
          data: _cotHoras,
          borderColor: '#074F69',
          backgroundColor: (c) => _gradHora(c, 'rgba(7, 79, 105, 0.20)', 'rgba(7, 79, 105, 0.01)'),
          fill: true,
          borderWidth: 2.2,
          tension: 0.35,
          pointRadius: (c) => c.dataIndex === _peakIdx ? 4.5 : 0,
          pointHoverRadius: 5.5,
          pointBackgroundColor: '#074F69',
          pointBorderColor: '#FFFFFF',
          pointBorderWidth: 2
        },
        {
          label: 'Pedidos',
          data: _pedHoras,
          borderColor: '#059669',
          backgroundColor: (c) => _gradHora(c, 'rgba(5, 150, 105, 0.18)', 'rgba(5, 150, 105, 0.01)'),
          fill: true,
          borderWidth: 2.2,
          tension: 0.35,
          pointRadius: 0,
          pointHoverRadius: 5.5,
          pointBackgroundColor: '#059669',
          pointBorderColor: '#FFFFFF',
          pointBorderWidth: 2
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      layout: { padding: { top: 4, right: 16, left: 2, bottom: 0 } },
      plugins: {
        legend: {
          position: 'top',
          align: 'end',
          labels: {
            usePointStyle: true,
            pointStyle: 'circle',
            boxWidth: 7,
            boxHeight: 7,
            padding: 14,
            color: '#475569',
            font: { size: 11, weight: '600' }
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
            title: (items) => items && items.length ? `Franja ${items[0].label}` : '',
            label: (ctx) => ` ${ctx.dataset.label}: ${fmtInt(ctx.parsed.y)}`,
            afterBody: (items) => {
              if (!items || !items.length) return '';
              const i = items[0].dataIndex;
              const cVal = _cotHoras[i] || 0;
              const pVal = _pedHoras[i] || 0;
              const conv = cVal > 0 ? (pVal / cVal * 100) : 0;
              return `Conv. Horaria: ${conv.toFixed(1)}%`;
            }
          }
        }
      },
      scales: {
        x: {
          border: { display: false },
          grid: { display: false },
          ticks: { color: '#64748B', font: { size: 10, weight: '600' }, maxRotation: 0 }
        },
        y: {
          beginAtZero: true,
          border: { display: false },
          grid: { color: '#F1F5F9' },
          ticks: { color: '#64748B', font: { size: 10 }, maxTicksLimit: 6 }
        }
      }
    }
  });
}

function _optsEmbudoEjecutivo(esUsd, onClickFn, serieFechas) {
  return {
    responsive: true,
    maintainAspectRatio: false,
    onClick: onClickFn,
    interaction: { mode: 'index', intersect: false },
    layout: { padding: { top: 4, right: 4, left: 2, bottom: 0 } },
    plugins: {
      legend: {
        position: 'top',
        align: 'end',
        labels: {
          usePointStyle: true,
          pointStyle: 'circle',
          boxWidth: 7,
          boxHeight: 7,
          padding: 14,
          color: '#475569',
          font: { size: 11, weight: '600' },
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
          title: (items) => {
            if (!items || !items.length) return '';
            const idx = items[0].dataIndex;
            return serieFechas[idx] || items[0].label || '';
          },
          label: (ctx) => {
            const v = ctx.parsed.y;
            if (v === null || v === undefined) return null;
            if (ctx.dataset.yAxisID === 'y1') return ` ${ctx.dataset.label}: ${Number(v).toFixed(1)}%`;
            return esUsd ? ` ${ctx.dataset.label}: ${fmtUSD0(v)}` : ` ${ctx.dataset.label}: ${fmtInt(v)}`;
          }
        }
      }
    },
    scales: {
      x: {
        grid: { display: false },
        border: { display: false },
        ticks: {
          maxRotation: 0,
          minRotation: 0,
          autoSkip: false,
          color: '#64748B',
          font: { size: 10, weight: '500' }
        }
      },
      y: {
        beginAtZero: true,
        border: { display: false },
        grid: { color: 'rgba(226, 232, 240, 0.75)' },
        ticks: {
          color: '#64748B',
          font: { size: 10 },
          maxTicksLimit: 6,
          callback: (v) => (esUsd ? fmtUSDk(v) : fmtInt(v))
        }
      },
      y1: {
        position: 'right',
        beginAtZero: true,
        max: 105,
        border: { display: false },
        grid: { drawOnChartArea: false },
        ticks: {
          color: '#94A3B8',
          font: { size: 10 },
          stepSize: 25,
          callback: (v) => (v <= 100 ? v + '%' : '')
        }
      }
    }
  };
}

function _buildSparklineSvg(vals, labels, strokeHex, gradId, esUsd) {
  const clean = (vals || []).map(v => Math.max(0, Number(v || 0)));
  if (clean.length < 2 || clean.every(v => v === 0)) return '';
  const w = 78, h = 25, padX = 3, padY = 3.5;
  const minV = Math.min(...clean);
  const maxV = Math.max(...clean);
  const span = (maxV - minV) > 0 ? (maxV - minV) : (maxV || 1);
  const pts = clean.map((v, i) => {
    const x = padX + (i / (clean.length - 1)) * (w - padX * 2);
    const y = (h - padY) - ((v - minV) / span) * (h - padY * 2);
    return [Number(x.toFixed(1)), Number(y.toFixed(1))];
  });
  let dLine = `M ${pts[0][0]} ${pts[0][1]}`;
  for (let i = 1; i < pts.length; i++) {
    const prev = pts[i - 1], curr = pts[i];
    const cx = Number(((prev[0] + curr[0]) / 2).toFixed(1));
    dLine += ` Q ${prev[0]} ${prev[1]}, ${cx} ${Number(((prev[1] + curr[1]) / 2).toFixed(1))}`;
  }
  const last = pts[pts.length - 1];
  dLine += ` T ${last[0]} ${last[1]}`;
  const dArea = `${dLine} L ${last[0]} ${h - 1} L ${pts[0][0]} ${h - 1} Z`;

  const fmtVal = (v) => esUsd ? fmtUSD0(v) : fmtInt(v);
  const firstLbl = labels && labels.length ? labels[0] : '';
  const lastLbl = labels && labels.length ? labels[labels.length - 1] : '';
  const tip = `Tendencia (${clean.length} pts${firstLbl && lastLbl ? ': ' + firstLbl + ' → ' + lastLbl : ''}) · Pico: ${fmtVal(maxV)} · Último: ${fmtVal(clean[clean.length - 1])}`;

  return `
    <svg viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" class="overflow-visible block" role="img" aria-label="${escHtml(tip)}">
      <title>${escHtml(tip)}</title>
      <defs>
        <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${strokeHex}" stop-opacity="0.28"/>
          <stop offset="100%" stop-color="${strokeHex}" stop-opacity="0.01"/>
        </linearGradient>
      </defs>
      <path d="${dArea}" fill="url(#${gradId})"></path>
      <path d="${dLine}" fill="none" stroke="${strokeHex}" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"></path>
      <circle cx="${last[0]}" cy="${last[1]}" r="2.3" fill="${strokeHex}" stroke="#ffffff" stroke-width="1"></circle>
    </svg>
  `;
}

function renderKpiSparklines() {
  if (!lastData || !lastData.estado_15d) return;
  const raw = [...(lastData.estado_15d.balas_op_tiempo || [])]
    .sort((a, b) => String(a.id).localeCompare(String(b.id)))
    .filter(r => (Number(r.cot_docs || 0) + Number(r.ped_docs || 0) + Number(r.fac_usd || 0)) > 0);
  const serie = raw.slice(-16);
  const labels = serie.map(r => lastData.es_multimes ? labelMesCorto(r.id) : String(r.id).slice(5));

  // Serie diaria de Notas de Credito (desde docs_fac o diferencia bruta-neta por dia)
  const ncMap = {};
  if (Array.isArray(lastData.docs_fac)) {
    lastData.docs_fac.forEach(d => {
      const f = String(d.Fecha_Factura || d.Fecha || '').slice(0, lastData.es_multimes ? 7 : 10);
      const m = Number(d.Monto_Facturado_USD ?? d.Neto_USD ?? 0);
      const esNc = String(d.Tipo || '').toUpperCase() === 'NC' || m < 0;
      if (f && esNc) ncMap[f] = (ncMap[f] || 0) + Math.abs(m);
    });
  }
  const ncSerie = serie.map(r => Number(ncMap[r.id] || Math.abs(Number(r.nc_usd || 0)) || 0));

  const specs = [
    { id: 'kpi-spk-cot-u', vals: serie.map(r => r.cot_docs), color: '#0284c7', gid: 'spkGradSky', usd: false },
    { id: 'kpi-spk-m-cot', vals: serie.map(r => r.cot_usd), color: '#6366f1', gid: 'spkGradInd', usd: true },
    { id: 'kpi-spk-ped-u', vals: serie.map(r => r.ped_docs), color: '#d97706', gid: 'spkGradAmb', usd: false },
    { id: 'kpi-spk-m-neto', vals: serie.map(r => r.fac_usd), color: '#059669', gid: 'spkGradEme', usd: true },
    { id: 'kpi-spk-nc-usd', vals: ncSerie, color: '#e11d48', gid: 'spkGradRos', usd: true },
  ];
  specs.forEach(sp => {
    const el = document.getElementById(sp.id);
    if (el) el.innerHTML = _buildSparklineSvg(sp.vals, labels, sp.color, sp.gid, sp.usd);
  });
}

function renderEmbudoDiario() {
  if (!lastData || !lastData.estado_15d) return;
  const esMes = lastData.es_multimes, unidad = esMes ? 'Mes' : 'Dia';

  if (modoEmbudoDia === 'operativo') {
    const serieOp = [...(lastData.estado_15d.balas_op_tiempo || [])].sort((a, b) => String(a.id).localeCompare(String(b.id)));
    const labelsOp = serieOp.map(r => esMes ? labelMesCorto(r.id) : String(r.id).slice(8, 10));
    const fechasFullOp = serieOp.map(r => esMes ? labelMesCorto(r.id) : r.id);

    document.getElementById('titulo-embudo-dia').textContent = `Venta Real por ${unidad}: Facturado Neto vs Meta y Pedidos (D0 + Arrastre + Directos)`;
    document.getElementById('sub-emb-cant').textContent = `Actividad por ${unidad} - Documentos (Cotizaciones vs Pedidos)`;
    document.getElementById('sub-emb-usd').textContent = `Desempeño por ${unidad} - Facturado Neto vs Meta USD`;
    const onClickOp = (evt, elems) => { if (elems.length && serieOp[elems[0].index]) seleccionarDiaCalendario(serieOp[elems[0].index].id); };

    const metasArr = serieOp.map(r => {
      const m = Number((lastData.metas_tiempo || {})[r.id] || 0);
      return m > 0 ? m : null;
    });
    const coloresFacUsd = serieOp.map((r, i) => {
      const m = metasArr[i];
      if (!m) return '#074F69';
      return Number(r.fac_usd || 0) >= m ? '#059669' : '#074F69';
    });

    renderChart('chartEmbudoDiaCant', {
      type: 'bar',
      data: {
        labels: labelsOp,
        datasets: [
          {
            label: 'Cotizaciones',
            data: serieOp.map(r => r.cot_docs),
            backgroundColor: '#E2E8F0',
            hoverBackgroundColor: '#CBD5E1',
            borderRadius: 4,
            borderSkipped: false,
            maxBarThickness: 16,
            order: 4
          },
          {
            label: 'Pedidos Totales',
            data: serieOp.map(r => r.ped_docs),
            backgroundColor: '#074F69',
            hoverBackgroundColor: '#053B4F',
            borderRadius: 4,
            borderSkipped: false,
            maxBarThickness: 16,
            order: 3
          },
          {
            label: 'Facturados',
            data: serieOp.map(r => r.fac_docs),
            backgroundColor: '#10B981',
            hoverBackgroundColor: '#059669',
            borderRadius: 4,
            borderSkipped: false,
            maxBarThickness: 16,
            order: 2
          },
          {
            label: '% Fact. / Pedido',
            type: 'line',
            yAxisID: 'y1',
            data: serieOp.map(r => (Number(r.ped_docs || 0) > 0 ? Number(r.efec_ped_fac_docs_pct || 0) : null)),
            spanGaps: true,
            borderColor: '#D97706',
            backgroundColor: '#D97706',
            borderWidth: 2,
            pointRadius: 0,
            pointHoverRadius: 4,
            pointHoverBackgroundColor: '#D97706',
            pointHoverBorderColor: '#FFFFFF',
            pointHoverBorderWidth: 2,
            tension: 0.35,
            order: 1
          }
        ]
      },
      options: _optsEmbudoEjecutivo(false, onClickOp, fechasFullOp)
    });

    renderChart('chartEmbudoDiaUsd', {
      type: 'bar',
      data: {
        labels: labelsOp,
        datasets: [
          {
            label: 'Cotizado USD (clic para ver)',
            data: serieOp.map(r => r.cot_usd),
            backgroundColor: '#E2E8F0',
            borderRadius: 4,
            borderSkipped: false,
            maxBarThickness: 18,
            hidden: true,
            order: 5
          },
          {
            label: 'Pedidos Totales USD',
            data: serieOp.map(r => r.ped_usd),
            backgroundColor: 'rgba(148, 163, 184, 0.45)',
            hoverBackgroundColor: 'rgba(100, 116, 139, 0.55)',
            borderRadius: 4,
            borderSkipped: false,
            maxBarThickness: 18,
            order: 4
          },
          {
            label: 'Facturado Neto Post-NC',
            data: serieOp.map(r => r.fac_usd),
            backgroundColor: coloresFacUsd,
            borderRadius: 4,
            borderSkipped: false,
            maxBarThickness: 18,
            order: 3
          },
          {
            label: esMes ? 'Meta Mensual USD' : 'Meta Diaria USD',
            type: 'line',
            data: metasArr,
            spanGaps: true,
            borderColor: '#0F172A',
            backgroundColor: '#0F172A',
            borderDash: [5, 4],
            borderWidth: 1.8,
            pointRadius: 0,
            pointHoverRadius: 4,
            tension: 0.15,
            order: 2
          },
          {
            label: '% Fact. / Pedido USD',
            type: 'line',
            yAxisID: 'y1',
            data: serieOp.map(r => (Number(r.ped_usd || 0) > 0 ? Number(r.efec_ped_fac_usd_pct || 0) : null)),
            spanGaps: true,
            borderColor: '#D97706',
            backgroundColor: '#D97706',
            borderWidth: 2,
            pointRadius: 0,
            pointHoverRadius: 4,
            pointHoverBackgroundColor: '#D97706',
            pointHoverBorderColor: '#FFFFFF',
            pointHoverBorderWidth: 2,
            tension: 0.35,
            order: 1
          }
        ]
      },
      options: _optsEmbudoEjecutivo(true, onClickOp, fechasFullOp)
    });
    return;
  }

  const serie = [...(lastData.estado_15d.cohorte || [])].sort((a, b) => String(a.Clave_Tiempo).localeCompare(String(b.Clave_Tiempo)));
  const labels = serie.map(r => esMes ? labelMesCorto(r.Clave_Tiempo) : r.Clave_Tiempo.slice(5));
  const onClickB = (evt, elems) => { if (elems.length && serie[elems[0].index]) seleccionarDiaCalendario(serie[elems[0].index].Clave_Tiempo); };

  document.getElementById('titulo-embudo-dia').textContent = modoEmbudoDia === 'flujo'
    ? `Avance de Venta por ${unidad}: Cotizadas -> Con Pedido -> Facturadas`
    : `Estado 15 Dias por ${unidad}: Aprob. D0 / Post. / Vigentes / Vencidas`;
  document.getElementById('sub-emb-cant').textContent = `Embudo por ${unidad} - Cantidad`;
  document.getElementById('sub-emb-usd').textContent = `Embudo por ${unidad} - Valorizado (USD)`;

  if (modoEmbudoDia === 'flujo') {
    const labelsClean = serie.map(r => esMes ? labelMesCorto(r.Clave_Tiempo) : String(r.Clave_Tiempo).slice(8, 10));
    const fechasFullF = serie.map(r => esMes ? labelMesCorto(r.Clave_Tiempo) : r.Clave_Tiempo);
    renderChart('chartEmbudoDiaCant', {
      type: 'bar',
      data: {
        labels: labelsClean,
        datasets: [
          { label: 'Cotizadas', data: serie.map(r => r.Cot_Creadas), backgroundColor: '#E2E8F0', borderRadius: 4, borderSkipped: false, maxBarThickness: 16, order: 4 },
          { label: 'Con Pedido', data: serie.map(r => r.Total_Con_Pedido), backgroundColor: '#074F69', borderRadius: 4, borderSkipped: false, maxBarThickness: 16, order: 3 },
          { label: 'Facturadas', data: serie.map(r => r.Total_Facturadas), backgroundColor: '#10B981', borderRadius: 4, borderSkipped: false, maxBarThickness: 16, order: 2 },
          { label: '% Conv. Factura', type: 'line', yAxisID: 'y1', data: serie.map(r => (Number(r.Cot_Creadas || 0) > 0 ? Number(r.Conv_Factura_Pct || 0) : null)), spanGaps: true, borderColor: '#D97706', backgroundColor: '#D97706', borderWidth: 2, pointRadius: 0, pointHoverRadius: 4, tension: 0.35, order: 1 }
        ]
      },
      options: _optsEmbudoEjecutivo(false, onClickB, fechasFullF)
    });
    renderChart('chartEmbudoDiaUsd', {
      type: 'bar',
      data: {
        labels: labelsClean,
        datasets: [
          { label: 'Cotizado USD', data: serie.map(r => r.Monto_Cot_USD), backgroundColor: '#E2E8F0', borderRadius: 4, borderSkipped: false, maxBarThickness: 16, order: 4 },
          { label: 'Con Pedido USD', data: serie.map(r => r.USD_Con_Pedido), backgroundColor: '#074F69', borderRadius: 4, borderSkipped: false, maxBarThickness: 16, order: 3 },
          { label: 'Facturado USD', data: serie.map(r => r.USD_Facturado_Cot), backgroundColor: '#10B981', borderRadius: 4, borderSkipped: false, maxBarThickness: 16, order: 2 },
          { label: '% Conv. USD', type: 'line', yAxisID: 'y1', data: serie.map(r => (Number(r.Monto_Cot_USD || 0) > 0 ? Number(r.Conv_USD_Pct || 0) : null)), spanGaps: true, borderColor: '#D97706', backgroundColor: '#D97706', borderWidth: 2, pointRadius: 0, pointHoverRadius: 4, tension: 0.35, order: 1 }
        ]
      },
      options: _optsEmbudoEjecutivo(true, onClickB, fechasFullF)
    });
  } else {
    renderChart('chartEmbudoDiaCant', {
      type: 'bar',
      data: { labels, datasets: [
        { label: 'Aprob. D0', data: serie.map(r => r.Aprob_Mismo_Dia), backgroundColor: '#074F69', stack: 'st', order: 2 },
        { label: 'Aprob. Post.', data: serie.map(r => r.Aprob_Posterior), backgroundColor: '#6366F1', stack: 'st', order: 2 },
        { label: 'Vigentes <=15d', data: serie.map(r => r.Vigentes_15d), backgroundColor: '#38BDF8', stack: 'st', order: 2 },
        { label: 'Vencidas >15d', data: serie.map(r => r.Vencidas_15d), backgroundColor: '#E11D48', stack: 'st', order: 2 },
        { label: 'Facturadas', type: 'line', data: serie.map(r => r.Total_Facturadas), borderColor: '#059669', borderWidth: 2.5, pointRadius: 3, tension: 0.25, order: 1 }
      ]},
      options: { responsive: true, maintainAspectRatio: false, onClick: onClickB, interaction: { mode: 'index', intersect: false }, scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true } } }
    });
    renderChart('chartEmbudoDiaUsd', {
      type: 'bar',
      data: { labels, datasets: [
        { label: 'USD D0', data: serie.map(r => r.USD_Aprob_Mismo_Dia), backgroundColor: '#074F69', stack: 'st', order: 2 },
        { label: 'USD Post.', data: serie.map(r => r.USD_Aprob_Posterior), backgroundColor: '#6366F1', stack: 'st', order: 2 },
        { label: 'USD Vigentes', data: serie.map(r => r.USD_Vigentes_15d), backgroundColor: '#38BDF8', stack: 'st', order: 2 },
        { label: 'USD Vencidas', data: serie.map(r => r.USD_Vencidas_15d), backgroundColor: '#E11D48', stack: 'st', order: 2 },
        { label: 'USD Facturado', type: 'line', data: serie.map(r => r.USD_Facturado_Cot), borderColor: '#059669', borderWidth: 2.5, pointRadius: 3, tension: 0.25, order: 1 }
      ]},
      options: { responsive: true, maintainAspectRatio: false, onClick: onClickB, interaction: { mode: 'index', intersect: false }, scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true, ticks: { callback: v => fmtUSDk(v) } } } }
    });
  }
}

function renderTablaResumenPersona() {
  if (!lastData) return;
  const thead = document.getElementById('thead-resumen-persona');
  const tbody = document.getElementById('tbl-resumen-persona');
  const tfoot = document.getElementById('tfoot-resumen-persona');
  const elContador = document.getElementById('tg-res-contador');
  const asesorSel = document.getElementById('f-asesor').value, usuarioSel = document.getElementById('f-usuario').value;

  if (dimResumen === 'asesor') {
    const rawRows = Array.isArray(lastData.resumen_asesores) ? lastData.resumen_asesores : [];
    const baseRows = rawRows.filter(r => String(r.Estado_Asesor || '').trim().toUpperCase() !== 'INACTIVO');
    const usaOficial = baseRows.some(r => Math.abs(Number(r.Oficial_Venta_Neta_USD || 0)) > 0.01);

    const getNeto = r => usaOficial ? Number(r.Oficial_Venta_Neta_USD || 0) : Number(r.Neto_Post_NC_USD || 0);
    const getNcUsd = r => {
      const v = usaOficial ? Number(r.Oficial_NC_USD || 0) : Number(r.Monto_NC_USD || 0);
      return v > 0 ? -v : v;
    };
    const esOficina = r => String(r.Asesor || '').trim().toUpperCase().startsWith('OFICINA');
    const pctEsperadoGlobal = Number((lastData.kpis && lastData.kpis.pct_esperado_corte) || (lastData.meta_progreso && lastData.meta_progreso.pct_esperado) || 0);

    const rows = baseRows.filter(r => {
      const u = String(r.Ubi || 'OTROS').trim().toUpperCase() || 'OTROS';
      if (tgResZonaActiva !== 'TODAS' && u !== tgResZonaActiva) return false;

      if (tgResBusqueda) {
        const hay = `${r.Cod_Asesor_Norm || ''} ${r.Asesor || ''} ${r.Zona || ''} ${u}`.toLowerCase();
        if (!hay.includes(tgResBusqueda)) return false;
      }

      if (tgResFocoActivo !== 'todos') {
        const neto = getNeto(r);
        const meta = Number(r.Meta_Mes_USD || 0);
        const esp = Number(r.Esperado_Corte_USD || (meta > 0 && pctEsperadoGlobal > 0 ? meta * pctEsperadoGlobal / 100 : 0));
        const pend = Number(r.Ped_Pendientes || 0);
        const ncUsd = getNcUsd(r);
        const ncCnt = Number(r.NC_Docs || 0);

        if (tgResFocoActivo === 'ritmo') {
          if (meta <= 0) return false;
          if (esp > 0 ? neto < esp * 0.95 : (neto / meta * 100) < 80) return false;
        } else if (tgResFocoActivo === 'riesgo') {
          if (meta <= 0) return false;
          if (esp > 0 ? neto >= esp * 0.95 : (neto / meta * 100) >= 80) return false;
        } else if (tgResFocoActivo === 'pend') {
          if (pend <= 0) return false;
        } else if (tgResFocoActivo === 'nc') {
          if (ncCnt <= 0 && Math.abs(ncUsd) < 1) return false;
        }
      }
      return true;
    });

    thead.innerHTML = `
      <tr>
        <th class="px-2.5">Asesor · Sede</th>
        <th class="px-2 text-right">Cotiz.</th>
        <th class="px-2 text-right">Monto Cot.</th>
        <th class="px-1.5 text-right">Conv.</th>
        <th class="px-2 text-right">Pedidos</th>
        <th class="px-2 text-right">Facturas</th>
        <th class="px-2 text-right">Notas Cred.</th>
        <th class="px-2.5 text-right">Facturado Neto</th>
        <th class="px-2.5 text-right min-w-[148px]">Meta · % Avance</th>
      </tr>`;

    if (!rows.length) {
      tbody.innerHTML = '<tr><td colspan="9" class="p-4 text-center text-slate-500">Sin asesores para el filtro actual.</td></tr>';
      if (tfoot) tfoot.innerHTML = '';
      if (elContador) elContador.textContent = `0 de ${baseRows.length} asesores`;
      return;
    }

    const maxNetoGlobal = Math.max(1, ...rows.map(r => Math.max(0, getNeto(r))));

    const renderMetaAvanceCell = (pct, metaVal, isHeaderOrFoot = false) => {
      if (metaVal <= 0) return '<span class="text-slate-400 font-normal">-</span>';
      const w = Math.max(0, Math.min(100, pct));
      let pillCls = 'bg-rose-50 text-rose-700 border-rose-200';
      let barCls = 'bg-rose-400';
      if (pct >= 100) {
        pillCls = 'bg-emerald-50 text-emerald-700 border-emerald-200';
        barCls = 'bg-emerald-500';
      } else if (pct >= 80 || (pctEsperadoGlobal > 0 && pct >= pctEsperadoGlobal * 0.95)) {
        pillCls = pct >= 100 ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : 'bg-sky-50 text-sky-800 border-sky-200';
        barCls = pct >= 100 ? 'bg-emerald-500' : 'bg-sky-500';
      } else if (pct >= 60) {
        pillCls = 'bg-amber-50 text-amber-800 border-amber-200';
        barCls = 'bg-amber-400';
      }
      return `
        <div class="flex items-center justify-end gap-1.5">
          <span class="text-[10.5px] ${isHeaderOrFoot ? 'font-bold text-slate-700' : 'text-slate-500'} tabular-nums">${fmtUSDk(metaVal)}</span>
          <div class="w-10 h-1.5 bg-slate-200/90 rounded-full overflow-hidden hidden sm:block">
            <div class="h-full ${barCls} rounded-full" style="width:${w.toFixed(0)}%"></div>
          </div>
          <span class="inline-block min-w-[46px] text-center px-1 py-0.2 rounded border text-[10.5px] font-bold tabular-nums ${pillCls}">${pct.toFixed(1)}%</span>
        </div>`;
    };

    const ordenUbi = ['CENTRO', 'NORTE', 'SUR'];
    const grupos = {};
    rows.forEach(r => {
      const u = String(r.Ubi || 'OTROS').trim().toUpperCase() || 'OTROS';
      if (!grupos[u]) grupos[u] = [];
      grupos[u].push(r);
    });

    const clavesUbi = [
      ...ordenUbi.filter(u => grupos[u] && grupos[u].length),
      ...Object.keys(grupos).filter(u => !ordenUbi.includes(u)).sort()
    ];

    let gCot = 0, gMontoCot = 0, gMontoCotFac = 0, gPed = 0, gPend = 0, gFac = 0, gNcDocs = 0, gNcUsd = 0, gNeto = 0, gMeta = 0;
    const chunks = [];

    clavesUbi.forEach(ubi => {
      const lista = grupos[ubi].sort((a, b) => {
        const ofA = esOficina(a) ? 1 : 0;
        const ofB = esOficina(b) ? 1 : 0;
        if (ofA !== ofB) return ofA - ofB;
        return getNeto(b) - getNeto(a);
      });

      let sCot = 0, sMontoCot = 0, sMontoCotFac = 0, sPed = 0, sPend = 0, sFac = 0, sNcDocs = 0, sNcUsd = 0, sNeto = 0, sMeta = 0;
      const filasZona = [];

      lista.forEach(r => {
        const netoVal = getNeto(r);
        const ncUsd = getNcUsd(r);
        const metaVal = Number(r.Meta_Mes_USD || 0);
        const avancePct = metaVal > 0 ? (netoVal / metaVal * 100) : 0;
        const cotCnt = Number(r.Cotizaciones || 0);
        const mCot = Number(r.Monto_Cotizado_USD || 0);
        const mCotFac = Number(r.Monto_Cot_Fact_USD || 0);
        const pedCnt = Number(r.Pedidos || 0);
        const pendCnt = Number(r.Ped_Pendientes || 0);
        const facCnt = Number(r.Facturas_Mes || 0);
        const ncCnt = Number(r.NC_Docs || 0);

        sCot += cotCnt; sMontoCot += mCot; sMontoCotFac += mCotFac;
        sPed += pedCnt; sPend += pendCnt; sFac += facCnt;
        sNcDocs += ncCnt; sNcUsd += ncUsd; sNeto += netoVal; sMeta += metaVal;

        const recPeds = Number(r.Reasig_Recib_Peds || 0);
        const recUsd = Number(r.Reasig_Recib_USD || 0);
        const recDet = String(r.Reasig_Recib_Detalle || '');
        const cedPeds = Number(r.Reasig_Ced_Peds || 0);
        const cedUsd = Number(r.Reasig_Ced_USD || 0);
        const cedDet = String(r.Reasig_Ced_Detalle || '');

        const cotReasigTag = cedPeds > 0
          ? `<span title="Cotizaciones cerradas por otro asesor: ${cedPeds} (${fmtUSD0(cedUsd)}) hacia ${escHtml(cedDet)}" class="ml-1 text-[9.5px] font-semibold text-indigo-700">(${fmtInt(cedPeds)}c)</span>`
          : '';
        const pedExtraTags = [
          pendCnt > 0 ? `<span title="${fmtInt(pendCnt)} pedidos pendientes por facturar" class="ml-1 px-1 py-0.2 rounded bg-amber-50 text-amber-800 border border-amber-200 text-[9.5px] font-bold">${fmtInt(pendCnt)}p</span>` : '',
          recPeds > 0 ? `<span title="Pedidos recibidos por reasignacion: ${recPeds} (${fmtUSD0(recUsd)}) de ${escHtml(recDet)}" class="ml-0.5 text-[9.5px] font-semibold text-amber-700">+${fmtInt(recPeds)}r</span>` : ''
        ].filter(Boolean).join('');

        const ncCell = (ncCnt > 0 || Math.abs(ncUsd) >= 1)
          ? `<span class="text-rose-700 font-semibold">${fmtUSD0(ncUsd)}</span> <span class="text-[9.5px] text-slate-400">(${fmtInt(ncCnt)})</span>`
          : `<span class="text-slate-300">-</span>`;

        const pctBarNeto = Math.max(0, Math.min(100, (netoVal / maxNetoGlobal) * 100));
        const codBadge = r.Cod_Asesor_Norm ? `<span class="font-mono text-[10px] text-slate-400 mr-1">#${escHtml(r.Cod_Asesor_Norm)}</span>` : '';
        const sedePill = r.Zona ? `<span class="ml-1.5 px-1.5 py-0.2 rounded bg-slate-100 text-slate-500 text-[9.5px] font-medium">${escHtml(r.Zona)}</span>` : '';

        filasZona.push(`
          <tr data-val="${escHtml(r.Asesor)}" onclick="seleccionarAsesor(this.dataset.val)" class="cursor-pointer hover:bg-sky-50/80 transition-colors ${asesorSel === r.Asesor ? 'bg-sky-100 font-semibold' : ''}">
            <td class="px-2.5 whitespace-nowrap">${codBadge}<span class="font-semibold text-brand-dark">${escHtml(r.Asesor)}</span>${sedePill}</td>
            <td class="px-2 text-right tabular-nums text-slate-700 whitespace-nowrap">${fmtInt(cotCnt)}${cotReasigTag}</td>
            <td class="px-2 text-right tabular-nums text-slate-700 whitespace-nowrap">${fmtUSD0(mCot)}</td>
            <td class="px-1.5 text-right tabular-nums font-medium text-slate-600">${r.Conv_Cot_USD_Pct}%</td>
            <td class="px-2 text-right tabular-nums font-semibold text-slate-800 whitespace-nowrap">${fmtInt(pedCnt)}${pedExtraTags}</td>
            <td class="px-2 text-right tabular-nums font-semibold text-slate-800">${fmtInt(facCnt)}</td>
            <td class="px-2 text-right tabular-nums whitespace-nowrap">${ncCell}</td>
            <td class="px-2.5 text-right tabular-nums whitespace-nowrap">
              <div class="inline-flex flex-col items-end">
                <span class="text-emerald-700 font-bold">${fmtUSD0(netoVal)}</span>
                <span class="block w-14 h-1 bg-slate-100 rounded-full overflow-hidden mt-0.5 no-print"><span class="block h-full bg-emerald-500/80 rounded-full" style="width:${pctBarNeto.toFixed(0)}%"></span></span>
              </div>
            </td>
            <td class="px-2.5 text-right whitespace-nowrap">${renderMetaAvanceCell(avancePct, metaVal, false)}</td>
          </tr>`);
      });

      gCot += sCot; gMontoCot += sMontoCot; gMontoCotFac += sMontoCotFac;
      gPed += sPed; gPend += sPend; gFac += sFac;
      gNcDocs += sNcDocs; gNcUsd += sNcUsd; gNeto += sNeto; gMeta += sMeta;

      const sConv = sMontoCot > 0 ? (sMontoCotFac / sMontoCot * 100) : 0;
      const sAvance = sMeta > 0 ? (sNeto / sMeta * 100) : 0;
      const isCollapsed = Boolean(tgResZonasColapsadas[ubi]);
      const chevron = isCollapsed ? '▶' : '▼';
      const sPendBadge = sPend > 0 ? `<span class="ml-1 px-1 py-0.2 rounded bg-amber-100 text-amber-800 text-[9.5px] font-bold">${fmtInt(sPend)}p</span>` : '';
      const sNcTxt = (sNcDocs > 0 || Math.abs(sNcUsd) >= 1)
        ? `<span class="text-rose-700">${fmtUSD0(sNcUsd)}</span> <span class="text-[9.5px] font-normal text-slate-500">(${fmtInt(sNcDocs)})</span>`
        : '<span class="text-slate-400">-</span>';

      chunks.push(`
        <tr onclick="toggleZonaResumenGeneral('${escHtml(ubi)}')" title="Clic para ${isCollapsed ? 'desplegar' : 'contraer'} asesores de Zona ${escHtml(ubi)}" class="tc-zone-hdr cursor-pointer select-none font-bold text-[11px] text-slate-800">
          <td class="px-2.5 whitespace-nowrap text-brand-dark">
            <span class="inline-block w-3 text-[9.5px] text-slate-500 no-export">${chevron}</span>
            ZONA ${escHtml(ubi)} <span class="font-semibold text-slate-500 text-[10px]">(${lista.length})</span>
          </td>
          <td class="px-2 text-right tabular-nums">${fmtInt(sCot)}</td>
          <td class="px-2 text-right tabular-nums whitespace-nowrap">${fmtUSD0(sMontoCot)}</td>
          <td class="px-1.5 text-right tabular-nums">${sConv.toFixed(1)}%</td>
          <td class="px-2 text-right tabular-nums whitespace-nowrap">${fmtInt(sPed)}${sPendBadge}</td>
          <td class="px-2 text-right tabular-nums">${fmtInt(sFac)}</td>
          <td class="px-2 text-right tabular-nums whitespace-nowrap">${sNcTxt}</td>
          <td class="px-2.5 text-right tabular-nums text-emerald-800 whitespace-nowrap">${fmtUSD0(sNeto)}</td>
          <td class="px-2.5 text-right whitespace-nowrap">${renderMetaAvanceCell(sAvance, sMeta, true)}</td>
        </tr>`);

      if (!isCollapsed) {
        chunks.push(...filasZona);
      }
    });

    const gConv = gMontoCot > 0 ? (gMontoCotFac / gMontoCot * 100) : 0;
    const gAvance = gMeta > 0 ? (gNeto / gMeta * 100) : 0;
    const gPendBadge = gPend > 0 ? `<span class="ml-1 px-1 py-0.2 rounded bg-amber-100 text-amber-900 text-[9.5px] font-bold">${fmtInt(gPend)}p</span>` : '';

    tbody.innerHTML = chunks.join('');
    if (tfoot) {
      tfoot.innerHTML = `
        <tr class="tc-compact-tfoot font-extrabold text-[11.5px]">
          <td class="px-2.5 whitespace-nowrap">TOTAL (${rows.length} asesores)</td>
          <td class="px-2 text-right tabular-nums">${fmtInt(gCot)}</td>
          <td class="px-2 text-right tabular-nums whitespace-nowrap">${fmtUSD0(gMontoCot)}</td>
          <td class="px-1.5 text-right tabular-nums">${gConv.toFixed(1)}%</td>
          <td class="px-2 text-right tabular-nums whitespace-nowrap">${fmtInt(gPed)}${gPendBadge}</td>
          <td class="px-2 text-right tabular-nums">${fmtInt(gFac)}</td>
          <td class="px-2 text-right tabular-nums text-rose-800 whitespace-nowrap">${fmtUSD0(gNcUsd)} <span class="text-[10px] font-normal text-slate-600">(${fmtInt(gNcDocs)})</span></td>
          <td class="px-2.5 text-right tabular-nums text-emerald-900 whitespace-nowrap">${fmtUSD0(gNeto)}</td>
          <td class="px-2.5 text-right whitespace-nowrap">${renderMetaAvanceCell(gAvance, gMeta, true)}</td>
        </tr>`;
    }
    if (elContador) {
      elContador.textContent = rows.length === baseRows.length
        ? `${rows.length} asesores activos · ${clavesUbi.length} zonas`
        : `Mostrando ${rows.length} de ${baseRows.length} asesores`;
    }
  } else {
    const baseRows = Array.isArray(lastData.resumen_usuarios) ? lastData.resumen_usuarios : [];
    const rows = tgResBusqueda
      ? baseRows.filter(r => `${r.Cotizador_Nombre || ''} ${r.Usuario || ''} ${r.Asesores_Ref || ''}`.toLowerCase().includes(tgResBusqueda))
      : baseRows;
    let totCot = 0, totMontoCot = 0, totMontoCotFac = 0, totPed = 0, totPend = 0, totNeto = 0;

    thead.innerHTML = `<tr><th class="px-2.5">Cotizador · ERP</th><th class="px-2">Asesores Atendidos</th><th class="px-2 text-right">Cotiz.</th><th class="px-2 text-right">Monto Cot.</th><th class="px-2 text-right">Conv.</th><th class="px-2 text-right">Pedidos</th><th class="px-2 text-right">Pend.</th><th class="px-2.5 text-right">Facturado Neto</th></tr>`;

    if (!rows.length) {
      tbody.innerHTML = '<tr><td colspan="8" class="p-4 text-center text-slate-500">Sin cotizadores para el filtro actual.</td></tr>';
      if (tfoot) tfoot.innerHTML = '';
      if (elContador) elContador.textContent = `0 de ${baseRows.length} cotizadores`;
      return;
    }

    const htmlRows = rows.map(r => {
      totCot += Number(r.Cotizaciones || 0);
      totMontoCot += Number(r.Monto_Cotizado_USD || 0);
      totMontoCotFac += Number(r.Monto_Cot_Fact_USD || 0);
      totPed += Number(r.Pedidos || 0);
      totPend += Number(r.Ped_Pendientes || 0);
      totNeto += Number(r.Neto_Post_NC_USD || 0);

      return `<tr data-val="${escHtml(r.Usuario)}" onclick="seleccionarUsuario(this.dataset.val)" class="cursor-pointer hover:bg-sky-50 ${usuarioSel === r.Usuario ? 'bg-sky-100 font-semibold' : ''}">
        <td class="px-2.5 whitespace-nowrap"><span class="font-semibold text-brand-teal">${escHtml(r.Cotizador_Nombre || r.Usuario)}</span> <span class="font-mono text-[10px] text-slate-400">(${escHtml(r.Usuario)})</span></td>
        <td class="px-2 text-slate-600 truncate max-w-[260px]" title="${escHtml(r.Asesores_Ref)}">${escHtml(r.Asesores_Ref)}</td>
        <td class="px-2 text-right tabular-nums">${fmtInt(r.Cotizaciones)}</td>
        <td class="px-2 text-right tabular-nums whitespace-nowrap">${fmtUSD0(r.Monto_Cotizado_USD)}</td>
        <td class="px-2 text-right tabular-nums font-semibold">${r.Conv_Cot_USD_Pct}%</td>
        <td class="px-2 text-right tabular-nums font-semibold">${fmtInt(r.Pedidos)}</td>
        <td class="px-2 text-right tabular-nums ${Number(r.Ped_Pendientes || 0) > 0 ? 'text-amber-700 font-semibold' : 'text-slate-300'}">${Number(r.Ped_Pendientes || 0) > 0 ? fmtInt(r.Ped_Pendientes) : '-'}</td>
        <td class="px-2.5 text-right tabular-nums text-emerald-700 font-bold whitespace-nowrap">${fmtUSD0(r.Neto_Post_NC_USD)}</td>
      </tr>`;
    }).join('');

    const convTot = totMontoCot > 0 ? (totMontoCotFac / totMontoCot * 100) : 0;
    tbody.innerHTML = htmlRows;
    if (tfoot) {
      tfoot.innerHTML = `<tr class="tc-compact-tfoot font-extrabold text-[11.5px]">
        <td class="px-2.5" colspan="2">TOTAL (${rows.length} cotizadores)</td>
        <td class="px-2 text-right tabular-nums">${fmtInt(totCot)}</td>
        <td class="px-2 text-right tabular-nums whitespace-nowrap">${fmtUSD0(totMontoCot)}</td>
        <td class="px-2 text-right tabular-nums">${convTot.toFixed(1)}%</td>
        <td class="px-2 text-right tabular-nums">${fmtInt(totPed)}</td>
        <td class="px-2 text-right tabular-nums text-amber-800">${fmtInt(totPend)}</td>
        <td class="px-2.5 text-right tabular-nums text-emerald-900 whitespace-nowrap">${fmtUSD0(totNeto)}</td>
      </tr>`;
    }
    if (elContador) {
      elContador.textContent = `${rows.length} cotizadores`;
    }
  }
}

function poblarEstatusDocs() {
  if (!lastData) return;
  const elEstDoc = document.getElementById('f-estatus-doc');
  if (elEstDoc) {
    let lista = tabActiva === 'cotizaciones' ? lastData.docs_cot : (tabActiva === 'facturas' ? (lastData.docs_fac || []) : lastData.docs_ped);
    const est = [...new Set(lista.map(x => x.Estatus).filter(Boolean))].sort();
    elEstDoc.innerHTML = '<option value="">Todos los Estatus</option>' + est.map(e => `<option value="${escHtml(e)}">${escHtml(e)}</option>`).join('');
  }
  const estC = [...new Set((lastData.docs_cot || []).map(x => x.Estatus).filter(Boolean))].sort();
  const selVc = document.getElementById('vc-estatus');
  if (selVc) {
    const prevVc = selVc.value;
    selVc.innerHTML = '<option value="">Todos</option>' + estC.map(e => `<option value="${escHtml(e)}">${escHtml(e)}</option>`).join('');
    if (estC.includes(prevVc)) selVc.value = prevVc;
  }
}

function renderTablaDocs() {
  if (!lastData) return;
  const elEst = document.getElementById('f-estatus-doc');
  const thead = document.getElementById('thead-docs'), tbody = document.getElementById('tbody-docs'), aviso = document.getElementById('aviso-limite-docs');
  if (!elEst || !thead || !tbody) return;
  const estF = elEst.value, q = ((document.getElementById('f-buscar-doc') || {}).value || '').toLowerCase().trim();
  const btnExpCot = document.getElementById('btn-export-cot-full');
  if (btnExpCot) {
    btnExpCot.classList.toggle('hidden', tabActiva === 'facturas');
    btnExpCot.textContent = tabActiva === 'cotizaciones' ? 'Excel Cotizaciones Completo' : 'Excel Pedidos Completo';
  }

  if (tabActiva === 'pedidos') {
    aviso.textContent = lastData.total_docs_ped > lastData.docs_ped.length ? `Mostrando ${lastData.docs_ped.length} de ${fmtInt(lastData.total_docs_ped)}` : '';
    thead.innerHTML = `<tr><th class="px-2.5 py-2">Nro Pedido</th><th class="px-2.5 py-2">Fecha y Hora</th><th class="px-2.5 py-2">Origen</th><th class="px-2.5 py-2">Creador</th><th class="px-2.5 py-2">Asesor</th><th class="px-2.5 py-2">Zona</th><th class="px-2.5 py-2">Cliente</th><th class="px-2.5 py-2 text-right">Items</th><th class="px-2.5 py-2 text-right">Ped.</th><th class="px-2.5 py-2 text-right">Fact.</th><th class="px-2.5 py-2 text-right">Monto Ped.</th><th class="px-2.5 py-2 text-right">Neto Post-NC</th><th class="px-2.5 py-2 text-center">Estatus</th><th class="px-2.5 py-2 text-center sticky-col-r bg-brand-dark">Detalle</th></tr>`;
    const rows = lastData.docs_ped.filter(r => (!estF || r.Estatus === estF) && (!q || `${r.Nro_Pedido} ${r.Nro_Cot_Origen || ''} ${r.Usuario_Creador || ''} ${r.Cliente || ''} ${r.Asesor || ''} ${r.Zona || ''} ${r.Codigos || ''}`.toLowerCase().includes(q)));
    tbody.innerHTML = rows.map(r => `<tr class="group hover:bg-sky-50/70">
      <td class="px-2.5 py-2 font-mono font-semibold whitespace-nowrap">${escHtml(r.Nro_Pedido)}</td>
      <td class="px-2.5 py-2 text-slate-600 whitespace-nowrap">${escHtml((r.Fecha_Pedido || '').toString().slice(0, 16))}</td>
      <td class="px-2.5 py-2 text-slate-600 whitespace-nowrap">${escHtml(r.Origen_Pedido || '')}</td>
      <td class="px-2.5 py-2 font-mono text-brand-teal font-semibold whitespace-nowrap">${escHtml(r.Usuario_Creador || '')}</td>
      <td class="px-2.5 py-2 whitespace-nowrap">${escHtml(r.Asesor || '')}</td>
      <td class="px-2.5 py-2 text-slate-500 whitespace-nowrap">${escHtml(r.Zona || '')}</td>
      <td class="px-2.5 py-2 truncate max-w-[230px]" title="${escHtml(r.Cliente || '')}">${escHtml(r.Cliente || '')}</td>
      <td class="px-2.5 py-2 text-right">${fmtInt(r.Items)}</td><td class="px-2.5 py-2 text-right">${fmtInt(r.Cant_Pedida)}</td>
      <td class="px-2.5 py-2 text-right text-emerald-700 font-semibold">${fmtInt(r.Cant_Facturada)}</td>
      <td class="px-2.5 py-2 text-right whitespace-nowrap">${fmtUSD(r.Monto_Pedido_USD)}</td>
      <td class="px-2.5 py-2 text-right font-semibold text-emerald-700 whitespace-nowrap">${fmtUSD(r.Neto_Post_NC_USD)}</td>
      <td class="px-2.5 py-2 text-center">${badgeEstatus(r.Estatus)}</td>
      <td class="px-2.5 py-2 text-center sticky-col-r bg-white group-hover:bg-sky-50 whitespace-nowrap"><button onclick="abrirDetalleDocumento('pedido','${escHtml(r.Nro_Pedido)}')" class="bg-brand-dark hover:bg-brand-teal text-white px-2.5 py-1 rounded text-[11px] font-semibold">Ver items</button></td></tr>`).join('') || '<tr><td colspan="14" class="p-4 text-center text-slate-500">Sin pedidos.</td></tr>';
  } else if (tabActiva === 'cotizaciones') {
    aviso.textContent = lastData.total_docs_cot > lastData.docs_cot.length ? `Mostrando ${lastData.docs_cot.length} de ${fmtInt(lastData.total_docs_cot)}` : '';
    thead.innerHTML = `<tr><th class="px-2.5 py-2">Nro Cotiz.</th><th class="px-2.5 py-2">Fecha y Hora</th><th class="px-2.5 py-2">Cotizador</th><th class="px-2.5 py-2">Asesor</th><th class="px-2.5 py-2">Zona</th><th class="px-2.5 py-2">Cliente</th><th class="px-2.5 py-2 text-right">Items</th><th class="px-2.5 py-2 text-right">Cant.</th><th class="px-2.5 py-2 text-right">Monto Total</th><th class="px-2.5 py-2">Pedido Ref</th><th class="px-2.5 py-2">Factura Ref</th><th class="px-2.5 py-2 text-center">Estatus</th><th class="px-2.5 py-2 text-center sticky-col-r bg-brand-dark">Doc</th></tr>`;
    const rows = lastData.docs_cot.filter(r => (!estF || r.Estatus === estF) && (!q || `${r.Nro_Cotizacion} ${r.Usuario_Creador || ''} ${r.Cotizador_Nombre || ''} ${r.Cliente || ''} ${r.Asesor || ''} ${r.Codigos || ''}`.toLowerCase().includes(q)));
    tbody.innerHTML = rows.map(r => `<tr class="group hover:bg-sky-50/70">
      <td class="px-2.5 py-2 font-mono font-semibold whitespace-nowrap">${escHtml(r.Nro_Cotizacion)}</td>
      <td class="px-2.5 py-2 text-slate-600 whitespace-nowrap">${escHtml((r.Fecha_Cotizacion || '').toString().slice(0, 16))}</td>
      <td class="px-2.5 py-2 text-brand-teal font-semibold whitespace-nowrap">${escHtml(r.Cotizador_Nombre || r.Usuario_Creador || '')}</td>
      <td class="px-2.5 py-2 whitespace-nowrap">${escHtml(r.Asesor || '')}</td>
      <td class="px-2.5 py-2 text-slate-500 whitespace-nowrap">${escHtml(r.Zona || '')}</td>
      <td class="px-2.5 py-2 truncate max-w-[230px]" title="${escHtml(r.Cliente || '')}">${escHtml(r.Cliente || '')}</td>
      <td class="px-2.5 py-2 text-right">${fmtInt(r.Items)}</td><td class="px-2.5 py-2 text-right">${fmtInt(r.Cant_Total)}</td>
      <td class="px-2.5 py-2 text-right font-bold whitespace-nowrap">${fmtUSD(r.Monto_Cot_USD)}</td>
      <td class="px-2.5 py-2 font-mono text-slate-600 whitespace-nowrap">${escHtml(r.Nro_Pedido_Ref || '')}</td>
      <td class="px-2.5 py-2 font-mono text-slate-600 whitespace-nowrap">${escHtml(r.Nro_Factura_Ref || '')}${r.Nro_Factura_Ref ? ` <button type="button" onclick="event.stopPropagation(); descargarFacturaPDF('${escHtml(r.Nro_Factura_Ref)}', 0)" title="Ver PDF" class="ml-1 px-1.5 py-0.5 text-[10px] font-sans font-semibold rounded bg-rose-50 text-rose-700 border border-rose-200 hover:bg-rose-600 hover:text-white transition">PDF</button>` : ''}</td>
      <td class="px-2.5 py-2 text-center">${badgeEstatus(r.Estatus)}</td>
      <td class="px-2.5 py-2 text-center sticky-col-r bg-white group-hover:bg-sky-50 whitespace-nowrap"><button onclick="abrirCotizacionComoDocumento('${escHtml(r.Nro_Cotizacion)}')" class="bg-brand-teal text-white px-2.5 py-1 rounded text-[11px] font-semibold">Ver doc</button></td></tr>`).join('') || '<tr><td colspan="13" class="p-4 text-center text-slate-500">Sin cotizaciones.</td></tr>';
  } else {
    const listaFac = lastData.docs_fac || [];
    aviso.textContent = lastData.total_docs_fac > listaFac.length ? `Mostrando ${listaFac.length} de ${fmtInt(lastData.total_docs_fac)}` : '';
    thead.innerHTML = `<tr><th class="px-2.5 py-2">Nro Factura</th><th class="px-2.5 py-2">Fecha</th><th class="px-2.5 py-2">Pedido Ref</th><th class="px-2.5 py-2">Cotiz. Ref</th><th class="px-2.5 py-2">Asesor</th><th class="px-2.5 py-2">Zona</th><th class="px-2.5 py-2">Cliente</th><th class="px-2.5 py-2 text-right">Items</th><th class="px-2.5 py-2 text-right">Facturado</th><th class="px-2.5 py-2 text-right">NC</th><th class="px-2.5 py-2 text-right">Neto Post-NC</th><th class="px-2.5 py-2 text-center">Estatus</th><th class="px-2.5 py-2 text-center sticky-col-r bg-brand-dark">Detalle</th></tr>`;
    const rows = listaFac.filter(r => (!estF || r.Estatus === estF) && (!q || `${r.Nro_Factura} ${r.Nro_Pedido_Origen || ''} ${r.Cliente || ''} ${r.Asesor || ''}`.toLowerCase().includes(q)));
    tbody.innerHTML = rows.map(r => `<tr class="group hover:bg-sky-50/70">
      <td class="px-2.5 py-2 font-mono font-semibold whitespace-nowrap">${escHtml(r.Nro_Factura)}${r.Nro_Factura ? ` <button type="button" onclick="event.stopPropagation(); descargarFacturaPDF('${escHtml(r.Nro_Factura)}', 0)" title="Ver PDF de factura" class="ml-1.5 px-1.5 py-0.5 text-[10px] font-sans font-semibold rounded bg-rose-50 text-rose-700 border border-rose-200 hover:bg-rose-600 hover:text-white transition">PDF</button>` : ''}</td>
      <td class="px-2.5 py-2 text-slate-600 whitespace-nowrap">${escHtml((r.Fecha_Factura || '').toString().slice(0, 16))}</td>
      <td class="px-2.5 py-2 font-mono text-slate-600">${escHtml(r.Nro_Pedido_Origen || '')}</td>
      <td class="px-2.5 py-2 font-mono text-slate-600">${escHtml(r.Nro_Cot_Origen || '')}</td>
      <td class="px-2.5 py-2 whitespace-nowrap">${escHtml(r.Asesor || '')}</td>
      <td class="px-2.5 py-2 text-slate-500">${escHtml(r.Zona || '')}</td>
      <td class="px-2.5 py-2 truncate max-w-[230px]">${escHtml(r.Cliente || '')}</td>
      <td class="px-2.5 py-2 text-right">${fmtInt(r.Items)}</td>
      <td class="px-2.5 py-2 text-right font-semibold whitespace-nowrap">${fmtUSD(r.Monto_Facturado_USD)}</td>
      <td class="px-2.5 py-2 text-right text-rose-700 whitespace-nowrap">${fmtUSD(r.Monto_NC_USD)}</td>
      <td class="px-2.5 py-2 text-right font-bold text-emerald-700 whitespace-nowrap">${fmtUSD(r.Neto_Post_NC_USD)}</td>
      <td class="px-2.5 py-2 text-center">${badgeEstatus(r.Estatus)}</td>
      <td class="px-2.5 py-2 text-center sticky-col-r bg-white group-hover:bg-sky-50 whitespace-nowrap"><button onclick="abrirDetalleDocumento('factura','${escHtml(r.Nro_Factura)}')" class="bg-brand-dark text-white px-2.5 py-1 rounded text-[11px] font-semibold">Ver items</button></td></tr>`).join('') || '<tr><td colspan="13" class="p-4 text-center text-slate-500">Sin facturas.</td></tr>';
  }
}

/* ============================================================================
 * EMBUDO COMERCIAL EN GRAFICOS DE BALAS POR ZONA (CENTRO, NORTE, SUR)
 * ============================================================================ */
let _tgbUnidad = 'cant'; // Por defecto Cantidades del Embudo (Cot -> Ped -> Fac) o Valorizado USD
let _tgbOrden = 'facturado';
let _tgbLayoutCols = true;

function cambiarUnidadBalasGeneral(u) {
  _tgbUnidad = (u === 'usd') ? 'usd' : 'cant';
  const bUsd = document.getElementById('btn-tgb-usd');
  const bCant = document.getElementById('btn-tgb-cant');
  const clsOn = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-brand-dark text-white shadow-xs';
  const clsOff = 'px-3 py-1.5 text-xs font-semibold rounded-lg text-slate-600 hover:text-slate-900';
  if (bUsd) bUsd.className = (_tgbUnidad === 'usd') ? clsOn : clsOff;
  if (bCant) bCant.className = (_tgbUnidad === 'cant') ? clsOn : clsOff;
  const leyMeta = document.getElementById('lbl-tgb-leyenda-meta');
  if (leyMeta) leyMeta.classList.toggle('hidden', _tgbUnidad !== 'usd');
  renderEmbudoBalasPorZonaGeneral();
}

function cambiarOrdenBalasGeneral(ord) {
  _tgbOrden = ord || 'facturado';
  renderEmbudoBalasPorZonaGeneral();
}

function toggleLayoutBalasGeneral() {
  _tgbLayoutCols = !_tgbLayoutCols;
  const grid = document.getElementById('tg-balas-zonas-grid');
  const btn = document.getElementById('btn-tgb-layout');
  if (grid) {
    grid.className = _tgbLayoutCols
      ? 'grid grid-cols-1 xl:grid-cols-3 gap-4'
      : 'grid grid-cols-1 gap-5';
  }
  if (btn) {
    btn.textContent = _tgbLayoutCols ? 'Vista: 3 Zonas' : 'Vista: Amplia';
  }
  setTimeout(() => {
    ['CENTRO', 'NORTE', 'SUR'].forEach(z => {
      const ch = charts['chartBalaZona_' + z];
      if (ch && typeof ch.resize === 'function') ch.resize();
    });
  }, 60);
}

function _nombreCortoVendedor(nom) {
  const partes = String(nom || '').trim().split(/\s+/).filter(Boolean);
  if (partes.length <= 2) return partes.join(' ');
  return `${partes[0]} ${partes[1]}`;
}

function renderEmbudoBalasPorZonaGeneral() {
  const hostGrid = document.getElementById('tg-balas-zonas-grid');
  const hostIns = document.getElementById('tg-balas-insights');
  if (!hostGrid || !lastData) return;

  // Sincronizar estado visual de botones de unidad
  const bUsd = document.getElementById('btn-tgb-usd');
  const bCant = document.getElementById('btn-tgb-cant');
  const clsOn = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-brand-dark text-white shadow-xs';
  const clsOff = 'px-3 py-1.5 text-xs font-semibold rounded-lg text-slate-600 hover:text-slate-900';
  if (bUsd) bUsd.className = (_tgbUnidad === 'usd') ? clsOn : clsOff;
  if (bCant) bCant.className = (_tgbUnidad === 'cant') ? clsOn : clsOff;
  const leyMeta = document.getElementById('lbl-tgb-leyenda-meta');
  if (leyMeta) leyMeta.classList.toggle('hidden', _tgbUnidad !== 'usd');

  const rawRows = Array.isArray(lastData.resumen_asesores) ? lastData.resumen_asesores : [];
  const codsExcl = new Set(['000', '001', '030', '947']);
  const usaOficial = rawRows.some(r => Math.abs(Number(r.Oficial_Venta_Neta_USD || 0)) > 0.01);

  const vendedores = rawRows
    .filter(r => {
      const cod = String(r.Cod_Asesor_Norm || '').trim();
      const est = String(r.Estado_Asesor || '').trim().toUpperCase();
      const nom = String(r.Asesor || '').trim().toUpperCase();
      if (codsExcl.has(cod) || nom.startsWith('OFICINA')) return false;
      if (est === 'INACTIVO' && cod !== '999') return false;
      return true;
    })
    .map(r => {
      const cod = String(r.Cod_Asesor_Norm || '').trim();
      const ubi = String(r.Ubi || 'CENTRO').trim().toUpperCase();
      const cotDocs = Number(r.Cotizaciones || 0);
      const pedDocs = Number(r.Pedidos || 0);
      const pendDocs = Number(r.Ped_Pendientes || 0);
      const facRaw = Number(r.Facturas_Mes || 0);
      const facDocs = facRaw > 0 ? facRaw : Math.max(0, pedDocs - pendDocs);
      const ncDocsRaw = Number(r.NC_Docs || 0);

      const cotUsd = Number(r.Monto_Cotizado_USD || 0);
      const pedUsd = Number(r.Monto_Pedido_USD || 0);
      const facUsd = usaOficial ? Number(r.Oficial_Venta_Neta_USD || 0) : Number(r.Neto_Post_NC_USD || 0);
      const ncUsdAbs = Math.abs(usaOficial ? Number(r.Oficial_NC_USD || 0) : Number(r.Monto_NC_USD || 0));
      const brutaRaw = usaOficial ? Number(r.Oficial_Venta_Bruta_USD || 0) : (facUsd + ncUsdAbs);
      const brutaUsd = Math.max(facUsd, brutaRaw > 0 ? brutaRaw : (facUsd + ncUsdAbs));
      const ncDocs = ncDocsRaw > 0 ? ncDocsRaw : (ncUsdAbs >= 1 ? 1 : 0);
      const facNetasDocs = Math.max(0, facDocs - ncDocs);
      const pctMermaNc = brutaUsd > 0 ? (ncUsdAbs / brutaUsd * 100) : 0;

      const metaMes = (usaOficial && Number(r.Oficial_Cuota_USD || 0) > 0)
        ? Number(r.Oficial_Cuota_USD)
        : Number(r.Meta_Mes_USD || 0);
      const metaEsp = Number(r.Meta_Esperada_USD || 0);

      const convCotPedDocs = cotDocs > 0 ? (pedDocs / cotDocs * 100) : 0;
      const convCierreDocs = cotDocs > 0 ? (Math.min(cotDocs, facNetasDocs) / cotDocs * 100) : 0;
      const convCierreUsd = cotUsd > 0 ? (facUsd / cotUsd * 100) : 0;
      const fugaDocs = Math.max(0, cotDocs - pedDocs);
      const fugaUsd = Math.max(0, cotUsd - pedUsd);

      return {
        cod,
        asesor: String(r.Asesor || `Asesor ${cod}`).trim(),
        asesorCorto: _nombreCortoVendedor(r.Asesor || `Asesor ${cod}`),
        sede: String(r.Zona || '').trim(),
        ubi,
        cotDocs,
        pedDocs,
        pendDocs,
        facDocs,
        ncDocs,
        facNetasDocs,
        cotUsd,
        pedUsd,
        brutaUsd,
        ncUsdAbs,
        pctMermaNc,
        facUsd,
        metaMes,
        metaEsp,
        convCotPedDocs,
        convCierreDocs,
        convCierreUsd,
        fugaDocs,
        fugaUsd,
      };
    })
    .filter(v => (v.cotDocs > 0 || v.pedDocs > 0 || v.facUsd !== 0 || v.ncUsdAbs > 0 || v.metaMes > 0));

  // 1. Renderizar los 4 Insights Inteligentes + Registro Global de Notas de Credito
  if (hostIns) {
    const conBaseCot = vendedores.filter(v => v.cotDocs >= 5);
    const liderConv = (conBaseCot.length ? conBaseCot : vendedores).slice().sort((a, b) => b.convCotPedDocs - a.convCotPedDocs)[0] || null;
    const mayorBolsaAbierta = vendedores.slice().sort((a, b) => b.fugaDocs - a.fugaDocs || b.fugaUsd - a.fugaUsd)[0] || null;
    const totPend = vendedores.reduce((s, v) => s + v.pendDocs, 0);
    const topPend = vendedores.filter(v => v.pendDocs > 0).sort((a, b) => b.pendDocs - a.pendDocs)[0] || null;

    const totNcDocs = vendedores.reduce((s, v) => s + v.ncDocs, 0);
    const totNcUsd = vendedores.reduce((s, v) => s + v.ncUsdAbs, 0);
    const totBrutaUsd = vendedores.reduce((s, v) => s + v.brutaUsd, 0);
    const pctNcTotal = totBrutaUsd > 0 ? (totNcUsd / totBrutaUsd * 100) : 0;
    const topNcVend = vendedores.filter(v => v.ncUsdAbs > 0 || v.ncDocs > 0).sort((a, b) => b.ncUsdAbs - a.ncUsdAbs || b.ncDocs - a.ncDocs)[0] || null;

    hostIns.innerHTML = `
      <div ${liderConv ? `onclick="window.abrirDrawerAsesor && window.abrirDrawerAsesor('${escHtml(liderConv.cod)}','${escHtml(liderConv.asesor)}')" class="cursor-pointer hover:border-emerald-300 transition rounded-xl border border-emerald-200/80 bg-emerald-50/50 p-3"` : 'class="rounded-xl border border-slate-200 bg-slate-50 p-3"'}>
        <div class="flex items-center justify-between gap-2">
          <span class="text-[10px] font-extrabold uppercase tracking-wider text-emerald-800">Lider Conversion Embudo</span>
          <span class="px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[10px] font-bold">${liderConv ? liderConv.convCotPedDocs.toFixed(1) + '% Cot→Ped' : '-'}</span>
        </div>
        <p class="text-xs font-extrabold text-slate-900 mt-1 truncate">${liderConv ? `${escHtml(liderConv.asesor)} (${escHtml(liderConv.sede)})` : 'Sin datos'}</p>
        <p class="text-[11px] text-slate-600 mt-0.5 tabular-nums">${liderConv ? `${fmtInt(liderConv.cotDocs)} cot. &rarr; ${fmtInt(liderConv.pedDocs)} ped. &rarr; ${fmtInt(liderConv.facDocs)} FA (${fmtUSD0(liderConv.facUsd)})` : '-'}</p>
      </div>

      <div ${mayorBolsaAbierta ? `onclick="window.abrirDrawerAsesor && window.abrirDrawerAsesor('${escHtml(mayorBolsaAbierta.cod)}','${escHtml(mayorBolsaAbierta.asesor)}')" class="cursor-pointer hover:border-sky-300 transition rounded-xl border border-sky-200/80 bg-sky-50/50 p-3"` : 'class="rounded-xl border border-slate-200 bg-slate-50 p-3"'}>
        <div class="flex items-center justify-between gap-2">
          <span class="text-[10px] font-extrabold uppercase tracking-wider text-sky-900">Oportunidad por Convertir</span>
          <span class="px-1.5 py-0.5 rounded bg-sky-100 text-sky-900 text-[10px] font-bold">${mayorBolsaAbierta ? fmtInt(mayorBolsaAbierta.fugaDocs) + ' cot. abiertas' : '-'}</span>
        </div>
        <p class="text-xs font-extrabold text-slate-900 mt-1 truncate">${mayorBolsaAbierta ? `${escHtml(mayorBolsaAbierta.asesor)} (${escHtml(mayorBolsaAbierta.sede)})` : 'Sin cartera abierta'}</p>
        <p class="text-[11px] text-slate-600 mt-0.5 tabular-nums">${mayorBolsaAbierta ? `Por cerrar aprox.: ${fmtUSD0(mayorBolsaAbierta.fugaUsd)} de ${fmtUSD0(mayorBolsaAbierta.cotUsd)}` : '-'}</p>
      </div>

      <div ${topPend ? `onclick="window.abrirDrawerAsesor && window.abrirDrawerAsesor('${escHtml(topPend.cod)}','${escHtml(topPend.asesor)}')" class="cursor-pointer hover:border-amber-300 transition rounded-xl border border-amber-200/80 bg-amber-50/50 p-3"` : 'class="rounded-xl border border-slate-200 bg-slate-50 p-3"'}>
        <div class="flex items-center justify-between gap-2">
          <span class="text-[10px] font-extrabold uppercase tracking-wider text-amber-900">Pedidos por Facturar</span>
          <span class="px-1.5 py-0.5 rounded ${totPend > 0 ? 'bg-amber-200/80 text-amber-950' : 'bg-emerald-100 text-emerald-800'} text-[10px] font-bold">${fmtInt(totPend)} pend.</span>
        </div>
        <p class="text-xs font-extrabold text-slate-900 mt-1 truncate">${topPend ? `Foco: ${escHtml(topPend.asesor)} (${fmtInt(topPend.pendDocs)} ped. pend.)` : '0 pedidos retenidos — Al dia'}</p>
        <p class="text-[11px] text-slate-600 mt-0.5">${totPend > 0 ? 'Pedidos aprobados listos para convertirse en factura.' : 'Todos los pedidos aprobados estan facturados.'}</p>
      </div>

      <div ${topNcVend ? `onclick="window.abrirDrawerAsesor && window.abrirDrawerAsesor('${escHtml(topNcVend.cod)}','${escHtml(topNcVend.asesor)}','mov')" class="cursor-pointer hover:border-rose-300 transition rounded-xl border border-rose-200/85 bg-rose-50/55 p-3"` : 'class="rounded-xl border border-slate-200 bg-slate-50 p-3"'}>
        <div class="flex items-center justify-between gap-2">
          <span class="text-[10px] font-extrabold uppercase tracking-wider text-rose-800">Impacto Notas de Credito</span>
          <span class="px-1.5 py-0.5 rounded ${totNcDocs > 0 ? 'bg-rose-100 text-rose-800' : 'bg-emerald-100 text-emerald-800'} text-[10px] font-bold">${fmtInt(totNcDocs)} NC &middot; ${pctNcTotal.toFixed(1)}%</span>
        </div>
        <p class="text-xs font-extrabold text-rose-700 mt-1 truncate tabular-nums">${totNcUsd > 0 ? `-${fmtUSD0(totNcUsd)} descontados de ${fmtUSD0(totBrutaUsd)}` : '$0 en devoluciones'}</p>
        <p class="text-[11px] text-slate-600 mt-0.5 truncate">${topNcVend ? `Mayor NC: ${escHtml(topNcVend.asesorCorto)} (-${fmtInt(topNcVend.ncDocs)} NC · -${fmtUSD0(topNcVend.ncUsdAbs)})` : 'Sin notas de credito registradas en vendedores.'}</p>
      </div>
    `;
  }

  // 2. Construir los 3 Paneles Regionales: ZONA CENTRO, ZONA NORTE, ZONA SUR
  const ZONAS_CFG = [
    { key: 'CENTRO', titulo: 'ZONA CENTRO', sub: 'Ate · Ayacucho', accent: 'border-t-4 border-t-brand-dark', badgeCls: 'bg-slate-900 text-white' },
    { key: 'NORTE', titulo: 'ZONA NORTE', sub: 'Trujillo · Chiclayo · Piura', accent: 'border-t-4 border-t-brand-teal', badgeCls: 'bg-brand-teal text-white' },
    { key: 'SUR', titulo: 'ZONA SUR', sub: 'Arequipa', accent: 'border-t-4 border-t-emerald-600', badgeCls: 'bg-emerald-700 text-white' },
  ];

  const ubiFiltroAct = String((document.getElementById('f-ubi') || {}).value || '').trim().toUpperCase();
  const zonasMostrar = ubiFiltroAct
    ? ZONAS_CFG.filter(z => z.key === ubiFiltroAct)
    : ZONAS_CFG;

  hostGrid.className = (zonasMostrar.length === 1 || !_tgbLayoutCols)
    ? 'grid grid-cols-1 gap-5'
    : 'grid grid-cols-1 xl:grid-cols-3 gap-4';

  const ordenarLista = (arr) => {
    return arr.slice().sort((a, b) => {
      if (_tgbOrden === 'cotizado') {
        return (_tgbUnidad === 'usd' ? b.cotUsd - a.cotUsd : b.cotDocs - a.cotDocs) || (b.facUsd - a.facUsd);
      }
      if (_tgbOrden === 'nc') {
        return (_tgbUnidad === 'usd' ? b.ncUsdAbs - a.ncUsdAbs : b.ncDocs - a.ncDocs) || (b.ncUsdAbs - a.ncUsdAbs);
      }
      if (_tgbOrden === 'conversion') {
        const ca = _tgbUnidad === 'usd' ? a.convCierreUsd : a.convCotPedDocs;
        const cb = _tgbUnidad === 'usd' ? b.convCierreUsd : b.convCotPedDocs;
        return (cb - ca) || (b.facUsd - a.facUsd);
      }
      if (_tgbOrden === 'pendientes') {
        return (b.pendDocs - a.pendDocs) || (b.pedDocs - a.pedDocs);
      }
      return (_tgbUnidad === 'usd' ? b.facUsd - a.facUsd : b.facNetasDocs - a.facNetasDocs) || (b.pedDocs - a.pedDocs);
    });
  };

  // Destruir canvases previos de las 3 zonas antes de reinyectar HTML
  ['CENTRO', 'NORTE', 'SUR'].forEach(zk => {
    const cid = 'chartBalaZona_' + zk;
    if (charts[cid]) {
      charts[cid].destroy();
      delete charts[cid];
    }
  });

  const datosPorZona = {};
  hostGrid.innerHTML = zonasMostrar.map(z => {
    const listaZ = ordenarLista(vendedores.filter(v => v.ubi === z.key));
    datosPorZona[z.key] = listaZ;

    const zCotD = listaZ.reduce((s, v) => s + v.cotDocs, 0);
    const zPedD = listaZ.reduce((s, v) => s + v.pedDocs, 0);
    const zPendD = listaZ.reduce((s, v) => s + v.pendDocs, 0);
    const zFacD = listaZ.reduce((s, v) => s + v.facDocs, 0);
    const zNcD = listaZ.reduce((s, v) => s + v.ncDocs, 0);
    const zFacNetasD = Math.max(0, zFacD - zNcD);

    const zCotU = listaZ.reduce((s, v) => s + v.cotUsd, 0);
    const zPedU = listaZ.reduce((s, v) => s + v.pedUsd, 0);
    const zBrutaU = listaZ.reduce((s, v) => s + v.brutaUsd, 0);
    const zNcU = listaZ.reduce((s, v) => s + v.ncUsdAbs, 0);
    const zFacU = listaZ.reduce((s, v) => s + v.facUsd, 0);
    const zMetaU = listaZ.reduce((s, v) => s + v.metaMes, 0);
    const zAvMeta = zMetaU > 0 ? (zFacU / zMetaU * 100) : 0;
    const zPctMermaNc = zBrutaU > 0 ? (zNcU / zBrutaU * 100) : 0;

    const pasoCotPedD = zCotD > 0 ? (zPedD / zCotD * 100) : 0;
    const pasoPedFacD = zPedD > 0 ? (Math.min(zPedD, zFacD) / zPedD * 100) : 0;
    const convTotD = zCotD > 0 ? (Math.min(zCotD, zFacNetasD) / zCotD * 100) : 0;
    const convTotU = zCotU > 0 ? (zFacU / zCotU * 100) : 0;

    // Anchos visuales del embudo escalonado de la zona
    const baseMaxD = Math.max(1, zCotD, zPedD, zFacD);
    const wCot = Math.max(12, Math.round((zCotD / baseMaxD) * 100));
    const wPed = zPedD > 0 ? Math.max(10, Math.round((zPedD / baseMaxD) * 100)) : 0;
    const wFacBruta = zFacD > 0 ? Math.max(8, Math.round((zFacD / baseMaxD) * 100)) : 0;
    const wFacNeta = zFacNetasD > 0 ? Math.max(6, Math.round((zFacNetasD / baseMaxD) * 100)) : 0;

    const chartHeightPx = Math.max(190, listaZ.length * 36 + 52);

    const filasTablaZ = listaZ.map(v => {
      const pctShow = _tgbUnidad === 'usd' ? v.convCierreUsd : v.convCotPedDocs;
      const pctCls = pctShow >= 55 ? 'text-emerald-700 font-bold' : (pctShow >= 35 ? 'text-brand-teal font-semibold' : 'text-rose-700 font-semibold');
      const ncCell = (v.ncDocs > 0 || v.ncUsdAbs >= 1)
        ? `<div class="leading-tight text-rose-700 font-bold">-${fmtInt(v.ncDocs)} <span class="block text-[9.5px] font-semibold">-${fmtUSD0(v.ncUsdAbs)}</span></div>`
        : '<span class="text-slate-300">-</span>';
      return `
        <tr onclick="window.abrirDrawerAsesor && window.abrirDrawerAsesor('${escHtml(v.cod)}','${escHtml(v.asesor)}')" class="cursor-pointer hover:bg-sky-50/80 transition-colors">
          <td class="px-2 py-1.5 font-semibold text-slate-800 whitespace-nowrap truncate max-w-[125px]" title="${escHtml(v.asesor)} (${escHtml(v.sede)})">
            <span class="text-[10px] font-mono text-slate-400 mr-1">${escHtml(v.cod)}</span>${escHtml(v.asesorCorto)}
          </td>
          <td class="px-1.5 py-1.5 text-right tabular-nums text-slate-600">${fmtInt(v.cotDocs)}</td>
          <td class="px-1.5 py-1.5 text-right tabular-nums font-semibold text-sky-700">${fmtInt(v.pedDocs)}${v.pendDocs > 0 ? `<span class="block text-[9px] text-amber-700 font-bold">${fmtInt(v.pendDocs)} pend</span>` : ''}</td>
          <td class="px-1.5 py-1.5 text-right tabular-nums font-semibold text-slate-700" title="Facturado Bruto: ${fmtUSD0(v.brutaUsd)}">${fmtInt(v.facDocs)}</td>
          <td class="px-1.5 py-1.5 text-right tabular-nums whitespace-nowrap" onclick="event.stopPropagation(); window.abrirDrawerAsesor && window.abrirDrawerAsesor('${escHtml(v.cod)}','${escHtml(v.asesor)}','mov')" title="Clic para auditar las Notas de Credito aplicadas: ${fmtInt(v.ncDocs)} doc. (-${fmtUSD0(v.ncUsdAbs)})">${ncCell}</td>
          <td class="px-2 py-1.5 text-right tabular-nums font-extrabold text-emerald-700 whitespace-nowrap" title="Bruto ${fmtUSD0(v.brutaUsd)} - NC ${fmtUSD0(v.ncUsdAbs)} = Neto ${fmtUSD0(v.facUsd)}">${fmtUSD0(v.facUsd)}</td>
          <td class="px-1.5 py-1.5 text-right tabular-nums ${pctCls}">${pctShow.toFixed(0)}%</td>
        </tr>
      `;
    }).join('');

    return `
      <div class="rounded-xl border border-slate-200/90 bg-white shadow-xs flex flex-col justify-between overflow-hidden ${z.accent}">
        <div class="p-4 space-y-3">
          <!-- Cabecera de la Zona -->
          <div class="flex items-start justify-between gap-2">
            <div>
              <div class="flex items-center gap-2">
                <span class="px-2 py-0.5 rounded text-[10.5px] font-extrabold tracking-wide ${z.badgeCls}">${escHtml(z.titulo)}</span>
                <span class="text-[11px] font-semibold text-slate-500">${listaZ.length} vendedores</span>
              </div>
              <p class="text-[10.5px] text-slate-400 mt-0.5">${escHtml(z.sub)}</p>
            </div>
            <div class="text-right tabular-nums">
              <p class="text-sm font-extrabold text-emerald-700">${fmtUSD0(zFacU)}</p>
              <p class="text-[10.5px] font-semibold text-slate-500">${zMetaU > 0 ? `${zAvMeta.toFixed(1)}% de Meta ${fmtUSDk(zMetaU)}` : 'Neto Post-NC'}</p>
            </div>
          </div>

          <!-- Embudo Macro Visual de la Zona (Cotiz -> Pedidos -> Fact. Bruta - NC = Neto Real) -->
          <div class="rounded-xl bg-slate-50 border border-slate-200/80 p-3 space-y-1.5">
            <div class="flex items-center justify-between text-[10px] font-bold uppercase tracking-wider text-slate-500 pb-0.5">
              <span>Embudo ${escHtml(z.titulo)}</span>
              <span class="text-emerald-700">Conv. Neta USD: ${convTotU.toFixed(1)}%</span>
            </div>

            <!-- Etapa 1: Cotizaciones -->
            <div class="space-y-0.5">
              <div class="flex items-center justify-between text-[11px] tabular-nums">
                <span class="font-semibold text-slate-700">1. Cotizaciones</span>
                <span><strong class="text-slate-900">${fmtInt(zCotD)} cot.</strong> <span class="text-slate-400">(${fmtUSD0(zCotU)})</span></span>
              </div>
              <div class="w-full h-2 bg-slate-200/70 rounded-full overflow-hidden">
                <div class="h-full bg-slate-400 rounded-full" style="width:${wCot}%"></div>
              </div>
            </div>

            <div class="flex items-center justify-between text-[10px] text-slate-500 pl-2">
              <span>&#8627; <strong class="text-sky-700">${pasoCotPedD.toFixed(1)}%</strong> pasan a pedido</span>
              <span>Sin pedido: <strong>${fmtInt(Math.max(0, zCotD - zPedD))}</strong></span>
            </div>

            <!-- Etapa 2: Pedidos -->
            <div class="space-y-0.5">
              <div class="flex items-center justify-between text-[11px] tabular-nums">
                <span class="font-semibold text-sky-900">2. Pedidos ${zPendD > 0 ? `<span class="ml-1 px-1.5 py-0.2 rounded bg-amber-100 text-amber-800 text-[9.5px] font-bold">${fmtInt(zPendD)} pend.</span>` : ''}</span>
                <span><strong class="text-sky-800">${fmtInt(zPedD)} ped.</strong> <span class="text-slate-400">(${fmtUSD0(zPedU)})</span></span>
              </div>
              <div class="w-full h-2 bg-slate-200/70 rounded-full overflow-hidden">
                <div class="h-full bg-sky-500 rounded-full" style="width:${wPed}%"></div>
              </div>
            </div>

            <!-- Etapa 3: Facturacion Bruta -->
            <div class="space-y-0.5 pt-0.5">
              <div class="flex items-center justify-between text-[11px] tabular-nums">
                <span class="font-semibold text-slate-700">3. Facturacion Bruta (FA/BV)</span>
                <span><strong class="text-slate-800">${fmtInt(zFacD)} FA</strong> <span class="text-slate-500">(${fmtUSD0(zBrutaU)})</span></span>
              </div>
            </div>

            <!-- Etapa 4: (-) Notas de Credito (Cantidad + Valorizado USD) -->
            <div class="flex items-center justify-between rounded-lg px-2 py-1 text-[11px] tabular-nums ${zNcU > 0 || zNcD > 0 ? 'bg-rose-50 border border-rose-200/80 text-rose-800' : 'bg-white border border-slate-200/70 text-slate-500'}">
              <span class="font-bold">4. (&minus;) Notas de Credito</span>
              <span class="font-extrabold">${zNcD > 0 || zNcU > 0 ? `-${fmtInt(zNcD)} NC &middot; -${fmtUSD0(zNcU)} (${zPctMermaNc.toFixed(1)}%)` : '0 NC &middot; $0'}</span>
            </div>

            <!-- Etapa 5: (=) Facturado Neto Real Post-NC -->
            <div class="space-y-0.5 pt-0.5">
              <div class="flex items-center justify-between text-[11px] tabular-nums">
                <span class="font-extrabold text-emerald-800">5. (=) Facturado Neto Real</span>
                <span><strong class="text-emerald-700">${fmtInt(zFacNetasD)} netas</strong> <span class="font-extrabold text-emerald-800">(${fmtUSD0(zFacU)})</span></span>
              </div>
              <div class="relative w-full h-2.5 bg-slate-200/70 rounded-full overflow-hidden">
                <div class="absolute inset-y-0 left-0 bg-rose-400 rounded-full" title="Facturado Bruto antes de NC" style="width:${wFacBruta}%"></div>
                <div class="absolute inset-y-0 left-0 bg-emerald-600 rounded-full" title="Facturado Neto Post-NC" style="width:${wFacNeta}%"></div>
              </div>
            </div>
          </div>

          <!-- Grafico de Balas de Vendedores de la Zona -->
          <div>
            <div class="flex items-center justify-between mb-1">
              <h3 class="text-[11px] font-extrabold uppercase tracking-wide text-slate-700">Balas por Vendedor (${_tgbUnidad === 'usd' ? 'USD $' : 'Documentos'})</h3>
              <span class="text-[10px] text-slate-400">Verde: Neto &middot; Rojo: NC</span>
            </div>
            ${listaZ.length
              ? `<div class="relative w-full" style="height:${chartHeightPx}px;"><canvas id="chartBalaZona_${z.key}"></canvas></div>`
              : `<p class="p-6 text-center text-xs text-slate-400">Sin vendedores con actividad en ${escHtml(z.titulo)}.</p>`}
          </div>
        </div>

        <!-- Tabla Compacta del Embudo con Notas de Credito (Cantidad + USD) -->
        ${listaZ.length ? `
        <div class="border-t border-slate-200 bg-slate-50/40 px-3 py-2.5">
          <div class="overflow-x-auto rounded-lg border border-slate-200/90 bg-white">
            <table class="w-full text-[11px] text-left border-collapse" data-export-name="Embudo_Zona_${z.key}">
              <thead class="bg-slate-800 text-white text-[10px] uppercase">
                <tr>
                  <th class="px-2 py-1.5">Vendedor</th>
                  <th class="px-1.5 py-1.5 text-right" title="Cotizaciones generadas">Cot.</th>
                  <th class="px-1.5 py-1.5 text-right" title="Pedidos aprobados (y pendientes)">Ped.</th>
                  <th class="px-1.5 py-1.5 text-right" title="Comprobantes de Facturacion Bruta emitidos (FA/BV)">FA</th>
                  <th class="px-1.5 py-1.5 text-right text-rose-200" title="Notas de Credito aplicadas: Cantidad de documentos y Monto USD descontado">NC (Cant/$)</th>
                  <th class="px-2 py-1.5 text-right text-emerald-200" title="Facturado Neto Real Post-NC (Bruto menos Notas de Credito)">Neto $</th>
                  <th class="px-1.5 py-1.5 text-right" title="${_tgbUnidad === 'usd' ? '% Conversion Neta USD (Neto/Cotizado)' : '% Conversion a Pedido (Pedidos/Cotizaciones)'}">% Conv</th>
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100">${filasTablaZ}</tbody>
              <tfoot>
                <tr class="bg-slate-100 font-extrabold text-slate-900 border-t border-slate-300">
                  <td class="px-2 py-1.5">TOTAL ${escHtml(z.key)}</td>
                  <td class="px-1.5 py-1.5 text-right tabular-nums">${fmtInt(zCotD)}</td>
                  <td class="px-1.5 py-1.5 text-right tabular-nums text-sky-800">${fmtInt(zPedD)}${zPendD > 0 ? `<span class="block text-[9px] text-amber-800">${fmtInt(zPendD)} pend</span>` : ''}</td>
                  <td class="px-1.5 py-1.5 text-right tabular-nums">${fmtInt(zFacD)}</td>
                  <td class="px-1.5 py-1.5 text-right tabular-nums ${zNcD > 0 || zNcU > 0 ? 'text-rose-700' : 'text-slate-400'}">${zNcD > 0 || zNcU > 0 ? `-${fmtInt(zNcD)}<span class="block text-[9.5px]">-${fmtUSD0(zNcU)}</span>` : '-'}</td>
                  <td class="px-2 py-1.5 text-right tabular-nums text-emerald-800 whitespace-nowrap">${fmtUSD0(zFacU)}</td>
                  <td class="px-1.5 py-1.5 text-right tabular-nums text-brand-teal">${(_tgbUnidad === 'usd' ? convTotU : pasoCotPedD).toFixed(0)}%</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </div>` : ''}
      </div>
    `;
  }).join('');

  // 3. Instanciar los 3 Graficos de Balas Chart.js con capas anidadas y marcador de Meta Esperada
  const esUsd = (_tgbUnidad === 'usd');

  zonasMostrar.forEach(z => {
    const listaZ = datosPorZona[z.key] || [];
    if (!listaZ.length) return;
    const canvasId = 'chartBalaZona_' + z.key;
    const canvasEl = document.getElementById(canvasId);
    if (!canvasEl) return;

    const labels = listaZ.map(v => v.asesorCorto);
    const valsCot = listaZ.map(v => esUsd ? v.cotUsd : v.cotDocs);
    const valsPed = listaZ.map(v => esUsd ? v.pedUsd : v.pedDocs);
    const valsBruta = listaZ.map(v => esUsd ? v.brutaUsd : v.facDocs);
    const valsNeta = listaZ.map(v => esUsd ? Math.max(0, v.facUsd) : v.facNetasDocs);
    const metasEsp = listaZ.map(v => esUsd ? v.metaEsp : 0);

    // Plugin inline para pintar la marca vertical de Meta Esperada al Corte sobre cada bala en modo USD
    const bulletTargetPlugin = {
      id: 'tcBulletTarget_' + z.key,
      afterDatasetsDraw(chart) {
        if (!esUsd) return;
        const { ctx, scales } = chart;
        const xScale = scales.x;
        const yScale = scales.y;
        if (!xScale || !yScale) return;
        ctx.save();
        metasEsp.forEach((mVal, idx) => {
          if (!mVal || mVal <= 0) return;
          const xPos = xScale.getPixelForValue(mVal);
          if (xPos < xScale.left || xPos > xScale.right) return;
          const yPos = yScale.getPixelForValue(idx);
          ctx.strokeStyle = '#D97706';
          ctx.lineWidth = 2.4;
          ctx.beginPath();
          ctx.moveTo(xPos, yPos - 9);
          ctx.lineTo(xPos, yPos + 9);
          ctx.stroke();
        });
        ctx.restore();
      },
    };

    const maxX = Math.max(
      1,
      ...valsCot,
      ...valsPed,
      ...valsBruta,
      ...valsNeta,
      ...(esUsd ? metasEsp.map(m => m * 1.05) : [0])
    );

    charts[canvasId] = new Chart(canvasEl, {
      type: 'bar',
      plugins: [bulletTargetPlugin],
      data: {
        labels,
        datasets: [
          {
            label: esUsd ? '1. Cotizado USD' : '1. Cotizaciones',
            data: valsCot,
            backgroundColor: '#E2E8F0',
            hoverBackgroundColor: '#CBD5E1',
            borderRadius: 4,
            barPercentage: 0.86,
            categoryPercentage: 0.84,
            grouped: false,
            order: 4,
          },
          {
            label: esUsd ? '2. Pedidos USD' : '2. Pedidos',
            data: valsPed,
            backgroundColor: '#38BDF8',
            hoverBackgroundColor: '#0284C7',
            borderRadius: 4,
            barPercentage: 0.58,
            categoryPercentage: 0.84,
            grouped: false,
            order: 3,
          },
          {
            label: esUsd ? 'Facturado Bruto (antes de NC)' : 'Facturas Brutas (antes de NC)',
            data: valsBruta,
            backgroundColor: '#FB7185',
            hoverBackgroundColor: '#E11D48',
            borderRadius: 4,
            barPercentage: 0.34,
            categoryPercentage: 0.84,
            grouped: false,
            order: 2,
          },
          {
            label: esUsd ? '3. Facturado Neto Post-NC' : '3. Facturas Netas (FA - NC)',
            data: valsNeta,
            backgroundColor: listaZ.map(v => {
              if (esUsd && v.metaEsp > 0 && v.facUsd < v.metaEsp * 0.75) return '#0D9488';
              return '#059669';
            }),
            hoverBackgroundColor: '#047857',
            borderRadius: 4,
            barPercentage: 0.34,
            categoryPercentage: 0.84,
            grouped: false,
            order: 1,
          },
        ],
      },
      options: {
        indexAxis: 'y',
        responsive: true,
        maintainAspectRatio: false,
        onClick: (evt, elems) => {
          if (elems && elems.length > 0) {
            const v = listaZ[elems[0].index];
            if (v && typeof window.abrirDrawerAsesor === 'function') {
              window.abrirDrawerAsesor(v.cod, v.asesor);
            }
          }
        },
        interaction: { mode: 'index', axis: 'y', intersect: false },
        layout: { padding: { top: 2, right: 10, left: 0, bottom: 0 } },
        plugins: {
          legend: { display: false },
          tooltip: {
            backgroundColor: '#0F172A',
            titleColor: '#F8FAFC',
            bodyColor: '#E2E8F0',
            borderColor: '#334155',
            borderWidth: 1,
            padding: 10,
            cornerRadius: 8,
            callbacks: {
              title: (items) => {
                if (!items || !items.length) return '';
                const v = listaZ[items[0].dataIndex];
                return v ? `${v.asesor} (#${v.cod} · ${v.sede})` : '';
              },
              label: (ctx) => {
                const val = Number(ctx.parsed.x || 0);
                return ` ${ctx.dataset.label}: ${esUsd ? fmtUSD0(val) : fmtInt(val)}`;
              },
              afterBody: (items) => {
                if (!items || !items.length) return [];
                const v = listaZ[items[0].dataIndex];
                if (!v) return [];
                const lines = [
                  ` Embudo Docs: ${fmtInt(v.cotDocs)} cot → ${fmtInt(v.pedDocs)} ped → ${fmtInt(v.facDocs)} FA - ${fmtInt(v.ncDocs)} NC = ${fmtInt(v.facNetasDocs)} netas`,
                  ` Facturacion USD: Bruto ${fmtUSD0(v.brutaUsd)} - NC ${fmtUSD0(v.ncUsdAbs)} = Neto ${fmtUSD0(v.facUsd)}`,
                  ` Conv. a Pedido: ${v.convCotPedDocs.toFixed(1)}% | Conv. Neta USD: ${v.convCierreUsd.toFixed(1)}%`,
                ];
                if (v.ncDocs > 0 || v.ncUsdAbs > 0) lines.push(` Merma por Notas de Credito: -${fmtInt(v.ncDocs)} NC (-${fmtUSD0(v.ncUsdAbs)} · ${v.pctMermaNc.toFixed(1)}% s/ Bruto)`);
                if (v.pendDocs > 0) lines.push(` Pedidos pendientes de facturar: ${fmtInt(v.pendDocs)}`);
                if (v.metaMes > 0) lines.push(` Meta Mes: ${fmtUSD0(v.metaMes)} (Esperado corte: ${fmtUSD0(v.metaEsp)})`);
                return lines;
              },
            },
          },
        },
        scales: {
          x: {
            beginAtZero: true,
            suggestedMax: maxX,
            border: { display: false },
            grid: { color: '#F1F5F9' },
            ticks: {
              color: '#64748B',
              font: { size: 9.5 },
              maxTicksLimit: 5,
              callback: (val) => esUsd ? fmtUSDk(val) : fmtInt(val),
            },
          },
          y: {
            border: { display: false },
            grid: { display: false },
            ticks: {
              color: '#1E293B',
              font: { size: 10.5, weight: '600' },
            },
          },
        },
      },
    });
  });
}

window.cambiarUnidadBalasGeneral = cambiarUnidadBalasGeneral;
window.cambiarOrdenBalasGeneral = cambiarOrdenBalasGeneral;
window.toggleLayoutBalasGeneral = toggleLayoutBalasGeneral;
window.renderEmbudoBalasPorZonaGeneral = renderEmbudoBalasPorZonaGeneral;
