(function () {
  let _aiCache = null;
  let _aiCat = '';
  let _aiTimer = null;
  let _aiNavInactiveCls = '';
  let _aiMounted = false;
  let _aiAuthChecked = false;

  const _aiCatsList = [
    '',
    'INSUMOS_TALLER_EPP',
    'PINTURAS_THINNER_CINTAS',
    'UTILES_OFICINA_LIMPIEZA',
    'HERRAMIENTAS_ACTIVO_FIJO',
    'OBSOLETOS_FLOTA_INT',
  ];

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

  function _badgeCat(cat, lbl) {
    if (cat === 'PINTURAS_THINNER_CINTAS') return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-900">${_esc(lbl)}</span>`;
    if (cat === 'UTILES_OFICINA_LIMPIEZA') return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-sky-100 text-sky-900">${_esc(lbl)}</span>`;
    if (cat === 'HERRAMIENTAS_ACTIVO_FIJO') return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-slate-200 text-slate-800">${_esc(lbl)}</span>`;
    if (cat === 'OBSOLETOS_FLOTA_INT') return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-800">${_esc(lbl)}</span>`;
    return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800">${_esc(lbl)}</span>`;
  }

  function _pintarBotonesCat() {
    _aiCatsList.forEach(k => {
      const btn = document.getElementById('ai-c-' + (k || 'ALL'));
      if (!btn) return;
      btn.className = (k === _aiCat)
        ? 'px-2.5 py-1 rounded-lg text-xs font-bold bg-brand-dark text-white'
        : 'px-2.5 py-1 rounded-lg text-xs font-bold bg-white text-slate-700 border border-slate-200 hover:bg-slate-100';
    });
  }

  function _instalarWrapperCambiarVista() {
    if (typeof window.cambiarVista !== 'function' || window.cambiarVista.__insAdminWrapped) return;
    const _orig = window.cambiarVista;
    window.cambiarVista = function (vista) {
      const paneIns = document.getElementById('vista-admin-insumos');
      const btnIns = document.getElementById('nav-admin-insumos');
      const btnAlm = document.getElementById('nav-admin-almacenes');

      if (vista === 'admin_insumos') {
        document.querySelectorAll('[id^="vista-"]').forEach(el => {
          if (el.id !== 'vista-admin-insumos') el.classList.add('hidden');
        });
        if (paneIns) paneIns.classList.remove('hidden');

        document.querySelectorAll('[id^="nav-"]').forEach(b => {
          if (b.id !== 'nav-admin-insumos') {
            b.classList.remove('bg-brand-teal', 'bg-sky-700', 'text-white', 'font-bold', 'shadow-sm');
          }
        });
        if (btnAlm && _aiNavInactiveCls) {
          btnAlm.className = _aiNavInactiveCls;
        }
        if (btnIns) {
          btnIns.className = (_aiNavInactiveCls || 'w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium')
            .replace(/\btext-slate-\d+\b/g, '')
            .replace(/\bhover:bg-slate-\d+\b/g, '') + ' bg-brand-teal text-white font-bold shadow-sm';
        }
        if (typeof window.toggleMobileSidebar === 'function') {
          window.toggleMobileSidebar(false);
        }
        window.cargarMapaInsumosAdmin(false);
        return;
      }

      if (paneIns) paneIns.classList.add('hidden');
      if (btnIns && _aiNavInactiveCls) {
        btnIns.className = _aiNavInactiveCls;
      }
      return _orig.apply(this, arguments);
    };
    window.cambiarVista.__insAdminWrapped = true;
  }

  async function _verificarYMontarBotonAdmin() {
    if (_aiMounted) return;
    const navAdmin = document.getElementById('nav-admin');
    if (!navAdmin) return;

    try {
      const res = await fetch('/api/auth/me', { credentials: 'same-origin' });
      if (!res.ok) return;
      const data = await res.json();
      const rol = String(data?.user?.rol || data?.rol || '').toUpperCase();
      const vistasLive = data?.user?.permisos?.vistas;
      const permitidoAi = Array.isArray(vistasLive)
        ? vistasLive.includes('admin_insumos')
        : (rol === 'ADMIN_MAESTRO');
      if (!permitidoAi) {
        _aiAuthChecked = true;
        return;
      }
    } catch (_) {
      return;
    }

    if (document.getElementById('nav-admin-insumos')) {
      _aiMounted = true;
      return;
    }

    const btn = navAdmin.cloneNode(false);
    btn.id = 'nav-admin-insumos';
    btn.type = 'button';
    btn.classList.remove('hidden', 'bg-brand-teal', 'bg-sky-700', 'text-white', 'shadow-sm');
    btn.style.display = '';
    _aiNavInactiveCls = btn.className;
    btn.removeAttribute('onclick');
    btn.addEventListener('click', function () {
      _instalarWrapperCambiarVista();
      window.cambiarVista('admin_insumos');
    });
    btn.innerHTML =
      '<svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">' +
      '<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M20 7l-8-4-8 4m16 0l-8 4m8-4v10l-8 4m0-10L4 7m8 4v10M4 7v10l8 4"/>' +
      '</svg>' +
      '<span class="truncate">Insumos y Logistica (Admin)</span>';

    const anchorNav = document.getElementById('nav-admin-almacenes') || navAdmin;
    anchorNav.insertAdjacentElement('afterend', btn);
    _aiMounted = true;
    _instalarWrapperCambiarVista();
  }

  window._debouncedCargarAdminIns = function () {
    clearTimeout(_aiTimer);
    _aiTimer = setTimeout(() => window.cargarMapaInsumosAdmin(false), 300);
  };

  window.seleccionarCatInsumosAdmin = function (cat) {
    _aiCat = cat || '';
    _pintarBotonesCat();
    const selLf = document.getElementById('ai-f-lf');
    if (selLf) selLf.value = '';
    window.cargarMapaInsumosAdmin(false);
  };

  window.seleccionarSedeInsumosAdmin = function (sedeKey) {
    const sel = document.getElementById('ai-f-sede');
    if (!sel) return;
    sel.value = (sel.value === sedeKey) ? '' : sedeKey;
    const selAlm = document.getElementById('ai-f-almacen');
    if (selAlm) selAlm.value = '';
    window.cargarMapaInsumosAdmin(false);
  };

  window.seleccionarAlmInsumosAdmin = function (almKey) {
    const sel = document.getElementById('ai-f-almacen');
    if (!sel) return;
    sel.value = (sel.value === almKey) ? '' : almKey;
    window.cargarMapaInsumosAdmin(false);
  };

  window.seleccionarFilaMatrizInsumos = function (modo, val) {
    if (modo === 'categoria') {
      _aiCat = (_aiCat === val) ? '' : val;
      _pintarBotonesCat();
    } else {
      const selLf = document.getElementById('ai-f-lf');
      if (selLf) selLf.value = (selLf.value === val) ? '' : val;
    }
    window.cargarMapaInsumosAdmin(false);
  };

  window.aplicarControlUbicAdmin = function (ctrl) {
    const sel = document.getElementById('ai-f-ctrl');
    if (!sel) return;
    sel.value = (sel.value === ctrl) ? '' : ctrl;
    window.cargarMapaInsumosAdmin(false);
  };

  window.limpiarFiltrosAdminIns = function () {
    _aiCat = '';
    _pintarBotonesCat();
    ['ai-f-sede', 'ai-f-almacen', 'ai-f-lf', 'ai-f-ctrl', 'ai-f-buscar'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.value = '';
    });
    const chkAf = document.getElementById('ai-f-af');
    if (chkAf) chkAf.checked = true;
    window.cargarMapaInsumosAdmin(false);
  };

  window.cargarMapaInsumosAdmin = async function (refrescarErp = false) {
    const tbSkus = document.getElementById('ai-tbody-skus');
    if (tbSkus) {
      tbSkus.innerHTML = '<tr><td colspan="16" class="p-4 text-center text-slate-500">Calculando distribucion de insumos, materiales de oficina y logistica...</td></tr>';
    }

    const qs = new URLSearchParams({
      categoria: _aiCat,
      linea_familia: document.getElementById('ai-f-lf')?.value || '',
      sede: document.getElementById('ai-f-sede')?.value || '',
      almacen: document.getElementById('ai-f-almacen')?.value || '',
      control_ubic: document.getElementById('ai-f-ctrl')?.value || '',
      agrupar_matriz: document.getElementById('ai-f-agrupar')?.value || 'linea_familia',
      incluir_activo_fijo: document.getElementById('ai-f-af')?.checked ? '1' : '0',
      buscar: document.getElementById('ai-f-buscar')?.value || '',
      refrescar_erp: refrescarErp ? '1' : '0',
      limit: '400',
    }).toString();

    try {
      const res = await fetch('/api/admin/insumos-valorizado?' + qs, { credentials: 'same-origin' });
      if (res.status === 403 || res.status === 401) {
        if (tbSkus) tbSkus.innerHTML = '<tr><td colspan="16" class="p-4 text-center text-rose-600 font-bold">Acceso restringido exclusivamente a ADMIN_MAESTRO.</td></tr>';
        return;
      }
      const data = await res.json();
      if (!data || !data.ok) return;
      _aiCache = data;
      _renderMapaInsumosAdmin(data);
    } catch (err) {
      console.error('Error cargando Mapa Insumos Admin:', err);
      if (tbSkus) tbSkus.innerHTML = '<tr><td colspan="16" class="p-4 text-center text-rose-600">Error consultando distribucion de insumos.</td></tr>';
    }
  };

  function _renderMapaInsumosAdmin(data) {
    const k = data.kpis || {};
    const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };

    setTxt('ai-kpi-total', _usd(k.valor_total_usd, 0));
    setTxt('ai-kpi-skus', `${Number(k.total_skus || 0).toLocaleString('en-US')} codigos | ${Number(k.total_unidades || 0).toLocaleString('en-US')} und.`);
    setTxt('ai-kpi-lima', _usd(k.valor_lima_usd, 0));
    setTxt('ai-kpi-lima-pct', `${k.pct_lima || 0}% del stock logistica`);
    setTxt('ai-kpi-prov', _usd(k.valor_provincias_usd, 0));
    setTxt('ai-kpi-prov-pct', `${k.pct_provincias || 0}% en sedes provincia`);
    setTxt('ai-kpi-log-usd', _usd(k.valor_alm_logistica_usd, 0));
    setTxt('ai-kpi-log-cnt', `${Number(k.skus_alm_logistica || 0).toLocaleString('en-US')} codigos en alm. logistica`);
    setTxt('ai-kpi-mez-usd', _usd(k.valor_mezclado_rep_usd, 0));
    setTxt('ai-kpi-mez-cnt', `${Number(k.skus_mezclados_rep || 0).toLocaleString('en-US')} codigos en alm. repuestos`);

    // Repoblar selects preservando valor
    const selSede = document.getElementById('ai-f-sede');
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

    const selAlm = document.getElementById('ai-f-almacen');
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

    const selLf = document.getElementById('ai-f-lf');
    if (selLf && Array.isArray(data.lineas_familia_catalogo)) {
      const vAct = selLf.value;
      selLf.innerHTML = '<option value="">Todas las Lineas / Familias ERP</option>';
      data.lineas_familia_catalogo.forEach(lf => {
        const opt = document.createElement('option');
        opt.value = lf;
        opt.textContent = lf;
        selLf.appendChild(opt);
      });
      if (data.lineas_familia_catalogo.includes(vAct)) selLf.value = vAct;
    }

    // 1A. Tabla Sedes
    const sedes = data.resumen_sedes || [];
    const sedeSel = selSede ? selSede.value : '';
    setTxt('ai-cnt-sedes', `${sedes.length} sedes con stock`);
    const tbSedes = document.getElementById('ai-tbody-sedes');
    if (tbSedes) {
      tbSedes.innerHTML = sedes.map(s => {
        const cls = (sedeSel === s.sede) ? 'bg-sky-50 font-semibold' : 'hover:bg-slate-50';
        const regBadge = s.region === 'PROVINCIA'
          ? '<span class="ml-1 px-1.5 py-0.5 rounded text-[9px] font-bold bg-emerald-100 text-emerald-800">PROV</span>'
          : (s.region === 'TRANSITO' ? '<span class="ml-1 px-1.5 py-0.5 rounded text-[9px] font-bold bg-amber-100 text-amber-800">TRANS</span>' : '');
        return `<tr onclick="seleccionarSedeInsumosAdmin('${_esc(s.sede)}')" class="cursor-pointer ${cls}">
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
    setTxt('ai-cnt-alms', `${alms.length} almacenes con insumos/logistica`);
    const tbAlms = document.getElementById('ai-tbody-alms');
    if (tbAlms) {
      tbAlms.innerHTML = alms.map(a => {
        const cls = (almSel === a.almacen) ? 'bg-sky-50 font-semibold' : 'hover:bg-slate-50';
        const badgeTipo = a.tipo_almacen === 'LOGISTICA'
          ? '<span class="px-1.5 py-0.5 rounded text-[9px] font-bold bg-slate-200 text-slate-700">LOGISTICA</span>'
          : '<span class="px-1.5 py-0.5 rounded text-[9px] font-bold bg-rose-100 text-rose-800">REP. MEZCLADO</span>';
        return `<tr onclick="seleccionarAlmInsumosAdmin('${_esc(a.almacen)}')" class="cursor-pointer ${cls}">
          <td class="px-2.5 py-1.5 font-mono font-bold text-slate-900 whitespace-nowrap">${_esc(a.almacen)}</td>
          <td class="px-2.5 py-1.5 whitespace-nowrap">${badgeTipo}</td>
          <td class="px-2.5 py-1.5 text-slate-600 whitespace-nowrap">${_esc(a.sede_label)}</td>
          <td class="px-2.5 py-1.5 text-right">${Number(a.skus).toLocaleString('en-US')}</td>
          <td class="px-2.5 py-1.5 text-right">${Number(a.unidades).toLocaleString('en-US')}</td>
          <td class="px-2.5 py-1.5 text-right font-bold text-slate-900 whitespace-nowrap">${_usd(a.valor_usd, 0)}</td>
        </tr>`;
      }).join('') || '<tr><td colspan="6" class="p-4 text-center text-slate-500">Sin almacenes.</td></tr>';
    }

    // 2. Matriz Division x Sede
    const mat = data.matriz_grupos || [];
    const modoMat = data.agrupar_matriz || 'linea_familia';
    const lfSel = selLf ? selLf.value : '';
    setTxt('ai-cnt-matriz', `${mat.length} divisiones`);
    const tbMat = document.getElementById('ai-tbody-matriz');
    if (tbMat) {
      tbMat.innerHTML = mat.map(m => {
        const isSel = (modoMat === 'categoria') ? (_aiCat === m.filter_val) : (lfSel === m.filter_val);
        const cls = isSel ? 'bg-sky-50 font-semibold' : 'hover:bg-slate-50';
        const valEsc = _esc(m.filter_val).replace(/'/g, "\\'");
        return `<tr onclick="seleccionarFilaMatrizInsumos('${modoMat}','${valEsc}')" class="cursor-pointer ${cls}">
          <td class="px-2.5 py-1.5 font-bold text-slate-900 whitespace-nowrap sticky left-0 bg-white border-r border-slate-200 max-w-[260px] truncate" title="${_esc(m.grupo)}">${_esc(m.grupo)}</td>
          <td class="px-2 py-1.5 text-right">${Number(m.skus).toLocaleString('en-US')}</td>
          <td class="px-2 py-1.5 text-right font-bold text-slate-900 bg-slate-50 whitespace-nowrap">${_usd(m.valor_total_usd, 0)}</td>
          <td class="px-2 py-1.5 text-right whitespace-nowrap">${_usdCell(m.LIMA_ATE)}</td>
          <td class="px-2 py-1.5 text-right whitespace-nowrap">${_usdCell(m.LIMA_BARBADILLO)}</td>
          <td class="px-2 py-1.5 text-right whitespace-nowrap">${_usdCell(m.LIMA_STACLARA)}</td>
          <td class="px-2 py-1.5 text-right whitespace-nowrap">${_usdCell(m.LIMA_UTILES_OTR)}</td>
          <td class="px-2 py-1.5 text-right text-emerald-700 font-semibold whitespace-nowrap">${_usdCell(m.AREQUIPA)}</td>
          <td class="px-2 py-1.5 text-right text-emerald-700 font-semibold whitespace-nowrap">${_usdCell(m.TRUJILLO)}</td>
          <td class="px-2 py-1.5 text-right text-emerald-700 font-semibold whitespace-nowrap">${_usdCell(m.PIURA)}</td>
          <td class="px-2 py-1.5 text-right text-emerald-700 font-semibold whitespace-nowrap">${_usdCell(m.CHICLAYO)}</td>
          <td class="px-2 py-1.5 text-right text-emerald-700 font-semibold whitespace-nowrap">${_usdCell(m.AYACUCHO)}</td>
          <td class="px-2 py-1.5 text-right text-emerald-700 font-semibold whitespace-nowrap">${_usdCell(m.CHINCHA)}</td>
          <td class="px-2 py-1.5 text-right text-amber-700 whitespace-nowrap">${_usdCell(m.TRANSITO_INTERM)}</td>
          <td class="px-2 py-1.5 text-right text-rose-700 font-semibold whitespace-nowrap">${_usdCell(m.valor_mezclado_usd)}</td>
        </tr>`;
      }).join('') || '<tr><td colspan="15" class="p-4 text-center text-slate-500">Sin divisiones para los filtros actuales.</td></tr>';
    }

    // 3. Padron de Codigos
    const items = data.items || [];
    setTxt('ai-cnt-skus', `Mostrando ${items.length} de ${Number(k.skus_filtrados || items.length).toLocaleString('en-US')} codigos (CSV exporta el 100%)`);
    const tbSkus = document.getElementById('ai-tbody-skus');
    if (tbSkus) {
      tbSkus.innerHTML = items.map(it => {
        const ubCls = it.en_alm_rep ? 'bg-rose-100 text-rose-800' : 'bg-slate-100 text-slate-700';
        return `<tr class="hover:bg-slate-50">
          <td class="px-2 py-1.5 max-w-[230px]">
            <div class="font-mono font-bold text-slate-900">${_esc(it.sku)}</div>
            <div class="text-[10px] text-slate-500 truncate" title="${_esc(it.descripcion)}">${_esc(it.descripcion)}</div>
          </td>
          <td class="px-2 py-1.5 whitespace-nowrap">${_badgeCat(it.categoria, it.categoria_label)}</td>
          <td class="px-2 py-1.5 max-w-[170px]">
            <div class="font-semibold text-slate-800 truncate">${_esc(it.linea)}</div>
            <div class="text-[10px] text-slate-500 truncate">${_esc(it.familia)}</div>
          </td>
          <td class="px-2 py-1.5 text-center whitespace-nowrap"><span class="px-1.5 py-0.5 rounded text-[9px] font-bold ${ubCls}">${_esc(it.ubicacion_tipo)}</span></td>
          <td class="px-2 py-1.5 text-right text-slate-600 whitespace-nowrap">${_usd(it.costo_unit_usd, 2)}</td>
          <td class="px-2 py-1.5 text-right font-bold text-slate-900 whitespace-nowrap">${_usd(it.valor_total_usd, 2)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_ate, false)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_barbadillo, false)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_staclara, false)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_utiles_otr, false)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_arequipa, true)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_trujillo, true)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_piura, true)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_chiclayo, true)}</td>
          <td class="px-2 py-1.5 text-right">${_qtyCell(it.qty_ayacucho, true)}</td>
          <td class="px-2 py-1.5 font-mono text-[10px] text-slate-600 max-w-[260px] break-words">${_esc(it.almacenes_detalle)}</td>
        </tr>`;
      }).join('') || '<tr><td colspan="16" class="p-4 text-center text-slate-500">Sin codigos para los filtros seleccionados.</td></tr>';
    }
  }

  window.exportarInsumosAdminCSV = function (tipo) {
    const qs = new URLSearchParams({
      tipo: tipo || 'codigos',
      categoria: _aiCat,
      linea_familia: document.getElementById('ai-f-lf')?.value || '',
      sede: document.getElementById('ai-f-sede')?.value || '',
      almacen: document.getElementById('ai-f-almacen')?.value || '',
      control_ubic: document.getElementById('ai-f-ctrl')?.value || '',
      agrupar_matriz: document.getElementById('ai-f-agrupar')?.value || 'linea_familia',
      incluir_activo_fijo: document.getElementById('ai-f-af')?.checked ? '1' : '0',
      buscar: document.getElementById('ai-f-buscar')?.value || '',
    }).toString();
    window.location.href = '/api/admin/insumos-valorizado/export-csv?' + qs;
  };

  function _iniciarMontaje() {
    _instalarWrapperCambiarVista();
    _verificarYMontarBotonAdmin();
    let intentos = 0;
    const iv = setInterval(() => {
      intentos += 1;
      _instalarWrapperCambiarVista();
      if (!_aiMounted && !_aiAuthChecked) {
        _verificarYMontarBotonAdmin();
      }
      if (_aiMounted || intentos >= 25) {
        clearInterval(iv);
      }
    }, 650);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _iniciarMontaje);
  } else {
    _iniciarMontaje();
  }
})();
