"""Hardened signed-cookie guest sessions and optional Firebase ID token verifier."""

from __future__ import annotations

import logging
import os
import uuid
from typing import Any

from fastapi import Request, Response
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from app.domain.user import AuthStatusResponse, AuthUser

logger = logging.getLogger(__name__)

SESSION_COOKIE_NAME = "aot_session"
SESSION_MAX_AGE_SEC = 60 * 60 * 24 * 30  # 30 days


class AuthManager:
    """Manages cryptographically signed HttpOnly session cookies and strict Firebase verification."""

    def __init__(
        self,
        *,
        secret_key: str,
        secure_cookies: bool = False,
        firebase_credentials_path: str = "",
    ) -> None:
        self._serializer = URLSafeTimedSerializer(secret_key, salt="aot-session-v3")
        self._secure_cookies = secure_cookies
        self.firebase_enabled = self._init_firebase(firebase_credentials_path)

    @staticmethod
    def _init_firebase(creds_path: str) -> bool:
        path = creds_path.strip()
        if not path or not os.path.exists(path):
            return False
        try:
            import firebase_admin
            from firebase_admin import credentials

            try:
                firebase_admin.get_app()
            except ValueError:
                firebase_admin.initialize_app(credentials.Certificate(path))
            logger.info("Firebase Admin SDK initialized.")
            return True
        except Exception as exc:
            logger.warning("Firebase Admin unavailable: %s", exc)
            return False

    def read_session(self, request: Request) -> dict[str, Any]:
        raw = request.cookies.get(SESSION_COOKIE_NAME)
        if not raw:
            return {}
        try:
            data = self._serializer.loads(raw, max_age=SESSION_MAX_AGE_SEC)
            return data if isinstance(data, dict) else {}
        except (BadSignature, SignatureExpired):
            return {}

    def write_session(self, response: Response, payload: dict[str, Any]) -> None:
        signed = self._serializer.dumps(payload)
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=signed,
            max_age=SESSION_MAX_AGE_SEC,
            httponly=True,
            samesite="lax",
            secure=self._secure_cookies,
            path="/",
        )

    def clear_session(self, response: Response) -> None:
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")

    def get_or_create_user_id(self, request: Request, response: Response) -> str:
        sess = self.read_session(request)
        uid = sess.get("user_id")
        if isinstance(uid, str) and uid:
            return uid
        guest_id = f"guest_{uuid.uuid4().hex}"
        self.write_session(response, {"user_id": guest_id, "provider": "guest"})
        return guest_id

    def get_status(self, request: Request) -> AuthStatusResponse:
        sess = self.read_session(request)
        if sess.get("provider") == "firebase" and sess.get("user_id"):
            return AuthStatusResponse(
                authenticated=True,
                provider="firebase",
                user=AuthUser(
                    id=str(sess["user_id"]),
                    email=sess.get("email"),
                    name=sess.get("name"),
                    picture=sess.get("picture"),
                ),
            )
        return AuthStatusResponse(authenticated=False, provider="guest", user=None)

    def verify_firebase_token(self, token: str) -> AuthUser | None:
        if not self.firebase_enabled:
            return None
        try:
            from firebase_admin import auth

            decoded = auth.verify_id_token(token)
            return AuthUser(
                id=str(decoded["uid"]),
                email=decoded.get("email"),
                name=decoded.get("name"),
                picture=decoded.get("picture"),
            )
        except Exception as exc:
            logger.warning("Firebase ID token verification failed: %s", exc)
            return None
