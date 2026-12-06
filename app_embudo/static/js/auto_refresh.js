/**
 * Auto-Refresh Inteligente (Fase 4).
 * Consulta /api/health cada 20s y al volver a la pestana para recargar
 * el tablero automaticamente cuando last_sync_version cambia en SQLite.
 */
(function () {
  const POLL_HEALTH_MS = 20 * 1000;
  const FALLBACK_MAX_IDLE_MS = 10 * 60 * 1000;
  let enCurso = false;
  let lastFullRefreshTs = Date.now();

  function mostrarToastSync(texto, esError) {
    let el = document.getElementById('enterprise-sync-toast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'enterprise-sync-toast';
      el.className = 'tc-sync-toast';
      document.body.appendChild(el);
    }
    el.style.background = esError ? '#991b1b' : '#0f172a';
    el.textContent = texto;
    el.style.opacity = '1';
    clearTimeout(el._hideTimer);
    el._hideTimer = setTimeout(() => {
      el.style.opacity = '0';
    }, 2200);
  }

  function actualizarBadgeSidebar(info) {
    if (!info || typeof info !== 'object') return;
    const dot = document.getElementById('sb-worker-dot');
    const txt = document.getElementById('sb-worker-text');
    const badge = document.getElementById('sb-worker-badge');
    if (!dot || !txt || !badge) return;
    if (info.worker_online) {
      dot.className = 'w-1.5 h-1.5 rounded-full bg-emerald-400';
      txt.textContent = `ETL v${info.last_sync_version || 1}`;
      badge.className = 'inline-flex items-center gap-1 px-1.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/25 font-semibold text-[9px]';
    }
  }

  function usuarioInteractuando() {
    if (document.hidden) return true;
    const tag = (document.activeElement && document.activeElement.tagName) || '';
    if (tag === 'INPUT' || tag === 'TEXTAREA') return true;

    const radarPanel = document.getElementById('panel-radar-margen');
    if (radarPanel && !radarPanel.classList.contains('hidden')) return true;

    const modalDet = document.getElementById('modal-detalle');
    if (modalDet && !modalDet.classList.contains('hidden')) return true;

    return false;
  }

  async function verificarYRefrescar() {
    if (enCurso || usuarioInteractuando()) return;
    if (typeof window.cargarDashboard !== 'function') return;

    enCurso = true;
    try {
      let debeRefrescar = false;
      try {
        const res = await fetch('/api/health', { cache: 'no-store' });
        if (res.ok) {
          const info = await res.json();
          actualizarBadgeSidebar(info);
          if (window.AppStore && typeof window.AppStore.updateSyncTelemetry === 'function') {
            debeRefrescar = window.AppStore.updateSyncTelemetry(info);
          }
        }
      } catch {
        // Reintentar en el siguiente ciclo
      }

      if (!debeRefrescar && (Date.now() - lastFullRefreshTs) >= FALLBACK_MAX_IDLE_MS) {
        debeRefrescar = true;
      }

      if (debeRefrescar) {
        mostrarToastSync('Actualizando tablero...', false);
        await window.cargarDashboard();
        lastFullRefreshTs = Date.now();
        mostrarToastSync('Tablero actualizado', false);
      }
    } catch (err) {
      console.warn('[AUTO-REFRESH] Error en refresco inteligente:', err);
      mostrarToastSync('Reintentando en el proximo ciclo', true);
    } finally {
      enCurso = false;
    }
  }

  if (typeof window.cargarDashboard === 'function') {
    window.cargarDashboard();
    lastFullRefreshTs = Date.now();
  }
  fetch('/api/health', { cache: 'no-store' })
    .then(r => (r.ok ? r.json() : null))
    .then(info => {
      if (info) {
        actualizarBadgeSidebar(info);
        if (window.AppStore) window.AppStore.updateSyncTelemetry(info);
      }
    })
    .catch(() => {});

  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) {
      verificarYRefrescar();
    }
  });

  setInterval(verificarYRefrescar, POLL_HEALTH_MS);
})();
