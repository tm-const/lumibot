"""HttpOnly sessions, strict origins, CSRF, roles and bounded in-memory rate windows."""

import hmac
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request

COOKIE = "quant_session"


class RateLimiter:
    def __init__(self):
        self.windows = defaultdict(deque)
        self.lock = Lock()

    def check(self, key, maximum):
        with self.lock:
            now = time.monotonic()
            if len(self.windows) > 10000:
                for old in tuple(self.windows):
                    if not self.windows[old] or self.windows[old][-1] < now - 60:
                        self.windows.pop(old, None)
            q = self.windows[key]
            while q and q[0] < now - 60:
                q.popleft()
            if len(q) >= maximum:
                raise HTTPException(429, "Rate limit reached; retry later")
            q.append(now)


def principal(request: Request):
    user = request.app.state.store.session(request.cookies.get(COOKIE, ""))
    if user is None:
        raise HTTPException(401, "Sign in to the local research workspace")
    return user


def check_origin(request):
    if request.headers.get("origin") != request.app.state.config.origin:
        raise HTTPException(403, "Request origin is not allowed")


def authorize(request: Request, *, write=False, admin=False):
    user = principal(request)
    if write:
        check_origin(request)
        if not hmac.compare_digest(request.headers.get("x-csrf-token", ""), user["csrf"]):
            raise HTTPException(403, "Refresh the session before making changes")
        if user["role"] == "viewer":
            raise HTTPException(403, "Researcher permission required")
    if admin and user["role"] != "admin":
        raise HTTPException(403, "Administrator permission required")
    request.state.user_id = user["user_id"]
    return user


def match_login(config, token):
    for role, secret in (
        ("admin", config.admin_token),
        ("researcher", config.researcher_token),
        ("viewer", config.viewer_token),
    ):
        if secret and hmac.compare_digest(token, secret.get_secret_value()):
            return role, role
    raise HTTPException(401, "Access token is invalid")
