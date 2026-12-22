(function () {
  "use strict";

  let _mgcData = null;
  let _mgcOrden = "venta"; // 'venta' | 'mg_asc' | 'arrastre'
  let _mgcBusqueda = "";
  let _mgcExpandidos = new Map(); // cliente_key -> { loading, data, facturaFiltro }
  let _mgcAbort = null;

  const _esc = (s) =>
    typeof escHtml === "function"
      ? escHtml(s)
      : String(s ?? "")
          .replace(/&/g, "&amp;")
          .replace(/</g, "&lt;")
          .replace(/>/g, "&gt;")
          .replace(/"/g, "&quot;");

  function _fmt2(v) {
    const n = Number(v || 0);
    const sign = n < 0 ? "-" : "";
    return (
      sign +
      "$" +
      Math.abs(n).toLocaleString("en-US", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      })
    );
  }

  function _fmt0(v) {
    const n = Number(v || 0);
    const sign = n < 0 ? "-" : "";
    return sign + "$" + Math.round(Math.abs(n)).toLocaleString("en-US");
  }

  function _badgeMgPct(pct, umbral, esNcPura) {
    const p = Number(pct || 0);
    if (esNcPura) {
      return `<span class="inline-flex items-center px-2 py-0.5 rounded-md text-[10.5px] font-bold bg-purple-50 text-purple-800 border border-purple-200" title="Nota de Crédito de devolución (margen original del documento: ${p.toFixed(2)}%)">NC · ${p.toFixed(2)}%</span>`;
    }
    if (p < 0) {
      return `<span class="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-extrabold bg-rose-600 text-white">${p.toFixed(2)}%</span>`;
    }
    if (p < Math.min(15, umbral)) {
      return `<span class="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-extrabold bg-amber-300/90 text-amber-950 border border-amber-500">${p.toFixed(2)}%</span>`;
    }
    if (p < umbral) {
      return `<span class="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-bold bg-amber-100 text-amber-900 border border-amber-300">${p.toFixed(2)}%</span>`;
    }
    if (p >= 35) {
      return `<span class="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-bold bg-emerald-100 text-emerald-800 border border-emerald-200">${p.toFixed(2)}%</span>`;
    }
    return `<span class="inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-semibold bg-slate-100 text-slate-700 border border-slate-200">${p.toFixed(2)}%</span>`;
  }

  function _leerQueryFiltros() {
    const modo = (document.getElementById("mgc-modo-fecha")?.value || "periodo").trim();
    const perTop = (document.getElementById("f-periodo")?.value || (typeof lastData !== "undefined" && lastData?.periodo) || "").trim();
    const diaTop = (document.getElementById("f-dia")?.value || (typeof fechaFiltro !== "undefined" ? fechaFiltro : "") || "").trim();
    const corteTop = (typeof corteHastaFiltro !== "undefined" && corteHastaFiltro)
      ? String(corteHastaFiltro)
      : (document.getElementById("f-corte-hasta")?.value || "").trim();

    const ubiLocal = (document.getElementById("mgc-ubi")?.value || "").trim();
    const aseLocal = (document.getElementById("mgc-asesor")?.value || "").trim();
    const umbral = Number(document.getElementById("mgc-umbral")?.value || 20);
    const soloBajos = (document.getElementById("mgc-solo-bajos")?.value || "0").trim();
    const inter = (document.getElementById("mgc-intercompany")?.value || "todos").trim();
    const incNc = document.getElementById("mgc-inc-nc")?.checked ? "1" : "0";
    const regOn = typeof aplicarReglas !== "undefined" ? (aplicarReglas ? "1" : "0") : "1";

    const qs = new URLSearchParams();
    qs.set("modo_fecha", modo);
    qs.set("periodo", perTop);
    if (modo === "rango") {
      qs.set("fecha_inicio", document.getElementById("mgc-fini")?.value || "");
      qs.set("fecha_fin", document.getElementById("mgc-ffin")?.value || "");
    } else if (modo === "dia") {
      qs.set("dia", document.getElementById("mgc-dia")?.value || "");
    } else {
      if (diaTop) qs.set("dia", diaTop);
      if (corteTop) qs.set("corte_hasta", corteTop);
    }
    if (ubiLocal) qs.set("ubi", ubiLocal);
    if (aseLocal) qs.set("asesor", aseLocal);
    qs.set("umbral_mg", String(umbral));
    qs.set("solo_bajos", soloBajos);
    qs.set("incluir_nc", incNc);
    qs.set("reglas", regOn);
    qs.set("filtro_intercompany", inter);
    return { qs, umbral };
  }

  window.cambiarModoFechaMargenClientes = function () {
    const modo = (document.getElementById("mgc-modo-fecha")?.value || "periodo").trim();
    const wRango = document.getElementById("mgc-wrap-rango");
    const wDia = document.getElementById("mgc-wrap-dia");
    if (wRango) wRango.classList.toggle("hidden", modo !== "rango");
    if (wDia) wDia.classList.toggle("hidden", modo !== "dia");

    const now = new Date();
    const pad2 = (n) => String(n).padStart(2, "0");
    const hoyIso = `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
    const iniMesIso = `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-01`;

    if (modo === "rango") {
      const fi = document.getElementById("mgc-fini");
      const ff = document.getElementById("mgc-ffin");
      if (fi && !fi.value) fi.value = iniMesIso;
      if (ff && !ff.value) ff.value = hoyIso;
    } else if (modo === "dia") {
      const fd = document.getElementById("mgc-dia");
      if (fd && !fd.value) fd.value = hoyIso;
    }
    cargarMargenClientes();
  };

  window.cambiarOrdenMargenClientes = function (ord) {
    _mgcOrden = ord || "venta";
    const mapBtns = {
      venta: "mgc-ord-venta",
      mg_asc: "mgc-ord-mg",
      arrastre: "mgc-ord-arrastre",
    };
    Object.keys(mapBtns).forEach((k) => {
      const b = document.getElementById(mapBtns[k]);
      if (!b) return;
      b.className =
        k === _mgcOrden
          ? "px-2.5 py-1 text-[11px] font-bold rounded-lg bg-brand-dark text-white"
          : "px-2.5 py-1 text-[11px] font-bold rounded-lg bg-slate-100 text-slate-700 hover:bg-slate-200";
    });
    renderTablaMargenClientes();
  };

  window.filtrarTablaMargenClientes = function (q) {
    _mgcBusqueda = String(q || "").trim().toLowerCase();
    renderTablaMargenClientes();
  };

  async function cargarMargenClientes(syncDesdeTopbar) {
    const tbody = document.getElementById("mgc-tbody");
    if (!tbody) return;

    if (syncDesdeTopbar) {
      const topUbi = document.getElementById("f-ubi")?.value || "";
      const topAse = document.getElementById("f-asesor")?.value || "";
      const selUbi = document.getElementById("mgc-ubi");
      const selAse = document.getElementById("mgc-asesor");
      if (selUbi && topUbi) selUbi.value = topUbi;
      if (selAse && topAse) {
        if (!Array.from(selAse.options).some((o) => o.value === topAse)) {
          const opt = document.createElement("option");
          opt.value = topAse;
          opt.textContent = topAse;
          selAse.appendChild(opt);
        }
        selAse.value = topAse;
      }
    }

    if (_mgcAbort) {
      try { _mgcAbort.abort(); } catch (_) {}
    }
    _mgcAbort = new AbortController();
    _mgcExpandidos.clear();

    const { qs } = _leerQueryFiltros();
    tbody.innerHTML =
      '<tr><td colspan="9" class="px-4 py-8 text-center text-slate-400 font-medium">Consultando facturación, costos y márgenes por cliente...</td></tr>';

    try {
      const res = await fetch("/api/margen_clientes?" + qs.toString(), {
        signal: _mgcAbort.signal,
      });
      if (res.status === 403) {
        tbody.innerHTML =
          '<tr><td colspan="9" class="px-4 py-8 text-center text-rose-600 font-bold">Tu rol actual no tiene permisos para auditar costos por cliente.</td></tr>';
        return;
      }
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      _mgcData = data;
      _poblarSelectAsesores(data.asesores || []);
      _renderKpisMargenClientes(data.kpis || {}, data.umbral_mg || 20);
      const badgePer = document.getElementById("mgc-periodo-badge");
      if (badgePer) badgePer.textContent = data.etiqueta_periodo || "Periodo activo";
      renderTablaMargenClientes();
    } catch (err) {
      if (err && err.name === "AbortError") return;
      tbody.innerHTML =
        '<tr><td colspan="9" class="px-4 py-8 text-center text-rose-600">Error al consultar margen por cliente.</td></tr>';
    }
  }
  window.cargarMargenClientes = cargarMargenClientes;

  function _poblarSelectAsesores(lista) {
    const sel = document.getElementById("mgc-asesor");
    if (!sel) return;
    const prev = sel.value || "";
    let html = '<option value="">Todos los Asesores (' + lista.length + ')</option>';
    lista.forEach((a) => {
      const tagBajos = a.clientes_bajos > 0 ? ` · ⚠ ${a.clientes_bajos} cli. bajo` : "";
      const selAttr =
        prev && (prev === a.cod || prev.toUpperCase() === String(a.nombre || "").toUpperCase())
          ? "selected"
          : "";
      html += `<option value="${_esc(a.cod)}" ${selAttr}>${_esc(a.nombre)} — MG ${Number(a.mg_pct || 0).toFixed(2)}%${_esc(tagBajos)}</option>`;
    });
    sel.innerHTML = html;
  }

  function _renderKpisMargenClientes(k, umbral) {
    const bar = document.getElementById("mgc-kpis-bar");
    if (!bar) return;
    const bajos = Number(k.clientes_bajos || 0);
    const negs = Number(k.clientes_negativos || 0);
    const mgPct = Number(k.mg_pct || 0);
    const mgSin = Number(k.mg_sin_bajos_pct || 0);
    const drag = Number(k.arrastre_bajos_pts || 0);

    bar.innerHTML = `
      <div class="tc-kpi-card tc-kpi-accent-sky bg-white rounded-xl border border-slate-200">
        <p class="tc-kpi-label">Clientes Facturados</p>
        <p class="tc-kpi-value text-slate-900">${fmtInt(k.total_clientes || 0)}</p>
        <div class="border-t border-slate-100 text-[11px] font-semibold ${bajos > 0 ? "text-amber-800" : "text-slate-500"}">
          ${bajos} con MG &lt; ${umbral}%${negs > 0 ? ` · <span class="text-rose-700 font-bold">${negs} en pérdida</span>` : ""}
        </div>
      </div>

      <div class="tc-kpi-card tc-kpi-accent-indigo bg-white rounded-xl border border-slate-200">
        <p class="tc-kpi-label">Venta Neta Sin IGV</p>
        <p class="tc-kpi-value text-slate-900">${_fmt0(k.venta_neta_usd)}</p>
        <div class="border-t border-slate-100 text-[11px] text-slate-500 font-medium">
          Bruto: ${_fmt0(k.venta_bruta_usd)} | NC: <span class="text-rose-600 font-semibold">${_fmt0(k.nc_usd)}</span>
        </div>
      </div>

      <div class="tc-kpi-card tc-kpi-accent-amber bg-white rounded-xl border border-slate-200">
        <p class="tc-kpi-label">Costo Oficial (CostoDolar)</p>
        <p class="tc-kpi-value text-slate-900">${_fmt2(k.costo_usd)}</p>
        <div class="border-t border-slate-100 text-[11px] text-slate-500 font-medium">
          Ratio Costo/Venta: ${k.venta_neta_usd > 0 ? (100 - mgPct).toFixed(2) : "0.00"}%
        </div>
      </div>

      <div class="tc-kpi-card tc-kpi-accent-emerald bg-white rounded-xl border border-slate-200">
        <p class="tc-kpi-label">Margen Oficial · % MG</p>
        <div class="flex items-baseline justify-between gap-2">
          <p class="tc-kpi-value ${k.margen_usd < 0 ? "text-rose-700" : "text-emerald-800"}">${_fmt2(k.margen_usd)}</p>
          <span class="px-2 py-0.5 rounded-md text-xs font-extrabold ${mgPct >= 35 ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-900"}">${mgPct.toFixed(2)}%</span>
        </div>
        <div class="border-t border-slate-100 text-[11px] text-slate-500 font-medium">
          Cuadre 100% con Velocímetros
        </div>
      </div>

      <div class="tc-kpi-card tc-kpi-accent-rose bg-white rounded-xl border border-slate-200 col-span-2 sm:col-span-1">
        <p class="tc-kpi-label">Arrastre por Clientes MG Bajo</p>
        <p class="tc-kpi-value ${drag < -0.05 ? "text-rose-600" : "text-slate-800"}">${drag <= 0 ? drag.toFixed(2) : "+" + drag.toFixed(2)} pts</p>
        <div class="border-t border-slate-100 text-[11px] text-slate-600 font-medium">
          Sin esos ${bajos} cli. el MG sería <strong>${mgSin.toFixed(2)}%</strong>
        </div>
      </div>
    `;
  }

  function _obtenerClientesFiltradosOrdenados() {
    if (!_mgcData || !Array.isArray(_mgcData.clientes)) return [];
    let arr = _mgcData.clientes.slice();
    if (_mgcBusqueda) {
      arr = arr.filter((c) =>
        `${c.cliente_ruc} ${c.cliente_nombre} ${c.asesor} ${c.sede}`
          .toLowerCase()
          .includes(_mgcBusqueda)
      );
    }
    if (_mgcOrden === "mg_asc") {
      // Poner ventas reales de menor % MG primero y devoluciones NC puras al final
      arr.sort((a, b) => (Number(Boolean(a.es_nc_pura)) - Number(Boolean(b.es_nc_pura))) || (a.mg_pct - b.mg_pct) || (b.venta_neta_usd - a.venta_neta_usd));
    } else if (_mgcOrden === "arrastre") {
      arr.sort((a, b) => a.impacto_mg_pts - b.impacto_mg_pts || a.mg_pct - b.mg_pct);
    } else {
      arr.sort((a, b) => b.venta_neta_usd - a.venta_neta_usd);
    }
    return arr;
  }

  function renderTablaMargenClientes() {
    const tbody = document.getElementById("mgc-tbody");
    const tfoot = document.getElementById("mgc-tfoot");
    if (!tbody || !tfoot) return;

    const lista = _obtenerClientesFiltradosOrdenados();
    const umbral = Number(_mgcData?.umbral_mg ?? 20);

    if (!lista.length) {
      tbody.innerHTML =
        '<tr><td colspan="9" class="px-4 py-8 text-center text-slate-400">No se encontraron clientes para los filtros seleccionados.</td></tr>';
      tfoot.innerHTML = "";
      return;
    }

    let sumBruto = 0,
      sumNeto = 0,
      sumCosto = 0,
      sumMg = 0,
      sumFa = 0,
      sumNc = 0;

    const rowsHtml = [];
    lista.forEach((c) => {
      sumBruto += Number(c.monto_bruto_usd || 0);
      sumNeto += Number(c.venta_neta_usd || 0);
      sumCosto += Number(c.costo_usd || 0);
      sumMg += Number(c.margen_usd || 0);
      sumFa += Number(c.docs_fa || 0);
      sumNc += Number(c.docs_nc || 0);

      const expState = _mgcExpandidos.get(c.cliente_key);
      const abierto = Boolean(expState);

      let rowCls = "cursor-pointer transition";
      if (!c.es_nc_pura && (c.margen_usd < 0 || c.mg_pct < 0)) {
        rowCls += " tc-mgcli-row-loss";
      } else if (c.es_bajo) {
        rowCls += " tc-mgcli-row-warn";
      }

      const imp = Number(c.impacto_mg_pts || 0);
      const impHtml =
        imp <= -0.15
          ? `<span class="font-extrabold text-rose-700" title="Este cliente mueve ${imp.toFixed(2)} puntos el % MG del vendedor">${imp.toFixed(2)} pts</span>`
          : imp >= 0.15
          ? `<span class="font-semibold text-emerald-700">+${imp.toFixed(2)} pts</span>`
          : `<span class="text-slate-400">${imp >= 0 ? "+" : ""}${imp.toFixed(2)}</span>`;

      const docsTxt = `${c.docs_fa} FA${c.docs_nc > 0 ? ` · <span class="text-rose-600 font-bold">${c.docs_nc} NC</span>` : ""}`;
      const ckeyAttr = _esc(c.cliente_key);

      rowsHtml.push(`
        <tr class="${rowCls}" data-mgc-ckey="${ckeyAttr}" onclick="window.toggleDetalleMargenCliente(this.getAttribute('data-mgc-ckey'))">
          <td class="px-3 py-2">
            <div class="flex items-center gap-2 min-w-0">
              <span class="inline-flex items-center justify-center w-5 h-5 rounded border ${abierto ? "bg-brand-dark text-white border-brand-dark" : "bg-white text-slate-700 border-slate-300"} font-mono text-xs font-bold leading-none select-none shrink-0">
                ${abierto ? "&minus;" : "+"}
              </span>
              <div class="min-w-0">
                <div class="flex items-center gap-1.5">
                  <span class="font-bold text-slate-900 truncate max-w-[330px]" title="${_esc(c.cliente_nombre)}">${_esc(c.cliente_nombre)}</span>
                  ${c.es_bajo ? '<span class="px-1.5 py-0.2 rounded text-[9px] font-extrabold bg-amber-500/20 text-amber-950 border border-amber-500/40 shrink-0">MG BAJO</span>' : ""}
                  ${c.es_nc_pura ? '<span class="px-1.5 py-0.2 rounded text-[9px] font-bold bg-purple-100 text-purple-800 border border-purple-200 shrink-0">DEVOLUCIÓN NC</span>' : ""}
                </div>
                ${c.cliente_ruc ? `<div class="text-[10px] font-mono text-slate-400 leading-tight">RUC ${_esc(c.cliente_ruc)}</div>` : ""}
              </div>
            </div>
          </td>
          <td class="px-2.5 py-2 text-[11px] text-slate-600 whitespace-nowrap">
            <span class="font-semibold text-slate-800">${_esc(c.asesor)}</span>
            ${c.sede ? `<span class="text-[10px] text-slate-400"> · ${_esc(c.sede)}</span>` : ""}
          </td>
          <td class="px-2.5 py-2 text-center text-[11px] whitespace-nowrap">${docsTxt}</td>
          <td class="px-2.5 py-2 text-right font-medium text-slate-700 whitespace-nowrap">${_fmt2(c.monto_bruto_usd)}</td>
          <td class="px-2.5 py-2 text-right font-bold ${c.venta_neta_usd < 0 ? "text-rose-700" : "text-slate-900"} whitespace-nowrap">${_fmt2(c.venta_neta_usd)}</td>
          <td class="px-2.5 py-2 text-right font-medium text-slate-700 whitespace-nowrap">${_fmt2(c.costo_usd)}</td>
          <td class="px-2.5 py-2 text-right font-extrabold ${c.margen_usd < 0 ? "text-rose-700" : "text-slate-900"} whitespace-nowrap">${_fmt2(c.margen_usd)}</td>
          <td class="px-2.5 py-2 text-right whitespace-nowrap">${_badgeMgPct(c.mg_pct, umbral, c.es_nc_pura)}</td>
          <td class="px-2.5 py-2 text-right text-[11px] whitespace-nowrap">${impHtml}</td>
        </tr>
      `);

      if (abierto) {
        rowsHtml.push(_renderSubfilaDetalleCliente(c, expState, umbral));
      }
    });

    tbody.innerHTML = rowsHtml.join("");

    const totPct = sumNeto > 0 ? ((sumMg / sumNeto) * 100).toFixed(2) : "0.00";
    tfoot.innerHTML = `
      <tr class="tc-compact-tfoot font-extrabold text-xs">
        <td colspan="2" class="px-3 py-2.5">TOTAL OFICIAL (${fmtInt(lista.length)} clientes)</td>
        <td class="px-2.5 py-2.5 text-center whitespace-nowrap">${fmtInt(sumFa)} FA${sumNc > 0 ? ` / ${fmtInt(sumNc)} NC` : ""}</td>
        <td class="px-2.5 py-2.5 text-right whitespace-nowrap">${_fmt2(sumBruto)}</td>
        <td class="px-2.5 py-2.5 text-right whitespace-nowrap">${_fmt2(sumNeto)}</td>
        <td class="px-2.5 py-2.5 text-right whitespace-nowrap">${_fmt2(sumCosto)}</td>
        <td class="px-2.5 py-2.5 text-right whitespace-nowrap">${_fmt2(sumMg)}</td>
        <td class="px-2.5 py-2.5 text-right whitespace-nowrap">${totPct}%</td>
        <td class="px-2.5 py-2.5 text-right whitespace-nowrap">-</td>
      </tr>
    `;
  }

  function _renderSubfilaDetalleCliente(cli, expState, umbral) {
    if (expState.loading) {
      return `
        <tr class="bg-slate-50">
          <td colspan="9" class="px-6 py-4 text-xs text-slate-500 font-medium">
            Cargando facturas amarradas y repuestos comprados por <strong>${_esc(cli.cliente_nombre)}</strong>...
          </td>
        </tr>
      `;
    }
    const det = expState.data || {};
    const facturas = det.facturas || [];
    const repuestosAll = det.repuestos || [];
    const facActiva = expState.facturaFiltro || "";
    const repuestos = facActiva
      ? repuestosAll.filter((r) => String(r.comprobante) === String(facActiva))
      : repuestosAll;

    const codSpringBadge = det.cliente_cod
      ? `<span class="px-2 py-0.5 rounded bg-slate-800 text-sky-200 font-mono text-[10.5px] font-bold">Cód. Cliente Spring: ${_esc(det.cliente_cod)}</span>`
      : "";

    const pillsFacturas = facturas
      .map((fa) => {
        const esNc = fa.tipo === "NC" || fa.venta_neta_usd < 0;
        const sel = String(facActiva) === String(fa.comprobante);
        const clsPill = sel
          ? "bg-brand-dark text-white border-brand-dark shadow-sm"
          : esNc
          ? "bg-rose-50 text-rose-900 border-rose-200 hover:bg-rose-100"
          : fa.mg_pct < umbral
          ? "bg-amber-50 text-amber-950 border-amber-300 hover:bg-amber-100"
          : "bg-white text-slate-800 border-slate-200 hover:bg-slate-100";
        const compSafe = _esc(fa.comprobante);
        const ckeySafe = _esc(cli.cliente_key);
        return `
          <div class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] transition ${clsPill}">
            <button type="button" data-ck="${ckeySafe}" data-cp="${compSafe}" onclick="event.stopPropagation(); window.filtrarFacturaDetalleCliente(this.getAttribute('data-ck'), this.getAttribute('data-cp'))" class="inline-flex items-center gap-1.5 font-semibold text-left">
              <span class="px-1 py-0.2 rounded text-[9.5px] font-extrabold ${esNc ? "bg-rose-600 text-white" : "bg-emerald-600 text-white"}">${_esc(fa.tipo)}</span>
              <span class="font-mono font-bold">${_esc(fa.nro_documento)}</span>
              <span class="opacity-75 text-[10px]">${_esc(fa.fecha)}</span>
              <span class="font-extrabold">${_fmt2(fa.venta_neta_usd)}</span>
              <span class="text-[10px] font-bold">(${Number(fa.mg_pct || 0).toFixed(2)}% MG)</span>
            </button>
            <button type="button" onclick="event.stopPropagation(); if(typeof descargarFacturaPDF==='function') descargarFacturaPDF('${compSafe}', 0);" title="Ver PDF del comprobante" class="px-1.5 py-0.5 rounded text-[9.5px] font-bold bg-sky-100 text-sky-800 hover:bg-sky-700 hover:text-white transition">PDF</button>
            <button type="button" onclick="event.stopPropagation(); if(typeof descargarFacturaPDF==='function') descargarFacturaPDF('${compSafe}', 1);" title="Descargar PDF" class="px-1 py-0.5 rounded text-[9.5px] font-bold bg-slate-100 text-slate-600 hover:bg-slate-300 hover:text-slate-900 transition">&darr;</button>
          </div>
        `;
      })
      .join("");

    const filasRep = repuestos.length
      ? repuestos
          .map((it) => {
            const esNc = it.tipo === "NC" || it.venta_neta_usd < 0;
            const bajo = !esNc && it.mg_pct < umbral;
            const compSafe = _esc(it.comprobante);
            return `
              <tr class="${it.mg_pct < 0 && !esNc ? "bg-rose-50/80" : bajo ? "bg-amber-50/75" : "bg-white"} hover:bg-sky-50/60">
                <td class="px-2.5 py-1.5 whitespace-nowrap">
                  <div class="inline-flex items-center gap-1">
                    <span class="px-1 py-0.2 rounded text-[9px] font-extrabold ${esNc ? "bg-rose-100 text-rose-700" : "bg-emerald-100 text-emerald-800"}">${_esc(it.tipo)}</span>
                    <span class="font-mono font-bold text-[11px] text-slate-800">${_esc(it.nro_documento)}</span>
                    <button type="button" onclick="event.stopPropagation(); if(typeof descargarFacturaPDF==='function') descargarFacturaPDF('${compSafe}', 0);" title="Abrir PDF de esta factura" class="px-1.5 py-0.2 rounded text-[9.5px] font-bold bg-sky-50 text-sky-700 border border-sky-200 hover:bg-sky-600 hover:text-white transition">PDF</button>
                  </div>
                </td>
                <td class="px-2.5 py-1.5 text-[11px] text-slate-500 whitespace-nowrap">${_esc(it.fecha)}${it.hora ? " " + _esc(it.hora) : ""}</td>
                <td class="px-2.5 py-1.5 font-mono text-[11px] font-bold text-slate-800 whitespace-nowrap">${_esc(it.codigo)}</td>
                <td class="px-2.5 py-1.5 text-[11px] text-slate-800 max-w-[320px] truncate" title="${_esc(it.descripcion)}">${_esc(it.descripcion)}</td>
                <td class="px-2.5 py-1.5 text-right font-semibold text-slate-700 whitespace-nowrap">${Number(it.cantidad || 0)}</td>
                <td class="px-2.5 py-1.5 text-right text-slate-600 whitespace-nowrap">${_fmt2(it.precio_unit_usd)}</td>
                <td class="px-2.5 py-1.5 text-right text-slate-600 whitespace-nowrap">${_fmt2(it.costo_unit_usd)}</td>
                <td class="px-2.5 py-1.5 text-right font-bold text-slate-900 whitespace-nowrap">${_fmt2(it.venta_neta_usd)}</td>
                <td class="px-2.5 py-1.5 text-right text-slate-700 whitespace-nowrap">${_fmt2(it.costo_usd)}</td>
                <td class="px-2.5 py-1.5 text-right font-extrabold ${it.margen_usd < 0 ? "text-rose-700" : "text-slate-900"} whitespace-nowrap">${_fmt2(it.margen_usd)}</td>
                <td class="px-2.5 py-1.5 text-right whitespace-nowrap">${_badgeMgPct(it.mg_pct, umbral, esNc)}</td>
              </tr>
            `;
          })
          .join("")
      : '<tr><td colspan="11" class="px-4 py-4 text-center text-slate-400">Sin ítems para este comprobante.</td></tr>';

    const ckeySafe = _esc(cli.cliente_key);
    return `
      <tr class="bg-slate-100/85 border-y-2 border-sky-200">
        <td colspan="9" class="p-3">
          <div class="rounded-xl bg-white border border-slate-200 p-3 shadow-sm space-y-2.5">
            <div class="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-100">
              <div class="flex flex-wrap items-center gap-2">
                <span class="text-xs font-extrabold text-slate-900">${_esc(cli.cliente_nombre)}</span>
                ${cli.cliente_ruc ? `<span class="px-2 py-0.5 rounded bg-slate-100 text-slate-700 font-mono text-[10.5px] font-semibold">RUC ${_esc(cli.cliente_ruc)}</span>` : ""}
                ${codSpringBadge}
              </div>
              <span class="text-[11px] text-slate-500 font-medium">Clic en un comprobante para filtrar sus repuestos o abrir su PDF oficial</span>
            </div>

            <div class="flex flex-wrap items-center gap-1.5">
              <button type="button" data-ck="${ckeySafe}" onclick="event.stopPropagation(); window.filtrarFacturaDetalleCliente(this.getAttribute('data-ck'), '')" class="px-2.5 py-1 rounded-lg border text-[11px] font-bold transition ${!facActiva ? "bg-brand-teal text-white border-brand-teal" : "bg-slate-50 text-slate-700 border-slate-200 hover:bg-slate-100"}">
                Todas (${facturas.length} doc · ${repuestosAll.length} ítems)
              </button>
              ${pillsFacturas}
            </div>

            <div class="overflow-x-auto border border-slate-200 rounded-lg">
              <table class="w-full text-left border-collapse text-[11px]">
                <thead class="bg-slate-100 text-slate-700">
                  <tr>
                    <th class="px-2.5 py-1.5 whitespace-nowrap">Factura / Comprobante</th>
                    <th class="px-2.5 py-1.5 whitespace-nowrap">Fecha</th>
                    <th class="px-2.5 py-1.5 whitespace-nowrap">Código Repuesto</th>
                    <th class="px-2.5 py-1.5">Descripción del Repuesto</th>
                    <th class="px-2.5 py-1.5 text-right whitespace-nowrap">Cant.</th>
                    <th class="px-2.5 py-1.5 text-right whitespace-nowrap">P. Venta Unit.</th>
                    <th class="px-2.5 py-1.5 text-right whitespace-nowrap">Costo Unit.</th>
                    <th class="px-2.5 py-1.5 text-right whitespace-nowrap">Venta Neta</th>
                    <th class="px-2.5 py-1.5 text-right whitespace-nowrap">Costo Total</th>
                    <th class="px-2.5 py-1.5 text-right whitespace-nowrap">Margen USD</th>
                    <th class="px-2.5 py-1.5 text-right whitespace-nowrap">% MG</th>
                  </tr>
                </thead>
                <tbody class="divide-y divide-slate-100">${filasRep}</tbody>
              </table>
            </div>
          </div>
        </td>
      </tr>
    `;
  }

  window.toggleDetalleMargenCliente = async function (clienteKey) {
    if (!clienteKey) return;
    if (_mgcExpandidos.has(clienteKey)) {
      _mgcExpandidos.delete(clienteKey);
      renderTablaMargenClientes();
      return;
    }
    _mgcExpandidos.set(clienteKey, { loading: true, data: null, facturaFiltro: "" });
    renderTablaMargenClientes();

    try {
      const { qs } = _leerQueryFiltros();
      qs.set("cliente_key", clienteKey);
      const res = await fetch("/api/margen_clientes/detalle?" + qs.toString());
      if (!res.ok) throw new Error("HTTP " + res.status);
      const det = await res.json();
      _mgcExpandidos.set(clienteKey, { loading: false, data: det, facturaFiltro: "" });
      renderTablaMargenClientes();
    } catch (_) {
      _mgcExpandidos.delete(clienteKey);
      renderTablaMargenClientes();
      if (typeof window.mostrarToast === "function") {
        window.mostrarToast("No se pudo cargar el detalle de facturas del cliente.", "err");
      }
    }
  };

  window.filtrarFacturaDetalleCliente = function (clienteKey, comprobante) {
    const st = _mgcExpandidos.get(clienteKey);
    if (!st) return;
    st.facturaFiltro =
      String(st.facturaFiltro) === String(comprobante) ? "" : String(comprobante || "");
    renderTablaMargenClientes();
  };

  window.exportarMargenClientesExcel = async function () {
    const lista = _obtenerClientesFiltradosOrdenados();
    if (!lista.length) {
      if (typeof window.mostrarToast === "function") {
        window.mostrarToast("No hay clientes en pantalla para exportar.", "warn");
      }
      return;
    }
    const selAse = document.getElementById("mgc-asesor");
    const aseTxt =
      selAse && selAse.value
        ? selAse.options[selAse.selectedIndex].textContent.trim()
        : "Todos los Asesores";
    const perTxt = _mgcData?.etiqueta_periodo || "Periodo";

    let sB = 0, sN = 0, sC = 0, sM = 0;
    const filas = lista.map((c) => {
      sB += Number(c.monto_bruto_usd || 0);
      sN += Number(c.venta_neta_usd || 0);
      sC += Number(c.costo_usd || 0);
      sM += Number(c.margen_usd || 0);
      return [
        c.cliente_ruc || "",
        c.cliente_nombre || "",
        c.asesor || "",
        c.sede || "",
        c.docs_fa || 0,
        c.docs_nc || 0,
        Number((c.monto_bruto_usd || 0).toFixed(2)),
        Number((c.venta_neta_usd || 0).toFixed(2)),
        Number((c.costo_usd || 0).toFixed(2)),
        Number((c.margen_usd || 0).toFixed(2)),
        `${Number(c.mg_pct || 0).toFixed(2)}%`,
        `${Number(c.impacto_mg_pts || 0).toFixed(2)} pts`,
      ];
    });
    const totPct = sN > 0 ? ((sM / sN) * 100).toFixed(2) : "0.00";
    filas.push([
      `TOTAL (${lista.length} clientes)`,
      "", "", "", "", "",
      Number(sB.toFixed(2)),
      Number(sN.toFixed(2)),
      Number(sC.toFixed(2)),
      Number(sM.toFixed(2)),
      `${totPct}%`,
      "",
    ]);

    if (typeof window.enviarPayloadExcelModulo === "function") {
      await window.enviarPayloadExcelModulo({
        titulo: "Auditoría de Margen por Cliente y Asesor",
        subtitulo: `${perTxt} • Vendedor: ${aseTxt}`,
        nombre_archivo: `Margen_Clientes_${perTxt.replace(/[^A-Za-z0-9_-]/g, "_")}`,
        hojas: [
          {
            nombre: "Margen_Por_Cliente",
            kpis_texto: `Clientes: ${lista.length} | Venta Neta: ${_fmt2(sN)} | Costo USD: ${_fmt2(sC)} | Margen USD: ${_fmt2(sM)} (${totPct}%)`,
            columnas: [
              "RUC Cliente",
              "Razón Social (ncliente)",
              "Asesor",
              "Sede",
              "Facturas",
              "NC",
              "Monto Bruto USD",
              "Venta Neta USD",
              "Costo USD",
              "Margen USD",
              "% MG",
              "Impacto MG Asesor",
            ],
            filas,
          },
        ],
      });
    }
  };

  window.validarCambiosVendedorSistemasERP = async function () {
    const box = document.getElementById("mgc-box-cambios-erp");
    if (!box) return;
    box.classList.remove("hidden");
    box.innerHTML = '<div class="text-xs text-slate-500 font-medium py-1">Consultando en vivo a Spring ERP (IN_Comprobante vs Cubo Acumulado)...</div>';

    try {
      const perTop = (document.getElementById("f-periodo")?.value || (typeof lastData !== "undefined" && lastData?.periodo) || "").trim();
      const res = await fetch("/api/auditoria_cambios_vendedor_erp?periodo=" + encodeURIComponent(perTop));
      const d = await res.json();
      if (!res.ok || !d.ok) {
        box.innerHTML = `<div class="text-xs text-rose-600 font-semibold">${_esc(d.detail || d.error || "Error al validar Spring ERP.")}</div>`;
        return;
      }
      if (!d.items || !d.items.length) {
        box.innerHTML = `
          <div class="flex items-center justify-between gap-2 px-3 py-2 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-900">
            <span><strong>Sin desfases en ${_esc(d.periodo)}:</strong> Todas las facturas de Spring coinciden al 100% con el cubo acumulado.</span>
            <button type="button" onclick="document.getElementById('mgc-box-cambios-erp').classList.add('hidden')" class="font-bold text-emerald-700 hover:underline">Cerrar</button>
          </div>
        `;
        return;
      }
      const filas = d.items.map((it) => `
        <tr class="border-t border-slate-100">
          <td class="px-2.5 py-1.5 font-mono font-bold text-slate-800 whitespace-nowrap">
            ${_esc(it.nro_documento)}
            <button type="button" onclick="if(typeof descargarFacturaPDF==='function') descargarFacturaPDF('${_esc(it.comprobante)}', 0);" class="ml-1 px-1.5 py-0.2 rounded text-[9.5px] font-bold bg-sky-100 text-sky-800 hover:bg-sky-700 hover:text-white">PDF</button>
          </td>
          <td class="px-2.5 py-1.5 text-slate-600 whitespace-nowrap">${_esc(it.fecha)}</td>
          <td class="px-2.5 py-1.5 font-semibold text-slate-800">${_esc(it.cliente)}</td>
          <td class="px-2.5 py-1.5 text-right font-bold text-slate-900 whitespace-nowrap">${_fmt2(it.venta_neta_usd)}</td>
          <td class="px-2.5 py-1.5 text-slate-500 whitespace-nowrap"><span class="line-through">${_esc(it.asesor_anterior)} (#${_esc(it.cod_anterior)})</span></td>
          <td class="px-2.5 py-1.5 font-bold text-sky-900 whitespace-nowrap">&rarr; ${_esc(it.asesor_actual_erp)} (#${_esc(it.cod_actual_erp)})</td>
          <td class="px-2.5 py-1.5 text-center whitespace-nowrap">
            ${it.contabilizado
              ? '<span class="px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-emerald-100 text-emerald-800 border border-emerald-300">&#10003; CONTABILIZADO</span>'
              : '<span class="px-2 py-0.5 rounded-full text-[10px] font-extrabold bg-amber-100 text-amber-900 border border-amber-300">PENDIENTE SYNC</span>'}
          </td>
        </tr>
      `).join("");

      box.innerHTML = `
        <div class="rounded-xl bg-sky-50/70 border border-sky-200 p-2.5 space-y-2">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="text-xs font-bold text-slate-900">
              Reasignaciones de Vendedor en Spring ERP (${_esc(d.periodo)}): <span class="text-brand-teal">${d.total_cambios} factura(s) · ${_fmt2(d.total_reasignado_usd)} Sin IGV</span>
            </div>
            <div class="flex items-center gap-2">
              ${d.pendientes_sync > 0 ? '<button type="button" onclick="if(typeof ejecutarSync===\'function\') ejecutarSync();" class="px-2.5 py-1 rounded-md bg-brand-teal text-white text-[11px] font-bold">Sincronizar ahora</button>' : ''}
              <button type="button" onclick="document.getElementById('mgc-box-cambios-erp').classList.add('hidden')" class="text-xs font-bold text-slate-500 hover:text-slate-800">&times; Cerrar</button>
            </div>
          </div>
          <div class="overflow-x-auto bg-white rounded-lg border border-slate-200">
            <table class="w-full text-left border-collapse text-[11px]">
              <thead class="bg-slate-100 text-slate-700 font-bold">
                <tr>
                  <th class="px-2.5 py-1.5">Factura</th>
                  <th class="px-2.5 py-1.5">Fecha</th>
                  <th class="px-2.5 py-1.5">Cliente</th>
                  <th class="px-2.5 py-1.5 text-right">Venta Sin IGV</th>
                  <th class="px-2.5 py-1.5">Antes (Cubo Spring)</th>
                  <th class="px-2.5 py-1.5">Vigente en Factura</th>
                  <th class="px-2.5 py-1.5 text-center">Estado en Tracto Pulso</th>
                </tr>
              </thead>
              <tbody>${filas}</tbody>
            </table>
          </div>
        </div>
      `;
    } catch (_) {
      box.innerHTML = '<div class="text-xs text-rose-600">Error de red al validar cambios ERP.</div>';
    }
  };

  // Sincronizar automaticamente si el usuario cambia filtros superiores estando en esta vista
  document.addEventListener("DOMContentLoaded", function () {
    ["f-periodo", "f-dia", "f-corte-hasta", "f-ubi", "f-asesor"].forEach(function (id) {
      const el = document.getElementById(id);
      if (el) {
        el.addEventListener("change", function () {
          if (typeof vistaActual !== "undefined" && vistaActual === "margen_clientes") {
            const modo = document.getElementById("mgc-modo-fecha")?.value || "periodo";
            if (modo === "periodo" || id === "f-ubi" || id === "f-asesor") {
              setTimeout(function () { cargarMargenClientes(id === "f-ubi" || id === "f-asesor"); }, 80);
            }
          }
        });
      }
    });
  });
})();
