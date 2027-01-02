import os
import select
from time import monotonic
from contextlib import closing, contextmanager
from threading import Lock
import psycopg2
from psycopg2 import extensions
from psycopg2.extras import wait_select
from psycopg2.pool import ThreadedConnectionPool, PoolError
from pgvector.psycopg2 import register_vector


def _limit(name, default, maximum):
    value = int(os.getenv(name, str(default)))
    if not 1 <= value <= maximum:
        raise ValueError(f"{name} must be in 1..{maximum}")
    return value


SQL_MS = _limit("FACE_DB_STATEMENT_MS", 5000, 120000)
IO_MS = _limit("FACE_DB_IO_MS", 8000, 180000)
if IO_MS <= SQL_MS:
    raise ValueError("FACE_DB_IO_MS must exceed FACE_DB_STATEMENT_MS")
MAX_REQUESTS = _limit("FACE_DB_MAX_REQUESTS", 32, 256)
_retry_at = 0.0


class _TimedConnection(extensions.connection):
    expired = False
    connecting = True

    def __init__(self, *args, **kwargs):
        global _retry_at
        if cooling_down():
            raise DatabaseStalled("Database reconnect cooldown")
        try:
            super().__init__(*args, **kwargs)
        except psycopg2.OperationalError:
            _retry_at = monotonic() + 2
            raise
        self.connecting = False


class DatabaseStalled(psycopg2.OperationalError):
    pass


def cooling_down():
    return monotonic() < _retry_at


def _wait(conn):
    """Bound one libpq operation, even if the peer silently drops replies."""
    global _retry_at
    if not isinstance(conn, _TimedConnection):
        return wait_select(conn)
    timeout = IO_MS / 1000
    deadline = monotonic() + (min(5, timeout) if conn.connecting else timeout)
    while True:
        state = conn.poll()
        if state == extensions.POLL_OK:
            return
        if state not in (extensions.POLL_READ, extensions.POLL_WRITE):
            raise psycopg2.OperationalError("Invalid database poll state")
        remaining = deadline - monotonic()
        if remaining > 0:
            fd = conn.fileno()
            readable, writable, _ = select.select(
                [fd] if state == extensions.POLL_READ else [],
                [fd] if state == extensions.POLL_WRITE else [], [], remaining)
            if readable or writable:
                continue
        conn.expired = True
        _retry_at = monotonic() + 2
        raise DatabaseStalled("Database response deadline exceeded")


@contextmanager
def database_deadlines():
    # psycopg2 has a single process-wide hook. Never replace a foreign hook.
    previous = extensions.get_wait_callback()
    if previous not in (None, _wait):
        raise RuntimeError("Another psycopg2 wait callback is active")
    extensions.set_wait_callback(_wait)
    try:
        yield
    finally:
        extensions.set_wait_callback(previous)


def _timeouts(config):
    config.setdefault("connect_timeout", 5)
    options = config.get("options", os.getenv("PGOPTIONS", ""))
    config["options"] = f"{options} -c statement_timeout={SQL_MS}".strip()
    return config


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
    if cooling_down():
        raise DatabaseStalled("Database reconnect cooldown")
    conn = psycopg2.connect(**_timeouts(_build_db_config()), connection_factory=_TimedConnection)
    try:
        register_vector(conn)
    except Exception:
        conn.close()
        raise
    return conn


class _VectorConnection(_TimedConnection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        register_vector(self)
        self.rollback()


def create_scan_pool(size, **config):
    if not 1 <= size <= 64:
        raise ValueError("FACE_SCAN_POOL_SIZE must be in 1..64")
    return ThreadedConnectionPool(size, size, connection_factory=_VectorConnection, **_timeouts(config))


_scan_pool = None
_pool_lock = Lock()


def close_scan_pool():
    global _scan_pool
    with _pool_lock:
        if _scan_pool is not None:
            _scan_pool.closeall()
            _scan_pool = None


def _checkout(pool):
    # After a restart even connections marked open can have dead sockets.
    # Drain at most one pool of stale handles before giving up.
    for attempt in range(pool.maxconn + 1):
        if cooling_down():
            raise DatabaseStalled("Database reconnect cooldown")
        try:
            conn = pool.getconn()
        except PoolError as exc:
            raise psycopg2.OperationalError("Attendance connection pool busy") from exc
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
            return conn
        except (psycopg2.OperationalError, psycopg2.InterfaceError) as exc:
            pool.putconn(conn, close=True)
            if isinstance(exc, DatabaseStalled):
                raise
            if attempt == pool.maxconn:
                raise psycopg2.OperationalError("Attendance connection unavailable") from exc
        except Exception:
            pool.putconn(conn, close=True)
            raise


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
    # Never replay the caller's transaction, even if COMMIT lost its reply.
    conn = _checkout(pool)
    try:
        yield conn
    finally:
        # Don't block the pool's internal lock on a network rollback. If it
        # fails, still return the slot and discard the unusable connection.
        discard = bool(conn.closed) or getattr(conn, "expired", False) is True
        try:
            if not discard and conn.info.transaction_status != extensions.TRANSACTION_STATUS_IDLE:
                conn.rollback()
        except psycopg2.Error:
            discard = True
            raise
        finally:
            pool.putconn(conn, close=discard)
