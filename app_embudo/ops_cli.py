import argparse
import json
import os
import subprocess
import time
import urllib.request

from app_embudo.core.logging_config import tail_structured_logs
from app_embudo.core.settings import settings


def _fmt_entry(channel: str, raw_line: str) -> str:
    tag = "WEB   " if channel == "web" else "WORKER"
    try:
        obj = json.loads(raw_line)
        ts = obj.get("ts", "")[-12:]
        lvl = str(obj.get("level", "INFO")).ljust(7)
        msg = obj.get("msg", "")
        user = obj.get("user", "")
        rol = obj.get("rol", "")
        extra = f" [{user}:{rol}]" if user else ""
        return f"[{ts}] [{tag}] {lvl} | {msg}{extra}"
    except Exception:
        return f"[{tag}] {raw_line.strip()}"


def cmd_status() -> None:
    print("=== Estado Operativo: Embudo Comercial (Arquitectura v5) ===")
    pub_file = os.path.join(settings.log_dir, "public_url.txt")
    if os.path.exists(pub_file):
        pub_url = open(pub_file, encoding="utf-8-sig").read().strip()
        if pub_url:
            print(f"URL Publica Cloudflare: {pub_url}")
    print(f"URL Local:              http://127.0.0.1:{settings.port}")

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{settings.port}/api/health", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            print("\n[HEALTHCHECK OK]")
            print(json.dumps(data, indent=2, ensure_ascii=False))
    except Exception as exc:
        print(f"\n[HEALTHCHECK ERROR] {exc}")

    for ch in ("web", "worker"):
        items = tail_structured_logs(channel=ch, limit=5)
        print(f"\n--- Ultimos {len(items)} eventos en logs/{ch}.log ---")
        for it in reversed(items):
            print(f"[{it.get('ts', '')}] {it.get('level', 'INFO'):7s} | {it.get('msg', '')}")


def cmd_watch() -> None:
    os.makedirs(settings.log_dir, exist_ok=True)
    paths = {
        "web": os.path.join(settings.log_dir, "web.log"),
        "worker": os.path.join(settings.log_dir, "worker.log"),
    }
    pub_file = os.path.join(settings.log_dir, "public_url.txt")
    pub_url = open(pub_file, encoding="utf-8-sig").read().strip() if os.path.exists(pub_file) else ""

    print("======================================================================")
    print(" MONITOR DE LOGS EN VIVO — EMBUDO COMERCIAL v5 (Web + Worker ETL)")
    if pub_url:
        print(f" Tunel Activo: {pub_url}")
    print(" Presiona Ctrl + C en cualquier momento para salir del visor")
    print(" (El servidor web y el tunel Cloudflare seguiran activos en fondo).")
    print("======================================================================\n")

    # Mostrar ultimos eventos recientes al abrir
    for ch in ("worker", "web"):
        rec = tail_structured_logs(channel=ch, limit=6)
        for it in reversed(rec):
            print(_fmt_entry(ch, json.dumps(it, ensure_ascii=False)))

    offsets: dict[str, int] = {}
    for ch, p in paths.items():
        offsets[ch] = os.path.getsize(p) if os.path.exists(p) else 0

    try:
        while True:
            had_output = False
            for ch, p in paths.items():
                if not os.path.exists(p):
                    continue
                size = os.path.getsize(p)
                # Si el archivo roto, reiniciar puntero a 0
                if size < offsets.get(ch, 0):
                    offsets[ch] = 0
                if size > offsets.get(ch, 0):
                    with open(p, "r", encoding="utf-8", errors="replace") as f:
                        f.seek(offsets[ch])
                        new_data = f.read()
                        offsets[ch] = f.tell()
                    for ln in new_data.splitlines():
                        if ln.strip():
                            print(_fmt_entry(ch, ln), flush=True)
                            had_output = True
            if not had_output:
                time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n[INFO] Visor cerrado. Tu web y tu tunel Cloudflare siguen corriendo normalmente.")


def cmd_build_css() -> None:
    tw_exe = os.path.join(settings.base_dir, "tools", "tailwindcss.exe")
    inp = os.path.join(settings.base_dir, "app_embudo", "static", "css", "tailwind.input.css")
    out = os.path.join(settings.base_dir, "app_embudo", "static", "css", "tailwind.min.css")
    if not os.path.exists(tw_exe):
        raise FileNotFoundError(f"No se encontro el binario Tailwind CLI en {tw_exe}")
    res = subprocess.run(
        [tw_exe, "-i", inp, "-o", out, "--minify"],
        cwd=settings.base_dir,
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr or res.stdout or "Error compilando Tailwind CSS")
    kb = round(os.path.getsize(out) / 1024.0, 1)
    print(f"[OK] Tailwind CSS compilado y minificado: {out} ({kb} KB)")


def main() -> None:
    parser = argparse.ArgumentParser(description="CLI de Estado y Monitor en Vivo - Embudo Comercial v5")
    parser.add_argument(
        "action",
        nargs="?",
        default="status",
        choices=["status", "watch", "build-css"],
        help="'status' muestra resumen; 'watch' transmite logs en vivo; 'build-css' recompila Tailwind minificado.",
    )
    args = parser.parse_args()
    if args.action == "watch":
        cmd_watch()
    elif args.action == "build-css":
        cmd_build_css()
    else:
        cmd_status()


if __name__ == "__main__":
    main()
