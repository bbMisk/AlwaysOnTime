"""Authentication blueprint with hardened Firebase token verification and isolated guest sessions."""

from __future__ import annotations

import os
import uuid
from typing import Any

from flask import Blueprint, current_app, jsonify, render_template, request, session

bp = Blueprint("auth", __name__)


def get_or_create_user_id() -> str:
    """Return authenticated user ID or a persistent per-browser random guest UUID."""
    uid = session.get("user_id")
    if uid:
        return str(uid)
    guest_id = f"guest_{uuid.uuid4().hex}"
    session["user_id"] = guest_id
    session["auth_provider"] = "guest"
    return guest_id


def verify_firebase_token(token: str) -> dict[str, Any] | None:
    """Verify a Firebase ID token via firebase-admin. Returns None on any failure."""
    if not current_app.config.get("FIREBASE_INITIALIZED"):
        return None
    try:
        from firebase_admin import auth

        decoded = auth.verify_id_token(token)
        return {
            "uid": decoded["uid"],
            "email": decoded.get("email"),
            "name": decoded.get("name"),
            "picture": decoded.get("picture"),
        }
    except Exception as exc:
        current_app.logger.warning("Firebase token verification failed: %s", exc)
        return None


@bp.get("/login")
def login_page():
    """Display login / account status page."""
    firebase_config = {
        "apiKey": os.getenv("FIREBASE_API_KEY", "").strip(),
        "authDomain": os.getenv("FIREBASE_AUTH_DOMAIN", "").strip(),
        "projectId": os.getenv("FIREBASE_PROJECT_ID", "").strip(),
    }
    firebase_enabled = bool(
        firebase_config["apiKey"]
        and firebase_config["authDomain"]
        and current_app.config.get("FIREBASE_INITIALIZED")
    )
    return render_template(
        "login.html",
        firebase_enabled=firebase_enabled,
        firebase_config=firebase_config,
    )


@bp.post("/api/auth/login")
def login():
    """Verify a Firebase ID token and establish an authenticated session.

    Never falls back to client-supplied user IDs when verification fails.
    """
    data = request.get_json(silent=True) or {}
    token = (data.get("token") or "").strip()

    if not token:
        return jsonify({"error": "Authentication token is required"}), 400

    if not current_app.config.get("FIREBASE_INITIALIZED"):
        return jsonify({"error": "Firebase authentication is not configured on this server"}), 503

    user_info = verify_firebase_token(token)
    if not user_info:
        return jsonify({"error": "Invalid or expired authentication token"}), 401

    session["user_id"] = user_info["uid"]
    session["user_email"] = user_info.get("email")
    session["user_name"] = user_info.get("name")
    session["user_picture"] = user_info.get("picture")
    session["auth_provider"] = "firebase"

    return jsonify({
        "success": True,
        "user": {
            "id": user_info["uid"],
            "email": user_info.get("email"),
            "name": user_info.get("name"),
            "picture": user_info.get("picture"),
        },
    }), 200


@bp.post("/api/auth/logout")
def logout():
    """Clear authentication session state."""
    for key in ("user_id", "user_email", "user_name", "user_picture", "auth_provider"):
        session.pop(key, None)
    return jsonify({"success": True}), 200


@bp.get("/api/auth/status")
def auth_status():
    """Return current authentication state (Firebase user vs guest)."""
    if session.get("auth_provider") == "firebase" and session.get("user_id"):
        return jsonify({
            "authenticated": True,
            "provider": "firebase",
            "user": {
                "id": session.get("user_id"),
                "email": session.get("user_email"),
                "name": session.get("user_name"),
                "picture": session.get("user_picture"),
            },
        }), 200
    return jsonify({"authenticated": False, "provider": "guest"}), 200
