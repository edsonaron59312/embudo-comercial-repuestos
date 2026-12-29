let _promoChartMode = 'producto';
const _PROMO_PALETTE = ['#0284c7', '#0f766e', '#7c3aed', '#e11d48', '#d97706', '#2563eb', '#16a34a'];

async function cargarPromociones() {
  const qs = obtenerFiltrosQuery();
  qs.delete('reglas');
  const res = await fetch('/api/promociones?' + qs.toString());
  const data = await res.json();
  if (data.detail || data.error) { mostrarAlerta(data.detail || data.error, true); return; }
  lastPromos = data;
  renderVistaPromociones();
}

function setPromoChartMode(mode) {
  _promoChartMode = mode === 'total' ? 'total' : 'producto';
  const bP = document.getElementById('btn-pr-chart-prod');
  const bT = document.getElementById('btn-pr-chart-tot');
  if (bP) bP.className = _promoChartMode === 'producto' ? 'px-2.5 py-1 bg-brand-dark text-white' : 'px-2.5 py-1 bg-white text-slate-600 hover:bg-slate-50';
  if (bT) bT.className = _promoChartMode === 'total' ? 'px-2.5 py-1 bg-brand-dark text-white' : 'px-2.5 py-1 bg-white text-slate-600 hover:bg-slate-50';
  renderChartPromosDia();
}

function renderChartPromosDia() {
  if (!lastPromos) return;
  const diaRows = lastPromos.por_dia || [];
  const dpRows = lastPromos.por_dia_producto || [];
  const dias = diaRows.map(x => String(x.Dia || ''));

  if (_promoChartMode === 'producto' && dpRows.length && dias.length) {
    const prodMap = new Map();
    dpRows.forEach(r => {
      const k = String(r.Codigo_Repuesto || r.Descripcion_Repuesto || '');
      if (!k) return;
      if (!prodMap.has(k)) {
        const descShort = String(r.Descripcion_Repuesto || '').slice(0, 22);
        prodMap.set(k, { label: `${k} (${descShort})`, byDia: {} });
      }
      prodMap.get(k).byDia[String(r.Dia || '')] = (prodMap.get(k).byDia[String(r.Dia || '')] || 0) + Number(r.Und_Pedidas || 0);
    });
    const datasets = Array.from(prodMap.values()).slice(0, 7).map((p, idx) => ({
      label: p.label,
      data: dias.map(d => p.byDia[d] || 0),
      backgroundColor: _PROMO_PALETTE[idx % _PROMO_PALETTE.length],
    }));
    renderChart('chartPromosDia', {
      type: 'bar',
      data: { labels: dias.map(d => d.slice(5)), datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true } },
        plugins: { legend: { position: 'top', labels: { boxWidth: 11, font: { size: 10.5 } } } },
      }
    });
    return;
  }

  renderChart('chartPromosDia', {
    type: 'bar',
    data: {
      labels: dias.map(d => d.slice(5)),
      datasets: [
        { label: 'Und. Pedidas', data: diaRows.map(x => x.Und_Pedidas), backgroundColor: '#94A3B8' },
        { label: 'Und. Facturadas', data: diaRows.map(x => x.Und_Facturadas), backgroundColor: '#074F69' }
      ]
    },
    options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true } } }
  });
}

function seleccionarRegaloPromo(cod) {
  const sel = document.getElementById('f-promo-prod');
  if (!sel) return;
  sel.value = (sel.value === cod) ? '' : cod;
  renderTablaProductosPromo();
  renderDetallePromos();
}

function renderTablaProductosPromo() {
  const tbody = document.getElementById('tbody-promo-productos');
  const badge = document.getElementById('pr-prod-badge');
  if (!tbody || !lastPromos) return;
  const prods = lastPromos.por_producto || [];
  const selCod = document.getElementById('f-promo-prod')?.value || '';

  if (badge) {
    badge.innerHTML = selCod
      ? `Filtro: <strong class="text-brand-teal font-mono">${escHtml(selCod)}</strong> <button type="button" onclick="seleccionarRegaloPromo('')" class="ml-1 underline text-rose-700 font-bold">Quitar</button>`
      : `${prods.length} artículo(s) promocionales activos`;
  }

  tbody.innerHTML = prods.map((r, idx) => {
    const cod = String(r.Codigo_Repuesto || '');
    const isAct = selCod && selCod === cod;
    const barCol = _PROMO_PALETTE[idx % _PROMO_PALETTE.length];
    const pct = Math.max(0, Math.min(100, Number(r.Pct_Part || 0)));
    const rowSt = isAct ? 'background:#e0f2fe;box-shadow:inset 4px 0 0 #0284c7;' : (idx % 2 === 1 ? 'background:#f8fafc;' : 'background:#ffffff;');
    return `<tr onclick="seleccionarRegaloPromo('${escHtml(cod)}')" style="${rowSt}cursor:pointer;" class="hover:brightness-95 transition">
      <td class="px-3 py-2 font-mono font-bold text-sky-900 whitespace-nowrap">${escHtml(cod)}</td>
      <td class="px-3 py-2 font-semibold text-slate-800">${escHtml(r.Descripcion_Repuesto || '')}</td>
      <td class="px-3 py-2 whitespace-nowrap"><span class="px-2 py-0.5 rounded-full bg-sky-100 text-sky-900 text-[10px] font-bold">${escHtml(r.Campana_Promo || '')}</span></td>
      <td class="px-3 py-2 text-right tabular-nums">${fmtInt(r.Pedidos)}</td>
      <td class="px-3 py-2 text-right tabular-nums">${fmtInt(r.Clientes)}</td>
      <td class="px-3 py-2 text-right tabular-nums font-bold text-slate-900">${fmtInt(r.Und_Pedidas)}</td>
      <td class="px-3 py-2 text-right tabular-nums font-extrabold text-emerald-700">${fmtInt(r.Und_Facturadas)}</td>
      <td class="px-3 py-2 text-right tabular-nums ${Number(r.Und_Pendientes || 0) > 0 ? 'text-amber-700 font-bold' : 'text-slate-400'}">${fmtInt(r.Und_Pendientes)}</td>
      <td class="px-3 py-2">
        <div class="flex items-center gap-2">
          <div style="flex:1;height:7px;background:#e2e8f0;border-radius:999px;overflow:hidden;">
            <div style="width:${pct}%;height:100%;background:${barCol};border-radius:999px;"></div>
          </div>
          <span class="text-[10.5px] font-bold text-slate-700 tabular-nums w-10 text-right">${pct.toFixed(1)}%</span>
        </div>
      </td>
    </tr>`;
  }).join('') || '<tr><td colspan="9" class="p-4 text-center text-slate-500">Sin artículos de regalo registrados en este período.</td></tr>';
}

function renderVistaPromociones() {
  if (!lastPromos) return;
  const k = lastPromos.kpis || {};
  document.getElementById('pr-und-cot').textContent = fmtInt(k.und_cotizadas);
  document.getElementById('pr-usd-cot').textContent = `Valor contable: ${fmtUSD(k.usd_cotizado)}`;
  document.getElementById('pr-und-ped').textContent = fmtInt(k.und_pedidas);
  document.getElementById('pr-usd-ped').textContent = `Valor contable: ${fmtUSD(k.usd_pedido)}`;
  document.getElementById('pr-und-fac').textContent = fmtInt(k.und_facturadas);
  document.getElementById('pr-usd-fac').textContent = `Valor contable: ${fmtUSD(k.usd_facturado)}`;
  document.getElementById('pr-clientes').textContent = fmtInt(k.clientes_unicos);
  document.getElementById('pr-pedidos-tot').textContent = `${fmtInt(k.total_pedidos)} pedidos con regalo`;
  document.getElementById('pr-con-aceite').textContent = `${fmtInt(k.pedidos_con_aceite)} con aceite`;
  document.getElementById('pr-sin-aceite').textContent = `${fmtInt(k.pedidos_sin_aceite)} sin aceite en el pedido`;

  const selProd = document.getElementById('f-promo-prod');
  if (selProd) {
    const prev = selProd.value;
    const prods = lastPromos.por_producto || [];
    selProd.innerHTML = '<option value="">Todos los Regalos</option>' +
      prods.map(p => `<option value="${escHtml(p.Codigo_Repuesto)}">${escHtml(p.Codigo_Repuesto)} — ${escHtml(p.Descripcion_Repuesto)} (${fmtInt(p.Und_Pedidas)})</option>`).join('');
    if (prev) selProd.value = prev;
  }

  renderTablaProductosPromo();
  renderChartPromosDia();

  document.getElementById('tbody-promo-asesor').innerHTML = (lastPromos.por_asesor || []).map(r => `<tr class="hover:bg-sky-50">
    <td class="px-2.5 py-2 font-medium text-brand-teal whitespace-nowrap">${escHtml(r.Asesor)}</td>
    <td class="px-2.5 py-2 text-slate-600">${escHtml(r.Zona_Asesor || '')}</td>
    <td class="px-2.5 py-2 text-right">${fmtInt(r.Pedidos)}</td>
    <td class="px-2.5 py-2 text-right">${fmtInt(r.Clientes)}</td>
    <td class="px-2.5 py-2 text-right font-semibold">${fmtInt(r.Und_Pedidas)}</td>
    <td class="px-2.5 py-2 text-right font-bold text-emerald-700">${fmtInt(r.Und_Facturadas)}</td>
    <td class="px-2.5 py-2 text-right whitespace-nowrap">${fmtUSD(r.USD_Facturado)}</td></tr>`).join('') || '<tr><td colspan="7" class="p-4 text-center text-slate-500">Sin articulos promocionales en este periodo.</td></tr>';

  renderDetallePromos();
}

function renderDetallePromos() {
  if (!lastPromos) return;
  const fProd = (document.getElementById('f-promo-prod')?.value || '').trim().toUpperCase();
  const fAc = document.getElementById('f-promo-aceite').value;
  const q = (document.getElementById('f-promo-buscar').value || '').toLowerCase().trim();
  const rows = (lastPromos.detalle_docs || []).filter(r =>
    (!fProd || String(r.Codigo_Repuesto || '').toUpperCase() === fProd)
    && (!fAc || r.Con_Aceite === fAc)
    && (!q || `${r.Nro_Pedido} ${r.Asesor || ''} ${r.Cliente_Nombre || ''} ${r.Descripcion_Repuesto || ''} ${r.Codigo_Repuesto || ''} ${r.Campana_Promo || ''}`.toLowerCase().includes(q))
  );
  document.getElementById('tbody-promo-docs').innerHTML = rows.map(r => `<tr class="group hover:bg-sky-50/70">
    <td class="px-2.5 py-2 font-mono font-semibold whitespace-nowrap">${escHtml(r.Nro_Pedido)}</td>
    <td class="px-2.5 py-2 text-slate-600 whitespace-nowrap">${escHtml((r.Fecha_Pedido || '').toString().slice(0, 16))}</td>
    <td class="px-2.5 py-2"><span class="px-2 py-0.5 rounded bg-sky-100 text-sky-900 text-[10px] font-bold">${escHtml(r.Campana_Promo || '')}</span></td>
    <td class="px-2.5 py-2 whitespace-nowrap">${escHtml(r.Asesor || '')}</td>
    <td class="px-2.5 py-2 truncate max-w-[210px]" title="${escHtml(r.Cliente_Nombre || '')}">${escHtml(r.Cliente_Nombre || '')}</td>
    <td class="px-2.5 py-2 truncate max-w-[220px]" title="${escHtml(r.Descripcion_Repuesto || '')}"><span class="font-mono text-[10px] text-slate-500">${escHtml(r.Codigo_Repuesto || '')}</span> ${escHtml(r.Descripcion_Repuesto || '')}</td>
    <td class="px-2.5 py-2 text-right font-semibold">${fmtInt(r.Cantidad_Pedida)}</td>
    <td class="px-2.5 py-2 text-right font-bold text-emerald-700">${fmtInt(r.Cantidad_Facturada_Real)}</td>
    <td class="px-2.5 py-2 text-right whitespace-nowrap">${fmtUSD(r.Monto_Neto_Efectivo_USD)}</td>
    <td class="px-2.5 py-2 text-center">${r.Con_Aceite === 'SI' ? '<span class="px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[10px] font-bold">SI</span>' : (r.Con_Bateria === 'SI' ? '<span class="px-2 py-0.5 rounded bg-sky-100 text-sky-800 text-[10px] font-bold">BAT</span>' : '<span class="px-2 py-0.5 rounded bg-rose-100 text-rose-800 text-[10px] font-bold">NO</span>')}</td>
    <td class="px-2.5 py-2 text-center sticky-col-r bg-white group-hover:bg-sky-50"><button onclick="abrirDetalleDocumento('pedido','${escHtml(r.Nro_Pedido)}')" class="bg-brand-dark text-white px-2.5 py-1 rounded text-[11px] font-semibold">Ver items</button></td></tr>`).join('') || '<tr><td colspan="11" class="p-4 text-center text-slate-500">Sin registros.</td></tr>';
}
