(function () {
  function _zonaPermitidaJefeOC(userObj) {
    let u = userObj;
    if (!u) {
      try { u = JSON.parse(localStorage.getItem('tc_auth_user') || 'null'); }
      catch (_) { u = null; }
    }
    const rol = String((u && u.rol) || '').trim().toUpperCase();
    const ubi = String((u && (u.ubi_scope || u.region || u.zona)) || '').trim().toUpperCase();
    return { rol, ubi, esJefeZonaSurNorte: rol === 'JEFE_ZONA' && (ubi === 'SUR' || ubi === 'NORTE') };
  }

  const ROLES_OC = ['ADMIN_MAESTRO', 'GERENCIA_REPUESTOS', 'JEFE_ABASTECIMIENTO', 'JEFE_COMERCIAL'];
  let _panelCreado = false;
  let _lastData = null;
  let _estadoActivo = 'pendientes'; // 'pendientes' | 'vencidas' | 'parciales' | 'historico' | 'aduana' | 'todos'
  let _tipoActivo = 'todos'; // 'todos' | 'importacion' | 'local'
  let _viaSel = '';
  let _almSel = '';
  let _areaSel = '';
  let _areaConsultaSel = '';
  let _diasVentana = 365;
  let _busqueda = '';
  let _soloRepuestos = true;
  let _soloConPedidos = false;
  let _vistaModo = 'ordenes'; // 'ordenes' | 'items' | 'proveedores'
  let _paginaActual = 1;
  let _porPagina = 25;
  let _sortCol = '';
  let _sortDir = 'desc';
  let _rqEstadoFiltro = 'todas'; // 'todas' | 'sin_oc' | 'con_oc' | 'pend_apr' | 'PR' | 'RV' | 'RE' | 'AP' | 'CO' | 'CE'
  let _creadorRqSel = '';
  let _debounceTimer = null;
  let _abortCtrl = null;

  function _esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function _fmtCant(v) {
    const n = Number(v || 0);
    return Number.isInteger(n)
      ? n.toLocaleString('en-US')
      : n.toLocaleString('en-US', { minimumFractionDigits: 1, maximumFractionDigits: 2 });
  }

  function _fmtUsd(v) {
    return '$' + Number(v || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function _usuarioPuedeVerOC(userObj) {
    let u = userObj;
    if (!u) {
      try { u = JSON.parse(localStorage.getItem('tc_auth_user') || 'null'); }
      catch (_) { u = null; }
    }
    if (u && u.permisos && Array.isArray(u.permisos.vistas)) {
      return u.permisos.vistas.includes('ordenes_compra');
    }
    const info = _zonaPermitidaJefeOC(u);
    return ROLES_OC.includes(info.rol) || info.esJefeZonaSurNorte;
  }

  function _badgeEstadoOC(obj) {
    const sem = String(obj.semaforo || 'en_plazo');
    const lbl = _esc(obj.estado_lbl || 'EN PLAZO');
    let main = '';
    if (sem === 'recibido') {
      main = `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-emerald-50 text-emerald-700 border-emerald-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    } else if (sem === 'vencida') {
      main = `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-rose-50 text-rose-700 border-rose-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    } else if (sem === 'parcial' || sem === 'alerta') {
      main = `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-amber-50 text-amber-800 border-amber-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    } else {
      main = `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-sky-50 text-sky-800 border-sky-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    }
    const subParts = [];
    if (obj.estado_oc_lbl && obj.estado_oc_lbl !== obj.estado_lbl) {
      subParts.push(`<span class="text-[9.5px] font-semibold text-slate-600">OC: ${_esc(obj.estado_oc_lbl)}</span>`);
    }
    if (obj.estado_rq_lbl && obj.estado_rq_lbl !== obj.estado_lbl) {
      const rqCls = obj.estado_rq_lbl === 'Completada' || obj.estado_rq_lbl === 'Cerrada'
        ? 'text-emerald-700'
        : (obj.estado_rq_lbl === 'Aprobada' ? 'text-indigo-700' : (obj.estado_rq_lbl === 'Rechazada' ? 'text-rose-700' : 'text-amber-700'));
      subParts.push(`<span class="text-[9.5px] font-semibold ${rqCls}">RQ: ${_esc(obj.estado_rq_lbl)}</span>`);
    }
    return subParts.length ? `<div class="flex flex-col items-center gap-0.5">${main}<div class="flex flex-wrap items-center justify-center gap-1 leading-tight">${subParts.join('<span class="text-slate-300">·</span>')}</div></div>` : main;
  }

  function _renderRqsOrigenCell(raw) {
    const tokens = String(raw || '').split('/').map(s => s.trim()).filter(s => /^[A-Za-z0-9]{4,15}$/.test(s));
    if (!tokens.length) return '<span class="text-slate-300">-</span>';
    if (tokens.length === 1) {
      const rq = tokens[0];
      return `<div class="flex items-center gap-1">
        <span class="text-indigo-700 font-semibold">${_esc(rq)}</span>
        <button type="button" data-oc-pdf="RQ-${_esc(rq)}" class="oc-pdf-btn px-1.5 py-0.5 rounded border border-indigo-300 bg-indigo-50 hover:bg-indigo-600 hover:text-white text-indigo-800 text-[9px] font-extrabold transition" title="Ver PDF de RQ ${_esc(rq)}">PDF</button>
      </div>`;
    }
    const vis = tokens.slice(0, 2);
    const extra = tokens.slice(2);
    const pill = rq => `<button type="button" data-oc-pdf="RQ-${_esc(rq)}" class="oc-pdf-btn inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-indigo-300 bg-indigo-50 hover:bg-indigo-600 hover:text-white text-indigo-800 text-[9.5px] font-bold transition" title="Ver PDF de RQ ${_esc(rq)}">${_esc(rq)} <span class="text-[8.5px] font-extrabold opacity-80">PDF</span></button>`;
    const extraBtn = extra.length
      ? `<button type="button" class="oc-rq-more-btn px-1.5 py-0.5 rounded bg-slate-100 hover:bg-slate-200 border border-slate-300 text-slate-700 text-[9px] font-bold" title="Ver todas las RQs: ${_esc(tokens.join(', '))}" data-rqs-extra="${_esc(extra.join(','))}">+${extra.length} más</button>`
      : '';
    return `<div class="flex flex-wrap items-center gap-1 max-w-[195px]">${vis.map(pill).join('')}${extraBtn}</div>`;
  }

  function _bindMultiRqButtons(root) {
    if (!root) return;
    root.querySelectorAll('.oc-rq-more-btn').forEach(btn => {
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        const extra = String(btn.getAttribute('data-rqs-extra') || '').split(',').filter(Boolean);
        const wrap = btn.parentElement;
        if (!wrap) return;
        extra.forEach(rq => {
          const b = document.createElement('button');
          b.type = 'button';
          b.setAttribute('data-oc-pdf', `RQ-${rq}`);
          b.className = 'oc-pdf-btn inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-indigo-300 bg-indigo-50 hover:bg-indigo-600 hover:text-white text-indigo-800 text-[9.5px] font-bold transition';
          b.title = `Ver PDF de RQ ${rq}`;
          b.innerHTML = `${_esc(rq)} <span class="text-[8.5px] font-extrabold opacity-80">PDF</span>`;
          b.addEventListener('click', () => abrirVisorPdfOC(`RQ-${rq}`, false));
          wrap.insertBefore(b, btn);
        });
        btn.remove();
      });
    });
  }

  function _badgeTipoOC(tipo) {
    return tipo === 'IMPORTACION'
      ? '<span class="inline-flex items-center px-1.5 py-0.5 rounded-md bg-indigo-50 border border-indigo-200 text-indigo-800 text-[9.5px] font-extrabold tracking-wide whitespace-nowrap">IMP · FOR</span>'
      : '<span class="inline-flex items-center px-1.5 py-0.5 rounded-md bg-teal-50 border border-teal-200 text-teal-800 text-[9.5px] font-extrabold tracking-wide whitespace-nowrap">LOC · REPOS.</span>';
  }

  function _sortIcon(col) {
    if (_sortCol !== col) return '<span class="ml-0.5 opacity-35 text-[9px]">↕</span>';
    return _sortDir === 'asc'
      ? '<span class="ml-0.5 text-sky-300 text-[9px]">▲</span>'
      : '<span class="ml-0.5 text-sky-300 text-[9px]">▼</span>';
  }

  function _aplicarSortLista(arr, getters) {
    if (!_sortCol || !getters[_sortCol]) return arr;
    const fn = getters[_sortCol];
    const dir = _sortDir === 'asc' ? 1 : -1;
    return arr.slice().sort((a, b) => {
      const va = fn(a), vb = fn(b);
      if (typeof va === 'number' && typeof vb === 'number') return (va - vb) * dir;
      return String(va || '').localeCompare(String(vb || ''), 'es', { numeric: true }) * dir;
    });
  }

  function _poblarCreadoresRqOC(ordenes) {
    const sel = document.getElementById('oc-sel-creador');
    if (!sel) return;
    const cnt = {};
    (ordenes || []).forEach(o => {
      const nom = String(o.creador_rq || '').trim();
      if (!nom) return;
      cnt[nom] = (cnt[nom] || 0) + 1;
    });
    const lista = Object.keys(cnt).sort((a, b) => a.localeCompare(b, 'es'));
    let html = `<option value="">Creador RQ: Todos (${lista.length})</option>`;
    lista.forEach(nom => {
      html += `<option value="${_esc(nom)}">${_esc(nom)} (${cnt[nom]})</option>`;
    });
    if (_creadorRqSel && !cnt[_creadorRqSel]) {
      html += `<option value="${_esc(_creadorRqSel)}">${_esc(_creadorRqSel)} (0)</option>`;
    }
    sel.innerHTML = html;
    sel.value = _creadorRqSel;
  }

  function _filtrarListaRqClient(arr) {
    if (_estadoActivo === 'aduana') return arr;
    const creadUp = String(_creadorRqSel || '').trim().toUpperCase();
    return arr.filter(x => {
      if (creadUp) {
        const cRow = String(x.creador_rq || '').trim().toUpperCase();
        if (cRow !== creadUp) return false;
      }
      if (_rqEstadoFiltro === 'todas') return true;
      const tieneOc = Boolean(x.tiene_oc || (x.nro_oc_doc && x.nro_oc_doc !== 'SIN OC'));
      const est = String(x.estado_cab || '').toUpperCase();
      const estRq = String(x.estado_rq_cod || x.estado_cab || '').toUpperCase();
      const matchEst = _estadoActivo === 'requisiciones' ? est : `${est}|${estRq}`;
      if (_rqEstadoFiltro === 'con_oc') return tieneOc;
      if (_rqEstadoFiltro === 'sin_oc') return !tieneOc && est === 'AP';
      if (_rqEstadoFiltro === 'PR') return matchEst.includes('PR');
      if (_rqEstadoFiltro === 'RV') return matchEst.includes('RV');
      if (_rqEstadoFiltro === 'RE') return matchEst.includes('RE');
      if (_rqEstadoFiltro === 'AP') return matchEst.includes('AP');
      if (_rqEstadoFiltro === 'CO') return matchEst.includes('CO');
      if (_rqEstadoFiltro === 'CE') return matchEst.includes('CE');
      if (_rqEstadoFiltro === 'pend_apr') return !tieneOc && (est === 'RV' || est === 'PR');
      return true;
    });
  }

  function _bindSortHeaders(thead) {
    if (!thead) return;
    thead.querySelectorAll('[data-oc-sort]').forEach(th => {
      th.addEventListener('click', () => {
        const col = th.getAttribute('data-oc-sort');
        if (_sortCol === col) {
          _sortDir = _sortDir === 'asc' ? 'desc' : 'asc';
        } else {
          _sortCol = col;
          _sortDir = 'desc';
        }
        _paginaActual = 1;
        renderTablaOC();
      });
    });
  }

  let _ocModalActualNro = '';
  let _pdfBlobUrlActual = '';
  let _pdfFnameActual = 'Orden_Compra.pdf';

  function _revocarPdfBlob() {
    if (_pdfBlobUrlActual) {
      try { URL.revokeObjectURL(_pdfBlobUrlActual); } catch (_) {}
      _pdfBlobUrlActual = '';
    }
  }

  function _asegurarModalVisorPdfOC() {
    if (document.getElementById('modal-visor-pdf-oc')) return;
    const modal = document.createElement('div');
    modal.id = 'modal-visor-pdf-oc';
    modal.className = 'hidden';
    modal.innerHTML = `
      <div class="oc-pdf-sheet" role="dialog" aria-modal="true" aria-labelledby="mpdf-titulo">
        <div class="oc-pdf-header">
          <div class="flex items-center gap-3 min-w-0">
            <div class="w-9 h-9 rounded-xl bg-rose-500/20 border border-rose-400/35 flex items-center justify-center shrink-0">
              <svg class="w-5 h-5 text-rose-200" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z"/></svg>
            </div>
            <div class="min-w-0">
              <div class="flex flex-wrap items-center gap-2">
                <span id="mpdf-tipo-badge" class="px-2 py-0.5 rounded-md bg-sky-500/25 border border-sky-300/35 text-sky-100 text-[10px] font-extrabold uppercase tracking-wider">PDF · SPRING ERP</span>
                <span class="text-[10px] text-slate-300">ESC para cerrar</span>
              </div>
              <h3 id="mpdf-titulo" class="text-sm sm:text-base font-extrabold tracking-tight text-white truncate mt-0.5">Documento</h3>
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <button type="button" id="mpdf-btn-tab" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-white/20 bg-white/10 hover:bg-white/20 text-xs font-semibold text-white transition">
              <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14"/></svg>
              <span>Abrir pestaña</span>
            </button>
            <button type="button" id="mpdf-btn-descargar" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-extrabold text-white transition shadow">
              <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M7 10l5 5m0 0l5-5m-5 5V3"/></svg>
              <span>Descargar PDF</span>
            </button>
            <button type="button" id="mpdf-cerrar" class="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-xs font-extrabold text-white transition shadow">Cerrar &times;</button>
          </div>
        </div>
        <div id="mpdf-contenedor" class="oc-pdf-body">
          <div class="text-xs text-slate-600 font-medium">Generando documento PDF oficial desde Spring ERP...</div>
        </div>
      </div>
    `;
    document.body.appendChild(modal);

    const cerrar = () => {
      modal.classList.add('hidden');
      const cont = document.getElementById('mpdf-contenedor');
      if (cont) cont.innerHTML = '';
      _revocarPdfBlob();
    };
    document.getElementById('mpdf-cerrar').addEventListener('click', cerrar);
    modal.addEventListener('click', (e) => { if (e.target === modal) cerrar(); });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !modal.classList.contains('hidden')) cerrar();
    });

    document.getElementById('mpdf-btn-tab').addEventListener('click', () => {
      if (_pdfBlobUrlActual) window.open(_pdfBlobUrlActual, '_blank', 'noopener');
    });
    document.getElementById('mpdf-btn-descargar').addEventListener('click', () => {
      if (!_pdfBlobUrlActual) return;
      const a = document.createElement('a');
      a.href = _pdfBlobUrlActual;
      a.download = _pdfFnameActual;
      document.body.appendChild(a);
      a.click();
      a.remove();
    });
  }

  async function abrirVisorPdfOC(nroOrden, soloDescargar = false) {
    const nro = String(nroOrden || '').trim();
    if (!nro || nro.startsWith('ALM-') || nro === 'SIN OC') return;

    const esRQ = nro.toUpperCase().startsWith('RQ-');
    const cleanId = esRQ ? nro.slice(3) : nro;
    const fname = esRQ ? `RQ_${cleanId}.pdf` : `OC_${cleanId}.pdf`;

    if (soloDescargar) {
      if (typeof window.mostrarToast === 'function') window.mostrarToast(`Descargando ${fname}...`, 'info');
      try {
        const token = localStorage.getItem('tc_auth_token') || '';
        const headers = token ? { Authorization: `Bearer ${token}` } : {};
        const res = await fetch(`/api/ordenes-compra/orden/${encodeURIComponent(nro)}/pdf?download=1`, { headers });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = fname;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 10000);
      } catch (err) {
        if (typeof window.mostrarToast === 'function') window.mostrarToast(`No se pudo descargar PDF: ${err.message || err}`, 'error');
      }
      return;
    }

    _asegurarModalVisorPdfOC();
    _revocarPdfBlob();
    _pdfFnameActual = fname;

    const modal = document.getElementById('modal-visor-pdf-oc');
    const tit = document.getElementById('mpdf-titulo');
    const bdg = document.getElementById('mpdf-tipo-badge');
    const cont = document.getElementById('mpdf-contenedor');
    modal.classList.remove('hidden');
    if (bdg) {
      bdg.textContent = esRQ
        ? 'REQUISICIÓN (RQ) · SPRING ERP'
        : (nro.toUpperCase().startsWith('FOR') ? 'IMPORTACIÓN (FOR) · PDF' : 'COMPRA LOCAL · PDF');
    }
    tit.textContent = esRQ ? `Requisición de Compra ${cleanId}` : `Orden de Compra N° ${nro}`;
    cont.innerHTML = `
      <div class="flex flex-col items-center gap-3 p-8 text-center">
        <div class="w-10 h-10 rounded-full border-4 border-sky-200 border-t-sky-700 animate-spin"></div>
        <div class="text-sm font-bold text-slate-800">Generando vista previa oficial...</div>
        <div class="text-xs text-slate-500">Consultando Spring ERP en vivo (${_esc(nro)})</div>
      </div>`;

    try {
      const token = localStorage.getItem('tc_auth_token') || '';
      const headers = token ? { Authorization: `Bearer ${token}` } : {};
      const res = await fetch(`/api/ordenes-compra/orden/${encodeURIComponent(nro)}/pdf`, { headers });
      if (!res.ok) {
        let msg = `HTTP ${res.status}`;
        try { const j = await res.json(); if (j.detail) msg = j.detail; } catch (_) {}
        throw new Error(msg);
      }
      const rawBlob = await res.blob();
      const pdfBlob = new Blob([rawBlob], { type: 'application/pdf' });
      _pdfBlobUrlActual = URL.createObjectURL(pdfBlob);
      cont.innerHTML = `<iframe src="${_pdfBlobUrlActual}#toolbar=1&navpanes=0&view=FitH" title="Vista previa PDF ${_esc(nro)}"></iframe>`;
    } catch (err) {
      cont.innerHTML = `
        <div class="p-8 text-center space-y-2 max-w-md bg-white rounded-xl border border-rose-200 shadow-sm">
          <div class="text-sm font-extrabold text-rose-700">No se pudo cargar el documento PDF</div>
          <div class="text-xs text-slate-600">${_esc(err.message || err)}</div>
          <button type="button" id="mpdf-retry-btn" class="mt-2 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold">Reintentar</button>
        </div>`;
      const rt = document.getElementById('mpdf-retry-btn');
      if (rt) rt.addEventListener('click', () => abrirVisorPdfOC(nro, false));
    }
  }

  function _asegurarModalDetalleOC() {
    if (document.getElementById('modal-detalle-oc')) return;
    const modal = document.createElement('div');
    modal.id = 'modal-detalle-oc';
    modal.className = 'hidden';
    modal.innerHTML = `
      <div class="oc-det-sheet" role="dialog" aria-modal="true">
        <div class="oc-det-header">
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <span id="moc-badge" class="px-2 py-0.5 rounded-md bg-white/15 border border-white/25 text-white text-[10px] font-bold uppercase tracking-wider">ORDEN DE COMPRA</span>
              <span class="text-[10px] text-sky-100/80">ESC para cerrar</span>
            </div>
            <h3 id="moc-titulo" class="text-sm sm:text-base font-extrabold tracking-tight truncate mt-0.5">OC</h3>
            <p id="moc-subtitulo" class="text-[11px] text-sky-100/90 mt-0.5">-</p>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <button type="button" id="moc-btn-ver-pdf" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white/15 hover:bg-white/25 border border-white/25 text-xs font-bold text-white transition">
              <span>Ver PDF</span>
            </button>
            <button type="button" id="moc-btn-dl-pdf" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-bold text-white transition shadow">
              <span>Descargar PDF</span>
            </button>
            <button type="button" id="moc-cerrar" class="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-xs font-bold text-white transition shadow">Cerrar &times;</button>
          </div>
        </div>
        <div id="moc-body" class="p-4 sm:p-5 overflow-y-auto space-y-4 text-xs flex-1"></div>
      </div>
    `;
    document.body.appendChild(modal);
    const cerrarDet = () => modal.classList.add('hidden');
    document.getElementById('moc-cerrar').addEventListener('click', cerrarDet);
    document.getElementById('moc-btn-ver-pdf').addEventListener('click', () => { if (_ocModalActualNro) abrirVisorPdfOC(_ocModalActualNro, false); });
    document.getElementById('moc-btn-dl-pdf').addEventListener('click', () => { if (_ocModalActualNro) abrirVisorPdfOC(_ocModalActualNro, true); });
    modal.addEventListener('click', (e) => { if (e.target === modal) cerrarDet(); });
    document.addEventListener('keydown', (e) => {
      const pdfM = document.getElementById('modal-visor-pdf-oc');
      if (e.key === 'Escape' && !modal.classList.contains('hidden') && (!pdfM || pdfM.classList.contains('hidden'))) cerrarDet();
    });
  }

  async function abrirModalOrdenCompra(nroOrden) {
    const nro = String(nroOrden || '').trim();
    if (!nro || nro.startsWith('ALM-')) return;
    _ocModalActualNro = nro;
    _asegurarModalDetalleOC();
    const modal = document.getElementById('modal-detalle-oc');
    const body = document.getElementById('moc-body');
    const tit = document.getElementById('moc-titulo');
    const sub = document.getElementById('moc-subtitulo');
    const bdg = document.getElementById('moc-badge');

    modal.classList.remove('hidden');
    tit.textContent = `OC ${nro}`;
    sub.textContent = 'Consultando Spring ERP en vivo...';
    body.innerHTML = '<div class="py-10 text-center text-slate-400">Cargando lineas de compra y pedidos de clientes esperando...</div>';

    try {
      const res = await fetch(`/api/ordenes-compra/orden/${encodeURIComponent(nro)}`);
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.detail || `HTTP ${res.status}`);

      const c = data.cabecera || {};
      const lineas = data.lineas || [];
      const pedsCli = data.pedidos_clientes || [];
      const verCostos = Boolean(data.ver_costos);

      bdg.textContent = `${c.tipo_origen} · ${c.via_desc} · ESTADO ${c.estado}`;
      tit.textContent = `OC ${c.numero_orden} — ${c.proveedor}`;
      sub.textContent = `Almacen Destino: ${c.almacen_cod} (${c.almacen}) | Emision: ${c.fecha_emision} | Prometida: ${c.fecha_prometida || '-'}`;

      const pedHtml = pedsCli.length
        ? `
          <div class="rounded-xl border border-amber-200 bg-amber-50/70 p-3 space-y-2">
            <div class="flex items-center justify-between">
              <span class="text-xs font-extrabold text-amber-900">Pedidos de Clientes Esperando esta Llegada (${pedsCli.length} lineas)</span>
              <span class="text-[11px] font-semibold text-amber-800">Ordenados por fecha mas antigua</span>
            </div>
            <div class="overflow-x-auto max-h-44 overflow-y-auto border border-amber-200/80 rounded-lg bg-white">
              <table class="w-full text-[11px] text-left border-collapse">
                <thead class="bg-amber-100 text-amber-950 uppercase">
                  <tr>
                    <th class="px-2.5 py-1.5">Pedido</th>
                    <th class="px-2.5 py-1.5">Fecha</th>
                    <th class="px-2.5 py-1.5">Cliente</th>
                    <th class="px-2.5 py-1.5">SKU</th>
                    <th class="px-2.5 py-1.5">Almacen</th>
                    <th class="px-2.5 py-1.5 text-right">Por Atender</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-amber-100">
                  ${pedsCli.map(p => `
                    <tr>
                      <td class="px-2.5 py-1.5 font-mono font-bold text-slate-900">PE-${_esc(p.nro_pedido)}</td>
                      <td class="px-2.5 py-1.5 text-slate-600">${_esc(p.fecha)}</td>
                      <td class="px-2.5 py-1.5 text-slate-800 font-medium">${_esc(p.cliente)}</td>
                      <td class="px-2.5 py-1.5 font-mono font-semibold text-brand-dark">${_esc(p.codigo_repuesto)}</td>
                      <td class="px-2.5 py-1.5 font-mono text-slate-600">${_esc(p.almacen)}</td>
                      <td class="px-2.5 py-1.5 text-right font-extrabold text-amber-800">${_fmtCant(p.por_atender)}</td>
                    </tr>
                  `).join('')}
                </tbody>
              </table>
            </div>
          </div>
        `
        : '<div class="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-[11px] text-slate-500">Ningun pedido de cliente pendiente espera los SKUs de esta orden en este momento.</div>';

      const _esModRQ = String(c.numero_orden || '').toUpperCase().startsWith('RQ-');
      const _ocLinkDet = _esModRQ ? String(c.forma_pago_desc || '').replace('OC Vinc.:', '').trim() : String(c.numero_orden || '');
      const _rqLinkDet = String(c.requisicion_ref || '').trim();
      const _tieneAprDet = Boolean(c.aprobador_rq);
      const _tieneOcDet = Boolean(_ocLinkDet && _ocLinkDet !== 'SIN OC' && !_ocLinkDet.startsWith('Requisicion'));
      const _recDet = lineas.some(l => Number(l.cantidad_recibida || 0) > 0);
      const _stepCls = on => on ? 'bg-emerald-600 text-white border-emerald-700' : 'bg-slate-100 text-slate-500 border-slate-200';
      const stepperHtml = `
        <div class="flex flex-wrap items-center gap-2 p-2.5 rounded-xl bg-slate-50 border border-slate-200 text-[10.5px]">
          <span class="px-2.5 py-1 rounded-full border font-bold ${_stepCls(Boolean(_rqLinkDet))}">1. RQ ${_rqLinkDet ? _esc(_rqLinkDet.slice(0, 12)) : 'Directa'}</span>
          <span class="text-slate-400">→</span>
          <span class="px-2.5 py-1 rounded-full border font-bold ${_stepCls(_tieneAprDet)}">2. Aprobación${c.aprobador_rq ? ': ' + _esc(c.aprobador_rq.split(' ')[0]) : ''}</span>
          <span class="text-slate-400">→</span>
          <span class="px-2.5 py-1 rounded-full border font-bold ${_stepCls(_tieneOcDet)}">3. OC ${_tieneOcDet ? _esc(_ocLinkDet) : 'Pendiente'}</span>
          <span class="text-slate-400">→</span>
          <span class="px-2.5 py-1 rounded-full border font-bold ${_stepCls(_recDet)}">4. Recepción</span>
          <span class="ml-auto">${_badgeTipoOC(c.tipo_origen)}</span>
        </div>`;

      body.innerHTML = `
        ${stepperHtml}
        <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-2.5">
          <div class="rounded-xl border border-slate-200 bg-slate-50 p-2.5">
            <div class="text-[10px] font-bold uppercase text-slate-400">Proveedor / Asignado</div>
            <div class="text-xs font-extrabold text-slate-900 mt-0.5">${_esc(c.proveedor)}</div>
            <div class="text-[11px] text-slate-500 mt-0.5">Pago: <strong>${_esc(c.forma_pago || '-')}</strong> &middot; Mon: <strong>${_esc(c.moneda)}</strong></div>
          </div>
          <div class="rounded-xl border border-slate-200 bg-slate-50 p-2.5">
            <div class="text-[10px] font-bold uppercase text-slate-400">Fechas y Via</div>
            <div class="text-[11px] text-slate-700 mt-0.5">Emision: <strong>${_esc(c.fecha_emision)}</strong> &middot; Prom: <strong>${_esc(c.fecha_prometida || '-')}</strong></div>
            <div class="text-[11px] text-slate-500 mt-0.5">Via: <strong>${_esc(c.via_desc)}</strong> &middot; RQ Cab: <strong class="font-mono">${_esc(c.requisicion_ref || '-')}</strong></div>
          </div>
          <div class="rounded-xl border border-indigo-200 bg-indigo-50/40 p-2.5">
            <div class="text-[10px] font-bold uppercase text-indigo-700">Areas &amp; Responsables</div>
            <div class="text-[11px] text-slate-700 mt-0.5">Solicita: <strong>${_esc(c.area_solicitante || '-')}</strong> &rarr; <strong class="text-indigo-800">${_esc(c.area_consulta || '-')}</strong></div>
            <div class="text-[10.5px] text-slate-500 mt-0.5 truncate" title="RQ: ${_esc(c.creador_rq)} | Apr: ${_esc(c.aprobador_rq)} | Para: ${_esc(c.comprador_dirigido)}">
              ${c.creador_rq ? `RQ: <strong>${_esc(c.creador_rq)}</strong>` : ''} ${c.aprobador_rq ? `&middot; Apr: <strong class="text-emerald-700">${_esc(c.aprobador_rq)}</strong>` : ''}
            </div>
          </div>
          <div class="rounded-xl border border-slate-200 bg-slate-50 p-2.5">
            <div class="text-[10px] font-bold uppercase text-slate-400">Destino / Observaciones</div>
            <div class="text-xs font-bold text-brand-dark mt-0.5">${_esc(c.almacen_cod)} &mdash; ${_esc(c.almacen)}</div>
            <div class="text-[11px] text-slate-500 mt-0.5 truncate" title="${_esc(c.observaciones)}">${_esc(c.observaciones || '-')}</div>
          </div>
        </div>

        ${pedHtml}

        <div class="border border-slate-200 rounded-xl overflow-hidden">
          <div class="overflow-x-auto">
            <table class="w-full text-xs text-left border-collapse">
              <thead class="bg-slate-900 text-white text-[11px] uppercase">
                <tr>
                  <th class="px-2.5 py-2">#</th>
                  <th class="px-3 py-2">Codigo Repuesto</th>
                  <th class="px-2.5 py-2">RQ Origen</th>
                  <th class="px-3 py-2">Descripcion</th>
                  <th class="px-2.5 py-2 text-right">Pedida</th>
                  <th class="px-2.5 py-2 text-right">Recibida</th>
                  <th class="px-2.5 py-2 text-right">Pendiente</th>
                  <th class="px-2.5 py-2 text-right" title="Stock disponible hoy en el almacen destino">Disp. Destino</th>
                  <th class="px-2.5 py-2 text-right" title="Unidades esperadas por pedidos de clientes">Esp. Clientes</th>
                  ${verCostos ? '<th class="px-3 py-2 text-right">Valor Pend. USD</th>' : ''}
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100 bg-white">
                ${lineas.map(l => `
                  <tr class="hover:bg-sky-50/50">
                    <td class="px-2.5 py-2 font-mono text-slate-400">${l.secuencia}</td>
                    <td class="px-3 py-2 whitespace-nowrap">
                      <button type="button" data-moc-sku="${_esc(l.codigo_repuesto)}" class="moc-sku-btn font-mono font-bold text-brand-dark hover:text-brand-teal hover:underline">${_esc(l.codigo_repuesto)}</button>
                      <span class="ml-1 text-[10px] text-slate-400">${_esc(l.unidad)}</span>
                    </td>
                    <td class="px-2.5 py-2 whitespace-nowrap font-mono text-[11px]">
                      ${l.requisicion_ref && /^[A-Za-z0-9]{4,15}$/.test(String(l.requisicion_ref).trim())
                        ? `<button type="button" data-moc-rq-pdf="RQ-${_esc(String(l.requisicion_ref).trim())}" class="moc-rq-pdf-btn inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-indigo-50 hover:bg-indigo-600 hover:text-white border border-indigo-200 text-indigo-800 font-semibold transition">${_esc(l.requisicion_ref)} <span class="text-[8.5px] font-extrabold">PDF</span></button>`
                        : `<span class="text-indigo-700 font-semibold">${_esc(l.requisicion_ref || '-')}</span>`}
                    </td>
                    <td class="px-3 py-2 text-slate-800">${_esc(l.descripcion_repuesto)}</td>
                    <td class="px-2.5 py-2 text-right tabular-nums">${_fmtCant(l.cantidad_pedida)}</td>
                    <td class="px-2.5 py-2 text-right tabular-nums text-emerald-700 font-semibold">${_fmtCant(l.cantidad_recibida)}</td>
                    <td class="px-2.5 py-2 text-right tabular-nums font-extrabold ${l.cantidad_pendiente > 0 ? 'text-brand-teal' : 'text-slate-400'}">${_fmtCant(l.cantidad_pendiente)}</td>
                    <td class="px-2.5 py-2 text-right tabular-nums ${l.stock_disp_almacen > 0 ? 'text-slate-700' : 'text-rose-600 font-semibold'}">${_fmtCant(l.stock_disp_almacen)}</td>
                    <td class="px-2.5 py-2 text-right tabular-nums ${l.esperado_clientes > 0 ? 'text-amber-700 font-extrabold' : 'text-slate-400'}">${_fmtCant(l.esperado_clientes)}</td>
                    ${verCostos ? `<td class="px-3 py-2 text-right tabular-nums font-semibold">${_fmtUsd(l.valor_pendiente_usd || 0)}</td>` : ''}
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </div>
      `;

      body.querySelectorAll('.moc-rq-pdf-btn').forEach(b => {
        b.addEventListener('click', () => abrirVisorPdfOC(b.getAttribute('data-moc-rq-pdf'), false));
      });
      body.querySelectorAll('.moc-sku-btn').forEach(b => {
        b.addEventListener('click', () => {
          const sku = b.getAttribute('data-moc-sku');
          if (sku && typeof window.abrirConsultaItem === 'function') {
            modal.classList.add('hidden');
            window.abrirConsultaItem(sku);
          }
        });
      });
    } catch (err) {
      body.innerHTML = `<div class="py-10 text-center text-rose-600 font-semibold">Error cargando OC: ${_esc(err.message || err)}</div>`;
    }
  }

  function _crearPanelOC() {
    if (_panelCreado && document.getElementById('panel-ordenes-compra')) return;
    _panelCreado = true;

    let mainContainer = document.querySelector('main') || document.querySelector('#main-content') || document.querySelector('.content-area');
    if (!mainContainer) {
      const aside = document.querySelector('aside');
      mainContainer = (aside && aside.nextElementSibling) ? aside.nextElementSibling : document.body;
    }

    const panel = document.createElement('div');
    panel.id = 'panel-ordenes-compra';
    panel.className = 'hidden space-y-2.5 w-full';
    panel.innerHTML = `
      <div class="bg-white rounded-xl border border-slate-200/85 px-4 py-2.5 shadow-sm flex flex-wrap items-center justify-between gap-2">
        <div>
          <div class="flex flex-wrap items-center gap-2">
            <span class="px-2 py-0.5 rounded bg-indigo-100 text-indigo-800 text-[10px] font-bold uppercase tracking-wide">Spring ERP en Vivo &middot; WH_OrdenCompra + Aduana</span>
            <h2 class="text-base font-extrabold text-slate-900 tracking-tight">Ordenes de Compra (OC) e Importaciones</h2>
          </div>
          <p class="text-[11px] text-slate-500 mt-0.5">Seguimiento de compras locales e importaciones, fechas prometidas vs vencidas, stock en <strong>TRANSITO / ADUANERO</strong>, historico y clientes esperando.</p>
        </div>
        <div class="flex flex-wrap items-center gap-2 no-print">
          <span id="oc-badge-latencia" class="text-[11px] font-medium text-slate-400"></span>
          <button type="button" id="oc-btn-dash" class="bi-tab-btn" title="Abrir Dashboard Analítico Histórico (ECharts)">
            <svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 3v18h18M7 16l4-5 4 3 5-7"/></svg>
            <span>Dashboard Analítico</span>
          </button>
          <button type="button" id="oc-btn-refrescar" class="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 transition">Actualizar en Vivo</button>
          <button type="button" id="oc-btn-excel" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-emerald-600/30 bg-emerald-50 hover:bg-emerald-600 hover:text-white text-emerald-800 text-xs font-bold transition shadow-xs" title="Descargar Excel respetando todos los filtros activos">
            <svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M7 10l5 5m0 0l5-5m-5 5V3"/></svg>
            <span id="oc-btn-excel-lbl">Excel OC / RQ (.xlsx)</span>
          </button>
        </div>
      </div>

      <!-- KPIs Pasteles ERP -->
      <div id="oc-kpis-grid" class="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-7 gap-2.5">
        <div id="oc-card-ocs" class="oc-kpi-card oc-kpi-slate cursor-pointer" title="Clic para ver Pendientes">
          <p id="oc-lbl-kpi1" class="text-[10px] font-bold uppercase tracking-wide text-slate-600">Órdenes (OC)</p>
          <p id="oc-kpi-ocs" class="text-xl font-extrabold text-slate-900 tabular-nums mt-0.5">-</p>
          <p id="oc-kpi-parciales" class="text-[10.5px] text-slate-500">- parciales</p>
        </div>
        <div id="oc-card-imp" class="oc-kpi-card oc-kpi-indigo cursor-pointer" title="Clic para filtrar Importación (FOR)">
          <p id="oc-lbl-kpi-imp" class="text-[10px] font-bold uppercase tracking-wide text-indigo-800">Importación (FOR)</p>
          <p id="oc-kpi-imp" class="text-xl font-extrabold text-indigo-900 tabular-nums mt-0.5">-</p>
          <p id="oc-kpi-imp-sub" class="text-[10px] text-indigo-700/80">Clic para filtrar</p>
        </div>
        <div id="oc-card-loc" class="oc-kpi-card oc-kpi-teal cursor-pointer" title="Clic para filtrar Compra Local / Reposición">
          <p id="oc-lbl-kpi-loc" class="text-[10px] font-bold uppercase tracking-wide text-teal-800">Compra Local</p>
          <p id="oc-kpi-loc" class="text-xl font-extrabold text-teal-900 tabular-nums mt-0.5">-</p>
          <p id="oc-kpi-loc-sub" class="text-[10px] text-teal-700/80">Reposición stock</p>
        </div>
        <div id="oc-card-venc" class="oc-kpi-card oc-kpi-rose cursor-pointer" title="Clic para filtrar OCs Vencidas / Aprob. sin OC">
          <p id="oc-lbl-kpi-venc" class="text-[10px] font-bold uppercase tracking-wide text-rose-800">OCs Vencidas</p>
          <p id="oc-kpi-venc" class="text-xl font-extrabold text-rose-800 tabular-nums mt-0.5">-</p>
          <p id="oc-kpi-venc-sub" class="text-[10px] text-rose-700/80">Clic para filtrar</p>
        </div>
        <div id="oc-card-cli" class="oc-kpi-card oc-kpi-amber cursor-pointer" title="Clic para filtrar SKUs con clientes esperando">
          <p class="text-[10px] font-bold uppercase tracking-wide text-amber-800">Esperando Clientes</p>
          <p id="oc-kpi-cli-skus" class="text-xl font-extrabold text-amber-900 tabular-nums mt-0.5">-</p>
          <p id="oc-kpi-cli-und" class="text-[10px] text-amber-800/80">- und. en pedidos</p>
        </div>
        <div id="oc-card-aduana" class="oc-kpi-card oc-kpi-sky cursor-pointer" title="Clic para ver stock físico en TRANSITO / ADUANERO">
          <p class="text-[10px] font-bold uppercase tracking-wide text-sky-800">En Tránsito / Aduana</p>
          <p id="oc-kpi-adu-und" class="text-xl font-extrabold text-sky-900 tabular-nums mt-0.5">-</p>
          <p id="oc-kpi-adu-skus" class="text-[10px] text-sky-800/80">- SKUs físicos</p>
        </div>
        <div id="oc-card-valor" class="oc-kpi-card oc-kpi-emerald">
          <p id="oc-lbl-kpi-val" class="text-[10px] font-bold uppercase tracking-wide text-emerald-800">Valor Pendiente</p>
          <p id="oc-kpi-usd" class="text-lg font-extrabold text-emerald-900 tabular-nums mt-0.5">-</p>
          <p id="oc-kpi-pend-sub" class="text-[10px] text-emerald-800/80">Costo USD</p>
        </div>
      </div>

      <!-- Controles y Filtros -->
      <div class="bg-white rounded-xl border border-slate-200/85 p-2.5 shadow-sm space-y-2">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex flex-wrap items-center gap-2">
            <div class="tc-segmented flex-wrap">
              <button type="button" data-oc-est="pendientes" class="oc-est-btn px-2.5 py-1 text-xs font-bold rounded-lg bg-brand-dark text-white">Pendientes</button>
              <button type="button" data-oc-est="vencidas" class="oc-est-btn px-2.5 py-1 text-xs font-semibold rounded-lg text-slate-600">Vencidas</button>
              <button type="button" data-oc-est="parciales" class="oc-est-btn px-2.5 py-1 text-xs font-semibold rounded-lg text-slate-600">Parciales</button>
              <button type="button" data-oc-est="requisiciones" class="oc-est-btn px-2.5 py-1 text-xs font-semibold rounded-lg text-slate-600">Requisiciones (RQ → OC)</button>
              <button type="button" data-oc-est="historico" class="oc-est-btn px-2.5 py-1 text-xs font-semibold rounded-lg text-slate-600">Historico (Recibidas)</button>
              <button type="button" data-oc-est="aduana" class="oc-est-btn px-2.5 py-1 text-xs font-semibold rounded-lg text-slate-600">Stock Aduana / Transito</button>
              <button type="button" data-oc-est="todos" class="oc-est-btn px-2.5 py-1 text-xs font-semibold rounded-lg text-slate-600">Todas</button>
            </div>

            <div class="tc-segmented flex-wrap">
              <button type="button" id="oc-modo-ordenes" class="px-2.5 py-1 text-xs font-bold rounded-lg bg-brand-teal text-white">Lista Docs</button>
              <button type="button" id="oc-modo-items" class="px-2.5 py-1 text-xs font-semibold rounded-lg text-slate-600">Por Repuesto (SKU)</button>
              <button type="button" id="oc-modo-provs" class="px-2.5 py-1 text-xs font-semibold rounded-lg text-slate-600">Por Proveedor</button>
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-2">
            <label class="inline-flex items-center gap-1.5 px-2 py-1 rounded-lg border border-slate-200 bg-slate-50 text-xs font-semibold text-slate-700 cursor-pointer">
              <input type="checkbox" id="oc-chk-rep" checked class="rounded border-slate-300" />
              <span>Solo Repuestos</span>
            </label>
            <label class="inline-flex items-center gap-1.5 px-2 py-1 rounded-lg border border-amber-200 bg-amber-50/70 text-xs font-semibold text-amber-900 cursor-pointer">
              <input type="checkbox" id="oc-chk-ped" class="rounded border-amber-300" />
              <span>Con Clientes Esperando</span>
            </label>
            <select id="oc-sel-dias" class="border border-slate-300 text-xs font-semibold rounded-lg px-2 py-1 bg-white text-slate-700">
              <option value="30">Ultimos 30d</option>
              <option value="60">Ultimos 60d</option>
              <option value="90">Ultimos 90d</option>
              <option value="180">Ultimos 6m</option>
              <option value="365" selected>Ultimo anio (365d)</option>
              <option value="730">Ultimos 2 anios</option>
            </select>
          </div>
        </div>

        <div class="flex flex-wrap items-center justify-between gap-2 py-1.5 border-y border-slate-100">
          <div class="flex flex-wrap items-center gap-1.5">
            <span class="text-[10.5px] font-bold uppercase text-slate-400 mr-1">Flujo:</span>
            <button type="button" data-oc-flow="todos" class="oc-dt-flow-btn active-all">Todos</button>
            <button type="button" data-oc-flow="importacion" class="oc-dt-flow-btn">Importación (FOR)</button>
            <button type="button" data-oc-flow="local" class="oc-dt-flow-btn">Compra Local · Reposición</button>

            <span id="oc-rq-subfiltros" class="inline-flex flex-wrap items-center gap-1.5 ml-2 pl-2 border-l border-slate-200">
              <span class="text-[10px] font-bold uppercase text-slate-400">Status:</span>
              <button type="button" data-rq-est="todas" class="oc-rq-est-btn px-2 py-0.5 rounded-full text-[10.5px] font-bold bg-slate-800 text-white">Todas</button>
              <button type="button" data-rq-est="PR" class="oc-rq-est-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-slate-100 text-slate-700 border border-slate-200">En Preparación</button>
              <button type="button" data-rq-est="RV" class="oc-rq-est-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-sky-50 text-sky-800 border border-sky-200">Revisada</button>
              <button type="button" data-rq-est="AP" class="oc-rq-est-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-indigo-50 text-indigo-800 border border-indigo-200">Aprobada</button>
              <button type="button" data-rq-est="sin_oc" class="oc-rq-est-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-amber-50 text-amber-800 border border-amber-200">Aprob. sin OC</button>
              <button type="button" data-rq-est="con_oc" class="oc-rq-est-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200">Con OC</button>
              <button type="button" data-rq-est="CO" class="oc-rq-est-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200">Completada</button>
              <button type="button" data-rq-est="CE" class="oc-rq-est-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-slate-100 text-slate-700 border border-slate-200">Cerrada</button>
              <button type="button" data-rq-est="RE" class="oc-rq-est-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-rose-50 text-rose-800 border border-rose-200">Rechazada</button>
            </span>
          </div>
          <span id="oc-flow-resumen" class="text-[11px] text-slate-500 font-medium"></span>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-2">
          <div class="lg:col-span-3">
            <input id="oc-inp-buscar" type="search" autocomplete="off" placeholder="Buscar OC, RQ, Proveedor, Preparador, Aprobador (Velasquez, Salinas, Jessica), Comprador (Roger, Axel, Roxana, Villanueva, Vente), SKU..." class="w-full border border-slate-300 text-xs rounded-lg px-3 py-1.5 bg-white text-slate-800" />
          </div>
          <div class="lg:col-span-2">
            <select id="oc-sel-area" class="w-full border border-slate-300 text-xs rounded-lg px-2 py-1.5 bg-white text-slate-700 font-semibold" title="De que area viene la solicitud (Origen)">
              <option value="">Solicita: Todas</option>
              <option value="REPUESTOS MOSTRADOR">Repuestos Mostrador</option>
              <option value="LOGISTICA">Logistica (Insumos/Pinturas/Herr.)</option>
              <option value="TALLER">Taller</option>
              <option value="PDI">PDI</option>
              <option value="SINIESTRO">Siniestro</option>
              <option value="GARANTIA">Garantia</option>
            </select>
          </div>
          <div class="lg:col-span-2">
            <select id="oc-sel-area-consulta" class="w-full border border-indigo-200 text-xs rounded-lg px-2 py-1.5 bg-indigo-50/40 text-indigo-900 font-semibold" title="A que area / comprador se le hace la consulta">
              <option value="">Consultar a: Todos</option>
              <option value="COMPRAS ATE">Compras Rep. Ate (Roger Vilchez)</option>
              <option value="COMPRAS PROVINCIA">Compras Rep. Provincia (Axel Aranda)</option>
              <option value="LOGISTICA">Logistica (Jef. Roxana Tapara)</option>
              <option value="IMPORTACIONES">Importaciones (Villanueva / Kevin V.)</option>
              <option value="ABASTECIMIENTO">Abastecimiento (Jef. Jessica Hidalgo)</option>
              <option value="MARTIN VENTE">Jef. Martin Vente</option>
            </select>
          </div>
          <div class="lg:col-span-2">
            <select id="oc-sel-creador" class="w-full border border-emerald-200 text-xs rounded-lg px-2 py-1.5 bg-emerald-50/40 text-emerald-950 font-semibold" title="Filtrar por la persona que creó la Requisición (RQ)">
              <option value="">Creador RQ: Todos</option>
            </select>
            <select id="oc-sel-tipo" class="hidden" aria-hidden="true">
              <option value="todos">Todos</option>
              <option value="importacion">Importacion</option>
              <option value="local">Local</option>
            </select>
          </div>
          <div class="lg:col-span-1">
            <select id="oc-sel-via" class="w-full border border-slate-300 text-xs rounded-lg px-1.5 py-1.5 bg-white text-slate-700">
              <option value="">Via</option>
              <option value="M">Maritimo</option>
              <option value="A">Aereo</option>
              <option value="C">Courier</option>
              <option value="T">Terrestre</option>
            </select>
          </div>
          <div class="lg:col-span-1">
            <select id="oc-sel-alm" class="w-full border border-slate-300 text-xs rounded-lg px-1.5 py-1.5 bg-white text-slate-700">
              <option value="">Almacen</option>
            </select>
          </div>
          <div class="lg:col-span-1">
            <button type="button" id="oc-btn-limpiar" class="w-full px-2 py-1.5 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-xs font-semibold text-slate-600">Limpiar</button>
          </div>
        </div>

        <!-- Chips rapidos 1-clic por Area de Consulta / Comprador -->
        <div id="oc-chips-consulta" class="flex flex-wrap items-center gap-1.5 pt-0.5"></div>
      </div>

      <!-- Tabla Principal -->
      <div class="bg-white rounded-xl border border-slate-200/85 shadow-sm overflow-hidden">
        <div class="overflow-x-auto max-h-[72vh] overflow-y-auto thin-scroll">
          <table class="tc-compact-table w-full text-xs text-left border-collapse">
            <thead id="oc-thead" class="bg-slate-900 text-white sticky top-0 z-10"></thead>
            <tbody id="oc-tbody" class="divide-y divide-slate-100 bg-white">
              <tr><td colspan="11" class="px-4 py-10 text-center text-slate-400">Cargando Ordenes de Compra desde Spring ERP...</td></tr>
            </tbody>
          </table>
        </div>
        <div class="px-4 py-2 border-t border-slate-200 bg-slate-50/80 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-600">
          <span id="oc-footer-info">-</span>
          <div id="oc-paginacion" class="flex flex-wrap items-center gap-1.5"></div>
          <span class="text-slate-400">Clic en cualquier <strong>Nro OC</strong> para ver sus lineas y clientes esperando</span>
        </div>
      </div>
    `;
    mainContainer.appendChild(panel);

    const btnDashOC = document.getElementById('oc-btn-dash');
    if (btnDashOC) btnDashOC.addEventListener('click', () => { if (typeof window.toggleDashboardOC === 'function') window.toggleDashboardOC(); });
    document.getElementById('oc-btn-refrescar').addEventListener('click', () => cargarOrdenesCompra(false, true));
    document.getElementById('oc-btn-excel').addEventListener('click', exportarOrdenesCompraExcel);
    document.getElementById('oc-card-ocs').addEventListener('click', () => {
      _estadoActivo = 'pendientes';
      _vistaModo = 'ordenes';
      _actualizarBotonesOC();
      cargarOrdenesCompra(false);
    });
    document.getElementById('oc-card-imp').addEventListener('click', () => {
      _tipoActivo = (_tipoActivo === 'importacion') ? 'todos' : 'importacion';
      document.getElementById('oc-sel-tipo').value = _tipoActivo;
      _actualizarBotonesOC();
      cargarOrdenesCompra(false);
    });
    document.getElementById('oc-card-loc').addEventListener('click', () => {
      _tipoActivo = (_tipoActivo === 'local') ? 'todos' : 'local';
      document.getElementById('oc-sel-tipo').value = _tipoActivo;
      _actualizarBotonesOC();
      cargarOrdenesCompra(false);
    });
    panel.querySelectorAll('.oc-dt-flow-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        _tipoActivo = btn.getAttribute('data-oc-flow') || 'todos';
        document.getElementById('oc-sel-tipo').value = _tipoActivo;
        _actualizarBotonesOC();
        cargarOrdenesCompra(false);
      });
    });
    panel.querySelectorAll('.oc-rq-est-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        _rqEstadoFiltro = btn.getAttribute('data-rq-est') || 'todas';
        _paginaActual = 1;
        _actualizarBotonesOC();
        renderTablaOC();
      });
    });
    document.getElementById('oc-card-venc').addEventListener('click', () => {
      _estadoActivo = (_estadoActivo === 'vencidas') ? 'pendientes' : 'vencidas';
      _actualizarBotonesOC();
      cargarOrdenesCompra(false);
    });
    document.getElementById('oc-card-cli').addEventListener('click', () => {
      _soloConPedidos = !_soloConPedidos;
      const chk = document.getElementById('oc-chk-ped');
      if (chk) chk.checked = _soloConPedidos;
      cargarOrdenesCompra(false);
    });
    document.getElementById('oc-card-aduana').addEventListener('click', () => {
      _estadoActivo = (_estadoActivo === 'aduana') ? 'pendientes' : 'aduana';
      if (_estadoActivo === 'aduana') _vistaModo = 'items';
      _actualizarBotonesOC();
      cargarOrdenesCompra(false);
    });
    document.getElementById('oc-chk-rep').addEventListener('change', (e) => {
      _soloRepuestos = Boolean(e.target.checked);
      cargarOrdenesCompra(true);
    });
    document.getElementById('oc-chk-ped').addEventListener('change', (e) => {
      _soloConPedidos = Boolean(e.target.checked);
      cargarOrdenesCompra(true);
    });
    document.getElementById('oc-sel-dias').addEventListener('change', (e) => {
      _diasVentana = Number(e.target.value || 365);
      cargarOrdenesCompra(true);
    });
    document.getElementById('oc-sel-creador').addEventListener('change', (e) => {
      _creadorRqSel = e.target.value || '';
      _paginaActual = 1;
      _actualizarBotonesOC();
      renderTablaOC();
    });
    document.getElementById('oc-sel-tipo').addEventListener('change', (e) => {
      _tipoActivo = e.target.value || 'todos';
      _actualizarBotonesOC();
      cargarOrdenesCompra(true);
    });
    document.getElementById('oc-sel-via').addEventListener('change', (e) => {
      _viaSel = e.target.value || '';
      cargarOrdenesCompra(true);
    });
    document.getElementById('oc-sel-alm').addEventListener('change', (e) => {
      _almSel = e.target.value || '';
      cargarOrdenesCompra(true);
    });
    document.getElementById('oc-sel-area').addEventListener('change', (e) => {
      _areaSel = e.target.value || '';
      cargarOrdenesCompra(true);
    });
    document.getElementById('oc-sel-area-consulta').addEventListener('change', (e) => {
      _areaConsultaSel = e.target.value || '';
      cargarOrdenesCompra(true);
    });
    document.getElementById('oc-btn-limpiar').addEventListener('click', () => {
      _estadoActivo = 'pendientes';
      _tipoActivo = 'todos';
      _viaSel = '';
      _almSel = '';
      _areaSel = '';
      _areaConsultaSel = '';
      _busqueda = '';
      _rqEstadoFiltro = 'todas';
      _creadorRqSel = '';
      _sortCol = '';
      _soloRepuestos = true;
      _soloConPedidos = false;
      document.getElementById('oc-inp-buscar').value = '';
      document.getElementById('oc-sel-tipo').value = 'todos';
      const selCr = document.getElementById('oc-sel-creador');
      if (selCr) selCr.value = '';
      document.getElementById('oc-sel-via').value = '';
      document.getElementById('oc-sel-alm').value = '';
      document.getElementById('oc-sel-area').value = '';
      document.getElementById('oc-sel-area-consulta').value = '';
      document.getElementById('oc-chk-rep').checked = true;
      document.getElementById('oc-chk-ped').checked = false;
      _actualizarBotonesOC();
      cargarOrdenesCompra(true);
    });
    document.getElementById('oc-inp-buscar').addEventListener('input', (e) => {
      clearTimeout(_debounceTimer);
      _busqueda = String(e.target.value || '').trim();
      _debounceTimer = setTimeout(() => cargarOrdenesCompra(false), 260);
    });

    panel.querySelectorAll('.oc-est-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        _estadoActivo = btn.getAttribute('data-oc-est') || 'pendientes';
        if (_estadoActivo === 'aduana') _vistaModo = 'items';
        _actualizarBotonesOC();
        cargarOrdenesCompra(true);
      });
    });

    document.getElementById('oc-modo-ordenes').addEventListener('click', () => { _vistaModo = 'ordenes'; _paginaActual = 1; _actualizarBotonesOC(); renderTablaOC(); });
    document.getElementById('oc-modo-items').addEventListener('click', () => { _vistaModo = 'items'; _paginaActual = 1; _actualizarBotonesOC(); renderTablaOC(); });
    document.getElementById('oc-modo-provs').addEventListener('click', () => { _vistaModo = 'proveedores'; _paginaActual = 1; _actualizarBotonesOC(); renderTablaOC(); });
  }

  function _actualizarBotonesOC() {
    document.querySelectorAll('#panel-ordenes-compra .oc-est-btn').forEach(btn => {
      const k = btn.getAttribute('data-oc-est');
      btn.className = (k === _estadoActivo)
        ? 'oc-est-btn px-2.5 py-1 text-xs font-bold rounded-lg bg-brand-dark text-white shadow-xs'
        : 'oc-est-btn px-2.5 py-1 text-xs font-semibold rounded-lg text-slate-600 hover:text-slate-900';
    });
    [['oc-modo-ordenes', 'ordenes'], ['oc-modo-items', 'items'], ['oc-modo-provs', 'proveedores']].forEach(([id, m]) => {
      const el = document.getElementById(id);
      if (el) {
        el.className = (_vistaModo === m)
          ? 'px-2.5 py-1 text-xs font-bold rounded-lg bg-brand-teal text-white shadow-xs'
          : 'px-2.5 py-1 text-xs font-semibold rounded-lg text-slate-600 hover:text-slate-900';
      }
    });
    document.querySelectorAll('#panel-ordenes-compra .oc-dt-flow-btn').forEach(btn => {
      const f = btn.getAttribute('data-oc-flow');
      btn.className = 'oc-dt-flow-btn' + (f === _tipoActivo ? (f === 'importacion' ? ' active-imp' : (f === 'local' ? ' active-loc' : ' active-all')) : '');
    });
    const rqSub = document.getElementById('oc-rq-subfiltros');
    if (rqSub) rqSub.classList.toggle('hidden', _estadoActivo === 'aduana');
    document.querySelectorAll('#panel-ordenes-compra .oc-rq-est-btn').forEach(btn => {
      const rk = btn.getAttribute('data-rq-est');
      const base = rk === 'sin_oc' ? 'bg-amber-50 text-amber-800 border border-amber-200'
        : (rk === 'con_oc' ? 'bg-emerald-50 text-emerald-800 border border-emerald-200' : 'bg-slate-100 text-slate-700 border border-slate-200');
      btn.className = rk === _rqEstadoFiltro
        ? 'oc-rq-est-btn px-2 py-0.5 rounded-full text-[10.5px] font-bold bg-slate-800 text-white'
        : `oc-rq-est-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold ${base}`;
    });
    const exLbl = document.getElementById('oc-btn-excel-lbl');
    if (exLbl) {
      const baseLbl = _estadoActivo === 'requisiciones'
        ? 'Excel Requisiciones (.xlsx)'
        : (_estadoActivo === 'aduana' ? 'Excel Tránsito (.xlsx)' : 'Excel OC / RQ (.xlsx)');
      const tieneFiltroExtra = (_rqEstadoFiltro && _rqEstadoFiltro !== 'todas') || Boolean(_creadorRqSel) || _tipoActivo !== 'todos' || Boolean(_busqueda) || Boolean(_areaSel) || Boolean(_areaConsultaSel) || Boolean(_viaSel) || Boolean(_almSel) || _soloConPedidos;
      exLbl.textContent = tieneFiltroExtra ? `${baseLbl.replace(' (.xlsx)', '')} (filtrado)` : baseLbl;
    }
  }

  function _construirParamsOC(forzar = false) {
    const p = new URLSearchParams({
      estado: _estadoActivo,
      tipo: _tipoActivo,
      via: _viaSel,
      almacen: _almSel,
      area: _areaSel,
      area_consulta: _areaConsultaSel,
      q: _busqueda,
      dias_ventana: String(_diasVentana),
      solo_repuestos: _soloRepuestos ? '1' : '0',
      solo_con_pedidos: _soloConPedidos ? '1' : '0',
    });
    if (forzar) p.set('forzar', '1');
    return p;
  }

  async function cargarOrdenesCompra(mostrarSpinner = false, forzar = false) {
    const tbody = document.getElementById('oc-tbody');
    if (!tbody) return;
    if (_abortCtrl) _abortCtrl.abort();
    _abortCtrl = new AbortController();

    const lat = document.getElementById('oc-badge-latencia');
    if (lat) lat.textContent = forzar ? 'Sincronizando Spring ERP...' : 'Actualizando...';

    if (!_lastData && mostrarSpinner) {
      tbody.innerHTML = '<tr><td colspan="12" class="px-4 py-10 text-center text-xs text-slate-400">Consultando Ordenes de Compra e Importaciones en Spring ERP...</td></tr>';
    } else {
      tbody.style.opacity = '0.55';
    }

    try {
      const res = await fetch('/api/ordenes-compra/listado?' + _construirParamsOC(forzar).toString(), { signal: _abortCtrl.signal });
      const data = await res.json();
      tbody.style.opacity = '1';
      if (!res.ok || data.detail) throw new Error(data.detail || `HTTP ${res.status}`);
      _lastData = data;
      _paginaActual = 1;
      _poblarAlmacenesOC(data.filtros?.almacenes || []);
      _poblarCreadoresRqOC(data.ordenes || []);
      _renderKPIsOC(data);
      _actualizarBotonesOC();
      _renderChipsConsultaOC(data.resumen_consulta || []);
      renderTablaOC();
    } catch (err) {
      tbody.style.opacity = '1';
      if (err && err.name === 'AbortError') return;
      tbody.innerHTML = `<tr><td colspan="12" class="px-4 py-10 text-center text-xs font-semibold text-rose-600">Error consultando Spring ERP: ${_esc(err.message || err)}</td></tr>`;
    }
  }

  function _renderChipsConsultaOC(lista) {
    const box = document.getElementById('oc-chips-consulta');
    if (!box) return;
    if (!lista || !lista.length) {
      box.innerHTML = '';
      return;
    }
    const selUp = (_areaConsultaSel || '').toUpperCase();
    const totalDocs = lista.reduce((acc, x) => acc + (Number(x.ocs) || 0), 0);
    let html = `<span class="text-[10.5px] font-bold text-slate-400 uppercase mr-1">Consultar a:</span>`;
    html += `<button type="button" data-oc-chip="" class="oc-chip-btn px-2 py-0.5 rounded-full border text-[10.5px] font-bold transition ${!selUp ? 'bg-slate-800 text-white border-slate-800' : 'bg-slate-50 text-slate-600 border-slate-200 hover:bg-slate-100'}">Todos (${totalDocs})</button>`;
    lista.slice(0, 8).forEach(it => {
      const label = String(it.area_consulta || '');
      const active = selUp && label.toUpperCase().includes(selUp);
      html += `<button type="button" data-oc-chip="${_esc(label)}" class="oc-chip-btn px-2 py-0.5 rounded-full border text-[10.5px] font-semibold transition ${active ? 'bg-indigo-600 text-white border-indigo-600 shadow-xs' : 'bg-indigo-50/50 text-indigo-900 border-indigo-200/80 hover:bg-indigo-100/70'}">${_esc(label)} <span class="font-extrabold">(${it.ocs})</span></button>`;
    });
    box.innerHTML = html;
    box.querySelectorAll('.oc-chip-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        const val = btn.getAttribute('data-oc-chip') || '';
        _areaConsultaSel = (selUp && val && val.toUpperCase().includes(selUp)) ? '' : val;
        const selEl = document.getElementById('oc-sel-area-consulta');
        if (selEl) {
          const matchOpt = Array.from(selEl.options).find(o => o.value && _areaConsultaSel.toUpperCase().includes(o.value.toUpperCase()));
          selEl.value = matchOpt ? matchOpt.value : '';
        }
        cargarOrdenesCompra(false);
      });
    });
  }

  function _poblarAlmacenesOC(lista) {
    const sel = document.getElementById('oc-sel-alm');
    if (!sel) return;
    let html = '<option value="">Almacen: Todos</option>';
    lista.forEach(a => {
      html += `<option value="${_esc(a.codigo)}">${_esc(a.codigo)} &mdash; ${_esc(a.descripcion)}</option>`;
    });
    if (_almSel && !lista.some(a => a.codigo === _almSel)) {
      html += `<option value="${_esc(_almSel)}">${_esc(_almSel)}</option>`;
    }
    sel.innerHTML = html;
    sel.value = _almSel;
  }

  function _renderKPIsOC(data) {
    const k = data.kpis || {};
    const lat = document.getElementById('oc-badge-latencia');
    if (lat) {
      lat.textContent = data.cache_hit
        ? `Filtro instantaneo (${data.latency_ms || 0} ms)`
        : `Spring ERP en vivo (${data.latency_ms || 0} ms)`;
    }

    const esRQ = (_estadoActivo === 'requisiciones');
    const sTxt = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
    sTxt('oc-lbl-kpi1', esRQ ? 'Requisiciones (RQ)' : 'Órdenes (OC)');
    sTxt('oc-kpi-ocs', _fmtCant(k.total_ocs || 0));
    sTxt('oc-kpi-parciales', esRQ
      ? `${_fmtCant(k.rq_con_oc || 0)} con OC generada`
      : `${_fmtCant(k.ocs_parciales || 0)} parciales · ${_fmtCant(k.skus_unicos || 0)} SKUs`);
    sTxt('oc-kpi-imp', _fmtCant(k.docs_importacion || 0));
    sTxt('oc-kpi-imp-sub', esRQ ? 'RQs → FOR (Import.)' : 'Órdenes FOR activas');
    sTxt('oc-kpi-loc', _fmtCant(k.docs_local || 0));
    sTxt('oc-kpi-loc-sub', esRQ ? 'Reposición / Local' : 'Compras locales');
    sTxt('oc-lbl-kpi-venc', esRQ ? 'Aprob. sin OC' : 'OCs Vencidas');
    sTxt('oc-kpi-venc', _fmtCant(esRQ ? (k.rq_sin_oc || 0) : (k.ocs_vencidas || 0)));
    sTxt('oc-kpi-venc-sub', esRQ ? `${_fmtCant(k.rq_pend_apr || 0)} pend. aprob.` : 'Clic para filtrar');
    sTxt('oc-lbl-kpi-val', esRQ ? 'Valor Estimado' : 'Valor Pendiente');
    sTxt('oc-kpi-pend-sub', `${_fmtCant(k.unidades_pendientes || 0)} und. pend.`);
    sTxt('oc-flow-resumen', esRQ
      ? `${_fmtCant(k.docs_importacion || 0)} FOR · ${_fmtCant(k.docs_local || 0)} Local · ${_fmtCant(k.rq_con_oc || 0)} con OC · ${_fmtCant(k.rq_sin_oc || 0)} sin OC`
      : `${_fmtCant(k.total_ocs || 0)} docs · ${_fmtCant(k.total_lineas || 0)} líneas · ${_fmtCant(k.skus_unicos || 0)} SKUs`);
    document.getElementById('oc-kpi-cli-skus').textContent = `${_fmtCant(k.skus_con_pedidos || 0)} SKUs`;
    document.getElementById('oc-kpi-cli-und').textContent = `${_fmtCant(k.unidades_esperadas_clientes || 0)} und. esperadas`;
    document.getElementById('oc-kpi-adu-und').textContent = _fmtCant(k.stock_aduana_und || 0);
    document.getElementById('oc-kpi-adu-skus').textContent = `${_fmtCant(k.stock_aduana_skus || 0)} SKUs en transito`;

    const cardVal = document.getElementById('oc-card-valor');
    if (cardVal) {
      if (data.ver_costos) {
        cardVal.classList.remove('hidden');
        document.getElementById('oc-kpi-usd').textContent = _fmtUsd(k.valor_pendiente_usd || 0);
      } else {
        cardVal.classList.add('hidden');
      }
    }
  }

  function _paginarLista(arr) {
    const total = arr.length;
    const totalPags = Math.max(1, Math.ceil(total / _porPagina));
    if (_paginaActual > totalPags) _paginaActual = totalPags;
    if (_paginaActual < 1) _paginaActual = 1;
    const ini = (_paginaActual - 1) * _porPagina;
    const fin = Math.min(total, ini + _porPagina);
    return {
      slice: arr.slice(ini, fin),
      total,
      totalPags,
      ini,
      fin,
    };
  }

  function _renderPaginacion(total, totalPags, ini, fin, etiqueta) {
    const foot = document.getElementById('oc-footer-info');
    const pagBox = document.getElementById('oc-paginacion');
    if (foot) {
      foot.textContent = total
        ? `Mostrando ${(ini + 1).toLocaleString('en-US')}–${fin.toLocaleString('en-US')} de ${total.toLocaleString('en-US')} ${etiqueta}`
        : `0 ${etiqueta}`;
    }
    if (!pagBox) return;
    if (!total) {
      pagBox.innerHTML = '';
      return;
    }
    const btnCls = (dis, act) => act
      ? 'px-2 py-0.5 rounded border border-brand-teal bg-brand-teal text-white font-bold'
      : (dis
        ? 'px-2 py-0.5 rounded border border-slate-200 bg-slate-100 text-slate-400 cursor-not-allowed'
        : 'px-2 py-0.5 rounded border border-slate-300 bg-white hover:bg-slate-100 text-slate-700 font-semibold cursor-pointer');

    let pagsHtml = '';
    const maxBtns = 5;
    let pStart = Math.max(1, _paginaActual - Math.floor(maxBtns / 2));
    let pEnd = Math.min(totalPags, pStart + maxBtns - 1);
    if (pEnd - pStart + 1 < maxBtns) pStart = Math.max(1, pEnd - maxBtns + 1);

    for (let p = pStart; p <= pEnd; p++) {
      pagsHtml += `<button type="button" data-oc-pag="${p}" class="${btnCls(false, p === _paginaActual)}">${p}</button>`;
    }

    pagBox.innerHTML = `
      <select id="oc-sel-pag-size" class="border border-slate-300 rounded px-1.5 py-0.5 bg-white text-[11px] font-semibold text-slate-700 mr-1" title="Registros por pagina">
        ${[25, 50, 100, 250].map(sz => `<option value="${sz}" ${_porPagina === sz ? 'selected' : ''}>${sz} / pag</option>`).join('')}
      </select>
      <button type="button" data-oc-pag="1" ${_paginaActual <= 1 ? 'disabled' : ''} class="${btnCls(_paginaActual <= 1, false)}" title="Primera">&laquo;</button>
      <button type="button" data-oc-pag="${_paginaActual - 1}" ${_paginaActual <= 1 ? 'disabled' : ''} class="${btnCls(_paginaActual <= 1, false)}">Ant.</button>
      ${pagsHtml}
      <button type="button" data-oc-pag="${_paginaActual + 1}" ${_paginaActual >= totalPags ? 'disabled' : ''} class="${btnCls(_paginaActual >= totalPags, false)}">Sig.</button>
      <button type="button" data-oc-pag="${totalPags}" ${_paginaActual >= totalPags ? 'disabled' : ''} class="${btnCls(_paginaActual >= totalPags, false)}" title="Ultima">&raquo;</button>
      <span class="ml-1 text-[10.5px] text-slate-500">Pag. ${_paginaActual}/${totalPags}</span>
    `;

    const selSz = document.getElementById('oc-sel-pag-size');
    if (selSz) {
      selSz.addEventListener('change', (e) => {
        _porPagina = Number(e.target.value || 50);
        _paginaActual = 1;
        renderTablaOC();
      });
    }
    pagBox.querySelectorAll('[data-oc-pag]').forEach(b => {
      b.addEventListener('click', () => {
        if (b.disabled) return;
        const p = Number(b.getAttribute('data-oc-pag') || 1);
        if (p >= 1 && p <= totalPags && p !== _paginaActual) {
          _paginaActual = p;
          renderTablaOC();
          const scroller = document.querySelector('#panel-ordenes-compra .overflow-x-auto');
          if (scroller) scroller.scrollTop = 0;
        }
      });
    });
  }

  function renderTablaOC() {
    const thead = document.getElementById('oc-thead');
    const tbody = document.getElementById('oc-tbody');
    if (!thead || !tbody || !_lastData) return;

    const verCostos = Boolean(_lastData.ver_costos);

    if (_vistaModo === 'proveedores') {
      const provsAll = _lastData.proveedores || [];
      const pg = _paginarLista(provsAll);
      const provs = pg.slice;
      thead.innerHTML = `
        <tr>
          <th class="px-3">Proveedor</th>
          <th class="px-2.5 text-center">Tipo</th>
          <th class="px-2.5 text-right">OCs</th>
          <th class="px-2.5 text-right">Vencidas</th>
          <th class="px-2.5 text-right">SKUs</th>
          <th class="px-2.5 text-right">Und. Pedidas</th>
          <th class="px-2.5 text-right">Und. Recibidas</th>
          <th class="px-2.5 text-right">Und. Pendientes</th>
          ${verCostos ? '<th class="px-3 text-right">Valorizado USD</th>' : ''}
        </tr>
      `;
      if (!provs.length) {
        tbody.innerHTML = `<tr><td colspan="${verCostos ? 9 : 8}" class="px-4 py-10 text-center text-slate-400">Sin proveedores para los filtros actuales.</td></tr>`;
        _renderPaginacion(0, 1, 0, 0, 'proveedores');
        return;
      }
      tbody.innerHTML = provs.map(p => `
        <tr class="hover:bg-sky-50/60 cursor-pointer oc-prov-row" data-prov="${_esc(p.proveedor)}">
          <td class="px-3 font-bold text-slate-900">${_esc(p.proveedor)}</td>
          <td class="px-2.5 text-center">${_badgeTipoOC(p.tipo_origen)}</td>
          <td class="px-2.5 text-right font-bold tabular-nums">${_fmtCant(p.ocs_cnt)}</td>
          <td class="px-2.5 text-right tabular-nums ${p.ocs_vencidas > 0 ? 'text-rose-700 font-bold' : 'text-slate-400'}">${_fmtCant(p.ocs_vencidas)}</td>
          <td class="px-2.5 text-right tabular-nums">${_fmtCant(p.skus_unicos)}</td>
          <td class="px-2.5 text-right tabular-nums">${_fmtCant(p.cantidad_pedida)}</td>
          <td class="px-2.5 text-right tabular-nums text-emerald-700 font-semibold">${_fmtCant(p.cantidad_recibida)}</td>
          <td class="px-2.5 text-right tabular-nums font-extrabold text-brand-teal">${_fmtCant(p.cantidad_pendiente)}</td>
          ${verCostos ? `<td class="px-3 text-right tabular-nums font-bold text-emerald-700">${_fmtUsd(p.valor_usd || 0)}</td>` : ''}
        </tr>
      `).join('');
      tbody.querySelectorAll('.oc-prov-row').forEach(tr => {
        tr.addEventListener('click', () => {
          _busqueda = tr.getAttribute('data-prov') || '';
          document.getElementById('oc-inp-buscar').value = _busqueda;
          _vistaModo = 'ordenes';
          _paginaActual = 1;
          _actualizarBotonesOC();
          cargarOrdenesCompra(true);
        });
      });
      _renderPaginacion(pg.total, pg.totalPags, pg.ini, pg.fin, 'proveedores');
      return;
    }

    if (_vistaModo === 'ordenes') {
      const esTabRQ = (_estadoActivo === 'requisiciones');
      let ordenesAll = _filtrarListaRqClient(_lastData.ordenes || []);
      ordenesAll = _aplicarSortLista(ordenesAll, {
        doc: o => esTabRQ ? (o.nro_rq_doc || o.numero_orden) : (o.nro_oc_doc || o.numero_orden),
        link: o => esTabRQ ? (o.nro_oc_doc || '') : (o.nro_rq_doc || ''),
        tipo: o => o.tipo_origen || '',
        prov: o => o.proveedor || '',
        fecha: o => o.fecha_emision || '',
        skus: o => Number(o.skus_unicos || 0),
        ped: o => Number(o.cantidad_pedida || 0),
        rec: o => Number(o.cantidad_recibida || 0),
        pend: o => Number(o.cantidad_pendiente || 0),
        val: o => Number(o.valor_usd || 0),
        est: o => o.estado_lbl || '',
      });
      const pg = _paginarLista(ordenesAll);
      const ordenes = pg.slice;
      thead.innerHTML = `
        <tr>
          <th data-oc-sort="doc" class="oc-th-sort px-3 whitespace-nowrap">${esTabRQ ? 'Nro RQ (Requisición)' : 'Nro OC (Compra)'}${_sortIcon('doc')}</th>
          <th data-oc-sort="link" class="oc-th-sort px-2.5 whitespace-nowrap">${esTabRQ ? 'OC Generada (Compras)' : 'Nro RQ Origen'}${_sortIcon('link')}</th>
          <th data-oc-sort="tipo" class="oc-th-sort px-2 text-center whitespace-nowrap">Flujo / Área${_sortIcon('tipo')}</th>
          <th data-oc-sort="prov" class="oc-th-sort px-3">${esTabRQ ? 'Comprador / Solicita' : 'Proveedor'}${_sortIcon('prov')}</th>
          <th class="px-2.5">Trazabilidad (RQ / Apr / OC / Para)</th>
          <th class="px-2.5">Almacén</th>
          <th data-oc-sort="fecha" class="oc-th-sort px-2.5 whitespace-nowrap">${esTabRQ ? 'RQ → Aprob. → OC' : 'Emisión / Prometida'}${_sortIcon('fecha')}</th>
          <th data-oc-sort="skus" class="oc-th-sort px-2 text-right whitespace-nowrap">SKUs${_sortIcon('skus')}</th>
          <th data-oc-sort="ped" class="oc-th-sort px-2 text-right whitespace-nowrap">Pedida${_sortIcon('ped')}</th>
          <th data-oc-sort="rec" class="oc-th-sort px-2 text-right whitespace-nowrap">Recib.${_sortIcon('rec')}</th>
          <th data-oc-sort="pend" class="oc-th-sort px-2.5 text-right whitespace-nowrap">Pend.${_sortIcon('pend')}</th>
          <th class="px-2 text-center">Cli. Esp.</th>
          ${verCostos ? `<th data-oc-sort="val" class="oc-th-sort px-2.5 text-right whitespace-nowrap">Valor USD${_sortIcon('val')}</th>` : ''}
          <th data-oc-sort="est" class="oc-th-sort px-2.5 text-center whitespace-nowrap">Estado${_sortIcon('est')}</th>
        </tr>
      `;
      _bindSortHeaders(thead);
      if (!ordenes.length) {
        tbody.innerHTML = `<tr><td colspan="${verCostos ? 14 : 13}" class="px-4 py-10 text-center text-slate-400">Sin registros para los filtros seleccionados.</td></tr>`;
        _renderPaginacion(0, 1, 0, 0, esTabRQ ? 'requisiciones' : 'órdenes');
        return;
      }
      tbody.innerHTML = ordenes.map(o => `
        <tr class="hover:bg-sky-50/60 transition">
          <td class="px-3 whitespace-nowrap">
            <div class="flex items-center gap-1.5">
              <button type="button" data-oc-open="${_esc(o.numero_orden)}" class="oc-open-btn font-mono font-bold text-brand-dark hover:text-brand-teal hover:underline">${_esc(esTabRQ ? (o.nro_rq_doc || o.numero_orden) : (o.nro_oc_doc || o.numero_orden))}</button>
              ${!String(o.numero_orden || '').startsWith('ALM-') ? `<button type="button" data-oc-pdf="${_esc(o.numero_orden)}" class="oc-pdf-btn px-1.5 py-0.5 rounded border border-rose-200 bg-rose-50 hover:bg-rose-600 hover:text-white text-rose-700 text-[9.5px] font-extrabold transition" title="Ver documento PDF">PDF</button>` : ''}
            </div>
            <div class="text-[10px] text-slate-400">${esTabRQ && o.prioridad_lbl ? `<span class="font-semibold ${o.prioridad_cod === '3' ? 'text-rose-700' : (o.prioridad_cod === '2' ? 'text-amber-700' : 'text-slate-500')}">${_esc(o.prioridad_lbl)}</span>${o.unidad_negocio ? ` · ${_esc(o.unidad_negocio)}` : ''}` : `Avance: ${o.avance_pct}%`}</div>
          </td>
          <td class="px-2.5 font-mono text-[11px]">
            ${esTabRQ
              ? (o.nro_oc_doc && o.nro_oc_doc !== 'SIN OC'
                  ? `<div class="flex items-center gap-1 whitespace-nowrap">
                       <button type="button" data-oc-open="${_esc(o.nro_oc_doc)}" class="oc-open-btn px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 font-bold hover:bg-emerald-100">${_esc(o.nro_oc_doc)}</button>
                       <button type="button" data-oc-pdf="${_esc(o.nro_oc_doc)}" class="oc-pdf-btn px-1 py-0.5 rounded border border-emerald-200 bg-white hover:bg-emerald-600 hover:text-white text-emerald-700 text-[9px] font-extrabold" title="PDF OC generada">PDF</button>
                     </div>`
                  : `<span class="px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 text-[10px] font-bold whitespace-nowrap">SIN OC AÚN</span>`)
              : _renderRqsOrigenCell(o.nro_rq_doc)}
          </td>
          <td class="px-2 text-center whitespace-nowrap">
            <div class="flex items-center justify-center gap-1">${_badgeTipoOC(o.tipo_origen)} <span class="text-[10px] text-slate-500">${_esc(o.via_desc)}</span></div>
            ${o.area_solicitante ? `<div class="mt-0.5 text-[9.5px] font-bold px-1.5 py-0.2 rounded bg-purple-50 text-purple-800 border border-purple-200" title="Área Solicitante">${_esc(o.area_solicitante)}</div>` : ''}
            ${o.area_consulta ? `<div class="mt-0.5 text-[9.5px] font-bold px-1.5 py-0.2 rounded bg-indigo-50 text-indigo-800 border border-indigo-200" title="Consultar a">${_esc(o.area_consulta)}</div>` : ''}
          </td>
          <td class="px-3 max-w-[200px]">
            <div class="font-semibold text-slate-900 truncate" title="${_esc(o.proveedor)}">${_esc(o.proveedor)}</div>
            ${esTabRQ && o.clasificacion_desc ? `<div class="text-[9.5px] font-semibold text-sky-800 truncate" title="Clasificación: ${_esc(o.clasificacion_desc)}">${_esc(o.clasificacion_desc)}</div>` : ''}
            ${o.observaciones ? `<div class="text-[10px] text-slate-400 truncate" title="${_esc(o.observaciones)}">${_esc(o.observaciones)}</div>` : ''}
          </td>
          <td class="px-2.5 max-w-[225px] text-[10px] leading-tight">
            ${o.preparador_oc ? `<div class="truncate text-slate-700" title="Preparador OC: ${_esc(o.preparador_oc)}"><strong>OC:</strong> ${_esc(o.preparador_oc)}</div>` : ''}
            ${o.creador_rq ? `<div class="truncate text-slate-600" title="Creador RQ: ${_esc(o.creador_rq)}"><strong>RQ:</strong> ${_esc(o.creador_rq)}</div>` : ''}
            ${o.aprobador_rq ? `<div class="truncate text-emerald-700 font-semibold" title="Aprobador RQ: ${_esc(o.aprobador_rq)}"><strong>Apr:</strong> ${_esc(o.aprobador_rq)}</div>` : ''}
            ${o.comprador_dirigido ? `<div class="truncate text-indigo-700 font-semibold" title="Dirigido a: ${_esc(o.comprador_dirigido)}"><strong>Para:</strong> ${_esc(o.comprador_dirigido)}</div>` : ''}
          </td>
          <td class="px-2.5 whitespace-nowrap">
            <span class="px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 font-mono font-bold text-[10.5px]">${_esc(o.almacen_cod)}</span>
          </td>
          <td class="px-2.5 whitespace-nowrap tabular-nums text-[10.5px]">
            ${esTabRQ
              ? `<div class="text-slate-600">RQ: <strong>${_esc(o.fecha_emision)}</strong></div>
                 <div class="text-emerald-700">${o.fecha_aprobacion ? `Apr: ${_esc(o.fecha_aprobacion)}` : '<span class="text-slate-400">Sin aprob.</span>'}</div>
                 ${o.fecha_oc ? `<div class="text-indigo-700 font-semibold">OC: ${_esc(o.fecha_oc)}${o.dias_apr_a_oc != null ? ` <span class="text-[9.5px] px-1 rounded bg-indigo-50 border border-indigo-200">+${o.dias_apr_a_oc}d</span>` : ''}</div>` : ''}`
              : `<div class="text-slate-600">${_esc(o.fecha_emision)}</div>
                 <div class="font-semibold ${o.semaforo === 'vencida' ? 'text-rose-700' : 'text-slate-700'}">Prom: ${_esc(o.fecha_prometida || '-')}</div>`}
          </td>
          <td class="px-2 text-right tabular-nums font-semibold">${_fmtCant(o.skus_unicos)}</td>
          <td class="px-2 text-right tabular-nums">${_fmtCant(o.cantidad_pedida)}</td>
          <td class="px-2 text-right tabular-nums text-emerald-700 font-semibold">${_fmtCant(o.cantidad_recibida)}</td>
          <td class="px-2.5 text-right tabular-nums font-extrabold text-brand-teal">${_fmtCant(o.cantidad_pendiente)}</td>
          <td class="px-2 text-center tabular-nums">
            ${o.pedidos_clientes_lineas > 0 ? `<span class="px-2 py-0.5 rounded-full bg-amber-100 border border-amber-300 text-amber-900 text-[10px] font-bold">${o.pedidos_clientes_lineas} SKU</span>` : '<span class="text-slate-300">-</span>'}
          </td>
          ${verCostos ? `<td class="px-2.5 text-right tabular-nums font-semibold text-emerald-700 whitespace-nowrap">${_fmtUsd(o.valor_usd || 0)}</td>` : ''}
          <td class="px-2.5 text-center whitespace-nowrap">${_badgeEstadoOC(o)}</td>
        </tr>
      `).join('');
      tbody.querySelectorAll('.oc-open-btn').forEach(b => {
        b.addEventListener('click', () => abrirModalOrdenCompra(b.getAttribute('data-oc-open')));
      });
      tbody.querySelectorAll('.oc-pdf-btn').forEach(b => {
        b.addEventListener('click', () => abrirVisorPdfOC(b.getAttribute('data-oc-pdf'), false));
      });
      _bindMultiRqButtons(tbody);
      _renderPaginacion(pg.total, pg.totalPags, pg.ini, pg.fin, 'ordenes de compra');
      return;
    }

    // Vista Detalle por Repuesto (SKU)
    const itemsAll = _filtrarListaRqClient(_lastData.items || []);
    const pg = _paginarLista(itemsAll);
    const items = pg.slice;
    const esTabRQ = (_estadoActivo === 'requisiciones');
    thead.innerHTML = `
      <tr>
        <th class="px-2.5">${esTabRQ ? 'Nro RQ (Requisicion)' : 'Nro OC (Compra)'}</th>
        <th class="px-2.5">${esTabRQ ? 'OC Generada' : 'Nro RQ Origen'}</th>
        <th class="px-2.5">Solicita / Consultar a</th>
        <th class="px-3">${esTabRQ ? 'Comprador / Almacen' : 'Proveedor / Almacen'}</th>
        <th class="px-2.5">Prometida</th>
        <th class="px-3 min-w-[220px]">Codigo / Descripcion Repuesto</th>
        <th class="px-2 text-right">Pedida</th>
        <th class="px-2 text-right">Recibida</th>
        <th class="px-2.5 text-right">Pendiente</th>
        <th class="px-2.5">Clientes Esperando</th>
        ${verCostos ? '<th class="px-2.5 text-right">Valor USD</th>' : ''}
        <th class="px-2.5 text-center">Estado</th>
      </tr>
    `;
    if (!items.length) {
      tbody.innerHTML = `<tr><td colspan="${verCostos ? 12 : 11}" class="px-4 py-10 text-center text-slate-400">Sin items de OC para los filtros seleccionados.</td></tr>`;
      _renderPaginacion(0, 1, 0, 0, 'items');
      return;
    }
    tbody.innerHTML = items.map(it => `
      <tr class="hover:bg-sky-50/60 transition">
        <td class="px-2.5 whitespace-nowrap">
          <div class="flex items-center gap-1.5">
            <button type="button" data-oc-open="${_esc(it.numero_orden)}" class="oc-open-btn font-mono font-bold text-brand-dark hover:text-brand-teal hover:underline">${_esc(esTabRQ ? (it.nro_rq_doc || it.numero_orden) : (it.nro_oc_doc || it.numero_orden))}</button>
            ${!String(it.numero_orden || '').startsWith('ALM-') ? `<button type="button" data-oc-pdf="${_esc(it.numero_orden)}" class="oc-pdf-btn px-1.5 py-0.2 rounded border border-rose-200 bg-rose-50 hover:bg-rose-600 hover:text-white text-rose-700 text-[9.5px] font-extrabold transition" title="Ver y descargar PDF">PDF</button>` : ''}
          </div>
          <div class="mt-0.5 flex items-center gap-1">${_badgeTipoOC(it.tipo_origen)} <span class="text-[10px] text-slate-400">${_esc(it.via_desc)}</span></div>
        </td>
        <td class="px-2.5 whitespace-nowrap font-mono text-[11px]">
          ${esTabRQ
            ? (it.nro_oc_doc && it.nro_oc_doc !== 'SIN OC'
                ? `<button type="button" data-oc-open="${_esc(it.nro_oc_doc)}" class="oc-open-btn px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 font-bold hover:underline">OC ${_esc(it.nro_oc_doc)}</button>`
                : `<span class="px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 text-[10px] font-bold">SIN OC AUN</span>`)
            : _renderRqsOrigenCell(it.nro_rq_doc || it.requisicion_ref)}
        </td>
        <td class="px-2.5 max-w-[200px] text-[10px] leading-tight">
          ${it.area_solicitante ? `<span class="inline-block font-bold px-1.5 py-0.2 rounded bg-purple-50 text-purple-800 border border-purple-200">${_esc(it.area_solicitante)}</span>` : ''}
          ${it.area_consulta ? `<div class="mt-0.5 font-bold text-indigo-800 truncate" title="${_esc(it.area_consulta)}">${_esc(it.area_consulta)}</div>` : ''}
          ${it.aprobador_rq ? `<div class="mt-0.5 text-emerald-700 truncate" title="Aprobador: ${_esc(it.aprobador_rq)}">Apr: ${_esc(it.aprobador_rq)}</div>` : ''}
        </td>
        <td class="px-3 max-w-[210px]">
          <div class="font-semibold text-slate-800 truncate" title="${_esc(it.proveedor)}">${_esc(it.proveedor)}</div>
          <div class="font-mono text-[10.5px] text-slate-500">${_esc(it.almacen_cod)}</div>
        </td>
        <td class="px-2.5 whitespace-nowrap tabular-nums">
          <div class="font-semibold ${it.semaforo === 'vencida' ? 'text-rose-700' : 'text-slate-700'}">${_esc(it.fecha_prometida || '-')}</div>
          <div class="text-[10px] text-slate-400">Emi: ${_esc(it.fecha_emision)}</div>
        </td>
        <td class="px-3 max-w-[280px]">
          <div class="flex items-center gap-1.5">
            <button type="button" data-oc-sku="${_esc(it.codigo_repuesto)}" class="oc-sku-link font-mono font-bold text-brand-dark hover:text-brand-teal hover:underline">${_esc(it.codigo_repuesto)}</button>
            <span class="text-[10px] px-1 rounded bg-slate-100 text-slate-500">${_esc(it.unidad)}</span>
          </div>
          <div class="text-[11px] text-slate-600 truncate" title="${_esc(it.descripcion_repuesto)}">${_esc(it.descripcion_repuesto)}</div>
        </td>
        <td class="px-2 text-right tabular-nums">${_fmtCant(it.cantidad_pedida)}</td>
        <td class="px-2 text-right tabular-nums text-emerald-700 font-semibold">${_fmtCant(it.cantidad_recibida)}</td>
        <td class="px-2.5 text-right tabular-nums font-extrabold text-brand-teal">${_fmtCant(it.cantidad_pendiente)}</td>
        <td class="px-2.5 max-w-[200px]">
          ${it.pedidos_clientes_cnt > 0
            ? `<div class="text-[10.5px] font-bold text-amber-800">${it.pedidos_clientes_cnt} ped. (${_fmtCant(it.unidades_pedidos_clientes)} und)</div>
               <div class="text-[10px] text-slate-500 truncate" title="${_esc(it.top_cliente_esperando)}">${_esc(it.top_cliente_esperando)}</div>`
            : '<span class="text-[10.5px] text-slate-300">-</span>'}
        </td>
        ${verCostos ? `<td class="px-2.5 text-right tabular-nums font-semibold">${_fmtUsd(it.valor_pendiente_usd || 0)}</td>` : ''}
        <td class="px-2.5 text-center whitespace-nowrap">${_badgeEstadoOC(it)}</td>
      </tr>
    `).join('');

    tbody.querySelectorAll('.oc-open-btn').forEach(b => {
      b.addEventListener('click', () => abrirModalOrdenCompra(b.getAttribute('data-oc-open')));
    });
    tbody.querySelectorAll('.oc-pdf-btn').forEach(b => {
      b.addEventListener('click', () => abrirVisorPdfOC(b.getAttribute('data-oc-pdf'), false));
    });
    _bindMultiRqButtons(tbody);
    tbody.querySelectorAll('.oc-sku-link').forEach(b => {
      b.addEventListener('click', () => {
        const sku = b.getAttribute('data-oc-sku');
        if (sku && typeof window.abrirConsultaItem === 'function') window.abrirConsultaItem(sku);
      });
    });

    _renderPaginacion(pg.total, pg.totalPags, pg.ini, pg.fin, 'lineas de compra');
  }

  async function exportarOrdenesCompraExcel() {
    const esRQ = _estadoActivo === 'requisiciones';
    const esAdu = _estadoActivo === 'aduana';
    const params = _construirParamsOC(false);
    if (_creadorRqSel) params.set('creador_rq', _creadorRqSel);
    if (_rqEstadoFiltro && _rqEstadoFiltro !== 'todas') params.set('rq_estado', _rqEstadoFiltro);
    const filtrosAct = [];
    if (_tipoActivo !== 'todos') filtrosAct.push(_tipoActivo === 'importacion' ? 'FOR' : 'Local');
    if (_rqEstadoFiltro && _rqEstadoFiltro !== 'todas') filtrosAct.push(`Status: ${_rqEstadoFiltro}`);
    if (_creadorRqSel) filtrosAct.push(`Creador: ${_creadorRqSel.split(',')[0]}`);
    if (_busqueda) filtrosAct.push(`"${_busqueda}"`);
    const tagTxt = filtrosAct.length ? ` (${filtrosAct.join(' · ')})` : '';
    const nomTipo = esRQ ? 'Requisiciones (RQ → OC)' : (esAdu ? 'Tránsito / Aduana' : 'Requisiciones y OC');
    if (typeof window.mostrarToast === 'function') {
      window.mostrarToast(`Generando Excel de ${nomTipo}${tagTxt}...`, 'info');
    }
    try {
      const token = localStorage.getItem('tc_auth_token') || '';
      const headers = token ? { Authorization: `Bearer ${token}` } : {};
      const res = await fetch('/api/ordenes-compra/exportar-xlsx?' + params.toString(), {
        method: 'GET',
        headers,
        credentials: 'same-origin',
      });
      if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
      const disp = res.headers.get('Content-Disposition') || '';
      const mFn = disp.match(/filename\*?=(?:UTF-8''|"?)([^";]+)/i);
      const fileName = (mFn && mFn[1]) ? decodeURIComponent(mFn[1].replace(/"/g, '').trim()) : (esRQ ? 'Requisiciones_RQ_OC.xlsx' : 'OC_y_Requisiciones.xlsx');
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = fileName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      if (typeof window.mostrarToast === 'function') window.mostrarToast(`Excel descargado: ${fileName}`, 'ok');
    } catch (err) {
      if (typeof window.mostrarToast === 'function') window.mostrarToast('Error exportando Excel: ' + (err.message || err), 'err');
      else alert('Error exportando Excel: ' + (err.message || err));
    }
  }

  function toggleOrdenesCompra(mostrar) {
    if (mostrar && !_usuarioPuedeVerOC()) {
      if (typeof window.mostrarToast === 'function') window.mostrarToast('Modulo exclusivo para Administracion, Gerencia y Abastecimiento.', 'err');
      return;
    }
    _crearPanelOC();
    const panel = document.getElementById('panel-ordenes-compra');
    const navBtn = document.getElementById('nav-ordenes-compra');
    const clsAct = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition bg-brand-teal text-white shadow-sm';
    const clsInact = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800/70 hover:text-white';

    document.querySelectorAll('main > div, main > section, #main-content > div, .app-view').forEach(el => {
      if (el !== panel && el.id !== 'alert-box') el.classList.add('hidden');
    });

    if (mostrar) {
      if (typeof vistaActual !== 'undefined') vistaActual = 'ordenes_compra';
      const ttl = document.getElementById('page-title');
      if (ttl) ttl.textContent = 'Ordenes de Compra (OC) e Importaciones (En Vivo)';
      panel.classList.remove('hidden');
      document.querySelectorAll('aside nav .sb-item').forEach(b => {
        if (b !== navBtn && !b.classList.contains('hidden')) b.className = clsInact;
      });
      if (navBtn) navBtn.className = clsAct;
      cargarOrdenesCompra(!_lastData);
    } else {
      if (panel) panel.classList.add('hidden');
      if (navBtn) navBtn.className = clsInact;
    }
  }

  function inyectarMenuOC(userObj) {
    const permitido = _usuarioPuedeVerOC(userObj);
    const existente = document.getElementById('nav-ordenes-compra');
    if (!permitido) {
      if (existente) existente.style.display = 'none';
      const panel = document.getElementById('panel-ordenes-compra');
      if (panel) panel.classList.add('hidden');
      return;
    }
    if (existente) {
      existente.style.display = '';
      return;
    }

    const refBtn = document.getElementById('nav-transito-almacenes')
      || document.getElementById('nav-consulta-stock')
      || Array.from(document.querySelectorAll('aside button, aside a, nav button, nav a'))
        .find(el => /Transito Almacenes|Stock y Precio|Listado de comprobantes/i.test(el.textContent || ''));
    if (!refBtn || !refBtn.parentElement) return;

    const btn = document.createElement('button');
    btn.id = 'nav-ordenes-compra';
    btn.type = 'button';
    btn.title = 'Ordenes de Compra e Importaciones (En vivo)';
    btn.className = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800/70 hover:text-white';
    btn.innerHTML = '<svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 10h18M7 15h1m4 0h1m-7 4h12a3 3 0 003-3V8a3 3 0 00-3-3H6a3 3 0 00-3 3v8a3 3 0 003 3z"/></svg><span class="sb-label truncate">OC e Importaciones</span>';

    document.querySelectorAll('aside button, aside a, nav button, nav a').forEach(b => {
      if (b !== btn) {
        b.addEventListener('click', () => {
          const p = document.getElementById('panel-ordenes-compra');
          if (p && !p.classList.contains('hidden')) {
            p.classList.add('hidden');
            btn.className = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800/70 hover:text-white';
          }
        });
      }
    });

    btn.addEventListener('click', () => toggleOrdenesCompra(true));
    refBtn.parentElement.insertBefore(btn, refBtn.nextSibling);
  }

  window.__actualizarPermisoOrdenesCompra = function (userObj) { inyectarMenuOC(userObj); };
  window.exportarOrdenesCompraExcel = exportarOrdenesCompraExcel;
  window.abrirModalOrdenCompra = abrirModalOrdenCompra;
  window.abrirVisorPdfOC = abrirVisorPdfOC;
  window.abrirModuloOrdenesCompra = function () { toggleOrdenesCompra(true); };

  document.addEventListener('DOMContentLoaded', () => {
    inyectarMenuOC();
    setTimeout(() => inyectarMenuOC(), 260);
  });
})();
