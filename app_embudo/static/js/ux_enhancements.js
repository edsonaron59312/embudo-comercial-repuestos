/**
 * UX Enhancements (Fase 6 — Frontend Ejecutivo)
 * - Barra de progreso superior en peticiones /api/
 * - Chips removibles de filtros activos + contador en Limpiar
 * - Paleta de comandos rapida (Ctrl + K) para saltar entre modulos y acciones
 * - Indicador en vivo del Worker ETL en Sidebar
 * - Visor interactivo de Salud del Sistema y Logs en Administrador
 */
(function () {
  const _esc = (s) => (typeof escHtml === 'function')
    ? escHtml(s)
    : String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

  // ---------------------------------------------------------------------------
  // 1. BARRA SUPERIOR DE PROGRESO PARA LLAMADAS /api/
  // ---------------------------------------------------------------------------
  let _activeApiCalls = 0;
  let _barTimer = null;

  function _ensureTopBar() {
    let el = document.getElementById('tc-top-progress');
    if (!el) {
      el = document.createElement('div');
      el.id = 'tc-top-progress';
      document.body.appendChild(el);
    }
    return el;
  }

  function _startProgress() {
    _activeApiCalls++;
    const bar = _ensureTopBar();
    clearTimeout(_barTimer);
    bar.style.opacity = '1';
    bar.style.width = _activeApiCalls === 1 ? '38%' : '68%';
  }

  function _endProgress() {
    _activeApiCalls = Math.max(0, _activeApiCalls - 1);
    if (_activeApiCalls > 0) return;
    const bar = _ensureTopBar();
    bar.style.width = '100%';
    _barTimer = setTimeout(() => {
      bar.style.opacity = '0';
      setTimeout(() => { if (_activeApiCalls === 0) bar.style.width = '0%'; }, 260);
    }, 180);
  }

  const _prevFetch = window.fetch;
  window.fetch = function (input, init) {
    const url = typeof input === 'string' ? input : (input && input.url ? input.url : '');
    const track = url.includes('/api/') && !url.includes('/api/health');
    if (track) _startProgress();
    return _prevFetch.apply(this, arguments).finally(() => {
      if (track) _endProgress();
    });
  };

  // ---------------------------------------------------------------------------
  // 2. CHIPS REMOVIBLES DE FILTROS ACTIVOS Y RESALTADO DE SELECTORES
  // ---------------------------------------------------------------------------
  const FILTER_SPECS = [
    { id: 'f-dia', label: 'Fecha' },
    { id: 'f-corte-hasta', label: 'Corte (Meta 100%)' },
    { id: 'f-ubi', label: 'Ubi' },
    { id: 'f-zona', label: 'Zona' },
    { id: 'f-estado-ase', label: 'Estado' },
    { id: 'f-asesor', label: 'Asesor' },
    { id: 'f-usuario', label: 'Cotizador' },
    { id: 'f-linea', label: 'Linea' },
  ];

  function actualizarChipsFiltros() {
    const host = document.getElementById('tc-active-filter-chips');
    const badgeCnt = document.getElementById('badge-cnt-filtros');
    if (!host) return;

    const activos = [];
    FILTER_SPECS.forEach((spec) => {
      const el = document.getElementById(spec.id);
      if (!el) return;
      const val = String(el.value || '').trim();
      el.classList.toggle('tc-filter-active', Boolean(val));
      if (val) {
        const opt = el.options && el.selectedIndex >= 0 ? el.options[el.selectedIndex] : null;
        const txt = (opt && opt.textContent ? opt.textContent : val).trim();
        activos.push({ id: spec.id, label: spec.label, text: txt });
      }
    });

    if (badgeCnt) {
      badgeCnt.textContent = String(activos.length);
      badgeCnt.classList.toggle('hidden', activos.length === 0);
    }

    if (activos.length === 0) {
      host.classList.add('hidden');
      host.innerHTML = '';
      return;
    }

    host.classList.remove('hidden');
    host.innerHTML = activos.map((a) => `
      <button type="button" data-clear-filter="${_esc(a.id)}" class="tc-filter-chip" title="Quitar filtro ${_esc(a.label)}">
        <span>${_esc(a.label)}: <strong>${_esc(a.text)}</strong></span>
        <span aria-hidden="true" class="opacity-70 font-bold">&times;</span>
      </button>
    `).join('');

    host.querySelectorAll('[data-clear-filter]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const targetId = btn.getAttribute('data-clear-filter');
        if (targetId === 'f-dia' && typeof sincronizarSelectFecha === 'function') {
          sincronizarSelectFecha('');
        } else if (targetId === 'f-corte-hasta' && typeof aplicarCorteAcumuladoMes === 'function') {
          aplicarCorteAcumuladoMes('');
          return;
        } else {
          const sel = document.getElementById(targetId);
          if (sel) sel.value = '';
        }
        actualizarChipsFiltros();
        if (typeof cargarDashboard === 'function') cargarDashboard();
      });
    });
  }

  // Envolver cambiarVista para agregar animacion de entrada suave
  const _origCambiarVista = window.cambiarVista;
  if (typeof _origCambiarVista === 'function') {
    window.cambiarVista = function (vista) {
      const out = _origCambiarVista.apply(this, arguments);
      const el = document.getElementById('vista-' + vista);
      if (el) {
        el.classList.remove('tc-view-enter');
        void el.offsetWidth;
        el.classList.add('tc-view-enter');
      }
      if (vista === 'admin' && typeof window.cargarObservabilidadAdmin === 'function') {
        window.cargarObservabilidadAdmin(false);
      }
      return out;
    };
  }

  // ---------------------------------------------------------------------------
  // 3. PALETA DE COMANDOS RAPIDA (Ctrl + K)
  // ---------------------------------------------------------------------------
  const COMMANDS = [
    { id: 'v-general', label: 'Tablero General — Embudo Comercial', tag: 'Vista', run: () => cambiarVista('general') },
    { id: 'v-cal', label: 'Calendario Operativo y Matrices por Hora', tag: 'Vista', run: () => cambiarVista('calendario') },
    { id: 'v-vel', label: 'Metas, Velocimetros y Rentabilidad', tag: 'Vista', run: () => cambiarVista('velocimetros') },
    { id: 'v-mgcli', label: 'Margen por Cliente y Asesor (Facturas y Repuestos)', tag: 'Finanzas', run: () => { const b = document.getElementById('nav-margen-clientes'); if (b && !b.classList.contains('hidden')) cambiarVista('margen_clientes'); } },
    { id: 'v-cli', label: 'Clientes, Pareto ABC e Inactivos', tag: 'Vista', run: () => cambiarVista('clientes') },
    { id: 'v-hist', label: 'Evolucion Historica Mensual', tag: 'Vista', run: () => { cambiarVista('historico'); if (typeof cambiarSubvistaHistorico === 'function') cambiarSubvistaHistorico('mensual'); } },
    { id: 'v-hist-dia', label: 'Pulso Diario del Mes — Venta Dia a Dia (lun-01, mar-02...)', tag: 'Vista', run: () => typeof irAPulsoDiarioHistorico === 'function' ? irAPulsoDiarioHistorico() : cambiarVista('historico') },
    { id: 'v-cot', label: 'Visor de Cotizaciones (Documentos)', tag: 'Vista', run: () => cambiarVista('cotizaciones') },
    { id: 'v-comp', label: 'Listado de Comprobantes Electronicos (FE / PDF)', tag: 'Vista', run: () => cambiarVista('comprobantes') },
    { id: 'v-prom', label: 'Promociones y Regalos', tag: 'Vista', run: () => cambiarVista('promociones') },
    { id: 'v-adm', label: 'Administrador de Reglas, Metas y Logs', tag: 'Admin', run: () => cambiarVista('admin') },
    { id: 'a-corte-ayer', label: 'Alternar Corte al Cierre de Ayer (Sin Hoy · Meta Mes 100%)', tag: 'Corte', run: () => typeof toggleCorteAyerMetaCompleta === 'function' && toggleCorteAyerMetaCompleta() },
    { id: 'a-clear', label: 'Limpiar todos los filtros activos', tag: 'Accion', run: () => typeof limpiarFiltros === 'function' && limpiarFiltros() },
    { id: 'a-sync', label: 'Sincronizar datos desde Spring ERP ahora', tag: 'Accion', run: () => typeof ejecutarSync === 'function' && ejecutarSync() },
    { id: 'a-reglas', label: 'Alternar Reglas de Negocio (ON / OFF)', tag: 'Accion', run: () => typeof toggleReglasNegocio === 'function' && toggleReglasNegocio() },
    { id: 'a-dark', label: 'Alternar Modo Oscuro / Claro', tag: 'Tema', run: () => { const b = document.getElementById('btn-dark-mode-toggle'); if (b) b.click(); } },
  ];

  let _cmdIdx = 0;

  function cerrarPaletaComandos() {
    const bd = document.getElementById('tc-cmd-backdrop');
    if (bd) bd.remove();
  }

  function abrirPaletaComandos() {
    if (document.getElementById('tc-cmd-backdrop')) {
      cerrarPaletaComandos();
      return;
    }
    const bd = document.createElement('div');
    bd.id = 'tc-cmd-backdrop';
    bd.innerHTML = `
      <div id="tc-cmd-box" role="dialog" aria-modal="true" aria-label="Paleta de comandos">
        <div class="flex items-center gap-2.5 px-4 py-3 border-b border-slate-200">
          <svg class="w-4 h-4 text-slate-400 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M21 21l-4.35-4.35M11 19a8 8 0 100-16 8 8 0 000 16z"/></svg>
          <input id="tc-cmd-input" type="text" placeholder="Escribe un modulo o accion (ej. clientes, facturas, sincronizar)..." class="w-full bg-transparent text-sm focus:outline-none" autocomplete="off" />
          <kbd class="px-1.5 py-0.5 text-[10px] font-mono bg-slate-100 border border-slate-300 rounded text-slate-500">ESC</kbd>
        </div>
        <div id="tc-cmd-list" class="p-2 max-h-[340px] overflow-y-auto thin-scroll space-y-0.5"></div>
      </div>
    `;
    bd.addEventListener('click', (e) => { if (e.target === bd) cerrarPaletaComandos(); });
    document.body.appendChild(bd);

    const inp = document.getElementById('tc-cmd-input');
    const list = document.getElementById('tc-cmd-list');
    let filtered = COMMANDS.slice();
    _cmdIdx = 0;

    function renderList() {
      if (!filtered.length) {
        list.innerHTML = '<p class="p-4 text-center text-xs text-slate-400">Sin coincidencias.</p>';
        return;
      }
      list.innerHTML = filtered.map((c, i) => `
        <button type="button" data-cmd-i="${i}" class="tc-cmd-item ${i === _cmdIdx ? 'tc-cmd-active' : ''}">
          <span>${_esc(c.label)}</span>
          <span class="px-2 py-0.5 rounded text-[10px] font-bold bg-slate-100 text-slate-600">${_esc(c.tag)}</span>
        </button>
      `).join('');
      list.querySelectorAll('[data-cmd-i]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const idx = Number(btn.getAttribute('data-cmd-i'));
          const item = filtered[idx];
          cerrarPaletaComandos();
          if (item && item.run) item.run();
        });
      });
    }

    inp.addEventListener('input', () => {
      const q = inp.value.trim().toLowerCase();
      filtered = q ? COMMANDS.filter((c) => c.label.toLowerCase().includes(q) || c.tag.toLowerCase().includes(q)) : COMMANDS.slice();
      _cmdIdx = 0;
      renderList();
    });

    inp.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { cerrarPaletaComandos(); return; }
      if (e.key === 'ArrowDown') { e.preventDefault(); _cmdIdx = (filtered.length ? (_cmdIdx + 1) % filtered.length : 0); renderList(); }
      if (e.key === 'ArrowUp') { e.preventDefault(); _cmdIdx = (filtered.length ? (_cmdIdx - 1 + filtered.length) % filtered.length : 0); renderList(); }
      if (e.key === 'Enter' && filtered[_cmdIdx]) {
        e.preventDefault();
        const item = filtered[_cmdIdx];
        cerrarPaletaComandos();
        if (item.run) item.run();
      }
    });

    renderList();
    setTimeout(() => inp.focus(), 10);
  }

  window.abrirPaletaComandos = abrirPaletaComandos;

  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      abrirPaletaComandos();
    } else if (e.key === 'Escape' && document.getElementById('tc-cmd-backdrop')) {
      cerrarPaletaComandos();
    }
  });

  // ---------------------------------------------------------------------------
  // 4. INDICADOR WORKER ETL EN VIVO (SIDEBAR)
  // ---------------------------------------------------------------------------
  async function refrescarBadgeWorker() {
    const dot = document.getElementById('sb-worker-dot');
    const txt = document.getElementById('sb-worker-text');
    const badge = document.getElementById('sb-worker-badge');
    if (!dot || !txt || !badge) return;
    try {
      const r = await _prevFetch('/api/health', { cache: 'no-store' });
      if (!r.ok) return;
      const d = await r.json();
      if (d.worker_online) {
        dot.className = 'w-1.5 h-1.5 rounded-full bg-emerald-400';
        txt.textContent = `ETL v${d.last_sync_version || 1}`;
        badge.className = 'inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/25 font-semibold text-[9px]';
      } else {
        dot.className = 'w-1.5 h-1.5 rounded-full bg-amber-400';
        txt.textContent = 'ETL Embebido';
        badge.className = 'inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/25 font-semibold text-[9px]';
      }
    } catch {
      // silencioso
    }
  }

  // ---------------------------------------------------------------------------
  // 5. VISOR VISUAL DE SALUD DEL SISTEMA Y LOGS EN ADMINISTRADOR
  // ---------------------------------------------------------------------------
  window.cargarObservabilidadAdmin = async function (checkErp) {
    const kpiHost = document.getElementById('admin-obs-kpis');
    const tbody = document.getElementById('tbody-admin-logs');
    if (!kpiHost || !tbody) return;

    const canal = (document.getElementById('f-log-channel')?.value || 'web').trim();
    const nivel = (document.getElementById('f-log-level')?.value || '').trim();
    const q = (document.getElementById('f-log-search')?.value || '').trim();

    try {
      const [rHealth, rLogs] = await Promise.all([
        fetch(`/api/health/deep?check_erp=${checkErp ? 1 : 0}`),
        fetch(`/api/admin/logs?channel=${encodeURIComponent(canal)}&level=${encodeURIComponent(nivel)}&q=${encodeURIComponent(q)}&limit=60`),
      ]);

      if (rHealth.ok) {
        const h = await rHealth.json();
        const eng = h.data_engine || {};
        const sync = h.sync || {};
        const erp = h.spring_erp || {};
        const erpTxt = erp.checked
          ? (erp.ok ? `OK (${erp.latency_ms} ms)` : 'Sin conexion')
          : 'Pulsa Probar ERP';
        kpiHost.innerHTML = `
          <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <p class="text-[10px] font-bold uppercase text-slate-500">Worker ETL</p>
            <p class="text-sm font-extrabold mt-0.5 ${sync.worker_online ? 'text-emerald-700' : 'text-amber-700'}">${sync.worker_online ? 'ONLINE' : 'STANDBY'} · v${sync.last_sync_version || 0}</p>
            <p class="text-[11px] text-slate-500 mt-0.5">Ultimo sync: ${_esc(sync.last_embudo_ok_at || '-')}</p>
          </div>
          <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <p class="text-[10px] font-bold uppercase text-slate-500">Motor SQLite Analitico</p>
            <p class="text-sm font-extrabold text-slate-900 mt-0.5">${eng.total_indexes || 0} indices · ${(eng.canonical_views || []).length} vistas</p>
            <p class="text-[11px] text-slate-500 mt-0.5">DB: ${eng.db_size_mb || 0} MB · WAL: ${eng.wal_size_mb || 0} MB</p>
          </div>
          <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <p class="text-[10px] font-bold uppercase text-slate-500">Cache RAM (Meses)</p>
            <p class="text-sm font-extrabold text-slate-900 mt-0.5">${(h.ram_cache && h.ram_cache.months_cached_count) || 0} meses en RAM</p>
            <p class="text-[11px] text-slate-500 mt-0.5">DuckDB: ${eng.duckdb_available ? _esc(eng.duckdb_version) : 'No'}</p>
          </div>
          <div class="rounded-lg border border-slate-200 bg-slate-50 p-3">
            <p class="text-[10px] font-bold uppercase text-slate-500">Ping Spring ERP (Live)</p>
            <p class="text-sm font-extrabold mt-0.5 ${erp.checked ? (erp.ok ? 'text-emerald-700' : 'text-rose-700') : 'text-slate-700'}">${_esc(erpTxt)}</p>
            <p class="text-[11px] text-slate-500 mt-0.5">Uptime web: ${Math.floor((h.uptime_sec || 0) / 60)} min</p>
          </div>
        `;
      }

      if (rLogs.ok) {
        const d = await rLogs.json();
        const items = d.items || [];
        if (!items.length) {
          tbody.innerHTML = '<tr><td colspan="4" class="p-4 text-center text-xs text-slate-400">No hay eventos que coincidan con el filtro.</td></tr>';
        } else {
          tbody.innerHTML = items.map((it) => {
            const lvl = String(it.level || 'INFO').toUpperCase();
            const cls = lvl === 'ERROR'
              ? 'bg-rose-100 text-rose-800'
              : (lvl === 'WARNING' ? 'bg-amber-100 text-amber-800' : 'bg-emerald-100 text-emerald-800');
            const actor = it.user || it.actor || (it.trigger ? String(it.trigger) : '-');
            return `
              <tr class="hover:bg-slate-50">
                <td class="px-2.5 py-1.5 font-mono text-[11px] text-slate-500 whitespace-nowrap">${_esc(it.ts || '')}</td>
                <td class="px-2.5 py-1.5 text-center"><span class="px-1.5 py-0.5 rounded text-[10px] font-bold ${cls}">${_esc(lvl)}</span></td>
                <td class="px-2.5 py-1.5 font-mono text-[11px] text-slate-600 whitespace-nowrap">${_esc(actor)}</td>
                <td class="px-2.5 py-1.5 text-xs text-slate-800">${_esc(it.msg || '')}${it.details ? ` <span class="text-slate-500">(${_esc(it.details)})</span>` : ''}</td>
              </tr>
            `;
          }).join('');
        }
      }
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="4" class="p-4 text-center text-xs text-rose-600">Error consultando observabilidad: ${_esc(err.message || err)}</td></tr>`;
    }
  };

  // Inicializacion al cargar DOM
  function initUx() {
    FILTER_SPECS.forEach((spec) => {
      const el = document.getElementById(spec.id);
      if (el) el.addEventListener('change', actualizarChipsFiltros);
    });
    const btnClear = document.getElementById('btn-limpiar-filtros');
    if (btnClear) btnClear.addEventListener('click', () => setTimeout(actualizarChipsFiltros, 50));
    actualizarChipsFiltros();
    refrescarBadgeWorker();
    setInterval(refrescarBadgeWorker, 60000);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initUx);
  } else {
    initUx();
  }
})();
