const META_MG_INDIV_VEL = {
  '575': 42.90, '576': 35.10, '021': 38.20, '895': 49.10,
  '449': 41.20, '010': 35.60, '069': 45.30, '941': 40.90,
  '361': 38.50, '569': 32.50, '042': 43.00, '947': 41.84,
  '999': 41.84, '946': 36.80, '461': 40.70, '896': 40.20, '942': 37.10
};

let velUbiActiva = 'CENTRO';
let velModoEscala = 'meta';
let velFiltroEstado = 'todos';
let velOrden = 'facturado';
let velVistaCompacta = false;
const VEL_CODS_EXCLUIDOS = new Set(['001', '030', '947']);
const VEL_ORDEN_UBI = { CENTRO: 1, NORTE: 2, SUR: 3 };

function _aplicarCuotaNuevoVel(lista, all) {
  const base = (all || []).filter(x => Number(x.Meta_Mes_USD || 0) > 0 && Number(x.Meta_Esperada_USD || 0) > 0);
  const sumM = base.reduce((s, x) => s + Number(x.Meta_Mes_USD || 0), 0);
  const sumE = base.reduce((s, x) => s + Number(x.Meta_Esperada_USD || 0), 0);
  const factor = sumM > 0 ? (sumE / sumM) : 0;

  return lista.map(r => {
    const cod = String(r.Cod_Asesor_Norm || '').trim();
    const perCuota = String((lastData && lastData.periodo) || (document.getElementById('f-periodo') || {}).value || '2026-11').replace('_', '-');
    if (cod === '999' && perCuota >= '2026-11') {
      const hayDia = Boolean((document.getElementById('f-dia') || {}).value);
      const fTot = (lastData && lastData.meta_factor_tot !== undefined) ? Number(lastData.meta_factor_tot) : 1;
      const fEsp = (lastData && lastData.meta_factor_esp !== undefined) ? Number(lastData.meta_factor_esp) : factor;
      const baseMes = Number((25000 * (hayDia ? fTot : 1)).toFixed(2));
      const baseEsp = Number((25000 * fEsp).toFixed(2));
      const mMes = Number(r.Meta_Mes_USD || 0) > 0 ? Number(r.Meta_Mes_USD) : baseMes;
      const mEsp = Number(r.Meta_Esperada_USD || 0) > 0 ? Number(r.Meta_Esperada_USD) : (hayDia ? baseMes : baseEsp);
      return Object.assign({}, r, {
        Asesor: 'Asesor Nuevo',
        Ubi: 'NORTE',
        Zona: r.Zona || 'Trujillo',
        Meta_Mes_USD: mMes,
        Meta_Esperada_USD: mEsp
      });
    }
    return r;
  });
}

function _velMgInfo(r, fac) {
  const cod = String(r.Cod_Asesor_Norm || '').trim();
  const metaMg = (Number(r.Meta_Mg_Pct || 0) > 0) ? Number(r.Meta_Mg_Pct) : (META_MG_INDIV_VEL[cod] !== undefined ? META_MG_INDIV_VEL[cod] : 40.0);
  const _mgRaw = (r.Oficial_Margen_Pct !== undefined && r.Oficial_Margen_Pct !== null && Number(r.Oficial_Margen_Pct) !== 0)
    ? r.Oficial_Margen_Pct
    : r.Margen_Pct;
  const tieneMg = _mgRaw !== undefined && _mgRaw !== null && fac > 0;
  const mgVal = tieneMg ? Number(_mgRaw) : null;

  let colorCls = 'text-slate-400';
  let iconoSvg = '';
  let estadoMg = 'nd';
  if (mgVal !== null) {
    if (mgVal >= metaMg) {
      colorCls = 'text-emerald-700';
      estadoMg = 'ok';
      iconoSvg = '<svg class="w-2.5 h-2.5 shrink-0" viewBox="0 0 10 10" fill="currentColor"><polygon points="5,1 9.5,8.5 0.5,8.5"/></svg>';
    } else if (mgVal >= (metaMg - 2.0)) {
      colorCls = 'text-amber-600';
      estadoMg = 'warn';
      iconoSvg = '<svg class="w-2.5 h-2.5 shrink-0" viewBox="0 0 10 10" fill="currentColor"><rect x="1" y="3.5" width="8" height="3" rx="1"/></svg>';
    } else {
      colorCls = 'text-rose-700';
      estadoMg = 'low';
      iconoSvg = '<svg class="w-2.5 h-2.5 shrink-0" viewBox="0 0 10 10" fill="currentColor"><polygon points="5,9 9.5,1.5 0.5,1.5"/></svg>';
    }
  }

  return {
    metaVal: metaMg,
    mgVal,
    estadoMg,
    metaTxt: metaMg.toFixed(1) + '%',
    valTxt: mgVal !== null ? mgVal.toFixed(2) + '%' : '-',
    colorCls,
    iconoSvg,
    difPpTxt: mgVal !== null ? ((mgVal - metaMg >= 0 ? '+' : '') + (mgVal - metaMg).toFixed(2) + ' pp') : '-'
  };
}

function fmtMil(v) {
  const n = Number(v || 0);
  const sign = n < 0 ? '-' : '';
  const abs = Math.abs(n);
  if (abs >= 1000) return sign + '$' + (abs / 1000).toFixed(1) + 'k';
  return sign + '$' + abs.toFixed(0);
}

function _fmtKExact(v) {
  const n = Number(v || 0);
  const sign = n < 0 ? '-' : '';
  const abs = Math.abs(n);
  if (abs >= 100000) return sign + '$' + (abs / 1000).toFixed(1) + 'k';
  if (abs >= 1000) return sign + '$' + (abs / 1000).toFixed(1) + 'k';
  return sign + '$' + abs.toFixed(0);
}

function _fmtCenterUSD(v) {
  const n = Number(v || 0);
  const sign = n < 0 ? '-' : '';
  const abs = Math.round(Math.abs(n));
  return sign + '$' + abs.toLocaleString('en-US');
}

function _injectVelStyles() {
  if (document.getElementById('tc-vel-enterprise-css')) return;
  const st = document.createElement('style');
  st.id = 'tc-vel-enterprise-css';
  st.textContent = `
    .vel-card-pro {
      transition: transform 180ms ease, box-shadow 180ms ease, border-color 180ms ease;
    }
    .vel-card-pro:hover {
      transform: translateY(-2px);
      border-color: #074F69;
      box-shadow: 0 10px 24px -10px rgba(15, 23, 42, 0.16), 0 2px 6px rgba(15, 23, 42, 0.05);
    }
    .vel-card-pro:hover .vel-open-hint {
      opacity: 1;
      transform: translateX(0);
    }
    .vel-open-hint {
      opacity: 0;
      transform: translateX(-4px);
      transition: opacity 150ms ease, transform 150ms ease;
    }
    .vel-arc-anim {
      transition: stroke-dasharray 550ms cubic-bezier(0.22, 1, 0.36, 1);
    }
  `;
  document.head.appendChild(st);
}

function _velAbrirAsesor(cod, nombre) {
  if (cod && typeof abrirDrawerAsesor === 'function') {
    abrirDrawerAsesor(cod, nombre);
    return;
  }
  if (cod && typeof abrirSlideOverAsesor === 'function') {
    abrirSlideOverAsesor(cod, nombre);
    return;
  }
  if (nombre && typeof seleccionarAsesor === 'function') {
    seleccionarAsesor(nombre);
  }
}

function cambiarVelUbi(ubi) {
  velUbiActiva = ubi;
  ['CENTRO', 'NORTE', 'SUR', 'TODAS'].forEach(u => {
    const btn = document.getElementById('btn-vel-' + u);
    if (!btn) return;
    btn.className = (ubi === u)
      ? 'px-2.5 py-1 text-[11px] font-semibold rounded-md bg-brand-dark text-white shadow-sm'
      : 'px-2.5 py-1 text-[11px] font-semibold rounded-md bg-slate-100 text-slate-700 hover:bg-slate-200';
  });
  const selTopUbi = document.getElementById('f-ubi');
  if (selTopUbi && selTopUbi.value && ubi !== selTopUbi.value.toUpperCase()) {
    selTopUbi.value = '';
    if (typeof cargarDashboard === 'function') {
      cargarDashboard();
      return;
    }
  }
  renderVelocimetros();
}

function cambiarVelEscala(modo) {
  velModoEscala = modo;
  ['meta', 'cotizado', 'lider'].forEach(m => {
    const btn = document.getElementById('btn-vel-esc-' + m);
    if (!btn) return;
    btn.className = (modo === m)
      ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-brand-teal text-white'
      : 'px-3 py-1.5 text-xs font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200';
  });
  renderVelocimetros();
}

function cambiarVelFiltroEstado(est) {
  velFiltroEstado = est;
  renderVelocimetros();
}

function cambiarVelOrden(ord) {
  velOrden = ord;
  renderVelocimetros();
}

function cambiarVelVista(compacta) {
  velVistaCompacta = Boolean(compacta);
  renderVelocimetros();
}

function _svgVelocimetro(facturado, tope, pct, colorArco, esperadoVal, mostrarEsperado, proyCierre) {
  const cx = 120, cy = 108, r = 76;
  const arcLen = Math.PI * r;
  const pctClamped = Math.max(0, Math.min(100, pct));
  const fillLen = (pctClamped / 100) * arcLen;

  // Anillo exterior fino para sobrecumplimiento (>100%)
  let anilloSobre = '';
  if (pct > 100.05) {
    const rOut = 88;
    const outLen = Math.PI * rOut;
    const excFrac = Math.min(1, (pct - 100) / 50);
    const excFill = Math.max(10, excFrac * outLen);
    anilloSobre = `
      <path d="M 32 108 A 88 88 0 0 1 208 108" fill="none" stroke="#FEF3C7" stroke-width="4" stroke-linecap="round" />
      <path class="vel-arc-anim" d="M 32 108 A 88 88 0 0 1 208 108" fill="none" stroke="#D97706" stroke-width="4" stroke-linecap="round" stroke-dasharray="${excFill.toFixed(1)} 300" />
    `;
  }

  let marcaEsperado = '';
  if (mostrarEsperado && tope > 0 && esperadoVal > 0) {
    const frac = Math.max(0, Math.min(1, esperadoVal / tope));
    const ang = Math.PI * (1 - frac);
    const x1 = cx + (r - 10) * Math.cos(ang);
    const y1 = cy - (r - 10) * Math.sin(ang);
    const x2 = cx + (r + 11) * Math.cos(ang);
    const y2 = cy - (r + 11) * Math.sin(ang);
    const tx = cx + (r + 22) * Math.cos(ang);
    const ty = cy - (r + 19) * Math.sin(ang);
    const anchor = frac < 0.35 ? 'end' : (frac > 0.65 ? 'start' : 'middle');
    const brechaEsp = facturado - esperadoVal;
    const titleEsp = `Esperado al corte: ${_fmtCenterUSD(esperadoVal)} (${brechaEsp >= 0 ? '+' : ''}${_fmtKExact(brechaEsp)} vs corte)`;
    marcaEsperado = `
      <g>
        <title>${escHtml(titleEsp)}</title>
        <line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" stroke="#0F172A" stroke-width="2.5" stroke-linecap="round" />
        <circle cx="${x2.toFixed(1)}" cy="${y2.toFixed(1)}" r="2.2" fill="#0F172A" />
        <text x="${tx.toFixed(1)}" y="${Math.max(12, ty).toFixed(1)}" text-anchor="${anchor}" fill="#475569" font-size="9" font-weight="700">${escHtml(_fmtKExact(esperadoVal))}</text>
      </g>
    `;
  }

  const subCentro = (proyCierre !== null && proyCierre > 0)
    ? `Proy. cierre: ${_fmtKExact(proyCierre)}`
    : `${pct.toFixed(1)}% de escala`;

  return `
    <svg viewBox="0 0 240 136" class="w-full max-w-[248px] mx-auto block select-none overflow-visible">
      ${anilloSobre}
      <path d="M 44 108 A 76 76 0 0 1 196 108" fill="none" stroke="#E2E8F0" stroke-width="14" stroke-linecap="round" />
      ${fillLen > 0 ? `<path class="vel-arc-anim" d="M 44 108 A 76 76 0 0 1 196 108" fill="none" stroke="${colorArco}" stroke-width="14" stroke-linecap="round" stroke-dasharray="${fillLen.toFixed(1)} 260" />` : ''}
      ${marcaEsperado}
      <text x="120" y="92" text-anchor="middle" fill="#0F172A" font-size="19" font-weight="800" style="font-variant-numeric: tabular-nums;">${escHtml(_fmtCenterUSD(facturado))}</text>
      <text x="120" y="108" text-anchor="middle" fill="#64748B" font-size="9.5" font-weight="600" style="font-variant-numeric: tabular-nums;">${escHtml(subCentro)}</text>
      <text x="44" y="129" text-anchor="middle" fill="#94A3B8" font-size="9.5" font-weight="600">$0</text>
      <text x="196" y="129" text-anchor="middle" fill="#64748B" font-size="9.5" font-weight="700">${escHtml(_fmtKExact(tope))}</text>
    </svg>
  `;
}

function renderVelocimetros() {
  if (!lastData) return;
  _injectVelStyles();
  const cont = document.getElementById('vel-contenedor');
  const resumenEl = document.getElementById('vel-resumen-bar');
  const all = lastData.resumen_asesores || [];
  const corteMetas = lastData.metas_fecha_corte || '';

  let listaBase = all.filter(r => {
    const cod = String(r.Cod_Asesor_Norm || '').trim();
    const nom = String(r.Asesor || '').trim().toUpperCase();
    const perVel = String((lastData && lastData.periodo) || (document.getElementById('f-periodo') || {}).value || '2026-11').replace('_', '-');
    const esHistVel = perVel < '2026-11';
    // Incluir Oficina Lima con reglas
    if (cod === '030' || (nom.startsWith('OFICINA') && cod !== '001')) return false;
    const movOfiInact = r.Oficial_Activo
      ? (Number(r.Oficial_Venta_Neta_USD || 0) !== 0 || Number(r.Oficial_NC_USD || 0) !== 0)
      : (Number(r.Neto_Post_NC_USD || 0) !== 0);
    if (esHistVel) {
      if (cod === '999' && Number(r.Neto_Post_NC_USD || 0) === 0 && Number(r.Meta_Mes_USD || 0) === 0) return false;
      if (!movOfiInact && Number(r.Meta_Mes_USD || 0) === 0) return false;
    } else {
      if (r.Estado_Asesor !== 'ACTIVO' && cod !== '999' && !movOfiInact) return false;
    }
    if (velUbiActiva !== 'TODAS' && String(r.Ubi || '').trim().toUpperCase() !== velUbiActiva) return false;
    return true;
  });
  listaBase = _aplicarCuotaNuevoVel(listaBase, all);

  // Enriquecer metricas para filtros y ordenamiento
  const enriquecida = listaBase.map(r => {
    const usaOficial = Boolean(r.Oficial_Activo);
    const fac = usaOficial ? Number(r.Oficial_Venta_Neta_USD || 0) : Number(r.Neto_Post_NC_USD || 0);
    const esInactivoVel = (String(r.Estado_Asesor || '').toUpperCase() !== 'ACTIVO' && String(r.Cod_Asesor_Norm || '').trim() !== '999');
    const metaMesBase = esInactivoVel ? 0 : Number(r.Meta_Mes_USD || 0);
    const metaMes = esInactivoVel ? 0 : ((usaOficial && Number(r.Oficial_Cuota_USD || 0) > 0) ? Number(r.Oficial_Cuota_USD) : metaMesBase);
    const metaEspBase = esInactivoVel ? 0 : Number(r.Meta_Esperada_USD || 0);
    const metaEsp = esInactivoVel ? 0 : ((metaMesBase > 0 && metaEspBase > 0) ? (metaMes * (metaEspBase / metaMesBase)) : (metaEspBase > 0 ? metaEspBase : metaMes));
    const ncOficial = usaOficial ? Number(r.Oficial_NC_USD || 0) : Number(r.Monto_NC_USD || 0);
    const brutaOficial = usaOficial ? Number(r.Oficial_Venta_Bruta_USD || 0) : fac;
    const avPct = metaMes > 0 ? (fac / metaMes * 100) : 0;
    const difEsp = fac - metaEsp;
    const mg = _velMgInfo(r, fac);
    const cotCnt = Number(r.Cotizaciones || 0);
    const pedCnt = Number(r.Pedidos || 0);
    const convDocs = cotCnt > 0 ? Math.round((pedCnt / cotCnt) * 100) : 0;
    const factorCorte = (metaMes > 0 && metaEsp > 0) ? (metaEsp / metaMes) : 0;
    const proyCierre = (factorCorte > 0.05 && factorCorte < 0.99 && fac > 0) ? (fac / factorCorte) : null;

    let estadoKey = 'ritmo';
    if (cotCnt === 0 && pedCnt === 0 && fac === 0) estadoKey = 'sin_mov';
    else if (metaMes > 0 && avPct >= 100) estadoKey = 'sobre';
    else if (metaMes > 0 && fac < metaEsp) estadoKey = 'riesgo';

    return Object.assign({}, r, {
      Neto_Post_NC_USD: fac,
      Meta_Mes_USD: metaMes,
      Meta_Esperada_USD: metaEsp,
      Dif_Meta_USD: fac - metaMes,
      _usaOficial: usaOficial,
      _ncOficial: ncOficial,
      _brutaOficial: brutaOficial,
      _avPct: avPct,
      _difEsp: difEsp,
      _mg: mg,
      _convDocs: convDocs,
      _proyCierre: proyCierre,
      _estadoKey: estadoKey
    });
  });

  // Totales de resumen de zona (sobre toda la zona activa)
  const totCot = enriquecida.reduce((s, r) => s + (r.Monto_Cotizado_USD || 0), 0);
  const totFac = enriquecida.reduce((s, r) => s + (r.Neto_Post_NC_USD || 0), 0);
  const totMeta = enriquecida.reduce((s, r) => s + (r.Meta_Mes_USD || 0), 0);
  const totEsp = enriquecida.reduce((s, r) => s + (r.Meta_Esperada_USD || 0), 0);
  const sinCot = enriquecida.filter(r => (r.Cotizaciones || 0) === 0).length;
  const maxFacZona = Math.max(1, ...enriquecida.map(r => r.Neto_Post_NC_USD || 0));
  const avZonaPct = totMeta > 0 ? (totFac / totMeta * 100) : 0;
  const difEspZona = totFac - totEsp;

  const cntSobre = enriquecida.filter(r => r._estadoKey === 'sobre').length;
  const cntRiesgo = enriquecida.filter(r => r._estadoKey === 'riesgo').length;
  const cntMgBajo = enriquecida.filter(r => r._mg.estadoMg === 'low').length;

  resumenEl.innerHTML = `
    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase text-slate-500">Asesores (${escHtml(velUbiActiva)})</p>
      <p class="text-xl font-bold text-slate-900 mt-0.5 tabular-nums">${fmtInt(enriquecida.length)}</p>
      <p class="text-xs ${sinCot > 0 ? 'text-rose-700 font-semibold' : 'text-emerald-700'} mt-0.5">${fmtInt(sinCot)} sin cotizaciones &middot; ${fmtInt(cntSobre)} sobre meta</p>
    </div>
    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase text-slate-500">${fechaFiltro && fechaFiltro.length === 10 ? 'Meta Dia Zona' : 'Meta Mes Zona'}</p>
      <p class="text-xl font-bold text-slate-900 mt-0.5 tabular-nums">${fmtUSD0(totMeta)}</p>
      <p class="text-xs text-slate-500 mt-0.5 tabular-nums">Esperado al ${escHtml(corteMetas || 'corte')}: ${fmtUSD0(totEsp)}</p>
    </div>
    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase text-slate-500">Facturado Neto Zona</p>
      <p class="text-xl font-bold text-emerald-700 mt-0.5 tabular-nums">${fmtUSD0(totFac)}</p>
      <p class="text-xs ${difEspZona >= 0 ? 'text-emerald-700' : 'text-rose-700'} font-semibold mt-0.5 tabular-nums">vs Esperado: ${difEspZona >= 0 ? '+' : ''}${fmtUSD0(difEspZona)}</p>
    </div>
    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase text-slate-500">Avance Meta Zona</p>
      <p class="text-xl font-bold text-brand-teal mt-0.5 tabular-nums">${avZonaPct.toFixed(1)}%</p>
      <p class="text-xs text-slate-500 mt-0.5 tabular-nums">Cotizado: ${fmtUSD0(totCot)}</p>
    </div>
  `;

  // Filtrado rapido de estado
  let lista = enriquecida.filter(r => {
    if (velFiltroEstado === 'sobre') return r._estadoKey === 'sobre';
    if (velFiltroEstado === 'riesgo') return r._estadoKey === 'riesgo';
    if (velFiltroEstado === 'mg_bajo') return r._mg.estadoMg === 'low';
    return true;
  });

  // Ordenamiento seleccionable
  lista.sort((a, b) => {
    if (velOrden === 'avance') return (b._avPct - a._avPct) || ((b.Neto_Post_NC_USD || 0) - (a.Neto_Post_NC_USD || 0));
    if (velOrden === 'brecha') return (a._difEsp - b._difEsp);
    if (velOrden === 'margen') return ((b._mg.mgVal || -999) - (a._mg.mgVal || -999));
    return ((b.Neto_Post_NC_USD || 0) - (a.Neto_Post_NC_USD || 0)) || ((b.Meta_Mes_USD || 0) - (a.Meta_Mes_USD || 0)) || String(a.Asesor).localeCompare(String(b.Asesor));
  });

  // Barra de control inline (filtros de foco + orden + vista compacta)
  const pillCls = (act) => act
    ? 'px-2.5 py-1 rounded-md text-[11px] font-bold bg-slate-900 text-white shadow-sm'
    : 'px-2.5 py-1 rounded-md text-[11px] font-semibold bg-white border border-slate-200 text-slate-600 hover:bg-slate-50';

  const toolbarHtml = `
    <div class="hidden flex flex-wrap items-center justify-between gap-2 bg-white rounded-xl border border-slate-200/90 px-3.5 py-2.5 shadow-sm">
      <div class="flex flex-wrap items-center gap-1.5">
        <span class="text-[10.5px] font-bold uppercase tracking-wider text-slate-400 mr-1">Foco:</span>
        <button type="button" onclick="cambiarVelFiltroEstado('todos')" class="${pillCls(velFiltroEstado === 'todos')}">Todos (${fmtInt(enriquecida.length)})</button>
        <button type="button" onclick="cambiarVelFiltroEstado('sobre')" class="${pillCls(velFiltroEstado === 'sobre')}">Sobre meta (${fmtInt(cntSobre)})</button>
        <button type="button" onclick="cambiarVelFiltroEstado('riesgo')" class="${pillCls(velFiltroEstado === 'riesgo')}">En riesgo (${fmtInt(cntRiesgo)})</button>
        <button type="button" onclick="cambiarVelFiltroEstado('mg_bajo')" class="${pillCls(velFiltroEstado === 'mg_bajo')}">Margen bajo (${fmtInt(cntMgBajo)})</button>
      </div>
      <div class="flex items-center gap-2">
        <label class="text-[11px] text-slate-500 font-medium">Orden:</label>
        <select onchange="cambiarVelOrden(this.value)" class="text-xs font-semibold text-slate-700 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1 focus:outline-none">
          <option value="facturado" ${velOrden === 'facturado' ? 'selected' : ''}>Facturado USD</option>
          <option value="avance" ${velOrden === 'avance' ? 'selected' : ''}>% Avance Meta</option>
          <option value="brecha" ${velOrden === 'brecha' ? 'selected' : ''}>Mayor Brecha vs Corte</option>
          <option value="margen" ${velOrden === 'margen' ? 'selected' : ''}>Margen %</option>
        </select>
        <div class="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5">
          <button type="button" onclick="cambiarVelVista(false)" class="px-2.5 py-1 rounded-md text-[11px] font-semibold ${!velVistaCompacta ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500'}">Velocimetros</button>
          <button type="button" onclick="cambiarVelVista(true)" class="px-2.5 py-1 rounded-md text-[11px] font-semibold ${velVistaCompacta ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500'}">Compacto</button>
        </div>
      </div>
    </div>
  `;

  if (!lista.length) {
    cont.innerHTML = toolbarHtml + '<div class="bg-white rounded-xl border border-slate-200 p-8 text-center text-sm text-slate-500 mt-4">No hay asesores que coincidan con el filtro seleccionado.</div>';
    try {
      _renderDiagnosticoInteligenteVel({ enriquecida, totCot, totFac, totMeta, totEsp, avZonaPct, difEspZona, corteMetas });
    } catch (e) { console.warn('Diagnostico Vel:', e); }
    return;
  }

  const grupos = {};
  lista.forEach(r => {
    const ubiNorm = String(r.Ubi || 'OTRA').toUpperCase();
    const codNorm = String(r.Cod_Asesor_Norm || '').trim();
    const nomNorm = String(r.Asesor || '').trim().toUpperCase();
    const fac = Number(r.Neto_Post_NC_USD || 0);
    const esOficina = (codNorm === '001' || nomNorm.startsWith('OFICINA'));
    const esAsesorNuevo = (codNorm === '999' || nomNorm.includes('ASESOR NUEVO'));
    const esNorteSinVenta = (ubiNorm === 'NORTE') && (fac <= 0) && !esAsesorNuevo;

    let zonaFinal = r.Zona || 'SIN ZONA';
    let alFinal = false;

    if (ubiNorm === 'CENTRO') {
      if (esOficina) {
        zonaFinal = 'OFICINA LIMA';
        alFinal = true;
      } else {
        zonaFinal = 'ATE / AYACUCHO';
      }
    } else if (ubiNorm === 'NORTE') {
      if (esAsesorNuevo) {
        zonaFinal = 'ASESOR NUEVO (NORTE)';
        alFinal = true;
      } else if (esNorteSinVenta) {
        zonaFinal = 'SIN FACTURACION / CUOTA PENDIENTE';
        alFinal = true;
      } else {
        zonaFinal = 'NORTE (TRUJILLO · CHICLAYO · PIURA)';
      }
    }

    const key = `${ubiNorm} | ${zonaFinal}`;
    if (!grupos[key]) {
      grupos[key] = {
        ubi: r.Ubi || 'OTRA',
        zona: zonaFinal,
        items: [],
        _alFinal: alFinal,
        _esNortePrincipal: (ubiNorm === 'NORTE' && !alFinal),
      };
    }
    grupos[key].items.push(r);
  });

  const ordenGrupos = Object.values(grupos).sort((a, b) => {
    const oa = VEL_ORDEN_UBI[String(a.ubi || '').toUpperCase()] || 99;
    const ob = VEL_ORDEN_UBI[String(b.ubi || '').toUpperCase()] || 99;
    if (oa !== ob) return oa - ob;
    if (Boolean(a._alFinal) !== Boolean(b._alFinal)) return a._alFinal ? 1 : -1;
    const totA = a.items.reduce((s, x) => s + (x.Neto_Post_NC_USD || 0), 0);
    const totB = b.items.reduce((s, x) => s + (x.Neto_Post_NC_USD || 0), 0);
    return totB - totA;
  });

  const bloquesHtml = ordenGrupos.map(g => {
    // Identificar al top performer de la sede (mayor % avance si tiene meta, sino mayor facturado)
    let topAsesor = '';
    let bestScore = -1;
    g.items.forEach(x => {
      const sc = (x.Meta_Mes_USD || 0) > 0 ? x._avPct : (x.Neto_Post_NC_USD || 0) / 100000;
      if (sc > bestScore && (x.Neto_Post_NC_USD || 0) > 0) {
        bestScore = sc;
        topAsesor = x.Asesor;
      }
    });

    if (velVistaCompacta) {
      const rows = g.items.map(r => {
        const fac = r.Neto_Post_NC_USD || 0;
        const metaMes = r.Meta_Mes_USD || 0;
        const metaEsp = r.Meta_Esperada_USD || 0;
        const pct = metaMes > 0 ? (fac / metaMes * 100) : 0;
        const barW = Math.max(0, Math.min(100, pct));
        const barClr = pct >= 100 ? 'bg-emerald-600' : (fac >= metaEsp ? 'bg-brand-teal' : 'bg-rose-600');
        const excBadge = pct > 100.05 ? `<span class="ml-1.5 px-1.5 py-0.5 rounded bg-amber-50 border border-amber-200 text-amber-800 text-[10px] font-bold">+${(pct - 100).toFixed(1)}%</span>` : '';
        return `
          <div data-cod="${escHtml(r.Cod_Asesor_Norm || '')}" data-val="${escHtml(r.Asesor)}" onclick="_velAbrirAsesor(this.dataset.cod, this.dataset.val)"
            class="px-4 py-2.5 flex flex-wrap md:flex-nowrap items-center justify-between gap-3 hover:bg-slate-50 cursor-pointer transition">
            <div class="min-w-[200px] flex-1">
              <div class="flex items-center gap-2">
                <span class="font-mono text-[11px] text-slate-400">#${escHtml(r.Cod_Asesor_Norm || '-')}</span>
                <span class="text-xs font-bold text-slate-900">${escHtml(r.Asesor)}</span>
                ${r.Asesor === topAsesor && pct >= 100 ? '<span class="px-1.5 py-0.5 rounded bg-amber-100 text-amber-900 text-[9px] font-extrabold uppercase tracking-wider">Top</span>' : ''}
              </div>
              <p class="text-[11px] text-slate-500 mt-0.5 tabular-nums">${fmtInt(r.Cotizaciones)} cot &middot; ${fmtInt(r.Pedidos)} ped &middot; ${fmtInt(r.Ped_Pendientes || 0)} pend &middot; <strong class="${r._convDocs >= 50 ? 'text-emerald-700' : 'text-slate-700'}">${r._convDocs}% conv</strong></p>
            </div>
            <div class="w-full md:w-56">
              <div class="flex justify-between text-[11px] mb-1 tabular-nums">
                <span class="font-bold text-slate-900">${_fmtCenterUSD(fac)}</span>
                <span class="text-slate-500">${metaMes > 0 ? _fmtKExact(metaMes) : 'Sin meta'}</span>
              </div>
              <div class="w-full h-2 rounded-full bg-slate-100 overflow-hidden">
                <div class="h-full rounded-full ${barClr}" style="width:${barW.toFixed(1)}%"></div>
              </div>
            </div>
            <div class="flex items-center gap-4 text-xs tabular-nums min-w-[210px] justify-end">
              <div class="text-right">
                <p class="font-bold text-slate-900">${pct.toFixed(1)}%${excBadge}</p>
                <p class="text-[10.5px] ${r._difEsp >= 0 ? 'text-emerald-700' : 'text-rose-700'}">${r._difEsp >= 0 ? '+' : ''}${_fmtKExact(r._difEsp)} corte</p>
              </div>
              <div class="text-right min-w-[68px]">
                <p class="font-bold inline-flex items-center gap-1 ${r._mg.colorCls}">${r._mg.iconoSvg}<span>${r._mg.valTxt}</span></p>
                <p class="text-[10px] text-slate-400">Obj ${r._mg.metaTxt}</p>
              </div>
            </div>
          </div>
        `;
      }).join('');

      return `
        <div class="space-y-2.5">
          <div class="flex items-center justify-between">
            <span class="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-extrabold uppercase tracking-wide">${escHtml(g.zona)} (${g.items.length})</span>
            <span class="px-2.5 py-0.5 rounded-full bg-sky-50 border border-sky-200 text-brand-teal text-[11px] font-bold uppercase">ZONA ${escHtml(g.ubi)}</span>
          </div>
          <div class="bg-white rounded-xl border border-slate-200 divide-y divide-slate-100 shadow-sm overflow-hidden">${rows}</div>
        </div>
      `;
    }

    const cards = g.items.map(r => {
      const cot = r.Monto_Cotizado_USD || 0;
      const fac = r.Neto_Post_NC_USD || 0;
      const metaMes = r.Meta_Mes_USD || 0;
      const metaEsp = r.Meta_Esperada_USD || 0;
      const sinMov = (r.Cotizaciones || 0) === 0 && (r.Pedidos || 0) === 0 && fac === 0;
      const esTop = r.Asesor === topAsesor && r._avPct >= 100 && velModoEscala === 'meta';

      let tope = 1, pct = 0, colorArco = '#CBD5E1', mostrarEsp = false;
      let accentColor = '#94A3B8', badgeTxt = 'Sin mov.', badgeCls = 'bg-slate-100 text-slate-600 border-slate-200';

      if (velModoEscala === 'meta') {
        tope = metaMes > 0 ? metaMes : Math.max(cot, fac, 1);
        pct = tope > 0 ? (fac / tope) * 100 : 0;
        mostrarEsp = metaMes > 0 && metaEsp > 0 && metaEsp < metaMes;
        if (metaMes > 0) {
          if (pct >= 100) {
            colorArco = '#059669';
            accentColor = '#059669';
            badgeTxt = `+${(pct - 100).toFixed(1)}% meta`;
            badgeCls = 'bg-amber-50 text-amber-800 border-amber-300';
          } else if (fac >= metaEsp) {
            colorArco = '#074F69';
            accentColor = '#074F69';
            badgeTxt = 'En ritmo';
            badgeCls = 'bg-sky-50 text-sky-800 border-sky-200';
          } else {
            colorArco = '#DC2626';
            accentColor = '#DC2626';
            badgeTxt = 'En riesgo';
            badgeCls = 'bg-rose-50 text-rose-700 border-rose-200';
          }
        } else if (!sinMov) {
          colorArco = '#074F69';
          accentColor = '#074F69';
          badgeTxt = 'Sin cuota';
          badgeCls = 'bg-slate-100 text-slate-600 border-slate-200';
        }
      } else if (velModoEscala === 'cotizado') {
        tope = cot > 0 ? cot : Math.max(fac, 1);
        pct = tope > 0 ? (fac / tope) * 100 : 0;
        if (!sinMov) {
          const convReal = r.Conv_Cot_USD_Pct || 0;
          colorArco = convReal >= 40 ? '#059669' : (convReal >= 25 ? '#074F69' : '#DC2626');
          accentColor = colorArco;
          badgeTxt = `${convReal}% USD`;
          badgeCls = convReal >= 40 ? 'bg-emerald-50 text-emerald-700 border-emerald-200' : (convReal >= 25 ? 'bg-sky-50 text-sky-800 border-sky-200' : 'bg-rose-50 text-rose-700 border-rose-200');
        }
      } else {
        tope = maxFacZona;
        pct = tope > 0 ? (fac / tope) * 100 : 0;
        if (!sinMov) {
          colorArco = '#074F69';
          accentColor = '#074F69';
          badgeTxt = `${pct.toFixed(0)}% lider`;
          badgeCls = 'bg-sky-50 text-sky-800 border-sky-200';
        }
      }

      const difMeta = r.Dif_Meta_USD || (fac - metaMes);
      const difEsp = r._difEsp;
      const asesorSel = (document.getElementById('f-asesor') || {}).value === r.Asesor;
      const mg = r._mg;

      const footerCols = (velModoEscala === 'meta' && metaMes > 0)
        ? `
          <div class="py-2.5 px-2 text-center">
            <p class="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Avance</p>
            <p class="text-xs font-extrabold text-slate-900 tabular-nums mt-0.5">${(r._avPct || 0).toFixed(1)}%</p>
          </div>
          <div class="py-2.5 px-2 text-center" title="Brecha frente al corte esperado: ${difEsp >= 0 ? '+' : ''}${_fmtCenterUSD(difEsp)}">
            <p class="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Dif. Meta</p>
            <p class="text-xs font-extrabold tabular-nums mt-0.5 ${difMeta >= 0 ? 'text-emerald-700' : 'text-rose-700'}">${difMeta >= 0 ? '+' : ''}${escHtml(_fmtKExact(difMeta))}</p>
          </div>
          <div class="py-2.5 px-2 text-center" title="Meta Mg Indiv: ${mg.metaTxt} | Dif: ${mg.difPpTxt}">
            <p class="text-[10px] font-semibold uppercase tracking-wide text-slate-400 whitespace-nowrap">Mg% <span class="text-slate-300">|</span> ${mg.metaTxt}</p>
            <p class="text-xs font-extrabold tabular-nums mt-0.5 inline-flex items-center justify-center gap-1 ${mg.colorCls}">${mg.iconoSvg}<span>${mg.valTxt}</span></p>
          </div>
        `
        : `
          <div class="py-2.5 px-2 text-center">
            <p class="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Conv. USD</p>
            <p class="text-xs font-extrabold tabular-nums mt-0.5 ${sinMov ? 'text-slate-400' : 'text-slate-900'}">${r.Conv_Cot_USD_Pct || 0}%</p>
          </div>
          <div class="py-2.5 px-2 text-center">
            <p class="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Cot / Ped</p>
            <p class="text-xs font-extrabold tabular-nums mt-0.5 ${sinMov ? 'text-rose-700' : 'text-brand-teal'}">${fmtInt(r.Cotizaciones)} / ${fmtInt(r.Pedidos)}</p>
          </div>
          <div class="py-2.5 px-2 text-center">
            <p class="text-[10px] font-semibold uppercase tracking-wide text-slate-400">Pendientes</p>
            <p class="text-xs font-extrabold tabular-nums mt-0.5 ${(r.Ped_Pendientes || 0) > 0 ? 'text-amber-700' : 'text-emerald-700'}">${fmtInt(r.Ped_Pendientes)}</p>
          </div>
        `;

      const codAse = String(r.Cod_Asesor_Norm || '').trim();
      const zonaAse = String(r.Zona || '').trim();
      const ubiAse = String(r.Ubi || '').trim().toUpperCase();
      const esFreddyAyacucho = (codAse === '941' || zonaAse.toUpperCase() === 'AYACUCHO');
      const mostrarSedeAbajo = esFreddyAyacucho || (ubiAse === 'NORTE' && !g._alFinal && zonaAse);
      const sedeTagHtml = mostrarSedeAbajo
        ? `<div class="px-3 py-1 ${esFreddyAyacucho ? 'bg-emerald-50/90 border-t border-emerald-200/80 text-emerald-800' : 'bg-sky-50/80 border-t border-sky-200/70 text-sky-800'} text-center">
             <span class="text-[10px] font-extrabold uppercase tracking-wider">${escHtml(zonaAse)}</span>
           </div>`
        : '';

      return `
        <div data-cod="${escHtml(r.Cod_Asesor_Norm || '')}" data-val="${escHtml(r.Asesor)}" onclick="_velAbrirAsesor(this.dataset.cod, this.dataset.val)"
          style="border-top: 3px solid ${accentColor};"
          class="vel-card-pro bg-white rounded-xl border ${asesorSel ? 'border-brand-teal ring-2 ring-sky-200' : 'border-slate-200/90'} shadow-sm overflow-hidden cursor-pointer flex flex-col justify-between">
          <div class="px-4 pt-3.5 pb-1">
            <div class="flex items-start justify-between gap-2">
              <div class="min-w-0">
                <div class="flex items-center gap-1.5">
                  <h3 class="text-sm font-bold text-slate-900 truncate">${escHtml(r.Asesor)}</h3>
                  ${esTop ? '<span class="px-1.5 py-0.5 rounded bg-amber-100 border border-amber-300 text-amber-900 text-[9px] font-extrabold uppercase tracking-wider shrink-0">Top Zona</span>' : ''}
                </div>
                <p class="text-[11px] text-slate-500 mt-0.5 tabular-nums truncate">
                  <span class="font-mono text-slate-400">#${escHtml(r.Cod_Asesor_Norm || '-')}</span>
                  <span class="mx-1 text-slate-300">&middot;</span>
                  ${fmtInt(r.Cotizaciones)} cot &middot; ${fmtInt(r.Pedidos)} ped &middot;
                  <strong class="${r._convDocs >= 50 ? 'text-emerald-700' : (r._convDocs >= 35 ? 'text-slate-700' : 'text-amber-700')}">${r._convDocs}% conv</strong>
                </p>
              </div>
              <span class="px-2 py-0.5 rounded-md border text-[10px] font-bold whitespace-nowrap shrink-0 ${badgeCls}">${escHtml(badgeTxt)}</span>
            </div>

            <div class="pt-2 pb-1 relative">
              ${_svgVelocimetro(fac, tope, pct, colorArco, metaEsp, mostrarEsp, velModoEscala === 'meta' ? r._proyCierre : null)}
              ${r._ncOficial && Math.abs(r._ncOficial) >= 0.01 ? `<p class="text-[10px] font-semibold text-rose-600 text-center -mt-1 tabular-nums" title="Venta bruta oficial: ${_fmtCenterUSD(r._brutaOficial)}">NC aplicada: -${_fmtCenterUSD(Math.abs(r._ncOficial))}</p>` : ''}
              <span class="vel-open-hint absolute bottom-1 right-0 text-[10px] font-bold text-brand-teal">Ver detalle &rarr;</span>
            </div>
          </div>

          <div class="grid grid-cols-3 divide-x divide-slate-200/80 bg-slate-50/90 border-t border-slate-100">
            ${footerCols}
          </div>
          ${sedeTagHtml}
        </div>
      `;
    }).join('');

    const gridCls = g._esNortePrincipal
      ? 'grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-2 xl:grid-cols-2 gap-4 max-w-4xl'
      : 'grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4';

    return `
      <div class="space-y-3">
        <div class="flex items-center justify-between">
          <span class="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-extrabold uppercase tracking-wide">${escHtml(g.zona)} (${g.items.length})</span>
          <span class="px-2.5 py-0.5 rounded-full bg-sky-50 border border-sky-200 text-brand-teal text-[11px] font-bold uppercase">ZONA ${escHtml(g.ubi)}</span>
        </div>
        <div class="${gridCls}">${cards}</div>
      </div>
    `;
  }).join('');

  cont.innerHTML = `<div class="space-y-5">${toolbarHtml}${bloquesHtml}</div>`;
  try {
    _renderDiagnosticoInteligenteVel({ enriquecida, totCot, totFac, totMeta, totEsp, avZonaPct, difEspZona, corteMetas });
  } catch (e) {
    console.warn('Diagnostico Vel:', e);
  }
}

function _velPuedeVerMargen() {
  try {
    const u = JSON.parse(localStorage.getItem('tc_auth_user') || 'null');
    if (u && u.permisos && typeof u.permisos.ver_margen === 'boolean') return u.permisos.ver_margen;
    const r = String((u && u.rol) || '').toUpperCase();
    return r !== 'ALMACEN';
  } catch (_) {
    return true;
  }
}

function _renderDiagnosticoInteligenteVel(ctx) {
  const box = document.getElementById('vel-ia-box');
  const tagEl = document.getElementById('vel-ia-tag');
  const listEl = document.getElementById('vel-ia-list');
  const chipsEl = document.getElementById('vel-ia-chips');
  if (!box || !listEl) return;

  const {
    enriquecida,
    totCot,
    totFac,
    totMeta,
    totEsp,
    avZonaPct,
    difEspZona,
    corteMetas,
  } = ctx;

  const esOfiRow = (r) => {
    const c = String(r.Cod_Asesor_Norm || '').trim();
    const n = String(r.Asesor || '').trim().toUpperCase();
    return c === '001' || c === '030' || n.startsWith('OFICINA');
  };

  const asesConCuota = (enriquecida || []).filter(r => !esOfiRow(r) && Number(r.Meta_Mes_USD || 0) > 0);
  const asesTodos = (enriquecida || []).filter(r => !esOfiRow(r));
  const zonaLbl = velUbiActiva === 'TODAS' ? 'Consolidado Nacional (3 Zonas)' : `Zona ${velUbiActiva}`;
  const corteAct = (typeof corteHastaFiltro !== 'undefined' && corteHastaFiltro) ? String(corteHastaFiltro) : '';
  const txtCorteTag = corteAct
    ? `${zonaLbl} · Corte cierre ${corteAct} (Meta 100%)`
    : `${zonaLbl} · Corte ${corteMetas || 'actual'}`;
  if (tagEl) tagEl.textContent = txtCorteTag;

  if (!asesTodos.length) {
    listEl.innerHTML = '<p>No hay asesores con actividad o cuota asignada para los filtros actuales.</p>';
    if (chipsEl) chipsEl.innerHTML = '';
    return;
  }

  // 1. Pincelada de Cuota, Ritmo al Corte y Proyeccion de Cierre
  const factorCorteGlobal = (totMeta > 0 && totEsp > 0) ? (totEsp / totMeta) : 0;
  const proyZona = (factorCorteGlobal > 0.05 && factorCorteGlobal < 0.995 && totFac > 0)
    ? (totFac / factorCorteGlobal)
    : null;
  const proyZonaPct = (proyZona !== null && totMeta > 0) ? ((proyZona / totMeta) * 100) : null;
  const faltaMetaMes = Math.max(0, totMeta - totFac);

  const p1 = totMeta > 0
    ? `En <strong class="text-slate-900">${escHtml(zonaLbl)}</strong> llevas <strong class="text-emerald-700">${fmtUSD0(totFac)}</strong> facturados netos (<strong class="text-slate-900">${avZonaPct.toFixed(1)}%</strong> de la meta de <strong class="text-slate-900">${fmtUSD0(totMeta)}</strong>), ubicandote <strong class="${difEspZona >= 0 ? 'text-emerald-700' : 'text-rose-700'}">${difEspZona >= 0 ? '+' : '-'}${fmtUSD0(Math.abs(difEspZona))} ${difEspZona >= 0 ? 'por encima' : 'por debajo'}</strong> del esperado al corte (${fmtUSD0(totEsp)}).${proyZona !== null ? ` A este ritmo proyectas cerrar en <strong class="${proyZonaPct >= 100 ? 'text-emerald-700' : 'text-amber-700'}">${fmtUSD0(proyZona)} (${proyZonaPct.toFixed(1)}%)</strong>.` : (faltaMetaMes > 0 ? ` Restan <strong class="text-amber-700">${fmtUSD0(faltaMetaMes)}</strong> para el 100%.` : ' <strong class="text-emerald-700">Meta superada al 100%.</strong>')}`
    : `En <strong class="text-slate-900">${escHtml(zonaLbl)}</strong> la facturacion neta acumulada es de <strong class="text-emerald-700">${fmtUSD0(totFac)}</strong> sobre una bolsa cotizada de <strong class="text-slate-900">${fmtUSD0(totCot)}</strong>.`;

  // 2. Pincelada de Traccion del Equipo, Lideres y Foco de Recuperacion
  const enRitmoCnt = asesConCuota.filter(r => r._estadoKey === 'ritmo' || r._estadoKey === 'sobre').length;
  const sobreMetaCnt = asesConCuota.filter(r => r._estadoKey === 'sobre').length;
  const enRiesgoList = asesConCuota.filter(r => r._estadoKey === 'riesgo').sort((a, b) => a._difEsp - b._difEsp);

  const liderPct = asesConCuota.slice().sort((a, b) => b._avPct - a._avPct || b.Neto_Post_NC_USD - a.Neto_Post_NC_USD)[0] || null;
  const liderUsd = asesTodos.slice().sort((a, b) => b.Neto_Post_NC_USD - a.Neto_Post_NC_USD)[0] || null;
  const focoRiesgo = enRiesgoList[0] || null;

  let p2 = `Traccion del equipo: <strong class="text-emerald-700">${fmtInt(enRitmoCnt)} de ${fmtInt(asesConCuota.length)}</strong> asesores con cuota van en ritmo${sobreMetaCnt > 0 ? ` (<strong class="text-emerald-700">${fmtInt(sobreMetaCnt)} ya superaron el 100%</strong>)` : ''} y <strong class="${enRiesgoList.length > 0 ? 'text-rose-700' : 'text-emerald-700'}">${fmtInt(enRiesgoList.length)} estan bajo el corte</strong>.`;
  if (liderPct) {
    p2 += ` Lidera en cumplimiento <strong class="text-slate-900">${escHtml(liderPct.Asesor)}</strong> (<strong class="text-emerald-700">${liderPct._avPct.toFixed(1)}%</strong> · ${fmtUSD0(liderPct.Neto_Post_NC_USD)})`;
    if (liderUsd && liderUsd.Cod_Asesor_Norm !== liderPct.Cod_Asesor_Norm) {
      p2 += ` y en volumen <strong class="text-slate-900">${escHtml(liderUsd.Asesor)}</strong> (<strong class="text-emerald-700">${fmtUSD0(liderUsd.Neto_Post_NC_USD)}</strong>)`;
    }
    p2 += '.';
  }
  if (focoRiesgo) {
    const bolsaFoco = Math.max(0, Number(focoRiesgo.Monto_Cotizado_USD || 0) - Number(focoRiesgo.Neto_Post_NC_USD || 0));
    p2 += ` Principal foco de empuje: <strong class="text-amber-800">${escHtml(focoRiesgo.Asesor)}</strong> (<strong class="text-rose-700">-${fmtUSD0(Math.abs(focoRiesgo._difEsp))}</strong> vs esperado${bolsaFoco > 0 ? `, con ${fmtUSD0(bolsaFoco)} cotizados abiertos por convertir` : ''}).`;
  }

  // 3. Pincelada de Calidad Comercial: Margen, Notas de Credito y Pedidos Pendientes
  const verMg = _velPuedeVerMargen();
  const totNcUsd = asesTodos.reduce((s, r) => s + Math.abs(Number(r._ncOficial || 0)), 0);
  const totNcDocs = asesTodos.reduce((s, r) => s + Number(r.NC_Docs || 0), 0);
  const totPendDocs = asesTodos.reduce((s, r) => s + Number(r.Ped_Pendientes || 0), 0);
  const topNcAse = asesTodos.filter(r => Math.abs(Number(r._ncOficial || 0)) >= 1).sort((a, b) => Math.abs(b._ncOficial) - Math.abs(a._ncOficial))[0] || null;
  const topPendAse = asesTodos.filter(r => Number(r.Ped_Pendientes || 0) > 0).sort((a, b) => Number(b.Ped_Pendientes || 0) - Number(a.Ped_Pendientes || 0))[0] || null;

  const partesP3 = [];
  if (verMg) {
    const conMg = asesTodos.filter(r => r._mg && r._mg.mgVal !== null && r.Neto_Post_NC_USD > 0);
    const okMg = conMg.filter(r => r._mg.estadoMg === 'ok').length;
    const lowMgList = conMg.filter(r => r._mg.estadoMg === 'low').sort((a, b) => {
      const da = Number(a._mg.mgVal || 0) - Number(a._mg.metaVal || 40);
      const db = Number(b._mg.mgVal || 0) - Number(b._mg.metaVal || 40);
      return da - db;
    });
    if (conMg.length) {
      const mObjLow = lowMgList.length ? Number(lowMgList[0]._mg.metaVal || 40) : 40;
      const mValLow = lowMgList.length ? Number(lowMgList[0]._mg.mgVal || 0) : 0;
      partesP3.push(`Rentabilidad: <strong class="text-emerald-700">${okMg} de ${conMg.length}</strong> asesores cumplen su meta individual de margen${lowMgList.length ? ` (revisar <strong class="text-amber-800">${escHtml(lowMgList[0].Asesor)}</strong> en ${mValLow.toFixed(1)}% vs meta ${mObjLow.toFixed(1)}%)` : ''}.`);
    }
  }
  if (totNcUsd >= 1) {
    partesP3.push(`Notas de Credito restaron <strong class="text-rose-700">-${fmtUSD0(totNcUsd)}</strong>${totNcDocs > 0 ? ` (${fmtInt(totNcDocs)} NC)` : ''}${topNcAse ? `, concentradas en <strong class="text-slate-900">${escHtml(topNcAse.Asesor)}</strong> (-${fmtUSD0(Math.abs(topNcAse._ncOficial))})` : ''}.`);
  } else {
    partesP3.push('Sin impacto relevante de Notas de Credito en esta seleccion.');
  }
  if (totPendDocs > 0) {
    partesP3.push(`Caja inmediata: hay <strong class="text-amber-800">${fmtInt(totPendDocs)} pedidos aprobados pendientes de facturar</strong>${topPendAse ? ` (lidera ${escHtml(topPendAse.Asesor)} con ${fmtInt(topPendAse.Ped_Pendientes)})` : ''}.`);
  }

  const p3 = partesP3.join(' ');

  listEl.innerHTML = [p1, p2, p3]
    .filter(Boolean)
    .map(txt => `<p class="flex items-start gap-1.5"><span class="text-brand-teal font-bold">&bull;</span><span>${txt}</span></p>`)
    .join('');

  // 4 Pildoras Interactivas de Accion Directa (adaptables a modo claro y modo oscuro)
  if (chipsEl) {
    const mkClick = (ase, tab) => (ase && ase.Cod_Asesor_Norm)
      ? `onclick="window.abrirDrawerAsesor && window.abrirDrawerAsesor('${escHtml(ase.Cod_Asesor_Norm)}','${escHtml(ase.Asesor)}'${tab ? `,'${tab}'` : ''})" class="tc-ia-chip cursor-pointer rounded-lg px-3 py-2 transition"`
      : 'class="tc-ia-chip rounded-lg px-3 py-2"';

    chipsEl.innerHTML = `
      <div ${mkClick(liderPct)}>
        <p class="text-[9.5px] font-extrabold uppercase tracking-wider text-emerald-700">1. Lider % Cumplimiento</p>
        <p class="text-xs font-bold text-slate-900 truncate mt-0.5">${liderPct ? escHtml(liderPct.Asesor) : 'Sin cuota'}</p>
        <p class="text-[10.5px] text-slate-600 tabular-nums">${liderPct ? `${liderPct._avPct.toFixed(1)}% (${fmtUSD0(liderPct.Neto_Post_NC_USD)} / ${fmtUSD0(liderPct.Meta_Mes_USD)})` : '-'}</p>
      </div>
      <div ${mkClick(liderUsd)}>
        <p class="text-[9.5px] font-extrabold uppercase tracking-wider text-brand-teal">2. Lider Facturacion USD</p>
        <p class="text-xs font-bold text-slate-900 truncate mt-0.5">${liderUsd ? escHtml(liderUsd.Asesor) : '-'}</p>
        <p class="text-[10.5px] text-slate-600 tabular-nums">${liderUsd ? `${fmtUSD0(liderUsd.Neto_Post_NC_USD)}${liderUsd._proyCierre ? ' · Proy. ' + fmtUSDk(liderUsd._proyCierre) : ''}` : '-'}</p>
      </div>
      <div ${mkClick(focoRiesgo)}>
        <p class="text-[9.5px] font-extrabold uppercase tracking-wider ${focoRiesgo ? 'text-amber-700' : 'text-emerald-700'}">3. Foco Recuperacion Corte</p>
        <p class="text-xs font-bold text-slate-900 truncate mt-0.5">${focoRiesgo ? escHtml(focoRiesgo.Asesor) : '100% equipo en ritmo'}</p>
        <p class="text-[10.5px] ${focoRiesgo ? 'text-rose-700 font-semibold' : 'text-emerald-700 font-semibold'} tabular-nums">${focoRiesgo ? `-${fmtUSD0(Math.abs(focoRiesgo._difEsp))} vs esperado (${focoRiesgo._avPct.toFixed(1)}%)` : 'Todos sobre la marca esperada'}</p>
      </div>
      <div ${mkClick(topNcAse || topPendAse, topNcAse ? 'mov' : '')}>
        <p class="text-[9.5px] font-extrabold uppercase tracking-wider text-rose-700">4. NC y Pedidos Retenidos</p>
        <p class="text-xs font-bold text-slate-900 truncate mt-0.5">${totNcUsd >= 1 ? `-${fmtUSD0(totNcUsd)} en NC` : '$0 en NC'} &middot; ${fmtInt(totPendDocs)} pend.</p>
        <p class="text-[10.5px] text-slate-600 truncate">${topNcAse ? `Mayor NC: ${escHtml(topNcAse.Asesor)}` : (topPendAse ? `Pend.: ${escHtml(topPendAse.Asesor)} (${topPendAse.Ped_Pendientes})` : 'Operacion limpia al dia')}</p>
      </div>
    `;
  }
}

window.toggleDiagnosticoIA = function toggleDiagnosticoIA(boxId) {
  const box = document.getElementById(boxId);
  if (!box) return;
  const colapsado = box.classList.toggle('tc-ia-collapsed');
  const header = box.querySelector('.tc-ia-header');
  const label = box.querySelector('.tc-ia-toggle-lbl');
  if (header) header.setAttribute('aria-expanded', String(!colapsado));
  if (label) label.textContent = colapsado ? 'Ver diagnostico' : 'Ocultar';
};
