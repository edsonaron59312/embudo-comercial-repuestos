let _vcListaFiltrada = [];
let _vcPageActual = 1;
let _vcTotalFiltrado = 0;
let _vcTotalPages = 1;
let _vcAbortCtrl = null;
let _vcDebounceTimer = null;
let _vcSoloReasignadas = false;
window._vcGrupoEstatusActivo = '';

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
  return `<span class="inline-flex items-center px-2 py-0.5 rounded-md border text-[10.5px] font-bold tracking-wide whitespace-nowrap ${cfg.pill}">${escHtml(cfg.label)}</span>`;
}

function _badgeResultadoConciliacion(rawRes, rawOrig) {
  const s = String(rawRes || '').trim().toUpperCase();
  const esAg = String(rawOrig || '').trim().toUpperCase().startsWith('AGREGADO');
  if (s === 'VENDIDO TOTAL') {
    return '<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-emerald-50 text-emerald-700 border-emerald-200 text-[10px] font-bold whitespace-nowrap">Vendido 100%</span>';
  }
  if (s === 'AGREGADO EN FACTURA') {
    return '<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-teal-50 text-teal-800 border-teal-200 text-[10px] font-bold whitespace-nowrap">+ Agregado en Fact.</span>';
  }
  if (s === 'AGREGADO EN PEDIDO' || esAg) {
    return '<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-indigo-50 text-indigo-700 border-indigo-200 text-[10px] font-bold whitespace-nowrap">+ Agregado en Ped.</span>';
  }
  if (s === 'FACTURADO PARCIAL') {
    return '<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-amber-50 text-amber-800 border-amber-200 text-[10px] font-bold whitespace-nowrap">Facturado Parcial</span>';
  }
  if (s === 'CON NOTA CREDITO') {
    return '<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-amber-50 text-rose-700 border-rose-200 text-[10px] font-bold whitespace-nowrap">Con Nota Credito</span>';
  }
  if (s === 'DEVUELTO TOTAL (NC)') {
    return '<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-rose-50 text-rose-700 border-rose-200 text-[10px] font-bold whitespace-nowrap">Devuelto Total (NC)</span>';
  }
  if (s === 'QUITADO / NO VENDIDO') {
    return '<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-rose-50 text-rose-700 border-rose-200 text-[10px] font-bold whitespace-nowrap">Quitado / No vendido</span>';
  }
  if (s === 'EN PEDIDO (PEND. FACT.)') {
    return '<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-sky-50 text-sky-800 border-sky-200 text-[10px] font-bold whitespace-nowrap">En Pedido (Pend. Fact.)</span>';
  }
  if (s === 'NO VENDIDO (VENCIDA)') {
    return '<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-amber-50 text-amber-800 border-amber-200 text-[10px] font-bold whitespace-nowrap">No vendido (Vencida)</span>';
  }
  if (s === 'ANULADO EN COTIZACION') {
    return '<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-rose-50 text-rose-700 border-rose-200 text-[10px] font-bold whitespace-nowrap">Anulado</span>';
  }
  return '<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-slate-100 text-slate-600 border-slate-200 text-[10px] font-bold whitespace-nowrap">Vigente (Sin pedido)</span>';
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

function _actualizarEstilosPillsCotizaciones() {
  const activo = String(window._vcGrupoEstatusActivo || '');
  document.querySelectorAll('#vc-pills-bar .vc-pill').forEach(btn => {
    const val = btn.getAttribute('data-vc-pill') || '';
    const isAct = val === activo;
    if (isAct) {
      btn.className = 'vc-pill px-2.5 py-1 rounded-lg text-[11px] font-bold border transition bg-slate-900 text-white border-slate-900 shadow-xs cursor-pointer';
    } else {
      let extra = 'bg-white text-slate-700 border-slate-200 hover:bg-slate-50';
      if (val === 'reasignadas') extra = 'bg-white text-amber-800 border-amber-200 hover:bg-amber-50';
      else if (val === 'arrastre') extra = 'bg-white text-indigo-700 border-indigo-200 hover:bg-indigo-50';
      else if (val === 'facturadas') extra = 'bg-white text-emerald-700 border-slate-200 hover:bg-emerald-50';
      else if (val === 'anuladas') extra = 'bg-white text-rose-700 border-slate-200 hover:bg-rose-50';
      btn.className = `vc-pill px-2.5 py-1 rounded-lg text-[11px] font-semibold border transition cursor-pointer ${extra}`;
    }
  });
}

function seleccionarGrupoCotizaciones(grupo) {
  window._vcGrupoEstatusActivo = String(grupo || '');
  _vcSoloReasignadas = (window._vcGrupoEstatusActivo === 'reasignadas');
  _actualizarEstilosPillsCotizaciones();
  cargarListadoCotizacionesServidor(true);
}

function toggleFiltroReasignadas() {
  seleccionarGrupoCotizaciones(window._vcGrupoEstatusActivo === 'reasignadas' ? '' : 'reasignadas');
}

function buscarCotizacionesDebounced() {
  const inp = document.getElementById('vc-buscar');
  const btnClr = document.getElementById('vc-btn-clear-search');
  if (btnClr && inp) btnClr.classList.toggle('hidden', !inp.value.trim());
  if (_vcDebounceTimer) clearTimeout(_vcDebounceTimer);
  _vcDebounceTimer = setTimeout(() => {
    cargarListadoCotizacionesServidor(true);
  }, 220);
}

function limpiarBusquedaCotizaciones() {
  const inp = document.getElementById('vc-buscar');
  if (inp) inp.value = '';
  const btnClr = document.getElementById('vc-btn-clear-search');
  if (btnClr) btnClr.classList.add('hidden');
  cargarListadoCotizacionesServidor(true);
}

function irAPaginaCotizaciones(page) {
  const target = Math.max(1, Math.min(_vcTotalPages, Number(page) || 1));
  if (target === _vcPageActual) return;
  _vcPageActual = target;
  cargarListadoCotizacionesServidor(false);
}

function renderListaCotizacionesDoc(resetPage = false) {
  const sec = document.getElementById('vista-cotizaciones');
  if (!sec || sec.classList.contains('hidden')) return;
  return cargarListadoCotizacionesServidor(resetPage);
}

async function cargarListadoCotizacionesServidor(resetPage = false) {
  const tbody = document.getElementById('vc-lista-cards');
  if (!tbody) return;
  if (resetPage) _vcPageActual = 1;

  if (_vcAbortCtrl) _vcAbortCtrl.abort();
  _vcAbortCtrl = new AbortController();

  const qs = typeof obtenerFiltrosQuery === 'function' ? obtenerFiltrosQuery() : new URLSearchParams();
  const qVal = (document.getElementById('vc-buscar')?.value || '').trim();
  const estVal = document.getElementById('vc-estatus')?.value || '';
  const ordVal = document.getElementById('vc-orden')?.value || 'fecha_desc';
  const pageSizeVal = document.getElementById('vc-page-size')?.value || '100';
  const btnClr = document.getElementById('vc-btn-clear-search');
  if (btnClr) btnClr.classList.toggle('hidden', !qVal);

  qs.set('grupo_estatus', window._vcGrupoEstatusActivo || '');
  qs.set('estatus', estVal);
  qs.set('q', qVal);
  qs.set('solo_reasignadas', _vcSoloReasignadas ? '1' : '0');
  qs.set('orden', ordVal);
  qs.set('page', String(_vcPageActual));
  qs.set('page_size', String(pageSizeVal));

  _actualizarEstilosPillsCotizaciones();
  tbody.innerHTML = '<tr><td colspan="10" class="px-4 py-10 text-center text-slate-400 text-xs">Cargando cotizaciones...</td></tr>';

  let data;
  try {
    const res = await fetch('/api/cotizaciones_listado?' + qs.toString(), { signal: _vcAbortCtrl.signal });
    data = await res.json();
    if (!res.ok || data.detail || data.error) {
      throw new Error(data.detail || data.error || `HTTP ${res.status}`);
    }
  } catch (err) {
    if (err && err.name === 'AbortError') return;
    tbody.innerHTML = `<tr><td colspan="10" class="px-4 py-8 text-center text-rose-600 text-xs font-semibold">Error cargando cotizaciones: ${escHtml(err.message || err)}</td></tr>`;
    return;
  }

  _vcPageActual = Number(data.page || 1);
  _vcTotalFiltrado = Number(data.total_filtrado || 0);
  _vcTotalPages = Number(data.total_pages || 1);
  _vcListaFiltrada = Array.isArray(data.items) ? data.items : [];

  const conteos = data.conteos_chips || {};
  document.querySelectorAll('#vc-pills-bar [data-pill-cnt]').forEach(sp => {
    const k = sp.getAttribute('data-pill-cnt');
    sp.textContent = fmtInt(conteos[k] || 0);
  });

  const elCntList = document.getElementById('vc-count-list');
  if (elCntList) elCntList.textContent = fmtInt(_vcTotalFiltrado);

  const resFilt = data.resumen_filtrado || {};
  const elResFilt = document.getElementById('vc-resumen-filtrado');
  if (elResFilt) {
    elResFilt.textContent = _vcTotalFiltrado > 0
      ? `Total: ${fmtUSD(resFilt.monto_cot_usd)}  |  Facturado: ${fmtUSD(resFilt.monto_fac_usd)} (${Number(resFilt.conv_usd_pct || 0).toFixed(1)}%)`
      : 'Sin coincidencias';
  }

  _pintarTablaCotizaciones();
  _pintarPaginacionCotizaciones(Number(data.page_size || 100));
  _actualizarBotonesNavDrawer();
}

function _pintarTablaCotizaciones() {
  const tbody = document.getElementById('vc-lista-cards');
  if (!tbody) return;
  if (!_vcListaFiltrada.length) {
    tbody.innerHTML = '<tr><td colspan="10" class="px-4 py-12 text-center text-slate-400 text-xs">Sin cotizaciones para los filtros actuales.</td></tr>';
    return;
  }

  tbody.innerHTML = _vcListaFiltrada.map(r => {
    const activo = cotSeleccionada === r.Nro_Cotizacion;
    const pedRef = String(r.Nro_Pedido_Ref || '').trim();
    const facRef = String(r.Nro_Factura_Ref || '').trim();
    const cotizador = String(r.Cotizador_Nombre || r.Usuario_Creador || '-').trim();
    const fechaTxt = String(r.Fecha_Cotizacion || '').slice(0, 16);

    return `<tr data-cot-nro="${escHtml(r.Nro_Cotizacion)}" onclick="cargarDocumentoCotizacion('${escHtml(r.Nro_Cotizacion)}')"
      class="cursor-pointer transition-colors ${activo ? 'bg-sky-50/90 ring-1 ring-inset ring-sky-300' : 'hover:bg-slate-50/90'}">
      <td class="px-3.5 py-2.5 whitespace-nowrap">
        <div class="flex items-center gap-1.5 flex-wrap">
          <span class="font-mono font-bold text-slate-900">COT #${escHtml(r.Nro_Cotizacion)}</span>
          ${r.Es_Arrastre ? '<span class="px-1.5 py-0.5 rounded bg-indigo-50 border border-indigo-200 text-indigo-700 text-[10px] font-bold">Arrastre</span>' : ''}
          ${r.Es_Reasignada ? '<span class="px-1.5 py-0.5 rounded bg-amber-50 border border-amber-300 text-amber-800 text-[10px] font-bold">Reasignada</span>' : ''}
        </div>
      </td>
      <td class="px-3 py-2.5 whitespace-nowrap text-slate-600 tabular-nums">${escHtml(fechaTxt || '-')}</td>
      <td class="px-3 py-2.5 max-w-[270px]">
        <div class="font-semibold text-slate-900 truncate" title="${escHtml(r.Cliente || 'SIN CLIENTE')}">${escHtml(r.Cliente || 'SIN CLIENTE')}</div>
        <div class="text-[11px] text-slate-400 font-mono">${escHtml(r.Cliente_RUC || 'Sin RUC')}</div>
      </td>
      <td class="px-3 py-2.5 whitespace-nowrap">
        <div class="font-medium text-slate-800">${escHtml(r.Asesor || 'Sin asesor')}</div>
        <div class="text-[10.5px] text-slate-400">${escHtml(r.Zona || '')}${r.Ubi ? ` &middot; ${escHtml(r.Ubi)}` : ''}</div>
        ${r.Es_Reasignada && r.Asesor_Facturo ? `<div class="text-[10px] font-semibold text-amber-800 mt-0.5">&rarr; Facturo: ${escHtml(r.Asesor_Facturo)}</div>` : ''}
      </td>
      <td class="px-3 py-2.5 whitespace-nowrap text-slate-600">${escHtml(cotizador)}</td>
      <td class="px-3 py-2.5 text-center whitespace-nowrap">
        <span class="inline-flex items-center justify-center px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 font-bold text-[11px] tabular-nums">${fmtInt(r.Items)}</span>
      </td>
      <td class="px-3 py-2.5 text-right whitespace-nowrap font-bold tabular-nums ${activo ? 'text-brand-dark' : 'text-slate-900'}">
        ${fmtUSD(r.Monto_Cot_USD)}
        ${Number(r.Monto_Facturado_USD || 0) > 0 ? `<div class="text-[10px] font-semibold text-emerald-700">Fac: ${fmtUSD(r.Monto_Facturado_USD)}</div>` : ''}
      </td>
      <td class="px-3 py-2.5 whitespace-nowrap">
        <div class="flex flex-col gap-0.5">
          ${pedRef ? `<span class="font-mono text-[10.5px] font-semibold text-sky-800">Ped: ${escHtml(pedRef)}</span>` : '<span class="text-[10.5px] text-slate-400">Sin pedido</span>'}
          ${facRef ? `<span class="font-mono text-[10.5px] font-semibold text-emerald-700">Fac: ${escHtml(facRef)}</span>` : ''}
        </div>
      </td>
      <td class="px-3 py-2.5 text-center whitespace-nowrap">${_badgeEstatusDoc(r.Estatus)}</td>
      <td class="px-3 py-2.5 text-center whitespace-nowrap sticky-col-r ${activo ? 'bg-sky-50' : 'bg-white'}">
        <button type="button" onclick="event.stopPropagation(); cargarDocumentoCotizacion('${escHtml(r.Nro_Cotizacion)}')"
          class="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-sky-200 bg-sky-50 hover:bg-brand-teal hover:text-white hover:border-brand-teal text-brand-dark text-[11px] font-bold transition">
          <span>Ver items</span>
        </button>
      </td>
    </tr>`;
  }).join('');
}

function _pintarPaginacionCotizaciones(pageSize) {
  const info = document.getElementById('vc-pag-info');
  const ctrl = document.getElementById('vc-pag-controles');
  if (!info || !ctrl) return;

  if (_vcTotalFiltrado === 0) {
    info.textContent = 'Mostrando 0 de 0 cotizaciones';
    ctrl.innerHTML = '';
    return;
  }

  const start = (_vcPageActual - 1) * pageSize + 1;
  const end = Math.min(_vcTotalFiltrado, _vcPageActual * pageSize);
  info.textContent = `Mostrando ${fmtInt(start)}-${fmtInt(end)} de ${fmtInt(_vcTotalFiltrado)} cotizaciones (Pagina ${fmtInt(_vcPageActual)} de ${fmtInt(_vcTotalPages)})`;

  const btns = [];
  const mkBtn = (label, page, disabled, active = false) => {
    const cls = active
      ? 'px-2.5 py-1 rounded-md bg-slate-900 text-white font-bold'
      : 'px-2.5 py-1 rounded-md border border-slate-300 bg-white hover:bg-slate-100 text-slate-700 font-semibold disabled:opacity-40 disabled:pointer-events-none';
    return `<button type="button" ${disabled ? 'disabled' : ''} onclick="irAPaginaCotizaciones(${page})" class="${cls}">${label}</button>`;
  };

  btns.push(mkBtn('Inicio', 1, _vcPageActual <= 1));
  btns.push(mkBtn('Anterior', _vcPageActual - 1, _vcPageActual <= 1));

  const winStart = Math.max(1, _vcPageActual - 2);
  const winEnd = Math.min(_vcTotalPages, winStart + 4);
  for (let p = winStart; p <= winEnd; p++) {
    btns.push(mkBtn(String(p), p, false, p === _vcPageActual));
  }

  btns.push(mkBtn('Siguiente', _vcPageActual + 1, _vcPageActual >= _vcTotalPages));
  btns.push(mkBtn('Final', _vcTotalPages, _vcPageActual >= _vcTotalPages));
  ctrl.innerHTML = btns.join('');
}

function _abrirDrawerCotizacionUI(nro) {
  const bd = document.getElementById('vc-drawer-backdrop');
  const pn = document.getElementById('vc-drawer-panel');
  const ttl = document.getElementById('vc-drawer-title');
  if (bd) bd.classList.remove('hidden');
  if (pn) pn.classList.remove('hidden');
  if (ttl) ttl.textContent = `COT #${nro}`;
  document.body.classList.add('overflow-hidden');
  _actualizarBotonesNavDrawer();
}

function cerrarDetalleCotizacion() {
  const bd = document.getElementById('vc-drawer-backdrop');
  const pn = document.getElementById('vc-drawer-panel');
  if (bd) bd.classList.add('hidden');
  if (pn) pn.classList.add('hidden');
  document.body.classList.remove('overflow-hidden');
  cotSeleccionada = null;
  _pintarTablaCotizaciones();
}

function _actualizarBotonesNavDrawer() {
  const idx = _vcListaFiltrada.findIndex(r => r.Nro_Cotizacion === cotSeleccionada);
  const pos = document.getElementById('vc-nav-pos');
  const prevBtn = document.getElementById('vc-btn-prev');
  const nextBtn = document.getElementById('vc-btn-next');
  if (pos) {
    pos.textContent = idx >= 0 ? `(${idx + 1} de ${_vcListaFiltrada.length} en pagina)` : '';
  }
  if (prevBtn) prevBtn.disabled = idx <= 0;
  if (nextBtn) nextBtn.disabled = idx < 0 || idx >= _vcListaFiltrada.length - 1;
}

function navegarCotizacionLista(delta) {
  if (!_vcListaFiltrada.length) return;
  const idx = _vcListaFiltrada.findIndex(r => r.Nro_Cotizacion === cotSeleccionada);
  const nextIdx = idx < 0 ? 0 : Math.max(0, Math.min(_vcListaFiltrada.length - 1, idx + delta));
  if (nextIdx !== idx && _vcListaFiltrada[nextIdx]) {
    cargarDocumentoCotizacion(_vcListaFiltrada[nextIdx].Nro_Cotizacion);
  }
}

function _filtrarItemsDrawerCotizacion(val) {
  const q = String(val || '').trim().toLowerCase();
  document.querySelectorAll('#vc-doc-items-tbody tr[data-item-search]').forEach(tr => {
    const txt = tr.getAttribute('data-item-search') || '';
    tr.classList.toggle('hidden', Boolean(q && !txt.includes(q)));
  });
}

function _asegurarEstiloImpresionDrawer() {
  if (document.getElementById('vc-print-style')) return;
  const st = document.createElement('style');
  st.id = 'vc-print-style';
  st.textContent = `
    @media print {
      body.overflow-hidden > *:not(#app-shell),
      body.overflow-hidden #sidebar,
      body.overflow-hidden header,
      body.overflow-hidden #cot-kpis-bar,
      body.overflow-hidden #cot-panel-lista,
      body.overflow-hidden #vc-drawer-backdrop { display: none !important; }
      body.overflow-hidden #vc-drawer-panel {
        position: static !important;
        max-width: 100% !important;
        width: 100% !important;
        border: 0 !important;
        box-shadow: none !important;
      }
    }
  `;
  document.head.appendChild(st);
}

async function cargarDocumentoCotizacion(nro) {
  cotSeleccionada = nro;
  _pintarTablaCotizaciones();
  _abrirDrawerCotizacionUI(nro);
  _asegurarEstiloImpresionDrawer();

  const ph = document.getElementById('doc-placeholder');
  const box = document.getElementById('doc-render');
  if (ph) ph.classList.add('hidden');
  if (box) {
    box.classList.remove('hidden');
    box.innerHTML = '<div class="p-12 text-center text-xs text-slate-400">Cargando detalle e items de la cotizacion...</div>';
  }

  const periodo = document.getElementById('f-periodo').value;
  const res = await fetch(`/api/detalle?periodo=${encodeURIComponent(periodo)}&tipo=cotizacion&nro=${encodeURIComponent(nro)}`);
  const data = await res.json();
  if (data.detail || data.error) {
    if (typeof mostrarToast === 'function') mostrarToast(data.detail || data.error, 'err');
    else if (typeof mostrarAlerta === 'function') mostrarAlerta(data.detail || data.error, true);
    if (box) box.innerHTML = `<div class="p-10 text-center text-xs text-rose-600 font-semibold">${escHtml(data.detail || data.error)}</div>`;
    return;
  }

  const d = data.resumen || {};
  const itemsRaw = data.items || [];
  const itemsConc = Array.isArray(data.items_conciliados) && data.items_conciliados.length ? data.items_conciliados : null;
  const resConc = data.resumen_conciliacion || null;
  const mostrarStock = Boolean(data.tiene_stock);

  let baseMgUsd = 0;
  let utilEstUsd = 0;
  let skusCriticos = 0;
  let tieneAlgunMargen = false;
  itemsRaw.forEach(it => {
    const m = Number(it.Monto_Cotizado_Neto_USD || 0);
    if (it.Margen_Cotizado_Pct !== null && it.Margen_Cotizado_Pct !== undefined && !Number.isNaN(Number(it.Margen_Cotizado_Pct))) {
      tieneAlgunMargen = true;
      const mg = Number(it.Margen_Cotizado_Pct);
      baseMgUsd += m;
      utilEstUsd += m * mg;
      if (mg * 100 < 30) skusCriticos += 1;
    }
  });
  if (!tieneAlgunMargen && itemsConc) {
    itemsConc.forEach(it => {
      if (it.Margen_Cot_Pct !== null && it.Margen_Cot_Pct !== undefined && !Number.isNaN(Number(it.Margen_Cot_Pct))) {
        tieneAlgunMargen = true;
      }
    });
  }
  const mgPonderadoPct = (tieneAlgunMargen && baseMgUsd > 0) ? (utilEstUsd / baseMgUsd * 100) : null;
  const mgColorCls = mgPonderadoPct === null ? 'text-slate-300' : (mgPonderadoPct >= 40 ? 'text-emerald-400' : (mgPonderadoPct >= 30 ? 'text-amber-300' : 'text-rose-400'));

  const pedRefs = String(d.pedidos_ref || '').split(',').map(s => s.trim()).filter(s => s && s.toLowerCase() !== 'sin pedido');
  const facRefs = String(d.facturas_ref || '').split(',').map(s => s.trim()).filter(s => s && s.toLowerCase() !== 'sin facturar');
  const tienePed = pedRefs.length > 0;
  const tieneFac = facRefs.length > 0;

  const resumenPlano = [
    `COTIZACION #${d.nro || nro} | ${_fmtEstatusDoc(d.estatus).label}`,
    `Cliente: ${d.cliente_nombre || 'SIN CLIENTE'} (RUC: ${d.cliente_ruc || 'N/D'})`,
    `Asesor: ${d.asesor || 'N/D'} (${d.zona || ''}) | Emision: ${(d.fecha_emision || '').toString().slice(0, 16)}`,
    `Items Cotizados: ${itemsRaw.length} | Total Cotizado: ${fmtUSD(d.monto_total_usd)}` + (resConc ? ` | Facturado Neto: ${fmtUSD(resConc.monto_facturado_neto_usd)} | No Vendido: ${fmtUSD(resConc.monto_no_vendido_usd)}` : ''),
    `Pedido: ${tienePed ? pedRefs.join(', ') : 'Pendiente'} | Factura: ${tieneFac ? facRefs.join(', ') : 'Pendiente'}`
  ].join('\n');
  window._ultimoResumenCot = resumenPlano;

  const chipsConciliacionHtml = resConc ? `
    <div class="flex flex-wrap items-center gap-1.5 text-[11px]">
      <span class="px-2 py-0.5 rounded-md bg-emerald-50 border border-emerald-200 text-emerald-800 font-bold">Vendidos 100%: ${fmtInt(resConc.vendidos_total)}</span>
      ${resConc.facturados_parcial > 0 ? `<span class="px-2 py-0.5 rounded-md bg-amber-50 border border-amber-200 text-amber-800 font-bold">Parciales: ${fmtInt(resConc.facturados_parcial)}</span>` : ''}
      ${resConc.quitados_no_vendidos > 0 ? `<span class="px-2 py-0.5 rounded-md bg-rose-50 border border-rose-200 text-rose-700 font-bold">Quitados / No vendidos: ${fmtInt(resConc.quitados_no_vendidos)} (${fmtUSD(resConc.monto_no_vendido_usd)})</span>` : ''}
      ${resConc.agregados_en_pedido_fac > 0 ? `<span class="px-2 py-0.5 rounded-md bg-teal-50 border border-teal-200 text-teal-800 font-bold">+ Agregados en Ped/Fact: ${fmtInt(resConc.agregados_en_pedido_fac)}</span>` : ''}
    </div>` : '';

  const listaRender = itemsConc || itemsRaw;

  box.innerHTML = `<div class="p-6 space-y-5">
    <!-- Encabezado ejecutivo -->
    <div class="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200 pb-4">
      <div>
        <div class="flex items-center gap-2 flex-wrap">
          <span class="text-[10.5px] font-bold uppercase tracking-wider text-slate-400">Documento de Cotizacion &middot; Spring ERP</span>
          ${_badgeEstatusDoc(d.estatus)}
          ${d.numero_documento ? `<span class="px-2 py-0.5 rounded bg-slate-100 text-slate-600 font-mono text-[10.5px] font-semibold">Doc ${escHtml(d.numero_documento)}</span>` : ''}
        </div>
        <h2 class="text-2xl font-bold font-mono tracking-tight text-slate-900 mt-1">COTIZACION #${escHtml(d.nro)}</h2>
        <p class="text-xs text-slate-500 mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1">
          <span>Creado por <strong class="text-slate-800">${escHtml(d.usuario_creador_label || d.usuario_creador || 'N/D')}</strong></span>
          <span class="text-slate-300">|</span>
          <span>Estado ERP: <strong class="text-slate-700">${escHtml(_fmtEstadoErp(d.estado))}</strong></span>
          <span class="text-slate-300">|</span>
          <span>Emision: <strong class="text-slate-700 tabular-nums">${escHtml((d.fecha_emision || '').toString().slice(0, 16))}</strong></span>
          ${d.fecha_vencimiento ? `<span class="text-slate-300">|</span><span>Vence: <strong class="text-slate-700 tabular-nums">${escHtml(String(d.fecha_vencimiento).slice(0, 10))}</strong></span>` : ''}
        </p>
      </div>
      <div class="no-print">
        <button type="button" onclick="window.descargarCotizacionesExcelCompleto && window.descargarCotizacionesExcelCompleto({ source: 'cotizaciones', qOverride: '${escHtml(d.nro)}' })" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-emerald-600/30 bg-emerald-50 hover:bg-emerald-600 hover:text-white text-emerald-800 text-xs font-bold transition">
          <span>Excel de esta Cotizacion</span>
        </button>
      </div>
    </div>

    <!-- Ficha Cliente + Stepper de Trazabilidad clicable -->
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
            ${tienePed
              ? `<div class="mt-1 flex flex-wrap gap-1">${pedRefs.map(p => `<button type="button" onclick="abrirDetalleDocumento('pedido', '${escHtml(p)}')" class="font-mono font-bold text-sky-800 hover:text-brand-dark hover:underline text-[11px] text-left">#${escHtml(p)}</button>`).join('')}</div>`
              : '<p class="font-mono font-bold text-slate-400 text-[11px] mt-1">Pendiente</p>'
            }
            <p class="text-[10px] text-slate-400 mt-0.5">${tienePed ? 'Clic para ver pedido' : 'Sin generar'}</p>
          </div>

          <div class="rounded-lg bg-white border ${tieneFac ? 'border-emerald-200' : 'border-slate-200 opacity-75'} p-2.5">
            <div class="flex items-center justify-between">
              <span class="text-[10px] font-bold uppercase ${tieneFac ? 'text-emerald-700' : 'text-slate-400'}">3. Facturado</span>
              <span class="w-2 h-2 rounded-full ${tieneFac ? 'bg-emerald-600' : 'bg-slate-300'}"></span>
            </div>
            ${tieneFac
              ? `<div class="mt-1 flex flex-wrap gap-1">${facRefs.map(f => `<button type="button" onclick="typeof descargarFacturaPDF==='function' && descargarFacturaPDF('${escHtml(f)}', 0)" class="font-mono font-bold text-emerald-700 hover:underline text-[11px] text-left">${escHtml(f)}</button>`).join('')}</div>`
              : '<p class="font-mono font-bold text-slate-400 text-[11px] mt-1">Pendiente</p>'
            }
            <p class="text-[10px] text-slate-400 mt-0.5">${tieneFac ? 'Clic para ver PDF' : 'Sin emitir'}</p>
          </div>
        </div>
      </div>
    </div>

    <!-- Barra de filtro rapido de items y resumen de conciliacion -->
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div class="space-y-1">
        <div class="text-xs font-bold text-slate-800">Conciliacion de Repuestos: Cotizado vs Vendido / No Vendido (${fmtInt(listaRender.length)} lineas)</div>
        ${chipsConciliacionHtml}
      </div>
      ${listaRender.length > 5 ? `<input id="vc-item-filter" type="text" oninput="_filtrarItemsDrawerCotizacion(this.value)" placeholder="Filtrar SKU, descripcion o estado..." class="border border-slate-300 rounded-lg px-3 py-1 text-xs w-full sm:w-64 bg-white" />` : ''}
    </div>

    <!-- Tabla de Items Conciliados -->
    <div class="overflow-x-auto border border-slate-200 rounded-xl thin-scroll">
      <table class="w-full text-xs text-left border-collapse">
        <thead class="bg-slate-900 text-slate-100">
          <tr>
            <th class="px-2.5 py-2.5 font-semibold w-8">#</th>
            <th class="px-3 py-2.5 font-semibold">Codigo / Repuesto</th>
            <th class="px-2 py-2.5 font-semibold">Alm.</th>
            ${mostrarStock ? '<th class="px-2 py-2.5 text-right font-semibold">Stock</th>' : ''}
            <th class="px-2.5 py-2.5 text-right font-semibold">Cotizado</th>
            <th class="px-2.5 py-2.5 text-right font-semibold">Vendido Neto</th>
            <th class="px-2.5 py-2.5 text-right font-semibold">No Vendido</th>
            ${tieneAlgunMargen ? '<th class="px-2 py-2.5 text-right font-semibold">Margen</th>' : ''}
            <th class="px-2.5 py-2.5 text-center font-semibold">Resultado Item</th>
          </tr>
        </thead>
        <tbody id="vc-doc-items-tbody" class="divide-y divide-slate-100 bg-white">${itemsConc ? itemsConc.map((it, idx) => {
          const esAgregado = String(it.Origen_Item || '').toUpperCase().startsWith('AGREGADO');
          const esQuitado = String(it.Resultado_Item || '').toUpperCase() === 'QUITADO / NO VENDIDO';
          const searchAttr = `${it.Codigo_Repuesto || ''} ${it.Descripcion_Repuesto || ''} ${it.Almacen || ''} ${it.Resultado_Item || ''}`.toLowerCase();
          const cantCot = Number(it.Cant_Cotizada || 0);
          const mCot = Number(it.Monto_Cotizado_USD || 0);
          const pCot = Number(it.Precio_Unit_Cot_USD || 0);
          const cantVend = Number(it.Cant_Vendida_Neta || 0);
          const cantPed = Number(it.Cant_Pedida || 0);
          const mVend = Number(it.Monto_Facturado_Neto_USD || 0);
          const mNoVend = Number(it.Monto_No_Vendido_USD || 0);
          const cantNoVend = Number(it.Cant_No_Vendida || 0);
          return `<tr data-item-search="${escHtml(searchAttr)}" class="hover:bg-slate-50/80 ${esQuitado ? 'bg-rose-50/35' : (esAgregado ? 'bg-teal-50/35' : '')}">
            <td class="px-2.5 py-2.5 text-slate-400 font-mono">${idx + 1}</td>
            <td class="px-3 py-2.5">
              <div class="flex items-center gap-1.5 flex-wrap">
                <span class="font-mono font-bold text-slate-900">${escHtml(it.Codigo_Repuesto || '')}</span>
                ${esAgregado ? '<span class="px-1.5 py-0.2 rounded bg-teal-100 text-teal-800 text-[9.5px] font-bold">No estaba en cotiz.</span>' : ''}
              </div>
              <div class="text-[11px] text-slate-500 mt-0.5">${escHtml(it.Descripcion_Repuesto || '')}</div>
            </td>
            <td class="px-2 py-2.5"><span class="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 text-[10.5px] font-semibold">${escHtml(it.Almacen || '-')}</span></td>
            ${mostrarStock ? `<td class="px-2 py-2.5 text-right font-mono text-slate-600">${it.Stock_Disponible !== null && it.Stock_Disponible !== undefined ? fmtInt(it.Stock_Disponible) : '-'}</td>` : ''}
            <td class="px-2.5 py-2.5 text-right tabular-nums whitespace-nowrap">
              ${esAgregado
                ? '<span class="text-slate-400 text-[11px]">$0.00 (0 und)</span>'
                : `<div class="font-bold text-slate-900">${fmtUSD(mCot)}</div><div class="text-[10.5px] text-slate-500">${fmtInt(cantCot)} und &times; ${fmtUSD(pCot)}</div>`
              }
            </td>
            <td class="px-2.5 py-2.5 text-right tabular-nums whitespace-nowrap">
              ${cantVend > 0 || mVend > 0
                ? `<div class="font-bold text-emerald-700">${fmtUSD(mVend)}</div><div class="text-[10.5px] text-emerald-600">${fmtInt(cantVend)} und fact.</div>`
                : (cantPed > 0
                    ? `<div class="font-semibold text-sky-700">${fmtUSD(it.Monto_Pedido_USD)}</div><div class="text-[10.5px] text-sky-600">${fmtInt(cantPed)} und en ped.</div>`
                    : '<span class="text-slate-300">-</span>')
              }
            </td>
            <td class="px-2.5 py-2.5 text-right tabular-nums whitespace-nowrap">
              ${cantNoVend > 0 && mNoVend > 0
                ? `<div class="font-bold ${esQuitado ? 'text-rose-700' : 'text-amber-700'}">${fmtUSD(mNoVend)}</div><div class="text-[10.5px] text-slate-500">${fmtInt(cantNoVend)} und sin vender</div>`
                : '<span class="text-slate-300">-</span>'
              }
            </td>
            ${tieneAlgunMargen ? `<td class="px-2 py-2.5 text-right">${_badgeMargenSku(it.Margen_Cot_Pct)}</td>` : ''}
            <td class="px-2.5 py-2.5 text-center">${_badgeResultadoConciliacion(it.Resultado_Item, it.Origen_Item)}</td>
          </tr>`;
        }).join('') : itemsRaw.map((it, idx) => {
          const searchAttr = `${it.Codigo_Repuesto || ''} ${it.Descripcion_Repuesto || ''} ${it.Almacen || ''}`.toLowerCase();
          return `<tr data-item-search="${escHtml(searchAttr)}" class="hover:bg-slate-50/80">
            <td class="px-2.5 py-2.5 text-slate-400 font-mono">${idx + 1}</td>
            <td class="px-3 py-2.5">
              <div class="font-mono font-bold text-slate-900">${escHtml(it.Codigo_Repuesto || '')}</div>
              <div class="text-[11px] text-slate-500 mt-0.5">${escHtml(it.Descripcion_Repuesto || '')}</div>
            </td>
            <td class="px-2 py-2.5"><span class="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 text-[10.5px] font-semibold">${escHtml(it.Almacen || '-')}</span></td>
            ${mostrarStock ? `<td class="px-2 py-2.5 text-right font-mono text-slate-600">${it.Stock_Disponible !== null && it.Stock_Disponible !== undefined ? fmtInt(it.Stock_Disponible) : '-'}</td>` : ''}
            <td class="px-2.5 py-2.5 text-right font-bold text-slate-900 whitespace-nowrap tabular-nums">${fmtUSD(it.Monto_Cotizado_Neto_USD)} <span class="block text-[10px] font-normal text-slate-500">${fmtInt(it.Cantidad_Cotizada)} und</span></td>
            <td class="px-2.5 py-2.5 text-right text-slate-600 whitespace-nowrap tabular-nums">${fmtUSD(it.Monto_Facturado_USD || 0)}</td>
            <td class="px-2.5 py-2.5 text-right text-slate-400 whitespace-nowrap tabular-nums">-</td>
            ${tieneAlgunMargen ? `<td class="px-2 py-2.5 text-right">${_badgeMargenSku(it.Margen_Cotizado_Pct)}</td>` : ''}
            <td class="px-2.5 py-2.5 text-center">${_badgeEstatusDoc(it.Estatus_Embudo)}</td>
          </tr>`;
        }).join('')}</tbody>
      </table>
    </div>

    <!-- Pie Financiero: Resumen de Pricing + Totales Conciliados -->
    <div class="flex flex-col md:flex-row items-stretch md:items-end justify-between gap-4 pt-1">
      ${mgPonderadoPct !== null ? `<div class="bg-slate-50 rounded-xl border border-slate-200 p-4 flex-1 max-w-md space-y-2 text-xs">
        <p class="text-[10px] font-bold uppercase tracking-wider text-slate-400">Diagnostico de Pricing</p>
        <div class="grid grid-cols-2 gap-3">
          <div>
            <p class="text-[11px] text-slate-500">Margen Ponderado</p>
            <p class="text-base font-bold ${mgPonderadoPct >= 40 ? 'text-emerald-700' : (mgPonderadoPct >= 30 ? 'text-amber-700' : 'text-rose-700')}">
              ${mgPonderadoPct.toFixed(1)}%
            </p>
          </div>
          <div>
            <p class="text-[11px] text-slate-500">Utilidad Bruta Est.</p>
            <p class="text-base font-bold text-slate-900">${fmtUSD(utilEstUsd)}</p>
          </div>
        </div>
        <p class="text-[11px] text-slate-500 pt-1 border-t border-slate-200/80">
          ${skusCriticos > 0 ? `<span class="text-rose-700 font-semibold">${skusCriticos} item(s) con margen menor a 30%.</span>` : 'Todos los items mantienen margen saludable (>= 30%).'}
        </p>
      </div>` : '<div class="flex-1"></div>'}

      <div class="bg-slate-900 text-white rounded-xl p-4 w-full md:w-88 space-y-1.5 text-xs shadow-lg">
        <div class="flex justify-between text-slate-300">
          <span>Cotizado Neto (${itemsRaw.length} items)</span>
          <span class="font-bold text-white tabular-nums">${fmtUSD(d.monto_total_usd)}</span>
        </div>
        ${Number(d.monto_descuento_usd || 0) > 0 ? `<div class="flex justify-between text-amber-300">
          <span>Descuentos en Cotizacion</span>
          <span class="font-medium tabular-nums">-${fmtUSD(d.monto_descuento_usd)}</span>
        </div>` : ''}
        ${resConc ? `<div class="flex justify-between text-rose-300">
          <span>No Vendido / Quitado</span>
          <span class="font-semibold tabular-nums">${fmtUSD(resConc.monto_no_vendido_usd)}</span>
        </div>` : ''}
        ${mgPonderadoPct !== null ? `<div class="flex justify-between text-slate-300">
          <span>Margen estimado</span>
          <span class="font-bold ${mgColorCls} tabular-nums">${mgPonderadoPct.toFixed(1)}%</span>
        </div>` : ''}
        <div class="flex justify-between items-baseline border-t border-slate-700 pt-2.5 mt-1">
          <span class="text-xs font-bold tracking-wider uppercase text-slate-300">${resConc ? 'Facturado Neto Real' : 'Total Cotizado'}</span>
          <span class="text-lg font-bold text-emerald-400 tabular-nums">${fmtUSD(resConc ? resConc.monto_facturado_neto_usd : d.monto_total_usd)}</span>
        </div>
      </div>
    </div>
  </div>`;
}

// Navegacion con teclado cuando el drawer de Cotizaciones esta abierto
if (!window._vcKeyNavBound) {
  window._vcKeyNavBound = true;
  document.addEventListener('keydown', (e) => {
    const pn = document.getElementById('vc-drawer-panel');
    if (!pn || pn.classList.contains('hidden')) return;
    if (e.key === 'Escape') {
      e.preventDefault();
      cerrarDetalleCotizacion();
      return;
    }
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    const tag = (e.target && e.target.tagName) ? e.target.tagName.toUpperCase() : '';
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    if (!_vcListaFiltrada.length) return;
    e.preventDefault();
    navegarCotizacionLista(e.key === 'ArrowDown' ? 1 : -1);
  });
}
