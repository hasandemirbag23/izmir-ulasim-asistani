"""Bağlantı havuzu ve süresi ölçülen sorgular."""

import logging
import time

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

logger = logging.getLogger("app.db")


class Database:
    def __init__(self) -> None:
        self._pool = ConnectionPool(
            # Bağlantı bilgileri PGHOST, PGUSER, PGPASSWORD, PGDATABASE değişkenlerinden gelir.
            kwargs={
                "row_factory": dict_row,
                "autocommit": True,  # yalnızca okuma yapılıyor
                # Sorgular kısa; JIT derlemesi aktarma sorgusunda hesabın kendisinden uzun sürüyor.
                "options": "-c search_path=gtfs,public -c statement_timeout=5000 -c jit=off",
            },
            min_size=2,
            max_size=10,
            timeout=5,
            check=ConnectionPool.check_connection,
            open=False,
        )

    def open(self) -> None:
        self._pool.open()

    def close(self) -> None:
        self._pool.close()

    def fetch(self, name: str, query: str, params: dict | None = None) -> list[dict]:
        with self._pool.connection() as conn:
            started = time.perf_counter()
            rows = conn.execute(query, params).fetchall()
            elapsed = (time.perf_counter() - started) * 1000
        logger.info("sorgu=%s sure=%.1fms satir=%d", name, elapsed, len(rows))
        return rows


class TimedDatabase:
    """Bir sohbet isteğinde çalışan sorguları ve sürelerini biriktirir."""

    def __init__(self, db: Database) -> None:
        self._db = db
        self.queries: list[dict] = []

    def fetch(self, name: str, query: str, params: dict | None = None) -> list[dict]:
        started = time.perf_counter()
        rows = self._db.fetch(name, query, params)
        elapsed = (time.perf_counter() - started) * 1000
        self.queries.append({"name": name, "ms": round(elapsed, 1), "rows": len(rows)})
        return rows
