import os
import time
import weakref
import threading
import psycopg2
import psycopg2.extras
import psycopg2.pool
from contextlib import contextmanager
from typing import Optional

from dotenv import load_dotenv
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "")
DEFAULT_DB_PATH = os.getenv("DB_PATH", "supermarket.db")  # legacy compat attribute
_PING_IDLE_SECONDS = float(os.getenv("DB_PING_IDLE_SECONDS", "15"))

_POOL: Optional["psycopg2.pool.ThreadedConnectionPool"] = None
_POOL_LOCK = threading.Lock()
_CONN_LAST_USED: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()
_CONN_META_LOCK = threading.Lock()


def _mark_conn_used(conn) -> None:
    with _CONN_META_LOCK:
        try:
            _CONN_LAST_USED[conn] = time.monotonic()
        except TypeError:
            pass


def _clear_conn_used(conn) -> None:
    with _CONN_META_LOCK:
        try:
            _CONN_LAST_USED.pop(conn, None)
        except TypeError:
            pass


def _needs_ping(conn) -> bool:
    with _CONN_META_LOCK:
        try:
            last = _CONN_LAST_USED.get(conn)
        except TypeError:
            return True
    if last is None:
        return True
    return (time.monotonic() - last) >= _PING_IDLE_SECONDS


class _PooledConnection:
    """Transparent wrapper around a pooled psycopg2 connection.

    Delegates cursor()/commit()/rollback() to the real connection, but `close()`
    returns the connection to the pool (rolling back any dangling transaction
    first) instead of physically closing it. Idempotent on double-close.
    """

    def __init__(self, pool, conn):
        object.__setattr__(self, "_pool", pool)
        object.__setattr__(self, "_conn", conn)
        object.__setattr__(self, "_returned", False)

    def cursor(self, *args, **kwargs):
        return self._conn.cursor(*args, **kwargs)

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        if object.__getattribute__(self, "_returned"):
            return
        object.__setattr__(self, "_returned", True)
        try:
            if not self._conn.closed:
                # Roll back any uncommitted work so the pooled connection is clean.
                self._conn.rollback()
        except Exception:
            # If rollback fails (e.g. broken TCP socket), discard rather than re-pooling
            _clear_conn_used(self._conn)
            try:
                self._pool.putconn(self._conn, close=True)
            except Exception:
                pass
            return
        try:
            if self._conn.closed:
                _clear_conn_used(self._conn)
                self._pool.putconn(self._conn, close=True)
            else:
                _mark_conn_used(self._conn)
                self._pool.putconn(self._conn)
        except Exception:
            _clear_conn_used(self._conn)

    @property
    def autocommit(self):
        return self._conn.autocommit

    @autocommit.setter
    def autocommit(self, value):
        self._conn.autocommit = value

    @property
    def closed(self):
        return self._conn.closed

    def __getattr__(self, item):
        return getattr(self._conn, item)


def _pg_ssl_kwargs(dsn: str) -> dict:
    """Attach certifi CA bundle automatically when sslmode=verify-full or verify-ca is requested."""
    if "sslmode=verify-full" in dsn or "sslmode=verify-ca" in dsn:
        if "sslrootcert=" not in dsn:
            try:
                import certifi
                return {"sslrootcert": certifi.where()}
            except ImportError:
                pass
    return {}


def _get_pool() -> "psycopg2.pool.ThreadedConnectionPool":
    """Lazily create (once) and return the thread-safe connection pool."""
    global _POOL
    if _POOL is None:
        with _POOL_LOCK:
            if _POOL is None:
                tz = os.getenv("TIMEZONE", "Asia/Kolkata")
                _POOL = psycopg2.pool.ThreadedConnectionPool(
                    minconn=2,
                    maxconn=15,
                    dsn=DATABASE_URL,
                    options=f"-c timezone={tz}",
                    cursor_factory=psycopg2.extras.RealDictCursor,
                    **_pg_ssl_kwargs(DATABASE_URL),
                )
    return _POOL


def get_db_connection():
    """
    Returns a validated, pooled connection (RealDictCursor rows).
    Pings with `SELECT 1` only when a pooled connection has been idle past
    `DB_PING_IDLE_SECONDS` (default 15s), avoiding redundant cloud RTTs on
    rapid sequential calls while pruning dropped idle sockets cleanly.
    """
    tz = os.getenv("TIMEZONE", "Asia/Kolkata")
    pool = _get_pool()
    for attempt in range(4):
        conn = None
        try:
            conn = pool.getconn()
            if conn.closed:
                _clear_conn_used(conn)
                pool.putconn(conn, close=True)
                continue
            if _needs_ping(conn):
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                conn.rollback()
                _mark_conn_used(conn)
            return _PooledConnection(pool, conn)
        except psycopg2.pool.PoolError:
            if attempt < 3:
                time.sleep(0.05 * (attempt + 1))
                continue
            break
        except (psycopg2.OperationalError, psycopg2.InterfaceError):
            if conn is not None:
                _clear_conn_used(conn)
                try:
                    pool.putconn(conn, close=True)
                except Exception:
                    pass
        except Exception:
            if conn is not None:
                _clear_conn_used(conn)
                try:
                    pool.putconn(conn, close=True)
                except Exception:
                    pass
            raise

    # Fallback to direct connection if pool is exhausted or repeatedly dropping sockets
    direct_conn = psycopg2.connect(
        DATABASE_URL,
        options=f"-c timezone={tz}",
        cursor_factory=psycopg2.extras.RealDictCursor,
        **_pg_ssl_kwargs(DATABASE_URL),
    )
    direct_conn.autocommit = False
    return direct_conn


def dispose_pool():
    """Close every pooled connection (used on shutdown / between test suites)."""
    global _POOL
    if _POOL is not None:
        with _POOL_LOCK:
            if _POOL is not None:
                _POOL.closeall()
                _POOL = None
                with _CONN_META_LOCK:
                    _CONN_LAST_USED.clear()


def init_db(schema_file: Optional[str] = None):
    """Initializes PostgreSQL database using postgres_schema.sql (idempotent)."""
    if schema_file is None:
        schema_file = os.path.join(os.path.dirname(__file__), "postgres_schema.sql")

    with open(schema_file, "r", encoding="utf-8") as f:
        sql_script = f.read()

    # Use a direct connection for DDL initialization (never from the pool).
    conn = psycopg2.connect(DATABASE_URL, cursor_factory=psycopg2.extras.RealDictCursor, **_pg_ssl_kwargs(DATABASE_URL))
    conn.autocommit = False
    try:
        cur = conn.cursor()
        cur.execute(sql_script)
        conn.commit()
        cur.close()
    finally:
        conn.close()


@contextmanager
def immediate_transaction(conn):
    """
    Context manager for atomic PostgreSQL transactions.
    Commits on success, rolls back on exception.
    Accepts the pooled connection proxy — commit/rollback delegate to the real connection.
    """
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
