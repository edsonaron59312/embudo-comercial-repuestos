(function () {
  const STORAGE_KEY = 'tc_theme_mode';

  const ICON_MOON = '<svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M20.354 15.354A9 9 0 018.646 3.646 9.003 9.003 0 0012 21a9.003 9.003 0 008.354-5.646z"/></svg>';
  const ICON_SUN = '<svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M12 3v1m0 16v1m9-9h-1M4 12H3m15.364-6.364l-.707.707M6.343 17.657l-.707.707m12.728 0l-.707-.707M6.343 6.343l-.707-.707M16 12a4 4 0 11-8 0 4 4 0 018 0z"/></svg>';

  function inyectarEstilosDarkMode() {
    const prev = document.getElementById('tc-dark-mode-styles');
    if (prev) prev.remove();
    const style = document.createElement('style');
    style.id = 'tc-dark-mode-styles';
    style.textContent = `
      html.dark-mode {
        color-scheme: dark;
      }

      /* 1. Superficies base */
      html.dark-mode body,
      html.dark-mode main,
      html.dark-mode #panel-radar-margen,
      html.dark-mode #panel-consulta-stock,
      html.dark-mode .bg-slate-50,
      html.dark-mode .bg-gray-50,
      html.dark-mode [class*="bg-slate-50/"],
      html.dark-mode [class*="bg-gray-50/"] {
        background-color: #0b1220 !important;
        color: #e2e8f0 !important;
      }

      html.dark-mode header,
      html.dark-mode .bg-white,
      html.dark-mode [class*="bg-white/"],
      html.dark-mode #alerta-facturacion-drawer,
      html.dark-mode #modal-radiografia > div {
        background-color: #111a2c !important;
        color: #e2e8f0 !important;
      }

      html.dark-mode .bg-slate-100,
      html.dark-mode .bg-gray-100,
      html.dark-mode [class*="bg-slate-100/"],
      html.dark-mode [class*="bg-gray-100/"] {
        background-color: #162236 !important;
        color: #e2e8f0 !important;
      }

      html.dark-mode .bg-slate-200,
      html.dark-mode .bg-gray-200,
      html.dark-mode [class*="bg-slate-200/"],
      html.dark-mode [class*="bg-gray-200/"] {
        background-color: #1e2d47 !important;
        color: #f8fafc !important;
      }

      /* Gradientes claros (Cartera sin atencion, paneles de Cotizaciones, tarjetas activas) */
      html.dark-mode [class*="bg-gradient-to-"][class*="from-slate-"],
      html.dark-mode [class*="bg-gradient-to-"][class*="from-gray-"],
      html.dark-mode [class*="bg-gradient-to-"][class*="from-white"],
      html.dark-mode [class*="bg-gradient-to-"][class*="from-sky-"],
      html.dark-mode [class*="bg-gradient-to-"][class*="from-blue-"],
      html.dark-mode [class*="bg-gradient-to-"][class*="from-teal-"],
      html.dark-mode [class*="bg-gradient-to-"][class*="from-amber-"] {
        background-image: none !important;
        background-color: #17253b !important;
        color: #f1f5f9 !important;
      }

      /* Filas de separacion de zonas en Tablero General y Calendario */
      html.dark-mode tbody tr[class*="bg-slate-"],
      html.dark-mode tbody tr[class*="bg-gray-"],
      html.dark-mode tbody tr[class*="bg-sky-"],
      html.dark-mode tbody tr[class*="bg-blue-"],
      html.dark-mode tbody tr[class*="bg-teal-"] {
        background-color: #1a2a44 !important;
        color: #f8fafc !important;
      }
      html.dark-mode tbody tr[class*="bg-slate-"] td,
      html.dark-mode tbody tr[class*="bg-gray-"] td,
      html.dark-mode tbody tr[class*="bg-sky-"] td,
      html.dark-mode tbody tr[class*="bg-teal-"] td {
        color: #f1f5f9 !important;
      }

      /* Hover en tablas y tarjetas */
      html.dark-mode .hover\\:bg-slate-50:hover,
      html.dark-mode .hover\\:bg-slate-100:hover,
      html.dark-mode tbody tr:hover {
        background-color: #1c2c47 !important;
      }

      /* 2. Jerarquia de textos con alto contraste */
      html.dark-mode .text-slate-900,
      html.dark-mode .text-gray-900,
      html.dark-mode .text-black {
        color: #f8fafc !important;
      }

      html.dark-mode .text-slate-800,
      html.dark-mode .text-gray-800 {
        color: #e2e8f0 !important;
      }

      html.dark-mode .text-slate-700,
      html.dark-mode .text-gray-700 {
        color: #cbd5e1 !important;
      }

      html.dark-mode .text-slate-600,
      html.dark-mode .text-gray-600,
      html.dark-mode .text-slate-500,
      html.dark-mode .text-gray-500 {
        color: #94a3b8 !important;
      }

      html.dark-mode .text-slate-400,
      html.dark-mode .text-gray-400 {
        color: #7c8ea6 !important;
      }

      /* Tonos corporativos oscuros (brand-teal, azules y teals) aclarados para modo oscuro */
      html.dark-mode .text-brand-teal,
      html.dark-mode .text-brand-dark,
      html.dark-mode .text-teal-600,
      html.dark-mode .text-teal-700,
      html.dark-mode .text-teal-800,
      html.dark-mode .text-teal-900,
      html.dark-mode .text-cyan-600,
      html.dark-mode .text-cyan-700,
      html.dark-mode .text-cyan-800,
      html.dark-mode .text-cyan-900,
      html.dark-mode .text-sky-600,
      html.dark-mode .text-sky-700,
      html.dark-mode .text-sky-800,
      html.dark-mode .text-sky-900,
      html.dark-mode .text-blue-600,
      html.dark-mode .text-blue-700,
      html.dark-mode .text-blue-800,
      html.dark-mode .text-blue-900,
      html.dark-mode .text-indigo-600,
      html.dark-mode .text-indigo-700,
      html.dark-mode .text-indigo-800,
      html.dark-mode .text-indigo-900 {
        color: #38bdf8 !important;
      }

      /* Mantener texto blanco en botones de acento */
      html.dark-mode .bg-brand-teal,
      html.dark-mode .bg-brand-dark,
      html.dark-mode button.bg-brand-teal,
      html.dark-mode button.bg-sky-600,
      html.dark-mode button.bg-emerald-600 {
        color: #ffffff !important;
      }

      /* 3. Bordes y divisores */
      html.dark-mode .border-slate-100,
      html.dark-mode .border-slate-200,
      html.dark-mode .border-slate-300,
      html.dark-mode .border-gray-200,
      html.dark-mode .border-gray-300 {
        border-color: #26354f !important;
      }

      html.dark-mode .divide-slate-100 > :not([hidden]) ~ :not([hidden]),
      html.dark-mode .divide-slate-200 > :not([hidden]) ~ :not([hidden]) {
        border-color: #24334d !important;
      }

      /* 4. Inputs, selects y textareas */
      html.dark-mode input:not([type="checkbox"]):not([type="radio"]),
      html.dark-mode select,
      html.dark-mode textarea {
        background-color: #0f172a !important;
        color: #f1f5f9 !important;
        border-color: #334155 !important;
      }

      html.dark-mode input::placeholder,
      html.dark-mode textarea::placeholder {
        color: #64748b !important;
      }

      html.dark-mode input:focus,
      html.dark-mode select:focus,
      html.dark-mode textarea:focus {
        border-color: #38bdf8 !important;
      }

      /* 5. Encabezados y pies de tablas */
      html.dark-mode thead.bg-slate-900,
      html.dark-mode thead.bg-brand-dark,
      html.dark-mode table thead {
        background-color: #0f1b2e !important;
        color: #f1f5f9 !important;
      }

      html.dark-mode tfoot,
      html.dark-mode tfoot tr {
        background-color: #132036 !important;
        color: #f8fafc !important;
      }

      /* 6. Colores semanticos y mapa de calor (Calendario y Horas) */
      html.dark-mode .bg-emerald-50,
      html.dark-mode .bg-emerald-100,
      html.dark-mode [class*="bg-emerald-50/"],
      html.dark-mode [class*="bg-emerald-100/"] {
        background-color: rgba(16, 185, 129, 0.18) !important;
        border-color: rgba(16, 185, 129, 0.38) !important;
      }
      html.dark-mode .text-emerald-600,
      html.dark-mode .text-emerald-700,
      html.dark-mode .text-emerald-800 {
        color: #6ee7b7 !important;
      }

      html.dark-mode .bg-rose-50,
      html.dark-mode .bg-rose-100,
      html.dark-mode .bg-red-50,
      html.dark-mode .bg-red-100,
      html.dark-mode [class*="bg-rose-50/"],
      html.dark-mode [class*="bg-red-50/"] {
        background-color: rgba(244, 63, 94, 0.18) !important;
        border-color: rgba(244, 63, 94, 0.38) !important;
      }
      html.dark-mode .text-rose-600,
      html.dark-mode .text-rose-700,
      html.dark-mode .text-rose-800,
      html.dark-mode .text-red-600,
      html.dark-mode .text-red-700 {
        color: #fda4af !important;
      }

      html.dark-mode .bg-amber-50,
      html.dark-mode .bg-amber-100,
      html.dark-mode .bg-yellow-50,
      html.dark-mode .bg-yellow-100,
      html.dark-mode [class*="bg-amber-50/"] {
        background-color: rgba(245, 158, 11, 0.18) !important;
        border-color: rgba(245, 158, 11, 0.38) !important;
      }
      html.dark-mode .text-amber-600,
      html.dark-mode .text-amber-700,
      html.dark-mode .text-amber-800,
      html.dark-mode .text-amber-900 {
        color: #fcd34d !important;
      }

      /* Escala de mapa de calor y tarjetas azules/teal */
      html.dark-mode .bg-sky-50,
      html.dark-mode .bg-blue-50,
      html.dark-mode .bg-teal-50,
      html.dark-mode .bg-cyan-50,
      html.dark-mode [class*="bg-sky-50/"],
      html.dark-mode [class*="bg-blue-50/"],
      html.dark-mode [class*="bg-teal-50/"] {
        background-color: rgba(56, 189, 248, 0.14) !important;
        border-color: rgba(56, 189, 248, 0.32) !important;
        color: #e0f2fe !important;
      }

      html.dark-mode .bg-sky-100,
      html.dark-mode .bg-blue-100,
      html.dark-mode .bg-teal-100,
      html.dark-mode .bg-cyan-100,
      html.dark-mode [class*="bg-sky-100/"],
      html.dark-mode [class*="bg-teal-100/"] {
        background-color: rgba(56, 189, 248, 0.24) !important;
        border-color: rgba(56, 189, 248, 0.42) !important;
        color: #f0f9ff !important;
      }

      html.dark-mode .bg-sky-200,
      html.dark-mode .bg-blue-200,
      html.dark-mode .bg-teal-200,
      html.dark-mode .bg-cyan-200 {
        background-color: rgba(14, 165, 233, 0.36) !important;
        color: #ffffff !important;
      }

      html.dark-mode .bg-sky-300,
      html.dark-mode .bg-blue-300,
      html.dark-mode .bg-teal-300,
      html.dark-mode .bg-cyan-300 {
        background-color: rgba(2, 132, 199, 0.52) !important;
        color: #ffffff !important;
      }

      /* Celdas del mapa de calor con estilos inline en Calendario */
      html.dark-mode #vista-calendario td[style*="background"] {
        color: #f8fafc !important;
      }
      html.dark-mode #vista-calendario td[style*="rgb(186"],
      html.dark-mode #vista-calendario td[style*="rgb(224"],
      html.dark-mode #vista-calendario td[style*="rgb(204"],
      html.dark-mode #vista-calendario td[style*="#bae6fd"],
      html.dark-mode #vista-calendario td[style*="#e0f2fe"],
      html.dark-mode #vista-calendario td[style*="#cffafe"],
      html.dark-mode #vista-calendario td[style*="#a5f3fc"] {
        background-color: rgba(14, 165, 233, 0.34) !important;
        color: #ffffff !important;
      }

      /* 7. Velocimetros SVG: textos oscuros y arcos vacios */
      html.dark-mode svg text[fill="#0f172a"],
      html.dark-mode svg text[fill="#1e293b"],
      html.dark-mode svg text[fill="#111827"],
      html.dark-mode svg text[fill="#334155"],
      html.dark-mode svg text[fill="#000"],
      html.dark-mode svg text[fill="#000000"],
      html.dark-mode svg text[fill="black"],
      html.dark-mode #vista-velocimetros svg text {
        fill: #f8fafc !important;
      }
      html.dark-mode #vista-velocimetros svg text[font-size="9"],
      html.dark-mode #vista-velocimetros svg text[font-size="10"],
      html.dark-mode #vista-velocimetros svg text[font-size="11"] {
        fill: #cbd5e1 !important;
      }
      html.dark-mode #vista-velocimetros svg text[fill*="#dc2626"],
      html.dark-mode #vista-velocimetros svg text[fill*="#e11d48"],
      html.dark-mode #vista-velocimetros svg text[fill*="#ef4444"] {
        fill: #fda4af !important;
      }
      html.dark-mode svg path[stroke="#e2e8f0"],
      html.dark-mode svg path[stroke="#f1f5f9"],
      html.dark-mode svg path[stroke="#cbd5e1"],
      html.dark-mode svg circle[stroke="#e2e8f0"] {
        stroke: #293852 !important;
      }

      /* Codigo inline */
      html.dark-mode code {
        background-color: #1e293b !important;
        color: #7dd3fc !important;
        padding: 0.1rem 0.3rem;
        border-radius: 0.25rem;
      }

      /* Scrollbars */
      html.dark-mode ::-webkit-scrollbar {
        width: 8px;
        height: 8px;
      }
      html.dark-mode ::-webkit-scrollbar-track {
        background: #0b1220;
      }
      html.dark-mode ::-webkit-scrollbar-thumb {
        background: #334155;
        border-radius: 4px;
      }
      html.dark-mode ::-webkit-scrollbar-thumb:hover {
        background: #475569;
      }

      /* Soft Eye-Comfort Light Mode */
      html:not(.dark-mode) .bg-white,
      html:not(.dark-mode) .bg-slate-50 {
        background-color: #f4f7fa;
      }
      /* Impresion / PDF siempre en claro */
      @media print {
        html.dark-mode,
        html.dark-mode body,
        html.dark-mode main,
        html.dark-mode .bg-white,
        html.dark-mode .bg-slate-50 {
          background-color: #ffffff !important;
          color: #0f172a !important;
        }
        html.dark-mode .text-slate-900,
        html.dark-mode .text-slate-800,
        html.dark-mode .text-slate-700 {
          color: #0f172a !important;
        }
        #btn-toggle-dark-mode {
          display: none !important;
        }
      }
    `;
    document.head.appendChild(style);
  }

  function actualizarGraficosTema(esOscuro) {
    try {
      if (window.Chart && window.Chart.defaults) {
        window.Chart.defaults.color = esOscuro ? '#cbd5e1' : '#334155';
        window.Chart.defaults.borderColor = esOscuro ? '#26354f' : '#e2e8f0';
      }
      if (typeof charts !== 'undefined' && charts && typeof charts === 'object') {
        Object.values(charts).forEach(ch => {
          if (!ch || typeof ch.update !== 'function') return;
          if (ch.options && ch.options.scales) {
            Object.values(ch.options.scales).forEach(sc => {
              if (sc.ticks) sc.ticks.color = esOscuro ? '#cbd5e1' : '#475569';
              if (sc.grid) sc.grid.color = esOscuro ? 'rgba(148, 163, 184, 0.14)' : 'rgba(15, 23, 42, 0.08)';
            });
          }
          if (ch.options && ch.options.plugins && ch.options.plugins.legend && ch.options.plugins.legend.labels) {
            ch.options.plugins.legend.labels.color = esOscuro ? '#e2e8f0' : '#334155';
          }
          try { ch.update('none'); } catch (_) {}
        });
      }
    } catch (_) {}
  }

  function actualizarBotonUI(esOscuro) {
    const btn = document.getElementById('btn-toggle-dark-mode');
    if (!btn) return;
    btn.innerHTML = esOscuro
      ? `${ICON_SUN}<span>Claro</span>`
      : `${ICON_MOON}<span>Oscuro</span>`;
    btn.title = esOscuro ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro';
    btn.setAttribute('aria-pressed', esOscuro ? 'true' : 'false');
  }

  function aplicarTema(esOscuro, guardar) {
    document.documentElement.classList.toggle('dark-mode', !!esOscuro);
    if (guardar) {
      try {
        localStorage.setItem(STORAGE_KEY, esOscuro ? 'dark' : 'light');
      } catch (_) {}
    }
    actualizarBotonUI(!!esOscuro);
    actualizarGraficosTema(!!esOscuro);
  }

  function toggleDarkMode() {
    const activo = document.documentElement.classList.contains('dark-mode');
    aplicarTema(!activo, true);
  }

  function inyectarBotonTema() {
    if (document.getElementById('btn-toggle-dark-mode')) return;
    const btnSync = Array.from(document.querySelectorAll('button')).find(
      b => /Sincronizar Spring/i.test(b.textContent || '')
    );
    const destino = (btnSync && btnSync.parentElement) || document.querySelector('header');
    if (!destino) return;

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = 'btn-toggle-dark-mode';
    btn.className = 'inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-300 bg-white hover:bg-slate-100 text-slate-700 text-xs font-semibold transition-colors';
    btn.addEventListener('click', toggleDarkMode);

    const exportBar = document.getElementById('tc-export-toolbar');
    if (exportBar && exportBar.parentElement === destino) {
      destino.insertBefore(btn, exportBar);
    } else if (btnSync && btnSync.parentElement === destino) {
      destino.insertBefore(btn, btnSync);
    } else {
      destino.appendChild(btn);
    }
    actualizarBotonUI(document.documentElement.classList.contains('dark-mode'));
  }

  window.toggleDarkMode = toggleDarkMode;
  window.aplicarTemaOscuro = aplicarTema;

  inyectarEstilosDarkMode();
  let temaInicial = false;
  try {
    temaInicial = localStorage.getItem(STORAGE_KEY) === 'dark';
  } catch (_) {}
  aplicarTema(temaInicial, false);

  document.addEventListener('DOMContentLoaded', () => {
    inyectarEstilosDarkMode();
    inyectarBotonTema();
    setTimeout(inyectarBotonTema, 800);
    aplicarTema(temaInicial, false);
  });
})();
