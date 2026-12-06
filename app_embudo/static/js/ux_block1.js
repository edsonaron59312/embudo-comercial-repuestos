/**
 * UX Block 1 — Experiencia Ejecutiva y Pulido Visual
 * - Skeleton Shimmer Loaders durante carga de KPIs
 * - Badges comparativos MoM % (Mes actual vs Mes anterior) en las 5 tarjetas KPI
 * - Ordenamiento inteligente por clic en columnas de tablas (respetando totales)
 * - Selector de densidad de tablas (Comoda / Compacta) persistido en localStorage
 * - Modo Presentacion Gerencial (1 clic) listo para reuniones o impresion PDF
 */
(function () {
  const DENSITY_KEY = 'tc_table_density';
  const KPI_IDS = ['kpi-cot-u', 'kpi-m-cot', 'kpi-ped-u', 'kpi-m-neto', 'kpi-nc-usd'];
  const MOM_SLOTS = [
    { id: 'kpi-mom-cot-u', field: 'cot_docs', invert: false, isUsd: false },
    { id: 'kpi-mom-m-cot', field: 'monto_cotizado_usd', invert: false, isUsd: true },
    { id: 'kpi-mom-ped-u', field: 'ped_docs', invert: false, isUsd: false },
    { id: 'kpi-mom-m-neto', field: 'monto_neto_post_nc_usd', invert: false, isUsd: true },
    { id: 'kpi-mom-nc-usd', field: 'monto_nc_usd', invert: true, isUsd: true },
  ];

  // ---------------------------------------------------------------------------
  // 1. SKELETON SHIMMER LOADERS EN KPIS
  // ---------------------------------------------------------------------------
  function setKpiSkeleton(activo) {
    KPI_IDS.forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.classList.toggle('tc-skeleton-loading', Boolean(activo));
    });
  }

  // ---------------------------------------------------------------------------
  // 2. COMPARATIVO MES VS MES ANTERIOR (MoM %) EN LAS 5 TARJETAS KPI
  // ---------------------------------------------------------------------------
  function ocultarBadgesMom() {
    MOM_SLOTS.forEach((s) => {
      const el = document.getElementById(s.id);
      if (el) {
        el.classList.add('hidden');
        el.textContent = '';
      }
    });
  }

  function _mesCorto(ym) {
    const names = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic'];
    const m = parseInt(String(ym || '').slice(5, 7), 10) - 1;
    return names[m] || ym;
  }

  async function actualizarComparativoMom() {
    const perSel = document.getElementById('f-periodo');
    const per = String(perSel ? perSel.value : '').trim();
    const diaVal = String(document.getElementById('f-dia')?.value || '').trim();

    // Solo mostrar MoM mensual cuando estamos viendo un mes completo YYYY_MM
    if (!/^\d{4}_\d{2}$/.test(per) || diaVal) {
      ocultarBadgesMom();
      return;
    }

    const qs = new URLSearchParams({
      ubi: (document.getElementById('f-ubi')?.value || '').trim(),
      zona: (document.getElementById('f-zona')?.value || '').trim(),
      estado_asesor: (document.getElementById('f-estado-ase')?.value || '').trim(),
      linea: (document.getElementById('f-linea')?.value || '').trim(),
      asesor: (document.getElementById('f-asesor')?.value || '').trim(),
      usuario: (document.getElementById('f-usuario')?.value || '').trim(),
      reglas: typeof aplicarReglas !== 'undefined' ? (aplicarReglas ? '1' : '0') : '1',
    });

    try {
      const res = await fetch('/api/historico?' + qs.toString());
      if (!res.ok) return;
      const data = await res.json();
      const series = (data && data.series) || [];
      const idx = series.findIndex((s) => s.periodo_key === per);
      if (idx <= 0) {
        ocultarBadgesMom();
        return;
      }

      const cur = series[idx];
      const prev = series[idx - 1];
      const prevLbl = _mesCorto(prev.mes);

      MOM_SLOTS.forEach((slot) => {
        const el = document.getElementById(slot.id);
        if (!el) return;
        const vCur = Math.abs(Number(cur[slot.field] || 0));
        const vPrev = Math.abs(Number(prev[slot.field] || 0));

        if (vPrev <= 0) {
          el.classList.add('hidden');
          return;
        }
        const pct = ((vCur - vPrev) / vPrev) * 100;
        const absPct = Math.abs(pct).toFixed(1);
        const arrow = pct > 0.2 ? '▲' : (pct < -0.2 ? '▼' : '•');
        const sign = pct > 0.2 ? '+' : (pct < -0.2 ? '-' : '');

        let cls = 'tc-mom-flat';
        if (pct > 0.2) cls = slot.invert ? 'tc-mom-down' : 'tc-mom-up';
        else if (pct < -0.2) cls = slot.invert ? 'tc-mom-up' : 'tc-mom-down';

        const prevFmt = slot.isUsd && typeof fmtUSD0 === 'function' ? fmtUSD0(vPrev) : String(Math.round(vPrev));
        el.className = `tc-mom-badge ${cls}`;
        el.textContent = `${arrow} ${sign}${absPct}% vs ${prevLbl}`;
        el.title = `${prevLbl}: ${prevFmt}`;
      });
    } catch {
      ocultarBadgesMom();
    }
  }

  // Envolver cargarDashboard para mostrar skeletons y refrescar MoM %
  const _origCargarDash = window.cargarDashboard;
  if (typeof _origCargarDash === 'function') {
    window.cargarDashboard = async function () {
      const kpiCot = document.getElementById('kpi-cot-u');
      const primerCarga = !kpiCot || kpiCot.textContent.trim() === '-';
      if (primerCarga) setKpiSkeleton(true);
      try {
        const out = await _origCargarDash.apply(this, arguments);
        setTimeout(actualizarComparativoMom, 60);
        return out;
      } finally {
        setKpiSkeleton(false);
      }
    };
  }

  // ---------------------------------------------------------------------------
  // 3. ORDENAMIENTO UNIVERSAL DE TABLAS POR CLIC EN ENCABEZADOS
  // ---------------------------------------------------------------------------
  function _parseCellValue(text) {
    const clean = String(text || '').trim();
    if (!clean || clean === '-' || clean === 'N/D') return { type: 'empty', val: '' };

    // Fechas ISO YYYY-MM-DD
    if (/^\d{4}-\d{2}-\d{2}/.test(clean)) {
      return { type: 'str', val: clean };
    }

    // Numeros, monedas ($ / S/) y porcentajes (%)
    const numNorm = clean
      .replace(/^S\/\s*/i, '')
      .replace(/US\$/gi, '')
      .replace(/[$,%\s]/g, '')
      .replace(/,/g, '');
    if (/^-?\d+(\.\d+)?$/.test(numNorm)) {
      return { type: 'num', val: parseFloat(numNorm) };
    }
    return { type: 'str', val: clean.toLowerCase() };
  }

  function _esFilaTotal(tr) {
    const cls = String(tr.className || '');
    if (cls.includes('bg-slate-900') || cls.includes('bg-brand-dark') || cls.includes('bg-slate-200')) {
      return true;
    }
    const firstTxt = (tr.cells && tr.cells[0] ? tr.cells[0].textContent : '').trim().toUpperCase();
    return firstTxt.startsWith('TOTAL') || firstTxt.startsWith('SUBTOTAL');
  }

  function _marcarTablasOrdenables() {
    document.querySelectorAll('table').forEach((tbl) => {
      if (tbl.dataset.noSort === '1') return;
      const thead = tbl.tHead;
      if (!thead || thead.rows.length !== 1) return;
      const ths = Array.from(thead.rows[0].cells);
      if (ths.some((th) => th.colSpan > 1 || th.rowSpan > 1)) return;
      ths.forEach((th) => {
        if (!th.hasAttribute('data-tc-sortable') && th.textContent.trim()) {
          th.setAttribute('data-tc-sortable', '1');
          if (!th.title) th.title = 'Clic para ordenar';
        }
      });
    });
  }

  document.addEventListener('click', (e) => {
    const th = e.target.closest('table thead th[data-tc-sortable="1"]');
    if (!th) return;
    const tbl = th.closest('table');
    if (!tbl || !tbl.tBodies || !tbl.tBodies.length) return;

    const tbody = tbl.tBodies[0];
    const rows = Array.from(tbody.rows);
    if (rows.length <= 1) return;

    const colIdx = th.cellIndex;
    const curDir = th.getAttribute('data-tc-sort');
    const nextDir = curDir === 'desc' ? 'asc' : 'desc';

    Array.from(th.parentElement.cells).forEach((c) => c.removeAttribute('data-tc-sort'));
    th.setAttribute('data-tc-sort', nextDir);

    const sortableRows = [];
    const pinnedFooterRows = [];
    rows.forEach((r) => {
      if (_esFilaTotal(r)) pinnedFooterRows.push(r);
      else sortableRows.push(r);
    });

    sortableRows.sort((a, b) => {
      const ca = a.cells[colIdx] ? _parseCellValue(a.cells[colIdx].textContent) : { type: 'empty', val: '' };
      const cb = b.cells[colIdx] ? _parseCellValue(b.cells[colIdx].textContent) : { type: 'empty', val: '' };
      if (ca.type === 'empty' && cb.type === 'empty') return 0;
      if (ca.type === 'empty') return 1;
      if (cb.type === 'empty') return -1;

      let cmp = 0;
      if (ca.type === 'num' && cb.type === 'num') {
        cmp = ca.val - cb.val;
      } else {
        cmp = String(ca.val).localeCompare(String(cb.val), 'es', { numeric: true });
      }
      return nextDir === 'asc' ? cmp : -cmp;
    });

    const frag = document.createDocumentFragment();
    sortableRows.forEach((r) => frag.appendChild(r));
    pinnedFooterRows.forEach((r) => frag.appendChild(r));
    tbody.appendChild(frag);
  });

  // Observar tablas generadas dinamicamente para activar ordenamiento automatico
  const _tblObserver = new MutationObserver(() => _marcarTablasOrdenables());

  // ---------------------------------------------------------------------------
  // 4. DENSIDAD DE TABLAS (COMODA / COMPACTA)
  // ---------------------------------------------------------------------------
  function aplicarDensidad(modo) {
    const compacta = modo === 'compact';
    document.documentElement.classList.toggle('tc-density-compact', compacta);
    const lbl = document.getElementById('lbl-density-mode');
    if (lbl) lbl.textContent = compacta ? 'Compacta' : 'Comoda';
  }

  window.toggleDensidadTablas = function () {
    const actual = localStorage.getItem(DENSITY_KEY) === 'compact' ? 'comfortable' : 'compact';
    localStorage.setItem(DENSITY_KEY, actual);
    aplicarDensidad(actual);
  };

  // ---------------------------------------------------------------------------
  // 5. MODO PRESENTACION GERENCIAL (1 CLIC)
  // ---------------------------------------------------------------------------
  function _ensurePresentationBar() {
    let bar = document.getElementById('tc-presentation-bar');
    if (bar) return bar;
    bar = document.createElement('div');
    bar.id = 'tc-presentation-bar';
    bar.className = 'hidden px-5 py-2.5 flex flex-wrap items-center justify-between gap-3 no-print';
    bar.innerHTML = `
      <div class="flex items-center gap-3 min-w-0">
        <span class="px-2 py-0.5 rounded bg-sky-400/20 border border-sky-300/30 text-sky-200 text-[10px] font-bold uppercase tracking-wider">Modo Presentacion</span>
        <span id="tc-pres-title" class="text-sm font-bold truncate">Tablero Ejecutivo</span>
        <span id="tc-pres-periodo" class="text-xs font-mono text-sky-200"></span>
      </div>
      <div class="flex items-center gap-2 shrink-0">
        <button type="button" onclick="window.print()" class="px-3 py-1.5 rounded-lg text-xs font-semibold bg-white/15 hover:bg-white/25 text-white border border-white/20 transition">Imprimir / PDF</button>
        <button type="button" onclick="window.toggleModoPresentacion(false)" class="px-3 py-1.5 rounded-lg text-xs font-bold bg-rose-500 hover:bg-rose-600 text-white transition">Salir (Esc)</button>
      </div>
    `;
    document.body.appendChild(bar);
    return bar;
  }

  window.toggleModoPresentacion = function (forzarEstado) {
    const activo = typeof forzarEstado === 'boolean'
      ? forzarEstado
      : !document.documentElement.classList.contains('tc-presentation-mode');

    document.documentElement.classList.toggle('tc-presentation-mode', activo);
    const bar = _ensurePresentationBar();
    bar.classList.toggle('hidden', !activo);

    if (activo) {
      const tit = document.getElementById('page-title')?.textContent || 'Embudo Comercial';
      const perSel = document.getElementById('f-periodo');
      const perTxt = perSel && perSel.selectedIndex >= 0 ? perSel.options[perSel.selectedIndex].textContent : '';
      const elT = document.getElementById('tc-pres-title');
      const elP = document.getElementById('tc-pres-periodo');
      if (elT) elT.textContent = tit;
      if (elP) elP.textContent = perTxt ? `· ${perTxt}` : '';
    }

    setTimeout(() => {
      if (typeof charts === 'object' && charts) {
        Object.values(charts).forEach((c) => c && typeof c.resize === 'function' && c.resize());
      }
    }, 120);
  };

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && document.documentElement.classList.contains('tc-presentation-mode')) {
      window.toggleModoPresentacion(false);
    }
  });

  // Inicializacion
  function initBlock1() {
    aplicarDensidad(localStorage.getItem(DENSITY_KEY) || 'comfortable');
    _marcarTablasOrdenables();
    const mainEl = document.querySelector('main');
    if (mainEl) {
      _tblObserver.observe(mainEl, { childList: true, subtree: true });
    }
    setTimeout(actualizarComparativoMom, 900);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initBlock1);
  } else {
    initBlock1();
  }
})();
