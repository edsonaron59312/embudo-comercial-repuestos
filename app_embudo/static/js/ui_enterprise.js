(function () {
  let calStartDay = null;
  let calEndDay = null;
  let calOpen = false;
  let advOpen = false;
  let presMode = false;

  // --------------------------------------------------------------------------
  // 1. ESTILOS CSS DINAMICOS (Modo Presentacion, Skeleton Bar, Drawer, Calendar)
  // --------------------------------------------------------------------------
  function injectEnterpriseStyles() {
    if (document.getElementById('ui-enterprise-styles')) return;
    const style = document.createElement('style');
    style.id = 'ui-enterprise-styles';
    style.textContent = `
      @keyframes uiIndeterminate {
        0% { transform: translateX(-100%); }
        100% { transform: translateX(300%); }
      }
      #ui-loading-bar {
        position: fixed; top: 0; left: 0; right: 0; height: 3px; z-index: 9999;
        background: rgba(7, 79, 105, 0.15); overflow: hidden; display: none;
      }
      #ui-loading-bar > div {
        width: 35%; height: 100%; background: #074F69;
        animation: uiIndeterminate 1.1s infinite ease-in-out;
      }
      body.ui-loading main { opacity: 0.6; transition: opacity 150ms ease; }
      body.modo-presentacion aside,
      body.modo-presentacion #ui-filter-shell { display: none !important; }
      body.modo-presentacion #ui-exit-pres { display: inline-flex !important; }
      #ui-drawer-backdrop {
        position: fixed; inset: 0; background: rgba(15, 23, 42, 0.45);
        backdrop-filter: blur(2px); z-index: 60; opacity: 0; pointer-events: none;
        transition: opacity 200ms ease;
      }
      #ui-drawer-backdrop.open { opacity: 1; pointer-events: auto; }
      #ui-drawer-panel {
        position: fixed; top: 0; right: 0; bottom: 0; width: 100%; max-width: 480px;
        background: #ffffff; z-index: 70; box-shadow: -8px 0 30px rgba(15, 23, 42, 0.18);
        transform: translateX(100%); transition: transform 220ms cubic-bezier(0.2, 0.8, 0.2, 1);
        display: flex; flex-direction: column;
      }
      #ui-drawer-panel.open { transform: translateX(0); }
      @media print {
        @page { size: landscape; margin: 10mm; }
        body { background: #ffffff !important; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
        aside, header, #ui-filter-shell, #ui-pacing-bar, #ui-toast-container, #ui-exit-pres,
        #ui-drawer-backdrop, #ui-drawer-panel, button { display: none !important; }
        main { margin: 0 !important; padding: 0 !important; width: 100% !important; max-width: 100% !important; }
        table { font-size: 9.5px !important; }
        .shadow-sm, .shadow { box-shadow: none !important; }
      }

    `;
    document.head.appendChild(style);
  }

  // --------------------------------------------------------------------------
  // 2. TOASTS Y BARRA DE CARGA (Skeleton / Feedback)
  // --------------------------------------------------------------------------
  function ensureGlobalOverlays() {
    if (!document.getElementById('ui-loading-bar')) {
      const bar = document.createElement('div');
      bar.id = 'ui-loading-bar';
      bar.innerHTML = '<div></div>';
      document.body.appendChild(bar);
    }
    if (!document.getElementById('ui-toast-container')) {
      const tc = document.createElement('div');
      tc.id = 'ui-toast-container';
      tc.className = 'fixed bottom-4 right-4 z-[80] flex flex-col gap-2 max-w-sm pointer-events-none';
      document.body.appendChild(tc);
    }
    if (!document.getElementById('ui-exit-pres')) {
      const btn = document.createElement('button');
      btn.id = 'ui-exit-pres';
      btn.type = 'button';
      btn.className = 'hidden fixed bottom-4 left-4 z-[75] items-center gap-2 px-3.5 py-2 rounded-lg bg-slate-900 text-white text-xs font-semibold shadow-lg hover:bg-slate-800';
      btn.innerHTML = '<span>Salir Modo Presentacion (Esc)</span>';
      btn.onclick = () => toggleModoPresentacion(false);
      document.body.appendChild(btn);
    }
    if (!document.getElementById('ui-drawer-backdrop')) {
      const bd = document.createElement('div');
      bd.id = 'ui-drawer-backdrop';
      bd.onclick = cerrarDrawerAsesor;
      document.body.appendChild(bd);

      const panel = document.createElement('aside');
      panel.id = 'ui-drawer-panel';
      panel.innerHTML = `
        <div class="px-5 py-4 bg-brand-dark text-white flex items-start justify-between gap-3">
          <div>
            <p class="text-[10px] uppercase tracking-wider text-sky-300 font-semibold">Radiografia del Asesor</p>
            <h3 id="ui-drw-nombre" class="text-base font-bold leading-tight mt-0.5">-</h3>
            <p id="ui-drw-sub" class="text-xs text-slate-300 mt-0.5">-</p>
          </div>
          <button type="button" onclick="cerrarDrawerAsesor()" class="p-1.5 rounded-lg text-slate-300 hover:bg-slate-800 hover:text-white">
            <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"/></svg>
          </button>
        </div>
        <div id="ui-drw-body" class="flex-1 overflow-y-auto p-5 space-y-4 bg-slate-50"></div>
        <div class="px-5 py-3 bg-white border-t border-slate-200 flex items-center justify-between gap-2">
          <button id="ui-drw-btn-filtrar" type="button" class="px-3.5 py-2 rounded-lg bg-brand-teal text-white text-xs font-semibold hover:opacity-95">
            Filtrar todo el tablero por este asesor
          </button>
          <button type="button" onclick="cerrarDrawerAsesor()" class="px-3 py-2 rounded-lg bg-slate-100 text-slate-700 text-xs font-semibold hover:bg-slate-200">
            Cerrar
          </button>
        </div>
      `;
      document.body.appendChild(panel);
    }
  }

  window.mostrarToast = function (mensaje, tipo) {
    ensureGlobalOverlays();
    const cont = document.getElementById('ui-toast-container');
    const estilos = {
      ok: 'bg-emerald-900 text-white border-emerald-700',
      warn: 'bg-amber-900 text-white border-amber-700',
      err: 'bg-rose-900 text-white border-rose-700',
      info: 'bg-slate-900 text-white border-slate-700'
    }[tipo || 'info'] || 'bg-slate-900 text-white border-slate-700';

    const el = document.createElement('div');
    el.className = `pointer-events-auto px-3.5 py-2.5 rounded-lg border shadow-lg text-xs font-medium flex items-center gap-2 transition-all duration-200 ${estilos}`;
    el.innerHTML = `<span class="w-2 h-2 rounded-full bg-current opacity-80 shrink-0"></span><span>${escHtml(mensaje)}</span>`;
    cont.appendChild(el);
    setTimeout(() => {
      el.style.opacity = '0';
      el.style.transform = 'translateY(6px)';
      setTimeout(() => el.remove(), 220);
    }, 3600);
  };

  function setLoadingState(on) {
    const bar = document.getElementById('ui-loading-bar');
    if (bar) bar.style.display = on ? 'block' : 'none';
    document.body.classList.toggle('ui-loading', Boolean(on));
  }

  // --------------------------------------------------------------------------
  // 3. MODO PRESENTACION + PACING BAR EN EL ENCABEZADO
  // --------------------------------------------------------------------------
  window.toggleModoPresentacion = function (forceVal) {
    presMode = (typeof forceVal === 'boolean') ? forceVal : !presMode;
    document.body.classList.toggle('modo-presentacion', presMode);
    if (presMode) {
      mostrarToast('Modo Presentacion activado. Presiona Esc para salir.', 'info');
    }
  };

  function setupHeaderEnhancements() {
    const btnSync = document.getElementById('btn-sync');
    if (btnSync && !document.getElementById('btn-modo-pres')) {
      const btnPres = document.createElement('button');
      btnPres.id = 'btn-modo-pres';
      btnPres.type = 'button';
      btnPres.title = 'Colapsa barra lateral y filtros para proyectar en comite';
      btnPres.className = 'px-3 py-1.5 rounded-lg text-xs font-semibold border border-slate-300 bg-white text-slate-700 hover:bg-slate-100 transition inline-flex items-center gap-1.5';
      btnPres.innerHTML = '<svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 8V4m0 0h4M4 4l5 5m11-1V4m0 0h-4m4 0l-5 5M4 16v4m0 0h4m-4 0l5-5m11 5l-5-5m5 5v-4m0 4h-4"/></svg><span>Presentacion</span>';
      btnPres.onclick = () => toggleModoPresentacion();
      btnSync.parentElement.insertBefore(btnPres, btnSync);
    }

    // Pacing Bar ultra-compacta en el header principal
    const header = btnSync ? btnSync.closest('header') : document.querySelector('header');
    if (header && !document.getElementById('ui-pacing-bar')) {
      const pacing = document.createElement('div');
      pacing.id = 'ui-pacing-bar';
      pacing.className = 'py-1.5 px-4 lg:px-5 border-t border-slate-100 flex flex-wrap items-center justify-between gap-2 text-[10.5px] w-full box-border bg-slate-50/60';
      pacing.innerHTML = `
        <div class="flex items-center gap-2.5 flex-1 min-w-[240px]">
          <span class="font-extrabold uppercase tracking-wider text-[9.5px] text-slate-500 whitespace-nowrap">Ritmo Mes</span>
          <div class="flex-1 max-w-[220px] h-1.5 bg-slate-200 rounded-full overflow-hidden">
            <div id="ui-pacing-fill" class="h-full bg-brand-teal rounded-full transition-all duration-300" style="width: 0%"></div>
          </div>
          <span id="ui-pacing-txt" class="font-semibold text-slate-700 whitespace-nowrap">Cargando ritmo...</span>
        </div>
        <div id="ui-pacing-rango" class="text-slate-500 font-medium"></div>
      `;
      header.appendChild(pacing);
    }
  }

  setInterval(() => {
    const t = document.getElementById('ui-pacing-txt');
    if (t && t.textContent.includes('Cargando ritmo') && (typeof lastData !== 'undefined' && lastData)) {
      actualizarPacingBar();
    }
  }, 600);

  function actualizarPacingBar() {
    if (!lastData) return;
    const fill = document.getElementById('ui-pacing-fill');
    const txt = document.getElementById('ui-pacing-txt');
    const rng = document.getElementById('ui-pacing-rango');
    if (!fill || !txt) return;

    const all = (lastData.resumen_asesores || []).filter(r => Number(r.Meta_Mes_USD || 0) > 0);
    const totM = all.reduce((s, r) => s + Number(r.Meta_Mes_USD || 0), 0);
    const totE = all.reduce((s, r) => s + Number(r.Meta_Esperada_USD || 0), 0);
    const totR = all.reduce((s, r) => s + Number(r.Facturado_Neto_USD || r.Monto_Neto_Post_NC_USD || 0), 0);
    const pctEsp = (totM > 0 && totE > 0) ? Math.min(100, (totE / totM * 100)) : 0;
    const pctReal = (totM > 0 && totR > 0) ? (totR / totM * 100) : 0;

    fill.style.width = Math.min(100, pctReal > 0 ? pctReal : pctEsp).toFixed(1) + '%';
    const per = String((document.getElementById('f-periodo') || {}).value || lastData.periodo || '').replace('_', '-');
    if (pctEsp > 0) {
      const diffPts = (pctReal - pctEsp);
      const diffCls = diffPts >= 0 ? 'text-emerald-700 font-bold' : 'text-amber-700 font-bold';
      txt.innerHTML = pctReal > 0
        ? `Real: <strong>${pctReal.toFixed(1)}%</strong> vs Esperado: <strong>${pctEsp.toFixed(1)}%</strong> (${fmtUSD0(totE)} de ${fmtUSD0(totM)}) · <span class="${diffCls}">${diffPts >= 0 ? '+' : ''}${diffPts.toFixed(1)} pts</span>`
        : `Avance esperado al corte: ${pctEsp.toFixed(1)}% (${fmtUSD0(totE)} de ${fmtUSD0(totM)})`;
    } else {
      txt.textContent = `Periodo ${per}`;
    }

    // Actualizar ticker financiero ejecutivo en la barra de pestanas ERP
    const tickerEl = document.getElementById('tc-erp-ticker-txt');
    if (tickerEl && lastData.kpis) {
      const kp = lastData.kpis;
      const aseAll = Array.isArray(lastData.resumen_asesores) ? lastData.resumen_asesores : [];
      const ofNeto = aseAll.reduce((s, r) => s + Number(r.Oficial_Venta_Neta_USD || 0), 0);
      const netoReal = Math.abs(ofNeto) > 0.01 ? ofNeto : Number(kp.monto_neto_post_nc_usd || kp.monto_facturado_neto_post_nc_usd || totR || 0);
      const netoTxt = fmtUSD0(netoReal);
      const cotTxt = fmtInt(kp.cot_unicas ?? kp.cotizaciones_unicas ?? 0);
      const pedTxt = fmtInt(kp.ped_unicos ?? kp.pedidos_unicos ?? 0);
      tickerEl.innerHTML = `Neto: <strong class="text-emerald-700">${netoTxt}</strong> <span class="text-slate-300">|</span> ${cotTxt} cot. &rarr; ${pedTxt} ped.${pctReal > 0 ? ` <span class="text-slate-300">|</span> Meta: <strong>${pctReal.toFixed(1)}%</strong>` : ''}`;
    }

    const diaVal = (document.getElementById('f-dia') || {}).value || '';
    const corteVal = (typeof corteHastaFiltro !== 'undefined' && corteHastaFiltro)
      ? String(corteHastaFiltro)
      : ((document.getElementById('f-corte-hasta') || {}).value || '');
    if (rng) {
      if (diaVal.includes('..')) {
        const [a, b] = diaVal.split('..');
        rng.innerHTML = `<span class="px-2.5 py-0.5 rounded-md bg-sky-50 border border-sky-200 text-sky-900 font-semibold text-[10.5px]">Rango prorrateado: ${escHtml(a)} al ${escHtml(b)}</span>`;
      } else if (diaVal.length === 10) {
        rng.innerHTML = `<span class="px-2.5 py-0.5 rounded-md bg-sky-50 border border-sky-200 text-sky-900 font-semibold text-[10.5px]">Día activo: ${escHtml(diaVal)}</span>`;
      } else if (corteVal) {
        rng.innerHTML = `<span class="px-2.5 py-0.5 rounded-md bg-amber-50 border border-amber-300 text-amber-950 font-bold text-[10.5px]">Corte cierre: ${escHtml(corteVal)} · Meta 100%</span>`;
      } else {
        rng.innerHTML = `<span class="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-md bg-slate-100 border border-slate-200 text-slate-600 font-semibold text-[10.5px]"><span class="w-1.5 h-1.5 rounded-full bg-emerald-500"></span>Mes completo (En vivo)</span>`;
      }
    }
  }

  // --------------------------------------------------------------------------
  // 4. LIMPIEZA DE BARRA DE FILTROS + CALENDARIO RANGO + CHIPS REMOVIBLES
  // --------------------------------------------------------------------------
  function _setDiaSelectValue(val, label) {
    const sel = document.getElementById('f-dia');
    if (!sel) return;
    let opt = Array.from(sel.options).find(o => o.value === val);
    if (!opt) {
      opt = document.createElement('option');
      opt.value = val;
      opt.textContent = label || val;
      sel.appendChild(opt);
    } else if (label) {
      opt.textContent = label;
    }
    sel.value = val;
    if (typeof fechaFiltro !== 'undefined') fechaFiltro = val || '';
    if (val && typeof corteHastaFiltro !== 'undefined') {
      corteHastaFiltro = '';
      const selCorte = document.getElementById('f-corte-hasta');
      if (selCorte) selCorte.value = '';
      if (typeof sincronizarControlesCorteAcumulado === 'function') sincronizarControlesCorteAcumulado();
    }
    actualizarTextoBotonCalendario();
    renderFilterChips();
    if (typeof cargarDashboard === 'function') cargarDashboard();
  }

  function actualizarTextoBotonCalendario() {
    const lbl = document.getElementById('ui-cal-btn-label');
    const sel = document.getElementById('f-dia');
    if (!lbl || !sel) return;
    const val = sel.value || '';
    if (!val) {
      lbl.textContent = 'Todo el mes';
      calStartDay = null;
      calEndDay = null;
    } else if (val.includes('..')) {
      const [a, b] = val.split('..');
      lbl.textContent = `Del ${a.slice(8, 10)} al ${b.slice(8, 10)}`;
      calStartDay = a;
      calEndDay = b;
    } else if (val.length === 10) {
      lbl.textContent = `Dia ${val.slice(8, 10)} (${val})`;
      calStartDay = val;
      calEndDay = val;
    } else {
      lbl.textContent = val;
    }
  }

  function renderCalendarioPopover() {
    const pop = document.getElementById('ui-cal-popover');
    if (!pop) return;
    const perRaw = String((document.getElementById('f-periodo') || {}).value || '2026-11').replace('_', '-');
    const [yrStr, moStr] = perRaw.split('-');
    const yr = parseInt(yrStr, 10) || 2026;
    const mo = parseInt(moStr, 10) || 11;
    const daysInMonth = new Date(yr, mo, 0).getDate();
    const firstDow = new Date(yr, mo - 1, 1).getDay(); // 0=Dom
    const padStart = (firstDow === 0) ? 6 : (firstDow - 1); // Lunes primero

    const monthNames = ['Enero','Febrero','Marzo','Abril','Mayo','Junio','Julio','Agosto','Septiembre','Octubre','Noviembre','Diciembre'];
    const pad2 = n => String(n).padStart(2, '0');
    const prefix = `${yr}-${pad2(mo)}-`;

    let celdas = '';
    for (let i = 0; i < padStart; i++) {
      celdas += '<div></div>';
    }
    for (let d = 1; d <= daysInMonth; d++) {
      const iso = prefix + pad2(d);
      let cls = 'text-slate-700 hover:bg-sky-100';
      if (calStartDay && calEndDay) {
        const [mn, mx] = calStartDay <= calEndDay ? [calStartDay, calEndDay] : [calEndDay, calStartDay];
        if (iso === mn || iso === mx) cls = 'bg-brand-dark text-white font-bold shadow-sm';
        else if (iso > mn && iso < mx) cls = 'bg-sky-100 text-brand-dark font-semibold';
      } else if (calStartDay && iso === calStartDay) {
        cls = 'bg-brand-teal text-white font-bold ring-2 ring-sky-300';
      }
      celdas += `<button type="button" data-iso="${iso}" class="ui-cal-day h-8 w-8 rounded-lg text-xs transition flex items-center justify-center ${cls}">${d}</button>`;
    }

    const hint = (calStartDay && !calEndDay)
      ? `Inicio: <strong>${calStartDay}</strong>. Clic en otro dia para rango, o en el mismo para solo 1 dia.`
      : (calStartDay && calEndDay)
        ? (calStartDay === calEndDay ? `Seleccionado: <strong>${calStartDay}</strong>` : `Rango: <strong>${calStartDay}</strong> al <strong>${calEndDay}</strong>`)
        : 'Haz clic en un dia (o en dos dias para seleccionar un rango).';

    pop.innerHTML = `
      <div class="flex items-center justify-between mb-2">
        <span class="text-xs font-bold text-slate-900 uppercase">${monthNames[mo - 1]} ${yr}</span>
        <button type="button" id="ui-cal-reset" class="text-[11px] font-semibold text-brand-teal hover:underline">Todo el mes</button>
      </div>
      <div class="flex flex-wrap gap-1 mb-2.5">
        <button type="button" data-preset="corte_ayer" class="px-2 py-1 rounded bg-amber-100 hover:bg-amber-200 border border-amber-300 text-[10px] font-bold text-amber-950" title="Excluye el dia de hoy conservando el 100% de la Meta del Mes">Corte Ayer · Meta 100%</button>
        <button type="button" data-preset="q1" class="px-2 py-1 rounded bg-slate-100 hover:bg-slate-200 text-[10px] font-semibold text-slate-700">1 al 15</button>
        <button type="button" data-preset="q2" class="px-2 py-1 rounded bg-slate-100 hover:bg-slate-200 text-[10px] font-semibold text-slate-700">16 al ${daysInMonth}</button>
        <button type="button" data-preset="last7" class="px-2 py-1 rounded bg-slate-100 hover:bg-slate-200 text-[10px] font-semibold text-slate-700">Ultimos 7d</button>
      </div>
      <div class="grid grid-cols-7 gap-1 text-center text-[10px] font-bold text-slate-400 mb-1">
        <div>Lu</div><div>Ma</div><div>Mi</div><div>Ju</div><div>Vi</div><div>Sa</div><div>Do</div>
      </div>
      <div class="grid grid-cols-7 gap-1">${celdas}</div>
      <p class="mt-2.5 text-[11px] text-slate-600 leading-snug">${hint}</p>
      <div class="mt-3 pt-2.5 border-t border-slate-100 flex items-center justify-end gap-2">
        <button type="button" id="ui-cal-cancel" class="px-2.5 py-1 rounded-md text-xs font-semibold text-slate-600 hover:bg-slate-100">Cerrar</button>
        <button type="button" id="ui-cal-apply" class="px-3 py-1 rounded-md text-xs font-semibold bg-brand-dark text-white hover:opacity-95">Aplicar rango</button>
      </div>
    `;

    pop.onclick = (e) => e.stopPropagation();

    pop.querySelectorAll('.ui-cal-day').forEach(btn => {
      btn.onclick = (e) => {
        e.stopPropagation();
        const iso = btn.dataset.iso;
        let autoAplicar = false;
        if (!calStartDay || (calStartDay && calEndDay)) {
          calStartDay = iso;
          calEndDay = null;
        } else {
          if (iso < calStartDay) {
            calEndDay = calStartDay;
            calStartDay = iso;
          } else {
            calEndDay = iso;
          }
          autoAplicar = true;
        }
        renderCalendarioPopover();
        if (autoAplicar) {
          const btnApply = document.getElementById('ui-cal-apply');
          if (btnApply) btnApply.click();
        }
      };
    });

    pop.querySelectorAll('[data-preset]').forEach(btn => {
      btn.onclick = () => {
        const p = btn.dataset.preset;
        if (p === 'corte_ayer') {
          calStartDay = null;
          calEndDay = null;
          toggleCalendarioPopover(false);
          if (typeof obtenerFechaAyerParaPeriodo === 'function' && typeof aplicarCorteAcumuladoMes === 'function') {
            const fAyer = obtenerFechaAyerParaPeriodo();
            if (fAyer) aplicarCorteAcumuladoMes(fAyer);
          }
          return;
        }
        if (p === 'q1') {
          calStartDay = prefix + '01';
          calEndDay = prefix + '15';
        } else if (p === 'q2') {
          calStartDay = prefix + '16';
          calEndDay = prefix + pad2(daysInMonth);
        } else if (p === 'last7') {
          const diasDisp = (lastData && lastData.filtros && lastData.filtros.dias) ? lastData.filtros.dias : [];
          const ultimo = diasDisp.length ? diasDisp[diasDisp.length - 1] : (prefix + pad2(daysInMonth));
          const uNum = parseInt(ultimo.slice(8, 10), 10) || daysInMonth;
          const iniNum = Math.max(1, uNum - 6);
          calStartDay = prefix + pad2(iniNum);
          calEndDay = prefix + pad2(uNum);
        }
        aplicarSeleccionCalendario();
      };
    });

    const btnReset = document.getElementById('ui-cal-reset');
    if (btnReset) btnReset.onclick = () => {
      calStartDay = null;
      calEndDay = null;
      if (typeof corteHastaFiltro !== 'undefined') corteHastaFiltro = '';
      const selCorte = document.getElementById('f-corte-hasta');
      if (selCorte) selCorte.value = '';
      if (typeof sincronizarControlesCorteAcumulado === 'function') sincronizarControlesCorteAcumulado();
      toggleCalendarioPopover(false);
      _setDiaSelectValue('', 'Todo el mes');
    };
    const btnCancel = document.getElementById('ui-cal-cancel');
    if (btnCancel) btnCancel.onclick = () => toggleCalendarioPopover(false);
    const btnApply = document.getElementById('ui-cal-apply');
    if (btnApply) btnApply.onclick = aplicarSeleccionCalendario;
  }

  function aplicarSeleccionCalendario() {
    toggleCalendarioPopover(false);
    if (!calStartDay) {
      _setDiaSelectValue('', 'Todo el mes');
      return;
    }
    const fin = calEndDay || calStartDay;
    if (calStartDay === fin) {
      _setDiaSelectValue(calStartDay, `Dia ${calStartDay}`);
    } else {
      const val = `${calStartDay}..${fin}`;
      _setDiaSelectValue(val, `Del ${calStartDay.slice(8, 10)} al ${fin.slice(8, 10)}`);
    }
  }

  function toggleCalendarioPopover(force) {
    const pop = document.getElementById('ui-cal-popover');
    if (!pop) return;
    calOpen = (typeof force === 'boolean') ? force : !calOpen;
    if (calOpen) {
      renderCalendarioPopover();
      pop.classList.remove('hidden');
    } else {
      pop.classList.add('hidden');
    }
  }

  function renderFilterChips() {
    const bar = document.getElementById('ui-chips-bar');
    const badge = document.getElementById('ui-adv-count');
    if (!bar) return;

    const defs = [
      { id: 'f-dia', label: 'Fecha' },
      { id: 'f-corte-hasta', label: 'Corte Mes (Meta 100%)' },
      { id: 'f-ubi', label: 'Ubi' },
      { id: 'f-zona', label: 'Zona', adv: true },
      { id: 'f-estado-ase', label: 'Estado', adv: true },
      { id: 'f-asesor', label: 'Asesor', adv: true },
      { id: 'f-usuario', label: 'Cotizador', adv: true },
      { id: 'f-linea', label: 'Linea', adv: true }
    ];

    const chips = [];
    let advCount = 0;
    defs.forEach(d => {
      const el = document.getElementById(d.id);
      if (!el || !el.value) return;
      if (d.adv) advCount++;
      let txt = el.value;
      if (d.id === 'f-dia' && txt.includes('..')) {
        const [a, b] = txt.split('..');
        txt = `${a} al ${b}`;
      }
      chips.push(`
        <span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-sky-50 border border-sky-200 text-[11px] font-semibold text-brand-dark">
          <span>${escHtml(d.label)}: ${escHtml(txt)}</span>
          <button type="button" data-clear-id="${d.id}" class="ui-chip-clear text-slate-400 hover:text-rose-600 font-bold leading-none">&times;</button>
        </span>
      `);
    });

    if (badge) {
      badge.textContent = advCount > 0 ? String(advCount) : '';
      badge.classList.toggle('hidden', advCount === 0);
    }

    if (!chips.length) {
      bar.innerHTML = '';
      bar.classList.add('hidden');
      return;
    }

    bar.classList.remove('hidden');
    bar.innerHTML = chips.join('') + `
      <button type="button" id="ui-clear-all-chips" class="text-[11px] font-semibold text-slate-500 hover:text-rose-600 ml-1">Quitar todos</button>
    `;

    bar.querySelectorAll('.ui-chip-clear').forEach(btn => {
      btn.onclick = () => {
        const id = btn.dataset.clearId;
        const el = document.getElementById(id);
        if (el) {
          el.value = '';
          if (id === 'f-dia') {
            calStartDay = null;
            calEndDay = null;
            actualizarTextoBotonCalendario();
          } else if (id === 'f-corte-hasta') {
            if (typeof corteHastaFiltro !== 'undefined') corteHastaFiltro = '';
            if (typeof sincronizarControlesCorteAcumulado === 'function') sincronizarControlesCorteAcumulado();
          }
          renderFilterChips();
          if (typeof cargarDashboard === 'function') cargarDashboard();
        }
      };
    });

    const btnAll = document.getElementById('ui-clear-all-chips');
    if (btnAll) {
      btnAll.onclick = () => {
        ['f-dia', 'f-corte-hasta', 'f-ubi', 'f-zona', 'f-estado-ase', 'f-asesor', 'f-usuario', 'f-linea'].forEach(id => {
          const el = document.getElementById(id);
          if (el) el.value = '';
        });
        if (typeof corteHastaFiltro !== 'undefined') corteHastaFiltro = '';
        if (typeof sincronizarControlesCorteAcumulado === 'function') sincronizarControlesCorteAcumulado();
        calStartDay = null;
        calEndDay = null;
        actualizarTextoBotonCalendario();
        renderFilterChips();
        if (typeof cargarDashboard === 'function') cargarDashboard();
      };
    }
  }

  function setupCleanFilterBar() {
    const fPer = document.getElementById('f-periodo');
    const fDia = document.getElementById('f-dia');
    const fUbi = document.getElementById('f-ubi');
    if (!fPer || !fDia || !fUbi || document.getElementById('ui-filter-shell')) return;

    const origRow = fPer.parentElement;
    origRow.id = 'ui-filter-shell';
    origRow.classList.add('relative');

    // Ocultar select f-dia nativo (se controla con el calendario rango)
    fDia.classList.add('hidden');

    // Crear contenedor del boton Calendario Rango + Popover + Boton rapido Corte Ayer (Meta 100%)
    const calWrap = document.createElement('div');
    calWrap.className = 'relative inline-flex items-center gap-1.5';
    calWrap.innerHTML = `
      <button type="button" id="ui-cal-btn" class="inline-flex items-center gap-2 bg-white border border-slate-300 hover:border-brand-teal text-xs rounded-md px-2.5 py-1.5 text-slate-800 font-medium shadow-xs transition">
        <svg class="w-3.5 h-3.5 text-brand-teal" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z"/></svg>
        <span id="ui-cal-btn-label">Todo el mes</span>
      </button>
      <button type="button" id="ui-btn-corte-ayer" onclick="window.toggleCorteAyerMetaCompleta && window.toggleCorteAyerMetaCompleta()" title="Excluye las ventas de hoy conservando el 100% de la Meta del Mes" class="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md text-xs font-semibold border transition bg-white text-slate-700 border-slate-300 hover:bg-amber-50 hover:border-amber-300 hover:text-amber-900">
        <svg class="w-3.5 h-3.5 shrink-0 text-amber-600" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"/></svg>
        <span id="ui-lbl-corte-ayer">Corte Ayer</span>
      </button>
      <div id="ui-cal-popover" class="hidden absolute left-0 top-full mt-2 w-[285px] bg-white border border-slate-200 rounded-xl shadow-xl p-3.5 z-50"></div>
    `;
    fDia.parentElement.insertBefore(calWrap, fDia);

    // Boton Filtros Avanzados
    const advBtn = document.createElement('button');
    advBtn.type = 'button';
    advBtn.id = 'ui-adv-btn';
    advBtn.className = 'inline-flex items-center gap-1.5 bg-slate-100 hover:bg-slate-200 border border-slate-300 text-xs font-semibold rounded-md px-2.5 py-1.5 text-slate-700 transition';
    advBtn.innerHTML = `
      <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 4a1 1 0 011-1h16a1 1 0 011 1v2.586a1 1 0 01-.293.707l-6.414 6.414a1 1 0 00-.293.707V17l-4 4v-6.586a1 1 0 00-.293-.707L3.293 7.293A1 1 0 013 6.586V4z"/></svg>
      <span>Filtros avanzados</span>
      <span id="ui-adv-count" class="hidden px-1.5 py-0.2 rounded-full bg-brand-teal text-white text-[10px] font-bold">0</span>
    `;
    fUbi.parentElement.insertBefore(advBtn, fUbi.nextSibling);

    // Panel colapsable para filtros secundarios
    const advPanel = document.createElement('div');
    advPanel.id = 'ui-adv-panel';
    advPanel.className = 'hidden w-full mt-2 pt-2 border-t border-slate-200 flex flex-wrap items-center gap-2';
    ['f-zona', 'f-estado-ase', 'f-asesor', 'f-usuario', 'f-linea'].forEach(id => {
      const el = document.getElementById(id);
      if (el) advPanel.appendChild(el);
    });
    origRow.appendChild(advPanel);

    // Barra de Chips removibles integrada en la misma linea de filtros (ahorra 32px de alto)
    const chipsBar = document.createElement('div');
    chipsBar.id = 'ui-chips-bar';
    chipsBar.className = 'hidden inline-flex flex-wrap items-center gap-1 ml-1 pl-2 border-l border-slate-200';
    origRow.insertBefore(chipsBar, advPanel);

    document.getElementById('ui-cal-btn').onclick = (e) => {
      e.stopPropagation();
      toggleCalendarioPopover();
    };
    advBtn.onclick = () => {
      advOpen = !advOpen;
      advPanel.classList.toggle('hidden', !advOpen);
    };

    document.addEventListener('click', (e) => {
      const pop = document.getElementById('ui-cal-popover');
      const btn = document.getElementById('ui-cal-btn');
      if (calOpen && pop && !pop.contains(e.target) && btn && !btn.contains(e.target)) {
        toggleCalendarioPopover(false);
      }
    });

    fPer.addEventListener('change', () => {
      calStartDay = null;
      calEndDay = null;
      actualizarTextoBotonCalendario();
    });
  }

  // --------------------------------------------------------------------------
  // 5. SLIDE-OVER DRAWER (RADIOGRAFIA DEL ASESOR)
  // --------------------------------------------------------------------------
  window.cerrarDrawerAsesor = function () {
    const bd = document.getElementById('ui-drawer-backdrop');
    const pn = document.getElementById('ui-drawer-panel');
    if (bd) bd.classList.remove('open');
    if (pn) pn.classList.remove('open');
  };

  window.abrirDrawerAsesor = async function (codAsesor, nombreAsesor, tabInicial) {
    ensureGlobalOverlays();
    const bd = document.getElementById('ui-drawer-backdrop');
    const pn = document.getElementById('ui-drawer-panel');
    const body = document.getElementById('ui-drw-body');
    const hNom = document.getElementById('ui-drw-nombre');
    const hSub = document.getElementById('ui-drw-sub');
    const btnFil = document.getElementById('ui-drw-btn-filtrar');

    if (hNom) hNom.textContent = nombreAsesor || ('Asesor ' + codAsesor);
    if (hSub) hSub.textContent = 'Cargando radiografia desde Spring ERP...';
    if (body) {
      body.innerHTML = `
        <div class="animate-pulse space-y-3">
          <div class="grid grid-cols-2 gap-3"><div class="h-16 bg-slate-200 rounded-xl"></div><div class="h-16 bg-slate-200 rounded-xl"></div></div>
          <div class="h-28 bg-slate-200 rounded-xl"></div>
          <div class="h-32 bg-slate-200 rounded-xl"></div>
        </div>
      `;
    }
    if (btnFil) {
      const selAct = (document.getElementById('f-asesor') || {}).value || '';
      const yaFiltrado = Boolean(nombreAsesor && selAct === nombreAsesor);
      btnFil.textContent = yaFiltrado
        ? 'Quitar filtro de este asesor'
        : 'Filtrar todo el tablero por este asesor';
      btnFil.className = yaFiltrado
        ? 'px-3.5 py-2 rounded-lg bg-rose-700 text-white text-xs font-semibold hover:opacity-95'
        : 'px-3.5 py-2 rounded-lg bg-brand-teal text-white text-xs font-semibold hover:opacity-95';
      btnFil.onclick = () => {
        cerrarDrawerAsesor();
        if (nombreAsesor) {
          _aplicarFiltroAsesorReal(nombreAsesor);
        }
      };
    }

    bd.classList.add('open');
    pn.classList.add('open');

    try {
      const per = (document.getElementById('f-periodo') || {}).value || '';
      const diaRaw = (document.getElementById('f-dia') || {}).value || '';
      const corteAct = (typeof corteHastaFiltro !== 'undefined' && corteHastaFiltro) ? String(corteHastaFiltro) : '';
      const dia = diaRaw || (corteAct && /^\d{4}[_-]\d{2}$/.test(per) ? `${per.replace('_', '-')}-01..${corteAct}` : '');
      const usarReglas = (typeof aplicarReglas !== 'undefined') ? (aplicarReglas ? '1' : '0') : '1';
      const qs = new URLSearchParams({ periodo: per, dia: dia, cod_asesor: String(codAsesor || ''), reglas: usarReglas });
      const res = await fetch('/api/asesor_radiografia?' + qs.toString());
      const d = await res.json();
      if (!d.ok) {
        body.innerHTML = `<div class="p-4 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800">${escHtml(d.error || 'No se pudo cargar el detalle.')}</div>`;
        return;
      }

      const r = d.resumen || {};
      if (hSub) hSub.textContent = `Cod: ${codAsesor} | ${r.zona || '-'} (${r.ubi || '-'}) | ${r.pedidos || 0} pedidos (${r.pendientes || 0} pendientes)`;

      // Mini grafico de barras diario (estilo ejecutivo con pico resaltado y promedio)
      const serie = d.serie_diaria || [];
      const valsSerie = serie.map(x => Number(x.venta_usd || 0));
      const maxV = Math.max(1, ...valsSerie);
      const diasConVenta = valsSerie.filter(v => v > 0);
      const promV = diasConVenta.length ? (diasConVenta.reduce((a, b) => a + b, 0) / diasConVenta.length) : 0;
      const promBottomPx = Math.max(4, Math.min(72, Math.round((promV / maxV) * 72)));

      const barrasHTML = serie.length
        ? `<div class="flex items-center justify-between text-[10px] text-slate-500 mb-2 tabular-nums">
            <span>Pico diario: <strong class="text-slate-800">${fmtUSD0(maxV)}</strong></span>
            <span>Prom. dia activo: <strong class="text-brand-teal">${fmtUSD0(promV)}</strong></span>
          </div>
          <div class="relative pt-2">
            <div style="bottom:${promBottomPx + 18}px; border-top: 1px dashed #94A3B8;" class="absolute left-0 right-0 pointer-events-none opacity-70"></div>
            <div class="flex items-end gap-1 h-24">${serie.map(x => {
              const val = Number(x.venta_usd || 0);
              const hPx = val > 0 ? Math.max(5, Math.round((val / maxV) * 72)) : 2;
              const esPico = val > 0 && val === maxV;
              const bgHex = val <= 0 ? '#E2E8F0' : (esPico ? '#059669' : '#074F69');
              return `<div class="flex-1 flex flex-col items-center justify-end group" title="${escHtml(x.dia)}: ${fmtUSD0(val)}">
                <div class="w-full rounded-t transition-opacity group-hover:opacity-80" style="height:${hPx}px; min-width:5px; background-color:${bgHex};"></div>
                <span class="text-[9px] font-medium ${esPico ? 'text-emerald-700 font-bold' : 'text-slate-400'} mt-1 tabular-nums">${escHtml(String(x.dia || '').slice(8, 10))}</span>
              </div>`;
            }).join('')}</div>
          </div>`
        : '<p class="text-xs text-slate-400">Sin ventas diarias en el rango seleccionado.</p>';

      const listaClientes = (d.clientes_todos && d.clientes_todos.length) ? d.clientes_todos : (d.top_clientes || []);
      const listaFacturas = d.facturas_detalle || [];
      const movsOf = d.movimientos_oficiales || {};
      const listaDocsOf = movsOf.documentos || [];
      const listaRefact = movsOf.refacturaciones || [];
      const cantNC = Number(movsOf.cant_nc || 0);
      const cantRefactPares = Number(movsOf.cant_refact_pares || 0);

      const refactCardsHTML = listaRefact.length
        ? `<div class="mb-2.5 space-y-1.5">${listaRefact.map(rf => `
            <div class="rounded-lg border border-amber-200 bg-amber-50/70 p-2 text-[11px]">
              <div class="flex items-center justify-between gap-2">
                <span class="font-bold text-amber-900 truncate">${escHtml(rf.cliente)}</span>
                <span class="px-1.5 py-0.5 rounded bg-amber-200/80 text-amber-950 font-extrabold text-[9px] shrink-0">REFACTURACION NETA $0</span>
              </div>
              <div class="mt-1 grid grid-cols-2 gap-1.5 text-[10px] tabular-nums">
                <div class="bg-white/80 rounded px-1.5 py-1 border border-rose-200">
                  <span class="font-bold text-rose-700">1. NC #${escHtml(rf.nc_nro || rf.nc_comp)}</span>
                  <div class="text-rose-700 font-extrabold">-${fmtUSD(rf.monto_usd)}</div>
                  <div class="text-slate-400 text-[9px]">${escHtml(String(rf.nc_fecha || '').slice(0, 16))}</div>
                </div>
                <div class="bg-white/80 rounded px-1.5 py-1 border border-emerald-200">
                  <span class="font-bold text-emerald-700">2. FA #${escHtml(rf.fa_nro || rf.fa_comp)}</span>
                  <div class="text-emerald-700 font-extrabold">+${fmtUSD(rf.monto_usd)}</div>
                  <div class="text-slate-400 text-[9px]">${escHtml(String(rf.fa_fecha || '').slice(0, 16))}</div>
                </div>
              </div>
            </div>`).join('')}</div>`
        : '';

      const movHTML = (listaDocsOf.length || listaRefact.length)
        ? refactCardsHTML + listaDocsOf.map(m => {
            const esNC = m.tipo === 'NC';
            const badgeCls = m.es_refacturacion
              ? 'bg-amber-100 text-amber-900 border border-amber-300'
              : (esNC ? 'bg-rose-100 text-rose-800 border border-rose-200' : 'bg-emerald-100 text-emerald-800 border border-emerald-200');
            const montoCls = esNC ? 'text-rose-700' : 'text-emerald-700';
            const signo = esNC ? '' : '+';
            return `
              <div class="flex items-center justify-between py-1.5 border-b border-slate-100 last:border-0 text-xs">
                <div class="min-w-0 pr-2">
                  <div class="flex items-center gap-1.5 flex-wrap">
                    <span class="px-1.5 py-0.5 rounded text-[9px] font-extrabold ${badgeCls}">${escHtml(m.etiqueta || m.tipo)}</span>
                    <span class="font-mono font-bold text-slate-800">${escHtml(m.nro || m.comprobante)}</span>
                    <span class="text-[10px] text-slate-400">${escHtml(String(m.fecha_hora || m.fecha || '').slice(0, 16))}</span>
                  </div>
                  <p class="text-[10px] text-slate-500 truncate mt-0.5">${escHtml(m.cliente)} (${m.items || 0} items)</p>
                </div>
                <div class="text-right shrink-0 tabular-nums">
                  <p class="font-bold ${montoCls}">${signo}${fmtUSD(m.monto_usd)}</p>
                  <p class="text-[9px] text-slate-400">Comp. ${escHtml(m.comprobante)}</p>
                </div>
              </div>`;
          }).join('')
        : '<p class="text-xs text-slate-400">Sin comprobantes oficiales registrados en este corte.</p>';

      const cliHTML = listaClientes.length
        ? listaClientes.map((c, idx) => `
            <div class="flex items-center justify-between py-1.5 border-b border-slate-100 last:border-0 text-xs">
              <div class="min-w-0 pr-2">
                <p class="font-semibold text-slate-800 truncate"><span class="text-[10px] text-slate-400 mr-1">${idx + 1}.</span>${escHtml(c.cliente)}</p>
                <p class="text-[10px] text-slate-500">${c.facturas || c.pedidos || 0} fac. | ${c.pedidos || 0} ped.</p>
              </div>
              <div class="text-right shrink-0">
                <p class="font-bold text-emerald-700">${fmtUSD0(c.venta_usd)}</p>
                <p class="text-[10px] font-semibold ${Number(c.margen_pct || 0) >= 40 ? 'text-emerald-600' : 'text-rose-600'}">${Number(c.margen_pct || 0).toFixed(1)}% mg</p>
              </div>
            </div>`).join('')
        : '<p class="text-xs text-slate-400">Sin facturacion registrada.</p>';

      const facHTML = listaFacturas.length
        ? listaFacturas.map(f => `
            <div class="flex items-center justify-between py-1.5 border-b border-slate-100 last:border-0 text-xs">
              <div class="min-w-0 pr-2">
                <p class="font-mono font-bold text-slate-800">${escHtml(f.nro)} <span class="font-sans font-normal text-[10px] text-slate-400">(${escHtml(f.fecha)})</span></p>
                <p class="text-[10px] text-slate-500 truncate">${escHtml(f.cliente)}</p>
              </div>
              <div class="text-right shrink-0">
                <p class="font-bold text-emerald-700">${fmtUSD0(f.venta_usd)}</p>
                <p class="text-[10px] font-semibold ${Number(f.margen_pct || 0) >= 40 ? 'text-emerald-600' : 'text-rose-600'}">${Number(f.margen_pct || 0).toFixed(1)}% mg</p>
              </div>
            </div>`).join('')
        : '<p class="text-xs text-slate-400">Sin facturas emitidas en este rango.</p>';

      const pendHTML = (d.pendientes || []).length
        ? d.pendientes.map(p => `
            <div class="flex items-center justify-between py-1.5 border-b border-slate-100 last:border-0 text-xs">
              <div class="min-w-0 pr-2">
                <p class="font-mono font-bold text-slate-800">${escHtml(p.nro)} <span class="font-sans font-normal text-slate-400">(${escHtml(p.fecha)})</span></p>
                <p class="text-[10px] text-slate-500 truncate">${escHtml(p.cliente)}</p>
              </div>
              <span class="font-bold text-amber-700 shrink-0">${fmtUSD0(p.monto_usd)}</span>
            </div>`).join('')
        : '<p class="text-xs text-emerald-700 font-medium">Sin pedidos pendientes por facturar.</p>';

      const skuHTML = (d.skus_bajo_mg || []).length
        ? d.skus_bajo_mg.map(s => `
            <div class="flex items-center justify-between py-1.5 border-b border-slate-100 last:border-0 text-xs">
              <div class="min-w-0 pr-2">
                <p class="font-mono font-semibold text-slate-800">${escHtml(s.codigo)} <span class="font-sans text-[10px] text-slate-400">${escHtml(s.linea)}</span></p>
                <p class="text-[10px] text-slate-500 truncate">${escHtml(s.descripcion)}</p>
              </div>
              <div class="text-right shrink-0">
                <p class="font-bold ${s.margen_pct < 30 ? 'text-rose-700' : 'text-amber-700'}">${s.margen_pct.toFixed(1)}%</p>
                <p class="text-[10px] text-slate-500">${fmtUSD0(s.venta_usd)}</p>
              </div>
            </div>`).join('')
        : '<p class="text-xs text-slate-400">Sin SKUs con margen critico en este rango.</p>';

      body.innerHTML = `
        <div class="grid grid-cols-2 gap-2.5">
          <div class="bg-white rounded-xl border border-slate-200 p-3">
            <p class="text-[10px] font-bold uppercase text-slate-500">Venta Neta</p>
            <p class="text-lg font-bold text-emerald-700">${fmtUSD0(r.venta_usd || 0)}</p>
            ${cantNC > 0 ? `<p class="text-[10px] text-slate-500 mt-0.5 tabular-nums">Bruta: ${fmtUSD0(movsOf.venta_bruta_usd || 0)} | NC: <span class="text-rose-700 font-semibold">${fmtUSD0(movsOf.notas_credito_usd || 0)}</span>${cantRefactPares > 0 ? ` <span class="px-1 rounded bg-amber-100 text-amber-800 font-bold text-[9px]">${cantRefactPares} Refact.</span>` : ''}</p>` : ''}
          </div>
          <div class="bg-white rounded-xl border border-slate-200 p-3">
            <p class="text-[10px] font-bold uppercase text-slate-500">Margen Real</p>
            <p class="text-lg font-bold text-brand-dark">${fmtUSD0(r.margen_usd || 0)} <span class="text-xs font-semibold text-emerald-700">(${Number(r.margen_pct || 0).toFixed(1)}%)</span></p>
          </div>
        </div>

        <div class="bg-white rounded-xl border border-slate-200 p-3.5">
          <h4 class="text-[11px] font-bold uppercase text-slate-700 mb-1">Tendencia Diaria de Ventas</h4>
          ${barrasHTML}
        </div>

        <div class="grid grid-cols-4 gap-1.5">
          <div class="bg-slate-50 rounded-lg border border-slate-200 p-2 text-center">
            <p class="text-[9px] font-bold uppercase text-slate-500">Clientes</p>
            <p class="text-sm font-bold text-brand-dark">${r.clientes_unicos || listaClientes.length}</p>
          </div>
          <div class="bg-slate-50 rounded-lg border border-slate-200 p-2 text-center">
            <p class="text-[9px] font-bold uppercase text-slate-500">Facturas</p>
            <p class="text-sm font-bold text-slate-800">${r.facturas_emitidas || listaFacturas.length}</p>
            <p class="text-[9px] text-slate-500">${Number(r.fac_por_cliente || 0).toFixed(1)}/cli</p>
          </div>
          <div class="bg-slate-50 rounded-lg border border-slate-200 p-2 text-center">
            <p class="text-[9px] font-bold uppercase text-slate-500">Ticket Fac</p>
            <p class="text-sm font-bold text-emerald-700">${fmtUSD0(r.ticket_prom_fac || 0)}</p>
          </div>
          <div class="bg-slate-50 rounded-lg border border-slate-200 p-2 text-center">
            <p class="text-[9px] font-bold uppercase text-slate-500">Top 5</p>
            <p class="text-sm font-bold ${Number(r.top5_pct || 0) >= 75 ? 'text-amber-700' : 'text-brand-teal'}">${Number(r.top5_pct || 0).toFixed(0)}%</p>
          </div>
        </div>

        <div class="bg-white rounded-xl border border-slate-200 p-3.5">
          <div class="flex items-center justify-between gap-2 mb-2 flex-wrap">
            <h4 class="text-[11px] font-bold uppercase text-slate-700">Cartera y Comprobantes</h4>
            <div class="inline-flex bg-slate-100 p-0.5 rounded-md">
              <button type="button" id="drw-tab-cli" onclick="['cli','fac','mov'].forEach(k=>{document.getElementById('drw-pane-'+k).classList.toggle('hidden',k!=='cli');document.getElementById('drw-tab-'+k).className=k==='cli'?'px-2 py-0.5 text-[10px] font-bold rounded bg-brand-dark text-white':'px-2 py-0.5 text-[10px] font-semibold rounded text-slate-600';});" class="px-2 py-0.5 text-[10px] font-bold rounded bg-brand-dark text-white">Clientes (${listaClientes.length})</button>
              <button type="button" id="drw-tab-fac" onclick="['cli','fac','mov'].forEach(k=>{document.getElementById('drw-pane-'+k).classList.toggle('hidden',k!=='fac');document.getElementById('drw-tab-'+k).className=k==='fac'?'px-2 py-0.5 text-[10px] font-bold rounded bg-brand-dark text-white':'px-2 py-0.5 text-[10px] font-semibold rounded text-slate-600';});" class="px-2 py-0.5 text-[10px] font-semibold rounded text-slate-600">Facturas (${listaFacturas.length})</button>
              <button type="button" id="drw-tab-mov" onclick="['cli','fac','mov'].forEach(k=>{document.getElementById('drw-pane-'+k).classList.toggle('hidden',k!=='mov');document.getElementById('drw-tab-'+k).className=k==='mov'?'px-2 py-0.5 text-[10px] font-bold rounded bg-brand-dark text-white':'px-2 py-0.5 text-[10px] font-semibold rounded text-slate-600';});" class="px-2 py-0.5 text-[10px] font-semibold rounded ${cantNC > 0 ? 'text-amber-800 bg-amber-100/80' : 'text-slate-600'}">NC / Refact (${listaDocsOf.length})</button>
            </div>
          </div>
          <div id="drw-pane-cli" class="max-h-60 overflow-y-auto pr-1">${cliHTML}</div>
          <div id="drw-pane-fac" class="hidden max-h-60 overflow-y-auto pr-1">${facHTML}</div>
          <div id="drw-pane-mov" class="hidden max-h-72 overflow-y-auto pr-1">${movHTML}</div>
        </div>

        <div class="bg-white rounded-xl border border-slate-200 p-3.5">
          <h4 class="text-[11px] font-bold uppercase text-slate-700 mb-2">Pedidos Pendientes por Facturar (${r.pendientes || 0})</h4>
          ${pendHTML}
        </div>

        <div class="bg-white rounded-xl border border-slate-200 p-3.5">
          <h4 class="text-[11px] font-bold uppercase text-rose-700 mb-2">Radar Precios: SKUs con Menor Margen</h4>
          ${skuHTML}
        </div>
      `;
      if (tabInicial && ['cli', 'fac', 'mov'].includes(tabInicial)) {
        const btnTab = document.getElementById('drw-tab-' + tabInicial);
        if (btnTab) btnTab.click();
      }
    } catch (err) {
      body.innerHTML = `<div class="p-4 rounded-xl bg-rose-50 border border-rose-200 text-xs text-rose-800">Error de conexion al consultar radiografia.</div>`;
    }
  };

  // --------------------------------------------------------------------------
  // 6. WRAPPERS DE cargarDashboard y ejecutarSync PARA SKELETONS Y TOASTS
  // --------------------------------------------------------------------------
  
  function _buscarCodPorNombre(nombre) {
    const target = String(nombre || '').trim().toUpperCase();
    const lista = ((typeof lastData !== 'undefined' && lastData) && (typeof lastData !== 'undefined' && lastData).resumen_asesores) ? (typeof lastData !== 'undefined' && lastData).resumen_asesores : [];
    const hit = lista.find(r => String(r.Asesor || '').trim().toUpperCase() === target);
    return hit ? String(hit.Cod_Asesor_Norm || '').trim() : '';
  }

  function _aplicarFiltroAsesorReal(nombreAsesor) {
    const sel = document.getElementById('f-asesor');
    if (!sel) return;
    sel.value = (sel.value === nombreAsesor) ? '' : nombreAsesor;
    if (typeof window.cargarDashboard === 'function') {
      window.cargarDashboard();
    }
  }

  function hookSeleccionarAsesorGlobal() {
    if (typeof window.seleccionarAsesor === 'function' && !window.seleccionarAsesor.__drawerWrapped) {
      const origSel = window.seleccionarAsesor;
      window._origSeleccionarAsesor = origSel;
      const wrappedSel = function (nombre) {
        const nom = String(nombre || '').trim();
        if (!nom) return origSel.apply(this, arguments);
        const cod = _buscarCodPorNombre(nom);
        if (cod && cod !== '001' && cod !== '030' && !nom.toUpperCase().startsWith('OFICINA')) {
          window.abrirDrawerAsesor(cod, nom);
          return;
        }
        return origSel.apply(this, arguments);
      };
      wrappedSel.__drawerWrapped = true;
      window.seleccionarAsesor = wrappedSel;
    }
  }

  // --------------------------------------------------------------------------
  // 7. PESTAÑAS DE TRABAJO ERP (MULTI-TAB WORKSPACE) & BUSCADOR DE SIDEBAR
  // --------------------------------------------------------------------------
  const ERP_TAB_LABELS = {
    general: 'Tablero General',
    calendario: 'Calendario y Horas',
    velocimetros: 'Metas y Rentabilidad',
    rentabilidad: 'Rentabilidad',
    margen_clientes: 'Margen por Cliente',
    clientes: 'Clientes y Pareto',
    historico: 'Evolución Histórica',
    cotizaciones: 'Cotizaciones (Doc)',
    comprobantes: 'Comprobantes',
    promociones: 'Promociones',
    mlpricing: 'Precios IA',
    almacen: 'Almacén',
    admin: 'Administrador',
    roles_cuentas: 'Roles y Cuentas',
    'ext:radar_margen': 'Radar Margen',
    'ext:consulta_stock': 'Consulta Stock',
    'ext:salidas_diarias': 'Salidas Diarias',
    'ext:transito_almacenes': 'Tránsito Almacenes',
    'ext:ordenes_compra': 'OC e Importaciones',
  };

  let erpOpenTabs = [];
  let erpActiveTab = 'general';

  function _loadErpTabs() {
    try {
      const saved = JSON.parse(sessionStorage.getItem('tc_erp_open_tabs') || 'null');
      if (Array.isArray(saved) && saved.length) {
        erpOpenTabs = saved.filter(k => ERP_TAB_LABELS[k]).slice(0, 6);
      }
    } catch (_) {}
    if (!erpOpenTabs.length) erpOpenTabs = ['general'];
  }

  function _saveErpTabs() {
    try { sessionStorage.setItem('tc_erp_open_tabs', JSON.stringify(erpOpenTabs)); } catch (_) {}
  }

  function _isTabPermitted(tabKey) {
    if (tabKey.startsWith('ext:')) {
      const navMap = {
        'ext:radar_margen': 'nav-radar-margen',
        'ext:consulta_stock': 'nav-consulta-stock',
        'ext:salidas_diarias': 'nav-salidas-diarias',
        'ext:transito_almacenes': 'nav-transito-almacenes',
        'ext:ordenes_compra': 'nav-ordenes-compra',
      };
      const nb = document.getElementById(navMap[tabKey]);
      return Boolean(nb && !nb.classList.contains('hidden') && nb.style.display !== 'none');
    }
    const navId = tabKey === 'roles_cuentas'
      ? 'nav-roles-cuentas'
      : (tabKey === 'margen_clientes'
        ? 'nav-margen-clientes'
        : (tabKey === 'almacen' ? 'nav-almacen-dashboard' : ('nav-' + tabKey)));
    const btn = document.getElementById(navId) || (tabKey === 'almacen' ? document.getElementById('nav-almacen') : null);
    if (!btn) return tabKey === 'general';
    return !btn.classList.contains('hidden') && btn.style.display !== 'none';
  }

  function renderErpWorkspaceTabs() {
    const listEl = document.getElementById('tc-erp-tabs-list');
    if (!listEl) return;
    const validTabs = erpOpenTabs.filter(_isTabPermitted);
    if (!validTabs.length) {
      const cands = ['ext:salidas_diarias', 'ext:ordenes_compra', 'ext:transito_almacenes', 'ext:consulta_stock', 'almacen', 'general'];
      const firstOk = cands.find(_isTabPermitted) || 'general';
      validTabs.push(firstOk);
    }
    erpOpenTabs = validTabs;

    listEl.innerHTML = erpOpenTabs.map(tk => {
      const isAct = tk === erpActiveTab;
      const canClose = erpOpenTabs.length > 1;
      const lbl = ERP_TAB_LABELS[tk] || tk;
      return `
        <div class="tc-erp-tab ${isAct ? 'active' : ''}" data-erp-tab="${escHtml(tk)}" title="Cambiar a ${escHtml(lbl)}">
          <span class="tc-erp-tab-dot"></span>
          <span>${escHtml(lbl)}</span>
          ${canClose ? `<span class="tc-erp-tab-close" data-close-tab="${escHtml(tk)}" title="Cerrar pestaña">&times;</span>` : ''}
        </div>
      `;
    }).join('');

    listEl.querySelectorAll('.tc-erp-tab').forEach(tabEl => {
      tabEl.onclick = (ev) => {
        const closeBtn = ev.target && ev.target.closest ? ev.target.closest('[data-close-tab]') : null;
        if (closeBtn) {
          ev.stopPropagation();
          const closeKey = closeBtn.getAttribute('data-close-tab');
          erpOpenTabs = erpOpenTabs.filter(x => x !== closeKey);
          _saveErpTabs();
          if (erpActiveTab === closeKey && erpOpenTabs.length) {
            _activateErpTab(erpOpenTabs[erpOpenTabs.length - 1]);
          } else {
            renderErpWorkspaceTabs();
          }
          return;
        }
        const tk = tabEl.getAttribute('data-erp-tab');
        if (tk) _activateErpTab(tk);
      };
    });
  }

  function _activateErpTab(tk) {
    if (tk.startsWith('ext:')) {
      const navMap = {
        'ext:radar_margen': 'nav-radar-margen',
        'ext:consulta_stock': 'nav-consulta-stock',
        'ext:salidas_diarias': 'nav-salidas-diarias',
        'ext:transito_almacenes': 'nav-transito-almacenes',
        'ext:ordenes_compra': 'nav-ordenes-compra',
      };
      const nb = document.getElementById(navMap[tk]);
      if (nb) nb.click();
      erpActiveTab = tk;
      renderErpWorkspaceTabs();
      return;
    }
    if (typeof window.cambiarVista === 'function') {
      window.cambiarVista(tk);
    }
  }

  function registerErpTabVisit(tk) {
    if (!ERP_TAB_LABELS[tk]) return;
    erpActiveTab = tk;
    if (!erpOpenTabs.includes(tk)) {
      if (erpOpenTabs.length >= 6) {
        erpOpenTabs.splice(1, 1);
      }
      erpOpenTabs.push(tk);
    }
    _saveErpTabs();
    renderErpWorkspaceTabs();
  }

  window.filtrarModulosSidebar = function (qRaw) {
    const q = String(qRaw || '')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .trim()
      .toLowerCase();
    const nav = document.querySelector('#sidebar nav');
    if (!nav) return;
    nav.querySelectorAll('button.sb-item, a.sb-item').forEach(btn => {
      if (btn.getAttribute('data-always-hidden') === '1') return;
      if (btn.classList.contains('hidden')) return;
      if (!q) {
        btn.style.removeProperty('display');
        return;
      }
      const txt = String(btn.textContent || btn.title || '')
        .normalize('NFD')
        .replace(/[\u0300-\u036f]/g, '')
        .toLowerCase();
      btn.style.display = txt.includes(q) ? '' : 'none';
    });
    if (q === '' && typeof window.__aplicarGuardSidebarDinamico === 'function') {
      window.__aplicarGuardSidebarDinamico();
    }
  };

  function setupErpWorkspaceAndSidebarSearch() {
    _loadErpTabs();
    if (typeof window.cambiarVista === 'function' && !window.cambiarVista.__erpTabsWrapped) {
      const prevCV = window.cambiarVista;
      const wrappedCV = function (vista) {
        const res = prevCV.apply(this, arguments);
        registerErpTabVisit(typeof vistaActual !== 'undefined' ? vistaActual : vista);
        return res;
      };
      wrappedCV.__erpTabsWrapped = true;
      window.cambiarVista = wrappedCV;
    }

    document.addEventListener('click', (ev) => {
      const nb = ev.target && ev.target.closest ? ev.target.closest('#sidebar button, #sidebar a') : null;
      if (!nb || !nb.id) return;
      const extMap = {
        'nav-radar-margen': { key: 'ext:radar_margen', area: 'PRICING · RADAR DIARIO', code: 'MOD-RAD-15' },
        'nav-consulta-stock': { key: 'ext:consulta_stock', area: 'INVENTARIO · STOCK ERP', code: 'MOD-STK-16' },
        'nav-salidas-diarias': { key: 'ext:salidas_diarias', area: 'ABASTECIMIENTO · SALIDAS', code: 'MOD-SAL-19' },
        'nav-transito-almacenes': { key: 'ext:transito_almacenes', area: 'LOGÍSTICA · TRÁNSITO', code: 'MOD-TRN-17' },
        'nav-ordenes-compra': { key: 'ext:ordenes_compra', area: 'ABASTECIMIENTO · OC', code: 'MOD-COM-18' },
      };
      if (extMap[nb.id]) {
        registerErpTabVisit(extMap[nb.id].key);
        if (typeof window.actualizarBreadcrumbERP === 'function') {
          window.actualizarBreadcrumbERP('', extMap[nb.id].area, extMap[nb.id].code);
        }
      }
    });

    document.addEventListener('keydown', (ev) => {
      if (ev.key === '/' && !ev.ctrlKey && !ev.metaKey && !ev.altKey) {
        const tag = (document.activeElement && document.activeElement.tagName) || '';
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
        const inp = document.getElementById('sb-module-filter');
        if (inp && inp.offsetParent !== null) {
          ev.preventDefault();
          inp.focus();
        }
      }
    });

    setTimeout(renderErpWorkspaceTabs, 350);
    setTimeout(renderErpWorkspaceTabs, 1400);
  }

  function hookCoreFunctions() {
    if (typeof window.cargarDashboard === 'function' && !window.cargarDashboard.__uiWrapped) {
      const origCargar = window.cargarDashboard;
      const wrapped = async function () {
        setLoadingState(true);
        try {
          const out = await origCargar.apply(this, arguments);
          actualizarTextoBotonCalendario();
          renderFilterChips();
          actualizarPacingBar();
          return out;
        } finally {
          setLoadingState(false);
        }
      };
      wrapped.__uiWrapped = true;
      window.cargarDashboard = wrapped;
    }

    if (typeof window.ejecutarSync === 'function' && !window.ejecutarSync.__uiWrapped) {
      const origSync = window.ejecutarSync;
      const wrappedSync = async function () {
        mostrarToast('Sincronizando datos con Spring ERP...', 'info');
        setLoadingState(true);
        try {
          const out = await origSync.apply(this, arguments);
          mostrarToast('Sincronizacion completada correctamente.', 'ok');
          return out;
        } catch (e) {
          mostrarToast('Error durante la sincronizacion con Spring ERP.', 'err');
          throw e;
        } finally {
          setLoadingState(false);
        }
      };
      wrappedSync.__uiWrapped = true;
      window.ejecutarSync = wrappedSync;
    }
  }

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      cerrarDrawerAsesor();
      if (calOpen) toggleCalendarioPopover(false);
      if (presMode) toggleModoPresentacion(false);
    }
  });

  document.addEventListener('DOMContentLoaded', () => {
    injectEnterpriseStyles();
    ensureGlobalOverlays();
    setupHeaderEnhancements();
    setupCleanFilterBar();
    setupErpWorkspaceAndSidebarSearch();
    hookCoreFunctions();
    hookSeleccionarAsesorGlobal();
    setTimeout(() => {
      actualizarTextoBotonCalendario();
      renderFilterChips();
      actualizarPacingBar();
    }, 600);
  });
})();
