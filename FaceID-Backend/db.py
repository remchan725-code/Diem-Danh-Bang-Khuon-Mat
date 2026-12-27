import os
import psycopg2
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
