(function () {
  const TOKEN_KEY = 'tc_auth_token';
  const USER_KEY = 'tc_auth_user';
  const LAST_USER_KEY = 'tc_last_username';

  function getToken() { return localStorage.getItem(TOKEN_KEY) || ''; }
  function getUser() {
    try { return JSON.parse(localStorage.getItem(USER_KEY) || 'null'); }
    catch { return null; }
  }

  // Adjuntar Bearer token y cookies HttpOnly automaticamente a las llamadas /api/
  const _origFetch = window.fetch;
  window.fetch = function (input, init) {
    const url = typeof input === 'string' ? input : (input && input.url ? input.url : '');
    const tok = getToken();
    if (url.includes('/api/')) {
      init = init ? Object.assign({}, init) : {};
      if (!init.credentials) {
        init.credentials = 'same-origin';
      }
      if (tok) {
        const hdrs = new Headers(init.headers || {});
        if (!hdrs.has('Authorization')) {
          hdrs.set('Authorization', 'Bearer ' + tok);
        }
        init.headers = hdrs;
      }
    }
    return _origFetch.call(this, input, init);
  };

  function cerrarSesion() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
    _origFetch('/api/auth/logout', { method: 'POST', credentials: 'same-origin' })
      .catch(() => {})
      .finally(() => location.reload());
  }
  window.cerrarSesionPortal = cerrarSesion;

  function _bloquearFondoPortal(bloquear) {
    document.documentElement.classList.toggle('tc-auth-locked', Boolean(bloquear));
    document.body.style.overflow = bloquear ? 'hidden' : '';
  }

  async function _verificarEstadoServidor(ov) {
    const badge = document.getElementById('tc-live-status');
    const dot = document.getElementById('tc-live-dot');
    const txt = document.getElementById('tc-live-text');
    const mobDot = document.getElementById('tc-live-dot-mob');
    const mobTxt = document.getElementById('tc-live-text-mob');
    if (!badge || !document.body.contains(ov)) return;

    try {
      const ctrl = new AbortController();
      const tOut = setTimeout(() => ctrl.abort(), 4500);
      const res = await _origFetch('/api/auth/me', { method: 'GET', signal: ctrl.signal });
      clearTimeout(tOut);
      const online = res.status < 500;
      if (online) {
        badge.className = 'flex items-center gap-2 px-3 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/25 text-emerald-300 text-[11px] font-semibold';
        if (dot) dot.className = 'w-2 h-2 rounded-full bg-emerald-400 tc-live-dot';
        if (txt) txt.textContent = 'Spring ERP: En linea';
        if (mobDot) mobDot.className = 'w-1.5 h-1.5 rounded-full bg-emerald-500 tc-live-dot';
        if (mobTxt) mobTxt.textContent = 'En linea';
      } else {
        throw new Error('HTTP ' + res.status);
      }
    } catch {
      badge.className = 'flex items-center gap-2 px-3 py-1 rounded-full bg-rose-500/15 border border-rose-500/30 text-rose-300 text-[11px] font-semibold';
      if (dot) dot.className = 'w-2 h-2 rounded-full bg-rose-400';
      if (txt) txt.textContent = 'Spring ERP: Sin conexion';
      if (mobDot) mobDot.className = 'w-1.5 h-1.5 rounded-full bg-rose-500';
      if (mobTxt) mobTxt.textContent = 'Sin conexion';
    }
  }

  function mostrarOverlayLogin() {
    _bloquearFondoPortal(true);
    if (document.getElementById('tc-login-overlay')) return;

    if (!document.getElementById('tc-login-styles')) {
      const st = document.createElement('style');
      st.id = 'tc-login-styles';
      st.textContent = `
        html.tc-auth-locked body > *:not(#tc-login-overlay) {
          visibility: hidden !important;
          pointer-events: none !important;
        }
        #tc-login-overlay {
          font-family: Inter, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
        }
        .tc-login-panel-dark {
          background:
            radial-gradient(circle at 82% 18%, rgba(14, 165, 233, 0.22) 0%, transparent 45%),
            radial-gradient(circle at 12% 88%, rgba(7, 79, 105, 0.35) 0%, transparent 50%),
            linear-gradient(145deg, #020617 0%, #0B192C 54%, #074F69 100%);
        }
        .tc-login-grid {
          background-image:
            linear-gradient(rgba(148, 163, 184, 0.07) 1px, transparent 1px),
            linear-gradient(90deg, rgba(148, 163, 184, 0.07) 1px, transparent 1px);
          background-size: 36px 36px;
        }
        .tc-login-card {
          box-shadow:
            0 1px 2px rgba(15, 23, 42, 0.04),
            0 12px 32px -8px rgba(15, 23, 42, 0.10),
            0 24px 60px -16px rgba(15, 23, 42, 0.08);
        }
        .tc-login-input {
          transition: border-color 150ms ease, box-shadow 150ms ease, background-color 150ms ease;
        }
        @keyframes tcBlink {
          0%, 49% { opacity: 1; }
          50%, 100% { opacity: 0; }
        }
        .tc-tw-cursor {
          display: inline-block;
          margin-left: 3px;
          color: #38BDF8;
          font-weight: 300;
          animation: tcBlink 0.85s step-end infinite;
        }
        @keyframes tcShimmer {
          0%, 72% { transform: translateX(-140%) skewX(-22deg); }
          100% { transform: translateX(220%) skewX(-22deg); }
        }
        .tc-brand-badge {
          position: relative;
          overflow: hidden;
          background: linear-gradient(145deg, #090D16 0%, #111827 100%);
          border: 1px solid rgba(255, 255, 255, 0.18);
          box-shadow: 0 6px 20px rgba(0, 0, 0, 0.45), inset 0 1px 0 rgba(255, 255, 255, 0.12);
        }
        .tc-brand-badge::after {
          content: "";
          position: absolute;
          inset: 0;
          width: 45%;
          background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.22), transparent);
          animation: tcShimmer 6s ease-in-out infinite;
        }
        @keyframes tcPulseLive {
          0%, 100% { opacity: 1; transform: scale(1); }
          50% { opacity: 0.45; transform: scale(0.88); }
        }
        .tc-live-dot {
          animation: tcPulseLive 2s cubic-bezier(0.4, 0, 0.6, 1) infinite;
        }
        .tc-login-input:focus {
          border-color: #074F69;
          box-shadow: 0 0 0 3px rgba(7, 79, 105, 0.14);
          background-color: #ffffff;
        }
      `;
      document.head.appendChild(st);
    }

    const ultimoUsuario = localStorage.getItem(LAST_USER_KEY) || '';

    const ov = document.createElement('div');
    ov.id = 'tc-login-overlay';
    ov.className = 'fixed inset-0 z-[200] w-screen h-screen bg-slate-950 grid grid-cols-1 lg:grid-cols-12 overflow-y-auto';
    ov.innerHTML = `
      <!-- Panel Izquierdo: Identidad Corporativa -->
      <section class="hidden lg:flex lg:col-span-7 tc-login-panel-dark relative flex-col justify-between p-12 xl:p-16 text-white overflow-hidden">
        <div class="tc-login-grid absolute inset-0 pointer-events-none"></div>

        <div class="relative z-10 flex items-center justify-between gap-4">
          <div class="flex items-center gap-3.5">
            <div class="tc-brand-badge w-12 h-12 rounded-xl flex items-center justify-center shrink-0">
              <svg viewBox="0 0 40 40" class="w-8 h-8 relative z-10" xmlns="http://www.w3.org/2000/svg" aria-label="Tracto Camiones USA">
                <path d="M7 8 H33 V15.5 H28.5 V13 H23.8 V28.5 H27 V33 H13 V28.5 H16.2 V13 H11.5 V15.5 H7 Z"
                  fill="#D9531E" stroke="#FFFFFF" stroke-width="1.6" stroke-linejoin="miter"/>
              </svg>
            </div>
            <div>
              <div class="flex items-center gap-2">
                <p class="text-xs font-extrabold tracking-[0.14em] uppercase text-white">TRACTO PULSO</p>
                <span class="px-1.5 py-0.5 rounded bg-orange-500/15 border border-orange-400/30 text-[9px] font-bold tracking-wider uppercase text-orange-300">INTELLIGENCE HUB</span>
              </div>
              <p class="text-[11px] font-medium text-slate-300 mt-0.5">
                TRACTO CAMIONES USA <span class="text-slate-600 mx-1">|</span> <span class="text-slate-400">por Edson Velasquez</span>
              </p>
            </div>
          </div>

          <div id="tc-live-status" class="flex items-center gap-2 px-3 py-1 rounded-full bg-white/5 border border-white/15 text-slate-300 text-[11px] font-semibold">
            <span id="tc-live-dot" class="w-2 h-2 rounded-full bg-slate-400"></span>
            <span id="tc-live-text">Verificando ERP...</span>
          </div>
        </div>

        <div class="relative z-10 max-w-xl space-y-5 my-auto">
          <div class="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white/5 border border-white/10">
            <span class="w-1.5 h-1.5 rounded-full bg-emerald-400"></span>
            <span class="text-[11px] font-semibold tracking-wide text-slate-200">Commercial &amp; Inventory Intelligence Hub &middot; Spring ERP</span>
          </div>

          <h2 class="text-3xl xl:text-4xl font-bold tracking-tight leading-[1.15] text-white min-h-[112px] xl:min-h-[128px]">
            <span id="tc-typewriter-text"></span><span class="tc-tw-cursor" aria-hidden="true">|</span>
          </h2>

          <p class="text-sm leading-relaxed text-slate-300 max-w-lg">
            Centro de Inteligencia Comercial y Abastecimiento: consolida embudo comercial, metas por zona, pricing con IA, stock multialmacen y transito entre sedes en tiempo real.
          </p>

          <div class="grid grid-cols-2 gap-3 pt-1">
            <div class="rounded-xl bg-white/[0.04] border border-white/10 p-3.5">
              <p class="text-[10px] font-bold uppercase tracking-wider text-sky-300">Embudo &amp; CRM</p>
              <p class="text-xs font-semibold text-white mt-1">Trazabilidad integral</p>
              <p class="text-[11px] text-slate-400 mt-0.5">Cotizaciones, pedidos, post-NC y Pareto ABC</p>
            </div>
            <div class="rounded-xl bg-white/[0.04] border border-white/10 p-3.5">
              <p class="text-[10px] font-bold uppercase tracking-wider text-emerald-300">Rentabilidad &amp; Metas</p>
              <p class="text-xs font-semibold text-white mt-1">Margen y velocimetros</p>
              <p class="text-[11px] text-slate-400 mt-0.5">Control por asesor, sede y reglas activas</p>
            </div>
            <div class="rounded-xl bg-white/[0.04] border border-white/10 p-3.5">
              <p class="text-[10px] font-bold uppercase tracking-wider text-amber-300">Pricing IA &amp; ML</p>
              <p class="text-xs font-semibold text-white mt-1">Elasticidad y piloto A/B</p>
              <p class="text-[11px] text-slate-400 mt-0.5">Pisos dinamicos y optimizacion de margen</p>
            </div>
            <div class="rounded-xl bg-white/[0.04] border border-white/10 p-3.5">
              <p class="text-[10px] font-bold uppercase tracking-wider text-purple-300">Stock &amp; Transito ERP</p>
              <p class="text-xs font-semibold text-white mt-1">Inventario multialmacen</p>
              <p class="text-[11px] text-slate-400 mt-0.5">Stock en vivo y traslados RQ &rarr; TIE &rarr; TII</p>
            </div>
          </div>
        </div>

        <div class="relative z-10 flex items-center justify-between border-t border-white/10 pt-5 text-[11px] text-slate-400">
          <span>TRACTO CAMIONES USA &middot; Tu aliado en las rutas del Peru</span>
          <span>Commercial &amp; Inventory Intelligence Hub</span>
        </div>
      </section>

      <!-- Panel Derecho: Formulario de Acceso -->
      <section class="lg:col-span-5 bg-slate-50 flex flex-col justify-center items-center p-6 sm:p-10">
        <div class="w-full max-w-[400px]">
          <!-- Cabecera visible en movil -->
          <div class="flex lg:hidden items-center justify-between mb-6">
            <div class="flex items-center gap-3">
              <div class="w-9 h-9 rounded-lg bg-slate-900 flex items-center justify-center">
                <svg viewBox="0 0 40 40" class="w-5 h-5" xmlns="http://www.w3.org/2000/svg">
                  <path d="M7 8 H33 V15.5 H28.5 V13 H23.8 V28.5 H27 V33 H13 V28.5 H16.2 V13 H11.5 V15.5 H7 Z"
                    fill="#D9531E" stroke="#FFFFFF" stroke-width="1.8" stroke-linejoin="miter"/>
                </svg>
              </div>
              <div>
                <p class="text-[11px] font-bold uppercase tracking-wider text-brand-teal">TRACTO PULSO</p>
                <p class="text-[11px] text-slate-500">Inteligencia Comercial</p>
              </div>
            </div>
            <div class="flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 text-[10px] font-semibold border border-emerald-200">
              <span id="tc-live-dot-mob" class="w-1.5 h-1.5 rounded-full bg-emerald-500 tc-live-dot"></span>
              <span id="tc-live-text-mob">En linea</span>
            </div>
          </div>

          <div class="tc-login-card bg-white rounded-2xl border border-slate-200/90 p-8">
            <div class="mb-7">
              <div class="flex items-center gap-2">
                <span class="inline-flex items-center justify-center w-6 h-6 rounded-md bg-slate-950 border border-slate-800 shrink-0">
                  <svg viewBox="0 0 40 40" class="w-4 h-4" xmlns="http://www.w3.org/2000/svg">
                    <path d="M7 8 H33 V15.5 H28.5 V13 H23.8 V28.5 H27 V33 H13 V28.5 H16.2 V13 H11.5 V15.5 H7 Z"
                      fill="#D9531E" stroke="#FFFFFF" stroke-width="1.8" stroke-linejoin="miter"/>
                  </svg>
                </span>
                <p class="text-[10.5px] font-extrabold uppercase tracking-[0.09em] text-slate-800">
                  TRACTO PULSO <span class="text-slate-300 mx-1">&middot;</span> <span class="text-brand-teal">Commercial &amp; Inventory Hub</span>
                </p>
              </div>
              <h1 class="text-2xl font-bold tracking-tight text-slate-900 mt-2">
                Acceso al Portal Comercial
              </h1>
              <p class="text-xs text-slate-500 mt-1.5 leading-relaxed">
                Ingresa con tu usuario corporativo asignado.
              </p>
            </div>

            <form id="tc-login-form" class="space-y-4">
              <div>
                <label for="tc-login-user" class="block text-[11px] font-bold uppercase tracking-wider text-slate-600 mb-1.5">
                  Usuario
                </label>
                <input id="tc-login-user" type="text" required autocomplete="username" placeholder="ej. edson.admin"
                  class="tc-login-input w-full rounded-xl border border-slate-300 bg-slate-50/50 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none">
              </div>

              <div>
                <div class="flex items-center justify-between mb-1.5">
                  <label for="tc-login-pass" class="block text-[11px] font-bold uppercase tracking-wider text-slate-600">
                    Contraseña
                  </label>
                  <button type="button" id="tc-toggle-pass"
                    class="text-[11px] font-semibold text-slate-500 hover:text-brand-teal transition">
                    Mostrar
                  </button>
                </div>
                <input id="tc-login-pass" type="password" required autocomplete="current-password" placeholder="Ingresa tu contraseña"
                  class="tc-login-input w-full rounded-xl border border-slate-300 bg-slate-50/50 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none">
              </div>

              <div id="tc-login-err" class="hidden rounded-lg bg-rose-50 border border-rose-200 border-l-4 border-l-rose-600 px-3.5 py-2.5 text-xs text-rose-800 font-medium"></div>

              <button id="tc-login-btn" type="submit"
                class="w-full mt-2 rounded-xl bg-slate-900 hover:bg-brand-teal text-white text-sm font-semibold py-3 shadow-sm transition-colors duration-150 cursor-pointer">
                Ingresar al Portal
              </button>

              <p class="text-[10.5px] text-center text-slate-400 pt-1">
                <kbd class="px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 font-mono text-[10px] text-slate-600">Enter</kbd> para ingresar
                <span class="mx-1.5 text-slate-300">|</span>
                <kbd class="px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200 font-mono text-[10px] text-slate-600">Esc</kbd> para limpiar
              </p>
            </form>
          </div>

          <p class="text-center text-[11px] text-slate-400 mt-5">
            Acceso restringido &middot; Sesion validada por credenciales corporativas
          </p>
        </div>
      </section>
    `;
    document.body.appendChild(ov);

    _verificarEstadoServidor(ov);

    (function _iniciarTypewriterLogin() {
      const target = document.getElementById('tc-typewriter-text');
      if (!target) return;
      const frase = 'Centro de Inteligencia Comercial y Abastecimiento en tiempo real.';
      let idx = 0;
      let timerId = null;

      function escribir() {
        if (!document.body.contains(ov)) {
          if (timerId) clearTimeout(timerId);
          return;
        }
        if (idx <= frase.length) {
          target.textContent = frase.slice(0, idx);
          idx += 1;
          timerId = setTimeout(escribir, 42);
        } else {
          timerId = setTimeout(() => {
            if (!document.body.contains(ov)) return;
            idx = 0;
            target.textContent = '';
            escribir();
          }, 5000);
        }
      }
      escribir();
    })();

    const userInput = document.getElementById('tc-login-user');
    const passInput = document.getElementById('tc-login-pass');
    const toggleBtn = document.getElementById('tc-toggle-pass');
    const formEl = document.getElementById('tc-login-form');

    if (userInput && ultimoUsuario) {
      userInput.value = ultimoUsuario;
    }

    if (passInput && toggleBtn) {
      toggleBtn.onclick = () => {
        const isPass = passInput.type === 'password';
        passInput.type = isPass ? 'text' : 'password';
        toggleBtn.textContent = isPass ? 'Ocultar' : 'Mostrar';
      };
    }

    setTimeout(() => {
      if (userInput && userInput.value && passInput) passInput.focus();
      else if (userInput) userInput.focus();
    }, 50);

    // Atajos de teclado: Esc limpia campos y errores, Enter envia el formulario
    function _onLoginKeydown(e) {
      if (!document.body.contains(ov)) {
        window.removeEventListener('keydown', _onLoginKeydown);
        return;
      }
      if (e.key === 'Escape') {
        e.preventDefault();
        if (userInput) userInput.value = '';
        if (passInput) passInput.value = '';
        const err = document.getElementById('tc-login-err');
        if (err) err.classList.add('hidden');
        if (userInput) userInput.focus();
      } else if (e.key === 'Enter' && (document.activeElement === userInput || document.activeElement === passInput)) {
        if (formEl && typeof formEl.requestSubmit === 'function') {
          e.preventDefault();
          formEl.requestSubmit();
        }
      }
    }
    window.addEventListener('keydown', _onLoginKeydown);

    formEl.onsubmit = async (e) => {
      e.preventDefault();
      const errBox = document.getElementById('tc-login-err');
      const btn = document.getElementById('tc-login-btn');
      const uVal = userInput ? userInput.value.trim() : '';
      errBox.classList.add('hidden');
      btn.disabled = true;
      btn.textContent = 'Validando credenciales...';
      try {
        const res = await fetch('/api/auth/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            username: uVal,
            password: passInput ? passInput.value : ''
          })
        });
        const data = await res.json();
        if (!res.ok || !data.ok) {
          errBox.textContent = data.detail || 'Usuario o contraseña incorrectos.';
          errBox.classList.remove('hidden');
          btn.disabled = false;
          btn.textContent = 'Ingresar al Portal';
          return;
        }
        if (uVal) localStorage.setItem(LAST_USER_KEY, uVal);
        localStorage.setItem(TOKEN_KEY, data.token);
        localStorage.setItem(USER_KEY, JSON.stringify(data.user));
        window.removeEventListener('keydown', _onLoginKeydown);
        ov.remove();
        _bloquearFondoPortal(false);
        aplicarPermisosUI(data.user);
        if (typeof cargarDashboard === 'function') cargarDashboard();
      } catch {
        errBox.textContent = 'Error de conexion con el servidor.';
        errBox.classList.remove('hidden');
        btn.disabled = false;
        btn.textContent = 'Ingresar al Portal';
      }
    };
  }

  function aplicarPermisosUI(user) {
    if (!user) return;
    _bloquearFondoPortal(false);
    const vistas = (user.permisos && user.permisos.vistas) ? user.permisos.vistas : [];

    // 1. Ocultar / mostrar items de navegacion segun permisos dinamicos (RBAC en BD)
    const mapNav = {
      'nav-general': 'general',
      'nav-velocimetros': 'velocimetros',
      'nav-rentabilidad': 'rentabilidad',
      'nav-margen-clientes': 'margen_clientes',
      'nav-clientes': 'clientes',
      'nav-estado15d': 'control15d',
      'nav-historico': 'historico',
      'nav-calendario': 'calendario',
      'nav-cotizaciones': 'cotizaciones',
      'nav-comprobantes': 'comprobantes',
      'nav-promociones': 'promociones',
      'nav-mlpricing': 'mlpricing',
      'nav-admin': 'admin',
      'nav-roles-cuentas': 'roles_cuentas',
      'nav-consulta-stock': 'consulta_stock',
      'nav-salidas-diarias': 'salidas_diarias',
      'nav-transito-almacenes': 'transito_almacenes',
      'nav-ordenes-compra': 'ordenes_compra',
      'nav-radar-margen': 'radar_margen',
      'nav-equivalencias-ml': 'equivalencias_ml',
      'nav-admin-almacenes': 'admin_almacenes',
      'nav-admin-insumos': 'admin_insumos',
      'nav-admin-precios-mg': 'admin_precios_mg',
      'nav-admin-metas-anual': 'admin_metas_anual'
    };
    const rolUpper = String(user.rol || '').trim().toUpperCase();
    const vistasSet = new Set(vistas);
    const puedeMgClientes = Boolean(
      rolUpper === 'ADMIN_MAESTRO' ||
      (user.permisos && user.permisos.ver_costos && user.permisos.ver_margen && (vistasSet.has('margen_clientes') || vistasSet.has('rentabilidad')))
    );
    if (rolUpper === 'ADMIN_MAESTRO') vistasSet.add('roles_cuentas');
    if (puedeMgClientes) vistasSet.add('margen_clientes');
    const swMgCliTab = document.getElementById('sw-mr-mgcli');
    if (swMgCliTab) swMgCliTab.classList.toggle('hidden', !puedeMgClientes);

    Object.keys(mapNav).forEach(id => {
      const el = document.getElementById(id);
      if (el) {
        if (el.getAttribute('data-always-hidden') === '1' && !vistasSet.has(mapNav[id])) {
          return;
        }
        const ok = vistasSet.has(mapNav[id]);
        el.classList.toggle('hidden', !ok);
        el.style.display = ok ? '' : 'none';
      }
    });

    const puedeAlmacen = vistasSet.has('almacen') || rolUpper === 'ALMACEN';
    ['nav-almacen-dashboard', 'nav-almacen', 'nav-almacen-facturas'].forEach(idAlm => {
      const navAlm = document.getElementById(idAlm);
      if (navAlm) {
        navAlm.classList.toggle('hidden', !puedeAlmacen);
        navAlm.style.display = puedeAlmacen ? '' : 'none';
      }
    });

    // Asegurar callbacks de modulos dinamicos (Stock, Transito, OC, Radar)
    if (typeof window.__actualizarPermisoSalidasDiarias === 'function') {
      window.__actualizarPermisoSalidasDiarias(user);
    }
    if (typeof window.__actualizarPermisoStockLive === 'function') {
      window.__actualizarPermisoStockLive(user);
    }
    if (typeof window.__actualizarPermisoTransitoAlmacenes === 'function') {
      window.__actualizarPermisoTransitoAlmacenes(user);
    }
    if (typeof window.__actualizarPermisoOrdenesCompra === 'function') {
      window.__actualizarPermisoOrdenesCompra(user);
    }

    /* [RBAC_GUARD_RADAR_Y_SIDEBAR] */
    if (typeof window.__actualizarPermisoRadarMargen === 'function') {
      window.__actualizarPermisoRadarMargen(user);
    }
    const aplicarGuardSidebarDinamico = () => {
      if (aplicarGuardSidebarDinamico._running) return;
      aplicarGuardSidebarDinamico._running = true;
      try {
        let uAct = user;
        try {
          const stored = JSON.parse(localStorage.getItem(USER_KEY) || 'null');
          if (stored && stored.rol) uAct = stored;
        } catch (_) {}
        const rAct = String((uAct && uAct.rol) || '').trim().toUpperCase();
        const vAct = new Set(((uAct && uAct.permisos && uAct.permisos.vistas) || []));
        if (rAct === 'ADMIN_MAESTRO') vAct.add('roles_cuentas');
        if (rAct === 'ADMIN_MAESTRO' || (uAct && uAct.permisos && uAct.permisos.ver_costos && uAct.permisos.ver_margen && (vAct.has('margen_clientes') || vAct.has('rentabilidad')))) {
          vAct.add('margen_clientes');
        }

        Object.keys(mapNav).forEach(idBtn => {
          const bEl = document.getElementById(idBtn);
          if (!bEl) return;
          const ok = vAct.has(mapNav[idBtn]);
          bEl.classList.toggle('hidden', !ok);
          bEl.style.display = ok ? '' : 'none';
        });

        // Tambien respetar permiso de almacen (Dashboard, Evolutivo y Facturacion USD)
        const okAlmAct = vAct.has('almacen');
        ['nav-almacen-dashboard', 'nav-almacen', 'nav-almacen-facturas'].forEach(idAlm => {
          const bAlm = document.getElementById(idAlm);
          if (!bAlm) return;
          bAlm.classList.toggle('hidden', !okAlmAct);
          bAlm.style.display = okAlmAct ? '' : 'none';
        });

        if (!vAct.has('radar_margen')) {
          ['panel-radar-margen', 'vista-radar-margen'].forEach(idPan => {
            const pEl = document.getElementById(idPan);
            if (pEl) pEl.classList.add('hidden');
          });
        }
        const panelMap = {
          'salidas_diarias': 'panel-salidas-diarias',
          'consulta_stock': 'panel-consulta-stock',
          'transito_almacenes': 'panel-transito-almacenes',
          'ordenes_compra': 'panel-ordenes-compra'
        };
        Object.keys(panelMap).forEach(mk => {
          if (!vAct.has(mk)) {
            const pEl = document.getElementById(panelMap[mk]);
            if (pEl) pEl.classList.add('hidden');
          }
        });
        // Si el usuario NO tiene permiso para Tablero General, ocultarlo y redirigir a su primer modulo permitido
        if (!vAct.has('general')) {
          const vg = document.getElementById('vista-general');
          const algunPanelExtAbierto = Object.values(panelMap).some(pid => {
            const pEl = document.getElementById(pid);
            return pEl && !pEl.classList.contains('hidden');
          }) || (document.getElementById('vista-almacen') && !document.getElementById('vista-almacen').classList.contains('hidden'));
          if (vg && !vg.classList.contains('hidden')) {
            vg.classList.add('hidden');
          }
          if (!algunPanelExtAbierto && !aplicarGuardSidebarDinamico._redirected) {
            const ordenLanding = [
              { k: 'salidas_diarias', fn: () => typeof window.abrirModuloSalidasDiarias === 'function' && window.abrirModuloSalidasDiarias() },
              { k: 'ordenes_compra', fn: () => typeof window.abrirModuloOrdenesCompra === 'function' && window.abrirModuloOrdenesCompra() },
              { k: 'transito_almacenes', fn: () => typeof window.abrirModuloTransitoAlmacenes === 'function' && window.abrirModuloTransitoAlmacenes() },
              { k: 'consulta_stock', fn: () => { const b = document.getElementById('nav-consulta-stock'); if (b) b.click(); return Boolean(b); } },
              { k: 'almacen', fn: () => typeof window.cambiarVista === 'function' && (window.cambiarVista('almacen'), true) },
            ];
            for (const cand of ordenLanding) {
              if (vAct.has(cand.k)) {
                try {
                  if (cand.fn() !== false) {
                    aplicarGuardSidebarDinamico._redirected = true;
                    break;
                  }
                } catch (_) {}
              }
            }
          }
        }
        ajustarSeccionGestion();
      } finally {
        aplicarGuardSidebarDinamico._running = false;
      }
    };
    window.__aplicarGuardSidebarDinamico = aplicarGuardSidebarDinamico;
    aplicarGuardSidebarDinamico();
    setTimeout(aplicarGuardSidebarDinamico, 150);
    setTimeout(aplicarGuardSidebarDinamico, 600);
    setTimeout(aplicarGuardSidebarDinamico, 1500);
    setTimeout(aplicarGuardSidebarDinamico, 3000);

    const asideNav = document.querySelector('aside');
    if (asideNav && !asideNav.__rbacSidebarGuard) {
      new MutationObserver(() => aplicarGuardSidebarDinamico()).observe(asideNav, { childList: true, subtree: true });
      asideNav.__rbacSidebarGuard = true;
    }

    // Ocultar subtítulo "GESTION Y REGLAS" si el rol no tiene ningún botón visible debajo
    function ajustarSeccionGestion() {
      const nav = document.querySelector('aside nav');
      if (!nav) return;
      const lblGestion = Array.from(nav.querySelectorAll('p')).find(
        pEl => /Gestion y Reglas/i.test(pEl.textContent || '')
      );
      if (!lblGestion) return;
      let sib = lblGestion.nextElementSibling;
      let algunoVisible = false;
      while (sib) {
        if (sib.tagName === 'BUTTON' || sib.tagName === 'A') {
          const oculto = sib.classList.contains('hidden') || sib.style.display === 'none';
          if (!oculto) {
            algunoVisible = true;
            break;
          }
        }
        sib = sib.nextElementSibling;
      }
      lblGestion.style.display = algunoVisible ? '' : 'none';
    }
    ajustarSeccionGestion();

    // Proteger navegacion directa por cambiarVista() a vistas restringidas (leyendo permisos vivos)
    if (typeof window.cambiarVista === 'function' && !window.cambiarVista.__rbacGuardWrapped) {
      const _prevCambiarVista = window.cambiarVista;
      window.cambiarVista = function (v) {
        let uLive = user;
        try {
          const s = JSON.parse(localStorage.getItem(USER_KEY) || 'null');
          if (s && s.rol) uLive = s;
        } catch (_) {}
        const rLive = String((uLive && uLive.rol) || '').trim().toUpperCase();
        const vLive = new Set(((uLive && uLive.permisos && uLive.permisos.vistas) || []));
        if (rLive === 'ADMIN_MAESTRO') vLive.add('roles_cuentas');
        const fallbackV = vLive.has('general') ? 'general' : (Array.from(vLive)[0] || 'general');

        if (v === 'general' && !vLive.has('general')) {
          if (vLive.has('salidas_diarias') && typeof window.abrirModuloSalidasDiarias === 'function') {
            return window.abrirModuloSalidasDiarias();
          }
          if (vLive.has('ordenes_compra') && typeof window.abrirModuloOrdenesCompra === 'function') {
            return window.abrirModuloOrdenesCompra();
          }
          if (vLive.has('transito_almacenes') && typeof window.abrirModuloTransitoAlmacenes === 'function') {
            return window.abrirModuloTransitoAlmacenes();
          }
          if (fallbackV !== 'general') return _prevCambiarVista.call(this, fallbackV);
          return;
        }
        if (v === 'almacen' && !vLive.has('almacen')) {
          return _prevCambiarVista.call(this, fallbackV);
        }
        if (v === 'roles_cuentas' && !vLive.has('roles_cuentas')) {
          return _prevCambiarVista.call(this, fallbackV);
        }
        if (v === 'mlpricing' && !vLive.has('mlpricing')) {
          return _prevCambiarVista.call(this, fallbackV);
        }
        return _prevCambiarVista.apply(this, arguments);
      };
      window.cambiarVista.__rbacGuardWrapped = true;
    }

    // 2. Bloquear filtro de Ubi si es JEFE_ZONA (global: API + UI en todas las vistas)
    if (user.rol === 'JEFE_ZONA' && user.ubi_scope && user.ubi_scope !== 'TODAS') {
      const scopeUbi = String(user.ubi_scope).trim().toUpperCase();

      // 2a. Forzar parametro ?ubi=<scopeUbi> en toda peticion /api/ (Tablero General, Pareto, Control 15d, Velocimetros, Calendario, etc.)
      if (!window.__rbacUbiFetchPatched) {
        const origFetch = window.fetch.bind(window);
        window.fetch = function(input, init) {
          try {
            const rawUrl = typeof input === 'string' ? input : (input && input.url ? input.url : '');
            if (rawUrl && rawUrl.includes('/api/') && !rawUrl.includes('/api/auth')) {
              const u = new URL(rawUrl, window.location.origin);
              u.searchParams.set('ubi', scopeUbi);
              const finalUrl = u.pathname + u.search + u.hash;
              if (typeof input === 'string') {
                input = finalUrl;
              } else if (input instanceof Request) {
                input = new Request(finalUrl, input);
              }
            }
          } catch (e) {}
          return origFetch(input, init);
        };
        window.__rbacUbiFetchPatched = true;
      }

      // 2b. Bloquear selector #f-ubi y mantenerlo fijo tras cargas asincronas o boton Limpiar
      const fijarSelectUbi = () => {
        const selUbi = document.getElementById('f-ubi');
        if (!selUbi) return;
        const existe = Array.from(selUbi.options).some(o => String(o.value).toUpperCase() === scopeUbi);
        if (!existe) {
          const opt = document.createElement('option');
          opt.value = scopeUbi;
          opt.textContent = scopeUbi;
          selUbi.appendChild(opt);
        }
        selUbi.value = scopeUbi;
        selUbi.disabled = true;
      };
      fijarSelectUbi();
      const selUbiEl = document.getElementById('f-ubi');
      if (selUbiEl && !selUbiEl.__rbacObserved) {
        new MutationObserver(() => fijarSelectUbi()).observe(selUbiEl, { childList: true });
        selUbiEl.__rbacObserved = true;
      }

      // 2b-bis. Ocultar chip "Ubi: <scopeUbi> x" y proteger botones Limpiar / Quitar todos
      if (!window.__rbacChipLockInstalled) {
        const ocultarChipUbi = () => {
          document.querySelectorAll('button, span, div').forEach(el => {
            if (el.children.length <= 2) {
              const txt = (el.textContent || '').trim();
              if (/^Ubi\s*:/i.test(txt)) {
                el.style.display = 'none';
              }
            }
          });
        };

        ocultarChipUbi();
        new MutationObserver(() => {
          fijarSelectUbi();
          ocultarChipUbi();
        }).observe(document.body, { childList: true, subtree: true });

        document.addEventListener('click', (ev) => {
          const target = ev.target && ev.target.closest ? ev.target.closest('button, a, span') : null;
          if (!target) return;
          const txt = (target.textContent || '').trim().toLowerCase();
          if (txt.includes('limpiar') || txt.includes('quitar todos') || txt.startsWith('ubi:')) {
            setTimeout(() => {
              fijarSelectUbi();
              ocultarChipUbi();
              if (typeof cargarDashboard === 'function') cargarDashboard();
            }, 30);
          }
        }, true);

        window.__rbacChipLockInstalled = true;
      }

      // 2c. Ocultar botones de otras zonas en Rentabilidad, Velocimetros y Matriz Anual Historica
      ['TODAS', 'ALL', 'CENTRO', 'NORTE', 'SUR'].forEach(z => {
        if (z !== scopeUbi) {
          ['btn-rent-' + z, 'btn-vel-' + z, 'm26-z-' + z].forEach(id => {
            const btn = document.getElementById(id);
            if (btn) btn.style.display = 'none';
          });
        }
      });
      if (typeof window.filtrarZonaMatriz2026 === 'function') {
        try { window.filtrarZonaMatriz2026(scopeUbi); } catch (_) {}
      }

      if (typeof cambiarVelUbi === 'function') cambiarVelUbi(scopeUbi);
      if (typeof cambiarRentUbi === 'function') cambiarRentUbi(scopeUbi);
      if (typeof cargarDashboard === 'function') {
        setTimeout(() => {
          fijarSelectUbi();
          cargarDashboard();
        }, 120);
      }
    }

    // 3. Bloquear filtro de Asesor si es ASESOR
    if (user.rol === 'ASESOR' && user.nombre) {
      const selAse = document.getElementById('f-asesor');
      if (selAse) {
        selAse.value = user.nombre;
        selAse.disabled = true;
      }
    }

    // 4. Badge de usuario con Avatar de Iniciales + boton Cerrar Sesion en el sidebar
    const aside = document.querySelector('aside');
    if (aside && !document.getElementById('tc-user-badge')) {
      const box = document.createElement('div');
      box.id = 'tc-user-badge';
      const scopeTxt = user.ubi_scope && user.ubi_scope !== 'TODAS' ? ' - ' + user.ubi_scope : '';
      const iniciales = String(user.nombre || user.username || 'U')
        .trim()
        .split(/\s+/)
        .slice(0, 2)
        .map(w => (w[0] || '').toUpperCase())
        .join('') || 'U';
      box.className = 'mx-2.5 mb-2.5 p-2 rounded-xl bg-slate-900/95 border border-slate-800 text-xs transition-all shadow-sm';
      box.title = `${user.nombre} (${user.rol}${scopeTxt})`;
      box.innerHTML = `
        <div class="sb-label flex items-center gap-2 min-w-0">
          <div class="w-7 h-7 rounded-lg bg-gradient-to-br from-sky-500 to-brand-teal text-white font-extrabold text-[10.5px] flex items-center justify-center shrink-0 ring-1 ring-white/20 shadow">${escHtml(iniciales)}</div>
          <div class="min-w-0 flex-1">
            <p class="font-bold text-slate-100 text-[11.5px] leading-tight truncate">${escHtml(user.nombre)}</p>
            <p class="text-[9.5px] text-sky-400 font-bold uppercase tracking-wider truncate">${escHtml(user.rol)}${user.ubi_scope && user.ubi_scope !== 'TODAS' ? ' &middot; ' + escHtml(user.ubi_scope) : ''}</p>
          </div>
        </div>
        <button type="button" onclick="cerrarSesionPortal()" title="Cerrar sesion (${escHtml(user.nombre)})" class="tc-logout-btn mt-2 w-full py-1 px-2 rounded-lg bg-slate-800 hover:bg-rose-700/90 border border-slate-700/80 hover:border-rose-500 text-slate-200 hover:text-white text-[10.5px] font-semibold transition flex items-center justify-center gap-1.5">
          <svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" d="M15.75 9V5.25A2.25 2.25 0 0013.5 3h-6a2.25 2.25 0 00-2.25 2.25v13.5A2.25 2.25 0 007.5 21h6a2.25 2.25 0 002.25-2.25V15m3 0l3-3m0 0l-3-3m3 3H9"/>
          </svg>
          <span class="sb-label">Cerrar sesión</span>
        </button>
      `;
      aside.appendChild(box);
    }

    if (rolUpper === 'ALMACEN') {
      ['btn-toggle-reglas', 'btn-sync', 'btn-sync-spring', 'btn-limpiar-filtros', 'btn-alertas-proactivas', 'btn-alertas-facturacion', 'btn-pdf-global', 'btn-excel-global', 'btn-cmd-palette', 'btn-buscar-global', 'btn-export-excel', 'btn-export-pdf'].forEach(idBtn => {
        const b = document.getElementById(idBtn);
        if (b) b.style.display = 'none';
      });
      const selPer = document.getElementById('f-periodo');
      if (selPer && selPer.parentElement) selPer.parentElement.style.display = 'none';
      if (!document.getElementById('rbac-almacen-clean-style')) {
        const st = document.createElement('style');
        st.id = 'rbac-almacen-clean-style';
        st.textContent = `
          #tc-pacing-strip, #bar-ritmo-mes, #sec-ritmo-mes,
          #btn-alertas-facturacion, #btn-topbar-excel, #btn-topbar-pdf,
          button[onclick*="exportarVistaActual"], button[onclick*="abrirModalAlertasFacturacion"] {
            display: none !important;
          }
        `;
        document.head.appendChild(st);
      }
      if (typeof window.irADashboardAlmacen === 'function') {
        setTimeout(() => window.irADashboardAlmacen(), 60);
      } else if (typeof window.cambiarVista === 'function') {
        setTimeout(() => window.cambiarVista('almacen'), 60);
      }
    }

    // 5. La gestion de usuarios/roles ahora vive en su propio modulo: Roles y Cuentas
    if (vistasSet.has('roles_cuentas')) {
      const btnRC = document.getElementById('nav-roles-cuentas');
      if (btnRC) {
        btnRC.classList.remove('hidden');
        btnRC.style.display = '';
      }
    }
  }

  function mountGestionUsuarios() {
    const vista = document.getElementById('vista-admin');
    if (!vista || document.getElementById('sec-admin-usuarios')) return;

    const sec = document.createElement('div');
    sec.id = 'sec-admin-usuarios';
    sec.className = 'bg-white rounded-xl shadow-sm border border-slate-200 p-5 mt-5';
    sec.innerHTML = `
      <div class="mb-4">
        <h2 class="text-sm font-bold text-slate-900">4. Gestion de Usuarios y Roles (RBAC)</h2>
        <p class="text-xs text-slate-500 mt-0.5">Crea accesos para Gerencia, Jefes de Zona, Abastecimiento y Asesores.</p>
      </div>
      <form id="adm-form-user" class="grid grid-cols-2 md:grid-cols-6 gap-2 p-3 rounded-lg bg-slate-50 border border-slate-200 mb-4">
        <input id="u-username" type="text" placeholder="Usuario (ej. asesor.576)" required class="border border-slate-300 rounded-md px-2.5 py-1.5 text-xs bg-white font-mono">
        <input id="u-nombre" type="text" placeholder="Nombre Completo" required class="border border-slate-300 rounded-md px-2.5 py-1.5 text-xs bg-white">
        <input id="u-pass" type="password" placeholder="Contraseña" required class="border border-slate-300 rounded-md px-2.5 py-1.5 text-xs bg-white">
        <select id="u-rol" class="border border-slate-300 rounded-md px-2 py-1.5 text-xs bg-white">
          <option value="ASESOR">ASESOR</option>
          <option value="JEFE_ZONA">JEFE_ZONA</option>
          <option value="JEFE_COMERCIAL">JEFE_COMERCIAL</option>
          <option value="GERENCIA_REPUESTOS">GERENCIA_REPUESTOS</option>
          <option value="JEFE_ABASTECIMIENTO">JEFE_ABASTECIMIENTO</option>
          <option value="ALMACEN">ALMACEN (Solo Evolutivo Ventas)</option>
          <option value="ADMIN_MAESTRO">ADMIN_MAESTRO</option>
        </select>
        <select id="u-ubi" class="border border-slate-300 rounded-md px-2 py-1.5 text-xs bg-white">
          <option value="TODAS">TODAS</option>
          <option value="CENTRO">CENTRO</option>
          <option value="NORTE">NORTE</option>
          <option value="SUR">SUR</option>
        </select>
        <input id="u-cod" type="text" placeholder="Cod Asesor (opc)" class="border border-slate-300 rounded-md px-2.5 py-1.5 text-xs bg-white font-mono">
        <button type="submit" class="col-span-2 md:col-span-6 px-3 py-1.5 rounded-md bg-brand-teal text-white text-xs font-semibold hover:opacity-95">Crear Usuario</button>
      </form>
      <div class="overflow-x-auto border border-slate-200 rounded-lg">
        <table class="w-full text-left border-collapse text-xs">
          <thead>
            <tr class="bg-brand-dark text-white font-semibold">
              <th class="px-3 py-2">Usuario</th>
              <th class="px-3 py-2">Nombre Completo</th>
              <th class="px-3 py-2">Rol</th>
              <th class="px-3 py-2 text-center">Alcance Zona</th>
              <th class="px-3 py-2 text-center">Cod Asesor</th>
              <th class="px-3 py-2 text-center">Estado</th>
            </tr>
          </thead>
          <tbody id="tbody-admin-usuarios"></tbody>
        </table>
      </div>
    `;
    vista.appendChild(sec);

    document.getElementById('adm-form-user').onsubmit = async (e) => {
      e.preventDefault();
      const payload = {
        username: document.getElementById('u-username').value.trim(),
        nombre_completo: document.getElementById('u-nombre').value.trim(),
        password: document.getElementById('u-pass').value,
        rol: document.getElementById('u-rol').value,
        ubi_scope: document.getElementById('u-ubi').value,
        cod_asesor: document.getElementById('u-cod').value.trim()
      };
      const res = await fetch('/api/auth/usuarios', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      const d = await res.json();
      if (res.ok && d.ok) {
        if (typeof mostrarToast === 'function') mostrarToast(d.mensaje, 'ok');
        document.getElementById('adm-form-user').reset();
        cargarTablaUsuarios();
      } else {
        if (typeof mostrarToast === 'function') mostrarToast(d.detail || 'Error al crear usuario', 'err');
      }
    };

    const navAdm = document.getElementById('nav-admin');
    if (navAdm) navAdm.addEventListener('click', () => setTimeout(cargarTablaUsuarios, 150));
    setTimeout(cargarTablaUsuarios, 800);
  }

  async function cargarTablaUsuarios() {
    const tbody = document.getElementById('tbody-admin-usuarios');
    if (!tbody) return;
    const res = await fetch('/api/auth/usuarios');
    if (!res.ok) return;
    const data = await res.json();
    tbody.innerHTML = (data.items || []).map(u => `
      <tr class="border-b border-slate-100 hover:bg-slate-50">
        <td class="px-3 py-2 font-mono font-bold text-slate-800">${escHtml(u.username)}</td>
        <td class="px-3 py-2 text-slate-700">${escHtml(u.nombre_completo)}</td>
        <td class="px-3 py-2"><span class="px-2 py-0.5 rounded bg-sky-50 text-sky-900 font-semibold text-[10px]">${escHtml(u.rol)}</span></td>
        <td class="px-3 py-2 text-center">${escHtml(u.ubi_scope || '-')}</td>
        <td class="px-3 py-2 text-center font-mono">${escHtml(u.cod_asesor || '-')}</td>
        <td class="px-3 py-2 text-center">
          <button type="button" data-uid="${u.id}" class="u-btn-toggle px-2 py-0.5 rounded text-[10px] font-bold ${u.activo ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-200 text-slate-600'}">
            ${u.activo ? 'ACTIVO' : 'INACTIVO'}
          </button>
        </td>
      </tr>
    `).join('');

    tbody.querySelectorAll('.u-btn-toggle').forEach(btn => {
      btn.onclick = async () => {
        const resT = await fetch('/api/auth/usuarios/' + btn.dataset.uid + '/toggle', { method: 'POST' });
        if (resT.ok) {
          cargarTablaUsuarios();
          if (typeof mostrarToast === 'function') mostrarToast('Estado actualizado.', 'ok');
        }
      };
    });
  }

  async function initAuth() {
    const tok = getToken();
    if (!tok) {
      mostrarOverlayLogin();
      return;
    }
    try {
      const res = await fetch('/api/auth/me');
      if (!res.ok) {
        localStorage.removeItem(TOKEN_KEY);
        localStorage.removeItem(USER_KEY);
        mostrarOverlayLogin();
        return;
      }
      const data = await res.json();
      localStorage.setItem(USER_KEY, JSON.stringify(data.user));
      aplicarPermisosUI(data.user);
    } catch {
      mostrarOverlayLogin();
    }
  }

  window.__aplicarPermisosUI = aplicarPermisosUI;
  window.__refrescarPermisosSesion = async function () {
    try {
      const res = await fetch('/api/auth/me');
      if (!res.ok) return null;
      const data = await res.json();
      if (data && data.user) {
        localStorage.setItem(USER_KEY, JSON.stringify(data.user));
        aplicarPermisosUI(data.user);
        return data.user;
      }
    } catch (_) {}
    return null;
  };

  document.addEventListener('DOMContentLoaded', initAuth);
})();
