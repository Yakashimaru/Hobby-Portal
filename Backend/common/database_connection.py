### This module handles the connection to the PostgreSQL database using psycopg2.
#
# Connections are managed through a pool that is created on first use,
# not at import time, so the app can start without a reachable database.
# If creating the pool fails, the next call to connect_to_database() tries
# again. Connections are health-checked when handed out, and broken ones
# are replaced. If no connection can be made, DatabaseUnavailableError
# is raised.

import threading

import psycopg2
import psycopg2.pool
from dotenv import load_dotenv
import os

load_dotenv()

_pool = None
_pool_lock = threading.Lock()


class DatabaseUnavailableError(Exception):
    """Raised when a database connection cannot be obtained."""


def _create_pool():
    return psycopg2.pool.ThreadedConnectionPool(
        1, 10,
        database = os.getenv('DATABASE_NAME'),
        user = os.getenv('DATABASE_USER'),
        host = os.getenv('DATABASE_HOST'),
        password = os.getenv('DATABASE_PASSWORD'),
        port = os.getenv('DATABASE_PORT'),
        # Fail fast instead of hanging when the database is down
        connect_timeout = 5,
        # Detect connections that died while idle
        keepalives = 1,
        keepalives_idle = 30,
        keepalives_interval = 10,
        keepalives_count = 3,
    )


def _get_pool():
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                _pool = _create_pool()
    return _pool


def _is_alive(conn):
    if conn.closed:
        return False
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
        conn.rollback()
        return True
    except psycopg2.Error:
        return False


def connect_to_database():
    try:
        pool = _get_pool()
        conn = pool.getconn()
        if not _is_alive(conn):
            # Stale connection (e.g. the database was paused/restarted):
            # drop it and open a fresh one.
            pool.putconn(conn, close=True)
            conn = pool.getconn()
        return conn
    except (psycopg2.Error, psycopg2.pool.PoolError) as e:
        raise DatabaseUnavailableError(f"Database unavailable: {e}") from e


def release_connection(conn):
    if conn is None or _pool is None:
        return
    try:
        _pool.putconn(conn, close=bool(conn.closed))
    except psycopg2.pool.PoolError:
        # Connection didn't come from this pool; just close it
        conn.close()
