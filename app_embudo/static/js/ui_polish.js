(function () {
  function injectPolishStyles() {
    if (document.getElementById('ui-polish-styles')) return;
    const style = document.createElement('style');
    style.id = 'ui-polish-styles';
    style.textContent = `
      /* Tipografia tabular para alineacion financiera estricta */
      table, td, th, .tabular-nums, [class*="text-xl"], [class*="text-2xl"], [class*="text-lg"] {
        font-variant-numeric: tabular-nums;
      }

      /* Profundidad multicapa en tarjetas y contenedores */
      main .bg-white.rounded-xl,
      main .bg-white.rounded-2xl {
        border-color: rgba(203, 213, 225, 0.85) !important;
        box-shadow:
          0 1px 2px rgba(15, 23, 42, 0.04),
          0 6px 16px -4px rgba(15, 23, 42, 0.06),
          inset 0 1px 0 rgba(255, 255, 255, 0.9) !important;
        transition: transform 180ms cubic-bezier(0.2, 0.8, 0.2, 1),
                    box-shadow 180ms cubic-bezier(0.2, 0.8, 0.2, 1),
                    border-color 180ms ease;
      }

      /* Elevacion tactil en tarjetas KPI y tarjetas de velocimetros */
      main .grid > .bg-white.rounded-xl:hover {
        transform: translateY(-2px);
        border-color: rgba(148, 163, 184, 0.95) !important;
        box-shadow:
          0 2px 4px rgba(15, 23, 42, 0.05),
          0 14px 28px -8px rgba(15, 23, 42, 0.12),
          inset 0 1px 0 rgba(255, 255, 255, 1) !important;
      }

      /* Filas de tabla con transicion limpia */
      tbody tr {
        transition: background-color 120ms ease;
      }

      /* Scrollbars discretos de nivel corporativo */
      ::-webkit-scrollbar { width: 7px; height: 7px; }
      ::-webkit-scrollbar-track { background: transparent; }
      ::-webkit-scrollbar-thumb { background: rgba(148, 163, 184, 0.45); border-radius: 999px; }
      ::-webkit-scrollbar-thumb:hover { background: rgba(100, 116, 139, 0.7); }

      /* Toasts ejecutivos sin iconos */
      @keyframes toastEnter {
        from { opacity: 0; transform: translateX(18px) scale(0.98); }
        to { opacity: 1; transform: translateX(0) scale(1); }
      }
      @keyframes toastProgress {
        from { width: 100%; }
        to { width: 0%; }
      }
      .tc-toast {
        pointer-events: auto;
        position: relative;
        overflow: hidden;
        width: 340px;
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-left-width: 4px;
        border-radius: 10px;
        box-shadow:
          0 4px 10px -2px rgba(15, 23, 42, 0.08),
          0 18px 34px -10px rgba(15, 23, 42, 0.18);
        padding: 12px 14px 14px 14px;
        animation: toastEnter 220ms cubic-bezier(0.2, 0.8, 0.2, 1) forwards;
        transition: opacity 200ms ease, transform 200ms ease;
      }
      .tc-toast-bar {
        position: absolute;
        left: 0;
        bottom: 0;
        height: 2px;
        animation: toastProgress 4200ms linear forwards;
      }
      .tc-toast:hover .tc-toast-bar {
        animation-play-state: paused;
      }
    `;
    document.head.appendChild(style);
  }

  function ensureToastHost() {
    let cont = document.getElementById('ui-toast-container');
    if (!cont) {
      cont = document.createElement('div');
      cont.id = 'ui-toast-container';
      document.body.appendChild(cont);
    }
    cont.className = 'fixed bottom-5 right-5 z-[95] flex flex-col gap-2.5 pointer-events-none';
    return cont;
  }

  // Sobrescribir mostrarToast con version ejecutiva sin iconos
  window.mostrarToast = function (mensaje, tipo, tituloCustom) {
    injectPolishStyles();
    const cont = ensureToastHost();

    const cfg = {
      ok:   { color: '#059669', etiqueta: 'OPERACION COMPLETADA' },
      warn: { color: '#D97706', etiqueta: 'ATENCION' },
      err:  { color: '#BE123C', etiqueta: 'ERROR DE SISTEMA' },
      info: { color: '#074F69', etiqueta: 'AVISO DEL SISTEMA' }
    }[tipo || 'info'] || { color: '#074F69', etiqueta: 'AVISO DEL SISTEMA' };

    const titulo = tituloCustom || cfg.etiqueta;
    const textoSeguro = (typeof escHtml === 'function')
      ? escHtml(String(mensaje || ''))
      : String(mensaje || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

    const toast = document.createElement('div');
    toast.className = 'tc-toast';
    toast.style.borderLeftColor = cfg.color;
    toast.innerHTML = `
      <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:4px;">
        <span style="font-size:10px;font-weight:800;letter-spacing:0.08em;color:${cfg.color};text-transform:uppercase;">
          ${titulo}
        </span>
        <button type="button" class="tc-toast-close" style="font-size:10px;font-weight:600;color:#64748b;background:transparent;border:none;cursor:pointer;padding:0;">
          Cerrar
        </button>
      </div>
      <p style="margin:0;font-size:12.5px;line-height:1.4;color:#1e293b;font-weight:500;">
        ${textoSeguro}
      </p>
      <div class="tc-toast-bar" style="background:${cfg.color};opacity:0.45;"></div>
    `;

    let closed = false;
    const dismiss = () => {
      if (closed) return;
      closed = true;
      toast.style.opacity = '0';
      toast.style.transform = 'translateX(14px)';
      setTimeout(() => toast.remove(), 210);
    };

    let timer = setTimeout(dismiss, 4200);
    toast.addEventListener('mouseenter', () => clearTimeout(timer));
    toast.addEventListener('mouseleave', () => { timer = setTimeout(dismiss, 1800); });
    toast.querySelector('.tc-toast-close').onclick = dismiss;

    cont.appendChild(toast);

    // Limitar a maximo 4 notificaciones visibles a la vez
    while (cont.children.length > 4) {
      cont.firstElementChild.remove();
    }
  };

  document.addEventListener('DOMContentLoaded', injectPolishStyles);
})();
