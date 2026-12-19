"""One isolated Edge profile per Windows user, one session per service lifetime."""
import secrets

from fastapi import HTTPException, Response

PORT = 48732
ADDRESS = f"http://127.0.0.1:{PORT}"
COOKIE = "taskey_session"


class LocalSession:
    def __init__(self):
        self.ticket = secrets.token_urlsafe(32)
        self._token = secrets.token_urlsafe(32)

    def accepts(self, request) -> bool:
        value = request.cookies.get(COOKIE, "")
        return value.isascii() and secrets.compare_digest(value, self._token)

    def exchange(self, request) -> Response:
        value = request.headers.get("x-taskey-launch", "")
        if not self.ticket or not value.isascii() or not secrets.compare_digest(value, self.ticket):
            return Response(status_code=403)
        self.ticket = ""
        response = Response(status_code=204)
        # The installed app uses HTTP on the loopback interface only.
        response.set_cookie(COOKIE, self._token, httponly=True, samesite="strict")
        return response


class RequestSizeLimit:
    """Bound both chunked and fixed-length bodies before JSON and multipart parsing."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        remaining = (3 if scope["path"] == "/api/trip" else 1) * 1024 * 1024

        async def limited():
            nonlocal remaining
            message = await receive()
            remaining -= len(message.get("body", b""))
            if remaining < 0:
                raise HTTPException(413, "The request is too large.")
            return message

        await self.app(scope, limited, send)
