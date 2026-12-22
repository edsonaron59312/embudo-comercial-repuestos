function _reglasNegocioActivasComp() {
  if (typeof aplicarReglas !== 'undefined') return !!aplicarReglas;
  const btn = document.getElementById('btn-toggle-reglas');
  if (btn) return !/OFF/i.test(btn.textContent || '');
  return true;
}

function _actualizarBadgeReglasComp(reglasAplicadas, resumen) {
  const b = document.getElementById('comp-badge-reglas');
  if (!b) return;
  if (reglasAplicadas) {
    const cliEx = Number(resumen?.cli_excluidos || 0);
    const prodAct = Number(resumen?.reglas_prod_activas || 0);
    const detalles = [];
    if (cliEx > 0) detalles.push(`-${cliEx} cli.`);
    if (prodAct > 0) detalles.push(`${prodAct} prod.`);
    b.textContent = detalles.length ? `Reglas Admin: ON (${detalles.join(', ')})` : 'Reglas Admin: ON';
    b.className = 'px-2.5 py-1.5 rounded-lg border border-emerald-200 bg-emerald-50 text-[11px] font-bold text-emerald-800 hover:bg-emerald-100 transition';
  } else {
    b.textContent = 'Reglas Admin: OFF (Bruta)';
    b.className = 'px-2.5 py-1.5 rounded-lg border border-amber-300 bg-amber-50 text-[11px] font-bold text-amber-900 hover:bg-amber-100 transition';
  }
}

let compRawItems = [];
let compCacheItems = [];
let compPage = 1;
let compPageSize = 50;
let compEmpresaActiva = '00000000';
let compCanalActivo = 'MOSTRADOR';
let compVinculadaActiva = 'TODAS';
let compGlobalHooksBound = false;

const COMP_NOMBRES_EMP = {
  '00000000': 'Tracto USA',
  '00000400': 'TRACUSA',
  '00000100': 'GLOBAL BUS',
  'TODAS': 'Todas',
};

const COMP_NOMBRES_CANAL = {
  'MOSTRADOR': 'Mostrador',
  'TALLER': 'Taller',
  'SINIESTROS': 'Siniestros',
  'INTERCOMPANY': 'Intercompany',
  'TODOS': 'Todos',
};

function _normTxtComp(v) {
  return String(v || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .trim()
    .toUpperCase();
}

function _fmtFechaLocal(d) {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

function _obtenerRangoGlobalTablero() {
  const hoy = new Date();
  const hoyStr = _fmtFechaLocal(hoy);
  const hoyYM = hoyStr.slice(0, 7);

  const selPer = document.getElementById('f-periodo');
  const selDia = document.getElementById('f-dia');
  const rawPer = String(selPer?.value || '').trim();
  const diaSel = String(
    (typeof fechaFiltro !== 'undefined' && fechaFiltro) ? fechaFiltro : (selDia?.value || '')
  ).trim();

  if (diaSel && diaSel.includes('..')) {
    const partes = diaSel.split('..');
    if (partes[0] && /^20\d{2}-\d{2}-\d{2}$/.test(partes[0])) {
      return { desde: partes[0], hasta: partes[1] || partes[0], key: `${rawPer}|${diaSel}` };
    }
  }

  if (/^20\d{2}-\d{2}-\d{2}$/.test(diaSel)) {
    return { desde: diaSel, hasta: diaSel, key: `${rawPer}|${diaSel}` };
  }

  if (/^20\d{2}-\d{2}$/.test(diaSel)) {
    const [aSub, mSub] = diaSel.split('-').map(Number);
    const ultSub = _fmtFechaLocal(new Date(aSub, mSub, 0));
    return {
      desde: `${diaSel}-01`,
      hasta: diaSel === hoyYM ? hoyStr : ultSub,
      key: `${rawPer}|${diaSel}`,
    };
  }

  const upPer = rawPer.toUpperCase();
  if (upPer.startsWith('ANIO_')) {
    const anioSel = upPer.replace('ANIO_', '');
    if (/^20\d{2}$/.test(anioSel)) {
      const hastaAnio = anioSel === String(hoy.getFullYear()) ? hoyStr : `${anioSel}-12-31`;
      return { desde: `${anioSel}-01-01`, hasta: hastaAnio, key: `${rawPer}|${diaSel}` };
    }
  }
  if (upPer === 'HISTORICO') {
    return { desde: '2025-01-01', hasta: hoyStr, key: `${rawPer}|${diaSel}` };
  }

  let ym = rawPer.replace('_', '-');
  if (!/^20\d{2}-\d{2}$/.test(ym)) ym = hoyYM;

  const [anioNum, mesNum] = ym.split('-').map(Number);
  const ultimoDiaMes = _fmtFechaLocal(new Date(anioNum, mesNum, 0));
  const desde = `${ym}-01`;
  const hasta = ym === hoyYM ? hoyStr : ultimoDiaMes;

  return { desde, hasta, key: `${rawPer}|${diaSel}` };
}

function _leerFiltrosGlobalesTopbar() {
  const selUbi = document.getElementById('f-ubi');
  const selZona = document.getElementById('f-zona');
  const selEst = document.getElementById('f-estado-ase');
  const selAse = document.getElementById('f-asesor');

  const ubiRaw = _normTxtComp(selUbi?.value || '');
  const zonaRaw = _normTxtComp(selZona?.value || '');
  const estRaw = _normTxtComp(selEst?.value || '');
  const aseValRaw = _normTxtComp(selAse?.value || '');
  const aseTxtRaw = _normTxtComp(selAse && selAse.selectedIndex >= 0 ? selAse.options[selAse.selectedIndex].textContent : '');

  const ignorable = s => !s || s === 'TODAS' || s === 'TODOS' || s.startsWith('TODAS ') || s.startsWith('TODOS ') || s.includes('ACTIVOS E INACTIVOS');

  return {
    ubi: ignorable(ubiRaw) ? '' : ubiRaw,
    zona: ignorable(zonaRaw) ? '' : zonaRaw,
    estado: ignorable(estRaw) ? '' : estRaw,
    asesorVal: ignorable(aseValRaw) ? '' : aseValRaw,
    asesorTxt: ignorable(aseValRaw) || ignorable(aseTxtRaw) ? '' : aseTxtRaw,
  };
}

function _sincronizarComprobantesConTopbar(forzarRecargaFechas) {
  const vista = document.getElementById('vista-comprobantes');
  if (!vista || vista.classList.contains('hidden')) return;

  const fDesde = document.getElementById('comp-f-desde');
  const fHasta = document.getElementById('comp-f-hasta');
  const rango = _obtenerRangoGlobalTablero();

  if (forzarRecargaFechas || (fDesde && !fDesde.dataset.manualEdit && fDesde.dataset.syncedKey !== rango.key)) {
    if (fDesde) {
      fDesde.dataset.manualEdit = '';
      fDesde.value = rango.desde;
      fDesde.dataset.syncedKey = rango.key;
    }
    if (fHasta) fHasta.value = rango.hasta;
    cargarComprobantesElectronicos();
    return;
  }

  compPage = 1;
  aplicarFiltroCanalLocal();
}

function _enlazarHooksGlobalesComprobantes() {
  if (compGlobalHooksBound) return;
  compGlobalHooksBound = true;

  ['f-periodo', 'f-dia'].forEach(id => {
    const el = document.getElementById(id);
    if (el) {
      el.addEventListener('change', () => {
        const fDesde = document.getElementById('comp-f-desde');
        if (fDesde) fDesde.dataset.manualEdit = '';
        setTimeout(() => _sincronizarComprobantesConTopbar(true), 40);
      });
    }
  });

  ['f-ubi', 'f-zona', 'f-estado-ase', 'f-asesor'].forEach(id => {
    const el = document.getElementById(id);
    if (el) {
      el.addEventListener('change', () => {
        setTimeout(() => _sincronizarComprobantesConTopbar(false), 30);
      });
    }
  });

  if (typeof window.toggleReglasNegocio === 'function' && !window.toggleReglasNegocio._compWrapped) {
    const origToggleReglas = window.toggleReglasNegocio;
    window.toggleReglasNegocio = function (...args) {
      const r = origToggleReglas.apply(this, args);
      const vista = document.getElementById('vista-comprobantes');
      if (vista && !vista.classList.contains('hidden')) {
        setTimeout(() => cargarComprobantesElectronicos(), 40);
      }
      return r;
    };
    window.toggleReglasNegocio._compWrapped = true;
  }

  if (typeof window.limpiarFiltros === 'function' && !window.limpiarFiltros._compWrapped) {
    const origLimpiar = window.limpiarFiltros;
    window.limpiarFiltros = function (...args) {
      const r = origLimpiar.apply(this, args);
      setTimeout(() => _sincronizarComprobantesConTopbar(true), 90);
      return r;
    };
    window.limpiarFiltros._compWrapped = true;
  }

  document.addEventListener('click', (ev) => {
    const vista = document.getElementById('vista-comprobantes');
    if (!vista || vista.classList.contains('hidden')) return;
    const btn = ev.target?.closest?.('button');
    if (!btn) return;
    const txt = (btn.textContent || '').trim();
    if (btn.id === 'btn-limpiar-filtros' || /Quitar todos/i.test(txt) || (btn.closest && btn.closest('#chips-filtros, #active-filters, #filtros-activos'))) {
      setTimeout(() => _sincronizarComprobantesConTopbar(false), 90);
    }
  });
}

function _actualizarEstilosBotonesComprobantes(fg) {
  document.querySelectorAll('[data-comp-emp]').forEach(btn => {
    const activo = btn.getAttribute('data-comp-emp') === compEmpresaActiva;
    btn.className = activo
      ? 'px-3 py-1.5 rounded-lg text-xs font-bold bg-slate-900 text-white shadow-sm transition'
      : 'px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-100 text-slate-700 hover:bg-slate-200 transition';
  });

  document.querySelectorAll('[data-comp-canal]').forEach(btn => {
    const cod = btn.getAttribute('data-comp-canal');
    const activo = cod === compCanalActivo;
    btn.className = activo
      ? 'px-3 py-1.5 rounded-lg text-xs font-bold bg-brand-teal text-white shadow-sm transition'
      : 'px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-100 text-slate-700 hover:bg-slate-200 transition';
    const badge = document.getElementById('comp-cnt-' + cod);
    if (badge) {
      badge.className = activo
        ? 'ml-1 px-1.5 py-0.5 rounded bg-white/25 text-white text-[10px] font-extrabold'
        : 'ml-1 px-1.5 py-0.5 rounded bg-slate-200 text-slate-700 text-[10px] font-bold';
    }
  });

  const subInter = document.getElementById('comp-subfiltro-inter');
  if (subInter) {
    subInter.classList.toggle('hidden', compCanalActivo !== 'INTERCOMPANY');
    subInter.classList.toggle('flex', compCanalActivo === 'INTERCOMPANY');
  }

  document.querySelectorAll('[data-comp-vinc]').forEach(btn => {
    const activo = btn.getAttribute('data-comp-vinc') === compVinculadaActiva;
    btn.className = activo
      ? 'px-2.5 py-1 rounded text-[11px] font-bold bg-amber-800 text-white shadow-sm'
      : 'px-2.5 py-1 rounded text-[11px] font-semibold bg-white text-amber-900 border border-amber-300 hover:bg-amber-100';
  });

  const elCtx = document.getElementById('comp-kpi-contexto');
  if (elCtx) {
    const partes = [
      COMP_NOMBRES_EMP[compEmpresaActiva] || compEmpresaActiva,
      COMP_NOMBRES_CANAL[compCanalActivo] || compCanalActivo,
    ];
    if (fg) {
      if (fg.asesorTxt) partes.push(fg.asesorTxt);
      else if (fg.zona) partes.push(fg.zona);
      else if (fg.ubi) partes.push(fg.ubi);
    }
    elCtx.textContent = partes.join(' | ');
  }
}

function seleccionarEmpresaComprobantes(nuevaEmp) {
  const prevEmp = compEmpresaActiva;
  compEmpresaActiva = nuevaEmp || '00000000';
  if (compEmpresaActiva === '00000000' && prevEmp !== '00000000' && compCanalActivo === 'TODOS') {
    compCanalActivo = 'MOSTRADOR';
  }
  _actualizarEstilosBotonesComprobantes(_leerFiltrosGlobalesTopbar());
  cargarComprobantesElectronicos();
}

function seleccionarCanalComprobantes(nuevoCanal) {
  compCanalActivo = nuevoCanal || 'MOSTRADOR';
  if (compCanalActivo !== 'INTERCOMPANY') {
    compVinculadaActiva = 'TODAS';
  }
  compPage = 1;
  aplicarFiltroCanalLocal();
}

function seleccionarVinculadaIntercompany(nuevaVinc) {
  compVinculadaActiva = nuevaVinc || 'TODAS';
  compPage = 1;
  aplicarFiltroCanalLocal();
}

function initFiltrosComprobantes() {
  _enlazarHooksGlobalesComprobantes();

  const fBuscar = document.getElementById('comp-f-buscar');
  if (fBuscar) {
    if (!fBuscar.dataset.antiAutofillBound) {
      fBuscar.dataset.antiAutofillBound = '1';
      fBuscar.addEventListener('input', () => {
        fBuscar.dataset.userTyped = fBuscar.value ? '1' : '';
      });
    }
    if (!fBuscar.dataset.userTyped && fBuscar.value) {
      fBuscar.value = '';
    }
  }

  const fDesde = document.getElementById('comp-f-desde');
  const fHasta = document.getElementById('comp-f-hasta');
  if (!fDesde || !fHasta) return;

  if (!fDesde.dataset.manualBound) {
    fDesde.dataset.manualBound = '1';
    const markManual = () => { fDesde.dataset.manualEdit = '1'; };
    fDesde.addEventListener('change', markManual);
    fHasta.addEventListener('change', markManual);
  }

  const rango = _obtenerRangoGlobalTablero();
  if (!fDesde.value || !fHasta.value || (!fDesde.dataset.manualEdit && fDesde.dataset.syncedKey !== rango.key)) {
    fDesde.value = rango.desde;
    fHasta.value = rango.hasta;
    fDesde.dataset.syncedKey = rango.key;
  }

  _actualizarEstilosBotonesComprobantes(_leerFiltrosGlobalesTopbar());
}

function _coincideAsesorGlobal(it, fg) {
  if (!fg.asesorVal && !fg.asesorTxt) return true;
  const codItem = _normTxtComp(it.vendedor_cod || '');
  const codItemUnpad = codItem.replace(/^0+/, '') || codItem;
  const nomItem = _normTxtComp(it.vendedor || '');

  const v = fg.asesorVal;
  const vPad = /^\d+$/.test(v) ? v.padStart(3, '0') : v;
  const vUnpad = v.replace(/^0+/, '') || v;

  if (v && (codItem === v || codItem === vPad || codItemUnpad === vUnpad || nomItem === v)) {
    return true;
  }
  if (fg.asesorTxt && (nomItem === fg.asesorTxt || nomItem.includes(fg.asesorTxt) || fg.asesorTxt.includes(nomItem))) {
    return true;
  }
  return false;
}

function aplicarFiltroCanalLocal() {
  const fg = _leerFiltrosGlobalesTopbar();

  // 1. Aplicar filtros globales del encabezado sobre compRawItems
  const baseGlobal = (compRawItems || []).filter(it => {
    if (fg.ubi && _normTxtComp(it.ubi || '') !== fg.ubi) return false;
    if (fg.zona && _normTxtComp(it.zona || '') !== fg.zona) return false;
    if (fg.estado && _normTxtComp(it.estado_asesor || 'ACTIVO') !== fg.estado) return false;
    if (!_coincideAsesorGlobal(it, fg)) return false;
    return true;
  });

  // 2. Recalcular badges de cada canal ya cruzados con los filtros globales
  const cnts = { MOSTRADOR: 0, TALLER: 0, SINIESTROS: 0, INTERCOMPANY: 0, TODOS: baseGlobal.length };
  baseGlobal.forEach(it => {
    if (cnts[it.canal] !== undefined) cnts[it.canal] += 1;
  });
  Object.keys(cnts).forEach(k => {
    const el = document.getElementById('comp-cnt-' + k);
    if (el) el.textContent = Number(cnts[k] || 0).toLocaleString('en-US');
  });

  // Si la empresa secundaria o un asesor elegido no tiene nada en Mostrador pero si en Todos, ajustar automaticamente
  if (compEmpresaActiva !== '00000000' && compCanalActivo === 'MOSTRADOR' && cnts.MOSTRADOR === 0 && cnts.TODOS > 0) {
    compCanalActivo = 'TODOS';
  }

  _actualizarEstilosBotonesComprobantes(fg);

  // 3. Filtrar por Canal y sub-filtro Intercompany
  let filtrados = baseGlobal;
  if (compCanalActivo && compCanalActivo !== 'TODOS') {
    filtrados = filtrados.filter(it => it.canal === compCanalActivo);
  }
  if (compCanalActivo === 'INTERCOMPANY' && compVinculadaActiva !== 'TODAS') {
    filtrados = filtrados.filter(it => it.vinculada_grupo === compVinculadaActiva);
  }

  compCacheItems = filtrados;

  let totVenUsd = 0;
  let totNcUsd = 0;
  let totVenPen = 0;
  let totNcPen = 0;

  compCacheItems.forEach(it => {
    const mto = Number(it.subtotal || 0);
    const esNc = it.tipo === 'NC';
    const esPen = it.moneda === 'PEN';
    if (esNc) {
      if (esPen) totNcPen += Math.abs(mto);
      else totNcUsd += Math.abs(mto);
    } else {
      if (esPen) totVenPen += mto;
      else totVenUsd += mto;
    }
  });

  const totNetoUsd = totVenUsd - totNcUsd;
  const totNetoPen = totVenPen - totNcPen;

  const elDocs = document.getElementById('comp-kpi-docs');
  const elVen = document.getElementById('comp-kpi-ventas');
  const elNc = document.getElementById('comp-kpi-nc');
  const elNeto = document.getElementById('comp-kpi-neto');
  const elVenPen = document.getElementById('comp-kpi-ventas-pen');
  const elNcPen = document.getElementById('comp-kpi-nc-pen');
  const elNetoPen = document.getElementById('comp-kpi-neto-pen');

  if (elDocs) elDocs.textContent = fmtInt(compCacheItems.length);
  if (elVen) elVen.textContent = fmtUSD(totVenUsd);
  if (elNc) elNc.textContent = fmtUSD(totNcUsd);
  if (elNeto) elNeto.textContent = fmtUSD(totNetoUsd);

  if (elVenPen) {
    elVenPen.textContent = totVenPen > 0 ? `+ S/ ${totVenPen.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} PEN` : '';
    elVenPen.classList.toggle('hidden', totVenPen <= 0);
  }
  if (elNcPen) {
    elNcPen.textContent = totNcPen > 0 ? `+ S/ ${totNcPen.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} PEN` : '';
    elNcPen.classList.toggle('hidden', totNcPen <= 0);
  }
  if (elNetoPen) {
    const absNetoPen = Math.abs(totNetoPen);
    const sigPen = totNetoPen < 0 ? '-' : '+ ';
    elNetoPen.textContent = absNetoPen > 0.005 ? `${sigPen}S/ ${absNetoPen.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} PEN` : '';
    elNetoPen.classList.toggle('hidden', absNetoPen <= 0.005);
  }

  renderTablaComprobantes(compCacheItems, cnts.TODOS);
}

async function cargarComprobantesElectronicos() {
  initFiltrosComprobantes();
  const fDesde = (document.getElementById('comp-f-desde')?.value || '').trim();
  const fHasta = (document.getElementById('comp-f-hasta')?.value || '').trim();
  const tipo = (document.getElementById('comp-f-tipo')?.value || '').trim();
  const buscar = (document.getElementById('comp-f-buscar')?.value || '').trim();
  const soloRep = document.getElementById('comp-f-solo-repuestos')?.checked !== false ? '1' : '0';
  const tbody = document.getElementById('comp-tbody');
  const pagDiv = document.getElementById('comp-paginacion');
  if (tbody) {
    tbody.innerHTML = '<tr><td colspan="9" class="p-6 text-center text-xs text-slate-400">Consultando comprobantes en Spring ERP...</td></tr>';
  }
  if (pagDiv) pagDiv.innerHTML = '';

  try {
    const qs = new URLSearchParams({
      fecha_desde: fDesde,
      fecha_hasta: fHasta,
      tipo: tipo,
      buscar: buscar,
      compania: compEmpresaActiva,
      canal: 'TODOS',
      solo_repuestos: soloRep,
      reglas: _reglasNegocioActivasComp() ? '1' : '0',
      limite: '15000',
    });
    const res = await fetch('/api/dashboard/comprobantes-electronicos?' + qs.toString());
    const data = await res.json();
    if (!res.ok || data.detail) {
      throw new Error(data.detail || 'Error al consultar comprobantes');
    }

    compRawItems = data.items || [];
    compPage = 1;
    aplicarFiltroCanalLocal();
  } catch (err) {
    if (tbody) {
      tbody.innerHTML = `<tr><td colspan="9" class="p-6 text-center text-xs text-rose-600">${escHtml(err.message || 'Error cargando comprobantes')}</td></tr>`;
    }
  }
}

function cambiarTamanoPaginaComprobantes(nuevoTam) {
  const n = parseInt(nuevoTam, 10);
  if (n > 0) {
    compPageSize = n;
    compPage = 1;
    renderTablaComprobantes(compCacheItems);
  }
}

function cambiarPaginaComprobantes(nuevaPag) {
  const totalPages = Math.max(1, Math.ceil((compCacheItems || []).length / compPageSize));
  compPage = Math.min(Math.max(1, nuevaPag), totalPages);
  renderTablaComprobantes(compCacheItems);
  const tbl = document.getElementById('comp-tbody')?.closest('table');
  if (tbl) {
    tbl.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
}

function _generarBotonesPaginas(actual, total) {
  const paginas = [];
  const ini = Math.max(1, actual - 2);
  const fin = Math.min(total, actual + 2);
  for (let p = ini; p <= fin; p++) {
    const activo = p === actual;
    const cls = activo
      ? 'px-2.5 py-1 rounded border border-slate-900 bg-slate-900 text-white font-bold'
      : 'px-2.5 py-1 rounded border border-slate-300 bg-white text-slate-700 hover:bg-slate-100 font-semibold';
    paginas.push(`<button type="button" onclick="cambiarPaginaComprobantes(${p})" class="${cls}">${p}</button>`);
  }
  return paginas.join('');
}

function _badgeCanalFila(canal) {
  if (canal === 'MOSTRADOR') return '<span class="px-1.5 py-0.5 rounded bg-teal-50 text-teal-800 border border-teal-200 text-[9px] font-bold">MOSTRADOR</span>';
  if (canal === 'TALLER') return '<span class="px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-800 border border-indigo-200 text-[9px] font-bold">TALLER</span>';
  if (canal === 'SINIESTROS') return '<span class="px-1.5 py-0.5 rounded bg-purple-50 text-purple-800 border border-purple-200 text-[9px] font-bold">SINIESTROS</span>';
  if (canal === 'INTERCOMPANY') return '<span class="px-1.5 py-0.5 rounded bg-amber-50 text-amber-900 border border-amber-300 text-[9px] font-bold">INTERCOMPANY</span>';
  return '<span class="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 text-[9px] font-bold">OTROS</span>';
}

function renderTablaComprobantes(items, totalOtrosCanales) {
  const tbody = document.getElementById('comp-tbody');
  const pagDiv = document.getElementById('comp-paginacion');
  if (!tbody) return;
  if (!items || items.length === 0) {
    let extra = '';
    if (totalOtrosCanales > 0 && compCanalActivo !== 'TODOS') {
      extra = ` <button type="button" onclick="seleccionarCanalComprobantes('TODOS')" class="ml-2 px-2.5 py-1 rounded bg-slate-800 text-white font-semibold hover:opacity-90">Ver los ${totalOtrosCanales} en Todos</button>`;
    }
    tbody.innerHTML = `<tr><td colspan="9" class="p-8 text-center text-xs text-slate-400">No se encontraron comprobantes para los filtros seleccionados.${extra}</td></tr>`;
    if (pagDiv) pagDiv.innerHTML = '';
    return;
  }

  const totalItems = items.length;
  const totalPages = Math.max(1, Math.ceil(totalItems / compPageSize));
  if (compPage > totalPages) compPage = totalPages;
  const ini = (compPage - 1) * compPageSize;
  const fin = Math.min(ini + compPageSize, totalItems);
  const pageItems = items.slice(ini, fin);

  const badgeTipo = t => {
    if (t === 'NC') return '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-700">NC</span>';
    if (t === 'ND') return '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-800">ND</span>';
    if (t === 'BV') return '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-sky-100 text-sky-800">BV</span>';
    return '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800">FA</span>';
  };

  tbody.innerHTML = pageItems.map(it => {
    const simb = it.moneda === 'PEN' ? 'S/ ' : '$';
    const clsTot = it.tipo === 'NC' ? 'text-rose-700' : 'text-slate-900';
    const empTag = compEmpresaActiva === 'TODAS'
      ? `<div class="text-[9px] font-semibold text-slate-400">${escHtml(it.compania_nom || '')}</div>`
      : '';
    return `
      <tr class="hover:bg-slate-50 transition border-b border-slate-100">
        <td class="p-2.5 text-center">${badgeTipo(it.tipo)}</td>
        <td class="p-2.5 font-mono text-xs font-bold text-slate-800 whitespace-nowrap">${escHtml(it.nro_documento)}${empTag}</td>
        <td class="p-2.5 text-xs text-slate-600 whitespace-nowrap">${escHtml(it.fecha_emision || '')}</td>
        <td class="p-2.5 font-mono text-xs text-slate-600 whitespace-nowrap">${escHtml(it.ruc || '')}</td>
        <td class="p-2.5 text-xs font-medium text-slate-800 max-w-[260px] truncate" title="${escHtml(it.cliente || '')}">${escHtml(it.cliente || '')}</td>
        <td class="p-2.5 text-xs text-slate-700 whitespace-nowrap">
          <div class="flex items-center gap-1.5">
            ${_badgeCanalFila(it.canal)}
            <span>${escHtml(it.vendedor || '')}</span>
          </div>
        </td>
        <td class="p-2.5 font-mono text-[11px] text-slate-500 whitespace-nowrap">${escHtml(it.pedido || '')}</td>
        <td class="p-2.5 text-xs text-right font-bold ${clsTot} whitespace-nowrap">${simb}${Number(it.subtotal || 0).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2})}</td>
        <td class="p-2.5 text-center whitespace-nowrap">
          <div class="inline-flex items-center rounded overflow-hidden border border-slate-300">
            <button type="button" onclick="descargarFacturaPDF('${escHtml(it.comprobante)}', 0)" title="Ver PDF"
              class="px-2 py-1 text-[11px] font-semibold bg-white text-slate-700 hover:bg-sky-50 hover:text-sky-800 transition">Ver PDF</button>
            <button type="button" onclick="descargarFacturaPDF('${escHtml(it.comprobante)}', 1)" title="Descargar PDF"
              class="px-2 py-1 text-[11px] font-semibold bg-slate-100 text-slate-700 border-l border-slate-300 hover:bg-slate-200 transition">Descargar</button>
          </div>
        </td>
      </tr>
    `;
  }).join('');

  if (pagDiv) {
    const fAnt = pageItems[pageItems.length - 1]?.fecha_emision?.slice(0, 10) || '';
    const fRec = pageItems[0]?.fecha_emision?.slice(0, 10) || '';
    pagDiv.innerHTML = `
      <div class="flex flex-wrap items-center gap-2">
        <span>Mostrando <b>${ini + 1}-${fin}</b> de <b>${totalItems.toLocaleString('en-US')}</b> comprobantes (${escHtml(fAnt)} a ${escHtml(fRec)})</span>
        <select onchange="cambiarTamanoPaginaComprobantes(this.value)" class="px-2 py-1 rounded border border-slate-300 bg-white text-xs font-semibold text-slate-700">
          <option value="50" ${compPageSize === 50 ? 'selected' : ''}>50 por pagina</option>
          <option value="100" ${compPageSize === 100 ? 'selected' : ''}>100 por pagina</option>
          <option value="200" ${compPageSize === 200 ? 'selected' : ''}>200 por pagina</option>
        </select>
      </div>
      <div class="inline-flex flex-wrap items-center gap-1">
        <button type="button" onclick="cambiarPaginaComprobantes(1)" ${compPage <= 1 ? 'disabled' : ''}
          class="px-2 py-1 rounded border border-slate-300 bg-white hover:bg-slate-100 disabled:opacity-40 font-semibold">Inicio</button>
        <button type="button" onclick="cambiarPaginaComprobantes(${compPage - 1})" ${compPage <= 1 ? 'disabled' : ''}
          class="px-2.5 py-1 rounded border border-slate-300 bg-white hover:bg-slate-100 disabled:opacity-40 font-semibold">Anterior</button>
        ${_generarBotonesPaginas(compPage, totalPages)}
        <button type="button" onclick="cambiarPaginaComprobantes(${compPage + 1})" ${compPage >= totalPages ? 'disabled' : ''}
          class="px-2.5 py-1 rounded border border-slate-300 bg-white hover:bg-slate-100 disabled:opacity-40 font-semibold">Siguiente</button>
        <button type="button" onclick="cambiarPaginaComprobantes(${totalPages})" ${compPage >= totalPages ? 'disabled' : ''}
          class="px-2 py-1 rounded border border-slate-300 bg-white hover:bg-slate-100 disabled:opacity-40 font-semibold">Final (${totalPages})</button>
      </div>
    `;
  }
}

window.exportarComprobantesExcel = async function () {
  if (!compCacheItems || !compCacheItems.length) {
    if (typeof mostrarToast === 'function') mostrarToast('No hay comprobantes filtrados para exportar.', 'warn');
    return;
  }

  const fDesde = (document.getElementById('comp-f-desde')?.value || '').trim();
  const fHasta = (document.getElementById('comp-f-hasta')?.value || '').trim();
  const tipo = (document.getElementById('comp-f-tipo')?.value || '').trim();
  const buscar = (document.getElementById('comp-f-buscar')?.value || '').trim();
  const soloRep = document.getElementById('comp-f-solo-repuestos')?.checked !== false;
  const fg = _leerFiltrosGlobalesTopbar();

  const empLbl = COMP_NOMBRES_EMP[compEmpresaActiva] || compEmpresaActiva;
  const canalLbl = (COMP_NOMBRES_CANAL[compCanalActivo] || compCanalActivo)
    + (compCanalActivo === 'INTERCOMPANY' && compVinculadaActiva !== 'TODAS' ? ` (${compVinculadaActiva})` : '');

  const filtrosPartes = [
    `Empresa: ${empLbl}`,
    `Canal: ${canalLbl}`,
    `Rango: ${fDesde} al ${fHasta}`,
    `Tipo: ${tipo || 'Todos'}`,
    `Solo Repuestos: ${soloRep ? 'SI' : 'NO'}`,
    `Reglas Negocio: ${_reglasNegocioActivasComp() ? 'ON' : 'OFF'}`,
  ];
  if (fg.ubi) filtrosPartes.push(`Ubi: ${fg.ubi}`);
  if (fg.zona) filtrosPartes.push(`Zona: ${fg.zona}`);
  if (fg.estado) filtrosPartes.push(`Estado: ${fg.estado}`);
  if (fg.asesorTxt || fg.asesorVal) filtrosPartes.push(`Asesor: ${fg.asesorTxt || fg.asesorVal}`);
  if (buscar) filtrosPartes.push(`Busqueda: ${buscar}`);

  let totVenUsd = 0, totNcUsd = 0, totVenPen = 0, totNcPen = 0;
  const resumenMap = {};

  const filasDet = compCacheItems.map(it => {
    const mto = Number(it.subtotal || 0);
    const esNc = it.tipo === 'NC';
    const esPen = it.moneda === 'PEN';
    const netoSigno = esNc ? -Math.abs(mto) : Math.abs(mto);

    if (esNc) {
      if (esPen) totNcPen += Math.abs(mto);
      else totNcUsd += Math.abs(mto);
    } else {
      if (esPen) totVenPen += Math.abs(mto);
      else totVenUsd += Math.abs(mto);
    }

    const rKey = `${it.canal || 'OTROS'}|${it.tipo || 'FA'}`;
    if (!resumenMap[rKey]) {
      resumenMap[rKey] = { canal: it.canal || 'OTROS', tipo: it.tipo || 'FA', docs: 0, usd: 0, pen: 0 };
    }
    resumenMap[rKey].docs += 1;
    if (esPen) resumenMap[rKey].pen += netoSigno;
    else resumenMap[rKey].usd += netoSigno;

    const strMonto = esPen
      ? `S/ ${Math.abs(mto).toFixed(2)}`
      : `$${Math.abs(mto).toFixed(2)}`;
    const strNeto = esPen
      ? `${netoSigno < 0 ? '-' : ''}S/ ${Math.abs(netoSigno).toFixed(2)}`
      : `${netoSigno < 0 ? '-' : ''}$${Math.abs(netoSigno).toFixed(2)}`;

    return [
      it.compania_nom || empLbl,
      it.tipo || 'FA',
      it.nro_documento || '',
      it.comprobante || '',
      it.fecha_emision || '',
      it.ruc || '',
      it.cliente || '',
      it.canal || '',
      it.vendedor_cod || '',
      it.vendedor || '',
      it.zona || '',
      it.ubi || '',
      it.pedido || '',
      it.moneda || 'USD',
      strMonto,
      strNeto,
    ];
  });

  const totNetoUsd = totVenUsd - totNcUsd;
  const totNetoPen = totVenPen - totNcPen;
  if (totVenUsd > 0 || totNcUsd > 0) {
    filasDet.push([
      `TOTAL NETO USD (${compCacheItems.length.toLocaleString('en-US')} comprobantes)`,
      '', '', '', '', '', '', '', '', '', '', '', '', 'USD',
      `$${totVenUsd.toFixed(2)}`,
      `${totNetoUsd < 0 ? '-' : ''}$${Math.abs(totNetoUsd).toFixed(2)}`,
    ]);
  }
  if (totVenPen > 0 || totNcPen > 0) {
    filasDet.push([
      'TOTAL NETO SOLES (PEN)',
      '', '', '', '', '', '', '', '', '', '', '', '', 'PEN',
      `S/ ${totVenPen.toFixed(2)}`,
      `${totNetoPen < 0 ? '-' : ''}S/ ${Math.abs(totNetoPen).toFixed(2)}`,
    ]);
  }

  let kpisTxt = `RESUMEN EJECUTIVO   |   Comprobantes: ${compCacheItems.length.toLocaleString('en-US')}   |   Facturas/BV USD: ${fmtUSD(totVenUsd)}   |   NC USD: ${fmtUSD(totNcUsd)}   |   Facturado Neto USD: ${fmtUSD(totNetoUsd)}`;
  if (totVenPen > 0 || totNcPen > 0) {
    kpisTxt += `   |   Neto PEN: S/ ${totNetoPen.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  const filasRes = Object.values(resumenMap)
    .sort((a, b) => a.canal.localeCompare(b.canal) || a.tipo.localeCompare(b.tipo))
    .map(g => [
      g.canal,
      g.tipo,
      g.docs,
      `${g.usd < 0 ? '-' : ''}$${Math.abs(g.usd).toFixed(2)}`,
      `${g.pen < 0 ? '-' : ''}S/ ${Math.abs(g.pen).toFixed(2)}`,
    ]);
  filasRes.push([
    'TOTAL GENERAL',
    '',
    compCacheItems.length,
    `${totNetoUsd < 0 ? '-' : ''}$${Math.abs(totNetoUsd).toFixed(2)}`,
    `${totNetoPen < 0 ? '-' : ''}S/ ${Math.abs(totNetoPen).toFixed(2)}`,
  ]);

  if (typeof window.enviarPayloadExcelModulo === 'function') {
    await window.enviarPayloadExcelModulo({
      titulo: 'Listado de Comprobantes Electronicos',
      subtitulo: filtrosPartes.join('   •   '),
      nombre_archivo: `Comprobantes_${empLbl}_${fDesde}_${fHasta}`,
      hojas: [
        {
          nombre: 'Comprobantes_Electronicos',
          kpis_texto: kpisTxt,
          columnas: [
            'Empresa', 'Tipo', 'Comprobante', 'ID ERP', 'Fecha Emision',
            'RUC / DNI', 'Cliente', 'Canal', 'Cod Vend.', 'Vendedor',
            'Sede', 'Region', 'Pedido', 'Moneda', 'Valor Venta (Sin IGV)', 'Neto Contable',
          ],
          filas: filasDet,
        },
        {
          nombre: 'Resumen_Canal_Tipo',
          kpis_texto: kpisTxt,
          columnas: ['Canal Comercial', 'Tipo Doc', 'Cantidad Docs', 'Neto USD (Sin IGV)', 'Neto PEN (Sin IGV)'],
          filas: filasRes,
        },
      ],
    });
  }
};
