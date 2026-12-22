(function () {
  let _rmAbortMain = null;
  let _rmAbortPrev = null;
  function _abortarPeticionesRadar() {
    if (_rmAbortMain) { try { _rmAbortMain.abort(); } catch (_) {} _rmAbortMain = null; }
    if (_rmAbortPrev) { try { _rmAbortPrev.abort(); } catch (_) {} _rmAbortPrev = null; }
  }
  let _rmItemsCache = [];
  let _rmItemsFiltrados = [];
  let _rmUmbralActual = 15;
  let _rmPage = 1;
  let _rmPageSize = 50;

  function fmtUSD(v) {
    const n = Number(v || 0);
    const sign = n < 0 ? '-' : '';
    return `${sign}$${Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }

  function actualizarVisibilidadFechas() {
    const modo = document.getElementById('rm-modo-fecha').value;
    document.getElementById('rm-wrap-dia').classList.toggle('hidden', modo !== 'dia');
    document.getElementById('rm-wrap-rango').classList.toggle('hidden', modo !== 'rango');
    document.getElementById('rm-wrap-mes').classList.toggle('hidden', modo !== 'mes');
  }

  function aplicarBusquedaYPaginar(resetPage) {
    if (resetPage) _rmPage = 1;
    const q = (document.getElementById('rm-buscador').value || '').trim().toLowerCase();
    _rmItemsFiltrados = q
      ? _rmItemsCache.filter(it =>
          `${it.comprobante} ${it.vendedor} ${it.cliente} ${it.codigo} ${it.descripcion}`.toLowerCase().includes(q)
        )
      : _rmItemsCache;
    renderTablaPaginada();
  }

  function renderTablaPaginada() {
    const modoFecha = document.getElementById('rm-modo-fecha').value;
    const tbody = document.getElementById('rm-tbody');
    const tfoot = document.getElementById('rm-tfoot');
    const pagInfo = document.getElementById('rm-pag-info');
    const btnPrev = document.getElementById('rm-pag-prev');
    const btnNext = document.getElementById('rm-pag-next');

    const total = _rmItemsFiltrados.length;
    if (!total) {
      tbody.innerHTML = '<tr><td colspan="13" class="px-4 py-6 text-center text-slate-500">Sin operaciones para los filtros seleccionados.</td></tr>';
      tfoot.innerHTML = '';
      pagInfo.textContent = '0 resultados';
      btnPrev.disabled = true;
      btnNext.disabled = true;
      return;
    }

    const totalPages = Math.max(1, Math.ceil(total / _rmPageSize));
    if (_rmPage > totalPages) _rmPage = totalPages;
    const start = (_rmPage - 1) * _rmPageSize;
    const end = Math.min(total, start + _rmPageSize);
    const slice = _rmItemsFiltrados.slice(start, end);

    const _esc = typeof escHtml === 'function'
      ? escHtml
      : (s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;'));

    tbody.innerHTML = slice.map(it => {
      const badge = it.margen_pct < 0
        ? 'bg-rose-100 text-rose-800'
        : (it.margen_pct < 15 ? 'bg-orange-100 text-orange-800' : (it.margen_pct < _rmUmbralActual ? 'bg-amber-100 text-amber-800' : 'bg-emerald-100 text-emerald-800'));
      const fechaCol = modoFecha === 'dia' ? (it.hora || '-') : `${String(it.fecha || '').slice(5)} ${it.hora || ''}`.trim();
      const compSafe = String(it.comprobante ?? '').replace(/[^A-Za-z0-9_-]/g, '');
      return `
        <tr class="hover:bg-slate-50">
          <td class="px-3 py-2 text-slate-500 whitespace-nowrap">${_esc(fechaCol)}</td>
          <td class="px-3 py-2 font-mono text-slate-700 whitespace-nowrap">${_esc(it.tipo)} #${_esc(it.comprobante)} <button type="button" onclick="event.stopPropagation(); descargarFacturaPDF('${_esc(compSafe)}', 0)" title="Ver PDF" class="ml-1.5 px-1.5 py-0.5 text-[10px] font-sans font-semibold rounded bg-rose-50 text-rose-700 border border-rose-200 hover:bg-rose-600 hover:text-white transition">PDF</button></td>
          <td class="px-3 py-2 font-medium text-slate-800 whitespace-nowrap">${_esc(it.vendedor)}</td>
          <td class="px-3 py-2 text-slate-700 max-w-[230px] truncate" title="${_esc(it.cliente)}">${_esc(it.cliente)}</td>
          <td class="px-3 py-2 font-mono text-slate-700 whitespace-nowrap">${_esc(it.codigo)}</td>
          <td class="px-3 py-2 text-slate-700 max-w-[260px] truncate" title="${_esc(it.descripcion)}">${_esc(it.descripcion)}</td>
          <td class="px-3 py-2 text-right text-slate-700 whitespace-nowrap">${Number(it.cantidad || 1)}</td>
          <td class="px-3 py-2 text-right text-slate-600 whitespace-nowrap">${fmtUSD(it.costo_unit_usd)}</td>
          <td class="px-3 py-2 text-right text-slate-600 whitespace-nowrap">${fmtUSD(it.costo_usd)}</td>
          <td class="px-3 py-2 text-right font-medium text-slate-800 whitespace-nowrap">${fmtUSD(it.venta_unit_usd)}</td>
          <td class="px-3 py-2 text-right font-semibold text-slate-900 whitespace-nowrap">${fmtUSD(it.venta_usd)}</td>
          <td class="px-3 py-2 text-right font-semibold whitespace-nowrap ${it.margen_usd < 0 ? 'text-rose-700' : 'text-slate-900'}">${fmtUSD(it.margen_usd)}</td>
          <td class="px-3 py-2 text-right whitespace-nowrap"><span class="px-2 py-0.5 rounded-full font-bold ${badge}">${it.margen_pct}%</span></td>
        </tr>
      `;
    }).join('');

    let sQty = 0, sV = 0, sC = 0, sM = 0;
    for (let i = 0; i < total; i++) {
      sQty += Number(_rmItemsFiltrados[i].cantidad || 0);
      sV += _rmItemsFiltrados[i].venta_usd;
      sC += _rmItemsFiltrados[i].costo_usd;
      sM += _rmItemsFiltrados[i].margen_usd;
    }
    const totPct = sV !== 0 ? ((sM / sV) * 100).toFixed(1) : '0.0';
    tfoot.innerHTML = `
      <tr>
        <td colspan="6" class="px-3 py-2.5 text-left">TOTAL FILTRADO (${total} operaciones)</td>
        <td class="px-3 py-2.5 text-right whitespace-nowrap">${sQty}</td>
        <td class="px-3 py-2.5 text-right whitespace-nowrap">-</td>
        <td class="px-3 py-2.5 text-right whitespace-nowrap">${fmtUSD(sC)}</td>
        <td class="px-3 py-2.5 text-right whitespace-nowrap">-</td>
        <td class="px-3 py-2.5 text-right whitespace-nowrap">${fmtUSD(sV)}</td>
        <td class="px-3 py-2.5 text-right whitespace-nowrap">${fmtUSD(sM)}</td>
        <td class="px-3 py-2.5 text-right whitespace-nowrap">${totPct}%</td>
      </tr>
    `;

    pagInfo.textContent = `Mostrando ${start + 1}-${end} de ${total} (Pag. ${_rmPage}/${totalPages})`;
    btnPrev.disabled = _rmPage <= 1;
    btnNext.disabled = _rmPage >= totalPages;
  }

  function renderTopCard(titulo, rows) {
    if (!rows || !rows.length) {
      return `
        <div class="bg-white p-3.5 rounded-xl border border-slate-200">
          <div class="text-[11px] font-bold text-slate-700 uppercase mb-2">${titulo}</div>
          <div class="text-xs text-slate-400">Sin alertas en este corte.</div>
        </div>
      `;
    }
    const maxOp = Math.max(1, ...rows.map(r => Number(r.oportunidad_usd || 0)));
    const itemsHtml = rows.map(r => {
      const pctBar = Math.min(100, Math.round((r.oportunidad_usd / maxOp) * 100));
      return `
        <div class="space-y-0.5">
          <div class="flex items-center justify-between gap-2 text-[11px]">
            <span class="font-medium text-slate-700 truncate" title="${r.label}">${r.label}</span>
            <span class="font-bold text-emerald-700 whitespace-nowrap">${fmtUSD(r.oportunidad_usd)}</span>
          </div>
          <div class="flex items-center justify-between text-[10px] text-slate-500">
            <span>${r.ops} ops | Venta ${fmtUSD(r.venta_usd)}</span>
            <span class="font-semibold ${r.margen_pct < 0 ? 'text-rose-700' : 'text-amber-700'}">Mg ${r.margen_pct}%</span>
          </div>
          <div class="w-full h-1.5 bg-slate-100 rounded-full overflow-hidden">
            <div class="h-full bg-[#074F69]" style="width:${pctBar}%"></div>
          </div>
        </div>
      `;
    }).join('');

    return `
      <div class="bg-white p-3.5 rounded-xl border border-slate-200 space-y-2.5">
        <div class="text-[11px] font-bold text-slate-800 uppercase">${titulo}</div>
        <div class="space-y-2">${itemsHtml}</div>
      </div>
    `;
  }

  function crearPanelRadar() {
    if (document.getElementById('panel-radar-margen')) return;
    const panel = document.createElement('div');
    panel.id = 'panel-radar-margen';
    panel.className = 'hidden fixed inset-y-0 right-0 left-0 md:left-60 z-40 bg-slate-50 overflow-y-auto p-4 lg:p-6';
    panel.innerHTML = `
      <div class="w-full space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-3 bg-white p-4 rounded-xl border border-slate-200 shadow-sm">
          <div>
            <h2 class="text-lg font-bold text-slate-900">Radar de Margenes y Alertas Pricing</h2>
            <p id="rm-subtitulo" class="text-xs text-slate-500">Operaciones independientes por area, dia, rango o mes</p>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <button type="button" id="rm-btn-excel" class="px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-semibold">Exportar Excel</button>
            <button type="button" id="rm-btn-pdf" class="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-900 text-white text-xs font-semibold">Imprimir / PDF</button>
            <button type="button" id="rm-btn-cerrar" class="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-100 text-slate-700 text-xs font-semibold">Volver</button>
          </div>
        </div>

        <div class="flex flex-wrap items-end gap-3 bg-white p-4 rounded-xl border border-slate-200 shadow-sm no-print">
          <div>
            <label class="block text-[11px] font-semibold text-slate-600 mb-1">Area de Negocio</label>
            <select id="rm-area" class="px-2.5 py-1.5 rounded-lg border border-[#074F69]/40 text-xs bg-sky-50/40 font-semibold text-[#074F69]">
              <option value="repuestos" selected>Repuestos (Asesores + Of. Lima)</option>
              <option value="taller">Taller (Todas las sedes)</option>
              <option value="siniestros">Siniestros</option>
              <option value="otros">Concesionarios / Otros</option>
              <option value="todos">Todas las Areas</option>
            </select>
          </div>

          <div>
            <label class="block text-[11px] font-semibold text-slate-600 mb-1">Periodo</label>
            <select id="rm-modo-fecha" class="px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs bg-white font-medium">
              <option value="dia" selected>Dia unico</option>
              <option value="rango">Rango de fechas</option>
              <option value="mes">Mes completo</option>
            </select>
          </div>

          <div id="rm-wrap-dia">
            <label class="block text-[11px] font-semibold text-slate-600 mb-1">Fecha</label>
            <input type="date" id="rm-dia" class="px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs bg-white">
          </div>

          <div id="rm-wrap-rango" class="hidden flex items-end gap-2">
            <div>
              <label class="block text-[11px] font-semibold text-slate-600 mb-1">Desde</label>
              <input type="date" id="rm-fini" class="px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs bg-white">
            </div>
            <div>
              <label class="block text-[11px] font-semibold text-slate-600 mb-1">Hasta</label>
              <input type="date" id="rm-ffin" class="px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs bg-white">
            </div>
          </div>

          <div id="rm-wrap-mes" class="hidden">
            <label class="block text-[11px] font-semibold text-slate-600 mb-1">Mes</label>
            <input type="month" id="rm-mes" class="px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs bg-white">
          </div>

          <div>
            <label class="block text-[11px] font-semibold text-slate-600 mb-1">Umbral Alerta</label>
            <select id="rm-umbral" class="px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs bg-white">
              <option value="0">Solo Negativos (&lt; 0%)</option>
              <option value="15" selected>Muy Bajos (&lt; 15%)</option>
              <option value="25">Bajos (&lt; 25%)</option>
              <option value="35">Debajo de Meta (&lt; 35%)</option>
            </select>
          </div>
          <div>
            <label class="block text-[11px] font-semibold text-slate-600 mb-1">Vista</label>
            <select id="rm-modo" class="px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs bg-white">
              <option value="1" selected>Solo Alertas</option>
              <option value="0">Todas las operaciones</option>
            </select>
          </div>
          <div>
            <label class="block text-[11px] font-semibold text-slate-600 mb-1">Asesor</label>
            <select id="rm-asesor" class="px-2.5 py-1.5 rounded-lg border border-slate-300 text-xs bg-white min-w-[150px]">
              <option value="">Todos</option>
            </select>
          </div>
          <div>
            <label class="block text-[11px] font-semibold text-slate-600 mb-1">Intercompany (Vinculadas)</label>
            <select id="rm-tracusa" class="px-2.5 py-1.5 rounded-lg border border-amber-300 text-xs bg-amber-50/60 font-semibold text-amber-900">
              <option value="excluir" selected>Excluir Intercompany (Tracusa / Global Bus)</option>
              <option value="solo">Solo Intercompany (Todas)</option>
              <option value="solo_tracusa">Solo TRACUSA</option>
              <option value="solo_globalbus">Solo GLOBAL BUS</option>
              <option value="todos">Incluir Todo</option>
            </select>
          </div>
          <label class="inline-flex items-center gap-1.5 text-xs text-slate-700 pb-1.5 cursor-pointer">
            <input type="checkbox" id="rm-inc-nc" class="rounded border-slate-300">
            Incluir NC
          </label>
          <button type="button" id="rm-btn-buscar" class="px-4 py-1.5 rounded-lg bg-[#074F69] hover:bg-[#053b4f] text-white text-xs font-semibold">Consultar</button>
        </div>

        <div id="rm-kpis" class="grid grid-cols-1 sm:grid-cols-3 gap-3"></div>
        <div id="rm-bandas" class="bg-white p-4 rounded-xl border border-slate-200 shadow-sm"></div>
        <div id="rm-preventivo-box" class="bg-white p-3.5 rounded-xl border border-slate-200 shadow-sm"></div>

        <div class="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div class="p-3 border-b border-slate-100 flex flex-wrap items-center justify-between gap-2 no-print">
            <div class="flex items-center gap-3">
              <span class="text-xs font-bold text-slate-700 uppercase">Detalle por Operacion (SKU)</span>
              <select id="rm-page-size" class="px-2 py-1 rounded border border-slate-300 text-xs bg-white">
                <option value="50" selected>50 filas</option>
                <option value="100">100 filas</option>
                <option value="200">200 filas</option>
              </select>
            </div>
            <input type="text" id="rm-buscador" placeholder="Buscar por SKU, cliente, asesor o doc..."
              class="px-3 py-1.5 rounded-lg border border-slate-300 text-xs w-full sm:w-80">
          </div>
          <div class="overflow-x-auto">
            <table id="tabla-radar-margen" data-export-name="Radar_Margen" class="w-full text-left border-collapse text-xs">
              <thead>
                <tr class="bg-[#074F69] text-white">
                  <th class="px-3 py-2.5 font-semibold whitespace-nowrap">Fecha / Hora</th>
                  <th class="px-3 py-2.5 font-semibold whitespace-nowrap">Doc.</th>
                  <th class="px-3 py-2.5 font-semibold whitespace-nowrap">Asesor</th>
                  <th class="px-3 py-2.5 font-semibold">Cliente</th>
                  <th class="px-3 py-2.5 font-semibold whitespace-nowrap">Codigo</th>
                  <th class="px-3 py-2.5 font-semibold">Repuesto</th>
                  <th class="px-3 py-2.5 font-semibold text-right whitespace-nowrap">Cant.</th>
                  <th class="px-3 py-2.5 font-semibold text-right whitespace-nowrap">Costo Unit.</th>
                  <th class="px-3 py-2.5 font-semibold text-right whitespace-nowrap">Costo Total</th>
                  <th class="px-3 py-2.5 font-semibold text-right whitespace-nowrap">Venta Unit.</th>
                  <th class="px-3 py-2.5 font-semibold text-right whitespace-nowrap">Venta Total</th>
                  <th class="px-3 py-2.5 font-semibold text-right whitespace-nowrap">Margen USD</th>
                  <th class="px-3 py-2.5 font-semibold text-right whitespace-nowrap">% Margen</th>
                </tr>
              </thead>
              <tbody id="rm-tbody" class="divide-y divide-slate-100"></tbody>
              <tfoot id="rm-tfoot" class="bg-slate-100 font-bold text-slate-900"></tfoot>
            </table>
          </div>
          <div class="px-4 py-2.5 border-t border-slate-100 flex items-center justify-between text-xs text-slate-600 no-print">
            <span id="rm-pag-info">0 resultados</span>
            <div class="flex items-center gap-2">
              <button type="button" id="rm-pag-prev" class="px-3 py-1 rounded border border-slate-300 bg-white hover:bg-slate-50 disabled:opacity-40">Anterior</button>
              <button type="button" id="rm-pag-next" class="px-3 py-1 rounded border border-slate-300 bg-white hover:bg-slate-50 disabled:opacity-40">Siguiente</button>
            </div>
          </div>
        </div>
      </div>
    `;
    document.body.appendChild(panel);

    document.getElementById('rm-btn-cerrar').addEventListener('click', () => toggleRadar(false));
    document.getElementById('rm-btn-buscar').addEventListener('click', cargarRadarMargen);
    document.getElementById('rm-area').addEventListener('change', () => {
      document.getElementById('rm-asesor').value = '';
      cargarRadarMargen();
    });
    document.getElementById('rm-modo-fecha').addEventListener('change', () => {
      actualizarVisibilidadFechas();
      cargarRadarMargen();
    });
    ['rm-dia', 'rm-fini', 'rm-ffin', 'rm-mes', 'rm-umbral', 'rm-modo', 'rm-asesor', 'rm-inc-nc'].forEach(id => {
      document.getElementById(id).addEventListener('change', cargarRadarMargen);
    });
    document.getElementById('rm-buscador').addEventListener('input', () => aplicarBusquedaYPaginar(true));
    document.getElementById('rm-page-size').addEventListener('change', (e) => {
      _rmPageSize = Number(e.target.value || 50);
      _rmPage = 1;
      renderTablaPaginada();
    });
    document.getElementById('rm-pag-prev').addEventListener('click', () => {
      if (_rmPage > 1) { _rmPage--; renderTablaPaginada(); }
    });
    document.getElementById('rm-pag-next').addEventListener('click', () => {
      _rmPage++;
      renderTablaPaginada();
    });
    document.getElementById('rm-btn-excel').addEventListener('click', () => {
      if (typeof window.exportarRadarMargenExcel === 'function') window.exportarRadarMargenExcel();
      else if (typeof window.exportarModuloActivoExcel === 'function') window.exportarModuloActivoExcel();
    });
    document.getElementById('rm-btn-pdf').addEventListener('click', () => {
      if (typeof window.imprimirModuloActivoPDF === 'function') window.imprimirModuloActivoPDF();
    });
  }


  let _rmPrevData = null;
  let _rmPrevTab = '';

  window._togglePrevTab = function (tab) {
    _rmPrevTab = (_rmPrevTab === tab) ? '' : tab;
    renderRadarPreventivo();
  };

  function renderRadarPreventivo() {
    const box = document.getElementById('rm-preventivo-box');
    if (!box || !_rmPrevData) return;
    const skus = _rmPrevData.skus_desfasados || [];
    const peds = _rmPrevData.pedidos_riesgo || [];
    const cots = _rmPrevData.cotiz_riesgo || [];

    const btnCls = (t) => _rmPrevTab === t
      ? 'bg-[#074F69] text-white border-[#074F69]'
      : 'bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100';

    let detalleHtml = '';
    if (_rmPrevTab === 'skus') {
      detalleHtml = `
        <div class="mt-3 overflow-x-auto border-t border-slate-100 pt-3">
          <div class="text-[11px] font-bold text-slate-600 uppercase mb-2">SKUs vendidos &lt; 10% en 2+ operaciones del mes (${_rmPrevData.mes}) - Revisar precio de lista</div>
          <table class="w-full text-left border-collapse text-xs">
            <thead>
              <tr class="bg-slate-800 text-white">
                <th class="px-2.5 py-2">Codigo</th>
                <th class="px-2.5 py-2">Repuesto</th>
                <th class="px-2.5 py-2 text-right">Ops &lt;10%</th>
                <th class="px-2.5 py-2 text-right">Asesores</th>
                <th class="px-2.5 py-2 text-right">Costo Prom.</th>
                <th class="px-2.5 py-2 text-right">Venta Prom.</th>
                <th class="px-2.5 py-2 text-right">Mg Prom.</th>
                <th class="px-2.5 py-2 text-right">Precio Sug. (35%)</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100">
              ${skus.length ? skus.map(s => `
                <tr class="hover:bg-slate-50">
                  <td class="px-2.5 py-1.5 font-mono font-semibold text-slate-800">${s.codigo}</td>
                  <td class="px-2.5 py-1.5 text-slate-700 max-w-[260px] truncate" title="${s.descripcion}">${s.descripcion}</td>
                  <td class="px-2.5 py-1.5 text-right font-bold text-rose-700">${s.ops}</td>
                  <td class="px-2.5 py-1.5 text-right">${s.asesores_cnt}</td>
                  <td class="px-2.5 py-1.5 text-right">$${Number(s.costo_prom).toFixed(2)}</td>
                  <td class="px-2.5 py-1.5 text-right">$${Number(s.venta_prom).toFixed(2)}</td>
                  <td class="px-2.5 py-1.5 text-right font-bold text-rose-700">${s.mg_prom_pct}%</td>
                  <td class="px-2.5 py-1.5 text-right font-bold text-emerald-700">$${Number(s.precio_sug_35).toFixed(2)}</td>
                </tr>
              `).join('') : '<tr><td colspan="8" class="px-3 py-4 text-center text-slate-400">Sin SKUs reincidentes debajo de 10%.</td></tr>'}
            </tbody>
          </table>
        </div>`;
    } else if (_rmPrevTab === 'peds' || _rmPrevTab === 'cots') {
      const lista = _rmPrevTab === 'peds' ? peds : cots;
      const titulo = _rmPrevTab === 'peds'
        ? 'Pedidos Abiertos sin Facturar con Margen &lt; 10% (Control Previo)'
        : 'Cotizaciones Abiertas sin Facturar con Margen &lt; 10% (Control Previo)';
      detalleHtml = `
        <div class="mt-3 overflow-x-auto border-t border-slate-100 pt-3">
          <div class="text-[11px] font-bold text-slate-600 uppercase mb-2">${titulo}</div>
          <table class="w-full text-left border-collapse text-xs">
            <thead>
              <tr class="bg-slate-800 text-white">
                <th class="px-2.5 py-2">Doc.</th>
                <th class="px-2.5 py-2">Fecha</th>
                <th class="px-2.5 py-2">Asesor</th>
                <th class="px-2.5 py-2">Cliente</th>
                <th class="px-2.5 py-2">Codigo</th>
                <th class="px-2.5 py-2 text-right">Cant.</th>
                <th class="px-2.5 py-2 text-right">Costo Ref.</th>
                <th class="px-2.5 py-2 text-right">Precio Unit.</th>
                <th class="px-2.5 py-2 text-right">% Mg Est.</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100">
              ${lista.length ? lista.map(r => `
                <tr class="hover:bg-slate-50">
                  <td class="px-2.5 py-1.5 font-mono text-slate-800">${r.doc}</td>
                  <td class="px-2.5 py-1.5 text-slate-500 whitespace-nowrap">${r.fecha}</td>
                  <td class="px-2.5 py-1.5 font-medium text-slate-800 whitespace-nowrap">${r.asesor}</td>
                  <td class="px-2.5 py-1.5 text-slate-700 max-w-[210px] truncate" title="${r.cliente}">${r.cliente}</td>
                  <td class="px-2.5 py-1.5 font-mono text-slate-700">${r.codigo}</td>
                  <td class="px-2.5 py-1.5 text-right">${Number(r.cantidad || 1)}</td>
                  <td class="px-2.5 py-1.5 text-right">$${Number(r.costo_unit || 0).toFixed(2)}</td>
                  <td class="px-2.5 py-1.5 text-right font-semibold">$${Number(r.venta_unit || 0).toFixed(2)}</td>
                  <td class="px-2.5 py-1.5 text-right font-bold ${Number(r.mg_pct) < 0 ? 'text-rose-700' : 'text-orange-700'}">${Number(r.mg_pct || 0).toFixed(1)}%</td>
                </tr>
              `).join('') : '<tr><td colspan="9" class="px-3 py-4 text-center text-slate-400">Sin documentos abiertos en riesgo.</td></tr>'}
            </tbody>
          </table>
        </div>`;
    }

    box.innerHTML = `
      <div class="flex flex-wrap items-center justify-between gap-2">
        <span class="text-[11px] font-bold text-slate-700 uppercase">Control Preventivo Pricing (&lt; 10% | Mes ${_rmPrevData.mes})</span>
        <div class="flex flex-wrap items-center gap-2">
          <button type="button" onclick="window._togglePrevTab('skus')" class="px-3 py-1.5 rounded-lg border text-xs font-semibold transition ${btnCls('skus')}">
            SKUs Precio Desfasado (${skus.length})
          </button>
          <button type="button" onclick="window._togglePrevTab('peds')" class="px-3 py-1.5 rounded-lg border text-xs font-semibold transition ${btnCls('peds')}">
            Pedidos Abiertos en Riesgo (${peds.length})
          </button>
          <button type="button" onclick="window._togglePrevTab('cots')" class="px-3 py-1.5 rounded-lg border text-xs font-semibold transition ${btnCls('cots')}">
            Cotizaciones en Riesgo (${cots.length})
          </button>
        </div>
      </div>
      ${detalleHtml}
    `;
  }

  async function cargarRadarPreventivo(mesRef) {
    try {
      const ftPrev = (document.getElementById('rm-tracusa') || {}).value || 'excluir';
      const qs = new URLSearchParams({ mes: mesRef || '', umbral: '10', filtro_tracusa: ftPrev });
      if (_rmAbortPrev) { try { _rmAbortPrev.abort(); } catch (_) {} }
    _rmAbortPrev = new AbortController();
    const res = await fetch(`/api/radar_preventivo?${qs.toString()}`, { signal: _rmAbortPrev.signal });
      const d = await res.json();
      if (d && d.ok) {
        _rmPrevData = d;
        renderRadarPreventivo();
      }
    } catch (e) {
      console.warn('[RADAR-PREVENTIVO] Error:', e);
    }
  }

  async function cargarRadarMargen() {
    const area = document.getElementById('rm-area').value || 'repuestos';
    const modoFecha = document.getElementById('rm-modo-fecha').value || 'dia';
    const dia = document.getElementById('rm-dia').value || '';
    const fini = document.getElementById('rm-fini').value || '';
    const ffin = document.getElementById('rm-ffin').value || '';
    const mes = document.getElementById('rm-mes').value || '';
    const umbral = document.getElementById('rm-umbral').value || '15';
    const modo = document.getElementById('rm-modo').value || '1';
    const asesor = document.getElementById('rm-asesor').value || '';
    const incNc = document.getElementById('rm-inc-nc').checked ? '1' : '0';
    const filtroTracusa = (document.getElementById('rm-tracusa') || {}).value || 'excluir';
    _rmUmbralActual = Number(umbral);

    const tbody = document.getElementById('rm-tbody');
    tbody.innerHTML = '<tr><td colspan="13" class="px-4 py-6 text-center text-slate-400">Cargando analitica de margenes...</td></tr>';

    const qs = new URLSearchParams({
      area,
      modo_fecha: modoFecha,
      dia,
      fecha_inicio: fini,
      fecha_fin: ffin,
      mes,
      umbral,
      solo_alertas: modo,
      asesor,
      incluir_nc: incNc,
      filtro_tracusa: filtroTracusa
    });

    try {
      if (_rmAbortMain) { try { _rmAbortMain.abort(); } catch (_) {} }
    _rmAbortMain = new AbortController();
    const res = await fetch(`/api/radar_margen_diario?${qs.toString()}`, { signal: _rmAbortMain.signal });
      const data = await res.json();
      if (!data.ok) throw new Error(data.error || 'Error consultando radar');

      if (!dia && data.dia) document.getElementById('rm-dia').value = data.dia;
      if (!mes && data.mes) document.getElementById('rm-mes').value = data.mes;
      if (!fini && data.dia) document.getElementById('rm-fini').value = data.dia.slice(0, 8) + '01';
      if (!ffin && data.dia) document.getElementById('rm-ffin').value = data.dia;

      const areaTxt = document.getElementById('rm-area').selectedOptions[0].textContent;
      document.getElementById('rm-subtitulo').textContent = `Area: ${areaTxt} | Corte: ${data.etiqueta_periodo || '-'}`;

      const selAs = document.getElementById('rm-asesor');
      const curAs = selAs.value;
      selAs.innerHTML = '<option value="">Todos</option>';
      (data.asesores || []).forEach(a => {
        const opt = document.createElement('option');
        opt.value = a;
        opt.textContent = a;
        selAs.appendChild(opt);
      });
      selAs.value = curAs;

      const k = data.kpis || {};
      document.getElementById('rm-kpis').innerHTML = `
        <div class="bg-white p-3.5 rounded-xl border border-slate-200">
          <div class="text-[11px] font-semibold text-slate-500 uppercase">Venta Neta (${k.total_ops || 0} ops)</div>
          <div class="text-xl font-bold text-slate-900 mt-1">${fmtUSD(k.venta_usd)}</div>
          <div class="text-xs text-slate-600 mt-0.5">Margen: <b>${Number(k.margen_pct || 0).toFixed(1)}%</b> (${fmtUSD(k.margen_usd)})</div>
        </div>
        <div class="bg-rose-50 p-3.5 rounded-xl border border-rose-200">
          <div class="text-[11px] font-semibold text-rose-700 uppercase">En Perdida (Mg &lt; 0%)</div>
          <div class="text-xl font-bold text-rose-800 mt-1">${k.negativos_cnt || 0} ops</div>
          <div class="text-xs text-rose-700 mt-0.5">Perdida directa: <b>${fmtUSD(k.negativos_usd)}</b></div>
        </div>
        <div class="bg-amber-50 p-3.5 rounded-xl border border-amber-200">
          <div class="text-[11px] font-semibold text-amber-800 uppercase">Margen Bajo (0% a ${umbral}%)</div>
          <div class="text-xl font-bold text-amber-900 mt-1">${k.bajos_cnt || 0} ops</div>
          <div class="text-xs text-amber-800 mt-0.5">Venta en alerta: <b>${fmtUSD(k.bajos_venta_usd)}</b></div>
        </div>
      `;

      const bandas = data.bandas || [];
      const colors = { neg: 'bg-rose-500', b0_15: 'bg-orange-500', b15_25: 'bg-amber-400', b25_35: 'bg-sky-500', b35_mas: 'bg-emerald-600' };
      document.getElementById('rm-bandas').innerHTML = `
        <div class="text-[11px] font-bold text-slate-700 uppercase mb-2.5">Distribucion de Operaciones por Banda de Margen</div>
        <div class="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
          ${bandas.map(b => `
            <div class="p-2.5 rounded-lg bg-slate-50 border border-slate-200">
              <div class="flex items-center justify-between text-[11px]">
                <span class="font-semibold text-slate-700">${b.label}</span>
                <span class="font-bold text-slate-900">${b.pct_ops}%</span>
              </div>
              <div class="w-full h-1.5 bg-slate-200 rounded-full overflow-hidden my-1.5">
                <div class="h-full ${colors[b.key] || 'bg-slate-600'}" style="width:${b.pct_ops}%"></div>
              </div>
              <div class="text-[10px] text-slate-500">${b.ops} ops | ${fmtUSD(b.venta_usd)}</div>
            </div>
          `).join('')}
        </div>
      `;

      _rmItemsCache = data.items || [];
      aplicarBusquedaYPaginar(true);
      cargarRadarPreventivo(data.mes || mes || '');
    } catch (err) {
      if (err && err.name === 'AbortError') return;
    tbody.innerHTML = `<tr><td colspan="13" class="px-4 py-6 text-center text-rose-600">Error: ${err.message}</td></tr>`;
    }
  }

  function _radarRolPermitidoSync(userObj) {
    let u = userObj;
    if (!u) {
      try { u = JSON.parse(localStorage.getItem('tc_auth_user') || 'null'); }
      catch (_) { u = null; }
    }
    if (u && u.permisos && Array.isArray(u.permisos.vistas)) {
      return u.permisos.vistas.includes('radar_margen');
    }
    const r = String((u && u.rol) || '').trim().toUpperCase();
    return r === 'ADMIN_MAESTRO' || r === 'GERENCIA_REPUESTOS';
  }

  function _limpiarRadarSiNoAutorizado(userObj) {
    if (!_radarRolPermitidoSync(userObj)) {
      const btn = document.getElementById('nav-radar-margen');
      if (btn) btn.remove();
      ['panel-radar-margen', 'vista-radar-margen'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.classList.add('hidden');
      });
      return false;
    }
    return true;
  }

  const ROLES_PERMITIDOS_RADAR = new Set(['ADMIN_MAESTRO', 'GERENCIA_REPUESTOS']);
  let _accesoRadarPermitido = false;

  async function verificarAccesoRadar() {
    try {
      const res = await fetch('/api/auth/me');
      if (!res.ok) return false;
      const data = await res.json();
      const vistasLive = data && data.user && data.user.permisos && data.user.permisos.vistas;
      const rol = data && data.user ? data.user.rol : '';
      _accesoRadarPermitido = Array.isArray(vistasLive)
        ? vistasLive.includes('radar_margen')
        : ROLES_PERMITIDOS_RADAR.has(rol);
      return _accesoRadarPermitido;
    } catch (_) {
      _accesoRadarPermitido = false;
      return false;
    }
  }

  function toggleRadar(mostrar) {
    if (mostrar && !_accesoRadarPermitido) return;
    crearPanelRadar();
    const panel = document.getElementById('panel-radar-margen');
    const navBtn = document.getElementById('nav-radar-margen');
    const clsAct = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition bg-brand-teal text-white';
    const clsInact = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800 hover:text-white';
    if (mostrar) {
      panel.classList.remove('hidden');
      if (navBtn) navBtn.className = clsAct;
      cargarRadarMargen();
    } else {
      _abortarPeticionesRadar();
      panel.classList.add('hidden');
      if (navBtn) navBtn.className = clsInact;
    }
  }

  function inyectarMenuSidebar() {
    if (!_accesoRadarPermitido) {
      const existente = document.getElementById('nav-radar-margen');
      if (existente) existente.remove();
      return;
    }
    if (!_limpiarRadarSiNoAutorizado()) return;
    if (document.getElementById('nav-radar-margen')) return;
    const refBtn = Array.from(document.querySelectorAll('aside button, aside a, nav button, nav a'))
      .find(el => /Cotizaciones \(Doc\)/i.test(el.textContent || ''));
    if (!refBtn || !refBtn.parentElement) return;

    const btn = document.createElement('button');
    btn.id = 'nav-radar-margen';
    btn.type = 'button';
    btn.title = 'Radar Margen Diario';
    btn.className = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800 hover:text-white';
    btn.innerHTML = '<svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"/></svg><span class="sb-label truncate">Radar Margen Diario</span>';
    btn.addEventListener('click', () => toggleRadar(true));
    refBtn.parentElement.insertBefore(btn, refBtn.nextSibling);
  }

  window.abrirRadarMargenDiario = () => {
    if (_accesoRadarPermitido) toggleRadar(true);
  };

  async function iniciarRadarSegunRol() {
    const ok = await verificarAccesoRadar();
    if (ok) {
      inyectarMenuSidebar();
      setTimeout(inyectarMenuSidebar, 800);
    } else {
      const existente = document.getElementById('nav-radar-margen');
      if (existente) existente.remove();
    }
    return ok;
  }

  window.exportarRadarMargenExcel = async function () {
    if (!_rmItemsFiltrados || !_rmItemsFiltrados.length) {
      if (typeof mostrarToast === 'function') mostrarToast('No hay operaciones en el Radar de Margen para exportar.', 'warn');
      return;
    }

    const selArea = document.getElementById('rm-area');
    const areaTxt = (selArea && selArea.selectedIndex >= 0) ? selArea.options[selArea.selectedIndex].textContent.trim() : 'Repuestos';
    const modoF = (document.getElementById('rm-modo-fecha')?.value || 'dia').trim();
    let corteTxt = '';
    let corteSlug = '';
    if (modoF === 'rango') {
      const f1 = document.getElementById('rm-fini')?.value || '';
      const f2 = document.getElementById('rm-ffin')?.value || '';
      corteTxt = `Rango ${f1} al ${f2}`;
      corteSlug = `${f1}_${f2}`;
    } else if (modoF === 'mes') {
      const fm = document.getElementById('rm-mes')?.value || '';
      corteTxt = `Mes ${fm}`;
      corteSlug = fm;
    } else {
      const fd = document.getElementById('rm-dia')?.value || '';
      corteTxt = `Dia ${fd}`;
      corteSlug = fd;
    }

    const soloAlertas = (document.getElementById('rm-modo')?.value || '1') === '1';
    const selAse = document.getElementById('rm-asesor');
    const aseTxt = (selAse && selAse.value) ? selAse.options[selAse.selectedIndex].textContent.trim() : 'Todos';
    const selInter = document.getElementById('rm-tracusa');
    const interTxt = (selInter && selInter.selectedIndex >= 0) ? selInter.options[selInter.selectedIndex].textContent.trim() : 'Excluir Intercompany';
    const incNc = Boolean(document.getElementById('rm-inc-nc')?.checked);
    const q = (document.getElementById('rm-buscador')?.value || '').trim();

    const filtrosPartes = [
      `Area: ${areaTxt}`,
      corteTxt,
      `Umbral: < ${_rmUmbralActual}%`,
      `Vista: ${soloAlertas ? 'Solo Alertas' : 'Todas las operaciones'}`,
      `Asesor: ${aseTxt}`,
      `Vinculadas: ${interTxt}`,
      `Incluir NC: ${incNc ? 'SI' : 'NO'}`,
    ];
    if (q) filtrosPartes.push(`Busqueda: ${q}`);

    let sQty = 0, sV = 0, sC = 0, sM = 0;
    const filas = _rmItemsFiltrados.map(it => {
      const qty = Number(it.cantidad || 0);
      const cu = Number(it.costo_unit_usd || 0);
      const ct = Number(it.costo_usd || 0);
      const vu = Number(it.venta_unit_usd || 0);
      const vt = Number(it.venta_usd || 0);
      const mu = Number(it.margen_usd || 0);
      const mp = Number(it.margen_pct || 0);
      sQty += qty;
      sC += ct;
      sV += vt;
      sM += mu;
      return [
        it.fecha || '',
        it.hora || '',
        it.tipo || '',
        it.comprobante || '',
        it.vendedor || '',
        it.cliente || '',
        it.codigo || '',
        it.descripcion || '',
        qty,
        cu,
        ct,
        vu,
        vt,
        mu,
        `${mp.toFixed(1)}%`,
      ];
    });

    const totPct = sV !== 0 ? ((sM / sV) * 100).toFixed(1) : '0.0';
    filas.push([
      `TOTAL FILTRADO (${_rmItemsFiltrados.length.toLocaleString('en-US')} operaciones)`,
      '', '', '', '', '', '', '',
      sQty,
      '',
      Number(sC.toFixed(2)),
      '',
      Number(sV.toFixed(2)),
      Number(sM.toFixed(2)),
      `${totPct}%`,
    ]);

    const kpisTxt = `RESUMEN EJECUTIVO   |   Operaciones: ${_rmItemsFiltrados.length.toLocaleString('en-US')}   |   Unidades: ${sQty.toLocaleString('en-US')}   |   Costo Total: ${fmtUSD(sC)}   |   Venta Total: ${fmtUSD(sV)}   |   Margen Total: ${fmtUSD(sM)} (${totPct}%)`;

    if (typeof window.enviarPayloadExcelModulo === 'function') {
      await window.enviarPayloadExcelModulo({
        titulo: 'Radar de Margenes y Alertas Pricing',
        subtitulo: filtrosPartes.join('   •   '),
        nombre_archivo: `Radar_Margen_${corteSlug || 'reporte'}`,
        hojas: [
          {
            nombre: 'Radar_Margen_SKU',
            kpis_texto: kpisTxt,
            columnas: [
              'Fecha', 'Hora', 'Tipo Doc', 'Comprobante', 'Asesor',
              'Cliente', 'Codigo SKU', 'Descripcion Repuesto', 'Cant.',
              'Costo Unit. USD', 'Costo Total USD', 'Venta Unit. USD',
              'Venta Total USD', 'Margen USD', '% Margen',
            ],
            filas,
          },
        ],
      });
    }
  };

  window.cerrarRadarMargen = function () { toggleRadar(false); };
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      const p = document.getElementById('panel-radar-margen');
      if (p && !p.classList.contains('hidden')) toggleRadar(false);
    }
  });

  window.iniciarRadarSegunRol = iniciarRadarSegunRol;

  let _radarIntentos = 0;
  async function _verificarRadarConReintento() {
    const ok = await iniciarRadarSegunRol();
    if (ok || _accesoRadarPermitido) return;
    _radarIntentos += 1;
    if (_radarIntentos <= 10) {
      setTimeout(_verificarRadarConReintento, 1500);
    }
  }

  // Re-verificar automaticamente despues de iniciar sesion (login o cambio de vista)
  const _origFetchRadar = window.fetch;
  if (typeof _origFetchRadar === 'function' && !window._radarFetchHooked) {
    window._radarFetchHooked = true;
    window.fetch = async function (...args) {
      const resp = await _origFetchRadar.apply(this, args);
      try {
        const url = typeof args[0] === 'string' ? args[0] : (args[0] && args[0].url) || '';
        if (resp && resp.ok && (url.includes('/api/auth/login') || (url.includes('/api/dashboard') && !_accesoRadarPermitido))) {
          setTimeout(iniciarRadarSegunRol, 250);
        }
      } catch (_) {}
      return resp;
    };
  }

  document.addEventListener('DOMContentLoaded', () => {
    _verificarRadarConReintento();
  });

  window.__actualizarPermisoRadarMargen = function (userObj) {
    if (!_limpiarRadarSiNoAutorizado(userObj)) return;
  };
  _limpiarRadarSiNoAutorizado();
})();
