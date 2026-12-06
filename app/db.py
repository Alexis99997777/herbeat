from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from . import config


@contextmanager
def readonly_conn():
    """A read-only transaction with a statement timeout: generated SQL can never write."""
    with psycopg.connect(config.DATABASE_URL, row_factory=dict_row, autocommit=False) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        conn.execute(f"SET LOCAL statement_timeout = {int(config.STATEMENT_TIMEOUT_MS)}")
        try:
            yield conn
        finally:
            conn.rollback()


def query(sql: str, params=None) -> list[dict]:
    with readonly_conn() as conn:
        return conn.execute(sql, params).fetchall()
