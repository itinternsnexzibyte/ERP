"""Rebuild the first migration's SQL from the models. Only for use before the first release, on an empty database."""
import pathlib, sys

BACKEND = pathlib.Path(__file__).resolve().parent.parent / "backend"
sys.path.insert(0, str(BACKEND))
from sqlalchemy import create_mock_engine, text  # noqa: E402
import app.models  # noqa: E402,F401
from app.db import Base, engine  # noqa: E402

with engine.begin() as c:
    if c.scalar(text("select to_regclass('companies')")) and c.scalar(text("select count(*) from companies where not is_demo")):
        sys.exit("This database holds a real company. Write a new migration instead.")
    c.execute(text("drop schema public cascade; create schema public"))
out = []
mock = create_mock_engine("postgresql+psycopg://", lambda s, *a, **k: out.append(str(s.compile(dialect=mock.dialect)).strip() + ";"))
Base.metadata.create_all(mock, checkfirst=False)
(BACKEND / "alembic/versions/0001_initial.sql").write_text("\n\n".join(out) + "\n", encoding="utf8")
print(len(out), "statements")
