import os
from contextlib import contextmanager
from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.schema import CreateSchema

from .config import DATA

url = os.getenv("DATABASE_URL")
if not url and os.getenv("AQI_DB_HOST"):
    url = sa.URL.create("postgresql+psycopg", username=os.getenv("POSTGRES_USER", "aqi"),
                        password=os.getenv("POSTGRES_PASSWORD"), host=os.environ["AQI_DB_HOST"],
                        database=os.getenv("POSTGRES_DB", "aqi"))
if not url:
    DATA.mkdir(parents=True, exist_ok=True)
    url = sa.URL.create("sqlite", database=str(DATA / "warehouse.sqlite3"))
engine = sa.create_engine(url, pool_pre_ping=True)
pg = engine.dialect.name == "postgresql"
meta = sa.MetaData()


def table(layer, name, *cols):
    return sa.Table(name if pg else f"{layer}_{name}", meta, *cols, schema=layer if pg else None)


def key(name, kind=sa.String):
    return sa.Column(name, kind, primary_key=True)


def json_col(name="payload"):
    return sa.Column(name, sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql"),
                     nullable=False)


raw = table("raw", "responses", key("run_id"), key("request_no", sa.Integer),
            sa.Column("source", sa.String, nullable=False), json_col())
runs = table("staging", "pipeline_runs", key("id"), sa.Column("city", sa.String, nullable=False),
             sa.Column("source", sa.String, nullable=False),
             sa.Column("started", sa.String, nullable=False), sa.Column("ended", sa.String),
             sa.Column("status", sa.String, nullable=False), json_col("report"))
validated = table("staging", "validated", key("run_id"), key("batch", sa.Integer), json_col())
hourly = table("core", "hourly", key("city"), key("source"), key("station"), key("variable"),
               key("stamp"), sa.Column("value", sa.Float, nullable=False),
               sa.Column("run_id", sa.String, nullable=False))
daily = table("analytics", "daily_aqi", key("city"), key("source"), key("day", sa.Date),
              sa.Column("aqi", sa.Integer), sa.Column("updated", sa.String, nullable=False), json_col())
models = table("analytics", "models", key("city"), key("source"), json_col("report"),
               sa.Column("artifact", sa.LargeBinary, nullable=False))
forecasts = table("analytics", "forecasts", key("city"), key("source"), key("day", sa.Date),
                  key("model_id"), sa.Column("value", sa.Integer, nullable=False),
                  sa.Column("issued", sa.String, nullable=False))
monitoring = table("analytics", "monitoring", key("city"), key("source"), key("checked"), json_col())


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def init():
    with engine.begin() as cx:
        if pg:
            cx.execute(sa.text("SELECT pg_advisory_xact_lock(489240)"))
            for schema in ("raw", "staging", "core", "analytics"):
                cx.execute(CreateSchema(schema, if_not_exists=True))
        meta.create_all(cx)


@contextmanager
def writer(city, source):
    if pg:
        with engine.begin() as lock:
            lock.execute(sa.text("SELECT pg_advisory_xact_lock(hashtext(:scope))"),
                         {"scope": f"aqi/{city}/{source}"})
            yield
    else:
        from filelock import FileLock
        DATA.mkdir(parents=True, exist_ok=True)
        with FileLock(DATA / f"{city}-{source}.lock", timeout=60):
            yield


def upsert(cx, target, rows, ignore=False):
    if not rows:
        return
    stmt = (pg_insert if pg else sqlite_insert)(target)
    keys = [col.name for col in target.primary_key]
    if ignore:
        stmt = stmt.on_conflict_do_nothing(index_elements=keys)
    else:
        stmt = stmt.on_conflict_do_update(index_elements=keys, set_={
            col.name: stmt.excluded[col.name] for col in target.columns if col.name not in keys
        })
    cx.execute(stmt, rows)


def series(city, source, start=None, end=None):
    q = sa.select(daily).where(daily.c.city == city, daily.c.source == source)
    if start is not None:
        q = q.where(daily.c.day >= start)
    if end is not None:
        q = q.where(daily.c.day <= end)
    with engine.connect() as cx:
        return [{"date": r.day.isoformat(), "aqi": r.aqi, "updated_at": r.updated, **r.payload}
                for r in cx.execute(q.order_by(daily.c.day))]

