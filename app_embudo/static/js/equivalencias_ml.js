(function () {
  let _eqTab = 'buscar';
  let _eqTimer = null;
  let _eqMounted = false;
  let _eqAuthChecked = false;
  let _eqNavInactiveCls = '';
  let _eqResumenLoaded = false;
  let _eqEsAdminMaestro = false;
  let _eqGrupoActualLider = '';
  let _eqGrupoActualId = '';

  const _ROLES_PERMITIDOS = ['ADMIN_MAESTRO', 'GERENCIA_REPUESTOS', 'JEFE_COMERCIAL'];

  function _esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function _usd(n, dec = 0) {
    return '$' + Number(n || 0).toLocaleString('en-US', { minimumFractionDigits: dec, maximumFractionDigits: dec });
  }

  function _badgePresentacion(pres) {
    if (!pres) return '';
    return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-indigo-100 text-indigo-900">ENVASE: ${_esc(pres)}</span>`;
  }

  function _badgeOrigen(orig, conf) {
    const cTxt = conf ? ` ${Number(conf).toFixed(0)}%` : '';
    if (orig === 'VALIDADO_HUMANO') {
      return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-200 text-emerald-950">VALIDADO 100%</span>`;
    }
    if (orig === 'ERP_OFICIAL' || orig === 'ERP_ALTERNATIVO' || orig === 'ERP_RELACIONAL') {
      return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-sky-100 text-sky-900">ERP OFICIAL${cTxt}</span>`;
    }
    if (orig === 'HIBRIDO_ERP_IA') {
      return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-900">HIBRIDO ERP+IA</span>`;
    }
    if (orig === 'RAIZ_OEM' || orig === 'NUMERO_PARTE') {
      return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-900">RAIZ OEM${cTxt}</span>`;
    }
    if (orig === 'LIDER') {
      return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-brand-dark text-white">SKU LIDER</span>`;
    }
    return `<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800">IA SKLEARN${cTxt}</span>`;
  }

  function _instalarWrapperCambiarVista() {
    if (typeof window.cambiarVista !== 'function' || window.cambiarVista.__eqMlWrapped) return;
    const _orig = window.cambiarVista;
    window.cambiarVista = function (vista) {
      const paneEq = document.getElementById('vista-equivalencias-ml');
      const btnEq = document.getElementById('nav-equivalencias-ml');

      if (vista === 'equivalencias_ml') {
        document.querySelectorAll('[id^="vista-"]').forEach(el => {
          if (el.id !== 'vista-equivalencias-ml') el.classList.add('hidden');
        });
        if (paneEq) paneEq.classList.remove('hidden');

        document.querySelectorAll('[id^="nav-"]').forEach(b => {
          if (b.id !== 'nav-equivalencias-ml') {
            b.classList.remove('bg-brand-teal', 'bg-sky-700', 'text-white', 'font-bold', 'shadow-sm');
          }
        });
        if (btnEq) {
          btnEq.className = (_eqNavInactiveCls || 'w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium')
            .replace(/\btext-slate-\d+\b/g, '')
            .replace(/\bhover:bg-slate-\d+\b/g, '') + ' bg-brand-teal text-white font-bold shadow-sm';
        }
        if (typeof window.toggleMobileSidebar === 'function') {
          window.toggleMobileSidebar(false);
        }
        if (!_eqResumenLoaded) {
          window.cargarTablaEquivalencias();
        }
        return;
      }

      if (paneEq) paneEq.classList.add('hidden');
      if (btnEq && _eqNavInactiveCls) {
        btnEq.className = _eqNavInactiveCls;
      }
      return _orig.apply(this, arguments);
    };
    window.cambiarVista.__eqMlWrapped = true;
  }

  async function _verificarYMontarBoton() {
    if (_eqMounted) return;
    const navBase = document.getElementById('nav-admin');
    if (!navBase) return;

    let rolUsuario = '';
    try {
      const res = await fetch('/api/auth/me', { credentials: 'same-origin' });
      if (!res.ok) return;
      const data = await res.json();
      rolUsuario = String(data?.user?.rol || data?.rol || '').toUpperCase();
      const vistasLive = data?.user?.permisos?.vistas;
      const permitidoEq = Array.isArray(vistasLive)
        ? vistasLive.includes('equivalencias_ml')
        : _ROLES_PERMITIDOS.includes(rolUsuario);
      if (!permitidoEq) {
        _eqAuthChecked = true;
        return;
      }
    } catch (_) {
      return;
    }

    _eqEsAdminMaestro = (rolUsuario === 'ADMIN_MAESTRO');
    if (!_eqEsAdminMaestro) {
      ['eq-btn-reentrenar', 'eq-btn-sync-erp', 'eq-form-feedback-admin'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.classList.add('hidden');
      });
    }

    if (document.getElementById('nav-equivalencias-ml')) {
      _eqMounted = true;
      return;
    }

    const btn = navBase.cloneNode(false);
    btn.id = 'nav-equivalencias-ml';
    btn.type = 'button';
    btn.classList.remove('hidden', 'bg-brand-teal', 'bg-sky-700', 'text-white', 'shadow-sm');
    _eqNavInactiveCls = btn.className;
    btn.removeAttribute('onclick');
    btn.addEventListener('click', function () {
      _instalarWrapperCambiarVista();
      window.cambiarVista('equivalencias_ml');
    });
    btn.innerHTML =
      '<svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">' +
      '<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13.828 10.172a4 4 0 00-5.656 0l-4 4a4 4 0 105.656 5.656l1.102-1.101m-.758-4.899a4 4 0 005.656 0l4-4a4 4 0 00-5.656-5.656l-1.1 1.1"/>' +
      '</svg>' +
      '<span class="truncate">Equivalencias IA (SKUs)</span>';

    const anchor = document.getElementById('nav-admin-precios-mg')
      || document.getElementById('nav-admin-insumos')
      || document.getElementById('nav-admin-almacenes')
      || navBase;
    anchor.insertAdjacentElement('afterend', btn);
    _eqMounted = true;
    _instalarWrapperCambiarVista();
  }

  window.cambiarTabEquivalencias = function (tab) {
    _eqTab = tab || 'buscar';
    ['buscar', 'rescate', 'arbitraje', 'familias', 'feedback'].forEach(t => {
      const b = document.getElementById('eq-tab-' + t);
      if (!b) return;
      b.className = (t === _eqTab)
        ? 'px-3 py-1.5 rounded-lg text-xs font-bold bg-brand-dark text-white'
        : 'px-3 py-1.5 rounded-lg text-xs font-bold bg-white text-slate-700 border border-slate-200 hover:bg-slate-100';
    });

    const pBuscar = document.getElementById('eq-pane-buscar');
    const pTablas = document.getElementById('eq-pane-tablas');
    const pFeed = document.getElementById('eq-pane-feedback');
    const bFeat = document.getElementById('eq-box-features');

    if (pBuscar) pBuscar.classList.toggle('hidden', _eqTab !== 'buscar');
    if (pTablas) pTablas.classList.toggle('hidden', _eqTab === 'buscar' || _eqTab === 'feedback');
    if (pFeed) pFeed.classList.toggle('hidden', _eqTab !== 'feedback');
    if (bFeat) bFeat.classList.toggle('hidden', _eqTab !== 'familias');

    if (_eqTab !== 'buscar') {
      window.cargarTablaEquivalencias();
    }
  };

  window.probarQueryEquiv = function (q) {
    const inp = document.getElementById('eq-q-input');
    if (inp) inp.value = q;
    const selP = document.getElementById('eq-q-pack');
    if (selP) selP.value = '';
    window.cambiarTabEquivalencias('buscar');
    window.ejecutarBusquedaEquivalencias();
  };

  window._debouncedTablaEquiv = function () {
    clearTimeout(_eqTimer);
    _eqTimer = setTimeout(() => window.cargarTablaEquivalencias(), 300);
  };

  function _pintarKPIsModelo(m, feedbackList) {
    if (!m) return;
    const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
    setTxt('eq-badge-auc', `ROC-AUC ${Number(m.roc_auc || 0).toFixed(3)}`);
    setTxt(
      'eq-subtitulo',
      `${m.algoritmo || 'sklearn v2'} | Entrenado: ${m.entrenado_en || '-'} (${m.duracion_seg || 0}s) | Pares evaluados: ${Number(m.pares_candidatos_evaluados || 0).toLocaleString('en-US')}`
    );
    setTxt('eq-kpi-grupos', `${Number(m.total_grupos || 0).toLocaleString('en-US')} familias`);
    setTxt('eq-kpi-skus-unif', `${Number(m.skus_unificados || 0).toLocaleString('en-US')} SKUs equivalentes`);
    setTxt('eq-kpi-rescate-usd', _usd(m.caja_rescatable_total_usd, 0));
    setTxt('eq-kpi-rescate-cnt', `${Number(m.casos_rescate_skus || 0).toLocaleString('en-US')} agotados con hermano en stock`);
    setTxt('eq-kpi-arb-cnt', `${Number(m.grupos_arbitraje || 0).toLocaleString('en-US')} familias`);
    setTxt('eq-kpi-heredable', `${Number(m.grupos_precio_heredable || 0).toLocaleString('en-US')} con precio $0 heredable`);
    setTxt('eq-kpi-canib', `${Number(m.grupos_canibalizacion || 0).toLocaleString('en-US')} familias`);
    setTxt('eq-kpi-links-desglose', `ERP: ${m.links_erp_oficial || 0} | OEM: ${m.links_raiz_oem || 0} | IA: ${m.links_descubiertos_ia || 0}`);
    setTxt('eq-kpi-metricas', `AUC ${Number(m.roc_auc || 0).toFixed(3)} | PR ${Number(m.pr_auc || 0).toFixed(3)}`);
    setTxt('eq-kpi-indexados', `${Number(m.skus_indexados || 0).toLocaleString('en-US')} SKUs | ${m.reglas_feedback_humano || 0} reglas humanas`);

    const fBars = document.getElementById('eq-features-bars');
    if (fBars && Array.isArray(m.top_features)) {
      fBars.innerHTML = m.top_features.map(f => {
        const pct = Math.min(100, Math.round((Number(f.importancia || 0)) * 100));
        return `<div class="bg-white border border-slate-200 rounded px-2.5 py-1.5">
          <div class="flex justify-between font-semibold text-slate-700"><span>${_esc(f.feature)}</span><span>${pct}%</span></div>
          <div class="w-full bg-slate-200 h-1.5 rounded mt-1"><div class="bg-brand-teal h-1.5 rounded" style="width:${Math.max(6, pct)}%"></div></div>
        </div>`;
      }).join('');
    }

    const tbFb = document.getElementById('eq-tbody-feedback');
    if (tbFb && Array.isArray(feedbackList)) {
      tbFb.innerHTML = feedbackList.map(fb => {
        const badge = fb.decision === 'CONFIRMAR'
          ? '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800">CONFIRMAR (+1)</span>'
          : '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-800">SEPARAR (-1)</span>';
        const btnDel = _eqEsAdminMaestro
          ? `<button type="button" onclick="enviarFeedbackPar('${_esc(fb.sku_a)}','${_esc(fb.sku_b)}','ELIMINAR','')" class="px-2 py-0.5 rounded bg-slate-200 text-slate-700 hover:bg-slate-300 text-[10px] font-bold">Borrar</button>`
          : '-';
        return `<tr class="hover:bg-slate-50">
          <td class="px-3 py-1.5 font-mono font-bold text-slate-900">${_esc(fb.sku_a)}</td>
          <td class="px-3 py-1.5 font-mono font-bold text-slate-900">${_esc(fb.sku_b)}</td>
          <td class="px-3 py-1.5">${badge}</td>
          <td class="px-3 py-1.5 text-slate-600">${_esc(fb.usuario || '-')}</td>
          <td class="px-3 py-1.5 text-slate-600">${_esc(fb.motivo || '-')}</td>
          <td class="px-3 py-1.5 text-slate-500 whitespace-nowrap">${_esc(fb.creado_en || '-')}</td>
          <td class="px-3 py-1.5 text-center">${btnDel}</td>
        </tr>`;
      }).join('') || '<tr><td colspan="7" class="p-4 text-center text-slate-500">Aun no hay reglas manuales registradas. Usa los botones Confirmar o Separar en cualquier busqueda o familia.</td></tr>';
    }
  }

  window.enviarFeedbackPar = async function (skuA, skuB, decision, motivo) {
    if (!skuA || !skuB) return;
    try {
      const res = await fetch('/api/admin/equivalencias/feedback', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ sku_a: skuA, sku_b: skuB, decision, motivo: motivo || '' }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        alert(data?.detail || 'No se pudo guardar la regla.');
        return;
      }
      if (_eqGrupoActualId && !document.getElementById('eq-modal-grupo')?.classList.contains('hidden')) {
        window.abrirDetalleGrupoEquiv(_eqGrupoActualId);
      }
      if (_eqTab === 'buscar') {
        const q = (document.getElementById('eq-q-input')?.value || '').trim();
        if (q) window.ejecutarBusquedaEquivalencias();
      } else {
        window.cargarTablaEquivalencias();
      }
    } catch (err) {
      console.error('Error enviando feedback:', err);
    }
  };

  window.guardarFeedbackManualForm = function () {
    const sa = (document.getElementById('eq-fb-skua')?.value || '').trim();
    const sb = (document.getElementById('eq-fb-skub')?.value || '').trim();
    const dec = document.getElementById('eq-fb-dec')?.value || 'CONFIRMAR';
    const mot = (document.getElementById('eq-fb-motivo')?.value || '').trim();
    if (!sa || !sb) {
      alert('Ingresa ambos SKUs.');
      return;
    }
    window.enviarFeedbackPar(sa, sb, dec, mot);
    document.getElementById('eq-fb-skua').value = '';
    document.getElementById('eq-fb-skub').value = '';
    document.getElementById('eq-fb-motivo').value = '';
  };

  window.ejecutarBusquedaEquivalencias = async function () {
    const q = (document.getElementById('eq-q-input')?.value || '').trim();
    const box = document.getElementById('eq-q-results');
    const lat = document.getElementById('eq-q-latencia');
    if (!q) return;

    if (box) box.innerHTML = '<div class="p-4 text-center text-xs text-slate-500">Consultando indice vectorial scikit-learn v2...</div>';
    const soloSt = document.getElementById('eq-q-solostock')?.checked ? '1' : '0';
    const packCls = document.getElementById('eq-q-pack')?.value || '';

    try {
      const res = await fetch('/api/admin/equivalencias/buscar?' + new URLSearchParams({ q, solo_con_stock: soloSt, pack_clase: packCls, limit: '20' }), { credentials: 'same-origin' });
      const data = await res.json();
      if (!data || !data.ok) return;
      if (lat) lat.textContent = `${data.resultados.length} coincidencias limpias en ${data.ms} ms`;

      if (!data.resultados.length) {
        box.innerHTML = '<div class="p-6 text-center text-xs text-slate-500 border border-slate-200 rounded-lg">Sin coincidencias para la consulta y filtro de presentacion seleccionados.</div>';
        return;
      }

      box.innerHTML = data.resultados.map(r => {
        const presBadge = _badgePresentacion(r.presentacion);
        const taxBadge = r.taxonomia_foton ? `<span class="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-slate-100 text-slate-700">${_esc(r.taxonomia_foton)}</span>` : '';
        const qgbBadge = r.norma_estandar ? `<span class="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-amber-50 text-amber-800">${_esc(r.norma_estandar)}</span>` : '';
        const stCls = r.stock_disp > 0 ? 'text-emerald-700 font-bold' : 'text-rose-700 font-bold';

        let hermanosHtml = '';
        if (r.hermanos && r.hermanos.length) {
          hermanosHtml = `
            <div class="mt-2.5 pt-2.5 border-t border-slate-200 space-y-1.5">
              <div class="flex items-center justify-between">
                <span class="text-[10px] font-bold text-slate-600 uppercase">Codigos Equivalentes Misma Presentacion (${r.hermanos.length}) - Stock Total Familia: ${r.stock_disp_grupo}</span>
                <button type="button" onclick="abrirDetalleGrupoEquiv('${_esc(r.grupo_id)}')" class="text-[11px] font-bold text-brand-teal hover:underline">Ver Matriz Completa (${_esc(r.grupo_id)})</button>
              </div>
              <div class="grid grid-cols-1 md:grid-cols-2 gap-2">
                ${r.hermanos.map(h => {
                  const btnsAdmin = _eqEsAdminMaestro ? `
                    <div class="flex items-center justify-end gap-1 mt-1">
                      <button type="button" title="Confirmar equivalencia (Active Learning)" onclick="enviarFeedbackPar('${_esc(r.sku)}','${_esc(h.sku)}','CONFIRMAR','Validado en buscador')" class="px-1.5 py-0.5 rounded text-[9px] font-bold bg-emerald-100 text-emerald-800 hover:bg-emerald-200">Confirmar</button>
                      <button type="button" title="Separar este SKU de la familia" onclick="enviarFeedbackPar('${_esc(r.sku)}','${_esc(h.sku)}','SEPARAR','Separado en buscador')" class="px-1.5 py-0.5 rounded text-[9px] font-bold bg-rose-100 text-rose-800 hover:bg-rose-200">Separar</button>
                    </div>` : '';
                  return `
                  <div class="flex items-center justify-between gap-2 bg-slate-50 border border-slate-200 rounded px-2.5 py-1.5 text-[11px]">
                    <div class="min-w-0">
                      <div class="flex flex-wrap items-center gap-1.5">
                        <span class="font-mono font-bold text-slate-900">${_esc(h.sku)}</span>
                        ${_badgeOrigen(h.fuente, h.confianza_pct)}
                        ${_badgePresentacion(h.presentacion)}
                      </div>
                      <div class="text-[10px] text-slate-500 truncate mt-0.5" title="${_esc(h.descripcion)}">${_esc(h.descripcion)}</div>
                      <div class="font-mono text-[10px] text-slate-600 truncate">${_esc(h.almacenes || 'Sin saldo')}</div>
                    </div>
                    <div class="text-right shrink-0">
                      <div class="${h.stock_disp > 0 ? 'font-bold text-emerald-700' : 'text-slate-400'}">Disp: ${h.stock_disp}</div>
                      <div class="text-[10px] text-slate-600">Costo: ${_usd(h.costo_usd, 2)} | Lista: ${h.precio_usd > 0 ? _usd(h.precio_usd, 2) : '$0'}</div>
                      ${btnsAdmin}
                    </div>
                  </div>`;
                }).join('')}
              </div>
            </div>`;
        } else {
          hermanosHtml = `<div class="mt-1.5 text-[10px] text-slate-400">Sin otros codigos equivalentes registrados para esta presentacion especifica.</div>`;
        }

        return `<div class="border border-slate-200 rounded-lg p-3 hover:border-slate-300 bg-white">
          <div class="flex flex-wrap items-start justify-between gap-2">
            <div class="space-y-0.5">
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-mono text-xs font-bold text-slate-900">${_esc(r.sku)}</span>
                ${r.numero_parte ? `<span class="text-[10px] font-mono bg-slate-100 px-1.5 py-0.5 rounded text-slate-700">OEM: ${_esc(r.numero_parte)}</span>` : ''}
                <span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-slate-100 text-slate-700">${_esc(r.modo_match)} (${r.score_busqueda_pct}%)</span>
                ${presBadge} ${taxBadge} ${qgbBadge}
              </div>
              <div class="text-xs font-semibold text-slate-800">${_esc(r.descripcion)}</div>
              <div class="text-[10px] text-slate-500">${_esc(r.linea_desc)} | Almacenes: <span class="font-mono text-slate-700">${_esc(r.almacenes_detalle || 'Agotado (0)')}</span></div>
            </div>
            <div class="text-right text-xs space-y-0.5">
              <div class="${stCls}">Stock Disp: ${r.stock_disp}</div>
              <div class="text-[11px] text-slate-700">Costo: <b>${_usd(r.costo_usd, 2)}</b> | Global: <b>${r.precio_global_usd > 0 ? _usd(r.precio_global_usd, 2) : '$0.00'}</b> ${r.mg_lista_pct !== null ? `(${r.mg_lista_pct}%)` : ''}</div>
            </div>
          </div>
          ${hermanosHtml}
        </div>`;
      }).join('');
    } catch (err) {
      console.error('Error buscando equivalencias:', err);
      if (box) box.innerHTML = '<div class="p-4 text-center text-xs text-rose-600">Error consultando el buscador de equivalencias.</div>';
    }
  };

  window.cargarTablaEquivalencias = async function () {
    const vista = (_eqTab === 'buscar' || _eqTab === 'feedback') ? 'rescate' : _eqTab;
    const tbody = document.getElementById('eq-tbody-dinamico');
    const thead = document.getElementById('eq-thead-dinamico');
    if (tbody && _eqTab !== 'buscar' && _eqTab !== 'feedback') {
      tbody.innerHTML = '<tr><td colspan="10" class="p-4 text-center text-slate-500">Cargando analisis de equivalencias v2...</td></tr>';
    }

    const qs = new URLSearchParams({
      vista,
      linea: document.getElementById('eq-f-linea')?.value || '',
      pack_clase: document.getElementById('eq-f-pack')?.value || '',
      origen: document.getElementById('eq-f-origen')?.value || '',
      buscar: document.getElementById('eq-f-buscar')?.value || '',
      limit: '350',
    }).toString();

    try {
      const res = await fetch('/api/admin/equivalencias/resumen?' + qs, { credentials: 'same-origin' });
      const data = await res.json();
      if (!data || !data.ok) return;
      _eqResumenLoaded = true;
      _pintarKPIsModelo(data.modelo, data.feedback_humano);

      const selLin = document.getElementById('eq-f-linea');
      if (selLin && Array.isArray(data.lineas_catalogo)) {
        const vAct = selLin.value;
        selLin.innerHTML = '<option value="">Todas las Lineas Comerciales</option>';
        data.lineas_catalogo.forEach(l => {
          const opt = document.createElement('option');
          opt.value = l;
          opt.textContent = l;
          selLin.appendChild(opt);
        });
        if (data.lineas_catalogo.includes(vAct)) selLin.value = vAct;
      }

      if (_eqTab === 'buscar' || _eqTab === 'feedback') return;

      const items = data.items || [];
      const cntEl = document.getElementById('eq-cnt-tabla');
      if (cntEl) cntEl.textContent = `Mostrando ${items.length} registros`;

      if (vista === 'rescate') {
        thead.innerHTML = `<tr>
          <th class="px-2.5 py-2">Grupo</th>
          <th class="px-2.5 py-2">SKU Agotado (Stock 0)</th>
          <th class="px-2.5 py-2">Envase</th>
          <th class="px-2.5 py-2 text-right">Demanda Hist.</th>
          <th class="px-2.5 py-2">SKU Equivalente con Saldo</th>
          <th class="px-2.5 py-2 text-right">Disp. Hermano</th>
          <th class="px-2.5 py-2">Almacenes Disponibles</th>
          <th class="px-2.5 py-2 text-right">Costo / Precio</th>
          <th class="px-2.5 py-2 text-center">Vinculo</th>
          <th class="px-2.5 py-2 text-right">Caja Rescatable</th>
        </tr>`;
        tbody.innerHTML = items.map(it => `<tr onclick="abrirDetalleGrupoEquiv('${_esc(it.grupo_id)}')" class="cursor-pointer hover:bg-slate-50">
          <td class="px-2.5 py-1.5 font-mono font-bold text-brand-teal whitespace-nowrap">${_esc(it.grupo_id)}</td>
          <td class="px-2.5 py-1.5 max-w-[200px]">
            <div class="font-mono font-bold text-rose-700">${_esc(it.sku_agotado)}</div>
            <div class="text-[10px] text-slate-500 truncate">${_esc(it.desc_agotado)}</div>
          </td>
          <td class="px-2.5 py-1.5 whitespace-nowrap">${_badgePresentacion(it.presentacion) || '<span class="text-slate-300">-</span>'}</td>
          <td class="px-2.5 py-1.5 text-right whitespace-nowrap">${it.cots_hist} cots / ${it.und_2026} und</td>
          <td class="px-2.5 py-1.5 max-w-[200px]">
            <div class="font-mono font-bold text-emerald-700">${_esc(it.sku_disponible)}</div>
            <div class="text-[10px] text-slate-500 truncate">${_esc(it.desc_disponible)}</div>
          </td>
          <td class="px-2.5 py-1.5 text-right font-bold text-emerald-700">${it.stock_disp_hermano}</td>
          <td class="px-2.5 py-1.5 font-mono text-[10px] text-slate-600 max-w-[190px] truncate" title="${_esc(it.almacenes_hermano)}">${_esc(it.almacenes_hermano)}</td>
          <td class="px-2.5 py-1.5 text-right whitespace-nowrap">${_usd(it.costo_hermano_usd, 2)} / <b>${_usd(it.precio_hermano_usd, 2)}</b></td>
          <td class="px-2.5 py-1.5 text-center whitespace-nowrap">${_badgeOrigen(it.tipo_origen, it.confianza_pct)}</td>
          <td class="px-2.5 py-1.5 text-right font-bold text-emerald-700 whitespace-nowrap">${_usd(it.caja_rescatable_usd, 0)}</td>
        </tr>`).join('') || '<tr><td colspan="10" class="p-4 text-center text-slate-500">Sin casos de rescate para los filtros actuales.</td></tr>';
      } else {
        thead.innerHTML = `<tr>
          <th class="px-2.5 py-2">Grupo</th>
          <th class="px-2.5 py-2">SKU Lider / Descripcion</th>
          <th class="px-2.5 py-2">Envase</th>
          <th class="px-2.5 py-2">Linea</th>
          <th class="px-2.5 py-2 text-center">Origen</th>
          <th class="px-2.5 py-2 text-right">SKUs (c/Stock)</th>
          <th class="px-2.5 py-2 text-right">Valor Stock</th>
          <th class="px-2.5 py-2 text-right">Rango Costo USD</th>
          <th class="px-2.5 py-2 text-right">Rango Precio Global</th>
          <th class="px-2.5 py-2">Codigos Hermanos (Disp.)</th>
        </tr>`;
        tbody.innerHTML = items.map(g => {
          const herBadge = g.tiene_heredable ? '<span class="ml-1 px-1.5 py-0.5 rounded text-[9px] font-bold bg-sky-100 text-sky-800">$0 HEREDABLE</span>' : '';
          return `<tr onclick="abrirDetalleGrupoEquiv('${_esc(g.grupo_id)}')" class="cursor-pointer hover:bg-slate-50">
            <td class="px-2.5 py-1.5 font-mono font-bold text-brand-teal whitespace-nowrap">${_esc(g.grupo_id)}</td>
            <td class="px-2.5 py-1.5 max-w-[220px]">
              <div class="font-mono font-bold text-slate-900">${_esc(g.sku_lider)}${herBadge}</div>
              <div class="text-[10px] text-slate-500 truncate">${_esc(g.descripcion_lider)}</div>
            </td>
            <td class="px-2.5 py-1.5 whitespace-nowrap">${_badgePresentacion(g.presentacion_grupo) || '<span class="text-slate-300">-</span>'}</td>
            <td class="px-2.5 py-1.5 text-slate-700 whitespace-nowrap">${_esc(g.linea_lider)}</td>
            <td class="px-2.5 py-1.5 text-center whitespace-nowrap">${_badgeOrigen(g.tipo_origen, g.confianza_pct)}</td>
            <td class="px-2.5 py-1.5 text-right font-semibold">${g.n_skus} (${g.skus_con_stock})</td>
            <td class="px-2.5 py-1.5 text-right font-bold text-slate-900 whitespace-nowrap">${_usd(g.valor_stock_usd, 0)}</td>
            <td class="px-2.5 py-1.5 text-right whitespace-nowrap">
              <div>${_usd(g.costo_min_usd, 2)} - ${_usd(g.costo_max_usd, 2)}</div>
              ${g.spread_costo_pct > 0 ? `<div class="text-[10px] font-bold ${g.spread_costo_pct >= 35 ? 'text-rose-700' : 'text-slate-400'}">+${g.spread_costo_pct}%</div>` : ''}
            </td>
            <td class="px-2.5 py-1.5 text-right whitespace-nowrap">
              <div>${_usd(g.precio_min_usd, 2)} - ${_usd(g.precio_max_usd, 2)}</div>
              ${g.spread_precio_pct > 0 ? `<div class="text-[10px] font-bold ${g.spread_precio_pct >= 25 ? 'text-amber-700' : 'text-slate-400'}">+${g.spread_precio_pct}%</div>` : ''}
            </td>
            <td class="px-2.5 py-1.5 font-mono text-[10px] text-slate-600 max-w-[240px] break-words">${_esc(g.skus_resumen)}</td>
          </tr>`;
        }).join('') || '<tr><td colspan="10" class="p-4 text-center text-slate-500">Sin familias equivalentes para los filtros seleccionados.</td></tr>';
      }
    } catch (err) {
      console.error('Error cargando resumen de equivalencias:', err);
    }
  };

  window.abrirDetalleGrupoEquiv = async function (gid) {
    if (!gid) return;
    _eqGrupoActualId = gid;
    const modal = document.getElementById('eq-modal-grupo');
    if (modal) modal.classList.remove('hidden');

    try {
      const res = await fetch(`/api/admin/equivalencias/grupo/${encodeURIComponent(gid)}`, { credentials: 'same-origin' });
      if (res.status === 404) {
        window.cerrarModalGrupoEquiv();
        window.cargarTablaEquivalencias();
        return;
      }
      const data = await res.json();
      if (!data || !data.ok) return;
      const g = data.grupo;
      _eqGrupoActualLider = g.sku_lider;

      document.getElementById('eq-mod-titulo').textContent = `Familia Unificada ${g.grupo_id} - ${g.n_skus} SKUs (${g.linea_lider})`;
      document.getElementById('eq-mod-sub').textContent = `Presentacion: ${g.presentacion_grupo || 'Estandar'} | Stock Total: ${g.stock_disp_total} disp. | Valor Kardex: ${_usd(g.valor_stock_usd, 2)} | Spread Costo: ${g.spread_costo_pct}% | Spread Precio: ${g.spread_precio_pct}%`;

      document.getElementById('eq-mod-tbody-miembros').innerHTML = (data.miembros || []).map(m => {
        const extraTax = [m.presentacion ? `Envase: ${m.presentacion}` : '', m.taxonomia_foton, m.norma_estandar].filter(Boolean).join(' | ');
        const precioTxt = m.precio_global_usd > 0
          ? _usd(m.precio_global_usd, 2)
          : `<span class="text-sky-700 font-bold">$0.00 (Sug: ${_usd(g.precio_max_usd, 2)})</span>`;

        const accionesHtml = (!_eqEsAdminMaestro || m.es_lider)
          ? '<span class="text-slate-400 text-[10px]">Base</span>'
          : `<div class="inline-flex gap-1">
              <button type="button" onclick="enviarFeedbackPar('${_esc(_eqGrupoActualLider)}','${_esc(m.sku)}','CONFIRMAR','Validado en modal')" class="px-1.5 py-0.5 rounded bg-emerald-100 text-emerald-800 hover:bg-emerald-200 text-[10px] font-bold">Confirmar</button>
              <button type="button" onclick="enviarFeedbackPar('${_esc(_eqGrupoActualLider)}','${_esc(m.sku)}','SEPARAR','Separado en modal')" class="px-1.5 py-0.5 rounded bg-rose-100 text-rose-800 hover:bg-rose-200 text-[10px] font-bold">Separar</button>
            </div>`;

        return `<tr class="${m.es_lider ? 'bg-slate-50' : ''}">
          <td class="px-2.5 py-1.5 font-mono font-bold text-slate-900 whitespace-nowrap">${_esc(m.sku)}</td>
          <td class="px-2.5 py-1.5 whitespace-nowrap">${_badgeOrigen(m.fuente_vinculo, m.confianza_pct)}</td>
          <td class="px-2.5 py-1.5">
            <div class="font-semibold text-slate-800">${_esc(m.descripcion)}</div>
            ${extraTax ? `<div class="text-[10px] text-brand-teal font-semibold">${_esc(extraTax)}</div>` : ''}
          </td>
          <td class="px-2.5 py-1.5 text-right font-bold ${m.stock_disp > 0 ? 'text-emerald-700' : 'text-rose-700'}">${m.stock_disp}</td>
          <td class="px-2.5 py-1.5 text-right">${_usd(m.costo_usd, 2)}</td>
          <td class="px-2.5 py-1.5 text-right font-semibold">${precioTxt}</td>
          <td class="px-2.5 py-1.5 font-mono text-[10px] text-slate-600">${_esc(m.almacenes_detalle || 'Sin stock')}</td>
          <td class="px-2.5 py-1.5 text-center whitespace-nowrap">${accionesHtml}</td>
        </tr>`;
      }).join('');

      document.getElementById('eq-mod-pares').innerHTML = (data.pares || []).map(p =>
        `<span class="px-2 py-1 rounded bg-slate-100 border border-slate-200 font-mono text-slate-800">${_esc(p.sku_a)} &harr; ${_esc(p.sku_b)} ${_badgeOrigen(p.fuente, p.confianza_pct)}</span>`
      ).join('');
    } catch (err) {
      console.error('Error abriendo grupo:', err);
    }
  };

  window.cerrarModalGrupoEquiv = function () {
    const modal = document.getElementById('eq-modal-grupo');
    if (modal) modal.classList.add('hidden');
  };

  window.reentrenarModeloEquivalencias = async function (syncSpring) {
    const btn = document.getElementById(syncSpring ? 'eq-btn-sync-erp' : 'eq-btn-reentrenar');
    const txtOrig = btn ? btn.textContent : '';
    if (btn) {
      btn.disabled = true;
      btn.textContent = syncSpring ? 'Sincronizando Spring y Entrenando...' : 'Re-entrenando IA v2...';
    }
    try {
      const res = await fetch(`/api/admin/equivalencias/reentrenar?sync_spring=${syncSpring ? 1 : 0}`, { method: 'POST', credentials: 'same-origin' });
      const data = await res.json();
      if (data && data.ok) {
        _pintarKPIsModelo(data.modelo, null);
        if (_eqTab === 'buscar') {
          const q = (document.getElementById('eq-q-input')?.value || '').trim();
          if (q) window.ejecutarBusquedaEquivalencias();
        } else {
          window.cargarTablaEquivalencias();
        }
      }
    } catch (err) {
      console.error('Error reentrenando modelo:', err);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = txtOrig;
      }
    }
  };

  window.exportarEquivalenciasCSV = function (tipo) {
    const qs = new URLSearchParams({
      tipo: tipo || 'rescate',
      linea: document.getElementById('eq-f-linea')?.value || '',
      pack_clase: document.getElementById('eq-f-pack')?.value || '',
      origen: document.getElementById('eq-f-origen')?.value || '',
      buscar: document.getElementById('eq-f-buscar')?.value || '',
    }).toString();
    window.location.href = '/api/admin/equivalencias/export-csv?' + qs;
  };

  function _iniciar() {
    _instalarWrapperCambiarVista();
    _verificarYMontarBoton();
    let intentos = 0;
    const iv = setInterval(() => {
      intentos += 1;
      _instalarWrapperCambiarVista();
      if (!_eqMounted && !_eqAuthChecked) {
        _verificarYMontarBoton();
      }
      if (_eqMounted || intentos >= 25) {
        clearInterval(iv);
      }
    }, 700);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _iniciar);
  } else {
    _iniciar();
  }
})();
