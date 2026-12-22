import logging
from urllib.parse import urlsplit

from flask import Flask, jsonify, request

from app import config
from app.db import Session, init_db


def create_app(database_url: str | None = None) -> Flask:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    url = database_url or config.DATABASE_URL
    if url.startswith("sqlite"):
        config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    init_db(url)

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_MB * 1024 * 1024
    app.json.ensure_ascii = False

    @app.before_request
    def same_site_only():
        """There is no login, so refuse changes sent by other websites."""
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return None
        origin = request.headers.get("Origin")
        if origin and urlsplit(origin).netloc != request.host:
            return jsonify(error="Requests from other sites are not allowed."), 403
        return None

    @app.teardown_appcontext
    def close_session(_error=None):
        Session.remove()

    from app.routes.api import api
    from app.routes.pages import pages
    app.register_blueprint(pages)
    app.register_blueprint(api, url_prefix="/api")
    return app
