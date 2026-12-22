import hashlib
import os
import threading
from fastapi.staticfiles import StaticFiles

STATIC_ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
_HASH_CACHE: dict[str, tuple[int, int, str]] = {}
_HASH_LOCK = threading.Lock()


def asset_url(rel_path: str) -> str:
    """Devuelve `/static/<rel_path>?v=<sha256_10>` recalculando solo cuando cambia mtime o tamano."""
    clean = str(rel_path or "").split("?", 1)[0].lstrip("/").replace("\\", "/")
    if clean.startswith("static/"):
        clean = clean[len("static/") :]
    abs_path = os.path.join(STATIC_ROOT, *clean.split("/"))
    if not os.path.isfile(abs_path):
        return f"/static/{clean}"

    st = os.stat(abs_path)
    sig_mtime = st.st_mtime_ns
    sig_size = st.st_size

    with _HASH_LOCK:
        cached = _HASH_CACHE.get(clean)
        if cached and cached[0] == sig_mtime and cached[1] == sig_size:
            return f"/static/{clean}?v={cached[2]}"

    h = hashlib.sha256()
    with open(abs_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    digest = h.hexdigest()[:10]

    with _HASH_LOCK:
        _HASH_CACHE[clean] = (sig_mtime, sig_size, digest)
    return f"/static/{clean}?v={digest}"


class VersionedStaticFiles(StaticFiles):
    """Agrega Cache-Control inmutable cuando el asset se solicita con ?v=<hash>."""

    async def get_response(self, path: str, scope):
        resp = await super().get_response(path, scope)
        if resp.status_code == 200:
            qs = scope.get("query_string", b"").decode("latin-1", errors="ignore")
            if "v=" in qs:
                resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            else:
                resp.headers["Cache-Control"] = "public, max-age=300"
        return resp
