import threading

from app_embudo.core.settings import settings
from app_embudo.worker import (
    AUTO_SYNC_INTERVAL_MIN,
    FULL_SYNC_EVERY_N_CYCLES,
    WORK_HOUR_END,
    WORK_HOUR_START,
    backup_config_db,
    run_sync_cycle,
    run_worker_forever,
)

_worker_started = False
_stop_event = threading.Event()


def start_automation_worker():
    """Inicia hilo interno de respaldo solo cuando NO se usa el proceso independiente app_embudo.worker."""
    global _worker_started
    if settings.disable_auto_sync:
        return
    if settings.external_etl_worker:
        print("[AUTOMATION] Delegado al proceso independiente: python -m app_embudo.worker")
        return
    if _worker_started:
        return
    _stop_event.clear()
    _worker_started = True
    t = threading.Thread(
        target=run_worker_forever,
        kwargs={"stop_event": _stop_event, "maintenance_only_once": False},
        name="embudo-automation-fallback",
        daemon=True,
    )
    t.start()
    print(
        f"[AUTOMATION] Modo embebido activo: cada {AUTO_SYNC_INTERVAL_MIN} min "
        f"(Lun-Sab {WORK_HOUR_START:02d}:00-{WORK_HOUR_END:02d}:00)"
    )


def stop_automation_worker():
    global _worker_started
    _stop_event.set()
    _worker_started = False


__all__ = [
    "backup_config_db",
    "run_sync_cycle",
    "start_automation_worker",
    "stop_automation_worker",
]
