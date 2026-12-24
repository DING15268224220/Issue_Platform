"""PostgreSQL adapter for TraceKit's fixed, qmark-parameterized SQL statements."""
import sqlite3
import psycopg2
from psycopg2.extras import DictCursor
from psycopg2.extensions import TRANSACTION_STATUS_INERROR


class Database:
    postgres = True

    def __init__(self):
        # libpq reads PGHOST, PGDATABASE, PGUSER and PGPASSWORD in the container.
        try:
            self.conn = psycopg2.connect(connect_timeout=3, cursor_factory=DictCursor)
        except psycopg2.OperationalError as e:
            raise sqlite3.OperationalError("PostgreSQL unavailable") from e

    def _run(self, sql, args, many=False):
        cursor = self.conn.cursor()
        try:
            method = cursor.executemany if many else cursor.execute
            method(sql.replace("?", "%s"), args)
        except psycopg2.IntegrityError as e:
            raise sqlite3.IntegrityError("constraint failed") from e
        except psycopg2.OperationalError as e:
            raise sqlite3.OperationalError("PostgreSQL unavailable") from e
        return cursor

    def execute(self, sql, args=()):
        return self._run(sql, args)

    def executemany(self, sql, rows):
        return self._run(sql, rows, many=True)

    def __enter__(self):
        return self

    def __exit__(self, typ, value, tb):
        if typ is None:
            self.commit()
        else:
            self.rollback()

    def commit(self):
        self.conn.commit()

    def transaction_failed(self):
        return self.conn.get_transaction_status() == TRANSACTION_STATUS_INERROR

    def rollback(self):
        self.conn.rollback()

    def close(self):
        self.conn.close()


def schema(db, ddl):
    db.execute("SELECT pg_advisory_xact_lock(5090)")
    db.execute(ddl.replace(" id INTEGER PRIMARY KEY", " id BIGSERIAL PRIMARY KEY")
               .replace(" INTEGER", " BIGINT"))
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS events_idem ON events(issue,version,action)")
    db.execute("CREATE INDEX IF NOT EXISTS outbox_due ON outbox(status,visible_at,id)")
    db.execute("""CREATE TABLE IF NOT EXISTS workers(
        name TEXT PRIMARY KEY, heartbeat BIGINT NOT NULL, delivered BIGINT NOT NULL)""")
    db.execute("ALTER TABLE projects ADD COLUMN IF NOT EXISTS revision BIGINT NOT NULL DEFAULT 0")
