/**
 * PULSO IA — Bot Robótico de Diagnóstico Comercial, Insights y Outliers
 * - Mascota SVG animada flotante (parpadeo, antena pulsante, halo de estado)
 * - Diagnóstico en vivo desde Spring ERP / cache local (sin APIs externas)
 * - Voz en español integrada (Web Speech API speechSynthesis)
 * - CSS autocontenido (funciona sin recompilar Tailwind)
 */
(function () {
  if (window.__pulsoBotMounted) return;
  window.__pulsoBotMounted = true;

  let _abierto = false;
  let _vozActiva = true;
  let _diag = null;
  let _hablando = false;
  let _bubbleDismissed = false;
  let _escuchando = false;
  let _ultimoContextoZona = '';
  let _vozSeleccionadaURI = localStorage.getItem('pb_neural_voice') || 'es-PE-CamilaNeural';
  let _audioActual = null;
  let _vozReqSeq = 0;
  let _chatLimpiado = sessionStorage.getItem('pb_chat_cleared') === '1';
  let _sseSource = null;
  let _ssePeriodo = '';
  let _sseReconnectTimer = null;
  let _sseConectado = false;
  const _bcLive = (typeof BroadcastChannel !== 'undefined') ? new BroadcastChannel('tracto_pulso_bot_live') : null;
  const _audioCache = new Map();
  const _diagCache = new Map();

  // Voces Neurales HD (tipo Siri / humanas, via edge-tts en /api/bot/voz)
  const _VOCES_NEURALES = [
    { id: 'es-PE-CamilaNeural', nombre: 'Camila — Perú (Natural HD ⭐)' },
    { id: 'es-MX-DaliaNeural', nombre: 'Dalia — México (Estilo Siri)' },
    { id: 'es-CO-SalomeNeural', nombre: 'Salomé — Colombia (Juvenil)' },
    { id: 'es-AR-ElenaNeural', nombre: 'Elena — Argentina (Cálida)' },
    { id: 'es-ES-ElviraNeural', nombre: 'Elvira — España (Ejecutiva)' },
  ];

  // Fallback local (si se pierde red hacia /api/bot/voz)
  const _VOCES_FEM_PRIORIDAD = [
    'camila', 'salome', 'salomé', 'dalia', 'sofia', 'sofía', 'valentina',
    'elena', 'elvira', 'paulina', 'sabina', 'laura', 'helena', 'monica', 'mónica',
    'google español', 'female', 'mujer'
  ];
  const _VOCES_MASC_PENALIZAR = [
    'jorge', 'pablo', 'alvaro', 'álvaro', 'diego', 'raul', 'raúl', 'carlos',
    'miguel', 'alex', 'mateo', 'tomas', 'alonso', 'male', 'hombre'
  ];

  function _obtenerVocesEs() {
    if (!('speechSynthesis' in window)) return [];
    const todas = window.speechSynthesis.getVoices() || [];
    const es = todas.filter(v => /^es([-_]|$)/i.test(v.lang || '') || /spanish|español/i.test(v.name || ''));
    return es.sort((a, b) => _puntuarVoz(b) - _puntuarVoz(a));
  }

  function _puntuarVoz(v) {
    const n = `${v.name || ''} ${v.voiceURI || ''}`.toLowerCase();
    let sc = 0;
    if (/natural|neural|online|premium|enhanced/i.test(n)) sc += 50;
    if (/es[-_]pe/i.test(v.lang || '')) sc += 18;
    else if (/es[-_](mx|co|us|cl|ar)/i.test(v.lang || '')) sc += 12;
    _VOCES_FEM_PRIORIDAD.forEach((p, idx) => {
      if (n.includes(p)) sc += (40 - Math.min(idx, 25));
    });
    _VOCES_MASC_PENALIZAR.forEach(m => {
      if (n.includes(m)) sc -= 60;
    });
    return sc;
  }

  function _elegirMejorVoz() {
    const voces = _obtenerVocesEs();
    return voces.length ? voces[0] : null;
  }

  function _llenarSelectorVoces() {
    const sel = document.getElementById('pb-voice-select');
    if (!sel) return;
    sel.innerHTML = _VOCES_NEURALES.map(v => {
      const selAttr = (v.id === _vozSeleccionadaURI) ? 'selected' : '';
      return `<option value="${_esc(v.id)}" ${selAttr}>${_esc(v.nombre)}</option>`;
    }).join('');
  }

  function _fmtUsd(v) {
    const n = Number(v || 0);
    return Math.abs(n) >= 1000
      ? '$' + Math.round(n).toLocaleString('en-US')
      : '$' + n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  // Generador instantaneo de configuraciones Chart.js dentro del chat
  const _PB_TOOLTIP = {
    backgroundColor: 'rgba(15, 23, 42, 0.96)',
    titleColor: '#F8FAFC',
    bodyColor: '#E2E8F0',
    borderColor: 'rgba(56, 189, 248, 0.35)',
    borderWidth: 1,
    padding: 9,
    cornerRadius: 8,
  };

  function _crearSpecGrafico(tipo, diag) {
    if (!diag) return null;
    const k = diag.kpis || {};
    const per = diag.periodo || '';
    const zColors = { CENTRO: '#2563EB', NORTE: '#0D9488', SUR: '#F59E0B' };
    const pal = ['#2563EB', '#0D9488', '#F59E0B', '#8B5CF6', '#E11D48', '#64748B'];

    if (tipo === 'zona_pie') {
      const zs = diag.zonas || [];
      if (!zs.length) return null;
      return {
        titulo: `Ventas por Zona (${per})`,
        tipo: 'doughnut',
        config: {
          type: 'doughnut',
          data: {
            labels: zs.map(z => z.zona),
            datasets: [{
              data: zs.map(z => Number(z.venta_usd || 0)),
              backgroundColor: zs.map((z, i) => zColors[z.zona] || pal[i % pal.length]),
              borderColor: '#FFFFFF',
              borderWidth: 2,
            }],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: '52%',
            plugins: {
              legend: { position: 'bottom', labels: { boxWidth: 10, font: { size: 10, weight: '700' }, color: '#0F172A' } },
              tooltip: Object.assign({}, _PB_TOOLTIP, {
                callbacks: { label: (ctx) => ` ${ctx.label}: ${_fmtUsd(ctx.parsed)} (${zs[ctx.dataIndex].avance_pct}% meta)` },
              }),
            },
          },
        },
      };
    }

    if (tipo === 'zona_vs_meta') {
      const zs = diag.zonas || [];
      if (!zs.length) return null;
      return {
        titulo: `Avance vs. Meta por Zona (${per})`,
        tipo: 'bar',
        config: {
          type: 'bar',
          data: {
            labels: zs.map(z => z.zona),
            datasets: [
              { label: 'Vendido USD', data: zs.map(z => Number(z.venta_usd || 0)), backgroundColor: '#2563EB', borderRadius: 4 },
              { label: 'Meta USD', data: zs.map(z => Number(z.meta_usd || 0)), backgroundColor: '#CBD5E1', borderRadius: 4 },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: { position: 'bottom', labels: { boxWidth: 10, font: { size: 10, weight: '700' }, color: '#0F172A' } },
              tooltip: Object.assign({}, _PB_TOOLTIP, {
                callbacks: { label: (ctx) => ` ${ctx.dataset.label}: ${_fmtUsd(ctx.parsed.y)}` },
              }),
            },
            scales: {
              x: { grid: { display: false }, ticks: { font: { size: 10, weight: '700' }, color: '#0F172A' } },
              y: { beginAtZero: true, ticks: { font: { size: 9.5 }, color: '#475569', callback: (v) => '$' + Math.round(v / 1000) + 'k' } },
            },
          },
        },
      };
    }

    if (tipo === 'tendencia_diaria') {
      const sd = diag.serie_diaria || [];
      if (!sd.length) return null;
      return {
        titulo: `Tendencia Diaria de Ventas (${per})`,
        tipo: 'line',
        config: {
          type: 'line',
          data: {
            labels: sd.map(d => d.label),
            datasets: [{
              label: 'Venta Diaria (USD)',
              data: sd.map(d => Number(d.venta_usd || 0)),
              borderColor: '#0284C7',
              backgroundColor: 'rgba(2, 132, 199, 0.16)',
              borderWidth: 2.2,
              pointRadius: 3,
              fill: true,
              tension: 0.25,
            }],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: { display: false },
              tooltip: Object.assign({}, _PB_TOOLTIP, {
                callbacks: {
                  title: (items) => sd[items[0].dataIndex]?.fecha || '',
                  label: (ctx) => ` Venta: ${_fmtUsd(ctx.parsed.y)}`,
                },
              }),
            },
            scales: {
              x: { grid: { display: false }, ticks: { font: { size: 9 }, color: '#475569' } },
              y: { beginAtZero: true, ticks: { font: { size: 9.5 }, color: '#475569', callback: (v) => '$' + Math.round(v / 1000) + 'k' } },
            },
          },
        },
      };
    }

    if (tipo === 'asesores_riesgo') {
      const ar = (diag.asesores_riesgo || []).slice(0, 6);
      if (!ar.length) return null;
      return {
        titulo: `Asesores bajo ritmo (${diag.ritmo_esperado_pct}% esp.)`,
        tipo: 'bar',
        config: {
          type: 'bar',
          data: {
            labels: ar.map(a => a.asesor.split(' ').slice(0, 2).join(' ')),
            datasets: [{
              label: 'Avance %',
              data: ar.map(a => Number(a.avance_pct || 0)),
              backgroundColor: ar.map(a => a.gap_ritmo_pct < -20 ? '#E11D48' : '#F59E0B'),
              borderRadius: 4,
            }],
          },
          options: {
            indexAxis: 'y',
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: { display: false },
              tooltip: Object.assign({}, _PB_TOOLTIP, {
                callbacks: { label: (ctx) => ` ${ctx.parsed.x}% (${_fmtUsd(ar[ctx.dataIndex].venta_usd)} / ${_fmtUsd(ar[ctx.dataIndex].meta_usd)})` },
              }),
            },
            scales: {
              x: { beginAtZero: true, max: Math.max(100, ...ar.map(a => a.avance_pct)), ticks: { font: { size: 9.5 }, callback: (v) => v + '%' } },
              y: { grid: { display: false }, ticks: { font: { size: 10, weight: '600' }, color: '#0F172A' } },
            },
          },
        },
      };
    }

    if (tipo === 'asesores_lideres') {
      const ae = (diag.asesores_estrella || []).slice(0, 5);
      if (!ae.length) return null;
      return {
        titulo: `Top Asesores Líderes (${per})`,
        tipo: 'bar',
        config: {
          type: 'bar',
          data: {
            labels: ae.map(a => a.asesor.split(' ').slice(0, 2).join(' ')),
            datasets: [{ label: 'Avance %', data: ae.map(a => Number(a.avance_pct || 0)), backgroundColor: '#10B981', borderRadius: 4 }],
          },
          options: {
            indexAxis: 'y',
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: { display: false },
              tooltip: Object.assign({}, _PB_TOOLTIP, {
                callbacks: { label: (ctx) => ` ${ctx.parsed.x}% (${_fmtUsd(ae[ctx.dataIndex].venta_usd)})` },
              }),
            },
            scales: {
              x: { beginAtZero: true, ticks: { font: { size: 9.5 }, callback: (v) => v + '%' } },
              y: { grid: { display: false }, ticks: { font: { size: 10, weight: '600' }, color: '#0F172A' } },
            },
          },
        },
      };
    }

    if (tipo === 'top_clientes') {
      const tc = (diag.top_clientes || []).slice(0, 5);
      if (!tc.length) return null;
      return {
        titulo: `Top 5 Clientes — Pareto (${k.concentracion_top3_pct || 0}% Top 3)`,
        tipo: 'bar',
        config: {
          type: 'bar',
          data: {
            labels: tc.map(c => c.cliente.length > 18 ? c.cliente.slice(0, 18) + '…' : c.cliente),
            datasets: [{ label: 'Venta USD', data: tc.map(c => Number(c.monto_usd || 0)), backgroundColor: '#074F69', borderRadius: 4 }],
          },
          options: {
            indexAxis: 'y',
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: { display: false },
              tooltip: Object.assign({}, _PB_TOOLTIP, {
                callbacks: { label: (ctx) => ` ${_fmtUsd(ctx.parsed.x)} (${tc[ctx.dataIndex].pct}%)` },
              }),
            },
            scales: {
              x: { beginAtZero: true, ticks: { font: { size: 9.5 }, callback: (v) => '$' + Math.round(v / 1000) + 'k' } },
              y: { grid: { display: false }, ticks: { font: { size: 9.5, weight: '600' }, color: '#0F172A' } },
            },
          },
        },
      };
    }

    if (tipo === 'churn_riesgo') {
      const ch = (diag.clientes_churn || []).slice(0, 6);
      if (!ch.length) return null;
      return {
        titulo: `Clientes en Riesgo de Fuga (Días sin comprar vs. Frecuencia)`,
        tipo: 'bar',
        config: {
          type: 'bar',
          data: {
            labels: ch.map(c => c.cliente.length > 18 ? c.cliente.slice(0, 18) + '…' : c.cliente),
            datasets: [
              { label: 'Días sin comprar', data: ch.map(c => c.dias_sin_comprar), backgroundColor: ch.map(c => c.riesgo === 'CRITICO' ? '#E11D48' : '#F59E0B'), borderRadius: 4 },
              { label: 'Frecuencia usual', data: ch.map(c => c.frecuencia_dias), backgroundColor: '#CBD5E1', borderRadius: 4 },
            ],
          },
          options: {
            indexAxis: 'y',
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: { position: 'bottom', labels: { boxWidth: 10, font: { size: 10, weight: '700' }, color: '#0F172A' } },
              tooltip: Object.assign({}, _PB_TOOLTIP, {
                callbacks: {
                  label: (ctx) => ` ${ctx.dataset.label}: ${ctx.parsed.x} días`,
                  afterBody: (items) => {
                    const c = ch[items[0].dataIndex];
                    return `Ratio: ${c.ratio_fuga}× · Est./mes: ${_fmtUsd(c.venta_mensual_est_usd)}`;
                  },
                },
              }),
            },
            scales: {
              x: { beginAtZero: true, ticks: { font: { size: 9.5 }, callback: (v) => v + 'd' } },
              y: { grid: { display: false }, ticks: { font: { size: 9.5, weight: '600' }, color: '#0F172A' } },
            },
          },
        },
      };
    }

    if (tipo === 'precios_bajos_hoy') {
      const hv = diag.hoy || {};
      const pb = hv.precios_bajos || {};
      const items = (pb.items || []).slice(0, 6);
      if (!items.length) return null;
      const verCosto = Boolean(pb.puede_ver_costo);
      const datasets = [
        {
          label: 'Precio Vendido Hoy',
          data: items.map(it => Number(it.precio_vendido_usd || 0)),
          backgroundColor: '#E11D48',
          borderRadius: 4,
        },
        {
          label: 'Precio Mínimo / Ref.',
          data: items.map(it => Number(it.precio_minimo_usd || it.precio_lista_usd || 0)),
          backgroundColor: '#0284C7',
          borderRadius: 4,
        },
      ];
      if (verCosto) {
        datasets.push({
          label: 'Costo Techo',
          data: items.map(it => Number(it.costo_techo_usd || 0)),
          backgroundColor: '#94A3B8',
          borderRadius: 4,
        });
      }
      return {
        titulo: `Repuestos con Precio Bajo HOY (${hv.fecha || 'Hoy'}) — USD Unitario`,
        tipo: 'bar',
        config: {
          type: 'bar',
          data: {
            labels: items.map(it => it.sku),
            datasets,
          },
          options: {
            indexAxis: 'y',
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: { position: 'bottom', labels: { boxWidth: 10, font: { size: 9.5, weight: '700' }, color: '#0F172A' } },
              tooltip: Object.assign({}, _PB_TOOLTIP, {
                callbacks: {
                  title: (ctxItems) => {
                    const it = items[ctxItems[0].dataIndex];
                    return `${it.sku} — ${it.descripcion}`;
                  },
                  label: (ctx) => ` ${ctx.dataset.label}: ${_fmtUsd(ctx.parsed.x)}`,
                  afterBody: (ctxItems) => {
                    const it = items[ctxItems[0].dataIndex];
                    return `${it.motivo} · ${it.asesor} (${it.doc})`;
                  },
                },
              }),
            },
            scales: {
              x: { beginAtZero: true, ticks: { font: { size: 9.5 }, callback: (v) => '$' + Math.round(v) } },
              y: { grid: { display: false }, ticks: { font: { size: 9.5, weight: '700' }, color: '#0F172A' } },
            },
          },
        },
      };
    }

    if (tipo === 'hoy_horas') {
      const hv = diag.hoy || {};
      const ph = hv.por_hora_hoy || [];
      if (!ph.length) return null;
      return {
        titulo: `Ventas EN VIVO por Hora — ${hv.fecha || 'Hoy'} (${_fmtUsd(hv.venta_neta_usd || 0)})`,
        tipo: 'bar',
        config: {
          type: 'bar',
          data: {
            labels: ph.map(h => h.hora.slice(0, 2) + 'h'),
            datasets: [{
              label: 'Facturado Neto (USD)',
              data: ph.map(h => Number(h.venta_usd || 0)),
              backgroundColor: ph.map(h => Number(h.venta_usd || 0) >= 0 ? '#0284C7' : '#E11D48'),
              borderRadius: 4,
            }],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: { display: false },
              tooltip: Object.assign({}, _PB_TOOLTIP, {
                callbacks: {
                  title: (items) => `Hora ${ph[items[0].dataIndex]?.hora || ''}`,
                  label: (ctx) => ` Neto: ${_fmtUsd(ctx.parsed.y)} (${ph[ctx.dataIndex]?.facturas || 0} fac.)`,
                },
              }),
            },
            scales: {
              x: { grid: { display: false }, ticks: { font: { size: 9.5, weight: '700' }, color: '#0F172A' } },
              y: { beginAtZero: true, ticks: { font: { size: 9.5 }, color: '#475569', callback: (v) => '$' + Math.round(v).toLocaleString('en-US') } },
            },
          },
        },
      };
    }

    if (tipo === 'nc_sedes') {
      const ss = (diag.sedes_nc_alta || []).slice(0, 5);
      if (!ss.length) return null;
      return {
        titulo: `Tasa de Notas de Crédito por Sede (%)`,
        tipo: 'bar',
        config: {
          type: 'bar',
          data: {
            labels: ss.map(s => s.sede),
            datasets: [{ label: 'Tasa NC %', data: ss.map(s => Number(s.tasa_nc_pct || 0)), backgroundColor: '#E11D48', borderRadius: 4 }],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: { display: false },
              tooltip: Object.assign({}, _PB_TOOLTIP, {
                callbacks: { label: (ctx) => ` ${ctx.parsed.y}% (${ss[ctx.dataIndex].nc_cnt} NC · ${_fmtUsd(ss[ctx.dataIndex].nc_usd)})` },
              }),
            },
            scales: {
              x: { grid: { display: false }, ticks: { font: { size: 10, weight: '600' }, color: '#0F172A' } },
              y: { beginAtZero: true, ticks: { font: { size: 9.5 }, callback: (v) => v + '%' } },
            },
          },
        },
      };
    }
    return null;
  }

  function _descargarPngGrafico(canvas, titulo) {
    if (!canvas) return;
    const out = document.createElement('canvas');
    const pad = 24;
    out.width = Math.max(canvas.width, 640) + pad * 2;
    out.height = Math.max(canvas.height, 340) + 74;
    const ctx = out.getContext('2d');
    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(0, 0, out.width, out.height);
    ctx.fillStyle = '#0F172A';
    ctx.font = 'bold 18px Inter, Segoe UI, sans-serif';
    ctx.fillText(titulo || 'PULSO IA', pad, 34);
    ctx.fillStyle = '#64748B';
    ctx.font = '12px Inter, Segoe UI, sans-serif';
    ctx.fillText('Generado por PULSO IA · Tracto Pulso', pad, 54);
    ctx.drawImage(canvas, pad, 66, out.width - pad * 2, out.height - 84);
    const a = document.createElement('a');
    a.download = `PulsoIA_${String(titulo || 'grafico').replace(/[^a-z0-9]+/gi, '_')}.png`;
    a.href = out.toDataURL('image/png');
    a.click();
  }

  function _ampliarGraficoModal(spec) {
    if (!spec || typeof Chart === 'undefined') return;
    let ov = document.getElementById('pb-chart-modal');
    if (ov) ov.remove();
    ov = document.createElement('div');
    ov.id = 'pb-chart-modal';
    ov.style.cssText = 'position:fixed;inset:0;z-index:260;background:rgba(2,6,23,0.72);display:flex;align-items:center;justify-content:center;padding:20px;font-family:Inter,system-ui,sans-serif;';
    ov.innerHTML = `
      <div style="background:#FFFFFF;border-radius:16px;width:100%;max-width:780px;padding:18px 20px;box-shadow:0 24px 64px rgba(0,0,0,0.45);display:flex;flex-direction:column;gap:12px;">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:10px;border-bottom:1px solid #E2E8F0;padding-bottom:10px;">
          <div>
            <h3 style="margin:0;font-size:15px;font-weight:800;color:#0F172A;">${_esc(spec.titulo)}</h3>
            <p style="margin:2px 0 0;font-size:11px;color:#64748B;">Generado en vivo por Pulso IA · Listo para presentación</p>
          </div>
          <div style="display:flex;gap:6px;">
            <button type="button" id="pb-cm-png" style="background:#074F69;color:#FFF;border:none;border-radius:8px;padding:6px 12px;font-size:11.5px;font-weight:700;cursor:pointer;">⬇ Descargar PNG</button>
            <button type="button" id="pb-cm-close" style="background:#F1F5F9;color:#0F172A;border:1px solid #CBD5E1;border-radius:8px;padding:6px 12px;font-size:11.5px;font-weight:700;cursor:pointer;">Cerrar</button>
          </div>
        </div>
        <div style="position:relative;height:390px;width:100%;"><canvas id="pb-cm-canvas"></canvas></div>
      </div>
    `;
    document.body.appendChild(ov);
    const cv = document.getElementById('pb-cm-canvas');
    const chartBig = new Chart(cv.getContext('2d'), spec.config);
    document.getElementById('pb-cm-png').onclick = () => _descargarPngGrafico(cv, spec.titulo);
    const cerrar = () => { try { chartBig.destroy(); } catch (_) {} ov.remove(); };
    document.getElementById('pb-cm-close').onclick = cerrar;
    ov.onclick = (e) => { if (e.target === ov) cerrar(); };
  }

  // Generador de Tarjeta Visual Ejecutiva (PNG listo para WhatsApp / Gerencia)
  function _generarBriefingDataUrl(diag) {
    const k = diag.kpis || {};
    const cv = document.createElement('canvas');
    cv.width = 1080;
    cv.height = 1040;
    const ctx = cv.getContext('2d');

    const _rr = (x, y, w, h, r) => {
      ctx.beginPath();
      ctx.moveTo(x + r, y);
      ctx.arcTo(x + w, y, x + w, y + h, r);
      ctx.arcTo(x + w, y + h, x, y + h, r);
      ctx.arcTo(x, y + h, x, y, r);
      ctx.arcTo(x, y, x + w, y, r);
      ctx.closePath();
    };

    // Fondo corporativo degradado oscuro
    const bg = ctx.createLinearGradient(0, 0, 1080, 1040);
    bg.addColorStop(0, '#020617');
    bg.addColorStop(0.55, '#0B192C');
    bg.addColorStop(1, '#074F69');
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, 1080, 1040);

    // Subtle grid glow
    ctx.fillStyle = 'rgba(56, 189, 248, 0.08)';
    ctx.beginPath(); ctx.arc(930, 110, 220, 0, Math.PI * 2); ctx.fill();

    // Header
    ctx.fillStyle = '#38BDF8';
    ctx.font = 'bold 20px Inter, Segoe UI, sans-serif';
    ctx.fillText('TRACTO PULSO · BRIEFING EJECUTIVO IA', 58, 72);
    ctx.fillStyle = '#FFFFFF';
    ctx.font = 'bold 42px Inter, Segoe UI, sans-serif';
    ctx.fillText(`Corte ${diag.periodo} (Día ${diag.dia_corte}/${diag.dias_mes})`, 58, 124);
    const hv = diag.hoy || {};
    ctx.fillStyle = '#6EE7B7';
    ctx.font = 'bold 19px Inter, Segoe UI, sans-serif';
    ctx.fillText(`EN VIVO HOY (${hv.fecha || 'Hoy'}): ${_fmtUsd(hv.venta_neta_usd || 0)} (${hv.facturas || 0} fac.)  ·  ${hv.cotizaciones_hoy || 0} cotiz.  ·  ${hv.pedidos_hoy || 0} ped.  ·  Esp. mes: ${diag.ritmo_esperado_pct}%`, 58, 160);

    // Anillo Score Salud Comercial
    const estColor = diag.estado === 'SALUDABLE' ? '#10B981' : (diag.estado === 'CRITICO' ? '#F43F5E' : '#F59E0B');
    ctx.save();
    ctx.beginPath(); ctx.arc(938, 112, 68, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(15, 23, 42, 0.85)'; ctx.fill();
    ctx.lineWidth = 10; ctx.strokeStyle = 'rgba(148, 163, 184, 0.2)'; ctx.stroke();
    ctx.beginPath();
    ctx.arc(938, 112, 68, -Math.PI / 2, -Math.PI / 2 + (Math.PI * 2 * Math.max(0.05, (diag.score || 0) / 100)));
    ctx.lineWidth = 10; ctx.lineCap = 'round'; ctx.strokeStyle = estColor; ctx.stroke();
    ctx.fillStyle = '#FFFFFF'; ctx.font = 'bold 38px Inter, Segoe UI, sans-serif'; ctx.textAlign = 'center';
    ctx.fillText(String(diag.score ?? '--'), 938, 120);
    ctx.fillStyle = estColor; ctx.font = 'bold 13px Inter, Segoe UI, sans-serif';
    ctx.fillText(diag.estado || 'ATENCION', 938, 146);
    ctx.restore();

    // 4 KPI cards
    const kpiCards = [
      { lbl: 'FACTURADO NETO (USD)', val: _fmtUsd(k.venta_mes_usd || 0), sub: `Meta: ${_fmtUsd(k.meta_mes_usd || 0)} (${k.avance_pct || 0}%)`, col: '#38BDF8' },
      { lbl: 'PROYECCIÓN CIERRE', val: _fmtUsd(k.proyeccion_cierre_usd || 0), sub: `${k.proyeccion_pct || 0}% de meta · ${_fmtUsd(k.ritmo_diario_actual_usd || 0)}/día`, col: (k.proyeccion_pct || 0) >= 100 ? '#10B981' : '#F59E0B' },
      { lbl: 'NOTAS DE CRÉDITO', val: `${k.tasa_nc_pct || 0}%`, sub: `${k.notas_credito || 0} NC · ${_fmtUsd(k.monto_nc_usd || 0)}`, col: (k.tasa_nc_pct || 0) >= 3.5 ? '#F43F5E' : '#34D399' },
      { lbl: 'RIESGO DE FUGA (CHURN)', val: `${k.churn_count || 0} cli.`, sub: `~${_fmtUsd(k.churn_valor_riesgo_usd || 0)}/mes en riesgo`, col: '#FB7185' },
    ];
    kpiCards.forEach((c, idx) => {
      const colI = idx % 2;
      const rowI = Math.floor(idx / 2);
      const x = 58 + colI * 492;
      const y = 200 + rowI * 148;
      _rr(x, y, 472, 128, 16);
      ctx.fillStyle = 'rgba(255, 255, 255, 0.08)';
      ctx.fill();
      ctx.lineWidth = 1.5;
      ctx.strokeStyle = 'rgba(255, 255, 255, 0.14)';
      ctx.stroke();
      ctx.fillStyle = c.col;
      ctx.font = 'bold 16px Inter, Segoe UI, sans-serif';
      ctx.fillText(c.lbl, x + 24, y + 36);
      ctx.fillStyle = '#FFFFFF';
      ctx.font = 'bold 38px Inter, Segoe UI, sans-serif';
      ctx.fillText(c.val, x + 24, y + 82);
      ctx.fillStyle = '#CBD5E1';
      ctx.font = '18px Inter, Segoe UI, sans-serif';
      ctx.fillText(c.sub, x + 24, y + 110);
    });

    // Bloque Avance por Zonas
    _rr(58, 506, 964, 210, 16);
    ctx.fillStyle = 'rgba(15, 23, 42, 0.6)'; ctx.fill();
    ctx.strokeStyle = 'rgba(148, 163, 184, 0.25)'; ctx.stroke();
    ctx.fillStyle = '#E2E8F0'; ctx.font = 'bold 20px Inter, Segoe UI, sans-serif';
    ctx.fillText('AVANCE POR ZONA VS. META', 86, 544);
    const zonas = diag.zonas || [];
    zonas.slice(0, 3).forEach((z, i) => {
      const y = 580 + i * 44;
      ctx.fillStyle = '#FFFFFF'; ctx.font = 'bold 20px Inter, Segoe UI, sans-serif';
      ctx.fillText(z.zona, 86, y + 16);
      _rr(210, y + 2, 500, 18, 9);
      ctx.fillStyle = 'rgba(148, 163, 184, 0.22)'; ctx.fill();
      const fillW = Math.max(12, Math.min(500, (z.avance_pct / 100) * 500));
      _rr(210, y + 2, fillW, 18, 9);
      ctx.fillStyle = z.estado === 'OK' ? '#10B981' : (z.estado === 'CRITICO' ? '#F43F5E' : '#F59E0B');
      ctx.fill();
      ctx.fillStyle = '#E2E8F0'; ctx.font = 'bold 18px Inter, Segoe UI, sans-serif';
      ctx.fillText(`${z.avance_pct.toFixed(1)}%  (${_fmtUsd(z.venta_usd)} / ${_fmtUsd(z.meta_usd)})`, 730, y + 17);
    });

    // Bloque Alerta Temprana de Fuga + Top Acciones
    _rr(58, 738, 964, 224, 16);
    ctx.fillStyle = 'rgba(15, 23, 42, 0.65)'; ctx.fill();
    ctx.strokeStyle = 'rgba(244, 63, 94, 0.35)'; ctx.stroke();
    ctx.fillStyle = '#FDA4AF'; ctx.font = 'bold 20px Inter, Segoe UI, sans-serif';
    ctx.fillText('CLIENTES PRIORITARIOS EN RIESGO DE FUGA & HALLAZGOS', 86, 776);
    const chTop = (diag.clientes_churn || []).slice(0, 3);
    let yy = 814;
    if (chTop.length) {
      chTop.forEach(c => {
        ctx.fillStyle = '#FFFFFF'; ctx.font = 'bold 19px Inter, Segoe UI, sans-serif';
        ctx.fillText(`• ${c.cliente}`, 86, yy);
        ctx.fillStyle = '#CBD5E1'; ctx.font = '18px Inter, Segoe UI, sans-serif';
        ctx.fillText(`cada ${c.frecuencia_dias}d · lleva ${c.dias_sin_comprar}d (${c.riesgo}) · ${c.asesor}`, 510, yy);
        yy += 38;
      });
    } else {
      ctx.fillStyle = '#6EE7B7'; ctx.font = '19px Inter, Segoe UI, sans-serif';
      ctx.fillText('• Excelente: no se detectaron clientes con fuga temprana hoy.', 86, yy);
      yy += 38;
    }
    const hTop = (diag.hallazgos || []).find(h => h.tipo !== 'OK');
    if (hTop) {
      ctx.fillStyle = '#BAE6FD'; ctx.font = 'bold 18px Inter, Segoe UI, sans-serif';
      const lineTxt = `Foco IA: ${hTop.titulo} — ${hTop.accion}`;
      ctx.fillText(lineTxt.slice(0, 88), 86, yy + 14);
    }

    // Footer
    ctx.fillStyle = '#64748B'; ctx.font = '16px Inter, Segoe UI, sans-serif';
    ctx.fillText(`TRACTO CAMIONES USA  ·  Emitido ${new Date().toLocaleString('es-PE')}  ·  Confidencial Gerencia`, 58, 1004);

    return cv.toDataURL('image/png');
  }

  function _emitirBriefing(diag) {
    if (!diag) return;
    const dataUrl = _generarBriefingDataUrl(diag);
    const voz = diag.briefing_texto_voz || diag.texto_voz || '';
    const box = document.getElementById('pb-messages');
    if (!box) return;
    _quitarEmptyStateSiExiste();
    const div = document.createElement('div');
    div.className = 'pb-msg-bot';
    div.style.width = '96%';
    div.innerHTML = `
      <div><strong>Briefing Ejecutivo Diario (${_esc(diag.periodo)})</strong> — listo para compartir por WhatsApp con Gerencia ✨</div>
      <div style="margin-top:8px;border-radius:10px;overflow:hidden;border:1px solid #CBD5E1;background:#020617;">
        <img src="${dataUrl}" alt="Briefing Ejecutivo" style="width:100%;height:auto;display:block;" />
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;">
        <a href="${dataUrl}" download="Briefing_TractoPulso_${_esc(diag.periodo)}.png" style="background:#074F69;color:#FFFFFF;text-decoration:none;border-radius:8px;padding:6px 11px;font-size:11px;font-weight:700;display:inline-flex;align-items:center;gap:4px;">⬇ Descargar PNG (WhatsApp)</a>
        <button type="button" class="pb-bf-play" style="background:#E0F2FE;color:#075985;border:1px solid #BAE6FD;border-radius:8px;padding:6px 11px;font-size:11px;font-weight:700;cursor:pointer;">🔊 Escuchar Briefing</button>
      </div>
    `;
    div.querySelector('.pb-bf-play').onclick = () => _hablar(voz);
    _adjuntarBotonEliminarBurbuja(div);
    box.appendChild(div);
    box.scrollTop = box.scrollHeight;
    if (_vozActiva && voz) _hablar(voz);
  }

  // Motor local de 0 ms para chips, graficos y preguntas frecuentes (sin round-trip de red)
  function _responderLocal(pregunta, diag) {
    if (!diag) return null;
    const q = String(pregunta || '').toLowerCase();
    const k = diag.kpis || {};
    let tarjetas = [];

    // BRIEFING EJECUTIVO (audio + tarjeta PNG descargable)
    if (/briefing|reporte diario|tarjeta|para gerencia|para whatsapp/.test(q)) {
      return { esBriefing: true };
    }

    // REPUESTOS VENDIDOS HOY CON PRECIOS DEMASIADO BAJOS (lista + grafico)
    if (/precio.*bajo|repuesto.*bajo|bajo m[ií]nimo|bajo costo|mal vendido|margen bajo|descuento.*alto|demasiado bajo/.test(q)) {
      const hv = diag.hoy || {};
      const pb = hv.precios_bajos || {};
      const items = pb.items || [];
      const verC = Boolean(pb.puede_ver_costo);

      if (/gr[aá]fic|chart|barras|compar/.test(q)) {
        const sp = _crearSpecGrafico('precios_bajos_hoy', diag);
        return {
          respuesta: sp
            ? `Gráfico comparativo de **Repuestos vendidos HOY con precio demasiado bajo** (${hv.fecha || 'Hoy'}):`
            : 'No hay alertas de precios bajos en las ventas de hoy para graficar.',
          texto_voz: sp
            ? 'Aquí tienes el comparativo del precio vendido hoy frente al precio mínimo autorizado.'
            : 'No hay alertas de precios bajos hoy.',
          chartSpec: sp,
          sugerencias: ['💸 Precios bajos hoy', '⚡ Hoy en vivo', '🕒 Últimas ventas de hoy'],
        };
      }

      if (!items.length) {
        return {
          respuesta: `¡Excelente! En **${hv.fecha || 'hoy'}** no detecté repuestos facturados por debajo del precio mínimo ni con margen crítico.`,
          texto_voz: 'Excelente, hoy no detecté repuestos vendidos con precio demasiado bajo.',
          tarjetas: [],
          sugerencias: ['⚡ Hoy en vivo', '🕒 Últimas ventas de hoy', '📊 Gráfico de hoy por hora'],
        };
      }

      const it0 = items[0];
      return {
        respuesta: `**💸 Detecté ${pb.total_alertas} repuesto(s) vendidos HOY (${hv.fecha}) con precio demasiado bajo** ` +
          `(**${pb.bajo_minimo_cnt || 0}** bajo precio mínimo${verC && pb.bajo_costo_cnt ? ` · **${pb.bajo_costo_cnt} BAJO COSTO**` : ''}` +
          `${pb.fuga_bajo_minimo_usd > 0 ? ` · Fuga vs. mínimo: **${_fmtUsd(pb.fuga_bajo_minimo_usd)}**` : ''}):`,
        texto_voz: `Detecté ${pb.total_alertas} repuestos vendidos hoy con precio muy bajo. El primero es ${it0.sku}, vendido por ${it0.asesor} a ${_fmtUsd(it0.precio_vendido_usd)}${it0.precio_minimo_usd ? ` frente a un mínimo de ${_fmtUsd(it0.precio_minimo_usd)}` : ''}.`,
        tarjetas: items.slice(0, 8).map(it => ({
          categoria: it.severidad === 'CRITICO' ? 'CRITICO' : 'ALERTA',
          titulo: `${it.sku} · Vendido ${_fmtUsd(it.precio_vendido_usd)}${it.precio_minimo_usd ? ` vs Mín. ${_fmtUsd(it.precio_minimo_usd)}` : ''}${verC && it.margen_pct != null ? ` · Mg ${it.margen_pct}%` : ''}`,
          sub: `${it.motivo}${verC && it.costo_techo_usd ? ` · Costo techo ${_fmtUsd(it.costo_techo_usd)}` : ''}${it.precio_lista_usd ? ` · Lista ${_fmtUsd(it.precio_lista_usd)}` : ''} · Cant. ${it.cantidad} · ${it.doc} (${it.hora}) · ${it.asesor} (${it.sede})`,
        })),
        sugerencias: ['📊 Gráfico precios bajos hoy', '⚡ Hoy en vivo', '🕒 Últimas ventas de hoy'],
      };
    }

    // GRAFICO EN VIVO DE HOY POR HORA
    if ((/gr[aá]fic|chart|barras|curva/.test(q)) && (/\bhoy\b|por hora|en vivo/.test(q))) {
      const sp = _crearSpecGrafico('hoy_horas', diag);
      const hv = diag.hoy || {};
      return {
        respuesta: sp
          ? `Gráfico **EN VIVO por hora de HOY (${hv.fecha || ''})** — Total neto: **${_fmtUsd(hv.venta_neta_usd || 0)}** (${hv.facturas || 0} fac.):`
          : 'Aún no hay movimientos facturados por hora registrados hoy.',
        texto_voz: sp
          ? `Aquí tienes la curva de facturación por hora de hoy. Llevas ${_fmtUsd(hv.venta_neta_usd || 0)} en ${hv.facturas || 0} facturas.`
          : 'Aún no hay facturas por hora registradas hoy.',
        chartSpec: sp,
        sugerencias: ['⚡ Hoy en vivo', 'Últimas ventas de hoy', '¿Quién vendió hoy?'],
      };
    }

    // ULTIMAS VENTAS / FACTURAS / OPERACIONES DE HOY EN VIVO
    if (/ultimas ventas|últimas ventas|ultimas facturas|últimas facturas|operaciones de hoy|movimientos de hoy/.test(q)) {
      const hv = diag.hoy || {};
      const ops = hv.ultimas_operaciones || [];
      if (!ops.length) {
        return {
          respuesta: `Aún no se registran facturas ni Notas de Crédito emitidas en **${hv.fecha || 'hoy'}** (Corte \`${hv.ultima_sync_sql || hv.hora_servidor || ''}\`). Embudo hoy: **${hv.cotizaciones_hoy || 0} cotizaciones** y **${hv.pedidos_hoy || 0} pedidos**.`,
          texto_voz: `Aún no se registran facturas emitidas hoy, pero van ${hv.cotizaciones_hoy || 0} cotizaciones y ${hv.pedidos_hoy || 0} pedidos.`,
          tarjetas: [],
          sugerencias: ['⚡ Hoy en vivo', 'Proyección de cierre', 'Clientes en riesgo de fuga'],
        };
      }
      return {
        respuesta: `**🕒 Últimas ${ops.length} operaciones en vivo (${hv.fecha})** — Total hoy: **${_fmtUsd(hv.venta_neta_usd || 0)}**:`,
        texto_voz: `Las últimas operaciones de hoy suman ${_fmtUsd(hv.venta_neta_usd || 0)}. La más reciente es ${ops[0].doc} de ${ops[0].cliente} por ${_fmtUsd(ops[0].monto_usd)}.`,
        tarjetas: ops.map(op => ({
          categoria: op.tipo === 'NC' ? 'OUTLIER_NC' : 'OK',
          titulo: `${op.hora} · ${op.doc} · ${_fmtUsd(op.monto_usd)}`,
          sub: `${op.cliente} · ${op.asesor} (${op.sede} · ${op.zona})`,
        })),
        sugerencias: ['📊 Gráfico de hoy por hora', '¿Quién vendió hoy?', '⚡ Hoy en vivo'],
      };
    }

    // QUIEN VENDIO HOY / ASESORES HOY
    if ((/qu[ií]en vendi[oó] hoy|asesores hoy|ranking hoy|ventas de hoy por asesor/.test(q)) || (/\bhoy\b/.test(q) && /asesor|vendedor/.test(q))) {
      const hv = diag.hoy || {};
      const topH = hv.top_asesores_hoy || [];
      return {
        respuesta: topH.length
          ? `**🏆 Ranking en vivo de HOY (${hv.fecha})** — **${hv.asesores_activos_hoy || 0}** asesores ya facturaron hoy y **${hv.asesores_sin_venta_hoy || 0}** aún están en $0:`
          : `Todavía ningún asesor registra facturación emitida en **${hv.fecha || 'hoy'}** (${hv.pedidos_pendientes_hoy || 0} pedidos pendientes hoy).`,
        texto_voz: topH.length
          ? `Hoy ya facturaron ${hv.asesores_activos_hoy || 0} asesores. Lidera el día ${topH[0].asesor} con ${_fmtUsd(topH[0].venta_usd)}.`
          : 'Todavía ningún asesor registra facturación emitida hoy.',
        tarjetas: topH.map((a, idx) => ({
          categoria: idx === 0 ? 'OK' : 'INSIGHT',
          titulo: `#${idx + 1} ${a.asesor} (${a.zona}) · ${_fmtUsd(a.venta_usd)}`,
          sub: `${a.facturas} factura(s)${a.nc_cnt ? ` · ${a.nc_cnt} NC` : ''} · Sede ${a.sede}`,
        })),
        sugerencias: ['🕒 Últimas ventas de hoy', '📊 Gráfico de hoy por hora', '⚡ Hoy en vivo'],
      };
    }

    // PULSO EN VIVO DE HOY (radiografia completa del dia actual)
    if (/\bhoy\b|en vivo|ahora mismo|c[oó]mo vamos hoy|qu[eé] pasa hoy|avance del d[ií]a/.test(q)) {
      const hv = diag.hoy || {};
      const zh = hv.zonas_hoy || [];
      const ops = hv.ultimas_operaciones || [];
      const tarjetasHoy = [
        {
          categoria: (hv.avance_hoy_pct || 0) >= 80 ? 'OK' : ((hv.avance_hoy_pct || 0) >= 40 ? 'INSIGHT' : 'ALERTA'),
          titulo: `Facturado Hoy: ${_fmtUsd(hv.venta_neta_usd || 0)} (${hv.facturas || 0} fac. · ${hv.nc_cnt || 0} NC)`,
          sub: `Meta diaria obj.: ${_fmtUsd(hv.meta_hoy_usd || 0)} (${hv.avance_hoy_pct || 0}%) · Ticket hoy: ${_fmtUsd(hv.ticket_hoy_usd || 0)}${hv.venta_ayer_usd ? ` · Día previo: ${_fmtUsd(hv.venta_ayer_usd)}` : ''}`,
        },
        {
          categoria: 'INSIGHT',
          titulo: `Embudo Comercial Hoy: ${hv.cotizaciones_hoy || 0} cotiz. · ${hv.pedidos_hoy || 0} pedidos`,
          sub: `Cotizado hoy: ${_fmtUsd(hv.monto_cotizado_hoy_usd || 0)} · Pendientes facturar hoy: ${hv.pedidos_pendientes_hoy || 0} (${_fmtUsd(hv.monto_pendiente_hoy_usd || 0)}) · Total mes pend.: ${hv.pedidos_pendientes_mes || 0}`,
        },
        ...zh.map(z => ({
          categoria: z.venta_usd > 0 ? 'OK' : 'ALERTA',
          titulo: `Hoy Zona ${z.zona}: ${_fmtUsd(z.venta_usd)} (${z.pct_hoy}%)`,
          sub: `${z.facturas} factura(s) · ${z.nc_cnt} NC · Asesores activos hoy global: ${hv.asesores_activos_hoy || 0}`,
        })),
      ];
      if (ops[0]) {
        tarjetasHoy.push({
          categoria: ops[0].tipo === 'NC' ? 'OUTLIER_NC' : 'INSIGHT',
          titulo: `Último doc. (${ops[0].hora}): ${ops[0].doc} · ${_fmtUsd(ops[0].monto_usd)}`,
          sub: `${ops[0].cliente} · ${ops[0].asesor} (${ops[0].sede})`,
        });
      }
      return {
        respuesta: `**🟢 Pulso EN VIVO de HOY (${hv.fecha || ''})** — Sincr. \`${hv.ultima_sync_sql || hv.hora_servidor || ''}\`:`,
        texto_voz: `En vivo hoy llevas ${_fmtUsd(hv.venta_neta_usd || 0)} en ${hv.facturas || 0} facturas, equivalente al ${hv.avance_hoy_pct || 0} por ciento de tu meta diaria. Además ingresaron ${hv.cotizaciones_hoy || 0} cotizaciones y ${hv.pedidos_hoy || 0} pedidos hoy.`,
        tarjetas: tarjetasHoy,
        sugerencias: ['🕒 Últimas ventas de hoy', '📊 Gráfico de hoy por hora', '¿Quién vendió hoy?'],
      };
    }

    // CHURN EARLY WARNING (clientes en riesgo de fuga)
    if (/fuga|churn|perder|sin comprar|riesgo de fuga/.test(q)) {
      const ch = diag.clientes_churn || [];
      if (/gr[aá]fic|chart|barras/.test(q)) {
        const sp = _crearSpecGrafico('churn_riesgo', diag);
        return {
          respuesta: sp ? `Gráfico de **Clientes en Riesgo de Fuga** (días sin comprar vs. frecuencia habitual):` : 'No hay clientes en riesgo de fuga detectados.',
          texto_voz: sp ? 'Aquí tienes el gráfico de clientes en riesgo de fuga.' : 'No hay clientes en riesgo de fuga.',
          chartSpec: sp,
          sugerencias: ['Riesgo de fuga (lista)', 'Briefing del día', 'Top clientes (Pareto)'],
        };
      }
      if (!ch.length) {
        return {
          respuesta: '¡Excelente! Ningún cliente recurrente presenta alerta temprana de fuga en este momento.',
          texto_voz: 'Excelente, ningún cliente recurrente presenta alerta temprana de fuga.',
          tarjetas: [],
          sugerencias: ['Briefing del día', 'Top clientes (Pareto)', 'Proyección de cierre'],
        };
      }
      const c0 = ch[0];
      return {
        respuesta: `Detecté **${ch.length} cliente(s) en riesgo de fuga** (~**${_fmtUsd(k.churn_valor_riesgo_usd || 0)}/mes** en juego). Prioridad #1: **${c0.cliente}**.`,
        texto_voz: `Detecté ${ch.length} clientes en riesgo de fuga, cerca de ${_fmtUsd(k.churn_valor_riesgo_usd || 0)} mensuales en juego. Prioriza a ${c0.cliente}, que suele comprar cada ${c0.frecuencia_dias} días y ya lleva ${c0.dias_sin_comprar} días sin comprar.`,
        tarjetas: ch.slice(0, 8).map(c => ({
          categoria: c.riesgo === 'CRITICO' ? 'CRITICO' : 'ALERTA',
          titulo: `${c.cliente} · ${c.riesgo}`,
          sub: `Compra cada ${c.frecuencia_dias}d · lleva ${c.dias_sin_comprar}d sin compra (${c.ratio_fuga}×) · ~${_fmtUsd(c.venta_mensual_est_usd)}/mes · ${c.asesor} (${c.sede})`,
        })),
        sugerencias: ['Gráfico riesgo fuga', 'Briefing del día', 'Top clientes (Pareto)'],
      };
    }

    // Deteccion de solicitud de GRAFICOS
    const pideGrafico = /gr[aá]fic|chart|torta|pastel|dibuja|visual|curva|barras|tendencia diaria|men[uú] gr[aá]f/.test(q);
    if (pideGrafico) {
      if (/diari|tendencia|d[ií]a|evoluc|curva/.test(q)) {
        const sp = _crearSpecGrafico('tendencia_diaria', diag);
        return {
          respuesta: `Aquí tienes el gráfico de **tendencia diaria de ventas (${diag.periodo})** 📈:`,
          texto_voz: `Aquí tienes el gráfico de tendencia diaria de ventas de ${diag.periodo}.`,
          chartSpec: sp,
          sugerencias: ['Gráfico por zona', 'Gráfico avance vs meta', 'Gráfico NC por sede'],
        };
      }
      if (/meta|avance|compar/.test(q)) {
        const sp = _crearSpecGrafico('zona_vs_meta', diag);
        return {
          respuesta: `Aquí está el comparativo **Vendido vs. Meta por Zona (${diag.periodo})**:`,
          texto_voz: 'Aquí tienes el comparativo de ventas frente a la meta por cada zona.',
          chartSpec: sp,
          sugerencias: ['Gráfico torta de zonas', 'Gráfico tendencia diaria', 'Gráfico en riesgo'],
        };
      }
      if (/\bnc\b|nota|cr[eé]dito|devol/.test(q)) {
        const sp = _crearSpecGrafico('nc_sedes', diag);
        return {
          respuesta: `Gráfico de **Tasa de Notas de Crédito por Sede (%)**:`,
          texto_voz: 'Aquí tienes el gráfico con la tasa de notas de crédito por sede.',
          chartSpec: sp,
          sugerencias: ['Gráfico por zona', 'Gráfico tendencia diaria', 'Alertas NC'],
        };
      }
      if (/riesgo|rezag|mal/.test(q)) {
        const sp = _crearSpecGrafico('asesores_riesgo', diag);
        return {
          respuesta: sp ? `Gráfico de **asesores por debajo del ritmo esperado (${diag.ritmo_esperado_pct}%)**:` : '¡Genial! No hay asesores rezagados para graficar.',
          texto_voz: sp ? 'Aquí tienes el gráfico de asesores rezagados.' : 'No hay asesores rezagados.',
          chartSpec: sp,
          sugerencias: ['Gráfico líderes', 'Gráfico avance vs meta', 'Doble riesgo (coaching)'],
        };
      }
      if (/l[ií]der|estrella|top asesor/.test(q)) {
        const sp = _crearSpecGrafico('asesores_lideres', diag);
        return {
          respuesta: sp ? `Gráfico de **Top asesores líderes (${diag.periodo})**:` : 'Aún no hay líderes sobre el ritmo esperado.',
          texto_voz: sp ? 'Aquí tienes el gráfico de tus asesores líderes.' : 'Aún no hay líderes sobre el ritmo.',
          chartSpec: sp,
          sugerencias: ['Gráfico en riesgo', 'Gráfico clientes A', 'Gráfico por zona'],
        };
      }
      if (/cliente|pareto/.test(q)) {
        const sp = _crearSpecGrafico('top_clientes', diag);
        return {
          respuesta: `Gráfico de **Top 5 Clientes (Pareto — ${k.concentracion_top3_pct || 0}% Top 3)**:`,
          texto_voz: 'Aquí tienes el gráfico de tus cinco clientes principales.',
          chartSpec: sp,
          sugerencias: ['Gráfico tendencia diaria', 'Gráfico por zona', 'Ticket sin outliers'],
        };
      }
      // Por defecto: torta por zona + sugerencias de otros graficos
      const sp = _crearSpecGrafico('zona_pie', diag);
      return {
        respuesta: `¡Listo! Aquí tienes el gráfico de **Ventas por Zona (${diag.periodo})**. Puedes elegir otro gráfico abajo:`,
        texto_voz: 'Aquí tienes el gráfico de ventas por zona. Puedes pedir también tendencia diaria, avance contra meta, notas de crédito o clientes.',
        chartSpec: sp,
        sugerencias: ['Gráfico tendencia diaria', 'Gráfico avance vs meta', 'Gráfico NC por sede'],
      };
    }

    // Memoria conversacional: si menciona una zona, recordarla para preguntas de seguimiento
    const zonasList = diag.zonas || [];
    const zonaMencionada = zonasList.find(z => q.includes(String(z.zona || '').toLowerCase()));
    if (zonaMencionada) _ultimoContextoZona = String(zonaMencionada.zona).toUpperCase();
    const usaContextoZona = /\b(su|sus|ese|esa|ahí|ahi|de esa)\b/.test(q) && Boolean(_ultimoContextoZona);
    const zonaActiva = zonaMencionada ? String(zonaMencionada.zona).toUpperCase() : (usaContextoZona ? _ultimoContextoZona : '');

    if (/proyecc|forecast|cierre|llegar|meta|ritmo/.test(q)) {
      const momIcon = k.momentum_estado === 'ACELERANDO' ? '🚀 Acelerando' : (k.momentum_estado === 'FRENANDO' ? '⚠ Frenando' : '➡ Estable');
      return {
        respuesta: `**Proyección de cierre (${diag.periodo}):** **${_fmtUsd(k.proyeccion_cierre_usd || 0)}** (**${k.proyeccion_pct || 0}%** de tu meta).`,
        texto_voz: `Al ritmo actual de ${_fmtUsd(k.ritmo_diario_actual_usd || 0)} por día, proyectamos cerrar en ${_fmtUsd(k.proyeccion_cierre_usd || 0)}, un ${k.proyeccion_pct || 0} por ciento de la meta. Tu momentum está ${String(k.momentum_estado || 'estable').toLowerCase()}.`,
        tarjetas: [
          {
            categoria: (k.proyeccion_pct || 0) >= 100 ? 'OK' : ((k.proyeccion_pct || 0) >= 90 ? 'ALERTA' : 'CRITICO'),
            titulo: `Cierre proyectado: ${_fmtUsd(k.proyeccion_cierre_usd || 0)} (${k.proyeccion_pct || 0}%)`,
            sub: `Ritmo actual: ${_fmtUsd(k.ritmo_diario_actual_usd || 0)}/día · Necesario para 100%: ${_fmtUsd(k.ritmo_diario_necesario_usd || 0)}/día (${diag.dias_restantes || 0} días rest.)`,
          },
          {
            categoria: k.momentum_estado === 'ACELERANDO' ? 'OK' : (k.momentum_estado === 'FRENANDO' ? 'ALERTA' : 'INSIGHT'),
            titulo: `Momentum últimos 5 días: ${momIcon} (${(k.momentum_pct || 0) >= 0 ? '+' : ''}${k.momentum_pct || 0}%)`,
            sub: 'Comparación de los últimos 5 días activos frente a los 5 anteriores.',
          },
        ],
        sugerencias: ['¿Quién va mal?', 'Top clientes (Pareto)', 'Ver outliers'],
      };
    }

    if (/pareto|cliente|concentr|depend/.test(q)) {
      const tc = diag.top_clientes || [];
      return {
        respuesta: `Tus **Top 3 clientes** concentran el **${k.concentracion_top3_pct || 0}%** de la venta bruta del mes${(k.concentracion_top3_pct || 0) >= 35 ? ' (riesgo de concentración).' : ' (cartera saludable).' }`,
        texto_voz: `Tus tres clientes principales concentran el ${k.concentracion_top3_pct || 0} por ciento de las ventas.${tc[0] ? ` El número uno es ${tc[0].cliente} con ${tc[0].pct} por ciento.` : ''}`,
        tarjetas: tc.map((c, idx) => ({
          categoria: idx === 0 && c.pct >= 15 ? 'ALERTA' : 'INSIGHT',
          titulo: `#${idx + 1} ${c.cliente} · ${_fmtUsd(c.monto_usd)}`,
          sub: `Representa el ${c.pct}% del total facturado bruto del periodo.`,
        })),
        sugerencias: ['Ver ticket sin outliers', 'Proyección de cierre', 'Alertas NC'],
      };
    }

    if (/ticket|sin outlier|promedio real|distors/.test(q)) {
      return {
        respuesta: `Tu ticket promedio bruto es **${_fmtUsd(k.ticket_prom_usd || 0)}**, pero **sin los 3 mayores outliers baja a ${_fmtUsd(k.ticket_sin_outliers_usd || 0)}** (${(k.distorsion_outlier_pct || 0) >= 0 ? '+' : ''}${k.distorsion_outlier_pct || 0}% de distorsión).`,
        texto_voz: `Tu ticket promedio real sin los tres outliers más grandes es de ${_fmtUsd(k.ticket_sin_outliers_usd || 0)}, mientras que la mediana típica es de ${_fmtUsd(k.mediana_factura_usd || 0)}.`,
        tarjetas: [
          { categoria: 'INSIGHT', titulo: `Ticket Promedio vs. Sin Outliers`, sub: `Con outliers: ${_fmtUsd(k.ticket_prom_usd || 0)} · Sin Top 3: ${_fmtUsd(k.ticket_sin_outliers_usd || 0)} · Mediana: ${_fmtUsd(k.mediana_factura_usd || 0)}` },
        ],
        sugerencias: ['Ver outliers', 'Top clientes (Pareto)', 'Resumen ejecutivo'],
      };
    }

    if (/doble riesgo|coaching/.test(q)) {
      const dr = diag.doble_riesgo || [];
      return {
        respuesta: dr.length
          ? `**${dr.length} asesor(es) en doble riesgo** (bajo avance en cuota + tasa alta de NC):`
          : '¡Bien! No hay asesores en doble riesgo (bajo avance y NC altas al mismo tiempo).',
        texto_voz: dr.length ? `Hay ${dr.length} asesores en doble riesgo. Prioridad número uno: ${dr[0].asesor}.` : 'Excelente, no hay asesores en doble riesgo.',
        tarjetas: dr.map(a => ({
          categoria: 'CRITICO',
          titulo: `${a.asesor} (${a.zona}) · ${a.avance_pct}% · NC ${a.tasa_nc_pct}%`,
          sub: `${_fmtUsd(a.venta_usd)} / ${_fmtUsd(a.meta_usd)} · ${a.nc_cnt} NC (${_fmtUsd(a.nc_usd)})`,
        })),
        sugerencias: ['¿Quién va mal?', 'Alertas NC', 'Por Zona'],
      };
    }

    if (/outlier|atipic|raro|anomal|extremo|pico|grande/.test(q)) {
      const ov = (diag.outliers_venta || []).filter(x => !zonaActiva || String(x.zona).toUpperCase() === zonaActiva);
      const on = (diag.outliers_nc || []).filter(x => !zonaActiva || String(x.zona).toUpperCase() === zonaActiva);
      const voz = `Encontré ${ov.length} facturas outlier y ${on.length} notas de crédito destacadas.` +
        (ov.length ? ` La más alta es de ${_fmtUsd(ov[0].monto_usd)} a ${ov[0].cliente}.` : '');
      tarjetas = [
        ...ov.slice(0, 5).map(x => ({
          categoria: 'OUTLIER_VENTA',
          titulo: `${x.doc} · ${_fmtUsd(x.monto_usd)} (${x.ratio_vs_mediana}×)`,
          sub: `${x.cliente} · ${x.sede} · ${x.asesor}`,
        })),
        ...on.slice(0, 4).map(x => ({
          categoria: 'OUTLIER_NC',
          titulo: `NC ${x.doc} · -${_fmtUsd(x.monto_usd)}`,
          sub: `${x.cliente} · ${x.sede} · ${x.asesor}`,
        })),
      ];
      return {
        respuesta: `Encontré **${ov.length} facturas outlier**${zonaActiva ? ` en **${zonaActiva}**` : ''} (mediana normal: ${_fmtUsd(k.mediana_factura_usd || 0)}) y **${on.length} Notas de Crédito destacadas**.`,
        texto_voz: voz,
        tarjetas,
        sugerencias: ['Ticket sin outliers', 'Top clientes (Pareto)', 'Alertas NC'],
      };
    }

    if (/\bnc\b|nota|cr[eé]dito|devol|anul/.test(q)) {
      tarjetas = [
        ...(diag.sedes_nc_alta || []).map(s => ({
          categoria: 'ALERTA',
          titulo: `${s.sede} (${s.zona}) · ${Number(s.tasa_nc_pct).toFixed(1)}% NC`,
          sub: `${s.nc_cnt} NC por ${_fmtUsd(s.nc_usd)}`,
        })),
        ...(diag.outliers_nc || []).slice(0, 3).map(x => ({
          categoria: 'OUTLIER_NC',
          titulo: `NC ${x.doc} · -${_fmtUsd(x.monto_usd)}`,
          sub: `${x.cliente} · ${x.sede}`,
        })),
      ];
      return {
        respuesta: `En **${diag.periodo}** van **${k.notas_credito || 0} Notas de Crédito** por **${_fmtUsd(k.monto_nc_usd || 0)}** (**${Number(k.tasa_nc_pct || 0).toFixed(1)}%** de la venta bruta).`,
        texto_voz: `Van ${k.notas_credito || 0} notas de crédito por ${_fmtUsd(k.monto_nc_usd || 0)}, un ${Number(k.tasa_nc_pct || 0).toFixed(1)} por ciento de la venta bruta.`,
        tarjetas,
      };
    }

    if (/zona|norte|sur|centro/.test(q)) {
      const zonas = diag.zonas || [];
      const fil = zonas.filter(z => q.includes(String(z.zona || '').toLowerCase()));
      const usar = fil.length ? fil : zonas;
      return {
        respuesta: `Así van tus zonas frente al ritmo esperado de **${diag.ritmo_esperado_pct}%**:`,
        texto_voz: usar.map(z => `Zona ${z.zona} va en ${Number(z.avance_pct).toFixed(1)} por ciento.`).join(' '),
        tarjetas: usar.map(z => ({
          categoria: z.estado,
          titulo: `Zona ${z.zona} · ${Number(z.avance_pct).toFixed(1)}% (${z.gap_ritmo_pct >= 0 ? '+' : ''}${z.gap_ritmo_pct} pts)`,
          sub: `${_fmtUsd(z.venta_usd)} / ${_fmtUsd(z.meta_usd)} · ${z.facturas} fac. · ${z.nc_cnt} NC (${z.tasa_nc_pct}%)`,
        })),
      };
    }

    if (/riesgo|rezag|peor|qu[ií]en va mal/.test(q) || (/asesor|vendedor/.test(q) && /mal|bajo|atras/.test(q)) || (usaContextoZona && /asesor/.test(q))) {
      const ar = (diag.asesores_riesgo || []).filter(a => !zonaActiva || String(a.zona).toUpperCase() === zonaActiva);
      if (!ar.length) {
        return {
          respuesta: `¡Excelente! Ningún asesor${zonaActiva ? ` de **${zonaActiva}**` : ''} está rezagado frente al ritmo esperado.`,
          texto_voz: 'Excelente, ningún asesor está rezagado frente al ritmo esperado.',
          tarjetas: [],
          sugerencias: ['Proyección de cierre', 'Líderes', 'Por Zona'],
        };
      }
      return {
        respuesta: `Detecté **${ar.length} asesor(es)**${zonaActiva ? ` en **${zonaActiva}**` : ''} por debajo del ritmo esperado (${diag.ritmo_esperado_pct}%):`,
        texto_voz: `El asesor más rezagado${zonaActiva ? ` en ${zonaActiva}` : ''} es ${ar[0].asesor} con ${ar[0].avance_pct} por ciento.`,
        tarjetas: ar.map(a => ({
          categoria: a.gap_ritmo_pct < -20 ? 'CRITICO' : 'ALERTA',
          titulo: `${a.asesor} (${a.zona}) · ${a.avance_pct}%`,
          sub: `${_fmtUsd(a.venta_usd)} / ${_fmtUsd(a.meta_usd)} · Falta al ritmo: ${_fmtUsd(a.falta_ritmo_usd)}`,
        })),
        sugerencias: ['Doble riesgo (coaching)', 'Líderes', 'Proyección de cierre'],
      };
    }

    if (/estrella|mejor|top|l[ií]der|lideres|líderes/.test(q)) {
      const ae = diag.asesores_estrella || [];
      return {
        respuesta: ae.length
          ? `Tus **${ae.length} asesores líderes** en **${diag.periodo}**:`
          : 'Aún no hay asesores sobre el ritmo esperado este mes.',
        texto_voz: ae.length ? `El líder es ${ae[0].asesor} con ${ae[0].avance_pct} por ciento.` : 'Aún no hay asesores sobre el ritmo esperado.',
        tarjetas: ae.map(a => ({
          categoria: 'OK',
          titulo: `${a.asesor} (${a.zona}) · ${a.avance_pct}%`,
          sub: `${_fmtUsd(a.venta_usd)} / ${_fmtUsd(a.meta_usd)} (+${a.gap_ritmo_pct} pts)`,
        })),
      };
    }

    if (/mal|problem|alerta|error|falla|foco|qu[eé] pasa|insight|hallazgo/.test(q)) {
      const crit = (diag.hallazgos || []).filter(h => h.tipo !== 'OK');
      return {
        respuesta: crit.length
          ? `Estos son los **${crit.length} hallazgos principales** en **${diag.periodo}**:`
          : '¡Todo se ve muy bien! No detecté alertas críticas este mes.',
        texto_voz: crit.length
          ? `Detecté ${crit.length} hallazgos. Principal: ${crit[0].titulo}.`
          : 'Todo se ve muy bien, no detecté alertas críticas.',
        tarjetas: crit.map(h => ({
          categoria: h.tipo,
          titulo: h.titulo,
          sub: `${h.detalle} → ${h.accion}`,
        })),
      };
    }

    if (/resumen|ejecutivo|salud|score|hola|buenas/.test(q)) {
      return {
        respuesta: `**Resumen Ejecutivo (${diag.periodo})** — Salud comercial: **${diag.score}/100 (${diag.estado})**. Venta: **${_fmtUsd(k.venta_mes_usd || 0)}** / **${_fmtUsd(k.meta_mes_usd || 0)}** (${k.avance_pct || 0}%).`,
        texto_voz: diag.texto_voz || '',
        tarjetas: (diag.hallazgos || []).slice(0, 5).map(h => ({
          categoria: h.tipo,
          titulo: h.titulo,
          sub: h.detalle,
        })),
      };
    }

    // Si es una pregunta especifica (ej. nombre de cliente/asesor/doc), consultar servidor
    return null;
  }

  function _esc(s) {
    return String(s ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function _mdLite(text) {
    return _esc(text).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  }

  function _getPeriodoActivo() {
    const sel = document.getElementById('f-periodo');
    const v = sel ? String(sel.value || '').trim() : '';
    if (v && /^\d{4}[-_]\d{2}$/.test(v)) return v.replace('_', '-');
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
  }

  function _tieneSesion() {
    try {
      const u = JSON.parse(localStorage.getItem('tc_auth_user') || 'null');
      return Boolean(u && u.username);
    } catch {
      return false;
    }
  }

  function _inyectarEstilos() {
    if (document.getElementById('pb-styles')) return;
    const st = document.createElement('style');
    st.id = 'pb-styles';
    st.textContent = `
      @keyframes pbFloat {
        0%, 100% { transform: translateY(0); }
        50% { transform: translateY(-6px); }
      }
      @keyframes pbBlink {
        0%, 92%, 100% { transform: scaleY(1); }
        95% { transform: scaleY(0.12); }
      }
      @keyframes pbPulseRing {
        0% { transform: scale(0.92); opacity: 0.7; }
        100% { transform: scale(1.42); opacity: 0; }
      }
      @keyframes pbTalkBar {
        0%, 100% { transform: scaleY(0.35); }
        50% { transform: scaleY(1); }
      }
      @keyframes pbDotBounce {
        0%, 80%, 100% { transform: translateY(0); opacity: 0.4; }
        40% { transform: translateY(-4px); opacity: 1; }
      }
      @keyframes pbSlideUp {
        from { opacity: 0; transform: translateY(18px) scale(0.97); }
        to { opacity: 1; transform: translateY(0) scale(1); }
      }
      #pb-root {
        position: fixed;
        top: 38px;
        right: 16px;
        z-index: 9985;
        font-family: Inter, system-ui, -apple-system, "Segoe UI", sans-serif;
        display: flex;
        flex-direction: column;
        align-items: flex-end;
        gap: 8px;
        pointer-events: none;
      }
      #pb-root * { box-sizing: border-box; }

      /* Boton Copilot estrategico en la barra superior ERP (CERO obstruccion sobre tablas) */
      #pb-topbar-btn {
        display: inline-flex;
        align-items: center;
        gap: 6px;
        height: 24px;
        padding: 0 9px 0 6px;
        margin-bottom: 3px;
        border-radius: 999px;
        border: 1px solid rgba(56, 189, 248, 0.48);
        background: linear-gradient(135deg, #060b16 0%, #0b192c 55%, #074F69 100%);
        color: #F8FAFC;
        font-size: 10.5px;
        font-weight: 800;
        letter-spacing: 0.02em;
        cursor: pointer;
        white-space: nowrap;
        box-shadow: 0 2px 8px rgba(2, 132, 199, 0.25);
        transition: transform 0.15s ease, box-shadow 0.15s ease, filter 0.15s ease;
      }
      #pb-topbar-btn:hover {
        filter: brightness(1.1);
        transform: translateY(-0.5px);
        box-shadow: 0 4px 12px rgba(14, 165, 233, 0.38);
      }
      #pb-topbar-badge {
        min-width: 16px;
        height: 16px;
        padding: 0 4.5px;
        border-radius: 999px;
        background: #E11D48;
        color: #FFFFFF;
        font-size: 9.5px;
        font-weight: 800;
        display: none;
        align-items: center;
        justify-content: center;
        line-height: 1;
      }

      /* Tarjeta Copilot en Vivo acoplada en el Sidebar izquierdo (nunca tapa filas ni KPIs) */
      #pb-sidebar-dock {
        width: 100%;
        display: flex;
        align-items: center;
        gap: 8px;
        padding: 7px 9px;
        border-radius: 9px;
        border: 1px solid rgba(56, 189, 248, 0.32);
        background: linear-gradient(135deg, rgba(7, 79, 105, 0.38) 0%, rgba(15, 23, 42, 0.95) 100%);
        color: #F8FAFC;
        text-align: left;
        cursor: pointer;
        position: relative;
        transition: border-color 0.16s ease, box-shadow 0.16s ease, transform 0.14s ease;
        box-shadow: 0 4px 14px -4px rgba(2, 6, 23, 0.5);
      }
      #pb-sidebar-dock:hover {
        border-color: rgba(56, 189, 248, 0.72);
        box-shadow: 0 6px 18px -4px rgba(14, 165, 233, 0.35);
        transform: translateY(-1px);
      }
      #pb-sb-avatar {
        width: 32px;
        height: 32px;
        border-radius: 9px;
        background: rgba(15, 23, 42, 0.85);
        border: 1px solid rgba(56, 189, 248, 0.45);
        display: flex;
        align-items: center;
        justify-content: center;
        flex-shrink: 0;
        position: relative;
      }
      #pb-sb-badge {
        position: absolute;
        top: -4px;
        right: -4px;
        min-width: 16px;
        height: 16px;
        padding: 0 4px;
        border-radius: 999px;
        background: #E11D48;
        color: #FFFFFF;
        font-size: 9px;
        font-weight: 800;
        display: none;
        align-items: center;
        justify-content: center;
        border: 1.5px solid #0F172A;
      }
      .sidebar-collapsed #pb-sidebar-dock {
        justify-content: center;
        padding: 6px;
      }
      .sidebar-collapsed #pb-sidebar-dock .sb-label {
        display: none !important;
      }

      /* Pestaña lateral ultra-delgada de respaldo solo cuando Topbar y Sidebar estan ocultos (Modo Presentacion) */
      #pb-fab {
        pointer-events: auto;
        position: fixed;
        right: 0;
        top: 50%;
        transform: translateY(-50%);
        width: 34px;
        height: 68px;
        border-radius: 12px 0 0 12px;
        border: 1.5px solid rgba(56, 189, 248, 0.65);
        border-right: none;
        background: linear-gradient(180deg, #0B192C 0%, #074F69 100%);
        box-shadow: -4px 6px 20px rgba(2, 6, 23, 0.35);
        cursor: pointer;
        display: none;
        align-items: center;
        justify-content: center;
        padding: 0;
        z-index: 9985;
      }
      html.tc-presentation-mode #pb-fab,
      body.modo-presentacion #pb-fab {
        display: flex;
      }
      #pb-bubble {
        pointer-events: auto;
        max-width: 300px;
        background: #0F172A;
        color: #F8FAFC;
        border: 1px solid rgba(56, 189, 248, 0.42);
        border-radius: 11px;
        padding: 8px 11px;
        font-size: 11px;
        line-height: 1.35;
        box-shadow: 0 14px 30px rgba(2, 6, 23, 0.35);
        cursor: pointer;
        display: none;
        align-items: flex-start;
        gap: 8px;
        animation: pbSlideUp 0.25s ease;
      }
      #pb-bubble-close {
        background: none;
        border: none;
        color: #94A3B8;
        cursor: pointer;
        font-size: 14px;
        line-height: 1;
        padding: 0 0 0 4px;
      }
      #pb-badge {
        position: absolute;
        top: 4px;
        left: 4px;
        min-width: 16px;
        height: 16px;
        padding: 0 4px;
        border-radius: 999px;
        background: #E11D48;
        color: #FFFFFF;
        font-size: 9px;
        font-weight: 800;
        display: none;
        align-items: center;
        justify-content: center;
      }
      .pb-eye {
        transform-origin: center;
        transform-box: fill-box;
        animation: pbBlink 4.2s ease-in-out infinite;
      }
      #pb-panel {
        pointer-events: auto;
        width: 396px;
        max-width: calc(100vw - 24px);
        height: 565px;
        max-height: calc(100vh - 56px);
        background: #FFFFFF;
        border: 1px solid #CBD5E1;
        border-radius: 16px;
        box-shadow: 0 24px 64px rgba(2, 6, 23, 0.35);
        display: none;
        flex-direction: column;
        overflow: hidden;
        animation: pbSlideUp 0.2s ease;
      }
      .pb-header {
        cursor: grab;
        user-select: none;
      }
      .pb-header:active {
        cursor: grabbing;
      }
      #pb-panel.pb-open { display: flex; }
      .pb-header {
        background: linear-gradient(135deg, #020617 0%, #0B192C 58%, #074F69 100%);
        color: #FFFFFF;
        padding: 12px 14px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        flex-shrink: 0;
      }
      .pb-header-left { display: flex; align-items: center; gap: 10px; min-width: 0; }
      .pb-avatar {
        width: 42px;
        height: 42px;
        border-radius: 12px;
        background: rgba(14, 165, 233, 0.16);
        border: 1px solid rgba(56, 189, 248, 0.4);
        display: flex;
        align-items: center;
        justify-content: center;
        flex-shrink: 0;
        position: relative;
      }
      .pb-talk-wave {
        display: none;
        align-items: center;
        gap: 2px;
        height: 12px;
        margin-left: 6px;
      }
      .pb-hablando .pb-talk-wave { display: inline-flex; }
      .pb-talk-wave span {
        width: 2.5px;
        height: 100%;
        border-radius: 2px;
        background: #38BDF8;
        animation: pbTalkBar 0.55s ease-in-out infinite;
      }
      .pb-talk-wave span:nth-child(2) { animation-delay: 0.12s; }
      .pb-talk-wave span:nth-child(3) { animation-delay: 0.24s; }
      .pb-icon-btn {
        background: rgba(255, 255, 255, 0.1);
        border: 1px solid rgba(255, 255, 255, 0.18);
        color: #E2E8F0;
        border-radius: 8px;
        width: 30px;
        height: 30px;
        cursor: pointer;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        font-size: 13px;
        transition: background 0.15s ease;
      }
      .pb-icon-btn:hover { background: rgba(255, 255, 255, 0.22); }
      .pb-icon-btn.pb-muted { opacity: 0.55; }
      .pb-score-bar {
        background: #F8FAFC;
        border-bottom: 1px solid #E2E8F0;
        padding: 9px 14px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        flex-shrink: 0;
      }
      .pb-score-pill {
        width: 44px;
        height: 44px;
        border-radius: 50%;
        display: flex;
        align-items: center;
        justify-content: center;
        font-weight: 900;
        font-size: 14px;
        color: #FFFFFF;
        flex-shrink: 0;
      }
      .pb-chips {
        padding: 8px 12px;
        display: flex;
        gap: 6px;
        overflow-x: auto;
        border-bottom: 1px solid #E2E8F0;
        background: #FFFFFF;
        flex-shrink: 0;
      }
      .pb-chips::-webkit-scrollbar { height: 4px; }
      .pb-chips::-webkit-scrollbar-thumb { background: #CBD5E1; border-radius: 4px; }
      .pb-chip {
        white-space: nowrap;
        border: 1px solid #CBD5E1;
        background: #F8FAFC;
        color: #0F172A;
        border-radius: 999px;
        padding: 4px 10px;
        font-size: 11px;
        font-weight: 700;
        cursor: pointer;
        transition: all 0.15s ease;
      }
      .pb-chip:hover {
        background: #074F69;
        color: #FFFFFF;
        border-color: #074F69;
      }
      #pb-messages {
        flex: 1;
        overflow-y: auto;
        padding: 12px;
        background: #F1F5F9;
        display: flex;
        flex-direction: column;
        gap: 10px;
      }
      .pb-msg-bot, .pb-msg-user {
        position: relative;
        max-width: 92%;
        font-size: 12px;
        line-height: 1.42;
        padding: 9px 22px 9px 11px;
        border-radius: 12px;
      }
      .pb-msg-del {
        position: absolute;
        top: 4px;
        right: 5px;
        width: 18px;
        height: 18px;
        border-radius: 50%;
        border: none;
        background: transparent;
        color: #94A3B8;
        font-size: 13px;
        line-height: 1;
        cursor: pointer;
        opacity: 0;
        display: inline-flex;
        align-items: center;
        justify-content: center;
        transition: opacity 0.15s ease, background 0.15s ease, color 0.15s ease;
      }
      .pb-msg-bot:hover .pb-msg-del, .pb-msg-user:hover .pb-msg-del { opacity: 1; }
      .pb-msg-del:hover { background: rgba(225, 29, 72, 0.14); color: #E11D48; }
      .pb-msg-user .pb-msg-del { color: rgba(255,255,255,0.65); }
      .pb-msg-user .pb-msg-del:hover { background: rgba(255,255,255,0.2); color: #FFFFFF; }
      @keyframes pbLivePulse {
        0%, 100% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.65); }
        50% { box-shadow: 0 0 0 5px rgba(16, 185, 129, 0); }
      }
      @keyframes pbFlashBar {
        0% { background: #D1FAE5; }
        100% { background: #F0FDF4; }
      }
      .pb-live-strip {
        background: #F0FDF4;
        border-bottom: 1px solid #BBF7D0;
        padding: 6px 12px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 8px;
        font-size: 10.5px;
        color: #064E3B;
        cursor: pointer;
        flex-shrink: 0;
        transition: background 0.2s ease;
      }
      .pb-live-strip:hover { background: #DCFCE7; }
      .pb-live-strip.pb-flash { animation: pbFlashBar 0.9s ease; }
      .pb-live-dot {
        width: 7px;
        height: 7px;
        border-radius: 50%;
        background: #10B981;
        display: inline-block;
        flex-shrink: 0;
        animation: pbLivePulse 1.8s infinite;
      }
      .pb-live-dot.pb-offline { background: #F59E0B; animation: none; }
      .pb-empty-state {
        margin: auto 0;
        text-align: center;
        padding: 18px 14px;
        background: #FFFFFF;
        border: 1px dashed #CBD5E1;
        border-radius: 14px;
        color: #475569;
        font-size: 11.5px;
      }
      .pb-msg-bot {
        align-self: flex-start;
        background: #FFFFFF;
        color: #0F172A;
        border: 1px solid #E2E8F0;
        border-top-left-radius: 4px;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.05);
      }
      .pb-msg-user {
        align-self: flex-end;
        background: #074F69;
        color: #FFFFFF;
        border-top-right-radius: 4px;
        font-weight: 600;
      }
      .pb-cards {
        margin-top: 8px;
        display: flex;
        flex-direction: column;
        gap: 6px;
      }
      .pb-card {
        border-radius: 9px;
        padding: 7px 9px;
        border: 1px solid #E2E8F0;
        border-left-width: 3.5px;
        background: #F8FAFC;
        font-size: 11px;
      }
      .pb-card-CRITICO, .pb-card-OUTLIER_NC { border-left-color: #E11D48; background: #FFF1F2; }
      .pb-card-ALERTA { border-left-color: #F59E0B; background: #FFFBEB; }
      .pb-card-INSIGHT, .pb-card-OUTLIER_VENTA { border-left-color: #0284C7; background: #F0F9FF; }
      .pb-card-OK { border-left-color: #10B981; background: #ECFDF5; }
      .pb-card-title { font-weight: 800; color: #0F172A; display: flex; align-items: center; gap: 5px; flex-wrap: wrap; }
      .pb-card-sub { color: #475569; margin-top: 2px; font-size: 10.5px; line-height: 1.32; }
      .pb-tag {
        font-size: 9px;
        font-weight: 800;
        padding: 1px 5px;
        border-radius: 4px;
        text-transform: uppercase;
        letter-spacing: 0.03em;
      }
      .pb-tag-CRITICO, .pb-tag-OUTLIER_NC { background: #E11D48; color: #FFF; }
      .pb-tag-ALERTA { background: #F59E0B; color: #FFF; }
      .pb-tag-INSIGHT, .pb-tag-OUTLIER_VENTA { background: #0284C7; color: #FFF; }
      .pb-tag-OK { background: #10B981; color: #FFF; }
      .pb-speak-link {
        margin-top: 6px;
        background: none;
        border: none;
        color: #074F69;
        font-size: 10.5px;
        font-weight: 700;
        cursor: pointer;
        padding: 0;
        display: inline-flex;
        align-items: center;
        gap: 4px;
      }
      .pb-speak-link:hover { text-decoration: underline; }
      .pb-typing span {
        display: inline-block;
        width: 6px;
        height: 6px;
        border-radius: 50%;
        background: #64748B;
        margin-right: 3px;
        animation: pbDotBounce 1.1s infinite;
      }
      .pb-typing span:nth-child(2) { animation-delay: 0.16s; }
      .pb-typing span:nth-child(3) { animation-delay: 0.32s; }
      .pb-input-bar {
        padding: 10px 12px;
        background: #FFFFFF;
        border-top: 1px solid #E2E8F0;
        display: flex;
        align-items: center;
        gap: 8px;
        flex-shrink: 0;
      }
      #pb-input {
        flex: 1;
        border: 1px solid #CBD5E1;
        border-radius: 999px;
        padding: 8px 13px;
        font-size: 12px;
        outline: none;
        background: #F8FAFC;
        color: #0F172A;
      }
      #pb-input:focus { border-color: #074F69; background: #FFFFFF; }
      #pb-send {
        background: #074F69;
        color: #FFFFFF;
        border: none;
        border-radius: 999px;
        padding: 8px 14px;
        font-size: 12px;
        font-weight: 700;
        cursor: pointer;
        transition: opacity 0.15s ease;
      }
      #pb-send:hover { opacity: 0.9; }
      #pb-mic.pb-listening {
        background: #E11D48;
        color: #FFFFFF;
        border-color: #E11D48;
        animation: pbTalkBar 0.7s ease-in-out infinite;
      }
      @media print { #pb-root { display: none !important; } }
    `;
    document.head.appendChild(st);
  }

  function _svgRobot(size = 38, colorAntena = '#38BDF8') {
    return `
      <svg width="${size}" height="${size}" viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
        <line x1="32" y1="7" x2="32" y2="16" stroke="#94A3B8" stroke-width="3" stroke-linecap="round"/>
        <circle cx="32" cy="7" r="4" fill="${colorAntena}"/>
        <rect x="8" y="28" width="6" height="12" rx="3" fill="#64748B"/>
        <rect x="50" y="28" width="6" height="12" rx="3" fill="#64748B"/>
        <rect x="13" y="16" width="38" height="34" rx="12" fill="#E2E8F0" stroke="#38BDF8" stroke-width="2"/>
        <rect x="18" y="23" width="28" height="18" rx="7" fill="#0F172A"/>
        <rect class="pb-eye" x="23" y="28" width="6" height="7" rx="3" fill="#38BDF8"/>
        <rect class="pb-eye" x="35" y="28" width="6" height="7" rx="3" fill="#38BDF8"/>
        <rect x="27" y="44" width="10" height="2.6" rx="1.3" fill="#074F69"/>
      </svg>
    `;
  }

  function _hablarFallbackBrowser(limpio) {
    if (!('speechSynthesis' in window)) return;
    try {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(limpio);
      const voz = _elegirMejorVoz();
      if (voz) {
        u.voice = voz;
        u.lang = voz.lang || 'es-PE';
      } else {
        u.lang = 'es-PE';
      }
      u.pitch = 1.08;
      u.rate = 1.05;
      const root = document.getElementById('pb-panel');
      u.onstart = () => { _hablando = true; if (root) root.classList.add('pb-hablando'); };
      u.onend = () => { _hablando = false; if (root) root.classList.remove('pb-hablando'); };
      u.onerror = () => { _hablando = false; if (root) root.classList.remove('pb-hablando'); };
      window.speechSynthesis.speak(u);
    } catch (_) {}
  }

  async function _hablar(texto) {
    if (!texto) return;
    _stopVoz();
    const limpio = String(texto)
      .replace(/[*_#`✨⚠📊↩🗺👤🏆📋🚀➡🔥💡🎯📈🎙]+/g, ' ')
      .replace(/\$/g, ' dólares ')
      .replace(/\bpts\b/gi, 'puntos')
      .replace(/\bNC\b/g, 'notas de crédito')
      .replace(/\s+/g, ' ')
      .trim();
    if (!limpio) return;

    const mySeq = ++_vozReqSeq;
    const vozId = _vozSeleccionadaURI || 'es-PE-CamilaNeural';
    const cacheKey = `${vozId}|${limpio}`;
    const root = document.getElementById('pb-panel');

    const reproducirUrl = (objUrl) => {
      if (mySeq !== _vozReqSeq) return;
      const a = new Audio(objUrl);
      _audioActual = a;
      a.onplay = () => { _hablando = true; if (root) root.classList.add('pb-hablando'); };
      a.onended = () => { _hablando = false; if (root) root.classList.remove('pb-hablando'); };
      a.onerror = () => { _hablando = false; if (root) root.classList.remove('pb-hablando'); };
      a.play().catch(() => {
        _hablando = false;
        if (root) root.classList.remove('pb-hablando');
      });
    };

    if (_audioCache.has(cacheKey)) {
      reproducirUrl(_audioCache.get(cacheKey));
      return;
    }

    try {
      if (root) root.classList.add('pb-hablando');
      const res = await fetch('/api/bot/voz', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ texto: limpio, voz: vozId }),
      });
      if (mySeq !== _vozReqSeq) return;
      if (!res.ok) throw new Error('HTTP ' + res.status);
      const blob = await res.blob();
      const objUrl = URL.createObjectURL(blob);
      _audioCache.set(cacheKey, objUrl);
      if (_audioCache.size > 35) {
        const firstK = _audioCache.keys().next().value;
        try { URL.revokeObjectURL(_audioCache.get(firstK)); } catch (_) {}
        _audioCache.delete(firstK);
      }
      reproducirUrl(objUrl);
    } catch (_) {
      if (root) root.classList.remove('pb-hablando');
      if (mySeq === _vozReqSeq) _hablarFallbackBrowser(limpio);
    }
  }

  function _stopVoz() {
    _vozReqSeq++;
    try {
      if (_audioActual) {
        _audioActual.pause();
        _audioActual.currentTime = 0;
        _audioActual = null;
      }
    } catch (_) {}
    try { if ('speechSynthesis' in window) window.speechSynthesis.cancel(); } catch (_) {}
    _hablando = false;
    const root = document.getElementById('pb-panel');
    if (root) root.classList.remove('pb-hablando');
  }

  function _construirUI() {
    if (document.getElementById('pb-root')) return;
    _inyectarEstilos();

    const root = document.createElement('div');
    root.id = 'pb-root';
    root.innerHTML = `
      <div id="pb-panel" role="dialog" aria-label="Pulso IA Bot">
        <div class="pb-header">
          <div class="pb-header-left">
            <div class="pb-avatar" id="pb-header-avatar">${_svgRobot(32)}</div>
            <div style="min-width:0;">
              <div style="display:flex;align-items:center;">
                <span style="font-size:13px;font-weight:800;letter-spacing:0.01em;">PULSO IA</span>
                <span class="pb-talk-wave"><span></span><span></span><span></span></span>
              </div>
              <p id="pb-header-sub" style="font-size:10.5px;color:#BAE6FD;margin:1px 0 0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">Analista Robótico de Ventas &amp; Outliers</p>
            </div>
          </div>
          <div style="display:flex;align-items:center;gap:4px;flex-shrink:0;">
            <button type="button" id="pb-btn-clear" class="pb-icon-btn" title="Eliminar conversación (limpiar chat)">🗑</button>
            <button type="button" id="pb-btn-copy" class="pb-icon-btn" title="Copiar resumen ejecutivo">📋</button>
            <button type="button" id="pb-btn-voice" class="pb-icon-btn" title="Activar / silenciar voz">🔊</button>
            <button type="button" id="pb-btn-refresh" class="pb-icon-btn" title="Actualizar y mostrar diagnóstico">↻</button>
            <button type="button" id="pb-btn-close" class="pb-icon-btn" title="Minimizar (Esc)">✕</button>
          </div>
        </div>

        <div class="pb-score-bar" id="pb-score-bar">
          <div style="display:flex;align-items:center;gap:10px;min-width:0;">
            <div class="pb-score-pill" id="pb-score-pill" style="background:#0284C7;">--</div>
            <div style="min-width:0;">
              <p id="pb-score-title" style="margin:0;font-size:12px;font-weight:800;color:#0F172A;">Analizando tus ventas...</p>
              <p id="pb-score-sub" style="margin:1px 0 0;font-size:10.5px;color:#64748B;">Conectando stream en tiempo real...</p>
            </div>
          </div>
          <button type="button" id="pb-btn-read-all" style="background:#E0F2FE;color:#075985;border:1px solid #BAE6FD;border-radius:8px;padding:4px 8px;font-size:10.5px;font-weight:700;cursor:pointer;white-space:nowrap;">🎙 Briefing</button>
        </div>

        <div class="pb-live-strip" id="pb-live-strip" title="Clic para ver el detalle completo EN VIVO de HOY">
          <div style="display:flex;align-items:center;gap:6px;min-width:0;overflow:hidden;">
            <span class="pb-live-dot" id="pb-live-dot"></span>
            <span id="pb-live-main" style="font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">EN VIVO HOY: cargando...</span>
          </div>
          <span id="pb-live-clock" style="font-size:9.5px;font-weight:700;color:#047857;white-space:nowrap;flex-shrink:0;">SSE</span>
        </div>

        <div style="display:flex;align-items:center;gap:6px;padding:5px 12px;background:#0F172A;color:#CBD5E1;font-size:10px;border-bottom:1px solid rgba(56,189,248,0.18);flex-shrink:0;">
          <span style="white-space:nowrap;font-weight:700;color:#7DD3FC;">🎙 Voz IA:</span>
          <select id="pb-voice-select" style="flex:1;min-width:0;background:#1E293B;color:#F8FAFC;border:1px solid rgba(148,163,184,0.3);border-radius:6px;padding:2px 6px;font-size:10px;outline:none;"></select>
          <button type="button" id="pb-voice-test" style="background:rgba(56,189,248,0.18);color:#BAE6FD;border:1px solid rgba(56,189,248,0.35);border-radius:6px;padding:2px 7px;font-size:10px;font-weight:700;cursor:pointer;white-space:nowrap;">Probar</button>
        </div>

        <div class="pb-chips">
          <button type="button" class="pb-chip" data-q="¿Qué pasa hoy en vivo?" style="background:#ECFDF5;border-color:#6EE7B7;color:#065F46;">⚡ Hoy en vivo</button>
          <button type="button" class="pb-chip" data-q="¿Qué precios de repuestos en ventas hoy están demasiado bajos?" style="background:#FFF1F2;border-color:#FDA4AF;color:#9F1239;">💸 Precios bajos hoy</button>
          <button type="button" class="pb-chip" data-q="Últimas ventas de hoy">🕒 Últimas ventas</button>
          <button type="button" class="pb-chip" data-q="Gráfico de hoy por hora">📊 Gráfico hoy</button>
          <button type="button" class="pb-chip" data-q="¿Quién vendió hoy?">🏆 Ranking hoy</button>
          <button type="button" class="pb-chip" data-q="Dame mi briefing del día">🎙 Briefing</button>
          <button type="button" class="pb-chip" data-q="Clientes en riesgo de fuga">🚨 Riesgo fuga</button>
          <button type="button" class="pb-chip" data-q="Gráfico por zona">📈 Gráficos</button>
          <button type="button" class="pb-chip" data-q="Gráfico tendencia diaria">📉 Diario</button>
          <button type="button" class="pb-chip" data-q="¿Qué está mal en mis ventas?">⚠ ¿Qué está mal?</button>
          <button type="button" class="pb-chip" data-q="Proyección de cierre">🚀 Proyección</button>
          <button type="button" class="pb-chip" data-q="Muéstrame los outliers">📊 Outliers</button>
        </div>

        <div id="pb-messages"></div>

        <form class="pb-input-bar" id="pb-form">
          <button id="pb-mic" type="button" class="pb-icon-btn" style="background:#F1F5F9;color:#0F172A;border-color:#CBD5E1;border-radius:50%;flex-shrink:0;" title="Hablar por micrófono">🎤</button>
          <input id="pb-input" type="text" placeholder="Escribe o habla: outliers, zonas, asesor..." autocomplete="off" />
          <button id="pb-send" type="submit">Enviar</button>
        </form>
      </div>

      <div id="pb-bubble" style="display:none;">
        <span id="pb-bubble-text">¡Hola! Soy Pulso IA. Haz clic para revisar tus ventas y outliers.</span>
        <button type="button" id="pb-bubble-close" title="Ocultar aviso">×</button>
      </div>

      <button type="button" id="pb-fab" title="Abrir PULSO IA — Analista de Ventas y Outliers" aria-label="Abrir PULSO IA">
        <span id="pb-fab-svg">${_svgRobot(24)}</span>
        <span id="pb-badge">0</span>
      </button>
    `;
    document.body.appendChild(root);

    // 1. Acoplar boton Copilot estrategico en la barra superior ERP (junto al ticker Neto)
    const tabsBar = document.getElementById('tc-erp-tabs-bar');
    if (tabsBar && !document.getElementById('pb-topbar-btn')) {
      let rightCluster = document.getElementById('tc-erp-tabs-right');
      if (!rightCluster) {
        rightCluster = document.createElement('div');
        rightCluster.id = 'tc-erp-tabs-right';
        rightCluster.style.cssText = 'display:inline-flex;align-items:center;gap:7px;flex-shrink:0;';
        const liveTicker = document.getElementById('tc-erp-live-ticker');
        if (liveTicker && liveTicker.parentElement === tabsBar) {
          rightCluster.appendChild(liveTicker);
        }
        tabsBar.appendChild(rightCluster);
      }
      const topBtn = document.createElement('button');
      topBtn.type = 'button';
      topBtn.id = 'pb-topbar-btn';
      topBtn.title = 'Abrir PULSO IA — Copiloto Comercial, Ventas Hoy y Outliers';
      topBtn.innerHTML = `
        <span id="pb-topbar-svg" style="display:inline-flex;align-items:center;">${_svgRobot(18)}</span>
        <span>PULSO IA</span>
        <span class="pb-live-dot" style="width:6px;height:6px;"></span>
        <span id="pb-topbar-badge">0</span>
      `;
      topBtn.onclick = () => _togglePanel(!_abierto);
      rightCluster.appendChild(topBtn);
    }

    // 2. Acoplar tarjeta Copilot en vivo dentro del Sidebar izquierdo (reemplaza el globo flotante que tapaba la tabla)
    const sbNodeBox = document.getElementById('sb-worker-badge');
    const sbFooter = sbNodeBox ? sbNodeBox.closest('div.border-t') : document.querySelector('#sidebar > div.border-t');
    if (sbFooter && !document.getElementById('pb-sidebar-dock')) {
      const sbBtn = document.createElement('button');
      sbBtn.type = 'button';
      sbBtn.id = 'pb-sidebar-dock';
      sbBtn.title = 'Abrir PULSO IA — Ver diagnóstico, gráficos y ventas en vivo';
      sbBtn.innerHTML = `
        <div id="pb-sb-avatar">
          <span id="pb-sb-svg" style="display:inline-flex;">${_svgRobot(24)}</span>
          <span id="pb-sb-badge">0</span>
        </div>
        <div class="sb-label" style="min-width:0;flex:1;">
          <div style="display:flex;align-items:center;justify-content:space-between;gap:4px;">
            <span style="font-size:10px;font-weight:800;color:#7DD3FC;letter-spacing:0.04em;">PULSO IA · COPILOT</span>
            <span class="pb-live-dot" style="width:6px;height:6px;"></span>
          </div>
          <div id="pb-sb-live-txt" style="font-size:10px;color:#E2E8F0;font-weight:600;margin-top:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">Analizando ventas en vivo...</div>
        </div>
      `;
      sbBtn.onclick = () => _togglePanel(!_abierto);
      sbFooter.insertBefore(sbBtn, sbFooter.firstElementChild);
    }

    // 3. Permitir arrastrar libremente la ventana de Pulso IA desde su cabecera si el usuario quiere moverla
    (function _hacerPanelArrastrable() {
      const hdr = root.querySelector('.pb-header');
      if (!hdr) return;
      hdr.title = 'Arrastra para mover Pulso IA a cualquier parte de la pantalla';
      let dragging = false, startX = 0, startY = 0, origRight = 16, origTop = 38;
      hdr.addEventListener('mousedown', (ev) => {
        if (ev.target.closest('button')) return;
        dragging = true;
        startX = ev.clientX;
        startY = ev.clientY;
        const cs = window.getComputedStyle(root);
        origRight = parseFloat(cs.right) || 16;
        origTop = parseFloat(cs.top) || 38;
        ev.preventDefault();
      });
      window.addEventListener('mousemove', (ev) => {
        if (!dragging) return;
        const dx = ev.clientX - startX;
        const dy = ev.clientY - startY;
        const nextRight = Math.max(8, Math.min(window.innerWidth - 320, origRight - dx));
        const nextTop = Math.max(8, Math.min(window.innerHeight - 140, origTop + dy));
        root.style.right = Math.round(nextRight) + 'px';
        root.style.top = Math.round(nextTop) + 'px';
      });
      window.addEventListener('mouseup', () => { dragging = false; });
    })();

    document.getElementById('pb-fab').onclick = () => _togglePanel(!_abierto);
    document.getElementById('pb-bubble').onclick = (e) => {
      if (e.target.id === 'pb-bubble-close') {
        _bubbleDismissed = true;
        document.getElementById('pb-bubble').style.display = 'none';
        return;
      }
      _togglePanel(true);
    };
    document.getElementById('pb-btn-close').onclick = () => _togglePanel(false);
    document.getElementById('pb-btn-clear').onclick = () => _limpiarConversacion(true);
    document.getElementById('pb-live-strip').onclick = () => _enviarPregunta('¿Qué pasa hoy en vivo?');
    document.getElementById('pb-btn-refresh').onclick = () => {
      _chatLimpiado = false;
      sessionStorage.removeItem('pb_chat_cleared');
      _cargarDiagnostico(true, true);
    };
    document.getElementById('pb-btn-copy').onclick = () => {
      if (!_diag) return;
      const k = _diag.kpis || {};
      const lines = [
        `PULSO IA — ${_diag.periodo} | Salud: ${_diag.score}/100 (${_diag.estado})`,
        `Ventas: ${_fmtUsd(k.venta_mes_usd)} / ${_fmtUsd(k.meta_mes_usd)} (${k.avance_pct}% vs ${_diag.ritmo_esperado_pct}% esperado)`,
        `Facturas: ${k.facturas} | NC: ${k.notas_credito} (${k.tasa_nc_pct}%) | Outliers: ${(_diag.outliers_venta || []).length}`,
        '',
        ...(_diag.hallazgos || []).map(h => `• [${h.tipo}] ${h.titulo}: ${h.detalle}`),
      ].join('\n');
      navigator.clipboard?.writeText(lines).then(() => {
        if (typeof window.mostrarToast === 'function') window.mostrarToast('Resumen copiado al portapapeles.', 'ok');
      }).catch(() => {});
    };
    const micBtn = document.getElementById('pb-mic');
    if (micBtn) {
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) {
        micBtn.style.display = 'none';
      } else {
        const rec = new SR();
        rec.lang = 'es-PE';
        rec.interimResults = false;
        rec.maxAlternatives = 1;
        rec.onstart = () => { _escuchando = true; micBtn.classList.add('pb-listening'); };
        rec.onend = () => { _escuchando = false; micBtn.classList.remove('pb-listening'); };
        rec.onerror = () => { _escuchando = false; micBtn.classList.remove('pb-listening'); };
        rec.onresult = (ev) => {
          const txt = ev.results?.[0]?.[0]?.transcript || '';
          if (txt) _enviarPregunta(txt);
        };
        micBtn.onclick = () => {
          if (_escuchando) { rec.stop(); return; }
          _stopVoz();
          try { rec.start(); } catch (_) {}
        };
      }
    }
    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape' && _abierto) _togglePanel(false);
    });
    document.getElementById('pb-btn-voice').onclick = () => {
      _vozActiva = !_vozActiva;
      const b = document.getElementById('pb-btn-voice');
      b.textContent = _vozActiva ? '🔊' : '🔇';
      b.classList.toggle('pb-muted', !_vozActiva);
      if (!_vozActiva) _stopVoz();
    };
    document.getElementById('pb-btn-read-all').onclick = () => {
      if (_diag) _emitirBriefing(_diag);
    };
    _llenarSelectorVoces();
    const selVoz = document.getElementById('pb-voice-select');
    if (selVoz) {
      selVoz.onchange = () => {
        _vozSeleccionadaURI = selVoz.value || 'es-PE-CamilaNeural';
        localStorage.setItem('pb_neural_voice', _vozSeleccionadaURI);
      };
    }
    const btnTestVoz = document.getElementById('pb-voice-test');
    if (btnTestVoz) {
      btnTestVoz.onclick = () => _hablar('¡Hola! Soy Pulso, tu analista comercial. Estoy lista para revisar tus ventas y outliers.');
    }
    root.querySelectorAll('.pb-chip').forEach(ch => {
      ch.onclick = () => _enviarPregunta(ch.dataset.q || ch.textContent);
    });
    document.getElementById('pb-form').onsubmit = (e) => {
      e.preventDefault();
      const inp = document.getElementById('pb-input');
      const q = (inp.value || '').trim();
      if (!q) return;
      inp.value = '';
      _enviarPregunta(q);
    };
  }

  function _renderEstadoLimpio() {
    const box = document.getElementById('pb-messages');
    if (!box) return;
    box.innerHTML = `
      <div class="pb-empty-state" id="pb-empty-state">
        <div style="font-size:20px;margin-bottom:4px;">✨</div>
        <div style="font-weight:800;color:#0F172A;margin-bottom:3px;">Conversación limpia</div>
        <div style="margin-bottom:10px;">El stream <strong>EN VIVO (SSE)</strong> sigue activo y te avisará aquí cuando entren nuevas ventas o cambios hoy.</div>
        <div style="display:flex;flex-wrap:wrap;justify-content:center;gap:6px;">
          <button type="button" class="pb-empty-act" data-q="¿Qué pasa hoy en vivo?" style="background:#065F46;color:#FFF;border:none;border-radius:999px;padding:5px 11px;font-size:10.5px;font-weight:700;cursor:pointer;">⚡ Ver HOY en vivo</button>
          <button type="button" class="pb-empty-act" data-q="Dame mi briefing del día" style="background:#074F69;color:#FFF;border:none;border-radius:999px;padding:5px 11px;font-size:10.5px;font-weight:700;cursor:pointer;">🎙 Briefing</button>
          <button type="button" class="pb-empty-act" data-q="Resumen ejecutivo" style="background:#F1F5F9;color:#0F172A;border:1px solid #CBD5E1;border-radius:999px;padding:5px 11px;font-size:10.5px;font-weight:700;cursor:pointer;">📊 Resumen mes</button>
        </div>
      </div>
    `;
    box.querySelectorAll('.pb-empty-act').forEach(btn => {
      btn.onclick = () => _enviarPregunta(btn.dataset.q);
    });
  }

  function _limpiarConversacion(broadcast = true) {
    _stopVoz();
    _chatLimpiado = true;
    sessionStorage.setItem('pb_chat_cleared', '1');
    _renderEstadoLimpio();
    if (broadcast && _bcLive) {
      try { _bcLive.postMessage({ type: 'clear_chat' }); } catch (_) {}
    }
  }

  function _quitarEmptyStateSiExiste() {
    const emp = document.getElementById('pb-empty-state');
    if (emp) emp.remove();
  }

  function _adjuntarBotonEliminarBurbuja(div) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'pb-msg-del';
    btn.title = 'Eliminar este mensaje';
    btn.innerHTML = '&times;';
    btn.onclick = (ev) => {
      ev.stopPropagation();
      div.remove();
      const box = document.getElementById('pb-messages');
      if (box && box.children.length === 0) {
        _chatLimpiado = true;
        sessionStorage.setItem('pb_chat_cleared', '1');
        _renderEstadoLimpio();
      }
    };
    div.appendChild(btn);
  }

  function _togglePanel(abrir) {
    _abierto = Boolean(abrir);
    const panel = document.getElementById('pb-panel');
    const bub = document.getElementById('pb-bubble');
    if (panel) panel.classList.toggle('pb-open', _abierto);
    if (_abierto) {
      if (bub) bub.style.display = 'none';
      if (!_diag) {
        _cargarDiagnostico(!_chatLimpiado);
      } else {
        const msgs = document.getElementById('pb-messages');
        if (msgs && msgs.children.length === 0) {
          if (_chatLimpiado) {
            _renderEstadoLimpio();
          } else {
            _pintarBienvenida(_diag, false);
          }
        }
        if (!_chatLimpiado && _vozActiva && _diag.texto_voz && msgs && msgs.children.length <= 1) {
          _hablar(_diag.texto_voz);
        }
      }
    } else {
      _stopVoz();
    }
  }

  function _actualizarEstadoVisual(d, flash = false) {
    const fab = document.getElementById('pb-fab');
    const badge = document.getElementById('pb-badge');
    const pill = document.getElementById('pb-score-pill');
    const title = document.getElementById('pb-score-title');
    const sub = document.getElementById('pb-score-sub');
    const fabSvg = document.getElementById('pb-fab-svg');
    const headAv = document.getElementById('pb-header-avatar');
    const liveStrip = document.getElementById('pb-live-strip');
    const liveMain = document.getElementById('pb-live-main');
    const liveClock = document.getElementById('pb-live-clock');
    const liveDot = document.getElementById('pb-live-dot');

    const est = String(d.estado || 'ATENCION').toUpperCase();
    const color = est === 'SALUDABLE' ? '#10B981' : (est === 'CRITICO' ? '#E11D48' : '#F59E0B');
    if (fab) {
      fab.classList.remove('pb-estado-saludable', 'pb-estado-atencion', 'pb-estado-critico');
      fab.classList.add('pb-estado-' + est.toLowerCase());
    }
    if (fabSvg) fabSvg.innerHTML = _svgRobot(24, color);
    if (headAv) headAv.innerHTML = _svgRobot(32, color);
    const topSvg = document.getElementById('pb-topbar-svg');
    if (topSvg) topSvg.innerHTML = _svgRobot(18, color);
    const sbSvg = document.getElementById('pb-sb-svg');
    if (sbSvg) sbSvg.innerHTML = _svgRobot(24, color);

    const nAl = Number(d.alertas_count || 0);
    const badgeColor = est === 'CRITICO' ? '#E11D48' : '#F59E0B';
    if (badge) {
      badge.textContent = String(nAl);
      badge.style.display = nAl > 0 ? 'inline-flex' : 'none';
      badge.style.background = badgeColor;
    }
    const topBadge = document.getElementById('pb-topbar-badge');
    if (topBadge) {
      topBadge.textContent = String(nAl);
      topBadge.style.display = nAl > 0 ? 'inline-flex' : 'none';
      topBadge.style.background = badgeColor;
    }
    const sbBadge = document.getElementById('pb-sb-badge');
    if (sbBadge) {
      sbBadge.textContent = String(nAl);
      sbBadge.style.display = nAl > 0 ? 'inline-flex' : 'none';
      sbBadge.style.background = badgeColor;
    }
    const sbLiveTxt = document.getElementById('pb-sb-live-txt');
    if (sbLiveTxt) {
      const hv = d.hoy || {};
      sbLiveTxt.textContent = `Hoy: ${_fmtUsd(hv.venta_neta_usd || 0)} (${hv.facturas || 0} fac.)${nAl > 0 ? ` · ${nAl} alertas` : ''}`;
    }
    if (pill) {
      pill.textContent = String(d.score ?? '--');
      pill.style.background = color;
    }
    if (title) title.textContent = `Salud Comercial: ${est}`;
    if (sub) {
      const k = d.kpis || {};
      sub.textContent = `${d.periodo} · ${_fmtUsd(k.venta_mes_usd || 0)} (${k.avance_pct ?? 0}% vs ${d.ritmo_esperado_pct ?? 0}% esp.) · NC ${k.tasa_nc_pct ?? 0}%`;
    }
    if (liveMain) {
      const hv = d.hoy || {};
      liveMain.textContent = `HOY: ${_fmtUsd(hv.venta_neta_usd || 0)} (${hv.facturas || 0} fac.${hv.nc_cnt ? ` · ${hv.nc_cnt} NC` : ''}) · ${hv.cotizaciones_hoy || 0} cot. · ${hv.pedidos_hoy || 0} ped.`;
    }
    if (liveClock) {
      const hv = d.hoy || {};
      const syncShort = String(d.ultima_sync_sql || hv.ultima_sync_sql || d.actualizado_hora || '').slice(-8) || 'EN VIVO';
      liveClock.textContent = `${_sseConectado ? '⚡' : '↻'} ${syncShort}`;
    }
    if (liveDot) {
      liveDot.classList.toggle('pb-offline', !_sseConectado);
    }
    if (flash && liveStrip) {
      liveStrip.classList.remove('pb-flash');
      void liveStrip.offsetWidth;
      liveStrip.classList.add('pb-flash');
    }
    // El resumen permanente vive ahora en el Sidebar y Topbar sin tapar las tablas;
    // ocultamos el globo inicial permanente para dejar 100% limpia el area de datos.
    const bub = document.getElementById('pb-bubble');
    if (bub && !flash) {
      bub.style.display = 'none';
    }
  }

  function _agregarBurbujaBot(texto, tarjetas = [], textoVoz = '', sugerencias = [], stream = true, chartSpec = null, opts = {}) {
    const box = document.getElementById('pb-messages');
    if (!box) return null;
    _quitarEmptyStateSiExiste();
    const div = document.createElement('div');
    div.className = 'pb-msg-bot';
    if (opts.esBienvenida) div.dataset.pbWelcome = '1';
    if (opts.esEventoVivo) div.dataset.pbLiveEvent = '1';
    if (chartSpec) div.style.width = '96%';
    _adjuntarBotonEliminarBurbuja(div);
    const txtEl = document.createElement('div');
    div.appendChild(txtEl);
    if (opts.replaceEl && opts.replaceEl.parentNode === box) {
      box.replaceChild(div, opts.replaceEl);
    } else {
      box.appendChild(div);
    }

    const finalizar = () => {
      txtEl.innerHTML = _mdLite(texto);
      if (chartSpec && typeof Chart !== 'undefined') {
        const cWrap = document.createElement('div');
        cWrap.style.cssText = 'margin-top:8px;padding:8px;border:1px solid #E2E8F0;border-radius:10px;background:#FFFFFF;';
        cWrap.innerHTML = `
          <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;margin-bottom:6px;">
            <span style="font-size:10.5px;font-weight:800;color:#0F172A;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${_esc(chartSpec.titulo)}</span>
            <div style="display:flex;gap:4px;flex-shrink:0;">
              <button type="button" class="pb-ch-exp" style="font-size:9.5px;font-weight:700;padding:2px 6px;border-radius:5px;border:1px solid #CBD5E1;background:#F8FAFC;color:#0F172A;cursor:pointer;" title="Ampliar para presentación">⤢</button>
              <button type="button" class="pb-ch-png" style="font-size:9.5px;font-weight:700;padding:2px 6px;border-radius:5px;border:none;background:#074F69;color:#FFFFFF;cursor:pointer;" title="Descargar imagen PNG">⬇ PNG</button>
            </div>
          </div>
          <div style="position:relative;height:195px;width:100%;"><canvas></canvas></div>
        `;
        div.appendChild(cWrap);
        const cv = cWrap.querySelector('canvas');
        try {
          new Chart(cv.getContext('2d'), chartSpec.config);
        } catch (_) {}
        cWrap.querySelector('.pb-ch-png').onclick = () => _descargarPngGrafico(cv, chartSpec.titulo);
        cWrap.querySelector('.pb-ch-exp').onclick = () => _ampliarGraficoModal(chartSpec);
      }
      if (tarjetas && tarjetas.length) {
        const cardsWrap = document.createElement('div');
        cardsWrap.className = 'pb-cards';
        cardsWrap.innerHTML = tarjetas.map(c => {
          const cat = _esc(c.categoria || 'INSIGHT');
          const lbl = String(c.categoria || 'INSIGHT').replace('_', ' ');
          return `
            <div class="pb-card pb-card-${cat}">
              <div class="pb-card-title">
                <span class="pb-tag pb-tag-${cat}">${_esc(lbl)}</span>
                <span>${_esc(c.titulo)}</span>
              </div>
              <div class="pb-card-sub">${_esc(c.sub)}</div>
            </div>
          `;
        }).join('');
        div.appendChild(cardsWrap);
      }
      if (textoVoz) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'pb-speak-link';
        btn.textContent = '🔊 Escuchar respuesta';
        btn.onclick = () => _hablar(textoVoz);
        div.appendChild(btn);
      }
      if (sugerencias && sugerencias.length) {
        const sWrap = document.createElement('div');
        sWrap.style.cssText = 'display:flex;flex-wrap:wrap;gap:4px;margin-top:7px;';
        sugerencias.slice(0, 3).forEach(sg => {
          const sb = document.createElement('button');
          sb.type = 'button';
          sb.style.cssText = 'font-size:10px;font-weight:700;padding:3px 8px;border-radius:999px;border:1px solid #BAE6FD;background:#F0F9FF;color:#0369A1;cursor:pointer;';
          sb.textContent = '→ ' + sg;
          sb.onclick = () => _enviarPregunta(sg);
          sWrap.appendChild(sb);
        });
        div.appendChild(sWrap);
      }
      box.scrollTop = box.scrollHeight;
    };

    // Efecto streaming tipo IA generativa (ultra rapido, 12ms por chunk)
    if (!stream || String(texto).length > 260) {
      finalizar();
      return;
    }
    const words = String(texto).split(' ');
    let i = 0;
    const step = Math.max(1, Math.ceil(words.length / 18));
    const timer = setInterval(() => {
      i += step;
      if (i >= words.length) {
        clearInterval(timer);
        finalizar();
      } else {
        txtEl.innerHTML = _mdLite(words.slice(0, i).join(' ') + ' ▌');
        box.scrollTop = box.scrollHeight;
      }
    }, 18);
  }

  function _agregarBurbujaUser(texto) {
    const box = document.getElementById('pb-messages');
    if (!box) return;
    _quitarEmptyStateSiExiste();
    const div = document.createElement('div');
    div.className = 'pb-msg-user';
    div.textContent = texto;
    _adjuntarBotonEliminarBurbuja(div);
    box.appendChild(div);
    box.scrollTop = box.scrollHeight;
  }

  function _mostrarTyping() {
    const box = document.getElementById('pb-messages');
    if (!box) return null;
    const div = document.createElement('div');
    div.className = 'pb-msg-bot pb-typing';
    div.innerHTML = '<span></span><span></span><span></span>';
    box.appendChild(div);
    box.scrollTop = box.scrollHeight;
    return div;
  }

  function _construirTarjetasBienvenida(d) {
    const hv = d.hoy || {};
    const cardHoy = {
      categoria: (hv.facturas || 0) > 0 ? 'OK' : 'INSIGHT',
      titulo: `🟢 HOY EN VIVO (${hv.fecha || 'Hoy'}): ${_fmtUsd(hv.venta_neta_usd || 0)} (${hv.facturas || 0} fac.${hv.nc_cnt ? ` · ${hv.nc_cnt} NC` : ''})`,
      sub: `Meta hoy: ${_fmtUsd(hv.meta_hoy_usd || 0)} (${hv.avance_hoy_pct || 0}%) · Embudo hoy: ${hv.cotizaciones_hoy || 0} cotiz. (${_fmtUsd(hv.monto_cotizado_hoy_usd || 0)}) · ${hv.pedidos_hoy || 0} ped. (${hv.pedidos_pendientes_hoy || 0} pend.)`,
    };
    const topHallazgos = (d.hallazgos || []).slice(0, 3).map(h => ({
      categoria: h.tipo,
      titulo: h.titulo,
      sub: `${h.detalle} → ${h.accion}`,
    }));
    return [cardHoy, ...topHallazgos];
  }

  function _pintarBienvenida(d, hablarAhora, replaceOnly = false) {
    const box = document.getElementById('pb-messages');
    if (!box) return;
    const tarjetas = _construirTarjetasBienvenida(d);
    const syncLbl = String(d.ultima_sync_sql || d.actualizado_hora || '').slice(-8);
    const tituloMsg = `¡Hola! Soy **Pulso IA** en tiempo real${syncLbl ? ` (corte **${syncLbl}**)` : ''}. Así vamos **HOY** y en **${d.periodo}**:`;
    const sugerencias = ['🕒 Últimas ventas de hoy', '📊 Gráfico de hoy por hora', '🚨 Riesgo fuga'];

    const prevWelcome = box.querySelector('[data-pb-welcome="1"]');
    if (replaceOnly) {
      if (prevWelcome) {
        _agregarBurbujaBot(tituloMsg, tarjetas, d.texto_voz, sugerencias, false, null, { esBienvenida: true, replaceEl: prevWelcome });
      }
      return;
    }

    box.innerHTML = '';
    _agregarBurbujaBot(tituloMsg, tarjetas, d.texto_voz, sugerencias, true, null, { esBienvenida: true });
    if (hablarAhora && _vozActiva && d.texto_voz) {
      _hablar(d.texto_voz);
    }
  }

  function _procesarCambioEnVivo(prevDiag, nuevoDiag) {
    if (!nuevoDiag || !nuevoDiag.ok) return;
    const per = nuevoDiag.periodo || _getPeriodoActivo();
    _diag = nuevoDiag;
    _diagCache.set(per, nuevoDiag);

    const esCambio = Boolean(prevDiag && prevDiag.live_fingerprint && prevDiag.live_fingerprint !== nuevoDiag.live_fingerprint);
    _actualizarEstadoVisual(nuevoDiag, esCambio);

    // Actualizar en sitio la tarjeta de bienvenida si esta visible (nunca queda congelada!)
    if (prevDiag && (esCambio || prevDiag.ultima_sync_sql !== nuevoDiag.ultima_sync_sql)) {
      _pintarBienvenida(nuevoDiag, false, true);
    }

    if (!esCambio || !prevDiag) return;

    // Detectar exactamente que cambio HOY en vivo
    const hPrev = prevDiag.hoy || {};
    const hNew = nuevoDiag.hoy || {};
    const dFac = Number(hNew.facturas || 0) - Number(hPrev.facturas || 0);
    const dNc = Number(hNew.nc_cnt || 0) - Number(hPrev.nc_cnt || 0);
    const dVenta = Number(hNew.venta_neta_usd || 0) - Number(hPrev.venta_neta_usd || 0);
    const dCot = Number(hNew.cotizaciones_hoy || 0) - Number(hPrev.cotizaciones_hoy || 0);
    const dPed = Number(hNew.pedidos_hoy || 0) - Number(hPrev.pedidos_hoy || 0);

    const partes = [];
    if (dFac > 0) partes.push(`+${dFac} factura(s) (${dVenta >= 0 ? '+' : ''}${_fmtUsd(dVenta)})`);
    else if (Math.abs(dVenta) >= 1) partes.push(`Venta hoy ${dVenta >= 0 ? '+' : ''}${_fmtUsd(dVenta)}`);
    if (dNc > 0) partes.push(`+${dNc} Nota(s) de Crédito`);
    if (dPed > 0) partes.push(`+${dPed} pedido(s) nuevo(s)`);
    if (dCot > 0) partes.push(`+${dCot} cotización(es)`);

    if (!partes.length) return;

    const horaEv = nuevoDiag.actualizado_hora || new Date().toLocaleTimeString('es-PE', { hour12: false });
    const ultOp = (hNew.ultimas_operaciones || [])[0];
    const tarjetasEv = [
      {
        categoria: dNc > 0 && dFac <= 0 ? 'ALERTA' : 'OK',
        titulo: `${partes.join(' · ')} → Total Hoy: ${_fmtUsd(hNew.venta_neta_usd || 0)}`,
        sub: ultOp
          ? `Último doc. (${ultOp.hora}): ${ultOp.doc} · ${ultOp.cliente} · ${_fmtUsd(ultOp.monto_usd)} (${ultOp.asesor})`
          : `Acumulado mes: ${_fmtUsd((nuevoDiag.kpis || {}).venta_mes_usd || 0)} (${(nuevoDiag.kpis || {}).avance_pct || 0}%)`,
      },
    ];

    const box = document.getElementById('pb-messages');
    if (box) {
      // Reemplazar el ultimo aviso en vivo consecutivo para no llenar el chat de mensajes repetidos
      const lastChild = box.lastElementChild;
      const replaceLive = (lastChild && lastChild.dataset && lastChild.dataset.pbLiveEvent === '1') ? lastChild : null;
      _agregarBurbujaBot(
        `⚡ **Actualización en vivo (${horaEv})**:`,
        tarjetasEv,
        '',
        ['🕒 Últimas ventas de hoy', '📊 Gráfico de hoy por hora'],
        false,
        null,
        { esEventoVivo: true, replaceEl: replaceLive }
      );
    }

    // Si el panel esta minimizado, mostrar aviso breve auto-ocultable (5s) arriba sin tapar la tabla inferior
    if (!_abierto) {
      const bub = document.getElementById('pb-bubble');
      const bubTxt = document.getElementById('pb-bubble-text');
      if (bub && bubTxt) {
        bubTxt.textContent = `⚡ En vivo (${horaEv.slice(0, 5)}): ${partes[0]} · Hoy ${_fmtUsd(hNew.venta_neta_usd || 0)}`;
        bub.style.display = 'flex';
        clearTimeout(bub.__hideTimer);
        bub.__hideTimer = setTimeout(() => { bub.style.display = 'none'; }, 5500);
      }
    }
  }

  function _conectarStreamSSE() {
    if (!_tieneSesion() || typeof EventSource === 'undefined') return;
    const per = _getPeriodoActivo();
    if (_sseSource && _ssePeriodo === per && _sseSource.readyState !== 2) return;

    if (_sseSource) {
      try { _sseSource.close(); } catch (_) {}
      _sseSource = null;
    }
    if (_sseReconnectTimer) {
      clearTimeout(_sseReconnectTimer);
      _sseReconnectTimer = null;
    }

    _ssePeriodo = per;
    const es = new EventSource(`/api/bot/stream?periodo=${encodeURIComponent(per)}`, { withCredentials: true });
    _sseSource = es;

    es.onopen = () => {
      _sseConectado = true;
      if (_diag) _actualizarEstadoVisual(_diag, false);
    };

    es.addEventListener('pulso_sync', (ev) => {
      _sseConectado = true;
      try {
        const d = JSON.parse(ev.data);
        if (!d || !d.ok) return;
        const prev = _diagCache.get(d.periodo || per) || _diag;
        const eraInicial = !prev;
        _procesarCambioEnVivo(prev, d);
        if (eraInicial && _abierto && !_chatLimpiado) {
          const msgs = document.getElementById('pb-messages');
          if (msgs && msgs.children.length === 0) _pintarBienvenida(d, false);
        }
        if (_bcLive) {
          try { _bcLive.postMessage({ type: 'pulso_sync', diag: d }); } catch (_) {}
        }
      } catch (_) {}
    });

    es.onerror = () => {
      _sseConectado = false;
      if (_diag) _actualizarEstadoVisual(_diag, false);
      try { es.close(); } catch (_) {}
      _sseSource = null;
      _sseReconnectTimer = setTimeout(_conectarStreamSSE, 6000);
    };
  }

  async function _cargarDiagnostico(renderChat = false, forzarRed = false) {
    if (!_tieneSesion()) return;
    const per = _getPeriodoActivo();
    if (!forzarRed && _diagCache.has(per)) {
      _diag = _diagCache.get(per);
      _actualizarEstadoVisual(_diag);
      if (renderChat && _abierto && !_chatLimpiado) _pintarBienvenida(_diag, true);
      return;
    }
    try {
      const res = await fetch(`/api/bot/diagnostico?periodo=${encodeURIComponent(per)}&_t=${Date.now()}`, {
        credentials: 'same-origin',
        cache: 'no-store',
      });
      if (!res.ok) return;
      const d = await res.json();
      if (!d || !d.ok) return;
      const prev = _diagCache.get(per) || _diag;
      _procesarCambioEnVivo(prev, d);
      if (renderChat && _abierto) {
        _pintarBienvenida(d, true);
      }
    } catch (_) {}
  }

  async function _enviarPregunta(pregunta) {
    _agregarBurbujaUser(pregunta);

    // 1. Respuesta INSTANTANEA (0 ms) desde el diagnostico ya cargado en memoria
    const per = _getPeriodoActivo();
    const diagActual = _diagCache.get(per) || _diag;
    const localResp = _responderLocal(pregunta, diagActual);
    if (localResp) {
      if (localResp.esBriefing) {
        _emitirBriefing(diagActual);
        return;
      }
      _agregarBurbujaBot(localResp.respuesta, localResp.tarjetas || [], localResp.texto_voz || '', localResp.sugerencias || [], true, localResp.chartSpec || null);
      if (_vozActiva && localResp.texto_voz) _hablar(localResp.texto_voz);
      return;
    }

    // 2. Fallback al backend para busquedas especificas (cliente, asesor, sede, documento)
    const typ = _mostrarTyping();
    try {
      const res = await fetch('/api/bot/chat', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ pregunta, periodo: per }),
      });
      const d = await res.json();
      if (typ) typ.remove();
      if (res.ok && d.ok) {
        _agregarBurbujaBot(d.respuesta, d.tarjetas || [], d.texto_voz || '', d.sugerencias || [], true);
        if (_vozActiva && d.texto_voz) _hablar(d.texto_voz);
      } else {
        _agregarBurbujaBot('No pude analizar tu consulta en este momento. Intenta de nuevo.');
      }
    } catch {
      if (typ) typ.remove();
      _agregarBurbujaBot('Hubo un error de conexión al consultar al servidor.');
    }
  }

  function _initBot() {
    if (!_tieneSesion()) {
      setTimeout(_initBot, 1500);
      return;
    }
    _construirUI();

    if (_bcLive) {
      _bcLive.onmessage = (ev) => {
        const data = ev.data || {};
        if (data.type === 'clear_chat') {
          _limpiarConversacion(false);
        } else if (data.type === 'pulso_sync' && data.diag) {
          const prev = _diagCache.get(data.diag.periodo || _getPeriodoActivo()) || _diag;
          _procesarCambioEnVivo(prev, data.diag);
        }
      };
    }

    // Reconectar SSE si el usuario cambia el selector de periodo del tablero o vuelve a la pestana
    const selPer = document.getElementById('f-periodo');
    if (selPer) {
      selPer.addEventListener('change', () => {
        _conectarStreamSSE();
        _cargarDiagnostico(_abierto && !_chatLimpiado, true);
      });
    }
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden && _tieneSesion()) {
        _conectarStreamSSE();
        _cargarDiagnostico(false, true);
      }
    });

    setTimeout(() => {
      _conectarStreamSSE();
      // Respaldo periodico ligero cada 60s por si algun proxy intermedio pausa SSE
      setInterval(() => {
        if (!document.hidden && _tieneSesion() && !_sseConectado) {
          _cargarDiagnostico(false, true);
        }
      }, 60000);
    }, 900);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => setTimeout(_initBot, 800));
  } else {
    setTimeout(_initBot, 800);
  }

  window.abrirPulsoBot = () => { _construirUI(); _togglePanel(true); };
})();
