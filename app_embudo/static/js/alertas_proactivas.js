/**
 * Centro de Alertas Proactivas (Bloque 2 — DuckDB + Accion Directa)
 */
(function () {
  let _cacheAlertas = null;
  let _tabActual = 'todas';

  const _esc = (s) => (typeof escHtml === 'function')
    ? escHtml(s)
    : String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

  function _fmtMto(v) {
    return typeof fmtUSD0 === 'function' ? fmtUSD0(v) : ('$' + Math.round(Number(v || 0)).toLocaleString('en-US'));
  }

  function renderListaAlertas() {
    const cont = document.getElementById('lista-alertas-proactivas');
    if (!cont) return;
    if (!_cacheAlertas || !_cacheAlertas.items) {
      cont.innerHTML = '<p class="p-4 text-center text-xs text-slate-400">Sin alertas cargadas aun.</p>';
      return;
    }

    const items = _tabActual === 'todas'
      ? _cacheAlertas.items
      : _cacheAlertas.items.filter((x) => x.categoria === _tabActual);

    if (!items.length) {
      cont.innerHTML = '<div class="p-6 text-center text-xs text-slate-400">Sin alertas activas en esta categoria.</div>';
      return;
    }

    cont.innerHTML = items.map((it, idx) => {
      const sevCls = it.severidad === 'CRITICO'
        ? 'bg-rose-100 text-rose-800 border-rose-200'
        : 'bg-amber-100 text-amber-800 border-amber-200';
      const btnLbl = it.accion_tipo === 'factura_pdf' ? 'Ver PDF' : 'Abrir Detalle';
      return `
        <div class="p-3 hover:bg-slate-50 transition flex items-start justify-between gap-2.5">
          <div class="min-w-0 flex-1">
            <div class="flex items-center gap-1.5 mb-0.5">
              <span class="px-1.5 py-0.5 rounded text-[9px] font-bold border ${sevCls}">${_esc(it.severidad)}</span>
              <span class="text-xs font-bold text-slate-900 truncate">${_esc(it.titulo)}</span>
            </div>
            <p class="text-[11px] text-slate-500 truncate" title="${_esc(it.subtitulo)}">${_esc(it.subtitulo)}</p>
          </div>
          <div class="text-right shrink-0 flex flex-col items-end gap-1">
            <span class="text-xs font-extrabold font-mono text-slate-900">${_fmtMto(it.monto_usd)}</span>
            <button type="button" data-al-idx="${idx}" class="px-2 py-0.5 rounded text-[10px] font-semibold bg-brand-teal text-white hover:opacity-90 transition">${btnLbl}</button>
          </div>
        </div>
      `;
    }).join('');

    cont.querySelectorAll('[data-al-idx]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const it = items[Number(btn.getAttribute('data-al-idx'))];
        if (!it) return;
        const pop = document.getElementById('popover-alertas-proactivas');
        if (pop) pop.classList.add('hidden');
        if (it.accion_tipo === 'detalle_cotizacion' && typeof abrirDetalle === 'function') {
          abrirDetalle('cotizacion', it.accion_id);
        } else if (it.accion_tipo === 'detalle_pedido' && typeof abrirDetalle === 'function') {
          abrirDetalle('pedido', it.accion_id);
        } else if (it.accion_tipo === 'factura_pdf' && typeof descargarFacturaPDF === 'function') {
          descargarFacturaPDF(it.accion_id, 0);
        }
      });
    });
  }

  window.filtrarTabAlertasPro = function (tab) {
    _tabActual = tab || 'todas';
    document.querySelectorAll('.al-pro-tab').forEach((b) => {
      const act = b.getAttribute('data-al-tab') === _tabActual;
      b.className = act
        ? 'al-pro-tab px-2.5 py-1 rounded-md bg-brand-dark text-white'
        : 'al-pro-tab px-2.5 py-1 rounded-md text-slate-600 hover:bg-slate-200';
    });
    renderListaAlertas();
  };

  window.cargarAlertasProactivas = async function (mostrarSpinner) {
    const badge = document.getElementById('badge-alertas-proactivas');
    const sub = document.getElementById('alertas-pro-sub');
    const cont = document.getElementById('lista-alertas-proactivas');
    if (mostrarSpinner && cont) {
      cont.innerHTML = '<p class="p-4 text-center text-xs text-slate-400">Analizando con DuckDB...</p>';
    }

    const per = (document.getElementById('f-periodo')?.value || '').trim();
    try {
      const res = await fetch('/api/alertas-proactivas?periodo=' + encodeURIComponent(per));
      if (!res.ok) return;
      const data = await res.json();
      _cacheAlertas = data;

      const total = Number(data.total || 0);
      if (badge) {
        badge.textContent = total > 99 ? '99+' : String(total);
        badge.classList.toggle('hidden', total === 0);
      }
      if (sub) {
        sub.textContent = `${data.engine || 'DuckDB'} · ${data.elapsed_ms || 0} ms · Periodo ${data.periodo || '-'}`;
      }
      renderListaAlertas();
    } catch {
      // Silencioso si el backend aun no fue recargado
    }
  };

  window.toggleCentroAlertas = function () {
    const pop = document.getElementById('popover-alertas-proactivas');
    if (!pop) return;
    const abrir = pop.classList.contains('hidden');
    pop.classList.toggle('hidden', !abrir);
    if (abrir) {
      window.cargarAlertasProactivas(!_cacheAlertas);
    }
  };

  document.addEventListener('click', (e) => {
    const pop = document.getElementById('popover-alertas-proactivas');
    const btn = document.getElementById('btn-alertas-proactivas');
    if (!pop || pop.classList.contains('hidden')) return;
    if (!pop.contains(e.target) && (!btn || !btn.contains(e.target))) {
      pop.classList.add('hidden');
    }
  });

  if (window.AppStore && typeof window.AppStore.on === 'function') {
    window.AppStore.on('sync:new_version', () => window.cargarAlertasProactivas(false));
  }

  setTimeout(() => {
    if (localStorage.getItem('tc_auth_token')) {
      window.cargarAlertasProactivas(false);
    }
  }, 1500);
})();
