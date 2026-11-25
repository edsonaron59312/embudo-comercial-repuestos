function cambiarModoBalas(modo) {
  modoBalas = modo;
  document.getElementById('btn-balas-modo-op').className = modo === 'operativo' ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-emerald-700 text-white' : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
  document.getElementById('btn-balas-modo-coh').className = modo === 'cohorte' ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-emerald-700 text-white' : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
  renderGraficosBalas();
}

function cambiarDimBalas(dim) {
  dimBalas = dim;
  ['asesor', 'usuario', 'tiempo'].forEach(d => {
    document.getElementById('btn-balas-' + d).className = dim === d ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-brand-dark text-white' : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
  });
  renderGraficosBalas();
}

function renderEstado15d() {
  if (!lastData || !lastData.estado_15d) return;
  const e = lastData.estado_15d, s = e.semaforo || {}, esMes = lastData.es_multimes;
  document.getElementById('badge-corte-15d').textContent = `Corte antiguedad: ${e.fecha_corte} | Vigencia: ${e.dias_vigencia} dias`;
  document.getElementById('th-coh-tiempo').textContent = esMes ? 'Mes Creacion' : 'Dia Creacion';
  document.getElementById('th-ges-tiempo').textContent = esMes ? 'Mes Aprobacion' : 'Dia Aprobacion';
  document.getElementById('btn-balas-tiempo').textContent = esMes ? 'Por Mes' : 'Por Dia del Mes';

  document.getElementById('sem-crit-docs').textContent = fmtInt(s.critico_docs); document.getElementById('sem-crit-usd').textContent = fmtUSD0(s.critico_usd);
  document.getElementById('sem-prio-docs').textContent = fmtInt(s.prioritario_docs); document.getElementById('sem-prio-usd').textContent = fmtUSD0(s.prioritario_usd);
  document.getElementById('sem-norm-docs').textContent = fmtInt(s.normal_docs); document.getElementById('sem-norm-usd').textContent = fmtUSD0(s.normal_usd);
  document.getElementById('sem-venc-docs').textContent = fmtInt(s.vencidas_docs); document.getElementById('sem-venc-usd').textContent = fmtUSD0(s.vencidas_usd);

  const coh = e.cohorte || [];
  let tc = { cre: 0, d0: 0, post: 0, ped: 0, fac: 0, vig: 0, ven: 0, mcot: 0, mfac: 0 };
  const rowsCoh = coh.map(r => {
    tc.cre += r.Cot_Creadas || 0; tc.d0 += r.Aprob_Mismo_Dia || 0; tc.post += r.Aprob_Posterior || 0;
    tc.ped += r.Total_Con_Pedido || 0; tc.fac += r.Total_Facturadas || 0; tc.vig += r.Vigentes_15d || 0;
    tc.ven += r.Vencidas_15d || 0; tc.mcot += r.Monto_Cot_USD || 0; tc.mfac += r.USD_Facturado_Cot || 0;
    const isSel = fechaFiltro === r.Clave_Tiempo;
    return `<tr onclick="seleccionarDiaCalendario('${escHtml(r.Clave_Tiempo)}')" class="cursor-pointer hover:bg-sky-50 ${isSel ? 'bg-sky-100 font-semibold' : ''}">
      <td class="px-2.5 py-2 font-mono font-semibold text-brand-teal whitespace-nowrap">${escHtml(esMes ? labelMesCorto(r.Clave_Tiempo) : r.Clave_Tiempo)}</td>
      <td class="px-2.5 py-2 text-right font-bold">${fmtInt(r.Cot_Creadas)}</td>
      <td class="px-2.5 py-2 text-right text-brand-teal font-semibold">${fmtInt(r.Aprob_Mismo_Dia)}</td>
      <td class="px-2.5 py-2 text-right text-indigo-700 font-semibold">${fmtInt(r.Aprob_Posterior)}</td>
      <td class="px-2.5 py-2 text-right text-emerald-700 font-bold">${fmtInt(r.Total_Facturadas)}</td>
      <td class="px-2.5 py-2 text-right text-sky-700">${fmtInt(r.Vigentes_15d)}</td>
      <td class="px-2.5 py-2 text-right text-rose-700 font-semibold">${fmtInt(r.Vencidas_15d)}</td>
      <td class="px-2.5 py-2 text-right whitespace-nowrap">${fmtUSD0(r.Monto_Cot_USD)}</td>
      <td class="px-2.5 py-2 text-right text-emerald-700 font-semibold whitespace-nowrap">${fmtUSD0(r.USD_Facturado_Cot)}</td>
      <td class="px-2.5 py-2 text-right">${r.Conv_Mismo_Dia_Pct}%</td>
      <td class="px-2.5 py-2 text-right font-semibold">${r.Conv_Pedido_Pct}%</td>
      <td class="px-2.5 py-2 text-right font-bold text-emerald-700">${r.Conv_Factura_Pct}%</td></tr>`;
  });
  if (coh.length) rowsCoh.push(`<tr class="bg-brand-dark text-white font-bold"><td class="px-2.5 py-2">TOTAL</td><td class="px-2.5 py-2 text-right">${fmtInt(tc.cre)}</td><td class="px-2.5 py-2 text-right">${fmtInt(tc.d0)}</td><td class="px-2.5 py-2 text-right">${fmtInt(tc.post)}</td><td class="px-2.5 py-2 text-right text-emerald-400">${fmtInt(tc.fac)}</td><td class="px-2.5 py-2 text-right">${fmtInt(tc.vig)}</td><td class="px-2.5 py-2 text-right text-rose-300">${fmtInt(tc.ven)}</td><td class="px-2.5 py-2 text-right">${fmtUSD0(tc.mcot)}</td><td class="px-2.5 py-2 text-right text-emerald-400">${fmtUSD0(tc.mfac)}</td><td class="px-2.5 py-2 text-right">${tc.cre ? (tc.d0/tc.cre*100).toFixed(1) : '0.0'}%</td><td class="px-2.5 py-2 text-right">${tc.cre ? (tc.ped/tc.cre*100).toFixed(1) : '0.0'}%</td><td class="px-2.5 py-2 text-right text-emerald-400">${tc.cre ? (tc.fac/tc.cre*100).toFixed(1) : '0.0'}%</td></tr>`);
  document.getElementById('tbody-cohorte').innerHTML = rowsCoh.join('') || '<tr><td colspan="12" class="p-4 text-center text-slate-500">Sin cotizaciones.</td></tr>';

  const gest = e.gestion || [];
  let tg = { tot: 0, d0: 0, arr: 0, dir: 0, fac: 0, u0: 0, uarr: 0, udir: 0, uped: 0, uneto: 0 };
  const rowsGest = gest.map(r => {
    tg.tot += r.Total_Pedidos || 0; tg.d0 += r.Ped_Cot_Mismo_Dia || 0; tg.arr += r.Ped_Cot_Arrastre || 0;
    tg.dir += r.Ped_Directo || 0; tg.fac += r.Pedidos_Facturados || 0; tg.u0 += r.USD_Cot_Mismo_Dia || 0;
    tg.uarr += r.USD_Cot_Arrastre || 0; tg.udir += r.USD_Directo || 0; tg.uped += r.Monto_Ped_USD || 0; tg.uneto += r.Monto_Neto_USD || 0;
    const isSel = fechaFiltro === r.Clave_Tiempo;
    return `<tr onclick="seleccionarDiaCalendario('${escHtml(r.Clave_Tiempo)}')" class="cursor-pointer hover:bg-sky-50 ${isSel ? 'bg-sky-100 font-semibold' : ''}">
      <td class="px-2.5 py-2 font-mono font-semibold text-brand-teal whitespace-nowrap">${escHtml(esMes ? labelMesCorto(r.Clave_Tiempo) : r.Clave_Tiempo)}</td>
      <td class="px-2.5 py-2 text-right font-bold">${fmtInt(r.Total_Pedidos)}</td>
      <td class="px-2.5 py-2 text-right text-brand-teal font-semibold">${fmtInt(r.Ped_Cot_Mismo_Dia)}</td>
      <td class="px-2.5 py-2 text-right text-indigo-700 font-semibold">${fmtInt(r.Ped_Cot_Arrastre)}</td>
      <td class="px-2.5 py-2 text-right text-slate-600">${fmtInt(r.Ped_Directo)}</td>
      <td class="px-2.5 py-2 text-right text-emerald-700 font-bold">${fmtInt(r.Pedidos_Facturados)}</td>
      <td class="px-2.5 py-2 text-right whitespace-nowrap">${fmtUSD0(r.USD_Cot_Mismo_Dia)}</td>
      <td class="px-2.5 py-2 text-right text-indigo-700 whitespace-nowrap">${fmtUSD0(r.USD_Cot_Arrastre)}</td>
      <td class="px-2.5 py-2 text-right text-slate-600 whitespace-nowrap">${fmtUSD0(r.USD_Directo)}</td>
      <td class="px-2.5 py-2 text-right font-semibold whitespace-nowrap">${fmtUSD0(r.Monto_Ped_USD)}</td>
      <td class="px-2.5 py-2 text-right text-emerald-700 font-bold whitespace-nowrap">${fmtUSD0(r.Monto_Neto_USD)}</td></tr>`;
  });
  if (gest.length) rowsGest.push(`<tr class="bg-brand-dark text-white font-bold"><td class="px-2.5 py-2">TOTAL</td><td class="px-2.5 py-2 text-right">${fmtInt(tg.tot)}</td><td class="px-2.5 py-2 text-right">${fmtInt(tg.d0)}</td><td class="px-2.5 py-2 text-right text-indigo-300">${fmtInt(tg.arr)}</td><td class="px-2.5 py-2 text-right">${fmtInt(tg.dir)}</td><td class="px-2.5 py-2 text-right text-emerald-400">${fmtInt(tg.fac)}</td><td class="px-2.5 py-2 text-right">${fmtUSD0(tg.u0)}</td><td class="px-2.5 py-2 text-right text-indigo-300">${fmtUSD0(tg.uarr)}</td><td class="px-2.5 py-2 text-right">${fmtUSD0(tg.udir)}</td><td class="px-2.5 py-2 text-right">${fmtUSD0(tg.uped)}</td><td class="px-2.5 py-2 text-right text-emerald-400">${fmtUSD0(tg.uneto)}</td></tr>`);
  document.getElementById('tbody-gestion').innerHTML = rowsGest.join('') || '<tr><td colspan="11" class="p-4 text-center text-slate-500">Sin pedidos.</td></tr>';

  renderTablaPorVencer();
  renderGraficosBalas();
}

function renderTablaPorVencer() {
  if (!lastData || !lastData.estado_15d) return;
  const semF = document.getElementById('f-sem-cartera').value, q = (document.getElementById('f-buscar-cartera').value || '').toLowerCase().trim();
  const rows = (lastData.estado_15d.por_vencer || []).filter(r => (!semF || r.Semaforo === semF) && (!q || `${r.Nro_Cotizacion} ${r.Asesor || ''} ${r.Usuario_Creador || ''} ${r.Cliente || ''}`.toLowerCase().includes(q)));
  document.getElementById('tbody-por-vencer').innerHTML = rows.map(r => `<tr class="group hover:bg-sky-50/70">
    <td class="px-2.5 py-2 font-mono font-bold whitespace-nowrap">${escHtml(r.Nro_Cotizacion)}</td>
    <td class="px-2.5 py-2 font-mono text-slate-600 whitespace-nowrap">${escHtml(r.Dia_Cot)}</td>
    <td class="px-2.5 py-2 text-center">${r.Dias_Antiguedad} d</td>
    <td class="px-2.5 py-2 text-center font-bold ${r.Dias_Restantes <= 2 ? 'text-rose-700' : (r.Dias_Restantes <= 7 ? 'text-amber-700' : 'text-sky-700')}">${r.Dias_Restantes} d</td>
    <td class="px-2.5 py-2 text-center">${badgeEstatus(r.Semaforo)}</td>
    <td class="px-2.5 py-2 whitespace-nowrap">${escHtml(r.Asesor || '')} <span class="text-[10px] text-slate-400">(${escHtml(r.Zona || '')})</span></td>
    <td class="px-2.5 py-2 text-brand-teal font-medium whitespace-nowrap">${escHtml(r.Cotizador_Nombre || r.Usuario_Creador || '-')}</td>
    <td class="px-2.5 py-2 truncate max-w-[240px]">${escHtml(r.Cliente || '')}</td>
    <td class="px-2.5 py-2 text-right font-bold whitespace-nowrap">${fmtUSD(r.Monto_Cot_USD)}</td>
    <td class="px-2.5 py-2 text-center sticky-col-r bg-white group-hover:bg-sky-50"><button onclick="abrirCotizacionComoDocumento('${escHtml(r.Nro_Cotizacion)}')" class="bg-brand-teal text-white px-2.5 py-1 rounded text-[11px] font-semibold">Ver doc</button></td></tr>`).join('') || '<tr><td colspan="10" class="p-4 text-center text-slate-500">Sin cotizaciones vigentes abiertas.</td></tr>';
}

function renderGraficosBalas() {
  if (!lastData || !lastData.estado_15d) return;
  const e = lastData.estado_15d, esMes = lastData.es_multimes, esOp = modoBalas === 'operativo';
  let rows = [], etiquetaDim = '';
  if (dimBalas === 'asesor') { rows = (esOp ? e.balas_op_asesor : e.balas_asesor) || []; etiquetaDim = fechaFiltro ? `Por Asesor (${fechaFiltro})` : 'Por Asesor'; }
  else if (dimBalas === 'usuario') { rows = (esOp ? e.balas_op_usuario : e.balas_usuario) || []; etiquetaDim = fechaFiltro ? `Por Cotizador (${fechaFiltro})` : 'Por Cotizador'; }
  else { rows = (esOp ? e.balas_op_tiempo : e.balas_tiempo) || []; etiquetaDim = esMes ? 'Por Mes' : 'Por Dia del Mes'; }

  document.getElementById('subtitulo-balas').textContent = esOp
    ? 'Modo Venta Real: Gris = Cotizado | Azul = Pedidos Aprobados (D0 + Arrastre + Directos) | Verde = Facturado Neto Post-NC'
    : 'Modo Avance: Gris = Cotizado | Azul = Con Pedido de esas cotiz. | Verde = Facturado de esas cotiz.';

  const tagModo = esOp ? 'Venta Real' : 'Avance Cotiz.';
  document.getElementById('titulo-bala-cant').textContent = `Grafico de Balas [${tagModo}] - Cantidad (${etiquetaDim})`;
  document.getElementById('titulo-bala-usd').textContent = `Grafico de Balas [${tagModo}] - Valorizado USD (${etiquetaDim})`;

  const totCotD = rows.reduce((s, r) => s + (r.cot_docs || 0), 0), totPedD = rows.reduce((s, r) => s + (r.ped_docs || 0), 0), totFacD = rows.reduce((s, r) => s + (r.fac_docs || 0), 0);
  const totCotU = rows.reduce((s, r) => s + (r.cot_usd || 0), 0), totPedU = rows.reduce((s, r) => s + (r.ped_usd || 0), 0), totFacU = rows.reduce((s, r) => s + (r.fac_usd || 0), 0);
  const pctPedD = totCotD ? (totPedD / totCotD * 100) : 0, pctFacD = totCotD ? (totFacD / totCotD * 100) : 0;
  const pctPedU = totCotU ? (totPedU / totCotU * 100) : 0, pctFacU = totCotU ? (totFacU / totCotU * 100) : 0;

  document.getElementById('bala-glob-cant-pct').textContent = esOp ? `Fact./Cotiz.: ${pctFacD.toFixed(1)}% | Fact./Ped.: ${totPedD ? (totFacD/totPedD*100).toFixed(1) : '0.0'}%` : `Facturado: ${pctFacD.toFixed(1)}% | Pedido: ${pctPedD.toFixed(1)}%`;
  document.getElementById('bala-glob-cant-ped').style.width = `${Math.min(100, pctPedD)}%`;
  document.getElementById('bala-glob-cant-fac').style.width = `${Math.min(100, pctFacD)}%`;
  document.getElementById('bala-glob-cant-det').innerHTML = `<span>Cotizaciones: <strong>${fmtInt(totCotD)}</strong></span><span class="text-brand-teal">${esOp ? 'Pedidos Totales' : 'Con Pedido'}: <strong>${fmtInt(totPedD)}</strong></span><span class="text-emerald-700">${esOp ? 'Ped. Facturados' : 'Facturadas'}: <strong>${fmtInt(totFacD)}</strong></span>`;

  document.getElementById('bala-glob-usd-pct').textContent = esOp ? `Venta/Cotiz.: ${pctFacU.toFixed(1)}% | Fact./Ped.: ${totPedU ? (totFacU/totPedU*100).toFixed(1) : '0.0'}%` : `Facturado: ${pctFacU.toFixed(1)}% | Pedido: ${pctPedU.toFixed(1)}%`;
  document.getElementById('bala-glob-usd-ped').style.width = `${Math.min(100, pctPedU)}%`;
  document.getElementById('bala-glob-usd-fac').style.width = `${Math.min(100, pctFacU)}%`;
  document.getElementById('bala-glob-usd-det').innerHTML = `<span>Cotizado: <strong>${fmtUSD0(totCotU)}</strong></span><span class="text-brand-teal">${esOp ? 'Pedidos Totales' : 'Con Pedido'}: <strong>${fmtUSD0(totPedU)}</strong></span><span class="text-emerald-700">${esOp ? 'Facturado Neto' : 'Facturado'}: <strong>${fmtUSD0(totFacU)}</strong></span>`;

  const hPx = Math.max(300, Math.min(860, rows.length * 32 + 70));
  document.getElementById('wrap-chart-balas-cant').style.height = hPx + 'px';
  document.getElementById('wrap-chart-balas-usd').style.height = hPx + 'px';
  const labels = rows.map(r => dimBalas !== 'tiempo' ? r.label : (esMes ? labelMesCorto(r.label) : r.label.slice(5)));

  renderChart('chartBalasCant', {
    type: 'bar',
    data: { labels, datasets: [
      { label: esOp ? 'Cotizaciones' : 'Cotizadas', data: rows.map(r => r.cot_docs), backgroundColor: '#CBD5E1', barPercentage: 0.86, categoryPercentage: 0.82, grouped: false, order: 3 },
      { label: esOp ? 'Pedidos Totales' : 'Con Pedido', data: rows.map(r => r.ped_docs), backgroundColor: '#38BDF8', barPercentage: 0.56, categoryPercentage: 0.82, grouped: false, order: 2 },
      { label: esOp ? 'Ped. Facturados' : 'Facturadas', data: rows.map(r => r.fac_docs), backgroundColor: '#059669', barPercentage: 0.30, categoryPercentage: 0.82, grouped: false, order: 1 }
    ]},
    options: { indexAxis: 'y', responsive: true, maintainAspectRatio: false, interaction: { mode: 'index', intersect: false }, scales: { x: { beginAtZero: true }, y: { grid: { display: false }, ticks: { font: { size: 11 } } } } }
  });

  renderChart('chartBalasUsd', {
    type: 'bar',
    data: { labels, datasets: [
      { label: 'Cotizado USD', data: rows.map(r => r.cot_usd), backgroundColor: '#CBD5E1', barPercentage: 0.86, categoryPercentage: 0.82, grouped: false, order: 3 },
      { label: esOp ? 'Pedidos Totales USD' : 'Con Pedido USD', data: rows.map(r => r.ped_usd), backgroundColor: '#38BDF8', barPercentage: 0.56, categoryPercentage: 0.82, grouped: false, order: 2 },
      { label: esOp ? 'Facturado Neto' : 'Facturado USD', data: rows.map(r => r.fac_usd), backgroundColor: '#059669', barPercentage: 0.30, categoryPercentage: 0.82, grouped: false, order: 1 }
    ]},
    options: { indexAxis: 'y', responsive: true, maintainAspectRatio: false, interaction: { mode: 'index', intersect: false }, plugins: { tooltip: { callbacks: { label: ctx => `${ctx.dataset.label}: ${fmtUSD0(ctx.parsed.x)}` } } }, scales: { x: { beginAtZero: true, ticks: { callback: v => fmtUSDk(v) } }, y: { grid: { display: false }, ticks: { font: { size: 11 } } } } }
  });
}
