import base64
import hashlib
import hmac
import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
import unittest

# Configurar aislamiento total ANTES de importar app_embudo para nunca tocar bases o logs de produccion
_TEST_TMP_ROOT = tempfile.mkdtemp(prefix="embudo_unittest_")
os.environ["DISABLE_AUTO_SYNC"] = "1"
os.environ["EXTERNAL_ETL_WORKER"] = "1"
os.environ["EMBUDO_DB_CONFIG"] = os.path.join(_TEST_TMP_ROOT, "config_test.db")
os.environ["EMBUDO_DB_CACHE"] = os.path.join(_TEST_TMP_ROOT, "cache_test.db")
os.environ["EMBUDO_BACKUP_DIR"] = os.path.join(_TEST_TMP_ROOT, "backups")
os.environ["EMBUDO_LOG_DIR"] = os.path.join(_TEST_TMP_ROOT, "logs")
os.environ["ADMIN_INIT_PASSWORD"] = "AdminUnitTest2026!"

import pandas as pd
from fastapi.testclient import TestClient

from app_embudo.core.analytics_engine import ensure_analytical_indexes_and_views
from app_embudo.core.business_rules import (
    aplicar_exclusion_clientes,
    aplicar_exclusion_productos,
)
from app_embudo.core.data_loader import MONTH_CACHE, cargar_periodo_en_memoria, limpiar_cache_ram
from app_embudo.core.db import atomic_sqlite_backup
from app_embudo.core.logging_config import log_event
from app_embudo.core.response_cache import clear_resp_cache
from app_embudo.core.settings import settings
from app_embudo.core.sync_tracker import (
    finish_sync_run,
    get_sync_version,
    start_sync_run,
    update_worker_heartbeat,
)
from app_embudo.main import app


def _seed_isolated_cache_db(db_path: str) -> None:
    real_cache = os.path.join(os.getcwd(), "cache_embudo_spring.db")
    with sqlite3.connect(f"file:{real_cache}?mode=ro", uri=True) as src, sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        df_cot_t = pd.read_sql_query("SELECT * FROM cotizaciones_2026_11 LIMIT 1", src)
        df_ped_t = pd.read_sql_query("SELECT * FROM pedidos_2026_11 LIMIT 1", src)
        df_nc_t = pd.read_sql_query("SELECT * FROM notas_credito_2026_11 LIMIT 1", src)

        # Particion 2026_10 con 1 columna menos (simula variacion historica de esquema)
        cot_10 = df_cot_t.copy()
        cot_10["Nro_Cotizacion"] = "COT-10-01"
        cot_10["Fecha_Cotizacion"] = "2026-10-15 10:00:00"
        cot_10["Cod_Asesor"] = "575"
        cot_10["Cliente_Nombre"] = "CLIENTE OCTUBRE SAC"
        cot_10["Monto_Cotizado_Neto_USD"] = 300.0
        if "Motivo_Anulacion" in cot_10.columns:
            cot_10 = cot_10.drop(columns=["Motivo_Anulacion"])
        cot_10.to_sql("cotizaciones_2026_10", conn, index=False)

        ped_10 = df_ped_t.copy()
        ped_10["Nro_Pedido"] = "PED-10-01"
        ped_10["Fecha_Pedido"] = "2026-10-15 11:00:00"
        ped_10["Cod_Asesor"] = "575"
        ped_10["Asesor"] = "Luis Quispe"
        ped_10["Cliente_Nombre"] = "CLIENTE OCTUBRE SAC"
        ped_10["Cliente_RUC"] = "20111111111"
        ped_10["Cantidad_Pedida"] = 1.0
        ped_10["Cantidad_Facturada_Real"] = 1.0
        ped_10["Costo_Ref_Unit_USD"] = 150.0
        ped_10["Monto_Pedido_Neto_USD"] = 300.0
        ped_10["Monto_Facturado_Pedido_USD"] = 300.0
        ped_10["Monto_Neto_Post_NC_USD"] = 300.0
        ped_10["Monto_Neto_Efectivo_USD"] = 300.0
        ped_10.to_sql("pedidos_2026_10", conn, index=False)

        # Particion 2026_11 con dos asesores de distintas regiones (CENTRO vs NORTE)
        cot_11 = df_cot_t.copy()
        cot_11["Nro_Cotizacion"] = "COT-11-01"
        cot_11["Fecha_Cotizacion"] = "2026-11-10 09:30:00"
        cot_11["Cod_Asesor"] = "575"
        cot_11["Asesor_Cotizo"] = "Luis Quispe"
        cot_11["Cliente_Nombre"] = "TRANSPORTES NORTE SUR SAC"
        cot_11["Cliente_RUC"] = "20123456789"
        cot_11["Cantidad_Cotizada"] = 2.0
        cot_11["Monto_Cotizado_Neto_USD"] = 200.0
        cot_11["Monto_Descuento_Cot_USD"] = 10.0
        cot_11["Costo_Ref_Unit_USD"] = 60.0
        cot_11.to_sql("cotizaciones_2026_11", conn, index=False)

        ped_11_a = df_ped_t.iloc[0].to_dict()
        ped_11_a.update({
            "Nro_Pedido": "PED-11-01",
            "Fecha_Pedido": "2026-11-10 10:15:00",
            "Cod_Asesor": "575",
            "Asesor": "Luis Quispe",
            "Sucursal": "Ate",
            "Cliente_Nombre": "TRANSPORTES NORTE SUR SAC",
            "Cliente_RUC": "20123456789",
            "Cantidad_Pedida": 2.0,
            "Cantidad_Facturada_Real": 2.0,
            "Cantidad_NC_Real": 0.0,
            "Costo_Ref_Unit_USD": 60.0,
            "Monto_Pedido_Neto_USD": 200.0,
            "Monto_Facturado_Pedido_USD": 200.0,
            "Monto_NC_USD": 0.0,
            "Monto_Neto_Post_NC_USD": 200.0,
            "Monto_Neto_Efectivo_USD": 200.0,
        })
        ped_11_b = dict(ped_11_a)
        ped_11_b.update({
            "Nro_Pedido": "PED-11-02",
            "Fecha_Pedido": "2026-11-11 14:00:00",
            "Cod_Asesor": "042",
            "Asesor": "Raul Luperdi",
            "Sucursal": "Trujillo",
            "Cliente_Nombre": "AGRO TRUJILLO SAA",
            "Cliente_RUC": "20987654321",
            "Cantidad_Pedida": 4.0,
            "Cantidad_Facturada_Real": 4.0,
            "Costo_Ref_Unit_USD": 50.0,
            "Monto_Pedido_Neto_USD": 400.0,
            "Monto_Facturado_Pedido_USD": 400.0,
            "Monto_Neto_Post_NC_USD": 400.0,
            "Monto_Neto_Efectivo_USD": 400.0,
        })
        pd.DataFrame([ped_11_a, ped_11_b]).to_sql("pedidos_2026_11", conn, index=False)
        df_nc_t.iloc[0:0].to_sql("notas_credito_2026_11", conn, index=False)


def tearDownModule():
    shutil.rmtree(_TEST_TMP_ROOT, ignore_errors=True)


class EmbudoIntegralTestSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _seed_isolated_cache_db(settings.db_cache)
        limpiar_cache_ram()
        clear_resp_cache()
        cls.client_ctx = TestClient(app)
        cls.client = cls.client_ctx.__enter__()

        # Autenticar ADMIN_MAESTRO y crear ASESOR 575 de prueba
        r_adm = cls.client.post(
            "/api/auth/login",
            json={"username": "edson.admin", "password": "AdminUnitTest2026!"},
        )
        assert r_adm.status_code == 200, r_adm.text
        cls.admin_token = r_adm.json()["token"]
        cls.admin_headers = {"Authorization": f"Bearer {cls.admin_token}"}
        cls.client.cookies.clear()

        cls.client.post(
            "/api/auth/usuarios",
            headers=cls.admin_headers,
            json={
                "username": "asesor.575",
                "nombre_completo": "Luis Quispe",
                "password": "ClaveAsesor575!",
                "rol": "ASESOR",
                "ubi_scope": "CENTRO",
                "cod_asesor": "575",
            },
        )
        r_ase = cls.client.post(
            "/api/auth/login",
            json={"username": "asesor.575", "password": "ClaveAsesor575!"},
        )
        assert r_ase.status_code == 200, r_ase.text
        cls.asesor_token = r_ase.json()["token"]
        cls.asesor_headers = {"Authorization": f"Bearer {cls.asesor_token}"}
        cls.client.cookies.clear()

    @classmethod
    def tearDownClass(cls):
        cls.client_ctx.__exit__(None, None, None)

    def test_00_auditoria_estatica_simbolos_globales(self):
        """Verifica con symtable que ningun archivo .py en app_embudo referencie simbolos globales no importados."""
        import builtins
        from pathlib import Path
        import symtable

        builtin_names = set(dir(builtins)) | {"__file__", "__name__", "__package__", "__doc__"}
        faltantes_por_archivo = {}

        for p in sorted(Path("app_embudo").rglob("*.py")):
            st = symtable.symtable(p.read_text(encoding="utf-8"), str(p), "exec")
            missing = set()

            def walk_st(tbl):
                for sym in tbl.get_symbols():
                    if sym.is_global() and sym.is_referenced():
                        name = sym.get_name()
                        if name in builtin_names:
                            continue
                        try:
                            top_sym = st.lookup(name)
                            if not (top_sym.is_assigned() or top_sym.is_imported()):
                                missing.add((tbl.get_name(), name))
                        except KeyError:
                            missing.add((tbl.get_name(), name))
                for child in tbl.get_children():
                    walk_st(child)

            walk_st(st)
            if missing:
                faltantes_por_archivo[str(p)] = sorted(missing)

        self.assertEqual(faltantes_por_archivo, {}, f"Simbolos globales no definidos detectados: {faltantes_por_archivo}")

    def test_01_reglas_negocio_exclusiones(self):
        df_cli = pd.DataFrame([
            {"Cliente_Nombre": "TRACTO CAMIONES USA", "Cliente_RUC": "20293774308", "Cod_Asesor_Norm": "001", "Mes": "2026-10"},
            {"Cliente_Nombre": "CLIENTE EXTERNO SAC", "Cliente_RUC": "20555555555", "Cod_Asesor_Norm": "575", "Mes": "2026-10"},
        ])
        reglas_c = [{
            "patron_cliente": "TRACTO CAMIONES",
            "tipo_match": "CONTIENE",
            "cod_asesor_scope": "001",
            "periodo_desde": "2026-10",
            "periodo_hasta": "2026-10",
            "activo": 1,
        }]
        filtrado_c, n_exc_c = aplicar_exclusion_clientes(df_cli, reglas_c)
        self.assertEqual(n_exc_c, 1)
        self.assertEqual(len(filtrado_c), 1)
        self.assertEqual(filtrado_c.iloc[0]["Cliente_Nombre"], "CLIENTE EXTERNO SAC")

        df_prod = pd.DataFrame([
            {"Codigo_Repuesto": "PAN-01", "Descripcion_Repuesto": "PANETON CORPORATIVO"},
            {"Codigo_Repuesto": "FLT-01", "Descripcion_Repuesto": "FILTRO DE AIRE"},
        ])
        reglas_p = [{
            "patron_producto": "PANETON",
            "tipo_match": "DESCRIPCION",
            "excluir_de_embudo": 1,
            "activo": 1,
        }]
        filtrado_p, n_exc_p = aplicar_exclusion_productos(df_prod, reglas_p)
        self.assertEqual(n_exc_p, 1)
        self.assertEqual(len(filtrado_p), 1)

    def test_02_backup_atomico_sqlite_wal(self):
        bak_path = os.path.join(settings.backup_dir, "atomic_test_backup.db")
        self.assertTrue(atomic_sqlite_backup(settings.db_config, bak_path))
        with sqlite3.connect(bak_path) as conn:
            total_u = conn.execute("SELECT COUNT(*) FROM usuarios_sistema").fetchone()[0]
            self.assertGreaterEqual(total_u, 2)

    def test_03_seguridad_rbac_cookies_y_ratelimit(self):
        # Bloqueo sin sesion
        self.assertEqual(self.client.get("/api/admin/metas").status_code, 401)

        # Autenticacion por Cookie HttpOnly pura
        r_login = self.client.post(
            "/api/auth/login",
            json={"username": "edson.admin", "password": "AdminUnitTest2026!"},
        )
        self.assertIn(settings.cookie_name, r_login.cookies)
        r_me = self.client.get("/api/auth/me")
        self.assertEqual(r_me.status_code, 200)
        self.assertEqual(r_me.json()["user"]["username"], "edson.admin")
        self.client.cookies.clear()

        # Bloqueo estricto de ASESOR en rutas administrativas y de exportacion/sync
        self.assertEqual(
            self.client.post("/api/admin/metas", headers=self.asesor_headers, json={"periodo": "2026-12", "cod_asesor": "575", "asesor": "X"}).status_code,
            403,
        )
        self.assertEqual(self.client.delete("/api/admin/metas/1", headers=self.asesor_headers).status_code, 403)
        self.assertEqual(self.client.post("/api/sync", headers=self.asesor_headers, json={}).status_code, 403)
        self.assertEqual(self.client.post("/api/exportar_excel_modulo", headers=self.asesor_headers, json={}).status_code, 403)
        self.assertEqual(self.client.post("/api/exportar_rentabilidad_xlsx", headers=self.asesor_headers, json={}).status_code, 403)

        # Coexistencia BasicAuth + Bearer
        settings.dash_user = "u_perimetro"
        settings.dash_pwd = "p_perimetro"
        try:
            self.assertEqual(self.client.get("/").status_code, 401)
            self.assertEqual(self.client.get("/api/auth/me", headers=self.admin_headers).status_code, 200)
        finally:
            settings.dash_user = ""
            settings.dash_pwd = ""

        # Rate limit contra fuerza bruta
        ip_hdr = {"X-Forwarded-For": "198.51.100.77"}
        for _ in range(8):
            self.assertEqual(
                self.client.post("/api/auth/login", headers=ip_hdr, json={"username": "edson.admin", "password": "bad"}).status_code,
                401,
            )
        self.assertEqual(
            self.client.post("/api/auth/login", headers=ip_hdr, json={"username": "edson.admin", "password": "bad"}).status_code,
            429,
        )

    def test_04_aislamiento_dominios_y_ocultamiento_costos(self):
        # ADMIN ve costos completos
        r_adm_det = self.client.get(
            "/api/detalle?periodo=2026_11&tipo=cotizacion&nro=COT-11-01",
            headers=self.admin_headers,
        )
        self.assertEqual(r_adm_det.status_code, 200)
        self.assertEqual(r_adm_det.json()["resumen"]["costo_total_usd"], 120.0)
        self.assertIn("Costo_Ref_Unit_USD", r_adm_det.json()["items"][0])

        # ASESOR ve su documento y margen, pero costos quedan ocultos automaticamente
        r_ase_det = self.client.get(
            "/api/detalle?periodo=2026_11&tipo=cotizacion&nro=COT-11-01",
            headers=self.asesor_headers,
        )
        self.assertEqual(r_ase_det.status_code, 200)
        self.assertIsNone(r_ase_det.json()["resumen"]["costo_total_usd"])
        self.assertNotIn("Costo_Ref_Unit_USD", r_ase_det.json()["items"][0])
        self.assertEqual(r_ase_det.json()["resumen"]["margen_ponderado_pct"], 40.0)

        # ASESOR 575 no puede consultar pedido de asesor 042 (NORTE)
        self.assertEqual(
            self.client.get("/api/detalle?periodo=2026_11&tipo=pedido&nro=PED-11-02", headers=self.asesor_headers).status_code,
            403,
        )

        # Alcance automatico de cartera de clientes por Cod_Asesor_Norm
        r_cli = self.client.get("/api/clientes_analytics?periodo=2026_11", headers=self.asesor_headers)
        self.assertEqual(r_cli.status_code, 200)
        matriz = r_cli.json()["matriz_clientes"]
        self.assertEqual(len(matriz), 1)
        self.assertEqual(matriz[0]["cliente"], "TRANSPORTES NORTE SUR SAC")

    def test_05_motor_analitico_vistas_y_month_cache_granular(self):
        res_eng = ensure_analytical_indexes_and_views(settings.db_cache, force=True)
        self.assertTrue(res_eng["ok"])

        pack_h1 = cargar_periodo_en_memoria("HISTORICO")
        self.assertEqual(len(pack_h1["df_ped"]), 3)
        oct_df_id = id(MONTH_CACHE["2026_10"]["df_ped"])

        # Modificar solo 2026_11 en SQLite WAL y comprobar que 2026_10 permanece intacto en RAM
        time.sleep(0.02)
        with sqlite3.connect(settings.db_cache) as conn:
            extra = pd.read_sql_query("SELECT * FROM pedidos_2026_11 LIMIT 1", conn)
            extra["Nro_Pedido"] = "PED-11-99"
            extra["Fecha_Pedido"] = "2026-11-28 17:00:00"
            extra.to_sql("pedidos_2026_11", conn, if_exists="append", index=False)

        pack_h2 = cargar_periodo_en_memoria("HISTORICO")
        self.assertEqual(len(pack_h2["df_ped"]), 4)
        self.assertEqual(id(MONTH_CACHE["2026_10"]["df_ped"]), oct_df_id)

        # Verificar sync_tracker
        v0 = get_sync_version()
        update_worker_heartbeat(pid=12345)
        rid, t0 = start_sync_run("embudo_mes", "2026_11", trigger_source="worker")
        finish_sync_run(rid, t0, status="SUCCESS", details="Pedidos: 4", bump_version=True, job_type="embudo_mes")
        self.assertEqual(get_sync_version(), v0 + 1)

    def test_06_frontend_hashes_telemetria_y_logs_rotativos(self):
        r_root = self.client.get("/")
        self.assertEqual(r_root.status_code, 200)
        self.assertIn("x-request-id", r_root.headers)
        self.assertIn("x-process-time-ms", r_root.headers)

        assets = re.findall(r'(?:src|href)="(/static/[^"]+)"', r_root.text)
        self.assertGreaterEqual(len(assets), 25)
        for u in assets:
            self.assertRegex(u, r"\?v=[0-9a-f]{10}$")
            ra = self.client.get(u)
            self.assertEqual(ra.status_code, 200)
            self.assertIn("immutable", ra.headers.get("cache-control", ""))

        # Verificar escritura y consulta administrativa de logs rotativos (web y worker)
        log_event("worker", "Ciclo de prueba unitaria completado", event="test.worker_ping")
        r_logs_web = self.client.get("/api/admin/logs?channel=web&limit=20", headers=self.admin_headers)
        self.assertEqual(r_logs_web.status_code, 200)
        self.assertGreaterEqual(r_logs_web.json()["count"], 1)

        r_logs_wk = self.client.get("/api/admin/logs?channel=worker&q=test.worker_ping", headers=self.admin_headers)
        self.assertEqual(r_logs_wk.status_code, 200)
        self.assertEqual(r_logs_wk.json()["count"], 1)

        # ASESOR no puede leer logs del sistema
        self.assertEqual(self.client.get("/api/admin/logs", headers=self.asesor_headers).status_code, 403)

        # Deep healthcheck sin tocar ERP live (check_erp=0)
        r_deep = self.client.get("/api/health/deep?check_erp=0", headers=self.admin_headers)
        self.assertEqual(r_deep.status_code, 200)
        self.assertTrue(r_deep.json()["data_engine"]["ok"])

    def test_07_duckdb_alertas_proactivas_y_resumen_historico(self):
        # Alertas proactivas con DuckDB
        r_al_adm = self.client.get("/api/alertas-proactivas?periodo=2026_11", headers=self.admin_headers)
        self.assertEqual(r_al_adm.status_code, 200)
        self.assertTrue(r_al_adm.json()["engine"].startswith("duckdb-"))

        # Resumen historico vectorizado con DuckDB respetando aislamiento RBAC
        r_duck_adm = self.client.get("/api/analytics/duckdb-resumen?top_n=10", headers=self.admin_headers)
        self.assertEqual(r_duck_adm.status_code, 200)
        adm_clis = {c["cliente"] for c in r_duck_adm.json()["top_clientes"]}
        self.assertIn("AGRO TRUJILLO SAA", adm_clis)
        self.assertIn("TRANSPORTES NORTE SUR SAC", adm_clis)

        r_duck_ase = self.client.get("/api/analytics/duckdb-resumen?top_n=10", headers=self.asesor_headers)
        self.assertEqual(r_duck_ase.status_code, 200)
        ase_clis = {c["cliente"] for c in r_duck_ase.json()["top_clientes"]}
        self.assertIn("TRANSPORTES NORTE SUR SAC", ase_clis)
        self.assertNotIn("AGRO TRUJILLO SAA", ase_clis)

    def test_08_exportar_cotizaciones_xlsx_mes_e_historico(self):
        import io
        import openpyxl

        # 1. Mes especifico (2026_10): debe exportar COT-10-01 y NO COT-11-01
        r_oct = self.client.get("/api/exportar_cotizaciones_xlsx?periodo=2026_10", headers=self.admin_headers)
        self.assertEqual(r_oct.status_code, 200)
        self.assertIn("Cotizaciones_2026_10_", r_oct.headers.get("content-disposition", ""))
        wb_oct = openpyxl.load_workbook(io.BytesIO(r_oct.content))
        self.assertIn("Resumen_Cotizaciones", wb_oct.sheetnames)
        self.assertIn("Detalle_Items_Cotizados", wb_oct.sheetnames)
        self.assertIn("Resumen_Mensual", wb_oct.sheetnames)
        ws_oct = wb_oct["Resumen_Cotizaciones"]
        hdrs_adm = [ws_oct.cell(4, c).value for c in range(1, ws_oct.max_column + 1)]
        self.assertIn("Costo Est. USD", hdrs_adm)
        self.assertIn("Margen Est. %", hdrs_adm)
        nros_oct = {str(ws_oct.cell(r, 1).value) for r in range(5, ws_oct.max_row + 1) if ws_oct.cell(r, 1).value}
        self.assertIn("COT-10-01", nros_oct)
        self.assertNotIn("COT-11-01", nros_oct)

        # 2. Formato con guion (2026-10)
        r_oct_g = self.client.get("/api/exportar_cotizaciones_xlsx?periodo=2026-10", headers=self.admin_headers)
        self.assertEqual(r_oct_g.status_code, 200)
        wb_oct_g = openpyxl.load_workbook(io.BytesIO(r_oct_g.content))
        nros_oct_g = {str(wb_oct_g["Resumen_Cotizaciones"].cell(r, 1).value) for r in range(5, wb_oct_g["Resumen_Cotizaciones"].max_row + 1) if wb_oct_g["Resumen_Cotizaciones"].cell(r, 1).value}
        self.assertEqual(nros_oct_g, {"COT-10-01"})

        # 3. Todo el anio 2026 (ANIO_2026) y HISTORICO: ambos meses presentes + Resumen_Mensual
        for per_multi in ("ANIO_2026", "HISTORICO"):
            r_mult = self.client.get(f"/api/exportar_cotizaciones_xlsx?periodo={per_multi}", headers=self.admin_headers)
            self.assertEqual(r_mult.status_code, 200)
            wb_m = openpyxl.load_workbook(io.BytesIO(r_mult.content))
            ws_c = wb_m["Resumen_Cotizaciones"]
            nros_m = {str(ws_c.cell(r, 1).value) for r in range(5, ws_c.max_row + 1) if ws_c.cell(r, 1).value}
            self.assertIn("COT-10-01", nros_m)
            self.assertIn("COT-11-01", nros_m)
            ws_r = wb_m["Resumen_Mensual"]
            meses_r = {str(ws_r.cell(r, 1).value) for r in range(5, ws_r.max_row + 1) if ws_r.cell(r, 1).value}
            self.assertIn("2026-10", meses_r)
            self.assertIn("2026-11", meses_r)

        # 4. JEFE_ZONA (exportar=True, ver_costos=False): debe ocultar costo/margen y aceptar periodo=2026
        self.client.post(
            "/api/auth/usuarios",
            headers=self.admin_headers,
            json={
                "username": "jefe.centro.test",
                "nombre_completo": "Jefe Centro Test",
                "password": "ClaveJefe2026!",
                "rol": "JEFE_ZONA",
                "ubi_scope": "CENTRO",
                "cod_asesor": "",
            },
        )
        r_jefe_tok = self.client.post(
            "/api/auth/login",
            json={"username": "jefe.centro.test", "password": "ClaveJefe2026!"},
        )
        self.assertEqual(r_jefe_tok.status_code, 200)
        jefe_headers = {"Authorization": f"Bearer {r_jefe_tok.json()['token']}"}
        self.client.cookies.clear()

        r_jefe_xl = self.client.get("/api/exportar_cotizaciones_xlsx?periodo=2026", headers=jefe_headers)
        self.assertEqual(r_jefe_xl.status_code, 200)
        wb_j = openpyxl.load_workbook(io.BytesIO(r_jefe_xl.content))
        ws_j = wb_j["Resumen_Cotizaciones"]
        hdrs_j = [ws_j.cell(4, c).value for c in range(1, ws_j.max_column + 1)]
        self.assertNotIn("Costo Est. USD", hdrs_j)
        self.assertNotIn("Margen Est. %", hdrs_j)
        ws_jd = wb_j["Detalle_Items_Cotizados"]
        hdrs_jd = [ws_jd.cell(4, c).value for c in range(1, ws_jd.max_column + 1)]
        self.assertNotIn("Costo Unit. USD", hdrs_jd)
        self.assertNotIn("Margen %", hdrs_jd)

        # 5. ASESOR (exportar=False) recibe 403
        r_ase_xl = self.client.get("/api/exportar_cotizaciones_xlsx?periodo=2026_11", headers=self.asesor_headers)
        self.assertEqual(r_ase_xl.status_code, 403)

    def test_09_exportar_pedidos_diseno_corporativo_y_filtros_modulos(self):
        import io
        import openpyxl

        # 1. Pedidos mes especifico (2026_10) vs ANIO_2026 completo
        r_p10 = self.client.get("/api/exportar_pedidos_xlsx?periodo=2026_10", headers=self.admin_headers)
        self.assertEqual(r_p10.status_code, 200)
        wb_p10 = openpyxl.load_workbook(io.BytesIO(r_p10.content))
        ws_p10 = wb_p10["Pedidos"]
        self.assertIn("TRACTO CAMIONES USA", str(ws_p10.cell(1, 1).value or ""))
        self.assertIn("RESUMEN EJECUTIVO", str(ws_p10.cell(3, 1).value or ""))
        nros_p10 = {str(ws_p10.cell(r, 1).value) for r in range(5, ws_p10.max_row + 1) if ws_p10.cell(r, 1).value}
        self.assertEqual(nros_p10, {"PED-10-01"})

        r_p26 = self.client.get("/api/exportar_pedidos_xlsx?periodo=ANIO_2026", headers=self.admin_headers)
        self.assertEqual(r_p26.status_code, 200)
        wb_p26 = openpyxl.load_workbook(io.BytesIO(r_p26.content))
        nros_p26 = {str(wb_p26["Pedidos"].cell(r, 1).value) for r in range(5, wb_p26["Pedidos"].max_row + 1) if wb_p26["Pedidos"].cell(r, 1).value}
        self.assertTrue({"PED-10-01", "PED-11-01", "PED-11-02"}.issubset(nros_p26))

        # Filtro sede/zona en Pedidos: solo Trujillo (PED-11-02)
        r_p_truj = self.client.get("/api/exportar_pedidos_xlsx?periodo=ANIO_2026&zona=Trujillo", headers=self.admin_headers)
        self.assertEqual(r_p_truj.status_code, 200)
        wb_pt = openpyxl.load_workbook(io.BytesIO(r_p_truj.content))
        nros_pt = {str(wb_pt["Pedidos"].cell(r, 1).value) for r in range(5, wb_pt["Pedidos"].max_row + 1) if wb_pt["Pedidos"].cell(r, 1).value}
        self.assertEqual(nros_pt, {"PED-11-02"})

        # 2. Motor generico exportar_excel_modulo: diseno corporativo, preservacion de ceros, USD/PEN/% y totales
        r_mod = self.client.post(
            "/api/exportar_excel_modulo",
            headers=self.admin_headers,
            json={
                "titulo": "Listado de Comprobantes Electronicos",
                "subtitulo": "Empresa: Tracto USA   •   Rango: 2026-11-01 al 2026-11-30",
                "nombre_archivo": "Comprobantes_Test_2026_11",
                "hojas": [
                    {
                        "nombre": "Comprobantes",
                        "columnas": ["Cod Vend.", "RUC / DNI", "Cliente", "Estatus", "Venta USD", "Venta PEN", "Margen %"],
                        "filas": [
                            ["ZONA CENTRO (1 ASESOR)", "", "", "", "", "", ""],
                            ["042", "20100814162", "TRANSPORTES NORTE SUR SAC", "FACTURADO", "$1,250.50", "S/ 450.00", "38.5%"],
                            ["TOTAL GENERAL", "", "", "", "$1,250.50", "S/ 450.00", "38.5%"],
                        ],
                    }
                ],
            },
        )
        self.assertEqual(r_mod.status_code, 200)
        wb_mod = openpyxl.load_workbook(io.BytesIO(r_mod.content))
        ws_mod = wb_mod["Comprobantes"]
        self.assertIn("TRACTO CAMIONES USA", str(ws_mod.cell(1, 1).value or ""))
        self.assertIn("RESUMEN EJECUTIVO", str(ws_mod.cell(3, 1).value or ""))
        self.assertEqual(ws_mod.cell(6, 1).value, "042")  # Cero a la izquierda preservado
        self.assertEqual(ws_mod.cell(6, 2).value, "20100814162")  # RUC preservado como texto
        self.assertAlmostEqual(float(ws_mod.cell(6, 5).value), 1250.50, places=2)
        self.assertAlmostEqual(float(ws_mod.cell(6, 6).value), 450.00, places=2)

        # 3. Exportacion de Rentabilidad con bloque ejecutivo
        r_rent = self.client.post(
            "/api/exportar_rentabilidad_xlsx",
            headers=self.admin_headers,
            json={
                "periodo": "2026-11",
                "corte": "Mes completo",
                "zona_filtro": "CENTRO",
                "reglas_lbl": "ON",
                "filtros_extra": "Sede: Ate",
                "filas": [
                    {
                        "ubi": "CENTRO", "cod": "575", "asesor": "Luis Quispe",
                        "sede": "Ate", "es_oficina": False, "meta_mes": 50000,
                        "venta_neta": 55000, "costo_real": 32000, "meta_mg_pct": 42.9,
                    }
                ],
            },
        )
        self.assertEqual(r_rent.status_code, 200)
        wb_rent = openpyxl.load_workbook(io.BytesIO(r_rent.content))
        self.assertIn("TRACTO CAMIONES USA", str(wb_rent["Rentabilidad"].cell(1, 1).value or ""))
        self.assertIn("RESUMEN EJECUTIVO", str(wb_rent["Rentabilidad"].cell(3, 1).value or ""))

        # 4. Clientes Analytics respeta el nuevo filtro por sede/zona
        r_cli_z = self.client.get("/api/clientes_analytics?periodo=2026_11&zona=Trujillo", headers=self.admin_headers)
        self.assertEqual(r_cli_z.status_code, 200)
        clis_truj = {c["cliente"] for c in r_cli_z.json().get("matriz_clientes", [])}
        self.assertIn("AGRO TRUJILLO SAA", clis_truj)
        self.assertNotIn("TRANSPORTES NORTE SUR SAC", clis_truj)

    def test_10_cotizaciones_listado_paginado_y_rbac(self):
        # 1. Listado completo multi-mes (ANIO_2026) con paginacion y chips
        r_all = self.client.get("/api/cotizaciones_listado?periodo=ANIO_2026&page=1&page_size=50", headers=self.admin_headers)
        self.assertEqual(r_all.status_code, 200)
        body = r_all.json()
        self.assertTrue(body["ver_costos"])
        nros = {x["Nro_Cotizacion"] for x in body["items"]}
        self.assertIn("COT-10-01", nros)
        self.assertIn("COT-11-01", nros)
        self.assertGreaterEqual(body["conteos_chips"]["todas"], 2)
        self.assertIn("Costo_Est_USD", body["items"][0])

        # 2. Busqueda por texto (q) y filtro grupo_estatus
        r_q = self.client.get("/api/cotizaciones_listado?periodo=ANIO_2026&q=COT-10-01", headers=self.admin_headers)
        self.assertEqual(r_q.status_code, 200)
        self.assertEqual([x["Nro_Cotizacion"] for x in r_q.json()["items"]], ["COT-10-01"])

        r_fac = self.client.get("/api/cotizaciones_listado?periodo=ANIO_2026&grupo_estatus=facturadas", headers=self.admin_headers)
        self.assertEqual(r_fac.status_code, 200)
        self.assertGreaterEqual(r_fac.json()["total_filtrado"], 1)

        # 3. ASESOR: puede listar sus propias cotizaciones pero sin ver costos/margen y con alcance restringido
        r_ase = self.client.get("/api/cotizaciones_listado?periodo=ANIO_2026", headers=self.asesor_headers)
        self.assertEqual(r_ase.status_code, 200)
        b_ase = r_ase.json()
        self.assertFalse(b_ase["ver_costos"])
        for it in b_ase["items"]:
            self.assertNotIn("Costo_Est_USD", it)
            self.assertNotIn("Margen_Pct", it)
            self.assertEqual(str(it.get("Cod_Asesor") or ""), "575")

    def test_11_modulo_almacen_exclusivo_rbac(self):
        import sqlite3
        from app_embudo.core.settings import settings

        # Poblar tabla velocimetro_oficial_detalle en la DB temporal del test
        con = sqlite3.connect(settings.db_cache)
        try:
            con.execute("""
                CREATE TABLE IF NOT EXISTS velocimetro_oficial_detalle (
                    anno INTEGER, mes INTEGER, fecha TEXT, comprobante TEXT,
                    id_vendedor TEXT, vendedor TEXT, sucursal TEXT, region_mayor TEXT,
                    cliente_nombre TEXT, cliente_ruc TEXT, codigo_repuesto TEXT, descripcion_repuesto TEXT,
                    venta_bruta_usd REAL, notas_credito_usd REAL, venta_neta_usd REAL, costo_usd REAL
                )
            """)
            con.executemany(
                """
                INSERT INTO velocimetro_oficial_detalle
                (anno, mes, fecha, comprobante, id_vendedor, vendedor, sucursal, region_mayor,
                 cliente_nombre, cliente_ruc, codigo_repuesto, descripcion_repuesto,
                 venta_bruta_usd, notas_credito_usd, venta_neta_usd, costo_usd)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (2025, 11, "2025-11-10", "F001-1", "575", "Luis Quispe", "Ate", "CENTRO",
                     "TRANSPORTES NORTE SUR SAC", "20123456789", "SKU1", "FILTRO", 1000.0, 0.0, 1000.0, 600.0),
                    (2026, 11, "2026-11-10", "F001-2", "575", "Luis Quispe", "Ate", "CENTRO",
                     "TRANSPORTES NORTE SUR SAC", "20123456789", "SKU1", "FILTRO", 1500.0, 0.0, 1500.0, 900.0),
                ],
            )
            con.commit()
        finally:
            con.close()

        # 1. Crear usuario con rol ALMACEN
        r_crt = self.client.post(
            "/api/auth/usuarios",
            headers=self.admin_headers,
            json={
                "username": "almacen.test",
                "nombre_completo": "Usuario Almacen Test",
                "password": "ClaveAlmacen2026!",
                "rol": "ALMACEN",
                "ubi_scope": "TODAS",
                "cod_asesor": "1112",
            },
        )
        self.assertIn(r_crt.status_code, (200, 201))
        r_tok = self.client.post(
            "/api/auth/login",
            json={"username": "almacen.test", "password": "ClaveAlmacen2026!"},
        )
        self.assertEqual(r_tok.status_code, 200)
        alm_user = r_tok.json()["user"]
        self.assertEqual(alm_user["rol"], "ALMACEN")
        self.assertEqual(alm_user["permisos"]["vistas"], ["almacen"])
        self.assertFalse(alm_user["permisos"]["ver_costos"])
        self.assertFalse(alm_user["permisos"]["ver_margen"])
        alm_headers = {"Authorization": f"Bearer {r_tok.json()['token']}"}
        self.client.cookies.clear()

        # 2. ALMACEN y ADMIN_MAESTRO pueden acceder al evolutivo sin costos/margenes
        for hdrs in (alm_headers, self.admin_headers):
            r_ev = self.client.get("/api/almacen/evolutivo", headers=hdrs)
            self.assertEqual(r_ev.status_code, 200)
            body = r_ev.json()
            self.assertTrue(body["ok"])
            self.assertNotIn("mg_2026_pct", body["kpis"])
            self.assertNotIn("utilidad_2026_usd", body["kpis"])
            self.assertIn("resumen_sedes", body)
            self.assertIn("ranking_vendedores", body)
            self.assertIn("matriz_zonas_2026", body)
            self.assertGreater(body["kpis"]["venta_2026_usd"], 0, f"BODY={body}")
            self.assertEqual(len(body["matriz_zonas_2026"]["total_general"]["meses"]), 12)
            self.assertEqual(body["matriz_zonas_2026"]["zonas"][0]["zona"], "CENTRO")

        r_det_a = self.client.get("/api/almacen/evolutivo/asesor/575", headers=alm_headers)
        self.assertEqual(r_det_a.status_code, 200)
        self.assertTrue(r_det_a.json()["ok"])

        r_det_s = self.client.get("/api/almacen/evolutivo/sede?sede=Ate", headers=alm_headers)
        self.assertEqual(r_det_s.status_code, 200)
        self.assertTrue(r_det_s.json()["ok"])

        # 3. Facturacion a nivel Factura e Items en USD (Cero costos/margenes)
        import io
        import openpyxl

        r_fac = self.client.get("/api/almacen/facturas?fecha_desde=2026-11-01&fecha_hasta=2026-11-30", headers=alm_headers)
        self.assertEqual(r_fac.status_code, 200)
        bfac = r_fac.json()
        self.assertTrue(bfac["ok"])
        self.assertEqual(bfac["kpis"]["total_comprobantes"], 1)
        self.assertAlmostEqual(bfac["kpis"]["valor_venta_usd"], 1500.0, places=2)
        self.assertGreater(bfac["kpis"]["total_con_igv_usd"], 1500.0)
        for k_item in bfac["items"][0].keys():
            self.assertNotIn("costo", k_item.lower())
            self.assertNotIn("margen", k_item.lower())

        r_fdet = self.client.get("/api/almacen/facturas/detalle/F001-2", headers=alm_headers)
        self.assertEqual(r_fdet.status_code, 200)
        bdet = r_fdet.json()
        self.assertTrue(bdet["ok"])
        self.assertEqual(len(bdet["items"]), 1)
        self.assertAlmostEqual(bdet["items"][0]["valor_venta_usd"], 1500.0, places=2)
        for k_it in bdet["items"][0].keys():
            self.assertNotIn("costo", k_it.lower())
            self.assertNotIn("margen", k_it.lower())

        r_fxls = self.client.get("/api/almacen/facturas/exportar-xlsx?fecha_desde=2026-11-01&fecha_hasta=2026-11-30", headers=alm_headers)
        self.assertEqual(r_fxls.status_code, 200)
        wb_fx = openpyxl.load_workbook(io.BytesIO(r_fxls.content))
        self.assertIn("Facturas_USD", wb_fx.sheetnames)
        self.assertIn("Detalle_Items_USD", wb_fx.sheetnames)
        for sh_n in ("Facturas_USD", "Detalle_Items_USD"):
            ws_x = wb_fx[sh_n]
            hdrs_x = [str(ws_x.cell(4, c).value or "").lower() for c in range(1, ws_x.max_column + 1)]
            self.assertFalse(any("costo" in h or "margen" in h for h in hdrs_x))

        # 4. Otros roles (ASESOR) NO pueden acceder al modulo de Almacen ni Facturas Almacen
        r_forb = self.client.get("/api/almacen/evolutivo", headers=self.asesor_headers)
        self.assertEqual(r_forb.status_code, 403)
        self.assertEqual(self.client.get("/api/almacen/facturas", headers=self.asesor_headers).status_code, 403)
        self.assertEqual(self.client.get("/api/almacen/facturas/detalle/F001-2", headers=self.asesor_headers).status_code, 403)

    def test_12_corte_acumulado_sin_hoy_conserva_meta_mensual(self):
        with sqlite3.connect(settings.db_cache) as conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS velocimetro_oficial (
                    anno INTEGER, mes INTEGER, id_vendedor TEXT,
                    venta_bruta_usd REAL, notas_credito_usd REAL, venta_neta_usd REAL,
                    costo_usd REAL, margen_pct REAL, cuota_usd REAL, actualizado_en TEXT
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS velocimetro_oficial_detalle (
                    anno INTEGER, mes INTEGER, fecha TEXT, id_vendedor TEXT,
                    comprobante TEXT, cliente_nombre TEXT, cliente_ruc TEXT,
                    codigo_repuesto TEXT, descripcion_repuesto TEXT,
                    venta_bruta_usd REAL, notas_credito_usd REAL, venta_neta_usd REAL,
                    costo_maestro_usd REAL, actualizado_en TEXT
                )"""
            )
            cols_det = {r[1] for r in conn.execute("PRAGMA table_info(velocimetro_oficial_detalle)").fetchall()}
            if "costo_maestro_usd" not in cols_det:
                conn.execute("ALTER TABLE velocimetro_oficial_detalle ADD COLUMN costo_maestro_usd REAL DEFAULT 0")
            if "actualizado_en" not in cols_det:
                conn.execute("ALTER TABLE velocimetro_oficial_detalle ADD COLUMN actualizado_en TEXT DEFAULT ''")
            conn.execute("DELETE FROM velocimetro_oficial WHERE anno = 2026 AND mes = 11")
            conn.execute("DELETE FROM velocimetro_oficial_detalle WHERE anno = 2026 AND mes = 11")
            conn.execute(
                """INSERT INTO velocimetro_oficial
                   (anno, mes, id_vendedor, venta_bruta_usd, notas_credito_usd, venta_neta_usd,
                    costo_usd, margen_pct, cuota_usd, actualizado_en)
                   VALUES (2026, 11, '575', 350.0, 0.0, 350.0, 180.0, 48.57, 93000.0, '2026-11-11 18:00:00')"""
            )
            conn.execute(
                """INSERT INTO velocimetro_oficial
                   (anno, mes, id_vendedor, venta_bruta_usd, notas_credito_usd, venta_neta_usd,
                    costo_usd, margen_pct, cuota_usd, actualizado_en)
                   VALUES (2026, 11, '042', 400.0, 0.0, 400.0, 200.0, 50.0, 62000.0, '2026-11-11 18:00:00')"""
            )
            conn.executemany(
                """INSERT INTO velocimetro_oficial_detalle
                   (anno, mes, fecha, id_vendedor, comprobante, cliente_nombre, cliente_ruc,
                    codigo_repuesto, descripcion_repuesto, venta_bruta_usd, notas_credito_usd,
                    venta_neta_usd, costo_maestro_usd, actualizado_en)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (2026, 11, "2026-11-10", "575", "FF03-1001", "TRANSPORTES NORTE SUR SAC", "20123456789", "LF9009", "FILTRO ACEITE", 200.0, 0.0, 200.0, 100.0, "2026-11-10 11:00:00"),
                    (2026, 11, "2026-11-11", "575", "FF03-1002", "TRANSPORTES NORTE SUR SAC", "20123456789", "FS19765", "SEPARADOR AGUA", 150.0, 0.0, 150.0, 80.0, "2026-11-11 15:00:00"),
                    (2026, 11, "2026-11-11", "042", "FF05-2001", "AGRO TRUJILLO SAA", "20987654321", "AF25557", "FILTRO AIRE", 400.0, 0.0, 400.0, 200.0, "2026-11-11 16:00:00"),
                ],
            )
            conn.commit()

        clear_resp_cache()

        # 1. Mes completo en vivo (incluye el dia 2026-11-11)
        r_full = self.client.get("/api/dashboard?periodo=2026_11", headers=self.admin_headers)
        self.assertEqual(r_full.status_code, 200)
        b_full = r_full.json()
        self.assertEqual(b_full["corte_hasta_activo"], "")
        neto_full = float(b_full["kpis"]["monto_neto_post_nc_usd"])
        self.assertGreaterEqual(neto_full, 600.0)
        ase_575_full = next(x for x in b_full["resumen_asesores"] if x["Cod_Asesor_Norm"] == "575")
        self.assertAlmostEqual(ase_575_full["Oficial_Venta_Neta_USD"], 350.0, places=2)
        self.assertAlmostEqual(ase_575_full["Oficial_Cuota_USD"], 93000.0, places=2)
        meta_mes_full = float(ase_575_full["Meta_Mes_USD"])

        # 2. Corte acumulado hasta 2026-11-10 (excluye ventas del 2026-11-11 pero CONSERVA 100% Meta Mes)
        r_corte = self.client.get("/api/dashboard?periodo=2026_11&corte_hasta=2026-11-10", headers=self.admin_headers)
        self.assertEqual(r_corte.status_code, 200)
        b_corte = r_corte.json()
        self.assertEqual(b_corte["corte_hasta_activo"], "2026-11-10")
        self.assertEqual(b_corte["metas_fecha_corte"], "2026-11-10")
        self.assertAlmostEqual(b_corte["meta_factor_tot"], 1.0, places=4)
        self.assertAlmostEqual(b_corte["kpis"]["monto_neto_post_nc_usd"], 200.0, places=2)
        self.assertLess(float(b_corte["kpis"]["monto_neto_post_nc_usd"]), neto_full)

        ase_575_corte = next(x for x in b_corte["resumen_asesores"] if x["Cod_Asesor_Norm"] == "575")
        self.assertAlmostEqual(ase_575_corte["Oficial_Venta_Neta_USD"], 200.0, places=2)
        self.assertAlmostEqual(ase_575_corte["Oficial_Cuota_USD"], 93000.0, places=2)
        self.assertAlmostEqual(float(ase_575_corte["Meta_Mes_USD"]), meta_mes_full, places=2)
        self.assertLess(float(ase_575_corte["Meta_Esperada_USD"]), float(ase_575_corte["Meta_Mes_USD"]))

        ase_042_corte = next(x for x in b_corte["resumen_asesores"] if x["Cod_Asesor_Norm"] == "042")
        self.assertAlmostEqual(ase_042_corte["Oficial_Venta_Neta_USD"], 0.0, places=2)
        self.assertAlmostEqual(ase_042_corte["Oficial_Cuota_USD"], 62000.0, places=2)

        # 3. Filtro de subrango tradicional (dia=2026-11-01..2026-11-10) sigue prorrateando la meta del subperiodo
        r_rango = self.client.get("/api/dashboard?periodo=2026_11&dia=2026-11-01..2026-11-10", headers=self.admin_headers)
        self.assertEqual(r_rango.status_code, 200)
        b_rango = r_rango.json()
        self.assertLess(b_rango["meta_factor_tot"], 0.60)
        ase_575_rango = next(x for x in b_rango["resumen_asesores"] if x["Cod_Asesor_Norm"] == "575")
        self.assertLess(float(ase_575_rango["Oficial_Cuota_USD"]), 50000.0)

    def test_13_historico_evolucion_diaria_formato_dia_semana_y_excel(self):
        import io
        import openpyxl

        # 1. Admin consulta Pulso Diario de Noviembre 2026 (2026-11-01 fue Domingo -> dom-01, 2026-11-10 Martes -> mar-10)
        r_hd = self.client.get("/api/historico/evolucion-diaria?periodo=2026-11", headers=self.admin_headers)
        self.assertEqual(r_hd.status_code, 200)
        b_hd = r_hd.json()
        self.assertTrue(b_hd["ok"])
        self.assertEqual(b_hd["periodo"], "2026-11")
        self.assertTrue(b_hd["ver_margen"])
        self.assertEqual(len(b_hd["dias_serie"]), 30)
        self.assertEqual(b_hd["dias_serie"][0]["dia_label"], "dom-01")
        self.assertEqual(b_hd["dias_serie"][1]["dia_label"], "lun-02")
        self.assertEqual(b_hd["dias_serie"][9]["dia_label"], "mar-10")
        self.assertGreater(float(b_hd["kpis"]["venta_acum_usd"]), 0.0)
        self.assertIn("margen_acum_pct", b_hd["kpis"])
        self.assertEqual(len(b_hd["adn_semana"]), 7)
        self.assertEqual(len(b_hd["matriz_diaria"]["columnas_dias"]), 30)

        # 2. Asesor (sin permiso ver_costos) NO recibe columnas de costo ni utilidad en USD
        r_ase = self.client.get("/api/historico/evolucion-diaria?periodo=2026-11", headers=self.asesor_headers)
        self.assertEqual(r_ase.status_code, 200)
        b_ase = r_ase.json()
        self.assertFalse(b_ase["ver_costos"])
        self.assertNotIn("costo_acum_usd", b_ase["kpis"])
        self.assertNotIn("utilidad_acum_usd", b_ase["kpis"])
        self.assertNotIn("costo_usd", b_ase["dias_serie"][0])
        self.assertNotIn("utilidad_usd", b_ase["dias_serie"][0])

        # 3. Exportacion Excel corporativa con hojas Cronologia_Diaria y Matriz_Diaria_Asesores
        r_xls = self.client.get("/api/historico/evolucion-diaria/exportar-xlsx?periodo=2026-11", headers=self.admin_headers)
        self.assertEqual(r_xls.status_code, 200)
        wb = openpyxl.load_workbook(io.BytesIO(r_xls.content))
        self.assertIn("Cronologia_Diaria", wb.sheetnames)
        self.assertIn("Matriz_Diaria_Asesores", wb.sheetnames)
        ws_c = wb["Cronologia_Diaria"]
        self.assertIn("TRACTO CAMIONES USA", str(ws_c.cell(1, 1).value or ""))
        self.assertIn("TRACTO PULSO", str(ws_c.cell(1, 1).value or ""))
        self.assertEqual(str(ws_c.cell(5, 1).value or ""), "dom-01")

    def test_14_cotizaciones_conciliacion_items_parcial_quitado_y_agregado(self):
        import pandas as pd
        from app_embudo.domains.exportaciones.router import _conciliar_items_cotizaciones

        # Cotizacion COT-999 con 3 items originales:
        # - SKU-A: 4 cotizados -> 4 facturados ($400) => VENDIDO TOTAL
        # - SKU-B: 5 cotizados -> 2 facturados ($200) => FACTURADO PARCIAL (3 no vendidos = $300)
        # - SKU-C: 1 cotizado  -> 0 en pedido/factura => QUITADO / NO VENDIDO ($150 no vendido)
        # + SKU-NUEVO: agregado directamente en el pedido/factura (2 und = $80) => AGREGADO EN FACTURA
        df_cot_mock = pd.DataFrame([
            {
                "Nro_Cotizacion": "COT-999", "Fecha_Cotizacion": "2026-12-05 10:00",
                "Estado_Cotizacion": "FA", "Estatus_Embudo": "FACTURADO",
                "Cod_Asesor_Norm": "575", "Asesor_Cotizo": "Luis Quispe",
                "Zona_Asesor": "Ate", "Ubi_Asesor": "CENTRO",
                "Cotizador_Nombre": "Luis Quispe", "Usuario_Creador": "LQUISPE",
                "Cliente_RUC": "20123456789", "Cliente_Nombre": "CLIENTE PRUEBA SAC",
                "Codigo_Repuesto": "SKU-A", "Descripcion_Repuesto": "FILTRO ACEITE",
                "Marca": "FLEETGUARD", "Linea_Producto": "FILTROS", "Almacen": "ALM01",
                "Cantidad_Cotizada": 4, "Monto_Descuento_Cot_USD": 0.0, "Monto_Cotizado_Neto_USD": 400.0,
                "Costo_Ref_Unit_USD": 60.0, "Nro_Pedido_Ref": "PED-999", "Nro_Factura_Ref": "FF01-100",
            },
            {
                "Nro_Cotizacion": "COT-999", "Fecha_Cotizacion": "2026-12-05 10:00",
                "Estado_Cotizacion": "FA", "Estatus_Embudo": "FACTURADO",
                "Cod_Asesor_Norm": "575", "Asesor_Cotizo": "Luis Quispe",
                "Zona_Asesor": "Ate", "Ubi_Asesor": "CENTRO",
                "Cotizador_Nombre": "Luis Quispe", "Usuario_Creador": "LQUISPE",
                "Cliente_RUC": "20123456789", "Cliente_Nombre": "CLIENTE PRUEBA SAC",
                "Codigo_Repuesto": "SKU-B", "Descripcion_Repuesto": "PASTILLA FRENO",
                "Marca": "MERITOR", "Linea_Producto": "FRENOS", "Almacen": "ALM01",
                "Cantidad_Cotizada": 5, "Monto_Descuento_Cot_USD": 0.0, "Monto_Cotizado_Neto_USD": 500.0,
                "Costo_Ref_Unit_USD": 55.0, "Nro_Pedido_Ref": "PED-999", "Nro_Factura_Ref": "FF01-100",
            },
            {
                "Nro_Cotizacion": "COT-999", "Fecha_Cotizacion": "2026-12-05 10:00",
                "Estado_Cotizacion": "FA", "Estatus_Embudo": "FACTURADO",
                "Cod_Asesor_Norm": "575", "Asesor_Cotizo": "Luis Quispe",
                "Zona_Asesor": "Ate", "Ubi_Asesor": "CENTRO",
                "Cotizador_Nombre": "Luis Quispe", "Usuario_Creador": "LQUISPE",
                "Cliente_RUC": "20123456789", "Cliente_Nombre": "CLIENTE PRUEBA SAC",
                "Codigo_Repuesto": "SKU-C", "Descripcion_Repuesto": "CORREA MOTOR",
                "Marca": "CUMMINS", "Linea_Producto": "MOTOR", "Almacen": "ALM01",
                "Cantidad_Cotizada": 1, "Monto_Descuento_Cot_USD": 0.0, "Monto_Cotizado_Neto_USD": 150.0,
                "Costo_Ref_Unit_USD": 90.0, "Nro_Pedido_Ref": "", "Nro_Factura_Ref": "",
            },
        ])
        df_ped_mock = pd.DataFrame([
            {
                "Nro_Pedido": "PED-999", "Estado_Pedido": "FA", "Nro_Cotizacion_Origen": "COT-999",
                "Codigo_Repuesto": "SKU-A", "Descripcion_Repuesto": "FILTRO ACEITE",
                "Marca": "FLEETGUARD", "Linea_Producto": "FILTROS", "Almacen": "ALM01",
                "Cantidad_Pedida": 4, "Monto_Pedido_Neto_USD": 400.0,
                "Cantidad_Facturada_Real": 4, "Monto_Facturado_Pedido_USD": 400.0,
                "Cantidad_NC_Real": 0, "Monto_NC_USD": 0.0, "Monto_Neto_Efectivo_USD": 400.0,
                "Costo_Ref_Unit_USD": 60.0, "Nro_Factura_Ref": "FF01-100", "Nro_NC_Ref": "",
            },
            {
                "Nro_Pedido": "PED-999", "Estado_Pedido": "FA", "Nro_Cotizacion_Origen": "COT-999",
                "Codigo_Repuesto": "SKU-B", "Descripcion_Repuesto": "PASTILLA FRENO",
                "Marca": "MERITOR", "Linea_Producto": "FRENOS", "Almacen": "ALM01",
                "Cantidad_Pedida": 2, "Monto_Pedido_Neto_USD": 200.0,
                "Cantidad_Facturada_Real": 2, "Monto_Facturado_Pedido_USD": 200.0,
                "Cantidad_NC_Real": 0, "Monto_NC_USD": 0.0, "Monto_Neto_Efectivo_USD": 200.0,
                "Costo_Ref_Unit_USD": 55.0, "Nro_Factura_Ref": "FF01-100", "Nro_NC_Ref": "",
            },
            {
                "Nro_Pedido": "PED-999", "Estado_Pedido": "FA", "Nro_Cotizacion_Origen": "COT-999",
                "Codigo_Repuesto": "SKU-NUEVO", "Descripcion_Repuesto": "ABRAZADERA EXTRA",
                "Marca": "DONALDSON", "Linea_Producto": "ACCESORIOS", "Almacen": "ALM01",
                "Cantidad_Pedida": 2, "Monto_Pedido_Neto_USD": 80.0,
                "Cantidad_Facturada_Real": 2, "Monto_Facturado_Pedido_USD": 80.0,
                "Cantidad_NC_Real": 0, "Monto_NC_USD": 0.0, "Monto_Neto_Efectivo_USD": 80.0,
                "Costo_Ref_Unit_USD": 40.0, "Nro_Factura_Ref": "FF01-100", "Nro_NC_Ref": "",
            },
        ])

        res = _conciliar_items_cotizaciones(df_cot_mock, df_ped_mock, ver_costos=False)
        self.assertEqual(len(res), 4)
        self.assertTrue((res["Nro_Cotizacion"] == "COT-999").all())
        self.assertNotIn("Costo_Unit_USD", res.columns)

        by_sku = {r["Codigo_Repuesto"]: r for r in res.to_dict("records")}
        self.assertEqual(by_sku["SKU-A"]["Resultado_Item"], "VENDIDO TOTAL")
        self.assertEqual(by_sku["SKU-A"]["Monto_No_Vendido_USD"], 0.0)

        self.assertEqual(by_sku["SKU-B"]["Resultado_Item"], "FACTURADO PARCIAL")
        self.assertEqual(by_sku["SKU-B"]["Cant_No_Vendida"], 3.0)
        self.assertEqual(by_sku["SKU-B"]["Monto_No_Vendido_USD"], 300.0)

        self.assertEqual(by_sku["SKU-C"]["Resultado_Item"], "QUITADO / NO VENDIDO")
        self.assertEqual(by_sku["SKU-C"]["Cant_No_Vendida"], 1.0)
        self.assertEqual(by_sku["SKU-C"]["Monto_No_Vendido_USD"], 150.0)

        self.assertEqual(by_sku["SKU-NUEVO"]["Origen_Item"], "AGREGADO EN PEDIDO/FACT.")
        self.assertEqual(by_sku["SKU-NUEVO"]["Resultado_Item"], "AGREGADO EN FACTURA")
        self.assertEqual(by_sku["SKU-NUEVO"]["Cant_Cotizada"], 0.0)
        self.assertEqual(by_sku["SKU-NUEVO"]["Monto_Facturado_Neto_USD"], 80.0)

    def test_15_transito_almacenes_rbac_y_exportacion_xlsx(self):
        import io
        from unittest.mock import patch
        import openpyxl

        # 1. ASESOR no puede acceder al modulo independiente de Transito entre Almacenes (403)
        r_forb = self.client.get("/api/transito-almacenes/listado", headers=self.asesor_headers)
        self.assertEqual(r_forb.status_code, 403)

        mock_data = {
            "ok": True,
            "latency_ms": 42,
            "estado_filtro": "en_transito",
            "dias_ventana": 180,
            "ver_costos": True,
            "kpis": {
                "total_transferencias": 1,
                "total_lineas": 1,
                "skus_unicos": 1,
                "unidades_en_transito": 4.0,
                "unidades_enviadas": 4.0,
                "transferencias_demoradas_7d": 0,
                "rutas_activas": 1,
                "valor_transito_usd": 240.0,
            },
            "rutas": [
                {
                    "origen_cod": "ALMATER",
                    "origen_desc": "Almacen Repuestos ATE",
                    "destino_cod": "AQP",
                    "destino_desc": "Almacen Repuesto Arequipa",
                    "guias_docs": 1,
                    "skus_unicos": 1,
                    "lineas": 1,
                    "unidades_enviadas": 4.0,
                    "unidades_en_transito": 4.0,
                    "max_dias_transito": 2,
                    "valor_usd": 240.0,
                }
            ],
            "filtros": {
                "origenes": [{"codigo": "ALMATER", "descripcion": "Almacen Repuestos ATE"}],
                "destinos": [{"codigo": "AQP", "descripcion": "Almacen Repuesto Arequipa"}],
            },
            "items": [
                {
                    "tipo_doc": "NT",
                    "nro_transferencia": "571553",
                    "fecha_salida": "2026-12-12 11:42",
                    "fecha_dia": "2026-12-12",
                    "dias_transito": 2,
                    "almacen_origen_cod": "ALMATER",
                    "almacen_origen": "Almacen Repuestos ATE",
                    "region_origen": "RCE",
                    "almacen_intermedio": "INTERMEDIO",
                    "almacen_destino_cod": "AQP",
                    "almacen_destino": "Almacen Repuesto Arequipa",
                    "region_destino": "SUR",
                    "guia_remision": "T001-00011637",
                    "requisicion_ref": "RQ-0000192208",
                    "nro_ingreso_destino": "",
                    "fecha_recepcion": "",
                    "usuario_despacho": "DAPEREZ",
                    "comentario": "TRASLADO REPUESTO URGENTE",
                    "secuencia": 1,
                    "codigo_repuesto": "LF17356",
                    "descripcion_repuesto": "FILTRO DE ACEITE",
                    "numero_parte": "LF17356",
                    "linea": "FILTROS",
                    "unidad": "UND",
                    "cantidad_enviada": 4.0,
                    "cantidad_recibida": 0.0,
                    "cantidad_en_transito": 4.0,
                    "es_recibido": False,
                    "estado_transito": "EN TRANSITO (<3 DIAS)",
                    "semaforo": "normal",
                    "costo_unit_usd": 60.0,
                    "valor_transito_usd": 240.0,
                }
            ],
        }

        with patch("app_embudo.routers.api_transito_almacenes._consultar_transito_spring", return_value=mock_data):
            r_list = self.client.get("/api/transito-almacenes/listado", headers=self.admin_headers)
            self.assertEqual(r_list.status_code, 200)
            body = r_list.json()
            self.assertEqual(body["kpis"]["unidades_en_transito"], 4.0)
            self.assertEqual(body["items"][0]["almacen_origen_cod"], "ALMATER")
            self.assertEqual(body["items"][0]["almacen_destino_cod"], "AQP")

            r_xlsx = self.client.get("/api/transito-almacenes/exportar-xlsx", headers=self.admin_headers)
            self.assertEqual(r_xlsx.status_code, 200)
            wb = openpyxl.load_workbook(io.BytesIO(r_xlsx.content))
            self.assertIn("Repuestos_En_Transito", wb.sheetnames)
            self.assertIn("Guias_y_Documentos", wb.sheetnames)
            self.assertIn("Resumen_Rutas_Almacen", wb.sheetnames)
            ws = wb["Repuestos_En_Transito"]
            self.assertEqual(ws.cell(5, 7).value, "ALMATER")
            self.assertEqual(ws.cell(5, 9).value, "AQP")
            self.assertEqual(ws.cell(5, 11).value, "LF17356")
            self.assertEqual(float(ws.cell(5, 18).value), 4.0)

    def test_16_margen_clientes_rbac_y_drilldown(self):
        # 1. ASESOR (sin ver_costos) bloqueado con 403 en ambos endpoints
        self.assertEqual(
            self.client.get("/api/margen_clientes?periodo=2026-11", headers=self.asesor_headers).status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/margen_clientes/detalle?periodo=2026-11&cliente_key=20100000001", headers=self.asesor_headers).status_code,
            403,
        )
        # 2. ADMIN_MAESTRO accede con 200 y estructura ejecutiva completa
        r_adm = self.client.get("/api/margen_clientes?periodo=2026-11", headers=self.admin_headers)
        self.assertEqual(r_adm.status_code, 200)
        body = r_adm.json()
        self.assertTrue(body["ok"])
        self.assertIn("kpis", body)
        self.assertIn("clientes", body)


if __name__ == "__main__":
    unittest.main()
