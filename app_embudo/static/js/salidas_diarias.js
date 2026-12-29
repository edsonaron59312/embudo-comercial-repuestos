(function () {
  const ROLES_SALIDAS = ['ADMIN_MAESTRO', 'GERENCIA_REPUESTOS', 'JEFE_ABASTECIMIENTO', 'JEFE_COMERCIAL', 'JEFE_ZONA'];
  let _panelCreado = false;
  let _lastData = null;
  let _canalSel = '';
  let _almacenSel = '';
  let _lineaSel = '';
  let _tipoMov = 'todos';
  let _soloRepuestos = true;
  let _busqueda = '';
  let _fechaDesde = '';
  let _fechaHasta = '';
  let _vistaModo = 'detalle'; // 'detalle' | 'sku' | 'sede'
  let _paginaActual = 1;
  let _porPagina = 50;
  let _sortCol = '';
  let _sortDir = 'desc';
  let _debounceTimer = null;
  let _abortCtrl = null;
  let _segExpandido = false;

  function _esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function _isoHoy(offsetDays) {
    const d = new Date();
    if (offsetDays) d.setDate(d.getDate() + offsetDays);
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const dd = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${dd}`;
  }

  function _inicioMes() {
    const d = new Date();
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    return `${y}-${m}-01`;
  }

  function _fmtCant(v) {
    const n = Number(v || 0);
    return Number.isInteger(n)
      ? n.toLocaleString('en-US')
      : n.toLocaleString('en-US', { minimumFractionDigits: 1, maximumFractionDigits: 2 });
  }

  function _fmtUsd(v) {
    const n = Number(v || 0);
    const sign = n < 0 ? '-' : '';
    return `${sign}$${Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function _fmtUsdInt(v) {
    const n = Number(v || 0);
    const sign = n < 0 ? '-' : '';
    return `${sign}$${Math.abs(n).toLocaleString('en-US', { maximumFractionDigits: 0 })}`;
  }

  function _getUser(userObj) {
    if (userObj) return userObj;
    try { return JSON.parse(localStorage.getItem('tc_auth_user') || 'null'); }
    catch (_) { return null; }
  }

  function _puedeVer(userObj) {
    const u = _getUser(userObj);
    if (u && u.permisos && Array.isArray(u.permisos.vistas)) {
      return u.permisos.vistas.includes('salidas_diarias');
    }
    const rol = String((u && u.rol) || '').trim().toUpperCase();
    return ROLES_SALIDAS.includes(rol);
  }

  function _puedeExportar() {
    const u = _getUser();
    if (!u) return false;
    if (String(u.rol || '').toUpperCase() === 'ADMIN_MAESTRO') return true;
    return Boolean(u.permisos && u.permisos.exportar);
  }

  const CANAL_STYLE = {
    MOSTRADOR: { bg: '#e0f2fe', fg: '#0369a1', bd: '#bae6fd', bar: '#0284c7' },
    MOSTRADOR_OTROS: { bg: '#e2e8f0', fg: '#334155', bd: '#cbd5e1', bar: '#64748b' },
    TALLER_FACT: { bg: '#cffafe', fg: '#0e7490', bd: '#a5f3fc', bar: '#0891b2' },
    TALLER: { bg: '#e0e7ff', fg: '#3730a3', bd: '#c7d2fe', bar: '#4f46e5' },
    PDI: { bg: '#f3e8ff', fg: '#6b21a8', bd: '#e9d5ff', bar: '#9333ea' },
    SINIESTROS: { bg: '#ffe4e6', fg: '#be123c', bd: '#fecdd3', bar: '#e11d48' },
    GARANTIA: { bg: '#fef3c7', fg: '#92400e', bd: '#fde68a', bar: '#d97706' },
    PROYECTOS: { bg: '#ccfbf1', fg: '#115e59', bd: '#99f6e4', bar: '#0d9488' },
    'OTROS OT': { bg: '#f1f5f9', fg: '#334155', bd: '#cbd5e1', bar: '#64748b' },
  };

  function _badgeCanal(canal, lbl) {
    const c = String(canal || '').toUpperCase();
    const st = CANAL_STYLE[c] || CANAL_STYLE['OTROS OT'];
    return `<span style="background:${st.bg};color:${st.fg};border:1px solid ${st.bd};" class="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[10.5px] font-bold whitespace-nowrap"><span style="width:6px;height:6px;border-radius:999px;background:${st.bar};display:inline-block;"></span>${_esc(lbl || c)}</span>`;
  }

  function _authHeaders() {
    const h = {};
    try {
      const tok = localStorage.getItem('tc_auth_token');
      if (tok) h['Authorization'] = `Bearer ${tok}`;
    } catch (_) {}
    return h;
  }

  function _crearPanel() {
    if (_panelCreado && document.getElementById('panel-salidas-diarias')) return;
    const host = document.querySelector('main') || document.getElementById('main-content');
    if (!host) return;

    if (!_fechaDesde) _fechaDesde = _isoHoy(-6);
    if (!_fechaHasta) _fechaHasta = _isoHoy(0);

    const p = document.createElement('div');
    p.id = 'panel-salidas-diarias';
    p.className = 'hidden space-y-4';
    p.innerHTML = `
      <div class="bg-white rounded-2xl border border-slate-200/80 shadow-sm p-4 sm:p-5">
        <div class="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3 pb-3 border-b border-slate-100">
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <span class="px-2 py-0.5 rounded-md bg-teal-50 text-teal-800 border border-teal-200 text-[10px] font-extrabold uppercase tracking-wider">Spring ERP en vivo · WH_TransaccionDetalle</span>
              <span id="sd-latency" class="text-[11px] text-slate-400 font-medium"></span>
            </div>
            <h2 class="text-base sm:text-lg font-extrabold text-slate-900 mt-1">Ventas y Salidas Diarias de Repuestos</h2>
            <p class="text-[11.5px] text-slate-500 mt-0.5">
              <strong>Mostrador</strong> = Venta real facturada sin IGV (cuadra con <em>Facturado Neto Zona</em>) con número de factura exacto (FA/BV/NC).
              <strong>Taller, PDI, Siniestros, Garantía y Proyectos</strong> = Salidas netas de almacén (MEE − MEI) a costo USD sin IGV.
            </p>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <button id="sd-btn-refresh" type="button" class="px-3 py-2 rounded-xl bg-slate-900 text-white text-xs font-bold hover:bg-slate-800 transition inline-flex items-center gap-1.5">
              <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/></svg>
              Actualizar en Vivo
            </button>
            <button id="sd-btn-excel" type="button" class="px-3 py-2 rounded-xl bg-emerald-600 text-white text-xs font-bold hover:bg-emerald-700 transition inline-flex items-center gap-1.5 shadow-sm">
              <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M12 10v6m0 0l-3-3m3 3l3-3m2 8H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg>
              Descargar Excel (.xlsx)
            </button>
          </div>
        </div>

        <!-- KPIs Pasteles -->
        <div id="sd-kpis" class="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-2 mt-3"></div>

        <!-- TABLA 1: RESUMEN GLOBAL Y SEGMENTACIÓN POR CANAL (CONTRAIDA POR DEFECTO) -->
        <div id="sd-seg-card" class="mt-3 rounded-xl border border-slate-200/90 shadow-sm overflow-hidden bg-white">
          <div id="sd-seg-hdr" class="px-4 py-2 flex flex-wrap items-center justify-between gap-2 cursor-pointer select-none" style="background:linear-gradient(90deg,#f8fafc 0%,#f0fdfa 100%);">
            <div class="flex flex-wrap items-center gap-2">
              <span style="width:8px;height:8px;border-radius:999px;background:#0f766e;display:inline-block;"></span>
              <h3 class="text-xs font-extrabold text-slate-900 tracking-tight">Resumen Global por Canal</h3>
              <span id="sd-seg-mini" class="text-[11px] font-semibold text-slate-600"></span>
            </div>
            <div class="flex items-center gap-2">
              <div id="sd-seg-badge" class="text-[11px] font-semibold text-slate-600"></div>
              <button type="button" id="sd-seg-toggle" style="background:#0f172a;color:#ffffff;" class="px-2.5 py-1 rounded-lg text-[10.5px] font-bold hover:opacity-90 transition whitespace-nowrap">Ver desglose ▾</button>
            </div>
          </div>
          <div id="sd-seg-body" class="hidden overflow-x-auto border-t border-slate-200/80">
            <table class="w-full text-[11.5px]">
              <thead id="sd-seg-thead" style="background:#0f172a;color:#e2e8f0;" class="uppercase text-[10px] tracking-wider"></thead>
              <tbody id="sd-seg-tbody" class="divide-y divide-slate-100"></tbody>
              <tfoot id="sd-seg-tfoot"></tfoot>
            </table>
          </div>
        </div>

        <!-- Controles y Filtros -->
        <div class="mt-4 space-y-2.5">
          <div class="flex flex-wrap items-center gap-1.5">
            <span class="text-[10.5px] font-bold uppercase text-slate-400 mr-1">Rango:</span>
            <button type="button" data-sd-rango="hoy" class="sd-rango-btn px-2.5 py-1 rounded-lg border text-[11px] font-bold border-slate-200 bg-white text-slate-700 hover:bg-slate-50">Hoy</button>
            <button type="button" data-sd-rango="ayer" class="sd-rango-btn px-2.5 py-1 rounded-lg border text-[11px] font-bold border-slate-200 bg-white text-slate-700 hover:bg-slate-50">Ayer</button>
            <button type="button" data-sd-rango="7d" class="sd-rango-btn px-2.5 py-1 rounded-lg border text-[11px] font-bold border-slate-900 bg-slate-900 text-white">Últimos 7d</button>
            <button type="button" data-sd-rango="mes" class="sd-rango-btn px-2.5 py-1 rounded-lg border text-[11px] font-bold border-slate-200 bg-white text-slate-700 hover:bg-slate-50">Este Mes</button>
            <button type="button" data-sd-rango="30d" class="sd-rango-btn px-2.5 py-1 rounded-lg border text-[11px] font-bold border-slate-200 bg-white text-slate-700 hover:bg-slate-50">30 días</button>
            <div class="flex items-center gap-1 ml-1">
              <input id="sd-f-desde" type="date" value="${_fechaDesde}" class="border border-slate-200 rounded-lg px-2 py-1 text-[11px] bg-white font-medium text-slate-700">
              <span class="text-xs text-slate-400">a</span>
              <input id="sd-f-hasta" type="date" value="${_fechaHasta}" class="border border-slate-200 rounded-lg px-2 py-1 text-[11px] bg-white font-medium text-slate-700">
            </div>
            <div class="ml-auto flex items-center gap-1 bg-slate-100 p-0.5 rounded-lg">
              <button type="button" data-sd-modo="detalle" class="sd-modo-btn px-2.5 py-1 rounded-md text-[11px] font-bold bg-white text-slate-900 shadow-sm">Detalle Diario</button>
              <button type="button" data-sd-modo="sku" class="sd-modo-btn px-2.5 py-1 rounded-md text-[11px] font-bold text-slate-600 hover:text-slate-900">Resumen por SKU</button>
              <button type="button" data-sd-modo="sede" class="sd-modo-btn px-2.5 py-1 rounded-md text-[11px] font-bold text-slate-600 hover:text-slate-900">Por Sede / Almacén</button>
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-2">
            <div id="sd-canal-pills" class="flex flex-wrap items-center gap-1"></div>
          </div>

          <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-2 items-center">
            <input id="sd-buscar" type="text" placeholder="Buscar código SKU, nombre, nro parte, OT, pedido, cliente..." class="lg:col-span-4 border border-slate-200 rounded-xl px-3 py-1.5 text-xs bg-white focus:outline-none focus:ring-2 focus:ring-teal-500/30">
            <select id="sd-sel-alm" class="lg:col-span-3 border border-slate-200 rounded-xl px-2.5 py-1.5 text-xs bg-white">
              <option value="">Sede / Almacén: Todos</option>
            </select>
            <select id="sd-sel-linea" class="lg:col-span-2 border border-slate-200 rounded-xl px-2.5 py-1.5 text-xs bg-white">
              <option value="">Línea: Todas</option>
            </select>
            <select id="sd-sel-mov" class="lg:col-span-1 border border-slate-200 rounded-xl px-2 py-1.5 text-xs bg-white">
              <option value="todos">Todos</option>
              <option value="salidas">Salidas</option>
              <option value="devoluciones">Devol.</option>
            </select>
            <label class="lg:col-span-1 inline-flex items-center gap-1.5 text-[11px] font-semibold text-slate-700 cursor-pointer whitespace-nowrap">
              <input id="sd-chk-rep" type="checkbox" checked class="rounded border-slate-300 text-teal-600">
              Solo Rep.
            </label>
            <button id="sd-btn-limpiar" type="button" class="lg:col-span-1 px-2.5 py-1.5 rounded-xl border border-slate-200 bg-white text-[11px] font-bold text-slate-600 hover:bg-slate-50">Limpiar</button>
          </div>
        </div>

        <!-- TABLA 2: DETALLE / SKU / SEDE -->
        <div class="mt-3.5 rounded-2xl border border-slate-200/90 shadow-sm overflow-hidden bg-white">
          <div id="sd-table-info" class="px-4 py-2.5 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-600" style="background:#f8fafc;"></div>
          <div class="overflow-x-auto" style="max-height:62vh;">
            <table class="w-full text-[11.5px]">
              <thead id="sd-thead" style="background:#0f172a;color:#e2e8f0;" class="uppercase text-[10px] tracking-wider sticky top-0 z-10"></thead>
              <tbody id="sd-tbody" class="divide-y divide-slate-100"></tbody>
            </table>
          </div>
          <div id="sd-paginacion" class="px-4 py-2.5 bg-slate-50 border-t border-slate-200 flex flex-wrap items-center justify-between gap-2 text-[11px]"></div>
        </div>
      </div>
    `;
    host.appendChild(p);
    _panelCreado = true;
    _bindEvents();
  }

  function _bindEvents() {
    document.getElementById('sd-btn-refresh')?.addEventListener('click', () => cargarSalidasDiarias(true));
    document.getElementById('sd-btn-excel')?.addEventListener('click', exportarSalidasDiariasExcel);

    const _toggleSeg = (ev) => {
      if (ev && ev.target && ev.target.closest && ev.target.closest('#sd-seg-clear')) return;
      _segExpandido = !_segExpandido;
      const body = document.getElementById('sd-seg-body');
      const btn = document.getElementById('sd-seg-toggle');
      if (body) body.classList.toggle('hidden', !_segExpandido);
      if (btn) btn.textContent = _segExpandido ? 'Ocultar ▴' : 'Ver desglose ▾';
    };
    document.getElementById('sd-seg-hdr')?.addEventListener('click', _toggleSeg);

    document.querySelectorAll('.sd-rango-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        const rk = btn.getAttribute('data-sd-rango');
        if (rk === 'hoy') { _fechaDesde = _isoHoy(0); _fechaHasta = _isoHoy(0); }
        else if (rk === 'ayer') { _fechaDesde = _isoHoy(-1); _fechaHasta = _isoHoy(-1); }
        else if (rk === '7d') { _fechaDesde = _isoHoy(-6); _fechaHasta = _isoHoy(0); }
        else if (rk === 'mes') { _fechaDesde = _inicioMes(); _fechaHasta = _isoHoy(0); }
        else if (rk === '30d') { _fechaDesde = _isoHoy(-29); _fechaHasta = _isoHoy(0); }
        const fd = document.getElementById('sd-f-desde');
        const fh = document.getElementById('sd-f-hasta');
        if (fd) fd.value = _fechaDesde;
        if (fh) fh.value = _fechaHasta;
        document.querySelectorAll('.sd-rango-btn').forEach(b => {
          const act = b === btn;
          b.className = act
            ? 'sd-rango-btn px-2.5 py-1 rounded-lg border text-[11px] font-bold border-slate-900 bg-slate-900 text-white'
            : 'sd-rango-btn px-2.5 py-1 rounded-lg border text-[11px] font-bold border-slate-200 bg-white text-slate-700 hover:bg-slate-50';
        });
        _paginaActual = 1;
        cargarSalidasDiarias(false);
      });
    });

    document.querySelectorAll('.sd-modo-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        _vistaModo = btn.getAttribute('data-sd-modo') || 'detalle';
        _sortCol = '';
        _paginaActual = 1;
        document.querySelectorAll('.sd-modo-btn').forEach(b => {
          const act = b === btn;
          b.className = act
            ? 'sd-modo-btn px-2.5 py-1 rounded-md text-[11px] font-bold bg-white text-slate-900 shadow-sm'
            : 'sd-modo-btn px-2.5 py-1 rounded-md text-[11px] font-bold text-slate-600 hover:text-slate-900';
        });
        _renderTabla();
      });
    });

    ['sd-f-desde', 'sd-f-hasta'].forEach(id => {
      document.getElementById(id)?.addEventListener('change', () => {
        _fechaDesde = document.getElementById('sd-f-desde')?.value || _isoHoy(-6);
        _fechaHasta = document.getElementById('sd-f-hasta')?.value || _isoHoy(0);
        _paginaActual = 1;
        cargarSalidasDiarias(false);
      });
    });

    document.getElementById('sd-sel-alm')?.addEventListener('change', (e) => {
      _almacenSel = e.target.value || '';
      _paginaActual = 1;
      cargarSalidasDiarias(false);
    });
    document.getElementById('sd-sel-linea')?.addEventListener('change', (e) => {
      _lineaSel = e.target.value || '';
      _paginaActual = 1;
      cargarSalidasDiarias(false);
    });
    document.getElementById('sd-sel-mov')?.addEventListener('change', (e) => {
      _tipoMov = e.target.value || 'todos';
      _paginaActual = 1;
      cargarSalidasDiarias(false);
    });
    document.getElementById('sd-chk-rep')?.addEventListener('change', (e) => {
      _soloRepuestos = Boolean(e.target.checked);
      _paginaActual = 1;
      cargarSalidasDiarias(false);
    });
    document.getElementById('sd-buscar')?.addEventListener('input', (e) => {
      _busqueda = e.target.value || '';
      clearTimeout(_debounceTimer);
      // Si el rango actual no esta truncado, filtrar al instante en cliente (0ms)
      if (_lastData && !_lastData.truncado && _vistaModo === 'detalle') {
        _paginaActual = 1;
        _renderTabla();
        return;
      }
      _debounceTimer = setTimeout(() => {
        _paginaActual = 1;
        cargarSalidasDiarias(false);
      }, 220);
    });
    document.getElementById('sd-btn-limpiar')?.addEventListener('click', () => {
      _canalSel = '';
      _almacenSel = '';
      _lineaSel = '';
      _tipoMov = 'todos';
      _busqueda = '';
      _soloRepuestos = true;
      _fechaDesde = _isoHoy(-6);
      _fechaHasta = _isoHoy(0);
      document.getElementById('sd-f-desde').value = _fechaDesde;
      document.getElementById('sd-f-hasta').value = _fechaHasta;
      document.getElementById('sd-buscar').value = '';
      document.getElementById('sd-sel-alm').value = '';
      document.getElementById('sd-sel-linea').value = '';
      document.getElementById('sd-sel-mov').value = 'todos';
      document.getElementById('sd-chk-rep').checked = true;
      _paginaActual = 1;
      cargarSalidasDiarias(false);
    });
  }

  function _buildParams() {
    const sp = new URLSearchParams();
    if (_fechaDesde) sp.set('fecha_desde', _fechaDesde);
    if (_fechaHasta) sp.set('fecha_hasta', _fechaHasta);
    if (_canalSel) sp.set('canal', _canalSel);
    if (_almacenSel) sp.set('almacen', _almacenSel);
    if (_lineaSel) sp.set('linea', _lineaSel);
    if (_tipoMov && _tipoMov !== 'todos') sp.set('tipo_mov', _tipoMov);
    if (_busqueda.trim()) sp.set('q', _busqueda.trim());
    sp.set('solo_repuestos', _soloRepuestos ? '1' : '0');
    return sp;
  }

  async function cargarSalidasDiarias(forzar) {
    if (!_panelCreado) _crearPanel();
    const tbody = document.getElementById('sd-tbody');
    if (tbody) {
      tbody.innerHTML = '<tr><td colspan="12" class="py-10 text-center text-slate-400 font-medium">Consultando salidas de almacén en vivo (Spring ERP)...</td></tr>';
    }

    if (_abortCtrl) {
      try { _abortCtrl.abort(); } catch (_) {}
    }
    _abortCtrl = new AbortController();

    const sp = _buildParams();
    if (forzar) sp.set('forzar', '1');

    try {
      const resp = await fetch(`/api/salidas-diarias/listado?${sp.toString()}`, {
        headers: _authHeaders(),
        signal: _abortCtrl.signal,
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({ detail: `HTTP ${resp.status}` }));
        throw new Error(err.detail || `HTTP ${resp.status}`);
      }
      const data = await resp.json();
      _lastData = data;
      const lat = document.getElementById('sd-latency');
      if (lat) lat.textContent = `${data.latency_ms} ms · ${(data.total_disponible || 0).toLocaleString('en-US')} registros`;

      const btnXl = document.getElementById('sd-btn-excel');
      if (btnXl) btnXl.classList.toggle('hidden', !_puedeExportar());

      _renderFiltros(data);
      _renderKpis(data);
      _renderTablaSegmentacion(data);
      _renderTabla();
    } catch (err) {
      if (err && err.name === 'AbortError') return;
      if (tbody) {
        tbody.innerHTML = `<tr><td colspan="12" class="py-8 text-center text-rose-600 font-semibold">Error: ${_esc(err.message || err)}</td></tr>`;
      }
    }
  }

  function _renderFiltros(data) {
    const f = data.filtros || {};
    const selAlm = document.getElementById('sd-sel-alm');
    if (selAlm) {
      const opts = (f.almacenes || []).map(a => `<option value="${_esc(a.codigo)}" ${a.codigo === _almacenSel ? 'selected' : ''}>${_esc(a.codigo)} — ${_esc(a.descripcion)}</option>`).join('');
      selAlm.innerHTML = `<option value="">Sede / Almacén: Todos (${(f.almacenes || []).length})</option>${opts}`;
    }
    const selLin = document.getElementById('sd-sel-linea');
    if (selLin) {
      const opts = (f.lineas || []).map(l => `<option value="${_esc(l)}" ${l === _lineaSel ? 'selected' : ''}>${_esc(l)}</option>`).join('');
      selLin.innerHTML = `<option value="">Línea: Todas (${(f.lineas || []).length})</option>${opts}`;
    }
    const pillsEl = document.getElementById('sd-canal-pills');
    if (pillsEl) {
      const segRows = (data.kpis && data.kpis.resumen_global_canales) || data.por_canal || [];
      const totGlobal = (data.kpis && data.kpis.total_global_canales) || { lineas: data.kpis?.total_lineas || 0 };
      const byC = {};
      segRows.forEach(c => { byC[c.canal] = c; });
      const stTodos = !_canalSel
        ? 'background:#0f172a;color:#ffffff;border:1px solid #0f172a;'
        : 'background:#ffffff;color:#334155;border:1px solid #cbd5e1;';
      let html = `<button type="button" data-sd-canal="" style="${stTodos}" class="sd-canal-pill px-3 py-1 rounded-full text-[11px] font-bold transition shadow-sm">Todos (${(totGlobal.lineas || 0).toLocaleString('en-US')})</button>`;
      (f.canales || []).forEach(c => {
        const info = byC[c.codigo];
        if (!info && _canalSel !== c.codigo) return;
        const act = _canalSel === c.codigo;
        const cs = CANAL_STYLE[c.codigo] || CANAL_STYLE['OTROS OT'];
        const stBtn = act
          ? `background:${cs.bar};color:#ffffff;border:1px solid ${cs.bar};box-shadow:0 2px 6px rgba(15,23,42,.18);`
          : `background:${cs.bg};color:${cs.fg};border:1px solid ${cs.bd};`;
        const cntTxt = info ? `${_fmtCant(info.und)} und.` : '0';
        html += `<button type="button" data-sd-canal="${_esc(c.codigo)}" style="${stBtn}" class="sd-canal-pill px-3 py-1 rounded-full text-[11px] font-bold transition">${_esc(c.label)} <span style="opacity:.85;font-weight:600;">· ${cntTxt}</span></button>`;
      });
      pillsEl.innerHTML = html;
      pillsEl.querySelectorAll('.sd-canal-pill').forEach(btn => {
        btn.addEventListener('click', () => {
          _canalSel = btn.getAttribute('data-sd-canal') || '';
          _paginaActual = 1;
          cargarSalidasDiarias(false);
        });
      });
    }
  }

  function _renderKpis(data) {
    const el = document.getElementById('sd-kpis');
    if (!el) return;
    const k = data.kpis || {};
    const vc = Boolean(data.ver_costos);
    const byC = {};
    (data.por_canal || []).forEach(c => { byC[c.canal] = c; });

    const card = (titulo, valor, sub, bg, border, txt) => `
      <div class="rounded-xl border ${border} ${bg} p-3 flex flex-col justify-between">
        <div class="text-[10px] font-extrabold uppercase tracking-wider ${txt} opacity-80">${titulo}</div>
        <div class="text-lg sm:text-xl font-black text-slate-900 mt-1 tabular-nums leading-tight">${valor}</div>
        <div class="text-[10.5px] ${txt} font-semibold mt-1 truncate">${sub}</div>
      </div>
    `;

    const cMos = byC['MOSTRADOR'] || { und: 0, usd: 0, docs: 0 };
    const cTal = byC['TALLER'] || { und: 0, usd: 0, docs: 0 };
    const cPdi = byC['PDI'] || { und: 0, usd: 0, docs: 0 };
    const cSin = byC['SINIESTROS'] || { und: 0, usd: 0, docs: 0 };

    el.innerHTML = [
      card(
        vc ? 'Costo Total Salidas' : 'Docs Salida / Devol.',
        vc ? _fmtUsdInt(k.costo_neto_usd || 0) : (k.total_docs || 0).toLocaleString('en-US'),
        vc ? `100% a costo USD · ${(k.skus_unicos || 0).toLocaleString('en-US')} SKUs` : `${(k.skus_unicos || 0).toLocaleString('en-US')} SKUs únicos`,
        'bg-emerald-50/70', 'border-emerald-200/80', 'text-emerald-800'
      ),
      card(
        'Unidades Netas',
        _fmtCant(k.und_netas || 0),
        `Sal.: ${_fmtCant(k.und_salidas || 0)} · Dev.: -${_fmtCant(k.und_devoluciones || 0)}`,
        'bg-teal-50/70', 'border-teal-200/80', 'text-teal-800'
      ),
      card(
        'Mostrador (Venta)',
        vc ? _fmtUsdInt(k.mostrador_asesores_rep_usd != null ? k.mostrador_asesores_rep_usd : (cMos.usd || 0)) : `${_fmtCant(cMos.und)} und`,
        vc ? `Fact. sin IGV · ${cMos.docs} docs` : `${_fmtCant(cMos.und)} und · ${cMos.docs} docs`,
        'bg-sky-50/70', 'border-sky-200/80', 'text-sky-800'
      ),
      card(
        'Taller OT (Costo)',
        vc ? _fmtUsdInt(cTal.usd || 0) : `${_fmtCant(cTal.und)} und`,
        `${_fmtCant(cTal.und)} und · ${cTal.docs} docs`,
        'bg-indigo-50/70', 'border-indigo-200/80', 'text-indigo-800'
      ),
      card(
        'PDI (Costo)',
        vc ? _fmtUsdInt(cPdi.usd || 0) : `${_fmtCant(cPdi.und)} und`,
        `${_fmtCant(cPdi.und)} und · ${cPdi.docs} docs`,
        'bg-purple-50/70', 'border-purple-200/80', 'text-purple-800'
      ),
      card(
        'Siniestros (Costo)',
        vc ? _fmtUsdInt(cSin.usd || 0) : `${_fmtCant(cSin.und)} und`,
        `${_fmtCant(cSin.und)} und · ${cSin.docs} docs`,
        'bg-rose-50/70', 'border-rose-200/80', 'text-rose-800'
      ),
    ].join('');
  }

  function _renderTablaSegmentacion(data) {
    const thead = document.getElementById('sd-seg-thead');
    const tbody = document.getElementById('sd-seg-tbody');
    const tfoot = document.getElementById('sd-seg-tfoot');
    const badge = document.getElementById('sd-seg-badge');
    const mini = document.getElementById('sd-seg-mini');
    if (!thead || !tbody || !tfoot) return;

    const vc = Boolean(data.ver_costos);
    const rows = (data.kpis && data.kpis.resumen_global_canales) || [];
    const tot = (data.kpis && data.kpis.total_global_canales) || {};

    if (mini) {
      const mRow = rows.find(x => x.canal === 'MOSTRADOR');
      const mTxt = (vc && mRow) ? ` · Mostrador: <strong class="text-sky-800">${_fmtUsdInt(mRow.val_usd)}</strong>` : '';
      const cTxt = vc ? ` · Costo Total: <strong class="text-teal-800">${_fmtUsdInt(tot.costo_usd || 0)}</strong>` : '';
      mini.innerHTML = `· <strong>${_fmtCant(tot.und || 0)}</strong> und (${rows.length} canales)${mTxt}${cTxt}`;
    }

    if (badge) {
      badge.innerHTML = _canalSel
        ? `Filtro activo: ${_badgeCanal(_canalSel, CANAL_STYLE[_canalSel] ? _canalSel : _canalSel)} <button type="button" id="sd-seg-clear" style="margin-left:6px;color:#0f766e;text-decoration:underline;font-weight:700;">Ver todos</button>`
        : `<span>${rows.length} canales · ${(tot.docs || 0).toLocaleString('en-US')} docs · ${(tot.skus || 0).toLocaleString('en-US')} SKUs</span>`;
      document.getElementById('sd-seg-clear')?.addEventListener('click', () => {
        _canalSel = '';
        _paginaActual = 1;
        cargarSalidasDiarias(false);
      });
    }

    thead.innerHTML = `
      <tr>
        <th class="px-3.5 py-2.5 text-left font-bold">Canal / Segmento</th>
        <th class="px-3 py-2.5 text-left font-bold">Base</th>
        <th class="px-3 py-2.5 text-right font-bold">Docs</th>
        <th class="px-3 py-2.5 text-right font-bold">Ítems</th>
        <th class="px-3 py-2.5 text-right font-bold">SKUs</th>
        <th class="px-3 py-2.5 text-right font-bold">Und. Netas</th>
        <th class="px-3 py-2.5 text-left font-bold" style="min-width:130px;">% Unidades</th>
        ${vc ? '<th class="px-3 py-2.5 text-right font-bold">Valorizado USD</th>' : ''}
        ${vc ? '<th class="px-3 py-2.5 text-right font-bold">Costo USD</th>' : ''}
        ${vc ? '<th class="px-3 py-2.5 text-left font-bold" style="min-width:130px;">% Costo</th>' : ''}
      </tr>
    `;

    if (!rows.length) {
      tbody.innerHTML = `<tr><td colspan="${vc ? 10 : 7}" class="py-6 text-center text-slate-400">Sin movimientos en el rango seleccionado.</td></tr>`;
      tfoot.innerHTML = '';
      return;
    }

    tbody.innerHTML = rows.map((r, idx) => {
      const cs = CANAL_STYLE[r.canal] || CANAL_STYLE['OTROS OT'];
      const isAct = _canalSel === r.canal;
      const rowStyle = isAct
        ? `background:${cs.bg};box-shadow:inset 4px 0 0 ${cs.bar};`
        : (idx % 2 === 1 ? 'background:#f8fafc;' : 'background:#ffffff;');
      const pctU = Math.max(0, Math.min(100, Number(r.pct_und || 0)));
      const pctC = Math.max(0, Math.min(100, Number(r.pct_costo || 0)));
      const devSub = r.und_dev > 0 ? `<div class="text-[9.5px] text-rose-600 font-semibold">dev: -${_fmtCant(r.und_dev)}</div>` : '';
      return `
        <tr data-seg-canal="${_esc(r.canal)}" style="${rowStyle}cursor:pointer;" class="transition hover:brightness-95">
          <td class="px-3.5 py-2 whitespace-nowrap">${_badgeCanal(r.canal, r.label)}</td>
          <td class="px-3 py-2 text-[10.5px] text-slate-500 whitespace-nowrap">${_esc(r.base_tipo)}</td>
          <td class="px-3 py-2 text-right tabular-nums font-semibold text-slate-700">${(r.docs || 0).toLocaleString('en-US')}</td>
          <td class="px-3 py-2 text-right tabular-nums text-slate-600">${(r.lineas || 0).toLocaleString('en-US')}</td>
          <td class="px-3 py-2 text-right tabular-nums text-slate-600">${(r.skus || 0).toLocaleString('en-US')}</td>
          <td class="px-3 py-2 text-right tabular-nums font-extrabold text-slate-900">${_fmtCant(r.und)}${devSub}</td>
          <td class="px-3 py-2">
            <div class="flex items-center gap-2">
              <div style="flex:1;height:7px;background:#e2e8f0;border-radius:999px;overflow:hidden;">
                <div style="width:${pctU}%;height:100%;background:${cs.bar};border-radius:999px;"></div>
              </div>
              <span class="text-[10.5px] font-bold text-slate-700 tabular-nums w-10 text-right">${pctU.toFixed(1)}%</span>
            </div>
          </td>
          ${vc ? `<td class="px-3 py-2 text-right tabular-nums font-extrabold text-slate-900 whitespace-nowrap">${_fmtUsd(r.val_usd)}</td>` : ''}
          ${vc ? `<td class="px-3 py-2 text-right tabular-nums font-bold text-teal-800 whitespace-nowrap">${_fmtUsd(r.costo_usd)}</td>` : ''}
          ${vc ? `
            <td class="px-3 py-2">
              <div class="flex items-center gap-2">
                <div style="flex:1;height:7px;background:#e2e8f0;border-radius:999px;overflow:hidden;">
                  <div style="width:${pctC}%;height:100%;background:${cs.bar};border-radius:999px;"></div>
                </div>
                <span class="text-[10.5px] font-bold text-slate-700 tabular-nums w-10 text-right">${pctC.toFixed(1)}%</span>
              </div>
            </td>
          ` : ''}
        </tr>
      `;
    }).join('');

    tfoot.innerHTML = `
      <tr style="background:#e0f2fe;border-top:2px solid #0f766e;color:#0b192c;" class="font-black text-[12px]">
        <td class="px-3.5 py-2.5 whitespace-nowrap">TOTAL GLOBAL (TODOS LOS CANALES)</td>
        <td class="px-3 py-2.5 text-[10.5px] font-semibold text-slate-600">Consolidado</td>
        <td class="px-3 py-2.5 text-right tabular-nums">${(tot.docs || 0).toLocaleString('en-US')}</td>
        <td class="px-3 py-2.5 text-right tabular-nums">${(tot.lineas || 0).toLocaleString('en-US')}</td>
        <td class="px-3 py-2.5 text-right tabular-nums">${(tot.skus || 0).toLocaleString('en-US')}</td>
        <td class="px-3 py-2.5 text-right tabular-nums">${_fmtCant(tot.und || 0)}</td>
        <td class="px-3 py-2.5 text-right tabular-nums text-[11px]">100.0%</td>
        ${vc ? `<td class="px-3 py-2.5 text-right tabular-nums whitespace-nowrap">${_fmtUsd(tot.val_usd || 0)}</td>` : ''}
        ${vc ? `<td class="px-3 py-2.5 text-right tabular-nums text-teal-900 whitespace-nowrap">${_fmtUsd(tot.costo_usd || 0)}</td>` : ''}
        ${vc ? `<td class="px-3 py-2.5 text-right tabular-nums text-[11px]">100.0%</td>` : ''}
      </tr>
    `;

    tbody.querySelectorAll('tr[data-seg-canal]').forEach(tr => {
      tr.addEventListener('click', () => {
        const ck = tr.getAttribute('data-seg-canal') || '';
        _canalSel = (_canalSel === ck) ? '' : ck;
        _paginaActual = 1;
        cargarSalidasDiarias(false);
      });
    });
  }

  function _cuadreText(data) {
    if (!data || !data.kpis) return '';
    const mRep = data.kpis.mostrador_asesores_rep_usd;
    const mTot = data.kpis.mostrador_total_usd;
    const est = data.kpis.lineas_valor_estimado || 0;
    const parts = [];
    if (mRep != null && mTot != null) {
      parts.push(`Cuadre Mostrador → Asesores Rep.: <strong>${_fmtUsd(mRep)}</strong> · Total FA+BV-NC: <strong>${_fmtUsd(mTot)}</strong>`);
    }
    if (est > 0) parts.push(`${est.toLocaleString('en-US')} ítems OT con costo maestro`);
    return parts.join(' · ');
  }

  function _sortRows(rows) {
    if (!_sortCol) return rows;
    const dir = _sortDir === 'asc' ? 1 : -1;
    return rows.slice().sort((a, b) => {
      const va = a[_sortCol];
      const vb = b[_sortCol];
      if (typeof va === 'number' || typeof vb === 'number') {
        return ((Number(va) || 0) - (Number(vb) || 0)) * dir;
      }
      return String(va || '').localeCompare(String(vb || '')) * dir;
    });
  }

  function _renderTabla() {
    if (!_lastData) return;
    const thead = document.getElementById('sd-thead');
    const tbody = document.getElementById('sd-tbody');
    const info = document.getElementById('sd-table-info');
    const pag = document.getElementById('sd-paginacion');
    if (!thead || !tbody) return;
    const vc = Boolean(_lastData.ver_costos);

    let rows = [];
    let cols = [];

    if (_vistaModo === 'sku') {
      rows = _sortRows(_lastData.por_sku || []);
      cols = [
        { k: 'sku', lbl: 'Código SKU', cls: 'text-left' },
        { k: 'descripcion', lbl: 'Nombre del Repuesto', cls: 'text-left' },
        { k: 'linea', lbl: 'Línea', cls: 'text-left' },
        { k: 'canales', lbl: 'Canales', cls: 'text-left' },
        { k: 'sedes', lbl: 'Sedes / Almacenes', cls: 'text-left' },
        { k: 'docs', lbl: 'Docs', cls: 'text-right' },
        { k: 'und_sal', lbl: 'Salidas', cls: 'text-right' },
        { k: 'und_dev', lbl: 'Devol.', cls: 'text-right' },
        { k: 'und_net', lbl: 'Neto Und', cls: 'text-right' },
      ];
      if (vc) cols.push({ k: 'usd_net', lbl: 'Valorizado USD', cls: 'text-right' });
    } else if (_vistaModo === 'sede') {
      rows = _sortRows(_lastData.por_sede || []);
      cols = [
        { k: 'almacen_cod', lbl: 'Código', cls: 'text-left' },
        { k: 'almacen', lbl: 'Sede / Almacén Salida', cls: 'text-left' },
        { k: 'zona', lbl: 'Zona', cls: 'text-center' },
        { k: 'docs', lbl: 'Docs', cls: 'text-right' },
        { k: 'mostrador', lbl: 'Mostrador', cls: 'text-right' },
        { k: 'taller', lbl: 'Taller', cls: 'text-right' },
        { k: 'pdi', lbl: 'PDI', cls: 'text-right' },
        { k: 'siniestros', lbl: 'Siniestros', cls: 'text-right' },
        { k: 'und', lbl: 'Total Und Netas', cls: 'text-right' },
      ];
      if (vc) cols.push({ k: 'usd', lbl: 'Valorizado USD', cls: 'text-right' });
    } else {
      let baseIt = _lastData.items || [];
      if (!_lastData.truncado && _busqueda.trim()) {
        const qL = _busqueda.trim().toLowerCase();
        baseIt = baseIt.filter(r => `${r.codigo_repuesto || ''} ${r.descripcion_repuesto || ''} ${r.linea || ''} ${r.nro_factura || ''} ${r.doc_label || ''} ${r.doc_ref || ''} ${r.almacen_cod || ''} ${r.cliente || ''} ${r.cc_desc || ''} ${r.solicitante || ''}`.toLowerCase().includes(qL));
      }
      rows = _sortRows(baseIt);
      cols = [
        { k: 'fecha', lbl: 'Fecha', cls: 'text-left' },
        { k: 'canal_lbl', lbl: 'Canal', cls: 'text-center' },
        { k: 'codigo_repuesto', lbl: 'Código SKU', cls: 'text-left' },
        { k: 'descripcion_repuesto', lbl: 'Nombre del Repuesto', cls: 'text-left' },
        { k: 'linea', lbl: 'Línea', cls: 'text-left' },
        { k: 'cantidad', lbl: 'Cant.', cls: 'text-right' },
      ];
      if (vc) {
        cols.push({ k: 'pu_usd', lbl: 'Costo U.', cls: 'text-right' });
        cols.push({ k: 'valorizado_usd', lbl: 'Valorizado USD', cls: 'text-right' });
      }
      cols.push(
        { k: 'almacen_cod', lbl: 'Sede / Almacén', cls: 'text-left' },
        { k: 'nro_factura', lbl: 'Nro Factura / Doc', cls: 'text-left' },
        { k: 'cc_desc', lbl: 'Cliente / Área', cls: 'text-left' }
      );
    }

    thead.innerHTML = `<tr>${cols.map(c => {
      const arrow = _sortCol === c.k ? (_sortDir === 'asc' ? ' ▲' : ' ▼') : '';
      return `<th data-sd-sort="${c.k}" class="px-3 py-2.5 font-bold cursor-pointer select-none whitespace-nowrap hover:bg-slate-800 transition ${c.cls}">${_esc(c.lbl)}${arrow}</th>`;
    }).join('')}</tr>`;

    thead.querySelectorAll('th[data-sd-sort]').forEach(th => {
      th.addEventListener('click', () => {
        const k = th.getAttribute('data-sd-sort');
        if (_sortCol === k) _sortDir = _sortDir === 'asc' ? 'desc' : 'asc';
        else { _sortCol = k; _sortDir = 'desc'; }
        _renderTabla();
      });
    });

    const total = rows.length;
    const totalPages = Math.max(1, Math.ceil(total / _porPagina));
    if (_paginaActual > totalPages) _paginaActual = totalPages;
    const start = (_paginaActual - 1) * _porPagina;
    const pageRows = rows.slice(start, start + _porPagina);

    if (info) {
      const truncTxt = (_vistaModo === 'detalle' && _lastData.truncado)
        ? ` <span class="text-amber-700 font-bold">(mostrando primeros 2,500 de ${_lastData.total_disponible.toLocaleString('en-US')} — descarga Excel para ver todo)</span>`
        : '';
      const cNote = _cuadreText(_lastData);
      info.innerHTML = `<span>Mostrando <strong>${pageRows.length ? (start + 1) : 0}–${start + pageRows.length}</strong> de <strong>${total.toLocaleString('en-US')}</strong> registros.${truncTxt}</span>${cNote ? `<span class="text-[10.5px] text-slate-500">${cNote}</span>` : ''}`;
    }

    if (!pageRows.length) {
      tbody.innerHTML = `<tr><td colspan="${cols.length}" class="py-10 text-center text-slate-400">Sin movimientos para los filtros seleccionados.</td></tr>`;
    } else if (_vistaModo === 'sku') {
      tbody.innerHTML = pageRows.map(r => `
        <tr class="hover:bg-teal-50/40">
          <td class="px-2.5 py-2 font-mono font-bold text-slate-800 whitespace-nowrap">${_esc(r.sku)}</td>
          <td class="px-2.5 py-2 text-slate-800 max-w-[300px] truncate" title="${_esc(r.descripcion)}">${_esc(r.descripcion)}</td>
          <td class="px-2.5 py-2 text-slate-500 whitespace-nowrap">${_esc(r.linea)}</td>
          <td class="px-2.5 py-2 text-slate-600 text-[10.5px]">${_esc(r.canales)}</td>
          <td class="px-2.5 py-2 text-slate-600 text-[10.5px] font-mono">${_esc(r.sedes)}</td>
          <td class="px-2.5 py-2 text-right tabular-nums">${r.docs}</td>
          <td class="px-2.5 py-2 text-right tabular-nums text-emerald-700 font-semibold">${_fmtCant(r.und_sal)}</td>
          <td class="px-2.5 py-2 text-right tabular-nums text-rose-600">${r.und_dev > 0 ? '-' + _fmtCant(r.und_dev) : '-'}</td>
          <td class="px-2.5 py-2 text-right tabular-nums font-extrabold text-slate-900">${_fmtCant(r.und_net)}</td>
          ${vc ? `<td class="px-2.5 py-2 text-right tabular-nums font-extrabold text-teal-800">${_fmtUsd(r.usd_net)}</td>` : ''}
        </tr>
      `).join('');
    } else if (_vistaModo === 'sede') {
      tbody.innerHTML = pageRows.map(r => `
        <tr class="hover:bg-teal-50/40">
          <td class="px-2.5 py-2 font-mono font-bold text-slate-800 whitespace-nowrap">${_esc(r.almacen_cod)}</td>
          <td class="px-2.5 py-2 text-slate-800">${_esc(r.almacen)}</td>
          <td class="px-2.5 py-2 text-center"><span class="px-2 py-0.5 rounded bg-slate-100 text-slate-700 text-[10px] font-bold">${_esc(r.zona)}</span></td>
          <td class="px-2.5 py-2 text-right tabular-nums">${r.docs}</td>
          <td class="px-2.5 py-2 text-right tabular-nums text-sky-700">${r.mostrador ? _fmtCant(r.mostrador) : '-'}</td>
          <td class="px-2.5 py-2 text-right tabular-nums text-indigo-700">${r.taller ? _fmtCant(r.taller) : '-'}</td>
          <td class="px-2.5 py-2 text-right tabular-nums text-purple-700">${r.pdi ? _fmtCant(r.pdi) : '-'}</td>
          <td class="px-2.5 py-2 text-right tabular-nums text-rose-700">${r.siniestros ? _fmtCant(r.siniestros) : '-'}</td>
          <td class="px-2.5 py-2 text-right tabular-nums font-extrabold text-slate-900">${_fmtCant(r.und)}</td>
          ${vc ? `<td class="px-2.5 py-2 text-right tabular-nums font-extrabold text-teal-800">${_fmtUsd(r.usd)}</td>` : ''}
        </tr>
      `).join('');
    } else {
      tbody.innerHTML = pageRows.map((r, idx) => {
        const esDev = Boolean(r.es_devolucion);
        const rowStyle = esDev
          ? 'background:#fff1f2;box-shadow:inset 3px 0 0 #e11d48;'
          : (idx % 2 === 1 ? 'background:#f8fafc;' : 'background:#ffffff;');
        const areaCli = r.cliente || r.cc_desc || r.solicitante || '';
        const estBadge = r.valor_estimado ? ' <span style="background:#fef3c7;color:#92400e;border:1px solid #fde68a;" class="text-[9px] px-1.5 py-0.2 rounded font-bold" title="Valorizado con costo promedio maestro (sin cierre contable aún)">Est.</span>' : '';
        return `
          <tr style="${rowStyle}" class="hover:bg-teal-50/60 transition">
            <td class="px-3 py-2 whitespace-nowrap font-mono text-[11px] text-slate-700">${_esc(r.fecha)} <span class="text-slate-400 text-[10px]">${_esc(r.hora)}</span></td>
            <td class="px-3 py-2 text-center">${_badgeCanal(r.canal, r.canal_lbl)}${esDev ? '<div class="text-[9px] font-extrabold text-rose-600 mt-0.5">DEVOLUCIÓN</div>' : ''}</td>
            <td class="px-3 py-2 font-mono font-bold text-sky-900 whitespace-nowrap">${_esc(r.codigo_repuesto)}</td>
            <td class="px-3 py-2 text-slate-800 font-medium max-w-[280px] truncate" title="${_esc(r.descripcion_repuesto)}">${_esc(r.descripcion_repuesto)}</td>
            <td class="px-3 py-2 text-slate-500 whitespace-nowrap text-[10.5px]">${_esc(r.linea)}</td>
            <td class="px-3 py-2 text-right tabular-nums font-extrabold ${esDev ? 'text-rose-700' : 'text-slate-900'}">${_fmtCant(r.cantidad)}</td>
            ${vc ? `<td class="px-3 py-2 text-right tabular-nums text-slate-600">${_fmtUsd(r.pu_usd)}</td>` : ''}
            ${vc ? `<td class="px-3 py-2 text-right tabular-nums font-extrabold ${esDev ? 'text-rose-700' : 'text-teal-800'} whitespace-nowrap">${_fmtUsd(r.valorizado_usd)}${estBadge}</td>` : ''}
            <td class="px-3 py-2 whitespace-nowrap"><span class="font-mono font-bold text-slate-800">${_esc(r.almacen_cod)}</span><div class="text-[9.5px] text-slate-400 truncate max-w-[155px]">${_esc(r.almacen)}</div></td>
            <td class="px-3 py-2 whitespace-nowrap font-mono text-[10.5px] text-slate-800">
              ${r.nro_factura
                ? `<span style="background:#f0f9ff;color:#075985;border:1px solid #bae6fd;" class="px-2 py-0.5 rounded-md font-extrabold">${_esc(r.nro_factura)}</span>${r.es_asesor_repuestos ? '' : ' <span class="text-[8.5px] px-1 rounded bg-slate-200 text-slate-700 font-sans font-bold" title="No asignado a asesor de repuestos">Otro</span>'}`
                : `<span class="text-slate-700 font-semibold">${_esc(r.doc_label)}</span>`}
              ${r.doc_ref ? `<div class="text-[9.5px] text-slate-400 mt-0.5">${_esc(r.doc_ref)}</div>` : ''}
            </td>
            <td class="px-3 py-2 text-[10.5px] text-slate-600 max-w-[220px] truncate" title="${_esc(areaCli)}">${_esc(areaCli)}</td>
          </tr>
        `;
      }).join('');
    }

    if (pag) {
      pag.innerHTML = `
        <div class="flex items-center gap-2">
          <span>Filas:</span>
          <select id="sd-per-page" class="border border-slate-200 rounded px-1.5 py-0.5 bg-white">
            ${[25, 50, 100, 200].map(n => `<option value="${n}" ${n === _porPagina ? 'selected' : ''}>${n}</option>`).join('')}
          </select>
        </div>
        <div class="flex items-center gap-1.5">
          <button id="sd-prev" type="button" ${(_paginaActual <= 1) ? 'disabled' : ''} class="px-2.5 py-1 rounded border border-slate-200 bg-white font-bold disabled:opacity-40">Anterior</button>
          <span class="px-2 font-bold">Pág. ${_paginaActual} / ${totalPages}</span>
          <button id="sd-next" type="button" ${(_paginaActual >= totalPages) ? 'disabled' : ''} class="px-2.5 py-1 rounded border border-slate-200 bg-white font-bold disabled:opacity-40">Siguiente</button>
        </div>
      `;
      document.getElementById('sd-per-page')?.addEventListener('change', (e) => {
        _porPagina = Number(e.target.value) || 50;
        _paginaActual = 1;
        _renderTabla();
      });
      document.getElementById('sd-prev')?.addEventListener('click', () => { if (_paginaActual > 1) { _paginaActual--; _renderTabla(); } });
      document.getElementById('sd-next')?.addEventListener('click', () => { if (_paginaActual < totalPages) { _paginaActual++; _renderTabla(); } });
    }
  }

  async function exportarSalidasDiariasExcel() {
    if (!_puedeExportar()) {
      alert('No tienes permiso para exportar reportes.');
      return;
    }
    const sp = _buildParams();
    try {
      const resp = await fetch(`/api/salidas-diarias/exportar-xlsx?${sp.toString()}`, {
        headers: _authHeaders(),
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({ detail: `HTTP ${resp.status}` }));
        throw new Error(err.detail || `HTTP ${resp.status}`);
      }
      const disp = resp.headers.get('Content-Disposition') || '';
      const mFn = disp.match(/filename="?([^";]+)"?/i);
      const fname = mFn ? mFn[1] : `Salidas_Ventas_Repuestos_${_fechaDesde}.xlsx`;
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = fname;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      if (typeof window.mostrarToast === 'function') window.mostrarToast(`Excel descargado: ${fname}`, 'ok');
    } catch (err) {
      if (typeof window.mostrarToast === 'function') window.mostrarToast('Error exportando Excel: ' + (err.message || err), 'err');
      else alert('Error exportando Excel: ' + (err.message || err));
    }
  }

  function toggleSalidasDiarias(mostrar) {
    if (mostrar && !_puedeVer()) {
      if (typeof window.mostrarToast === 'function') {
        window.mostrarToast('Módulo no habilitado para tu cuenta.', 'err');
      }
      return;
    }
    _crearPanel();
    const panel = document.getElementById('panel-salidas-diarias');
    const navBtn = document.getElementById('nav-salidas-diarias');
    const clsAct = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition bg-brand-teal text-white shadow-sm';
    const clsInact = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800/70 hover:text-white';

    document.querySelectorAll('main > div, main > section, #main-content > div, .app-view').forEach(el => {
      if (el !== panel && el.id !== 'alert-box') el.classList.add('hidden');
    });

    if (mostrar) {
      if (typeof vistaActual !== 'undefined') vistaActual = 'salidas_diarias';
      const ttl = document.getElementById('page-title');
      if (ttl) ttl.textContent = 'Salidas y Ventas Diarias de Repuestos (En Vivo)';
      panel.classList.remove('hidden');
      document.querySelectorAll('aside nav .sb-item').forEach(b => {
        if (b !== navBtn && !b.classList.contains('hidden')) b.className = clsInact;
      });
      if (navBtn) navBtn.className = clsAct;
      cargarSalidasDiarias(!_lastData);
    } else {
      if (panel) panel.classList.add('hidden');
      if (navBtn) navBtn.className = clsInact;
    }
  }

  function inyectarMenuSalidasDiarias(userObj) {
    const permitido = _puedeVer(userObj);
    const existente = document.getElementById('nav-salidas-diarias');
    if (!permitido) {
      if (existente) { existente.classList.add('hidden'); existente.style.display = 'none'; }
      const p = document.getElementById('panel-salidas-diarias');
      if (p) p.classList.add('hidden');
      return;
    }
    if (existente) {
      existente.classList.remove('hidden');
      existente.style.display = '';
      return;
    }

    const refBtn = document.getElementById('nav-transito-almacenes')
      || document.getElementById('nav-ordenes-compra')
      || document.getElementById('nav-consulta-stock')
      || document.getElementById('nav-comprobantes');
    if (!refBtn || !refBtn.parentElement) return;

    const btn = document.createElement('button');
    btn.id = 'nav-salidas-diarias';
    btn.type = 'button';
    btn.title = 'Salidas y Ventas Diarias (Mostrador, Taller, PDI, Siniestros)';
    btn.className = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800/70 hover:text-white';
    btn.innerHTML = '<svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M9 17v-2m3 2v-4m3 4v-6m2 10H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"/></svg><span class="sb-label truncate">Salidas Diarias</span>';

    document.querySelectorAll('aside button, aside a, nav button, nav a').forEach(b => {
      if (b !== btn) {
        b.addEventListener('click', () => {
          const p = document.getElementById('panel-salidas-diarias');
          if (p && !p.classList.contains('hidden')) {
            p.classList.add('hidden');
            btn.className = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800/70 hover:text-white';
          }
        });
      }
    });

    btn.addEventListener('click', () => toggleSalidasDiarias(true));
    refBtn.parentElement.insertBefore(btn, refBtn);
  }

  window.__actualizarPermisoSalidasDiarias = function (userObj) {
    inyectarMenuSalidasDiarias(userObj);
  };
  window.abrirModuloSalidasDiarias = function () { toggleSalidasDiarias(true); };
  window.exportarSalidasDiariasExcel = exportarSalidasDiariasExcel;

  // Interceptar click en boton global Excel en captura para no depender del cache de export_utils.js
  document.addEventListener('click', (ev) => {
    const btn = ev.target && ev.target.closest ? ev.target.closest('#btn-global-excel') : null;
    if (!btn) return;
    const p = document.getElementById('panel-salidas-diarias');
    if (p && !p.classList.contains('hidden')) {
      ev.preventDefault();
      ev.stopImmediatePropagation();
      exportarSalidasDiariasExcel();
    }
  }, true);

  document.addEventListener('DOMContentLoaded', () => {
    inyectarMenuSalidasDiarias();
    setTimeout(() => inyectarMenuSalidasDiarias(), 220);
  });
})();
