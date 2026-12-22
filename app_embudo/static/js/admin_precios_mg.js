(function () {
  let _pmCache = null;
  let _pmDiag = 'TODOS_PROBLEMAS';
  let _pmTimer = null;
  let _pmNavInactiveCls = '';
  let _pmMounted = false;
  let _pmAuthChecked = false;

  const _pmDiagList = [
    'TODOS_PROBLEMAS',
    'MG_NEGATIVO_ALL',
    'POSIBLE_ERROR_KARDEX',
    'MG_NEGATIVO_VENTA',
    'MG_CRITICO_0_15',
    'SIN_PRECIO_ERP',
    'SIN_COSTO_KARDEX',
    'ALL',
  ];

  function _esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function _usd(n, dec = 0) {
    return '$' + Number(n || 0).toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec });
  }

  function _fmtMg(mg) {
    if (mg === null || mg === undefined || Number.isNaN(Number(mg))) {
      return '<span class="text-slate-400">-</span>';
    }
    const v = Number(mg);
    const txt = v < -999 ? '<-999%' : `${v.toFixed(1)}%`;
    if (v < 0) return `<span class="font-bold text-rose-700">${txt}</span>`;
    if (v < 15) return `<span class="font-bold text-amber-700">${txt}</span>`;
    return `<span class="font-bold text-emerald-700">${txt}</span>`;
  }

  function _badgeDiag(d) {
    if (d === 'MG_NEGATIVO_LISTA') return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-800">MG NEG. LISTA</span>';
    if (d === 'POSIBLE_ERROR_KARDEX') return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-rose-200 text-rose-900">ALERTA KARDEX</span>';
    if (d === 'MG_NEGATIVO_VENTA') return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-orange-100 text-orange-800">MG NEG. VENTA</span>';
    if (d === 'MG_CRITICO_0_15') return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-900">MG CRITICO</span>';
    if (d === 'SIN_PRECIO_ERP') return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-sky-100 text-sky-900">SIN PRECIO ERP</span>';
    if (d === 'SIN_COSTO_KARDEX') return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-slate-200 text-slate-800">SIN COSTO</span>';
    return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800">SALUDABLE</span>';
  }

  function _pintarBotonesDiag() {
    _pmDiagList.forEach(k => {
      const btn = document.getElementById('pm-d-' + k);
      if (!btn) return;
      btn.className = (k === _pmDiag)
        ? 'px-2.5 py-1 rounded-lg text-xs font-bold bg-brand-dark text-white'
        : 'px-2.5 py-1 rounded-lg text-xs font-bold bg-white text-slate-700 border border-slate-200 hover:bg-slate-100';
    });
  }

  function _instalarWrapperCambiarVista() {
    if (typeof window.cambiarVista !== 'function' || window.cambiarVista.__pmAdminWrapped) return;
    const _orig = window.cambiarVista;
    window.cambiarVista = function (vista) {
      const panePm = document.getElementById('vista-admin-precios-mg');
      const btnPm = document.getElementById('nav-admin-precios-mg');
      const btnAlm = document.getElementById('nav-admin-almacenes');
      const btnIns = document.getElementById('nav-admin-insumos');

      if (vista === 'admin_precios_mg') {
        document.querySelectorAll('[id^="vista-"]').forEach(el => {
          if (el.id !== 'vista-admin-precios-mg') el.classList.add('hidden');
        });
        if (panePm) panePm.classList.remove('hidden');

        document.querySelectorAll('[id^="nav-"]').forEach(b => {
          if (b.id !== 'nav-admin-precios-mg') {
            b.classList.remove('bg-brand-teal', 'bg-sky-700', 'text-white', 'font-bold', 'shadow-sm');
          }
        });
        if (btnAlm && _pmNavInactiveCls) btnAlm.className = _pmNavInactiveCls;
        if (btnIns && _pmNavInactiveCls) btnIns.className = _pmNavInactiveCls;
        if (btnPm) {
          btnPm.className = (_pmNavInactiveCls || 'w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium')
            .replace(/\btext-slate-\d+\b/g, '')
            .replace(/\bhover:bg-slate-\d+\b/g, '') + ' bg-brand-teal text-white font-bold shadow-sm';
        }
        if (typeof window.toggleMobileSidebar === 'function') {
          window.toggleMobileSidebar(false);
        }
        window.cargarAuditoriaPreciosMgAdmin(false);
        return;
      }

      if (panePm) panePm.classList.add('hidden');
      if (btnPm && _pmNavInactiveCls) {
        btnPm.className = _pmNavInactiveCls;
      }
      return _orig.apply(this, arguments);
    };
    window.cambiarVista.__pmAdminWrapped = true;
  }

  async function _verificarYMontarBotonAdmin() {
    if (_pmMounted) return;
    const navAdmin = document.getElementById('nav-admin');
    if (!navAdmin) return;

    try {
      const res = await fetch('/api/auth/me', { credentials: 'same-origin' });
      if (!res.ok) return;
      const data = await res.json();
      const rol = String(data?.user?.rol || data?.rol || '').toUpperCase();
      const vistasLive = data?.user?.permisos?.vistas;
      const permitidoPm = Array.isArray(vistasLive)
        ? vistasLive.includes('admin_precios_mg')
        : (rol === 'ADMIN_MAESTRO');
      if (!permitidoPm) {
        _pmAuthChecked = true;
        return;
      }
    } catch (_) {
      return;
    }

    if (document.getElementById('nav-admin-precios-mg')) {
      _pmMounted = true;
      return;
    }

    const btn = navAdmin.cloneNode(false);
    btn.id = 'nav-admin-precios-mg';
    btn.type = 'button';
    btn.classList.remove('hidden', 'bg-brand-teal', 'bg-sky-700', 'text-white', 'shadow-sm');
    _pmNavInactiveCls = btn.className;
    btn.removeAttribute('onclick');
    btn.addEventListener('click', function () {
      _instalarWrapperCambiarVista();
      window.cambiarVista('admin_precios_mg');
    });
    btn.innerHTML =
      '<svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">' +
      '<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M12 8c-1.657 0-3 .895-3 2s1.343 2 3 2 3 .895 3 2-1.343 2-3 2m0-8c1.11 0 2.08.402 2.599 1M12 8V7m0 1v8m0 0v1m0-1c-1.11 0-2.08-.402-2.599-1M21 12a9 9 0 11-18 0 9 9 0 0118 0z"/>' +
      '</svg>' +
      '<span class="truncate">Auditoria Precios y Mg (Admin)</span>';

    const anchorNav = document.getElementById('nav-admin-insumos') || document.getElementById('nav-admin-almacenes') || navAdmin;
    anchorNav.insertAdjacentElement('afterend', btn);
    _pmMounted = true;
    _instalarWrapperCambiarVista();
  }

  window._debouncedCargarPreciosMg = function () {
    clearTimeout(_pmTimer);
    _pmTimer = setTimeout(() => window.cargarAuditoriaPreciosMgAdmin(false), 300);
  };

  window.cambiarUniversoPreciosMg = function () {
    ['pm-f-linea', 'pm-f-almacen'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.value = '';
    });
    window.cargarAuditoriaPreciosMgAdmin(false);
  };

  window.seleccionarDiagPreciosMg = function (diag) {
    _pmDiag = diag || 'TODOS_PROBLEMAS';
    _pintarBotonesDiag();
    window.cargarAuditoriaPreciosMgAdmin(false);
  };

  window.toggleSoloComprometidosMg = function () {
    const chk = document.getElementById('pm-f-comp');
    if (!chk) return;
    chk.checked = !chk.checked;
    if (chk.checked) {
      _pmDiag = 'TODOS_PROBLEMAS';
      _pintarBotonesDiag();
    }
    window.cargarAuditoriaPreciosMgAdmin(false);
  };

  window.seleccionarLineaPreciosMg = function (lin) {
    const sel = document.getElementById('pm-f-linea');
    if (!sel) return;
    sel.value = (sel.value === lin) ? '' : lin;
    window.cargarAuditoriaPreciosMgAdmin(false);
  };

  window.limpiarFiltrosPreciosMg = function () {
    _pmDiag = 'TODOS_PROBLEMAS';
    _pintarBotonesDiag();
    ['pm-f-linea', 'pm-f-sede', 'pm-f-almacen', 'pm-f-moneda', 'pm-f-buscar'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.value = '';
    });
    const chk = document.getElementById('pm-f-comp');
    if (chk) chk.checked = false;
    window.cargarAuditoriaPreciosMgAdmin(false);
  };

  window.cargarAuditoriaPreciosMgAdmin = async function (refrescarErp = false) {
    const tbSkus = document.getElementById('pm-tbody-skus');
    if (tbSkus) {
      tbSkus.innerHTML = '<tr><td colspan="14" class="p-4 text-center text-slate-500">Auditando precios globales ERP, costos Kardex y margenes...</td></tr>';
    }

    const qs = new URLSearchParams({
      universo: document.getElementById('pm-f-universo')?.value || 'repuestos',
      diagnostico: _pmDiag,
      linea: document.getElementById('pm-f-linea')?.value || '',
      sede: document.getElementById('pm-f-sede')?.value || '',
      almacen: document.getElementById('pm-f-almacen')?.value || '',
      moneda: document.getElementById('pm-f-moneda')?.value || '',
      solo_comprometido: document.getElementById('pm-f-comp')?.checked ? '1' : '0',
      mg_objetivo_pct: document.getElementById('pm-f-mgobj')?.value || '35',
      buscar: document.getElementById('pm-f-buscar')?.value || '',
      refrescar_erp: refrescarErp ? '1' : '0',
      limit: '400',
    }).toString();

    try {
      const res = await fetch('/api/admin/precios-margen-global?' + qs, { credentials: 'same-origin' });
      if (res.status === 403 || res.status === 401) {
        if (tbSkus) tbSkus.innerHTML = '<tr><td colspan="14" class="p-4 text-center text-rose-600 font-bold">Acceso restringido exclusivamente a ADMIN_MAESTRO.</td></tr>';
        return;
      }
      const data = await res.json();
      if (!data || !data.ok) return;
      _pmCache = data;
      _renderAuditoriaPreciosMg(data);
    } catch (err) {
      console.error('Error en Auditoria Precios y Mg:', err);
      if (tbSkus) tbSkus.innerHTML = '<tr><td colspan="14" class="p-4 text-center text-rose-600">Error consultando auditoria global de precios.</td></tr>';
    }
  };

  function _renderAuditoriaPreciosMg(data) {
    const k = data.kpis || {};
    const ps = data.erp_price_sync || {};
    const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };

    setTxt(
      'pm-subtitulo',
      `Actualizacion global por SKU | Fuente Precios: ${ps.origen || '-'} (${ps.regla_columna || 'PrecioVenta'}) | TC LO->USD: S/ ${Number(ps.tc_venta || 3.75).toFixed(3)} | Total auditado: ${Number(k.total_skus || 0).toLocaleString('en-US')} SKUs (${_usd(k.valor_stock_total_usd, 0)})`
    );

    setTxt('pm-kpi-neg-lista', `${Number(k.skus_mg_neg_lista || 0).toLocaleString('en-US')} SKUs`);
    setTxt('pm-kpi-neg-lista-sub', `Stock expuesto: ${_usd(k.stock_mg_neg_lista_usd, 0)} (${k.skus_error_kardex || 0} alerta Kardex)`);

    setTxt('pm-kpi-perdida', _usd(k.perdida_latente_usd, 0));
    setTxt('pm-kpi-comp-riesgo', `Pedidos comprometidos en riesgo: ${k.skus_comprometidos_riesgo || 0} SKUs (${k.und_comprometidas_riesgo || 0} und.)`);

    setTxt('pm-kpi-neg-venta', `${Number(k.skus_mg_neg_venta || 0).toLocaleString('en-US')} SKUs`);
    setTxt('pm-kpi-neg-venta-sub', `Stock expuesto: ${_usd(k.stock_mg_neg_venta_usd, 0)}`);

    setTxt('pm-kpi-critico', `${Number(k.skus_mg_critico || 0).toLocaleString('en-US')} SKUs`);
    setTxt('pm-kpi-critico-sub', `Stock expuesto: ${_usd(k.stock_mg_critico_usd, 0)}`);

    setTxt('pm-kpi-sin-precio', `${Number(k.skus_sin_precio || 0).toLocaleString('en-US')} SKUs`);
    setTxt('pm-kpi-sin-precio-sub', `Valor stock: ${_usd(k.stock_sin_precio_usd, 0)} | Sin costo: ${k.skus_sin_costo || 0}`);

    // Poblar selects
    const selLin = document.getElementById('pm-f-linea');
    if (selLin && Array.isArray(data.lineas_catalogo)) {
      const vAct = selLin.value;
      selLin.innerHTML = '<option value="">Todas las Lineas</option>';
      data.lineas_catalogo.forEach(l => {
        const opt = document.createElement('option');
        opt.value = l;
        opt.textContent = l;
        selLin.appendChild(opt);
      });
      if (data.lineas_catalogo.includes(vAct)) selLin.value = vAct;
    }

    const selSede = document.getElementById('pm-f-sede');
    if (selSede && Array.isArray(data.sedes_catalogo)) {
      const vAct = selSede.value;
      selSede.innerHTML = '<option value="">Con Saldo en Cualquier Sede</option>';
      data.sedes_catalogo.forEach(s => {
        const opt = document.createElement('option');
        opt.value = s.sede;
        opt.textContent = s.label;
        selSede.appendChild(opt);
      });
      selSede.value = vAct;
    }

    const selAlm = document.getElementById('pm-f-almacen');
    if (selAlm && Array.isArray(data.almacenes_catalogo)) {
      const vAct = selAlm.value;
      selAlm.innerHTML = '<option value="">Todos los Almacenes ERP</option>';
      data.almacenes_catalogo.forEach(a => {
        const opt = document.createElement('option');
        opt.value = a;
        opt.textContent = a;
        selAlm.appendChild(opt);
      });
      if (data.almacenes_catalogo.includes(vAct)) selAlm.value = vAct;
    }

    // Tabla 1: Resumen por Linea
    const lineas = data.resumen_lineas || [];
    const linSel = selLin ? selLin.value : '';
    setTxt('pm-cnt-lineas', `${lineas.length} lineas`);
    const tbLin = document.getElementById('pm-tbody-lineas');
    if (tbLin) {
      tbLin.innerHTML = lineas.map(r => {
        const cls = (linSel === r.linea) ? 'bg-sky-50 font-semibold' : 'hover:bg-slate-50';
        const linEsc = _esc(r.linea).replace(/'/g, "\\'");
        return `<tr onclick="seleccionarLineaPreciosMg('${linEsc}')" class="cursor-pointer ${cls}">
          <td class="px-2.5 py-1.5 font-bold text-slate-900 whitespace-nowrap">${_esc(r.linea)}</td>
          <td class="px-2.5 py-1.5 text-right">${Number(r.skus).toLocaleString('en-US')}</td>
          <td class="px-2.5 py-1.5 text-right font-bold text-slate-900 whitespace-nowrap">${_usd(r.valor_stock_usd, 0)}</td>
          <td class="px-2.5 py-1.5 text-right whitespace-nowrap">${_fmtMg(r.mg_lista_pond_pct)}</td>
          <td class="px-2.5 py-1.5 text-right font-bold ${r.mg_neg_lista > 0 ? 'text-rose-700' : 'text-slate-400'}">${r.mg_neg_lista}</td>
          <td class="px-2.5 py-1.5 text-right font-bold ${r.mg_neg_venta > 0 ? 'text-orange-700' : 'text-slate-400'}">${r.mg_neg_venta}</td>
          <td class="px-2.5 py-1.5 text-right font-semibold ${r.mg_critico > 0 ? 'text-amber-700' : 'text-slate-400'}">${r.mg_critico}</td>
          <td class="px-2.5 py-1.5 text-right font-semibold ${r.sin_precio > 0 ? 'text-sky-700' : 'text-slate-400'}">${r.sin_precio}</td>
          <td class="px-2.5 py-1.5 text-right font-bold ${r.perdida_latente_usd > 0 ? 'text-rose-700' : 'text-slate-400'} whitespace-nowrap">${r.perdida_latente_usd > 0 ? _usd(r.perdida_latente_usd, 0) : '-'}</td>
        </tr>`;
      }).join('') || '<tr><td colspan="9" class="p-4 text-center text-slate-500">Sin lineas para mostrar.</td></tr>';
    }

    // Tabla 2: Matriz Global por SKU
    const items = data.items || [];
    setTxt('pm-cnt-skus', `Mostrando ${items.length} de ${Number(k.skus_filtrados || items.length).toLocaleString('en-US')} SKUs filtrados (CSV exporta el 100%)`);
    const tbSkus = document.getElementById('pm-tbody-skus');
    if (tbSkus) {
      tbSkus.innerHTML = items.map(it => {
        const compHtml = it.stock_comp > 0
          ? `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-800">${it.stock_comp}</span>`
          : '<span class="text-slate-300">0</span>';

        const monBadge = it.moneda_erp === 'LO'
          ? `<span class="px-1.5 py-0.5 rounded text-[9px] font-bold bg-amber-100 text-amber-900" title="Precio ERP en Soles: S/ ${it.precio_moneda_orig}">LO (S/)</span>`
          : '<span class="px-1.5 py-0.5 rounded text-[9px] font-bold bg-slate-100 text-slate-700">EX ($)</span>';

        const precioGlobalHtml = it.precio_global_usd > 0
          ? `<div class="font-bold text-slate-900">${_usd(it.precio_global_usd, 2)}</div><div class="text-[9px] text-slate-400">${_esc(it.ult_modif_erp)}</div>`
          : '<span class="font-bold text-sky-700">$0.00</span>';

        const ultVentaHtml = it.ult_precio_venta_usd > 0
          ? `<div class="font-semibold text-slate-800" title="Ult. venta: ${_esc(it.ult_fecha_venta)} | Und 2026: ${it.und_2026}">${_usd(it.ult_precio_venta_usd, 2)}</div><div class="text-[9px] text-slate-400">${_esc(it.ult_fecha_venta)}</div>`
          : '<span class="text-slate-300">-</span>';

        let sugHtml = '<span class="text-slate-400">OK</span>';
        if (it.requiere_subida && it.nuevo_precio_usd > 0) {
          const subMon = it.moneda_erp === 'LO'
            ? `S/ ${Number(it.nuevo_precio_mon_erp).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
            : (it.inc_req_pct > 0 ? `+${it.inc_req_pct}%` : 'Asignar');
          sugHtml = `<div class="font-bold text-emerald-700">${_usd(it.nuevo_precio_usd, 2)}</div><div class="text-[9px] font-semibold text-amber-700">${subMon}</div>`;
        }

        const costoPromV = Number(it.costo_promedio_usd || 0);
        const costoEntV = Number(it.ultimo_costo_entrada_usd || 0);
        const entMasAlta = costoEntV > costoPromV && costoEntV > 0;
        const costoHtml = it.costo_unit_usd > 0
          ? `<div class="font-bold ${entMasAlta ? 'text-amber-700' : 'text-slate-900'}" title="Fuente: ${_esc(it.fuente_costo || '')} | Últ. entrada: ${_esc(it.fecha_ultima_entrada || '-')}">${_usd(it.costo_unit_usd, 2)}</div><div class="text-[9px] text-slate-500">Prom ${_usd(costoPromV, 2)}${costoEntV > 0 ? ` · Ent ${_usd(costoEntV, 2)}` : ''}</div>`
          : '<span class="text-rose-600">$0.00</span>';

        return `<tr class="hover:bg-slate-50">
          <td class="px-2 py-1.5 max-w-[220px]">
            <div class="font-mono font-bold text-slate-900">${_esc(it.sku)}</div>
            <div class="text-[10px] text-slate-500 truncate" title="${_esc(it.descripcion)}">${_esc(it.descripcion)}</div>
          </td>
          <td class="px-2 py-1.5 text-slate-700 whitespace-nowrap max-w-[150px] truncate" title="${_esc(it.linea)}">${_esc(it.linea)}</td>
          <td class="px-2 py-1.5 text-right whitespace-nowrap"><span class="font-bold text-slate-900">${it.stock_disp}</span> <span class="text-[10px] text-slate-400">/ ${it.stock_actual}</span></td>
          <td class="px-2 py-1.5 text-right whitespace-nowrap">${compHtml}</td>
          <td class="px-2 py-1.5 text-center whitespace-nowrap">${monBadge}</td>
          <td class="px-2 py-1.5 text-right bg-slate-50 whitespace-nowrap">${costoHtml}</td>
          <td class="px-2 py-1.5 text-right bg-slate-50 whitespace-nowrap">${precioGlobalHtml}</td>
          <td class="px-2 py-1.5 text-right bg-slate-50 whitespace-nowrap">${_fmtMg(it.mg_lista_pct)}</td>
          <td class="px-2 py-1.5 text-right whitespace-nowrap">${ultVentaHtml}</td>
          <td class="px-2 py-1.5 text-right whitespace-nowrap">${_fmtMg(it.mg_real_pct)}</td>
          <td class="px-2 py-1.5 text-center whitespace-nowrap">${_badgeDiag(it.diagnostico)}</td>
          <td class="px-2 py-1.5 text-right font-bold ${it.perdida_latente_usd > 0 ? 'text-rose-700' : 'text-slate-300'} whitespace-nowrap">${it.perdida_latente_usd > 0 ? _usd(it.perdida_latente_usd, 0) : '-'}</td>
          <td class="px-2 py-1.5 text-right whitespace-nowrap">${sugHtml}</td>
          <td class="px-2 py-1.5 font-mono text-[10px] text-slate-600 max-w-[230px] break-words">${_esc(it.almacenes_detalle)}</td>
        </tr>`;
      }).join('') || '<tr><td colspan="14" class="p-4 text-center text-slate-500">Sin SKUs para los filtros seleccionados.</td></tr>';
    }
  }

  window.exportarPreciosMgCSV = function (tipo) {
    const qs = new URLSearchParams({
      tipo: tipo || 'plantilla_erp',
      universo: document.getElementById('pm-f-universo')?.value || 'repuestos',
      diagnostico: _pmDiag,
      linea: document.getElementById('pm-f-linea')?.value || '',
      sede: document.getElementById('pm-f-sede')?.value || '',
      almacen: document.getElementById('pm-f-almacen')?.value || '',
      moneda: document.getElementById('pm-f-moneda')?.value || '',
      solo_comprometido: document.getElementById('pm-f-comp')?.checked ? '1' : '0',
      mg_objetivo_pct: document.getElementById('pm-f-mgobj')?.value || '35',
      buscar: document.getElementById('pm-f-buscar')?.value || '',
    }).toString();
    window.location.href = '/api/admin/precios-margen-global/export-csv?' + qs;
  };

  window.exportarPreciosMgExcel = function () {
    const qs = new URLSearchParams({
      universo: document.getElementById('pm-f-universo')?.value || 'repuestos',
      diagnostico: _pmDiag,
      linea: document.getElementById('pm-f-linea')?.value || '',
      sede: document.getElementById('pm-f-sede')?.value || '',
      almacen: document.getElementById('pm-f-almacen')?.value || '',
      moneda: document.getElementById('pm-f-moneda')?.value || '',
      solo_comprometido: document.getElementById('pm-f-comp')?.checked ? '1' : '0',
      mg_objetivo_pct: document.getElementById('pm-f-mgobj')?.value || '35',
      buscar: document.getElementById('pm-f-buscar')?.value || '',
    }).toString();
    window.location.href = '/api/admin/precios-margen-global/export-xlsx?' + qs;
  };

  function _iniciarMontaje() {
    _instalarWrapperCambiarVista();
    _verificarYMontarBotonAdmin();
    let intentos = 0;
    const iv = setInterval(() => {
      intentos += 1;
      _instalarWrapperCambiarVista();
      if (!_pmMounted && !_pmAuthChecked) {
        _verificarYMontarBotonAdmin();
      }
      if (_pmMounted || intentos >= 25) {
        clearInterval(iv);
      }
    }, 700);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _iniciarMontaje);
  } else {
    _iniciarMontaje();
  }
})();
