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

  const ROLES_TRANSITO = ['ADMIN_MAESTRO', 'GERENCIA_REPUESTOS'];
  let _panelCreado = false;
  let _lastData = null;
  let _estadoActivo = 'en_transito'; // 'en_transito' | 'rq_pendientes' | 'recibidos' | 'todos'
  let _diasVentana = 180;
  let _origenSel = '';
  let _destinoSel = '';
  let _busqueda = '';
  let _soloRepuestos = true;
  let _incluirDirectas = false;
  let _vistaModo = 'items'; // 'items' | 'documentos' | 'rutas'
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
    if (sem === 'recibido') {
      return `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-emerald-50 text-emerald-700 border-emerald-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    }
    if (sem === 'demorado') {
      return `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-rose-50 text-rose-700 border-rose-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    }
    if (sem === 'rq_aprobada') {
      return `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-purple-50 text-purple-800 border-purple-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    }
    if (sem === 'alerta' || sem === 'parcial') {
      return `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-amber-50 text-amber-800 border-amber-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
    }
    return `<span class="inline-flex items-center px-2 py-0.5 rounded-md border bg-sky-50 text-sky-800 border-sky-200 text-[10px] font-bold whitespace-nowrap">${lbl}</span>`;
  }

  function _asegurarModalDocTransferencia() {
    if (document.getElementById('modal-doc-transferencia')) return;
    const modal = document.createElement('div');
    modal.id = 'modal-doc-transferencia';
    modal.className = 'hidden fixed inset-0 z-[120] bg-slate-950/60 backdrop-blur-[1px] flex items-center justify-center p-3 sm:p-5';
    modal.innerHTML = `
      <div class="bg-white rounded-2xl border border-slate-200 shadow-2xl w-full max-w-5xl max-h-[90vh] flex flex-col overflow-hidden">
        <div class="px-5 py-3.5 bg-slate-900 text-white flex items-center justify-between gap-3">
          <div>
            <div class="flex items-center gap-2">
              <span id="mtr-badge-tipo" class="px-2 py-0.5 rounded bg-sky-500/20 border border-sky-400/30 text-sky-200 text-[10px] font-bold uppercase tracking-wider">SPRING ERP</span>
              <h3 id="mtr-titulo" class="text-sm sm:text-base font-extrabold tracking-tight">Detalle de Transferencia</h3>
            </div>
            <p id="mtr-subtitulo" class="text-[11px] text-slate-300 mt-0.5">-</p>
          </div>
          <div class="flex items-center gap-2">
            <button type="button" id="mtr-btn-print" class="px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 text-xs font-semibold text-slate-200 transition">Imprimir</button>
            <button type="button" id="mtr-btn-cerrar" class="px-2.5 py-1 rounded-lg bg-rose-600/90 hover:bg-rose-600 text-xs font-bold text-white transition">Cerrar &times;</button>
          </div>
        </div>

        <div id="mtr-body" class="p-4 sm:p-5 overflow-y-auto space-y-4 text-xs">
          <div class="py-10 text-center text-slate-400">Consultando documento en Spring ERP...</div>
        </div>
      </div>
    `;
    document.body.appendChild(modal);

    document.getElementById('mtr-btn-cerrar').addEventListener('click', () => modal.classList.add('hidden'));
    modal.addEventListener('click', (e) => {
      if (e.target === modal) modal.classList.add('hidden');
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
      const rqLinkHtml = (c.tipo_doc !== 'RQ' && rqClean)
        ? `<button type="button" id="mtr-open-rq" data-rq="${_esc(rqClean)}" class="font-mono font-bold text-indigo-700 hover:underline">RQ-${_esc(rqClean)}</button>`
        : `<span class="font-mono font-semibold text-slate-700">${_esc(c.requisicion_ref || '-')}</span>`;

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
          <button type="button" id="tr-btn-refrescar" class="px-3 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 transition">
            Actualizar en Vivo
          </button>
          <button type="button" id="tr-btn-excel" class="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-emerald-600/30 bg-emerald-50 hover:bg-emerald-600 hover:text-white text-emerald-800 text-xs font-bold transition shadow-xs">
            <svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M7 10l5 5m0 0l5-5m-5 5V3"/></svg>
            <span>Excel Transferencias (.xlsx)</span>
          </button>
        </div>
      </div>

      <!-- KPIs Ejecutivos -->
      <div id="tr-kpis-grid" class="grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-7 gap-3">
        <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-xs">
          <p id="tr-lbl-kpi-docs" class="text-[10.5px] font-bold uppercase tracking-wide text-slate-500">Transferencias (NT)</p>
          <p id="tr-kpi-docs" class="text-xl font-extrabold text-slate-900 mt-0.5 tabular-nums">-</p>
          <p class="text-[11px] text-slate-400">Documentos activos</p>
        </div>
        <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-xs">
          <p id="tr-lbl-kpi-und" class="text-[10.5px] font-bold uppercase tracking-wide text-slate-500">Unidades en Camino</p>
          <p id="tr-kpi-und" class="text-xl font-extrabold text-brand-teal mt-0.5 tabular-nums">-</p>
          <p id="tr-kpi-env" class="text-[11px] text-slate-500">Enviadas: -</p>
        </div>
        <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-xs">
          <p class="text-[10.5px] font-bold uppercase tracking-wide text-slate-500">Codigos / SKUs</p>
          <p id="tr-kpi-skus" class="text-xl font-extrabold text-slate-900 mt-0.5 tabular-nums">-</p>
          <p id="tr-kpi-lineas" class="text-[11px] text-slate-500">- lineas detalle</p>
        </div>
        <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-xs">
          <p class="text-[10.5px] font-bold uppercase tracking-wide text-slate-500">Rutas Activas</p>
          <p id="tr-kpi-rutas" class="text-xl font-extrabold text-indigo-700 mt-0.5 tabular-nums">-</p>
          <p class="text-[11px] text-slate-500">Origen &rarr; Destino</p>
        </div>
        <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-xs">
          <p class="text-[10.5px] font-bold uppercase tracking-wide text-slate-500">Demoradas (&gt;7 dias)</p>
          <p id="tr-kpi-dem" class="text-xl font-extrabold text-rose-700 mt-0.5 tabular-nums">-</p>
          <p class="text-[11px] text-slate-500">Requieren seguimiento</p>
        </div>
        <div id="tr-card-rq" class="cursor-pointer bg-purple-50/60 hover:bg-purple-50 rounded-xl border border-purple-200 p-3.5 shadow-xs transition" title="Clic para ver Requisiciones de transferencia aprobadas pendientes de despachar">
          <p class="text-[10.5px] font-bold uppercase tracking-wide text-purple-800">RQ por Despachar</p>
          <p id="tr-kpi-rq" class="text-xl font-extrabold text-purple-800 mt-0.5 tabular-nums">-</p>
          <p id="tr-kpi-rq-und" class="text-[11px] text-purple-700">- und. solicitadas</p>
        </div>
        <div id="tr-card-valor" class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-xs">
          <p class="text-[10.5px] font-bold uppercase tracking-wide text-slate-500">Costo Valorizado</p>
          <p id="tr-kpi-usd" class="text-xl font-extrabold text-emerald-700 mt-0.5 tabular-nums">-</p>
          <p class="text-[11px] text-slate-500">Valorizado USD</p>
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

        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-2">
          <div class="lg:col-span-5 relative">
            <input id="tr-inp-buscar" type="search" autocomplete="off" placeholder="Buscar por Codigo Repuesto, descripcion, Nro Parte, Guia (T001...), NT, RQ o almacen..." class="w-full border border-slate-300 text-xs rounded-lg px-3 py-2 bg-white text-slate-800 focus:outline-none focus:ring-2 focus:ring-sky-500/25 focus:border-sky-500" />
          </div>
          <div class="lg:col-span-3">
            <select id="tr-sel-origen" class="w-full border border-slate-300 text-xs rounded-lg px-2.5 py-2 bg-white text-slate-700">
              <option value="">Desde: Todos los almacenes de salida</option>
            </select>
          </div>
          <div class="lg:col-span-1 flex items-center justify-center">
            <button type="button" id="tr-btn-swap" title="Invertir Almacen de Salida y Destino" class="px-2.5 py-1.5 rounded-lg border border-slate-200 bg-slate-50 hover:bg-slate-100 text-xs font-bold text-slate-600">&harr;</button>
          </div>
          <div class="lg:col-span-3">
            <select id="tr-sel-destino" class="w-full border border-slate-300 text-xs rounded-lg px-2.5 py-2 bg-white text-slate-700">
              <option value="">Hacia: Todos los almacenes de llegada</option>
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
        <div class="px-4 py-2.5 border-t border-slate-200 bg-slate-50/80 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
          <span id="tr-footer-info">-</span>
          <span>Clic en cualquier <strong>NT / RQ</strong> para ver su guia completa, o en cualquier <strong>codigo de repuesto</strong> para ver su Stock Multialmacen</span>
        </div>
      </div>
    `;

    mainContainer.appendChild(panel);

    // Eventos
    document.getElementById('tr-btn-refrescar').addEventListener('click', () => cargarTransitoAlmacenes(true));
    document.getElementById('tr-btn-excel').addEventListener('click', exportarTransitoAlmacenesExcel);
    document.getElementById('tr-card-rq').addEventListener('click', () => {
      _estadoActivo = (_estadoActivo === 'rq_pendientes') ? 'en_transito' : 'rq_pendientes';
      _actualizarEstilosBotones();
      cargarTransitoAlmacenes(true);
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
      const inp = document.getElementById('tr-inp-buscar');
      if (inp) inp.value = '';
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
      _poblarSelectoresAlmacenes(data.filtros || {});
      _renderKPIsTransito(data);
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
      let htmlD = '<option value="">Hacia: Todos los almacenes de llegada</option>';
      dests.forEach(d => {
        htmlD += `<option value="${_esc(d.codigo)}">${_esc(d.codigo)} &mdash; ${_esc(d.descripcion)}</option>`;
      });
      if (_destinoSel && !dests.some(d => d.codigo === _destinoSel)) {
        htmlD += `<option value="${_esc(_destinoSel)}">${_esc(_destinoSel)}</option>`;
      }
      sD.innerHTML = htmlD;
      sD.value = _destinoSel;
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
      const rutas = _lastData.rutas || [];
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
        if (foot) foot.textContent = '0 rutas';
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
          _actualizarEstilosBotones();
          cargarTransitoAlmacenes(true);
        });
      });

      if (foot) foot.textContent = `Mostrando ${rutas.length} rutas de transferencia entre almacenes`;
      return;
    }

    // 2. VISTA AGRUPADA POR GUIA / DOCUMENTO (NT / RQ)
    if (_vistaModo === 'documentos') {
      const docs = _lastData.documentos || [];
      thead.innerHTML = `
        <tr>
          <th class="px-3">${esRQ ? 'Requisicion (RQ)' : 'Transferencia / Guia'}</th>
          <th class="px-2.5">Fecha / Dias</th>
          <th class="px-3">Almacen Salida (Origen)</th>
          <th class="px-3">Almacen Llegada (Destino)</th>
          <th class="px-2 text-right">SKUs</th>
          <th class="px-2 text-right">${esRQ ? 'Solicitado' : 'Enviado'}</th>
          <th class="px-2 text-right">${esRQ ? 'Atendido' : 'Recibido'}</th>
          <th class="px-2.5 text-right">${esRQ ? 'Pendiente' : 'En Camino'}</th>
          ${verCostos ? '<th class="px-2.5 text-right">Valorizado USD</th>' : ''}
          <th class="px-2.5 text-center">Estado</th>
          <th class="px-2.5">Ref / Observacion</th>
          <th class="px-2.5 text-center">Ficha</th>
        </tr>
      `;
      if (!docs.length) {
        tbody.innerHTML = `<tr><td colspan="${verCostos ? 12 : 11}" class="px-4 py-12 text-center text-slate-400">Sin documentos para los filtros seleccionados.</td></tr>`;
        if (foot) foot.textContent = '0 documentos';
        return;
      }

      tbody.innerHTML = docs.map(dc => {
        const diasCls = (!dc.es_recibido && dc.dias_transito > 7)
          ? 'text-rose-700 font-bold'
          : ((!dc.es_recibido && dc.dias_transito >= 3) ? 'text-amber-700 font-bold' : 'text-slate-500');
        return `
          <tr class="hover:bg-sky-50/60 transition">
            <td class="px-3 whitespace-nowrap">
              <button type="button" data-doc-open="${_esc(dc.tipo_doc)}|${_esc(dc.nro_transferencia)}" class="tr-doc-link font-mono font-bold text-brand-dark hover:text-brand-teal hover:underline">${_esc(dc.doc_label)}</button>
              ${dc.guia_remision ? `<div class="font-mono text-[10.5px] font-semibold text-sky-800">Guia: ${_esc(dc.guia_remision)}</div>` : ''}
              ${dc.nro_ingreso_destino ? `<div class="font-mono text-[10px] text-emerald-700">TII: NT-${_esc(dc.nro_ingreso_destino)}</div>` : ''}
            </td>
            <td class="px-2.5 whitespace-nowrap tabular-nums">
              <div class="text-slate-700 font-medium">${_esc(dc.fecha_salida)}</div>
              <div class="text-[10.5px] ${diasCls}">${dc.es_recibido ? (dc.fecha_recepcion ? `Recib.: ${_esc(dc.fecha_recepcion)}` : `Completado (${dc.dias_transito}d)`) : `${dc.dias_transito} dia(s)`}</div>
            </td>
            <td class="px-3 whitespace-nowrap">
              <span class="px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 font-mono font-bold text-slate-800 text-[11px]">${_esc(dc.almacen_origen_cod)}</span>
              <div class="text-[11px] text-slate-600 truncate max-w-[170px]">${_esc(dc.almacen_origen)}</div>
            </td>
            <td class="px-3 whitespace-nowrap">
              <span class="text-sky-600 font-bold">&rarr;</span>
              <span class="px-1.5 py-0.5 rounded bg-sky-50 border border-sky-200 font-mono font-bold text-brand-dark text-[11px]">${_esc(dc.almacen_destino_cod)}</span>
              <div class="text-[11px] text-slate-700 font-medium truncate max-w-[170px]">${_esc(dc.almacen_destino)}</div>
            </td>
            <td class="px-2 text-right tabular-nums font-bold text-slate-800">${_fmtCant(dc.skus_unicos)}</td>
            <td class="px-2 text-right tabular-nums text-slate-700">${_fmtCant(dc.unidades_enviadas)}</td>
            <td class="px-2 text-right tabular-nums ${dc.unidades_recibidas > 0 ? 'text-emerald-700 font-semibold' : 'text-slate-400'}">${_fmtCant(dc.unidades_recibidas)}</td>
            <td class="px-2.5 text-right tabular-nums font-extrabold ${dc.unidades_en_transito > 0 ? 'text-brand-teal' : 'text-slate-400'}">${_fmtCant(dc.unidades_en_transito)}</td>
            ${verCostos ? `<td class="px-2.5 text-right tabular-nums font-semibold text-emerald-700 whitespace-nowrap">${_fmtUsd(dc.valor_usd || 0)}</td>` : ''}
            <td class="px-2.5 text-center whitespace-nowrap">${_badgeEstadoTransito(dc)}</td>
            <td class="px-2.5 max-w-[200px]">
              ${dc.requisicion_ref && dc.tipo_doc !== 'RQ' ? `<div class="font-mono text-[10.5px] font-semibold text-indigo-700">${_esc(dc.requisicion_ref)}</div>` : ''}
              <div class="text-[10.5px] text-slate-500 truncate" title="${_esc(dc.comentario)}">${_esc(dc.comentario || dc.usuario_despacho || '-')}</div>
            </td>
            <td class="px-2.5 text-center">
              <button type="button" data-doc-open="${_esc(dc.tipo_doc)}|${_esc(dc.nro_transferencia)}" class="tr-doc-link px-2 py-1 rounded-md border border-sky-200 bg-sky-50 hover:bg-brand-teal hover:text-white text-brand-dark text-[11px] font-bold transition">Detalle</button>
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

      if (foot) foot.textContent = `Mostrando ${docs.length.toLocaleString('en-US')} documentos de transferencia`;
      return;
    }

    // 3. VISTA DETALLE POR REPUESTO
    const items = _lastData.items || [];
    thead.innerHTML = `
      <tr>
        <th class="px-2.5">${esRQ ? 'Requisicion (RQ)' : 'Transferencia / Guia'}</th>
        <th class="px-2.5">${esRQ ? 'Fecha RQ / Espera' : 'Salida / Dias'}</th>
        <th class="px-3">Salio de (Almacen Origen)</th>
        <th class="px-3">Va hacia (Almacen Destino)</th>
        <th class="px-3 min-w-[230px]">Codigo / Descripcion de Repuesto</th>
        <th class="px-2 text-right">${esRQ ? 'Solicit.' : 'Enviado'}</th>
        <th class="px-2 text-right">${esRQ ? 'Atend.' : 'Recibido'}</th>
        <th class="px-2.5 text-right">${esRQ ? 'Por Desp.' : 'En Camino'}</th>
        ${esRQ ? '<th class="px-2 text-right" title="Stock disponible actual en el almacen de salida">Disp. Orig.</th>' : ''}
        ${verCostos ? '<th class="px-2.5 text-right">Costo USD</th>' : ''}
        <th class="px-2.5 text-center">Estado</th>
        <th class="px-2.5">RQ / Motivo</th>
      </tr>
    `;

    const totalCols = (verCostos ? 11 : 10) + (esRQ ? 1 : 0);
    if (!items.length) {
      tbody.innerHTML = `<tr><td colspan="${totalCols}" class="px-4 py-12 text-center text-slate-400">No hay registros de transferencia para los filtros seleccionados.</td></tr>`;
      if (foot) foot.textContent = '0 registros';
      return;
    }

    tbody.innerHTML = items.map(it => {
      const diasCls = (!it.es_recibido && it.dias_transito > 7)
        ? 'text-rose-700 font-bold'
        : ((!it.es_recibido && it.dias_transito >= 3) ? 'text-amber-700 font-bold' : 'text-slate-500');
      const rqClean = String(it.requisicion_ref || '').replace(/^RQ-/i, '').trim();
      return `
        <tr class="hover:bg-sky-50/60 transition">
          <td class="px-2.5 whitespace-nowrap">
            <button type="button" data-doc-open="${_esc(it.tipo_doc)}|${_esc(it.nro_transferencia)}" title="Abrir detalle completo del documento" class="tr-doc-link font-mono font-bold text-slate-900 hover:text-brand-teal hover:underline text-left">${_esc(it.doc_label || (it.tipo_doc + '-' + it.nro_transferencia))}</button>
            ${!esRQ ? (it.guia_remision ? `<div class="font-mono text-[10.5px] font-semibold text-sky-800">Guia: ${_esc(it.guia_remision)}</div>` : '<div class="text-[10px] text-slate-400">Sin guia</div>') : `<div class="text-[10px] text-purple-700 font-semibold">Solicita: ${_esc(it.usuario_despacho || '-')}</div>`}
            ${it.nro_ingreso_destino ? `<div class="font-mono text-[10px] text-emerald-700">Ingreso: NT-${_esc(it.nro_ingreso_destino)}</div>` : ''}
          </td>
          <td class="px-2.5 whitespace-nowrap tabular-nums">
            <div class="text-slate-700 font-medium">${_esc(it.fecha_salida)}</div>
            <div class="text-[10.5px] ${diasCls}">${it.es_recibido ? (it.fecha_recepcion ? `Recib.: ${_esc(it.fecha_recepcion)} (${it.dias_transito}d)` : 'Completado') : `${it.dias_transito} dia(s) ${esRQ ? 'en espera' : 'en camino'}`}</div>
          </td>
          <td class="px-3 whitespace-nowrap">
            <div class="inline-flex items-center gap-1">
              <span class="px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 font-mono font-bold text-slate-800 text-[11px]">${_esc(it.almacen_origen_cod)}</span>
            </div>
            <div class="text-[11px] text-slate-600 truncate max-w-[175px]" title="${_esc(it.almacen_origen)}">${_esc(it.almacen_origen)}</div>
          </td>
          <td class="px-3 whitespace-nowrap">
            <div class="inline-flex items-center gap-1">
              <span class="text-sky-600 font-bold">&rarr;</span>
              <span class="px-1.5 py-0.5 rounded bg-sky-50 border border-sky-200 font-mono font-bold text-brand-dark text-[11px]">${_esc(it.almacen_destino_cod)}</span>
            </div>
            <div class="text-[11px] text-slate-700 font-medium truncate max-w-[175px]" title="${_esc(it.almacen_destino)}">${_esc(it.almacen_destino)}</div>
          </td>
          <td class="px-3 max-w-[290px]">
            <div class="flex items-center gap-1.5 flex-wrap">
              <button type="button" data-sku-live="${_esc(it.codigo_repuesto)}" title="Ver Stock Multialmacen en vivo de este repuesto" class="tr-sku-link font-mono font-bold text-brand-dark hover:text-brand-teal hover:underline text-left">${_esc(it.codigo_repuesto)}</button>
              <span class="text-[10px] px-1.5 py-0.2 rounded bg-slate-100 text-slate-500 font-semibold">${_esc(it.unidad)}</span>
              ${it.linea ? `<span class="text-[10px] text-slate-400 truncate max-w-[120px]">${_esc(it.linea)}</span>` : ''}
            </div>
            <div class="text-[11px] text-slate-600 truncate" title="${_esc(it.descripcion_repuesto)}">${_esc(it.descripcion_repuesto)}</div>
          </td>
          <td class="px-2 text-right tabular-nums text-slate-700 font-medium">${_fmtCant(it.cantidad_enviada)}</td>
          <td class="px-2 text-right tabular-nums ${it.cantidad_recibida > 0 ? 'text-emerald-700 font-semibold' : 'text-slate-400'}">${_fmtCant(it.cantidad_recibida)}</td>
          <td class="px-2.5 text-right tabular-nums">
            <span class="inline-block min-w-[44px] px-1.5 py-0.5 rounded ${it.cantidad_en_transito > 0 ? 'bg-sky-50 text-brand-dark border border-sky-200 font-extrabold' : 'text-slate-400'}">${_fmtCant(it.cantidad_en_transito)}</span>
          </td>
          ${esRQ ? `<td class="px-2 text-right tabular-nums font-semibold ${(it.stock_origen_disp || 0) >= it.cantidad_en_transito ? 'text-emerald-700' : 'text-rose-600'}">${_fmtCant(it.stock_origen_disp || 0)}</td>` : ''}
          ${verCostos ? `<td class="px-2.5 text-right tabular-nums font-semibold text-slate-800 whitespace-nowrap">${_fmtUsd(it.valor_transito_usd || 0)}</td>` : ''}
          <td class="px-2.5 text-center whitespace-nowrap">${_badgeEstadoTransito(it)}</td>
          <td class="px-2.5 max-w-[210px]">
            ${!esRQ && rqClean ? `<button type="button" data-doc-open="RQ|${_esc(rqClean)}" class="tr-doc-link block font-mono text-[10.5px] font-semibold text-indigo-700 hover:underline">${_esc(it.requisicion_ref)}</button>` : ''}
            <div class="text-[10.5px] text-slate-500 truncate" title="${_esc(it.comentario)}">${_esc(it.comentario || it.usuario_despacho || '-')}</div>
          </td>
        </tr>
      `;
    }).join('');

    tbody.querySelectorAll('.tr-sku-link').forEach(b => {
      b.addEventListener('click', () => {
        const sku = b.getAttribute('data-sku-live');
        if (sku && typeof window.abrirConsultaItem === 'function') {
          window.abrirConsultaItem(sku);
        }
      });
    });

    tbody.querySelectorAll('.tr-doc-link').forEach(b => {
      b.addEventListener('click', () => {
        const [td, nr] = (b.getAttribute('data-doc-open') || '').split('|');
        abrirModalDocumentoTransferencia(td, nr);
      });
    });

    if (foot) {
      foot.textContent = `Mostrando ${items.length.toLocaleString('en-US')} lineas de repuestos (${(_lastData.kpis?.total_transferencias || 0).toLocaleString('en-US')} documentos)`;
    }
  }

  async function exportarTransitoAlmacenesExcel() {
    const qs = _construirQueryParams();
    if (typeof window.mostrarToast === 'function') {
      window.mostrarToast('Generando Excel de Transferencias entre Almacenes (3 hojas)...', 'info');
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
      const fileName = (mFn && mFn[1]) ? decodeURIComponent(mFn[1].replace(/"/g, '').trim()) : 'Transferencias_Entre_Almacenes.xlsx';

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
        window.mostrarToast('Excel de Transferencias entre Almacenes descargado.', 'ok');
      }
    } catch (err) {
      if (typeof window.mostrarToast === 'function') window.mostrarToast('Error exportando Transferencias: ' + (err.message || err), 'err');
      else alert('Error exportando Transferencias: ' + (err.message || err));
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
