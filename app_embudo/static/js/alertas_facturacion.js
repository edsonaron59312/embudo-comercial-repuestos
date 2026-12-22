(function () {
    "use strict";

    const STORAGE_PREFIX = "alertas_fac_vistas_v1_";
    let estado = {
        fecha: "",
        items: [],
        resumen: { total_docs: 0, ventas_docs: 0, nc_docs: 0, ventas_usd: 0, nc_usd: 0, neto_usd: 0 },
        filtro: "TODOS",
        busqueda: "",
        abierto: false,
        cargando: false,
        inicializado: false
    };

    function fmtUSD(val) {
        const num = Number(val || 0);
        const signo = num < 0 ? "-" : "";
        return signo + "$" + Math.abs(num).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    }

    function esc(str) {
        return String(str || "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;");
    }

    function leerVistos(fecha) {
        try {
            const raw = localStorage.getItem(STORAGE_PREFIX + (fecha || "hoy"));
            return new Set(raw ? JSON.parse(raw) : []);
        } catch (e) {
            return new Set();
        }
    }

    function guardarVistos(fecha, setVistos) {
        try {
            localStorage.setItem(STORAGE_PREFIX + (fecha || "hoy"), JSON.stringify(Array.from(setVistos).slice(-300)));
        } catch (e) {}
    }

    function inyectarEstilosFacturacion() {
        if (document.getElementById("tc-alertas-fac-styles")) return;
        const st = document.createElement("style");
        st.id = "tc-alertas-fac-styles";
        st.textContent = `
            #panel-campana-alertas-fac {
                display: flex;
                flex-direction: column;
                border-radius: 14px;
                background: #f8fafc;
                border: 1px solid #cbd5e1;
                box-shadow: 0 22px 48px -12px rgba(15, 23, 42, 0.28), 0 4px 12px -2px rgba(15, 23, 42, 0.08);
                font-variant-numeric: tabular-nums;
            }
            #panel-campana-alertas-fac.hidden {
                display: none !important;
            }
            .tc-fac-hdr {
                background: linear-gradient(135deg, #060b16 0%, #0b192c 55%, #074F69 100%);
                color: #ffffff;
                padding: 11px 14px;
                border-bottom: 1px solid rgba(56, 189, 248, 0.2);
            }
            .tc-fac-kpi-grid {
                display: grid;
                grid-template-columns: repeat(3, minmax(0, 1fr));
                gap: 7px;
                padding: 9px 11px;
                background: #ffffff;
                border-bottom: 1px solid #e2e8f0;
            }
            .tc-fac-kpi {
                border-radius: 9px;
                padding: 6px 8px;
                text-align: left;
                border: 1px solid transparent;
                position: relative;
                overflow: hidden;
            }
            .tc-fac-kpi-lbl {
                font-size: 9.5px;
                font-weight: 700;
                text-transform: uppercase;
                letter-spacing: 0.04em;
                display: flex;
                align-items: center;
                justify-content: space-between;
                gap: 4px;
            }
            .tc-fac-kpi-val {
                font-size: 13px;
                font-weight: 800;
                line-height: 1.25;
                margin-top: 2px;
                letter-spacing: -0.02em;
            }
            .tc-fac-kpi-ventas {
                background: linear-gradient(135deg, #e7faf0 0%, #f3fcf7 100%);
                border-color: #a7f3d0;
                color: #065f46;
            }
            .tc-fac-kpi-nc {
                background: linear-gradient(135deg, #ffeff2 0%, #fff7f8 100%);
                border-color: #fecdd3;
                color: #9f1239;
            }
            .tc-fac-kpi-neto {
                background: linear-gradient(135deg, #eaf4ff 0%, #f4f9ff 100%);
                border-color: #bfdbfe;
                color: #0c4a6e;
            }
            .tc-fac-toolbar {
                padding: 8px 11px;
                background: #f8fafc;
                border-bottom: 1px solid #e2e8f0;
                display: flex;
                flex-direction: column;
                gap: 6px;
            }
            .tc-fac-tabs {
                display: inline-flex;
                align-items: center;
                gap: 3px;
                padding: 2.5px;
                border-radius: 8px;
                background: #e2e8f0;
                width: 100%;
            }
            .tab-filtro-fac {
                flex: 1;
                display: inline-flex;
                align-items: center;
                justify-content: center;
                gap: 5px;
                padding: 4px 8px;
                border-radius: 6px;
                font-size: 11px;
                font-weight: 600;
                color: #475569;
                transition: all 130ms ease;
            }
            .tab-filtro-fac:hover:not(.active) {
                color: #0f172a;
                background: rgba(255, 255, 255, 0.55);
            }
            .tab-filtro-fac.active {
                background: #ffffff;
                color: #0f172a;
                font-weight: 700;
                box-shadow: 0 1px 2px rgba(15, 23, 42, 0.08);
            }
            .tc-fac-tab-cnt {
                font-size: 9.5px;
                font-weight: 700;
                padding: 0.5px 5px;
                border-radius: 999px;
                background: rgba(15, 23, 42, 0.07);
                color: #334155;
            }
            .tab-filtro-fac.active .tc-fac-tab-cnt {
                background: #e0f2fe;
                color: #0369a1;
            }
            .tc-fac-search-wrap {
                position: relative;
            }
            #input-buscar-alertas-fac {
                width: 100%;
                height: 28px;
                padding: 0 24px 0 27px;
                border-radius: 7px;
                border: 1px solid #cbd5e1;
                background: #ffffff;
                color: #0f172a;
                font-size: 11px;
                outline: none;
                transition: border-color 130ms ease, box-shadow 130ms ease;
            }
            #input-buscar-alertas-fac:focus {
                border-color: #0284c7;
                box-shadow: 0 0 0 2.5px rgba(2, 132, 199, 0.14);
            }
            .tc-fac-list {
                overflow-y: auto;
                padding: 7px 9px;
                display: flex;
                flex-direction: column;
                gap: 6px;
                background: #f1f5f9;
                flex: 1;
                min-height: 150px;
            }
            .tc-fac-item {
                background: #ffffff;
                border: 1px solid #e2e8f0;
                border-left: 3.5px solid #10b981;
                border-radius: 9px;
                padding: 7.5px 10px;
                transition: border-color 130ms ease, box-shadow 130ms ease, transform 120ms ease;
            }
            .tc-fac-item:hover {
                border-color: #cbd5e1;
                box-shadow: 0 3px 10px -3px rgba(15, 23, 42, 0.08);
            }
            .tc-fac-item.is-nc {
                border-left-color: #f43f5e;
                background: linear-gradient(90deg, #fff8f9 0%, #ffffff 28%);
            }
            .tc-fac-item.is-high {
                border-left-color: #f59e0b;
                background: linear-gradient(90deg, #fffdf5 0%, #ffffff 32%);
            }
            .tc-fac-btn-pdf {
                display: inline-flex;
                align-items: center;
                gap: 3.5px;
                padding: 2px 7px;
                border-radius: 5px;
                font-size: 10px;
                font-weight: 700;
                background: #f0f9ff;
                color: #0369a1;
                border: 1px solid #bae6fd;
                transition: all 120ms ease;
            }
            .tc-fac-btn-pdf:hover {
                background: #0284c7;
                color: #ffffff;
                border-color: #0284c7;
            }
            .tc-fac-btn-dl {
                display: inline-flex;
                align-items: center;
                justify-content: center;
                width: 21px;
                height: 20px;
                border-radius: 5px;
                background: #f8fafc;
                color: #64748b;
                border: 1px solid #e2e8f0;
                transition: all 120ms ease;
            }
            .tc-fac-btn-dl:hover {
                background: #e2e8f0;
                color: #0f172a;
                border-color: #cbd5e1;
            }
            .tc-fac-ftr {
                padding: 6.5px 12px;
                background: #ffffff;
                border-top: 1px solid #e2e8f0;
                display: flex;
                align-items: center;
                justify-content: space-between;
                font-size: 10.5px;
                color: #64748b;
            }
            /* Toasts de facturacion 100% OPACOS (sin transparencia sobre numeros de tabla) */
            #toast-alertas-fac-container {
                position: fixed;
                top: 68px;
                right: 16px;
                z-index: 9990;
                display: flex;
                flex-direction: column;
                gap: 8px;
                width: 348px;
                max-width: calc(100vw - 24px);
                pointer-events: none;
                font-variant-numeric: tabular-nums;
            }
            .tc-toast-fac {
                pointer-events: auto;
                background-color: #ffffff !important;
                border: 1px solid #cbd5e1;
                border-left-width: 4px;
                border-radius: 12px;
                padding: 10px 12px;
                box-shadow: 0 18px 38px -10px rgba(15, 23, 42, 0.26), 0 4px 12px -2px rgba(15, 23, 42, 0.10);
                transition: opacity 240ms ease, transform 240ms ease;
                opacity: 1;
                transform: translateY(0);
            }
            .tc-toast-fac.tc-toast-enter {
                opacity: 0 !important;
                transform: translateY(-8px);
            }
            .tc-toast-fac-venta {
                background: linear-gradient(135deg, #ebfef4 0%, #ffffff 48%) !important;
                background-color: #ffffff !important;
                border-color: #a7f3d0 !important;
                border-left-color: #059669 !important;
            }
            .tc-toast-fac-nc {
                background: linear-gradient(135deg, #fff0f3 0%, #ffffff 48%) !important;
                background-color: #ffffff !important;
                border-color: #fecdd3 !important;
                border-left-color: #e11d48 !important;
            }
            .tc-toast-fac-alto {
                background: linear-gradient(135deg, #fef7e6 0%, #ffffff 48%) !important;
                background-color: #ffffff !important;
                border-color: #fde68a !important;
                border-left-color: #d97706 !important;
            }
            .tc-toast-fac-lote {
                background: linear-gradient(135deg, #eef6ff 0%, #ffffff 48%) !important;
                background-color: #ffffff !important;
                border-color: #bfdbfe !important;
                border-left-color: #074F69 !important;
            }
            html.dark-mode .tc-toast-fac {
                background: #131f35 !important;
                background-color: #131f35 !important;
                border-color: #334155 !important;
                box-shadow: 0 20px 42px -10px rgba(2, 6, 23, 0.78);
            }
            html.dark-mode .tc-toast-fac-venta { border-left-color: #10b981 !important; }
            html.dark-mode .tc-toast-fac-nc { border-left-color: #f43f5e !important; }
            html.dark-mode .tc-toast-fac-alto { border-left-color: #f59e0b !important; }
            html.dark-mode .tc-toast-fac-lote { border-left-color: #38bdf8 !important; }
            html.dark-mode .tc-toast-fac .text-slate-900,
            html.dark-mode .tc-toast-fac .text-slate-700 { color: #f1f5f9 !important; }
            html.dark-mode .tc-toast-fac .text-slate-600 { color: #cbd5e1 !important; }
            /* Adaptacion limpia a Modo Oscuro */
            html.dark-mode #panel-campana-alertas-fac {
                background: #0f172a;
                border-color: #334155;
                box-shadow: 0 24px 52px -12px rgba(2, 6, 23, 0.78);
            }
            html.dark-mode .tc-fac-kpi-grid,
            html.dark-mode .tc-fac-ftr {
                background: #0f172a;
                border-color: #1e293b;
                color: #94a3b8;
            }
            html.dark-mode .tc-fac-kpi-ventas {
                background: rgba(16, 185, 129, 0.14);
                border-color: rgba(52, 211, 153, 0.28);
                color: #6ee7b7;
            }
            html.dark-mode .tc-fac-kpi-nc {
                background: rgba(244, 63, 94, 0.14);
                border-color: rgba(251, 113, 133, 0.28);
                color: #fda4af;
            }
            html.dark-mode .tc-fac-kpi-neto {
                background: rgba(14, 165, 233, 0.14);
                border-color: rgba(56, 189, 248, 0.28);
                color: #bae6fd;
            }
            html.dark-mode .tc-fac-toolbar {
                background: #111b2e;
                border-color: #1e293b;
            }
            html.dark-mode .tc-fac-tabs {
                background: #0b1324;
            }
            html.dark-mode .tab-filtro-fac {
                color: #94a3b8;
            }
            html.dark-mode .tab-filtro-fac.active {
                background: #1e293b;
                color: #f8fafc;
            }
            html.dark-mode .tc-fac-tab-cnt {
                background: rgba(148, 163, 184, 0.15);
                color: #cbd5e1;
            }
            html.dark-mode #input-buscar-alertas-fac {
                background: #0b1324 !important;
                border-color: #334155 !important;
                color: #e2e8f0 !important;
            }
            html.dark-mode .tc-fac-list {
                background: #0b1324;
            }
            html.dark-mode .tc-fac-item {
                background: #131f35;
                border-color: #1e293b;
            }
            html.dark-mode .tc-fac-item:hover {
                border-color: #334155;
            }
            html.dark-mode .tc-fac-item .tc-fac-cli {
                color: #f1f5f9 !important;
            }
            html.dark-mode .tc-fac-item .tc-fac-doc {
                color: #e2e8f0 !important;
            }
            html.dark-mode .tc-fac-btn-pdf {
                background: rgba(14, 165, 233, 0.15);
                border-color: rgba(56, 189, 248, 0.32);
                color: #7dd3fc;
            }
            html.dark-mode .tc-fac-btn-dl {
                background: #1e293b;
                border-color: #334155;
                color: #94a3b8;
            }
        `;
        document.head.appendChild(st);
    }

    function posicionarPanelFac() {
        const panelFac = document.getElementById("panel-campana-alertas-fac");
        const btnFac = document.getElementById("btn-campana-alertas-fac");
        if (!panelFac || !btnFac || panelFac.classList.contains("hidden")) return;

        const rect = btnFac.getBoundingClientRect();
        const panelW = Math.min(448, Math.floor(window.innerWidth * 0.94));
        const margen = 12;
        let left = rect.right - panelW;
        if (left < margen) left = Math.max(margen, rect.left);
        if (left + panelW > window.innerWidth - margen) {
            left = Math.max(margen, window.innerWidth - panelW - margen);
        }
        const top = Math.max(margen, Math.min(rect.bottom + 8, window.innerHeight - 260));
        const maxH = Math.max(280, Math.min(590, window.innerHeight - top - 14));

        panelFac.style.width = panelW + "px";
        panelFac.style.left = Math.round(left) + "px";
        panelFac.style.top = Math.round(top) + "px";
        panelFac.style.maxHeight = Math.round(maxH) + "px";
        panelFac.style.right = "auto";
    }

    function crearContenedoresUI() {
        inyectarEstilosFacturacion();

        if (!document.getElementById("toast-alertas-fac-container")) {
            const toastBox = document.createElement("div");
            toastBox.id = "toast-alertas-fac-container";
            document.body.appendChild(toastBox);
        }

        if (!document.getElementById("btn-campana-alertas-fac")) {
            const wrapper = document.createElement("div");
            wrapper.id = "wrap-campana-alertas-fac";
            wrapper.className = "relative inline-flex items-center";

            wrapper.innerHTML = `
                <button id="btn-campana-alertas-fac" type="button"
                    title="Alertas de Facturacion del Dia (Sin IGV)"
                    class="relative inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold shadow-sm transition">
                    <svg class="w-3.5 h-3.5 text-brand-teal" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9"/>
                    </svg>
                    <span class="hidden sm:inline">Facturacion</span>
                    <span id="badge-campana-alertas-fac"
                        class="hidden px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-emerald-600 text-white leading-none">0</span>
                </button>
                <div id="panel-campana-alertas-fac"
                    class="hidden fixed w-[448px] max-w-[94vw] z-[9999] overflow-hidden">
                    <div class="tc-fac-hdr flex items-center justify-between gap-2">
                        <div class="min-w-0">
                            <div class="flex items-center gap-2">
                                <span class="w-2 h-2 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.9)] shrink-0"></span>
                                <span class="text-[11.5px] font-extrabold uppercase tracking-wider text-white truncate">Facturacion en Vivo</span>
                                <span class="px-1.5 py-0.5 rounded text-[9px] font-bold uppercase tracking-wider bg-sky-400/20 text-sky-200 border border-sky-300/25">Sin IGV</span>
                            </div>
                            <div id="subtitulo-alertas-fac" class="text-[10.5px] text-slate-300 mt-0.5 truncate">Cargando comprobantes...</div>
                        </div>
                        <div class="flex items-center gap-1 shrink-0">
                            <button id="btn-refrescar-panel-fac" type="button" title="Actualizar comprobantes ahora"
                                class="p-1.5 rounded-lg hover:bg-white/10 text-slate-300 hover:text-white transition">
                                <svg id="ico-refrescar-fac" class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24">
                                    <path stroke-linecap="round" stroke-linejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/>
                                </svg>
                            </button>
                            <button id="btn-cerrar-panel-fac" type="button" title="Cerrar"
                                class="p-1.5 rounded-lg hover:bg-white/10 text-slate-300 hover:text-white transition">
                                <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24">
                                    <path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"/>
                                </svg>
                            </button>
                        </div>
                    </div>

                    <div id="resumen-alertas-fac" class="tc-fac-kpi-grid"></div>

                    <div class="tc-fac-toolbar">
                        <div class="tc-fac-tabs">
                            <button type="button" data-filtro-fac="TODOS" class="tab-filtro-fac active">
                                <span>Todos</span><span id="cnt-fac-todos" class="tc-fac-tab-cnt">0</span>
                            </button>
                            <button type="button" data-filtro-fac="VENTAS" class="tab-filtro-fac">
                                <span>Ventas</span><span id="cnt-fac-ventas" class="tc-fac-tab-cnt">0</span>
                            </button>
                            <button type="button" data-filtro-fac="NC" class="tab-filtro-fac">
                                <span>Notas Cred.</span><span id="cnt-fac-nc" class="tc-fac-tab-cnt">0</span>
                            </button>
                        </div>
                        <div class="tc-fac-search-wrap">
                            <svg class="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
                                <path stroke-linecap="round" stroke-linejoin="round" d="M21 21l-4.35-4.35M17 10.5a6.5 6.5 0 11-13 0 6.5 6.5 0 0113 0z"/>
                            </svg>
                            <input id="input-buscar-alertas-fac" type="text" autocomplete="off" placeholder="Filtrar cliente, serie (FF03...), RUC o asesor..." />
                            <button id="btn-limpiar-busq-fac" type="button" title="Limpiar filtro" class="hidden absolute right-2 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-700 text-xs font-bold">&times;</button>
                        </div>
                    </div>

                    <div id="lista-alertas-fac" class="tc-fac-list thin-scroll"></div>

                    <div class="tc-fac-ftr">
                        <span id="pie-conteo-alertas-fac">0 comprobantes</span>
                        <button id="btn-ir-modulo-comprobantes" type="button" class="font-bold text-brand-teal hover:underline inline-flex items-center gap-1">
                            <span>Ver listado completo</span>
                            <span>&rarr;</span>
                        </button>
                    </div>
                </div>
            `;

            const topbar = document.getElementById("topbar");
            if (topbar) {
                const targetFlex = topbar.querySelector("div.flex.items-center.justify-between") || topbar.firstElementChild || topbar;
                targetFlex.appendChild(wrapper);
            } else {
                wrapper.className = "fixed top-3 right-4 z-40";
                document.body.appendChild(wrapper);
            }

            const panelFac = document.getElementById("panel-campana-alertas-fac");
            const btnFac = document.getElementById("btn-campana-alertas-fac");

            if (panelFac && panelFac.parentElement !== document.body) {
                document.body.appendChild(panelFac);
            }

            if (panelFac) {
                panelFac.addEventListener("click", function (ev) {
                    ev.stopPropagation();
                });
            }

            window.addEventListener("resize", posicionarPanelFac);
            window.addEventListener("scroll", posicionarPanelFac, true);

            btnFac.addEventListener("click", function (ev) {
                ev.stopPropagation();
                estado.abierto = !estado.abierto;
                panelFac.classList.toggle("hidden", !estado.abierto);
                if (estado.abierto) {
                    renderPanel();
                    posicionarPanelFac();
                }
            });

            document.getElementById("btn-cerrar-panel-fac").addEventListener("click", function () {
                estado.abierto = false;
                panelFac.classList.add("hidden");
            });

            const btnRef = document.getElementById("btn-refrescar-panel-fac");
            if (btnRef) {
                btnRef.addEventListener("click", async function () {
                    const ico = document.getElementById("ico-refrescar-fac");
                    if (ico) ico.classList.add("animate-spin");
                    await consultarAlertasFacturacion(false);
                    if (ico) setTimeout(function () { ico.classList.remove("animate-spin"); }, 320);
                });
            }

            const inpBusq = document.getElementById("input-buscar-alertas-fac");
            const btnClearBusq = document.getElementById("btn-limpiar-busq-fac");
            if (inpBusq) {
                inpBusq.addEventListener("input", function () {
                    estado.busqueda = String(inpBusq.value || "").trim();
                    if (btnClearBusq) btnClearBusq.classList.toggle("hidden", !estado.busqueda);
                    renderPanel();
                });
            }
            if (btnClearBusq && inpBusq) {
                btnClearBusq.addEventListener("click", function () {
                    inpBusq.value = "";
                    estado.busqueda = "";
                    btnClearBusq.classList.add("hidden");
                    renderPanel();
                    inpBusq.focus();
                });
            }

            const btnIrComp = document.getElementById("btn-ir-modulo-comprobantes");
            if (btnIrComp) {
                btnIrComp.addEventListener("click", function () {
                    estado.abierto = false;
                    panelFac.classList.add("hidden");
                    if (typeof window.cambiarVista === "function") {
                        window.cambiarVista("comprobantes");
                    }
                });
            }

            document.querySelectorAll(".tab-filtro-fac").forEach(function (btn) {
                btn.addEventListener("click", function () {
                    estado.filtro = btn.getAttribute("data-filtro-fac") || "TODOS";
                    document.querySelectorAll(".tab-filtro-fac").forEach(function (b) {
                        const activo = b.getAttribute("data-filtro-fac") === estado.filtro;
                        b.classList.toggle("active", activo);
                    });
                    renderPanel();
                });
            });

            document.addEventListener("click", function (ev) {
                const wrap = document.getElementById("wrap-campana-alertas-fac");
                if (estado.abierto && wrap && !wrap.contains(ev.target) && (!panelFac || !panelFac.contains(ev.target))) {
                    estado.abierto = false;
                    panelFac.classList.add("hidden");
                }
            });
        }
    }

    function renderPanel() {
        const sub = document.getElementById("subtitulo-alertas-fac");
        const resBox = document.getElementById("resumen-alertas-fac");
        const lista = document.getElementById("lista-alertas-fac");
        const badge = document.getElementById("badge-campana-alertas-fac");
        const pieConteo = document.getElementById("pie-conteo-alertas-fac");

        const totalDocs = estado.resumen.total_docs || 0;
        const ventasDocs = estado.resumen.ventas_docs || 0;
        const ncDocs = estado.resumen.nc_docs || 0;

        if (badge) {
            badge.textContent = String(totalDocs);
            badge.classList.toggle("hidden", totalDocs <= 0);
        }

        const cntTodos = document.getElementById("cnt-fac-todos");
        const cntVentas = document.getElementById("cnt-fac-ventas");
        const cntNc = document.getElementById("cnt-fac-nc");
        if (cntTodos) cntTodos.textContent = String(totalDocs);
        if (cntVentas) cntVentas.textContent = String(ventasDocs);
        if (cntNc) cntNc.textContent = String(ncDocs);

        if (sub) {
            sub.textContent = "Fecha: " + (estado.fecha || "-") + " · " + totalDocs + " comprobantes emitidos";
        }

        if (resBox) {
            resBox.innerHTML = `
                <div class="tc-fac-kpi tc-fac-kpi-ventas">
                    <div class="tc-fac-kpi-lbl">
                        <span>Ventas</span>
                        <span class="px-1.5 py-0.2 rounded-full text-[9px] bg-white/75 text-emerald-800">${ventasDocs}</span>
                    </div>
                    <div class="tc-fac-kpi-val">${fmtUSD(estado.resumen.ventas_usd)}</div>
                </div>
                <div class="tc-fac-kpi tc-fac-kpi-nc">
                    <div class="tc-fac-kpi-lbl">
                        <span>Notas Cred.</span>
                        <span class="px-1.5 py-0.2 rounded-full text-[9px] bg-white/75 text-rose-800">${ncDocs}</span>
                    </div>
                    <div class="tc-fac-kpi-val">${fmtUSD(estado.resumen.nc_usd)}</div>
                </div>
                <div class="tc-fac-kpi tc-fac-kpi-neto">
                    <div class="tc-fac-kpi-lbl">
                        <span>Neto Dia</span>
                    </div>
                    <div class="tc-fac-kpi-val">${fmtUSD(estado.resumen.neto_usd)}</div>
                </div>
            `;
        }

        if (!lista) return;

        const q = (estado.busqueda || "").toLowerCase();
        const filtrados = estado.items.filter(function (it) {
            if (estado.filtro === "VENTAS" && it.es_nc) return false;
            if (estado.filtro === "NC" && !it.es_nc) return false;
            if (q) {
                const hay = [
                    it.nro_documento,
                    it.comprobante,
                    it.cliente,
                    it.ruc,
                    (it.asesores || []).join(" "),
                    (it.sucursales || []).join(" ")
                ].join(" ").toLowerCase();
                if (!hay.includes(q)) return false;
            }
            return true;
        });

        if (pieConteo) {
            pieConteo.textContent = q || estado.filtro !== "TODOS"
                ? ("Mostrando " + filtrados.length + " de " + totalDocs + " comprobantes")
                : (totalDocs + " comprobantes registrados");
        }

        if (filtrados.length === 0) {
            lista.innerHTML = `
                <div class="py-10 px-4 text-center">
                    <div class="text-xs font-semibold text-slate-500">Sin comprobantes para este criterio</div>
                    <div class="text-[11px] text-slate-400 mt-0.5">Prueba cambiando la pestaña o limpiando el buscador.</div>
                </div>
            `;
            return;
        }

        lista.innerHTML = filtrados.map(function (it) {
            const clsItem = it.es_nc ? "tc-fac-item is-nc" : (it.ticket_alto ? "tc-fac-item is-high" : "tc-fac-item");
            const badgeTipo = it.es_nc
                ? '<span class="px-1.5 py-0.5 rounded text-[9.5px] font-extrabold bg-rose-100 text-rose-700 border border-rose-200">NC</span>'
                : '<span class="px-1.5 py-0.5 rounded text-[9.5px] font-extrabold bg-emerald-100 text-emerald-800 border border-emerald-200">' + esc(it.tipo || "FA") + '</span>';
            const badgeAlto = it.ticket_alto
                ? '<span class="px-1.5 py-0.5 rounded text-[9px] font-extrabold bg-amber-100 text-amber-800 border border-amber-200">TICKET ALTO</span>'
                : "";
            const colorMonto = it.es_nc ? "text-rose-600" : (it.ticket_alto ? "text-amber-700" : "text-emerald-700");
            const asesoresTxt = (it.asesores && it.asesores.length) ? it.asesores.join(", ") : "Sin asesor";
            const sucTxt = (it.sucursales && it.sucursales.length) ? it.sucursales.join(", ") : "";
            const nroDoc = it.nro_documento || ("#" + it.comprobante);

            return `
                <div class="${clsItem}">
                    <div class="flex items-center justify-between gap-2">
                        <div class="flex items-center gap-1.5 min-w-0">
                            ${badgeTipo}
                            <span class="tc-fac-doc text-[11px] font-mono font-bold text-slate-800 tracking-tight">${esc(nroDoc)}</span>
                            ${badgeAlto}
                        </div>
                        <div class="flex items-center gap-1 shrink-0">
                            <span class="text-[10px] font-mono text-slate-400 mr-1">${esc(it.hora || "")}</span>
                            <button type="button" onclick="event.stopPropagation(); if(typeof descargarFacturaPDF==='function') descargarFacturaPDF('${esc(it.comprobante)}', 0);" title="Abrir vista previa PDF" class="tc-fac-btn-pdf">
                                <svg class="w-3 h-3" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z"/></svg>
                                <span>PDF</span>
                            </button>
                            <button type="button" onclick="event.stopPropagation(); if(typeof descargarFacturaPDF==='function') descargarFacturaPDF('${esc(it.comprobante)}', 1);" title="Descargar PDF directo" class="tc-fac-btn-dl">
                                <svg class="w-3 h-3" fill="none" stroke="currentColor" stroke-width="2.2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M4 16v2a2 2 0 002 2h12a2 2 0 002-2v-2M7 10l5 5m0 0l5-5m-5 5V4"/></svg>
                            </button>
                        </div>
                    </div>
                    <div class="mt-1 flex items-baseline justify-between gap-2.5">
                        <div class="tc-fac-cli text-[11.5px] font-bold text-slate-800 truncate" title="${esc(it.cliente)}">${esc(it.cliente)}</div>
                        <div class="text-[12.5px] font-extrabold ${colorMonto} shrink-0">${fmtUSD(it.monto_sin_igv_usd)}</div>
                    </div>
                    <div class="mt-1 flex items-center justify-between gap-2 text-[10.5px] text-slate-500">
                        <div class="flex items-center gap-1.5 min-w-0 truncate">
                            <span class="truncate font-medium">${esc(asesoresTxt)}</span>
                            ${sucTxt ? `<span class="px-1.5 py-0.2 rounded bg-slate-100 text-slate-600 text-[9.5px] font-semibold border border-slate-200/80 shrink-0">${esc(sucTxt)}</span>` : ""}
                        </div>
                        <span class="text-[10px] font-mono text-slate-400 shrink-0">${it.ruc ? "RUC " + esc(it.ruc) : ""}</span>
                    </div>
                </div>
            `;
        }).join("");
    }

    function crearToastElemento(estiloCard, htmlInterno) {
        const box = document.getElementById("toast-alertas-fac-container");
        if (!box || estado.abierto) return;

        // Mantener maximo 2 toasts visibles a la vez para no saturar la pantalla
        while (box.children.length >= 2) {
            box.removeChild(box.firstElementChild);
        }

        const el = document.createElement("div");
        el.className = "tc-toast-fac tc-toast-enter " + estiloCard;
        el.innerHTML = htmlInterno;
        box.appendChild(el);

        requestAnimationFrame(function () {
            el.classList.remove("tc-toast-enter");
        });

        let timer = setTimeout(cerrar, 6500);
        el.addEventListener("mouseenter", function () { clearTimeout(timer); });
        el.addEventListener("mouseleave", function () { timer = setTimeout(cerrar, 2800); });

        const btnClose = el.querySelector(".btn-close-toast-fac");
        if (btnClose) btnClose.addEventListener("click", cerrar);

        function cerrar() {
            clearTimeout(timer);
            el.classList.add("tc-toast-enter");
            setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 240);
        }
    }

    function mostrarToastIndividual(it) {
        const borde = it.es_nc
            ? "tc-toast-fac-nc"
            : (it.ticket_alto
                ? "tc-toast-fac-alto"
                : "tc-toast-fac-venta");
        const etiqueta = it.es_nc
            ? '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-rose-600 text-white">NOTA DE CREDITO</span>'
            : (it.ticket_alto
                ? '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-500 text-white">TICKET ALTO · ' + esc(it.tipo || "FA") + '</span>'
                : '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-600 text-white">NUEVA ' + esc(it.tipo || "FA") + '</span>');
        const colorMonto = it.es_nc ? "text-rose-700" : (it.ticket_alto ? "text-amber-700" : "text-emerald-700");
        const asesoresTxt = (it.asesores && it.asesores.length) ? it.asesores.join(", ") : "Sin asesor";
        const sucTxt = (it.sucursales && it.sucursales.length) ? " · " + it.sucursales.join(", ") : "";

        const html = `
            <div class="flex items-start justify-between gap-2">
                <div class="flex items-center gap-1.5 flex-wrap">
                    ${etiqueta}
                    <span class="text-[11px] font-mono font-bold text-slate-700">${esc(it.nro_documento || ("#" + it.comprobante))}</span>
                    <span class="text-[10px] font-mono text-slate-400">${esc(it.hora || "")}</span>
                </div>
                <button type="button" class="btn-close-toast-fac text-slate-400 hover:text-slate-700 p-0.5" title="Cerrar aviso">
                    <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"/>
                    </svg>
                </button>
            </div>
            <div class="mt-1.5 flex items-baseline justify-between gap-2">
                <div class="text-xs font-bold text-slate-900 truncate" title="${esc(it.cliente)}">${esc(it.cliente)}</div>
                <div class="text-sm font-extrabold ${colorMonto} shrink-0">${fmtUSD(it.monto_sin_igv_usd)}</div>
            </div>
            <div class="mt-1 text-[10.5px] text-slate-600 flex items-center justify-between gap-2">
                <span class="truncate"><strong>Asesor:</strong> ${esc(asesoresTxt)}${esc(sucTxt)}</span>
                <span class="text-[9.5px] font-semibold text-slate-400 shrink-0 uppercase">Sin IGV</span>
            </div>
        `;
        crearToastElemento(borde, html);
    }

    function mostrarToastAgrupado(nuevos) {
        const totalMonto = nuevos.reduce(function (acc, it) { return acc + Number(it.monto_sin_igv_usd || 0); }, 0);
        const setAsesores = new Set();
        nuevos.forEach(function (it) {
            (it.asesores || []).forEach(function (a) { setAsesores.add(a); });
        });
        const asesoresLista = Array.from(setAsesores).slice(0, 4).join(", ") + (setAsesores.size > 4 ? " +" + (setAsesores.size - 4) : "");

        const html = `
            <div class="flex items-start justify-between gap-2">
                <span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-slate-900 text-white">${nuevos.length} COMPROBANTES NUEVOS</span>
                <button type="button" class="btn-close-toast-fac text-slate-400 hover:text-slate-700 p-0.5" title="Cerrar aviso">
                    <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"/>
                    </svg>
                </button>
            </div>
            <div class="mt-1.5 flex items-baseline justify-between gap-2">
                <div class="text-xs font-semibold text-slate-700">Lote actualizado en tablero</div>
                <div class="text-sm font-extrabold text-emerald-700 shrink-0">${fmtUSD(totalMonto)}</div>
            </div>
            <div class="mt-1 text-[10.5px] text-slate-600 truncate">
                <strong>Asesores:</strong> ${esc(asesoresLista || "Varios")} (Sin IGV)
            </div>
        `;
        crearToastElemento("tc-toast-fac-lote", html);
    }

    async function consultarAlertasFacturacion(esManualOActualizacion) {
        try {
            const selPer = document.getElementById("f-periodo");
            const selDia = document.getElementById("f-dia");
            const chkReg = document.getElementById("f-reglas");

            const qs = new URLSearchParams();
            const selUbi = document.getElementById("f-ubi");
            const selAse = document.getElementById("f-asesor");
            if (selPer && selPer.value) qs.set("periodo", selPer.value);
            if (selDia && selDia.value) qs.set("dia", selDia.value);
            if (selUbi && selUbi.value) qs.set("ubi", selUbi.value);
            if (selAse && selAse.value) qs.set("asesor", selAse.value);
            qs.set("reglas", (chkReg && !chkReg.checked) ? "0" : "1");

            const res = await fetch("/api/dashboard/alertas-facturacion?" + qs.toString());
            if (!res.ok) return;
            const data = await res.json();

            const fecha = data.fecha || "";
            const items = Array.isArray(data.items) ? data.items : [];
            estado.fecha = fecha;
            estado.items = items;
            estado.resumen = data.resumen || estado.resumen;

            renderPanel();
            if (estado.abierto) posicionarPanelFac();

            if (!fecha || items.length === 0) return;

            const vistos = leerVistos(fecha);
            const nuevos = items.filter(function (it) { return !vistos.has(it.id_evento); });

            if (!estado.inicializado && vistos.size === 0) {
                items.forEach(function (it) { vistos.add(it.id_evento); });
                guardarVistos(fecha, vistos);
                estado.inicializado = true;
                return;
            }

            estado.inicializado = true;

            if (nuevos.length > 0 && esManualOActualizacion) {
                if (nuevos.length <= 3) {
                    nuevos.slice().reverse().forEach(function (it) { mostrarToastIndividual(it); });
                } else {
                    mostrarToastIndividual(nuevos[0]);
                    mostrarToastIndividual(nuevos[1]);
                    mostrarToastAgrupado(nuevos.slice(2));
                }
                nuevos.forEach(function (it) { vistos.add(it.id_evento); });
                guardarVistos(fecha, vistos);
            }
        } catch (e) {}
    }

    function engancharCicloDashboard() {
        if (typeof window.cargarDashboard === "function" && !window.cargarDashboard.__alertasFacWrapped) {
            const orig = window.cargarDashboard;
            const wrapped = async function () {
                const r = await orig.apply(this, arguments);
                consultarAlertasFacturacion(true);
                return r;
            };
            wrapped.__alertasFacWrapped = true;
            window.cargarDashboard = wrapped;
        }
    }

    document.addEventListener("DOMContentLoaded", function () {
        crearContenedoresUI();
        engancharCicloDashboard();
        consultarAlertasFacturacion(false);
        setInterval(function () {
            engancharCicloDashboard();
            consultarAlertasFacturacion(true);
        }, 60000);
    });

    /* [HOOK_SYNC_FILTROS_DIA_ALERTAS] */
    (function _conectarRefrescoDiaAlertas() {
        function _disparar() { setTimeout(function () { try { consultarAlertasFacturacion(false); } catch (e) {} }, 60); }
        ["f-periodo", "f-dia", "f-ubi", "f-asesor"].forEach(function (id) {
            const el = document.getElementById(id);
            if (el && !el.__alertaDiaHooked) {
                el.addEventListener("change", _disparar);
                el.__alertaDiaHooked = true;
            }
        });
        if (typeof window.cargarDashboard === "function" && !window.cargarDashboard.__alertaDiaWrapped) {
            const _origCD = window.cargarDashboard;
            window.cargarDashboard = async function () {
                const r = await _origCD.apply(this, arguments);
                _disparar();
                return r;
            };
            window.cargarDashboard.__alertaDiaWrapped = true;
        }
    })();

})();
