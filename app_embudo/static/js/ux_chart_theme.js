/**
 * Designer-Grade Chart.js Global Theme (Estilo Stripe / Linear)
 * - Tipografia Inter nítida y cifras tabulares
 * - Tooltips tipo tarjeta flotante de cristal (blanca en modo claro, slate en modo oscuro)
 * - Ejes sin bordes duros + cuadrículas punteadas ultra-tenues
 * - Barras redondeadas suaves y leyendas con punto circular
 */
(function () {
  function applyChartDefaults() {
    if (typeof Chart === 'undefined') return;
    const isDark = document.documentElement.classList.contains('dark-mode');

    Chart.defaults.font.family = "'Inter', system-ui, -apple-system, sans-serif";
    Chart.defaults.font.size = 11;
    Chart.defaults.color = isDark ? '#94a3b8' : '#64748b';

    if (Chart.defaults.plugins && Chart.defaults.plugins.legend) {
      Chart.defaults.plugins.legend.labels.usePointStyle = true;
      Chart.defaults.plugins.legend.labels.pointStyle = 'circle';
      Chart.defaults.plugins.legend.labels.boxWidth = 7;
      Chart.defaults.plugins.legend.labels.boxHeight = 7;
      Chart.defaults.plugins.legend.labels.padding = 14;
      Chart.defaults.plugins.legend.labels.font = {
        family: "'Inter', system-ui, sans-serif",
        size: 11.5,
        weight: '600',
      };
    }

    if (Chart.defaults.plugins && Chart.defaults.plugins.tooltip) {
      Object.assign(Chart.defaults.plugins.tooltip, {
        backgroundColor: isDark ? 'rgba(15, 23, 42, 0.96)' : 'rgba(255, 255, 255, 0.98)',
        titleColor: isDark ? '#f8fafc' : '#0f172a',
        bodyColor: isDark ? '#cbd5e1' : '#334155',
        borderColor: isDark ? 'rgba(51, 65, 85, 0.9)' : 'rgba(203, 213, 225, 0.95)',
        borderWidth: 1,
        padding: { top: 10, right: 12, bottom: 10, left: 12 },
        cornerRadius: 10,
        boxPadding: 5,
        usePointStyle: true,
        titleFont: { family: "'Inter', system-ui, sans-serif", size: 12, weight: '700' },
        bodyFont: { family: "'Inter', system-ui, sans-serif", size: 11.5, weight: '500' },
      });
    }
  }

  function polishChartConfig(cfg) {
    if (!cfg || typeof cfg !== 'object') return cfg;
    const isDark = document.documentElement.classList.contains('dark-mode');
    const gridColor = isDark ? 'rgba(51, 65, 85, 0.38)' : 'rgba(226, 232, 240, 0.72)';
    const tickColor = isDark ? '#94a3b8' : '#64748b';

    if (cfg.data && Array.isArray(cfg.data.datasets)) {
      cfg.data.datasets.forEach((ds) => {
        if ((cfg.type === 'bar' || ds.type === 'bar') && ds.borderRadius === undefined) {
          ds.borderRadius = 6;
        } else if (ds.borderRadius === 4) {
          ds.borderRadius = 6;
        }
        if ((cfg.type === 'line' || ds.type === 'line') && ds.tension === undefined) {
          ds.tension = 0.34;
        }
      });
    }

    cfg.options = cfg.options || {};
    cfg.options.scales = cfg.options.scales || {};
    Object.keys(cfg.options.scales).forEach((axisKey) => {
      const sc = cfg.options.scales[axisKey] || {};
      sc.border = Object.assign({ display: false, dash: [4, 4] }, sc.border || { display: false });
      if (sc.grid !== false) {
        sc.grid = Object.assign({}, sc.grid || {}, {
          color: (sc.grid && sc.grid.display === false) ? 'transparent' : gridColor,
          drawTicks: false,
        });
      }
      sc.ticks = Object.assign({}, sc.ticks || {}, {
        color: tickColor,
        padding: 6,
      });
      cfg.options.scales[axisKey] = sc;
    });

    cfg.options.plugins = cfg.options.plugins || {};
    cfg.options.plugins.tooltip = Object.assign(
      {
        backgroundColor: isDark ? 'rgba(15, 23, 42, 0.96)' : 'rgba(255, 255, 255, 0.98)',
        titleColor: isDark ? '#f8fafc' : '#0f172a',
        bodyColor: isDark ? '#cbd5e1' : '#334155',
        borderColor: isDark ? 'rgba(51, 65, 85, 0.9)' : 'rgba(203, 213, 225, 0.95)',
        borderWidth: 1,
        padding: { top: 10, right: 12, bottom: 10, left: 12 },
        cornerRadius: 10,
        boxPadding: 5,
        usePointStyle: true,
      },
      cfg.options.plugins.tooltip || {}
    );

    return cfg;
  }

  applyChartDefaults();

  const _origRenderChart = window.renderChart;
  if (typeof _origRenderChart === 'function') {
    window.renderChart = function (id, cfg) {
      applyChartDefaults();
      return _origRenderChart.call(this, id, polishChartConfig(cfg));
    };
  }

  // Reaplicar colores de graficos al alternar Modo Oscuro
  document.addEventListener('click', (e) => {
    if (e.target && e.target.closest('#btn-dark-mode-toggle')) {
      setTimeout(() => {
        applyChartDefaults();
        if (typeof renderTableroGeneral === 'function' && typeof lastData !== 'undefined' && lastData) {
          try { renderTableroGeneral(); } catch {}
        }
      }, 60);
    }
  });
})();
