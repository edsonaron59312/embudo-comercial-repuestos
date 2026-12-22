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
  rentabilidad: 'Rentabilidad y Margen por Asesor',
  margen_clientes: 'Auditoría de Margen por Cliente, Facturas y Repuestos',
  estado15d: 'Control 15 Dias, Arrastre y Graficos de Balas',
  historico: 'Evolucion Historica Mensual',
  almacen: 'Evolutivo de Ventas Almacen (2025 vs 2026)',
  calendario: 'Calendario Operativo y Matrices por Hora',
  comprobantes: 'Listado de comprobantes electronicos',
  cotizaciones: 'Visor de Cotizaciones (Documentos)',
  promociones: 'Control de Promociones y Regalos (Unidades)',
  mlpricing: 'Motor Hibrido de Elasticidad y Piloto A/B en Tiempo Real',
  admin: 'Administrador de Reglas de Negocio',
  roles_cuentas: 'Roles, Cuentas y Permisos de Modulos'
};
const META_ERP_VISTA = {
  general: { area: 'COMERCIAL · REPUESTOS', code: 'MOD-EMB-01' },
  calendario: { area: 'OPERACIONES · HORARIOS', code: 'MOD-OPE-02' },
  velocimetros: { area: 'METAS & DESEMPEÑO', code: 'MOD-KPI-03' },
  rentabilidad: { area: 'FINANZAS · MARGEN', code: 'MOD-FIN-04' },
  margen_clientes: { area: 'FINANZAS · AUDITORÍA CLIENTES', code: 'MOD-FIN-15' },
  clientes: { area: 'CRM · CARTERA ABC', code: 'MOD-CRM-05' },
  estado15d: { area: 'COHORTES · 15 DÍAS', code: 'MOD-COH-06' },
  historico: { area: 'BI · SERIES HISTÓRICAS', code: 'MOD-HIS-07' },
  almacen: { area: 'LOGÍSTICA · ALMACÉN', code: 'MOD-ALM-08' },
  cotizaciones: { area: 'DOCUMENTOS · COTIZACIONES', code: 'MOD-DOC-09' },
  comprobantes: { area: 'FACTURACIÓN ELECTRÓNICA', code: 'MOD-FAC-10' },
  promociones: { area: 'CAMPAÑAS · PROMOCIONES', code: 'MOD-PRM-11' },
  mlpricing: { area: 'PRICING IA · ELASTICIDAD', code: 'MOD-PRC-12' },
  admin: { area: 'GOBIERNO · REGLAS ERP', code: 'MOD-ADM-13' },
  roles_cuentas: { area: 'SEGURIDAD · IAM & RBAC', code: 'MOD-IAM-14' }
};

function actualizarBreadcrumbERP(vista, customArea, customCode) {
  const meta = META_ERP_VISTA[vista] || { area: 'COMERCIAL · REPUESTOS', code: 'MOD-ERP-00' };
  const elArea = document.getElementById('erp-crumb-area');
  const elCode = document.getElementById('erp-crumb-code');
  if (elArea) elArea.textContent = customArea || meta.area;
  if (elCode) elCode.textContent = customCode || meta.code;
}
window.actualizarBreadcrumbERP = actualizarBreadcrumbERP;

let charts = {}, filtrosInit = false, vistaActual = 'general', dimResumen = 'asesor', calDim = 'asesor', calMetrica = 'cots', dimBalas = 'asesor', modoBalas = 'operativo', modoEmbudoDia = 'operativo', tabActiva = 'pedidos', lastData = null, lastHistorico = null, lastHistQuery = '', lastPromos = null, cotSeleccionada = null, fechaFiltro = '', corteHastaFiltro = '', sbColapsado = false, aplicarReglas = true;

function _fmtFechaCortaEs(iso) {
  if (!iso || iso.length < 10) return iso || '';
  const mIdx = parseInt(iso.slice(5, 7), 10) - 1;
  const dStr = iso.slice(8, 10);
  return `${dStr} ${MESES_CORTO[mIdx] || iso.slice(5, 7)}`;
}

function obtenerFechaAyerParaPeriodo() {
  const perRaw = String((document.getElementById('f-periodo') || {}).value || (lastData && lastData.periodo) || '').trim().replace('_', '-');
  if (!/^\d{4}-\d{2}$/.test(perRaw)) return '';
  const now = new Date();
  const pad2 = (n) => String(n).padStart(2, '0');
  const hoyIso = `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
  if (hoyIso.startsWith(perRaw + '-')) {
    const dHoy = now.getDate();
    if (dHoy > 1) return `${perRaw}-${pad2(dHoy - 1)}`;
  }
  const dias = (lastData && lastData.filtros && Array.isArray(lastData.filtros.dias)) ? lastData.filtros.dias : [];
  if (dias.length >= 2) return String(dias[dias.length - 2] || '');
  if (dias.length === 1) return String(dias[0] || '');
  return '';
}

function poblarOpcionesCorteAcumulado(data) {
  const perRaw = String((data && data.periodo) || (document.getElementById('f-periodo') || {}).value || '').trim().replace('_', '-');
  const selTop = document.getElementById('f-corte-hasta');
  const selMR = document.getElementById('sel-mr-corte-dia');
  const esMultimes = Boolean(data && data.es_multimes) || !/^\d{4}-\d{2}$/.test(perRaw);

  if (esMultimes) {
    if (selTop) selTop.innerHTML = '<option value="">En vivo (Incluye Hoy)</option>';
    if (selMR) {
      selMR.innerHTML = '<option value="">Corte: Periodo multimes</option>';
      selMR.disabled = true;
    }
    return;
  }

  const [yrS, moS] = perRaw.split('-');
  const yr = parseInt(yrS, 10) || 2026;
  const mo = parseInt(moS, 10) || 1;
  const daysInMonth = new Date(yr, mo, 0).getDate();
  const now = new Date();
  const pad2 = (n) => String(n).padStart(2, '0');
  const hoyIso = `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
  const diasData = (data && data.filtros && Array.isArray(data.filtros.dias)) ? data.filtros.dias : [];
  const maxDataDay = diasData.length ? (parseInt(String(diasData[diasData.length - 1]).slice(8, 10), 10) || daysInMonth) : daysInMonth;
  let maxDay = daysInMonth;
  if (hoyIso.startsWith(perRaw + '-')) {
    maxDay = Math.min(daysInMonth, Math.max(now.getDate(), maxDataDay));
  } else {
    maxDay = Math.min(daysInMonth, maxDataDay);
  }
  const ayerIso = obtenerFechaAyerParaPeriodo();

  let optsHtml = '<option value="">Corte: En vivo (Incluye Hoy)</option>';
  let optsTopHtml = '<option value="">En vivo (Incluye Hoy)</option>';
  for (let d = maxDay; d >= 1; d--) {
    const iso = `${perRaw}-${pad2(d)}`;
    const tagExtra = (iso === ayerIso) ? ' · Ayer (Sin Hoy)' : ((iso === hoyIso) ? ' · Hoy' : '');
    const lbl = `Al cierre ${_fmtFechaCortaEs(iso)}${tagExtra} · Meta 100%`;
    optsHtml += `<option value="${iso}">${escHtml(lbl)}</option>`;
    optsTopHtml += `<option value="${iso}">${escHtml(`${_fmtFechaCortaEs(iso)} (${iso})`)}</option>`;
  }
  if (selTop) {
    selTop.innerHTML = optsTopHtml;
    selTop.value = corteHastaFiltro || '';
  }
  if (selMR) {
    selMR.disabled = false;
    selMR.innerHTML = optsHtml;
    selMR.value = corteHastaFiltro || '';
  }
}

function sincronizarControlesCorteAcumulado() {
  const perRaw = String((document.getElementById('f-periodo') || {}).value || (lastData && lastData.periodo) || '').trim().replace('_', '-');
  const esMesUnico = /^\d{4}-\d{2}$/.test(perRaw) && !(lastData && lastData.es_multimes);
  if (!esMesUnico && corteHastaFiltro) corteHastaFiltro = '';

  const selTop = document.getElementById('f-corte-hasta');
  if (selTop) {
    if (corteHastaFiltro && !Array.from(selTop.options).some(o => o.value === corteHastaFiltro)) {
      const opt = document.createElement('option');
      opt.value = corteHastaFiltro;
      opt.textContent = `${_fmtFechaCortaEs(corteHastaFiltro)} (${corteHastaFiltro})`;
      selTop.appendChild(opt);
    }
    selTop.value = corteHastaFiltro || '';
  }
  const selMR = document.getElementById('sel-mr-corte-dia');
  if (selMR) selMR.value = corteHastaFiltro || '';

  const ayerIso = obtenerFechaAyerParaPeriodo();
  const esAyerActivo = Boolean(corteHastaFiltro && ayerIso && corteHastaFiltro === ayerIso);
  const hayCorte = Boolean(corteHastaFiltro);
  const txtAyerCorto = ayerIso ? _fmtFechaCortaEs(ayerIso) : 'Ayer';

  const btnMR = document.getElementById('btn-mr-corte-ayer');
  const lblMR = document.getElementById('lbl-mr-corte-ayer');
  if (btnMR) {
    btnMR.disabled = !esMesUnico || !ayerIso;
    btnMR.className = esAyerActivo
      ? 'no-print inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-bold border transition bg-amber-100 text-amber-950 border-amber-400 shadow-xs'
      : 'no-print inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold border transition bg-slate-50 text-slate-700 border-slate-300 hover:bg-amber-50 hover:border-amber-300 hover:text-amber-900';
  }
  if (lblMR) {
    lblMR.textContent = esAyerActivo
      ? `Corte Ayer (${txtAyerCorto}) · ON`
      : (ayerIso ? `Corte Ayer (${txtAyerCorto} · Sin Hoy)` : 'Corte Ayer (Sin Hoy)');
  }

  const badgeMR = document.getElementById('badge-corte-mr');
  if (badgeMR) {
    if (hayCorte) {
      badgeMR.textContent = `Corte acumulado al ${_fmtFechaCortaEs(corteHastaFiltro)} (${corteHastaFiltro}) · Meta Mes 100%`;
      badgeMR.classList.remove('hidden');
    } else {
      badgeMR.textContent = '';
      badgeMR.classList.add('hidden');
    }
  }

  const btnTop = document.getElementById('ui-btn-corte-ayer');
  const lblTop = document.getElementById('ui-lbl-corte-ayer');
  if (btnTop) {
    btnTop.classList.toggle('hidden', !esMesUnico || !ayerIso);
    btnTop.className = (!esMesUnico || !ayerIso ? 'hidden ' : '') + (hayCorte
      ? 'inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-bold border transition bg-amber-100 text-amber-950 border-amber-400 shadow-xs'
      : 'inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-semibold border transition bg-white text-slate-700 border-slate-300 hover:bg-amber-50 hover:border-amber-300 hover:text-amber-900');
  }
  if (lblTop) {
    lblTop.textContent = hayCorte
      ? `Corte ${_fmtFechaCortaEs(corteHastaFiltro)} · Meta 100%`
      : (ayerIso ? `Corte Ayer (${txtAyerCorto})` : 'Corte Ayer');
  }
}

function aplicarCorteAcumuladoMes(fechaIso) {
  const val = String(fechaIso || '').trim();
  corteHastaFiltro = val;
  if (val && fechaFiltro) {
    sincronizarSelectFecha('');
  }
  sincronizarControlesCorteAcumulado();
  cargarDashboard();
}

function toggleCorteAyerMetaCompleta() {
  const ayerIso = obtenerFechaAyerParaPeriodo();
  if (!ayerIso) return;
  if (corteHastaFiltro) {
    aplicarCorteAcumuladoMes('');
  } else {
    aplicarCorteAcumuladoMes(ayerIso);
  }
}

window.obtenerFechaAyerParaPeriodo = obtenerFechaAyerParaPeriodo;
window.aplicarCorteAcumuladoMes = aplicarCorteAcumuladoMes;
window.toggleCorteAyerMetaCompleta = toggleCorteAyerMetaCompleta;
window.sincronizarControlesCorteAcumulado = sincronizarControlesCorteAcumulado;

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
    btn.textContent = 'Reglas: ON';
    btn.className = 'px-2.5 py-1 rounded-lg text-xs font-semibold border transition bg-emerald-50 text-emerald-800 border-emerald-300 hover:bg-emerald-100';
  } else {
    btn.textContent = 'Reglas: OFF (Bruta)';
    btn.className = 'px-2.5 py-1 rounded-lg text-xs font-semibold border transition bg-amber-50 text-amber-800 border-amber-300 hover:bg-amber-100';
  }
  lastHistorico = null;
  cargarDashboard();
}

function badgeEstatus(est) {
  const map = {
    'FACTURADO': 'bg-emerald-50 text-emerald-800 border border-emerald-200',
    'FACTURADO_TOTAL': 'bg-emerald-50 text-emerald-800 border border-emerald-200',
    'FACTURADO_PARCIAL': 'bg-amber-50 text-amber-800 border border-amber-200',
    'FACTURADO_CON_NC_PARCIAL': 'bg-amber-50 text-amber-800 border border-amber-200',
    'EN_PEDIDO_SIN_FACTURA': 'bg-amber-50 text-amber-800 border border-amber-200',
    'VIGENTE_EN_GESTION': 'bg-sky-50 text-sky-800 border border-sky-200',
    'DEVUELTO_NC': 'bg-purple-50 text-purple-800 border border-purple-200',
    'PENDIENTE_DE_FACTURAR': 'bg-rose-50 text-rose-800 border border-rose-200',
    'VENCIDA_NO_CONVERTIDA': 'bg-rose-50 text-rose-800 border border-rose-200',
    'ANULADA': 'bg-slate-100 text-slate-600 border border-slate-200',
    'ANULADO': 'bg-slate-100 text-slate-600 border border-slate-200',
    'ACTIVO': 'bg-emerald-50 text-emerald-800 border border-emerald-200',
    'INACTIVO': 'bg-slate-100 text-slate-600 border border-slate-200',
    'CRITICO_0_2D': 'bg-rose-50 text-rose-800 border border-rose-200',
    'PRIORITARIO_3_7D': 'bg-amber-50 text-amber-800 border border-amber-200',
    'NORMAL_8_15D': 'bg-sky-50 text-sky-800 border border-sky-200'
  };
  const label = String(est || '').replace(/_/g, ' ');
  return `<span class="inline-flex items-center px-2 py-0.5 rounded-md text-[10.5px] font-bold tracking-tight whitespace-nowrap ${map[est] || 'bg-slate-100 text-slate-700 border border-slate-200'}">${escHtml(label)}</span>`;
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
  if (fechaFiltro) corteHastaFiltro = '';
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
  sincronizarControlesCorteAcumulado();
}

function seleccionarDiaCalendario(val) {
  sincronizarSelectFecha((fechaFiltro === val) ? '' : val);
  cargarDashboard();
}

function seleccionarAsesor(nombre) { const s = document.getElementById('f-asesor'); s.value = (s.value === nombre) ? '' : nombre; cargarDashboard(); }
function seleccionarUsuario(login) { const s = document.getElementById('f-usuario'); s.value = (s.value === login) ? '' : login; cargarDashboard(); }

function limpiarFiltros() {
  corteHastaFiltro = '';
  sincronizarSelectFecha('');
  ['f-corte-hasta', 'sel-mr-corte-dia', 'f-ubi', 'f-zona', 'f-estado-ase', 'f-usuario', 'f-asesor', 'f-linea', 'f-buscar-doc', 'vc-buscar', 'cal-buscar-persona', 'f-buscar-cartera', 'f-sem-cartera', 'f-promo-buscar', 'f-promo-aceite'].forEach(id => {
    const el = document.getElementById(id); if (el) el.value = '';
  });
  sincronizarControlesCorteAcumulado();
  cargarDashboard();
}

function cambiarVista(vista) {
  if (typeof window.cerrarRadarMargen === 'function') {
    window.cerrarRadarMargen();
  } else {
    const _rmPanel = document.getElementById('panel-radar-margen');
    if (_rmPanel) _rmPanel.classList.add('hidden');
  }
  ['panel-consulta-stock', 'panel-transito-almacenes', 'panel-ordenes-compra'].forEach(pid => {
    const p = document.getElementById(pid);
    if (p) p.classList.add('hidden');
  });
  ['nav-consulta-stock', 'nav-transito-almacenes', 'nav-ordenes-compra'].forEach(nid => {
    const nb = document.getElementById(nid);
    if (nb && nb.style.display !== 'none') {
      nb.className = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800 hover:text-white';
    }
  });
  vistaActual = vista;
  toggleMobileSidebar(false);
  document.getElementById('page-title').textContent = TITULOS_VISTA[vista] || 'TRACTO PULSO · Inteligencia Comercial';
  actualizarBreadcrumbERP(vista);
  const esMetasRent = (vista === 'velocimetros' || vista === 'rentabilidad' || vista === 'margen_clientes');
  ['general', 'rentabilidad', 'margen_clientes', 'clientes', 'velocimetros', 'estado15d', 'historico', 'calendario', 'cotizaciones', 'comprobantes', 'promociones', 'mlpricing', 'almacen', 'admin', 'roles_cuentas'].forEach(v => {
    const elVista = document.getElementById('vista-' + v);
    if (elVista) elVista.classList.toggle('hidden', vista !== v);
    const navId = (v === 'roles_cuentas') ? 'nav-roles-cuentas' : ((v === 'margen_clientes') ? 'nav-margen-clientes' : ('nav-' + v));
    const btn = document.getElementById(navId);
    if (!btn) return;
    const ocultoFijo = btn.getAttribute('data-always-hidden') === '1';
    const activo = (v === 'velocimetros') ? (vista === 'velocimetros' || vista === 'rentabilidad') : (vista === v);
    btn.className = (ocultoFijo ? 'hidden ' : '') + (activo
      ? 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition bg-brand-teal text-white'
      : 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800 hover:text-white');
  });
  const barMR = document.getElementById('bar-metas-rentabilidad');
  if (barMR) {
    barMR.classList.toggle('hidden', !esMetasRent);
    const swVel = document.getElementById('sw-mr-vel');
    const swRent = document.getElementById('sw-mr-rent');
    const swMgCli = document.getElementById('sw-mr-mgcli');
    const clsOn = 'px-3.5 py-1.5 rounded-md text-xs font-bold transition bg-brand-dark text-white shadow-sm';
    const clsOff = 'px-3.5 py-1.5 rounded-md text-xs font-bold transition text-slate-600 hover:text-slate-900';
    if (swVel) swVel.className = vista === 'velocimetros' ? clsOn : clsOff;
    if (swRent) swRent.className = vista === 'rentabilidad' ? clsOn : clsOff;
    if (swMgCli) swMgCli.className = vista === 'margen_clientes' ? clsOn : clsOff;
  }
  if (vista === 'rentabilidad' && lastData) renderRentabilidad();
  if (vista === 'margen_clientes' && typeof window.cargarMargenClientes === 'function') window.cargarMargenClientes(true);
  if (vista === 'clientes') cargarClientesAnalytics();
  if (vista === 'velocimetros' && lastData) renderVelocimetros();
  if (vista === 'estado15d' && lastData) renderEstado15d();
  if (vista === 'historico') cargarHistorico();
  if (vista === 'almacen' && typeof cargarVistaAlmacen === 'function') cargarVistaAlmacen();
  if (vista === 'calendario' && lastData) { renderCalendario(); renderMatricesCalendario(); }
  if (vista === 'cotizaciones') {
    if (typeof cerrarDetalleCotizacion === 'function' && !window._vcAbrirDirecto) {
      cerrarDetalleCotizacion();
    }
    if (lastData) renderListaCotizacionesDoc(true);
  }
  if (vista === 'comprobantes' && typeof cargarComprobantesElectronicos === 'function') cargarComprobantesElectronicos();
  if (vista === 'promociones') cargarPromociones();
  if (vista === 'mlpricing' && typeof cargarMLPricingRealtime === 'function') cargarMLPricingRealtime();
  if (vista === 'admin') { cargarAdminReglas(); if (typeof cargarSesionesActivas === 'function') cargarSesionesActivas(); }
  if (vista === 'roles_cuentas' && typeof window.cargarRolesCuentas === 'function') window.cargarRolesCuentas();
  setTimeout(() => Object.values(charts).forEach(c => c && c.resize()), 80);
}

function irAPeriodoMes(periodoKey) {
  document.getElementById('f-periodo').value = periodoKey;
  filtrosInit = false;
  corteHastaFiltro = '';
  sincronizarSelectFecha('');
  cotSeleccionada = null;
  cambiarVista('general');
  cargarDashboard();
}

function abrirCotizacionComoDocumento(nro) {
  window._vcAbrirDirecto = true;
  cambiarVista('cotizaciones');
  window._vcAbrirDirecto = false;
  cargarDocumentoCotizacion(nro);
}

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
  if (fechaFiltro) corteHastaFiltro = '';
  return new URLSearchParams({
    periodo: document.getElementById('f-periodo').value,
    dia: fechaFiltro,
    corte_hasta: corteHastaFiltro || '',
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
  const runPromise = (async () => {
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
    if (data.corte_hasta_activo !== undefined) {
      corteHastaFiltro = String(data.corte_hasta_activo || '');
    }

  const excl = data.reglas_resumen || {};
  const hasExcl = data.reglas_aplicadas && ((excl.filas_cli_excluidas || 0) + (excl.filas_prod_excluidas || 0) > 0);
  const perFmt = escHtml(String(data.periodo || '').replace('_', '-'));
  const syncFmt = escHtml(String(data.ultima_sync || ''));
  const scopeFmt = fechaFiltro
    ? `Subfiltro: ${escHtml(fechaFiltro)}`
    : (corteHastaFiltro ? `Corte: ${escHtml(corteHastaFiltro)} (Meta 100%)` : 'Mes Completo');
  const exclChip = hasExcl
    ? `<span class="hidden md:inline text-slate-300">·</span><span class="hidden md:inline text-slate-500">Excl. ERP: ${fmtInt(excl.filas_cli_excluidas)} cli. / ${fmtInt(excl.filas_prod_excluidas)} prod.</span>`
    : '';
  document.getElementById('sync-info').innerHTML =
    `<span class="inline-flex flex-wrap items-center gap-1.5">` +
    `<span class="font-semibold text-slate-700">${perFmt}</span>` +
    `<span class="text-slate-300">·</span>` +
    `<span>${scopeFmt}</span>` +
    `<span class="text-slate-300">·</span>` +
    `<span class="font-mono text-[10.5px] text-brand-teal font-semibold">Sincr. SQL ${syncFmt}</span>` +
    exclChip +
    `</span>`;
  document.getElementById('sb-sync-time').textContent = `Sincr.: ${data.ultima_sync}`;

  const fTxt = [];
  if (fechaFiltro) fTxt.push(`Fecha: ${fechaFiltro}`);
  if (corteHastaFiltro) fTxt.push(`Corte: ${corteHastaFiltro} (Meta 100%)`);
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

    selP.onchange = () => { filtrosInit = false; corteHastaFiltro = ''; sincronizarSelectFecha(''); cotSeleccionada = null; cargarDashboard(); };
    selD.onchange = () => { fechaFiltro = selD.value; if (fechaFiltro) corteHastaFiltro = ''; sincronizarControlesCorteAcumulado(); cargarDashboard(); };
    ['f-ubi', 'f-zona', 'f-estado-ase', 'f-usuario', 'f-asesor', 'f-linea'].forEach(id => { document.getElementById(id).onchange = cargarDashboard; });
    filtrosInit = true;
  }
  poblarOpcionesCorteAcumulado(data);
  sincronizarControlesCorteAcumulado();

  renderTableroGeneral();
  if (vistaActual === 'velocimetros') renderVelocimetros();
  if (vistaActual === 'mlpricing' && typeof cargarMLPricingRealtime === 'function') await cargarMLPricingRealtime();
  if (vistaActual === 'rentabilidad' && typeof renderRentabilidad === 'function') renderRentabilidad();
  if (vistaActual === 'clientes' && typeof cargarClientesAnalytics === 'function') await cargarClientesAnalytics();
  if (vistaActual === 'estado15d') renderEstado15d();
  if (vistaActual === 'historico') await cargarHistorico();
  if (vistaActual === 'calendario') { renderCalendario(); renderMatricesCalendario(); }
  if (vistaActual === 'cotizaciones') {
    if (typeof cerrarDetalleCotizacion === 'function') cerrarDetalleCotizacion();
    await renderListaCotizacionesDoc(true);
  }
  if (vistaActual === 'promociones') await cargarPromociones();
  })();
  window._dashLoadPromise = runPromise;
  try {
    return await runPromise;
  } finally {
    if (window._dashLoadPromise === runPromise) {
      window._dashLoadPromise = null;
    }
  }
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
