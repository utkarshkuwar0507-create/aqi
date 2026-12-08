"""Render the deployable PostgreSQL DDL from the warehouse table definitions."""
import os

import sqlalchemy as sa
from sqlalchemy.schema import CreateSchema, CreateTable

os.environ["DATABASE_URL"] = "postgresql+psycopg://unused@localhost/unused"

from aqi import db

print("-- AirScope warehouse. Regenerate with python -m scripts.render_schema.")
for layer in ("raw", "staging", "core", "analytics"):
    print(str(CreateSchema(layer, if_not_exists=True).compile(dialect=db.engine.dialect)).strip() + ";")
for table in db.meta.sorted_tables:
    print(str(CreateTable(table, if_not_exists=True).compile(dialect=db.engine.dialect)).strip() + ";")

