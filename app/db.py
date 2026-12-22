from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, scoped_session, sessionmaker


class Base(DeclarativeBase):
    pass


Session = scoped_session(sessionmaker(expire_on_commit=False))
engine = None


def init_db(url: str) -> None:
    global engine
    options = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        options["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **options)
    if url.startswith("sqlite"):
        event.listen(engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
    Session.remove()
    Session.configure(bind=engine)
    from app import models  # noqa: F401  (registers the tables)
    try:
        Base.metadata.create_all(engine)
    except OperationalError as error:
        raise SystemExit(
            f"\nCould not reach the database: {error.orig}\n"
            "Check that MySQL is running and that DATABASE_URL in .env is right.\n"
            "To try the app without MySQL, remove the DATABASE_URL line.\n") from None


@contextmanager
def transaction():
    """Commit on success, roll back on any error."""
    try:
        yield Session
        Session.commit()
    except Exception:
        Session.rollback()
        raise
