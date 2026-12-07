(function () {
    "use strict";

    const STORAGE_PREFIX = "alertas_fac_vistas_v1_";
    let estado = {
        fecha: "",
        items: [],
        resumen: { total_docs: 0, ventas_docs: 0, nc_docs: 0, ventas_usd: 0, nc_usd: 0, neto_usd: 0 },
        filtro: "TODOS",
        abierto: false,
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

    function crearContenedoresUI() {
        if (!document.getElementById("toast-alertas-fac-container")) {
            const toastBox = document.createElement("div");
            toastBox.id = "toast-alertas-fac-container";
            toastBox.className = "fixed bottom-5 right-5 z-50 flex flex-col gap-2.5 w-96 max-w-[92vw] pointer-events-none";
            document.body.appendChild(toastBox);
        }

        if (!document.getElementById("btn-campana-alertas-fac")) {
            const wrapper = document.createElement("div");
            wrapper.id = "wrap-campana-alertas-fac";
            wrapper.className = "relative inline-flex items-center";

            wrapper.innerHTML = `
                <button id="btn-campana-alertas-fac" type="button"
                    title="Alertas de Facturacion del Dia"
                    class="relative inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-200 bg-white hover:bg-slate-50 text-slate-700 text-xs font-semibold shadow-sm transition">
                    <svg class="w-4 h-4 text-slate-600" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" d="M15 17h5l-1.405-1.405A2.032 2.032 0 0118 14.158V11a6.002 6.002 0 00-4-5.659V5a2 2 0 10-4 0v.341C7.67 6.165 6 8.388 6 11v3.159c0 .538-.214 1.055-.595 1.436L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9"/>
                    </svg>
                    <span class="hidden sm:inline">Facturacion</span>
                    <span id="badge-campana-alertas-fac"
                        class="hidden px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-emerald-600 text-white leading-none">0</span>
                </button>
                <div id="panel-campana-alertas-fac"
                    class="hidden fixed w-[420px] max-w-[94vw] bg-white border border-slate-200 rounded-xl shadow-2xl z-[9999] overflow-hidden">
                    <div class="px-4 py-3 bg-slate-900 text-white flex items-center justify-between">
                        <div>
                            <div class="text-xs font-bold uppercase tracking-wide">Alertas de Facturacion (Sin IGV)</div>
                            <div id="subtitulo-alertas-fac" class="text-[11px] text-slate-300 mt-0.5">Cargando...</div>
                        </div>
                        <div class="flex items-center gap-1.5">
                            <button id="btn-cerrar-panel-fac" type="button"
                                class="p-1 rounded hover:bg-slate-700 text-slate-300 hover:text-white">
                                <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
                                    <path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"/>
                                </svg>
                            </button>
                        </div>
                    </div>
                    <div id="resumen-alertas-fac" class="grid grid-cols-3 gap-2 px-3 py-2.5 bg-slate-50 border-b border-slate-200 text-center"></div>
                    <div class="flex items-center gap-1 px-3 py-2 border-b border-slate-200 bg-white">
                        <button type="button" data-filtro-fac="TODOS" class="tab-filtro-fac px-2.5 py-1 rounded-md text-[11px] font-semibold bg-slate-900 text-white">Todos</button>
                        <button type="button" data-filtro-fac="VENTAS" class="tab-filtro-fac px-2.5 py-1 rounded-md text-[11px] font-semibold text-slate-600 hover:bg-slate-100">Ventas</button>
                        <button type="button" data-filtro-fac="NC" class="tab-filtro-fac px-2.5 py-1 rounded-md text-[11px] font-semibold text-slate-600 hover:bg-slate-100">Notas de Credito</button>
                    </div>
                    <div id="lista-alertas-fac" class="max-h-[380px] overflow-y-auto divide-y divide-slate-100"></div>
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

            function posicionarPanelFac() {
                if (!panelFac || !btnFac || panelFac.classList.contains("hidden")) return;
                const rect = btnFac.getBoundingClientRect();
                const panelW = Math.min(420, Math.floor(window.innerWidth * 0.94));
                const margen = 12;
                let left = rect.left;
                if (left + panelW > window.innerWidth - margen) {
                    left = Math.max(margen, rect.right - panelW);
                }
                if (left < margen) left = margen;
                const top = Math.min(rect.bottom + 8, window.innerHeight - 120);
                panelFac.style.width = panelW + "px";
                panelFac.style.left = Math.round(left) + "px";
                panelFac.style.top = Math.round(top) + "px";
                panelFac.style.right = "auto";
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
                document.getElementById("panel-campana-alertas-fac").classList.add("hidden");
            });

            const btnPrueba = document.getElementById("btn-probar-toast-fac"); if (btnPrueba) btnPrueba.addEventListener("click", function () {
                if (estado.items.length > 0) {
                    mostrarToastIndividual(estado.items[0]);
                } else {
                    mostrarToastIndividual({
                        comprobante: "855901",
                        tipo: "FA",
                        es_nc: false,
                        hora: "16:45",
                        cliente: "CLIENTE DEMO S.A.C.",
                        ruc: "20100000001",
                        monto_sin_igv_usd: 3420.5,
                        asesores: ["Felipe Valladares"],
                        sucursales: ["ATE"],
                        ticket_alto: false
                    });
                }
            });

            document.querySelectorAll(".tab-filtro-fac").forEach(function (btn) {
                btn.addEventListener("click", function () {
                    estado.filtro = btn.getAttribute("data-filtro-fac") || "TODOS";
                    document.querySelectorAll(".tab-filtro-fac").forEach(function (b) {
                        const activo = b.getAttribute("data-filtro-fac") === estado.filtro;
                        b.className = activo
                            ? "tab-filtro-fac px-2.5 py-1 rounded-md text-[11px] font-semibold bg-slate-900 text-white"
                            : "tab-filtro-fac px-2.5 py-1 rounded-md text-[11px] font-semibold text-slate-600 hover:bg-slate-100";
                    });
                    renderPanel();
                });
            });

            document.addEventListener("click", function (ev) {
                const wrap = document.getElementById("wrap-campana-alertas-fac");
                if (estado.abierto && wrap && !wrap.contains(ev.target)) {
                    estado.abierto = false;
                    document.getElementById("panel-campana-alertas-fac").classList.add("hidden");
                }
            });
        }
    }

    function renderPanel() {
        const sub = document.getElementById("subtitulo-alertas-fac");
        const resBox = document.getElementById("resumen-alertas-fac");
        const lista = document.getElementById("lista-alertas-fac");
        const badge = document.getElementById("badge-campana-alertas-fac");

        if (badge) {
            const total = estado.resumen.total_docs || 0;
            badge.textContent = String(total);
            badge.classList.toggle("hidden", total <= 0);
        }

        if (sub) {
            sub.textContent = "Fecha: " + (estado.fecha || "-") + " | " + (estado.resumen.total_docs || 0) + " comprobantes";
        }

        if (resBox) {
            resBox.innerHTML = `
                <div class="bg-white rounded-lg p-1.5 border border-slate-200">
                    <div class="text-[10px] text-slate-500 uppercase font-semibold">Ventas (${estado.resumen.ventas_docs || 0})</div>
                    <div class="text-xs font-bold text-emerald-700">${fmtUSD(estado.resumen.ventas_usd)}</div>
                </div>
                <div class="bg-white rounded-lg p-1.5 border border-slate-200">
                    <div class="text-[10px] text-slate-500 uppercase font-semibold">NC (${estado.resumen.nc_docs || 0})</div>
                    <div class="text-xs font-bold text-rose-600">${fmtUSD(estado.resumen.nc_usd)}</div>
                </div>
                <div class="bg-white rounded-lg p-1.5 border border-slate-200">
                    <div class="text-[10px] text-slate-500 uppercase font-semibold">Neto Sin IGV</div>
                    <div class="text-xs font-bold text-slate-900">${fmtUSD(estado.resumen.neto_usd)}</div>
                </div>
            `;
        }

        if (!lista) return;

        const filtrados = estado.items.filter(function (it) {
            if (estado.filtro === "VENTAS") return !it.es_nc;
            if (estado.filtro === "NC") return it.es_nc;
            return true;
        });

        if (filtrados.length === 0) {
            lista.innerHTML = '<div class="p-6 text-center text-xs text-slate-400">Sin comprobantes registrados para este filtro.</div>';
            return;
        }

        lista.innerHTML = filtrados.map(function (it) {
            const badgeTipo = it.es_nc
                ? '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-700">NC</span>'
                : '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-700">' + esc(it.tipo || "FA") + '</span>';
            const badgeAlto = it.ticket_alto
                ? '<span class="px-1.5 py-0.5 rounded text-[9px] font-bold bg-amber-100 text-amber-800">TICKET ALTO</span>'
                : "";
            const colorMonto = it.es_nc ? "text-rose-700" : (it.ticket_alto ? "text-amber-700" : "text-emerald-700");
            const asesoresTxt = (it.asesores && it.asesores.length) ? it.asesores.join(", ") : "Sin asesor";
            const sucTxt = (it.sucursales && it.sucursales.length) ? " | " + it.sucursales.join(", ") : "";

            return `
                <div class="px-3.5 py-2.5 hover:bg-slate-50 transition">
                    <div class="flex items-center justify-between gap-2">
                        <div class="flex items-center gap-1.5">
                            ${badgeTipo}
                            <span class="text-[11px] font-mono font-semibold text-slate-800">${esc(it.nro_documento || ("#" + it.comprobante))}</span>
                            <button type="button" onclick="event.stopPropagation(); if(typeof descargarFacturaPDF==='function') descargarFacturaPDF('${esc(it.comprobante)}', 0);" title="Ver PDF del comprobante" class="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-slate-100 text-slate-700 border border-slate-300 hover:bg-sky-700 hover:text-white hover:border-sky-700 transition">PDF</button>
                            <button type="button" onclick="event.stopPropagation(); if(typeof descargarFacturaPDF==='function') descargarFacturaPDF('${esc(it.comprobante)}', 1);" title="Descargar PDF" class="px-1 py-0.5 rounded text-[10px] font-semibold bg-white text-slate-500 border border-slate-200 hover:bg-slate-200 hover:text-slate-800 transition">DL</button>
                            ${badgeAlto}
                        </div>
                        <span class="text-[10px] text-slate-400 font-medium">${esc(it.hora || "")}</span>
                    </div>
                    <div class="mt-1 flex items-baseline justify-between gap-2">
                        <div class="text-xs font-semibold text-slate-800 truncate" title="${esc(it.cliente)}">${esc(it.cliente)}</div>
                        <div class="text-xs font-extrabold ${colorMonto} shrink-0">${fmtUSD(it.monto_sin_igv_usd)}</div>
                    </div>
                    <div class="mt-0.5 flex items-center justify-between text-[11px] text-slate-500">
                        <span class="truncate">${esc(asesoresTxt)}${esc(sucTxt)}</span>
                        <span class="text-[10px] text-slate-400 shrink-0 ml-2">${it.ruc ? "RUC " + esc(it.ruc) : ""}</span>
                    </div>
                </div>
            `;
        }).join("");
    }

    function crearToastElemento(estiloCard, htmlInterno) {
        const box = document.getElementById("toast-alertas-fac-container");
        if (!box) return;

        const el = document.createElement("div");
        el.className = "pointer-events-auto border border-l-4 " + estiloCard +
            " rounded-xl shadow-xl p-3.5 transition-all duration-300 opacity-0 translate-y-2";
        el.innerHTML = htmlInterno;
        box.appendChild(el);

        requestAnimationFrame(function () {
            el.classList.remove("opacity-0", "translate-y-2");
        });

        let timer = setTimeout(cerrar, 10000);
        el.addEventListener("mouseenter", function () { clearTimeout(timer); });
        el.addEventListener("mouseleave", function () { timer = setTimeout(cerrar, 4000); });

        const btnClose = el.querySelector(".btn-close-toast-fac");
        if (btnClose) btnClose.addEventListener("click", cerrar);

        function cerrar() {
            clearTimeout(timer);
            el.classList.add("opacity-0", "translate-y-2");
            setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 280);
        }
    }

    function mostrarToastIndividual(it) {
        const borde = it.es_nc
            ? "bg-rose-50 border-rose-200 border-l-rose-600"
            : (it.ticket_alto
                ? "bg-amber-50 border-amber-300 border-l-amber-500"
                : "bg-emerald-50/90 border-emerald-200 border-l-emerald-600");
        const etiqueta = it.es_nc
            ? '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-rose-600 text-white">NOTA DE CREDITO</span>'
            : (it.ticket_alto
                ? '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-500 text-white">TICKET ALTO ? ' + esc(it.tipo || "FA") + '</span>'
                : '<span class="px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-600 text-white">NUEVA ' + esc(it.tipo || "FA") + '</span>');
        const colorMonto = it.es_nc ? "text-rose-700" : (it.ticket_alto ? "text-amber-700" : "text-emerald-700");
        const asesoresTxt = (it.asesores && it.asesores.length) ? it.asesores.join(", ") : "Sin asesor";
        const sucTxt = (it.sucursales && it.sucursales.length) ? " - " + it.sucursales.join(", ") : "";

        const html = `
            <div class="flex items-start justify-between gap-2">
                <div class="flex items-center gap-1.5 flex-wrap">
                    ${etiqueta}
                    <span class="text-[11px] font-mono font-semibold text-slate-700">${esc(it.nro_documento || ("#" + it.comprobante))}</span>
                    <span class="text-[10px] text-slate-400">${esc(it.hora || "")}</span>
                </div>
                <button type="button" class="btn-close-toast-fac text-slate-400 hover:text-slate-700 p-0.5">
                    <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"/>
                    </svg>
                </button>
            </div>
            <div class="mt-2 flex items-baseline justify-between gap-2">
                <div class="text-xs font-bold text-slate-900 truncate" title="${esc(it.cliente)}">${esc(it.cliente)}</div>
                <div class="text-sm font-extrabold ${colorMonto} shrink-0">${fmtUSD(it.monto_sin_igv_usd)}</div>
            </div>
            <div class="mt-1 text-[11px] text-slate-600 flex items-center justify-between gap-2">
                <span class="truncate"><strong>Asesor:</strong> ${esc(asesoresTxt)}${esc(sucTxt)}</span>
                <span class="text-[10px] text-slate-400 shrink-0">Sin IGV</span>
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
                <button type="button" class="btn-close-toast-fac text-slate-400 hover:text-slate-700 p-0.5">
                    <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
                        <path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"/>
                    </svg>
                </button>
            </div>
            <div class="mt-2 flex items-baseline justify-between gap-2">
                <div class="text-xs font-semibold text-slate-700">Lote actualizado en tablero</div>
                <div class="text-sm font-extrabold text-emerald-700 shrink-0">${fmtUSD(totalMonto)}</div>
            </div>
            <div class="mt-1 text-[11px] text-slate-600 truncate">
                <strong>Asesores:</strong> ${esc(asesoresLista || "Varios")} (Sin IGV)
            </div>
        `;
        crearToastElemento("bg-white border-slate-200 border-l-slate-900", html);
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
