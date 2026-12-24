"""Create the local SQLite database from the models.

The Alembic migrations use PostgreSQL-only SQL, so SQLite is built directly and stamped at head.

Usage:
    python -m scripts.init_local_db
"""
import sys

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect

import app.models  # noqa: F401  (register all tables)
from app.core.config import get_settings
from app.core.database import Base, engine


# Databases at this revision or newer can be upgraded in place. Later migrations must stay SQLite-safe.
LAST_REVISION_NEEDING_REBUILD = "a6c3d4e5f782"


def main() -> None:
    url = get_settings().database_url
    if not url.startswith("sqlite"):
        sys.exit("Refusing to run: DATABASE_URL is not SQLite. This script is for local development only.")
    config = Config("alembic.ini")
    if inspect(engine).get_table_names():
        with engine.connect() as connection:
            current = MigrationContext.configure(connection).get_current_revision()
        scripts = ScriptDirectory.from_config(config)
        head = scripts.get_current_head()
        upgradable = {r.revision for r in scripts.iterate_revisions(head, LAST_REVISION_NEEDING_REBUILD)}
        upgradable.add(LAST_REVISION_NEEDING_REBUILD)
        if current != head and current in upgradable:
            command.upgrade(config, "head")  # everything after it also runs on SQLite
        elif current != head:
            sys.exit(f"The local database ({url}) is older than the code. Delete that file and run again.")
        print("Local database is up to date.")
        return
    Base.metadata.create_all(engine)
    command.stamp(config, "head")
    print("Local database created.")


if __name__ == "__main__":
    main()
