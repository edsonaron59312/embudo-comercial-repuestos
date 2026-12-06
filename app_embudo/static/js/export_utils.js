(function () {
  function inyectarEstilosImpresion() {
    if (document.getElementById('tc-print-styles')) return;
    const style = document.createElement('style');
    style.id = 'tc-print-styles';
    style.textContent = `
      #tc-print-header { display: none; }
      @media print {
        @page { size: landscape; margin: 10mm; }
        body { background: #ffffff !important; -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }
        aside, nav, header button, .no-print, #tc-export-toolbar, #alerta-facturacion-drawer, #modal-radiografia { display: none !important; }
        main, #main-content, .main-content { margin: 0 !important; padding: 0 !important; width: 100% !important; max-width: 100% !important; }
        #tc-print-header {
          display: flex !important;
          justify-content: space-between;
          align-items: center;
          border-bottom: 2px solid #074F69;
          padding-bottom: 8px;
          margin-bottom: 12px;
        }
        table { width: 100% !important; border-collapse: collapse !important; font-size: 9px !important; page-break-inside: auto; }
        tr { page-break-inside: avoid; page-break-after: auto; }
        thead { display: table-header-group; }
        .overflow-x-auto, .overflow-auto { overflow: visible !important; }
      }
    `;
    document.head.appendChild(style);
  }

  function obtenerContextoModulo() {
    const h1 = document.querySelector('h1, h2');
    const titulo = (h1 && h1.textContent.trim()) ? h1.textContent.trim() : 'Embudo Comercial Repuestos';
    const selPer = document.querySelector('select[id*="periodo"], #filtro-periodo');
    const periodo = selPer ? selPer.value : '';
    const fechaImp = new Date().toLocaleString('es-PE');
    return { titulo, periodo, fechaImp };
  }

  function expandirSeccionTabla(trs) {
    const grid = [];
    trs.forEach((tr, rIdx) => {
      if (tr.offsetParent === null) return;
      if (!grid[rIdx]) grid[rIdx] = [];
      let cIdx = 0;
      const cells = Array.from(tr.children).filter(el => el.tagName === 'TH' || el.tagName === 'TD');
      cells.forEach(cell => {
        while (grid[rIdx][cIdx] !== undefined) cIdx++;
        const rs = Math.max(1, parseInt(cell.getAttribute('rowspan') || '1', 10));
        const cs = Math.max(1, parseInt(cell.getAttribute('colspan') || '1', 10));
        const txt = (cell.innerText || '').replace(/\s+/g, ' ').trim();
        for (let r = 0; r < rs; r++) {
          if (!grid[rIdx + r]) grid[rIdx + r] = [];
          for (let c = 0; c < cs; c++) {
            grid[rIdx + r][cIdx + c] = (r === 0 && c === 0) ? txt : '';
          }
        }
        cIdx += cs;
      });
    });
    return grid.filter(row => row && row.some(v => v !== undefined && v !== ''));
  }

  function construirEncabezados(tbl) {
    const theadTrs = Array.from(tbl.querySelectorAll('thead tr')).filter(tr => tr.offsetParent !== null);
    if (!theadTrs.length) return [];
    const grid = expandirSeccionTabla(theadTrs);
    const maxCols = Math.max(0, ...grid.map(r => r.length));
    const cols = [];
    for (let c = 0; c < maxCols; c++) {
      const partes = [];
      for (let r = 0; r < grid.length; r++) {
        const val = (grid[r][c] || '').trim();
        if (val && partes[partes.length - 1] !== val) partes.push(val);
      }
      cols.push(partes.join(' - ') || `Col_${c + 1}`);
    }
    return cols;
  }

  function extraerHojasVisibles() {
    const hojas = [];

    // Soporte dedicado para Visor de Cotizaciones (tarjetas en _vcListaFiltrada)
    const vcMarker = document.getElementById('vc-btn-reasignadas');
    if (vcMarker && vcMarker.offsetParent !== null && typeof _vcListaFiltrada !== 'undefined' && Array.isArray(_vcListaFiltrada) && _vcListaFiltrada.length) {
      const sample = _vcListaFiltrada[0] || {};
      const keys = Object.keys(sample).filter(k => {
        const v = sample[k];
        return v === null || v === undefined || (typeof v !== 'object' && typeof v !== 'function');
      });
      const columnas = keys.map(k => k.replace(/_/g, ' '));
      const filas = _vcListaFiltrada.map(item => keys.map(k => {
        const val = item[k];
        if (val === null || val === undefined) return '';
        if (typeof val === 'boolean') return val ? 'SI' : 'NO';
        return val;
      }));
      hojas.push({ nombre: 'Cotizaciones', columnas, filas });
    }
    const tablas = Array.from(document.querySelectorAll('table')).filter(t => {
      const rect = t.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0 && t.offsetParent !== null;
    });

    tablas.forEach((tbl, idx) => {
      const ths = construirEncabezados(tbl);
      if (!ths.length) return;

      const bodyTrs = Array.from(tbl.querySelectorAll('tbody tr'));
      const footTrs = Array.from(tbl.querySelectorAll('tfoot tr'));
      const filasBody = expandirSeccionTabla(bodyTrs);
      const filasFoot = expandirSeccionTabla(footTrs);
      const todas = [...filasBody, ...filasFoot];

      const maxCols = Math.max(ths.length, ...todas.map(r => r.length));
      while (ths.length < maxCols) ths.push(`Col_${ths.length + 1}`);
      const filasNorm = todas.map(r => {
        const out = r.slice(0, maxCols).map(v => v === undefined ? '' : v);
        while (out.length < maxCols) out.push('');
        return out;
      });

      if (filasNorm.length) {
        const cap = tbl.getAttribute('data-export-name') || tbl.id || `Tabla_${idx + 1}`;
        hojas.push({ nombre: cap.replace(/[^A-Za-z0-9_-]+/g, '_').slice(0, 28) || `Tabla_${idx + 1}`, columnas: ths, filas: filasNorm });
      }
    });

    if (!hojas.length) {
      const cards = Array.from(document.querySelectorAll('[data-cod-asesor], .vel-card')).filter(c => c.offsetParent !== null);
      if (cards.length) {
        const filas = cards.map(c => [c.innerText.replace(/\s+/g, ' ').trim()]);
        hojas.push({ nombre: 'Velocimetros', columnas: ['Resumen Asesor'], filas });
      }
    }
    return hojas;
  }

  async function exportarModuloActivoExcel() {
    const ctx = obtenerContextoModulo();
    const hojas = extraerHojasVisibles();
    if (!hojas.length) {
      if (typeof mostrarToast === 'function') mostrarToast('No hay tablas visibles para exportar en esta vista.', 'warn');
      else alert('No hay tablas visibles para exportar en esta vista.');
      return;
    }

    if (typeof mostrarToast === 'function') mostrarToast('Generando reporte Excel (.xlsx)...', 'info');
    try {
      const token = localStorage.getItem('tc_auth_token') || '';
      const headers = { 'Content-Type': 'application/json' };
      if (token) headers['Authorization'] = `Bearer ${token}`;

      const res = await fetch('/api/exportar_excel_modulo', {
        method: 'POST',
        headers,
        body: JSON.stringify({
          titulo: ctx.titulo,
          subtitulo: `Periodo: ${ctx.periodo || 'Actual'} | Emitido: ${ctx.fechaImp}`,
          nombre_archivo: `${ctx.titulo}_${ctx.periodo || 'actual'}`,
          hojas
        })
      });

      if (!res.ok) {
        const errTxt = await res.text();
        throw new Error(errTxt || `HTTP ${res.status}`);
      }

      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      const cleanName = ctx.titulo.replace(/[^A-Za-z0-9_-]+/g, '_').slice(0, 40);
      a.download = `${cleanName}_${ctx.periodo || 'reporte'}.xlsx`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      if (typeof mostrarToast === 'function') mostrarToast('Excel (.xlsx) descargado correctamente.', 'ok');
    } catch (err) {
      if (typeof mostrarToast === 'function') mostrarToast('Error al exportar Excel: ' + err.message, 'err');
      else alert('Error al exportar Excel: ' + err.message);
    }
  }

  function imprimirModuloActivoPDF() {
    inyectarEstilosImpresion();
    const ctx = obtenerContextoModulo();
    let hdr = document.getElementById('tc-print-header');
    if (!hdr) {
      hdr = document.createElement('div');
      hdr.id = 'tc-print-header';
      const main = document.querySelector('main') || document.body;
      main.prepend(hdr);
    }
    hdr.innerHTML = `
      <div>
        <div style="font-size:15px;font-weight:700;color:#074F69;">${ctx.titulo}</div>
        <div style="font-size:10px;color:#475569;">Embudo Repuestos | Periodo: ${ctx.periodo || 'Actual'}</div>
      </div>
      <div style="text-align:right;font-size:10px;color:#475569;">
        <div>Emitido: ${ctx.fechaImp}</div>
      </div>
    `;
    window.print();
  }

  function inyectarBotonesToolbar() {
    if (document.getElementById('tc-export-toolbar')) return;
    const btnSync = Array.from(document.querySelectorAll('button')).find(b => /Sincronizar Spring/i.test(b.textContent || ''));
    if (!btnSync || !btnSync.parentElement) return;

    const wrap = document.createElement('div');
    wrap.id = 'tc-export-toolbar';
    wrap.className = 'inline-flex items-center gap-1.5';
    wrap.innerHTML = `
      <button type="button" id="btn-global-excel" title="Exportar vista actual a Excel (.xlsx)"
        class="px-2.5 py-1.5 rounded-lg border border-emerald-600/30 bg-emerald-50 hover:bg-emerald-600 hover:text-white text-emerald-800 text-xs font-semibold transition-colors">
        Excel
      </button>
      <button type="button" id="btn-global-pdf" title="Imprimir o guardar vista actual en PDF"
        class="px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-800 hover:text-white text-slate-700 text-xs font-semibold transition-colors">
        PDF
      </button>
    `;
    btnSync.parentElement.insertBefore(wrap, btnSync);
    document.getElementById('btn-global-excel').addEventListener('click', exportarModuloActivoExcel);
    document.getElementById('btn-global-pdf').addEventListener('click', imprimirModuloActivoPDF);
  }

  window.exportarModuloActivoExcel = exportarModuloActivoExcel;
  window.imprimirModuloActivoPDF = imprimirModuloActivoPDF;

  document.addEventListener('DOMContentLoaded', () => {
    inyectarEstilosImpresion();
    inyectarBotonesToolbar();
    setTimeout(inyectarBotonesToolbar, 800);
  });
})();
