import os
from contextlib import closing, contextmanager
from threading import Lock
import psycopg2
from psycopg2.pool import ThreadedConnectionPool, PoolError
from pgvector.psycopg2 import register_vector


def _build_db_config() -> dict[str, str]:
    config = {
        "host": os.getenv("DB_HOST", "localhost"),
        "dbname": os.getenv("DB_NAME", "postgres"),
        "user": os.getenv("DB_USER", "postgres"),
        "password": os.getenv("DB_PASSWORD", "12345"),
        "port": os.getenv("DB_PORT", "5433"),
    }
    sslmode = os.getenv("DB_SSLMODE", "").strip()
    if sslmode:
        config["sslmode"] = sslmode
    return config


DB_CONFIG = _build_db_config()


def get_connection():
    conn = psycopg2.connect(**_build_db_config())
    register_vector(conn)
    return conn


class _VectorConnection(psycopg2.extensions.connection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        register_vector(self)
        self.rollback()


def create_scan_pool(size, **config):
    if not 1 <= size <= 64:
        raise ValueError("FACE_SCAN_POOL_SIZE must be in 1..64")
    return ThreadedConnectionPool(size, size, connection_factory=_VectorConnection, **config)


_scan_pool = None
_pool_lock = Lock()


def close_scan_pool():
    global _scan_pool
    with _pool_lock:
        if _scan_pool is not None:
            _scan_pool.closeall()
            _scan_pool = None


@contextmanager
def scan_connection(factory):
    """Opt-in, process-local connections for short attendance transactions only."""
    global _scan_pool
    size = int(os.getenv("FACE_SCAN_POOL_SIZE", "0"))
    if not size and _scan_pool is None:
        with closing(factory()) as conn:
            yield conn
        return
    with _pool_lock:
        if _scan_pool is None:
            _scan_pool = create_scan_pool(size, **_build_db_config())
        pool = _scan_pool
    try:
        conn = pool.getconn()
    except PoolError as exc:
        raise psycopg2.OperationalError("Attendance connection pool busy") from exc
    try:
        yield conn
    finally:
        # psycopg2 rolls back unfinished transactions on putconn.
        pool.putconn(conn, close=bool(conn.closed))
