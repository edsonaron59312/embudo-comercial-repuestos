async function cargarPromociones() {
  const qs = obtenerFiltrosQuery();
  qs.delete('reglas');
  const res = await fetch('/api/promociones?' + qs.toString());
  const data = await res.json();
  if (data.detail || data.error) { mostrarAlerta(data.detail || data.error, true); return; }
  lastPromos = data;
  renderVistaPromociones();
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

  const diaRows = lastPromos.por_dia || [];
  renderChart('chartPromosDia', {
    type: 'bar',
    data: {
      labels: diaRows.map(x => String(x.Dia || '').slice(5)),
      datasets: [
        { label: 'Und. Pedidas', data: diaRows.map(x => x.Und_Pedidas), backgroundColor: '#94A3B8' },
        { label: 'Und. Facturadas', data: diaRows.map(x => x.Und_Facturadas), backgroundColor: '#074F69' }
      ]
    },
    options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true } } }
  });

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
  const fAc = document.getElementById('f-promo-aceite').value;
  const q = (document.getElementById('f-promo-buscar').value || '').toLowerCase().trim();
  const rows = (lastPromos.detalle_docs || []).filter(r => (!fAc || r.Con_Aceite === fAc) && (!q || `${r.Nro_Pedido} ${r.Asesor || ''} ${r.Cliente_Nombre || ''} ${r.Descripcion_Repuesto || ''} ${r.Codigo_Repuesto || ''}`.toLowerCase().includes(q)));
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
    <td class="px-2.5 py-2 text-center">${r.Con_Aceite === 'SI' ? '<span class="px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[10px] font-bold">SI</span>' : '<span class="px-2 py-0.5 rounded bg-rose-100 text-rose-800 text-[10px] font-bold">NO</span>'}</td>
    <td class="px-2.5 py-2 text-center sticky-col-r bg-white group-hover:bg-sky-50"><button onclick="abrirDetalleDocumento('pedido','${escHtml(r.Nro_Pedido)}')" class="bg-brand-dark text-white px-2.5 py-1 rounded text-[11px] font-semibold">Ver items</button></td></tr>`).join('') || '<tr><td colspan="11" class="p-4 text-center text-slate-500">Sin registros.</td></tr>';
}
