import argparse
import datetime
import os
import re
import signal
import sqlite3
import subprocess
import sys
import threading

from app_embudo.core.analytics_engine import ensure_analytical_indexes_and_views
from app_embudo.core.db import atomic_sqlite_backup, init_config_db
from app_embudo.core.logging_config import log_event
from app_embudo.core.settings import settings
from app_embudo.core.sync_tracker import (
    finish_sync_run,
    init_sync_tracking_tables,
    start_sync_run,
    update_worker_heartbeat,
)

AUTO_SYNC_INTERVAL_MIN = 5
FULL_SYNC_EVERY_N_CYCLES = 1
STOCK_SYNC_EVERY_N_CYCLES = 3  # Refrescar stock completo cada ~15 min; ventas/pedidos/cotizaciones en cada ciclo
HEARTBEAT_INTERVAL_SEC = 15
EVENT_COOLDOWN_SEC = 60  # Con sync de ~10s podemos reaccionar en 60s ante nuevas facturas sin saturar ERP
WORK_DAYS = {0, 1, 2, 3, 4, 5}
WORK_HOUR_START = 7
WORK_HOUR_END = 21
BACKUP_RETENTION_DAYS = 14

_cycle_lock = threading.Lock()
_last_erp_inv_watermark = ""


def _leer_watermark_erp_hoy() -> str:
    """Consulta ultra-ligera (<20ms) de nuevas facturas HOY + checksum de Vendedor/Estado del mes en curso."""
    try:
        from app_embudo.integrations.spring_erp import open_spring_connection
        conn = open_spring_connection()
        try:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT
                    SUM(CASE WHEN CONVERT(DATE, FechaEmision) = CONVERT(DATE, GETDATE()) THEN 1 ELSE 0 END) AS inv_hoy,
                    ISNULL(MAX(CASE WHEN CONVERT(DATE, FechaEmision) = CONVERT(DATE, GETDATE()) THEN CONVERT(VARCHAR(19), FechaEmision, 120) END), '') AS inv_max_hoy,
                    COUNT(*) AS inv_mes,
                    ISNULL(CHECKSUM_AGG(BINARY_CHECKSUM(
                        Comprobante,
                        LTRIM(RTRIM(ISNULL(CAST(Vendedor AS VARCHAR(20)), ''))),
                        LTRIM(RTRIM(ISNULL(Estado, '')))
                    )), 0) AS mes_vend_chk
                FROM IN_Comprobante WITH (NOLOCK)
                WHERE FechaEmision >= DATEFROMPARTS(YEAR(GETDATE()), MONTH(GETDATE()), 1)
                  AND LTRIM(RTRIM(ISNULL(TipoComprobante, ''))) IN ('FA', 'BV', 'NC')
                """
            )
            row = cur.fetchone()
            return "|".join(str(x or "") for x in row) if row else ""
        finally:
            conn.close()
    except Exception:
        return ""


def enable_sqlite_wal() -> None:
    for db_path in (settings.db_cache, settings.db_config):
        if not os.path.exists(db_path):
            continue
        try:
            with sqlite3.connect(db_path, timeout=30) as conn:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("PRAGMA synchronous=NORMAL;")
                conn.execute("PRAGMA busy_timeout=10000;")
                conn.execute("PRAGMA temp_store=MEMORY;")
        except Exception as exc:
            print(f"[WORKER-WAL] Error configurando {db_path}: {exc}", flush=True)


def backup_config_db() -> bool:
    if not os.path.exists(settings.db_config):
        return False
    os.makedirs(settings.backup_dir, exist_ok=True)
    hoy = datetime.date.today().strftime("%Y-%m-%d")
    destino = os.path.join(settings.backup_dir, f"config_negocio_{hoy}.db")
    created = False
    if not os.path.exists(destino):
        run_id, t0 = start_sync_run("backup_db", hoy, trigger_source="worker")
        try:
            created = atomic_sqlite_backup(settings.db_config, destino)
            finish_sync_run(
                run_id,
                t0,
                status="SUCCESS" if created else "SKIPPED",
                details=os.path.basename(destino),
                bump_version=False,
                job_type="backup_db",
            )
            if created:
                print(f"[WORKER-BACKUP] Respaldo diario atomico creado: {destino}", flush=True)
                log_event("worker", "Respaldo diario atomico creado", event="backup_ok", file=os.path.basename(destino))
        except Exception as exc:
            finish_sync_run(
                run_id,
                t0,
                status="ERROR",
                error_msg=str(exc),
                bump_version=False,
                job_type="backup_db",
            )
            raise

    archivos = sorted(
        [
            os.path.join(settings.backup_dir, f)
            for f in os.listdir(settings.backup_dir)
            if f.startswith("config_negocio_") and f.endswith(".db")
        ]
    )
    if len(archivos) > BACKUP_RETENTION_DAYS:
        for viejo in archivos[:-BACKUP_RETENTION_DAYS]:
            try:
                os.remove(viejo)
            except OSError:
                pass
    return created


def _subprocess_priority_flags() -> int:
    if os.name == "nt":
        return getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)
    return 0


def _extraer_resumen_stdout(stdout: str) -> str:
    if not stdout:
        return ""
    lines = [ln.strip() for ln in stdout.splitlines() if ln.strip()]
    for ln in reversed(lines):
        if "Proceso completado" in ln or "asesores sincronizados" in ln:
            return ln[:240]
    return lines[-1][:240] if lines else ""


def run_velocimetro_job(trigger_source: str = "worker") -> bool:
    if not os.path.exists(settings.velocimetro_script):
        return False
    periodo = datetime.date.today().strftime("%Y_%m")
    run_id, t0 = start_sync_run("velocimetro", periodo, trigger_source=trigger_source)
    try:
        res = subprocess.run(
            [sys.executable, settings.velocimetro_script],
            cwd=settings.base_dir,
            capture_output=True,
            text=True,
            timeout=90,
            creationflags=_subprocess_priority_flags(),
        )
        if res.returncode == 0:
            det = _extraer_resumen_stdout(res.stdout) or "velocimetro_oficial OK"
            finish_sync_run(run_id, t0, status="SUCCESS", details=det, bump_version=True, job_type="velocimetro")
            print(f"[WORKER] Velocimetro actualizado ({det}).", flush=True)
            log_event("worker", "Velocimetro oficial sincronizado", event="velocimetro_ok", periodo=periodo, details=det)
            return True
        err = (res.stderr or res.stdout or "returncode != 0").strip()
        finish_sync_run(run_id, t0, status="ERROR", error_msg=err, bump_version=False, job_type="velocimetro")
        print(f"[WORKER] Error en velocimetro_oficial.py: {err[:300]}", flush=True)
        log_event("worker", "Error en velocimetro_oficial.py", level="ERROR", event="velocimetro_err", periodo=periodo, error=err[:400])
        return False
    except Exception as exc:
        finish_sync_run(run_id, t0, status="ERROR", error_msg=str(exc), bump_version=False, job_type="velocimetro")
        print(f"[WORKER] Excepcion en velocimetro_oficial.py: {exc}", flush=True)
        return False


def run_embudo_sync_job(periodo: str = "", trigger_source: str = "worker", skip_stock: bool = False) -> dict:
    if not os.path.exists(settings.sync_script):
        return {"ok": False, "stdout": "", "stderr": f"No existe {settings.sync_script}"}

    per_clean = (periodo or datetime.date.today().strftime("%Y_%m")).strip().replace("-", "_")
    cmd = [sys.executable, settings.sync_script]
    if re.match(r"^\d{4}_\d{2}$", per_clean):
        cmd.extend(["--mes", per_clean.replace("_", "-")])

    env_sub = os.environ.copy()
    # El servidor web exporta Excel bajo demanda desde memoria (/api/exportar-excel);
    # omitir la escritura del archivo .xlsx de 14 MB ahorra ~180s en cada ciclo.
    env_sub["EMBUDO_SKIP_EXCEL"] = "1"
    if skip_stock:
        env_sub["EMBUDO_SKIP_STOCK"] = "1"

    job_type = "manual_sync" if trigger_source != "worker" else "embudo_mes"
    run_id, t0 = start_sync_run(job_type, per_clean, trigger_source=trigger_source)
    try:
        proc = subprocess.run(
            cmd,
            cwd=settings.base_dir,
            env=env_sub,
            capture_output=True,
            text=True,
            timeout=480,
            creationflags=_subprocess_priority_flags(),
        )
        if proc.returncode == 0:
            ensure_analytical_indexes_and_views(settings.db_cache)
            det = _extraer_resumen_stdout(proc.stdout) or f"Embudo {per_clean} OK"
            finish_sync_run(run_id, t0, status="SUCCESS", details=det, bump_version=True, job_type=job_type)
            print(f"[WORKER] Embudo sincronizado ({per_clean}): {det}", flush=True)
            log_event("worker", "Embudo sincronizado", event="embudo_sync_ok", periodo=per_clean, trigger=trigger_source, details=det)
        else:
            err = (proc.stderr or proc.stdout or "Error en sync_incremental_embudo.py").strip()
            finish_sync_run(run_id, t0, status="ERROR", error_msg=err, bump_version=False, job_type=job_type)
            print(f"[WORKER] Error sincronizando embudo {per_clean}: {err[:300]}", flush=True)
            log_event("worker", "Error sincronizando embudo", level="ERROR", event="embudo_sync_err", periodo=per_clean, trigger=trigger_source, error=err[:400])

        return {
            "ok": proc.returncode == 0,
            "run_id": run_id,
            "stdout": proc.stdout[-1500:],
            "stderr": proc.stderr[-1500:],
        }
    except Exception as exc:
        finish_sync_run(run_id, t0, status="ERROR", error_msg=str(exc), bump_version=False, job_type=job_type)
        print(f"[WORKER] Excepcion sincronizando embudo {per_clean}: {exc}", flush=True)
        log_event("worker", "Excepcion sincronizando embudo", level="ERROR", event="embudo_sync_exc", periodo=per_clean, trigger=trigger_source, error=str(exc)[:400])
        return {"ok": False, "run_id": run_id, "stdout": "", "stderr": str(exc)}


def run_sync_cycle(cycle_num: int, fast_event: bool = False) -> None:
    if not _cycle_lock.acquire(blocking=False):
        print("[WORKER] Ciclo omitido: ya hay una sincronizacion en ejecucion.", flush=True)
        return
    try:
        # En disparos por evento (nueva factura/NC) o ciclos intermedios omitimos stock_actual (~50k filas)
        # para que la venta impacte el tablero en ~8-12 segundos.
        skip_stock = True if fast_event else (cycle_num % max(1, int(STOCK_SYNC_EVERY_N_CYCLES)) != 1)
        if cycle_num % max(1, int(FULL_SYNC_EVERY_N_CYCLES)) == 0:
            run_embudo_sync_job(trigger_source="worker", skip_stock=skip_stock)
        else:
            run_velocimetro_job(trigger_source="worker")
    finally:
        _cycle_lock.release()


def run_worker_forever(stop_event: threading.Event | None = None, maintenance_only_once: bool = False) -> None:
    ev = stop_event or threading.Event()
    init_config_db()
    init_sync_tracking_tables()
    enable_sqlite_wal()

    idx_stats = ensure_analytical_indexes_and_views(settings.db_cache)
    print(f"[WORKER] Motor analitico verificado: {idx_stats}", flush=True)
    log_event("worker", "Worker inicializado y motor analitico verificado", event="worker_boot", pid=os.getpid(), stats=idx_stats)

    try:
        backup_config_db()
    except Exception as exc:
        print(f"[WORKER] Error en respaldo inicial: {exc}", flush=True)

    update_worker_heartbeat()
    if maintenance_only_once:
        return

    print(
        f"[WORKER] Proceso ETL dedicado activo (PID {os.getpid()}) | "
        f"Ciclo cada {AUTO_SYNC_INTERVAL_MIN} min (Lun-Sab {WORK_HOUR_START:02d}:00-{WORK_HOUR_END:02d}:00)",
        flush=True,
    )

    cycle_num = 0
    sync_period_sec = max(60, int(AUTO_SYNC_INTERVAL_MIN) * 60)

    # Primera sincronizacion inmediata al iniciar en horario laboral
    global _last_erp_inv_watermark
    ahora_ini = datetime.datetime.now()
    if ahora_ini.weekday() in WORK_DAYS and WORK_HOUR_START <= ahora_ini.hour < WORK_HOUR_END:
        _last_erp_inv_watermark = _leer_watermark_erp_hoy()
        cycle_num += 1
        try:
            run_sync_cycle(cycle_num, fast_event=True)
        except Exception as exc:
            print(f"[WORKER] Error no controlado en ciclo inicial {cycle_num}: {exc}", flush=True)
            log_event("worker", "Error no controlado en ciclo inicial", level="ERROR", event="worker_cycle_err", error=str(exc)[:400])

    elapsed_since_sync = 0
    elapsed_since_hb = 0

    while not ev.wait(HEARTBEAT_INTERVAL_SEC):
        elapsed_since_hb += HEARTBEAT_INTERVAL_SEC
        if elapsed_since_hb >= 60:
            elapsed_since_hb = 0
            try:
                update_worker_heartbeat()
            except Exception:
                pass

        elapsed_since_sync += HEARTBEAT_INTERVAL_SEC
        ahora = datetime.datetime.now()
        en_horario = (ahora.weekday() in WORK_DAYS and WORK_HOUR_START <= ahora.hour < WORK_HOUR_END)
        if not en_horario:
            if elapsed_since_sync >= sync_period_sec:
                elapsed_since_sync = 0
                try:
                    backup_config_db()
                except Exception as exc:
                    print(f"[WORKER] Error en respaldo diario: {exc}", flush=True)
            continue

        # Solo disparar por evento ante FACTURAS/NC reales (con enfriamiento minimo de 2 min)
        wm_actual = _leer_watermark_erp_hoy()
        hubo_venta_nueva = bool(wm_actual and wm_actual != _last_erp_inv_watermark)
        toca_por_evento = hubo_venta_nueva and elapsed_since_sync >= EVENT_COOLDOWN_SEC
        toca_por_tiempo = elapsed_since_sync >= sync_period_sec

        if not toca_por_evento and not toca_por_tiempo:
            continue

        motivo = "event_new_invoice" if toca_por_evento else "scheduled_5m"
        if toca_por_evento:
            print(f"[WORKER-LIVE] Nueva factura/NC detectada en Spring ERP ({_last_erp_inv_watermark} -> {wm_actual}). Sincronizando.", flush=True)
            log_event("worker", "Nueva factura/NC detectada; disparando sync", event="erp_change_detected", prev=str(_last_erp_inv_watermark), curr=str(wm_actual))
            _last_erp_inv_watermark = wm_actual

        elapsed_since_sync = 0
        try:
            backup_config_db()
        except Exception as exc:
            print(f"[WORKER] Error en respaldo diario: {exc}", flush=True)

        cycle_num += 1
        try:
            run_sync_cycle(cycle_num, fast_event=toca_por_evento)
        except Exception as exc:
            print(f"[WORKER] Error no controlado en ciclo {cycle_num} ({motivo}): {exc}", flush=True)
            log_event("worker", "Error no controlado en ciclo", level="ERROR", event="worker_cycle_err", error=str(exc)[:400])
        wm_post = _leer_watermark_erp_hoy()
        if wm_post:
            _last_erp_inv_watermark = wm_post


def main() -> None:
    parser = argparse.ArgumentParser(description="Worker ETL e Indexacion Analitica - Embudo Comercial")
    parser.add_argument(
        "--init-only",
        action="store_true",
        help="Ejecuta mantenimiento inicial (WAL, indices, vistas canonicas, backup y heartbeat) y termina.",
    )
    parser.add_argument(
        "--sync-now",
        action="store_true",
        help="Ejecuta inmediatamente un ciclo de sincronizacion y termina.",
    )
    args = parser.parse_args()

    stop_ev = threading.Event()

    def _sig_handler(_signum, _frame):
        print("[WORKER] Senal de parada recibida, cerrando limpiamente...", flush=True)
        stop_ev.set()

    signal.signal(signal.SIGINT, _sig_handler)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _sig_handler)

    if args.init_only:
        run_worker_forever(stop_event=stop_ev, maintenance_only_once=True)
        return

    if args.sync_now:
        run_worker_forever(stop_event=stop_ev, maintenance_only_once=True)
        run_sync_cycle(1)
        return

    run_worker_forever(stop_event=stop_ev, maintenance_only_once=False)


if __name__ == "__main__":
    main()
