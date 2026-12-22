import os
from datetime import datetime

import pytest
import time_machine

os.environ["GEMINI_API_KEY"] = ""  # tests never call the network

from app import create_app  # noqa: E402
from app.db import Base, Session  # noqa: E402
from app import db  # noqa: E402
from app.services import demo  # noqa: E402


@pytest.fixture(autouse=True)
def clock():
    """Tests run at noon on a Wednesday, whatever the real time is. `clock.move_to` changes it."""
    with time_machine.travel(datetime(2026, 9, 16, 12, 0).astimezone(), tick=True) as traveller:
        yield traveller


@pytest.fixture
def app(tmp_path, clock):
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
