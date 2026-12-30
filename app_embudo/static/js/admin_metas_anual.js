(function () {
  let _maAnio = 2026;
  let _maData = null;
  let _maFilas = [];
  let _maDirtySet = new Set();
  let _maMounted = false;
  let _maNavInactiveCls = '';

  const _ROLES_PERMITIDOS = ['ADMIN_MAESTRO', 'GERENCIA_REPUESTOS', 'JEFE_COMERCIAL'];

  function _esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  function _usd0(n) {
    const v = Number(n || 0);
    return (v < 0 ? '-' : '') + '$' + Math.abs(Math.round(v)).toLocaleString('en-US');
  }

  function _mostrarAviso(msg, esError = false) {
    const box = document.getElementById('ma-msg-feedback');
    if (!box) return;
    box.textContent = msg;
    box.className = esError
      ? 'text-xs font-semibold px-3 py-1.5 rounded bg-rose-100 text-rose-900'
      : 'text-xs font-semibold px-3 py-1.5 rounded bg-emerald-100 text-emerald-900';
    box.classList.remove('hidden');
  }

  function _actualizarContadorDirty() {
    const lbl = document.getElementById('ma-lbl-cambios');
    const badge = document.getElementById('ma-badge-estado');
    const n = _maDirtySet.size;
    if (lbl) {
      lbl.textContent = n > 0 ? `${n} cambios listos para guardar` : 'Sin cambios pendientes';
      lbl.className = n > 0 ? 'text-xs font-bold text-amber-700' : 'text-xs font-semibold text-slate-500';
    }
    if (badge) {
      badge.textContent = n > 0 ? 'Edicion Pendiente' : 'Sincronizado';
      badge.className = n > 0
        ? 'px-2 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-900'
        : 'px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800';
    }
  }

  function _instalarWrapperVista() {
    if (typeof window.cambiarVista !== 'function' || window.cambiarVista.__metasAnualWrapped) return;
    const _orig = window.cambiarVista;
    window.cambiarVista = function (vista) {
      const pane = document.getElementById('vista-admin-metas-anual');
      const btn = document.getElementById('nav-admin-metas-anual');

      if (vista === 'admin_metas_anual') {
        document.querySelectorAll('[id^="vista-"]').forEach(el => {
          if (el.id !== 'vista-admin-metas-anual') el.classList.add('hidden');
        });
        if (pane) pane.classList.remove('hidden');

        document.querySelectorAll('[id^="nav-"]').forEach(b => {
          if (b.id !== 'nav-admin-metas-anual') {
            b.classList.remove('bg-brand-teal', 'bg-sky-700', 'text-white', 'font-bold', 'shadow-sm');
          }
        });
        if (btn) {
          btn.className = (_maNavInactiveCls || 'w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium')
            .replace(/\btext-slate-\d+\b/g, '')
            .replace(/\bhover:bg-slate-\d+\b/g, '') + ' bg-brand-teal text-white font-bold shadow-sm';
        }
        if (typeof window.toggleMobileSidebar === 'function') {
          window.toggleMobileSidebar(false);
        }
        if (!_maData) {
          window.cargarGestorMetasAnual(_maAnio);
        }
        return;
      }

      if (pane) pane.classList.add('hidden');
      if (btn && _maNavInactiveCls) btn.className = _maNavInactiveCls;
      return _orig.apply(this, arguments);
    };
    window.cambiarVista.__metasAnualWrapped = true;
  }

  async function _montarAccesosMenuYAdmin() {
    if (_maMounted) return;
    const navAdmin = document.getElementById('nav-admin');
    if (!navAdmin) return;

    try {
      const res = await fetch('/api/auth/me', { credentials: 'same-origin' });
      if (!res.ok) return;
      const data = await res.json();
      const rol = String(data?.user?.rol || data?.rol || '').toUpperCase();
      const vistasLive = data?.user?.permisos?.vistas;
      const permitidoMa = Array.isArray(vistasLive)
        ? vistasLive.includes('admin_metas_anual')
        : _ROLES_PERMITIDOS.includes(rol);
      if (!permitidoMa) { _maMounted = true; return; }
    } catch (_) {
      return;
    }

    if (!document.getElementById('nav-admin-metas-anual')) {
      const btn = navAdmin.cloneNode(false);
      btn.id = 'nav-admin-metas-anual';
      btn.type = 'button';
      btn.classList.remove('hidden', 'bg-brand-teal', 'bg-sky-700', 'text-white', 'shadow-sm');
      _maNavInactiveCls = btn.className;
      btn.removeAttribute('onclick');
      btn.addEventListener('click', function () {
        _instalarWrapperVista();
        window.cambiarVista('admin_metas_anual');
      });
      btn.innerHTML =
        '<svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" viewBox="0 0 24 24">' +
        '<path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z"/>' +
        '</svg>' +
        '<span class="truncate">Metas Anuales (2026-2027)</span>';

      navAdmin.insertAdjacentElement('afterend', btn);
    }

    // Inyectar boton de acceso directo tambien dentro de la vista Administrador
    const btnClonar = document.getElementById('adm-btn-clonar-metas');
    if (btnClonar && !document.getElementById('adm-btn-abrir-matriz-2027')) {
      const bJump = document.createElement('button');
      bJump.id = 'adm-btn-abrir-matriz-2027';
      bJump.type = 'button';
      bJump.className = 'px-3 py-1.5 rounded-md bg-brand-teal text-white text-xs font-bold hover:opacity-90';
      bJump.textContent = 'Matriz 12M y Generador 2027';
      bJump.onclick = function () {
        _instalarWrapperVista();
        window.cambiarVista('admin_metas_anual');
      };
      btnClonar.insertAdjacentElement('afterend', bJump);
    }

    _maMounted = true;
    _instalarWrapperVista();
  }

  window.cargarGestorMetasAnual = async function (anio) {
    _maAnio = Number(anio || _maAnio || 2026);
    [2025, 2026, 2027, 2028].forEach(a => {
      const b = document.getElementById('ma-btn-a-' + a);
      if (!b) return;
      b.className = (a === _maAnio)
        ? 'px-3 py-1.5 bg-brand-dark text-white' + (a !== 2025 ? ' border-l border-slate-300' : '')
        : 'px-3 py-1.5 bg-white text-slate-700 hover:bg-slate-100' + (a !== 2025 ? ' border-l border-slate-300' : '');
    });

    const lblGen = document.getElementById('ma-gen-anio-lbl');
    if (lblGen) lblGen.textContent = String(_maAnio);

    const tb = document.getElementById('ma-tbody-grilla');
    if (tb) tb.innerHTML = '<tr><td colspan="17" class="p-6 text-center text-slate-500">Cargando matriz anual de metas...</td></tr>';

    try {
      const res = await fetch('/api/admin/metas-anuales/matriz?anio=' + encodeURIComponent(String(_maAnio)), { credentials: 'same-origin' });
      const data = await res.json();
      if (!data || !data.ok) return;
      _maData = data;
      _maFilas = (data.filas || []).map(f => ({
        ...f,
        meses: [...(f.meses || [0,0,0,0,0,0,0,0,0,0,0,0])],
      }));
      _maDirtySet.clear();
      _actualizarContadorDirty();
      const boxMsg = document.getElementById('ma-msg-feedback');
      if (boxMsg) boxMsg.classList.add('hidden');

      _recalcularKPIsEnVivo();
      window.renderGrillaMetasAnual();
    } catch (err) {
      console.error('Error cargando gestor metas anual:', err);
    }
  };

  function _recalcularKPIsEnVivo() {
    const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = v; };
    let totAnual = 0;
    const totMes = [0,0,0,0,0,0,0,0,0,0,0,0];
    let conMeta = 0, activos = 0;

    _maFilas.forEach(f => {
      if (f.estado === 'ACTIVO') activos += 1;
      let sumF = 0;
      (f.meses || []).forEach((v, i) => {
        const val = (f.estado === 'ACTIVO') ? Number(v || 0) : 0;
        sumF += val;
        totMes[i] += val;
      });
      f.total_anual_usd = sumF;
      if (sumF > 0) conMeta += 1;
      totAnual += sumF;
    });

    const refMeta26 = Number(_maData?.kpis?.meta_2026_referencia_usd || 0);
    const refVta26 = Number(_maData?.kpis?.venta_2026_referencia_usd || 0);
    const diffPct = refMeta26 > 0 ? (((totAnual - refMeta26) / refMeta26) * 100).toFixed(1) : null;

    setTxt('ma-lbl-k1', `Presupuesto Anual ${_maAnio}`);
    setTxt('ma-kpi-total', _usd0(totAnual));
    setTxt('ma-kpi-vs26', diffPct !== null ? `vs Meta 2026: ${Number(diffPct) >= 0 ? '+' : ''}${diffPct}%` : `Anio ${_maAnio}`);
    setTxt('ma-kpi-prom', _usd0(totAnual / 12));
    setTxt('ma-kpi-dic', `Ene: ${_usd0(totMes[0])} | Dic: ${_usd0(totMes[11])}`);
    setTxt('ma-kpi-ase', `${conMeta} asesores`);
    setTxt('ma-kpi-act', `${activos} activos de ${_maFilas.length} en padron`);
    setTxt('ma-kpi-vta26', _usd0(refVta26));
    setTxt('ma-kpi-meta26', `Meta 2026: ${_usd0(refMeta26)}`);

    const arch = _maData?.archivos_excel || {};
    setTxt(
      'ma-kpi-archivos',
      `Local: ${arch.local_existe ? 'OK' : 'DB'} | Supabase: ${arch.supabase_existe ? 'OK' : 'No detectado'}`
    );

    // Actualizar pie de totales de la tabla sin destruir el foco del input activo
    const tf = document.getElementById('ma-tfoot-grilla');
    if (tf) {
      tf.innerHTML = `<tr>
        <td class="px-2.5 py-2 sticky left-0 bg-slate-900 z-20">TOTAL EQUIPO (${conMeta} c/cuota)</td>
        <td class="px-2 py-2 text-center">${activos} Act.</td>
        <td class="px-1.5 py-2 text-right">-</td>
        ${totMes.map(v => `<td class="px-1.5 py-2 text-right whitespace-nowrap">${_usd0(v)}</td>`).join('')}
        <td class="px-2.5 py-2 text-right whitespace-nowrap text-emerald-300">${_usd0(totAnual)}</td>
        <td class="px-2 py-2 text-center">-</td>
      </tr>`;
    }
  }

  window.renderGrillaMetasAnual = function () {
    const tb = document.getElementById('ma-tbody-grilla');
    if (!tb) return;

    const ubiF = (document.getElementById('ma-f-ubi')?.value || '').toUpperCase();
    const estF = (document.getElementById('ma-f-estado')?.value || '').toUpperCase();
    const buscF = (document.getElementById('ma-f-buscar')?.value || '').trim().toUpperCase();

    const visibles = [];
    _maFilas.forEach((f, idx) => {
      if (ubiF && f.ubi !== ubiF) return;
      if (estF && f.estado !== estF) return;
      if (buscF && !f.asesor.toUpperCase().includes(buscF) && !f.cod_asesor.toUpperCase().includes(buscF) && !f.zona.toUpperCase().includes(buscF)) return;
      visibles.push({ f, idx });
    });

    if (!visibles.length) {
      tb.innerHTML = '<tr><td colspan="17" class="p-6 text-center text-slate-500">Sin asesores para los filtros seleccionados.</td></tr>';
      return;
    }

    let html = '';
    let ubiAct = null;

    visibles.forEach(({ f, idx }) => {
      if (f.ubi !== ubiAct) {
        ubiAct = f.ubi;
        html += `<tr class="bg-slate-100"><td colspan="17" class="px-2.5 py-1.5 font-bold text-[10px] tracking-wider text-slate-700 uppercase">ZONA ${_esc(ubiAct)}</td></tr>`;
      }

      const inactCls = f.estado !== 'ACTIVO' ? 'opacity-65 bg-slate-50' : '';
      html += `<tr class="hover:bg-slate-50 ${inactCls}">`;
      html += `<td class="px-2.5 py-1.5 sticky left-0 bg-white z-10 border-r border-slate-200 whitespace-nowrap">
        <div class="font-bold text-slate-900">${_esc(f.asesor)}</div>
        <div class="text-[10px] text-slate-500 flex items-center gap-1">
          <span class="font-mono font-bold text-brand-teal">#${_esc(f.cod_asesor)}</span>
          <span>|</span>
          <input type="text" value="${_esc(f.zona)}" onchange="actualizarCampoFilaMeta(${idx}, 'zona', this.value)" class="w-20 border-b border-dashed border-slate-300 text-[10px] text-slate-700 focus:outline-none bg-transparent" title="Editar Sede" />
          <span class="text-slate-400">(Vta26: ${_usd0(f.venta_2026_usd)})</span>
        </div>
      </td>`;

      html += `<td class="px-1.5 py-1.5 text-center">
        <select onchange="actualizarCampoFilaMeta(${idx}, 'estado', this.value)" class="border border-slate-300 rounded px-1.5 py-0.5 text-[10px] font-bold ${f.estado === 'ACTIVO' ? 'bg-emerald-50 text-emerald-800' : 'bg-slate-200 text-slate-700'}">
          <option value="ACTIVO" ${f.estado === 'ACTIVO' ? 'selected' : ''}>ACTIVO</option>
          <option value="INACTIVO" ${f.estado !== 'ACTIVO' ? 'selected' : ''}>INACTIVO</option>
        </select>
      </td>`;

      html += `<td class="px-1 py-1.5 text-right">
        <input type="number" step="0.5" value="${Number(f.meta_mg_pct || 38)}" onchange="actualizarCampoFilaMeta(${idx}, 'meta_mg_pct', this.value)" class="w-12 border border-slate-200 rounded px-1 py-0.5 text-right text-[11px] bg-white" />
      </td>`;

      for (let m = 0; m < 12; m++) {
        const valM = Number(f.meses[m] || 0);
        const keyDirty = `${f.cod_asesor}:${m}`;
        const dirtyCls = _maDirtySet.has(keyDirty)
          ? 'border-amber-500 bg-amber-50 font-bold text-amber-950'
          : (valM > 0 ? 'border-slate-300 bg-white font-semibold text-slate-900' : 'border-slate-200 bg-slate-50 text-slate-400');

        html += `<td class="px-1 py-1 text-right">
          <input type="number" step="100" min="0" value="${Math.round(valM)}"
            oninput="editarCeldaMetaMes(${idx}, ${m}, this)"
            class="w-[68px] border rounded px-1.5 py-1 text-right font-mono text-[11px] focus:outline-none focus:border-brand-teal ${dirtyCls}" />
        </td>`;
      }

      html += `<td id="ma-tot-fila-${idx}" class="px-2.5 py-1.5 text-right font-bold text-slate-900 bg-slate-50 border-l border-slate-200 whitespace-nowrap">${_usd0(f.total_anual_usd)}</td>`;
      html += `<td class="px-2 py-1.5 text-center bg-slate-50 whitespace-nowrap">
        <button type="button" title="Copiar el primer valor >0 (o Dic 2026) a los 12 meses" onclick="uniformizarFila12Meses(${idx})" class="px-2 py-0.5 rounded bg-slate-200 hover:bg-slate-300 text-slate-800 text-[10px] font-bold">12M Igual</button>
      </td>`;
      html += '</tr>';
    });

    tb.innerHTML = html;
    _recalcularKPIsEnVivo();
  };

  window.editarCeldaMetaMes = function (idx, mesIdx, inputEl) {
    const f = _maFilas[idx];
    if (!f) return;
    const val = Math.max(0, Number(inputEl.value || 0));
    f.meses[mesIdx] = val;
    if (val > 0 && f.estado !== 'ACTIVO') {
      f.estado = 'ACTIVO';
    }
    _maDirtySet.add(`${f.cod_asesor}:${mesIdx}`);
    inputEl.className = 'w-[68px] border rounded px-1.5 py-1 text-right font-mono text-[11px] focus:outline-none border-amber-500 bg-amber-50 font-bold text-amber-950';

    _recalcularKPIsEnVivo();
    const tdTot = document.getElementById(`ma-tot-fila-${idx}`);
    if (tdTot) tdTot.textContent = _usd0(f.total_anual_usd);
    _actualizarContadorDirty();
  };

  window.actualizarCampoFilaMeta = function (idx, campo, valor) {
    const f = _maFilas[idx];
    if (!f) return;
    if (campo === 'meta_mg_pct') {
      f.meta_mg_pct = Math.max(0, Number(valor || 38));
    } else {
      f[campo] = String(valor || '').trim();
    }
    _maDirtySet.add(`${f.cod_asesor}:${campo}`);
    _actualizarContadorDirty();
    window.renderGrillaMetasAnual();
  };

  window.uniformizarFila12Meses = function (idx) {
    const f = _maFilas[idx];
    if (!f) return;
    const ultimoPos = [...f.meses].reverse().find(v => Number(v) > 0) || f.ultima_meta_2026_usd || 10000;
    const base = Math.round(Number(ultimoPos));
    for (let m = 0; m < 12; m++) {
      f.meses[m] = base;
      _maDirtySet.add(`${f.cod_asesor}:${m}`);
    }
    f.estado = 'ACTIVO';
    _actualizarContadorDirty();
    window.renderGrillaMetasAnual();
  };

  window.aplicarGeneradorProyeccionMetas = function () {
    const modo = document.getElementById('ma-gen-modo')?.value || 'dic26';
    const pct = Number(document.getElementById('ma-gen-pct')?.value || 0);
    const factor = 1.0 + (pct / 100.0);
    const redondear500 = v => (v <= 0 ? 0 : Math.max(500, Math.round((v * factor) / 100) * 100));

    let modificados = 0;
    _maFilas.forEach(f => {
      if (f.estado !== 'ACTIVO') {
        f.meses = [0,0,0,0,0,0,0,0,0,0,0,0];
        return;
      }
      if (modo === 'dic26') {
        const ref = Number(f.ultima_meta_2026_usd || 0) || ([...(f.metas_2026_ref || [])].reverse().find(x => x > 0) || 0);
        const nuevo = redondear500(ref);
        f.meses = Array(12).fill(nuevo);
      } else if (modo === 'mes26') {
        const arr26 = f.metas_2026_ref || [];
        const fallback = Number(f.ultima_meta_2026_usd || 0);
        f.meses = Array.from({ length: 12 }, (_, i) => redondear500(Number(arr26[i] || 0) || fallback));
      } else {
        const promV = Number(f.prom_venta_2026_usd || 0);
        const nuevo = redondear500(promV);
        f.meses = Array(12).fill(nuevo);
      }
      for (let m = 0; m < 12; m++) _maDirtySet.add(`${f.cod_asesor}:${m}`);
      modificados += 1;
    });

    _actualizarContadorDirty();
    window.renderGrillaMetasAnual();
    _mostrarAviso(`Proyeccion pre-llenada para ${modificados} asesores activos en ${_maAnio} (+${pct}%). Revisa las celdas y pulsa "Guardar Cambios del Anio".`);
  };

  window.guardarMatrizMetasAnual = async function () {
    const btn = document.getElementById('ma-btn-guardar');
    const txtOrig = btn ? btn.textContent : '';
    if (btn) {
      btn.disabled = true;
      btn.textContent = `Guardando Metas ${_maAnio}...`;
    }
    const sabRaw = document.getElementById('ma-sel-sabado')?.value ?? '';
    const reglaSab = sabRaw === '' ? null : Number(sabRaw);

    try {
      const res = await fetch('/api/admin/metas-anuales/guardar-matriz', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          anio: _maAnio,
          filas: _maFilas,
          sync_excels: true,
          regla_sabado: reglaSab,
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        _mostrarAviso(data?.detail || 'Error al guardar las metas.', true);
        return;
      }
      _maDirtySet.clear();
      _actualizarContadorDirty();
      const nXls = (data.excel_sync?.archivos_actualizados || []).length;
      const avisos = (data.excel_sync?.avisos || []).join(' | ');
      _mostrarAviso(
        `Metas ${_maAnio} guardadas con exito (${data.registros_guardados} meses-asesor, ${data.velocimetro_actualizados} velocimetros y ${nXls} archivos Excel actualizados). ${avisos}`
      );
      if (typeof window.cargarMatrizAnual2026 === 'function') {
        try { window.cargarMatrizAnual2026(true); } catch (_) {}
      }
      // Refrescar inmediatamente Tablero General, Velocimetros y Rentabilidad con las nuevas metas
      if (typeof window.cargarDashboard === 'function') {
        try { window.cargarDashboard(true); } catch (_) {}
      }
      if (typeof window.cargarVelocimetros === 'function') {
        try { window.cargarVelocimetros(); } catch (_) {}
      }
    } catch (err) {
      console.error('Error guardando matriz metas:', err);
      _mostrarAviso('Error de red al guardar metas.', true);
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = txtOrig;
      }
    }
  };

  window.sincronizarExcelSupabaseMetas = async function () {
    const sabRaw = document.getElementById('ma-sel-sabado')?.value ?? '';
    const reglaSab = sabRaw === '' ? null : Number(sabRaw);
    _mostrarAviso('Sincronizando archivos Excel locales y Metas.xlsx de Supabase...');
    try {
      const res = await fetch('/api/admin/metas-anuales/sync-excel', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ anios: [2026, 2027], regla_sabado: reglaSab }),
      });
      const data = await res.json();
      if (data && data.ok) {
        const rutas = (data.archivos_actualizados || []).join(', ') || 'Ningun archivo modificado';
        const av = (data.avisos || []).join(' | ');
        _mostrarAviso(`Sincronizacion Excel completada -> ${rutas}. ${av}`, Boolean(av && !data.archivos_actualizados?.length));
      }
    } catch (err) {
      _mostrarAviso('Error sincronizando archivos Excel.', true);
    }
  };

  window.descargarMetasXlsx = function () {
    const aniosExport = (_maAnio === 2027) ? '2026,2027' : String(_maAnio);
    const sabRaw = document.getElementById('ma-sel-sabado')?.value ?? '';
    const qs = new URLSearchParams({ anios: aniosExport });
    if (sabRaw !== '') qs.set('regla_sabado', sabRaw);
    window.location.href = '/api/admin/metas-anuales/export-xlsx?' + qs.toString();
  };

  window.mostrarModalNuevoAsesorMeta = function () {
    document.getElementById('ma-modal-nuevo')?.classList.remove('hidden');
  };

  window.cerrarModalNuevoAsesorMeta = function () {
    document.getElementById('ma-modal-nuevo')?.classList.add('hidden');
  };

  window.confirmarNuevoAsesorMeta = function () {
    let cod = (document.getElementById('ma-new-cod')?.value || '').trim().toUpperCase().replace(/^C_/, '');
    if (cod.match(/^\d+$/)) cod = cod.padStart(3, '0');
    const nom = (document.getElementById('ma-new-nom')?.value || '').trim();
    const zona = (document.getElementById('ma-new-zona')?.value || 'Ate').trim();
    const ubi = (document.getElementById('ma-new-ubi')?.value || 'CENTRO').trim().toUpperCase();
    const cuota = Math.max(0, Number(document.getElementById('ma-new-cuota')?.value || 0));

    if (!cod || !nom) {
      alert('Ingresa codigo y nombre del asesor.');
      return;
    }
    if (_maFilas.some(f => f.cod_asesor === cod)) {
      alert(`El codigo ${cod} ya existe en la grilla.`);
      return;
    }

    _maFilas.unshift({
      cod_asesor: cod,
      asesor: nom,
      zona,
      ubi,
      estado: 'ACTIVO',
      meta_mg_pct: 38.0,
      meses: Array(12).fill(cuota),
      total_anual_usd: cuota * 12,
      ultima_meta_2026_usd: cuota,
      metas_2026_ref: Array(12).fill(cuota),
      total_meta_2026_usd: cuota * 12,
      venta_2026_usd: 0,
      prom_venta_2026_usd: cuota,
    });
    for (let m = 0; m < 12; m++) _maDirtySet.add(`${cod}:${m}`);
    window.cerrarModalNuevoAsesorMeta();
    _actualizarContadorDirty();
    window.renderGrillaMetasAnual();
  };

  function _iniciar() {
    _instalarWrapperVista();
    _montarAccesosMenuYAdmin();
    let tries = 0;
    const iv = setInterval(() => {
      tries += 1;
      _instalarWrapperVista();
      _montarAccesosMenuYAdmin();
      if (_maMounted || tries >= 5) {
        clearInterval(iv);
      }
    }, 700);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _iniciar);
  } else {
    _iniciar();
  }
})();
