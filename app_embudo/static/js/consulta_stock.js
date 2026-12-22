(function () {
  let _panelCreado = false;
  let _resumenActual = null;
  let _tabsCache = {};
  let _tabActiva = 'almacenes';
  let _verLotes = true;
  let _soloConStock = true;
  let _filtroCliente = '';
  let _debounceTimer = null;
  let _cargandoTab = false;

  const TAB_LABELS = {
    almacenes: 'Detalle x Almacen',
    transferencias: 'Transito Almacenes',
    ventas: 'Consulta x Cliente',
    precios: 'Valor de Venta',
    oc: 'Items en OC',
    comprometidos: 'Comprometidos',
    alternativos: 'Alternativos',
  };

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function fmtNum(v, dec = 2) {
    const n = Number(v || 0);
    return n.toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec });
  }

  function fmtUsd(v) {
    return '$' + fmtNum(v, 2);
  }

  function crearPanelConsulta() {
    if (_panelCreado && document.getElementById('panel-consulta-stock')) return;
    _panelCreado = true;

    let mainContainer = document.querySelector('main') || document.querySelector('#main-content') || document.querySelector('.content-area');
    if (!mainContainer) {
      const aside = document.querySelector('aside');
      if (aside && aside.nextElementSibling) {
        mainContainer = aside.nextElementSibling;
      } else {
        mainContainer = document.body;
      }
    }

    const panel = document.createElement('div');
    panel.id = 'panel-consulta-stock';
    panel.className = 'hidden space-y-4 p-4 sm:p-6 w-full';
    panel.innerHTML = `
      <div class="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-slate-200">
        <div>
          <div class="flex items-center gap-2">
            <span class="px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[11px] font-bold uppercase tracking-wide">Spring ERP en Vivo</span>
            <h2 class="text-lg font-bold text-slate-900">Consulta de Stock y Precio en Tiempo Real</h2>
          </div>
          <p class="text-xs text-slate-500 mt-0.5">Stock multialmacen, lotes, protegido, comprometidos, pendientes, ventas por cliente y tarifario por canal.</p>
        </div>
      </div>

      <div class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
        <div class="flex flex-wrap gap-2 items-center">
          <div class="relative flex-1 min-w-[260px]">
            <input id="cs-input-busqueda" type="text" autocomplete="off"
              placeholder="Buscar por codigo de repuesto o descripcion (ej. H4292140604A0, 3501G1020, FILTRO)..."
              class="w-full px-3.5 py-2.5 rounded-lg border border-slate-300 text-sm font-medium text-slate-900 focus:outline-none focus:ring-2 focus:ring-sky-500" />
            <div id="cs-sugerencias" class="hidden absolute left-0 right-0 top-full mt-1 bg-white border border-slate-200 rounded-xl shadow-xl z-50 max-h-80 overflow-y-auto divide-y divide-slate-100"></div>
          </div>
          <button type="button" id="cs-btn-buscar" class="px-4 py-2.5 rounded-lg bg-brand-teal hover:opacity-95 text-white text-xs font-semibold">
            Consultar Live
          </button>
        </div>
        <div id="cs-banner-estado" class="hidden mt-2 text-xs text-sky-700 font-medium"></div>
      </div>

      <div id="cs-contenido" class="space-y-4">
        <div id="cs-ficha-cabecera" class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm"></div>

        <div class="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
          <div id="cs-tabs-bar" class="flex flex-wrap gap-1 px-3 pt-3 border-b border-slate-200 bg-slate-50">
            <button type="button" data-cs-tab="almacenes" class="cs-tab-btn px-3.5 py-2 rounded-t-lg text-xs font-semibold border-b-2">Detalle x Almacen</button>
            <button type="button" data-cs-tab="transferencias" class="cs-tab-btn px-3.5 py-2 rounded-t-lg text-xs font-semibold border-b-2">Transito Almacenes</button>
            <button type="button" data-cs-tab="ventas" class="cs-tab-btn px-3.5 py-2 rounded-t-lg text-xs font-semibold border-b-2">Consulta x Cliente</button>
            <button type="button" data-cs-tab="precios" class="cs-tab-btn px-3.5 py-2 rounded-t-lg text-xs font-semibold border-b-2">Valor de Venta</button>
            <button type="button" data-cs-tab="oc" class="cs-tab-btn px-3.5 py-2 rounded-t-lg text-xs font-semibold border-b-2">Items en OC</button>
            <button type="button" data-cs-tab="comprometidos" class="cs-tab-btn px-3.5 py-2 rounded-t-lg text-xs font-semibold border-b-2">Comprometidos</button>
            <button type="button" data-cs-tab="alternativos" class="cs-tab-btn px-3.5 py-2 rounded-t-lg text-xs font-semibold border-b-2">Alternativos</button>
          </div>
          <div id="cs-tab-body" class="p-4"></div>
        </div>
      </div>
    `;
    mainContainer.appendChild(panel);

    const inp = document.getElementById('cs-input-busqueda');
    const sugBox = document.getElementById('cs-sugerencias');

    inp.addEventListener('input', () => {
      clearTimeout(_debounceTimer);
      const q = inp.value.trim();
      if (q.length < 2) {
        sugBox.classList.add('hidden');
        return;
      }
      _debounceTimer = setTimeout(() => buscarSugerencias(q), 250);
    });

    inp.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        sugBox.classList.add('hidden');
        const q = inp.value.trim();
        if (q) consultarCodigoDirecto(q);
      }
    });

    document.getElementById('cs-btn-buscar').addEventListener('click', () => {
      sugBox.classList.add('hidden');
      const q = inp.value.trim();
      if (q) consultarCodigoDirecto(q);
    });

    document.addEventListener('click', (e) => {
      if (!sugBox.contains(e.target) && e.target !== inp) {
        sugBox.classList.add('hidden');
      }
    });

    document.querySelectorAll('.cs-tab-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        _tabActiva = btn.getAttribute('data-cs-tab');
        seleccionarYRenderizarTab();
      });
    });

    renderizarCabecera();
    seleccionarYRenderizarTab();
  }

  function setBannerEstado(msg, esError) {
    const el = document.getElementById('cs-banner-estado');
    if (!el) return;
    if (!msg) {
      el.classList.add('hidden');
      el.textContent = '';
      return;
    }
    el.className = 'mt-2 text-xs font-medium ' + (esError ? 'text-rose-600' : 'text-sky-700');
    el.textContent = msg;
    el.classList.remove('hidden');
  }

  async function buscarSugerencias(q) {
    const sugBox = document.getElementById('cs-sugerencias');
    if (!sugBox) return;
    try {
      const res = await fetch('/api/consulta-item/buscar?q=' + encodeURIComponent(q) + '&limit=20');
      if (!res.ok) return;
      const data = await res.json();
      const items = data.items || [];
      if (!items.length) {
        sugBox.innerHTML = '<div class="px-3.5 py-3 text-xs text-slate-500">Sin coincidencias en Spring ERP.</div>';
        sugBox.classList.remove('hidden');
        return;
      }
      sugBox.innerHTML = items.map(it => `
        <button type="button" data-cod="${esc(it.codigo)}"
          class="cs-sug-item w-full text-left px-3.5 py-2.5 hover:bg-slate-100 flex items-center justify-between gap-3">
          <div class="min-w-0">
            <div class="text-xs font-bold text-slate-900 font-mono">${esc(it.codigo)} <span class="font-sans font-normal text-slate-500">(${esc(it.unidad)})</span></div>
            <div class="text-xs text-slate-600 truncate">${esc(it.descripcion)}</div>
          </div>
          <div class="shrink-0 text-right">
            <div class="text-xs font-bold ${it.stock_disponible > 0 ? 'text-emerald-700' : 'text-rose-700'}">Disp: ${fmtNum(it.stock_disponible, 0)}</div>
            <div class="text-[11px] text-slate-500">Base: ${fmtUsd(it.precio_base)}</div>
          </div>
        </button>
      `).join('');
      sugBox.classList.remove('hidden');

      sugBox.querySelectorAll('.cs-sug-item').forEach(b => {
        b.addEventListener('click', () => {
          const cod = b.getAttribute('data-cod');
          document.getElementById('cs-input-busqueda').value = cod;
          sugBox.classList.add('hidden');
          cargarResumenItem(cod, false);
        });
      });
    } catch (_) {}
  }

  async function consultarCodigoDirecto(q) {
    const ok = await cargarResumenItem(q, true);
    if (!ok) buscarSugerencias(q);
  }

  async function cargarResumenItem(codigo, silenciosoSi404) {
    const t0 = performance.now();
    setBannerEstado('Consultando stock en tiempo real para ' + codigo + '...', false);
    try {
      const res = await fetch('/api/consulta-item/resumen/' + encodeURIComponent(codigo.trim()));
      if (res.status === 404 && silenciosoSi404) {
        setBannerEstado('Selecciona un repuesto de la lista de coincidencias.', false);
        return false;
      }
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || 'Error al consultar Spring ERP');
      }
      _resumenActual = await res.json();
      _tabsCache = {};
      _filtroCliente = '';
      const ms = Math.round(performance.now() - t0);
      setBannerEstado(`Actualizado en ${ms} ms desde Spring ERP.`, false);
      renderizarCabecera();
      await seleccionarYRenderizarTab();
      return true;
    } catch (e) {
      setBannerEstado('Error: ' + e.message, true);
      return false;
    }
  }

  function renderizarCabecera() {
    const el = document.getElementById('cs-ficha-cabecera');
    if (!el) return;

    if (!_resumenActual) {
      el.innerHTML = `
        <div class="flex flex-wrap items-start justify-between gap-4 pb-3 border-b border-slate-200">
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <span class="px-2.5 py-1 rounded-lg bg-slate-200 text-slate-600 font-mono text-sm font-bold">CODIGO REPUESTO</span>
              <span class="px-2 py-0.5 rounded bg-slate-100 text-slate-500 text-xs font-semibold">UND</span>
              <span class="px-2 py-0.5 rounded bg-slate-100 text-slate-500 text-xs font-semibold">LINEA / FAMILIA</span>
            </div>
            <h3 class="text-base font-bold text-slate-400 mt-1.5">Ingresa un codigo o descripcion en el buscador para consultar Spring ERP en vivo</h3>
            <div class="text-xs text-slate-400 mt-0.5">Tipo: - | Ult. act. precio: -</div>
          </div>
          <button type="button" disabled class="px-3 py-1.5 rounded-lg border border-slate-200 bg-slate-100 text-xs font-semibold text-slate-400 cursor-not-allowed">
            Actualizar ahora
          </button>
        </div>

        <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 mt-3">
          <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div class="text-[11px] font-semibold uppercase text-slate-500">Disponible Total</div>
            <div class="text-xl font-bold mt-0.5 text-slate-400">-</div>
            <div class="text-[11px] text-slate-400">Fisico: - | Prot: -</div>
          </div>
          <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div class="text-[11px] font-semibold uppercase text-slate-500">Comprometido</div>
            <div class="text-xl font-bold mt-0.5 text-slate-400">-</div>
            <div class="text-[11px] text-slate-400">Pendientes: -</div>
          </div>
          <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div class="text-[11px] font-semibold uppercase text-slate-500">En Transito (OC)</div>
            <div class="text-xl font-bold mt-0.5 text-slate-400">-</div>
            <div class="text-[11px] text-slate-400">En Requisicion: -</div>
          </div>
          <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div class="text-[11px] font-semibold uppercase text-slate-500">Valor Venta Base</div>
            <div class="text-xl font-bold mt-0.5 text-slate-400">-</div>
            <div class="text-[11px] text-slate-400">P. Venta Min: -</div>
          </div>
          <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div class="text-[11px] font-semibold uppercase text-slate-500">Costo Prom. USD</div>
            <div class="text-xl font-bold mt-0.5 text-slate-400">-</div>
            <div class="text-[11px] text-slate-400">Margen base: -</div>
          </div>
          <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <div class="text-[11px] font-semibold uppercase text-slate-500">Ult. Precio Vendido</div>
            <div class="text-xl font-bold mt-0.5 text-slate-400">-</div>
            <div class="text-[11px] text-slate-400">Fecha: -</div>
          </div>
        </div>
      `;
      return;
    }

    const f = _resumenActual.ficha;
    const mgHtml = f.margen_base_pct !== null
      ? `<span class="text-xs font-bold ${f.margen_base_pct >= 38 ? 'text-emerald-700' : 'text-amber-700'}">Margen base: ${fmtNum(f.margen_base_pct, 1)}%</span>`
      : '<span class="text-xs text-slate-500">Costo prom: N/D</span>';

    el.innerHTML = `
      <div class="flex flex-wrap items-start justify-between gap-4 pb-3 border-b border-slate-200">
        <div>
          <div class="flex flex-wrap items-center gap-2">
            <span class="px-2.5 py-1 rounded-lg bg-slate-900 text-white font-mono text-sm font-bold">${esc(f.codigo)}</span>
            <span class="px-2 py-0.5 rounded bg-slate-100 text-slate-700 text-xs font-semibold">${esc(f.unidad)}</span>
            <span class="px-2 py-0.5 rounded bg-sky-100 text-sky-800 text-xs font-semibold">${esc(f.linea)}</span>
            ${f.familia ? `<span class="text-xs text-slate-500">${esc(f.familia)}</span>` : ''}
          </div>
          <h3 class="text-base font-bold text-slate-900 mt-1.5">${esc(f.descripcion)}</h3>
          <div class="text-xs text-slate-500 mt-0.5">
            ${f.codigo_interno ? `Cod. Interno: <strong>${esc(f.codigo_interno)}</strong> | ` : ''}
            ${f.numero_parte ? `Nro Parte: <strong>${esc(f.numero_parte)}</strong> | ` : ''}
            Tipo: <strong>${esc(f.tipo_item || '-')}</strong>
            ${f.fecha_precio ? ` | Ult. act. precio: <strong>${esc(f.fecha_precio)}</strong>` : ''}
          </div>
        </div>
        <button type="button" id="cs-btn-refrescar" class="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-100 text-xs font-semibold text-slate-700">
          Actualizar ahora
        </button>
      </div>

      <div class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 mt-3">
        <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <div class="text-[11px] font-semibold uppercase text-slate-500">Disponible Total</div>
          <div class="text-xl font-bold mt-0.5 ${f.total_disponible > 0 ? 'text-emerald-700' : 'text-rose-700'}">${fmtNum(f.total_disponible, 2)}</div>
          <div class="text-[11px] text-slate-500">Fisico: ${fmtNum(f.total_stock_actual, 2)} | Prot: ${fmtNum(f.total_protegido, 2)}</div>
        </div>
        <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <div class="text-[11px] font-semibold uppercase text-slate-500">Comprometido</div>
          <div class="text-xl font-bold mt-0.5 ${f.total_comprometido > 0 ? 'text-amber-700' : 'text-slate-700'}">${fmtNum(f.total_comprometido, 2)}</div>
          <div class="text-[11px] text-slate-500">Pendientes: ${fmtNum(f.total_pendientes, 2)}</div>
        </div>
        <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <div class="text-[11px] font-semibold uppercase text-slate-500">En Transito (OC / Alm)</div>
          <div class="text-xl font-bold mt-0.5 text-sky-700">${fmtNum(f.total_en_oc, 2)} <span class="text-xs font-semibold text-indigo-700">/ Tr: ${fmtNum(f.total_en_transito_alm || 0, 2)}</span></div>
          <div class="text-[11px] text-slate-500">En Requisicion: ${fmtNum(f.total_requisicion, 2)}</div>
        </div>
        <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <div class="text-[11px] font-semibold uppercase text-slate-500">Valor Venta Base</div>
          <div class="text-xl font-bold mt-0.5 text-slate-900">${fmtUsd(f.precio_base)}</div>
          <div class="text-[11px] text-slate-500">P. Venta Min: ${fmtUsd(f.precio_venta)}</div>
        </div>
        <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <div class="text-[11px] font-semibold uppercase text-slate-500">Costo Prom. USD</div>
          <div class="text-xl font-bold mt-0.5 text-slate-900">${f.costo_prom_usd > 0 ? fmtUsd(f.costo_prom_usd) : 'N/D'}</div>
          <div class="mt-0.5">${mgHtml}</div>
        </div>
        <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
          <div class="text-[11px] font-semibold uppercase text-slate-500">Ult. Precio Vendido</div>
          <div class="text-xl font-bold mt-0.5 text-emerald-700">${f.ultimo_precio_vendido > 0 ? fmtUsd(f.ultimo_precio_vendido) : 'Sin ventas'}</div>
          <div class="text-[11px] text-slate-500">${f.ultima_fecha_venta ? 'Fecha: ' + esc(f.ultima_fecha_venta) : '-'}</div>
        </div>
      </div>
    `;

    document.getElementById('cs-btn-refrescar').addEventListener('click', () => {
      cargarResumenItem(f.codigo, false);
    });
  }

  function actualizarBotonesTabs() {
    document.querySelectorAll('.cs-tab-btn').forEach(btn => {
      const k = btn.getAttribute('data-cs-tab');
      let countTxt = '';
      if (_resumenActual) {
        if (k === 'almacenes') countTxt = ` (${_resumenActual.almacenes.length})`;
        else if (Array.isArray(_tabsCache[k])) countTxt = ` (${_tabsCache[k].length})`;
      }
      btn.textContent = TAB_LABELS[k] + countTxt;
      if (k === _tabActiva) {
        btn.className = 'cs-tab-btn px-3.5 py-2 rounded-t-lg text-xs font-bold border-b-2 border-sky-500 bg-white text-sky-700';
      } else {
        btn.className = 'cs-tab-btn px-3.5 py-2 rounded-t-lg text-xs font-semibold border-b-2 border-transparent text-slate-600 hover:text-slate-900';
      }
    });
  }

  async function seleccionarYRenderizarTab() {
    actualizarBotonesTabs();
    const body = document.getElementById('cs-tab-body');
    if (!body) return;

    if (!_resumenActual) {
      renderTabVacia(body, _tabActiva);
      return;
    }

    if (_tabActiva === 'almacenes') {
      renderTabAlmacenes(body, _resumenActual.almacenes);
      return;
    }

    if (!Array.isArray(_tabsCache[_tabActiva])) {
      _cargandoTab = true;
      body.innerHTML = `<div class="py-8 text-center text-xs text-slate-500">Cargando ${esc(TAB_LABELS[_tabActiva])} desde Spring ERP...</div>`;
      try {
        const cod = _resumenActual.ficha.codigo;
        const res = await fetch(`/api/consulta-item/tab/${encodeURIComponent(_tabActiva)}/${encodeURIComponent(cod)}`);
        if (!res.ok) throw new Error('Error consultando pestana');
        const data = await res.json();
        _tabsCache[_tabActiva] = data.rows || [];
      } catch (e) {
        body.innerHTML = `<div class="py-8 text-center text-xs text-rose-600">Error: ${esc(e.message)}</div>`;
        _cargandoTab = false;
        return;
      }
      _cargandoTab = false;
      actualizarBotonesTabs();
    }

    const rows = _tabsCache[_tabActiva] || [];
    if (_tabActiva === 'ventas') renderTabVentas(body, rows);
    else if (_tabActiva === 'transferencias') renderTabTransferencias(body, rows);
    else if (_tabActiva === 'precios') renderTabPrecios(body, rows);
    else if (_tabActiva === 'oc') renderTabOC(body, rows);
    else if (_tabActiva === 'comprometidos') renderTabComprometidos(body, rows);
    else if (_tabActiva === 'alternativos') renderTabAlternativos(body, rows);
  }

  function renderTabVacia(body, tab) {
    const schemas = {
      almacenes: ['Almacen', 'Descripcion / Lote', 'Stock Actual', 'Stock Protegido', 'Disponibles', 'Comprometidos', 'Pendientes', 'En Requisicion', 'En Camino (Llegada)', 'Vta / Costo'],
      transferencias: ['Etapa', 'Transferencia / RQ', 'Guia', 'Fecha', 'Origen', 'Destino', 'Enviado', 'Recibido', 'En Camino', 'Observacion'],
      ventas: ['Documento', 'Fecha', 'Monto Doc USD', 'Cantidad', 'Precio Unit. USD', 'Total Linea USD', 'Cliente'],
      precios: ['Codigo', 'Canal de Distribucion', 'Moneda', 'Precio Base', 'Precio Venta Min.', 'Margen vs Costo'],
      oc: ['Nro Orden', 'Emision', 'F. Prometida', 'Almacen', 'Pedida', 'Recibida', 'Pendiente', 'P. Unit.', 'Estado'],
      comprometidos: ['Pedido', 'Fecha', 'Almacen', 'Cliente', 'Cantidad', 'Comprometida', 'Por Atender', 'P. Base', 'Estado'],
      alternativos: ['Codigo Alternativo', 'Descripcion', 'Unidad', 'Stock Fisico', 'Disponible', 'Precio Base'],
    };
    const cols = schemas[tab] || schemas.almacenes;
    body.innerHTML = `
      <div class="overflow-x-auto">
        <table class="w-full text-left border-collapse">
          <thead class="bg-slate-900 text-white text-[11px] uppercase">
            <tr>${cols.map(c => `<th class="px-3 py-2">${esc(c)}</th>`).join('')}</tr>
          </thead>
          <tbody>
            <tr>
              <td colspan="${cols.length}" class="px-4 py-8 text-center text-xs text-slate-400">
                Sin consulta activa. Busca un repuesto arriba para ver ${esc(TAB_LABELS[tab])}.
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    `;
  }

  function renderTabAlmacenes(body, lista) {
    const alms = (lista || []).filter(a => !_soloConStock || a.stock_actual > 0 || a.stock_comprometido > 0 || a.pendientes > 0 || a.en_requisicion > 0 || (a.en_transito_llegada || 0) > 0);
    let rowsHtml = '';
    if (!alms.length) {
      rowsHtml = '<tr><td colspan="10" class="px-4 py-6 text-center text-xs text-slate-500">Sin stock registrado en almacenes.</td></tr>';
    } else {
      alms.forEach(a => {
        const trLleg = Number(a.en_transito_llegada || 0);
        rowsHtml += `
          <tr class="bg-slate-100 font-semibold border-t border-slate-200 text-xs">
            <td class="px-3 py-2 font-mono text-slate-900">${esc(a.almacen)}</td>
            <td class="px-3 py-2 text-slate-900">${esc(a.descripcion)} <span class="text-[11px] text-slate-500">(${esc(a.region)})</span></td>
            <td class="px-3 py-2 text-right text-slate-900">${fmtNum(a.stock_actual, 2)}</td>
            <td class="px-3 py-2 text-right ${a.stock_protegido > 0 ? 'text-sky-700' : 'text-slate-500'}">${fmtNum(a.stock_protegido, 2)}</td>
            <td class="px-3 py-2 text-right ${a.stock_disponible > 0 ? 'text-emerald-700' : 'text-rose-700'}">${fmtNum(a.stock_disponible, 2)}</td>
            <td class="px-3 py-2 text-right ${a.stock_comprometido > 0 ? 'text-amber-700' : 'text-slate-500'}">${fmtNum(a.stock_comprometido, 2)}</td>
            <td class="px-3 py-2 text-right ${a.pendientes > 0 ? 'text-sky-700' : 'text-slate-500'}">${fmtNum(a.pendientes, 2)}</td>
            <td class="px-3 py-2 text-right ${a.en_requisicion > 0 ? 'text-purple-700' : 'text-slate-500'}">${fmtNum(a.en_requisicion, 2)}</td>
            <td class="px-3 py-2 text-right ${trLleg > 0 ? 'text-indigo-700 font-bold' : 'text-slate-400'}">${fmtNum(trLleg, 2)}</td>
            <td class="px-3 py-2 text-center">${a.venta_flag ? '<span class="px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[10px] font-bold">VTA</span>' : '-'}</td>
          </tr>
        `;
        if (_verLotes && a.lotes && a.lotes.length) {
          a.lotes.forEach(l => {
            rowsHtml += `
              <tr class="border-t border-slate-100 text-xs">
                <td class="px-3 py-1.5 pl-6 text-slate-500 font-mono">Cond. ${esc(l.condicion)}</td>
                <td class="px-3 py-1.5 text-slate-600 font-mono">Lote: ${esc(l.lote || 'PRINCIPAL')} <span class="text-[11px] text-slate-400">(${esc(l.fecha_ingreso || '-')})</span></td>
                <td class="px-3 py-1.5 text-right text-slate-700">${fmtNum(l.stock_actual, 2)}</td>
                <td class="px-3 py-1.5 text-right text-slate-400">0.00</td>
                <td class="px-3 py-1.5 text-right ${l.stock_disponible > 0 ? 'text-emerald-700' : 'text-rose-700'}">${fmtNum(l.stock_disponible, 2)}</td>
                <td class="px-3 py-1.5 text-right ${l.stock_comprometido > 0 ? 'text-amber-700' : 'text-slate-500'}">${fmtNum(l.stock_comprometido, 2)}</td>
                <td class="px-3 py-1.5 text-right text-slate-400">-</td>
                <td class="px-3 py-1.5 text-right text-slate-400">-</td>
                <td class="px-3 py-1.5 text-right text-slate-400">-</td>
                <td class="px-3 py-1.5 text-right text-slate-500">${l.costo_usd > 0 ? fmtUsd(l.costo_usd) : '-'}</td>
              </tr>
            `;
          });
        }
      });
    }

    body.innerHTML = `
      <div class="flex flex-wrap items-center gap-4 mb-3 text-xs text-slate-700">
        <label class="inline-flex items-center gap-1.5 cursor-pointer">
          <input type="checkbox" id="cs-chk-lotes" ${_verLotes ? 'checked' : ''} />
          <span>Ver detalle x lotes</span>
        </label>
        <label class="inline-flex items-center gap-1.5 cursor-pointer">
          <input type="checkbox" id="cs-chk-solo-stock" ${_soloConStock ? 'checked' : ''} />
          <span>Solo almacenes con movimiento/stock</span>
        </label>
      </div>
      <div class="overflow-x-auto">
        <table class="w-full text-left border-collapse">
          <thead class="bg-slate-900 text-white text-[11px] uppercase">
            <tr>
              <th class="px-3 py-2">Almacen</th>
              <th class="px-3 py-2">Descripcion / Lote</th>
              <th class="px-3 py-2 text-right">Stock Actual</th>
              <th class="px-3 py-2 text-right">Stock Protegido</th>
              <th class="px-3 py-2 text-right">Disponibles</th>
              <th class="px-3 py-2 text-right">Comprometidos</th>
              <th class="px-3 py-2 text-right">Pendientes</th>
              <th class="px-3 py-2 text-right">En Requisicion</th>
              <th class="px-3 py-2 text-right">En Camino</th>
              <th class="px-3 py-2 text-center">Vta / Costo</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    `;

    document.getElementById('cs-chk-lotes').addEventListener('change', (e) => {
      _verLotes = e.target.checked;
      renderTabAlmacenes(body, lista);
    });
    document.getElementById('cs-chk-solo-stock').addEventListener('change', (e) => {
      _soloConStock = e.target.checked;
      renderTabAlmacenes(body, lista);
    });
  }

  function renderTabVentas(body, allRows) {
    const q = _filtroCliente.trim().toLowerCase();
    const lista = (allRows || []).filter(v =>
      !q || (v.cliente || '').toLowerCase().includes(q) || (v.ruc || '').includes(q) || (v.documento || '').toLowerCase().includes(q)
    );
    const preciosPos = lista.filter(v => v.tipo !== 'NC' && v.precio_unit_usd > 0).map(v => v.precio_unit_usd);
    const pMin = preciosPos.length ? Math.min(...preciosPos) : 0;
    const pMax = preciosPos.length ? Math.max(...preciosPos) : 0;

    const rowsHtml = lista.length
      ? lista.map(v => `
          <tr class="border-t border-slate-100 text-xs hover:bg-slate-50">
            <td class="px-3 py-2 font-mono font-semibold ${v.tipo === 'NC' ? 'text-rose-700' : 'text-slate-900'}">${esc(v.documento)}</td>
            <td class="px-3 py-2 text-slate-700">${esc(v.fecha)}</td>
            <td class="px-3 py-2 text-right text-slate-600">${fmtUsd(v.monto_doc_usd)}</td>
            <td class="px-3 py-2 text-right font-semibold text-slate-900">${fmtNum(v.cantidad, 2)}</td>
            <td class="px-3 py-2 text-right font-bold text-emerald-700">${fmtUsd(v.precio_unit_usd)}</td>
            <td class="px-3 py-2 text-right font-semibold text-slate-900">${fmtUsd(v.total_linea_usd)}</td>
            <td class="px-3 py-2 text-slate-900">
              <div class="font-medium">${esc(v.cliente)}</div>
              ${v.ruc ? `<div class="text-[11px] text-slate-500">RUC: ${esc(v.ruc)}</div>` : ''}
            </td>
          </tr>
        `).join('')
      : '<tr><td colspan="7" class="px-4 py-6 text-center text-xs text-slate-500">Sin historial de ventas para este filtro.</td></tr>';

    body.innerHTML = `
      <div class="flex flex-wrap items-center justify-between gap-3 mb-3">
        <input id="cs-filtro-cli" type="text" value="${esc(_filtroCliente)}"
          placeholder="Filtrar por cliente, RUC o comprobante..."
          class="w-full sm:w-80 px-3 py-1.5 rounded-lg border border-slate-300 text-xs" />
        <div class="flex flex-wrap gap-3 text-xs text-slate-600">
          <span>Registros: <strong>${lista.length}</strong></span>
          ${preciosPos.length ? `<span>P. Min: <strong>${fmtUsd(pMin)}</strong> | P. Max: <strong>${fmtUsd(pMax)}</strong></span>` : ''}
        </div>
      </div>
      <div class="overflow-x-auto">
        <table class="w-full text-left border-collapse">
          <thead class="bg-slate-900 text-white text-[11px] uppercase">
            <tr>
              <th class="px-3 py-2">Documento</th>
              <th class="px-3 py-2">Fecha</th>
              <th class="px-3 py-2 text-right">Monto Doc USD</th>
              <th class="px-3 py-2 text-right">Cantidad</th>
              <th class="px-3 py-2 text-right">Precio Unit. USD</th>
              <th class="px-3 py-2 text-right">Total Linea USD</th>
              <th class="px-3 py-2">Cliente</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    `;

    const inpCli = document.getElementById('cs-filtro-cli');
    inpCli.addEventListener('input', (e) => {
      _filtroCliente = e.target.value;
      renderTabVentas(body, allRows);
      const nextInp = document.getElementById('cs-filtro-cli');
      if (nextInp) {
        nextInp.focus();
        nextInp.setSelectionRange(nextInp.value.length, nextInp.value.length);
      }
    });
  }

  function renderTabPrecios(body, lista) {
    const f = _resumenActual.ficha;
    const rowsHtml = (lista || []).map(v => {
      const mg = (v.precio_base > 0 && f.costo_prom_usd > 0)
        ? (((v.precio_base - f.costo_prom_usd) / v.precio_base) * 100).toFixed(1) + '%'
        : 'N/D';
      return `
        <tr class="border-t border-slate-100 text-xs hover:bg-slate-50">
          <td class="px-3 py-2 font-mono font-bold text-slate-900">${esc(v.codigo)}</td>
          <td class="px-3 py-2 font-medium text-slate-900">${esc(v.canal)}</td>
          <td class="px-3 py-2 text-slate-600">${esc(v.moneda)}</td>
          <td class="px-3 py-2 text-right font-bold text-slate-900">${fmtUsd(v.precio_base)}</td>
          <td class="px-3 py-2 text-right text-slate-700">${fmtUsd(v.precio_venta)}</td>
          <td class="px-3 py-2 text-right font-semibold text-emerald-700">${mg}</td>
        </tr>
      `;
    }).join('');

    body.innerHTML = `
      <div class="overflow-x-auto">
        <table class="w-full text-left border-collapse">
          <thead class="bg-slate-900 text-white text-[11px] uppercase">
            <tr>
              <th class="px-3 py-2">Codigo</th>
              <th class="px-3 py-2">Canal de Distribucion</th>
              <th class="px-3 py-2">Moneda</th>
              <th class="px-3 py-2 text-right">Precio Base</th>
              <th class="px-3 py-2 text-right">Precio Venta Min.</th>
              <th class="px-3 py-2 text-right">Margen vs Costo</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    `;
  }

  function renderTabOC(body, lista) {
    const rowsHtml = (lista || []).length
      ? lista.map(o => `
          <tr class="border-t border-slate-100 text-xs hover:bg-slate-50">
            <td class="px-3 py-2 font-mono font-bold text-slate-900">${esc(o.numero_orden)}</td>
            <td class="px-3 py-2 text-slate-700">${esc(o.fecha_emision)}</td>
            <td class="px-3 py-2 font-semibold text-sky-700">${esc(o.fecha_prometida || '-')}</td>
            <td class="px-3 py-2 text-slate-700">${esc(o.almacen)}</td>
            <td class="px-3 py-2 text-right text-slate-900">${fmtNum(o.cantidad_pedida, 2)}</td>
            <td class="px-3 py-2 text-right text-slate-600">${fmtNum(o.cantidad_recibida, 2)}</td>
            <td class="px-3 py-2 text-right font-bold ${o.pendiente > 0 ? 'text-amber-700' : 'text-emerald-700'}">${fmtNum(o.pendiente, 2)}</td>
            <td class="px-3 py-2 text-right text-slate-900">${fmtUsd(o.precio_unitario)}</td>
            <td class="px-3 py-2 text-center"><span class="px-2 py-0.5 rounded bg-slate-100 text-slate-700 text-[11px] font-semibold">${esc(o.estado)}</span></td>
          </tr>
        `).join('')
      : '<tr><td colspan="9" class="px-4 py-6 text-center text-xs text-slate-500">Sin ordenes de compra registradas para este repuesto.</td></tr>';

    body.innerHTML = `
      <div class="overflow-x-auto">
        <table class="w-full text-left border-collapse">
          <thead class="bg-slate-900 text-white text-[11px] uppercase">
            <tr>
              <th class="px-3 py-2">Nro Orden</th>
              <th class="px-3 py-2">Emision</th>
              <th class="px-3 py-2">F. Prometida</th>
              <th class="px-3 py-2">Almacen</th>
              <th class="px-3 py-2 text-right">Pedida</th>
              <th class="px-3 py-2 text-right">Recibida</th>
              <th class="px-3 py-2 text-right">Pendiente</th>
              <th class="px-3 py-2 text-right">P. Unit.</th>
              <th class="px-3 py-2 text-center">Estado</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    `;
  }

  function renderTabComprometidos(body, lista) {
    const rowsHtml = (lista || []).length
      ? lista.map(p => `
          <tr class="border-t border-slate-100 text-xs hover:bg-slate-50">
            <td class="px-3 py-2 font-mono font-bold text-slate-900">${esc(p.tipo)} #${esc(p.numero)}</td>
            <td class="px-3 py-2 text-slate-700">${esc(p.fecha)}</td>
            <td class="px-3 py-2 font-mono text-slate-600">${esc(p.almacen || '-')}</td>
            <td class="px-3 py-2 text-slate-900">${esc(p.cliente)}</td>
            <td class="px-3 py-2 text-right text-slate-900">${fmtNum(p.cantidad, 2)}</td>
            <td class="px-3 py-2 text-right font-bold text-amber-700">${fmtNum(p.comprometida, 2)}</td>
            <td class="px-3 py-2 text-right text-slate-700">${fmtNum(p.por_atender, 2)}</td>
            <td class="px-3 py-2 text-right text-slate-900">${fmtUsd(p.precio_base)}</td>
            <td class="px-3 py-2 text-center"><span class="px-2 py-0.5 rounded bg-amber-100 text-amber-800 text-[11px] font-semibold">${esc(p.estado)}</span></td>
          </tr>
        `).join('')
      : '<tr><td colspan="9" class="px-4 py-6 text-center text-xs text-slate-500">Sin pedidos comprometidos activos para este repuesto.</td></tr>';

    body.innerHTML = `
      <div class="overflow-x-auto">
        <table class="w-full text-left border-collapse">
          <thead class="bg-slate-900 text-white text-[11px] uppercase">
            <tr>
              <th class="px-3 py-2">Pedido</th>
              <th class="px-3 py-2">Fecha</th>
              <th class="px-3 py-2">Almacen</th>
              <th class="px-3 py-2">Cliente</th>
              <th class="px-3 py-2 text-right">Cantidad</th>
              <th class="px-3 py-2 text-right">Comprometida</th>
              <th class="px-3 py-2 text-right">Por Atender</th>
              <th class="px-3 py-2 text-right">P. Base</th>
              <th class="px-3 py-2 text-center">Estado</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    `;
  }

  function renderTabAlternativos(body, lista) {
    const rowsHtml = (lista || []).length
      ? lista.map(a => `
          <tr class="border-t border-slate-100 text-xs hover:bg-slate-50">
            <td class="px-3 py-2">
              <button type="button" data-alt-cod="${esc(a.codigo)}" class="cs-alt-link font-mono font-bold text-sky-700 hover:underline">${esc(a.codigo)}</button>
            </td>
            <td class="px-3 py-2 text-slate-900">${esc(a.descripcion)}</td>
            <td class="px-3 py-2 text-slate-600">${esc(a.unidad)}</td>
            <td class="px-3 py-2 text-right text-slate-700">${fmtNum(a.stock_actual, 2)}</td>
            <td class="px-3 py-2 text-right font-bold ${a.stock_disponible > 0 ? 'text-emerald-700' : 'text-rose-700'}">${fmtNum(a.stock_disponible, 2)}</td>
            <td class="px-3 py-2 text-right font-semibold text-slate-900">${fmtUsd(a.precio_base)}</td>
          </tr>
        `).join('')
      : '<tr><td colspan="6" class="px-4 py-6 text-center text-xs text-slate-500">Este repuesto no tiene codigos alternativos vinculados en Spring ERP.</td></tr>';

    body.innerHTML = `
      <div class="overflow-x-auto">
        <table class="w-full text-left border-collapse">
          <thead class="bg-slate-900 text-white text-[11px] uppercase">
            <tr>
              <th class="px-3 py-2">Codigo Alternativo</th>
              <th class="px-3 py-2">Descripcion</th>
              <th class="px-3 py-2">Unidad</th>
              <th class="px-3 py-2 text-right">Stock Fisico</th>
              <th class="px-3 py-2 text-right">Disponible</th>
              <th class="px-3 py-2 text-right">Precio Base</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    `;

    body.querySelectorAll('.cs-alt-link').forEach(btn => {
      btn.addEventListener('click', () => {
        const cod = btn.getAttribute('data-alt-cod');
        document.getElementById('cs-input-busqueda').value = cod;
        _tabActiva = 'almacenes';
        cargarResumenItem(cod, false);
      });
    });
  }

  function renderTabTransferencias(body, lista) {
    const rowsHtml = (lista || []).length
      ? lista.map(t => {
          const enCamino = Number(t.en_camino || 0);
          const esRQ = String(t.tipo_doc || '') === 'RQ';
          const badgeCls = esRQ
            ? 'bg-purple-100 text-purple-800 border-purple-200'
            : (enCamino > 0 ? 'bg-sky-100 text-sky-800 border-sky-200' : 'bg-emerald-100 text-emerald-800 border-emerald-200');
          return `
            <tr class="border-t border-slate-100 text-xs hover:bg-slate-50">
              <td class="px-3 py-2 whitespace-nowrap"><span class="px-2 py-0.5 rounded border text-[10px] font-bold ${badgeCls}">${esc(t.etapa)}</span></td>
              <td class="px-3 py-2 whitespace-nowrap">
                <button type="button" data-tr-doc="${esc(t.tipo_doc)}|${esc(t.numero)}" class="cs-tr-doc-btn font-mono font-bold text-brand-dark hover:text-brand-teal hover:underline">${esc(t.documento)}</button>
                ${t.rq_ref && !esRQ ? `<div class="text-[10.5px] font-mono text-indigo-700">${esc(t.rq_ref)}</div>` : ''}
                ${t.ingreso_tii ? `<div class="text-[10px] font-mono text-emerald-700">TII: NT-${esc(t.ingreso_tii)}</div>` : ''}
              </td>
              <td class="px-3 py-2 font-mono text-slate-700 whitespace-nowrap">${esc(t.guia || '-')}</td>
              <td class="px-3 py-2 text-slate-700 whitespace-nowrap">
                <div>${esc(t.fecha)}</div>
                ${enCamino > 0 ? `<div class="text-[10px] ${t.dias > 7 ? 'text-rose-700 font-bold' : 'text-slate-500'}">${t.dias} dia(s)</div>` : ''}
              </td>
              <td class="px-3 py-2 font-mono font-semibold text-slate-800 whitespace-nowrap">${esc(t.origen)}</td>
              <td class="px-3 py-2 font-mono font-bold text-brand-dark whitespace-nowrap">&rarr; ${esc(t.destino)}</td>
              <td class="px-3 py-2 text-right tabular-nums text-slate-700">${fmtNum(t.enviada, 2)}</td>
              <td class="px-3 py-2 text-right tabular-nums ${t.recibida > 0 ? 'text-emerald-700 font-semibold' : 'text-slate-400'}">${fmtNum(t.recibida, 2)}</td>
              <td class="px-3 py-2 text-right tabular-nums font-extrabold ${enCamino > 0 ? 'text-sky-700' : 'text-slate-400'}">${fmtNum(enCamino, 2)}</td>
              <td class="px-3 py-2 text-slate-600 max-w-[240px] truncate" title="${esc(t.comentario)}">${esc(t.comentario || t.usuario || '-')}</td>
            </tr>
          `;
        }).join('')
      : '<tr><td colspan="10" class="px-4 py-6 text-center text-xs text-slate-500">Sin transferencias entre almacenes ni requisiciones activas para este repuesto.</td></tr>';

    body.innerHTML = `
      <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
        <span class="text-xs text-slate-600">Historial en vivo de traslados entre almacenes (TIE / TRA) y requisiciones (RQ) de este codigo.</span>
        <button type="button" id="cs-btn-ir-transito" class="px-2.5 py-1 rounded-lg border border-sky-200 bg-sky-50 hover:bg-brand-teal hover:text-white text-brand-dark text-xs font-bold transition">
          Abrir modulo completo de Transito Almacenes &rarr;
        </button>
      </div>
      <div class="overflow-x-auto">
        <table class="w-full text-left border-collapse">
          <thead class="bg-slate-900 text-white text-[11px] uppercase">
            <tr>
              <th class="px-3 py-2">Etapa</th>
              <th class="px-3 py-2">Transferencia / RQ</th>
              <th class="px-3 py-2">Guia Remision</th>
              <th class="px-3 py-2">Fecha</th>
              <th class="px-3 py-2">Salio de</th>
              <th class="px-3 py-2">Hacia</th>
              <th class="px-3 py-2 text-right">Enviado</th>
              <th class="px-3 py-2 text-right">Recibido</th>
              <th class="px-3 py-2 text-right">En Camino</th>
              <th class="px-3 py-2">Observacion / Usuario</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    `;

    const btnIr = document.getElementById('cs-btn-ir-transito');
    if (btnIr) {
      btnIr.addEventListener('click', () => {
        if (typeof window.abrirModuloTransitoAlmacenes === 'function') {
          window.abrirModuloTransitoAlmacenes(_resumenActual?.ficha?.codigo || '');
        }
      });
    }

    body.querySelectorAll('.cs-tr-doc-btn').forEach(b => {
      b.addEventListener('click', () => {
        const parts = (b.getAttribute('data-tr-doc') || '').split('|');
        if (parts.length === 2 && typeof window.abrirModalDocumentoTransferencia === 'function') {
          window.abrirModalDocumentoTransferencia(parts[0], parts[1]);
        }
      });
    });
  }

  const ROLES_STOCK_LIVE = ['ADMIN_MAESTRO', 'GERENCIA_REPUESTOS', 'JEFE_ABASTECIMIENTO', 'JEFE_COMERCIAL'];

  function _usuarioPuedeVerStockLive(userObj) {
    let u = userObj;
    if (!u) {
      try { u = JSON.parse(localStorage.getItem('tc_auth_user') || 'null'); }
      catch (_) { u = null; }
    }
    if (u && u.permisos && Array.isArray(u.permisos.vistas)) {
      return u.permisos.vistas.includes('consulta_stock');
    }
    const rol = String((u && u.rol) || '').trim().toUpperCase();
    return ROLES_STOCK_LIVE.includes(rol);
  }

  function toggleConsultaStock(mostrar, codigoInicial) {
    if (mostrar && !_usuarioPuedeVerStockLive()) {
      if (typeof window.mostrarToast === 'function') {
        window.mostrarToast('Stock y Precio (Live) exclusivo para Administracion y Gerencia.', 'err');
      }
      return;
    }
    crearPanelConsulta();
    const panel = document.getElementById('panel-consulta-stock');
    const navBtn = document.getElementById('nav-consulta-stock');
    const clsAct = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition bg-brand-teal text-white shadow-sm';
    const clsInact = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800/70 hover:text-white';

    document.querySelectorAll('main > div, #main-content > div, .app-view').forEach(el => {
      if (el !== panel) el.classList.add('hidden');
    });

    if (mostrar) {
      panel.classList.remove('hidden');
      if (navBtn) navBtn.className = clsAct;
      const inp = document.getElementById('cs-input-busqueda');
      if (codigoInicial) {
        inp.value = codigoInicial;
        cargarResumenItem(codigoInicial, false);
      } else {
        setTimeout(() => inp && inp.focus(), 80);
      }
    } else {
      if (panel) panel.classList.add('hidden');
      if (navBtn) navBtn.className = clsInact;
      const defaultView = document.querySelector('main > div:first-child, #main-content > div:first-child');
      if (defaultView) defaultView.classList.remove('hidden');
    }
  }

  function inyectarMenuConsultaStock(userObj) {
    const permitido = _usuarioPuedeVerStockLive(userObj);
    const existente = document.getElementById('nav-consulta-stock');
    if (!permitido) {
      if (existente) existente.style.display = 'none';
      const panel = document.getElementById('panel-consulta-stock');
      if (panel && !panel.classList.contains('hidden')) {
        panel.classList.add('hidden');
      }
      return;
    }

    if (existente) {
      existente.style.display = '';
      return;
    }

    const refBtn = Array.from(document.querySelectorAll('aside button, aside a, nav button, nav a'))
      .find(el => /Listado de comprobantes|Cotizaciones \(Doc\)/i.test(el.textContent || ''));
    if (!refBtn || !refBtn.parentElement) return;

    const btn = document.createElement('button');
    btn.id = 'nav-consulta-stock';
    btn.type = 'button';
    btn.title = 'Stock y Precio (En vivo)';
    btn.className = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800/70 hover:text-white';
    btn.innerHTML = '<svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M21 21l-4.35-4.35m1.85-5.15a7 7 0 11-14 0 7 7 0 0114 0z"/></svg><span class="sb-label truncate">Stock y Precio (En vivo)</span>';

    document.querySelectorAll('aside button, aside a, nav button, nav a').forEach(b => {
      if (b !== btn) {
        b.addEventListener('click', () => {
          const p = document.getElementById('panel-consulta-stock');
          if (p && !p.classList.contains('hidden')) {
            p.classList.add('hidden');
            const nb = document.getElementById('nav-consulta-stock');
            if (nb) nb.className = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800/70 hover:text-white';
          }
        });
      }
    });

    btn.addEventListener('click', () => toggleConsultaStock(true));
    refBtn.parentElement.insertBefore(btn, refBtn.nextSibling);
  }

  window.__actualizarPermisoStockLive = function (userObj) {
    inyectarMenuConsultaStock(userObj);
  };

  window.abrirConsultaItem = function (codigo) {
    if (!_usuarioPuedeVerStockLive()) return;
    toggleConsultaStock(true, codigo || '');
  };

  document.addEventListener('DOMContentLoaded', () => {
    inyectarMenuConsultaStock();
    setTimeout(() => inyectarMenuConsultaStock(), 150);
  });
})();
