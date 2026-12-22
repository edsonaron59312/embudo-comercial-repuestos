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
  let _porPagina = 50;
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
    if (sem === 'recibido') {
      return `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-emerald-50 text-emerald-700 border-emerald-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    }
    if (sem === 'vencida') {
      return `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-rose-50 text-rose-700 border-rose-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    }
    if (sem === 'parcial' || sem === 'alerta') {
      return `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-amber-50 text-amber-800 border-amber-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    }
    return `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-sky-50 text-sky-800 border-sky-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
  }

  function _badgeTipoOC(tipo) {
    return tipo === 'IMPORTACION'
      ? '<span class="px-1.5 py-0.5 rounded bg-indigo-50 border border-indigo-200 text-indigo-800 text-[10px] font-bold">IMP</span>'
      : '<span class="px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 text-slate-700 text-[10px] font-bold">LOC</span>';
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
    modal.className = 'hidden fixed inset-0 z-[135] bg-slate-950/75 backdrop-blur-[2px] flex items-center justify-center p-2 sm:p-4';
    modal.innerHTML = `
      <div class="bg-slate-900 rounded-2xl border border-slate-700 shadow-2xl w-full max-w-6xl h-[92vh] flex flex-col overflow-hidden">
        <div class="px-4 py-2.5 bg-slate-900 border-b border-slate-800 text-white flex flex-wrap items-center justify-between gap-2">
          <div class="flex items-center gap-2">
            <span class="px-2 py-0.5 rounded bg-rose-500/20 border border-rose-400/30 text-rose-200 text-[10px] font-extrabold uppercase tracking-wider">DOCUMENTO PDF &middot; SPRING ERP</span>
            <h3 id="mpdf-titulo" class="text-sm font-extrabold tracking-tight">Orden de Compra</h3>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <button type="button" id="mpdf-btn-tab" class="px-2.5 py-1 rounded-lg border border-slate-600 bg-slate-800 hover:bg-slate-700 text-xs font-semibold text-slate-200 transition">Abrir en pestaña</button>
            <button type="button" id="mpdf-btn-descargar" class="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-extrabold text-white transition shadow">
              <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M7 10l5 5m0 0l5-5m-5 5V3"/></svg>
              <span>Descargar PDF</span>
            </button>
            <button type="button" id="mpdf-cerrar" class="px-2.5 py-1 rounded-lg bg-rose-600/90 hover:bg-rose-600 text-xs font-bold text-white transition">Cerrar &times;</button>
          </div>
        </div>
        <div id="mpdf-contenedor" class="flex-1 bg-slate-800 relative flex items-center justify-center overflow-hidden">
          <div class="text-xs text-slate-300">Generando documento PDF oficial desde Spring ERP...</div>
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
    const cont = document.getElementById('mpdf-contenedor');
    modal.classList.remove('hidden');
    tit.textContent = esRQ ? `Requisición de Compra ${nro}` : `Orden de Compra N° ${nro}`;
    cont.innerHTML = '<div class="text-xs text-slate-300 animate-pulse">Recreando documento PDF desde Spring ERP...</div>';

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
      cont.innerHTML = `<iframe src="${_pdfBlobUrlActual}#toolbar=1&navpanes=0&view=FitH" class="w-full h-full border-0 bg-slate-700" title="Vista previa PDF ${_esc(nro)}"></iframe>`;
    } catch (err) {
      cont.innerHTML = `<div class="p-6 text-center text-rose-400 font-semibold text-xs">No se pudo generar el PDF: ${_esc(err.message || err)}</div>`;
    }
  }

  function _asegurarModalDetalleOC() {
    if (document.getElementById('modal-detalle-oc')) return;
    const modal = document.createElement('div');
    modal.id = 'modal-detalle-oc';
    modal.className = 'hidden fixed inset-0 z-[125] bg-slate-950/60 backdrop-blur-[1px] flex items-center justify-center p-3 sm:p-5';
    modal.innerHTML = `
      <div class="bg-white rounded-2xl border border-slate-200 shadow-2xl w-full max-w-5xl max-h-[90vh] flex flex-col overflow-hidden">
        <div class="px-5 py-3 bg-slate-900 text-white flex flex-wrap items-center justify-between gap-3">
          <div>
            <div class="flex items-center gap-2">
              <span id="moc-badge" class="px-2 py-0.5 rounded bg-indigo-500/25 border border-indigo-400/30 text-indigo-200 text-[10px] font-bold uppercase tracking-wider">ORDEN DE COMPRA</span>
              <h3 id="moc-titulo" class="text-sm sm:text-base font-extrabold tracking-tight">OC</h3>
            </div>
            <p id="moc-subtitulo" class="text-[11px] text-slate-300 mt-0.5">-</p>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <button type="button" id="moc-btn-ver-pdf" class="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-bold text-white transition shadow-xs">
              <span>Ver PDF</span>
            </button>
            <button type="button" id="moc-btn-dl-pdf" class="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-bold text-white transition shadow-xs">
              <span>Descargar PDF</span>
            </button>
            <button type="button" id="moc-cerrar" class="px-2.5 py-1 rounded-lg bg-rose-600/90 hover:bg-rose-600 text-xs font-bold text-white transition">Cerrar &times;</button>
          </div>
        </div>
        <div id="moc-body" class="p-4 sm:p-5 overflow-y-auto space-y-4 text-xs"></div>
      </div>
    `;
    document.body.appendChild(modal);
    document.getElementById('moc-cerrar').addEventListener('click', () => modal.classList.add('hidden'));
    document.getElementById('moc-btn-ver-pdf').addEventListener('click', () => { if (_ocModalActualNro) abrirVisorPdfOC(_ocModalActualNro, false); });
    document.getElementById('moc-btn-dl-pdf').addEventListener('click', () => { if (_ocModalActualNro) abrirVisorPdfOC(_ocModalActualNro, true); });
    modal.addEventListener('click', (e) => { if (e.target === modal) modal.classList.add('hidden'); });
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

      body.innerHTML = `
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
                    <td class="px-2.5 py-2 whitespace-nowrap font-mono text-[11px] font-semibold text-indigo-700">${_esc(l.requisicion_ref || '-')}</td>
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
          <button type="button" id="oc-btn-refrescar" class="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 transition">Actualizar en Vivo</button>
          <button type="button" id="oc-btn-excel" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-emerald-600/30 bg-emerald-50 hover:bg-emerald-600 hover:text-white text-emerald-800 text-xs font-bold transition shadow-xs">
            <svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M7 10l5 5m0 0l5-5m-5 5V3"/></svg>
            <span>Excel OC (.xlsx)</span>
          </button>
        </div>
      </div>

      <!-- KPIs Compactos -->
      <div id="oc-kpis-grid" class="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-7 gap-2.5">
        <div id="oc-card-ocs" class="cursor-pointer bg-white hover:bg-slate-50 rounded-xl border border-slate-200 shadow-xs transition" title="Clic para ver OCs Pendientes">
          <p class="text-[10px] font-bold uppercase text-slate-500">Ordenes (OC)</p>
          <p id="oc-kpi-ocs" class="text-lg font-extrabold text-slate-900 tabular-nums">-</p>
          <p id="oc-kpi-parciales" class="text-[10.5px] text-slate-400">- parciales</p>
        </div>
        <div class="bg-white rounded-xl border border-slate-200 shadow-xs">
          <p class="text-[10px] font-bold uppercase text-slate-500">Und. Pendientes</p>
          <p id="oc-kpi-pend" class="text-lg font-extrabold text-brand-teal tabular-nums">-</p>
          <p id="oc-kpi-ped" class="text-[10.5px] text-slate-500">Pedidas: -</p>
        </div>
        <div class="bg-white rounded-xl border border-slate-200 shadow-xs">
          <p class="text-[10px] font-bold uppercase text-slate-500">SKUs / Lineas</p>
          <p id="oc-kpi-skus" class="text-lg font-extrabold text-slate-900 tabular-nums">-</p>
          <p id="oc-kpi-lineas" class="text-[10.5px] text-slate-500">- lineas</p>
        </div>
        <div id="oc-card-venc" class="cursor-pointer bg-rose-50/40 hover:bg-rose-50 rounded-xl border border-rose-200/80 shadow-xs transition" title="Clic para filtrar OCs Vencidas">
          <p class="text-[10px] font-bold uppercase text-rose-700">OCs Vencidas</p>
          <p id="oc-kpi-venc" class="text-lg font-extrabold text-rose-700 tabular-nums">-</p>
          <p class="text-[10.5px] text-rose-600/80">Clic para filtrar</p>
        </div>
        <div id="oc-card-cli" class="cursor-pointer bg-amber-50/70 hover:bg-amber-50 rounded-xl border border-amber-200 shadow-xs transition" title="Clic para filtrar solo SKUs con clientes esperando">
          <p class="text-[10px] font-bold uppercase text-amber-800">Esperando Clientes</p>
          <p id="oc-kpi-cli-skus" class="text-lg font-extrabold text-amber-800 tabular-nums">-</p>
          <p id="oc-kpi-cli-und" class="text-[10.5px] text-amber-700">- und. en pedidos</p>
        </div>
        <div id="oc-card-aduana" class="cursor-pointer bg-indigo-50/70 hover:bg-indigo-50 rounded-xl border border-indigo-200 shadow-xs transition" title="Clic para ver stock fisico en TRANSITO / ADUANERO / ALMTEMIMPO">
          <p class="text-[10px] font-bold uppercase text-indigo-800">En Transito / Aduana</p>
          <p id="oc-kpi-adu-und" class="text-lg font-extrabold text-indigo-800 tabular-nums">-</p>
          <p id="oc-kpi-adu-skus" class="text-[10.5px] text-indigo-700">- SKUs fisicos</p>
        </div>
        <div id="oc-card-valor" class="bg-white rounded-xl border border-slate-200 shadow-xs">
          <p class="text-[10px] font-bold uppercase text-slate-500">Valor Pendiente</p>
          <p id="oc-kpi-usd" class="text-lg font-extrabold text-emerald-700 tabular-nums">-</p>
          <p class="text-[10.5px] text-slate-500">Costo USD</p>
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
              <button type="button" data-oc-est="requisiciones" class="oc-est-btn px-2.5 py-1 text-xs font-semibold rounded-lg text-slate-600">Requisiciones (RQ)</button>
              <button type="button" data-oc-est="historico" class="oc-est-btn px-2.5 py-1 text-xs font-semibold rounded-lg text-slate-600">Historico (Recibidas)</button>
              <button type="button" data-oc-est="aduana" class="oc-est-btn px-2.5 py-1 text-xs font-semibold rounded-lg text-slate-600">Stock Aduana / Transito</button>
              <button type="button" data-oc-est="todos" class="oc-est-btn px-2.5 py-1 text-xs font-semibold rounded-lg text-slate-600">Todas</button>
            </div>

            <div class="tc-segmented flex-wrap">
              <button type="button" id="oc-modo-ordenes" class="px-2.5 py-1 text-xs font-bold rounded-lg bg-brand-teal text-white">Lista de OC</button>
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
            <select id="oc-sel-tipo" class="w-full border border-slate-300 text-xs rounded-lg px-2 py-1.5 bg-white text-slate-700">
              <option value="todos">Tipo: Todos (IMP + LOC)</option>
              <option value="importacion">Solo Importacion (FOR)</option>
              <option value="local">Solo Local (LOC)</option>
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

    document.getElementById('oc-btn-refrescar').addEventListener('click', () => cargarOrdenesCompra(false, true));
    document.getElementById('oc-btn-excel').addEventListener('click', exportarOrdenesCompraExcel);
    document.getElementById('oc-card-ocs').addEventListener('click', () => {
      _estadoActivo = 'pendientes';
      _vistaModo = 'ordenes';
      _actualizarBotonesOC();
      cargarOrdenesCompra(false);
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
    document.getElementById('oc-sel-tipo').addEventListener('change', (e) => {
      _tipoActivo = e.target.value || 'todos';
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
      _soloRepuestos = true;
      _soloConPedidos = false;
      document.getElementById('oc-inp-buscar').value = '';
      document.getElementById('oc-sel-tipo').value = 'todos';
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
      _renderKPIsOC(data);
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

    document.getElementById('oc-kpi-ocs').textContent = _fmtCant(k.total_ocs || 0);
    document.getElementById('oc-kpi-parciales').textContent = `${_fmtCant(k.ocs_parciales || 0)} parciales`;
    document.getElementById('oc-kpi-pend').textContent = _fmtCant(_estadoActivo === 'historico' ? (k.unidades_recibidas || 0) : (k.unidades_pendientes || 0));
    document.getElementById('oc-kpi-ped').textContent = `Pedidas: ${_fmtCant(k.unidades_pedidas || 0)} und.`;
    document.getElementById('oc-kpi-skus').textContent = _fmtCant(k.skus_unicos || 0);
    document.getElementById('oc-kpi-lineas').textContent = `${_fmtCant(k.total_lineas || 0)} lineas`;
    document.getElementById('oc-kpi-venc').textContent = _fmtCant(k.ocs_vencidas || 0);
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
        ${[50, 100, 250, 500].map(sz => `<option value="${sz}" ${_porPagina === sz ? 'selected' : ''}>${sz} / pag</option>`).join('')}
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
      const ordenesAll = _lastData.ordenes || [];
      const pg = _paginarLista(ordenesAll);
      const ordenes = pg.slice;
      const esTabRQ = (_estadoActivo === 'requisiciones');
      thead.innerHTML = `
        <tr>
          <th class="px-3">${esTabRQ ? 'Nro RQ (Requisicion)' : 'Nro OC (Compra)'}</th>
          <th class="px-2.5">${esTabRQ ? 'OC Generada' : 'Nro RQ Origen'}</th>
          <th class="px-2 text-center">Tipo / Area</th>
          <th class="px-3">${esTabRQ ? 'Comprador / Solicita' : 'Proveedor'}</th>
          <th class="px-2.5">Preparador / RQ / Aprobador / Dirigido a</th>
          <th class="px-2.5">Almacen</th>
          <th class="px-2.5">Emision / Prometida</th>
          <th class="px-2 text-right">SKUs</th>
          <th class="px-2 text-right">Pedida</th>
          <th class="px-2 text-right">Recibida</th>
          <th class="px-2.5 text-right">Pendiente</th>
          <th class="px-2 text-center">Clientes Esp.</th>
          ${verCostos ? '<th class="px-2.5 text-right">Valor USD</th>' : ''}
          <th class="px-2.5 text-center">Estado</th>
        </tr>
      `;
      if (!ordenes.length) {
        tbody.innerHTML = `<tr><td colspan="${verCostos ? 14 : 13}" class="px-4 py-10 text-center text-slate-400">Sin ordenes de compra para los filtros seleccionados.</td></tr>`;
        _renderPaginacion(0, 1, 0, 0, 'ordenes');
        return;
      }
      tbody.innerHTML = ordenes.map(o => `
        <tr class="hover:bg-sky-50/60 transition">
          <td class="px-3 whitespace-nowrap">
            <div class="flex items-center gap-1.5">
              <button type="button" data-oc-open="${_esc(o.numero_orden)}" class="oc-open-btn font-mono font-bold text-brand-dark hover:text-brand-teal hover:underline">${_esc(esTabRQ ? (o.nro_rq_doc || o.numero_orden) : (o.nro_oc_doc || o.numero_orden))}</button>
              ${!String(o.numero_orden || '').startsWith('ALM-') ? `<button type="button" data-oc-pdf="${_esc(o.numero_orden)}" class="oc-pdf-btn px-1.5 py-0.2 rounded border border-rose-200 bg-rose-50 hover:bg-rose-600 hover:text-white text-rose-700 text-[9.5px] font-extrabold transition" title="Ver y descargar documento PDF">PDF</button>` : ''}
            </div>
            <div class="text-[10px] text-slate-400">Avance: ${o.avance_pct}%</div>
          </td>
          <td class="px-2.5 whitespace-nowrap font-mono text-[11px]">
            ${esTabRQ
              ? (o.nro_oc_doc && o.nro_oc_doc !== 'SIN OC'
                  ? `<button type="button" data-oc-open="${_esc(o.nro_oc_doc)}" class="oc-open-btn px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 font-bold hover:underline">OC ${_esc(o.nro_oc_doc)}</button>`
                  : `<span class="px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 text-[10px] font-bold">SIN OC AUN</span>`)
              : `<span class="text-indigo-700 font-semibold" title="${_esc(o.nro_rq_doc || '')}">${_esc((o.nro_rq_doc || '-').length > 22 ? o.nro_rq_doc.slice(0, 21) + '…' : (o.nro_rq_doc || '-'))}</span>`}
          </td>
          <td class="px-2 text-center whitespace-nowrap">
            ${_badgeTipoOC(o.tipo_origen)} <span class="text-[10px] text-slate-500">${_esc(o.via_desc)}</span>
            ${o.area_solicitante ? `<div class="mt-0.5 text-[9.5px] font-bold px-1.5 py-0.2 rounded bg-purple-50 text-purple-800 border border-purple-200" title="Area Solicitante">${_esc(o.area_solicitante)}</div>` : ''}
            ${o.area_consulta ? `<div class="mt-0.5 text-[9.5px] font-bold px-1.5 py-0.2 rounded bg-indigo-50 text-indigo-800 border border-indigo-200" title="Consultar a">${_esc(o.area_consulta)}</div>` : ''}
          </td>
          <td class="px-3 max-w-[200px]">
            <div class="font-semibold text-slate-900 truncate" title="${_esc(o.proveedor)}">${_esc(o.proveedor)}</div>
            ${o.observaciones ? `<div class="text-[10px] text-slate-400 truncate" title="${_esc(o.observaciones)}">${_esc(o.observaciones)}</div>` : ''}
          </td>
          <td class="px-2.5 max-w-[230px] text-[10px] leading-tight">
            ${o.preparador_oc ? `<div class="truncate text-slate-700" title="Preparador OC: ${_esc(o.preparador_oc)}"><strong>OC:</strong> ${_esc(o.preparador_oc)}</div>` : ''}
            ${o.creador_rq ? `<div class="truncate text-slate-600" title="Creador RQ: ${_esc(o.creador_rq)}"><strong>RQ:</strong> ${_esc(o.creador_rq)}</div>` : ''}
            ${o.aprobador_rq ? `<div class="truncate text-emerald-700" title="Aprobador RQ: ${_esc(o.aprobador_rq)}"><strong>Apr:</strong> ${_esc(o.aprobador_rq)}</div>` : ''}
            ${o.comprador_dirigido ? `<div class="truncate text-indigo-700 font-semibold" title="Dirigido a (Comprador): ${_esc(o.comprador_dirigido)}"><strong>Para:</strong> ${_esc(o.comprador_dirigido)}</div>` : ''}
          </td>
          <td class="px-2.5 whitespace-nowrap">
            <span class="px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 font-mono font-bold text-[11px]">${_esc(o.almacen_cod)}</span>
          </td>
          <td class="px-2.5 whitespace-nowrap tabular-nums">
            <div class="text-slate-600">${_esc(o.fecha_emision)}</div>
            <div class="text-[10.5px] font-semibold ${o.semaforo === 'vencida' ? 'text-rose-700' : 'text-slate-700'}">Prom: ${_esc(o.fecha_prometida || '-')}</div>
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
      _renderPaginacion(pg.total, pg.totalPags, pg.ini, pg.fin, 'ordenes de compra');
      return;
    }

    // Vista Detalle por Repuesto (SKU)
    const itemsAll = _lastData.items || [];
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
            : `<span class="text-indigo-700 font-semibold">${_esc(it.nro_rq_doc || it.requisicion_ref || '-')}</span>`}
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
    tbody.querySelectorAll('.oc-sku-link').forEach(b => {
      b.addEventListener('click', () => {
        const sku = b.getAttribute('data-oc-sku');
        if (sku && typeof window.abrirConsultaItem === 'function') window.abrirConsultaItem(sku);
      });
    });

    _renderPaginacion(pg.total, pg.totalPags, pg.ini, pg.fin, 'lineas de compra');
  }

  async function exportarOrdenesCompraExcel() {
    if (typeof window.mostrarToast === 'function') {
      window.mostrarToast('Generando Excel de Ordenes de Compra e Importaciones...', 'info');
    }
    try {
      const token = localStorage.getItem('tc_auth_token') || '';
      const headers = token ? { Authorization: `Bearer ${token}` } : {};
      const res = await fetch('/api/ordenes-compra/exportar-xlsx?' + _construirParamsOC().toString(), {
        method: 'GET',
        headers,
        credentials: 'same-origin',
      });
      if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
      const disp = res.headers.get('Content-Disposition') || '';
      const mFn = disp.match(/filename\*?=(?:UTF-8''|"?)([^";]+)/i);
      const fileName = (mFn && mFn[1]) ? decodeURIComponent(mFn[1].replace(/"/g, '').trim()) : 'Ordenes_Compra_Importaciones.xlsx';
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = fileName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      if (typeof window.mostrarToast === 'function') window.mostrarToast('Excel de Ordenes de Compra descargado.', 'ok');
    } catch (err) {
      if (typeof window.mostrarToast === 'function') window.mostrarToast('Error exportando OC: ' + (err.message || err), 'err');
      else alert('Error exportando OC: ' + (err.message || err));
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
  window.abrirModuloOrdenesCompra = function () { toggleOrdenesCompra(true); };

  document.addEventListener('DOMContentLoaded', () => {
    inyectarMenuOC();
    setTimeout(() => inyectarMenuOC(), 260);
  });
})();
