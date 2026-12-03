from alembic import context
from product.backend.database import Base
from product.backend import models  # noqa: F401

connection = context.config.attributes.get("connection")
if connection is None:
    raise RuntimeError("Use python -m product.backend.cli migrate (configured SQLite connection required)")
context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
with context.begin_transaction():
    context.run_migrations()
