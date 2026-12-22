/**
 * TRACTO PULSO · Sub-modulo de Pulso Diario del Mes (dentro de Evolucion Historica)
 * Formato calendario dia-semana (ej. lun-01, mar-02, mie-03...), graficos interactivos,
 * ADN por dia de la semana, cronologia diaria y matriz Zonas/Asesores x Dia.
 */
let subvistaHistoricoActiva = 'mensual';
let _hdCache = null;
let _hdLastQs = '';
let _hdPeriodoLocal = '';
let _hdZonaLocal = '';
let _hdExcluirHoy = false;
let _hdModoChart = 'diario';
let _hdTablaActiva = 'cronologia';
let _hdOrdenCronAsc = true;

function cambiarSubvistaHistorico(sub) {
  subvistaHistoricoActiva = (sub === 'diario') ? 'diario' : 'mensual';
  const paneM = document.getElementById('hist-pane-mensual');
  const paneD = document.getElementById('hist-pane-diario');
  if (paneM) paneM.classList.toggle('hidden', subvistaHistoricoActiva !== 'mensual');
  if (paneD) paneD.classList.toggle('hidden', subvistaHistoricoActiva !== 'diario');

  const btnM = document.getElementById('sw-hist-mensual');
  const btnD = document.getElementById('sw-hist-diario');
  const clsOn = 'px-3.5 py-1.5 rounded-md text-xs font-bold transition bg-brand-dark text-white shadow-sm inline-flex items-center gap-1.5';
  const clsOff = 'px-3.5 py-1.5 rounded-md text-xs font-bold transition text-slate-600 hover:text-slate-900 inline-flex items-center gap-1.5';
  if (btnM) btnM.className = (subvistaHistoricoActiva === 'mensual') ? clsOn : clsOff;
  if (btnD) btnD.className = (subvistaHistoricoActiva === 'diario') ? clsOn : clsOff;

  const h1 = document.getElementById('page-title');
  if (h1 && typeof vistaActual !== 'undefined' && vistaActual === 'historico') {
    h1.textContent = subvistaHistoricoActiva === 'diario'
      ? 'Evolucion Historica — Pulso Diario del Mes'
      : 'Evolucion Historica Mensual';
  }

  if (subvistaHistoricoActiva === 'diario') {
    cargarPulsoDiarioHistorico(false);
  }
  setTimeout(() => {
    if (typeof charts === 'object' && charts) {
      Object.values(charts).forEach(c => c && typeof c.resize === 'function' && c.resize());
    }
  }, 80);
}

function irAPulsoDiarioHistorico() {
  if (typeof cambiarVista === 'function' && (typeof vistaActual === 'undefined' || vistaActual !== 'historico')) {
    cambiarVista('historico');
  }
  cambiarSubvistaHistorico('diario');
}

function _obtenerPeriodoEfectivoPulsoDiario() {
  if (_hdPeriodoLocal) return _hdPeriodoLocal;
  const glob = String((document.getElementById('f-periodo') || {}).value || '').trim().replace('_', '-');
  if (/^\d{4}-\d{2}$/.test(glob)) return glob;
  return '';
}

function cambiarPeriodoPulsoDiario(val) {
  _hdPeriodoLocal = String(val || '').trim();
  cargarPulsoDiarioHistorico(true);
}

function cambiarZonaPulsoDiario(ubiVal) {
  _hdZonaLocal = String(ubiVal || '').trim().toUpperCase();
  ['TODAS', 'CENTRO', 'NORTE', 'SUR'].forEach(k => {
    const btn = document.getElementById('hd-z-' + k);
    if (!btn) return;
    const act = (k === 'TODAS' && !_hdZonaLocal) || (k === _hdZonaLocal);
    btn.className = act
      ? 'px-2.5 py-1 text-[11px] font-bold rounded-md bg-brand-dark text-white'
      : 'px-2.5 py-1 text-[11px] font-semibold rounded-md text-slate-600 hover:text-slate-900';
  });
  cargarPulsoDiarioHistorico(true);
}

function toggleExcluirHoyPulsoDiario() {
  _hdExcluirHoy = !_hdExcluirHoy;
  _actualizarBotonSinHoyPulso();
  cargarPulsoDiarioHistorico(true);
}

function _actualizarBotonSinHoyPulso() {
  const btn = document.getElementById('hd-btn-sin-hoy');
  const lbl = document.getElementById('hd-lbl-sin-hoy');
  const corteGlobal = (typeof corteHastaFiltro !== 'undefined' && corteHastaFiltro) ? String(corteHastaFiltro) : '';
  const activo = Boolean(_hdExcluirHoy || corteGlobal);
  if (btn) {
    btn.className = activo
      ? 'inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-bold border transition bg-amber-100 text-amber-950 border-amber-400 shadow-xs'
      : 'inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold border transition bg-slate-50 text-slate-700 border-slate-300 hover:bg-amber-50 hover:border-amber-300 hover:text-amber-900';
  }
  if (lbl) {
    lbl.textContent = corteGlobal
      ? `Corte ${corteGlobal.slice(8, 10)} · ON`
      : (_hdExcluirHoy ? 'Corte Ayer (Sin Hoy) · ON' : 'Corte Ayer (Sin Hoy)');
  }
}

function _construirParamsPulsoDiario() {
  const ubiGlobal = String((document.getElementById('f-ubi') || {}).value || '').trim().toUpperCase();
  const ubiEff = _hdZonaLocal || ubiGlobal;
  const corteGlobal = (typeof corteHastaFiltro !== 'undefined' && corteHastaFiltro) ? String(corteHastaFiltro) : '';
  return new URLSearchParams({
    periodo: _obtenerPeriodoEfectivoPulsoDiario(),
    canal: (document.getElementById('hd-f-canal') || {}).value || 'mostrador',
    ubi: ubiEff,
    zona: (document.getElementById('f-zona') || {}).value || '',
    estado_asesor: (document.getElementById('f-estado-ase') || {}).value || '',
    asesor: (document.getElementById('f-asesor') || {}).value || '',
    reglas: (typeof aplicarReglas !== 'undefined' ? (aplicarReglas ? '1' : '0') : '1'),
    excluir_hoy: _hdExcluirHoy ? '1' : '0',
    corte_hasta: _hdExcluirHoy ? '' : corteGlobal,
  });
}

async function cargarPulsoDiarioHistorico(forzar = false) {
  _actualizarBotonSinHoyPulso();
  const qs = _construirParamsPulsoDiario().toString();
  if (!forzar && _hdCache && _hdLastQs === qs) {
    renderPulsoDiarioCompleto();
    return;
  }

  try {
    const res = await fetch('/api/historico/evolucion-diaria?' + qs);
    const data = await res.json();
    if (!res.ok || data.detail || data.error) {
      if (typeof mostrarAlerta === 'function') mostrarAlerta(data.detail || data.error || 'Error cargando Pulso Diario', true);
      return;
    }
    _hdCache = data;
    _hdLastQs = qs;

    const selPer = document.getElementById('hd-f-periodo');
    if (selPer && Array.isArray(data.periodos_opciones)) {
      selPer.innerHTML = data.periodos_opciones.map(o => `<option value="${escHtml(o.value)}">${escHtml(o.label)}</option>`).join('');
      selPer.value = data.periodo;
      _hdPeriodoLocal = data.periodo;
    }

    renderPulsoDiarioCompleto();
  } catch (err) {
    if (typeof mostrarAlerta === 'function') mostrarAlerta('Error al consultar Pulso Diario: ' + err.message, true);
  }
}

function renderPulsoDiarioCompleto() {
  if (!_hdCache) return;
  const d = _hdCache;
  const k = d.kpis || {};

  const elTit = document.getElementById('hd-titulo');
  if (elTit) elTit.textContent = `Pulso Diario — ${d.mes_titulo || d.periodo}`;

  const elBadge = document.getElementById('hd-badge-corte');
  if (elBadge) {
    const esCorteSinHoy = Boolean(d.excluir_hoy || d.corte_hasta_activo);
    elBadge.textContent = `Corte: ${d.dia_corte_label} (${d.fecha_corte})${esCorteSinHoy ? ' · Meta Mes 100%' : ''}`;
    elBadge.className = esCorteSinHoy
      ? 'px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-amber-100 text-amber-950 border border-amber-300'
      : 'px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-sky-100 text-sky-900 border border-sky-200';
  }

  // Diagnostico IA Comercial
  const iaHost = document.getElementById('hd-ia-list');
  if (iaHost) {
    const frases = Array.isArray(d.diagnostico_ia) ? d.diagnostico_ia : [];
    iaHost.innerHTML = frases.length
      ? frases.map(f => `<p class="flex items-start gap-1.5"><span class="text-brand-teal font-bold">&bull;</span><span>${escHtml(f)}</span></p>`).join('')
      : '<p>Sin movimientos registrados para los filtros actuales.</p>';
  }

  renderKpisPulsoDiario(d, k);
  renderGraficoPrincipalPulsoDiario();
  renderGraficoAdnSemanal();
  renderCronologiaDiariaTabla();
  renderMatrizDiariaAsesores();
}

function renderKpisPulsoDiario(d, k) {
  const grid = document.getElementById('hd-kpis-grid');
  if (!grid) return;

  const momPct = k.var_mom_corte_pct;
  const momTxt = (momPct !== null && momPct !== undefined)
    ? `<span class="${momPct >= 0 ? 'text-emerald-700' : 'text-rose-700'} font-bold">${momPct >= 0 ? '+' : ''}${momPct}%</span> vs ${escHtml(k.mes_ant_label || 'mes ant.')}`
    : `${fmtInt(k.comprobantes_acum || 0)} comprobantes`;

  const brechaEsp = Number(k.brecha_esperada_usd || 0);
  const brechaCls = brechaEsp >= 0 ? 'text-emerald-700' : 'text-rose-700';
  const brechaTxt = k.meta_mes_usd > 0
    ? `${k.avance_meta_mes_pct}% de ${fmtUSD0(k.meta_mes_usd)} (<span class="${brechaCls} font-bold">${brechaEsp >= 0 ? '+' : '-'}${fmtUSD0(Math.abs(brechaEsp))}</span>)`
    : momTxt;

  const mejorDia = k.mejor_dia;
  const bajoDia = k.dia_bajo_habil;
  const mejorDow = k.mejor_dow;

  const reqTxt = (k.meta_mes_usd > 0)
    ? (k.falta_meta_mes_usd <= 0
      ? '<span class="text-emerald-700 font-bold">Meta 100% cumplida</span>'
      : (k.dias_habiles_restantes > 0
        ? `Faltan ${fmtUSD0(k.falta_meta_mes_usd)} en ${k.dias_habiles_restantes}d hab.`
        : `Brecha cierre: -${fmtUSD0(k.falta_meta_mes_usd)}`))
    : `Proy.: ${fmtUSD0(k.proyeccion_cierre_usd || 0)}`;

  const reqVal = (k.meta_mes_usd > 0 && k.dias_habiles_restantes > 0 && k.falta_meta_mes_usd > 0)
    ? `${fmtUSD0(k.ritmo_requerido_diario_usd)}/d`
    : (k.meta_mes_usd > 0 && k.falta_meta_mes_usd <= 0 ? 'Superada' : fmtUSD0(k.proyeccion_cierre_usd || 0));

  const card6Title = d.ver_margen ? 'ADN Semanal y Margen' : 'ADN Dia mas Fuerte';
  const card6Main = mejorDow ? `${escHtml(mejorDow.nombre)}` : 'Sin datos';
  const card6Sub = d.ver_margen
    ? `Prom. ${mejorDow ? fmtUSD0(mejorDow.prom_usd) : '$0'} · <span class="text-emerald-700 font-bold">Mg ${Number(k.margen_acum_pct || 0).toFixed(1)}%</span>`
    : (mejorDow ? `Prom. ${fmtUSD0(mejorDow.prom_usd)} (${mejorDow.share_pct}% del mes)` : '-');

  grid.innerHTML = `
    <div class="bg-slate-50 rounded-xl border border-slate-200 p-3">
      <p class="text-[10px] font-bold uppercase text-slate-500">Venta Acumulada (${escHtml(d.dia_corte_label)})</p>
      <p class="text-lg font-extrabold text-slate-900 mt-0.5 tabular-nums">${fmtUSD0(k.venta_acum_usd || 0)}</p>
      <p class="text-[11px] text-slate-600 mt-0.5 tabular-nums">${brechaTxt}</p>
    </div>
    <div class="bg-slate-50 rounded-xl border border-slate-200 p-3">
      <p class="text-[10px] font-bold uppercase text-slate-500">Promedio Diario Habil</p>
      <p class="text-lg font-extrabold text-brand-teal mt-0.5 tabular-nums">${fmtUSD0(k.prom_diario_habil_usd || 0)}<span class="text-xs font-semibold text-slate-400">/dia</span></p>
      <p class="text-[11px] text-slate-600 mt-0.5">${fmtInt(k.dias_sobre_meta || 0)} de ${fmtInt(k.dias_habiles_transcurridos || 0)} dias sobre meta · ${momTxt}</p>
    </div>
    <div class="bg-sky-50/70 rounded-xl border border-sky-200 p-3">
      <p class="text-[10px] font-bold uppercase text-sky-900">Ritmo Requerido Cierre</p>
      <p class="text-lg font-extrabold text-sky-950 mt-0.5 tabular-nums">${reqVal}</p>
      <p class="text-[11px] text-sky-800 mt-0.5 tabular-nums">${reqTxt}</p>
    </div>
    <div class="bg-emerald-50/70 rounded-xl border border-emerald-200 p-3">
      <p class="text-[10px] font-bold uppercase text-emerald-800">Mejor Dia (Pico)</p>
      <p class="text-lg font-extrabold text-emerald-800 mt-0.5 tabular-nums">${mejorDia ? fmtUSD0(mejorDia.venta_usd) : '$0'}</p>
      <p class="text-[11px] text-emerald-900 font-semibold mt-0.5">${mejorDia ? `<span class="font-mono bg-emerald-200/70 px-1.5 py-0.2 rounded">${escHtml(mejorDia.dia_label)}</span> · ${fmtInt(mejorDia.comprobantes)} comp.` : 'Sin ventas'}</p>
    </div>
    <div class="bg-amber-50/60 rounded-xl border border-amber-200 p-3">
      <p class="text-[10px] font-bold uppercase text-amber-900">Dia Habil mas Bajo</p>
      <p class="text-lg font-extrabold text-amber-950 mt-0.5 tabular-nums">${bajoDia ? fmtUSD0(bajoDia.venta_usd) : '$0'}</p>
      <p class="text-[11px] text-amber-900 font-semibold mt-0.5">${bajoDia ? `<span class="font-mono bg-amber-200/70 px-1.5 py-0.2 rounded">${escHtml(bajoDia.dia_label)}</span> (${escHtml(bajoDia.fecha)})` : '-'}</p>
    </div>
    <div class="bg-slate-50 rounded-xl border border-slate-200 p-3">
      <p class="text-[10px] font-bold uppercase text-slate-500">${card6Title}</p>
      <p class="text-lg font-extrabold text-slate-900 mt-0.5 truncate">${card6Main}</p>
      <p class="text-[11px] text-slate-600 mt-0.5 tabular-nums">${card6Sub}</p>
    </div>
  `;
}

function cambiarModoGraficoPulsoDiario(modo) {
  _hdModoChart = ['diario', 'acumulado', 'embudo'].includes(modo) ? modo : 'diario';
  ['diario', 'acumulado', 'embudo'].forEach(m => {
    const b = document.getElementById('hd-cm-' + m);
    if (!b) return;
    b.className = (m === _hdModoChart)
      ? 'px-2.5 py-1 rounded text-[11px] font-bold bg-brand-dark text-white'
      : 'px-2.5 py-1 rounded text-[11px] font-semibold text-slate-600 hover:text-slate-900';
  });
  renderGraficoPrincipalPulsoDiario();
}

function renderGraficoPrincipalPulsoDiario() {
  if (!_hdCache || typeof renderChart !== 'function') return;
  const serieAll = _hdCache.dias_serie || [];
  const serieTrans = serieAll.filter(x => x.transcurrido);
  const k = _hdCache.kpis || {};
  const titEl = document.getElementById('hd-chart-main-title');
  const subEl = document.getElementById('hd-chart-main-sub');

  if (_hdModoChart === 'acumulado') {
    if (titEl) titEl.textContent = `Curva Acumulada del Mes vs. Senda Oficial de Meta (${_hdCache.mes_titulo})`;
    if (subEl) subEl.textContent = 'Compara el avance acumulado real dia a dia contra la senda oficial del 100% de la Meta Mensual y la proyeccion de cierre.';

    const labels = serieAll.map(x => x.dia_label);
    const dataReal = serieAll.map(x => x.transcurrido ? Number(x.acum_venta_usd || 0) : null);
    const dataMeta = serieAll.map(x => Number(x.acum_meta_usd || 0));

    // Linea punteada de proyeccion desde dia_corte hasta fin de mes
    const idxCorte = Math.max(0, (_hdCache.dia_corte || 1) - 1);
    const valCorte = Number(k.venta_acum_usd || 0);
    const valProy = Number(k.proyeccion_cierre_usd || valCorte);
    const pasosRest = Math.max(1, (serieAll.length - 1) - idxCorte);
    const dataProy = serieAll.map((x, idx) => {
      if (idx < idxCorte) return null;
      if (idx === idxCorte) return valCorte;
      const frac = (idx - idxCorte) / pasosRest;
      return Math.round(valCorte + (valProy - valCorte) * frac);
    });

    renderChart('chartHistDiarioMain', {
      type: 'line',
      data: {
        labels,
        datasets: [
          {
            label: 'Venta Acumulada Real USD',
            data: dataReal,
            borderColor: '#059669',
            backgroundColor: 'rgba(5, 150, 105, 0.14)',
            fill: true,
            borderWidth: 2.8,
            pointRadius: 3,
            pointHoverRadius: 5,
            tension: 0.22,
            order: 1,
          },
          {
            label: 'Senda Meta Acumulada USD',
            data: dataMeta,
            borderColor: '#074F69',
            backgroundColor: 'transparent',
            borderDash: [6, 4],
            borderWidth: 2,
            pointRadius: 0,
            pointHoverRadius: 4,
            tension: 0.2,
            order: 2,
          },
          {
            label: 'Proyeccion de Cierre USD',
            data: dataProy,
            borderColor: '#0284C7',
            backgroundColor: 'transparent',
            borderDash: [3, 3],
            borderWidth: 2,
            pointRadius: 0,
            pointHoverRadius: 4,
            tension: 0.15,
            order: 3,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { position: 'top', align: 'end', labels: { usePointStyle: true, boxWidth: 7, font: { size: 11, weight: '600' } } },
          tooltip: {
            callbacks: {
              label: (ctx) => ctx.parsed.y !== null ? ` ${ctx.dataset.label}: ${fmtUSD0(ctx.parsed.y)}` : '',
            },
          },
        },
        scales: {
          x: { ticks: { font: { size: 10, weight: '600' }, maxRotation: 45, minRotation: 0 }, grid: { display: false } },
          y: { beginAtZero: true, ticks: { callback: (v) => fmtUSDk(v), font: { size: 10 } } },
        },
      },
    });
    return;
  }

  if (_hdModoChart === 'embudo') {
    if (titEl) titEl.textContent = `Generacion Diaria: Cotizado USD vs. Facturado Neto USD (${_hdCache.mes_titulo})`;
    if (subEl) subEl.textContent = 'Contrasta el flujo diario de cotizaciones generadas contra la facturacion neta cerrada cada dia.';

    const labels = serieTrans.map(x => x.dia_label);
    renderChart('chartHistDiarioMain', {
      type: 'bar',
      data: {
        labels,
        datasets: [
          {
            label: 'Cotizado Diario USD',
            data: serieTrans.map(x => Number(x.cot_usd || 0)),
            backgroundColor: 'rgba(148, 163, 184, 0.55)',
            borderRadius: 4,
            maxBarThickness: 22,
            order: 2,
          },
          {
            label: 'Facturado Neto USD',
            data: serieTrans.map(x => Number(x.venta_neta_usd || 0)),
            backgroundColor: '#074F69',
            borderRadius: 4,
            maxBarThickness: 22,
            order: 1,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        plugins: {
          legend: { position: 'top', align: 'end', labels: { usePointStyle: true, boxWidth: 7, font: { size: 11, weight: '600' } } },
          tooltip: {
            callbacks: {
              label: (ctx) => ` ${ctx.dataset.label}: ${fmtUSD0(ctx.parsed.y)}`,
            },
          },
        },
        scales: {
          x: { ticks: { font: { size: 10, weight: '600' } }, grid: { display: false } },
          y: { beginAtZero: true, ticks: { callback: (v) => fmtUSDk(v), font: { size: 10 } } },
        },
      },
    });
    return;
  }

  // Modo por defecto: Venta Diaria vs Meta Diaria (lun-01, mar-02, ...)
  if (titEl) titEl.textContent = `Ritmo Diario de Facturacion vs. Meta Diaria (${_hdCache.mes_titulo})`;
  if (subEl) subEl.textContent = 'Formato calendario dia-numero (ej. lun-03). Verde = supero meta diaria · Petroleo = >=85% · Rojo = bajo 85%.';

  const labels = serieTrans.map(x => x.dia_label);
  const barColors = serieTrans.map(x => {
    const vn = Number(x.venta_neta_usd || 0);
    const md = Number(x.meta_dia_usd || 0);
    if (md <= 0) return vn > 0 ? '#0284C7' : '#CBD5E1';
    const pct = (vn / md) * 100;
    if (pct >= 100) return '#059669';
    if (pct >= 85) return '#074F69';
    return '#DC2626';
  });

  const datasets = [
    {
      label: 'Venta Neta Diaria USD',
      data: serieTrans.map(x => Number(x.venta_neta_usd || 0)),
      backgroundColor: barColors,
      borderRadius: 5,
      maxBarThickness: 26,
      order: 2,
    },
    {
      label: 'Meta Diaria USD',
      type: 'line',
      data: serieTrans.map(x => Number(x.meta_dia_usd || 0)),
      borderColor: '#D97706',
      backgroundColor: '#D97706',
      borderDash: [5, 4],
      borderWidth: 2.2,
      pointRadius: 2.5,
      pointHoverRadius: 4.5,
      tension: 0.15,
      order: 1,
    },
  ];

  const hayMesAnt = serieTrans.some(x => Number(x.venta_mes_ant_dia_usd || 0) > 0);
  if (hayMesAnt) {
    datasets.push({
      label: `Mismo Dia (${k.mes_ant_label || 'Mes Ant.'})`,
      type: 'line',
      data: serieTrans.map(x => Number(x.venta_mes_ant_dia_usd || 0)),
      borderColor: '#94A3B8',
      backgroundColor: 'transparent',
      borderWidth: 1.6,
      pointRadius: 0,
      pointHoverRadius: 3.5,
      tension: 0.25,
      order: 3,
    });
  }

  renderChart('chartHistDiarioMain', {
    type: 'bar',
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { position: 'top', align: 'end', labels: { usePointStyle: true, boxWidth: 7, font: { size: 11, weight: '600' } } },
        tooltip: {
          callbacks: {
            title: (items) => {
              const idx = items[0] ? items[0].dataIndex : 0;
              const dObj = serieTrans[idx];
              return dObj ? `${dObj.dia_label.toUpperCase()} · ${dObj.dow_largo} (${dObj.fecha})` : '';
            },
            label: (ctx) => ` ${ctx.dataset.label}: ${fmtUSD0(ctx.parsed.y)}`,
            afterBody: (items) => {
              const idx = items[0] ? items[0].dataIndex : 0;
              const dObj = serieTrans[idx];
              if (!dObj) return [];
              const extra = [` Comprobantes: ${fmtInt(dObj.comprobantes)} · Clientes RUC: ${fmtInt(dObj.clientes_ruc)}`];
              if (dObj.cumpl_dia_pct !== null && dObj.cumpl_dia_pct !== undefined) {
                extra.push(` Cumplimiento del dia: ${dObj.cumpl_dia_pct}%`);
              }
              return extra;
            },
          },
        },
      },
      scales: {
        x: { ticks: { font: { size: 10.5, weight: '700' }, maxRotation: 45, minRotation: 0 }, grid: { display: false } },
        y: { beginAtZero: true, ticks: { callback: (v) => fmtUSDk(v), font: { size: 10 } } },
      },
    },
  });
}

function renderGraficoAdnSemanal() {
  if (!_hdCache || typeof renderChart !== 'function') return;
  const adnRaw = (_hdCache.adn_semana || []).filter(x => x.dow_idx < 6 || x.venta_total_usd > 0);
  const maxProm = Math.max(0, ...adnRaw.map(x => Number(x.prom_venta_usd || 0)));

  renderChart('chartHistDiarioDow', {
    type: 'bar',
    data: {
      labels: adnRaw.map(x => x.corto),
      datasets: [
        {
          label: 'Prom. Venta USD',
          data: adnRaw.map(x => Number(x.prom_venta_usd || 0)),
          backgroundColor: adnRaw.map(x => (Number(x.prom_venta_usd || 0) === maxProm && maxProm > 0) ? '#059669' : '#074F69'),
          borderRadius: 5,
          maxBarThickness: 26,
          order: 2,
        },
        {
          label: 'Prom. Meta USD',
          type: 'line',
          data: adnRaw.map(x => Number(x.prom_meta_usd || 0)),
          borderColor: '#D97706',
          backgroundColor: '#D97706',
          borderDash: [4, 3],
          borderWidth: 2,
          pointRadius: 2.5,
          tension: 0.15,
          order: 1,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { position: 'top', align: 'end', labels: { usePointStyle: true, boxWidth: 6, font: { size: 10, weight: '600' } } },
        tooltip: {
          callbacks: {
            label: (ctx) => ` ${ctx.dataset.label}: ${fmtUSD0(ctx.parsed.y)}`,
          },
        },
      },
      scales: {
        x: { ticks: { font: { size: 10.5, weight: '700' } }, grid: { display: false } },
        y: { beginAtZero: true, ticks: { callback: (v) => fmtUSDk(v), font: { size: 10 } } },
      },
    },
  });

  const pillsEl = document.getElementById('hd-dow-pills');
  if (pillsEl) {
    const lunViePct = (_hdCache.adn_semana || []).filter(x => x.dow_idx < 5).reduce((s, x) => s + Number(x.share_mes_pct || 0), 0);
    const finSemPct = (_hdCache.adn_semana || []).filter(x => x.dow_idx >= 5).reduce((s, x) => s + Number(x.share_mes_pct || 0), 0);
    const lid = (_hdCache.kpis && _hdCache.kpis.mejor_dow) ? _hdCache.kpis.mejor_dow : null;
    pillsEl.innerHTML = `
      <div class="bg-slate-50 rounded-lg p-2 border border-slate-200/80 text-center">
        <p class="text-[9px] font-bold uppercase text-slate-400">Dia Lider</p>
        <p class="font-bold text-emerald-700 truncate">${lid ? escHtml(lid.nombre) : '-'}</p>
      </div>
      <div class="bg-slate-50 rounded-lg p-2 border border-slate-200/80 text-center">
        <p class="text-[9px] font-bold uppercase text-slate-400">Peso Lun-Vie</p>
        <p class="font-bold text-slate-800 tabular-nums">${lunViePct.toFixed(1)}%</p>
      </div>
      <div class="bg-slate-50 rounded-lg p-2 border border-slate-200/80 text-center">
        <p class="text-[9px] font-bold uppercase text-slate-400">Peso Sab-Dom</p>
        <p class="font-bold text-brand-teal tabular-nums">${finSemPct.toFixed(1)}%</p>
      </div>
    `;
  }
}

function cambiarTablaPulsoDiario(tab) {
  _hdTablaActiva = (tab === 'matriz') ? 'matriz' : 'cronologia';
  const pC = document.getElementById('hd-pane-tabla-cronologia');
  const pM = document.getElementById('hd-pane-tabla-matriz');
  if (pC) pC.classList.toggle('hidden', _hdTablaActiva !== 'cronologia');
  if (pM) pM.classList.toggle('hidden', _hdTablaActiva !== 'matriz');

  const bC = document.getElementById('hd-tb-cronologia');
  const bM = document.getElementById('hd-tb-matriz');
  const clsOn = 'px-3 py-1.5 rounded-md text-xs font-bold bg-brand-dark text-white';
  const clsOff = 'px-3 py-1.5 rounded-md text-xs font-semibold text-slate-600 hover:text-slate-900';
  if (bC) bC.className = (_hdTablaActiva === 'cronologia') ? clsOn : clsOff;
  if (bM) bM.className = (_hdTablaActiva === 'matriz') ? clsOn : clsOff;

  const wOrd = document.getElementById('hd-wrap-orden-cron');
  const wBusc = document.getElementById('hd-wrap-busc-mat');
  if (wOrd) wOrd.classList.toggle('hidden', _hdTablaActiva !== 'cronologia');
  if (wBusc) wBusc.classList.toggle('hidden', _hdTablaActiva !== 'matriz');
}

function toggleOrdenCronologiaDiaria() {
  _hdOrdenCronAsc = !_hdOrdenCronAsc;
  const btn = document.getElementById('hd-btn-ord-cron');
  if (btn) {
    btn.innerHTML = _hdOrdenCronAsc
      ? 'Orden: Del 01 al cierre &darr;'
      : 'Orden: Mas reciente arriba &uarr;';
  }
  renderCronologiaDiariaTabla();
}

function renderCronologiaDiariaTabla() {
  if (!_hdCache) return;
  const thead = document.getElementById('hd-thead-cronologia');
  const tbody = document.getElementById('hd-tbody-cronologia');
  const tfoot = document.getElementById('hd-tfoot-cronologia');
  if (!thead || !tbody || !tfoot) return;

  const verMg = Boolean(_hdCache.ver_margen);
  const k = _hdCache.kpis || {};
  const diasBase = (_hdCache.dias_serie || []).filter(x => x.transcurrido);
  const dias = _hdOrdenCronAsc ? diasBase.slice() : diasBase.slice().reverse();
  const maxVentaDia = Math.max(1, ...diasBase.map(x => Number(x.venta_neta_usd || 0)));

  thead.innerHTML = `
    <tr>
      <th class="px-2.5 py-2 whitespace-nowrap">Dia</th>
      <th class="px-2.5 py-2 text-right whitespace-nowrap">Cotiz.</th>
      <th class="px-2.5 py-2 text-right whitespace-nowrap">Monto Cotizado</th>
      <th class="px-2.5 py-2 text-right whitespace-nowrap">Pedidos</th>
      <th class="px-2.5 py-2 text-right whitespace-nowrap">Comprob.</th>
      <th class="px-2.5 py-2 text-right whitespace-nowrap">Clientes RUC</th>
      <th class="px-2.5 py-2 text-right whitespace-nowrap">NC USD</th>
      <th class="px-2.5 py-2 text-right whitespace-nowrap bg-slate-900">Venta Neta USD</th>
      <th class="px-2.5 py-2 text-right whitespace-nowrap">Meta Dia</th>
      <th class="px-2.5 py-2 text-center whitespace-nowrap">% Cumpl. Dia</th>
      <th class="px-2.5 py-2 text-right whitespace-nowrap">Acumulado Mes</th>
      <th class="px-2.5 py-2 text-right whitespace-nowrap">% Avance Mes</th>
      <th class="px-2.5 py-2 text-right whitespace-nowrap">vs ${escHtml(k.mes_ant_label || 'Mes Ant.')}</th>
      ${verMg ? '<th class="px-2.5 py-2 text-right whitespace-nowrap">Mg %</th>' : ''}
    </tr>
  `;

  if (!dias.length) {
    tbody.innerHTML = `<tr><td colspan="${verMg ? 14 : 13}" class="p-5 text-center text-slate-400">Sin dias registrados en este periodo.</td></tr>`;
    tfoot.innerHTML = '';
    return;
  }

  let totNc = 0;
  tbody.innerHTML = dias.map(r => {
    const vn = Number(r.venta_neta_usd || 0);
    const md = Number(r.meta_dia_usd || 0);
    const nc = Number(r.nc_usd || 0);
    totNc += nc;
    const barW = vn > 0 ? Math.max(4, Math.min(100, Math.round((vn / maxVentaDia) * 100))) : 0;

    let tagExtra = '';
    if (r.es_hoy) tagExtra = '<span class="ml-1.5 px-1.5 py-0.2 rounded bg-sky-100 text-sky-800 text-[9px] font-extrabold">HOY</span>';
    else if (r.es_domingo) tagExtra = '<span class="ml-1.5 px-1.5 py-0.2 rounded bg-slate-200 text-slate-600 text-[9px] font-bold">DOM</span>';
    else if (r.es_sabado) tagExtra = '<span class="ml-1.5 px-1.5 py-0.2 rounded bg-amber-100 text-amber-800 text-[9px] font-bold">SAB</span>';

    let cumplBadge = '<span class="text-slate-400">-</span>';
    if (r.cumpl_dia_pct !== null && r.cumpl_dia_pct !== undefined) {
      const cp = Number(r.cumpl_dia_pct);
      const clsC = cp >= 100
        ? 'bg-emerald-100 text-emerald-800 border-emerald-200'
        : (cp >= 85 ? 'bg-sky-100 text-sky-900 border-sky-200' : 'bg-rose-100 text-rose-800 border-rose-200');
      cumplBadge = `<span class="px-2 py-0.5 rounded-full border text-[10.5px] font-bold tabular-nums ${clsC}">${cp.toFixed(1)}%</span>`;
    }

    const vAnt = r.var_vs_mes_ant_pct;
    const varAntHtml = (vAnt !== null && vAnt !== undefined)
      ? `<span class="font-semibold ${vAnt >= 0 ? 'text-emerald-700' : 'text-rose-700'}">${vAnt >= 0 ? '+' : ''}${vAnt}%</span>`
      : '<span class="text-slate-400">-</span>';

    const rowBg = r.es_domingo ? 'bg-slate-50/80 text-slate-500' : (r.es_hoy ? 'bg-sky-50/40' : 'hover:bg-slate-50');
    const mgCell = verMg
      ? `<td class="px-2.5 py-2 text-right font-semibold tabular-nums ${r.margen_pct !== null && Number(r.margen_pct) >= 40 ? 'text-emerald-700' : 'text-amber-700'}">${r.margen_pct !== null && r.margen_pct !== undefined ? Number(r.margen_pct).toFixed(1) + '%' : '-'}</td>`
      : '';

    return `
      <tr class="${rowBg} transition-colors" title="${escHtml(r.dow_largo)} ${escHtml(r.fecha)}">
        <td class="px-2.5 py-2 whitespace-nowrap">
          <span class="font-mono font-bold text-slate-900">${escHtml(r.dia_label)}</span>${tagExtra}
        </td>
        <td class="px-2.5 py-2 text-right tabular-nums">${r.cot_docs > 0 ? fmtInt(r.cot_docs) : '-'}</td>
        <td class="px-2.5 py-2 text-right tabular-nums text-slate-600">${r.cot_usd > 0 ? fmtUSD0(r.cot_usd) : '-'}</td>
        <td class="px-2.5 py-2 text-right tabular-nums">${r.ped_docs > 0 ? fmtInt(r.ped_docs) : '-'}</td>
        <td class="px-2.5 py-2 text-right tabular-nums font-semibold">${r.comprobantes > 0 ? fmtInt(r.comprobantes) : '-'}</td>
        <td class="px-2.5 py-2 text-right tabular-nums">${r.clientes_ruc > 0 ? fmtInt(r.clientes_ruc) : '-'}</td>
        <td class="px-2.5 py-2 text-right tabular-nums ${nc !== 0 ? 'text-rose-700 font-semibold' : 'text-slate-300'}">${nc !== 0 ? fmtUSD0(nc) : '-'}</td>
        <td class="px-2.5 py-2 text-right whitespace-nowrap">
          <div class="font-extrabold ${vn > 0 ? 'text-emerald-700' : 'text-slate-400'} tabular-nums">${vn !== 0 ? fmtUSD0(vn) : '$0'}</div>
          ${barW > 0 ? `<div class="w-full h-1 bg-slate-100 rounded-full overflow-hidden mt-0.5"><div class="h-full bg-emerald-500 rounded-full" style="width:${barW}%"></div></div>` : ''}
        </td>
        <td class="px-2.5 py-2 text-right tabular-nums text-slate-600">${md > 0 ? fmtUSD0(md) : '-'}</td>
        <td class="px-2.5 py-2 text-center whitespace-nowrap">${cumplBadge}</td>
        <td class="px-2.5 py-2 text-right font-bold text-slate-800 tabular-nums whitespace-nowrap">${fmtUSD0(r.acum_venta_usd || 0)}</td>
        <td class="px-2.5 py-2 text-right font-semibold text-brand-teal tabular-nums">${r.avance_mes_pct !== null && r.avance_mes_pct !== undefined ? r.avance_mes_pct + '%' : '-'}</td>
        <td class="px-2.5 py-2 text-right tabular-nums whitespace-nowrap">${varAntHtml}</td>
        ${mgCell}
      </tr>
    `;
  }).join('');

  const momTot = k.var_mom_corte_pct;
  tfoot.innerHTML = `
    <tr class="bg-slate-900 text-white font-bold">
      <td class="px-2.5 py-2.5 whitespace-nowrap">TOTAL (${escHtml(_hdCache.dia_corte_label)})</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums">${fmtInt(k.cot_acum_docs || 0)}</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums">${fmtUSD0(k.cot_acum_usd || 0)}</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums">${fmtInt(k.ped_acum_docs || 0)}</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums">${fmtInt(k.comprobantes_acum || 0)}</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums">${fmtInt(k.clientes_unicos_mes || 0)}</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums text-rose-300">${totNc !== 0 ? fmtUSD0(totNc) : '-'}</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums text-emerald-300">${fmtUSD0(k.venta_acum_usd || 0)}</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums">${fmtUSD0(k.meta_esperada_corte_usd || 0)}</td>
      <td class="px-2.5 py-2.5 text-center tabular-nums">${k.meta_esperada_corte_usd > 0 ? k.cumpl_esperado_pct + '%' : '-'}</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums">${fmtUSD0(k.venta_acum_usd || 0)}</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums text-sky-300">${k.meta_mes_usd > 0 ? k.avance_meta_mes_pct + '%' : '-'}</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums ${momTot !== null && momTot >= 0 ? 'text-emerald-300' : 'text-rose-300'}">${momTot !== null && momTot !== undefined ? (momTot >= 0 ? '+' : '') + momTot + '%' : '-'}</td>
      ${verMg ? `<td class="px-2.5 py-2.5 text-right tabular-nums text-emerald-300">${Number(k.margen_acum_pct || 0).toFixed(1)}%</td>` : ''}
    </tr>
  `;
}

function renderMatrizDiariaAsesores() {
  if (!_hdCache) return;
  const thead = document.getElementById('hd-thead-matriz');
  const tbody = document.getElementById('hd-tbody-matriz');
  const tfoot = document.getElementById('hd-tfoot-matriz');
  if (!thead || !tbody || !tfoot) return;

  const mat = _hdCache.matriz_diaria || {};
  const cols = mat.columnas_dias || [];
  const zonas = mat.zonas || [];
  const tg = mat.total_general || {};
  const q = String((document.getElementById('hd-busc-asesor-mat') || {}).value || '').trim().toLowerCase();

  thead.innerHTML = `
    <tr>
      <th class="px-2.5 py-2 sticky left-0 bg-brand-dark z-30 whitespace-nowrap">Zona / Asesor</th>
      <th class="px-2 py-2 whitespace-nowrap">Sede</th>
      ${cols.map(c => `<th class="px-2 py-2 text-right font-mono whitespace-nowrap ${c.es_domingo ? 'bg-slate-800 text-slate-400' : (c.es_hoy ? 'bg-sky-900 text-sky-200' : '')}">${escHtml(c.dia_label)}</th>`).join('')}
      <th class="px-2.5 py-2 text-right whitespace-nowrap bg-slate-900">Total Acum.</th>
      <th class="px-2 py-2 text-right whitespace-nowrap">Prom. Dia</th>
      <th class="px-2 py-2 text-right whitespace-nowrap">Meta Mes</th>
      <th class="px-2 py-2 text-right whitespace-nowrap">% Avance</th>
    </tr>
  `;

  if (!cols.length || !zonas.length) {
    tbody.innerHTML = `<tr><td colspan="${cols.length + 6}" class="p-5 text-center text-slate-400">Sin datos de matriz diaria para los filtros seleccionados.</td></tr>`;
    tfoot.innerHTML = '';
    return;
  }

  let rowsHtml = '';
  zonas.forEach(z => {
    const asesFiltrados = (z.asesores || []).filter(a => {
      if (!q) return true;
      return `${a.cod_asesor} ${a.asesor} ${a.sede} ${z.label}`.toLowerCase().includes(q);
    });
    if (!asesFiltrados.length) return;

    const avZ = z.avance_pct !== null && z.avance_pct !== undefined ? `${z.avance_pct}%` : '-';
    rowsHtml += `
      <tr class="bg-slate-100/90 font-extrabold text-slate-900 border-t border-slate-300">
        <td class="px-2.5 py-2 sticky left-0 bg-slate-100 z-10 whitespace-nowrap">${escHtml(z.label)} <span class="text-[10px] font-semibold text-slate-500">(${asesFiltrados.length})</span></td>
        <td class="px-2 py-2 text-slate-400">-</td>
        ${(z.dias_usd || []).map((v, i) => `<td class="px-2 py-2 text-right tabular-nums whitespace-nowrap ${cols[i] && cols[i].es_domingo ? 'text-slate-400' : 'text-slate-800'}">${v !== 0 ? fmtUSD0(v) : '-'}</td>`).join('')}
        <td class="px-2.5 py-2 text-right tabular-nums text-brand-dark bg-sky-50/80 whitespace-nowrap">${fmtUSD0(z.total_usd)}</td>
        <td class="px-2 py-2 text-right tabular-nums whitespace-nowrap">${fmtUSD0(z.prom_habil_usd)}</td>
        <td class="px-2 py-2 text-right tabular-nums whitespace-nowrap">${z.meta_mes_usd > 0 ? fmtUSD0(z.meta_mes_usd) : '-'}</td>
        <td class="px-2 py-2 text-right tabular-nums whitespace-nowrap text-brand-teal">${avZ}</td>
      </tr>
    `;

    asesFiltrados.forEach(a => {
      const maxA = Math.max(1, ...(a.dias_usd || []).map(v => Number(v || 0)));
      const avA = a.avance_pct !== null && a.avance_pct !== undefined ? `${a.avance_pct}%` : '-';
      const avCls = (a.avance_pct || 0) >= 100 ? 'text-emerald-700 font-bold' : ((a.avance_pct || 0) >= 50 ? 'text-brand-teal font-bold' : 'text-rose-700 font-bold');
      const clickAttr = (a.cod_asesor && a.cod_asesor !== '001' && a.cod_asesor !== '030')
        ? `onclick="window.abrirDrawerAsesor && window.abrirDrawerAsesor('${escHtml(a.cod_asesor)}', '${escHtml(a.asesor)}')" class="hover:bg-sky-50/60 cursor-pointer transition-colors"`
        : 'class="hover:bg-slate-50"';

      const celdasDias = (a.dias_usd || []).map((val, idx) => {
        const cMeta = cols[idx] || {};
        const vNum = Number(val || 0);
        if (vNum > 0) {
          const intenso = vNum >= maxA * 0.75 && vNum >= 1500;
          const bg = intenso ? 'bg-emerald-50 text-emerald-800 font-bold' : 'text-slate-800 font-medium';
          return `<td class="px-2 py-1.5 text-right tabular-nums whitespace-nowrap ${bg}">${fmtUSD0(vNum)}</td>`;
        }
        if (vNum < 0) {
          return `<td class="px-2 py-1.5 text-right tabular-nums whitespace-nowrap text-rose-700 font-semibold">${fmtUSD0(vNum)}</td>`;
        }
        if (cMeta.es_domingo) {
          return '<td class="px-2 py-1.5 text-right text-slate-300 bg-slate-50/70">-</td>';
        }
        return '<td class="px-2 py-1.5 text-right text-slate-300">&middot;</td>';
      }).join('');

      rowsHtml += `
        <tr ${clickAttr}>
          <td class="px-2.5 py-1.5 sticky left-0 bg-white z-10 whitespace-nowrap">
            <span class="font-mono text-[10px] text-slate-400 mr-1">${escHtml(a.cod_asesor)}</span>
            <span class="font-semibold text-slate-800">${escHtml(a.asesor)}</span>
          </td>
          <td class="px-2 py-1.5 text-slate-500 whitespace-nowrap">${escHtml(a.sede)}</td>
          ${celdasDias}
          <td class="px-2.5 py-1.5 text-right font-extrabold text-emerald-700 bg-slate-50/70 tabular-nums whitespace-nowrap">${fmtUSD0(a.total_usd)}</td>
          <td class="px-2 py-1.5 text-right text-slate-600 tabular-nums whitespace-nowrap">${fmtUSD0(a.prom_habil_usd)}</td>
          <td class="px-2 py-1.5 text-right text-slate-600 tabular-nums whitespace-nowrap">${a.meta_mes_usd > 0 ? fmtUSD0(a.meta_mes_usd) : '-'}</td>
          <td class="px-2 py-1.5 text-right tabular-nums whitespace-nowrap ${a.meta_mes_usd > 0 ? avCls : 'text-slate-400'}">${avA}</td>
        </tr>
      `;
    });
  });

  tbody.innerHTML = rowsHtml || `<tr><td colspan="${cols.length + 6}" class="p-4 text-center text-slate-400">Sin asesores que coincidan con la busqueda.</td></tr>`;

  tfoot.innerHTML = `
    <tr class="bg-slate-900 text-white font-bold">
      <td class="px-2.5 py-2.5 sticky left-0 bg-slate-900 z-10 whitespace-nowrap">TOTAL GENERAL</td>
      <td class="px-2 py-2.5 text-slate-400">-</td>
      ${(tg.dias_usd || []).map(v => `<td class="px-2 py-2.5 text-right tabular-nums whitespace-nowrap">${v !== 0 ? fmtUSD0(v) : '-'}</td>`).join('')}
      <td class="px-2.5 py-2.5 text-right tabular-nums text-emerald-300 whitespace-nowrap">${fmtUSD0(tg.total_usd || 0)}</td>
      <td class="px-2 py-2.5 text-right tabular-nums whitespace-nowrap">${fmtUSD0(tg.prom_habil_usd || 0)}</td>
      <td class="px-2 py-2.5 text-right tabular-nums whitespace-nowrap">${tg.meta_mes_usd > 0 ? fmtUSD0(tg.meta_mes_usd) : '-'}</td>
      <td class="px-2 py-2.5 text-right tabular-nums text-sky-300 whitespace-nowrap">${tg.avance_pct !== null && tg.avance_pct !== undefined ? tg.avance_pct + '%' : '-'}</td>
    </tr>
  `;
}

async function exportarPulsoDiarioExcel() {
  const qs = _construirParamsPulsoDiario().toString();
  if (typeof mostrarToast === 'function') mostrarToast('Generando Excel corporativo de Pulso Diario...', 'info');
  try {
    const token = localStorage.getItem('tc_auth_token') || '';
    const headers = token ? { 'Authorization': 'Bearer ' + token } : {};
    const res = await fetch('/api/historico/evolucion-diaria/exportar-xlsx?' + qs, {
      method: 'GET',
      headers,
      credentials: 'same-origin',
    });
    if (!res.ok) {
      const txt = await res.text();
      throw new Error(txt || ('HTTP ' + res.status));
    }
    const disp = res.headers.get('Content-Disposition') || '';
    const mFn = disp.match(/filename\*?=(?:UTF-8''|"?)([^";]+)/i);
    const fname = (mFn && mFn[1]) ? decodeURIComponent(mFn[1].replace(/"/g, '').trim()) : `Pulso_Diario_${_obtenerPeriodoEfectivoPulsoDiario() || 'mes'}.xlsx`;
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = fname;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    if (typeof mostrarToast === 'function') mostrarToast('Excel de Pulso Diario descargado correctamente.', 'ok');
  } catch (err) {
    if (typeof mostrarToast === 'function') mostrarToast('Error al exportar Pulso Diario: ' + err.message, 'err');
    else alert('Error al exportar Pulso Diario: ' + err.message);
  }
}

window.cambiarSubvistaHistorico = cambiarSubvistaHistorico;
window.irAPulsoDiarioHistorico = irAPulsoDiarioHistorico;
window.cargarPulsoDiarioHistorico = cargarPulsoDiarioHistorico;
window.exportarPulsoDiarioExcel = exportarPulsoDiarioExcel;

// Sincronizar automaticamente cuando se recarga Evolucion Historica o cambia el periodo superior
(function _hookHistoricoDiario() {
  if (typeof window.cargarHistorico === 'function' && !window.cargarHistorico.__hdWrapped) {
    const orig = window.cargarHistorico;
    const wrapped = async function (forzar = false) {
      const pGlob = String((document.getElementById('f-periodo') || {}).value || '').trim().replace('_', '-');
      if (/^\d{4}-\d{2}$/.test(pGlob)) _hdPeriodoLocal = pGlob;
      const out = await orig.apply(this, arguments);
      if (subvistaHistoricoActiva === 'diario') {
        await cargarPulsoDiarioHistorico(forzar);
      }
      return out;
    };
    wrapped.__hdWrapped = true;
    window.cargarHistorico = wrapped;
  }
})();
