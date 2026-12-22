/* TRACTO PULSO · PWA, Mobile Bottom Bar y Puente Nativo Android */
(function () {
  if (window.__tcMobileAppInit) return;
  window.__tcMobileAppInit = true;

  const isAndroidApp = () => typeof window.TractoAndroid !== 'undefined' && window.TractoAndroid !== null;
  let _currentMobileView = 'general';
  let _deferredInstallPrompt = null;

  /* --------------------------------------------------------------------------
   * 1. Registro seguro de Service Worker (PWA)
   * -------------------------------------------------------------------------- */
  if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost' || location.hostname === '127.0.0.1')) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {});
    });
  }

  /* --------------------------------------------------------------------------
   * 2. Puente Nativo Android para descargas Blob (PDF Facturas, OC, Excel)
   * -------------------------------------------------------------------------- */
  function _inferExtFromMime(mime) {
    const m = String(mime || '').toLowerCase();
    if (m.includes('pdf')) return '.pdf';
    if (m.includes('spreadsheetml') || m.includes('excel')) return '.xlsx';
    if (m.includes('csv')) return '.csv';
    if (m.includes('png')) return '.png';
    if (m.includes('jpeg') || m.includes('jpg')) return '.jpg';
    return '.bin';
  }

  async function _sendBlobUrlToAndroid(blobUrl, filename, openAfterSave) {
    try {
      const resp = await fetch(blobUrl);
      const blob = await resp.blob();
      const mime = blob.type || 'application/octet-stream';
      const safeName = (filename && String(filename).trim()) || ('TractoPulso_' + Date.now() + _inferExtFromMime(mime));
      const base64 = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onloadend = () => {
          const res = String(reader.result || '');
          const idx = res.indexOf(',');
          resolve(idx >= 0 ? res.slice(idx + 1) : res);
        };
        reader.onerror = () => reject(new Error('No se pudo leer el archivo'));
        reader.readAsDataURL(blob);
      });
      window.TractoAndroid.saveBase64File(base64, safeName, mime, !!openAfterSave);
      return true;
    } catch (err) {
      try {
        window.TractoAndroid.showToast('Error al guardar archivo: ' + (err && err.message ? err.message : err));
      } catch (_) {}
      return false;
    }
  }

  function _installAndroidBridges() {
    if (!isAndroidApp()) return;

    // Interceptar clicks en <a href="blob:..." download="...">
    const origAnchorClick = HTMLAnchorElement.prototype.click;
    HTMLAnchorElement.prototype.click = function () {
      try {
        const href = String(this.getAttribute('href') || this.href || '');
        if (href.startsWith('blob:')) {
          const fname = this.getAttribute('download') || '';
          _sendBlobUrlToAndroid(href, fname, false);
          return;
        }
      } catch (_) {}
      return origAnchorClick.apply(this, arguments);
    };

    // Interceptar window.open('blob:...') (usado para abrir PDF de Factura SUNAT y OC)
    const origWinOpen = window.open;
    window.open = function (url) {
      try {
        const u = String(url || '');
        if (u.startsWith('blob:')) {
          _sendBlobUrlToAndroid(u, 'Documento_TractoPulso.pdf', true);
          return null;
        }
      } catch (_) {}
      return origWinOpen.apply(this, arguments);
    };

    // Inyectar acceso rapido a Configuracion de Servidor/Tunel en el sidebar
    const sidebarFooter = document.querySelector('#sidebar > div:last-child');
    if (sidebarFooter && !document.getElementById('tc-android-server-btn')) {
      const btn = document.createElement('button');
      btn.id = 'tc-android-server-btn';
      btn.type = 'button';
      btn.innerHTML =
        '<svg width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">' +
        '<path stroke-linecap="round" stroke-linejoin="round" d="M5 12h14M5 12a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v4a2 2 0 01-2 2M5 12a2 2 0 00-2 2v4a2 2 0 002 2h14a2 2 0 002-2v-4a2 2 0 00-2-2"/>' +
        '</svg><span class="sb-label truncate">Cambiar Servidor / Túnel</span>';
      btn.onclick = () => {
        try {
          window.TractoAndroid.openServerSettings();
        } catch (_) {}
      };
      sidebarFooter.prepend(btn);
    }
  }

  /* --------------------------------------------------------------------------
   * 3. Navegacion inferior movil (respetando RBAC)
   * -------------------------------------------------------------------------- */
  function _isVisibleNav(navId) {
    const el = document.getElementById(navId);
    if (!el) return false;
    const style = window.getComputedStyle(el);
    return !el.classList.contains('hidden') && style.display !== 'none';
  }

  function _getDefaultHomeView() {
    if (_isVisibleNav('nav-general')) return 'general';
    if (_isVisibleNav('nav-almacen-dashboard')) return 'almacen_dashboard';
    if (_isVisibleNav('nav-almacen')) return 'almacen';
    return 'general';
  }

  function _buildBottomNav() {
    if (document.getElementById('tc-mobile-bottom-nav')) return;

    const nav = document.createElement('nav');
    nav.id = 'tc-mobile-bottom-nav';
    nav.setAttribute('aria-label', 'Navegación móvil');
    nav.innerHTML = `
      <button type="button" class="tc-mbn-btn is-active" data-mbn="inicio">
        <svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0h6"/></svg>
        <span>Inicio</span>
      </button>
      <button type="button" class="tc-mbn-btn" data-mbn="metas">
        <svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"/></svg>
        <span>Metas</span>
      </button>
      <button type="button" class="tc-mbn-btn" data-mbn="stock">
        <svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M20 7l-8-4-8 4m16 0l-8 4m8-4v10l-8 4m0-10L4 7m8 4v10M4 7v10l8 4"/></svg>
        <span>Stock</span>
      </button>
      <button type="button" class="tc-mbn-btn is-pulso" data-mbn="pulso">
        <svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M13 10V3L4 14h7v7l9-11h-7z"/></svg>
        <span>Pulso IA</span>
      </button>
      <button type="button" class="tc-mbn-btn" data-mbn="menu">
        <svg fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 6h16M4 12h16M4 18h16"/></svg>
        <span>Módulos</span>
      </button>
    `;

    nav.addEventListener('click', (ev) => {
      const btn = ev.target.closest('.tc-mbn-btn');
      if (!btn) return;
      const action = btn.getAttribute('data-mbn');

      if (action === 'menu') {
        if (typeof window.toggleMobileSidebar === 'function') window.toggleMobileSidebar(true);
        return;
      }

      if (action === 'pulso') {
        const fab = document.getElementById('pb-fab');
        if (fab) fab.click();
        return;
      }

      if (action === 'inicio') {
        if (!_isVisibleNav('nav-general') && typeof window.irADashboardAlmacen === 'function' && _isVisibleNav('nav-almacen-dashboard')) {
          window.irADashboardAlmacen();
          _setActiveBottomTab('inicio');
          return;
        }
        if (typeof window.cambiarVista === 'function') window.cambiarVista('general');
        return;
      }

      if (action === 'metas') {
        if (_isVisibleNav('nav-velocimetros') && typeof window.cambiarVista === 'function') {
          window.cambiarVista('velocimetros');
        } else if (typeof window.irAEvolutivoAlmacen === 'function' && _isVisibleNav('nav-almacen')) {
          window.irAEvolutivoAlmacen();
          _setActiveBottomTab('metas');
        } else if (typeof window.toggleMobileSidebar === 'function') {
          window.toggleMobileSidebar(true);
        }
        return;
      }

      if (action === 'stock') {
        if (_isVisibleNav('nav-consulta-stock') && typeof window.cambiarVista === 'function') {
          window.cambiarVista('consulta_stock');
        } else if (typeof window.irAFacturacionAlmacen === 'function' && _isVisibleNav('nav-almacen-facturas')) {
          window.irAFacturacionAlmacen();
          _setActiveBottomTab('stock');
        } else if (typeof window.cambiarVista === 'function' && _isVisibleNav('nav-clientes')) {
          window.cambiarVista('clientes');
        } else if (typeof window.toggleMobileSidebar === 'function') {
          window.toggleMobileSidebar(true);
        }
      }
    });

    document.body.appendChild(nav);
  }

  function _setActiveBottomTab(key) {
    const btns = document.querySelectorAll('#tc-mobile-bottom-nav .tc-mbn-btn');
    btns.forEach((b) => {
      b.classList.toggle('is-active', b.getAttribute('data-mbn') === key);
    });
  }

  function _syncBottomTabForView(vista) {
    _currentMobileView = vista || 'general';
    if (vista === 'general') _setActiveBottomTab('inicio');
    else if (vista === 'velocimetros' || vista === 'rentabilidad') _setActiveBottomTab('metas');
    else if (vista === 'consulta_stock' || vista === 'almacen') _setActiveBottomTab('stock');
    else _setActiveBottomTab('menu');
  }

  function _wrapCambiarVista() {
    if (typeof window.cambiarVista !== 'function' || window.cambiarVista.__tcMobileWrapped) return;
    const orig = window.cambiarVista;
    window.cambiarVista = function (vista) {
      const res = orig.apply(this, arguments);
      _syncBottomTabForView(vista);
      return res;
    };
    window.cambiarVista.__tcMobileWrapped = true;
  }

  /* --------------------------------------------------------------------------
   * 4. Manejo del boton "Atras" fisico de Android
   * -------------------------------------------------------------------------- */
  window.__tcHandleAndroidBack = function () {
    try {
      // 1) Sidebar movil abierto
      const sb = document.getElementById('sidebar');
      if (sb && !sb.classList.contains('-translate-x-full') && window.innerWidth < 1024) {
        if (typeof window.toggleMobileSidebar === 'function') window.toggleMobileSidebar(false);
        return true;
      }

      // 2) Panel Pulso IA abierto
      const pbPanel = document.getElementById('pb-panel');
      if (pbPanel && (pbPanel.classList.contains('pb-open') || window.getComputedStyle(pbPanel).display !== 'none')) {
        const closeBtn = document.getElementById('pb-btn-close');
        if (closeBtn) {
          closeBtn.click();
          return true;
        }
      }

      // 3) Modal detalle abierto
      const modalDetalle = document.getElementById('modal-detalle');
      if (modalDetalle && !modalDetalle.classList.contains('hidden')) {
        modalDetalle.classList.add('hidden');
        return true;
      }

      // 4) Volver a vista principal si estamos en otro modulo
      const home = _getDefaultHomeView();
      if (_currentMobileView && _currentMobileView !== home && _currentMobileView !== 'general') {
        if (home === 'almacen_dashboard' && typeof window.irADashboardAlmacen === 'function') {
          window.irADashboardAlmacen();
        } else if (typeof window.cambiarVista === 'function') {
          window.cambiarVista('general');
        }
        return true;
      }
    } catch (_) {}
    return false;
  };

  /* --------------------------------------------------------------------------
   * 5. Banner discreto de instalacion PWA (cuando se abre desde Chrome movil)
   * -------------------------------------------------------------------------- */
  window.addEventListener('beforeinstallprompt', (e) => {
    if (isAndroidApp()) return;
    if (window.matchMedia('(display-mode: standalone)').matches) return;
    if (sessionStorage.getItem('tc_pwa_dismissed') === '1') return;

    e.preventDefault();
    _deferredInstallPrompt = e;

    let bar = document.getElementById('tc-pwa-install-bar');
    if (!bar) {
      bar = document.createElement('div');
      bar.id = 'tc-pwa-install-bar';
      bar.innerHTML = `
        <div style="min-width:0;">
          <strong style="display:block;font-size:12px;">Instalar Tracto Pulso</strong>
          <span style="font-size:10.5px;color:#bae6fd;">Acceso directo en pantalla completa</span>
        </div>
        <div style="display:flex;gap:6px;flex-shrink:0;">
          <button type="button" id="tc-pwa-btn-install" style="background:#d9531e;color:#fff;border:none;border-radius:8px;padding:6px 11px;font-size:11px;font-weight:700;cursor:pointer;">Instalar</button>
          <button type="button" id="tc-pwa-btn-close" style="background:rgba(255,255,255,0.12);color:#e2e8f0;border:none;border-radius:8px;padding:6px 9px;font-size:11px;cursor:pointer;">✕</button>
        </div>
      `;
      const topbar = document.getElementById('topbar');
      if (topbar && topbar.parentNode) {
        topbar.parentNode.insertBefore(bar, topbar);
      } else {
        document.body.prepend(bar);
      }
      document.getElementById('tc-pwa-btn-install').onclick = async () => {
        if (!_deferredInstallPrompt) return;
        _deferredInstallPrompt.prompt();
        await _deferredInstallPrompt.userChoice.catch(() => {});
        _deferredInstallPrompt = null;
        bar.classList.remove('is-visible');
      };
      document.getElementById('tc-pwa-btn-close').onclick = () => {
        sessionStorage.setItem('tc_pwa_dismissed', '1');
        bar.classList.remove('is-visible');
      };
    }
    bar.classList.add('is-visible');
  });

  /* --------------------------------------------------------------------------
   * 6. Inicializacion y soporte de shortcuts (#velocimetros, #consulta_stock...)
   * -------------------------------------------------------------------------- */
  function _init() {
    _installAndroidBridges();
    _buildBottomNav();
    _wrapCambiarVista();

    const hashView = (location.hash || '').replace(/^#/, '').trim();
    if (hashView && ['general', 'velocimetros', 'consulta_stock', 'almacen', 'clientes', 'comprobantes'].includes(hashView)) {
      setTimeout(() => {
        if (!document.documentElement.classList.contains('tc-auth-locked') && typeof window.cambiarVista === 'function') {
          window.cambiarVista(hashView);
        }
      }, 900);
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _init);
  } else {
    _init();
  }
})();
