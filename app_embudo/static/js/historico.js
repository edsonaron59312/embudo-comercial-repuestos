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
