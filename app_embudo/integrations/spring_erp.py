from contextlib import contextmanager
from typing import Any, Generator, Sequence
from fastapi import HTTPException


def open_spring_connection():
    """Abre una conexion a SQL Server Spring ERP con manejo uniforme de fallos de red/credenciales."""
    try:
        import velocimetro_oficial as vo

        return vo.get_sqlserver_connection()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"No se pudo conectar con Spring ERP en este momento: {exc}",
        ) from exc


@contextmanager
def spring_erp_connection() -> Generator[Any, None, None]:
    conn = open_spring_connection()
    try:
        yield conn
    finally:
        try:
            conn.close()
        except Exception:
            pass


@contextmanager
def spring_erp_cursor() -> Generator[Any, None, None]:
    with spring_erp_connection() as conn:
        cur = conn.cursor()
        try:
            yield cur
        finally:
            try:
                cur.close()
            except Exception:
                pass


def fetch_all_dicts(cur: Any, sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
    cur.execute(sql, tuple(params))
    rows = cur.fetchall()
    cols = [d[0] for d in cur.description] if cur.description else []
    return [dict(zip(cols, r)) for r in rows]
