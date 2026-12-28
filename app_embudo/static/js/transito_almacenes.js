(function () {
  function _zonaPermitidaJefe(userObj) {
    let u = userObj;
    if (!u) {
      try { u = JSON.parse(localStorage.getItem('tc_auth_user') || 'null'); }
      catch (_) { u = null; }
    }
    const rol = String((u && u.rol) || '').trim().toUpperCase();
    const ubi = String((u && (u.ubi_scope || u.region || u.zona)) || '').trim().toUpperCase();
    return { rol, ubi, esJefeZonaSurNorte: rol === 'JEFE_ZONA' && (ubi === 'SUR' || ubi === 'NORTE') };
  }

  const ROLES_TRANSITO = ['ADMIN_MAESTRO', 'GERENCIA_REPUESTOS', 'JEFE_ABASTECIMIENTO'];
  let _panelCreado = false;
  let _lastData = null;
  let _estadoActivo = 'en_transito'; // 'en_transito' | 'rq_pendientes' | 'recibidos' | 'todos'
  let _diasVentana = 180;
  let _origenSel = '';
  let _destinoSel = '';
  let _busqueda = '';
  let _soloRepuestos = true;
  let _incluirDirectas = false;
  let _creadorRqSel = '';
  let _rqEstadoFiltro = 'todas'; // 'todas' | 'en_camino' | 'demoradas' | 'parcial' | 'recibidos' | 'PR' | 'RV' | 'AP' | 'CO' | 'CE' | 'RE'
  let _prioFiltro = '';
  let _unegFiltro = '';
  let _paginaActual = 1;
  let _porPagina = 25;
  let _sortCol = '';
  let _sortDir = 'desc';
  let _vistaModo = 'items'; // 'items' | 'documentos' | 'rutas'
  let _debounceTimer = null;
  let _abortCtrl = null;
  let _trPdfBlobUrl = '';
  let _trPdfFname = 'Requisicion.pdf';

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

  function _usuarioPuedeVerTransito(userObj) {
    let u = userObj;
    if (!u) {
      try { u = JSON.parse(localStorage.getItem('tc_auth_user') || 'null'); }
      catch (_) { u = null; }
    }
    if (u && u.permisos && Array.isArray(u.permisos.vistas)) {
      return u.permisos.vistas.includes('transito_almacenes');
    }
    const info = _zonaPermitidaJefe(u);
    return ROLES_TRANSITO.includes(info.rol) || info.esJefeZonaSurNorte;
  }

  function _badgeEstadoTransito(it) {
    const sem = String(it.semaforo || 'normal');
    const lbl = _esc(it.estado_transito || 'EN TRANSITO');
    let main = '';
    if (sem === 'recibido') {
      main = `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-emerald-50 text-emerald-700 border-emerald-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    } else if (sem === 'demorado') {
      main = `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-rose-50 text-rose-700 border-rose-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    } else if (sem === 'rq_aprobada') {
      main = `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-purple-50 text-purple-800 border-purple-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    } else if (sem === 'alerta' || sem === 'parcial') {
      main = `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-amber-50 text-amber-800 border-amber-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    } else {
      main = `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-sky-50 text-sky-800 border-sky-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    }
    const rqEst = String(it.estado_rq_lbl || '').trim();
    if (rqEst && !lbl.toUpperCase().includes(rqEst.toUpperCase())) {
      const rqCls = (rqEst === 'Completada' || rqEst === 'Cerrada') ? 'text-emerald-700'
        : (rqEst === 'Aprobada' ? 'text-indigo-700' : (rqEst === 'Rechazada' ? 'text-rose-700' : 'text-amber-700'));
      return `<div class="flex flex-col items-center gap-0.5">${main}<span class="text-[9.5px] font-semibold ${rqCls}">RQ: ${_esc(rqEst)}</span></div>`;
    }
    return main;
  }

  function _revocarPdfBlobTr() {
    if (_trPdfBlobUrl) {
      try { URL.revokeObjectURL(_trPdfBlobUrl); } catch (_) {}
      _trPdfBlobUrl = '';
    }
  }

  function _asegurarModalVisorPdfTr() {
    if (document.getElementById('modal-visor-pdf-tr')) return;
    const modal = document.createElement('div');
    modal.id = 'modal-visor-pdf-tr';
    modal.className = 'hidden';
    modal.style.cssText = 'position:fixed;inset:0;z-index:9999;background:rgba(15,23,42,.68);backdrop-filter:blur(2px);display:none;align-items:center;justify-content:center;padding:12px;';
    modal.innerHTML = `
      <div class="oc-pdf-sheet" role="dialog" aria-modal="true" aria-labelledby="mtrpdf-titulo">
        <div class="oc-pdf-header">
          <div class="flex items-center gap-3 min-w-0">
            <div class="w-9 h-9 rounded-xl bg-indigo-500/20 border border-indigo-400/35 flex items-center justify-center shrink-0">
              <svg class="w-5 h-5 text-indigo-200" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z"/></svg>
            </div>
            <div class="min-w-0">
              <div class="flex flex-wrap items-center gap-2">
                <span class="px-2 py-0.5 rounded-md bg-sky-500/25 border border-sky-300/35 text-sky-100 text-[10px] font-extrabold uppercase tracking-wider">REQUISICIÓN (RQ) · SPRING ERP</span>
                <span class="text-[10px] text-slate-300">ESC para cerrar</span>
              </div>
              <h3 id="mtrpdf-titulo" class="text-sm sm:text-base font-extrabold tracking-tight text-white truncate mt-0.5">Requisición</h3>
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <button type="button" id="mtrpdf-btn-tab" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-white/20 bg-white/10 hover:bg-white/20 text-xs font-semibold text-white transition">Abrir pestaña</button>
            <button type="button" id="mtrpdf-btn-descargar" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-extrabold text-white transition shadow">Descargar PDF</button>
            <button type="button" id="mtrpdf-cerrar" class="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-xs font-extrabold text-white transition shadow">Cerrar &times;</button>
          </div>
        </div>
        <div id="mtrpdf-contenedor" class="oc-pdf-body"></div>
      </div>
    `;
    document.body.appendChild(modal);
    const cerrar = () => {
      modal.classList.add('hidden');
      modal.style.display = 'none';
      const cont = document.getElementById('mtrpdf-contenedor');
      if (cont) cont.innerHTML = '';
      _revocarPdfBlobTr();
    };
    document.getElementById('mtrpdf-cerrar').addEventListener('click', cerrar);
    modal.addEventListener('click', (e) => { if (e.target === modal) cerrar(); });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && modal.style.display !== 'none') cerrar();
    });
    document.getElementById('mtrpdf-btn-tab').addEventListener('click', () => {
      if (_trPdfBlobUrl) window.open(_trPdfBlobUrl, '_blank', 'noopener');
    });
    document.getElementById('mtrpdf-btn-descargar').addEventListener('click', () => {
      if (!_trPdfBlobUrl) return;
      const a = document.createElement('a');
      a.href = _trPdfBlobUrl;
      a.download = _trPdfFname;
      document.body.appendChild(a);
      a.click();
      a.remove();
    });
  }

  async function abrirVisorPdfRqTransito(rawRq, soloDescargar = false) {
    const cleanId = String(rawRq || '').replace(/^RQ-/i, '').trim();
    if (!cleanId) return;
    const fname = `RQ_${cleanId}.pdf`;
    const token = localStorage.getItem('tc_auth_token') || '';
    const headers = token ? { Authorization: `Bearer ${token}` } : {};

    if (soloDescargar) {
      try {
        const res = await fetch(`/api/transito-almacenes/rq/${encodeURIComponent(cleanId)}/pdf?download=1`, { headers });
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
        if (typeof window.mostrarToast === 'function') window.mostrarToast(`Error descargando PDF: ${err.message || err}`, 'err');
      }
      return;
    }

    _asegurarModalVisorPdfTr();
    _revocarPdfBlobTr();
    _trPdfFname = fname;
    const modal = document.getElementById('modal-visor-pdf-tr');
    const tit = document.getElementById('mtrpdf-titulo');
    const cont = document.getElementById('mtrpdf-contenedor');
    modal.classList.remove('hidden');
    modal.style.display = 'flex';
    tit.textContent = `Requisición de Traslado N° ${cleanId}`;
    cont.innerHTML = `<div class="flex flex-col items-center gap-3 p-8 text-center">
      <div class="w-10 h-10 rounded-full border-4 border-sky-200 border-t-sky-700 animate-spin"></div>
      <div class="text-sm font-bold text-slate-800">Generando PDF oficial desde Spring ERP...</div>
      <div class="text-xs text-slate-500">RQ-${_esc(cleanId)}</div>
    </div>`;
    try {
      const res = await fetch(`/api/transito-almacenes/rq/${encodeURIComponent(cleanId)}/pdf`, { headers });
      if (!res.ok) {
        let msg = `HTTP ${res.status}`;
        try { const j = await res.json(); if (j.detail) msg = j.detail; } catch (_) {}
        throw new Error(msg);
      }
      const pdfBlob = new Blob([await res.blob()], { type: 'application/pdf' });
      _trPdfBlobUrl = URL.createObjectURL(pdfBlob);
      cont.innerHTML = `<iframe src="${_trPdfBlobUrl}#toolbar=1&navpanes=0&view=FitH" title="PDF RQ-${_esc(cleanId)}"></iframe>`;
    } catch (err) {
      cont.innerHTML = `<div class="p-8 text-center space-y-2 max-w-md bg-white rounded-xl border border-rose-200 shadow-sm">
        <div class="text-sm font-extrabold text-rose-700">No se pudo cargar el PDF de la RQ</div>
        <div class="text-xs text-slate-600">${_esc(err.message || err)}</div>
        <button type="button" id="mtrpdf-retry" class="mt-2 px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold">Reintentar</button>
      </div>`;
      const rt = document.getElementById('mtrpdf-retry');
      if (rt) rt.addEventListener('click', () => abrirVisorPdfRqTransito(cleanId, false));
    }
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

  function _bindSortHeaders(thead) {
    if (!thead) return;
    thead.querySelectorAll('[data-tr-sort]').forEach(th => {
      th.addEventListener('click', () => {
        const col = th.getAttribute('data-tr-sort');
        if (_sortCol === col) _sortDir = _sortDir === 'asc' ? 'desc' : 'asc';
        else { _sortCol = col; _sortDir = 'desc'; }
        _paginaActual = 1;
        renderTablaTransito();
      });
    });
  }

  function _filtrarListaTrClient(arr) {
    const crUp = String(_creadorRqSel || '').trim().toUpperCase();
    const unUp = String(_unegFiltro || '').trim().toUpperCase();
    return (arr || []).filter(x => {
      if (crUp) {
        const cRow = String(x.creador_rq || '').trim().toUpperCase();
        const uRow = String(x.usuario_despacho || '').trim().toUpperCase();
        if (cRow !== crUp && uRow !== crUp) return false;
      }
      if (_prioFiltro && String(x.prioridad_cod || '') !== _prioFiltro) return false;
      if (unUp && String(x.unidad_negocio || '').trim().toUpperCase() !== unUp) return false;
      if (_rqEstadoFiltro === 'todas') return true;
      const sem = String(x.semaforo || '').toLowerCase();
      const estRq = String(x.estado_rq_cod || '').toUpperCase();
      if (_rqEstadoFiltro === 'demoradas') return !x.es_recibido && sem === 'demorado';
      if (_rqEstadoFiltro === 'en_camino') return !x.es_recibido && x.etapa === 'TRANSITO';
      if (_rqEstadoFiltro === 'parcial') return sem === 'parcial';
      if (_rqEstadoFiltro === 'recibidos') return Boolean(x.es_recibido);
      if (['PR', 'RV', 'AP', 'CO', 'CE', 'RE', 'AN'].includes(_rqEstadoFiltro)) return estRq === _rqEstadoFiltro;
      return true;
    });
  }

  function _paginarLista(arr) {
    const total = arr.length;
    const totalPags = Math.max(1, Math.ceil(total / _porPagina));
    if (_paginaActual > totalPags) _paginaActual = totalPags;
    if (_paginaActual < 1) _paginaActual = 1;
    const ini = (_paginaActual - 1) * _porPagina;
    const fin = Math.min(total, ini + _porPagina);
    return { slice: arr.slice(ini, fin), total, totalPags, ini, fin };
  }

  function _renderPaginacion(total, totalPags, ini, fin, etiqueta) {
    const foot = document.getElementById('tr-footer-info');
    const pagBox = document.getElementById('tr-paginacion');
    if (foot) {
      foot.textContent = total
        ? `Mostrando ${(ini + 1).toLocaleString('en-US')}–${fin.toLocaleString('en-US')} de ${total.toLocaleString('en-US')} ${etiqueta}`
        : `0 ${etiqueta}`;
    }
    if (!pagBox) return;
    if (!total) { pagBox.innerHTML = ''; return; }
    const btnCls = (dis, act) => act
      ? 'px-2 py-0.5 rounded border border-brand-teal bg-brand-teal text-white font-bold'
      : (dis ? 'px-2 py-0.5 rounded border border-slate-200 bg-slate-100 text-slate-400 cursor-not-allowed'
        : 'px-2 py-0.5 rounded border border-slate-300 bg-white hover:bg-slate-100 text-slate-700 font-semibold cursor-pointer');
    let pStart = Math.max(1, _paginaActual - 2);
    let pEnd = Math.min(totalPags, pStart + 4);
    if (pEnd - pStart + 1 < 5) pStart = Math.max(1, pEnd - 4);
    let pagsHtml = '';
    for (let p = pStart; p <= pEnd; p++) {
      pagsHtml += `<button type="button" data-tr-pag="${p}" class="${btnCls(false, p === _paginaActual)}">${p}</button>`;
    }
    pagBox.innerHTML = `
      <select id="tr-sel-pag-size" class="border border-slate-300 rounded px-1.5 py-0.5 bg-white text-[11px] font-semibold text-slate-700 mr-1">
        ${[25, 50, 100, 250].map(sz => `<option value="${sz}" ${_porPagina === sz ? 'selected' : ''}>${sz} / pag</option>`).join('')}
      </select>
      <button type="button" data-tr-pag="1" ${_paginaActual <= 1 ? 'disabled' : ''} class="${btnCls(_paginaActual <= 1, false)}">&laquo;</button>
      <button type="button" data-tr-pag="${_paginaActual - 1}" ${_paginaActual <= 1 ? 'disabled' : ''} class="${btnCls(_paginaActual <= 1, false)}">Ant.</button>
      ${pagsHtml}
      <button type="button" data-tr-pag="${_paginaActual + 1}" ${_paginaActual >= totalPags ? 'disabled' : ''} class="${btnCls(_paginaActual >= totalPags, false)}">Sig.</button>
      <button type="button" data-tr-pag="${totalPags}" ${_paginaActual >= totalPags ? 'disabled' : ''} class="${btnCls(_paginaActual >= totalPags, false)}">&raquo;</button>
      <span class="ml-1 text-[10.5px] text-slate-500">Pag. ${_paginaActual}/${totalPags}</span>
    `;
    const selSz = document.getElementById('tr-sel-pag-size');
    if (selSz) {
      selSz.addEventListener('change', (e) => {
        _porPagina = Number(e.target.value || 25);
        _paginaActual = 1;
        renderTablaTransito();
      });
    }
    pagBox.querySelectorAll('[data-tr-pag]').forEach(b => {
      b.addEventListener('click', () => {
        if (b.disabled) return;
        const p = Number(b.getAttribute('data-tr-pag') || 1);
        if (p >= 1 && p <= totalPags && p !== _paginaActual) {
          _paginaActual = p;
          renderTablaTransito();
        }
      });
    });
  }

  function _renderRqBadgePdf(rawRq) {
    const clean = String(rawRq || '').replace(/^RQ-/i, '').trim();
    if (!clean || !/^[A-Za-z0-9]{4,15}$/.test(clean)) return '';
    return `<button type="button" data-tr-rq-pdf="${_esc(clean)}" class="tr-rq-pdf-btn inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-indigo-300 bg-indigo-50 hover:bg-indigo-600 hover:text-white text-indigo-800 text-[9.5px] font-bold transition" title="Ver PDF oficial de Requisición RQ-${_esc(clean)}">RQ-${_esc(clean)} <span class="text-[8.5px] font-extrabold opacity-80">PDF</span></button>`;
  }

  function _asegurarModalDocTransferencia() {
    if (document.getElementById('modal-doc-transferencia')) return;
    const modal = document.createElement('div');
    modal.id = 'modal-doc-transferencia';
    modal.className = 'hidden fixed inset-0 bg-slate-950/60 backdrop-blur-[1px] flex items-center justify-center p-3 sm:p-5';
    modal.style.zIndex = '9985';
    modal.innerHTML = `
      <div class="oc-det-sheet" role="dialog" aria-modal="true">
        <div class="oc-det-header">
          <div>
            <div class="flex items-center gap-2">
              <span id="mtr-badge-tipo" class="px-2 py-0.5 rounded bg-sky-500/20 border border-sky-400/30 text-sky-200 text-[10px] font-bold uppercase tracking-wider">SPRING ERP</span>
              <h3 id="mtr-titulo" class="text-sm sm:text-base font-extrabold tracking-tight text-white">Detalle de Transferencia</h3>
            </div>
            <p id="mtr-subtitulo" class="text-[11px] text-sky-100/90 mt-0.5">-</p>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <button type="button" id="mtr-btn-pdf-rq" class="hidden px-2.5 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-bold text-white transition">Ver PDF RQ</button>
            <button type="button" id="mtr-btn-print" class="px-2.5 py-1.5 rounded-lg bg-white/15 hover:bg-white/25 border border-white/25 text-xs font-semibold text-white transition">Imprimir</button>
            <button type="button" id="mtr-btn-cerrar" class="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-xs font-bold text-white transition">Cerrar &times;</button>
          </div>
        </div>

        <div id="mtr-body" class="p-4 sm:p-5 overflow-y-auto space-y-4 text-xs flex-1">
          <div class="py-10 text-center text-slate-400">Consultando documento en Spring ERP...</div>
        </div>
      </div>
    `;
    document.body.appendChild(modal);

    document.getElementById('mtr-btn-cerrar').addEventListener('click', () => modal.classList.add('hidden'));
    modal.addEventListener('click', (e) => {
      if (e.target === modal) modal.classList.add('hidden');
    });
    document.addEventListener('keydown', (e) => {
      const pdfM = document.getElementById('modal-visor-pdf-tr');
      if (e.key === 'Escape' && !modal.classList.contains('hidden') && (!pdfM || pdfM.classList.contains('hidden'))) {
        modal.classList.add('hidden');
      }
    });
    document.getElementById('mtr-btn-print').addEventListener('click', () => window.print());
  }

  async function abrirModalDocumentoTransferencia(tipoDoc, numero) {
    const t = String(tipoDoc || 'NT').trim().toUpperCase();
    const n = String(numero || '').trim();
    if (!n) return;
    _asegurarModalDocTransferencia();
    const modal = document.getElementById('modal-doc-transferencia');
    const body = document.getElementById('mtr-body');
    const tit = document.getElementById('mtr-titulo');
    const sub = document.getElementById('mtr-subtitulo');
    const bdg = document.getElementById('mtr-badge-tipo');

    modal.classList.remove('hidden');
    tit.textContent = `${t}-${n}`;
    sub.textContent = 'Consultando trazabilidad en Spring ERP...';
    body.innerHTML = '<div class="py-12 text-center text-xs text-slate-400">Cargando cabecera, guia, almacenes y lineas desde Spring ERP...</div>';

    try {
      const res = await fetch(`/api/transito-almacenes/documento/${encodeURIComponent(t)}/${encodeURIComponent(n)}`);
      const data = await res.json();
      if (!res.ok || !data.ok) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      const c = data.cabecera || {};
      const lineas = data.lineas || [];
      const verCostos = Boolean(data.ver_costos);

      bdg.textContent = c.tipo_doc === 'RQ'
        ? `REQUISICION DE TRASLADO (${c.transaccion_cod || 'TIE'})`
        : `TRANSFERENCIA ${c.transaccion_cod || 'TIE'} · ${c.estado || ''}`;
      tit.textContent = `${c.doc_label || (t + '-' + n)}${c.guia_remision ? '  ·  Guia ' + c.guia_remision : ''}`;
      sub.textContent = `${c.almacen_origen_cod} (${c.almacen_origen})  →  ${c.almacen_destino_cod} (${c.almacen_destino})`;

      const totEnv = lineas.reduce((a, x) => a + Number(x.cantidad_enviada || 0), 0);
      const totRec = lineas.reduce((a, x) => a + Number(x.cantidad_recibida || 0), 0);
      const totPend = lineas.reduce((a, x) => a + Number(x.cantidad_pendiente || 0), 0);
      const totUsd = lineas.reduce((a, x) => a + Number(x.valor_usd || 0), 0);

      let ntsHtml = '';
      if (Array.isArray(c.nts_vinculadas) && c.nts_vinculadas.length) {
        ntsHtml = `
          <div class="rounded-xl border border-sky-200 bg-sky-50/70 p-3">
            <div class="text-[11px] font-bold text-sky-900 mb-1.5">Notas de Transferencia (NT) despachadas para esta Requisicion:</div>
            <div class="flex flex-wrap gap-2">
              ${c.nts_vinculadas.map(nt => `
                <button type="button" data-open-nt="${_esc(nt.nro_transferencia)}"
                  class="mtr-link-nt inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white border border-sky-300 hover:border-brand-teal text-xs font-bold text-brand-dark shadow-2xs">
                  <span class="font-mono">${_esc(nt.doc_label)}</span>
                  ${nt.guia_remision ? `<span class="text-[10.5px] text-sky-700">(${_esc(nt.guia_remision)})</span>` : ''}
                  <span class="px-1.5 py-0.2 rounded text-[10px] ${nt.recibida ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'}">${nt.recibida ? 'RECIBIDA' : 'EN CAMINO'}</span>
                </button>
              `).join('')}
            </div>
          </div>
        `;
      }

      const rqClean = String(c.requisicion_ref || '').replace(/^RQ-/i, '').trim();
      const btnPdfRq = document.getElementById('mtr-btn-pdf-rq');
      if (btnPdfRq) {
        if (rqClean && /^[A-Za-z0-9]{4,15}$/.test(rqClean)) {
          btnPdfRq.classList.remove('hidden');
          btnPdfRq.textContent = `Ver PDF RQ-${rqClean}`;
          btnPdfRq.onclick = () => abrirVisorPdfRqTransito(rqClean, false);
        } else {
          btnPdfRq.classList.add('hidden');
          btnPdfRq.onclick = null;
        }
      }
      const rqLinkHtml = (c.tipo_doc !== 'RQ' && rqClean)
        ? `<span class="inline-flex items-center gap-1.5 flex-wrap">
             <button type="button" id="mtr-open-rq" data-rq="${_esc(rqClean)}" class="font-mono font-bold text-indigo-700 hover:underline">RQ-${_esc(rqClean)}</button>
             ${_renderRqBadgePdf(rqClean)}
           </span>`
        : (rqClean ? _renderRqBadgePdf(rqClean) : `<span class="font-mono font-semibold text-slate-700">-</span>`);

      body.innerHTML = `
        <!-- Flujo Visual Origen -> Intermedio -> Destino -->
        <div class="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div class="rounded-xl border border-slate-200 bg-slate-50 p-3">
            <div class="text-[10px] font-bold uppercase tracking-wider text-slate-400">1. Almacen Salida (Origen)</div>
            <div class="font-mono text-sm font-extrabold text-slate-900 mt-0.5">${_esc(c.almacen_origen_cod)}</div>
            <div class="text-xs text-slate-600 font-medium">${_esc(c.almacen_origen)}</div>
            <div class="text-[11px] text-slate-500 mt-1">Fecha: <strong>${_esc(c.fecha_salida || '-')}</strong></div>
            <div class="text-[11px] text-slate-500">Usuario: <strong>${_esc(c.usuario_despacho || '-')}</strong></div>
          </div>

          <div class="rounded-xl border border-sky-200 bg-sky-50/60 p-3">
            <div class="text-[10px] font-bold uppercase tracking-wider text-sky-700">2. Trazabilidad / Transporte</div>
            <div class="font-mono text-sm font-extrabold text-brand-dark mt-0.5">${_esc(c.guia_remision || c.almacen_intermedio || 'SIN GUIA')}</div>
            <div class="text-[11px] text-slate-600 mt-0.5">Via: <strong>${_esc(c.almacen_intermedio || 'INTERMEDIO')}</strong> &middot; Dias: <strong>${c.dias_transito || 0} d</strong></div>
            <div class="text-[11px] text-slate-600 mt-1">Requisicion: ${rqLinkHtml}</div>
            ${c.comentario ? `<div class="text-[11px] text-slate-600 mt-1 break-words">Obs: <strong>${_esc(c.comentario)}</strong></div>` : ''}
          </div>

          <div class="rounded-xl border ${c.estado === 'RECIBIDO' ? 'border-emerald-200 bg-emerald-50/60' : 'border-amber-200 bg-amber-50/50'} p-3">
            <div class="text-[10px] font-bold uppercase tracking-wider ${c.estado === 'RECIBIDO' ? 'text-emerald-700' : 'text-amber-800'}">3. Almacen Llegada (Destino)</div>
            <div class="font-mono text-sm font-extrabold text-slate-900 mt-0.5">${_esc(c.almacen_destino_cod)}</div>
            <div class="text-xs text-slate-700 font-medium">${_esc(c.almacen_destino)}</div>
            <div class="text-[11px] text-slate-600 mt-1">Ingreso (TII): <strong>${c.nro_ingreso_destino ? 'NT-' + _esc(c.nro_ingreso_destino) : 'Pendiente recepcion'}</strong></div>
            <div class="text-[11px] text-slate-600">Fecha Recep.: <strong>${_esc(c.fecha_recepcion || '-')}</strong> ${c.usuario_recepcion ? `(${_esc(c.usuario_recepcion)})` : ''}</div>
          </div>
        </div>

        ${ntsHtml}

        <!-- Resumen numerico del documento -->
        <div class="grid grid-cols-2 sm:grid-cols-${verCostos ? '5' : '4'} gap-2.5">
          <div class="rounded-lg border border-slate-200 p-2.5 bg-white">
            <div class="text-[10px] font-bold uppercase text-slate-400">Items / Lineas</div>
            <div class="text-base font-extrabold text-slate-900">${_fmtCant(lineas.length)}</div>
          </div>
          <div class="rounded-lg border border-slate-200 p-2.5 bg-white">
            <div class="text-[10px] font-bold uppercase text-slate-400">${c.tipo_doc === 'RQ' ? 'Und. Solicitadas' : 'Und. Enviadas'}</div>
            <div class="text-base font-extrabold text-slate-900">${_fmtCant(totEnv)}</div>
          </div>
          <div class="rounded-lg border border-slate-200 p-2.5 bg-white">
            <div class="text-[10px] font-bold uppercase text-slate-400">${c.tipo_doc === 'RQ' ? 'Und. Despachadas' : 'Und. Recibidas'}</div>
            <div class="text-base font-extrabold text-emerald-700">${_fmtCant(totRec)}</div>
          </div>
          <div class="rounded-lg border border-slate-200 p-2.5 bg-white">
            <div class="text-[10px] font-bold uppercase text-slate-400">${c.tipo_doc === 'RQ' ? 'Und. Por Despachar' : 'Und. en Camino'}</div>
            <div class="text-base font-extrabold text-brand-teal">${_fmtCant(totPend)}</div>
          </div>
          ${verCostos ? `
          <div class="rounded-lg border border-slate-200 p-2.5 bg-white">
            <div class="text-[10px] font-bold uppercase text-slate-400">Costo Valorizado</div>
            <div class="text-base font-extrabold text-emerald-700">${_fmtUsd(totUsd)}</div>
          </div>` : ''}
        </div>

        <!-- Tabla de Lineas del Documento con Stock Actual en Origen y Destino -->
        <div class="border border-slate-200 rounded-xl overflow-hidden">
          <div class="overflow-x-auto">
            <table class="w-full text-xs text-left border-collapse">
              <thead class="bg-slate-900 text-white text-[11px] uppercase">
                <tr>
                  <th class="px-2.5 py-2">#</th>
                  <th class="px-3 py-2">Codigo Repuesto</th>
                  <th class="px-3 py-2">Descripcion</th>
                  <th class="px-2.5 py-2">Linea / Ubic.</th>
                  <th class="px-2.5 py-2 text-right">${c.tipo_doc === 'RQ' ? 'Solicitado' : 'Enviado'}</th>
                  <th class="px-2.5 py-2 text-right">${c.tipo_doc === 'RQ' ? 'Atendido' : 'Recibido'}</th>
                  <th class="px-2.5 py-2 text-right">${c.tipo_doc === 'RQ' ? 'Pendiente' : 'En Camino'}</th>
                  <th class="px-2.5 py-2 text-right" title="Stock disponible hoy en Almacen Origen">Disp. ${_esc(c.almacen_origen_cod)}</th>
                  <th class="px-2.5 py-2 text-right" title="Stock disponible hoy en Almacen Destino">Disp. ${_esc(c.almacen_destino_cod)}</th>
                  ${verCostos ? '<th class="px-3 py-2 text-right">Valor USD</th>' : ''}
                </tr>
              </thead>
              <tbody class="divide-y divide-slate-100 bg-white">
                ${lineas.map(l => `
                  <tr class="hover:bg-sky-50/50">
                    <td class="px-2.5 py-2 text-slate-400 font-mono">${l.secuencia}</td>
                    <td class="px-3 py-2 whitespace-nowrap">
                      <button type="button" data-mtr-sku="${_esc(l.codigo_repuesto)}" class="mtr-sku-btn font-mono font-bold text-brand-dark hover:text-brand-teal hover:underline">${_esc(l.codigo_repuesto)}</button>
                      <span class="ml-1 text-[10px] text-slate-400">${_esc(l.unidad)}</span>
                    </td>
                    <td class="px-3 py-2 text-slate-800">${_esc(l.descripcion_repuesto)}</td>
                    <td class="px-2.5 py-2 text-[11px] text-slate-500 whitespace-nowrap">
                      <div>${_esc(l.linea || '-')}</div>
                      ${l.ubicacion ? `<div class="font-mono text-[10px] text-slate-400">Ubic: ${_esc(l.ubicacion)}</div>` : ''}
                    </td>
                    <td class="px-2.5 py-2 text-right tabular-nums font-semibold">${_fmtCant(l.cantidad_enviada)}</td>
                    <td class="px-2.5 py-2 text-right tabular-nums text-emerald-700 font-semibold">${_fmtCant(l.cantidad_recibida)}</td>
                    <td class="px-2.5 py-2 text-right tabular-nums font-extrabold ${l.cantidad_pendiente > 0 ? 'text-brand-teal' : 'text-slate-400'}">${_fmtCant(l.cantidad_pendiente)}</td>
                    <td class="px-2.5 py-2 text-right tabular-nums ${l.stock_origen_disp > 0 ? 'text-slate-700 font-semibold' : 'text-rose-500'}">${_fmtCant(l.stock_origen_disp)}</td>
                    <td class="px-2.5 py-2 text-right tabular-nums ${l.stock_destino_disp > 0 ? 'text-emerald-700 font-semibold' : 'text-amber-600 font-semibold'}">${_fmtCant(l.stock_destino_disp)}</td>
                    ${verCostos ? `<td class="px-3 py-2 text-right tabular-nums font-semibold text-slate-800">${_fmtUsd(l.valor_usd || 0)}</td>` : ''}
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </div>
      `;

      body.querySelectorAll('.mtr-link-nt').forEach(b => {
        b.addEventListener('click', () => abrirModalDocumentoTransferencia('NT', b.getAttribute('data-open-nt')));
      });
      const btnOpenRq = document.getElementById('mtr-open-rq');
      if (btnOpenRq) {
        btnOpenRq.addEventListener('click', () => abrirModalDocumentoTransferencia('RQ', btnOpenRq.getAttribute('data-rq')));
      }
      body.querySelectorAll('.tr-rq-pdf-btn').forEach(b => {
        b.addEventListener('click', () => abrirVisorPdfRqTransito(b.getAttribute('data-tr-rq-pdf'), false));
      });
      body.querySelectorAll('.mtr-sku-btn').forEach(b => {
        b.addEventListener('click', () => {
          const sku = b.getAttribute('data-mtr-sku');
          if (sku && typeof window.abrirConsultaItem === 'function') {
            modal.classList.add('hidden');
            window.abrirConsultaItem(sku);
          }
        });
      });
    } catch (err) {
      body.innerHTML = `<div class="py-10 text-center text-xs font-semibold text-rose-600">No se pudo cargar el documento: ${_esc(err.message || err)}</div>`;
    }
  }

  function _crearPanelTransito() {
    if (_panelCreado && document.getElementById('panel-transito-almacenes')) return;
    _panelCreado = true;

    let mainContainer = document.querySelector('main') || document.querySelector('#main-content') || document.querySelector('.content-area');
    if (!mainContainer) {
      const aside = document.querySelector('aside');
      mainContainer = (aside && aside.nextElementSibling) ? aside.nextElementSibling : document.body;
    }

    const panel = document.createElement('div');
    panel.id = 'panel-transito-almacenes';
    panel.className = 'hidden space-y-2.5 w-full';
    panel.innerHTML = `
      <!-- Encabezado del Modulo -->
      <div class="bg-white rounded-xl border border-slate-200/85 px-4 py-2.5 shadow-sm flex flex-wrap items-center justify-between gap-2">
        <div>
          <div class="flex flex-wrap items-center gap-2">
            <span class="px-2 py-0.5 rounded bg-sky-100 text-sky-800 text-[10.5px] font-bold uppercase tracking-wide">Spring ERP en Vivo &middot; RQ &rarr; TIE &rarr; INTERMEDIO &rarr; TII</span>
            <h2 class="text-base sm:text-lg font-extrabold text-slate-900 tracking-tight">Transferencias y Transito entre Almacenes</h2>
          </div>
          <p class="text-xs text-slate-500 mt-0.5">Control integral en tiempo real: <strong>requisiciones por despachar (RQ)</strong>, <strong>repuestos en camino (NT/Guia)</strong>, recepcion en destino y rutas activas entre sedes.</p>
        </div>
        <div class="flex flex-wrap items-center gap-2 no-print">
          <span id="tr-badge-latencia" class="text-[11px] font-medium text-slate-400"></span>
          <button type="button" id="tr-btn-dash" class="bi-tab-btn" title="Abrir Dashboard Analítico Histórico (Sankey / SLA / Asesores)">
            <svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 3v18h18M7 16l4-5 4 3 5-7"/></svg>
            <span>Dashboard Analítico</span>
          </button>
          <button type="button" id="tr-btn-refrescar" class="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 transition">
            Actualizar en Vivo
          </button>
          <button type="button" id="tr-btn-excel" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-emerald-600/30 bg-emerald-50 hover:bg-emerald-600 hover:text-white text-emerald-800 text-xs font-bold transition shadow-xs" title="Descargar Excel respetando todos los filtros activos">
            <svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M7 10l5 5m0 0l5-5m-5 5V3"/></svg>
            <span id="tr-btn-excel-lbl">Excel Tránsito (.xlsx)</span>
          </button>
        </div>
      </div>

      <!-- KPIs Pasteles ERP -->
      <div id="tr-kpis-grid" class="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-7 gap-2.5">
        <div class="oc-kpi-card oc-kpi-slate">
          <p id="tr-lbl-kpi-docs" class="text-[10px] font-bold uppercase tracking-wide text-slate-600">Transferencias (NT)</p>
          <p id="tr-kpi-docs" class="text-xl font-extrabold text-slate-900 mt-0.5 tabular-nums">-</p>
          <p class="text-[10.5px] text-slate-500">Documentos activos</p>
        </div>
        <div class="oc-kpi-card oc-kpi-teal">
          <p id="tr-lbl-kpi-und" class="text-[10px] font-bold uppercase tracking-wide text-teal-800">Unidades en Camino</p>
          <p id="tr-kpi-und" class="text-xl font-extrabold text-teal-900 mt-0.5 tabular-nums">-</p>
          <p id="tr-kpi-env" class="text-[10.5px] text-teal-700/80">Enviadas: -</p>
        </div>
        <div class="oc-kpi-card oc-kpi-sky">
          <p class="text-[10px] font-bold uppercase tracking-wide text-sky-800">Codigos / SKUs</p>
          <p id="tr-kpi-skus" class="text-xl font-extrabold text-sky-900 mt-0.5 tabular-nums">-</p>
          <p id="tr-kpi-lineas" class="text-[10.5px] text-sky-800/80">- lineas detalle</p>
        </div>
        <div class="oc-kpi-card oc-kpi-indigo">
          <p class="text-[10px] font-bold uppercase tracking-wide text-indigo-800">Rutas Activas</p>
          <p id="tr-kpi-rutas" class="text-xl font-extrabold text-indigo-900 mt-0.5 tabular-nums">-</p>
          <p class="text-[10.5px] text-indigo-700/80">Origen &rarr; Destino</p>
        </div>
        <div id="tr-card-dem" class="cursor-pointer oc-kpi-card oc-kpi-rose" title="Clic para filtrar solo demoradas">
          <p class="text-[10px] font-bold uppercase tracking-wide text-rose-800">Demoradas (&gt;7 dias)</p>
          <p id="tr-kpi-dem" class="text-xl font-extrabold text-rose-800 mt-0.5 tabular-nums">-</p>
          <p class="text-[10.5px] text-rose-700/80">Clic para filtrar</p>
        </div>
        <div id="tr-card-rq" class="cursor-pointer oc-kpi-card oc-kpi-amber" title="Clic para ver Requisiciones de transferencia pendientes de despachar">
          <p class="text-[10px] font-bold uppercase tracking-wide text-amber-800">RQ por Despachar</p>
          <p id="tr-kpi-rq" class="text-xl font-extrabold text-amber-900 mt-0.5 tabular-nums">-</p>
          <p id="tr-kpi-rq-und" class="text-[10.5px] text-amber-800/80">- und. solicitadas</p>
        </div>
        <div id="tr-card-valor" class="oc-kpi-card oc-kpi-emerald">
          <p class="text-[10px] font-bold uppercase tracking-wide text-emerald-800">Costo Valorizado</p>
          <p id="tr-kpi-usd" class="text-lg font-extrabold text-emerald-900 mt-0.5 tabular-nums">-</p>
          <p class="text-[10.5px] text-emerald-800/80">Valorizado USD</p>
        </div>
      </div>

      <!-- Controles y Filtros -->
      <div class="bg-white rounded-xl border border-slate-200/85 p-2.5 shadow-sm space-y-2">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex flex-wrap items-center gap-2">
            <!-- Etapa / Estado del traslado -->
            <div class="tc-segmented flex-wrap">
              <button type="button" data-tr-est="en_transito" class="tr-est-btn px-3 py-1.5 text-xs font-bold rounded-lg bg-brand-dark text-white">En Camino (TIE)</button>
              <button type="button" data-tr-est="rq_pendientes" class="tr-est-btn px-3 py-1.5 text-xs font-semibold rounded-lg text-slate-600 hover:text-slate-900">RQ por Despachar</button>
              <button type="button" data-tr-est="recibidos" class="tr-est-btn px-3 py-1.5 text-xs font-semibold rounded-lg text-slate-600 hover:text-slate-900">Ya Recibidos</button>
              <button type="button" data-tr-est="todos" class="tr-est-btn px-3 py-1.5 text-xs font-semibold rounded-lg text-slate-600 hover:text-slate-900">Todos</button>
            </div>

            <!-- Modo de visualizacion -->
            <div class="tc-segmented flex-wrap">
              <button type="button" id="tr-modo-items" class="px-3 py-1.5 text-xs font-bold rounded-lg bg-brand-teal text-white">Por Repuesto</button>
              <button type="button" id="tr-modo-docs" class="px-3 py-1.5 text-xs font-semibold rounded-lg text-slate-600 hover:text-slate-900">Por Guia / Documento</button>
              <button type="button" id="tr-modo-rutas" class="px-3 py-1.5 text-xs font-semibold rounded-lg text-slate-600 hover:text-slate-900">Por Ruta (Origen &rarr; Destino)</button>
            </div>
          </div>

          <div class="flex flex-wrap items-center gap-2">
            <label class="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-slate-50 text-xs font-semibold text-slate-700 cursor-pointer" title="Excluye traslados internos de herramientas de taller, activo fijo y suministros">
              <input type="checkbox" id="tr-chk-solo-rep" checked class="rounded border-slate-300" />
              <span>Solo Repuestos</span>
            </label>
            <label id="tr-wrap-directas" class="hidden items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-slate-50 text-xs font-semibold text-slate-700 cursor-pointer" title="Incluir transferencias directas inmediatas (TRA) sin paso por almacen INTERMEDIO">
              <input type="checkbox" id="tr-chk-directas" class="rounded border-slate-300" />
              <span>Incluir Directas (TRA)</span>
            </label>
            <select id="tr-sel-dias" class="border border-slate-300 text-xs font-semibold rounded-lg px-2.5 py-1.5 bg-white text-slate-700">
              <option value="30">Ultimos 30 dias</option>
              <option value="90">Ultimos 90 dias</option>
              <option value="180" selected>Ultimos 6 meses</option>
              <option value="365">Ultimo anio (365d)</option>
            </select>
            <button type="button" id="tr-btn-limpiar" class="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-xs font-semibold text-slate-600">Limpiar filtros</button>
          </div>
        </div>

        <!-- Pildoras de Status Spring ERP -->
        <div class="flex flex-wrap items-center justify-between gap-2 py-1.5 border-y border-slate-100">
          <div id="tr-status-pills" class="flex flex-wrap items-center gap-1.5">
            <span class="text-[10px] font-bold uppercase text-slate-400 mr-0.5">Status:</span>
            <button type="button" data-tr-st="todas" class="tr-st-btn px-2 py-0.5 rounded-full text-[10.5px] font-bold bg-slate-800 text-white">Todos</button>
            <button type="button" data-tr-st="demoradas" class="tr-st-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-rose-50 text-rose-800 border border-rose-200">Demoradas</button>
            <button type="button" data-tr-st="parcial" class="tr-st-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-amber-50 text-amber-800 border border-amber-200">Parcial</button>
            <button type="button" data-tr-st="en_camino" class="tr-st-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-sky-50 text-sky-800 border border-sky-200">En Camino</button>
            <button type="button" data-tr-st="PR" class="tr-st-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-slate-100 text-slate-700 border border-slate-200">En Preparación</button>
            <button type="button" data-tr-st="RV" class="tr-st-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-sky-50 text-sky-800 border border-sky-200">Revisada</button>
            <button type="button" data-tr-st="AP" class="tr-st-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-indigo-50 text-indigo-800 border border-indigo-200">Aprobada</button>
            <button type="button" data-tr-st="CO" class="tr-st-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200">Completada</button>
            <button type="button" data-tr-st="CE" class="tr-st-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-slate-100 text-slate-700 border border-slate-200">Cerrada</button>
            <button type="button" data-tr-st="recibidos" class="tr-st-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold bg-emerald-50 text-emerald-800 border border-emerald-200">Recibidos</button>
          </div>
          <span id="tr-filtro-resumen" class="text-[11px] text-slate-500 font-medium"></span>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-2">
          <div class="lg:col-span-3 relative">
            <input id="tr-inp-buscar" type="search" autocomplete="off" placeholder="Buscar NT, Guia, RQ, SKU, Nro Parte, Asesor, Aprobador, Sede..." class="w-full border border-slate-300 text-xs rounded-lg px-2.5 py-1.5 bg-white text-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500/25 focus:border-sky-500" />
          </div>
          <div class="lg:col-span-2">
            <select id="tr-sel-creador" class="w-full border border-emerald-200 text-xs rounded-lg px-2 py-1.5 bg-emerald-50/40 text-emerald-950 font-semibold" title="Filtrar por asesor / persona que creó la RQ">
              <option value="">Asesor / Creador RQ: Todos</option>
            </select>
          </div>
          <div class="lg:col-span-1">
            <select id="tr-sel-prio" class="w-full border border-slate-300 text-xs rounded-lg px-1.5 py-1.5 bg-white text-slate-700 font-semibold" title="Filtrar por prioridad">
              <option value="">Prioridad</option>
              <option value="3">Muy Urgente</option>
              <option value="2">Urgente</option>
              <option value="1">Normal</option>
            </select>
          </div>
          <div class="lg:col-span-1">
            <select id="tr-sel-uneg" class="w-full border border-slate-300 text-xs rounded-lg px-1.5 py-1.5 bg-white text-slate-700 font-semibold" title="Filtrar por Unidad de Negocio / Sede">
              <option value="">Sede</option>
            </select>
          </div>
          <div class="lg:col-span-2">
            <select id="tr-sel-origen" class="w-full border border-slate-300 text-xs rounded-lg px-2 py-1.5 bg-white text-slate-700">
              <option value="">Desde: Todos</option>
            </select>
          </div>
          <div class="lg:col-span-1 flex items-center justify-center">
            <button type="button" id="tr-btn-swap" title="Invertir Almacen de Salida y Destino" class="w-full px-2 py-1.5 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-xs font-bold text-slate-600">&harr;</button>
          </div>
          <div class="lg:col-span-2">
            <select id="tr-sel-destino" class="w-full border border-slate-300 text-xs rounded-lg px-2 py-1.5 bg-white text-slate-700">
              <option value="">Hacia: Todos</option>
            </select>
          </div>
        </div>

        <!-- Pildoras rapidas de Rutas Principales -->
        <div id="tr-rutas-chips" class="flex flex-wrap items-center gap-1.5 pt-0.5"></div>
      </div>

      <!-- Tabla Principal -->
      <div class="bg-white rounded-xl border border-slate-200/85 shadow-sm overflow-hidden">
        <div class="overflow-x-auto max-h-[72vh] overflow-y-auto thin-scroll">
          <table class="tc-compact-table w-full text-xs text-left border-collapse">
            <thead id="tr-thead" class="bg-slate-900 text-white sticky top-0 z-10"></thead>
            <tbody id="tr-tbody" class="divide-y divide-slate-100 bg-white">
              <tr><td colspan="11" class="px-4 py-10 text-center text-slate-400">Cargando transferencias entre almacenes desde Spring ERP...</td></tr>
            </tbody>
          </table>
        </div>
        <div class="px-4 py-2 border-t border-slate-200 bg-slate-50/80 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-600">
          <span id="tr-footer-info">-</span>
          <div id="tr-paginacion" class="flex flex-wrap items-center gap-1.5"></div>
          <span class="text-slate-400">Clic en <strong>PDF</strong> para ver la Requisición oficial, o en <strong>NT / SKU</strong> para el detalle</span>
        </div>
      </div>
    `;

    mainContainer.appendChild(panel);

    // Eventos
    const btnDashTR = document.getElementById('tr-btn-dash');
    if (btnDashTR) btnDashTR.addEventListener('click', () => { if (typeof window.toggleDashboardTransito === 'function') window.toggleDashboardTransito(); });
    document.getElementById('tr-btn-refrescar').addEventListener('click', () => cargarTransitoAlmacenes(true));
    document.getElementById('tr-btn-excel').addEventListener('click', exportarTransitoAlmacenesExcel);
    document.getElementById('tr-card-rq').addEventListener('click', () => {
      _estadoActivo = (_estadoActivo === 'rq_pendientes') ? 'en_transito' : 'rq_pendientes';
      _paginaActual = 1;
      _actualizarEstilosBotones();
      cargarTransitoAlmacenes(true);
    });
    document.getElementById('tr-card-dem').addEventListener('click', () => {
      _rqEstadoFiltro = (_rqEstadoFiltro === 'demoradas') ? 'todas' : 'demoradas';
      _paginaActual = 1;
      _actualizarEstilosBotones();
      renderTablaTransito();
    });
    panel.querySelectorAll('.tr-st-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        _rqEstadoFiltro = btn.getAttribute('data-tr-st') || 'todas';
        _paginaActual = 1;
        _actualizarEstilosBotones();
        renderTablaTransito();
      });
    });
    document.getElementById('tr-sel-creador').addEventListener('change', (e) => {
      _creadorRqSel = e.target.value || '';
      _paginaActual = 1;
      _actualizarEstilosBotones();
      renderTablaTransito();
    });
    document.getElementById('tr-sel-prio').addEventListener('change', (e) => {
      _prioFiltro = e.target.value || '';
      _paginaActual = 1;
      _actualizarEstilosBotones();
      renderTablaTransito();
    });
    document.getElementById('tr-sel-uneg').addEventListener('change', (e) => {
      _unegFiltro = e.target.value || '';
      _paginaActual = 1;
      _actualizarEstilosBotones();
      renderTablaTransito();
    });
    document.getElementById('tr-chk-solo-rep').addEventListener('change', (e) => {
      _soloRepuestos = Boolean(e.target.checked);
      cargarTransitoAlmacenes(true);
    });
    document.getElementById('tr-chk-directas').addEventListener('change', (e) => {
      _incluirDirectas = Boolean(e.target.checked);
      cargarTransitoAlmacenes(true);
    });
    document.getElementById('tr-sel-dias').addEventListener('change', (e) => {
      _diasVentana = Number(e.target.value || 180);
      cargarTransitoAlmacenes(true);
    });
    document.getElementById('tr-sel-origen').addEventListener('change', (e) => {
      _origenSel = e.target.value || '';
      cargarTransitoAlmacenes(true);
    });
    document.getElementById('tr-sel-destino').addEventListener('change', (e) => {
      _destinoSel = e.target.value || '';
      cargarTransitoAlmacenes(true);
    });
    document.getElementById('tr-btn-swap').addEventListener('click', () => {
      const tmp = _origenSel;
      _origenSel = _destinoSel;
      _destinoSel = tmp;
      const sO = document.getElementById('tr-sel-origen');
      const sD = document.getElementById('tr-sel-destino');
      if (sO) sO.value = _origenSel;
      if (sD) sD.value = _destinoSel;
      cargarTransitoAlmacenes(true);
    });
    document.getElementById('tr-btn-limpiar').addEventListener('click', () => {
      _origenSel = '';
      _destinoSel = '';
      _busqueda = '';
      _estadoActivo = 'en_transito';
      _soloRepuestos = true;
      _incluirDirectas = false;
      _creadorRqSel = '';
      _rqEstadoFiltro = 'todas';
      _prioFiltro = '';
      _unegFiltro = '';
      _sortCol = '';
      _paginaActual = 1;
      const inp = document.getElementById('tr-inp-buscar');
      if (inp) inp.value = '';
      ['tr-sel-creador', 'tr-sel-prio', 'tr-sel-uneg'].forEach(id => {
        const el = document.getElementById(id); if (el) el.value = '';
      });
      const chkRep = document.getElementById('tr-chk-solo-rep');
      if (chkRep) chkRep.checked = true;
      const chkDir = document.getElementById('tr-chk-directas');
      if (chkDir) chkDir.checked = false;
      _actualizarEstilosBotones();
      cargarTransitoAlmacenes(true);
    });
    document.getElementById('tr-inp-buscar').addEventListener('input', (e) => {
      clearTimeout(_debounceTimer);
      _busqueda = String(e.target.value || '').trim();
      _debounceTimer = setTimeout(() => cargarTransitoAlmacenes(false), 240);
    });

    panel.querySelectorAll('.tr-est-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        _estadoActivo = btn.getAttribute('data-tr-est') || 'en_transito';
        _actualizarEstilosBotones();
        cargarTransitoAlmacenes(true);
      });
    });

    document.getElementById('tr-modo-items').addEventListener('click', () => {
      _vistaModo = 'items';
      _actualizarEstilosBotones();
      renderTablaTransito();
    });
    document.getElementById('tr-modo-docs').addEventListener('click', () => {
      _vistaModo = 'documentos';
      _actualizarEstilosBotones();
      renderTablaTransito();
    });
    document.getElementById('tr-modo-rutas').addEventListener('click', () => {
      _vistaModo = 'rutas';
      _actualizarEstilosBotones();
      renderTablaTransito();
    });
  }

  function _actualizarEstilosBotones() {
    document.querySelectorAll('#panel-transito-almacenes .tr-est-btn').forEach(btn => {
      const k = btn.getAttribute('data-tr-est');
      btn.className = (k === _estadoActivo)
        ? 'tr-est-btn px-3 py-1.5 text-xs font-bold rounded-lg bg-brand-dark text-white shadow-xs'
        : 'tr-est-btn px-3 py-1.5 text-xs font-semibold rounded-lg text-slate-600 hover:text-slate-900';
    });

    const wrapDir = document.getElementById('tr-wrap-directas');
    if (wrapDir) {
      if (_estadoActivo === 'recibidos' || _estadoActivo === 'todos') {
        wrapDir.classList.remove('hidden');
        wrapDir.classList.add('inline-flex');
      } else {
        wrapDir.classList.add('hidden');
        wrapDir.classList.remove('inline-flex');
      }
    }

    document.querySelectorAll('#panel-transito-almacenes .tr-st-btn').forEach(btn => {
      const k = btn.getAttribute('data-tr-st');
      const base = k === 'demoradas' ? 'bg-rose-50 text-rose-800 border border-rose-200'
        : (k === 'parcial' ? 'bg-amber-50 text-amber-800 border border-amber-200'
        : (k === 'AP' ? 'bg-indigo-50 text-indigo-800 border border-indigo-200'
        : (k === 'CO' || k === 'recibidos' ? 'bg-emerald-50 text-emerald-800 border border-emerald-200'
        : (k === 'en_camino' || k === 'RV' ? 'bg-sky-50 text-sky-800 border border-sky-200' : 'bg-slate-100 text-slate-700 border border-slate-200'))));
      btn.className = k === _rqEstadoFiltro
        ? 'tr-st-btn px-2 py-0.5 rounded-full text-[10.5px] font-bold bg-slate-800 text-white'
        : `tr-st-btn px-2 py-0.5 rounded-full text-[10.5px] font-semibold ${base}`;
    });

    const exLbl = document.getElementById('tr-btn-excel-lbl');
    if (exLbl) {
      const baseLbl = _estadoActivo === 'rq_pendientes' ? 'Excel Requisiciones (.xlsx)' : 'Excel Tránsito (.xlsx)';
      const filtrado = (_rqEstadoFiltro !== 'todas') || Boolean(_creadorRqSel) || Boolean(_prioFiltro) || Boolean(_unegFiltro) || Boolean(_origenSel) || Boolean(_destinoSel) || Boolean(_busqueda);
      exLbl.textContent = filtrado ? `${baseLbl.replace(' (.xlsx)', '')} (filtrado)` : baseLbl;
    }

    const modos = [
      ['tr-modo-items', 'items'],
      ['tr-modo-docs', 'documentos'],
      ['tr-modo-rutas', 'rutas'],
    ];
    modos.forEach(([id, m]) => {
      const el = document.getElementById(id);
      if (el) {
        el.className = (_vistaModo === m)
          ? 'px-3 py-1.5 text-xs font-bold rounded-lg bg-brand-teal text-white shadow-xs'
          : 'px-3 py-1.5 text-xs font-semibold rounded-lg text-slate-600 hover:text-slate-900';
      }
    });
  }

  function _construirQueryParams() {
    return new URLSearchParams({
      estado: _estadoActivo,
      dias_ventana: String(_diasVentana),
      almacen_origen: _origenSel,
      almacen_destino: _destinoSel,
      q: _busqueda,
      solo_repuestos: _soloRepuestos ? '1' : '0',
      incluir_directas: _incluirDirectas ? '1' : '0',
    });
  }

  async function cargarTransitoAlmacenes(mostrarSpinner = true) {
    const tbody = document.getElementById('tr-tbody');
    if (!tbody) return;

    if (_abortCtrl) _abortCtrl.abort();
    _abortCtrl = new AbortController();

    if (mostrarSpinner) {
      tbody.innerHTML = '<tr><td colspan="12" class="px-4 py-10 text-center text-xs text-slate-400">Consultando transferencias entre almacenes en Spring ERP en vivo...</td></tr>';
    }

    try {
      const qs = _construirQueryParams();
      const res = await fetch('/api/transito-almacenes/listado?' + qs.toString(), { signal: _abortCtrl.signal });
      const data = await res.json();
      if (!res.ok || data.detail) {
        throw new Error(data.detail || `HTTP ${res.status}`);
      }
      _lastData = data;
      _paginaActual = 1;
      _poblarSelectoresAlmacenes(data.filtros || {});
      _renderKPIsTransito(data);
      _actualizarEstilosBotones();
      _renderChipsRutas(data.rutas || []);
      renderTablaTransito();
    } catch (err) {
      if (err && err.name === 'AbortError') return;
      tbody.innerHTML = `<tr><td colspan="12" class="px-4 py-10 text-center text-xs font-semibold text-rose-600">Error consultando Spring ERP: ${_esc(err.message || err)}</td></tr>`;
    }
  }

  function _poblarSelectoresAlmacenes(filtros) {
    const sO = document.getElementById('tr-sel-origen');
    const sD = document.getElementById('tr-sel-destino');
    const origs = filtros.origenes || [];
    const dests = filtros.destinos || [];

    if (sO) {
      let htmlO = '<option value="">Desde: Todos los almacenes de salida</option>';
      origs.forEach(o => {
        htmlO += `<option value="${_esc(o.codigo)}">${_esc(o.codigo)} &mdash; ${_esc(o.descripcion)}</option>`;
      });
      if (_origenSel && !origs.some(o => o.codigo === _origenSel)) {
        htmlO += `<option value="${_esc(_origenSel)}">${_esc(_origenSel)}</option>`;
      }
      sO.innerHTML = htmlO;
      sO.value = _origenSel;
    }

    if (sD) {
      let htmlD = '<option value="">Hacia: Todos</option>';
      dests.forEach(d => {
        htmlD += `<option value="${_esc(d.codigo)}">${_esc(d.codigo)} &mdash; ${_esc(d.descripcion)}</option>`;
      });
      if (_destinoSel && !dests.some(d => d.codigo === _destinoSel)) {
        htmlD += `<option value="${_esc(_destinoSel)}">${_esc(_destinoSel)}</option>`;
      }
      sD.innerHTML = htmlD;
      sD.value = _destinoSel;
    }

    const sC = document.getElementById('tr-sel-creador');
    if (sC) {
      const creads = filtros.creadores || [];
      let htmlC = `<option value="">Asesor / Creador RQ: Todos (${creads.length})</option>`;
      creads.forEach(c => {
        htmlC += `<option value="${_esc(c.nombre)}">${_esc(c.nombre)} (${c.docs})</option>`;
      });
      if (_creadorRqSel && !creads.some(c => c.nombre === _creadorRqSel)) {
        htmlC += `<option value="${_esc(_creadorRqSel)}">${_esc(_creadorRqSel)} (0)</option>`;
      }
      sC.innerHTML = htmlC;
      sC.value = _creadorRqSel;
    }

    const sU = document.getElementById('tr-sel-uneg');
    if (sU) {
      const unis = filtros.unidades || [];
      let htmlU = '<option value="">Sede: Todas</option>';
      unis.forEach(u => {
        htmlU += `<option value="${_esc(u.codigo)}">${_esc(u.codigo)} (${u.docs})</option>`;
      });
      if (_unegFiltro && !unis.some(u => u.codigo === _unegFiltro)) {
        htmlU += `<option value="${_esc(_unegFiltro)}">${_esc(_unegFiltro)}</option>`;
      }
      sU.innerHTML = htmlU;
      sU.value = _unegFiltro;
    }
  }

  function _renderKPIsTransito(data) {
    const k = data.kpis || {};
    const lat = document.getElementById('tr-badge-latencia');
    if (lat) lat.textContent = `Spring ERP en vivo (${data.latency_ms || 0} ms)`;

    const lblDocs = document.getElementById('tr-lbl-kpi-docs');
    const lblUnd = document.getElementById('tr-lbl-kpi-und');
    if (lblDocs) lblDocs.textContent = _estadoActivo === 'rq_pendientes' ? 'Requisiciones (RQ)' : 'Transferencias (NT)';
    if (lblUnd) {
      lblUnd.textContent = _estadoActivo === 'rq_pendientes'
        ? 'Unidades por Despachar'
        : (_estadoActivo === 'recibidos' ? 'Unidades Recibidas' : 'Unidades en Camino');
    }

    document.getElementById('tr-kpi-docs').textContent = _fmtCant(k.total_transferencias || 0);
    document.getElementById('tr-kpi-und').textContent = _fmtCant(
      _estadoActivo === 'recibidos' ? (k.unidades_enviadas || 0) : (k.unidades_en_transito || 0)
    );
    document.getElementById('tr-kpi-env').textContent = _estadoActivo === 'rq_pendientes'
      ? `Solicitadas: ${_fmtCant(k.unidades_enviadas || 0)} und.`
      : `Enviadas: ${_fmtCant(k.unidades_enviadas || 0)} und.`;
    document.getElementById('tr-kpi-skus').textContent = _fmtCant(k.skus_unicos || 0);
    document.getElementById('tr-kpi-lineas').textContent = `${_fmtCant(k.total_lineas || 0)} lineas de repuesto`;
    document.getElementById('tr-kpi-rutas').textContent = _fmtCant(k.rutas_activas || 0);
    document.getElementById('tr-kpi-dem').textContent = _fmtCant(k.transferencias_demoradas_7d || 0);

    const elRq = document.getElementById('tr-kpi-rq');
    const elRqUnd = document.getElementById('tr-kpi-rq-und');
    if (elRq) elRq.textContent = `${_fmtCant(k.rq_pendientes_docs || 0)} RQ`;
    if (elRqUnd) elRqUnd.textContent = `${_fmtCant(k.rq_pendientes_und || 0)} und. por despachar`;

    const cardVal = document.getElementById('tr-card-valor');
    if (cardVal) {
      if (data.ver_costos) {
        cardVal.classList.remove('hidden');
        document.getElementById('tr-kpi-usd').textContent = _fmtUsd(k.valor_transito_usd || 0);
      } else {
        cardVal.classList.add('hidden');
      }
    }
  }

  function _renderChipsRutas(rutas) {
    const box = document.getElementById('tr-rutas-chips');
    if (!box) return;
    if (!rutas.length) {
      box.innerHTML = '';
      return;
    }
    const topRutas = rutas.slice(0, 8);
    let html = '<span class="text-[10.5px] font-bold uppercase tracking-wider text-slate-400 mr-1">Rutas principales:</span>';
    if (_origenSel || _destinoSel) {
      html += `<button type="button" data-rt-clear="1" class="px-2 py-0.5 rounded-md border border-slate-300 bg-slate-900 text-white text-[10.5px] font-bold">Todas las rutas &times;</button>`;
    }
    const docTag = _estadoActivo === 'rq_pendientes' ? 'RQ' : 'NT';
    topRutas.forEach(rt => {
      const act = (_origenSel === rt.origen_cod && _destinoSel === rt.destino_cod);
      const cls = act
        ? 'bg-brand-teal text-white border-brand-teal font-bold'
        : 'bg-slate-50 hover:bg-sky-50 text-slate-700 border-slate-200 font-semibold';
      const undShow = _estadoActivo === 'recibidos' ? rt.unidades_enviadas : rt.unidades_en_transito;
      html += `
        <button type="button" data-rt-orig="${_esc(rt.origen_cod)}" data-rt-dest="${_esc(rt.destino_cod)}"
          title="Filtrar ruta ${_esc(rt.origen_desc)} -> ${_esc(rt.destino_desc)}"
          class="tr-ruta-chip px-2 py-0.5 rounded-md border text-[10.5px] transition ${cls}">
          <span class="font-mono">${_esc(rt.origen_cod)}</span> &rarr; <span class="font-mono">${_esc(rt.destino_cod)}</span>
          <span class="opacity-80 ml-0.5">(${_fmtCant(rt.guias_docs)} ${docTag} &middot; ${_fmtCant(undShow)} und)</span>
        </button>`;
    });
    box.innerHTML = html;

    const btnClr = box.querySelector('[data-rt-clear]');
    if (btnClr) {
      btnClr.addEventListener('click', () => {
        _origenSel = '';
        _destinoSel = '';
        cargarTransitoAlmacenes(true);
      });
    }
    box.querySelectorAll('.tr-ruta-chip').forEach(b => {
      b.addEventListener('click', () => {
        const o = b.getAttribute('data-rt-orig') || '';
        const d = b.getAttribute('data-rt-dest') || '';
        if (_origenSel === o && _destinoSel === d) {
          _origenSel = '';
          _destinoSel = '';
        } else {
          _origenSel = o;
          _destinoSel = d;
        }
        cargarTransitoAlmacenes(true);
      });
    });
  }

  function renderTablaTransito() {
    const thead = document.getElementById('tr-thead');
    const tbody = document.getElementById('tr-tbody');
    const foot = document.getElementById('tr-footer-info');
    if (!thead || !tbody || !_lastData) return;

    const verCostos = Boolean(_lastData.ver_costos);
    const esRQ = _estadoActivo === 'rq_pendientes';

    // 1. VISTA RESUMEN POR RUTA (ORIGEN -> DESTINO)
    if (_vistaModo === 'rutas') {
      const rutasAll = _lastData.rutas || [];
      const pgR = _paginarLista(rutasAll);
      const rutas = pgR.slice;
      thead.innerHTML = `
        <tr>
          <th class="px-3">Almacen de Salida (Origen)</th>
          <th class="px-3">Hacia Almacen (Destino)</th>
          <th class="px-2.5 text-right">${esRQ ? 'Requisiciones' : 'Guias / NT'}</th>
          <th class="px-2.5 text-right">Demorados</th>
          <th class="px-2.5 text-right">SKUs Unicos</th>
          <th class="px-2.5 text-right">Und. ${esRQ ? 'Solicitadas' : 'Enviadas'}</th>
          <th class="px-2.5 text-right">Und. ${esRQ ? 'Por Despachar' : 'en Camino'}</th>
          <th class="px-2.5 text-center">Prom / Max Dias</th>
          ${verCostos ? '<th class="px-3 text-right">Valorizado USD</th>' : ''}
          <th class="px-3 text-center">Accion</th>
        </tr>
      `;
      if (!rutas.length) {
        tbody.innerHTML = `<tr><td colspan="${verCostos ? 10 : 9}" class="px-4 py-10 text-center text-slate-400">Sin rutas para los filtros seleccionados.</td></tr>`;
        _renderPaginacion(0, 1, 0, 0, 'rutas');
        return;
      }
      tbody.innerHTML = rutas.map(rt => `
        <tr class="hover:bg-sky-50/70 transition">
          <td class="px-3 whitespace-nowrap">
            <span class="font-mono font-bold text-slate-900">${_esc(rt.origen_cod)}</span>
            <span class="block text-[11px] text-slate-500">${_esc(rt.origen_desc)}</span>
          </td>
          <td class="px-3 whitespace-nowrap">
            <span class="font-mono font-bold text-brand-dark">${_esc(rt.destino_cod)}</span>
            <span class="block text-[11px] text-slate-500">${_esc(rt.destino_desc)}</span>
          </td>
          <td class="px-2.5 text-right font-bold tabular-nums text-slate-900">${_fmtCant(rt.guias_docs)}</td>
          <td class="px-2.5 text-right tabular-nums ${rt.docs_demorados > 0 ? 'text-rose-700 font-bold' : 'text-slate-400'}">${_fmtCant(rt.docs_demorados || 0)}</td>
          <td class="px-2.5 text-right tabular-nums text-slate-700">${_fmtCant(rt.skus_unicos)}</td>
          <td class="px-2.5 text-right tabular-nums text-slate-700">${_fmtCant(rt.unidades_enviadas)}</td>
          <td class="px-2.5 text-right font-extrabold tabular-nums text-brand-teal">${_fmtCant(rt.unidades_en_transito)}</td>
          <td class="px-2.5 text-center tabular-nums">
            <span class="px-2 py-0.5 rounded-full text-[10.5px] font-bold ${rt.max_dias_transito > 7 ? 'bg-rose-50 text-rose-700 border border-rose-200' : 'bg-slate-100 text-slate-700'}">${rt.prom_dias_transito || 0}d / max ${rt.max_dias_transito}d</span>
          </td>
          ${verCostos ? `<td class="px-3 text-right font-bold tabular-nums text-emerald-700 whitespace-nowrap">${_fmtUsd(rt.valor_usd || 0)}</td>` : ''}
          <td class="px-3 text-center whitespace-nowrap">
            <button type="button" data-ver-orig="${_esc(rt.origen_cod)}" data-ver-dest="${_esc(rt.destino_cod)}" class="tr-btn-ver-ruta px-2.5 py-1 rounded-lg border border-sky-200 bg-sky-50 hover:bg-brand-teal hover:text-white text-brand-dark text-[11px] font-bold transition">Ver repuestos</button>
          </td>
        </tr>
      `).join('');

      tbody.querySelectorAll('.tr-btn-ver-ruta').forEach(b => {
        b.addEventListener('click', () => {
          _origenSel = b.getAttribute('data-ver-orig') || '';
          _destinoSel = b.getAttribute('data-ver-dest') || '';
          _vistaModo = 'items';
          _paginaActual = 1;
          _actualizarEstilosBotones();
          cargarTransitoAlmacenes(true);
        });
      });

      _renderPaginacion(pgR.total, pgR.totalPags, pgR.ini, pgR.fin, 'rutas');
      return;
    }

    // 2. VISTA AGRUPADA POR GUIA / DOCUMENTO (NT / RQ)
    if (_vistaModo === 'documentos') {
      let docsAll = _filtrarListaTrClient(_lastData.documentos || []);
      docsAll = _aplicarSortLista(docsAll, {
        doc: d => d.doc_label || '',
        fecha: d => d.fecha_salida || '',
        dias: d => Number(d.dias_transito || 0),
        skus: d => Number(d.skus_unicos || 0),
        env: d => Number(d.unidades_enviadas || 0),
        rec: d => Number(d.unidades_recibidas || 0),
        pend: d => Number(d.unidades_en_transito || 0),
        val: d => Number(d.valor_usd || 0),
        est: d => d.estado_transito || '',
      });
      const resEl = document.getElementById('tr-filtro-resumen');
      if (resEl) resEl.textContent = `${docsAll.length.toLocaleString('en-US')} docs filtrados`;
      const pg = _paginarLista(docsAll);
      const docs = pg.slice;
      thead.innerHTML = `
        <tr>
          <th data-tr-sort="doc" class="oc-th-sort px-3 whitespace-nowrap">${esRQ ? 'Requisición (RQ)' : 'Transferencia / Guía'}${_sortIcon('doc')}</th>
          <th data-tr-sort="fecha" class="oc-th-sort px-2.5 whitespace-nowrap">Fecha / Días${_sortIcon('fecha')}</th>
          <th class="px-3">Origen &rarr; Destino</th>
          <th class="px-2.5">Asesor / Trazabilidad RQ</th>
          <th data-tr-sort="skus" class="oc-th-sort px-2 text-right whitespace-nowrap">SKUs${_sortIcon('skus')}</th>
          <th data-tr-sort="env" class="oc-th-sort px-2 text-right whitespace-nowrap">${esRQ ? 'Solic.' : 'Env.'}${_sortIcon('env')}</th>
          <th data-tr-sort="rec" class="oc-th-sort px-2 text-right whitespace-nowrap">${esRQ ? 'Atend.' : 'Rec.'}${_sortIcon('rec')}</th>
          <th data-tr-sort="pend" class="oc-th-sort px-2.5 text-right whitespace-nowrap">${esRQ ? 'Pend.' : 'Camino'}${_sortIcon('pend')}</th>
          ${verCostos ? `<th data-tr-sort="val" class="oc-th-sort px-2.5 text-right whitespace-nowrap">Valor USD${_sortIcon('val')}</th>` : ''}
          <th data-tr-sort="est" class="oc-th-sort px-2.5 text-center whitespace-nowrap">Estado${_sortIcon('est')}</th>
          <th class="px-2.5">RQ PDF / Obs.</th>
        </tr>
      `;
      _bindSortHeaders(thead);
      if (!docs.length) {
        tbody.innerHTML = `<tr><td colspan="${verCostos ? 11 : 10}" class="px-4 py-12 text-center text-slate-400">Sin documentos para los filtros seleccionados.</td></tr>`;
        _renderPaginacion(0, 1, 0, 0, 'documentos');
        return;
      }

      tbody.innerHTML = docs.map(dc => {
        const diasCls = (!dc.es_recibido && dc.dias_transito > 7)
          ? 'text-rose-700 font-bold'
          : ((!dc.es_recibido && dc.dias_transito >= 3) ? 'text-amber-700 font-bold' : 'text-slate-500');
        const rqClean = String(dc.nro_rq_raw || dc.requisicion_ref || '').replace(/^RQ-/i, '').trim();
        const prioBadge = dc.prioridad_cod === '3'
          ? '<span class="px-1.5 py-0.2 rounded bg-rose-50 text-rose-700 border border-rose-200 text-[9px] font-bold">Muy Urgente</span>'
          : (dc.prioridad_cod === '2' ? '<span class="px-1.5 py-0.2 rounded bg-amber-50 text-amber-800 border border-amber-200 text-[9px] font-bold">Urgente</span>' : '');
        return `
          <tr class="hover:bg-sky-50/60 transition">
            <td class="px-3 whitespace-nowrap">
              <div class="flex items-center gap-1.5">
                <button type="button" data-doc-open="${_esc(dc.tipo_doc)}|${_esc(dc.nro_transferencia)}" class="tr-doc-link font-mono font-bold text-brand-dark hover:text-brand-teal hover:underline">${_esc(dc.doc_label)}</button>
                ${esRQ && rqClean ? `<button type="button" data-tr-rq-pdf="${_esc(rqClean)}" class="tr-rq-pdf-btn px-1.5 py-0.5 rounded border border-rose-200 bg-rose-50 hover:bg-rose-600 hover:text-white text-rose-700 text-[9px] font-extrabold transition" title="Ver PDF de RQ">PDF</button>` : ''}
              </div>
              ${dc.guia_remision ? `<div class="font-mono text-[10px] font-semibold text-sky-800">Guía: ${_esc(dc.guia_remision)}</div>` : ''}
              ${dc.nro_ingreso_destino ? `<div class="font-mono text-[10px] text-emerald-700">TII: NT-${_esc(dc.nro_ingreso_destino)}</div>` : ''}
              <div class="flex items-center gap-1 mt-0.5">${prioBadge}${dc.unidad_negocio ? `<span class="text-[9px] text-slate-500 font-semibold">${_esc(dc.unidad_negocio)}</span>` : ''}</div>
            </td>
            <td class="px-2.5 whitespace-nowrap tabular-nums">
              <div class="text-slate-700 font-medium">${_esc(dc.fecha_salida)}</div>
              <div class="text-[10.5px] ${diasCls}">${dc.es_recibido ? (dc.fecha_recepcion ? `Recib.: ${_esc(dc.fecha_recepcion)}` : `Completado (${dc.dias_transito}d)`) : `${dc.dias_transito} día(s)`}</div>
            </td>
            <td class="px-3 whitespace-nowrap">
              <div class="flex items-center gap-1">
                <span class="px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 font-mono font-bold text-slate-800 text-[10.5px]">${_esc(dc.almacen_origen_cod)}</span>
                <span class="text-sky-600 font-bold">&rarr;</span>
                <span class="px-1.5 py-0.5 rounded bg-sky-50 border border-sky-200 font-mono font-bold text-brand-dark text-[10.5px]">${_esc(dc.almacen_destino_cod)}</span>
              </div>
              <div class="text-[10px] text-slate-500 truncate max-w-[200px]" title="${_esc(dc.almacen_origen)} → ${_esc(dc.almacen_destino)}">${_esc(dc.almacen_destino)}</div>
            </td>
            <td class="px-2.5 max-w-[225px] text-[10px] leading-tight">
              ${dc.creador_rq ? `<div class="truncate text-slate-800 font-semibold" title="Asesor / Creador RQ: ${_esc(dc.creador_rq)}"><strong>RQ:</strong> ${_esc(dc.creador_rq)}</div>` : (dc.usuario_despacho ? `<div class="truncate text-slate-600"><strong>Desp:</strong> ${_esc(dc.usuario_despacho)}</div>` : '')}
              ${dc.aprobador_rq ? `<div class="truncate text-emerald-700 font-semibold" title="Aprobador RQ: ${_esc(dc.aprobador_rq)}"><strong>Apr:</strong> ${_esc(dc.aprobador_rq)}</div>` : ''}
              ${dc.clasificacion_desc ? `<div class="truncate text-sky-800">${_esc(dc.clasificacion_desc)}</div>` : ''}
            </td>
            <td class="px-2 text-right tabular-nums font-bold text-slate-800">${_fmtCant(dc.skus_unicos)}</td>
            <td class="px-2 text-right tabular-nums text-slate-700">${_fmtCant(dc.unidades_enviadas)}</td>
            <td class="px-2 text-right tabular-nums ${dc.unidades_recibidas > 0 ? 'text-emerald-700 font-semibold' : 'text-slate-400'}">${_fmtCant(dc.unidades_recibidas)}</td>
            <td class="px-2.5 text-right tabular-nums font-extrabold ${dc.unidades_en_transito > 0 ? 'text-brand-teal' : 'text-slate-400'}">${_fmtCant(dc.unidades_en_transito)}</td>
            ${verCostos ? `<td class="px-2.5 text-right tabular-nums font-semibold text-emerald-700 whitespace-nowrap">${_fmtUsd(dc.valor_usd || 0)}</td>` : ''}
            <td class="px-2.5 text-center whitespace-nowrap">${_badgeEstadoTransito(dc)}</td>
            <td class="px-2.5 max-w-[205px]">
              ${!esRQ && rqClean ? `<div class="mb-0.5">${_renderRqBadgePdf(rqClean)}</div>` : ''}
              <div class="text-[10px] text-slate-500 truncate" title="${_esc(dc.comentario)}">${_esc(dc.comentario || '-')}</div>
            </td>
          </tr>
        `;
      }).join('');

      tbody.querySelectorAll('.tr-doc-link').forEach(b => {
        b.addEventListener('click', () => {
          const [td, nr] = (b.getAttribute('data-doc-open') || '').split('|');
          abrirModalDocumentoTransferencia(td, nr);
        });
      });
      tbody.querySelectorAll('.tr-rq-pdf-btn').forEach(b => {
        b.addEventListener('click', () => abrirVisorPdfRqTransito(b.getAttribute('data-tr-rq-pdf'), false));
      });
      _renderPaginacion(pg.total, pg.totalPags, pg.ini, pg.fin, 'documentos');
      return;
    }

    // 3. VISTA DETALLE POR REPUESTO
    let itemsAll = _filtrarListaTrClient(_lastData.items || []);
    itemsAll = _aplicarSortLista(itemsAll, {
      doc: it => it.doc_label || '',
      fecha: it => it.fecha_salida || '',
      sku: it => it.codigo_repuesto || '',
      env: it => Number(it.cantidad_enviada || 0),
      rec: it => Number(it.cantidad_recibida || 0),
      pend: it => Number(it.cantidad_en_transito || 0),
      val: it => Number(it.valor_transito_usd || 0),
      est: it => it.estado_transito || '',
    });
    const resEl = document.getElementById('tr-filtro-resumen');
    if (resEl) resEl.textContent = `${itemsAll.length.toLocaleString('en-US')} líneas filtradas`;
    const pg = _paginarLista(itemsAll);
    const items = pg.slice;
    thead.innerHTML = `
      <tr>
        <th data-tr-sort="doc" class="oc-th-sort px-2.5 whitespace-nowrap">${esRQ ? 'Requisición (RQ)' : 'Transferencia / Guía'}${_sortIcon('doc')}</th>
        <th data-tr-sort="fecha" class="oc-th-sort px-2.5 whitespace-nowrap">${esRQ ? 'Fecha RQ / Espera' : 'Salida / Días'}${_sortIcon('fecha')}</th>
        <th class="px-3">Origen &rarr; Destino</th>
        <th class="px-2.5">Asesor / Aprobador RQ</th>
        <th data-tr-sort="sku" class="oc-th-sort px-3 min-w-[215px]">Código / Descripción Repuesto${_sortIcon('sku')}</th>
        <th data-tr-sort="env" class="oc-th-sort px-2 text-right whitespace-nowrap">${esRQ ? 'Solic.' : 'Env.'}${_sortIcon('env')}</th>
        <th data-tr-sort="rec" class="oc-th-sort px-2 text-right whitespace-nowrap">${esRQ ? 'Atend.' : 'Rec.'}${_sortIcon('rec')}</th>
        <th data-tr-sort="pend" class="oc-th-sort px-2.5 text-right whitespace-nowrap">${esRQ ? 'Por Desp.' : 'Camino'}${_sortIcon('pend')}</th>
        ${esRQ ? '<th class="px-2 text-right" title="Stock disponible actual en el almacen de salida">Disp. Orig.</th>' : ''}
        ${verCostos ? `<th data-tr-sort="val" class="oc-th-sort px-2.5 text-right whitespace-nowrap">Costo USD${_sortIcon('val')}</th>` : ''}
        <th data-tr-sort="est" class="oc-th-sort px-2.5 text-center whitespace-nowrap">Estado${_sortIcon('est')}</th>
        <th class="px-2.5">RQ PDF / Motivo</th>
      </tr>
    `;
    _bindSortHeaders(thead);

    const totalCols = (verCostos ? 11 : 10) + (esRQ ? 1 : 0);
    if (!items.length) {
      tbody.innerHTML = `<tr><td colspan="${totalCols}" class="px-4 py-12 text-center text-slate-400">No hay registros de transferencia para los filtros seleccionados.</td></tr>`;
      _renderPaginacion(0, 1, 0, 0, 'líneas de repuestos');
      return;
    }

    tbody.innerHTML = items.map(it => {
      const diasCls = (!it.es_recibido && it.dias_transito > 7)
        ? 'text-rose-700 font-bold'
        : ((!it.es_recibido && it.dias_transito >= 3) ? 'text-amber-700 font-bold' : 'text-slate-500');
      const rqClean = String(it.nro_rq_raw || it.requisicion_ref || '').replace(/^RQ-/i, '').trim();
      const prioBadge = it.prioridad_cod === '3'
        ? '<span class="px-1 py-0.2 rounded bg-rose-50 text-rose-700 border border-rose-200 text-[9px] font-bold">Muy Urg.</span>'
        : (it.prioridad_cod === '2' ? '<span class="px-1 py-0.2 rounded bg-amber-50 text-amber-800 border border-amber-200 text-[9px] font-bold">Urgente</span>' : '');
      return `
        <tr class="hover:bg-sky-50/60 transition">
          <td class="px-2.5 whitespace-nowrap">
            <div class="flex items-center gap-1.5">
              <button type="button" data-doc-open="${_esc(it.tipo_doc)}|${_esc(it.nro_transferencia)}" class="tr-doc-link font-mono font-bold text-slate-900 hover:text-brand-teal hover:underline text-left">${_esc(it.doc_label || (it.tipo_doc + '-' + it.nro_transferencia))}</button>
              ${esRQ && rqClean ? `<button type="button" data-tr-rq-pdf="${_esc(rqClean)}" class="tr-rq-pdf-btn px-1.5 py-0.5 rounded border border-rose-200 bg-rose-50 hover:bg-rose-600 hover:text-white text-rose-700 text-[9px] font-extrabold transition" title="Ver PDF de RQ">PDF</button>` : ''}
            </div>
            ${!esRQ ? (it.guia_remision ? `<div class="font-mono text-[10px] font-semibold text-sky-800">Guía: ${_esc(it.guia_remision)}</div>` : '<div class="text-[10px] text-slate-400">Sin guía</div>') : ''}
            ${it.nro_ingreso_destino ? `<div class="font-mono text-[10px] text-emerald-700">TII: NT-${_esc(it.nro_ingreso_destino)}</div>` : ''}
            <div class="flex items-center gap-1 mt-0.5">${prioBadge}${it.unidad_negocio ? `<span class="text-[9px] text-slate-500 font-semibold">${_esc(it.unidad_negocio)}</span>` : ''}</div>
          </td>
          <td class="px-2.5 whitespace-nowrap tabular-nums">
            <div class="text-slate-700 font-medium">${_esc(it.fecha_salida)}</div>
            <div class="text-[10px] ${diasCls}">${it.es_recibido ? (it.fecha_recepcion ? `Recib.: ${_esc(it.fecha_recepcion)} (${it.dias_transito}d)` : 'Completado') : `${it.dias_transito}d ${esRQ ? 'espera' : 'camino'}`}</div>
          </td>
          <td class="px-3 whitespace-nowrap">
            <div class="flex items-center gap-1">
              <span class="px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 font-mono font-bold text-slate-800 text-[10.5px]">${_esc(it.almacen_origen_cod)}</span>
              <span class="text-sky-600 font-bold">&rarr;</span>
              <span class="px-1.5 py-0.5 rounded bg-sky-50 border border-sky-200 font-mono font-bold text-brand-dark text-[10.5px]">${_esc(it.almacen_destino_cod)}</span>
            </div>
            <div class="text-[10px] text-slate-500 truncate max-w-[185px]" title="${_esc(it.almacen_origen)} → ${_esc(it.almacen_destino)}">${_esc(it.almacen_destino)}</div>
          </td>
          <td class="px-2.5 max-w-[205px] text-[10px] leading-tight">
            ${it.creador_rq ? `<div class="truncate text-slate-800 font-semibold" title="Asesor / Creador RQ: ${_esc(it.creador_rq)}"><strong>RQ:</strong> ${_esc(it.creador_rq)}</div>` : (it.usuario_despacho ? `<div class="truncate text-slate-600"><strong>Desp:</strong> ${_esc(it.usuario_despacho)}</div>` : '')}
            ${it.aprobador_rq ? `<div class="truncate text-emerald-700 font-semibold" title="Aprobador RQ: ${_esc(it.aprobador_rq)}"><strong>Apr:</strong> ${_esc(it.aprobador_rq)}</div>` : ''}
          </td>
          <td class="px-3 max-w-[260px]">
            <div class="flex items-center gap-1.5 flex-wrap">
              <button type="button" data-sku-live="${_esc(it.codigo_repuesto)}" class="tr-sku-link font-mono font-bold text-brand-dark hover:text-brand-teal hover:underline text-left">${_esc(it.codigo_repuesto)}</button>
              <span class="text-[10px] px-1 rounded bg-slate-100 text-slate-500 font-semibold">${_esc(it.unidad)}</span>
            </div>
            <div class="text-[10.5px] text-slate-600 truncate" title="${_esc(it.descripcion_repuesto)}">${_esc(it.descripcion_repuesto)}</div>
          </td>
          <td class="px-2 text-right tabular-nums text-slate-700 font-medium">${_fmtCant(it.cantidad_enviada)}</td>
          <td class="px-2 text-right tabular-nums ${it.cantidad_recibida > 0 ? 'text-emerald-700 font-semibold' : 'text-slate-400'}">${_fmtCant(it.cantidad_recibida)}</td>
          <td class="px-2.5 text-right tabular-nums">
            <span class="inline-block min-w-[40px] px-1.5 py-0.5 rounded ${it.cantidad_en_transito > 0 ? 'bg-sky-50 text-brand-dark border border-sky-200 font-extrabold' : 'text-slate-400'}">${_fmtCant(it.cantidad_en_transito)}</span>
          </td>
          ${esRQ ? `<td class="px-2 text-right tabular-nums font-semibold ${(it.stock_origen_disp || 0) >= it.cantidad_en_transito ? 'text-emerald-700' : 'text-rose-600'}">${_fmtCant(it.stock_origen_disp || 0)}</td>` : ''}
          ${verCostos ? `<td class="px-2.5 text-right tabular-nums font-semibold text-slate-800 whitespace-nowrap">${_fmtUsd(it.valor_transito_usd || 0)}</td>` : ''}
          <td class="px-2.5 text-center whitespace-nowrap">${_badgeEstadoTransito(it)}</td>
          <td class="px-2.5 max-w-[205px]">
            ${!esRQ && rqClean ? `<div class="mb-0.5">${_renderRqBadgePdf(rqClean)}</div>` : ''}
            <div class="text-[10px] text-slate-500 truncate" title="${_esc(it.comentario)}">${_esc(it.comentario || '-')}</div>
          </td>
        </tr>
      `;
    }).join('');

    tbody.querySelectorAll('.tr-sku-link').forEach(b => {
      b.addEventListener('click', () => {
        const sku = b.getAttribute('data-sku-live');
        if (sku && typeof window.abrirConsultaItem === 'function') window.abrirConsultaItem(sku);
      });
    });
    tbody.querySelectorAll('.tr-doc-link').forEach(b => {
      b.addEventListener('click', () => {
        const [td, nr] = (b.getAttribute('data-doc-open') || '').split('|');
        abrirModalDocumentoTransferencia(td, nr);
      });
    });
    tbody.querySelectorAll('.tr-rq-pdf-btn').forEach(b => {
      b.addEventListener('click', () => abrirVisorPdfRqTransito(b.getAttribute('data-tr-rq-pdf'), false));
    });

    _renderPaginacion(pg.total, pg.totalPags, pg.ini, pg.fin, 'líneas de repuestos');
  }

  async function exportarTransitoAlmacenesExcel() {
    const qs = _construirQueryParams();
    if (_creadorRqSel) qs.set('creador_rq', _creadorRqSel);
    if (_rqEstadoFiltro && _rqEstadoFiltro !== 'todas') qs.set('rq_estado', _rqEstadoFiltro);
    if (_prioFiltro) qs.set('prioridad', _prioFiltro);
    if (_unegFiltro) qs.set('unidad_negocio', _unegFiltro);

    const esRQ = _estadoActivo === 'rq_pendientes';
    const filtrosAct = [];
    if (_rqEstadoFiltro !== 'todas') filtrosAct.push(`Status: ${_rqEstadoFiltro}`);
    if (_creadorRqSel) filtrosAct.push(`Asesor: ${_creadorRqSel.split(',')[0]}`);
    if (_prioFiltro) filtrosAct.push(_prioFiltro === '3' ? 'Muy Urg.' : (_prioFiltro === '2' ? 'Urgente' : 'Normal'));
    if (_unegFiltro) filtrosAct.push(_unegFiltro);
    const tagTxt = filtrosAct.length ? ` (${filtrosAct.join(' · ')})` : '';

    if (typeof window.mostrarToast === 'function') {
      window.mostrarToast(`Generando Excel de ${esRQ ? 'Requisiciones de Traslado' : 'Tránsito de Almacenes'}${tagTxt}...`, 'info');
    }
    try {
      const token = localStorage.getItem('tc_auth_token') || '';
      const headers = {};
      if (token) headers['Authorization'] = `Bearer ${token}`;
      const res = await fetch('/api/transito-almacenes/exportar-xlsx?' + qs.toString(), {
        method: 'GET',
        headers,
        credentials: 'same-origin',
      });
      if (!res.ok) {
        const errTxt = await res.text();
        throw new Error(errTxt || `HTTP ${res.status}`);
      }
      const disp = res.headers.get('Content-Disposition') || '';
      const mFn = disp.match(/filename\*?=(?:UTF-8''|"?)([^";]+)/i);
      const fileName = (mFn && mFn[1]) ? decodeURIComponent(mFn[1].replace(/"/g, '').trim()) : (esRQ ? 'Requisiciones_Traslado.xlsx' : 'Transito_Almacenes.xlsx');

      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = fileName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      if (typeof window.mostrarToast === 'function') {
        window.mostrarToast(`Excel descargado: ${fileName}`, 'ok');
      }
    } catch (err) {
      if (typeof window.mostrarToast === 'function') window.mostrarToast('Error exportando Excel: ' + (err.message || err), 'err');
      else alert('Error exportando Excel: ' + (err.message || err));
    }
  }

  function toggleTransitoAlmacenes(mostrar, filtroInicial) {
    if (mostrar && !_usuarioPuedeVerTransito()) {
      if (typeof window.mostrarToast === 'function') {
        window.mostrarToast('Modulo disponible para Administracion, Gerencia y Abastecimiento.', 'err');
      }
      return;
    }
    _crearPanelTransito();
    const panel = document.getElementById('panel-transito-almacenes');
    const navBtn = document.getElementById('nav-transito-almacenes');
    const clsAct = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition bg-brand-teal text-white shadow-sm';
    const clsInact = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800/70 hover:text-white';

    document.querySelectorAll('main > div, main > section, #main-content > div, .app-view').forEach(el => {
      if (el !== panel && el.id !== 'alert-box') el.classList.add('hidden');
    });

    if (mostrar) {
      if (typeof vistaActual !== 'undefined') vistaActual = 'transito_almacenes';
      const ttl = document.getElementById('page-title');
      if (ttl) ttl.textContent = 'Transferencias y Transito entre Almacenes (En Vivo)';
      panel.classList.remove('hidden');
      document.querySelectorAll('aside nav .sb-item').forEach(b => {
        if (b !== navBtn && !b.classList.contains('hidden')) {
          b.className = clsInact;
        }
      });
      if (navBtn) navBtn.className = clsAct;

      if (typeof filtroInicial === 'string' && filtroInicial.trim()) {
        _busqueda = filtroInicial.trim();
        _estadoActivo = 'todos';
        const inp = document.getElementById('tr-inp-buscar');
        if (inp) inp.value = _busqueda;
        _actualizarEstilosBotones();
        cargarTransitoAlmacenes(true);
      } else {
        cargarTransitoAlmacenes(!_lastData);
      }
    } else {
      if (panel) panel.classList.add('hidden');
      if (navBtn) navBtn.className = clsInact;
    }
  }

  function inyectarMenuTransitoAlmacenes(userObj) {
    const permitido = _usuarioPuedeVerTransito(userObj);
    const existente = document.getElementById('nav-transito-almacenes');
    if (!permitido) {
      if (existente) existente.style.display = 'none';
      const panel = document.getElementById('panel-transito-almacenes');
      if (panel) panel.classList.add('hidden');
      return;
    }

    if (existente) {
      existente.style.display = '';
      return;
    }

    const refBtn = document.getElementById('nav-consulta-stock')
      || Array.from(document.querySelectorAll('aside button, aside a, nav button, nav a'))
        .find(el => /Stock y Precio|Listado de comprobantes|Cotizaciones \(Doc\)/i.test(el.textContent || ''));
    if (!refBtn || !refBtn.parentElement) return;

    const btn = document.createElement('button');
    btn.id = 'nav-transito-almacenes';
    btn.type = 'button';
    btn.title = 'Transferencias y Transito entre Almacenes (En vivo)';
    btn.className = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800/70 hover:text-white';
    btn.innerHTML = '<svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M8 7h12m0 0l-4-4m4 4l-4 4m0 6H4m0 0l4 4m-4-4l4-4"/></svg><span class="sb-label truncate">Transito Almacenes</span>';

    document.querySelectorAll('aside button, aside a, nav button, nav a').forEach(b => {
      if (b !== btn) {
        b.addEventListener('click', () => {
          const p = document.getElementById('panel-transito-almacenes');
          if (p && !p.classList.contains('hidden')) {
            p.classList.add('hidden');
            btn.className = 'sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800/70 hover:text-white';
          }
        });
      }
    });

    btn.addEventListener('click', () => toggleTransitoAlmacenes(true));
    refBtn.parentElement.insertBefore(btn, refBtn.nextSibling);
  }

  window.__actualizarPermisoTransitoAlmacenes = function (userObj) {
    inyectarMenuTransitoAlmacenes(userObj);
  };
  window.exportarTransitoAlmacenesExcel = exportarTransitoAlmacenesExcel;
  window.abrirModalDocumentoTransferencia = abrirModalDocumentoTransferencia;
  window.abrirModuloTransitoAlmacenes = function (filtroSku) {
    toggleTransitoAlmacenes(true, filtroSku || '');
  };

  document.addEventListener('DOMContentLoaded', () => {
    inyectarMenuTransitoAlmacenes();
    setTimeout(() => inyectarMenuTransitoAlmacenes(), 220);
  });
})();
