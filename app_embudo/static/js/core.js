const fmtUSD = (v) => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(v || 0);
const fmtUSD0 = (v) => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(v || 0);
const fmtUSDk = (v) => { const n = Number(v || 0); if (n >= 1000000) return '$' + (n / 1000000).toFixed(2) + 'M'; if (n >= 1000) return '$' + (n / 1000).toFixed(1) + 'k'; return '$' + Math.round(n); };
const fmtInt = (v) => new Intl.NumberFormat('en-US').format(v || 0);
const escHtml = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

const MESES_ES = ['Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio', 'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre'];
const MESES_CORTO = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic'];
const HORAS_LAB = [7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20];
const TITULOS_VISTA = {
  general: 'Tablero General - Embudo Comercial',
  velocimetros: 'Seguimiento por Zonas - Velocimetros de Asesores',
  estado15d: 'Control 15 Dias, Arrastre y Graficos de Balas',
  historico: 'Evolucion Historica Mensual',
  calendario: 'Calendario Operativo y Matrices por Hora',
  comprobantes: 'Listado de comprobantes electronicos',
  cotizaciones: 'Visor de Cotizaciones (Documentos)',
  promociones: 'Control de Promociones y Regalos (Unidades)',
  mlpricing: 'Motor Hibrido de Elasticidad y Piloto A/B en Tiempo Real',
  admin: 'Administrador de Reglas de Negocio'
};

let charts = {}, filtrosInit = false, vistaActual = 'general', dimResumen = 'asesor', calDim = 'asesor', calMetrica = 'cots', dimBalas = 'asesor', modoBalas = 'operativo', modoEmbudoDia = 'operativo', tabActiva = 'pedidos', lastData = null, lastHistorico = null, lastHistQuery = '', lastPromos = null, cotSeleccionada = null, fechaFiltro = '', sbColapsado = false, aplicarReglas = true;

function toggleMobileSidebar(abrir) {
  const sb = document.getElementById('sidebar'), ov = document.getElementById('sidebar-overlay');
  if (abrir) { sb.classList.remove('-translate-x-full'); ov.classList.remove('hidden'); }
  else { sb.classList.add('-translate-x-full'); ov.classList.add('hidden'); }
}

function toggleDesktopSidebar() {
  sbColapsado = !sbColapsado;
  const sb = document.getElementById('sidebar'), ic = document.getElementById('icon-collapse');
  sb.classList.toggle('sidebar-collapsed', sbColapsado);
  sb.classList.toggle('w-60', !sbColapsado);
  sb.classList.toggle('w-16', sbColapsado);
  ic.classList.toggle('rotate-180', sbColapsado);
  setTimeout(() => Object.values(charts).forEach(c => c && c.resize()), 240);
}

function toggleReglasNegocio() {
  aplicarReglas = !aplicarReglas;
  const btn = document.getElementById('btn-toggle-reglas');
  if (aplicarReglas) {
    btn.textContent = 'Reglas Negocio: ON';
    btn.className = 'px-3 py-1.5 rounded-lg text-xs font-semibold border transition bg-emerald-50 text-emerald-800 border-emerald-300 hover:bg-emerald-100';
  } else {
    btn.textContent = 'Vista Bruta ERP (Reglas OFF)';
    btn.className = 'px-3 py-1.5 rounded-lg text-xs font-semibold border transition bg-amber-50 text-amber-800 border-amber-300 hover:bg-amber-100';
  }
  lastHistorico = null;
  cargarDashboard();
}

function badgeEstatus(est) {
  const map = {
    'FACTURADO': 'bg-emerald-100 text-emerald-800', 'FACTURADO_TOTAL': 'bg-emerald-100 text-emerald-800',
    'FACTURADO_PARCIAL': 'bg-amber-100 text-amber-800', 'FACTURADO_CON_NC_PARCIAL': 'bg-amber-100 text-amber-800',
    'EN_PEDIDO_SIN_FACTURA': 'bg-amber-100 text-amber-800', 'VIGENTE_EN_GESTION': 'bg-sky-100 text-sky-800',
    'DEVUELTO_NC': 'bg-purple-100 text-purple-800', 'PENDIENTE_DE_FACTURAR': 'bg-rose-100 text-rose-800',
    'VENCIDA_NO_CONVERTIDA': 'bg-rose-100 text-rose-800', 'ANULADA': 'bg-slate-200 text-slate-700',
    'ANULADO': 'bg-slate-200 text-slate-700', 'ACTIVO': 'bg-emerald-100 text-emerald-800',
    'INACTIVO': 'bg-slate-200 text-slate-600', 'CRITICO_0_2D': 'bg-rose-100 text-rose-800',
    'PRIORITARIO_3_7D': 'bg-amber-100 text-amber-800', 'NORMAL_8_15D': 'bg-sky-100 text-sky-800'
  };
  return `<span class="px-2 py-0.5 rounded text-[11px] font-semibold whitespace-nowrap ${map[est] || 'bg-slate-100 text-slate-700'}">${escHtml(est || '')}</span>`;
}

function labelMesCorto(ym) {
  const i = parseInt(String(ym).slice(5, 7), 10) - 1;
  return MESES_CORTO[i] ? `${MESES_CORTO[i]} ${String(ym).slice(0, 4)}` : ym;
}

function renderChart(id, cfg) {
  if (charts[id]) charts[id].destroy();
  charts[id] = new Chart(document.getElementById(id), cfg);
}

function sincronizarSelectFecha(val) {
  fechaFiltro = val || '';
  const sel = document.getElementById('f-dia');
  sel.querySelectorAll('option[data-temp="1"]').forEach(o => o.remove());
  if (fechaFiltro && !Array.from(sel.options).some(o => o.value === fechaFiltro)) {
    const opt = document.createElement('option');
    opt.value = fechaFiltro;
    opt.textContent = (fechaFiltro.length === 7 ? 'Mes: ' : 'Dia: ') + fechaFiltro;
    opt.dataset.temp = '1';
    sel.appendChild(opt);
  }
  sel.value = fechaFiltro;
}

function seleccionarDiaCalendario(val) {
  sincronizarSelectFecha((fechaFiltro === val) ? '' : val);
  cargarDashboard();
}

function seleccionarAsesor(nombre) { const s = document.getElementById('f-asesor'); s.value = (s.value === nombre) ? '' : nombre; cargarDashboard(); }
function seleccionarUsuario(login) { const s = document.getElementById('f-usuario'); s.value = (s.value === login) ? '' : login; cargarDashboard(); }

function limpiarFiltros() {
  sincronizarSelectFecha('');
  ['f-ubi', 'f-zona', 'f-estado-ase', 'f-usuario', 'f-asesor', 'f-linea', 'f-buscar-doc', 'vc-buscar', 'cal-buscar-persona', 'f-buscar-cartera', 'f-sem-cartera', 'f-promo-buscar', 'f-promo-aceite'].forEach(id => {
    const el = document.getElementById(id); if (el) el.value = '';
  });
  cargarDashboard();
}

function cambiarVista(vista) {
  if (typeof window.cerrarRadarMargen === 'function') {
    window.cerrarRadarMargen();
  } else {
    const _rmPanel = document.getElementById('panel-radar-margen');
    if (_rmPanel) _rmPanel.classList.add('hidden');
  }
  vistaActual = vista;
  toggleMobileSidebar(false);
  document.getElementById('page-title').textContent = TITULOS_VISTA[vista] || 'Embudo Comercial';
  const esMetasRent = (vista === 'velocimetros' || vista === 'rentabilidad');
  ['general', 'rentabilidad', 'clientes', 'velocimetros', 'estado15d', 'historico', 'calendario', 'cotizaciones', 'comprobantes', 'promociones', 'mlpricing', 'admin'].forEach(v => {
    const elVista = document.getElementById('vista-' + v);
    if (elVista) elVista.classList.toggle('hidden', vista !== v);
    const btn = document.getElementById('nav-' + v);
    if (!btn) return;
    const ocultoFijo = btn.getAttribute('data-always-hidden') === '1';
    const activo = (v === 'velocimetros') ? esMetasRent : (vista === v);
    btn.className = (ocultoFijo ? 'hidden ' : '') + (activo
      ? 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition bg-brand-teal text-white'
      : 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800 hover:text-white');
  });
  const barMR = document.getElementById('bar-metas-rentabilidad');
  if (barMR) {
    barMR.classList.toggle('hidden', !esMetasRent);
    const swVel = document.getElementById('sw-mr-vel');
    const swRent = document.getElementById('sw-mr-rent');
    const clsOn = 'px-3.5 py-1.5 rounded-md text-xs font-bold transition bg-brand-dark text-white shadow-sm';
    const clsOff = 'px-3.5 py-1.5 rounded-md text-xs font-bold transition text-slate-600 hover:text-slate-900';
    if (swVel) swVel.className = vista === 'velocimetros' ? clsOn : clsOff;
    if (swRent) swRent.className = vista === 'rentabilidad' ? clsOn : clsOff;
  }
  if (vista === 'rentabilidad' && lastData) renderRentabilidad();
  if (vista === 'clientes') cargarClientesAnalytics();
  if (vista === 'velocimetros' && lastData) renderVelocimetros();
  if (vista === 'estado15d' && lastData) renderEstado15d();
  if (vista === 'historico') cargarHistorico();
  if (vista === 'calendario' && lastData) { renderCalendario(); renderMatricesCalendario(); }
  if (vista === 'cotizaciones' && lastData) {
    renderListaCotizacionesDoc();
    if (!cotSeleccionada && lastData.docs_cot.length > 0) cargarDocumentoCotizacion(lastData.docs_cot[0].Nro_Cotizacion);
  }
  if (vista === 'comprobantes' && typeof cargarComprobantesElectronicos === 'function') cargarComprobantesElectronicos();
  if (vista === 'promociones') cargarPromociones();
  if (vista === 'mlpricing' && typeof cargarMLPricingRealtime === 'function') cargarMLPricingRealtime();
  if (vista === 'admin') { cargarAdminReglas(); if (typeof cargarSesionesActivas === 'function') cargarSesionesActivas(); }
  setTimeout(() => Object.values(charts).forEach(c => c && c.resize()), 80);
}

function irAPeriodoMes(periodoKey) {
  document.getElementById('f-periodo').value = periodoKey;
  filtrosInit = false;
  sincronizarSelectFecha('');
  cotSeleccionada = null;
  cambiarVista('general');
  cargarDashboard();
}

function abrirCotizacionComoDocumento(nro) { cambiarVista('cotizaciones'); cargarDocumentoCotizacion(nro); }

function mostrarAlerta(msg, esError = false) {
  const box = document.getElementById('alert-box');
  box.textContent = msg;
  box.className = esError ? 'rounded-lg p-3 text-sm font-medium bg-rose-100 text-rose-800 border border-rose-200 no-print' : 'rounded-lg p-3 text-sm font-medium bg-emerald-100 text-emerald-800 border border-emerald-200 no-print';
  box.classList.remove('hidden');
  setTimeout(() => box.classList.add('hidden'), 7000);
}

function obtenerFiltrosQuery() {
  const _elDia = document.getElementById('f-dia');
  if (_elDia && filtrosInit) fechaFiltro = _elDia.value || '';
  return new URLSearchParams({
    periodo: document.getElementById('f-periodo').value,
    dia: fechaFiltro,
    ubi: document.getElementById('f-ubi').value,
    zona: document.getElementById('f-zona').value,
    estado_asesor: document.getElementById('f-estado-ase').value,
    linea: document.getElementById('f-linea').value,
    asesor: document.getElementById('f-asesor').value,
    usuario: document.getElementById('f-usuario').value,
    reglas: aplicarReglas ? '1' : '0'
  });
}

let _dashAbortCtrl = null;
async function cargarDashboard() {
  if (_dashAbortCtrl) _dashAbortCtrl.abort();
  _dashAbortCtrl = new AbortController();
  const qs = obtenerFiltrosQuery();
  let res;
  try {
    res = await fetch('/api/dashboard?' + qs.toString(), { signal: _dashAbortCtrl.signal });
  } catch (e) {
    if (e && e.name === 'AbortError') return;
    throw e;
  }
  const data = await res.json();
  if (data.detail || data.error) { mostrarAlerta(data.detail || data.error, true); return; }
  lastData = data;

  const excl = data.reglas_resumen || {};
  const txtExcl = data.reglas_aplicadas && ((excl.filas_cli_excluidas || 0) + (excl.filas_prod_excluidas || 0) > 0)
    ? ` | Reglas excluyeron ${fmtInt(excl.filas_cli_excluidas)} filas cli. y ${fmtInt(excl.filas_prod_excluidas)} filas prod.` : '';
  document.getElementById('sync-info').textContent = `Periodo: ${data.periodo} ${fechaFiltro ? '| Subfiltro: ' + fechaFiltro : '| Completo'} | Sync SQL: ${data.ultima_sync}${txtExcl}`;
  document.getElementById('sb-sync-time').textContent = `Sync: ${data.ultima_sync}`;

  const fTxt = [];
  if (fechaFiltro) fTxt.push(`Fecha: ${fechaFiltro}`);
  if (document.getElementById('f-ubi').value) fTxt.push(`Ubi: ${document.getElementById('f-ubi').value}`);
  if (document.getElementById('f-zona').value) fTxt.push(`Zona: ${document.getElementById('f-zona').value}`);
  if (document.getElementById('f-estado-ase').value) fTxt.push(`Estado: ${document.getElementById('f-estado-ase').value}`);
  if (document.getElementById('f-usuario').value) fTxt.push(`Cotizador: ${document.getElementById('f-usuario').value}`);
  if (document.getElementById('f-asesor').value) fTxt.push(`Asesor: ${document.getElementById('f-asesor').value}`);
  const badge = document.getElementById('badge-filtro-activo');
  if (fTxt.length) { badge.textContent = fTxt.join(' | '); badge.classList.remove('hidden'); }
  else { badge.textContent = ''; badge.classList.add('hidden'); }

  if (!filtrosInit) {
    const selP = document.getElementById('f-periodo');
    selP.innerHTML = (data.opciones_periodo || []).map(o => `<option value="${escHtml(o.value)}">${escHtml(o.label)}</option>`).join('');
    selP.value = data.periodo;

    const selD = document.getElementById('f-dia');
    selD.innerHTML = data.es_multimes
      ? '<option value="">Todos los meses del periodo</option>' + (data.filtros.meses || []).map(m => `<option value="${escHtml(m)}">Mes: ${escHtml(m)}</option>`).join('')
      : '<option value="">Todo el mes</option>' + (data.filtros.dias || []).map(d => `<option value="${escHtml(d)}">${escHtml(d)}</option>`).join('');
    sincronizarSelectFecha(fechaFiltro);

    const poblar = (id, def, items) => {
      const el = document.getElementById(id), prev = el.value;
      el.innerHTML = `<option value="">${def}</option>` + items.map(x => `<option value="${escHtml(x)}">${escHtml(x)}</option>`).join('');
      if (prev) el.value = prev;
    };
    poblar('f-ubi', 'Todas las Ubi', data.filtros.ubis);
    poblar('f-zona', 'Todas las Zonas', data.filtros.zonas);
    poblar('f-asesor', 'Todos los Asesores', data.filtros.asesores);
    poblar('f-linea', 'Todas las Lineas', data.filtros.lineas);

    const selU = document.getElementById('f-usuario'), prevU = selU.value;
    selU.innerHTML = '<option value="">Todos los Cotizadores</option>' + data.filtros.usuarios.map(u => `<option value="${escHtml(u.login)}">${escHtml(u.label)}</option>`).join('');
    if (prevU) selU.value = prevU;

    selP.onchange = () => { filtrosInit = false; sincronizarSelectFecha(''); cotSeleccionada = null; cargarDashboard(); };
    selD.onchange = () => { fechaFiltro = selD.value; cargarDashboard(); };
    ['f-ubi', 'f-zona', 'f-estado-ase', 'f-usuario', 'f-asesor', 'f-linea'].forEach(id => { document.getElementById(id).onchange = cargarDashboard; });
    filtrosInit = true;
  }

  renderTableroGeneral();
  if (vistaActual === 'velocimetros') renderVelocimetros();
    if (vistaActual === 'mlpricing' && typeof cargarMLPricingRealtime === 'function') cargarMLPricingRealtime();
  if (vistaActual === 'rentabilidad' && typeof renderRentabilidad === 'function') renderRentabilidad();
  if (vistaActual === 'clientes' && typeof cargarClientesAnalytics === 'function') cargarClientesAnalytics();
  if (vistaActual === 'estado15d') renderEstado15d();
  if (vistaActual === 'historico') cargarHistorico();
  if (vistaActual === 'calendario') { renderCalendario(); renderMatricesCalendario(); }
  if (vistaActual === 'cotizaciones') {
    if (data.docs_cot.length > 0) {
      const ok = data.docs_cot.some(x => x.Nro_Cotizacion === cotSeleccionada);
      cargarDocumentoCotizacion(ok ? cotSeleccionada : data.docs_cot[0].Nro_Cotizacion);
    } else {
      cotSeleccionada = null;
      document.getElementById('doc-placeholder').classList.remove('hidden');
      document.getElementById('doc-render').classList.add('hidden');
    }
  }
  if (vistaActual === 'promociones') cargarPromociones();
}

async function abrirDetalleDocumento(tipo, nro) {
  const periodo = document.getElementById('f-periodo').value;
  const res = await fetch(`/api/detalle?periodo=${encodeURIComponent(periodo)}&tipo=${encodeURIComponent(tipo)}&nro=${encodeURIComponent(nro)}`);
  const data = await res.json();
  if (data.detail || data.error) { mostrarAlerta(data.detail || data.error, true); return; }

  const d = data.resumen, items = data.items || [];
  document.getElementById('modal-aviso-stock').classList.toggle('hidden', !!data.tiene_stock);

  if (tipo === 'pedido') {
    document.getElementById('modal-titulo').textContent = `Pedido #${nro} (${items.length} repuestos)`;
    const facsUnicas = [...new Set(items.map(it => (it.Nro_Factura_Ref || '').toString().trim()).filter(Boolean))];
    const svgDoc = '<svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z"/></svg>';
    const svgDl = '<svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M7 10l5 5m0 0l5-5m-5 5V3"/></svg>';
    const barraPdf = facsUnicas.length
      ? `<div class="mt-2.5 flex flex-wrap items-center gap-2">${facsUnicas.map(fn => `
          <div class="inline-flex items-center rounded-md overflow-hidden border border-slate-300 shadow-sm">
            <button type="button" onclick="descargarFacturaPDF('${escHtml(fn)}', 0)" title="Abrir comprobante en nueva pestana"
              class="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-semibold bg-white text-slate-800 hover:bg-sky-50 hover:text-sky-900 transition">
              ${svgDoc}<span>Ver Factura PDF (Comprobante ${escHtml(fn)})</span>
            </button>
            <button type="button" onclick="descargarFacturaPDF('${escHtml(fn)}', 1)" title="Descargar archivo PDF"
              class="inline-flex items-center px-2 py-1 text-xs font-semibold bg-slate-100 text-slate-700 border-l border-slate-300 hover:bg-slate-200 transition">
              ${svgDl}
            </button>
          </div>`).join('')}</div>`
      : '';
    document.getElementById('modal-subtitulo').innerHTML = `<div>Cliente: ${escHtml(d.cliente_nombre || 'N/D')} | Creado por: ${escHtml(d.usuario_creador_label || d.usuario_creador || 'N/D')} | Asesor: ${escHtml(d.asesor || 'N/D')} (${escHtml(d.zona || 'N/D')})</div>${barraPdf}`;
    document.getElementById('modal-totales').innerHTML = `
      <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Monto Pedido</p><p class="text-base font-bold">${fmtUSD(d.monto_total_usd)}</p></div>
      <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Facturado Bruto</p><p class="text-base font-bold text-brand-teal">${fmtUSD(d.monto_facturado_usd)}</p></div>
      <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Notas de Credito</p><p class="text-base font-bold text-rose-700">${fmtUSD(d.monto_nc_usd)}</p></div>
      <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Neto Post-NC</p><p class="text-base font-bold text-emerald-700">${fmtUSD(d.monto_neto_post_nc_usd)}</p></div>`;
    document.getElementById('modal-thead').innerHTML = `<tr><th class="p-2">Codigo</th><th class="p-2">Descripcion</th><th class="p-2">Almacen</th><th class="p-2 text-right">Stock</th><th class="p-2 text-right">Pedida</th><th class="p-2 text-right">Fact.</th><th class="p-2 text-right">Por Atender</th><th class="p-2 text-right">P. Unit.</th><th class="p-2 text-right">Monto Ped.</th><th class="p-2 text-right">Neto Post-NC</th><th class="p-2">Factura / NC</th><th class="p-2 text-center">Estatus</th></tr>`;
    document.getElementById('modal-tbody').innerHTML = items.map(it => `<tr class="hover:bg-slate-50">
      <td class="p-2 font-mono font-semibold whitespace-nowrap">${escHtml(it.Codigo_Repuesto || '')}</td><td class="p-2">${escHtml(it.Descripcion_Repuesto || '')}</td>
      <td class="p-2 text-slate-600 whitespace-nowrap">${escHtml(it.Almacen || '')}</td>
      <td class="p-2 text-right font-semibold">${it.Stock_Disponible !== null && it.Stock_Disponible !== undefined ? fmtInt(it.Stock_Disponible) : 'N/D'}</td>
      <td class="p-2 text-right">${fmtInt(it.Cantidad_Pedida)}</td><td class="p-2 text-right text-emerald-700 font-semibold">${it.Cantidad_Facturada_Real !== null ? fmtInt(it.Cantidad_Facturada_Real) : ''}</td>
      <td class="p-2 text-right text-amber-700 font-semibold">${it.Cantidad_Por_Atender !== null ? fmtInt(it.Cantidad_Por_Atender) : ''}</td>
      <td class="p-2 text-right whitespace-nowrap">${fmtUSD(it.Precio_Pedido_Unit_USD)}</td><td class="p-2 text-right whitespace-nowrap">${fmtUSD(it.Monto_Pedido_Neto_USD)}</td>
      <td class="p-2 text-right font-semibold text-emerald-700 whitespace-nowrap">${it.Monto_Neto_Post_NC_USD !== null ? fmtUSD(it.Monto_Neto_Post_NC_USD) : ''}</td>
      <td class="p-2 font-mono text-[11px] whitespace-nowrap">${escHtml(it.Nro_Factura_Ref || '')}${it.Nro_NC_Ref ? ' / NC:' + escHtml(it.Nro_NC_Ref) : ''}</td>
      <td class="p-2 text-center">${badgeEstatus(it.Estatus_Pedido_Embudo)}</td></tr>`).join('');
  } else {
    document.getElementById('modal-titulo').textContent = `Factura #${nro} (${items.length} repuestos)`;
    document.getElementById('modal-subtitulo').textContent = `Cliente: ${d.cliente_nombre || 'N/D'} | Asesor: ${d.asesor || 'N/D'} (${d.zona || 'N/D'})`;
    document.getElementById('modal-totales').innerHTML = `
      <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Unidades Facturadas</p><p class="text-base font-bold">${fmtInt(d.total_unidades)}</p></div>
      <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Facturado Bruto</p><p class="text-base font-bold text-brand-teal">${fmtUSD(d.monto_facturado_usd)}</p></div>
      <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Notas de Credito</p><p class="text-base font-bold text-rose-700">${fmtUSD(d.monto_nc_usd)}</p></div>
      <div class="bg-slate-50 border rounded-lg p-2.5"><p class="text-[11px] text-slate-500">Neto Post-NC</p><p class="text-base font-bold text-emerald-700">${fmtUSD(d.monto_neto_post_nc_usd)}</p></div>`;
    document.getElementById('modal-thead').innerHTML = `<tr><th class="p-2">Codigo</th><th class="p-2">Descripcion</th><th class="p-2">Almacen</th><th class="p-2 text-right">Stock</th><th class="p-2 text-right">Cant. Fact.</th><th class="p-2 text-right">P. Unit.</th><th class="p-2 text-right">Facturado USD</th><th class="p-2 text-right">NC USD</th><th class="p-2 text-right">Neto Post-NC</th><th class="p-2 text-center">Estatus</th></tr>`;
    document.getElementById('modal-tbody').innerHTML = items.map(it => `<tr class="hover:bg-slate-50">
      <td class="p-2 font-mono font-semibold whitespace-nowrap">${escHtml(it.Codigo_Repuesto || '')}</td><td class="p-2">${escHtml(it.Descripcion_Repuesto || '')}</td>
      <td class="p-2 text-slate-600 whitespace-nowrap">${escHtml(it.Almacen || '')}</td>
      <td class="p-2 text-right font-semibold">${it.Stock_Disponible !== null && it.Stock_Disponible !== undefined ? fmtInt(it.Stock_Disponible) : 'N/D'}</td>
      <td class="p-2 text-right font-semibold">${fmtInt(it.Cantidad_Facturada)}</td><td class="p-2 text-right whitespace-nowrap">${fmtUSD(it.Precio_Unit_USD)}</td>
      <td class="p-2 text-right whitespace-nowrap">${fmtUSD(it.Monto_Facturado_Neto_USD)}</td><td class="p-2 text-right text-rose-700 whitespace-nowrap">${fmtUSD(it.Monto_NC_USD)}</td>
      <td class="p-2 text-right font-semibold text-emerald-700 whitespace-nowrap">${fmtUSD(it.Monto_Neto_Post_NC_Fac_USD)}</td>
      <td class="p-2 text-center">${badgeEstatus(it.Estatus_Factura_Embudo)}</td></tr>`).join('');
  }
  document.getElementById('modal-detalle').classList.remove('hidden');
}

function cerrarModal() { document.getElementById('modal-detalle').classList.add('hidden'); }

async function ejecutarSync() {
  const btn = document.getElementById('btn-sync');
  btn.disabled = true; btn.textContent = 'Sincronizando...';
  try {
    let periodo = document.getElementById('f-periodo').value;
    if (!/^\d{4}_\d{2}$/.test(periodo) && lastData && lastData.periodos_mes && lastData.periodos_mes.length > 0) periodo = lastData.periodos_mes[0];
    const res = await fetch('/api/sync', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ periodo }) });
    const out = await res.json();
    if (out.ok) {
      mostrarAlerta('Sincronizacion incremental completada (' + out.timestamp + ').');
      filtrosInit = false; lastHistorico = null;
      await cargarDashboard();
    } else {
      mostrarAlerta('Error al sincronizar: ' + (out.stderr || out.detail || 'Revisar consola'), true);
    }
  } finally { btn.disabled = false; btn.textContent = 'Sincronizar Spring'; }
}


window.descargarFacturaPDF = async function(comprobante, descargar = 0) {
  const comp = String(comprobante || '').trim();
  if (!comp) return;
  try {
    const token =
      localStorage.getItem('tc_auth_token') ||
      localStorage.getItem('tc_token') ||
      localStorage.getItem('token') ||
      sessionStorage.getItem('tc_token') ||
      '';
    const headers = token ? { 'Authorization': 'Bearer ' + token } : {};
    const url = `/api/factura_pdf/${encodeURIComponent(comp)}?download=${descargar ? 1 : 0}`;
    const resp = await fetch(url, { headers, credentials: 'same-origin' });
    if (!resp.ok) {
      const msg = await resp.text();
      alert('No se pudo generar el PDF (' + resp.status + '): ' + msg);
      return;
    }
    const blob = await resp.blob();
    const blobUrl = URL.createObjectURL(blob);
    if (descargar) {
      const a = document.createElement('a');
      a.href = blobUrl;
      a.download = `Factura_${comp.replace(/[^A-Za-z0-9_-]/g, '_')}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
    } else {
      window.open(blobUrl, '_blank', 'noopener');
    }
    setTimeout(() => URL.revokeObjectURL(blobUrl), 60000);
  } catch (err) {
    alert('Error al obtener el PDF: ' + err);
  }
};
