/**
 * Dashboards Analiticos Senior (Apache ECharts 5.5.1)
 * Integrados como pestana interna dentro de:
 *  1) OC e Importaciones (Compras FOR / Local / Vendedores / Areas / Lead Time)
 *  2) Transito entre Almacenes (Sankey Origen->Destino / Historico / Asesores / SLA / Top SKUs)
 */
(function () {
  const _chartsOC = {};
  const _chartsTR = {};
  let _ocDashOpen = false;
  let _trDashOpen = false;
  let _ocDashState = { dias: 365, solo_rep: 1, flujo: 'todos', area: '', uneg: '', creador: '', prio: '', mes: '' };
  let _ocTblRows = [];
  let _ocTblVerCostos = false;
  let _ocTblSort = { col: 'total', dir: 'desc' };
  let _ocTblSearch = '';
  let _ocSkuRows = [];
  let _ocSkuMeses = [];
  let _ocSkuTab = 'todos'; // 'todos' | 'for' | 'loc' | 'dhl'
  let _ocSkuSearch = '';
  let _ocSkuSort = { col: 'usd', dir: 'desc' };
  let _trDashState = { dias: 365, solo_rep: 1, uneg: '', cc: '', creador: '', prio: '', mes: '' };
  let _trFlowMode = 'heatmap'; // 'heatmap' | 'ranking' | 'sankey'
  let _trLastData = null;
  let _trSkuSearch = '';
  let _trSkuSort = { col: 'und', dir: 'desc' };

  function _esc(s) {
    return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }
  function _fmtN(v) { return Number(v || 0).toLocaleString('en-US'); }
  function _fmtUsd(v) { return '$' + Number(v || 0).toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: 0 }); }
  function _isDark() { return document.documentElement.classList.contains('dark-mode'); }

  function _themeColors() {
    const dk = _isDark();
    return {
      text: dk ? '#cbd5e1' : '#334155',
      muted: dk ? '#94a3b8' : '#64748b',
      grid: dk ? 'rgba(71,85,105,0.35)' : 'rgba(226,232,240,0.9)',
      ttBg: dk ? 'rgba(15,23,42,0.96)' : 'rgba(255,255,255,0.98)',
      ttBorder: dk ? '#334155' : '#cbd5e1',
      ttText: dk ? '#f1f5f9' : '#0f172a',
    };
  }

  function _baseTooltip(extra = {}) {
    const tc = _themeColors();
    return Object.assign({
      trigger: 'axis',
      backgroundColor: tc.ttBg,
      borderColor: tc.ttBorder,
      borderWidth: 1,
      padding: [10, 12],
      textStyle: { color: tc.ttText, fontSize: 12, fontFamily: 'Inter, system-ui, sans-serif' },
      extraCssText: 'border-radius:10px;box-shadow:0 12px 28px -8px rgba(15,23,42,0.22);',
    }, extra);
  }

  function _ensureChart(store, key, elId) {
    const el = document.getElementById(elId);
    if (!el || typeof echarts === 'undefined') return null;
    if (store[key] && !store[key].isDisposed()) {
      return store[key];
    }
    const ch = echarts.init(el);
    store[key] = ch;
    return ch;
  }

  function _resizeAll(store) {
    Object.values(store).forEach(ch => {
      if (ch && !ch.isDisposed()) {
        try { ch.resize(); } catch (_) {}
      }
    });
  }

  window.addEventListener('resize', () => {
    if (_ocDashOpen) _resizeAll(_chartsOC);
    if (_trDashOpen) _resizeAll(_chartsTR);
  });

  function _shortName(full, maxLen = 22) {
    const s = String(full || '').trim();
    if (s.length <= maxLen) return s;
    const parts = s.split(',');
    if (parts.length > 1) {
      const ap = parts[0].trim().split(' ')[0];
      const nm = parts[1].trim().split(' ')[0];
      return `${ap}, ${nm}`.slice(0, maxLen);
    }
    return s.slice(0, maxLen - 1) + '…';
  }

  function _authHeaders() {
    const t = localStorage.getItem('tc_auth_token') || '';
    return t ? { Authorization: `Bearer ${t}` } : {};
  }

  // =========================================================================
  // DASHBOARD 1: OC E IMPORTACIONES / REQUISICIONES (RQ -> OC)
  // =========================================================================
  function _asegurarPanelDashOC() {
    const host = document.getElementById('panel-ordenes-compra');
    if (!host) return null;
    let dash = document.getElementById('oc-dash-panel');
    if (dash) return dash;

    dash = document.createElement('div');
    dash.id = 'oc-dash-panel';
    dash.className = 'hidden bi-dash-root';
    dash.innerHTML = `
      <div class="bi-filter-bar">
        <div class="bi-filter-group">
          <span class="bi-flbl">Ventana</span>
          <select id="ocd-dias" class="bi-sel">
            <option value="90">Últimos 90d</option>
            <option value="180">Últimos 6m</option>
            <option value="365" selected>Último año (365d)</option>
            <option value="730">Histórico 2 años</option>
          </select>
          <select id="ocd-mes" class="bi-sel" style="border-color:#0284c7;background:#f0f9ff;color:#0c4a6e" title="Filtrar KPIs, tablas y gráficos por mes sin recortar la gráfica histórica">
            <option value="">Mes: Todos</option>
          </select>
          <select id="ocd-flujo" class="bi-sel">
            <option value="todos">Flujo: Todos</option>
            <option value="importacion">Importación (FOR)</option>
            <option value="local">Compra Local</option>
          </select>
          <select id="ocd-area" class="bi-sel"><option value="">Área: Todas</option></select>
          <select id="ocd-uneg" class="bi-sel"><option value="">Sede: Todas</option></select>
          <select id="ocd-creador" class="bi-sel"><option value="">Vendedor / Creador: Todos</option></select>
          <select id="ocd-prio" class="bi-sel">
            <option value="">Prioridad: Todas</option>
            <option value="3">Muy Urgente</option>
            <option value="2">Urgente</option>
            <option value="1">Normal</option>
          </select>
          <label class="bi-chk"><input type="checkbox" id="ocd-rep" checked /><span>Solo Repuestos</span></label>
        </div>
        <div class="bi-filter-group">
          <span id="ocd-active-chip" class="hidden bi-active-chip"></span>
          <span id="ocd-lat" class="bi-lat"></span>
          <button type="button" id="ocd-reset" class="bi-btn-soft">Limpiar</button>
          <button type="button" id="ocd-refresh" class="bi-btn-pri">Actualizar</button>
        </div>
      </div>

      <div id="ocd-insights" class="bi-insight-strip"></div>

      <div class="bi-kpi-grid">
        <div class="oc-kpi-card oc-kpi-slate"><p class="bi-klbl">Total RQs Emitidas</p><p id="ocd-k-tot" class="bi-kval">-</p><p id="ocd-k-tot-s" class="bi-ksub">-</p></div>
        <div class="oc-kpi-card oc-kpi-emerald"><p class="bi-klbl">Conversión RQ → OC</p><p id="ocd-k-conv" class="bi-kval">-</p><p id="ocd-k-conv-s" class="bi-ksub">-</p></div>
        <div class="oc-kpi-card oc-kpi-indigo"><p class="bi-klbl">Lead Time Aprob → OC</p><p id="ocd-k-lt" class="bi-kval">-</p><p id="ocd-k-lt-s" class="bi-ksub">-</p></div>
        <div class="oc-kpi-card oc-kpi-amber"><p class="bi-klbl">RQs Urgentes / Muy Urg.</p><p id="ocd-k-urg" class="bi-kval">-</p><p id="ocd-k-urg-s" class="bi-ksub">-</p></div>
        <div class="oc-kpi-card oc-kpi-rose"><p class="bi-klbl">OCs Vencidas / Sin OC &gt;3d</p><p id="ocd-k-venc" class="bi-kval">-</p><p id="ocd-k-venc-s" class="bi-ksub">-</p></div>
        <div id="ocd-k-card-usd" class="oc-kpi-card oc-kpi-teal"><p class="bi-klbl">Inversión Total USD</p><p id="ocd-k-usd" class="bi-kval">-</p><p id="ocd-k-usd-s" class="bi-ksub">-</p></div>
      </div>

      <div class="bi-grid-2">
        <div class="bi-dash-card bi-span-8">
          <div class="bi-card-head">
            <div><h3>Evolución Histórica Mensual: Importación (FOR) vs Compra Local</h3><p>Barras apiladas por volumen de RQs + línea de % conversión a OC</p></div>
          </div>
          <div id="ocd-ch-mes" class="bi-chart-box"></div>
        </div>
        <div class="bi-dash-card bi-span-4">
          <div class="bi-card-head">
            <div><h3>Embudo de Status (Spring ERP)</h3><p>Distribución actual de todas las requisiciones</p></div>
          </div>
          <div id="ocd-ch-est" class="bi-chart-box"></div>
        </div>

        <div class="bi-dash-card bi-span-7">
          <div class="bi-card-head">
            <div><h3>Top 12 Vendedores / Creadores de RQ</h3><p>Clic en una barra para filtrar todo el dashboard por esa persona</p></div>
          </div>
          <div id="ocd-ch-cre" class="bi-chart-box bi-chart-tall"></div>
        </div>
        <div class="bi-dash-card bi-span-5">
          <div class="bi-card-head">
            <div><h3>Participación por Área Solicitante</h3><p>Clic en un sector para filtrar por área</p></div>
          </div>
          <div id="ocd-ch-area" class="bi-chart-box bi-chart-tall"></div>
        </div>

        <div class="bi-dash-card bi-span-6">
          <div class="bi-card-head">
            <div><h3>¿Qué Sede pide más? (Unidad de Negocio)</h3><p>FOR vs Compra Local · Clic en una barra para filtrar por sede</p></div>
          </div>
          <div id="ocd-ch-sede" class="bi-chart-box"></div>
        </div>
        <div class="bi-dash-card bi-span-6">
          <div class="bi-card-head">
            <div><h3>Importaciones FOR por Modalidad: Marítimo vs Aéreo Consol. vs DHL</h3><p>Según prioridad (Normal=Marítimo ~3m · Urgente=Aéreo Consol. · Muy Urgente=DHL) · Aduanas aparte</p></div>
          </div>
          <div id="ocd-ch-modfor" class="bi-chart-box"></div>
        </div>

        <div class="bi-dash-card bi-span-6">
          <div class="bi-card-head">
            <div><h3>Prioridad por Área (¿Quién pide más de emergencia?)</h3><p>Normal vs Urgente vs Muy Urgente</p></div>
          </div>
          <div id="ocd-ch-prio" class="bi-chart-box"></div>
        </div>
        <div class="bi-dash-card bi-span-6">
          <div class="bi-card-head">
            <div><h3>Carga y Lead Time por Área Compradora</h3><p>RQs atendidas (barras) vs días promedio Aprob → OC (línea)</p></div>
          </div>
          <div id="ocd-ch-comp" class="bi-chart-box"></div>
        </div>

        <div class="bi-dash-card bi-span-12">
          <div class="bi-tbl-toolbar">
            <div>
              <h3 style="font-size:13px;font-weight:800;margin:0">Tabla Ejecutiva por Asesor / Solicitante (FOR: Marítimo · Aéreo Consolidado · DHL)</h3>
              <p style="font-size:10.5px;color:#64748b;margin:2px 0 0">Filtra arriba por <b>Área (Mostrador / Taller / …)</b> o <b>Sede</b> para ver quién pide qué cantidad y cuánto valoriza. Clic en una fila para filtrar todo el dashboard.</p>
            </div>
            <div style="display:flex;flex-wrap:wrap;align-items:center;gap:6px">
              <input type="search" id="ocd-tbl-search" class="bi-search" placeholder="Buscar asesor, área o sede..." />
              <button type="button" id="ocd-tbl-csv" class="bi-btn-soft">Exportar CSV</button>
            </div>
          </div>
          <div class="bi-note-aduanas" style="margin-bottom:8px">
            <strong>Regla de Importación (FOR):</strong>
            <span class="bi-badge-mar">Marítimo</span> Normal (~3 meses llegada) &nbsp;·&nbsp;
            <span class="bi-badge-aer">Aéreo Consol.</span> Urgente &nbsp;·&nbsp;
            <span class="bi-badge-dhl">DHL Express</span> Muy Urgente (flete más caro).
            <em>Nota: los montos USD reflejan el valor del repuesto (OC / ref. maestro); aduanas, flete y nacionalización se calculan aparte.</em>
          </div>
          <div class="bi-table-wrap">
            <table class="bi-tbl">
              <thead id="ocd-tbl-head"></thead>
              <tbody id="ocd-tbl-body"></tbody>
              <tfoot id="ocd-tbl-foot"></tfoot>
            </table>
          </div>
        </div>

        <div class="bi-dash-card bi-span-12">
          <div class="bi-tbl-toolbar">
            <div>
              <h3 style="font-size:13px;font-weight:800;margin:0">Top Repuestos (SKUs) Más Importados (FOR) y Comprados Localmente vs Venta Real</h3>
              <p style="font-size:10.5px;color:#64748b;margin:2px 0 0">Incluye desglose <b>Marítimo / Aéreo Consol. / DHL</b> + ventas reales de los últimos 6 meses (sin IGV). Clic en cualquier <b>SKU</b> para ver Stock Multialmacén.</p>
            </div>
            <div style="display:flex;flex-wrap:wrap;align-items:center;gap:6px">
              <button type="button" data-ocs-tab="todos" class="ocs-tab-btn bi-btn-pri">Todos</button>
              <button type="button" data-ocs-tab="for" class="ocs-tab-btn bi-btn-soft">Importación (FOR)</button>
              <button type="button" data-ocs-tab="loc" class="ocs-tab-btn bi-btn-soft">Compra Local</button>
              <button type="button" data-ocs-tab="dhl" class="ocs-tab-btn bi-btn-soft">Más DHL</button>
              <input type="search" id="ocd-sku-search" class="bi-search" placeholder="Buscar SKU, descripción o línea..." />
              <button type="button" id="ocd-sku-csv" class="bi-btn-soft">Exportar CSV</button>
            </div>
          </div>
          <div class="bi-legend-box">
            <strong>¿Cómo leer esta tabla? (Guía rápida):</strong>
            <span><strong>UND. FOR / LOCAL:</strong> unidades compradas en el periodo elegido (Importación vs Compra Local).</span>
            <span><strong>Modalidades FOR:</strong> <span class="bi-badge-mar">Marítimo</span> Normal (~3m) · <span class="bi-badge-aer">Aéreo</span> Urgente · <span class="bi-badge-dhl">DHL</span> Muy Urgente (aduanas aparte).</span>
            <span><strong>26-07 … 26-12:</strong> unidades <em>vendidas reales</em> en mostrador cada mes (sin IGV).</span>
            <span><strong>ROTACIÓN</strong> (compras ÷ venta proyectada en el <em>mismo periodo</em>): <span class="bi-badge-mar">OK ≤1.35x</span> equilibrio sano · <span class="bi-badge-aer">Exceso &gt;1.35x</span> se compra más de lo que sale en mostrador (revisar consumo taller/stock) · <span class="bi-badge-dhl">SIN VENTA</span> 0 facturas en mostrador (uso taller, garantía o proyecto).</span>
          </div>
          <div class="bi-table-wrap">
            <table class="bi-tbl">
              <thead id="ocd-sku-head"></thead>
              <tbody id="ocd-sku-body"></tbody>
            </table>
          </div>
        </div>
      </div>
    `;
    host.appendChild(dash);

    dash.querySelectorAll('.ocs-tab-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        _ocSkuTab = btn.getAttribute('data-ocs-tab') || 'todos';
        dash.querySelectorAll('.ocs-tab-btn').forEach(b => {
          b.className = (b.getAttribute('data-ocs-tab') === _ocSkuTab) ? 'ocs-tab-btn bi-btn-pri' : 'ocs-tab-btn bi-btn-soft';
        });
        _ocSkuSort = _ocSkuTab === 'dhl' ? { col: 'und_dhl', dir: 'desc' } : (_ocSkuTab === 'for' ? { col: 'und_for', dir: 'desc' } : (_ocSkuTab === 'loc' ? { col: 'und_loc', dir: 'desc' } : { col: _ocTblVerCostos ? 'usd' : 'und', dir: 'desc' }));
        _renderTablaSkusOC();
      });
    });
    const inpSkuOc = document.getElementById('ocd-sku-search');
    if (inpSkuOc) {
      inpSkuOc.addEventListener('input', (e) => {
        _ocSkuSearch = String(e.target.value || '').trim().toLowerCase();
        _renderTablaSkusOC();
      });
    }
    const btnSkuOcCsv = document.getElementById('ocd-sku-csv');
    if (btnSkuOcCsv) btnSkuOcCsv.addEventListener('click', _exportarCsvSkusOC);

    const inpTbl = document.getElementById('ocd-tbl-search');
    if (inpTbl) {
      inpTbl.addEventListener('input', (e) => {
        _ocTblSearch = String(e.target.value || '').trim().toLowerCase();
        _renderTablaAsesoresOC();
      });
    }
    const btnCsv = document.getElementById('ocd-tbl-csv');
    if (btnCsv) {
      btnCsv.addEventListener('click', _exportarCsvTablaAsesoresOC);
    }

    const bind = (id, key, isNum = false) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.addEventListener('change', () => {
        _ocDashState[key] = el.type === 'checkbox' ? (el.checked ? 1 : 0) : (isNum ? Number(el.value) : el.value);
        cargarDashOC(false);
      });
    };
    bind('ocd-dias', 'dias', true);
    bind('ocd-mes', 'mes');
    bind('ocd-flujo', 'flujo');
    bind('ocd-area', 'area');
    bind('ocd-uneg', 'uneg');
    bind('ocd-creador', 'creador');
    bind('ocd-prio', 'prio');
    bind('ocd-rep', 'solo_rep');

    document.getElementById('ocd-refresh').addEventListener('click', () => cargarDashOC(true));
    document.getElementById('ocd-reset').addEventListener('click', () => {
      _ocDashState = { dias: 365, solo_rep: 1, flujo: 'todos', area: '', uneg: '', creador: '', prio: '', mes: '' };
      document.getElementById('ocd-dias').value = '365';
      document.getElementById('ocd-mes').value = '';
      document.getElementById('ocd-flujo').value = 'todos';
      document.getElementById('ocd-area').value = '';
      document.getElementById('ocd-uneg').value = '';
      document.getElementById('ocd-creador').value = '';
      document.getElementById('ocd-prio').value = '';
      document.getElementById('ocd-rep').checked = true;
      cargarDashOC(false);
    });
    return dash;
  }

  async function cargarDashOC(forzar = false) {
    _asegurarPanelDashOC();
    const lat = document.getElementById('ocd-lat');
    if (lat) lat.textContent = forzar ? 'Consultando Spring ERP...' : 'Actualizando...';

    const p = new URLSearchParams({
      dias_ventana: String(_ocDashState.dias),
      solo_repuestos: String(_ocDashState.solo_rep),
      flujo: _ocDashState.flujo,
      area: _ocDashState.area,
      unidad_negocio: _ocDashState.uneg,
      creador_rq: _ocDashState.creador,
      prioridad: _ocDashState.prio,
      mes: _ocDashState.mes,
    });
    if (forzar) p.set('forzar', '1');

    try {
      const res = await fetch('/api/ordenes-compra/dashboard-analitico?' + p.toString(), { headers: _authHeaders() });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      _renderDashOC(data);
    } catch (err) {
      if (lat) lat.textContent = `Error: ${err.message || err}`;
    }
  }

  function _renderDashOC(data) {
    const tc = _themeColors();
    const k = data.kpis || {};
    const vc = Boolean(data.ver_costos);
    const setT = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
    setT('ocd-lat', `${data.latency_ms || 0} ms`);

    // Poblar filtros
    const fA = document.getElementById('ocd-area');
    if (fA) {
      fA.innerHTML = '<option value="">Área: Todas</option>' + (data.filtros?.areas || []).map(a => `<option value="${_esc(a)}">${_esc(a)}</option>`).join('');
      fA.value = _ocDashState.area;
    }
    const fU = document.getElementById('ocd-uneg');
    if (fU) {
      fU.innerHTML = '<option value="">Sede: Todas</option>' + (data.filtros?.unidades || []).map(u => `<option value="${_esc(u.codigo)}">${_esc(u.codigo)} (${u.cnt})</option>`).join('');
      fU.value = _ocDashState.uneg;
    }
    const fC = document.getElementById('ocd-creador');
    if (fC) {
      fC.innerHTML = '<option value="">Vendedor / Creador: Todos</option>' + (data.filtros?.creadores || []).map(c => `<option value="${_esc(c.nombre)}">${_esc(c.nombre)} (${c.cnt})</option>`).join('');
      fC.value = _ocDashState.creador;
    }

    const fM = document.getElementById('ocd-mes');
    if (fM) {
      fM.innerHTML = '<option value="">Mes: Todos (Año completo)</option>' + (data.filtros?.meses || []).map(m => `<option value="${_esc(m.mes)}">${_esc(m.mes)} (${m.cnt})</option>`).join('');
      fM.value = _ocDashState.mes;
    }

    const chip = document.getElementById('ocd-active-chip');
    if (chip) {
      const tags = [_ocDashState.mes ? `Mes ${_ocDashState.mes}` : '', _ocDashState.area, _ocDashState.uneg, _ocDashState.creador ? _shortName(_ocDashState.creador, 24) : ''].filter(Boolean);
      if (tags.length) {
        chip.classList.remove('hidden');
        chip.textContent = `Filtro: ${tags.join(' · ')}`;
      } else chip.classList.add('hidden');
    }

    // KPIs
    setT('ocd-k-tot', _fmtN(k.total_rq));
    setT('ocd-k-tot-s', `FOR: ${_fmtN(k.rq_for)} · Local: ${_fmtN(k.rq_loc)}`);
    setT('ocd-k-conv', `${k.conv_pct || 0}%`);
    setT('ocd-k-conv-s', `${_fmtN(k.rq_con_oc)} con OC · ${_fmtN(k.rq_sin_oc_apr)} aprob. sin OC`);
    setT('ocd-k-lt', `${k.lead_prom || 0}d`);
    setT('ocd-k-lt-s', `Mediana: ${k.lead_med || 0}d · SLA ≤3d: ${k.sla_3d_pct || 0}%`);
    setT('ocd-k-urg', `${k.urgentes_pct || 0}%`);
    setT('ocd-k-urg-s', `${_fmtN(k.muy_urg_cnt)} Muy Urg. · ${_fmtN(k.urgentes_cnt)} total`);
    setT('ocd-k-venc', _fmtN(k.ocs_vencidas));
    setT('ocd-k-venc-s', `${_fmtN(k.rq_sin_oc_3d)} aprob. sin OC (>3d)`);
    const cardUsd = document.getElementById('ocd-k-card-usd');
    if (cardUsd) {
      if (vc) {
        cardUsd.classList.remove('hidden');
        setT('ocd-k-usd', _fmtUsd(k.valor_total_usd));
        setT('ocd-k-usd-s', `FOR ${_fmtUsd(k.valor_for_usd)} · Loc ${_fmtUsd(k.valor_loc_usd)}`);
      } else cardUsd.classList.add('hidden');
    }

    // Insights
    const insBox = document.getElementById('ocd-insights');
    if (insBox) {
      insBox.innerHTML = (data.insights || []).map(txt => `<div class="bi-insight-pill">${txt}</div>`).join('');
    }

    // 1. Serie Mensual Combo
    const cMes = _ensureChart(_chartsOC, 'mes', 'ocd-ch-mes');
    if (cMes) {
      const sm = data.serie_mensual || [];
      cMes.setOption({
        tooltip: _baseTooltip({
          formatter: params => {
            if (!params.length) return '';
            const idx = params[0].dataIndex;
            const row = sm[idx] || {};
            let h = `<div style="font-weight:800;margin-bottom:5px">${row.mes}</div>`;
            h += `<div><span style="color:#6366f1">●</span> Importación (FOR): <b>${_fmtN(row.for_cnt)}</b></div>`;
            h += `<div><span style="color:#0d9488">●</span> Compra Local: <b>${_fmtN(row.loc_cnt)}</b></div>`;
            h += `<div><span style="color:#10b981">●</span> Conversión a OC: <b>${row.conv_pct}%</b></div>`;
            if (vc && row.usd != null) h += `<div style="margin-top:4px;border-top:1px solid ${tc.ttBorder};padding-top:4px">Valor: <b>${_fmtUsd(row.usd)}</b></div>`;
            return h;
          }
        }),
        legend: { top: 0, textStyle: { color: tc.text, fontSize: 11 } },
        grid: { left: 44, right: 44, top: 34, bottom: sm.length > 12 ? 48 : 28 },
        dataZoom: sm.length > 12 ? [{ type: 'slider', height: 16, bottom: 4 }] : [],
        xAxis: { type: 'category', data: sm.map(x => x.mes), axisLabel: { color: tc.muted, fontSize: 10.5 }, axisLine: { lineStyle: { color: tc.grid } } },
        yAxis: [
          { type: 'value', name: 'RQs', nameTextStyle: { color: tc.muted, fontSize: 10 }, splitLine: { lineStyle: { color: tc.grid, type: 'dashed' } }, axisLabel: { color: tc.muted, fontSize: 10.5 } },
          { type: 'value', name: '% OC', max: 100, nameTextStyle: { color: tc.muted, fontSize: 10 }, splitLine: { show: false }, axisLabel: { color: tc.muted, fontSize: 10.5, formatter: '{value}%' } },
        ],
        series: [
          {
            name: 'Compra Local', type: 'bar', stack: 'rq', barMaxWidth: 34,
            data: sm.map(x => ({ value: x.loc_cnt, itemStyle: { color: '#0d9488', opacity: (!_ocDashState.mes || x.mes === _ocDashState.mes) ? 1 : 0.28 } })),
          },
          {
            name: 'Importación (FOR)', type: 'bar', stack: 'rq', barMaxWidth: 34,
            data: sm.map(x => ({ value: x.for_cnt, itemStyle: { color: '#6366f1', opacity: (!_ocDashState.mes || x.mes === _ocDashState.mes) ? 1 : 0.28, borderRadius: [5, 5, 0, 0] } })),
          },
          { name: '% Conversión OC', type: 'line', yAxisIndex: 1, smooth: true, symbolSize: 7, data: sm.map(x => x.conv_pct), lineStyle: { width: 2.5, color: '#10b981' }, itemStyle: { color: '#10b981' } },
        ],
      }, true);
    }

    // 2. Embudo de Status Spring ERP
    const cEst = _ensureChart(_chartsOC, 'est', 'ocd-ch-est');
    if (cEst) {
      const es = data.estados || [];
      const estCols = { PR: '#64748b', RV: '#0ea5e9', AP: '#6366f1', CO: '#10b981', CE: '#0d9488', RE: '#f43f5e', AN: '#94a3b8' };
      cEst.setOption({
        tooltip: _baseTooltip({
          trigger: 'item',
          formatter: p => {
            const r = es[p.dataIndex] || {};
            return `<div style="font-weight:800;margin-bottom:3px">${r.nombre}</div><div>RQs: <b>${_fmtN(r.cnt)}</b> (${r.pct}%)</div>${vc && r.usd != null ? `<div>Valor: <b>${_fmtUsd(r.usd)}</b></div>` : ''}`;
          }
        }),
        grid: { left: 100, right: 48, top: 14, bottom: 18 },
        xAxis: { type: 'value', show: false },
        yAxis: { type: 'category', inverse: true, data: es.map(x => x.nombre), axisLabel: { color: tc.text, fontSize: 11, fontWeight: 600 }, axisLine: { show: false }, axisTick: { show: false } },
        series: [{
          type: 'bar',
          barMaxWidth: 24,
          data: es.map(x => ({ value: x.cnt, itemStyle: { color: estCols[x.codigo] || '#0284c7', borderRadius: [0, 6, 6, 0] } })),
          label: { show: true, position: 'right', color: tc.text, fontSize: 10.5, fontWeight: 700, formatter: p => `${_fmtN(p.value)} (${(es[p.dataIndex] || {}).pct}%)` },
        }],
      }, true);
    }

    // 3. Top 12 Vendedores / Creadores RQ (click-to-filter)
    const cCre = _ensureChart(_chartsOC, 'cre', 'ocd-ch-cre');
    if (cCre) {
      const cr = (data.top_creadores || []).slice().reverse();
      cCre.setOption({
        tooltip: _baseTooltip({
          trigger: 'axis',
          axisPointer: { type: 'shadow' },
          formatter: params => {
            const r = cr[params[0].dataIndex] || {};
            return `<div style="font-weight:800;margin-bottom:4px">${_esc(r.nombre)}</div>
              <div>Total RQs: <b>${_fmtN(r.total)}</b> (FOR: <b>${r.for_cnt}</b> · Local: <b>${r.loc_cnt}</b>)</div>
              <div>Conversión OC: <b>${r.conv_pct}%</b> · Urgentes: <b>${r.urg_pct}%</b></div>
              <div>Lead Time Apr→OC: <b>${r.lead_prom}d</b></div>
              ${vc && r.usd != null ? `<div>Valor: <b>${_fmtUsd(r.usd)}</b></div>` : ''}
              <div style="font-size:10px;color:#0284c7;margin-top:4px">Clic para filtrar por esta persona</div>`;
          }
        }),
        legend: { top: 0, textStyle: { color: tc.text, fontSize: 11 } },
        grid: { left: 138, right: 42, top: 28, bottom: 18 },
        xAxis: { type: 'value', splitLine: { lineStyle: { color: tc.grid, type: 'dashed' } }, axisLabel: { color: tc.muted, fontSize: 10.5 } },
        yAxis: { type: 'category', data: cr.map(x => _shortName(x.nombre, 20)), axisLabel: { color: tc.text, fontSize: 10.5, fontWeight: 600 }, axisLine: { show: false }, axisTick: { show: false } },
        series: [
          { name: 'Compra Local', type: 'bar', stack: 'c', data: cr.map(x => x.loc_cnt), itemStyle: { color: '#0d9488' }, barMaxWidth: 20 },
          { name: 'Importación (FOR)', type: 'bar', stack: 'c', data: cr.map(x => x.for_cnt), itemStyle: { color: '#6366f1', borderRadius: [0, 5, 5, 0] }, barMaxWidth: 20, label: { show: true, position: 'right', color: tc.text, fontSize: 10, fontWeight: 700, formatter: p => _fmtN((cr[p.dataIndex] || {}).total) } },
        ],
      }, true);
      cCre.off('click');
      cCre.on('click', p => {
        const nom = (cr[p.dataIndex] || {}).nombre || '';
        _ocDashState.creador = (_ocDashState.creador === nom) ? '' : nom;
        cargarDashOC(false);
      });
    }

    // 4. Participacion por Area Solicitante (Donut)
    const cArea = _ensureChart(_chartsOC, 'area', 'ocd-ch-area');
    if (cArea) {
      const ar = data.areas || [];
      const palette = ['#0284c7', '#6366f1', '#0d9488', '#f59e0b', '#f43f5e', '#8b5cf6', '#64748b'];
      cArea.setOption({
        tooltip: _baseTooltip({
          trigger: 'item',
          formatter: p => {
            const r = ar[p.dataIndex] || {};
            return `<div style="font-weight:800;margin-bottom:4px">${_esc(r.area)}</div>
              <div>RQs: <b>${_fmtN(r.total)}</b> (${p.percent}%)</div>
              <div>FOR: <b>${r.for_cnt}</b> · Local: <b>${r.loc_cnt}</b></div>
              ${vc && r.usd != null ? `<div>Valor: <b>${_fmtUsd(r.usd)}</b></div>` : ''}
              <div style="font-size:10px;color:#0284c7;margin-top:4px">Clic para filtrar por área</div>`;
          }
        }),
        legend: { bottom: 0, type: 'scroll', textStyle: { color: tc.text, fontSize: 10.5 } },
        series: [{
          name: 'Área',
          type: 'pie',
          radius: ['46%', '72%'],
          center: ['50%', '44%'],
          itemStyle: { borderRadius: 6, borderColor: _isDark() ? '#0f172a' : '#ffffff', borderWidth: 2 },
          label: { show: true, formatter: '{b}\n{d}%', fontSize: 10, color: tc.text },
          data: ar.map((x, i) => ({ value: x.total, name: x.area, itemStyle: { color: palette[i % palette.length] } })),
        }],
      }, true);
      cArea.off('click');
      cArea.on('click', p => {
        const nom = (ar[p.dataIndex] || {}).area || '';
        _ocDashState.area = (_ocDashState.area === nom) ? '' : nom;
        cargarDashOC(false);
      });
    }

    // 5. Prioridad por Area
    const cPrio = _ensureChart(_chartsOC, 'prio', 'ocd-ch-prio');
    if (cPrio) {
      const ar = (data.areas || []).slice(0, 8);
      cPrio.setOption({
        tooltip: _baseTooltip({ axisPointer: { type: 'shadow' } }),
        legend: { top: 0, textStyle: { color: tc.text, fontSize: 11 } },
        grid: { left: 42, right: 16, top: 32, bottom: 38 },
        xAxis: { type: 'category', data: ar.map(x => x.area.replace('REPUESTOS ', 'REP. ')), axisLabel: { color: tc.muted, fontSize: 10, rotate: 14 }, axisLine: { lineStyle: { color: tc.grid } } },
        yAxis: { type: 'value', splitLine: { lineStyle: { color: tc.grid, type: 'dashed' } }, axisLabel: { color: tc.muted, fontSize: 10 } },
        series: [
          { name: 'Normal', type: 'bar', stack: 'p', data: ar.map(x => x.normal), itemStyle: { color: '#94a3b8' }, barMaxWidth: 32 },
          { name: 'Urgente', type: 'bar', stack: 'p', data: ar.map(x => x.urgente), itemStyle: { color: '#f59e0b' }, barMaxWidth: 32 },
          { name: 'Muy Urgente', type: 'bar', stack: 'p', data: ar.map(x => x.muy_urg), itemStyle: { color: '#f43f5e', borderRadius: [5, 5, 0, 0] }, barMaxWidth: 32 },
        ],
      }, true);
    }

    // 6. Carga y Lead Time por Area Compradora
    const cComp = _ensureChart(_chartsOC, 'comp', 'ocd-ch-comp');
    if (cComp) {
      const cp = data.compradores || [];
      cComp.setOption({
        tooltip: _baseTooltip({
          formatter: params => {
            const r = cp[params[0].dataIndex] || {};
            return `<div style="font-weight:800;margin-bottom:4px">${_esc(r.area)}</div>
              <div>RQs asignadas: <b>${_fmtN(r.total)}</b> (Con OC: <b>${_fmtN(r.con_oc)}</b>)</div>
              <div>Vencidas: <b style="color:#e11d48">${_fmtN(r.vencidas)}</b></div>
              <div>Lead Time Apr→OC: <b>${r.lead_prom} días</b></div>
              ${vc && r.usd != null ? `<div>Valor: <b>${_fmtUsd(r.usd)}</b></div>` : ''}`;
          }
        }),
        legend: { top: 0, textStyle: { color: tc.text, fontSize: 11 } },
        grid: { left: 68, right: 48, top: 34, bottom: 68, containLabel: false },
        xAxis: { type: 'category', data: cp.map(x => _shortName(x.area, 16)), axisLabel: { color: tc.muted, fontSize: 9.8, rotate: 24, interval: 0 }, axisLine: { lineStyle: { color: tc.grid } } },
        yAxis: [
          { type: 'value', name: 'RQs', splitLine: { lineStyle: { color: tc.grid, type: 'dashed' } }, axisLabel: { color: tc.muted, fontSize: 10 } },
          { type: 'value', name: 'Días', splitLine: { show: false }, axisLabel: { color: tc.muted, fontSize: 10, formatter: '{value}d' } },
        ],
        series: [
          { name: 'RQs Atendidas', type: 'bar', data: cp.map(x => x.total), itemStyle: { color: '#38bdf8', borderRadius: [5, 5, 0, 0] }, barMaxWidth: 28 },
          { name: 'Días Prom. Apr→OC', type: 'line', yAxisIndex: 1, smooth: true, symbolSize: 8, data: cp.map(x => x.lead_prom), lineStyle: { width: 2.5, color: '#e11d48' }, itemStyle: { color: '#e11d48' } },
        ],
      }, true);
    }

    // 7. Que Sede pide mas (Unidad de Negocio)
    const cSede = _ensureChart(_chartsOC, 'sede', 'ocd-ch-sede');
    if (cSede) {
      const sd = (data.sedes || []).slice(0, 10);
      cSede.setOption({
        tooltip: _baseTooltip({
          axisPointer: { type: 'shadow' },
          formatter: params => {
            const r = sd[params[0].dataIndex] || {};
            return `<div style="font-weight:800;margin-bottom:4px">Sede: ${_esc(r.sede)}</div>
              <div>Total RQs: <b>${_fmtN(r.total)}</b> (FOR: <b>${r.for_cnt}</b> · Local: <b>${r.loc_cnt}</b>)</div>
              <div>FOR: <span style="color:#0369a1">Mar ${r.mar_cnt}</span> · <span style="color:#b45309">Aér ${r.aer_cnt}</span> · <span style="color:#be123c">DHL ${r.dhl_cnt}</span></div>
              <div>Unidades: <b>${_fmtN(Math.round(r.und || 0))}</b> · Urgentes: <b>${r.urg_pct}%</b></div>
              ${vc && r.usd != null ? `<div>Valor repuesto: <b>${_fmtUsd(r.usd)}</b></div>` : ''}
              <div style="font-size:10px;color:#0284c7;margin-top:4px">Clic para filtrar por esta sede</div>`;
          }
        }),
        legend: { top: 0, textStyle: { color: tc.text, fontSize: 11 } },
        grid: { left: 48, right: 20, top: 32, bottom: 42 },
        xAxis: { type: 'category', data: sd.map(x => x.sede), axisLabel: { color: tc.text, fontSize: 10, fontWeight: 700, rotate: sd.length > 7 ? 16 : 0 }, axisLine: { lineStyle: { color: tc.grid } } },
        yAxis: { type: 'value', splitLine: { lineStyle: { color: tc.grid, type: 'dashed' } }, axisLabel: { color: tc.muted, fontSize: 10 } },
        series: [
          { name: 'Compra Local', type: 'bar', stack: 'sd', data: sd.map(x => x.loc_cnt), itemStyle: { color: '#0d9488' }, barMaxWidth: 36 },
          { name: 'Importación (FOR)', type: 'bar', stack: 'sd', data: sd.map(x => x.for_cnt), itemStyle: { color: '#6366f1', borderRadius: [5, 5, 0, 0] }, barMaxWidth: 36, label: { show: true, position: 'top', color: tc.text, fontSize: 10, fontWeight: 700, formatter: p => _fmtN((sd[p.dataIndex] || {}).total) } },
        ],
      }, true);
      cSede.off('click');
      cSede.on('click', p => {
        const s = (sd[p.dataIndex] || {}).sede || '';
        _ocDashState.uneg = (_ocDashState.uneg === s) ? '' : s;
        cargarDashOC(false);
      });
    }

    // 8. Importaciones FOR por Modalidad (Marítimo / Aéreo Consolidado / DHL)
    const cMod = _ensureChart(_chartsOC, 'modfor', 'ocd-ch-modfor');
    if (cMod) {
      const mf = data.modalidades_for || [];
      const mfCols = { MARITIMO: '#0284c7', AEREO: '#f59e0b', DHL: '#e11d48' };
      cMod.setOption({
        tooltip: _baseTooltip({
          axisPointer: { type: 'shadow' },
          formatter: params => {
            const r = mf[params[0].dataIndex] || {};
            return `<div style="font-weight:800;margin-bottom:4px">${_esc(r.nombre)}</div>
              <div>RQs FOR: <b>${_fmtN(r.cnt)}</b> (${r.pct_cnt}% del FOR)</div>
              <div>Unidades: <b>${_fmtN(Math.round(r.und || 0))}</b></div>
              ${vc && r.usd != null ? `<div>Valor repuesto: <b>${_fmtUsd(r.usd)}</b> (${r.pct_usd}% del FOR)</div><div style="font-size:10px;color:#64748b">Aduanas y nacionalización aparte</div>` : ''}
              <div style="margin-top:4px;font-size:10.5px;border-top:1px solid ${tc.ttBorder};padding-top:3px">Vía real en Spring OC → Mar: <b>${r.via_m}</b> · Aér: <b>${r.via_a}</b> · Courier: <b>${r.via_c}</b></div>`;
          }
        }),
        legend: { top: 0, textStyle: { color: tc.text, fontSize: 11 } },
        grid: { left: 48, right: vc ? 62 : 20, top: 34, bottom: 32 },
        xAxis: { type: 'category', data: mf.map(x => x.codigo === 'MARITIMO' ? 'Marítimo\n(Normal · ~3m)' : (x.codigo === 'AEREO' ? 'Aéreo Consol.\n(Urgente)' : 'DHL Express\n(Muy Urgente)')), axisLabel: { color: tc.text, fontSize: 10.5, fontWeight: 700 }, axisLine: { lineStyle: { color: tc.grid } } },
        yAxis: [
          { type: 'value', name: 'RQs', splitLine: { lineStyle: { color: tc.grid, type: 'dashed' } }, axisLabel: { color: tc.muted, fontSize: 10 } },
          ...(vc ? [{ type: 'value', name: 'USD', splitLine: { show: false }, axisLabel: { color: tc.muted, fontSize: 9.8, formatter: v => '$' + (v >= 1e6 ? (v / 1e6).toFixed(1) + 'M' : (v / 1e3).toFixed(0) + 'k') } }] : []),
        ],
        series: [
          {
            name: 'Cantidad RQs',
            type: 'bar',
            barMaxWidth: 46,
            data: mf.map(x => ({ value: x.cnt, itemStyle: { color: mfCols[x.codigo] || '#0284c7', borderRadius: [6, 6, 0, 0] } })),
            label: { show: true, position: 'top', color: tc.text, fontSize: 10.5, fontWeight: 700, formatter: p => `${_fmtN(p.value)} (${(mf[p.dataIndex] || {}).pct_cnt}%)` },
          },
          ...(vc ? [{
            name: 'Valor Repuesto USD',
            type: 'line',
            yAxisIndex: 1,
            symbolSize: 10,
            lineStyle: { width: 2.5, color: '#0f172a' },
            itemStyle: { color: '#0f172a' },
            data: mf.map(x => x.usd || 0),
          }] : []),
        ],
      }, true);
    }

    // 9. Tabla Ejecutiva de Asesores / Solicitantes
    _ocTblRows = data.tabla_asesores || [];
    _ocTblVerCostos = vc;
    _renderTablaAsesoresOC();

    // 10. Top Repuestos (SKUs) mas Importados / Comprados vs Venta Real
    _ocSkuRows = data.top_skus_oc || [];
    _ocSkuMeses = data.meses_venta_hdr || [];
    if (!vc && _ocSkuSort.col === 'usd') _ocSkuSort = { col: 'und', dir: 'desc' };
    _renderTablaSkusOC();
  }

  function _renderTablaSkusOC() {
    const thead = document.getElementById('ocd-sku-head');
    const tbody = document.getElementById('ocd-sku-body');
    if (!thead || !tbody) return;
    const vc = _ocTblVerCostos;

    const cols = [
      ['#', '', 'center'],
      ['SKU', 'sku', 'left'],
      ['Descripción', 'descripcion', 'left'],
      ['Línea', 'linea', 'left'],
      ['OCs', 'ocs', 'right'],
      ['Und. FOR', 'und_for', 'right'],
      ['Und. Local', 'und_loc', 'right'],
      ['Marít.', 'und_mar', 'right'],
      ['Aéreo', 'und_aer', 'right'],
      ['DHL', 'und_dhl', 'right'],
      ...(vc ? [['Compra USD', 'usd', 'right'], ['P.Unit', 'pu_prom', 'right']] : []),
      ..._ocSkuMeses.map((m, mi) => [m.slice(2), `m_${mi}`, 'right']),
      ['Vend. 6m', 'vend_6m_und', 'right'],
      ['Prom./Mes', 'vend_prom_mes', 'right'],
      ['Rotación', 'ratio_compra_venta', 'center'],
    ];

    thead.innerHTML = '<tr>' + cols.map(([lbl, key, al]) => {
      const ico = key && _ocSkuSort.col === key ? (_ocSkuSort.dir === 'asc' ? ' ▲' : ' ▼') : '';
      return `<th ${key ? `data-ocsk-sort="${key}"` : ''} style="text-align:${al}">${lbl}${ico}</th>`;
    }).join('') + '</tr>';
    thead.querySelectorAll('[data-ocsk-sort]').forEach(th => {
      th.addEventListener('click', () => {
        const k = th.getAttribute('data-ocsk-sort');
        if (_ocSkuSort.col === k) _ocSkuSort.dir = _ocSkuSort.dir === 'asc' ? 'desc' : 'asc';
        else { _ocSkuSort.col = k; _ocSkuSort.dir = 'desc'; }
        _renderTablaSkusOC();
      });
    });

    const filtered = _ocSkuRows.filter(r => {
      if (_ocSkuTab === 'for' && !(r.und_for > 0)) return false;
      if (_ocSkuTab === 'loc' && !(r.und_loc > 0)) return false;
      if (_ocSkuTab === 'dhl' && !(r.und_dhl > 0)) return false;
      if (!_ocSkuSearch) return true;
      return `${r.sku} ${r.descripcion} ${r.linea}`.toLowerCase().includes(_ocSkuSearch);
    });
    const sorted = filtered.slice().sort((a, b) => {
      const k = _ocSkuSort.col;
      const dir = _ocSkuSort.dir === 'asc' ? 1 : -1;
      let va = a[k], vb = b[k];
      if (k.startsWith('m_')) {
        const idx = Number(k.slice(2));
        va = (a.meses_und || [])[idx] || 0;
        vb = (b.meses_und || [])[idx] || 0;
      }
      if (typeof va === 'number' && typeof vb === 'number') return (va - vb) * dir;
      return String(va || '').localeCompare(String(vb || ''), 'es') * dir;
    });

    if (!sorted.length) {
      tbody.innerHTML = `<tr><td colspan="${cols.length}" style="text-align:center;padding:24px;color:#94a3b8">Sin repuestos para este filtro.</td></tr>`;
      return;
    }
    tbody.innerHTML = sorted.map((r, i) => {
      const badge = r.alerta_rotacion === 'SIN_VENTA'
        ? '<span class="bi-badge-dhl">SIN VENTA</span>'
        : (r.alerta_rotacion === 'EXCESO'
          ? `<span class="bi-badge-aer">Exceso (${r.ratio_compra_venta}x)</span>`
          : `<span class="bi-badge-mar">OK (${r.ratio_compra_venta}x)</span>`);
      return `
        <tr>
          <td style="text-align:center;color:#94a3b8;font-weight:700">${i + 1}</td>
          <td><button type="button" data-ocsk-sku="${_esc(r.sku)}" class="ocsk-sku-btn" style="font-family:monospace;font-weight:800;color:#0369a1;background:none;border:none;cursor:pointer;padding:0">${_esc(r.sku)}</button></td>
          <td style="max-width:210px;overflow:hidden;text-overflow:ellipsis" title="${_esc(r.descripcion)}">${_esc(r.descripcion)}</td>
          <td style="font-size:10.5px;color:#64748b">${_esc(r.linea)}</td>
          <td style="text-align:right">${_fmtN(r.ocs)}</td>
          <td style="text-align:right;color:#4338ca;font-weight:700">${r.und_for > 0 ? _fmtN(Math.round(r.und_for)) : '-'}</td>
          <td style="text-align:right;color:#0f766e;font-weight:700">${r.und_loc > 0 ? _fmtN(Math.round(r.und_loc)) : '-'}</td>
          <td style="text-align:right">${r.und_mar > 0 ? `<span class="bi-badge-mar">${_fmtN(Math.round(r.und_mar))}</span>` : '<span style="color:#cbd5e1">-</span>'}</td>
          <td style="text-align:right">${r.und_aer > 0 ? `<span class="bi-badge-aer">${_fmtN(Math.round(r.und_aer))}</span>` : '<span style="color:#cbd5e1">-</span>'}</td>
          <td style="text-align:right">${r.und_dhl > 0 ? `<span class="bi-badge-dhl">${_fmtN(Math.round(r.und_dhl))}</span>` : '<span style="color:#cbd5e1">-</span>'}</td>
          ${vc ? `<td style="text-align:right;font-weight:800;color:#047857">${_fmtUsd(r.usd)}</td><td style="text-align:right;color:#475569">$${Number(r.pu_prom || 0).toFixed(2)}</td>` : ''}
          ${(r.meses_und || []).map(mv => `<td style="text-align:right;color:${mv > 0 ? '#0f172a' : '#cbd5e1'}">${mv > 0 ? _fmtN(Math.round(mv)) : '-'}</td>`).join('')}
          <td style="text-align:right;font-weight:800;color:#4338ca">${_fmtN(Math.round(r.vend_6m_und || 0))}</td>
          <td style="text-align:right;font-weight:700">${_fmtN(r.vend_prom_mes || 0)}</td>
          <td style="text-align:center">${badge}</td>
        </tr>`;
    }).join('');
    tbody.querySelectorAll('.ocsk-sku-btn').forEach(b => {
      b.addEventListener('click', () => {
        const sku = b.getAttribute('data-ocsk-sku');
        if (sku && typeof window.abrirConsultaItem === 'function') window.abrirConsultaItem(sku);
      });
    });
  }

  function _exportarCsvSkusOC() {
    if (!_ocSkuRows.length) return;
    const vc = _ocTblVerCostos;
    const hdr = ['SKU', 'Descripcion', 'Linea', 'OCs', 'Und_Total', 'Und_FOR', 'Und_Local', 'Und_Maritimo', 'Und_Aereo', 'Und_DHL', ...(vc ? ['Compra_USD', 'USD_FOR', 'USD_Local', 'PU_Prom_USD'] : []), ..._ocSkuMeses.map(m => 'Venta_' + m), 'Venta_6m_Und', 'Prom_Mes', 'Rotacion', 'Ultima_Compra'];
    const escCsv = v => `"${String(v == null ? '' : v).replace(/"/g, '""')}"`;
    const lines = [hdr.join(',')].concat(_ocSkuRows.map(r => [
      escCsv(r.sku), escCsv(r.descripcion), escCsv(r.linea), r.ocs, r.und, r.und_for, r.und_loc, r.und_mar, r.und_aer, r.und_dhl,
      ...(vc ? [r.usd, r.usd_for, r.usd_loc, r.pu_prom] : []),
      ...(r.meses_und || []), r.vend_6m_und, r.vend_prom_mes, escCsv(r.alerta_rotacion), escCsv(r.ult_compra)
    ].join(',')));
    const blob = new Blob(['\uFEFF' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `Top_SKUs_Importados_Comprados_OC_${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(url);
  }

  function _renderTablaAsesoresOC() {
    const thead = document.getElementById('ocd-tbl-head');
    const tbody = document.getElementById('ocd-tbl-body');
    const tfoot = document.getElementById('ocd-tbl-foot');
    if (!thead || !tbody || !tfoot) return;
    const vc = _ocTblVerCostos;

    const cols = [
      ['#', '', 'center'],
      ['Asesor / Solicitante', 'nombre', 'left'],
      ['Área Principal', 'area_principal', 'left'],
      ['Sede', 'sede_principal', 'center'],
      ['Total RQs', 'total', 'right'],
      ['% Total', 'pct_total', 'right'],
      ['Local', 'loc_cnt', 'right'],
      ['FOR', 'for_cnt', 'right'],
      ['Marítimo (3m)', 'mar_cnt', 'right'],
      ['Aéreo Consol.', 'aer_cnt', 'right'],
      ['DHL (Urg.)', 'dhl_cnt', 'right'],
      ['Unidades', 'und', 'right'],
      ...(vc ? [['Valorizado USD', 'usd', 'right'], ['USD DHL', 'usd_dhl', 'right']] : []),
      ['% Urg.', 'urg_pct', 'right'],
      ['% Conv. OC', 'conv_pct', 'right'],
      ['Lead Apr→OC', 'lead_prom', 'right'],
    ];

    thead.innerHTML = '<tr>' + cols.map(([lbl, key, al]) => {
      const ico = key && _ocTblSort.col === key ? (_ocTblSort.dir === 'asc' ? ' ▲' : ' ▼') : '';
      return `<th ${key ? `data-oct-sort="${key}"` : ''} style="text-align:${al}">${lbl}${ico}</th>`;
    }).join('') + '</tr>';

    thead.querySelectorAll('[data-oct-sort]').forEach(th => {
      th.addEventListener('click', () => {
        const k = th.getAttribute('data-oct-sort');
        if (_ocTblSort.col === k) _ocTblSort.dir = _ocTblSort.dir === 'asc' ? 'desc' : 'asc';
        else { _ocTblSort.col = k; _ocTblSort.dir = 'desc'; }
        _renderTablaAsesoresOC();
      });
    });

    const filtered = _ocTblRows.filter(r => {
      if (!_ocTblSearch) return true;
      return `${r.nombre} ${r.area_principal} ${r.sede_principal}`.toLowerCase().includes(_ocTblSearch);
    });
    const sorted = filtered.slice().sort((a, b) => {
      const k = _ocTblSort.col;
      const dir = _ocTblSort.dir === 'asc' ? 1 : -1;
      const va = a[k], vb = b[k];
      if (typeof va === 'number' && typeof vb === 'number') return (va - vb) * dir;
      return String(va || '').localeCompare(String(vb || ''), 'es') * dir;
    });

    if (!sorted.length) {
      tbody.innerHTML = `<tr><td colspan="${cols.length}" style="text-align:center;padding:24px;color:#94a3b8">Sin asesores para los filtros actuales.</td></tr>`;
      tfoot.innerHTML = '';
      return;
    }

    tbody.innerHTML = sorted.map((r, i) => `
      <tr data-oct-cr="${_esc(r.nombre)}" title="Clic para filtrar el dashboard por ${_esc(r.nombre)}">
        <td style="text-align:center;color:#94a3b8;font-weight:700">${i + 1}</td>
        <td style="font-weight:700">${_esc(r.nombre)}</td>
        <td><span style="font-size:10.5px;color:#475569;font-weight:600">${_esc(r.area_principal)}</span></td>
        <td style="text-align:center"><span style="font-family:monospace;font-weight:700;font-size:10.5px">${_esc(r.sede_principal)}</span></td>
        <td style="text-align:right;font-weight:800">${_fmtN(r.total)}</td>
        <td style="text-align:right;color:#64748b">${r.pct_total}%</td>
        <td style="text-align:right;color:#0f766e;font-weight:600">${_fmtN(r.loc_cnt)}</td>
        <td style="text-align:right;color:#4338ca;font-weight:700">${_fmtN(r.for_cnt)}</td>
        <td style="text-align:right">${r.mar_cnt > 0 ? `<span class="bi-badge-mar">${_fmtN(r.mar_cnt)}</span>` : '<span style="color:#cbd5e1">-</span>'}</td>
        <td style="text-align:right">${r.aer_cnt > 0 ? `<span class="bi-badge-aer">${_fmtN(r.aer_cnt)}</span>` : '<span style="color:#cbd5e1">-</span>'}</td>
        <td style="text-align:right">${r.dhl_cnt > 0 ? `<span class="bi-badge-dhl">${_fmtN(r.dhl_cnt)}</span>` : '<span style="color:#cbd5e1">-</span>'}</td>
        <td style="text-align:right">${_fmtN(Math.round(r.und || 0))}</td>
        ${vc ? `<td style="text-align:right;font-weight:700;color:#047857">${_fmtUsd(r.usd)}</td><td style="text-align:right;color:#be123c;font-weight:600">${r.usd_dhl > 0 ? _fmtUsd(r.usd_dhl) : '-'}</td>` : ''}
        <td style="text-align:right;color:${r.urg_pct >= 70 ? '#be123c' : (r.urg_pct >= 40 ? '#b45309' : '#475569')};font-weight:700">${r.urg_pct}%</td>
        <td style="text-align:right">${r.conv_pct}%</td>
        <td style="text-align:right">${r.lead_prom}d</td>
      </tr>
    `).join('');

    tbody.querySelectorAll('[data-oct-cr]').forEach(tr => {
      tr.addEventListener('click', () => {
        const nom = tr.getAttribute('data-oct-cr') || '';
        if (nom) _abrirModalDetalleAsesorOC(nom);
      });
    });

    const sum = (k) => sorted.reduce((a, x) => a + Number(x[k] || 0), 0);
    const tTot = sum('total');
    tfoot.innerHTML = `<tr>
      <td></td>
      <td>TOTAL (${sorted.length} asesores)</td>
      <td></td><td></td>
      <td style="text-align:right">${_fmtN(tTot)}</td>
      <td style="text-align:right">100%</td>
      <td style="text-align:right">${_fmtN(sum('loc_cnt'))}</td>
      <td style="text-align:right">${_fmtN(sum('for_cnt'))}</td>
      <td style="text-align:right">${_fmtN(sum('mar_cnt'))}</td>
      <td style="text-align:right">${_fmtN(sum('aer_cnt'))}</td>
      <td style="text-align:right">${_fmtN(sum('dhl_cnt'))}</td>
      <td style="text-align:right">${_fmtN(Math.round(sum('und')))}</td>
      ${vc ? `<td style="text-align:right">${_fmtUsd(sum('usd'))}</td><td style="text-align:right">${_fmtUsd(sum('usd_dhl'))}</td>` : ''}
      <td></td><td></td><td></td>
    </tr>`;
  }

  let _asModalData = null;
  let _asModalTab = 'rqs';    // 'rqs' | 'lineas' | 'skus'
  let _asModalMod = 'todos';  // 'todos' | 'LOCAL' | 'FOR' | 'MARITIMO' | 'AEREO' | 'DHL'
  let _asModalQ = '';
  let _asExpandedRqs = new Set();

  function _setModalOpen(modal, open) {
    if (!modal) return;
    if (open) {
      modal.classList.remove('hidden');
      modal.style.display = 'flex';
    } else {
      modal.classList.add('hidden');
      modal.style.display = 'none';
    }
  }

  function _asegurarModalAsesorOC() {
    if (document.getElementById('modal-bi-asesor-det')) return;
    const modal = document.createElement('div');
    modal.id = 'modal-bi-asesor-det';
    modal.className = 'hidden';
    modal.style.cssText = 'position:fixed;inset:0;z-index:9988;background:rgba(15,23,42,.66);backdrop-filter:blur(2px);display:none;align-items:center;justify-content:center;padding:12px;';
    modal.innerHTML = `
      <div class="oc-det-sheet" style="width:min(1380px,97vw);max-height:92vh" role="dialog" aria-modal="true">
        <div class="oc-det-header">
          <div class="min-w-0">
            <div style="display:flex;flex-wrap:wrap;align-items:center;gap:8px">
              <span class="px-2 py-0.5 rounded bg-sky-500/25 border border-sky-300/35 text-sky-100 text-[10px] font-bold uppercase tracking-wider">DETALLE POR ASESOR · SPRING ERP</span>
              <span class="text-[10px] text-sky-100/80">ESC para cerrar</span>
            </div>
            <h3 id="mab-titulo" class="text-sm sm:text-base font-extrabold tracking-tight text-white truncate mt-0.5">Asesor</h3>
            <p id="mab-sub" class="text-[11px] text-sky-100/90 mt-0.5">-</p>
          </div>
          <div style="display:flex;flex-wrap:wrap;align-items:center;gap:7px">
            <button type="button" id="mab-btn-filtrar" class="px-2.5 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-bold text-white transition">Filtrar Dashboard</button>
            <button type="button" id="mab-btn-csv" class="px-2.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-xs font-bold text-white transition">Exportar CSV</button>
            <button type="button" id="mab-cerrar" class="px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-xs font-bold text-white transition" style="cursor:pointer">Cerrar &times;</button>
          </div>
        </div>
        <div id="mab-body" style="padding:14px 16px;overflow-y:auto;flex:1;display:flex;flex-direction:column;gap:10px;font-size:12px"></div>
      </div>
    `;
    document.body.appendChild(modal);
    const cerrar = () => _setModalOpen(modal, false);
    document.getElementById('mab-cerrar').addEventListener('click', (e) => { e.stopPropagation(); cerrar(); });
    modal.addEventListener('click', (e) => { if (e.target === modal) cerrar(); });
    document.addEventListener('keydown', (e) => {
      const pdfM = document.getElementById('modal-visor-pdf-oc');
      if (e.key === 'Escape' && modal.style.display !== 'none' && (!pdfM || pdfM.classList.contains('hidden'))) cerrar();
    });
    document.getElementById('mab-btn-filtrar').addEventListener('click', () => {
      if (_asModalData && _asModalData.asesor) {
        _ocDashState.creador = _asModalData.asesor;
        cerrar();
        cargarDashOC(false);
      }
    });
    document.getElementById('mab-btn-csv').addEventListener('click', _exportarCsvAsesorDet);
  }

  async function _abrirModalDetalleAsesorOC(nombreAsesor) {
    _asegurarModalAsesorOC();
    _asModalTab = 'rqs';
    _asModalMod = 'todos';
    _asModalQ = '';
    _asExpandedRqs = new Set();
    const modal = document.getElementById('modal-bi-asesor-det');
    const body = document.getElementById('mab-body');
    document.getElementById('mab-titulo').textContent = nombreAsesor;
    document.getElementById('mab-sub').textContent = `Consultando solicitudes y repuestos en Spring ERP (últimos ${_ocDashState.dias}d)...`;
    body.innerHTML = '<div style="padding:40px;text-align:center;color:#64748b;font-weight:600">Cargando detalle de RQs, repuestos y modalidades...</div>';
    _setModalOpen(modal, true);

    const p = new URLSearchParams({
      asesor: nombreAsesor,
      dias_ventana: String(_ocDashState.dias),
      solo_repuestos: String(_ocDashState.solo_rep),
      flujo: _ocDashState.flujo,
      unidad_negocio: _ocDashState.uneg,
      prioridad: _ocDashState.prio,
      mes: _ocDashState.mes,
    });
    try {
      const res = await fetch('/api/ordenes-compra/dashboard-asesor-detalle?' + p.toString(), { headers: _authHeaders() });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      _asModalData = data;
      _renderModalAsesorDet();
    } catch (err) {
      body.innerHTML = `<div style="padding:36px;text-align:center;color:#be123c;font-weight:700">Error cargando detalle: ${_esc(err.message || err)}</div>`;
    }
  }

  function _renderModalAsesorDet() {
    if (!_asModalData) return;
    const d = _asModalData;
    const r = d.resumen || {};
    const vc = Boolean(d.ver_costos);
    document.getElementById('mab-sub').textContent = `${r.total_rqs} RQs · ${r.total_lineas} líneas · ${r.skus_unicos} SKUs únicos · ${d.dias_ventana}d (${d.latency_ms} ms)`;

    const body = document.getElementById('mab-body');
    const modBtn = (k, lbl) => `<button type="button" data-mab-mod="${k}" class="${_asModalMod === k ? 'bi-btn-pri' : 'bi-btn-soft'}">${lbl}</button>`;
    const tabBtn = (k, lbl) => `<button type="button" data-mab-tab="${k}" class="${_asModalTab === k ? 'bi-tab-btn active' : 'bi-btn-soft'}" style="${_asModalTab === k ? 'padding:5px 11px;font-size:11.5px' : ''}">${lbl}</button>`;

    body.innerHTML = `
      <div class="bi-kpi-grid" style="grid-template-columns:repeat(auto-fit,minmax(145px,1fr))">
        <div class="oc-kpi-card oc-kpi-slate"><p class="bi-klbl">RQs / Líneas</p><p class="bi-kval" style="font-size:18px">${_fmtN(r.total_rqs)}</p><p class="bi-ksub">${_fmtN(r.total_lineas)} líneas · ${r.conv_pct}% OC</p></div>
        <div class="oc-kpi-card oc-kpi-teal"><p class="bi-klbl">Local / FOR</p><p class="bi-kval" style="font-size:18px">${_fmtN(r.rq_loc)} / ${_fmtN(r.rq_for)}</p><p class="bi-ksub">${_fmtN(Math.round(r.und_total || 0))} und. pedidas</p></div>
        <div class="oc-kpi-card oc-kpi-sky"><p class="bi-klbl">Marítimo (3m)</p><p class="bi-kval" style="font-size:18px">${_fmtN(r.rq_mar)}</p><p class="bi-ksub">${vc ? _fmtUsd(r.valor_mar) : 'Normal'}</p></div>
        <div class="oc-kpi-card oc-kpi-amber"><p class="bi-klbl">Aéreo Consol.</p><p class="bi-kval" style="font-size:18px">${_fmtN(r.rq_aer)}</p><p class="bi-ksub">${vc ? _fmtUsd(r.valor_aer) : 'Urgente'}</p></div>
        <div class="oc-kpi-card oc-kpi-rose"><p class="bi-klbl">DHL Express</p><p class="bi-kval" style="font-size:18px">${_fmtN(r.rq_dhl)}</p><p class="bi-ksub">${vc ? _fmtUsd(r.valor_dhl) : 'Muy Urgente'}</p></div>
        ${vc ? `<div class="oc-kpi-card oc-kpi-emerald"><p class="bi-klbl">Valor Repuesto</p><p class="bi-kval" style="font-size:18px">${_fmtUsd(r.valor_usd)}</p><p class="bi-ksub">Aduanas aparte</p></div>` : ''}
      </div>

      <div style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px">
        <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center">
          ${tabBtn('rqs', `Por RQ (${_fmtN(r.total_rqs)})`)}
          ${tabBtn('lineas', `Detalle Línea (${_fmtN(r.total_lineas)})`)}
          ${tabBtn('skus', `Por Repuesto (${_fmtN(r.skus_unicos)})`)}
          <span style="width:1px;height:18px;background:#cbd5e1;margin:0 4px"></span>
          ${modBtn('todos', 'Todos')}
          ${modBtn('LOCAL', 'Local')}
          ${modBtn('FOR', 'FOR')}
          ${modBtn('MARITIMO', 'Marítimo')}
          ${modBtn('AEREO', 'Aéreo')}
          ${modBtn('DHL', 'DHL')}
        </div>
        <input type="search" id="mab-q" class="bi-search" value="${_esc(_asModalQ)}" placeholder="Buscar RQ, OC, cliente, comentario, SKU..." />
      </div>

      <div class="bi-table-wrap" style="max-height:54vh">
        <table class="bi-tbl">
          <thead id="mab-thead"></thead>
          <tbody id="mab-tbody"></tbody>
        </table>
      </div>
    `;

    body.querySelectorAll('[data-mab-tab]').forEach(b => b.addEventListener('click', () => { _asModalTab = b.getAttribute('data-mab-tab'); _renderModalAsesorDet(); }));
    body.querySelectorAll('[data-mab-mod]').forEach(b => b.addEventListener('click', () => { _asModalMod = b.getAttribute('data-mab-mod'); _renderModalAsesorDetRows(); }));
    const inp = document.getElementById('mab-q');
    if (inp) inp.addEventListener('input', (e) => { _asModalQ = String(e.target.value || '').trim().toLowerCase(); _renderModalAsesorDetRows(); });
    _renderModalAsesorDetRows();
  }

  function _badgeMod(mod, lbl) {
    if (mod === 'MARITIMO') return `<span class="bi-badge-mar">${_esc(lbl || 'Marítimo (3m)')}</span>`;
    if (mod === 'AEREO') return `<span class="bi-badge-aer">${_esc(lbl || 'Aéreo Consol.')}</span>`;
    if (mod === 'DHL') return `<span class="bi-badge-dhl">${_esc(lbl || 'DHL Express')}</span>`;
    return `<span style="display:inline-block;padding:2px 7px;border-radius:6px;font-weight:700;font-size:10.5px;background:#f0fdfa;color:#0f766e;border:1px solid #99f6e4">Compra Local</span>`;
  }

  function _renderModalAsesorDetRows() {
    if (!_asModalData) return;
    const thead = document.getElementById('mab-thead');
    const tbody = document.getElementById('mab-tbody');
    if (!thead || !tbody) return;
    const vc = Boolean(_asModalData.ver_costos);
    const matchMod = (x) => _asModalMod === 'todos' || (_asModalMod === 'FOR' ? x.flujo === 'IMPORTACION' : x.modalidad === _asModalMod);

    if (_asModalTab === 'rqs') {
      const rqMap = new Map();
      (_asModalData.lineas || []).forEach(x => {
        if (!rqMap.has(x.nro_rq)) {
          rqMap.set(x.nro_rq, {
            nro_rq: x.nro_rq,
            nro_oc: x.nro_oc,
            fecha_rq: x.fecha_rq,
            fecha_aprob: x.fecha_aprob,
            estado_rq: x.estado_rq,
            flujo: x.flujo,
            modalidad: x.modalidad,
            modalidad_lbl: x.modalidad_lbl,
            prio_lbl: x.prio_lbl,
            sede: x.sede,
            area: x.area,
            comentario: x.comentario,
            aprobador: x.aprobador,
            skus_cnt: 0,
            cant_total: 0,
            rec_total: 0,
            valor_total: 0,
            items: [],
          });
        }
        const g = rqMap.get(x.nro_rq);
        g.skus_cnt += 1;
        g.cant_total += Number(x.cantidad || 0);
        g.rec_total += Number(x.recibida || 0);
        if (vc) g.valor_total += Number(x.valor_usd || 0);
        g.items.push(x);
      });
      const rqsArr = Array.from(rqMap.values()).filter(g => {
        if (!matchMod(g)) return false;
        if (!_asModalQ) return true;
        const hayItems = g.items.some(i => `${i.sku} ${i.descripcion}`.toLowerCase().includes(_asModalQ));
        return hayItems || `${g.nro_rq} ${g.nro_oc} ${g.comentario} ${g.sede} ${g.aprobador} ${g.estado_rq}`.toLowerCase().includes(_asModalQ);
      });
      const colSpanAll = vc ? 10 : 9;
      thead.innerHTML = `<tr><th style="width:32px;text-align:center">+</th><th>Fecha RQ</th><th>Nro RQ / PDF</th><th>OC Generada</th><th>Modalidad</th><th>Status RQ</th><th style="text-align:right">Ítems</th><th style="text-align:right">Cant. Total</th>${vc ? '<th style="text-align:right">Valor USD</th>' : ''}<th>Cliente / Motivo de la RQ</th></tr>`;
      tbody.innerHTML = rqsArr.length ? rqsArr.map(g => {
        const exp = _asExpandedRqs.has(g.nro_rq);
        const subRows = exp ? `
          <tr class="mab-sub-row" style="background:#f8fafc">
            <td colspan="${colSpanAll}" style="padding:8px 12px 10px 36px;border-bottom:2px solid #cbd5e1">
              <div style="font-size:10.5px;font-weight:700;color:#334155;margin-bottom:5px">
                Detalle de RQ-${_esc(g.nro_rq)} · Aprobador: <span style="color:#047857">${_esc(g.aprobador || '-')}</span> · Sede: ${_esc(g.sede)} · Glosa: <span style="font-weight:600;color:#0f172a">${_esc(g.comentario || '-')}</span>
              </div>
              <table style="width:100%;border-collapse:collapse;background:#fff;border:1px solid #e2e8f0;border-radius:6px;font-size:11px">
                <thead>
                  <tr style="background:#e2e8f0;color:#1e293b">
                    <th style="padding:4px 8px;text-align:left">SKU</th>
                    <th style="padding:4px 8px;text-align:left">Descripción Repuesto</th>
                    <th style="padding:4px 8px;text-align:left">Línea</th>
                    <th style="padding:4px 8px;text-align:right">Cant.</th>
                    <th style="padding:4px 8px;text-align:right">Recib.</th>
                    ${vc ? '<th style="padding:4px 8px;text-align:right">P.Unit</th><th style="padding:4px 8px;text-align:right">Subtotal USD</th>' : ''}
                  </tr>
                </thead>
                <tbody>
                  ${g.items.map(it => `
                    <tr style="border-top:1px solid #f1f5f9">
                      <td style="padding:4px 8px"><button type="button" data-mab-sku="${_esc(it.sku)}" style="font-family:monospace;font-weight:800;color:#0369a1;background:none;border:none;cursor:pointer;padding:0">${_esc(it.sku)}</button> <span style="font-size:9.5px;color:#94a3b8">${_esc(it.unidad)}</span></td>
                      <td style="padding:4px 8px;color:#1e293b">${_esc(it.descripcion)}</td>
                      <td style="padding:4px 8px;color:#64748b;font-size:10px">${_esc(it.linea)}</td>
                      <td style="padding:4px 8px;text-align:right;font-weight:800">${_fmtN(it.cantidad)}</td>
                      <td style="padding:4px 8px;text-align:right;color:#047857">${it.recibida > 0 ? _fmtN(it.recibida) : '-'}</td>
                      ${vc ? `<td style="padding:4px 8px;text-align:right;color:#64748b">$${Number(it.pu_usd || 0).toFixed(2)}</td><td style="padding:4px 8px;text-align:right;font-weight:700;color:#047857">${_fmtUsd(it.valor_usd)}</td>` : ''}
                    </tr>`).join('')}
                </tbody>
              </table>
            </td>
          </tr>` : '';
        return `
          <tr data-mab-toggle-rq="${_esc(g.nro_rq)}" style="cursor:pointer;background:${exp ? '#eff6ff' : ''}" title="Clic para ${exp ? 'ocultar' : 'ver'} los repuestos de esta RQ">
            <td style="text-align:center;font-weight:800;color:#0284c7;font-size:13px">${exp ? '▾' : '▸'}</td>
            <td style="color:#475569">${_esc(g.fecha_rq)}</td>
            <td onclick="event.stopPropagation()"><span style="font-family:monospace;font-weight:800">${_esc(g.nro_rq)}</span> <button type="button" data-mab-pdf="RQ-${_esc(g.nro_rq)}" style="padding:1px 5px;border-radius:4px;border:1px solid #c7d2fe;background:#eef2ff;color:#3730a3;font-size:9px;font-weight:800;cursor:pointer">PDF</button></td>
            <td onclick="event.stopPropagation()">${g.nro_oc ? `<span style="font-family:monospace;font-weight:700;color:#047857">${_esc(g.nro_oc)}</span> <button type="button" data-mab-pdf="${_esc(g.nro_oc)}" style="padding:1px 5px;border-radius:4px;border:1px solid #a7f3d0;background:#ecfdf5;color:#047857;font-size:9px;font-weight:800;cursor:pointer">PDF</button>` : '<span style="color:#b45309;font-size:10px;font-weight:700">SIN OC</span>'}</td>
            <td>${_badgeMod(g.modalidad, g.modalidad_lbl)}</td>
            <td style="font-size:10.5px;font-weight:600">${_esc(g.estado_rq)}</td>
            <td style="text-align:right;font-weight:700;color:#4338ca">${g.skus_cnt} ${g.skus_cnt === 1 ? 'ítem' : 'ítems'}</td>
            <td style="text-align:right;font-weight:800">${_fmtN(Math.round(g.cant_total * 100) / 100)}</td>
            ${vc ? `<td style="text-align:right;font-weight:800;color:#047857">${_fmtUsd(g.valor_total)}</td>` : ''}
            <td style="max-width:340px;overflow:hidden;text-overflow:ellipsis;color:#334155;font-size:11px;font-weight:500" title="${_esc(g.comentario)}">${_esc(g.comentario || '-')}</td>
          </tr>${subRows}`;
      }).join('') : `<tr><td colspan="${colSpanAll}" style="text-align:center;padding:22px;color:#94a3b8">Sin requisiciones para este filtro.</td></tr>`;

      tbody.querySelectorAll('[data-mab-toggle-rq]').forEach(tr => {
        tr.addEventListener('click', () => {
          const rq = tr.getAttribute('data-mab-toggle-rq');
          if (_asExpandedRqs.has(rq)) _asExpandedRqs.delete(rq);
          else _asExpandedRqs.add(rq);
          _renderModalAsesorDetRows();
        });
      });
    } else if (_asModalTab === 'skus') {
      const rows = (_asModalData.top_skus || []).filter(s => {
        if (_asModalMod === 'LOCAL' && !(s.und_loc > 0)) return false;
        if (_asModalMod === 'FOR' && !((s.und_mar + s.und_aer + s.und_dhl) > 0)) return false;
        if (_asModalMod === 'MARITIMO' && !(s.und_mar > 0)) return false;
        if (_asModalMod === 'AEREO' && !(s.und_aer > 0)) return false;
        if (_asModalMod === 'DHL' && !(s.und_dhl > 0)) return false;
        if (!_asModalQ) return true;
        return `${s.sku} ${s.descripcion} ${s.linea}`.toLowerCase().includes(_asModalQ);
      });
      thead.innerHTML = `<tr><th>#</th><th>SKU</th><th>Descripción</th><th>Línea</th><th style="text-align:right">RQs</th><th style="text-align:right">Total Und.</th><th style="text-align:right">Local</th><th style="text-align:right">Marítimo</th><th style="text-align:right">Aéreo</th><th style="text-align:right">DHL</th>${vc ? '<th style="text-align:right">Valor USD</th><th style="text-align:right">USD DHL</th>' : ''}</tr>`;
      tbody.innerHTML = rows.length ? rows.map((s, i) => `
        <tr>
          <td style="color:#94a3b8;font-weight:700">${i + 1}</td>
          <td><button type="button" data-mab-sku="${_esc(s.sku)}" style="font-family:monospace;font-weight:800;color:#0369a1;background:none;border:none;cursor:pointer;padding:0">${_esc(s.sku)}</button></td>
          <td style="max-width:280px;overflow:hidden;text-overflow:ellipsis" title="${_esc(s.descripcion)}">${_esc(s.descripcion)}</td>
          <td style="font-size:10.5px;color:#64748b">${_esc(s.linea)}</td>
          <td style="text-align:right">${_fmtN(s.rqs)}</td>
          <td style="text-align:right;font-weight:800">${_fmtN(s.und_total)}</td>
          <td style="text-align:right;color:#0f766e;font-weight:600">${s.und_loc > 0 ? _fmtN(s.und_loc) : '-'}</td>
          <td style="text-align:right">${s.und_mar > 0 ? `<span class="bi-badge-mar">${_fmtN(s.und_mar)}</span>` : '-'}</td>
          <td style="text-align:right">${s.und_aer > 0 ? `<span class="bi-badge-aer">${_fmtN(s.und_aer)}</span>` : '-'}</td>
          <td style="text-align:right">${s.und_dhl > 0 ? `<span class="bi-badge-dhl">${_fmtN(s.und_dhl)}</span>` : '-'}</td>
          ${vc ? `<td style="text-align:right;font-weight:700;color:#047857">${_fmtUsd(s.usd)}</td><td style="text-align:right;color:#be123c;font-weight:600">${s.usd_dhl > 0 ? _fmtUsd(s.usd_dhl) : '-'}</td>` : ''}
        </tr>`).join('') : `<tr><td colspan="${vc ? 12 : 10}" style="text-align:center;padding:22px;color:#94a3b8">Sin repuestos para este filtro.</td></tr>`;
    } else {
      const rows = (_asModalData.lineas || []).filter(x => {
        if (!matchMod(x)) return false;
        if (!_asModalQ) return true;
        return `${x.nro_rq} ${x.nro_oc} ${x.sku} ${x.descripcion} ${x.comentario} ${x.sede}`.toLowerCase().includes(_asModalQ);
      }).slice(0, 800);
      thead.innerHTML = `<tr><th>Fecha RQ</th><th>Nro RQ / PDF</th><th>OC Generada</th><th>Modalidad</th><th>Status RQ</th><th>SKU</th><th>Descripción</th><th style="text-align:right">Cant.</th><th style="text-align:right">Recib.</th>${vc ? '<th style="text-align:right">P.Unit</th><th style="text-align:right">Valor USD</th>' : ''}<th>Sede</th><th>Comentario / Motivo</th></tr>`;
      tbody.innerHTML = rows.length ? rows.map(x => `
        <tr>
          <td style="color:#475569">${_esc(x.fecha_rq)}</td>
          <td><span style="font-family:monospace;font-weight:700">${_esc(x.nro_rq)}</span> <button type="button" data-mab-pdf="RQ-${_esc(x.nro_rq)}" style="padding:1px 5px;border-radius:4px;border:1px solid #c7d2fe;background:#eef2ff;color:#3730a3;font-size:9px;font-weight:800;cursor:pointer">PDF</button></td>
          <td>${x.nro_oc ? `<span style="font-family:monospace;font-weight:700;color:#047857">${_esc(x.nro_oc)}</span> <button type="button" data-mab-pdf="${_esc(x.nro_oc)}" style="padding:1px 5px;border-radius:4px;border:1px solid #a7f3d0;background:#ecfdf5;color:#047857;font-size:9px;font-weight:800;cursor:pointer">PDF</button>` : '<span style="color:#b45309;font-size:10px;font-weight:700">SIN OC</span>'}</td>
          <td>${_badgeMod(x.modalidad, x.modalidad_lbl)}</td>
          <td style="font-size:10.5px;font-weight:600">${_esc(x.estado_rq)}</td>
          <td><button type="button" data-mab-sku="${_esc(x.sku)}" style="font-family:monospace;font-weight:800;color:#0369a1;background:none;border:none;cursor:pointer;padding:0">${_esc(x.sku)}</button></td>
          <td style="max-width:220px;overflow:hidden;text-overflow:ellipsis" title="${_esc(x.descripcion)}">${_esc(x.descripcion)}</td>
          <td style="text-align:right;font-weight:800">${_fmtN(x.cantidad)}</td>
          <td style="text-align:right;color:#047857">${x.recibida > 0 ? _fmtN(x.recibida) : '-'}</td>
          ${vc ? `<td style="text-align:right;color:#64748b">$${Number(x.pu_usd || 0).toFixed(2)}</td><td style="text-align:right;font-weight:700;color:#047857">${_fmtUsd(x.valor_usd)}</td>` : ''}
          <td style="font-family:monospace;font-size:10.5px">${_esc(x.sede)}</td>
          <td style="max-width:220px;overflow:hidden;text-overflow:ellipsis;color:#64748b;font-size:10.5px" title="${_esc(x.comentario)}">${_esc(x.comentario || '-')}</td>
        </tr>`).join('') : `<tr><td colspan="${vc ? 13 : 11}" style="text-align:center;padding:22px;color:#94a3b8">Sin solicitudes para este filtro.</td></tr>`;
    }

    tbody.querySelectorAll('[data-mab-sku]').forEach(b => b.addEventListener('click', () => {
      const sku = b.getAttribute('data-mab-sku');
      if (sku && typeof window.abrirConsultaItem === 'function') window.abrirConsultaItem(sku);
    }));
    tbody.querySelectorAll('[data-mab-pdf]').forEach(b => b.addEventListener('click', () => {
      const docId = b.getAttribute('data-mab-pdf');
      if (docId && typeof window.abrirVisorPdfOC === 'function') window.abrirVisorPdfOC(docId, false);
    }));
  }

  function _exportarCsvAsesorDet() {
    if (!_asModalData || !(_asModalData.lineas || []).length) return;
    const vc = Boolean(_asModalData.ver_costos);
    const hdr = ['Fecha_RQ', 'Nro_RQ', 'Nro_OC', 'Flujo', 'Modalidad', 'Via_Real', 'Prioridad', 'Status_RQ', 'SKU', 'Descripcion', 'Linea', 'Unidad', 'Cantidad', 'Recibida', ...(vc ? ['PU_USD', 'Valor_USD'] : []), 'Sede', 'Area', 'Aprobador', 'Comentario'];
    const esc = v => `"${String(v == null ? '' : v).replace(/"/g, '""')}"`;
    const lines = [hdr.join(',')].concat(_asModalData.lineas.map(x => [
      esc(x.fecha_rq), esc(x.nro_rq), esc(x.nro_oc), esc(x.flujo), esc(x.modalidad_lbl), esc(x.via_real), esc(x.prio_lbl), esc(x.estado_rq),
      esc(x.sku), esc(x.descripcion), esc(x.linea), esc(x.unidad), x.cantidad, x.recibida,
      ...(vc ? [x.pu_usd, x.valor_usd] : []),
      esc(x.sede), esc(x.area), esc(x.aprobador), esc(x.comentario)
    ].join(',')));
    const blob = new Blob(['\uFEFF' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `Detalle_RQ_${String(_asModalData.asesor || 'asesor').replace(/[^A-Za-z0-9]+/g, '_').slice(0, 24)}.csv`;
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(url);
  }

  function _exportarCsvTablaAsesoresOC() {
    if (!_ocTblRows.length) return;
    const vc = _ocTblVerCostos;
    const hdr = ['Asesor', 'Area_Principal', 'Sede', 'Total_RQs', 'Pct_Total', 'Local', 'FOR', 'Maritimo_Normal_3m', 'Aereo_Consolidado_Urg', 'DHL_Muy_Urg', 'Unidades', ...(vc ? ['Valor_Repuesto_USD', 'USD_Maritimo', 'USD_Aereo', 'USD_DHL'] : []), 'Pct_Urgente', 'Pct_Conv_OC', 'Lead_Time_Dias'];
    const escCsv = v => `"${String(v == null ? '' : v).replace(/"/g, '""')}"`;
    const lines = [hdr.join(',')].concat(_ocTblRows.map(r => [
      escCsv(r.nombre), escCsv(r.area_principal), escCsv(r.sede_principal),
      r.total, r.pct_total, r.loc_cnt, r.for_cnt, r.mar_cnt, r.aer_cnt, r.dhl_cnt, r.und,
      ...(vc ? [r.usd, r.usd_mar, r.usd_aer, r.usd_dhl] : []),
      r.urg_pct, r.conv_pct, r.lead_prom
    ].join(',')));
    const blob = new Blob(['\uFEFF' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `Asesores_RQ_FOR_Maritimo_Aereo_DHL_${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(url);
  }

  // =========================================================================
  // DASHBOARD 2: TRANSITO ENTRE ALMACENES (SANKEY + ASESORES + SLA + SKUs)
  // =========================================================================
  function _asegurarPanelDashTR() {
    const host = document.getElementById('panel-transito-almacenes');
    if (!host) return null;
    let dash = document.getElementById('tr-dash-panel');
    if (dash) return dash;

    dash = document.createElement('div');
    dash.id = 'tr-dash-panel';
    dash.className = 'hidden bi-dash-root';
    dash.innerHTML = `
      <div class="bi-filter-bar">
        <div class="bi-filter-group">
          <span class="bi-flbl">Ventana</span>
          <select id="trd-dias" class="bi-sel">
            <option value="90">Últimos 90d</option>
            <option value="180">Últimos 6m</option>
            <option value="365" selected>Último año (12 meses)</option>
            <option value="730">Histórico 2 años</option>
          </select>
          <select id="trd-mes" class="bi-sel" style="border-color:#0284c7;background:#f0f9ff;color:#0c4a6e" title="Filtrar KPIs, rutas y tablas por mes sin recortar la gráfica histórica">
            <option value="">Mes: Todos</option>
          </select>
          <select id="trd-uneg" class="bi-sel"><option value="">Sede: Todas</option></select>
          <select id="trd-cc" class="bi-sel"><option value="">Área / CC: Todas</option></select>
          <select id="trd-creador" class="bi-sel"><option value="">Asesor / Creador RQ: Todos</option></select>
          <select id="trd-prio" class="bi-sel">
            <option value="">Prioridad: Todas</option>
            <option value="3">Muy Urgente</option>
            <option value="2">Urgente</option>
            <option value="1">Normal</option>
          </select>
          <label class="bi-chk"><input type="checkbox" id="trd-rep" checked /><span>Solo Repuestos</span></label>
        </div>
        <div class="bi-filter-group">
          <span id="trd-active-chip" class="hidden bi-active-chip"></span>
          <span id="trd-lat" class="bi-lat"></span>
          <button type="button" id="trd-reset" class="bi-btn-soft">Limpiar</button>
          <button type="button" id="trd-refresh" class="bi-btn-pri">Actualizar</button>
        </div>
      </div>

      <div id="trd-insights" class="bi-insight-strip"></div>

      <div class="bi-kpi-grid">
        <div class="oc-kpi-card oc-kpi-slate"><p class="bi-klbl">Transferencias (NT)</p><p id="trd-k-nt" class="bi-kval">-</p><p id="trd-k-nt-s" class="bi-ksub">-</p></div>
        <div class="oc-kpi-card oc-kpi-teal"><p class="bi-klbl">Unidades Movilizadas</p><p id="trd-k-und" class="bi-kval">-</p><p id="trd-k-und-s" class="bi-ksub">-</p></div>
        <div class="oc-kpi-card oc-kpi-indigo"><p class="bi-klbl">Lead Time Traslado</p><p id="trd-k-lt" class="bi-kval">-</p><p id="trd-k-lt-s" class="bi-ksub">-</p></div>
        <div class="oc-kpi-card oc-kpi-amber"><p class="bi-klbl">RQs por Despachar</p><p id="trd-k-rq" class="bi-kval">-</p><p id="trd-k-rq-s" class="bi-ksub">-</p></div>
        <div class="oc-kpi-card oc-kpi-rose"><p class="bi-klbl">Tasa Demora (&gt;7d)</p><p id="trd-k-dem" class="bi-kval">-</p><p id="trd-k-dem-s" class="bi-ksub">-</p></div>
        <div id="trd-k-card-usd" class="oc-kpi-card oc-kpi-emerald"><p class="bi-klbl">Valor Movilizado USD</p><p id="trd-k-usd" class="bi-kval">-</p><p class="bi-ksub">Costo transferido</p></div>
      </div>

      <div class="bi-grid-2">
        <div class="bi-dash-card bi-span-7">
          <div class="bi-card-head">
            <div><h3>Evolución Histórica Mensual de Traslados entre Sedes</h3><p>Recibidas vs En Camino vs Demoradas (&gt;7d) + unidades movilizadas</p></div>
          </div>
          <div id="trd-ch-mes" class="bi-chart-box"></div>
        </div>
        <div class="bi-dash-card bi-span-5">
          <div class="bi-card-head">
            <div><h3>Distribución por Sede / Unidad de Negocio</h3><p>Clic en un sector para filtrar por sede</p></div>
          </div>
          <div id="trd-ch-sede" class="bi-chart-box"></div>
        </div>

        <div class="bi-dash-card bi-span-12">
          <div class="bi-tbl-toolbar" style="margin-bottom:4px">
            <div class="bi-card-head">
              <h3>Top 20 Corredores entre Almacenes (Origen → Destino)</h3>
              <p>Cambia la forma de visualizarlo: <b>Matriz Calor</b> (cero enredos), <b>Ranking Top 20</b> o <b>Sankey</b></p>
            </div>
            <div style="display:flex;flex-wrap:wrap;gap:6px">
              <button type="button" data-tr-fm="heatmap" class="tr-fm-btn bi-btn-pri">Matriz Calor (Heatmap)</button>
              <button type="button" data-tr-fm="ranking" class="tr-fm-btn bi-btn-soft">Ranking Top 20</button>
              <button type="button" data-tr-fm="sankey" class="tr-fm-btn bi-btn-soft">Sankey Top 20</button>
            </div>
          </div>
          <div id="trd-ch-sankey" class="bi-chart-box" style="height:400px"></div>
        </div>

        <div class="bi-dash-card bi-span-12">
          <div class="bi-card-head">
            <div><h3>¿Hacia dónde mueve la mercadería cada Sede? (Unidad de Negocio → Almacén Destino)</h3><p>Unidades transferidas por sede desglosadas según almacén de llegada · Clic en una sede para filtrar</p></div>
          </div>
          <div id="trd-ch-sede-dest" class="bi-chart-box"></div>
        </div>

        <div class="bi-dash-card bi-span-6">
          <div class="bi-card-head">
            <div><h3>Top 12 Asesores / Solicitantes de Traslado</h3><p>Clic en una barra para filtrar por esa persona</p></div>
          </div>
          <div id="trd-ch-cre" class="bi-chart-box bi-chart-tall"></div>
        </div>
        <div class="bi-dash-card bi-span-6">
          <div class="bi-card-head">
            <div><h3>SLA por Corredor Logístico (Top 20 · Días Promedio)</h3><p>Verde ≤3d · Ámbar 3–7d · Rojo &gt;7d (cuellos de botella)</p></div>
          </div>
          <div id="trd-ch-sla" class="bi-chart-box bi-chart-tall"></div>
        </div>

        <div class="bi-dash-card bi-span-12">
          <div class="bi-tbl-toolbar">
            <div>
              <h3 style="font-size:13px;font-weight:800;margin:0">Top 25 Repuestos (SKUs) Más Transferidos vs Venta Real Mensual (Mostrador)</h3>
              <p style="font-size:10.5px;color:#64748b;margin:2px 0 0">Cruza lo que más se mueve entre almacenes contra las <b>unidades facturadas reales por mes</b> (sin IGV). Clic en cualquier <b>SKU</b> para ver su Stock Multialmacén en vivo.</p>
            </div>
            <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center">
              <input type="search" id="trd-sku-search" class="bi-search" placeholder="Buscar SKU, descripción o línea..." />
              <button type="button" id="trd-sku-csv" class="bi-btn-soft">Exportar CSV</button>
            </div>
          </div>
          <div class="bi-legend-box">
            <strong>¿Cómo leer esta tabla? (Guía rápida):</strong>
            <span><strong>UND. TRANSF.:</strong> unidades movidas entre almacenes en la ventana elegida.</span>
            <span><strong>DEST. TOP:</strong> almacén principal que más recibe ese código.</span>
            <span><strong>26-07 … 26-12:</strong> unidades <em>vendidas reales</em> en mostrador por mes (sin IGV).</span>
            <span><strong>ROTACIÓN</strong> (transferido ÷ venta proyectada en el <em>mismo periodo</em>): <span class="bi-badge-mar">OK ≤1.35x</span> se vende bien · <span class="bi-badge-aer">Exceso &gt;1.35x</span> se traslada más de lo que factura en mostrador (posible sobre-envío o uso taller) · <span class="bi-badge-dhl">SIN VENTA</span> 0 ventas en mostrador en 6m.</span>
          </div>
          <div class="bi-table-wrap">
            <table class="bi-tbl">
              <thead id="trd-sku-head"></thead>
              <tbody id="trd-sku-body"></tbody>
            </table>
          </div>
        </div>
      </div>
    `;
    host.appendChild(dash);

    dash.querySelectorAll('.tr-fm-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        _trFlowMode = btn.getAttribute('data-tr-fm') || 'heatmap';
        dash.querySelectorAll('.tr-fm-btn').forEach(b => {
          b.className = (b.getAttribute('data-tr-fm') === _trFlowMode) ? 'tr-fm-btn bi-btn-pri' : 'tr-fm-btn bi-btn-soft';
        });
        if (_trLastData) _renderTrFlowChart(_trLastData);
      });
    });
    const inpSku = document.getElementById('trd-sku-search');
    if (inpSku) {
      inpSku.addEventListener('input', (e) => {
        _trSkuSearch = String(e.target.value || '').trim().toLowerCase();
        _renderTablaSkusTr();
      });
    }
    const btnSkuCsv = document.getElementById('trd-sku-csv');
    if (btnSkuCsv) btnSkuCsv.addEventListener('click', _exportarCsvSkusTr);

    const bind = (id, key, isNum = false) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.addEventListener('change', () => {
        _trDashState[key] = el.type === 'checkbox' ? (el.checked ? 1 : 0) : (isNum ? Number(el.value) : el.value);
        cargarDashTR(false);
      });
    };
    bind('trd-dias', 'dias', true);
    bind('trd-mes', 'mes');
    bind('trd-uneg', 'uneg');
    bind('trd-cc', 'cc');
    bind('trd-creador', 'creador');
    bind('trd-prio', 'prio');
    bind('trd-rep', 'solo_rep');

    document.getElementById('trd-refresh').addEventListener('click', () => cargarDashTR(true));
    document.getElementById('trd-reset').addEventListener('click', () => {
      _trDashState = { dias: 365, solo_rep: 1, uneg: '', cc: '', creador: '', prio: '', mes: '' };
      document.getElementById('trd-dias').value = '365';
      document.getElementById('trd-mes').value = '';
      document.getElementById('trd-uneg').value = '';
      document.getElementById('trd-cc').value = '';
      document.getElementById('trd-creador').value = '';
      document.getElementById('trd-prio').value = '';
      document.getElementById('trd-rep').checked = true;
      cargarDashTR(false);
    });
    return dash;
  }

  async function cargarDashTR(forzar = false) {
    _asegurarPanelDashTR();
    const lat = document.getElementById('trd-lat');
    if (lat) lat.textContent = forzar ? 'Consultando Spring ERP...' : 'Actualizando...';
    const p = new URLSearchParams({
      dias_ventana: String(_trDashState.dias),
      solo_repuestos: String(_trDashState.solo_rep),
      unidad_negocio: _trDashState.uneg,
      cc_desc: _trDashState.cc,
      creador_rq: _trDashState.creador,
      prioridad: _trDashState.prio,
      mes: _trDashState.mes,
    });
    if (forzar) p.set('forzar', '1');
    try {
      const res = await fetch('/api/transito-almacenes/dashboard-analitico?' + p.toString(), { headers: _authHeaders() });
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.detail || `HTTP ${res.status}`);
      _renderDashTR(data);
    } catch (err) {
      if (lat) lat.textContent = `Error: ${err.message || err}`;
    }
  }

  function _renderDashTR(data) {
    const tc = _themeColors();
    const k = data.kpis || {};
    const vc = Boolean(data.ver_costos);
    const setT = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
    setT('trd-lat', `${data.latency_ms || 0} ms`);

    const fU = document.getElementById('trd-uneg');
    if (fU) { fU.innerHTML = '<option value="">Sede: Todas</option>' + (data.filtros?.unidades || []).map(u => `<option value="${_esc(u.codigo)}">${_esc(u.codigo)} (${u.cnt})</option>`).join(''); fU.value = _trDashState.uneg; }
    const fCC = document.getElementById('trd-cc');
    if (fCC) { fCC.innerHTML = '<option value="">Área / CC: Todas</option>' + (data.filtros?.areas || []).map(a => `<option value="${_esc(a.nombre)}">${_esc(a.nombre)} (${a.cnt})</option>`).join(''); fCC.value = _trDashState.cc; }
    const fC = document.getElementById('trd-creador');
    if (fC) { fC.innerHTML = '<option value="">Asesor / Creador RQ: Todos</option>' + (data.filtros?.creadores || []).map(c => `<option value="${_esc(c.nombre)}">${_esc(c.nombre)} (${c.cnt})</option>`).join(''); fC.value = _trDashState.creador; }

    const fM = document.getElementById('trd-mes');
    if (fM) {
      fM.innerHTML = '<option value="">Mes: Todos (Año completo)</option>' + (data.filtros?.meses || []).map(m => `<option value="${_esc(m.mes)}">${_esc(m.mes)} (${m.cnt})</option>`).join('');
      fM.value = _trDashState.mes;
    }

    const chip = document.getElementById('trd-active-chip');
    if (chip) {
      const tags = [_trDashState.mes ? `Mes ${_trDashState.mes}` : '', _trDashState.uneg, _trDashState.cc, _trDashState.creador ? _shortName(_trDashState.creador, 24) : ''].filter(Boolean);
      if (tags.length) { chip.classList.remove('hidden'); chip.textContent = `Filtro: ${tags.join(' · ')}`; }
      else chip.classList.add('hidden');
    }

    setT('trd-k-nt', _fmtN(k.total_nt));
    setT('trd-k-nt-s', `Recibidas: ${_fmtN(k.recibidas)} · Camino: ${_fmtN(k.en_camino)}`);
    setT('trd-k-und', _fmtN(Math.round(k.und_movilizadas || 0)));
    setT('trd-k-und-s', `Rec.: ${_fmtN(Math.round(k.und_recibidas || 0))} · Cam.: ${_fmtN(Math.round(k.und_en_camino || 0))}`);
    setT('trd-k-lt', `${k.lead_prom || 0}d`);
    setT('trd-k-lt-s', `SLA recepción ≤3d: ${k.sla_3d_pct || 0}%`);
    setT('trd-k-rq', _fmtN(k.rq_pendientes));
    setT('trd-k-rq-s', `${_fmtN(k.demoradas_rq)} >5d · ${_fmtN(Math.round(k.und_rq_pend || 0))} und.`);
    setT('trd-k-dem', `${k.tasa_demora_pct || 0}%`);
    setT('trd-k-dem-s', `${_fmtN(k.demoradas_nt)} NTs demoradas`);
    const cardUsd = document.getElementById('trd-k-card-usd');
    if (cardUsd) {
      if (vc) { cardUsd.classList.remove('hidden'); setT('trd-k-usd', _fmtUsd(k.valor_mov_usd)); }
      else cardUsd.classList.add('hidden');
    }

    const insBox = document.getElementById('trd-insights');
    if (insBox) insBox.innerHTML = (data.insights || []).map(txt => `<div class="bi-insight-pill">${txt}</div>`).join('');

    // 1. Evolucion Mensual
    const cMes = _ensureChart(_chartsTR, 'mes', 'trd-ch-mes');
    if (cMes) {
      const sm = data.serie_mensual || [];
      cMes.setOption({
        tooltip: _baseTooltip(),
        legend: { top: 0, textStyle: { color: tc.text, fontSize: 11 } },
        grid: { left: 42, right: 48, top: 34, bottom: sm.length > 12 ? 48 : 28 },
        dataZoom: sm.length > 12 ? [{ type: 'slider', height: 16, bottom: 4 }] : [],
        xAxis: { type: 'category', data: sm.map(x => x.mes), axisLabel: { color: tc.muted, fontSize: 10 }, axisLine: { lineStyle: { color: tc.grid } } },
        yAxis: [
          { type: 'value', name: 'NTs', splitLine: { lineStyle: { color: tc.grid, type: 'dashed' } }, axisLabel: { color: tc.muted, fontSize: 10 } },
          { type: 'value', name: 'Und.', splitLine: { show: false }, axisLabel: { color: tc.muted, fontSize: 10 } },
        ],
        series: [
          {
            name: 'Recibidas', type: 'bar', stack: 't', barMaxWidth: 32,
            data: sm.map(x => ({ value: x.recibidas, itemStyle: { color: '#10b981', opacity: (!_trDashState.mes || x.mes === _trDashState.mes) ? 1 : 0.28 } })),
          },
          {
            name: 'En Camino', type: 'bar', stack: 't', barMaxWidth: 32,
            data: sm.map(x => ({ value: x.en_camino, itemStyle: { color: '#0ea5e9', opacity: (!_trDashState.mes || x.mes === _trDashState.mes) ? 1 : 0.28 } })),
          },
          {
            name: 'Demoradas >7d', type: 'bar', stack: 't', barMaxWidth: 32,
            data: sm.map(x => ({ value: x.demoradas, itemStyle: { color: '#f43f5e', opacity: (!_trDashState.mes || x.mes === _trDashState.mes) ? 1 : 0.28, borderRadius: [5, 5, 0, 0] } })),
          },
          { name: 'Unidades', type: 'line', yAxisIndex: 1, smooth: true, symbolSize: 7, data: sm.map(x => x.und), lineStyle: { width: 2.5, color: '#6366f1' }, itemStyle: { color: '#6366f1' } },
        ],
      }, true);
    }

    // 2. Sedes Donut
    const cSede = _ensureChart(_chartsTR, 'sede', 'trd-ch-sede');
    if (cSede) {
      const sd = data.sedes || [];
      const pal = ['#0ea5e9', '#6366f1', '#10b981', '#f59e0b', '#f43f5e', '#0d9488', '#8b5cf6', '#64748b'];
      cSede.setOption({
        tooltip: _baseTooltip({
          trigger: 'item',
          formatter: p => {
            const r = sd[p.dataIndex] || {};
            return `<div style="font-weight:800">${_esc(r.sede)}</div><div>Docs: <b>${_fmtN(r.docs)}</b> (${p.percent}%)</div><div>Unidades: <b>${_fmtN(Math.round(r.und || 0))}</b></div>${vc && r.usd != null ? `<div>Valor: <b>${_fmtUsd(r.usd)}</b></div>` : ''}<div style="font-size:10px;color:#0284c7;margin-top:4px">Clic para filtrar por sede</div>`;
          }
        }),
        legend: { bottom: 0, type: 'scroll', textStyle: { color: tc.text, fontSize: 10.5 } },
        series: [{
          type: 'pie', radius: ['45%', '72%'], center: ['50%', '44%'],
          itemStyle: { borderRadius: 6, borderColor: _isDark() ? '#0f172a' : '#fff', borderWidth: 2 },
          label: { show: true, formatter: '{b}\n{d}%', fontSize: 10, color: tc.text },
          data: sd.map((x, i) => ({ value: x.docs, name: x.sede, itemStyle: { color: pal[i % pal.length] } })),
        }],
      }, true);
      cSede.off('click');
      cSede.on('click', p => {
        const s = (sd[p.dataIndex] || {}).sede || '';
        _trDashState.uneg = (_trDashState.uneg === s) ? '' : s;
        cargarDashTR(false);
      });
    }

    // 3. Top 20 Corredores (Heatmap / Ranking / Sankey)
    _trLastData = data;
    _renderTrFlowChart(data);

    // 3b. Sede -> Almacen Destino (Barras apiladas)
    const cSD = _ensureChart(_chartsTR, 'sedeDest', 'trd-ch-sede-dest');
    if (cSD) {
      const sdM = data.sede_hacia_destino || { sedes: [], destinos: [], matrix: {} };
      const palD = ['#0284c7', '#0d9488', '#6366f1', '#f59e0b', '#10b981', '#e11d48', '#8b5cf6', '#94a3b8'];
      cSD.setOption({
        tooltip: _baseTooltip({ axisPointer: { type: 'shadow' } }),
        legend: { top: 0, type: 'scroll', textStyle: { color: tc.text, fontSize: 10.5 } },
        grid: { left: 54, right: 20, top: 34, bottom: 28 },
        xAxis: { type: 'category', data: sdM.sedes, axisLabel: { color: tc.text, fontSize: 10.5, fontWeight: 700 }, axisLine: { lineStyle: { color: tc.grid } } },
        yAxis: { type: 'value', name: 'Und.', splitLine: { lineStyle: { color: tc.grid, type: 'dashed' } }, axisLabel: { color: tc.muted, fontSize: 10 } },
        series: sdM.destinos.map((dCod, i) => ({
          name: dCod,
          type: 'bar',
          stack: 'sd',
          barMaxWidth: 46,
          itemStyle: { color: palD[i % palD.length], borderRadius: i === sdM.destinos.length - 1 ? [5, 5, 0, 0] : [0, 0, 0, 0] },
          data: (sdM.matrix && sdM.matrix[dCod]) || [],
        })),
      }, true);
      cSD.off('click');
      cSD.on('click', p => {
        const s = sdM.sedes[p.dataIndex] || '';
        if (s) { _trDashState.uneg = (_trDashState.uneg === s) ? '' : s; cargarDashTR(false); }
      });
    }

    // 4. Top 12 Asesores / Solicitantes
    const cCre = _ensureChart(_chartsTR, 'cre', 'trd-ch-cre');
    if (cCre) {
      const cr = (data.top_creadores || []).slice().reverse();
      cCre.setOption({
        tooltip: _baseTooltip({
          axisPointer: { type: 'shadow' },
          formatter: params => {
            const r = cr[params[0].dataIndex] || {};
            return `<div style="font-weight:800;margin-bottom:4px">${_esc(r.nombre)}</div>
              <div>Total: <b>${_fmtN(r.total)}</b> (Rec.: ${r.recibidas} · Cam.: ${r.en_camino} · RQ Pend.: ${r.rq_pend})</div>
              <div>Unidades: <b>${_fmtN(Math.round(r.und || 0))}</b></div>
              ${vc && r.usd != null ? `<div>Valor: <b>${_fmtUsd(r.usd)}</b></div>` : ''}
              <div style="font-size:10px;color:#0284c7;margin-top:4px">Clic para filtrar por esta persona</div>`;
          }
        }),
        legend: { top: 0, textStyle: { color: tc.text, fontSize: 11 } },
        grid: { left: 138, right: 38, top: 28, bottom: 16 },
        xAxis: { type: 'value', splitLine: { lineStyle: { color: tc.grid, type: 'dashed' } }, axisLabel: { color: tc.muted, fontSize: 10 } },
        yAxis: { type: 'category', data: cr.map(x => _shortName(x.nombre, 20)), axisLabel: { color: tc.text, fontSize: 10.5, fontWeight: 600 }, axisLine: { show: false }, axisTick: { show: false } },
        series: [
          { name: 'Recibidas', type: 'bar', stack: 'a', data: cr.map(x => x.recibidas), itemStyle: { color: '#10b981' }, barMaxWidth: 20 },
          { name: 'En Camino', type: 'bar', stack: 'a', data: cr.map(x => x.en_camino), itemStyle: { color: '#0ea5e9' }, barMaxWidth: 20 },
          { name: 'RQ Pend.', type: 'bar', stack: 'a', data: cr.map(x => x.rq_pend), itemStyle: { color: '#f59e0b', borderRadius: [0, 5, 5, 0] }, barMaxWidth: 20, label: { show: true, position: 'right', color: tc.text, fontSize: 10, fontWeight: 700, formatter: p => _fmtN((cr[p.dataIndex] || {}).total) } },
        ],
      }, true);
      cCre.off('click');
      cCre.on('click', p => {
        const nom = (cr[p.dataIndex] || {}).nombre || '';
        _trDashState.creador = (_trDashState.creador === nom) ? '' : nom;
        cargarDashTR(false);
      });
    }

    // 5. SLA por Ruta
    const cSla = _ensureChart(_chartsTR, 'sla', 'trd-ch-sla');
    if (cSla) {
      const rs = (data.rutas_sla || []).slice(0, 12).reverse();
      cSla.setOption({
        tooltip: _baseTooltip({
          axisPointer: { type: 'shadow' },
          formatter: params => {
            const r = rs[params[0].dataIndex] || {};
            return `<div style="font-weight:800">${_esc(r.ruta)}</div><div>Tiempo prom.: <b>${r.dias_prom} días</b></div><div>Docs: <b>${_fmtN(r.docs)}</b> · Und.: <b>${_fmtN(Math.round(r.und || 0))}</b></div>`;
          }
        }),
        grid: { left: 155, right: 44, top: 16, bottom: 18 },
        xAxis: { type: 'value', name: 'd', splitLine: { lineStyle: { color: tc.grid, type: 'dashed' } }, axisLabel: { color: tc.muted, fontSize: 10 } },
        yAxis: { type: 'category', data: rs.map(x => x.ruta), axisLabel: { color: tc.text, fontSize: 10, fontFamily: 'JetBrains Mono, monospace', fontWeight: 600 }, axisLine: { show: false }, axisTick: { show: false } },
        series: [{
          type: 'bar', barMaxWidth: 20,
          data: rs.map(x => ({
            value: x.dias_prom,
            itemStyle: { color: x.dias_prom > 7 ? '#f43f5e' : (x.dias_prom >= 3 ? '#f59e0b' : '#10b981'), borderRadius: [0, 5, 5, 0] },
          })),
          label: { show: true, position: 'right', color: tc.text, fontSize: 10, fontWeight: 700, formatter: '{c}d' },
        }],
      }, true);
    }

    // 6. Tabla Ejecutiva Top 25 SKUs Transferidos vs Venta Real Mensual
    _renderTablaSkusTr();
  }

  function _renderTrFlowChart(data) {
    const tc = _themeColors();
    const vc = Boolean(data.ver_costos);
    const ch = _ensureChart(_chartsTR, 'sankey', 'trd-ch-sankey');
    if (!ch) return;

    if (_trFlowMode === 'heatmap') {
      const hm = data.heatmap || { origs: [], dests: [], data: [] };
      const maxV = Math.max(10, ...hm.data.map(x => Number((x.value || [])[2] || 0)));
      ch.setOption({
        tooltip: _baseTooltip({
          trigger: 'item',
          formatter: p => {
            const d = p.data || {};
            if (!d.ruta) return '';
            return `<div style="font-weight:800;margin-bottom:3px">${_esc(d.ruta)}</div>
              <div>Unidades: <b>${_fmtN(Math.round((d.value || [])[2] || 0))}</b> · Docs: <b>${_fmtN(d.docs || 0)}</b></div>
              <div>Días prom.: <b>${d.dias_prom || 0}d</b> · Demoradas: <b>${d.dem_pct || 0}%</b></div>
              ${vc && d.usd != null ? `<div>Valor: <b>${_fmtUsd(d.usd)}</b></div>` : ''}`;
          }
        }),
        grid: { left: 106, right: 30, top: 18, bottom: 72 },
        xAxis: { type: 'category', data: hm.dests, name: 'Destino', nameLocation: 'middle', nameGap: 52, axisLabel: { color: tc.text, fontSize: 10, fontFamily: 'JetBrains Mono, monospace', fontWeight: 700, rotate: 24 }, splitArea: { show: true } },
        yAxis: { type: 'category', data: hm.origs, name: 'Origen', axisLabel: { color: tc.text, fontSize: 10, fontFamily: 'JetBrains Mono, monospace', fontWeight: 700 }, splitArea: { show: true } },
        visualMap: { min: 0, max: maxV, show: false, inRange: { color: ['#e0f2fe', '#38bdf8', '#0284c7', '#4f46e5', '#be123c'] } },
        series: [{
          type: 'heatmap',
          data: hm.data,
          label: { show: true, color: '#0f172a', fontSize: 9.8, fontWeight: 700, formatter: p => { const v = (p.data.value || [])[2] || 0; return v >= 1000 ? (v / 1000).toFixed(1) + 'k' : String(v); } },
          itemStyle: { borderColor: _isDark() ? '#0f172a' : '#fff', borderWidth: 2, borderRadius: 4 },
          emphasis: { itemStyle: { shadowBlur: 10, shadowColor: 'rgba(15,23,42,0.4)' } },
        }],
      }, true);
      return;
    }

    if (_trFlowMode === 'ranking') {
      const rr = (data.rutas_top20 || []).slice(0, 20).reverse();
      ch.setOption({
        tooltip: _baseTooltip({
          axisPointer: { type: 'shadow' },
          formatter: params => {
            const r = rr[params[0].dataIndex] || {};
            return `<div style="font-weight:800;margin-bottom:3px">${_esc(r.ruta)}</div>
              <div>Unidades: <b>${_fmtN(Math.round(r.und || 0))}</b> · Docs: <b>${_fmtN(r.docs || 0)}</b></div>
              <div>Días prom.: <b>${r.dias_prom || 0}d</b> · Demoradas: <b>${r.dem_pct || 0}%</b></div>
              ${vc && r.usd != null ? `<div>Valor: <b>${_fmtUsd(r.usd)}</b></div>` : ''}`;
          }
        }),
        grid: { left: 175, right: 68, top: 14, bottom: 20 },
        xAxis: { type: 'value', name: 'Und.', splitLine: { lineStyle: { color: tc.grid, type: 'dashed' } }, axisLabel: { color: tc.muted, fontSize: 10 } },
        yAxis: { type: 'category', data: rr.map(x => x.ruta), axisLabel: { color: tc.text, fontSize: 9.8, fontFamily: 'JetBrains Mono, monospace', fontWeight: 700 }, axisLine: { show: false }, axisTick: { show: false } },
        series: [{
          type: 'bar',
          barMaxWidth: 16,
          data: rr.map(x => ({
            value: x.und,
            itemStyle: { color: x.dias_prom > 7 ? '#f43f5e' : (x.dias_prom >= 3 ? '#0284c7' : '#10b981'), borderRadius: [0, 5, 5, 0] },
          })),
          label: { show: true, position: 'right', color: tc.text, fontSize: 9.5, fontWeight: 700, formatter: p => { const r = rr[p.dataIndex] || {}; return `${_fmtN(Math.round(r.und || 0))} (${r.docs} NT)`; } },
        }],
      }, true);
      return;
    }

    // Sankey Top 20
    const sk = data.sankey || { nodes: [], links: [] };
    ch.setOption({
      tooltip: _baseTooltip({
        trigger: 'item',
        formatter: p => {
          if (p.dataType === 'edge') {
            const d = p.data || {};
            return `<div style="font-weight:800;margin-bottom:3px">${_esc(d.source)} → ${_esc(d.target)}</div>
              <div>Unidades: <b>${_fmtN(Math.round(d.value || 0))}</b> · Docs: <b>${_fmtN(d.docs || 0)}</b></div>
              <div>Tiempo prom.: <b>${d.dias_prom || 0} días</b></div>
              ${vc && d.usd != null ? `<div>Valor: <b>${_fmtUsd(d.usd)}</b></div>` : ''}`;
          }
          return `<b>${_esc(p.name)}</b><br/>Volumen total: <b>${_fmtN(Math.round(p.value || 0))} und.</b>`;
        }
      }),
      series: sk.links && sk.links.length ? [{
        type: 'sankey',
        emphasis: { focus: 'adjacency' },
        left: 16, right: 135, top: 14, bottom: 14,
        nodeWidth: 16, nodeGap: 10,
        data: sk.nodes.map(n => ({ name: n.name, itemStyle: { color: n.name.startsWith('ORIG:') ? '#0284c7' : '#0d9488' } })),
        links: sk.links,
        lineStyle: { color: 'gradient', curveness: 0.45, opacity: 0.45 },
        label: { color: tc.text, fontSize: 10, fontWeight: 700 },
      }] : [],
    }, true);
  }

  function _renderTablaSkusTr() {
    if (!_trLastData) return;
    const thead = document.getElementById('trd-sku-head');
    const tbody = document.getElementById('trd-sku-body');
    if (!thead || !tbody) return;
    const vc = Boolean(_trLastData.ver_costos);
    const meses = _trLastData.meses_venta_hdr || [];
    const rowsAll = _trLastData.top_skus || [];

    const cols = [
      ['#', '', 'center'],
      ['SKU', 'sku', 'left'],
      ['Descripción', 'descripcion', 'left'],
      ['Línea', 'linea', 'left'],
      ['NTs', 'docs', 'right'],
      ['Und. Transf.', 'und', 'right'],
      ['Dest. Top', 'dest_top', 'center'],
      ...meses.map((m, mi) => [m.slice(2), `m_${mi}`, 'right']),
      ['Vend. 6m', 'vend_6m_und', 'right'],
      ['Prom./Mes', 'vend_prom_mes', 'right'],
      ['Rotación', 'ratio_transf_venta', 'center'],
      ...(vc ? [['Transf. USD', 'usd', 'right'], ['Venta 6m USD', 'vend_6m_usd', 'right']] : []),
    ];

    thead.innerHTML = '<tr>' + cols.map(([lbl, key, al]) => {
      const ico = key && _trSkuSort.col === key ? (_trSkuSort.dir === 'asc' ? ' ▲' : ' ▼') : '';
      return `<th ${key ? `data-trs-sort="${key}"` : ''} style="text-align:${al}">${lbl}${ico}</th>`;
    }).join('') + '</tr>';
    thead.querySelectorAll('[data-trs-sort]').forEach(th => {
      th.addEventListener('click', () => {
        const k = th.getAttribute('data-trs-sort');
        if (_trSkuSort.col === k) _trSkuSort.dir = _trSkuSort.dir === 'asc' ? 'desc' : 'asc';
        else { _trSkuSort.col = k; _trSkuSort.dir = 'desc'; }
        _renderTablaSkusTr();
      });
    });

    const filtered = rowsAll.filter(r => {
      if (!_trSkuSearch) return true;
      return `${r.sku} ${r.descripcion} ${r.linea} ${r.dest_top}`.toLowerCase().includes(_trSkuSearch);
    });
    const sorted = filtered.slice().sort((a, b) => {
      const k = _trSkuSort.col;
      const dir = _trSkuSort.dir === 'asc' ? 1 : -1;
      let va = a[k], vb = b[k];
      if (k.startsWith('m_')) {
        const idx = Number(k.slice(2));
        va = (a.meses_und || [])[idx] || 0;
        vb = (b.meses_und || [])[idx] || 0;
      }
      if (typeof va === 'number' && typeof vb === 'number') return (va - vb) * dir;
      return String(va || '').localeCompare(String(vb || ''), 'es') * dir;
    });

    if (!sorted.length) {
      tbody.innerHTML = `<tr><td colspan="${cols.length}" style="text-align:center;padding:24px;color:#94a3b8">Sin SKUs para mostrar.</td></tr>`;
      return;
    }

    tbody.innerHTML = sorted.map((r, i) => {
      const badge = r.alerta_rotacion === 'SIN_VENTA'
        ? '<span class="bi-badge-dhl">SIN VENTA</span>'
        : (r.alerta_rotacion === 'EXCESO'
          ? `<span class="bi-badge-aer">Exceso (${r.ratio_transf_venta}x)</span>`
          : `<span class="bi-badge-mar">OK (${r.ratio_transf_venta}x)</span>`);
      return `
        <tr>
          <td style="text-align:center;color:#94a3b8;font-weight:700">${i + 1}</td>
          <td><button type="button" data-trs-sku="${_esc(r.sku)}" class="trs-sku-btn" style="font-family:monospace;font-weight:800;color:#0369a1;background:none;border:none;cursor:pointer;padding:0">${_esc(r.sku)}</button></td>
          <td style="max-width:220px;overflow:hidden;text-overflow:ellipsis" title="${_esc(r.descripcion)}">${_esc(r.descripcion)}</td>
          <td style="font-size:10.5px;color:#64748b">${_esc(r.linea)}</td>
          <td style="text-align:right">${_fmtN(r.docs)}</td>
          <td style="text-align:right;font-weight:800;color:#0f766e">${_fmtN(Math.round(r.und || 0))}</td>
          <td style="text-align:center;font-family:monospace;font-size:10.5px;font-weight:700">${_esc(r.dest_top)}</td>
          ${(r.meses_und || []).map(mv => `<td style="text-align:right;color:${mv > 0 ? '#0f172a' : '#cbd5e1'}">${mv > 0 ? _fmtN(Math.round(mv)) : '-'}</td>`).join('')}
          <td style="text-align:right;font-weight:800;color:#4338ca">${_fmtN(Math.round(r.vend_6m_und || 0))}</td>
          <td style="text-align:right;font-weight:700">${_fmtN(r.vend_prom_mes || 0)}</td>
          <td style="text-align:center">${badge}</td>
          ${vc ? `<td style="text-align:right;color:#047857;font-weight:700">${_fmtUsd(r.usd)}</td><td style="text-align:right;color:#0369a1;font-weight:700">${_fmtUsd(r.vend_6m_usd)}</td>` : ''}
        </tr>`;
    }).join('');

    tbody.querySelectorAll('.trs-sku-btn').forEach(b => {
      b.addEventListener('click', () => {
        const sku = b.getAttribute('data-trs-sku');
        if (sku && typeof window.abrirConsultaItem === 'function') window.abrirConsultaItem(sku);
      });
    });
  }

  function _exportarCsvSkusTr() {
    if (!_trLastData || !(_trLastData.top_skus || []).length) return;
    const vc = Boolean(_trLastData.ver_costos);
    const meses = _trLastData.meses_venta_hdr || [];
    const hdr = ['SKU', 'Descripcion', 'Linea', 'NTs', 'Und_Transferidas', 'Destino_Top', ...meses.map(m => 'Venta_' + m), 'Venta_6m_Und', 'Prom_Mes', 'Rotacion', ...(vc ? ['Transf_USD', 'Venta_6m_USD'] : [])];
    const escCsv = v => `"${String(v == null ? '' : v).replace(/"/g, '""')}"`;
    const lines = [hdr.join(',')].concat(_trLastData.top_skus.map(r => [
      escCsv(r.sku), escCsv(r.descripcion), escCsv(r.linea), r.docs, r.und, escCsv(r.dest_top),
      ...(r.meses_und || []), r.vend_6m_und, r.vend_prom_mes, escCsv(r.alerta_rotacion),
      ...(vc ? [r.usd, r.vend_6m_usd] : [])
    ].join(',')));
    const blob = new Blob(['\uFEFF' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `Top_SKUs_Transito_vs_Venta_Mensual_${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(url);
  }

  // =========================================================================
  // TOGGLES PUBLICOS (cambian entre Tabla Operativa <-> Dashboard Analitico)
  // =========================================================================
  window.toggleDashboardOC = function (mostrar) {
    const host = document.getElementById('panel-ordenes-compra');
    if (!host) return;
    _ocDashOpen = (typeof mostrar === 'boolean') ? mostrar : !_ocDashOpen;
    const dash = _asegurarPanelDashOC();
    const btn = document.getElementById('oc-btn-dash');

    Array.from(host.children).forEach((el, idx) => {
      if (idx === 0) return; // mantener cabecera del modulo
      if (el.id === 'oc-dash-panel') return;
      el.classList.toggle('hidden', _ocDashOpen);
    });
    if (dash) dash.classList.toggle('hidden', !_ocDashOpen);
    if (btn) {
      btn.classList.toggle('active', _ocDashOpen);
      const sp = btn.querySelector('span');
      if (sp) sp.textContent = _ocDashOpen ? 'Volver a Tabla' : 'Dashboard Analítico';
    }
    if (_ocDashOpen) {
      cargarDashOC(false);
      setTimeout(() => _resizeAll(_chartsOC), 80);
    }
  };

  window.toggleDashboardTransito = function (mostrar) {
    const host = document.getElementById('panel-transito-almacenes');
    if (!host) return;
    _trDashOpen = (typeof mostrar === 'boolean') ? mostrar : !_trDashOpen;
    const dash = _asegurarPanelDashTR();
    const btn = document.getElementById('tr-btn-dash');

    Array.from(host.children).forEach((el, idx) => {
      if (idx === 0) return;
      if (el.id === 'tr-dash-panel') return;
      el.classList.toggle('hidden', _trDashOpen);
    });
    if (dash) dash.classList.toggle('hidden', !_trDashOpen);
    if (btn) {
      btn.classList.toggle('active', _trDashOpen);
      const sp = btn.querySelector('span');
      if (sp) sp.textContent = _trDashOpen ? 'Volver a Tabla' : 'Dashboard Analítico';
    }
    if (_trDashOpen) {
      cargarDashTR(false);
      setTimeout(() => _resizeAll(_chartsTR), 80);
    }
  };
})();
