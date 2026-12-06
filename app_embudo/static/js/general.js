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
  const on = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-brand-dark text-white';
  const off = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
  document.getElementById('btn-dim-asesor').className = dim === 'asesor' ? on : off;
  document.getElementById('btn-dim-usuario').className = dim === 'usuario' ? on : off;
  renderTablaResumenPersona();
}

function cambiarTab(tab) {
  tabActiva = tab;
  const on = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-brand-dark text-white';
  const off = 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
  document.getElementById('tab-ped').className = tab === 'pedidos' ? on : off;
  document.getElementById('tab-cot').className = tab === 'cotizaciones' ? on : off;
  const btnFac = document.getElementById('tab-fac');
  if (!btnFac.classList.contains('hidden')) btnFac.className = tab === 'facturas' ? on : off;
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

  document.getElementById('kpi-nc-usd').textContent = fmtUSD0(ncMostrar);
  document.getElementById('kpi-nc-docs').textContent = `${fmtInt(k.nc_docs_mes)} NC emitidas`;

  document.getElementById('vc-kpi-total').textContent = fmtInt(k.cot_unicas);
  document.getElementById('vc-kpi-monto').textContent = fmtUSD0(k.monto_cotizado_usd);
  document.getElementById('vc-kpi-ticket').textContent = fmtUSD(k.ticket_prom_cot_usd);
  document.getElementById('vc-kpi-cerradas').textContent = `${fmtInt(k.cot_con_pedido)} / ${fmtInt(k.cot_facturadas)}`;
  document.getElementById('vc-kpi-conv').textContent = `${k.conv_cot_usd_pct}%`;

  document.getElementById('cnt-tab-ped').textContent = fmtInt(lastData.total_docs_ped ?? lastData.docs_ped.length);
  document.getElementById('cnt-tab-cot').textContent = fmtInt(lastData.total_docs_cot ?? lastData.docs_cot.length);
  const btnFac = document.getElementById('tab-fac');
  if (lastData.tiene_facturas_tbl) {
    btnFac.classList.remove('hidden');
    document.getElementById('cnt-tab-fac').textContent = fmtInt(lastData.total_docs_fac ?? lastData.docs_fac.length);
  } else {
    btnFac.classList.add('hidden');
    if (tabActiva === 'facturas') tabActiva = 'pedidos';
  }

  renderEmbudoDiario();
  renderTablaResumenPersona();
  poblarEstatusDocs();
  renderTablaDocs();
  renderListaCotizacionesDoc();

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
  const thead = document.getElementById('thead-resumen-persona'), tbody = document.getElementById('tbl-resumen-persona');
  const asesorSel = document.getElementById('f-asesor').value, usuarioSel = document.getElementById('f-usuario').value;

  if (dimResumen === 'asesor') {
    const rawRows = Array.isArray(lastData.resumen_asesores) ? lastData.resumen_asesores : [];
    const rows = rawRows.filter(r => String(r.Estado_Asesor || '').trim().toUpperCase() !== 'INACTIVO');
    const usaOficial = rows.some(r => Math.abs(Number(r.Oficial_Venta_Neta_USD || 0)) > 0.01);

    thead.innerHTML = `
      <tr class="text-[11px] uppercase tracking-wide">
        <th class="px-2.5 py-2.5">Cod</th>
        <th class="px-2.5 py-2.5">Asesor Comercial</th>
        <th class="px-2.5 py-2.5">Sede</th>
        <th class="px-2.5 py-2.5 text-right">Cotiz.</th>
        <th class="px-2.5 py-2.5 text-right">Monto Cotiz.</th>
        <th class="px-2.5 py-2.5 text-right">Conv.</th>
        <th class="px-2.5 py-2.5 text-right">Pedidos</th>
        <th class="px-2.5 py-2.5 text-right">Pend.</th>
        <th class="px-2.5 py-2.5 text-right">Facturas</th>
        <th class="px-2.5 py-2.5 text-right">Notas Credito</th>
        <th class="px-2.5 py-2.5 text-right">Facturado Neto</th>
        <th class="px-2.5 py-2.5 text-right">Meta</th>
        <th class="px-2.5 py-2.5 text-right min-w-[115px]">% Avance</th>
      </tr>`;

    if (!rows.length) {
      tbody.innerHTML = '<tr><td colspan="13" class="p-4 text-center text-slate-500">Sin datos.</td></tr>';
      return;
    }

    const getNeto = r => usaOficial ? Number(r.Oficial_Venta_Neta_USD || 0) : Number(r.Neto_Post_NC_USD || 0);
    const getNcUsd = r => {
      const v = usaOficial ? Number(r.Oficial_NC_USD || 0) : Number(r.Monto_NC_USD || 0);
      return v > 0 ? -v : v;
    };
    const esOficina = r => String(r.Asesor || '').trim().toUpperCase().startsWith('OFICINA');

    const badgeAvance = (pct, metaVal) => {
      if (metaVal <= 0) return '<span class="text-slate-400 font-normal">-</span>';
      const w = Math.max(0, Math.min(100, pct));
      let pillCls = 'bg-rose-50 text-rose-700 border-rose-200';
      let barCls = 'bg-rose-400';
      if (pct >= 100) {
        pillCls = 'bg-emerald-50 text-emerald-700 border-emerald-200';
        barCls = 'bg-emerald-500';
      } else if (pct >= 80) {
        pillCls = 'bg-amber-50 text-amber-700 border-amber-200';
        barCls = 'bg-amber-400';
      }
      return `
        <div class="flex items-center justify-end gap-2">
          <div class="w-12 h-1.5 bg-slate-200 rounded-full overflow-hidden hidden sm:block">
            <div class="h-full ${barCls} rounded-full" style="width:${w.toFixed(0)}%"></div>
          </div>
          <span class="inline-block min-w-[52px] text-center px-1.5 py-0.5 rounded border text-[11px] font-bold tabular-nums ${pillCls}">${pct.toFixed(1)}%</span>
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

      chunks.push(`
        <tr class="bg-slate-100/90 border-y border-slate-200">
          <td colspan="13" class="px-2.5 py-1.5 text-[11px] font-bold uppercase tracking-wider text-brand-dark">
            ZONA ${escHtml(ubi)} <span class="font-normal text-slate-500">(${lista.length} asesores)</span>
          </td>
        </tr>`);

      let sCot = 0, sMontoCot = 0, sMontoCotFac = 0, sPed = 0, sPend = 0, sFac = 0, sNcDocs = 0, sNcUsd = 0, sNeto = 0, sMeta = 0;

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
          ? `<span title="Cotizaciones cerradas por otro asesor: ${cedPeds} (${fmtUSD0(cedUsd)}) hacia ${escHtml(cedDet)}" class="block text-[9.5px] font-semibold text-indigo-700">(${fmtInt(cedPeds)} ced.)</span>`
          : '';
        const pedReasigTag = recPeds > 0
          ? `<span title="Pedidos recibidos por reasignacion: ${recPeds} (${fmtUSD0(recUsd)}) de ${escHtml(recDet)}" class="block text-[9.5px] font-semibold text-amber-700">(${fmtInt(recPeds)} reasig.)</span>`
          : '';

        const ncCell = (ncCnt > 0 || Math.abs(ncUsd) >= 1)
          ? `<div class="leading-tight"><span class="text-rose-700 font-semibold">${fmtUSD0(ncUsd)}</span><span class="block text-[10px] text-slate-400">${fmtInt(ncCnt)} doc.</span></div>`
          : `<span class="text-slate-300">-</span>`;

        chunks.push(`
          <tr data-val="${escHtml(r.Asesor)}" onclick="seleccionarAsesor(this.dataset.val)" class="cursor-pointer hover:bg-sky-50/80 transition-colors ${asesorSel === r.Asesor ? 'bg-sky-100 font-semibold' : ''}">
            <td class="px-2.5 py-2 font-mono text-[11px] text-slate-400 tabular-nums">${escHtml(r.Cod_Asesor_Norm || '')}</td>
            <td class="px-2.5 py-2 font-semibold text-brand-dark whitespace-nowrap">${escHtml(r.Asesor)}</td>
            <td class="px-2.5 py-2 whitespace-nowrap"><span class="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 text-[10px] font-medium">${escHtml(r.Zona || '')}</span></td>
            <td class="px-2.5 py-2 text-right tabular-nums text-slate-700 leading-tight">${fmtInt(cotCnt)}${cotReasigTag}</td>
            <td class="px-2.5 py-2 text-right tabular-nums text-slate-700 whitespace-nowrap">${fmtUSD0(mCot)}</td>
            <td class="px-2.5 py-2 text-right tabular-nums font-medium text-slate-600">${r.Conv_Cot_USD_Pct}%</td>
            <td class="px-2.5 py-2 text-right tabular-nums font-semibold text-slate-800 leading-tight">${fmtInt(pedCnt)}${pedReasigTag}</td>
            <td class="px-2.5 py-2 text-right tabular-nums ${pendCnt > 0 ? 'text-amber-700 font-semibold' : 'text-slate-300'}">${pendCnt > 0 ? fmtInt(pendCnt) : '-'}</td>
            <td class="px-2.5 py-2 text-right tabular-nums font-semibold text-slate-800">${fmtInt(facCnt)}</td>
            <td class="px-2.5 py-2 text-right tabular-nums whitespace-nowrap">${ncCell}</td>
            <td class="px-2.5 py-2 text-right tabular-nums text-emerald-700 font-bold whitespace-nowrap">${fmtUSD0(netoVal)}</td>
            <td class="px-2.5 py-2 text-right tabular-nums text-slate-500 whitespace-nowrap">${metaVal > 0 ? fmtUSD0(metaVal) : '-'}</td>
            <td class="px-2.5 py-2 text-right whitespace-nowrap">${badgeAvance(avancePct, metaVal)}</td>
          </tr>`);
      });

      gCot += sCot; gMontoCot += sMontoCot; gMontoCotFac += sMontoCotFac;
      gPed += sPed; gPend += sPend; gFac += sFac;
      gNcDocs += sNcDocs; gNcUsd += sNcUsd; gNeto += sNeto; gMeta += sMeta;

      const sConv = sMontoCot > 0 ? (sMontoCotFac / sMontoCot * 100) : 0;
      const sAvance = sMeta > 0 ? (sNeto / sMeta * 100) : 0;

      if (clavesUbi.length > 1) {
        chunks.push(`
          <tr class="bg-slate-50 border-t border-slate-200 font-bold text-slate-800 text-[11px]">
            <td class="px-2.5 py-2" colspan="3">SUBTOTAL ZONA ${escHtml(ubi)}</td>
            <td class="px-2.5 py-2 text-right tabular-nums">${fmtInt(sCot)}</td>
            <td class="px-2.5 py-2 text-right tabular-nums whitespace-nowrap">${fmtUSD0(sMontoCot)}</td>
            <td class="px-2.5 py-2 text-right tabular-nums">${sConv.toFixed(1)}%</td>
            <td class="px-2.5 py-2 text-right tabular-nums">${fmtInt(sPed)}</td>
            <td class="px-2.5 py-2 text-right tabular-nums text-amber-700">${fmtInt(sPend)}</td>
            <td class="px-2.5 py-2 text-right tabular-nums">${fmtInt(sFac)}</td>
            <td class="px-2.5 py-2 text-right tabular-nums text-rose-700 whitespace-nowrap">${fmtUSD0(sNcUsd)} <span class="text-[10px] font-normal text-slate-500">(${fmtInt(sNcDocs)})</span></td>
            <td class="px-2.5 py-2 text-right tabular-nums text-emerald-800 whitespace-nowrap">${fmtUSD0(sNeto)}</td>
            <td class="px-2.5 py-2 text-right tabular-nums whitespace-nowrap">${sMeta > 0 ? fmtUSD0(sMeta) : '-'}</td>
            <td class="px-2.5 py-2 text-right whitespace-nowrap">${badgeAvance(sAvance, sMeta)}</td>
          </tr>`);
      }
    });

    const gConv = gMontoCot > 0 ? (gMontoCotFac / gMontoCot * 100) : 0;
    const gAvance = gMeta > 0 ? (gNeto / gMeta * 100) : 0;

    chunks.push(`
      <tr class="bg-slate-200/80 border-t-2 border-slate-400 font-bold text-slate-900">
        <td class="px-2.5 py-2.5" colspan="3">TOTAL GENERAL (${rows.length} asesores)</td>
        <td class="px-2.5 py-2.5 text-right tabular-nums">${fmtInt(gCot)}</td>
        <td class="px-2.5 py-2.5 text-right tabular-nums whitespace-nowrap">${fmtUSD0(gMontoCot)}</td>
        <td class="px-2.5 py-2.5 text-right tabular-nums">${gConv.toFixed(1)}%</td>
        <td class="px-2.5 py-2.5 text-right tabular-nums">${fmtInt(gPed)}</td>
        <td class="px-2.5 py-2.5 text-right tabular-nums text-amber-800">${fmtInt(gPend)}</td>
        <td class="px-2.5 py-2.5 text-right tabular-nums">${fmtInt(gFac)}</td>
        <td class="px-2.5 py-2.5 text-right tabular-nums text-rose-800 whitespace-nowrap">${fmtUSD0(gNcUsd)} <span class="text-[10px] font-normal text-slate-600">(${fmtInt(gNcDocs)})</span></td>
        <td class="px-2.5 py-2.5 text-right tabular-nums text-emerald-900 whitespace-nowrap">${fmtUSD0(gNeto)}</td>
        <td class="px-2.5 py-2.5 text-right tabular-nums whitespace-nowrap">${gMeta > 0 ? fmtUSD0(gMeta) : '-'}</td>
        <td class="px-2.5 py-2.5 text-right whitespace-nowrap">${badgeAvance(gAvance, gMeta)}</td>
      </tr>`);

    tbody.innerHTML = chunks.join('');
  } else {
    const rows = Array.isArray(lastData.resumen_usuarios) ? lastData.resumen_usuarios : [];
    let totCot = 0, totMontoCot = 0, totMontoCotFac = 0, totPed = 0, totPend = 0, totNeto = 0;

    thead.innerHTML = `<tr class="text-[11px] uppercase tracking-wide"><th class="px-2.5 py-2.5">Cotizador</th><th class="px-2.5 py-2.5">Usuario ERP</th><th class="px-2.5 py-2.5">Asesores Atendidos</th><th class="px-2.5 py-2.5 text-right">Cotizaciones</th><th class="px-2.5 py-2.5 text-right">Monto Cotizado</th><th class="px-2.5 py-2.5 text-right">Conv Cot USD</th><th class="px-2.5 py-2.5 text-right">Pedidos</th><th class="px-2.5 py-2.5 text-right">Ped. Pend.</th><th class="px-2.5 py-2.5 text-right">Facturado Neto</th></tr>`;

    if (!rows.length) {
      tbody.innerHTML = '<tr><td colspan="9" class="p-4 text-center text-slate-500">Sin datos.</td></tr>';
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
        <td class="px-2.5 py-2 font-medium text-brand-teal whitespace-nowrap">${escHtml(r.Cotizador_Nombre || r.Usuario)}</td>
        <td class="px-2.5 py-2 font-mono text-slate-600">${escHtml(r.Usuario)}</td>
        <td class="px-2.5 py-2 text-slate-600 truncate max-w-[260px]" title="${escHtml(r.Asesores_Ref)}">${escHtml(r.Asesores_Ref)}</td>
        <td class="px-2.5 py-2 text-right tabular-nums">${fmtInt(r.Cotizaciones)}</td>
        <td class="px-2.5 py-2 text-right tabular-nums whitespace-nowrap">${fmtUSD0(r.Monto_Cotizado_USD)}</td>
        <td class="px-2.5 py-2 text-right tabular-nums font-semibold">${r.Conv_Cot_USD_Pct}%</td>
        <td class="px-2.5 py-2 text-right tabular-nums font-semibold">${fmtInt(r.Pedidos)}</td>
        <td class="px-2.5 py-2 text-right tabular-nums text-amber-700 font-semibold">${fmtInt(r.Ped_Pendientes)}</td>
        <td class="px-2.5 py-2 text-right tabular-nums text-emerald-700 font-semibold whitespace-nowrap">${fmtUSD0(r.Neto_Post_NC_USD)}</td>
      </tr>`;
    }).join('');

    const convTot = totMontoCot > 0 ? (totMontoCotFac / totMontoCot * 100) : 0;
    const totalRow = `<tr class="bg-slate-200/80 border-t-2 border-slate-400 font-bold text-slate-900">
      <td class="px-2.5 py-2.5" colspan="3">TOTAL GENERAL (${rows.length} cotizadores)</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums">${fmtInt(totCot)}</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums whitespace-nowrap">${fmtUSD0(totMontoCot)}</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums">${convTot.toFixed(1)}%</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums">${fmtInt(totPed)}</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums text-amber-800">${fmtInt(totPend)}</td>
      <td class="px-2.5 py-2.5 text-right tabular-nums text-emerald-900 whitespace-nowrap">${fmtUSD0(totNeto)}</td>
    </tr>`;

    tbody.innerHTML = htmlRows + totalRow;
  }
}

function poblarEstatusDocs() {
  if (!lastData) return;
  let lista = tabActiva === 'cotizaciones' ? lastData.docs_cot : (tabActiva === 'facturas' ? (lastData.docs_fac || []) : lastData.docs_ped);
  const est = [...new Set(lista.map(x => x.Estatus).filter(Boolean))].sort();
  document.getElementById('f-estatus-doc').innerHTML = '<option value="">Todos los Estatus</option>' + est.map(e => `<option value="${escHtml(e)}">${escHtml(e)}</option>`).join('');
  const estC = [...new Set(lastData.docs_cot.map(x => x.Estatus).filter(Boolean))].sort();
  const selVc = document.getElementById('vc-estatus'), prevVc = selVc.value;
  selVc.innerHTML = '<option value="">Todos</option>' + estC.map(e => `<option value="${escHtml(e)}">${escHtml(e)}</option>`).join('');
  if (estC.includes(prevVc)) selVc.value = prevVc;
}

function renderTablaDocs() {
  if (!lastData) return;
  const estF = document.getElementById('f-estatus-doc').value, q = (document.getElementById('f-buscar-doc').value || '').toLowerCase().trim();
  const thead = document.getElementById('thead-docs'), tbody = document.getElementById('tbody-docs'), aviso = document.getElementById('aviso-limite-docs');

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
