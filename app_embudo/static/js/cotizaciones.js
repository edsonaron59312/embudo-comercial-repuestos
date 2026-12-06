let _vcListaFiltrada = [];

function _fmtEstatusDoc(raw) {
  const s = String(raw || '').trim().toUpperCase();
  if (!s) return { label: 'Sin estatus', pill: 'bg-slate-100 text-slate-600 border-slate-200', bar: '#94A3B8' };
  if (s.includes('FACTUR')) return { label: 'Facturada', pill: 'bg-emerald-50 text-emerald-700 border-emerald-200', bar: '#059669' };
  if (s.includes('PEDIDO') || s.includes('APROB')) return { label: 'Con pedido', pill: 'bg-sky-50 text-sky-800 border-sky-200', bar: '#074F69' };
  if (s.includes('VIGENTE') || s.includes('GESTION')) return { label: 'Vigente en gestion', pill: 'bg-sky-50 text-sky-700 border-sky-200', bar: '#0284C7' };
  if (s.includes('VENCID') || s.includes('PERDID')) return { label: 'Vencida', pill: 'bg-amber-50 text-amber-800 border-amber-200', bar: '#D97706' };
  if (s.includes('ANUL') || s === 'AN') return { label: 'Anulada', pill: 'bg-rose-50 text-rose-700 border-rose-200', bar: '#BE123C' };
  const limpio = s.replace(/_/g, ' ').toLowerCase().replace(/^\w/, c => c.toUpperCase());
  return { label: limpio, pill: 'bg-slate-100 text-slate-700 border-slate-200', bar: '#64748B' };
}

function _badgeEstatusDoc(raw) {
  const cfg = _fmtEstatusDoc(raw);
  return `<span class="inline-flex items-center px-2 py-0.5 rounded-md border text-[10px] font-bold tracking-wide ${cfg.pill}">${escHtml(cfg.label)}</span>`;
}

function _fmtEstadoErp(cod) {
  const map = { PE: 'Pendiente', AP: 'Aprobada', CO: 'Completada', FA: 'Facturada', AN: 'Anulada', PR: 'En proceso' };
  const k = String(cod || '').trim().toUpperCase();
  return map[k] ? `${map[k]} (${k})` : (k || 'N/D');
}

function _badgeMargenSku(mgRaw) {
  if (mgRaw === null || mgRaw === undefined || Number.isNaN(Number(mgRaw))) {
    return '<span class="text-slate-400">-</span>';
  }
  const pct = Number(mgRaw) * 100;
  let cls = 'bg-emerald-50 text-emerald-700 border-emerald-200';
  if (pct < 30) cls = 'bg-rose-50 text-rose-700 border-rose-200';
  else if (pct < 40) cls = 'bg-amber-50 text-amber-800 border-amber-200';
  return `<span class="inline-flex items-center justify-end px-2 py-0.5 rounded border text-[11px] font-bold tabular-nums ${cls}">${pct.toFixed(1)}%</span>`;
}

function _copiarResumenCotizacion(texto) {
  if (!texto) return;
  const okMsg = 'Resumen de cotizacion copiado al portapapeles.';
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(texto).then(() => {
      if (typeof mostrarToast === 'function') mostrarToast(okMsg, 'ok', 'COPIADO');
    }).catch(() => {});
  } else {
    const ta = document.createElement('textarea');
    ta.value = texto;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    ta.remove();
    if (typeof mostrarToast === 'function') mostrarToast(okMsg, 'ok', 'COPIADO');
  }
}

let _vcSoloReasignadas = false;

function toggleFiltroReasignadas() {
  _vcSoloReasignadas = !_vcSoloReasignadas;
  renderListaCotizacionesDoc();
}

function renderListaCotizacionesDoc() {
  if (!lastData) return;
  const q = (document.getElementById('vc-buscar').value || '').toLowerCase().trim();
  const est = document.getElementById('vc-estatus').value;
  const orden = document.getElementById('vc-orden').value;

  const docsBase = lastData.docs_cot || [];
  const totalReasig = docsBase.filter(r => Boolean(r.Es_Reasignada)).length;
  let btnReasig = document.getElementById('vc-btn-reasignadas');
  if (!btnReasig) {
    const selEst = document.getElementById('vc-estatus');
    const contFiltros = selEst && selEst.parentElement ? selEst.parentElement.parentElement : null;
    if (contFiltros) {
      const bar = document.createElement('div');
      bar.className = 'flex items-center justify-between gap-2 pt-1';
      bar.innerHTML = `<button id="vc-btn-reasignadas" type="button" onclick="toggleFiltroReasignadas()" class="text-[11px] font-semibold px-2.5 py-1 rounded border transition"></button>`;
      contFiltros.appendChild(bar);
      btnReasig = document.getElementById('vc-btn-reasignadas');
    }
  }
  if (btnReasig) {
    btnReasig.textContent = _vcSoloReasignadas
      ? `Solo Reasignadas (${fmtInt(totalReasig)}) - Activo`
      : `Solo Reasignadas (${fmtInt(totalReasig)})`;
    btnReasig.className = _vcSoloReasignadas
      ? 'text-[11px] font-bold px-2.5 py-1 rounded border border-amber-400 bg-amber-100 text-amber-900 transition cursor-pointer'
      : 'text-[11px] font-semibold px-2.5 py-1 rounded border border-slate-200 bg-white text-slate-600 hover:bg-amber-50 hover:border-amber-300 hover:text-amber-800 transition cursor-pointer';
  }

  let lista = docsBase.filter(r =>
    (!_vcSoloReasignadas || Boolean(r.Es_Reasignada)) &&
    (!est || r.Estatus === est) &&
    (!q || `${r.Nro_Cotizacion} ${r.Usuario_Creador || ''} ${r.Cotizador_Nombre || ''} ${r.Cliente || ''} ${r.Asesor || ''} ${r.Asesor_Facturo || ''} ${r.Codigos || ''} ${r.Es_Arrastre ? 'arrastre' : ''} ${r.Es_Reasignada ? 'reasignada apoyo' : ''}`.toLowerCase().includes(q))
  );

  if (orden === 'monto_desc') lista.sort((a, b) => (b.Monto_Cot_USD || 0) - (a.Monto_Cot_USD || 0));
  else if (orden === 'monto_asc') lista.sort((a, b) => (a.Monto_Cot_USD || 0) - (b.Monto_Cot_USD || 0));
  else lista.sort((a, b) => String(b.Fecha_Cotizacion || '').localeCompare(String(a.Fecha_Cotizacion || '')));

  _vcListaFiltrada = lista;
  document.getElementById('vc-count-list').textContent = fmtInt(lista.length);

  document.getElementById('vc-lista-cards').innerHTML = lista.map(r => {
    const activo = cotSeleccionada === r.Nro_Cotizacion;
    const st = _fmtEstatusDoc(r.Estatus);
    return `<div onclick="cargarDocumentoCotizacion('${escHtml(r.Nro_Cotizacion)}')"
      style="border-left: 3px solid ${activo ? '#074F69' : st.bar};"
      class="px-3.5 py-3 cursor-pointer transition border-b border-slate-100 ${activo ? 'bg-sky-50/80 shadow-inner' : 'bg-white hover:bg-slate-50/90'}">
      <div class="flex items-start justify-between gap-2">
        <div class="flex items-center gap-1.5 flex-wrap">
          <span class="font-mono text-xs font-bold text-slate-900">COT #${escHtml(r.Nro_Cotizacion)}</span>
          ${r.Es_Arrastre ? '<span class="px-1.5 py-0.5 rounded bg-indigo-50 border border-indigo-200 text-indigo-700 text-[10px] font-bold">Arrastre</span>' : ''}
          ${r.Es_Reasignada ? '<span class="px-1.5 py-0.5 rounded bg-amber-50 border border-amber-300 text-amber-800 text-[10px] font-bold">Reasignada</span>' : ''}
          ${r.Usuario_Creador ? `<span class="px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-600 text-[10px] font-semibold">${escHtml(r.Cotizador_Nombre || r.Usuario_Creador)}</span>` : ''}
        </div>
        <span class="text-sm font-bold tabular-nums ${activo ? 'text-brand-dark' : 'text-brand-teal'}">${fmtUSD(r.Monto_Cot_USD)}</span>
      </div>
      <p class="text-xs font-semibold text-slate-800 truncate mt-1">${escHtml(r.Cliente || 'SIN CLIENTE')}</p>
      <div class="flex items-center justify-between mt-1.5 text-[11px] text-slate-500">
        <span class="truncate pr-2">${escHtml((r.Fecha_Cotizacion || '').toString().slice(0, 16))} &middot; ${escHtml(r.Asesor || 'Sin asesor')}</span>
        <span class="whitespace-nowrap font-medium text-slate-400">${fmtInt(r.Items)} items</span>
      </div>
      ${r.Es_Reasignada && r.Asesor_Facturo ? `<div class="mt-1.5 text-[10.5px] font-semibold text-amber-900 bg-amber-50/90 border border-amber-200 rounded px-2 py-0.5 truncate">Cotizo: ${escHtml(r.Asesor || 'N/D')} &rarr; Facturo: ${escHtml(r.Asesor_Facturo)}</div>` : ''}
      <div class="flex items-center justify-between mt-2 gap-2">
        ${_badgeEstatusDoc(r.Estatus)}
        ${r.Nro_Pedido_Ref ? `<span class="text-[10.5px] font-mono font-semibold text-brand-teal bg-sky-50 px-1.5 py-0.5 rounded">Ped ${escHtml(r.Nro_Pedido_Ref)}</span>` : ''}
      </div>
    </div>`;
  }).join('') || '<div class="p-8 text-center text-xs text-slate-400">Sin cotizaciones para los filtros actuales.</div>';
}

async function cargarDocumentoCotizacion(nro) {
  cotSeleccionada = nro;
  renderListaCotizacionesDoc();
  const periodo = document.getElementById('f-periodo').value;
  const res = await fetch(`/api/detalle?periodo=${encodeURIComponent(periodo)}&tipo=cotizacion&nro=${encodeURIComponent(nro)}`);
  const data = await res.json();
  if (data.detail || data.error) {
    if (typeof mostrarToast === 'function') mostrarToast(data.detail || data.error, 'err');
    else if (typeof mostrarAlerta === 'function') mostrarAlerta(data.detail || data.error, true);
    return;
  }

  const d = data.resumen || {};
  const items = data.items || [];

  // Calcular margen ponderado y utilidad estimada a partir de las lineas
  let baseMgUsd = 0;
  let utilEstUsd = 0;
  let skusCriticos = 0;
  items.forEach(it => {
    const m = Number(it.Monto_Cotizado_Neto_USD || 0);
    if (it.Margen_Cotizado_Pct !== null && it.Margen_Cotizado_Pct !== undefined && !Number.isNaN(Number(it.Margen_Cotizado_Pct))) {
      const mg = Number(it.Margen_Cotizado_Pct);
      baseMgUsd += m;
      utilEstUsd += m * mg;
      if (mg * 100 < 30) skusCriticos += 1;
    }
  });
  const mgPonderadoPct = baseMgUsd > 0 ? (utilEstUsd / baseMgUsd * 100) : null;
  const mgColorCls = mgPonderadoPct === null ? 'text-slate-300' : (mgPonderadoPct >= 40 ? 'text-emerald-400' : (mgPonderadoPct >= 30 ? 'text-amber-300' : 'text-rose-400'));

  const tienePed = Boolean(d.pedidos_ref && String(d.pedidos_ref).trim() && String(d.pedidos_ref).toLowerCase() !== 'sin pedido');
  const tieneFac = Boolean(d.facturas_ref && String(d.facturas_ref).trim() && String(d.facturas_ref).toLowerCase() !== 'sin facturar');

  const resumenPlano = [
    `COTIZACION #${d.nro || nro} | ${_fmtEstatusDoc(d.estatus).label}`,
    `Cliente: ${d.cliente_nombre || 'SIN CLIENTE'} (RUC: ${d.cliente_ruc || 'N/D'})`,
    `Asesor: ${d.asesor || 'N/D'} (${d.zona || ''}) | Emision: ${(d.fecha_emision || '').toString().slice(0, 16)}`,
    `Items: ${items.length} | Total: ${fmtUSD(d.monto_total_usd)}` + (mgPonderadoPct !== null ? ` | Margen est.: ${mgPonderadoPct.toFixed(1)}% (${fmtUSD(utilEstUsd)})` : ''),
    `Pedido: ${tienePed ? d.pedidos_ref : 'Pendiente'} | Factura: ${tieneFac ? d.facturas_ref : 'Pendiente'}`
  ].join('\n');

  window._ultimoResumenCot = resumenPlano;

  document.getElementById('doc-placeholder').classList.add('hidden');
  const box = document.getElementById('doc-render');
  box.classList.remove('hidden');

  box.innerHTML = `<div class="p-6 space-y-5">
    <!-- Encabezado ejecutivo -->
    <div class="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-4">
      <div>
        <div class="flex items-center gap-2">
          <span class="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">Documento de Cotizacion &middot; Spring ERP</span>
          ${_badgeEstatusDoc(d.estatus)}
        </div>
        <h2 class="text-2xl font-bold font-mono tracking-tight text-slate-900 mt-1">COTIZACION #${escHtml(d.nro)}</h2>
        <p class="text-xs text-slate-500 mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1">
          <span>Creado por <strong class="text-slate-800">${escHtml(d.usuario_creador_label || d.usuario_creador || 'N/D')}</strong></span>
          <span class="text-slate-300">|</span>
          <span>Estado ERP: <strong class="text-slate-700">${escHtml(_fmtEstadoErp(d.estado))}</strong></span>
          <span class="text-slate-300">|</span>
          <span>Emision: <strong class="text-slate-700 tabular-nums">${escHtml((d.fecha_emision || '').toString().slice(0, 16))}</strong></span>
        </p>
      </div>
      <div class="flex items-center gap-2 no-print">
        <button type="button" onclick="_copiarResumenCotizacion(window._ultimoResumenCot)" class="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold transition">Copiar Resumen</button>
        <button type="button" onclick="window.print()" class="px-3.5 py-1.5 rounded-lg bg-brand-dark hover:bg-slate-800 text-white text-xs font-semibold transition">Imprimir / PDF</button>
      </div>
    </div>

    <!-- Ficha Cliente + Stepper de Trazabilidad -->
    <div class="grid grid-cols-1 lg:grid-cols-12 gap-4 text-xs">
      <div class="lg:col-span-5 bg-slate-50/70 rounded-xl p-4 border border-slate-200/90 space-y-1.5">
        <p class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Cliente y Responsable</p>
        <p class="text-sm font-bold text-slate-900 leading-snug">${escHtml(d.cliente_nombre || 'SIN CLIENTE')}</p>
        <div class="flex flex-wrap gap-x-3 gap-y-1 text-slate-600 pt-0.5">
          <span>RUC: <strong class="font-mono text-slate-800">${escHtml(d.cliente_ruc || 'N/D')}</strong></span>
          <span>Asesor: <strong class="text-slate-800">${escHtml(d.asesor || 'N/D')}</strong>${d.zona ? ` <span class="text-slate-400">(${escHtml(d.zona)})</span>` : ''}</span>
        </div>
      </div>

      <div class="lg:col-span-7 bg-slate-50/70 rounded-xl p-4 border border-slate-200/90">
        <p class="text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-2.5">Flujo de Trazabilidad del Documento</p>
        <div class="grid grid-cols-3 gap-2">
          <div class="rounded-lg bg-white border border-sky-200 p-2.5">
            <div class="flex items-center justify-between">
              <span class="text-[10px] font-bold uppercase text-brand-teal">1. Cotizado</span>
              <span class="w-2 h-2 rounded-full bg-brand-teal"></span>
            </div>
            <p class="font-mono font-bold text-slate-800 text-[11px] mt-1 truncate">#${escHtml(d.nro)}</p>
            <p class="text-[10px] text-slate-400 mt-0.5">${escHtml((d.fecha_emision || '').toString().slice(0, 10))}</p>
          </div>

          <div class="rounded-lg bg-white border ${tienePed ? 'border-sky-200' : 'border-slate-200 opacity-75'} p-2.5">
            <div class="flex items-center justify-between">
              <span class="text-[10px] font-bold uppercase ${tienePed ? 'text-brand-teal' : 'text-slate-400'}">2. Pedido</span>
              <span class="w-2 h-2 rounded-full ${tienePed ? 'bg-brand-teal' : 'bg-slate-300'}"></span>
            </div>
            <p class="font-mono font-bold ${tienePed ? 'text-slate-800' : 'text-slate-400'} text-[11px] mt-1 truncate">${escHtml(tienePed ? d.pedidos_ref : 'Pendiente')}</p>
            <p class="text-[10px] text-slate-400 mt-0.5">${tienePed ? 'Vinculado' : 'Sin generar'}</p>
          </div>

          <div class="rounded-lg bg-white border ${tieneFac ? 'border-emerald-200' : 'border-slate-200 opacity-75'} p-2.5">
            <div class="flex items-center justify-between">
              <span class="text-[10px] font-bold uppercase ${tieneFac ? 'text-emerald-700' : 'text-slate-400'}">3. Facturado</span>
              <span class="w-2 h-2 rounded-full ${tieneFac ? 'bg-emerald-600' : 'bg-slate-300'}"></span>
            </div>
            <p class="font-mono font-bold ${tieneFac ? 'text-emerald-700' : 'text-slate-400'} text-[11px] mt-1 truncate">${escHtml(tieneFac ? d.facturas_ref : 'Pendiente')}</p>
            <p class="text-[10px] text-slate-400 mt-0.5">${tieneFac ? 'Emitida' : 'Sin emitir'}</p>
          </div>
        </div>
      </div>
    </div>

    <!-- Tabla de Items -->
    <div class="overflow-x-auto border border-slate-200 rounded-xl thin-scroll">
      <table class="w-full text-xs text-left border-collapse">
        <thead class="bg-slate-900 text-slate-100">
          <tr>
            <th class="px-3 py-2.5 font-semibold w-10">#</th>
            <th class="px-3 py-2.5 font-semibold">Codigo / Repuesto</th>
            <th class="px-3 py-2.5 font-semibold">Alm.</th>
            <th class="px-3 py-2.5 text-right font-semibold">Cant.</th>
            <th class="px-3 py-2.5 text-right font-semibold">P. Cotiz.</th>
            <th class="px-3 py-2.5 text-right font-semibold">Total USD</th>
            <th class="px-3 py-2.5 text-right font-semibold">Margen</th>
            <th class="px-3 py-2.5 text-center font-semibold">Estatus</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-100 bg-white">${items.map((it, idx) => `<tr class="hover:bg-slate-50/80">
          <td class="px-3 py-2.5 text-slate-400 font-mono">${idx + 1}</td>
          <td class="px-3 py-2.5">
            <div class="font-mono font-bold text-slate-900">${escHtml(it.Codigo_Repuesto || '')}</div>
            <div class="text-[11px] text-slate-500 mt-0.5">${escHtml(it.Descripcion_Repuesto || '')}</div>
          </td>
          <td class="px-3 py-2.5"><span class="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 text-[10.5px] font-semibold">${escHtml(it.Almacen || '-')}</span></td>
          <td class="px-3 py-2.5 text-right font-semibold text-slate-800">${fmtInt(it.Cantidad_Cotizada)}</td>
          <td class="px-3 py-2.5 text-right text-slate-600 whitespace-nowrap">${fmtUSD(it.Precio_Cotizado_Unit_USD)}</td>
          <td class="px-3 py-2.5 text-right font-bold text-slate-900 whitespace-nowrap">${fmtUSD(it.Monto_Cotizado_Neto_USD)}</td>
          <td class="px-3 py-2.5 text-right">${_badgeMargenSku(it.Margen_Cotizado_Pct)}</td>
          <td class="px-3 py-2.5 text-center">${_badgeEstatusDoc(it.Estatus_Embudo)}</td>
        </tr>`).join('')}</tbody>
      </table>
    </div>

    <!-- Pie Financiero: Resumen de Pricing + Totales -->
    <div class="flex flex-col md:flex-row items-stretch md:items-end justify-between gap-4 pt-1">
      <div class="bg-slate-50 rounded-xl border border-slate-200 p-4 flex-1 max-w-md space-y-2 text-xs">
        <p class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Diagnostico de Pricing</p>
        <div class="grid grid-cols-2 gap-3">
          <div>
            <p class="text-[11px] text-slate-500">Margen Ponderado</p>
            <p class="text-base font-bold ${mgPonderadoPct === null ? 'text-slate-400' : (mgPonderadoPct >= 40 ? 'text-emerald-700' : (mgPonderadoPct >= 30 ? 'text-amber-700' : 'text-rose-700'))}">
              ${mgPonderadoPct !== null ? mgPonderadoPct.toFixed(1) + '%' : 'N/D'}
            </p>
          </div>
          <div>
            <p class="text-[11px] text-slate-500">Utilidad Bruta Est.</p>
            <p class="text-base font-bold text-slate-900">${mgPonderadoPct !== null ? fmtUSD(utilEstUsd) : 'N/D'}</p>
          </div>
        </div>
        <p class="text-[11px] text-slate-500 pt-1 border-t border-slate-200/80">
          ${skusCriticos > 0 ? `<span class="text-rose-700 font-semibold">${skusCriticos} item(s) con margen menor a 30%.</span>` : 'Todos los items mantienen margen saludable (>= 30%).'}
        </p>
      </div>

      <div class="bg-slate-900 text-white rounded-xl p-4 w-full md:w-80 space-y-1.5 text-xs shadow-lg">
        <div class="flex justify-between text-slate-300">
          <span>Bruto (${items.length} items)</span>
          <span class="font-medium">${fmtUSD(d.monto_bruto_usd)}</span>
        </div>
        <div class="flex justify-between text-amber-300">
          <span>Descuentos</span>
          <span class="font-medium">-${fmtUSD(d.monto_descuento_usd)}</span>
        </div>
        ${mgPonderadoPct !== null ? `<div class="flex justify-between text-slate-300">
          <span>Margen estimado</span>
          <span class="font-bold ${mgColorCls}">${mgPonderadoPct.toFixed(1)}%</span>
        </div>` : ''}
        <div class="flex justify-between items-baseline border-t border-slate-700 pt-2.5 mt-1">
          <span class="text-xs font-bold tracking-wider uppercase text-slate-300">Total Neto</span>
          <span class="text-lg font-bold text-emerald-400">${fmtUSD(d.monto_total_usd)}</span>
        </div>
      </div>
    </div>
  </div>`;
}

// Navegacion con flechas arriba/abajo cuando la vista de Cotizaciones esta activa
if (!window._vcKeyNavBound) {
  window._vcKeyNavBound = true;
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    const tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : '';
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    const sec = document.getElementById('vc-lista-cards');
    if (!sec || sec.offsetParent === null || !_vcListaFiltrada.length) return;
    const idx = _vcListaFiltrada.findIndex(r => r.Nro_Cotizacion === cotSeleccionada);
    const nextIdx = e.key === 'ArrowDown'
      ? Math.min(_vcListaFiltrada.length - 1, idx + 1)
      : Math.max(0, idx <= 0 ? 0 : idx - 1);
    if (nextIdx !== idx && _vcListaFiltrada[nextIdx]) {
      e.preventDefault();
      cargarDocumentoCotizacion(_vcListaFiltrada[nextIdx].Nro_Cotizacion);
    }
  });
}
