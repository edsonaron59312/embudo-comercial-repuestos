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
        if (txt) txt.textContent = 'Spring ERP: Online';
        if (mobDot) mobDot.className = 'w-1.5 h-1.5 rounded-full bg-emerald-500 tc-live-dot';
        if (mobTxt) mobTxt.textContent = 'Online';
      } else {
        throw new Error('HTTP ' + res.status);
      }
    } catch {
      badge.className = 'flex items-center gap-2 px-3 py-1 rounded-full bg-rose-500/15 border border-rose-500/30 text-rose-300 text-[11px] font-semibold';
      if (dot) dot.className = 'w-2 h-2 rounded-full bg-rose-400';
      if (txt) txt.textContent = 'Spring ERP: Sin conexion';
      if (mobDot) mobDot.className = 'w-1.5 h-1.5 rounded-full bg-rose-500';
      if (mobTxt) mobTxt.textContent = 'Offline';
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
                <p class="text-xs font-extrabold tracking-[0.14em] uppercase text-white">TRACTO CAMIONES USA</p>
                <span class="px-1.5 py-0.5 rounded bg-orange-500/15 border border-orange-400/30 text-[9px] font-bold tracking-wider uppercase text-orange-300">BI</span>
              </div>
              <p class="text-[11px] font-medium text-slate-300 mt-0.5">
                BI Analytics <span class="text-slate-600 mx-1">|</span> <span class="text-slate-400">by Edson Velasquez</span>
              </p>
            </div>
          </div>

          <div id="tc-live-status" class="flex items-center gap-2 px-3 py-1 rounded-full bg-white/5 border border-white/15 text-slate-300 text-[11px] font-semibold">
            <span id="tc-live-dot" class="w-2 h-2 rounded-full bg-slate-400"></span>
            <span id="tc-live-text">Verificando ERP...</span>
          </div>
        </div>

        <div class="relative z-10 max-w-xl space-y-6 my-auto">
          <div class="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white/5 border border-white/10">
            <span class="w-1.5 h-1.5 rounded-full bg-emerald-400"></span>
            <span class="text-[11px] font-semibold tracking-wide text-slate-200">Plataforma de Inteligencia Comercial &middot; Repuestos</span>
          </div>

          <h2 class="text-3xl xl:text-4xl font-bold tracking-tight leading-[1.15] text-white min-h-[120px] xl:min-h-[138px]">
            <span id="tc-typewriter-text"></span><span class="tc-tw-cursor" aria-hidden="true">|</span>
          </h2>

          <p class="text-sm leading-relaxed text-slate-300 max-w-lg">
            Consolida cotizaciones, pedidos totales, facturacion neta post-NC, margenes por SKU y metas por zona en un entorno unificado de toma de decisiones.
          </p>

          <div class="grid grid-cols-3 gap-3 pt-2">
            <div class="rounded-xl bg-white/[0.04] border border-white/10 p-3.5">
              <p class="text-[10px] font-bold uppercase tracking-wider text-sky-300">Embudo</p>
              <p class="text-xs font-semibold text-white mt-1">Trazabilidad integral</p>
              <p class="text-[11px] text-slate-400 mt-0.5">Cotizacion, pedido y factura</p>
            </div>
            <div class="rounded-xl bg-white/[0.04] border border-white/10 p-3.5">
              <p class="text-[10px] font-bold uppercase tracking-wider text-emerald-300">Pricing</p>
              <p class="text-xs font-semibold text-white mt-1">Margen y metas</p>
              <p class="text-[11px] text-slate-400 mt-0.5">Control por asesor y zona</p>
            </div>
            <div class="rounded-xl bg-white/[0.04] border border-white/10 p-3.5">
              <p class="text-[10px] font-bold uppercase tracking-wider text-slate-300">Seguridad</p>
              <p class="text-xs font-semibold text-white mt-1">Acceso por roles</p>
              <p class="text-[11px] text-slate-400 mt-0.5">Sincronizacion Spring ERP</p>
            </div>
          </div>
        </div>

        <div class="relative z-10 flex items-center justify-between border-t border-white/10 pt-5 text-[11px] text-slate-400">
          <span>TRACTO CAMIONES USA &middot; Tu aliado en las rutas del Peru</span>
          <span>BI Analytics by Edson Velasquez</span>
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
                <p class="text-[11px] font-bold uppercase tracking-wider text-brand-teal">TRACTO CAMIONES USA</p>
                <p class="text-[11px] text-slate-500">BI Analytics</p>
              </div>
            </div>
            <div class="flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-emerald-50 text-emerald-700 text-[10px] font-semibold border border-emerald-200">
              <span id="tc-live-dot-mob" class="w-1.5 h-1.5 rounded-full bg-emerald-500 tc-live-dot"></span>
              <span id="tc-live-text-mob">Online</span>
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
                  TRACTO CAMIONES USA <span class="text-slate-300 mx-1">|</span> <span class="text-brand-teal">BI Analytics</span>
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
      const frase = 'Control ejecutivo del embudo comercial y rentabilidad en tiempo real.';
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

    // 1. Ocultar items de navegacion no permitidos
    const mapNav = {
      'nav-general': 'general',
      'nav-velocimetros': 'velocimetros',
      'nav-clientes': 'clientes',
      'nav-control15d': 'control15d',
      'nav-historico': 'historico',
      'nav-calendario': 'calendario',
      'nav-cotizaciones': 'cotizaciones',
      'nav-promociones': 'promociones',
      'nav-admin': 'admin'
    };
    Object.keys(mapNav).forEach(id => {
      const el = document.getElementById(id);
      if (el) {
        const ok = vistas.includes(mapNav[id]);
        el.style.display = ok ? '' : 'none';
      }
    });

    const rolUpper = String(user.rol || '').trim().toUpperCase();

    // Asegurar Evolucion Historica habilitada para JEFE_ZONA
    if (rolUpper === 'JEFE_ZONA') {
      const navHist = document.getElementById('nav-historico');
      if (navHist) navHist.style.display = '';
    }

    // Pricing ML & Piloto A/B: exclusivo Admin y Gerencia (oculto para Zonas y Asesores)
    const rolesAdminGerencia = ['ADMIN_MAESTRO', 'GERENCIA_REPUESTOS'];
    const btnML = document.getElementById('nav-mlpricing');
    if (btnML) {
      btnML.style.display = rolesAdminGerencia.includes(rolUpper) ? '' : 'none';
    }

    // Stock y Precio (Live): exclusivo Admin y Gerencia
    if (typeof window.__actualizarPermisoStockLive === 'function') {
      window.__actualizarPermisoStockLive(user);
    }
    const btnStock = document.getElementById('nav-consulta-stock');
    if (btnStock && !rolesAdminGerencia.includes(rolUpper)) {
      btnStock.style.display = 'none';
    }

    /* [RBAC_GUARD_RADAR_Y_SIDEBAR] */
    if (typeof window.__actualizarPermisoRadarMargen === 'function') {
      window.__actualizarPermisoRadarMargen(user);
    }
    const purgarBotonesSoloAdminGerencia = () => {
      let uAct = user;
      try {
        const stored = JSON.parse(localStorage.getItem(USER_KEY) || 'null');
        if (stored && stored.rol) uAct = stored;
      } catch (_) {}
      const rAct = String((uAct && uAct.rol) || '').trim().toUpperCase();
      if (!rolesAdminGerencia.includes(rAct)) {
        ['nav-radar-margen', 'nav-consulta-stock', 'nav-mlpricing'].forEach(idBtn => {
          const bEl = document.getElementById(idBtn);
          if (bEl) {
            if (idBtn === 'nav-radar-margen') bEl.remove();
            else bEl.style.display = 'none';
          }
        });
        ['panel-radar-margen', 'vista-radar-margen', 'panel-consulta-stock'].forEach(idPan => {
          const pEl = document.getElementById(idPan);
          if (pEl) pEl.classList.add('hidden');
        });
      }
    };
    purgarBotonesSoloAdminGerencia();
    setTimeout(purgarBotonesSoloAdminGerencia, 150);
    setTimeout(purgarBotonesSoloAdminGerencia, 600);

    const asideNav = document.querySelector('aside');
    if (asideNav && !asideNav.__rbacSidebarGuard) {
      new MutationObserver(() => purgarBotonesSoloAdminGerencia()).observe(asideNav, { childList: true, subtree: true });
      asideNav.__rbacSidebarGuard = true;
    }

    // Ocultar subtítulo "GESTION Y REGLAS" si el rol no tiene ningún botón visible debajo
    const ajustarSeccionGestion = () => {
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
    };
    ajustarSeccionGestion();
    setTimeout(ajustarSeccionGestion, 400);
    setTimeout(ajustarSeccionGestion, 1200);

    // Proteger navegacion directa por cambiarVista() a vistas restringidas
    if (typeof window.cambiarVista === 'function' && !window.cambiarVista.__rbacGuardWrapped) {
      const _prevCambiarVista = window.cambiarVista;
      window.cambiarVista = function (v) {
        if (v === 'mlpricing' && !rolesAdminGerencia.includes(rolUpper)) {
          return _prevCambiarVista.call(this, 'general');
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

    // 4. Badge de usuario + boton Cerrar Sesion en el sidebar
    const aside = document.querySelector('aside');
    if (aside && !document.getElementById('tc-user-badge')) {
      const box = document.createElement('div');
      box.id = 'tc-user-badge';
      const scopeTxt = user.ubi_scope && user.ubi_scope !== 'TODAS' ? ' - ' + user.ubi_scope : '';
      box.className = 'mx-3 mb-3 p-2.5 rounded-lg bg-slate-800/80 border border-slate-700 text-xs transition-all';
      box.title = `${user.nombre} (${user.rol}${scopeTxt})`;
      box.innerHTML = `
        <div class="sb-label">
          <p class="font-bold text-white truncate">${escHtml(user.nombre)}</p>
          <p class="text-[10px] text-sky-300 font-semibold uppercase tracking-wide mt-0.5 truncate">${escHtml(user.rol)}${user.ubi_scope && user.ubi_scope !== 'TODAS' ? ' &middot; ' + escHtml(user.ubi_scope) : ''}</p>
        </div>
        <button type="button" onclick="cerrarSesionPortal()" title="Cerrar sesion (${escHtml(user.nombre)})" class="tc-logout-btn mt-2 w-full py-1.5 px-2 rounded bg-slate-700 hover:bg-rose-700 text-white text-[11px] font-semibold transition flex items-center justify-center gap-1.5">
          <svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" d="M15.75 9V5.25A2.25 2.25 0 0013.5 3h-6a2.25 2.25 0 00-2.25 2.25v13.5A2.25 2.25 0 007.5 21h6a2.25 2.25 0 002.25-2.25V15m3 0l3-3m0 0l-3-3m3 3H9"/>
          </svg>
          <span class="sb-label">Cerrar sesion</span>
        </button>
      `;
      aside.appendChild(box);
    }

    // 5. Si es ADMIN_MAESTRO, montar Seccion 4 (Gestion de Usuarios) en Administrador
    if (user.rol === 'ADMIN_MAESTRO') {
      mountGestionUsuarios();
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

  document.addEventListener('DOMContentLoaded', initAuth);
})();
