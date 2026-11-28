"""Flask application factory for AlwaysOnTime."""

from __future__ import annotations

import logging
import os
import secrets
from typing import Any

import click
from flask import Flask, jsonify, render_template, request
from flask_cors import CORS

APP_VERSION = "2.0.0"


def _configure_logging(app: Flask) -> None:
    level_name = os.getenv("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    app.logger.setLevel(level)


def _init_firebase(app: Flask) -> bool:
    creds_path = os.getenv("FIREBASE_CREDENTIALS_PATH", "").strip()
    if not creds_path or not os.path.exists(creds_path):
        app.logger.info("Firebase credentials not configured; using isolated guest sessions.")
        return False
    try:
        import firebase_admin
        from firebase_admin import credentials

        try:
            firebase_admin.get_app()
        except ValueError:
            cred = credentials.Certificate(creds_path)
            firebase_admin.initialize_app(cred)
        app.logger.info("Firebase Admin SDK initialized.")
        return True
    except ImportError:
        app.logger.warning("firebase-admin not installed; Firebase auth disabled.")
        return False
    except Exception as exc:
        app.logger.warning("Firebase initialization failed: %s", exc)
        return False


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Create and configure the AlwaysOnTime Flask application."""
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)

    # Configuration defaults
    secret_key = os.getenv("SECRET_KEY", "").strip()
    if not secret_key or secret_key == "dev_secret_key_change_this_in_production":
        secret_key = secrets.token_hex(32) if os.getenv("FLASK_ENV") == "production" else "alwaysontime-local-dev-key"

    app.config.from_mapping(
        SECRET_KEY=secret_key,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("FLASK_ENV") == "production",
        ALLOW_LIVE_SEED=True,
        ALLOW_REMOTE_NETWORK=True,
        FIREBASE_INITIALIZED=False,
    )

    if test_config:
        app.config.update(test_config)

    _configure_logging(app)

    # Restrict CORS to configured origins (default same-origin)
    cors_origins_env = os.getenv("CORS_ORIGINS", "").strip()
    if cors_origins_env:
        origins = [o.strip() for o in cors_origins_env.split(",") if o.strip()]
        CORS(app, resources={r"/api/*": {"origins": origins}})

    app.config["FIREBASE_INITIALIZED"] = _init_firebase(app)

    # Initialize SQLite schema & fast offline-safe seed
    from app.db import close_db, ensure_seeded, init_db, refresh_from_live_mta

    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()
        ensure_seeded()

    # Register Flask CLI command for live MTA static data refreshes
    @app.cli.command("refresh-data")
    @click.option("--no-snapshot", is_flag=True, help="Do not overwrite the bundled seed snapshot.")
    def refresh_data_cmd(no_snapshot: bool) -> None:
        """Download latest official MTA GTFS, stations, ADA flags, and entrances."""
        stats = refresh_from_live_mta(update_snapshot=not no_snapshot)
        click.echo(f"Refreshed MTA data: {stats}")

    # Register blueprints
    from app.blueprints.alerts import bp as alerts_bp
    from app.blueprints.auth import bp as auth_bp
    from app.blueprints.favorites import bp as favorites_bp
    from app.blueprints.route import bp as route_bp
    from app.blueprints.station import bp as station_bp
    from app.blueprints.status import bp as status_bp

    app.register_blueprint(status_bp)
    app.register_blueprint(station_bp)
    app.register_blueprint(favorites_bp)
    app.register_blueprint(alerts_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(route_bp)

    @app.context_processor
    def inject_globals() -> dict[str, Any]:
        from app.i18n import get_locale, get_translations, translate

        locale = get_locale()
        return {
            "locale": locale,
            "t": translate,
            "translations": get_translations(locale),
            "app_version": APP_VERSION,
            "firebase_ui_enabled": bool(
                os.getenv("FIREBASE_API_KEY") and os.getenv("FIREBASE_AUTH_DOMAIN")
            ),
        }

    @app.after_request
    def set_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    @app.get("/health")
    def health():
        from app.models import Station

        return jsonify({
            "status": "ok",
            "version": APP_VERSION,
            "stations": Station.count(),
        }), 200

    @app.get("/")
    def index():
        return render_template("route.html")

    @app.errorhandler(404)
    def handle_404(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Resource not found"}), 404
        return render_template("error.html", code=404, message="Page not found"), 404

    @app.errorhandler(500)
    def handle_500(err):
        app.logger.exception("Unhandled server error: %s", err)
        if request.path.startswith("/api/"):
            return jsonify({"error": "Internal server error"}), 500
        return render_template("error.html", code=500, message="Something went wrong"), 500

    return app
