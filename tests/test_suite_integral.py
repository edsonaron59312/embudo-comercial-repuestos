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


if __name__ == "__main__":
    unittest.main()
