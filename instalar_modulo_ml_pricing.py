import os
import sqlite3
import pandas as pd

DB_CACHE = "cache_embudo_spring.db"
CSV_AB = "fase3_piloto_ab_skus.csv"


def poblar_tablas_ml_sqlite():
    if not os.path.exists(CSV_AB):
        raise FileNotFoundError(f"No se encontro {CSV_AB} en el directorio actual.")

    df_ab = pd.read_csv(CSV_AB)
    df_ab["Codigo_Repuesto"] = df_ab["Codigo_Repuesto"].astype(str).str.strip()

    # Parametros auditados de Fase 3 (Expanding Window sin fuga temporal, Ticket <= $5,000)
    lineas_data = [
        ("REPUESTOS FOTON", 30676, 48.4, 63.8, -1.57, 0.21, -7.38, -0.81, 0.48, "OPTIMIZABLE", 15089.0, 2.91),
        ("LUBRICANTES", 4056, 54.6, 27.2, -2.10, 0.52, -4.03, -0.95, 0.74, "OPTIMIZABLE", 8822.0, 6.39),
        ("REPUESTOS IMPORTADOS OTROS", 6875, 50.6, 56.5, -1.76, 0.44, -3.97, -0.87, 0.51, "OPTIMIZABLE", 6089.0, 4.09),
        ("REPUESTOS SHACMAN", 7715, 51.3, 61.0, -1.89, 0.44, -4.31, -0.92, 0.44, "OPTIMIZABLE", 6029.0, 3.37),
        ("REPUESTOS VARIOS LOCAL", 3874, 57.9, 35.2, -1.10, 0.58, -1.88, -0.46, 0.84, "OPTIMIZABLE", 4343.0, 5.30),
        ("REPUESTOS GOLDEN", 1202, 60.2, 52.1, -1.78, 0.92, -1.94, -0.71, 0.63, "OPTIMIZABLE", 827.0, 3.62),
        ("TRANSMISION", 1408, 46.8, 58.8, -1.83, 0.84, -2.18, -0.97, 0.43, "OPTIMIZABLE", 766.0, 2.79),
        ("REPUESTOS VOLARE", 843, 44.2, 54.9, -1.40, 0.98, -1.43, -0.78, 0.57, "CONGELAR_NO_SIGNIF", 0.0, 0.0),
        ("CHASIS", 1850, 47.2, 59.2, -0.85, 0.75, -1.12, -0.45, 0.74, "CONGELAR_NO_SIGNIF", 0.0, 0.0),
        ("SISTEMA ELECTRICO", 787, 57.2, 30.1, -0.73, 0.89, -0.82, -0.31, 0.91, "CONGELAR_NO_SIGNIF", 0.0, 0.0),
        ("UNDERCARRIAGE", 542, 55.4, 35.9, -0.26, 1.10, -0.24, -0.12, 0.96, "CONGELAR_NO_SIGNIF", 0.0, 0.0),
        ("POWER TRANSMISION", 799, 26.3, 19.9, -0.11, 1.02, -0.11, -0.08, 0.98, "CONGELAR_NO_SIGNIF", 0.0, 0.0),
        ("CARROCERIA", 1732, 40.8, 64.4, 0.10, 0.73, 0.14, 0.06, 1.04, "CONGELAR_ENDOG", 0.0, 0.0),
        ("FILTRATION & EXHAUST", 16494, 59.0, 23.2, 0.24, 0.33, 0.75, 0.10, 1.02, "CONGELAR_ENDOG", 0.0, 0.0),
        ("REPUESTOS CUMMINS LOCAL", 6733, 43.3, 30.7, 0.74, 0.48, 1.52, 0.42, 1.13, "CONGELAR_ENDOG", 0.0, 0.0),
    ]
    cols_lin = [
        "Linea_Producto", "N_OOT", "Win_Pct", "Mg_Pct", "Beta_LogP",
        "SE", "z_stat", "Elasticidad", "Indice_Lerner", "Estado_Opt",
        "Upside_Test_2m_USD", "DeltaP_Sugerido_Pct",
    ]
    df_lin = pd.DataFrame(lineas_data, columns=cols_lin)

    df_meta = pd.DataFrame([
        {
            "modelo_version": "Fase3-Hibrido-Expanding-v1",
            "arquitectura": "LightGBM Context Offset + Logit Condicional",
            "auc_oot": 0.7512,
            "auc_test": 0.7433,
            "brier_test": 0.2031,
            "beta_global": -1.024,
            "z_global": -8.02,
            "upside_2m_usd": 41963.89,
            "upside_pct": 4.82,
            "ticket_max_usd": 5000.0,
            "skus_tratamiento": int((df_ab["Grupo_AB"] == "TRATAMIENTO").sum()),
            "skus_control": int((df_ab["Grupo_AB"] == "CONTROL").sum()),
        }
    ])

    with sqlite3.connect(DB_CACHE, timeout=60) as con:
        df_ab.to_sql("ml_piloto_ab_skus", con, if_exists="replace", index=False)
        df_lin.to_sql("ml_elasticidad_lineas", con, if_exists="replace", index=False)
        df_meta.to_sql("ml_modelo_metadata", con, if_exists="replace", index=False)
        con.execute("CREATE INDEX IF NOT EXISTS idx_ml_ab_sku ON ml_piloto_ab_skus(Codigo_Repuesto)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_ml_ab_grupo ON ml_piloto_ab_skus(Grupo_AB)")
        con.commit()

    print(f"[OK] SQLite actualizado: {len(df_ab)} SKUs en ml_piloto_ab_skus y {len(df_lin)} lineas en ml_elasticidad_lineas.")


def crear_router_backend():
    pkg_dir = os.path.join("app_embudo", "domains", "ml_pricing")
    os.makedirs(pkg_dir, exist_ok=True)

    with open(os.path.join(pkg_dir, "__init__.py"), "w", encoding="utf-8") as fh:
        fh.write("")

    router_code = '''import re
import sqlite3
import time
from typing import Optional
from fastapi import APIRouter, Depends, Query
from app_embudo.core.security import require_roles
from app_embudo.core.settings import settings

router = APIRouter(prefix="/api/ml-pricing", tags=["ML Pricing & Piloto A/B"])

RUCS_EXCLUIDOS = ("20293774308", "20548366942")


def _resolver_tabla_cot(con: sqlite3.Connection, periodo: Optional[str]) -> tuple[str, list[str]]:
    rows = con.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'cotizaciones_20%' ORDER BY name DESC"
    ).fetchall()
    tablas = [r[0] for r in rows]
    periodos = [t.replace("cotizaciones_", "").replace("_", "-") for t in tablas]
    if not tablas:
        return "", []

    if periodo:
        per_norm = re.sub(r"[^0-9]", "_", periodo.strip())
        cand = f"cotizaciones_{per_norm}"
        if cand in tablas:
            return cand, periodos
    return tablas[0], periodos


@router.get("/realtime")
def get_ml_pricing_realtime(
    periodo: Optional[str] = Query(default=None),
    ubi: Optional[str] = Query(default=""),
    zona: Optional[str] = Query(default=""),
    asesor: Optional[str] = Query(default=""),
    dia: Optional[str] = Query(default=""),
    reglas: int = Query(default=1),
    _user: dict = Depends(require_roles("ADMIN_MAESTRO", "GERENCIA_REPUESTOS", "JEFE_COMERCIAL", "JEFE_ZONA")),
):
    t0 = time.perf_counter()
    con = sqlite3.connect(settings.db_cache, timeout=30)
    con.row_factory = sqlite3.Row

    try:
        has_ml = con.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='ml_piloto_ab_skus'"
        ).fetchone()[0]
        if not has_ml:
            return {"ok": False, "error": "Tablas ML no inicializadas en SQLite."}

        meta_row = con.execute("SELECT * FROM ml_modelo_metadata LIMIT 1").fetchone()
        meta = dict(meta_row) if meta_row else {}
        lineas = [
            dict(r)
            for r in con.execute(
                "SELECT * FROM ml_elasticidad_lineas ORDER BY Upside_Test_2m_USD DESC, Elasticidad DESC"
            ).fetchall()
        ]
        skus_base = [dict(r) for r in con.execute("SELECT * FROM ml_piloto_ab_skus").fetchall()]

        tabla_cot, periodos_disp = _resolver_tabla_cot(con, periodo)
        if not tabla_cot:
            return {"ok": False, "error": "No existen tablas de cotizaciones en cache."}

        periodo_activo = tabla_cot.replace("cotizaciones_", "").replace("_", "-")

        where = ["TRIM(COALESCE(c.Estado_Cotizacion, '')) != 'AN'", "COALESCE(c.Precio_Cotizado_Unit_USD, 0) > 0"]
        params: list = []

        if reglas == 1:
            where.append("UPPER(TRIM(COALESCE(c.Es_Asesor_Repuestos, ''))) = 'SI'")
            where.append(f"TRIM(COALESCE(c.Cliente_RUC, '')) NOT IN ({','.join('?' for _ in RUCS_EXCLUIDOS)})")
            params.extend(RUCS_EXCLUIDOS)

        ubi_clean = (ubi or "").strip().upper()
        if ubi_clean and ubi_clean not in ("TODAS", "TODOS", "ALL", "*"):
            where.append("UPPER(TRIM(COALESCE(c.Ubi_Asesor, ''))) = ?")
            params.append(ubi_clean)

        zona_clean = (zona or "").strip()
        if zona_clean:
            where.append("UPPER(TRIM(COALESCE(c.Zona_Asesor, ''))) = UPPER(?)")
            params.append(zona_clean)

        asesor_clean = (asesor or "").strip()
        if asesor_clean:
            if asesor_clean.isdigit():
                where.append("LTRIM(TRIM(COALESCE(c.Cod_Asesor, '')), '0') = LTRIM(?, '0')")
                params.append(asesor_clean)
            else:
                where.append("UPPER(TRIM(COALESCE(c.Asesor_Cotizo, ''))) = UPPER(?)")
                params.append(asesor_clean)

        dia_clean = (dia or "").strip()
        if dia_clean:
            if len(dia_clean) == 10:
                where.append("substr(CAST(c.Fecha_Cotizacion AS TEXT), 1, 10) = ?")
                params.append(dia_clean)
            elif len(dia_clean) == 7:
                where.append("substr(CAST(c.Fecha_Cotizacion AS TEXT), 1, 7) = ?")
                params.append(dia_clean)

        where_sql = " AND ".join(where)

        # 1) Agregacion en tiempo real por SKU del piloto A/B
        sql_live_sku = f"""
            SELECT
                TRIM(c.Codigo_Repuesto) AS Codigo_Repuesto,
                COUNT(*) AS cots_live,
                SUM(CASE WHEN UPPER(COALESCE(c.Tiene_Pedido,''))='SI' OR UPPER(COALESCE(c.Tiene_Factura,''))='SI' THEN 1 ELSE 0 END) AS wins_live,
                AVG(c.Precio_Cotizado_Unit_USD) AS p_cot_live,
                AVG(c.Precio_Base_USD) AS p_lista_live,
                SUM(
                    CASE WHEN UPPER(COALESCE(c.Tiene_Pedido,''))='SI' OR UPPER(COALESCE(c.Tiene_Factura,''))='SI'
                    THEN (c.Precio_Cotizado_Unit_USD - COALESCE(c.Costo_Ref_Unit_USD, 0)) * COALESCE(c.Cantidad_Cotizada, 0)
                    ELSE 0.0 END
                ) AS mg_ganado_live_usd,
                SUM(
                    CASE WHEN c.Precio_Cotizado_Unit_USD >= (p.Nuevo_Piso_Sugerido * 0.995) THEN 1 ELSE 0 END
                ) AS cumple_piso_cnt,
                SUM(
                    CASE WHEN p.Grupo_AB = 'TRATAMIENTO' AND c.Precio_Cotizado_Unit_USD < (p.Nuevo_Piso_Sugerido * 0.995)
                    THEN (p.Nuevo_Piso_Sugerido - c.Precio_Cotizado_Unit_USD) * COALESCE(c.Cantidad_Cotizada, 0)
                    ELSE 0.0 END
                ) AS fuga_piso_usd
            FROM "{tabla_cot}" c
            INNER JOIN ml_piloto_ab_skus p
                ON TRIM(c.Codigo_Repuesto) = p.Codigo_Repuesto
            WHERE {where_sql}
            GROUP BY TRIM(c.Codigo_Repuesto)
        """
        live_map = {r["Codigo_Repuesto"]: dict(r) for r in con.execute(sql_live_sku, params).fetchall()}

        skus_enriched = []
        resumen_ab = {
            "TRATAMIENTO": {"skus": 0, "skus_activos": 0, "cots_live": 0, "wins_live": 0, "cumple_cnt": 0, "mg_live_usd": 0.0, "fuga_usd": 0.0, "mg_base_2m": 0.0, "upside_2m": 0.0},
            "CONTROL": {"skus": 0, "skus_activos": 0, "cots_live": 0, "wins_live": 0, "cumple_cnt": 0, "mg_live_usd": 0.0, "fuga_usd": 0.0, "mg_base_2m": 0.0, "upside_2m": 0.0},
        }

        for s in skus_base:
            cod = s["Codigo_Repuesto"]
            grp = s["Grupo_AB"]
            lv = live_map.get(cod, {})
            cots_lv = int(lv.get("cots_live") or 0)
            wins_lv = int(lv.get("wins_live") or 0)
            cumple_lv = int(lv.get("cumple_piso_cnt") or 0)
            mg_lv = float(lv.get("mg_ganado_live_usd") or 0.0)
            fuga_lv = float(lv.get("fuga_piso_usd") or 0.0)
            p_cot_lv = round(float(lv["p_cot_live"]), 2) if lv.get("p_cot_live") is not None else None

            win_lv_pct = round(wins_lv / cots_lv * 100.0, 1) if cots_lv > 0 else None
            adherencia_pct = round(cumple_lv / cots_lv * 100.0, 1) if cots_lv > 0 else None

            item = {
                **s,
                "cots_live": cots_lv,
                "wins_live": wins_lv,
                "win_live_pct": win_lv_pct,
                "p_cot_live": p_cot_lv,
                "adherencia_piso_pct": adherencia_pct,
                "mg_live_usd": round(mg_lv, 2),
                "fuga_live_usd": round(fuga_lv, 2),
            }
            skus_enriched.append(item)

            if grp in resumen_ab:
                acc = resumen_ab[grp]
                acc["skus"] += 1
                if cots_lv > 0:
                    acc["skus_activos"] += 1
                acc["cots_live"] += cots_lv
                acc["wins_live"] += wins_lv
                acc["cumple_cnt"] += cumple_lv
                acc["mg_live_usd"] += mg_lv
                acc["fuga_usd"] += fuga_lv
                acc["mg_base_2m"] += float(s.get("Mg_Real_2m_USD") or 0.0)
                acc["upside_2m"] += float(s.get("Upside_2m_USD") or 0.0)

        for grp, acc in resumen_ab.items():
            c_tot = acc["cots_live"]
            acc["winrate_live_pct"] = round(acc["wins_live"] / c_tot * 100.0, 2) if c_tot > 0 else 0.0
            acc["adherencia_live_pct"] = round(acc["cumple_cnt"] / c_tot * 100.0, 2) if c_tot > 0 else 0.0
            acc["mg_live_usd"] = round(acc["mg_live_usd"], 2)
            acc["fuga_usd"] = round(acc["fuga_usd"], 2)
            acc["mg_base_2m"] = round(acc["mg_base_2m"], 2)
            acc["upside_2m"] = round(acc["upside_2m"], 2)

        skus_enriched.sort(key=lambda x: (x["cots_live"], x["Upside_2m_USD"]), reverse=True)

        # 2) Radar en vivo: cotizaciones del periodo donde un SKU de TRATAMIENTO se cotizo debajo del Nuevo Piso Sugerido
        sql_alertas = f"""
            SELECT
                c.Nro_Cotizacion,
                c.NumeroDocumento_Cot,
                substr(CAST(c.Fecha_Cotizacion AS TEXT), 1, 16) AS Fecha_Hora,
                COALESCE(c.Asesor_Cotizo, c.Usuario_Creador, '') AS Asesor,
                COALESCE(c.Zona_Asesor, '') AS Zona,
                COALESCE(c.Cliente_Nombre, '') AS Cliente,
                TRIM(c.Codigo_Repuesto) AS Codigo_Repuesto,
                p.Descripcion_Repuesto,
                p.Linea_Producto,
                COALESCE(c.Cantidad_Cotizada, 0) AS Cantidad,
                ROUND(c.Precio_Base_USD, 2) AS Precio_Lista,
                ROUND(p.Nuevo_Piso_Sugerido, 2) AS Piso_ML,
                ROUND(c.Precio_Cotizado_Unit_USD, 2) AS Precio_Cotizado,
                ROUND((p.Nuevo_Piso_Sugerido - c.Precio_Cotizado_Unit_USD) * COALESCE(c.Cantidad_Cotizada, 0), 2) AS Fuga_USD,
                COALESCE(c.Estatus_Embudo, c.Estado_Cotizacion, '') AS Estatus
            FROM "{tabla_cot}" c
            INNER JOIN ml_piloto_ab_skus p
                ON TRIM(c.Codigo_Repuesto) = p.Codigo_Repuesto
            WHERE p.Grupo_AB = 'TRATAMIENTO'
              AND c.Precio_Cotizado_Unit_USD < (p.Nuevo_Piso_Sugerido * 0.995)
              AND {where_sql}
            ORDER BY Fuga_USD DESC, c.Fecha_Cotizacion DESC
            LIMIT 120
        """
        alertas_fuga = [dict(r) for r in con.execute(sql_alertas, params).fetchall()]

        # 3) Resumen ejecutivo del embudo general del periodo para contexto
        sql_tot_mes = f"""
            SELECT
                COUNT(*) AS total_lineas_mes,
                SUM(CASE WHEN COALESCE(c.Precio_Cotizado_Unit_USD,0) * COALESCE(c.Cantidad_Cotizada,0) <= 5000 THEN 1 ELSE 0 END) AS lineas_elegibles_ml
            FROM "{tabla_cot}" c
            WHERE {where_sql}
        """
        tot_mes = dict(con.execute(sql_tot_mes, params).fetchone() or {})

        dur_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {
            "ok": True,
            "query_ms": dur_ms,
            "periodo_activo": periodo_activo,
            "periodos_disponibles": periodos_disp,
            "modelo": meta,
            "contexto_mes": tot_mes,
            "resumen_ab": resumen_ab,
            "alertas_fuga": alertas_fuga,
            "skus_piloto": skus_enriched,
            "elasticidad_lineas": lineas,
        }
    finally:
        con.close()
'''
    with open(os.path.join(pkg_dir, "router.py"), "w", encoding="utf-8") as fh:
        fh.write(router_code)
    print("[OK] Router creado: app_embudo/domains/ml_pricing/router.py")


def crear_vista_html_y_js():
    view_path = os.path.join("app_embudo", "templates", "views", "_ml_pricing.html")
    html_code = '''<!-- VISTA PRICING ML & PILOTO A/B EN TIEMPO REAL -->
<div id="vista-mlpricing" class="hidden space-y-4">
  <!-- Cabecera ejecutiva del motor ML -->
  <div class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm flex flex-wrap items-center justify-between gap-3">
    <div>
      <div class="flex items-center gap-2.5 flex-wrap">
        <h2 class="text-base font-extrabold text-slate-900 tracking-tight">Motor Hibrido de Elasticidad &amp; Piloto A/B en Tiempo Real</h2>
        <span id="ml-badge-version" class="px-2 py-0.5 rounded-full text-[10px] font-bold bg-emerald-50 text-emerald-800 border border-emerald-200">LightGBM Offset + Logit OOT</span>
        <span id="ml-badge-ms" class="px-2 py-0.5 rounded-full text-[10px] font-mono bg-slate-100 text-slate-600">-- ms</span>
      </div>
      <p class="text-xs text-slate-500 mt-0.5">
        Monitoreo causal en vivo sobre cotizaciones de <strong id="ml-lbl-periodo" class="text-slate-800">--</strong> (respeta filtros globales de periodo, dia, zona, asesor y reglas de negocio).
      </p>
    </div>
    <div class="flex items-center gap-2">
      <button type="button" onclick="cargarMLPricingRealtime(true)" class="px-3 py-1.5 rounded-lg text-xs font-bold bg-brand-dark text-white hover:bg-slate-800 transition">
        Actualizar en Vivo
      </button>
    </div>
  </div>

  <!-- Tarjetas KPI superiores -->
  <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-3">
    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase tracking-wider text-slate-400">Calidad Predictiva (OOT / Test)</p>
      <p id="ml-kpi-auc" class="text-2xl font-extrabold text-slate-900 mt-1 tabular-nums">0.7433</p>
      <p id="ml-kpi-beta" class="text-xs text-slate-500 mt-1 tabular-nums">Brier: 0.2031 &middot; Beta: -1.02 (z=-8.02)</p>
    </div>

    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase tracking-wider text-slate-400">Upside Base Modelo (2m)</p>
      <p id="ml-kpi-upside" class="text-2xl font-extrabold text-emerald-700 mt-1 tabular-nums">+$41,964</p>
      <p class="text-xs text-slate-500 mt-1 tabular-nums">+4.82% solo disciplina descuentos (&le;$5k)</p>
    </div>

    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase tracking-wider text-slate-400">Tratamiento vs Control (Vivo)</p>
      <p id="ml-kpi-ab-win" class="text-2xl font-extrabold text-brand-teal mt-1 tabular-nums">--% vs --%</p>
      <p id="ml-kpi-ab-cots" class="text-xs text-slate-500 mt-1 tabular-nums">Cots mes: -- Trat / -- Ctrl</p>
    </div>

    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase tracking-wider text-slate-400">Adherencia al Piso ML (Trat.)</p>
      <p id="ml-kpi-adherencia" class="text-2xl font-extrabold text-slate-900 mt-1 tabular-nums">--%</p>
      <p id="ml-kpi-mg-trat" class="text-xs text-slate-500 mt-1 tabular-nums">Margen real capturado: $0</p>
    </div>

    <div class="bg-white rounded-xl border border-slate-200 p-3.5 shadow-sm">
      <p class="text-[11px] font-bold uppercase tracking-wider text-rose-700">Fuga Activa Bajo Piso ML</p>
      <p id="ml-kpi-fuga" class="text-2xl font-extrabold text-rose-700 mt-1 tabular-nums">$0</p>
      <p id="ml-kpi-fuga-cnt" class="text-xs text-slate-500 mt-1 tabular-nums">0 lineas cotizadas debajo del piso</p>
    </div>
  </div>

  <!-- Comparativa directa Grupo Tratamiento vs Grupo Control -->
  <div class="bg-white rounded-xl border border-slate-200 p-4 shadow-sm">
    <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
      <div>
        <h3 class="text-xs font-bold uppercase tracking-wide text-slate-900">Telemetria del Experimento Controlado A/B (72 SKUs Balanceados)</h3>
        <p class="text-[11px] text-slate-500">Comparacion en vivo sobre el periodo seleccionado entre los 36 SKUs con recorte de descuento y los 36 SKUs testigo.</p>
      </div>
    </div>
    <div class="overflow-x-auto border border-slate-200 rounded-lg">
      <table data-export-name="Resumen_Piloto_AB_Vivo" class="w-full text-xs text-left border-collapse">
        <thead class="bg-slate-50 text-slate-600 uppercase text-[10px] border-b border-slate-200">
          <tr>
            <th class="px-3 py-2">Grupo Experimental</th>
            <th class="px-3 py-2">Politica Comercial</th>
            <th class="px-3 py-2 text-right">SKUs Totales</th>
            <th class="px-3 py-2 text-right">SKUs Cotizados (Vivo)</th>
            <th class="px-3 py-2 text-right">Lineas Cotizadas (Vivo)</th>
            <th class="px-3 py-2 text-right">Lineas Ganadas (Vivo)</th>
            <th class="px-3 py-2 text-right">WinRate Vivo %</th>
            <th class="px-3 py-2 text-right">Cumplimiento Piso ML %</th>
            <th class="px-3 py-2 text-right">Margen Ganado Vivo USD</th>
            <th class="px-3 py-2 text-right">Margen Basal (Oct-Nov)</th>
          </tr>
        </thead>
        <tbody id="ml-tbody-ab-resumen" class="divide-y divide-slate-100 tabular-nums"></tbody>
      </table>
    </div>
  </div>

  <!-- Sub-navegacion de tablas detalladas -->
  <div class="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
    <div class="px-4 pt-3 pb-2 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 bg-slate-50">
      <div class="flex flex-wrap items-center gap-1.5">
        <button type="button" id="ml-subtab-fugas" onclick="cambiarSubtabML('fugas')" class="px-3 py-1.5 rounded-lg text-xs font-bold bg-brand-dark text-white">
          Radar Fugas en Vivo (<span id="ml-cnt-fugas">0</span>)
        </button>
        <button type="button" id="ml-subtab-skus" onclick="cambiarSubtabML('skus')" class="px-3 py-1.5 rounded-lg text-xs font-bold bg-white text-slate-700 border border-slate-200 hover:bg-slate-100">
          72 SKUs del Piloto A/B
        </button>
        <button type="button" id="ml-subtab-lineas" onclick="cambiarSubtabML('lineas')" class="px-3 py-1.5 rounded-lg text-xs font-bold bg-white text-slate-700 border border-slate-200 hover:bg-slate-100">
          Elasticidad y Regla de Lerner por Linea (15)
        </button>
      </div>

      <div id="ml-filtros-skus" class="hidden flex items-center gap-2">
        <select id="ml-sel-grupo" onchange="renderTablaSKUsML()" class="border border-slate-300 rounded-lg px-2.5 py-1 text-xs bg-white text-slate-700">
          <option value="">Ambos Grupos (72)</option>
          <option value="TRATAMIENTO">Solo TRATAMIENTO (36)</option>
          <option value="CONTROL">Solo CONTROL (36)</option>
        </select>
        <input id="ml-inp-buscar" oninput="renderTablaSKUsML()" type="text" placeholder="Buscar SKU, descripcion o linea..." class="border border-slate-300 rounded-lg px-2.5 py-1 text-xs w-56 bg-white text-slate-800" />
      </div>
    </div>

    <!-- Panel 1: Radar de Fugas en Vivo -->
    <div id="ml-pane-fugas" class="p-4">
      <p class="text-xs text-slate-500 mb-2.5">
        Cotizaciones emitidas en el periodo donde un repuesto del grupo <strong>TRATAMIENTO</strong> fue cotizado por debajo del <strong>Nuevo Piso Sugerido por ML</strong>. Haz clic en el Nro. de Cotizacion para abrir el documento completo.
      </p>
      <div class="overflow-x-auto border border-slate-200 rounded-lg max-h-[460px]">
        <table data-export-name="Radar_Fugas_Piso_ML" class="w-full text-xs text-left border-collapse">
          <thead class="bg-slate-50 text-slate-600 uppercase text-[10px] border-b border-slate-200 sticky top-0 z-10">
            <tr>
              <th class="px-2.5 py-2">Cotizacion</th>
              <th class="px-2.5 py-2">Fecha / Hora</th>
              <th class="px-2.5 py-2">Asesor</th>
              <th class="px-2.5 py-2">Cliente</th>
              <th class="px-2.5 py-2">SKU</th>
              <th class="px-2.5 py-2">Linea</th>
              <th class="px-2.5 py-2 text-right">Cant.</th>
              <th class="px-2.5 py-2 text-right">P. Lista</th>
              <th class="px-2.5 py-2 text-right">Piso ML</th>
              <th class="px-2.5 py-2 text-right">P. Cotizado</th>
              <th class="px-2.5 py-2 text-right">Fuga USD</th>
              <th class="px-2.5 py-2">Estatus</th>
            </tr>
          </thead>
          <tbody id="ml-tbody-fugas" class="divide-y divide-slate-100 tabular-nums"></tbody>
        </table>
      </div>
    </div>

    <!-- Panel 2: 72 SKUs del Piloto A/B -->
    <div id="ml-pane-skus" class="hidden p-4">
      <div class="overflow-x-auto border border-slate-200 rounded-lg max-h-[500px]">
        <table data-export-name="Piloto_AB_72_SKUs" class="w-full text-xs text-left border-collapse">
          <thead class="bg-slate-50 text-slate-600 uppercase text-[10px] border-b border-slate-200 sticky top-0 z-10">
            <tr>
              <th class="px-2.5 py-2">Grupo A/B</th>
              <th class="px-2.5 py-2">Par</th>
              <th class="px-2.5 py-2">SKU</th>
              <th class="px-2.5 py-2">Descripcion</th>
              <th class="px-2.5 py-2">Linea</th>
              <th class="px-2.5 py-2 text-right">P. Lista</th>
              <th class="px-2.5 py-2 text-right">P. Cot. Hist</th>
              <th class="px-2.5 py-2 text-right">Nuevo Piso ML</th>
              <th class="px-2.5 py-2 text-right">Ajuste %</th>
              <th class="px-2.5 py-2 text-right">Upside 2m</th>
              <th class="px-2.5 py-2 text-right">Cots Vivo</th>
              <th class="px-2.5 py-2 text-right">P. Cot Vivo</th>
              <th class="px-2.5 py-2 text-right">Win Vivo %</th>
              <th class="px-2.5 py-2 text-right">Adherencia %</th>
              <th class="px-2.5 py-2 text-right">Mg Vivo USD</th>
            </tr>
          </thead>
          <tbody id="ml-tbody-skus" class="divide-y divide-slate-100 tabular-nums"></tbody>
        </table>
      </div>
    </div>

    <!-- Panel 3: Curvas de Elasticidad por Linea -->
    <div id="ml-pane-lineas" class="hidden p-4">
      <p class="text-xs text-slate-500 mb-2.5">
        Parametros econometricos del modelo semiparametrico entrenado con ventana expansiva sin fuga temporal. Las lineas con <code>z_stat &gt; -1.64</code> o endogeneidad residual quedan bloqueadas automaticamente por el guardrail estadistico.
      </p>
      <div class="overflow-x-auto border border-slate-200 rounded-lg">
        <table data-export-name="Elasticidad_Lineas_ML" class="w-full text-xs text-left border-collapse">
          <thead class="bg-slate-50 text-slate-600 uppercase text-[10px] border-b border-slate-200">
            <tr>
              <th class="px-3 py-2">Linea de Producto</th>
              <th class="px-3 py-2 text-right">Muestra OOT</th>
              <th class="px-3 py-2 text-right">WinRate Base %</th>
              <th class="px-3 py-2 text-right">Margen Base %</th>
              <th class="px-3 py-2 text-right">Beta Log(P/Lista)</th>
              <th class="px-3 py-2 text-right">Error Est. (SE)</th>
              <th class="px-3 py-2 text-right">Estadistico z</th>
              <th class="px-3 py-2 text-right">Elasticidad</th>
              <th class="px-3 py-2 text-right">Indice Lerner</th>
              <th class="px-3 py-2">Guardrail / Estado</th>
              <th class="px-3 py-2 text-right">Delta P Sug. %</th>
              <th class="px-3 py-2 text-right">Upside 2m USD</th>
            </tr>
          </thead>
          <tbody id="ml-tbody-lineas" class="divide-y divide-slate-100 tabular-nums"></tbody>
        </table>
      </div>
    </div>
  </div>
</div>
'''
    with open(view_path, "w", encoding="utf-8") as fh:
        fh.write(html_code)
    print(f"[OK] Vista HTML creada: {view_path}")

    js_path = os.path.join("app_embudo", "static", "js", "ml_pricing.js")
    js_code = '''let _mlDataCache = null;
let _mlSubtabActiva = 'fugas';
let _mlAbortCtrl = null;

function cambiarSubtabML(tab) {
  _mlSubtabActiva = tab;
  const tabs = ['fugas', 'skus', 'lineas'];
  const clsOn = 'px-3 py-1.5 rounded-lg text-xs font-bold bg-brand-dark text-white';
  const clsOff = 'px-3 py-1.5 rounded-lg text-xs font-bold bg-white text-slate-700 border border-slate-200 hover:bg-slate-100';

  tabs.forEach(t => {
    const btn = document.getElementById('ml-subtab-' + t);
    const pane = document.getElementById('ml-pane-' + t);
    if (btn) btn.className = (t === tab) ? clsOn : clsOff;
    if (pane) pane.classList.toggle('hidden', t !== tab);
  });

  const boxFiltros = document.getElementById('ml-filtros-skus');
  if (boxFiltros) boxFiltros.classList.toggle('hidden', tab !== 'skus');
}

function _badgeEstadoML(est) {
  if (est === 'OPTIMIZABLE') {
    return '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800">OPTIMIZABLE</span>';
  }
  if (est === 'CONGELAR_ENDOG') {
    return '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-800">CONGELAR (ENDOGENEIDAD)</span>';
  }
  return '<span class="px-2 py-0.5 rounded text-[10px] font-bold bg-slate-200 text-slate-700">CONGELAR (NO SIGNIF.)</span>';
}

async function cargarMLPricingRealtime() {
  if (_mlAbortCtrl) _mlAbortCtrl.abort();
  _mlAbortCtrl = new AbortController();

  const qs = new URLSearchParams();
  const elPer = document.getElementById('f-periodo');
  const elUbi = document.getElementById('f-ubi');
  const elZona = document.getElementById('f-zona');
  const elAse = document.getElementById('f-asesor');

  if (elPer && elPer.value) qs.set('periodo', elPer.value);
  if (elUbi && elUbi.value) qs.set('ubi', elUbi.value);
  if (elZona && elZona.value) qs.set('zona', elZona.value);
  if (elAse && elAse.value) qs.set('asesor', elAse.value);
  if (typeof fechaFiltro !== 'undefined' && fechaFiltro) qs.set('dia', fechaFiltro);
  qs.set('reglas', (typeof aplicarReglas !== 'undefined' && !aplicarReglas) ? '0' : '1');

  try {
    const res = await fetch('/api/ml-pricing/realtime?' + qs.toString(), { signal: _mlAbortCtrl.signal });
    if (!res.ok) return;
    const data = await res.json();
    if (!data.ok) return;
    _mlDataCache = data;
    renderVistaMLPricing(data);
  } catch (err) {
    if (err && err.name === 'AbortError') return;
    console.error('Error cargando ML Pricing:', err);
  }
}

function renderVistaMLPricing(d) {
  const m = d.modelo || {};
  const ab = d.resumen_ab || {};
  const tr = ab.TRATAMIENTO || {};
  const ct = ab.CONTROL || {};

  const elPer = document.getElementById('ml-lbl-periodo');
  if (elPer) elPer.textContent = d.periodo_activo || '--';
  const elMs = document.getElementById('ml-badge-ms');
  if (elMs) elMs.textContent = (d.query_ms ?? '--') + ' ms';

  document.getElementById('ml-kpi-auc').textContent = Number(m.auc_test || 0.7433).toFixed(4);
  document.getElementById('ml-kpi-beta').textContent = `Brier: ${Number(m.brier_test || 0.2031).toFixed(4)} · Beta: ${Number(m.beta_global || -1.024).toFixed(2)} (z=${Number(m.z_global || -8.02).toFixed(2)})`;
  document.getElementById('ml-kpi-upside').textContent = '+' + fmtUSD0(m.upside_2m_usd || 41964);

  const wTr = tr.cots_live > 0 ? tr.winrate_live_pct.toFixed(1) + '%' : 'S/M';
  const wCt = ct.cots_live > 0 ? ct.winrate_live_pct.toFixed(1) + '%' : 'S/M';
  document.getElementById('ml-kpi-ab-win').textContent = `${wTr} vs ${wCt}`;
  document.getElementById('ml-kpi-ab-cots').textContent = `Lineas mes: ${fmtInt(tr.cots_live || 0)} Trat / ${fmtInt(ct.cots_live || 0)} Ctrl`;

  const adh = tr.cots_live > 0 ? tr.adherencia_live_pct.toFixed(1) + '%' : 'Sin cots';
  document.getElementById('ml-kpi-adherencia').textContent = adh;
  document.getElementById('ml-kpi-mg-trat').textContent = `Margen real capturado: ${fmtUSD0(tr.mg_live_usd || 0)}`;

  const fugas = d.alertas_fuga || [];
  document.getElementById('ml-kpi-fuga').textContent = fmtUSD(tr.fuga_usd || 0);
  document.getElementById('ml-kpi-fuga-cnt').textContent = `${fmtInt(fugas.length)} lineas bajo piso sugerido`;
  document.getElementById('ml-cnt-fugas').textContent = fmtInt(fugas.length);

  // Tabla comparativa A/B
  const tbResumen = document.getElementById('ml-tbody-ab-resumen');
  tbResumen.innerHTML = [
    { g: 'TRATAMIENTO', pol: 'Subir piso de descuento hacia Lista', r: tr, badge: 'bg-emerald-100 text-emerald-800' },
    { g: 'CONTROL', pol: 'Mantener politica actual (Testigo)', r: ct, badge: 'bg-slate-200 text-slate-800' }
  ].map(x => `
    <tr class="hover:bg-slate-50">
      <td class="px-3 py-2.5"><span class="px-2 py-0.5 rounded text-[11px] font-bold ${x.badge}">${x.g}</span></td>
      <td class="px-3 py-2.5 text-slate-600">${escHtml(x.pol)}</td>
      <td class="px-3 py-2.5 text-right font-semibold">${fmtInt(x.r.skus || 0)}</td>
      <td class="px-3 py-2.5 text-right">${fmtInt(x.r.skus_activos || 0)}</td>
      <td class="px-3 py-2.5 text-right font-bold text-slate-900">${fmtInt(x.r.cots_live || 0)}</td>
      <td class="px-3 py-2.5 text-right text-emerald-700 font-semibold">${fmtInt(x.r.wins_live || 0)}</td>
      <td class="px-3 py-2.5 text-right font-bold">${x.r.cots_live > 0 ? x.r.winrate_live_pct.toFixed(1) + '%' : '--'}</td>
      <td class="px-3 py-2.5 text-right font-semibold ${x.g === 'TRATAMIENTO' && x.r.adherencia_live_pct < 75 ? 'text-amber-700' : 'text-slate-700'}">
        ${x.r.cots_live > 0 ? x.r.adherencia_live_pct.toFixed(1) + '%' : '--'}
      </td>
      <td class="px-3 py-2.5 text-right font-extrabold text-emerald-700">${fmtUSD(x.r.mg_live_usd || 0)}</td>
      <td class="px-3 py-2.5 text-right text-slate-500">${fmtUSD0(x.r.mg_base_2m || 0)}</td>
    </tr>
  `).join('');

  // Panel 1: Fugas en vivo
  const tbFugas = document.getElementById('ml-tbody-fugas');
  if (!fugas.length) {
    tbFugas.innerHTML = '<tr><td colspan="12" class="px-3 py-8 text-center text-slate-400">Sin fugas detectadas en este corte: todas las cotizaciones de TRATAMIENTO respetan el piso sugerido por ML (o aun no registran emisiones en el filtro actual).</td></tr>';
  } else {
    tbFugas.innerHTML = fugas.map(f => `
      <tr class="hover:bg-rose-50/40">
        <td class="px-2.5 py-2 font-mono font-bold text-brand-teal cursor-pointer hover:underline" onclick="abrirCotizacionComoDocumento(${Number(f.Nro_Cotizacion)})">
          #${escHtml(f.NumeroDocumento_Cot || f.Nro_Cotizacion)}
        </td>
        <td class="px-2.5 py-2 text-slate-500 whitespace-nowrap">${escHtml(f.Fecha_Hora || '')}</td>
        <td class="px-2.5 py-2 font-medium text-slate-800 truncate max-w-[150px]">${escHtml(f.Asesor || '')}</td>
        <td class="px-2.5 py-2 text-slate-600 truncate max-w-[190px]" title="${escHtml(f.Cliente)}">${escHtml(f.Cliente || '')}</td>
        <td class="px-2.5 py-2 font-mono font-semibold text-slate-900">${escHtml(f.Codigo_Repuesto)}</td>
        <td class="px-2.5 py-2 text-slate-500 truncate max-w-[130px]">${escHtml(f.Linea_Producto || '')}</td>
        <td class="px-2.5 py-2 text-right">${Number(f.Cantidad || 0)}</td>
        <td class="px-2.5 py-2 text-right text-slate-500">${fmtUSD(f.Precio_Lista)}</td>
        <td class="px-2.5 py-2 text-right font-bold text-emerald-700">${fmtUSD(f.Piso_ML)}</td>
        <td class="px-2.5 py-2 text-right font-bold text-rose-700">${fmtUSD(f.Precio_Cotizado)}</td>
        <td class="px-2.5 py-2 text-right font-extrabold text-rose-700">-${fmtUSD(f.Fuga_USD)}</td>
        <td class="px-2.5 py-2">${typeof badgeEstatus === 'function' ? badgeEstatus(f.Estatus) : escHtml(f.Estatus)}</td>
      </tr>
    `).join('');
  }

  renderTablaSKUsML();

  // Panel 3: Lineas de producto
  const tbLin = document.getElementById('ml-tbody-lineas');
  tbLin.innerHTML = (d.elasticidad_lineas || []).map(l => `
    <tr class="hover:bg-slate-50">
      <td class="px-3 py-2 font-bold text-slate-900">${escHtml(l.Linea_Producto)}</td>
      <td class="px-3 py-2 text-right text-slate-600">${fmtInt(l.N_OOT)}</td>
      <td class="px-3 py-2 text-right">${Number(l.Win_Pct).toFixed(1)}%</td>
      <td class="px-3 py-2 text-right">${Number(l.Mg_Pct).toFixed(1)}%</td>
      <td class="px-3 py-2 text-right font-mono ${l.Beta_LogP < 0 ? 'text-slate-900' : 'text-amber-700'}">${Number(l.Beta_LogP).toFixed(2)}</td>
      <td class="px-3 py-2 text-right text-slate-400">${Number(l.SE).toFixed(2)}</td>
      <td class="px-3 py-2 text-right font-semibold ${l.z_stat <= -1.64 ? 'text-emerald-700' : 'text-slate-400'}">${Number(l.z_stat).toFixed(2)}</td>
      <td class="px-3 py-2 text-right font-bold">${Number(l.Elasticidad).toFixed(2)}</td>
      <td class="px-3 py-2 text-right">${Number(l.Indice_Lerner).toFixed(2)}</td>
      <td class="px-3 py-2">${_badgeEstadoML(l.Estado_Opt)}</td>
      <td class="px-3 py-2 text-right font-semibold">${l.DeltaP_Sugerido_Pct > 0 ? '+' + Number(l.DeltaP_Sugerido_Pct).toFixed(2) + '%' : '0.00%'}</td>
      <td class="px-3 py-2 text-right font-extrabold ${l.Upside_Test_2m_USD > 0 ? 'text-emerald-700' : 'text-slate-400'}">${l.Upside_Test_2m_USD > 0 ? '+' + fmtUSD0(l.Upside_Test_2m_USD) : '$0'}</td>
    </tr>
  `).join('');
}

function renderTablaSKUsML() {
  if (!_mlDataCache) return;
  const filtroGrp = (document.getElementById('ml-sel-grupo')?.value || '').trim();
  const q = (document.getElementById('ml-inp-buscar')?.value || '').trim().toLowerCase();

  const rows = (_mlDataCache.skus_piloto || []).filter(r => {
    if (filtroGrp && r.Grupo_AB !== filtroGrp) return false;
    if (q) {
      const txt = `${r.Codigo_Repuesto} ${r.Descripcion_Repuesto} ${r.Linea_Producto}`.toLowerCase();
      if (!txt.includes(q)) return false;
    }
    return true;
  });

  const tb = document.getElementById('ml-tbody-skus');
  tb.innerHTML = rows.map(r => {
    const esTrat = r.Grupo_AB === 'TRATAMIENTO';
    const clsGrp = esTrat ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-200 text-slate-700';
    return `
      <tr class="hover:bg-slate-50">
        <td class="px-2.5 py-2"><span class="px-2 py-0.5 rounded text-[10px] font-bold ${clsGrp}">${escHtml(r.Grupo_AB)}</span></td>
        <td class="px-2.5 py-2 font-mono text-[10px] text-slate-400">${escHtml(r.Par_Estratificado || '')}</td>
        <td class="px-2.5 py-2 font-mono font-bold text-slate-900">${escHtml(r.Codigo_Repuesto)}</td>
        <td class="px-2.5 py-2 text-slate-600 truncate max-w-[210px]" title="${escHtml(r.Descripcion_Repuesto)}">${escHtml(r.Descripcion_Repuesto)}</td>
        <td class="px-2.5 py-2 text-slate-500 truncate max-w-[140px]">${escHtml(r.Linea_Producto)}</td>
        <td class="px-2.5 py-2 text-right text-slate-500">${fmtUSD(r.Precio_Lista)}</td>
        <td class="px-2.5 py-2 text-right">${fmtUSD(r.Precio_Cot_Actual)}</td>
        <td class="px-2.5 py-2 text-right font-bold ${esTrat ? 'text-emerald-700' : 'text-slate-500'}">${fmtUSD(r.Nuevo_Piso_Sugerido)}</td>
        <td class="px-2.5 py-2 text-right font-semibold">+${Number(r.Delta_Precio_Pct).toFixed(2)}%</td>
        <td class="px-2.5 py-2 text-right font-bold text-emerald-700">+${fmtUSD(r.Upside_2m_USD)}</td>
        <td class="px-2.5 py-2 text-right font-bold ${r.cots_live > 0 ? 'text-slate-900' : 'text-slate-300'}">${fmtInt(r.cots_live)}</td>
        <td class="px-2.5 py-2 text-right">${r.p_cot_live !== null ? fmtUSD(r.p_cot_live) : '--'}</td>
        <td class="px-2.5 py-2 text-right">${r.win_live_pct !== null ? r.win_live_pct.toFixed(1) + '%' : '--'}</td>
        <td class="px-2.5 py-2 text-right font-semibold ${r.adherencia_piso_pct !== null && r.adherencia_piso_pct < 75 ? 'text-rose-700' : 'text-emerald-700'}">
          ${r.adherencia_piso_pct !== null ? r.adherencia_piso_pct.toFixed(0) + '%' : '--'}
        </td>
        <td class="px-2.5 py-2 text-right font-bold">${r.cots_live > 0 ? fmtUSD(r.mg_live_usd) : '$0.00'}</td>
      </tr>
    `;
  }).join('');
}
'''
    with open(js_path, "w", encoding="utf-8") as fh:
        fh.write(js_code)
    print(f"[OK] Script frontend creado: {js_path}")


def parchar_archivo(ruta: str, condicion_ya_aplicado: str, viejo: str, nuevo: str):
    with open(ruta, "r", encoding="utf-8") as fh:
        txt = fh.read()
    if condicion_ya_aplicado in txt:
        print(f"[SKIP] Ya estaba integrado en {ruta}")
        return
    if viejo not in txt:
        raise RuntimeError(f"No se encontro el ancla esperada en {ruta}: {viejo[:60]}")
    txt_nuevo = txt.replace(viejo, nuevo, 1)
    with open(ruta, "w", encoding="utf-8") as fh:
        fh.write(txt_nuevo)
    print(f"[OK] Integrado en {ruta}")


def integrar_en_app_existente():
    # 1. app_embudo/main.py (import + include_router)
    parchar_archivo(
        "app_embudo/main.py",
        "ml_pricing_router",
        "from app_embudo.domains.pricing_radar.router import router as pricing_radar_router",
        "from app_embudo.domains.pricing_radar.router import router as pricing_radar_router\nfrom app_embudo.domains.ml_pricing.router import router as ml_pricing_router",
    )
    parchar_archivo(
        "app_embudo/main.py",
        "app.include_router(ml_pricing_router)",
        "app.include_router(pricing_radar_router)",
        "app.include_router(pricing_radar_router)\napp.include_router(ml_pricing_router)",
    )

    # 2. app_embudo/templates/index.html
    parchar_archivo(
        "app_embudo/templates/index.html",
        "views/_ml_pricing.html",
        '{% include "views/_admin.html" %}',
        '{% include "views/_ml_pricing.html" %}\n        {% include "views/_admin.html" %}',
    )

    # 3. app_embudo/templates/partials/_sidebar.html
    btn_sidebar = '''        <button id="nav-mlpricing" onclick="cambiarVista('mlpricing')" title="Pricing ML y Piloto A/B en Tiempo Real" class="sb-item w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-xs font-semibold transition text-slate-300 hover:bg-slate-800 hover:text-white">
          <svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path stroke-linecap="round" stroke-linejoin="round" d="M9 3v2m6-2v2M9 19v2m6-2v2M5 9H3m2 6H3m18-6h-2m2 6h-2M7 19h10a2 2 0 002-2V7a2 2 0 00-2-2H7a2 2 0 00-2 2v10a2 2 0 002 2zM9 9h6v6H9V9z"/></svg>
          <span class="sb-label truncate">Pricing ML &amp; Piloto A/B</span>
        </button>

        <button id="nav-admin"'''
    parchar_archivo(
        "app_embudo/templates/partials/_sidebar.html",
        'id="nav-mlpricing"',
        '        <button id="nav-admin"',
        btn_sidebar,
    )

    # 4. app_embudo/templates/partials/_scripts.html
    script_tag = '''<script src="{{ asset_url('js/ml_pricing.js') if asset_url is defined else '/static/js/ml_pricing.js?v=64' }}"></script>\n<script src="{{ asset_url('js/auto_refresh.js')'''
    parchar_archivo(
        "app_embudo/templates/partials/_scripts.html",
        "js/ml_pricing.js",
        '<script src="{{ asset_url(\'js/auto_refresh.js\')',
        script_tag,
    )

    # 5. app_embudo/static/js/core.js (titulo, array de vistas, carga al abrir y auto-refresh en cargarDashboard)
    parchar_archivo(
        "app_embudo/static/js/core.js",
        "mlpricing: 'Motor Hibrido de Elasticidad",
        "  admin: 'Administrador de Reglas de Negocio'",
        "  mlpricing: 'Motor Hibrido de Elasticidad y Piloto A/B en Tiempo Real',\n  admin: 'Administrador de Reglas de Negocio'",
    )
    parchar_archivo(
        "app_embudo/static/js/core.js",
        "'mlpricing', 'admin'",
        "['general', 'rentabilidad', 'clientes', 'velocimetros', 'estado15d', 'historico', 'calendario', 'cotizaciones', 'comprobantes', 'promociones', 'admin']",
        "['general', 'rentabilidad', 'clientes', 'velocimetros', 'estado15d', 'historico', 'calendario', 'cotizaciones', 'comprobantes', 'promociones', 'mlpricing', 'admin']",
    )
    parchar_archivo(
        "app_embudo/static/js/core.js",
        "if (vista === 'mlpricing'",
        "  if (vista === 'promociones') cargarPromociones();",
        "  if (vista === 'promociones') cargarPromociones();\n  if (vista === 'mlpricing' && typeof cargarMLPricingRealtime === 'function') cargarMLPricingRealtime();",
    )
    parchar_archivo(
        "app_embudo/static/js/core.js",
        "if (vistaActual === 'mlpricing'",
        "if (vistaActual === 'velocimetros') renderVelocimetros();",
        "if (vistaActual === 'velocimetros') renderVelocimetros();\n    if (vistaActual === 'mlpricing' && typeof cargarMLPricingRealtime === 'function') cargarMLPricingRealtime();",
    )

    # 6. app_embudo/static/js/auth_rbac.js (visibilidad para roles de Gerencia / Admin / Jefe Comercial)
    rbac_snippet = """    const btnML = document.getElementById('nav-mlpricing');
    if (btnML) {
      const rolesML = ['ADMIN_MAESTRO', 'GERENCIA_REPUESTOS', 'JEFE_COMERCIAL', 'JEFE_ZONA'];
      btnML.style.display = rolesML.includes(String(user.rol || '').toUpperCase()) ? '' : 'none';
    }
"""
    parchar_archivo(
        "app_embudo/static/js/auth_rbac.js",
        "nav-mlpricing",
        "    // 2. Bloquear filtro de Ubi si es JEFE_ZONA",
        rbac_snippet + "\n    // 2. Bloquear filtro de Ubi si es JEFE_ZONA",
    )


if __name__ == "__main__":
    poblar_tablas_ml_sqlite()
    crear_router_backend()
    crear_vista_html_y_js()
    integrar_en_app_existente()
    print("\n=== INSTALACION COMPLETADA CON EXITO ===")
