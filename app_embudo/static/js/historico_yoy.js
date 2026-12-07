(function () {
  let _yoyData = null;
  let _yoyLastQs = '';
  let _yoyMetricaChart = 'venta';
  let _yoyChartMain = null;
  let _yoyChartModal = null;
  let _anioMatrizMostrador = 2026;

  function _esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function _usd0(n) {
    const v = Number(n || 0);
    const sign = v < 0 ? '-' : '';
    return sign + '$' + Math.abs(Math.round(v)).toLocaleString('en-US');
  }

  function _fmtPctBadge(pct) {
    if (pct === null || pct === undefined || Number.isNaN(Number(pct))) {
      return '<span class="text-slate-400">N/D</span>';
    }
    const v = Number(pct);
    const sign = v > 0 ? '+' : '';
    const cls = v >= 0 ? 'text-emerald-700 font-bold' : 'text-rose-700 font-bold';
    return `<span class="${cls}">${sign}${v.toFixed(1)}%</span>`;
  }

  function _construirQsYoY() {
    const reglasOn = (typeof window.aplicarReglas !== 'undefined') ? (window.aplicarReglas ? '1' : '0') : '1';
    return new URLSearchParams({
      modo_corte: document.getElementById('yoy-f-corte')?.value || 'comparable',
      mes_foco: document.getElementById('yoy-f-mes')?.value || '0',
      canal: document.getElementById('yoy-f-alcance')?.value || 'mostrador',
      ubi: document.getElementById('f-ubi')?.value || '',
      zona: document.getElementById('f-zona')?.value || '',
      estado_asesor: document.getElementById('f-estado-ase')?.value || '',
      asesor: document.getElementById('f-asesor')?.value || '',
      reglas: reglasOn,
    }).toString();
  }

  window.cargarComparativoYoY = async function (forzar = false) {
    if (!document.getElementById('sec-comparativo-yoy')) return;
    const qs = _construirQsYoY();
    if (!forzar && _yoyData && _yoyLastQs === qs) {
      _renderTodoYoY();
      return;
    }

    try {
      const res = await fetch('/api/historico/comparativo-yoy?' + qs, { credentials: 'same-origin' });
      const data = await res.json();
      if (!data || !data.ok) return;
      _yoyData = data;
      _yoyLastQs = qs;
      _renderTodoYoY();
    } catch (err) {
      console.error('Error cargando comparativo YoY:', err);
    }
  };

  window.seleccionarMesTablaYoY = function (mesNum) {
    const sel = document.getElementById('yoy-f-mes');
    if (!sel) return;
    const target = String(mesNum || 0);
    sel.value = (sel.value === target && target !== '0') ? '0' : target;
    window.cargarComparativoYoY(true);
  };

  window.cambiarMetricaChartYoY = function (met) {
    _yoyMetricaChart = met || 'venta';
    ['venta', 'utilidad', 'margen', 'clientes', 'cotizado'].forEach(k => {
      const b = document.getElementById('yoy-m-' + k);
      if (!b) return;
      b.className = (k === _yoyMetricaChart)
        ? 'px-2.5 py-1 rounded text-[11px] font-bold bg-brand-dark text-white'
        : 'px-2.5 py-1 rounded text-[11px] font-bold bg-slate-100 text-slate-700 hover:bg-slate-200';
    });
    _renderChartPrincipalYoY();
  };

  function _renderTodoYoY() {
    if (!_yoyData) return;
    const d = _yoyData;
    const k = d.kpis || {};
    const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };

    setTxt(
      'yoy-badge-corte',
      d.modo_corte === 'comparable'
        ? `Corte Justo al ${d.fecha_corte_2026}`
        : 'Anio Calendario Completo'
    );
    setTxt(
      'yoy-subtitulo',
      d.modo_corte === 'comparable'
        ? `Meses cerrados completos + mes en curso comparado al mismo dia calendario (Dia 01 al ${String(d.dia_corte).padStart(2, '0')} de 2026 vs 2025).`
        : 'Comparando acumulado 2026 frente a los 12 meses completos cerrados de 2025.'
    );

    setTxt('yoy-kpi-v26', _usd0(k.venta_2026_usd));
    setTxt('yoy-kpi-v25-diff', `2025 mismo corte: ${_usd0(k.venta_2025_usd)}`);

    const elPct = document.getElementById('yoy-kpi-pct');
    if (elPct) {
      if (k.var_yoy_pct !== null && k.var_yoy_pct !== undefined) {
        const s = k.var_yoy_pct >= 0 ? '+' : '';
        elPct.textContent = `${s}${k.var_yoy_pct}%`;
        elPct.className = `text-lg font-bold mt-0.5 ${k.var_yoy_pct >= 0 ? 'text-emerald-700' : 'text-rose-700'}`;
      } else {
        elPct.textContent = 'N/D';
      }
    }
    const sDelta = (k.delta_venta_usd >= 0 ? '+' : '') + _usd0(k.delta_venta_usd);
    setTxt('yoy-kpi-delta-usd', `Dif. neta: ${sDelta}`);

    setTxt('yoy-kpi-vivo-lbl', `${k.mes_vivo_label || 'Mes Vivo'} MTD`);
    setTxt('yoy-kpi-vivo-val', _usd0(k.vivo_2026_usd));
    const vYoy = k.vivo_yoy_pct !== null ? `${k.vivo_yoy_pct >= 0 ? '+' : ''}${k.vivo_yoy_pct}% YoY` : 'N/D YoY';
    const vMom = k.vivo_mom_pct !== null ? `${k.vivo_mom_pct >= 0 ? '+' : ''}${k.vivo_mom_pct}% MoM` : 'N/D MoM';
    setTxt('yoy-kpi-vivo-sub', `${vYoy} | ${vMom}`);

    const sMg = k.delta_mg_pp >= 0 ? `+${k.delta_mg_pp}` : `${k.delta_mg_pp}`;
    setTxt('yoy-kpi-mg', `${k.mg_2026_pct || 0}% (${sMg} pp)`);
    const sUt = k.var_utilidad_yoy_pct !== null ? `${k.var_utilidad_yoy_pct >= 0 ? '+' : ''}${k.var_utilidad_yoy_pct}%` : 'N/D';
    setTxt('yoy-kpi-util', `Util. 26: ${_usd0(k.utilidad_2026_usd)} (${sUt})`);

    setTxt('yoy-kpi-cli', `${Number(k.clientes_2026 || 0).toLocaleString('en-US')} vs ${Number(k.clientes_2025 || 0).toLocaleString('en-US')}`);
    const sCot = k.var_cotizado_yoy_pct !== null ? `${k.var_cotizado_yoy_pct >= 0 ? '+' : ''}${k.var_cotizado_yoy_pct}%` : 'N/D';
    setTxt('yoy-kpi-cot', `Cotizado YoY: ${sCot}`);

    setTxt('yoy-kpi-full25', _usd0(k.venta_2025_anual_full_usd));
    setTxt('yoy-kpi-alcance25', `Avance 2026 vs Total 2025: ${k.alcance_vs_2025_full_pct || 0}%`);

    setTxt('yoy-th-mom', `% MoM (${d.label_columna_mom || 'vs Ant.'})`);

    _renderChartPrincipalYoY();
    _renderTablaMesesYoY();
    _renderTablaSedesYoY();
    window.renderTablaVendedoresYoY();
  }

  function _renderChartPrincipalYoY() {
    if (!_yoyData || typeof window.Chart === 'undefined') return;
    const canvas = document.getElementById('chartYoYComparativo');
    if (!canvas) return;

    const sm = _yoyData.serie_meses || [];
    const labels = sm.map(x => x.es_mes_vivo && _yoyData.modo_corte === 'comparable' ? `${x.mes_corto}*` : x.mes_corto);

    let d25 = [], d26 = [], esMoneda = true, esPct = false, lblBase = 'Venta Neta USD';
    if (_yoyMetricaChart === 'utilidad') {
      d25 = sm.map(x => x.utilidad_2025_usd);
      d26 = sm.map(x => x.utilidad_2026_usd);
      lblBase = 'Utilidad Bruta USD';
    } else if (_yoyMetricaChart === 'margen') {
      d25 = sm.map(x => x.mg_2025_pct || 0);
      d26 = sm.map(x => x.mg_2026_pct || 0);
      esMoneda = false;
      esPct = true;
      lblBase = 'Margen %';
    } else if (_yoyMetricaChart === 'clientes') {
      d25 = sm.map(x => x.clientes_2025);
      d26 = sm.map(x => x.clientes_2026);
      esMoneda = false;
      lblBase = 'Clientes RUC';
    } else if (_yoyMetricaChart === 'cotizado') {
      d25 = sm.map(x => x.cotizado_2025_usd);
      d26 = sm.map(x => x.cotizado_2026_usd);
      lblBase = 'Cotizado USD';
    } else {
      d25 = sm.map(x => x.venta_2025_usd);
      d26 = sm.map(x => x.venta_2026_usd);
    }

    const yoyLine = d26.map((v, i) => {
      const b = Number(d25[i] || 0);
      return b > 0 ? Number((((Number(v || 0) - b) / b) * 100).toFixed(1)) : null;
    });

    if (_yoyChartMain) {
      _yoyChartMain.destroy();
      _yoyChartMain = null;
    }

    _yoyChartMain = new Chart(canvas.getContext('2d'), {
      type: 'bar',
      data: {
        labels,
        datasets: [
          {
            label: `2025 - ${lblBase}`,
            data: d25,
            backgroundColor: 'rgba(100, 116, 139, 0.72)',
            borderRadius: 4,
            maxBarThickness: 26,
            yAxisID: 'y',
          },
          {
            label: `2026 - ${lblBase}`,
            data: d26,
            backgroundColor: '#059669',
            borderRadius: 4,
            maxBarThickness: 26,
            yAxisID: 'y',
          },
          {
            label: '% Variacion YoY (26 vs 25)',
            type: 'line',
            data: yoyLine,
            borderColor: '#0284C7',
            backgroundColor: '#0284C7',
            borderWidth: 2,
            tension: 0.3,
            pointRadius: 3,
            yAxisID: 'y1',
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        interaction: { mode: 'index', intersect: false },
        onClick: (_, elems) => {
          if (elems && elems.length > 0) {
            window.seleccionarMesTablaYoY(elems[0].index + 1);
          }
        },
        plugins: {
          legend: { position: 'top', align: 'end' },
          tooltip: {
            callbacks: {
              label: (ctx) => {
                if (ctx.dataset.yAxisID === 'y1') {
                  return ctx.parsed.y !== null ? ` ${ctx.dataset.label}: ${ctx.parsed.y > 0 ? '+' : ''}${ctx.parsed.y}%` : '';
                }
                const val = Number(ctx.parsed.y || 0);
                if (esMoneda) return ` ${ctx.dataset.label}: ${_usd0(val)}`;
                if (esPct) return ` ${ctx.dataset.label}: ${val.toFixed(1)}%`;
                return ` ${ctx.dataset.label}: ${val.toLocaleString('en-US')}`;
              },
            },
          },
        },
        scales: {
          y: {
            beginAtZero: true,
            ticks: {
              callback: v => esMoneda ? ('$' + Math.round(v / 1000) + 'k') : (esPct ? (v + '%') : v),
            },
          },
          y1: {
            position: 'right',
            grid: { drawOnChartArea: false },
            ticks: { callback: v => `${v > 0 ? '+' : ''}${v}%` },
          },
        },
      },
    });
  }

  function _renderTablaMesesYoY() {
    const tb = document.getElementById('yoy-tbody-meses');
    if (!tb || !_yoyData) return;
    const mf = Number(_yoyData.mes_foco || 0);
    const sm = _yoyData.serie_meses || [];

    tb.innerHTML = sm.map(m => {
      const selCls = (mf === m.mes_num) ? 'bg-sky-50 font-semibold' : 'hover:bg-slate-50';
      const sub25 = (m.es_mes_vivo && _yoyData.modo_corte === 'comparable' && m.venta_2025_full_usd > m.venta_2025_usd)
        ? `<div class="text-[9px] text-slate-400">Mes compl: ${_usd0(m.venta_2025_full_usd)}</div>`
        : '';
      const badgeVivo = (m.es_mes_vivo && _yoyData.modo_corte === 'comparable')
        ? `<span class="ml-1 px-1 py-0.5 rounded text-[9px] font-bold bg-sky-100 text-sky-800">${_esc(m.etiqueta_corte)}</span>`
        : '';
      const dSign = m.delta_yoy_usd > 0 ? '+' : '';
      const dCls = m.delta_yoy_usd >= 0 ? 'text-emerald-700 font-semibold' : 'text-rose-700 font-semibold';

      return `<tr onclick="seleccionarMesTablaYoY(${m.mes_num})" class="cursor-pointer ${selCls}">
        <td class="px-2 py-1.5 font-bold text-slate-900 whitespace-nowrap">${_esc(m.mes_corto)}${badgeVivo}</td>
        <td class="px-2 py-1.5 text-right whitespace-nowrap">${_usd0(m.venta_2025_usd)}${sub25}</td>
        <td class="px-2 py-1.5 text-right text-slate-600">${m.mg_2025_pct !== null ? m.mg_2025_pct + '%' : '-'}</td>
        <td class="px-2 py-1.5 text-right font-bold text-slate-900 bg-slate-50 whitespace-nowrap">${_usd0(m.venta_2026_usd)}</td>
        <td class="px-2 py-1.5 text-right font-semibold text-slate-700 bg-slate-50">${m.mg_2026_pct !== null ? m.mg_2026_pct + '%' : '-'}</td>
        <td class="px-2 py-1.5 text-right whitespace-nowrap ${dCls}">${dSign}${_usd0(m.delta_yoy_usd)}</td>
        <td class="px-2 py-1.5 text-right whitespace-nowrap">${_fmtPctBadge(m.var_yoy_pct)}</td>
        <td class="px-2 py-1.5 text-right whitespace-nowrap">${_fmtPctBadge(m.var_mom_pct)}</td>
        <td class="px-2 py-1.5 text-right text-slate-600 whitespace-nowrap">${m.clientes_2025} / <b>${m.clientes_2026}</b></td>
      </tr>`;
    }).join('');
  }

  function _renderTablaSedesYoY() {
    const tb = document.getElementById('yoy-tbody-sedes');
    if (!tb || !_yoyData) return;
    const sedes = _yoyData.resumen_sedes || [];
    tb.innerHTML = sedes.map(s => `<tr class="hover:bg-slate-50">
      <td class="px-2 py-1.5 font-bold text-slate-900 whitespace-nowrap">${_esc(s.sede)}</td>
      <td class="px-2 py-1.5 text-right whitespace-nowrap">${_usd0(s.venta_2025_usd)}</td>
      <td class="px-2 py-1.5 text-right font-bold text-slate-900 whitespace-nowrap">${_usd0(s.venta_2026_usd)}</td>
      <td class="px-2 py-1.5 text-right whitespace-nowrap">${_fmtPctBadge(s.var_yoy_pct)}</td>
      <td class="px-2 py-1.5 text-right font-semibold text-slate-700">${s.mg_2026_pct !== null ? s.mg_2026_pct + '%' : '-'}</td>
    </tr>`).join('') || '<tr><td colspan="5" class="p-4 text-center text-slate-500">Sin sedes para mostrar.</td></tr>';
  }

  window.renderTablaVendedoresYoY = function () {
    const tb = document.getElementById('yoy-tbody-vendedores');
    if (!tb || !_yoyData) return;

    const sitF = (document.getElementById('yoy-f-sit-vend')?.value || '').toUpperCase();
    const buscF = (document.getElementById('yoy-f-busc-vend')?.value || '').trim().toUpperCase();

    const lista = (_yoyData.ranking_vendedores || []).filter(r => {
      if (sitF && r.situacion_yoy !== sitF) return false;
      if (buscF && !r.asesor.toUpperCase().includes(buscF) && !r.cod_asesor.toUpperCase().includes(buscF) && !r.sede.toUpperCase().includes(buscF)) {
        return false;
      }
      return true;
    });

    const cntEl = document.getElementById('yoy-cnt-vend');
    if (cntEl) cntEl.textContent = `${lista.length} vendedores`;

    tb.innerHTML = lista.map(r => {
      const dSign = r.delta_yoy_usd > 0 ? '+' : '';
      const dCls = r.delta_yoy_usd >= 0 ? 'text-emerald-700 font-semibold' : 'text-rose-700 font-semibold';
      const mg25 = r.mg_2025_pct !== null ? `${r.mg_2025_pct}%` : '-';
      const mg26 = r.mg_2026_pct !== null ? `${r.mg_2026_pct}%` : '-';
      const badgeNuevo = r.situacion_yoy === 'NUEVO_2026'
        ? '<span class="ml-1 px-1.5 py-0.5 rounded text-[9px] font-bold bg-sky-100 text-sky-800">NUEVO 26</span>'
        : '';

      return `<tr onclick="abrirModalVendedorYoY('${_esc(r.cod_asesor)}')" class="cursor-pointer hover:bg-slate-50">
        <td class="px-2.5 py-1.5 whitespace-nowrap">
          <div class="font-bold text-slate-900">${_esc(r.asesor)}${badgeNuevo}</div>
          <div class="text-[10px] font-mono text-slate-500">Cod: ${_esc(r.cod_asesor)} | ${_esc(r.estado)}</div>
        </td>
        <td class="px-2 py-1.5 text-slate-700 whitespace-nowrap">${_esc(r.sede)}</td>
        <td class="px-2 py-1.5 text-right whitespace-nowrap">${_usd0(r.venta_2025_usd)}</td>
        <td class="px-2 py-1.5 text-right font-bold text-slate-900 bg-slate-50 whitespace-nowrap">${_usd0(r.venta_2026_usd)}</td>
        <td class="px-2 py-1.5 text-right whitespace-nowrap ${dCls}">${dSign}${_usd0(r.delta_yoy_usd)}</td>
        <td class="px-2 py-1.5 text-right whitespace-nowrap">${_fmtPctBadge(r.var_yoy_pct)}</td>
        <td class="px-2 py-1.5 text-right whitespace-nowrap" title="Prev: ${_usd0(r.venta_mom_prev_usd)} -> Act: ${_usd0(r.venta_mom_actual_usd)}">${_fmtPctBadge(r.var_mom_pct)}</td>
        <td class="px-2 py-1.5 text-right whitespace-nowrap">${mg25} &rarr; <b>${mg26}</b></td>
        <td class="px-2 py-1.5 text-right whitespace-nowrap">${r.clientes_2025} &rarr; <b>${r.clientes_2026}</b></td>
      </tr>`;
    }).join('') || '<tr><td colspan="9" class="p-4 text-center text-slate-500">Sin vendedores para los filtros actuales.</td></tr>';
  };

  window.abrirModalVendedorYoY = async function (codAsesor) {
    if (!codAsesor) return;
    const modal = document.getElementById('yoy-modal-vend');
    if (modal) modal.classList.remove('hidden');

    const modo = document.getElementById('yoy-f-corte')?.value || 'comparable';
    const reglasOn = (typeof window.aplicarReglas !== 'undefined') ? (window.aplicarReglas ? '1' : '0') : '1';

    try {
      const res = await fetch(`/api/historico/comparativo-yoy/vendedor/${encodeURIComponent(codAsesor)}?` + new URLSearchParams({ modo_corte: modo, reglas: reglasOn }), { credentials: 'same-origin' });
      const data = await res.json();
      if (!data || !data.ok) return;

      document.getElementById('yoy-mod-titulo').textContent = `${data.asesor} (Cod: ${data.cod_asesor}) - Sede ${data.sede}`;
      const tot25 = (data.meses || []).reduce((a, b) => a + Number(b.venta_2025_usd || 0), 0);
      const tot26 = (data.meses || []).reduce((a, b) => a + Number(b.venta_2026_usd || 0), 0);
      document.getElementById('yoy-mod-sub').textContent = `Acumulado 2025: ${_usd0(tot25)} | Acumulado 2026: ${_usd0(tot26)} | Diferencia: ${tot26 >= tot25 ? '+' : ''}${_usd0(tot26 - tot25)}`;

      document.getElementById('yoy-mod-tbody-meses').innerHTML = (data.meses || []).map(m => `<tr class="hover:bg-slate-50">
        <td class="px-2 py-1.5 font-bold text-slate-900">${_esc(m.mes_corto)}</td>
        <td class="px-2 py-1.5 text-right">${_usd0(m.venta_2025_usd)}</td>
        <td class="px-2 py-1.5 text-right font-bold text-slate-900">${_usd0(m.venta_2026_usd)}</td>
        <td class="px-2 py-1.5 text-right">${_fmtPctBadge(m.var_yoy_pct)}</td>
        <td class="px-2 py-1.5 text-right">${_fmtPctBadge(m.var_mom_pct)}</td>
        <td class="px-2 py-1.5 text-right text-slate-600">${m.mg_2026_pct !== null ? m.mg_2026_pct + '%' : '-'}</td>
      </tr>`).join('');

      document.getElementById('yoy-mod-tbody-clientes').innerHTML = (data.top_clientes || []).map(c => {
        const cls = c.delta_usd >= 0 ? 'text-emerald-700 font-semibold' : 'text-rose-700 font-semibold';
        return `<tr class="hover:bg-slate-50">
          <td class="px-2 py-1.5 max-w-[210px]">
            <div class="font-semibold text-slate-900 truncate" title="${_esc(c.cliente)}">${_esc(c.cliente)}</div>
            <div class="text-[10px] font-mono text-slate-500">${_esc(c.ruc)}</div>
          </td>
          <td class="px-2 py-1.5 text-right whitespace-nowrap">${_usd0(c.venta_2025_usd)}</td>
          <td class="px-2 py-1.5 text-right font-bold text-slate-900 whitespace-nowrap">${_usd0(c.venta_2026_usd)}</td>
          <td class="px-2 py-1.5 text-right whitespace-nowrap ${cls}">${c.delta_usd >= 0 ? '+' : ''}${_usd0(c.delta_usd)}</td>
        </tr>`;
      }).join('') || '<tr><td colspan="4" class="p-3 text-center text-slate-500">Sin clientes registrados.</td></tr>';

      const cv = document.getElementById('chartYoYVendedorModal');
      if (cv && typeof window.Chart !== 'undefined') {
        if (_yoyChartModal) {
          _yoyChartModal.destroy();
          _yoyChartModal = null;
        }
        _yoyChartModal = new Chart(cv.getContext('2d'), {
          type: 'bar',
          data: {
            labels: (data.meses || []).map(x => x.mes_corto),
            datasets: [
              { label: 'Venta 2025', data: (data.meses || []).map(x => x.venta_2025_usd), backgroundColor: 'rgba(100,116,139,0.72)', borderRadius: 4 },
              { label: 'Venta 2026', data: (data.meses || []).map(x => x.venta_2026_usd), backgroundColor: '#059669', borderRadius: 4 },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: { legend: { position: 'top', align: 'end' } },
          },
        });
      }
    } catch (err) {
      console.error('Error abriendo ficha de vendedor YoY:', err);
    }
  };

  window.cerrarModalVendedorYoY = function () {
    const modal = document.getElementById('yoy-modal-vend');
    if (modal) modal.classList.add('hidden');
  };

  window.exportarComparativoYoYCSV = function (tipo) {
    const qs = _construirQsYoY() + '&tipo=' + encodeURIComponent(tipo || 'vendedores');
    window.location.href = '/api/historico/comparativo-yoy/export-csv?' + qs;
  };

  // Habilitar selector 2026 | 2025 tambien en la Matriz Anual Mostrador existente
  function _montarSelectorAnioMatrizMostrador() {
    const btnCsv = document.querySelector('button[onclick="exportarMatriz2026CSV()"]');
    if (!btnCsv || document.getElementById('m26-sel-anio')) return;

    const sel = document.createElement('select');
    sel.id = 'm26-sel-anio';
    sel.className = 'border border-slate-300 text-xs font-bold rounded-lg px-2.5 py-1.5 bg-white text-slate-800';
    sel.innerHTML = '<option value="2026">Matriz Anio: 2026</option><option value="2025">Matriz Anio: 2025</option>';
    sel.addEventListener('change', function () {
      _anioMatrizMostrador = Number(sel.value || 2026);
      if (typeof window.cargarMatrizAnual2026 === 'function') {
        window.cargarMatrizAnual2026(true);
      }
    });
    btnCsv.insertAdjacentElement('beforebegin', sel);

    if (!window.fetch.__yoyMatrizIntercepted) {
      const _origFetch = window.fetch;
      window.fetch = function (input, init) {
        if (typeof input === 'string' && input.indexOf('/api/historico/matriz-anual-2026?') !== -1 && input.indexOf('anio=') === -1) {
          input = input + '&anio=' + encodeURIComponent(String(_anioMatrizMostrador));
        }
        return _origFetch.call(this, input, init);
      };
      window.fetch.__yoyMatrizIntercepted = true;
    }
  }

  function _engancharCargarHistorico() {
    // Selector integrado directamente en Matriz Multi-Anio
    if (typeof window.cargarHistorico === 'function' && !window.cargarHistorico.__yoyWrapped) {
      const _prev = window.cargarHistorico;
      window.cargarHistorico = async function (forzar = false) {
        await Promise.all([
          _prev(forzar),
          window.cargarComparativoYoY(forzar),
        ]);
      };
      window.cargarHistorico.__yoyWrapped = true;
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _engancharCargarHistorico);
  } else {
    _engancharCargarHistorico();
    setTimeout(_engancharCargarHistorico, 600);
  }
})();
