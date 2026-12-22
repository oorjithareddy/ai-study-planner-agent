import os

import pytest

os.environ["GEMINI_API_KEY"] = ""  # tests never call the network

from app import create_app  # noqa: E402
from app.db import Base, Session  # noqa: E402
from app import db  # noqa: E402
from app.services import demo  # noqa: E402


@pytest.fixture
def app(tmp_path):
    """A fresh database. Set TEST_DATABASE_URL to run the same tests on MySQL."""
    app = create_app(os.getenv("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path / 'test.db').as_posix()}")
    with app.app_context():
        demo.clear()
        yield app
        Session.remove()
        Base.metadata.drop_all(db.engine)
        db.engine.dispose()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def full(app, client):
    demo.load()
    return client
