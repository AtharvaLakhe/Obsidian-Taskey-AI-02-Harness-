"""Limits for the local HTTP service."""
from fastapi import HTTPException

PORT = 48732
ADDRESS = f"http://127.0.0.1:{PORT}"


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
