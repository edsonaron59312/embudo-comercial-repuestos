import base64
import datetime
import json
import os
import shutil
import threading
import time
import urllib.request

from app_embudo.config import DASH_PWD, DASH_USER, PORT

AUTO_SYNC_INTERVAL_MIN = 10
WORK_DAYS = {0, 1, 2, 3, 4, 5}
WORK_HOUR_START = 7
WORK_HOUR_END = 21
BACKUP_DIR = "backups"
BACKUP_RETENTION_DAYS = 14
CONFIG_DB_PATH = "config_negocio.db"

_worker_started = False


def backup_config_db():
    if not os.path.exists(CONFIG_DB_PATH):
        return
    os.makedirs(BACKUP_DIR, exist_ok=True)
    hoy = datetime.date.today().strftime("%Y-%m-%d")
    destino = os.path.join(BACKUP_DIR, f"config_negocio_{hoy}.db")
    if not os.path.exists(destino):
        shutil.copy2(CONFIG_DB_PATH, destino)
        print(f"[BACKUP] Respaldo diario creado: {destino}")

    archivos = sorted(
        [
            os.path.join(BACKUP_DIR, f)
            for f in os.listdir(BACKUP_DIR)
            if f.startswith("config_negocio_") and f.endswith(".db")
        ]
    )
    if len(archivos) > BACKUP_RETENTION_DAYS:
        for viejo in archivos[:-BACKUP_RETENTION_DAYS]:
            try:
                os.remove(viejo)
            except OSError:
                pass


def trigger_local_sync():
    periodo_actual = datetime.date.today().strftime("%Y_%m")
    url = f"http://127.0.0.1:{PORT}/api/sync"
    payload = json.dumps({"periodo": periodo_actual}).encode("utf-8")
    headers = {"Content-Type": "application/json"}

    if DASH_USER and DASH_PWD:
        token = base64.b64encode(f"{DASH_USER}:{DASH_PWD}".encode("utf-8")).decode("ascii")
        headers["Authorization"] = f"Basic {token}"

    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            status = resp.status
            print(f"[AUTO-SYNC] Periodo {periodo_actual} sincronizado (HTTP {status}).")
    except Exception as exc:
        print(f"[AUTO-SYNC] Error al sincronizar {periodo_actual}: {exc}")


def _automation_loop():
    time.sleep(12)
    backup_config_db()

    while True:
        time.sleep(max(60, int(AUTO_SYNC_INTERVAL_MIN) * 60))
        ahora = datetime.datetime.now()
        try:
            backup_config_db()
        except Exception as exc:
            print(f"[BACKUP] Error en respaldo diario: {exc}")

        if ahora.weekday() in WORK_DAYS and WORK_HOUR_START <= ahora.hour < WORK_HOUR_END:
            trigger_local_sync()


def start_automation_worker():
    global _worker_started
    if _worker_started:
        return
    _worker_started = True
    t = threading.Thread(target=_automation_loop, name="embudo-automation", daemon=True)
    t.start()
    print(
        f"[AUTOMATION] Activo: Auto-Sync cada {AUTO_SYNC_INTERVAL_MIN} min "
        f"(Lun-Sab {WORK_HOUR_START:02d}:00-{WORK_HOUR_END:02d}:00) + Backup diario en {BACKUP_DIR}/"
    )
