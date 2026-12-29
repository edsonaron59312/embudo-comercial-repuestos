(function () {
  const _state = {
    modulos: [],
    roles: [],
    usuarios: [],
    rolSeleccionado: null,
    rolModulosDraft: new Set(),
    usuarioPermisosId: null,
    usuarioOverridesDraft: {},
    tab: 'cuentas',
  };

  function _esc(s) {
    return String(s ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function _toast(msg, tipo = 'ok') {
    if (typeof window.mostrarToast === 'function') {
      window.mostrarToast(msg, tipo === 'err' ? 'err' : 'ok');
    } else if (typeof window.mostrarAlerta === 'function') {
      window.mostrarAlerta(msg, tipo === 'err');
    } else {
      console.log('[RolesCuentas]', tipo, msg);
    }
  }

  function _agruparModulos(lista) {
    const grupos = {};
    (lista || []).forEach(m => {
      const g = m.grupo || 'Otros';
      if (!grupos[g]) grupos[g] = [];
      grupos[g].push(m);
    });
    return grupos;
  }

  function _cerrarModal(id) {
    const el = document.getElementById(id);
    if (el) el.classList.add('hidden');
  }
  window.rcCerrarModal = _cerrarModal;

  function _actualizarKPIs() {
    const uAct = _state.usuarios.filter(u => u.activo).length;
    const rAct = _state.roles.filter(r => r.activo).length;
    const mAct = _state.modulos.filter(m => m.activo).length;
    const ovCnt = _state.usuarios.reduce((acc, u) => acc + Object.keys(u.overrides || {}).length, 0);

    const elU = document.getElementById('rc-kpi-usuarios');
    const elR = document.getElementById('rc-kpi-roles');
    const elM = document.getElementById('rc-kpi-modulos');
    const elO = document.getElementById('rc-kpi-overrides');
    if (elU) elU.innerHTML = `${uAct} <span class="text-xs font-medium text-slate-400">/ ${_state.usuarios.length}</span>`;
    if (elR) elR.innerHTML = `${rAct} <span class="text-xs font-medium text-slate-400">/ ${_state.roles.length}</span>`;
    if (elM) elM.innerHTML = `${mAct} <span class="text-xs font-medium text-slate-400">/ ${_state.modulos.length}</span>`;
    if (elO) elO.textContent = String(ovCnt);
  }

  function _llenarSelectRoles() {
    const selFiltro = document.getElementById('rc-filtro-rol');
    if (selFiltro) {
      const prev = selFiltro.value;
      selFiltro.innerHTML = '<option value="">Todos los roles</option>' +
        _state.roles.map(r => `<option value="${_esc(r.codigo)}">${_esc(r.nombre || r.codigo)}</option>`).join('');
      selFiltro.value = prev;
    }
    const selModal = document.getElementById('rc-mu-rol');
    if (selModal) {
      const prev = selModal.value;
      selModal.innerHTML = _state.roles
        .map(r => `<option value="${_esc(r.codigo)}">${_esc(r.codigo)} — ${_esc(r.nombre)}</option>`)
        .join('');
      if (prev) selModal.value = prev;
    }
  }

  async function cargarRolesCuentas() {
    try {
      const res = await fetch('/api/auth/rbac/resumen');
      if (!res.ok) {
        const d = await res.json().catch(() => ({}));
        _toast(d.detail || 'No se pudo cargar Roles y Cuentas', 'err');
        return;
      }
      const data = await res.json();
      _state.modulos = data.modulos || [];
      _state.roles = data.roles || [];
      _state.usuarios = data.usuarios || [];

      if (!_state.rolSeleccionado || !_state.roles.some(r => r.codigo === _state.rolSeleccionado)) {
        _state.rolSeleccionado = _state.roles[0] ? _state.roles[0].codigo : null;
      }
      const rolObj = _state.roles.find(r => r.codigo === _state.rolSeleccionado);
      _state.rolModulosDraft = new Set(rolObj ? (rolObj.modulos || []) : []);

      _actualizarKPIs();
      _llenarSelectRoles();
      rcRenderCuentas();
      rcRenderRoles();
      rcRenderModulosGlobales();
    } catch (e) {
      _toast('Error de conexión al cargar Roles y Cuentas', 'err');
    }
  }
  window.cargarRolesCuentas = cargarRolesCuentas;

  function rcCambiarTab(tab) {
    _state.tab = tab;
    const tabs = ['cuentas', 'roles', 'modulos'];
    const clsOn = 'px-3.5 py-1.5 rounded-md text-xs font-bold transition bg-brand-dark text-white shadow-sm';
    const clsOff = 'px-3.5 py-1.5 rounded-md text-xs font-bold transition text-slate-600 hover:text-slate-900';
    tabs.forEach(t => {
      const btn = document.getElementById('rc-tab-' + t);
      const pan = document.getElementById('rc-panel-' + t);
      if (btn) btn.className = (t === tab) ? clsOn : clsOff;
      if (pan) pan.classList.toggle('hidden', t !== tab);
    });
  }
  window.rcCambiarTab = rcCambiarTab;

  // ============================================================================
  // TAB 1: CUENTAS DE USUARIO
  // ============================================================================
  function rcRenderCuentas() {
    const tbody = document.getElementById('rc-tbody-cuentas');
    if (!tbody) return;

    const rolF = (document.getElementById('rc-filtro-rol')?.value || '').toUpperCase();
    const q = (document.getElementById('rc-buscar-cuenta')?.value || '').trim().toLowerCase();

    const lista = _state.usuarios.filter(u => {
      if (rolF && String(u.rol || '').toUpperCase() !== rolF) return false;
      if (q) {
        const hay = `${u.username} ${u.nombre_completo} ${u.rol} ${u.ubi_scope} ${u.cod_asesor}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    if (!lista.length) {
      tbody.innerHTML = '<tr><td colspan="8" class="p-6 text-center text-slate-400">No se encontraron cuentas con ese filtro.</td></tr>';
      return;
    }

    tbody.innerHTML = lista.map(u => {
      const ovKeys = Object.keys(u.overrides || {});
      const allowCnt = ovKeys.filter(k => u.overrides[k] === 'ALLOW').length;
      const denyCnt = ovKeys.filter(k => u.overrides[k] === 'DENY').length;
      const modCount = (u.modulos_efectivos || []).length;
      let ovBadge = '';
      if (allowCnt > 0 || denyCnt > 0) {
        const parts = [];
        if (allowCnt) parts.push(`<span class="text-emerald-700 font-bold">+${allowCnt}</span>`);
        if (denyCnt) parts.push(`<span class="text-rose-700 font-bold">-${denyCnt}</span>`);
        ovBadge = ` <span class="ml-1 px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 text-[10px]">${parts.join(' ')}</span>`;
      }

      return `
        <tr class="hover:bg-slate-50 transition">
          <td class="px-3 py-2.5 font-mono font-bold text-slate-900">${_esc(u.username)}</td>
          <td class="px-3 py-2.5 text-slate-700">${_esc(u.nombre_completo)}</td>
          <td class="px-3 py-2.5">
            <span class="px-2 py-0.5 rounded-full bg-sky-50 text-sky-900 border border-sky-200 font-semibold text-[10px]">${_esc(u.rol)}</span>
          </td>
          <td class="px-3 py-2.5 text-center font-medium text-slate-600">${_esc(u.ubi_scope || 'TODAS')}</td>
          <td class="px-3 py-2.5 text-center font-mono text-slate-600">${_esc(u.cod_asesor || '-')}</td>
          <td class="px-3 py-2.5 text-center">
            <button type="button" onclick="window.rcAbrirPermisosUsuario(${u.id})" class="px-2 py-0.5 rounded-md bg-slate-100 hover:bg-sky-50 text-slate-800 hover:text-sky-800 border border-slate-200 text-[11px] font-semibold transition" title="Personalizar módulos de esta cuenta">
              ${modCount} mód.${ovBadge}
            </button>
          </td>
          <td class="px-3 py-2.5 text-center">
            <button type="button" onclick="window.rcToggleUsuario(${u.id})" class="px-2 py-0.5 rounded-full text-[10px] font-bold transition ${u.activo ? 'bg-emerald-100 text-emerald-800 hover:bg-emerald-200' : 'bg-slate-200 text-slate-600 hover:bg-slate-300'}">
              ${u.activo ? 'ACTIVO' : 'INACTIVO'}
            </button>
          </td>
          <td class="px-3 py-2.5 text-right whitespace-nowrap space-x-1">
            <button type="button" onclick="window.rcAbrirPermisosUsuario(${u.id})" class="px-2 py-1 rounded bg-sky-50 hover:bg-sky-100 text-sky-800 text-[11px] font-semibold border border-sky-200">Módulos</button>
            <button type="button" onclick="window.rcAbrirModalUsuario(${u.id})" class="px-2 py-1 rounded bg-slate-100 hover:bg-slate-200 text-slate-700 text-[11px] font-semibold border border-slate-200">Editar</button>
            <button type="button" onclick="window.rcEliminarUsuario(${u.id}, '${_esc(u.username)}')" class="px-2 py-1 rounded bg-rose-50 hover:bg-rose-100 text-rose-700 text-[11px] font-semibold border border-rose-200">Eliminar</button>
          </td>
        </tr>
      `;
    }).join('');
  }
  window.rcRenderCuentas = rcRenderCuentas;

  function rcAbrirModalUsuario(userId) {
    _llenarSelectRoles();
    const form = document.getElementById('rc-form-usuario');
    if (form) form.reset();

    const inpId = document.getElementById('rc-mu-id');
    const inpUser = document.getElementById('rc-mu-username');
    const inpNom = document.getElementById('rc-mu-nombre');
    const selRol = document.getElementById('rc-mu-rol');
    const selUbi = document.getElementById('rc-mu-ubi');
    const inpCod = document.getElementById('rc-mu-cod');
    const inpPass = document.getElementById('rc-mu-pass');
    const hint = document.getElementById('rc-mu-pass-hint');
    const tit = document.getElementById('rc-mu-titulo');

    if (userId) {
      const u = _state.usuarios.find(x => x.id === userId);
      if (!u) return;
      tit.textContent = `Editar Cuenta: ${u.username}`;
      inpId.value = String(u.id);
      inpUser.value = u.username;
      inpUser.disabled = true;
      inpNom.value = u.nombre_completo;
      selRol.value = u.rol;
      selUbi.value = (u.ubi_scope || 'TODAS').toUpperCase();
      inpCod.value = u.cod_asesor || '';
      inpPass.required = false;
      hint.textContent = '(dejar vacío para mantener)';
    } else {
      tit.textContent = 'Nueva Cuenta de Usuario';
      inpId.value = '';
      inpUser.disabled = false;
      inpPass.required = true;
      hint.textContent = '(obligatorio, mín. 8 car.)';
      selUbi.value = 'TODAS';
    }
    document.getElementById('rc-modal-usuario').classList.remove('hidden');
  }
  window.rcAbrirModalUsuario = rcAbrirModalUsuario;

  async function rcGuardarUsuario(e) {
    e.preventDefault();
    const id = document.getElementById('rc-mu-id').value.trim();
    const payload = {
      username: document.getElementById('rc-mu-username').value.trim(),
      nombre_completo: document.getElementById('rc-mu-nombre').value.trim(),
      rol: document.getElementById('rc-mu-rol').value,
      ubi_scope: document.getElementById('rc-mu-ubi').value,
      cod_asesor: document.getElementById('rc-mu-cod').value.trim(),
    };
    const pwd = document.getElementById('rc-mu-pass').value;
    if (pwd) payload.password = pwd;

    const url = id ? `/api/auth/usuarios/${id}` : '/api/auth/usuarios';
    const method = id ? 'PUT' : 'POST';
    const res = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const d = await res.json().catch(() => ({}));
    if (res.ok && d.ok) {
      _toast(d.mensaje || 'Cuenta guardada.', 'ok');
      _cerrarModal('rc-modal-usuario');
      cargarRolesCuentas();
    } else {
      _toast(d.detail || 'Error al guardar cuenta', 'err');
    }
  }
  window.rcGuardarUsuario = rcGuardarUsuario;

  async function rcToggleUsuario(userId) {
    const res = await fetch(`/api/auth/usuarios/${userId}/toggle`, { method: 'POST' });
    const d = await res.json().catch(() => ({}));
    if (res.ok && d.ok) {
      _toast(d.mensaje || 'Estado actualizado.', 'ok');
      cargarRolesCuentas();
    } else {
      _toast(d.detail || 'No se pudo cambiar el estado', 'err');
    }
  }
  window.rcToggleUsuario = rcToggleUsuario;

  async function rcEliminarUsuario(userId, username) {
    if (!confirm(`¿Seguro que deseas eliminar la cuenta "${username}"? Esta acción no se puede deshacer.`)) return;
    const res = await fetch(`/api/auth/usuarios/${userId}`, { method: 'DELETE' });
    const d = await res.json().catch(() => ({}));
    if (res.ok && d.ok) {
      _toast(d.mensaje || 'Cuenta eliminada.', 'ok');
      cargarRolesCuentas();
    } else {
      _toast(d.detail || 'No se pudo eliminar la cuenta', 'err');
    }
  }
  window.rcEliminarUsuario = rcEliminarUsuario;

  // Modal: overrides por usuario
  function rcAbrirPermisosUsuario(userId) {
    const u = _state.usuarios.find(x => x.id === userId);
    if (!u) return;
    _state.usuarioPermisosId = userId;
    _state.usuarioOverridesDraft = Object.assign({}, u.overrides || {});

    document.getElementById('rc-mpu-titulo').textContent = `Módulos de ${u.nombre_completo} (${u.username})`;
    document.getElementById('rc-mpu-sub').textContent = `Rol base: ${u.rol} — Agrega módulos extra (+) o quita módulos (-) solo para esta cuenta.`;
    rcRenderPermisosUsuarioBody();
    document.getElementById('rc-modal-permisos-usuario').classList.remove('hidden');
  }
  window.rcAbrirPermisosUsuario = rcAbrirPermisosUsuario;

  function rcRenderPermisosUsuarioBody() {
    const body = document.getElementById('rc-mpu-body');
    const u = _state.usuarios.find(x => x.id === _state.usuarioPermisosId);
    if (!body || !u) return;
    const rolObj = _state.roles.find(r => r.codigo === u.rol);
    const rolMods = new Set(rolObj ? (rolObj.modulos || []) : []);
    const grupos = _agruparModulos(_state.modulos);

    body.innerHTML = Object.entries(grupos).map(([grupo, mods]) => `
      <div>
        <p class="text-[10px] font-bold uppercase tracking-wider text-slate-500 mb-2">${_esc(grupo)}</p>
        <div class="grid grid-cols-1 sm:grid-cols-2 gap-2">
          ${mods.map(m => {
            const enRol = rolMods.has(m.key);
            const ov = _state.usuarioOverridesDraft[m.key] || '';
            const efectivo = m.activo && (ov === 'ALLOW' || (ov !== 'DENY' && enRol));
            const borderCls = ov === 'ALLOW'
              ? 'border-emerald-300 bg-emerald-50/60'
              : ov === 'DENY'
                ? 'border-rose-300 bg-rose-50/60'
                : 'border-slate-200 bg-white';
            return `
              <div class="p-2.5 rounded-lg border ${borderCls} flex flex-col gap-2">
                <div class="flex items-start justify-between gap-2">
                  <div class="min-w-0">
                    <p class="font-bold text-slate-800 truncate">${_esc(m.nombre)} ${!m.activo ? '<span class="text-[9px] px-1 rounded bg-slate-200 text-slate-600">OFF global</span>' : ''}</p>
                    <p class="text-[10px] text-slate-500">${enRol ? 'Incluido en rol' : 'No incluido en rol'} · Estado final: <strong class="${efectivo ? 'text-emerald-700' : 'text-slate-500'}">${efectivo ? 'VISIBLE' : 'OCULTO'}</strong></p>
                  </div>
                </div>
                <div class="inline-flex rounded-md border border-slate-200 overflow-hidden text-[10px] font-bold w-fit">
                  <button type="button" onclick="window.rcSetOverride('${_esc(m.key)}', '')" class="px-2 py-1 ${ov === '' ? 'bg-slate-800 text-white' : 'bg-white text-slate-600 hover:bg-slate-50'}">Rol</button>
                  <button type="button" onclick="window.rcSetOverride('${_esc(m.key)}', 'ALLOW')" class="px-2 py-1 border-l border-slate-200 ${ov === 'ALLOW' ? 'bg-emerald-600 text-white' : 'bg-white text-emerald-700 hover:bg-emerald-50'}">+ Permitir</button>
                  <button type="button" onclick="window.rcSetOverride('${_esc(m.key)}', 'DENY')" class="px-2 py-1 border-l border-slate-200 ${ov === 'DENY' ? 'bg-rose-600 text-white' : 'bg-white text-rose-700 hover:bg-rose-50'}">- Quitar</button>
                </div>
              </div>
            `;
          }).join('')}
        </div>
      </div>
    `).join('');
  }

  function rcSetOverride(moduloKey, modo) {
    if (!modo) delete _state.usuarioOverridesDraft[moduloKey];
    else _state.usuarioOverridesDraft[moduloKey] = modo;
    rcRenderPermisosUsuarioBody();
  }
  window.rcSetOverride = rcSetOverride;

  function rcLimpiarOverridesUsuario() {
    _state.usuarioOverridesDraft = {};
    rcRenderPermisosUsuarioBody();
  }
  window.rcLimpiarOverridesUsuario = rcLimpiarOverridesUsuario;

  async function rcGuardarPermisosUsuario() {
    const uid = _state.usuarioPermisosId;
    if (!uid) return;
    const res = await fetch(`/api/auth/usuarios/${uid}/modulos`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ overrides: _state.usuarioOverridesDraft }),
    });
    const d = await res.json().catch(() => ({}));
    if (res.ok && d.ok) {
      _toast(d.mensaje || 'Permisos guardados.', 'ok');
      _cerrarModal('rc-modal-permisos-usuario');
      await cargarRolesCuentas();
      if (typeof window.__refrescarPermisosSesion === 'function') await window.__refrescarPermisosSesion();
    } else {
      _toast(d.detail || 'Error al guardar permisos', 'err');
    }
  }
  window.rcGuardarPermisosUsuario = rcGuardarPermisosUsuario;

  // ============================================================================
  // TAB 2: ROLES Y PERMISOS
  // ============================================================================
  function rcRenderRoles() {
    const listaEl = document.getElementById('rc-lista-roles');
    if (!listaEl) return;

    listaEl.innerHTML = _state.roles.map(r => {
      const activoSel = r.codigo === _state.rolSeleccionado;
      return `
        <button type="button" onclick="window.rcSeleccionarRol('${_esc(r.codigo)}')" class="w-full text-left p-3 rounded-lg border transition ${activoSel ? 'border-brand-teal bg-sky-50/70 shadow-sm' : 'border-slate-200 bg-white hover:bg-slate-50'}">
          <div class="flex items-center justify-between gap-2">
            <span class="font-bold text-xs text-slate-900 truncate">${_esc(r.nombre)}</span>
            <span class="px-1.5 py-0.5 rounded-full text-[9px] font-bold ${r.activo ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-200 text-slate-600'}">${r.activo ? 'ACTIVO' : 'INACTIVO'}</span>
          </div>
          <p class="font-mono text-[10px] text-slate-500 mt-0.5">${_esc(r.codigo)}</p>
          <div class="flex items-center justify-between mt-2 text-[10px] text-slate-600">
            <span><strong>${(r.modulos || []).length}</strong> módulos</span>
            <span><strong>${r.usuarios_count || 0}</strong> cuenta(s)</span>
          </div>
        </button>
      `;
    }).join('');

    rcRenderRolDetalle();
  }

  function rcSeleccionarRol(codigo) {
    _state.rolSeleccionado = codigo;
    const r = _state.roles.find(x => x.codigo === codigo);
    _state.rolModulosDraft = new Set(r ? (r.modulos || []) : []);
    rcRenderRoles();
  }
  window.rcSeleccionarRol = rcSeleccionarRol;

  function rcRenderRolDetalle() {
    const r = _state.roles.find(x => x.codigo === _state.rolSeleccionado);
    const hdr = document.getElementById('rc-rol-detalle-header');
    const caps = document.getElementById('rc-rol-capacidades');
    const tbar = document.getElementById('rc-rol-modulos-toolbar');
    const grid = document.getElementById('rc-rol-modulos-grid');
    if (!hdr || !caps || !tbar || !grid) return;

    if (!r) {
      tbar.classList.add('hidden');
      caps.innerHTML = '';
      grid.innerHTML = '';
      return;
    }

    tbar.classList.remove('hidden');
    const esAdminMaestro = r.codigo === 'ADMIN_MAESTRO';
    hdr.innerHTML = `
      <div>
        <div class="flex items-center gap-2">
          <h3 class="text-sm font-extrabold text-slate-900">${_esc(r.nombre)}</h3>
          <span class="font-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 border border-slate-200">${_esc(r.codigo)}</span>
          ${r.es_sistema ? '<span class="text-[9px] px-1.5 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 font-bold">BASE</span>' : ''}
        </div>
        <p class="text-xs text-slate-500 mt-0.5">${_esc(r.descripcion || 'Sin descripción')}</p>
      </div>
      <div class="flex flex-wrap items-center gap-1.5">
        <button type="button" onclick="window.rcAbrirModalRol('${_esc(r.codigo)}')" class="px-2.5 py-1 rounded-md text-[11px] font-semibold bg-slate-100 hover:bg-slate-200 text-slate-700 border border-slate-200">Editar rol</button>
        ${!esAdminMaestro ? `<button type="button" onclick="window.rcToggleRol('${_esc(r.codigo)}')" class="px-2.5 py-1 rounded-md text-[11px] font-semibold ${r.activo ? 'bg-amber-50 text-amber-800 border border-amber-200 hover:bg-amber-100' : 'bg-emerald-50 text-emerald-800 border border-emerald-200 hover:bg-emerald-100'}">${r.activo ? 'Desactivar' : 'Activar'}</button>` : ''}
        ${!r.es_sistema ? `<button type="button" onclick="window.rcEliminarRol('${_esc(r.codigo)}')" class="px-2.5 py-1 rounded-md text-[11px] font-semibold bg-rose-50 text-rose-700 border border-rose-200 hover:bg-rose-100">Eliminar</button>` : ''}
      </div>
    `;

    const capItems = [
      { k: 'ver_margen', label: 'Ver Márgenes', val: r.ver_margen },
      { k: 'ver_costos', label: 'Ver Costos', val: r.ver_costos },
      { k: 'exportar', label: 'Exportar', val: r.exportar },
      { k: 'editar_admin', label: 'Admin / RBAC', val: r.editar_admin },
    ];
    caps.innerHTML = capItems.map(c => `
      <label class="flex items-center justify-between gap-2 px-3 py-2.5 rounded-lg border ${c.val ? 'border-emerald-200 bg-emerald-50/50' : 'border-slate-200 bg-slate-50/60'} cursor-pointer min-w-0">
        <span class="text-[11.5px] font-semibold text-slate-700 whitespace-nowrap">${c.label}</span>
        <input type="checkbox" ${c.val ? 'checked' : ''} ${esAdminMaestro && c.k === 'editar_admin' ? 'disabled' : ''} onchange="window.rcToggleCapacidadRol('${_esc(r.codigo)}', '${c.k}', this.checked)" class="rounded accent-teal-700 shrink-0" />
      </label>
    `).join('');

    const grupos = _agruparModulos(_state.modulos);
    grid.innerHTML = Object.entries(grupos).map(([grupo, mods]) => `
      <div>
        <p class="text-[10px] font-bold uppercase tracking-wider text-slate-500 mb-2">${_esc(grupo)}</p>
        <div class="rc-mods-grid">
          ${mods.map(m => {
            const checked = _state.rolModulosDraft.has(m.key);
            const lock = esAdminMaestro && m.key === 'roles_cuentas';
            return `
              <label class="flex items-start gap-2.5 p-2.5 rounded-lg border transition cursor-pointer ${checked ? 'border-brand-teal/50 bg-sky-50/40' : 'border-slate-200 bg-white hover:bg-slate-50'}">
                <input type="checkbox" ${checked ? 'checked' : ''} ${lock ? 'disabled' : ''} onchange="window.rcToggleDraftModulo('${_esc(m.key)}', this.checked)" class="mt-0.5 rounded accent-teal-700" />
                <div class="min-w-0 flex-1">
                  <div class="flex items-center gap-1.5">
                    <span class="text-xs font-bold text-slate-800 truncate">${_esc(m.nombre)}</span>
                    ${!m.activo ? '<span class="text-[9px] px-1 rounded bg-rose-100 text-rose-700 font-bold">Desactivado global</span>' : ''}
                  </div>
                  <p class="text-[10px] text-slate-500 leading-snug mt-0.5">${_esc(m.descripcion)}</p>
                </div>
              </label>
            `;
          }).join('')}
        </div>
      </div>
    `).join('');
  }

  function rcToggleDraftModulo(moduloKey, checked) {
    if (checked) _state.rolModulosDraft.add(moduloKey);
    else _state.rolModulosDraft.delete(moduloKey);
    rcRenderRolDetalle();
  }
  window.rcToggleDraftModulo = rcToggleDraftModulo;

  function rcRolMarcarTodos(activar) {
    if (activar) {
      _state.modulos.forEach(m => _state.rolModulosDraft.add(m.key));
    } else {
      _state.rolModulosDraft.clear();
      if (_state.rolSeleccionado === 'ADMIN_MAESTRO') {
        _state.rolModulosDraft.add('roles_cuentas');
      }
    }
    rcRenderRolDetalle();
  }
  window.rcRolMarcarTodos = rcRolMarcarTodos;

  async function rcGuardarModulosRol() {
    if (!_state.rolSeleccionado) return;
    const modulos = Array.from(_state.rolModulosDraft);
    const res = await fetch(`/api/auth/roles/${encodeURIComponent(_state.rolSeleccionado)}/modulos`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ modulos }),
    });
    const d = await res.json().catch(() => ({}));
    if (res.ok && d.ok) {
      _toast(d.mensaje || 'Módulos del rol guardados.', 'ok');
      await cargarRolesCuentas();
      if (typeof window.__refrescarPermisosSesion === 'function') await window.__refrescarPermisosSesion();
    } else {
      _toast(d.detail || 'Error al guardar módulos del rol', 'err');
    }
  }
  window.rcGuardarModulosRol = rcGuardarModulosRol;

  async function rcToggleCapacidadRol(codigo, campo, valor) {
    const payload = {};
    payload[campo] = valor;
    const res = await fetch(`/api/auth/roles/${encodeURIComponent(codigo)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const d = await res.json().catch(() => ({}));
    if (res.ok && d.ok) {
      _toast('Permiso actualizado.', 'ok');
      cargarRolesCuentas();
    } else {
      _toast(d.detail || 'Error al actualizar permiso', 'err');
    }
  }
  window.rcToggleCapacidadRol = rcToggleCapacidadRol;

  function rcAbrirModalRol(codigo) {
    document.getElementById('rc-form-rol').reset();
    const editCod = document.getElementById('rc-mr-edit-cod');
    const inpCod = document.getElementById('rc-mr-codigo');
    const inpNom = document.getElementById('rc-mr-nombre');
    const inpDesc = document.getElementById('rc-mr-desc');
    const cM = document.getElementById('rc-mr-margen');
    const cC = document.getElementById('rc-mr-costos');
    const cE = document.getElementById('rc-mr-exportar');
    const cA = document.getElementById('rc-mr-admin');
    const tit = document.getElementById('rc-mr-titulo');

    if (codigo) {
      const r = _state.roles.find(x => x.codigo === codigo);
      if (!r) return;
      tit.textContent = `Editar Rol: ${r.codigo}`;
      editCod.value = r.codigo;
      inpCod.value = r.codigo;
      inpCod.disabled = true;
      inpNom.value = r.nombre;
      inpDesc.value = r.descripcion || '';
      cM.checked = Boolean(r.ver_margen);
      cC.checked = Boolean(r.ver_costos);
      cE.checked = Boolean(r.exportar);
      cA.checked = Boolean(r.editar_admin);
      cA.disabled = r.codigo === 'ADMIN_MAESTRO';
    } else {
      tit.textContent = 'Nuevo Rol';
      editCod.value = '';
      inpCod.disabled = false;
      cA.disabled = false;
    }
    document.getElementById('rc-modal-rol').classList.remove('hidden');
  }
  window.rcAbrirModalRol = rcAbrirModalRol;

  async function rcGuardarRol(e) {
    e.preventDefault();
    const editCod = document.getElementById('rc-mr-edit-cod').value.trim();
    const payload = {
      codigo: document.getElementById('rc-mr-codigo').value.trim().toUpperCase(),
      nombre: document.getElementById('rc-mr-nombre').value.trim(),
      descripcion: document.getElementById('rc-mr-desc').value.trim(),
      ver_margen: document.getElementById('rc-mr-margen').checked,
      ver_costos: document.getElementById('rc-mr-costos').checked,
      exportar: document.getElementById('rc-mr-exportar').checked,
      editar_admin: document.getElementById('rc-mr-admin').checked,
    };
    const url = editCod ? `/api/auth/roles/${encodeURIComponent(editCod)}` : '/api/auth/roles';
    const method = editCod ? 'PUT' : 'POST';
    const res = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const d = await res.json().catch(() => ({}));
    if (res.ok && d.ok) {
      _toast(d.mensaje || 'Rol guardado.', 'ok');
      _state.rolSeleccionado = d.codigo || editCod || payload.codigo;
      _cerrarModal('rc-modal-rol');
      cargarRolesCuentas();
    } else {
      _toast(d.detail || 'Error al guardar rol', 'err');
    }
  }
  window.rcGuardarRol = rcGuardarRol;

  async function rcToggleRol(codigo) {
    const res = await fetch(`/api/auth/roles/${encodeURIComponent(codigo)}/toggle`, { method: 'POST' });
    const d = await res.json().catch(() => ({}));
    if (res.ok && d.ok) {
      _toast(d.mensaje || 'Rol actualizado.', 'ok');
      cargarRolesCuentas();
    } else {
      _toast(d.detail || 'No se pudo cambiar el estado del rol', 'err');
    }
  }
  window.rcToggleRol = rcToggleRol;

  async function rcEliminarRol(codigo) {
    if (!confirm(`¿Eliminar el rol "${codigo}"?`)) return;
    const res = await fetch(`/api/auth/roles/${encodeURIComponent(codigo)}`, { method: 'DELETE' });
    const d = await res.json().catch(() => ({}));
    if (res.ok && d.ok) {
      _toast(d.mensaje || 'Rol eliminado.', 'ok');
      if (_state.rolSeleccionado === codigo) _state.rolSeleccionado = null;
      cargarRolesCuentas();
    } else {
      _toast(d.detail || 'No se pudo eliminar el rol', 'err');
    }
  }
  window.rcEliminarRol = rcEliminarRol;

  // ============================================================================
  // TAB 3: TODOS LOS MODULOS (CONTROL GLOBAL)
  // ============================================================================
  function rcRenderModulosGlobales() {
    const grid = document.getElementById('rc-modulos-globales-grid');
    if (!grid) return;

    const q = (document.getElementById('rc-buscar-modulo')?.value || '').trim().toLowerCase();
    const filtrados = _state.modulos.filter(m => {
      if (!q) return true;
      return `${m.nombre} ${m.key} ${m.grupo} ${m.descripcion}`.toLowerCase().includes(q);
    });

    if (!filtrados.length) {
      grid.innerHTML = '<p class="text-xs text-slate-400 text-center py-6">No hay módulos que coincidan con la búsqueda.</p>';
      return;
    }

    const grupos = _agruparModulos(filtrados);
    grid.innerHTML = Object.entries(grupos).map(([grupo, mods]) => `
      <div>
        <p class="text-[10px] font-bold uppercase tracking-wider text-slate-500 mb-2">${_esc(grupo)}</p>
        <div class="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          ${mods.map(m => {
            const protegido = m.key === 'roles_cuentas';
            return `
              <div class="p-3 rounded-xl border transition ${m.activo ? 'border-slate-200 bg-white' : 'border-rose-200 bg-rose-50/40'} flex flex-col justify-between gap-3">
                <div>
                  <div class="flex items-start justify-between gap-2">
                    <div class="min-w-0">
                      <p class="text-xs font-extrabold text-slate-900 truncate">${_esc(m.nombre)}</p>
                      <p class="font-mono text-[10px] text-slate-400">${_esc(m.key)}</p>
                    </div>
                    <span class="px-2 py-0.5 rounded-full text-[9px] font-bold shrink-0 ${m.activo ? 'bg-emerald-100 text-emerald-800' : 'bg-rose-100 text-rose-800'}">${m.activo ? 'ACTIVO' : 'INACTIVO'}</span>
                  </div>
                  <p class="text-[11px] text-slate-600 mt-1.5 leading-snug">${_esc(m.descripcion)}</p>
                </div>
                <div class="flex items-center justify-between pt-2 border-t border-slate-100">
                  <span class="text-[10px] text-slate-500">Habilitado en <strong>${m.roles_con_acceso || 0}</strong> rol(es)</span>
                  <button type="button" ${protegido ? 'disabled' : ''} onclick="window.rcToggleModuloGlobal('${_esc(m.key)}')" class="px-2.5 py-1 rounded-md text-[10px] font-bold transition ${protegido ? 'bg-slate-100 text-slate-400 cursor-not-allowed' : m.activo ? 'bg-rose-50 text-rose-700 border border-rose-200 hover:bg-rose-100' : 'bg-emerald-600 text-white hover:bg-emerald-700'}">
                    ${protegido ? 'Protegido' : (m.activo ? 'Desactivar' : 'Activar')}
                  </button>
                </div>
              </div>
            `;
          }).join('')}
        </div>
      </div>
    `).join('');
  }
  window.rcRenderModulosGlobales = rcRenderModulosGlobales;

  async function rcToggleModuloGlobal(moduloKey) {
    const res = await fetch(`/api/auth/modulos/${encodeURIComponent(moduloKey)}/toggle`, { method: 'POST' });
    const d = await res.json().catch(() => ({}));
    if (res.ok && d.ok) {
      _toast(d.mensaje || 'Estado del módulo actualizado.', 'ok');
      await cargarRolesCuentas();
      if (typeof window.__refrescarPermisosSesion === 'function') await window.__refrescarPermisosSesion();
    } else {
      _toast(d.detail || 'No se pudo cambiar el estado del módulo', 'err');
    }
  }
  window.rcToggleModuloGlobal = rcToggleModuloGlobal;
})();
