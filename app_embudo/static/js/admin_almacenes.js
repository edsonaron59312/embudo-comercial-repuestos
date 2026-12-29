(function () {
  let _aaCache = null;
  let _aaMarca = '';
  let _aaTimer = null;
  let _aaNavInactiveCls = '';
  let _aaMounted = false;
  let _aaAuthChecked = false;

  function _esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function _usd(n, dec = 0) {
    return '$' + Number(n || 0).toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec });
  }

  function _usdCell(n) {
    const v = Number(n || 0);
    if (v <= 0) return '<span class="text-slate-300">-</span>';
    return _usd(v, 0);
  }

  function _qtyCell(q, highlightProv) {
    const v = Number(q || 0);
    if (v <= 0) return '<span class="text-slate-300">0</span>';
    const cls = highlightProv ? 'font-bold text-emerald-700' : 'font-semibold text-slate-800';
    return `<span class="${cls}">${Number.isInteger(v) ? v : v.toFixed(1)}</span>`;
  }

  function _badgeDist(est) {
    if (est === 'SOLO LIMA') return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-800">SOLO LIMA</span>';
    if (est === 'LIMA + PROV.') return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800">LIMA + PROV.</span>';
    if (est === 'SOLO PROV.') return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-sky-100 text-sky-800">SOLO PROV.</span>';
    return '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-800">TRANSITO</span>';
  }

  function _instalarWrapperCambiarVista() {
    if (typeof window.cambiarVista !== 'function' || window.cambiarVista.__almAdminWrapped) return;
    const _orig = window.cambiarVista;
    window.cambiarVista = function (vista) {
      const paneAlm = document.getElementById('vista-admin-almacenes');
      const btnAlm = document.getElementById('nav-admin-almacenes');

      if (vista === 'admin_almacenes') {
        document.querySelectorAll('[id^="vista-"]').forEach(el => {
          if (el.id !== 'vista-admin-almacenes') el.classList.add('hidden');
        });
        if (paneAlm) paneAlm.classList.remove('hidden');

        // Limpiar estado activo de otros botones del sidebar
        document.querySelectorAll('[id^="nav-"]').forEach(b => {
          if (b.id !== 'nav-admin-almacenes') {
            b.classList.remove('bg-brand-teal', 'bg-sky-700', 'text-white', 'font-bold', 'shadow-sm');
          }
        });
        if (btnAlm) {
          btnAlm.className = (_aaNavInactiveCls || 'w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium')
            .replace(/\btext-slate-\d+\b/g, '')
            .replace(/\bhover:bg-slate-\d+\b/g, '') + ' bg-brand-teal text-white font-bold shadow-sm';
        }
        if (typeof window.toggleMobileSidebar === 'function') {
          window.toggleMobileSidebar(false);
        }
        window.cargarMapaAlmacenesAdmin(false);
        return;
      }

      if (paneAlm) paneAlm.classList.add('hidden');
      if (btnAlm && _aaNavInactiveCls) {
        btnAlm.className = _aaNavInactiveCls;
      }
      return _orig.apply(this, arguments);
    };
    window.cambiarVista.__almAdminWrapped = true;
  }

  async function _verificarYMontarBotonAdmin() {
    if (_aaMounted) return;
    const navAdmin = document.getElementById('nav-admin');
    if (!navAdmin) return;

    try {
      const res = await fetch('/api/auth/me', { credentials: 'same-origin' });
      if (!res.ok) return;
      const data = await res.json();
      const rol = String(data?.user?.rol || data?.rol || '').toUpperCase();
      const vistasLive = data?.user?.permisos?.vistas;
      const permitidoAa = Array.isArray(vistasLive)
        ? vistasLive.includes('admin_almacenes')
        : (rol === 'ADMIN_MAESTRO');
      if (!permitidoAa) {
        _aaAuthChecked = true;
        return;
      }
    } catch (_) {
      return;
    }

    if (document.getElementById('nav-admin-almacenes')) {
      _aaMounted = true;
      return;
    }

    const btn = navAdmin.cloneNode(false);
    btn.id = 'nav-admin-almacenes';
    btn.type = 'button';
    btn.classList.remove('hidden', 'bg-brand-teal', 'bg-sky-700', 'text-white', 'shadow-sm');
    btn.style.display = '';
    _aaNavInactiveCls = btn.className;
    btn.removeAttribute('onclick');
    btn.addEventListener('click', function () {
      _instalarWrapperCambiarVista();
      window.cambiarVista('admin_almacenes');
    });
    btn.innerHTML =
      '<svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">' +
      '<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M3 7l9-4 9 4-9 4-9-4zm0 5l9 4 9-4m-18 5l9 4 9-4"/>' +
      '</svg>' +
      '<span class="truncate">Mapa Almacenes (Admin)</span>';

    navAdmin.insertAdjacentElement('afterend', btn);
    _aaMounted = true;
    _instalarWrapperCambiarVista();
  }

  window._debouncedCargarAdminAlm = function () {
    clearTimeout(_aaTimer);
    _aaTimer = setTimeout(() => window.cargarMapaAlmacenesAdmin(false), 300);
  };

  window.seleccionarMarcaAdmin = function (m) {
    _aaMarca = m || '';
    ['', 'FOTON', 'SHACMAN', 'GOLDEN', 'CUMMINS', 'IMPORTADOS', 'LOCAL', 'VOLARE', 'LUBRICANTES', 'NEUMATICOS'].forEach(k => {
      const btn = document.getElementById('aa-m-' + (k || 'ALL'));
      if (!btn) return;
      btn.className = (k === _aaMarca)
        ? 'px-2.5 py-1 rounded-lg text-xs font-bold bg-brand-dark text-white'
        : 'px-2.5 py-1 rounded-lg text-xs font-bold bg-white text-slate-700 border border-slate-200 hover:bg-slate-100';
    });
    const selLin = document.getElementById('aa-f-linea');
    if (selLin) selLin.value = '';
    window.cargarMapaAlmacenesAdmin(false);
  };

  window.seleccionarSedeAdmin = function (sedeKey) {
    const sel = document.getElementById('aa-f-sede');
    if (!sel) return;
    sel.value = (sel.value === sedeKey) ? '' : sedeKey;
    const selAlm = document.getElementById('aa-f-almacen');
    if (selAlm) selAlm.value = '';
    window.cargarMapaAlmacenesAdmin(false);
  };

  window.seleccionarAlmacenAdmin = function (almKey) {
    const sel = document.getElementById('aa-f-almacen');
    if (!sel) return;
    sel.value = (sel.value === almKey) ? '' : almKey;
    window.cargarMapaAlmacenesAdmin(false);
  };

  window.seleccionarLineaMatrizAdmin = function (lin) {
    const sel = document.getElementById('aa-f-linea');
    if (!sel) return;
    sel.value = (sel.value === lin) ? '' : lin;
    window.cargarMapaAlmacenesAdmin(false);
  };

  window.aplicarModoDistAdmin = function (modo) {
    const sel = document.getElementById('aa-f-dist');
    if (!sel) return;
    sel.value = (sel.value === modo) ? '' : modo;
    window.cargarMapaAlmacenesAdmin(false);
  };

  window.limpiarFiltrosAdminAlm = function () {
    _aaMarca = '';
    ['', 'FOTON', 'SHACMAN', 'GOLDEN', 'CUMMINS', 'IMPORTADOS', 'LOCAL', 'VOLARE', 'LUBRICANTES', 'NEUMATICOS'].forEach(k => {
      const btn = document.getElementById('aa-m-' + (k || 'ALL'));
      if (!btn) return;
      btn.className = (k === '')
        ? 'px-2.5 py-1 rounded-lg text-xs font-bold bg-brand-dark text-white'
        : 'px-2.5 py-1 rounded-lg text-xs font-bold bg-white text-slate-700 border border-slate-200 hover:bg-slate-100';
    });
    ['aa-f-sede', 'aa-f-almacen', 'aa-f-linea', 'aa-f-dist', 'aa-f-buscar'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.value = '';
    });
    window.cargarMapaAlmacenesAdmin(false);
  };

  window.cargarMapaAlmacenesAdmin = async function (refrescarErp = false) {
    const tbSkus = document.getElementById('aa-tbody-skus');
    if (tbSkus) {
      tbSkus.innerHTML = '<tr><td colspan="14" class="p-4 text-center text-slate-500">Calculando distribucion valorizada por sede y almacen...</td></tr>';
    }

    const qs = new URLSearchParams({
      marca: _aaMarca,
      linea: document.getElementById('aa-f-linea')?.value || '',
      sede: document.getElementById('aa-f-sede')?.value || '',
      almacen: document.getElementById('aa-f-almacen')?.value || '',
      modo_dist: document.getElementById('aa-f-dist')?.value || '',
      buscar: document.getElementById('aa-f-buscar')?.value || '',
      incluir_transito: document.getElementById('aa-f-transito')?.checked ? '1' : '0',
      refrescar_erp: refrescarErp ? '1' : '0',
      limit: '350',
    }).toString();

    try {
      const res = await fetch('/api/admin/almacenes-valorizado?' + qs, { credentials: 'same-origin' });
      if (res.status === 403 || res.status === 401) {
        if (tbSkus) tbSkus.innerHTML = '<tr><td colspan="14" class="p-4 text-center text-rose-600 font-bold">Acceso restringido exclusivamente a ADMIN_MAESTRO.</td></tr>';
        return;
      }
      const data = await res.json();
      if (!data || !data.ok) return;
      _aaCache = data;
      _renderMapaAlmacenesAdmin(data);
    } catch (err) {
      console.error('Error cargando Mapa Almacenes Admin:', err);
      if (tbSkus) tbSkus.innerHTML = '<tr><td colspan="14" class="p-4 text-center text-rose-600">Error consultando distribucion de almacenes.</td></tr>';
    }
  };

  function _renderMapaAlmacenesAdmin(data) {
    const k = data.kpis || {};
    const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };

    setTxt('aa-kpi-total', _usd(k.valor_total_usd, 0));
    setTxt('aa-kpi-skus', `${Number(k.total_skus || 0).toLocaleString('en-US')} SKUs | ${Number(k.total_unidades || 0).toLocaleString('en-US')} und.`);
    setTxt('aa-kpi-lima', _usd(k.valor_lima_usd, 0));
    setTxt('aa-kpi-lima-pct', `${k.pct_lima || 0}% del inventario total`);
    setTxt('aa-kpi-prov', _usd(k.valor_provincias_usd, 0));
    setTxt('aa-kpi-prov-pct', `${k.pct_provincias || 0}% en sedes provincia`);
    setTxt('aa-kpi-trans', _usd(k.valor_transito_usd, 0));
    setTxt('aa-kpi-trans-pct', `${k.pct_transito || 0}% en recepcion/transito`);
    setTxt('aa-kpi-red-usd', _usd(k.valor_redistribuible_usd, 0));
    setTxt('aa-kpi-red-cnt', `${Number(k.skus_redistribuibles || 0).toLocaleString('en-US')} SKUs solo en Lima`);

    // Repoblar dropdowns preservando seleccion
    const selSede = document.getElementById('aa-f-sede');
    if (selSede && Array.isArray(data.sedes_catalogo)) {
      const vAct = selSede.value;
      selSede.innerHTML = '<option value="">Todas las Sedes</option>';
      data.sedes_catalogo.forEach(s => {
        const opt = document.createElement('option');
        opt.value = s.sede;
        opt.textContent = s.label;
        selSede.appendChild(opt);
      });
      selSede.value = vAct;
    }

    const selAlm = document.getElementById('aa-f-almacen');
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

    const selLin = document.getElementById('aa-f-linea');
    if (selLin && Array.isArray(data.lineas_catalogo)) {
      const vAct = selLin.value;
      selLin.innerHTML = '<option value="">Todas las Lineas ERP</option>';
      data.lineas_catalogo.forEach(l => {
        const opt = document.createElement('option');
        opt.value = l;
        opt.textContent = l;
        selLin.appendChild(opt);
      });
      if (data.lineas_catalogo.includes(vAct)) selLin.value = vAct;
    }

    // 1A. Tabla Sedes
    const sedes = data.resumen_sedes || [];
    const sedeSel = selSede ? selSede.value : '';
    setTxt('aa-cnt-sedes', `${sedes.length} sedes con stock`);
    const tbSedes = document.getElementById('aa-tbody-sedes');
    if (tbSedes) {
      tbSedes.innerHTML = sedes.map(s => {
        const cls = (sedeSel === s.sede) ? 'bg-sky-50 font-semibold' : 'hover:bg-slate-50';
        const regBadge = s.region === 'PROVINCIA'
          ? '<span class="ml-1 px-1.5 py-0.5 rounded text-[9px] font-bold bg-emerald-100 text-emerald-800">PROV</span>'
          : (s.region === 'TRANSITO' ? '<span class="ml-1 px-1.5 py-0.5 rounded text-[9px] font-bold bg-amber-100 text-amber-800">TRANS</span>' : '');
        return `<tr onclick="seleccionarSedeAdmin('${_esc(s.sede)}')" class="cursor-pointer ${cls}">
          <td class="px-2.5 py-1.5 font-bold text-slate-900 whitespace-nowrap">${_esc(s.label)}${regBadge}</td>
          <td class="px-2.5 py-1.5 font-mono text-[10px] text-slate-500 max-w-[170px] truncate" title="${_esc(s.almacenes_lista)}">${_esc(s.almacenes_lista)}</td>
          <td class="px-2.5 py-1.5 text-right">${Number(s.skus).toLocaleString('en-US')}</td>
          <td class="px-2.5 py-1.5 text-right">${Number(s.unidades).toLocaleString('en-US')}</td>
          <td class="px-2.5 py-1.5 text-right font-bold text-slate-900 whitespace-nowrap">${_usd(s.valor_usd, 0)}</td>
          <td class="px-2.5 py-1.5 text-right font-semibold text-brand-teal whitespace-nowrap">${s.pct_total}%</td>
        </tr>`;
      }).join('') || '<tr><td colspan="6" class="p-4 text-center text-slate-500">Sin datos de sedes.</td></tr>';
    }

    // 1B. Tabla Almacenes ERP
    const alms = data.resumen_almacenes || [];
    const almSel = selAlm ? selAlm.value : '';
    setTxt('aa-cnt-alms', `${alms.length} almacenes repuestos`);
    const tbAlms = document.getElementById('aa-tbody-alms');
    if (tbAlms) {
      tbAlms.innerHTML = alms.map(a => {
        const cls = (almSel === a.almacen) ? 'bg-sky-50 font-semibold' : 'hover:bg-slate-50';
        return `<tr onclick="seleccionarAlmacenAdmin('${_esc(a.almacen)}')" class="cursor-pointer ${cls}">
          <td class="px-2.5 py-1.5 font-mono font-bold text-slate-900 whitespace-nowrap">${_esc(a.almacen)}</td>
          <td class="px-2.5 py-1.5 text-slate-600 whitespace-nowrap">${_esc(a.sede_label)}</td>
          <td class="px-2.5 py-1.5 text-right">${Number(a.skus).toLocaleString('en-US')}</td>
          <td class="px-2.5 py-1.5 text-right">${Number(a.unidades).toLocaleString('en-US')}</td>
          <td class="px-2.5 py-1.5 text-right font-bold text-slate-900 whitespace-nowrap">${_usd(a.valor_usd, 0)}</td>
          <td class="px-2.5 py-1.5 text-right font-semibold text-slate-600 whitespace-nowrap">${a.pct_total}%</td>
        </tr>`;
      }).join('') || '<tr><td colspan="6" class="p-4 text-center text-slate-500">Sin almacenes.</td></tr>';
    }

    // 2. Matriz Linea x Sede
    const mat = data.matriz_lineas || [];
    const linSel = selLin ? selLin.value : '';
    setTxt('aa-cnt-matriz', `${mat.length} lineas de repuestos`);
    const tbMat = document.getElementById('aa-tbody-matriz');
    if (tbMat) {
      tbMat.innerHTML = mat.map(m => {
        const cls = (linSel === m.linea) ? 'bg-sky-50 font-semibold' : 'hover:bg-slate-50';
        return `<tr onclick="seleccionarLineaMatrizAdmin('${_esc(m.linea)}')" class="cursor-pointer ${cls}">
          <td class="px-2.5 py-1.5 font-bold text-slate-900 whitespace-nowrap sticky left-0 bg-white border-r border-slate-200">${_esc(m.linea)}</td>
          <td class="px-2 py-1.5 text-right">${Number(m.skus).toLocaleString('en-US')}</td>
          <td class="px-2 py-1.5 text-right font-bold text-slate-900 bg-slate-50 whitespace-nowrap">${_usd(m.valor_total_usd, 0)}</td>
          <td class="px-2 py-1.5 text-right whitespace-nowrap">${_usdCell(m.LIMA_ATE)}</td>
          <td class="px-2 py-1.5 text-right whitespace-nowrap">${_usdCell(m.LIMA_SHACMAN)}</td>
          <td class="px-2 py-1.5 text-right whitespace-nowrap">${_usdCell(m.LIMA_STACLARA)}</td>
          <td class="px-2 py-1.5 text-right text-emerald-700 font-semibold whitespace-nowrap">${_usdCell(m.AREQUIPA)}</td>
          <td class="px-2 py-1.5 text-right text-emerald-700 font-semibold whitespace-nowrap">${_usdCell(m.TRUJILLO)}</td>
          <td class="px-2 py-1.5 text-right text-emerald-700 font-semibold whitespace-nowrap">${_usdCell(m.PIURA)}</td>
          <td class="px-2 py-1.5 text-right text-emerald-700 font-semibold whitespace-nowrap">${_usdCell(m.CHICLAYO)}</td>
          <td class="px-2 py-1.5 text-right text-emerald-700 font-semibold whitespace-nowrap">${_usdCell(m.AYACUCHO)}</td>
          <td class="px-2 py-1.5 text-right text-amber-700 whitespace-nowrap">${_usdCell(m.TRANSITO_RECEP)}</td>
          <td class="px-2 py-1.5 text-right text-slate-600 whitespace-nowrap">${_usdCell(m.OTROS_LIMA_REP)}</td>
          <td class="px-2 py-1.5 text-right font-bold ${m.pct_provincias >= 15 ? 'text-emerald-700' : 'text-slate-600'}">${m.pct_provincias}%</td>
        </tr>`;
      }).join('') || '<tr><td colspan="14" class="p-4 text-center text-slate-500">Sin lineas para los filtros actuales.</td></tr>';
    }

    // 3. Detalle SKUs
    const items = data.items || [];
    setTxt('aa-cnt-skus', `Mostrando ${items.length} de ${Number(k.skus_filtrados || items.length).toLocaleString('en-US')} SKUs (CSV exporta el 100%)`);
    const tbSkus = document.getElementById('aa-tbody-skus');
    if (tbSkus) {
      tbSkus.innerHTML = items.map(it => {
        return `<tr class="hover:bg-slate-50">
          <td class="px-2 py-1.5 max-w-[230px]">
            <div class="font-mono font-bold text-slate-900">${_esc(it.sku)}</div>
            <div class="text-[10px] text-slate-500 truncate" title="${_esc(it.descripcion)}">${_esc(it.descripcion)}</div>
          </td>
          <td class="px-2 py-1.5 text-slate-700 whitespace-nowrap">${_esc(it.linea)}</td>
          <td class="px-2 py-1.5 text-center whitespace-nowrap">${_badgeDist(it.estado_dist)}</td>
          <td class="px-2 py-1.5 text-right text-slate-600 whitespace-nowrap">${_usd(it.costo_unit_usd, 2)}</td>
          <td class="px-2 py-1.5 text-right font-bold text-slate-900 whitespace-nowrap">${_usd(it.valor_total_usd, 0)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_almater, false)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_shacman, false)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_staclara, false)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_arequipa, true)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_trujillo, true)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_piura, true)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_chiclayo, true)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_ayacucho, true)}</td>
          <td class="px-2 py-1.5 font-mono text-[10px] text-slate-600 max-w-[260px] break-words">${_esc(it.almacenes_detalle)}</td>
        </tr>`;
      }).join('') || '<tr><td colspan="14" class="p-4 text-center text-slate-500">Sin SKUs para los filtros seleccionados.</td></tr>';
    }
  }

  window.exportarAlmacenesAdminCSV = function (tipo) {
    const qs = new URLSearchParams({
      tipo: tipo || 'skus',
      marca: _aaMarca,
      linea: document.getElementById('aa-f-linea')?.value || '',
      sede: document.getElementById('aa-f-sede')?.value || '',
      almacen: document.getElementById('aa-f-almacen')?.value || '',
      modo_dist: document.getElementById('aa-f-dist')?.value || '',
      buscar: document.getElementById('aa-f-buscar')?.value || '',
      incluir_transito: document.getElementById('aa-f-transito')?.checked ? '1' : '0',
    }).toString();
    window.location.href = '/api/admin/almacenes-valorizado/export-csv?' + qs;
  };

  function _iniciarMontaje() {
    _instalarWrapperCambiarVista();
    _verificarYMontarBotonAdmin();
    let intentos = 0;
    const iv = setInterval(() => {
      intentos += 1;
      _instalarWrapperCambiarVista();
      if (!_aaMounted && !_aaAuthChecked) {
        _verificarYMontarBotonAdmin();
      }
      if (_aaMounted || intentos >= 20) {
        clearInterval(iv);
      }
    }, 600);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _iniciarMontaje);
  } else {
    _iniciarMontaje();
  }
})();
