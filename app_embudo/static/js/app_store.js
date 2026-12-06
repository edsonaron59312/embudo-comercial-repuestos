/**
 * AppStore — Estado centralizado, bus de eventos y cliente API unificado (Fase 4).
 * Mantiene compatibilidad total con las variables globales de core.js mientras expone
 * una interfaz limpia para todos los modulos de vista.
 */
(function () {
  const _listeners = {};
  const _internal = {
    lastSyncVersion: null,
    workerOnline: null,
    lastEmbudoOkAt: null,
  };

  function on(event, fn) {
    if (typeof fn !== 'function') return () => {};
    (_listeners[event] = _listeners[event] || []).push(fn);
    return () => off(event, fn);
  }

  function off(event, fn) {
    const arr = _listeners[event];
    if (!arr) return;
    const idx = arr.indexOf(fn);
    if (idx >= 0) arr.splice(idx, 1);
  }

  function emit(event, payload) {
    const arr = _listeners[event];
    if (!arr) return;
    arr.slice().forEach(fn => {
      try { fn(payload); } catch (err) { console.warn('[AppStore] listener error:', err); }
    });
  }

  function _val(id) {
    const el = document.getElementById(id);
    return el ? String(el.value || '').trim() : '';
  }

  function getFilters() {
    return {
      periodo: _val('f-periodo'),
      dia: typeof fechaFiltro !== 'undefined' ? fechaFiltro : _val('f-dia'),
      ubi: _val('f-ubi'),
      zona: _val('f-zona'),
      estado_asesor: _val('f-estado-ase'),
      asesor: _val('f-asesor'),
      usuario: _val('f-usuario'),
      linea: _val('f-linea'),
      reglas: typeof aplicarReglas !== 'undefined' ? (aplicarReglas ? 1 : 0) : 1,
    };
  }

  function getState() {
    return {
      vistaActual: typeof vistaActual !== 'undefined' ? vistaActual : 'general',
      aplicarReglas: typeof aplicarReglas !== 'undefined' ? Boolean(aplicarReglas) : true,
      lastSyncVersion: _internal.lastSyncVersion,
      workerOnline: _internal.workerOnline,
      lastEmbudoOkAt: _internal.lastEmbudoOkAt,
      filters: getFilters(),
    };
  }

  function updateSyncTelemetry(info) {
    if (!info || typeof info !== 'object') return false;
    const prev = _internal.lastSyncVersion;
    if (typeof info.last_sync_version === 'number') {
      _internal.lastSyncVersion = info.last_sync_version;
    }
    if (typeof info.worker_online === 'boolean') {
      _internal.workerOnline = info.worker_online;
    }
    if (info.last_embudo_ok_at) {
      _internal.lastEmbudoOkAt = info.last_embudo_ok_at;
    }
    const changed = prev !== null && _internal.lastSyncVersion !== null && prev !== _internal.lastSyncVersion;
    if (changed) {
      emit('sync:new_version', { previous: prev, current: _internal.lastSyncVersion });
    }
    return changed;
  }

  async function apiJson(url, options) {
    const res = await fetch(url, options);
    let data = null;
    try {
      data = await res.json();
    } catch {
      data = null;
    }
    if (!res.ok) {
      const msg = (data && (data.detail || data.error)) || `HTTP ${res.status}`;
      const err = new Error(msg);
      err.status = res.status;
      err.payload = data;
      emit('api:error', err);
      throw err;
    }
    return data;
  }

  window.AppStore = {
    on,
    off,
    emit,
    getFilters,
    getState,
    updateSyncTelemetry,
    apiJson,
  };
})();
