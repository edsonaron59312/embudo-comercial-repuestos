
const _CLI_ROLES_MARGEN = new Set(['ADMIN_MAESTRO', 'GERENCIA_REPUESTOS']);
let _cliPuedeVerMargen = false;
let _cliRolChecked = false;

async function _cliVerificarPermisoMargen() {
  if (_cliRolChecked) return _cliPuedeVerMargen;
  try {
    const res = await fetch('/api/auth/me');
    if (res.ok) {
      const data = await res.json();
      const rol = data && data.user ? data.user.rol : '';
      _cliPuedeVerMargen = _CLI_ROLES_MARGEN.has(rol);
    }
  } catch (_) {
    _cliPuedeVerMargen = false;
  }
  _cliRolChecked = true;
  return _cliPuedeVerMargen;
}

let _cliData = null;
let _cliSegmento = 'todos';
let _cliBusqueda = '';
let _cliTopPareto = 20;
let _cliOrden = 'venta';
let _chartCliPareto = null;
let _chartCliScatter = null;
let _chartCliRetencion = null;
let _chartCliDrawer = null;

function _cliFmtK(v) {
  const n = Number(v || 0);
  const s = n < 0 ? '-' : '';
  const a = Math.abs(n);
  if (a >= 1000) return s + '$' + (a / 1000).toFixed(1) + 'k';
  return s + '$' + Math.round(a);
}

function _cliSparkSVG(arr) {
  const vals = Array.isArray(arr) ? arr.map(v => Number(v || 0)) : [];
  if (vals.length < 2) return '<span class="text-slate-300">-</span>';
  const maxV = Math.max(...vals);
  if (maxV <= 0) return '<span class="text-slate-300">-</span>';
  const w = 64, h = 20, pad = 2;
  const pts = vals.map((v, i) => {
    const x = pad + (i * (w - pad * 2) / (vals.length - 1));
    const y = h - pad - (v / maxV) * (h - pad * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ');
  const last = vals[vals.length - 1];
  const prev = vals[vals.length - 2];
  const clr = last === 0 ? '#DC2626' : (last >= prev ? '#059669' : '#D97706');
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" class="inline-block align-middle"><polyline fill="none" stroke="${clr}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" points="${pts}"/></svg>`;
}

function _destruirChartsClientes() {
  if (_chartCliPareto) { _chartCliPareto.destroy(); _chartCliPareto = null; }
  if (_chartCliScatter) { _chartCliScatter.destroy(); _chartCliScatter = null; }
  if (_chartCliRetencion) { _chartCliRetencion.destroy(); _chartCliRetencion = null; }
}

async function cargarClientesAnalytics() {
  const cont = document.getElementById('vista-clientes');
  if (!cont) return;

  cont.innerHTML = `
    <div class="bg-white rounded-xl border border-slate-200 p-8 text-center">
      <div class="inline-block w-6 h-6 border-2 border-brand-teal border-t-transparent rounded-full animate-spin mb-2"></div>
      <p class="text-xs font-semibold text-slate-600">Analizando cartera de clientes, Pareto ABC y retencion historica...</p>
    </div>
  `;

  const per = (document.getElementById('f-periodo') || {}).value || '';
  const ubi = (document.getElementById('f-ubi') || {}).value || 'TODAS';
  const zona = (document.getElementById('f-zona') || {}).value || '';
  const estAse = (document.getElementById('f-estado-ase') || {}).value || '';
  const ase = (document.getElementById('f-asesor') || {}).value || '';
  const dia = (typeof fechaFiltro !== 'undefined' && fechaFiltro)
    ? fechaFiltro
    : ((document.getElementById('f-dia') || {}).value || '');

  const reglasOn = (typeof aplicarReglas !== 'undefined') ? (aplicarReglas ? '1' : '0') : '1';
  _cliBusqueda = '';
  const qs = new URLSearchParams({
    periodo: per,
    ubi: ubi || 'TODAS',
    zona: zona,
    estado_asesor: estAse,
    asesor: ase,
    dia: dia,
    meses_hist: '6',
    aplicar_reglas: reglasOn,
  });
  try {
    await _cliVerificarPermisoMargen();
    const res = await fetch('/api/clientes_analytics?' + qs.toString());
    const data = await res.json();
    if (!data.ok) {
      cont.innerHTML = `<div class="bg-rose-50 border border-rose-200 rounded-xl p-5 text-xs text-rose-800 font-medium">${escHtml(data.error || 'No se pudo cargar Clientes.')}</div>`;
      return;
    }
    _cliData = data;
    renderVistaClientes();
  } catch (err) {
    cont.innerHTML = `<div class="bg-rose-50 border border-rose-200 rounded-xl p-5 text-xs text-rose-800 font-medium">Error de conexion al cargar Inteligencia de Clientes.</div>`;
  }
}

function cambiarCliSegmento(seg) {
  _cliSegmento = seg;
  renderTablaClientes();
  document.querySelectorAll('[data-cli-seg]').forEach(b => {
    const act = b.dataset.cliSeg === seg;
    b.className = act
      ? 'px-2.5 py-1 rounded-md text-[11px] font-bold bg-slate-900 text-white shadow-sm'
      : 'px-2.5 py-1 rounded-md text-[11px] font-semibold bg-white border border-slate-200 text-slate-600 hover:bg-slate-50';
  });
}

function cambiarCliTopPareto(val) {
  _cliTopPareto = val;
  document.querySelectorAll('[data-cli-top]').forEach(b => {
    const act = String(b.dataset.cliTop) === String(val);
    b.className = act
      ? 'px-2.5 py-1 rounded-md text-[11px] font-bold bg-brand-teal text-white'
      : 'px-2.5 py-1 rounded-md text-[11px] font-semibold bg-slate-100 text-slate-600 hover:bg-slate-200';
  });
  _dibujarParetoClientes();
}

function _obtenerListaFiltradaClientes() {
  if (!_cliData) return [];
  const activos = _cliData.matriz_clientes || [];
  const silenciosos = _cliData.clientes_silenciosos || [];
  let base = [];

  if (_cliSegmento === 'A') base = activos.filter(c => c.clase_abc === 'A');
  else if (_cliSegmento === 'B') base = activos.filter(c => c.clase_abc === 'B');
  else if (_cliSegmento === 'C') base = activos.filter(c => c.clase_abc === 'C');
  else if (_cliSegmento === 'riesgo') base = activos.filter(c => c.en_riesgo).concat(silenciosos);
  else if (_cliSegmento === 'mg_bajo') base = activos.filter(c => c.margen_pct < 38.0);
  else base = activos.slice();

  const q = (_cliBusqueda || '').trim().toUpperCase();
  if (q) {
    base = base.filter(c =>
      String(c.cliente || '').toUpperCase().includes(q) ||
      String(c.ruc || '').toUpperCase().includes(q) ||
      String(c.asesor || '').toUpperCase().includes(q) ||
      String(c.zona || '').toUpperCase().includes(q)
    );
  }

  base.sort((a, b) => {
    if (_cliOrden === 'margen') return (b.margen_pct - a.margen_pct);
    if (_cliOrden === 'caida') return ((a.var_vs_3m_pct ?? 999) - (b.var_vs_3m_pct ?? 999));
    if (_cliOrden === 'recencia') return (b.dias_recencia - a.dias_recencia);
    return (b.venta_usd - a.venta_usd) || (b.prom_3m_usd - a.prom_3m_usd);
  });

  return base;
}

async function exportarClientesCSV() {
  const rows = _obtenerListaFiltradaClientes();
  if (!rows.length) {
    if (typeof mostrarToast === 'function') mostrarToast('No hay clientes filtrados para exportar.', 'warn');
    return;
  }

  const per = ((_cliData && _cliData.kpis && _cliData.kpis.periodo) || (document.getElementById('f-periodo') || {}).value || 'periodo');
  const segLabels = {
    todos: 'Todos',
    A: 'Clase A (80%)',
    B: 'Clase B (15%)',
    C: 'Clase C (5%)',
    riesgo: 'En Riesgo / Caida',
    mg_bajo: 'Margen Critico <38%',
  };
  const filtrosPartes = [
    `Periodo: ${per}`,
    `Segmento: ${segLabels[_cliSegmento] || _cliSegmento}`,
    `Orden: ${_cliOrden}`,
    `Reglas Negocio: ${(typeof aplicarReglas === 'undefined' || aplicarReglas) ? 'ON' : 'OFF'}`,
  ];
  const fUbi = (document.getElementById('f-ubi')?.value || '').trim();
  const fZona = (document.getElementById('f-zona')?.value || '').trim();
  const fAse = (document.getElementById('f-asesor')?.value || '').trim();
  const fDia = ((typeof fechaFiltro !== 'undefined' && fechaFiltro) ? fechaFiltro : (document.getElementById('f-dia')?.value || '')).trim();
  if (fDia) filtrosPartes.push(`Fecha: ${fDia}`);
  if (fUbi && fUbi !== 'TODAS') filtrosPartes.push(`Ubi: ${fUbi}`);
  if (fZona) filtrosPartes.push(`Zona: ${fZona}`);
  if (fAse) filtrosPartes.push(`Asesor: ${fAse}`);
  if (_cliBusqueda) filtrosPartes.push(`Busqueda: ${_cliBusqueda}`);

  const columnas = [
    'Rank', 'Clase ABC', 'RUC / Doc', 'Cliente', 'Asesor', 'Sede',
    'Facturado Neto USD', '% Part.', '% Acum.', 'Prom. 3M USD', 'Var. vs 3M %',
  ];
  if (_cliPuedeVerMargen) {
    columnas.push('Margen Real USD', '% Margen');
  }
  columnas.push('Pedidos', 'Ultima Compra', 'Dias Recencia');

  let totVenta = 0, totMargen = 0, totPed = 0;
  const filas = rows.map(r => {
    const vta = Number(r.venta_usd || 0);
    const mgU = Number(r.margen_usd || 0);
    const ped = Number(r.pedidos || 0);
    totVenta += vta;
    totMargen += mgU;
    totPed += ped;

    const abcLbl = r.clase_abc === 'R' ? 'FUGA' : (r.clase_abc || '');
    const fila = [
      r.rank || '',
      abcLbl,
      String(r.ruc || ''),
      String(r.cliente || ''),
      String(r.asesor || ''),
      String(r.zona || ''),
      Number(vta.toFixed(2)),
      `${Number(r.pct_part || 0).toFixed(2)}%`,
      `${Number(r.pct_acum || 0).toFixed(2)}%`,
      Number(Number(r.prom_3m_usd || 0).toFixed(2)),
      r.var_vs_3m_pct !== null && r.var_vs_3m_pct !== undefined ? `${Number(r.var_vs_3m_pct).toFixed(1)}%` : 'NUEVO',
    ];
    if (_cliPuedeVerMargen) {
      fila.push(Number(mgU.toFixed(2)), `${Number(r.margen_pct || 0).toFixed(2)}%`);
    }
    fila.push(ped, r.ultima_compra || '-', Number(r.dias_recencia || 0));
    return fila;
  });

  const mgPondTot = totVenta > 0 ? ((totMargen / totVenta) * 100).toFixed(2) : '0.00';
  const filaTotal = [
    '', '', '', `TOTAL CARTERA FILTRADA (${rows.length.toLocaleString('en-US')} clientes)`, '', '',
    Number(totVenta.toFixed(2)), '', '', '', '',
  ];
  if (_cliPuedeVerMargen) {
    filaTotal.push(Number(totMargen.toFixed(2)), `${mgPondTot}%`);
  }
  filaTotal.push(totPed, '', '');
  filas.push(filaTotal);

  let kpisTxt = `RESUMEN EJECUTIVO   |   Clientes Exportados: ${rows.length.toLocaleString('en-US')}   |   Facturado Neto: ${fmtUSD0(totVenta)}   |   Pedidos: ${fmtInt(totPed)}`;
  if (_cliPuedeVerMargen) {
    kpisTxt += `   |   Margen Real: ${fmtUSD0(totMargen)} (${mgPondTot}%)`;
  }

  const hojas = [
    {
      nombre: 'Cartera_Clientes_Pareto',
      kpis_texto: kpisTxt,
      columnas,
      filas,
    },
  ];

  const evo = (_cliData && _cliData.evolucion_retencion) || [];
  if (evo.length) {
    hojas.push({
      nombre: 'Evolucion_Retencion',
      columnas: ['Periodo', 'Clientes Activos', 'Base Recurrente USD', 'Clientes Nuevos USD', 'Recuperados USD', '% Retencion'],
      filas: evo.map(e => [
        e.periodo || '',
        Number(e.clientes_activos || 0),
        Number(Number(e.recurrente_usd || 0).toFixed(2)),
        Number(Number(e.nuevo_usd || 0).toFixed(2)),
        Number(Number(e.recuperado_usd || 0).toFixed(2)),
        `${Number(e.retencion_pct || 0).toFixed(1)}%`,
      ]),
    });
  }

  if (typeof window.enviarPayloadExcelModulo === 'function') {
    await window.enviarPayloadExcelModulo({
      titulo: 'Directorio Analitico de Clientes y Pareto ABC',
      subtitulo: filtrosPartes.join('   •   '),
      nombre_archivo: `Cartera_Clientes_Pareto_${per}`,
      hojas,
    });
  }
}
window.exportarClientesExcel = exportarClientesCSV;

function renderVistaClientes() {
  if (!_cliData) return;
  const cont = document.getElementById('vista-clientes');
  if (!cont) return;
  _destruirChartsClientes();

  const k = _cliData.kpis || {};
  const activos = _cliData.matriz_clientes || [];
  const cntA = activos.filter(c => c.clase_abc === 'A').length;
  const cntB = activos.filter(c => c.clase_abc === 'B').length;
  const cntC = activos.filter(c => c.clase_abc === 'C').length;
  const cntMgBajo = activos.filter(c => c.margen_pct < 38.0).length;
  const difMg = (k.margen_ponderado_pct || 0) - (k.meta_mg_global_pct || 40.0);

  cont.innerHTML = `
    <!-- 1. KPIs EJECUTIVOS DE CARTERA -->
    <section class="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-5 gap-3">
      <div class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
        <p class="text-[11px] font-bold uppercase tracking-wide text-slate-500">Clientes Facturados</p>
        <p class="text-2xl font-extrabold text-slate-900 mt-1 tabular-nums">${fmtInt(k.clientes_facturados)}</p>
        <p class="text-xs text-slate-500 mt-1 tabular-nums">
          <span class="text-emerald-700 font-semibold">${fmtInt(k.clientes_recurrentes)} rec.</span> &middot;
          <span class="text-brand-teal font-semibold">${fmtInt(k.clientes_nuevos)} nuevos</span>
        </p>
      </div>
      <div class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
        <p class="text-[11px] font-bold uppercase tracking-wide text-slate-500">Concentracion Pareto (80%)</p>
        <p class="text-2xl font-extrabold text-brand-teal mt-1 tabular-nums">${fmtInt(k.pareto_80_cant)} <span class="text-sm font-bold text-slate-400">(${k.pareto_80_pct_clientes}%)</span></p>
        <p class="text-xs text-slate-500 mt-1">Clientes Clase A sostienen el 80%</p>
      </div>
      <div class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
        <p class="text-[11px] font-bold uppercase tracking-wide text-slate-500">Ticket Prom. / Cliente</p>
        <p class="text-2xl font-extrabold text-slate-900 mt-1 tabular-nums">${fmtUSD0(k.ticket_promedio_usd)}</p>
        <p class="text-xs text-slate-500 mt-1 tabular-nums">Frecuencia: ${k.pedidos_prom_cliente || 0} ped/cli</p>
      </div>
      <div class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
        <p class="text-[11px] font-bold uppercase tracking-wide text-slate-500">Margen Ponderado</p>
        <p class="text-2xl font-extrabold ${(k.margen_ponderado_pct || 0) >= 40 ? 'text-emerald-700' : 'text-amber-700'} mt-1 tabular-nums">${(k.margen_ponderado_pct || 0).toFixed(2)}%</p>
        <p class="text-xs ${difMg >= 0 ? 'text-emerald-700' : 'text-rose-700'} font-semibold mt-1 tabular-nums">${fmtUSD0(k.margen_total_usd)} (${difMg >= 0 ? '+' : ''}${difMg.toFixed(1)} pp vs 40%)</p>
      </div>
      <div class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
        <p class="text-[11px] font-bold uppercase tracking-wide text-slate-500">Cartera en Riesgo</p>
        <p class="text-2xl font-extrabold ${(k.en_riesgo_cant || 0) > 0 ? 'text-rose-700' : 'text-emerald-700'} mt-1 tabular-nums">${fmtInt(k.en_riesgo_cant)}</p>
        <p class="text-xs text-slate-500 mt-1 tabular-nums">Brecha est.: <strong class="text-rose-700">${fmtUSD0(k.en_riesgo_monto_usd)}</strong></p>
      </div>
    </section>

        <!-- 3B. CARTERA SIN ATENCION (CLIENTES DORMIDOS) -->
    <section class="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
      <div class="p-3.5 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 bg-slate-50/70">
        <div>
          <h3 class="text-xs font-extrabold uppercase tracking-wider text-slate-800">Cartera sin Atencion (Clientes Dormidos)</h3>
          <p id="cli-inac-sub" class="text-[11px] text-slate-500">Clientes con compras en 2026 que no han vuelto a comprar recientemente.</p>
        </div>
        <div class="flex flex-wrap items-center gap-1.5">
          <button type="button" onclick="cargarClientesInactivos(30)" class="cli-inac-btn px-2.5 py-1 rounded-md text-[11px] font-bold bg-slate-200 text-slate-700 hover:bg-[#074F69] hover:text-white transition" data-dias="30">30 - 59 dias</button>
          <button type="button" onclick="cargarClientesInactivos(60)" class="cli-inac-btn px-2.5 py-1 rounded-md text-[11px] font-bold bg-slate-200 text-slate-700 hover:bg-[#074F69] hover:text-white transition" data-dias="60">60 - 89 dias</button>
          <button type="button" onclick="cargarClientesInactivos(90)" class="cli-inac-btn px-2.5 py-1 rounded-md text-[11px] font-bold bg-slate-200 text-slate-700 hover:bg-[#074F69] hover:text-white transition" data-dias="90">90+ dias</button>
          <button type="button" onclick="exportarClientesInactivosCSV()" class="px-2.5 py-1 rounded-md text-[11px] font-bold bg-[#074F69] text-white hover:bg-slate-800 transition">Exportar Excel</button>
          <button type="button" onclick="togglePanelInactivos()" id="cli-inac-toggle" class="px-2.5 py-1 rounded-md text-[11px] font-semibold border border-slate-300 text-slate-600 hover:bg-slate-100">Ver lista</button>
        </div>
      </div>
      <div id="cli-inac-body" class="hidden p-3.5">
        <div class="overflow-x-auto max-h-80 overflow-y-auto">
          <table class="w-full text-left border-collapse text-[11px]">
            <thead class="sticky top-0 bg-slate-100 text-[10px] uppercase text-slate-600">
              <tr>
                <th class="py-2 px-2">RUC</th>
                <th class="py-2 px-2">Cliente</th>
                <th class="py-2 px-2">Ultimo Asesor</th>
                <th class="py-2 px-2">Ult. Compra</th>
                <th class="py-2 px-2 text-right">Dias</th>
                <th class="py-2 px-2 text-right">Fact. 2026</th>
                <th class="py-2 px-2">Telefono / Contacto</th>
                <th class="py-2 px-2">Direccion</th>
              </tr>
            </thead>
            <tbody id="cli-inac-tbody" class="divide-y divide-slate-100"></tbody>
          </table>
        </div>
      </div>
    </section>

    <!-- 4. TABLA MAESTRA ANALITICA DE CARTERA -->
    <section class="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
      <div class="p-4 border-b border-slate-200 space-y-3">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 class="text-xs font-extrabold uppercase tracking-wider text-slate-800">Directorio Analitico de Clientes</h3>
            <p class="text-[11px] text-slate-500">Haz clic en cualquier fila para inspeccionar su historico 12M, SKUs y pedidos pendientes.</p>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <input id="cli-search-input" name="cli_q_nofill" type="search" autocomplete="new-password" readonly onfocus="this.removeAttribute('readonly');" value="" placeholder="Buscar cliente, RUC o asesor..."
              oninput="_cliBusqueda=this.value; renderTablaClientes();"
              class="text-xs border border-slate-300 rounded-lg px-3 py-1.5 w-56 focus:outline-none focus:border-brand-teal">
            <select onchange="_cliOrden=this.value; renderTablaClientes();" class="text-xs font-semibold text-slate-700 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5">
              <option value="venta" ${_cliOrden === 'venta' ? 'selected' : ''}>Orden: Facturado USD</option>
              <option value="margen" ${_cliOrden === 'margen' ? 'selected' : ''}>Orden: Margen %</option>
              <option value="caida" ${_cliOrden === 'caida' ? 'selected' : ''}>Orden: Mayor Caida 3M</option>
              <option value="recencia" ${_cliOrden === 'recencia' ? 'selected' : ''}>Orden: Mayor Inactividad</option>
            </select>
            <button type="button" onclick="exportarClientesCSV()" class="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-brand-teal text-white text-xs font-semibold transition">
              Exportar Excel (.xlsx)
            </button>
          </div>
        </div>

        <div class="flex flex-wrap items-center gap-1.5">
          <button type="button" data-cli-seg="todos" onclick="cambiarCliSegmento('todos')" class="px-2.5 py-1 rounded-md text-[11px] font-bold ${_cliSegmento === 'todos' ? 'bg-slate-900 text-white shadow-sm' : 'bg-white border border-slate-200 text-slate-600'}">Todos (${fmtInt(activos.length)})</button>
          <button type="button" data-cli-seg="A" onclick="cambiarCliSegmento('A')" class="px-2.5 py-1 rounded-md text-[11px] font-semibold ${_cliSegmento === 'A' ? 'bg-slate-900 text-white shadow-sm' : 'bg-white border border-slate-200 text-slate-600'}">Clase A - 80% (${fmtInt(cntA)})</button>
          <button type="button" data-cli-seg="B" onclick="cambiarCliSegmento('B')" class="px-2.5 py-1 rounded-md text-[11px] font-semibold ${_cliSegmento === 'B' ? 'bg-slate-900 text-white shadow-sm' : 'bg-white border border-slate-200 text-slate-600'}">Clase B - 15% (${fmtInt(cntB)})</button>
          <button type="button" data-cli-seg="C" onclick="cambiarCliSegmento('C')" class="px-2.5 py-1 rounded-md text-[11px] font-semibold ${_cliSegmento === 'C' ? 'bg-slate-900 text-white shadow-sm' : 'bg-white border border-slate-200 text-slate-600'}">Clase C - 5% (${fmtInt(cntC)})</button>
          <button type="button" data-cli-seg="riesgo" onclick="cambiarCliSegmento('riesgo')" class="px-2.5 py-1 rounded-md text-[11px] font-semibold ${_cliSegmento === 'riesgo' ? 'bg-slate-900 text-white shadow-sm' : 'bg-white border border-slate-200 text-rose-700'}">En Riesgo / Caida (${fmtInt(k.en_riesgo_cant)})</button>
          <button type="button" data-cli-seg="mg_bajo" onclick="cambiarCliSegmento('mg_bajo')" class="px-2.5 py-1 rounded-md text-[11px] font-semibold ${_cliSegmento === 'mg_bajo' ? 'bg-slate-900 text-white shadow-sm' : 'bg-white border border-slate-200 text-amber-700'}">Margen Critico &lt;38% (${fmtInt(cntMgBajo)})</button>
        </div>
      </div>

      <div class="overflow-x-auto">
        <table class="w-full text-left border-collapse text-xs">
          <thead>
            <tr class="bg-slate-900 text-white text-[11px] uppercase tracking-wider">
              <th class="px-3 py-2.5">ABC</th>
              <th class="px-3 py-2.5">Cliente / RUC / Asesor</th>
              <th class="px-3 py-2.5 text-center">Tendencia 6M</th>
              <th class="px-3 py-2.5 text-right">Facturado Neto</th>
              <th class="px-3 py-2.5 text-right">% Part / Acum</th>
              <th class="px-3 py-2.5 text-right">Var. vs Prom 3M</th>
              <th class="px-3 py-2.5 text-right">Margen Real</th>
              <th class="px-3 py-2.5 text-right">Recencia / Ped</th>
            </tr>
          </thead>
          <tbody id="tbody-clientes-maestra" class="divide-y divide-slate-100"></tbody>
        </table>
      </div>
    </section>
  `;

  _dibujarParetoClientes();
  _dibujarScatterClientes();
  _dibujarRetencionClientes();
  renderTablaClientes();
  setTimeout(() => {
    const inp = document.getElementById('cli-search-input');
    const lastU = (localStorage.getItem('tc_last_username') || '').trim().toLowerCase();
    if (inp && inp.value && (! _cliBusqueda || inp.value.trim().toLowerCase() === lastU)) {
      inp.value = '';
      _cliBusqueda = '';
      renderTablaClientes();
    }
  }, 150);
}

function _dibujarParetoClientes() {
  const ctx = document.getElementById('chart-cli-pareto');
  if (!ctx || !_cliData || typeof Chart === 'undefined') return;
  if (_chartCliPareto) { _chartCliPareto.destroy(); _chartCliPareto = null; }

  const all = _cliData.matriz_clientes || [];
  let sub = [];
  if (String(_cliTopPareto) === '80') {
    sub = all.filter(c => c.clase_abc === 'A').slice(0, 60);
  } else {
    sub = all.slice(0, Number(_cliTopPareto) || 20);
  }

  const labels = sub.map(c => c.cliente.length > 18 ? c.cliente.slice(0, 18) + '...' : c.cliente);
  const ventas = sub.map(c => c.venta_usd);
  const acums = sub.map(c => c.pct_acum);
  const colors = sub.map(c => c.clase_abc === 'A' ? '#074F69' : (c.clase_abc === 'B' ? '#64748B' : '#CBD5E1'));
  const linea80 = sub.map(() => 80);

  _chartCliPareto = new Chart(ctx, {
    type: 'bar',
    data: {
      labels,
      datasets: [
        {
          label: 'Facturado Neto USD',
          data: ventas,
          backgroundColor: colors,
          hoverBackgroundColor: '#0F172A',
          borderRadius: 5,
          maxBarThickness: 28,
          yAxisID: 'y',
          order: 3
        },
        {
          label: '% Acumulado',
          type: 'line',
          data: acums,
          borderColor: '#D97706',
          backgroundColor: '#D97706',
          borderWidth: 2.2,
          pointRadius: 2.5,
          pointHoverRadius: 5,
          tension: 0.25,
          yAxisID: 'y1',
          order: 1
        },
        {
          label: 'Corte Pareto 80%',
          type: 'line',
          data: linea80,
          borderColor: '#94A3B8',
          borderDash: [4, 4],
          borderWidth: 1.4,
          pointRadius: 0,
          yAxisID: 'y1',
          order: 2
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      onClick: (evt, elems) => {
        if (elems && elems.length > 0) {
          const item = sub[elems[0].index];
          if (item && item.cliente) abrirDrawerCliente(item.cliente);
        }
      },
      plugins: {
        legend: { position: 'top', align: 'end', labels: { usePointStyle: true, boxWidth: 7, font: { size: 10.5, weight: '600' } } },
        tooltip: {
          backgroundColor: '#0F172A',
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            title: (items) => {
              const it = sub[items[0].dataIndex];
              return it ? `${it.cliente} (Clase ${it.clase_abc})` : '';
            },
            label: (c) => c.dataset.yAxisID === 'y1' ? ` ${c.dataset.label}: ${Number(c.parsed.y || 0).toFixed(1)}%` : ` ${c.dataset.label}: ${fmtUSD0(c.parsed.y)}`
          }
        }
      },
      scales: {
        x: { grid: { display: false }, border: { display: false }, ticks: { font: { size: 9.5 }, maxRotation: 40, minRotation: 25 } },
        y: { beginAtZero: true, border: { display: false }, grid: { color: '#F1F5F9' }, ticks: { font: { size: 10 }, callback: v => _cliFmtK(v) } },
        y1: { beginAtZero: true, max: 100, position: 'right', border: { display: false }, grid: { drawOnChartArea: false }, ticks: { font: { size: 10 }, color: '#D97706', callback: v => v + '%' } }
      }
    }
  });
}

function _dibujarScatterClientes() {
  const ctx = document.getElementById('chart-cli-scatter');
  if (!ctx || !_cliData || typeof Chart === 'undefined') return;
  if (_chartCliScatter) { _chartCliScatter.destroy(); _chartCliScatter = null; }

  const k = _cliData.kpis || {};
  const promV = Number(k.promedio_venta_cli_usd || 1);
  const metaMg = Number(k.meta_mg_global_pct || 40.0);
  const top60 = (_cliData.matriz_clientes || []).slice(0, 60);

  const est = [], sens = [], pot = [], trans = [];
  top60.forEach(c => {
    const pt = { x: c.venta_usd, y: c.margen_pct, r: Math.max(4, Math.min(13, 3 + Math.sqrt(c.pedidos || 1) * 1.4)), _cli: c };
    if (c.venta_usd >= promV && c.margen_pct >= metaMg) est.push(pt);
    else if (c.venta_usd >= promV && c.margen_pct < metaMg) sens.push(pt);
    else if (c.venta_usd < promV && c.margen_pct >= metaMg) pot.push(pt);
    else trans.push(pt);
  });

  _chartCliScatter = new Chart(ctx, {
    type: 'bubble',
    data: {
      datasets: [
        { label: 'Estrategicos', data: est, backgroundColor: 'rgba(5, 150, 105, 0.72)', borderColor: '#059669' },
        { label: 'Vol. Sensible', data: sens, backgroundColor: 'rgba(220, 38, 38, 0.72)', borderColor: '#DC2626' },
        { label: 'Alto Potencial', data: pot, backgroundColor: 'rgba(7, 79, 105, 0.65)', borderColor: '#074F69' },
        { label: 'Transaccional', data: trans, backgroundColor: 'rgba(148, 163, 184, 0.65)', borderColor: '#64748B' }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      onClick: (evt, elems) => {
        if (elems && elems.length > 0) {
          const ds = _chartCliScatter.data.datasets[elems[0].datasetIndex];
          const pt = ds && ds.data[elems[0].index];
          if (pt && pt._cli) abrirDrawerCliente(pt._cli.cliente);
        }
      },
      plugins: {
        legend: { position: 'top', align: 'end', labels: { usePointStyle: true, boxWidth: 7, font: { size: 10, weight: '600' } } },
        tooltip: {
          backgroundColor: '#0F172A',
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: (c) => {
              const cli = c.raw && c.raw._cli;
              if (!cli) return '';
              return `${cli.cliente}: ${fmtUSD0(cli.venta_usd)} | Mg ${cli.margen_pct}% | ${cli.pedidos} ped`;
            }
          }
        }
      },
      scales: {
        x: { beginAtZero: true, border: { display: false }, grid: { color: '#F1F5F9' }, ticks: { font: { size: 10 }, callback: v => _cliFmtK(v) } },
        y: { beginAtZero: true, suggestedMax: 70, border: { display: false }, grid: { color: '#F1F5F9' }, ticks: { font: { size: 10 }, callback: v => v + '%' } }
      }
    }
  });
}

function _dibujarRetencionClientes() {
  const ctx = document.getElementById('chart-cli-retencion');
  if (!ctx || !_cliData || typeof Chart === 'undefined') return;
  if (_chartCliRetencion) { _chartCliRetencion.destroy(); _chartCliRetencion = null; }

  const evo = _cliData.evolucion_retencion || [];
  const labels = evo.map(e => e.periodo);

  _chartCliRetencion = new Chart(ctx, {
    type: 'bar',
    data: {
      labels,
      datasets: [
        { label: 'Base Recurrente USD', data: evo.map(e => e.recurrente_usd), backgroundColor: '#074F69', borderRadius: 4, stack: 'v', yAxisID: 'y', order: 4 },
        { label: 'Clientes Nuevos USD', data: evo.map(e => e.nuevo_usd), backgroundColor: '#10B981', borderRadius: 4, stack: 'v', yAxisID: 'y', order: 3 },
        { label: 'Recuperados USD', data: evo.map(e => e.recuperado_usd), backgroundColor: '#38BDF8', borderRadius: 4, stack: 'v', yAxisID: 'y', order: 2 },
        { label: 'Tasa Retencion %', type: 'line', data: evo.map(e => e.retencion_pct), borderColor: '#D97706', backgroundColor: '#D97706', borderWidth: 2.2, pointRadius: 4, tension: 0.25, yAxisID: 'y1', order: 1 }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      plugins: {
        legend: { position: 'top', align: 'end', labels: { usePointStyle: true, boxWidth: 7, font: { size: 10.5, weight: '600' } } },
        tooltip: {
          backgroundColor: '#0F172A',
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: (c) => c.dataset.yAxisID === 'y1' ? ` ${c.dataset.label}: ${c.parsed.y}%` : ` ${c.dataset.label}: ${fmtUSD0(c.parsed.y)}`
          }
        }
      },
      scales: {
        x: { stacked: true, grid: { display: false }, border: { display: false }, ticks: { font: { size: 10.5, weight: '600' } } },
        y: { stacked: true, beginAtZero: true, border: { display: false }, grid: { color: '#F1F5F9' }, ticks: { font: { size: 10 }, callback: v => _cliFmtK(v) } },
        y1: { beginAtZero: true, max: 100, position: 'right', border: { display: false }, grid: { drawOnChartArea: false }, ticks: { font: { size: 10 }, color: '#D97706', callback: v => v + '%' } }
      }
    }
  });
}

function renderTablaClientes() {
  const tbody = document.getElementById('tbody-clientes-maestra');
  if (!tbody) return;
  const rows = _obtenerListaFiltradaClientes().slice(0, 150);

  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="8" class="px-4 py-8 text-center text-xs text-slate-400">No hay clientes para los filtros seleccionados.</td></tr>';
    return;
  }

  tbody.innerHTML = rows.map(r => {
    const abcCls = r.clase_abc === 'A'
      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
      : (r.clase_abc === 'B' ? 'bg-sky-50 text-sky-800 border-sky-200' : (r.clase_abc === 'R' ? 'bg-rose-50 text-rose-800 border-rose-200' : 'bg-slate-100 text-slate-600 border-slate-200'));
    const abcLbl = r.clase_abc === 'R' ? 'FUGA' : r.clase_abc;
    const varHtml = r.var_vs_3m_pct === null
      ? '<span class="px-1.5 py-0.5 rounded bg-sky-50 text-brand-teal text-[10px] font-bold">NUEVO</span>'
      : `<span class="font-bold tabular-nums ${r.var_vs_3m_pct >= 0 ? 'text-emerald-700' : (r.var_vs_3m_pct <= -40 ? 'text-rose-700' : 'text-amber-700')}">${r.var_vs_3m_pct >= 0 ? '+' : ''}${r.var_vs_3m_pct}%</span>`;
    const mgCls = r.margen_pct >= 40 ? 'text-emerald-700' : (r.margen_pct >= 38 ? 'text-amber-700' : 'text-rose-700');
    const recCls = r.dias_recencia > 30 ? 'text-rose-700 font-bold' : 'text-slate-600';

    return `
      <tr data-cli="${escHtml(r.cliente)}" onclick="abrirDrawerCliente(this.dataset.cli)" class="hover:bg-sky-50/50 cursor-pointer transition">
        <td class="px-3 py-2.5 whitespace-nowrap">
          <div class="flex items-center gap-1.5">
            <span class="font-mono text-[10px] text-slate-400 w-6">${r.rank ? '#' + r.rank : '-'}</span>
            <span class="px-1.5 py-0.5 rounded border text-[10px] font-extrabold ${abcCls}">${abcLbl}</span>
          </div>
        </td>
        <td class="px-3 py-2.5 max-w-[280px]">
          <p class="font-bold text-slate-900 truncate">${escHtml(r.cliente)}</p>
          <p class="text-[10.5px] text-slate-500 truncate">
            ${r.ruc ? `<span class="font-mono">${escHtml(r.ruc)}</span> &middot; ` : ''}${escHtml(r.asesor)} (${escHtml(r.zona)})
          </p>
        </td>
        <td class="px-3 py-2.5 text-center">${_cliSparkSVG(r.spark_6m)}</td>
        <td class="px-3 py-2.5 text-right font-bold tabular-nums ${r.venta_usd > 0 ? 'text-slate-900' : 'text-rose-700'}">
          ${fmtUSD0(r.venta_usd)}
          ${r.inactivo_mes ? `<p class="text-[10px] font-normal text-slate-400">Prom 3M: ${fmtUSD0(r.prom_3m_usd)}</p>` : ''}
        </td>
        <td class="px-3 py-2.5 text-right tabular-nums">
          <span class="font-semibold text-slate-700">${r.pct_part.toFixed(1)}%</span>
          <span class="text-[10px] text-slate-400 block">Acum ${r.pct_acum.toFixed(1)}%</span>
        </td>
        <td class="px-3 py-2.5 text-right">${varHtml}</td>
        <td class="px-3 py-2.5 text-right tabular-nums">
          <span class="font-bold ${mgCls}">${r.margen_pct.toFixed(1)}%</span>
          <span class="text-[10px] text-slate-400 block">${fmtUSD0(r.margen_usd)}</span>
        </td>
        <td class="px-3 py-2.5 text-right tabular-nums whitespace-nowrap">
          <span class="${recCls}">Hace ${r.dias_recencia}d</span>
          <span class="text-[10px] text-slate-400 block">${fmtInt(r.pedidos)} ped</span>
        </td>
      </tr>
    `;
  }).join('');
}

function _ensureClienteDrawer() {
  if (document.getElementById('cli-drawer-panel')) return;
  const wrap = document.createElement('div');
  wrap.innerHTML = `
    <div id="cli-drawer-backdrop" onclick="cerrarDrawerCliente()" class="hidden fixed inset-0 z-[120] bg-slate-950/45 backdrop-blur-[1px]"></div>
    <aside id="cli-drawer-panel" class="hidden fixed top-0 right-0 z-[125] h-screen w-full max-w-[490px] bg-white shadow-2xl flex flex-col">
      <div class="bg-slate-900 text-white px-5 py-4 flex items-start justify-between gap-3 shrink-0">
        <div class="min-w-0">
          <p class="text-[10px] font-bold uppercase tracking-[0.12em] text-sky-300">Radiografia 360 del Cliente</p>
          <h3 id="cli-drw-nombre" class="text-base font-bold text-white truncate mt-0.5">-</h3>
          <p id="cli-drw-sub" class="text-[11px] text-slate-300 mt-0.5 truncate">-</p>
        </div>
        <button type="button" onclick="cerrarDrawerCliente()" class="text-slate-400 hover:text-white text-lg leading-none px-1">&times;</button>
      </div>
      <div id="cli-drw-body" class="flex-1 overflow-y-auto p-5 space-y-4 bg-slate-50"></div>
      <div class="px-5 py-3 bg-white border-t border-slate-200 flex items-center justify-end gap-2 shrink-0">
        <button type="button" onclick="cerrarDrawerCliente()" class="px-3.5 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 text-xs font-semibold">Cerrar</button>
      </div>
    </aside>
  `;
  document.body.appendChild(wrap);
}

function cerrarDrawerCliente() {
  const bd = document.getElementById('cli-drawer-backdrop');
  const pn = document.getElementById('cli-drawer-panel');
  if (bd) bd.classList.add('hidden');
  if (pn) pn.classList.add('hidden');
}

async function abrirDrawerCliente(nombreCliente) {
  if (!nombreCliente) return;
  _ensureClienteDrawer();
  const bd = document.getElementById('cli-drawer-backdrop');
  const pn = document.getElementById('cli-drawer-panel');
  const hNom = document.getElementById('cli-drw-nombre');
  const hSub = document.getElementById('cli-drw-sub');
  const body = document.getElementById('cli-drw-body');

  if (hNom) hNom.textContent = nombreCliente;
  if (hSub) hSub.textContent = 'Consultando historial 12 meses en Spring ERP...';
  if (body) body.innerHTML = '<div class="animate-pulse space-y-3"><div class="h-16 bg-slate-200 rounded-xl"></div><div class="h-44 bg-slate-200 rounded-xl"></div><div class="h-32 bg-slate-200 rounded-xl"></div></div>';

  bd.classList.remove('hidden');
  pn.classList.remove('hidden');

  const per = (document.getElementById('f-periodo') || {}).value || '';
  const reglasOn = (typeof usarReglasNegocio !== 'undefined') ? (usarReglasNegocio ? '1' : '0') : '1';
  const qs = new URLSearchParams({ cliente: nombreCliente, periodo: per, meses_hist: '12', aplicar_reglas: reglasOn });

  try {
    await _cliVerificarPermisoMargen();
    const res = await fetch('/api/cliente_radiografia?' + qs.toString());
    const d = await res.json();
    if (!d.ok) {
      body.innerHTML = `<div class="p-4 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800">${escHtml(d.error || 'Sin datos.')}</div>`;
      return;
    }

    const r = d.resumen || {};
    if (hSub) hSub.textContent = `RUC: ${r.ruc || '-'} | ${r.asesor || '-'} (${r.zona || '-'}) | Ult. compra: ${r.ultima_compra || '-'}`;

    const skusHtml = (d.top_skus || []).length
      ? d.top_skus.map(s => `
          <div class="flex items-center justify-between py-1.5 border-b border-slate-100 last:border-0 text-xs">
            <div class="min-w-0 pr-2">
              <p class="font-mono font-bold text-slate-800">${escHtml(s.sku)}</p>
              <p class="text-[10.5px] text-slate-500 truncate">${escHtml(s.descripcion)}</p>
            </div>
            <div class="text-right shrink-0 tabular-nums">
              <p class="font-bold text-slate-900">${fmtUSD0(s.venta_usd)}</p>
              <p class="text-[10px] font-semibold ${s.margen_pct >= 40 ? 'text-emerald-700' : 'text-rose-700'}">${s.margen_pct.toFixed(1)}% mg &middot; ${s.veces} ped</p>
            </div>
          </div>`).join('')
      : '<p class="text-xs text-slate-400">Sin detalle de SKUs disponible.</p>';

    const pendHtml = (d.pendientes || []).length
      ? d.pendientes.map(p => `
          <div class="flex items-center justify-between py-1.5 border-b border-slate-100 last:border-0 text-xs tabular-nums">
            <span class="font-mono font-bold text-slate-800">${escHtml(p.nro_pedido)} <span class="text-slate-400 font-normal">(${escHtml(p.fecha)})</span></span>
            <span class="font-bold text-amber-700">${fmtUSD0(p.monto_usd)}</span>
          </div>`).join('')
      : '<p class="text-xs text-emerald-700 font-medium">Sin pedidos pendientes por facturar.</p>';

    body.innerHTML = `
      <div class="grid grid-cols-3 gap-2.5">
        <div class="bg-white rounded-xl border border-slate-200 p-3">
          <p class="text-[10px] font-bold uppercase text-slate-400">Venta Periodo</p>
          <p class="text-base font-extrabold text-emerald-700 mt-0.5 tabular-nums">${fmtUSD0(r.venta_periodo_usd)}</p>
          <p class="text-[10px] text-slate-500">${fmtInt(r.pedidos_periodo)} pedidos</p>
        </div>
        <div class="bg-white rounded-xl border border-slate-200 p-3">
          <p class="text-[10px] font-bold uppercase text-slate-400">Margen Real</p>
          <p class="text-base font-extrabold text-slate-900 mt-0.5 tabular-nums">${(r.margen_periodo_pct || 0).toFixed(1)}%</p>
          <p class="text-[10px] text-slate-500">${fmtUSD0(r.margen_periodo_usd)}</p>
        </div>
        <div class="bg-white rounded-xl border border-slate-200 p-3">
          <p class="text-[10px] font-bold uppercase text-slate-400">Acum. 12M</p>
          <p class="text-base font-extrabold text-brand-teal mt-0.5 tabular-nums">${fmtUSD0(r.venta_12m_usd)}</p>
          <p class="text-[10px] text-slate-500">${fmtInt(r.nc_items_periodo)} items NC</p>
        </div>
      </div>

            <div class="bg-slate-50 rounded-xl border border-slate-200 p-3 text-[11px] text-slate-700 space-y-1">
        <p class="text-[10px] font-extrabold uppercase tracking-wider text-slate-500">Datos de Contacto (Spring)</p>
        <div class="flex flex-wrap gap-x-4 gap-y-1">
          <span><strong>Tel:</strong> ${escHtml((d.contacto && d.contacto.telefono) || '-')}</span>
          ${(d.contacto && d.contacto.celular) ? `<span><strong>Cel:</strong> ${escHtml(d.contacto.celular)}</span>` : ''}
          ${(d.contacto && d.contacto.correo) ? `<span><strong>Correo:</strong> ${escHtml(d.contacto.correo)}</span>` : ''}
        </div>
        <p class="text-[10.5px] text-slate-600"><strong>Dir:</strong> ${escHtml((d.contacto && d.contacto.direccion) || 'Sin direccion registrada')}</p>
      </div>

      <div class="bg-white rounded-xl border border-slate-200 p-3.5">
        <p class="text-[10.5px] font-extrabold uppercase tracking-wider text-slate-700 mb-2">Historico Mensual (12 Meses) vs Margen %</p>
        <div class="h-44"><canvas id="chart-cli-drawer-hist"></canvas></div>
      </div>

      <div class="bg-white rounded-xl border border-slate-200 p-3.5">
        <div class="flex items-center justify-between mb-2">
          <p class="text-[10.5px] font-extrabold uppercase tracking-wider text-slate-700">Top SKUs Comprados</p>
          <span class="text-[10px] text-slate-400">${escHtml(r.skus_fuente || '')}</span>
        </div>
        ${skusHtml}
      </div>

      <div class="bg-white rounded-xl border border-slate-200 p-3.5">
        <p class="text-[10.5px] font-extrabold uppercase tracking-wider text-slate-700 mb-2">Pedidos Pendientes por Facturar (${fmtInt(r.pendientes_periodo)})</p>
        ${pendHtml}
      </div>

      <div class="bg-white rounded-xl border border-slate-200 p-3.5">
        <div class="flex flex-wrap items-center justify-between gap-2 mb-2.5">
          <div>
            <p class="text-[10.5px] font-extrabold uppercase tracking-wider text-slate-700">Historial de Facturas y Repuestos (${(d.facturas_hist || []).length})</p>
            <p class="text-[10px] text-slate-400">Clic en cualquier factura para ver el detalle de repuestos</p>
          </div>
          <div class="flex items-center gap-1.5"><input id="cli-fac-search" type="text" placeholder="Buscar factura, SKU o repuesto..." class="text-[11px] px-2.5 py-1 rounded-lg border border-slate-300 focus:outline-none focus:border-sky-600 w-48"><button id="cli-fac-export" type="button" class="text-[10.5px] font-semibold px-2.5 py-1 rounded-lg bg-[#074F69] text-white hover:bg-slate-800 transition">Exportar CSV</button></div>
        </div>
        <div id="cli-fac-list" class="space-y-1.5 max-h-80 overflow-y-auto pr-1">
          ${(d.facturas_hist || []).length ? (d.facturas_hist || []).map(f => {
            const searchTxt = [f.doc, f.fecha, f.vendedor, ...(f.items || []).map(it => (it.codigo || '') + ' ' + (it.descripcion || ''))].join(' ').toLowerCase();
            const mgBadge = f.margen_pct >= 30 ? 'text-emerald-700 bg-emerald-50 border-emerald-200' : (f.margen_pct >= 15 ? 'text-amber-700 bg-amber-50 border-amber-200' : 'text-rose-700 bg-rose-50 border-rose-200');
            const rowsIt = (f.items || []).map(it => `
              <tr class="border-t border-slate-100 hover:bg-slate-50">
                <td class="py-1.5 px-2 font-mono text-[10px] text-slate-700 whitespace-nowrap">${escHtml(it.codigo || '-')}</td>
                <td class="py-1.5 px-2 text-[10.5px] text-slate-700">${escHtml(it.descripcion || '-')}</td>
                <td class="py-1.5 px-2 text-right text-[10.5px] text-slate-600 tabular-nums">${it.cantidad}</td>
                <td class="py-1.5 px-2 text-right text-[10.5px] text-slate-600 tabular-nums">$${Number(it.p_unit || 0).toLocaleString('en-US', {minimumFractionDigits:2, maximumFractionDigits:2})}</td>
                <td class="py-1.5 px-2 text-right text-[10.5px] font-semibold text-slate-800 tabular-nums">$${Number(it.venta_usd || 0).toLocaleString('en-US', {minimumFractionDigits:2, maximumFractionDigits:2})}</td>
                ${_cliPuedeVerMargen ? `<td class="py-1.5 px-2 text-right text-[10px] font-bold tabular-nums ${it.margen_pct < 10 ? 'text-rose-600' : 'text-slate-600'}">${Number(it.margen_pct || 0).toFixed(1)}%</td>` : ''}
              </tr>`).join('');
            return `
              <details class="cli-fac-item group rounded-lg border border-slate-200 bg-slate-50/60 overflow-hidden" data-search="${escHtml(searchTxt)}">
                <summary class="cursor-pointer list-none px-2.5 py-2 flex items-center justify-between gap-2 hover:bg-slate-100/80">
                  <div class="min-w-0">
                    <div class="flex items-center gap-2">
                      <span class="font-mono text-[11px] font-bold text-slate-800">${escHtml(f.doc)}</span>
                      <span class="text-[10px] text-slate-500">${escHtml(f.fecha)}</span>
                      <span class="text-[10px] px-1.5 py-0.5 rounded bg-slate-200/70 text-slate-600">${f.items_count} items</span>
                    </div>
                    <p class="text-[10px] text-slate-500 truncate">${escHtml(f.vendedor || '')}</p>
                  </div>
                  <div class="text-right shrink-0 flex items-center gap-2">
                    <span class="text-[11.5px] font-bold text-slate-900 tabular-nums">$${Number(f.venta_usd || 0).toLocaleString('en-US', {minimumFractionDigits:2, maximumFractionDigits:2})}</span>
                    ${_cliPuedeVerMargen ? `<span class="text-[10px] font-bold px-1.5 py-0.5 rounded border ${mgBadge} tabular-nums">${Number(f.margen_pct || 0).toFixed(1)}%</span>` : ''}
                  </div>
                </summary>
                <div class="bg-white border-t border-slate-200 overflow-x-auto">
                  <table class="w-full text-left border-collapse">
                    <thead>
                      <tr class="bg-slate-50 text-[9.5px] uppercase text-slate-500">
                        <th class="py-1 px-2">SKU</th>
                        <th class="py-1 px-2">Repuesto</th>
                        <th class="py-1 px-2 text-right">Cant.</th>
                        <th class="py-1 px-2 text-right">P. Unit</th>
                        <th class="py-1 px-2 text-right">Total</th>
                        ${_cliPuedeVerMargen ? '<th class="py-1 px-2 text-right">% Mg</th>' : ''}
                      </tr>
                    </thead>
                    <tbody>${rowsIt}</tbody>
                  </table>
                </div>
              </details>`;
          }).join('') : '<p class="text-[11px] text-slate-400 py-2">Sin facturas registradas en el detalle historico.</p>'}
        </div>
      </div>
    `;

    const btnExpFac = document.getElementById('cli-fac-export');
    if (btnExpFac) {
      btnExpFac.addEventListener('click', () => {
        const facs = d.facturas_hist || [];
        if (!facs.length) return;
        const rows = [_cliPuedeVerMargen ? ['Fecha', 'Documento', 'Asesor', 'SKU', 'Repuesto', 'Cantidad', 'P_Unit_USD', 'Total_USD', 'Margen_Pct'] : ['Fecha', 'Documento', 'Asesor', 'SKU', 'Repuesto', 'Cantidad', 'P_Unit_USD', 'Total_USD']];
        facs.forEach(f => {
          (f.items || []).forEach(it => {
            const baseRow = [
              f.fecha || '',
              f.doc || '',
              f.vendedor || '',
              it.codigo || '',
              String(it.descripcion || '').replace(/"/g, '""'),
              it.cantidad ?? 1,
              it.p_unit ?? 0,
              it.venta_usd ?? 0
            ];
            if (_cliPuedeVerMargen) baseRow.push(it.margen_pct ?? 0);
            rows.push(baseRow);
          });
        });
        const csv = '\uFEFF' + rows.map(r => r.map(v => '"' + String(v) + '"').join(',')).join('\r\n');
        const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = 'historial_' + String(r.cliente || 'cliente').replace(/[^a-zA-Z0-9]/g, '_').slice(0, 30) + '.csv';
        a.click();
        URL.revokeObjectURL(url);
      });
    }

    const inpFac = document.getElementById('cli-fac-search');
    if (inpFac) {
      inpFac.addEventListener('input', () => {
        const q = (inpFac.value || '').trim().toLowerCase();
        document.querySelectorAll('#cli-fac-list .cli-fac-item').forEach(el => {
          const txt = el.getAttribute('data-search') || '';
          const match = !q || txt.includes(q);
          el.style.display = match ? '' : 'none';
          if (q && match) el.open = true;
          if (!q) el.open = false;
        });
      });
    }

    const ctxD = document.getElementById('chart-cli-drawer-hist');
    if (ctxD && typeof Chart !== 'undefined') {
      if (_chartCliDrawer) { _chartCliDrawer.destroy(); _chartCliDrawer = null; }
      const hm = d.historico_mensual || [];
      _chartCliDrawer = new Chart(ctxD, {
        type: 'bar',
        data: {
          labels: hm.map(x => x.periodo.slice(2)),
          datasets: [
            { label: 'Venta USD', data: hm.map(x => x.venta_usd), backgroundColor: '#074F69', borderRadius: 4, yAxisID: 'y' },
            ...(_cliPuedeVerMargen ? [{ label: 'Margen %', type: 'line', data: hm.map(x => x.margen_pct), borderColor: '#059669', borderWidth: 2, pointRadius: 2.5, tension: 0.2, yAxisID: 'y1' }] : [])
          ]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { display: false } },
          scales: {
            x: { grid: { display: false }, ticks: { font: { size: 9.5 } } },
            y: { beginAtZero: true, grid: { color: '#F1F5F9' }, ticks: { font: { size: 9.5 }, callback: v => _cliFmtK(v) } },
            y1: { beginAtZero: true, max: 80, position: 'right', grid: { drawOnChartArea: false }, ticks: { font: { size: 9.5 }, color: '#059669', callback: v => v + '%' } }
          }
        }
      });
    }
  } catch {
    body.innerHTML = '<div class="p-4 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800">Error de conexion al consultar el cliente.</div>';
  }
}


let _cliInactivosData = [];
let _cliInactivosDias = 30;

function togglePanelInactivos() {
  const body = document.getElementById('cli-inac-body');
  const btn = document.getElementById('cli-inac-toggle');
  if (!body) return;
  const abrir = body.classList.contains('hidden');
  body.classList.toggle('hidden');
  if (btn) btn.textContent = abrir ? 'Ocultar' : 'Ver lista';
  if (abrir && !_cliInactivosData.length) {
    cargarClientesInactivos(_cliInactivosDias);
  }
}

async function cargarClientesInactivos(dias) {
  _cliInactivosDias = dias || 30;
  const body = document.getElementById('cli-inac-body');
  const btn = document.getElementById('cli-inac-toggle');
  const tbody = document.getElementById('cli-inac-tbody');
  const sub = document.getElementById('cli-inac-sub');
  if (body && body.classList.contains('hidden')) {
    body.classList.remove('hidden');
    if (btn) btn.textContent = 'Ocultar';
  }
  document.querySelectorAll('.cli-inac-btn').forEach(b => {
    const active = Number(b.getAttribute('data-dias')) === _cliInactivosDias;
    b.className = 'cli-inac-btn px-2.5 py-1 rounded-md text-[11px] font-bold transition ' +
      (active ? 'bg-[#074F69] text-white' : 'bg-slate-200 text-slate-700 hover:bg-[#074F69] hover:text-white');
  });
  if (tbody) tbody.innerHTML = '<tr><td colspan="8" class="py-4 text-center text-slate-400">Cargando cartera sin atencion...</td></tr>';
  try {
    const diasMax = _cliInactivosDias === 30 ? 60 : (_cliInactivosDias === 60 ? 90 : 0);
    const qsInac = new URLSearchParams({
      dias: String(_cliInactivosDias),
      dias_max: String(diasMax),
      limit: '500',
      ubi: (document.getElementById('f-ubi')?.value || '').trim(),
      zona: (document.getElementById('f-zona')?.value || '').trim(),
      asesor: (document.getElementById('f-asesor')?.value || '').trim(),
    });
    const res = await fetch('/api/clientes_inactivos?' + qsInac.toString());
    const data = await res.json();
    _cliInactivosData = data.items || [];
    if (sub) {
      const rangoTxt = _cliInactivosDias === 30 ? 'entre 30 y 59 dias' : (_cliInactivosDias === 60 ? 'entre 60 y 89 dias' : '90 o mas dias');
      sub.textContent = `${data.total_clientes || 0} clientes sin compra (${rangoTxt}) - Acumulado 2026: $${Number(data.monto_2026_usd || 0).toLocaleString('en-US', {maximumFractionDigits:0})}`;
    }
    if (!tbody) return;
    if (!_cliInactivosData.length) {
      tbody.innerHTML = '<tr><td colspan="8" class="py-4 text-center text-slate-400">No se encontraron clientes en este rango.</td></tr>';
      return;
    }
    tbody.innerHTML = _cliInactivosData.map(x => {
      const badge = x.dias_sin_compra >= 90 ? 'bg-rose-100 text-rose-700' : (x.dias_sin_compra >= 60 ? 'bg-amber-100 text-amber-800' : 'bg-slate-100 text-slate-700');
      const contacto = [x.telefono, x.celular, x.correo].filter(Boolean).join(' / ') || '-';
      return `
        <tr class="hover:bg-slate-50 cursor-pointer" onclick="abrirRadiografiaCliente('${String(x.cliente || '').replace(/'/g, "\'")}')">
          <td class="py-1.5 px-2 font-mono text-[10.5px] text-slate-600">${escHtml(x.ruc)}</td>
          <td class="py-1.5 px-2 font-semibold text-slate-800">${escHtml(x.cliente)}</td>
          <td class="py-1.5 px-2 text-slate-600">${escHtml(x.asesor)}</td>
          <td class="py-1.5 px-2 text-slate-600 whitespace-nowrap">${escHtml(x.ultima_compra)}</td>
          <td class="py-1.5 px-2 text-right"><span class="px-1.5 py-0.5 rounded font-bold text-[10px] ${badge}">${x.dias_sin_compra}d</span></td>
          <td class="py-1.5 px-2 text-right font-bold text-slate-800 tabular-nums">$${Number(x.venta_2026_usd || 0).toLocaleString('en-US', {maximumFractionDigits:0})}</td>
          <td class="py-1.5 px-2 text-slate-600">${escHtml(contacto)}</td>
          <td class="py-1.5 px-2 text-slate-500 max-w-xs truncate" title="${escHtml(x.direccion)}">${escHtml(x.direccion || '-')}</td>
        </tr>`;
    }).join('');
  } catch (e) {
    if (tbody) tbody.innerHTML = '<tr><td colspan="8" class="py-4 text-center text-rose-600">Error al consultar clientes sin atencion.</td></tr>';
  }
}

async function exportarClientesInactivosCSV() {
  if (!_cliInactivosData.length) {
    await cargarClientesInactivos(_cliInactivosDias);
    if (!_cliInactivosData.length) return;
  }
  const rangoTxt = _cliInactivosDias === 30 ? '30 a 59 dias' : (_cliInactivosDias === 60 ? '60 a 89 dias' : '90+ dias');
  const fUbi = (document.getElementById('f-ubi')?.value || '').trim();
  const fZona = (document.getElementById('f-zona')?.value || '').trim();
  const fAse = (document.getElementById('f-asesor')?.value || '').trim();
  const filtrosPartes = [`Inactividad: ${rangoTxt}`];
  if (fUbi) filtrosPartes.push(`Ubi: ${fUbi}`);
  if (fZona) filtrosPartes.push(`Zona: ${fZona}`);
  if (fAse) filtrosPartes.push(`Asesor: ${fAse}`);

  let tot26 = 0;
  const filas = _cliInactivosData.map(x => {
    const v26 = Number(x.venta_2026_usd || 0);
    tot26 += v26;
    return [
      String(x.ruc || ''),
      String(x.cliente || ''),
      String(x.asesor || ''),
      String(x.ultima_compra || ''),
      Number(x.dias_sin_compra || 0),
      Number(x.facturas_2026 || 0),
      Number(v26.toFixed(2)),
      String(x.telefono || ''),
      String(x.celular || ''),
      String(x.correo || ''),
      String(x.direccion || ''),
    ];
  });
  filas.push([
    '', `TOTAL CARTERA DORMIDA (${_cliInactivosData.length.toLocaleString('en-US')} clientes)`,
    '', '', '', '', Number(tot26.toFixed(2)), '', '', '', '',
  ]);

  if (typeof window.enviarPayloadExcelModulo === 'function') {
    await window.enviarPayloadExcelModulo({
      titulo: `Cartera sin Atencion — Clientes Dormidos (${rangoTxt})`,
      subtitulo: filtrosPartes.join('   •   '),
      nombre_archivo: `Cartera_Sin_Atencion_${_cliInactivosDias}d`,
      hojas: [
        {
          nombre: 'Clientes_Sin_Atencion',
          kpis_texto: `RESUMEN EJECUTIVO   |   Clientes Dormidos (${rangoTxt}): ${_cliInactivosData.length.toLocaleString('en-US')}   |   Facturacion Acumulada 2026: ${fmtUSD0(tot26)}`,
          columnas: [
            'RUC / Doc', 'Cliente', 'Ultimo Asesor', 'Ultima Compra',
            'Dias Sin Compra', 'Facturas 2026', 'Facturado 2026 USD',
            'Telefono', 'Celular', 'Correo', 'Direccion',
          ],
          filas,
        },
      ],
    });
  }
}
