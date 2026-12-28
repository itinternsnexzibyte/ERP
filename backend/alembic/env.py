from alembic import context

import app.models  # noqa: F401  registers every table
from app.db import Base, engine

with engine.connect() as c:
    context.configure(connection=c, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
