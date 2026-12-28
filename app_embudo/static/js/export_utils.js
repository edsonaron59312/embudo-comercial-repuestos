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

  function _val(id) {
    const el = document.getElementById(id);
    return el ? String(el.value || '').trim() : '';
  }

  function _usuarioPuedeVerCostos() {
    try {
      const u = JSON.parse(localStorage.getItem('tc_auth_user') || 'null');
      if (u && u.permisos && typeof u.permisos.ver_costos === 'boolean') return u.permisos.ver_costos;
      const r = String((u && u.rol) || '').toUpperCase();
      return r === 'ADMIN_MAESTRO' || r === 'GERENCIA_REPUESTOS';
    } catch (_) {
      return false;
    }
  }

  function obtenerContextoModulo() {
    const h1 = document.getElementById('page-title') || document.querySelector('h1, h2');
    const titulo = (h1 && h1.textContent.trim()) ? h1.textContent.trim() : 'TRACTO PULSO · Inteligencia Comercial';
    const selPer = document.getElementById('f-periodo') || document.querySelector('select[id*="periodo"], #filtro-periodo');
    const periodo = selPer ? String(selPer.value || '').trim() : '';
    const periodoLbl = (selPer && selPer.selectedIndex >= 0 && selPer.options[selPer.selectedIndex])
      ? selPer.options[selPer.selectedIndex].textContent.trim()
      : (periodo || 'Actual');
    const fechaImp = new Date().toLocaleString('es-PE');

    const filtros = [`Periodo: ${periodoLbl}`];
    const dia = (typeof fechaFiltro !== 'undefined' && fechaFiltro) ? String(fechaFiltro).trim() : _val('f-dia');
    const corteAct = (typeof corteHastaFiltro !== 'undefined' && corteHastaFiltro) ? String(corteHastaFiltro).trim() : _val('f-corte-hasta');
    if (dia) filtros.push(`Fecha: ${dia.includes('..') ? dia.replace('..', ' al ') : dia}`);
    else if (corteAct) filtros.push(`Corte Acumulado: al ${corteAct} (Meta Mes 100%)`);
    if (_val('f-ubi')) filtros.push(`Ubi: ${_val('f-ubi')}`);
    if (_val('f-zona')) filtros.push(`Sede: ${_val('f-zona')}`);
    if (_val('f-estado-ase')) filtros.push(`Estado: ${_val('f-estado-ase')}`);
    if (_val('f-asesor')) filtros.push(`Asesor: ${_val('f-asesor')}`);
    if (_val('f-usuario')) filtros.push(`Cotizador: ${_val('f-usuario')}`);
    if (_val('f-linea')) filtros.push(`Linea: ${_val('f-linea')}`);
    const reglasOn = (typeof aplicarReglas !== 'undefined') ? Boolean(aplicarReglas) : true;
    filtros.push(`Reglas Negocio: ${reglasOn ? 'ON' : 'OFF'}`);

    const vAct = (typeof vistaActual !== 'undefined') ? vistaActual : 'general';
    if (vAct === 'general') {
      if (_val('f-estatus-doc')) filtros.push(`Estatus Doc: ${_val('f-estatus-doc')}`);
      if (_val('f-buscar-doc')) filtros.push(`Buscar Doc: ${_val('f-buscar-doc')}`);
    } else if (vAct === 'estado15d') {
      if (_val('f-sem-cartera')) filtros.push(`Semaforo: ${_val('f-sem-cartera')}`);
      if (_val('f-buscar-cartera')) filtros.push(`Buscar Cartera: ${_val('f-buscar-cartera')}`);
    } else if (vAct === 'promociones') {
      if (_val('f-promo-aceite')) filtros.push(`Filtro Aceite: ${_val('f-promo-aceite')}`);
      if (_val('f-promo-buscar')) filtros.push(`Buscar Promo: ${_val('f-promo-buscar')}`);
    }

    return {
      titulo,
      periodo,
      periodoLbl,
      fechaImp,
      subtituloFiltros: filtros.join('   •   '),
    };
  }

  function _textoCeldaLimpia(cell) {
    if (!cell) return '';
    if (cell.tagName === 'TH' || !cell.querySelector('button, .no-export')) {
      return (cell.innerText || '').replace(/[▲▼↕]/g, '').replace(/\s+/g, ' ').trim();
    }
    const clone = cell.cloneNode(true);
    clone.querySelectorAll('button, .no-export, svg').forEach(el => el.remove());
    return (clone.textContent || '').replace(/\s+/g, ' ').trim();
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
        const txt = _textoCeldaLimpia(cell);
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

  function _nombreAmigableTabla(tbl, idx) {
    const attrName = tbl.getAttribute('data-export-name');
    if (attrName) return attrName;
    if (tbl.id) return tbl.id;
    const tb = tbl.querySelector('tbody[id]');
    const mapTbody = {
      'tbl-resumen-persona': (typeof dimResumen !== 'undefined' && dimResumen === 'usuario') ? 'Resumen_Por_Cotizador' : 'Resumen_Por_Asesor',
      'tbody-embudo-dia': 'Embudo_Diario',
      'tbody-docs': (typeof tabActiva !== 'undefined') ? `Vista_Previa_${tabActiva}` : 'Documentos',
      'tbody-cohorte': 'Cohorte_Cotizaciones_15d',
      'tbody-gestion': 'Gestion_Pedidos_15d',
      'tbody-por-vencer': 'Cartera_Vigente_Por_Vencer',
      'tbody-promo-asesor': 'Promos_Por_Asesor',
      'tbody-promo-docs': 'Detalle_Pedidos_Promo',
      'comp-tbody': 'Comprobantes_Electronicos',
      'tbody-clientes-maestra': 'Cartera_Clientes',
    };
    if (tb && mapTbody[tb.id]) return mapTbody[tb.id];
    const secH = tbl.closest('section, .bg-white')?.querySelector('h2, h3');
    if (secH && secH.textContent.trim()) {
      return secH.textContent.trim().slice(0, 28);
    }
    return `Tabla_${idx + 1}`;
  }

  const _ACTION_COL_HEADERS = new Set(['DETALLE', 'DOC', 'PDF', 'ACCION', 'ACCIONES', 'VER']);

  function extraerHojasVisibles() {
    const hojas = [];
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

      // Filtrar columnas que son solo botones de accion (Detalle, Doc, PDF, Acciones)
      const keepIdxs = [];
      for (let c = 0; c < maxCols; c++) {
        const hUp = String(ths[c] || '').trim().toUpperCase();
        if (_ACTION_COL_HEADERS.has(hUp)) continue;
        keepIdxs.push(c);
      }
      if (!keepIdxs.length) return;

      const colsLimpias = keepIdxs.map(c => ths[c]);
      const filasNorm = todas.map(r => keepIdxs.map(c => (r[c] === undefined ? '' : r[c])));

      if (filasNorm.length) {
        const cap = _nombreAmigableTabla(tbl, idx);
        hojas.push({
          nombre: cap.replace(/[^A-Za-z0-9_-]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 28) || `Tabla_${idx + 1}`,
          columnas: colsLimpias,
          filas: filasNorm,
        });
      }
    });

    return hojas;
  }

  function construirHojaVelocimetros() {
    if (typeof lastData === 'undefined' || !lastData || !Array.isArray(lastData.resumen_asesores)) return null;
    const excl = new Set(['001', '030', '947']);
    const allRaw = lastData.resumen_asesores.filter(r => !excl.has(String(r.Cod_Asesor_Norm || '').trim()));
    let lista = (typeof _aplicarCuotaNuevoVel === 'function') ? _aplicarCuotaNuevoVel(allRaw, lastData.resumen_asesores) : allRaw.slice();

    const ubiSel = (typeof velUbiActiva !== 'undefined' && velUbiActiva) ? velUbiActiva : 'TODAS';
    if (ubiSel !== 'TODAS') {
      lista = lista.filter(r => String(r.Ubi || '').toUpperCase() === ubiSel);
    }
    const estSel = (typeof velFiltroEstado !== 'undefined') ? velFiltroEstado : 'todos';
    lista = lista.filter(r => {
      const fac = r.Oficial_Activo ? Number(r.Oficial_Venta_Neta_USD || 0) : Number(r.Neto_Post_NC_USD || 0);
      const meta = Number(r.Meta_Mes_USD || r.Oficial_Cuota_USD || 0);
      if (meta <= 0 && fac <= 0) return false;
      const pct = meta > 0 ? (fac / meta * 100) : 0;
      if (estSel === 'cumplidos') return pct >= 100;
      if (estSel === 'riesgo') return meta > 0 && pct < 85;
      return true;
    });

    const ord = (typeof velOrden !== 'undefined') ? velOrden : 'facturado';
    lista.sort((a, b) => {
      const fa = a.Oficial_Activo ? Number(a.Oficial_Venta_Neta_USD || 0) : Number(a.Neto_Post_NC_USD || 0);
      const fb = b.Oficial_Activo ? Number(b.Oficial_Venta_Neta_USD || 0) : Number(b.Neto_Post_NC_USD || 0);
      const ma = Number(a.Meta_Mes_USD || a.Oficial_Cuota_USD || 0);
      const mb = Number(b.Meta_Mes_USD || b.Oficial_Cuota_USD || 0);
      if (ord === 'avance') return (mb > 0 ? fb / mb : 0) - (ma > 0 ? fa / ma : 0);
      if (ord === 'brecha') return (mb - fb) - (ma - fa);
      return fb - fa;
    });

    if (!lista.length) return null;
    const verMg = _usuarioPuedeVerCostos();
    const columnas = [
      'Cod', 'Asesor Comercial', 'Region', 'Sede', 'Cotizaciones', 'Monto Cotizado USD',
      'Pedidos', 'Pendientes', 'Facturado Neto USD', 'Meta Esperada Corte USD',
      'Meta Mes USD', '% Avance Meta', 'Brecha vs Meta USD',
    ];
    if (verMg) columnas.push('% Margen Real', 'Meta Margen %');

    let totCot = 0, totMCot = 0, totPed = 0, totPend = 0, totFac = 0, totEsp = 0, totMeta = 0;
    const filas = lista.map(r => {
      const fac = r.Oficial_Activo ? Number(r.Oficial_Venta_Neta_USD || 0) : Number(r.Neto_Post_NC_USD || 0);
      const meta = Number(r.Meta_Mes_USD || r.Oficial_Cuota_USD || 0);
      const esp = Number(r.Meta_Esperada_USD || 0);
      const pct = meta > 0 ? (fac / meta * 100) : 0;
      const brecha = fac - meta;

      totCot += Number(r.Cotizaciones || 0);
      totMCot += Number(r.Monto_Cotizado_USD || 0);
      totPed += Number(r.Pedidos || 0);
      totPend += Number(r.Ped_Pendientes || 0);
      totFac += fac;
      totEsp += esp;
      totMeta += meta;

      const row = [
        String(r.Cod_Asesor_Norm || ''),
        String(r.Asesor || ''),
        String(r.Ubi || ''),
        String(r.Zona || ''),
        Number(r.Cotizaciones || 0),
        Number(Number(r.Monto_Cotizado_USD || 0).toFixed(2)),
        Number(r.Pedidos || 0),
        Number(r.Ped_Pendientes || 0),
        Number(fac.toFixed(2)),
        Number(esp.toFixed(2)),
        Number(meta.toFixed(2)),
        meta > 0 ? `${pct.toFixed(1)}%` : '-',
        Number(brecha.toFixed(2)),
      ];
      if (verMg) {
        const mg = (r.Oficial_Margen_Pct !== undefined && r.Oficial_Margen_Pct !== null && Number(r.Oficial_Margen_Pct) !== 0)
          ? Number(r.Oficial_Margen_Pct)
          : Number(r.Margen_Pct || 0);
        const metaMg = Number(r.Meta_Mg_Pct || (typeof META_MG_INDIV_VEL !== 'undefined' && META_MG_INDIV_VEL[r.Cod_Asesor_Norm]) || 40);
        row.push(fac > 0 ? `${mg.toFixed(2)}%` : '-', `${metaMg.toFixed(1)}%`);
      }
      return row;
    });

    const pctTot = totMeta > 0 ? (totFac / totMeta * 100).toFixed(1) + '%' : '-';
    const totRow = [
      '', `TOTAL ZONA ${ubiSel} (${lista.length} asesores)`, '', '',
      totCot, Number(totMCot.toFixed(2)), totPed, totPend,
      Number(totFac.toFixed(2)), Number(totEsp.toFixed(2)), Number(totMeta.toFixed(2)),
      pctTot, Number((totFac - totMeta).toFixed(2)),
    ];
    if (verMg) totRow.push('', '40.0%');
    filas.push(totRow);

    return {
      ubiSel,
      estSel,
      hoja: {
        nombre: `Velocimetros_${ubiSel}`,
        kpis_texto: `RESUMEN EJECUTIVO   |   Zona: ${ubiSel} (${lista.length} asesores)   |   Facturado Neto: $${totFac.toLocaleString('en-US', { maximumFractionDigits: 0 })}   |   Meta Mes: $${totMeta.toLocaleString('en-US', { maximumFractionDigits: 0 })}   |   Avance: ${pctTot}`,
        columnas,
        filas,
      },
    };
  }

  async function enviarPayloadExcelModulo(payload) {
    if (typeof mostrarToast === 'function') mostrarToast('Generando reporte Excel (.xlsx)...', 'info');
    try {
      const token = localStorage.getItem('tc_auth_token') || '';
      const headers = { 'Content-Type': 'application/json' };
      if (token) headers['Authorization'] = `Bearer ${token}`;

      const res = await fetch('/api/exportar_excel_modulo', {
        method: 'POST',
        headers,
        credentials: 'same-origin',
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const errTxt = await res.text();
        throw new Error(errTxt || `HTTP ${res.status}`);
      }

      const disp = res.headers.get('Content-Disposition') || '';
      const mFn = disp.match(/filename\*?=(?:UTF-8''|"?)([^";]+)/i);
      const fallback = String(payload.nombre_archivo || 'Reporte_Embudo').replace(/[^A-Za-z0-9_-]+/g, '_').slice(0, 50) + '.xlsx';
      const fileName = (mFn && mFn[1]) ? decodeURIComponent(mFn[1].replace(/"/g, '').trim()) : fallback;

      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = fileName;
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

  async function _descargarEndpointDocumentosXlsx(endpointPath, labelTipo, opts = {}) {
    const selPer = document.getElementById('f-periodo');
    const periodo = selPer ? String(selPer.value || '').trim() : '';
    const periodoLbl = (selPer && selPer.selectedIndex >= 0 && selPer.options[selPer.selectedIndex])
      ? selPer.options[selPer.selectedIndex].textContent.trim()
      : (periodo || 'Actual');
    const diaRaw = (typeof fechaFiltro !== 'undefined' && fechaFiltro)
      ? String(fechaFiltro).trim()
      : _val('f-dia');
    const corteAct = (typeof corteHastaFiltro !== 'undefined' && corteHastaFiltro)
      ? String(corteHastaFiltro).trim()
      : _val('f-corte-hasta');
    const dia = diaRaw || (corteAct && /^\d{4}[_-]\d{2}$/.test(periodo) ? `${periodo.replace('_', '-')}-01..${corteAct}` : '');

    const source = opts.source || ((typeof vistaActual !== 'undefined' && vistaActual === 'cotizaciones') ? 'cotizaciones' : 'general');
    let estatus = '';
    let grupoEstatus = '';
    let q = '';
    let orden = 'fecha_desc';
    let soloReasig = '0';

    if (source === 'cotizaciones') {
      estatus = _val('vc-estatus');
      grupoEstatus = (typeof window._vcGrupoEstatusActivo !== 'undefined') ? String(window._vcGrupoEstatusActivo || '') : '';
      q = _val('vc-buscar');
      orden = _val('vc-orden') || 'fecha_desc';
      soloReasig = (typeof _vcSoloReasignadas !== 'undefined' && _vcSoloReasignadas) ? '1' : '0';
    } else if (source === 'general') {
      estatus = _val('f-estatus-doc');
      q = _val('f-buscar-doc');
    }
    if (opts && opts.qOverride) {
      q = String(opts.qOverride).trim();
      estatus = '';
      grupoEstatus = '';
      soloReasig = '0';
    }

    const qs = new URLSearchParams({
      periodo,
      dia,
      ubi: _val('f-ubi'),
      zona: _val('f-zona'),
      estado_asesor: _val('f-estado-ase'),
      linea: _val('f-linea'),
      asesor: _val('f-asesor'),
      usuario: _val('f-usuario'),
      reglas: (typeof aplicarReglas !== 'undefined') ? (aplicarReglas ? '1' : '0') : '1',
      grupo_estatus: grupoEstatus,
      estatus,
      q,
      solo_reasignadas: soloReasig,
      orden,
    });

    if (typeof mostrarToast === 'function') {
      mostrarToast(`Generando Excel completo de ${labelTipo} (${periodoLbl})...`, 'info');
    }
    try {
      const token = localStorage.getItem('tc_auth_token') || '';
      const headers = {};
      if (token) headers['Authorization'] = `Bearer ${token}`;

      const res = await fetch(`${endpointPath}?${qs.toString()}`, {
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
      const cleanPer = (periodo || 'actual').replace(/[^A-Za-z0-9_-]+/g, '_');
      const fileName = (mFn && mFn[1]) ? decodeURIComponent(mFn[1].replace(/"/g, '').trim()) : `${labelTipo}_${cleanPer}.xlsx`;

      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = fileName;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      if (typeof mostrarToast === 'function') {
        mostrarToast(`Excel de ${labelTipo} (${periodoLbl}) descargado.`, 'ok');
      }
    } catch (err) {
      if (typeof mostrarToast === 'function') mostrarToast(`Error al exportar ${labelTipo}: ` + err.message, 'err');
      else alert(`Error al exportar ${labelTipo}: ` + err.message);
    }
  }

  async function descargarCotizacionesExcelCompleto(opts = {}) {
    return await _descargarEndpointDocumentosXlsx('/api/exportar_cotizaciones_xlsx', 'cotizaciones', opts);
  }

  async function descargarPedidosExcelCompleto(opts = {}) {
    return await _descargarEndpointDocumentosXlsx('/api/exportar_pedidos_xlsx', 'pedidos', opts);
  }

  async function exportarTabDocumentosGeneralExcel() {
    const tAct = (typeof tabActiva !== 'undefined') ? tabActiva : 'pedidos';
    if (tAct === 'cotizaciones') {
      return await descargarCotizacionesExcelCompleto({ source: 'general' });
    }
    return await descargarPedidosExcelCompleto({ source: 'general' });
  }

  async function exportarModuloActivoExcel() {
    // 1. Panel flotante Radar Margen Diario tiene prioridad absoluta si esta abierto
    const radarPanel = document.getElementById('panel-radar-margen');
    if (radarPanel && !radarPanel.classList.contains('hidden') && typeof window.exportarRadarMargenExcel === 'function') {
      return await window.exportarRadarMargenExcel();
    }

    const vAct = (typeof vistaActual !== 'undefined') ? vistaActual : 'general';

    // 2. Modulos con exportadores dedicados sin limite de paginacion/DOM
    const salPanel = document.getElementById('panel-salidas-diarias');
    if ((vAct === 'salidas_diarias' || (salPanel && !salPanel.classList.contains('hidden'))) && typeof window.exportarSalidasDiariasExcel === 'function') {
      return await window.exportarSalidasDiariasExcel();
    }
    const transPanel = document.getElementById('panel-transito-almacenes');
    if ((vAct === 'transito_almacenes' || (transPanel && !transPanel.classList.contains('hidden'))) && typeof window.exportarTransitoAlmacenesExcel === 'function') {
      return await window.exportarTransitoAlmacenesExcel();
    }
    const ocPanel = document.getElementById('panel-ordenes-compra');
    if ((vAct === 'ordenes_compra' || (ocPanel && !ocPanel.classList.contains('hidden'))) && typeof window.exportarOrdenesCompraExcel === 'function') {
      return await window.exportarOrdenesCompraExcel();
    }
    if (vAct === 'cotizaciones') {
      return await descargarCotizacionesExcelCompleto({ source: 'cotizaciones' });
    }
    if (vAct === 'comprobantes' && typeof window.exportarComprobantesExcel === 'function') {
      return await window.exportarComprobantesExcel();
    }
    if (vAct === 'historico' && typeof subvistaHistoricoActiva !== 'undefined' && subvistaHistoricoActiva === 'diario' && typeof window.exportarPulsoDiarioExcel === 'function') {
      return await window.exportarPulsoDiarioExcel();
    }

    // 3. Sincronizar estado pendiente si el usuario acaba de cambiar el periodo u otro filtro
    if (window._dashLoadPromise) {
      try { await window._dashLoadPromise; } catch (_) {}
    }
    const selP = document.getElementById('f-periodo');
    if (
      selP && selP.value &&
      typeof lastData !== 'undefined' &&
      (!lastData || lastData.periodo !== selP.value) &&
      typeof window.cargarDashboard === 'function'
    ) {
      try { await window.cargarDashboard(); } catch (_) {}
    }

    if (vAct === 'clientes' && typeof window.exportarClientesExcel === 'function') {
      return await window.exportarClientesExcel();
    }
    if (vAct === 'rentabilidad' && typeof window.exportarRentabilidadCSV === 'function') {
      return await window.exportarRentabilidadCSV();
    }
    if (vAct === 'velocimetros') {
      const ctxV = obtenerContextoModulo();
      const velPack = construirHojaVelocimetros();
      if (!velPack) {
        if (typeof mostrarToast === 'function') mostrarToast('No hay velocimetros para los filtros actuales.', 'warn');
        return;
      }
      const subV = `${ctxV.subtituloFiltros}   •   Region Vista: ${velPack.ubiSel}   •   Filtro Avance: ${velPack.estSel}`;
      return await enviarPayloadExcelModulo({
        titulo: ctxV.titulo,
        subtitulo: subV,
        nombre_archivo: `Velocimetros_Asesores_${ctxV.periodo || 'actual'}_${velPack.ubiSel}`,
        hojas: [velPack.hoja],
      });
    }

    // 4. Vistas tabulares generales (Tablero General, Calendario, Control 15d, Historico, Promociones, Admin, etc.)
    const ctx = obtenerContextoModulo();
    const hojas = extraerHojasVisibles();
    if (!hojas.length) {
      if (typeof mostrarToast === 'function') mostrarToast('No hay tablas visibles para exportar en esta vista.', 'warn');
      else alert('No hay tablas visibles para exportar en esta vista.');
      return;
    }

    await enviarPayloadExcelModulo({
      titulo: ctx.titulo,
      subtitulo: `${ctx.subtituloFiltros}   •   Emitido: ${ctx.fechaImp}`,
      nombre_archivo: `${ctx.titulo}_${ctx.periodo || 'actual'}`,
      hojas,
    });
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
        <div style="font-size:10px;color:#475569;">TRACTO PULSO · Inteligencia Comercial | ${ctx.subtituloFiltros}</div>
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

  window.enviarPayloadExcelModulo = enviarPayloadExcelModulo;
  window.exportarModuloActivoExcel = exportarModuloActivoExcel;
  window.descargarCotizacionesExcelCompleto = descargarCotizacionesExcelCompleto;
  window.descargarPedidosExcelCompleto = descargarPedidosExcelCompleto;
  window.exportarTabDocumentosGeneralExcel = exportarTabDocumentosGeneralExcel;
  window.imprimirModuloActivoPDF = imprimirModuloActivoPDF;

  document.addEventListener('DOMContentLoaded', () => {
    inyectarEstilosImpresion();
    inyectarBotonesToolbar();
    setTimeout(inyectarBotonesToolbar, 800);
  });
})();
