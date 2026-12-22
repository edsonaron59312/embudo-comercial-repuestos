let rentUbiActiva = 'TODAS';
let chartRentAsesores = null;
let chartRentScatter = null;

const META_MG_INDIV_PCT = {
  '575': 42.90, // Luis Quispe
  '576': 35.10, // Deybi Lopez
  '021': 38.20, // Javier Solis
  '895': 49.10, // Carlos Saguanay Cruz
  '449': 41.20, // Sergio Trillo
  '010': 35.60, // Carlos Malpartida
  '069': 45.30, // Felipe Valladares
  '941': 40.90, // Freddy Alarcon Baldeon
  '361': 38.50, // Gladys Sanchez
  '569': 32.50, // Manuel Zamora
  '042': 43.00, // Raul Luperdi
  '947': 41.84, // Jose Maco Sanchez / Asesor Nuevo
  '999': 41.84, // Asesor Nuevo (Pendiente Ingreso)
  '946': 36.80, // Astrid Garrido Arizola
  '461': 40.70, // Eduardo Javier Valdiviezo Nima
  '896': 40.20, // Sergio Cervantes Nunez
  '942': 37.10  // Rene Ticona Coila
};

const ORDEN_ZONA_UBI = { 'CENTRO': 1, 'NORTE': 2, 'SUR': 3 };
const META_MG_GLOBAL_PCT = 40.0;

function cambiarRentUbi(ubi) {
  rentUbiActiva = ubi;
  ['CENTRO', 'NORTE', 'SUR', 'TODAS'].forEach(u => {
    const btn = document.getElementById('btn-rent-' + u);
    if (!btn) return;
    btn.className = (ubi === u)
      ? 'px-2.5 py-1 text-[11px] font-semibold rounded-md bg-brand-dark text-white shadow-sm'
      : 'px-2.5 py-1 text-[11px] font-semibold rounded-md bg-slate-100 text-slate-700 hover:bg-slate-200';
  });
  renderRentabilidad();
}

function _nombreCorto(nombre) {
  const partes = String(nombre || '').trim().split(/\s+/);
  if (partes.length <= 2) return partes.join(' ');
  return partes[0] + ' ' + partes[1];
}

function _metaMgIndiv(cod) {
  const c = String(cod || '').trim();
  return META_MG_INDIV_PCT[c] !== undefined ? META_MG_INDIV_PCT[c] : META_MG_GLOBAL_PCT;
}

function _esOficinaLima(r) {
  const cod = String(r.Cod_Asesor_Norm || '').trim();
  const nom = String(r.Asesor || '').trim().toUpperCase();
  return cod === '001' || nom === 'OFICINA LIMA';
}

function _ventaRent(r) {
  if (!r) return 0;
  return r.Oficial_Activo ? Number(r.Oficial_Venta_Neta_USD || 0) : Number(r.Neto_Post_NC_USD || 0);
}

function _costoRent(r) {
  if (!r) return 0;
  if (r.Oficial_Activo && r.Oficial_Costo_USD !== undefined && r.Oficial_Costo_USD !== null) {
    return Number(r.Oficial_Costo_USD || 0);
  }
  return Number(r.Costo_Total_USD || 0);
}

function _metaRent(r) {
  if (!r || r._esOficina) return 0;
  const m = Number(r.Meta_Mes_USD || 0);
  if (m > 0) return m;
  return r.Oficial_Activo ? Number(r.Oficial_Cuota_USD || 0) : 0;
}


function _semaforoHTML(valor, objetivo, toleranciaAmbar, decimales, sufijo) {
  if (valor === null || valor === undefined || isNaN(valor)) {
    return '<span class="text-slate-400">-</span>';
  }
  let estado = 'rojo';
  if (valor >= objetivo) {
    estado = 'verde';
  } else if (valor >= (objetivo - toleranciaAmbar)) {
    estado = 'ambar';
  }

  const cfg = {
    verde: {
      cls: 'bg-emerald-50 text-emerald-700 border-emerald-200',
      svg: '<svg class="w-2.5 h-2.5 shrink-0" viewBox="0 0 10 10" fill="currentColor"><polygon points="5,1 9.5,8.5 0.5,8.5"/></svg>'
    },
    ambar: {
      cls: 'bg-amber-50 text-amber-700 border-amber-200',
      svg: '<svg class="w-2.5 h-2.5 shrink-0" viewBox="0 0 10 10" fill="currentColor"><rect x="1" y="3.5" width="8" height="3" rx="1"/></svg>'
    },
    rojo: {
      cls: 'bg-rose-50 text-rose-700 border-rose-200',
      svg: '<svg class="w-2.5 h-2.5 shrink-0" viewBox="0 0 10 10" fill="currentColor"><polygon points="5,9 9.5,1.5 0.5,1.5"/></svg>'
    }
  }[estado];

  return `<span class="inline-flex items-center justify-end gap-1 px-1.5 py-0.5 rounded border text-[11px] font-bold ${cfg.cls}">${cfg.svg}<span>${Number(valor).toFixed(decimales)}${sufijo}</span></span>`;
}

function _semaforoFooterHTML(valor, objetivo, toleranciaAmbar, decimales, sufijo) {
  if (valor === null || valor === undefined || isNaN(valor)) {
    return '<span class="text-slate-400">-</span>';
  }
  let estado = 'rojo';
  if (valor >= objetivo) {
    estado = 'verde';
  } else if (valor >= (objetivo - toleranciaAmbar)) {
    estado = 'ambar';
  }

  const cfg = {
    verde: {
      cls: 'text-emerald-300',
      svg: '<svg class="w-2.5 h-2.5 shrink-0" viewBox="0 0 10 10" fill="currentColor"><polygon points="5,1 9.5,8.5 0.5,8.5"/></svg>'
    },
    ambar: {
      cls: 'text-amber-300',
      svg: '<svg class="w-2.5 h-2.5 shrink-0" viewBox="0 0 10 10" fill="currentColor"><rect x="1" y="3.5" width="8" height="3" rx="1"/></svg>'
    },
    rojo: {
      cls: 'text-rose-300',
      svg: '<svg class="w-2.5 h-2.5 shrink-0" viewBox="0 0 10 10" fill="currentColor"><polygon points="5,9 9.5,1.5 0.5,1.5"/></svg>'
    }
  }[estado];

  return `<span class="inline-flex items-center justify-end gap-1 font-bold ${cfg.cls}">${cfg.svg}<span>${Number(valor).toFixed(decimales)}${sufijo}</span></span>`;
}


function _sparklineSVG(valores) {
  const arr = Array.isArray(valores) ? valores.map(v => Number(v || 0)) : [];
  if (arr.length < 2) return '';
  const maxV = Math.max(...arr);
  const minV = Math.min(...arr);
  if (maxV <= 0) return '';
  const w = 48, h = 16, pad = 2;
  const span = (maxV - minV) || 1;
  const pts = arr.map((v, i) => {
    const x = pad + (i * (w - pad * 2) / (arr.length - 1));
    const y = h - pad - ((v - minV) / span) * (h - pad * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');
  const sube = arr[arr.length - 1] >= arr[0];
  const color = sube ? '#059669' : '#D97706';
  return `<svg class="inline-block ml-2 align-middle shrink-0" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" title="Tendencia ultimos ${arr.length} dias"><polyline fill="none" stroke="${color}" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" points="${pts}"/></svg>`;
}

function _barProgressHTML(pct) {
  if (pct === null || pct === undefined || isNaN(pct)) return '';
  const w = Math.max(0, Math.min(100, Number(pct)));
  const bg = pct >= 100 ? 'bg-emerald-500' : (pct >= 70 ? 'bg-brand-teal' : 'bg-rose-400');
  return `<div class="w-full h-1 bg-slate-100 rounded-full overflow-hidden mt-1"><div class="h-full ${bg} rounded-full" style="width:${w.toFixed(0)}%"></div></div>`;
}


let _rentUltimaLista = [];
let _rentUltimosTotales = null;

async function exportarRentabilidadCSV() {
  if (!_rentUltimaLista.length) return;
  const per = String((lastData && lastData.periodo) || (document.getElementById('f-periodo') || {}).value || '2026-11').replace('_', '-');
  const corteAct = (typeof corteHastaFiltro !== 'undefined' && corteHastaFiltro) ? String(corteHastaFiltro) : '';
  const corte = (document.getElementById('f-dia') || {}).value || (corteAct ? `Al cierre ${corteAct} (Meta Mes 100%)` : 'Mes completo');

  const filas = _rentUltimaLista.map(r => {
    const esOfi = Boolean(r._esOficina);
    const metaMgPct = esOfi ? 0 : (Number(r.Meta_Mg_Pct || 0) > 0 ? Number(r.Meta_Mg_Pct) : _metaMgIndiv(r.Cod_Asesor_Norm));
    return {
      ubi: r.Ubi || '',
      cod: esOfi ? '-' : (r.Cod_Asesor_Norm || ''),
      asesor: r.Asesor || '',
      sede: esOfi ? 'Oficina' : (r.Zona || ''),
      es_oficina: esOfi,
      meta_mes: esOfi ? 0 : _metaRent(r),
      venta_neta: _ventaRent(r),
      costo_real: _costoRent(r),
      meta_mg_pct: metaMgPct
    };
  });

  try {
    if (typeof mostrarToast === 'function') mostrarToast('Generando reporte Excel (.xlsx)...', 'info');
    const extras = [];
    const fZ = (document.getElementById('f-zona')?.value || '').trim();
    const fA = (document.getElementById('f-asesor')?.value || '').trim();
    const fL = (document.getElementById('f-linea')?.value || '').trim();
    const fU = (document.getElementById('f-usuario')?.value || '').trim();
    if (fZ) extras.push(`Sede: ${fZ}`);
    if (fA) extras.push(`Asesor: ${fA}`);
    if (fL) extras.push(`Linea: ${fL}`);
    if (fU) extras.push(`Cotizador: ${fU}`);

    const res = await fetch('/api/exportar_rentabilidad_xlsx', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        periodo: per,
        corte: corte,
        zona_filtro: rentUbiActiva,
        reglas_lbl: (typeof aplicarReglas === 'undefined' || aplicarReglas) ? 'ON' : 'OFF',
        filtros_extra: extras.join('   •   '),
        filas: filas
      })
    });
    if (!res.ok) throw new Error('HTTP ' + res.status);
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `Rentabilidad_Tractocamiones_${per}_${rentUbiActiva}.xlsx`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    if (typeof mostrarToast === 'function') mostrarToast('Excel (.xlsx) descargado con formato gerencial.', 'ok');
  } catch (e) {
    if (typeof mostrarToast === 'function') mostrarToast('Error al generar Excel: ' + e.message, 'err');
  }
}

async function copiarResumenRentabilidad() {
  if (!_rentUltimosTotales || !_rentUltimaLista.length) return;
  const t = _rentUltimosTotales;
  const per = String((lastData && lastData.periodo) || (document.getElementById('f-periodo') || {}).value || '2026-11').replace('_', '-');
  const corteAct = (typeof corteHastaFiltro !== 'undefined' && corteHastaFiltro) ? String(corteHastaFiltro) : '';
  const dia = (document.getElementById('f-dia') || {}).value || (corteAct ? `Al cierre ${corteAct} (Meta Mes 100%)` : 'Mes completo');

  const lineas = [
    `RESUMEN COMERCIAL Y RENTABILIDAD - TRACTOCAMIONES (${per})`,
    `Corte: ${dia} | Filtro: ${rentUbiActiva}`,
    `----------------------------------------`,
    `TOTAL GENERAL: Venta ${fmtUSD0(t.totVenta)} / Meta ${fmtUSD0(t.totMeta)} (${t.cumplZona.toFixed(1)}%)`,
    `Margen Real: ${fmtUSD0(t.totMargen)} (${t.mgPctZona.toFixed(2)}%) | Meta Mg 40%: ${fmtUSD0(t.totMetaMg40USD)} (${t.cumplMg40.toFixed(1)}%)`,
    `Brecha vs Meta Venta: ${t.totVenta >= t.totMeta ? 'Meta superada (+' + fmtUSD0(t.totVenta - t.totMeta) + ')' : 'Faltan ' + fmtUSD0(t.totMeta - t.totVenta)}`,
    ``
  ];

  ['CENTRO', 'NORTE', 'SUR'].forEach(u => {
    const sub = _rentUltimaLista.filter(r => r.Ubi === u);
    if (!sub.length) return;
    const v = sub.reduce((s, r) => s + _ventaRent(r), 0);
    const m = sub.filter(r => !r._esOficina).reduce((s, r) => s + _metaRent(r), 0);
    const c = sub.reduce((s, r) => s + _costoRent(r), 0);
    const mg = v - c;
    const mp = v > 0 ? (mg / v * 100) : 0;
    const cp = m > 0 ? (v / m * 100) : 0;
    lineas.push(`ZONA ${u}: ${fmtUSD0(v)} / ${fmtUSD0(m)} (${cp.toFixed(1)}%) | Mg: ${fmtUSD0(mg)} (${mp.toFixed(2)}%)`);
  });

  const texto = lineas.join('\n');
  try {
    await navigator.clipboard.writeText(texto);
    if (typeof mostrarToast === 'function') mostrarToast('Resumen ejecutivo copiado al portapapeles.', 'ok');
  } catch (e) {
    prompt('Copia el resumen ejecutivo:', texto);
  }
}

function _destruirChartsRent() {
  if (chartRentAsesores) { chartRentAsesores.destroy(); chartRentAsesores = null; }
  if (chartRentScatter) { chartRentScatter.destroy(); chartRentScatter = null; }
}

function renderRentabilidad() {
  if (!lastData) return;
  const cont = document.getElementById('rent-contenedor');
  const resumenEl = document.getElementById('rent-resumen-bar');
  const all = lastData.resumen_asesores || [];

  const filtroAsesor = (document.getElementById('f-asesor') || {}).value || '';
  const filtroZona = (document.getElementById('f-zona') || {}).value || '';

  // 1. Filtrar asesores activos (excluyendo oficinas administrativas distintas a Oficina Lima)
  const lista = [];
  let oficinaLimaRow = null;

  all.forEach(r => {
    const cod = String(r.Cod_Asesor_Norm || '').trim();
    const nom = String(r.Asesor || '').trim().toUpperCase();

    if (_esOficinaLima(r)) {
      if (rentUbiActiva === 'TODAS' || rentUbiActiva === 'CENTRO') {
        oficinaLimaRow = Object.assign({}, r, {
          Cod_Asesor_Norm: '001',
          Asesor: 'Oficina Lima',
          Zona: r.Zona || 'Ate',
          Ubi: 'CENTRO',
          Meta_Mes_USD: 0,
          _esOficina: true
        });
      }
      return;
    }

    const perSel = String((lastData && lastData.periodo) || (document.getElementById('f-periodo') || {}).value || '2026-11').replace('_', '-');
    const esHist = perSel < '2026-11';
    if (cod === '030' || nom.startsWith('OFICINA')) return;
    if (esHist && cod === '999' && _ventaRent(r) === 0 && _metaRent(r) === 0) return;

    const movInact = (_ventaRent(r) !== 0 || Number(r.Oficial_NC_USD || 0) !== 0);
    const esInactivoMov = (r.Estado_Asesor !== 'ACTIVO' && cod !== '999' && movInact);
    const tuvoActividad = (movInact || _metaRent(r) > 0);
    if (esHist) {
      if (!tuvoActividad) return;
    } else {
      if (r.Estado_Asesor !== 'ACTIVO' && cod !== '999' && !esInactivoMov) return;
    }
    if (rentUbiActiva !== 'TODAS' && r.Ubi !== rentUbiActiva) return;

    const copia = Object.assign({}, r, { _esOficina: false, _esInactivoMov: esInactivoMov });
    if (esInactivoMov) {
      copia.Meta_Mes_USD = 0;
      copia.Oficial_Cuota_USD = 0;
    }
    if (!esHist && cod === '999') {
      const _hayDiaR = Boolean((document.getElementById('f-dia') || {}).value);
      const _fTotR = (lastData && lastData.meta_factor_tot !== undefined) ? Number(lastData.meta_factor_tot) : 1;
      const _cuotaN = Number((25000 * (_hayDiaR ? _fTotR : 1)).toFixed(2));
      copia.Asesor = 'Asesor Nuevo';
      copia.Ubi = 'NORTE';
      copia.Zona = copia.Zona || 'Trujillo';
      if (!Number(copia.Meta_Mes_USD || 0)) {
        copia.Meta_Mes_USD = _cuotaN;
        if (_hayDiaR && _cuotaN === 0) copia.Oficial_Cuota_USD = 0;
      }
    }
    lista.push(copia);
  });

  // 2. Garantizar cuota de Asesor Nuevo en Zona Norte (Trujillo) si no vino en resumen_asesores
  const perSelN = String((lastData && lastData.periodo) || (document.getElementById('f-periodo') || {}).value || '2026-11').replace('_', '-');
  const aplicaNorte = (perSelN >= '2026-11') && (rentUbiActiva === 'TODAS' || rentUbiActiva === 'NORTE') && !filtroAsesor && (!filtroZona || filtroZona.toUpperCase() === 'TRUJILLO');
  const yaTieneNuevo = lista.some(r => {
    const c = String(r.Cod_Asesor_Norm || '').trim();
    return c === '999';
  });
  if (aplicaNorte && !yaTieneNuevo) {
    const _hayDiaN = Boolean((document.getElementById('f-dia') || {}).value);
    const _fTotN = (lastData && lastData.meta_factor_tot !== undefined) ? Number(lastData.meta_factor_tot) : 1;
    const _cuotaNuevoN = Number((25000 * (_hayDiaN ? _fTotN : 1)).toFixed(2));
    lista.push({
      Cod_Asesor_Norm: '999',
      Asesor: 'Asesor Nuevo',
      Zona: 'Trujillo',
      Ubi: 'NORTE',
      Estado_Asesor: 'ACTIVO',
      Meta_Mes_USD: _cuotaNuevoN,
      Neto_Post_NC_USD: 0,
      Costo_Total_USD: 0,
      Margen_USD: 0,
      Margen_Pct: 0,
      _esOficina: false,
      _esCuotaPendiente: true
    });
  }

  // 3. Incluir Oficina Lima al final de Zona Centro si existe en la data
  if (oficinaLimaRow) {
    lista.push(oficinaLimaRow);
  }

  // Orden estricto: CENTRO -> NORTE -> SUR; dentro de cada zona mayor a menor venta, con Oficina Lima al final de Centro
  lista.sort((a, b) => {
    const oa = ORDEN_ZONA_UBI[a.Ubi] || 99;
    const ob = ORDEN_ZONA_UBI[b.Ubi] || 99;
    if (oa !== ob) return oa - ob;
    if (a._esOficina !== b._esOficina) return a._esOficina ? 1 : -1;
    if (Boolean(a._esInactivoMov) !== Boolean(b._esInactivoMov)) return a._esInactivoMov ? 1 : -1;
    return (_ventaRent(b) - _ventaRent(a)) || String(a.Asesor).localeCompare(String(b.Asesor));
  });

  const soloAsesores = lista.filter(r => !r._esOficina);
  const tieneCostoReal = lista.some(r => r.Oficial_Activo || (r.Costo_Total_USD !== undefined && r.Costo_Total_USD !== null));

  const totVenta = lista.reduce((s, r) => s + _ventaRent(r), 0);
  const totMeta = soloAsesores.reduce((s, r) => s + _metaRent(r), 0);
  const totMetaEsp = soloAsesores.reduce((s, r) => s + Number(r.Meta_Esperada_USD || 0), 0);
  const pctEsperadoCorte = (totMeta > 0 && totMetaEsp > 0) ? (totMetaEsp / totMeta * 100) : 70.0;
  const totCosto = tieneCostoReal ? lista.reduce((s, r) => s + _costoRent(r), 0) : 0;
  const totMargen = tieneCostoReal ? (totVenta - totCosto) : 0;
  const totMetaMgIndivUSD = soloAsesores.reduce((s, r) => s + (_metaRent(r) * ((Number(r.Meta_Mg_Pct || 0) > 0 ? Number(r.Meta_Mg_Pct) : _metaMgIndiv(r.Cod_Asesor_Norm)) / 100)), 0);
  const totMetaMg40USD = totMeta * (META_MG_GLOBAL_PCT / 100);
  const mgPctZona = (tieneCostoReal && totVenta > 0) ? (totMargen / totVenta * 100) : 0;
  const cumplZona = totMeta > 0 ? (totVenta / totMeta * 100) : 0;
  const cumplMg40 = totMetaMg40USD > 0 ? (totMargen / totMetaMg40USD * 100) : 0;
  const difPp = mgPctZona - META_MG_GLOBAL_PCT;
  _rentUltimaLista = lista;
  _rentUltimosTotales = { totVenta, totMeta, totCosto, totMargen, totMetaMg40USD, mgPctZona, cumplZona, cumplMg40 };

  resumenEl.innerHTML = `
    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase text-slate-500">Venta Neta (${escHtml(rentUbiActiva)})</p>
      <p class="text-xl font-bold text-slate-900 mt-0.5">${fmtUSD0(totVenta)}</p>
      <p class="text-xs text-slate-500 mt-0.5">Meta: ${fmtUSD0(totMeta)} (${cumplZona.toFixed(1)}%) | ${totVenta >= totMeta ? '<span class="text-emerald-700 font-semibold">+' + fmtUSD0(totVenta - totMeta) + '</span>' : '<span class="text-rose-700 font-semibold">Falta ' + fmtUSD0(totMeta - totVenta) + '</span>'}</p>
    </div>
    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase text-slate-500">Margen Bruto Real (USD)</p>
      <p class="text-xl font-bold ${tieneCostoReal ? 'text-emerald-700' : 'text-slate-400'} mt-0.5">${tieneCostoReal ? fmtUSD0(totMargen) : '-'}</p>
      <p class="text-xs text-slate-600 mt-0.5">Costo Real: ${tieneCostoReal ? fmtUSD0(totCosto) : '-'}</p>
    </div>
    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase text-slate-500">Meta Margen 40% (USD)</p>
      <p class="text-xl font-bold text-brand-dark mt-0.5">${fmtUSD0(totMetaMg40USD)}</p>
      <p class="text-xs ${cumplMg40 >= 100 ? 'text-emerald-700 font-semibold' : 'text-slate-500'} mt-0.5">Avance Mg: ${tieneCostoReal ? cumplMg40.toFixed(1) + '%' : '-'} (Indiv: ${fmtUSD0(totMetaMgIndivUSD)})</p>
    </div>
    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase text-slate-500">% Margen Real vs 40%</p>
      <p class="text-xl font-bold ${tieneCostoReal ? (mgPctZona >= META_MG_GLOBAL_PCT ? 'text-emerald-700' : 'text-rose-700') : 'text-slate-400'} mt-0.5">${tieneCostoReal ? mgPctZona.toFixed(2) + '%' : '-'}</p>
      <p class="text-xs ${difPp >= 0 ? 'text-emerald-700' : 'text-rose-700'} font-semibold mt-0.5">${tieneCostoReal ? ((difPp >= 0 ? '+' : '') + difPp.toFixed(2) + ' pp vs Meta 40.0%') : 'Meta global: 40.0%'}</p>
    </div>
  `;

  // Diagnostico Inteligente en Rentabilidad y Margen
  (function _renderIaRent() {
    const iaBox = document.getElementById('rent-ia-box');
    const iaList = document.getElementById('rent-ia-list');
    const iaTag = document.getElementById('rent-ia-tag');
    if (!iaBox || !iaList) return;
    if (!soloAsesores.length || !tieneCostoReal) {
      iaBox.classList.add('hidden');
      return;
    }
    iaBox.classList.remove('hidden');
    const zLbl = rentUbiActiva === 'TODAS' ? 'Nacional (Todas las Zonas)' : `Zona ${rentUbiActiva}`;
    if (iaTag) iaTag.textContent = zLbl;

    const conVenta = soloAsesores.filter(r => _ventaRent(r) > 0);
    const enriquecidosMg = conVenta.map(r => {
      const v = _ventaRent(r);
      const c = _costoRent(r);
      const u = v - c;
      const mp = v > 0 ? (u / v * 100) : 0;
      const metaP = Number(r.Meta_Mg_Pct || 0) > 0 ? Number(r.Meta_Mg_Pct) : _metaMgIndiv(r.Cod_Asesor_Norm);
      return { r, v, u, mp, metaP, difP: mp - metaP };
    });
    const topUtil = enriquecidosMg.slice().sort((a, b) => b.u - a.u)[0] || null;
    const bajoMeta = enriquecidosMg.filter(x => x.difP < -0.1).sort((a, b) => a.difP - b.difP);

    const f1 = `En <strong class="text-slate-900">${escHtml(zLbl)}</strong> generas <strong class="text-emerald-700">${fmtUSD0(totMargen)}</strong> de margen bruto real sobre <strong class="text-slate-900">${fmtUSD0(totVenta)}</strong> vendidos (<strong class="${difPp >= 0 ? 'text-emerald-700' : 'text-rose-700'}">${mgPctZona.toFixed(2)}%</strong> · ${difPp >= 0 ? '+' : ''}${difPp.toFixed(2)} pp vs meta global 40%).`;
    const f2 = topUtil
      ? `Mayor aportante de utilidad en dolares: <strong class="text-slate-900">${escHtml(topUtil.r.Asesor)}</strong> con <strong class="text-emerald-700">${fmtUSD0(topUtil.u)}</strong> (${topUtil.mp.toFixed(2)}% de margen sobre ${fmtUSD0(topUtil.v)}).`
      : '';
    const f3 = bajoMeta.length
      ? `<strong class="text-amber-800">${bajoMeta.length} de ${enriquecidosMg.length}</strong> asesores con venta estan debajo de su meta individual de margen; principal oportunidad en <strong class="text-amber-800">${escHtml(bajoMeta[0].r.Asesor)}</strong> (${bajoMeta[0].mp.toFixed(2)}% vs meta ${bajoMeta[0].metaP.toFixed(1)}%).`
      : `<strong class="text-emerald-700">100% de los asesores con venta</strong> superan hoy su meta individual de margen.`;

    iaList.innerHTML = [f1, f2, f3]
      .filter(Boolean)
      .map(t => `<p class="flex items-start gap-1.5"><span class="text-brand-teal font-bold">&bull;</span><span>${t}</span></p>`)
      .join('');
  })();

  _destruirChartsRent();

  if (!lista.length) {
    cont.innerHTML = '<div class="bg-white rounded-xl border border-slate-200 p-8 text-center text-sm text-slate-500">No hay asesores activos para esta seleccion.</div>';
    return;
  }

  const zonasOrden = ['CENTRO', 'NORTE', 'SUR'].filter(u => lista.some(r => r.Ubi === u));
  const tbodyHTML = zonasOrden.map(u => {
    const sub = lista.filter(r => r.Ubi === u);
    const cantAsesoresSub = sub.filter(r => !r._esOficina).length;
    const tieneOfiSub = sub.some(r => r._esOficina);

    const headerZona = `
      <tr class="bg-slate-100 border-y border-slate-300">
        <td colspan="12" class="px-3 py-1.5 text-[11px] font-bold uppercase tracking-wider text-brand-dark">
          Zona ${u} (${cantAsesoresSub} asesores${tieneOfiSub ? ' + Oficina Lima' : ''})
        </td>
      </tr>
    `;

    const filasZona = sub.map(r => {
      const esOfi = Boolean(r._esOficina);
      const esInact = Boolean(r._esInactivoMov);
      const sinMeta = esOfi || esInact;
      const venta = _ventaRent(r);
      const meta = sinMeta ? 0 : _metaRent(r);
      const metaMgPct = sinMeta ? null : (Number(r.Meta_Mg_Pct || 0) > 0 ? Number(r.Meta_Mg_Pct) : _metaMgIndiv(r.Cod_Asesor_Norm));
      const metaMgUSD = sinMeta ? 0 : (meta * (metaMgPct / 100));
      const costo = tieneCostoReal ? _costoRent(r) : null;
      const margen = tieneCostoReal ? (venta - costo) : null;
      const mgPct = (tieneCostoReal && venta > 0) ? (margen / venta * 100) : null;
      const cumplVenta = (!esOfi && meta > 0) ? (venta / meta * 100) : null;
      const cumplMg = (!esOfi && tieneCostoReal && metaMgUSD > 0) ? (margen / metaMgUSD * 100) : null;

      const rowCls = esOfi
        ? 'bg-amber-50/50 hover:bg-amber-50 transition border-b border-slate-200 italic'
        : 'hover:bg-sky-50/50 transition border-b border-slate-100 cursor-pointer';

      const clickAttr = (esOfi || r._esCuotaPendiente) ? '' : `data-cod="${escHtml(r.Cod_Asesor_Norm)}" data-val="${escHtml(r.Asesor)}" onclick="abrirDrawerAsesor(this.dataset.cod, this.dataset.val)"`;
      const badgeSede = esOfi
        ? '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-900">Oficina</span>'
        : `<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-sky-100 text-sky-900">${escHtml(r.Zona || '-')}</span>`;

      const mgColor = mgPct === null
        ? 'text-slate-400'
        : (esOfi ? (mgPct >= META_MG_GLOBAL_PCT ? 'text-emerald-700' : 'text-rose-700') : (mgPct >= metaMgPct ? 'text-emerald-700' : 'text-rose-700'));

      return `
        <tr ${clickAttr} class="${rowCls}">
          <td class="px-2.5 py-2 font-mono text-xs text-slate-500">${esOfi ? '-' : escHtml(r.Cod_Asesor_Norm)}</td>
          <td class="px-2.5 py-2 font-bold ${esOfi ? 'text-slate-700' : 'text-slate-900'} whitespace-nowrap">
            ${escHtml(r.Asesor)}${!sinMeta ? _sparklineSVG(r.Spark_7d) : ''}${r._esCuotaPendiente ? ' <span class="ml-1 px-1.5 py-0.5 rounded text-[9px] font-bold bg-slate-200 text-slate-700">CUOTA PEND.</span>' : ''}${esInact ? ' <span class="ml-1 px-1.5 py-0.5 rounded text-[9px] font-bold bg-rose-100 text-rose-700">INACTIVO / NC</span>' : ''}
          </td>
          <td class="px-2.5 py-2 text-center">${badgeSede}</td>
          <td class="px-2.5 py-2 text-right font-medium text-slate-700">${!esOfi && meta > 0 ? fmtUSD0(meta) : '-'}</td>
          <td class="px-2.5 py-2 text-right font-bold ${venta > 0 ? 'text-emerald-700' : 'text-slate-400'}">${fmtUSD0(venta)}</td>
          <td class="px-2.5 py-2 text-right whitespace-nowrap">${_semaforoHTML(cumplVenta, pctEsperadoCorte, 10.0, 1, '%')}${_barProgressHTML(cumplVenta)}</td>
          <td class="px-2.5 py-2 text-right text-slate-600">${tieneCostoReal ? fmtUSD0(costo) : '-'}</td>
          <td class="px-2.5 py-2 text-right font-medium text-slate-700 bg-slate-50/70">${!esOfi && meta > 0 ? metaMgPct.toFixed(2) + '%' : '-'}</td>
          <td class="px-2.5 py-2 text-right font-medium text-slate-700 bg-slate-50/70">${!esOfi && meta > 0 ? fmtUSD0(metaMgUSD) : '-'}</td>
          <td class="px-2.5 py-2 text-right font-bold text-brand-dark">${tieneCostoReal ? fmtUSD0(margen) : '-'}</td>
          <td class="px-2.5 py-2 text-right whitespace-nowrap">${_semaforoHTML(mgPct, esOfi ? META_MG_GLOBAL_PCT : metaMgPct, 2.0, 2, '%')}</td>
          <td class="px-2.5 py-2 text-right whitespace-nowrap">${_semaforoHTML(cumplMg, pctEsperadoCorte, 10.0, 1, '%')}</td>
        </tr>
      `;
    }).join('');

    const v = sub.reduce((s, r) => s + _ventaRent(r), 0);
    const m = sub.filter(r => !r._esOficina).reduce((s, r) => s + _metaRent(r), 0);
    const c = tieneCostoReal ? sub.reduce((s, r) => s + _costoRent(r), 0) : null;
    const mg = tieneCostoReal ? (v - c) : null;
    const mMgUSD = sub.filter(r => !r._esOficina).reduce((s, r) => s + (_metaRent(r) * ((Number(r.Meta_Mg_Pct || 0) > 0 ? Number(r.Meta_Mg_Pct) : _metaMgIndiv(r.Cod_Asesor_Norm)) / 100)), 0);
    const mMgPct = m > 0 ? (mMgUSD / m * 100) : 0;
    const mp = (tieneCostoReal && v > 0) ? (mg / v * 100) : null;
    const cp = m > 0 ? (v / m * 100) : 0;
    const cMg = (tieneCostoReal && mMgUSD > 0) ? (mg / mMgUSD * 100) : null;

    const subRow = `
      <tr class="bg-sky-50/70 font-bold border-b-2 border-slate-300">
        <td colspan="3" class="px-2.5 py-2 text-brand-dark uppercase">Subtotal Zona ${u} (${cantAsesoresSub}${tieneOfiSub ? ' + Ofi.' : ''})</td>
        <td class="px-2.5 py-2 text-right text-slate-800">${fmtUSD0(m)}</td>
        <td class="px-2.5 py-2 text-right text-emerald-700">${fmtUSD0(v)}</td>
        <td class="px-2.5 py-2 text-right whitespace-nowrap">${m > 0 ? _semaforoHTML(cp, pctEsperadoCorte, 10.0, 1, '%') : '-'}</td>
        <td class="px-2.5 py-2 text-right text-slate-700">${tieneCostoReal ? fmtUSD0(c) : '-'}</td>
        <td class="px-2.5 py-2 text-right text-slate-700">${m > 0 ? mMgPct.toFixed(2) + '%' : '-'}</td>
        <td class="px-2.5 py-2 text-right text-slate-800">${fmtUSD0(mMgUSD)}</td>
        <td class="px-2.5 py-2 text-right text-brand-dark">${tieneCostoReal ? fmtUSD0(mg) : '-'}</td>
        <td class="px-2.5 py-2 text-right whitespace-nowrap">${_semaforoHTML(mp, mMgPct, 2.0, 2, '%')}</td>
        <td class="px-2.5 py-2 text-right whitespace-nowrap">${_semaforoHTML(cMg, pctEsperadoCorte, 10.0, 1, '%')}</td>
      </tr>
    `;

    return headerZona + filasZona + subRow;
  }).join('');

  cont.innerHTML = `
    <div style="display:none !important;" class="grid grid-cols-1 xl:grid-cols-2 gap-4">
      <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
        <div class="flex items-center justify-between mb-3">
          <div>
            <h3 class="text-xs font-bold text-slate-900 uppercase tracking-wide">Venta Neta, Margen USD y % Margen por Asesor</h3>
            <p class="text-[11px] text-slate-500">Ordenado por Zona (Centro, Norte, Sur) de mayor a menor venta</p>
          </div>
        </div>
        <div class="relative h-[320px]">
          <canvas id="chart-rent-asesores"></canvas>
        </div>
      </div>

      <div class="bg-white rounded-xl shadow-sm border border-slate-200 p-4">
        <div class="flex items-center justify-between mb-3">
          <div>
            <h3 class="text-xs font-bold text-slate-900 uppercase tracking-wide">Matriz de Rentabilidad por Asesor (Venta USD vs % Margen)</h3>
            <p class="text-[11px] text-slate-500">Cuadrantes frente al promedio de venta y meta global del 40%</p>
          </div>
        </div>
        <div class="relative h-[320px]">
          <canvas id="chart-rent-scatter"></canvas>
        </div>
      </div>
    </div>

    <div class="bg-white rounded-xl shadow-sm border border-slate-200 overflow-hidden">
      <div class="p-4 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
        <div>
          <div class="flex flex-wrap items-center gap-2">
            <h3 class="text-sm font-bold text-slate-900 uppercase">Detalle de Rentabilidad y Metas de Margen por Zona</h3>
            <button type="button" onclick="copiarResumenRentabilidad()" class="px-2.5 py-1 rounded-md bg-slate-100 hover:bg-slate-200 border border-slate-300 text-[11px] font-semibold text-slate-700">Copiar Resumen</button>
            <button type="button" onclick="exportarRentabilidadCSV()" class="px-2.5 py-1 rounded-md bg-brand-teal text-white hover:opacity-95 text-[11px] font-semibold">Exportar Excel</button>
            <button type="button" onclick="window.print()" class="px-2.5 py-1 rounded-md bg-brand-dark text-white hover:opacity-95 text-[11px] font-semibold">Imprimir / PDF</button>
          </div>
          <p class="text-[11px] text-slate-500">Ordenado: Centro &rarr; Norte &rarr; Sur | Incluye cuota Asesor Nuevo (Norte) y Venta/Costo/Margen de Oficina Lima (sin meta)</p>
        </div>
        <div class="flex flex-wrap items-center gap-2 text-[11px]">
          <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 font-semibold"><svg class="w-2.5 h-2.5" viewBox="0 0 10 10" fill="currentColor"><polygon points="5,1 9.5,8.5 0.5,8.5"/></svg>Cumple (&ge;${pctEsperadoCorte.toFixed(0)}%)</span>
          <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200 font-semibold"><svg class="w-2.5 h-2.5" viewBox="0 0 10 10" fill="currentColor"><rect x="1" y="3.5" width="8" height="3" rx="1"/></svg>Cerca</span>
          <span class="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 font-semibold"><svg class="w-2.5 h-2.5" viewBox="0 0 10 10" fill="currentColor"><polygon points="5,9 9.5,1.5 0.5,1.5"/></svg>Debajo</span>
          <span class="text-slate-500 font-medium ml-1">${soloAsesores.length} asesores${oficinaLimaRow ? ' + Oficina Lima' : ''}</span>
        </div>
      </div>
      <div class="overflow-x-auto">
        <table class="w-full text-left border-collapse text-xs">
          <thead>
            <tr class="bg-brand-dark text-white font-semibold">
              <th class="px-2.5 py-2.5">Cod</th>
              <th class="px-2.5 py-2.5">Asesor Comercial</th>
              <th class="px-2.5 py-2.5 text-center">Sede</th>
              <th class="px-2.5 py-2.5 text-right">Meta Mes</th>
              <th class="px-2.5 py-2.5 text-right">Venta Neta</th>
              <th class="px-2.5 py-2.5 text-right">% Cumpl.</th>
              <th class="px-2.5 py-2.5 text-right">Costo Real</th>
              <th class="px-2.5 py-2.5 text-right bg-brand-teal">Meta Mg % Indiv.</th>
              <th class="px-2.5 py-2.5 text-right bg-brand-teal">Meta Mg USD</th>
              <th class="px-2.5 py-2.5 text-right">Margen USD</th>
              <th class="px-2.5 py-2.5 text-right">% Margen</th>
              <th class="px-2.5 py-2.5 text-right">% Cumpl. Mg</th>
            </tr>
          </thead>
          <tbody>
            ${tbodyHTML}
          </tbody>
          <tfoot>
            <tr class="bg-slate-800 text-white font-bold">
              <td colspan="3" class="px-2.5 py-2.5 uppercase">Total General (${soloAsesores.length}${oficinaLimaRow ? ' + Ofi.' : ''}) - Meta 40%</td>
              <td class="px-2.5 py-2.5 text-right">${fmtUSD0(totMeta)}</td>
              <td class="px-2.5 py-2.5 text-right text-emerald-300">${fmtUSD0(totVenta)}</td>
              <td class="px-2.5 py-2.5 text-right whitespace-nowrap">${_semaforoFooterHTML(cumplZona, pctEsperadoCorte, 10.0, 1, '%')}</td>
              <td class="px-2.5 py-2.5 text-right">${tieneCostoReal ? fmtUSD0(totCosto) : '-'}</td>
              <td class="px-2.5 py-2.5 text-right text-sky-200">${META_MG_GLOBAL_PCT.toFixed(2)}%</td>
              <td class="px-2.5 py-2.5 text-right text-sky-200">${fmtUSD0(totMetaMg40USD)}</td>
              <td class="px-2.5 py-2.5 text-right text-sky-300">${tieneCostoReal ? fmtUSD0(totMargen) : '-'}</td>
              <td class="px-2.5 py-2.5 text-right whitespace-nowrap">${tieneCostoReal ? _semaforoFooterHTML(mgPctZona, META_MG_GLOBAL_PCT, 2.0, 2, '%') : '-'}</td>
              <td class="px-2.5 py-2.5 text-right whitespace-nowrap">${tieneCostoReal ? _semaforoFooterHTML(cumplMg40, pctEsperadoCorte, 10.0, 1, '%') : '-'}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </div>
  `;

  _dibujarGraficasRentabilidad(soloAsesores, tieneCostoReal);
}

function _dibujarGraficasRentabilidad(lista, tieneCostoReal) {
  const ctxBar = document.getElementById('chart-rent-asesores');
  const ctxScat = document.getElementById('chart-rent-scatter');
  if (!ctxBar || !ctxScat || typeof Chart === 'undefined') return;

  const labels = lista.map(r => _nombreCorto(r.Asesor));
  const ventas = lista.map(r => _ventaRent(r));
  const margenes = lista.map(r => tieneCostoReal ? (_ventaRent(r) - _costoRent(r)) : 0);
  const mgPcts = lista.map((r, i) => (tieneCostoReal && ventas[i] > 0) ? Number((margenes[i] / ventas[i] * 100).toFixed(2)) : 0);
  const metaMgPcts = lista.map(r => Number(r.Meta_Mg_Pct || 0) > 0 ? Number(r.Meta_Mg_Pct) : _metaMgIndiv(r.Cod_Asesor_Norm));

  const mgPointColors = mgPcts.map((val, idx) => {
    const meta = metaMgPcts[idx] || 40;
    if (val >= meta) return '#059669';
    if (val >= meta - 2) return '#D97706';
    return '#DC2626';
  });

  chartRentAsesores = new Chart(ctxBar, {
    type: 'bar',
    data: {
      labels,
      datasets: [
        {
          label: 'Venta Neta USD',
          data: ventas,
          backgroundColor: 'rgba(203, 213, 225, 0.72)',
          hoverBackgroundColor: '#94A3B8',
          borderRadius: 6,
          borderSkipped: false,
          maxBarThickness: 28,
          yAxisID: 'y',
          order: 4
        },
        {
          label: 'Margen Bruto USD',
          data: margenes,
          backgroundColor: '#074F69',
          hoverBackgroundColor: '#0F172A',
          borderRadius: 6,
          borderSkipped: false,
          maxBarThickness: 28,
          yAxisID: 'y',
          order: 3
        },
        {
          label: 'Meta Mg % Indiv.',
          type: 'line',
          data: metaMgPcts,
          borderColor: '#64748B',
          borderDash: [4, 4],
          borderWidth: 1.6,
          pointRadius: 0,
          pointHoverRadius: 4,
          tension: 0.15,
          yAxisID: 'y1',
          order: 2
        },
        {
          label: '% Margen Real',
          type: 'line',
          data: mgPcts,
          borderColor: '#059669',
          backgroundColor: '#059669',
          pointBackgroundColor: mgPointColors,
          pointBorderColor: '#FFFFFF',
          pointBorderWidth: 1.5,
          borderWidth: 2.2,
          pointRadius: 4.5,
          pointHoverRadius: 6.5,
          tension: 0.28,
          yAxisID: 'y1',
          order: 1
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      onClick: (evt, elems) => {
        if (elems && elems.length > 0) {
          const item = lista[elems[0].index];
          if (item && item.Asesor && !item._esCuotaPendiente) {
            if (typeof abrirDrawerAsesor === 'function' && item.Cod_Asesor_Norm) {
              abrirDrawerAsesor(item.Cod_Asesor_Norm, item.Asesor);
            } else {
              seleccionarAsesor(item.Asesor);
            }
          }
        }
      },
      plugins: {
        legend: {
          position: 'top',
          align: 'end',
          labels: {
            usePointStyle: true,
            pointStyle: 'circle',
            boxWidth: 7,
            boxHeight: 7,
            padding: 14,
            color: '#475569',
            font: { size: 11, weight: '600' }
          }
        },
        tooltip: {
          backgroundColor: '#0F172A',
          titleColor: '#F8FAFC',
          bodyColor: '#E2E8F0',
          borderColor: '#1E293B',
          borderWidth: 1,
          padding: 10,
          cornerRadius: 8,
          usePointStyle: true,
          callbacks: {
            label: (ctx) => {
              if (ctx.dataset.yAxisID === 'y1') return ` ${ctx.dataset.label}: ${Number(ctx.parsed.y || 0).toFixed(2)}%`;
              return ` ${ctx.dataset.label}: ${fmtUSD0(ctx.parsed.y)}`;
            }
          }
        }
      },
      scales: {
        x: {
          grid: { display: false },
          border: { display: false },
          ticks: { color: '#475569', font: { size: 10.5, weight: '600' }, maxRotation: 35, minRotation: 0 }
        },
        y: {
          beginAtZero: true,
          border: { display: false },
          grid: { color: '#F1F5F9' },
          ticks: { color: '#64748B', font: { size: 10 }, callback: v => '$' + (v / 1000).toFixed(0) + 'k' }
        },
        y1: {
          beginAtZero: true,
          suggestedMax: 65,
          position: 'right',
          border: { display: false },
          grid: { drawOnChartArea: false },
          ticks: { color: '#059669', font: { size: 10, weight: '600' }, callback: v => v + '%' }
        }
      }
    }
  });


  const yRef = META_MG_GLOBAL_PCT;
  const puntos = lista.filter(r => _ventaRent(r) > 0).map(r => {
    const v = _ventaRent(r);
    const m = tieneCostoReal ? (v - _costoRent(r)) : 0;
    const mp = (tieneCostoReal && v > 0) ? Number((m / v * 100).toFixed(2)) : 0;
    return {
      x: v,
      y: mp,
      asesor: r.Asesor,
      corto: _nombreCorto(r.Asesor),
      zona: r.Zona || '',
      margen: m,
      metaMgPct: (Number(r.Meta_Mg_Pct || 0) > 0 ? Number(r.Meta_Mg_Pct) : _metaMgIndiv(r.Cod_Asesor_Norm))
    };
  });

  const promVenta = puntos.length ? (puntos.reduce((s, p) => s + p.x, 0) / puntos.length) : 0;

  const overlayPlugin = {
    id: 'rentScatterOverlay',
    afterDatasetsDraw(chart) {
      const { ctx, chartArea: { left, right, top, bottom }, scales: { x, y } } = chart;
      ctx.save();
      ctx.setLineDash([5, 4]);
      ctx.lineWidth = 1.2;

      if (yRef >= y.min && yRef <= y.max) {
        const py = y.getPixelForValue(yRef);
        ctx.strokeStyle = '#059669';
        ctx.beginPath(); ctx.moveTo(left, py); ctx.lineTo(right, py); ctx.stroke();
        ctx.fillStyle = '#047857';
        ctx.font = 'bold 10px sans-serif';
        ctx.fillText('Meta Global 40% Mg', left + 6, py - 5);
      }

      if (promVenta > 0 && promVenta >= x.min && promVenta <= x.max) {
        const px = x.getPixelForValue(promVenta);
        ctx.strokeStyle = '#64748B';
        ctx.beginPath(); ctx.moveTo(px, top); ctx.lineTo(px, bottom); ctx.stroke();
        ctx.fillStyle = '#475569';
        ctx.font = 'bold 10px sans-serif';
        ctx.fillText('Prom. Venta', px + 5, top + 12);
      }

      ctx.setLineDash([]);
      ctx.font = '600 9px sans-serif';
      ctx.font = '600 10px Inter, system-ui, -apple-system, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      const meta = chart.getDatasetMeta(0);
      const area = chart.chartArea;
      const placed = [];
      const dotBoxes = meta.data.map(pt => ({ x1: pt.x - 7, y1: pt.y - 7, x2: pt.x + 7, y2: pt.y + 7 }));

      const overlaps = (a, b) => !(a.x2 < b.x1 || a.x1 > b.x2 || a.y2 < b.y1 || a.y1 > b.y2);
      const insideArea = (b) => b.x1 >= area.left + 2 && b.x2 <= area.right - 2 && b.y1 >= area.top + 2 && b.y2 <= area.bottom - 2;

      const items = meta.data.map((pt, idx) => {
        const d = puntos[idx];
        if (!d) return null;
        const tw = ctx.measureText(d.corto).width;
        return { idx, px: pt.x, py: pt.y, text: d.corto, w: tw + 8, h: 14 };
      }).filter(Boolean).sort((a, b) => a.px - b.px);

      const offsets = [
        [0, -14], [0, 15], [24, -12], [-24, -12], [24, 13], [-24, 13],
        [0, -26], [0, 27], [38, 0], [-38, 0], [32, -24], [-32, -24],
        [32, 24], [-32, 24], [0, -38], [0, 39], [46, -16], [-46, -16]
      ];

      items.forEach((it) => {
        let chosen = null;
        for (const [dx, dy] of offsets) {
          const cx = it.px + dx;
          const cy = it.py + dy;
          const box = { x1: cx - it.w / 2, y1: cy - it.h / 2, x2: cx + it.w / 2, y2: cy + it.h / 2, cx, cy };
          if (!insideArea(box)) continue;
          const hitLabel = placed.some(p => overlaps(box, p));
          const hitDot = dotBoxes.some((db, j) => j !== it.idx && overlaps(box, db));
          if (!hitLabel && !hitDot) {
            chosen = box;
            break;
          }
        }
        if (!chosen) {
          const cx = Math.min(area.right - it.w / 2 - 2, Math.max(area.left + it.w / 2 + 2, it.px));
          const cy = Math.min(area.bottom - it.h / 2 - 2, Math.max(area.top + it.h / 2 + 2, it.py - 14));
          chosen = { x1: cx - it.w / 2, y1: cy - it.h / 2, x2: cx + it.w / 2, y2: cy + it.h / 2, cx, cy };
        }
        placed.push(chosen);

        const dist = Math.hypot(chosen.cx - it.px, chosen.cy - it.py);
        if (dist > 17) {
          ctx.beginPath();
          ctx.strokeStyle = 'rgba(148, 163, 184, 0.75)';
          ctx.lineWidth = 0.9;
          ctx.moveTo(it.px, it.py);
          ctx.lineTo(chosen.cx, chosen.cy);
          ctx.stroke();
        }

        ctx.fillStyle = 'rgba(255, 255, 255, 0.88)';
        ctx.fillRect(chosen.x1, chosen.y1, it.w, it.h);
        ctx.fillStyle = '#0F172A';
        ctx.fillText(it.text, chosen.cx, chosen.cy);
      });
      ctx.restore();
    }
  };

  chartRentScatter = new Chart(ctxScat, {
    type: 'scatter',
    data: {
      datasets: [{
        label: 'Asesores Activos',
        data: puntos,
        pointRadius: 6,
        pointHoverRadius: 8,
        backgroundColor: puntos.map(p => (p.y >= p.metaMgPct ? '#059669' : '#DC2626')),
        borderColor: '#FFFFFF',
        borderWidth: 1.5
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      onClick: (evt, elems) => {
        if (elems && elems.length > 0) {
          const d = puntos[elems[0].index];
          if (d && d.asesor) seleccionarAsesor(d.asesor);
        }
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (ctx) => {
              const d = ctx.raw;
              return `${d.asesor} (${d.zona}) | Venta: ${fmtUSD0(d.x)} | Mg: ${fmtUSD0(d.margen)} (${d.y}% vs Meta ${d.metaMgPct}%)`;
            }
          }
        }
      },
      scales: {
        x: {
          beginAtZero: true,
          title: { display: true, text: 'Venta Neta Post-NC (USD)', font: { size: 10, weight: 'bold' } },
          ticks: { font: { size: 10 }, callback: v => '$' + (v / 1000).toFixed(0) + 'k' }
        },
        y: {
          min: (puntos.length ? Math.max(0, Math.floor((Math.min(...puntos.map(p => Number(p.y || 0)), 40) - 5) / 5) * 5) : 0),
          max: (puntos.length ? Math.ceil((Math.max(...puntos.map(p => Number(p.y || 0)), 45) + 5) / 5) * 5 : 60),
          title: { display: true, text: '% Margen Real', font: { size: 10, weight: 'bold' } },
          ticks: { font: { size: 10 }, callback: v => v + '%' }
        }
      }
    },
    plugins: [overlayPlugin]
  });
}
