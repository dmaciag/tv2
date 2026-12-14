from collections.abc import Generator
from pathlib import Path

from sqlalchemy import Engine, UniqueConstraint, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.schema import CreateTable

DB_DIR = Path(__file__).resolve().parents[1] / "db"

DATABASE_URL = f"sqlite:///{DB_DIR / 'stock.db'}"

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


STATE_DATABASE_URL = f"sqlite:///{DB_DIR / 'state.db'}"

state_engine = create_engine(STATE_DATABASE_URL, connect_args={"check_same_thread": False})
StateSessionLocal = sessionmaker(bind=state_engine, autoflush=False, autocommit=False)


class StateBase(DeclarativeBase):
    pass


def get_state_db() -> Generator[Session, None, None]:
    db = StateSessionLocal()
    try:
        yield db
    finally:
        db.close()


def rebuild_outdated_tables(base: type[DeclarativeBase], bind: Engine) -> None:
    """Recreate a table whose unique constraint has changed, keeping its rows.

    SQLite can't alter a constraint in place, and adding columns (below) doesn't change it.
    """
    inspector = inspect(bind)
    for table in base.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            continue
        wanted = {tuple(sorted(c.name for c in u.columns)) for u in table.constraints if isinstance(u, UniqueConstraint)}
        found = {tuple(sorted(u["column_names"])) for u in inspector.get_unique_constraints(table.name)}
        if wanted == found:
            continue
        columns = ", ".join(c["name"] for c in inspector.get_columns(table.name) if c["name"] in table.columns)
        old = f"{table.name}_old"
        create = str(CreateTable(table).compile(bind))
        raw = bind.raw_connection()
        try:
            # One transaction, so a failure part way leaves the table as it was.
            raw.executescript(
                f"BEGIN; ALTER TABLE {table.name} RENAME TO {old}; {create}; "
                f"INSERT INTO {table.name} ({columns}) SELECT {columns} FROM {old}; DROP TABLE {old}; COMMIT;"
            )
        except Exception:
            raw.rollback()
            raise
        finally:
            raw.close()


def create_tables(base: type[DeclarativeBase], bind: Engine) -> None:
    rebuild_outdated_tables(base, bind)
    base.metadata.create_all(bind=bind)
    inspector = inspect(bind)
    with bind.begin() as conn:
        for table in base.metadata.sorted_tables:
            existing = {c["name"] for c in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in existing:
                    continue
                ddl = f"ALTER TABLE {table.name} ADD COLUMN {column.name} {column.type.compile(bind.dialect)}"
                if column.server_default is not None:
                    ddl += f" DEFAULT {column.server_default.arg}"
                conn.execute(text(ddl))
