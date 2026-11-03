"""One-off dev helper: sync the local SQLite file to the current SQLAlchemy models.

Adds missing tables/columns (nullable, no backfilled defaults) so stale dev
databases match the current models. Production databases must use the numbered
migrations in migrations/ instead of this script.
"""
import sqlite3
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy.dialects import sqlite as sqlite_dialect
from sqlalchemy.schema import CreateTable  # noqa: E402

from app import db  # noqa: E402
from app import models  # noqa: F401,E402  (register all model classes)

DB_PATH = PROJECT_ROOT / "instance" / "erp_mis_system.sqlite3"
con = sqlite3.connect(str(DB_PATH))

for tname, tbl in db.metadata.tables.items():
    exists = con.execute(
        "select name from sqlite_master where type='table' and name=?", (tname,)
    ).fetchone()
    if not exists:
        ddl = str(CreateTable(tbl).compile(dialect=sqlite_dialect.dialect()))
        con.execute(ddl)
        print("created table:", tname)
        continue

    actual = {row[1] for row in con.execute(f"pragma table_info({tname})")}
    for cname, col in tbl.columns.items():
        if cname in actual:
            continue
        col_type = str(col.type.compile(sqlite_dialect.dialect()))
        con.execute(f"ALTER TABLE {tname} ADD COLUMN {cname} {col_type}")
        print(f"added column: {tname}.{cname} ({col_type})")

con.commit()
print("schema sync complete ->", DB_PATH)
